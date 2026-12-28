"""An optional, short-lived answer to a selection made during this call.

Only the tap owns a subscription. It never acquires the SDK's per-chat wait
lock, consumes a background report watcher or writes to the microphone path.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time

from . import muse_api as api

log = logging.getLogger(__name__)


def call_key(client):
    """A card from the shared inbox must not follow a call in a private room."""
    voice = getattr(client, 'muse_voice', None)
    route = api.rooms.current()
    if (not voice or not voice.active or not route.owner or route.problem
            or route.conversation != route.target or getattr(voice, '_stopping', True)):
        return ''
    bound = getattr(voice, '_room', None)
    if not bound or (bound.revision, bound.scope) != (route.revision, route.scope):
        return ''
    return getattr(voice, 'card_key', '')


def describe(cid, card, action, result):
    """Keep the chosen answer and stable IDs even if the question is very long."""
    def short(value, limit):
        return ' '.join(str(value or '').split())[:limit]

    choice = short(action.get('label') or action['id'], 20)
    summary = short(action.get('reply'), 240) or '已选「' + choice + '」'
    facts = [f"卡片 {cid}，选择「{choice}」({action['id']})"]
    if card.get('question_group'):
        facts.append('题组 ' + card['question_group'])
    if action.get('ops'):
        facts.append('执行结果 ' + short(result, 58))
    if action.get('reply') and summary != choice:
        facts.append('答复 ' + summary[:78])
    facts.append(short(card.get('title'), 48))
    if card.get('body') != card.get('title'):
        facts.append(short(card.get('body'), 130))
    return ' · '.join(facts)[:300], summary


def cancel(voice):
    previous = getattr(voice, '_card_reply', None)
    if previous is not None:
        voice._card_reply = None
        previous.ready.set()
        previous.task.cancel()


class Answer:
    """Listen for a final reply linked to a real cloud ACK, never just the next line."""

    def __init__(self, client, card):
        self.client = client
        self.voice = client.muse_voice
        self.key = card['call_key']
        self.group = card.get('question_group')
        self.route = api.rooms.current()
        self.ready = asyncio.Event()
        self.sent = asyncio.get_running_loop().create_future()
        self.task = asyncio.create_task(self._run())
        self.voice._card_reply = self

    @classmethod
    async def prepare(cls, client, card, *, turn=None):
        key = card.get('call_key')
        if (not key or card.get('dnd_silent') or call_key(client) != key
                or (turn is not None and turn != getattr(client.muse_voice, '_card_turn', 0))):
            return None
        cancel(client.muse_voice)
        answer = cls(client, card)
        # Failure to open a chat must never prevent delivery of the choice.
        try:
            await asyncio.wait_for(answer.ready.wait(), 0.65)
        except asyncio.TimeoutError:
            answer.task.cancel()
            return None
        return answer if answer.voice._card_reply is answer and not answer.task.done() else None

    def acknowledge(self, ack):
        if not self.sent.done():
            self.sent.set_result(ack)

    def _live(self):
        return (self.voice is getattr(self.client, 'muse_voice', None)
                and self.voice._card_reply is self and call_key(self.client) == self.key
                and not self.voice._muted and self.voice._connected_at > 0
                and api.rooms.live() and api.plugins.is_plugin_enabled('muse'))

    async def _allowed(self):
        if not self._live():
            return False
        dnd = await asyncio.to_thread(api._muse_policy().evaluate_dnd, self.client)
        return self._live() and not dnd.get('silent', True) and not dnd.get('screen_sleeping')

    async def _run(self):
        try:
            if not await self._allowed():
                return
            text = await asyncio.wait_for(self._listen(), 18)
            if not text or not self._live():
                return
            await asyncio.to_thread(api.upsert_inbox_reply, {
                'role': 'muse', 'text': text, 'reply_to': self.sent.result()['message_id'],
                'source': 'screen', 'status': 'done',
            })
            spoken = api.clean_for_tts(text, max_chars=88)
            if spoken and await self._allowed():
                await asyncio.wait_for(self._read_aloud(spoken), 14)
        except asyncio.CancelledError:
            raise
        except (OSError, asyncio.TimeoutError, ValueError, EOFError):
            pass
        except Exception as exc:
            log.warning('Muse card audio unavailable (%s)', type(exc).__name__)
        finally:
            self.ready.set()
            if self.voice._card_reply is self:
                self.voice._card_reply = None

    async def _listen(self):
        rd, wr = await asyncio.open_unix_connection(api.sock_path(), limit=256 * 1024)
        try:
            req = {'op': 'subscribe_chat', 'thinksmart_owner': self.route.owner}
            if self.route.target:
                req['session_id'] = self.route.target
            wr.write(json.dumps(req).encode() + b'\n')
            await wr.drain()
            if json.loads(await rd.readline()).get('type') != 'ready':
                return
            self.ready.set()
            ack = await self.sent
            if not ack:
                return
            sid, mid = ack.get('session_id'), ack.get('message_id')
            if (not isinstance(mid, str) or not mid or not isinstance(sid, str) or not sid
                    or sid == self.route.reports or (self.route.target and sid != self.route.target)):
                return
            return await self._read_answer(rd, sid, mid)
        finally:
            wr.close()
            with contextlib.suppress(OSError, asyncio.TimeoutError):
                await asyncio.wait_for(wr.wait_closed(), 0.2)

    @staticmethod
    async def _read_answer(rd, sid, mid):
        parts = {}
        for _ in range(512):
            line = await rd.readline()
            if not line:
                return
            row = json.loads(line)
            if row.get('type') != 'chat_event':
                return
            event = row.get('event') or {}
            p = event.get('payload') or {}
            if (event.get('type') != 'event' or (p.get('session_id') or event.get('session_id')) != sid
                    or event.get('session_id', sid) != sid):
                continue
            kind = event.get('event')
            reply = p.get('message_id') or event.get('message_id') or p.get('id')
            if kind == 'message.user':
                if reply != mid:
                    return
                continue
            if kind not in ('message.assistant', 'delta.text_append', 'delta.message_done'):
                continue
            if not isinstance(reply, str) or not reply or len(reply) > 192:
                continue
            reply = reply.removeprefix('assistant-msg-')
            if not reply:
                continue
            parents = [obj.get(k) for obj in (p, event)
                       for k in ('reply_to_message_id', 'parent_message_id') if obj.get(k)]
            if any(parent != mid for parent in parents):
                parts.pop(reply, None)
                continue
            if not parents and reply not in parts:
                continue
            if reply not in parts:
                if len(parts) >= 4:
                    return
                parts[reply] = ''
            if kind == 'delta.text_append':
                if isinstance(p.get('text'), str):
                    parts[reply] = (parts[reply] + p['text'])[:4000]
            else:
                # An empty end marker can precede the actual assistant message.
                text = api._extract_assistant_text(p, reply, parts[reply])
                if text:
                    return text[:4000]

    async def _read_aloud(self, text):
        # Synthesis may take seconds. Check both speakers *after* synthesis.
        audio = self.client.audio
        player = audio.player
        data = await self.client._speech(text)
        if not data or not self._live():
            return
        clips = await asyncio.to_thread(self.client._clip_sound, data)
        if not clips or not len(clips[0]):
            return
        samples = clips[0]
        v = self.voice

        def quiet():
            return (v._state == 'listening' and not v._working and not v._user_live_text
                    and not v._muted and not v._stopping and audio.mic_level < 0.009
                    and not getattr(self.client, 'ring', None))

        until = time.monotonic() + 5
        since = time.monotonic()
        while time.monotonic() < until:
            if not quiet() or player.buffered() > 0.01:
                since = time.monotonic()
            elif time.monotonic() - since >= 0.42:
                break
            await asyncio.sleep(0.03)
        else:
            return
        if not await self._allowed() or not quiet() or player.buffered() > 0.01:
            return
        # Keep at most ~60 ms queued. The real call and the listener take
        # precedence. Use the existing echo canceller, never mute the mic.
        from .muse_voice import OUT_SAMPLE_RATE
        step = OUT_SAMPLE_RATE // 50
        recheck = time.monotonic() + 0.4
        for i in range(0, len(samples), step):
            while player.buffered() > 0.04:
                if not quiet():
                    return
                await asyncio.sleep(0.01)
            if time.monotonic() >= recheck:
                if not await self._allowed():
                    return
                recheck = time.monotonic() + 0.4
            if not quiet() or self.voice.card_key != self.key:
                return
            player.push(samples[i:i + step])

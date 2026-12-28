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


class _Fragments:
    """Bound the streamed fallback per reply. Row and delta sequences are independent."""

    def __init__(self):
        self.data = {}
        self.remaining = 4000

    def add(self, seq, text):
        if not isinstance(text, str) or not self.remaining:
            return
        key = seq if type(seq) is int else ('arrival', len(self.data))
        if key not in self.data:
            self.data[key] = text[:self.remaining]
            self.remaining -= len(self.data[key])

    def text(self):
        if all(type(k) is int for k in self.data):
            return ''.join(self.data[k] for k in sorted(self.data))
        return ''.join(self.data.values())


def _public_text(payload, reply, fallback):
    """An explicit public field, even an empty one, supersedes draft text."""
    display = payload.get('display_text')
    if isinstance(display, str):
        return display.strip()
    transcript = payload.get('transcript')
    if isinstance(transcript, str):
        return transcript.strip()
    rows = transcript.get('messages') if isinstance(transcript, dict) else None
    if isinstance(rows, list):
        for row in reversed(rows):
            if (not isinstance(row, dict) or row.get('role') != 'assistant'
                    or row.get('id') not in (reply, 'assistant-msg-' + reply)):
                continue
            blocks = row.get('content')
            if not isinstance(blocks, list):
                return ''
            return '\n'.join(b['text'] for b in blocks if isinstance(b, dict)
                             and b.get('type') == 'text' and isinstance(b.get('text'), str)
                             and str(b.get('recipient', '')).strip().lower() != 'commentary').strip()
        return ''
    return api._extract_assistant_text(payload, reply, fallback)


def begin_bg_send(client, key):
    """Mark an in-flight non-listener card_action send so Answer waits for note_receipt."""
    if not key:
        return None
    voice = getattr(client, 'muse_voice', None)
    if voice is None or call_key(client) != key:
        return None
    n = int(getattr(voice, '_card_bg_sends', 0) or 0) + 1
    voice._card_bg_sends = n
    ev = getattr(voice, '_card_bg_idle', None)
    if ev is None:
        ev = asyncio.Event()
        voice._card_bg_idle = ev
    ev.clear()
    return voice


def end_bg_send(voice):
    if voice is None:
        return
    n = max(0, int(getattr(voice, '_card_bg_sends', 0) or 0) - 1)
    voice._card_bg_sends = n
    if n == 0:
        ev = getattr(voice, '_card_bg_idle', None)
        if ev is not None:
            ev.set()


def note_receipt(client, key, order, ack):
    """Record a card_action ACK even when no Answer listener was attached."""
    if not key or not isinstance(ack, dict):
        return False
    voice = getattr(client, 'muse_voice', None)
    if voice is None or call_key(client) != key or not api.rooms.live():
        return False
    route = api.rooms.current()
    sid, mid = ack.get('session_id'), ack.get('message_id')
    if (not isinstance(mid, str) or not mid or len(mid) > 192 or not isinstance(sid, str) or not sid
            or len(sid) > 192 or sid == route.reports
            or (route.target and sid != route.target)):
        return False
    receipts = getattr(voice, '_card_receipts', None)
    if not isinstance(receipts, dict) or (sid, mid) in receipts:
        return False
    receipts[sid, mid] = int(order or 0)
    if len(receipts) > 128:
        receipts.pop(next(iter(receipts)))
    return True


def cancel(voice):
    previous = getattr(voice, '_card_reply', None)
    if previous is not None:
        voice._card_reply = None
        previous.ready.set()
        previous.task.cancel()


class Answer:
    """Listen for a final reply linked to a real cloud ACK, never just the next line."""

    def __init__(self, client, card, card_id, order):
        self.client = client
        self.order = order
        self.voice = client.muse_voice
        self.key = card['call_key']
        self.group = card.get('question_group')
        self.card_id = card_id
        self.reply_id = ''
        self.native_replies = []
        self.route = api.rooms.current()
        self.ready = asyncio.Event()
        self.sent = asyncio.get_running_loop().create_future()
        self.task = asyncio.create_task(self._run())
        self.voice._card_reply = self

    @classmethod
    async def prepare(cls, client, card, *, turn=None, order=0, card_id=''):
        key = card.get('call_key')
        if (not key or card.get('dnd_silent') or call_key(client) != key
                or (turn is not None and turn != getattr(client.muse_voice, '_card_turn', 0))):
            return None
        voice = client.muse_voice
        if order:
            # Disk commits for different cards may complete in reverse order.
            if order <= getattr(voice, '_card_order', 0):
                return None
            voice._card_order = order
        cancel(voice)
        answer = cls(client, card, card_id, order)
        # Failure to open a chat must never prevent delivery of the choice.
        try:
            await asyncio.wait_for(answer.ready.wait(), 0.65)
        except asyncio.TimeoutError:
            # Keep the original send deadline. A slow subscription can still
            # catch the response, but only by its acknowledged parent ID.
            pass
        # A committed tap needs its receipt even if speech was interrupted
        # during setup. A standalone listener must actually be available.
        if order or (answer.voice._card_reply is answer and not answer.task.done()):
            return answer
        return None

    def acknowledge(self, ack):
        # A cancelled listener no longer awaits this future, but its ACK
        # still identifies an old user row on the next subscription.
        if ack and not self._claim(ack):
            ack = None
        if not self.sent.done():
            self.sent.set_result(ack)

    def current_question(self):
        if not self.group or not self.card_id:
            return True
        for item in reversed(api.read_inbox()):
            card = item.get('card') or {}
            hidden = (item.get('silent') or card.get('dnd_silent')) and card.get('silent_popup') is not True
            if card.get('question_group') == self.group and card.get('call_key') == self.key and not hidden:
                return item.get('id') == self.card_id and not card.get('replaced')
        return False

    def note_native(self, response_id, user_id, text):
        # Track only this tap's in-call transcripts, including ones that
        # finished before the chat ACK. Identical words on a new turn are OK.
        if response_id or user_id:
            self.native_replies.append((response_id.removeprefix('assistant-msg-'), user_id, text[:4000]))
            del self.native_replies[:-4]

    def _already_spoken(self, text=''):
        mid = self.sent.result()['message_id']
        for rid, uid, heard in self.native_replies:
            same_turn = (uid == mid) if uid else bool(rid and rid == self.reply_id)
            if same_turn and isinstance(heard, str) and heard.strip():
                return True
        return False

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
            spoken = api.clean_for_tts(text, max_chars=88)
            already = self._already_spoken(spoken)
            if not already:
                await asyncio.to_thread(api.upsert_inbox_reply, {
                    'role': 'muse', 'text': text, 'reply_to': self.sent.result()['message_id'],
                    'source': 'screen', 'status': 'done',
                })
            if (spoken and not already and await self._allowed()
                    and (not self.group or await asyncio.to_thread(self.current_question))):
                await self._read_aloud(spoken)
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

    @staticmethod
    async def _record(reader):
        line = await reader.readline()
        if not line:
            raise EOFError
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError
        if row.get('type') == 'error' and row.get('error') in (
                'Muse chat subscription ended', 'Muse connection ended', 'Muse chat subscription failed'):
            raise ConnectionError
        return row

    @contextlib.asynccontextmanager
    async def _subscription(self):
        rd, wr = await asyncio.open_unix_connection(api.sock_path(), limit=256 * 1024)
        try:
            req = {'op': 'subscribe_chat', 'thinksmart_owner': self.route.owner}
            if self.route.target:
                req['session_id'] = self.route.target
            wr.write(json.dumps(req).encode() + b'\n')
            await wr.drain()
            # Only the listener waits this long. The sender still waits <=650 ms.
            if (await asyncio.wait_for(self._record(rd), 5)).get('type') != 'ready':
                raise ValueError
            self.ready.set()
            yield rd
        finally:
            wr.close()
            with contextlib.suppress(OSError, asyncio.TimeoutError):
                await asyncio.wait_for(wr.wait_closed(), 0.2)

    def _claim(self, ack):
        if (self.voice is not getattr(self.client, 'muse_voice', None)
                or call_key(self.client) != self.key or not api.rooms.live()):
            return False
        sid, mid = ack.get('session_id'), ack.get('message_id')
        if (not isinstance(mid, str) or not mid or len(mid) > 192 or not isinstance(sid, str) or not sid
                or len(sid) > 192 or sid == self.route.reports
                or (self.route.target and sid != self.route.target)):
            return False
        receipts = self.voice._card_receipts
        if (sid, mid) in receipts:
            return False
        receipts[sid, mid] = self.order
        if len(receipts) > 128:
            receipts.pop(next(iter(receipts)))
        return True

    async def _events(self):
        # Only reopen the read side. Repeating a send after a lost receipt
        # might create a second user turn. Both attempts share the same deadline.
        claimed = False
        for attempt in range(2):
            try:
                async with self._subscription() as rd:
                    if not await self.sent or not self._live():
                        return
                    claimed = True
                    for _ in range(512):
                        row = await self._record(rd)
                        if row.get('type') != 'chat_event':
                            return
                        event = row.get('event')
                        if isinstance(event, dict):
                            yield event
                    return
            except (EOFError, ConnectionError):
                if attempt or not self._live():
                    return
                if claimed:
                    yield None
                await asyncio.sleep(0.12)
                if (self.sent.done() and not self.sent.result()) or not await self._allowed():
                    return

    async def _listen(self):
        async with contextlib.aclosing(self._events()) as events:
            return await self._read_answer(events)

    async def _read_answer(self, events):
        parts = {}
        closed = set()
        last_user_seq = None
        own_user_seen = other_user = False
        async for event in events:
            if event is None:
                if other_user:
                    return
                # Never stitch text across a network gap. The complete public
                # row can still match an ID already bound to this selection.
                closed.update(parts)
                parts = {key: _Fragments() for key in parts}
                continue
            ack = self.sent.result()
            sid, mid = ack['session_id'], ack['message_id']
            if event.get('type') != 'event':
                continue
            p = event.get('payload')
            ev_sid = event.get('session_id')
            if (not isinstance(p, dict) or (p.get('session_id') or ev_sid) != sid
                    or (ev_sid not in (None, '') and ev_sid != sid)):
                continue
            kind = event.get('event')
            reply = p.get('message_id') or event.get('message_id') or p.get('id')
            if kind == 'message.user':
                # An old tap's delayed echo must not close a newer turn.
                # Unknown senders still take precedence over a pending answer,
                # after any in-flight older/late card_action send finishes note_receipt.
                if isinstance(reply, str) and reply != mid:
                    while (self.voice._card_receipts.get((sid, reply), self.order) >= self.order
                           and getattr(self.voice, '_card_bg_sends', 0) > 0):
                        ev = getattr(self.voice, '_card_bg_idle', None)
                        if ev is None:
                            break
                        await ev.wait()
                if (isinstance(reply, str)
                        and self.voice._card_receipts.get((sid, reply), self.order) < self.order):
                    continue
                # The socket opens before sending. A previous row may precede
                # our own echo. Don't resume until the exact receipt arrives.
                seq = event.get('seq')
                if type(seq) is int:
                    if last_user_seq is not None and seq <= last_user_seq:
                        continue
                    last_user_seq = seq
                other_user = reply != mid
                if other_user:
                    if own_user_seen:
                        return
                    parts.clear()
                    closed.clear()
                else:
                    own_user_seen = True
                continue
            if other_user or kind not in ('delta.message_start', 'delta.text_append',
                                          'delta.message_done', 'message.assistant'):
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
                parts[reply] = _Fragments()
            # The start may be the only event carrying the parent. Never promote a draft
            # to speech, or resurrect a withdrawn row from a late delta.
            if kind == 'message.assistant':
                if p.get('display_text_ready') is False:
                    continue
            elif kind == 'delta.message_start' or reply in closed:
                continue
            elif kind == 'delta.text_append':
                parts[reply].add(event.get('seq'), p.get('text'))
                continue
            text = _public_text(p, reply, parts[reply].text())
            if text:
                self.reply_id = reply
                return text[:4000]
            parts[reply] = _Fragments()
            closed.add(reply)

    async def _read_aloud(self, text):
        # Bound synthesis and waiting separately. A slow voice must not use
        # up the time needed to finish a clip which has already started.
        audio = self.client.audio
        player = audio.player
        until = time.monotonic() + 14
        data = await asyncio.wait_for(self.client._speech(text), 14)
        if not data and time.monotonic() + 1 < until:
            # Synthesis returns bytes only. One retry cannot replay a clip
            # or resend a selection, and never extends the original budget.
            await asyncio.sleep(0.16)
            if (not await self._allowed() or self._already_spoken(text)
                    or (self.group and not await asyncio.to_thread(self.current_question))):
                return
            data = await asyncio.wait_for(self.client._speech(text), until - time.monotonic())
        if not data or not self._live() or self._already_spoken(text):
            return
        clips = await asyncio.to_thread(self.client._clip_sound, data)
        if not clips or not len(clips[0]):
            return
        samples = clips[0]
        v = self.voice

        def free():
            return (v._card_reply is self and v.card_key == self.key
                    and v._state == 'listening' and not v._working and not v._user_live_text
                    and not v._muted and not v._stopping and not getattr(self.client, 'ring', None))

        until = time.monotonic() + 5
        since = time.monotonic()
        while time.monotonic() < until:
            if not free() or audio.mic_level >= 0.009 or player.buffered() > 0.01:
                since = time.monotonic()
            elif time.monotonic() - since >= 0.42:
                if not await self._allowed() or self._already_spoken(text):
                    return
                # A transient peak during the policy check can wait for
                # another pause without scheduling a second synthesis.
                if free() and audio.mic_level < 0.009 and player.buffered() <= 0.01:
                    break
                since = time.monotonic()
            await asyncio.sleep(0.03)
        else:
            return

        from .muse_voice import OUT_SAMPLE_RATE
        step = OUT_SAMPLE_RATE // 50
        # Keep ~60-80 ms queued so threadpool jitter on DND checks does not
        # underrun playback, while real call events preempt immediately.
        recheck = time.monotonic() + 1.0
        deadline = time.monotonic() + len(samples) / OUT_SAMPLE_RATE + 2
        for i in range(0, len(samples), step):
            peak = None
            while True:
                now = time.monotonic()
                if not free() or now >= deadline:
                    return
                if now >= recheck:
                    if not await self._allowed() or self._already_spoken(text):
                        return
                    recheck = now + 1.0
                    continue
                if audio.mic_level >= 0.009:
                    if peak is None:
                        peak = now
                    elif now - peak >= 0.06:
                        return
                else:
                    peak = None
                    if player.buffered() <= 0.04:
                        break
                await asyncio.sleep(0.01)
            player.push(samples[i:i + step])

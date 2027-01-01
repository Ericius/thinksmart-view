"""One interruptible Muse reading. Only the current device can own its player."""
from __future__ import annotations

import asyncio
import logging
import re
import secrets
import struct
import time

import numpy as np
import soxr

log = logging.getLogger(__name__)
TAG = 'muse-reading'
WAIT_SECONDS = 25
PAUSED_SECONDS = 300
FINISHED_SECONDS = 45
RATE = 24000  # /kiosk/tts returns signed 16-bit mono, player takes 48 kHz stereo.
MAX_WAV = 44 + RATE * 2 * 100
MAX_READY = 6 * 1024 * 1024
_ACTIVE = ('waiting', 'preparing', 'playing')
_HARD = re.compile(r'''(?:[。！？!?；;…]|\.(?!\d)(?=\s|$))["”’」』）】》)]*''')
_SOFT = re.compile(r'[，、：]|[,:](?!\d)')
_SPACE = re.compile(r'\s+')


def split_text(text):
    """Prefer whole sentences, then clauses, then words. Keep the last fragment."""
    parts = []
    while text:
        low, size = (120, 150) if parts else (35, 50)
        end = min(len(text), size)
        if len(text) > size:
            # Inspect the following character as well, e.g. a decimal at the boundary.
            choices = [list(m.end() for m in rx.finditer(text[:size + 1]) if m.end() <= size)
                       for rx in (_HARD, _SOFT, _SPACE)]
            for floor in (low, size // 2, 1):
                cut = next((xs[-1] for xs in choices if xs and xs[-1] >= floor), None)
                if cut:
                    end = cut
                    break
        part, text = text[:end].strip(), text[end:].lstrip()
        if any(c.isalnum() for c in part):
            parts.append(part)
    return parts


def pcm(wav):
    """Validate the complete fixed-format hub response before sending any samples."""
    if not wav or not 44 < len(wav) <= MAX_WAV or len(wav) % 2:
        return None
    n = len(wav)
    if struct.unpack_from('<4sI8sIHHIIHH4sI', wav) != (
        b'RIFF', n - 8, b'WAVEfmt ', 16, 1, 1, RATE, RATE * 2, 2, 16, b'data', n - 44
    ):
        return None
    return np.frombuffer(wav, dtype='<i2', offset=44)


def _frames(data, offset):
    # Expand only ~100 ms at a time, using the same high quality as audio.load_wav.
    stream = soxr.ResampleStream(RATE, RATE * 2, 1, dtype='float32', quality='HQ')
    step = RATE // 10
    for i in range(offset, len(data), step):
        samples = data[i:i + step].astype('float32') / np.float32(32767)
        out = stream.resample_chunk(samples, last=i + step >= len(data))
        if len(out):
            yield np.repeat(out[:, None], 2, axis=1)


def _retire(task):
    if task is not None:
        if not task.done():
            task.cancel()
        task.add_done_callback(_consume)


def _consume(task):
    if not task.cancelled():
        task.exception()


class Reading:
    """All mutations run on the client's event loop. No persistent or shared queue."""

    def __init__(self, client, scope, title, parts, guard):
        self.client, self.scope, self.guard = client, scope, guard
        self.title, self.parts = title, parts
        self.job_id = secrets.token_hex(10)
        self.total = sum(map(len, parts))
        self.state, self.reason = 'idle', ''
        self.index = self.offset = self.done_chars = self.sent = 0
        self.worker = self.request = self.guard_task = self.expires = None
        self.ready = {}
        self.stream = None
        self.owns = self.tail = False
        self.last_synth = 0.0
        self.version = 0
        self.outstanding = 0
        self.user_gen = None

    @property
    def active(self):
        return self.state in _ACTIVE

    def _played(self):
        if not self.owns:
            return self.offset
        buffered = round(self.client.audio.player.buffered() * RATE)
        return max(self.offset, self.sent - buffered)

    def info(self):
        chars = self.done_chars
        data = self.ready.get(self.index)
        if data is not None:
            chars += len(self.parts[self.index]) * self._played() // len(data)
        return dict(job_id=self.job_id, status=self.state, reason=self.reason, version=self.version,
                    part=min(self.index + 1, len(self.parts)), parts=len(self.parts),
                    percent=100 if self.state == 'finished' else min(99, chars * 100 // self.total))

    def view(self):
        return dict(self.info(), title=self.title)

    def publish(self):
        self.client.events.publish('muse_reading', self.view() if self.state != 'idle' else {})

    def _release(self):
        if not self.owns:
            return
        c = self.client
        if c._internal_say_tag == TAG:
            self.offset = self._played()
            c._internal_say_playing, c._internal_say_tag = False, ''
            c.audio.player.trim(0)
        self.owns = False
        c._internal_say_lock.release()
        self.stream = None
        self.tail = False
        # On pause the current input stays compact. No future speech may be queued.
        self.sent = self.offset

    def _cancel(self):
        self.version += 1
        if self.expires:
            self.expires.cancel()
            self.expires = None
        _retire(self.worker)
        _retire(self.request)
        self.worker = self.request = None
        self._release()
        self.ready = {i: v for i, v in self.ready.items()
                      if i == self.index and v is not None}

    def stop(self, reason='stopped'):
        if getattr(self.client, '_muse_reader', None) is not self:
            return
        self._cancel()
        _retire(self.guard_task)
        self.guard_task = None
        self.state, self.reason = 'idle', reason
        self.client._muse_reader = None
        self.ready.clear()
        self.parts = []
        self.title = ''
        self.publish()
        log.info('Muse reading ended: %s', reason)

    def pause(self, reason='paused'):
        if not self.active:
            return
        self._cancel()
        self.state, self.reason = 'paused', reason
        self.expires = asyncio.get_running_loop().call_later(PAUSED_SECONDS, self.stop, 'expired')
        self.publish()
        log.info('Muse reading paused: %s, part %s', reason, self.index + 1)

    def _finish(self):
        self._cancel()
        self.state, self.reason = 'finished', ''
        self.expires = asyncio.get_running_loop().call_later(FINISHED_SECONDS, self.stop, 'expired')
        self.publish()

    def begin(self, restart=False):
        self._cancel()
        if restart:
            self.index = self.offset = self.done_chars = self.sent = 0
            self.ready.clear()
        self.reason, self.state = '', 'preparing'
        self.user_gen = self.client._user_gen
        self.guard_at = time.monotonic()
        if self.guard_task is None:
            self.guard_task = asyncio.create_task(self._watch())
        self.worker = asyncio.create_task(self._play())
        self.publish()

    async def _watch(self):
        try:
            while True:
                await asyncio.sleep(0.65 if self.active else 2)
                problem = await asyncio.wait_for(asyncio.to_thread(self.guard, self.scope), 2)
                if problem:
                    self.stop(problem)
                    return
                self.guard_at = time.monotonic()
        except Exception:
            self.stop('permission_unavailable')

    def _prefetch(self, now):
        # Single synthesis in flight. A second segment of lookahead is useful only
        # if the next clip is short relative to recently measured TTS latency.
        if self.request is not None:
            if not self.request.done():
                return
            try:
                data = pcm(self.request.result())
            except (Exception, asyncio.CancelledError):
                data = None
            self.request = None
            self.last_synth = now - self.request_at
            self.ready[self.outstanding] = data
        if self.index in self.ready and not self.owns:
            return
        target = self.index
        while target in self.ready:
            clip = self.ready[target]
            if clip is None or target >= self.index + 2:
                return
            if target > self.index and len(clip) / RATE > max(4, self.last_synth * 1.5):
                return
            target += 1
        if target >= len(self.parts) or sum(x.nbytes for x in self.ready.values()) >= MAX_READY:
            return
        self.outstanding, self.request_at = target, now
        self.request = asyncio.create_task(self.client._speech(self.parts[target]))

    async def _play(self):
        c = self.client
        player = c.audio.player
        start = last_progress = time.monotonic()
        started = False
        announced = ''
        try:
            while True:
                now = time.monotonic()
                if (self.user_gen != c._user_gen or c.ring or c._muse_call_active()
                        or c._intercom_active() or getattr(c, '_muse_room_busy', False)):
                    return self.pause('interrupted')
                if now - self.guard_at > 3:
                    return self.stop('permission_unavailable')
                # A rejected wake candidate must not permanently stop the reading.
                if getattr(c, '_verifying_wake', 0):
                    if self.owns and not getattr(c, '_silent_verifying', False):
                        return self.pause('interrupted')
                    if now - last_progress > 4:
                        return self.pause('interrupted')
                    await asyncio.sleep(0.04)
                    continue
                blocked = c._say_internal_blocked()
                if started and blocked:
                    return self.pause('interrupted')
                if not started and now - start >= WAIT_SECONDS:
                    self.stop('wait_timeout')
                    c.events.publish('toast', {'kind': 'info', 'text': '朗读等待超时，请重新发起'})
                    return
                self._prefetch(now)
                if self.index in self.ready and self.ready[self.index] is None:
                    return self.pause('synthesis')
                if not self.owns:
                    waiting = blocked or c._internal_say_lock.locked() or player.buffered() > 0.015
                    if waiting or self.index not in self.ready:
                        self.state = 'waiting' if waiting else 'preparing'
                        if announced != self.state:
                            self.publish()
                            announced = self.state
                        await asyncio.sleep(0.06)
                        continue
                    # Recheck the room, DND and permissions after synthesis or a busy wait.
                    problem = await asyncio.to_thread(self.guard, self.scope)
                    if problem:
                        return self.stop(problem)
                    if c._internal_say_lock.locked():
                        continue
                    await c._internal_say_lock.acquire()
                    if (c._say_internal_blocked() or player.buffered() > .015
                            or c._user_gen != self.user_gen or time.monotonic() - start >= WAIT_SECONDS):
                        c._internal_say_lock.release()
                        continue
                    self.owns = True
                    c._internal_say_playing, c._internal_say_tag = True, TAG
                    started = True
                    last_progress = now
                if c._internal_say_tag != TAG or not c._internal_say_playing:
                    return self.pause('interrupted')
                if self.index not in self.ready:
                    if self.state != 'preparing':
                        self.state = 'preparing'
                        self.publish()
                    await asyncio.sleep(0.04)
                    continue
                if self.stream is None:
                    self.stream = _frames(self.ready[self.index], self.offset)
                    self.sent = self.offset
                    self.state = 'playing'
                    last_progress = self.last_update = now
                    self.publish()
                remaining = player.buffered()
                if remaining <= (0.025 if self.tail else 0.13):
                    frame = next(self.stream, None)
                    if frame is not None:
                        player.push(frame)
                        if not self.sent and getattr(c, '_ticker_wake', None):
                            c._ticker_wake.set()
                        self.sent += len(frame) // 2
                        last_progress = now
                    elif not self.tail:
                        self.tail = True
                    elif self.index + 1 < len(self.parts) or remaining <= 0:
                        self.done_chars += len(self.parts[self.index])
                        del self.ready[self.index]
                        self.index += 1
                        self.stream = None
                        self.sent = self.offset = 0
                        self.tail = False
                        if self.index == len(self.parts):
                            return self._finish()
                        continue
                if now - last_progress > 3:
                    return self.pause('audio')
                if now - self.last_update >= 1:
                    self.last_update = now
                    self.publish()
                await asyncio.sleep(0.012 if self.tail else 0.04)
        except Exception as exc:
            log.warning('Muse reader failed: %s', type(exc).__name__)
            self.pause('audio')

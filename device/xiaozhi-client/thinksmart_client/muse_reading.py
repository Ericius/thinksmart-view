"""One interruptible Muse reading. Only the current device can own its player."""
from __future__ import annotations

import asyncio
from collections import deque
import logging
import re
import secrets
import struct
import time

import numpy as np
import soxr

from . import wake_asr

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


def _speaker_match(audio, reference):
    """Align up to 2 s of linear AEC output with the actual outgoing waveform."""
    n = min(len(audio), len(reference), 32000)
    if n < 12800:
        return None
    x, y = audio[-n:], reference[-n:]
    size = 1 << (2 * n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(y, size).conj(), size)[:7200]
    lag = int(np.argmax(np.abs(corr)))
    x, y = x[lag:], y[:n - lag]
    energy = float(np.dot(x, x)) * float(np.dot(y, y))
    if not (energy > 1e-6 and corr[lag] ** 2 > .15 ** 2 * energy):
        return None
    # A strong global peak alone could be a loud passage just before a
    # real call. Require the energy across the word to match in 20 ms
    # blocks as well. Weak matches can assist a retry, never veto a call.
    echo = False
    if len(x) >= 8000 and corr[lag] ** 2 > .60 ** 2 * energy:
        count = min(len(x) // 320, 70) * 320
        a = x[-count:].reshape(-1, 320)
        b = y[-count:].reshape(-1, 320)
        power = (a * a).sum(axis=1)
        cross = (a * b).sum(axis=1) ** 2
        scale = power * (b * b).sum(axis=1)
        # Steady, similar-level double talk also passes a moderate global
        # threshold. Require sections dominated almost entirely by playback.
        same = power[cross > .45 ** 2 * scale].sum()
        pure = power[cross > .85 ** 2 * scale].sum()
        echo = same > .75 * power.sum() and pure > .20 * power.sum()
    return x, y, echo


def _clean_first(audio, match, muse_hit):
    """Assist only short Muse calls masked by a substantial matched reader leak."""
    timing = wake_asr.muse_timing(audio, muse_hit)
    if not timing:
        return False
    ts, pos = timing
    greeting, middle = ts[4] - ts[0], ts[-2] - ts[4]
    if not .115 <= middle <= .30 or middle > greeting + .005:
        return False
    x, y, _ = match
    if float(x @ y) ** 2 <= .20 ** 2 * float(x @ x) * float(y @ y):
        return False
    # AEC can make the device's own voice only moderately correlated.
    # Require independent energy across the call, not just in the lead-in.
    span = len(audio) - pos + round((greeting + middle + .22) * 16000)
    count = min(span, len(x)) // 320 * 320
    if count < 8000:
        return False
    a, b = x[-count:].reshape(-1, 320), y[-count:].reshape(-1, 320)
    power, ref = (a * a).sum(axis=1), (b * b).sum(axis=1)
    independent = (a * b).sum(axis=1) ** 2 < .30 ** 2 * power * ref
    # Tiny residuals can decorrelate after AEC. Below this floor keep the
    # ordinary two looks, including the same retry for quiet distant speech.
    return (power[independent].sum() > max(.40 * power.sum(), .03 * ref.sum())
            and np.count_nonzero(independent & (power > .10 * power.max())) >= 4)


def _faint_playback(audio, match, muse_hit):
    """Check a fuzzy name against the speaker, separately for greeting and name."""
    timing = wake_asr.muse_timing(audio, muse_hit)
    if not timing:
        return False
    ts, pos = timing
    x, y, _ = match
    origin = len(x) - (len(audio) - pos)
    start, split, end = (origin + round(16000 * (t - ts[-2]))
                         for t in (ts[0], ts[4], ts[-1] + .10))
    if start < 0 or min(end, len(x)) - start < 8000:
        return False
    # AEC sometimes leaves a quiet but intelligible copy. A faint call alone
    # is never a veto. Most of the energy in each half must follow the speaker.
    for begin, stop in ((start, split), (split, min(end, len(x)))):
        count = (stop - begin) // 320 * 320
        if count < 3200:
            return False
        a = x[begin:begin + count].reshape(-1, 320)
        b = y[begin:begin + count].reshape(-1, 320)
        p, ref = (a * a).sum(axis=1), (b * b).sum(axis=1)
        total, source = p.sum(), ref.sum()
        if not (1e-7 < total < .025 * source and (a * b).sum() ** 2 > .30 ** 2 * total * source):
            return False
        aligned = (a * b).sum(axis=1) ** 2 > .30 ** 2 * p * ref
        if p[aligned].sum() <= .50 * total:
            return False
    return True


def _reduce_leak(audio, match):
    """Subtract the aligned projection from a private verifier copy only."""
    if match is None:
        return audio
    x, y, _ = match
    out = audio.copy()
    for i in range(0, len(y), 1280):
        mic, ref = x[i:i + 1280], y[i:i + 1280]
        amp, power = float(np.dot(mic, ref)), float(np.dot(ref, ref))
        if len(ref) >= 160 and power > 1e-5 and amp ** 2 > .15 ** 2 * power * float(np.dot(mic, mic)):
            pos = len(audio) - len(x) + i
            out[pos:pos + len(ref)] -= max(-1., min(1., amp / (power + 1e-5))) * ref
    return out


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
        self.owns = False
        # feeding can lead index while a boundary is still in the player's queue.
        self.feeding = 0
        # Average triplets to match the 16 kHz wake window across uneven blocks.
        self.reference = deque(maxlen=36)
        self.remainder = None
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

    def _note_speaker(self, frame):
        mono = frame[:, 0]
        if self.remainder is not None:
            mono = np.concatenate((self.remainder, mono))
        n = len(mono) // 3 * 3
        self.remainder = mono[n:].copy() if n < len(mono) else None
        if n:
            self.reference.append(mono[:n].reshape(-1, 3).mean(axis=1))

    async def wake_guard(self, audio, extra, delay, *, muse_hit=None):
        """Match on the worker while the normal wake tail is still arriving."""
        if not self.reference:
            await asyncio.sleep(delay)
            return None
        version, chunks = self.version, tuple(self.reference)
        trim = round(self.client.audio.player.buffered() * 16000) + extra

        def align():
            match = None
            try:
                reference = np.concatenate(chunks)
                match = _speaker_match(audio, reference[:-trim] if trim else reference)
                if match and not match[2] and muse_hit is not None and _clean_first(audio, match, muse_hit):
                    return match, _reduce_leak(audio, match)
            except Exception as exc:
                log.warning('Reader echo check unavailable: %s', type(exc).__name__)
                return None, None  # a failed filter must not run again on retry
            return match, None

        (match, clean), _ = await asyncio.gather(asyncio.to_thread(align), asyncio.sleep(delay))
        if match is None:
            return None

        def guarded(check, later):
            if not self.owns or self.version != version:
                return check(later)
            if match[2]:
                return '', 'reading_echo'

            def retry():
                full, meta = later()
                if not self.owns or self.version != version or full is None or len(full) < len(audio):
                    return full, meta
                prefix = clean if clean is not None else _reduce_leak(audio, match)
                return np.concatenate((prefix, full[len(audio):])), meta

            result = check(retry, cleaned=clean) if clean is not None else check(retry)
            if (muse_hit is not None and result[0] == wake_asr.MUSE_LABEL
                    and result[1] in ('asr_name_far', 'asr_name_far_2')
                    and self.owns and self.version == version
                    and _faint_playback(audio, match, muse_hit)):
                return '', 'reading_echo'
            return result

        return guarded

    def _advance(self):
        # Account for heard audio, not for samples merely handed to the player.
        # Keep the earlier PCM available for a pause on either side of a join.
        heard = self._played()
        while self.index < self.feeding:
            size = len(self.ready[self.index])
            if heard < size:
                break
            heard -= size
            self.sent -= size
            self.done_chars += len(self.parts[self.index])
            del self.ready[self.index]
            self.index += 1
            self.offset = 0
        return heard

    def info(self):
        chars = self.done_chars
        data = self.ready.get(self.index)
        if data is not None:
            chars += len(self.parts[self.index]) * min(len(data), self._played()) // len(data)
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
            self.offset = self._advance()
            c._internal_say_playing, c._internal_say_tag = False, ''
            c.audio.player.trim(0)
        self.owns = False
        c._internal_say_lock.release()
        self.stream = None
        self.feeding = self.index
        self.reference.clear()
        self.remainder = None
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
            self.feeding = self.index = self.offset = self.done_chars = self.sent = 0
            self.ready.clear()
        if self.index == len(self.parts):
            return self._finish()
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
                # Never start over a candidate. For an existing clip, continue
                # feeding until verification actually gives the mic priority.
                verifying = getattr(c, '_verifying_wake', 0)
                if verifying and not self.owns:
                    if now - start > 4:
                        return self.pause('interrupted')
                    await asyncio.sleep(0.04)
                    continue
                blocked = (c._say_internal_blocked(reading=True) if verifying
                           else c._say_internal_blocked())
                if started and blocked:
                    return self.pause('interrupted')
                if not started and now - start >= WAIT_SECONDS:
                    self.stop('wait_timeout')
                    c.events.publish('toast', {'kind': 'info', 'text': '朗读等待超时，请重新发起'})
                    return
                if self.owns:
                    if c._internal_say_tag != TAG or not c._internal_say_playing:
                        return self.pause('interrupted')
                    if self.index < self.feeding:
                        self._advance()
                    if self.index == len(self.parts):
                        return self._finish()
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
                    last_progress = self.last_update = now = time.monotonic()
                    self._prefetch(now)
                if self.index not in self.ready:
                    if self.state != 'preparing':
                        self.state = 'preparing'
                        self.publish()
                    await asyncio.sleep(0.025)
                    continue
                if self.state != 'playing':
                    self.state = 'playing'
                    last_progress = self.last_update = now
                    self.publish()
                remaining = player.buffered()
                data = self.ready.get(self.feeding)
                if remaining <= .125 and data is not None:
                    if self.stream is None:
                        offset = self.offset if self.feeding == self.index else 0
                        self.stream = _frames(data, offset)
                    frame = next(self.stream, None)
                    if frame is None:
                        self.feeding += 1
                        self.stream = None
                        continue
                    player.push(frame)
                    self._note_speaker(frame)
                    if not self.sent and getattr(c, '_ticker_wake', None):
                        c._ticker_wake.set()
                    self.sent += len(frame) // 2
                    last_progress = now
                    remaining += len(frame) / (RATE * 2)
                    if remaining <= .125:
                        continue  # fill the same queue before a short chunk runs dry
                if now - last_progress > 3:
                    return self.pause('audio')
                if now - self.last_update >= 1:
                    self.last_update = now
                    self.publish()
                # Short and uneven phrases need their next chunk before a
                # normal 40 ms tick. Prioritise refilling a nearly empty queue.
                await asyncio.sleep(.01 if remaining < .085 else .02 if remaining < .16 else .04)
        except Exception as exc:
            log.warning('Muse reader failed: %s', type(exc).__name__)
            self.pause('audio')

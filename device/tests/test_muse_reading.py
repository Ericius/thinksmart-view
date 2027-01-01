"""Offline reader regression tests. No socket to Muse, real TTS, or audio output."""
from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
import wave

import numpy as np

base = Path(__file__).resolve().parents[1]
for path in (base / 'xiaozhi-client', base / 'system/bin', Path('/opt/thinksmart/client/current')):
    if path.is_dir() and str(path) not in sys.path:
        sys.path.append(str(path))

from thinksmart_client import muse_reading as reader, muse_read_api as api
from thinksmart_client import app, muse_api


def wav(seconds=.05, sample=3210):
    out = io.BytesIO()
    with wave.open(out, 'wb') as w:
        w.setnchannels(1)
        w.setframerate(reader.RATE)
        w.setsampwidth(2)
        w.writeframes(np.full(round(seconds * reader.RATE), sample, dtype='<i2').tobytes())
    return out.getvalue()


async def until(fn, timeout=4):
    async def wait():
        while not fn():
            await asyncio.sleep(.01)
    await asyncio.wait_for(wait(), timeout)


class Buffer:
    def __init__(self):
        self.queued = self.trimmed = self.sent = 0
        self.drain = True
        self.ids = []
        self.max_queue = 0

    def buffered(self):
        return self.queued / 48000

    def trim(self, keep):
        assert keep == 0
        self.trimmed += self.queued
        self.queued = 0

    def push(self, frame):
        assert frame.shape[1] == 2 and frame.dtype == np.float32
        self.ids.append(round(float(frame[len(frame) // 2, 0]) * 32767))
        self.sent += len(frame)
        if not self.drain:
            self.queued += len(frame)
        self.max_queue = max(self.max_queue, self.queued)


class Text(unittest.TestCase):
    def test_punctuation_words_decimal_and_tail(self):
        text = '“' + '风' * 38 + '。”' + '桃' * 119 + '天。' + '云' * 147 + '晴。' + '全文结束'
        parts = reader.split_text(text)
        self.assertEqual([41, 121, 149, 4], list(map(len, parts)))
        self.assertEqual(''.join(parts), text)
        text = 'Night fell. It was about 3.14 degrees in town. ' * 24
        parts = reader.split_text(text.strip())
        self.assertTrue(all(p.endswith('.') and not p.endswith('3.') for p in parts))
        self.assertEqual(' '.join(parts), text.strip())
        self.assertFalse(api._parts('🎵。！？。'))

    def test_clean_once_no_short_notice_summary(self):
        raw = '# 标题\n故事' + '看见小鱼，' * 102 + '[[hatch_widget:{"a":[[1]]}]]' + \
            '![图片](https://local.test/a) [海浪](https://local.test/) 尾声。'
        parts = api._parts(raw)
        self.assertNotIn('https', ''.join(parts))
        self.assertNotIn('hatch_widget', ''.join(parts))
        self.assertTrue(parts[-1].endswith('尾声。'))
        self.assertLessEqual(len(muse_api.clean_for_tts(raw)), 195)
        self.assertTrue(muse_api.clean_for_tts(raw).endswith('完整内容已同步到大屏页面'))

    def test_retry_only_removes_correlated_delayed_output(self):
        rng = np.random.default_rng(75)
        speaker = rng.normal(0, .1, 32000).astype('float32')
        near = rng.normal(0, .04, len(speaker)).astype('float32')
        delay = 1600
        mixed = near.copy()
        mixed[delay:] += speaker[:-delay] * .45
        before = mixed.copy()
        match = reader._speaker_match(mixed, speaker)
        self.assertFalse(match[2])
        clean = reader._reduce_leak(mixed, match)
        np.testing.assert_array_equal(mixed, before)
        np.testing.assert_array_equal(clean[:delay], near[:delay])
        self.assertLess(np.linalg.norm(clean - near), np.linalg.norm(before - near) * .1)
        for far in (speaker[:1000], speaker, np.zeros_like(near)):
            self.assertIsNone(reader._speaker_match(near, far))
        own = np.pad(speaker[:-delay] * .5, (delay, 0))
        self.assertTrue(reader._speaker_match(own, speaker)[2])
        # A loud passage just before the question cannot silence a real call.
        own[-16000:] = near[-16000:]
        self.assertFalse(reader._speaker_match(own, speaker)[2])

    def test_wav_boundary_and_resampling(self):
        data = wav(.39)
        for bad in (None, b'', data[:44], data[:-2], data + b'\0', b'f' * len(data)):
            self.assertIsNone(reader.pcm(bad))
        raw = reader.pcm(data)
        for pos in (0, 100, len(raw) - 7):
            self.assertEqual(sum(len(f) for f in reader._frames(raw, pos)), 2 * (len(raw) - pos))


class Reader(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.p = Buffer()
        self.c = c = SimpleNamespace(
            audio=SimpleNamespace(player=self.p), events=SimpleNamespace(publish=Mock()),
            _speech=AsyncMock(return_value=wav()), _internal_say_lock=asyncio.Lock(),
            _muse_call_active=Mock(return_value=False), _intercom_active=Mock(return_value=False),
            _user_gen=10, _internal_say_tag='', _internal_say_playing=False, _verifying_wake=0,
            ring=None, _muse_reader=None, state='idle', uploading=False, awaiting_text=False,
            in_turn=lambda: False, _internal_say_gen=0, _internal_say_tags={})
        c._say_internal_blocked = lambda **kw: app.Client._say_internal_blocked(c, **kw)
        route = SimpleNamespace(owner='paired', scope='my_room', problem='', revision='r0')
        self.route = route
        self.mute = False
        self.policy = Mock(wraps=muse_api._muse_policy())
        self.policy.is_allowed.return_value = True
        self.policy.evaluate_dnd.side_effect = lambda c, urgent: {'silent': self.mute}
        for item in (patch.object(muse_api.rooms, 'load', return_value=route),
                     patch.object(muse_api.plugins, 'is_plugin_enabled', return_value=True),
                     patch.object(muse_api, '_muse_policy', return_value=self.policy)):
            item.start()
            self.addCleanup(item.stop)

    async def asyncTearDown(self):
        if self.c._muse_reader:
            self.c._muse_reader.stop()
        await asyncio.sleep(0)
        self.assertFalse(self.c._internal_say_lock.locked())
        self.assertFalse(self.c._internal_say_playing)

    async def act(self, action, *, status=200, local=False, **kw):
        if action not in ('status', 'start') and self.c._muse_reader:
            kw.setdefault('job_id', self.c._muse_reader.job_id)
            if local:
                kw.setdefault('version', self.c._muse_reader.version)
        resp = await api.command(self.c, dict(action=action, **kw), local=local)
        self.assertEqual(resp.status, status, resp.text)
        return json.loads(resp.text)

    async def start(self, text='风从海上来。' * 45):
        await self.act('start', text=text)
        return self.c._muse_reader

    async def test_full_limit_order_and_bounded_prefetch(self):
        text = '晨' * 10000
        order = []
        async def synth(part):
            order.append(part)
            return wav(.02, 200 * len(order))
        self.c._speech.side_effect = synth
        job = await self.start(text)
        self.assertEqual(''.join(job.parts), text)
        self.assertEqual((len(job.parts[0]), max(map(len, job.parts))), (50, 150))
        await until(lambda: job.state == 'finished', 14)
        self.assertEqual(job.parts, order)
        self.assertEqual(len(order), len(self.p.ids))
        for i, sample in enumerate(self.p.ids, 1):
            self.assertAlmostEqual(sample, i * 200, delta=2)
        self.assertFalse(job.ready)
        self.assertIsNone(job.request)
        self.assertEqual((await self.act('status'))['percent'], 100)
        self.assertNotIn('晨', str(self.c.events.publish.call_args_list))

    async def test_warm_while_waiting_only_one_no_play_until_idle(self):
        self.c.state = 'listening'
        job = await self.start()
        await until(lambda: 0 in job.ready)
        self.assertEqual(self.c._speech.await_count, 1)
        self.assertEqual(self.p.sent, 0)
        self.assertFalse(job.owns)
        self.c.state = 'idle'
        await until(lambda: job.state == 'finished')

    async def test_dynamic_window_pause_resume_exact_audio(self):
        self.p.drain = False
        self.c._speech.return_value = wav(.7)
        job = await self.start('天' * 350)
        await until(lambda: len(job.ready) == 3)
        self.assertEqual(self.c._speech.await_count, 3)
        self.assertLess(self.p.max_queue, 48000 * .26)
        self.p.queued -= 2400
        await self.act('pause', local=True)
        self.assertEqual(job.offset, 1200)
        self.assertEqual(list(job.ready), [0])
        self.assertEqual(self.p.queued, 0)
        self.assertFalse(job.owns)
        self.p.drain = True
        await self.act('resume', local=True)
        await until(lambda: job.state == 'finished')
        await self.act('stop', local=True)
        self.assertEqual(self.p.sent - self.p.trimmed, 3 * round(.7 * 48000))
        self.assertIsNone(self.c._muse_reader)

    async def test_no_extra_lookahead_for_long_clips(self):
        self.p.drain = False
        self.c._speech.return_value = wav(8)
        job = await self.start('晴' * 840)
        await until(lambda: len(job.ready) == 2)
        await asyncio.sleep(.12)
        self.assertEqual(self.c._speech.await_count, 2)

    async def test_retry_requires_action_does_not_skip_failed_part(self):
        self.c._speech.side_effect = [wav(), None, wav()]
        job = await self.start('春' * 175)
        await until(lambda: job.state == 'paused')
        self.assertEqual((job.index, job.reason), (1, 'synthesis'))
        self.assertEqual(self.c._speech.await_count, 2)
        await self.act('resume')
        await until(lambda: job.state == 'finished')
        self.assertEqual(self.c._speech.await_args_list[-1], self.c._speech.await_args_list[-2])

    async def test_rejected_silent_candidate_keeps_current_audio_fed(self):
        self.p.drain = False
        self.c._speech.return_value = wav(1.8)
        job = await self.start()
        await until(lambda: self.p.queued)
        self.c.state = 'connecting'
        self.c._silent_verifying = True
        self.c._verifying_wake = 1
        initial = self.p.sent
        for _ in range(6):
            self.p.queued = 0
            await asyncio.sleep(.065)
        self.assertGreater(self.p.sent, initial)
        self.assertTrue(job.owns)
        self.c._verifying_wake = 0
        self.c._silent_verifying = False
        self.c.state = 'idle'
        self.p.drain = True
        self.p.queued = 0
        await until(lambda: job.state == 'finished')

    async def test_no_new_playback_while_verifying_or_after_alarm(self):
        self.c._silent_verifying = True
        self.c._verifying_wake = 1
        self.c.state = 'connecting'
        self.p.drain = False
        job = await self.start()
        await asyncio.sleep(.12)
        self.assertEqual(self.p.sent, 0)
        self.c._verifying_wake = 0
        self.c._silent_verifying = False
        self.c.state = 'idle'
        await until(lambda: job.owns)
        self.c.state = 'connecting'
        self.c._silent_verifying = True
        self.c._verifying_wake = 1
        self.c.ring = object()
        await until(lambda: job.state == 'paused')
        self.assertEqual(self.p.queued, 0)

    async def test_failed_next_clip_keeps_last_samples_of_current(self):
        self.p.drain = False
        self.c._speech.side_effect = [wav(.08), None, wav(.08)]
        job = await self.start('云' * 131)
        await until(lambda: self.c._speech.await_count == 2)
        self.p.queued = 960  # 20 ms of the first phrase have not been heard yet
        await asyncio.sleep(.15)
        self.assertEqual(self.p.queued, 960)
        self.p.queued = 0
        await until(lambda: job.state == 'paused')
        self.assertEqual((job.reason, job.index), ('synthesis', 1))
        self.p.drain = True
        await self.act('resume')
        await until(lambda: job.state == 'finished')
        self.assertEqual(self.c._speech.await_count, 3)

    async def test_retry_uses_played_audio_and_discards_old_reference_on_pause(self):
        self.p.drain = False
        self.c._speech.return_value = wav(.9)
        job = await self.start()
        await until(lambda: job.owns)
        job.reference.clear()
        job.remainder = None
        far = np.arange(48000, dtype=np.float32)
        for chunk in np.array_split(far, 17):
            job._note_speaker(chunk[:, None])
        self.p.queued = 960
        near = np.ones(16000, dtype=np.float32)
        original = np.pad(near, (0, 320))
        later = lambda: (original, 'meta')
        check = Mock(side_effect=lambda retry: retry())
        with patch.object(reader, '_speaker_match', return_value=(near, near, False)) as align, \
                patch.object(reader, '_reduce_leak', return_value=near / 2) as dsp:
            verify = await job.wake_guard(near, 640, 0)
            dsp.assert_not_called()
            clean, meta = verify(check, later)
            self.assertEqual(meta, 'meta')
            np.testing.assert_array_equal(clean, original / 2)
            np.testing.assert_array_equal(align.call_args.args[1], far.reshape(-1, 3).mean(1)[:-960])
            align.return_value = (near, near, True)
            echo = await job.wake_guard(near, 640, 0)
            self.assertEqual(echo(check, later), ('', 'reading_echo'))
            check.assert_called_once()
            job.pause()
            self.assertFalse(job.reference)
            self.assertIsNone(job.remainder)
            self.assertIs(echo(check, later)[0], original)
            dsp.assert_called_once()

    async def test_pause_across_prefed_boundary_then_resume_without_skip(self):
        self.p.drain = False
        self.c._speech.return_value = wav(.08)
        job = await self.start('云' * 255)
        await until(lambda: self.p.sent >= 7680)
        self.p.queued = 2880
        job.pause()
        self.assertEqual((job.index, job.offset), (1, 480))
        self.assertEqual(list(job.ready), [1])
        self.p.drain = True
        await self.act('resume')
        await until(lambda: job.state == 'finished')
        self.assertEqual(self.p.sent - self.p.trimmed, 3 * 3840)

    async def test_priority_wake_stops_immediately_no_replay(self):
        self.p.drain = False
        self.c._speech.return_value = wav(.8)
        job = await self.start()
        await until(lambda: self.p.queued)
        app._interrupt_internal_clip(self.c)
        self.assertEqual(self.p.buffered(), 0)
        self.assertEqual(job.state, 'paused')
        self.assertFalse(self.c._internal_say_lock.locked())
        self.p.queued = 3000  # another owner now has the player
        await self.act('stop')
        await asyncio.sleep(.13)
        self.assertEqual(self.p.queued, 3000)

    async def test_other_turn_while_waiting_cannot_trigger_late_speech(self):
        self.c.state = 'speaking'
        job = await self.start()
        await until(lambda: 0 in job.ready)
        self.c._user_gen += 1
        self.c.state = 'idle'
        await until(lambda: job.state == 'paused')
        self.assertEqual(self.p.sent, 0)

    async def test_expire_waiting_or_paused_without_insertion(self):
        self.c.state = 'listening'
        with patch.object(reader, 'WAIT_SECONDS', .13):
            await self.start()
            await until(lambda: not self.c._muse_reader)
        with patch.object(reader, 'PAUSED_SECONDS', .12):
            await self.start()
            await self.act('pause')
            await until(lambda: not self.c._muse_reader)
        self.c.state = 'idle'
        self.assertEqual(self.p.sent, 0)

    async def test_pause_before_first_audio_stop_late_response(self):
        gate = asyncio.Event()
        async def slow(part):
            try:
                await gate.wait()
            except asyncio.CancelledError:
                await gate.wait()
            return wav()
        self.c._speech.side_effect = slow
        old = await self.start()
        await until(lambda: self.c._speech.await_count)
        await self.act('pause')
        await self.act('stop')
        gate.set()
        await asyncio.sleep(.05)
        self.assertEqual(self.p.sent, 0)
        self.assertFalse(old.parts or old.ready)
        self.assertIsNone(self.c._muse_reader)

    async def test_stale_control_and_duplicate_start(self):
        self.c.state = 'listening'
        job = await self.start('先读这一篇')
        dup = await self.act('start', text='先读这一篇')
        self.assertTrue(dup['duplicate'])
        await self.act('start', text='换一篇', status=409)
        await self.act('pause', job_id='', status=409)
        old = job.version
        await self.act('pause', local=True)
        await self.act('restart', local=True, version=old, status=409)
        await self.act('stop')
        await self.start('新的一篇')
        await self.act('stop', job_id=job.job_id, status=409)
        self.assertIsNotNone(self.c._muse_reader)

    async def test_finished_restart_cleanup(self):
        with patch.object(reader, 'FINISHED_SECONDS', .15):
            job = await self.start('风吹过。')
            await until(lambda: job.state == 'finished')
            await self.act('restart')
            await until(lambda: job.state == 'finished')
            self.assertEqual(self.c._speech.await_count, 2)
            await until(lambda: self.c._muse_reader is None)

    async def test_permissions_input_and_no_dnd_override(self):
        for val in ('', 2, None, False, [], '😄…', '天' * 10001, '\ud800'):
            await self.act('start', text=val, status=400)
        await self.act('start', text='长文', urgent=True, status=400)
        await self.act('start', text='长文', local=True, status=403)
        self.mute = True
        await self.act('start', text='夜间', status=403)
        self.mute = False
        self.policy.is_allowed.return_value = False
        await self.act('start', text='权限', status=403)
        self.policy.is_allowed.return_value = True
        self.route.owner = ''
        await self.act('start', text='未配对', status=403)
        self.c._speech.assert_not_called()

    async def test_live_scope_change_stops_and_discards(self):
        job = await self.start()
        await self.act('pause')
        self.route.revision = 'new'
        await self.act('resume', status=409)
        self.assertFalse(job.parts)
        self.assertIsNone(self.c._muse_reader)

    async def test_dnd_during_playback_stops(self):
        self.p.drain = False
        self.c._speech.return_value = wav(5)
        await self.start()
        await until(lambda: self.p.queued)
        self.mute = True
        await until(lambda: self.c._muse_reader is None)
        self.assertEqual(self.p.queued, 0)

    async def test_control_race_at_restart(self):
        self.c.state = 'listening'
        job = await self.start()
        rev = job.version
        await self.act('restart')
        await self.act('stop', local=True, version=rev, status=409)
        self.assertIs(self.c._muse_reader, job)
        await self.act('stop', local=True)

    async def test_changed_policy_before_first_sample(self):
        gate = asyncio.Event()
        async def generate(text):
            await gate.wait()
            return wav()
        self.c._speech.side_effect = generate
        await self.start()
        await until(lambda: self.c._speech.await_count)
        self.mute = True
        gate.set()
        await until(lambda: self.c._muse_reader is None)
        self.assertFalse(self.p.sent)

    async def test_call_and_alarm(self):
        self.c.ring = True
        await self.act('start', text='响铃中', status=409)
        self.c.ring = False
        self.c._muse_call_active.return_value = True
        await self.act('start', text='通话中', status=409)
        self.c._muse_call_active.return_value = False
        self.c._intercom_active.return_value = True
        await self.act('start', text='对讲中', status=409)
        self.c._intercom_active.return_value = False
        self.c._speech.return_value = wav(.8)
        self.p.drain = False
        job = await self.start()
        await until(lambda: job.owns)
        self.c._muse_call_active.return_value = True
        await until(lambda: job.state == 'paused')
        self.assertEqual(self.p.queued, 0)


if __name__ == '__main__':
    unittest.main()

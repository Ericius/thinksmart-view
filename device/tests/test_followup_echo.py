#!/opt/thinksmart/client/current/.venv/bin/python
"""Offline tests for delayed self-echo. No audio devices, network or recorded speech."""
from __future__ import annotations

import ast
import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np

D = Path(__file__).resolve().parents[1]
C = D / 'xiaozhi-client/thinksmart_client'
H = D / 'xiaozhi-hub/main/xiaozhi-server/core'
if not C.is_dir():
    C = Path('/opt/thinksmart/client/current/thinksmart_client')
    H = Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core')


def load(path):
    spec = importlib.util.spec_from_file_location('probe_' + path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


capture = load(C / 'capture_queue.py')
upload = load(C / 'speech_upload.py')
echo = load(H / 'utils/reply_echo.py')


class LiveCapture(unittest.TestCase):
    def test_live_order_then_stall_retains_latest_audio(self):
        with patch.object(capture, 'time') as clock:
            q = capture.CaptureQueue()
            for n in range(500):
                clock.monotonic.return_value = 2 + n * .02
                q.put(n)
                self.assertEqual(q.get(), n)
            for n in range(250):
                clock.monotonic.return_value = 12 + n * .02
                q.put(n)
            self.assertLessEqual(q.qsize(), 12)
            with self.assertLogs(capture.log, 'WARNING') as logs:
                self.assertEqual([q.get() for _ in range(q.qsize())], list(range(238, 250)))
            self.assertEqual(len(logs.records), 1)

    def test_reopen_and_wall_age_even_if_producer_stopped(self):
        q = capture.CaptureQueue()
        with patch.object(capture, 'time') as clock, self.assertLogs(capture.log, 'WARNING'):
            clock.monotonic.return_value = 3.0
            q.put('late', 2.3)
            q.put('keep', 2.94)
            self.assertEqual(q.get(), 'keep')
            q.put('old stream', 2.96)
            q.floor = 2.98
            q.put('new', 2.99)
            self.assertEqual(q.get(), 'new')
            self.assertEqual(q.captured_at, 2.99)


class FollowUp(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        # Import only real listen methods. Importing the entire app would load hardware bindings.
        methods = next(n for n in ast.parse((C / 'app.py').read_text()).body
                       if isinstance(n, ast.ClassDef) and n.name == 'Client').body
        ns = dict(asyncio=asyncio, UploadWindow=upload.UploadWindow, time=NS(monotonic=lambda: 100.01))
        picked = [n for n in methods if getattr(n, 'name', '') in ('start_listening', '_listen_after_reply')]
        exec(compile(ast.Module(picked, []), str(C / 'app.py'), 'exec'), ns)
        cls.Fake = type('Client', (), {n.name: ns[n.name] for n in picked})

    def setUp(self):
        self.client = c = self.Fake()
        c.audio = NS(player=NS(last_sound=100., buffered=lambda: 0.), captured_at=99.98)
        c.mute_audio, c.reply_samples, c.uploading = False, 48000, False
        c.hub = NS(connected=True, send=AsyncMock(return_value=True))
        c._send_q = asyncio.Queue(200)
        c._send_q.put_nowait(b'previous turn')
        c._reply_gen, c.listen_after_reply, c.recognised, c.aborted_at = 3, True, 0, None
        c.keys, c.cfg = NS(mic_on=True), {'follow_up_seconds': 10}
        c.set_state = lambda s: setattr(c, 'state', s)
        c.encoder = NS(encode=lambda pcm: int(pcm[0]))
        c._muse_plugin_enabled = lambda: True
        self.scheduled = []
        c.loop = NS(call_soon_threadsafe=lambda fn, *args: self.scheduled.append((fn, args)))
        self.frame = np.full(320, .125, np.float32)

    def drain(self):
        for fn, args in self.scheduled:
            fn(*args)
        self.scheduled.clear()
        q = self.client._send_q
        return [q.get_nowait() for _ in range(q.qsize())]

    async def test_no_wait_or_stale_audio_on_auto_open(self):
        c = self.client
        with patch.object(asyncio, 'sleep', side_effect=AssertionError('unnecessary hold')):
            await c._listen_after_reply(3)
        c.hub.send.assert_awaited_once_with(dict(type='listen', state='start', route='default',
                                                mode='realtime', after_reply=True))
        self.assertEqual(c.listen_mode, 'realtime')
        c._upload_window.submit(c, None, self.frame)
        c.audio.captured_at = 100.001  # first new audio, even if processed later
        c._upload_window.submit(c, None, -self.frame)
        self.assertEqual(self.drain(), [-4096])

    async def test_wake_preroll_and_late_callback(self):
        c = self.client
        await c.start_listening('realtime')
        self.assertNotIn('after_reply', c.hub.send.await_args.args[0])
        c._upload_window.submit(c, [self.frame * 2, self.frame], self.frame / 2)
        self.assertEqual(self.drain(), [8192, 4096, 2048])
        c._upload_window.submit(c, None, self.frame)
        await c.start_listening('realtime')
        c._upload_window.submit(c, None, -self.frame)
        self.assertEqual(self.drain(), [-4096])

    async def test_other_routes_and_no_playback(self):
        c = self.client
        for mode, route, played in [('manual', 'default', 100.), ('followup', 'muse', 100.),
                                    ('followup', 'default', 0.), ('followup', 'default', 75.)]:
            c.audio.player.last_sound, c._active_route = played, route
            await c.start_listening(mode)
            sent = c.hub.send.await_args.args[0]
            self.assertNotIn('after_reply', sent)
            self.assertEqual(sent['route'], route)
            self.assertEqual(sent['mode'], 'manual' if mode == 'manual' else 'realtime')

    async def test_stuck_output_cannot_open_followup_after_timeout(self):
        c = self.client
        c.audio.player.buffered = lambda: .4
        clock = c._listen_after_reply.__func__.__globals__['time']
        with patch.object(clock, 'monotonic', side_effect=[90., 94., 94.]):
            await c._listen_after_reply(3)
        c.hub.send.assert_not_awaited()
        self.assertEqual(c.state, 'idle')

    async def test_silent_reply_cannot_arm_from_a_previous_sound(self):
        c = self.client
        for c.reply_samples, c.mute_audio in ((0, False), (48000, True)):
            await c.start_listening('followup')
            self.assertNotIn('after_reply', c.hub.send.await_args.args[0])

    async def test_competing_turn_while_opening(self):
        for attr, value in [('_reply_gen', 4), ('_user_gen', 3), ('ring', object()), ('mic', False)]:
            self.setUp()
            c = self.client
            previous = c._upload_window = upload.UploadWindow()

            async def race(_):
                if attr == 'mic':
                    c.keys.mic_on = False
                else:
                    setattr(c, attr, value)
                return True

            c.hub.send = race
            await c._listen_after_reply(3)
            self.assertIs(c._upload_window, previous)
            self.assertFalse(c.uploading)

    async def test_late_wake_start_cannot_take_a_new_turn_or_reopen_mic(self):
        for attr, value in [('_reply_gen', 4), ('_user_gen', 3), ('ring', object()), ('mic', False)]:
            with self.subTest(attr=attr):
                self.setUp()
                c = self.client
                new = upload.UploadWindow()

                async def delayed_ack(_):
                    if attr == 'mic':
                        c.keys.mic_on = False
                    else:
                        setattr(c, attr, value)
                    c._upload_window = new
                    c._send_q.put_nowait(b'new')
                    return True

                c.hub.send = delayed_ack
                self.assertFalse(await c.start_listening('realtime'))
                self.assertFalse(c.uploading)
                self.assertIs(c._upload_window, new)
                self.assertIn(b'new', self.drain())

    async def test_new_wake_or_mute_cancels_automatic_open(self):
        c = self.client
        await c._listen_after_reply(2)
        c.keys.mic_on = False
        await c._listen_after_reply(3)
        c.hub.send.assert_not_awaited()


class DelayedTail(unittest.TestCase):
    def setUp(self):
        self.clock = self.enterContext(patch.object(echo, 'time'))
        self.clock.time.return_value = 600.

    def armed(self, reply, onset=.22, elapsed=3.15, auto=True):
        c = NS(sentence_id='a', client_listen_mode='realtime', client_is_speaking=False, turn_gen=3)
        self.clock.monotonic.return_value = 100.
        echo.note_reply(c, reply)
        echo.note_reply(c, None)
        self.clock.monotonic.return_value = 100.15
        if auto:
            echo.followup_started(c)
        self.clock.monotonic.return_value = 100.15 + onset
        echo.note_voice(c)
        self.clock.monotonic.return_value = 100. + elapsed
        return c

    def heard(self, c, text, delay=2.3):
        return echo.is_echo(c, text, last_voice_ms=(600. + delay) * 1000.)

    def test_delayed_endings(self):
        cases = [
            ('九月初三夜的月亮和露珠，觉得那景色特别惹人喜爱。', '和露珠觉得那景色特别惹人喜爱'),
            ('故为精卫，就是所以她变成了精卫鸟。', '故为精卫就是所以它变成了精卫鸟'),
            ('时间设好了，到点再喊您。', '到点再喊您'),
        ]
        for reply, tail in cases:
            with self.subTest(tail=tail):
                self.assertTrue(self.heard(self.armed(reply), tail))
                self.assertTrue(self.heard(self.armed(reply, elapsed=4.7), tail, 3.8))
                self.assertFalse(self.heard(self.armed(reply, auto=False), tail))
                self.assertFalse(self.heard(self.armed(reply, onset=1.0), tail))
                self.assertFalse(self.heard(self.armed(reply, elapsed=5.8), tail))

    def test_protect_short_answer_question_new_words_and_prompts(self):
        for reply, user in [
            ('号码是12345', '12345'), ('需要详细内容吗？', '详细内容'), ('现在播放详细内容。', '详细内容'),
            ('要不要继续播放下一首？', '继续播放下一首'), ('请跟我读，床前明月光。', '床前明月光'),
            ('好，到点再喊您。', '到点再喊您？'), ('到点再喊您。', '到点再喊我'),
            ('今天北京天气晴朗，适合外出。', '今天北京天气晴朗'),
            ('天气晴朗适合外出。', '天气晴朗适合外出明天呢'),
            ('好，已经打开客厅灯。', '已经关闭客厅灯'), ('好，已经打开客厅灯。', '别打开客厅灯'),
        ]:
            with self.subTest(user=user):
                self.assertFalse(self.heard(self.armed(reply), user))

    def test_cannot_cross_mode_sentence_turn_or_utterance(self):
        tail = '最后提醒您带好雨伞'
        for name, value in [('client_listen_mode', 'manual'), ('_wake_route', 'muse'),
                            ('sentence_id', 'other'), ('turn_gen', 4)]:
            c = self.armed(tail)
            setattr(c, name, value)
            self.assertFalse(self.heard(c, tail))
        c = self.armed(tail)
        echo.note_voice(c)
        self.assertFalse(self.heard(c, tail))
        c = self.armed(tail)
        echo.note_reply(c, '这是下一句。')
        self.assertNotIn('tail_gen', c.reply_echo)

    def test_existing_early_filter_and_real_answer_waiver(self):
        c = self.armed('需要详细内容吗？', auto=False)
        self.assertTrue(self.heard(c, '详细内容', .2))
        self.assertFalse(self.heard(c, '详细内容', 1.5))
        c.client_listen_mode = 'manual'
        self.assertFalse(self.heard(c, '详细内容', .2))


if __name__ == '__main__':
    unittest.main()

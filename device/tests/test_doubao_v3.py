"""Offline Seed TTS checks. No real keys, speakers or upstream requests."""
from __future__ import annotations

import asyncio
import base64
import io
import json
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import wave

DEV = Path(__file__).resolve().parents[1]
for d in (DEV / 'system/bin', DEV / 'xiaozhi-hub/main/xiaozhi-server', DEV / 'xiaozhi-client'):
    if d.is_dir() and str(d) not in sys.path:
        sys.path.insert(0, str(d))

import thinksmart_doubao_v3 as seed
import thinksmart_voice_settings as ui

KEY = 'fake-test-key'
PCM = b'\x10\x02' * 2400
READY = b'{"event":"ready","session_id":"x"}\r\n'
AUDIO = b'{"event":"audio","audio":"' + base64.b64encode(PCM) + b'"}\n'
FINAL = b'{"event":"final","reason":"TTS_STREAM_FINAL_REASON_CLOSED","is_final":true}'
CFG = dict(seed.settings({}), api_key=KEY, type='doubao_v3')


async def chunks(data, size=16000):
    for start in range(0, len(data), size):
        yield data[start:start + size]


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_split_and_coalesced_lines_no_final_newline(self):
        wire = READY + b'\n' + AUDIO + b'{"event":"alignment"}\n' + AUDIO + FINAL
        for n in (1, 67, 16384):
            self.assertEqual(await seed.read_pcm(chunks(wire, n)), PCM * 2)

    async def test_incomplete_audio_never_committed(self):
        error = json.dumps(dict(event='error', error=dict(message=KEY))).encode()
        for data in (b'', READY + AUDIO, READY + FINAL, AUDIO + FINAL,
                     READY + AUDIO + error, READY + b'{}\n', b'not-json', READY + AUDIO + b'{"event":"final"}',
                     READY + AUDIO + FINAL.replace(b'CLOSED', b'ERROR'),
                     READY + b'{"event":"audio","audio":"%"}\n' + FINAL,
                     READY + b'{"event":"audio","audio":"AA=="}\n' + FINAL):
            with self.assertRaises(seed.SynthesisError) as exc:
                await seed.read_pcm(chunks(data))
            self.assertNotIn(KEY, str(exc.exception))
        with patch.object(seed, 'MAX_LINE', 100):
            with self.assertRaises(seed.SynthesisError):
                await seed.read_pcm(chunks(READY + AUDIO + FINAL, 9))
        with patch.object(seed, 'MAX_PCM', 4000):
            with self.assertRaises(seed.SynthesisError):
                await seed.read_pcm(chunks(READY + AUDIO + FINAL))

    async def test_contract_and_no_redirect(self):
        http = MagicMock()
        resp = http.post.return_value.__aenter__.return_value
        resp.status = 200
        resp.content.iter_chunked = lambda _: chunks(READY + AUDIO + FINAL)
        params = dict(CFG, speed=1.15, volume=.8, voice='custom_voice-1')
        self.assertEqual(await seed.synthesize(params, '你好', 16000, client=http), PCM)
        args, kw = http.post.call_args
        self.assertEqual(args[0], 'https://voice.cn-beijing.volces.com/api/v3/text-to-speech/custom_voice-1/streaming')
        self.assertFalse(kw['allow_redirects'])
        self.assertEqual(kw['headers']['X-Api-Key'], KEY)
        self.assertEqual(kw['json'], dict(model_id=seed.MODEL, text='你好', output_format=dict(format='pcm',
                         sample_rate=16000), voice_settings=dict(volume=.8, speed=1.15)))
        for status in (301, 401, 403, 429, 500):
            resp.status = status
            with self.assertRaisesRegex(seed.SynthesisError, str(status)):
                await seed.synthesize(params, '测试', client=http)
        http.post.side_effect = asyncio.TimeoutError(KEY)
        with self.assertRaisesRegex(seed.SynthesisError, '^豆包合成超时$'):
            await seed.synthesize(params, '测试', client=http)
        self.assertEqual(http.post.call_count, 7)

    async def test_preview_uses_draft_without_persistence_or_fallback(self):
        merged = {'ASR': {'DoubaoStreamASRV2': {'api_key': KEY}}}
        with patch.object(seed, 'synthesize', AsyncMock(return_value=PCM)) as synth:
            result = await ui.preview(merged, {'reuse_asr': True, 'speed': 1.5}, '测试', 0, ValueError)
            args = synth.await_args.args
            self.assertEqual(args[0]['speed'], 1.5)
            self.assertEqual(args[0]['api_key'], KEY)
            self.assertNotIn('TTS', merged)
            with wave.open(io.BytesIO(base64.b64decode(result['audio_b64']))) as fp:
                self.assertEqual((fp.getframerate(), fp.getnchannels(), fp.getsampwidth()), (24000, 1, 2))
                self.assertEqual(fp.readframes(2400), PCM)
            synth.side_effect = seed.SynthesisError('上游出错')
            with self.assertRaisesRegex(ValueError, '上游出错'):
                await ui.preview(merged, {'reuse_asr': True}, '测试', 0, ValueError)
            self.assertEqual(synth.await_count, 2)


class DevicePreview(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.values = dict(doubao_v3_voice=seed.DEFAULT, doubao_v3_speed=1.05, doubao_v3_volume=1.)

    async def test_no_injection_no_key_no_unexpected_spend(self):
        from core.utils.seed_voice import preview
        handler = SimpleNamespace(_error=lambda msg, status: status, _json=lambda data: data)
        merged = {'TTS': {seed.ENGINE: dict(CFG)}}
        with patch.object(seed, 'synthesize', AsyncMock(return_value=PCM)) as speak:
            for payload in (dict(self.values, text='ignored'), dict(self.values, api_key='replaced'),
                            dict(self.values, doubao_v3_voice='unknown')):
                with self.assertRaises(ValueError):
                    await preview(handler, merged, payload)
            with self.assertRaises(ValueError):
                await preview(handler, {}, self.values)
            speak.assert_not_awaited()
            result = await preview(handler, merged, self.values)
            self.assertNotIn(KEY, json.dumps(result))
            self.assertTrue(result['audio'].startswith('UklG'))
            self.assertEqual(await preview(handler, merged, self.values), 429)
            speak.assert_awaited_once()
            self.assertEqual(merged['TTS'][seed.ENGINE], CFG)

    async def test_client_gate_and_busy_recheck(self):
        from thinksmart_client.voice_preview import preview_voice
        req = SimpleNamespace(remote='127.0.0.1', headers={}, host='127.0.0.1:8090')
        client = SimpleNamespace(state='idle', ring=None, _intercom_active=lambda: False,
                                 _muse_call_active=lambda: False)
        hub = AsyncMock(return_value=(200, {'ok': True, 'audio': 'wav', 'key': KEY}))
        async def status():
            result = await preview_voice(req, client, self.values, hub)
            self.assertNotIn(KEY, result.text)
            return result.status
        self.assertEqual(await status(), 403)
        req.headers['Origin'] = 'http://' + req.host
        client.state = 'listening'
        self.assertEqual(await status(), 409)
        hub.assert_not_awaited()
        client.state = 'idle'
        self.assertEqual(await status(), 200)
        client._muse_reader = SimpleNamespace(active=True)
        self.assertEqual(await status(), 409)
        self.assertEqual(hub.await_count, 1)
        client._muse_reader.active = False
        self.assertEqual(await status(), 200)

        async def read_started(*args, **kwargs):
            client._muse_reader.active = True
            return 200, {'ok': True, 'audio': 'wav'}
        hub.side_effect = read_started
        self.assertEqual(await status(), 409)
        client._muse_reader = None

        async def race(*args, **kwargs):
            client.state = 'listening'
            return 200, {'ok': True, 'audio': 'wav'}
        hub.side_effect = race
        self.assertEqual(await status(), 409)


class Settings(unittest.TestCase):
    def test_reject_bad_values_before_any_connection(self):
        for bad in ('', '../other', 'a%2Fb', 'a/b', 'a\n', 'x' * 129, '?token'):
            with self.assertRaises(ValueError):
                seed.settings({'voice': bad})
        for bad in (True, 0, .49, 2.1, '1.0', None, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                seed.settings({'speed': bad})
            with self.assertRaises(ValueError):
                seed.settings({'volume': bad})
        for key in ('', 'xxxx\nz', 'your_KEY', '******', '••••', None):
            self.assertFalse(seed.key_ready(key))
        self.assertEqual(seed.settings(dict(speed=.5, volume=2))['volume'], 2)

    def test_keep_credentials_private_and_inactive_saves_inert(self):
        ttss = {seed.ENGINE: CFG}
        shown = ui.seed_view(ttss, {'access_token': KEY})
        self.assertTrue(shown['key_set'])
        self.assertFalse(shown['can_reuse'])
        self.assertNotIn(KEY, json.dumps(shown))
        ops = []
        for selected in ('IndexStreamTTS', 'OpenAITTS', 'EdgeTTS', seed.ENGINE):
            ui.append_seed_ops(ops, ttss, {}, {}, selected, ValueError)
        self.assertFalse(ops)
        self.assertEqual(ui.resolve(ttss, '', {'api_key': ''})['api_key'], KEY)
        for draft in ({'clear_api_key': True}, {'reuse_asr': True}, {'api_key': '***'},
                      {'api_key': KEY, 'clear_api_key': True}, {'reuse_asr': 'false'}):
            with self.assertRaises(ValueError):
                ui.resolve(ttss, '', draft)
        ui.append_seed_ops(ops, ttss, {}, {'doubao_v3': {'clear_api_key': True}}, 'EdgeTTS', ValueError)
        self.assertEqual(ops, [dict(op='set', path=['TTS', seed.ENGINE, 'api_key'], value='')])

    def test_server_side_reuse_sees_same_save(self):
        ops = [dict(op='set', path=['ASR', 'DoubaoStreamASRV2', 'api_key'], value=KEY)]
        draft = {'doubao_v3': {'reuse_asr': True}}
        ui.append_seed_ops(ops, {}, {}, draft, seed.ENGINE, ValueError)
        self.assertEqual({r['path'][-1]: r['value'] for r in ops[1:]}, CFG)
        self.assertTrue(all(r['path'][:2] == ['TTS', seed.ENGINE] for r in ops[1:]))
        with self.assertRaises(ValueError):
            ui.append_seed_ops([dict(ops[0], value='')], {}, {'DoubaoStreamASRV2': {'api_key': KEY}},
                               draft, seed.ENGINE, ValueError)


class Gateway(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import config.logger
        from loguru import logger
        with patch.object(config.logger, 'setup_logging', return_value=logger):
            from core.admin import kiosk_voice
            from core.providers.tts.doubao_v3 import TTSProvider
            from core.utils import mac_failover, tts_phrase_cache
            from core.utils.modules_initialize import initialize_tts
        cls.voice, cls.provider, cls.cache = kiosk_voice, TTSProvider, tts_phrase_cache
        cls.fo, cls.initialize = mac_failover, staticmethod(initialize_tts)

    def setUp(self):
        self.cache.clear()
        self.addCleanup(self.cache.clear)
        self.cfg = {'TTS': {seed.ENGINE: dict(CFG)}, 'selected_module': {'TTS': seed.ENGINE}}

    def test_kiosk_gates_and_secret_whitelist(self):
        v = self.voice
        self.assertFalse(v.engine_ready({}, seed.ENGINE))
        with self.assertRaises(ValueError):
            v.plan({'tts_engine': seed.ENGINE}, {})
        self.assertTrue(v.engine_ready(self.cfg, seed.ENGINE))
        self.assertNotIn(KEY, json.dumps(v.describe(self.cfg)))
        change = v.plan({'tts_engine': seed.ENGINE, 'doubao_v3_speed': .75, 'doubao_v3_volume': 1.2,
                         'doubao_v3_voice': list(seed.VOICES)[1]}, self.cfg)
        self.assertEqual(len(change), 4)
        for draft in ({'doubao_v3_voice': 'other'}, {'doubao_v3_api_key': KEY}, {'doubao_v3_speed': True}):
            with self.assertRaises(ValueError):
                v.plan(draft, self.cfg)

    def test_abandoned_read_ahead_never_reaches_synth(self):
        import config.logger
        from loguru import logger
        with patch.object(config.logger, 'setup_logging', return_value=logger):
            from core.admin.admin_handler import AdminHandler

        async def probe():
            handler = AdminHandler({}, gateway_updater=object())
            handler._read_json = AsyncMock(side_effect=[{'text': t} for t in ('已停止', '已断开', '新提醒')])
            handler._synthesize = MagicMock(return_value=PCM)
            req = SimpleNamespace(remote='127.0.0.1', headers={}, transport=MagicMock())
            req.transport.is_closing.return_value = False
            async with handler._tts_gate:
                first = asyncio.create_task(handler.handle_kiosk_tts(req))
                await asyncio.sleep(0)
                self.assertFalse(first.done())
                req.transport = None
            self.assertEqual((await first).status, 499)
            req.transport = MagicMock()
            req.transport.is_closing.return_value = True
            self.assertEqual((await handler.handle_kiosk_tts(req)).status, 499)
            req.transport.is_closing.return_value = False
            self.assertEqual((await handler.handle_kiosk_tts(req)).status, 200)
            handler._synthesize.assert_called_once_with('新提醒')

        asyncio.run(probe())

    def test_phrase_cache_separates_voice_rate_speed_volume(self):
        p = self.initialize(self.cfg)
        self.assertIsInstance(p, self.provider)
        with patch.object(seed, 'synthesize', AsyncMock(return_value=PCM)) as synth:
            for rate in (24000, 24000, 16000):
                self.assertEqual(p.synthesize_pcm('早安', rate), PCM)
            for extra in ({'volume': 1.2}, {'speed': 1.2}, {'voice': list(seed.VOICES)[1]}):
                self.provider(dict(CFG, **extra)).synthesize_pcm('早安', 24000)
            self.assertEqual(synth.await_count, 5)

    def test_failover_one_attempt_no_cache_poison(self):
        p = self.provider(CFG)
        fake = SimpleNamespace(primary_is_cloud=MagicMock(), use_backup=MagicMock(return_value=False),
                               mark_failed=MagicMock(), note_ok=MagicMock(),
                               backup_tts_pcm_sync=MagicMock(return_value=PCM), tts_rate=lambda r: r)
        with patch('core.utils.mac_failover', fake), patch.object(seed, 'synthesize', AsyncMock(
                side_effect=[seed.SynthesisError('上游超时'), PCM])) as synth:
            self.assertTrue(p.to_tts('早安'))
            self.assertTrue(p.last_to_tts_used_backup())
            self.assertEqual(synth.await_count, 1)
            self.assertEqual(fake.backup_tts_pcm_sync.call_count, 1)
            fake.use_backup.return_value = True
            self.assertTrue(p.to_tts('你好'))
            self.assertEqual(synth.await_count, 1)
            fake.use_backup.return_value = False
            self.assertTrue(p.to_tts('早安'))
            self.assertFalse(p.last_to_tts_used_backup())
            self.assertEqual(synth.await_count, 2)
            self.assertEqual(fake.note_ok.call_count, 1)

    def test_interruption_cancels_inflight_and_closes_session(self):
        p = self.provider(CFG)
        p._tts_thread_id = threading.get_ident()
        p.current_sentence_id = 'one'
        p.conn = SimpleNamespace(client_abort=False, sentence_id='one')

        async def delayed(*args):
            p.conn.sentence_id = 'two'
            await asyncio.sleep(10)
        try:
            with patch.object(seed, 'synthesize', delayed), patch('core.utils.mac_failover') as fo:
                fo.use_backup.return_value = False
                self.assertIsNone(p._pcm_or_backup('今天', 24000, 'one', '今天'))
                fo.mark_failed.assert_not_called()
                fo.backup_tts_pcm_sync.assert_not_called()
                http = p._http
        finally:
            p._close_tts_thread_loop()
        self.assertTrue(http.closed)
        self.assertIsNone(p._tts_thread_loop)


if __name__ == '__main__':
    unittest.main()

#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for R37 Round-2 deep audit of Plugin Center, OTA, and NAS Music (2026-12-08)."""
from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

try:
    import aiohttp
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:
    aiohttp = None
    web = None
    TestClient = None
    TestServer = None

try:
    import numpy as np
except ImportError:
    np = None

TESTS_DIR = Path(__file__).resolve().parent
IS_REPO = (TESTS_DIR.parent / 'home' / 'thinksmart-home.py').is_file()
DEV_DIR = TESTS_DIR.parent if IS_REPO else None
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
SYS_SBIN = (DEV_DIR / 'system' / 'sbin') if IS_REPO else Path('/usr/local/sbin')
CLIENT_ROOT = (
    (DEV_DIR / 'xiaozhi-client')
    if IS_REPO
    else (
        Path('/opt/thinksmart/client/1.0.0-self')
        if Path('/opt/thinksmart/client/1.0.0-self').is_dir()
        else Path('/opt/thinksmart/client/current')
    )
)
QQMUSIC_PY = (DEV_DIR / 'qqmusic' / 'thinksmart-qqmusic.py') if IS_REPO else Path('/usr/local/bin/thinksmart-qqmusic.py')
QQ_HTML = (DEV_DIR / 'qqmusic' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-qqmusic/index.html')
ADMIN_HTML = (DEV_DIR / 'admin' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-admin/index.html')
CLIENT_APP_JS = CLIENT_ROOT / 'web' / 'v2' / 'app.js'
CLIENT_SET_JS = CLIENT_ROOT / 'web' / 'v2' / 'settings.js'

for _p in (str(SYS_BIN), str(CLIENT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import thinksmart_ota as ota  # noqa: E402
import thinksmart_plugins as plugins_mod  # noqa: E402
import thinksmart_subsonic as subsonic  # noqa: E402

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page



def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class Round2PluginAndClientTests(unittest.TestCase):
    def test_metadata_ports_and_lazy_asyncio_import(self):
        self.assertEqual(plugins_mod.PLUGIN_BY_ID['study']['port'], 8093)
        self.assertEqual(plugins_mod.PLUGIN_BY_ID['intercom']['port'], 18091)

        # Ensure importing thinksmart_plugins / thinksmart_ota does NOT pull in asyncio eagerly
        code = (
            'import sys; '
            f'sys.path.insert(0, {repr(str(SYS_BIN))}); '
            'import thinksmart_plugins, thinksmart_ota; '
            'print("HAS_ASYNCIO=" + str("asyncio" in sys.modules))'
        )
        r = subprocess.run([sys.executable, '-B', '-c', code], capture_output=True, text=True, check=True)
        self.assertIn('HAS_ASYNCIO=False', r.stdout)

    def test_plugin_ctl_socket_unit_standby_detection(self):
        ctl = _load_mod('ts_plugin_ctl_r37', SYS_SBIN / 'thinksmart-plugin-ctl')
        snap = {
            'thinksmart-tutor.socket': {'Id': 'thinksmart-tutor.socket', 'ActiveState': 'active', 'UnitFileState': 'enabled', 'MainPID': '0'},
            'thinksmart-tutor.service': {'Id': 'thinksmart-tutor.service', 'ActiveState': 'inactive', 'UnitFileState': 'static', 'MainPID': '0'},
        }
        with mock.patch.object(ctl, '_no_systemctl', return_value=False):
            act, en, pss = ctl._query_unit_live('system', ('thinksmart-tutor.socket', 'thinksmart-tutor.service'), snap)
            self.assertFalse(act, 'socket-activated tutor with idle service should report active=False (按需待命中)')
            self.assertTrue(en)
            self.assertIsNone(pss)

            snap_busy = {
                'thinksmart-tutor.socket': snap['thinksmart-tutor.socket'],
                'thinksmart-tutor.service': {'Id': 'thinksmart-tutor.service', 'ActiveState': 'active', 'UnitFileState': 'static', 'MainPID': '0'},
            }
            act2, en2, _ = ctl._query_unit_live('system', ('thinksmart-tutor.socket', 'thinksmart-tutor.service'), snap_busy)
            self.assertTrue(act2)
            self.assertTrue(en2)

    @unittest.skipIf(np is None, 'numpy required')
    def test_say_internal_waits_for_audio_and_handles_cancel_vs_voice_turn(self):
        try:
            from thinksmart_client.app import Client
        except ImportError:
            self.skipTest('thinksmart_client.app dependencies unavailable locally')

        class _FakePlayer:
            def __init__(self):
                self.buf = 0.0
                self.pushed = 0
                self.trims = []
                self.started = asyncio.Event()

            def push(self, arr):
                self.started.set()
                self.pushed += len(arr)
                self.buf = 0.25

            def buffered(self):
                cur = self.buf
                self.buf = max(0.0, self.buf - 0.12)
                return cur

            def trim(self, sec):
                self.trims.append(sec)
                self.buf = 0.0

        class _DummyClient:
            say_internal = Client.say_internal
            cancel_internal_say = Client.cancel_internal_say
            _say_internal_blocked = Client._say_internal_blocked
            state = 'idle'

            def _muse_call_active(self):
                return False

            sync_plugins_now = Client.sync_plugins_now

            def __init__(self):
                self._internal_say_gen = 0
                self._internal_say_tags = {}
                self._voice_turn = False
                self.uploading = False
                self.awaiting_text = False
                self.ring = None
                self.audio = types.SimpleNamespace(player=_FakePlayer())
                self.timeline = []

            def in_turn(self):
                return self._voice_turn

            def _intercom_active(self):
                return False

            async def _speech(self, _text):
                return b'fake-wav'

            def _clip_sound(self, _raw):
                self.timeline.append('clip')
                return [np.zeros((4800, 2), dtype=np.float32)]

            async def _unduck_music_study(self):
                self.timeline.append(('unduck', self.audio.player.buffered()))

        async def _run():
            # 1. Normal playback: unduck happens ONLY AFTER player drains <= 0.05
            c = _DummyClient()
            ok = await c.say_internal('计时完成', tag='timer_alarm', from_duck=True)
            self.assertTrue(ok)
            self.assertEqual(c.timeline[-1][0], 'unduck')
            self.assertLessEqual(c.timeline[-1][1], 0.05)

            # 2. Cancel mid-stream: calls trim(0) and unducks
            c2 = _DummyClient()
            c2.audio.player.buffered = lambda: 1.5
            task = asyncio.create_task(c2.say_internal('长时间提醒', tag='timer_alarm', from_duck=True))
            await asyncio.wait_for(c2.audio.player.started.wait(), 3)
            c2.cancel_internal_say('timer_alarm')
            self.assertFalse(await task)
            self.assertEqual(c2.audio.player.trims, [0])

            # 3. Voice turn preemption: exits wait WITHOUT calling trim(0)
            c3 = _DummyClient()
            c3.audio.player.buffered = lambda: 1.5
            task3 = asyncio.create_task(c3.say_internal('播报', tag='timer_alarm', from_duck=True))
            await asyncio.wait_for(c3.audio.player.started.wait(), 3)
            c3._voice_turn = True
            self.assertFalse(await task3)
            self.assertEqual(c3.audio.player.trims, [])

            # Wake and reply can take the buffer before the old task's next poll.
            for takeover in ('wake', 'reply', 'alarm'):
                c4 = _DummyClient()
                p = c4.audio.player
                pending = asyncio.create_task(c4.say_internal('测试播报', tag='timer_alarm'))
                await asyncio.wait_for(p.started.wait(), 3)
                if takeover == 'wake':
                    c4.cfg = {}
                    c4.events = types.SimpleNamespace(publish=lambda *args: None)
                    c4.play = lambda name: p.push(np.zeros((32, 2)))
                    Client.chime(c4, 'voice')
                    c4.state = 'listening'
                elif takeover == 'reply':
                    c4.mute_audio = False
                    c4.reply_samples = c4.reply_packets = 0
                    c4.decoder = types.SimpleNamespace(decode=lambda _: np.zeros(32, dtype=np.float32))
                    Client._on_audio(c4, b'fixture')
                else:
                    from thinksmart_client.app import _interrupt_internal_clip
                    _interrupt_internal_clip(c4)
                    c4.ring = {'items': [1]}
                    p.push(np.zeros((32, 2)))
                    pending.cancel()
                if takeover == 'alarm':
                    with self.assertRaises(asyncio.CancelledError):
                        await pending
                else:
                    self.assertFalse(await pending)
                self.assertEqual(p.trims, [0], takeover)
                self.assertEqual(p.buf, 0.25, takeover)

        asyncio.run(_run())

    def test_sync_plugins_now_prevents_duplicate_watch_and_stops_ringing_alarm(self):
        try:
            from thinksmart_client.app import Client
        except ImportError:
            self.skipTest('thinksmart_client.app dependencies unavailable locally')

        with tempfile.TemporaryDirectory() as td:
            pfile = Path(td) / 'plugins.json'
            pfile.write_text(json.dumps({'plugins': {'alarms': False, 'airplay': True}}), encoding='utf-8')
            published = []
            stop_ev = asyncio.Event()

            class _Dummy:
                sync_plugins_now = Client.sync_plugins_now
                _sync_external_plugins = Client._sync_external_plugins
                cancel_internal_say = Client.cancel_internal_say

                def __init__(self):
                    self._internal_say_gen = 0
                    self._internal_say_tags = {}
                    self._plugins_watch_sig = None
                    self._plugins_watch_at = 0.0
                    self.airplay_state = None
                    self.ring = {'items': [{'label': '起床闹钟'}], 'closing': False, 'stop': stop_ev}
                    self.events = types.SimpleNamespace(publish=lambda name, data: published.append((name, data)))

            d = _Dummy()
            d._internal_say_playing = True
            d._internal_say_tag = 'timer_alarm'
            d.audio = types.SimpleNamespace(player=mock.Mock())
            with mock.patch.dict(os.environ, {'THINKSMART_PLUGINS_FILE': str(pfile)}):
                asyncio.run(self._run_sync_check(d, stop_ev, published))
            self.assertEqual(len(published), 1)
            d.audio.player.trim.assert_not_called()

    @staticmethod
    async def _run_sync_check(d, stop_ev, published):
        # A slower HTTP response may still describe the state before a second editor saved.
        d.sync_plugins_now({'alarms': True, 'airplay': True}, sync_airplay=True)
        assert len(published) == 1
        assert published[0][1]['flags']['alarms'] is False
        assert stop_ev.is_set() is True
        # Subsequent _sync_external_plugins with unchanged mtime must NOT publish a duplicate event
        await d._sync_external_plugins(100.0)
        assert len(published) == 1

    @unittest.skipIf(aiohttp is None, 'aiohttp required')
    def test_music_settings_expiry_and_relogin_with_cached_profile(self):
        try:
            from thinksmart_client import settings_api
        except (ImportError, OSError):
            self.skipTest('settings_api dependencies unavailable locally')

        async def run():
            account = {'user_profile': {'userId': 'fixture', 'nickname': 'test', 'isVip': True},
                       'subsonic': {}, 'nas_sources': {}}
            async def music_status(_request):
                return web.json_response(account)
            async def sleep_session(_request):
                return web.json_response({})
            music = web.Application()
            music.router.add_get('/api/music/status', music_status)
            music.router.add_get('/api/music/sleep_session', sleep_session)
            async with TestServer(music) as srv:
                with mock.patch.object(settings_api, "MUSIC", str(srv.make_url("/")).rstrip("/")):
                    app = web.Application()
                    settings_api.register(app, types.SimpleNamespace(cfg={}), lambda _r: True)
                    async with TestClient(TestServer(app)) as cli:
                        headers = {}
                        for state, expected in (('expired', False), ('ok', True), ('expired', False),
                                                ('soon', True), ('none', False)):
                            account['login_health'] = {'state': state}
                            if state == 'none':
                                account['user_profile']['isVip'] = False
                            async with cli.get('/api/settings?part=music', headers=headers) as resp:
                                self.assertEqual(resp.status, 200, state)
                                data = (await resp.json())['music']
                                self.assertIs(data['logged_in'], expected, state)
                                self.assertIs(data['vip'], expected, state)
                                self.assertIs(data['login_expired'], state == 'expired')
                                self.assertIs(data['public_only'], state == 'none')
                                headers = {'If-None-Match': resp.headers['ETag']}

        asyncio.run(run())

    @unittest.skipIf(aiohttp is None, 'aiohttp required')
    def test_settings_api_read_study_disabled_short_circuits(self):
        try:
            from thinksmart_client import settings_api
        except ImportError:
            self.skipTest('settings_api dependencies unavailable locally')

        async def _run():
            with tempfile.TemporaryDirectory() as td:
                pfile = Path(td) / 'plugins.json'
                pfile.write_text(json.dumps({'plugins': {'study': False}}), encoding='utf-8')
                app = web.Application()
                fake_client = types.SimpleNamespace(
                    cfg={'hub_http': 'http://127.0.0.1:19999'},
                    volume=50, alarm_volume=70, alarm_tone='coffee',
                    keys=types.SimpleNamespace(mic_on=True), state='idle',
                    health=lambda: {'audio': True, 'hub': True},
                )
                settings_api.register(app, fake_client, lambda _r: True)
                srv = TestServer(app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    with mock.patch.dict(os.environ, {'THINKSMART_PLUGINS_FILE': str(pfile)}):
                        r = await cli.get('/api/settings?part=study')
                        self.assertEqual(r.status, 200)
                        j = await r.json()
                        self.assertEqual(j['study'], {'disabled': True})
                finally:
                    await cli.close()

        asyncio.run(_run())


class Round2OtaAuditTests(unittest.TestCase):
    def test_build_local_status_clears_stale_check_message(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            conf = root / 'ota.json'
            sdir = root / 'state'
            bdir = root / 'backups'
            sdir.mkdir(parents=True, exist_ok=True)
            bdir.mkdir(parents=True, exist_ok=True)
            ota.atomic_write_json(sdir / 'installed.json', {'version': 'v1.0.1', 'commit': 'b' * 40})
            ota.atomic_write_json(sdir / 'state.json', {
                'busy': False, 'state': 'idle', 'progress': 0,
                'message': '当前已是最新稳定版 (v1.0.1)',
                'check': {'local_commit': 'a' * 40, 'local_version': 'v1.0.1', 'message': '当前已是最新稳定版 (v1.0.1)'},
            })
            st = ota.build_local_status(conf, sdir, bdir)
            self.assertIsNone(st['check'])
            self.assertEqual(st['message'], '')

    def test_ota_atomic_copy_in_chowns_new_ubuntu_parent_dirs_and_restarted_health(self):
        ctl = _load_mod('ts_ota_ctl_r37', SYS_SBIN / 'thinksmart-ota-ctl')
        chowned = []
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            src = root / 'src.py'
            src.write_text('# hi\n', encoding='utf-8')
            dst = root / 'hub' / 'new_sub' / 'deep' / 'file.py'
            with mock.patch.object(ctl.os, 'geteuid', return_value=0), \
                    mock.patch.object(ctl, '_ubuntu_ids', return_value=(1000, 1000)), \
                    mock.patch.object(ctl.os, 'chown', side_effect=lambda p, u, g: chowned.append((str(p), u, g))), \
                    mock.patch.object(ctl.os, 'fchown'):
                ctl._atomic_copy_in(src, dst, 0o644, 'ubuntu')
            self.assertTrue(dst.is_file())
            self.assertIn((str(root / 'hub' / 'new_sub'), 1000, 1000), chowned)
            self.assertIn((str(root / 'hub' / 'new_sub' / 'deep'), 1000, 1000), chowned)

        # Verify _restart_modules returns restarted modules & apply_from_dev_dir passes them to health check
        ctl_src = (SYS_SBIN / 'thinksmart-ota-ctl').read_text(encoding='utf-8')
        self.assertIn('restarted_mods = _restart_modules(', ctl_src)
        self.assertIn('_post_update_health_check(touched_mods | restarted_mods', ctl_src)


class Round2NasAndFrontendTests(unittest.TestCase):
    def test_subsonic_plain_lyrics_cleaned_and_invalid_album_pl_ids_rejected(self):
        cfg = {'subsonic': {'enabled': True, 'url': 'http://192.168.50.10:4533', 'username': 'u', 'subsonic_password': 'pw'}}
        with mock.patch.object(subsonic, '_api_get_json', side_effect=[
            {'lyricsList': {'structuredLyrics': []}},
            {'lyrics': {'value': '<00:01.20>第一行 <00:02.00>无时间戳\n<00:05.00>   '}},
        ]):
            lrc = subsonic.get_lyrics(cfg, 's1', 'Artist', 'Title')
        self.assertEqual(len(lrc), 1)
        self.assertEqual(lrc[0]['text'], '第一行 无时间戳')
        self.assertTrue(lrc[0]['unsynced'])

        with mock.patch.object(subsonic, '_api_get_json') as mocked_get:
            self.assertEqual(subsonic.get_playlist_tracks(cfg, 'subsonic:album:../etc/passwd'), [])
            self.assertEqual(subsonic.get_playlist_tracks(cfg, 'subsonic:pl:a/b'), [])
            mocked_get.assert_not_called()

    @unittest.skipIf(aiohttp is None, 'aiohttp required')
    def test_qqmusic_stop_proc_revokes_nas_tickets_and_playlist_memo_keys(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmpdir:
                cfg_dir = Path(tmpdir) / 'qqcfg'
                cfg_dir.mkdir(parents=True, exist_ok=True)
                qqm = _load_mod('ts_qqm_r37_test', QQMUSIC_PY)
                qqm._QQ_CFG_DIR = cfg_dir
                qqm.CONFIG_PATH = cfg_dir / 'config.json'
                qqm.SESSION_PATH = cfg_dir / 'session.json'
                qqm._CFG_CACHE = None
                qqm._CFG_SIG = None
                qqm._SESSION_CFG_SIG = None
                qqm.save_config({'subsonic': {'enabled': False}})

                eng = qqm.QQMusicEngine()
                with eng._lock:
                    eng._active_nas_tickets.add('tkt-1')
                    with qqm._NAS_STREAM_LOCK:
                        qqm._NAS_STREAMS['tkt-1'] = ({}, 's1', 'lossless')
                    eng._stop_proc_locked()
                with qqm._NAS_STREAM_LOCK:
                    self.assertNotIn('tkt-1', qqm._NAS_STREAMS)

                app = qqm.make_app()
                srv = TestServer(app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    hdrs = {'Host': '127.0.0.1:8091'}
                    r1 = await cli.get('/api/music/playlists?qq=0&nas=1', headers=hdrs)
                    self.assertEqual(r1.status, 200)
                    et1 = r1.headers.get('ETag')
                    r2 = await cli.get('/api/music/playlists?qq=1&nas=0', headers=hdrs)
                    self.assertEqual(r2.status, 200)
                    r3 = await cli.get('/api/music/playlists?qq=0&nas=1', headers={**hdrs, 'If-None-Match': et1})
                    self.assertEqual(r3.status, 304)
                finally:
                    await cli.close()

        asyncio.run(_run())

    def test_frontend_js_syntax_and_r2_markers(self):
        app_js = CLIENT_APP_JS.read_text(encoding='utf-8')
        set_js = CLIENT_SET_JS.read_text(encoding='utf-8')
        qq_html = music_page(QQ_HTML)
        adm_html = ADMIN_HTML.read_text(encoding='utf-8')

        self.assertIn('ts-ota-changed', app_js)
        self.assertIn('ts-ota-changed', set_js)
        self.assertIn("emitPluginsChanged(", set_js)
        self.assertIn("otaAction === 'check'", set_js)
        self.assertIn('subsonic_seq', qq_html)
        self.assertIn('_otaReqAction', adm_html)

        try:
            import gi
            gi.require_version('JavaScriptCore', '4.1')
            from gi.repository import JavaScriptCore
        except Exception:
            JavaScriptCore = None
        if JavaScriptCore is not None:
            ctx = JavaScriptCore.Context.new()
            mode = JavaScriptCore.CheckSyntaxMode.SCRIPT
            for name, text in (('v2/app.js', app_js), ('v2/settings.js', set_js)):
                _res, exc = ctx.check_syntax(text, len(text.encode('utf-8')), mode, name, 1)
                self.assertIsNone(exc, f'{name} JS syntax error: {exc}')
            for hname, htext in (('qqmusic/index.html', qq_html), ('admin/index.html', adm_html)):
                for i, m in enumerate(re.finditer(r'<script[^>]*>([\s\S]*?)</script>', htext)):
                    code = m.group(1).strip()
                    if code:
                        _res, exc = ctx.check_syntax(code, len(code.encode('utf-8')), mode, f'{hname}#{i}', 1)
                        self.assertIsNone(exc, f'{hname}#{i} JS syntax error: {exc}')


if __name__ == '__main__':
    unittest.main(verbosity=2)

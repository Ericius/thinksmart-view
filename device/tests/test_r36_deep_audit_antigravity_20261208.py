#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for R36 deep audit of Plugin Center, OTA Auto-Update, and NAS Subsonic Music (2026-12-08)."""
from __future__ import annotations

import asyncio
import ast
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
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
HOME_PY = (DEV_DIR / 'home' / 'thinksmart-home.py') if IS_REPO else Path('/usr/local/bin/thinksmart-home.py')
INTERCOM_PY = (DEV_DIR / 'intercom' / 'thinksmart-intercom.py') if IS_REPO else Path('/usr/local/bin/thinksmart-intercom.py')
QQMUSIC_PY = (DEV_DIR / 'qqmusic' / 'thinksmart-qqmusic.py') if IS_REPO else Path('/usr/local/bin/thinksmart-qqmusic.py')
QQ_HTML = (DEV_DIR / 'qqmusic' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-qqmusic/index.html')
OVERLAY_JS = (DEV_DIR / 'monitor' / 'web' / 'home_overlay.js') if IS_REPO else Path('/usr/local/share/thinksmart-monitor/home_overlay.js')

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


class PluginDeepAuditTests(unittest.TestCase):
    def test_plugins_lite_and_overlay_boot_query(self):
        web_src = (CLIENT_ROOT / 'thinksmart_client' / 'web.py').read_text(encoding='utf-8')
        overlay_src = OVERLAY_JS.read_text(encoding='utf-8')
        self.assertIn("if request.query.get('lite') == '1':", web_src)
        self.assertIn("fetch('/api/plugins?lite=1'", overlay_src)
        self.assertIn("app.router.add_post('/api/voice/say', internal_voice_say)", web_src)
        self.assertIn("_plugins.plugin_for_nav_page", web_src)

    def test_external_plugins_sync_and_disabled_alarm_handling(self):
        alarms_src = (CLIENT_ROOT / 'thinksmart_client' / 'alarms.py').read_text(encoding='utf-8')
        self.assertIn("want_pid = 'checkins' if lbl.startswith(('吃药提醒 · ', '[吃药提醒]')) else 'alarms'", alarms_src)
        self.assertIn("if not _plugins.is_plugin_enabled(want_pid):", alarms_src)

        app_src = (CLIENT_ROOT / 'thinksmart_client' / 'app.py').read_text(encoding='utf-8')
        self.assertIn('async def _sync_external_plugins(self, now: float):', app_src)
        self.assertIn('async def say_internal(self, text: str', app_src)
        self.assertIn("http://127.0.0.1:8091/api/music/control", app_src)

    def test_plugin_ctl_parallel_systemctl_and_intercom_gating(self):
        ctl = _load_mod('ts_plugin_ctl_r36', SYS_SBIN / 'thinksmart-plugin-ctl')
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / 'plugins.json'
            with mock.patch.dict(os.environ, {'THINKSMART_PLUGINS_FILE': str(cfg), 'TS_PLUGIN_CTL_NO_SYSTEMCTL': '1'}):
                st = ctl.collect_status()
                self.assertTrue(st['ok'])
                self.assertCountEqual([item['id'] for item in st['plugins']], ctl.tp.PLUGIN_BY_ID)

        seen_scopes = []
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / 'plugins.json'

            def fake_query(scope, units):
                seen_scopes.append((scope, len(units)))
                return {u: {'ActiveState': 'active', 'UnitFileState': 'enabled', 'MainPID': '0'} for u in units}

            with mock.patch.dict(os.environ, {'THINKSMART_PLUGINS_FILE': str(cfg), 'TS_PLUGIN_CTL_NO_SYSTEMCTL': '0'}), \
                    mock.patch.object(ctl, '_no_systemctl', return_value=False), \
                    mock.patch.object(ctl, '_query_unit_properties', side_effect=fake_query):
                st_live = ctl.collect_status()
                self.assertTrue(st_live['ok'])
                self.assertEqual({s for s, _ in seen_scopes}, {'system', 'user'})

        intercom_src = INTERCOM_PY.read_text(encoding='utf-8')
        for fn in ('handle_alarms_get', 'handle_countdowns_get', 'handle_countdown_convert',
                   'handle_countdown_save', 'handle_countdown_pin', 'handle_countdown_delete'):
            m = re.search(rf'async def {fn}\(request\):\n(.*?)\n(?:async )?def ', intercom_src, re.S)
            self.assertIsNotNone(m, f'missing {fn}')
            self.assertIn('_plugin_enabled(', m.group(1))
        home_src = HOME_PY.read_text(encoding='utf-8')
        self.assertIn('async def _voice_say_internal(', home_src)
        for pid in ('focus', 'alarms', 'countdown', 'dict', 'fx', 'schedule', 'checkins', 'photos'):
            self.assertIn(f"_plg_on('{pid}')", home_src)

    @unittest.skipIf(aiohttp is None, 'aiohttp required (runs in device venv)')
    def test_client_web_routes_plugins_lite_navigate_and_voice_say(self):
        pkg_dir = CLIENT_ROOT / 'thinksmart_client'
        try:
            from thinksmart_client import web as client_web
        except ModuleNotFoundError:
            pkg = types.ModuleType('thinksmart_client')
            pkg.__path__ = [str(pkg_dir)]
            pkg.__version__ = '1.0.1'
            app_stub = types.ModuleType('thinksmart_client.app')
            app_stub.ROOT = CLIENT_ROOT
            app_stub.Client = object
            app_stub.local_ip = lambda: '127.0.0.1'
            alarms_stub = types.ModuleType('thinksmart_client.alarms')
            alarms_stub.TONES = ('chime',)
            alarms_stub.DEFAULT_TONE = 'chime'
            alarms_stub.VALID_WEEKDAYS = ()
            alarms_stub.describe_repeat = lambda *a, **k: ''
            net_stub = types.ModuleType('thinksmart_client.net_ctl')
            upd_stub = types.ModuleType('thinksmart_client.update')
            ast_stub = types.ModuleType('thinksmart_client.assistant')
            ast_stub.LIMITS = {}
            ast_stub.view = lambda _c: {}
            ast_stub.label_of = lambda w: str(w)
            with mock.patch.dict(sys.modules, {
                'thinksmart_client': pkg,
                'thinksmart_client.app': app_stub,
                'thinksmart_client.alarms': alarms_stub,
                'thinksmart_client.net_ctl': net_stub,
                'thinksmart_client.update': upd_stub,
                'thinksmart_client.assistant': ast_stub,
            }):
                from thinksmart_client import web as client_web  # noqa: F401
            # Re-bind real plugins/ota inside make_app even when stubs are cleaned up
            client_web._plugins = _load_mod('ts_client_plugins_r36', pkg_dir / 'plugins.py')

        class _FakeClient:
            def __init__(self):
                self.nav_calls = []
                self.say_calls = []
                self.cancel_calls = []
                self.state = 'idle'
                self.ring = None
                self.display = None
                self._http_sess = None
                self.events = type('E', (), {'queues': []})()
                self.cfg = {'hub_http': 'http://127.0.0.1:9', 'wake_words': []}

            def __getattr__(self, _name):
                async def _noop(*_a, **_k):
                    return {'ok': True}
                return _noop

            def navigate_screen(self, page='home', section=None, city=None, query=None):
                self.nav_calls.append(page)
                return {'page': page}

            async def say_internal(self, text, tag='', from_duck=False):
                self.say_calls.append((text, tag, from_duck))
                return True

            def cancel_internal_say(self, tag):
                self.cancel_calls.append(tag)
                return 1

        async def _run():
            with tempfile.TemporaryDirectory() as td:
                cfg = Path(td) / 'plugins.json'
                cfg.write_text(json.dumps({'version': 1, 'plugins': {'monitor': False}}), encoding='utf-8')
                plugins_mod._CACHE.update({'path': '', 'sig': None, 'flags': None})
                with mock.patch.dict(os.environ, {'THINKSMART_PLUGINS_FILE': str(cfg)}):
                    fc = _FakeClient()
                    app = client_web.make_app(fc, display_ctl=False)
                    srv = TestServer(app)
                    cli = TestClient(srv)
                    await cli.start_server()
                    try:
                        r_lite = await cli.get('/api/plugins?lite=1', headers={'Host': '127.0.0.1:8090'})
                        self.assertEqual(r_lite.status, 200)
                        j_lite = await r_lite.json()
                        self.assertTrue(j_lite['ok'])
                        self.assertTrue(j_lite['lite'])
                        self.assertFalse(j_lite['flags']['monitor'])

                        r_nav_blk = await cli.post('/api/navigate', headers={'Host': '127.0.0.1:8090', 'Origin': 'http://127.0.0.1:8090'}, json={'page': 'monitor'})
                        self.assertEqual(r_nav_blk.status, 409)
                        self.assertEqual(fc.nav_calls, [])

                        r_nav_ok = await cli.post('/api/navigate', headers={'Host': '127.0.0.1:8090', 'Origin': 'http://127.0.0.1:8090'}, json={'page': 'music'})
                        self.assertEqual(r_nav_ok.status, 200)
                        self.assertEqual(fc.nav_calls, ['music'])

                        r_say_nohdr = await cli.post('/api/voice/say', headers={'Host': '127.0.0.1:8090'}, json={'text': 'hello'})
                        self.assertEqual(r_say_nohdr.status, 403)

                        r_say_ok = await cli.post('/api/voice/say', headers={'Host': '127.0.0.1:8090', 'X-TS-Internal': '1'}, json={'text': '倒计时结束', 'tag': 'timer_alarm', 'from_duck': True})
                        self.assertEqual(r_say_ok.status, 200)
                        await asyncio.sleep(0.05)
                        self.assertEqual(fc.say_calls, [('倒计时结束', 'timer_alarm', True)])
                    finally:
                        plugins_mod._CACHE.update({'path': '', 'sig': None, 'flags': None})
                        await cli.close()

        asyncio.run(_run())


class OtaDeepAuditTests(unittest.TestCase):
    def test_failed_fourth_update_preserves_three_existing_backups(self):
        ctl = _load_mod('ts_ota_ctl_r36_1', SYS_SBIN / 'thinksmart-ota-ctl')
        with tempfile.TemporaryDirectory(prefix='ts_r36_bk_') as td:
            root = Path(td).resolve()
            sb = root / 'sysroot'
            home_p = sb / 'usr' / 'local' / 'bin' / 'thinksmart-home.py'
            home_p.parent.mkdir(parents=True, exist_ok=True)
            home_p.write_text('# v0\n', encoding='utf-8')
            env = {
                ota.OTA_CONF_ENV: str(root / 'etc' / 'ota.json'),
                ota.OTA_STATE_DIR_ENV: str(root / 'state'),
                ota.OTA_BACKUPS_DIR_ENV: str(root / 'backups'),
                'TS_OTA_NO_SYSTEMD': '1',
                'TS_OTA_ROOT': str(sb),
                'TS_OTA_SKIP_HEALTH': '1',
            }
            with mock.patch.dict(os.environ, env):
                for idx in (1, 2, 3):
                    dev = root / f'rel_{idx}' / 'device'
                    (dev / 'home').mkdir(parents=True, exist_ok=True)
                    (dev / 'home' / 'thinksmart-home.py').write_text(f'# v{idx}\n', encoding='utf-8')
                    st = ctl.apply_from_dev_dir(dev, {'version': f'v1.0.{idx}', 'commit': f'{idx}' * 40, 'channel': 'release'}, str(sb))
                    self.assertEqual(st['state'], 'idle')
                    time.sleep(0.02)
                self.assertEqual(len(ota.list_ota_backups()), 3)

                dev4 = root / 'rel_4' / 'device'
                (dev4 / 'home').mkdir(parents=True, exist_ok=True)
                (dev4 / 'home' / 'thinksmart-home.py').write_text('# v4 bad\n', encoding='utf-8')
                with mock.patch.dict(os.environ, {'TS_OTA_FORCE_HEALTH_FAIL': '1', 'TS_OTA_SKIP_HEALTH': '0'}):
                    st4 = ctl.apply_from_dev_dir(dev4, {'version': 'v1.0.4', 'commit': '4' * 40, 'channel': 'release'}, str(sb))
                self.assertTrue(st4['rolled_back'])
                self.assertEqual(home_p.read_text(encoding='utf-8'), '# v3\n')
                self.assertEqual(len(ota.list_ota_backups()), 3, 'all 3 previous valid backups must remain intact')

    def test_rollback_survives_intercom_call_active_and_subsonic_restarts_only_qqmusic(self):
        ctl = _load_mod('ts_ota_ctl_r36_2', SYS_SBIN / 'thinksmart-ota-ctl')
        calls = []

        def fake_sys(cmd, timeout=20):
            calls.append(tuple(cmd))
            if cmd[:2] == ['systemctl', 'is-enabled']:
                return 0, 'enabled', ''
            return 0, '', ''

        def fake_user(args, timeout=18):
            calls.append(('user',) + tuple(args))
            return 0, '', ''

        real_exists = os.path.exists

        def fake_exists(p):
            if str(p) == '/run/user/1000/intercom-call-active':
                return True
            if str(p) == '/run/user/1000/uxplay-mirroring-active':
                return False
            return real_exists(p)

        with mock.patch.object(ctl, '_no_systemd', return_value=False), \
                mock.patch.object(ctl, '_run_cmd', side_effect=fake_sys), \
                mock.patch.object(ctl, '_run_user_systemctl', side_effect=fake_user), \
                mock.patch.object(ctl, '_wait_port'), \
                mock.patch.object(ctl.os.path, 'exists', side_effect=fake_exists):
            with self.assertRaises(RuntimeError):
                ctl._restart_modules({'client'}, ['/opt/thinksmart/client/1.0.0-self/thinksmart_client/app.py'], '')
            # During rollback, intercom-call-active skips intercom/client gracefully and still restarts home
            ctl._restart_modules({'home', 'client'}, ['/usr/local/bin/thinksmart-home.py'], '', is_rollback=True)
            self.assertIn(('systemctl', 'restart', 'thinksmart-home.service'), calls)
            self.assertNotIn(('systemctl', 'restart', 'thinksmart-client.service'), calls)

            calls.clear()
            ctl._restart_modules(set(), ['/usr/local/bin/thinksmart_subsonic.py'], '')
            restarted = {c[2] for c in calls if len(c) >= 3 and c[:2] == ('systemctl', 'restart')}
            self.assertEqual(restarted, {'thinksmart-qqmusic.service'})

        ctl_src = (SYS_SBIN / 'thinksmart-ota-ctl').read_text(encoding='utf-8')
        self.assertIn('urllib.parse.quote(tag', ctl_src)
        self.assertIn('timeout=8', ctl_src)

        if IS_REPO and DEV_DIR is not None:
            sync_src = (DEV_DIR.parent / 'tools' / 'sync_device.py').read_text(encoding='utf-8')
            self.assertIn('SYNC_META = {repr(sync_meta)}', sync_src)
            sample_meta = {'version': 'v1.0.1', 'commit': 'a' * 40, 'short': 'aaaaaaa', 'subject': 's', 'worktree_dirty': True}
            ast.parse(f'SYNC_META = {repr(sample_meta)}\n')


class NasDeepAuditTests(unittest.TestCase):
    def test_lyrics_inline_tags_cleaned_and_plain_lyrics_unsynced(self):
        lrc = subsonic._parse_lrc_lines('[00:12.50]<00:12.50>今<00:12.80>天我 <00:13.10>寒夜里\n')
        self.assertEqual(lrc, [{'time': 12.5, 'text': '今天我 寒夜里'}])

        cfg = {'subsonic': {'enabled': True, 'url': 'http://192.168.50.10:4533', 'username': 'u', 'subsonic_password': 'pw'}}
        with mock.patch.object(subsonic, '_api_get_json', side_effect=[
            {'lyricsList': {'structuredLyrics': []}},
            {'lyrics': {'value': '第一句没有时间戳\n第二句也没有时间戳'}},
        ]):
            plain = subsonic.get_lyrics(cfg, 's1', 'Artist', 'Title')
        self.assertEqual(len(plain), 2)
        self.assertTrue(plain[0]['unsynced'])
        self.assertTrue(plain[1]['unsynced'])

    def test_get_playlists_returns_defensive_copies(self):
        subsonic.clear_caches()
        cfg = {'subsonic': {'enabled': True, 'url': 'http://192.168.50.10:4533', 'username': 'u', 'subsonic_password': 'pw'}}
        with mock.patch.object(subsonic, '_api_get_json', return_value={'playlists': {'playlist': [{'id': '1', 'name': 'Test', 'songCount': 3}]}}):
            p1, e1 = subsonic.get_playlists(cfg)
            self.assertIsNone(e1)
            p1[0]['name'] = 'MUTATED'
            p2, e2 = subsonic.get_playlists(cfg)
            self.assertIsNone(e2)
            self.assertNotEqual(p2[0]['name'], 'MUTATED')

    def test_qqmusic_frontend_js_decoupling_and_safety(self):
        html = music_page(QQ_HTML)
        self.assertIn('async function loadLibrary(', html)
        self.assertIn('loadingLibrary', html)
        self.assertIn('unsynced || tVal >= 90000', html)
        self.assertIn("plTracksCache.delete('subsonic:starred')", html)
        self.assertIn('(state.subsonic && state.subsonic.active) || (mySubsonicInfo && mySubsonicInfo.active)', html)

        qq_src = QQMUSIC_PY.read_text(encoding='utf-8')
        # The limiter and the NAS audio worker pool must have the same capacity.
        workers = re.search(r"nas_stream_io = .*ThreadPoolExecutor\(max_workers=(\d+)", qq_src)
        self.assertIsNotNone(workers)
        self.assertIn(f'nas_stream_limit = asyncio.Semaphore({workers[1]})', qq_src)
        self.assertIn('async with nas_stream_limit:', qq_src)
        self.assertIn('if ticket_id not in _NAS_STREAMS:', qq_src)
        self.assertIn('subsonic_cfg_lock = asyncio.Lock()', qq_src)
        self.assertIn('def _bump_fav_seq():', qq_src)

        set_src = (CLIENT_ROOT / 'thinksmart_client' / 'settings_api.py').read_text(encoding='utf-8')
        self.assertIn("if act not in ('save', 'test'):", set_src)

    @unittest.skipIf(aiohttp is None, 'aiohttp required (runs in device venv)')
    def test_qqmusic_fav_seq_bump_and_ticket_abort(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmpdir:
                cfg_dir = Path(tmpdir) / 'qqcfg'
                cfg_dir.mkdir(parents=True, exist_ok=True)
                qqm = _load_mod('ts_qqm_r36_test', QQMUSIC_PY)
                qqm._QQ_CFG_DIR = cfg_dir
                qqm.CONFIG_PATH = cfg_dir / 'config.json'
                qqm.SESSION_PATH = cfg_dir / 'session.json'
                qqm._CFG_CACHE = None
                qqm._CFG_SIG = None
                qqm._SESSION_CFG_SIG = None
                qqm.save_config({
                    'subsonic': {
                        'enabled': True, 'name': 'NAS音乐',
                        'url': 'http://192.168.50.10:4533', 'username': 'u', 'subsonic_password': 'pw',
                    }
                })
                app = qqm.make_app()
                srv = TestServer(app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    hdrs = {'Host': '127.0.0.1:8091'}
                    before_gen = qqm._DIR201_GEN
                    with mock.patch.object(qqm.subsonic, 'set_star', return_value={'ok': True, 'starred': True}):
                        r_fav = await cli.post('/api/music/fav', headers=hdrs, json={'mid': 'sub:s1', 'on': True})
                        self.assertEqual(r_fav.status, 200)
                    self.assertGreater(qqm._DIR201_GEN, before_gen)

                    class _FakeSlowStream:
                        def __init__(self):
                            self.status = 200
                            self.headers = {'Content-Type': 'audio/flac'}
                            self.closed = False
                            self.reads = 0

                        def read1(self, n):
                            self.reads += 1
                            if self.reads == 1:
                                qqm._NAS_STREAMS.pop('abort-tkt', None)
                                return b'ABCD'
                            return b'EFGH'

                        read = read1

                        def close(self):
                            self.closed = True

                    fake_src = _FakeSlowStream()
                    qqm._NAS_STREAMS['abort-tkt'] = ({'subsonic': {'enabled': True}}, 's1', 'lossless')
                    with mock.patch.object(qqm.subsonic, 'open_stream', return_value=fake_src):
                        r_st = await cli.get('/internal/nas-stream/abort-tkt', headers=hdrs)
                        self.assertEqual(r_st.status, 200)
                        body = b''
                        with contextlib.suppress(aiohttp.ClientError):
                            body = await r_st.read()
                    self.assertEqual(body, b'')
                    self.assertEqual(fake_src.reads, 1)
                    self.assertTrue(fake_src.closed)
                finally:
                    qqm._NAS_STREAMS.pop('abort-tkt', None)
                    await cli.close()

        asyncio.run(_run())


if __name__ == '__main__':
    unittest.main(verbosity=2)

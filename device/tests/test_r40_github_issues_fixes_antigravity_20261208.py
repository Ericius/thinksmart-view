#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for GitHub Issues #5, #8 (admin 8092 fallback), #9 (tutor configurable timeouts) & PR #10 (missing units)."""
from __future__ import annotations

import ast
import asyncio
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
REPO_ROOT = DEV_DIR.parent if DEV_DIR else None

CTL_PATH = (DEV_DIR / 'system' / 'sbin' / 'thinksmart-plugin-ctl') if IS_REPO else Path('/usr/local/sbin/thinksmart-plugin-ctl')
PLUGINS_PATH = (DEV_DIR / 'system' / 'bin' / 'thinksmart_plugins.py') if IS_REPO else Path('/usr/local/bin/thinksmart_plugins.py')
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
ADMIN_HTML = (DEV_DIR / 'admin' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-admin/index.html')
SETTINGS_JS = (DEV_DIR / 'xiaozhi-client' / 'web' / 'v2' / 'settings.js') if IS_REPO else Path('/opt/thinksmart/client/1.0.0-self/web/v2/settings.js')
V2_CSS = (DEV_DIR / 'xiaozhi-client' / 'web' / 'v2' / 'app.css') if IS_REPO else Path('/opt/thinksmart/client/1.0.0-self/web/v2/app.css')
TUTOR_PY = (DEV_DIR / 'tutor' / 'thinksmart-tutor.py') if IS_REPO else Path('/usr/local/bin/thinksmart-tutor.py')
INSTALL_SH = (DEV_DIR / 'install.sh') if IS_REPO else None
HUB_EXAMPLE_CFG = (
    (DEV_DIR / 'xiaozhi-hub' / 'main' / 'xiaozhi-server' / 'data' / '.config.example.yaml')
    if IS_REPO
    else Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/data/.config.example.yaml')
)


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    loader.exec_module(mod)
    return mod


class Issue5HubConfigExampleTests(unittest.TestCase):
    def test_hub_example_config_sanitized_and_git_tracked(self):
        self.assertTrue(HUB_EXAMPLE_CFG.is_file(), f'Missing {HUB_EXAMPLE_CFG}')
        txt = HUB_EXAMPLE_CFG.read_text(encoding='utf-8')
        self.assertIn('REPLACE_WITH_RANDOM_32_CHAR_SECRET', txt)
        self.assertIn('YOUR_DEEPSEEK_API_KEY', txt)
        self.assertNotIn('sk-', txt)

        if IS_REPO and REPO_ROOT is not None:
            r_ex = subprocess.run(
                ['git', '-C', str(REPO_ROOT), 'check-ignore', '-q', str(HUB_EXAMPLE_CFG)],
                capture_output=True, text=True, timeout=10,
            )
            self.assertNotEqual(r_ex.returncode, 0, '.config.example.yaml must NOT be gitignored')
            real_cfg = HUB_EXAMPLE_CFG.with_name('.config.yaml')
            r_real = subprocess.run(
                ['git', '-C', str(REPO_ROOT), 'check-ignore', '-q', str(real_cfg)],
                capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(r_real.returncode, 0, '.config.yaml MUST remain gitignored')

            assert INSTALL_SH is not None
            inst_txt = INSTALL_SH.read_text(encoding='utf-8')
            self.assertIn('_HUB_CFG_SRC', inst_txt)
            r_sh = subprocess.run(
                ['bash', '-n', '-s'],
                input=INSTALL_SH.read_bytes(),
                capture_output=True, timeout=10,
            )
            self.assertEqual(r_sh.returncode, 0, f"install.sh syntax error: {r_sh.stderr.decode('utf-8', 'replace')}")


class Pr10PluginCtlMissingUnitsTests(unittest.TestCase):
    def setUp(self):
        self.tp = _load_mod('thinksmart_plugins', PLUGINS_PATH)
        self.ctl = _load_mod('thinksmart_plugin_ctl_r40', CTL_PATH)
        self.mihomo = next(s for s in self.tp.PLUGIN_SPECS if s['id'] == 'mihomo')
        self.present: set[str] = set()
        self.active: set[str] = set()
        self.fail_show = False
        self.calls: list[tuple[str, list[str]]] = []
        self._orig_cmd = self.ctl._run_sys_cmd
        self._orig_no_sc = self.ctl._no_systemctl
        self._tmp = tempfile.TemporaryDirectory()
        self._orig_env = os.environ.get(self.tp.PLUGINS_FILE_ENV)
        self._orig_no_env = os.environ.get('TS_PLUGIN_CTL_NO_SYSTEMCTL')
        os.environ[self.tp.PLUGINS_FILE_ENV] = str(Path(self._tmp.name) / 'plugins.json')
        os.environ.pop('TS_PLUGIN_CTL_NO_SYSTEMCTL', None)
        self.ctl._run_sys_cmd = self._fake_sys_cmd
        self.ctl._no_systemctl = lambda: False

    def tearDown(self):
        self.ctl._run_sys_cmd = self._orig_cmd
        self.ctl._no_systemctl = self._orig_no_sc
        if self._orig_env is None:
            os.environ.pop(self.tp.PLUGINS_FILE_ENV, None)
        else:
            os.environ[self.tp.PLUGINS_FILE_ENV] = self._orig_env
        if self._orig_no_env is not None:
            os.environ['TS_PLUGIN_CTL_NO_SYSTEMCTL'] = self._orig_no_env
        self._tmp.cleanup()

    def _fake_sys_cmd(self, scope: str, args: list[str], timeout: int = 12):
        self.calls.append((scope, list(args)))
        verb = args[0] if args else ''
        units = [a for a in args if a.endswith('.service') or a.endswith('.socket')]
        if verb == 'show':
            if self.fail_show:
                return 1, '', 'dbus timeout'
            blocks = []
            for u in units:
                if u in self.present:
                    act = 'active' if u in self.active else 'inactive'
                    blocks.append(f'Id={u}\nActiveState={act}\nUnitFileState=enabled\nLoadState=loaded\nMainPID=0')
                else:
                    blocks.append(f'Id={u}\nActiveState=inactive\nUnitFileState=not-found\nLoadState=not-found\nMainPID=0')
            return 0, '\n\n'.join(blocks), ''
        if verb in ('enable', 'disable', 'unmask', 'is-active', 'is-enabled'):
            if any(u not in self.present for u in units):
                return 1, '', f'Unit {units[0]} not found.'
            return 0, '', ''
        return 0, '', ''

    def test_missing_unit_lifecycle(self):
        self.assertTrue(self.ctl._units_missing('system', ('mihomo.service',)))
        self.fail_show = True
        self.assertFalse(self.ctl._units_missing('system', ('mihomo.service',)))
        self.fail_show = False

        # Turning off missing unit is a safe no-op and persists enabled=False
        res = self.ctl.handle_request({'action': 'set', 'plugins': {'mihomo': False}})
        self.assertTrue(res['ok'], res)
        self.assertFalse(any(a and a[0] == 'disable' for _, a in self.calls))
        mi = next(p for p in res['plugins'] if p['id'] == 'mihomo')
        self.assertFalse(mi['enabled'])
        self.assertFalse(mi['installed'])

        # Turning on missing unit reports a clear not-installed message
        err = self.ctl._apply_unit_state(self.mihomo, True)
        self.assertIsNotNone(err)
        self.assertIn('未安装', err)

        # apply skips missing units cleanly
        app_res = self.ctl.handle_request({'action': 'apply'})
        self.assertTrue(app_res['ok'], app_res)

        # When present, missing is False
        self.present.add('mihomo.service')
        self.assertFalse(self.ctl._units_missing('system', ('mihomo.service',)))
        st2 = self.ctl.collect_status()
        mi2 = next(p for p in st2['plugins'] if p['id'] == 'mihomo')
        self.assertTrue(mi2['installed'])


class Issue8And9AdminAndTutorTests(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'thinksmart-tutor requires Linux fcntl')
    def test_tutor_resolve_llm_timeouts_and_prefs_reload(self):
        T = _load_mod('ts_tutor_r40', TUTOR_PY)
        t_text = T.resolve_llm_timeouts({}, has_image=False, use_mode='fast')
        self.assertEqual(t_text['first_token_s'], 22.0)
        self.assertEqual(t_text['first_content_s'], 52.0)

        t_img = T.resolve_llm_timeouts({}, has_image=True, use_mode='fast')
        self.assertGreaterEqual(t_img['first_token_s'], 60.0)
        self.assertGreaterEqual(t_img['first_content_s'], 110.0)
        self.assertGreaterEqual(t_img['http_total_s'], 240.0)
        self.assertGreaterEqual(t_img['chunk_idle_s'], 60.0)
        self.assertGreaterEqual(t_img['vision_bridge_s'], 110.0)

        r_slow = T.resolve_llm_timeouts({'llm_timeouts': {'image': {'first_content_s': 180}}}, has_image=True, use_mode='fast')
        self.assertEqual(r_slow['first_token_s'], 180.0)
        self.assertEqual(r_slow['sock_read_s'], 180.0)
        self.assertEqual(r_slow['chat_once_s'], 180.0)
        self.assertGreaterEqual(r_slow['http_total_s'], 190.0)

        custom_prefs = {
            'llm_timeouts': {
                'first_token_s': 40,
                'chunk_idle_s': 95,
                'text': {'first_content_s': 45, 'http_total_s': 85},
                'image': {'first_content_s': 180, 'http_total_s': 150, 'vision_bridge_s': 190},
            }
        }
        r_txt = T.resolve_llm_timeouts(custom_prefs, has_image=False, use_mode='fast')
        self.assertEqual(r_txt['first_token_s'], 40.0)
        self.assertEqual(r_txt['first_content_s'], 45.0)
        self.assertEqual(r_txt['chunk_idle_s'], 95.0)
        self.assertEqual(r_txt['sock_read_s'], 95.0)

        r_img = T.resolve_llm_timeouts(custom_prefs, has_image=True, use_mode='fast')
        self.assertEqual(r_img['first_token_s'], 40.0)
        self.assertEqual(r_img['first_content_s'], 180.0)
        self.assertEqual(r_img['http_total_s'], 190.0)  # enforced >= first_content_s + 10
        self.assertEqual(r_img['vision_bridge_s'], 190.0)

        tutor_src = TUTOR_PY.read_text(encoding='utf-8')
        self.assertIn('read_wait = max(0.05, rem_w)', tutor_src)
        self.assertIn('fb_wait = max(0.05, fb_rem_w)', tutor_src)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'prefs.json'
            p.write_text(json.dumps({'llm_timeouts': {'image': {'first_content_s': 165, 'http_total_s': 310}}}), encoding='utf-8')
            old_p = T.PREFS_PATH
            try:
                T.PREFS_PATH = p
                eng = object.__new__(T.TutorEngine)
                eng._prefs_tmo_sig = None
                eng._prefs_tmo_data = {}
                got = eng._llm_timeouts(has_image=True)
                self.assertEqual(got['first_content_s'], 165.0)
                self.assertEqual(got['http_total_s'], 310.0)
            finally:
                T.PREFS_PATH = old_p

    @unittest.skipIf(aiohttp is None, 'aiohttp required')
    def test_admin_monitor_off_skips_8092_and_saves_tutor_timeouts(self):
        tp = _load_mod('thinksmart_plugins', PLUGINS_PATH)
        A = _load_mod('ts_admin_r40', ADMIN_PY)
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / 'xz-hub/data').mkdir(parents=True)
            (t / 'xz-hub/config.yaml').write_text(
                'selected_module:\n  LLM: DeepSeekLLM\nLLM:\n  DeepSeekLLM:\n    type: openai\n    base_url: https://api.deepseek.com\n    model_name: deepseek-chat\n    api_key: YOUR_KEY\n',
                encoding='utf-8',
            )
            plg_p = t / 'plugins.json'
            plg_p.write_text(json.dumps({'version': 1, 'plugins': {'monitor': False}}), encoding='utf-8')
            old_plg_env = os.environ.get(tp.PLUGINS_FILE_ENV)
            os.environ[tp.PLUGINS_FILE_ENV] = str(plg_p)
            tp._CACHE.update({'path': '', 'sig': None, 'flags': None})

            saved = {k: getattr(A, k) for k in ('STATE_DIR', 'HUB_DIR', 'HUB_API', 'MONITOR_API', 'CLIENT_API', 'CLIENT_CFG', 'HOME_STATE', 'STUDY_STATE', 'TUTOR_STATE', 'MONITOR_STATE')}
            monitor_hits = []
            client_hits = []

            async def _run():
                m_app = web.Application()
                async def m_hit(req):
                    monitor_hits.append((req.method, req.path))
                    return web.json_response({'level': 50, 'auto': False, 'screen_on': True})
                m_app.router.add_route('*', '/{tail:.*}', m_hit)
                m_srv = TestServer(m_app)
                await m_srv.start_server()

                c_app = web.Application()
                async def c_disp(req):
                    client_hits.append((req.method, req.path))
                    if req.method == 'GET':
                        return web.json_response({'auto': False, 'level': 72, 'screen_on': True, 'sensor_ok': False})
                    return web.json_response({'ok': True, 'level': 75, 'auto': False, 'dimmed': False})
                async def c_other(req):
                    client_hits.append((req.method, req.path))
                    if req.path == '/events':
                        return web.Response(text='data: {"status":{"mic":true}}\n\n', content_type='text/event-stream')
                    return web.json_response({'ok': True})
                c_app.router.add_route('*', '/api/display', c_disp)
                c_app.router.add_route('*', '/api/display/preview', c_disp)
                c_app.router.add_route('*', '/{tail:.*}', c_other)
                c_srv = TestServer(c_app)
                await c_srv.start_server()

                try:
                    A.STATE_DIR = t / 'state'
                    A.HUB_DIR = t / 'xz-hub'
                    A.HUB_API = 'http://127.0.0.1:9'
                    A.MONITOR_API = f'http://127.0.0.1:{m_srv.port}'
                    A.CLIENT_API = f'http://127.0.0.1:{c_srv.port}'
                    A.CLIENT_CFG = t / 'client-cfg' / 'config.json'
                    A.HOME_STATE = t / 'home-state'
                    A.STUDY_STATE = t / 'study-state'
                    A.TUTOR_STATE = t / 'tutor-state'
                    A.MONITOR_STATE = t / 'mon-state'
                    for d in (A.STATE_DIR, A.HOME_STATE, A.STUDY_STATE, A.TUTOR_STATE, A.MONITOR_STATE):
                        d.mkdir(parents=True, exist_ok=True)
                    A.CLIENT_CFG.parent.mkdir(parents=True, exist_ok=True)
                    A.CLIENT_CFG.write_text(json.dumps({'wake_words': ['n ǐ h ǎo x iǎo zh ì @你好小智'], 'volume': 50}), encoding='utf-8')
                    (A.TUTOR_STATE / 'prefs.json').write_text(
                        json.dumps({'llm_timeouts': {'text': {'first_content_s': 48}}}), encoding='utf-8'
                    )

                    self.assertEqual(A._display_api_base(), A.CLIENT_API)
                    adm = A.Admin()
                    app = A.make_app(adm)
                    srv = TestServer(app)
                    cli = TestClient(srv)
                    await cli.start_server()
                    try:
                        origin = f'http://127.0.0.1:{srv.port}'
                        hdr = {'Origin': origin, 'X-TS-Admin': '1'}

                        rs = await cli.get('/admin/api/settings', headers=hdr)
                        self.assertEqual(rs.status, 200)
                        js = await rs.json()
                        self.assertEqual(js['device']['brightness'], 72)
                        self.assertEqual(js['llm']['tutor']['llm_timeouts']['image_first_content_s'], 110)

                        rw = await cli.post('/admin/api/settings/device', headers=hdr, json={'action': 'wake_screen', 'level': 65})
                        self.assertEqual(rw.status, 200)
                        self.assertEqual(monitor_hits, [], f'Disabled monitor must NOT be probed: {monitor_hits}')
                        self.assertTrue(any(p == '/api/display/preview' for _, p in client_hits))

                        rl = await cli.post('/admin/api/settings/llm', headers=hdr, json={
                            'vendor': 'deepseek',
                            'base_url': 'https://api.deepseek.com',
                            'model': 'deepseek-chat',
                            'api_key': 'sk-test-placeholder-key-1234',
                            'tutor': {
                                'fast_model': 'gpt-6.1-terra',
                                'deep_model': 'gpt-6.1-sol',
                                'backup_model': 'deepseek-chat',
                                'llm_timeouts': {'image_first_content_s': 150, 'image_http_total_s': 320, 'chunk_idle_s': 75},
                            },
                        })
                        self.assertEqual(rl.status, 200, await rl.text())
                        jl = await rl.json()
                        self.assertEqual(jl['llm']['tutor']['llm_timeouts'], {
                            'image_first_content_s': 150,
                            'image_http_total_s': 320,
                            'chunk_idle_s': 75,
                        })
                        saved_prefs = json.loads((A.TUTOR_STATE / 'prefs.json').read_text(encoding='utf-8'))
                        self.assertEqual(saved_prefs['llm_timeouts']['text']['first_content_s'], 48)
                        self.assertEqual(saved_prefs['llm_timeouts']['image']['first_content_s'], 150)
                        self.assertEqual(saved_prefs['llm_timeouts']['image']['first_token_s'], 150)
                        self.assertEqual(saved_prefs['llm_timeouts']['image']['http_total_s'], 320)
                        self.assertEqual(saved_prefs['llm_timeouts']['image']['vision_bridge_s'], 150)
                        self.assertEqual(saved_prefs['llm_timeouts']['image']['chat_once_s'], 150)
                    finally:
                        await cli.close()
                finally:
                    await m_srv.close()
                    await c_srv.close()

            try:
                asyncio.run(_run())
            finally:
                for k, v in saved.items():
                    setattr(A, k, v)
                if old_plg_env is None:
                    os.environ.pop(tp.PLUGINS_FILE_ENV, None)
                else:
                    os.environ[tp.PLUGINS_FILE_ENV] = old_plg_env
                tp._CACHE.update({'path': '', 'sig': None, 'flags': None})

    def test_admin_frontend_syntax_and_markers(self):
        adm_html = ADMIN_HTML.read_text(encoding='utf-8')
        # 12-22：三个秒数合成一个「最多等多久」；没动过它就不发，以前手填的秒数照旧
        for marker in ('id="tutWait"', 'image_first_content_s: w.s[0], image_http_total_s: w.s[1], chunk_idle_s: w.s[2]',
                       'k !== cfgUi.tutWait', '...tutWaitPatch(),', 'it.installed === false', '没装'):
            self.assertIn(marker, adm_html)
        self.assertNotIn('var(--ink)', adm_html)
        for st in re.finditer(r'<style[^>]*>(.*?)</style>', adm_html, re.S):
            for m in re.finditer(r'(\d+\.\d+)\s*px', st.group(1)):
                self.fail(f'Decimal px in admin index.html: {m.group(0)}')

        settings_js = SETTINGS_JS.read_text(encoding='utf-8')
        self.assertIn('it.installed === false', settings_js)
        self.assertIn('plg-miss', settings_js)
        v2_css = V2_CSS.read_text(encoding='utf-8')
        self.assertIn('.plg-miss', v2_css)
        for m in re.finditer(r'(\d+\.\d+)\s*px', v2_css):
            self.fail(f'Decimal px in v2 app.css: {m.group(0)}')

        for p in (CTL_PATH, ADMIN_PY, TUTOR_PY):
            ast.parse(p.read_text(encoding='utf-8'), filename=str(p))

        try:
            import gi
            gi.require_version('JavaScriptCore', '4.1')
            from gi.repository import JavaScriptCore
        except Exception:
            JavaScriptCore = None
        if JavaScriptCore is not None:
            ctx = JavaScriptCore.Context.new()
            mode = JavaScriptCore.CheckSyntaxMode.SCRIPT
            for i, m in enumerate(re.finditer(r'<script[^>]*>([\s\S]*?)</script>', adm_html)):
                code = m.group(1).strip()
                if code:
                    _r, exc = ctx.check_syntax(code, len(code.encode('utf-8')), mode, f'admin#{i}', 1)
                    self.assertIsNone(exc, f'admin#{i} JS syntax error: {exc}')
            _r2, exc2 = ctx.check_syntax(settings_js, len(settings_js.encode('utf-8')), mode, 'settings.js', 1)
            self.assertIsNone(exc2, f'settings.js JS syntax error: {exc2}')


if __name__ == '__main__':
    unittest.main(verbosity=2)

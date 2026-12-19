"""2026-12-01 Claude

1. 看图只走家里的 Mac：照片不改发到任何别的线路；Mac 不在线时讲题 / 伴写 / 学习陪伴直接提示「暂时用不了」。
2. QQ 音乐登录快到期 / 已过期：音乐页顶上提醒，晚上 7:30–9:00 语音提醒（每天最多一次）。

全部在临时目录里跑：不碰 /var/lib/thinksmart-tutor、/var/lib/thinksmart-study 和 QQ 音乐的真实配置，不出声、不开摄像头。
"""
import ast
import asyncio
import json
import os
import pathlib
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

E = os.environ.get
TUTOR = pathlib.Path(E('T1201_TUTOR', '/usr/local/bin/thinksmart-tutor.py'))
STUDY = pathlib.Path(E('T1201_STUDY', '/usr/local/bin/thinksmart-study.py'))
QQ = pathlib.Path(E('T1201_QQ', '/usr/local/bin/thinksmart-qqmusic.py'))
QQ_HTML = pathlib.Path(E('T1201_QQ_HTML', '/usr/local/share/thinksmart-qqmusic/index.html'))

TMP = tempfile.mkdtemp(prefix='t1201-', dir='/dev/shm' if os.path.isdir('/dev/shm') else None)
import atexit, shutil
atexit.register(shutil.rmtree, TMP, True)   # leave nothing behind in /dev/shm
for _d in ('tutor', 'tutor-share', 'study', 'qq'):
    os.makedirs(os.path.join(TMP, _d), mode=0o700, exist_ok=True)
os.environ.update({
    'TUTOR_STATE': os.path.join(TMP, 'tutor'),
    'TUTOR_SHARE': os.path.join(TMP, 'tutor-share'),
    'TUTOR_STUDY_CONFIG': os.path.join(TMP, 'study-config.json'),
    'TUTOR_STUDY_SECRET': os.path.join(TMP, 'study-secret'),
    'TUTOR_HUB_CFG': os.path.join(TMP, 'hub.json'),
    'STATE_DIRECTORY': os.path.join(TMP, 'study'),
    'QQMUSIC_CFG_DIR': os.path.join(TMP, 'qq'),
    'TUTOR_MAC_PROBE_TIMEOUT': '1.0',
    'STUDY_MAC_PROBE_TIMEOUT': '1.0',
})

REAL_FILES = [
    '/var/lib/thinksmart-tutor/history.json', '/var/lib/thinksmart-tutor/prefs.json',
    '/var/lib/thinksmart-study/config.json', '/home/ubuntu/.config/thinksmart-qqmusic/config.json',
]
REAL_DIRS = ['/var/lib/thinksmart-tutor/snaps', '/var/lib/thinksmart-study/log']


def _snapshot():
    snap = {}
    for f in REAL_FILES:
        try:
            st = os.stat(f)
            snap[f] = (st.st_mtime_ns, st.st_size)
        except OSError:
            snap[f] = None
    for d in REAL_DIRS:
        try:
            snap[d] = tuple(sorted(os.listdir(d)))
        except OSError:
            snap[d] = None
    snap['qq-remind'] = os.path.exists('/home/ubuntu/.config/thinksmart-qqmusic/login_remind.json')
    return snap


SNAP_BEFORE = _snapshot()


def _load_py_clean(name, path, strip_names=()):
    for d in (str(path.parent), '/usr/local/bin'):
        if d not in sys.path:
            sys.path.insert(0, d)
    tree = ast.parse(path.read_text('utf-8'), filename=str(path))
    body = []
    for node in tree.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and getattr(node.test.left, 'id', '') == '__name__':
            continue
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in strip_names for t in node.targets):
            continue
        body.append(node)
    tree.body = body
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    exec(compile(tree, str(path), 'exec'), mod.__dict__)
    return mod


def _write_private(path, text):
    tmp = f'{path}.tmp{os.getpid()}'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(text)
    os.replace(tmp, path)


def _closed_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


class _FakeHTTP:
    """A tiny local HTTP server: records every request; answers with a fixed status / body."""

    def __init__(self, status=200, body=b'{}'):
        outer = self
        self.status, self.body, self.requests = status, body, []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _answer(self):
                n = int(self.headers.get('Content-Length') or 0)
                outer.requests.append({'path': self.path, 'headers': {k.lower(): v for k, v in self.headers.items()},
                                       'body': self.rfile.read(n) if n else b''})
                self.send_response(outer.status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            do_POST = do_GET = _answer

        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


IMG_MSGS = [{'role': 'user', 'content': [{'type': 'text', 'text': '看看这道题'},
                                         {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,/9j/2Q=='}}]}]
TXT_MSGS = [{'role': 'user', 'content': '一加一等于几'}]
CLOUD = 'https://cloud.example.invalid/v1'


class TestTutorPhotosStayHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tut = _load_py_clean('t1201_tutor', TUTOR, strip_names=('eng', 'engine', 'app'))

    def _engine(self, mac_port, mac_host='127.0.0.1'):
        hub = {'selected_module': {'LLM': 'DeepSeekLLM'},
               'ASR': {'MacASR': {'base_url': f'http://{mac_host}:{mac_port}/asr/v1'}},
               'TTS': {'IndexStreamTTS': {'api_url': f'http://{mac_host}:{mac_port}/tts'}},
               'LLM': {'DeepSeekLLM': {'url': f'http://{mac_host}:{mac_port}/v1', 'api_key': 'k-mac', 'model_name': 'deepseek-v4.1-flash-sg'},
                       'OpenAILLM': {'url': f'http://{mac_host}:{mac_port}/v1', 'api_key': 'k-mac', 'model_name': 'gpt-6.1-terra'},
                       'ClaudeAPI': {'url': CLOUD, 'api_key': 'k-cloud', 'model_name': 'claude-haiku-5-5'}}}
        _write_private(os.environ['TUTOR_HUB_CFG'], json.dumps(hub))
        eng = self.tut.TutorEngine.__new__(self.tut.TutorEngine)
        eng._llm_cooldown_until = {}
        return eng

    def _with_session(self, eng, coro_fn):
        import aiohttp

        async def go():
            eng.http = aiohttp.ClientSession(trust_env=False)
            seen = []
            real_post = eng.http.post

            def rec_post(url, *a, **k):
                seen.append(str(url))
                return real_post(url, *a, **k)
            eng.http.post = rec_post
            try:
                return await coro_fn(), seen
            finally:
                await eng.http.close()
        return _run(go())

    def test_targets_for_photos_drop_other_routes(self):
        eng = self._engine(_closed_port())
        text_t = [t[0] for t in eng._iter_llm_targets('fast')]
        img_t = [t[0] for t in eng._iter_llm_targets('fast', images=True)]
        self.assertIn(CLOUD, text_t)          # text keeps its old route list
        self.assertNotIn(CLOUD, img_t)        # photos never get the cloud route
        self.assertTrue(img_t and all(u.startswith('http://127.0.0.1:') for u in img_t))

    def test_mac_hosts_come_from_voice_and_study_config(self):
        eng = self._engine(55511, mac_host='home-mac.example.net')
        _write_private(os.environ['TUTOR_STUDY_CONFIG'], json.dumps({'vision_url': 'http://study-mac.example.net:55511/x/study/v1'}))
        self.assertTrue(eng._is_mac_route('http://home-mac.example.net:55522/v1'))
        self.assertTrue(eng._is_mac_route('http://study-mac.example.net:1234/v1'))
        self.assertTrue(eng._is_mac_route('http://192.168.1.20:8045/v1'))
        self.assertFalse(eng._is_mac_route('https://api.anthropic.com/v1'))
        self.assertFalse(eng._is_mac_route(CLOUD))

    def test_mac_offline_photo_request_says_so_and_sends_nothing(self):
        eng = self._engine(_closed_port())
        t0 = time.monotonic()
        with self.assertRaises(self.tut.MacOfflineError) as cm:
            self._with_session(eng, lambda: eng._post_chat_once('fast', IMG_MSGS, timeout_s=10))
        self.assertEqual(str(cm.exception), self.tut.MAC_OFFLINE_MSG)
        self.assertLess(time.monotonic() - t0, 5.0)

    def test_mac_error_photo_never_falls_back_to_cloud(self):
        srv = _FakeHTTP(status=500, body=b'{"error":"boom"}')
        try:
            eng = self._engine(srv.port)
            seen_box = []

            async def call():
                try:
                    await eng._post_chat_once('fast', IMG_MSGS, timeout_s=8)
                except Exception as exc:   # noqa: BLE001
                    return exc
            (exc, seen) = self._with_session(eng, call)
            seen_box.extend(seen)
            self.assertIsInstance(exc, RuntimeError)
            self.assertNotIsInstance(exc, self.tut.MacOfflineError)   # Mac is reachable, it just errored
            self.assertTrue(seen_box)
            self.assertTrue(all('127.0.0.1' in u for u in seen_box), seen_box)
            self.assertTrue(srv.requests and all(b'image_url' in r['body'] for r in srv.requests))
        finally:
            srv.close()

    def test_text_requests_keep_the_old_fallback(self):
        srv = _FakeHTTP(status=500, body=b'{"error":"boom"}')
        try:
            eng = self._engine(srv.port)

            async def call():
                try:
                    await eng._post_chat_once('fast', TXT_MSGS, timeout_s=8)
                except Exception as exc:   # noqa: BLE001
                    return exc
            (_exc, seen) = self._with_session(eng, call)
            self.assertTrue(any(u.startswith(CLOUD) for u in seen), seen)
        finally:
            srv.close()

    def test_mac_ok_photo_request_works(self):
        body = json.dumps({'choices': [{'message': {'content': '好的，这是一道一元二次方程'}}]}).encode()
        srv = _FakeHTTP(status=200, body=body)
        try:
            eng = self._engine(srv.port)
            (out, seen) = self._with_session(eng, lambda: eng._post_chat_once('fast', IMG_MSGS, timeout_s=8))
            self.assertIn('一元二次方程', out)
            self.assertEqual(len(srv.requests), 1)
        finally:
            srv.close()

    def test_cowrite_gatekeeper_has_no_cloud_fallback(self):
        tut = self.tut
        _write_private(os.environ['TUTOR_STUDY_CONFIG'], json.dumps({'vision_url': f'http://127.0.0.1:{_closed_port()}/study/v1'}))
        _write_private(os.environ['TUTOR_STUDY_SECRET'], '00' * 32)
        cls = next(v for v in vars(tut).values() if isinstance(v, type) and '_call_gatekeeper' in vars(v))
        mon = cls.__new__(cls)
        mon.stats = {}
        mon.gate_engine = ''
        mon._study_cfg_sig = mon._study_sec_sig = None
        mon._study_cfg_url, mon._study_sec_bytes = '', None
        mon._make_gate_jpeg_sync = lambda b: b
        cloud_calls = []

        async def fake_post_chat_once(*a, **k):
            cloud_calls.append(a)
            return '{}'

        async def go():
            import aiohttp
            mon.eng = types.SimpleNamespace(http=aiohttp.ClientSession(trust_env=False), _post_chat_once=fake_post_chat_once)
            try:
                await mon._call_gatekeeper(b'\xff\xd8\xff\xd9', [], 'auto')
            finally:
                await mon.eng.http.close()
        with self.assertRaises(tut.MacOfflineError) as cm:
            _run(go())
        self.assertEqual(str(cm.exception), tut.MAC_OFFLINE_COWRITE_NOTE)
        self.assertEqual(cloud_calls, [])

    def test_source_contracts(self):
        src = TUTOR.read_text('utf-8')
        self.assertNotIn("self.gate_engine = 'cloud_fallback'", src)
        self.assertNotIn('fallback to fast cloud', src)
        i_chk = src.index('await self._ensure_mac_for_images(stream_targets)')
        i_say = src.index("tts_q.put_nowait(sess['steps'][0]['say'])", i_chk - 600)
        self.assertLess(i_chk, i_say)    # Mac checked before the intro is spoken
        self.assertIn("self._iter_llm_targets(use_mode, images=bool(image_bytes))", src)
        self.assertIn('self.last_note = MAC_OFFLINE_COWRITE_NOTE', src)
        self.assertEqual(_run(self._no_route()), self.tut.NO_MAC_ROUTE_MSG)

    async def _no_route(self):
        eng = self.tut.TutorEngine.__new__(self.tut.TutorEngine)
        try:
            await eng._ensure_mac_for_images([])
        except self.tut.MacOfflineError as exc:
            return str(exc)


class TestStudyNeedsMac(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.st = _load_py_clean('t1201_study', STUDY)

    def _companion(self, vision_url):
        st = self.st
        cfg = st.load_config()
        cfg.update(engine='mac', vision_url=vision_url, enabled=False, enabled_at=0)
        st.save_config(cfg)
        c = st.Companion()
        said = []
        c._announce = lambda text: said.append(text)
        c._in_quiet_night = lambda: False
        return c, said

    def test_reachable_probe(self):
        c, _ = self._companion('')
        self.assertTrue(_run(c.vision_reachable({'vision_url': ''})))
        self.assertFalse(_run(c.vision_reachable({'vision_url': f'http://127.0.0.1:{_closed_port()}/study/v1'})))
        srv = _FakeHTTP()
        try:
            self.assertTrue(_run(c.vision_reachable({'vision_url': f'http://127.0.0.1:{srv.port}/study/v1'})))
            self.assertEqual(srv.requests, [])   # only a TCP connect, nothing sent
        finally:
            srv.close()

    def _toggle(self, c, enabled):
        import aiohttp
        from aiohttp.test_utils import TestClient, TestServer

        async def go():
            client = TestClient(TestServer(self.st.app_for(c)))
            await client.start_server()
            try:
                r = await client.post('/api/study/toggle', json={'enabled': enabled})
                return r.status, await r.json()
            finally:
                await client.close()
                if getattr(c, 'session', None) is not None and not c.session.closed:
                    await c.session.close()
        return _run(go())

    def test_switch_on_refused_when_mac_offline(self):
        c, said = self._companion(f'http://127.0.0.1:{_closed_port()}/study/v1')
        status, j = self._toggle(c, True)
        self.assertEqual(status, 200)
        self.assertFalse(j['ok'])
        self.assertTrue(j.get('mac_offline'))
        self.assertEqual(j['error'], self.st.MAC_OFFLINE_SWITCH)
        self.assertFalse(j['enabled'])
        self.assertFalse(self.st.load_config()['enabled'])
        self.assertEqual(said, [self.st.MAC_OFFLINE_SWITCH])

    def test_switch_on_works_when_mac_online(self):
        srv = _FakeHTTP()
        try:
            c, said = self._companion(f'http://127.0.0.1:{srv.port}/study/v1')
            status, j = self._toggle(c, True)
            self.assertTrue(j['ok'])
            self.assertTrue(j['enabled'])
            self.assertEqual(said, [self.st.SWITCH_PHRASES['on']])
            status, j = self._toggle(c, False)
            self.assertFalse(j['enabled'])
        finally:
            srv.close()

    def test_lost_mid_session_said_once(self):
        st = self.st
        c, said = self._companion('http://127.0.0.1:9/study/v1')
        cfg = st.load_config()
        cfg.update(enabled=True, enabled_at=int(time.time()))
        st.save_config(cfg)
        n = c.burst_of(cfg)[0]

        async def snap(_cfg):
            return [b'\xff\xd8\xff\xd9'] * n, {}

        async def judge_down(*_a):
            raise ConnectionError('vision HTTP 502')
        c.snapshot = snap
        c.judge = judge_down
        c.media_busy = lambda: False
        r1 = _run(c._check(st.load_config(), True, False, c.generation))
        r2 = _run(c._check(st.load_config(), True, False, c.generation))
        self.assertTrue(str(r1.get('skip', '')).startswith('vision'))
        self.assertTrue(str(r2.get('skip', '')).startswith('vision'))
        self.assertEqual(said, [st.MAC_OFFLINE_PAUSE])

        said.clear()
        c.vision_down_logged = False

        async def judge_perm(*_a):
            raise PermissionError('missing study secret')
        c.judge = judge_perm
        _run(c._check(st.load_config(), True, False, c.generation))
        self.assertEqual(said, [])   # a config problem is not "Mac offline"
        cfg = st.load_config()
        cfg.update(enabled=False, enabled_at=0)
        st.save_config(cfg)


class TestQqLoginReminder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qq = _load_py_clean('t1201_qq', QQ, strip_names=('engine',))
        cls.cfg_path = pathlib.Path(os.environ['QQMUSIC_CFG_DIR']) / 'config.json'

    def setUp(self):
        self.qq.engine = types.SimpleNamespace(sleep_session=None)
        with self.qq._LOGIN_HEALTH_LOCK:
            self.qq._LOGIN_HEALTH.update(probe='unknown', checked=0.0, key='')
        with contextlib_suppress():
            self.qq.LOGIN_REMIND_PATH.unlink()
        self.said = []
        self.qq._say_local = lambda text: (self.said.append(text), True)[1]

    def _login(self, deadline_ts, key='mk-1'):
        ck = f'uin=1234567; qm_keyst={key}; psrf_access_token_expiresAt={int(deadline_ts)}; psrf_qqopenid=x'
        _write_private(str(self.cfg_path), json.dumps({'uin': '1234567', 'qm_keyst': key, 'cookies_str': ck}))

    @staticmethod
    def _at(y, mo, d, h=20, mi=0):
        return time.mktime((y, mo, d, h, mi, 0, 0, 0, -1))

    def test_states(self):
        qq = self.qq
        dl = self._at(2027, 1, 11, 22, 5)
        self._login(dl)
        h = qq.login_health(self._at(2027, 1, 8))
        self.assertEqual((h['state'], h['days_left'], h['deadline_text']), ('soon', 3, '1月11日'))
        self.assertEqual(qq.login_health(self._at(2026, 12, 1))['state'], 'ok')
        qq._login_probe_record('expired')
        self.assertEqual(qq.login_health(self._at(2026, 12, 1))['state'], 'expired')
        qq._login_probe_record('ok')
        h = qq.login_health(self._at(2027, 1, 12))
        self.assertEqual((h['state'], h['deadline']), ('ok', None))     # renewed: old date no longer shown
        with qq._LOGIN_HEALTH_LOCK:
            qq._LOGIN_HEALTH.update(probe='unknown', key='')
        self.assertEqual(qq.login_health(self._at(2027, 1, 12))['state'], 'expired')
        qq._login_probe_record('expired')
        self._login(self._at(2027, 3, 1), key='mk-2')                    # re-scan: old verdict dropped
        h = qq.login_health(self._at(2027, 1, 12))
        self.assertEqual((h['state'], h['probe'], h['checked']), ('ok', 'unknown', None))
        _write_private(str(self.cfg_path), json.dumps({'uin': '', 'qm_keyst': ''}))
        self.assertEqual(qq.login_health()['state'], 'none')

    def test_voice_schedule_soon(self):
        qq = self.qq
        self._login(self._at(2027, 1, 11, 22, 5))
        self.assertIn('还有 3 天到期（1月11日）', qq._login_remind_tick(self._at(2027, 1, 8, 19, 45)))
        self.assertEqual(qq._login_remind_tick(self._at(2027, 1, 8, 20, 30)), '')     # once a day
        self.assertEqual(qq._login_remind_tick(self._at(2027, 1, 9, 18, 0)), '')      # outside 19:30-21:00
        self.assertEqual(qq._login_remind_tick(self._at(2027, 1, 9, 19, 45)), '')     # 2 days left: not a say day
        self.assertIn('明天到期', qq._login_remind_tick(self._at(2027, 1, 10, 19, 31)))
        self.assertIn('今天到期', qq._login_remind_tick(self._at(2027, 1, 11, 20, 59)))
        self.assertEqual(len(self.said), 3)
        self.assertTrue(all('重新扫码' in s for s in self.said))

    def test_voice_schedule_expired_and_sleep(self):
        qq = self.qq
        self._login(self._at(2027, 1, 11, 22, 5))
        qq._login_probe_record('expired')
        self.qq.engine = types.SimpleNamespace(sleep_session={'label': '雨声'})
        self.assertEqual(qq._login_remind_tick(self._at(2027, 1, 12, 20, 0)), '')     # sleep session: quiet
        self.qq.engine = types.SimpleNamespace(sleep_session=None)
        for d in (12, 13, 14):
            self.assertIn('已经过期', qq._login_remind_tick(self._at(2027, 1, d, 20, 0)))
        self.assertEqual(qq._login_remind_tick(self._at(2027, 1, 15, 20, 0)), '')     # at most 3 evenings
        self.assertEqual(len(self.said), 3)

    def test_probe(self):
        qq = self.qq
        self._login(self._at(2027, 1, 11))
        with mock.patch.object(qq, '_qq_musicu_one', return_value=(0, {})):
            self.assertEqual(qq._qq_login_probe(), 'ok')
        with mock.patch.object(qq, '_qq_musicu_one', return_value=(1000, {})), \
                mock.patch.object(qq, '_refresh_musickey_from_cookies', return_value=False):
            self.assertEqual(qq._qq_login_probe(), 'expired')
        with mock.patch.object(qq, '_qq_musicu_one', side_effect=OSError('down')):
            self.assertEqual(qq._qq_login_probe(), 'unknown')
        qq._login_probe_record('unknown')
        self.assertEqual(qq._LOGIN_HEALTH['probe'], 'unknown')
        _write_private(str(self.cfg_path), json.dumps({'uin': '', 'qm_keyst': ''}))
        self.assertEqual(qq._qq_login_probe(), 'none')

    def test_say_goes_to_local_study_voice(self):
        qq = _load_py_clean('t1201_qq_say', QQ, strip_names=('engine',))
        srv = _FakeHTTP(status=200, body=b'{"ok":true}')
        try:
            qq.LOGIN_SAY_URL = f'http://127.0.0.1:{srv.port}/api/voice/say'
            self.assertTrue(qq._say_local('QQ 音乐登录明天到期'))
            req = srv.requests[0]
            self.assertEqual(req['path'], '/api/voice/say')
            self.assertEqual(req['headers'].get('x-ts-internal'), '1')
            self.assertEqual(json.loads(req['body'])['text'], 'QQ 音乐登录明天到期')
        finally:
            srv.close()

    def test_paused_status_revalidates_login_health(self):
        qq = self.qq
        health = dict(state='soon', probe='ok', checked=100, days_left=2,
                      deadline=1900000000, deadline_text='3月17日', logged_in=True)
        qq.engine.status = mock.Mock(side_effect=lambda **kw: {'playing': False})

        async def go():
            # Resolve the real route without starting playback, a listener or the login watcher.
            app = qq.make_app()
            status, = [r.handler for r in app.router.routes() if r.method == 'GET'
                       and r.resource.canonical == '/api/music/status']
            req = types.SimpleNamespace(query={'omit_heavy': '1'}, headers={})
            try:
                for update in ({}, {'checked': 200}, {'deadline': 1900000100}):
                    health.update(update)
                    resp = await status(req)
                    self.assertEqual(resp.status, 200, update)
                    self.assertEqual(json.loads(resp.body)['login_health'], health)
                    req.headers['If-None-Match'] = resp.headers['ETag']
                    self.assertEqual((await status(req)).status, 304)
            finally:
                app.freeze()
                await app.cleanup()

        with mock.patch.object(qq, 'login_health', side_effect=health.copy):
            _run(go())

    def test_page_and_routes(self):
        src = QQ.read_text('utf-8')
        self.assertIn("app.router.add_get('/api/music/login_health', login_health_ep)", src)
        self.assertIn('bg_tasks.append(asyncio.create_task(login_watcher()))', src)
        html = QQ_HTML.read_text('utf-8')
        self.assertIn('try { updateLoginWarn(st.login_health); } catch (e) {}', html)
        # The device can retain a profile after authorization expires. A cold
        # shortcut must not request a code before the first status response.
        view = html[html.index('function updateAccountUi('):html.index('function updateLoginWarn(')]
        self.assertLess(view.index('if (!accountStatusReady)'), view.index('startQr()'))
        self.assertIn("state.login_health?.state === 'expired'", view)
        self.assertIn('expired && dismissedExpiredAccount !== accSig', view)
        self.assertIn('!logged || forceShowLogin || renew', view)
        self.assertIn("expired ? '登录已过期'", view)
        self.assertIn("currentTab === 'account' && isPageActive()", view)
        cancel = html[html.index('function cancelSwitchAccount('):html.index('async function syncAccountPlaylists(')]
        self.assertIn('dismissedExpiredAccount = accSigOf(state.user_profile)', cancel)
        i = html.index('2026-12-01 Claude：QQ 登录快到期')
        block = html[i:html.index('</style>', i)]
        import re
        sizes = [int(x) for x in re.findall(r'font-size:(\d+)px', block)]
        weights = [int(x) for x in re.findall(r'font-weight:(\d+)', block)]
        self.assertTrue(sizes and min(sizes) >= 15, sizes)
        self.assertTrue(weights and set(weights) <= {400, 700}, weights)


class contextlib_suppress:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return exc[0] is not None and issubclass(exc[0], OSError)


class TestZZRealDataUntouched(unittest.TestCase):
    def test_real_files_unchanged(self):
        self.assertEqual(_snapshot(), SNAP_BEFORE)


if __name__ == '__main__':
    unittest.main(verbosity=1)

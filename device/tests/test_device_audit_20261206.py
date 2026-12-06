#!/opt/thinksmart-addons/venv/bin/python
"""Isolated CPU, HTTP and state tests for the December device audit."""
from __future__ import annotations

import asyncio
from contextlib import AsyncExitStack
import gzip
import importlib.util
import inspect
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer


ROOT = Path(__file__).resolve().parent.parent
if (ROOT / 'system/bin/thinksmart_http.py').is_file():
    sys.path[:0] = [str(ROOT / 'system/bin'), str(ROOT / 'vendor')]
else:
    sys.path.insert(0, '/usr/local/bin')

from thinksmart_http import accepts_gzip, etag_matches


def load_app_module(name):
    path = ROOT / name / f'thinksmart-{name}.py'
    if not path.is_file():
        path = Path('/usr/local/bin') / path.name
    spec = importlib.util.spec_from_file_location(f'audit_{name}', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class HttpNegotiationTests(unittest.TestCase):
    def test_explicit_gzip_exclusion_and_wildcard(self):
        self.assertTrue(accepts_gzip('GZIP, deflate, br'))
        self.assertTrue(accepts_gzip('*;q=0.3'))
        self.assertFalse(accepts_gzip('gzip;q=0, identity;q=1, *;q=1'))
        self.assertFalse(accepts_gzip('gzip;q=0.2, identity;q=0.9'))
        self.assertFalse(accepts_gzip('x-custom-gzip'))
        self.assertFalse(accepts_gzip('gzip;q=nan'))

    def test_etag_list_selects_the_representation(self):
        self.assertTrue(etag_matches('W/"two,three", W/"gzip-tag"', '"gzip-tag"'))
        self.assertTrue(etag_matches(' * ', '"gzip-tag"'))
        self.assertFalse(etag_matches('"plain-tag"', '"gzip-tag"'))


class RelayTests(unittest.IsolatedAsyncioTestCase):
    async def test_phone_pages_keep_upstream_variant_and_cache_tag(self):
        relay = load_app_module('intercom')
        raw = b'<p>This is an isolated phone page fixture.</p>' * 160
        compressed = gzip.compress(raw, mtime=0)

        async def asset(req):
            wraps_gzip = accepts_gzip(req.headers.get('Accept-Encoding'))
            tag = '"fixture-gz"' if wraps_gzip else '"fixture-raw"'
            hdr = {'Vary': 'Accept-Encoding', 'ETag': tag,
                   'Content-Security-Policy': "frame-ancestors 'none'"}
            if etag_matches(req.headers.get('If-None-Match'), tag):
                return web.Response(status=304, headers=hdr)
            if wraps_gzip:
                hdr['Content-Encoding'] = 'gzip'
            return web.Response(body=compressed if wraps_gzip else raw, headers=hdr, content_type='text/html')

        upstream = web.Application()
        upstream.router.add_get('/', asset)
        upstream.router.add_get('/api/tutor/mobile_asset/mobile.html', asset)
        async with AsyncExitStack() as stack:
            up = await stack.enter_async_context(TestServer(upstream))
            patches = mock.patch.multiple(relay, STUDY_PARENT=str(up.make_url('/')).rstrip('/'),
                                          TUTOR_API=str(up.make_url('/')).rstrip('/'))
            with patches:
                app = web.Application()
                app.router.add_get('/study/{tail:.*}', relay.handle_study)
                app.router.add_get('/tutor/{tail:.*}', relay.handle_tutor_mobile)
                client = await stack.enter_async_context(TestClient(TestServer(app), auto_decompress=False))
                for path in ('/study/', '/tutor/'):
                    with self.subTest(path=path):
                        async with client.get(path, headers={'Accept-Encoding': 'gzip'}) as response:
                            self.assertEqual(response.status, 200)
                            self.assertEqual(response.headers['ETag'], '"fixture-gz"')
                            self.assertEqual(response.headers['Content-Encoding'], 'gzip')
                            self.assertEqual(await response.read(), compressed)
                            self.assertIn("frame-ancestors 'self'", response.headers['Content-Security-Policy'])
                        async with client.get(path, headers={'Accept-Encoding': 'gzip', 'If-None-Match': '"fixture-gz"'}) as response:
                            self.assertEqual(response.status, 304)
                            self.assertEqual(response.headers['ETag'], '"fixture-gz"')
                        async with client.get(path, headers={'Accept-Encoding': 'gzip;q=0, identity',
                                                             'If-None-Match': '"fixture-gz"'}) as response:
                            self.assertEqual(response.status, 200)
                            self.assertNotIn('Content-Encoding', response.headers)
                            self.assertEqual(response.headers['ETag'], '"fixture-raw"')
                            self.assertEqual(await response.read(), raw)

    async def test_admin_slots_cover_time_before_headers_and_release_after_cancel(self):
        relay = load_app_module('intercom')
        pending = asyncio.Event()
        entered = asyncio.Queue()

        class Upstream:
            async def __aenter__(self):
                entered.put_nowait(None)
                await pending.wait()

            async def __aexit__(self, *_args):
                return False

        app = {relay.ADMIN_SESSION_KEY: types.SimpleNamespace(request=lambda *_a, **_k: Upstream())}
        request = types.SimpleNamespace(app=app, raw_path='/admin/', remote='127.0.0.1',
                                        method='GET', headers={'Host': '127.0.0.1:18091'}, body_exists=False)
        tasks = []
        try:
            for _ in range(24):
                tasks.append(asyncio.create_task(relay.handle_admin(request)))
            for _ in tasks:
                await asyncio.wait_for(entered.get(), 1)
            response = await asyncio.wait_for(relay.handle_admin(request), 0.3)
            self.assertEqual(response.status, 429)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        self.assertFalse(relay._ADMIN_HTTP_SLOTS)


class MedicineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = mock.patch.dict(os.environ, {'STATE_DIRECTORY': self.temp.name, 'HOME_CLIENT_URL': 'http://127.0.0.1:9'})
        env.start()
        self.addCleanup(env.stop)
        self.home = load_app_module('home')
        self.boot = asyncio.Event()
        self.retry = asyncio.Event()
        self.alarms = {}
        self.deleted = asyncio.Event()
        self.entered = asyncio.Event()
        self.allow_create = asyncio.Event()
        self.failed_deletes = 0
        self.create_id = 10
        test = self

        class Timers:
            def __getattr__(self, name):
                return getattr(asyncio, name)

            async def sleep(self, delay, *args):
                if delay == 2.5:
                    return await test.boot.wait()
                if delay == 15.0:
                    return await test.retry.wait()
                return await asyncio.sleep(delay, *args)

        async def fake_get(_session, url, *_args, **_kwargs):
            if url.endswith('/api/alarms'):
                return {'items': list(self.alarms.values())}
            return None

        async def fake_post(_session, url, body, *_args, **_kwargs):
            if url.endswith('/create'):
                self.entered.set()
                await self.allow_create.wait()
                self.create_id += 1
                aid = self.create_id
                self.alarms[aid] = {'id': aid, 'label': body['label']}
                return 200, {'item': self.alarms[aid]}
            if url.endswith('/delete'):
                if self.failed_deletes:
                    self.failed_deletes -= 1
                    return 503, {}
                self.alarms.pop(body['id'], None)
                self.deleted.set()
                return 200, {'ok': True}
            raise AssertionError(f'unexpected fixture request: {url}')

        self.home.asyncio = Timers()
        self.home._get_json = fake_get
        self.home._post_json = fake_post
        self.state_path = Path(self.temp.name) / 'med_checkins.json'
        self.state_path.write_text(json.dumps({'items': [], 'logs': {}}))
        self.state_path.chmod(0o600)
        app = self.home.make_app()
        boot_callback = next(cb for cb in app.on_startup if cb.__name__ == '_boot_med_alarm_reconcile')
        closure = inspect.getclosurevars(boot_callback).nonlocals
        self.lock = closure['checkin_lock']
        self.med_prefix = inspect.getclosurevars(closure['_sync_med_client_alarms']).nonlocals['MED_ALARM_PREFIX']
        self.client = TestClient(TestServer(app))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)
        self.headers = {'Host': '127.0.0.1:8095', 'Origin': 'http://127.0.0.1:8095'}

    async def test_reconcile_preserves_edit_committed_while_waiting(self):
        request = asyncio.create_task(self.client.post(
            '/api/home/checkins', headers=self.headers, json={'action': 'create', 'title': '测试提醒',
                                                           'times': ['09:30'], 'cyc': 'daily'}))
        try:
            await asyncio.wait_for(self.entered.wait(), 1)
            self.boot.set()

            async def waiting():
                while not self.lock._waiters:
                    await asyncio.sleep(0.001)

            await asyncio.wait_for(waiting(), 1)
            self.allow_create.set()
            async with await asyncio.wait_for(request, 1) as response:
                self.assertEqual(response.status, 200)
            async with self.lock:
                saved = json.loads(self.state_path.read_text())
                self.assertEqual(len(saved['items']), 1)
                self.assertEqual(len(self.alarms), 1)
        finally:
            if not request.done():
                request.cancel()
                await asyncio.gather(request, return_exceptions=True)

    async def test_failed_alarm_cleanup_retries_when_no_reminders_are_enabled(self):
        self.alarms[4] = {'id': 4, 'label': self.med_prefix + '旧提醒'}
        self.failed_deletes = 1
        self.retry.set()
        self.boot.set()
        await asyncio.wait_for(self.deleted.wait(), 1)
        self.assertEqual(self.alarms, {})


class MusicTests(unittest.TestCase):
    def test_pool_evicts_idle_origins_and_reuses_recent_socket(self):
        music = load_app_module('qqmusic')

        def close_connection(conn):
            conn.sock = None

        first = None
        last = None
        for i in range(20):
            conn = types.SimpleNamespace(sock=mock.MagicMock())
            conn.close = lambda conn=conn: close_connection(conn)
            music._return_http_connection(('https', f'music{i}.example', 443), conn)
            first = conn if first is None else first
            last = conn
        self.assertIsNone(first.sock)
        self.assertLessEqual(len(music._HTTP_CONN_POOL), music._HTTP_POOL_MAX_ORIGINS)
        self.assertIs(last, music._take_http_connection(('https', 'music19.example', 443), 2))
        last.sock.settimeout.assert_called_once_with(2)

    def test_prefetch_refreshes_old_url_but_keeps_concurrent_update(self):
        music = load_app_module('qqmusic')
        queue = [{'mid': 'now'}, {'mid': 'next', 'url': 'old', '_url_ts': -4000}]
        engine = types.SimpleNamespace(_lock=threading.Lock(), _gen=2, playing=True, paused=False,
                                       play_mode='loop', index=0, queue=queue, _cached_q_seq=5)
        with mock.patch.object(music, 'resolve_qq_vkey', return_value={'url': 'fresh', '_url_ts': 1}):
            music.QQMusicEngine._prefetch_next_track(engine, 2)
        self.assertEqual(queue[1]['url'], 'fresh')
        self.assertEqual(engine._cached_q_seq, 0)
        queue[1].update(url='old', _url_ts=-4000)

        def concurrent_resolution(*_a):
            queue[1].update(url='winner', _url_ts=3)
            return {'url': 'later', '_url_ts': 2}

        with mock.patch.object(music, 'resolve_qq_vkey', side_effect=concurrent_resolution):
            music.QQMusicEngine._prefetch_next_track(engine, 2)
        self.assertEqual(queue[1]['url'], 'winner')


if __name__ == '__main__':
    unittest.main()

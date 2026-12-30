#!/usr/bin/env python3
"""Tests for OpenSubsonic (Navidrome / Gonic / Subsonic) private music integration."""
from __future__ import annotations

import asyncio
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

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
QQMUSIC_PY = (DEV_DIR / 'qqmusic' / 'thinksmart-qqmusic.py') if IS_REPO else Path('/usr/local/bin/thinksmart-qqmusic.py')
QQ_HTML = (DEV_DIR / 'qqmusic' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-qqmusic/index.html')
OVERLAY_JS = (DEV_DIR / 'monitor' / 'web' / 'home_overlay.js') if IS_REPO else Path('/usr/local/share/thinksmart-monitor/home_overlay.js')
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
CLIENT_PARENT = (DEV_DIR / 'xiaozhi-client') if IS_REPO else Path('/opt/thinksmart/client/1.0.0-self')

for p in (str(SYS_BIN), str(CLIENT_PARENT)):
    if p not in sys.path:
        sys.path.insert(0, p)

import thinksmart_subsonic as subsonic

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page



def _load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


@contextmanager
def _allow_local_fake_server():
    forbidden = subsonic._is_forbidden_ip
    with mock.patch.object(subsonic, '_is_allowed_subsonic_host', return_value=True), \
         mock.patch.object(subsonic, '_is_forbidden_ip', side_effect=lambda ip: str(ip) != '127.0.0.1' and forbidden(ip)):
        yield


class _MockSubsonicServer:
    def __init__(self, password: str = 'secret123'):
        self.password = password
        self.starred = {'s1'}
        self.calls: list[tuple[str, dict]] = []
        srv_ref = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def do_GET(self):
                parsed = urlparse(self.path)
                qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                ep = parsed.path.rsplit('/rest/', 1)[-1]
                srv_ref.calls.append((ep, qs))

                u = qs.get('u', '')
                t = qs.get('t', '')
                s = qs.get('s', '')
                expected = hashlib.md5((srv_ref.password + s).encode('utf-8')).hexdigest()
                if u != 'nasuser' or not s or t != expected:
                    self._send_json({'subsonic-response': {
                        'status': 'failed',
                        'version': '1.16.1',
                        'error': {'code': 40, 'message': 'Wrong username or password'},
                    }})
                    return

                if ep == 'stream':
                    content = b'0123456789' * 4
                    requested = self.headers.get('Range')
                    if requested == 'bytes=2-5':
                        self.send_response(206)
                        self.send_header('Content-Range', f'bytes 2-5/{len(content)}')
                        content = content[2:6]
                    else:
                        self.send_response(200)
                    self.send_header('Content-Type', 'audio/flac')
                    self.send_header('Content-Length', str(len(content)))
                    self.end_headers()
                    self.wfile.write(content)
                elif ep == 'ping':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'type': 'navidrome',
                        'serverVersion': '0.53.3',
                        'openSubsonic': True,
                    }})
                elif ep == 'getPlaylists':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'playlists': {'playlist': [
                            {'id': 'pl-1', 'name': '家庭无损精选', 'songCount': 2, 'coverArt': 'pl-1'},
                        ]},
                    }})
                elif ep == 'getPlaylist':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'playlist': {'id': 'pl-1', 'name': '家庭无损精选', 'entry': [
                            {'id': 's1', 'title': '海阔天空', 'artist': 'Beyond', 'album': '乐与怒', 'duration': 326, 'suffix': 'flac', 'bitRate': 960, 'coverArt': 'al-1'},
                            {'id': 's2', 'title': '晴天', 'artist': '周杰伦', 'album': '叶惠美', 'duration': 269, 'suffix': 'mp3', 'bitRate': 320, 'coverArt': 'al-2'},
                        ]},
                    }})
                elif ep == 'getRandomSongs':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'randomSongs': {'song': [
                            {'id': 's2', 'title': '晴天', 'artist': '周杰伦', 'album': '叶惠美', 'duration': 269, 'suffix': 'mp3', 'bitRate': 320, 'coverArt': 'al-2'},
                        ]},
                    }})
                elif ep == 'getStarred2':
                    all_songs = {
                        's1': {'id': 's1', 'title': '海阔天空', 'artist': 'Beyond', 'album': '乐与怒', 'duration': 326, 'suffix': 'flac', 'bitRate': 960, 'coverArt': 'al-1'},
                        's2': {'id': 's2', 'title': '晴天', 'artist': '周杰伦', 'album': '叶惠美', 'duration': 269, 'suffix': 'mp3', 'bitRate': 320, 'coverArt': 'al-2'},
                    }
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'starred2': {'song': [all_songs[k] for k in sorted(srv_ref.starred) if k in all_songs]},
                    }})
                elif ep == 'getAlbumList2':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'albumList2': {'album': [
                            {'id': 'al-1', 'name': '乐与怒', 'artist': 'Beyond', 'songCount': 1, 'year': 1993, 'coverArt': 'al-1'},
                        ]},
                    }})
                elif ep == 'getAlbum':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'album': {'id': 'al-1', 'name': '乐与怒', 'song': [
                            {'id': 's1', 'title': '海阔天空', 'artist': 'Beyond', 'album': '乐与怒', 'duration': 326, 'suffix': 'flac', 'bitRate': 960, 'coverArt': 'al-1'},
                        ]},
                    }})
                elif ep == 'search3':
                    q = qs.get('query', '').lower()
                    pool = [
                        {'id': 's1', 'title': '海阔天空', 'artist': 'Beyond', 'album': '乐与怒', 'duration': 326, 'suffix': 'flac', 'bitRate': 960, 'coverArt': 'al-1'},
                        {'id': 's2', 'title': '晴天', 'artist': '周杰伦', 'album': '叶惠美', 'duration': 269, 'suffix': 'mp3', 'bitRate': 320, 'coverArt': 'al-2'},
                    ]
                    hits = [x for x in pool if q in x['title'].lower() or q in x['artist'].lower()]
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'searchResult3': {'song': hits},
                    }})
                elif ep == 'getLyricsBySongId':
                    if qs.get('id') == 's1':
                        self._send_json({'subsonic-response': {
                            'status': 'ok',
                            'version': '1.16.1',
                            'lyricsList': {'structuredLyrics': [{
                                'synced': True,
                                'line': [
                                    {'start': 12500, 'value': '今天我 寒夜里看雪飘过'},
                                    {'start': 21000, 'value': '怀着冷却了的心窝漂远方'},
                                ],
                            }]},
                        }})
                    else:
                        self._send_json({'subsonic-response': {'status': 'ok', 'version': '1.16.1', 'lyricsList': {}}})
                elif ep == 'getLyrics':
                    self._send_json({'subsonic-response': {
                        'status': 'ok',
                        'version': '1.16.1',
                        'lyrics': {'value': '[00:10.50]刮风这天 我试过握着你手'},
                    }})
                elif ep == 'star':
                    if qs.get('id'):
                        srv_ref.starred.add(qs['id'])
                    self._send_json({'subsonic-response': {'status': 'ok', 'version': '1.16.1'}})
                elif ep == 'unstar':
                    if qs.get('id'):
                        srv_ref.starred.discard(qs['id'])
                    self._send_json({'subsonic-response': {'status': 'ok', 'version': '1.16.1'}})
                elif ep == 'scrobble':
                    self._send_json({'subsonic-response': {'status': 'ok', 'version': '1.16.1'}})
                elif ep == 'getCoverArt':
                    png_1x1 = (
                        b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
                        b'\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00'
                        b'\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82'
                    )
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/png')
                    self.send_header('Content-Length', str(len(png_1x1)))
                    self.end_headers()
                    self.wfile.write(png_1x1)
                else:
                    self._send_json({'subsonic-response': {'status': 'failed', 'error': {'code': 70, 'message': 'not found'}}})

            def _send_json(self, obj: dict):
                raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        return f'http://127.0.0.1:{self.port}'

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_args):
        self.httpd.shutdown()
        self.httpd.server_close()


class SubsonicCoreTests(unittest.TestCase):
    def setUp(self):
        subsonic.clear_caches()

    def test_url_and_ssrf_validation(self):
        u1, e1 = subsonic.validate_subsonic_url('192.168.50.10:4533/rest/', resolve_dns=False)
        self.assertIsNone(e1)
        self.assertEqual(u1, 'http://192.168.50.10:4533')

        u2, e2 = subsonic.validate_subsonic_url('https://music.example.com/navidrome/rest', resolve_dns=False)
        self.assertIsNone(e2)
        self.assertEqual(u2, 'https://music.example.com/navidrome')

        self.assertTrue(subsonic._is_allowed_subsonic_host('192.168.50.10', resolve_dns=False))
        self.assertTrue(subsonic._is_allowed_subsonic_host('10.0.0.8', resolve_dns=False))
        self.assertTrue(subsonic._is_allowed_subsonic_host('100.64.1.2', resolve_dns=False))

        for bad in (
            'http://127.0.0.1:4533',
            'http://localhost:4533',
            'http://169.254.169.254/latest',
            'http://user:pw@192.168.50.10:4533',
            'ftp://192.168.50.10:21',
            'http://[::1]:4533',
        ):
            u_bad, e_bad = subsonic.validate_subsonic_url(bad, resolve_dns=False)
            self.assertIsNone(u_bad, f'Expected reject for {bad}')
            self.assertTrue(e_bad)

    def test_config_password_preservation(self):
        cfg1, err1 = subsonic.normalize_subsonic_config({
            'enabled': True,
            'name': '家里群晖',
            'url': '192.168.50.10:4533',
            'username': 'nasuser',
            'password': 'secret123',
            'raw_stream': True,
        })
        self.assertIsNone(err1)
        assert cfg1 is not None
        self.assertEqual(cfg1['url'], 'http://192.168.50.10:4533')
        self.assertEqual(cfg1['subsonic_password'], 'secret123')

        cfg2, err2 = subsonic.normalize_subsonic_config({'enabled': True, 'name': '群晖无损'}, cfg1)
        self.assertIsNone(err2)
        assert cfg2 is not None
        self.assertEqual(cfg2['name'], '群晖无损')
        self.assertEqual(cfg2['subsonic_password'], 'secret123')

        pub = subsonic.public_subsonic_config(cfg2)
        self.assertTrue(pub['active'])
        self.assertTrue(pub['has_password'])
        self.assertNotIn('subsonic_password', pub)
        self.assertNotIn('password', pub)
        result, error = subsonic.normalize_subsonic_config({'url': '192.168.50.11:4533'}, cfg1)
        self.assertIsNone(result)
        self.assertIsNotNone(error)
        disabled, error = subsonic.normalize_subsonic_config({'enabled': False, 'username': 'other'}, cfg1)
        self.assertIsNone(error)
        self.assertEqual(disabled['subsonic_password'], '')

    @unittest.skipIf(aiohttp is None, 'aiohttp required (runs in device venv)')
    def test_admin_backup_sanitizer_redacts_subsonic_password(self):
        cfg1, err1 = subsonic.normalize_subsonic_config({
            'enabled': True,
            'name': '群晖无损',
            'url': '192.168.50.10:4533',
            'username': 'nasuser',
            'password': 'secret123',
            'raw_stream': True,
        })
        self.assertIsNone(err1)
        admin_mod = _load_module('ts_admin_sub_test', ADMIN_PY)
        sanitized = admin_mod._sanitize_obj({'quality_level': 'lossless', 'subsonic': cfg1})
        self.assertNotIn('subsonic_password', sanitized['subsonic'])
        merged = admin_mod._merge_keep_secrets(sanitized, {'quality_level': 'hq', 'subsonic': cfg1})
        self.assertEqual(merged['subsonic']['subsonic_password'], 'secret123')

    def test_mock_opensubsonic_full_flow(self):
        with _MockSubsonicServer() as srv:
            cfg = {
                'enabled': True,
                'name': 'NAS音乐',
                'url': srv.base_url,
                'username': 'nasuser',
                'subsonic_password': 'secret123',
                'raw_stream': True,
            }
            with _allow_local_fake_server():
                res_ok = subsonic.ping(cfg)
                self.assertTrue(res_ok['ok'])
                self.assertEqual(res_ok['server_type'], 'navidrome')
                self.assertTrue(res_ok['open_subsonic'])

                res_bad = subsonic.ping({**cfg, 'subsonic_password': 'wrong'})
                self.assertFalse(res_bad['ok'])
                self.assertIn('用户名或密码错误', res_bad['error'])

                pls, err = subsonic.get_playlists(cfg)
                self.assertIsNone(err)
                self.assertEqual([p['id'] for p in pls], ['subsonic:random', 'subsonic:starred', 'subsonic:albums', 'subsonic:pl:pl-1'])

                tr_pl = subsonic.get_playlist_tracks(cfg, 'subsonic:pl:pl-1')
                self.assertEqual(len(tr_pl), 2)
                self.assertEqual(tr_pl[0]['mid'], 'sub:s1')
                self.assertEqual(tr_pl[0]['quality'], 'FLAC 无损')
                self.assertTrue(tr_pl[0]['is_subsonic'])
                self.assertEqual(tr_pl[0]['cover'], '/api/music/subsonic/cover/al-1')

                albs, a_err = subsonic.get_albums(cfg)
                self.assertIsNone(a_err)
                self.assertEqual(len(albs), 1)
                self.assertEqual(albs[0]['pl_id'], 'subsonic:album:al-1')
                self.assertEqual(len(subsonic.get_playlist_tracks(cfg, 'subsonic:album:al-1')), 1)

                hits = subsonic.search_songs(cfg, '晴天')
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]['mid'], 'sub:s2')

                lrc_sync = subsonic.get_lyrics(cfg, 's1', 'Beyond', '海阔天空')
                self.assertEqual(lrc_sync[0], {'time': 12.5, 'text': '今天我 寒夜里看雪飘过'})

                lrc_fb = subsonic.get_lyrics(cfg, 's2', '周杰伦', '晴天')
                self.assertEqual(lrc_fb[0], {'time': 10.5, 'text': '刮风这天 我试过握着你手'})

                self.assertTrue(subsonic.is_starred(cfg, 's1'))
                self.assertFalse(subsonic.is_starred(cfg, 's2'))
                self.assertTrue(subsonic.set_star(cfg, 's2', True)['ok'])
                self.assertTrue(subsonic.is_starred(cfg, 's2'))

                cov = subsonic.fetch_cover(cfg, 'al-1')
                self.assertIsNotNone(cov)
                self.assertEqual(cov[1], 'image/png')

                s_url = subsonic.build_stream_url(cfg, 's1', 'lossless')
                assert s_url is not None
                self.assertIn('format=raw', s_url)
                self.assertTrue(subsonic.is_valid_configured_stream_url(cfg, s_url))
                self.assertFalse(subsonic.is_valid_configured_stream_url(cfg, 'http://192.168.1.99:4533/rest/stream?id=s1'))
                transformed = subsonic.build_stream_url({**cfg, 'raw_stream': False}, 's1', 'lossless')
                self.assertNotIn('format=raw', transformed)


@unittest.skipIf(aiohttp is None, 'aiohttp required (runs in device venv)')
class QQMusicRouteAndSettingsTests(unittest.TestCase):
    def test_qqmusic_subsonic_http_routes(self):
        async def _run():
            with tempfile.TemporaryDirectory() as tmpdir:
                cfg_dir = Path(tmpdir) / 'qqcfg'
                cfg_dir.mkdir(parents=True, exist_ok=True)
                qqm = _load_module('ts_qqmusic_sub_test', QQMUSIC_PY)
                qqm._QQ_CFG_DIR = cfg_dir
                qqm.CONFIG_PATH = cfg_dir / 'config.json'
                qqm.SESSION_PATH = cfg_dir / 'session.json'
                qqm._CFG_CACHE = None
                qqm._CFG_SIG = None
                qqm._SESSION_CFG_SIG = None
                app = qqm.make_app()
                server = TestServer(app)
                client = TestClient(server)
                await client.start_server()
                try:
                    hdrs = {'Host': '127.0.0.1:8091'}
                    with _MockSubsonicServer() as srv, _allow_local_fake_server():
                        r_save = await client.post('/api/music/subsonic/config', headers=hdrs, json={
                            'enabled': True,
                            'name': '测试群晖',
                            'url': srv.base_url,
                            'username': 'nasuser',
                            'password': 'secret123',
                            'raw_stream': True,
                            'test': True,
                        })
                        self.assertEqual(r_save.status, 200)
                        js = await r_save.json()
                        self.assertTrue(js['ok'])
                        self.assertTrue(js['subsonic']['active'])
                        self.assertTrue(js['test']['ok'])

                        old_revision = qqm._SUBSONIC_CFG_SEQ
                        with mock.patch.object(qqm.os, 'replace', side_effect=OSError('test write failure')):
                            r_failed = await client.post('/api/music/subsonic/config', headers=hdrs, json={'name': '新名称'})
                            self.assertEqual(r_failed.status, 500)
                            self.assertFalse((await r_failed.json())['ok'])
                        current = await client.get('/api/music/subsonic/config', headers=hdrs)
                        self.assertEqual((await current.json())['subsonic']['name'], '测试群晖')
                        self.assertEqual(qqm._SUBSONIC_CFG_SEQ, old_revision)

                        with mock.patch.object(qqm, 'qq_user_playlists', return_value=[]), mock.patch.object(qqm, 'search_local', return_value=[]):
                            r_pl = await client.get('/api/music/playlists', headers=hdrs)
                            self.assertEqual(r_pl.status, 200)
                            jpl = await r_pl.json()
                            self.assertIn('usb_mounted', jpl)
                            self.assertIsInstance(jpl['usb_mounted'], bool)
                            self.assertTrue(jpl['subsonic']['ok'])
                            self.assertEqual(jpl['subsonic_playlists'][3]['id'], 'subsonic:pl:pl-1')
                            before = len(srv.calls)
                            rsp_qq = await client.get('/api/music/playlists?nas=0', headers=hdrs)
                            self.assertEqual((await rsp_qq.json())['subsonic_playlists'], [])
                            self.assertEqual(len(srv.calls), before)

                        ticket = '/internal/nas-stream/local-test-ticket'
                        async with client.get(ticket, headers=hdrs) as denied:
                            self.assertEqual(denied.status, 404)
                        qqm._NAS_STREAMS['local-test-ticket'] = (qqm.load_config(), 's1', 'lossless')
                        try:
                            async with client.get(ticket, headers={**hdrs, 'Range': 'bytes=2-5'}) as stream:
                                self.assertEqual(stream.status, 206)
                                self.assertEqual(stream.headers['Content-Range'], 'bytes 2-5/40')
                                self.assertEqual(await stream.read(), b'2345')
                        finally:
                            qqm._NAS_STREAMS.pop('local-test-ticket')

                        connected = threading.Event()
                        release_headers = threading.Event()
                        opened = []
                        open_stream = subsonic.open_stream

                        def slow_stream(*args):
                            upstream = open_stream(*args)
                            opened.append(upstream)
                            connected.set()
                            release_headers.wait(5)
                            return upstream

                        qqm._NAS_STREAMS['cancelled-ticket'] = (qqm.load_config(), 's1', 'lossless')
                        with mock.patch.object(subsonic, 'open_stream', side_effect=slow_stream):
                            pending_stream = asyncio.create_task(client.get('/internal/nas-stream/cancelled-ticket', headers=hdrs))
                            try:
                                self.assertTrue(await asyncio.to_thread(connected.wait, 2))
                            finally:
                                qqm._NAS_STREAMS.pop('cancelled-ticket')
                                release_headers.set()
                            cancelled = await pending_stream
                            self.assertEqual(cancelled.status, 404)
                            await cancelled.read()
                            self.assertTrue(opened[0].closed)

                        r_srch = await client.post('/api/music/search', headers=hdrs, json={'query': '海阔', 'source': 'subsonic'})
                        self.assertEqual(r_srch.status, 200)
                        jsr = await r_srch.json()
                        self.assertEqual(jsr['tracks'][0]['mid'], 'sub:s1')

                        r_alb = await client.get('/api/music/subsonic/albums', headers=hdrs)
                        self.assertEqual(r_alb.status, 200)
                        jalb = await r_alb.json()
                        self.assertEqual(jalb['albums'][0]['id'], 'al-1')

                        r_cov = await client.get('/api/music/subsonic/cover/al-1', headers=hdrs)
                        self.assertEqual(r_cov.status, 200)
                        self.assertEqual(r_cov.headers.get('Content-Type'), 'image/png')

                        r_fav = await client.get('/api/music/fav?mid=sub:s1', headers=hdrs)
                        self.assertEqual(r_fav.status, 200)
                        self.assertTrue((await r_fav.json())['liked'])

                        captured = []
                        def _fake_play_tracks(trks, idx, _open_ui=False):
                            captured.append((trks, idx))
                            return {'ok': True}
                        with mock.patch.object(qqm.engine, 'play_tracks', side_effect=_fake_play_tracks):
                            r_pt = await client.post('/api/music/play_tracks', headers=hdrs, json={
                                'index': 0,
                                'tracks': [{
                                    'mid': 'sub:s1',
                                    'subsonic_id': 's1',
                                    'title': '海阔天空',
                                    'artist': 'Beyond',
                                    'is_subsonic': True,
                                    'cover': '/api/music/subsonic/cover/al-1',
                                    'url': 'http://evil.invalid/leak',
                                }],
                            })
                            self.assertEqual(r_pt.status, 200)
                            self.assertTrue((await r_pt.json())['ok'])
                        self.assertEqual(len(captured), 1)
                        safe_tr = captured[0][0][0]
                        self.assertTrue(safe_tr['is_subsonic'])
                        self.assertEqual(safe_tr['subsonic_id'], 's1')
                        self.assertIsNone(safe_tr['url'])
                        self.assertEqual(safe_tr['cover'], '/api/music/subsonic/cover/al-1')

                        started = threading.Event()
                        respond = threading.Event()

                        def old_catalog(*_args):
                            started.set()
                            if not respond.wait(5):
                                raise TimeoutError('test refresh was not released')
                            return [{'id': 'old-list', 'name': '旧列表'}], None

                        with mock.patch.object(subsonic, 'get_playlists', side_effect=old_catalog):
                            pending = asyncio.create_task(client.get('/api/music/playlists?qq=0&refresh_nas=1', headers=hdrs))
                            try:
                                self.assertTrue(await asyncio.to_thread(started.wait, 2))
                                saved = await client.post('/api/music/subsonic/config', headers=hdrs, json={'name': '新名称'})
                                self.assertTrue((await saved.json())['ok'])
                            finally:
                                respond.set()
                            reply = await pending
                            self.assertEqual(reply.status, 409)
                            self.assertFalse((await reply.json())['ok'])

                        with mock.patch.object(subsonic, '_api_get_json', side_effect=RuntimeError('NAS disconnected')):
                            offline = await client.post('/api/music/search', headers=hdrs, json={'query': '歌曲', 'source': 'subsonic'})
                        self.assertEqual(offline.status, 502)
                        self.assertFalse((await offline.json())['ok'])
                finally:
                    await client.close()

        asyncio.run(_run())

    def test_settings_api_reads_and_proxies_subsonic(self):
        import types
        pkg_dir = CLIENT_PARENT / 'thinksmart_client'
        try:
            from thinksmart_client import settings_api
        except Exception:
            pkg = types.ModuleType('thinksmart_client')
            pkg.__path__ = [str(pkg_dir)]
            pkg.__version__ = '1.0.1'
            app_stub = types.ModuleType('thinksmart_client.app')
            app_stub.local_ip = lambda: '192.168.50.229'
            ast_stub = types.ModuleType('thinksmart_client.assistant')
            ast_stub.LIMITS = {}
            ast_stub.view = lambda _c: {}
            ast_stub.label_of = lambda w: str(w)
            with mock.patch.dict(sys.modules, {
                'thinksmart_client': pkg,
                'thinksmart_client.app': app_stub,
                'thinksmart_client.assistant': ast_stub,
            }):
                settings_api = _load_module('thinksmart_client.settings_api', pkg_dir / 'settings_api.py')

        async def _run():
            fake_sub = {
                'enabled': True, 'configured': True, 'active': True,
                'name': 'NAS音乐', 'url': 'http://192.168.50.10:4533',
                'username': 'nasuser', 'has_password': True, 'raw_stream': True,
            }
            m_app = web.Application()
            async def st(_req):
                return web.json_response({
                    'quality_level': 'lossless', 'max_cache_mb': 200,
                    'radio_audio_mode': 'hifi', 'play_mode': 'loop',
                    'user_profile': None, 'subsonic': fake_sub,
                })
            async def sl(_req):
                return web.json_response({'ok': True, 'sleep_volume': 25, 'wake': True, 'wake_time': '06:30'})
            async def sub_test(req):
                b = await req.json()
                return web.json_response({'ok': True, 'server_type': 'navidrome', 'server_version': '0.53.3', 'echo_url': b.get('url')})
            async def sub_cfg(req):
                b = await req.json()
                fake_sub['name'] = b.get('name') or fake_sub['name']
                return web.json_response({'ok': True, 'subsonic': fake_sub})
            m_app.router.add_get('/api/music/status', st)
            m_app.router.add_get('/api/music/sleep_session', sl)
            m_app.router.add_post('/api/music/subsonic/test', sub_test)
            m_app.router.add_post('/api/music/subsonic/config', sub_cfg)

            m_runner = web.AppRunner(m_app)
            await m_runner.setup()
            m_site = web.TCPSite(m_runner, '127.0.0.1', 0)
            await m_site.start()
            m_port = m_site._server.sockets[0].getsockname()[1]

            c_app = web.Application()
            fake_client = mock.MagicMock()
            fake_client.state = 'idle'
            fake_client.ring = False
            fake_client.cfg = {'hub_http': 'http://127.0.0.1:9', 'wake_words': []}
            settings_api.register(c_app, fake_client, lambda _req: True)
            c_runner = web.AppRunner(c_app)
            await c_runner.setup()
            c_site = web.TCPSite(c_runner, '127.0.0.1', 0)
            await c_site.start()
            c_port = c_site._server.sockets[0].getsockname()[1]

            try:
                with mock.patch.object(settings_api, 'MUSIC', f'http://127.0.0.1:{m_port}'):
                    async with aiohttp.ClientSession() as sess:
                        async with sess.get(f'http://127.0.0.1:{c_port}/api/settings?part=music') as r1:
                            self.assertEqual(r1.status, 200)
                            j1 = await r1.json()
                            self.assertEqual(subsonic.DEFAULT_SUBSONIC_CONFIG['name'], 'NAS音乐')
                            self.assertEqual(j1['music']['subsonic']['name'], 'NAS音乐')
                        async with sess.post(
                            f'http://127.0.0.1:{c_port}/api/settings/music/subsonic',
                            json={'action': 'save', 'enabled': True, 'name': '新NAS名', 'url': 'http://192.168.50.10:4533', 'username': 'nasuser'},
                        ) as r2:
                            self.assertEqual(r2.status, 200)
                            j2 = await r2.json()
                            self.assertTrue(j2['ok'])
                            self.assertEqual(j2['music']['subsonic']['name'], '新NAS名')
            finally:
                await c_runner.cleanup()
                await m_runner.cleanup()

        asyncio.run(_run())

    def test_dedicated_library_tab_and_overlay_deeplink(self):
        import re as _re
        html = music_page(QQ_HTML)
        overlay = OVERLAY_JS.read_text('utf-8')

        idx_radio = html.index('id="tabBtnRadio"')
        idx_lib = html.index('id="tabBtnLibrary"')
        idx_search = html.index('id="tabBtnSearch"')
        self.assertLess(idx_radio, idx_lib)
        self.assertLess(idx_lib, idx_search)

        for marker in (
            'id="viewLibrary"',
            'id="libWall"',
            'id="libPlaces"',
            "['local', '本机']",
            "['usb', 'U盘']",
            'id="libContentBox"',
            'function pickLibSort(k)',
            "openMusicSettings('music'",
            "library: '",
        ):
            self.assertIn(marker, html)

        self.assertIn("openUnifiedSettings(typeof d.section === 'string' && d.section ? d.section : true)", overlay)

        try:
            import gi
            gi.require_version('JavaScriptCore', '4.1')
            from gi.repository import JavaScriptCore
        except Exception:
            JavaScriptCore = None
        if JavaScriptCore is not None:
            ctx = JavaScriptCore.Context.new()
            for m in _re.finditer(r'<script[^>]*>([\s\S]*?)</script>', html):
                code = m.group(1).strip()
                if not code:
                    continue
                mode = JavaScriptCore.CheckSyntaxMode.SCRIPT
                _res, exc = ctx.check_syntax(code, len(code.encode('utf-8')), mode, 'qqmusic.html', 1)
                self.assertIsNone(exc, f'JS syntax error: {exc}')


if __name__ == '__main__':
    unittest.main()

#!/opt/thinksmart-addons/venv/bin/python
"""NAS 音乐多协议（飞牛音乐 fnOS Music & SMB 共享）自动化测试套件。"""
import hashlib
import http.server
import io
import json
import os
import pathlib
import stat
import struct
import sys
import threading
import unittest
import urllib.parse
from unittest import mock

REPO_DEVICE = pathlib.Path(__file__).resolve().parent.parent
SYS_BIN = pathlib.Path('/usr/local/bin') if pathlib.Path('/usr/local/bin/thinksmart_fnmusic.py').exists() else (REPO_DEVICE / 'system/bin')
if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))

import thinksmart_subsonic as ss
import thinksmart_fnmusic as fnm
import thinksmart_smb_music as smbm


class ConfigValidationTests(unittest.TestCase):
    def test_01_protocol_normalization_and_defaults(self):
        # Backward compat: omitted protocol defaults to subsonic
        norm, err = ss.normalize_subsonic_config({
            'enabled': True, 'url': 'http://192.168.1.10:4533', 'username': 'u', 'password': 'p',
        })
        self.assertIsNone(err)
        self.assertEqual(norm['protocol'], 'subsonic')

        # fnmusic requires url + user + password when enabled
        norm_fn, err_fn = ss.normalize_subsonic_config({
            'enabled': True, 'protocol': 'fnmusic', 'url': 'http://192.168.1.20:5666', 'username': 'alice', 'password': 'secret',
        })
        self.assertIsNone(err_fn)
        self.assertEqual(norm_fn['protocol'], 'fnmusic')
        pub_fn = ss.public_subsonic_config(norm_fn)
        self.assertTrue(pub_fn['active'])
        self.assertEqual(pub_fn['protocol'], 'fnmusic')

        # smb allows anonymous access (empty username & password) and normalizes UNC paths
        norm_smb, err_smb = ss.normalize_subsonic_config({
            'enabled': True, 'protocol': 'smb', 'url': r'\\192.168.1.30\Music\FLAC',
        })
        self.assertIsNone(err_smb)
        self.assertEqual(norm_smb['protocol'], 'smb')
        self.assertEqual(norm_smb['url'], 'smb://192.168.1.30/Music/FLAC')
        pub_smb = ss.public_subsonic_config(norm_smb)
        self.assertTrue(pub_smb['configured'])
        self.assertTrue(pub_smb['active'])

    def test_02_ssrf_and_invalid_inputs_rejected(self):
        _, err_bad_proto = ss.normalize_subsonic_config({'protocol': 'ftp', 'url': 'http://192.168.1.10'})
        self.assertIsNotNone(err_bad_proto)

        for bad_smb in (
            'smb://127.0.0.1/music',
            'smb://169.254.169.254/latest',
            'smb://192.168.1.10',  # missing share
            'smb://192.168.1.10/music/../secret',
            'http://192.168.1.10/music',
        ):
            norm, err = smbm.validate_smb_url(bad_smb, resolve_dns=False)
            self.assertIsNone(norm, bad_smb)
            self.assertIsNotNone(err, bad_smb)


class FnMusicEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.starred = {'g-1'}
        cls.tokens = ['tok-1', 'tok-2']
        cls.active_tok = 'tok-1'
        cls.login_count = 0

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                pass

            def _send_json(self, obj, status=200):
                raw = json.dumps(obj).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _check_auth(self):
                if 'authx' not in self.headers:
                    self._send_json({'code': 400, 'msg': 'missing authx'}, 400)
                    return False
                ck = self.headers.get('Cookie', '')
                if f'music-token={cls.active_tok}' not in ck:
                    self._send_json({'code': 99999, 'msg': 'invalid token'}, 401)
                    return False
                return True

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
                path = urllib.parse.urlsplit(self.path).path
                if path == '/music/api/v1/user/password-login':
                    cls.login_count += 1
                    expect_pw = hashlib.sha256(b'pw123').hexdigest()
                    if body.get('username') == 'demo' and body.get('password') == expect_pw:
                        cls.active_tok = cls.tokens[min(cls.login_count - 1, len(cls.tokens) - 1)]
                        self._send_json({'code': 0, 'data': {'userToken': cls.active_tok}})
                    else:
                        self._send_json({'code': 1001, 'msg': 'wrong credentials'}, 200)
                    return
                if not self._check_auth():
                    return
                if path == '/music/api/v1/favorite-track/create':
                    cls.starred.add(body.get('trackGUID'))
                    self._send_json({'code': 0, 'data': {}})
                elif path == '/music/api/v1/favorite-track/delete':
                    cls.starred.discard(body.get('trackGUID'))
                    self._send_json({'code': 0, 'data': {}})
                else:
                    self._send_json({'code': 404, 'msg': 'not found'}, 404)

            def do_GET(self):
                sp = urllib.parse.urlsplit(self.path)
                qs = urllib.parse.parse_qs(sp.query)
                if not self._check_auth():
                    return
                track = {
                    'guid': 'g-1', 'title': '晴天', 'duration': 269000,
                    'artists': [{'guid': 'ar-1', 'name': '周杰伦'}],
                    'album': {'guid': 'al-1', 'name': '叶惠美', 'coverId': 'cov-1'},
                    'audioSpec': {'format': 'flac', 'bitDepth': 24, 'sampleRate': 96000},
                }
                if sp.path == '/music/api/v1/track/list':
                    self._send_json({'code': 0, 'data': {'total': 1, 'list': [track]}})
                elif sp.path == '/music/api/v1/playlist/list':
                    self._send_json({'code': 0, 'data': {'list': [{'guid': 'pl-1', 'name': '驾驶歌单', 'coverId': 'cov-1', 'trackCount': 1}]}})
                elif sp.path == '/music/api/v1/playlist/batch-detail':
                    self._send_json({'code': 0, 'data': {'list': [{'guid': 'pl-1', 'trackCount': 1}]}})
                elif sp.path == '/music/api/v1/track/playlist-detail/list':
                    self._send_json({'code': 0, 'data': {'list': [track]}})
                elif sp.path == '/music/api/v1/album/list':
                    self._send_json({'code': 0, 'data': {'list': [{'guid': 'al-1', 'name': '叶惠美', 'artists': [{'name': '周杰伦'}], 'coverId': 'cov-1', 'trackCount': 11, 'releaseDate': '2003-07-31'}]}})
                elif sp.path == '/music/api/v1/favorite-track/list':
                    items = [track] if 'g-1' in cls.starred else []
                    self._send_json({'code': 0, 'data': {'total': len(items), 'list': items}})
                elif sp.path == '/music/api/v1/search/track':
                    self._send_json({'code': 0, 'data': {'list': [track] if '晴' in (qs.get('q', [''])[0]) else []}})
                elif sp.path == '/music/api/v1/lyric/list':
                    lrc = '[00:01.50]故事的小黄花\n[00:05.00]从出生那年就飘着\n[awlrc:BASE64STUFF]'
                    self._send_json({'code': 0, 'data': {'list': [{'isLRC': True, 'content': lrc}]}})
                elif sp.path == '/music/api/v1/static/cover':
                    png = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/png')
                    self.send_header('Content-Length', str(len(png)))
                    self.end_headers()
                    self.wfile.write(png)
                elif sp.path == '/music/api/v1/track/stream':
                    blob = b'0123456789ABCDEF'
                    rng = self.headers.get('Range', '')
                    if rng == 'bytes=4-9':
                        part = blob[4:10]
                        self.send_response(206)
                        self.send_header('Content-Type', 'audio/flac')
                        self.send_header('Content-Range', 'bytes 4-9/16')
                        self.send_header('Content-Length', str(len(part)))
                        self.end_headers()
                        self.wfile.write(part)
                    else:
                        self.send_response(200)
                        self.send_header('Content-Type', 'audio/flac')
                        self.send_header('Content-Length', str(len(blob)))
                        self.end_headers()
                        self.wfile.write(blob)
                else:
                    self._send_json({'code': 404, 'msg': 'not found'}, 404)

        cls.srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.port = cls.srv.server_address[1]
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def test_fnmusic_full_flow(self):
        ss.clear_caches()
        cfg = {
            'enabled': True, 'protocol': 'fnmusic', 'name': '飞牛',
            'url': f'http://127.0.0.1:{self.port}', 'username': 'demo', 'subsonic_password': 'pw123',
        }
        with mock.patch.object(ss, '_is_allowed_subsonic_host', return_value=True), mock.patch.object(ss, '_is_forbidden_ip', return_value=False):
            # Ping
            p = ss.ping(cfg)
            self.assertTrue(p['ok'], p)
            self.assertEqual(p['server_type'], '飞牛音乐')

            # Playlists + albums + search + tracks
            pls, err = ss.get_playlists(cfg)
            self.assertIsNone(err)
            self.assertTrue(any(x['id'] == 'subsonic:pl:pl-1' for x in pls))

            albs, err = ss.get_albums(cfg)
            self.assertIsNone(err)
            self.assertEqual(albs[0]['name'], '叶惠美')
            self.assertEqual(albs[0]['year'], 2003)

            trks, err = ss.search_songs_checked(cfg, '晴天')
            self.assertIsNone(err)
            self.assertEqual(len(trks), 1)
            self.assertEqual(trks[0]['mid'], 'sub:g-1')
            self.assertEqual(trks[0]['duration'], 269)
            self.assertIn('Hi-Res', trks[0]['quality'])

            # Lyrics strips [awlrc:...]
            lrc = ss.get_lyrics(cfg, 'g-1')
            self.assertEqual(len(lrc), 2)
            self.assertEqual(lrc[0]['text'], '故事的小黄花')

            # Star toggle
            self.assertTrue(ss.is_starred(cfg, 'g-1'))
            self.assertTrue(ss.set_star(cfg, 'g-1', False)['ok'])
            self.assertFalse(ss.is_starred(cfg, 'g-1'))

            # Cover + 206 Range stream
            cov = ss.fetch_cover(cfg, 'cov-1')
            self.assertIsNotNone(cov)
            self.assertEqual(cov[1], 'image/png')

            with ss.open_stream(cfg, 'g-1', 'lossless', byte_range='bytes=4-9') as resp:
                self.assertEqual(resp.status, 206)
                self.assertEqual(resp.read(), b'456789')


class SmbMusicTests(unittest.TestCase):
    def test_smb_scan_search_lrc_cover_and_range_stream(self):
        ss.clear_caches()
        # Fake SMB tree
        audio_bytes = b'fLaC' + b'\x86' + (0).to_bytes(3, 'big') + b'0123456789ABCDEF'
        lrc_bytes = '[00:02.00]海阔天空\n'.encode('utf-8')
        cover_bytes = b'\xff\xd8\xff\xe0' + b'\x00' * 16

        class FakeStat:
            def __init__(self, sz, is_dir=False):
                self.st_size = sz
                self.st_mode = stat.S_IFDIR if is_dir else stat.S_IFREG

        class FakeEntry:
            def __init__(self, name, sz=0, is_dir=False):
                self.name = name
                self._sz = sz
                self._is_dir = is_dir

            def is_dir(self, follow_symlinks=False):
                return self._is_dir

            def stat(self, follow_symlinks=False):
                return FakeStat(self._sz, self._is_dir)

        class FakeSmbClient:
            @staticmethod
            def stat(path, **kw):
                return FakeStat(0, is_dir=True)

            @staticmethod
            def scandir(path, **kw):
                if path.endswith('\\music'):
                    return [FakeEntry('Beyond', is_dir=True), FakeEntry('@eaDir', is_dir=True)]
                if path.endswith('\\music\\Beyond'):
                    return [
                        FakeEntry('01 - Beyond - 海阔天空.flac', sz=len(audio_bytes)),
                        FakeEntry('01 - Beyond - 海阔天空.lrc', sz=len(lrc_bytes)),
                        FakeEntry('cover.jpg', sz=len(cover_bytes)),
                    ]
                return []

            @staticmethod
            def open_file(path, mode='rb', **kw):
                if path.endswith('.lrc'):
                    return io.BytesIO(lrc_bytes)
                if path.endswith('cover.jpg'):
                    return io.BytesIO(cover_bytes)
                return io.BytesIO(audio_bytes)

        cfg = {'enabled': True, 'protocol': 'smb', 'name': '家庭SMB', 'url': 'smb://192.168.1.30/music'}
        with mock.patch.object(smbm, '_import_smbclient', return_value=FakeSmbClient):
            p = ss.ping(cfg)
            self.assertTrue(p['ok'], p)
            self.assertIn('已连通', p['server_version'])

            pls, err = ss.get_playlists(cfg)
            self.assertIsNone(err)
            self.assertTrue(any(x['name'] == 'Beyond' for x in pls))

            hits, err = ss.search_songs_checked(cfg, '海阔天空')
            self.assertIsNone(err)
            self.assertEqual(len(hits), 1)
            trk = hits[0]
            self.assertEqual(trk['artist'], 'Beyond')
            self.assertEqual(trk['title'], '海阔天空')
            self.assertEqual(trk['quality'], '无损 FLAC')

            lrc = ss.get_lyrics(cfg, trk['subsonic_id'])
            self.assertEqual(len(lrc), 1)
            self.assertEqual(lrc[0]['text'], '海阔天空')

            # Range 206 stream
            stream = ss.open_stream(cfg, trk['subsonic_id'], 'lossless', byte_range='bytes=8-13')
            try:
                self.assertEqual(stream.status, 206)
                self.assertEqual(stream.headers['Content-Range'], f'bytes 8-13/{len(audio_bytes)}')
                self.assertEqual(stream.read(), audio_bytes[8:14])
            finally:
                stream.close()

    def test_flac_embedded_picture_extraction(self):
        img = b'\x89PNG\r\n\x1a\nDATA'
        mime = b'image/png'
        pic_block = (
            struct.pack('>II', 3, len(mime)) + mime
            + struct.pack('>I', 0)  # desc len
            + struct.pack('>IIII', 100, 100, 24, 0)
            + struct.pack('>I', len(img)) + img
        )
        flac = b'fLaC' + bytes([0x80 | 6]) + len(pic_block).to_bytes(3, 'big') + pic_block
        got = smbm._extract_flac_picture(flac)
        self.assertEqual(got, (img, 'image/png'))

    def test_embedded_svg_cover_rejected_and_ota_restart_map(self):
        import importlib.machinery
        import importlib.util

        svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        mime = b'image/svg+xml'
        pic_block = (
            struct.pack('>II', 3, len(mime)) + mime
            + struct.pack('>I', 0)
            + struct.pack('>IIII', 100, 100, 24, 0)
            + struct.pack('>I', len(svg)) + svg
        )
        flac_svg = b'fLaC' + bytes([0x80 | 6]) + len(pic_block).to_bytes(3, 'big') + pic_block
        self.assertIsNone(smbm._extract_flac_picture(flac_svg))

        apic_body = b'\x00image/svg+xml\x00\x03\x00' + svg
        apic_hdr = b'APIC' + struct.pack('>I', len(apic_body)) + b'\x00\x00' + apic_body
        tag_len = len(apic_hdr)
        syncsafe = bytes([(tag_len >> 21) & 0x7F, (tag_len >> 14) & 0x7F, (tag_len >> 7) & 0x7F, tag_len & 0x7F])
        id3_svg = b'ID3\x03\x00\x00' + syncsafe + apic_hdr
        self.assertIsNone(smbm._extract_id3_picture(id3_svg))

        ctl_path = pathlib.Path('/usr/local/sbin/thinksmart-ota-ctl')
        if not ctl_path.is_file():
            ctl_path = REPO_DEVICE / 'system' / 'sbin' / 'thinksmart-ota-ctl'
        loader = importlib.machinery.SourceFileLoader('ts_ota_ctl_nas_test', str(ctl_path))
        spec = importlib.util.spec_from_loader('ts_ota_ctl_nas_test', loader)
        ctl = importlib.util.module_from_spec(spec)
        loader.exec_module(ctl)
        self.assertEqual(ctl._SHARED_LIB_MODS['/usr/local/bin/thinksmart_fnmusic.py'], {'qqmusic'})
        self.assertEqual(ctl._SHARED_LIB_MODS['/usr/local/bin/thinksmart_smb_music.py'], {'qqmusic'})


if __name__ == '__main__':
    unittest.main(verbosity=2)

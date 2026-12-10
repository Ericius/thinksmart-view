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

    def test_smb_url_edges_guest_signing_utf16_id3_and_416_range(self):
        ss.clear_caches()
        # UNC '#' preservation, percent-decoding, query/fragment & empty-user rejection, IPv6 support
        self.assertEqual(
            smbm.validate_smb_url(r'\\192.168.1.30\Music\Folder#1', resolve_dns=False),
            ('smb://192.168.1.30/Music/Folder#1', None),
        )
        self.assertEqual(
            smbm.validate_smb_url('smb://192.168.1.30/Music/My%20Songs/%E6%99%B4%E5%A4%A9', resolve_dns=False),
            ('smb://192.168.1.30/Music/My Songs/晴天', None),
        )
        self.assertEqual(
            smbm.validate_smb_url('smb://[fd00::1]/music/sub', resolve_dns=False),
            ('smb://[fd00::1]/music/sub', None),
        )
        for bad_url in (
            'smb://@192.168.1.30/music',
            'smb://192.168.1.30/music?a=1',
            'smb://192.168.1.30/music#frag',
        ):
            norm, err = smbm.validate_smb_url(bad_url, resolve_dns=False)
            self.assertIsNone(norm, bad_url)
            self.assertIsNotNone(err, bad_url)

        # ID3v2.3 UTF-16LE APIC description containing null bytes inside UTF-16 code units
        png = b'\x89PNG\r\n\x1a\n' + b'X' * 24
        desc_utf16le = b'\xff\xfe' + 'Front'.encode('utf-16-le') + b'\x00\x00'
        apic_body = b'\x01image/png\x00\x03' + desc_utf16le + png
        apic_hdr = b'APIC' + struct.pack('>I', len(apic_body)) + b'\x00\x00' + apic_body
        tlen = len(apic_hdr)
        syncsafe = bytes([(tlen >> 21) & 0x7F, (tlen >> 14) & 0x7F, (tlen >> 7) & 0x7F, tlen & 0x7F])
        id3 = b'ID3\x03\x00\x00' + syncsafe + apic_hdr
        self.assertEqual(smbm._extract_id3_picture(id3), (png, 'image/png'))

        # Guest signing disabled + HTTP 416 out-of-range SMB stream
        audio_bytes = b'fLaC' + b'\x86' + (0).to_bytes(3, 'big') + b'0123456789ABCDEF'
        stat_calls = []

        class FakeStat:
            def __init__(self, is_dir, size, ino):
                self.st_mode = (stat.S_IFDIR if is_dir else stat.S_IFREG) | 0o644
                self.st_size = size
                self.st_ino = ino

        class FakeEntry:
            def __init__(self, name, path, is_dir, size, ino):
                self.name = name
                self.path = path
                self._dir = is_dir
                self._stat = FakeStat(is_dir, size, ino)
                self.smb_info = type('Info', (), {'file_attributes': 0, 'file_id': ino})()
            def is_dir(self, follow_symlinks=False):
                return self._dir
            def is_file(self, follow_symlinks=False):
                return not self._dir
            def stat(self, follow_symlinks=False):
                return self._stat

        class FakeCtx:
            def __init__(self, items):
                self._items = items
            def __enter__(self):
                return iter(self._items)
            def __exit__(self, *a):
                return False

        class FakeSmb:
            class ClientConfig:
                def __init__(self, **kw):
                    self.skip_dfs = kw.get('skip_dfs', False)
            @staticmethod
            def stat(unc, **kw):
                stat_calls.append(kw)
                if unc.rstrip('\\') == r'\\192.168.1.30\Music':
                    return FakeStat(True, 0, 1)
                if unc == r'\\192.168.1.30\Music\track.flac':
                    return FakeStat(False, len(audio_bytes), 11)
                raise FileNotFoundError(unc)
            @staticmethod
            def scandir(unc, **_kw):
                if unc.rstrip('\\') == r'\\192.168.1.30\Music':
                    return FakeCtx([FakeEntry('track.flac', r'\\192.168.1.30\Music\track.flac', False, len(audio_bytes), 11)])
                raise FileNotFoundError(unc)
            @staticmethod
            def open_file(unc, **_kw):
                if unc == r'\\192.168.1.30\Music\track.flac':
                    return io.BytesIO(audio_bytes)
                raise FileNotFoundError(unc)

        guest_cfg = {'enabled': True, 'protocol': 'smb', 'name': 'NAS', 'url': 'smb://192.168.1.30/Music', 'username': '', 'subsonic_password': ''}
        auth_cfg = {'enabled': True, 'protocol': 'smb', 'name': 'NAS', 'url': 'smb://192.168.1.30/Music', 'username': 'alice', 'subsonic_password': 'pw'}
        kw_guest = smbm._smb_kwargs(guest_cfg, 445, 6.0)
        self.assertIs(kw_guest.get('require_signing'), False)
        self.assertEqual(kw_guest.get('username'), 'Guest')
        self.assertEqual(kw_guest.get('password'), '')
        kw_auth = smbm._smb_kwargs(auth_cfg, 445, 6.0)
        self.assertIs(kw_auth.get('require_signing'), False)
        self.assertEqual(kw_auth.get('username'), 'alice')

        with mock.patch.object(smbm, '_import_smbclient', return_value=FakeSmb), \
             mock.patch.object(ss, '_is_allowed_subsonic_host', return_value=True), \
             mock.patch.object(ss, '_is_forbidden_ip', return_value=False):
            pg = smbm.ping(guest_cfg)
            self.assertTrue(pg['ok'], pg)
            self.assertTrue(stat_calls)
            self.assertTrue(all(
                kw.get('require_signing') is False and kw.get('username') == 'Guest' and isinstance(kw.get('connection_cache'), dict)
                for kw in stat_calls
            ))
            self.assertEqual(len(smbm._POOLS), 0)

            songs, err = smbm.search_songs_checked(guest_cfg, 'track')
            self.assertIsNone(err)
            self.assertEqual(len(songs), 1)
            with smbm.open_stream(guest_cfg, songs[0]['subsonic_id'], byte_range='bytes=9999-') as r416:
                self.assertEqual(r416.status, 416)
                self.assertEqual(r416.headers.get('Content-Range'), f'bytes */{len(audio_bytes)}')


class FnMusicEdgeAndSecurityTests(unittest.TestCase):
    def test_fnmusic_base_url_error_list_and_stream_200_token_retry(self):
        self.assertEqual(fnm._base_url_of('http://192.168.1.20:5666/fnos/'), 'http://192.168.1.20:5666/fnos')
        ss.clear_caches()
        state = {'logins': 0, 'active': 'tok-a', 'stream_calls': 0}

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass
            def _json(self, obj, status=200):
                raw = json.dumps(obj).encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                body = json.loads(self.rfile.read(n).decode('utf-8')) if n else {}
                if urllib.parse.urlsplit(self.path).path == '/music/api/v1/user/password-login':
                    if body.get('password') != hashlib.sha256(b'pw123').hexdigest():
                        self._json({'code': 1001, 'msg': 'bad pw'}, 200)
                        return
                    state['logins'] += 1
                    state['active'] = 'tok-a' if state['logins'] == 1 else 'tok-b'
                    self._json({'code': 0, 'data': {'userToken': state['active']}})
                    return
                self._json({'code': 404}, 404)
            def do_GET(self):
                sp = urllib.parse.urlsplit(self.path)
                ck = self.headers.get('Cookie', '')
                if sp.path in ('/music/api/v1/track/list', '/music/api/v1/playlist/list'):
                    if f"music-token={state['active']}" not in ck:
                        self._json({'code': 99999, 'msg': 'invalid'}, 401)
                        return
                    if sp.path == '/music/api/v1/playlist/list':
                        self._json({'code': 0, 'data': {'list': []}})
                    else:
                        self._json({'code': 0, 'data': {'total': 0, 'list': []}})
                    return
                if sp.path == '/music/api/v1/track/stream':
                    state['stream_calls'] += 1
                    if 'music-token=tok-a' in ck:
                        self._json({'code': 99999, 'msg': 'token expired'}, 200)
                        return
                    blob = b'REALFLACDATA'
                    self.send_response(200)
                    self.send_header('Content-Type', 'audio/flac')
                    self.send_header('Content-Length', str(len(blob)))
                    self.end_headers()
                    self.wfile.write(blob)
                    return
                self._json({'code': 404}, 404)

        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            port = srv.server_address[1]
            with mock.patch.object(ss, '_is_allowed_subsonic_host', return_value=True), \
                 mock.patch.object(ss, '_is_forbidden_ip', return_value=False):
                bad_cfg = {'enabled': True, 'protocol': 'fnmusic', 'url': f'http://127.0.0.1:{port}', 'username': 'demo', 'subsonic_password': 'wrong'}
                pls, err = fnm.get_playlists(bad_cfg)
                self.assertEqual(pls, [])
                self.assertIsNotNone(err)

                ok_cfg = {'enabled': True, 'protocol': 'fnmusic', 'url': f'http://127.0.0.1:{port}', 'username': 'demo', 'subsonic_password': 'pw123'}
                pls_ok, err_ok = fnm.get_playlists(ok_cfg)
                self.assertIsNone(err_ok)
                self.assertTrue(any(p['id'] == 'subsonic:random' for p in pls_ok))
                with fnm.open_stream(ok_cfg, 'g-1', 'lossless') as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.read(), b'REALFLACDATA')
                self.assertEqual(state['logins'], 2)
                self.assertEqual(state['stream_calls'], 2)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_qqmusic_voice_regex_and_admin_sanitized_restore(self):
        import re
        qqm_path = pathlib.Path('/usr/local/bin/thinksmart-qqmusic.py')
        if not qqm_path.is_file():
            qqm_path = REPO_DEVICE / 'qqmusic' / 'thinksmart-qqmusic.py'
        qqm_src = qqm_path.read_text('utf-8')
        m_det = re.search(r"re\.search\(r'([^']+\(\?:nas\|smb[^']+)', raw_ql\)", qqm_src)
        m_no_lil = re.search(r"not re\.search\(r'([^']*lil\\s\+nas[^']*)', raw_ql\)", qqm_src)
        self.assertIsNotNone(m_det)
        self.assertIsNotNone(m_no_lil)
        det_re = re.compile(m_det.group(1))
        nolil_re = re.compile(m_no_lil.group(1))

        def _is_nas(phrase: str) -> bool:
            ql = phrase.lower()
            return bool(det_re.search(ql) and not nolil_re.search(ql))

        self.assertFalse(_is_nas('Lil Nas X'))
        self.assertFalse(_is_nas('Bananas'))
        self.assertTrue(_is_nas('播放NAS音乐里的晴天'))

        pats = ['navidrome', 'subsonic', 'fnmusic', 'fnos', 'smb', '飞牛音乐', '飞牛', 'nas', '群晖', '局域网', '私有曲库']
        pats.sort(key=len, reverse=True)
        _latin_tok = frozenset({'navidrome', 'subsonic', 'fnmusic', 'fnos', 'smb', 'nas'})
        sub_pat = '(?i)(?:' + '|'.join(
            (rf'(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])' if p.lower() in _latin_tok else re.escape(p)) for p in pats
        ) + r')(?:音乐|共享|文件夹|曲库)?'
        sq = re.sub(r'^(?:里的|里|的)+', '', re.sub(sub_pat, '', 'NAS音乐里的晴天').strip()).strip()
        self.assertEqual(sq, '晴天')
        self.assertIn(r'(?:音乐|共享|文件夹|曲库)?', qqm_src)

        try:
            import aiohttp  # noqa: F401
        except ImportError:
            self.skipTest('aiohttp not installed in this python environment')
        import importlib.util
        import tempfile
        adm_path = pathlib.Path('/usr/local/bin/thinksmart-admin.py')
        if not adm_path.is_file():
            adm_path = REPO_DEVICE / 'admin' / 'thinksmart-admin.py'
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            env_map = {
                'ADMIN_STATE': str(tp / 'admin'),
                'ADMIN_HOME_STATE': str(tp / 'home'),
                'ADMIN_QQ_CFG_DIR': str(tp / 'qqmusic'),
                'ADMIN_STUDY_STATE': str(tp / 'study'),
                'ADMIN_TUTOR_STATE': str(tp / 'tutor'),
                'ADMIN_MONITOR_STATE': str(tp / 'monitor'),
                'ADMIN_CLIENT_CFG': str(tp / 'client' / 'config.json'),
                'ADMIN_HUB_DIR': str(tp / 'hub'),
                'ADMIN_QW_CFG_DIR': str(tp / 'qweather'),
            }
            for p in env_map.values():
                pp = pathlib.Path(p)
                (pp.parent if pp.suffix else pp).mkdir(parents=True, exist_ok=True)
            with mock.patch.dict(os.environ, env_map):
                spec = importlib.util.spec_from_file_location('ts_admin_nas_test', str(adm_path))
                adm = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(adm)
                qq_cfg = tp / 'qqmusic' / 'config.json'
                # Build a sanitized archive for Server A
                qq_cfg.write_text(json.dumps({
                    'subsonic': {'enabled': True, 'protocol': 'fnmusic', 'url': 'http://192.168.1.10:5666', 'username': 'uA', 'subsonic_password': 'secretA'},
                }), encoding='utf-8')
                raw_arc, _ = adm.build_backup_archive('sanitized')
                # Overwrite local config with Server B credentials, then restore sanitized backup from Server A
                qq_cfg.write_text(json.dumps({
                    'subsonic': {'enabled': True, 'protocol': 'subsonic', 'url': 'http://192.168.1.99:4533', 'username': 'uB', 'subsonic_password': 'secretB'},
                }), encoding='utf-8')
                adm.restore_backup_archive(raw_arc, preserve_secrets=True)
                after = json.loads(qq_cfg.read_text('utf-8'))['subsonic']
                self.assertEqual(after.get('subsonic_password'), '')
                self.assertFalse(after.get('enabled'))


if __name__ == '__main__':
    unittest.main(verbosity=2)

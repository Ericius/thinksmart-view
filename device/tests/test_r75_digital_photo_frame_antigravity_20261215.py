#!/opt/thinksmart-addons/venv/bin/python
"""r75 (Antigravity, 2026-12-15): Digital Photo Frame (电子相框) end-to-end tests.

Covers:
1. Shared `thinksmart_photos` engine: EXIF orientation & date extraction, WebP transcoding,
   landscape/portrait detection, dominant backdrop color, album CRUD, batch edit/delete, quota guards.
2. NAS (WebDAV + SMB) security guards (loopback/link-local/SSRF rejection, credential redaction)
   and real local WebDAV PROPFIND + incremental sync against a mock HTTP WebDAV server.
3. `thinksmart-home` photo playback APIs, WebP serving, ETag/304, and XiaoZhi voice tool endpoint
   (`open`, `close`, `next`, `prev`, `pause`, `resume`, `album`, `status`).
4. `thinksmart-admin` photo upload/CRUD/control/NAS endpoints.
5. Screensaver `'photo'` style integration across `device.py`, `home_overlay.js`, `home/web/index.html`,
   `admin/web/index.html`, `apps.json`, `thinksmart_themes.py`, `mcp.py`, and `bridge.py`.
"""
from __future__ import annotations

import asyncio
import base64
import http.server
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import socketserver
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.dont_write_bytecode = True

try:
    import aiohttp
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:
    aiohttp = None

try:
    from PIL import Image
except ImportError:
    Image = None

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'home' / 'thinksmart-home.py').is_file()
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
HOME_PY = (DEV_DIR / 'home' / 'thinksmart-home.py') if IS_REPO else Path('/usr/local/bin/thinksmart-home.py')
HOME_HTML = (DEV_DIR / 'home' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-home/index.html')
HOME_APPS = (DEV_DIR / 'home' / 'web' / 'apps.json') if IS_REPO else Path('/usr/local/share/thinksmart-home/apps.json')
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
ADMIN_HTML = (DEV_DIR / 'admin' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-admin/index.html')
OVERLAY_JS = (DEV_DIR / 'monitor' / 'web' / 'home_overlay.js') if IS_REPO else Path('/usr/local/share/thinksmart-monitor/home_overlay.js')
CLIENT_ROOT = (
    (DEV_DIR / 'xiaozhi-client') if IS_REPO
    else (Path('/opt/thinksmart/client/1.0.0-self') if Path('/opt/thinksmart/client/1.0.0-self').is_dir()
          else Path('/opt/thinksmart/client/current'))
)

for _p in (str(SYS_BIN), str(CLIENT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _make_jpeg_bytes(w: int, h: int, color=(60, 120, 200), exif_date: str = '', exif_ori: int = 0) -> bytes:
    im = Image.new('RGB', (w, h), color)
    buf = io.BytesIO()
    kw = {'format': 'JPEG', 'quality': 90}
    if exif_date or exif_ori:
        ex = im.getexif()
        if exif_date:
            ex[36867] = f'{exif_date} 14:30:00'
        if exif_ori:
            ex[274] = exif_ori
        kw['exif'] = ex.tobytes()
    im.save(buf, **kw)
    return buf.getvalue()


@unittest.skipIf(Image is None, 'Pillow required')
class PhotoEngineTests(unittest.TestCase):
    def setUp(self):
        self.ph = _load_mod('thinksmart_photos_r75', SYS_BIN / 'thinksmart_photos.py')

    def test_01_ingest_albums_edit_delete_and_exif(self):
        with tempfile.TemporaryDirectory() as td:
            st_dir = Path(td)
            land_raw = _make_jpeg_bytes(1800, 1000, (120, 180, 90), exif_date='2026:08:15')
            # Stored as landscape 4032x3024 with EXIF Orientation=6 (90° CW) -> must auto-rotate to upright portrait <= 800x1280!
            port_raw = _make_jpeg_bytes(2400, 1800, (200, 90, 140), exif_ori=6)

            p1 = self.ph.ingest_photo_bytes(land_raw, filename='beach.jpg', caption='三亚海边', home_state=st_dir)
            p2 = self.ph.ingest_photo_bytes(port_raw, filename='kid.jpg', home_state=st_dir)
            self.assertEqual(p1['orientation'], 'landscape')
            self.assertLessEqual(p1['w'], 1280)
            self.assertLessEqual(p1['h'], 800)
            self.assertEqual(p1['taken_at'], '2026-08-15')
            self.assertEqual(p2['orientation'], 'portrait')
            self.assertLessEqual(p2['w'], 800)
            self.assertLessEqual(p2['h'], 1280)
            self.assertGreater(p2['h'], p2['w'])
            self.assertTrue(self.ph.resolve_photo_file(p1['id'], home_state=st_dir).is_file())
            self.assertTrue(self.ph.resolve_photo_file(p1['id'], thumb=True, home_state=st_dir).is_file())
            # Path traversal must be rejected
            self.assertIsNone(self.ph.resolve_photo_file('../index.json', home_state=st_dir))

            # Local drop-box auto-ingest: raw EXIF-rotated photo dropped in photos/import/ is auto-fixed, resized, and original removed; corrupt files are quarantined!
            imp_dir = st_dir / 'photos' / 'import'
            imp_dir.mkdir(parents=True, exist_ok=True)
            drop_fp = imp_dir / 'dropped_sideways.jpg'
            drop_fp.write_bytes(_make_jpeg_bytes(2000, 1500, (80, 140, 220), exif_ori=6))
            corrupt_fp = imp_dir / 'bad_corrupt.jpg'
            corrupt_fp.write_bytes(b'not-a-valid-image-payload-1234567890')
            self.assertTrue(self.ph.has_local_inbox_files(st_dir))
            imp_res = self.ph.ingest_local_inbox(st_dir, min_age_sec=0.0)
            self.assertEqual(imp_res['imported'], 1)
            self.assertEqual(imp_res['failed'], 1)
            self.assertFalse(drop_fp.exists())
            self.assertFalse(corrupt_fp.exists())
            self.assertTrue(any(p.name.endswith('_bad_corrupt.jpg') for p in (imp_dir / '.failed').iterdir()))
            self.assertFalse(self.ph.has_local_inbox_files(st_dir))
            lib_imp = self.ph.list_library(st_dir)
            dropped_rec = next((x for x in lib_imp['photos'] if x['name'] == 'dropped_sideways.jpg'), None)
            self.assertIsNotNone(dropped_rec)
            self.assertEqual(dropped_rec['orientation'], 'portrait')
            self.assertLessEqual(dropped_rec['w'], 800)
            self.assertLessEqual(dropped_rec['h'], 1280)
            # optimize_existing_local_photos marks opt_v=1 so second pass is a clean 0-work no-op
            opt1 = self.ph.optimize_existing_local_photos(st_dir)
            self.assertTrue(opt1['ok'])
            opt2 = self.ph.optimize_existing_local_photos(st_dir)
            self.assertEqual(opt2['optimized'], 0)
            self.ph.delete_photos([dropped_rec['id']], home_state=st_dir)

            # Album CRUD
            c_res = self.ph.mutate_album('create', name='旅行记忆', home_state=st_dir)
            aid = c_res['album_id']
            self.ph.update_photos([p1['id']], {'album': aid, 'favorite': True}, home_state=st_dir)
            pb_fav = self.ph.list_playback(st_dir, album_override='__fav__')
            self.assertEqual([x['id'] for x in pb_fav['photos']], [p1['id']])

            # Deleting album moves its photos safely back to default
            self.ph.mutate_album('delete', album_id=aid, home_state=st_dir)
            lib = self.ph.list_library(st_dir)
            by_id = {x['id']: x for x in lib['photos']}
            self.assertEqual(by_id[p1['id']]['album'], 'default')

            # Hide, date validation & delete
            self.ph.update_photos([p2['id']], {'hidden': True, 'taken_at': '2026/09/01'}, home_state=st_dir)
            lib_d = {x['id']: x for x in self.ph.list_library(st_dir)['photos']}
            self.assertEqual(lib_d[p2['id']]['taken_at'], '2026-09-01')
            with self.assertRaises(self.ph.PhotoError):
                self.ph.update_photos([p2['id']], {'taken_at': '2026-13-99'}, home_state=st_dir)
            self.assertEqual(len(self.ph.list_playback(st_dir)['photos']), 1)
            self.ph.delete_photos([p1['id'], p2['id']], home_state=st_dir)
            self.assertEqual(self.ph.list_library(st_dir)['storage']['count'], 0)
            self.assertIsNone(self.ph.resolve_photo_file(p1['id'], home_state=st_dir))

    def test_02_nas_ssrf_guards_and_webdav_sync(self):
        with tempfile.TemporaryDirectory() as td:
            st_dir = Path(td)
            # Loopback & link-local SSRF must be rejected
            for bad in (
                {'protocol': 'webdav', 'host': 'http://127.0.0.1:8090'},
                {'protocol': 'webdav', 'host': 'http://169.254.169.254/latest'},
                {'protocol': 'webdav', 'host': 'http://localhost:5005'},
                {'protocol': 'smb', 'host': '127.0.0.1', 'share': 'photos'},
            ):
                with self.assertRaises(self.ph.PhotoError):
                    self.ph.save_nas_config(bad, home_state=st_dir)

            # SMB2/3 target parsing (including /volume1/<share> & UNC path handling)
            self.assertEqual(
                self.ph._parse_smb_target({'host': '192.168.50.190', 'share': 'photo', 'path': '/'}),
                ('192.168.50.190', 445, 'photo', []),
            )
            self.assertEqual(
                self.ph._parse_smb_target({'host': '192.168.50.190', 'share': '/volume1/photo', 'path': '/'}),
                ('192.168.50.190', 445, 'photo', []),
            )
            self.assertEqual(
                self.ph._parse_smb_target({'host': '192.168.50.190', 'share': 'photo', 'path': '/volume1/photo/2026'}),
                ('192.168.50.190', 445, 'photo', ['2026']),
            )
            self.assertEqual(
                self.ph._parse_smb_target({'host': r'\\192.168.50.190\photo\trip', 'share': '', 'path': '/'}),
                ('192.168.50.190', 445, 'photo', ['trip']),
            )

            # Password redaction & preservation
            self.ph.save_nas_config({
                'enabled': True, 'protocol': 'webdav', 'host': 'http://192.168.50.10:5005',
                'path': '/photos', 'username': 'fu', 'password': 'secret-nas-password',
            }, home_state=st_dir)
            lib_red = self.ph.list_library(st_dir, redact_nas=True)
            self.assertEqual(lib_red['nas']['password'], '')
            self.assertTrue(lib_red['nas']['has_password'])
            # Blank password update keeps existing password when host/username unchanged
            self.ph.save_nas_config({'path': '/family', 'password': ''}, home_state=st_dir)
            lib_raw = self.ph.list_library(st_dir, redact_nas=False)
            self.assertEqual(lib_raw['nas']['password'], 'secret-nas-password')
            # Changing host with blank password MUST NOT leak old credentials to new host
            self.ph.save_nas_config({'host': 'http://192.168.50.99:5005', 'password': ''}, home_state=st_dir)
            lib_chg = self.ph.list_library(st_dir, redact_nas=False)
            self.assertEqual(lib_chg['nas']['password'], '')

            # End-to-end WebDAV PROPFIND + incremental sync against local mock server (bypass host guard only for test)
            jpg_a = _make_jpeg_bytes(800, 600, (40, 160, 220))
            jpg_b = _make_jpeg_bytes(600, 900, (220, 120, 60))

            class FakeDav(http.server.BaseHTTPRequestHandler):
                def log_message(self, *a):
                    pass

                def do_PROPFIND(self):
                    auth = self.headers.get('Authorization', '')
                    want = 'Basic ' + base64.b64encode(b'fu:pass123').decode('ascii')
                    if auth != want:
                        self.send_response(401)
                        self.end_headers()
                        return
                    xml = (
                        '<?xml version="1.0" encoding="utf-8"?>'
                        '<d:multistatus xmlns:d="DAV:">'
                        '<d:response><d:href>/dav/</d:href><d:propstat><d:prop><d:resourcetype><d:collection/></d:resourcetype></d:prop></d:propstat></d:response>'
                        '<d:response><d:href>/dav/one.jpg</d:href><d:propstat><d:prop><d:resourcetype/></d:prop></d:propstat></d:response>'
                        '<d:response><d:href>/dav/two.jpg</d:href><d:propstat><d:prop><d:resourcetype/></d:prop></d:propstat></d:response>'
                        '<d:response><d:href>/dav/readme.txt</d:href><d:propstat><d:prop><d:resourcetype/></d:prop></d:propstat></d:response>'
                        '</d:multistatus>'
                    ).encode('utf-8')
                    self.send_response(207)
                    self.send_header('Content-Type', 'application/xml')
                    self.send_header('Content-Length', str(len(xml)))
                    self.end_headers()
                    self.wfile.write(xml)

                def do_GET(self):
                    if self.path.startswith('/redir'):
                        self.send_response(302)
                        self.send_header('Location', 'http://127.0.0.1:8090/secret')
                        self.end_headers()
                        return
                    body = jpg_a if self.path.endswith('/one.jpg') else jpg_b
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

            srv = socketserver.TCPServer(('127.0.0.1', 0), FakeDav)
            port = srv.server_address[1]
            th = threading.Thread(target=srv.serve_forever, daemon=True)
            th.start()
            try:
                with mock.patch.object(self.ph, '_assert_safe_nas_host', lambda _h: None):
                    # 1) Default 'stream' mode: 0 local disk bytes, on-demand WebP + RAM rolling window prefetch
                    self.ph.save_nas_config({
                        'enabled': True, 'protocol': 'webdav', 'mode': 'stream', 'host': f'http://127.0.0.1:{port}',
                        'path': '/dav', 'username': 'fu', 'password': 'pass123', 'album': 'nas',
                    }, home_state=st_dir)
                    tst = self.ph.test_nas_connection(home_state=st_dir)
                    self.assertTrue(tst['ok'])
                    self.assertEqual(tst['image_count'], 2)
                    st1 = self.ph.sync_nas_blocking(home_state=st_dir)
                    self.assertTrue(st1['ok'])
                    self.assertEqual(st1['added'], 2)
                    lib_s = self.ph.list_library(st_dir)
                    self.assertEqual(lib_s['storage']['used_bytes'], 0)
                    self.assertEqual(lib_s['storage']['remote_count'], 2)
                    self.assertEqual(lib_s['storage']['local_count'], 0)
                    # remote_ref must never leak to public library JSON
                    self.assertTrue(all('remote_ref' not in p and p['remote'] is True for p in lib_s['photos']))

                    pids = [p['id'] for p in lib_s['photos']]
                    rev_before = lib_s['rev']
                    pf_res = self.ph.prefetch_photos(pids, home_state=st_dir, wait_first=True)
                    self.assertTrue(pf_res['ok'])
                    self.assertGreaterEqual(len(pf_res['cached']), 1)
                    raw_w, etag_w, meta_w, is_rem = self.ph.load_photo_media(pids[0], thumb=False, home_state=st_dir)
                    self.assertTrue(is_rem)
                    self.assertEqual(raw_w[:4], b'RIFF')
                    self.assertEqual(raw_w[8:12], b'WEBP')
                    self.assertIn(meta_w.get('orientation'), ('landscape', 'portrait', 'square'))
                    # Still 0 disk files created for stream photos!
                    self.assertEqual(list((st_dir / 'photos' / 'display').glob('*.webp')), [])
                    # Learned metadata persisted in meta_cache.json (survives fresh RAM / cross-process) WITHOUT bumping rev!
                    self.assertTrue((st_dir / 'photos' / 'meta_cache.json').is_file())
                    self.ph.clear_ram_cache()
                    lib_after = self.ph.list_library(st_dir)
                    self.assertEqual(lib_after['rev'], rev_before)
                    by_id_after = {p['id']: p for p in lib_after['photos']}
                    self.assertIn(by_id_after[pids[0]]['orientation'], ('landscape', 'portrait', 'square'))

                    # WebDAV 302 redirect must be blocked (SSRF / auth leak guard)
                    with self.assertRaises(self.ph.PhotoError):
                        self.ph._webdav_download(
                            f'http://127.0.0.1:{port}/redir',
                            {'protocol': 'webdav', 'host': f'http://127.0.0.1:{port}', 'username': 'fu', 'password': 'pass123'},
                        )

                    # Second stream refresh is incremental -> 0 added, 2 skipped
                    st2 = self.ph.sync_nas_blocking(home_state=st_dir)
                    self.assertEqual(st2['added'], 0)
                    self.assertEqual(st2['skipped'], 2)

                    # 1.5) Selectively localize one NAS-streamed photo in-place -> converts to native upright WebP on disk, keeps favorite!
                    self.ph.update_photos([pids[0]], {'favorite': True}, home_state=st_dir)
                    loc_res = self.ph.localize_photos([pids[0]], home_state=st_dir)
                    self.assertEqual(loc_res['localized'], 1)
                    by_loc = {p['id']: p for p in loc_res['photos']}
                    self.assertFalse(by_loc[pids[0]]['remote'])
                    self.assertTrue(by_loc[pids[0]]['favorite'])
                    self.assertTrue(by_loc[pids[1]]['remote'])
                    self.assertGreater(by_loc[pids[0]]['size_bytes'], 0)
                    self.assertTrue(self.ph.resolve_photo_file(pids[0], home_state=st_dir).is_file())

                    # 2) Switch to 'cache' mode -> downloads remaining local WebP in-place; switch back to 'stream' reclaims auto-cached photo while preserving pinned_local & favorite
                    self.ph.save_nas_config({'mode': 'cache'}, home_state=st_dir)
                    st3 = self.ph.sync_nas_blocking(home_state=st_dir)
                    self.assertEqual(st3['added'], 1)
                    self.assertEqual(st3['skipped'], 1)
                    lib_c = self.ph.list_library(st_dir)
                    self.assertGreater(lib_c['storage']['used_bytes'], 0)
                    self.assertEqual(lib_c['storage']['local_count'], 2)
                    self.ph.save_nas_config({'mode': 'stream'}, home_state=st_dir)
                    self.ph.sync_nas_blocking(home_state=st_dir)
                    lib_back = self.ph.list_library(st_dir)
                    by_back = {p['id']: p for p in lib_back['photos']}
                    self.assertFalse(by_back[pids[0]]['remote'])
                    self.assertTrue(by_back[pids[0]]['favorite'])
                    self.assertTrue(by_back[pids[1]]['remote'])
                    self.assertEqual(by_back[pids[1]]['size_bytes'], 0)
                    self.assertEqual(lib_back['storage']['local_count'], 1)
                    self.assertEqual(lib_back['storage']['remote_count'], 1)
            finally:
                srv.shutdown()
                srv.server_close()


class PhotoFrameIntegrationContracts(unittest.TestCase):
    def test_01_screensaver_and_voice_tool_contracts(self):
        dev = _load_mod('device_r75', CLIENT_ROOT / 'thinksmart_client' / 'device.py')
        self.assertIn('photo', dev.SCREENSAVER_STYLES)
        norm = dev.normalize_screensaver({'style': 'photo', 'minutes': 3, 'enabled': True, 'night_skip': False})
        self.assertEqual(norm['style'], 'photo')

        bridge = _load_mod('bridge_r75', CLIENT_ROOT / 'thinksmart_client' / 'bridge.py')
        self.assertIn('self.home.photos', bridge._MY_TOOLS)
        self.assertTrue(any(t['name'] == 'self.home.photos' for t in bridge.MUSIC_TOOLS))

        apps = json.loads(HOME_APPS.read_text(encoding='utf-8'))
        self.assertTrue(any(a['id'] == 'photos' and a['action']['type'] == 'photos' for a in apps['apps']))

        themes = _load_mod('themes_r75', SYS_BIN / 'thinksmart_themes.py')
        self.assertIn('photos', themes.default_dock_order('classic'))

        # Static UI markers + zero fractional px in admin CSS
        adm_html = ADMIN_HTML.read_text(encoding='utf-8')
        for mk in ("id: 'photos'", 'photos: \'photos\'', 'data-view="photos"', 'id="pfGrid"', 'id="pfNasProto"', 'id="pfNasMode"', 'id="btnPfSetSaver"', 'api/photos/upload', 'pfPumpThumbQueue', 'btnPfLoadMore'):
            self.assertIn(mk, adm_html)
        adm_css = '\n'.join(re.findall(r'<style[^>]*>(.*?)</style>', adm_html, re.S))
        self.assertEqual(re.findall(r'\d+\.\d+px', adm_css), [])

        home_html = HOME_HTML.read_text(encoding='utf-8')
        for mk in ('id="photoFramePage"', 'id="pfStage" data-own-drag="1"', 'function openPhotoFrame()', 'function handlePhotoStateSync(', '/api/home/photos', '/api/home/photos/prefetch', 'pfRebuildFutureSlides', 'lastTouchAt', "const photo = typeof pfOpen === 'function' && pfOpen();", 'body.no-photos .app[data-app="photos"]', "if (a.id === 'photos' && !pluginOn('photos')) return;"):
            self.assertIn(mk, home_html)
        pf_stage_idx = home_html.index("const page = $('photoFramePage'), stage = $('pfStage');")
        self.assertIn('if (e.cancelable) e.preventDefault();', home_html[pf_stage_idx:pf_stage_idx + 500])
        muse_css = home_html[home_html.index('<style id="muse-page-css">'):home_html.index('</head>')]
        self.assertEqual(re.findall(r'\d+\.\d+px', muse_css), [])

        ov_js = OVERLAY_JS.read_text(encoding='utf-8')
        for mk in ("'photo'", '电子相框', 'id="tsSvPhoto"', '__tsOpenHomePhotos', 'svpPrefetch', 'svpActive', 'photo_cmd_seq', '!!svHold.photo', "pluginOn('photos')", 'svAvailStyles'):
            self.assertIn(mk, ov_js)

        web_src = (CLIENT_ROOT / 'thinksmart_client' / 'web.py').read_text(encoding='utf-8')
        self.assertIn("app.router.add_get('/api/screensaver'", web_src)

    @unittest.skipIf(aiohttp is None or Image is None, 'aiohttp and Pillow required')
    def test_02_home_photo_http_and_voice_tool_endpoints(self):
        home_mod = _load_mod('thinksmart_home_r75', HOME_PY)

        async def _run():
            with tempfile.TemporaryDirectory() as td:
                st_dir = Path(td)
                ph = _load_mod('thinksmart_photos_r75_http', SYS_BIN / 'thinksmart_photos.py')
                entry = ph.ingest_photo_bytes(_make_jpeg_bytes(1000, 800), filename='demo.jpg', caption='客厅测试', home_state=st_dir)
                with mock.patch.object(home_mod, 'STATE', st_dir), \
                        mock.patch.object(home_mod, 'CONFIG_PATH', st_dir / 'config.json'), \
                        mock.patch.object(home_mod, 'MSG_PATH', st_dir / 'messages.json'), \
                        mock.patch.object(home_mod, 'COUNTDOWN_PATH', st_dir / 'countdowns.json'):
                    app = home_mod.make_app()
                    async with TestClient(TestServer(app)) as cli:
                        hdr = {'Host': '127.0.0.1:8095'}
                        r_list = await cli.get('/api/home/photos', headers=hdr)
                        self.assertEqual(r_list.status, 200)
                        d_list = await r_list.json()
                        self.assertEqual(len(d_list['photos']), 1)
                        self.assertEqual(d_list['photos'][0]['caption'], '客厅测试')

                        r_img = await cli.get(f"/api/home/photos/file/{entry['id']}", headers=hdr)
                        self.assertEqual(r_img.status, 200)
                        self.assertEqual(r_img.content_type, 'image/webp')
                        etag = r_img.headers.get('ETag')
                        r_304 = await cli.get(f"/api/home/photos/file/{entry['id']}", headers={**hdr, 'If-None-Match': etag})
                        self.assertEqual(r_304.status, 304)

                        # Voice tool requires internal header
                        r_forb = await cli.post('/api/home/photos/tool', json={'action': 'open'}, headers=hdr)
                        self.assertEqual(r_forb.status, 403)
                        ihdr = {**hdr, 'X-TS-Internal': '1'}
                        r_st = await cli.post('/api/home/photos/tool', json={'action': 'status'}, headers=ihdr)
                        self.assertEqual(r_st.status, 200)
                        self.assertIn('1 张照片', (await r_st.json())['text'])
                        r_op = await cli.post('/api/home/photos/tool', json={'action': 'open'}, headers=ihdr)
                        self.assertEqual(r_op.status, 200)
                        self.assertIn('已打开电子相框', (await r_op.json())['text'])

                        # Inbox exposes photo_cmd_seq / action / fresh so subpages route back to Home
                        r_inb = await cli.get('/api/home/inbox', headers=hdr)
                        self.assertEqual(r_inb.status, 200)
                        d_inb = await r_inb.json()
                        self.assertGreaterEqual(d_inb.get('photo_cmd_seq', 0), 1)
                        self.assertEqual(d_inb.get('photo_cmd_action'), 'open')
                        self.assertTrue(d_inb.get('photo_cmd_fresh'))

                        # Prefetch endpoint accepts ids and responds cleanly
                        r_pf = await cli.post('/api/home/photos/prefetch', json={'ids': [entry['id']]}, headers=hdr)
                        self.assertEqual(r_pf.status, 200)
                        self.assertTrue((await r_pf.json()).get('ok'))

                        # When photos plugin is disabled, playback/tool/file endpoints gate cleanly
                        if home_mod._ts_plugins is not None:
                            with mock.patch.object(home_mod._ts_plugins, 'is_plugin_enabled', side_effect=lambda pid: pid != 'photos'):
                                r_off = await cli.get('/api/home/photos', headers=hdr)
                                self.assertEqual(r_off.status, 503)
                                r_file_off = await cli.get(f"/api/home/photos/file/{entry['id']}", headers=hdr)
                                self.assertEqual(r_file_off.status, 404)
                                r_tool_off = await cli.post('/api/home/photos/tool', json={'action': 'open'}, headers=ihdr)
                                self.assertEqual(r_tool_off.status, 200)
                                d_tool_off = await r_tool_off.json()
                                self.assertFalse(d_tool_off.get('ok'))
                                self.assertTrue(d_tool_off.get('disabled'))

        asyncio.run(_run())

    @unittest.skipIf(Image is None, 'Pillow required')
    def test_05_round2_ssrf_pinned_local_slim_size_and_meta_prune(self):
        ph = _load_mod('thinksmart_photos_r75_r2', SYS_BIN / 'thinksmart_photos.py')
        # 1. IPv4-mapped IPv6 SSRF blocked
        for bad_ip in ('::ffff:127.0.0.1', '::ffff:169.254.169.254', '::ffff:0.0.0.0'):
            with self.assertRaises(ph.PhotoError):
                ph._assert_safe_nas_host(bad_ip)

        with tempfile.TemporaryDirectory() as td:
            hs = Path(td)
            # 2. IPv6 SMB host accepted without split(':') corruption
            res_v6 = ph.save_nas_config(
                {'protocol': 'smb', 'host': '[fd00::10]', 'share': '', 'path': '/'},
                home_state=hs,
            )
            self.assertTrue(res_v6['ok'])

            # 3. list_playback (slim=True) emits non-zero size_bytes for local photos
            raw_img = _make_jpeg_bytes(900, 600)
            entry = ph.ingest_photo_bytes(
                raw_img,
                filename='pinned.jpg',
                album='nas',
                source='webdav',
                source_key='webdav:pinned-key',
                pinned_local=True,
                home_state=hs,
            )
            pb = ph.list_playback(hs)
            self.assertEqual(len(pb['photos']), 1)
            self.assertGreater(pb['photos'][0].get('size_bytes', 0), 0)

            # 4. pinned_local survives prune_missing in both stream and cache modes
            ph.save_nas_config(
                {'enabled': True, 'protocol': 'webdav', 'mode': 'stream', 'host': 'http://192.168.50.10:5005', 'path': '/photos', 'prune_missing': True},
                home_state=hs,
            )
            with mock.patch.object(ph, '_collect_webdav_images', return_value=[]):
                ph.sync_nas_blocking(hs, prefetch_after=False)
            lib1 = ph.list_library(hs)
            self.assertEqual(len(lib1['photos']), 1)
            self.assertEqual(lib1['photos'][0]['id'], entry['id'])

            ph.save_nas_config({'mode': 'cache', 'prune_missing': True}, home_state=hs)
            with mock.patch.object(ph, '_collect_webdav_images', return_value=[]):
                ph.sync_nas_blocking(hs, prefetch_after=False)
            lib2 = ph.list_library(hs)
            self.assertEqual(len(lib2['photos']), 1)
            self.assertEqual(lib2['photos'][0]['id'], entry['id'])

            # 5. Stale RAM/disk meta_cache never overrides local photo dimensions
            root = ph.photos_root(hs)
            ph._persist_meta_entry(root, entry['id'], {'w': 320, 'h': 200, 'orientation': 'landscape', 'bg_color': '#000000', 'taken_at': '2020-01-01'})
            lib3 = ph.list_library(hs)
            self.assertEqual(lib3['photos'][0]['w'], entry['w'])
            self.assertEqual(lib3['photos'][0]['h'], entry['h'])

    @unittest.skipIf(Image is None, 'Pillow required')
    def test_06_header_probe_collage_reliability_and_watchdog_contracts(self):
        ph = _load_mod('thinksmart_photos_r75_r6', SYS_BIN / 'thinksmart_photos.py')
        self.assertGreaterEqual(ph.RAM_DISPLAY_WINDOW, 12)
        self.assertGreaterEqual(ph.PREFETCH_BATCH_SIZE, 6)

        # 1. Fast header-only probe handles EXIF-rotated JPEG, truncated PNG, and square WebP without full pixel decode
        jpg_rot = _make_jpeg_bytes(2400, 1600, (90, 130, 200), exif_date='2025:05:20', exif_ori=6)
        m_jpg = ph._probe_image_header_meta(jpg_rot[:8192], fallback_name='IMG_001.jpg')
        self.assertIsNotNone(m_jpg)
        self.assertEqual(m_jpg['orientation'], 'portrait')
        self.assertGreater(m_jpg['h'], m_jpg['w'])
        self.assertEqual(m_jpg['taken_at'], '2025-05-20')

        png_buf = io.BytesIO()
        Image.new('RGB', (1600, 1000), (30, 140, 80)).save(png_buf, format='PNG')
        m_png = ph._probe_image_header_meta(png_buf.getvalue()[:512], fallback_name='20240901_trip.png')
        self.assertIsNotNone(m_png)
        self.assertEqual(m_png['orientation'], 'landscape')
        self.assertEqual(m_png['taken_at'], '2024-09-01')

        webp_buf = io.BytesIO()
        Image.new('RGB', (900, 900), (180, 90, 60)).save(webp_buf, format='WEBP')
        m_sq = ph._probe_image_header_meta(webp_buf.getvalue()[:512], fallback_name='sq.webp')
        self.assertIsNotNone(m_sq)
        self.assertEqual(m_sq['orientation'], 'square')

        # 2. _persist_meta_entry never wipes a real dominant bg_color with default fallback from a header probe
        with tempfile.TemporaryDirectory() as td:
            root = ph.photos_root(Path(td))
            pid = 'a1b2c3d4e5f6'
            ph._persist_meta_entry(root, pid, {'w': 800, 'h': 1067, 'orientation': 'portrait', 'bg_color': '#2b1f24', 'taken_at': '2025-05-20'})
            ph._persist_meta_entry(root, pid, {'w': 800, 'h': 1067, 'orientation': 'portrait', 'bg_color': '#12151f', 'taken_at': ''}, preserve_larger_dims=True)
            saved = json.loads((root / 'meta_cache.json').read_text(encoding='utf-8'))
            self.assertEqual(saved[pid]['bg_color'], '#2b1f24')
            self.assertEqual(saved[pid]['taken_at'], '2025-05-20')

        # 3. Frontend playback timeout, GC-rooted preload, canvas cleanup, watchdog, and CSS grid collage contracts
        home_html = HOME_HTML.read_text(encoding='utf-8')
        for mk in (
            'grid-template-columns: minmax(0, 1fr) minmax(0, 1fr)',
            'pfInflightImgs',
            'function pfClearLayer(',
            'pfScratchA',
            'pfPhotoOri',
            'pfLastAdvanceAt',
            'pfMetaPollT',
            'pfLoadRetryT',
            'unknown_count',
        ):
            self.assertIn(mk, home_html)

        ov_js = OVERLAY_JS.read_text(encoding='utf-8')
        for mk in (
            'grid-template-columns:minmax(0,1fr) minmax(0,1fr)',
            'svpInflightImgs',
            'svpClearLayer',
            'svpPairList',
            'svpLastAdvanceAt',
            'svpMetaT',
        ):
            self.assertIn(mk, ov_js)

    @unittest.skipIf(Image is None, 'Pillow required')
    def test_07_round2_deep_audit_regressions(self):
        ph = _load_mod('thinksmart_photos_r75_r7', SYS_BIN / 'thinksmart_photos.py')

        # 1. WebP VP8X with EXIF flag (bit 3 = 0x08) must defer to full decode (return None)
        vp8x_exif = b'RIFF' + (1000).to_bytes(4, 'little') + b'WEBP' + b'VP8X' + (10).to_bytes(4, 'little') + bytes([0x08, 0, 0, 0]) + (999).to_bytes(3, 'little') + (799).to_bytes(3, 'little')
        self.assertIsNone(ph._probe_webp_header_dims(vp8x_exif))
        vp8x_plain = b'RIFF' + (1000).to_bytes(4, 'little') + b'WEBP' + b'VP8X' + (10).to_bytes(4, 'little') + bytes([0x00, 0, 0, 0]) + (999).to_bytes(3, 'little') + (799).to_bytes(3, 'little')
        self.assertEqual(ph._probe_webp_header_dims(vp8x_plain), (1000, 800))

        # 2. Truncated PNG with pre-IDAT eXIf Orientation=6 probes as upright portrait
        png_im = Image.new('RGB', (1600, 1000), (40, 120, 180))
        ex = png_im.getexif()
        ex[274] = 6
        ex[36867] = '2025:11:11 10:00:00'
        pbuf = io.BytesIO()
        png_im.save(pbuf, format='PNG', exif=ex.tobytes())
        m_png_rot = ph._probe_image_header_meta(pbuf.getvalue()[:512], fallback_name='rot.png')
        self.assertIsNotNone(m_png_rot)
        self.assertEqual(m_png_rot['orientation'], 'portrait')
        self.assertGreater(m_png_rot['h'], m_png_rot['w'])
        self.assertEqual(m_png_rot['taken_at'], '2025-11-11')

        # 3. _persist_meta_entry never mixes mismatched orientation dims (e.g. stale landscape dims onto upright portrait)
        with tempfile.TemporaryDirectory() as td:
            hs = Path(td)
            root = ph.photos_root(hs)
            pid = '112233445566'
            ph._persist_meta_entry(root, pid, {'w': 1067, 'h': 800, 'orientation': 'landscape', 'bg_color': '#12151f', 'taken_at': ''})
            ph._persist_meta_entry(root, pid, {'w': 240, 'h': 320, 'orientation': 'portrait', 'bg_color': '#201824', 'taken_at': ''}, preserve_larger_dims=True)
            saved = json.loads((root / 'meta_cache.json').read_text(encoding='utf-8'))
            self.assertEqual(saved[pid]['orientation'], 'portrait')
            self.assertLess(saved[pid]['w'], saved[pid]['h'])

            # 4. Empty taken_at patch on an unprobed photo without prior date does NOT permanently suppress future EXIF
            p_raw = _make_jpeg_bytes(900, 600)
            rec = ph.ingest_photo_bytes(p_raw, filename='nodate.jpg', home_state=hs)
            ph.update_photos([rec['id']], {'caption': '新标题', 'taken_at': ''}, home_state=hs)
            idx_after = ph._read_index_unlocked(root)
            r_now = next(x for x in idx_after['photos'] if x['id'] == rec['id'])
            self.assertFalse(r_now['taken_at_cleared'])
            # Explicit clear of a non-empty date DOES set taken_at_cleared
            ph.update_photos([rec['id']], {'taken_at': '2025-07-07'}, home_state=hs)
            ph.update_photos([rec['id']], {'taken_at': ''}, home_state=hs)
            idx_after2 = ph._read_index_unlocked(root)
            r_now2 = next(x for x in idx_after2['photos'] if x['id'] == rec['id'])
            self.assertTrue(r_now2['taken_at_cleared'])

            # 5. localize_photos require_existing_id refuses to resurrect a concurrently deleted photo
            with self.assertRaises(ph.PhotoError) as ctx_res:
                ph.ingest_photo_bytes(p_raw, filename='gone.jpg', require_existing_id='deadbeefcafe', home_state=hs)
            self.assertEqual(ctx_res.exception.status, 404)

        # 6. Background NAS circuit breaker trips on 401/502 and resets cleanly
        ph._reset_bg_nas_backoff()
        self.assertFalse(ph._bg_nas_backoff_active())
        self.assertGreaterEqual(ph._trip_bg_nas_backoff(ph.PhotoError('auth', 401)), 60.0)
        self.assertTrue(ph._bg_nas_backoff_active())
        ph._reset_bg_nas_backoff()
        self.assertFalse(ph._bg_nas_backoff_active())

        # 7. Round-2 frontend/screensaver/admin reliability markers
        home_html = HOME_HTML.read_text(encoding='utf-8')
        for mk in (
            'pfAbortInflight',
            'pfFetching',
            'pfNeedRelayout',
            'pfShownItems',
            'pfMutating',
            'pfFlushFitSave',
            'pfResetStagePtr',
            'pf-empty-on',
            'd.photoCmd',
        ):
            self.assertIn(mk, home_html)
        ov_js = OVERLAY_JS.read_text(encoding='utf-8')
        for mk in (
            'svpFetching',
            'svpAbortInflight',
            'svpCheckRevRefresh',
            'svpNeedRelayout',
            '--svp-kb-d',
            'photoCmd:',
        ):
            self.assertIn(mk, ov_js)
        adm_html = ADMIN_HTML.read_text(encoding='utf-8')
        for mk in ('_pfThumbInflight', '_pfEditOrigDate', 'clear_taken_at'):
            self.assertIn(mk, adm_html)


if __name__ == '__main__':
    unittest.main()

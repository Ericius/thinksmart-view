#!/usr/bin/env python3
"""Regression tests for r137: Standalone NetEase Cloud Music source integration."""
from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


REPO_ROOT = Path(__file__).resolve().parents[2]
DEV_DIR = REPO_ROOT / 'device'
BIN_DIR = DEV_DIR / 'system' / 'bin'

for _p in (str(BIN_DIR), str(REPO_ROOT / 'tools')):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestNetEaseCore(unittest.TestCase):
    def setUp(self):
        self.ne = _load_mod('r137_thinksmart_netease', BIN_DIR / 'thinksmart_netease.py')
        self.td = tempfile.TemporaryDirectory()
        self.old_cfg = os.environ.get('QQMUSIC_CFG_DIR')
        os.environ['QQMUSIC_CFG_DIR'] = self.td.name

    def tearDown(self):
        if self.old_cfg is None:
            os.environ.pop('QQMUSIC_CFG_DIR', None)
        else:
            os.environ['QQMUSIC_CFG_DIR'] = self.old_cfg
        self.td.cleanup()

    def test_01_weapi_encrypt_and_lrc_parser(self):
        if self.ne.HAS_CRYPTO:
            out = self.ne.weapi_encrypt({'type': 1}, secret_key=b'0123456789abcdef')
            self.assertIn('params', out)
            self.assertIn('encSecKey', out)
            self.assertEqual(len(out['encSecKey']), 256)
            self.assertTrue(re.fullmatch(r'[0-9a-f]{256}', out['encSecKey']))
        lrc = self.ne.parse_lrc('[00:12.50]第一句歌词\n[01:02.5]第二句\n[00:05.00][00:25.00]副歌\n无时间戳')
        self.assertEqual(
            lrc,
            [
                {'time': 5.0, 'text': '副歌'},
                {'time': 12.5, 'text': '第一句歌词'},
                {'time': 25.0, 'text': '副歌'},
                {'time': 62.5, 'text': '第二句'},
            ],
        )

    def test_02_qr_login_persistence_settings_and_logout(self):
        cli = self.ne.NetEaseClient()
        self.assertFalse(cli.is_logged_in())

        def fake_post(path, payload, *, cookies=None, timeout=8.0):
            if path == '/weapi/login/qrcode/unikey':
                return {'code': 200, 'unikey': 'abc-qr-key'}, {}
            if path == '/weapi/login/qrcode/client/login':
                return {'code': 803}, {'MUSIC_U': 'secret-music-u-token', '__csrf': 'csrf123'}
            if path == '/weapi/w/nuser/account/get':
                return {'profile': {'userId': 9988, 'nickname': '付总', 'avatarUrl': 'http://p1.music.126.net/a.jpg', 'vipType': 11}}, {}
            raise AssertionError(path)

        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_post):
            qr = cli.qr_create()
            self.assertEqual(qr['key'], 'abc-qr-key')
            self.assertIn('codekey=abc-qr-key', qr['url'])

            chk = cli.qr_check('abc-qr-key')
            self.assertTrue(chk['logged_in'])
            self.assertEqual(chk['code'], 803)
            self.assertEqual(chk['user']['nickname'], '付总')
            self.assertTrue(chk['user']['avatar'].startswith('https://p1.music.126.net/'))

        st = cli.public_status()
        self.assertTrue(st['logged_in'])
        self.assertNotIn('cookies', st)
        self.assertNotIn('secret-music-u-token', json.dumps(st))

        st2 = cli.update_settings({'quality': 'lossless', 'skip_trial': True})
        self.assertEqual(st2['quality'], 'lossless')
        self.assertTrue(st2['skip_trial'])

        st3 = cli.logout()
        self.assertFalse(st3['logged_in'])
        self.assertEqual(st3['quality'], 'lossless')
        self.assertTrue(st3['skip_trial'])

    def test_03_url_resolution_skip_trial_search_fallback_and_voice(self):
        self.ne.save_state({
            'cookies': {'MUSIC_U': 'tok123'},
            'user': {'user_id': 1001, 'nickname': 'Test', 'avatar': '', 'vip_type': 0},
            'quality': 'exhigh',
            'skip_trial': True,
        })
        cli = self.ne.NetEaseClient()

        # 1. skip_trial skips 30s preview
        def fake_trial(path, payload, *, cookies=None, timeout=8.0):
            return {'data': [{'url': 'https://m7.music.126.net/trial.mp3', 'level': 'exhigh', 'freeTrialInfo': {'start': 0, 'end': 30}}]}, {}

        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_trial):
            vk, err, song_only = cli.resolve_track_url('ne:123456')
            self.assertIsNone(vk)
            self.assertIn('跳过试听', err)
            self.assertTrue(song_only, 'VIP trial skip must set song_only=True so engine skips immediately')

        # 1b. skip_trial=False sets trial duration to 30s so early-EOF retry does not trigger
        cli.update_settings({'skip_trial': False})
        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_trial):
            vk_t, err_t, so_t = cli.resolve_track_url('ne:123456')
            self.assertEqual(err_t, '')
            self.assertTrue(vk_t['trial'])
            self.assertEqual(vk_t['duration'], 30)
            self.assertTrue(so_t)
        cli.update_settings({'skip_trial': True})

        # 2. non-trial resolves cleanly
        def fake_ok(path, payload, *, cookies=None, timeout=8.0):
            if path == '/weapi/song/enhance/player/url/v1':
                return {'data': [{'url': 'https://m801.music.126.net/full.mp3', 'level': 'exhigh', 'freeTrialInfo': None}]}, {}
            if path == '/weapi/cloudsearch/get/web':
                raise RuntimeError('blocked')
            if path == '/weapi/search/get':
                return {'result': {'songs': [{'id': 777, 'name': '晴天', 'artists': [{'name': '周杰伦'}], 'album': {'name': '叶惠美'}, 'duration': 269000}]}}, {}
            if path == '/weapi/v3/song/detail':
                return {'songs': [{'id': 777, 'name': '晴天', 'ar': [{'name': '周杰伦'}], 'al': {'name': '叶惠美', 'picUrl': 'http://p2.music.126.net/q.jpg'}, 'dt': 269000, 'fee': 1}]}, {}
            if path == '/weapi/v3/discovery/recommend/songs':
                return {'data': {'dailySongs': [{'id': 888, 'name': '稻香', 'ar': [{'name': '周杰伦'}], 'al': {'name': '魔杰座', 'picUrl': 'https://p1.music.126.net/d.jpg'}, 'dt': 223000}]}}, {}
            raise AssertionError(path)

        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_ok):
            vk2, err2, so2 = cli.resolve_track_url('ne:123456')
            self.assertEqual(err2, '')
            self.assertTrue(so2)
            self.assertEqual(vk2['url'], 'https://m801.music.126.net/full.mp3')
            self.assertEqual(vk2['quality'], 'HQ 极高')

            # Search falls back cleanly from cloudsearch -> legacy search + song detail
            hits = cli.search_songs('晴天')
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]['mid'], 'ne:777')
            self.assertTrue(hits[0]['is_netease'])
            self.assertTrue(hits[0]['vip'])
            self.assertTrue(hits[0]['cover'].startswith('https://p2.music.126.net/'))

            # Voice query routing (including verb after brand: "用网易云放晴天")
            played = []

            class _FakeEngine:
                def play_tracks(self, tracks, idx=0):
                    played.append((tracks, idx))
                    return {'ok': True, 'title': tracks[idx]['title'], 'source': '网易云音乐'}

                def control(self, act):
                    return {'ok': True, 'action': act}

            rv1 = cli.voice_play_query(_FakeEngine(), '用网易云播放每日推荐', '网易云每日推荐')
            self.assertTrue(rv1['ok'])
            self.assertEqual(rv1['title'], '稻香')

            rv2 = cli.voice_play_query(_FakeEngine(), '用网易云放晴天', '用网易云放晴天')
            self.assertTrue(rv2['ok'])
            self.assertEqual(rv2['title'], '晴天')

            rv3 = cli.voice_play_query(_FakeEngine(), '网易云换一首', '网易云换一首')
            self.assertEqual(rv3, {'ok': True, 'action': 'next'})

        # 3. NetEase like_track & is_liked + ffmpeg proxy env stripping
        def fake_like(path, payload, *, cookies=None, timeout=8.0):
            if path == '/weapi/song/like':
                return {'code': 200}, {}
            if path == '/weapi/song/like/get':
                return {'code': 200, 'ids': [777]}, {}
            raise AssertionError(path)

        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_like):
            lk = cli.like_track('ne:777', True)
            self.assertTrue(lk['ok'] and lk['liked'] and lk['mid'] == 'ne:777')
            self.assertIn('网易云', lk['message'])
            self.assertTrue(cli.is_liked('ne:777'))

        env_clean = self.ne.ffmpeg_env({'http_proxy': 'http://127.0.0.1:7890', 'HTTPS_PROXY': 'http://127.0.0.1:7890', 'PATH': '/usr/bin'}, True)
        self.assertNotIn('http_proxy', env_clean)
        self.assertNotIn('HTTPS_PROXY', env_clean)
        self.assertEqual(env_clean['PATH'], '/usr/bin')

    def test_04_round2_voice_isolation_risk_control_and_backup_validation(self):
        self.ne.save_state({
            'cookies': {'MUSIC_U': 'tok123'},
            'user': {'user_id': 1001, 'nickname': 'Test', 'avatar': '', 'vip_type': 0},
            'quality': 'lossless',
            'skip_trial': True,
        })
        cli = self.ne.NetEaseClient()

        # 1. should_route_voice must NEVER hijack explicit QQ / Local / NAS
        self.assertFalse(self.ne.should_route_voice('qq', '每日推荐'))
        self.assertFalse(self.ne.should_route_voice('auto', '用qq音乐播放每日推荐'))
        self.assertFalse(self.ne.should_route_voice('auto', '播放本地的私人fm'))
        self.assertTrue(self.ne.should_route_voice('auto', '每日推荐'))
        self.assertTrue(self.ne.should_route_voice('auto', '用网易云放晴天'))

        # 2. "关闭网易云" pauses instead of searching song "关闭"
        class _FakeEng:
            def control(self, act):
                return {'ok': True, 'action': act}

        self.assertEqual(cli.voice_play_query(_FakeEng(), '关闭网易云', '关闭网易云'), {'ok': True, 'action': 'pause'})

        # 3. -460 risk control fails fast (1 call, song_only=False); skip_trial breaks on first trial (1 call, song_only=True)
        calls = {'n': 0}

        def fake_460(path, payload, *, cookies=None, timeout=8.0):
            calls['n'] += 1
            return {'code': -460, 'message': 'Cheating'}, {}

        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_460):
            vk, err, so = cli.resolve_track_url('ne:999')
            self.assertIsNone(vk)
            self.assertFalse(so)
            self.assertIn('风控', err)
            self.assertEqual(calls['n'], 1)
            self.assertIsNone(cli.is_liked('ne:999'))

        calls['n'] = 0

        def fake_trial_once(path, payload, *, cookies=None, timeout=8.0):
            calls['n'] += 1
            return {'code': 200, 'data': [{'url': 'https://m7.music.126.net/t.mp3', 'level': 'exhigh', 'freeTrialInfo': {'start': 0, 'end': 30}}]}, {}

        with mock.patch.object(self.ne, '_post_weapi', side_effect=fake_trial_once):
            vk, err, so = cli.resolve_track_url('ne:999')
            self.assertIsNone(vk)
            self.assertTrue(so)
            self.assertEqual(calls['n'], 1)

        # 4. restore_backup_state rejects non-dict cookies cleanly
        with self.assertRaises(ValueError):
            self.ne.restore_backup_state({'cookies': 'bad'}, None, preserve_secrets=False)


class TestNetEaseRoutesAndWiring(unittest.IsolatedAsyncioTestCase):
    async def test_01_register_music_routes_direct(self):
        ne = _load_mod('r137_thinksmart_netease_routes', BIN_DIR / 'thinksmart_netease.py')

        class _FakeResp:
            def __init__(self, data=None, status=200, headers=None):
                self.data, self.status, self.headers = data, status, headers or {}

        class _FakeWeb:
            @staticmethod
            def json_response(data, status=200, headers=None):
                return _FakeResp(data, status=status, headers=headers)

        class _FakeRouter:
            def __init__(self):
                self.routes = {}

            def add_get(self, p, h):
                self.routes[('GET', p)] = h

            def add_post(self, p, h):
                self.routes[('POST', p)] = h

        class _FakeApp:
            def __init__(self):
                self.router = _FakeRouter()

        fake_aiohttp = types.ModuleType('aiohttp')
        fake_aiohttp.web = _FakeWeb
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(sys.modules, {'aiohttp': fake_aiohttp}):
            old = os.environ.get('QQMUSIC_CFG_DIR')
            os.environ['QQMUSIC_CFG_DIR'] = td
            try:
                app = _FakeApp()
                ne.register_music_routes(app, engine=None, ctrl_pool=None, json_body_fn=lambda r: r._body)
                self.assertIn(('GET', '/netease_ui.js'), app.router.routes)
                self.assertIn(('GET', '/api/music/netease/status'), app.router.routes)
                self.assertIn(('POST', '/api/music/netease/qr/create'), app.router.routes)
                self.assertIn(('POST', '/api/music/netease/search'), app.router.routes)
                st_r = await app.router.routes[('GET', '/api/music/netease/status')](None)
                self.assertTrue(st_r.data['ok'])
                self.assertFalse(st_r.data['logged_in'])
            finally:
                if old is None:
                    os.environ.pop('QQMUSIC_CFG_DIR', None)
                else:
                    os.environ['QQMUSIC_CFG_DIR'] = old

    def test_02_manifest_csp_safecover_and_house_rules(self):
        sync_mod = _load_mod('r137_sync', REPO_ROOT / 'tools/sync_device.py')
        ota_mod = _load_mod('r137_ota', BIN_DIR / 'thinksmart_ota.py')
        expected = {
            '/usr/local/bin/thinksmart_netease.py': 0o644,
            '/usr/local/share/thinksmart-qqmusic/netease_ui.js': 0o644,
            '/usr/local/share/thinksmart-admin/netease_admin.js': 0o644,
        }
        for hw in ('cd-18781y', 'sd-x501f'):
            smap = {m['remote_path']: m for m in sync_mod.collect_module_files(hardware_model=hw)}
            omap = {m['remote_path']: m for m in ota_mod.collect_device_manifest(DEV_DIR, hardware_model=hw)}
            for rp, mode in expected.items():
                self.assertIn(rp, smap)
                self.assertEqual(smap[rp]['mode'], mode)
                self.assertIn(rp, omap)
                self.assertEqual(omap[rp]['mode'], mode)

        # Static house rules & security wiring
        ui_js = (DEV_DIR / 'qqmusic/web/netease_ui.js').read_text(encoding='utf-8')
        adm_js = (DEV_DIR / 'admin/web/netease_admin.js').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'\d+\.\d+px', ui_js))
        self.assertNotIn('backdrop-filter', ui_js)
        self.assertNotIn('#0b1410', ui_js)
        self.assertNotIn('window.toast(', ui_js)
        self.assertNotIn('window.poll(', ui_js)
        self.assertNotIn('window.state', ui_js)
        self.assertNotIn('window.DEFAULT_COVER', ui_js)
        self.assertNotIn('<select', ui_js)
        self.assertIn('function neEnter()', ui_js)          # r145: one of the four sources, no longer hung onto switchTab from outside
        self.assertNotIn('__ts', ui_js)
        self.assertIsNone(re.search(r'\d+\.\d+px', adm_js))
        self.assertIn('json: {}', adm_js)
        self.assertIn('rChk.status === 401', adm_js)

        ne_py = (BIN_DIR / 'thinksmart_netease.py').read_text(encoding='utf-8')
        self.assertNotIn('(400, 401,', ne_py, 'admin proxy must never forward upstream 401')

        qq_py = (DEV_DIR / 'qqmusic/thinksmart-qqmusic.py').read_text(encoding='utf-8')
        self.assertIn('music\\.126\\.net', qq_py)
        self.assertIn('https://*.music.126.net', qq_py)
        self.assertIn('register_music_routes', qq_py)
        self.assertIn("'-http_proxy', ''", qq_py)

        qq_html = music_page(DEV_DIR / 'qqmusic/web/index.html')
        self.assertIn('music\\.126\\.net', qq_html)
        self.assertIn('<script src="/netease_ui.js"></script>', (DEV_DIR / 'qqmusic/web/index.html').read_text(encoding='utf-8'))

        home_py = (DEV_DIR / 'home/thinksmart-home.py').read_text(encoding='utf-8')
        self.assertIn('https://*.music.126.net', home_py)
        home_html = (DEV_DIR / 'home/web/index.html').read_text(encoding='utf-8')
        self.assertIn('music\\.126\\.net', home_html)

        intercom_py = (DEV_DIR / 'intercom/thinksmart-intercom.py').read_text(encoding='utf-8')
        self.assertIn('"/admin/netease_admin.js"', intercom_py)

        admin_py = (DEV_DIR / 'admin/thinksmart-admin.py').read_text(encoding='utf-8')
        self.assertIn("'arc': 'qqmusic/netease.json'", admin_py)
        self.assertIn('register_admin_routes', admin_py)


if __name__ == '__main__':
    unittest.main()

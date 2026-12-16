"""R76 regression tests: MSM8953 ADSP resilience (4 fixes) + Round-3 deep audit security & data-safety contracts."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import gzip
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import stat
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
_CAND_BIN = REPO_ROOT / 'device' / 'system' / 'bin'
_CAND_SBIN = REPO_ROOT / 'device' / 'system' / 'sbin'
_CAND_CLI = REPO_ROOT / 'device' / 'xiaozhi-client'
SYS_BIN = _CAND_BIN if _CAND_BIN.is_dir() else Path('/usr/local/bin')
SYS_SBIN = _CAND_SBIN if _CAND_SBIN.is_dir() else Path('/usr/local/sbin')
CLIENT_ROOT = _CAND_CLI if _CAND_CLI.is_dir() else Path('/opt/thinksmart/client/current')
for _p in (str(SYS_BIN), str(CLIENT_ROOT)):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)


def _load_script(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _make_jpeg_bytes(w: int = 80, h: int = 60, color=(40, 120, 200)) -> bytes:
    from PIL import Image
    im = Image.new('RGB', (w, h), color)
    buf = io.BytesIO()
    im.save(buf, format='JPEG', quality=85)
    return buf.getvalue()


class AdspResilienceTests(unittest.TestCase):
    def test_01_screen_release_preserves_seq_when_activity_false(self):
        from thinksmart_client import device

        with tempfile.TemporaryDirectory() as td:
            hint_p = Path(td) / 'thinksmart-screen.json'
            hint_p.write_text(json.dumps({'hold': True, 'seq': 123456789}), encoding='utf-8')
            with mock.patch.object(device, 'HINT_PATH', hint_p):
                scr = device.Screen()
                scr.release(activity=False)
                out1 = json.loads(hint_p.read_text(encoding='utf-8'))
                self.assertFalse(out1['hold'])
                self.assertEqual(out1['seq'], 123456789)

                # Explicit conversation hold -> default release(activity=True) still bumps seq
                scr.hold()
                held_seq = json.loads(hint_p.read_text(encoding='utf-8'))['seq']
                self.assertGreater(held_seq, 123456789)
                scr.release()
                rel_seq = json.loads(hint_p.read_text(encoding='utf-8'))['seq']
                self.assertGreater(rel_seq, held_seq)

        app_src = (CLIENT_ROOT / 'thinksmart_client' / 'app.py').read_text(encoding='utf-8')
        self.assertIn('self.screen.release(activity=False)', app_src)

    def test_02_web_current_build_uses_static_asset_fingerprint_without_start_timestamp(self):
        web_path = CLIENT_ROOT / 'thinksmart_client' / 'web.py'
        web_src = web_path.read_text(encoding='utf-8')
        self.assertNotIn("BUILD = str(int(time.time()))", web_src)
        self.assertIn('_BUILD_ASSETS', web_src)

        try:
            from thinksmart_client import web as cli_web
        except (ImportError, OSError):
            self.skipTest('client runtime deps or native libopus unavailable in this interpreter')

        with tempfile.TemporaryDirectory() as td:
            v2 = Path(td) / 'v2'
            v2.mkdir()
            for fn in ('index.html', 'app.css', 'app.js', 'settings.js'):
                (v2 / fn).write_text(f'// {fn} v1\n', encoding='utf-8')
            with mock.patch.object(cli_web, 'WEB', Path(td)):
                cli_web._BUILD_MEMO.update({'at': 0.0, 'val': ''})
                b1 = cli_web._current_build()
                # Simulate backend restart (fresh memo, unchanged files): build MUST stay identical
                cli_web._BUILD_MEMO.update({'at': 0.0, 'val': ''})
                b2 = cli_web._current_build()
                self.assertEqual(b1, b2)
                self.assertTrue(b1.startswith(f'{cli_web.__version__}-'))

                # Modify a static frontend file: build MUST change
                (v2 / 'app.js').write_text('// app.js v2 changed content!\n', encoding='utf-8')
                cli_web._BUILD_MEMO.update({'at': 0.0, 'val': ''})
                b3 = cli_web._current_build()
                self.assertNotEqual(b1, b3)

    def test_03_audio_stall_circuit_breaker_degrades_and_auto_recovers(self):
        try:
            from thinksmart_client import app as cli_app
        except (ImportError, OSError):
            self.skipTest('client runtime deps or native libopus not installed in local interpreter')

        class _FakeStream:
            def __init__(self, active=True):
                self.active = active

        class _FakeAudio:
            def __init__(self):
                self._streams = [_FakeStream(True), _FakeStream(True)]
                self._in_ticks = 0
                self._out_ticks = 0
                self._stalled_msg = 'no speaker callback for 6 s'

            def stalled(self):
                return self._stalled_msg

            def callbacks_healthy(self):
                return (
                    bool(self._streams)
                    and all(s.active for s in self._streams)
                    and self._in_ticks > 0
                    and self._out_ticks > 0
                    and self.stalled() is None
                )

        with tempfile.TemporaryDirectory() as td:
            stall_file = Path(td) / 'thinksmart-audio-stall.json'
            cli = object.__new__(cli_app.Client)
            cli.audio = _FakeAudio()
            cli.hub_seen = time.monotonic()
            cli._audio_degraded = False
            cli._audio_error = ''
            cli._audio_healthy_cleared = False
            cli._audio_stall_state_path = stall_file

            exits: list[int] = []
            # 1st stall within 300s -> restart
            self.assertFalse(cli._handle_audio_stall('no speaker callback for 6 s', now=1000.0, exit_fn=exits.append))
            self.assertEqual(exits, [1])
            self.assertFalse(cli._audio_degraded)

            # 2nd stall within 300s -> restart
            self.assertFalse(cli._handle_audio_stall('no speaker callback for 6 s', now=1020.0, exit_fn=exits.append))
            self.assertEqual(exits, [1, 1])
            self.assertFalse(cli._audio_degraded)

            # 3rd stall within 300s -> circuit breaker trips, stays in degraded mode (no exit!)
            self.assertTrue(cli._handle_audio_stall('no speaker callback for 6 s', now=1040.0, exit_fn=exits.append))
            self.assertEqual(exits, [1, 1])
            self.assertTrue(cli._audio_degraded)
            h_bad = cli.health()
            self.assertFalse(h_bad['audio'])
            self.assertIn('no speaker callback', h_bad['audio_error'])

            # Subsequent stalls while degraded never exit
            self.assertTrue(cli._handle_audio_stall('no speaker callback for 12 s', now=1050.0, exit_fn=exits.append))
            self.assertEqual(exits, [1, 1])

            # Callbacks recover -> leaves degraded mode, keeps stall file until sustained 60s healthy
            cli.audio._stalled_msg = None
            cli.audio._in_ticks = 6
            cli.audio._out_ticks = 6
            self.assertTrue(cli.audio.callbacks_healthy())
            cli._on_audio_healthy(now=1060.0)
            self.assertFalse(cli._audio_degraded)
            self.assertEqual(cli._audio_error, '')
            self.assertTrue(stall_file.exists(), 'stall file must survive brief 0.2s callback burst')
            h_ok = cli.health()
            self.assertTrue(h_ok['audio'])
            self.assertIsNone(h_ok['audio_error'])
            # Sustained 60s continuous healthy callbacks clears the stall file
            cli._on_audio_healthy(now=1125.0)
            self.assertFalse(stall_file.exists())

            # After 300s window expires, restarts counter resets cleanly
            cli._write_stall_restarts([1000.0, 1020.0])
            self.assertEqual(cli._read_stall_restarts(1350.0), [])

    def test_04_thinksmart_mic_inprocess_exponential_backoff(self):
        mic_path = SYS_BIN / 'thinksmart-mic'
        mic_src = mic_path.read_text(encoding='utf-8')
        self.assertIn('MAX_ARECORD_RESPAWNS = 5', mic_src)
        self.assertIn('BACKOFF_BASE_SECONDS = 5.0', mic_src)
        self.assertIn('BACKOFF_MAX_SECONDS = 300.0', mic_src)
        self.assertNotIn("sys.exit(f'arecord exited", mic_src)

        with mock.patch.dict(os.environ, {'XDG_RUNTIME_DIR': tempfile.gettempdir()}):
            mic = _load_script('ts_mic_r76', mic_path)
        for i in range(1, 6):
            self.assertAlmostEqual(mic.next_retry_delay(i), 0.15)
        self.assertEqual(mic.next_retry_delay(6), 5.0)
        self.assertEqual(mic.next_retry_delay(7), 10.0)
        self.assertEqual(mic.next_retry_delay(8), 20.0)
        self.assertEqual(mic.next_retry_delay(9), 40.0)
        self.assertEqual(mic.next_retry_delay(10), 80.0)
        self.assertEqual(mic.next_retry_delay(11), 160.0)
        self.assertEqual(mic.next_retry_delay(12), 300.0)
        self.assertEqual(mic.next_retry_delay(20), 300.0)


class Round3SecurityAndDataSafetyTests(unittest.TestCase):
    def test_05_voice_sock_isolation_and_user_tracker_turn_reset(self):
        ctl_path = SYS_SBIN / 'thinksmart-muse-ctl'
        voice_path = SYS_SBIN / 'thinksmart-muse-voice'
        ctl_src = ctl_path.read_text(encoding='utf-8')
        self.assertIn('DEFAULT_VOICE_SOCK = "/run/user/1000/thinksmart-muse-voice.sock"', ctl_src)
        self.assertIn('0o3775', ctl_src)

        mv_src = (CLIENT_ROOT / 'thinksmart_client' / 'muse_voice.py').read_text(encoding='utf-8')
        self.assertIn("DEFAULT_VOICE_SOCK = '/run/user/1000/thinksmart-muse-voice.sock'", mv_src)

        voice = _load_script('ts_muse_voice_r76', voice_path)
        self.assertTrue(hasattr(voice, '_verify_server_peer_uid'))

        class _FakeTx:
            def __init__(self):
                self.msgs = []

            def enqueue_json(self, obj):
                self.msgs.append(obj)

        tx = _FakeTx()
        tr = voice._UserTranscriptTracker(tx)
        tr.feed({'type': 'input_audio_buffer.speech_started', 'item_id': 'item_1'})
        self.assertEqual(tr.active_item, 'item_1')
        tr.feed({'type': 'hatch.voice.input_suppressed', 'item_id': 'item_1'})
        self.assertEqual(tr.active_item, '')
        tr.feed({'type': 'input_audio_buffer.speech_started', 'item_id': 'item_2'})
        tr.feed({'type': 'conversation.item.input_audio_transcription.completed', 'item_id': 'item_2', 'transcript': '你好'})
        tr.end_turn()
        self.assertEqual(tr.active_item, '')

        if hasattr(os, 'geteuid') and hasattr(socket, 'AF_UNIX'):
            ctl = _load_script('ts_muse_ctl_r76', ctl_path)
            with tempfile.TemporaryDirectory() as td:
                bad_dir = Path(td) / 'shared'
                bad_dir.mkdir(mode=0o775)
                os.chmod(bad_dir, 0o775)
                sock_p = bad_dir / 'voice.sock'
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    srv.bind(str(sock_p))
                    with mock.patch.dict(os.environ, {'THINKSMART_MUSE_STATE_DIR': td, 'THINKSMART_MUSE_VOICE_SOCK': str(sock_p)}):
                        p_res, err = ctl._validate_voice_sock(str(sock_p))
                    self.assertIsNone(p_res)
                    self.assertIn('不安全', err or '')
                finally:
                    srv.close()

    def test_06_clash_yaml_hardening_proxy_ssrf_and_ota_protected_prefix(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('PyYAML not installed in this interpreter')
        deps = _load_script('thinksmart_deps_r76', SYS_BIN / 'thinksmart_deps.py')
        ota = _load_script('thinksmart_ota_r76', SYS_BIN / 'thinksmart_ota.py')

        self.assertIn('/var/lib/musegadget-storage/', ota._PROTECTED_PREFIXES)

        # Internal loopback ports blocked, Clash :7890 still allowed
        ok_p, err_p = deps.validate_proxy_url('http://127.0.0.1:7890')
        self.assertIsNone(err_p)
        self.assertEqual(ok_p, 'http://127.0.0.1:7890')
        for bad_px in ('http://127.0.0.1:9090', 'http://127.0.0.1:8090', 'http://127.0.0.1:8095', 'http://169.254.169.254:80'):
            res_p, err_bad = deps.validate_proxy_url(bad_px)
            self.assertEqual(res_p, '', bad_px)
            self.assertTrue(err_bad, bad_px)

        # Dangerous Clash keys stripped
        raw_yaml = """
port: 7891
socks-port: 7892
listeners:
  - name: evil
    type: http
    port: 18080
    listen: 0.0.0.0
tunnels:
  - tcp,0.0.0.0:9999,127.0.0.1:22
geox-url:
  mmdb: http://127.0.0.1:8095/evil
authentication:
  - "u:p"
hosts:
  "api.github.com": 127.0.0.1
dns:
  enable: true
  listen: 0.0.0.0:53
proxies:
  - name: NodeA
    type: ss
    server: 1.2.3.4
    port: 443
    cipher: aes-128-gcm
    password: secret
proxy-groups:
  - name: Proxy
    type: select
    proxies: [NodeA]
"""
        norm_text, summary, _notes = deps.normalize_clash_config_yaml(raw_yaml)
        self.assertEqual(summary['proxy_count'], 1)
        for forbidden in ('listeners:', 'tunnels:', 'geox-url:', 'authentication:', 'hosts:', 'socks-port:', '0.0.0.0:53'):
            self.assertNotIn(forbidden, norm_text)
        self.assertIn('external-controller: 127.0.0.1:9090', norm_text)

        # HTTPS -> HTTP downgrade blocked in subscription redirect handler
        rh = deps._ClashSubRedirectHandler(check_dns=False)
        orig_req = mock.Mock()
        orig_req.type = 'https'
        orig_req.full_url = 'https://sub.example.com/clash.yaml'
        with self.assertRaises(deps._SubBlockedError):
            rh.redirect_request(orig_req, None, 302, 'Found', {}, 'http://sub.example.com/clash.yaml')

        # Gzip subscription decompressed cleanly
        gz_payload = gzip.compress(b'proxies:\n  - name: N1\n    type: ss\n    server: 1.1.1.1\n    port: 443\n')

        class _FakeResp:
            status = 200
            headers = {'Content-Encoding': 'gzip'}
            def __init__(self):
                self._chunks = [gz_payload, b'']
            def read(self, _n=-1):
                return self._chunks.pop(0) if self._chunks else b''
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        fake_opener = mock.Mock()
        fake_opener.open.return_value = _FakeResp()
        with mock.patch.object(deps, '_verify_sub_host_dns', return_value=None), \
             mock.patch.object(deps, '_active_wifi_http_proxy', return_value=''), \
             mock.patch.object(deps.urllib.request, 'build_opener', return_value=fake_opener):
            txt, _info = deps.download_clash_subscription('https://example.com/sub', tcp_check_fn=lambda _h, _p: False)
        self.assertIn('N1', txt)

    def test_07_photos_quota_507_no_prune_and_taken_at_cleared_and_xml_guard(self):
        if os.name == 'nt':
            self.skipTest('thinksmart_photos uses POSIX fcntl')
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest('Pillow not installed in this interpreter')
        import thinksmart_photos as ph

        with tempfile.TemporaryDirectory() as td:
            hs = Path(td)
            jpg = _make_jpeg_bytes(120, 90)
            ph.clear_ram_cache()
            # 1) Malformed WebDAV URL raises PhotoError (not bare ValueError)
            with self.assertRaises(ph.PhotoError):
                ph._build_webdav_base_url({'host': 'http://192.168.50.10:badport', 'path': '/'})

            # 2) XML DOCTYPE rejected in _webdav_propfind
            fake_resp = mock.MagicMock()
            fake_resp.read.return_value = b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "boom">]><d:multistatus xmlns:d="DAV:"/>'
            fake_resp.__enter__.return_value = fake_resp
            fake_resp.__exit__.return_value = False
            fake_opener = mock.Mock()
            fake_opener.open.return_value = fake_resp
            with mock.patch.object(ph, '_webdav_opener', return_value=fake_opener):
                with self.assertRaises(ph.PhotoError):
                    ph._webdav_propfind('http://192.168.50.10:5005/', {'host': 'http://192.168.50.10:5005'})

            # 3) taken_at_cleared persists across stream re-sync & prefetch
            ph.save_nas_config({
                'enabled': True, 'protocol': 'webdav', 'mode': 'stream',
                'host': 'http://192.168.50.10:5005', 'path': '/photos', 'prune_missing': True,
            }, home_state=hs)
            items = [('http://192.168.50.10:5005/photos/IMG_20250601.jpg', 'IMG_20250601.jpg')]
            with mock.patch.object(ph, '_collect_webdav_images', return_value=items):
                ph.sync_nas_blocking(home_state=hs, prefetch_after=False)
            lib1 = ph.list_library(hs)
            pid = lib1['photos'][0]['id']
            self.assertEqual(lib1['photos'][0]['taken_at'], '2025-06-01')
            ph.update_photos([pid], {'taken_at': ''}, home_state=hs)
            self.assertEqual(ph.list_library(hs)['photos'][0]['taken_at'], '')
            # Re-sync in stream mode must NOT resurrect taken_at from filename
            with mock.patch.object(ph, '_collect_webdav_images', return_value=items):
                ph.sync_nas_blocking(home_state=hs, prefetch_after=False)
            self.assertEqual(ph.list_library(hs)['photos'][0]['taken_at'], '')
            # Fetch into RAM must NOT resurrect taken_at either
            with mock.patch.object(ph, '_webdav_download', return_value=jpg):
                _b, _et, meta, _rem = ph.load_photo_media(pid, thumb=False, home_state=hs)
            self.assertEqual(meta.get('taken_at'), '')

            # 4) Cache mode 507 quota-full MUST NOT prune unvisited existing NAS photos!
            ph.save_nas_config({
                'enabled': True, 'protocol': 'webdav', 'mode': 'cache',
                'host': 'http://192.168.50.10:5005', 'path': '/photos', 'prune_missing': True,
            }, home_state=hs)
            u1 = ('http://192.168.50.10:5005/photos/a1.jpg', 'a1.jpg')
            u2 = ('http://192.168.50.10:5005/photos/a2.jpg', 'a2.jpg')
            u3 = ('http://192.168.50.10:5005/photos/a3.jpg', 'a3.jpg')
            with mock.patch.object(ph, '_collect_webdav_images', return_value=[u1, u2]), \
                 mock.patch.object(ph, '_webdav_download', return_value=jpg):
                ph.sync_nas_blocking(home_state=hs, prefetch_after=False)
            self.assertEqual(len(ph.list_library(hs)['photos']), 2)
            # Now u3 comes first and hits MAX_PHOTOS=2 (507); u1 and u2 MUST survive!
            with mock.patch.object(ph, 'MAX_PHOTOS', 2), \
                 mock.patch.object(ph, '_collect_webdav_images', return_value=[u3, u1, u2]), \
                 mock.patch.object(ph, '_webdav_download', return_value=jpg):
                st = ph.sync_nas_blocking(home_state=hs, prefetch_after=False)
            self.assertFalse(st['ok'])
            self.assertEqual(st['pruned'], 0)
            self.assertEqual(len(ph.list_library(hs)['photos']), 2)

    def test_08_goodnight_scene_expiry_unified(self):
        mp = _load_script('thinksmart_muse_policy_r76', SYS_BIN / 'thinksmart_muse_policy.py')

        # Started at 23:00; at 08:00 next morning (end_h=7), expired!
        since_dt = datetime(2026, 12, 15, 23, 0, tzinfo=timezone.utc)
        next_morn = datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc)
        night_mid = datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc)
        self.assertTrue(mp.goodnight_scene_expired(int(since_dt.timestamp()), now_dt=next_morn, end_h=7))
        self.assertFalse(mp.goodnight_scene_expired(int(since_dt.timestamp()), now_dt=night_mid, end_h=7))

    def test_09_airplay_controlled_in_sound_not_plugins(self):
        tp = _load_script('thinksmart_plugins_r76', SYS_BIN / 'thinksmart_plugins.py')

        self.assertNotIn('airplay', tp.PLUGIN_BY_ID)
        self.assertNotIn('airplay', tp.DEFAULT_FLAGS)
        upd, err = tp.expand_plugin_updates({'airplay': False})
        self.assertIsNone(upd)
        self.assertTrue(err)

        v2_html_p = CLIENT_ROOT / 'web' / 'v2' / 'index.html'
        if v2_html_p.is_file():
            v2_html = v2_html_p.read_text(encoding='utf-8')
            sound_sec = v2_html.split('<section class="sec" data-sec="sound">')[1].split('</section>')[0]
            self.assertIn('id="airplayCard"', sound_sec)
            self.assertIn('id="airplaySwitch"', sound_sec)

        adm_html_p = REPO_ROOT / 'device' / 'admin' / 'web' / 'index.html'
        if not adm_html_p.is_file():
            adm_html_p = Path('/usr/local/share/thinksmart-admin/index.html')
        if adm_html_p.is_file():
            adm_html = adm_html_p.read_text(encoding='utf-8')
            self.assertIn('id="devAirplayEn"', adm_html)

        try:
            from thinksmart_client import app as cli_app, net_ctl, plugins as cli_plugins
        except (ImportError, OSError):
            return

        async def _run():
            published = []
            saved = []
            dummy = types.SimpleNamespace(
                cfg={},
                _airplay_pref=True,
                airplay_state=None,
                airplay_lock=asyncio.Lock(),
                events=types.SimpleNamespace(publish=lambda ev, data: published.append((ev, data))),
            )
            dummy.refresh_airplay = types.MethodType(cli_app.Client.refresh_airplay, dummy)
            dummy.set_airplay = types.MethodType(cli_app.Client.set_airplay, dummy)
            dummy._init_airplay = types.MethodType(cli_app.Client._init_airplay, dummy)

            fake_off = {'ok': True, 'available': True, 'enabled': False, 'unit_enabled': False, 'mirroring': False, 'streaming': False, 'name': 'ThinkSmart'}
            with mock.patch.object(cli_plugins, 'has_profile', return_value=True), \
                 mock.patch.object(cli_plugins, 'call_plugin_ctl_async', side_effect=AssertionError('must not route AirPlay through plugins')) as m_plg, \
                 mock.patch.object(net_ctl, 'set_airplay_sync', return_value=fake_off) as m_set, \
                 mock.patch.object(cli_app.config, 'save', side_effect=lambda **kw: saved.append(kw)):
                st = await dummy.set_airplay(False)
                self.assertTrue(st['ok'])
                self.assertFalse(st['enabled'])
                m_set.assert_called_once_with(False)
                m_plg.assert_not_called()
                self.assertEqual(dummy._airplay_pref, False)
                self.assertEqual(dummy.cfg.get('airplay'), False)
                self.assertEqual(saved, [{'airplay': False}])

            # _init_airplay reconciles solely against _airplay_pref (sound config), not plugins
            dummy._airplay_pref = True
            fake_on = dict(fake_off, enabled=True, unit_enabled=True)
            with mock.patch.object(cli_plugins, 'has_profile', return_value=True), \
                 mock.patch.object(net_ctl, 'airplay_status_sync', return_value=fake_off), \
                 mock.patch.object(net_ctl, 'set_airplay_sync', return_value=fake_on) as m_set2, \
                 mock.patch.object(cli_app.config, 'save', side_effect=lambda **kw: saved.append(kw)):
                await dummy._init_airplay()
                m_set2.assert_called_once_with(True)

        asyncio.run(_run())


if __name__ == '__main__':
    unittest.main(verbosity=2)

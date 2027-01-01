"""R77 regression tests: Round-4 adversarial deep audit (ADSP recovery, SSRF, YAML bomb, Photos OOM/EXIF/UTF-16/RAM-cache, Muse & Admin)."""
from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import time
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[2]
_CAND_BIN = REPO_ROOT / 'device' / 'system' / 'bin'
_CAND_SBIN = REPO_ROOT / 'device' / 'system' / 'sbin'
_CAND_CLI = REPO_ROOT / 'device' / 'xiaozhi-client'
_CAND_KIOSK = REPO_ROOT / 'device' / 'kiosk'
SYS_BIN = _CAND_BIN if _CAND_BIN.is_dir() else Path('/usr/local/bin')
SYS_SBIN = _CAND_SBIN if _CAND_SBIN.is_dir() else Path('/usr/local/sbin')
CLIENT_ROOT = _CAND_CLI if _CAND_CLI.is_dir() else Path('/opt/thinksmart/client/current')
KIOSK_ROOT = _CAND_KIOSK if _CAND_KIOSK.is_dir() else Path('/usr/local/bin')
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


class Round4ClientAdspAndScreenTests(unittest.TestCase):
    def test_01_audio_partial_start_cleanup_and_single_worker_restart(self):
        try:
            from thinksmart_client import audio as cli_audio
        except (ImportError, OSError):
            self.skipTest('client runtime deps unavailable in this interpreter')

        closed_in: list[str] = []
        worker_spawns = [0]

        class _FakeIn:
            def __init__(self, **_kw):
                self.active = True

            def start(self):
                pass

            def stop(self):
                closed_in.append('stop')

            def close(self):
                closed_in.append('close')

        class _FakeOutFail:
            def __init__(self, **_kw):
                raise RuntimeError('PipeWire unavailable')

        class _FakeOutOk:
            def __init__(self, **_kw):
                self.active = True

            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        class _FakeThread:
            def __init__(self, **_kw):
                worker_spawns[0] += 1

            def start(self):
                pass

        a = object.__new__(cli_audio.Audio)
        a._q = cli_audio.CaptureQueue()
        a._streams = []
        a._worker_started = False
        a._started_at = 0.0
        a._audio_op_lock = cli_audio.threading.Lock()
        a.last_in = a.last_out = 0.0
        a._in_ticks = a._out_ticks = 0
        a._in_cb = lambda *args: None
        a._out_cb = lambda *args: None
        a._work = lambda: None

        fake_sd_fail = types.SimpleNamespace(RawInputStream=_FakeIn, RawOutputStream=_FakeOutFail)
        with mock.patch.object(cli_audio, 'sd', fake_sd_fail), \
             mock.patch.object(cli_audio.threading, 'Thread', _FakeThread):
            with self.assertRaises(RuntimeError):
                a.start()
        self.assertEqual(a._streams, [])
        self.assertEqual(closed_in, ['stop', 'close'])
        self.assertEqual(worker_spawns[0], 1)

        # Retry via restart() succeeds without spawning a 2nd worker thread
        first_floor = a._q.floor
        fake_sd_ok = types.SimpleNamespace(RawInputStream=_FakeIn, RawOutputStream=_FakeOutOk)
        with mock.patch.object(cli_audio, 'sd', fake_sd_ok), \
             mock.patch.object(cli_audio.threading, 'Thread', _FakeThread):
            a.restart()
        self.assertEqual(len(a._streams), 2)
        self.assertLessEqual(a._q.floor, a.last_in)
        self.assertGreater(a._q.floor, first_floor)
        self.assertEqual(worker_spawns[0], 1)
        # Brief callbacks (< 60s) are healthy but NOT sustained_healthy
        a._in_ticks = 10
        a._out_ticks = 10
        self.assertTrue(a.callbacks_healthy())
        self.assertFalse(a.sustained_healthy(min_seconds=60.0))
        a._started_at = time.monotonic() - 65.0
        a._in_ticks = 2000
        a._out_ticks = 1500
        self.assertTrue(a.sustained_healthy(min_seconds=60.0))

    def test_02_screen_cold_boot_passive_seq_zero_and_degraded_say_blocked(self):
        from thinksmart_client import device
        with tempfile.TemporaryDirectory() as td:
            hint_p = Path(td) / 'thinksmart-screen.json'
            with mock.patch.object(device, 'HINT_PATH', hint_p):
                scr = device.Screen()
                scr.release(activity=False)
                d = json.loads(hint_p.read_text(encoding='utf-8'))
                self.assertEqual(d['seq'], 0)
                self.assertFalse(d['hold'])
                scr.poke()
                d2 = json.loads(hint_p.read_text(encoding='utf-8'))
                self.assertGreater(d2['seq'], 0)

        try:
            from thinksmart_client import app as cli_app
        except (ImportError, OSError):
            return
        cli = object.__new__(cli_app.Client)
        cli._audio_degraded = True
        cli.state = 'idle'
        cli.uploading = False
        cli.awaiting_text = False
        cli.ring = None
        cli.audio = types.SimpleNamespace(_streams=[], stalled=lambda: None)
        cli.in_turn = lambda: False
        cli._intercom_active = lambda: False
        cli._muse_call_active = lambda: False
        self.assertTrue(cli._say_internal_blocked())

    def test_03_net_ctl_airplay_force_refresh_and_no_stale_error_cache(self):
        from thinksmart_client import net_ctl
        with mock.patch.object(net_ctl, 'subprocess') as m_sp, \
             mock.patch.object(net_ctl.os.path, 'isfile', return_value=True):
            m_sp.SubprocessError = Exception
            m_sp.run.side_effect = OSError('dbus not ready')
            st_err = net_ctl.airplay_status_sync(force=True)
            self.assertFalse(st_err['ok'])

        # set_airplay_sync must pass force=True to airplay_status_sync after systemctl
        seen_force: list[bool] = []

        def fake_status(force: bool = False):
            seen_force.append(force)
            return {'ok': True, 'available': True, 'enabled': False, 'unit_enabled': False, 'mirroring': False, 'streaming': False, 'name': 'ThinkSmart'}

        fake_ok_proc = types.SimpleNamespace(returncode=0, stdout='', stderr='')
        with mock.patch.object(net_ctl.subprocess, 'run', return_value=fake_ok_proc), \
             mock.patch.object(net_ctl, 'airplay_status_sync', side_effect=fake_status):
            res = net_ctl.set_airplay_sync(False)
        self.assertTrue(res['ok'])
        self.assertEqual(seen_force, [True])

    def test_04_muse_policy_atomic_fstat_sig_and_voice_frame_guard(self):
        import thinksmart_muse_policy as mp
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / 'policy.json'
            with mock.patch.dict(os.environ, {'THINKSMART_MUSE_POLICY_FILE': str(p)}):
                pol0 = mp.load_policy(path=p)
                self.assertIsNotNone(pol0)
                mp.save_policy({'night_dnd': {'enabled': True, 'start_hour': 21, 'end_hour': 8}}, path=p)
                pol1 = mp.load_policy(path=p)
                self.assertTrue(pol1['night_dnd']['enabled'])
                self.assertEqual(pol1['night_dnd']['start_hour'], 21)
                p.unlink()
                pol2 = mp.load_policy(path=p)
                # Deleted policy must revert cleanly to default, never serve cached stale data
                self.assertEqual(pol2['night_dnd']['start_hour'], mp.DEFAULT_NIGHT_DND['start_hour'])

        voice_src = (SYS_SBIN / 'thinksmart-muse-voice').read_text(encoding='utf-8')
        self.assertIn('elif kind == FRAME_SPK:', voice_src)
        self.assertIn('resp_user_map', voice_src)
        mic_src = (SYS_BIN / 'thinksmart-mic').read_text(encoding='utf-8')
        self.assertIn('HEALTHY_RESET_BYTES', mic_src)
        self.assertIn('rec.wait(timeout=2)', mic_src)


class Round4SecurityAndPhotosTests(unittest.TestCase):
    def test_05_ssrf_shorthand_octal_hex_ip6_yaml_bomb_and_ntp(self):
        deps = _load_script('thinksmart_deps_r77', SYS_BIN / 'thinksmart_deps.py')
        ota = _load_script('thinksmart_ota_r77', SYS_BIN / 'thinksmart_ota.py')

        for bad_px in (
            'http://127.1:8097',
            'http://0177.0.0.1:8097',
            'http://0x7f.0.0.1:8097',
            'http://0x7f000001:8097',
            'http://ip6-localhost:8097',
            'http://ip6-loopback:9090',
        ):
            r1, e1 = deps.validate_proxy_url(bad_px)
            self.assertEqual(r1, '', bad_px)
            self.assertTrue(e1, bad_px)
            r2, e2 = ota._validate_aux_proxy_url(bad_px)
            self.assertEqual(r2, '', bad_px)
            self.assertTrue(e2, bad_px)

        # DNS resolution SSRF block on proxy hostname
        with mock.patch.object(deps.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('169.254.169.254', 80))]):
            r_dns, e_dns = deps.validate_proxy_url('http://meta.evil.test:80')
            self.assertEqual(r_dns, '')
            self.assertTrue(e_dns)

        # Subscription URL rejects shorthand/octal/hex & localhost aliases
        for bad_sub in (
            'http://127.1:8097/sub',
            'http://0177.0.0.1:8097/sub',
            'http://0x7f000001:8097/sub',
            'http://localhost.localdomain:9090/configs',
            'http://ip6-localhost:8097/sub',
        ):
            u, eu = deps.validate_clash_subscription_url(bad_sub)
            self.assertEqual(u, '', bad_sub)
            self.assertTrue(eu, bad_sub)

        # 308 redirect handler supported
        self.assertTrue(hasattr(deps._ClashSubRedirectHandler, 'http_error_308'))
        self.assertTrue(hasattr(deps._TrustedRedirectHandler, 'http_error_308'))

        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest('PyYAML unavailable in this interpreter')

        # 18-level Billion-Laughs YAML alias bomb must be rejected (2^18 > 120k logical nodes)
        lines = ['a0: &a0 ["x", "x"]']
        for i in range(1, 19):
            lines.append(f'a{i}: &a{i} [*a{i-1}, *a{i-1}]')
        lines.append('proxies:\n  - {name: N1, type: ss, server: 1.2.3.4, port: 443, cipher: aes-128-gcm, password: p}')
        bomb_yaml = '\n'.join(lines)
        with self.assertRaises(RuntimeError):
            deps.normalize_clash_config_yaml(bomb_yaml)

        # ntp key stripped and no YAML aliases emitted
        ntp_yaml = """
ntp:
  enable: true
  write-to-system: true
  server: time.evil.example
proxies:
  - &p1 {name: N1, type: ss, server: 1.2.3.4, port: 443, cipher: aes-128-gcm, password: p}
proxy-groups:
  - name: Proxy
    type: select
    proxies: [N1]
"""
        norm, _stats, _notes = deps.normalize_clash_config_yaml(ntp_yaml)
        self.assertNotIn('write-to-system', norm)
        self.assertNotIn('\nntp:', '\n' + norm)
        self.assertNotIn('&id', norm)

        # _safe_extract_ui_tar rejects backslash paths and preserves existing UI on failure
        with tempfile.TemporaryDirectory() as td:
            ui_dir = Path(td) / 'ui'
            ui_dir.mkdir()
            (ui_dir / 'index.html').write_text('OLD_UI', encoding='utf-8')
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode='w:gz') as tf:
                ti = tarfile.TarInfo('bad\\path.js')
                ti.size = 3
                tf.addfile(ti, io.BytesIO(b'abc'))
            with self.assertRaises(RuntimeError):
                deps._safe_extract_ui_tar(buf.getvalue(), ui_dir)
            self.assertEqual((ui_dir / 'index.html').read_text(encoding='utf-8'), 'OLD_UI')

    def test_06_photos_utf16_xml_exif_subifd_oom_cap_and_cross_proc_ram_evict(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest('Pillow unavailable in this interpreter')
        import thinksmart_photos as ph

        # 1) UTF-16 DOCTYPE/ENTITY XML must be rejected by expat guard
        utf16_xxe = '<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE a [<!ENTITY x "boom">]><a/>'.encode('utf-16')
        with self.assertRaises(ph.PhotoError):
            ph._assert_safe_xml_bytes(utf16_xxe)

        # 2) Exif Sub-IFD DateTimeOriginal (36867) must be extracted accurately
        im = Image.new('RGB', (64, 48), (10, 20, 30))
        exif = im.getexif()
        exif[0x8769] = {36867: '2023:05:19 14:22:10'}
        exif[306] = '2026:01:01 00:00:00'
        buf = io.BytesIO()
        im.save(buf, format='JPEG', exif=exif.tobytes())
        _d, _t, _w, _h, _o, _bg, taken = ph._transcode_photo_bytes(buf.getvalue())
        self.assertEqual(taken, '2023-05-19')

        # 3) Non-JPEG huge pixel cap enforced before decode
        png_buf = io.BytesIO()
        Image.new('RGBA', (100, 100), (10, 20, 30, 128)).save(png_buf, format='PNG')
        with mock.patch.object(ph, 'MAX_NON_JPEG_PIXELS', 5000):
            with self.assertRaises(ph.PhotoError) as ctx:
                ph._transcode_photo_bytes(png_buf.getvalue())
            self.assertEqual(ctx.exception.status, 413)

        # 4) Cross-process delete in index.json evicts stale RAM cache in load_photo_media
        with tempfile.TemporaryDirectory() as td:
            hs = Path(td)
            ph.save_nas_config({'enabled': True, 'protocol': 'webdav', 'mode': 'stream', 'host': 'http://192.168.50.10:5005', 'path': '/p'}, home_state=hs)
            with mock.patch.object(ph, '_collect_webdav_images', return_value=[('http://192.168.50.10:5005/p/a.jpg', 'a.jpg')]):
                ph.sync_nas_blocking(home_state=hs, prefetch_after=False)
            pid = ph.list_library(hs)['photos'][0]['id']
            with mock.patch.object(ph, '_webdav_download', return_value=buf.getvalue()):
                media1 = ph.load_photo_media(pid, thumb=False, home_state=hs)
            self.assertIsNotNone(media1)
            # Simulate another process (Admin) editing index.json directly to delete pid
            idx_p = ph.photos_root(hs) / 'index.json'
            raw_idx = json.loads(idx_p.read_text(encoding='utf-8'))
            raw_idx['photos'] = []
            raw_idx['rev'] = int(raw_idx.get('rev', 0)) + 1
            time.sleep(0.01)
            idx_p.write_text(json.dumps(raw_idx), encoding='utf-8')
            self.assertIsNone(ph.load_photo_media(pid, thumb=False, home_state=hs))


if __name__ == '__main__':
    unittest.main(verbosity=2)

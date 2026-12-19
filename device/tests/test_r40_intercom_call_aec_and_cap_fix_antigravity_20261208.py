#!/usr/bin/env python3
"""Regression tests for R40: intercom CAP_SETUID call-start fix & zero-numpy WebRTC AEC3 pipeline."""

import ast
import asyncio
import importlib.util
import math
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import unittest
from array import array
from unittest import mock


def _resolve(device_path: str, repo_rel: str) -> pathlib.Path:
    repo_p = pathlib.Path(__file__).resolve().parents[1] / repo_rel
    if repo_p.is_file():
        return repo_p
    return pathlib.Path(device_path)


def _load_intercom():
    p = _resolve('/usr/local/bin/thinksmart-intercom.py', 'intercom/thinksmart-intercom.py')
    sys_bin = _resolve('/usr/local/bin/thinksmart_http.py', 'system/bin/thinksmart_http.py').parent
    if str(sys_bin) not in sys.path:
        sys.path.insert(0, str(sys_bin))
    spec = importlib.util.spec_from_file_location('ts_intercom_r40', str(p))
    mod = importlib.util.module_from_spec(spec)
    sys.modules['ts_intercom_r40'] = mod
    spec.loader.exec_module(mod)
    return mod, p


def _rms_s16(pcm: bytes) -> float:
    arr = array('h')
    arr.frombytes(pcm[:len(pcm) & ~1])
    if sys.byteorder != 'little':
        arr.byteswap()
    if not arr:
        return 0.0
    return math.sqrt(sum(s * s for s in arr) / len(arr))


def _gen_speechlike(duration_s: float, rate: int = 16000, amp: float = 7000.0) -> list[float]:
    n = int(duration_s * rate)
    out = []
    # Deterministic multi-tone + pseudo-random texture (no numpy dependency)
    seed = 123456789
    for i in range(n):
        seed = (1103515245 * seed + 12345) & 0x7FFFFFFF
        noise = ((seed / 0x3FFFFFFF) - 1.0) * 0.35
        t = i / rate
        env = 0.55 + 0.45 * math.sin(2.0 * math.pi * 2.7 * t)
        s = env * amp * (
            0.55 * math.sin(2.0 * math.pi * 290.0 * t)
            + 0.30 * math.sin(2.0 * math.pi * 580.0 * t)
            + noise
        )
        out.append(s)
    return out


def _floats_to_s16(samples: list[float]) -> bytes:
    arr = array('h', [
        32767 if int(round(s)) > 32767 else (-32768 if int(round(s)) < -32768 else int(round(s)))
        for s in samples
    ])
    if sys.byteorder != 'little':
        arr.byteswap()
    return arr.tobytes()


class IntercomCapAndAecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ic, cls.ic_path = _load_intercom()
        cls.ic_src = cls.ic_path.read_text(encoding='utf-8')

    def test_systemd_unit_omits_user_root_and_live_pid_keeps_cap_setuid(self):
        svc_p = _resolve('/etc/systemd/system/thinksmart-intercom.service', 'configs/systemd-system/thinksmart-intercom.service')
        hc_p = _resolve('/etc/systemd/system/thinksmart-intercom.service.d/hardening.conf', 'configs/systemd-system/thinksmart-intercom.service.d/hardening.conf')
        svc_txt = svc_p.read_text(encoding='utf-8')
        hc_txt = hc_p.read_text(encoding='utf-8')

        self.assertNotRegex(svc_txt, r'(?m)^\s*User=root\s*$')
        for token in ('NoNewPrivileges=yes', 'ProtectSystem=strict', 'ReadWritePaths=-/run/user/1000', 'MemoryMax=240M', 'TasksMax=96'):
            self.assertIn(token, hc_txt)

        if os.path.isdir('/run/systemd/system'):
            r = subprocess.run(
                ['systemctl', 'show', '-p', 'MainPID', '--value', 'thinksmart-intercom.service'],
                capture_output=True, text=True, timeout=5, check=False,
            )
            pid = r.stdout.strip()
            if pid.isdigit() and int(pid) > 0:
                status_txt = pathlib.Path(f'/proc/{pid}/status').read_text(encoding='utf-8')
                m_eff = re.search(r'(?m)^CapEff:\s*([0-9a-fA-F]+)$', status_txt)
                m_prm = re.search(r'(?m)^CapPrm:\s*([0-9a-fA-F]+)$', status_txt)
                self.assertIsNotNone(m_eff)
                self.assertIsNotNone(m_prm)
                # CAP_SETUID is capability bit 7 (0x80)
                self.assertTrue(int(m_eff.group(1), 16) & (1 << 7), f'CapEff missing CAP_SETUID: {m_eff.group(1)}')
                self.assertTrue(int(m_prm.group(1), 16) & (1 << 7), f'CapPrm missing CAP_SETUID: {m_prm.group(1)}')

    def test_zero_numpy_import_and_dsp_helpers(self):
        tree = ast.parse(self.ic_src, filename=str(self.ic_path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name.split('.')[0], 'numpy')
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    self.assertNotEqual(node.module.split('.')[0], 'numpy')

        # Below knee: linear scaling; extreme peak: compressed <= ceil (no hard 32767 clipping)
        low_pcm = _floats_to_s16([1000.0, -2000.0, 5000.0, -5000.0])
        scaled_low = self.ic._soft_limit_s16le(low_pcm, gain=1.4, knee=24000, ceil=30000)
        arr_low = array('h')
        arr_low.frombytes(scaled_low)
        self.assertEqual(list(arr_low), [1400, -2800, 7000, -7000])

        hot_pcm = _floats_to_s16([28000.0, -32000.0, 20000.0, -20000.0])
        limited = self.ic._soft_limit_s16le(hot_pcm, gain=1.4, knee=24000, ceil=30000)
        arr_hot = array('h')
        arr_hot.frombytes(limited)
        self.assertGreater(arr_hot[0], 24000)
        self.assertLessEqual(arr_hot[0], 30000)
        self.assertLess(arr_hot[1], -24000)
        self.assertGreaterEqual(arr_hot[1], -30000)

        # Fade-out tail smoothly goes to 0 at final sample
        tone = _floats_to_s16([12000.0] * 100)
        faded = self.ic._fade_out_tail_s16le(tone, fade_samples=32)
        arr_f = array('h')
        arr_f.frombytes(faded)
        self.assertEqual(arr_f[0], 12000)
        self.assertEqual(arr_f[-1], 0)
        self.assertLess(abs(arr_f[-2]), abs(arr_f[-16]))

    def test_intercom_aec_echo_suppression_double_talk_and_lifecycle(self):
        has_live_apm = pathlib.Path('/opt/thinksmart/client/current/thinksmart_client/webrtc_apm/linux/arm64/libwebrtc_apm.so').is_file()
        far_samples = _gen_speechlike(3.2, rate=16000, amp=6500.0)

        for d_ms in (80, 160):
            aec = self.ic.IntercomAec(rate=16000, delay_ms=100)
            try:
                if has_live_apm:
                    self.assertEqual(aec._backend, 'webrtc_apm')
                d_samp = int(d_ms * 16000 / 1000)
                near_samples = [0.0] * len(far_samples)
                for i in range(d_samp, len(near_samples)):
                    near_samples[i] = far_samples[i - d_samp] * 0.50

                far_b = _floats_to_s16(far_samples)
                near_b = _floats_to_s16(near_samples)
                out_chunks = []
                for off in range(0, len(near_b), 1280):
                    out_chunks.append(aec.process(near_b[off:off + 1280], far_b[off:off + 1280]))
                out_all = b''.join(out_chunks)

                tail_start = (len(near_b) * 2) // 3
                tail_start &= ~1
                in_rms = _rms_s16(near_b[tail_start:])
                out_rms = _rms_s16(out_all[tail_start:])
                erle_db = 20.0 * math.log10(max(in_rms, 1e-6) / max(out_rms, 1e-6))
                if aec._backend in ('webrtc_apm', 'speexdsp'):
                    self.assertGreaterEqual(erle_db, 25.0, f'ERLE too low at delay={d_ms}ms: {erle_db:.1f}dB')
                else:
                    self.assertLess(out_rms, in_rms)
            finally:
                aec.close()

        # Double-talk + reset + post-close safety
        aec2 = self.ic.IntercomAec(rate=16000, delay_ms=100)
        try:
            d_samp = int(100 * 16000 / 1000)
            near_dt = [0.0] * len(far_samples)
            for i in range(d_samp, len(near_dt)):
                near_dt[i] = far_samples[i - d_samp] * 0.45
            voice_start = int(1.6 * 16000)
            for i in range(voice_start, len(near_dt)):
                t = i / 16000.0
                near_dt[i] += 2200.0 * (math.sin(2.0 * math.pi * 340.0 * t) + 0.5 * math.sin(2.0 * math.pi * 680.0 * t))

            far_b = _floats_to_s16(far_samples)
            near_b = _floats_to_s16(near_dt)
            dt_chunks = []
            for off in range(0, len(near_b), 1280):
                dt_chunks.append(aec2.process(near_b[off:off + 1280], far_b[off:off + 1280]))
            dt_tail = b''.join(dt_chunks)[voice_start * 2:]
            self.assertGreater(_rms_s16(dt_tail), 500.0)

            aec2.reset()
            self.assertEqual(len(aec2.process(b'\x00' * 1280, b'\x00' * 1280)), 1280)
        finally:
            aec2.close()

        # Calling process() after close() must not crash or touch destroyed native handles
        self.assertEqual(aec2.process(b'\x01\x00' * 640, b'\x00' * 1280), b'\x01\x00' * 640)

    def test_detect_wayland_display_and_stop_call_compat(self):
        with tempfile.TemporaryDirectory() as td:
            # .lock file must be ignored; real UNIX socket picked
            (pathlib.Path(td) / 'wayland-0.lock').write_text('', encoding='utf-8')
            sock_path = os.path.join(td, 'wayland-2')
            srv_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                srv_sock.bind(sock_path)
                self.assertEqual(self.ic.IntercomServer._detect_wayland_display(td), 'wayland-2')
            finally:
                srv_sock.close()

            # Prefer wayland-1 when both wayland-1 and wayland-2 exist
            sock1 = os.path.join(td, 'wayland-1')
            s1 = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s1.bind(sock1)
                self.assertEqual(self.ic.IntercomServer._detect_wayland_display(td), 'wayland-1')
            finally:
                s1.close()

        # Backward compatibility with object.__new__(IntercomServer)
        srv = object.__new__(self.ic.IntercomServer)
        srv.in_call = True
        srv.call_owner = None
        srv.ui_proc = None
        srv.spk_proc = None
        srv.ui_task = None
        srv.saved_ambient = None
        srv.saved_ambient_owned = False
        srv.saved_sleep_session = None
        srv.saved_spk_mute = False
        srv.saved_spk_vol = None

        async def _no_mic():
            return None

        async def _no_bcast():
            return None

        srv.stop_mic_if_idle = _no_mic
        srv.wake_screen = lambda **_kw: None
        srv.set_webkit_paused = lambda _p: None
        srv.broadcast_status = _no_bcast
        asyncio.run(srv._stop_call(fast=True))
        self.assertFalse(srv.in_call)

    def test_intercom_html_js_syntax(self):
        node = shutil.which('node')
        jsc = shutil.which('jsc') or '/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc'
        if not node and not os.path.isfile(jsc):
            self.skipTest('needs Node or JavaScriptCore for syntax check')
        scripts = re.findall(r'<script>(.*?)</script>', self.ic.HTML_PAGE, flags=re.S)
        self.assertGreaterEqual(len(scripts), 2)
        combined = '\n'.join(scripts)
        with tempfile.NamedTemporaryFile('w', suffix='.js', encoding='utf-8', delete=True) as tf:
            tf.write(combined)
            tf.flush()
            cmd = [node, '--check', tf.name] if node else [jsc, '-c', tf.name]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)


class TutorLanQrTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = _resolve('/usr/local/bin/thinksmart-tutor.py', 'tutor/thinksmart-tutor.py')
        sys_bin = _resolve('/usr/local/bin/thinksmart_http.py', 'system/bin/thinksmart_http.py').parent
        if str(sys_bin) not in sys.path:
            sys.path.insert(0, str(sys_bin))
        spec = importlib.util.spec_from_file_location('ts_tutor_r40', str(p))
        mod = importlib.util.module_from_spec(spec)
        sys.modules['ts_tutor_r40'] = mod
        spec.loader.exec_module(mod)
        cls.tut = mod

    def test_prefs_path_isolation_and_placeholder_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = pathlib.Path(td)
            p_file = tdp / 'prefs.json'
            with mock.patch.object(self.tut, 'PREFS_PATH', p_file), \
                 mock.patch.object(self.tut, 'STATE_DIR', tdp):
                self.assertEqual(self.tut._prefs_path(), p_file)

        ps_cls = self.tut.PhoneStudioManager
        for bad in (
            '',
            '/tutor/',
            'https://old.example/tutor/',
            'https://example.com/tutor/',
            'https://203.0.113.10:18443/tutor/',
            'http://127.0.0.1:18091/tutor/',
            'http://169.254.1.5:18091/tutor/',
        ):
            self.assertTrue(ps_cls._is_placeholder_entry_url(bad), f'Should reject {bad!r}')

        for good in (
            'http://192.168.1.88:18091/tutor/',
            'https://newap.top/tutor/',
        ):
            self.assertFalse(ps_cls._is_placeholder_entry_url(good), f'Should accept {good!r}')

    def test_entry_url_falls_back_to_lan_and_mark_mobile_seen_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = pathlib.Path(td)
            p_file = tdp / 'prefs.json'
            p_file.write_text('{"mobile_entry_url": "https://old.example/tutor/"}', encoding='utf-8')
            with mock.patch.object(self.tut, 'PREFS_PATH', p_file), \
                 mock.patch.object(self.tut, 'STATE_DIR', tdp), \
                 mock.patch.dict(os.environ, {'TUTOR_MOBILE_URL': ''}, clear=False):
                pm = self.tut.PhoneStudioManager()
                with mock.patch.object(self.tut.PhoneStudioManager, '_detect_lan_entry_url', return_value='http://192.168.1.88:18091/tutor/'):
                    self.assertEqual(pm.entry_url(), 'http://192.168.1.88:18091/tutor/')
                    pub = pm.public_state()
                    self.assertEqual(pub.get('entry_url'), 'http://192.168.1.88:18091/tutor/')
                    self.assertTrue(pub.get('entry_ready'))
                    self.assertIn('Wi-Fi', pub.get('entry_hint', ''))

                # Clearing placeholder and calling mark_mobile_seen on unset config stays empty (auto-LAN)
                pm._entry_url = ''
                pm._save_prefs()
                pm.mark_mobile_seen('https://wan.mydomain.org')
                self.assertEqual(pm._entry_url, '')
                pm.mark_mobile_seen('https://old.example')
                self.assertEqual(pm._entry_url, '')

    def test_dynamic_lan_detection_multi_subnet_and_ignores_vpn_tun_and_stale_ip(self):
        ps_cls = self.tut.PhoneStudioManager
        for good_ip in ('192.168.1.88', '192.168.31.102', '10.0.0.15', '172.16.20.9', '172.31.255.10'):
            self.assertEqual(ps_cls._usable_lan_ip(good_ip), good_ip)
        for bad_ip in ('172.16.42.1', '198.18.0.1', '100.64.0.1', '127.0.0.1', '169.254.1.5', '203.0.113.10', '8.8.8.8'):
            self.assertEqual(ps_cls._usable_lan_ip(bad_ip), '', f'Should reject {bad_ip}')

        prev_cache = getattr(ps_cls, '_lan_url_cache', None)
        try:
            # 1) Physical LAN interface (10.0.0.15) wins even when UDP route probe raises (offline LAN) or TUN exists
            ps_cls._lan_url_cache = None
            with mock.patch.object(
                ps_cls, '_read_linux_iface_ipv4',
                side_effect=lambda ifc: ('10.0.0.15', True) if ifc == 'wlan0' else ('', False),
            ), mock.patch('socket.socket', side_effect=OSError('network unreachable')):
                self.assertEqual(ps_cls._detect_lan_entry_url(), 'http://10.0.0.15:18091/tutor/')

            # Switching network / DHCP lease updates URL when cache refreshes
            ps_cls._lan_url_cache = None
            with mock.patch.object(
                ps_cls, '_read_linux_iface_ipv4',
                side_effect=lambda ifc: ('172.16.20.9', True) if ifc == 'eth0' else ('', False),
            ):
                self.assertEqual(ps_cls._detect_lan_entry_url(), 'http://172.16.20.9:18091/tutor/')

            # 2) ip -4 -o addr show fallback skips lo/usb/tun/docker/wg/tailscale/mihomo and picks real wireless LAN
            ps_cls._lan_url_cache = None
            fake_ip_out = '\n'.join([
                '1: lo    inet 127.0.0.1/8 scope host lo\\',
                '2: usb0    inet 172.16.42.1/24 scope global usb0\\',
                '3: tun0    inet 10.8.0.2/24 scope global tun0\\',
                '4: docker0    inet 172.17.0.1/16 scope global docker0\\',
                '5: wg0    inet 10.66.66.2/24 scope global wg0\\',
                '6: tailscale0    inet 100.64.1.2/32 scope global tailscale0\\',
                '7: mihomo    inet 198.18.0.1/16 scope global mihomo\\',
                '8: wlp2s0    inet 192.168.31.77/24 brd 192.168.31.255 scope global dynamic noprefixroute wlp2s0\\',
            ])
            fake_cp = subprocess.CompletedProcess(['ip', '-4', '-o', 'addr', 'show'], 0, stdout=fake_ip_out, stderr='')
            with mock.patch.object(ps_cls, '_read_linux_iface_ipv4', return_value=('', False)), \
                 mock.patch('subprocess.run', return_value=fake_cp):
                self.assertEqual(ps_cls._detect_lan_entry_url(), 'http://192.168.31.77:18091/tutor/')

            # 3) Stale saved LAN IP in prefs.json is overridden by live LAN IP, while custom HTTPS domain is preserved
            with tempfile.TemporaryDirectory() as td:
                tdp = pathlib.Path(td)
                p_file = tdp / 'prefs.json'
                p_file.write_text('{"mobile_entry_url": "http://192.168.1.50:18091/tutor/"}', encoding='utf-8')
                with mock.patch.object(self.tut, 'PREFS_PATH', p_file), \
                     mock.patch.object(self.tut, 'STATE_DIR', tdp), \
                     mock.patch.dict(os.environ, {'TUTOR_MOBILE_URL': ''}, clear=False), \
                     mock.patch.object(ps_cls, '_detect_lan_entry_url', return_value='http://10.0.0.15:18091/tutor/'):
                    pm = ps_cls()
                    self.assertEqual(pm.entry_url(), 'http://10.0.0.15:18091/tutor/')

                p_file.write_text('{"mobile_entry_url": "https://tutor.mydomain.org/tutor/"}', encoding='utf-8')
                with mock.patch.object(self.tut, 'PREFS_PATH', p_file), \
                     mock.patch.object(self.tut, 'STATE_DIR', tdp), \
                     mock.patch.dict(os.environ, {'TUTOR_MOBILE_URL': ''}, clear=False), \
                     mock.patch.object(ps_cls, '_detect_lan_entry_url', return_value='http://10.0.0.15:18091/tutor/'):
                    pm = ps_cls()
                    self.assertEqual(pm.entry_url(), 'https://tutor.mydomain.org/tutor/')
        finally:
            ps_cls._lan_url_cache = prev_cache

    def test_live_device_tutor_lan_qr_and_clean_prefs(self):
        if not os.path.isdir('/run/systemd/system'):
            self.skipTest('Not on live Lenovo systemd host')
        prefs_p = pathlib.Path('/var/lib/thinksmart-tutor/prefs.json')
        if prefs_p.is_file():
            self.assertNotIn('old.example', prefs_p.read_text(encoding='utf-8'))
        import urllib.request
        import json as _json
        with urllib.request.urlopen('http://127.0.0.1:8096/api/tutor/state', timeout=5) as r:
            st = _json.loads(r.read().decode('utf-8'))
        ps = st.get('phone_studio') or {}
        entry = ps.get('entry_url') or ''
        self.assertRegex(entry, r'^http://\d+\.\d+\.\d+\.\d+:18091/tutor/$')
        self.assertTrue(ps.get('entry_ready'))
        with urllib.request.urlopen('http://127.0.0.1:8096/api/tutor/phone_qr.svg', timeout=5) as r:
            self.assertEqual(r.status, 200)
            svg = r.read()
            self.assertIn(b'<svg', svg)
        import urllib.error

        class _NoRedir(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None

        no_redir = urllib.request.build_opener(_NoRedir())
        try:
            no_redir.open(entry, timeout=5)
            self.fail('expected 302 redirect from /tutor/ to /admin/#tutor')
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 302)
            self.assertEqual(e.headers.get('Location'), '/admin/#tutor')

        with urllib.request.urlopen(entry, timeout=5) as r:
            self.assertEqual(r.status, 200)
            html_b = r.read()
            self.assertTrue(b'/admin/' in html_b or b'bootSession' in html_b)


if __name__ == '__main__':
    unittest.main()

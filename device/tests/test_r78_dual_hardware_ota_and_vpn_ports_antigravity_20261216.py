"""R78 regression tests: Dual-hardware OTA overlay (8" CD-18781Y + 10.1" SD-X501F) & multi-port VPN tunnel trust."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'home' / 'thinksmart-home.py').is_file()
REPO_ROOT = DEV_DIR.parent if IS_REPO else None
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
SYS_SBIN = (DEV_DIR / 'system' / 'sbin') if IS_REPO else Path('/usr/local/sbin')
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
INTERCOM_PY = (DEV_DIR / 'intercom' / 'thinksmart-intercom.py') if IS_REPO else Path('/usr/local/bin/thinksmart-intercom.py')
SYNC_PY = (REPO_ROOT / 'tools' / 'sync_device.py') if REPO_ROOT is not None else None
if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))


def _load_script(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class DualHardwareOtaTests(unittest.TestCase):
    def setUp(self):
        self.ota = _load_script('thinksmart_ota_r78', SYS_BIN / 'thinksmart_ota.py')

    def test_01_hardware_model_detection_and_protection(self):
        ota = self.ota
        self.assertTrue(ota.is_protected_user_path('/etc/thinksmart-hardware.json'))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Empty root defaults to 8-inch cd-18781y
            self.assertEqual(ota.detect_hardware_model(root_prefix=str(root)), 'cd-18781y')

            # Explicit identity file selects sd-x501f
            etc_dir = root / 'etc'
            etc_dir.mkdir(parents=True, exist_ok=True)
            hw_json = etc_dir / 'thinksmart-hardware.json'
            hw_json.write_text(json.dumps({'model': 'sd-x501f', 'name': 'M10'}), encoding='utf-8')
            self.assertEqual(ota.detect_hardware_model(root_prefix=str(root)), 'sd-x501f')

            # Path-traversal / malformed model names are safely rejected
            hw_json.write_text(json.dumps({'model': '../etc/passwd'}), encoding='utf-8')
            self.assertEqual(ota.detect_hardware_model(root_prefix=str(root)), 'cd-18781y')

            # Fallback auto-probe for already-flashed 10-inch units without hardware.json
            hw_json.unlink()
            fw = root / 'usr' / 'lib' / 'firmware' / 'tas5805m_dsp_lenovo_sdx501f.bin'
            fw.parent.mkdir(parents=True, exist_ok=True)
            fw.write_bytes(b'\x00\x00')
            self.assertEqual(ota.detect_hardware_model(root_prefix=str(root)), 'sd-x501f')

    @unittest.skipUnless(IS_REPO and SYNC_PY is not None and SYNC_PY.is_file(), 'repo-only overlay parity test')
    def test_02_manifest_overlay_merges_10in_and_preserves_8in_parity(self):
        ota = self.ota
        sd = _load_script('sync_device_r78', SYNC_PY)

        m8 = ota.collect_device_manifest(DEV_DIR, hardware_model='cd-18781y')
        m10 = ota.collect_device_manifest(DEV_DIR, hardware_model='sd-x501f')
        map8 = {it['remote_path']: it for it in m8}
        map10 = {it['remote_path']: it for it in m10}

        # No duplicate destination paths after overlay replacement
        self.assertEqual(len(m8), len(map8))
        self.assertEqual(len(m10), len(map10))

        # 8-inch keeps default PipeWire configs and excludes 10-inch hardware files
        pw1 = '/home/ubuntu/.config/pipewire/pipewire.conf.d/20-hifi-audio.conf'
        pw2 = '/home/ubuntu/.config/pipewire/pipewire-pulse.conf.d/20-hifi-audio.conf'
        self.assertIn('resample.quality = 4', Path(map8[pw1]['local_path']).read_text(encoding='utf-8'))
        self.assertIn('resample.quality = 6', Path(map8[pw2]['local_path']).read_text(encoding='utf-8'))
        for ten_only in (
            '/usr/local/sbin/tas5805m-apply-profile',
            '/etc/udev/rules.d/99-sdx501f-goodix-touch.rules',
            '/etc/systemd/system/thinksmart-kiosk.service.d/wait-drm.conf',
            '/usr/lib/firmware/tas5805m_dsp_lenovo_sdx501f.bin',
        ):
            self.assertNotIn(ten_only, map8)
            self.assertIn(ten_only, map10)

        # 10-inch overrides both PipeWire configs in place with quality=10 + wannamaker3
        self.assertIn('resample.quality = 10', Path(map10[pw1]['local_path']).read_text(encoding='utf-8'))
        self.assertIn('dither.method = "wannamaker3"', Path(map10[pw1]['local_path']).read_text(encoding='utf-8'))
        self.assertIn('resample.quality = 10', Path(map10[pw2]['local_path']).read_text(encoding='utf-8'))
        self.assertEqual(map10['/usr/local/sbin/tas5805m-apply-profile']['mode'], 0o755)
        self.assertEqual(map10['/usr/lib/firmware/tas5805m_dsp_lenovo_sdx501f.bin']['mode'], 0o644)

        # Full parity between thinksmart_ota and tools/sync_device.py for both models
        for hw in ('cd-18781y', 'sd-x501f'):
            ota_map = {
                it['remote_path']: (it['sha256'], it['owner'], it['mode'])
                for it in ota.collect_device_manifest(DEV_DIR, hardware_model=hw)
            }
            sync_map = {
                it['remote_path']: (it['sha256'], it['owner'], it['mode'])
                for it in sd.collect_module_files(None, hardware_model=hw)
                if not ota.is_protected_user_path(it['remote_path'])
            }
            self.assertEqual(ota_map, sync_map, f'Manifest mismatch for hardware={hw}')

    @unittest.skipIf(os.name == 'nt', 'POSIX-only OTA ctl apply test')
    @unittest.skipUnless(IS_REPO, 'repo-only OTA apply sandbox test')
    def test_03_ota_apply_preserves_10in_tuning_and_hardware_identity(self):
        ctl = _load_script('thinksmart_ota_ctl_r78', SYS_SBIN / 'thinksmart-ota-ctl')
        ctl.ota = self.ota

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            root = td_p / 'root'
            st_dir = td_p / 'state'
            bk_dir = td_p / 'backups'
            st_dir.mkdir()
            bk_dir.mkdir()

            # Simulate real Ubuntu/postmarketOS usrmerge layout (/lib -> usr/lib)
            (root / 'usr' / 'lib' / 'firmware').mkdir(parents=True, exist_ok=True)
            (root / 'lib').symlink_to('usr/lib')

            # Pre-seed 10-inch identity file + stale 8-inch PipeWire file
            hw_p = root / 'etc' / 'thinksmart-hardware.json'
            hw_p.parent.mkdir(parents=True, exist_ok=True)
            hw_payload = json.dumps({'model': 'sd-x501f', 'panel': 'jd9365', 'amp': 'tas5805m'})
            hw_p.write_text(hw_payload, encoding='utf-8')
            personal = ('etc/thinksmart-display/calibration.json', 'etc/thinksmart-display/panel/warm.icc',
                        'etc/systemd/system/thinksmart-kiosk.service.d/zz-view-tone-example.conf')
            for path in personal:
                f = root / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b'local device data')
            stale_pw = root / 'home' / 'ubuntu' / '.config' / 'pipewire' / 'pipewire.conf.d' / '20-hifi-audio.conf'
            stale_pw.parent.mkdir(parents=True, exist_ok=True)
            stale_pw.write_text('stream.properties = { resample.quality = 4 }\n', encoding='utf-8')

            env = {
                'TS_OTA_ROOT': str(root),
                'THINKSMART_OTA_STATE_DIR': str(st_dir),
                'THINKSMART_OTA_BACKUPS_DIR': str(bk_dir),
                'TS_OTA_NO_SYSTEMD': '1',
                'TS_OTA_SKIP_HEALTH': '1',
            }
            with mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(ctl, '_preflight_validate_tree', return_value=None), \
                    mock.patch.object(ctl, '_check_free_space', return_value=None):
                res = ctl.apply_from_dev_dir(
                    DEV_DIR,
                    {'version': 'v1.2.2', 'commit': 'a' * 40, 'short': 'aaaaaaa', 'channel': 'release', 'subject': 'dual-hw'},
                    root_prefix=str(root),
                )

            self.assertEqual(res.get('state'), 'idle', res)
            self.assertEqual(res.get('progress'), 100, res)
            self.assertEqual(res.get('last_error'), '', res)
            self.assertFalse(res.get('rolled_back'))
            # Hardware identity file untouched
            self.assertEqual(hw_p.read_text(encoding='utf-8'), hw_payload)
            for path in personal:
                self.assertEqual((root / path).read_bytes(), b'local device data')
            # 10-inch PipeWire Hi-Fi config and DSP tuning binary installed (via canonical /usr/lib/firmware, also visible via /lib/firmware)
            self.assertIn('resample.quality = 10', stale_pw.read_text(encoding='utf-8'))
            self.assertTrue((root / 'usr' / 'lib' / 'firmware' / 'tas5805m_dsp_lenovo_sdx501f.bin').is_file())
            self.assertTrue((root / 'lib' / 'firmware' / 'tas5805m_dsp_lenovo_sdx501f.bin').is_file())
            self.assertTrue((root / 'etc' / 'udev' / 'rules.d' / '99-sdx501f-goodix-touch.rules').is_file())
            self.assertTrue((root / 'etc' / 'systemd' / 'system' / 'thinksmart-kiosk.service.d' / 'wait-drm.conf').is_file())


class MultiPortVpnTunnelTrustTests(unittest.TestCase):
    def test_04_multi_port_trusted_vpn_tunnel_in_intercom_and_admin(self):
        try:
            ic = _load_script('thinksmart_intercom_r78', INTERCOM_PY)
            adm = _load_script('thinksmart_admin_r78', ADMIN_PY)
        except (ImportError, OSError):
            self.skipTest('aiohttp or runtime deps unavailable in this interpreter')

        with tempfile.TemporaryDirectory() as td:
            conf_p = Path(td) / 'local.conf'
            conf_p.write_text(
                '[Service]\n'
                'Environment="ADMIN_VPN_TUNNEL_NETS=38.114.91.197/32"\n'
                'Environment="ADMIN_VPS_URL=https://newap.net:18444/admin/"\n',
                encoding='utf-8',
            )

            # Intercom reads local.conf and derives {18443, 18444}
            env_clean = {k: v for k, v in os.environ.items() if k not in ('ADMIN_VPN_TUNNEL_NETS', 'ADMIN_VPN_TUNNEL_PORTS', 'ADMIN_VPS_URL')}
            with mock.patch.dict(os.environ, env_clean, clear=True), \
                    mock.patch.object(ic, '_ADMIN_LOCAL_CONF_PATH', conf_p):
                ic._VPN_NETS_CACHE['key'] = None
                ic._VPN_PORTS_CACHE['key'] = None
                ports = ic._load_vpn_tunnel_ports()
                self.assertEqual(ports, frozenset({18443, 18444}))

                hdr_18444 = {
                    'Host': 'newap.net:18444',
                    'X-Forwarded-Proto': 'https',
                    'X-Real-IP': '38.114.91.197',
                    'X-Forwarded-For': '38.114.91.197',
                }
                self.assertTrue(ic._headers_match_trusted_vpn(hdr_18444, peer='127.0.0.1'))
                self.assertFalse(ic._host_is_wan(hdr_18444, peer='127.0.0.1', is_trusted_vpn=True))

                # Unconfigured port 18445, bare 443, spoofed X-TS-WAN, and non-VPN IP are strictly rejected
                self.assertFalse(ic._headers_match_trusted_vpn({**hdr_18444, 'Host': 'newap.net:18445'}, peer='127.0.0.1'))
                self.assertFalse(ic._headers_match_trusted_vpn({**hdr_18444, 'Host': 'newap.net:443'}, peer='127.0.0.1'))
                self.assertFalse(ic._headers_match_trusted_vpn({**hdr_18444, 'X-TS-WAN': '1'}, peer='127.0.0.1'))
                self.assertFalse(ic._headers_match_trusted_vpn({**hdr_18444, 'X-Real-IP': '1.2.3.4', 'X-Forwarded-For': '1.2.3.4'}, peer='127.0.0.1'))

                # Port 443 in ADMIN_VPS_URL must NEVER be added to trusted VPN ports
                conf_p.write_text('Environment="ADMIN_VPS_URL=https://newap.net:443/admin/"\n', encoding='utf-8')
                ic._VPN_PORTS_CACHE['key'] = None
                self.assertNotIn(443, ic._load_vpn_tunnel_ports())

            # Admin checks _vpn_tunnel_ports() and is_vpn_tunnel() identically
            with mock.patch.dict(os.environ, {
                'ADMIN_VPN_TUNNEL_NETS': '38.114.91.197/32',
                'ADMIN_VPS_URL': 'https://newap.net:18444/admin/',
                'ADMIN_VPN_TUNNEL_PORTS': '443,80,18446',
            }, clear=False), mock.patch.object(adm, '_trusted_proxy', return_value=True):
                aports = adm._vpn_tunnel_ports()
                self.assertIn(18443, aports)
                self.assertIn(18444, aports)
                self.assertIn(18446, aports)
                self.assertNotIn(443, aports)
                self.assertNotIn(80, aports)

                req_ok = types.SimpleNamespace(headers={
                    'X-TS-Peer': '127.0.0.1',
                    'X-TS-Orig-Host': 'newap.net:18444',
                    'X-Forwarded-Proto': 'https',
                    'X-Real-IP': '38.114.91.197',
                    'X-Forwarded-For': '38.114.91.197',
                })
                self.assertTrue(adm.is_vpn_tunnel(req_ok))

                req_wan = types.SimpleNamespace(headers={**req_ok.headers, 'X-TS-WAN': '1'})
                self.assertFalse(adm.is_vpn_tunnel(req_wan))

                req_443 = types.SimpleNamespace(headers={**req_ok.headers, 'X-TS-Orig-Host': 'newap.net:443'})
                self.assertFalse(adm.is_vpn_tunnel(req_443))


if __name__ == '__main__':
    unittest.main()

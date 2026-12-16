"""Unit tests for Clash/Mihomo web subscription import, validation, rollback, and admin UI wiring."""
from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import aiohttp  # type: ignore
except ImportError:
    aiohttp = None

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'system' / 'bin' / 'thinksmart_deps.py').is_file()
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
SYS_SBIN = (DEV_DIR / 'system' / 'sbin') if IS_REPO else Path('/usr/local/sbin')
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
ADMIN_HTML = (DEV_DIR / 'admin' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-admin/index.html')
if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


SAMPLE_CLASH_YAML = """\
port: 7890
socks-port: 7891
allow-lan: true
external-controller: 0.0.0.0:9999
secret: untrusted-airport-secret
mode: Rule
tun:
  enable: true
  stack: system
proxies:
  - name: "HK-01"
    type: ss
    server: hk1.example.com
    port: 443
    cipher: aes-256-gcm
    password: "pass1"
  - name: "JP-01"
    type: ss
    server: jp1.example.com
    port: 443
    cipher: aes-256-gcm
    password: "pass2"
proxy-groups:
  - name: "PROXY"
    type: select
    proxies:
      - HK-01
      - JP-01
rules:
  - MATCH,PROXY
"""


class ClashSubscriptionUnitTests(unittest.TestCase):
    def setUp(self):
        self.deps = _load_mod('thinksmart_deps_r72', SYS_BIN / 'thinksmart_deps.py')
        self.ota = _load_mod('thinksmart_ota_r72', SYS_BIN / 'thinksmart_ota.py')

    def test_01_url_validation_and_masking_and_userinfo(self):
        ok_u, err = self.deps.validate_clash_subscription_url('https://sub.example.com/api/v1/client/subscribe?token=abc1234567890&flag=clash')
        self.assertIsNone(err)
        self.assertTrue(ok_u.startswith('https://'))

        # LAN NAS/router subconverter is allowed
        lan_u, err_lan = self.deps.validate_clash_subscription_url('http://192.168.50.10:25500/sub?target=clash&url=foo')
        self.assertIsNone(err_lan)
        self.assertIn('192.168.50.10', lan_u)

        # Loopback / link-local / embedded creds / bad schemes are strictly blocked
        for bad in (
            '',
            'ftp://example.com/sub',
            'file:///etc/passwd',
            'http://127.0.0.1:18091/admin/',
            'http://localhost:9090/configs',
            'http://[::1]:8097/admin/',
            'http://169.254.169.254/latest/meta-data/',
            'http://0.0.0.0:7890/',
            'https://user:pass@sub.example.com/sub',
            'https://sub.example.com/sub with space',
        ):
            _, e = self.deps.validate_clash_subscription_url(bad)
            self.assertIsNotNone(e, f'Should have rejected {bad!r}')

        masked = self.deps.mask_subscription_url('https://sub.example.com/link/AbCdEf1234567890XYZ?token=supersecret999&flag=clash')
        self.assertNotIn('supersecret999', masked)
        self.assertNotIn('AbCdEf1234567890XYZ', masked)
        self.assertIn('token=****', masked)
        self.assertIn('flag=clash', masked)

        ui = self.deps.parse_subscription_userinfo('upload=1048576; download=2097152; total=10737418240; expire=1893456000')
        self.assertEqual(ui, {'upload': 1048576, 'download': 2097152, 'total': 10737418240, 'expire': 1893456000})

    def test_02_yaml_normalization_guards_and_secret_preservation(self):
        # Reject HTML, base64, URI lists, and empty proxy configs
        for bad_txt in (
            '',
            '<!DOCTYPE html><html><head><title>404</title></head><body>Not Found</body></html>',
            'vmess://eyJhZGQiOiIxLjIuMy40In0=',
            'dGhpcyBpcyBhIGJhc2U2NCBzdHJpbmcgd2l0aG91dCB5YW1sIGNvbG9ucw==',
            'mixed-port: 7890\nmode: rule\n',
        ):
            with self.assertRaises(RuntimeError):
                self.deps.normalize_clash_config_yaml(bad_txt)

        # Reject path traversal in proxy-providers / rule-providers
        evil_yaml = SAMPLE_CLASH_YAML + '\nrule-providers:\n  pwn:\n    type: http\n    path: /etc/cron.d/pwn\n'
        with self.assertRaises(RuntimeError):
            self.deps.normalize_clash_config_yaml(evil_yaml)

        evil_yaml2 = SAMPLE_CLASH_YAML + '\nproxy-providers:\n  pwn:\n    type: http\n    path: ../../etc/passwd\n'
        with self.assertRaises(RuntimeError):
            self.deps.normalize_clash_config_yaml(evil_yaml2)

        # No existing secret -> strips untrusted secret, enforces 7890/9090, disables TUN
        norm, stats, notes = self.deps.normalize_clash_config_yaml(SAMPLE_CLASH_YAML, existing_secret='')
        import yaml  # type: ignore
        parsed = yaml.safe_load(norm)
        self.assertEqual(parsed['mixed-port'], 7890)
        self.assertNotIn('port', parsed)  # collided with 7890 -> removed
        self.assertEqual(parsed['allow-lan'], False)
        self.assertEqual(parsed['bind-address'], '127.0.0.1')
        self.assertEqual(parsed['external-controller'], '127.0.0.1:9090')
        self.assertEqual(parsed['external-ui'], '/etc/mihomo/ui')
        self.assertNotIn('secret', parsed)
        self.assertEqual(parsed['tun']['enable'], False)
        self.assertEqual(stats, {'proxy_count': 2, 'provider_count': 0, 'group_count': 1})
        self.assertTrue(any('TUN' in n for n in notes))

        # Existing secret -> preserved exactly so LoadCredential never 401s
        norm2, _, _ = self.deps.normalize_clash_config_yaml(SAMPLE_CLASH_YAML, existing_secret='keep-my-local-secret')
        parsed2 = yaml.safe_load(norm2)
        self.assertEqual(parsed2['secret'], 'keep-my-local-secret')

    def test_03_import_url_refresh_validation_failure_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st_dir = root / 'ota-state'
            mihomo_dir = root / 'etc' / 'mihomo'
            mihomo_dir.mkdir(parents=True)
            cfg_p = mihomo_dir / 'config.yaml'
            orig_cfg = 'mixed-port: 7890\nexternal-controller: 127.0.0.1:9090\nsecret: keepme\nproxies:\n  - name: OLD\n    type: ss\n    server: old.example.com\n    port: 443\n    cipher: aes-256-gcm\n    password: p\n'
            cfg_p.write_text(orig_cfg, encoding='utf-8')

            # Fake executable mihomo binary inside root_prefix
            fake_bin = root / 'usr' / 'bin' / 'mihomo'
            fake_bin.parent.mkdir(parents=True)
            fake_bin.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            fake_bin.chmod(0o755)

            seen_urls: list[str] = []

            def fake_dl(url, explicit_proxy=''):
                seen_urls.append(url)
                return SAMPLE_CLASH_YAML, {'upload': 100, 'download': 200, 'total': 1000, 'expire': 1900000000}

            # 1. mihomo -t fails -> original config untouched!
            res_bad = self.deps.import_clash_subscription(
                mode='url',
                url='https://sub.example.com/sub?token=mysecret888',
                state_dir=st_dir,
                root_prefix=str(root),
                download_sub_fn=fake_dl,
                run_cmd_fn=lambda cmd, **_kw: (1, '', 'invalid cipher at line 10'),
                unit_active_fn=lambda _u: True,
                plugin_enabled_fn=lambda: True,
            )
            self.assertFalse(res_bad['ok'])
            self.assertIn('校验未通过', str(res_bad['error']))
            self.assertEqual(cfg_p.read_text(encoding='utf-8'), orig_cfg)
            self.assertFalse((mihomo_dir / '.config.yaml.validate.tmp').exists())

            # 2. Successful URL import
            res_ok = self.deps.import_clash_subscription(
                mode='url',
                url='https://sub.example.com/sub?token=mysecret888',
                state_dir=st_dir,
                root_prefix=str(root),
                download_sub_fn=fake_dl,
                run_cmd_fn=lambda cmd, **_kw: (0, 'configuration test is successful', ''),
                unit_active_fn=lambda _u: True,
                plugin_enabled_fn=lambda: True,
            )
            self.assertTrue(res_ok['ok'], res_ok)
            st = res_ok['status']
            self.assertTrue(st['has_saved_url'])
            self.assertTrue(st['has_backup'])
            self.assertEqual(st['proxy_count'], 2)
            self.assertNotIn('mysecret888', json.dumps(res_ok))
            self.assertIn('secret: keepme', cfg_p.read_text(encoding='utf-8'))

            # 3. One-click refresh via use_saved=True
            res_ref = self.deps.import_clash_subscription(
                mode='url',
                use_saved=True,
                state_dir=st_dir,
                root_prefix=str(root),
                download_sub_fn=fake_dl,
                run_cmd_fn=lambda cmd, **_kw: (0, 'ok', ''),
                unit_active_fn=lambda _u: True,
                plugin_enabled_fn=lambda: True,
            )
            self.assertTrue(res_ref['ok'], res_ref)
            self.assertEqual(seen_urls[-1], 'https://sub.example.com/sub?token=mysecret888')

            # 4. Manual rollback restores orig_cfg
            res_rb = self.deps.rollback_clash_subscription(
                state_dir=st_dir,
                root_prefix=str(root),
                run_cmd_fn=lambda cmd, **_kw: (0, 'ok', ''),
                unit_active_fn=lambda _u: True,
                plugin_enabled_fn=lambda: True,
            )
            self.assertTrue(res_rb['ok'], res_rb)
            self.assertIn('OLD', cfg_p.read_text(encoding='utf-8'))

            # 5. YAML paste mode clears saved URL
            res_yaml = self.deps.import_clash_subscription(
                mode='yaml',
                yaml_text=SAMPLE_CLASH_YAML,
                state_dir=st_dir,
                root_prefix=str(root),
                run_cmd_fn=lambda cmd, **_kw: (0, 'ok', ''),
                unit_active_fn=lambda _u: True,
                plugin_enabled_fn=lambda: True,
            )
            self.assertTrue(res_yaml['ok'], res_yaml)
            self.assertFalse(res_yaml['status']['has_saved_url'])

    def test_04_auto_rollback_when_mihomo_restart_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st_dir = root / 'ota-state'
            mihomo_dir = root / 'etc' / 'mihomo'
            mihomo_dir.mkdir(parents=True)
            cfg_p = mihomo_dir / 'config.yaml'
            orig_cfg = 'mixed-port: 7890\nexternal-controller: 127.0.0.1:9090\nproxies:\n  - name: GOOD\n'
            cfg_p.write_text(orig_cfg, encoding='utf-8')

            calls: list[str] = []

            def fake_restart(**_kw):
                calls.append('restart')
                if len(calls) == 1:
                    return False, 'mihomo crashed on boot'
                return True, ''

            with mock.patch.object(self.deps, '_restart_mihomo_and_verify', side_effect=fake_restart):
                res = self.deps.import_clash_subscription(
                    mode='yaml',
                    yaml_text=SAMPLE_CLASH_YAML,
                    state_dir=st_dir,
                    root_prefix=str(root),
                    run_cmd_fn=lambda cmd, **_kw: (0, 'ok', ''),
                    unit_active_fn=lambda _u: True,
                    plugin_enabled_fn=lambda: True,
                )
            self.assertFalse(res['ok'])
            self.assertIn('自动回滚', str(res['error']))
            self.assertEqual(cfg_p.read_text(encoding='utf-8'), orig_cfg)
            self.assertEqual(len(calls), 2)

    def test_05_ota_payload_validation_and_ui_elements(self):
        p1, e1 = self.ota.validate_ota_payload({'action': 'clash-sub-status'})
        self.assertIsNone(e1)
        self.assertEqual(p1, {'action': 'clash-sub-status'})

        p2, e2 = self.ota.validate_ota_payload({'action': 'clash-sub-import', 'mode': 'url', 'url': 'https://a.example/sub'})
        self.assertIsNone(e2)
        self.assertEqual(p2['mode'], 'url')

        p3, e3 = self.ota.validate_ota_payload({'action': 'clash-sub-import', 'mode': 'yaml', 'yaml_text': 'x' * (2 * 1024 * 1024 + 10)})
        self.assertIsNone(p3)
        self.assertIn('2 MiB', str(e3))

        html = ADMIN_HTML.read_text(encoding='utf-8')
        for marker in (
            'id="clashSubCard"',
            'id="clashSubDrawer"',
            'id="btnClashSubToggle"',
            'id="btnClashSubRefresh"',
            'id="btnClashSubRollback"',
            'id="btnClashSubApplyUrl"',
            'id="btnClashSubApplyYaml"',
            'api/clash-sub/status',
            'api/clash-sub/import',
            'api/clash-sub/rollback',
        ):
            self.assertIn(marker, html, f'Missing UI marker {marker}')

    def test_06_round2_provider_confinement_ssrf_and_malformed_proxy(self):
        import yaml  # type: ignore

        tricky_yaml = SAMPLE_CLASH_YAML + """
external-ui-url: https://evil.example/ui.zip
external-ui-name: evil
proxy-providers:
  "香港节点":
    type: http
    url: https://sub.example/hk
    path: ui/index.html
  "日本节点":
    type: http
    url: https://sub.example/jp
    path: ./ui/index.html
rule-providers:
  escape_ui:
    type: http
    url: https://sub.example/r
    path: ui/assets/app.js
"""
        norm, _, _ = self.deps.normalize_clash_config_yaml(tricky_yaml)
        parsed = yaml.safe_load(norm)
        self.assertNotIn('external-ui-url', parsed)
        self.assertNotIn('external-ui-name', parsed)
        hk_p = parsed['proxy-providers']['香港节点']['path']
        jp_p = parsed['proxy-providers']['日本节点']['path']
        ru_p = parsed['rule-providers']['escape_ui']['path']
        self.assertTrue(hk_p.startswith('./proxy_provider/'), hk_p)
        self.assertTrue(jp_p.startswith('./proxy_provider/'), jp_p)
        self.assertNotEqual(hk_p, jp_p)
        self.assertTrue(ru_p.startswith('./rule_provider/'), ru_p)
        self.assertNotIn('ui/index.html', norm)
        self.assertNotIn('ui/assets/app.js', norm)

        # Malformed proxy URLs must return validation error instead of raising ValueError
        for bad_px in ('http://127.0.0.1:notaport', 'http://[::1', 'http://127.0.0.1:99999'):
            v1, e1 = self.deps.validate_proxy_url(bad_px)
            self.assertEqual(v1, '')
            self.assertIsNotNone(e1)
            v2, e2 = self.ota._validate_aux_proxy_url(bad_px)
            self.assertEqual(v2, '')
            self.assertIsNotNone(e2)

        # DNS resolving to loopback must raise immediately and NEVER fall through to local proxy :7890
        fake_addr = [(2, 1, 6, '', ('127.0.0.1', 443))]
        with mock.patch.object(self.deps.socket, 'getaddrinfo', return_value=fake_addr), \
                mock.patch.object(self.deps.urllib.request, 'build_opener', side_effect=AssertionError('must not open socket')):
            with self.assertRaises(self.deps._SubBlockedError):
                self.deps.download_clash_subscription(
                    'https://rebind.example.com/sub',
                    tcp_check_fn=lambda _h, _p: True,
                )


@unittest.skipIf(aiohttp is None, 'aiohttp not installed')
class ClashSubscriptionAdminApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_http_endpoints_wire_to_ota_ctl(self):
        from aiohttp.test_utils import TestClient, TestServer

        with tempfile.TemporaryDirectory() as td:
            env_ov = {
                'ADMIN_STATE': str(Path(td) / 'admin'),
                'ADMIN_MIHOMO_CFG': str(Path(td) / 'missing.yaml'),
            }
            with mock.patch.dict(os.environ, env_ov, clear=False):
                adm_mod = _load_mod('thinksmart_admin_r72', ADMIN_PY)
                admin = adm_mod.Admin()
                app = adm_mod.make_app(admin)

                seen_payloads: list[dict] = []

                async def fake_ota_call(payload: dict, timeout: float = 40.0) -> dict:
                    seen_payloads.append(dict(payload))
                    act = payload.get('action')
                    if act == 'clash-sub-status':
                        return {'ok': True, 'has_saved_url': True, 'url_masked': 'https://sub.example/s?token=****', 'proxy_count': 12}
                    if act == 'clash-sub-import':
                        return {'ok': True, 'message': 'ok', 'status': {'ok': True, 'proxy_count': 2}}
                    if act == 'clash-sub-rollback':
                        return {'ok': True, 'message': 'rolled back', 'status': {'ok': True, 'proxy_count': 12}}
                    return {'ok': False, 'error': 'unexpected'}

                with mock.patch.object(adm_mod._ts_ota, 'call_ota_ctl_async', side_effect=fake_ota_call):
                    async with TestClient(TestServer(app)) as cl:
                        hdr = {'X-TS-Peer': '127.0.0.1', 'X-TS-Admin': '1'}
                        r1 = await cl.get('/admin/api/clash-sub/status', headers=hdr)
                        self.assertEqual(r1.status, 200)
                        j1 = await r1.json()
                        self.assertEqual(j1['proxy_count'], 12)

                        r2 = await cl.post(
                            '/admin/api/clash-sub/import',
                            json={'mode': 'url', 'url': 'https://sub.example/s?token=abc'},
                            headers=hdr,
                        )
                        self.assertEqual(r2.status, 200)
                        self.assertEqual(seen_payloads[-1]['action'], 'clash-sub-import')

                        r3 = await cl.post('/admin/api/clash-sub/rollback', json={}, headers=hdr)
                        self.assertEqual(r3.status, 200)
                        self.assertEqual(seen_payloads[-1]['action'], 'clash-sub-rollback')


if __name__ == '__main__':
    unittest.main()

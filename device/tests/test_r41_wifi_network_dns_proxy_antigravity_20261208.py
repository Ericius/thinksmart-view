#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for R41: Network UI horizontal-scroll lock & Wi-Fi DNS/Proxy configuration."""

import asyncio
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True


def _resolve(device_path: str, repo_rel: str) -> pathlib.Path:
    repo_p = pathlib.Path(__file__).resolve().parents[1] / repo_rel
    if repo_p.exists():
        return repo_p
    return pathlib.Path(device_path)


def _load_net_ctl_helper():
    p = _resolve('/usr/local/sbin/thinksmart-net-ctl', 'system/sbin/thinksmart-net-ctl')
    loader = importlib.machinery.SourceFileLoader('ts_net_ctl_sbin_r41', str(p))
    spec = importlib.util.spec_from_loader('ts_net_ctl_sbin_r41', loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules['ts_net_ctl_sbin_r41'] = mod
    loader.exec_module(mod)
    return mod, p


class ThinkSmartNetCtlHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod, cls.path = _load_net_ctl_helper()

    def _fake_nm_env(self, td: str):
        p = pathlib.Path(td)
        base_proxy = p / 'proxy.conf'
        base_proxy.write_text(
            '[Service]\nEnvironment="NO_PROXY=127.0.0.1,localhost,extra.lan"\n',
            encoding='utf-8',
        )
        return {
            'TS_NET_CTL_STATE_FILE': str(p / 'wifi-proxy.json'),
            'TS_NET_CTL_ENV_FILE': str(p / 'wifi-proxy.env'),
            'TS_NET_CTL_RUN_FILE': str(p / 'run-proxy.json'),
            'TS_NET_CTL_PROFILE_FILE': str(p / '99-wifi-proxy.sh'),
            'TS_NET_CTL_APT_FILE': str(p / '90apt-proxy'),
            'TS_NET_CTL_HUB_DROPIN': str(p / 'zz-wifi-proxy.conf'),
            'TS_NET_CTL_HUB_BASE_PROXY': str(base_proxy),
            'TS_NET_CTL_NO_SYSTEMCTL': '1',
        }

    def test_status_and_set_dns_manual_and_auto(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td), clear=False):
            nm_state = {
                'ipv4.dns': '',
                'ipv4.ignore-auto-dns': 'no',
                'ipv6.dns': '',
                'ipv6.ignore-auto-dns': 'no',
                'IP4.DNS[1]': '192.168.1.1',
                'proxy.method': 'none',
                'proxy.pac-url': '',
            }
            calls = []

            def fake_run(cmd, **_kw):
                calls.append(cmd)
                if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                    return subprocess.CompletedProcess(cmd, 0, stdout='uuid-wifi-1:802-11-wireless:wlan0\n', stderr='')
                if cmd[:2] == ['nmcli', '-t'] and 'show' in cmd and 'uuid-wifi-1' in cmd:
                    lines = [
                        '802-11-wireless.ssid:TestHome-5G',
                        'ipv4.method:auto',
                        f'ipv4.dns:{nm_state["ipv4.dns"]}',
                        f'ipv4.ignore-auto-dns:{nm_state["ipv4.ignore-auto-dns"]}',
                        f'ipv6.dns:{nm_state["ipv6.dns"]}',
                        f'ipv6.ignore-auto-dns:{nm_state["ipv6.ignore-auto-dns"]}',
                        'IP4.ADDRESS[1]:192.168.1.88/24',
                        'IP4.GATEWAY:192.168.1.1',
                        f'IP4.DNS[1]:{nm_state["IP4.DNS[1]"]}',
                        f'proxy.method:{nm_state["proxy.method"]}',
                        f'proxy.pac-url:{nm_state["proxy.pac-url"]}',
                    ]
                    return subprocess.CompletedProcess(cmd, 0, stdout='\n'.join(lines) + '\n', stderr='')
                if cmd[:4] == ['nmcli', 'connection', 'modify', 'uuid']:
                    it = iter(cmd[5:])
                    for k in it:
                        v = next(it, '')
                        if k in nm_state:
                            nm_state[k] = v
                    if nm_state['ipv4.ignore-auto-dns'] == 'yes':
                        nm_state['IP4.DNS[1]'] = nm_state['ipv4.dns'].split(',')[0] or ''
                    else:
                        nm_state['IP4.DNS[1]'] = '192.168.1.1'
                    return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')
                if cmd[:3] == ['nmcli', 'device', 'reapply']:
                    return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')
                if cmd[0] == 'resolvectl':
                    if cmd[1] == 'dns':
                        dns_s = ' '.join(x for x in nm_state['ipv4.dns'].split(',') if x) or '192.168.1.1'
                        return subprocess.CompletedProcess(cmd, 0, stdout=f'Link 5 (wlan0): {dns_s}\n', stderr='')
                    return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')
                return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

            with mock.patch.object(subprocess, 'run', side_effect=fake_run), \
                 mock.patch.object(self.mod, '_local_clash_up', return_value=True):
                # Invalid DNS rejected cleanly without touching nmcli modify
                bad = self.mod.cmd_set_dns({'mode': 'manual', 'servers': ['not-an-ip']})
                self.assertFalse(bad['ok'])
                self.assertFalse(any('modify' in c for c in calls))

                bad_zero = self.mod.cmd_set_dns({'mode': 'manual', 'servers': ['0.0.0.0']})
                self.assertFalse(bad_zero['ok'])

                # Manual DNS applies both ipv4 and ipv6 ignore-auto-dns + reapplies in-place
                res = self.mod.cmd_set_dns({'ssid': 'TestHome-5G', 'mode': 'manual', 'servers': ['223.5.5.5', '119.29.29.29']})
                self.assertTrue(res['ok'], res)
                self.assertEqual(res['dns']['mode'], 'manual')
                self.assertEqual(res['dns']['servers'], ['223.5.5.5', '119.29.29.29'])
                self.assertEqual(nm_state['ipv4.ignore-auto-dns'], 'yes')
                self.assertEqual(nm_state['ipv6.ignore-auto-dns'], 'yes')
                self.assertTrue(any(c[:3] == ['nmcli', 'device', 'reapply'] for c in calls))

                # Auto DNS restores DHCP DNS
                res_auto = self.mod.cmd_set_dns({'mode': 'auto'})
                self.assertTrue(res_auto['ok'], res_auto)
                self.assertEqual(res_auto['dns']['mode'], 'auto')
                self.assertEqual(nm_state['ipv4.ignore-auto-dns'], 'no')
                self.assertEqual(nm_state['ipv6.ignore-auto-dns'], 'no')

    def test_set_proxy_manual_keep_password_pac_and_none_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            env = self._fake_nm_env(td)
            with mock.patch.dict(os.environ, env, clear=False):
                nm_state = {
                    'proxy.method': 'none',
                    'proxy.pac-url': '',
                }

                def fake_run(cmd, **_kw):
                    if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                        return subprocess.CompletedProcess(cmd, 0, stdout='uuid-wifi-1:802-11-wireless:wlan0\n', stderr='')
                    if cmd[:2] == ['nmcli', '-t'] and 'show' in cmd and 'uuid-wifi-1' in cmd:
                        lines = [
                            '802-11-wireless.ssid:TestHome-5G',
                            'ipv4.method:auto',
                            'ipv4.dns:',
                            'ipv4.ignore-auto-dns:no',
                            'ipv6.dns:',
                            'ipv6.ignore-auto-dns:no',
                            'IP4.ADDRESS[1]:192.168.1.88/24',
                            'IP4.GATEWAY:192.168.1.1',
                            'IP4.DNS[1]:192.168.1.1',
                            f'proxy.method:{nm_state["proxy.method"]}',
                            f'proxy.pac-url:{nm_state["proxy.pac-url"]}',
                        ]
                        return subprocess.CompletedProcess(cmd, 0, stdout='\n'.join(lines) + '\n', stderr='')
                    if cmd[:4] == ['nmcli', 'connection', 'modify', 'uuid']:
                        it = iter(cmd[5:])
                        for k in it:
                            v = next(it, '')
                            if k in nm_state:
                                nm_state[k] = v
                        return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')
                    return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

                with mock.patch.object(subprocess, 'run', side_effect=fake_run), \
                     mock.patch.object(self.mod, '_local_clash_up', return_value=False):
                    # 1. Invalid proxy fields rejected
                    self.assertFalse(self.mod.cmd_set_proxy({'mode': 'manual', 'host': 'bad host/path', 'port': 7890})['ok'])
                    self.assertFalse(self.mod.cmd_set_proxy({'mode': 'manual', 'host': '127.0.0.1', 'port': 70000})['ok'])
                    self.assertFalse(self.mod.cmd_set_proxy({'mode': 'pac', 'pac_url': 'ftp://bad/proxy.pac'})['ok'])

                    # 2. Manual HTTP proxy with auth writes env, apt, profile, and hub dropin (merging extra NO_PROXY)
                    r1 = self.mod.cmd_set_proxy({
                        'mode': 'manual',
                        'scheme': 'http',
                        'host': '192.168.1.2',
                        'port': 7890,
                        'username': 'u1',
                        'password': 'p@s:word',
                        'no_proxy': 'corp.internal',
                    })
                    self.assertTrue(r1['ok'], r1)
                    self.assertEqual(r1['proxy']['mode'], 'manual')
                    self.assertTrue(r1['proxy']['has_password'])
                    self.assertNotIn('password', r1['proxy'])

                    env_txt = pathlib.Path(env['TS_NET_CTL_ENV_FILE']).read_text(encoding='utf-8')
                    self.assertIn('HTTP_PROXY=http://u1:p%40s%3Aword@192.168.1.2:7890', env_txt)
                    self.assertIn('192.168.0.0/16', env_txt)
                    self.assertIn('corp.internal', env_txt)

                    hub_txt = pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).read_text(encoding='utf-8')
                    self.assertIn('extra.lan', hub_txt)
                    self.assertIn('corp.internal', hub_txt)

                    apt_txt = pathlib.Path(env['TS_NET_CTL_APT_FILE']).read_text(encoding='utf-8')
                    self.assertIn('Acquire::https::Proxy', apt_txt)

                    # 3. Updating port with keep_password=True and empty password preserves saved password
                    r2 = self.mod.cmd_set_proxy({
                        'mode': 'manual',
                        'scheme': 'socks5',
                        'host': '192.168.1.2',
                        'port': 1080,
                        'username': 'u1',
                        'password': '',
                        'keep_password': True,
                    })
                    self.assertTrue(r2['ok'], r2)
                    env_txt2 = pathlib.Path(env['TS_NET_CTL_ENV_FILE']).read_text(encoding='utf-8')
                    self.assertIn('ALL_PROXY=socks5h://u1:p%40s%3Aword@192.168.1.2:1080', env_txt2)
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_APT_FILE']).exists())

                    # 4. PAC mode writes pac_url and clears manual drop-ins
                    r3 = self.mod.cmd_set_proxy({'mode': 'pac', 'pac_url': 'http://192.168.1.2:8000/proxy.pac'})
                    self.assertTrue(r3['ok'], r3)
                    self.assertEqual(nm_state['proxy.method'], 'auto')
                    self.assertEqual(nm_state['proxy.pac-url'], 'http://192.168.1.2:8000/proxy.pac')
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).exists())

                    # 5. Turning proxy off cleans env/apt/hub dropin and restores proxy.method=none
                    r4 = self.mod.cmd_set_proxy({'mode': 'none'})
                    self.assertTrue(r4['ok'], r4)
                    self.assertEqual(r4['proxy']['mode'], 'none')
                    self.assertEqual(nm_state['proxy.method'], 'none')
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_ENV_FILE']).exists())
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).exists())
                    # Base user proxy.conf remains untouched
                    self.assertIn('extra.lan', pathlib.Path(env['TS_NET_CTL_HUB_BASE_PROXY']).read_text(encoding='utf-8'))

    def test_proxy_connectivity_check(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(('127.0.0.1', 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        try:
            ok_r = self.mod.cmd_test_proxy({'host': '127.0.0.1', 'port': port})
            self.assertTrue(ok_r['ok'], ok_r)
            self.assertIsInstance(ok_r.get('latency_ms'), int)
        finally:
            srv.close()
        bad_r = self.mod.cmd_test_proxy({'host': '127.0.0.1', 'port': port})
        self.assertFalse(bad_r['ok'])


class ClientWifiRouteAndLayoutTests(unittest.TestCase):
    def _client_paths(self):
        v2 = _resolve('/opt/thinksmart/client/current/web/v2', 'xiaozhi-client/web/v2')
        return (
            v2 / 'index.html',
            v2 / 'app.css',
            v2 / 'app.js',
            v2 / 'settings.js',
        )

    def test_css_and_html_lock_horizontal_scroll_and_keep_r24_invariants(self):
        html_p, css_p, js_p, set_p = self._client_paths()
        html = html_p.read_text(encoding='utf-8')
        css = css_p.read_text(encoding='utf-8')
        js = js_p.read_text(encoding='utf-8')
        set_js = set_p.read_text(encoding='utf-8')

        # Grid & box overflow locks in both landscape & portrait
        self.assertIn('overflow-x: hidden', css)
        self.assertIn('overflow-x: clip', css)
        self.assertIn('grid-template-columns: repeat(2, minmax(0, 1fr))', css)
        self.assertIn('html.ts-portrait .w-nets { grid-template-columns: minmax(0, 1fr); }', css)
        self.assertIn('html.ts-portrait .net-wifi-list { grid-template-columns: minmax(0, 1fr);', css)
        self.assertIn('min-width: 0; max-width: 100%; height: 78px;', css)

        # R24 CSS invariants
        self.assertEqual(re.findall(r'\d+\.\d+px', css), [])
        self.assertLessEqual(set(re.findall(r'font-weight:\s*(\w+)', css)), {'400', '700'})
        sizes = [int(v) for v in re.findall(r'font-size:\s*(\d+)px', css)]
        self.assertGreaterEqual(min(sizes), 15)
        self.assertNotIn('backdrop-filter', css)

        # Every $('id') used in app.js / settings.js exists in index.html
        ids = set(re.findall(r'id="([\w-]+)"', html + js + set_js))
        used = set(re.findall(r"\$\('([\w-]+)'\)", js + set_js))
        used |= {x for t in re.findall(r"slider\('(\w+)', '(\w+)'", js) for x in t}
        self.assertEqual(used - ids, {'pending'})

        for req_id in ('netDnsBtn', 'netProxyBtn', 'wOpenDns', 'wOpenProxy', 'wDns', 'wProxy', 'wDns1', 'wProxyHost'):
            self.assertIn(f'id="{req_id}"', html)
        for removed_id in ('adminQrCard', 'adminQr', 'netDetailBtn', 'wifiBtn'):
            self.assertNotIn(f'id="{removed_id}"', html)
        self.assertNotIn('data-c="open-weather"', html)
        self.assertNotIn('data-c="tutor"', set_js)

    def test_client_web_wifi_detail_dns_proxy_routes(self):
        client_root = _resolve('/opt/thinksmart/client/current', 'xiaozhi-client')
        inserted = False
        if str(client_root) not in sys.path:
            sys.path.insert(0, str(client_root))
            inserted = True
        try:
            try:
                from aiohttp.test_utils import TestClient, TestServer
                from thinksmart_client import net_ctl, web as web_mod
            except ImportError as exc:
                self.skipTest(f'aiohttp/thinksmart_client unavailable: {exc}')

            class _FakeEvents:
                queues = set()
                def publish(self, *_a): pass

            class _FakeClient:
                cfg = {'port': 8090, 'hub_http': 'http://127.0.0.1:9'}
                volume = 50
                alarm_volume = 70
                state = 'idle'
                ring = None
                keys = types.SimpleNamespace(mic_on=True)
                events = _FakeEvents()
                airplay_state = {'ok': True, 'available': False, 'enabled': False, 'mirroring': False, 'streaming': False}
                def alarm_view(self): return {'items': [], 'missed': [], 'ringing': False, 'synced': True, 'volume': 70, 'tone': 'coffee', 'tones': {}}
                def brightness(self): return {'level': 80, 'dimmed': False}
                def snapshot(self): return {'status': {'state': 'idle'}, 'models': {'current': None, 'options': []}, 'thread': {'entry': None, 'messages': []}, 'airplay': self.airplay_state}
                def health(self): return {'audio': True, 'hub': True}
                async def end(self): pass
                async def abort(self): pass
                async def ptt_start(self): pass
                async def ptt_stop(self): pass
                async def wake(self, *_a): pass
                async def refresh_airplay(self): return self.airplay_state
                async def set_airplay(self, enabled): return self.airplay_state

            seen = []
            with mock.patch.object(net_ctl, 'wifi_detail_sync', return_value={'ok': True, 'connected': True, 'ssid': 'Home5G', 'dns': {'mode': 'auto'}, 'proxy': {'mode': 'none'}}), \
                 mock.patch.object(net_ctl, 'wifi_set_dns_sync', side_effect=lambda b: (seen.append(('dns', b)) or {'ok': True, 'dns': {'mode': b.get('mode')}})), \
                 mock.patch.object(net_ctl, 'wifi_set_proxy_sync', side_effect=lambda b: (seen.append(('proxy', b)) or {'ok': True, 'proxy': {'mode': b.get('mode')}})), \
                 mock.patch.object(net_ctl, 'wifi_test_proxy_sync', return_value={'ok': True, 'latency_ms': 3}):
                async def _go():
                    app = web_mod.make_app(_FakeClient(), display_ctl=False)
                    async with TestClient(TestServer(app)) as tc:
                        hdr = {'Host': '127.0.0.1:8090', 'Origin': 'http://127.0.0.1:8090'}
                        r1 = await tc.get('/api/wifi?cmd=detail', headers=hdr)
                        self.assertEqual(r1.status, 200)
                        j1 = await r1.json()
                        self.assertEqual(j1.get('ssid'), 'Home5G')

                        r2 = await tc.post('/api/wifi', json={'cmd': 'set_dns', 'mode': 'manual', 'servers': ['223.5.5.5']}, headers=hdr)
                        self.assertEqual(r2.status, 200)
                        self.assertTrue((await r2.json())['ok'])

                        r3 = await tc.post('/api/wifi', json={'cmd': 'test_proxy', 'host': '127.0.0.1', 'port': 7890}, headers=hdr)
                        self.assertEqual(r3.status, 200)
                        self.assertEqual((await r3.json())['latency_ms'], 3)

                        r4 = await tc.post('/api/wifi', json={'cmd': 'set_proxy', 'mode': 'manual', 'host': '127.0.0.1', 'port': 7890}, headers=hdr)
                        self.assertEqual(r4.status, 200)
                        self.assertTrue((await r4.json())['ok'])

                asyncio.run(_go())
            self.assertEqual(seen[0][0], 'dns')
            self.assertEqual(seen[1][0], 'proxy')
        finally:
            if inserted and str(client_root) in sys.path:
                sys.path.remove(str(client_root))


if __name__ == '__main__':
    unittest.main()

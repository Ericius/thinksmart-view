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
import struct
import subprocess
import sys
import tempfile
import threading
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

                for bad_ip in ('127.0.0.53', '::ffff:127.0.0.1', '::1', '169.254.1.1', 'fe80::1', '224.0.0.1', '255.255.255.255'):
                    bad_r = self.mod.cmd_set_dns({'mode': 'manual', 'servers': [bad_ip]})
                    self.assertFalse(bad_r['ok'], f'{bad_ip} must be rejected')
                self.assertFalse(any('modify' in c for c in calls))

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
                    # 1. Invalid proxy fields rejected (including 0.0.0.0 & multicast IPs)
                    self.assertFalse(self.mod.cmd_set_proxy({'mode': 'manual', 'host': 'bad host/path', 'port': 7890})['ok'])
                    self.assertFalse(self.mod.cmd_set_proxy({'mode': 'manual', 'host': '127.0.0.1', 'port': 70000})['ok'])
                    for bad_host in ('0.0.0.0', '[0.0.0.0]', '::', '[::]', '224.0.0.1', '[ff02::1]', '[bad]'):
                        self.assertFalse(
                            self.mod.cmd_set_proxy({'mode': 'manual', 'host': bad_host, 'port': 7890})['ok'],
                            f'{bad_host} must be rejected',
                        )
                    self.assertFalse(self.mod.cmd_set_proxy({'mode': 'pac', 'pac_url': 'ftp://bad/proxy.pac'})['ok'])

                    # 2. Manual HTTP proxy with auth writes shell-quoted env, apt, profile, and %%-escaped hub dropin
                    r1 = self.mod.cmd_set_proxy({
                        'mode': 'manual',
                        'scheme': 'http',
                        'host': '192.168.1.2',
                        'port': 7890,
                        'username': 'u1',
                        'password': 'p@s:word',
                        'no_proxy': '*.example.com,corp.internal',
                    })
                    self.assertTrue(r1['ok'], r1)
                    self.assertEqual(r1['proxy']['mode'], 'manual')
                    self.assertTrue(r1['proxy']['has_password'])
                    self.assertNotIn('password', r1['proxy'])

                    env_p = pathlib.Path(env['TS_NET_CTL_ENV_FILE'])
                    env_txt = env_p.read_text(encoding='utf-8')
                    self.assertIn('HTTP_PROXY=http://u1:p%40s%3Aword@192.168.1.2:7890', env_txt)
                    self.assertIn("NO_PROXY='127.0.0.1,localhost,::1,.local,192.168.0.0/16,10.0.0.0/8,172.16.0.0/12,*.example.com,corp.internal'", env_txt)
                    sh_chk = subprocess.run(['sh', '-n', str(env_p)], capture_output=True, text=True)
                    self.assertEqual(sh_chk.returncode, 0, sh_chk.stderr)

                    hub_txt = pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).read_text(encoding='utf-8')
                    self.assertIn('p%%40s%%3Aword', hub_txt)
                    self.assertIn('extra.lan', hub_txt)
                    self.assertIn('corp.internal', hub_txt)

                    apt_txt = pathlib.Path(env['TS_NET_CTL_APT_FILE']).read_text(encoding='utf-8')
                    self.assertIn('Acquire::https::Proxy', apt_txt)

                    # 3. Changing username with keep_password=True and empty password must NOT keep old user's password
                    r_other = self.mod.cmd_set_proxy({
                        'mode': 'manual',
                        'scheme': 'http',
                        'host': '192.168.1.2',
                        'port': 7890,
                        'username': 'u2',
                        'password': '',
                        'keep_password': True,
                    })
                    self.assertTrue(r_other['ok'], r_other)
                    self.assertFalse(r_other['proxy']['has_password'])
                    env_txt_other = env_p.read_text(encoding='utf-8')
                    self.assertIn('HTTP_PROXY=http://u2@192.168.1.2:7890', env_txt_other)
                    self.assertNotIn('word', env_txt_other)

                    # Restore u1 password, then update port as SOCKS5 with keep_password=True
                    self.assertTrue(self.mod.cmd_set_proxy({
                        'mode': 'manual', 'scheme': 'http', 'host': '192.168.1.2', 'port': 7890,
                        'username': 'u1', 'password': 'p@s:word',
                    })['ok'])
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
                    self.assertIn('ALL_PROXY=socks5h://u1@192.168.1.2:1080', env_txt2)
                    self.assertNotIn('p%40s%3Aword', env_txt2)
                    self.assertNotIn('HTTP_PROXY=', env_txt2)
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_APT_FILE']).exists())
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).exists())

                    # 4. PAC mode writes quoted pac_url and clears manual drop-ins
                    r3 = self.mod.cmd_set_proxy({'mode': 'pac', 'pac_url': 'http://192.168.1.2:8000/proxy.pac'})
                    self.assertTrue(r3['ok'], r3)
                    self.assertEqual(nm_state['proxy.method'], 'auto')
                    self.assertEqual(nm_state['proxy.pac-url'], 'http://192.168.1.2:8000/proxy.pac')
                    self.assertIn('TS_WIFI_PROXY_PAC_URL=http://192.168.1.2:8000/proxy.pac', env_p.read_text(encoding='utf-8'))
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).exists())

                    # 5. Turning proxy off cleans env/apt/hub dropin and restores proxy.method=none
                    r4 = self.mod.cmd_set_proxy({'mode': 'none'})
                    self.assertTrue(r4['ok'], r4)
                    self.assertEqual(r4['proxy']['mode'], 'none')
                    self.assertEqual(nm_state['proxy.method'], 'none')
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_ENV_FILE']).exists())
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).exists())
                    self.assertFalse(pathlib.Path(env['TS_NET_CTL_PROFILE_FILE']).exists())
                    # Base user proxy.conf remains untouched
                    self.assertIn('extra.lan', pathlib.Path(env['TS_NET_CTL_HUB_BASE_PROXY']).read_text(encoding='utf-8'))

    def test_dns_ipv6_disabled_and_apply_active_disconnect_cleanup(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td), clear=False):
            env = {k: os.environ[k] for k in self._fake_nm_env(td)}
            calls = []
            active_uuid = 'uuid-wifi-1'

            def fake_run(cmd, **_kw):
                calls.append(cmd)
                if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                    out = f'{active_uuid}:802-11-wireless:wlan0\n' if active_uuid else 'uuid-lo:loopback:lo\n'
                    return subprocess.CompletedProcess(cmd, 0, stdout=out, stderr='')
                if cmd[:4] == ['nmcli', '-t', '-f', 'UUID']:
                    return subprocess.CompletedProcess(cmd, 0, stdout='uuid-wifi-1\n', stderr='')
                if cmd[:2] == ['nmcli', '-t'] and 'show' in cmd and 'uuid-wifi-1' in cmd:
                    lines = [
                        '802-11-wireless.ssid:TestHome-5G',
                        'ipv4.method:auto',
                        'ipv4.dns:',
                        'ipv4.ignore-auto-dns:no',
                        'ipv6.method:disabled',
                        'ipv6.dns:',
                        'ipv6.ignore-auto-dns:no',
                        'IP4.ADDRESS[1]:192.168.1.88/24',
                        'IP4.GATEWAY:192.168.1.1',
                        'IP4.DNS[1]:192.168.1.1',
                        'proxy.method:none',
                        'proxy.pac-url:',
                    ]
                    return subprocess.CompletedProcess(cmd, 0, stdout='\n'.join(lines) + '\n', stderr='')
                if cmd[0] == 'resolvectl' and cmd[1] == 'dns':
                    return subprocess.CompletedProcess(cmd, 0, stdout='Link 5 (wlan0): 223.5.5.5\n', stderr='')
                return subprocess.CompletedProcess(cmd, 0, stdout='', stderr='')

            with mock.patch.object(subprocess, 'run', side_effect=fake_run), \
                 mock.patch.object(self.mod, '_local_clash_up', return_value=False):
                bad_v6 = self.mod.cmd_set_dns({'mode': 'manual', 'servers': ['2400:3200::1']})
                self.assertFalse(bad_v6['ok'])

                ok_v4 = self.mod.cmd_set_dns({'mode': 'manual', 'servers': ['223.5.5.5']})
                self.assertTrue(ok_v4['ok'], ok_v4)
                mod_cmds = [c for c in calls if c[:4] == ['nmcli', 'connection', 'modify', 'uuid']]
                self.assertTrue(mod_cmds)
                self.assertNotIn('ipv6.dns', mod_cmds[-1])
                self.assertNotIn('ipv6.ignore-auto-dns', mod_cmds[-1])

                # Save a proxy + orphan UUID, then simulate disconnect -> apply-active must clean files & prune orphan
                pathlib.Path(env['TS_NET_CTL_STATE_FILE']).write_text(json.dumps({
                    'profiles': {
                        'uuid-wifi-1': {'mode': 'manual', 'scheme': 'http', 'host': '127.0.0.1', 'port': 7890},
                        'uuid-deleted': {'mode': 'manual', 'scheme': 'http', 'host': '127.0.0.1', 'port': 7890},
                    }
                }), encoding='utf-8')
                res_up = self.mod.cmd_apply_active({})
                self.assertTrue(res_up['applied'])
                self.assertTrue(pathlib.Path(env['TS_NET_CTL_ENV_FILE']).is_file())
                self.assertTrue(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).is_file())
                stored = json.loads(pathlib.Path(env['TS_NET_CTL_STATE_FILE']).read_text(encoding='utf-8'))
                self.assertNotIn('uuid-deleted', stored['profiles'])

                active_uuid = ''
                res_down = self.mod.cmd_apply_active({})
                self.assertFalse(res_down['applied'])
                self.assertTrue(res_down['cleaned'])
                self.assertFalse(pathlib.Path(env['TS_NET_CTL_ENV_FILE']).exists())
                self.assertFalse(pathlib.Path(env['TS_NET_CTL_APT_FILE']).exists())
                self.assertFalse(pathlib.Path(env['TS_NET_CTL_HUB_DROPIN']).exists())
                run_data = json.loads(pathlib.Path(env['TS_NET_CTL_RUN_FILE']).read_text(encoding='utf-8'))
                self.assertEqual(run_data['mode'], 'none')

    def test_proxy_connectivity_check(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(('127.0.0.1', 0))
            server.listen(1)
            server.settimeout(4)
            port = server.getsockname()[1]
            request = []

            def reject_auth():
                with server.accept()[0] as conn:
                    request.append(conn.recv(4096))
                    conn.sendall(b'HTTP/1.1 407 Proxy Authentication Required\r\nContent-Length: 0\r\n\r\n')

            worker = threading.Thread(target=reject_auth, daemon=True)
            worker.start()
            result = self.mod.cmd_test_proxy({'scheme': 'http', 'host': '127.0.0.1', 'port': port})
            worker.join(5)
            self.assertFalse(result['ok'])
            self.assertIn('认证', result['error'])
            self.assertTrue(request[0].startswith(b'CONNECT connectivitycheck.gstatic.com:443 HTTP/'))

        with mock.patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '000:204', '')) as curl:
            result = self.mod.cmd_test_proxy({'scheme': 'socks5', 'host': '192.0.2.11', 'port': 1080,
                                             'username': 'tester', 'password': 'sample:pass'})
            self.assertTrue(result['ok'])
            self.assertNotIn('sample', ' '.join(curl.call_args.args[0]))
            self.assertIn('socks5h://tester:sample%3Apass@192.0.2.11:1080', curl.call_args.kwargs['input'])

        # Fallback to connect.rom.miui.com/generate_204 when primary gstatic probe times out (rc=28)
        with mock.patch.object(subprocess, 'run', side_effect=[
            subprocess.CompletedProcess([], 28, '000:000', ''),
            subprocess.CompletedProcess([], 0, '200:204', ''),
        ]) as curl_fb:
            res_fb = self.mod.cmd_test_proxy({'scheme': 'http', 'host': '192.0.2.11', 'port': 7890})
            self.assertTrue(res_fb['ok'], res_fb)
            self.assertEqual(curl_fb.call_count, 2)

        # Must NOT fall back on 407 authentication failure
        with mock.patch.object(subprocess, 'run', return_value=subprocess.CompletedProcess([], 56, '407:407', '')) as curl_auth:
            res_auth = self.mod.cmd_test_proxy({'scheme': 'http', 'host': '192.0.2.11', 'port': 7890})
            self.assertFalse(res_auth['ok'])
            self.assertIn('认证', res_auth['error'])
            self.assertEqual(curl_auth.call_count, 1)

        # PAC URL test: validates FindProxyForURL presence and HTTP 200
        with mock.patch.object(subprocess, 'run', side_effect=[
            subprocess.CompletedProcess([], 0, 'function FindProxyForURL(url, host) { return "DIRECT"; }\n200', ''),
            subprocess.CompletedProcess([], 0, '<html>not a pac</html>\n200', ''),
            subprocess.CompletedProcess([], 0, 'not found\n404', ''),
        ]):
            pac_ok = self.mod.cmd_test_proxy({'mode': 'pac', 'pac_url': 'https://example.test/proxy.pac'})
            self.assertTrue(pac_ok['ok'], pac_ok)
            self.assertEqual(pac_ok['mode'], 'pac')
            pac_bad_body = self.mod.cmd_test_proxy({'mode': 'pac', 'pac_url': 'https://example.test/proxy.pac'})
            self.assertFalse(pac_bad_body['ok'])
            self.assertIn('FindProxyForURL', pac_bad_body['error'])
            pac_bad_code = self.mod.cmd_test_proxy({'mode': 'pac', 'pac_url': 'https://example.test/proxy.pac'})
            self.assertFalse(pac_bad_code['ok'])
            self.assertIn('404', pac_bad_code['error'])

    def test_dns_probe_settle_wait_and_apply_active_convergence(self):
        # 1. Invalid DNS rejected & loopback/special blocked in cmd_test_dns
        self.assertFalse(self.mod.cmd_test_dns({'servers': []})['ok'])
        self.assertFalse(self.mod.cmd_test_dns({'servers': ['127.0.0.53']})['ok'])

        # 2. Real UDP wire-format DNS probe against local mock responder
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as srv:
            srv.bind(('127.0.0.1', 0))
            srv.settimeout(3)
            port = srv.getsockname()[1]

            def respond_once(rcode: int = 0):
                pkt, addr = srv.recvfrom(512)
                txid = pkt[:2]
                flags = 0x8180 | (rcode & 0x0F)
                resp = txid + struct.pack('!HHHHH', flags, 1, 0, 0, 0) + pkt[12:]
                srv.sendto(resp, addr)

            t1 = threading.Thread(target=respond_once, args=(0,), daemon=True)
            t1.start()
            ok_probe = self.mod._probe_single_dns('127.0.0.1', timeout=1.5, port=port)
            t1.join(3)
            self.assertTrue(ok_probe['ok'], ok_probe)
            self.assertIsInstance(ok_probe['latency_ms'], int)

            t2 = threading.Thread(target=respond_once, args=(2,), daemon=True)
            t2.start()
            fail_probe = self.mod._probe_single_dns('127.0.0.1', timeout=1.5, port=port)
            t2.join(3)
            self.assertFalse(fail_probe['ok'])
            self.assertIn('错误码 2', fail_probe['error'])

        with mock.patch.object(self.mod, '_probe_single_dns', side_effect=[
            {'server': '223.5.5.5', 'ok': True, 'latency_ms': 9},
            {'server': '119.29.29.29', 'ok': True, 'latency_ms': 14},
        ]):
            res = self.mod.cmd_test_dns({'servers': ['223。5。5。5', '119.29.29.29']})
            self.assertTrue(res['ok'], res)
            self.assertIn('223.5.5.5 (9 ms)', res['summary'])

        # 3. cmd_set_dns settle wait picks up delayed resolvectl update without returning stale warning
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td)):
            props = {
                '802-11-wireless.ssid': 'TestHome-5G', 'ipv4.method': 'auto', 'ipv6.method': 'disabled',
                'ipv4.dns': '', 'ipv4.ignore-auto-dns': 'no', 'proxy.method': 'none', 'proxy.pac-url': '',
            }
            eff_seq = iter([['192.168.1.1'], ['223.5.5.5'], ['223.5.5.5']])
            with (
                mock.patch.object(self.mod, '_active_wifi', return_value=('wifi-A', 'wlan0')),
                mock.patch.object(self.mod, '_read_wifi_props', side_effect=lambda _u: props.copy()),
                mock.patch.object(self.mod, '_nmcli', return_value=subprocess.CompletedProcess([], 0, '', '')),
                mock.patch.object(self.mod, '_read_resolvectl_dns', side_effect=lambda _d: next(eff_seq, ['223.5.5.5'])),
                mock.patch.object(self.mod.time, 'sleep', return_value=None),
            ):
                set_res = self.mod.cmd_set_dns({'uuid': 'wifi-A', 'mode': 'manual', 'servers': ['223.5.5.5']})
                self.assertTrue(set_res['ok'], set_res)
                self.assertEqual(set_res['dns']['effective'], ['223.5.5.5'])
                self.assertEqual(set_res['note'], '手动 DNS 已生效')

        # 4. _prune_orphan_profiles must NOT wipe profiles on empty nmcli stdout, and apply-active converges on Wi-Fi switch
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td)):
            env = {k: os.environ[k] for k in self._fake_nm_env(td)}
            store = {'profiles': {'uuid-1': {'mode': 'manual', 'host': '127.0.0.1', 'port': 7890}}}
            with mock.patch.object(self.mod, '_nmcli', return_value=subprocess.CompletedProcess([], 0, '', '')):
                self.assertFalse(self.mod._prune_orphan_profiles(store))
                self.assertIn('uuid-1', store['profiles'])

            pathlib.Path(env['TS_NET_CTL_STATE_FILE']).write_text(json.dumps({
                'profiles': {'uuid-A': {'mode': 'manual', 'scheme': 'http', 'host': '127.0.0.1', 'port': 7890}}
            }), encoding='utf-8')
            active_seq = iter([('uuid-A', 'wlan0'), ('uuid-B', 'wlan0'), ('uuid-B', 'wlan0'), ('uuid-B', 'wlan0')])
            with (
                mock.patch.object(self.mod, '_nmcli', return_value=subprocess.CompletedProcess([], 0, 'uuid-A\nuuid-B\n', '')),
                mock.patch.object(self.mod, '_active_wifi', side_effect=lambda: next(active_seq, ('uuid-B', 'wlan0'))),
                mock.patch.object(self.mod, '_reload_hub_proxy_user_unit', return_value=True),
            ):
                res_conv = self.mod.cmd_apply_active({})
                self.assertTrue(res_conv['ok'], res_conv)
                self.assertEqual(res_conv['uuid'], 'uuid-B')
                self.assertFalse(pathlib.Path(env['TS_NET_CTL_ENV_FILE']).exists())

    def test_dns_failure_restores_profile_without_reconnecting(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td)):
            original = {
                '802-11-wireless.ssid': 'TestHome-5G', 'ipv4.method': 'auto', 'ipv6.method': 'auto',
                'ipv4.dns': '192.0.2.53', 'ipv4.ignore-auto-dns': 'yes',
                'ipv6.dns': '', 'ipv6.ignore-auto-dns': 'no',
            }
            stored = original.copy()
            reapply_count = 0

            def nmcli(*args, **kwargs):
                nonlocal reapply_count
                if args[:3] == ('connection', 'modify', 'uuid'):
                    self.assertEqual(args[3], 'wifi-A')
                    fields = iter(args[4:])
                    stored.update(zip(fields, fields))
                    return subprocess.CompletedProcess(args, 0, '', '')
                self.assertEqual(args, ('device', 'reapply', 'wlan0'))
                reapply_count += 1
                return subprocess.CompletedProcess(args, 1 if reapply_count == 1 else 0, '', '')

            with (
                mock.patch.object(self.mod, '_active_wifi', return_value=('wifi-A', 'wlan0')),
                mock.patch.object(self.mod, '_read_wifi_props', side_effect=lambda _uuid: stored.copy()),
                mock.patch.object(self.mod, '_nmcli', side_effect=nmcli),
            ):
                result = self.mod.cmd_set_dns({'uuid': 'wifi-A', 'mode': 'manual', 'servers': ['192.0.2.54']})
            self.assertFalse(result['ok'])
            self.assertIn('已恢复', result['error'])
            self.assertEqual(stored, original)
            self.assertEqual(reapply_count, 2)

    def test_old_same_name_profile_is_rejected_and_mid_save_switch_never_reconnects(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td)):
            payload = {'uuid': 'wifi-A', 'ssid': 'TestHome-5G', 'mode': 'manual', 'servers': ['192.0.2.53']}
            with (
                mock.patch.object(self.mod, '_active_wifi', return_value=('wifi-B', 'wlan0')),
                mock.patch.object(self.mod, '_nmcli') as calls,
            ):
                self.assertEqual(self.mod.cmd_set_dns(payload)['reason'], 'not_active')
                self.assertEqual(self.mod.cmd_set_proxy({**payload, 'mode': 'none'})['reason'], 'not_active')
                calls.assert_not_called()

            props = {'802-11-wireless.ssid': 'TestHome-5G', 'ipv4.method': 'auto', 'ipv6.method': 'disabled'}
            with (
                mock.patch.object(self.mod, '_active_wifi', side_effect=[
                    ('wifi-A', 'wlan0'), ('wifi-A', 'wlan0'), ('wifi-B', 'wlan0'), ('wifi-B', 'wlan0'),
                ]),
                mock.patch.object(self.mod, '_read_wifi_props', return_value=props),
                mock.patch.object(self.mod, '_nmcli', return_value=subprocess.CompletedProcess([], 0, '', '')) as calls,
            ):
                self.assertEqual(self.mod.cmd_set_dns(payload)['reason'], 'not_active')
                self.assertEqual([c.args[:4] for c in calls.call_args_list], [
                    ('connection', 'modify', 'uuid', 'wifi-A'),
                    ('connection', 'modify', 'uuid', 'wifi-A'),
                ])
                self.assertEqual(calls.call_args.args[-4:], ('ipv4.dns', '', 'ipv4.ignore-auto-dns', 'no'))

    def test_proxy_partial_write_restores_profile_and_runtime_files(self):
        with tempfile.TemporaryDirectory() as td, mock.patch.dict(os.environ, self._fake_nm_env(td)):
            fields = {'proxy.method': 'none', 'proxy.pac-url': ''}

            def nmcli(*args, **kwargs):
                if args[:3] == ('connection', 'modify', 'uuid'):
                    settings = iter(args[4:])
                    fields.update(zip(settings, settings))
                return subprocess.CompletedProcess(args, 0, '', '')

            with (
                mock.patch.object(self.mod, '_active_wifi', return_value=('wifi-A', 'wlan0')),
                mock.patch.object(self.mod, '_read_wifi_props', side_effect=lambda _uuid: fields.copy()),
                mock.patch.object(self.mod, '_read_resolvectl_dns', return_value=[]),
                mock.patch.object(self.mod, '_local_clash_up', return_value=False),
                mock.patch.object(self.mod, '_reload_hub_proxy_user_unit') as reload_hub,
                mock.patch.object(self.mod, '_nmcli', side_effect=nmcli),
            ):
                saved = self.mod.cmd_set_proxy({'uuid': 'wifi-A', 'mode': 'pac', 'pac_url': 'https://example.test/a.pac'})
                self.assertTrue(saved['ok'])
                directory = pathlib.Path(td)
                previous = {p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}
                write = self.mod._write_text_if_changed

                def fail_apt(path, *args, **kwargs):
                    if path == self.mod._apt_file():
                        raise OSError('simulated disk write failure')
                    return write(path, *args, **kwargs)

                with mock.patch.object(self.mod, '_write_text_if_changed', side_effect=fail_apt):
                    result = self.mod.cmd_set_proxy({'uuid': 'wifi-A', 'mode': 'manual', 'host': '192.0.2.11', 'port': 3128})
                self.assertFalse(result['ok'])
                self.assertEqual(fields, {'proxy.method': 'auto', 'proxy.pac-url': 'https://example.test/a.pac'})
                self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir() if p.is_file()}, previous)
                reload_hub.assert_not_called()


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

        for req_id in ('netDnsBtn', 'netProxyBtn', 'wOpenDns', 'wOpenProxy', 'wDns', 'wProxy', 'wDns1', 'wDns3', 'wDnsTestBtn', 'wProxyHost', 'wProxyClearPw'):
            self.assertIn(f'id="{req_id}"', html)
        for removed_id in ('adminQrCard', 'adminQr', 'netDetailBtn', 'wifiBtn'):
            self.assertNotIn(f'id="{removed_id}"', html)
        self.assertNotIn('data-c="open-weather"', html)
        self.assertNotIn('data-c="tutor"', set_js)

        # Frontend disconnect cleanup, smart paste/DNS test/clear pw, & R24 CSS
        self.assertIn('.w-pw-clear', css)
        self.assertIn('wifiDetail = null', js)
        self.assertIn('uuid: wifiDns.uuid', js)
        self.assertIn('uuid: wifiProxy.uuid', js)
        self.assertIn('seq !== wifiDns.seq', js)
        self.assertIn('seq !== wifiProxy.seq', js)
        self.assertIn('canKeepProxyPassword()', js)
        self.assertIn('applyProxyHostPaste', js)
        self.assertIn('testWifiDns', js)
        self.assertIn("wifiProxy.scheme === 'http'", js)

        # Sudoers includes test-dns
        sudoers_p = _resolve('/etc/sudoers.d/thinksmart-net-ctl', 'configs/etc/sudoers.d/thinksmart-net-ctl')
        if os.access(sudoers_p, os.R_OK):
            self.assertIn('/usr/local/sbin/thinksmart-net-ctl test-dns', sudoers_p.read_text(encoding='utf-8'))
        else:
            # 2026-12-09 Claude r29: on the device the rule file is root-only (0440) and the suites run as ubuntu
            # (PermissionError before). Ask sudo for ubuntu's effective rules instead: no password needed to list.
            r = subprocess.run(['sudo', '-n', '-l'], capture_output=True, text=True, timeout=10)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            self.assertRegex(re.sub(r'\s+', ' ', r.stdout), r'NOPASSWD: [^()]*/usr/local/sbin/thinksmart-net-ctl test-dns')
        for field_id in ('wDns1', 'wDns2', 'wDns3', 'wProxyHost', 'wProxyPort', 'wProxyUser', 'wProxyPass', 'wProxyPacUrl'):
            tag = re.search(rf'<input id="{field_id}"[^>]*>', html).group()
            self.assertNotIn('data-ts-num', tag)

        # Kiosk WebKit proxy API uses WebsiteDataManager / shlex + dispatcher hook valid
        kiosk_p = _resolve('/usr/local/bin/thinksmart-kiosk.py', 'kiosk/thinksmart-kiosk.py')
        kiosk_src = kiosk_p.read_text(encoding='utf-8')
        self.assertIn('get_website_data_manager', kiosk_src)
        self.assertIn('shlex.split', kiosk_src)
        self.assertIn("msg.get('cmd') in ('set_proxy', 'connect', 'forget')", kiosk_src)

        disp_p = _resolve(
            '/etc/NetworkManager/dispatcher.d/90-thinksmart-wifi-proxy',
            'configs/etc/NetworkManager/dispatcher.d/90-thinksmart-wifi-proxy',
        )
        self.assertTrue(disp_p.is_file())
        sh_disp = subprocess.run(['sh', '-n', str(disp_p)], capture_output=True, text=True)
        self.assertEqual(sh_disp.returncode, 0, sh_disp.stderr)

        # OTA helper unquotes shell-quoted /etc/thinksmart-wifi-proxy.env cleanly
        ota_p = _resolve('/usr/local/sbin/thinksmart-ota-ctl', 'system/sbin/thinksmart-ota-ctl')
        ota_src = ota_p.read_text(encoding='utf-8')
        self.assertIn('shlex.split', ota_src)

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
                 mock.patch.object(net_ctl, 'wifi_test_dns_sync', return_value={'ok': True, 'summary': '223.5.5.5 (8 ms)'}), \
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

                        r2t = await tc.post('/api/wifi', json={'cmd': 'test_dns', 'servers': ['223.5.5.5']}, headers=hdr)
                        self.assertEqual(r2t.status, 200)
                        self.assertIn('223.5.5.5', (await r2t.json())['summary'])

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

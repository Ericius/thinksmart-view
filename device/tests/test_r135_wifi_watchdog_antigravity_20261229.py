"""r135 (Antigravity, 2026-12-29): Wi-Fi 5GHz CN 监管域 + 关省电归档 + 90s 假连看门狗。

- 验证 `/etc/modprobe.d/99-thinksmart-regdom.conf`、`zz-thinksmart-wifi-powersave-off.conf`、
  `thinksmart-wifi-watchdog.service/.timer` 与 `/usr/local/sbin/thinksmart-wifi-watchdog` 全部齐备且已接入 sync/OTA；
- 验证看门狗的防误杀护栏：正常 ping 快速返回、禁 ping 路由走 arping / neigh REACHABLE / rx_bytes 流量增长兜底、
  视频通话/AirPlay 期间让路、绝不干扰用户手动断开（disconnected）、冷却防抖与真假连自愈恢复。
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
REPO_DIR = DEV_DIR.parent
IS_REPO = (DEV_DIR / 'system' / 'sbin' / 'thinksmart-wifi-watchdog').is_file()
WATCHDOG_PATH = (DEV_DIR / 'system' / 'sbin' / 'thinksmart-wifi-watchdog') if IS_REPO else Path('/usr/local/sbin/thinksmart-wifi-watchdog')
CFG_DIR = (DEV_DIR / 'configs') if IS_REPO else Path('/')


def _load_watchdog():
    loader = importlib.machinery.SourceFileLoader('thinksmart_wifi_watchdog_r135', str(WATCHDOG_PATH))
    spec = importlib.util.spec_from_loader('thinksmart_wifi_watchdog_r135', loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class WifiHardeningConfigTests(unittest.TestCase):
    @unittest.skipUnless(IS_REPO, 'repo-only manifest & config checks')
    def test_01_config_files_and_lf_endings(self):
        regdom = CFG_DIR / 'etc' / 'modprobe.d' / '99-thinksmart-regdom.conf'
        psave = CFG_DIR / 'etc' / 'NetworkManager' / 'conf.d' / 'zz-thinksmart-wifi-powersave-off.conf'
        svc = CFG_DIR / 'systemd-system' / 'thinksmart-wifi-watchdog.service'
        tmr = CFG_DIR / 'systemd-system' / 'thinksmart-wifi-watchdog.timer'

        for p in (regdom, psave, svc, tmr, WATCHDOG_PATH):
            self.assertTrue(p.is_file(), f'Missing {p}')
            self.assertNotIn(b'\r\n', p.read_bytes(), f'CRLF found in {p}')

        self.assertIn('options cfg80211 ieee80211_regdom=CN', regdom.read_text(encoding='utf-8'))
        self.assertIn('wifi.powersave = 2', psave.read_text(encoding='utf-8'))
        self.assertIn('/usr/local/sbin/thinksmart-wifi-watchdog', svc.read_text(encoding='utf-8'))
        svc_txt = svc.read_text(encoding='utf-8')
        self.assertIn('-B -I -S /usr/local/sbin/thinksmart-wifi-watchdog', svc_txt)
        self.assertIn('MemoryMax=64M', svc_txt)
        self.assertIn('TimeoutStartSec=150', svc_txt)
        self.assertIn('UMask=0077', svc_txt)
        tmr_txt = tmr.read_text(encoding='utf-8')
        self.assertIn('OnUnitInactiveSec=90s', tmr_txt)
        self.assertIn('Unit=thinksmart-wifi-watchdog.service', tmr_txt)

    @unittest.skipUnless(IS_REPO, 'repo-only sync/OTA wiring check')
    def test_02_sync_and_ota_include_files_and_enable_timer(self):
        sync_txt = (REPO_DIR / 'tools' / 'sync_device.py').read_text(encoding='utf-8')
        ota_ctl_txt = (DEV_DIR / 'system' / 'sbin' / 'thinksmart-ota-ctl').read_text(encoding='utf-8')
        self.assertIn('thinksmart-wifi-watchdog.timer', sync_txt)
        self.assertIn('thinksmart-wifi-watchdog.timer', ota_ctl_txt)

        if str(DEV_DIR / 'system' / 'bin') not in sys.path:
            sys.path.insert(0, str(DEV_DIR / 'system' / 'bin'))
        import thinksmart_ota as ota
        for hw in ('cd-18781y', 'sd-x501f'):
            items = ota.collect_device_manifest(DEV_DIR, hardware_model=hw)
            remotes = {m['remote_path'] for m in items}
            for want in (
                '/etc/modprobe.d/99-thinksmart-regdom.conf',
                '/etc/NetworkManager/conf.d/zz-thinksmart-wifi-powersave-off.conf',
                '/etc/systemd/system/thinksmart-wifi-watchdog.service',
                '/etc/systemd/system/thinksmart-wifi-watchdog.timer',
                '/usr/local/sbin/thinksmart-wifi-watchdog',
            ):
                self.assertIn(want, remotes, f'{hw} missing {want}')


class WifiWatchdogBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.wd = _load_watchdog()
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.sys_net = self.root / 'net'
        self.stats = self.sys_net / 'wlan0' / 'statistics'
        self.stats.mkdir(parents=True)
        self.rx_file = self.stats / 'rx_bytes'
        self.rx_file.write_text('10000\n', encoding='utf-8')
        self.state_file = self.root / 'state.json'
        self.intercom = self.root / 'intercom-call-active'
        self.uxplay = self.root / 'uxplay-mirroring-active'
        self.uxplay_audio = self.root / 'uxplay-audio-active'
        self.net_lock = self.root / 'net-ctl.lock'
        self.ota_lock = self.root / 'ota.lock'
        self.proc_route = self.root / 'route'
        self.uuid = '11111111-2222-3333-4444-555555555555'

    def tearDown(self):
        self.td.cleanup()

    def _run_cycle(self, run_fn, *, which_fn=lambda _: None, now=10000.0, proc_route=None):
        return self.wd.check_and_heal(
            iface='wlan0',
            run_fn=run_fn,
            which_fn=which_fn,
            sleep_fn=lambda _: None,
            now_fn=lambda: now,
            sys_net_dir=self.sys_net,
            proc_route_file=proc_route if proc_route is not None else self.proc_route,
            state_file=self.state_file,
            intercom_flag=self.intercom,
            uxplay_flag=self.uxplay,
            uxplay_audio_flag=self.uxplay_audio,
            net_ctl_lock=self.net_lock,
            ota_lock=self.ota_lock,
        )

    def test_01_healthy_ping_fast_path(self):
        calls = []

        def fake_run(cmd, timeout=10.0):
            calls.append(cmd)
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'connection.uuid']:
                return 0, f'connection.uuid:{self.uuid}\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1 proto dhcp\n', ''
            if cmd[0] == 'ping':
                return 0, '', ''
            raise AssertionError(f'Unexpected cmd: {cmd}')

        act, detail = self._run_cycle(fake_run)
        self.assertEqual((act, detail), ('ok', 'ping'))
        self.assertEqual(sum(1 for c in calls if c[0] == 'ping'), 1)

    def test_02_disconnected_never_hijacks_manual_disconnect(self):
        calls = []

        def fake_run(cmd, timeout=10.0):
            calls.append(cmd)
            return 0, 'wlan0:disconnected\n', ''

        act, detail = self._run_cycle(fake_run)
        self.assertEqual(act, 'skip')
        self.assertIn('not_connected', detail)
        self.assertEqual(len(calls), 1)

    def test_03_icmp_blocked_saved_by_rx_traffic_growth(self):
        calls = []

        def fake_run(cmd, timeout=10.0):
            calls.append(cmd)
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'connection.uuid']:
                return 0, f'connection.uuid:{self.uuid}\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                # Traffic keeps arriving while router drops ICMP
                self.rx_file.write_text('15000\n', encoding='utf-8')
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 lladdr aa:bb:cc:dd:ee:ff STALE\n', ''
            raise AssertionError(f'Should never disconnect healthy link: {cmd}')

        act, detail = self._run_cycle(fake_run)
        self.assertEqual(act, 'ok')
        self.assertTrue(detail.startswith('rx_active:'))
        self.assertFalse(any(c[:3] == ['nmcli', 'con', 'down'] for c in calls))

    def test_04_arping_and_neigh_reachable_prevent_disconnect(self):
        def base_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'connection.uuid']:
                return 0, f'connection.uuid:{self.uuid}\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[0] == 'arping':
                return 0, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n', ''
            raise AssertionError(cmd)

        self.assertEqual(self._run_cycle(base_run, which_fn=lambda x: '/usr/bin/arping' if x == 'arping' else None), ('ok', 'arping'))
        self.assertEqual(self._run_cycle(base_run, which_fn=lambda _: None), ('ok', 'neigh_reachable'))

    def test_05_zombie_link_heals_and_respects_cooldown(self):
        state = {'connected': True, 'uuid': self.uuid}
        healed_cmds = []

        def fake_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, ('wlan0:connected\n' if state['connected'] else 'wlan0:disconnected\n'), ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, (f"{state['uuid']}:802-11-wireless:wlan0\n" if state['connected'] else ''), ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'connection.uuid']:
                return 0, f"connection.uuid:{state['uuid']}\n", ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 FAILED\n', ''
            if cmd[:3] == ['nmcli', 'con', 'down']:
                healed_cmds.append(cmd)
                state['connected'] = False
                return 0, '', ''
            if cmd[:4] == ['nmcli', '--wait', '20', 'con']:
                healed_cmds.append(cmd)
                state['connected'] = True
                return 0, '', ''
            raise AssertionError(cmd)

        act1, detail1 = self._run_cycle(fake_run, now=10000.0)
        self.assertEqual((act1, detail1), ('healed', self.uuid))
        self.assertEqual(len(healed_cmds), 2)

        # Within 300s cooldown -> must NOT flap again
        act2, _ = self._run_cycle(fake_run, now=10120.0)
        self.assertEqual(act2, 'cooldown')
        self.assertEqual(len(healed_cmds), 2)

        # After cooldown expires -> allowed to heal again
        act3, _ = self._run_cycle(fake_run, now=10350.0)
        self.assertEqual(act3, 'healed')
        self.assertEqual(len(healed_cmds), 4)

    def test_06_defers_during_intercom_call_or_airplay(self):
        def dead_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'connection.uuid']:
                return 0, f'connection.uuid:{self.uuid}\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 STALE\n', ''
            raise AssertionError(cmd)

        self.intercom.write_text('1', encoding='utf-8')
        self.assertEqual(self._run_cycle(dead_run), ('defer', 'intercom_call_active'))
        self.intercom.unlink()

        self.uxplay.write_text('1', encoding='utf-8')
        self.assertEqual(self._run_cycle(dead_run), ('defer', 'airplay_mirroring_active'))

    def test_07_pending_recovery_retries_only_after_own_failed_up(self):
        state = {'connected': True, 'up_attempts': 0}

        def flaky_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, ('wlan0:connected\n' if state['connected'] else 'wlan0:disconnected\n'), ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, (f'{self.uuid}:802-11-wireless:wlan0\n' if state['connected'] else ''), ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'connection.uuid']:
                return 0, f'connection.uuid:{self.uuid}\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 FAILED\n', ''
            if cmd[:3] == ['nmcli', 'con', 'down']:
                state['connected'] = False
                return 0, '', ''
            if cmd[:4] == ['nmcli', '--wait', '20', 'con']:
                state['up_attempts'] += 1
                if state['up_attempts'] == 1:
                    return 4, '', 'transient fail'
                state['connected'] = True
                return 0, '', ''
            raise AssertionError(cmd)

        # First cycle: con down succeeds, con up fails transiently -> records pending_uuid
        self.assertEqual(self._run_cycle(flaky_run, now=20000.0), ('heal_up_failed', self.uuid))
        self.assertFalse(state['connected'])
        # Next tick 90s later: retries con up for our own pending_uuid and recovers!
        self.assertEqual(self._run_cycle(flaky_run, now=20090.0), ('recovered_pending', self.uuid))
        self.assertTrue(state['connected'])
        # If later disconnected manually (pending_uuid cleared), does NOT hijack disconnect
        state['connected'] = False
        self.assertEqual(self._run_cycle(flaky_run, now=20180.0), ('skip', 'not_connected:disconnected'))

    def test_08_proc_route_fast_path_numeric_ping_and_guards(self):
        # 192.168.50.1 in little-endian hex = 0132A8C0
        import socket, struct
        gw_hex = f'{struct.unpack("=I", socket.inet_aton("192.168.50.1"))[0]:08X}'
        self.proc_route.write_text(
            f'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n'
            f'wlan0\t00000000\t{gw_hex}\t0003\t0\t0\t600\t00000000\n',
            encoding='utf-8',
        )
        calls = []

        def fast_run(cmd, timeout=10.0):
            calls.append(cmd)
            if cmd[0] == 'ping':
                return 0, '', ''
            raise AssertionError(f'Fast path must not invoke nmcli/ip: {cmd}')

        self.assertEqual(self._run_cycle(fast_run), ('ok', 'ping'))
        self.assertEqual(len(calls), 1)
        self.assertIn('-n', calls[0])

        # AirPlay audio flag defers healing
        self.proc_route.unlink()
        self.uxplay_audio.write_text('1', encoding='utf-8')

        def dead_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 FAILED\n', ''
            raise AssertionError(cmd)

        self.assertEqual(self._run_cycle(dead_run), ('defer', 'airplay_audio_active'))
        self.uxplay_audio.unlink()

        # AP / hotspot mode must never be bounced
        def ap_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:ap\nipv4.method:shared\n', ''
            raise AssertionError(cmd)

        self.assertEqual(self._run_cycle(ap_run), ('skip', 'non_client_wifi_mode'))

        # NUD DELAY -> waits and sees REACHABLE -> no disconnect
        neigh_calls = {'n': 0}

        def delay_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, 'wlan0:connected\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, f'{self.uuid}:802-11-wireless:wlan0\n', ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                neigh_calls['n'] += 1
                return 0, ('192.168.50.1 lladdr aa:bb:cc:dd:ee:ff DELAY\n' if neigh_calls['n'] == 1 else '192.168.50.1 lladdr aa:bb:cc:dd:ee:ff REACHABLE\n'), ''
            raise AssertionError(cmd)

        self.assertEqual(self._run_cycle(delay_run), ('ok', 'neigh_reachable'))
        self.assertEqual(neigh_calls['n'], 2)

    def test_09_round2_metric_fail_closed_backoff_and_transition_preserve(self):
        import socket, struct
        # Lowest metric default route wins
        gw_hi = f'{struct.unpack("=I", socket.inet_aton("192.168.1.1"))[0]:08X}'
        gw_lo = f'{struct.unpack("=I", socket.inet_aton("192.168.50.1"))[0]:08X}'
        self.proc_route.write_text(
            f'Iface\tDestination\tGateway\tFlags\tRefCnt\tUse\tMetric\tMask\n'
            f'wlan0\t00000000\t{gw_hi}\t0003\t0\t0\t700\t00000000\n'
            f'wlan0\t00000000\t{gw_lo}\t0003\t0\t0\t600\t00000000\n',
            encoding='utf-8',
        )
        self.assertEqual(self.wd.read_proc_gateway('wlan0', self.proc_route), '192.168.50.1')
        self.proc_route.unlink()

        # is_client_wifi_profile fails closed on nmcli error
        self.assertFalse(self.wd.is_client_wifi_profile(self.uuid, run_fn=lambda cmd, timeout=6.0: (1, '', 'timeout')))

        # NM autoconnect ('connecting') during heal preserves pending_uuid instead of wiping it
        st_box = {'post': 'connecting (prepare)'}

        def connecting_run(cmd, timeout=10.0):
            if cmd[:4] == ['nmcli', '-t', '-f', 'DEVICE,STATE']:
                return 0, f"wlan0:{st_box['cur']}\n", ''
            if cmd[:4] == ['nmcli', '-t', '-f', 'UUID,TYPE,DEVICE']:
                return 0, (f'{self.uuid}:802-11-wireless:wlan0\n' if st_box['cur'] == 'connected' else ''), ''
            if cmd[:4] == ['nmcli', '-t', '-f', '802-11-wireless.mode,ipv4.method']:
                return 0, '802-11-wireless.mode:infrastructure\nipv4.method:auto\n', ''
            if cmd[:3] == ['ip', '-4', 'route']:
                return 0, 'default via 192.168.50.1\n', ''
            if cmd[0] == 'ping':
                return 1, '', ''
            if cmd[:3] == ['ip', '-4', 'neigh']:
                return 0, '192.168.50.1 FAILED\n', ''
            if cmd[:3] == ['nmcli', 'con', 'down']:
                st_box['cur'] = st_box['post']
                return 0, '', ''
            raise AssertionError(cmd)

        st_box['cur'] = 'connected'
        act, _ = self._run_cycle(connecting_run, now=30000.0)
        self.assertEqual(act, 'heal_in_progress')
        _, p_uuid, _, _, _ = self.wd._load_state(self.state_file, 30005.0)
        self.assertEqual(p_uuid, self.uuid)

        # Expired pending_uuid clears itself and stops retrying
        self.wd._save_state(self.state_file, [], pending_uuid=self.uuid, pending_at=1000.0, pending_tries=1, pending_next_at=1090.0)
        st_box['cur'] = 'disconnected'
        self.assertEqual(self._run_cycle(connecting_run, now=3500.0), ('skip', 'pending_expired'))
        _, p_after, _, _, _ = self.wd._load_state(self.state_file, 3505.0)
        self.assertEqual(p_after, '')


if __name__ == '__main__':
    unittest.main()

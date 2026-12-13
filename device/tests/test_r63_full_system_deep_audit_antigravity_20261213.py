#!/usr/bin/env python3
"""Regression suite r63: full-system deep audit fixes & resource optimizations (2026-12-13)."""
from __future__ import annotations

import ast
import asyncio
import datetime as dt
import importlib.machinery
import importlib.util
import inspect
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

_CAND_DEV = Path(__file__).resolve().parent.parent
REPO_DEV = _CAND_DEV if (_CAND_DEV / 'home' / 'thinksmart-home.py').exists() else Path('/nonexistent')
IS_DEVICE = Path('/usr/local/bin/thinksmart-home.py').exists() and not REPO_DEV.exists()


def _resolve(device_path: str, repo_rel: str) -> Path:
    dp = Path(device_path)
    rp = REPO_DEV / repo_rel
    if IS_DEVICE:
        return dp
    return rp if rp.exists() else dp


SYS_BIN = _resolve('/usr/local/bin', 'system/bin')
INTERCOM_PY = _resolve('/usr/local/bin/thinksmart-intercom.py', 'intercom/thinksmart-intercom.py')
ADMIN_PY = _resolve('/usr/local/bin/thinksmart-admin.py', 'admin/thinksmart-admin.py')
NET_CTL_PY = _resolve('/usr/local/sbin/thinksmart-net-ctl', 'system/sbin/thinksmart-net-ctl')
STORAGE_MAINT_PY = _resolve('/usr/local/sbin/thinksmart-storage-maint', 'system/sbin/thinksmart-storage-maint')
FAILOVER_KEYS_PY = _resolve('/usr/local/sbin/thinksmart-set-failover-keys', 'system/sbin/thinksmart-set-failover-keys')
OTA_CTL_PY = _resolve('/usr/local/sbin/thinksmart-ota-ctl', 'system/sbin/thinksmart-ota-ctl')
PLUGIN_CTL_PY = _resolve('/usr/local/sbin/thinksmart-plugin-ctl', 'system/sbin/thinksmart-plugin-ctl')
OOM_PROTECT_PY = _resolve('/usr/local/sbin/thinksmart-oom-protect', 'system/sbin/thinksmart-oom-protect')
AIRPLAY_PY = _resolve('/usr/local/bin/thinksmart-airplay.py', 'system/bin/thinksmart-airplay.py')
WAKE_DAEMON_PY = _resolve('/usr/local/bin/screen-wake-daemon.py', 'system/bin/screen-wake-daemon.py')
BLANKER_PY = _resolve('/usr/local/bin/idle-blanker.py', 'kiosk/idle-blanker.py')
KIOSK_PY = _resolve('/usr/local/bin/thinksmart-kiosk.py', 'kiosk/thinksmart-kiosk.py')
KEYBOARD_JS = _resolve('/usr/local/share/thinksmart-kiosk/keyboard.js', 'kiosk/web/keyboard.js')
OVERLAY_JS = _resolve('/usr/local/share/thinksmart-monitor/home_overlay.js', 'monitor/web/home_overlay.js')
MONITOR_PY = _resolve('/usr/local/bin/thinksmart-monitor.py', 'monitor/thinksmart-monitor.py')
HOME_PY = _resolve('/usr/local/bin/thinksmart-home.py', 'home/thinksmart-home.py')
STUDY_TOOLS_JS = _resolve('/usr/local/share/thinksmart-home/study_tools.js', 'home/web/study_tools.js')
HOME_HTML = _resolve('/usr/local/share/thinksmart-home/index.html', 'home/web/index.html')
TUTOR_PY = _resolve('/usr/local/bin/thinksmart-tutor.py', 'tutor/thinksmart-tutor.py')
SYSTEMD_SYS = _resolve('/etc/systemd/system', 'configs/systemd-system')
CLIENT_ROOT = Path('/opt/thinksmart/client/1.0.0-self') if IS_DEVICE else (REPO_DEV / 'xiaozhi-client')
HUB_SERVER = Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server') if IS_DEVICE else (REPO_DEV / 'xiaozhi-hub' / 'main' / 'xiaozhi-server')


def _load_mod(name: str, path: Path, extra_paths: list[str] | None = None):
    for p in reversed(extra_paths or []):
        if p and p not in sys.path:
            sys.path.insert(0, p)
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader, origin=str(path))
    assert spec and spec.loader
    spec.has_location = True
    mod = importlib.util.module_from_spec(spec)
    mod.__file__ = str(path)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _has_module(mod_name: str) -> bool:
    try:
        __import__(mod_name)
        return True
    except ImportError:
        return False


class _MultiHdrs(dict):
    """Minimal CIMultiDict-like header stub supporting .getall() and .get()."""

    def __init__(self, pairs: list[tuple[str, str]]):
        super().__init__()
        self._pairs = [(k.lower(), v) for k, v in pairs]
        for k, v in self._pairs:
            if k not in self:
                self[k] = v

    def get(self, key: str, default=None):
        kl = key.lower()
        for k, v in self._pairs:
            if k == kl:
                return v
        return default

    def getall(self, key: str, default=None):
        kl = key.lower()
        vals = [v for k, v in self._pairs if k == kl]
        if vals:
            return vals
        return [] if default is None else default


class TestR63FullSystemAudit(unittest.TestCase):
    def test_01_intercom_vpn_headers_fail_closed_wan_and_rot_fds(self):
        if not _has_module('aiohttp'):
            self.skipTest('aiohttp not installed in this python env')
        import ipaddress
        ic = _load_mod('_r63_intercom', INTERCOM_PY, [str(SYS_BIN)])

        base_hdrs = [
            ('X-Forwarded-Proto', 'https'),
            ('Host', '38.114.91.197:18443'),
        ]
        vpn_nets = (ipaddress.ip_network('10.8.0.0/24'),)
        with mock.patch.object(ic, '_load_vpn_tunnel_nets', return_value=vpn_nets):
            # Duplicate X-Real-IP and spoofed rightmost XFF must be rejected
            self.assertFalse(ic._headers_match_trusted_vpn(_MultiHdrs(base_hdrs + [('X-Real-IP', '10.8.0.5'), ('X-Real-IP', '10.8.0.6')]), '127.0.0.1'))
            self.assertFalse(ic._headers_match_trusted_vpn(_MultiHdrs(base_hdrs + [('X-Real-IP', '10.8.0.5'), ('X-Forwarded-For', '10.8.0.5, 192.168.1.10')]), '127.0.0.1'))
            self.assertTrue(ic._headers_match_trusted_vpn(_MultiHdrs(base_hdrs + [('X-Real-IP', '10.8.0.5'), ('X-Forwarded-For', '10.8.0.5')]), '127.0.0.1'))

        # Fail-closed WAN classification even for LAN peer when public forwarded IP is present
        self.assertFalse(ic._host_is_wan(_MultiHdrs([('Host', '192.168.1.20:18091'), ('X-Forwarded-For', '192.168.1.99')]), '192.168.1.50'))
        self.assertTrue(ic._host_is_wan(_MultiHdrs([('Host', '192.168.1.20:18091'), ('X-Forwarded-For', '8.8.8.8')]), '192.168.1.50'))
        self.assertTrue(ic._host_is_wan(_MultiHdrs([('Host', '192.168.1.20:18091'), ('X-Real-IP', '1.1.1.1')]), '192.168.1.50'))
        self.assertTrue(ic._host_is_wan(_MultiHdrs([('Host', '192.168.1.20:18091'), ('Forwarded', 'for=8.8.4.4')]), '192.168.1.50'))
        self.assertTrue(ic._host_is_wan(_MultiHdrs([('Host', '192.168.1.20:18091'), ('CF-Connecting-IP', '9.9.9.9')]), '192.168.1.50'))

        ic_src = INTERCOM_PY.read_text(encoding='utf-8')
        self.assertIn('srv._accel_rot_fds = None', ic_src)
        self.assertNotIn("if not host_is_lan and", ic_src)

    def test_02_admin_lan_detect_vpn_cleanup_auth_and_routes(self):
        if not _has_module('aiohttp'):
            self.skipTest('aiohttp not installed in this python env')
        import ipaddress
        adm = _load_mod('_r63_admin', ADMIN_PY, [str(SYS_BIN)])

        def _req(pairs: list[tuple[str, str]], peer: str = '127.0.0.1'):
            r = types.SimpleNamespace()
            r.headers = _MultiHdrs([
                ('X-TS-Peer', peer),
                ('X-Forwarded-Proto', 'https'),
                ('Host', '38.114.91.197:18443'),
            ] + pairs)
            r.remote = peer
            r.scheme = 'https'
            r.host = '38.114.91.197:18443'
            r.transport = types.SimpleNamespace(get_extra_info=lambda k: (peer, 12345) if k == 'peername' else None)
            return r

        vpn_nets = (ipaddress.ip_network('10.8.0.0/24'),)
        with mock.patch.object(adm, '_vpn_tunnel_nets', return_value=vpn_nets):
            # Multi-header VPN spoofing rejected
            self.assertFalse(adm.is_vpn_tunnel(_req([('X-Real-IP', '10.8.0.5'), ('X-Real-IP', '10.8.0.6')])))
            self.assertFalse(adm.is_vpn_tunnel(_req([('X-Real-IP', '10.8.0.5'), ('X-Forwarded-For', '10.8.0.5, 192.168.1.10')])))
            self.assertTrue(adm.is_vpn_tunnel(_req([('X-Real-IP', '10.8.0.5'), ('X-Forwarded-For', '10.8.0.5')])))

        # LAN URL detector filters virtual/TUN/CGNAT/benchmark IPs and picks physical iface
        fake_ip_out = (
            '2: tun0@if3 inet 198.18.0.1/15 scope global tun0\n'
            '3: clash0 inet 100.64.0.2/10 scope global clash0\n'
            '4: wg0 inet 192.168.99.5/24 scope global wg0\n'
            '5: wlan0@if1 inet 192.168.50.88/24 scope global dynamic wlan0\n'
        )
        adm._lan_admin_url_cache = None
        with mock.patch.object(adm.subprocess, 'check_output', return_value=fake_ip_out):
            url = adm._detect_lan_admin_url()
        self.assertIn('192.168.50.88:18091/admin/', url)

        # auth_initialized sentinel prevents reseeding default admin/admin
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            init_p = tdp / '.auth_initialized'
            init_p.write_text('1', encoding='utf-8')
            admin_stub = types.SimpleNamespace(auth=adm.Auth(tdp))
            with mock.patch.object(adm, 'STATE_DIR', tdp):
                self.assertFalse(adm._ensure_production_default_auth(admin_stub))
            self.assertFalse((tdp / 'auth.json').exists())
            init_p.unlink()
            with mock.patch.object(adm, 'STATE_DIR', tdp):
                self.assertTrue(adm._ensure_production_default_auth(admin_stub))
            self.assertTrue((tdp / 'auth.json').exists())

        # Non-recursive cleanup_partials leaves subdirectories untouched
        with tempfile.TemporaryDirectory() as td:
            inc = Path(td) / adm.INCOMING_DIR
            inc.mkdir()
            sub = inc / 'nested'
            sub.mkdir()
            old_part = inc / '.upload-stale.part'
            old_part.write_text('x', encoding='utf-8')
            nested_part = sub / '.upload-keep.part'
            nested_part.write_text('y', encoding='utf-8')
            old_t = time.time() - 7200
            os.utime(old_part, (old_t, old_t))
            os.utime(nested_part, (old_t, old_t))
            with mock.patch.object(adm, 'root_base', side_effect=lambda k: Path(td) if k == 'local' else None), \
                    mock.patch.object(adm, 'root_writable', return_value=True):
                adm.cleanup_partials()
            self.assertFalse(old_part.exists())
            self.assertTrue(nested_part.exists())

        adm_src = ADMIN_PY.read_text(encoding='utf-8')
        self.assertIn('thinksmart-tutor.service', adm_src)
        self.assertIn('hotwords-', adm_src)
        self.assertIn("CLIENT_API + '/api/settings'", adm_src)

    def test_03_sbin_privilege_boundaries_ota_404_plugin_and_oom(self):
        net_ctl = _load_mod('_r63_net_ctl', NET_CTL_PY, [str(SYS_BIN)])
        stor_maint = _load_mod('_r63_stor_maint', STORAGE_MAINT_PY, [str(SYS_BIN)])
        fo_keys = _load_mod('_r63_fo_keys', FAILOVER_KEYS_PY, [str(SYS_BIN)])
        ota_ctl = _load_mod('_r63_ota_ctl', OTA_CTL_PY, [str(SYS_BIN)])
        plg_ctl = _load_mod('_r63_plg_ctl', PLUGIN_CTL_PY, [str(SYS_BIN)])
        oom_prot = _load_mod('_r63_oom_prot', OOM_PROTECT_PY, [str(SYS_BIN)])

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            fake_home = base / 'ubuntu'
            fake_home.mkdir()
            evil_dir = base / 'evil'
            evil_dir.mkdir()
            link_sub = fake_home / '.config'
            os.symlink(str(evil_dir), str(link_sub))
            target = link_sub / 'proxy.json'
            with mock.patch.object(net_ctl, '_ubuntu_home_anchor', return_value=str(fake_home)):
                with self.assertRaises(RuntimeError):
                    net_ctl._open_verified_parent_dfd(target, create=False)

            with mock.patch.object(stor_maint.os, 'geteuid', return_value=0):
                self.assertFalse(stor_maint._safe_user_path_for_root(link_sub))
                sub_parent = base / 'parent_u'
                sub_parent.mkdir()
                safe_child = sub_parent / 'child_u'
                safe_child.mkdir()
                root_dir = base / 'rootdir'
                root_dir.mkdir()
                st_user = types.SimpleNamespace(st_mode=0o040755, st_uid=1000)
                with mock.patch.object(Path, 'lstat', return_value=st_user):
                    self.assertTrue(stor_maint._safe_user_path_for_root(safe_child))
                st_root = types.SimpleNamespace(st_mode=0o040755, st_uid=0)
                with mock.patch.object(Path, 'lstat', return_value=st_root):
                    self.assertFalse(stor_maint._safe_user_path_for_root(root_dir))

        # fail-over keys: no redirect opener + explicit api_key required when url_changed
        fo_src = FAILOVER_KEYS_PY.read_text(encoding='utf-8')
        self.assertIn('_NoRedirectHandler', fo_src)
        self.assertIn('eff_key = in_ds_key if (in_ds_key or url_changed) else', fo_src)
        self.assertIsNotNone(getattr(fo_keys, '_NoRedirectHandler', None))

        # ota-ctl: proxy 404 falls back to direct, then raises trailing 404 HTTPError
        import urllib.error
        class _Fail404Opener:
            calls = 0
            def open(self, *_a, **_kw):
                _Fail404Opener.calls += 1
                raise urllib.error.HTTPError('https://api.github.com/repos/x/y/releases/latest', 404, 'Not Found', {}, None)

        with mock.patch.object(ota_ctl, '_active_wifi_http_proxy', return_value=''), \
                mock.patch.object(ota_ctl, '_local_proxy_reachable', return_value=True), \
                mock.patch.object(ota_ctl.urllib.request, 'build_opener', return_value=_Fail404Opener()):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                ota_ctl._download_bytes(
                    'https://api.github.com/repos/fubin0478/thinksmart-view/releases/latest',
                    {'use_local_proxy': True},
                    max_bytes=4096,
                )
            self.assertEqual(ctx.exception.code, 404)
            self.assertEqual(_Fail404Opener.calls, 2)

        ota_src = OTA_CTL_PY.read_text(encoding='utf-8')
        self.assertIn('recover-post', ota_src)
        self.assertIn('daemon-reload', ota_src)

        # systemd unit ordering
        sec_svc = (SYSTEMD_SYS / 'thinksmart-admin-secret.service').read_text(encoding='utf-8')
        self.assertIn('local-fs.target', sec_svc)
        self.assertIn('thinksmart-admin.socket', sec_svc)
        ota_auto_svc = (SYSTEMD_SYS / 'thinksmart-ota-auto.service').read_text(encoding='utf-8')
        self.assertIn('recover-post auto', ota_auto_svc)

        # plugin-ctl: static/indirect not treated as enabled
        snap_static = {'thinksmart-tutor.service': {'ActiveState': 'inactive', 'UnitFileState': 'static', 'MainPID': '0'}}
        with mock.patch.object(plg_ctl, '_no_systemctl', return_value=False):
            active, enabled, _ = plg_ctl._query_unit_live('user', ('thinksmart-tutor.service',), snapshot=snap_static)
            self.assertFalse(active)
            self.assertFalse(enabled)
            snap_en = {'thinksmart-tutor.service': {'ActiveState': 'inactive', 'UnitFileState': 'enabled-runtime', 'MainPID': '0'}}
            _, enabled2, _ = plg_ctl._query_unit_live('user', ('thinksmart-tutor.service',), snapshot=snap_en)
            self.assertTrue(enabled2)

        # oom-protect: uid 1000 systemd --user gets -500
        self.assertEqual(oom_prot.classify_oom_score_adj('systemd', '/lib/systemd/systemd --user', uid=1000), -500)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            p1 = p / '101'
            p1.mkdir()
            (p1 / 'comm').write_text('systemd\n', encoding='utf-8')
            (p1 / 'status').write_text('Uid:\t1000\t1000\t1000\t1000\n', encoding='utf-8')
            (p1 / 'cmdline').write_bytes(b'/lib/systemd/systemd\x00--user\x00')
            (p1 / 'oom_score_adj').write_text('0\n', encoding='utf-8')
            res_oom = oom_prot.enforce_oom_scores(proc_root=p)
            self.assertGreaterEqual(res_oom['adjusted'], 1)
            self.assertEqual(res_oom['errors'], 0)
            self.assertEqual((p1 / 'oom_score_adj').read_text(encoding='utf-8').strip(), '-500')

    def test_04_client_alarms_ntp_guard_and_net_ctl_gen(self):
        net_src = (CLIENT_ROOT / 'thinksmart_client' / 'net_ctl.py').read_text(encoding='utf-8')
        app_js = (CLIENT_ROOT / 'web' / 'v2' / 'app.js').read_text(encoding='utf-8')
        app_py = (CLIENT_ROOT / 'thinksmart_client' / 'app.py').read_text(encoding='utf-8')
        self.assertIn('_WIFI_OP_GEN', net_src)
        self.assertIn('_bump_wifi_op_gen', net_src)
        self.assertIn('wifiDns.seq', app_js)
        self.assertIn('wifiProxy.seq', app_js)
        self.assertIn('recompute_for_timezone', app_py)

        if not (_has_module('numpy') and _has_module('sounddevice')):
            self.skipTest('client numpy/sounddevice not installed in this python env')
        if str(CLIENT_ROOT) not in sys.path:
            sys.path.insert(0, str(CLIENT_ROOT))
        import importlib
        alarms_mod = importlib.import_module('thinksmart_client.alarms')
        with tempfile.TemporaryDirectory() as td:
            synced = [False]
            tz_box = [ZoneInfo('Asia/Shanghai')]
            al = alarms_mod.Alarms(Path(td))
            with mock.patch.object(alarms_mod, 'clock_synced', side_effect=lambda: synced[0]), \
                    mock.patch.object(alarms_mod, '_local_tz', side_effect=lambda: tz_box[0]):
                a = al.create('alarm', label='早起', repeat='daily', time='07:00')
                a_id = a['id']
                a['label'] = 'mutated-outside'
                self.assertEqual(al.get(a_id)['label'], '早起')
                tz_box[0] = ZoneInfo('America/Toronto')
                self.assertFalse(al.recompute_for_timezone(force=False))
                self.assertTrue(al.recompute_for_timezone(force=True))
                tz_box[0] = ZoneInfo('Europe/London')
                synced[0] = True
                self.assertTrue(al.recompute_for_timezone(force=False))

            # Concurrent lock stress test
            errs: list[Exception] = []
            def _worker():
                try:
                    for _j in range(15):
                        al.active()
                        al.due_times()
                        al.missed_snapshot()
                        al.counts()
                        al.scheduled_alarms()
                except Exception as exc:
                    errs.append(exc)
            ts = [threading.Thread(target=_worker) for _ in range(6)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(timeout=5.0)
            self.assertEqual(errs, [])

    def test_05_hub_fast_time_router_and_turn_gen(self):
        if not HUB_SERVER.exists():
            self.skipTest('xiaozhi-hub not present')
        for rel, tok in (
            ('core/agent/llm_router.py', 'defer_retire'),
            ('core/agent/call_names.py', 'gen: int | None = None'),
            ('core/agent/clear_command.py', 'post_clear_gen > pre_clear_gen + 1'),
            ('core/handle/sendAudioHandle.py', 'hub_route'),
            ('plugins_func/functions/get_news_from_newsnow.py', '_MD_TLS'),
        ):
            self.assertIn(tok, (HUB_SERVER / rel).read_text(encoding='utf-8'))

        ft_py = HUB_SERVER / 'core' / 'agent' / 'fast_time.py'
        ft = _load_mod('_r63_fast_time', ft_py, [str(HUB_SERVER)])
        data_la = {
            'ok': True,
            'city': 'Los Angeles',
            'tz': 'America/Los_Angeles',
            'updated': time.time(),
            'now': {'temp': '18', 'text': '晴', 'wind_dir': '西风', 'wind_scale': '2'},
            'daily': [
                {'date': '2026-12-12', 'tempMax': '22', 'tempMin': '10', 'max': '22', 'min': '10', 'tmax': '22', 'tmin': '10'},
                {'date': '2026-12-13', 'tempMax': '9', 'tempMin': '1', 'max': '9', 'min': '1', 'tmax': '9', 'tmin': '1'},
            ],
        }
        cur_sh = dt.datetime(2026, 12, 13, 2, 30, tzinfo=ZoneInfo('Asia/Shanghai'))

        async def _fake_fetch(*_a, **_kw):
            return data_la

        with mock.patch.object(ft, '_fetch_json', side_effect=_fake_fetch):
            reply = asyncio.run(ft._resolve_weather_reply('weather_high', cur_sh))
        self.assertIsNotNone(reply)
        self.assertIn('Los Angeles', reply)
        self.assertIn('22', reply)

    def test_06_airplay_wake_daemon_blanker_and_overlay(self):
        # 1) AirPlay owner-thread stdout close guard
        ap_mod = _load_mod('_r63_airplay', AIRPLAY_PY, [str(SYS_BIN)])
        closed = [0]
        class _FakeOut:
            def close(self):
                closed[0] += 1
        fake_proc = types.SimpleNamespace(
            stdout=_FakeOut(), poll=lambda: None, pid=999999,
            terminate=lambda: None, kill=lambda: None, wait=lambda timeout=None: 0,
        )
        ap_mod._stdout_owner_tid[id(fake_proc)] = threading.get_ident() + 123456
        ap_mod.stop_proc(fake_proc)
        self.assertEqual(closed[0], 0)
        ap_mod._stdout_owner_tid[id(fake_proc)] = threading.get_ident()
        ap_mod.stop_proc(fake_proc)
        self.assertEqual(closed[0], 1)
        ap_mod._stdout_owner_tid.pop(id(fake_proc), None)

        # 2) screen-wake-daemon: 24-byte BTN_TOUCH down-only decoder & sunrise skip
        wd_mod = _load_mod('_r63_wake_daemon', WAKE_DAEMON_PY, [str(SYS_BIN)])
        ev_fmt = struct.Struct('qqHHi')
        rel_pkt = ev_fmt.pack(1, 0, 1, 330, 0) + ev_fmt.pack(1, 1, 0, 0, 0)
        pressed, rem = wd_mod._extract_touch_down(rel_pkt)
        self.assertFalse(pressed)
        self.assertEqual(rem, b'')

        down_pkt = ev_fmt.pack(1, 2, 1, 330, 1)
        p1, carry = wd_mod._extract_touch_down(down_pkt[:10])
        self.assertFalse(p1)
        p2, rem2 = wd_mod._extract_touch_down(down_pkt[10:], carry)
        self.assertTrue(p2)
        self.assertEqual(rem2, b'')
        self.assertGreaterEqual(wd_mod.OFF_TOUCH_GRACE_SECONDS, 0.7)

        with tempfile.TemporaryDirectory() as td:
            sr_p = Path(td) / 'sunrise.json'
            now_w = time.time()
            sr_p.write_text(f'{{"start": {now_w - 10}, "ramp": 300, "hold": 60}}', encoding='utf-8')
            old_lw = wd_mod.last_wake
            wd_mod.last_wake = None
            try:
                with mock.patch.object(wd_mod, 'SUNRISE_PATH', sr_p), \
                        mock.patch.object(wd_mod, 'HINT_PATH', Path(td) / 'hint.json'), \
                        mock.patch.object(wd_mod, 'screen_is_off', return_value=True), \
                        mock.patch.object(wd_mod, 'write_brightness') as wb_m, \
                        mock.patch.object(wd_mod, 'resume_webkit_if_idle') as rk_m:
                    ok = wd_mod.wake_display('touch')
                self.assertTrue(ok)
                wb_m.assert_not_called()
                rk_m.assert_called_once()
            finally:
                wd_mod.last_wake = old_lw

        # 3) idle-blanker & home_overlay source invariants
        bl_src = BLANKER_PY.read_text(encoding='utf-8')
        self.assertIn('physical_blank', bl_src)
        self.assertIn('if not physical_blank:', bl_src)
        self.assertIn('and not saver_is_preview', bl_src)

        ov_src = OVERLAY_JS.read_text(encoding='utf-8')
        self.assertIn('syncSubVis(matchedSub, !saverShown, true);', ov_src)
        self.assertIn('__tsIsBlankPhase', ov_src)
        self.assertIn('svPrevPhase', ov_src)
        self.assertIn('triggerOrientPoll', ov_src)

    def test_07_home_dict_weather_study_kiosk_and_monitor(self):
        # 1) Monitor compute_billing_cycle midnight DST normalization
        if _has_module('aiohttp'):
            mon = _load_mod('_r63_monitor', MONITOR_PY, [str(SYS_BIN)])
            tz_hav = ZoneInfo('America/Havana')
            with mock.patch.object(mon, '_local_tz', return_value=tz_hav):
                s_dt, e_dt = mon.compute_billing_cycle(8, dt.datetime(2026, 3, 10, 12, 0, tzinfo=tz_hav))
            self.assertEqual(s_dt.date(), dt.date(2026, 3, 8))
            self.assertEqual((s_dt.hour, s_dt.minute), (1, 0))
            self.assertEqual(e_dt.date(), dt.date(2026, 4, 8))
            self.assertLess(s_dt.timestamp(), e_dt.timestamp())

            # 2) Home _carry_hourly with numeric epoch 'ts' & fallback + decoupled inflight tasks
            home = _load_mod('_r63_home', HOME_PY, [str(SYS_BIN)])
            base_ts = 1770000000
            old_ts_h = {
                'ok': True,
                'updated': base_ts,
                'hourly_at': base_ts,
                'hourly': [{'ts': base_ts + i * 3600, 'temp': str(10 + i)} for i in range(24)],
            }
            kept, src_t = home._carry_hourly(old_ts_h, base_ts + 5400)  # +1.5h: 1 item dropped cleanly
            self.assertEqual(src_t, base_ts)
            self.assertEqual(kept[0]['ts'], base_ts + 3600)

            old_legacy = {
                'ok': True,
                'updated': base_ts,
                'hourly': [{'fxTime': 'x', 'temp': str(i)} for i in range(24)],
            }
            kept_l, _ = home._carry_hourly(old_legacy, base_ts + 7200)
            self.assertEqual(len(kept_l), 22)

            home_src = HOME_PY.read_text(encoding='utf-8')
            self.assertIn('_launch_inflight', home_src)
            self.assertGreaterEqual(home_src.count('allow_redirects=False'), 10)
            self.assertIn("cur_phase == 'done' and prev_phase != 'done'", home_src)
            self.assertIn('next_0400', home_src)

        # 3) Kiosk, keyboard.js, study_tools.js & index.html
        kiosk_src = KIOSK_PY.read_text(encoding='utf-8')
        self.assertIn("['http://127.0.0.1:8092/*', 'http://localhost:8092/*']", kiosk_src)
        self.assertIn('thinksmart_tz.follow_system_timezone()', kiosk_src)

        kb_src = KEYBOARD_JS.read_text(encoding='utf-8')
        self.assertIn('const pySaved = [];', kb_src)
        self.assertIn('schedulePyRelease()', kb_src)
        self.assertIn('pyWarmTimer', kb_src)

        st_src = STUDY_TOOLS_JS.read_text(encoding='utf-8')
        wc_fn = st_src[st_src.index('  function wcLocalRef('):st_src.index('  function wcLocalRef(') + 360]
        self.assertIn('wcParts(nowReal, ltz)', wc_fn)
        self.assertIn('body.tl-open #wIcon *', HOME_HTML.read_text(encoding='utf-8'))

    def test_08_tutor_streaming_lan_disk_gc_and_builtin_cam(self):
        if not _has_module('aiohttp'):
            self.skipTest('aiohttp not installed in this python env')
        tut = _load_mod('_r63_tutor', TUTOR_PY, [str(SYS_BIN)])

        # 1) NDJSON recovery across bad prefix/quote & partial tail preservation
        mixed = '已知集合{A\n{"step": 1, "title": "first"}\n{"step": 2, "title": "partial'
        objs, rem = tut.extract_json_objects_from_buffer(mixed, eof=False)
        self.assertEqual(len(objs), 1)
        self.assertEqual(objs[0]['step'], 1)
        self.assertTrue(rem.startswith('{"step": 2'))

        objs_eof, rem_eof = tut.extract_json_objects_from_buffer(mixed, eof=True)
        self.assertEqual(len(objs_eof), 1)
        self.assertEqual(rem_eof, '')

        # 2) LAN IP detection excludes benchmark/CGNAT/TUN IPs & virtual UDP fallback
        ps_cls = tut.PhoneStudioManager
        self.assertEqual(ps_cls._usable_lan_ip('198.18.0.1'), '')
        self.assertEqual(ps_cls._usable_lan_ip('100.64.0.5'), '')
        self.assertEqual(ps_cls._usable_lan_ip('192.168.50.9'), '192.168.50.9')

        fake_ip_tun = types.SimpleNamespace(
            returncode=0,
            stdout='2: tun0@if1 inet 10.8.0.2/24 scope global tun0\n',
        )
        fake_sock = mock.MagicMock()
        fake_sock.getsockname.return_value = ('10.8.0.2', 12345)
        ps_cls._lan_url_cache = None
        with mock.patch.object(ps_cls, '_read_linux_iface_ipv4', return_value=('', False)), \
                mock.patch('subprocess.run', return_value=fake_ip_tun), \
                mock.patch('socket.socket', return_value=fake_sock):
            self.assertEqual(ps_cls._detect_lan_entry_url(), '')

        # 3) _tutor_busy guards recent incomplete sprints
        fake_eng = types.SimpleNamespace(
            bg_tasks=[],
            _inflight_reqs=0,
            _page_check_inflight=set(),
            recorder=types.SimpleNamespace(is_recording=False),
            camera=types.SimpleNamespace(_stream_proc=None),
            cowrite=None,
            dictation=None,
            last_active_mono=time.monotonic(),
            sprints={'sp1': {'items': [{'mid': '1'}, {'mid': '2'}], 'results': [{'idx': 1}], 'created_at': time.time()}},
            is_lesson_in_progress=lambda: False,
        )
        self.assertTrue(tut._tutor_busy(fake_eng))
        fake_eng.sprints['sp1']['results'].append({'idx': 2})
        self.assertFalse(tut._tutor_busy(fake_eng))

        tut_src = TUTOR_PY.read_text(encoding='utf-8')
        self.assertIn('len(run_stream_targets)', tut_src)
        self.assertIn('fallback_first_content_timeout', tut_src)
        self.assertIn('await asyncio.to_thread(eng._sweep_disk_storage)', tut_src)
        self.assertIn('ClientWSTimeout(ws_receive=2.5, ws_close=1.5)', tut_src)


if __name__ == '__main__':
    unittest.main(verbosity=2)

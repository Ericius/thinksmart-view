#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for Round-3 Deep Hardening, OOM-Inversion Fix & Async IO Offload (2026-12-06)."""
from __future__ import annotations

import asyncio
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / 'home' / 'thinksmart-home.py').is_file()
DEV_DIR = HERE.parent if IS_REPO else None

try:
    import aiohttp  # noqa: F401
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False

try:
    import yaml  # noqa: F401
    HAS_YAML = True
except ImportError:
    HAS_YAML = False


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and DEV_DIR is not None:
        p = DEV_DIR / repo_rel
        if p.exists():
            return p
    return pathlib.Path(installed)


def _load_mod(name: str, path: pathlib.Path, extra_dirs: tuple[pathlib.Path, ...] = ()):
    for d in (*extra_dirs, _resolve('/usr/local/bin', 'system/bin'), _resolve('/usr/local/bin', 'kiosk'), path.parent):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestRound3DeepHardening(unittest.TestCase):
    def test_01_systemd_oom_hierarchy_and_start_limit_resilience(self):
        # 1) User-manager OOM floor & DefaultOOMScoreAdjust=0 drop-ins
        u1000 = _resolve('/etc/systemd/system/user@1000.service.d/thinksmart-oom.conf', 'configs/systemd-system/user@1000.service.d/thinksmart-oom.conf').read_text('utf-8')
        self.assertIn('OOMScoreAdjust=-500', u1000)
        uconf = _resolve('/etc/systemd/user.conf.d/thinksmart-oom.conf', 'configs/etc/systemd/user.conf.d/thinksmart-oom.conf').read_text('utf-8')
        self.assertIn('DefaultOOMScoreAdjust=0', uconf)

        # 2) Systemd unit StartLimitIntervalSec=0 & OOM hierarchy invariants (including pinned Restart=on-failure!)
        unit_expectations = (
            ('/etc/systemd/system/screen-wake.service', 'configs/systemd-system/screen-wake.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-500')),
            ('/etc/systemd/system/thinksmart-gpu-watchdog.service', 'configs/systemd-system/thinksmart-gpu-watchdog.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-500')),
            ('/etc/systemd/system/thinksmart-usb-watchdog.service', 'configs/systemd-system/thinksmart-usb-watchdog.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-500')),
            ('/etc/systemd/system/thinksmart-intercom-tunnel.service', 'configs/systemd-system/thinksmart-intercom-tunnel.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-500')),
            ('/etc/systemd/system/thinksmart-intercom-tunnel-jp.service', 'configs/systemd-system/thinksmart-intercom-tunnel-jp.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-500')),
            ('/etc/systemd/system/thinksmart-client.service', 'configs/systemd-system/thinksmart-client.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-300')),
            ('/etc/systemd/system/thinksmart-kiosk.service', 'configs/systemd-system/thinksmart-kiosk.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-100')),
            ('/etc/systemd/system/thinksmart-home.service', 'configs/systemd-system/thinksmart-home.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-100')),
            ('/etc/systemd/system/thinksmart-intercom.service', 'configs/systemd-system/thinksmart-intercom.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=-100')),
            ('/etc/systemd/system/thinksmart-qqmusic.service', 'configs/systemd-system/thinksmart-qqmusic.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=100')),
            ('/etc/systemd/system/thinksmart-study.service', 'configs/systemd-system/thinksmart-study.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=150')),
            ('/etc/systemd/system/thinksmart-monitor.service', 'configs/systemd-system/thinksmart-monitor.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=150')),
            ('/etc/systemd/system/thinksmart-tutor.service', 'configs/systemd-system/thinksmart-tutor.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=250', 'Restart=on-failure')),
            ('/etc/systemd/system/thinksmart-admin.service', 'configs/systemd-system/thinksmart-admin.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=250', 'Restart=on-failure')),
            ('/etc/systemd/system/mihomo.service.d/hardening.conf', 'configs/systemd-system/mihomo.service.d/hardening.conf', ('StartLimitIntervalSec=0', 'RestartSec=3', 'OOMScoreAdjust=-100')),
            ('/home/ubuntu/.config/systemd/user/xiaozhi-hub.service', 'configs/systemd-user/xiaozhi-hub.service', ('StartLimitIntervalSec=0', 'Restart=always')),
            ('/home/ubuntu/.config/systemd/user/thinksmart-airplay.service', 'configs/systemd-user/thinksmart-airplay.service', ('StartLimitIntervalSec=0', 'OOMScoreAdjust=250')),
            ('/etc/systemd/user/idle-blanker.service', 'configs/etc/systemd/user/idle-blanker.service', ('StartLimitIntervalSec=0',)),
            ('/etc/systemd/user/vcnl4200-proximity-daemon.service', 'configs/etc/systemd/user/vcnl4200-proximity-daemon.service', ('StartLimitIntervalSec=0',)),
        )
        for inst_p, repo_p, tokens in unit_expectations:
            txt = _resolve(inst_p, repo_p).read_text('utf-8')
            for tok in tokens:
                self.assertIn(tok, txt, f'{repo_p} missing {tok}')

        # User units must never carry negative OOMScoreAdjust (would hit EPERM before reboot)
        for inst_p, repo_p in (
            ('/home/ubuntu/.config/systemd/user/xiaozhi-hub.service', 'configs/systemd-user/xiaozhi-hub.service'),
            ('/home/ubuntu/.config/systemd/user/thinksmart-airplay.service', 'configs/systemd-user/thinksmart-airplay.service'),
            ('/etc/systemd/user/idle-blanker.service', 'configs/etc/systemd/user/idle-blanker.service'),
            ('/etc/systemd/user/vcnl4200-proximity-daemon.service', 'configs/etc/systemd/user/vcnl4200-proximity-daemon.service'),
        ):
            self.assertNotIn('OOMScoreAdjust=-', _resolve(inst_p, repo_p).read_text('utf-8'))

        # 3) thinksmart-oom-protect classification & fake /proc enforcement + kiosk WebKit stamper
        oom_p = _resolve('/usr/local/sbin/thinksmart-oom-protect', 'system/sbin/thinksmart-oom-protect')
        oom_mod = _load_mod('r30_oom', oom_p)
        self.assertEqual(oom_mod.classify_oom_score_adj('pipewire', '/usr/bin/pipewire'), -600)
        self.assertEqual(oom_mod.classify_oom_score_adj('python3', '/usr/bin/python3 /usr/local/bin/thinksmart-mic'), -600)
        self.assertEqual(oom_mod.classify_oom_score_adj('sshd', 'sshd: /usr/sbin/sshd -D'), -500)
        self.assertEqual(oom_mod.classify_oom_score_adj('systemd', '/usr/lib/systemd/systemd --user', uid=1000), -300)
        self.assertEqual(oom_mod.classify_oom_score_adj('python', '/opt/thinksmart/client/current/.venv/bin/python -m thinksmart_client'), -300)
        self.assertEqual(oom_mod.classify_oom_score_adj('python', '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/.venv/bin/python app.py'), -300)
        self.assertEqual(oom_mod.classify_oom_score_adj('python3', '/usr/bin/python3 /opt/thinksmart/client/1.0.0-self/thinksmart_client/bt_helper.py'), 0)
        self.assertEqual(oom_mod.classify_oom_score_adj('uxplay', '/usr/local/bin/uxplay -n ThinkSmart'), 250)
        self.assertEqual(oom_mod.classify_oom_score_adj('WebKitNetworkPr', '/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1/WebKitNetworkProcess 1 15'), 250)
        self.assertEqual(oom_mod.classify_oom_score_adj('WebKitWebProces', '/usr/lib/aarch64-linux-gnu/webkit2gtk-4.1/WebKitWebProcess 4 28'), 350)

        with tempfile.TemporaryDirectory() as td:
            pr = pathlib.Path(td)
            specs = {
                '100': ('pipewire', b'/usr/bin/pipewire\x00', 'Uid:\t1000\t1000\n', '200'),
                '101': ('WebKitWebProces', b'/usr/lib/webkit2gtk/WebKitWebProcess\x004\x00', 'Uid:\t1000\t1000\n', '0'),
                '102': ('systemd', b'/usr/lib/systemd/systemd --user\x00', 'Uid:\t1000\t1000\n', '100'),
                '103': ('python3', b'/opt/x/thinksmart_client/bt_helper.py\x00', 'Uid:\t1000\t1000\n', '0'),
            }
            for pid_s, (cm, cmdb, st, cur) in specs.items():
                d = pr / pid_s
                d.mkdir()
                (d / 'comm').write_text(cm + '\n')
                (d / 'cmdline').write_bytes(cmdb)
                (d / 'status').write_text(st)
                (d / 'oom_score_adj').write_text(cur + '\n')
            res = oom_mod.enforce_oom_scores(pr)
            self.assertTrue(res['ok'])
            self.assertEqual(res['adjusted'], 3)
            self.assertEqual((pr / '100' / 'oom_score_adj').read_text().strip(), '-600')
            self.assertEqual((pr / '101' / 'oom_score_adj').read_text().strip(), '350')
            self.assertEqual((pr / '102' / 'oom_score_adj').read_text().strip(), '-300')
            self.assertEqual((pr / '103' / 'oom_score_adj').read_text().strip(), '0')

        k_src = _resolve('/usr/local/bin/thinksmart-kiosk.py', 'kiosk/thinksmart-kiosk.py').read_text('utf-8')
        self.assertIn('def _stamp_webkit_oom_scores(', k_src)

    def test_02_airplay_uxplay_recycle_pipe_close_and_signal_hygiene(self):
        ap_p = _resolve('/usr/local/bin/thinksmart-airplay.py', 'system/bin/thinksmart-airplay.py')
        ap_src = ap_p.read_text('utf-8')
        self.assertIn('def _proc_rss_mb(', ap_src)
        self.assertIn('rss_mb >= 110', ap_src)
        self.assertIn('out_p.close()', ap_src)
        self.assertNotIn('threading.Timer(1.5, _force_kill_proc', ap_src)

        if sys.version_info >= (3, 10):
            ap = _load_mod('r30_ap', ap_p)
            closed = []
            fake_stdout = types.SimpleNamespace(close=lambda: closed.append(True))
            fake_proc = types.SimpleNamespace(
                poll=lambda: 0,
                stdout=fake_stdout,
                terminate=lambda: None,
                wait=lambda timeout=0: 0,
            )
            ap.stop_proc(fake_proc)
            self.assertEqual(closed, [True])

    def test_03_client_sse_cap_dom_evict_bt_filter_and_async_alarm_io(self):
        web_src = _resolve('/opt/thinksmart/client/current/thinksmart_client/web.py', 'xiaozhi-client/thinksmart_client/web.py').read_text('utf-8')
        self.assertIn('while len(client.events.queues) >= 16:', web_src)
        self.assertIn('request.transport.is_closing()', web_src)

        app_js = _resolve('/opt/thinksmart/client/current/web/v2/app.js', 'xiaozhi-client/web/v2/app.js').read_text('utf-8')
        self.assertIn('while (ui.thread.messages.length > 200)', app_js)
        self.assertIn('msgElById.delete(key)', app_js)

        bth_src = _resolve('/opt/thinksmart/client/current/thinksmart_client/bt_helper.py', 'xiaozhi-client/thinksmart_client/bt_helper.py').read_text('utf-8')
        self.assertIn('def _removed(self, _path, ifaces):', bth_src)
        self.assertIn('(ADAPTER, DEVICE, TRANSPORT, PLAYER)', bth_src)

        bt_src = _resolve('/opt/thinksmart/client/current/thinksmart_client/bt.py', 'xiaozhi-client/thinksmart_client/bt.py').read_text('utf-8')
        self.assertIn('self._capture_ev.set()', bt_src)
        self.assertIn('await proc.wait()', bt_src)

        app_src = _resolve('/opt/thinksmart/client/current/thinksmart_client/app.py', 'xiaozhi-client/thinksmart_client/app.py').read_text('utf-8')
        self.assertIn('if len(self.threads) > 24:', app_src)
        self.assertIn('await asyncio.to_thread(self.alarms.set_clip', app_src)
        self.assertIn('await asyncio.to_thread(self.alarms.create', app_src)

    def test_04_hub_router_retirement_close_wait_and_loop_offloads(self):
        hub_root = _resolve('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server', 'xiaozhi-hub/main/xiaozhi-server')
        if not hub_root.is_dir():
            self.skipTest('xiaozhi-hub tree not present')
        lr_src = (hub_root / 'core/agent/llm_router.py').read_text('utf-8')
        self.assertIn('def defer_retire(', lr_src)
        self.assertIn('def flush_retired(', lr_src)
        self.assertIn('while len(_pool) > 16:', lr_src)
        self.assertIn('flush_retired(exclude_conn=conn)', lr_src)

        ah_src = (hub_root / 'core/admin/admin_handler.py').read_text('utf-8')
        self.assertIn('llm_router.defer_retire(p_inst)', ah_src)
        # reset_device_llm must run BEFORE still_bound/to_retire retirement check
        self.assertLess(ah_src.index('if body.get("reset_device_llm"):'), ah_src.index('if old_ws_llm is not None and "LLM" in sections:'))
        self.assertIn('_IDX_REQ_AT', ah_src)

        pm_src = (hub_root / 'plugins_func/functions/play_music.py').read_text('utf-8')
        self.assertIn('"Connection": "close"', pm_src)
        idx_src = (hub_root / 'core/providers/tts/index_stream.py').read_text('utf-8')
        self.assertIn('(now_m - last_ts) > KEEPALIVE_SECONDS', idx_src)
        ttso_src = (hub_root / 'core/providers/tts/openai.py').read_text('utf-8')
        self.assertIn('(now_m - _TTS_SESS_AT) > 45.0', ttso_src)
        asro_src = (hub_root / 'core/providers/asr/openai.py').read_text('utf-8')
        self.assertIn('(now_m - last_at) > 45.0', asro_src)
        hh_src = (hub_root / 'core/handle/helloHandle.py').read_text('utf-8')
        self.assertIn('await asyncio.to_thread(wakeup_words_config.get_wakeup_response', hh_src)
        pr_src = (hub_root / 'core/utils/prompt_manager.py').read_text('utf-8')
        self.assertIn('_BASE_TPL_MEMO', pr_src)
        me_src = (hub_root / 'core/providers/tools/server_mcp/mcp_executor.py').read_text('utf-8')
        self.assertIn('await asyncio.to_thread(self._has_configured_servers)', me_src)
        mm_src = (hub_root / 'core/providers/tools/server_mcp/mcp_manager.py').read_text('utf-8')
        self.assertIn('await asyncio.to_thread(self.load_config)', mm_src)

        # Functional test of llm_router._retire & defer_retire
        if HAS_YAML:
            sys.path.insert(0, str(hub_root))
            try:
                lr_mod = _load_mod('r30_llm_router', hub_root / 'core/agent/llm_router.py')
                closed_hc = []
                inst_hc = types.SimpleNamespace(_http_client=types.SimpleNamespace(close=lambda: closed_hc.append('closed')))
                lr_mod._retire(inst_hc)
                self.assertEqual(closed_hc, ['closed'])

                shut_pending = []
                inst_def = types.SimpleNamespace(shutdown=lambda: shut_pending.append('shut'))
                lr_mod._retired_pending.clear()
                lr_mod.defer_retire(inst_def)
                lr_mod.defer_retire(inst_def)  # idempotent
                self.assertEqual(len(lr_mod._retired_pending), 1)
                if HAS_AIOHTTP:
                    n = lr_mod.flush_retired()
                    self.assertEqual(n, 1)
                    self.assertEqual(shut_pending, ['shut'])
            finally:
                if str(hub_root) in sys.path:
                    sys.path.remove(str(hub_root))

    def test_05_monitor_home_tutor_async_offload_and_mock_safety(self):
        mon_p = _resolve('/usr/local/bin/thinksmart-monitor.py', 'monitor/thinksmart-monitor.py')
        home_p = _resolve('/usr/local/bin/thinksmart-home.py', 'home/thinksmart-home.py')
        tut_p = _resolve('/usr/local/bin/thinksmart-tutor.py', 'tutor/thinksmart-tutor.py')

        mon_src = mon_p.read_text('utf-8')
        self.assertIn('def _warm_local_links_async(', mon_src)
        self.assertIn('def _flush_deferred_io_async(', mon_src)
        self.assertIn('self.update(json.loads(msg.data), _defer_io=True)', mon_src)

        home_src = home_p.read_text('utf-8')
        self.assertIn('def defer_io(self):', home_src)
        self.assertIn('def flush_pending_io(self)', home_src)
        self.assertIn('async def _tutor_wake_token_async(', home_src)
        self.assertIn('await _io(inbox.add,', home_src)
        self.assertIn('await _io(countdowns.upsert,', home_src)

        tut_src = tut_p.read_text('utf-8')
        self.assertIn('async def save_page_async(', tut_src)
        self.assertIn('async def _save_stage_page(', tut_src)
        self.assertIn('await asyncio.to_thread(_load_first_snap)', tut_src)

        if not HAS_AIOHTTP:
            return

        # 1) Home DeskTimer sync vs defer_io & flush_pending_io behavior
        home = _load_mod('r30_home', home_p)
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td) / 'timer.json'
            tmr = home.DeskTimer(lambda: None, lambda *_a: asyncio.sleep(0), timer_path=tp)
            with tmr.defer_io():
                tmr.phase = 'paused'
                tmr.paused_rem = 30.0
                tmr._save_state()
                self.assertFalse(tp.exists())  # deferred, not written on loop
            tmr.flush_pending_io()
            self.assertTrue(tp.is_file())

            # Synchronous callers still persist immediately
            tp.unlink()
            tmr.phase = None
            tmr._save_state()
            self.assertFalse(tp.exists())
            tmr.phase = 'paused'
            tmr.paused_rem = 45.0
            tmr._save_state()
            self.assertTrue(tp.is_file())

        # 2) Tutor PhoneStudioManager.save_page_async + MagicMock route compatibility
        tut = _load_mod('r30_tut', tut_p)
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            orig_sd, orig_pp = tut.STATE_DIR, tut.PREFS_PATH
            try:
                tut.STATE_DIR = td_p / 'state'
                tut.PREFS_PATH = td_p / 'prefs.json'
                ps = tut.PhoneStudioManager()
                jpg = b'\xff\xd8\xff\xe0' + b'\x00' * 256 + b'\xff\xd9'
                pid = asyncio.run(ps.save_page_async(jpg, note='第3题'))
                self.assertTrue(pid.startswith('p'))
                self.assertEqual(ps.active_id, pid)
                self.assertTrue((tut.STATE_DIR / f'phone_stage_{pid}.jpg').is_file())
            finally:
                tut.STATE_DIR, tut.PREFS_PATH = orig_sd, orig_pp


if __name__ == '__main__':
    unittest.main()

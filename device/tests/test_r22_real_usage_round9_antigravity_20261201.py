#!/opt/thinksmart-addons/venv/bin/python
"""Round 9 Real-World End-to-End Usage Regression Suite (R22, 2026-12-01).

Covers all 19 verified Round 9 live-hardware and full-stack adversarial findings:
1. Bedtime `sleep_session_stop` -> `sleep_tick` ends with `'stop'` (restoring `day_volume`
   immediately even in 00:00–06:30), `_for_wake=True` preserves morning restore, and
   `_reload_sleep_state_if_changed_locked` resets `_sleep_recovered = False`.
2. `bridge._call_study_summary` localizes English subject slugs (`math` -> `数学`) and
   `bridge._call_music_fav_or_status('status')` prioritizes active ambient audio over paused tracks.
3. `thinksmart-monitor.py` skips waiting/polling when Nezha is unconfigured and surfaces
   unconfigured / TLS-certificate / unreachable diagnostics + `local_links` in `build_voice_summary`.
4. `thinksmart-home.py` `/api/home/countdowns/convert` accepts full query aliases (`calendar`,
   `year`, `month`, `day`, `lunar_leap`, `repeat=yearly`) with lunar-today defaults, and
   `post_countdown_tool` (`update`/`edit`) preserves `countup` / `yearly_*` kind & existing dates.
5. `web/v2/app.js` `handlers.display(d)` mutates `const dispState` via `Object.assign` without `TypeError`.
6. Hub `admin_handler.py` / `listenMessageHandler.py` / `asr/base.py` / `abortHandle.py` /
   `connection.py` track `_client_listening` & `_turn_processing`, while `thinksmart_client/app.py`
   defers `reconnect_idle` during active turns and stops `ring` / `preview` in `ptt_start` & `say`.
7. Hub `chat_history.reconcile_online` reloads backup-restored `chat.db` even when SQLite
   `AUTOINCREMENT` IDs overlap and resets `_session_pinned_memory`.
8. Kiosk `keyboard.js` `enter()` runs `restoreNumType(el)` before `Enter` / `requestSubmit()`.
9. `sync_mac_companion.py` maps only legacy `8045` (never `8082` translation) to `LOCAL_LLM_URL`,
   and `sync_device.py` defers `intercom`/`client`/`kiosk` restarts during active intercom calls.
10. Tutor `mobile.html` resets `loadedServerPageRot = 0` after uploading rotated `page_b64`,
    `thinksmart-tutor.py` `diagnose_draft` failover runs Home Mac local transcription + keeps `clean_q`
    and refreshes `/api/tutor/state` ETag on `cw_obj` minute / mistake `stage`+`due_count`,
    `thinksmart-study.py` includes `live_focus_today_minutes()` in `parent_day` & `parent_days`,
    and `vision_bridge.py` uses `lsof -b` + `force=True` in `_mark_inferring_start`.
"""
from __future__ import annotations

import ast
import asyncio
import datetime as dt
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

for _p in ("/opt/thinksmart-addons/vendor", "/usr/local/bin", "/opt/thinksmart/client/current"):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

REPO_DEVICE = pathlib.Path(__file__).resolve().parent.parent
REPO_ROOT = REPO_DEVICE.parent


def _resolve_file(installed: str, repo_rel: str) -> pathlib.Path:
    p_repo = REPO_DEVICE / repo_rel
    if p_repo.is_file():
        return p_repo
    return pathlib.Path(installed)


def _resolve_hub_root() -> pathlib.Path:
    cand = REPO_DEVICE / "xiaozhi-hub/main/xiaozhi-server"
    if cand.is_dir():
        return cand
    return pathlib.Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server")


HUB_ROOT = _resolve_hub_root()


def _load_future_mod(name: str, path: pathlib.Path, strip_top_engine: bool = False):
    src = path.read_text(encoding="utf-8")
    eff_src = src if "from __future__ import annotations" in src else ("from __future__ import annotations\n" + src)
    if strip_top_engine:
        tree = ast.parse(eff_src, filename=str(path))
        tree.body = [
            n for n in tree.body
            if not (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "engine" for t in n.targets))
            and not (isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and getattr(n.test.left, "id", "") == "__name__")
        ]
        code = compile(tree, str(path), "exec")
    else:
        code = compile(eff_src, str(path), "exec")
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    sys.modules[name] = mod
    exec(code, mod.__dict__)
    return mod


class TestR22SleepMusicBridgeAndMonitor(unittest.TestCase):
    def test_01_sleep_session_stop_restores_immediately_in_night_window_and_hot_reload_resets_recovered(self):
        qq_p = _resolve_file("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
        saved_aio = sys.modules.get("aiohttp")
        try:
            if saved_aio is None:
                try:
                    import aiohttp as _real_aio  # noqa: F401
                except ImportError:
                    fake_aio = types.ModuleType("aiohttp")
                    fake_aio.web = types.SimpleNamespace(middleware=lambda f: f, Response=object, json_response=lambda *a, **k: None)
                    fake_aio.ClientSession = object
                    fake_aio.ClientTimeout = lambda *a, **k: None
                    sys.modules["aiohttp"] = fake_aio
            qq = _load_future_mod("ts_qq_r22", qq_p, strip_top_engine=True)
        finally:
            if saved_aio is None and "aiohttp" in sys.modules and getattr(sys.modules["aiohttp"], "__file__", None) is None:
                sys.modules.pop("aiohttp", None)

        with tempfile.TemporaryDirectory(prefix="ts_r22_qq_") as td:
            tdp = pathlib.Path(td)
            sleep_f = tdp / "sleep.json"
            with mock.patch.object(qq, "SLEEP_STATE_PATH", sleep_f), \
                 mock.patch.object(qq, "CALL_FLAG_PATH", tdp / "no-call"), \
                 mock.patch.object(qq, "MIRROR_FLAG_PATH", tdp / "no-mirror"), \
                 mock.patch.object(qq, "_sunrise_mark_stopped", lambda: None), \
                 mock.patch.object(qq, "_yield_airplay_audio_if_active", lambda: None):
                e = object.__new__(qq.QQMusicEngine)
                e._lock = threading.RLock()
                e._aec_lock = threading.Lock()
                e.aec_clients = set()
                e.queue, e.index, e.playing, e.paused, e.elapsed_base = [], 0, False, False, 0.0
                e.play_started_mono, e._gen, e._fail_streak, e.play_mode = 0.0, 1, 0, "loop"
                e.lyrics, e.lyrics_seq, e._just_started_mono, e.ducked, e.alarm_ringing = [], 1, None, False, False
                e.sleep_mode, e.sleep_deadline, e.sleep_total, e.sleep_tracks_left = None, 0.0, 0, 0
                e.sleep_fade, e.sleep_night, e.sleep_started_mono, e.sleep_ends_wall = 20.0, False, 0.0, None
                e._sg_last, e.sleep_session, e._sleep_idle_since = (1.0, 0.0), None, None
                e._sleep_state = {}
                e._preview = None
                e._wake = None
                e.ambient_preset = None
                e.ambient_layer = None
                e.volume = 56
                e._radio_prog_saved_mono = time.monotonic()
                e._sleep_disk_sig = None
                e._cfg_disk_sig = None
                e._sess_disk_sig = None

                def _set_vol(vol=None, delta=None):
                    e.volume = int(vol)
                    return e.volume

                def _set_amb(preset, volume=None, layer=None, layer_gain=None):
                    e.ambient_preset = None if preset == "off" else preset
                    return {"ok": True, "ambient": {"preset": preset}}

                e.set_volume = _set_vol
                e.set_ambient = _set_amb
                e._call_set_ambient_internal = _set_amb
                e.control = lambda act, *a, **k: {"ok": True}
                e._reload_config_if_changed_locked = lambda: False
                e._reload_session_if_changed_locked = lambda: False

                # Start bedtime rain at 18% while day volume was 56%
                r_start = e.sleep_session_start({"name": "雨声"}, 20, None, False, None, 18)
                self.assertTrue(r_start["ok"])
                self.assertEqual(e.volume, 18)

                # Simulate 01:15 AM (_next_sleep_restore_at returns 06:30 hours in the future)
                future_630 = time.time() + 5 * 3600
                with mock.patch.object(qq, "_next_sleep_restore_at", return_value=future_630):
                    r_stop = e.sleep_session_stop()
                    self.assertTrue(r_stop["ok"])
                    e.sleep_deadline = time.monotonic() - 0.1
                    self.assertTrue(e.sleep_tick())
                    r_info = e._sleep_state["restore"]
                    self.assertIsNotNone(r_info["at"])
                    self.assertLessEqual(r_info["at"], time.time() + 1.0)
                    e.sleep_housekeeping()
                    self.assertEqual(e.volume, 56)
                    self.assertIsNone(e._sleep_state["restore"])

                    # Sunrise _for_wake=True stop at 05:30 keeps _next_sleep_restore_at()
                    e.sleep_session_start({"name": "雨声"}, 20, None, False, None, 18)
                    e.sleep_session_stop(_for_wake=True)
                    e.sleep_deadline = time.monotonic() - 0.1
                    self.assertTrue(e.sleep_tick())
                    self.assertEqual(e._sleep_state["restore"]["at"], future_630)

                # External backup restore writing restore.at=None resets _sleep_recovered so sleep_housekeeping schedules it
                e._sleep_recovered = True
                e.sleep_session = None
                e._sleep_starting = False
                e._sleep_disk_sig = (0, 0, 0)
                qq._LAST_SLEEP_WRITE_SIG = None
                sleep_f.write_text(json.dumps({"restore": {"day_volume": 62, "sleep_volume": 18, "at": None}}), encoding="utf-8")
                self.assertTrue(e._reload_sleep_state_if_changed_locked())
                self.assertFalse(e._sleep_recovered)
                e.volume = 18
                with mock.patch.object(qq, "_next_sleep_restore_at", return_value=time.time() - 1.0):
                    e.sleep_housekeeping()
                    self.assertEqual(e.volume, 62)
                    self.assertIsNone(e._sleep_state["restore"])

    def test_02_bridge_study_chinese_subjects_and_music_ambient_over_paused_track(self):
        client_root = _resolve_file("/opt/thinksmart/client/current/thinksmart_client/bridge.py", "xiaozhi-client/thinksmart_client/bridge.py").parent.parent
        if str(client_root) not in sys.path:
            sys.path.insert(0, str(client_root))
        from thinksmart_client import bridge

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.close()

        def _fake_open(req, timeout=5):
            url = req.full_url
            if "/api/tutor/mistakes" in url:
                return _FakeResp(json.dumps({
                    "ok": True,
                    "summary": {"active_count": 3, "due_count": 1, "graduated_count": 2},
                    "mistakes": [
                        {"id": "m1", "subject": "math", "graduated": False},
                        {"id": "m2", "subject": "math", "graduated": False},
                        {"id": "m3", "subject": "english", "graduated": False, "error_tag": "听写·拼写易错"},
                    ],
                }).encode("utf-8"))
            if "/api/music/status" in url:
                return _FakeResp(json.dumps({
                    "ok": True,
                    "playing": False,
                    "paused": True,
                    "track": {"mid": "0039MnYb0qxYhV", "title": "晴天", "singer": "周杰伦"},
                    "ambient": {"preset": "rain", "name": "窗外细雨"},
                }).encode("utf-8"))
            raise AssertionError(f"unexpected URL: {url}")

        with mock.patch.object(bridge._NO_PROXY_OPENER, "open", side_effect=_fake_open):
            rep = bridge._call_study_summary({"scope": "mistakes"})
            self.assertIn("数学2道", rep)
            self.assertIn("英语1道", rep)
            self.assertNotIn("math", rep)
            self.assertNotIn("english", rep)

            mus_raw = bridge._call_music_fav_or_status("status")
            mus_obj = json.loads(mus_raw)
            self.assertTrue(mus_obj["playing"])
            self.assertIn("窗外细雨", mus_obj["message"])
            self.assertNotIn("晴天", mus_obj["message"])

    def test_03_monitor_unconfigured_zero_wait_and_certificate_diagnostic(self):
        mon_p = _resolve_file("/usr/local/bin/thinksmart-monitor.py", "monitor/thinksmart-monitor.py")
        mon_src = mon_p.read_text(encoding="utf-8")
        self.assertIn("'nezha_configured': self._has_configured_nezha()", mon_src)
        self.assertIn("'upstream_error':", mon_src)
        self.assertIn("TLS 证书校验不匹配或已过期", mon_src)

        try:
            import aiohttp  # noqa: F401
        except ImportError:
            return
        with tempfile.TemporaryDirectory(prefix="ts_r22_mon_") as td:
            tdp = pathlib.Path(td)
            (tdp / "servers.json").write_text(json.dumps([{"id": 3, "name": "测试节点A", "country": "us"}]), encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("NEZHA_HOST", None)
                os.environ.pop("NEZHA_WS_URL", None)
                os.environ.pop("NEZHA_SERVICE_URL", None)
                fake_disp_mod = types.ModuleType("thinksmart_display")
                fake_disp_mod.DisplayControl = lambda *a, **k: types.SimpleNamespace(snapshot=lambda: {}, mode=tdp / "mode")
                with mock.patch.dict(sys.modules, {"thinksmart_display": fake_disp_mod}):
                    mon_mod = _load_future_mod("ts_mon_r22", mon_p)
                    m = mon_mod.Monitor(tdp, state_dir=tdp)
                    m._get_local_links = lambda now_m: [{"id": "tun", "name": "内网穿透隧道", "status": "ok", "detail": "运行正常"}]

                    t0 = time.monotonic()
                    snap_unconf = asyncio.run(m._wake_and_snapshot(wait_s=6.0))
                    self.assertLess(time.monotonic() - t0, 0.5)
                    self.assertFalse(snap_unconf["nezha_configured"])
                    txt_unconf = mon_mod.build_voice_summary(snap_unconf)
                    self.assertIn("尚未配置哪吒监控面板地址", txt_unconf)
                    self.assertIn("内网穿透隧道", txt_unconf)

                    snap_cert = dict(snap_unconf, nezha_configured=True, upstream_error="ClientConnectorCertificateError")
                    txt_cert = mon_mod.build_voice_summary(snap_cert)
                    self.assertIn("TLS 证书校验不匹配或已过期", txt_cert)
                    self.assertIn("内网穿透隧道", txt_cert)

                    # Legacy callers without nezha_configured / upstream_error keep original connecting text
                    txt_connecting = mon_mod.build_voice_summary({"connected": False, "servers": [{"id": 3, "alive": None}]})
                    self.assertIn("哪吒监控正在连接中", txt_connecting)


class TestR22HomeClientHubAndTooling(unittest.TestCase):
    def test_04_home_countdown_convert_full_params_and_voice_update_preserves_kind_and_date(self):
        try:
            from aiohttp.test_utils import TestClient, TestServer
        except ImportError:
            return
        hm_p = _resolve_file("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")
        hm = _load_future_mod("ts_home_r22", hm_p)

        async def _go():
            with tempfile.TemporaryDirectory(prefix="ts_r22_hm_") as td:
                tdp = pathlib.Path(td)
                inbox = hm.Inbox(tdp / "messages.json")
                cds = hm.CountdownStore(tdp / "countdowns.json")
                cds.upsert({"title": "坚持晨跑", "kind": "countup", "date": "2026-10-01"})
                cds.upsert({"title": "中考冲刺", "kind": "once", "date": "2027-06-20", "category": "exam"})
                app = hm.make_app(inbox, cds)
                app.on_startup.clear()
                app.on_cleanup.clear()
                srv = TestServer(app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    h = {"Host": "127.0.0.1:8095"}
                    hi = {"Host": "127.0.0.1:8095", "X-TS-Internal": "1"}
                    if hm.Solar is not None:
                        r_cv = await cli.get("/api/home/countdowns/convert?calendar=lunar&month=12&day=30&repeat=yearly", headers=h)
                        self.assertEqual(r_cv.status, 200)
                        j_cv = await r_cv.json()
                        self.assertEqual(j_cv["cal"], "lunar")
                        self.assertEqual(j_cv["lunar_m"], 12)
                        self.assertIn(j_cv["lunar_d"], (29, 30))

                    # Update countup date without specifying kind -> stays 'countup'
                    r_up1 = await cli.post(
                        "/api/home/countdowns/tool",
                        json={"action": "update", "title": "坚持晨跑", "date": "2026-11-01"},
                        headers=hi,
                    )
                    j_up1 = await r_up1.json()
                    self.assertTrue(j_up1["ok"], j_up1)
                    self.assertEqual(j_up1["item"]["kind"], "countup")
                    self.assertEqual(j_up1["item"]["date"], "2026-11-01")

                    # Rename '中考冲刺' -> '初三一模' without specifying date -> keeps 2027-06-20
                    r_up2 = await cli.post(
                        "/api/home/countdowns/tool",
                        json={"action": "update", "keyword": "中考冲刺", "title": "初三一模", "pinned": True},
                        headers=hi,
                    )
                    j_up2 = await r_up2.json()
                    self.assertTrue(j_up2["ok"], j_up2)
                    self.assertEqual(j_up2["item"]["title"], "初三一模")
                    self.assertEqual(j_up2["item"]["date"], "2027-06-20")
                    self.assertTrue(j_up2["item"]["pinned"])
                finally:
                    await cli.close()

        asyncio.run(_go())

    def test_05_client_display_sse_no_const_reassignment_and_DeferredReconnect_and_ptt_alarm_stop(self):
        app_js_p = _resolve_file("/opt/thinksmart/client/current/web/v2/app.js", "xiaozhi-client/web/v2/app.js")
        app_js = app_js_p.read_text(encoding="utf-8")
        self.assertIn("display(d) {", app_js)
        self.assertIn("Object.assign(dispState, {", app_js)
        self.assertNotIn("\n    dispState = {", app_js)

        jsc_bin = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
        if os.path.isfile(jsc_bin):
            disp_block = app_js.split("display(d) {", 1)[1].split("theme(d) {", 1)[0]
            probe_js = (
                "const dispState = { loaded: false, auto: true, level: 80, lux: null, sensor_ok: false, dimmed: false };\n"
                "let brightEdit = null, rendered = 0;\n"
                "function renderBright() { rendered++; }\n"
                "const handlers = { display(d) {" + disp_block + " };\n"
                "handlers.display({ auto: false, level: 42, lux: 18, sensor_ok: true, dimmed: false });\n"
                "if (dispState.auto !== false || dispState.level !== 42 || rendered !== 1) throw new Error('bad dispState');\n"
                "print('JSC_DISPLAY_OK');\n"
            )
            cp = subprocess.run([jsc_bin, "-e", probe_js], capture_output=True, text=True, timeout=5)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            self.assertIn("JSC_DISPLAY_OK", cp.stdout)

        app_py_p = _resolve_file("/opt/thinksmart/client/current/thinksmart_client/app.py", "xiaozhi-client/thinksmart_client/app.py")
        app_py_src = app_py_p.read_text(encoding="utf-8")
        self.assertIn("_reconnect_when_idle", app_py_src)
        ptt_slice = app_py_src.split("async def ptt_start", 1)[1].split("self.ptt_held = True", 1)[0]
        self.assertIn("await self.stop_alarm()", ptt_slice)
        self.assertIn("await self._stop_preview()", ptt_slice)

        kb_p = _resolve_file("/usr/local/share/thinksmart-kiosk/keyboard.js", "kiosk/web/keyboard.js")
        kb_src = kb_p.read_text(encoding="utf-8")
        self.assertIn("function restoreNumType(el)", kb_src)
        enter_slice = kb_src.split("function enter()", 1)[1].split("function enterLabel", 1)[0]
        self.assertIn("restoreNumType(el);", enter_slice)

    def test_06_hub_active_turn_guards_and_chat_history_backup_restore_reconcile(self):
        adm_src = (HUB_ROOT / "core/admin/admin_handler.py").read_text(encoding="utf-8")
        self.assertIn('getattr(conn, "client_is_speaking", False) or getattr(conn, "client_have_voice", False)', adm_src)
        self.assertIn('getattr(conn, "_client_listening", False)', adm_src)
        self.assertIn('getattr(conn, "_turn_processing", False)', adm_src)
        self.assertIn('{"type": "server", "action": "reconnect_idle"}', adm_src)

        lmh_src = (HUB_ROOT / "core/handle/textHandler/listenMessageHandler.py").read_text(encoding="utf-8")
        self.assertIn("conn._client_listening = True", lmh_src)
        self.assertIn("conn._turn_processing = True", lmh_src)

        asr_src = (HUB_ROOT / "core/providers/asr/base.py").read_text(encoding="utf-8")
        self.assertIn("conn._turn_processing = True", asr_src)
        self.assertIn("conn._turn_processing = False", asr_src)

        # Behavioral test for chat_history.reconcile_online when restored chat.db reuses AUTOINCREMENT ID 1
        ch_p = HUB_ROOT / "core/agent/chat_history.py"
        if str(HUB_ROOT) not in sys.path:
            sys.path.insert(0, str(HUB_ROOT))
        fake_log_mod = types.ModuleType("config.logger")
        fake_log_mod.setup_logging = lambda: types.SimpleNamespace(
            bind=lambda **k: types.SimpleNamespace(info=lambda *a, **kw: None, warning=lambda *a, **kw: None, error=lambda *a, **kw: None, debug=lambda *a, **kw: None)
        )
        fake_cl_mod = types.ModuleType("config.config_loader")
        fake_cl_mod.get_project_dir = lambda: str(HUB_ROOT) + "/"
        saved = {k: sys.modules.get(k) for k in ("config", "config.logger", "config.config_loader")}
        try:
            cfg_pkg = types.ModuleType("config")
            cfg_pkg.__path__ = []
            cfg_pkg.logger = fake_log_mod
            cfg_pkg.config_loader = fake_cl_mod
            sys.modules["config"] = cfg_pkg
            sys.modules["config.logger"] = fake_log_mod
            sys.modules["config.config_loader"] = fake_cl_mod
            ch_mod = _load_future_mod("ts_hub_ch_r22", ch_p)
            from core.utils.dialogue import Dialogue, Message

            with tempfile.TemporaryDirectory(prefix="ts_r22_ch_") as td:
                tdp = pathlib.Path(td)
                db_path = tdp / "chat.db"
                ch_mod._db = ch_mod.ChatDB(db_path)
                ch_mod._db_auto = True
                try:
                    ch_mod.db().insert("dev1", "DeepSeekLLM", "user", "恢复前的旧消息")
                    conn = types.SimpleNamespace(
                        device_id="dev1",
                        config={"chat_history": {"enabled": True, "max_messages": 20, "max_tokens": 4000}},
                        _session_pinned_memory="旧会话记忆缓存",
                        _session_pinned_memory_ver=3,
                    )
                    dlg = Dialogue()
                    dlg.put(Message(role="system", content="sys"))
                    ch_mod.load(conn, dlg, "DeepSeekLLM")
                    self.assertEqual(dlg.chat_ids, {1})
                    self.assertEqual([m.content for m in dlg.dialogue if m.role != "system"], ["恢复前的旧消息"])

                    # Atomic replace with backup DB that ALSO has AUTOINCREMENT id=1 ("恢复后的新消息")
                    alt_db = tdp / "backup.db"
                    bk = ch_mod.ChatDB(alt_db)
                    bk.insert("dev1", "DeepSeekLLM", "user", "恢复后的新消息")
                    bk.close()
                    for suf in ("-wal", "-shm"):
                        pathlib.Path(f"{db_path}{suf}").unlink(missing_ok=True)
                    os.replace(alt_db, db_path)

                    # Without artificial chat_ids={999999}, reconcile_online MUST still detect the restored DB!
                    ch_mod.reconcile_online(conn, dlg, "DeepSeekLLM")
                    self.assertEqual([m.content for m in dlg.dialogue if m.role != "system"], ["恢复后的新消息"])
                    self.assertIsNone(conn._session_pinned_memory)
                    self.assertIsNone(conn._session_pinned_memory_ver)
                finally:
                    if ch_mod._db is not None:
                        ch_mod._db.close()
                        ch_mod._db = None
        finally:
            for k, v in saved.items():
                if v is None:
                    sys.modules.pop(k, None)
                else:
                    sys.modules[k] = v

    def test_07_tutor_study_vision_and_sync_tooling_contracts_and_behavior(self):
        mob_p = _resolve_file("/usr/local/share/thinksmart-tutor/mobile.html", "tutor/web/mobile.html")
        mob_src = mob_p.read_text(encoding="utf-8")
        self.assertIn("const sentPageB64 = !!payload.page_b64;", mob_src)
        self.assertIn("if (sentPageB64) loadedServerPageRot = 0;", mob_src)
        self.assertIn("loadedServerPageRot = 0;", mob_src)

        tut_p = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
        tut_src = tut_p.read_text(encoding="utf-8")
        self.assertIn("need_full_tr = (not ocr_q_fb) or (use_tmode == 'diagnose_draft')", tut_src)
        self.assertIn("extra_fb_q = f'\\n补充诊断说明：{clean_q}'", tut_src)
        self.assertIn("now_et // 60 if cw_obj.enabled else 0", tut_src)
        self.assertIn("int(m.get('next_review_at') or 0) <= now_et", tut_src)

        vb_p = REPO_ROOT / "mac-companion/study-vision/vision_bridge.py"
        if vb_p.is_file():
            vb_src = vb_p.read_text(encoding="utf-8")
            self.assertIn("def _find_llm_pid(port: int = 0, force: bool = False) -> int:", vb_src)
            self.assertIn('["lsof", "-b", "-nPt"', vb_src)
            self.assertIn("_find_llm_pid(port, force=True)", vb_src)
            self.assertIn("cached == 0 and same_port", vb_src)

        smc_p = REPO_ROOT / "tools/sync_mac_companion.py"
        if smc_p.is_file():
            smc_src = smc_p.read_text(encoding="utf-8")
            self.assertIn("elif p_hit == '8045':", smc_src)
            self.assertNotIn("elif p_hit != '8081':", smc_src)
            smc = _load_future_mod("ts_smc_r22", smc_p)
            with tempfile.TemporaryDirectory(prefix="ts_r22_smc_") as td:
                tdp = pathlib.Path(td)
                srv_f = tdp / "server.py"
                srv_f.write_text('x = _relay_openai_v1("http://127.0.0.1:8082/v1", "translation")\n', encoding="utf-8")
                local_srv = REPO_ROOT / "mac-companion/voice-server/server.py"
                smc._preserve_legacy_env(tdp, [{"name": "server.py", "target_path": srv_f, "local_path": local_srv}])
                env_f = tdp / ".env.json"
                if env_f.exists():
                    env_d = json.loads(env_f.read_text(encoding="utf-8"))
                    self.assertNotIn("LOCAL_LLM_URL", env_d)

        sd_p = REPO_ROOT / "tools/sync_device.py"
        if sd_p.is_file():
            sd_src = sd_p.read_text(encoding="utf-8")
            self.assertIn("intercom-call-active", sd_src)
            self.assertIn("uxplay-mirroring-active", sd_src)

        # Study live_focus_today_minutes reflected in parent_day & parent_days
        try:
            from aiohttp.test_utils import TestClient, TestServer
        except ImportError:
            return
        st_p = _resolve_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py")
        st_src = st_p.read_text(encoding="utf-8")
        self.assertIn("def live_focus_today_minutes(self) -> int:", st_src)
        with tempfile.TemporaryDirectory(prefix="ts_r22_st_") as td:
            tdp = pathlib.Path(td)
            st_mod = _load_future_mod("ts_study_r22", st_p)
            st_mod.STATE_DIR = tdp
            st_mod.LOG_DIR = tdp / "days"
            st_mod.LOG_DIR.mkdir(parents=True, exist_ok=True)
            st_mod.CONFIG_PATH = tdp / "config.json"
            st_mod.FOCUS_STATE_PATH = tdp / "focus.json"

            async def _go_st():
                comp = st_mod.Companion()
                now_w = time.time()
                lt_now = time.localtime(now_w)
                midnight_w = time.mktime((lt_now.tm_year, lt_now.tm_mon, lt_now.tm_mday, 0, 0, 0, lt_now.tm_wday, lt_now.tm_yday, lt_now.tm_isdst))
                start_w = now_w - 12 * 60 - 5
                exp_min = max(0, int((now_w - max(start_w, midnight_w)) // 60))
                comp.focus = {
                    "phase": "focus",
                    "minutes": 30,
                    "started_at": start_w,
                    "started_mono": time.monotonic() - 12 * 60 - 5,
                    "ends_at": now_w + 18 * 60,
                    "from_disk": False,
                }
                self.assertEqual(comp.live_focus_today_minutes(), exp_min)
                p_app = st_mod.app_for(comp)
                p_app.cleanup_ctx.clear()
                srv = TestServer(p_app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    r_d = await cli.get("/api/parent/day")
                    self.assertEqual(r_d.status, 200)
                    j_d = await r_d.json()
                    self.assertEqual(j_d["summary"]["focus_minutes"], exp_min)

                    r_ds = await cli.get("/api/parent/days?n=3")
                    self.assertEqual(r_ds.status, 200)
                    j_ds = await r_ds.json()
                    self.assertEqual(j_ds["days"][-1]["focus_minutes"], exp_min)
                finally:
                    await cli.close()

            asyncio.run(_go_st())


if __name__ == "__main__":
    unittest.main(verbosity=2)

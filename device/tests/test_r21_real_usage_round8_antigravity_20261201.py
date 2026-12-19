#!/usr/bin/env python3
"""Permanent regression suite for Round 8 Real-World Usage Test (2026-12-01).

Covers:
1. Xiaozhi Client Tool Guard, Ambient Status & Display SSE Sync (`bridge.py`, `settings_api.py`, `app.py`, `web.py`, `web/v2/app.js`):
   - `dispatch_ecosystem_tool` rejects unknown tool names and empty `self.music.control` `action` with `ValueError` instead of falling through to `action='stop'`.
   - `_call_music_fav_or_status('status')` formats human-readable `ambient['name']` instead of raw Python `dict` repr.
   - `MUSIC_TOOLS` schemas align sleep timer range to `1-480` minutes.
   - `settings_api` silently closes idle `client.hub` before `restart_hub`; `app.py`/`web.py`/`web/v2/app.js` publish and handle `'display'` SSE events and `'auto'` theme fallback.
2. Xiaozhi Hub Idle `restart_hub`, 480-Min `play_music`, `direct_answer` Dedup, Backup Failover Isolation & DSML Scope (`admin_handler.py`, `play_music.py`, `connection.py`, `mac_failover.py`, `chat_history.py`, `tool_markup.py`):
   - `handle_kiosk_internal_diag_post` (`action='restart_hub'`) allows restart when open WS sessions are idle (`not client_is_speaking and not client_have_voice`) and sends `reconnect_idle` before restarting.
   - `play_music._sleep_timer_args` accepts `1..480` minutes (clamping `>480` to `480`).
   - `connection.py` `direct_answer` preserves pre-streamed `response_message` text and extends `response_message` when paired with `real_tool_calls` to prevent duplicate TTS.
   - `mac_failover.wrap_llm` tags cloud backup stream errors with `_from_failover_backup = True` so `connection.py` never bans healthy Mac primary, and `chat_history.py` marks `note_ok("llm")` on primary summary recovery.
   - `ToolMarkupFilter` closes standalone deformed `<｜DSML｜invoke...>` / `<｜DSML｜parameter...>` tags while preserving outer `<｜DSML｜function_calls>` scope.
3. Tutor Multi-Part OCR Schema/Diagram Relay, Mistake Graduation Guard, Mobile Worksheet Rotation, Retry & Scratch Pause (`thinksmart-tutor.py`, `tutor/web/index.html`, `tutor/web/mobile.html`):
   - `_build_init_subq_meta` populates full `cur_idx`/`total`/`full_question`/`proven` across all OCR paths; `advance_subquestion` forwards `SNAP_DIR` `image_bytes` to Home Mac Vision while keeping Step 0 `disp_q`.
   - Single-session Feynman/duplicate `solved` updates and same-`sprint_id` padded items cannot jump `stage 0 -> 2` prematurely.
   - `api_mobile_state` exposes per-page `rotate` and `mobile.html` rotates `baseCanvas`/`crop` on external rotation; `retryFailedSession` + `api_start` preserve `essay_critique`, `stage_page_id`, `subq_meta` & `done_crops` `sid`; `checkScratchWithTeacher` pauses step timers/audio and syncs `at_idx`.
4. QQMusic External Backup-Import Reload & Shutdown Session Protection (`thinksmart-qqmusic.py`, `thinksmart-admin.py`):
   - `QQMusicEngine` tracks disk signatures of `sleep.json`, `session.json`, and `config.json` so Admin backup restore + immediate `sleep_set_wake`/`sleep_set_volume`/`set_quality` and shutdown `_save_session_locked()` never clobber restored state.
5. Study Snapshot Early-Close Guard, `from_duck` Deferred-Resume Unduck & Parent Poll Sync (`thinksmart-study.py`, `study/web/parent.html`).
6. Mac Companion OpenAI Transcription Model Aliases, TTS Idle-Sleep Inflight Guard, Gateway `study/health` & Vision Comma-Fallback (`mac-companion/`).
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

THIS_FILE = pathlib.Path(__file__).resolve()
IS_REPO = THIS_FILE.parent.name == "tests" and THIS_FILE.parent.parent.name == "device"
REPO_ROOT = THIS_FILE.parent.parent.parent if IS_REPO else None
DEVICE_ROOT = THIS_FILE.parent.parent if IS_REPO else None
HUB_ROOT = (
    DEVICE_ROOT / "xiaozhi-hub/main/xiaozhi-server"
    if IS_REPO
    else pathlib.Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server")
)


def _resolve_file(installed_path: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and DEVICE_ROOT is not None:
        return DEVICE_ROOT / repo_rel
    p = pathlib.Path(installed_path)
    if p.is_file():
        return p
    raise FileNotFoundError(f"Missing {installed_path} / {repo_rel}")


def _load_mod(name: str, path: pathlib.Path):
    if sys.version_info < (3, 10):
        src = path.read_text(encoding="utf-8")
        if "from __future__ import annotations" not in src[:512]:
            mod = types.ModuleType(name)
            mod.__file__ = str(path)
            sys.modules[name] = mod
            exec(compile("from __future__ import annotations\n" + src, str(path), "exec"), mod.__dict__)
            return mod
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _install_lightweight_stubs() -> list[str]:
    added: list[str] = []
    if str(HUB_ROOT) not in sys.path:
        sys.path.insert(0, str(HUB_ROOT))
    kiosk_dir = (DEVICE_ROOT / "kiosk") if IS_REPO and DEVICE_ROOT is not None else pathlib.Path("/usr/local/bin")
    if str(kiosk_dir) not in sys.path:
        sys.path.insert(0, str(kiosk_dir))
    client_root = (
        (DEVICE_ROOT / "xiaozhi-client")
        if IS_REPO and DEVICE_ROOT is not None
        else pathlib.Path("/opt/thinksmart/client/1.0.0-self")
    )
    if client_root.is_dir() and str(client_root) not in sys.path:
        sys.path.insert(0, str(client_root))

    _web_ns = types.SimpleNamespace(
        Application=lambda *a, **k: types.SimpleNamespace(
            router=types.SimpleNamespace(
                add_get=lambda *x, **y: None,
                add_post=lambda *x, **y: None,
                add_route=lambda *x, **y: None,
            ),
            on_response_prepare=[],
            cleanup_ctx=[],
        ),
        Request=object,
        Response=lambda **kw: types.SimpleNamespace(**kw),
        StreamResponse=object,
        WebSocketResponse=object,
        FileResponse=object,
        AppKey=lambda name, t=None: name,
        middleware=lambda fn: fn,
        json_response=lambda data=None, status=200, headers=None: types.SimpleNamespace(
            data=data,
            status=status,
            headers=dict(headers or {}),
            body=json.dumps(data or {}, ensure_ascii=False).encode("utf-8"),
        ),
        HTTPException=Exception,
        HTTPForbidden=Exception,
        HTTPBadRequest=Exception,
        HTTPNotFound=Exception,
        HTTPServiceUnavailable=Exception,
        HTTPUnsupportedMediaType=Exception,
        HTTPRequestEntityTooLarge=Exception,
        HTTPBadGateway=Exception,
        HTTPPermanentRedirect=Exception,
        HTTPFound=Exception,
    )
    for mod_name, attrs in (
        (
            "yaml",
            {
                "SafeLoader": object,
                "SafeDumper": object,
                "YAMLError": Exception,
                "safe_load": lambda *_a, **_k: {},
                "safe_dump": lambda *_a, **_k: "",
                "load": lambda *_a, **_k: {},
                "dump": lambda *_a, **_k: "",
            },
        ),
        ("opuslib_next", {"Encoder": object, "Decoder": object, "APPLICATION_VOIP": 2048}),
        ("ruamel", {"__path__": []}),
        ("ruamel.yaml", {"__path__": [], "YAML": lambda *a, **k: types.SimpleNamespace(load=lambda *x, **y: {}, dump=lambda *x, **y: None)}),
        ("ruamel.yaml.comments", {"CommentedMap": dict, "CommentedSeq": list}),
        ("jinja2", {"Template": object}),
        ("requests", {}),
        (
            "httpx",
            {
                "AsyncClient": lambda *a, **k: types.SimpleNamespace(aclose=mock.AsyncMock()),
                "Client": lambda *a, **k: types.SimpleNamespace(close=lambda: None),
                "Response": object,
                "Timeout": lambda *a, **k: None,
                "Limits": lambda *a, **k: None,
                "HTTPError": Exception,
                "HTTPStatusError": Exception,
                "TransportError": Exception,
                "ConnectError": Exception,
            },
        ),
        ("numpy", {"ndarray": object, "int16": object, "float32": object, "zeros": lambda *a, **k: []}),
        (
            "aiohttp",
            {
                "ClientSession": object,
                "ClientTimeout": lambda *a, **k: None,
                "ClientWSTimeout": lambda *a, **k: None,
                "ClientError": Exception,
                "ContentTypeError": Exception,
                "TCPConnector": lambda *a, **k: None,
                "FormData": object,
                "WSMsgType": types.SimpleNamespace(TEXT=1, BINARY=2, CLOSE=8, CLOSED=257, ERROR=258),
                "web": _web_ns,
            },
        ),
        ("aiohttp.web", _web_ns.__dict__),
        ("websockets", {"ConnectionClosed": Exception}),
        (
            "loguru",
            {
                "logger": types.SimpleNamespace(
                    bind=lambda **k: types.SimpleNamespace(
                        info=lambda *a, **kw: None,
                        debug=lambda *a, **kw: None,
                        warning=lambda *a, **kw: None,
                        error=lambda *a, **kw: None,
                    ),
                    add=lambda *a, **k: 1,
                    remove=lambda *a, **k: None,
                    configure=lambda *a, **k: None,
                )
            },
        ),
    ):
        try:
            __import__(mod_name)
        except Exception:
            m = types.ModuleType(mod_name)
            for k, v in attrs.items():
                setattr(m, k, v)
            sys.modules[mod_name] = m
            added.append(mod_name)
    if "config.logger" not in sys.modules:
        _dummy_log = types.SimpleNamespace(
            bind=lambda **k: types.SimpleNamespace(
                info=lambda *a, **kw: None,
                debug=lambda *a, **kw: None,
                warning=lambda *a, **kw: None,
                error=lambda *a, **kw: None,
            )
        )
        if "config" not in sys.modules:
            _cfg_pkg = types.ModuleType("config")
            setattr(_cfg_pkg, "__path__", [str(HUB_ROOT / "config")])
            sys.modules["config"] = _cfg_pkg
            added.append("config")
        _log_mod = types.ModuleType("config.logger")
        setattr(_log_mod, "setup_logging", lambda *a, **k: _dummy_log)
        sys.modules["config.logger"] = _log_mod
        added.append("config.logger")
    return added


_STUBBED = _install_lightweight_stubs()


class Round8RealUsageRegressionTest(unittest.TestCase):
    def test_01_bridge_unknown_tool_guard_ambient_status_and_display_sse(self):
        from thinksmart_client import bridge

        calls = []

        def _fake_qq(path, payload=None, timeout=5):
            calls.append((path, payload))
            return '{"ok": true}'

        with mock.patch.object(bridge, "_call_qqmusic_api", side_effect=_fake_qq):
            with self.assertRaises(ValueError):
                asyncio.run(bridge.dispatch_ecosystem_tool("self.nonexistent.tool", {}))
            with self.assertRaises(ValueError):
                asyncio.run(bridge.dispatch_ecosystem_tool("self.music.control", {}))
            self.assertEqual(calls, [])

            res_ok = asyncio.run(bridge.dispatch_ecosystem_tool("self.music.control", {"action": "pause"}))
            self.assertEqual(json.loads(res_ok), {"ok": True})
            self.assertEqual(calls, [("/api/music/control", {"action": "pause"})])

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, _n=-1):
                return json.dumps({
                    "playing": True,
                    "paused": False,
                    "track": None,
                    "ambient": {"preset": "rain", "name": "窗外细雨", "seq": 3},
                }, ensure_ascii=False).encode("utf-8")

        with mock.patch.object(bridge._NO_PROXY_OPENER, "open", return_value=_FakeResp()):
            st_json = json.loads(bridge._call_music_fav_or_status("status"))
            self.assertTrue(st_json["ok"])
            self.assertEqual(st_json["message"], "当前正在播放环境氛围音：窗外细雨")
            self.assertNotIn("{'preset'", st_json["message"])

        play_schema = next(t for t in bridge.MUSIC_TOOLS if t["name"] == "self.music.play")
        timer_schema = next(t for t in bridge.MUSIC_TOOLS if t["name"] == "self.music.sleep_timer")
        self.assertIn("1-480", play_schema["inputSchema"]["properties"]["sleep_minutes"]["description"])
        self.assertIn("1-480", timer_schema["inputSchema"]["properties"]["minutes"]["description"])

        app_js = _resolve_file(
            "/opt/thinksmart/client/1.0.0-self/web/v2/app.js",
            "xiaozhi-client/web/v2/app.js",
        ).read_text(encoding="utf-8")
        self.assertIn("display(d) {", app_js)
        self.assertIn("localStorage.setItem('ts.themeMode', 'auto')", app_js)
        app_py = _resolve_file(
            "/opt/thinksmart/client/1.0.0-self/thinksmart_client/app.py",
            "xiaozhi-client/thinksmart_client/app.py",
        ).read_text(encoding="utf-8")
        self.assertIn("snap = dict(self.display.snapshot())", app_py)
        self.assertIn("snap.update(level=clamped, auto=False)", app_py)
        self.assertIn("self.events.publish('display', snap)", app_py)

    def test_02_hub_restart_idle_ws_play_music_480_and_dsml_scope(self):
        from core.utils.tool_markup import ToolMarkupFilter

        # 1) Standalone deformed DSML tags do not swallow subsequent spoken text
        f_standalone = ToolMarkupFilter()
        out_s = f_standalone.feed('<｜DSML｜invoke name="get_weather">参数</｜DSML｜invoke>今天天气晴朗，22度。') + f_standalone.flush()
        self.assertEqual(out_s, "今天天气晴朗，22度。")

        f_param = ToolMarkupFilter()
        out_p = f_param.feed('<｜｜DSML｜｜ parameter name="q">abc</｜｜DSML｜｜ parameter>好的收到！') + f_param.flush()
        self.assertEqual(out_p, "好的收到！")

        # Multi-invoke inside <｜DSML｜function_calls> stays closed until </｜DSML｜function_calls>
        f_full = ToolMarkupFilter()
        out_f = (
            f_full.feed(
                '<｜DSML｜function_calls>\n'
                '<｜DSML｜invoke name="a">1</｜DSML｜invoke>\n'
                '中间不该漏出的文字\n'
                '<｜DSML｜invoke name="b">2</｜DSML｜invoke>\n'
                '</｜DSML｜function_calls>\n'
                '真正要播报的回复'
            )
            + f_full.flush()
        )
        self.assertEqual(out_f, "真正要播报的回复")

        # 2) play_music _sleep_timer_args supports 1..480 minutes
        pm_path = HUB_ROOT / "plugins_func/functions/play_music.py"
        pm_src = pm_path.read_text(encoding="utf-8")
        self.assertIn('out["minutes"] = min(480, m)', pm_src)
        ns_pm: dict = {}
        start_i = pm_src.index("def _sleep_timer_args(")
        end_i = pm_src.index("\ndef _say(", start_i)
        exec(pm_src[start_i:end_i], ns_pm)
        self.assertEqual(ns_pm["_sleep_timer_args"](sleep_minutes=300), {"minutes": 300})
        self.assertEqual(ns_pm["_sleep_timer_args"](sleep_minutes=600), {"minutes": 480})
        self.assertEqual(ns_pm["_sleep_timer_args"](sleep_minutes=0), {})

        # 3) admin_handler restart_hub allows idle keepalive WS and sends reconnect_idle
        ah_src = (HUB_ROOT / "core/admin/admin_handler.py").read_text(encoding="utf-8")
        self.assertIn('getattr(conn, "client_is_speaking", False) or getattr(conn, "client_have_voice", False)', ah_src)
        self.assertIn('{"type": "server", "action": "reconnect_idle"}', ah_src)
        sa_src = _resolve_file(
            "/opt/thinksmart/client/1.0.0-self/thinksmart_client/settings_api.py",
            "xiaozhi-client/thinksmart_client/settings_api.py",
        ).read_text(encoding="utf-8")
        self.assertIn("client._silent_close = True", sa_src)

    def test_03_hub_direct_answer_dedup_and_backup_failover_isolation(self):
        conn_src = (HUB_ROOT / "core/connection.py").read_text(encoding="utf-8")
        self.assertIn('not getattr(e, "_from_failover_backup", False)', conn_src)
        self.assertIn('combined_da = pre_streamed + "".join(da_texts)', conn_src)
        self.assertIn("response_message.extend(da_texts)", conn_src)

        ch_src = (HUB_ROOT / "core/agent/chat_history.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(ch_src.count('_mf.note_ok("llm")'), 2)

        from core.utils import mac_failover

        def _pri_fail():
            raise ConnectionError("mac offline")
            yield  # pragma: no cover

        def _bak_fail(_b):
            yield "前半句"
            raise RuntimeError("cloud stream reset")

        fake_pri = types.SimpleNamespace(base_url="http://127.0.0.1:8010/v1")
        fake_bak = types.SimpleNamespace(base_url="https://api.example.invalid/v1")
        fake_conn = types.SimpleNamespace(hub_route={}, client_abort=False)

        with mock.patch.object(mac_failover, "_default_llm_info", return_value=("mac_llm", mac_failover._target(fake_pri.base_url))), \
             mock.patch.object(mac_failover, "has_backup", return_value=True), \
             mock.patch.object(mac_failover, "backup_llm", return_value=fake_bak), \
             mock.patch.object(mac_failover, "register_primary"), \
             mock.patch.object(mac_failover, "use_backup", return_value=False), \
             mock.patch.object(mac_failover, "_llm_failover_worthy", return_value=True), \
             mock.patch.object(mac_failover, "mark_failed") as m_fail:
            gen = mac_failover.wrap_llm(fake_conn, fake_pri, _pri_fail(), _bak_fail)
            self.assertEqual(next(gen), "前半句")
            with self.assertRaises(RuntimeError) as ctx:
                next(gen)
            self.assertTrue(getattr(ctx.exception, "_from_failover_backup", False))
            self.assertEqual(m_fail.call_count, 1)

    def test_04_tutor_multipart_subq_diagram_and_mistake_graduation(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            env_patch = {
                "TUTOR_STATE_DIR": str(td_p / "state"),
                "TUTOR_SHARE_DIR": str(td_p / "share"),
                "TUTOR_OPEN_SIGNAL": str(td_p / "open.json"),
                "TUTOR_HUB_CFG": str(td_p / "hub.json"),
                "TUTOR_STUDY_CONFIG": str(td_p / "study.json"),
                "TUTOR_STUDY_SECRET": str(td_p / "secret"),
            }
            (td_p / "share").mkdir(parents=True, exist_ok=True)
            (td_p / "hub.json").write_text("{}", encoding="utf-8")
            with mock.patch.dict(os.environ, env_patch):
                tutor_path = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
                tutor_src = tutor_path.read_text(encoding="utf-8")
                self.assertGreaterEqual(tutor_src.count("split_multipart_subquestions(sess['question'])"), 3)
                tut = _load_mod("ts_tutor_r21", tutor_path)

                q_mp = "【八年级数学】如图，在矩形ABCD中，AB=6，BC=8。求：（1）对角线AC的长度是多少？（2）点B到AC的距离是多少？"
                raw_sp = tut.split_multipart_subquestions(q_mp)
                meta = tut._build_init_subq_meta(q_mp, raw_sp)
                self.assertEqual(meta["cur_idx"], 1)
                self.assertEqual(meta["total"], 2)
                self.assertEqual(meta["proven"], [])
                self.assertEqual(meta["full_question"], q_mp)

                async def _go_tutor():
                    eng = tut.TutorEngine()
                    eng._spawn = lambda coro, session_work=False: (coro.close() if hasattr(coro, "close") else None)

                    # 1) advance_subquestion forwards SNAP_DIR image_bytes & keeps Step 0 scaffold
                    snap_bytes = b"\xff\xd8\xff\xe0" + b"\x00" * 200 + b"\xff\xd9"
                    tut.SNAP_DIR.mkdir(parents=True, exist_ok=True)
                    snap_name = "1700000000_a1b2c3.jpg"
                    (tut.SNAP_DIR / snap_name).write_bytes(snap_bytes)
                    s1 = eng.start_live_problem(question=q_mp, image_bytes=snap_bytes, mode="fast", source="doccam", subq_meta=meta)
                    sid1 = s1["id"]
                    eng.sessions[sid1]["image_url"] = f"/api/tutor/snap/{snap_name}"
                    eng.sessions[sid1]["steps"] = [
                        {"step": 1, "title": "求AC", "say": "勾股定理", "board": "AC=10 ✓", "quiz": {"mode": "num", "q": "AC=?", "num_ans": "10"}, "draw": []},
                    ]
                    eng.update_progress(sid1, {"solved": True, "first_try_count": 1, "total_gates": 1})
                    captured_img = []
                    orig_start = eng.start_live_problem

                    def _spy_start(*a, **kw):
                        captured_img.append(kw.get("image_bytes"))
                        return orig_start(*a, **kw)

                    eng.start_live_problem = _spy_start
                    try:
                        adv = await eng.advance_subquestion(sid1)
                    finally:
                        eng.start_live_problem = orig_start
                    self.assertEqual(captured_img, [snap_bytes])
                    self.assertEqual(adv["subq_meta"]["cur_idx"], 2)
                    self.assertTrue(adv["session"]["question"].startswith("【八年级数学】"))

                    # 2) Mistake graduation guard: Stage 0 -> 1 on clean solve, stays Stage 1 on Feynman / duplicate solved / same sprint_id
                    eng.mistakes = [{
                        "id": "m_r21_1",
                        "title": "测试错题",
                        "question": "周长24厘米的正方形，面积是多少平方厘米？",
                        "subject": "math",
                        "stage": 0,
                        "graduated": False,
                        "retest_pass_count": 0,
                        "weak_step": 2,
                        "steps": [{"step": 1, "title": "求边长", "say": "24除以4", "board": "24÷4=6", "draw": []}],
                        "created_at": int(time.time()),
                        "updated_at": int(time.time()),
                        "next_review_at": int(time.time()),
                    }]
                    eng._mistakes_loaded = True
                    sp_meta = {"sprint_id": "sp_same_1", "idx": 1, "total": 3}
                    rt1 = eng.start_live_problem(
                        question="周长28厘米的正方形，面积是多少平方厘米？",
                        mode="fast",
                        source="mistake_retest",
                        mistake_id="m_r21_1",
                        sprint_meta=sp_meta,
                    )
                    rt1_id = rt1["id"]
                    eng.sessions[rt1_id]["steps"] = [
                        {"step": 1, "title": "求边长", "say": "28÷4", "board": "28÷4=7", "quiz": {"mode": "num", "q": "边长？", "num_ans": "7"}, "draw": []}
                    ]
                    ev1 = eng.update_progress(rt1_id, {"solved": True, "weak_step": 0, "first_try_count": 3, "total_gates": 3})
                    self.assertEqual(ev1.get("mistake_event", {}).get("stage"), 1)
                    self.assertFalse(eng.mistakes[0]["graduated"])

                    # Duplicate solved + Feynman on same session must NOT jump to stage 2
                    eng.update_progress(rt1_id, {"feynman_ok": True})
                    eng.update_progress(rt1_id, {"solved": True, "feynman_ok": True})
                    self.assertEqual(eng.mistakes[0]["stage"], 1)
                    self.assertFalse(eng.mistakes[0]["graduated"])

                    # Padded item in the SAME sprint_id must also stay at stage 1
                    rt2 = eng.start_live_problem(
                        question="周长32厘米的正方形，面积是多少平方厘米？",
                        mode="fast",
                        source="sprint",
                        mistake_id="m_r21_1",
                        sprint_meta={"sprint_id": "sp_same_1", "idx": 2, "total": 3},
                    )
                    eng.sessions[rt2["id"]]["steps"] = eng.sessions[rt1_id]["steps"]
                    eng.update_progress(rt2["id"], {"solved": True, "weak_step": 0, "first_try_count": 3, "total_gates": 3})
                    self.assertEqual(eng.mistakes[0]["stage"], 1)
                    self.assertFalse(eng.mistakes[0]["graduated"])

                    # Separate second retest session (different/no sprint_id) cleanly graduates stage 1 -> 2
                    rt3 = eng.start_live_problem(
                        question="周长36厘米的正方形，面积是多少平方厘米？",
                        mode="fast",
                        source="mistake_retest",
                        mistake_id="m_r21_1",
                    )
                    eng.sessions[rt3["id"]]["steps"] = eng.sessions[rt1_id]["steps"]
                    ev3 = eng.update_progress(rt3["id"], {"solved": True, "weak_step": 0, "first_try_count": 3, "total_gates": 3})
                    self.assertEqual(ev3.get("mistake_event", {}).get("stage"), 2)
                    self.assertTrue(eng.mistakes[0]["graduated"])

                asyncio.run(_go_tutor())

    def test_05_tutor_mobile_rotation_retry_and_scratch_ui(self):
        tutor_src = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py").read_text(encoding="utf-8")
        self.assertIn("'rotate': int(pg.get('rotate') or 0),", tutor_src)
        self.assertIn("stage_pid_in = str(body.get('stage_page_id') or '').strip()[:24]", tutor_src)

        idx_html = _resolve_file("/usr/local/share/thinksmart-tutor/index.html", "tutor/web/index.html").read_text(encoding="utf-8")
        self.assertIn("else j.inline_qa.at_idx = curStepIdx;", idx_html)
        self.assertIn("if (session.stage_page_id) payload.stage_page_id = session.stage_page_id;", idx_html)
        self.assertIn("if (session.subq_meta && Array.isArray(session.subq_meta.parts)) payload.subq_meta = session.subq_meta;", idx_html)

        mob_html = _resolve_file("/usr/local/share/thinksmart-tutor/mobile.html", "tutor/web/mobile.html").read_text(encoding="utf-8")
        self.assertIn("let loadedServerPageRot = 0;", mob_html)
        self.assertIn("rotateBaseCanvasCw90Steps(deltaSteps);", mob_html)

    def test_06_qqmusic_external_restore_reload_and_session_guard(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            qq_path = _resolve_file("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
            with mock.patch.dict(os.environ, {"QQMUSIC_CFG_DIR": str(td_p)}):
                qq = _load_mod("ts_qq_r21", qq_path)
                qq.CONFIG_PATH = td_p / "config.json"
                qq.SLEEP_STATE_PATH = td_p / "sleep.json"
                qq.SESSION_PATH = td_p / "session.json"
                qq._RADIO_PROG_PATH = td_p / "radio_progress.json"
                qq._RING_VOL_PATH = td_p / "ring_vol.json"

                qq.CONFIG_PATH.write_text(json.dumps({"quality_level": "standard", "play_mode": "loop"}), encoding="utf-8")
                qq.SLEEP_STATE_PATH.write_text(json.dumps({
                    "sleep_volume": 35,
                    "wake": False,
                    "wake_time": "07:00",
                    "last": {"sound": {"kind": "ambient", "preset": "ocean"}, "timer": {"minutes": 20}},
                }), encoding="utf-8")
                qq.SESSION_PATH.write_text(json.dumps({
                    "playing": True,
                    "index": 0,
                    "elapsed_base": 12.0,
                    "queue": [{"mid": "old001", "title": "OldSong", "artist": "A", "duration": 180}],
                }), encoding="utf-8")

                with mock.patch.object(qq.QQMusicEngine, "_read_initial_volume", lambda self: None):
                    eng = qq.QQMusicEngine()

                self.assertEqual(eng.queue[0]["mid"], "old001")
                self.assertEqual(eng._sleep_state["last"]["sound"]["preset"], "ocean")

                # Simulate Admin backup restore atomically replacing files on disk
                time.sleep(0.01)
                (td_p / "sleep.tmp").write_text(json.dumps({
                    "sleep_volume": 22,
                    "wake": True,
                    "wake_time": "06:40",
                    "last_started": 1700000123,
                    "last": {"sound": {"kind": "ambient", "preset": "rain"}, "timer": {"minutes": 45}, "fade": 300},
                }), encoding="utf-8")
                os.replace(td_p / "sleep.tmp", qq.SLEEP_STATE_PATH)

                (td_p / "sess.tmp").write_text(json.dumps({
                    "playing": True,
                    "index": 0,
                    "elapsed_base": 48.5,
                    "queue": [{"mid": "new002", "title": "RestoredSong", "artist": "B", "duration": 240}],
                }), encoding="utf-8")
                os.replace(td_p / "sess.tmp", qq.SESSION_PATH)

                (td_p / "cfg.tmp").write_text(json.dumps({"quality_level": "lossless", "play_mode": "single"}), encoding="utf-8")
                os.replace(td_p / "cfg.tmp", qq.CONFIG_PATH)

                # Immediate post-import sleep_set_wake + sleep_set_volume must NOT clobber restored `last` / `last_started`
                eng.sleep_set_wake(on=True, time_s="06:40")
                eng.sleep_set_volume(22)
                saved_slp = json.loads(qq.SLEEP_STATE_PATH.read_text(encoding="utf-8"))
                self.assertEqual(saved_slp["last"]["sound"]["preset"], "rain")
                self.assertEqual(saved_slp["last_started"], 1700000123)
                self.assertEqual(saved_slp["sleep_volume"], 22)

                # Shutdown _save_session_locked must NOT overwrite restored session.json with stale OldSong
                with qq._SESSION_LOCK:
                    eng._save_session_locked(keep_stopped_queue=True)
                saved_sess = json.loads(qq.SESSION_PATH.read_text(encoding="utf-8"))
                self.assertEqual(saved_sess["queue"][0]["mid"], "new002")
                st_pub = eng.status(lite=False)
                self.assertEqual(st_pub["track"]["mid"], "new002")
                self.assertEqual(st_pub["play_mode"], "single")

    def test_07_study_snapshot_early_close_deferred_resume_unduck_and_parent_ui(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            with mock.patch.dict(os.environ, {"STUDY_STATE": str(td_p), "XDG_RUNTIME_DIR": str(td_p)}):
                st_mod = _load_mod(
                    "ts_study_r21",
                    _resolve_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py"),
                )
                st_src = _resolve_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py").read_text(encoding="utf-8")
                self.assertIn("if not frames and latest and not status.get('shutter_closed') and not self.media_busy():", st_src)
                self.assertIn("if ducked_amb or (from_duck and not did_resume_rpc):", st_src)

                async def _go_study():
                    comp = st_mod.Companion()
                    comp.stopping = False
                    comp._night_view_active = lambda: False
                    comp.media_busy = lambda: False
                    pcm_p = td_p / "voice.pcm"
                    pcm_p.write_bytes(b"\x00" * 9600)
                    comp.phrase_file = lambda _t, _v=None: pcm_p

                    music_actions = []
                    idle_seq = iter([True, True, False])  # idle before & at playback start, busy at cleanup -> deferred resume

                    async def _fake_idle():
                        return next(idle_seq, False)

                    async def _fake_music(action=None, seconds=28):
                        music_actions.append(action)
                        if action is None:
                            return {
                                "playing": True,
                                "paused": False,
                                "boot_id": "b1",
                                "index": 0,
                                "ambient": None,
                                "alarm_ringing": False,
                                "sleep_session": False,
                                "track": {"mid": "m1", "title": "Song", "artist": "Singer"},
                            }
                        return True

                    class _FakeProc:
                        returncode = 0

                        async def wait(self):
                            return 0

                    comp.client_idle = _fake_idle
                    comp.music = _fake_music
                    comp._set_deferred_resume = mock.MagicMock()
                    with mock.patch("asyncio.create_subprocess_exec", mock.AsyncMock(return_value=_FakeProc())):
                        ok = await comp.play("坐姿端正一点哦", from_duck=True)
                    self.assertTrue(ok)
                    comp._set_deferred_resume.assert_called_once()
                    self.assertIn("pause", music_actions)
                    self.assertIn("unduck", music_actions)

                asyncio.run(_go_study())

        p_html = _resolve_file("/usr/local/share/thinksmart-study/parent.html", "study/web/parent.html").read_text(encoding="utf-8")
        self.assertIn("busy = false; renderState(); syncPollTimer();", p_html)
        self.assertIn("lastTrendObj = trend; lastTrendDate = today;", p_html)

    @unittest.skipUnless(IS_REPO and REPO_ROOT is not None, "Mac Companion repo files only present in repo checkout")
    def test_08_mac_companion_asr_aliases_gateway_study_health_and_vision_fallback(self):
        assert REPO_ROOT is not None
        vs_src = (REPO_ROOT / "mac-companion/voice-server/server.py").read_text(encoding="utf-8")
        self.assertIn('_STUDY_VISION_PORT = int(os.environ.get("STUDY_VISION_LLM_PORT", "8083"))', vs_src)
        self.assertIn("def _normalize_asr_model_name(", vs_src)
        self.assertIn('supported_languages = TRANSLATION_ASR_LANGUAGES if (model == "Qwen3-ASR-1.7B" or _asr_model is None) else ASR_LANGUAGES', vs_src)
        self.assertIn("if _tts_sleeping or _tts_model is None or _tts_inflight > 0:", vs_src)

        # Exec _normalize_asr_model_name directly without importing MLX weights
        ns_vs = {
            "Optional": None,
            "ASR_MODEL_DIR": pathlib.Path("/tmp/SenseVoiceSmall"),
            "TRANSLATION_ASR_MODEL_DIR": pathlib.Path("/tmp/Qwen3-ASR-1.7B-8bit"),
        }
        i0 = vs_src.index("def _normalize_asr_model_name(")
        i1 = vs_src.index("\n\n@app.get(\"/v1/models\")", i0)
        exec(compile("from __future__ import annotations\nfrom typing import Optional\n" + vs_src[i0:i1], "vs_norm", "exec"), ns_vs)
        norm = ns_vs["_normalize_asr_model_name"]
        self.assertEqual(norm("Qwen3-ASR-1.7B-8bit"), "Qwen3-ASR-1.7B")
        self.assertEqual(norm("qwen3-asr"), "Qwen3-ASR-1.7B")
        self.assertEqual(norm("whisper-1"), "SenseVoiceSmall")
        self.assertEqual(norm("sensevoice"), "SenseVoiceSmall")
        self.assertIsNone(norm("nonexistent-asr"))

        gw_path = REPO_ROOT / "mac-companion/voice-server/public_gateway.py"
        gw_src = gw_path.read_text(encoding="utf-8")
        self.assertIn('STUDY_UPSTREAM = os.environ.get("GATEWAY_STUDY_UPSTREAM", "http://127.0.0.1:8084")', gw_src)
        self.assertIn('("GET", "study/health")', gw_src)
        self.assertIn('base = (STUDY_UPSTREAM if path in ("study/v1", "study/health") else UPSTREAM).rstrip("/")', gw_src)

        vb_path = REPO_ROOT / "mac-companion/study-vision/vision_bridge.py"
        vb_src = vb_path.read_text(encoding="utf-8")
        self.assertIn("for _cand_b in _ordered_llm_bases():", vb_src)
        self.assertIn('"port": int(port or _LLM_PORT)', vb_src)


if __name__ == "__main__":
    unittest.main()

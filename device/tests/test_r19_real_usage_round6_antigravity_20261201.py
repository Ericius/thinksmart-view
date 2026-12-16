#!/usr/bin/env python3
"""Permanent regression suite for Round 6 Real-World Usage Test (2026-12-01).

Covers:
1. DMIC PipeWire Bridge Overrun & Swap Resilience (`thinksmart-mic`, `thinksmart-mic.service`):
   - Enlarges `arecord` stdout pipe (`1 MiB`) and FIFO buffers (`F_SETPIPE_SZ`) so `msm8953` `q6asm`'s 160ms (`7680` frames) hardware ring cap never stalls under disk/CPU bursts.
   - Respawns `arecord` in-process (bounded to 5 exits / 60s) without unloading `module-pipe-source` or causing a 3s `MIC_PID=0` blackout; sets `MemorySwapMax=0` + `RestartSec=1`.
2. Mac Companion TTS Cancellation, Local Fallback `llama-server` `SIGCONT` & `manage.sh` (`mac-companion/`):
   - `openai_speech` (`wav`), `_tracked_local_tts`, and `_tracked_openai_pcm` wrap `_async_tts_pcm_chunks` in `contextlib.aclosing(...)` so early client disconnect immediately signals `cancelled.set()`.
   - `vision_bridge.py` threads `port` through `_mark_inferring_start` and `_clear_inferring_and_resume` so local fallback `llama-server` on a custom port always receives `SIGCONT`.
   - `manage.sh` passes resolved `$lbl` to `sync_vision_llm_plist` and parses `STUDY_VISION_LLM` URL port.
3. Xiaozhi Hub Stream ASR Abort, Persona Reload, Flow Control, Mid-Stream Error, MCP Ready & Grok (`xiaozhi-hub/`):
   - `abortHandle._drop_pending_audio` and `listen` `state == "start"` close `conn.asr.stop_ws_connection()`, while `DoubaoStreamASR` bumps `_ws_seq` and guards `ws_gen` via `turn_gen`.
   - `_kiosk_reload` clears `change_role._DEVICE_ACTIVE_ROLES` and `conn._active_role_template` on `reset_device_llm` or `prompt` save so 12h voice persona cache never overrides Admin saves.
   - `_wait_for_audio_completion` skips waiting when `audio_flow_control["sentence_id"] != sentence_id`; queued `sentence_start` callback checks `sentence_id`; `startToChat` and `[device_call]` abort active `client_is_speaking` streams.
   - `conn.chat` mid-stream exception at `depth == 0` persists partial assistant output + punctuated error text via `_put_reply` instead of stranding orphan `user` turns.
   - `mcp_handler` sets `mcp_client.ready` on JSON-RPC `error` (`id in (1, 2)`) or malformed `tools/list` to prevent permanent 400ms per-turn stalls.
   - `catalog.LLM_VENDORS` integrates `grok` (`GrokLLM`), `call_name_hotwords` strips `^xAI `, and `_kiosk_models` returns `kind`/`vendor` matching per-device `selected`.
4. Tutor Read-Aloud Stem Isolation, Audio Arbitration, Mistake Replay Persistence & Print Sheet (`thinksmart-tutor.py`, `mobile.html`):
   - `extract_read_aloud_target` strips trailing A/B/C/D option blocks and option-letter wrappers (`选 B（went）` -> `went`) on English multiple-choice questions.
   - `api_voice_record` (`start`/`stop`) and `api_tts_hint` maintain `thinksmart-tutor-speaking` lock so Study Companion announcements never bleed into child recordings or hint playback.
   - `_trim_sessions` protects active `sprints` `current_sid`; `update_progress` & `public_session` persist and restore `replay_progress` + `read_aloud_target` for `m:<mid>` mistake replays.
   - Desensitized print sheet (`mobile.html` `48000ms`, `intercom` `52s`, `prepare_print_sheet` selective CoWrite stem hydration) avoids 34s abort races while preserving `_desens_batch` `timeout_s=22.0` / `timeout=24.0`.
5. Admin Storage Prune Reaping, Backup Import Sync, QWeather JWT Dirty Guard, Study FFmpeg Cleanup, Monitor Placeholder Guard & Intercom Voice Transcript (`thinksmart-admin.py`, `admin/web/index.html`, `thinksmart-study.py`, `thinksmart-monitor.py`, `thinksmart-intercom.py`).
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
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
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _install_hub_lightweight_stubs():
    if str(HUB_ROOT) not in sys.path:
        sys.path.insert(0, str(HUB_ROOT))
    kiosk_dir = (DEVICE_ROOT / "kiosk") if IS_REPO and DEVICE_ROOT is not None else pathlib.Path("/usr/local/bin")
    if str(kiosk_dir) not in sys.path:
        sys.path.insert(0, str(kiosk_dir))
    _web_ns = types.SimpleNamespace(
        Application=object,
        Request=object,
        Response=object,
        StreamResponse=object,
        WebSocketResponse=object,
        FileResponse=object,
        AppKey=lambda name, t=None: name,
        middleware=lambda fn: fn,
        json_response=lambda *a, **k: None,
        HTTPException=Exception,
        HTTPForbidden=Exception,
        HTTPBadRequest=Exception,
        HTTPNotFound=Exception,
        HTTPServiceUnavailable=Exception,
        HTTPUnsupportedMediaType=Exception,
        HTTPRequestEntityTooLarge=Exception,
        HTTPBadGateway=Exception,
        HTTPPermanentRedirect=Exception,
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
        ("httpx", {}),
        ("numpy", {"ndarray": object, "int16": object, "float32": object}),
        (
            "aiohttp",
            {
                "ClientSession": object,
                "ClientTimeout": lambda *a, **k: None,
                "ClientError": Exception,
                "TCPConnector": lambda *a, **k: None,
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
                )
            },
        ),
    ):
        if mod_name not in sys.modules:
            try:
                __import__(mod_name)
            except ImportError:
                m = types.ModuleType(mod_name)
                for k, v in attrs.items():
                    setattr(m, k, v)
                sys.modules[mod_name] = m
    for pkg_name, rel_dir in (("core", "core"), ("core.admin", "core/admin")):
        if pkg_name not in sys.modules:
            pkg_m = types.ModuleType(pkg_name)
            setattr(pkg_m, "__path__", [str(HUB_ROOT / rel_dir)])
            sys.modules[pkg_name] = pkg_m
    if "config.logger" not in sys.modules:
        _dummy_log = types.SimpleNamespace(
            bind=lambda **k: types.SimpleNamespace(
                info=lambda *a, **kw: None,
                debug=lambda *a, **kw: None,
                warning=lambda *a, **kw: None,
                error=lambda *a, **kw: None,
            )
        )
        _cfg_pkg = sys.modules.setdefault("config", types.ModuleType("config"))
        setattr(_cfg_pkg, "__path__", [str(HUB_ROOT / "config")])
        _log_mod = types.ModuleType("config.logger")
        setattr(_log_mod, "setup_logging", lambda *a, **k: _dummy_log)
        setattr(_log_mod, "create_connection_logger", lambda *a, **k: _dummy_log)
        sys.modules["config.logger"] = _log_mod


class Round6RealUsageTest(unittest.TestCase):
    def test_01_thinksmart_mic_inprocess_respawn_pipe_cushion_and_unit_noswap(self):
        mic_bin = _resolve_file("/usr/local/bin/thinksmart-mic", "system/bin/thinksmart-mic")
        mic_src = mic_bin.read_text(encoding="utf-8")
        self.assertIn("STDOUT_PIPE_BYTES = 1048576", mic_src)
        self.assertIn("F_SETPIPE_SZ = 1031", mic_src)
        self.assertIn("_try_enlarge_pipe(proc.stdout.fileno(), STDOUT_PIPE_BYTES)", mic_src)
        self.assertIn("MAX_ARECORD_RESPAWNS = 5", mic_src)
        self.assertIn("respawning in-process", mic_src)
        compile(mic_src, str(mic_bin), "exec")

        unit_file = _resolve_file(
            "/home/ubuntu/.config/systemd/user/thinksmart-mic.service",
            "configs/systemd-user/thinksmart-mic.service",
        )
        unit_txt = unit_file.read_text(encoding="utf-8")
        self.assertIn("MemorySwapMax=0", unit_txt)
        self.assertIn("RestartSec=1", unit_txt)

    def test_02_mac_companion_aclosing_vision_sigcont_port_and_manage_sh(self):
        if not IS_REPO or REPO_ROOT is None:
            return
        srv_p = REPO_ROOT / "mac-companion/voice-server/server.py"
        srv_src = srv_p.read_text(encoding="utf-8")
        self.assertIn("import contextlib", srv_src)
        self.assertGreaterEqual(srv_src.count("async with contextlib.aclosing("), 3)
        compile(srv_src, str(srv_p), "exec")

        vb_p = REPO_ROOT / "mac-companion/study-vision/vision_bridge.py"
        vb_src = vb_p.read_text(encoding="utf-8")
        self.assertIn("def _mark_inferring_start(pid: int, port: int = 0) -> int:", vb_src)
        self.assertIn("def _clear_inferring_and_resume(target_pid: int = 0, port: int = 0) -> None:", vb_src)
        self.assertIn("_is_local_llama_pid(target_pid, port)", vb_src)
        self.assertIn("_clear_inferring_and_resume(vl_pid, local_port)", vb_src)
        compile(vb_src, str(vb_p), "exec")

        msh_p = REPO_ROOT / "mac-companion/voice-server/manage.sh"
        msh_src = msh_p.read_text(encoding="utf-8")
        self.assertIn('target_lbl="${3:-com.thinksmart.study-vision-llm}"', msh_src)
        self.assertIn('bootout_and_wait "$target_lbl"', msh_src)
        self.assertIn('sync_vision_llm_plist "$s" "$plist" "$lbl"', msh_src)
        self.assertIn("_ENV_VISION_LLM_PORT", msh_src)

    def test_03_hub_asr_abort_persona_clear_grok_vendor_and_mcp_ready(self):
        _install_hub_lightweight_stubs()
        from core.admin import catalog, pages
        from core.agent import asr_text
        from core.handle import abortHandle
        from plugins_func.functions import change_role

        # 3a) Grok vendor in catalog + clean call-name hotword
        self.assertIn("grok", catalog.VENDOR_BY_ID)
        self.assertIn("GrokLLM", catalog.VENDOR_BY_ENTRY)
        merged_grok = {
            "selected_module": {"LLM": "GrokLLM"},
            "LLM": {
                "GrokLLM": {
                    "type": "openai",
                    "base_url": "https://api.x.ai/v1",
                    "model_name": "grok-4-fast-non-reasoning",
                    "api_key": "xai-real-key-value",
                }
            },
            "call_names": {"enabled": True, "models": {"GrokLLM": ["格罗克"]}},
        }
        desc = pages.describe_llm(merged_grok)
        self.assertEqual(desc["kind"], "api")
        self.assertEqual(desc["vendor"], "grok")
        hws = asr_text.call_name_hotwords(merged_grok)
        self.assertIn("Grok", hws)
        self.assertNotIn("xAI Grok", hws)

        # 3b) clear_all_device_roles clears 12h voice role cache
        change_role._DEVICE_ACTIVE_ROLES["dev_r6"] = ("英语老师", "小麦", "tmpl", "en", 9999999999.0)
        self.assertIsNotNone(change_role.get_cached_device_role("dev_r6"))
        change_role.clear_all_device_roles()
        self.assertIsNone(change_role.get_cached_device_role("dev_r6"))

        # 3c) _drop_pending_audio closes active stream ASR WebSocket
        import queue as _q
        closed_calls = []
        dummy_conn = types.SimpleNamespace(
            asr_audio_queue=_q.Queue(),
            asr=types.SimpleNamespace(stop_ws_connection=lambda: closed_calls.append(True)),
            reset_audio_states=lambda: closed_calls.append("reset"),
            logger=types.SimpleNamespace(bind=lambda **k: types.SimpleNamespace(info=lambda *a, **kw: None)),
        )
        dummy_conn.asr_audio_queue.put(b"frame1")
        abortHandle._drop_pending_audio(dummy_conn)
        self.assertEqual(closed_calls, [True, "reset"])
        self.assertTrue(dummy_conn.asr_audio_queue.empty())

        # 3d) DoubaoStreamASR, admin_handler, sendAudioHandle, connection, mcp_handler source & behavioral checks
        doubao_src = (HUB_ROOT / "core/providers/asr/doubao_stream.py").read_text(encoding="utf-8")
        self.assertIn("self._ws_seq = getattr(self, \"_ws_seq\", 0) + 1", doubao_src)
        self.assertIn("turn_gen.stale(conn, my_gen)", doubao_src)

        ah_src = (HUB_ROOT / "core/admin/admin_handler.py").read_text(encoding="utf-8")
        self.assertIn("clear_all_device_roles()", ah_src)
        self.assertIn('conn._active_role_template = ""', ah_src)
        self.assertIn("sel_kind = pages.llm_kind(merged, selected)", ah_src)

        conn_src = (HUB_ROOT / "core/connection.py").read_text(encoding="utf-8")
        self.assertIn("elif depth == 0:", conn_src)
        self.assertIn("self._put_reply(current_sentence_id, partial_txt + speak_err_txt)", conn_src)

        sa_src = (HUB_ROOT / "core/handle/sendAudioHandle.py").read_text(encoding="utf-8")
        self.assertIn('flow_ctl.get("sentence_id") != sentence_id', sa_src)
        self.assertIn("conn.sentence_id == _expect_sid", sa_src)

        ra_src = (HUB_ROOT / "core/handle/receiveAudioHandle.py").read_text(encoding="utf-8")
        stc_src = ra_src.split("async def startToChat", 1)[1].split("async def ", 1)[0]
        self.assertNotIn('conn.client_listen_mode != "manual"', stc_src)
        self.assertIn("if conn.client_is_speaking:\n        abort_gen = await handleAbortMessage(conn)", stc_src)

        # Verify mcp_handler sets ready on JSON-RPC error for id 1 / id 2
        mcp_src = (HUB_ROOT / "core/providers/tools/device_mcp/mcp_handler.py").read_text(encoding="utf-8")
        self.assertIn("if msg_id in (1, 2):\n            mcp_client._cursor_pages = 0\n            await mcp_client.set_ready(True)", mcp_src)
        if sys.version_info >= (3, 10):
            from core.providers.tools.device_mcp import mcp_handler
            ready_events = []

            class _FakeMcpClient:
                def __init__(self):
                    self._cursor_pages = 3
                    self.call_results = {}
                    self.tools = {}
                    self.name_mapping = {}

                async def set_ready(self, val: bool):
                    ready_events.append(val)

            fcli = _FakeMcpClient()
            mconn = types.SimpleNamespace(func_handler=None)
            asyncio.run(mcp_handler.handle_mcp_message(mconn, fcli, {"jsonrpc": "2.0", "id": 2, "error": {"code": -1, "message": "boom"}}))
            self.assertEqual(ready_events, [True])
            self.assertEqual(fcli._cursor_pages, 0)

            ready_events.clear()
            asyncio.run(mcp_handler.handle_mcp_message(mconn, fcli, {"jsonrpc": "2.0", "id": 2, "result": {"tools": "bad"}}))
            self.assertEqual(ready_events, [True])

    def test_04_tutor_english_read_aloud_options_audio_lock_and_mistake_replay(self):
        _install_hub_lightweight_stubs()
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            with mock.patch.dict(
                os.environ,
                {
                    "TUTOR_STATE_DIR": str(td_p / "state"),
                    "TUTOR_HISTORY_FILE": str(td_p / "state/history.json"),
                },
            ):
                tutor_p = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
                tutor = _load_mod("ts_tutor_r19", tutor_p)

                # 4a) English multiple-choice stem strips A/B/C/D options & extracts 'went' from '选 B（went）'
                q_mc = "英语单项选择：Yesterday Tom ___ (go) to school by bike. A. go  B. went  C. goes"
                steps_mc = [
                    {"step": 1, "title": "找时间状语", "board": "Yesterday -> 一般过去时", "say": "先看时间", "quiz": {"q": "时态？", "opts": ["一般现在时", "一般过去时"], "ans": 1}},
                    {"step": 3, "title": "选正确动词", "board": "go 的过去式", "say": "选哪个", "quiz": {"q": "填哪个词？", "opts": ["选 A（go）", "选 B（went）", "选 C（goes）"], "ans": 1}},
                    {"step": 4, "title": "要点复盘", "board": "正确答案：B", "say": "太棒了"},
                ]
                ra = tutor.extract_read_aloud_target(q_mc, steps_mc)
                self.assertIsNotNone(ra)
                self.assertEqual(ra["kind"], "english")
                self.assertEqual(ra["text"], "Yesterday Tom went to school by bike.")
                self.assertNotIn("A. go", ra["text"])
                self.assertNotIn("C. goes", ra["text"])
                self.assertEqual(ra["focus"], "went")

                # 4b) _trim_sessions protects active sprint current_sid & m:<mid> persists replay_progress + read_aloud_target
                eng = tutor.TutorEngine()
                eng.mistakes = [
                    {
                        "id": "mk_en_1",
                        "title": "一般过去时易错题",
                        "question": q_mc,
                        "subject": "english",
                        "mode": "fast",
                        "teach_mode": "standard",
                        "pedagogy": "auto",
                        "weak_step": 2,
                        "steps": steps_mc,
                        "created_at": 1700000000,
                    }
                ]
                eng._save_mistakes()

                eng.sprints["sp_test"] = {"sprint_id": "sp_test", "current_sid": "s_sprint_keep"}
                eng.sessions["s_sprint_keep"] = {"id": "s_sprint_keep", "status": "ready"}
                eng.update_progress("m:mk_en_1", {"solved": True, "peeked": True})
                for idx in range(20):
                    sid_i = f"s_fill_{idx}"
                    eng.sessions[sid_i] = {"id": sid_i, "status": "ready"}
                    eng.active_session_id = sid_i
                eng._trim_sessions(max_len=8)
                self.assertIn("s_sprint_keep", eng.sessions)
                self.assertNotIn("m:mk_en_1", eng.sessions)

                # Even after eviction from self.sessions, public_session("m:mk_en_1") preserves solved & read_aloud_target!
                pub_m = eng.public_session("m:mk_en_1")
                self.assertIsNotNone(pub_m)
                self.assertTrue(pub_m["progress"].get("solved"))
                self.assertIsNotNone(pub_m["read_aloud_target"])
                self.assertEqual(pub_m["read_aloud_target"]["text"], "Yesterday Tom went to school by bike.")

                res_ra = asyncio.run(
                    eng.evaluate_read_aloud("m:mk_en_1", "Yesterday Tom went to school by bike.", silent_tts=True)
                )
                self.assertTrue(res_ra["ok"])
                self.assertTrue(res_ra["read_aloud"]["pass"])
                self.assertEqual(res_ra["read_aloud"]["score"], 100)

                # 4c) Audio arbitration lock in api_voice_record & api_tts_hint + print sheet timeout preservation
                tutor_src = tutor_p.read_text(encoding="utf-8")
                self.assertIn("_note_tutor_audio_active(27.0)", tutor_src)
                self.assertIn("timeout_s=22.0", tutor_src)
                self.assertIn("timeout=24.0", tutor_src)

        mob_p = _resolve_file("/usr/local/share/thinksmart-tutor/mobile.html", "tutor/web/mobile.html")
        self.assertIn("}, 48000, { signal: ctl.signal });", mob_p.read_text(encoding="utf-8"))

    def test_05_study_admin_monitor_and_intercom_hardening(self):
        _install_hub_lightweight_stubs()
        # 5a) Study _is_pitch_black_jpeg kills proc in finally on timeout/cancellation
        study_p = _resolve_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py")
        study_src = study_p.read_text(encoding="utf-8")
        self.assertIn("if proc is not None and proc.returncode is None:", study_src)
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"STATE_DIRECTORY": td}):
                study = _load_mod("ts_study_r19", study_p)
                killed = []

                class _SlowProc:
                    returncode = None

                    async def communicate(self, input=None):
                        await asyncio.sleep(5.0)
                        return b"", b""

                    def kill(self):
                        killed.append(True)
                        self.returncode = -9

                    async def wait(self):
                        return -9

                async def _fake_exec(*_a, **_kw):
                    return _SlowProc()

                fake_jpg = b"\xff\xd8\xff" + (b"\x11" * 1600)
                with mock.patch.object(study.Path, "is_file", return_value=True), mock.patch.object(
                    study.asyncio, "create_subprocess_exec", side_effect=_fake_exec
                ):
                    res = asyncio.run(study.Companion._is_pitch_black_jpeg(fake_jpg))
                self.assertFalse(res)
                self.assertEqual(killed, [True])

        # 5b) Admin _communicate_bounded on storage_cleanup, backup import bluetooth/airplay/brightness sync & qwJwtDirty
        adm_p = _resolve_file("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        adm_src = adm_p.read_text(encoding="utf-8")
        self.assertIn("out_b, _ = await _communicate_bounded(proc, None, 12.0)", adm_src)
        self.assertIn("('/api/bluetooth', {'enabled': cc['bluetooth']}, 4.0)", adm_src)
        self.assertIn("('/api/airplay', {'enabled': cc['airplay']}, 18.0)", adm_src)
        self.assertIn("('/api/brightness', {'level': max(0, min(100, int(cc['brightness'])))}, 2.0)", adm_src)

        adm_html = _resolve_file("/usr/local/share/thinksmart-admin/index.html", "admin/web/index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("let qwJwtDirty = false;", adm_html)
        self.assertIn("if (!qwJwtDirty && !$('qwJwtBox').contains(document.activeElement))", adm_html)

        # 5c) Monitor _has_configured_nezha skips placeholder nezha.example.com when unconfigured
        mon_p = _resolve_file("/usr/local/bin/thinksmart-monitor.py", "monitor/thinksmart-monitor.py")
        mon_src = mon_p.read_text(encoding="utf-8")
        self.assertIn("def _has_configured_nezha(self) -> bool:", mon_src)
        self.assertIn("and self._has_configured_nezha():", mon_src)
        if sys.version_info >= (3, 10):
            with tempfile.TemporaryDirectory() as td:
                with mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop("NEZHA_HOST", None)
                    os.environ.pop("NEZHA_WS_URL", None)
                    mon_mod = _load_mod("ts_mon_r19", mon_p)
                    m_obj = object.__new__(mon_mod.Monitor)
                    m_obj._override_cfg_path = pathlib.Path(td) / "missing.json"
                    m_obj._override_checked = 0.0
                    m_obj._override_sig = None
                    m_obj._override_cfg = {}
                    m_obj._eff_override_tuple = None
                    self.assertFalse(m_obj._has_configured_nezha())

                    cfg_f = pathlib.Path(td) / "override.json"
                    cfg_f.write_text(json.dumps({"nezha_host": "status.internal.test"}), encoding="utf-8")
                    m_obj2 = object.__new__(mon_mod.Monitor)
                    m_obj2._override_cfg_path = cfg_f
                    m_obj2._override_checked = 0.0
                    m_obj2._override_sig = None
                    m_obj2._override_cfg = {}
                    m_obj2._eff_override_tuple = None
                    self.assertTrue(m_obj2._has_configured_nezha())

        # 5d) Intercom _pub_msg preserves transcript & no_speech for handle_message_voice + 52s mobile tutor timeout
        ic_p = _resolve_file("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")
        ic_src = ic_p.read_text(encoding="utf-8")
        self.assertIn('out["message"] = _pub_msg(m)', ic_src)
        self.assertIn("timeout=_ah.ClientTimeout(total=52 if body is not None else 20)", ic_src)
        if sys.version_info >= (3, 10):
            ic_mod = _load_mod("ts_ic_r19", ic_p)
            pub_fn = ic_mod._pub_msg
        else:
            import ast as _ast, math as _math
            tree = _ast.parse(ic_src)
            fn_node = next(n for n in tree.body if isinstance(n, _ast.FunctionDef) and n.name == "_pub_msg")
            ns = {"math": _math}
            exec(compile(_ast.Module(body=[fn_node], type_ignores=[]), str(ic_p), "exec"), ns)
            pub_fn = ns["_pub_msg"]
        pm = pub_fn(
            {
                "id": "a1b2c3d4e5f6",
                "text": "",
                "at": 1700000000,
                "read_at": None,
                "kind": "voice",
                "duration": 3.2,
                "who": "妈妈",
                "transcript": "记得喝水",
                "no_speech": True,
            }
        )
        self.assertEqual(pm["transcript"], "记得喝水")
        self.assertTrue(pm["no_speech"])


if __name__ == "__main__":
    unittest.main()

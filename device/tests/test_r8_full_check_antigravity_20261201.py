#!/opt/thinksmart-addons/venv/bin/python
"""Round 8 full-stack regression tests (2026-12-01 Antigravity).

Hermetic, zero-audio, zero-display-wake, zero-live-state-mutation suite covering:
1. XiaoZhi Hub Dialogue.getMessages empty tool_calls / None content normalization, and
   OpenAILLM deferred _http_client close when active streams are in flight + None content guard.
2. XiaoZhi Hub chat_history.load turn-boundary trimming, ChatDB.set_memory(verify_ids=...)
   concurrent row-deletion race rejection, and pending_summary turn-boundary batch cut.
3. XiaoZhi Hub AdminHandler._decode_tts_http_bytes & IndexStreamTTS HTTP 200 JSON/HTML/XML
   error-body rejection, _kiosk_reload staged selected_module commit + live _apply_intent sync,
   clear_command abort non-fallthrough, and connection.py sentence_id / _speak_ok_fallback /
   _check_timeout speaking-activity guards.
4. XiaoZhi Hub play_music sleep-timer cancel / default-timer routing and web_search conn-scoped
   city propagation into _amap_geocode_poi / _search_amap_poi / _search_metaso.
5. Intercom renderAlarms ringing object / Chinese missed kind / non-duplicated '后' suffix,
   Kiosk welcome.html 64-hex PSK & 63-byte UTF-8 passphrase truncation, Client settings.js
   unconditional take(j), Client AirPlay startup preference reconciliation & 'ThinkSmart' name,
   install.sh AirPlay/blanker guards, and sbin bytecode suppression.
6. Admin _merge_keep_secrets nested dict secret preservation (keeping R6 failover contract),
   inspect_backup_archive './' root tar member support, restore_backup_archive mid-write
   transactional rollback & passwordless WanGate disable, news default URL normalization,
   and save_settings_llm base-config default shadowing.
7. Tutor is_essay_critique_request dictation/CoWrite non-misclassification in diagnose_draft,
   Home convert_calendar_preview next_yearly_lunar_label, QQMusic cloudRefresh playlist sync,
   Monitor _reload_traffic_ledger_if_changed dirty-flag reset on external edit, Monitor/Overlay
   UI guards, and Mac-companion speech_text 24h+AM/PM guard + manage.sh vision-llm plist sync.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import gzip
import hashlib
import importlib.util
import io
import json
import os
import sqlite3
import sys
import tarfile
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _ensure_optional_stubs() -> None:
    try:
        import aiohttp  # noqa: F401
    except ModuleNotFoundError:
        class _HTTPExc(Exception):
            status = 500

            def __init__(self, *args, **kwargs):
                super().__init__(*args)
                self.headers = kwargs.get("headers") or {}
                self.text = kwargs.get("text", "")

        class _Response:
            def __init__(self, body=b"", status=200, headers=None, content_type=None, text=None, **_kw):
                self.body = body if text is None else text.encode("utf-8")
                self.status = status
                self.headers = dict(headers or {})
                self.content_type = content_type
                self.cookies = {}

            def set_cookie(self, k, v, **kw):
                self.cookies[k] = (v, kw)

            def del_cookie(self, k, **kw):
                self.cookies.pop(k, None)

        web_mod = types.ModuleType("aiohttp.web")
        web_mod.middleware = lambda fn: fn
        web_mod.AppKey = lambda name, _tp=None: name
        web_mod.HTTPException = _HTTPExc
        web_mod.HTTPNotFound = type("HTTPNotFound", (_HTTPExc,), {"status": 404})
        web_mod.Response = _Response
        web_mod.json_response = lambda data=None, status=200, headers=None, **_kw: _Response(
            body=json.dumps(data or {}).encode("utf-8"), status=status, headers=headers, content_type="application/json"
        )
        for attr in ("Application", "StreamResponse", "FileResponse", "WebSocketResponse", "HTTPFound", "HTTPPermanentRedirect"):
            setattr(web_mod, attr, type(attr, (), {"__init__": lambda self, *a, **kw: None}))
        aio_mod = types.ModuleType("aiohttp")
        aio_mod.web = web_mod
        aio_mod.WSMsgType = types.SimpleNamespace(TEXT=1, BINARY=2, CLOSE=8, CLOSED=257, ERROR=258)
        aio_mod.ClientTimeout = lambda **kw: types.SimpleNamespace(**kw)
        for attr in ("ClientSession", "ClientError", "ClientPayloadError", "ClientConnectorError", "ClientConnectorSSLError", "TCPConnector"):
            setattr(aio_mod, attr, type(attr, (Exception if "Error" in attr else object,), {"__init__": lambda self, *a, **kw: None}))
        sys.modules["aiohttp"] = aio_mod
        sys.modules["aiohttp.web"] = web_mod
        yarl_mod = types.ModuleType("yarl")
        yarl_mod.URL = str
        sys.modules.setdefault("yarl", yarl_mod)

    try:
        import yaml  # noqa: F401
    except ModuleNotFoundError:
        yaml_mod = types.ModuleType("yaml")
        yaml_mod.safe_load = lambda s: json.loads(s.read() if hasattr(s, "read") else str(s)) if str(s).strip().startswith("{") else {}
        yaml_mod.safe_dump = lambda d, **kw: json.dumps(d, ensure_ascii=False)
        yaml_mod.load = lambda s, Loader=None: yaml_mod.safe_load(s)
        yaml_mod.SafeLoader = object
        yaml_mod.YAMLError = ValueError
        sys.modules["yaml"] = yaml_mod

    if not hasattr(hashlib, "scrypt"):
        hashlib.scrypt = lambda password, *, salt, n=16384, r=8, p=1, maxmem=0, dklen=32: hashlib.pbkdf2_hmac(
            "sha256", password, salt, 1000, dklen=dklen
        )


_ensure_optional_stubs()

REPO_ROOT = Path(__file__).resolve().parents[2]
ON_REPO = (REPO_ROOT / "device" / "install.sh").is_file()


def _p(repo_rel: str, dev_abs: str, dev_alt: str | None = None) -> Path:
    rp = REPO_ROOT / repo_rel
    if rp.exists():
        return rp
    dp = Path(dev_abs)
    if dp.exists() or not dev_alt:
        return dp
    return Path(dev_alt)


PATHS = {
    "hub_root": _p("device/xiaozhi-hub/main/xiaozhi-server", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server"),
    "dialogue": _p("device/xiaozhi-hub/main/xiaozhi-server/core/utils/dialogue.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/utils/dialogue.py"),
    "openai_llm": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/llm/openai/openai.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/llm/openai/openai.py"),
    "chat_history": _p("device/xiaozhi-hub/main/xiaozhi-server/core/agent/chat_history.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/agent/chat_history.py"),
    "connection": _p("device/xiaozhi-hub/main/xiaozhi-server/core/connection.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/connection.py"),
    "doubao_asr": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/asr/doubao_stream.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/asr/doubao_stream.py"),
    "admin_handler": _p("device/xiaozhi-hub/main/xiaozhi-server/core/admin/admin_handler.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/admin/admin_handler.py"),
    "index_tts": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/tts/index_stream.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tts/index_stream.py"),
    "clear_cmd": _p("device/xiaozhi-hub/main/xiaozhi-server/core/agent/clear_command.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/agent/clear_command.py"),
    "call_names": _p("device/xiaozhi-hub/main/xiaozhi-server/core/agent/call_names.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/agent/call_names.py"),
    "listen_hdl": _p("device/xiaozhi-hub/main/xiaozhi-server/core/handle/textHandler/listenMessageHandler.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/handle/textHandler/listenMessageHandler.py"),
    "intent_hdl": _p("device/xiaozhi-hub/main/xiaozhi-server/core/handle/intentHandler.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/handle/intentHandler.py"),
    "web_search": _p("device/xiaozhi-hub/main/xiaozhi-server/plugins_func/functions/web_search.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/plugins_func/functions/web_search.py"),
    "play_music": _p("device/xiaozhi-hub/main/xiaozhi-server/plugins_func/functions/play_music.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/plugins_func/functions/play_music.py"),
    "intercom_py": _p("device/intercom/thinksmart-intercom.py", "/usr/local/bin/thinksmart-intercom.py"),
    "welcome_html": _p("device/kiosk/web/welcome.html", "/usr/local/share/thinksmart-kiosk/welcome.html"),
    "client_settings_js": _p("device/xiaozhi-client/web/v2/settings.js", "/opt/thinksmart/client/1.0.0-self/web/v2/settings.js"),
    "client_app_py": _p("device/xiaozhi-client/thinksmart_client/app.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/app.py"),
    "client_net_ctl": _p("device/xiaozhi-client/thinksmart_client/net_ctl.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/net_ctl.py"),
    "client_app_js": _p("device/xiaozhi-client/web/v2/app.js", "/opt/thinksmart/client/1.0.0-self/web/v2/app.js"),
    "admin_py": _p("device/admin/thinksmart-admin.py", "/usr/local/bin/thinksmart-admin.py"),
    "admin_html": _p("device/admin/web/index.html", "/usr/local/share/thinksmart-admin/index.html"),
    "tutor_py": _p("device/tutor/thinksmart-tutor.py", "/usr/local/bin/thinksmart-tutor.py"),
    "home_py": _p("device/home/thinksmart-home.py", "/usr/local/bin/thinksmart-home.py"),
    "home_html": _p("device/home/web/index.html", "/usr/local/share/thinksmart-home/index.html"),
    "qqmusic_html": _p("device/qqmusic/web/index.html", "/usr/local/share/thinksmart-qqmusic/index.html"),
    "monitor_py": _p("device/monitor/thinksmart-monitor.py", "/usr/local/bin/thinksmart-monitor.py"),
    "monitor_html": _p("device/monitor/web/index.html", "/usr/local/share/thinksmart-monitor/index.html"),
    "overlay_js": _p("device/monitor/web/home_overlay.js", "/usr/local/share/thinksmart-monitor/home_overlay.js"),
    "sbin_backup": _p("device/system/sbin/thinksmart-backup", "/usr/local/sbin/thinksmart-backup"),
    "sbin_update": _p("device/system/sbin/thinksmart-update", "/usr/local/sbin/thinksmart-update"),
    "sbin_review": _p("device/system/sbin/thinksmart-review", "/usr/local/sbin/thinksmart-review"),
    "sbin_search": _p("device/system/sbin/thinksmart-set-search-keys", "/usr/local/sbin/thinksmart-set-search-keys"),
}


def _load_file_mod(name: str, path: Path):
    src = path.read_text(encoding="utf-8")
    if sys.version_info < (3, 10) and "from __future__ import annotations" not in src[:512]:
        lines = src.splitlines(keepends=True)
        ins = 1 if (lines and lines[0].startswith("#!")) else 0
        while ins < len(lines) and (lines[ins].strip().startswith("#") or not lines[ins].strip()):
            ins += 1
        if ins < len(lines) and lines[ins].lstrip().startswith(('"""', "'''")):
            q = lines[ins].lstrip()[:3]
            if lines[ins].lstrip().count(q) < 2:
                ins += 1
                while ins < len(lines) and q not in lines[ins]:
                    ins += 1
            ins += 1
        lines.insert(ins, "from __future__ import annotations\n")
        src = "".join(lines)
    mod = types.ModuleType(name)
    mod.__file__ = str(path)
    mod.__package__ = name.rpartition(".")[0]
    sys.modules[name] = mod
    exec(compile(src, str(path), "exec"), mod.__dict__)
    return mod


class _HubImportEnv:
    """Temporarily expose XiaoZhi Hub modules cleanly and restore sys.path/sys.modules on exit."""

    def __enter__(self):
        self._orig_path = list(sys.path)
        self._orig_mods = dict(sys.modules)
        hub_str = str(PATHS["hub_root"])
        if hub_str not in sys.path:
            sys.path.insert(0, hub_str)
        py_ver_tag = f"python{sys.version_info.major}.{sys.version_info.minor}"
        hub_sp = Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/.venv/lib") / py_ver_tag / "site-packages"
        if hub_sp.is_dir() and str(hub_sp) not in sys.path:
            sys.path.append(str(hub_sp))
        try:
            import loguru  # noqa: F401
        except ImportError:
            lg = types.SimpleNamespace(
                bind=lambda **kw: lg,
                info=lambda *a, **kw: None,
                warning=lambda *a, **kw: None,
                error=lambda *a, **kw: None,
                debug=lambda *a, **kw: None,
            )
            cfg_pkg = types.ModuleType("config")
            cfg_pkg.__path__ = [str(PATHS["hub_root"] / "config")]
            cfg_log = types.ModuleType("config.logger")
            cfg_log.setup_logging = lambda: lg
            cfg_log.create_connection_logger = lambda *a, **kw: lg
            cfg_log.build_module_string = lambda *a, **kw: ""
            sys.modules.setdefault("config", cfg_pkg)
            sys.modules["config.logger"] = cfg_log
        try:
            import openai  # noqa: F401
        except ImportError:
            oa_mod = types.ModuleType("openai")
            oa_mod.OpenAI = type("OpenAI", (), {"__init__": lambda self, **kw: None})
            oa_types = types.ModuleType("openai.types")
            oa_types.CompletionUsage = object
            sys.modules["openai"] = oa_mod
            sys.modules["openai.types"] = oa_types
        try:
            import httpx  # noqa: F401
        except ImportError:
            hx = types.ModuleType("httpx")
            hx.Timeout = lambda *a, **kw: (a, kw)
            hx.Limits = lambda **kw: kw
            hx.Client = type("Client", (), {"__init__": lambda self, **kw: None, "close": lambda self: None})
            hx.AsyncClient = type("AsyncClient", (), {"__init__": lambda self, **kw: None})
            hx.Response = object
            sys.modules["httpx"] = hx
        try:
            import requests  # noqa: F401
        except ImportError:
            rq = types.ModuleType("requests")
            rq.RequestException = Exception
            rq.Session = type("Session", (), {"__init__": lambda self: None})
            sys.modules["requests"] = rq
        try:
            import ruamel.yaml  # noqa: F401
        except ImportError:
            rm_pkg = types.ModuleType("ruamel")
            rm_yaml = types.ModuleType("ruamel.yaml")
            rm_yaml.YAML = type("YAML", (), {"__init__": lambda self, *a, **kw: None, "load": lambda self, s: {}, "dump": lambda self, d, s: None})
            rm_comments = types.ModuleType("ruamel.yaml.comments")
            rm_comments.CommentedMap = dict
            rm_comments.CommentedSeq = list
            sys.modules["ruamel"] = rm_pkg
            sys.modules["ruamel.yaml"] = rm_yaml
            sys.modules["ruamel.yaml.comments"] = rm_comments
        try:
            import numpy  # noqa: F401
        except ImportError:
            np_mod = types.ModuleType("numpy")
            np_mod.ndarray = object
            np_mod.int16 = "int16"
            np_mod.float32 = "float32"
            np_mod.zeros = lambda n, dtype=None: [0] * (n if isinstance(n, int) else n[0])
            np_mod.linspace = lambda a, b, n, endpoint=True, dtype=None: [0.0] * int(n)
            sys.modules["numpy"] = np_mod
        try:
            import jinja2  # noqa: F401
        except ImportError:
            jj_mod = types.ModuleType("jinja2")
            jj_mod.Template = type("Template", (), {"__init__": lambda self, *a, **kw: None, "render": lambda self, **kw: ""})
            sys.modules["jinja2"] = jj_mod
        try:
            import opuslib_next  # noqa: F401
        except ImportError:
            op_mod = types.ModuleType("opuslib_next")
            op_mod.APPLICATION_AUDIO = 2049
            op_mod.APPLICATION_VOIP = 2048
            op_mod.Encoder = type("Encoder", (), {"__init__": lambda self, *a, **kw: None})
            op_mod.Decoder = type("Decoder", (), {"__init__": lambda self, *a, **kw: None})
            sys.modules["opuslib_next"] = op_mod
        try:
            from core.utils import util as _hub_util  # noqa: F401
        except Exception:
            import core.utils  # noqa: F401
            util_stub = types.ModuleType("core.utils.util")
            util_stub.check_model_key = lambda *a, **kw: ""
            util_stub.get_local_ip = lambda: "127.0.0.1"
            util_stub.decode_audio_bytes = lambda raw, fmt, sr: b"\x00\x01" * 300 if fmt == "wav" and len(raw) > 44 else b""
            util_stub.remove_punctuation_and_length = lambda s: (len(s), s)
            util_stub.get_system_error_response = lambda cfg: "busy"
            sys.modules["core.utils.util"] = util_stub
        return self

    def __exit__(self, exc_type, exc, tb):
        sys.path[:] = self._orig_path
        for k in list(sys.modules):
            if k not in self._orig_mods:
                sys.modules.pop(k, None)
        for k, v in self._orig_mods.items():
            sys.modules[k] = v


class Round8FullCheckTest(unittest.TestCase):
    def test_01_hub_dialogue_and_openai_shutdown_normalize(self):
        with _HubImportEnv():
            from core.utils.dialogue import Dialogue, Message

            dlg = Dialogue()
            out = []
            dlg.getMessages(Message(role="assistant", content=None, tool_calls=[]), out)
            dlg.getMessages(Message(role="tool", content=None, tool_call_id="call_1"), out)
            dlg.getMessages(Message(role="user", content=None), out)
            self.assertEqual(out[0], {"role": "assistant", "content": ""})
            self.assertNotIn("tool_calls", out[0])
            self.assertEqual(out[1], {"role": "tool", "tool_call_id": "call_1", "content": ""})
            self.assertEqual(out[2], {"role": "user", "content": ""})

            from core.providers.llm.openai.openai import LLMProvider

            norm = LLMProvider.normalize_dialogue([
                {"role": "user", "content": None},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "c1"}]},
                {"role": "assistant"},
            ])
            self.assertEqual(norm[0]["content"], "")
            self.assertIsNone(norm[1]["content"])
            self.assertEqual(norm[2]["content"], "")

            prov = LLMProvider.__new__(LLMProvider)
            prov._streams = {}
            prov._streams_lock = threading.Lock()
            prov._closing = False
            closed = []
            prov._http_client = types.SimpleNamespace(close=lambda: closed.append(True))

            s1 = object()
            prov._track("sess1", s1, on=True)
            prov.shutdown()
            # Active stream in flight -> must NOT close _http_client prematurely!
            self.assertEqual(closed, [])
            self.assertTrue(prov._closing)
            self.assertIsNotNone(prov._http_client)

            # Once active stream finishes, _track(..., on=False) closes _http_client cleanly.
            prov._track("sess1", s1, on=False)
            self.assertEqual(closed, [True])
            self.assertIsNone(prov._http_client)

    def test_02_hub_chat_history_turn_boundary_and_verify_ids(self):
        with tempfile.TemporaryDirectory() as td, _HubImportEnv():
            from core.agent import chat_history
            from core.utils.dialogue import Dialogue, Message

            old_db = chat_history._db
            try:
                db_path = Path(td) / "chat.db"
                store = chat_history.ChatDB(str(db_path))
                chat_history._db = store

                # Insert a mid-turn sequence where recent(limit=3) starts on 'tool' + 'assistant'
                store.insert("dev1", "DeepSeekLLM", "user", "第一问")
                store.insert("dev1", "DeepSeekLLM", "assistant", None, [{"id": "tc1", "type": "function", "function": {"name": "get_weather", "arguments": "{}"}}])
                store.insert("dev1", "DeepSeekLLM", "tool", "晴 25度", None, "tc1")
                store.insert("dev1", "DeepSeekLLM", "assistant", "今天晴天25度。")
                store.insert("dev1", "DeepSeekLLM", "user", "第二问")
                store.insert("dev1", "DeepSeekLLM", "assistant", "第二答")

                conn = types.SimpleNamespace(
                    device_id="dev1",
                    headers={},
                    config={"chat_history": {"enabled": True, "max_messages": 4, "max_tokens": 8000}},
                )
                dlg = Dialogue()
                dlg.put(Message(role="system", content="sys"))
                chat_history.load(conn, dlg, "DeepSeekLLM")
                roles = [m.role for m in dlg.dialogue if m.role != "system"]
                # recent(4) returned ['tool', 'assistant', 'user', 'assistant']; leading non-user rows stripped!
                self.assertEqual(roles, ["user", "assistant"])
                self.assertEqual(dlg.dialogue[-2].content, "第二问")

                # Verify R3 contract on Dialogue._ensure_tool_calls_complete remains intact
                dlg_r3 = Dialogue()
                dlg_r3.put(Message(role="assistant", content=None, tool_calls=[{"id": "k1", "type": "function", "function": {"name": "t", "arguments": "{}"}}]))
                dlg_r3.put(Message(role="tool", content="ok", tool_call_id="k1"))
                ensured = dlg_r3._ensure_tool_calls_complete(list(dlg_r3.dialogue))
                self.assertEqual(len(ensured), 2)

                # Test set_memory(verify_ids=...) rejects when a row was deleted mid-summary (single-model clear)
                id_m2_1 = store.insert("dev1", "OpenAILLM", "user", "将被清除的模型提问")
                id_m2_2 = store.insert("dev1", "OpenAILLM", "assistant", "将被清除的模型回答")
                mem0 = store.memory("dev1")
                store.clear_model("dev1", "OpenAILLM")
                ok_stale = store.set_memory(
                    "dev1",
                    "包含已清除对话的总结",
                    "summary",
                    expect_version=mem0["version"],
                    progress={"OpenAILLM": id_m2_2},
                    verify_ids=[id_m2_1, id_m2_2],
                )
                self.assertFalse(ok_stale)
                self.assertEqual(store.memory("dev1")["summary"], "")

                # Valid verify_ids succeeds
                rem_rows = store.recent("dev1", "DeepSeekLLM", 10)
                ok_valid = store.set_memory(
                    "dev1",
                    "有效总结",
                    "summary",
                    expect_version=mem0["version"],
                    progress={"DeepSeekLLM": rem_rows[-1]["id"]},
                    verify_ids=[r["id"] for r in rem_rows],
                )
                self.assertTrue(ok_valid)
                self.assertEqual(store.memory("dev1")["summary"], "有效总结")

                # Test pending_summary turn-boundary cut when batch > SUMMARY_BATCH
                store2 = chat_history.ChatDB(str(Path(td) / "chat2.db"))
                chat_history._db = store2
                for i in range(20):
                    store2.insert("dev2", "DeepSeekLLM", "user", f"问{i}")
                    store2.insert("dev2", "DeepSeekLLM", "assistant", None, [{"id": f"c{i}", "type": "function", "function": {"name": "f", "arguments": "{}"}}])
                    store2.insert("dev2", "DeepSeekLLM", "tool", f"果{i}", None, f"c{i}")
                    store2.insert("dev2", "DeepSeekLLM", "assistant", f"答{i}")
                # 80 rows total; window=2 leaves 78 rows (> SUMMARY_BATCH=40). Index 39 is 'assistant', 40 is 'user'.
                # Shift by 1 turn of 3 rows so index 40 lands mid-turn ('assistant' or 'tool')!
                store3 = chat_history.ChatDB(str(Path(td) / "chat3.db"))
                chat_history._db = store3
                store3.insert("dev3", "DeepSeekLLM", "user", "首问")
                store3.insert("dev3", "DeepSeekLLM", "assistant", "首答")
                for i in range(15):
                    store3.insert("dev3", "DeepSeekLLM", "user", f"问{i}")
                    store3.insert("dev3", "DeepSeekLLM", "assistant", None, [{"id": f"c{i}", "type": "function", "function": {"name": "f", "arguments": "{}"}}])
                    store3.insert("dev3", "DeepSeekLLM", "tool", f"果{i}", None, f"c{i}")
                    store3.insert("dev3", "DeepSeekLLM", "assistant", f"答{i}")
                p_batch, _ = chat_history.pending_summary("dev3", {"max_messages": 2, "max_tokens": 8000}, {"LLM": {}})
                self.assertLessEqual(len(p_batch), chat_history.SUMMARY_BATCH)
                self.assertGreater(len(p_batch), 0)
                # Last message in cut batch must be 'assistant' (end of complete turn), NOT tool_calls/tool!
                self.assertEqual(p_batch[-1]["role"], "assistant")
                self.assertIsNone(p_batch[-1]["tool_calls"])
                store3._conn.close()
                store2._conn.close()
                store._conn.close()
            finally:
                chat_history._db = old_db

    def test_03_hub_admin_tts_clear_abort_and_connection_guards(self):
        with _HubImportEnv():
            try:
                if sys.version_info < (3, 10):
                    raise ImportError("use ast fallback on py3.9")
                from core.admin.admin_handler import AdminHandler
            except Exception:
                import ast
                ah_ast = ast.parse(PATHS["admin_handler"].read_text(encoding="utf-8"), str(PATHS["admin_handler"]))
                fn_node = next(
                    n for n in ast.walk(ah_ast)
                    if isinstance(n, ast.FunctionDef) and n.name == "_decode_tts_http_bytes"
                )
                fn_node.decorator_list = []
                mod_node = ast.Module(body=[fn_node], type_ignores=[])
                ast.fix_missing_locations(mod_node)
                ns = {"KIOSK_TTS_RATE": 24000}
                exec(compile(mod_node, str(PATHS["admin_handler"]), "exec"), ns)
                AdminHandler = types.SimpleNamespace(_decode_tts_http_bytes=ns["_decode_tts_http_bytes"])

            # >= 400 bytes JSON / HTML error body on HTTP 200 must NOT be decoded as raw PCM static!
            json_err = (b'{"error":"upstream overload","detail":"' + b"x" * 500 + b'"}')
            html_err = (b"<html><body><h1>502 Bad Gateway</h1>" + b" " * 500 + b"</body></html>")
            raw_pcm = b"\x00\x01" * 300
            self.assertEqual(AdminHandler._decode_tts_http_bytes(json_err, "application/json; charset=utf-8"), b"")
            self.assertEqual(AdminHandler._decode_tts_http_bytes(html_err, "text/html"), b"")
            self.assertEqual(len(AdminHandler._decode_tts_http_bytes(raw_pcm, "application/octet-stream")), 600)

            # clear_command: abort during send_stt_message must NOT set chat_clear_asked or fall through to LLM
            from core.agent import clear_command

            fake_conn = types.SimpleNamespace(
                tts=object(),
                sentence_id="old",
                client_abort=False,
                chat_clear_asked=0,
                logger=types.SimpleNamespace(bind=lambda **kw: types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)),
            )

            async def _fake_stt(c, _txt):
                c.client_abort = True  # user interrupted while STT message was being sent

            fake_send_mod = types.ModuleType("core.handle.sendAudioHandle")
            fake_send_mod.send_stt_message = _fake_stt
            with mock.patch.dict(sys.modules, {"core.handle.sendAudioHandle": fake_send_mod}):
                ret = asyncio.run(clear_command.handle(fake_conn, "清空聊天记录"))
            self.assertIsNone(ret)
            self.assertEqual(fake_conn.chat_clear_asked, 0)

            # Verify source contracts in connection.py, index_stream.py, admin_handler.py, doubao_stream.py, listenMessageHandler.py, intentHandler.py
            conn_src = PATHS["connection"].read_text(encoding="utf-8")
            self.assertIn("active_llm = self._active_turn_llm = self.llm", conn_src)
            self.assertIn('used_dlg = getattr(self, "_active_turn_dlg", None) or pinned_dlg', conn_src)
            self.assertIn("def _speak_ok_fallback(self, sentence_id):", conn_src)
            self.assertIn('getattr(self, "client_is_speaking", False)', conn_src)

            adm_h_src = PATHS["admin_handler"].read_text(encoding="utf-8")
            self.assertIn('"selected_module"', adm_h_src)
            self.assertIn("reconcile_online", adm_h_src)
            self.assertIn("mac_failover.backup_tts_pcm_sync(text, KIOSK_TTS_RATE)", adm_h_src)
            self.assertIn("llm_router._apply_intent(conn, cur_m, live=True)", adm_h_src)

            idx_src = PATHS["index_tts"].read_text(encoding="utf-8")
            self.assertGreaterEqual(idx_src.count("BAD_CTYPE"), 3)

            db_asr_src = PATHS["doubao_asr"].read_text(encoding="utf-8")
            self.assertIn("conn.client_voice_stop = False", db_asr_src)
            self.assertIn("and not self.asr_ws", db_asr_src)

            cn_src = PATHS["call_names"].read_text(encoding="utf-8")
            self.assertIn("speak_txt(conn, reply, sentence_id=sid)", cn_src)
            self.assertGreaterEqual(cn_src.count("turn_gen.stale(conn, gen)"), 3)

    def test_04_hub_play_music_sleep_cancel_and_web_search_city(self):
        with _HubImportEnv():
            pm = _load_file_mod("ts_r8_play_music", PATHS["play_music"])
            calls = []

            def _fake_api_post(path, payload):
                calls.append((path, payload))
                if payload.get("cancel"):
                    return {"ok": True, "message": "已取消定时关闭"}
                return {"ok": True, "message": f"好的，{payload.get('minutes')} 分钟后停止"}

            with mock.patch.object(pm, "_api_post", side_effect=_fake_api_post):
                r1 = asyncio.run(pm.play_music(None, song_name="取消定时"))
                r2 = asyncio.run(pm.play_music(None, song_name="timer", sleep_minutes=0))
                r3 = asyncio.run(pm.play_music(None, song_name="关闭定时关闭"))
                r4 = asyncio.run(pm.play_music(None, song_name="timer"))

            self.assertEqual(calls[0], ("/api/music/sleep", {"cancel": True}))
            self.assertEqual(r1.response, "已取消定时关闭")
            self.assertEqual(calls[1], ("/api/music/sleep", {"cancel": True}))
            self.assertEqual(r2.response, "已取消定时关闭")
            self.assertEqual(calls[2], ("/api/music/sleep", {"cancel": True}))
            self.assertEqual(r3.response, "已取消定时关闭")
            self.assertEqual(calls[3], ("/api/music/sleep", {"minutes": 30, "fade": 300}))
            self.assertIn("30", r4.response)

            ws_src = PATHS["web_search"].read_text(encoding="utf-8")
            self.assertIn("city = city or _default_local_city(conn)", ws_src)
            self.assertIn("default_city = _default_local_city(conn)", ws_src)
            self.assertIn("local_city = _default_local_city(conn)", ws_src)

    def test_05_client_intercom_kiosk_settings_and_sbin_guards(self):
        ic_src = PATHS["intercom_py"].read_text(encoding="utf-8")
        self.assertIn("const rInfo = (alData.ringing && typeof alData.ringing === 'object') ? alData.ringing : (alData.ringing_info || {});", ic_src)
        self.assertIn("m.label || kLbl[m.kind] || m.kind || '闹钟'", ic_src)
        self.assertIn("String(it.in).endsWith('后') ? '约 ' + it.in : '约 ' + it.in + ' 后'", ic_src)

        welcome_src = PATHS["welcome_html"].read_text(encoding="utf-8")
        self.assertIn("let maxBytes = /^[0-9a-fA-F]+$/.test(v) ? 64 : 63;", welcome_src)
        self.assertIn("enc.encode(v).length > maxBytes", welcome_src)

        set_js = PATHS["client_settings_js"].read_text(encoding="utf-8")
        self.assertIn("const inflightVals = {};", set_js)
        self.assertIn("      take(j);\n", set_js)
        self.assertNotIn("if (!pending[part]) take(j);", set_js)
        self.assertLess(set_js.index("delete inflightVals[part];"), set_js.index("paint();", set_js.index("delete inflightVals[part];")))

        app_py_src = PATHS["client_app_py"].read_text(encoding="utf-8")
        self.assertIn("async def _init_airplay(self):", app_py_src)
        self.assertIn("self._airplay_pref = cfg.get('airplay') if isinstance(cfg.get('airplay'), bool) else None", app_py_src)
        self.assertIn("'name': 'ThinkSmart'", PATHS["client_net_ctl"].read_text(encoding="utf-8"))
        self.assertIn("const devName = ap.name || 'ThinkSmart';", PATHS["client_app_js"].read_text(encoding="utf-8"))

        for sb_key in ("sbin_backup", "sbin_update", "sbin_review", "sbin_search"):
            sb_txt = PATHS[sb_key].read_text(encoding="utf-8")
            self.assertIn("sys.dont_write_bytecode = True", sb_txt, sb_key)
            self.assertIn("PYTHONDONTWRITEBYTECODE", sb_txt, sb_key)
        self.assertIn("os.path.lexists(tmp)", PATHS["sbin_backup"].read_text(encoding="utf-8"))

        if ON_REPO:
            inst_src = (REPO_ROOT / "device" / "install.sh").read_text(encoding="utf-8")
            self.assertIn(".blanker-restarting", inst_src)
            self.assertIn("HAD_AIRPLAY_WANT", inst_src)
            self.assertIn('root / "system/sbin/thinksmart-update"', inst_src)

    def test_06_admin_backup_secrets_rollback_news_and_llm_clear(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            env_patch = {
                "ADMIN_STATE": str(td_p / "admin"),
                "ADMIN_HOME_STATE": str(td_p / "home"),
                "ADMIN_STUDY_STATE": str(td_p / "study"),
                "ADMIN_TUTOR_STATE": str(td_p / "tutor"),
                "ADMIN_MONITOR_STATE": str(td_p / "monitor"),
                "ADMIN_QQ_CFG_DIR": str(td_p / "qqmusic"),
                "ADMIN_QW_CFG_DIR": str(td_p / "qweather"),
                "ADMIN_CLIENT_CFG": str(td_p / "client" / "config.json"),
                "ADMIN_HUB_DIR": str(td_p / "hub"),
            }
            for d_sub in ("admin", "home", "study", "tutor", "monitor", "qqmusic", "qweather", "client", "hub/data"):
                (td_p / d_sub).mkdir(parents=True, exist_ok=True)

            with mock.patch.dict(os.environ, env_patch):
                adm = _load_file_mod("ts_r8_admin_mod", PATHS["admin_py"])
                try:
                    # 1) _merge_keep_secrets preserves nested dict secrets even when outer dict key is missing in sanitized doc
                    merged_sec = adm._merge_keep_secrets(
                        {"LLM": {"DeepSeekLLM": {"model_name": "deepseek-chat", "api_key": ""}}},
                        {
                            "LLM": {"DeepSeekLLM": {"model_name": "old", "api_key": "sk-live-secret-123456"}},
                            "custom_oauth": {"nested": {"access_token": "tok-keep-999", "plain": "ignored"}},
                        },
                    )
                    self.assertEqual(merged_sec["LLM"]["DeepSeekLLM"]["api_key"], "sk-live-secret-123456")
                    self.assertEqual(merged_sec["custom_oauth"]["nested"]["access_token"], "tok-keep-999")
                    self.assertNotIn("plain", merged_sec["custom_oauth"]["nested"])

                    # 2) inspect_backup_archive accepts './' root directory member (tar -czf archive.tar.gz -C dir .)
                    home_cfg_data = (json.dumps({"city": "杭州"}, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                    man_obj = {
                        "format": adm.BACKUP_FORMAT,
                        "mode": "sanitized",
                        "created_at": "2026-12-01T00:00:00Z",
                        "file_count": 1,
                        "files": [{
                            "arc": "home/config.json",
                            "module": "home",
                            "size": len(home_cfg_data),
                            "sha256": hashlib.sha256(home_cfg_data).hexdigest(),
                        }],
                    }
                    man_bytes = json.dumps(man_obj, ensure_ascii=False).encode("utf-8")
                    buf = io.BytesIO()
                    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
                        with tarfile.open(fileobj=gz, mode="w") as tf:
                            ti_root = tarfile.TarInfo("./")
                            ti_root.type = tarfile.DIRTYPE
                            ti_root.mode = 0o755
                            tf.addfile(ti_root)
                            for nm, b_data in (("./BACKUP_MANIFEST.json", man_bytes), ("./home/config.json", home_cfg_data)):
                                ti = tarfile.TarInfo(nm)
                                ti.size = len(b_data)
                                ti.mode = 0o600
                                tf.addfile(ti, io.BytesIO(b_data))
                    dot_archive = buf.getvalue()
                    inspected_man, _ = adm.inspect_backup_archive(dot_archive)
                    self.assertEqual(inspected_man["file_count"], 1)

                    # 3) restore_backup_archive rolls back first file if second file write raises mid-loop!
                    orig_home = {"city": "深圳"}
                    adm.write_private_json(adm.HOME_STATE / "config.json", orig_home)
                    study_data = (json.dumps({"auto_off_hours": 2}, ensure_ascii=False) + "\n").encode("utf-8")
                    man2 = {
                        "format": adm.BACKUP_FORMAT,
                        "mode": "sanitized",
                        "created_at": "2026-12-01T00:00:00Z",
                        "file_count": 2,
                        "files": [
                            {
                                "arc": "home/config.json",
                                "module": "home",
                                "size": len(home_cfg_data),
                                "sha256": hashlib.sha256(home_cfg_data).hexdigest(),
                            },
                            {
                                "arc": "study/config.json",
                                "module": "study",
                                "size": len(study_data),
                                "sha256": hashlib.sha256(study_data).hexdigest(),
                            },
                        ],
                    }
                    man2_b = json.dumps(man2, ensure_ascii=False).encode("utf-8")
                    buf2 = io.BytesIO()
                    with gzip.GzipFile(fileobj=buf2, mode="wb") as gz:
                        with tarfile.open(fileobj=gz, mode="w") as tf:
                            for nm, b_data in (("BACKUP_MANIFEST.json", man2_b), ("home/config.json", home_cfg_data), ("study/config.json", study_data)):
                                ti = tarfile.TarInfo(nm)
                                ti.size = len(b_data)
                                tf.addfile(ti, io.BytesIO(b_data))
                    real_write = adm._atomic_write_target
                    call_n = [0]

                    def _boom_on_second(target, data, mode):
                        call_n[0] += 1
                        if call_n[0] == 2:
                            raise OSError("simulated disk full on second file")
                        return real_write(target, data, mode)

                    with mock.patch.object(adm, "_atomic_write_target", side_effect=_boom_on_second):
                        with self.assertRaises(OSError):
                            adm.restore_backup_archive(buf2.getvalue(), preserve_secrets=True)
                    # home/config.json MUST have rolled back to '深圳', and study/config.json MUST not exist!
                    self.assertEqual(adm.read_json(adm.HOME_STATE / "config.json", {}), orig_home)
                    self.assertFalse((adm.STUDY_STATE / "config.json").exists())

                    # 4) Restoring passwordless auth.json disables WanGate automatically
                    adm.WanGate(adm.STATE_DIR).set_enabled(True)
                    self.assertTrue(adm.WanGate(adm.STATE_DIR).enabled())
                    empty_auth = b"{}\n"
                    man3 = {
                        "format": adm.BACKUP_FORMAT,
                        "mode": "full",
                        "created_at": "2026-12-01T00:00:00Z",
                        "file_count": 1,
                        "files": [{
                            "arc": "admin/auth.json",
                            "module": "admin",
                            "size": len(empty_auth),
                            "sha256": hashlib.sha256(empty_auth).hexdigest(),
                        }],
                    }
                    man3_b = json.dumps(man3, ensure_ascii=False).encode("utf-8")
                    buf3 = io.BytesIO()
                    with gzip.GzipFile(fileobj=buf3, mode="wb") as gz:
                        with tarfile.open(fileobj=gz, mode="w") as tf:
                            for nm, b_data in (("BACKUP_MANIFEST.json", man3_b), ("admin/auth.json", empty_auth)):
                                ti = tarfile.TarInfo(nm)
                                ti.size = len(b_data)
                                tf.addfile(ti, io.BytesIO(b_data))
                    adm.restore_backup_archive(buf3.getvalue(), preserve_secrets=False)
                    self.assertFalse(adm.WanGate(adm.STATE_DIR).enabled())
                finally:
                    sys.modules.pop("ts_r8_admin_mod", None)

        adm_src = PATHS["admin_py"].read_text(encoding="utf-8")
        self.assertIn("https://newsnow.busiyi.world/api/s?id=", adm_src)
        self.assertIn("def _clear_llm_opt(entry_name: str, field: str) -> dict:", adm_src)
        adm_html = PATHS["admin_html"].read_text(encoding="utf-8")
        self.assertIn("cfgUi.pvLoading = true;", adm_html)
        self.assertIn("cfgUi.studyPvLoading = true;", adm_html)
        self.assertIn("cfgUi.alarmPvLoading = true;", adm_html)

    def test_07_tutor_home_qqmusic_monitor_and_mac_companion(self):
        # 1) Tutor dictation / CoWrite prompts must NOT be misrouted to essay critique in diagnose_draft!
        tut = _load_file_mod("ts_r8_tutor_mod", PATHS["tutor_py"])
        try:
            self.assertFalse(tut.is_essay_critique_request(
                "【语文字词默写】请根据释义默写词语：指做事认真细致，一点儿不马虎，形容态度极其严谨。",
                "diagnose_draft",
            ))
            self.assertFalse(tut.is_essay_critique_request(
                "【英语词汇默写】n. 环境，自然条件，周围状况。首字母提示：e _ _ _ _ _ _ _ _ _ t，请拼写完整单词。",
                "diagnose_draft",
            ))
            self.assertFalse(tut.is_essay_critique_request(
                "名篇名句默写：补写出下列句子中的空缺部分，注意易错字形，书写工整规范。",
                "diagnose_draft",
            ))
            # Genuine student essay draft still triggers essay critique in diagnose_draft!
            self.assertTrue(tut.is_essay_critique_request(
                "星期天的早晨，阳光透过窗户照在书桌上，我和妈妈一起去公园散步，路边的花朵开得格外美丽，微风吹来阵阵清香。",
                "diagnose_draft",
            ))
        finally:
            sys.modules.pop("ts_r8_tutor_mod", None)

        # 2) Home convert_calendar_preview includes next_yearly_lunar_label & UI uses nyLunar
        home_mod = _load_file_mod("ts_r8_home_mod", PATHS["home_py"])
        try:
            res_solar = home_mod.convert_calendar_preview(
                "solar", 2000, 10, 1, is_leap=False, today=dt.date(2026, 5, 1), yearly_rule=False
            )
            self.assertIn("next_yearly_lunar_label", res_solar)
            if home_mod.Solar is not None:
                # 2000-10-01 lunar != 2026-10-01 lunar!
                self.assertTrue(res_solar["next_yearly_lunar_label"].startswith("农历"))
                self.assertNotEqual(res_solar["lunar_label"], res_solar["next_yearly_lunar_label"])
                res_lunar = home_mod.convert_calendar_preview(
                    "lunar", 1995, 8, 15, is_leap=False, today=dt.date(2026, 5, 1), yearly_rule=False
                )
                self.assertEqual(res_lunar["next_yearly_lunar_label"], "农历八月十五")
        finally:
            sys.modules.pop("ts_r8_home_mod", None)

        home_html = PATHS["home_html"].read_text(encoding="utf-8")
        self.assertIn("const wantYearlyFlag = (isYearlyRule && !useStartYear) ? 1 : 0;", home_html)
        self.assertIn("const nyLunar = res.next_yearly_lunar_label || res.lunar_label;", home_html)

        # 3) QQMusic syncAccountPlaylists -> loadMine(true, true) -> ?refresh=1
        qq_html = music_page(PATHS["qqmusic_html"])
        self.assertIn("async function loadMine(forceRefresh = false, cloudRefresh = false)", qq_html)
        self.assertIn("await loadMine(true, true);", qq_html)
        # 2026-12-08 Claude：歌单接口多带 nas=0，刷新仍是 refresh=1，断言跟着改
        self.assertIn("const params = cloudRefresh ? 'nas=0&refresh=1' : 'nas=0';", qq_html)
        self.assertIn("`/api/music/playlists?${params}`", qq_html)

        # 4) Monitor _reload_traffic_ledger_if_changed reloads even when _ledger_dirty is True
        disp_stub = types.ModuleType("thinksmart_display")
        disp_stub.DisplayControl = type("DisplayControl", (), {"__init__": lambda self, *a, **kw: None})
        prev_disp = sys.modules.get("thinksmart_display")
        sys.modules["thinksmart_display"] = disp_stub
        mon = _load_file_mod("ts_r8_mon_mod", PATHS["monitor_py"])
        try:
            with tempfile.TemporaryDirectory() as td:
                lp = Path(td) / "traffic_ledger.json"
                lp.write_text(json.dumps({"1": {"from": "2026-12-01", "to": "2026-12-31", "acc_in": 100, "acc_out": 200, "last_in": 10, "last_out": 20, "complete": True, "updated_at": 1.0}}), encoding="utf-8")
                hub = mon.Monitor.__new__(mon.Monitor)
                hub._ledger_path = lp
                hub._traffic_ledger = {}
                hub._ledger_stat = None
                hub._ledger_dirty = False
                hub._load_traffic_ledger()
                self.assertIn("1", hub._traffic_ledger)
                # Mark dirty, then unlink ledger externally (e.g. backup restore / reset)
                hub._ledger_dirty = True
                lp.unlink()
                hub._reload_traffic_ledger_if_changed()
                self.assertEqual(hub._traffic_ledger, {})
                self.assertFalse(hub._ledger_dirty)
        finally:
            sys.modules.pop("ts_r8_mon_mod", None)
            if prev_disp is None:
                sys.modules.pop("thinksmart_display", None)
            else:
                sys.modules["thinksmart_display"] = prev_disp

        mon_html = PATHS["monitor_html"].read_text(encoding="utf-8")
        self.assertIn("evBox.innerHTML=evHtml;\n    requestAnimationFrame(fitFleetEvents);", mon_html)
        self.assertIn("if(s.alive===false)return true;", mon_html)
        self.assertIn("semiannually:2", mon_html)

        ov_js = PATHS["overlay_js"].read_text(encoding="utf-8")
        self.assertIn("if (!activeSub.ready && activeSub.failed)", ov_js)
        self.assertIn("(!lastSrvBadgeSig || !lastSrvBadgeSig.endsWith(':0:0'))", ov_js)

        # 5) Mac-companion speech_text 24h+AM/PM guard + manage.sh vision-llm plist sync (when running in repo)
        if ON_REPO:
            st_py = REPO_ROOT / "mac-companion" / "voice-server" / "speech_text.py"
            st_src = st_py.read_text(encoding="utf-8")
            self.assertIn("(?<![:\\d])", st_src)
            try:
                st_mod = _load_file_mod("ts_r8_speech_text", st_py)
                try:
                    s_24 = st_mod.for_speech("Flight departs at 14:10 p.m. from gate 3.")
                    self.assertNotIn("in the evening", s_24)
                    self.assertIn("fourteen ten", s_24)
                    s_12 = st_mod.for_speech("See you at 10 p.m.")
                    self.assertIn("ten", s_12)
                finally:
                    sys.modules.pop("ts_r8_speech_text", None)
            except ModuleNotFoundError:
                pass
            mg_sh = (REPO_ROOT / "mac-companion" / "voice-server" / "manage.sh").read_text(encoding="utf-8")
            self.assertIn("sync_vision_llm_plist", mg_sh)


if __name__ == "__main__":
    unittest.main(verbosity=2)

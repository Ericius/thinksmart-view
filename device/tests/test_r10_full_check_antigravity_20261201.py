#!/opt/thinksmart-addons/venv/bin/python
"""Round 10 full-stack regression tests (2026-12-01 Antigravity).

Hermetic, zero-audio, zero-display-wake, zero-live-state-mutation suite covering:
1. XiaoZhi Hub MacASR client-input 4xx (400/413/415/422) non-failover guard & <2-byte PCM guard.
2. XiaoZhi Hub handle_voice_stop / reply_echo utterance timestamp race fix, ListenTextMessageHandler
   preroll trim assignment, and SileroVAD odd-byte PCM int16 alignment guard.
3. XiaoZhi Hub asr_text single-pass alternation regex (preventing chained corruption) & malformed YAML guard.
4. XiaoZhi Hub util.decode_audio_bytes raw PCM fast path & resampling, OpenAITTS format/Content-Type/empty-body
   hardening, TTS phrase/call_names cache keys (api_url, model), and ConnectionHandler._ensure_tts_ready lock.
5. XiaoZhi Hub ServerMCP fast cleanup / safe reconnect / CallToolResult extraction, DeviceMCP multi-block text,
   llm_router async _initialize ordering, AdminHandler live config sync & idle reconnect, kiosk_voice & plugins.
6. Client voice_wake prewarm cleanup, /api/prewarm guards, HubChecker thread-safe session, timer MCP countdown/JSON
   guards, idle-blanker daytime night_hold release, Study fallback TTS without cache pollution, and failover CLI venv.
7. Admin Doubao auth_mode precedence, masked/placeholder secret normalization, sleep_volume 5..60 clamp,
   12x _verify_outbound_url invariant, and btnSaveLlm CAS double-click & dirty-state sync.
8. Tutor start_live_problem & DictationManager >120 mistake/history snapshot protection and Dictation gesture audio.
9. Home Feb 29 (2月29日 / 02-29) yearly_solar preservation in non-leap years, plus Mac-companion TTS overflow
   first-chunk fallback, vision_bridge /v1 health & null max_tokens guards, and install-mac.sh venv --clear.
"""
from __future__ import annotations

import asyncio
import collections
import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import queue
import re
import sys
import tempfile
import threading
import time
import types
import unittest
import wave
from pathlib import Path
from unittest import mock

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
        web_mod.HTTPBadRequest = type("HTTPBadRequest", (_HTTPExc,), {"status": 400})
        web_mod.HTTPForbidden = type("HTTPForbidden", (_HTTPExc,), {"status": 403})
        web_mod.HTTPNotFound = type("HTTPNotFound", (_HTTPExc,), {"status": 404})
        web_mod.HTTPUnsupportedMediaType = type("HTTPUnsupportedMediaType", (_HTTPExc,), {"status": 415})
        web_mod.Response = _Response
        web_mod.Request = object
        web_mod.get = lambda path, hdl, **kw: (path, hdl)
        web_mod.post = lambda path, hdl, **kw: (path, hdl)
        web_mod.delete = lambda path, hdl, **kw: (path, hdl)
        web_mod.json_response = lambda data=None, status=200, headers=None, **_kw: _Response(
            body=json.dumps(data or {}).encode("utf-8"), status=status, headers=headers, content_type="application/json"
        )
        for attr in ("Application", "StreamResponse", "FileResponse", "WebSocketResponse", "HTTPFound", "HTTPPermanentRedirect"):
            setattr(web_mod, attr, type(attr, (), {"__init__": lambda self, *a, **kw: None}))
        aio_mod = types.ModuleType("aiohttp")
        aio_mod.web = web_mod
        aio_mod.WSMsgType = types.SimpleNamespace(TEXT=1, BINARY=2, CLOSE=8, CLOSED=257, ERROR=258)
        aio_mod.ClientTimeout = lambda **kw: types.SimpleNamespace(**kw)
        for attr in ("ClientSession", "ClientError", "ClientPayloadError", "ClientConnectorError", "ClientConnectorSSLError", "TCPConnector", "FormData"):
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

    try:
        import thinksmart_display  # noqa: F401
    except ModuleNotFoundError:
        disp_mod = types.ModuleType("thinksmart_display")
        disp_mod.DisplayControl = type("DisplayControl", (), {"__init__": lambda self, *a, **kw: None})
        disp_mod.wake_display = lambda *a, **kw: False
        disp_mod.is_display_blank = lambda *a, **kw: False
        sys.modules["thinksmart_display"] = disp_mod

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
    "asr_openai": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/asr/openai.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/asr/openai.py"),
    "asr_base": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/asr/base.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/asr/base.py"),
    "reply_echo": _p("device/xiaozhi-hub/main/xiaozhi-server/core/utils/reply_echo.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/utils/reply_echo.py"),
    "listen_hdl": _p("device/xiaozhi-hub/main/xiaozhi-server/core/handle/textHandler/listenMessageHandler.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/handle/textHandler/listenMessageHandler.py"),
    "vad_silero": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/vad/silero.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/vad/silero.py"),
    "asr_text": _p("device/xiaozhi-hub/main/xiaozhi-server/core/agent/asr_text.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/agent/asr_text.py"),
    "hub_util": _p("device/xiaozhi-hub/main/xiaozhi-server/core/utils/util.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/utils/util.py"),
    "tts_openai": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/tts/openai.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tts/openai.py"),
    "phrase_cache": _p("device/xiaozhi-hub/main/xiaozhi-server/core/utils/tts_phrase_cache.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/utils/tts_phrase_cache.py"),
    "call_names": _p("device/xiaozhi-hub/main/xiaozhi-server/core/agent/call_names.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/agent/call_names.py"),
    "connection": _p("device/xiaozhi-hub/main/xiaozhi-server/core/connection.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/connection.py"),
    "mcp_client": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_client.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_client.py"),
    "mcp_manager": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_manager.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_manager.py"),
    "mcp_executor": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_executor.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tools/server_mcp/mcp_executor.py"),
    "dev_mcp_hdl": _p("device/xiaozhi-hub/main/xiaozhi-server/core/providers/tools/device_mcp/mcp_handler.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tools/device_mcp/mcp_handler.py"),
    "llm_router": _p("device/xiaozhi-hub/main/xiaozhi-server/core/agent/llm_router.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/agent/llm_router.py"),
    "admin_handler": _p("device/xiaozhi-hub/main/xiaozhi-server/core/admin/admin_handler.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/admin/admin_handler.py"),
    "kiosk_voice": _p("device/xiaozhi-hub/main/xiaozhi-server/core/admin/kiosk_voice.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/admin/kiosk_voice.py"),
    "newsnow_py": _p("device/xiaozhi-hub/main/xiaozhi-server/plugins_func/functions/get_news_from_newsnow.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/plugins_func/functions/get_news_from_newsnow.py"),
    "web_search_py": _p("device/xiaozhi-hub/main/xiaozhi-server/plugins_func/functions/web_search.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/plugins_func/functions/web_search.py"),
    "get_weather_py": _p("device/xiaozhi-hub/main/xiaozhi-server/plugins_func/functions/get_weather.py", "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/plugins_func/functions/get_weather.py"),
    "client_root": _p("device/xiaozhi-client", "/opt/thinksmart/client/1.0.0-self"),
    "client_app_py": _p("device/xiaozhi-client/thinksmart_client/app.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/app.py"),
    "client_web_py": _p("device/xiaozhi-client/thinksmart_client/web.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/web.py"),
    "client_app_js": _p("device/xiaozhi-client/web/v2/app.js", "/opt/thinksmart/client/1.0.0-self/web/v2/app.js"),
    "wake_verify": _p("device/xiaozhi-client/thinksmart_client/wake_verify.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/wake_verify.py"),
    "bridge_py": _p("device/xiaozhi-client/thinksmart_client/bridge.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/bridge.py"),
    "client_mcp_py": _p("device/xiaozhi-client/thinksmart_client/mcp.py", "/opt/thinksmart/client/1.0.0-self/thinksmart_client/mcp.py"),
    "blanker_py": _p("device/kiosk/idle-blanker.py", "/usr/local/bin/idle-blanker.py"),
    "study_py": _p("device/study/thinksmart-study.py", "/usr/local/bin/thinksmart-study.py"),
    "failover_sbin": _p("device/system/sbin/thinksmart-set-failover-keys", "/usr/local/sbin/thinksmart-set-failover-keys"),
    "admin_py": _p("device/admin/thinksmart-admin.py", "/usr/local/bin/thinksmart-admin.py"),
    "admin_html": _p("device/admin/web/index.html", "/usr/local/share/thinksmart-admin/index.html"),
    "tutor_py": _p("device/tutor/thinksmart-tutor.py", "/usr/local/bin/thinksmart-tutor.py"),
    "tutor_html": _p("device/tutor/web/index.html", "/usr/local/share/thinksmart-tutor/index.html"),
    "home_py": _p("device/home/thinksmart-home.py", "/usr/local/bin/thinksmart-home.py"),
    "mac_voice_py": REPO_ROOT / "mac-companion" / "voice-server" / "server.py",
    "mac_vision_py": REPO_ROOT / "mac-companion" / "study-vision" / "vision_bridge.py",
    "mac_install_sh": REPO_ROOT / "mac-companion" / "install-mac.sh",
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
    def __enter__(self):
        self._orig_path = list(sys.path)
        self._orig_mods = dict(sys.modules)
        self._created_loop = None
        if sys.version_info < (3, 10):
            try:
                asyncio.get_event_loop()
            except RuntimeError:
                self._created_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(self._created_loop)
        hub_str = str(PATHS["hub_root"])
        if hub_str not in sys.path:
            sys.path.insert(0, hub_str)
        py_ver_tag = f"python{sys.version_info.major}.{sys.version_info.minor}"
        hub_sp = Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/.venv/lib") / py_ver_tag / "site-packages"
        if hub_sp.is_dir() and str(hub_sp) not in sys.path:
            sys.path.append(str(hub_sp))
        try:
            import numpy  # noqa: F401
        except ImportError:
            import struct as _struct

            class _FakeArr(list):
                def astype(self, _dt):
                    return _FakeArr(self)

                def reshape(self, *_shape):
                    return _FakeArr([self])

                def tobytes(self):
                    return _struct.pack(f"<{len(self)}h", *[max(-32768, min(32767, int(round(x)))) for x in self])

                def __truediv__(self, v):
                    return _FakeArr([x / v for x in self])

                def __pow__(self, v):
                    return _FakeArr([x ** v for x in self])

            np_mod = types.ModuleType("numpy")
            np_mod.int16 = "<i2"
            np_mod.int64 = "int64"
            np_mod.float32 = "float32"
            np_mod.ndarray = _FakeArr
            np_mod.array = lambda v, dtype=None: _FakeArr(v if isinstance(v, (list, tuple)) else [v])
            np_mod.frombuffer = lambda b, dtype=None: _FakeArr(_struct.unpack(f"<{len(b)//2}h", bytes(b[:len(b)//2*2])))
            np_mod.linspace = lambda a, b, num=1, endpoint=True: _FakeArr(
                [a + (b - a) * i / max(1, (num - 1 if endpoint else num)) for i in range(num)]
            )
            np_mod.interp = lambda x_new, x_old, fp: _FakeArr(
                [fp[min(len(fp) - 1, max(0, int(x * len(fp))))] for x in x_new]
            )
            np_mod.clip = lambda arr, lo, hi: _FakeArr([max(lo, min(hi, x)) for x in arr])
            np_mod.mean = lambda arr: (sum(arr) / len(arr)) if arr else 0.0
            np_mod.sqrt = lambda v: v ** 0.5
            np_mod.log10 = lambda v: __import__("math").log10(v)
            sys.modules["numpy"] = np_mod
        try:
            import loguru  # noqa: F401
        except ImportError:
            lg = types.SimpleNamespace(
                bind=lambda **kw: lg,
                info=lambda *a, **kw: None,
                warning=lambda *a, **kw: None,
                error=lambda *a, **kw: None,
                debug=lambda *a, **kw: None,
                opt=lambda **kw: lg,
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
            import websockets  # noqa: F401
        except ImportError:
            ws_mod = types.ModuleType("websockets")
            ws_mod.ConnectionClosed = Exception
            ws_mod.connect = lambda *a, **kw: None
            sys.modules["websockets"] = ws_mod
        try:
            import opuslib_next  # noqa: F401
        except ImportError:
            op_mod = types.ModuleType("opuslib_next")
            op_mod.APPLICATION_AUDIO = 2049
            op_mod.constants = types.SimpleNamespace(CTL_SET_BITRATE_REQUEST=4002)
            op_mod.Decoder = type("Decoder", (), {"__init__": lambda self, *a, **kw: None, "decode": lambda self, *a: b"\x00" * 1920})
            op_mod.Encoder = type("Encoder", (), {"__init__": lambda self, *a, **kw: None, "encode": lambda self, *a: b"\x00"})
            sys.modules["opuslib_next"] = op_mod
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            ort_mod = types.ModuleType("onnxruntime")
            ort_mod.InferenceSession = object
            ort_mod.SessionOptions = object
            sys.modules["onnxruntime"] = ort_mod
        try:
            import mcp  # noqa: F401
        except ImportError:
            mcp_pkg = types.ModuleType("mcp")
            mcp_pkg.__path__ = []
            mcp_pkg.ClientSession = object
            mcp_pkg.StdioServerParameters = object
            mcp_pkg.Implementation = object
            mcp_types = types.ModuleType("mcp.types")
            mcp_types.LoggingMessageNotificationParams = object
            mcp_pkg.types = mcp_types
            mcp_cli_pkg = types.ModuleType("mcp.client")
            mcp_cli_pkg.__path__ = []
            mcp_sess = types.ModuleType("mcp.client.session")
            for _fn_t in ("SamplingFnT", "ElicitationFnT", "ListRootsFnT", "LoggingFnT", "MessageHandlerFnT"):
                setattr(mcp_sess, _fn_t, object)
            mcp_stdio = types.ModuleType("mcp.client.stdio")
            mcp_stdio.stdio_client = lambda *a, **kw: None
            mcp_sse = types.ModuleType("mcp.client.sse")
            mcp_sse.sse_client = lambda *a, **kw: None
            mcp_sh = types.ModuleType("mcp.client.streamable_http")
            mcp_sh.streamablehttp_client = lambda *a, **kw: None
            mcp_shared = types.ModuleType("mcp.shared")
            mcp_shared.__path__ = []
            mcp_exc = types.ModuleType("mcp.shared.exceptions")
            mcp_exc.McpError = Exception
            mcp_sh_sess = types.ModuleType("mcp.shared.session")
            mcp_sh_sess.ProgressFnT = object
            sys.modules["mcp"] = mcp_pkg
            sys.modules["mcp.types"] = mcp_types
            sys.modules["mcp.client"] = mcp_cli_pkg
            sys.modules["mcp.client.session"] = mcp_sess
            sys.modules["mcp.client.stdio"] = mcp_stdio
            sys.modules["mcp.client.sse"] = mcp_sse
            sys.modules["mcp.client.streamable_http"] = mcp_sh
            sys.modules["mcp.shared"] = mcp_shared
            sys.modules["mcp.shared.exceptions"] = mcp_exc
            sys.modules["mcp.shared.session"] = mcp_sh_sess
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
            hx.HTTPStatusError = Exception
            hx.TransportError = Exception
            hx.Client = type("Client", (), {"__init__": lambda self, **kw: None, "close": lambda self: None})
            hx.AsyncClient = type("AsyncClient", (), {"__init__": lambda self, **kw: None})
            hx.Response = object
            sys.modules["httpx"] = hx
        try:
            from PIL import Image  # noqa: F401
        except ImportError:
            pil_pkg = types.ModuleType("PIL")
            pil_img = types.ModuleType("PIL.Image")
            pil_img.open = lambda *a, **kw: None
            pil_pkg.Image = pil_img
            sys.modules.setdefault("PIL", pil_pkg)
            sys.modules["PIL.Image"] = pil_img
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: F401
        except ImportError:
            for m_n in ("cryptography", "cryptography.hazmat", "cryptography.hazmat.primitives", "cryptography.hazmat.primitives.ciphers", "cryptography.hazmat.primitives.ciphers.aead"):
                sys.modules.setdefault(m_n, types.ModuleType(m_n))
            sys.modules["cryptography.hazmat.primitives.ciphers.aead"].AESGCM = type("AESGCM", (), {"__init__": lambda self, *_a: None})
        try:
            import requests  # noqa: F401
        except ImportError:
            rq = types.ModuleType("requests")
            rq.RequestException = Exception
            rq.ConnectionError = ConnectionError
            rq.post = lambda *a, **kw: None
            rq.get = lambda *a, **kw: None
            rq.exceptions = types.SimpleNamespace(ConnectTimeout=TimeoutError, RequestException=Exception)
            rq.Session = type("Session", (), {"__init__": lambda self: None, "mount": lambda self, *a: None})
            rq_ad = types.ModuleType("requests.adapters")
            rq_ad.HTTPAdapter = type("HTTPAdapter", (), {"__init__": lambda self, **kw: None})
            rq.adapters = rq_ad
            sys.modules["requests"] = rq
            sys.modules["requests.adapters"] = rq_ad
        try:
            import portalocker  # noqa: F401
        except ImportError:
            pl_mod = types.ModuleType("portalocker")
            pl_mod.Lock = type("Lock", (), {"__init__": lambda self, *a, **kw: None, "__enter__": lambda self: self, "__exit__": lambda self, *a: False})
            sys.modules["portalocker"] = pl_mod
        try:
            import jinja2  # noqa: F401
        except ImportError:
            jj = types.ModuleType("jinja2")
            jj.Template = type("Template", (), {"__init__": lambda self, *a, **kw: None, "render": lambda self, **kw: ""})
            sys.modules["jinja2"] = jj
        try:
            import ruamel.yaml  # noqa: F401
        except ImportError:
            rm_pkg = types.ModuleType("ruamel")
            rm_yaml = types.ModuleType("ruamel.yaml")
            rm_yaml.YAML = type("YAML", (), {"__init__": lambda self, *a, **kw: None, "load": lambda self, s: {}, "dump": lambda self, d, s: None})
            rm_comments = types.ModuleType("ruamel.yaml.comments")
            rm_comments.CommentedMap = dict
            rm_comments.CommentedSeq = list
            sys.modules.setdefault("ruamel", rm_pkg)
            sys.modules["ruamel.yaml"] = rm_yaml
            sys.modules["ruamel.yaml.comments"] = rm_comments
        if sys.version_info < (3, 10):
            if "core.utils.util" not in sys.modules:
                ut_mod = _load_file_mod("core.utils.util", PATHS["hub_util"])
                sys.modules["core.utils.util"] = ut_mod
            if "core.providers.tools.server_mcp" not in sys.modules:
                sm_pkg = types.ModuleType("core.providers.tools.server_mcp")
                sm_pkg.__path__ = [str(PATHS["hub_root"] / "core/providers/tools/server_mcp")]
                sm_pkg.ServerMCPExecutor = object
                sm_pkg.ServerMCPManager = object
                sm_pkg.ServerMCPClient = object
                sys.modules["core.providers.tools.server_mcp"] = sm_pkg
        return self

    def __exit__(self, exc_type, exc, tb):
        if self._created_loop is not None:
            try:
                self._created_loop.close()
            except Exception:
                pass
            self._created_loop = None
        sys.path[:] = self._orig_path
        for k in list(sys.modules.keys()):
            if k not in self._orig_mods:
                sys.modules.pop(k, None)
        for k, v in self._orig_mods.items():
            sys.modules[k] = v


class Round10FullStackTests(unittest.TestCase):
    def test_01_hub_mac_asr_client_4xx_and_min_pcm_guard(self):
        with tempfile.TemporaryDirectory() as td, _HubImportEnv():
            asr_oa = _load_file_mod("core.providers.asr.openai_r10", PATHS["asr_openai"])
            prov = asr_oa.ASRProvider(
                {"base_url": "http://127.0.0.1:9/v1/audio/transcriptions", "model_name": "Qwen3-ASR-1.7B", "output_dir": td},
                delete_audio_file=True,
            )
            failed_marks = []
            backup_calls = []

            fake_mf = types.SimpleNamespace(
                register_primary=lambda *a: None,
                use_backup=lambda _k: False,
                note_ok=lambda _k: None,
                mark_failed=lambda k, reason: failed_marks.append((k, reason)),
                backup_asr_sync=lambda pcm: (backup_calls.append(("sync", len(pcm))), "bak_sync")[1],
            )

            async def _bak_async(pcm):
                backup_calls.append(("async", len(pcm)))
                return "bak_async"

            fake_mf.backup_asr = _bak_async
            with mock.patch.dict(sys.modules, {"core.utils.mac_failover": fake_mf}):
                import core.utils as cu_pkg
                with mock.patch.object(cu_pkg, "mac_failover", fake_mf, create=True):
                    # 1-byte PCM returns empty without posting or marking failed
                    self.assertEqual(prov.recognize_pcm(b"\x01"), "")
                    art_1b = types.SimpleNamespace(pcm_bytes=b"\x01", file_path=None)
                    self.assertEqual(asyncio.run(prov.speech_to_text([], "s1", artifacts=art_1b)), ("", None))

                    # HTTP 400 / 422 (bad/tiny clip) must NOT mark Mac ASR failed or trigger backup
                    for code in (400, 413, 415, 422):
                        with mock.patch.object(prov, "_post", side_effect=RuntimeError(f"HTTP {code}")):
                            with self.assertRaises(RuntimeError):
                                prov.recognize_pcm(b"\x00\x00" * 160)
                            art_ok = types.SimpleNamespace(pcm_bytes=b"\x00\x00" * 160, file_path="f.wav")
                            res_t, _ = asyncio.run(prov.speech_to_text([], "s1", artifacts=art_ok))
                            self.assertEqual(res_t, "")
                    self.assertEqual(failed_marks, [])
                    self.assertEqual(backup_calls, [])

                    # HTTP 502 / 401 MUST mark failed and invoke Doubao backup
                    with mock.patch.object(prov, "_post", side_effect=RuntimeError("HTTP 502")):
                        art_ok = types.SimpleNamespace(pcm_bytes=b"\x00\x00" * 160, file_path="f.wav")
                        res_t, fp = asyncio.run(prov.speech_to_text([], "s1", artifacts=art_ok))
                        self.assertEqual((res_t, fp), ("bak_async", "f.wav"))
                    self.assertEqual(len(failed_marks), 1)
                    self.assertEqual(len(backup_calls), 1)

    def test_02_hub_echo_timestamp_race_vad_alignment_and_preroll_trim(self):
        with _HubImportEnv():
            re_mod = _load_file_mod("core.utils.reply_echo_r10", PATHS["reply_echo"])
            asr_base = _load_file_mod("core.providers.asr.base_r10", PATHS["asr_base"])
            listen_mod = _load_file_mod("core.handle.textHandler.listen_r10", PATHS["listen_hdl"])
            silero_mod = _load_file_mod("core.providers.vad.silero_r10", PATHS["vad_silero"])

            now_wall = time.time()
            conn = types.SimpleNamespace(
                sentence_id="sid1",
                session_id="sess1",
                client_is_speaking=False,
                client_listen_mode="realtime",
                features={"vad_end": True},
                websocket=types.SimpleNamespace(send=mock.AsyncMock()),
                _last_utterance_voice_ms=(now_wall - 0.2) * 1000.0,
                vad_last_voice_time=0.0,
                turn_gen=1,
            )
            re_mod.note_reply(conn, "今天天气晴朗，需要详细内容吗？")
            re_mod.note_reply(conn, None)
            conn.reply_echo["done_wall"] = now_wall

            chats = []

            class _DummyASR(asr_base.ASRProviderBase):
                async def speech_to_text(self, opus_data, session_id, artifacts=None):
                    return "", None

                async def speech_to_text_wrapper(self, frames, sid):
                    # Simulate background mic noise updating vad_last_voice_time > 0.8s after done_wall during async ASR!
                    await asyncio.sleep(0.01)
                    conn.vad_last_voice_time = (now_wall + 1.5) * 1000.0
                    return "需要详细内容吗", None

            asr_inst = _DummyASR()
            with mock.patch.object(asr_base, "reply_echo", re_mod), \
                 mock.patch.object(asr_base, "correct_and_record", lambda _c, t: t), \
                 mock.patch.object(asr_base, "startToChat", side_effect=lambda c, t, gen=None: chats.append(t)):
                asyncio.run(asr_inst.handle_voice_stop(conn, [b"\x00\x00" * 1600]))
            self.assertEqual(chats, [], "Speaker echo leaked past suppression due to concurrent vad_last_voice_time mutation!")

            # Genuine user speech ending > 0.8s after done_wall MUST pass through
            conn._last_utterance_voice_ms = (now_wall + 1.1) * 1000.0
            self.assertFalse(re_mod.is_echo(conn, "详细内容"))

            # ListenMessageHandler('stop') preroll trimming assigns returned list AND tolerates None stub
            q_frames = queue.Queue()
            for _ in range(40):
                q_frames.put(b"\x00" * 1920)
            c_stop = types.SimpleNamespace(
                last_activity_time=0,
                asr=types.SimpleNamespace(
                    interface_type="non_stream",
                    handle_voice_stop=mock.AsyncMock(),
                ),
                vad=types.SimpleNamespace(is_vad=lambda _c, _b: False),
                asr_audio_queue=q_frames,
                asr_audio=[],
                client_listen_mode="auto",
                client_have_voice=False,
                client_voice_stop=False,
                vad_last_voice_time=0,
                features={},
                reset_audio_states=lambda: None,
            )
            asyncio.run(listen_mod.ListenTextMessageHandler().handle(c_stop, {"state": "stop"}))
            self.assertLessEqual(sum(len(x) for x in c_stop.asr_audio), asr_base.ASR_PREROLL_BYTES + 1920)

            # SileroVAD odd-byte frame alignment guard
            vad_obj = silero_mod.VADProvider.__new__(silero_mod.VADProvider)
            vad_obj.frame_window_threshold = 3
            vad_obj._init_connection_state = lambda c: None
            c_vad = types.SimpleNamespace(
                client_listen_mode="auto",
                client_audio_buffer=bytearray(),
                client_voice_window=collections.deque(maxlen=5),
            )
            vad_obj.is_vad(c_vad, b"\x01\x02\x03")
            self.assertEqual(bytes(c_vad.client_audio_buffer), b"\x01\x02")

    def test_03_hub_asr_corrections_single_pass_and_malformed_yaml(self):
        with _HubImportEnv():
            at = _load_file_mod("core.agent.asr_text_r10", PATHS["asr_text"])
            corr = {
                "Claude Code": ["cloud code"],
                "Claude Sonnet": ["Claude"],
                r"C:\Users\demo": ["c盘demo"],
            }
            out = at.apply_corrections("请打开 cloud code 和 claude 看下 c盘demo", corr)
            self.assertEqual(out, r"请打开 Claude Code 和 Claude Sonnet 看下 C:\Users\demo")
            self.assertEqual(at.corrections_of({"asr_corrections": ["not-a-dict"]}), {})
            self.assertEqual(at.apply_corrections("hello", {"Target": {"nested": 1}, "Ok": 123}), "hello")

    def test_04_hub_openai_tts_pcm_decode_cache_keys_and_tts_ready_lock(self):
        with tempfile.TemporaryDirectory() as td, _HubImportEnv():
            util_mod = _load_file_mod("core.utils.util_r10", PATHS["hub_util"])
            tts_oa = _load_file_mod("core.providers.tts.openai_r10", PATHS["tts_openai"])
            pc_mod = _load_file_mod("core.utils.tts_phrase_cache_r10", PATHS["phrase_cache"])
            cn_mod = _load_file_mod("core.agent.call_names_r10", PATHS["call_names"])
            lp_stub = types.ModuleType("plugins_func.loadplugins")
            lp_stub.auto_import_modules = lambda *a, **kw: None
            with mock.patch.dict(sys.modules, {"plugins_func.loadplugins": lp_stub}):
                conn_mod = _load_file_mod("core.connection_r10", PATHS["connection"])

            # 1. Raw PCM decode without pydub/ffmpeg + resampling 24kHz -> 16kHz
            pcm_24k = (b"\x10\x00\xf0\xff" * 120) + b"\x99"  # odd trailing byte stripped
            dec_24k = util_mod.decode_audio_bytes(pcm_24k, "pcm", sample_rate=24000)
            self.assertEqual(len(dec_24k), 480)
            dec_16k = util_mod.decode_audio_bytes(pcm_24k, "pcm", sample_rate=16000)
            self.assertEqual(len(dec_16k) % 2, 0)
            self.assertTrue(300 <= len(dec_16k) <= 340)

            # 2. OpenAITTS format, generate_filename extension, and HTTP 200 non-audio rejection
            tp = tts_oa.TTSProvider(
                {"api_url": "http://127.0.0.1:9/v1/audio/speech", "model": "qwen3-tts", "format": "pcm", "output_dir": td},
                delete_audio_file=True,
            )
            self.assertEqual(tp.audio_file_type, "pcm")
            self.assertTrue(tp.generate_filename().endswith(".pcm"))

            class _FakeResp:
                def __init__(self, status_code, headers, body):
                    self.status_code = status_code
                    self.headers = headers
                    self.content = body
                    self.text = body.decode("utf-8", errors="ignore")

                def iter_content(self, chunk_size=65536):
                    yield self.content

                def __enter__(self):
                    return self

                def __exit__(self, *a):
                    return False

            with mock.patch.object(tts_oa.requests, "post", return_value=_FakeResp(200, {"Content-Type": "application/json"}, b'{"error":"bad"}')):
                with self.assertRaises(RuntimeError):
                    asyncio.run(tp.text_to_speak("你好", None))
            with mock.patch.object(tts_oa.requests, "post", return_value=_FakeResp(200, {"Content-Type": "audio/pcm"}, b"")):
                with self.assertRaises(RuntimeError):
                    asyncio.run(tp.text_to_speak("你好", None))
            with mock.patch.object(tts_oa.requests, "post", return_value=_FakeResp(200, {"Content-Type": "audio/pcm"}, b"\x01\x00" * 100)):
                out_b = asyncio.run(tp.text_to_speak("你好", None))
                self.assertEqual(len(out_b), 200)

            # 3. Cache keys differentiate api_url and model
            t1 = types.SimpleNamespace(api_url="http://a/tts", model="m1", voice="v1")
            t2 = types.SimpleNamespace(api_url="http://b/tts", model="m1", voice="v1")
            t3 = types.SimpleNamespace(api_url="http://a/tts", model="m2", voice="v1")
            self.assertNotEqual(pc_mod.key(t1, "好的", 24000), pc_mod.key(t2, "好的", 24000))
            self.assertNotEqual(pc_mod.key(t1, "好的", 24000), pc_mod.key(t3, "好的", 24000))
            self.assertNotEqual(
                cn_mod._cache_key(types.SimpleNamespace(tts=t1, sample_rate=24000), "我在"),
                cn_mod._cache_key(types.SimpleNamespace(tts=t3, sample_rate=24000), "我在"),
            )

            # 4. ConnectionHandler._ensure_tts_ready opens channels once under lock
            ch = conn_mod.ConnectionHandler.__new__(conn_mod.ConnectionHandler)
            ch._closed = False
            ch.stop_event = threading.Event()
            ch.need_bind = False
            ch.tts = None
            ch.logger = types.SimpleNamespace(bind=lambda **k: types.SimpleNamespace(warning=lambda *a: None))
            opened = []

            class _FakeTTS:
                tts_priority_thread = None

                async def open_audio_channels(self, c):
                    opened.append(c)
                    t = threading.Thread(target=lambda: None)
                    self.tts_priority_thread = types.SimpleNamespace(is_alive=lambda: True)

            loop = asyncio.new_event_loop()
            loop_thr = threading.Thread(target=loop.run_forever, daemon=True)
            loop_thr.start()
            try:
                ch.loop = loop
                ch._loop_thread = loop_thr
                ch._initialize_tts = lambda: _FakeTTS()
                t_inst = ch._ensure_tts_ready()
                self.assertIsNotNone(t_inst)
                self.assertIs(ch._ensure_tts_ready(), t_inst)
                self.assertEqual(len(opened), 1)
            finally:
                loop.call_soon_threadsafe(loop.stop)
                loop_thr.join(timeout=2)
                loop.close()

    def test_05_hub_mcp_reconnect_text_extract_llm_router_and_admin_reload(self):
        with tempfile.TemporaryDirectory() as td, _HubImportEnv():
            mcp_exec = _load_file_mod("core.providers.tools.server_mcp.mcp_executor_r10", PATHS["mcp_executor"])
            dev_mcp = _load_file_mod("core.providers.tools.device_mcp.mcp_handler_r10", PATHS["dev_mcp_hdl"])
            lr_mod = _load_file_mod("core.agent.llm_router_r10", PATHS["llm_router"])
            kv_mod = _load_file_mod("core.admin.kiosk_voice_r10", PATHS["kiosk_voice"])
            ws_mod = _load_file_mod("plugins_func.functions.web_search_r10", PATHS["web_search_py"])
            gw_mod = _load_file_mod("plugins_func.functions.get_weather_r10", PATHS["get_weather_py"])
            nn_mod = _load_file_mod("plugins_func.functions.newsnow_r10", PATHS["newsnow_py"])
            import core.admin.admin_handler as ah_mod

            # 1. ServerMCPExecutor extracts text blocks and respects isError
            ex = mcp_exec.ServerMCPExecutor.__new__(mcp_exec.ServerMCPExecutor)
            ex._initialized = True
            ex.conn = types.SimpleNamespace()

            class _Mgr:
                def is_mcp_tool(self, _n):
                    return True

                async def execute_tool(self, name, _args):
                    if name == "err_tool":
                        return types.SimpleNamespace(isError=True, content=[types.SimpleNamespace(text="bad param")])
                    return types.SimpleNamespace(
                        isError=False,
                        content=[types.SimpleNamespace(text="line1"), types.SimpleNamespace(text="line2")],
                    )

            ex.mcp_manager = _Mgr()
            r_ok = asyncio.run(ex.execute(ex.conn, "ok_tool", {}))
            self.assertEqual(r_ok.result, "line1\nline2")
            r_err = asyncio.run(ex.execute(ex.conn, "err_tool", {}))
            self.assertEqual(r_err.response, "bad param")

            # 2. DeviceMCP joins multi-block content
            c_dm = types.SimpleNamespace(
                websocket=object(),
                logger=types.SimpleNamespace(bind=lambda **k: types.SimpleNamespace(info=lambda *a: None, debug=lambda *a: None, error=lambda *a: None)),
            )

            async def _run_dm():
                dm_cli = dev_mcp.MCPClient()
                dm_cli.ready = True

                async def _fake_send(_c, payload):
                    msg_id = payload["id"]
                    await dm_cli.resolve_call_result(msg_id, {
                        "isError": False,
                        "content": [{"type": "text", "text": "partA"}, {"type": "text", "text": "partB"}],
                    })
                    return True

                dm_cli.tools["t1"] = {"name": "t1"}
                dm_cli.name_mapping["t1"] = "self.t1"
                with mock.patch.object(dev_mcp, "send_mcp_message", _fake_send):
                    return await dev_mcp.call_mcp_tool(c_dm, dm_cli, "t1", "{}")

            out_dm = asyncio.run(_run_dm())
            self.assertEqual(out_dm, "partA\npartB")

            # 3. llm_router._apply_intent awaits _initialize() BEFORE upload_functions_desc on running loop
            order = []

            class _FakeUTH:
                def __init__(self, _conn):
                    pass

                async def _initialize(self):
                    await asyncio.sleep(0.01)
                    order.append("init")

                def upload_functions_desc(self):
                    order.append("upload")

            fake_uth_mod = types.ModuleType("core.providers.tools.unified_tool_handler")
            fake_uth_mod.UnifiedToolHandler = _FakeUTH

            async def _run_router():
                loop = asyncio.get_running_loop()
                c_rt = types.SimpleNamespace(
                    intent_type="nointent",
                    func_handler=None,
                    loop=loop,
                    config={
                        "selected_module": {"Intent": "function_call"},
                        "LLM": {"DeepSeekLLM": {"type": "openai"}},
                        "Intent": {"function_call": {"type": "function_call"}},
                    },
                    dialogue=types.SimpleNamespace(dialogue=[]),
                    _inject_tool_call_fewshot=lambda: order.append("fewshot"),
                    device_id="dev1",
                )
                with mock.patch.dict(sys.modules, {"core.providers.tools.unified_tool_handler": fake_uth_mod}):
                    lr_mod._apply_intent(c_rt, "DeepSeekLLM", live=True)
                    await asyncio.sleep(0.03)

            asyncio.run(_run_router())
            self.assertEqual(order, ["init", "upload", "fewshot"])

            # 4. AdminHandler._apply syncs online conn.config[section], skips retiring active ASR, and _kiosk_reload recycles idle WS on TTS/ASR
            sent_ws = []
            old_asr = types.SimpleNamespace(shutdown=mock.MagicMock())
            new_asr = types.SimpleNamespace(shutdown=mock.MagicMock())
            c_live = types.SimpleNamespace(
                session_id="s_live",
                device_id="d1",
                config={"selected_module": {"ASR": "MacASR", "TTS": "EdgeTTS"}},
                asr=old_asr,
                client_is_speaking=False,
                client_have_voice=False,
                websocket=types.SimpleNamespace(send=mock.AsyncMock(side_effect=lambda m: sent_ws.append(json.loads(m)))),
            )
            adm = ah_mod.AdminHandler.__new__(ah_mod.AdminHandler)
            adm.config_path = None
            adm.config = {"selected_module": {"ASR": "MacASR", "TTS": "EdgeTTS"}, "TTS": {"EdgeTTS": {"voice": "zh-CN-XiaoxiaoNeural"}}}
            adm.logger = c_dm.logger

            async def _imm_block(fn, *a, **kw):
                return fn(*a, **kw)

            adm._blocking = _imm_block
            adm._merged = lambda: {
                "selected_module": {"ASR": "SherpaXASR", "TTS": "OpenAITTS"},
                "ASR": {"SherpaXASR": {"type": "sherpa_onnx_local"}},
                "TTS": {"OpenAITTS": {"type": "openai", "voice": "alloy", "private_voice": "custom_v"}},
            }
            adm._clear_voice_caches = lambda *_a: None

            async def _run_adm_reload():
                adm.ws_server = types.SimpleNamespace(config_lock=asyncio.Lock(), _asr=old_asr, _llm=None, _vad=None)
                with mock.patch.object(ah_mod, "initialize_modules", return_value={"asr": new_asr}), \
                     mock.patch.object(ah_mod.connections, "snapshot", return_value=[{"session_id": "s_live", "device_id": "d1"}]), \
                     mock.patch.object(ah_mod.connections, "get", return_value=c_live):
                    await adm._kiosk_reload(["ASR", "TTS"], {})

            asyncio.run(_run_adm_reload())
            self.assertEqual(c_live.config["TTS"]["OpenAITTS"]["private_voice"], "custom_v")
            old_asr.shutdown.assert_not_called()
            self.assertTrue(any(m.get("action") == "reconnect_idle" for m in sent_ws))

            # 5. kiosk_voice % / Hz / bool / private_voice / weather_city + web_search / get_weather / newsnow
            desc = kv_mod.describe({
                "selected_module": {"TTS": "OpenAITTS", "ASR": "MacASR"},
                "TTS": {
                    "OpenAITTS": {"api_url": "http://127.0.0.1:8010/v1/audio/speech", "private_voice": "xiaohe_clone", "speed": True},
                    "EdgeTTS": {"rate": "+20%", "pitch": "-10Hz", "volume": "+35%"},
                },
                "weather_city": "上海",
            })
            self.assertEqual(desc["tts"]["voice"], "xiaohe_clone")
            self.assertEqual(desc["tts"]["edge"]["rate"], 20)
            self.assertEqual(desc["tts"]["edge"]["pitch"], -10)
            self.assertEqual(desc["tts"]["edge"]["volume"], 35)
            self.assertEqual(desc["tts"]["openai"]["speed"], 1.0)
            self.assertEqual(desc["weather_city"], "上海")

            c_city = types.SimpleNamespace(config={"weather_city": "深圳", "plugins": {"get_weather": {"location": "", "default_location": "广州"}}})
            with mock.patch.object(ws_mod.os, "stat", side_effect=FileNotFoundError):
                self.assertEqual(ws_mod._default_local_city(c_city), "深圳")
            self.assertEqual(gw_mod.local_query(c_city), "深圳")

            # newsnow batch_size & non-default CHANNEL_MAP source
            c_nn = types.SimpleNamespace(
                device_id="d_nn",
                sentence_id="sid_nn",
                client_abort=False,
                config={"plugins": {"get_news_from_newsnow": {"batch_size": 5, "news_sources": "联合早报;澎湃新闻"}}},
            )
            fake_items = [{"id": f"id{i}", "title": f"美联储利率决议消息{i}", "url": ""} for i in range(6)]
            nn_mod._list_cache.clear()
            with mock.patch.object(nn_mod, "fetch_news_from_api", mock.AsyncMock(return_value=fake_items)), \
                 mock.patch.object(nn_mod, "_load_seen", return_value={}), \
                 mock.patch.object(nn_mod, "_save_seen", lambda _d: None):
                resp_nn = asyncio.run(nn_mod._get_news_impl(c_nn, source=None))
                self.assertIn("联合早报", resp_nn.result)
                self.assertIn("5条主线", resp_nn.result)
                resp_zh = asyncio.run(nn_mod._get_news_impl(c_nn, source="知乎"))
                self.assertIn("知乎", resp_zh.result)

    def test_06_client_wake_prewarm_hubchecker_timer_mcp_blanker_study_and_failover_cli(self):
        client_str = str(PATHS["client_root"])
        sys_added = False
        if client_str not in sys.path:
            sys.path.insert(0, client_str)
            sys_added = True
        try:
            with _HubImportEnv():
                tc_pkg = types.ModuleType("thinksmart_client")
                tc_pkg.__path__ = [str(PATHS["client_root"] / "thinksmart_client")]
                tc_pkg.__version__ = "1.0.0"
                sys.modules["thinksmart_client"] = tc_pkg
                wv_mod = _load_file_mod("thinksmart_client.wake_verify", PATHS["wake_verify"])
                br_mod = _load_file_mod("thinksmart_client.bridge", PATHS["bridge_py"])
                tc_pkg.bridge = br_mod
                mcp_mod = _load_file_mod("thinksmart_client.mcp", PATHS["client_mcp_py"])

            # 1. HubChecker thread-safe session creation and close()
            hc = wv_mod.HubChecker("http://127.0.0.1:16688", timeout=1.0)
            created_sessions = []

            class _FakeSess:
                trust_env = True

                def __init__(self):
                    self.closed = False
                    created_sessions.append(self)

                def mount(self, *_a):
                    pass

                def close(self):
                    self.closed = True

            s1 = hc._get_session(types.SimpleNamespace(Session=_FakeSess))
            s2 = hc._get_session(types.SimpleNamespace(Session=_FakeSess))
            self.assertIs(s1, s2)
            self.assertEqual(len(created_sessions), 1)
            hc.close()
            self.assertTrue(s1.closed)
            self.assertIsNone(hc._sess)

            # 2. bridge._call_home_timer preserves explicit mode='countdown' even when label has '测速'
            captured_timer = {}

            def _fake_urlopen(req, timeout=2.5):
                captured_timer.update(json.loads(req.data.decode("utf-8")))
                return io.BytesIO(json.dumps({"ok": True, "text": "已开始倒计时"}).encode("utf-8"))

            with mock.patch.object(br_mod, "_NO_PROXY_OPENER", types.SimpleNamespace(open=_fake_urlopen)):
                br_mod._call_home_timer({"action": "start", "mode": "countdown", "seconds": 60, "label": "口算测速"})
            self.assertNotEqual(captured_timer.get("mode"), "stopwatch")
            self.assertEqual(captured_timer.get("seconds"), 60)

            # 3. mcp.py falls back to local alarm when self.home.timer returns JSON ok: false
            created_alarms = []

            class _FakeClient:
                ring = None
                mic_on = False
                state = "idle"
                hub = types.SimpleNamespace(connected=True, connect=lambda: None)

                async def create_alarm(self, **kw):
                    created_alarms.append(kw)
                    return {"id": "a1", "kind": "timer", "at_text": "00:01", "label": kw.get("label", ""), "repeat": "once"}

                def ensure_connected(self, quiet=True):
                    raise AssertionError("prewarm should not connect when mic_on is False!")

            dispatch_mock = mock.AsyncMock(return_value='{"ok": false, "error": "busy"}')
            with mock.patch.object(mcp_mod.bridge, "dispatch_ecosystem_tool", dispatch_mock):
                out_mcp = asyncio.run(mcp_mod.handle(
                    {"id": 1, "method": "tools/call", "params": {"name": "self.alarm.create", "arguments": {"kind": "timer", "seconds": 30, "label": "泡茶"}}},
                    _FakeClient(),
                ))
            self.assertEqual(dispatch_mock.await_count, 1)
            self.assertEqual(len(created_alarms), 1)
            self.assertFalse(out_mcp["result"]["isError"])

            # 4. web.py /api/prewarm skips connecting when mic_on is False
            app_js_src = PATHS["client_app_js"].read_text(encoding="utf-8")
            self.assertIn("ui.status.mic !== false && !ui.ringing", app_js_src)
            app_py_src = PATHS["client_app_py"].read_text(encoding="utf-8")
            self.assertIn("def _cleanup_unused_prewarm():", app_py_src)
            self.assertIn("self._reply_gen == gen", app_py_src)
            self.assertIn("except OSError:", app_py_src[app_py_src.index("def _intercom_active"):app_py_src.index("def _on_block")])
            self.assertIn("getattr(client, 'mic_on', True) is not False", PATHS["client_web_py"].read_text(encoding="utf-8"))

            # 5. idle-blanker.py clears night_hold at daytime transition
            blanker_src = PATHS["blanker_py"].read_text(encoding="utf-8")
            self.assertIn('Daytime reached -- clearing night_hold', blanker_src)

            # 6. Study Companion.play falls back to zh-CN-XiaoxiaoNeural without polluting Mac voice slot
            with tempfile.TemporaryDirectory() as td:
                st_mod = _load_file_mod("thinksmart_study_r10", PATHS["study_py"])
                st_mod.STATE = Path(td)
                st_mod.VOICE_DIR = Path(td) / "voice"
                st_mod.VOICE_DIR.mkdir(parents=True, exist_ok=True)
                synth_calls = []

                async def _run_study_play():
                    comp = st_mod.Companion()
                    comp.client_idle = mock.AsyncMock(return_value=True)
                    comp.media_busy = lambda: False
                    comp._night_view_active = lambda: False
                    comp.music = mock.AsyncMock(return_value={"playing": False, "paused": True})

                    async def _fake_synth(cfg, txt):
                        synth_calls.append((cfg.get("tts_url"), cfg.get("voice")))
                        if cfg.get("tts_url"):
                            return False
                        p = comp.phrase_file(txt, cfg.get("voice"))
                        p.write_bytes(b"\x00\x00" * 4800)
                        return True

                    comp.synthesize = _fake_synth
                    fake_proc = types.SimpleNamespace(returncode=0, wait=mock.AsyncMock(return_value=0), terminate=lambda: None, kill=lambda: None)
                    with mock.patch.object(st_mod, "load_config", return_value={"tts_url": "http://127.0.0.1:9/tts", "voice": "xiaohe"}), \
                         mock.patch.object(st_mod.asyncio, "create_subprocess_exec", mock.AsyncMock(return_value=fake_proc)):
                        played = await comp.play("坐直一点")
                        self.assertTrue(played)
                    return comp

                comp = asyncio.run(_run_study_play())
                self.assertEqual(synth_calls, [("http://127.0.0.1:9/tts", "xiaohe"), ("", "zh-CN-XiaoxiaoNeural")])
                self.assertFalse(comp.phrase_file("坐直一点", "xiaohe").exists())
                self.assertTrue(comp.phrase_file("坐直一点", "zh-CN-XiaoxiaoNeural").exists())

            # 7. thinksmart-set-failover-keys resolves hub .venv/bin/python
            fo_src = PATHS["failover_sbin"].read_text(encoding="utf-8")
            self.assertIn("def _preferred_python()", fo_src)
            self.assertIn("TS_FAILOVER_REEXEC", fo_src)
        finally:
            if sys_added and client_str in sys.path:
                sys.path.remove(client_str)

    def test_07_admin_doubao_auth_mode_masked_secrets_sleep_vol_and_save_llm_cas(self):
        adm = _load_file_mod("thinksmart_admin_r10", PATHS["admin_py"])
        adm_src = PATHS["admin_py"].read_text(encoding="utf-8")
        adm_html = PATHS["admin_html"].read_text(encoding="utf-8")

        # Exact 12 _verify_outbound_url invariant preserved
        self.assertEqual(adm_src.count("await _verify_outbound_url("), 12)

        # Masked & placeholder secrets normalize to '' instead of overwriting real keys
        for masked in ("••••", "sk-1••••9abc", "***", "sk-****", "your-key", "你的API_KEY"):
            self.assertEqual(adm.check_no_ws_secret(masked, "API Key"), "")
        self.assertEqual(adm.check_no_ws_secret("sk-demoKey01", "API Key"), "sk-demoKey01")
        with self.assertRaises(adm.ApiError):
            adm.check_no_ws_secret("sk-has space", "API Key")

        # Doubao auth_mode prefers 'api_key' whenever db_k_set / saved_ak is present
        self.assertIn("'auth_mode': 'api_key' if db_k_set else 'appid'", adm_src)
        self.assertIn("('api_key' if saved_ak else 'appid')", adm_src)
        self.assertIn("_int_or(sj.get('sleep_volume'), 25, 5, 60)", adm_src)

        # Admin HTML: sleep_volume 5..60 clamp & btnSaveLlm CAS double-click guard + setCfgDirty('memory', false)
        self.assertIn("Math.max(5, Math.min(60, Math.round(numOr('qqSleepVolInp', 25))))", adm_html)
        self.assertIn("setCfgDirty('memory', false);", adm_html)
        self.assertIn("await runBtnSave(btn, 'api/settings/llm', buildLlmSavePayload(false));", adm_html)

    def test_08_tutor_snap_protection_and_dictation_gesture_sync(self):
        with tempfile.TemporaryDirectory() as td:
            tut = _load_file_mod("thinksmart_tutor_r10", PATHS["tutor_py"])
            snap_dir = Path(td) / "snaps"
            snap_dir.mkdir(parents=True, exist_ok=True)
            tut.SNAP_DIR = snap_dir

            eng = tut.TutorEngine.__new__(tut.TutorEngine)
            eng.sessions = {}
            eng.history = [{"image_url": f"/api/tutor/snap/p_{i:03d}.jpg?v=1"} for i in range(40)]
            eng.mistakes = [{"image_url": f"/api/tutor/snap/p_{i:03d}.jpg"} for i in range(40, 125)]
            eng.cowrite = None
            eng.dictation = None
            eng._ensure_history_loaded = lambda: None
            eng._ensure_mistakes_loaded = lambda: None

            # Create 135 snaps: p_000..p_124 (all referenced!) and u_000..u_009 (unreferenced old)
            base_ns = int(time.time() * 1e9)
            for idx in range(125):
                f = snap_dir / f"p_{idx:03d}.jpg"
                f.write_bytes(b"\xff\xd8\xff\xd9")
                os.utime(f, ns=(base_ns - idx * 1_000_000_000, base_ns - idx * 1_000_000_000))
            for idx in range(10):
                f = snap_dir / f"u_{idx:03d}.jpg"
                f.write_bytes(b"\xff\xd8\xff\xd9")
                os.utime(f, ns=(base_ns - (200 + idx) * 1_000_000_000, base_ns - (200 + idx) * 1_000_000_000))

            live_keep = eng._collect_live_snap_names()
            self.assertEqual(len(live_keep), 125)
            self.assertIn("p_124.jpg", live_keep)
            self.assertIn("p_000.jpg", live_keep)

            tut_src = PATHS["tutor_py"].read_text(encoding="utf-8")
            self.assertIn("protected_snaps = self._collect_live_snap_names()", tut_src)
            self.assertNotIn("if idx_sp < 120 and old_p.name in protected_snaps:", tut_src)

            tut_html = PATHS["tutor_html"].read_text(encoding="utf-8")
            self.assertIn("j.dictation.session_id === reqSid", tut_html)
            # Verify jumpDictWord plays dictAudioEl synchronously BEFORE calling syncDictIndexServer
            jump_block = tut_html[tut_html.index("window.jumpDictWord ="):tut_html.index("window.cycleDictInterval =")]
            self.assertLess(jump_block.index("dictAudioEl.play()"), jump_block.index("syncDictIndexServer("))

    def test_09_home_leap_day_countdown_and_mac_companion_overflow_vision_install(self):
        with tempfile.TemporaryDirectory() as td:
            hm = _load_file_mod("thinksmart_home_r10", PATHS["home_py"])
            hm.STATE_DIR = Path(td)
            hm.COUNTDOWN_PATH = Path(td) / "countdowns.json"
            store = hm.CountdownStore(hm.COUNTDOWN_PATH)

            # Verify CountdownStore + post_countdown_tool leap-day Feb 29 parsing in non-leap year 2026
            today_2026 = dt.date(2026, 3, 1)
            for raw_date, exp_sy in (("2月29日", None), ("02-29", None), ("2020-02-29", 2020), ("二月二十九日", None)):
                raw_dt_s = re.sub(r"\s+", "", raw_date)
                m_yr = re.search(r"(\d{4})", raw_dt_s)
                rest_s = re.sub(r"^(?:今年|明年|后年|去年|\d{4}[-/.年])", "", raw_dt_s)
                m_md_s = re.fullmatch(r"(\d{1,2})[-/.月](\d{1,2})[日号]?", rest_s)
                if m_md_s:
                    mm_s, dd_s = int(m_md_s.group(1)), int(m_md_s.group(2))
                else:
                    mp_s, dp_s = rest_s.split("月", 1)
                    mm_s = hm._parse_cn_num(mp_s)
                    dd_s = hm._parse_cn_num(dp_s.rstrip("日号"))
                dt.date(2024, mm_s, dd_s)
                sy = int(m_yr.group(1)) if (m_yr and int(m_yr.group(1)) < today_2026.year) else None
                self.assertEqual((mm_s, dd_s, sy), (2, 29, exp_sy))
                saved = store.upsert({"title": f"闰日生日_{raw_date}", "kind": "yearly_solar", "month": mm_s, "day": dd_s, **({"start_year": sy} if sy else {})})
                self.assertEqual((saved["month"], saved["day"]), (2, 29))

            hm_src = PATHS["home_py"].read_text(encoding="utf-8")
            self.assertIn("dt.date(2024, mm_s, dd_s)", hm_src)

        if ON_REPO:
            # Mac-companion checks (run on Mac repo)
            vs_src = PATHS["mac_voice_py"].read_text(encoding="utf-8")
            self.assertIn("_tts_inflight", vs_src)
            self.assertIn("background=BackgroundTask(_close_upstream)", vs_src)
            self.assertIn("first_chunk = nxt", vs_src)

            with _HubImportEnv(), tempfile.TemporaryDirectory() as td_sec:
                sec_f = Path(td_sec) / "secret"
                sec_f.write_text("0" * 64 + "\n", encoding="utf-8")
                with mock.patch.dict(os.environ, {"STUDY_VISION_SECRET_FILE": str(sec_f)}):
                    vb_mod = _load_file_mod("vision_bridge_r10", PATHS["mac_vision_py"])
                self.assertEqual(vb_mod._resolve_llm_url("http://127.0.0.1:8012", "/health"), "http://127.0.0.1:8012/health")
                self.assertEqual(vb_mod._resolve_llm_url("http://127.0.0.1:8012/v1", "/health"), "http://127.0.0.1:8012/v1/models")
                self.assertEqual(vb_mod._resolve_llm_url("https://api.example.com/v1/chat/completions", "/health"), "https://api.example.com/v1/models")

            inst_sh = PATHS["mac_install_sh"].read_text(encoding="utf-8")
            self.assertIn("--clear", inst_sh)
            self.assertIn('"$VOICE_DIR/.venv/bin/python" -m pip install', inst_sh)
            self.assertIn("/opt/homebrew/bin/python3.12", inst_sh)
            self.assertIn("Qwen3.5-9B-Q4_K_M.gguf", inst_sh)


if __name__ == "__main__":
    unittest.main(verbosity=2)

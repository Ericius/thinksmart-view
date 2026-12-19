#!/opt/thinksmart-addons/venv/bin/python
"""Round 5 full-stack regression tests (2026-11-30 Antigravity).

Hermetic, zero-audio, zero-display-wake, zero-live-state-mutation suite covering:
1. XiaoZhi Hub DoubaoStreamASR PCM-safe receive_audio, helloHandle audio_format whitelist,
   ConnectionHandler inbound PCM passthrough, IndexStreamTTS conn.sample_rate propagation,
   Voice Client v2 pointercancel cancelMicHold, and Mac Companion public_gateway '..' traversal
   hardening + voice-server translation counter / overflow TTS close / SLM non-dict 400 guards.
2. Admin clean_folder_name hidden/metadata rejection, clash_tail '#' & '%2F..' traversal block,
   song_file active_reqs socket-idle guard, TTS preview independent state, Intercom _msg_origin_ok
   port/scheme parity + handle_admin '#' sanitization, Monitor display.close() lifecycle cleanup,
   screen-wake awake touch drain, BMA253 udev SYSTEMD_WANTS suppression, VCNL4200 ALS symlink check,
   and idle-blanker restart dark-state marker.
3. Tutor delete_history anti-resurrection barrier + session cancellation + orphan snap pruning,
   DictationManager _session_epoch stale extraction guard + failed/replaced dc_*.jpg cleanup,
   delete_mistake unreferenced snap cleanup, and #dictSnapModal inside #viewDictation.
4. Home holidays_extra 'work' list key, Inbox._sync_disk_locked voice pruning, get_message_audio 304
   missing-MP3 404 check, switchMpTab recording/playback cleanup, switchCalendar awaited conversion,
   and QQMusic _load_holidays_extra parity + sleep_wake_tick alarm/playback TOCTOU race protection.
"""
from __future__ import annotations

import asyncio
import collections
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _ensure_optional_web_stubs() -> None:
    try:
        import aiohttp  # noqa: F401
        return
    except ModuleNotFoundError:
        pass

    class _HTTPExc(Exception):
        status = 500

        def __init__(self, *args, **kwargs):
            super().__init__(*args)
            self.headers = kwargs.get("headers") or {}
            self.text = kwargs.get("text", "")

    class _HTTPNotFound(_HTTPExc):
        status = 404

    class _Response:
        def __init__(self, body=b"", status=200, headers=None, content_type=None, text=None, **kw):
            self.body = body if text is None else text.encode("utf-8")
            self.status = status
            self.headers = dict(headers or {})
            self.content_type = content_type

    web_mod = types.ModuleType("aiohttp.web")
    web_mod.middleware = lambda fn: fn
    web_mod.AppKey = lambda name, _tp=None: name
    web_mod.HTTPException = _HTTPExc
    web_mod.HTTPNotFound = _HTTPNotFound
    web_mod.Response = _Response
    web_mod.json_response = lambda data=None, status=200, headers=None, **kw: _Response(
        body=json.dumps(data or {}).encode("utf-8"), status=status, headers=headers, content_type="application/json"
    )
    for attr in ("Application", "StreamResponse", "FileResponse", "WebSocketResponse", "HTTPFound", "HTTPPermanentRedirect"):
        setattr(web_mod, attr, type(attr, (), {"__init__": lambda self, *a, **kw: None}))
    aio_mod = types.ModuleType("aiohttp")
    aio_mod.web = web_mod
    aio_mod.WSMsgType = types.SimpleNamespace(TEXT=1, BINARY=2, CLOSE=8, CLOSED=257, ERROR=258)
    for attr in ("ClientSession", "ClientTimeout", "ClientError", "ClientPayloadError", "TCPConnector"):
        setattr(aio_mod, attr, type(attr, (Exception if "Error" in attr else object,), {"__init__": lambda self, *a, **kw: None}))
    sys.modules["aiohttp"] = aio_mod
    sys.modules["aiohttp.web"] = web_mod
    yarl_mod = types.ModuleType("yarl")
    yarl_mod.URL = str
    sys.modules.setdefault("yarl", yarl_mod)


_ensure_optional_web_stubs()


def _find_paths() -> dict[str, Path]:
    here = Path(__file__).resolve().parent
    repo_dev = here.parent
    if (repo_dev / "admin/thinksmart-admin.py").is_file():
        root = repo_dev.parent
        return {
            "mode": Path("repo"),
            "root": root,
            "admin": repo_dev / "admin/thinksmart-admin.py",
            "admin_html": repo_dev / "admin/web/index.html",
            "intercom": repo_dev / "intercom/thinksmart-intercom.py",
            "monitor": repo_dev / "monitor/thinksmart-monitor.py",
            "wake": repo_dev / "system/bin/screen-wake-daemon.py",
            "vcnl": repo_dev / "system/bin/vcnl4200-proximity-daemon.py",
            "udev_bma": repo_dev / "configs/etc/udev/rules.d/99-bma253-power.rules",
            "blanker": repo_dev / "kiosk/idle-blanker.py",
            "sync_py": root / "tools/sync_device.py",
            "hub_srv": repo_dev / "xiaozhi-hub/main/xiaozhi-server",
            "client_pkg": repo_dev / "xiaozhi-client",
            "mac_gw": root / "mac-companion/voice-server/public_gateway.py",
            "mac_srv": root / "mac-companion/voice-server/server.py",
            "tutor": repo_dev / "tutor/thinksmart-tutor.py",
            "tutor_html": repo_dev / "tutor/web/index.html",
            "home": repo_dev / "home/thinksmart-home.py",
            "home_html": repo_dev / "home/web/index.html",
            "qqmusic": repo_dev / "qqmusic/thinksmart-qqmusic.py",
        }
    return {
        "mode": Path("device"),
        "root": Path("/opt/thinksmart-addons"),
        "admin": Path("/usr/local/bin/thinksmart-admin.py"),
        "admin_html": Path("/usr/local/share/thinksmart-admin/index.html"),
        "intercom": Path("/usr/local/bin/thinksmart-intercom.py"),
        "monitor": Path("/usr/local/bin/thinksmart-monitor.py"),
        "wake": Path("/usr/local/bin/screen-wake-daemon.py"),
        "vcnl": Path("/usr/local/bin/vcnl4200-proximity-daemon.py"),
        "udev_bma": Path("/etc/udev/rules.d/99-bma253-power.rules"),
        "blanker": Path("/usr/local/bin/idle-blanker.py"),
        "sync_py": Path("/nonexistent"),
        "hub_srv": Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server"),
        "client_pkg": Path("/opt/thinksmart/client/1.0.0-self"),
        "mac_gw": Path("/nonexistent"),
        "mac_srv": Path("/nonexistent"),
        "tutor": Path("/usr/local/bin/thinksmart-tutor.py"),
        "tutor_html": Path("/usr/local/share/thinksmart-tutor/index.html"),
        "home": Path("/usr/local/bin/thinksmart-home.py"),
        "home_html": Path("/usr/local/share/thinksmart-home/index.html"),
        "qqmusic": Path("/usr/local/bin/thinksmart-qqmusic.py"),
    }


PATHS = _find_paths()
for _extra_sys_p in (PATHS["blanker"].parent, Path("/usr/local/bin")):
    if _extra_sys_p.is_dir() and str(_extra_sys_p) not in sys.path:
        sys.path.insert(0, str(_extra_sys_p))


def _load_mod(name: str, path: Path, env_patch: dict[str, str] | None = None):
    old_env = {}
    if env_patch:
        for k, v in env_patch.items():
            old_env[k] = os.environ.get(k)
            os.environ[k] = v
    try:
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
        sys.modules[name] = mod
        exec(compile(src, str(path), "exec"), mod.__dict__)
        return mod
    finally:
        for k, prev in old_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev


class Round5FullCheckTests(unittest.TestCase):
    def test_1_hub_client_and_mac_companion_guards(self):
        hub_srv = PATHS["hub_srv"]
        doubao_src = (hub_srv / "core/providers/asr/doubao_stream.py").read_text(encoding="utf-8")
        hello_src = (hub_srv / "core/handle/helloHandle.py").read_text(encoding="utf-8")
        conn_src = (hub_srv / "core/connection.py").read_text(encoding="utf-8")
        idx_tts_src = (hub_srv / "core/providers/tts/index_stream.py").read_text(encoding="utf-8")

        # 1. DoubaoStreamASR.receive_audio guards missing self.decoder_opus in PCM mode
        self.assertIn('dec = getattr(self, "decoder_opus", None)', doubao_src)
        self.assertNotIn("if self.decoder_opus is not None:", doubao_src)

        # 2. helloHandle whitelists audio_format in ('opus', 'pcm')
        self.assertIn('if format in ("opus", "pcm"):', hello_src)

        # 3. ConnectionHandler passes raw 16-bit PCM frames to ASR when conn.audio_format == 'pcm'
        self.assertGreaterEqual(conn_src.count('getattr(self, "audio_format", "opus") == "pcm"'), 2)
        self.assertIn("len(message) & ~1", conn_src)
        self.assertIn("len(audio_data) & ~1", conn_src)

        # 4. IndexStreamTTS uses _conn_sample_rate() instead of hardcoded 24000
        self.assertIn("def _conn_sample_rate(self) -> int:", idx_tts_src)
        self.assertEqual(idx_tts_src.count("sample_rate=self._conn_sample_rate()"), 2)

        # 5. Voice Client v2 app.js uses cancelMicHold on pointercancel
        app_js = (PATHS["client_pkg"] / "web/v2/app.js").read_text(encoding="utf-8")
        self.assertIn("function cancelMicHold(", app_js)
        self.assertIn("$('btnMic').addEventListener('pointercancel', cancelMicHold)", app_js)
        self.assertNotIn("addEventListener('pointercancel', release)", app_js)

        # 6. Mac Companion gateway traversal & voice-server lifecycle checks (when running in repo)
        if PATHS["mac_gw"].is_file():
            gw_src = PATHS["mac_gw"].read_text(encoding="utf-8")
            self.assertIn('any(seg in ("", ".", "..") for seg in path.rstrip("/").split("/"))', gw_src)
            # Extract and directly test _allowed() with traversal payloads
            ns_gw: dict = {
                "_SAFE_PATH_RE": re.compile(r"^[A-Za-z0-9._/-]+$"),
                "ALLOWED": (
                    ("POST", "tts"),
                    ("POST", "v1/audio/speech"),
                    ("POST", "v1/audio/transcriptions"),
                    ("GET", "v1/models"),
                    ("GET", "translation/v1/"),
                    ("POST", "translation/v1/"),
                    ("POST", "study/v1"),
                )
            }
            m_fn = re.search(r"def _allowed\(method: str, path: str\) -> bool:\n(?:    .*\n)+", gw_src)
            self.assertIsNotNone(m_fn)
            exec(m_fn.group(0), ns_gw)
            allowed = ns_gw["_allowed"]
            self.assertTrue(allowed("POST", "translation/v1/chat/completions"))
            self.assertTrue(allowed("GET", "v1/models"))
            self.assertFalse(allowed("POST", "translation/v1/../../slm/v1/chat/completions"))
            self.assertFalse(allowed("POST", "translation/v1/./chat/completions"))
            self.assertFalse(allowed("POST", "/translation/v1/chat/completions"))
            self.assertFalse(allowed("POST", "translation/v1//chat/completions"))
            self.assertFalse(allowed("POST", "translation\\v1\\chat"))

        if PATHS["mac_srv"].is_file():
            srv_src = PATHS["mac_srv"].read_text(encoding="utf-8")
            self.assertIn("background=BackgroundTask(_close_upstream)", srv_src)
            self.assertIn("except BaseException:", srv_src)
            self.assertIn("JSON body must be an object", srv_src)
            self.assertIn("e.close()", srv_src)

    def test_2_admin_intercom_monitor_and_system_daemons(self):
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            adm = _load_mod(
                "ts_adm_r5",
                PATHS["admin"],
                {
                    "ADMIN_STATE": str(tdp / "admin"),
                    "ADMIN_RESTORE_BACKUP_DIR": str(tdp / "admin/restore-backups"),
                    "ADMIN_UPDATE_STATE": str(tdp / "update"),
                    "ADMIN_MUSIC_LOCAL": str(tdp / "music_local"),
                    "ADMIN_MUSIC_HUB": str(tdp / "music_hub"),
                    "ADMIN_MUSIC_USB": str(tdp / "music_usb"),
                    "ADMIN_MIHOMO_CFG": str(tdp / "mihomo/config.yaml"),
                    "ADMIN_HUB_DIR": str(tdp / "hub"),
                    "ADMIN_HOME_STATE": str(tdp / "home"),
                    "ADMIN_STUDY_STATE": str(tdp / "study"),
                    "ADMIN_TUTOR_STATE": str(tdp / "tutor"),
                    "ADMIN_MONITOR_STATE": str(tdp / "monitor"),
                    "ADMIN_CLIENT_CFG": str(tdp / "client/config.json"),
                    "ADMIN_CLIENT_ALARMS": str(tdp / "client/alarms.json"),
                    "ADMIN_QQ_CFG_DIR": str(tdp / "qq"),
                    "ADMIN_QW_CFG_DIR": str(tdp / "qw"),
                },
            )
            # 1. clean_folder_name preserves '../x' -> '_x' while rejecting ghost _skip_name / system folders
            self.assertEqual(adm.clean_folder_name("../x"), "_x")
            with self.assertRaises(adm.ApiError):
                adm.clean_folder_name("$RECYCLE.BIN")
            with self.assertRaises(adm.ApiError):
                adm.clean_folder_name("unfinished.part")
            with self.assertRaises(adm.ApiError):
                adm.clean_folder_name("System Volume Information")
            with self.assertRaises(adm.ApiError):
                adm.clean_folder_name("system volume information")

            # 2. clash_tail preserves Chinese/encoded slash proxy names while blocking '#' and '..' subsegments
            mk_req = lambda t: types.SimpleNamespace(raw_path=f"/admin/api/clash/{t}", method="GET")
            self.assertEqual(adm.clash_tail(mk_req("proxies/%E9%A6%99%2F1/delay")), "proxies/%E9%A6%99%2F1/delay")
            self.assertEqual(adm.clash_tail(mk_req("proxies/HK%2001/delay")), "proxies/HK%2001/delay")
            for bad_tail in (
                "proxies/foo#bar/delay",
                "proxies/%2e%2e/configs",
                "proxies/a%2F..%2Fb/delay",
                "proxies/a%5Cb/delay",
            ):
                with self.assertRaises(adm.ApiError):
                    adm.clash_tail(mk_req(bad_tail))

            # 3. _admin_busy includes active_reqs, and song_file uses _TrackedFileResponse
            adm_src = PATHS["admin"].read_text(encoding="utf-8")
            self.assertIn("getattr(admin, 'active_reqs', 0) > 0", adm_src)
            self.assertIn("class _TrackedFileResponse(web.FileResponse):", adm_src)
            self.assertIn("return _TrackedFileResponse(self, p, headers=hdrs)", adm_src)

            # 4. Admin web independent TTS preview state
            adm_html = PATHS["admin_html"].read_text(encoding="utf-8")
            self.assertIn("ttsPvPlaying: false", adm_html)
            self.assertIn("cfgUi.ttsPvPlaying", adm_html)

            # 5. Intercom _msg_origin_ok port/scheme parity + handle_admin '#' block
            ic_src = PATHS["intercom"].read_text(encoding="utf-8")
            self.assertIn('"#"', ic_src)
            self.assertIn("unq_path = urllib.parse.unquote(path_only)", ic_src)
            ic_mod = _load_mod(
                "ts_ic_r5",
                PATHS["intercom"],
                {"ADMIN_STATE": str(tdp / "ic_admin")},
            )
            self.assertFalse(
                ic_mod._msg_origin_ok(
                    {"origin": "https://view.example.com:8443", "host": "view.example.com:9443", "x-forwarded-proto": "https"},
                    peer="203.0.113.9",
                )
            )
            self.assertFalse(
                ic_mod._msg_origin_ok(
                    {"origin": "http://view.example.com:8443", "host": "view.example.com:8443", "x-forwarded-proto": "https"},
                    peer="203.0.113.9",
                )
            )
            self.assertTrue(
                ic_mod._msg_origin_ok(
                    {"origin": "https://view.example.com:8443", "host": "view.example.com:8443", "x-forwarded-proto": "https"},
                    peer="203.0.113.9",
                )
            )

            # 6. Monitor closes self.display in lifecycle teardown
            mon_src = PATHS["monitor"].read_text(encoding="utf-8")
            self.assertIn("close_disp = getattr(self.display, 'close', None)", mon_src)
            self.assertIn("await close_disp()", mon_src)

            # 7. Screen-wake drains touch_fd while awake, BMA253 clears SYSTEMD_WANTS, VCNL4200 guards symlink, blanker checks restart marker
            wake_src = PATHS["wake"].read_text(encoding="utf-8")
            self.assertIn("if not entered_off:\n                                    pressed, touch_carry = _extract_touch_down", wake_src)
            self.assertIn("if entered_off:\n                            touch_carry = b''\n                        elif got_touch:", wake_src)
            self.assertIn("if off and got_touch and (time.monotonic() - off_since) >= OFF_TOUCH_GRACE_SECONDS", wake_src)
            self.assertIn("got_on_touch = True", wake_src)
            bma_rules = PATHS["udev_bma"].read_text(encoding="utf-8")
            self.assertIn('ENV{SYSTEMD_WANTS}=""', bma_rules)
            vcnl_src = PATHS["vcnl"].read_text(encoding="utf-8")
            self.assertIn("if ALS_RESULT.is_symlink():", vcnl_src)
            blanker_src = PATHS["blanker"].read_text(encoding="utf-8")
            self.assertIn("except (SystemExit, KeyboardInterrupt):", blanker_src)
            self.assertIn(".blanker-restarting", blanker_src)

    def test_3_tutor_dictation_history_and_snap_isolation(self):
        tutor_html = PATHS["tutor_html"].read_text(encoding="utf-8")
        self.assertIn('id="dictSnapModal"', tutor_html)
        self.assertIn('id="dictSnapModalImg"', tutor_html)
        self.assertIn("window.closeDictSnap =", tutor_html)
        # Ensure #snapModal remains inside #viewBoard while #dictSnapModal is inside #viewDictation
        vb_idx = tutor_html.index('id="viewBoard"')
        vd_idx = tutor_html.index('id="viewDictation"')
        sm_idx = tutor_html.index('id="snapModal"')
        dsm_idx = tutor_html.index('id="dictSnapModal"')
        self.assertTrue(vb_idx < sm_idx < vd_idx < dsm_idx)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            tut = _load_mod(
                "ts_tut_r5",
                PATHS["tutor"],
                {
                    "TUTOR_STATE": str(tdp),
                    "TUTOR_STUDY_CONFIG": str(tdp / "study_cfg.json"),
                    "TUTOR_STUDY_SECRET": str(tdp / "study.secret"),
                    "TUTOR_OPEN_SIGNAL": str(tdp / "tutor-open.json"),
                    "TUTOR_DISPLAY_SOCK": str(tdp / "disp.sock"),
                    "TUTOR_IIO_DIR": str(tdp / "iio"),
                },
            )
            tut.STATE_DIR = tdp
            tut.SNAP_DIR = tdp / "snaps"
            tut.HIST_PATH = tdp / "history.json"
            tut.MISTAKE_PATH = tdp / "mistakes.json"
            tut.SNAP_DIR.mkdir(parents=True, exist_ok=True)

            # 1. delete_history marks session _deleted, blocks _save_to_history resurrection, and prunes orphan snap
            eng = tut.TutorEngine.__new__(tut.TutorEngine)
            eng.sessions = collections.OrderedDict()
            eng.history = []
            eng.mistakes = []
            eng.active_session_id = "s_del_1"
            eng._hist_loaded_path = tut.HIST_PATH
            eng._hist_sig = None
            eng._ensure_history_loaded = lambda: None
            eng._ensure_mistakes_loaded = lambda: None
            cancelled = []
            eng._cancel_previous_session_work = lambda: cancelled.append(True)
            eng.phone_studio = types.SimpleNamespace(prune_deleted_sessions=lambda **kw: None)
            eng.cowrite = None
            eng.dictation = None

            orphan_snap = "1732999999_a1b2c3.jpg"
            kept_snap = "1732999999_keep99.jpg"
            (tut.SNAP_DIR / orphan_snap).write_bytes(b"\xff\xd8\xff\xd9")
            (tut.SNAP_DIR / kept_snap).write_bytes(b"\xff\xd8\xff\xd9")
            sess_live = {
                "id": "s_del_1",
                "title": "测试题",
                "question": "1+1=?",
                "mode": "fast",
                "source": "photo",
                "image_url": f"/api/tutor/snap/{orphan_snap}",
                "created_at": 1732999999,
                "steps": [{"step": 1, "title": "第一步", "board": "2", "speak": "二"}],
            }
            eng.sessions["s_del_1"] = sess_live
            eng.mistakes = [{"id": "m_keep", "image_url": f"/api/tutor/snap/{kept_snap}", "graduated": False}]

            eng.delete_history(sid="s_del_1")
            self.assertTrue(sess_live.get("_deleted"))
            self.assertEqual(len(cancelled), 1)
            self.assertFalse((tut.SNAP_DIR / orphan_snap).exists())
            self.assertTrue((tut.SNAP_DIR / kept_snap).exists())

            # Simulate late streaming task trying to resurrect deleted session
            eng._save_to_history(sess_live)
            self.assertEqual(eng.history, [])
            self.assertEqual(eng.update_progress("s_del_1", {"solved": True}), {"ok": False})

            # 2. DictationManager _session_epoch aborts stale extract_and_start without clobbering newer session
            dm = tut.DictationManager(eng)
            dm._schedule_prefetch = lambda idx=0: None

            async def _fake_post_chat(_mode, _msgs, **_kw):
                # User starts a preset pack while photo extraction is in flight!
                dm.start_from_text("苹果 香蕉", title="新词表")
                return '{"title":"旧照片词表","items":[{"word":"旧词","hint":"旧提示"}]}'

            eng._post_chat_once = _fake_post_chat
            with mock.patch.object(tut, "_prep_dictation_jpeg_sync", return_value=b"\xff\xd8\xff\xd9"):
                with self.assertRaises(RuntimeError):
                    asyncio.run(dm.extract_and_start(image_bytes=b"\xff\xd8\xff\xd9"))
            self.assertEqual(dm.title, "新词表")
            self.assertEqual([x["word"] for x in dm.items], ["苹果", "香蕉"])
            self.assertEqual(dm.last_error, "")

            # 3. DictationManager grade_sheet cleans up orphan dc_*.jpg when AI call fails
            async def _fail_post_chat(_mode, _msgs, **_kw):
                raise RuntimeError("upstream boom")

            eng._post_chat_once = _fail_post_chat
            before_dc = set(tut.SNAP_DIR.glob("dc_*.jpg"))
            with mock.patch.object(tut, "_prep_dictation_jpeg_sync", return_value=b"\xff\xd8\xff\xd9"):
                with self.assertRaises(RuntimeError):
                    asyncio.run(dm.grade_sheet(image_bytes=b"\xff\xd8\xff\xd9"))
            after_dc = set(tut.SNAP_DIR.glob("dc_*.jpg"))
            self.assertEqual(after_dc, before_dc)

    def test_4_home_inbox_calendar_and_qqmusic_wake_race(self):
        home_html = PATHS["home_html"].read_text(encoding="utf-8")
        self.assertIn("if (abortScrRec) abortScrRec();", home_html)
        self.assertIn("toast('公农历换算失败，请稍后重试');", home_html)

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            os.chmod(tdp, 0o700)
            hol_path = tdp / "holidays_extra.json"
            hol_path.write_text(
                json.dumps(
                    {
                        "work": ["2026-10-10"],
                        "2026-10-08": "off",
                        "2026-10-11": {"work": True},
                    }
                ),
                encoding="utf-8",
            )
            os.chmod(hol_path, 0o600)

            # 1. Home holidays_extra 'work' list + Inbox._sync_disk_locked voice prune + 304 missing-MP3 -> 404
            home = _load_mod(
                "ts_home_r5",
                PATHS["home"],
                {
                    "HOLIDAYS_EXTRA_PATH": str(hol_path),
                    "STATE_DIRECTORY": str(tdp / "home_state"),
                    "HOME_IIO_DIR": str(tdp / "iio"),
                    "HOME_QW_JWT_DIR": str(tdp / "qw"),
                    "STUDY_STATE_DIR": str(tdp / "study_state"),
                },
            )
            home.CONFIG_PATH = tdp / "config.json"
            home._HOLIDAYS_EXTRA_CACHE["stamp"] = None
            h_days = home._holidays_extra()
            import datetime as dt

            self.assertIs(h_days.get(dt.date(2026, 10, 10)), True)
            self.assertIs(h_days.get(dt.date(2026, 10, 8)), False)
            self.assertIs(h_days.get(dt.date(2026, 10, 11)), True)

            msg_file = tdp / "inbox" / "messages.json"
            inbox = home.Inbox(msg_file)
            v_item = inbox.add_voice(b"\xff\xfb\x90\x64" * 80, 2.5, source="phone", who="妈妈")
            vid = v_item["id"]
            mp3_path = inbox.voice_dir / f"{vid}.mp3"
            self.assertTrue(mp3_path.is_file())

            # External backup/process clears messages.json -> _sync_disk_locked prunes orphan .mp3
            bump_ns = os.stat(msg_file).st_mtime_ns + 2_000_000
            msg_file.write_text("[]", encoding="utf-8")
            os.utime(msg_file, ns=(bump_ns, bump_ns))
            inbox.sync_disk()
            self.assertFalse(mp3_path.exists())

            # Verify get_message_audio 304 check rejects missing .mp3 in source
            home_src = PATHS["home"].read_text(encoding="utf-8")
            self.assertIn("_reg_file_sig(inbox.voice_dir / f'{msg_id}.mp3') is not None", home_src)

            # 2. QQMusic _load_holidays_extra parity + sleep_wake_tick alarm race protection
            qq = _load_mod(
                "ts_qq_r5",
                PATHS["qqmusic"],
                {"HOLIDAYS_EXTRA_PATH": str(hol_path)},
            )
            qq._HOLIDAYS_EXTRA_CACHE["sig"] = "unset"
            q_map = qq._load_holidays_extra(hol_path)
            self.assertIs(q_map.get("2026-10-10"), True)
            self.assertIs(q_map.get("2026-10-08"), False)
            self.assertIs(q_map.get("2026-10-11"), True)

            # Simulate alarm preemption right as sleep_wake_tick calls set_volume(v0)
            qq.SUNRISE_PATH = tdp / "sunrise.json"
            qq.NIGHT_VIEW_PATH = tdp / "night_view.json"
            qq.SLEEP_STATE_PATH = tdp / "sleep_state.json"
            qq.CALL_FLAG_PATH = tdp / "call_active"
            qq.MIRROR_FLAG_PATH = tdp / "mirror_active"

            e = object.__new__(qq.QQMusicEngine)
            e._lock = threading.Lock()
            e.queue, e.index, e.playing, e.paused = [], 0, False, False
            e.alarm_ringing, e.ducked, e.bt_streaming = False, False, False
            e.sleep_mode, e.sleep_deadline, e.sleep_total, e.sleep_tracks_left = None, 0.0, 0, 0
            e.sleep_fade, e.sleep_night, e.sleep_started_mono, e.sleep_ends_wall = 60, False, 0.0, None
            e._sg_last, e.sleep_session, e._sleep_idle_since = (1.0, 0.0), None, None
            t_fri_morning = time.mktime((2026, 11, 13, 6, 30, 5, 0, 0, -1))
            e._sleep_state = {"last_started": int(t_fri_morning - 8 * 3600)}
            e._preview, e._wake = None, None
            e.ambient_preset, e.ambient_layer, e.volume = None, None, 48
            calls = []

            def _set_volume_with_alarm_race(vol=None, delta=None):
                calls.append(("volume", vol))
                e.volume = vol
                # Alarm fires mid-transition right after set_volume(20)!
                e.alarm_ringing = True
                e.on_alarm_ringing()
                return vol

            def _set_ambient(preset, volume=None, layer=None, layer_gain=None):
                calls.append(("ambient", preset, layer))
                e.ambient_preset = None if preset == "off" else preset
                return {"ok": True}

            e.set_volume = _set_volume_with_alarm_race
            e.set_ambient = _set_ambient
            e._snap_sleep_state_locked = lambda: dict(e._sleep_state)

            with mock.patch.object(qq.time, "time", return_value=t_fri_morning), mock.patch.object(
                qq, "_write_sleep_state", lambda d: None
            ):
                e.sleep_wake_tick()

            # Ambient birdsong and sunrise MUST NOT start when preempted by alarm during set_volume!
            self.assertEqual(calls, [("volume", 20)])
            self.assertIsNone(e._wake)
            self.assertIsNone(e.ambient_preset)
            self.assertFalse(qq.SUNRISE_PATH.exists())
            self.assertEqual(e._sleep_state.get("restore", {}).get("day_volume"), 48)
            if hasattr(home, "_IO_POOL"):
                home._IO_POOL.shutdown(wait=False)


def tearDownModule() -> None:
    loop = getattr(asyncio.get_event_loop_policy()._local, "_loop", None)
    if loop is not None and not loop.is_running() and not loop.is_closed():
        loop.close()


if __name__ == "__main__":
    unittest.main()

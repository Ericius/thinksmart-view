#!/usr/bin/env python3
"""Round 1 Real-World Usage Test & Security/UX Hardening Regression Suite (2026-12-01).

Verifies end-to-end fixes discovered during live multi-turn voice, camera, Tutor/Dictation/Cowrite,
Study Companion, Intercom, Admin, and Mac-companion real-world usage & security fuzzing.
"""
import asyncio
import base64
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock

DEV_ROOT = pathlib.Path("/opt/thinksmart/client/current")
HUB_ROOT = pathlib.Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server")
REPO_DEV = pathlib.Path(__file__).resolve().parent.parent

if not DEV_ROOT.is_dir():
    DEV_ROOT = REPO_DEV / "xiaozhi-client"
if not HUB_ROOT.is_dir():
    HUB_ROOT = REPO_DEV / "xiaozhi-hub/main/xiaozhi-server"


def _resolve_device_file(live_path: str, repo_rel: str) -> pathlib.Path:
    lp = pathlib.Path(live_path)
    return lp if lp.is_file() else (REPO_DEV / repo_rel)


def _load_mod(name: str, path: pathlib.Path):
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        fake_web = type(sys)("aiohttp.web")
        fake_web.middleware = lambda f: f
        fake_web.Application = lambda *a, **k: {}
        fake_web.Response = object
        fake_web.StreamResponse = object
        fake_web.WebSocketResponse = object
        fake_web.Request = object
        fake_web.HTTPException = Exception
        fake_web.HTTPForbidden = Exception
        fake_web.HTTPBadRequest = Exception
        fake_web.HTTPNotFound = Exception
        fake_aio = type(sys)("aiohttp")
        fake_aio.web = fake_web
        fake_aio.ClientSession = object
        fake_aio.ClientError = Exception
        fake_aio.ClientPayloadError = Exception
        fake_aio.WSMsgType = type("WSMsgType", (), {"TEXT": 1, "BINARY": 2, "CLOSE": 8, "CLOSED": 257, "ERROR": 258})
        sys.modules["aiohttp"] = fake_aio
        sys.modules["aiohttp.web"] = fake_web
    try:
        import yarl  # noqa: F401
    except ImportError:
        fake_yarl = type(sys)("yarl")
        fake_yarl.URL = lambda u, **k: u
        sys.modules["yarl"] = fake_yarl
    try:
        import yaml  # noqa: F401
    except ImportError:
        fake_yaml = type(sys)("yaml")
        fake_yaml.safe_load = lambda *a, **k: {}
        fake_yaml.safe_dump = lambda *a, **k: ""
        sys.modules["yaml"] = fake_yaml
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRound1RealUsageFixes(unittest.TestCase):
    def test_01_hub_compound_utterance_multitool_weather_news_and_timestamps(self):
        mcp_exec_p = HUB_ROOT / "core/providers/tools/device_mcp/mcp_executor.py"
        conn_p = HUB_ROOT / "core/connection.py"
        chat_hist_p = HUB_ROOT / "core/agent/chat_history.py"
        wx_p = HUB_ROOT / "plugins_func/functions/get_weather.py"
        news_p = HUB_ROOT / "plugins_func/functions/get_news_from_newsnow.py"
        adm_h_p = HUB_ROOT / "core/admin/admin_handler.py"

        mcp_src = mcp_exec_p.read_text(encoding="utf-8")
        self.assertIn("_is_single_control_utterance", mcp_src)
        self.assertIn("conn=conn", mcp_src)

        # Verify 4-arg backward compatibility AND compound-utterance suppression via Hub venv if available
        if str(HUB_ROOT) not in sys.path:
            sys.path.insert(0, str(HUB_ROOT))
        with tempfile.TemporaryDirectory(prefix="ts_r14_hub_") as _hub_tmp_cwd:
            try:
                _prev_cwd = os.getcwd()
            except OSError:
                _prev_cwd = "/tmp"
            os.chdir(_hub_tmp_cwd)
            try:
                from core.providers.tools.device_mcp.mcp_executor import DeviceMCPExecutor
                # 1) Legacy 4-arg call still works
                r_legacy = DeviceMCPExecutor._fast_deterministic_reply(
                    "self_audio_speaker_set_volume", {"volume": 35}, {"success": True, "volume": 35}, ""
                )
                self.assertIn("35", r_legacy)
                # 2) Pure short command -> fast deterministic reply
                fake_single = type("C", (), {"_current_turn_query": "把音量调到百分之二十", "_current_turn_tool_count": 1})()
                self.assertIn(
                    "20",
                    DeviceMCPExecutor._fast_deterministic_reply(
                        "self_audio_speaker_set_volume", {"volume": 20}, {"success": True, "volume": 20}, "", conn=fake_single
                    ),
                )
                # 3) Compound command ("把音量调到15，顺便告诉我今天农历几月初几") -> returns "" so REQLLM answers both!
                fake_compound = type("C", (), {"_current_turn_query": "把音量调到百分之十五，顺便告诉我今天农历几月初几", "_current_turn_tool_count": 1})()
                self.assertEqual(
                    DeviceMCPExecutor._fast_deterministic_reply(
                        "self_audio_speaker_set_volume", {"volume": 15}, {"success": True, "volume": 15}, "", conn=fake_compound
                    ),
                    "",
                )
                # 4) Multi-tool turn (_current_turn_tool_count=2) -> returns ""
                fake_multi = type("C", (), {"_current_turn_query": "回主页", "_current_turn_tool_count": 2})()
                self.assertEqual(
                    DeviceMCPExecutor._fast_deterministic_reply(
                        "self_screen_navigate", {"page": "home"}, {"success": True, "page": "home"}, "", conn=fake_multi
                    ),
                    "",
                )
            except ImportError:
                pass
            finally:
                try:
                    os.chdir(_prev_cwd)
                except OSError:
                    os.chdir("/tmp")

        conn_src = conn_p.read_text(encoding="utf-8")
        self.assertIn("if need_llm_tools and record_tools:", conn_src)
        self.assertIn("need_llm_tools = record_tools + need_llm_tools", conn_src)
        self.assertIn("_prompt_enhanced_date", conn_src)

        ch_src = chat_hist_p.read_text(encoding="utf-8")
        self.assertIn('m._turn_hm = time.strftime("%H:%M", lt)', ch_src)
        self.assertIn('time.strftime("%m-%d %H:%M", lt)', ch_src)

        wx_src = wx_p.read_text(encoding="utf-8")
        self.assertIn('"/api/home/weather/detail?" + urllib.parse.urlencode({"city": clean})', wx_src)

        news_src = news_p.read_text(encoding="utf-8")
        self.assertIn("_DEVICE_LAST_BATCH", news_src)

        adm_h_src = adm_h_p.read_text(encoding="utf-8")
        self.assertIn("_MEDIA_POOL", adm_h_src)
        self.assertIn("self._blocking_media(", adm_h_src)

    def test_02_client_relative_volume_music_fav_dictation_followup_and_overlay(self):
        mcp_p = DEV_ROOT / "thinksmart_client/mcp.py"
        bridge_p = DEV_ROOT / "thinksmart_client/bridge.py"
        app_p = DEV_ROOT / "thinksmart_client/app.py"
        qq_p = _resolve_device_file("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
        ov_p = _resolve_device_file("/usr/local/share/thinksmart-monitor/home_overlay.js", "monitor/web/home_overlay.js")

        mcp_src = mcp_p.read_text(encoding="utf-8")
        self.assertIn("'change': {'type': 'integer', 'minimum': -100, 'maximum': 100", mcp_src)
        self.assertIn("raw_chg = args.get('change')", mcp_src)

        br_src = bridge_p.read_text(encoding="utf-8")
        self.assertIn("_call_music_fav_or_status", br_src)
        self.assertIn("_suppress_active_client_followup", br_src)
        self.assertIn("'fav', 'unfav', 'status'", br_src)

        app_src = app_p.read_text(encoding="utf-8")
        self.assertIn("_suppress_followup_once", app_src)

        qq_src = qq_p.read_text(encoding="utf-8")
        self.assertIn("'收藏这首'", qq_src)
        self.assertIn("qq_fav_set(cur_mid, True)", qq_src)

        ov_src = ov_p.read_text(encoding="utf-8")
        self.assertIn("playingVoiceItem", ov_src)
        self.assertIn("↻ 重听", ov_src)
        self.assertIn("cmd: 'pauseAudio'", ov_src)
        self.assertIn("if (!vcTurnTool || !detectRichSpec('', '', vcTurnTool))", ov_src)

    def test_03_tutor_image_bomb_guard_builtin_cam_dictation_grading_and_print(self):
        tut_p = _resolve_device_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
        tut_idx_p = _resolve_device_file("/usr/local/share/thinksmart-tutor/index.html", "tutor/web/index.html")
        tut_mob_p = _resolve_device_file("/usr/local/share/thinksmart-tutor/mobile.html", "tutor/web/mobile.html")

        tut_src = tut_p.read_text(encoding="utf-8")
        self.assertIn("os.environ.get('TUTOR_STATE_DIR')", tut_src)
        self.assertIn("_PILImage.MAX_IMAGE_PIXELS = 25_000_000", tut_src)
        self.assertIn("im0.width * im0.height > 25_000_000", tut_src)
        self.assertIn("async def _capture_builtin_intercom_jpeg(", tut_src)
        self.assertIn("prev_hn == hn_eb", tut_src)
        self.assertIn("self.enroll_mistakes()", tut_src)
        self.assertIn("sem = asyncio.Semaphore(3)", tut_src)

        # Check grade_sheet returns public_state() OUTSIDE _grading_lock
        idx_gs = tut_src.index("async def grade_sheet(")
        idx_enr = tut_src.index("def enroll_mistakes(", idx_gs)
        gs_body = tut_src[idx_gs:idx_enr]
        self.assertIn("        return self.public_state()\n", gs_body)
        self.assertNotIn("                return self.public_state()\n", gs_body)

        idx_html = tut_idx_p.read_text(encoding="utf-8")
        self.assertIn("d.cmd === 'pauseAudio'", idx_html)
        self.assertIn("pollUntilXiaoZhiQuiet", idx_html)

        mob_html = tut_mob_p.read_text(encoding="utf-8")
        self.assertIn("const maxQLines = items.length >= 6 ? 5 : 7;", mob_html)

    def test_04_study_dark_room_midnight_split_blanker_and_home_wake(self):
        stu_p = _resolve_device_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py")
        par_p = _resolve_device_file("/usr/local/share/thinksmart-study/parent.html", "study/web/parent.html")
        blk_p = _resolve_device_file("/usr/local/bin/idle-blanker.py", "kiosk/idle-blanker.py")
        hom_p = _resolve_device_file("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")

        stu = _load_mod("ts_study_r14", stu_p)
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            stu.STATE = td_p
            stu.LOG_DIR = td_p / "log"
            stu.FOCUS_PATH = td_p / "focus.json"
            c = stu.Companion.__new__(stu.Companion)
            # Simulate a 25-min focus session starting at 23:45 on 2026-12-01 and finishing at 00:10 on 2026-12-02!
            import datetime as _dt
            tz = stu.local_now().tzinfo or _dt.timezone(_dt.timedelta(hours=8))
            t_start = _dt.datetime(2026, 12, 1, 23, 45, 0, tzinfo=tz).timestamp()
            t_end = _dt.datetime(2026, 12, 2, 0, 10, 0, tzinfo=tz).timestamp()
            c._append_focus_end_log("focus_done", t_start, t_end, 25, 25)

            s_day1 = stu.summarize(stu.read_day("2026-12-01"))
            s_day2 = stu.summarize(stu.read_day("2026-12-02"))
            self.assertEqual(s_day1["focus_minutes"], 15)
            self.assertEqual(s_day2["focus_minutes"], 10)
            self.assertEqual(s_day2["focus_sessions"], 1)

        par_html = par_p.read_text(encoding="utf-8")
        self.assertIn("dark_room:", par_html)
        self.assertIn("midnight:", par_html)

        blk_src = blk_p.read_text(encoding="utf-8")
        self.assertIn("thinksmart-tutor-speaking", blk_src)

        hom_src = hom_p.read_text(encoding="utf-8")
        self.assertIn("_poke_home_display()", hom_src)
        self.assertIn("async with voice_tx_sem:", hom_src)

    def test_05_security_hardening_admin_intercom_and_mac_companion(self):
        adm_p = _resolve_device_file("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        ic_p = _resolve_device_file("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")

        if sys.version_info >= (3, 10):
            adm = _load_mod("ts_adm_r14", adm_p)
            # 1) Loopback X-Real-IP no longer satisfies is_vpn_tunnel password bypass
            fake_req = type("Req", (), {"headers": {
                "Origin": "https://vpn.local:18443",
                "X-TS-Orig-Host": "vpn.local:18443",
                "X-TS-Peer": "127.0.0.1",
                "X-Forwarded-Proto": "https",
                "X-Real-IP": "127.0.0.1",
            }})()
            self.assertFalse(adm.is_vpn_tunnel(fake_req))
            # 2) Protected ports & IPv6 zone-ID rejection
            self.assertIn(7890, adm._PROTECTED_LOOPBACK_PORTS)
            self.assertIn(8000, adm._PROTECTED_LOOPBACK_PORTS)
            with self.assertRaises(adm.ApiError):
                adm.check_safe_url("http://[::1%25lo]:8090/api/power-off")
            with self.assertRaises(adm.ApiError):
                adm.check_safe_url("http://127.0.0.1:7890/configs")
        adm_src = adm_p.read_text(encoding="utf-8")
        self.assertIn("禁止通过网页导入执行", adm_src)
        self.assertIn("_BACKUP_OP_LOCK", adm_src)

        ic_src = ic_p.read_text(encoding="utf-8")
        self.assertIn("_extract_cookie_candidates", ic_src)
        self.assertIn("/api/alarms/snooze", ic_src)
        self.assertIn("WAN session revoked", ic_src)
        self.assertIn('len(_ADMIN_HTTP_SLOTS) >= 24', ic_src)

        mac_vb = REPO_DEV.parent / "mac-companion/study-vision/vision_bridge.py"
        if mac_vb.is_file():
            vb_src = mac_vb.read_text(encoding="utf-8")
            self.assertIn("_jpeg_dimensions_safe", vb_src)
            self.assertIn("_POST_SEM", vb_src)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Round 2 Real-World Usage Test Regression Suite (R15, 2026-12-01).

Covers live bugs, deadlocks, audio/volume arbitration leaks, and UX issues discovered
during Round 2 end-to-end live hardware testing & deep audits:
1. XiaoZhi Hub: speaker-JSON unwrapping in call_names & clear_command, change_role compound
   utterances + 12h reconnect cache + midnight bilingual preservation, mid-stream TTS failover
   marking, summarize_now backup fallback, and stock query stopword ordering.
2. AI Tutor: fast/backup DeepSeek thinking=disabled in streaming lesson chain (60.3s -> ~1.4s),
   CoWrite camera pause during dictation/voice-rec, bidirectional ASR failover, 2-step summary
   completion, subject_hint & sprint_meta preservation, axes canvas bounds, and Solo mode='input'.
3. Intercom / Music / Home / Overlay / Display / Admin / Monitor: WAN /admin/api/session login
   unblock, Intercom call sleep_wake/sleep_session audio arbitration, voice-note hold cleanup,
   lunar countdown date_raw preservation, Admin night-dimmed brightness protection & failover
   secret clear, and Monitor multi-year / JPY billing math.
"""
import asyncio
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "tutor" / "thinksmart-tutor.py").is_file()
DEV_DIR = HERE.parent if IS_REPO else pathlib.Path("/")
HUB_ROOT = (
    DEV_DIR / "xiaozhi-hub" / "main" / "xiaozhi-server"
    if IS_REPO
    else pathlib.Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server")
)


def _resolve_file(live_abs: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO:
        return DEV_DIR / repo_rel
    return pathlib.Path(live_abs)


def _load_mod(name: str, path: pathlib.Path):
    try:
        import aiohttp  # noqa: F401
    except ImportError:
        fake_web = type(sys)("aiohttp.web")
        fake_web.Application = object
        fake_web.AppKey = lambda k, t=object: k
        fake_web.Request = object
        fake_web.Response = object
        fake_web.StreamResponse = object
        fake_web.FileResponse = object
        fake_web.HTTPException = Exception
        fake_web.HTTPForbidden = Exception
        fake_web.HTTPBadRequest = Exception
        fake_web.HTTPNotFound = Exception
        fake_web.HTTPFound = Exception
        fake_web.HTTPPermanentRedirect = Exception
        fake_web.HTTPServiceUnavailable = Exception
        fake_web.middleware = lambda f: f
        fake_web.json_response = lambda *a, **k: {}
        fake_aio = type(sys)("aiohttp")
        fake_aio.web = fake_web
        fake_aio.ClientSession = object
        fake_aio.ClientTimeout = lambda **k: k
        fake_aio.ClientError = Exception
        fake_aio.ClientConnectionError = Exception
        fake_aio.ClientPayloadError = Exception
        fake_aio.FormData = object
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
    extra_paths = [str(path.parent)]
    if IS_REPO and (DEV_DIR / "kiosk").is_dir():
        extra_paths.append(str(DEV_DIR / "kiosk"))
    added_p = []
    for ep in extra_paths:
        if ep not in sys.path:
            sys.path.insert(0, ep)
            added_p.append(ep)
    try:
        spec = importlib.util.spec_from_file_location(name, str(path))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        for ep in added_p:
            if ep in sys.path:
                sys.path.remove(ep)


class TestRound2RealUsageFixes(unittest.TestCase):
    def test_01_hub_speaker_json_role_persistence_tts_failover_and_stock_search(self):
        cn_p = HUB_ROOT / "core/agent/call_names.py"
        cc_p = HUB_ROOT / "core/agent/clear_command.py"
        cr_p = HUB_ROOT / "plugins_func/functions/change_role.py"
        conn_p = HUB_ROOT / "core/connection.py"
        tts_p = HUB_ROOT / "core/providers/tts/index_stream.py"
        ch_p = HUB_ROOT / "core/agent/chat_history.py"
        ws_p = HUB_ROOT / "plugins_func/functions/web_search.py"

        cn_src = cn_p.read_text(encoding="utf-8")
        self.assertIn('sp_obj = json.loads(text)', cn_src)
        self.assertIn('json.dumps({"speaker": speaker_tag, "content": rest}', cn_src)

        cc_src = cc_p.read_text(encoding="utf-8")
        self.assertIn("def _unwrap_speaker_content(", cc_src)
        self.assertIn("is_clear(plain)", cc_src)

        cr_src = cr_p.read_text(encoding="utf-8")
        self.assertIn("def get_cached_device_role(", cr_src)
        self.assertIn("_active_role_template", cr_src)
        self.assertIn("Action.REQLLM", cr_src)

        conn_src = conn_p.read_text(encoding="utf-8")
        self.assertIn("get_cached_device_role(self.device_id)", conn_src)
        self.assertIn("_active_role_lang", conn_src)

        tts_src = tts_p.read_text(encoding="utf-8")
        self.assertIn('if not stopped():\n                    mac_failover.mark_failed("tts"', tts_src)

        ch_src = ch_p.read_text(encoding="utf-8")
        self.assertIn("_mf._default_llm_info(config)", ch_src)

        ws_src = ws_p.read_text(encoding="utf-8")
        self.assertIn("帮我查一下|帮我看一下|帮我搜一下|查一下", ws_src)

        if str(HUB_ROOT) not in sys.path:
            sys.path.insert(0, str(HUB_ROOT))
        with tempfile.TemporaryDirectory(prefix="ts_r15_hub_") as tmp_cwd:
            prev_cwd = os.getcwd()
            os.chdir(tmp_cwd)
            try:
                from core.agent import clear_command
                self.assertEqual(
                    clear_command._unwrap_speaker_content('{"speaker": "爸爸", "content": "清除聊天记录"}'),
                    "清除聊天记录",
                )
            except ImportError:
                pass
            finally:
                os.chdir(prev_cwd)

    def test_02_tutor_streaming_deepseek_thinking_disabled_asr_failover_and_solo_input(self):
        with tempfile.TemporaryDirectory(prefix="ts_r15_tut_") as td:
            old_env = os.environ.get("TUTOR_STATE")
            os.environ["TUTOR_STATE"] = td
            try:
                tut_p = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
                tut_idx_p = _resolve_file("/usr/local/share/thinksmart-tutor/index.html", "tutor/web/index.html")
                tut_src = tut_p.read_text(encoding="utf-8")

                self.assertIn("if (use_mode != 'deep' and not ex_try and 'deepseek' in m_try_leaf", tut_src)
                self.assertIn("targets.sort(key=lambda t: 0 if str(t[2]).lower().startswith('gpt-') else 1)", tut_src)
                self.assertIn("if self.eng.is_lesson_in_progress() or dict_busy or rec_busy:", tut_src)
                self.assertIn("elif parsed_count in (2, 3) and sess['steps']", tut_src)
                self.assertIn("async def _transcribe_via_hub_kiosk(", tut_src)
                self.assertIn("subject_hint: str = ''", tut_src)
                self.assertIn("_clear_tutor_audio_active()", tut_src)

                if sys.version_info >= (3, 10):
                    tut = _load_mod("ts_tut_r15", tut_p)
                    # Verify axes clamping keeps arrows strictly inside 700x440 canvas!
                    ops = tut.sanitize_draw_ops([{"op": "axes", "ox": 610, "oy": 90, "xlen": 500, "ylen": 300}])
                    self.assertEqual(len(ops), 1)
                    self.assertLessEqual(ops[0]["ox"] + ops[0]["xlen"], 670.0)
                    self.assertGreaterEqual(ops[0]["oy"] - ops[0]["ylen"], 20.0)

                idx_html = tut_idx_p.read_text(encoding="utf-8")
                self.assertIn("window.submitSoloTextInput =", idx_html)
                self.assertIn('id="soloTxtInp"', idx_html)
                self.assertIn("if (soloTarget.mode === 'input')", idx_html)
                self.assertIn("session.status === 'ready'", idx_html)
                self.assertIn("stopDictationPlayback(false);\n        cancelVoiceRecSilent();", idx_html)
                self.assertIn("if (gapMs > 3500)", idx_html)
            finally:
                if old_env is None:
                    os.environ.pop("TUTOR_STATE", None)
                else:
                    os.environ["TUTOR_STATE"] = old_env

    def test_03_wan_admin_session_unblock_and_intercom_sleep_arbitration(self):
        ic_p = _resolve_file("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")
        qq_p = _resolve_file("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
        adm_html_p = _resolve_file("/usr/local/share/thinksmart-admin/index.html", "admin/web/index.html")
        adm_py_p = _resolve_file("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        disp_p = _resolve_file("/usr/local/bin/thinksmart_display.py", "kiosk/thinksmart_display.py")

        ic_src = ic_p.read_text(encoding="utf-8")
        self.assertIn('("/admin/api/login", "/admin/api/session", "/admin/api/bootstrap", "/admin/api/auth/status")', ic_src)
        self.assertIn('ms_d.get("sleep_preview") or ms_d.get("sleep_wake")', ic_src)
        self.assertIn("saved_sleep_session", ic_src)
        self.assertIn("_read_stream_bounded(request.content, 2621440)", ic_src)

        qq_src = qq_p.read_text(encoding="utf-8")
        self.assertIn("'sleep_wake': bool(getattr(self, '_wake', None))", qq_src)

        adm_html = adm_html_p.read_text(encoding="utf-8")
        self.assertIn("if (!loggedIn && !$('loginForm').hidden) return;", adm_html)
        self.assertIn("doubao: { clear: true }", adm_html)
        self.assertIn("deepseek: { clear: true }", adm_html)

        adm_src = adm_py_p.read_text(encoding="utf-8")
        self.assertIn("if is_auto_d or (not dj.get('dimmed') and int(dj['level']) > 0):", adm_src)
        self.assertIn("if vol is not None and (prev_vol is None or prev_vol != vol or d.get('force_volume')):", adm_src)
        self.assertIn("allow_local_proxy=True", adm_src)

        disp_src = disp_p.read_text(encoding="utf-8")
        self.assertIn("snap_cur.get('dimmed') or (snap_cur['level'] == 0 and fb_lvl > 0)", disp_src)

    def test_04_home_lunar_countdown_overlay_voice_hold_and_monitor_billing(self):
        hom_p = _resolve_file("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")
        hom_html_p = _resolve_file("/usr/local/share/thinksmart-home/index.html", "home/web/index.html")
        ov_p = _resolve_file("/usr/local/share/thinksmart-monitor/home_overlay.js", "monitor/web/home_overlay.js")
        mon_p = _resolve_file("/usr/local/bin/thinksmart-monitor.py", "monitor/thinksmart-monitor.py")

        hom_src = hom_p.read_text(encoding="utf-8")
        self.assertIn("re.search(r'(?:农历|阴历|旧历|正月|冬月|腊月|闰.{1,2}月|[初廿卅])', date_str_raw)", hom_src)
        self.assertIn("act_s in ('stop', 'cancel', 'off')", hom_src)

        hom_html = hom_html_p.read_text(encoding="utf-8")
        self.assertIn("post({ cmd: 'inboxStopHold' });", hom_html)

        ov_src = ov_p.read_text(encoding="utf-8")
        self.assertIn("const audioBusy = AUDIO_BUSY.has(st) && !(st === 'connecting' && isWakeSilent());", ov_src)
        self.assertIn("if (ringing || audioBusy)", ov_src)
        self.assertIn("cmd: 'pauseAudio'", ov_src)
        self.assertIn("d.cmd === 'inboxStopHold'", ov_src)
        self.assertIn("playingVoiceItem", ov_src)
        self.assertIn("↻ 重听", ov_src)

        if sys.version_info >= (3, 10):
            with tempfile.TemporaryDirectory(prefix="ts_r15_hm_") as td_hm:
                old_hs = os.environ.get("HOME_STATE")
                os.environ["HOME_STATE"] = td_hm
                try:
                    hom = _load_mod("ts_home_r15", hom_p)
                    self.assertEqual(hom.parse_lunar_spec("今年农历十月廿三"), (10, 23, False))
                    self.assertEqual(hom.parse_lunar_spec("2026年闰六月十五"), (6, 15, True))
                    self.assertEqual(hom.parse_lunar_spec("每年阴历腊月廿八"), (12, 28, False))

                    mon = _load_mod("ts_mon_r15", mon_p)
                    self.assertAlmostEqual(mon._billing_cycle_mult("2年"), 0.5)
                    self.assertAlmostEqual(mon._billing_cycle_mult("biennially"), 0.5)
                    self.assertAlmostEqual(mon._billing_cycle_mult("三年付"), 1.0 / 3.0)
                    self.assertAlmostEqual(mon._billing_cycle_mult("一次性"), 0.0)
                    bill = mon.summarize_fleet_billing([
                        {"name": "Tokyo", "price": "JP¥1500", "cycle": "monthly"},
                        {"name": "Osaka", "price": "1000 JPY", "cycle": "year"},
                        {"name": "HK", "price": "¥200", "cycle": "2年"},
                    ])
                    # 1500*12*0.048=864 CNY + 1000*1*0.048=48 CNY + 200*0.5=100 CNY = 1012 CNY, 0 USD!
                    self.assertEqual(bill["usd_year"], 0.0)
                    self.assertAlmostEqual(bill["cny_year"], 1012.0, places=1)
                finally:
                    if old_hs is None:
                        os.environ.pop("HOME_STATE", None)
                    else:
                        os.environ["HOME_STATE"] = old_hs


if __name__ == "__main__":
    unittest.main()

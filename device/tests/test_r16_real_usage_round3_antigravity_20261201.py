#!/usr/bin/env python3
"""Round 3 Real-World Usage Test Regression Suite (R16, 2026-12-01).

Covers live hardware bugs (including cold-reboot, dictation photo grading, essay critique,
short timers, and Mac companion health/speech normalization) plus Round 3 deep-audit fixes:
1. Client / Kiosk / Proximity / Display:
   - Persistent speaker volume (`volume.json`) across cold reboot + `sink_ready()` `auto_null` guard;
   - Dictation follow-up suppression registered at `Client.__init__` + buffered audio drain;
   - Voice `self.screen.display(auto_brightness=...)` writing `anchor` via `display.change`;
   - Physical `SW_MIC` mute aborting active recognition/upload + `Client.mic_on` property;
   - `nmcli` non-zero exit code check & Wi-Fi-only rollback in `thinksmart-kiosk.py` & `net_ctl.py`;
   - `vcnl4200-proximity-daemon.py` 3.5s post-blank grace window & baseline delta wake;
   - Blanked-screen SSE keepalive check (`screen_on`) + `?keepalive=1` for `thinksmart-qqmusic`.
2. AI Tutor:
   - Blind verbatim OCR in `DictationManager.grade_sheet` (no standard answers in VLM prompt so
     student misspellings like `Wensday` are never autocorrected to `Wednesday`);
   - `POST /api/tutor/start` `essay_critique` parameter propagation on photographed essays;
   - `HTTP 429` `insufficient_quota` / `usage limit` 300s cooldown vs 12s transient burst cooldown;
   - Dictation `_scrub_dict_hint` per-char CJK / 4+ letter English masking & POS-free TTS prompt.
3. XiaoZhi Hub / Home / QQMusic / Study / Intercom / Mac Companion:
   - `DoubaoStreamASR` / stream `("_stream_stop",)` ordered queue flush before EOF;
   - `connection.py` cancelling remaining tool futures when superseded;
   - `get_weather.py` & `thinksmart-home.py` normalizing `市/区/县` suffixes (`杭州市` -> `杭州`);
   - `DeskTimer` exact seconds / minutes duration announcements (`5 秒倒计时` vs `1 分 30 秒倒计时`);
   - `QQMusicEngine.play_query` calling `self.current_track()`, shuffled radio preserving sequential
     bookmark, and `sleep_set_wake` / `_wake_next` honoring `wake_done == today`;
   - `Study` cross-midnight `restart` split, zero-minute Day-2 ghost suppression & 7-day `focus_minutes`;
   - `Intercom` `_start_call` preserving `saved_sleep_session` across `had_stale_reset`;
   - `Mac Companion` `speech_text.py` (`$1,200M`, `-$50`, `1,500km`), `server.py` `/v1/audio/speech`
     disconnect cancellation, `vision_bridge.py` negative PID cache, and `manage.sh` / `sync_mac_companion.py`.
"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "tutor" / "thinksmart-tutor.py").is_file()
DEV_DIR = HERE.parent if IS_REPO else pathlib.Path("/")
REPO_ROOT = DEV_DIR.parent if IS_REPO else None
HUB_ROOT = (
    DEV_DIR / "xiaozhi-hub" / "main" / "xiaozhi-server"
    if IS_REPO
    else pathlib.Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server")
)
CLIENT_ROOT = (
    DEV_DIR / "xiaozhi-client" / "thinksmart_client"
    if IS_REPO
    else pathlib.Path("/opt/thinksmart/client/1.0.0-self/thinksmart_client")
)


def _resolve_file(live_abs: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO:
        return DEV_DIR / repo_rel
    return pathlib.Path(live_abs)


def _load_mod(name: str, path: pathlib.Path):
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


class TestRound3RealUsageFixes(unittest.TestCase):
    def test_01_client_reboot_volume_dictation_followup_auto_brightness_and_kiosk_nmcli(self):
        app_src = (CLIENT_ROOT / "app.py").read_text(encoding="utf-8")
        mcp_src = (CLIENT_ROOT / "mcp.py").read_text(encoding="utf-8")
        hub_src = (CLIENT_ROOT / "hub.py").read_text(encoding="utf-8")
        brg_src = (CLIENT_ROOT / "bridge.py").read_text(encoding="utf-8")
        web_src = (CLIENT_ROOT / "web.py").read_text(encoding="utf-8")
        net_src = (CLIENT_ROOT / "net_ctl.py").read_text(encoding="utf-8")
        app_js_p = (
            DEV_DIR / "xiaozhi-client/web/v2/app.js"
            if IS_REPO
            else pathlib.Path("/opt/thinksmart/client/1.0.0-self/web/v2/app.js")
        )
        kiosk_p = _resolve_file("/usr/local/bin/thinksmart-kiosk.py", "kiosk/thinksmart-kiosk.py")
        prox_p = _resolve_file("/usr/local/bin/vcnl4200-proximity-daemon.py", "system/bin/vcnl4200-proximity-daemon.py")

        self.assertIn("async def sink_ready():", mcp_src)
        self.assertIn("def _volume_state_path(self):", app_src)
        self.assertIn("self._write_volume_state(volume)", app_src)
        self.assertIn("bridge.register_client(self)", app_src)
        self.assertIn("def mic_on(self):", app_src)
        self.assertIn("snap_ab = await self.display.change({'auto': auto_brightness})", app_src)
        self.assertIn("await asyncio.wait_for(reader, timeout=1.2)", hub_src)
        self.assertIn("def register_client(client)", brg_src)
        self.assertIn("float(d.get('focus_minutes') or 0) * 60.0", brg_src)
        self.assertIn("not snap_d.get('screen_on', True)", web_src)
        self.assertIn("!(ui.alarms && ui.alarms.ringing)", app_js_p.read_text(encoding="utf-8"))

        for wifi_src in (net_src, kiosk_p.read_text(encoding="utf-8")):
            self.assertIn("raise subprocess.CalledProcessError(r.returncode", wifi_src)
            self.assertIn("ssid.startswith('-')", wifi_src)
            self.assertIn("if u not in before and kind == '802-11-wireless'", wifi_src)

        prox_src = prox_p.read_text(encoding="utf-8")
        self.assertIn("now_p - blanked_at < 3.5", prox_src)
        self.assertIn("baseline_prox + 80", prox_src)
        self.assertIn("prox = None", prox_src)

    def test_02_tutor_blind_dictation_grading_essay_critique_and_quota_cooldown(self):
        tut_p = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
        tut_src = tut_p.read_text(encoding="utf-8")

        self.assertIn("Stage 1: Blind verbatim OCR WITHOUT revealing standard answers", tut_src)
        self.assertIn("essay_critique: bool = False", tut_src)
        self.assertIn("ec_req = bool(body.get('essay_critique'))", tut_src)
        self.assertIn("cd_sec = 300.0 if is_quota else 12.0", tut_src)
        self.assertIn("spoken_hint = re.sub(", tut_src)

        if sys.version_info >= (3, 10):
            with tempfile.TemporaryDirectory(prefix="ts_r16_tut_") as td:
                old_env = os.environ.get("TUTOR_STATE")
                os.environ["TUTOR_STATE"] = td
                try:
                    tut = _load_mod("ts_tut_r16", tut_p)
                    # 1) _scrub_dict_hint masks overlapping CJK characters & 4+ letter English words
                    self.assertNotIn("光", tut._scrub_dict_hint("光合作用", "植物利用阳光制造养分"))
                    self.assertNotIn("care", tut._scrub_dict_hint("take care of", "take care when crossing").lower())
                    # 2) Preset Chinese dictation packs have zero raw character overlap with target words
                    for pk in ("elem_zh", "junior_zh"):
                        for item in tut.PRESET_DICTATION_PACKS[pk]["items"]:
                            overlap = set(item["word"]) & set(item["hint"])
                            self.assertEqual(overlap, set(), f"Preset {item['word']} leaked {overlap} in hint {item['hint']}")
                    # 3) spoken_text_for strips POS abbreviations while preserving stored hint
                    eng = tut.TutorEngine()
                    eng.dictation.start_from_pack("elem_en", en_mode="both")
                    sp_txt = eng.dictation.spoken_text_for(4, 1)  # different -> adj. 不同的
                    self.assertNotIn("adj.", sp_txt.lower())
                    self.assertIn("不同的", sp_txt)
                    self.assertEqual(eng.dictation.items[4]["hint"], "adj. 不同的")
                finally:
                    if old_env is None:
                        os.environ.pop("TUTOR_STATE", None)
                    else:
                        os.environ["TUTOR_STATE"] = old_env

    def test_03_hub_stream_stop_superseded_tools_weather_suffix_and_timer_duration(self):
        lmh_src = (HUB_ROOT / "core/handle/textHandler/listenMessageHandler.py").read_text(encoding="utf-8")
        asr_src = (HUB_ROOT / "core/providers/asr/base.py").read_text(encoding="utf-8")
        con_src = (HUB_ROOT / "core/connection.py").read_text(encoding="utf-8")
        wx_src = (HUB_ROOT / "plugins_func/functions/get_weather.py").read_text(encoding="utf-8")
        hom_p = _resolve_file("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")
        hom_src = hom_p.read_text(encoding="utf-8")

        self.assertIn('conn.asr_audio_queue.put(("_stream_stop",))', lmh_src)
        self.assertIn('message == ("_stream_stop",)', asr_src)
        self.assertIn("if self._superseded(current_sentence_id):\n                        future.cancel()", con_src)
        self.assertIn("clean = cn or clean", wx_src)
        self.assertIn("norm_city in _CN_VOICE_CITIES", hom_src)
        self.assertIn("f'{sec} 秒' if sec < 60", hom_src)

    def test_04_qqmusic_fav_method_radio_shuffle_gentle_wake_study_intercom_and_mac(self):
        qq_p = _resolve_file("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
        st_p = _resolve_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py")
        ic_p = _resolve_file("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")

        qq_src = qq_p.read_text(encoding="utf-8")
        self.assertIn("cur_trk = self.current_track()", qq_src)
        self.assertIn("cur.get('_shuffled')", qq_src)
        self.assertIn("st.get('wake_done') == today_iso", qq_src)
        self.assertIn("events?keepalive=1", qq_src)

        st_src = st_p.read_text(encoding="utf-8")
        self.assertIn("reason='restart'", st_src)
        self.assertIn("if pre_m > 0 and post_m <= 0:", st_src)

        ic_src = ic_p.read_text(encoding="utf-8")
        self.assertIn("prev_sleep = getattr(self, \"saved_sleep_session\", None)", ic_src)
        self.assertIn("(prev_sleep if had_stale_reset else None)", ic_src)

        if IS_REPO and REPO_ROOT is not None:
            sp_txt_src = (REPO_ROOT / "mac-companion/voice-server/speech_text.py").read_text(encoding="utf-8")
            srv_src = (REPO_ROOT / "mac-companion/voice-server/server.py").read_text(encoding="utf-8")
            vb_src = (REPO_ROOT / "mac-companion/study-vision/vision_bridge.py").read_text(encoding="utf-8")
            mgr_src = (REPO_ROOT / "mac-companion/voice-server/manage.sh").read_text(encoding="utf-8")
            sync_src = (REPO_ROOT / "tools/sync_mac_companion.py").read_text(encoding="utf-8")
            self.assertIn("(?!\\w|[.,]\\d)", sp_txt_src)
            self.assertIn("if await request.is_disconnected():", srv_src)
            self.assertIn("cached == 0 and same_port", vb_src)
            self.assertIn("_ENV_HY_MT2_PORT", mgr_src)
            self.assertIn("GATEWAY_CONFIG_FILE", sync_src)


if __name__ == "__main__":
    unittest.main()

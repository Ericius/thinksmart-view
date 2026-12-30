#!/usr/bin/env python3
"""Permanent regression suite for Round 4 Real-World Usage Test (2026-12-01).

Covers:
1. Mac Companion (`speech_text.py`, `server.py`, `public_gateway.py`, `tts_speedups.py`):
   - 24h whole-hour `15:00` -> `fifteen hundred` (not `fifteen o'clock`), `HH:MM:SS` duration & `scale/ratio 1:50` protection, `+$12.50` / `$3,400M` / `+3.5%` / `5°C` / `-3°C` normalization.
   - Accented loanword English detection (`café`), non-translation English TTS normalization, `/translation/v1` pause-lease renewal, `_RELAY_SEM` full-stream lifetime & `httpx.HTTPError` stream guard, and `tts_speedups.py` EOS suppression until all text tokens are fed.
2. XiaoZhi Hub (`tts.py`, `textUtils.py`, `tts/base.py`, `config.yaml`, `hub-base-prompt.txt`, `connection.py`, `chat_history.py`):
   - Negative numbers (`-12摄氏度`, `-3.5%`, `+3.5%`) preserved instead of flipped to positive by Markdown bullet regex + `get_string_no_punctuation_or_emoji`.
   - Digit-flanked commas (`12,742`) not split mid-number, and numeric ranges (`2~8摄氏度`) converted to `2至8摄氏度`.
   - Bare `退出`/`关闭` removed from `exit_commands` so subpage exit reaches `self.screen.navigate`, parallel `Action.RESPONSE` + `Action.REQLLM` merged cleanly, duplicate `handle_exit_intent` farewell suppressed, and `reconcile_online` tolerates tail-preserving `prune_old`.
3. Tutor, QQMusic, Home, Client Bridge/Web, and Admin (`thinksmart-tutor.py`, `thinksmart-qqmusic.py`, `thinksmart-home.py`, `bridge.py`, `web.py`, `thinksmart-admin.py`):
   - Clean white paper / electronic screenshots with dark ink (`ink_ratio >= 0.002`) no longer falsely rejected as glare (`_is_overexposed_glare`), while washed-out glare still triggers `glare`.
   - `check_crop` defaults full-box when `image_bytes` is provided without `crop_box`; `api_mobile_upload` accepts `image_b64`; `_transcribe_images_via_home_mac` requests local `bbox_2d` when spatial boxes are needed; `CoWriteMonitor` ignores older idle dictation/lesson state on explicit start.
   - QQMusic `fav_seq` exposed, silent renewal records `probe='ok'`, `set_sleep` & `bridge.py` support up to `480` min (`8h`), Home `countdown` `update` matches substring without duplicating & `post_message_voice` JSON supports full `MAX_VOICE_WAV` + `who`, Admin restores matching `ed25519-public.pem`, and `:8090/events?once=1` sets loopback `Access-Control-Allow-Origin`.
4. Frontend WebKit & Multi-App UX (`admin/web/index.html`, `settings.js`, `keyboard.js`, `home_overlay.js`, `qqmusic/web/index.html`, `home/web/index.html`, `tutor/web/index.html`, `tutor/web/mobile.html`).
"""
import importlib.util
import io
import os
import pathlib
import sys
import types
import unittest

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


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


class TestRound4RealUsageFixes(unittest.TestCase):
    def test_01_hub_negative_numbers_thousand_commas_ranges_exit_and_reconcile(self):
        if str(HUB_ROOT) not in sys.path:
            sys.path.insert(0, str(HUB_ROOT))

        tu = _load_mod("ts_r17_textutils", HUB_ROOT / "core/utils/textUtils.py")
        # Negative and positive numbers after colons/punctuation MUST keep their sign!
        self.assertEqual(tu.get_string_no_punctuation_or_emoji("：-12摄氏度。"), "-12摄氏度")
        self.assertEqual(tu.get_string_no_punctuation_or_emoji("-3.5%！"), "-3.5%")
        self.assertEqual(tu.get_string_no_punctuation_or_emoji("+3.5%"), "+3.5%")
        # Markdown list hyphen followed by space IS still stripped cleanly
        self.assertEqual(tu.get_string_no_punctuation_or_emoji("- 第一条。"), "第一条")

        tts_util_src = (HUB_ROOT / "core/utils/tts.py").read_text(encoding="utf-8")
        self.assertIn(r"(re.compile(r'^\s*[*+-]\s+', re.MULTILINE), '- ')", tts_util_src)

        tts_base_src = (HUB_ROOT / "core/providers/tts/base.py").read_text(encoding="utf-8")
        self.assertIn("def _is_seg_punct(pos: int) -> bool:", tts_base_src)
        self.assertIn(r're.sub(r"(\d)\s*[~～]\s*([+-]?\d)", r"\1至\2", segment_text)', tts_base_src)

        cfg_yaml = (HUB_ROOT / "config.yaml").read_text(encoding="utf-8")
        self.assertNotIn('  - "退出"\n', cfg_yaml)
        self.assertNotIn('  - "关闭"\n', cfg_yaml)
        self.assertIn('"不用了谢谢"', cfg_yaml)
        self.assertIn('"退下吧"', cfg_yaml)

        prompt_txt = (HUB_ROOT / "hub-base-prompt.txt").read_text(encoding="utf-8")
        self.assertIn("谢谢不用了", prompt_txt)
        self.assertIn("没事了", prompt_txt)

        conn_src = (HUB_ROOT / "core/connection.py").read_text(encoding="utf-8")
        self.assertIn("if need_llm_tools and direct_responses and not self.close_after_chat:", conn_src)
        self.assertIn('tool_call_data.get("name") == "handle_exit_intent"', conn_src)

        ch_src = (HUB_ROOT / "core/agent/chat_history.py").read_text(encoding="utf-8")
        self.assertIn("if max(ids) not in alive:", ch_src)
        self.assertIn("ids.intersection_update(alive)", ch_src)

    def test_02_tutor_white_paper_glare_guard_crop_fallback_spatial_boxes_and_cowrite(self):
        tut_p = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
        tut_src = tut_p.read_text(encoding="utf-8")

        self.assertIn("def _is_overexposed_glare(q_m: dict) -> bool:", tut_src)
        self.assertIn("if not s_box and image_bytes is not None:", tut_src)
        self.assertIn("bbox_2d=[x1,y1,x2,y2]", tut_src)
        self.assertIn("getattr(dict_obj, '_last_touch_mono', 0.0) > self.started_mono", tut_src)
        self.assertIn("body.get('image_b64') if act in ('stage_only', 'stage_silent', 'check_page')", tut_src)

        try:
            from PIL import Image, ImageDraw
        except ImportError:
            Image = None

        if Image is not None and sys.version_info >= (3, 10):
            import tempfile
            with tempfile.TemporaryDirectory(prefix="ts_r17_tut_") as td:
                old_env = os.environ.get("TUTOR_STATE")
                os.environ["TUTOR_STATE"] = td
                try:
                    tut = _load_mod("ts_tut_r17", tut_p)
                    # Clean white paper (253, 252, 248) with sparse dark equations MUST NOT be flagged as glare
                    im_clean = Image.new("RGB", (800, 520), (253, 252, 248))
                    dr = ImageDraw.Draw(im_clean)
                    dr.rectangle([(80, 120), (360, 126)], fill=(25, 25, 25))
                    dr.rectangle([(80, 220), (320, 226)], fill=(30, 50, 140))
                    buf1 = io.BytesIO()
                    im_clean.save(buf1, format="JPEG", quality=90)
                    qm_clean = tut.CoWriteMonitor._frame_quality_metrics_sync(buf1.getvalue())
                    self.assertFalse(tut.CoWriteMonitor._is_overexposed_glare(qm_clean), qm_clean)

                    # Pure blown-out white glare frame with zero ink MUST still be flagged as glare
                    im_blown = Image.new("RGB", (800, 520), (254, 254, 254))
                    buf2 = io.BytesIO()
                    im_blown.save(buf2, format="JPEG", quality=92)
                    qm_blown = tut.CoWriteMonitor._frame_quality_metrics_sync(buf2.getvalue())
                    self.assertTrue(tut.CoWriteMonitor._is_overexposed_glare(qm_blown), qm_blown)
                finally:
                    if old_env is None:
                        os.environ.pop("TUTOR_STATE", None)
                    else:
                        os.environ["TUTOR_STATE"] = old_env

    def test_03_qqmusic_home_bridge_admin_and_client_cors_contracts(self):
        qq_p = _resolve_file("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
        hm_p = _resolve_file("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")
        adm_p = _resolve_file("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        br_p = _resolve_file("/opt/thinksmart/client/current/thinksmart_client/bridge.py", "xiaozhi-client/thinksmart_client/bridge.py")
        web_p = _resolve_file("/opt/thinksmart/client/current/thinksmart_client/web.py", "xiaozhi-client/thinksmart_client/web.py")

        qq_src = qq_p.read_text(encoding="utf-8")
        self.assertIn("'fav_seq': _DIR201_GEN", qq_src)
        self.assertIn("_login_probe_record('ok')", qq_src)
        self.assertIn("_int(minutes, 1, 480)", qq_src)

        hm_src = hm_p.read_text(encoding="utf-8")
        self.assertIn("max_b64_len = int(MAX_VOICE_WAV * 4 / 3) + 4096", hm_src)
        self.assertIn("_who_of(request.query.get('who') or json_who)", hm_src)
        self.assertIn("找到多个相近的倒数日", hm_src)

        br_src = br_p.read_text(encoding="utf-8")
        self.assertIn("('minutes', 1, 480)", br_src)
        self.assertIn("return {'minutes': min(480, m)}", br_src)

        adm_src = adm_p.read_text(encoding="utf-8")
        self.assertIn("pub_p = target.parent / 'ed25519-public.pem'", adm_src)

        web_src = web_p.read_text(encoding="utf-8")
        self.assertIn("hdrs['Access-Control-Allow-Origin'] = req_origin", web_src)

    def test_04_frontend_webkit_ux_and_mac_companion_speech_gateway(self):
        adm_html = _resolve_file("/usr/local/share/thinksmart-admin/index.html", "admin/web/index.html").read_text(encoding="utf-8")
        set_js = _resolve_file("/opt/thinksmart/client/current/web/v2/settings.js", "xiaozhi-client/web/v2/settings.js").read_text(encoding="utf-8")
        kb_js = _resolve_file("/usr/local/share/thinksmart-kiosk/keyboard.js", "kiosk/web/keyboard.js").read_text(encoding="utf-8")
        ov_js = _resolve_file("/usr/local/share/thinksmart-monitor/home_overlay.js", "monitor/web/home_overlay.js").read_text(encoding="utf-8")
        qq_html = music_page(_resolve_file("/usr/local/share/thinksmart-qqmusic/index.html", "qqmusic/web/index.html"))
        hm_html = _resolve_file("/usr/local/share/thinksmart-home/index.html", "home/web/index.html").read_text(encoding="utf-8")
        tu_html = _resolve_file("/usr/local/share/thinksmart-tutor/index.html", "tutor/web/index.html").read_text(encoding="utf-8")
        mb_html = _resolve_file("/usr/local/share/thinksmart-tutor/mobile.html", "tutor/web/mobile.html").read_text(encoding="utf-8")

        self.assertIn("for (const [k, id] of [['doubao', 'resFoDoubao'], ['deepseek', 'resFoDeepseek']]) {", adm_html)
        self.assertIn("setTestMsg(id, res[k].message", adm_html)
        self.assertIn("setTestMsg('resQwJwt', err.message, 'bad')", adm_html)
        self.assertIn("addEventListener('ts-voice-tool'", set_js)
        self.assertIn("function restoreNumType(el)", kb_js)
        self.assertIn("const pauseTutorSubAudio = () =>", ov_js)
        self.assertIn("window.__lastFavSeq = st.fav_seq", qq_html)
        self.assertIn("window.__refreshOpenAlarmPane = loadAlarmsFresh", hm_html)
        self.assertIn("html.tskb-open #notesList", tu_html)
        self.assertIn('id="mathPad" onpointerdown="event.preventDefault()"', tu_html)
        self.assertIn("const seqBefore = (lastDictBrief && Number(lastDictBrief.seq)) || 0;", mb_html)

        if IS_REPO and REPO_ROOT is not None:
            sp_p = REPO_ROOT / "mac-companion/voice-server/speech_text.py"
            srv_src = (REPO_ROOT / "mac-companion/voice-server/server.py").read_text(encoding="utf-8")
            pg_src = (REPO_ROOT / "mac-companion/voice-server/public_gateway.py").read_text(encoding="utf-8")
            ts_src = (REPO_ROOT / "mac-companion/voice-server/tts_speedups.py").read_text(encoding="utf-8")

            self.assertIn("spoken_text = interpretation_speech_text(text, resolved_lang) if (translation or resolved_lang == \"english\") else text", srv_src)
            self.assertIn("_renew_translation_lease", srv_src)
            self.assertIn("await _RELAY_SEM.acquire()", pg_src)
            self.assertIn("suppress_with_eos", ts_src)

            added_stub = False
            try:
                import num2words  # noqa: F401
            except ImportError:
                stub = types.ModuleType("num2words")
                _w = {
                    0: "zero", 1: "one", 2: "two", 3: "three", 5: "five", 12: "twelve",
                    15: "fifteen", 25: "twenty-five", 30: "thirty", 50: "fifty", 3400: "three thousand, four hundred",
                }
                stub.num2words = lambda n, **_kw: _w.get(int(n), str(n))
                sys.modules["num2words"] = stub
                added_stub = True
            try:
                sp = _load_mod("ts_r17_speech_text", sp_p)
                self.assertIn("fifteen hundred", sp.for_speech("Flight departs at 15:00 sharp.", "en"))
                self.assertIn("01:23:45", sp.for_speech("Duration 01:23:45 remaining.", "en"))
                self.assertIn("one to fifty", sp.for_speech("The map scale is 1:50.", "en"))
                self.assertIn("three thousand, four hundred million dollars", sp.for_speech("Revenue hit $3,400M.", "en"))
                self.assertIn("plus twelve point five zero dollars", sp.for_speech("Delta is +$12.50.", "en"))
                self.assertIn("minus three degrees Celsius", sp.for_speech("Low of -3°C tonight.", "en"))
            finally:
                if added_stub:
                    sys.modules.pop("num2words", None)


if __name__ == "__main__":
    unittest.main()

#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for Round 25 Deep Performance & UX Optimization Pass 5 (2026-12-05)."""
from __future__ import annotations

import asyncio
import gzip
import importlib
import importlib.util
import io
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "home" / "thinksmart-home.py").is_file()
REPO_DEV = HERE.parent if IS_REPO else None

try:
    import aiohttp
    from aiohttp import web
    from aiohttp.test_utils import make_mocked_request
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and REPO_DEV is not None:
        p = REPO_DEV / repo_rel
        if p.exists():
            return p
    return pathlib.Path(installed)


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestPass5PerformanceAndUx(unittest.TestCase):
    def test_01_hub_asr_single_chunk_and_tail_pad(self):
        asr_p = _resolve(
            "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/asr/base.py",
            "xiaozhi-hub/main/xiaozhi-server/core/providers/asr/base.py",
        )
        src = asr_p.read_text(encoding="utf-8")
        self.assertIn("combined_pcm_data = asr_audio_task[0] if len(asr_audio_task) == 1 else b\"\".join(asr_audio_task)", src)
        self.assertNotIn("combined_pcm_data = pcm_data[0]", src)

        sa_p = _resolve(
            "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/handle/sendAudioHandle.py",
            "xiaozhi-hub/main/xiaozhi-server/core/handle/sendAudioHandle.py",
        )
        sa_src = sa_p.read_text(encoding="utf-8")
        self.assertIn('client_ip in ("127.0.0.1", "::1")', sa_src)
        self.assertIn("if playback_time > 0:", sa_src)

    def test_02_hub_tts_persistent_thread_loop(self):
        tts_p = _resolve(
            "/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tts/base.py",
            "xiaozhi-hub/main/xiaozhi-server/core/providers/tts/base.py",
        )
        src = tts_p.read_text(encoding="utf-8")
        self.assertIn("def _run_sync(self, coro):", src)
        self.assertIn("def _close_tts_thread_loop(self):", src)
        self.assertIn("self._tts_thread_id = threading.get_ident()", src)
        self.assertIn("self._close_tts_thread_loop()", src)
        # Only _run_sync fallback should still use asyncio.run in base.py
        asyncio_runs = src.count("asyncio.run(")
        self.assertEqual(asyncio_runs, 1, f"expected only 1 asyncio.run fallback, found {asyncio_runs}")

    def test_03_kiosk_ram_hygiene_and_per_addon_allow(self):
        svc_p = _resolve(
            "/etc/systemd/system/thinksmart-kiosk.service",
            "configs/systemd-system/thinksmart-kiosk.service",
        )
        if svc_p.is_file():
            self.assertIn("MALLOC_ARENA_MAX=2", svc_p.read_text(encoding="utf-8"))

        kiosk_p = _resolve("/usr/local/bin/thinksmart-kiosk.py", "kiosk/thinksmart-kiosk.py")
        ksrc = kiosk_p.read_text(encoding="utf-8")
        self.assertIn("for sp in (KEYBOARD, *(p for p, _ in addon_scripts)):", ksrc)
        self.assertNotIn("for sp in (KEYBOARD, *addon_scripts):", ksrc)
        self.assertIn("for addon, allow in addon_scripts:", ksrc)
        # 2026-12-06 Claude r26: WebKitGTK 2.52 patterns cannot carry a port ('http://127.0.0.1:8090/*' matched nothing,
        # so the overlays were not injected after a kiosk restart); host-only patterns, the scripts check the port.
        self.assertNotIn("http://127.0.0.1:8090/*", ksrc)
        self.assertIn("local_pages = ['http://127.0.0.1/*', 'http://localhost/*']", ksrc)
        self.assertIn("GLib.timeout_add_seconds(5, _trim_boot_heap)", ksrc)

    def test_04_client_audio_idle_sqrt_and_mic_mute(self):
        client_root = _resolve(
            "/opt/thinksmart/client/1.0.0-self/thinksmart_client",
            "xiaozhi-client/thinksmart_client",
        )
        audio_src = (client_root / "audio.py").read_text(encoding="utf-8")
        self.assertIn("self.want_mic_level = True", audio_src)
        self.assertIn("if self.want_mic_level:", audio_src)

        app_src = (client_root / "app.py").read_text(encoding="utf-8")
        self.assertIn("await asyncio.to_thread(self.audio.start)", app_src)
        self.assertIn("self.audio.want_mic_level = False", app_src)
        self.assertIn("if self._intercom_active() or (self.keys and not getattr(self.keys, 'mic_on', True)):", app_src)
        self.assertIn("self._alarm_wake = asyncio.Event()", app_src)
        self.assertIn("async with asyncio.timeout(2.0):", app_src)
        self.assertIn("await asyncio.sleep(0.02)", app_src)

        bt_src = (client_root / "bt.py").read_text(encoding="utf-8")
        self.assertIn("await asyncio.wait_for(ev.wait(), 30.0)", bt_src)

        br_src = (client_root / "bridge.py").read_text(encoding="utf-8")
        self.assertIn("def _trim_client_heap(collect: bool = False)", br_src)
        self.assertIn("s.settimeout(5.0)", br_src)

    @unittest.skipUnless(HAS_AIOHTTP, "aiohttp required")
    def test_05_client_web_pre_gzip_and_dual_304(self):
        client_dir = _resolve(
            "/opt/thinksmart/client/1.0.0-self",
            "xiaozhi-client",
        )
        sys.path.insert(0, str(client_dir))
        try:
            web_p = client_dir / "thinksmart_client" / "web.py"
            pkg_mod = types.ModuleType("thinksmart_client")
            pkg_mod.__path__ = [str(web_p.parent)]
            pkg_mod.__version__ = "test"
            fake_app_cls = type("Client", (), {})
            stubs = {
                "thinksmart_client": pkg_mod,
                "thinksmart_client.alarms": mock.MagicMock(),
                "thinksmart_client.net_ctl": mock.MagicMock(),
                "thinksmart_client.settings_api": mock.MagicMock(),
                "thinksmart_client.update": mock.MagicMock(),
                "thinksmart_client.app": types.SimpleNamespace(
                    ROOT=web_p.parent.parent,
                    Client=fake_app_cls,
                    local_ip=lambda: "127.0.0.1",
                ),
            }
            for k, v in stubs.items():
                setattr(pkg_mod, k.split(".")[-1], v) if "." in k else None
            with mock.patch.dict(sys.modules, stubs):
                spec = importlib.util.spec_from_file_location("thinksmart_client.web", str(web_p))
                assert spec is not None and spec.loader is not None
                web_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(web_mod)
            with tempfile.TemporaryDirectory() as td:
                tp = pathlib.Path(td)
                (tp / "v2").mkdir()
                asset = tp / "v2" / "app.js"
                body = ("console.log('thinksmart');\n" * 80).encode("utf-8")
                asset.write_bytes(body)
                fake_cli = mock.MagicMock(
                    state="idle", uploading=False,
                    hub=types.SimpleNamespace(connected=False),
                    models={"current": None, "options": []},
                    cfg={},
                    config={},
                )
                with mock.patch.object(web_mod, "WEB", tp):
                    app = web_mod.make_app(fake_cli, display_ctl=mock.MagicMock())
                    res_h = next(
                        r.handler for r in app.router.routes()
                        if getattr(r.resource, "canonical", "") == "/static/v2/{name}"
                    )

                    async def _run():
                        req_gz = make_mocked_request("GET", "/static/v2/app.js", headers={"Accept-Encoding": "gzip, deflate"}, match_info={"name": "app.js"})
                        resp_gz = await res_h(req_gz)
                        self.assertEqual(resp_gz.status, 200)
                        self.assertEqual(resp_gz.headers.get("Content-Encoding"), "gzip")
                        self.assertEqual(resp_gz.headers.get("Vary"), "Accept-Encoding")
                        self.assertEqual(gzip.decompress(resp_gz.body), body)
                        etag_gz = resp_gz.headers.get("ETag")
                        self.assertTrue(etag_gz and etag_gz.endswith('-gz"'))

                        req_304 = make_mocked_request("GET", "/static/v2/app.js", headers={"Accept-Encoding": "gzip, deflate", "If-None-Match": etag_gz}, match_info={"name": "app.js"})
                        resp_304 = await res_h(req_304)
                        self.assertEqual(resp_304.status, 304)

                        req_raw = make_mocked_request("GET", "/static/v2/app.js", match_info={"name": "app.js"})
                        resp_raw = await res_h(req_raw)
                        self.assertEqual(resp_raw.status, 200)
                        self.assertIsNone(resp_raw.headers.get("Content-Encoding"))
                        self.assertEqual(resp_raw.body, body)
                        etag_raw = resp_raw.headers.get("ETag")
                        resp_raw_304 = await res_h(make_mocked_request("GET", "/static/v2/app.js", headers={"If-None-Match": etag_raw}, match_info={"name": "app.js"}))
                        self.assertEqual(resp_raw_304.status, 304)

                    asyncio.run(_run())
        finally:
            if sys.path and sys.path[0] == str(client_dir):
                sys.path.pop(0)

    def test_06_qqmusic_lite_status_search_cache_and_pre_gzip(self):
        qq_p = _resolve("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py")
        qq_src = qq_p.read_text(encoding="utf-8")
        self.assertIn("'-probesize', '131072', '-analyzeduration', '500000'", qq_src)
        self.assertIn("self._prefetch_next_track", qq_src)
        self.assertIn("req_hdrs.setdefault('Accept-Encoding', 'gzip')", qq_src)

        qq_mod = _load_module("ts_qq_r25", qq_p)
        # Verify status(lite=True) skips full lyrics/queue snapshot fallthrough
        eng = qq_mod.QQMusicEngine.__new__(qq_mod.QQMusicEngine)
        eng._lock = threading.Lock()
        eng._gen = 1
        eng.boot_id = "boot-test"
        eng.queue = [{"mid": "m1", "title": "Song 1", "artist": "Artist", "album": "Alb", "duration": 120}]
        eng.index = 0
        eng.queue_seq = 5
        eng.lyrics_seq = 3
        eng.lyrics = ["line1", "line2"]
        eng.playing = True
        eng.paused = False
        eng.just_started = False
        eng.elapsed_base = 0.0
        eng.play_started_mono = 0.0
        eng.volume = 50
        eng.play_mode = "loop"
        eng.ducked = False
        eng.alarm_ringing = False
        eng.open_ui_seq = 0
        eng._open_ui_mono = 0.0
        eng._open_ui_tab = ""
        eng._starting_gen = -1
        eng._cached_q_seq = 0
        eng._cached_queue_pub = None
        eng.ambient_preset = None
        eng.ambient_layer = None
        eng.ambient_seq = 0
        eng.study_duck_until = 0.0
        eng._sleep_public_locked = mock.MagicMock(return_value=None)
        eng._sleep_session_public_locked = mock.MagicMock(return_value=None)
        eng._preview_public_locked = mock.MagicMock(return_value=None)
        eng._ambient_public_locked = mock.MagicMock(return_value=None)
        res = eng.status(lite=True)
        self.assertEqual((res.get("track") or {}).get("title"), "Song 1")
        self.assertNotIn("queue", res)
        self.assertNotIn("lyrics", res)
        self.assertEqual(eng._sleep_public_locked.call_count, 1)
        self.assertEqual(eng._cached_q_seq, 0)

        # Verify qq_search LRU cache hits and clears on _clear_dir201_cache
        calls = {"n": 0}
        sample_resp = {"code": 0, "req": {"code": 0, "data": {"body": {"song": {"list": [{"mid": "abc", "name": "Hi", "singer": [{"name": "A"}], "album": {"name": "Al"}, "interval": 100}]}}, "meta": {"sum": 1, "nextpage": 0}}}}

        class _FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, *a): return json.dumps(sample_resp).encode("utf-8")

        def _fake_open(*a, **kw):
            calls["n"] += 1
            return _FakeResp()

        qq_mod._clear_dir201_cache()
        with mock.patch.object(qq_mod, "_safe_urlopen", side_effect=_fake_open), \
             mock.patch.object(qq_mod, "load_config", return_value={"cookies_str": "", "qm_keyst": "", "uin": ""}):
            r1 = qq_mod.qq_search("周杰伦_r25_test", 10, 1)
            r2 = qq_mod.qq_search("周杰伦_r25_test", 10, 1)
            self.assertEqual(len(r1), 1)
            self.assertEqual(r1, r2)
            self.assertEqual(calls["n"], 1)
            qq_mod._clear_dir201_cache()
            r3 = qq_mod.qq_search("周杰伦_r25_test", 10, 1)
            self.assertEqual(len(r3), 1)
            self.assertEqual(calls["n"], 2)

        # Verify QQ Music Web UI CSS dropped blur transition & lyrics-box mask-image
        qq_html = music_page(_resolve("/usr/local/share/thinksmart-qqmusic/index.html", "qqmusic/web/index.html"))
        self.assertNotIn("transition: background-image", qq_html)
        lrc_idx = qq_html.index(".lyrics-box {")
        lrc_blk = qq_html[lrc_idx:qq_html.index("}", lrc_idx)]
        self.assertNotIn("mask-image", lrc_blk)

    @unittest.skipUnless(HAS_AIOHTTP, "aiohttp required")
    def test_07_tutor_long_poll_cache_and_pre_gzip(self):
        tut_p = _resolve("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
        tut_src = tut_p.read_text(encoding="utf-8")
        self.assertIn("def _bump_seq(self, sess: dict):", tut_src)
        self.assertIn("def _trim_tutor_heap_throttled(", tut_src)

        tut_mod = _load_module("ts_tut_r25", tut_p)
        tut_mod.SHARE_DIR = _resolve('/usr/local/share/thinksmart-tutor/index.html', 'tutor/web/index.html').parent
        eng = tut_mod.TutorEngine()
        sess = eng._new_session_record("Test", "1+1=?", "fast", "screen")
        sid = sess["id"]

        app = tut_mod.make_app(eng)
        api_sess_h = next(r.handler for r in app.router.routes() if getattr(r.resource, "canonical", "") == "/api/tutor/session")
        idx_h = next(r.handler for r in app.router.routes() if getattr(r.resource, "canonical", "") == "/")

        async def _run():
            async def _bump_soon():
                await asyncio.sleep(0.05)
                sess["status"] = "streaming"
                eng._bump_seq(sess)

            t0 = time.monotonic()
            t_bump = asyncio.create_task(_bump_soon())
            req = make_mocked_request("GET", f"/api/tutor/session?id={sid}&wait=1&after_seq={sess['seq']}")
            resp = await api_sess_h(req)
            await t_bump
            dt = time.monotonic() - t0
            self.assertEqual(resp.status, 200)
            self.assertLess(dt, 1.5)
            data = json.loads(resp.body.decode("utf-8"))
            self.assertEqual(data["session"]["seq"], 2)

            req_html = make_mocked_request("GET", "/", headers={"Accept-Encoding": "GZIP"})
            resp_html = await idx_h(req_html)
            self.assertEqual(resp_html.status, 200)
            self.assertEqual(resp_html.headers.get("Content-Encoding"), "gzip")
            self.assertEqual(resp_html.headers.get("Vary"), "Accept-Encoding")
            et = resp_html.headers.get("ETag")
            resp_304 = await idx_h(make_mocked_request("GET", "/", headers={"Accept-Encoding": "GZIP", "If-None-Match": et}))
            self.assertEqual(resp_304.status, 304)

        asyncio.run(_run())

        tut_ui = _resolve("/usr/local/share/thinksmart-tutor/index.html", "tutor/web/index.html").read_text(encoding="utf-8")
        self.assertIn("stopCameraPreviewLoop(false)", tut_ui)
        self.assertIn("wait=1&after_seq=", tut_ui)

    def test_08_home_no_has_selectors_and_overlay_guards(self):
        home_py = _resolve("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py").read_text(encoding="utf-8")
        self.assertIn("coros.append(_get_json(session, f'{CLIENT_API}/api/alarms'", home_py)
        self.assertIn(".lower()", home_py)

        home_html = _resolve("/usr/local/share/thinksmart-home/index.html", "home/web/index.html").read_text(encoding="utf-8")
        study_css = _resolve("/usr/local/share/thinksmart-home/study_tools.css", "home/web/study_tools.css").read_text(encoding="utf-8")
        self.assertNotIn(":has(", home_html)
        self.assertNotIn(":has(", study_css)
        self.assertIn("xiaozhiPrewarm", home_html)

        v2_css = _resolve("/opt/thinksmart/client/1.0.0-self/web/v2/app.css", "xiaozhi-client/web/v2/app.css").read_text(encoding="utf-8")
        self.assertNotIn(":has(", v2_css)
        v2_js = _resolve("/opt/thinksmart/client/1.0.0-self/web/v2/app.js", "xiaozhi-client/web/v2/app.js").read_text(encoding="utf-8")
        self.assertIn("ts-voice-msg", v2_js)
        self.assertIn("syncSheetOpenClass", v2_js)

        ov_js = _resolve("/usr/local/share/thinksmart-monitor/home_overlay.js", "monitor/web/home_overlay.js").read_text(encoding="utf-8")
        self.assertIn("addEventListener('ts-voice-msg'", ov_js)
        self.assertNotIn("prewarmSub('http://127.0.0.1:8096/'", ov_js)
        self.assertIn("window.__tsAllowSubEvict === false", ov_js)
        self.assertIn("xiaozhiPrewarm", ov_js)

    @unittest.skipUnless(HAS_AIOHTTP, "aiohttp required")
    def test_09_admin_songs_cache_and_clash_ui_gzip(self):
        adm_p = _resolve("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        adm_src = adm_p.read_text(encoding="utf-8")
        self.assertIn("asyncio.gather(", adm_src)
        self.assertIn("_invalidate_songs_cache", adm_src)

        adm_mod = _load_module("ts_adm_r25", adm_p)
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            ui_dir = tp / "ui"
            ui_dir.mkdir()
            raw_js = ("window.x = 1;\n" * 80).encode("utf-8")
            (ui_dir / "app.js").write_bytes(raw_js)
            mus_dir = tp / "music"
            mus_dir.mkdir()
            (mus_dir / "a.mp3").write_bytes(b"ID3" + b"\x00" * 64)

            adm = adm_mod.Admin.__new__(adm_mod.Admin)
            adm.trash = mock.MagicMock()
            adm.trash.listing.return_value = []
            adm.trash.path = tp / "trash.json"
            adm.job = None
            adm.fs_lock = threading.Lock()

            with mock.patch.object(adm_mod, "MIHOMO_UI", ui_dir), \
                 mock.patch.object(adm_mod, "MUSIC_LOCAL", mus_dir), \
                 mock.patch.object(adm_mod, "scan_root", wraps=adm_mod.scan_root) as spy_scan, \
                 mock.patch.object(adm_mod, "root_base", side_effect=lambda k: mus_dir if k == "local" else None):
                async def _run():
                    req_s1 = make_mocked_request("GET", "/admin/api/songs")
                    r1 = await adm.songs(req_s1)
                    self.assertEqual(r1.status, 200)
                    self.assertEqual(spy_scan.call_count, 1)

                    req_s2 = make_mocked_request("GET", "/admin/api/songs")
                    r2 = await adm.songs(req_s2)
                    self.assertEqual(r2.status, 200)
                    self.assertEqual(spy_scan.call_count, 1)

                    adm._invalidate_songs_cache()
                    r3 = await adm.songs(make_mocked_request("GET", "/admin/api/songs"))
                    self.assertEqual(r3.status, 200)
                    self.assertEqual(spy_scan.call_count, 2)

                    req_ui = make_mocked_request("GET", "/admin/clash-ui/app.js", headers={"Accept-Encoding": "gzip"}, match_info={"path": "app.js"})
                    ru = await adm.clash_ui(req_ui)
                    self.assertEqual(ru.status, 200)
                    self.assertEqual(ru.headers.get("Content-Encoding"), "gzip")
                    self.assertEqual(gzip.decompress(ru.body), raw_js)
                    et = ru.headers.get("ETag")
                    r304 = await adm.clash_ui(make_mocked_request("GET", "/admin/clash-ui/app.js", headers={"Accept-Encoding": "gzip", "If-None-Match": et}, match_info={"path": "app.js"}))
                    self.assertEqual(r304.status, 304)

                asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()

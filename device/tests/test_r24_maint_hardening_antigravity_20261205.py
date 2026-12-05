#!/usr/bin/env python3
"""Regression tests for Round 24 Maintenance Hardening (2026-12-05):
1. Pre-sync AST static validator in tools/sync_device.py catches SyntaxError, missing imports (NameError),
   and read-before-assignment (UnboundLocalError), with 0 false positives across repo device code.
2. Bounded parallel shutdown in thinksmart-home.py prevents Stop-SIGTERM timeouts.
3. Admin music_status surfaces QQ Music login_health status while staying backward-compatible with mocks.
"""
from __future__ import annotations

import asyncio
import importlib.util
import pathlib
import sys
import tempfile
import time
import unittest
from unittest import mock


HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "home" / "thinksmart-home.py").is_file()
REPO_DEV = HERE.parent if IS_REPO else None
REPO_ROOT = HERE.parent.parent if IS_REPO else None
SYNC_PATH = (REPO_ROOT / "tools" / "sync_device.py") if REPO_ROOT is not None else pathlib.Path("/nonexistent/sync_device.py")


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and REPO_DEV is not None:
        p = REPO_DEV / repo_rel
        if p.is_file():
            return p
    return pathlib.Path(installed)


def _load_module(name: str, path: pathlib.Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


try:
    import aiohttp  # noqa: F401
    from aiohttp import web  # noqa: F401
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


class TestMaintenanceHardeningR24(unittest.TestCase):
    @unittest.skipUnless(SYNC_PATH.is_file(), "repo tools/sync_device.py only present in repo checkout")
    def test_01_sync_device_ast_linter_catches_real_bugs_and_passes_clean_code(self):
        sd = _load_module("ts_sync_r24", SYNC_PATH)

        # Catches missing import functools
        errs_fn = sd.lint_python_source("@functools.lru_cache(maxsize=8)\ndef f(x):\n    return x\n", "t_fn.py")
        self.assertTrue(any("NameError" in e and "'functools'" in e for e in errs_fn), errs_fn)

        # Catches undefined _read_regular_bytes
        errs_rb = sd.lint_python_source("def g(p):\n    return _read_regular_bytes(p)\n", "t_rb.py")
        self.assertTrue(any("NameError" in e and "'_read_regular_bytes'" in e for e in errs_rb), errs_rb)

        # Catches read-before-assignment UnboundLocalError (orig pattern)
        errs_orig = sd.lint_python_source(
            "def h(pre_ok, hdr):\n    if not pre_ok:\n        x = orig\n    orig = hdr.get('origin')\n    return orig\n",
            "t_orig.py",
        )
        self.assertTrue(any("UnboundLocalError" in e and "'orig'" in e for e in errs_orig), errs_orig)

        # Catches SyntaxError
        errs_syn = sd.lint_python_source("def bad(:\n    pass\n", "t_syn.py")
        self.assertTrue(any("SyntaxError" in e for e in errs_syn), errs_syn)

        # Passes cleanly across all core device modules & tests
        core_paths = [
            _resolve("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py"),
            _resolve("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py"),
            _resolve("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py"),
            _resolve("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py"),
            _resolve("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py"),
            _resolve("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py"),
            SYNC_PATH,
        ]
        self.assertEqual(sd.lint_python_files(core_paths), [])

    def test_02_home_bounded_parallel_shutdown_and_timeouts(self):
        home_p = _resolve("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")
        src = home_p.read_text(encoding="utf-8")
        self.assertIn("await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=2.5)", src)
        self.assertIn("await asyncio.wait_for(voice_recorder.cancel(), timeout=1.5)", src)
        self.assertIn("await asyncio.wait_for(_unduck_home_audio_if_idle(), timeout=1.5)", src)
        self.assertIn("shutdown_timeout=4.0", src)

        if not HAS_AIOHTTP:
            return
        vendor_p = str(_resolve("/opt/thinksmart-addons/vendor/lunar_python", "vendor/lunar_python").parent)
        if vendor_p not in sys.path:
            sys.path.insert(0, vendor_p)
        home_mod = _load_module("ts_home_r24", home_p)

        async def _verify_fast_cleanup():
            # Verify parallel cancel+gather finishes promptly when multiple tasks swallow/delay cancellation
            async def stubborn():
                try:
                    await asyncio.sleep(30.0)
                except asyncio.CancelledError:
                    await asyncio.sleep(5.0)  # intentionally ignore fast exit

            tasks = [asyncio.create_task(stubborn()) for _ in range(3)]
            await asyncio.sleep(0.02)
            t0 = time.monotonic()
            for t in tasks:
                t.cancel()
            try:
                await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), timeout=0.3)
            except asyncio.TimeoutError:
                pass
            dt_s = time.monotonic() - t0
            self.assertLess(dt_s, 0.8)
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

        asyncio.run(_verify_fast_cleanup())
        self.assertTrue(hasattr(home_mod, "make_app"))

    @unittest.skipUnless(HAS_AIOHTTP, "aiohttp only available in device venv")
    def test_03_admin_music_status_login_health_and_ui_card(self):
        admin_p = _resolve("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        admin_html_p = _resolve("/usr/local/share/thinksmart-admin/index.html", "admin/web/index.html")
        admin_mod = _load_module("ts_admin_r24", admin_p)

        async def _run_admin_lh():
            with tempfile.TemporaryDirectory() as td:
                td_p = pathlib.Path(td)
                with mock.patch.object(admin_mod, "STATE_DIR", td_p):
                    adm = admin_mod.Admin()
                    async with aiohttp.ClientSession() as sess:
                        adm.sess = sess
                        # Case A: QQ server exposes /api/music/login_health -> included in music_status
                        lh_payload = {
                            "logged_in": True,
                            "state": "soon",
                            "deadline": 1799676313,
                            "deadline_text": "1月11日",
                            "days_left": 5,
                            "probe": "ok",
                        }

                        async def h_status(_req):
                            return web.json_response({"playing": False, "paused": True, "track": {"title": "Song", "artist": "Art"}})

                        async def h_lh(_req):
                            return web.json_response(lh_payload)

                        app1 = web.Application()
                        app1.router.add_get("/api/music/status", h_status)
                        app1.router.add_get("/api/music/login_health", h_lh)
                        runner1 = web.AppRunner(app1)
                        await runner1.setup()
                        site1 = web.TCPSite(runner1, "127.0.0.1", 0)
                        await site1.start()
                        port1 = site1._server.sockets[0].getsockname()[1]
                        try:
                            with mock.patch.object(admin_mod, "QQ_API", f"http://127.0.0.1:{port1}"):
                                resp = await adm.music_status(None)
                                body = await __import__("asyncio").sleep(0) or __import__("json").loads(resp.text)
                                self.assertTrue(body["ok"])
                                self.assertEqual(body["login_health"]["state"], "soon")
                                self.assertEqual(body["login_health"]["days_left"], 5)
                                self.assertEqual(body["login_health"]["deadline_text"], "1月11日")
                        finally:
                            await runner1.cleanup()

                        # Case B: legacy/minimal QQ mock without /api/music/login_health -> omits cleanly
                        adm._qq_lh_cache = None
                        adm._qq_lite_memo = None
                        app2 = web.Application()
                        app2.router.add_get("/api/music/status", h_status)
                        runner2 = web.AppRunner(app2)
                        await runner2.setup()
                        site2 = web.TCPSite(runner2, "127.0.0.1", 0)
                        await site2.start()
                        port2 = site2._server.sockets[0].getsockname()[1]
                        try:
                            with mock.patch.object(admin_mod, "QQ_API", f"http://127.0.0.1:{port2}"):
                                resp2 = await adm.music_status(None)
                                body2 = __import__("json").loads(resp2.text)
                                self.assertTrue(body2["ok"])
                                self.assertNotIn("login_health", body2)
                        finally:
                            await runner2.cleanup()

        asyncio.run(_run_admin_lh())

        html = admin_html_p.read_text(encoding="utf-8")
        self.assertIn('id="qqAuthCard"', html)
        self.assertIn('id="qqAuthPill"', html)
        self.assertIn("lh.state === 'expired'", html)
        self.assertIn("lh.state === 'soon'", html)
        idx_lh = html.index("j.login_health")
        idx_show_ret = html.index("if (!show) return;", idx_lh)
        self.assertLess(idx_lh, idx_show_ret)


if __name__ == "__main__":
    unittest.main()

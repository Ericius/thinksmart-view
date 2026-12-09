#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for R42: Blank-screen clock rollover pulse + UI instant paint (2026-12-09)."""
from __future__ import annotations

import json
import os
import pathlib
import signal
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "kiosk" / "idle-blanker.py").is_file()
DEV_DIR = HERE.parent if IS_REPO else None


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and DEV_DIR is not None:
        p = DEV_DIR / repo_rel
        if p.exists():
            return p
    return pathlib.Path(installed)


def _load_blanker():
    ib_path = _resolve("/usr/local/bin/idle-blanker.py", "kiosk/idle-blanker.py")
    kiosk_dir = str(ib_path.parent)
    if kiosk_dir not in sys.path:
        sys.path.insert(0, kiosk_dir)
    import importlib.util

    name = f"ts_r42_blanker_{id(ib_path)}"
    spec = importlib.util.spec_from_file_location(name, str(ib_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod, ib_path


def _isolated_blanker(td: pathlib.Path, init_bl: int = 10):
    m, _ = _load_blanker()
    m.RUNTIME_DIR = td
    m.HINT_PATH = td / "thinksmart-screen.json"
    m.MIRROR_FLAG_PATH = td / "uxplay-mirroring-active"
    m.INTERCOM_FLAG_PATH = td / "intercom-call-active"
    m.USER_BRIGHTNESS_PATH = td / "user_brightness"
    m.LEGACY_USER_BRIGHTNESS_PATH = td / "legacy_user_brightness"
    m.NIGHT_VIEW_PATH = td / "thinksmart-night-view"
    m.SUNRISE_PATH = td / "thinksmart-sunrise.json"
    m.PROC_ROOT = td / "proc"
    m.PROC_ROOT.mkdir(parents=True, exist_ok=True)
    m.USER_BRIGHTNESS_PATH.write_text("3000\n", encoding="utf-8")
    return m, [init_bl]


class _Done(BaseException):
    pass


def _drive(m, bl, init_wall, init_mono, step_specs, extra_select_fds=None):
    """Run m._run() over deterministic (wall, mono, fn) steps and collect pause calls + poll_waits."""
    pause_calls = []
    poll_waits = []
    idx = [0]
    wall = [init_wall]
    mono = [init_mono]

    def fake_drain(fds, poll_wait, preview=None):
        poll_waits.append(poll_wait)
        i = idx[0]
        if i >= len(step_specs):
            raise _Done()
        idx[0] += 1
        w, mo, fn = step_specs[i]
        wall[0] = w
        mono[0] = mo
        return fn(m, bl)

    def fake_set_bl(val):
        bl[0] = val
        return True

    def fake_pause(paused, quiet=False):
        pause_calls.append((paused, quiet))

    saved_extra = list(m._EXTRA_SELECT_FDS)
    try:
        if extra_select_fds is not None:
            m._EXTRA_SELECT_FDS[:] = list(extra_select_fds)
        else:
            m._EXTRA_SELECT_FDS[:] = []
        with mock.patch.object(m, "open_input_devices", return_value=[]), \
                mock.patch.object(m, "drain", fake_drain), \
                mock.patch.object(m, "get_brightness", side_effect=lambda: bl[0]), \
                mock.patch.object(m, "set_brightness", side_effect=fake_set_bl), \
                mock.patch.object(m, "set_blank_render_paused", side_effect=fake_pause), \
                mock.patch.object(m.signal, "signal"), \
                mock.patch.object(m.time, "monotonic", side_effect=lambda: mono[0]), \
                mock.patch.object(m.time, "time", side_effect=lambda: wall[0]):
            try:
                m._run()
            except _Done:
                pass
    finally:
        m._EXTRA_SELECT_FDS[:] = saved_extra

    return pause_calls, poll_waits


class TestBlankClockTick(unittest.TestCase):
    def test_01_minute_boundary_quiet_pulse_and_re_pause(self):
        with tempfile.TemporaryDirectory() as td:
            m, bl = _isolated_blanker(pathlib.Path(td), init_bl=10)
            base_wall = (int(1796802600 // 60) * 60) + 58.0  # :58.0
            base_mono = 1000.0
            idle = lambda _m, _bl: False

            steps = [
                (base_wall + 1.0, base_mono + 1.0, idle),   # :59.0 (last_render_check was None -> (True, False))
                (base_wall + 2.1, base_mono + 2.1, idle),   # +1m :00.1 -> opens quiet pulse (False, True)
                (base_wall + 2.8, base_mono + 2.8, idle),   # +1m :00.8 -> mid pulse (no pause call)
                (base_wall + 3.7, base_mono + 3.7, idle),   # +1m :01.7 -> closes quiet pulse (True, True)
                (base_wall + 62.1, base_mono + 62.1, idle), # +2m :00.1 -> second quiet pulse (False, True)
            ]
            calls, waits = _drive(m, bl, base_wall, base_mono, steps, extra_select_fds=[999])

            self.assertEqual(
                calls,
                [
                    (True, False),   # startup blank pause
                    (True, False),   # initial RENDER_RECHECK
                    (False, True),   # minute 1 pulse start
                    (True, True),    # minute 1 pulse end
                    (False, True),   # minute 2 pulse start
                ],
                calls,
            )
            # Poll wait tightens near minute boundary and during active pulse
            self.assertTrue(any(w < m.RENDER_RECHECK for w in waits), waits)

    def test_02_redundant_blank_req_does_not_cancel_active_pulse(self):
        with tempfile.TemporaryDirectory() as td:
            m, bl = _isolated_blanker(pathlib.Path(td), init_bl=10)
            base_wall = (int(1796802600 // 60) * 60) + 59.0
            base_mono = 2000.0
            idle = lambda _m, _bl: False

            def send_blank_req(_m, _bl):
                # Simulates night view ntScreenOff() sending another screen_off mid-pulse
                _m.HINT_PATH.write_text(json.dumps({"brightness": 30, "idle": 60, "blank_seq": 42}), encoding="utf-8")
                return False

            steps = [
                (base_wall + 0.2, base_mono + 0.2, idle),            # :59.2 -> initial recheck (True, False)
                (base_wall + 1.1, base_mono + 1.1, idle),            # +1m :00.1 -> opens pulse (False, True)
                (base_wall + 1.4, base_mono + 1.4, send_blank_req),  # +1m :00.4 -> redundant blank_req mid-pulse
                (base_wall + 3.0, base_mono + 3.0, idle),            # +1m :02.0 -> closes pulse (True, True)
            ]
            calls, _ = _drive(m, bl, base_wall, base_mono, steps)

            self.assertEqual(
                calls,
                [(True, False), (True, False), (False, True), (True, True)],
                calls,
            )

    def test_03_wake_clears_pulse_and_resumes_non_quiet(self):
        with tempfile.TemporaryDirectory() as td:
            m, bl = _isolated_blanker(pathlib.Path(td), init_bl=10)
            base_wall = (int(1796802600 // 60) * 60) + 59.0
            base_mono = 3000.0
            idle = lambda _m, _bl: False
            touch = lambda _m, _bl: True

            steps = [
                (base_wall + 0.2, base_mono + 0.2, idle),   # :59.2 -> initial recheck
                (base_wall + 1.1, base_mono + 1.1, idle),   # +1m :00.1 -> opens pulse (False, True)
                (base_wall + 1.3, base_mono + 1.3, touch),  # +1m :00.3 -> user wakes mid-pulse
                (base_wall + 3.0, base_mono + 3.0, idle),   # awake, no stale re-pause
            ]
            calls, _ = _drive(m, bl, base_wall, base_mono, steps)

            self.assertEqual(calls, [(True, False), (True, False), (False, True), (False, False)], calls)

    def test_04_kiosk_recycle_active_suppresses_pulse(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            m, bl = _isolated_blanker(td_p, init_bl=10)
            base_wall = (int(1796802600 // 60) * 60) + 59.0
            base_mono = 4000.0
            recycle_p = td_p / "thinksmart-kiosk-recycle"

            def start_recycle(_m, _bl):
                recycle_p.write_text(json.dumps({"until": base_wall + 15.0}), encoding="utf-8")
                return False

            idle = lambda _m, _bl: False
            steps = [
                (base_wall + 0.2, base_mono + 0.2, start_recycle),
                (base_wall + 1.2, base_mono + 1.2, idle),
            ]
            calls, _ = _drive(m, bl, base_wall, base_mono, steps)

            # During recycle window, set_blank_render_paused(False) is called (non-quiet recycle path), not re-paused
            self.assertIn((False, False), calls)
            self.assertNotIn((True, True), calls)

    def test_05_quiet_set_blank_render_paused_signals_without_info_log(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            m, _ = _isolated_blanker(td_p, init_bl=10)
            proc = m.PROC_ROOT / "43210"
            proc.mkdir(parents=True)
            (proc / "cmdline").write_bytes(b"/usr/lib/webkit2gtk-4.1/WebKitWebProcess\x004\x00")
            (proc / "stat").write_text("43210 (WebKitWebProcess) T 1 1 1 0\n", encoding="utf-8")

            uid = os.getuid()
            fake_stat = types.SimpleNamespace(st_uid=uid)
            real_scandir = os.scandir

            def fake_scandir(root):
                it = real_scandir(root)
                entries = []
                for e in it:
                    class _Entry:
                        name = e.name
                        path = e.path
                        def stat(self, follow_symlinks=True):
                            return fake_stat
                    entries.append(_Entry())
                class _Ctx:
                    def __enter__(self):
                        return self
                    def __iter__(self):
                        return iter(entries)
                    def __exit__(self, *a):
                        return False
                return _Ctx()

            with mock.patch.object(os, "scandir", fake_scandir), \
                    mock.patch.object(os, "kill") as kill_mock, \
                    mock.patch.object(m.logger, "info") as log_mock:
                m.set_blank_render_paused(False, quiet=True)
                kill_mock.assert_called_once_with(43210, signal.SIGCONT)
                log_mock.assert_not_called()

                kill_mock.reset_mock()
                (proc / "stat").write_text("43210 (WebKitWebProcess) S 1 1 1 0\n", encoding="utf-8")
                m.set_blank_render_paused(True, quiet=True)
                kill_mock.assert_called_once_with(43210, signal.SIGSTOP)
                log_mock.assert_not_called()

    def test_06_invariants_and_frontend_clock_resync(self):
        _, ib_path = _load_blanker()
        ib_src = ib_path.read_text(encoding="utf-8")
        self.assertIn("RENDER_RECHECK   = 2.0", ib_src)
        self.assertIn("poll_wait = RENDER_RECHECK", ib_src)
        self.assertIn("set_blank_render_paused(not kiosk_recycle_active())", ib_src)
        self.assertIn("CLOCK_PULSE_SECONDS = 1.5", ib_src)

        home_p = _resolve("/usr/local/share/thinksmart-home/index.html", "home/web/index.html")
        home_src = home_p.read_text(encoding="utf-8")
        self.assertIn("const anim = !document.body.classList.contains('still');", home_src)
        self.assertIn("if (hh !== lastHH) { hhEl.textContent = hh; if (lastHH && anim) replay(hhEl, 'tick'); else hhEl.classList.remove('tick'); lastHH = hh; }", home_src)
        self.assertGreaterEqual(home_src.count("if (Math.floor(Date.now() / 60000) !== lastClockMin) tickClock();"), 2)

        app_p = _resolve("/opt/thinksmart/client/current/web/v2/app.js", "xiaozhi-client/web/v2/app.js")
        if not app_p.exists():
            # Alternate client deploy path if installed outside /opt/thinksmart
            for cand in (
                pathlib.Path("/opt/thinksmart/client/web/v2/app.js"),
                pathlib.Path("/usr/local/share/thinksmart-client/web/v2/app.js"),
            ):
                if cand.exists():
                    app_p = cand
                    break
        if app_p.exists():
            app_src = app_p.read_text(encoding="utf-8")
            self.assertIn("let _xzClockMin = -1;", app_src)
            self.assertIn("_xzClockMin = Math.floor(now.getTime() / 60000);", app_src)
            self.assertIn("const _syncXzClockOnWake = () => { if (Math.floor(Date.now() / 60000) !== _xzClockMin) scheduleXzClock(); };", app_src)
            self.assertIn("if (name === 'state' || name === 'snapshot') _syncXzClockOnWake();", app_src)


if __name__ == "__main__":
    unittest.main()

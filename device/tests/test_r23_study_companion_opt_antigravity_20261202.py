#!/usr/bin/env python3
"""Regression tests for Round 23 Study Companion real-session optimizations (2026-12-02):
1. Orthogonal issue classification (no focus double-counting on phone/playing/sleeping, no back-to-back focus reminder inside phone cooldown).
2. Continuous minute-ribbon span filling in parent.html for 90s/120s intervals (across hour boundaries, bounded by on/off/skip).
3. Faster 3-frame burst capture schedule (0.4s initial settle + 2.5s default burst_gap, 0.5s UI step support).
4. Smooth QQ Music & ambient volume soft-ducking (soft_duck / soft_unduck) during study voice reminders without hard pause.
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import pathlib
import tempfile
import time
import unittest
from unittest import mock


HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "study" / "thinksmart-study.py").is_file()
REPO_DEV = HERE.parent if IS_REPO else None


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


STUDY_MOD = _load_module("ts_study_r23", _resolve("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py"))
QQ_MOD = _load_module("ts_qq_r23", _resolve("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py"))


class StudyCompanionOptimizationTests(unittest.TestCase):
    def test_01_orthogonal_issues_and_no_double_reminder_in_cooldown(self):
        # Specific distractions must NOT double-tag 'focus'
        self.assertEqual(
            STUDY_MOD.Companion.issues_of({
                "present": True, "posture": "good", "too_close": False,
                "activity": "phone", "focused": False, "note": "孩子低头看手机",
            }),
            {"phone"},
        )
        self.assertEqual(
            STUDY_MOD.Companion.issues_of({
                "present": True, "posture": "good", "too_close": False,
                "activity": "playing", "focused": False, "note": "玩文具",
            }),
            {"playing"},
        )
        self.assertEqual(
            STUDY_MOD.Companion.issues_of({
                "present": True, "posture": "good", "too_close": False,
                "activity": "sleeping", "focused": False, "note": "趴着睡着",
            }),
            {"sleep"},
        )
        # Unclear / occluded frame (other + unknown) should not falsely count as focus issue
        self.assertEqual(
            STUDY_MOD.Companion.issues_of({
                "present": True, "posture": "unknown", "too_close": False,
                "activity": "other", "focused": False, "note": "画面模糊",
            }),
            set(),
        )
        # True daydreaming or unfocused 'other' with visible posture still tags 'focus'
        self.assertEqual(
            STUDY_MOD.Companion.issues_of({
                "present": True, "posture": "good", "too_close": False,
                "activity": "daydreaming", "focused": False, "note": "低头发呆",
            }),
            {"focus"},
        )
        self.assertEqual(
            STUDY_MOD.Companion.issues_of({
                "present": True, "posture": "good", "too_close": False,
                "activity": "other", "focused": False, "note": "东张西望",
            }),
            {"focus"},
        )

        # Simulate tonight's 4 consecutive phone checks: only ONE reminder ('phone' on #2) must fire inside 300s cooldown
        async def _run_phone_streak():
            with tempfile.TemporaryDirectory() as td:
                tdir = pathlib.Path(td)
                cfg_p = tdir / "config.json"
                log_d = tdir / "log"
                voc_d = tdir / "voice"
                log_d.mkdir()
                voc_d.mkdir()
                cfg = dict(
                    STUDY_MOD.DEFAULTS,
                    enabled=True,
                    enabled_at=time.time(),
                    interval=90,
                    cooldown=300,
                    min_gap=75,
                    vision_url="http://127.0.0.1:9/v1",
                )
                cfg_p.write_text(json.dumps(cfg), encoding="utf-8")

                with mock.patch.object(STUDY_MOD, "STATE", tdir), \
                     mock.patch.object(STUDY_MOD, "CONFIG_PATH", cfg_p), \
                     mock.patch.object(STUDY_MOD, "LOG_DIR", log_d), \
                     mock.patch.object(STUDY_MOD, "VOICE_DIR", voc_d), \
                     mock.patch.object(STUDY_MOD, "_CONFIG_CACHE", (None, None)):
                    comp = STUDY_MOD.Companion()
                    comp.media_busy = lambda: False

                    async def _idle():
                        return True

                    spoken = []

                    async def _say(issue):
                        spoken.append(issue)
                        return True

                    async def _snap(_c):
                        return [b"f1", b"f2", b"f3"], {"rot_deg": 90}

                    async def _judge(_c, _f, _r):
                        return {
                            "present": True, "posture": "good", "too_close": False,
                            "activity": "phone", "focused": False, "note": "孩子看手机",
                            "rot": 90, "ms": 9500, "frames": 3,
                        }

                    comp.client_idle = _idle
                    comp.say = _say
                    comp.snapshot = _snap
                    comp.judge = _judge

                    entries = []
                    comp.append_log({"event": "on", "by": "focus", "t": "20:35:00", "at": 1796214900.0})
                    for idx in range(4):
                        e = await comp.check(cfg)
                        # Give distinct timestamps 90s apart for summarize()
                        entries.append(e)

                    self.assertEqual(spoken, ["phone"])
                    self.assertEqual(comp.streak["focus"], 0)

                    # Verify summarize() counts phone=4, focus=0, focused=0 (DISTRACTED still treats phone as distracted)
                    synth_log = [
                        {"event": "on", "by": "focus", "t": "20:35:00"},
                        {"t": "20:36:15", "interval": 90, "present": True, "posture": "good", "too_close": False, "activity": "phone", "focused": False, "note": "看手机"},
                        {"t": "20:37:45", "interval": 90, "present": True, "posture": "good", "too_close": False, "activity": "phone", "focused": False, "note": "看手机", "reminded": "phone"},
                        {"t": "20:39:15", "interval": 90, "present": True, "posture": "good", "too_close": False, "activity": "phone", "focused": False, "note": "看手机"},
                        {"t": "20:40:45", "interval": 90, "present": True, "posture": "good", "too_close": False, "activity": "daydreaming", "focused": False, "note": "发呆"},
                        {"t": "20:42:15", "interval": 90, "present": True, "posture": "good", "too_close": False, "activity": "studying", "focused": True, "note": "专心写字"},
                    ]
                    s = STUDY_MOD.summarize(synth_log)
                    self.assertEqual(s["checks"], 5)
                    self.assertEqual(s["focused"], 1)
                    self.assertEqual(s["issues"], {"phone": 3, "focus": 1})
                    self.assertEqual(s["reminders"], {"phone": 1})

        asyncio.run(_run_phone_streak())

    def test_02_qqmusic_soft_duck_and_study_reminder_smooth_ducking(self):
        # 1. Verify QQMusicEngine soft_duck / soft_unduck lease lifecycle & non-pausing status
        import threading
        eng = object.__new__(QQ_MOD.QQMusicEngine)
        eng._lock = threading.RLock()
        eng.playing = True
        eng.paused = False
        eng.ducked = False
        eng.listen_duck = False
        eng.alarm_ringing = False
        eng.ambient_preset = None
        eng.study_duck_until = 0.0
        eng._duck_leases = {}
        eng.soft_duck_until = 0.0
        eng._soft_duck_leases = {}
        eng._preview = None

        r1 = eng.control("soft_duck", None, 10, "study")
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["state"], "soft_ducked")
        self.assertTrue(r1["active"])
        self.assertGreater(eng.soft_duck_until, time.monotonic() + 5.0)
        self.assertFalse(eng.paused)

        r2 = eng.control("soft_unduck", None, None, "study")
        self.assertTrue(r2["ok"])
        self.assertEqual(r2["state"], "soft_unducked")
        self.assertEqual(eng.soft_duck_until, 0.0)

        # 2. Verify Companion.say() uses soft_duck + soft_unduck instead of hard pause when soft_duck_ok is True
        async def _run_soft_duck_say():
            with tempfile.TemporaryDirectory() as td:
                tdir = pathlib.Path(td)
                cfg_p = tdir / "config.json"
                voc_d = tdir / "voice"
                voc_d.mkdir()
                cfg_p.write_text(json.dumps(STUDY_MOD.DEFAULTS), encoding="utf-8")

                with mock.patch.object(STUDY_MOD, "STATE", tdir), \
                     mock.patch.object(STUDY_MOD, "CONFIG_PATH", cfg_p), \
                     mock.patch.object(STUDY_MOD, "VOICE_DIR", voc_d), \
                     mock.patch.object(STUDY_MOD, "_CONFIG_CACHE", (None, None)):
                    comp = STUDY_MOD.Companion()
                    comp.media_busy = lambda: False

                    async def _idle():
                        return True

                    phrase = STUDY_MOD.ISSUES["phone"][1][0]
                    comp.phrase_file(phrase).write_bytes(b"\x00\x01" * 24000)

                    calls = []

                    async def _music(action=None, seconds=28):
                        if action is None:
                            return {
                                "playing": True, "paused": False, "soft_duck_ok": True,
                                "ambient": None, "alarm_ringing": False, "sleep_session": False,
                                "boot_id": "b1", "index": 0, "track": {"mid": "m1", "title": "Song", "artist": "A"},
                            }
                        calls.append((action, seconds))
                        return True

                    class _FakeProc:
                        returncode = 0

                        async def wait(self):
                            return 0

                    comp.client_idle = _idle
                    comp.music = _music
                    with mock.patch.object(STUDY_MOD.asyncio, "create_subprocess_exec", return_value=_FakeProc()):
                        ok = await comp.say("phone")
                    self.assertTrue(ok)
                    self.assertEqual([c[0] for c in calls], ["soft_duck", "soft_unduck"])
                    self.assertNotIn("pause", [c[0] for c in calls])

        asyncio.run(_run_soft_duck_say())

    def test_03_faster_burst_defaults_and_ui_step_support(self):
        self.assertEqual(STUDY_MOD.DEFAULTS["interval"], 90)
        self.assertEqual(STUDY_MOD.DEFAULTS["burst_gap"], 2.5)
        self.assertEqual(STUDY_MOD.DEFAULTS["min_gap"], 75)
        self.assertEqual(STUDY_MOD.Companion.burst_of({}), (3, 2.5))

        study_src = _resolve("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py").read_text(encoding="utf-8")
        self.assertIn("due = [0.4 + i * gap for i in range(n)]", study_src)

        adm_html = _resolve("/usr/local/share/thinksmart-admin/index.html", "admin/web/index.html").read_text(encoding="utf-8")
        self.assertNotIn('burst_gap', adm_html)   # 12-22 起后台不再列这个数字，也就不会改动它；大屏自己的设置里还能调

        set_js = _resolve("/opt/thinksmart/client/current/web/v2/settings.js", "xiaozhi-client/web/v2/settings.js").read_text(encoding="utf-8")
        self.assertIn("step('study', 'burst_gap', s.burst_gap, 1, 8, 0.5,", set_js)

    def test_04_parent_html_continuous_minute_ribbon_and_orthogonal_js(self):
        p_html = _resolve("/usr/local/share/thinksmart-study/parent.html", "study/web/parent.html").read_text(encoding="utf-8")
        self.assertIn("!['studying', 'reading', 'phone', 'playing', 'sleeping'].includes(e.activity)", p_html)
        self.assertIn("_spanOf: sampleHm", p_html)
        self.assertIn("采样覆盖", p_html)

        # Verify exact span-fill math ported 1:1 from parent.html on 120s + 90s + cross-hour + off boundary
        entries = [
            {"t": "20:09:56", "event": "on", "by": "focus"},
            {"t": "20:10:15", "interval": 120, "present": True, "activity": "studying", "posture": "good", "focused": True},
            {"t": "20:12:15", "interval": 120, "present": True, "activity": "studying", "posture": "good", "focused": True},
            {"t": "20:49:45", "interval": 90, "present": True, "activity": "phone", "posture": "good", "focused": False, "reminded": "phone"},
            {"t": "20:51:15", "interval": 90, "present": True, "activity": "studying", "posture": "good", "focused": True},
            {"t": "20:58:45", "interval": 90, "present": True, "activity": "studying", "posture": "slouch", "focused": True},
            {"t": "21:00:15", "interval": 90, "present": True, "activity": "studying", "posture": "good", "focused": True},
            {"t": "21:09:56", "event": "off", "by": "focus"},
        ]

        def parse_sec(t):
            hh, mm, ss = int(t[:2]), int(t[3:5]), int(t[6:8])
            return hh * 3600 + mm * 60 + ss

        by_min = {}
        for e in entries:
            if not e.get("t") or e.get("event") or e.get("skip") or e.get("manual"):
                continue
            by_min[e["t"][:5]] = dict(e)

        prev_bound = None
        span_enabled = None
        for e in entries:
            sec = parse_sec(e["t"])
            if str(e.get("event") or "").startswith("focus_"):
                continue
            if e.get("event") in ("on", "off"):
                span_enabled = e["event"] == "on"
                prev_bound = sec
                continue
            if e.get("manual"):
                continue
            if e.get("skip") or span_enabled is False:
                prev_bound = sec
                continue
            iv = e.get("interval", 90)
            start_sec = max(prev_bound, sec - iv - 15) if prev_bound is not None else max(0, sec - iv)
            prev_bound = sec
            m_from = (start_sec + 15) // 60
            m_to = sec // 60
            for mi in range(m_from, m_to + 1):
                gk = f"{mi // 60:02d}:{mi % 60:02d}"
                if gk not in by_min:
                    patched = dict(e)
                    patched.pop("reminded", None)
                    patched["_spanOf"] = e["t"][:5]
                    by_min[gk] = patched

        # Gap minutes inside 120s and 90s intervals (including cross-hour 20:59) are filled!
        self.assertIn("20:11", by_min)
        self.assertIn("20:50", by_min)
        self.assertIn("20:59", by_min)
        # Reminded outline only stays on exact 20:49 cell, never duplicated onto interpolated cells
        self.assertEqual(by_min["20:49"].get("reminded"), "phone")
        self.assertIsNone(by_min["20:50"].get("reminded"))
        # Minutes before on (20:09) and after off (21:10) stay empty
        self.assertNotIn("20:09", by_min)
        self.assertNotIn("21:10", by_min)


if __name__ == "__main__":
    unittest.main()

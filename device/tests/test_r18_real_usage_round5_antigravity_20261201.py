#!/usr/bin/env python3
"""Permanent regression suite for Round 5 Real-World Usage Test (2026-12-01).

Covers:
1. XiaoZhi Client Voice & Connection Lifecycle (`app.py`):
   - `tts: stop` with `xiaozhi-hub` (`features.vad_end == True`) no longer truncates normal replies via `NORMAL_STOP_TAIL` when `'interrupted'` is omitted, while explicit `'interrupted': True` still trims playback immediately.
   - `_listen_after_reply` dynamically extends `give_up` for buffered audio tails (`> 3s`).
   - Idle Hub WS close race in `wake()`, `say()`, and `ptt_start()` performs a silent 1-shot reconnect instead of failing deaf and playing `'bye'`; `start_listening()` drains stale `_send_q` packets; `power_off()`/`reboot()` stop active alarm rings first.
2. Volume Autorepeat, Bluetooth Ducking, Wake Verification & Config (`device.py`, `app.py`, `bt_helper.py`, `wake_verify.py`, `config.py`):
   - `Keys` passes `repeat=(value == 2)` with 1-arg `TypeError` fallback; `Client.volume_step` coalesces 30Hz hardware autorepeat while preserving every discrete single press.
   - `background_target()` mutes Bluetooth A2DP during Intercom calls / AirPlay sessions and ducks during Tutor speech; `bt_helper.py` persists `desired_power`.
   - `wake_verify.py` aligns `strict` per syllable for mixed Latin+CJK wake labels (`Hi小智`, `Hello小智`); `config.load()` guards malformed `wake_words` and boolean `wake_verify`.
3. Alarms Clip Integrity & Home DeskTimer Voice Unification (`alarms.py`, `mcp.py`, `bridge.py`):
   - `Alarms.load()` clears `clip` when `clips/<id>.wav` is missing and drops stale `.wav` on reused reminder IDs; `_ringing` caps catch-up notes to `<= 190` chars; `_model_poller` retries missing reminder clips.
   - `self.alarm.list` and `self.alarm.cancel(kind='timer')` unify seamlessly with Home `DeskTimer` (`:8095`) when `hub.connected` is True; `self.alarm.snooze` coerces float/string integer minutes (`5.0`, `'5'`).
4. Night Cold-Boot Display Blanking & Proximity Wake (`idle-blanker.py`, `vcnl4200-proximity-daemon.py`, `thinksmart-kiosk.py`, `net_ctl.py`):
   - `idle-blanker.py` clamps cold-boot / restart brightness to `NIGHT_LEVEL` (`1400`) during `00:00-06:30` or pre-existing `thinksmart-night-view` without letting initial `HINT_PATH`/`MODE_PATH` reads blast daytime glare, while honoring subsequent explicit user brightness changes.
   - `vcnl4200-proximity-daemon.py` returns `bool` from `trigger_wake()`, retains `prox_armed` if cooldown blocks wake, and seeds `baseline_prox` after the 3.5s grace window.
5. Cross-Module & Sync Tooling (`thinksmart-tutor.py`, `admin_handler.py`, `thinksmart-intercom.py`, `thinksmart-study.py`, `monitor/web/index.html`, `thinksmart-set-failover-keys`, `sync_mac_companion.py`, `sync_device.py`, `install.sh`).
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
import types
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

THIS_FILE = pathlib.Path(__file__).resolve()
IS_REPO = THIS_FILE.parent.name == "tests" and THIS_FILE.parent.parent.name == "device"
REPO_ROOT = THIS_FILE.parent.parent.parent if IS_REPO else None
DEVICE_ROOT = THIS_FILE.parent.parent if IS_REPO else None
CLIENT_PARENT = (
    DEVICE_ROOT / "xiaozhi-client"
    if IS_REPO
    else pathlib.Path("/opt/thinksmart/client/1.0.0-self")
)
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


def _ensure_client_importable():
    if str(CLIENT_PARENT) not in sys.path:
        sys.path.insert(0, str(CLIENT_PARENT))
    kiosk_dir = (DEVICE_ROOT / "kiosk") if IS_REPO and DEVICE_ROOT is not None else pathlib.Path("/usr/local/bin")
    if str(kiosk_dir) not in sys.path:
        sys.path.insert(0, str(kiosk_dir))
    # Provide lightweight stubs if native audio/opus libs are absent on Mac host Python
    for mod_name, attrs in (
        ("opuslib_next", {"Encoder": object, "Decoder": object, "APPLICATION_VOIP": 2048}),
        ("sounddevice", {}),
        ("soxr", {}),
        ("sherpa_onnx", {}),
        ("webrtc_audio_processing", {"AudioProcessingModule": object}),
        ("aiohttp", {"ClientSession": object, "ClientTimeout": object}),
        ("websockets", {}),
    ):
        if mod_name not in sys.modules:
            try:
                __import__(mod_name)
            except ImportError:
                m = types.ModuleType(mod_name)
                for k, v in attrs.items():
                    setattr(m, k, v)
                sys.modules[mod_name] = m
    if "thinksmart_client.opus" not in sys.modules:
        try:
            import thinksmart_client.opus  # noqa: F401
        except (ImportError, OSError):
            op_stub = types.ModuleType("thinksmart_client.opus")
            op_stub.Encoder = object
            op_stub.Decoder = object
            sys.modules["thinksmart_client.opus"] = op_stub
    if "thinksmart_client.speex_aec" not in sys.modules:
        try:
            import thinksmart_client.speex_aec  # noqa: F401
        except (ImportError, OSError):
            sp_stub = types.ModuleType("thinksmart_client.speex_aec")
            sp_stub.LinearAec = object
            sys.modules["thinksmart_client.speex_aec"] = sp_stub
    if "numpy" not in sys.modules:
        try:
            import numpy  # noqa: F401
        except ImportError:
            np_stub = types.ModuleType("numpy")
            np_stub.float32 = float
            np_stub.int16 = int
            np_stub.zeros = lambda shape, dtype=None: [0.0] * (shape[0] if isinstance(shape, tuple) else int(shape))
            sys.modules["numpy"] = np_stub


class TestRound5RealUsageFixes(unittest.TestCase):
    def test_01_client_tts_stop_no_truncation_idle_ws_retry_and_ring_shutdown(self):
        _ensure_client_importable()
        app_src = _resolve_file(
            "/opt/thinksmart/client/1.0.0-self/thinksmart_client/app.py",
            "xiaozhi-client/thinksmart_client/app.py",
        ).read_text(encoding="utf-8")
        self.assertIn("not self.hub.features.get('vad_end') and self.audio.player.buffered() > NORMAL_STOP_TAIL", app_src)
        self.assertIn("min(30.0, max(3.0, self.audio.player.buffered() + 0.5))", app_src)

        try:
            from thinksmart_client import app as client_app
        except ImportError:
            return

        # 1) Behavioral check: normal tts:stop with vad_end=True and 1.25s queued audio must NOT trim!
        trimmed = []
        published = []
        dummy = object.__new__(client_app.Client)
        dummy.audio = types.SimpleNamespace(
            player=types.SimpleNamespace(
                buffered=lambda: 1.25,
                trim=lambda n: trimmed.append(n),
                ran_out=[],
                late=[],
            ),
            take_echo_levels=lambda: None,
            aec_hold=False,
        )
        dummy.reply_packets = 12
        dummy.muted_packets = 0
        dummy.reply_samples = 24000
        dummy.hub = types.SimpleNamespace(features={"vad_end": True}, connected=True)
        dummy.bot_msg = {"id": 1, "role": "bot", "text": "完整回答不截断"}
        dummy.question = None
        dummy.abort_pending = None
        dummy.recognising = False
        dummy.awaiting_text = False
        dummy.mute_audio = False
        dummy.listen_after_reply = False
        dummy._suppress_followup_once = False
        dummy.uploading = False
        dummy.state = "speaking"
        dummy._reply_gen = 1
        dummy.screen = types.SimpleNamespace(release=lambda: None, hold=lambda: None, poke=lambda: None)
        dummy.keys = types.SimpleNamespace(mic_on=True)
        dummy.brightness = lambda: {"level": 80, "dimmed": False}
        dummy.screen_off = {"enabled": True, "minutes": 5}
        dummy.volume = 32
        dummy.events = types.SimpleNamespace(publish=lambda ev, data: published.append((ev, data)))
        dummy.publish_message = lambda m: published.append(("message", dict(m)))

        asyncio.run(dummy._on_json({"type": "tts", "state": "stop"}))
        self.assertEqual(trimmed, [])
        self.assertFalse(any(ev == "message" and d.get("interrupted") for ev, d in published))

        # Explicit interrupted=True MUST still trim immediately and mark bot_msg['interrupted'] = True
        dummy.bot_msg = {"id": 2, "role": "bot", "text": "被打断的回答"}
        dummy.state = "speaking"
        asyncio.run(dummy._on_json({"type": "tts", "state": "stop", "interrupted": True}))
        self.assertEqual(trimmed, [0])
        self.assertTrue(any(ev == "message" and d.get("interrupted") is True for ev, d in published))

        # 2) Behavioral check: wake() silently reconnects once when reused idle WS fails on first send, and drains stale _send_q
        send_calls = []
        close_calls = []

        class _FakeHub:
            def __init__(self):
                self.connected = True
                self.features = {"vad_end": True}
                self._attempt = 0

            async def send(self, obj):
                self._attempt += 1
                send_calls.append((self._attempt, obj))
                if self._attempt == 1:
                    self.connected = False
                    return False
                return True

            async def close(self):
                close_calls.append(True)
                self.connected = False

        wcli = object.__new__(client_app.Client)
        wcli.hub = _FakeHub()
        wcli.ring = None
        wcli.preview = None
        wcli.keys = types.SimpleNamespace(mic_on=True)
        wcli.state = "idle"
        wcli.vad_ended = False
        wcli.recognising = False
        wcli.awaiting_text = False
        wcli.hub_pending = False
        wcli.uploading = False
        wcli.aborted_at = None
        wcli._reply_gen = 0
        wcli._silent_close = False
        wcli.cfg = {"wake_sound": "off", "follow_up_seconds": 8}
        wcli.screen = types.SimpleNamespace(poke=lambda: None, hold=lambda: None, release=lambda: None)
        wcli.audio = types.SimpleNamespace(aec_hold=False)
        wcli.brightness = lambda: {"level": 80, "dimmed": False}
        wcli.screen_off = {"enabled": True, "minutes": 5}
        wcli.volume = 32
        wcli.events = types.SimpleNamespace(publish=lambda *a: None)

        async def _fake_ensure_connected(quiet=False):
            wcli.hub.connected = True
            return True

        wcli.ensure_connected = _fake_ensure_connected

        async def _run_wake():
            wcli._send_q = asyncio.Queue(maxsize=10)
            wcli._send_q.put_nowait(b"stale_pkt_1")
            wcli._send_q.put_nowait(b"stale_pkt_2")
            await wcli.wake("button")
            return wcli._send_q.qsize()

        rem_q = asyncio.run(_run_wake())
        self.assertEqual(len(close_calls), 1)
        self.assertEqual(len(send_calls), 2)
        self.assertTrue(wcli._silent_close)
        self.assertEqual(wcli.state, "listening")
        self.assertTrue(wcli.uploading)
        self.assertEqual(rem_q, 0)

        # 3) power_off() stops an active alarm ring before halting
        stopped_rings = []
        wcli.powering_off = False
        wcli.ring = {"items": [{"id": 1}]}

        async def _fake_stop_alarm():
            stopped_rings.append(True)
            wcli.ring = None

        async def _fake_end(reason):
            self.assertEqual(reason, 'power_off')
            self.assertIsNone(wcli.ring)
            wcli.hub.connected = False

        async def _fake_halt(*_a):
            return

        wcli.stop_alarm = _fake_stop_alarm
        wcli.end = _fake_end
        wcli._halt = _fake_halt
        asyncio.run(wcli.power_off())
        self.assertEqual(stopped_rings, [True])
        self.assertFalse(wcli.hub.connected)

    def test_02_volume_key_repeat_coalescing_bt_ducking_and_wake_verify(self):
        _ensure_client_importable()
        from thinksmart_client import config as cli_cfg
        from thinksmart_client import device as cli_dev
        from thinksmart_client import wake_verify

        # 1) Keys._read passes repeat=(value == 2) and falls back cleanly for 1-arg callbacks
        seen_steps = []

        async def _on_step_kw(delta, repeat=False):
            seen_steps.append((delta, repeat))

        keys_kw = cli_dev.Keys(on_step=_on_step_kw, on_mic=lambda _on: None)
        pkt_press = cli_dev.EVENT.pack(0, 0, cli_dev.EV_KEY, cli_dev.KEY_VOLUMEUP, 1)
        pkt_rep = cli_dev.EVENT.pack(0, 0, cli_dev.EV_KEY, cli_dev.KEY_VOLUMEUP, 2)

        async def _drive_keys():
            with mock.patch.object(os, "read", return_value=pkt_press + pkt_rep):
                keys_kw._read(99)
            await asyncio.sleep(0.02)
            plain_steps = []

            async def _on_step_1arg(delta):
                plain_steps.append(delta)

            keys_1 = cli_dev.Keys(on_step=_on_step_1arg, on_mic=lambda _on: None)
            with mock.patch.object(os, "read", return_value=pkt_press):
                keys_1._read(99)
            await asyncio.sleep(0.02)
            return plain_steps

        plain_res = asyncio.run(_drive_keys())
        self.assertEqual(seen_steps, [(cli_dev.VOLUME_STEP, False), (cli_dev.VOLUME_STEP, True)])
        self.assertEqual(plain_res, [cli_dev.VOLUME_STEP])

        # 2) wake_verify syllable-aligned strict matching on mixed Latin+CJK wake labels
        m = wake_verify.Matcher(["h ai x iǎo zh ì @Hi小智", "h a l ou x iǎo zh ì @Hello小智"])
        self.assertEqual(m.judge("Hello小智")[0], True)
        self.assertEqual(m.judge("Hi小智")[0], True)
        self.assertEqual(m.judge("Hello小美今天天气怎么样")[0], False)

        # 3) config.load() guards malformed wake_words & boolean wake_verify
        with tempfile.TemporaryDirectory() as td:
            cfg_p = pathlib.Path(td) / "config.json"
            cfg_p.write_text(json.dumps({
                "device_id": "aa:bb:cc:dd:ee:ff",
                "client_id": "cid-123",
                "wake_words": [],
                "wake_verify": True,
            }), encoding="utf-8")
            with mock.patch.object(cli_cfg, "PATH", cfg_p):
                loaded = cli_cfg.load()
            self.assertEqual(loaded["wake_words"], cli_cfg.DEFAULTS["wake_words"])
            self.assertEqual(loaded["wake_verify"], "hub")

        # 4) bt_helper persists desired_power
        bt_src = _resolve_file(
            "/opt/thinksmart/client/1.0.0-self/thinksmart_client/bt_helper.py",
            "xiaozhi-client/thinksmart_client/bt_helper.py",
        ).read_text(encoding="utf-8")
        self.assertIn("self.desired_power = bool(msg.get('on'))", bt_src)
        self.assertIn("if self.desired_power is not None:", bt_src)

    def test_03_alarms_clip_integrity_home_desktimer_bridge_and_snooze_coercion(self):
        _ensure_client_importable()
        from thinksmart_client import alarms, bridge, mcp

        with tempfile.TemporaryDirectory() as td:
            adir = pathlib.Path(td) / "alarms"
            al = alarms.Alarms(directory=adir, clock=lambda: 1700000000.0)
            r1 = al.create("reminder", label="喝水", say="该喝水啦", seconds=120)
            al.set_clip(r1["id"], b"RIFF\x24\x00\x00\x00WAVEfmt ")
            self.assertTrue(al.clip_path(r1).is_file())
            self.assertIs(al.get(r1["id"])["clip"], True)

            # Simulate backup restore where clips/<id>.wav is absent on disk -> load() resets clip to None
            al.clip_path(r1).unlink()
            al.load()
            self.assertIsNone(al.get(r1["id"])["clip"])

            # Simulate stale wav on disk when external restore overwrites id=1 with different say/label
            al.set_clip(r1["id"], b"RIFF\x24\x00\x00\x00WAVEfmt ")
            self.assertTrue(al.clip_path(r1).is_file())
            raw_doc = json.loads((adir / "alarms.json").read_text(encoding="utf-8"))
            raw_doc["items"][0]["label"] = "吃维生素"
            raw_doc["items"][0]["say"] = "记得吃维生素"
            raw_doc["items"][0]["created"] = 1700000050.0
            (adir / "alarms.json").write_text(json.dumps(raw_doc, ensure_ascii=False), encoding="utf-8")
            al.load()
            self.assertIsNone(al.get(r1["id"])["clip"])
            self.assertFalse(al.clip_path(r1).is_file())

        # Full local HTTP round-trip: Home DeskTimer unified with self.alarm.list & self.alarm.cancel(kind='timer')
        desk_state = {"timer": {"mode": "countdown", "phase": "running", "total": 300, "remaining": 245.0, "label": "煮鸡蛋"}}

        class _HomeMock(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_GET(self):
                raw = json.dumps({"ok": True, "timer": desk_state["timer"]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_POST(self):
                ln = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(ln).decode("utf-8"))
                if body.get("action") == "stop":
                    desk_state["timer"] = None
                raw = json.dumps({"ok": True, "timer": desk_state["timer"], "message": "已结束计时"}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        srv = HTTPServer(("127.0.0.1", 0), _HomeMock)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old_home_base = bridge._HOME_BASE
        bridge._HOME_BASE = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            snoozed_mins = []

            class _FakeClient:
                hub = types.SimpleNamespace(connected=True)

                def alarm_view(self):
                    return {"synced": True, "items": [], "missed": [], "ringing": None}

                async def delete_alarm(self, _id):
                    return None

                async def snooze_alarm(self, minutes):
                    snoozed_mins.append(minutes)
                    return [{"id": 3, "type": "闹钟", "label": "起床", "when": "07:10", "in": "5分钟后"}]

            fc = _FakeClient()

            async def _exercise_mcp():
                r_list = await mcp.handle({
                    "jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "self.alarm.list", "arguments": {"kind": "timer"}},
                }, client=fc)
                j_list = json.loads(r_list["result"]["content"][0]["text"])
                self.assertEqual(len(j_list["items"]), 1)
                self.assertEqual(j_list["items"][0]["label"], "煮鸡蛋")

                # Cancel timer WITHOUT id or all=true (natural LLM call for "取消倒计时")
                r_cancel = await mcp.handle({
                    "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": "self.alarm.cancel", "arguments": {"kind": "timer"}},
                }, client=fc)
                j_cancel = json.loads(r_cancel["result"]["content"][0]["text"])
                self.assertTrue(j_cancel["success"])
                self.assertEqual(j_cancel["cancelled"][0]["label"], "煮鸡蛋")
                self.assertIsNone(desk_state["timer"])

                # Cancel without kind/id/all still returns error as expected
                r_err = await mcp.handle({
                    "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "self.alarm.cancel", "arguments": {"all": "false"}},
                }, client=fc)
                self.assertTrue(r_err["result"]["isError"])

                # Snooze coerces float 5.0 and string "8" cleanly
                for raw_m in (5.0, "8"):
                    r_sn = await mcp.handle({
                        "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                        "params": {"name": "self.alarm.snooze", "arguments": {"minutes": raw_m}},
                    }, client=fc)
                    self.assertFalse(r_sn["result"]["isError"])

            asyncio.run(_exercise_mcp())
            self.assertEqual(snoozed_mins, [5, 8])
        finally:
            bridge._HOME_BASE = old_home_base
            srv.shutdown()
            srv.server_close()

    def test_04_idle_blanker_night_cold_boot_and_proximity_daemon(self):
        _ensure_client_importable()
        ib_path = _resolve_file("/usr/local/bin/idle-blanker.py", "kiosk/idle-blanker.py")
        ib = _load_mod("ts_r18_blanker", ib_path)

        with tempfile.TemporaryDirectory() as td:
            d = pathlib.Path(td)
            ib.HINT_PATH = d / "hint"
            ib.HINT_PATH.write_text(json.dumps({"brightness": 80, "idle": 300}), encoding="utf-8")
            ib.MODE_PATH = d / "mode"
            ib.MODE_PATH.write_text(json.dumps({"auto": False}), encoding="utf-8")
            ib.MIRROR_FLAG_PATH = d / "mirror"
            ib.INTERCOM_FLAG_PATH = d / "call"
            ib.USER_BRIGHTNESS_PATH = d / "ub"
            ib.USER_BRIGHTNESS_PATH.write_text("3459\n", encoding="utf-8")
            ib.NIGHT_VIEW_PATH = d / "night-view"
            ib.SUNRISE_PATH = d / "sunrise.json"
            ib.NIGHT_TEST = True
            ib.read_als = lambda: None

            class _StopLoop(Exception):
                pass

            writes = []
            bl = [4095]
            ticks = [0]
            mono = [100.0]
            night_wall = time.mktime((2026, 12, 2, 2, 15, 0, 0, 0, -1))  # 02:15 AM

            def _fake_drain(*_a):
                ticks[0] += 1
                mono[0] += 1.0
                if ticks[0] == 3:
                    # User explicitly moves brightness slider to 60%
                    ib.HINT_PATH.write_text(json.dumps({"brightness": 60, "idle": 300, "seq": 2}), encoding="utf-8")
                    os.utime(ib.HINT_PATH, (night_wall + 10, night_wall + 10))
                elif ticks[0] > 4:
                    raise _StopLoop()
                return False

            def _fake_set_bl(v):
                writes.append(v)
                bl[0] = v
                return True

            with mock.patch.object(ib, "open_input_devices", return_value=[]), \
                    mock.patch.object(ib, "drain", _fake_drain), \
                    mock.patch.object(ib, "get_brightness", side_effect=lambda: bl[0]), \
                    mock.patch.object(ib, "set_brightness", side_effect=_fake_set_bl), \
                    mock.patch.object(ib, "set_blank_render_paused"), \
                    mock.patch.object(ib.signal, "signal"), \
                    mock.patch.object(ib.time, "monotonic", side_effect=lambda: mono[0]), \
                    mock.patch.object(ib.time, "time", return_value=night_wall):
                try:
                    ib._run()
                except _StopLoop:
                    pass

            # Cold boot at 02:15 AM immediately clamps 4095 -> NIGHT_LEVEL (1400), ignores initial hint=80%,
            # and then obeys explicit user change to 60%!
            self.assertGreaterEqual(len(writes), 2)
            self.assertEqual(writes[0], ib.NIGHT_LEVEL)
            self.assertEqual(writes[-1], ib.manual_brightness(60))
            self.assertNotIn(ib.manual_brightness(80), writes)

        # Proximity daemon check: trigger_wake returns False during cooldown and True when waking
        px_path = _resolve_file("/usr/local/bin/vcnl4200-proximity-daemon.py", "system/bin/vcnl4200-proximity-daemon.py")
        px = _load_mod("ts_r18_prox", px_path)
        daemon = object.__new__(px.ProximitySensor)
        daemon._last_wake_time = time.monotonic()
        daemon._above_count = 3
        self.assertIs(daemon.trigger_wake(), False)

    def test_05_cross_module_tutor_asr_intercom_study_monitor_and_tooling(self):
        # 1) Hub /kiosk/asr supports up to 30s (960,000 bytes) for 25s Feynman recordings
        ah_src = (HUB_ROOT / "core/admin/admin_handler.py").read_text(encoding="utf-8")
        self.assertIn("KIOSK_ASR_MAX_BYTES = 16000 * 2 * 30", ah_src)

        # 2) Tutor streaming multimodal OCR populates subq_meta via split_multipart_subquestions
        tutor_src = _resolve_file("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py").read_text(encoding="utf-8")
        self.assertGreaterEqual(tutor_src.count("split_multipart_subquestions(sess['question'])"), 3)

        # 3) Intercom WebSocket background guard enforces WAN session revocation & 30-min call cap
        ic_src = _resolve_file("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py").read_text(encoding="utf-8")
        self.assertIn("guard_task = asyncio.create_task(_ws_guard())", ic_src)
        # 2026-12-10 Claude: since 7b49d9d the guard also covers LAN sessions, so the close text is "Session revoked"
        guard = ic_src[ic_src.index("async def _ws_guard():"):ic_src.index("guard_task = asyncio.create_task(_ws_guard())")]
        self.assertIn("not _wan_session_valid(request)", guard)
        self.assertIn('code=1008, message=b"Session revoked"', guard)
        self.assertIn("now_g - call_started_mono) > 1800.0", guard)

        # 4) Study live in-progress Pomodoro minutes + Bridge non-contradictory active Pomodoro summary
        study_src = _resolve_file("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py").read_text(encoding="utf-8")
        self.assertIn("today_elapsed_s = max(0.0, stop_at - max(st_wall, dt_today.timestamp()))", study_src)
        self.assertIn("'minutes': base['focus']['minutes'] + live_m", study_src)

        _ensure_client_importable()
        from thinksmart_client import bridge

        class _StudyMock(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_GET(self):
                if self.path.startswith("/api/study"):
                    doc = {
                        "enabled": False,
                        "focus": {"phase": "focus", "minutes": 25, "remaining": 420, "with_study": False},
                        "today": {"checks": 0, "present": 0, "reminders": {}, "focus": {"sessions": 0, "minutes": 0}},
                    }
                elif self.path.startswith("/api/parent/days"):
                    doc = {"interval": 60, "days": [{"date": "2026-12-01", "present_seconds": 0, "focused_seconds": 0, "focus_minutes": 0}]}
                else:
                    doc = {"ok": True, "summary": {"active_count": 0, "due_count": 0, "graduated_count": 0}, "mistakes": []}
                raw = json.dumps(doc).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        st_srv = HTTPServer(("127.0.0.1", 0), _StudyMock)
        threading.Thread(target=st_srv.serve_forever, daemon=True).start()
        old_bases = (bridge._STUDY_BASE, bridge._STUDY_PARENT_BASE, bridge._TUTOR_BASE)
        u_st = f"http://127.0.0.1:{st_srv.server_address[1]}"
        bridge._STUDY_BASE = bridge._STUDY_PARENT_BASE = bridge._TUTOR_BASE = u_st
        try:
            summary_txt = asyncio.run(bridge.dispatch_ecosystem_tool("self.study.summary", {"scope": "today"}))
            self.assertIn("番茄专注（还剩约 7 分钟）", summary_txt)
            self.assertIn("18 分钟", summary_txt)
            self.assertNotIn("今天暂时还没有记录到书桌专注时长", summary_txt)
        finally:
            bridge._STUDY_BASE, bridge._STUDY_PARENT_BASE, bridge._TUTOR_BASE = old_bases
            st_srv.shutdown()
            st_srv.server_close()

        # 5) Monitor frontend multi-year / one-time / JPY billing parity
        mon_html = _resolve_file("/usr/local/share/thinksmart-monitor/index.html", "monitor/web/index.html").read_text(encoding="utf-8")
        self.assertIn("biennially:0.5", mon_html)
        self.assertIn("triennially:1/3", mon_html)
        self.assertIn("/jpy|jp[¥￥]|日元|円/i", mon_html)

        # 6) Failover CLI .venv symlink re-exec & SSRF guard in main()
        fo_src = _resolve_file("/usr/local/sbin/thinksmart-set-failover-keys", "system/sbin/thinksmart-set-failover-keys").read_text(encoding="utf-8")
        self.assertIn("os.path.abspath(pref_py) != os.path.abspath(sys.executable)", fo_src)
        self.assertNotIn("os.path.realpath(pref_py) != os.path.realpath(sys.executable)", fo_src)

        # 7) Qualcomm q6asm DSP protection: WirePlumber disables alsa_card.comprC0 & thinksmart-mic never hits StartLimit
        mic_bin_src = _resolve_file("/usr/local/bin/thinksmart-mic", "system/bin/thinksmart-mic").read_text(encoding="utf-8")
        self.assertIn("pactl('set-card-profile', 'alsa_card.comprC0', 'off')", mic_bin_src)
        wp_etc_src = _resolve_file(
            "/etc/wireplumber/main.lua.d/99-cd18781y-alsa.lua",
            "configs/etc/wireplumber/main.lua.d/99-cd18781y-alsa.lua",
        ).read_text(encoding="utf-8")
        self.assertIn("alsa_card.comprC0", wp_etc_src)
        self.assertIn("alsa_input.comprC0.*", wp_etc_src)
        mic_unit_src = _resolve_file(
            "/home/ubuntu/.config/systemd/user/thinksmart-mic.service",
            "configs/systemd-user/thinksmart-mic.service",
        ).read_text(encoding="utf-8")
        self.assertIn("StartLimitIntervalSec=0", mic_unit_src)

        # 8) Repo-only sync tooling checks when running from repo checkout
        if IS_REPO and REPO_ROOT is not None:
            import re as _re
            smc_src = (REPO_ROOT / "tools/sync_mac_companion.py").read_text(encoding="utf-8")
            self.assertIn("STUDY_VISION_PORT", smc_src)
            self.assertEqual(_re.findall(r"vision_ports\s*=\s*\[(\d+)\]", smc_src), ["8084"])
            sd_src = (REPO_ROOT / "tools/sync_device.py").read_text(encoding="utf-8")
            self.assertIn("uxplay-mirroring-active", sd_src)


if __name__ == "__main__":
    unittest.main(verbosity=2)

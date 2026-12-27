"""Exercise the independent, registration-free Mac HD listener and the real pipe multiplexer."""
from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parents[1] / "system" / "bin"
OPTS = frozenset("-m -s -vc -fps -nohold -srgb -nofreeze -reset -taper -h265".split())


class Pipe:
    def __init__(self, test, pid):
        self.pid = pid
        read, write = os.pipe()
        self.stdout = os.fdopen(read, "rb")
        self.writer = os.fdopen(write, "wb", buffering=0)
        test.addCleanup(self.writer.close)
        test.addCleanup(self.stdout.close)

    def poll(self):
        return 0 if self.stdout.closed else None

    def send(self, text):
        self.writer.write(text.encode() + b"\n")


class MacHD(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("test_hd_receiver", BIN / "thinksmart-airplay.py")
        self.ap = ap = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "path", [str(BIN)] + sys.path):
            spec.loader.exec_module(ap)
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        ap.HARDWARE_CONF_PATH = Path(td.name) / "hardware"
        ap.COMPATIBLE_PATH = Path(td.name) / "compatible"
        ap.INTERCOM_FLAG_PATH = Path(td.name) / "call"
        ap.HARDWARE_CONF_PATH.write_text('{"model":"sd-x501f"}')
        ap.uxplay_supported_options = lambda _b: OPTS
        ap.get_airplay_name = lambda: "ThinkSmart M10"
        ap.get_deterministic_mac = lambda: "02:00:00:00:00:01"
        ap.log = ap.boost_process_priority = ap.pause_conflicting_media = lambda *_a, **_k: None

    def test_no_registration_or_client_filter_capability_required(self):
        ap = self.ap
        with mock.patch.object(ap, "_read_regular_file", wraps=ap._read_regular_file) as read:
            self.assertTrue(ap.mac_hd_supported())
            read.assert_called_once_with(ap.HARDWARE_CONF_PATH)
        for options in (None, *(OPTS - {flag} for flag in ("-m", "-fps", "-s"))):
            ap.uxplay_supported_options = lambda _, opts=options: opts
            self.assertFalse(ap.mac_hd_supported())

    def test_stock_m8_and_explicit_profiles_fail_closed(self):
        ap = self.ap
        ap.HARDWARE_CONF_PATH.unlink()
        self.assertFalse(ap.mac_hd_supported())
        ap.COMPATIBLE_PATH.write_bytes(b"lenovo,cd-18781y-other\0qcom,msm8953\0")
        self.assertFalse(ap.mac_hd_supported())
        ap.COMPATIBLE_PATH.write_bytes(b"lenovo,cd-18781y\0qcom,apq8053\0qcom,msm8953\0")
        self.assertTrue(ap.mac_hd_supported())
        for text in ('{}', '[]', 'not json', '{"model":"other"}'):
            ap.HARDWARE_CONF_PATH.write_text(text)
            self.assertFalse(ap.mac_hd_supported())
        ap.HARDWARE_CONF_PATH.unlink()
        ap.HARDWARE_CONF_PATH.symlink_to(ap.COMPATIBLE_PATH)
        self.assertFalse(ap.mac_hd_supported())

    def test_open_wide_receiver_on_each_panel(self):
        ap = self.ap
        for model, name in (("cd-18781y", "ThinkSmart M8"), ("sd-x501f", "ThinkSmart M10"),
                            ("sd-x501f", "ThinkSmart M10-2")):
            ap.get_airplay_name = lambda: name
            ap.HARDWARE_CONF_PATH.write_text('{"model":"' + model + '"}')
            self.assertTrue(ap.mac_hd_supported())
            phone = ap.build_cmd()
            hd = ap.build_cmd(mac_hd=True)
            self.assertEqual(hd[hd.index("-n")+1], name + " Mac HD")
            self.assertEqual(hd[hd.index("-s")+1], "1280x800@60")
            self.assertEqual(hd[hd.index("-fps")+1], "60")
            self.assertFalse({"-allow", "-restrict", "-block", "-reg", "-pin"}.intersection(hd))
            self.assertEqual(hd[hd.index("-m")+1], "82:00:00:00:00:01")
            self.assertEqual(phone[phone.index("-s")+1], "1280x1280@60")
            self.assertEqual(phone[phone.index("-n")+1], name)
            self.assertFalse({"-allow", "-restrict"}.intersection(phone))
            self.assertEqual(ap.build_cmd(), phone)

    def test_profiles_are_independent(self):
        ap = self.ap
        def opt(cmd, name):
            return cmd[cmd.index(name)+1]
        phone = ap.build_cmd()
        hd = ap.build_cmd(mac_hd=True)
        self.assertEqual([opt(phone, x) for x in ("-n", "-s", "-fps")],
                         ["ThinkSmart M10", "1280x1280@60", "30"])
        self.assertEqual([opt(hd, x) for x in ("-n", "-s", "-fps")],
                         ["ThinkSmart M10 Mac HD", "1280x800@60", "60"])
        self.assertNotEqual(opt(phone, "-m"), opt(hd, "-m"))
        self.assertEqual(opt(hd, "-m"), opt(ap.build_cmd(mac_hd=True), "-m"))
        self.assertNotIn("-restrict", hd)
        self.assertNotIn("-nohold", hd)
        self.assertNotIn("-allow", phone)
        self.assertIn("-nohold", phone)
        self.assertIn("-h265", ap.build_cmd(h265=True))
        self.assertIn("max-size-buffers=6", opt(hd, "-vc"))
        self.assertNotIn("leaky", opt(hd, "-vc"))
        self.assertNotIn("leaky", opt(phone, "-vc"))
        self.assertIn("format=BGRx,colorimetry=sRGB", opt(hd, "-vc"))
        self.assertNotIn("videoconvert", opt(phone, "-vc"))
        self.assertIn("fullscreen=true", opt(phone, "-vs"))
        self.assertNotIn("fullscreen=true", opt(hd, "-vs"))
        self.assertEqual(opt(ap.build_cmd(for_mac=True), "-fps"), "30")
        self.assertEqual(phone, ap.build_cmd())

    def test_parallel_decode_and_timing_are_exclusive_to_mac_hd(self):
        def pipeline(cmd):
            return tuple(cmd[cmd.index(k) + 1] for k in ("-vp", "-vd", "-vs", "-vsync"))

        build = self.ap.build_cmd
        for mac in (False, True):
            for h265 in (False, True):
                parser, decoder, sink, sync = pipeline(build(h265, mac))
                self.assertEqual(parser, "h264parse config-interval=-1")
                self.assertIn("thread-type=" + ("frame" if h265 else "slice") + " max-threads=4", decoder)
                self.assertIn("ts-offset=40000000 ", sink)
                self.assertEqual(sync, "40")

        hd = build(h265=True, mac_hd=True)
        parser, decoder, sink, sync = pipeline(hd)
        self.assertNotIn("-h265", hd)
        self.assertIn("avdec_h264 thread-type=frame max-threads=2", decoder)
        self.assertIn("qos=false", decoder)
        self.assertIn("caps=video/x-h264,framerate=60/1", parser)
        self.assertNotIn("videorate", " ".join(hd))
        self.assertEqual(sync, "40")
        fps = int(hd[hd.index("-fps") + 1])
        offset = int(sink.split("ts-offset=")[1].split()[0])
        self.assertEqual(offset + 2 * 1_000_000_000 // fps, 40_000_000)

    def test_disabled_does_not_launch_or_change_output(self):
        ap = self.ap
        primary = mock.Mock(stdout=["one\n", "two\n"])
        with mock.patch.object(ap.subprocess, "Popen", side_effect=AssertionError):
            self.assertEqual(list(ap.receiver_lines(primary, {}, False, None, None, None)), primary.stdout)

    def test_intercom_and_phone_suppress_second_listener(self):
        ap = self.ap
        primary = Pipe(self, 1)
        with mock.patch.object(ap.subprocess, "Popen", side_effect=AssertionError):
            for busy in (True, False):
                if not busy:
                    ap.INTERCOM_FLAG_PATH.touch()
                primary.send("phone")
                lines = ap.receiver_lines(primary, {}, True, lambda: busy, None, None)
                self.assertEqual(next(lines), "phone")
                lines.close()

    def exercise(self, *, takeover=None, hangup=False, error=False, audio=False, crash=False,
                 disconnect="raop_rtp_mirror tcp socket was closed"):
        ap = self.ap
        primary = Pipe(self, 1)
        hd = Pipe(self, 2)
        events = []
        ap.stop_proc = lambda p: p.stdout.close()
        ap.set_audio_active = lambda active: events.append(("audio", active))
        def start(pid):
            events.append(("video", pid))
            if takeover:
                primary.send(takeover)
            elif hangup:
                primary.writer.close()
        def end():
            events.append(("video", 0))
            if not (hangup or takeover):
                primary.send("phone still listening")
        if error:
            primary.send("ordinary")
        else:
            if audio:
                hd.send("raop_rtp starting audio")
            hd.send("raop_rtp_mirror starting mirroring")
            hd.send("Begin streaming to GStreamer video pipeline")
            if crash:
                hd.writer.close()
            elif not (takeover or hangup):
                hd.send(disconnect)
        timeout = threading.Timer(3.0, primary.writer.close)
        timeout.start()
        self.addCleanup(timeout.cancel)
        with mock.patch.object(ap.subprocess, "Popen", return_value=hd,
                               side_effect=OSError("failed") if error else None) as spawn:
            stream = ap.receiver_lines(primary, {}, True, lambda: False, start, end)
            try:
                line = next(stream, None)
            finally:
                stream.close()
        self.assertEqual(spawn.call_args.args[0], ap.build_cmd(mac_hd=True))
        self.assertFalse(primary.stdout.closed)
        if not error:
            self.assertTrue(hd.stdout.closed)
        return line, events

    def test_hd_disconnect_releases_only_hd(self):
        self.assertEqual(self.exercise(audio=True), ("phone still listening", [
            ("audio", True), ("video", 2), ("audio", False), ("video", 0)]))

    def test_hd_session_ends_restore_desktop_once_and_keep_phone_ready(self):
        for message in ("End streaming to GStreamer video pipeline",
                        "*** ERROR lost connection with client (network problem?)",
                        "Open connections: 0", "Resetting", "ntp timeout"):
            with self.subTest(message=message):
                self.assertEqual(self.exercise(audio=True, disconnect=message),
                                 ("phone still listening", [
                                     ("audio", True), ("video", 2), ("audio", False), ("video", 0)]))

    def test_phone_can_take_over_without_restarting(self):
        for message in ("raop_rtp_mirror starting mirroring", "raop_rtp starting audio"):
            with self.subTest(message=message):
                self.assertEqual(self.exercise(takeover=message, audio=True), (message, [
                    ("audio", True), ("video", 2), ("audio", False), ("video", 0)]))

    def test_primary_shutdown_cleans_hd(self):
        self.assertEqual(self.exercise(hangup=True), (None, [("video", 2), ("video", 0)]))

    def test_hd_failure_keeps_normal_listener(self):
        self.assertEqual(self.exercise(error=True), ("ordinary", []))
        self.assertEqual(self.exercise(crash=True), (
            "phone still listening", [("video", 2), ("video", 0)]))

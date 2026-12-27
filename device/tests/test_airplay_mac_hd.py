"""Mac HD is a local, optional second receiver. Exercise the real pipe multiplexer."""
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
SENDER = "42:01:02:03:04:05"
OPTS = frozenset("-m -s -allow -restrict -vc -fps -nohold -srgb -nofreeze -reset -taper -h265".split())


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
        ap.MAC_HD_PATH = Path(td.name) / "sender"
        ap.HARDWARE_CONF_PATH = Path(td.name) / "hardware"
        ap.INTERCOM_FLAG_PATH = Path(td.name) / "call"
        ap.HARDWARE_CONF_PATH.write_text('{"model":"sd-x501f"}')
        ap.uxplay_supported_options = lambda _b: OPTS
        ap.get_airplay_name = lambda: "ThinkSmart M10"
        ap.get_deterministic_mac = lambda: "02:00:00:00:00:01"
        ap.log = ap.boost_process_priority = ap.pause_conflicting_media = lambda *_a, **_k: None

    def test_only_configured_m10_and_supported_receiver(self):
        ap = self.ap
        self.assertEqual(ap.mac_hd_sender(), "")
        for text in ("*", "on", SENDER + " -p 123", SENDER + "\n" + SENDER, "x"*80):
            ap.MAC_HD_PATH.write_text(text)
            self.assertEqual(ap.mac_hd_sender(), "")
        ap.MAC_HD_PATH.write_text(SENDER + "\n")
        self.assertEqual(ap.mac_hd_sender(), SENDER)
        for options in (None, OPTS - {"-restrict"}, OPTS - {"-allow"}):
            ap.uxplay_supported_options = lambda _, opts=options: opts
            self.assertEqual(ap.mac_hd_sender(), "")
        ap.uxplay_supported_options = lambda _: OPTS
        ap.HARDWARE_CONF_PATH.write_text('{"model":"cd-18781y"}')
        self.assertEqual(ap.mac_hd_sender(), "")
        ap.HARDWARE_CONF_PATH.write_text('{"model":"sd-x501f"}')
        ap.MAC_HD_PATH.unlink()
        ap.MAC_HD_PATH.symlink_to(ap.HARDWARE_CONF_PATH)
        self.assertEqual(ap.mac_hd_sender(), "")

    def test_profiles_are_independent(self):
        ap = self.ap
        def opt(cmd, name):
            return cmd[cmd.index(name)+1]
        phone = ap.build_cmd()
        hd = ap.build_cmd(hd_sender=SENDER)
        self.assertEqual([opt(phone, x) for x in ("-n", "-s", "-fps")],
                         ["ThinkSmart M10", "1280x1280@60", "30"])
        self.assertEqual([opt(hd, x) for x in ("-n", "-s", "-fps", "-allow")],
                         ["ThinkSmart M10 Mac HD", "1280x800@60", "60", SENDER])
        self.assertNotEqual(opt(phone, "-m"), opt(hd, "-m"))
        self.assertEqual(opt(hd, "-m"), opt(ap.build_cmd(hd_sender=SENDER), "-m"))
        self.assertIn("-restrict", hd)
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

        hd = build(h265=True, hd_sender=SENDER)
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
            self.assertEqual(list(ap.receiver_lines(primary, {}, "", None, None, None)), primary.stdout)

    def test_intercom_and_phone_suppress_second_listener(self):
        ap = self.ap
        primary = Pipe(self, 1)
        with mock.patch.object(ap.subprocess, "Popen", side_effect=AssertionError):
            for busy in (True, False):
                if not busy:
                    ap.INTERCOM_FLAG_PATH.touch()
                primary.send("phone")
                lines = ap.receiver_lines(primary, {}, SENDER, lambda: busy, None, None)
                self.assertEqual(next(lines), "phone")
                lines.close()

    def exercise(self, *, takeover=False, hangup=False, error=False, audio=False, crash=False):
        ap = self.ap
        primary = Pipe(self, 1)
        hd = Pipe(self, 2)
        events = []
        ap.stop_proc = lambda p: p.stdout.close()
        ap.set_audio_active = lambda active: events.append(("audio", active))
        def start(pid):
            events.append(("video", pid))
            if takeover:
                primary.send("raop_rtp_mirror starting mirroring")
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
                hd.send("raop_rtp_mirror tcp socket was closed")
        timeout = threading.Timer(3.0, primary.writer.close)
        timeout.start()
        self.addCleanup(timeout.cancel)
        with mock.patch.object(ap.subprocess, "Popen", return_value=hd,
                               side_effect=OSError("failed") if error else None):
            stream = ap.receiver_lines(primary, {}, SENDER, lambda: False, start, end)
            try:
                line = next(stream, None)
            finally:
                stream.close()
        self.assertFalse(primary.stdout.closed)
        if not error:
            self.assertTrue(hd.stdout.closed)
        return line, events

    def test_hd_disconnect_releases_only_hd(self):
        self.assertEqual(self.exercise(audio=True), ("phone still listening", [
            ("audio", True), ("video", 2), ("audio", False), ("video", 0)]))

    def test_phone_can_take_over_without_restarting(self):
        self.assertEqual(self.exercise(takeover=True), (
            "raop_rtp_mirror starting mirroring", [("video", 2), ("video", 0)]))

    def test_primary_shutdown_cleans_hd(self):
        self.assertEqual(self.exercise(hangup=True), (None, [("video", 2), ("video", 0)]))

    def test_hd_failure_keeps_normal_listener(self):
        self.assertEqual(self.exercise(error=True), ("ordinary", []))
        self.assertEqual(self.exercise(crash=True), (
            "phone still listening", [("video", 2), ("video", 0)]))

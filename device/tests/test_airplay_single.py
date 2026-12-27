"""Single-entry negotiation, fallback and update invariants on M8 and M10."""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import os
import platform
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

DEV = Path(__file__).resolve().parents[1]
BIN = DEV / "system/bin"
PREBUILT = DEV / "prebuilt/arm64"
OPTS = frozenset("-m -s -vc -fps -nohold -srgb -nofreeze -reset -taper -h265".split())


def load_module(path):
    loader = importlib.machinery.SourceFileLoader("view_test_" + path.stem, str(path))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(sys, "path", [str(BIN), str(DEV.parent)] + sys.path):
        spec.loader.exec_module(module)
    return module


def value(command, option):
    return command[command.index(option) + 1]


@unittest.skipUnless((PREBUILT / "uxplay").is_file(), "requires the source checkout")
class SingleReceiver(unittest.TestCase):
    def setUp(self):
        self.ap = ap = load_module(BIN / "thinksmart-airplay.py")
        ap.uxplay_supported_options = lambda _: OPTS
        ap.get_deterministic_mac = lambda: "02:00:00:00:00:01"
        ap.mac_hd_hardware = lambda: True
        ap.log = lambda *_: None

    def test_one_unrestricted_name_and_unchanged_mobile_chain(self):
        ap = self.ap
        for title in ("ThinkSmart M8", "ThinkSmart M10", "ThinkSmart M10-2"):
            ap.get_airplay_name = lambda: title
            for hevc, auto in ((False, False), (False, True), (True, False), (True, True)):
                with self.subTest(title=title, hevc=hevc, auto=auto):
                    phone = ap.build_cmd(hevc)
                    saved = phone.copy()
                    cmd = ap.single_cmd(phone, auto)
                    self.assertEqual(phone, saved)
                    self.assertEqual(cmd[0], ap.UXPLAY_BIN)
                    self.assertEqual(value(cmd, "-n"), title)
                    self.assertEqual(cmd.count("-h265"), int(hevc or auto))
                    self.assertIn("-nohold", cmd)
                    self.assertFalse({"-restrict", "-allow", "-block"}.intersection(cmd))
                    for key in ("-m", "-n", "-s", "-fps", "-as", "-vsync", "-vs", "-reset"):
                        self.assertEqual(value(cmd, key), value(phone, key))
                    # Desktop timing is applied after negotiation. Neither an
                    # initial mobile session nor the fallback may inherit it.
                    self.assertEqual(value(cmd, "-fps"), "30")
                    self.assertEqual(value(cmd, "-vsync"), "40")
                    # Audio buffering must never be forced on the shared
                    # command line. The active mirror decides per stream.
                    self.assertEqual(value(cmd, "-as"), "pulsesink")
                    self.assertIn("ts-offset=40000000", value(cmd, "-vs").split())
                    self.assertNotIn("videorate", " ".join(cmd))
                    self.assertIn("fullscreen=true", value(cmd, "-vs"))
                    self.assertEqual(value(cmd, "-vp"), value(phone, "-vp") + " name=ts_parser")
                    self.assertEqual(value(cmd, "-vd"), value(phone, "-vd") + " name=ts_decoder")
                    self.assertEqual(value(cmd, "-vc"), value(phone, "-vc").replace("name=autocrop", "name=ts_crop"))
                    self.assertIn("pixel-aspect-ratio=1/1", value(cmd, "-vc"))

    @unittest.skipUnless(sys.platform == "linux" and platform.machine() == "aarch64",
                         "native View GStreamer test")
    def test_mac_audio_never_carries_over_to_phone_or_audio_only(self):
        profile = PREBUILT / Path(self.ap.SINGLE_PROFILE).name
        self.assertEqual(hashlib.sha256(profile.read_bytes()).hexdigest(), self.ap.SINGLE_PROFILE_SHA256)
        preload = f"{profile}:libplist-2.0.so.4:libgstreamer-1.0.so.0"
        result = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).with_name("airplay_audio_probe.py"))],
            env={**os.environ, "LD_PRELOAD": preload, "GST_DEBUG": "1"},
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("CRITICAL", result.stderr)
        self.assertIn("IPAD_FRAMING_OK", result.stdout)
        self.assertIn("IPAD_AUDIO_OFFSET_OK", result.stdout)
        self.assertIn("MIRROR_HANDOFF_OK", result.stdout)
        self.assertIn("AUDIO_ISOLATION_OK", result.stdout)

    def test_only_normal_disconnect_is_eligible_for_fast_restart(self):
        for line in ("raop_rtp_mirror tcp socket was closed by client (recv returned 0)",
                     "raop_rtp_mirror tcp socket is closed by client"):
            self.assertTrue(self.ap._mirror_end(line))
            self.assertTrue(self.ap._peer_closed_video(line))
        for line in ("ntp timeout", "Error communicating with wayland", "Open connections: 0",
                     "raop_rtp_mirror tcp socket was closed by server", "Resetting"):
            self.assertTrue(self.ap._mirror_end(line))
            self.assertFalse(self.ap._peer_closed_video(line))
        self.assertFalse(self.ap._mirror_end("End streaming to GStreamer audio pipeline"))

    def test_runtime_accepts_only_matching_receiver_rotation_and_profile(self):
        ap = self.ap
        ap.SINGLE_PROFILE = str(PREBUILT / Path(ap.SINGLE_PROFILE).name)
        ap.UXPLAY_BIN = str(PREBUILT / "uxplay")
        ap.AUTOROTATE_SO = str(PREBUILT / "libuxplay_autorotate.so")
        info = SimpleNamespace(st_mode=stat.S_IFREG | 0o755, st_uid=0, st_size=Path(ap.SINGLE_PROFILE).stat().st_size)
        with mock.patch.object(Path, "lstat", return_value=info):
            self.assertTrue(ap.single_supported())
            for key in ("SINGLE_PROFILE", "UXPLAY_BIN", "AUTOROTATE_SO"):
                with mock.patch.object(ap, key, str(__file__)):
                    self.assertFalse(ap.single_supported())
            info.st_mode |= 0o002
            self.assertFalse(ap.single_supported())
        with mock.patch.object(ap, "mac_hd_hardware", return_value=False):
            self.assertFalse(ap.single_supported())


@unittest.skipUnless((DEV.parent / "tools/sync_device.py").is_file(), "requires the source checkout")
class SingleUpdate(unittest.TestCase):
    def setUp(self):
        self.ota = load_module(BIN / "thinksmart_ota.py")
        self.sync = load_module(DEV.parent / "tools/sync_device.py")
        self.ap = load_module(BIN / "thinksmart-airplay.py")
        self.script = "/usr/local/bin/thinksmart-airplay.py"
        self.lib = self.ap.SINGLE_PROFILE
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_ota_and_system_only_sync_ship_the_same_pair(self):
        for model in ("cd-18781y", "sd-x501f"):
            ota = self.ota.collect_device_manifest(DEV, str(self.root), hardware_model=model)
            sync = self.sync.collect_module_files(["system"], hardware_model=model)
            for items in (ota, sync):
                index = {i["remote_path"]: i for i in items}
                for name in (self.script, self.lib):
                    entry = index[name]
                    self.assertEqual((entry["module"], entry["owner"], entry["mode"]), ("system", "root", 0o755))
                self.assertEqual(index[self.lib]["sha256"], self.ap.SINGLE_PROFILE_SHA256)
                self.ota.check_airplay_bundle(items, str(self.root))

    def test_incomplete_or_altered_update_fails_before_install(self):
        index = {i["remote_path"]: i for i in self.sync.collect_module_files(["system"])}
        script, lib = index[self.script], index[self.lib]
        verify = self.ota.check_airplay_bundle
        verify([], str(self.root))
        forged = self.root / "modified"
        forged.write_bytes(Path(lib["local_path"]).read_bytes() + b"extra")
        link = self.root / "link"
        link.symlink_to(lib["local_path"])
        for bundle in ([script], [lib], [script, dict(lib, owner="ubuntu")],
                       [script, dict(lib, mode=0o777)], [script, dict(lib, sha256="0" * 64)],
                       [script, dict(lib, local_path=forged)], [script, dict(lib, local_path=link)],
                       [dict(script, sha256="0" * 64), lib]):
            with self.assertRaises(RuntimeError):
                verify(bundle, str(self.root))

    def test_old_release_only_blocked_after_migration(self):
        current = self.root / self.script.lstrip("/")
        legacy = self.root / "legacy"
        legacy.write_bytes(b"# Previous release\n")
        item = dict(remote_path=self.script, local_path=legacy, owner="root", mode=0o755,
                    sha256=hashlib.sha256(legacy.read_bytes()).hexdigest())
        self.ota.check_airplay_bundle([item], str(self.root))
        current.parent.mkdir(parents=True)
        current.write_bytes((BIN / "thinksmart-airplay.py").read_bytes())
        with self.assertRaisesRegex(RuntimeError, "覆盖单入口"):
            self.ota.check_airplay_bundle([item], str(self.root))
        self.ota.check_airplay_bundle([dict(remote_path="/other")], str(self.root))

    def test_failed_health_check_restores_original_script_and_removes_new_library(self):
        ctl = load_module(DEV / "system/sbin/thinksmart-ota-ctl")
        release = self.root / "device"
        script = release / "system/bin/thinksmart-airplay.py"
        library = release / "prebuilt/arm64" / Path(self.lib).name
        script.parent.mkdir(parents=True)
        library.parent.mkdir(parents=True)
        script.write_bytes((BIN / script.name).read_bytes())
        library.write_bytes((PREBUILT / library.name).read_bytes())
        for model in ("cd-18781y", "sd-x501f"):
            with self.subTest(model=model):
                root = self.root / model
                live = root / self.script.lstrip("/")
                live_lib = root / self.lib.lstrip("/")
                live.parent.mkdir(parents=True)
                live.write_bytes(b"# Original receiver\n")
                live.chmod(0o755)
                identity = root / "etc/thinksmart-hardware.json"
                identity.parent.mkdir(parents=True)
                identity.write_text('{"model":"' + model + '"}', encoding="utf-8")
                env = {
                    "TS_OTA_ROOT": str(root),
                    "THINKSMART_OTA_STATE_DIR": str(root / "state"),
                    "THINKSMART_OTA_BACKUPS_DIR": str(root / "backups"),
                    "TS_OTA_NO_SYSTEMD": "1",
                    "TS_OTA_SKIP_HEALTH": "1",
                }

                def failed_check(*_):
                    self.assertEqual(live.read_bytes(), script.read_bytes())
                    self.assertEqual(live_lib.read_bytes(), library.read_bytes())
                    return False, "test health failure"

                with mock.patch.dict(os.environ, env), mock.patch.object(
                    ctl, "_post_update_health_check", side_effect=failed_check
                ):
                    result = ctl.apply_from_dev_dir(release, {"version": "v1.2.3"}, str(root))
                    self.assertIn("test health failure", result.get("last_error", ""))
                    self.assertTrue(result.get("rolled_back"), result)
                    self.assertFalse(ctl._pending_path().exists())
                self.assertEqual(live.read_bytes(), b"# Original receiver\n")
                self.assertFalse(live_lib.exists())
                self.assertIn(model, identity.read_text(encoding="utf-8"))

    def test_library_change_restarts_only_idle_airplay(self):
        ctl = load_module(DEV / "system/sbin/thinksmart-ota-ctl")
        unit = "thinksmart-airplay.service"
        active = ("uxplay-mirroring-active", "uxplay-audio-active")
        for busy, flag in ((True, ""), (False, active[0]), (False, active[1]), (False, "")):
            with self.subTest(call=busy, flag=flag), mock.patch.object(
                ctl, "_run_user_systemctl", return_value=(0, "active", "")
            ) as systemctl, mock.patch.object(
                ctl.os.path, "exists", side_effect=lambda name: bool(flag) and str(name).endswith(flag)
            ):
                ctl._restart_aux([self.lib], busy)
                if busy or flag:
                    systemctl.assert_not_called()
                else:
                    self.assertEqual([call.args[0] for call in systemctl.call_args_list],
                                     [["is-active", unit], ["restart", unit]])

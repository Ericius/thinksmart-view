"""Private display profiles stay local. Exercise both directions without touching hardware."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

DEVICE = Path(__file__).resolve().parents[1]
REPO = (DEVICE / 'kiosk/thinksmart_display.py').is_file()
for folder in ((DEVICE / 'kiosk', DEVICE / 'system/bin') if REPO else (Path('/usr/local/bin'),)):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
import thinksmart_display as display
import thinksmart_ota as ota


def module(rel):
    path = DEVICE / rel if REPO else Path('/usr/local/bin') / Path(rel).name
    spec = importlib.util.spec_from_file_location('profile_test_' + path.stem.replace('-', '_'), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def example(midpoint):
    return display.PanelCalibration(midpoint, [[0, 0], [0.2, 0.25], [10, 9]])


class BacklightTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.hint = self.tmp / 'thinksmart-screen.json'
        self.mode = self.tmp / 'display.json'
        self.light = self.tmp / 'thinksmart-als.json'
        self.raw = self.tmp / 'brightness'
        self.phase = self.tmp / 'thinksmart-screen-phase.json'
        self.screen = display.DisplayControl(self.mode, self.hint, self.light, self.raw)

    def test_physical_round_trip_and_legacy(self):
        for center in (None, 1940, 3420):
            with mock.patch.object(display, 'PANEL_CALIBRATION', example(center) if center else None):
                vals = [display.panel_backlight(n) for n in range(101)]
                self.assertEqual((vals[0], vals[50], vals[100]), (1400, center or 2748, 4095))
                self.assertTrue(all(a < b for a, b in zip(vals, vals[1:])))
                self.assertEqual([display.panel_percent(v) for v in vals], list(range(101)))
                if not center:
                    self.assertEqual(vals, [1400 + round(2695 * i / 100) for i in range(101)])
                    self.assertTrue(all(display.panel_percent(x) == round((x - 1400)*100/2695)
                                        for x in range(1400, 4096)))

    def test_profile_is_opt_in_and_device_bound(self):
        config = self.tmp / 'calibration.json'
        hardware = self.tmp / 'model'
        serial = self.tmp / 'machine-id'
        serial.write_text('b'*32 + '\n')
        hardware.write_text('{"model":"sd-x501f"}')
        settings = dict(version=1, machine_sha256=hashlib.sha256(b'b'*32).hexdigest(),
                        midpoint=2100, sensor=[[0,0], [2,2.5]])
        load = lambda: display.load_panel_calibration(config, hardware, serial)
        self.assertIsNone(load())
        config.write_text(json.dumps(settings))
        config.chmod(0o644)
        with mock.patch.object(Path, 'lstat', return_value=mock.Mock(st_mode=0o100644, st_uid=0)):
            self.assertEqual(load().middle, 2100)
            for bad in ({'midpoint': True}, {'midpoint': 4095}, {'version': False},
                        {'sensor': [[1,0],[2,3]]}, {'sensor': [[0,0],[2,2],[3,1]]},
                        {'sensor': [[0,0],[1,float('nan')]]}, {'sensor': [[0,0],[0,2]]}):
                config.write_text(json.dumps({**settings, **bad}))
                self.assertIsNone(load())
            config.write_text(json.dumps(settings))
            hardware.write_text('{"model":"cd-18781y"}')
            self.assertIsNone(load())
            hardware.write_text('{"model":"sd-x501f"}')
            serial.write_text('c'*32)
            self.assertIsNone(load())
            config.write_text('not json')
            self.assertIsNone(load())
        config.chmod(0o666)
        self.assertIsNone(load())

    def test_boot_guard_uses_saved_level_and_individual_curve(self):
        config = self.tmp / 'config.json'
        backlight = self.tmp / 'backlights/backlight/brightness'
        backlight.parent.mkdir(parents=True)
        backlight.write_text('2800')
        with (mock.patch.object(display, 'CLIENT_CONFIG_PATH', config),
              mock.patch.object(display, 'BACKLIGHT_PATH', backlight),
              mock.patch.object(display, 'MODE_PATH', self.mode)):
            for mid in (None, 1940, 3420):
                with mock.patch.object(display, 'PANEL_CALIBRATION', example(mid) if mid else None):
                    for level in (0, 17, 50, 76, 100):
                        config.write_text(json.dumps({'brightness': level}))
                        display.initialize_backlight()
                        self.assertEqual(int(backlight.read_text()), display.panel_backlight(level))
                        self.assertEqual(display.hint_brightness({}), level if mid else None)
                    config.write_text('{"brightness":50}')
                    self.mode.write_text('{"auto":true,"anchor":50}')
                    display.initialize_backlight()
                    self.assertEqual(int(backlight.read_text()), 1600)
                    self.mode.write_text('{"auto":true,"anchor":20}')
                    display.initialize_backlight()
                    self.assertEqual(int(backlight.read_text()), display.panel_backlight(50))
                    self.mode.unlink()
            for bad in ('', 'null', 'true', '-1', '101', '"44"', 'NaN'):
                config.write_text('{"brightness":' + bad + '}')
                backlight.write_text('2534')
                display.initialize_backlight()
                self.assertEqual(int(backlight.read_text()), 2534)
            backlight.write_text('0')
            display.initialize_backlight()
            self.assertEqual(int(backlight.read_text()), 2000)
        if REPO:
            unit = (DEVICE / 'configs/systemd-system/display-guard.service').read_text()
            self.assertIn('initialize_backlight()', unit)
            self.assertIn('Before=amber-display-fix.service', unit)

    def test_wake_before_client_starts_and_later_hint_wins(self):
        config = self.tmp / 'config.json'
        config.write_text('{"brightness":37}')
        with (mock.patch.object(display, 'CLIENT_CONFIG_PATH', config),
              mock.patch.object(display, 'PANEL_CALIBRATION', example(3400))):
            for file, attr in [('screen-wake-daemon.py','ALS_PATH'), ('vcnl4200-proximity-daemon.py','ALS_RESULT')]:
                m = module('system/bin/' + file)
                m.HINT_PATH, m.MODE_PATH = self.hint, self.mode
                setattr(m, attr, self.light)
                m.should_wake_night_low = lambda _: False
                self.hint.unlink(missing_ok=True)
                self.assertEqual(m.read_wake_brightness(501), display.panel_backlight(37))
                self.hint.write_text('{"brightness":0}')
                self.assertEqual(m.read_wake_brightness(501), 1400)
                self.hint.write_text('{"brightness":65}')
                self.assertEqual(m.read_wake_brightness(501), display.panel_backlight(65))
                m.should_wake_night_low = lambda _: True
                self.assertEqual(m.read_wake_brightness(501), 1400)

    def test_saved_level_saver_auto_freeze_and_power_off(self):
        with mock.patch.object(display, 'PANEL_CALIBRATION', example(2000)):
            self.hint.write_text('{"brightness":31}')
            self.raw.write_text('2000')
            self.assertEqual(self.screen.snapshot()['level'], 50)
            self.raw.write_text('1400')
            self.phase.write_text('{"phase":"saver","fixed_min":true}')
            self.assertEqual(self.screen.snapshot()['level'], 31)
            self.mode.write_text('{"auto":true,"anchor":31}')
            (self.tmp / 'user_brightness').write_text('2000')
            self.assertEqual(self.screen.snapshot()['level'], 50)
            self.raw.write_text('0')
            self.assertFalse(self.screen.snapshot()['screen_on'])
            self.assertEqual(self.screen.snapshot()['level'], 31)

    def test_two_wake_paths_match_manual_auto_and_night(self):
        idle = module('kiosk/idle-blanker.py')
        self.hint.write_text('{"brightness":50}')
        self.light.write_text('{"lux":2.2,"at":500}')
        for file, attr in [('screen-wake-daemon.py','ALS_PATH'), ('vcnl4200-proximity-daemon.py','ALS_RESULT')]:
            m = module('system/bin/' + file)
            m.HINT_PATH, m.MODE_PATH = self.hint, self.mode
            setattr(m, attr, self.light)
            m.USER_BRIGHTNESS_PATH = self.tmp / 'user_brightness'
            m.USER_BRIGHTNESS_PATH.write_text('2256')
            for mid in (2100, 3400):
                with mock.patch.object(display, 'PANEL_CALIBRATION', example(mid)):
                    m.should_wake_night_low = lambda _: False
                    self.mode.write_text('{"auto":false}')
                    self.assertEqual(m.read_wake_brightness(501), mid)
                    self.assertEqual(idle.manual_brightness(50), mid)
                    self.mode.write_text('{"auto":true,"anchor":50}')
                    self.assertEqual(m.read_wake_brightness(501), idle.lux_to_brightness(2.2))
                    self.assertEqual(m.read_wake_brightness(520), 2256)
                    with (mock.patch.object(display, '_ALS_BOOT_ID', 'this-boot'),
                          mock.patch.object(display, '_als_boottime', return_value=52) as clock):
                        self.light.write_text(json.dumps(dict(lux=2.2, at=500, boot_id='this-boot', boottime=44)))
                        for corrected in (472, 536):
                            self.assertEqual(m.read_wake_brightness(corrected), idle.lux_to_brightness(2.2))
                        clock.return_value = 60
                        self.assertEqual(m.read_wake_brightness(501), 2256)
                    self.light.write_text('{"lux":2.2,"at":500}')
                    m.should_wake_night_low = lambda _: True
                    self.assertEqual(m.read_wake_brightness(501), 1400)

    def test_sensor_measured_once_and_raw_retained(self):
        m = module('system/bin/vcnl4200-proximity-daemon.py')
        m.ALS_RESULT = self.light
        sensor = m.ProximitySensor.__new__(m.ProximitySensor)
        sensor.als_enabled, sensor.last_als = True, None
        sensor._last_conf_check = time.monotonic()
        sensor.i2c_get = lambda reg: 20
        for profile in (None, example(2200)):
            m.PANEL_CALIBRATION = profile
            sensor.poll_als(0)
            val = json.loads(self.light.read_text())
            self.assertEqual(val['raw'], 20)
            expected = profile.lux(.48) if profile else .48
            self.assertAlmostEqual(display.ambient(self.light), expected)
            if profile:
                self.assertAlmostEqual(val['raw_lux'], .48)
                self.assertEqual(profile.lux(0), 0)
                self.assertAlmostEqual(profile.lux(.2), .25)
                self.assertAlmostEqual(profile.lux(10), 9)
                self.assertAlmostEqual(profile.lux(20), 18)
            else:
                self.assertNotIn('raw_lux', val)

    def test_calibrated_sensor_survives_clock_steps_but_not_a_stalled_sensor(self):
        m = module('system/bin/vcnl4200-proximity-daemon.py')
        m.ALS_RESULT = self.light
        sensor = m.ProximitySensor.__new__(m.ProximitySensor)
        sensor.als_enabled, sensor.last_als = True, None
        sensor._last_conf_check = time.monotonic()
        sensor.i2c_get = lambda reg: 0
        study = module('study/thinksmart-study.py')
        with (mock.patch.dict(os.environ, STUDY_ALS_PATH=str(self.light)),
              mock.patch.object(display, '_ALS_BOOT_ID', 'same-boot'),
              mock.patch.object(display, '_als_boottime', return_value=44.0) as clock,
              mock.patch.object(time, 'time', return_value=500.0) as wall):
            m.PANEL_CALIBRATION = None
            sensor.poll_als(0)
            self.assertEqual(json.loads(self.light.read_text()), {'lux': 0.0, 'raw': 0, 'at': 500.0})
            m.PANEL_CALIBRATION = example(2200)
            sensor.poll_als(0)
            sample = json.loads(self.light.read_text())
            self.assertEqual((sample['at'], sample['boottime'], sample['boot_id']), (500, 44, 'same-boot'))
            self.assertEqual((sample['raw_lux'], sample['lux']), (0, 0))
            clock.return_value = 52
            for jump in (0, 19, 28, -28, 3600, -3600):
                wall.return_value = 508 + jump
                self.assertTrue(self.screen.snapshot()['sensor_ok'])
                self.assertEqual(display.ambient(self.light), 0.0)
                self.assertEqual(study.read_ambient_lux(), 0.0)
            # A wall clock correction must not revive stale data after a failed read.
            sensor.i2c_get = lambda reg: None
            wall.return_value, clock.return_value = 501, 60
            sensor.poll_als(0)
            self.assertEqual(json.loads(self.light.read_text()), sample)
            self.assertFalse(self.screen.snapshot()['sensor_ok'])
            self.assertIsNone(study.read_ambient_lux())
            sensor.i2c_get = lambda reg: 20
            sensor.poll_als(0)
            self.assertAlmostEqual(display.ambient(self.light), m.PANEL_CALIBRATION.lux(.48))
            self.assertEqual(study.read_ambient_lux(), round(m.PANEL_CALIBRATION.lux(.48), 2))

    def test_bad_or_cross_boot_metadata_cannot_fall_back_to_recent_wall_time(self):
        old = {'lux': 1.5, 'at': 100}
        sample = dict(old, boot_id='current', boottime=50)
        with (mock.patch.object(display, '_ALS_BOOT_ID', 'current'),
              mock.patch.object(display, '_als_boottime', return_value=52) as clock):
            self.assertEqual(display.als_lux(old, 98), 1.5)
            self.assertIsNone(display.als_lux(old, 97))
            self.assertIsNone(display.als_lux(old, 115))
            self.assertEqual(display.als_lux(old, 115, wake=True), 1.5)
            for bad in (dict(old, boot_id='current'), dict(old, boottime=50),
                        dict(sample, boot_id='other'), dict(sample, at=float('nan')),
                        dict(sample, lux=True), dict(sample, lux=2001), dict(sample, lux=-1)):
                self.assertIsNone(display.als_lux(bad, 101))
            for bad in (None, True, '50', -1, 52.1, float('nan'), float('inf'), 10**400):
                self.assertIsNone(display.als_lux(dict(sample, boottime=bad), 101))
            clock.return_value = 65
            self.assertIsNone(display.als_lux(sample, 101))
            self.assertEqual(display.als_lux(sample, 101, wake=True), 1.5)
            clock.return_value = 65.01
            self.assertIsNone(display.als_lux(sample, 101, wake=True))
            clock.side_effect = OSError()
            self.assertIsNone(display.als_lux(sample, 101))
            record = dict(old)
            display.stamp_als_sample(record)
            self.assertEqual(record, old)

    def test_call_and_mirror_use_same_output_without_real_devices(self):
        air = module('system/bin/thinksmart-airplay.py')
        call = module('intercom/thinksmart-intercom.py')
        idle = module('kiosk/idle-blanker.py')
        air.RUNTIME_DIR = self.tmp
        air.HINT_PATH = self.hint
        air.MIRROR_FLAG_PATH = self.tmp / 'mirror'
        air.INTERCOM_FLAG_PATH = self.tmp / 'call'
        air.BACKLIGHT_PATH = call.BACKLIGHT_PATH = self.raw
        air.log = lambda *_: None
        air.Path = call.Path = lambda s: self.tmp / Path(s).name
        self.hint.write_text('{"brightness":50}')
        noon = time.struct_time((2026,1,1,12,0,0,3,1,-1))
        with (mock.patch.object(time, 'localtime', return_value=noon),
              mock.patch.object(display, '_ALS_BOOT_ID', 'this-boot'),
              mock.patch.object(display, '_als_boottime', return_value=52)):
            for mid in (2100, 3400):
                with mock.patch.object(display, 'PANEL_CALIBRATION', example(mid)):
                    for auto in (False, True):
                        self.mode.write_text(json.dumps({'auto':auto, 'anchor':50}))
                        expected = idle.lux_to_brightness(2.3) if auto else mid
                        for sample in (dict(lux=2.3, at=time.time()),
                                       dict(lux=2.3, at=time.time()-36, boot_id='this-boot', boottime=44)):
                            self.light.write_text(json.dumps(sample))
                            self.raw.write_text('0')
                            air.set_screen_hold(True)
                            self.assertEqual(int(self.raw.read_text()), expected)
                            self.raw.write_text('0')
                            call.IntercomServer.wake_screen(None)
                            self.assertEqual(int(self.raw.read_text()), expected)

    def test_local_configuration_excluded_from_upgrade(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp)
            files = ['etc/thinksmart-display/calibration.json', 'etc/thinksmart-display/local/tone.icc',
                     'etc/thinksmart-display/local/launch.py',
                     'etc/systemd/system/thinksmart-kiosk.service.d/zz-view-tone-example.conf']
            for f in files:
                self.assertTrue(ota.is_protected_user_path('/' + f))
                for folder in ('configs', 'hardware/sd-x501f'):
                    p = dev / folder / f
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text('must not ship')
            for model in ('sd-x501f', 'cd-18781y'):
                self.assertEqual(ota.collect_device_manifest(dev, hardware_model=model), [])
            if REPO:
                spec = importlib.util.spec_from_file_location('test_local_sync', DEVICE.parent / 'tools/sync_device.py')
                sync = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(sync)
                sync.DEV_DIR = dev
                self.assertEqual(sync.collect_module_files(hardware_model='sd-x501f'), [])


if __name__ == '__main__':
    unittest.main()

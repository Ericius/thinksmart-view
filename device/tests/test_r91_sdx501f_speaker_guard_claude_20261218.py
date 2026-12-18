"""R91 (Claude, 2026-12-18): 10.1" SD-X501F speaker route and TAS5805M amp guard.

The 10.1" image still carried the 8" pmos-audio-route.service (PRI_MI2S). At the
boot of 2026-12-18 the TAS5805M latched a channel fault (power=sleep, 0x70=0x01)
and stayed silent until the DSP profile was applied again with the stream running.
The 10" overlay now has its own route unit and tas5805m-guard. Hardware access is
faked in every test here.
"""
from __future__ import annotations

import configparser
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'home' / 'thinksmart-home.py').is_file()
REPO_ROOT = DEV_DIR.parent if IS_REPO else None
HW10 = (DEV_DIR / 'hardware' / 'sd-x501f') if IS_REPO else None
GUARD = (HW10 / 'system' / 'sbin' / 'tas5805m-guard') if IS_REPO else Path('/usr/local/sbin/tas5805m-guard')
UNIT_DIR = (HW10 / 'systemd-system') if IS_REPO else Path('/etc/systemd/system')
ROUTE_UNIT = UNIT_DIR / 'pmos-audio-route.service'
GUARD_TIMER = UNIT_DIR / 'tas5805m-guard.timer'
GUARD_SERVICE = UNIT_DIR / 'tas5805m-guard.service'
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
SYNC_PY = (REPO_ROOT / 'tools' / 'sync_device.py') if REPO_ROOT is not None else None
INSTALL_SH = (DEV_DIR / 'install.sh') if IS_REPO else None
README = (DEV_DIR / 'hardware' / 'README.md') if IS_REPO else None
# On a device the guard exists only on the 10" (the 8" keeps its own pmos-audio-route).
HAVE_GUARD = GUARD.is_file()

QUAT = 'QUAT_MI2S_RX Audio Mixer MultiMedia1'
PRI = 'PRI_MI2S_RX Audio Mixer MultiMedia1'
HEALTHY = {'ctrl': 0x03, 'fs': 0x09, 'power': 0x03, 'faults': [0, 0, 0]}
STUCK = {'ctrl': 0x03, 'fs': 0x00, 'power': 0x01, 'faults': [0x01, 0, 0]}  # the 2026-12-18 boot
IDLE = {'ctrl': 0x02, 'fs': 0x00, 'power': 0x01, 'faults': [0, 0, 0]}  # Hi-Z requested, nothing plays


def _load_script(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _unit(path: Path) -> configparser.ConfigParser:
    cp = configparser.ConfigParser(strict=False, interpolation=None)
    cp.optionxform = str
    cp.read_string(path.read_text(encoding='utf-8'))
    return cp


class _Clock:
    def __init__(self):
        self.t = 5000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


@unittest.skipUnless(HAVE_GUARD, 'tas5805m-guard is only on the 10.1" SD-X501F (or in the repo)')
class GuardLogicTests(unittest.TestCase):
    def setUp(self):
        self.g = _load_script('tas5805m_guard_r91', GUARD)
        self.td = tempfile.TemporaryDirectory()
        self.g.STATE_FILE = os.path.join(self.td.name, 'guard.json')
        self.clock = _Clock()
        self.g.time = self.clock
        self.pcm = True
        self.reads: list[dict] = [HEALTHY]
        self.read_calls = 0
        self.mixer: dict[str, bool] = {QUAT: True, PRI: False}
        self.sets: list[tuple[str, bool]] = []
        self.applied = 0
        self.apply_ok = True

        def read_amp():
            self.read_calls += 1
            return self.reads.pop(0) if len(self.reads) > 1 else self.reads[0]

        def amixer_set(name, on):
            self.mixer[name] = on
            self.sets.append((name, on))
            return True

        def apply_profile():
            self.applied += 1
            return self.apply_ok, 'APPLIED tas5805m_dsp_lenovo_sdx501f.bin -> 0x68=0x03'

        self.g.read_amp = read_amp
        self.g.pcm_running = lambda: self.pcm
        self.g.amixer_get = lambda name: self.mixer.get(name)
        self.g.amixer_set = amixer_set
        self.g.apply_profile = apply_profile

    def tearDown(self):
        self.td.cleanup()

    def _fix(self) -> tuple[int, str]:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.g.cmd_fix()
        return rc, buf.getvalue()

    def test_01_health_rules(self):
        h = self.g.amp_healthy
        self.assertTrue(h(HEALTHY))
        self.assertFalse(h(STUCK))
        self.assertTrue(h(IDLE), 'sleep while PLAY is not requested is normal')
        self.assertFalse(h({**HEALTHY, 'faults': [0, 0x04, 0]}), 'a global fault is not healthy')
        self.assertFalse(h({**HEALTHY, 'power': 0x02}), 'Hi-Z while PLAY is requested is stuck')

    def test_02_quiet_when_healthy(self):
        rc, out = self._fix()
        self.assertEqual((rc, out, self.applied, self.sets, self.clock.sleeps), (0, '', 0, [], []))

    def test_03_amp_left_alone_while_pcm_idle(self):
        self.pcm = False
        self.reads = [STUCK]
        rc, out = self._fix()
        self.assertEqual((rc, out, self.applied, self.read_calls), (0, '', 0, 0))

    def test_04_stuck_amp_gets_profile_once_and_recovers(self):
        self.reads = [STUCK, STUCK, HEALTHY]
        rc, out = self._fix()
        self.assertEqual(rc, 0)
        self.assertEqual(self.applied, 1)
        self.assertIn('recovered', out)
        self.assertIn('power=0x01 faults=01/00/00', out)
        self.assertIn(self.g.SETTLE_S, self.clock.sleeps)
        state = json.loads(Path(self.g.STATE_FILE).read_text(encoding='utf-8'))
        self.assertEqual(len(state['applies']), 1)

    def test_05_transient_state_is_waited_out(self):
        self.reads = [STUCK, HEALTHY]
        rc, out = self._fix()
        self.assertEqual((rc, out, self.applied), (0, '', 0))

    def test_06_busy_bus_is_not_touched(self):
        self.reads = [{'busy': True}]
        rc, out = self._fix()
        self.assertEqual((rc, out, self.applied), (0, '', 0))
        self.reads = [None]
        self.assertEqual(self._fix(), (0, ''))

    def test_07_still_stuck_is_reported(self):
        self.reads = [STUCK]
        rc, out = self._fix()
        self.assertEqual((rc, self.applied), (1, 1))
        self.assertIn('still stuck', out)
        self.apply_ok = False
        rc, out = self._fix()
        self.assertEqual(rc, 1)
        self.assertIn('apply failed', out)

    def test_08_rate_limit_logs_once_per_window(self):
        now = self.clock.t
        Path(self.g.STATE_FILE).write_text(json.dumps({'applies': [now - 30, now - 20, now - 10]}), encoding='utf-8')
        self.reads = [STUCK]
        rc, out = self._fix()
        self.assertEqual((rc, self.applied), (1, 0))
        self.assertIn('not applying the profile again', out)
        rc, out = self._fix()
        self.assertEqual((rc, out, self.applied), (1, '', 0), 'the skip is logged once per window')
        self.clock.t += self.g.WINDOW_S + 1
        self.reads = [STUCK, STUCK, HEALTHY]
        rc, out = self._fix()
        self.assertEqual((rc, self.applied), (0, 1))
        self.assertIn('recovered', out)

    def test_09_route_fixed_even_without_a_stream(self):
        self.mixer = {QUAT: False, PRI: True}
        self.pcm = False
        rc, out = self._fix()
        self.assertEqual(rc, 0)
        self.assertEqual(self.sets, [(QUAT, True), (PRI, False)])
        self.assertIn('route fixed', out)

    def test_10_missing_controls_are_skipped(self):
        self.mixer = {}
        self.assertEqual(self.g.ensure_route(), [])
        self.assertEqual(self.sets, [])

    def test_11_route_command_waits_for_the_card(self):
        mixer_later = {QUAT: False, PRI: True}
        self.g.amixer_get = lambda name: mixer_later.get(name) if len(self.clock.sleeps) >= 2 else None

        def amixer_set(name, on):
            mixer_later[name] = on
            self.sets.append((name, on))
            return True

        self.g.amixer_set = amixer_set
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(self.g.cmd_route(), 0)
        self.assertEqual(self.sets, [(QUAT, True), (PRI, False)])
        self.assertEqual(len(self.clock.sleeps), 2)
        self.assertIn('route set', buf.getvalue())

    def test_12_amixer_output_parsing(self):
        g = _load_script('tas5805m_guard_r91_parse', GUARD)
        replies = {
            'on': "numid=7,iface=MIXER,name='x'\n  ; type=BOOLEAN,access=rw------,values=1\n  : values=on\n",
            'off': "numid=7,iface=MIXER,name='x'\n  ; type=BOOLEAN,access=rw------,values=1\n  : values=off\n",
        }
        for key, want in (('on', True), ('off', False)):
            fake = lambda *a, _k=key, **kw: subprocess.CompletedProcess(a, 0, replies[_k], '')
            with mock.patch.object(g.subprocess, 'run', fake):
                self.assertIs(g.amixer_get(QUAT), want)
        missing = lambda *a, **kw: subprocess.CompletedProcess(a, 1, '', 'amixer: Cannot find the given element')
        with mock.patch.object(g.subprocess, 'run', missing):
            self.assertIsNone(g.amixer_get(QUAT))

    def test_13_status_is_json_and_read_only(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(self.g.cmd_status(), 0)
        data = json.loads(buf.getvalue())
        self.assertTrue(data['amp_ok'])
        self.assertEqual(data['route'], {QUAT: True, PRI: False})
        self.assertEqual((self.sets, self.applied), ([], 0))


@unittest.skipUnless(HAVE_GUARD, 'tas5805m-guard is only on the 10.1" SD-X501F (or in the repo)')
class GuardUnitTests(unittest.TestCase):
    def test_01_route_unit_replaces_the_8in_route(self):
        text = ROUTE_UNIT.read_text(encoding='utf-8')
        cp = _unit(ROUTE_UNIT)
        self.assertIn('alsa-restore.service', cp['Unit']['After'].split())
        self.assertIn('tas5805m-guard.timer', cp['Unit']['Wants'].split())
        self.assertEqual(cp['Service']['ExecStart'], '/usr/local/sbin/tas5805m-guard route')
        self.assertEqual(cp['Service']['Type'], 'oneshot')
        self.assertEqual(cp['Install']['WantedBy'], 'multi-user.target')
        self.assertNotIn('amixer', text, 'the 8" amixer route must not come back')

    def test_02_timer_and_service(self):
        t = _unit(GUARD_TIMER)
        self.assertEqual(t['Timer']['OnBootSec'], '45s')
        self.assertIn('OnUnitActiveSec', t['Timer'])
        s = _unit(GUARD_SERVICE)
        self.assertEqual(s['Service']['ExecStart'], '/usr/local/sbin/tas5805m-guard fix')
        self.assertEqual(s['Service']['Type'], 'oneshot')

    def test_03_guard_targets_the_10in_path(self):
        g = _load_script('tas5805m_guard_r91_consts', GUARD)
        self.assertEqual(g.ROUTE_ON, (QUAT,))
        self.assertEqual(g.ROUTE_OFF, (PRI,))
        self.assertEqual((g.I2C_DEV, g.I2C_ADDR), ('/dev/i2c-1', 0x2C))
        self.assertTrue(g.FIRMWARE.endswith('/tas5805m_dsp_lenovo_sdx501f.bin'))
        self.assertTrue(g.APPLY.endswith('/tas5805m-apply-profile'))
        if not IS_REPO:  # git keeps 100644 (core.fileMode=false); the deploy sets 0755
            self.assertTrue(os.access(GUARD, os.X_OK))


@unittest.skipUnless(IS_REPO and SYNC_PY is not None and SYNC_PY.is_file(), 'repo-only deploy checks')
class GuardDeployTests(unittest.TestCase):
    PATHS = {
        '/etc/systemd/system/pmos-audio-route.service': 0o644,
        '/etc/systemd/system/tas5805m-guard.timer': 0o644,
        '/etc/systemd/system/tas5805m-guard.service': 0o644,
        '/usr/local/sbin/tas5805m-guard': 0o755,
    }

    def test_01_manifest_is_10in_only(self):
        if str(SYS_BIN) not in sys.path:
            sys.path.insert(0, str(SYS_BIN))
        ota = _load_script('thinksmart_ota_r91', SYS_BIN / 'thinksmart_ota.py')
        sd = _load_script('sync_device_r91', SYNC_PY)
        for build in (
            lambda hw: {it['remote_path']: it['mode'] for it in ota.collect_device_manifest(DEV_DIR, hardware_model=hw)},
            lambda hw: {it['remote_path']: it['mode'] for it in sd.collect_module_files(None, hardware_model=hw)},
        ):
            m8, m10 = build('cd-18781y'), build('sd-x501f')
            for path, mode in self.PATHS.items():
                self.assertNotIn(path, m8, f'{path} must not reach the 8"')
                self.assertEqual(m10.get(path), mode, path)

    def test_02_install_and_sync_enable_the_timer_only_where_it_exists(self):
        sh = INSTALL_SH.read_text(encoding='utf-8')
        self.assertIn('if [ -f /etc/systemd/system/tas5805m-guard.timer ]; then\n  systemctl enable --now tas5805m-guard.timer', sh)
        sync = SYNC_PY.read_text(encoding='utf-8')
        self.assertIn(
            "if os.path.isfile('/etc/systemd/system/tas5805m-guard.timer'):\n"
            "                run(['systemctl', 'enable', '--now', 'tas5805m-guard.timer'], check=False)",
            sync,
        )
        bash = shutil.which('bash')
        if bash:
            res = subprocess.run([bash, '-n', str(INSTALL_SH)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_03_readme_documents_the_10in_path(self):
        text = README.read_text(encoding='utf-8')
        for needle in (QUAT, 'tas5805m-guard', '0x68=0x03', 'pmos-audio-route.service'):
            self.assertIn(needle, text)


if __name__ == '__main__':
    unittest.main()

"""Exercise local audio/display preservation in a fake filesystem. No device access."""
from __future__ import annotations

import hashlib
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
from unittest import mock

DEVICE = Path(__file__).resolve().parents[1]
REPO = (DEVICE / 'system/sbin/thinksmart-ota-ctl').is_file()
if REPO:
    sys.path.insert(0, str(DEVICE / 'system/bin'))
    import thinksmart_ota as ota

FIRMWARE = '/usr/lib/firmware/tas5805m_dsp_lenovo_sdx501f.bin'
HIFI = '/home/ubuntu/.config/pipewire/pipewire.conf.d/20-hifi-audio.conf'
PANEL = '/etc/modprobe.d/thinksmart-panel.conf'
APP = '/usr/local/bin/thinksmart-home.py'
TONE = '/etc/systemd/system/thinksmart-kiosk.service.d/zz-view-tone-example.conf'


def load_module(name, filename):
    loader = importlib.machinery.SourceFileLoader(name, str(filename))
    spec = importlib.util.spec_from_loader(name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


@unittest.skipUnless(REPO and os.name != 'nt', 'requires a POSIX checkout')
class LocalTuningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.prefix = str(self.root)
        self.pkg = self.root / 'device'
        self.state = self.root / 'state'
        self.bk = self.root / 'backups'
        self.identity = 'a' * 32
        self.write('/etc/machine-id', self.identity)
        self.write(ota.DEFAULT_HARDWARE_CONF, '{"model":"sd-x501f"}')
        self.write('/etc/thinksmart-display/calibration.json', '{}')
        self.write(FIRMWARE, 'my firmware')
        self.write(HIFI, 'my audio settings')
        self.write(APP, '# old app')
        self.cfg = dict(version=1, model='sd-x501f', preserve=True,
                        machine_sha256=hashlib.sha256(self.identity.encode()).hexdigest(),
                        sha256={FIRMWARE: '1'*64, HIFI: '2'*64, PANEL: None, APP: None})
        self.record = self.write(ota.AV_RECORD, json.dumps(self.cfg))
        self.record.chmod(0o600)
        self.record.parent.chmod(0o755)
        # Simulate root ownership on a developer workstation without sudo.
        original = Path.lstat

        def lstat(p):
            info = original(p)
            if p in (self.record, self.record.parent):
                return mock.Mock(st_uid=0, st_mode=info.st_mode, st_size=info.st_size)
            return info

        patch = mock.patch.object(Path, 'lstat', lstat)
        patch.start()
        self.addCleanup(patch.stop)
        env = mock.patch.dict(os.environ, {
            'TS_OTA_ROOT': self.prefix, 'TS_OTA_NO_SYSTEMD': '1', 'TS_OTA_SKIP_HEALTH': '1',
            'THINKSMART_OTA_STATE_DIR': str(self.state), 'THINKSMART_OTA_BACKUPS_DIR': str(self.bk),
        })
        env.start()
        self.addCleanup(env.stop)
        self.ctl = load_module('local_av_ota', DEVICE / 'system/sbin/thinksmart-ota-ctl')
        self.ctl.ota = ota
        self.write('/device/home/thinksmart-home.py', '# upgraded app')
        self.write('/device/hardware/sd-x501f/firmware/' + Path(FIRMWARE).name, 'generic firmware')
        self.write('/device/configs/user-pipewire/pipewire.conf.d/20-hifi-audio.conf', 'generic audio')
        self.write('/device/hardware/sd-x501f/etc/modprobe.d/thinksmart-panel.conf', 'other panel')

    def write(self, path, data):
        p = self.root / path.lstrip('/')
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data)
        return p

    def apply(self):
        return self.ctl.apply_from_dev_dir(self.pkg, {'version': 'v2.3.4', 'commit': 'c'*40}, self.prefix)

    def check_tuning(self):
        self.assertEqual((self.root / FIRMWARE[1:]).read_text(), 'my firmware')
        self.assertEqual((self.root / HIFI[1:]).read_text(), 'my audio settings')
        self.assertFalse((self.root / PANEL[1:]).exists())

    def test_only_trusted_matching_devices_and_known_files(self):
        expected = {FIRMWARE, FIRMWARE.removeprefix('/usr'), HIFI, PANEL}
        self.assertEqual(ota.local_av_paths(self.prefix), expected)
        for change in ({'machine_sha256': '0'*64}, {'version': True}, {'preserve': False}, {'model': 'other'}):
            self.record.write_text(json.dumps({**self.cfg, **change}))
            self.assertFalse(ota.local_av_paths(self.prefix))
        self.record.write_text(json.dumps(self.cfg))
        self.record.chmod(0o666)
        self.assertFalse(ota.local_av_paths(self.prefix))
        self.record.chmod(0o600)
        self.write(ota.DEFAULT_HARDWARE_CONF, '{"model":"cd-18781y"}')
        self.assertFalse(ota.local_av_paths(self.prefix))
        self.write(ota.DEFAULT_HARDWARE_CONF, '{"model":"sd-x501f"}')
        self.record.unlink()
        paths = {it['remote_path'] for it in ota.collect_device_manifest(self.pkg, self.prefix)}
        self.assertTrue({FIRMWARE, HIFI, PANEL, APP} <= paths)

    def test_update_then_rollback_preserves_local_data_and_missing_override(self):
        manifest = ota.collect_device_manifest(self.pkg, self.prefix)
        self.assertEqual([it['remote_path'] for it in manifest], [APP])
        self.assertEqual(self.apply()['state'], 'idle')
        self.assertEqual((self.root / APP[1:]).read_text(), '# upgraded app')
        self.check_tuning()
        folder, = self.bk.glob('thinksmart-ota-*')
        self.ctl._restore_backup(folder, self.prefix, restart=False)
        self.assertEqual((self.root / APP[1:]).read_text(), '# old app')
        self.check_tuning()

    def test_older_manifest_and_interrupted_recovery(self):
        # Older releases/snapshots did not filter firmware, routing or panel settings.
        with mock.patch.object(ota, 'local_av_paths', return_value=frozenset()):
            old = ota.collect_device_manifest(self.pkg, self.prefix)
        with mock.patch.object(self.ctl, '_collect_release_manifest', return_value=old):
            self.assertEqual(self.apply()['state'], 'idle')
        self.check_tuning()
        folder, = self.bk.glob('thinksmart-ota-*')
        meta = json.loads((folder / 'meta.json').read_text())
        self.assertEqual([x['remote_path'] for x in meta['items']], [APP])
        meta['items'] += [{'remote_path': p, 'existed': exists} for p, exists in
                          [(FIRMWARE, False), (HIFI, False), (PANEL, True)]]
        ota.atomic_write_json(folder / 'meta.json', meta)
        ota.atomic_write_json(self.state / 'pending.json', {'backup': folder.name})
        self.assertTrue(self.ctl._recover_pending(self.prefix, restart=False))
        self.check_tuning()
        self.assertEqual((self.root / APP[1:]).read_text(), '# old app')
        self.assertFalse((self.state / 'pending.json').exists())

    def test_health_failure_reverts_app_and_leaves_calibration_alone(self):
        panel = self.write(PANEL, 'existing override')
        with mock.patch.object(self.ctl, '_post_update_health_check', return_value=(False, 'test')):
            self.assertTrue(self.apply()['rolled_back'])
        self.assertEqual(panel.read_text(), 'existing override')
        self.assertEqual((self.root / APP[1:]).read_text(), '# old app')
        self.assertEqual((self.root / FIRMWARE[1:]).read_text(), 'my firmware')

    def test_incompatible_release_rejected_before_first_change(self):
        self.write(TONE, '[Service]')
        for rel in ('kiosk/thinksmart_display.py', 'kiosk/thinksmart-kiosk-session',
                    'system/sbin/thinksmart-ota-ctl', 'system/bin/thinksmart_ota.py'):
            with self.subTest(path=rel):
                bad = self.write('/device/' + rel, '# old file')
                with self.assertRaisesRegex(RuntimeError, '本机|独立调色'):
                    self.apply()
                self.assertEqual((self.root / APP[1:]).read_text(), '# old app')
                self.assertFalse((self.state / 'pending.json').exists())
                self.assertFalse(self.bk.exists())
                bad.unlink()
        for it in ota.collect_device_manifest(DEVICE, self.prefix):
            ota.check_av_compatibility(it['remote_path'], Path(it['local_path']), self.prefix)

    def test_sync_filters_again_on_destination_and_keeps_normal_files(self):
        sync = load_module('av_sync', DEVICE.parent / 'tools/sync_device.py')
        items = sync.collect_module_files(hardware_model='sd-x501f')
        items = [it for it in items if it['remote_path'] in (FIRMWARE, HIFI, APP)]
        self.assertEqual(len(items), 3)
        keep = ota.local_av_paths(self.prefix)
        # Stop the generated script before any system operation, even a backup.
        def local_probe(_host, _key, script, **kw):
            code = script.replace(sync._REMOTE_AV_POLICY, f'local_av = {set(keep)!r}\n')
            if 'MANIFEST = ' in code:
                code = code.split('TAR_B64 = ', 1)[0]
                code += "print([m['remote_path'] for m in MANIFEST])"
            return subprocess.run([sys.executable, '-B', '-'], input=code, capture_output=True, text=True)

        with mock.patch.object(sync, 'ssh_python', side_effect=local_probe), \
                mock.patch.object(sync, '_local_git_meta', return_value={}), \
                mock.patch('sys.stdout', new_callable=io.StringIO) as out:
            changes, stale = sync.cmd_diff('', '', items, prune_mods=set())
            self.assertEqual([it['remote_path'] for it in changes], [APP])
            self.assertFalse(stale)
            sync.cmd_apply('', '', items, [], False)
            self.assertEqual(out.getvalue().strip(), repr([APP]))

    @unittest.skipUnless(shutil.which('bash'), 'requires bash')
    def test_install_filters_both_hardware_and_base_passes(self):
        script = (DEVICE / 'install.sh').read_text()
        start = script.index('install_av_config() {')
        fn = script[start:script.index('\n}', start)+2]
        # Shadow install: verify the destination list without touching the system.
        probe = 'set -eu\ninstall() { echo "${!#}"; }\n' + fn + '\n'
        probe += 'for path in "$@"; do install_av_config -D -m 0644 src "$path"; done'
        result = subprocess.run(['bash', '-c', probe, 'test', FIRMWARE, HIFI, PANEL, TONE,
                                 ota.AV_RECORD, '/etc/example.conf'], check=True, text=True,
                                capture_output=True, env={**os.environ, 'AV_KEEP': '\n'.join(ota.local_av_paths(self.prefix))})
        self.assertEqual(result.stdout.splitlines(), ['/etc/example.conf'])

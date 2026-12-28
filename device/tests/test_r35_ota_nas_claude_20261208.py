"""Claude r27 (2026-12-08): deep check of the 12-07 features 插件中心 / 自动更新 / NAS 音乐.

自动更新 (thinksmart-ota-ctl):
- a restarted service gets long enough to open its port (measured: voice client 8.1–9.2 s, hub about 18 s;
  the old flat 8 s rolled back every update that touched them);
- a changed unit file restarts its service, changed helper daemons restart like tools/sync_device.py does;
- the self-check after an update fails only on problems that were not there before it;
- a release that was rolled back is not reinstalled by the 03:30 job (by hand it still installs);
- sudoers files are checked with visudo. Updates have time for a slow download and fallback.
NAS 音乐: a NAS that cannot be reached is an error the 本地曲库 page shows, not an empty list.

Runs from the repo (device/tests) or installed (/opt/thinksmart-addons). No network, no systemd, no sound.
"""
from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
IS_REPO = (TESTS_DIR.parent / 'home' / 'thinksmart-home.py').is_file()
DEV = TESTS_DIR.parent if IS_REPO else None
SYS_BIN = DEV / 'system' / 'bin' if IS_REPO else Path('/usr/local/bin')
SYS_SBIN = DEV / 'system' / 'sbin' if IS_REPO else Path('/usr/local/sbin')
QQ_PY = DEV / 'qqmusic' / 'thinksmart-qqmusic.py' if IS_REPO else Path('/usr/local/bin/thinksmart-qqmusic.py')
AUTO_UNIT = (DEV / 'configs' / 'systemd-system' / 'thinksmart-ota-auto.service' if IS_REPO
             else Path('/etc/systemd/system/thinksmart-ota-auto.service'))

if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))
import thinksmart_ota as ota  # noqa: E402
import thinksmart_subsonic as subsonic  # noqa: E402

SHA = 'c' * 40


def _load_ctl():
    path = str(SYS_SBIN / 'thinksmart-ota-ctl')
    loader = importlib.machinery.SourceFileLoader('ts_ota_ctl_r35', path)
    spec = importlib.util.spec_from_loader('ts_ota_ctl_r35', loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class _Sandbox:
    """Own state/config/backup dirs and a fake root for one test; no systemd, no health check."""

    def __init__(self, td: str):
        self.root = Path(td).resolve()
        self.sb = self.root / 'sysroot'
        self.conf = self.root / 'etc' / 'thinksmart-ota.json'
        self.env = {
            ota.OTA_CONF_ENV: str(self.conf),
            ota.OTA_STATE_DIR_ENV: str(self.root / 'state'),
            ota.OTA_BACKUPS_DIR_ENV: str(self.root / 'backups'),
            'TS_OTA_NO_SYSTEMD': '1',
            'TS_OTA_ROOT': str(self.sb),
            'TS_OTA_SKIP_HEALTH': '1',
        }
        self.home_live = self.sb / 'usr' / 'local' / 'bin' / 'thinksmart-home.py'
        self.home_live.parent.mkdir(parents=True)
        self.home_live.write_text('# v1 home\n', encoding='utf-8')

    def release(self, name: str, text: str) -> Path:
        dev = self.root / name / 'device'
        (dev / 'home').mkdir(parents=True)
        (dev / 'home' / 'thinksmart-home.py').write_text(text, encoding='utf-8')
        return dev


class TestR35OtaRestarts(unittest.TestCase):
    def test_port_waits_unit_files_and_helper_daemons(self):
        ctl = _load_ctl()
        self.assertGreaterEqual(ctl.MOD_PORT_WAIT['client'], 30)
        self.assertGreaterEqual(ctl.MOD_PORT_WAIT['hub'], 60)
        self.assertGreaterEqual(ctl.DEFAULT_PORT_WAIT, 15)
        calls, waits = [], []

        def run_cmd(cmd, timeout=20):
            calls.append(('sys',) + tuple(cmd))
            if cmd == ['systemctl', 'is-active', '--quiet', 'thinksmart-muse-voice.service']:
                return 3, 'inactive', ''
            return (0, 'enabled', '') if cmd[:2] == ['systemctl', 'is-enabled'] else (0, '', '')

        def run_user(args, timeout=18):
            calls.append(('user',) + tuple(args))
            return (0, 'active', '') if args[:1] == ['is-active'] else (0, '', '')

        real_exists = os.path.exists

        def exists(p):   # a real call or AirPlay session on the device must not change what this test sees
            return False if str(p).startswith('/run/user/1000/') else real_exists(p)

        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(ctl, 'BLANKER_RESTART_FLAG', str(Path(td) / 'flag')), \
                mock.patch.object(ctl.os.path, 'exists', side_effect=exists), \
                mock.patch.object(ctl, '_no_systemd', return_value=False), \
                mock.patch.object(ctl, '_run_cmd', side_effect=run_cmd), \
                mock.patch.object(ctl, '_run_user_systemctl', side_effect=run_user), \
                mock.patch.object(ctl, '_wait_port', side_effect=lambda port, secs=0: waits.append((port, secs))):
            ctl._restart_modules({'configs', 'kiosk'}, [
                '/etc/systemd/system/thinksmart-client.service',
                '/home/ubuntu/.config/systemd/user/xiaozhi-hub.service.d/10-env.conf',
                '/usr/local/bin/idle-blanker.py',
                '/usr/local/bin/gpu-watchdog.py',
            ], '')
            self.assertFalse((Path(td) / 'flag').exists(), 'the blanker restart flag is removed again')
        self.assertIn(('sys', 'systemctl', 'daemon-reload'), calls)
        self.assertIn(('user', 'daemon-reload'), calls)
        self.assertIn(('user', 'restart', 'xiaozhi-hub.service'), calls)
        self.assertIn(('sys', 'systemctl', 'restart', 'thinksmart-client.service'), calls)
        self.assertIn(('sys', 'systemctl', 'restart', 'thinksmart-kiosk.service'), calls)
        self.assertIn(('user', 'restart', 'idle-blanker.service'), calls)
        self.assertIn(('sys', 'systemctl', 'restart', 'thinksmart-gpu-watchdog.service'), calls)
        self.assertEqual(waits, [(16688, ctl.MOD_PORT_WAIT['hub']), (8090, ctl.MOD_PORT_WAIT['client'])])
        self.assertNotIn(('sys', 'systemctl', 'restart', 'screen-wake.service'), calls)
        for forbidden in ota.FORBIDDEN_RESTART_UNITS:
            self.assertFalse(any(c[-1] == forbidden and 'restart' in c for c in calls))

    def test_unit_of_path(self):
        ctl = _load_ctl()
        self.assertEqual(ctl._unit_of_path('/etc/systemd/system/thinksmart-home.service'), 'thinksmart-home.service')
        self.assertEqual(ctl._unit_of_path('/etc/systemd/system/screen-wake.service.d/override.conf'), 'screen-wake.service')
        self.assertEqual(ctl._unit_of_path('/usr/local/bin/thinksmart-home.py'), '')

    def test_manual_and_nightly_download_allow_fallback_but_rollback_stays_short(self):
        ctl = _load_ctl()
        with mock.patch.multiple(ctl, _is_job_unit_active=lambda: False, _is_unit_active=lambda _: False,
                                 _is_clash_sub_locked=lambda: False, _save_state=mock.Mock()), \
                mock.patch.object(ctl.ota, 'load_ota_state', return_value={}), \
                mock.patch.object(ctl.ota, 'build_local_status', return_value={}), \
                mock.patch.object(ctl, '_run_cmd', return_value=(0, '', '')) as run:
            for job, limit in [('run-apply', 1800), ('run-rollback', 600)]:
                self.assertTrue(ctl._launch_job(job, '')['started'])
                self.assertIn(f'--property=TimeoutStartSec={limit}', run.call_args.args[0])
        self.assertIn('TimeoutStartSec=1800', AUTO_UNIT.read_text(encoding='utf-8'))


class TestR35OtaRollbackSkip(unittest.TestCase):
    def test_metadata_only_releases_keep_the_last_real_snapshot(self):
        ctl = _load_ctl()
        for interrupted in (False, True):
            with self.subTest(interrupted=interrupted), tempfile.TemporaryDirectory() as td:
                sb = _Sandbox(td)
                with mock.patch.dict(os.environ, sb.env):
                    for i in (2, 3, 4):
                        release = sb.release(str(i), '# v2 home\n')
                        ctl.apply_from_dev_dir(release, {'version': f'v1.0.{i}', 'commit': str(i)*40}, str(sb.sb))
                        self.assertEqual(ota.load_installed_version()['version'], f'v1.0.{i}')
                        self.assertEqual(len(ota.build_local_status()['backups']), 1)
                        self.assertEqual(len(ota.list_ota_backups()), 1)
                    inst = ota.load_installed_version()
                    backups = ota.list_ota_backups()
                    self.assertFalse(ota.rollback_chain({**inst, 'worktree_dirty': True}, backups))
                    self.assertFalse(ota.rollback_chain({**inst, 'commit': SHA}, backups))
                    if interrupted:
                        with mock.patch.object(ctl, '_restore_backup', side_effect=InterruptedError):
                            self.assertEqual(ctl._run_rollback_job(), 1)
                        self.assertTrue(ctl._recover_pending(str(sb.sb), restart=False))
                    else:
                        self.assertEqual(ctl._run_rollback_job(), 0)
                    self.assertEqual(sb.home_live.read_text(), '# v1 home\n')
                    self.assertTrue(ctl._is_skipped_release('4'*40))
                    self.assertFalse(ctl._pending_path().exists())

    def test_older_snapshot_remains_reachable_across_a_noop_release(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory() as td:
            sb = _Sandbox(td)
            with mock.patch.dict(os.environ, sb.env):
                for i, content in ((2, 'two'), (3, 'two'), (4, 'four')):
                    ctl.apply_from_dev_dir(sb.release(str(i), '# ' + content + '\n'),
                                           {'version': f'v1.0.{i}', 'commit': str(i)*40}, str(sb.sb))
                snapshots = ota.build_local_status()['backups']
                self.assertEqual([x['version'] for x in snapshots], ['v1.0.3', '1.0.0'])
                self.assertEqual(ctl._run_rollback_job(snapshots[-1]['name']), 0)
                self.assertEqual(sb.home_live.read_text(), '# v1 home\n')
                self.assertEqual(ota.list_ota_backups(), [])
                for i in (2, 3, 4):
                    self.assertTrue(ctl._is_skipped_release(str(i)*40))

    def test_backup_cleanup_failure_leaves_successful_install_committed(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory() as td:
            sb = _Sandbox(td)
            target = {'version': 'v1.0.2', 'commit': 'a' * 40}
            with (
                mock.patch.dict(os.environ, sb.env),
                mock.patch.object(ctl, '_prune_old_backups', side_effect=PermissionError('cleanup failed')),
                mock.patch.object(ctl, '_restore_backup', wraps=ctl._restore_backup) as restore,
            ):
                result = ctl.apply_from_dev_dir(sb.release('v2', '# v2 home\n'), target, str(sb.sb))
                self.assertEqual(result['state'], 'idle')
                self.assertEqual(result['progress'], 100)
                self.assertIn('旧快照清理留待下次处理', result['logs'][-1])
                self.assertEqual(sb.home_live.read_text(), '# v2 home\n')
                self.assertEqual(ota.load_installed_version()['commit'], target['commit'])
                self.assertFalse(ctl._pending_path().exists())
                self.assertEqual(len(ota.build_local_status()['backups']), 1)
                restore.assert_not_called()

    def test_corrupt_snapshot_is_rejected_before_restoring_any_files(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory() as td:
            sb = _Sandbox(td)
            music = sb.home_live.with_name('thinksmart-qqmusic.py')
            music.write_text('# original music\n', encoding='utf-8')
            dev = sb.release('v2', '# v2 home\n')
            (dev / 'qqmusic').mkdir()
            (dev / 'qqmusic/thinksmart-qqmusic.py').write_text('# v2 music\n', encoding='utf-8')
            target = {'version': 'v1.0.2', 'commit': 'a' * 40}
            with mock.patch.dict(os.environ, sb.env):
                ctl.apply_from_dev_dir(dev, target, str(sb.sb))
                name = ota.build_local_status()['backups'][0]['name']
                backup = ota.ota_backups_dir() / name
                damaged = backup / 'files/usr/local/bin/thinksmart-qqmusic.py'
                damaged.write_text('# truncated\n', encoding='utf-8')
                ota.atomic_write_json(ctl._pending_path(), {'backup': name})
                self.assertFalse(ctl._recover_pending(str(sb.sb), restart=False))
                self.assertTrue(ctl._pending_path().with_name('pending.corrupt.json').is_file())
                self.assertTrue(backup.is_dir())
                self.assertIn('快照校验失败', ota.load_ota_state()['last_error'])
                self.assertEqual(sb.home_live.read_text(), '# v2 home\n')
                self.assertEqual(music.read_text(), '# v2 music\n')
                self.assertEqual(ota.load_installed_version()['commit'], target['commit'])

    def test_rollback_recreates_journal_when_unlink_succeeds_but_sync_fails(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory() as td:
            sb = _Sandbox(td)
            remove = ctl._remove_pending
            restore = ctl._restore_backup
            fail_once = True

            def remove_then_fail():
                nonlocal fail_once
                remove()
                if fail_once:
                    fail_once = False
                    raise OSError('interrupted directory sync')

            def restore_with_journal(*args, **kwargs):
                self.assertTrue(ctl._pending_path().is_file())
                return restore(*args, **kwargs)

            with (
                mock.patch.dict(os.environ, sb.env),
                mock.patch.object(ctl, '_remove_pending', side_effect=remove_then_fail),
                mock.patch.object(ctl, '_restore_backup', side_effect=restore_with_journal) as restoring,
            ):
                result = ctl.apply_from_dev_dir(sb.release('v2', '# v2 home\n'), {'version': 'v1.0.2'}, str(sb.sb))
                self.assertTrue(result['rolled_back'])
                restoring.assert_called_once()
                self.assertFalse(ctl._pending_path().exists())
                self.assertEqual(sb.home_live.read_text(), '# v1 home\n')

    def test_runtime_recovery_checks_call_activity_before_touching_pending_snapshot(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory() as td:
            sb = _Sandbox(td)
            idle = (False, '正在可视对讲通话中')
            with (
                mock.patch.dict(os.environ, sb.env),
                mock.patch.object(ctl, '_device_can_manual_maintain', return_value=idle) as allowed,
                mock.patch.object(ctl, '_recover_pending', return_value=True) as restore,
                mock.patch.object(ctl, '_check_remote') as check,
            ):
                ota.atomic_write_json(ctl._pending_path(), {'backup': 'thinksmart-ota-20261209-080000'})
                self.assertEqual(ctl._run_apply_job(), 0)
                self.assertEqual(ctl._run_rollback_job(), 1)
                self.assertEqual(ctl.main(['recover']), 0)
                restore.assert_not_called()
                check.assert_not_called()
                self.assertTrue(ctl._pending_path().is_file())
                self.assertIn('暂缓', ota.load_ota_state()['last_error'])

                self.assertEqual(ctl.main(['recover-boot']), 0)
                restore.assert_called_once_with(str(sb.sb), restart=False)
                restore.reset_mock()
                allowed.return_value = (True, 'idle')
                self.assertEqual(ctl._run_apply_job(), 0)
                restore.assert_called_once_with(str(sb.sb))
                check.assert_not_called()

    def test_older_rollback_restores_changes_from_every_intermediate_release(self):
        ctl = _load_ctl()
        for interrupted in (False, True):
            with self.subTest(interrupted=interrupted), tempfile.TemporaryDirectory() as td:
                sb = _Sandbox(td)
                qq = sb.home_live.with_name('thinksmart-qqmusic.py')
                qq.write_text('# original music\n', encoding='utf-8')
                with mock.patch.dict(os.environ, sb.env):
                    v2 = {'version': 'v1.0.2', 'commit': 'a' * 40}
                    v3 = {'version': 'v1.0.3', 'commit': 'b' * 40}
                    ctl.apply_from_dev_dir(sb.release('v2', '# v2 home\n'), v2, str(sb.sb))
                    dev3 = sb.release('v3', '# v2 home\n')
                    (dev3 / 'qqmusic').mkdir()
                    (dev3 / 'qqmusic/thinksmart-qqmusic.py').write_text('# v3 music\n', encoding='utf-8')
                    ctl.apply_from_dev_dir(dev3, v3, str(sb.sb))

                    backups = ota.build_local_status()['backups']
                    self.assertEqual(len(backups), 2)
                    installed = ota.load_installed_version()
                    metadata = ota.ota_state_dir() / 'installed.json'
                    ota.atomic_write_json(metadata, {**installed, 'worktree_dirty': True})
                    self.assertEqual(ota.build_local_status()['backups'], [])
                    self.assertEqual(ctl._run_rollback_job(backups[-1]['name']), 1)
                    self.assertEqual(qq.read_text(), '# v3 music\n')
                    ota.atomic_write_json(metadata, installed)

                    if interrupted:
                        names = [backup['name'] for backup in backups]
                        ota.atomic_write_json(ctl._pending_path(), {'backup': names[0], 'backups': names})
                        self.assertTrue(ctl._recover_pending(str(sb.sb), restart=False))
                    else:
                        self.assertEqual(ctl._run_rollback_job(backups[-1]['name']), 0)
                    self.assertEqual(sb.home_live.read_text(), '# v1 home\n')
                    self.assertEqual(qq.read_text(), '# original music\n')
                    self.assertEqual(ota.load_installed_version()['version'], '1.0.0')
                    self.assertEqual(ota.list_ota_backups(), [])
                    self.assertTrue(ctl._is_skipped_release(v2['commit'], v2['version']))
                    self.assertTrue(ctl._is_skipped_release(v3['commit'], v3['version']))

    def test_rolled_back_release_is_not_reinstalled_at_night(self):
        ctl = _load_ctl()
        target = {'version': 'v1.0.9', 'commit': SHA, 'short': SHA[:7], 'channel': 'release', 'subject': 'r'}
        with tempfile.TemporaryDirectory(prefix='ts_r35_') as td:
            sb = _Sandbox(td)
            with mock.patch.dict(os.environ, sb.env):
                dev2 = sb.release('v2', '# v2 home\n')
                st = ctl.apply_from_dev_dir(dev2, dict(target), root_prefix=str(sb.sb))
                self.assertEqual(st['state'], 'idle')
                self.assertEqual(sb.home_live.read_text(encoding='utf-8'), '# v2 home\n')
                self.assertEqual(len(ota.list_ota_backups()), 1)

                # 回滚上版: the files come back, the spent snapshot is gone, the release is remembered
                self.assertEqual(ctl._run_rollback_job(''), 0)
                self.assertEqual(sb.home_live.read_text(encoding='utf-8'), '# v1 home\n')
                self.assertEqual(ota.list_ota_backups(), [])
                self.assertEqual(ota.load_ota_state()['skip']['commit'], SHA)
                self.assertTrue(ctl._is_skipped_release(SHA, 'v1.0.9'))
                self.assertFalse(ctl._is_skipped_release('d' * 40, 'v1.1.0'))

                # 检查更新 still offers it, with a note
                responses = [{'tag_name': 'v1.0.9', 'name': 'v1.0.9'}, {'sha': SHA}, {'status': 'ahead'}]
                with mock.patch.object(ctl.ota, 'load_installed_version', return_value={'version': 'v1.0.8', 'commit': '1' * 40}), \
                        mock.patch.object(ctl, '_fetch_github_json', side_effect=responses):
                    chk = ctl._check_remote({})
                self.assertTrue(chk['available'])
                self.assertIn('回滚过', chk['message'])

                # the 03:30 job skips it without downloading anything
                ota.atomic_write_json(sb.conf, {'auto_update': True})
                chk_avail = {'available': True, 'version': 'v1.0.9', 'commit': SHA, 'message': '发现新版本',
                             'download_url': f'https://codeload.github.com/x/y/tar.gz/{SHA}'}
                with mock.patch.object(ctl, '_device_is_idle_for_auto', return_value=(True, 'idle')), \
                        mock.patch.object(ctl, '_check_remote', return_value=dict(chk_avail)), \
                        mock.patch.object(ctl, '_download_bytes', side_effect=RuntimeError('stop here')) as dl:
                    self.assertEqual(ctl._run_apply_job(automatic=True), 0)
                    self.assertFalse(dl.called)
                    self.assertIn('跳过', ota.load_ota_state()['message'])
                    # 立即更新 by hand still goes for it
                    self.assertEqual(ctl._run_apply_job(), 1)
                    self.assertTrue(dl.called)

                # a successful install clears the mark
                ctl.apply_from_dev_dir(dev2, dict(target), root_prefix=str(sb.sb))
                self.assertIsNone(ota.load_ota_state().get('skip'))

    def test_failed_update_is_rolled_back_and_skipped(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory(prefix='ts_r35_') as td:
            sb = _Sandbox(td)
            with mock.patch.dict(os.environ, sb.env):
                ok = {'version': 'v1.0.9', 'commit': SHA, 'channel': 'release'}
                ctl.apply_from_dev_dir(sb.release('v2', '# v2 home\n'), ok, root_prefix=str(sb.sb))
                bad = {'version': 'v1.1.0', 'commit': 'b' * 40, 'channel': 'release'}
                with mock.patch.dict(os.environ, {'TS_OTA_FORCE_HEALTH_FAIL': '1', 'TS_OTA_SKIP_HEALTH': '0'}):
                    st = ctl.apply_from_dev_dir(sb.release('v3', '# v3 home\n'), bad, root_prefix=str(sb.sb))
                self.assertTrue(st['rolled_back'])
                self.assertEqual(sb.home_live.read_text(encoding='utf-8'), '# v2 home\n')
                self.assertEqual(len(ota.list_ota_backups()), 1, 'only the snapshot of the good update is left')
                self.assertEqual(ota.load_ota_state()['skip']['commit'], 'b' * 40)
                self.assertFalse(ctl._pending_path().exists())


class TestR35OtaHealth(unittest.TestCase):
    def test_diagnose_output_is_parsed(self):
        ctl = _load_ctl()
        with tempfile.TemporaryDirectory() as td:
            sc = Path(td) / 'diag.sh'
            sc.write_text('#!/bin/bash\nprintf "[\\033[32mPASS\\033[0m] a\\n[\\033[33mWARN\\033[0m] w1\\n'
                          '[\\033[31mFAIL\\033[0m] f1\\n"\necho "诊断结果：1 个错误，1 个警告。"\nexit 1\n', encoding='utf-8')
            self.assertEqual(ctl._diagnose_issues(str(sc)), {'fails': {'f1'}, 'warns': {'w1'}})
            sc.write_text('#!/bin/bash\nexit 3\n', encoding='utf-8')
            self.assertIsNone(ctl._diagnose_issues(str(sc)))
            self.assertIsNone(ctl._diagnose_issues(str(Path(td) / 'missing.sh')))

    def test_only_new_problems_fail_the_update(self):
        ctl = _load_ctl()
        base = {'fails': set(), 'warns': {'未检测到 /dev/video0'}}
        new_fail = '系统服务/Socket 未运行: thinksmart-home.service'
        with mock.patch.object(ctl, '_no_systemd', return_value=False), \
                mock.patch.object(ctl, '_skip_health', return_value=False), \
                mock.patch.object(ctl, '_force_health_fail', return_value=False), \
                mock.patch.object(ctl.time, 'sleep'):
            with mock.patch.object(ctl, '_diagnose_issues', return_value={'fails': set(), 'warns': set(base['warns'])}):
                self.assertTrue(ctl._post_update_health_check({'home'}, base)[0])
            with mock.patch.object(ctl, '_diagnose_issues', return_value={'fails': {new_fail}, 'warns': set(base['warns'])}):
                ok, msg = ctl._post_update_health_check({'home'}, base)
                self.assertFalse(ok)
                self.assertIn('thinksmart-home.service', msg)
            later = [{'fails': set(), 'warns': {'未找到 qqmusic-bridge.json'}}, {'fails': set(), 'warns': set()}]
            with mock.patch.object(ctl, '_diagnose_issues', side_effect=later):
                self.assertTrue(ctl._post_update_health_check({'home'}, {'fails': set(), 'warns': set()})[0])
            with mock.patch.object(ctl, '_diagnose_issues', return_value={'fails': set(), 'warns': {'x'}}):
                self.assertFalse(ctl._post_update_health_check({'home'}, None)[0])
            with mock.patch.object(ctl, '_diagnose_issues', return_value=None):
                self.assertFalse(ctl._post_update_health_check({'home'}, base)[0])

    def test_sudoers_files_are_checked_with_visudo(self):
        ctl = _load_ctl()
        seen = []

        def run_cmd(cmd, timeout=20):
            seen.append(cmd)
            return 1, '', 'parse error'

        with tempfile.TemporaryDirectory() as td:
            dev = Path(td)
            sd = dev / 'configs' / 'etc' / 'sudoers.d'
            sd.mkdir(parents=True)
            (sd / 'thinksmart-x').write_text('this is not sudoers\n', encoding='utf-8')
            (sd / 'thinksmart-x.example').write_text('ignored\n', encoding='utf-8')
            with mock.patch.object(ctl.os, 'geteuid', return_value=0), \
                    mock.patch.object(ctl.shutil, 'which', side_effect=lambda name: '/usr/sbin/visudo' if name == 'visudo' else None), \
                    mock.patch.object(ctl, '_run_cmd', side_effect=run_cmd):
                with self.assertRaises(RuntimeError):
                    ctl._preflight_sudoers(dev)
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][:4], ['/usr/sbin/visudo', '-c', '-q', '-f'])
        self.assertTrue(seen[0][4].endswith('thinksmart-x'))


@unittest.skipUnless(IS_REPO, 'tools/sync_device.py is only in the repo')
class TestSyncDeviceFileList(unittest.TestCase):
    def test_leftover_copies_are_not_installed(self):
        """2026-12-11: two computers had changed the repo, and --diff wanted to install 11 Syncthing conflict copies."""
        spec = importlib.util.spec_from_file_location('sync_device_r35', DEV.parent / 'tools' / 'sync_device.py')
        sd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sd)
        mark = '.sync-conflict-20261211-064510-G6RNGJN'
        with tempfile.TemporaryDirectory() as td:
            dev = Path(td)
            for rel in ('xiaozhi-client/web/v2/app.js', 'home/web/study_tools.css', 'admin/web/index.html',
                        'system/bin/thinksmart_http.py', 'system/sbin/thinksmart-ota-ctl', 'tests/test_one.py',
                        'configs/systemd-system/thinksmart-home.service', 'xiaozhi-hub/main/xiaozhi-server/app.py'):
                p = dev / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('x', 'utf-8')
                p.with_name(p.stem + mark + p.suffix).write_text('old', 'utf-8')
                p.with_name('.DS_Store').write_text('x', 'utf-8')
            with mock.patch.object(sd, 'DEV_DIR', dev):
                names = [i['local_path'].relative_to(dev).as_posix() for i in sd.collect_module_files()]
        self.assertEqual([n for n in names if 'conflict' in n or n.endswith('.DS_Store')], [])
        for rel in ('xiaozhi-client/web/v2/app.js', 'home/web/study_tools.css', 'system/bin/thinksmart_http.py',
                    'system/sbin/thinksmart-ota-ctl', 'tests/test_one.py', 'xiaozhi-hub/main/xiaozhi-server/app.py'):
            self.assertIn(rel, names)


class TestR35NasErrors(unittest.TestCase):
    CFG = {'subsonic': {'enabled': True, 'url': 'http://192.168.9.20:4533', 'username': 'u', 'subsonic_password': 'pw'}}

    def test_unreachable_nas_is_an_error_not_an_empty_list(self):
        boom = RuntimeError('无法连接服务器：timed out /rest/getRandomSongs?u=me&t=tok123&s=salt456')
        with mock.patch.object(subsonic, '_api_get_json', side_effect=boom):
            tracks, err = subsonic.get_playlist_tracks_checked(self.CFG, 'subsonic:random')
            self.assertEqual(tracks, [])
            self.assertTrue(err)
            for secret in ('tok123', 'salt456', '=me'):
                self.assertNotIn(secret, err)
            self.assertEqual(subsonic.get_playlist_tracks(self.CFG, 'subsonic:random'), [])
        with mock.patch.object(subsonic, '_api_get_json', return_value={'randomSongs': {'song': [{'id': 's1', 'title': 'T'}]}}):
            tracks, err = subsonic.get_playlist_tracks_checked(self.CFG, 'subsonic:random')
        self.assertIsNone(err)
        self.assertEqual(tracks[0]['mid'], 'sub:s1')
        self.assertTrue(subsonic.get_playlist_tracks_checked({'subsonic': {'enabled': False}}, 'subsonic:random')[1])

    def test_music_api_reports_the_nas_error(self):
        src = QQ_PY.read_text(encoding='utf-8')
        m = re.search(r'\n    async def playlist_tracks\(req\):\n(.*?)\n    async def ', src, re.S)
        self.assertIsNotNone(m)
        body = m.group(1)
        self.assertIn('subsonic.get_playlist_tracks_checked', body)
        self.assertIn('status=502', body)


if __name__ == '__main__':
    unittest.main()

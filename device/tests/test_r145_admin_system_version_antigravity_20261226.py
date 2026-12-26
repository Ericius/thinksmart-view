#!/opt/thinksmart/client/current/.venv/bin/python
"""r145 (Antigravity, 2026-12-26): 后台设置列表「系统更新」显示设备实际 OTA 版本而非固定 v1.0.0。

根因：
1. /admin/api/settings 以前只读旧版 /var/lib/thinksmart-update/status.json（自维护版里没有 system.current），
   未读取 /var/lib/thinksmart-ota/installed.json 和 state.json；
2. 后台设置列表 cfgRowValue('update') 以前只显示 dv.update.client_current（1.0.0-self → v1.0.0），
   且检查了 _otaData 上不存在的 o.update_available（应检查 o.check.available）；
3. renderOta(d) 拿到最新 OTA 状态后没有刷新 renderCfgList()。
"""
from __future__ import annotations

import ast
import contextlib
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

THIS_DIR = Path(__file__).resolve().parent
if str(THIS_DIR) not in sys.path:
    sys.path.insert(0, str(THIS_DIR))

import test_r131_bubbles_search_claude_20261224 as r131  # noqa: E402

DEV = r131.DEV
IS_REPO = r131.IS_REPO
ADMIN_HTML = r131.PAGES['后台']
ADMIN_PY = DEV / 'admin' / 'thinksmart-admin.py' if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
OTA_MOD_DIR = DEV / 'system' / 'bin' if IS_REPO else Path('/usr/local/bin')
if str(OTA_MOD_DIR) not in sys.path:
    sys.path.insert(0, str(OTA_MOD_DIR))


def _load_ota_summary_helper():
    src = ADMIN_PY.read_text(encoding='utf-8')
    tree = ast.parse(src)
    fn = next(
        n for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name == '_read_ota_version_summary'
    )
    import thinksmart_ota as ts_ota

    def _read_json(path: Path, default):
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            return default

    ns = {
        'contextlib': contextlib,
        'Path': Path,
        '_ts_ota': ts_ota,
        '_env_path': lambda name, default: Path(os.environ.get(name, default)),
        'read_json': _read_json,
    }
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(ADMIN_PY), 'exec'), ns)
    return ns['_read_ota_version_summary']


class AdminSystemVersionFollowsDevice(unittest.TestCase):
    def test_backend_reads_ota_installed_and_validates_cached_check(self):
        helper = _load_ota_summary_helper()
        old_env = os.environ.get('THINKSMART_OTA_STATE_DIR')
        try:
            with tempfile.TemporaryDirectory() as td:
                os.environ['THINKSMART_OTA_STATE_DIR'] = td
                d = Path(td)
                # 1) 还没有 installed.json 时返回空字符串
                self.assertEqual(helper({}), ('', ''))

                # 2) 有 installed.json（v2.1.1），当前最新
                (d / 'installed.json').write_text(json.dumps({
                    'version': 'v2.1.1',
                    'commit': '4a3360f1e1d3f94f6f9375a5a9081fae63d63126',
                }), encoding='utf-8')
                (d / 'state.json').write_text(json.dumps({
                    'check': {
                        'available': False,
                        'local_version': 'v2.1.1',
                        'local_commit': '4a3360f1e1d3f94f6f9375a5a9081fae63d63126',
                        'version': 'v2.1.1',
                    },
                }), encoding='utf-8')
                self.assertEqual(helper({}), ('v2.1.1', ''))

                # 3) state.json 缓存了匹配当前版本的新版提示
                (d / 'state.json').write_text(json.dumps({
                    'check': {
                        'available': True,
                        'local_version': 'v2.1.1',
                        'local_commit': '4a3360f1e1d3f94f6f9375a5a9081fae63d63126',
                        'version': 'v2.2.0',
                    },
                }), encoding='utf-8')
                self.assertEqual(helper({}), ('v2.1.1', 'v2.2.0'))

                # 4) 升级到 v2.2.0 后，旧的 state.json（local_version 仍为 v2.1.1）不再误报有新版
                (d / 'installed.json').write_text(json.dumps({
                    'version': 'v2.2.0',
                    'commit': 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
                }), encoding='utf-8')
                self.assertEqual(helper({}), ('v2.2.0', ''))

                # 5) 兼容旧版 updater status.json 显式提供 system.current / system.available
                self.assertEqual(helper({'current': '0.2.1', 'available': '0.2.2'}), ('0.2.1', '0.2.2'))
        finally:
            if old_env is None:
                os.environ.pop('THINKSMART_OTA_STATE_DIR', None)
            else:
                os.environ['THINKSMART_OTA_STATE_DIR'] = old_env

        # 确认 _read_settings_sync 确实调用了 _read_ota_version_summary
        admin_src = ADMIN_PY.read_text(encoding='utf-8')
        self.assertIn('sys_cur, sys_avail = _read_ota_version_summary(sys_upd)', admin_src)

    def test_frontend_cfg_row_prefers_actual_system_version_and_ota_check(self):
        html = ADMIN_HTML.read_text(encoding='utf-8')
        fn_row = re.search(r'^function cfgRowValue\(id\) \{.*?^\}$', html, re.S | re.M).group(0)
        fn_ver = re.search(r'^const cfgVer = .*$', html, re.M).group(0)
        out = r131.run_js(self, '\n'.join([
            'let cfgState = null, _otaData = null;',
            'const fmtSize = n => String(n);',
            fn_ver,
            fn_row,
            r"""
            const out = globalThis.out = {};
            // 刚打开后台（未点进「系统更新」，_otaData 为空）：client_current 仍是 1.0.0-self，应显示实际 system_current v2.1.1
            cfgState = { device: { update: { client_current: '1.0.0-self', system_current: 'v2.1.1', system_available: '' } } };
            out.initial = cfgRowValue('update');

            // 后台缓存了有新版：应显示有新版 + 提醒标记
            cfgState = { device: { update: { client_current: '1.0.0-self', system_current: 'v2.1.1', system_available: 'v2.2.0' } } };
            out.cachedAvail = cfgRowValue('update');

            // 点进「系统更新」拿到最新 _otaData（已最新），应覆盖旧的 cachedAvail，显示新版本号
            _otaData = { installed: { version: 'v2.1.2' }, check: { available: false, version: 'v2.1.2' } };
            out.freshLatest = cfgRowValue('update');

            // 检查更新发现新版（_otaData.check.available === true），应显示有新版
            _otaData = { installed: { version: 'v2.1.2' }, check: { available: true, version: 'v2.2.0' } };
            out.freshAvail = cfgRowValue('update');

            // 无 OTA installed.json 的老环境兜底显示 client_current
            _otaData = null;
            cfgState = { device: { update: { client_current: '1.0.0-self', system_current: '', system_available: '' } } };
            out.fallback = cfgRowValue('update');
            """,
        ]))
        self.assertEqual(out['initial'], ['v2.1.1'])
        self.assertEqual(out['cachedAvail'], ['有新版', True])
        self.assertEqual(out['freshLatest'], ['v2.1.2'])
        self.assertEqual(out['freshAvail'], ['有新版', True])
        self.assertEqual(out['fallback'], ['v1.0.0'])

        # renderOta 刷新后必须同步重绘左侧/手机设置列表
        render_ota = re.search(r'^function renderOta\(d\) \{.*?^\}$', html, re.S | re.M).group(0)
        self.assertIn('renderCfgList();', render_ota)


if __name__ == '__main__':
    unittest.main(verbosity=1)

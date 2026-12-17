"""Regression tests for:
1. Colored ambient noises (white_noise / pink_noise / brown_noise) synthesizing distinct,
   acoustically accurate periodic stereo loops when pre-baked FLAC files are absent.
2. Admin Web UI 'btnRebootDevice' capturing e.currentTarget synchronously before
   `await confirmSheet(...)` so clicking '整机重启' actually dispatches reboot_device.
"""
from __future__ import annotations

import ast
import importlib.machinery
import importlib.util
import math
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import types
import unittest
from array import array as _array
from unittest import mock

import numpy as np

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
QQ_PATH = REPO_ROOT / 'device' / 'qqmusic' / 'thinksmart-qqmusic.py'
ADMIN_PY_PATH = REPO_ROOT / 'device' / 'admin' / 'thinksmart-admin.py'
ADMIN_HTML_PATH = REPO_ROOT / 'device' / 'admin' / 'web' / 'index.html'
MUSE_CTL_PATH = REPO_ROOT / 'device' / 'system' / 'sbin' / 'thinksmart-muse-ctl'
OTA_PATH = REPO_ROOT / 'device' / 'system' / 'bin' / 'thinksmart_ota.py'
GUIDE_8_PATH = REPO_ROOT / 'device' / 'configs' / 'etc' / 'musegadget' / 'device_guide.md'
GUIDE_10_PATH = REPO_ROOT / 'device' / 'hardware' / 'sd-x501f' / 'etc' / 'musegadget' / 'device_guide.md'


def _load_noise_ns():
    """Extract OUT_RATE + colored noise synthesis functions directly from AST (zero aiohttp/POSIX deps)."""
    tree = ast.parse(QQ_PATH.read_text(encoding='utf-8'), filename=str(QQ_PATH))
    want_assigns = {'OUT_RATE', '_SYNTH_NOISE_PRESETS'}
    want_funcs = {'_fallback_ambient_pcm', '_synth_ambient_pcm_for_play'}
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id in want_assigns for t in node.targets):
                selected.append(node)
        elif isinstance(node, ast.FunctionDef) and node.name in want_funcs:
            selected.append(node)
    mod_ast = ast.Module(body=selected, type_ignores=[])
    ns = {'math': math, '_array': _array, '_get_np': lambda: np}
    exec(compile(mod_ast, str(QQ_PATH), 'exec'), ns)
    return types.SimpleNamespace(**ns)


def _band_db(mono: np.ndarray, rate: int, lo: float, hi: float) -> float:
    spec = (np.abs(np.fft.rfft(mono)) ** 2) / len(mono)
    freqs = np.fft.rfftfreq(len(mono), d=1.0 / rate)
    mask = (freqs >= lo) & (freqs < hi)
    return float(10.0 * np.log10(np.mean(spec[mask]) + 1e-20))


class ColoredAmbientNoiseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qq = _load_noise_ns()

    def test_colored_noises_distinct_and_acoustically_ordered(self):
        q = self.qq
        raw = {}
        tilt = {}
        for name in ('white_noise', 'pink_noise', 'brown_noise'):
            pcm = q._fallback_ambient_pcm(name)
            self.assertEqual(len(pcm), q.OUT_RATE * 4 * 2 * 4)
            raw[name] = pcm
            arr = np.frombuffer(pcm, dtype=np.float32).reshape(-1, 2)
            self.assertTrue(np.all(np.isfinite(arr)))
            self.assertLessEqual(float(np.max(np.abs(arr))), 0.7001)
            # Stereo channels must be independent (uncorrelated)
            corr = float(np.corrcoef(arr[:, 0], arr[:, 1])[0, 1])
            self.assertLess(abs(corr), 0.05, f'{name} L/R correlation too high: {corr}')
            # Spectral tilt = (2k-8k dB) - (100-500 Hz dB)
            lo_db = _band_db(arr[:, 0], q.OUT_RATE, 100.0, 500.0)
            hi_db = _band_db(arr[:, 0], q.OUT_RATE, 2000.0, 8000.0)
            tilt[name] = hi_db - lo_db

        # Must NOT be byte-identical
        self.assertNotEqual(raw['white_noise'], raw['pink_noise'])
        self.assertNotEqual(raw['pink_noise'], raw['brown_noise'])
        self.assertNotEqual(raw['white_noise'], raw['brown_noise'])

        # White is nearly flat, pink drops ~12 dB over 4 octaves (-3 dB/oct),
        # brown drops ~24 dB over 4 octaves (-6 dB/oct).
        self.assertGreater(tilt['white_noise'], -3.0)
        self.assertLess(tilt['white_noise'], 2.0)
        self.assertLess(tilt['pink_noise'], tilt['white_noise'] - 8.0)
        self.assertLess(tilt['brown_noise'], tilt['pink_noise'] - 8.0)

    def test_playback_helper_uses_longer_loop_for_synth_noises(self):
        q = self.qq
        for name in ('white_noise', 'pink_noise', 'brown_noise'):
            pcm = q._synth_ambient_pcm_for_play(name)
            self.assertEqual(len(pcm), q.OUT_RATE * 8 * 2 * 4)
        self.assertEqual(len(q._synth_ambient_pcm_for_play('rain')), q.OUT_RATE * 4 * 2 * 4)


class AdminRebootBugfixTests(unittest.TestCase):
    def test_reboot_handler_captures_current_target_before_await(self):
        html = ADMIN_HTML_PATH.read_text(encoding='utf-8')
        m = re.search(
            r"\$\('btnRebootDevice'\)\.addEventListener\('click',\s*async\s*e\s*=>\s*\{(?P<body>.*?)\n\}\);",
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(m, 'btnRebootDevice click listener not found')
        body = m.group('body')
        idx_ct = body.find('e.currentTarget')
        idx_aw = body.find('await confirmSheet')
        self.assertGreaterEqual(idx_ct, 0)
        self.assertGreaterEqual(idx_aw, 0)
        self.assertLess(idx_ct, idx_aw, 'e.currentTarget MUST be captured before await confirmSheet')
        # Must not read e.currentTarget again after await
        self.assertNotIn('e.currentTarget', body[idx_aw:])

        # Sibling armTap handlers must not read e.currentTarget inside async callback
        for btn_id in ('btnRestartClientSvc', 'btnRestartHubSvc', 'btnClearFoDoubao', 'btnClearFoDeepseek', 'btnClearQwJwt'):
            sm = re.search(
                r"\$\('" + re.escape(btn_id) + r"'\)\.addEventListener\('click',(?P<blk>.*?)\n\}\);",
                html,
                re.DOTALL,
            )
            self.assertIsNotNone(sm, f'{btn_id} click listener not found')
            blk = sm.group('blk')
            async_idx = blk.find('async ()')
            self.assertGreater(async_idx, 0)
            self.assertNotIn('e.currentTarget', blk[async_idx:])

    def test_reboot_handler_executes_under_dom_current_target_reset(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node not available')
        html = ADMIN_HTML_PATH.read_text(encoding='utf-8')
        m = re.search(
            r"\$\('btnRebootDevice'\)\.addEventListener\('click',\s*(?P<fn>async\s*e\s*=>\s*\{.*?\n\})\);",
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(m)
        fn_src = m.group('fn')
        harness = (
            "const btn = { disabled: false };\n"
            "let apiCalls = [];\n"
            "let toasts = [];\n"
            "let resolveConfirm;\n"
            "const confirmSheet = () => new Promise(r => { resolveConfirm = r; });\n"
            "const api = async (path, opts) => { apiCalls.push({ path, opts }); return { ok: true, note: '已下发重启' }; };\n"
            "const toast = (m) => { toasts.push(m); };\n"
            f"const handler = {fn_src};\n"
            "const evt = { currentTarget: btn };\n"
            "const pending = handler(evt);\n"
            "evt.currentTarget = null;\n"
            "resolveConfirm(true);\n"
            "pending.then(() => {\n"
            "  if (apiCalls.length !== 1 || apiCalls[0].opts.json.action !== 'reboot_device') {\n"
            "    console.error('BAD API CALLS:', apiCalls);\n"
            "    process.exit(2);\n"
            "  }\n"
            "  if (btn.disabled !== false || toasts[0] !== '已下发重启') {\n"
            "    console.error('BAD STATE:', btn.disabled, toasts);\n"
            "    process.exit(3);\n"
            "  }\n"
            "  console.log('DOM_REBOOT_OK');\n"
            "}).catch(err => {\n"
            "  console.error('UNCAUGHT:', err);\n"
            "  process.exit(1);\n"
            "});\n"
        )
        proc = subprocess.run([node, '-e', harness], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, f'stderr={proc.stderr} stdout={proc.stdout}')
        self.assertIn('DOM_REBOOT_OK', proc.stdout)

    def test_admin_probe_client_idle_timeout_relaxed(self):
        src = ADMIN_PY_PATH.read_text(encoding='utf-8')
        m = re.search(r'async def _probe_client_idle\(self\).*?return False', src, re.DOTALL)
        self.assertIsNotNone(m)
        blk = m.group(0)
        self.assertIn("'/events?once=1&brief=1'", blk)
        self.assertNotIn('sock_read=0.6', blk)
        self.assertIn('total=2.5', blk)


class MusePerModelStorageQuotaTests(unittest.TestCase):
    @staticmethod
    def _load_script(name: str, path: pathlib.Path):
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
        assert spec is not None
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    def test_10in_uses_500mb_while_8in_keeps_1gb(self):
        if os.name == 'nt':
            # Extract hardware-quota helpers from AST on Windows (fcntl is POSIX-only)
            tree = ast.parse(MUSE_CTL_PATH.read_text(encoding='utf-8'), filename=str(MUSE_CTL_PATH))
            want_assigns = {'MUSE_STORAGE_BYTES', 'MUSE_STORAGE_BYTES_SDX501F'}
            want_funcs = {'_allow_env_overrides', '_env_or', '_default_storage_bytes', '_storage_bytes'}
            sel = [
                n for n in tree.body
                if (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in want_assigns for t in n.targets))
                or (isinstance(n, ast.FunctionDef) and n.name in want_funcs)
            ]
            fake_ota = types.SimpleNamespace(detect_hardware_model=lambda: 'cd-18781y')
            ns = {'os': types.SimpleNamespace(environ={}, geteuid=lambda: 1000), '_ota': fake_ota}
            exec(compile(ast.Module(body=sel, type_ignores=[]), str(MUSE_CTL_PATH), 'exec'), ns)
            self.assertEqual(ns['_storage_bytes'](), 1024 * 1024 * 1024)
            fake_ota.detect_hardware_model = lambda: 'sd-x501f'
            self.assertEqual(ns['_storage_bytes'](), 500 * 1024 * 1024)
            return

        ctl = self._load_script('ts_muse_ctl_r81', MUSE_CTL_PATH)
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(ctl._ota, 'detect_hardware_model', return_value='cd-18781y'):
                self.assertEqual(ctl._storage_bytes(), 1024 * 1024 * 1024)
            with mock.patch.object(ctl._ota, 'detect_hardware_model', return_value='sd-x501f'):
                self.assertEqual(ctl._storage_bytes(), 500 * 1024 * 1024)

        # Verify _shrink_quota_image truncates on success and preserves size on resize2fs failure
        with tempfile.TemporaryDirectory() as td:
            img = pathlib.Path(td) / 'storage.img'
            orig_sz = 32 * 1024 * 1024
            target = 16 * 1024 * 1024
            with img.open('wb') as f:
                f.truncate(orig_sz)
            cmds = []

            def ok_run(argv, timeout=30.0):
                cmds.append(list(argv))
                return types.SimpleNamespace(returncode=0, stdout='', stderr='')

            with mock.patch.object(ctl, '_find_sbin_tool', side_effect=lambda c: f'/usr/sbin/{c}'), \
                    mock.patch.object(ctl, '_run_cmd', side_effect=ok_run):
                ok, why = ctl._shrink_quota_image(img, target)
            self.assertTrue(ok, why)
            self.assertEqual(img.stat().st_size, target)
            self.assertEqual(len(cmds), 2)
            self.assertIn('e2fsck', cmds[0][0])
            self.assertIn('resize2fs', cmds[1][0])

            # When resize2fs fails (e.g. data > target), image must NOT be truncated
            with img.open('wb') as f:
                f.truncate(orig_sz)

            def fail_resize(argv, timeout=30.0):
                rc = 1 if 'resize2fs' in argv[0] else 0
                return types.SimpleNamespace(returncode=rc, stdout='', stderr='data too large')

            with mock.patch.object(ctl, '_find_sbin_tool', side_effect=lambda c: f'/usr/sbin/{c}'), \
                    mock.patch.object(ctl, '_run_cmd', side_effect=fail_resize):
                ok2, _ = ctl._shrink_quota_image(img, target)
            self.assertFalse(ok2)
            self.assertEqual(img.stat().st_size, orig_sz)

    def test_device_guide_overlay_500mb_on_10in_and_1gb_on_8in(self):
        ota = self._load_script('ts_ota_r81', OTA_PATH)
        self.assertTrue(GUIDE_8_PATH.is_file())
        self.assertTrue(GUIDE_10_PATH.is_file())
        raw10 = GUIDE_10_PATH.read_bytes()
        self.assertLessEqual(len(raw10), 4096)
        txt10 = raw10.decode('utf-8')
        self.assertIn('500 MiB', txt10)
        self.assertIsNone(re.search(r'(?<![0-9.])1 GiB\b', txt10))
        self.assertIn('1 GiB', GUIDE_8_PATH.read_text(encoding='utf-8'))

        m8 = {it['remote_path']: it for it in ota.collect_device_manifest(REPO_ROOT / 'device', hardware_model='cd-18781y')}
        m10 = {it['remote_path']: it for it in ota.collect_device_manifest(REPO_ROOT / 'device', hardware_model='sd-x501f')}
        g_rp = '/etc/musegadget/device_guide.md'
        self.assertIn('1 GiB', pathlib.Path(m8[g_rp]['local_path']).read_text(encoding='utf-8'))
        self.assertIn('500 MiB', pathlib.Path(m10[g_rp]['local_path']).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main(verbosity=1)

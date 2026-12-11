#!/opt/thinksmart-addons/venv/bin/python -B
"""2026-12-11 r53 regression suite: OTA API size/gzip limits & SMB vendor zipimport."""
from __future__ import annotations

import gzip
import importlib.machinery
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
IS_REPO = (TESTS_DIR.parent / 'home' / 'thinksmart-home.py').is_file()
DEV_DIR = TESTS_DIR.parent if IS_REPO else None
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
SYS_SBIN = (DEV_DIR / 'system' / 'sbin') if IS_REPO else Path('/usr/local/sbin')

if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))

import thinksmart_ota as ota  # noqa: E402
import thinksmart_smb_music as smbm  # noqa: E402


def _load_ota_ctl():
    ctl_path = str(SYS_SBIN / 'thinksmart-ota-ctl')
    loader = importlib.machinery.SourceFileLoader('ts_ota_ctl_r53', ctl_path)
    spec = importlib.util.spec_from_loader('ts_ota_ctl_r53', loader)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class _FakeResp:
    def __init__(self, body: bytes, *, status: int = 200, headers: dict[str, str] | None = None):
        self._buf = io.BytesIO(body)
        self.status = status
        self.headers = dict(headers or {})

    def read1(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class OtaCompareAndSmbZipTests(unittest.TestCase):
    def test_01_download_bytes_supports_gzip_and_guards_decompressed_bomb(self):
        ctl = _load_ota_ctl()
        self.assertGreaterEqual(ctl.MAX_API_BYTES, 4 * 1024 * 1024)
        self.assertGreaterEqual(ctl.MAX_COMPARE_BYTES, 16 * 1024 * 1024)

        url = 'https://api.github.com/repos/fubin0478/thinksmart-view/releases/latest'
        payload = json.dumps({'ok': True, 'pad': 'a' * 600}).encode('utf-8')
        gz_payload = gzip.compress(payload)
        seen_headers: list[dict[str, str]] = []

        class _Opener:
            def open(self, req, timeout=10):
                seen_headers.append(dict(req.header_items()))
                return _FakeResp(
                    gz_payload,
                    headers={'Content-Length': str(len(gz_payload)), 'Content-Encoding': 'gzip'},
                )

        with (
            mock.patch.object(ctl, '_build_routes', return_value=[(None, url)]),
            mock.patch.object(ctl.urllib.request, 'build_opener', return_value=_Opener()),
        ):
            out, code = ctl._download_bytes(url, {}, max_bytes=len(payload) + 64)
            self.assertEqual(code, 200)
            self.assertEqual(out, payload)
            self.assertEqual(seen_headers[-1].get('Accept-encoding'), 'gzip')

            # Decompressed bomb exceeding max_bytes must fail even when compressed bytes fit
            with self.assertRaisesRegex(RuntimeError, '接口响应体积超出限制'):
                ctl._download_bytes(url, {}, max_bytes=len(gz_payload) + 10)

    def test_02_check_remote_allows_large_compare_json_over_1_5mb(self):
        ctl = _load_ota_ctl()
        cur_sha = '1' * 40
        new_sha = '2' * 40
        big_compare = {
            'status': 'ahead',
            'files': [{'filename': f'f{i}.py', 'patch': '+' + ('x' * 8000)} for i in range(210)],
        }
        big_bytes = json.dumps(big_compare).encode('utf-8')
        self.assertGreater(len(big_bytes), 1_500_000)

        rel_bytes = json.dumps({
            'tag_name': 'v1.1.1',
            'name': 'v1.1.1 release',
            'body': 'notes',
            'published_at': '2026-12-11T00:00:00Z',
            'draft': False,
            'prerelease': False,
        }).encode('utf-8')
        commit_bytes = json.dumps({'sha': new_sha}).encode('utf-8')
        resp_map = {
            'https://api.github.com/repos/fubin0478/thinksmart-view/releases/latest': rel_bytes,
            'https://api.github.com/repos/fubin0478/thinksmart-view/commits/v1.1.1': commit_bytes,
            f'https://api.github.com/repos/fubin0478/thinksmart-view/compare/{cur_sha}...{new_sha}?per_page=1': big_bytes,
        }

        class _Opener:
            def open(self, req, timeout=10):
                raw = resp_map[req.full_url]
                return _FakeResp(raw, headers={'Content-Length': str(len(raw))})

        with (
            mock.patch.object(ctl.ota, 'load_installed_version', return_value={'version': 'v1.0.8', 'commit': cur_sha}),
            mock.patch.object(ctl, '_build_routes', side_effect=lambda u, _c: [(None, u)]),
            mock.patch.object(ctl.urllib.request, 'build_opener', return_value=_Opener()),
            mock.patch.object(ctl, '_is_skipped_release', return_value=False),
        ):
            chk = ctl._check_remote({'repo': 'fubin0478/thinksmart-view'})
        self.assertTrue(chk['ok'])
        self.assertTrue(chk['available'])
        self.assertEqual(chk['version'], 'v1.1.1')
        self.assertEqual(chk['commit'], new_sha)

    def test_03_smb_imports_pure_python_packages_from_zip_bundle(self):
        zip_path = SYS_BIN / 'thinksmart_smb_vendor.zip'
        self.assertTrue(zip_path.is_file(), f'missing {zip_path}')
        for mod_name in list(sys.modules):
            if mod_name == 'smbclient' or mod_name.startswith(('smbclient.', 'smbprotocol', 'spnego')):
                del sys.modules[mod_name]

        cleaned_path = [p for p in sys.path if 'vendor' not in p]
        try:
            with mock.patch.object(sys, 'path', cleaned_path):
                mod = smbm._import_smbclient()
                import smbprotocol  # noqa: F401
                import spnego  # noqa: F401
                self.assertIn('thinksmart_smb_vendor.zip', getattr(mod, '__file__', ''))
                self.assertIn('thinksmart_smb_vendor.zip', getattr(smbprotocol, '__file__', ''))
                self.assertIn('thinksmart_smb_vendor.zip', getattr(spnego, '__file__', ''))
        finally:
            for mod_name in list(sys.modules):
                if mod_name == 'smbclient' or mod_name.startswith(('smbclient.', 'smbprotocol', 'spnego')):
                    del sys.modules[mod_name]

    def test_04_zip_bundle_passes_ota_preflight_and_manifest(self):
        ctl = _load_ota_ctl()
        zip_src = SYS_BIN / 'thinksmart_smb_vendor.zip'
        self.assertTrue(zip_src.is_file())
        with tempfile.TemporaryDirectory() as td:
            dev_d = Path(td) / 'device'
            (dev_d / 'home').mkdir(parents=True)
            (dev_d / 'system' / 'bin').mkdir(parents=True)
            (dev_d / 'home' / 'thinksmart-home.py').write_text('#!/usr/bin/env python3\n', encoding='utf-8')
            (dev_d / 'system' / 'bin' / 'thinksmart_plugins.py').write_text('PLUGINS = {}\n', encoding='utf-8')
            shutil.copy2(zip_src, dev_d / 'system' / 'bin' / 'thinksmart_smb_vendor.zip')
            ctl._preflight_validate_tree(dev_d)
            items = ota.collect_device_manifest(dev_d)
        hit = [it for it in items if it['remote_path'] == '/usr/local/bin/thinksmart_smb_vendor.zip']
        self.assertEqual(len(hit), 1)
        self.assertEqual(hit[0]['mode'], 0o644)


if __name__ == '__main__':
    unittest.main(verbosity=1)

"""Exercise OTA routing and data checks offline, without installing anything."""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import io
import tarfile
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

CTL = Path(__file__).resolve().parents[1] / 'system/sbin/thinksmart-ota-ctl'
if not CTL.is_file():
    CTL = Path('/usr/local/sbin/thinksmart-ota-ctl')
loader = importlib.machinery.SourceFileLoader('mirror_test_ctl', str(CTL))
ctl = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(ctl)
ota = ctl.ota

REV = 'f' * 40
REPO = ota.DEFAULT_CONFIG['repo']
URL = f'https://codeload.github.com/{REPO}/tar.gz/{REV}'
FILES = {
    'device/home/thinksmart-home.py': b'home',
    'device/system/bin/thinksmart_plugins.py': b'plugins',
    'device/system/bin/thinksmart_ota.py': b'ota',
    'docs/note': b'text',
}


def tree():
    entries = []
    for name, body in FILES.items():
        digest = hashlib.sha1(f'blob {len(body)}\0'.encode() + body).hexdigest()
        entries.append({'path': name, 'type': 'blob', 'mode': '100644', 'sha': digest, 'size': len(body)})
    return {'tree': entries, 'sha': REV, 'truncated': False}


def archive(files=FILES):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w:gz') as tar:
        for name, data in files.items():
            entry = tarfile.TarInfo('release/' + name)
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    return out.getvalue()


def response(data, status=200, **headers):
    stream = io.BytesIO(data)
    stream.headers = headers
    stream.status = status
    return stream


class MirrorTests(unittest.TestCase):
    def setUp(self):
        self.stage = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(ctl, '_save_state'))
        self.api = self.enterContext(patch.object(ctl, '_fetch_github_json', return_value=tree()))
        self.http = self.enterContext(patch.object(ctl.urllib.request, 'build_opener')).return_value

    def test_only_known_choices_survive_save_and_partial_updates(self):
        path = self.stage / 'ota.json'
        self.assertEqual(ota.load_ota_config(path)['mirror'], '')
        for mode in ('auto', *ota.PACKAGE_MIRRORS, ''):
            self.assertIsNone(ota.save_ota_config({'mirror': mode}, path)[1])
            ota.save_ota_config({'auto_update': False}, path)
            self.assertEqual(ota.load_ota_config(path)['mirror'], mode)
        for bad in (True, 1, None, [], 'https://example.org', 'ghproxy.net/other', 'AUTO'):
            self.assertIsNone(ota.save_ota_config({'mirror': bad}, path)[0])
        path.write_text('{"mirror":"example.org"}')
        self.assertEqual(ota.load_ota_config(path)['mirror'], '')

    def test_mirror_cannot_handle_metadata_headers_redirects_or_other_repositories(self):
        host = ota.PACKAGE_MIRRORS[0]
        self.assertEqual(ctl._mirror_request_url(host, URL),
                         f'https://{host}/https://github.com/{REPO}/archive/{REV}.tar.gz')
        for url in (URL.replace(REV, 'main'), URL.replace(REPO, 'other/repo'), URL + '?a=b'):
            with self.assertRaises(RuntimeError):
                ctl._mirror_request_url(host, url)
        for params in ({}, {'dest_file': self.stage / 'pkg', 'headers': {'Accept': 'text/plain'}}):
            with self.assertRaises(RuntimeError):
                ctl._download_bytes(URL, {}, via=host, max_bytes=100, **params)
        with self.assertRaises(urllib.error.URLError):
            ctl._NoMirrorRedirect().redirect_request(None, None, 302, '', {}, 'https://example.org/')
        self.http.open.assert_not_called()

    def prepare(self, mode, responses):
        self.http.open.reset_mock()
        self.http.open.side_effect = responses
        with tempfile.TemporaryDirectory(dir=self.stage) as temp:
            root = ctl._prepare_package(URL, REV, {'mirror': mode, 'use_local_proxy': False}, Path(temp), None)
            got = {f.relative_to(root.parent).as_posix(): f.read_bytes() for f in root.parent.rglob('*') if f.is_file()}
            self.assertEqual(got, FILES)
        return [c.args[0].host for c in self.http.open.call_args_list]

    def test_disabled_uses_original_source_without_extra_api_call(self):
        self.assertEqual(self.prepare('', [response(archive())]), ['codeload.github.com'])
        self.api.assert_not_called()

    def test_disabled_does_not_shorten_the_existing_proxy_download_window(self):
        routes = [('http://127.0.0.1:7890', URL), (None, URL)]
        stream = response(b'')
        clock = [0]

        def read(_):
            clock[0] += 15
            return next(chunks)

        # Ten reads with no stalls. Direct GitHub is unavailable here.
        data = archive()
        chunks = iter([data[i:i+1] for i in range(9)] + [data[9:], b''])
        stream.read1 = read
        self.http.open.side_effect = [stream, TimeoutError()]
        with patch.object(ctl, '_build_routes', return_value=routes), \
                patch.object(ctl, 'time', SimpleNamespace(monotonic=lambda: clock[0])):
            ctl._prepare_package(URL, REV, {'mirror': ''}, self.stage, None)
        self.http.open.assert_called_once()

    def test_auto_fails_over_without_installing_partial_files(self):
        self.assertEqual(self.prepare('auto', [TimeoutError(), response(archive())]), list(ota.PACKAGE_MIRRORS))
        self.assertEqual(self.api.call_args.args[0],
                         f'https://api.github.com/repos/{REPO}/git/trees/{REV}?recursive=1')
        self.assertEqual(self.prepare('auto', [response(b'<html>'), response(b'\x1f\x8bxxx'), response(archive())]),
                         [*ota.PACKAGE_MIRRORS, 'codeload.github.com'])

    def test_no_usable_inventory_skips_both_mirrors(self):
        for bad in (TimeoutError(), dict(tree(), truncated=True), dict(tree(), sha='0' * 40),
                    dict(tree(), tree=[]), dict(tree(), tree=tree()['tree'] * 2)):
            self.api.side_effect = [bad]
            self.assertEqual(self.prepare('auto', [response(archive())]), ['codeload.github.com'])

    def test_wrong_data_extra_or_missing_file_uses_clean_github_download(self):
        host = ota.PACKAGE_MIRRORS[-1]
        for files in ({**FILES, 'docs/note': b'edit'}, {**FILES, 'device/fake.py': b'extra'},
                      {k: v for k, v in FILES.items() if k != 'docs/note'}):
            self.assertEqual(self.prepare(host, [response(archive(files)), response(archive())]),
                             [host, 'codeload.github.com'])

    def test_no_route_left_propagates_failure(self):
        with self.assertRaises(RuntimeError):
            self.prepare('auto', [TimeoutError()] * 3)

    def test_fallback_reserves_time_for_direct_and_reports_final_source(self):
        progress = Mock()
        routes = [('http://127.0.0.1:7890', URL), (None, URL)]
        self.http.open.side_effect = [TimeoutError(), TimeoutError(), response(archive())]
        with patch.object(ctl, '_build_routes', return_value=routes) as build, \
                patch.object(ctl, '_receive_package', wraps=ctl._receive_package) as receive:
            ctl._prepare_package(URL, REV, {'mirror': ota.PACKAGE_MIRRORS[0]}, self.stage, progress)
        build.assert_called_once()
        self.assertEqual(len(receive.call_args_list), 3)
        deadlines = [call.args[5] for call in receive.call_args_list]
        self.assertGreater(deadlines[-1] - deadlines[-2], 700)
        self.assertEqual(progress.call_args.args[-1], 'GitHub')


class ReceiveTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'package'
        self.opener = Mock()
        self.request = urllib.request.Request(URL)
        self.headers = {'Content-Length': '8', 'Accept-Ranges': 'bytes', 'ETag': '"one"'}
        self.rest = {'Content-Length': '4', 'Content-Range': 'bytes 4-7/8', 'ETag': '"one"'}
        self.body = b'\x1f\x8babcdef'

    def receive(self, *replies):
        self.opener.open.side_effect = replies
        ctl._receive_package(self.opener, self.request, self.path, 100, 8, ctl.time.monotonic() + 90, None)

    def test_resume_requires_correct_range_and_same_object(self):
        self.receive(response(self.body[:4], **self.headers), response(self.body[4:], 206, **self.rest))
        self.assertEqual(self.request.get_header('Range'), 'bytes=4-')
        self.assertEqual(self.request.get_header('If-range'), '"one"')
        self.assertEqual(self.path.read_bytes(), self.body)
        for field, value in [('ETag', '"two"'), ('Content-Range', 'bytes 0-3/8'), ('Content-Length', '3')]:
            with self.assertRaises(RuntimeError):
                self.receive(response(self.body[:4], **self.headers),
                             response(self.body[4:], 206, **{**self.rest, field: value}))

    def test_full_response_after_interruption_overwrites_old_bytes(self):
        self.receive(response(self.body[:4], **self.headers), response(self.body))
        self.assertEqual(self.path.read_bytes(), self.body)

    def test_weak_etag_never_resumes(self):
        with self.assertRaises(RuntimeError):
            self.receive(response(self.body[:4], **dict(self.headers, ETag='W/"one"')))
        self.opener.open.assert_called_once()

    def test_unknown_length_network_failure_is_not_an_eof(self):
        resp = response(b'')
        resp.read1 = Mock(side_effect=[self.body, TimeoutError()])
        with self.assertRaises(TimeoutError):
            self.receive(resp)

    def test_slow_active_download_and_deadline(self):
        # 19.5 MB at 42 KiB/s takes over seven minutes, without a socket stall.
        for limit in (120, 900):
            self.check_speed(limit)

    def check_speed(self, limit):
        clock = [0]
        stream = response(b'')
        chunk = b'\x1f\x8b' + bytes(42 * 1024 - 2)

        def read(_):
            clock[0] += 1
            return chunk if clock[0] <= 455 else b''

        stream.read1 = read
        self.opener.open.return_value = stream
        with patch.object(ctl, 'time', SimpleNamespace(monotonic=lambda: clock[0])):
            params = (self.opener, self.request, self.path, ctl.MAX_TAR_BYTES, 25, limit, None)
            if limit == 120:
                with self.assertRaises(TimeoutError):
                    ctl._receive_package(*params)
            else:
                ctl._receive_package(*params)
                self.assertEqual(self.path.stat().st_size, 455 * len(chunk))

"""Exercise request cancellation and bounded reads without network, devices or real data."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest import mock

from test_r152_media_memory import photos, service


def request(*parts):
    async def chunks(_):
        for part in parts:
            if isinstance(part, Exception):
                raise part
            yield part
    return NS(headers={}, query={}, content_length=None, content=NS(iter_chunked=chunks))


class MemoryAudit(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        with mock.patch.dict(os.environ, {k: tmp.name for k in (
                'ADMIN_STATE', 'ADMIN_HOME_STATE', 'STATE_DIRECTORY', 'HOME_SHARE')}):
            cls.admin = service('admin')
            cls.home = service('home')
        for name in ('admin', 'home'):
            cls.addClassCleanup(sys.modules.pop, 'r152_' + name, None)

    async def check_cancel(self, queued):
        a = self.admin
        owner = NS()
        gate = threading.Event()
        loop = asyncio.get_running_loop()
        started = asyncio.Event()
        calls = []

        def ingest(raw, **kwargs):
            calls.append(raw)
            loop.call_soon_threadsafe(started.set)
            if not gate.wait(5):
                raise RuntimeError('worker timeout')
            return {}

        plugin = NS(MAX_RAW_UPLOAD_BYTES=4, PhotoError=photos.PhotoError, ingest_photo_bytes=ingest,
                    get_library_summary=lambda _: dict(storage={}, albums=[], rev=1))
        with ThreadPoolExecutor(max_workers=2) as pool, mock.patch.object(a, '_ADM_PHOTO_POOL', pool), \
                mock.patch.object(a, '_ts_photos', plugin), mock.patch.object(a, '_require_photos_plugin'):
            try:
                if queued:
                    pool.submit(gate.wait, 5)
                    pool.submit(gate.wait, 5)
                first = asyncio.create_task(a.Admin.upload_photo(owner, request(b'1')))
                if queued:
                    await asyncio.sleep(0)  # submit before cancellation
                else:
                    await asyncio.wait_for(started.wait(), 2)
                self.assertTrue(owner._photo_upload_sem.locked())
                first.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await asyncio.wait_for(first, 1)
                self.assertEqual(owner._photo_upload_sem.locked(), not queued)
                next_req = request(b'2')
                read = next_req.content.iter_chunked = mock.Mock(wraps=next_req.content.iter_chunked)
                second = asyncio.create_task(a.Admin.upload_photo(owner, next_req))
                await asyncio.sleep(0)
                self.assertEqual(read.call_count, int(queued))
            finally:
                gate.set()
            self.assertEqual((await asyncio.wait_for(second, 2)).status, 200)
            self.assertEqual(calls, [b'2'] if queued else [b'1', b'2'])
            self.assertEqual(owner._photo_upload_sem._value, 1)
            for error, status in [(b'12345', 413), (ConnectionError(), 400)]:
                with self.assertRaises(a.ApiError) as exc:
                    await a.Admin.upload_photo(owner, request(error))
                self.assertEqual(exc.exception.status, status)
                self.assertEqual(owner._photo_upload_sem._value, 1)

    async def test_cancel_during_ingest(self):
        await self.check_cancel(False)

    async def test_cancel_before_ingest(self):
        await self.check_cancel(True)

    async def test_stream_boundaries(self):
        a, h = self.admin, self.home
        for parts in [(), (b'abc',), (b'a', b'', b'bc'), (bytearray(b'a'), b'bc')]:
            for fn in (a.read_limited, a.read_resp_bounded):
                raw = await fn(request(*parts), 3)
                self.assertIs(type(raw), bytes)
                self.assertEqual(raw, b''.join(parts))
            self.assertEqual(await h._read_bounded(request(*parts).content, 3), b''.join(parts))
        for fn, status in [(a.read_limited, 413), (a.read_resp_bounded, 502)]:
            with self.assertRaises(a.ApiError) as exc:
                await fn(request(b'abc', b'd'), 3)
            self.assertEqual(exc.exception.status, status)
        with self.assertRaises(a.ApiError) as exc:
            await a.read_limited(request(b'a', ConnectionError()), 3)
        self.assertEqual(exc.exception.status, 400)
        content = request(b'ab', b'cdef', AssertionError('read past limit')).content
        self.assertEqual(await h._read_bounded(content, 3), b'abcd')

    def test_file_cap_and_growth_after_stat(self):
        h = self.home
        p = self.root / 'data'
        for size in (0, 1, 65536, 131073):
            raw = b'x' * size
            p.write_bytes(raw)
            self.assertEqual(h._read_regular_bytes(p, size), raw)
        with self.assertRaises(OSError):
            h._read_regular_bytes(p, 100)
        with mock.patch.object(h.os, 'fstat', return_value=NS(st_mode=p.stat().st_mode, st_size=1)):
            with self.assertRaises(OSError):
                h._read_regular_bytes(p, 65536)

    def test_archive_roundtrip_and_digest(self):
        a = self.admin
        files = {'home/a.json': b'{}', 'home/b.db': b'x' * 393217, 'home/c': b''}
        specs = [dict(arc=k, module='home', label='test', kind='raw', scopes=['sanitized']) for k in files]
        with mock.patch.object(a, '_backup_specs', return_value=specs), \
                mock.patch.object(a, '_read_spec_export_bytes', side_effect=lambda s: files[s['arc']]):
            raw, manifest = a.build_backup_archive()
            with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tf:
                self.assertEqual(tf.getnames(), ['BACKUP_MANIFEST.json', *files])
            inspected, data = a.inspect_backup_archive(raw)
            self.assertEqual(inspected, manifest)
            data.pop('BACKUP_MANIFEST.json')
            self.assertEqual(data, files)
            with mock.patch.object(a, 'MAX_BACKUP_UNPACK_BYTES', 300000):
                with self.assertRaises(a.ApiError) as exc:
                    a.inspect_backup_archive(raw)
                self.assertEqual(exc.exception.status, 413)
            with mock.patch.object(a.hashlib, 'sha256') as digest:
                digest.return_value.hexdigest.return_value = 'bad'
                with self.assertRaisesRegex(a.ApiError, 'SHA256'):
                    a.inspect_backup_archive(raw)

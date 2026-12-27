"""Bounded media buffers, camera teardown and theme revalidation. No hardware, albums or network."""
from __future__ import annotations

import asyncio
import gzip
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from aiohttp.test_utils import make_mocked_request
from PIL import Image, ImageOps

DEV = Path(__file__).resolve().parents[1]
HERE = DEV / 'system/bin' if (DEV / 'system/bin').is_dir() else Path('/usr/local/bin')
sys.path.insert(0, str(HERE))
import thinksmart_photos as photos


def service(name):
    filename = f'thinksmart-{name}.py'
    spec = importlib.util.spec_from_file_location(f'r152_{name}', DEV / name / filename if HERE.parent == DEV / 'system' else HERE / filename)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class Streams(unittest.TestCase):
    def test_prefetch_keeps_only_requested_rows(self):
        rows = [{'id': f'{i:012x}', 'remote_ref': f'photo-{i}'} for i in range(2000)]
        wanted = {rows[0]['id'], rows[1999]['id']}
        index = {'nas': {'protocol': 'smb'}, 'photos': rows}
        with mock.patch.object(photos, '_read_index_unlocked', return_value=index):
            selected, nas = photos._photo_records(Path('unused'), wanted)
        self.assertEqual(set(selected), wanted)
        self.assertIs(selected[rows[0]['id']], rows[0])
        self.assertEqual(nas, index['nas'])

    def test_webdav_boundary_and_probe(self):
        for count, probe, truncated, closed in [(8, False, False, False), (9, False, True, True),
                                                 (9, True, False, True), (6, True, False, False)]:
            with self.subTest(size=count, probe=probe):
                body = io.BytesIO(b'x' * count)
                response = SimpleNamespace(status=200, will_close=False, read=body.read, isclosed=lambda: body.tell() == count)
                conn = mock.Mock(sock=None)
                conn.getresponse.return_value = response
                client = photos._WebDavSession({})
                client._open_conn = lambda *_: conn
                status, raw, short = client.request('GET', 'https://album.invalid/test', max_bytes=8, partial_ok=probe)
                self.assertEqual((status, raw, short, conn.close.called), (200, b'x' * min(8, count), truncated, closed))
                self.assertIs(type(raw), bytes)
                self.assertEqual(body.tell(), min(8, count) if probe else count)

    def test_smb_limit_before_write(self):
        limit = (1 << 18) + 5
        with mock.patch.object(photos, 'MAX_RAW_UPLOAD_BYTES', limit):
            smb = SimpleNamespace(open_file=lambda *a, **kw: io.BytesIO(b'x' * limit))
            self.assertEqual(photos._smb_read_file(smb, 'test', {}), b'x' * limit)
            smb.open_file = lambda *a, **kw: io.BytesIO(b'x' * (limit + 1))
            with self.assertRaises(photos.PhotoError) as err:
                photos._smb_read_file(smb, 'test', {})
            self.assertEqual(err.exception.status, 413)


class MediaMemory(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = root = Path(tmp.name)
        with mock.patch.dict(os.environ, {k: str(root) for k in ('TUTOR_STATE', 'ADMIN_STATE', 'ADMIN_HOME_STATE',
                                                               'STATE_DIRECTORY', 'HOME_SHARE')}):
            cls.t = service('tutor')
            cls.a = service('admin')
            cls.h = service('home')
        for name in ('tutor', 'admin', 'home'):
            cls.addClassCleanup(sys.modules.pop, 'r152_' + name, None)

    async def test_upload_immutable_and_streaming_limits(self):
        a, t = self.a, self.t
        async def chunks(size):
            for block in (b'ab', b'', b'c'):
                yield block

        request = SimpleNamespace(content=SimpleNamespace(iter_chunked=chunks), headers={}, query={}, content_length=None)
        backend = SimpleNamespace(MAX_RAW_UPLOAD_BYTES=3, PhotoError=photos.PhotoError,
                                  ingest_photo_bytes=mock.Mock(return_value={}),
                                  get_library_summary=lambda _: dict(storage={}, albums=[], rev=1))
        with mock.patch.object(a, '_ts_photos', backend), mock.patch.object(a, '_require_photos_plugin'):
            obj = SimpleNamespace()
            await a.Admin.upload_photo(obj, request)
            raw = backend.ingest_photo_bytes.call_args.args[0]
            self.assertIs(type(raw), bytes)
            self.assertEqual(raw, b'abc')
            backend.MAX_RAW_UPLOAD_BYTES = 2
            with self.assertRaises(a.ApiError) as err:
                await a.Admin.upload_photo(obj, request)
            self.assertEqual(err.exception.status, 413)
            backend.ingest_photo_bytes.assert_called_once()
        self.assertEqual(await t._read_resp_bounded(request, 3), b'abc')
        with self.assertRaises(ValueError):
            await t._read_resp_bounded(request, 2)
        reader = asyncio.StreamReader()
        reader.feed_data(b'abcdef')
        reader.feed_eof()
        with self.assertRaises(ValueError):
            await t._read_resp_bounded(SimpleNamespace(content=reader), 4)

    def test_exif_alpha_crop_and_pencil(self):
        t = self.t
        src = Image.linear_gradient('L').resize((98, 76))
        rgba = Image.new('RGBA', src.size, (221, 77, 52, 0))
        rgba.putalpha(src)
        self.assertIs(t._pil_upright(rgba), rgba)
        for fn, matte in [(t._pil_to_rgb_white, (255, 255, 255)), (photos._to_rgb, (16, 18, 26))]:
            expected = Image.new('RGB', rgba.size, matte)
            expected.paste(rgba, mask=src)
            self.assertEqual(fn(rgba).tobytes(), expected.tobytes())
        for orientation in range(1, 9):
            exif = Image.Exif()
            exif[274] = orientation
            buf = io.BytesIO()
            rgba.save(buf, format='PNG', exif=exif)
            data = buf.getvalue()
            with Image.open(io.BytesIO(data)) as raw:
                self.assertEqual(t._pil_upright(raw).tobytes(), ImageOps.exif_transpose(raw).tobytes())
            def process():
                return (t._prep_dictation_jpeg_sync(data, max_side=80, pencil_boost=True),
                        t._ensure_compact_vision_jpeg_sync(data, max_side=64),
                        t.PhoneStudioManager._pil_enhance_jpeg_sync(data, dict(x=.1, y=.1, w=.8, h=.6), 90))
            with mock.patch.object(t, '_pil_upright', ImageOps.exif_transpose):
                reference = process()
            self.assertEqual(reference, process())
            self.assertEqual(photos._transcode_photo_bytes(data)[2:4], (76, 98) if orientation > 4 else (98, 76))

    async def test_camera_split_start_and_late_frame(self):
        camera = self.t.UVCCameraManager.__new__(self.t.UVCCameraManager)
        jpg = b'\xff\xd8' + b'j' * 1536 + b'\xff\xd9'
        for stopped in (False, True):
            chunks = iter([b'garbage\xff', jpg[1:] + jpg, b''])
            async def read(_size):
                if stopped:
                    camera._stream_proc = None
                return next(chunks)

            proc = SimpleNamespace(stdout=SimpleNamespace(read=read), kill=mock.Mock(), wait=mock.AsyncMock())
            camera._raw_stream_seq, camera._stream_proc, camera._frame_ev = 0, proc, None
            camera._raw_stream_jpg = None
            await camera._stream_reader_loop(proc, 'test')
            self.assertEqual(camera._raw_stream_seq, 0 if stopped else 2)
            self.assertEqual(camera._raw_stream_jpg, None if stopped else jpg)

    async def test_lazy_theme_304_no_read_and_no_stale_asset(self):
        h = self.h
        path = self.root / 'vista.js'
        path.write_bytes(b'a' * 4096)
        app = h.make_app()

        async def get(encoding='gzip', etag=''):
            req = make_mocked_request('GET', '/vista.js', headers={'Accept-Encoding': encoding, 'If-None-Match': etag}, app=app)
            return await (await app.router.resolve(req)).handler(req)

        first = await get()
        self.assertEqual(gzip.decompress(first.body), path.read_bytes())
        gz = first.headers['ETag']
        with mock.patch.object(h.gzip, 'compress', side_effect=AssertionError('unexpected gzip')):
            plain = await get('identity', gz)
            self.assertEqual(plain.body, path.read_bytes())
            self.assertNotEqual(plain.headers['ETag'], gz)
            with mock.patch.object(h.os, 'read', side_effect=AssertionError('unexpected read')):
                for encoding, tag in [('identity', plain.headers['ETag']), ('gzip', gz)]:
                    hit = await get(encoding, tag)
                    self.assertEqual((hit.status, hit.headers['Vary'], hit.headers['ETag']), (304, 'Accept-Encoding', tag))
        path.write_bytes(b'different')
        fresh = await get(etag=gz)
        self.assertEqual((fresh.status, fresh.body), (200, b'different'))
        path.unlink()
        path.symlink_to(self.root / 'other')
        with self.assertRaises(h.web.HTTPNotFound):
            await get(etag=gz)

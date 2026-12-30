#!/opt/thinksmart-addons/venv/bin/python
"""2026-12-30 Claude（r145）：音乐页改成四个并排的来源，加一个全屏播放页。

后台
- 页面拆成的小文件由 thinksmart_music_ui 按名单发出去：压缩过的、没变就答 304，名单以外的一律 404；
- /api/music/find 一次搜完：家里的歌在前，QQ音乐和网易云轮流排，同一首只出现一次；哪边没回应就说哪边，
  别的照样给；没登录网易云时不去问它；/api/music/search 的答法一个字没改（Muse 和小智在用）。

页面这一边在 test_r145_music_page。

全部用假数据：不连网、不出声、不碰在跑的服务。
"""
from __future__ import annotations

import asyncio
import gzip
import importlib.util
import json
import logging
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.dont_write_bytecode = True

try:
    from aiohttp.test_utils import TestClient, TestServer
except Exception:  # pragma: no cover
    TestClient = TestServer = None

HERE = Path(__file__).resolve().parent
DEV = HERE.parent
IN_REPO = (DEV / 'qqmusic' / 'thinksmart-qqmusic.py').is_file()
BIN = (DEV / 'system/bin') if IN_REPO else Path('/usr/local/bin')
WEB = (DEV / 'qqmusic/web') if IN_REPO else Path('/usr/local/share/thinksmart-qqmusic')
SERVICE = (DEV / 'qqmusic/thinksmart-qqmusic.py') if IN_REPO else Path('/usr/local/bin/thinksmart-qqmusic.py')
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def song(title: str, artist: str, mid: str = '', **more):
    return {'mid': mid or f'm-{title}', 'title': title, 'artist': artist, 'album': '', 'duration': 200, **more}


def setUpModule():
    logging.disable(logging.CRITICAL)


def tearDownModule():
    logging.disable(logging.NOTSET)


class SmallFilesTest(unittest.TestCase):
    """The page's own small files, by name only."""

    def setUp(self):
        self.ui = load('r145_music_ui', BIN / 'thinksmart_music_ui.py')

    def test_every_file_the_page_asks_for_is_served(self):
        import re
        page = (WEB / 'index.html').read_text(encoding='utf-8')
        asked = set(re.findall(r'<(?:script src|link rel="stylesheet" href)="/([\w.]+)"', page))
        self.assertLessEqual(set(self.ui.WEB_FILES), asked)
        self.assertEqual(asked - set(self.ui.WEB_FILES) - {'netease_ui.js'}, set())
        for name in self.ui.WEB_FILES:
            hit = self.ui.read_web_file(name)
            self.assertIsNotNone(hit, name)
            self.assertEqual(gzip.decompress(hit['gz']), hit['raw'])
            self.assertEqual(hit['raw'], (WEB / name).read_bytes())

    def test_only_names_on_the_list_and_no_links(self):
        for name in ('', 'index.html', 'kiosk_overlay.js', '../index.html', 'sources.js/', '/etc/passwd'):
            self.assertIsNone(self.ui.read_web_file(name), name)
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / 'secret').write_text('x')
            os.symlink(d / 'secret', d / 'sources.js')
            with mock.patch.object(self.ui, 'WEB_DIRS', (d,)):
                self.assertIsNone(self.ui.read_web_file('sources.js'))

    def test_a_new_file_on_disk_is_picked_up_without_a_restart(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / 'sources.css'
            f.write_text('a{}')
            with mock.patch.object(self.ui, 'WEB_DIRS', (Path(td),)):
                one = self.ui.read_web_file('sources.css')
                self.assertIs(self.ui.read_web_file('sources.css'), one)
                new = f.with_suffix('.new')
                new.write_text('b{}')
                os.replace(new, f)
                two = self.ui.read_web_file('sources.css')
            self.assertEqual((one['raw'], two['raw']), (b'a{}', b'b{}'))
            self.assertNotEqual(one['etag'], two['etag'])

    def test_merging_keeps_the_song_at_home_and_takes_turns(self):
        own = [song('晴天', '甲', is_local=True)]
        qq = [song('晴 天', '甲', 'q1'), song('月光', '乙/丙', 'q2'), song('月光', '丁', 'q3')]
        ne = [song('月光', '丙、乙', 'ne:1'), song('江水', '戊', 'ne:2'), None, song('远山', '己', 'ne:3')]
        got = [t['mid'] for t in self.ui.merge_tracks(own, qq, ne)]
        self.assertEqual(got, ['m-晴天', 'ne:1', 'ne:2', 'q3', 'ne:3'])
        self.assertEqual([t['mid'] for t in self.ui.merge_tracks([], [{'mid': 'x'}, {'mid': 'y'}])], ['x', 'y'], 'songs without a title are never taken for the same one')


@unittest.skipUnless(TestClient, 'aiohttp is needed')
class FindTest(unittest.IsolatedAsyncioTestCase):
    """The real music service, asked over HTTP; the four places it asks are stand-ins."""

    async def asyncSetUp(self):
        self.td = tempfile.TemporaryDirectory()
        with mock.patch.dict(os.environ, {'QQMUSIC_CFG_DIR': self.td.name}):
            self.m = load('r145_qqmusic', SERVICE)
        self.asked: list = []
        self.qq = [song(f'QQ{i}', '甲', f'q{i}') for i in range(3)]
        self.ne = [song(f'NE{i}', '乙', f'ne:{i}', is_netease=True) for i in range(3)]
        self.loc = [song('家里的歌', '丙', url='/m/1.flac', is_local=True)]
        self.nas = {'subsonic': [song('柜子里的歌', '丁', 'sub:1', is_subsonic=True)]}
        self.signed_in = True
        self.active: list = []
        m = self.m

        def qq(fn, *a):
            self.asked.append(('qq', *a))
            return self.qq if isinstance(self.qq, tuple) else (self.qq, '')

        def ne(q, limit, page):
            self.asked.append(('ne', q, limit, page))
            if callable(self.ne):
                return self.ne()
            return {'ok': True, 'tracks': self.ne, 'page': page, 'has_more': False}

        def nas(cfg, q, limit, offset):
            sid = cfg['id']
            self.asked.append((sid, q, limit, offset))
            got = self.nas[sid]
            return ([], got) if isinstance(got, str) else (got, '')

        self.patches = [
            mock.patch.object(m, '_qq_checked', qq),
            mock.patch.object(m, 'search_local', lambda q='', limit=50: list(self.loc)),
            mock.patch.object(m, 'load_config', lambda *a, **k: {}),
            mock.patch.object(m.subsonic, 'extract_all_sources', lambda cfg: {s: {'id': s} for s in m.subsonic.SOURCE_ORDER}),
            mock.patch.object(m.subsonic, 'is_subsonic_active', lambda c, **k: isinstance(c, dict) and c.get('id') in self.active),
            mock.patch.object(m.subsonic, 'search_songs', lambda c, q, lim, off=0, t=0: list(self.nas[c['id']]) if not isinstance(self.nas[c['id']], str) else []),
            mock.patch.object(m.subsonic, 'search_songs_checked', nas),
            mock.patch.object(m.subsonic, 'is_away', lambda c: isinstance(self.nas.get(c.get('id')), str)),
            mock.patch.object(m.subsonic, 'public_subsonic_config', lambda c, **k: {'name': '柜子'}),
            mock.patch.object(m._ts_ne, 'search_http', ne),
            mock.patch.object(m._ts_ne, 'is_logged_in', lambda: self.signed_in),
        ]
        for p in self.patches:
            p.start()
        self.cli = TestClient(TestServer(m.make_app()))
        await self.cli.start_server()

    async def asyncTearDown(self):
        await self.cli.close()
        for p in self.patches:
            p.stop()
        self.td.cleanup()

    async def find(self, **body):
        r = await self.cli.post('/api/music/find', json={'query': '歌', **body})
        return r.status, await r.json()

    async def test_files_and_pages_over_http(self):
        r = await self.cli.get('/sources.js', headers={'Accept-Encoding': 'gzip'})
        self.assertEqual((r.status, r.headers['Content-Type'], r.headers['Content-Encoding']), (200, 'application/javascript; charset=utf-8', 'gzip'))
        self.assertEqual(await r.read(), (WEB / 'sources.js').read_bytes())
        again = await self.cli.get('/sources.js', headers={'Accept-Encoding': 'gzip', 'If-None-Match': r.headers['ETag']})
        self.assertEqual(again.status, 304)
        plain = await self.cli.get('/sources.css', headers={'Accept-Encoding': 'identity'})
        self.assertEqual((plain.status, plain.headers['Content-Type'], plain.headers.get('Content-Encoding')), (200, 'text/css; charset=utf-8', None))
        self.assertEqual((await self.cli.get('/search_ui.py')).status, 404)

    async def test_everything_at_once(self):
        self.active = ['subsonic']
        st, r = await self.find(limit=20)
        self.assertEqual(st, 200)
        self.assertEqual([t['mid'] for t in r['tracks']], ['m-家里的歌', 'sub:1', 'q0', 'ne:0', 'q1', 'ne:1', 'q2', 'ne:2'])
        self.assertNotIn('away', r)
        self.assertIn(('ne', '歌', 20, 1), self.asked)

    async def test_who_did_not_answer_is_said_and_the_rest_is_still_there(self):
        self.ne = lambda: {'ok': False, 'tracks': [], 'error': 'x'}
        st, r = await self.find()
        self.assertEqual((st, r['away'], len(r['tracks'])), (200, ['网易云'], 4))
        self.qq, self.ne = ([], '连不上 QQ 音乐'), [song('NE0', '乙', 'ne:0')]
        st, r = await self.find()
        self.assertEqual((st, r['away'], [t['mid'] for t in r['tracks']]), (200, ['QQ 音乐'], ['m-家里的歌', 'ne:0']))
        self.loc = []
        st, r = await self.find()
        self.assertEqual((st, r['away'], [t['mid'] for t in r['tracks']]), (200, ['QQ 音乐'], ['ne:0']), 'only NetEase answered')
        self.ne = lambda: {'ok': False, 'tracks': [], 'error': 'x'}
        st, r = await self.find()
        self.assertEqual((st, r['ok'], r['error']), (502, False, '连不上 QQ 音乐'), 'nobody answered: not “nothing found”')

    async def test_a_slow_or_broken_netease_holds_nobody_up(self):
        self.ne = lambda: time.sleep(1.2) or {'ok': True, 'tracks': []}
        with mock.patch.object(self.m._ts_ui, 'NE_TIMEOUT_S', .1):
            t0 = time.monotonic()
            st, r = await self.find()
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual((st, r['away'], len(r['tracks'])), (200, ['网易云'], 4))

        def boom():
            raise OSError('x')
        self.ne = boom
        st, r = await self.find()
        self.assertEqual((st, r['away']), (200, ['网易云']))

    async def test_without_a_netease_account_it_is_not_asked(self):
        self.signed_in = False
        st, r = await self.find()
        self.assertEqual((st, 'away' in r), (200, False))
        self.assertFalse([a for a in self.asked if a[0] == 'ne'])
        st, r = await self.find(source='ne')
        self.assertEqual((st, r['login']), (200, 'ne'))

    async def test_one_place_only(self):
        st, r = await self.find(source='ne', page=2)
        self.assertEqual((st, [t['mid'] for t in r['tracks']], self.asked), (200, ['ne:0', 'ne:1', 'ne:2'], [('ne', '歌', 30, 2)]))
        self.asked.clear()
        st, r = await self.find(source='qq')
        self.assertEqual((st, [t['mid'] for t in r['tracks']], [a[0] for a in self.asked]), (200, ['q0', 'q1', 'q2'], ['qq']))

    async def test_local_means_the_machine_and_every_cupboard(self):
        self.active, self.nas = ['subsonic', 'smb'], {'subsonic': [song('A', '甲', 'sub:1', is_subsonic=True)], 'smb': '共享文件夹没有回应'}
        st, r = await self.find(source='local')
        self.assertEqual((st, [t['mid'] for t in r['tracks']]), (200, ['m-家里的歌', 'sub:1']))
        self.assertFalse([a for a in self.asked if a[0] in ('qq', 'ne')], 'local never leaves the house')
        self.loc, self.nas['subsonic'] = [], []
        st, r = await self.find(source='local')
        self.assertEqual((st, r['error']), (502, '共享文件夹没有回应'), 'nothing found while one place is away is not “no such song”')

    async def test_odd_questions(self):
        for body in ({'query': ''}, {'query': '   '}, {'query': None}):
            r = await self.cli.post('/api/music/find', json=body)
            self.assertEqual((r.status, (await r.json())['tracks']), (200, []))
        self.assertEqual(self.asked, [])
        await self.find(limit='x', page=True, source='电台')
        self.assertIn(('ne', '歌', 30, 1), self.asked)
        self.asked.clear()
        await self.find(limit=9999, page=-3)
        self.assertIn(('ne', '歌', 60, 1), self.asked)

    async def test_the_old_search_answers_as_before(self):
        r = await self.cli.post('/api/music/search', json={'query': '歌', 'limit': 5})
        d = await r.json()
        self.assertEqual((r.status, d['source'], [t['mid'] for t in d['tracks']]), (200, 'all', ['m-家里的歌', 'q0', 'q1', 'q2']))
        self.assertFalse([a for a in self.asked if a[0] == 'ne'])


class InstallTest(unittest.TestCase):
    @unittest.skipUnless(IN_REPO, 'needs the repository')
    def test_new_files_reach_every_kind_of_install(self):
        root = DEV.parent
        sys.path.insert(0, str(root / 'tools'))
        self.addCleanup(sys.path.remove, str(root / 'tools'))
        sync, ota = load('r145_sync', root / 'tools/sync_device.py'), load('r145_ota', BIN / 'thinksmart_ota.py')
        want = {'/usr/local/bin/thinksmart_music_ui.py'} | {f'/usr/local/share/thinksmart-qqmusic/{n}' for n in load('r145_ui_names', BIN / 'thinksmart_music_ui.py').WEB_FILES}
        for hw in ('cd-18781y', 'sd-x501f'):
            for entries in (sync.collect_module_files(hardware_model=hw), ota.collect_device_manifest(DEV, hardware_model=hw)):
                have = {m['remote_path']: m['mode'] for m in entries}
                self.assertEqual({p: have.get(p) for p in want}, {p: 0o644 for p in want})
        only_music = {m['remote_path'] for m in sync.collect_module_files(['qqmusic'])}
        self.assertLessEqual(want, only_music, 'installing the music module alone brings the helper along')
        self.assertEqual((root / 'device/install.sh').read_text(encoding='utf-8').count('|thinksmart_music_ui.py)'), 2)


if __name__ == '__main__':
    unittest.main()

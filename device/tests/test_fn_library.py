"""Offline fnOS library regression. No account, network stream, audio output or persistent prefs."""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

DEV = Path(__file__).resolve().parents[1]
if (DEV / 'system/bin').is_dir():
    sys.path.insert(0, str(DEV / 'system/bin'))
else:
    sys.path.insert(0, '/usr/local/bin')
import thinksmart_fn_library as lib
import thinksmart_fn_queue as fq
import thinksmart_fnmusic as fn
import thinksmart_subsonic as ss


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.sub = dict(name='样本', protocol='fnmusic', url='http://127.0.0.1:9',
                        username='offline', subsonic_password='offline', enabled=True)
        self.total = 213
        self.calls = []
        self.missing = set()
        self.errors = set()
        self.start, self.resume = threading.Event(), threading.Event()
        self.delayed = 0
        fn.clear_caches()
        saved = random.getstate()
        random.seed(152)
        self.addCleanup(random.setstate, saved)
        self.addCleanup(fn.clear_caches)
        p = patch.object(fn, '_api', self.fetch)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.resume.set)

    def fetch(self, sub, method, path, params, **kwargs):
        if path == '/playlist/list':
            return {'list': []}
        assert (method, path) == ('GET', '/track/list')
        n, size = params['page'], params['size']
        self.calls.append((n, size))
        if self.delayed == n:
            self.start.set()
            self.resume.wait(2)
        if n in self.errors:
            raise TimeoutError('timeout')
        start = (n - 1) * size
        return {'total': self.total, 'list': [
            {'guid': str(i), 'title': sub['username'] + str(i), 'accessStatus': int(i in self.missing),
             'isCue': i == 1, 'album': {'guid': 'a1'}, 'duration': 150000}
            for i in range(start + 1, min(start+size, self.total) + 1)]}

    def get(self, key):
        t, err = ss.get_playlist_tracks_checked(self.sub, 'fnmusic:' + key)
        self.assertIsNone(err)
        return t

    def test_wall_and_pages(self):
        ls, err = fn.get_playlists(self.sub)
        self.assertIsNone(err)
        self.assertIn('fnmusic:all', [x['id'] for x in ls])
        self.assertEqual(self.calls, [])
        for n in (0, 1, 80, 100, 199, 200, 201, 213, 1000, 1001, 100000):
            self.total = n
            fn.clear_caches()
            a = self.get('all')
            self.assertEqual(len(a), min(n, lib.SIZE))
            p = max(1, (n + lib.SIZE - 1) // lib.SIZE)
            b = self.get('all:' + str(p))
            self.assertEqual(b.info['total'], n)
            self.assertFalse(b.info['more'])
            if n:
                self.assertEqual(b[-1]['mid'], 'fn:' + str(n))
                self.assertTrue(a[0]['is_cue'])
                self.assertEqual(a[0]['album_id'], 'a1')
        self.assertTrue(ss.get_playlist_tracks_checked(self.sub, 'fnmusic:all:-1')[1])

    def test_refresh_abandons_old_fetch_preserves_scope(self):
        self.delayed = 1
        token = lib.scope(self.sub)
        old = lib._fetch(self.sub, token, 1, 100, 2)
        self.assertTrue(self.start.wait(1))
        self.delayed = 0
        fn.get_playlists(self.sub, force=True)
        current = self.get('all')
        self.assertEqual(current.info['scope'], token)
        self.resume.set()
        old.result(timeout=2)
        self.assertEqual(self.calls, [(1, 100), (1, 100)])
        self.assertEqual(self.get('all'), current)
        self.assertEqual(len(self.calls), 2)

    def test_adjacent_random_batches(self):
        for count in (95, 160, 213, 300, 301, 321, 401, 999, 100003):
            fn.clear_caches()
            self.total = count
            last = set()
            for _ in range(30):
                batch = {t['mid'] for t in self.get('random')}
                self.assertEqual(len(batch), 80)
                if last:
                    self.assertEqual(len(batch & last), max(0, 160 - count), count)
                last = batch

    def test_very_large_library_tail_remains_fair(self):
        self.total = 321
        hits = 0
        for _ in range(480):
            hits += any(t['mid'] == 'fn:321' for t in self.get('random'))
        self.assertLess(abs(hits / 480 - 80 / 321), .055)
        self.total = 2**31 - 1
        fn.clear_caches()
        self.calls.clear()
        for _ in range(20):
            self.assertEqual(len(self.get('random')), 80)
        self.assertTrue(any(n * size > 10**9 for n, size in self.calls))
        self.assertLessEqual(len(self.calls), 61)
        self.assertLessEqual(len(lib._cache), 6)

    def test_deadline_falls_back_to_usable_first_page(self):
        def stalled(sub, method, path, params, **kw):
            if params['size'] == 40:
                self.resume.wait(2)
            return self.fetch(sub, method, path, params, **kw)

        self.total = 100000
        self.get('all')
        with patch.object(fn, '_api', stalled):
            try:
                started = time.monotonic()
                rows = lib.sample(self.sub, .055)
                self.assertLess(time.monotonic() - started, .6)
                self.assertEqual(len({x['mid'] for x in rows}), 80)
                self.assertTrue(all(int(x['subsonic_id']) <= 100 for x in rows))
                with lib._lock:
                    jobs = list(lib._pending.values())
            finally:
                self.resume.set()
        for job in jobs:
            job.result(2)

    def test_distribution(self):
        tail = 0
        for _ in range(500):
            a = self.get('random')
            self.assertEqual(len({t['mid'] for t in a}), 80)
            self.assertEqual(a.info['total'], 213)
            tail += sum(int(t['subsonic_id']) > 200 for t in a)
        self.assertLess(abs(tail / (500 * 13) - 80 / 213), 0.026)
        self.assertEqual(len(self.calls), 3)

    def test_large_library_and_cache_isolation(self):
        self.total = 100003
        for _ in range(50):
            a = self.get('random')
            self.assertEqual(len(a), 80)
            self.assertGreater(len({(int(t['subsonic_id']) - 1) // 200 for t in a}), 1)
            self.assertLessEqual(len(lib._cache), lib.MAX_PAGES)
        self.assertLessEqual(len(self.calls), 151)
        a = self.get('all')
        self.sub['username'] = 'other'
        b = self.get('all')
        self.assertNotEqual(a.info['scope'], b.info['scope'])
        self.assertNotEqual(a[0]['title'], b[0]['title'])
        self.assertTrue(all(size <= 100 for _, size in self.calls))

    def test_no_stale_reply_after_clear(self):
        self.delayed = 1
        result = []
        task = threading.Thread(target=lambda: result.append(fn.get_playlist_tracks_checked(self.sub, 'all')))
        task.start()
        self.assertTrue(self.start.wait(1))
        fn.clear_caches()
        self.resume.set()
        task.join(2)
        self.assertTrue(result[0][1])
        self.assertFalse(lib._cache)

    def test_restricted_tracks_timeouts_and_copy(self):
        self.missing.update((1, 2, 6))
        self.errors.add(2)
        a = self.get('random')
        self.assertEqual(len(a), 80)
        self.assertTrue(all(int(t['subsonic_id']) not in self.missing for t in a))
        self.calls.clear()
        self.assertTrue(fn.get_playlist_tracks_checked(self.sub, 'all:2')[1])
        self.errors.clear()
        page = self.get('all:2')
        page[0]['title'] = 'changed'
        self.assertEqual(self.get('all:2')[0]['title'], 'offline101')
        self.assertEqual(self.calls.count((2, 100)), 2)

    def test_coalesced_read(self):
        self.delayed = 1
        results = []
        tasks = [threading.Thread(target=lambda: results.append(self.get('all'))) for _ in range(5)]
        for task in tasks:
            task.start()
        self.start.wait(1)
        self.resume.set()
        for task in tasks:
            task.join(2)
        self.assertEqual(len(results), 5)
        self.assertEqual(self.calls, [(1, 100)])


class PlaybackTests(unittest.TestCase):
    setUpLibrary = LibraryTests.setUp
    fetch = LibraryTests.fetch

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        service = DEV/'qqmusic/thinksmart-qqmusic.py'
        if not service.exists():
            service = Path('/usr/local/bin/thinksmart-qqmusic.py')
        with patch.dict(os.environ, QQMUSIC_CFG_DIR=cls.tmp.name):
            spec = importlib.util.spec_from_file_location('fn_queue_test', service)
            cls.m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.m)
        cls.m._yield_airplay_audio_if_active = lambda: None
        cls.m._usb_mounted = lambda: False

    def setUp(self):
        self.setUpLibrary()
        self.e = self.m.QQMusicEngine()
        for key in ('_pause_bluetooth_if_streaming', '_send_aec_flush', '_start_current_track',
                    '_abort_preview', 'save_session', '_save_session_safe', '_sleep_session_end'):
            setattr(self.e, key, lambda *a, **kw: None)

    def begin(self, n=1, shuffle=False):
        w, tracks, idx = fq._begin(self.e, lambda: {'fnmusic': self.sub},
                                   {'page': (n-1)//lib.SIZE + 1, 'mid': None if shuffle else f'fn:{n}',
                                    'scope': lib.scope(self.sub), 'shuffle': shuffle})
        result = self.e.play_tracks(tracks, idx, force_loop=True, fn_window=w)
        self.assertTrue(result['ok'], result)

    def number(self):
        return int(self.e.queue[self.e.index]['subsonic_id'])

    def eof(self):
        self.e._advance_on_eof(self.e._gen)

    def test_sequence_and_shuffle(self):
        self.total = 1001
        for shuffle in (False, True):
            self.begin(shuffle=shuffle)
            got = []
            for _ in range(self.total):
                self.assertLessEqual(len(self.e.queue), 200)
                got.append(self.number())
                self.eof()
            wanted = list(range(1, self.total+1))
            self.assertEqual(sorted(got) if shuffle else got, wanted)
            if shuffle:
                self.assertNotEqual(got[-1], self.number())
            else:
                self.assertEqual(got[0], self.number())
            self.assertLessEqual(len(lib._cache), lib.MAX_PAGES)

    def test_new_shuffle_at_each_wrap(self):
        self.total = 100
        self.begin(shuffle=True)
        order = [t['mid'] for t in self.e.queue]
        self.e.index = self.total - 1
        self.eof()
        following = [t['mid'] for t in self.e.queue]
        self.assertCountEqual(order, following)
        self.assertNotEqual(order, following)
        self.assertNotEqual(order[-1], following[0])

    def test_changed_account_drops_prefetch(self):
        self.begin(100)
        fq.warm_locked(self.e)
        self.e._fn_window.ahead.result(2)
        self.sub['username'] = 'changed'
        self.eof()
        self.assertTrue(self.e.paused)
        self.assertEqual(100, self.number())

    def test_controls_and_song_timer(self):
        self.begin(200)
        self.assertTrue(self.e.control('next')['ok'])
        self.assertEqual(201, self.number())
        self.assertTrue(self.e.control('prev')['ok'])
        self.assertEqual(200, self.number())
        self.e.play_mode = 'single'
        self.eof()
        self.assertEqual(200, self.number())
        self.e.play_mode = 'loop'
        self.e.sleep_mode, self.e.sleep_tracks_left = 'tracks', 1
        self.eof()
        self.assertTrue(self.e.paused)
        self.assertEqual(201, self.number())

    def test_refresh_invalidates_warmed_page_and_retries(self):
        self.begin(100)
        fq.warm_locked(self.e)
        self.e._fn_window.ahead.result(2)
        self.missing.add(101)
        fn.get_playlists(self.sub, force=True)
        self.eof()
        self.assertEqual(102, self.number())
        self.assertEqual(self.calls.count((2, 100)), 2)

    def test_restore_keeps_order_and_never_fetches_at_startup(self):
        with tempfile.TemporaryDirectory() as d, patch.object(
                self.m, 'SESSION_PATH', Path(d)/'session.json'), patch.object(
                self.m, 'load_config', lambda: {'fnmusic': self.sub}):
            for shuffle in (False, True):
                self.total = 630
                fn.clear_caches()
                self.begin(shuffle=shuffle)
                w = self.e._fn_window
                self.e.index = len(self.e.queue) - 1
                expected = w.following(1, [x['mid'] for x in self.e.queue])[1][0]['mid']
                self.e._save_session_locked()
                data = json.loads(self.m.SESSION_PATH.read_text())
                self.assertNotIn('offline', str(data['fn_cursor']))
                self.assertNotIn(w.token, str(data))
                fn.clear_caches()
                self.calls.clear()
                self.e._load_session()
                self.assertTrue(self.e.paused)
                self.assertEqual(self.calls, [])
                self.e.paused = False
                self.eof()
                self.assertEqual(self.e.current_track()['mid'], expected)
                data['fn_cursor']['at'] = -1
                self.assertIsNone(fq.restore_cursor(self.e, data, self.m.load_config))
                other = lambda: {'fnmusic': dict(self.sub, username='someone-else')}
                self.e._save_session_locked()
                self.assertIsNone(fq.restore_cursor(self.e, json.loads(self.m.SESSION_PATH.read_text()), other))

    def test_backlogged_play_cannot_override_voice(self):
        req = {'scope': lib.scope(self.sub)}
        reservation = fq._reserve(self.e)
        self.e.play_tracks([{'mid': 'new', 'title': 'new'}])
        with self.assertRaises(ValueError):
            fq._begin(self.e, lambda: {'fnmusic': self.sub}, req, reservation)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.e.current_track()['mid'], 'new')

    def test_slow_page_never_overrides_a_new_queue(self):
        self.begin(100)
        self.delayed = 2
        t = threading.Thread(target=self.eof)
        t.start()
        self.assertTrue(self.start.wait(1))
        st = time.monotonic()
        self.e.play_tracks([{'title': 'other', 'mid': 'other'}])
        self.assertLess(time.monotonic() - st, 0.5)
        self.resume.set()
        t.join(2)
        self.assertEqual(self.e.current_track()['mid'], 'other')
        self.assertIsNone(self.e._fn_window)

    def test_failed_page_pauses_instead_of_wrapping_and_next_retries(self):
        self.begin(100)
        self.errors.add(2)
        self.eof()
        self.assertTrue(self.e.paused)
        self.assertEqual(100, self.number())
        self.errors.clear()
        self.assertTrue(self.e.control('next')['ok'])
        self.assertEqual(101, self.number())

    def test_skip_restricted_page_and_wrap(self):
        self.missing.update(range(101, 201))
        self.begin(100)
        self.eof()
        self.assertEqual(self.number(), 201)
        self.begin(213)
        self.eof()
        self.assertEqual(self.number(), 1)
        self.e.control('prev')
        self.assertEqual(self.number(), 213)

    def test_stale_intent_cannot_replace_new_selection(self):
        req = {'scope': lib.scope(self.sub)}
        w, tracks, idx = fq._begin(self.e, lambda: {'fnmusic': self.sub}, req)
        self.begin(152)
        self.assertFalse(self.e.play_tracks(tracks, idx, fn_window=w)['ok'])
        self.assertEqual(self.number(), 152)


if __name__ == '__main__':
    unittest.main()

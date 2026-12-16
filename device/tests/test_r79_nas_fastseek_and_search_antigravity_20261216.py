"""R79 regression tests: NAS FLAC fastseek + short_seek_size, 180s pause keepalive, search timeout & CJK S2T/T2S fallback."""
from __future__ import annotations

import importlib.machinery
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'home' / 'thinksmart-home.py').is_file()
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
QQM_PY = (DEV_DIR / 'qqmusic' / 'thinksmart-qqmusic.py') if IS_REPO else Path('/usr/local/bin/thinksmart-qqmusic.py')
PLAY_MUSIC_PY = (
    (DEV_DIR / 'xiaozhi-hub' / 'main' / 'xiaozhi-server' / 'plugins_func' / 'functions' / 'play_music.py')
    if IS_REPO
    else Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/plugins_func/functions/play_music.py')
)
if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))


def _load_script(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class NasFastSeekAndSearchTests(unittest.TestCase):
    def setUp(self):
        self.ss = _load_script('thinksmart_subsonic_r79', SYS_BIN / 'thinksmart_subsonic.py')
        self.fnm = _load_script('thinksmart_fnmusic_r79', SYS_BIN / 'thinksmart_fnmusic.py')
        self.smbm = _load_script('thinksmart_smb_music_r79', SYS_BIN / 'thinksmart_smb_music.py')

    def test_01_cjk_s2t_table_integrity_and_music_conversions(self):
        ss = self.ss
        pairs = ss._CJK_ST_PAIRS
        self.assertGreater(len(pairs), 200)
        simp_chars = [p[0] for p in pairs]
        trad_chars = [p[1] for p in pairs]
        for p in pairs:
            self.assertEqual(len(p), 2, repr(p))
            self.assertNotEqual(p[0], p[1], repr(p))
        self.assertEqual(len(simp_chars), len(set(simp_chars)), 'duplicate simplified char')
        self.assertEqual(len(trad_chars), len(set(trad_chars)), 'duplicate traditional char')

        self.assertEqual(ss.to_traditional_query('容易受伤的女人'), '容易受傷的女人')
        self.assertEqual(ss.to_traditional_query('周杰伦'), '周杰倫')
        self.assertEqual(ss.to_traditional_query('张学友 刘德华 陈奕迅 粤语精选'), '張學友 劉德華 陳奕迅 粵語精選')
        self.assertEqual(ss.to_simplified_query('容易受傷的女人'), '容易受伤的女人')
        self.assertEqual(ss.query_cjk_fallback('容易受伤的女人'), '容易受傷的女人')
        self.assertEqual(ss.query_cjk_fallback('容易受傷的女人'), '容易受伤的女人')
        self.assertEqual(ss.query_cjk_fallback('Hello 123'), '')

    def test_02_subsonic_and_fnmusic_zero_hit_cjk_fallback(self):
        ss = self.ss
        fnm = self.fnm
        sub_cfg = {
            'enabled': True,
            'protocol': 'subsonic',
            'url': 'http://192.168.50.10:4533',
            'username': 'demo',
            'subsonic_password': 'pw',
            'name': 'NAS音乐',
        }

        calls: list[str] = []

        def fake_sub_api(_sub, ep, params=None, timeout=5.0):
            q = (params or {}).get('query', '')
            calls.append(q)
            if q == '容易受傷的女人':
                return {'searchResult3': {'song': [{'id': 's1', 'title': '容易受傷的女人', 'artist': '王菲', 'duration': 260, 'suffix': 'flac'}]}}
            return {'searchResult3': {'song': []}}

        with mock.patch.object(ss, '_api_get_json', side_effect=fake_sub_api):
            trks, err = ss.search_songs_checked(sub_cfg, '容易受伤的女人', limit=10)
        self.assertIsNone(err)
        self.assertEqual(len(trks), 1)
        self.assertEqual(trks[0]['title'], '容易受傷的女人')
        self.assertEqual(calls, ['容易受伤的女人', '容易受傷的女人'])

        # Primary hit must NOT issue a second fallback call
        calls.clear()
        with mock.patch.object(ss, '_api_get_json', side_effect=fake_sub_api):
            trks2, err2 = ss.search_songs_checked(sub_cfg, '容易受傷的女人', limit=10)
        self.assertIsNone(err2)
        self.assertEqual(len(trks2), 1)
        self.assertEqual(calls, ['容易受傷的女人'])

        # fnMusic zero-hit CJK fallback
        fn_cfg = {
            'enabled': True,
            'protocol': 'fnmusic',
            'url': 'http://192.168.50.10:5666',
            'username': 'demo',
            'subsonic_password': 'pw',
            'name': '飞牛音乐',
        }
        fn_calls: list[str] = []

        def fake_fn_api(_sub, _method, _path, params=None, timeout=5.0):
            q = (params or {}).get('q', '')
            fn_calls.append(q)
            if q == '容易受傷的女人':
                return {'list': [{'guid': 'g1', 'title': '容易受傷的女人', 'artists': [{'name': '王菲'}], 'duration': 260}]}
            return {'list': []}

        with mock.patch.object(fnm, '_api', side_effect=fake_fn_api), \
                mock.patch.object(fnm, '_subsonic_helpers', return_value=ss):
            ftrks, ferr = fnm.search_songs_checked(fn_cfg, '容易受伤的女人', limit=10)
        self.assertIsNone(ferr)
        self.assertEqual(len(ftrks), 1)
        self.assertEqual(ftrks[0]['title'], '容易受傷的女人')
        self.assertEqual(fn_calls, ['容易受伤的女人', '容易受傷的女人'])

    def test_03_smb_search_matches_simplified_and_traditional_seamlessly(self):
        smbm = self.smbm
        t_trad = smbm._Track()
        t_trad.tid, t_trad.rel, t_trad.size = 't1', '王菲/容易受傷的女人.flac', 28000000
        t_trad.title, t_trad.artist, t_trad.album = '容易受傷的女人', '王菲', 'More Faye Wong'
        t_trad.cover, t_trad.lrc, t_trad.duration = '', '', 260
        t_simp = smbm._Track()
        t_simp.tid, t_simp.rel, t_simp.size = 't2', '周杰伦/爱在西元前.flac', 25000000
        t_simp.title, t_simp.artist, t_simp.album = '爱在西元前', '周杰伦', '范特西'
        t_simp.cover, t_simp.lrc, t_simp.duration = '', '', 234
        idx = smbm._Index()
        idx.tracks = [t_trad, t_simp]
        idx.by_id = {'t1': t_trad, 't2': t_simp}
        with mock.patch.object(smbm, '_subsonic_helpers', return_value=self.ss):
            hits1 = smbm._search(idx, '容易受伤的女人')
            hits2 = smbm._search(idx, '愛在西元前')
            hits3 = smbm._search(idx, '周杰倫')
        self.assertEqual([h.tid for h in hits1], ['t1'])
        self.assertEqual([h.tid for h in hits2], ['t2'])
        self.assertEqual([h.tid for h in hits3], ['t2'])

    def test_04_ffmpeg_nas_fastseek_and_short_seek_and_cue_safety(self):
        src = QQM_PY.read_text(encoding='utf-8')
        self.assertIn("'-short_seek_size', '262144'", src)
        self.assertIn("if input_seek > 0 and cue_duration <= 0:", src)
        self.assertIn("cmd.extend(['-fflags', '+fastseek'])", src)
        self.assertIn("180.0 if is_subsonic else 45.0", src)
        self.assertIn("subsonic.search_songs, src_cfgs[s], q_raw, per_src_lim, 0, 5.5", src)

        try:
            qqm = _load_script('thinksmart_qqmusic_r79', QQM_PY)
        except (ImportError, OSError):
            return

        captured_cmds: list[list[str]] = []

        def fake_popen(cmd, **_kw):
            captured_cmds.append(list(cmd))
            raise RuntimeError('stop-after-capture')

        def run_case(track: dict, seek_sec: float, *, cue_start: float = 0.0, cue_duration: float = 0.0) -> list[str]:
            captured_cmds.clear()
            eng = object.__new__(qqm.QQMusicEngine)
            eng._lock = qqm.threading.RLock()
            eng._gen = 1
            eng._starting_gen = 1
            eng.index = 0
            eng.queue = [dict(track)]
            eng.playing = True
            eng.paused = False
            eng.ducked = False
            eng._proc = None
            eng._pacat = None
            eng._advance_on_eof = lambda *_a, **_k: None
            with mock.patch.object(qqm.subprocess, 'Popen', side_effect=fake_popen):
                eng._decode_worker(1, dict(track), seek_sec, ticket='tk1', cue_start=cue_start, cue_duration=cue_duration)
            self.assertEqual(len(captured_cmds), 1)
            return captured_cmds[0]

        base_nas = {'mid': 'sub:1', 'title': '17岁', 'is_subsonic': True, 'subsonic_id': '1', 'url': 'subsonic://1', 'quality': 'FLAC 无损'}
        cmd_seek = run_case(base_nas, 120.0)
        idx_i = cmd_seek.index('-i')
        self.assertIn('-short_seek_size', cmd_seek[:idx_i])
        self.assertEqual(cmd_seek[cmd_seek.index('-short_seek_size') + 1], '262144')
        self.assertIn('-fflags', cmd_seek[:idx_i])
        self.assertEqual(cmd_seek[cmd_seek.index('-fflags') + 1], '+fastseek')

        cmd_start = run_case(base_nas, 0.0)
        idx_i0 = cmd_start.index('-i')
        self.assertIn('-short_seek_size', cmd_start[:idx_i0])
        self.assertNotIn('+fastseek', cmd_start)

        cmd_cue = run_case(base_nas, 30.0, cue_start=180.0, cue_duration=240.0)
        idx_ic = cmd_cue.index('-i')
        self.assertIn('-short_seek_size', cmd_cue[:idx_ic])
        self.assertNotIn('+fastseek', cmd_cue)

    def test_05_voice_play_music_tool_mentions_nas_sources(self):
        src = PLAY_MUSIC_PY.read_text(encoding='utf-8')
        self.assertIn('NAS', src)
        self.assertIn('Navidrome', src)
        self.assertIn('飞牛音乐', src)
        self.assertIn('SMB', src)


if __name__ == '__main__':
    unittest.main()

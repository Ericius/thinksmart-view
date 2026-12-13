#!/opt/thinksmart-addons/venv/bin/python
"""Regression suite for r61 deep music audit across NAS modules, QQMusic engine/proxy, and UIs."""
import asyncio
import importlib.util
import io
import json
import math
import os
import pathlib
import re
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
from unittest import mock

try:
    import aiohttp
    from aiohttp import test_utils as aiohttp_test_utils
except Exception:  # pragma: no cover
    aiohttp = None
    aiohttp_test_utils = None

REPO_DEVICE = pathlib.Path(__file__).resolve().parent.parent


def _resolve_file(deployed: str, repo_rel: str) -> pathlib.Path:
    dp = pathlib.Path(deployed)
    return dp if dp.is_file() else (REPO_DEVICE / repo_rel)


SYS_BIN = pathlib.Path('/usr/local/bin') if pathlib.Path('/usr/local/bin/thinksmart_fnmusic.py').exists() else (REPO_DEVICE / 'system/bin')
if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))

QQMUSIC_PY = _resolve_file('/usr/local/bin/thinksmart-qqmusic.py', 'qqmusic/thinksmart-qqmusic.py')
QQMUSIC_HTML = _resolve_file('/usr/local/share/thinksmart-qqmusic/index.html', 'qqmusic/web/index.html')
KIOSK_OVERLAY_JS = _resolve_file('/usr/local/share/thinksmart-qqmusic/kiosk_overlay.js', 'qqmusic/web/kiosk_overlay.js')
SETTINGS_JS = _resolve_file('/opt/thinksmart/client/1.0.0-self/web/v2/settings.js', 'xiaozhi-client/web/v2/settings.js')
ADMIN_HTML = _resolve_file('/usr/local/share/thinksmart-admin/index.html', 'admin/web/index.html')

import thinksmart_fnmusic as fnm
import thinksmart_subsonic as ss
import thinksmart_smb_music as smbm


def _load_qqmusic_mod(cfg_dir: pathlib.Path, mod_name: str = 'ts_qqmusic_r61_test'):
    with mock.patch.dict(os.environ, {'QQMUSIC_CFG_DIR': str(cfg_dir)}):
        spec = importlib.util.spec_from_file_location(mod_name, str(QQMUSIC_PY))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


def _build_m4a_mvhd(version: int, timescale: int, duration: int) -> bytes:
    if version == 0:
        payload = bytes([0, 0, 0, 0]) + struct.pack('>IIII', 0, 0, timescale, duration)
    else:
        payload = bytes([1, 0, 0, 0]) + struct.pack('>QQIQ', 0, 0, timescale, duration)
    mvhd = struct.pack('>I4s', 8 + len(payload), b'mvhd') + payload
    moov = struct.pack('>I4s', 8 + len(mvhd), b'moov') + mvhd
    ftyp = struct.pack('>I4s4sI', 16, b'ftyp', b'M4A ', 0)
    return ftyp + moov


def _build_mp3_xing(has_frames: bool, frames: int = 0) -> bytes:
    # MPEG1 Layer3 128kbps 44100Hz stereo (frame header 0xFFFB9004 -> xoff = 36)
    hdr = b'\xff\xfb\x90\x04'
    pad = b'\x00' * 32
    flags = 0x1 if has_frames else 0x0
    xing = b'Xing' + struct.pack('>II', flags, frames)
    return hdr + pad + xing + (b'\x00' * 64)


def _syncsafe(n: int) -> bytes:
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F, n & 0x7F])


def _make_flac_bytes(sr: int, samples: int, id3_prefix: int = 0) -> bytes:
    word = ((sr & 0xFFFFF) << 44) | (samples & 0xFFFFFFFFF)
    si = struct.pack('>HH', 4096, 4096) + (b'\x00' * 6) + struct.pack('>Q', word) + (b'\x00' * 16)
    core = b'fLaC\x80\x00\x00\x22' + si
    if id3_prefix > 0:
        return b'ID3\x04\x00\x00' + _syncsafe(id3_prefix) + (b'\x00' * id3_prefix) + core
    return core


class FnMusicAuditR61Tests(unittest.TestCase):
    def setUp(self):
        fnm.clear_caches()

    def tearDown(self):
        fnm.clear_caches()

    def test_wav_sentinel_data_before_fmt_and_rf64_ds64(self):
        # FNM-1: WAV 0xFFFFFFFF without total_bytes must return 0.0; data before fmt must parse when size > 0
        fmt_body = struct.pack('<HHIIHH', 1, 2, 44100, 176400, 4, 16)
        wav_sentinel = (
            b'RIFF' + struct.pack('<I', 0xFFFFFFFF) + b'WAVEfmt '
            + struct.pack('<I', len(fmt_body)) + fmt_body
            + b'data' + struct.pack('<I', 0xFFFFFFFF) + b'\x00' * 16
        )
        self.assertEqual(fnm._parse_image_duration_from_header(wav_sentinel), 0.0)
        self.assertAlmostEqual(fnm._parse_image_duration_from_header(wav_sentinel, 176400 * 12 + 44), 12.0, delta=0.1)

        fmt_small = struct.pack('<HHIIHH', 1, 1, 8000, 1764, 1, 8)
        wav_data_first = (
            b'RIFF' + struct.pack('<I', 18000) + b'WAVEdata'
            + struct.pack('<I', 17640) + (b'\x00' * 17640)
            + b'fmt ' + struct.pack('<I', len(fmt_small)) + fmt_small
        )
        self.assertAlmostEqual(fnm._parse_image_duration_from_header(wav_data_first), 10.0, delta=0.1)

        # FNM-5: RF64 ds64 data size + fallback
        ds64_body = struct.pack('<QQQ', 176400 * 120 + 64, 176400 * 120, 44100 * 120) + struct.pack('<I', 0)
        rf64 = (
            b'RF64' + struct.pack('<I', 0xFFFFFFFF) + b'WAVEds64'
            + struct.pack('<I', len(ds64_body)) + ds64_body
            + b'fmt ' + struct.pack('<I', len(fmt_body)) + fmt_body
            + b'data' + struct.pack('<I', 0xFFFFFFFF)
        )
        self.assertAlmostEqual(fnm._parse_image_duration_from_header(rf64), 120.0, delta=0.2)

    def test_id3_v24_footer_and_ape_old_version(self):
        # FNM-5: ID3v2.3 footer bit (0x10 undefined in v2.3) should NOT skip +10 bytes; v2.4 should skip +10
        si = struct.pack('>HH', 4096, 4096) + (b'\x00' * 6) + struct.pack('>Q', ((44100 & 0xFFFFF) << 44) | (44100 * 30)) + (b'\x00' * 16)
        core = b'fLaC\x80\x00\x00\x22' + si
        v23_hdr = b'ID3\x03\x00\x10' + _syncsafe(10) + (b'\x00' * 10) + core
        self.assertAlmostEqual(fnm._parse_image_duration_from_header(v23_hdr), 30.0, delta=0.1)
        v24_ftr = b'ID3\x04\x00\x10' + _syncsafe(10) + (b'\x00' * 20) + core
        self.assertAlmostEqual(fnm._parse_image_duration_from_header(v24_ftr), 30.0, delta=0.1)

        # Old APE (<3980) 32-byte header format (10 frames, blocks_per_frame=294912, final=36864 -> ~60.5s)
        ape_old = struct.pack('<4sHHHHIII', b'MAC ', 3970, 0, 2, 16, 44100, 0, 0) + struct.pack('<II', 10, 36864)
        self.assertGreater(fnm._parse_image_duration_from_header(ape_old), 50.0)

    def test_cue_degraded_cache_never_overwrites_full_ttl_and_single_track_degraded(self):
        cfg = {'url': 'http://fn.example.com:5666', 'username': 'u', 'password': 'p', 'enabled': True}
        sig = fnm._cfg_sig(cfg)
        aid = 'alb_r61'
        key = (sig, aid)
        now = time.monotonic()

        # FNM-3: Cache hit returns shallow copies; degraded concurrent write must never overwrite full-TTL entry
        good_map = {'s1': {'start': 0.0, 'duration': 200.0}}
        fnm._cap_put(fnm._CUE_ALBUM_CACHE, key, (now, fnm._CUE_CACHE_TTL, good_map), max_entries=16)
        got_copy = fnm._album_cue_ranges(cfg, aid)
        got_copy['s1']['start'] = 999.0
        self.assertEqual(fnm._CUE_ALBUM_CACHE[key][2]['s1']['start'], 0.0)

        fnm.clear_caches()
        two_rows = [
            {'guid': 's1', 'trackNo': 1, 'discNo': 1, 'isCue': True, 'duration': 200000, 'audioSpec': {'path': '/d1.flac', 'size': 40000000}},
            {'guid': 's2', 'trackNo': 2, 'discNo': 1, 'isCue': True, 'duration': 220000, 'audioSpec': {'path': '/d1.flac', 'size': 40000000}},
        ]

        def _fake_probe_inserts_full(*a, **kw):
            # Simulate sibling thread storing full-TTL cache while this call was degraded in flight
            fnm._cap_put(fnm._CUE_ALBUM_CACHE, key, (time.monotonic(), fnm._CUE_CACHE_TTL, {'winner': {'start': 1.0, 'duration': 99.0}}), max_entries=16)
            return 0.0

        with mock.patch.object(fnm, '_api', return_value={'list': two_rows}), \
             mock.patch.object(fnm, '_probe_image_duration_header', side_effect=_fake_probe_inserts_full):
            fnm._album_cue_ranges(cfg, aid, target_sid='s1', probe_duration=None)
        hit = fnm._CUE_ALBUM_CACHE.get(key)
        self.assertIsNotNone(hit)
        self.assertIn('winner', hit[2])
        self.assertGreater(hit[1], 1000.0)

        # FNM-2 & FNM-4: Single-track CUE Tier-1 fail sets degraded and does not cache empty 1800s; _Stop propagates
        fnm.clear_caches()
        one_row = [two_rows[0]]

        class _Stop(BaseException):
            pass

        with mock.patch.object(fnm, '_api', return_value={'list': one_row}), \
             mock.patch.object(fnm, '_probe_image_duration_header', return_value=0.0):
            fnm._album_cue_ranges(cfg, aid, target_sid='s1', probe_duration=None)
            self.assertIsNone(fnm._CUE_ALBUM_CACHE.get(key))

            with self.assertRaises(_Stop):
                fnm.get_cue_range(cfg, 's1', album_id=aid, probe_duration=lambda _sid, _to: (_ for _ in ()).throw(_Stop()))

    def test_album_id_backfill_star_gen_random_ceiling_and_oversized_cover(self):
        cfg = {'url': 'http://fn.example.com:5666', 'username': 'u', 'password': 'p', 'enabled': True}
        tr = fnm._format_track({'guid': 'g1', 'title': 'T', 'albumGUID': 'ag_99'}, '飞牛音乐')
        self.assertEqual(tr['album_id'], 'ag_99')

        # FNM-7: Unstar during initial sync must not resurrect; complete=True stays cached
        sig = fnm._cfg_sig(cfg)
        with mock.patch.object(fnm, '_api', return_value={'list': [{'guid': 'song1'}], 'total': 1}):
            self.assertTrue(fnm.is_starred(cfg, 'song1'))
            res = fnm.set_star(cfg, 'song1', False)
            self.assertTrue(res['ok'])
            self.assertFalse(fnm.is_starred(cfg, 'song1'))

        # FNM-8: ceiling division in get_albums(random) requests pages beyond floor when total % size != 0
        pages_seen = []

        def _fake_rand_api(sub, method, path, params=None, **kw):
            pg = (params or {}).get('page', 1)
            pages_seen.append(pg)
            return {'total': 50, 'list': [{'guid': f'a{pg}', 'name': f'A{pg}', 'songCount': 3}]}

        with mock.patch.object(fnm, '_api', side_effect=_fake_rand_api), \
             mock.patch.object(fnm.random, 'randint', side_effect=lambda a, b: b):
            albs = fnm.get_albums(cfg, album_type='random', size=40, offset=0)
            self.assertEqual(len(albs), 2)
            self.assertGreaterEqual(len(pages_seen), 1)
            self.assertIn(2, pages_seen)

        # FNM-9: oversized cover triggers negative cache on huge Content-Length
        class _BigHdrResp:
            status = 200
            headers = {'Content-Type': 'image/jpeg', 'Content-Length': str(fnm._MAX_COVER_BYTES + 1024)}
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return b'\xff\xd8'

        fnm._SESSIONS[sig] = {'token': 'tok', 'at': time.monotonic()}
        with mock.patch.object(fnm, '_open_checked', return_value=_BigHdrResp()):
            res = fnm.fetch_cover(cfg, 'fnc_c1')
        self.assertIsNone(res)


class SubsonicAuditR61Tests(unittest.TestCase):
    def setUp(self):
        ss.clear_caches()

    def tearDown(self):
        ss.clear_caches()

    def test_ssrf_obfuscated_ipv4_6to4_teredo_and_port_bounds(self):
        # SUB-1: reject obfuscated decimal/hex IPv4 and 6to4/teredo transition addresses + bad ports
        self.assertFalse(ss._is_allowed_subsonic_host('2130706433'))
        self.assertFalse(ss._is_allowed_subsonic_host('0x7f000001'))
        self.assertFalse(ss._is_allowed_subsonic_host('2002:7f00:0001::1'))
        self.assertFalse(ss._is_allowed_subsonic_host('2001:0:4136:e378:8000:63bf:80ff:fffe'))  # Teredo -> 127.0.0.1
        self.assertFalse(ss._is_allowed_subsonic_host('2001:0:4136:e378:8000:63bf:5601:5601'))  # Teredo -> 169.254.169.254
        ok, err = ss.validate_subsonic_url('http://nas.local:0')
        self.assertFalse(ok)
        ok2, err2 = ss.validate_subsonic_url('http://nas.local:70000')
        self.assertFalse(ok2)
        self.assertFalse(ss.is_valid_configured_stream_url({'url': 'http://nas.local:4533', 'username': 'u', 'password': 'p', 'enabled': True}, 'http://nas.local:4533/rest/stream?x=1\r\nBad: 1'))

    def test_source_norm_inline_lrc_offset_and_star_cache_bound(self):
        # SUB-2: source normalization + multi-source slot switch
        cfg = {
            'subsonic': {'url': 'http://nas1:4533', 'username': 'u1', 'password': 'p1', 'enabled': True, 'protocol': 'subsonic'},
            'fnmusic': {'url': 'http://fn1:5666', 'username': 'u2', 'password': 'p2', 'enabled': True, 'protocol': 'fnmusic'},
        }
        ext = ss._extract_sub_dict(cfg, source='  FNMUSIC ')
        self.assertEqual(ext['protocol'], 'fnmusic')

        # SUB-3: inline [mm:ss.xx] tag stripping & offset application (mm:ss timestamps)
        lrc = '[offset:1000]\n[00:10.00][00:20.00]Hello <00:10.50> [00:11.00]world'
        parsed = ss._parse_lrc_lines(lrc, early_ms=1000)
        self.assertTrue(any('Hello' in x['text'] and '[00:11.00]' not in x['text'] for x in parsed))
        self.assertEqual(parsed[0]['time'], 8.0)

        # SUB-4: oversized cover negative cache
        scfg = {'url': 'http://nas1:4533', 'username': 'u1', 'subsonic_password': 'p1', 'enabled': True}
        class _BigCov:
            headers = {'Content-Type': 'image/png', 'Content-Length': str(ss.MAX_COVER_BYTES + 100)}
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self, n=-1): return b'\x89PNG'

        with mock.patch.object(ss, '_is_allowed_subsonic_host', return_value=True), \
             mock.patch.object(ss._DIRECT_OPENER, 'open', return_value=_BigCov()):
            self.assertIsNone(ss.fetch_cover(scfg, 'cov_big'))
            ck = (ss._cfg_sig(scfg), 'cov_big', 500)
            self.assertIn(ck, ss._COVER_CACHE)
            self.assertIsNone(ss._COVER_CACHE[ck][1])


class SmbMusicAuditR61Tests(unittest.TestCase):
    def setUp(self):
        smbm.clear_caches()

    def tearDown(self):
        smbm.clear_caches()

    def test_smb_stream_credit_seek_fit_picture_url_hash_and_webp(self):
        # SMB-1: credit shortage seeks back before retrying read
        seeks = []
        class _FakeFobj:
            def seek(self, pos, whence=0):
                seeks.append((pos, whence))
            def read(self, n):
                if len(seeks) == 0:
                    raise RuntimeError('0 credits are available')
                return b'abcd'[:n]

        pool = smbm._Pool()
        pool.target = ('h', 445, 's', '')
        pool.users = 1
        resp = smbm._SmbStreamResponse(_FakeFobj(), 4, 200, 0, 3, 'audio/mpeg', pool=pool)
        try:
            out = resp.read(4)
            self.assertEqual(out, b'abcd')
            self.assertEqual(seeks[0][0], 0)
        finally:
            resp.close()

        # SMB-2: corrupt/bomb image returns None when PIL is present (only falls back on ImportError)
        fake_img_mod = types.SimpleNamespace(
            open=mock.MagicMock(side_effect=OSError('bad image')),
            DecompressionBombError=RuntimeError,
        )
        fake_pil = types.SimpleNamespace(Image=fake_img_mod)
        with mock.patch.dict(sys.modules, {'PIL': fake_pil, 'PIL.Image': fake_img_mod}):
            self.assertIsNone(smbm._fit_picture(b'not_an_image' * 20, 'image/jpeg', 500))

        # SMB-3: UNC literal # / ? / % preservation -> percent-encoding + idempotency + unquote roundtrip
        norm1, err1 = smbm.validate_smb_url(r'\\192.168.1.10\Share\Rock #1\A%B?C', resolve_dns=False)
        self.assertIsNone(err1)
        self.assertIn('%23', norm1)
        self.assertIn('%25', norm1)
        self.assertIn('%3F', norm1)
        self.assertEqual(smbm.validate_smb_url(norm1, resolve_dns=False), (norm1, None))
        parsed = smbm._parse_smb_target(norm1, resolve_dns=False)
        self.assertIn('Rock #1', parsed[3])
        self.assertIn('A%B?C', parsed[3])

        # SMB-7: .webp MIME mapping
        self.assertEqual(smbm._COVER_MIME_MAP.get('.webp'), 'image/webp')


@unittest.skipIf(aiohttp is None, 'aiohttp not installed')
class QQMusicAuditR61Tests(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.cfg_dir = pathlib.Path(self._td.name)
        self.mod = _load_qqmusic_mod(self.cfg_dir, 'ts_qqmusic_r61_test')

    def tearDown(self):
        self._td.cleanup()

    def test_header_duration_sentinels_and_xing_zero(self):
        self.assertEqual(self.mod._parse_audio_header_duration(_build_m4a_mvhd(0, 44100, 0xFFFFFFFF)), 0)
        self.assertEqual(self.mod._parse_audio_header_duration(_build_m4a_mvhd(1, 44100, 0xFFFFFFFFFFFFFFFF)), 0)
        self.assertEqual(self.mod._parse_audio_header_duration(_build_m4a_mvhd(0, 1000, 123000)), 123)
        self.assertEqual(self.mod._parse_audio_header_duration(_build_mp3_xing(False)), 0)
        self.assertGreater(self.mod._parse_audio_header_duration(_build_mp3_xing(True, 3828)), 95)

    def test_pooled_safe_urlopen_retries_ssl_eof(self):
        import http.client as _hc
        attempts = [0]

        class _GoodResp:
            status = 200
            reason = 'OK'
            headers = {}
            will_close = True
            def __init__(self):
                self._buf = b'ok'
            def read(self, n=-1):
                out, self._buf = self._buf, b''
                return out
            def close(self): pass

        class _StaleConn:
            def request(self, *a, **kw):
                attempts[0] += 1
                raise ssl.SSLEOFError('EOF')
            def getresponse(self):
                raise AssertionError('unexpected getresponse on stale conn')
            def close(self): pass

        class _FreshConn:
            debuglevel = 0
            def __init__(self, *a, **kw): pass
            def request(self, *a, **kw):
                attempts[0] += 1
            def getresponse(self):
                return _GoodResp()
            def close(self): pass

        with mock.patch.object(self.mod, '_has_only_global_ips', return_value=True), \
             mock.patch.object(self.mod, '_take_http_connection', return_value=_StaleConn()), \
             mock.patch.object(_hc, 'HTTPSConnection', _FreshConn):
            r = self.mod._pooled_safe_urlopen('https://u.y.qq.com/cgi-bin/musicu.fcg', timeout=3)
            self.assertEqual(r.status, 200)
            self.assertEqual(r.read(), b'ok')
            self.assertEqual(attempts[0], 2)

    def test_refresh_musickey_failed_key_race_and_0arg_compat(self):
        cfg = {
            'uin': '12345',
            'qm_keyst': 'new_key_xyz',
            'cookies_str': 'uin=o12345; p_skey=abcde; psrf_qqrefresh_token=rt1; psrf_qqopenid=oid1',
        }
        orig_ok = self.mod._LAST_REFRESH_OK
        orig_fail = self.mod._LAST_REFRESH_FAIL
        try:
            self.mod._LAST_REFRESH_OK = (('12345', 'new_key_xyz'), time.monotonic())
            # 0-arg cooldown preserves existing False behavior when cur_mk matches _LAST_REFRESH_OK
            with mock.patch.object(self.mod, 'load_config', return_value=cfg):
                self.assertFalse(self.mod._refresh_musickey_from_cookies())
                # If caller passed old_key_abc (another thread already refreshed to new_key_xyz), returns True immediately!
                self.assertTrue(self.mod._refresh_musickey_from_cookies('old_key_abc'))
                # Even if _LAST_REFRESH_FAIL matched, newer key lets caller retry
                self.mod._LAST_REFRESH_FAIL = (('12345', 'abcde', 'rt1'), time.monotonic())
                self.assertTrue(self.mod._refresh_musickey_from_cookies('old_key_abc'))
                # Same failed_key still honors cooldown
                self.assertFalse(self.mod._refresh_musickey_from_cookies('new_key_xyz'))
        finally:
            self.mod._LAST_REFRESH_OK = orig_ok
            self.mod._LAST_REFRESH_FAIL = orig_fail

    def test_engine_control_resume_switched_track_wake_step_and_sleep_alarm(self):
        eng = self.mod.QQMusicEngine()
        # _reset_track_retries_locked + control('resume') sets switched_track when queue[index] missing
        missing = str(self.cfg_dir / 'missing.mp3')
        existing = str(self.cfg_dir / 'ok.mp3')
        pathlib.Path(existing).write_bytes(b'\x00' * 16)
        started = []
        with mock.patch.object(eng, '_start_current_track', side_effect=lambda *a, **kw: started.append(a)), \
             mock.patch.object(eng, '_send_aec_flush'), \
             mock.patch.object(eng, '_save_session_safe'), \
             mock.patch.object(self.mod, '_local_track_gone', side_effect=lambda tr, usb_on=False: tr.get('url') == missing):
            eng.queue = [
                {'title': 'Gone', 'artist': 'A', 'is_local': True, 'url': missing},
                {'title': 'Here', 'artist': 'B', 'is_local': True, 'url': existing},
            ]
            eng.index = 0
            eng.playing = True
            eng.paused = False
            eng._proc = mock.MagicMock()  # even with live _proc, switched_track restarts playback
            r = eng.control('resume')
            self.assertTrue(r['ok'])
            self.assertEqual(eng.index, 1)
            time.sleep(0.05)
            self.assertEqual(len(started), 1)

        # sleep_preview refuses when alarm_ringing is True
        with eng._lock:
            eng.alarm_ringing = True
            eng._sleep_op_seq = 5
            eng.sleep_session = None
            eng._sleep_starting = False
        r_pv = eng.sleep_preview(sound='rain', volume=20, seconds=30)
        self.assertFalse(r_pv['ok'])

        # sleep_session_start aborts cleanly if alarm_ringing toggled on before set_volume / ambient
        with eng._lock:
            eng.alarm_ringing = False
        with mock.patch.object(eng, 'set_volume', side_effect=lambda v: setattr(eng, 'alarm_ringing', True)), \
             mock.patch.object(eng, 'set_ambient') as m_amb, \
             mock.patch.object(eng, 'play_tracks') as m_play:
            r_ss = eng.sleep_session_start(sound='rain', minutes=30, volume=25)
            self.assertFalse(r_ss['ok'])
            m_amb.assert_not_called()
            m_play.assert_not_called()

    @unittest.skipIf(aiohttp is None, 'aiohttp not installed')
    def test_nas_stream_416_probe_isolation_sanitize_lyrics_etag_and_ctrl_pool(self):
        async def _run():
            self.mod._NAS_STREAMS.clear()
            self.mod._NAS_TICKET_META.clear()
            self.mod._ACTIVE_NAS_SOURCES.clear()

            app = self.mod.make_app()
            client = aiohttp_test_utils.TestClient(aiohttp_test_utils.TestServer(app))
            await client.start_server()
            try:
                # 416 pass-through strips Content-Type/Length and preserves Content-Range + Cache-Control
                class _Resp416:
                    status = 416
                    headers = {'Content-Type': 'text/html', 'Content-Length': '99', 'Content-Range': 'bytes */1000', 'Accept-Ranges': 'bytes'}
                    def close(self): pass

                self.mod._NAS_STREAMS['tk416'] = ({'url': 'http://nas:4533'}, 's1', 'lossless')
                self.mod._NAS_TICKET_META['tk416'] = (1, 's1', {'url': 'http://nas:4533'}, False)
                with mock.patch.object(self.mod.subsonic, 'open_stream', return_value=_Resp416()):
                    resp = await client.get('/internal/nas-stream/tk416', headers={'Range': 'bytes=5000-'})
                    self.assertEqual(resp.status, 416)
                    self.assertEqual(resp.headers.get('Content-Range'), 'bytes */1000')
                    self.assertNotIn('Content-Type', resp.headers)

                # Probe ticket failure must NOT call note_nas_problem
                self.mod._NAS_STREAMS['tkprobe'] = ({'url': 'http://nas:4533'}, 's2', 'lossless')
                self.mod._NAS_TICKET_META['tkprobe'] = (1, 's2', {'url': 'http://nas:4533'}, False, True)
                with mock.patch.object(self.mod.subsonic, 'open_stream', side_effect=RuntimeError('probe fail')), \
                     mock.patch.object(self.mod.engine, 'note_nas_problem') as m_note:
                    r_p = await client.get('/internal/nas-stream/tkprobe')
                    self.assertEqual(r_p.status, 502)
                    m_note.assert_not_called()

                # lyrics_api produces safe hashed ETag even with weird control/quote chars in mid
                with self.mod.engine._lock:
                    self.mod.engine.playing = True
                    self.mod.engine.queue = [{'mid': 'bad"\r\nid', 'title': 'X'}]
                    self.mod.engine.index = 0
                    self.mod.engine.lyrics = []
                r_lrc = await client.get('/api/music/lyrics')
                self.assertEqual(r_lrc.status, 200)
                et = r_lrc.headers.get('ETag', '')
                self.assertTrue(et.startswith('"') and '\n' not in et and '"' not in et[1:-1])
            finally:
                self.mod._NAS_STREAMS.clear()
                self.mod._NAS_TICKET_META.clear()
                await client.close()

        asyncio.run(_run())

        # _sanitize_http_tracks strips ASCII control characters via source check or app route
        src = QQMUSIC_PY.read_text(encoding='utf-8')
        self.assertIn(r"re.sub(r'[\x00-\x1f\x7f]+', '', str(v))", src)
        self.assertIn("nas_open_io = concurrent.futures.ThreadPoolExecutor", src)


class FrontendMusicAuditR61Tests(unittest.TestCase):
    def test_qqmusic_ui_contracts_and_r61_fixes(self):
        html = QQMUSIC_HTML.read_text(encoding='utf-8')
        # Preserved external contracts
        self.assertIn('function toggleLibAlbumView()', html)
        self.assertIn('id="btnLibAlbumView"', html)
        self.assertIn('id="btnLibAlbumSort"', html)
        self.assertIn('function favHud(txt, on = true, ms = 1800, heart = true)', html)
        self.assertIn("row.parentElement.id === 'radioEpList'", html)
        # r61 improvements
        self.assertIn('let pendingSeekSec = null, seekPumping = false, seekInFlight = false, seekReqSeq = 0;', html)
        self.assertIn('Math.round(ratio * w)', html)
        self.assertIn("window.addEventListener('pointermove', e => { if (seekDragging && e.pointerId === seekPointerId) updateScrub(e.clientX); });", html)
        self.assertIn('box._moreTok = (box._moreTok || 0) + 1;', html)
        self.assertIn('.lib-sort-pill, .lib-bar .lib-sort-pill', html)
        self.assertIn('#radioMainHero > div:first-child { min-width: 0; flex: 1; }', html)
        self.assertIn("data-title=\"${esc(t.title || '')}\"", html)
        self.assertIn('if (reqSeq !== qrReqSeq || !isPageActive()) return;', html)

    def test_kiosk_overlay_settings_and_admin_contracts(self):
        ovl = KIOSK_OVERLAY_JS.read_text(encoding='utf-8')
        self.assertNotIn('scheduleTick(15000)', ovl)
        self.assertIn("window.addEventListener('ts-plugins-changed'", ovl)
        self.assertIn("attributeFilter: ['data-state']", ovl)

        st = SETTINGS_JS.read_text(encoding='utf-8')
        self.assertIn("else if (cur === 'music') load('music', true).then(() => nasCheckLive());", st)
        self.assertIn('nasDrafts[src].expanded = false;', st)
        self.assertIn('const wasDirty = d.dirty, reqUrl = d.url, reqUser = d.username, reqPass = d.password;', st)

        adm = ADMIN_HTML.read_text(encoding='utf-8')
        self.assertIn('function selectedFiles() { return lib.files.filter(f => lib.sel.has(keyOf(f))); }', adm)
        self.assertIn('const usbRo = lib.tab === \'usb\' && !(songsCache && songsCache.roots && songsCache.roots.usb && songsCache.roots.usb.writable);', adm)
        self.assertNotIn("'qqSleepVolInp'", adm[adm.index('const notSetting = new Set(['):adm.index('const noDirtyBtns')])
        self.assertIn("id=\"qqSleepVolInp\"", adm)
        self.assertIn("Math.max(5, Math.min(60, Math.round(numOr('qqSleepVolInp', 25))))", adm)
        self.assertIn("if (!loggedIn) return;", adm)
        self.assertIn('let npCtlBusy = false;', adm)

    def test_jsc_syntax_all_ui_files(self):
        jsc = '/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc'
        if not os.path.exists(jsc):
            self.skipTest('JavaScriptCore jsc binary not present on Linux device')
        with tempfile.TemporaryDirectory() as td:
            tp = pathlib.Path(td)
            units = [
                ('kiosk_overlay.js', KIOSK_OVERLAY_JS.read_text(encoding='utf-8')),
                ('settings.js', SETTINGS_JS.read_text(encoding='utf-8')),
            ]
            for label, p in (('qqmusic.html', QQMUSIC_HTML), ('admin.html', ADMIN_HTML)):
                html = p.read_text(encoding='utf-8')
                for idx, blk in enumerate(re.findall(r'<script\b[^>]*>(.*?)</script>', html, flags=re.S | re.I)):
                    if blk.strip():
                        units.append((f'{label}#script{idx}', blk))
            for idx, (lbl, js) in enumerate(units):
                runner = tp / f'u{idx}.js'
                runner.write_text(f'new Function({json.dumps(js)}); print({json.dumps("OK " + lbl)});', encoding='utf-8')
                r = subprocess.run([jsc, str(runner)], capture_output=True, text=True, timeout=15)
                self.assertEqual(r.returncode, 0, f'{lbl}: {r.stderr or r.stdout}')


if __name__ == '__main__':
    unittest.main(verbosity=2)

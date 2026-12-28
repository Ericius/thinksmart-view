#!/opt/thinksmart/client/current/.venv/bin/python
"""Regression tests for custom Chinese wake words (4-5 chars, GB2312 toned pinyin, max 2 active, live wake test)."""
from __future__ import annotations

import ast
import asyncio
import collections
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

try:
    import aiohttp
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
except ImportError:
    aiohttp = None
    web = None
    TestClient = None
    TestServer = None

try:
    import sherpa_onnx
except ImportError:
    sherpa_onnx = None

TESTS_DIR = Path(__file__).resolve().parent
IS_REPO = (TESTS_DIR.parent / 'home' / 'thinksmart-home.py').is_file()
DEV_DIR = TESTS_DIR.parent if IS_REPO else None
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
CLIENT_ROOT = (
    (DEV_DIR / 'xiaozhi-client')
    if IS_REPO
    else (
        Path('/opt/thinksmart/client/1.0.0-self')
        if Path('/opt/thinksmart/client/1.0.0-self').is_dir()
        else Path('/opt/thinksmart/client/current')
    )
)
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
ADMIN_HTML = (DEV_DIR / 'admin' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-admin/index.html')
V2_DIR = CLIENT_ROOT / 'web' / 'v2'
KWS_MODEL_DIR = (
    Path('/opt/thinksmart/client/1.0.0-self/models/kws-zh')
    if Path('/opt/thinksmart/client/1.0.0-self/models/kws-zh').is_dir()
    else Path('/opt/thinksmart/client/current/models/kws-zh')
)

for _p in (str(SYS_BIN), str(CLIENT_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import thinksmart_wakeword as wk  # noqa: E402
from thinksmart_client import assistant, wake_verify  # noqa: E402


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class CustomWakeWordRulesTests(unittest.TestCase):
    def test_rules_length_charset_antifalse_polyphone_and_presets(self):
        # Rule 1: Strictly 4 or 5 chars
        for bad_len in ('', '小', '小智', '嘿小智', '你好小智呀呀'):
            r = wk.analyze_wake_word(bad_len)
            self.assertFalse(r['ok'], f'Should reject length for {bad_len!r}')

        ok4 = wk.analyze_wake_word('你好冰川')
        self.assertTrue(ok4['ok'], ok4)
        self.assertEqual(ok4['label'], '你好冰川')
        self.assertEqual(ok4['raw'], 'n ǐ h ǎo b īng ch uān @你好冰川')

        ok5 = wk.analyze_wake_word('你好小助手')
        self.assertTrue(ok5['ok'], ok5)
        self.assertEqual(ok5['label'], '你好小助手')

        # Presets match exact expected labels and token strings; templates removed
        self.assertEqual([lbl for _, lbl in wk.PRESETS], ['你好小智', '小爱同学', '你好豆包'])
        self.assertEqual([lbl for _, lbl in assistant.PRESETS], ['你好小智', '小爱同学', '你好豆包'])
        self.assertFalse(hasattr(wk, 'RECOMMENDED_TEMPLATES'))
        self.assertNotIn('templates', ok4)
        for raw, label in wk.PRESETS:
            res = wk.analyze_wake_word(label)
            self.assertTrue(res['ok'], res)
            self.assertEqual(res['raw'], raw)

        # Rule 2: Common Simplified Chinese only
        for bad_ch in ('Hi小智', 'Jarvis', '小智1号', '你好 小智', '你好，智', '𠮷你好智'):
            r = wk.analyze_wake_word(bad_ch)
            self.assertFalse(r['ok'], f'Should reject non-CJK / rare char {bad_ch!r}')

        # Rule 3: Anti-false-wake repeat & daily blocklist; ABAB allowed
        for bad_rep in ('哈哈哈哈', '好好好好', '一衣依伊', '啊啊啊智', '你好你好', '打开音乐', '今天天气', '你好老师'):
            r = wk.analyze_wake_word(bad_rep)
            self.assertFalse(r['ok'], f'Should reject false-wake risk {bad_rep!r}')

        abab = wk.analyze_wake_word('冰川冰川')
        self.assertTrue(abab['ok'], abab)

        # Same-tone soft warning & multi-neutral-tone soft warning
        flat = wk.analyze_wake_word('天天开心')
        self.assertTrue(flat['ok'])
        self.assertTrue(flat['warnings'], 'Same tone 1-1-1-1 should warn gently')
        multi_neutral = wk.analyze_wake_word('你的我的')
        self.assertTrue(multi_neutral['ok'])
        self.assertTrue(any('轻声' in w for w in multi_neutral['warnings']))

        # Rule 4: Polyphone preview & override switching & everyday defaults
        p_def = wk.analyze_wake_word('你好小乐')
        self.assertTrue(p_def['ok'])
        self.assertTrue(p_def['chars'][3]['poly'])
        self.assertEqual(p_def['chars'][3]['pinyin'], 'lè')
        self.assertIn('yuè', p_def['chars'][3]['options'])

        p_yue = wk.analyze_wake_word('你好小乐', ['nǐ', 'hǎo', 'xiǎo', 'yuè'])
        self.assertTrue(p_yue['ok'])
        self.assertEqual(p_yue['raw'], 'n ǐ h ǎo x iǎo y uè @你好小乐')
        self.assertNotEqual(p_def['raw'], p_yue['raw'])

        p_bad_read = wk.analyze_wake_word('你好小乐', ['nǐ', 'hǎo', 'xiǎo', 'zā'])
        self.assertFalse(p_bad_read['ok'])

        for ch, exp_py in (('佛', 'fó'), ('哒', 'dā'), ('似', 'sì'), ('尽', 'jìn'), ('削', 'xiāo')):
            self.assertEqual(wk._load_table()[ch][0], exp_py)

        # Raw keyword strict validation
        for bad_raw in ('x @别的', 'A @你好小智', '○ @你好小智', 'n ǐ h ǎo @你好小智', 'b b b b @你好小智', 'n ǐ h ǎo @你好'):
            self.assertFalse(wk.is_valid_raw_keyword(bad_raw)[0], f'Should reject malformed raw keyword {bad_raw!r}')
        self.assertTrue(wk.is_valid_raw_keyword(wk.PRESETS[0][0])[0])
        self.assertTrue(wk.is_valid_raw_keyword(p_yue['raw'])[0])
        self.assertTrue(wk.is_valid_raw_keyword(wk.analyze_wake_word('女儿乖巧')['raw'])[0])

    def test_all_pinyin_table_entries_tokenize_into_kws_tokens(self):
        table = wk._load_table()
        self.assertGreater(len(table), 6000)
        for ch, opts in table.items():
            self.assertTrue('\u4e00' <= ch <= '\u9fff', f'Unexpected char {ch!r}')
            self.assertTrue(opts, f'Empty options for {ch}')
            for r in opts:
                toks = wk.split_pinyin_tokens(r)
                self.assertIsNotNone(toks, f'Failed to split {ch} reading {r!r}')
                self.assertTrue(all(t in wk.KWS_TOKENS for t in toks), f'Bad token in {toks}')

    def test_assistant_max_2_active_custom_mutation_and_fallback(self):
        base_cfg = {
            'wake_words': [wk.PRESETS[0][0]],
            'custom_wake_words': [],
            'kws_threshold': 0.25, 'kws_score': 2.0, 'kws_gain_db': 10, 'kws_paths': 8, 'follow_up_seconds': 10,
            'wake_sound': 'zai', 'wake_verify': '',
        }
        v = assistant.view(base_cfg)
        self.assertNotIn('wake_templates', v)
        self.assertEqual([w['label'] for w in v['wake_words']], ['你好小智', '小爱同学', '你好豆包'])

        # Cannot activate 3 wake words or malformed raw keyword
        with self.assertRaises(ValueError):
            assistant.normalize(base_cfg, {'wake_words': [p[0] for p in wk.PRESETS]})
        with self.assertRaises(ValueError):
            assistant.normalize(base_cfg, {'wake_words': ['x @别的']})

        # Add custom word #1 -> auto-activated (total 2 active)
        m1 = assistant.build_custom_mutation(base_cfg, 'add', text='你好冰川', activate=True)
        self.assertTrue(m1['activated'])
        cfg1 = {**base_cfg, **m1['patch']}
        self.assertEqual(len(cfg1['wake_words']), 2)
        self.assertEqual(len(cfg1['custom_wake_words']), 1)

        # Duplicate rejected
        with self.assertRaises(ValueError):
            assistant.build_custom_mutation(cfg1, 'add', text='你好冰川', activate=True)
        with self.assertRaises(ValueError):
            assistant.build_custom_mutation(cfg1, 'add', text='你好小智', activate=True)

        # Add custom word #2 while 2 already active -> saved as candidate, not exceeding 2 active
        m2 = assistant.build_custom_mutation(cfg1, 'add', text='小智管家', activate=True)
        self.assertFalse(m2['activated'])
        cfg2 = {**cfg1, **m2['patch']}
        self.assertEqual(len(cfg2['wake_words']), 2)
        self.assertEqual(len(cfg2['custom_wake_words']), 2)

        # Cannot delete preset
        with self.assertRaises(ValueError):
            assistant.build_custom_mutation(cfg2, 'delete', raw=wk.PRESETS[0][0])

        # Deleting only active custom word falls back to preset 0
        only_custom = {**cfg2, 'wake_words': [m1['item']['raw']]}
        mdel = assistant.build_custom_mutation(only_custom, 'delete', raw=m1['item']['raw'])
        self.assertEqual(mdel['patch']['wake_words'], [wk.PRESETS[0][0]])
        self.assertNotIn(m1['item']['raw'], mdel['patch']['custom_wake_words'])

        # Wake verify short_name handles new suffixes & polyphone + '啰'
        self.assertEqual(wake_verify._short_name('冰川精灵'), '冰川')
        self.assertEqual(wake_verify._short_name('嘿呀冰川'), '冰川')
        m_poly = wake_verify.Matcher(['n ǐ h ǎo x iǎo y uè @你好小乐'])
        self.assertTrue(m_poly.judge('你好小月')[0])
        self.assertTrue(m_poly.judge('你好小乐')[0])
        self.assertFalse(m_poly.judge('你好小妹今天天气怎么样')[0])
        m_luo = wake_verify.Matcher(['n ǐ h ǎo l uō s uō @你好啰嗦', 'x iǎo l uó t óng x ué @小啰同学'])
        self.assertTrue(m_luo.judge('你好啰嗦')[0])
        self.assertTrue(m_luo.judge('小罗同学')[0])

    @unittest.skipIf(sherpa_onnx is None or not KWS_MODEL_DIR.is_dir(), 'sherpa_onnx + kws-zh required on device')
    def test_real_sherpa_onnx_builds_custom_wake_words(self):
        from thinksmart_client.kws import Kws
        samples = [
            wk.PRESETS[0][0],
            wk.PRESETS[1][0],
            wk.PRESETS[2][0],
            wk.analyze_wake_word('你好冰川')['raw'],
            wk.analyze_wake_word('你好小乐', ['nǐ', 'hǎo', 'xiǎo', 'yuè'])['raw'],
            wk.analyze_wake_word('女儿乖巧')['raw'],   # tests nǚ / ér / ü
            wk.analyze_wake_word('绿水青山')['raw'],   # tests lǜ
            wk.analyze_wake_word('爱吃草莓小')['raw'], # 5-char test
        ]
        # Build Spotter with groups of max 2 keywords
        for i in range(0, len(samples), 2):
            kws = Kws(str(KWS_MODEL_DIR), samples[i:i + 2], score=2.0, threshold=0.25, paths=8, gain_db=10)
            self.assertIsNotNone(kws)

        # Invalid token must raise clean ValueError rather than aborting inside sherpa_onnx C++
        with self.assertRaises(ValueError):
            Kws(str(KWS_MODEL_DIR), ['BADTOKEN @坏词'])
        with self.assertRaises(ValueError):
            Kws(str(KWS_MODEL_DIR), [])


class CustomWakeWordHttpAndStaticTests(unittest.TestCase):
    @unittest.skipIf(aiohttp is None, 'aiohttp required')
    def test_client_settings_api_custom_wake_and_live_test_mode(self):
        try:
            from thinksmart_client import settings_api
            from thinksmart_client.app import Client
        except (ImportError, OSError):
            self.skipTest('thinksmart_client dependencies unavailable locally')

        published = []
        played = []

        class _FakeClient:
            start_wake_test = Client.start_wake_test
            stop_wake_test = Client.stop_wake_test
            voice_wake = Client.voice_wake

            def __init__(self):
                self.cfg = {
                    'hub_http': 'http://127.0.0.1:19999',
                    'wake_words': [wk.PRESETS[0][0]],
                    'custom_wake_words': [],
                    'kws_threshold': 0.25, 'kws_score': 2.0, 'kws_gain_db': 10, 'kws_paths': 8,
                    'follow_up_seconds': 10, 'wake_sound': 'zai', 'wake_verify': '',
                }
                self.state = 'idle'
                self.uploading = False
                self.ring = None
                self.verifier = None
                self.backlog = None
                self._wake_test_until = 0.0
                self._wake_test_session = None
                self._wake_test_canceled = collections.deque(maxlen=32)
                self.keys = types.SimpleNamespace(mic_on=True)
                self.wake_calls = []
                self.events = types.SimpleNamespace(publish=lambda name, data: published.append((name, data)))

            def _intercom_active(self):
                return False

            def _muse_call_active(self):
                return False

            def play(self, sound):
                played.append(sound)

            async def _check_wake(self, label, audio):
                return await self.verifier(label, audio)

            async def set_assistant(self, changes):
                patch = assistant.normalize(self.cfg, changes)
                self.cfg.update(patch)
                return assistant.view(self.cfg)

            async def wake(self, source='button', **k):
                self.wake_calls.append(source)

        async def _run():
            fc = _FakeClient()
            app = web.Application()
            settings_api.register(app, fc, lambda _r: True)
            srv = TestServer(app)
            cli = TestClient(srv)
            await cli.start_server()
            try:
                r_prev = await cli.post('/api/settings/wake/preview', json={'text': '你好冰川'})
                self.assertEqual(r_prev.status, 200)
                j_prev = await r_prev.json()
                self.assertTrue(j_prev['ok'])
                self.assertEqual(j_prev['raw'], 'n ǐ h ǎo b īng ch uān @你好冰川')

                r_bad = await cli.post('/api/settings/wake/custom', json={'action': 'add', 'text': '你好冰'})
                self.assertEqual(r_bad.status, 400)

                r_add = await cli.post('/api/settings/wake/custom', json={'action': 'add', 'text': '你好冰川', 'activate': True})
                self.assertEqual(r_add.status, 200)
                j_add = await r_add.json()
                self.assertTrue(j_add['ok'])
                self.assertTrue(j_add['activated'])
                self.assertEqual(len(fc.cfg['wake_words']), 2)

                r_test = await cli.post('/api/settings/wake/test', json={'action': 'start'})
                self.assertEqual(r_test.status, 200)
                trial = await r_test.json()
                self.assertTrue(trial['active'])
                self.assertTrue(trial['test_id'])

                # Simulated wake trigger during wake_test mode publishes wake_test without starting chat
                # and clears _wake_test_until so the next voice_wake wakes normally
                await fc.voice_wake('你好冰川', None)
                self.assertEqual(played, ['wake_plain'])
                self.assertEqual(fc.wake_calls, [])
                self.assertEqual(published[-1], ('wake_test', {
                    'ok': True, 'label': '你好冰川', 'text': '', 'verified': False,
                    'at': published[-1][1]['at'], 'test_id': trial['test_id'],
                }))
                await fc.voice_wake('你好冰川', None)
                self.assertEqual(fc.wake_calls, ['voice'])

                # Rejected wake_verify during wake_test plays 'miss' (not 'wake_plain') and publishes ok=False
                fc.verifier = lambda _lbl, _aud: asyncio.sleep(0, result={'ok': False, 'text': '小美'})
                r_test2 = await cli.post('/api/settings/wake/test', json={'action': 'start'})
                self.assertEqual(r_test2.status, 200)
                await fc.voice_wake('你好冰川', None)
                self.assertEqual(played[-1], 'miss')
                self.assertFalse(published[-1][1]['ok'])
                # A regular wake may accept a gateway failure. A trial must report incomplete verification.
                fc.verifier = lambda _lbl, _aud: asyncio.sleep(0, result={'ok': True, 'error': 'gateway down'})
                unavailable = await cli.post('/api/settings/wake/test', json={'action': 'start'})
                self.assertEqual(unavailable.status, 200)
                await fc.voice_wake('你好冰川', None)
                self.assertTrue(published[-1][1]['verification_unavailable'])
                self.assertFalse(published[-1][1]['verified'])
                self.assertFalse(published[-1][1]['ok'])
                self.assertEqual(played[-1], 'miss')
                fc.verifier = None

                wake_test = '/api/settings/wake/test'
                rejected = await cli.post(wake_test, json={'action': 'start', 'test_id': None})
                self.assertEqual(rejected.status, 400)
                new_trial = await cli.post(wake_test, json={'action': 'start', 'test_id': 'new-trial'})
                self.assertEqual((await new_trial.json())['test_id'], 'new-trial')
                generation = fc._wake_test_seq
                for old_id in (trial['test_id'], 'stop-arrived-first'):
                    old_stop = await cli.post(wake_test, json={'action': 'stop', 'test_id': old_id})
                    self.assertFalse((await old_stop.json())['stopped'])
                    self.assertEqual(fc._wake_test_seq, generation)
                late_start = await cli.post(wake_test, json={'action': 'start', 'test_id': 'stop-arrived-first'})
                self.assertEqual(late_start.status, 409)
                await fc.voice_wake('你好冰川', None)
                self.assertEqual(published[-1][1]['test_id'], 'new-trial')
                self.assertEqual(fc.wake_calls, ['voice'])

                # A trial trigger already in flight cannot turn into a request to stop an alarm.
                fc.wake_calls.clear()
                r_test3 = await cli.post('/api/settings/wake/test', json={'action': 'start'})
                self.assertEqual(r_test3.status, 200)
                fc.ring = 'alarm'
                await fc.voice_wake('你好冰川', None)
                self.assertEqual(fc.wake_calls, [])
                # _ringing ends the test. A fresh wake after that can still stop the alarm.
                fc.stop_wake_test()
                await fc.voice_wake('你好冰川', None)
                self.assertEqual(fc.wake_calls, ['voice'])
                fc.ring = None

                # Hardware mic switch off rejects starting wake_test with 409
                fc.keys.mic_on = False
                r_muted = await cli.post('/api/settings/wake/test', json={'action': 'start'})
                self.assertEqual(r_muted.status, 409)
                fc.keys.mic_on = True

                r_del = await cli.post('/api/settings/wake/custom', json={'action': 'delete', 'raw': j_add['item']['raw']})
                self.assertEqual(r_del.status, 200)
                self.assertEqual(fc.cfg['wake_words'], [wk.PRESETS[0][0]])
                self.assertEqual(fc.cfg['custom_wake_words'], [])
            finally:
                await cli.close()

        asyncio.run(_run())

    @unittest.skipIf(aiohttp is None, 'aiohttp required')
    def test_admin_api_wake_preview_and_custom_mutation(self):
        A = _load_mod('ts_admin_r38', ADMIN_PY)
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / 'xz-hub/data').mkdir(parents=True)
            (t / 'xz-hub/config.yaml').write_text('selected_module:\n  LLM: DeepSeekLLM\n', encoding='utf-8')
            saved = {k: getattr(A, k) for k in (
                'STATE_DIR', 'HUB_DIR', 'HUB_PY', 'HUB_API', 'CLIENT_CFG', 'CLIENT_API',
                'STUDY_STATE', 'HOME_STATE', 'TUTOR_STATE', 'MONITOR_STATE',
                'QQ_CFG_DIR', 'QW_CFG_DIR', 'UPDATE_STATE', 'CLIENT_ALARMS_PATH',
                'MUSIC_LOCAL', 'MUSIC_HUB',
            )}
            A.STATE_DIR = t / 'state'
            A.HUB_DIR = t / 'xz-hub'
            A.HUB_PY = t / 'xz-hub' / '.venv' / 'bin' / 'python'
            A.HUB_API = 'http://127.0.0.1:9'
            A.CLIENT_CFG = t / 'client-cfg' / 'config.json'
            A.CLIENT_API = 'http://127.0.0.1:9'
            A.HOME_STATE = t / 'home-state'
            A.STUDY_STATE = t / 'study-state'
            A.TUTOR_STATE = t / 'tutor-state'
            A.MONITOR_STATE = t / 'mon-state'
            A.QQ_CFG_DIR = t / 'qq-cfg'
            A.QW_CFG_DIR = t / 'qw-cfg'
            A.UPDATE_STATE = t / 'update-state'
            A.CLIENT_ALARMS_PATH = t / 'client-cfg' / 'alarms.json'
            A.MUSIC_LOCAL = t / 'music-local'
            A.MUSIC_HUB = t / 'music-hub'
            for d in (A.STATE_DIR, A.HOME_STATE, A.STUDY_STATE, A.TUTOR_STATE, A.MONITOR_STATE):
                d.mkdir(parents=True, exist_ok=True)
            A.CLIENT_CFG.parent.mkdir(parents=True, exist_ok=True)
            A.CLIENT_CFG.write_text(json.dumps({'wake_words': [wk.PRESETS[0][0]]}), encoding='utf-8')

            async def _run():
                adm = A.Admin()
                app = A.make_app(adm)
                srv = TestServer(app)
                cli = TestClient(srv)
                await cli.start_server()
                try:
                    reload_calls = []
                    async def _cap_reload(sections, reset_device_llm=False):
                        reload_calls.append(sections)
                        return 'ok'
                    adm._notify_hub_reload = _cap_reload
                    origin = f'http://127.0.0.1:{srv.port}'
                    hdr = {'Origin': origin, 'X-TS-Admin': '1'}
                    r_p = await cli.post('/admin/api/wake/preview', headers=hdr, json={'text': '你好小乐', 'readings': ['nǐ', 'hǎo', 'xiǎo', 'yuè']})
                    self.assertEqual(r_p.status, 200)
                    jp = await r_p.json()
                    self.assertTrue(jp['ok'])
                    self.assertEqual(jp['raw'], 'n ǐ h ǎo x iǎo y uè @你好小乐')

                    # 同音词可以存入备选列表，但不应激活或写入 hub 的生效列表。
                    orig = A.CLIENT_CFG.read_bytes()
                    cfg = {'wake_words': [wk.PRESETS[0][0]], 'wake_custom_verify': True}
                    A.CLIENT_CFG.write_text(json.dumps(cfg), encoding='utf-8')
                    alias = 'n ǐ h ǎo x iǎo zh ǐ @你好小纸'
                    response = await cli.post('/admin/api/wake/custom', headers=hdr, json={'action': 'add', 'text': '你好小纸'})
                    self.assertEqual(response.status, 200)
                    saved = await response.json()
                    self.assertFalse(saved['activated'])
                    self.assertIn('同音', saved['note'])
                    before = A.CLIENT_CFG.read_bytes()
                    self.assertIn(alias, json.loads(before)['custom_wake_words'])
                    self.assertEqual(json.loads(before)['wake_words'], cfg['wake_words'])
                    hub = (t / 'xz-hub/config.yaml').read_bytes()
                    self.assertNotIn('你好小纸', hub.decode())
                    reload_calls.clear()
                    payload = {'asr': {'selected': 'MacASR', 'mac': {'base_url': 'http://127.0.0.1:9'}},
                               'wakeup': {'wake_words': [wk.PRESETS[0][0], alias]}}
                    response = await cli.post('/admin/api/settings/voice', headers=hdr, json=payload)
                    self.assertEqual(response.status, 400)
                    self.assertIn('读音相同', (await response.json())['error'])
                    self.assertEqual(A.CLIENT_CFG.read_bytes(), before)
                    self.assertEqual((t / 'xz-hub/config.yaml').read_bytes(), hub)
                    self.assertFalse(reload_calls)
                    A.CLIENT_CFG.write_bytes(orig)
                    r_a = await cli.post('/admin/api/wake/custom', headers=hdr, json={'action': 'add', 'text': '你好小乐', 'readings': ['nǐ', 'hǎo', 'xiǎo', 'yuè']})
                    self.assertEqual(r_a.status, 200)
                    ja = await r_a.json()
                    self.assertTrue(ja['ok'])
                    self.assertEqual(len(ja['voice']['wakeup']['custom_wake_words']), 1)
                    self.assertEqual(len(ja['voice']['wakeup']['wake_words']), 2)
                    self.assertTrue(reload_calls and isinstance(reload_calls[-1], list), f'Bad reload args: {reload_calls}')

                    r_d = await cli.post('/admin/api/wake/custom', headers=hdr, json={'action': 'delete', 'raw': jp['raw']})
                    self.assertEqual(r_d.status, 200)
                    jd = await r_d.json()
                    self.assertEqual(jd['voice']['wakeup']['custom_wake_words'], [])
                    self.assertEqual(jd['voice']['wakeup']['wake_words'], [wk.PRESETS[0][0]])
                    self.assertIn('X-TS-Skip-Hub-Sync', ADMIN_PY.read_text(encoding='utf-8'))
                finally:
                    await cli.close()

            try:
                asyncio.run(_run())
            finally:
                for k, v in saved.items():
                    setattr(A, k, v)

    def test_frontend_static_hygiene_and_js_syntax(self):
        set_js = (V2_DIR / 'settings.js').read_text(encoding='utf-8')
        app_js = (V2_DIR / 'app.js').read_text(encoding='utf-8')
        css_txt = (V2_DIR / 'app.css').read_text(encoding='utf-8')
        adm_html = ADMIN_HTML.read_text(encoding='utf-8')

        for p in (SYS_BIN / 'thinksmart_wakeword.py', CLIENT_ROOT / 'thinksmart_client' / 'assistant.py',
                  CLIENT_ROOT / 'thinksmart_client' / 'settings_api.py', ADMIN_PY):
            ast.parse(p.read_text(encoding='utf-8'), filename=str(p))

        self.assertIn('/api/settings/wake/preview', set_js)
        self.assertIn('/api/settings/wake/custom', set_js)
        self.assertIn('/api/settings/wake/test', set_js)
        self.assertIn('wk-rules', set_js)
        self.assertNotIn('wk-tpl', set_js)
        self.assertIn('return exec()', set_js)
        self.assertIn('maxlength="24"', set_js)
        self.assertIn('compositionstart', set_js)
        self.assertIn('isComposing', set_js)
        self.assertIn('syncPendingAssistant', set_js)
        self.assertIn('ts-wake-test', app_js)
        self.assertIn('api/wake/preview', adm_html)
        self.assertIn('api/wake/custom', adm_html)
        self.assertIn('wk-adm-msg', adm_html)
        self.assertIn('return exec()', adm_html)
        self.assertIn('maxlength="24"', adm_html)
        self.assertIn('compositionstart', adm_html)
        self.assertIn('isComposing', adm_html)
        self.assertNotIn('wkTplBar', adm_html)
        self.assertNotIn('var(--ink)', adm_html)
        adm_py_txt = ADMIN_PY.read_text(encoding='utf-8')
        self.assertIn('小爱同学', adm_py_txt)
        self.assertIn('你好豆包', adm_py_txt)
        if DEV_DIR is not None:
            ah_p = DEV_DIR / 'xiaozhi-hub/main/xiaozhi-server/core/admin/admin_handler.py'
            self.assertIn('isinstance(raw_secs, (list, tuple))', ah_p.read_text(encoding='utf-8'))

        for m in re.finditer(r'(\d+\.\d+)\s*px', css_txt):
            self.fail(f'Decimal px in v2/app.css: {m.group(0)}')
        for m in re.finditer(r'font-size\s*:\s*(\d+)px', css_txt):
            self.assertGreaterEqual(int(m.group(1)), 15, f'Font < 15px in v2/app.css: {m.group(0)}')
        for st in re.finditer(r'<style[^>]*>(.*?)</style>', adm_html, re.S):
            for m in re.finditer(r'(\d+\.\d+)\s*px', st.group(1)):
                self.fail(f'Decimal px in admin index.html: {m.group(0)}')

        self.assertIn('/static/v2/settings.html', app_js)
        v2_html = '\n'.join((V2_DIR / name).read_text(encoding='utf-8')
                            for name in ('index.html', 'settings.html'))
        v2_ids = set(re.findall(r'\bid="([^"]+)"', v2_html))
        js_used = set()
        for js_p in V2_DIR.glob('*.js'):
            txt = js_p.read_text(encoding='utf-8')
            v2_ids.update(re.findall(r'\bid="([^"]+)"', txt))
            js_used.update(re.findall(r"\$\('([A-Za-z0-9_-]+)'\)", txt))
        self.assertEqual(js_used - v2_ids, {'pending'})

        try:
            import gi
            gi.require_version('JavaScriptCore', '4.1')
            from gi.repository import JavaScriptCore
        except Exception:
            JavaScriptCore = None
        if JavaScriptCore is not None:
            ctx = JavaScriptCore.Context.new()
            mode = JavaScriptCore.CheckSyntaxMode.SCRIPT
            for name, txt in (('v2/settings.js', set_js), ('v2/app.js', app_js)):
                _r, exc = ctx.check_syntax(txt, len(txt.encode('utf-8')), mode, name, 1)
                self.assertIsNone(exc, f'{name} JS syntax error: {exc}')
            for i, m in enumerate(re.finditer(r'<script[^>]*>([\s\S]*?)</script>', adm_html)):
                code = m.group(1).strip()
                if code:
                    _r, exc = ctx.check_syntax(code, len(code.encode('utf-8')), mode, f'admin#{i}', 1)
                    self.assertIsNone(exc, f'admin#{i} JS syntax error: {exc}')


if __name__ == '__main__':
    unittest.main(verbosity=2)

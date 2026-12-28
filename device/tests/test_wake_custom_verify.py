"""Default wake checks, independent custom checks and changes while a hit is in flight."""
from __future__ import annotations

import asyncio
import collections
import json
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'xiaozhi-client'))
from thinksmart_client import assistant, config, wake_verify

X, M = assistant.LOCAL_CHECK_LABELS
H = '你好小黑'
X_RAW, M_RAW = assistant.XIAOZHI_DEFAULT_WAKE_WORD, assistant.MUSE_DEFAULT_WAKE_WORD
H_RAW = 'n ǐ h ǎo x iǎo h ēi @你好小黑'


class ReadingTests(unittest.TestCase):
    def test_complete_sound_and_continuation(self):
        check = wake_verify.CustomMatcher([H_RAW, X_RAW, M_RAW])
        for text in (H, '你 好，小 黑', H + '今天天气怎么样', '你好晓黑'):
            self.assertEqual(check.judge(H, text), 'match', text)
        for text in ('', '你好小', '你好小红', '问你好小黑', '你好3小黑', '你好hello小黑', X, M, H + M):
            self.assertNotEqual(check.judge(H, text), 'match', text)
        self.assertEqual(check.judge('未知词', H), 'unavailable')

    def test_chosen_pronunciation_and_ambiguous_phrases(self):
        label = '你好小乐'
        raw = assistant.preview_custom_wake_word(label, ['nǐ', 'hǎo', 'xiǎo', 'yuè'])['raw']
        m = wake_verify.CustomMatcher([raw])
        for phrase in ('你好小月', label):
            self.assertEqual(m.judge(label, phrase), 'match')
        self.assertNotEqual(m.judge(label, '你好小鹿'), 'match')
        m = wake_verify.CustomMatcher([raw, raw.replace(label, '你好小月')])
        self.assertEqual(m.judge(label, label), 'conflict')

    def test_joined_noun_is_not_a_command(self):
        for label, tail in [(H, '板'), ('你好小白', '菜'), ('你好小麦', '克风'),
                            ('你好小熊', '猫'), ('你好小雨', '伞')]:
            matcher = wake_verify.CustomMatcher([assistant.preview_custom_wake_word(label)['raw']])
            self.assertEqual(matcher.judge(label, label + tail), 'compound')
            for cmd in ('点一首歌', '打开相框', '帮我查天气', '，' + tail):
                self.assertEqual(matcher.judge(label, label + cmd), 'match', cmd)
            av, tail_fn = mock.Mock(), mock.Mock()
            av.transcribe.return_value = label + tail
            self.assertFalse(matcher.check(av, label, b'ab', None, tail_fn)[0])
            tail_fn.assert_not_called()

    def test_longer_active_name_is_not_its_own_conflict(self):
        longer = '你好小黑猫'
        matcher = wake_verify.CustomMatcher([H_RAW, assistant.preview_custom_wake_word(longer)['raw']])
        self.assertEqual(matcher.judge(longer, longer + '打开音乐'), 'match')
        self.assertEqual(matcher.judge(H, longer), 'conflict')
        self.assertEqual(matcher.judge(H, H), 'match')

    def test_repeat_and_decoder_fragment_require_complete_second_name(self):
        for label, first, second, accept in [
                ('小麦小麦', '小妹小妹', '小麦小麦', True),
                ('小麦小麦', '小妹小妹', '小妹小妹', False),
                ('小麦小麦', '小麦', '小麦', False),
                ('小白助手', '小 battle show', '小白助手开灯', True),
                ('小白助手', '小 battle show', '小白住手', False),
                (H, '你好小', '你好小黑板', False),
                (H, '你好小时', '你好小智', False)]:
            m = wake_verify.CustomMatcher([assistant.preview_custom_wake_word(label)['raw'], X_RAW])
            av = mock.Mock()
            av.transcribe.side_effect = [first, second]
            word, _, _ = m.check(av, label, b'ab', None, lambda: (b'abc', None))
            self.assertEqual(bool(word), accept, (label, first, second))
            self.assertLessEqual(av.transcribe.call_count, 2)

    def test_retry_masks_older_call_without_changing_backlog(self):
        m = wake_verify.CustomMatcher([H_RAW])
        av = mock.Mock()
        av.transcribe.side_effect = ['你好小', '你好小黑']
        tail = np.full(51200, 0.01, dtype=np.float32)
        tail[:16000] = 0.1
        before = tail.copy()
        self.assertEqual(m.check(av, H, tail[:44000], ([1.5, 2.5], 2.75), lambda: (tail, None))[0], H)
        retry = av.transcribe.call_args.args[0]
        self.assertFalse(retry[:16000].any())
        np.testing.assert_array_equal(retry[16000:], before[16000:])
        np.testing.assert_array_equal(tail, before)

    def test_retry_does_not_move_start_when_hit_was_reported_late(self):
        m = wake_verify.CustomMatcher([H_RAW])
        audio = np.ones(44000, dtype=np.float32)
        extra = np.ones(51200, dtype=np.float32)
        for last in (2.0, 2.5):
            retry = m._retry_audio(H, [], audio, ([1.5, last], 2.75), extra)
            self.assertFalse(retry[:16000].any())
            self.assertTrue(retry[16000:].all())

    def test_final_vowel_retry_only_with_quiet_context_and_only_once(self):
        label = '你好小麦'
        m = wake_verify.CustomMatcher([assistant.preview_custom_wake_word(label)['raw']])
        for background in (0.0, 0.001):
            more = np.full(51200, 0.01, dtype=np.float32)
            more[:16000] = background
            av = mock.Mock()
            av.transcribe.side_effect = ['你好小妹', '你好小妹']
            self.assertFalse(m.check(av, label, more[:44000], ([1.5, 2.5], 2.75), lambda: (more, None))[0])
            self.assertEqual(av.transcribe.call_count, 2)
            second = av.transcribe.call_args.args[0]
            self.assertEqual(len(second) < len(more), not background)
            self.assertEqual(second.dtype, np.float32)

    def test_additional_audio_only_when_needed(self):
        m = wake_verify.CustomMatcher([H_RAW, X_RAW])
        for text, expected, extra, n in [
            (H, H, b'abc', 1), (X, '', b'abc', 1), ('你好小', H, b'abc', 2),
            ('你好小', '', b'ab', 1), ('你好小', '', None, 1), ('', H, b'abc', 2),
        ]:
            av = mock.Mock()
            av.transcribe.side_effect = [text, H]
            later = mock.Mock(return_value=(extra, None))
            word, _, _ = m.check(av, H, b'ab', None, later)
            self.assertEqual((word, av.transcribe.call_count), (expected, n))
            self.assertLessEqual(later.call_count, 1)
            if text in (H, X):
                later.assert_not_called()


class PolicyTests(unittest.TestCase):
    def test_old_preferences_do_not_weaken_builtins_or_enable_custom(self):
        for pref in (False, True, 'muse', 'muse_only', None):
            with tempfile.TemporaryDirectory() as d, mock.patch.object(config, 'PATH', Path(d) / 'config.json'):
                saved = json.dumps(dict(device_id='d', client_id='c', wake_local_verify=pref))
                config.PATH.write_text(saved)
                c = config.load()
                self.assertTrue(c['wake_local_verify'])
                self.assertFalse(c['wake_custom_verify'])
                self.assertEqual(config.PATH.read_text(), saved)
                self.assertEqual(assistant.normalize(c, {'wake_local_verify': False}), {})
                self.assertFalse(assistant.needs_local_check(c, H))

    def test_explicit_legacy_hub_only_for_other_words(self):
        c = dict(config.DEFAULTS, wake_verify='hub')
        for on in (False, True):
            patch = assistant.normalize(c, {'wake_custom_verify': on})
            self.assertEqual(patch['wake_verify'], '')
            self.assertEqual(assistant.view({**c, **patch})['wake_custom_verify'], on)
        for invalid in ('true', 1, None, [], {}):
            with self.assertRaises(ValueError):
                assistant.normalize(c, {'wake_custom_verify': invalid})

    def test_conflicting_readings_block_activation_only(self):
        alias = 'n ǐ h ǎo x iǎo zh ǐ @你好小纸'
        both = [X_RAW, alias]
        cfg = dict(config.DEFAULTS, wake_words=both)
        with self.assertRaisesRegex(ValueError, '读音相同'):
            assistant.normalize(cfg, {'wake_custom_verify': True})
        cfg.update(wake_words=[X_RAW], wake_custom_verify=True)
        with self.assertRaisesRegex(ValueError, '读音相同'):
            assistant.normalize(cfg, {'wake_words': both})
        self.assertEqual(assistant.normalize(cfg, {'wake_words': [alias]})['wake_words'], [alias])
        self.assertIn('custom_wake_words', assistant.normalize(cfg, {'custom_wake_words': [alias]}))
        cfg.update(wake_words=both)
        for patch in ({'wake_sound': 'off'}, {'wake_custom_verify': False}, {'wake_words': [X_RAW]}):
            assistant.normalize(cfg, patch)

    def test_conflict_uses_selected_polyphone_and_muse_setting(self):
        raw = assistant.preview_custom_wake_word('你好小乐', ['nǐ', 'hǎo', 'xiǎo', 'yuè'])['raw']
        moon = assistant.preview_custom_wake_word('你好小月')['raw']
        c = dict(config.DEFAULTS, wake_words=[raw], muse_wake_word=moon, muse_wake_enabled=False)
        assistant.normalize(c, {'wake_custom_verify': True})
        with self.assertRaisesRegex(ValueError, '读音相同'):
            assistant.normalize(c, {'wake_custom_verify': True, 'muse_wake_enabled': True})
        assistant.normalize(c, {'wake_custom_verify': True, 'muse_wake_enabled': True, 'wake_words': [H_RAW]})

    def test_switch_never_changes_spotter_or_sensitivity(self):
        for level in assistant.wake_levels():
            for words, muse_word in (([X_RAW], M_RAW), ([H_RAW, X_RAW], M_RAW), ([X_RAW], H_RAW)):
                c = dict(config.DEFAULTS, **level['set'], wake_words=words, muse_wake_enabled=True, muse_wake_word=muse_word)
                for en in (False, True):
                    before = assistant.kws_spec_key(c, en_phones=en)
                    for on in (True, False):
                        changed = dict(c, wake_local_verify=False, wake_custom_verify=on)
                        self.assertEqual(before, assistant.kws_spec_key(changed, en_phones=en))
                        self.assertEqual(assistant.wake_strictness(c), assistant.wake_strictness(changed))
                        self.assertEqual(assistant.view(changed)['wake_label'], assistant.label_of(words[0]))
                        for label in (X, M):
                            self.assertTrue(assistant.needs_local_check(changed, label))
                        self.assertEqual(assistant.needs_local_check(changed, H), on)


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        try:
            from thinksmart_client import app
        except (ImportError, OSError) as exc:
            self.skipTest(f'client runtime required: {exc}')
        self.app = app
        c = self.c = app.Client.__new__(app.Client)
        c.cfg = dict(config.DEFAULTS, wake_words=[X_RAW, H_RAW], muse_wake_enabled=True)
        c.assistant_lock = asyncio.Lock()
        c.kws = mock.Mock()
        c.asr_verify = mock.Mock(last_ms=5)
        c.asr_verify.look.return_value = ('', 'asr_no', '无')
        c.asr_verify.transcribe.return_value = H
        c._muse_plugin_enabled = lambda: True
        c._intercom_active = c._muse_call_active = lambda: False
        c.in_turn = lambda: False
        c.state = 'idle'
        c.set_state = lambda value, **kw: setattr(c, 'state', value)
        c.backlog = c.verifier = c.ring = None
        c.hub = types.SimpleNamespace(connected=True)
        c.keys = types.SimpleNamespace(mic_on=True)
        c.ptt_held = c.uploading = c.vad_ended = False
        c._reply_gen = c._wake_cfg_seq = 0
        c.wake = mock.AsyncMock()
        c.chime = c.play = mock.Mock()
        c.events = mock.Mock()
        c._maybe_start_asr()

    async def test_hot_toggle_never_rebuilds_or_replaces_default_asr(self):
        c = self.c
        av, kws = c.asr_verify, c.kws
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, 'PATH', Path(d) / 'client.json'), \
                mock.patch.object(self.app, '_build_kws') as build, mock.patch.object(wake_verify, 'make') as hub:
            for on in (True, False):
                r = await c.set_assistant({'wake_custom_verify': on})
                self.assertEqual((r['wake_local_verify'], r['wake_custom_verify']), (True, on))
                self.assertEqual(json.loads(config.PATH.read_text())['wake_custom_verify'], on)
                self.assertEqual(bool(c._custom_matcher), on)
                self.assertIs(av, c.asr_verify)
                self.assertIs(kws, c.kws)
            self.assertEqual(c._wake_cfg_seq, 2)
            build.assert_not_called()
            hub.assert_not_called()

    async def test_custom_only_does_no_extra_work_until_enabled(self):
        c = self.c
        c.cfg.update(wake_words=[H_RAW], muse_wake_enabled=False)
        c.asr_verify.reset_mock()
        c._maybe_start_asr()
        c.asr_verify.start.assert_not_called()
        await c.voice_wake(H, None)
        c.wake.assert_awaited_once()
        c.asr_verify.transcribe.assert_not_called()
        c.cfg.update(wake_custom_verify=True)
        c._maybe_start_asr()
        c.asr_verify.start.assert_called_once()
        await c.voice_wake(H, b'a')
        c.asr_verify.transcribe.assert_called_once()
        self.assertEqual(c.wake.await_count, 2)
        c.asr_verify.look.assert_not_called()

    async def test_no_bypass_when_ringing_interrupting_or_testing(self):
        c = self.c
        c.verifier = mock.Mock()
        c.cfg['wake_local_verify'] = False
        for label in (X, M):
            for mode in ('normal', 'ring', 'interrupt', 'trial'):
                c.ring = object() if mode == 'ring' else None
                c.in_turn = lambda: mode == 'interrupt'
                c._wake_test_until = time.monotonic() + 2 if mode == 'trial' else 0
                await c.voice_wake(label, b'a')
                c.wake.assert_not_called()
        self.assertEqual(c.asr_verify.look.call_count, 8)
        c.verifier.check.assert_not_called()
        self.assertFalse(c.events.publish.call_args.args[1]['ok'])

    async def test_missing_or_failed_recogniser_cannot_pass_unchecked(self):
        c = self.c
        c.asr_verify.ready.return_value = False
        for label in (X, M):
            await c.voice_wake(label, None)
            for why in ('short_audio', 'short_unclear', 'local_error', 'local_unavailable', 'other'):
                c.kws.verify_local_hit.return_value = True, why
                self.assertFalse(c._local_wake_check(c.kws, b'a', label, None)[0])
            c.kws.verify_local_hit.return_value = True, 'local_ok'
            self.assertEqual(c._local_wake_check(c.kws, b'a', label, None)[0], label)
        c.cfg.update(wake_custom_verify=True)
        c._maybe_start_asr()
        await c.voice_wake(H, b'a')
        c.wake.assert_not_called()

    async def test_pending_builtin_preempts_custom_and_keeps_route(self):
        c = self.c
        c.cfg['wake_custom_verify'] = True
        c._maybe_start_asr()
        def heard(*_):
            c._wake_more.append((M, b'b', None, None))
            return H
        c.asr_verify.transcribe.side_effect = heard
        c.asr_verify.look.return_value = (M, 'asr_ok', M)
        await c.voice_wake(H, b'a')
        c.wake.assert_awaited_once_with('voice', chimed=False, route='muse', wake_label=M)
        c.asr_verify.look.assert_called_once()
        self.assertIsNone(c._wake_more)

    async def test_suspect_custom_tail_yields_to_default(self):
        c = self.c
        c._wake_more = collections.deque([(X, b'x', None, None)])
        self.assertEqual(c._with_more_sound(b'a', [], None, None, time.monotonic()+3,
                                            yield_to_default=True), (None, None))

    async def test_full_custom_retry_also_yields_to_queued_default(self):
        c = self.c
        for label in (X, M):
            c._wake_more = collections.deque([(label, b'x', None, None)])
            self.assertEqual(c._with_more_sound(b'a', [bytes(7200)], None, None, time.monotonic()-1,
                                                yield_to_default=True), (None, None))

    async def test_spurious_default_does_not_erase_verified_custom_command(self):
        c = self.c
        c.cfg['wake_custom_verify'] = True
        c._maybe_start_asr()
        c._wake_more = collections.deque()
        original = [np.zeros(320, np.float32)] * 3
        backlog = collections.deque(original)
        def heard(*_):
            c._wake_more.append((M, np.zeros(8000, np.float32), None, original[0]))
            return H
        c.asr_verify.transcribe.side_effect = heard
        word, why, _ = await c._second_look(c.kws, H, np.ones(16000, np.float32), None, backlog)
        self.assertEqual((word, why, c._wake_heard), (H, 'custom_match', H))
        self.assertEqual(len(backlog), len(original))
        self.assertIsNone(c._wake_more)
        c.asr_verify.look.assert_called_once()
        c.kws.hold_refractory.assert_called_once()

    async def test_stale_custom_result_is_discarded(self):
        c = self.c
        c.cfg['wake_custom_verify'] = True
        c._maybe_start_asr()
        def stale(*_):
            c._wake_cfg_seq += 1
            return H
        c.asr_verify.transcribe.side_effect = stale
        await c.voice_wake(H, b'a')
        c.wake.assert_not_called()
        self.assertEqual(c.state, 'idle')

    async def test_old_hub_cannot_reroute_custom_to_unchecked_builtin(self):
        c = self.c
        c.verifier = mock.Mock()
        for label in (X, M):
            c.verifier.check.return_value = {'ok': True, 'why': label}
            self.assertFalse((await c._check_wake(H, b'a'))['ok'])


if __name__ == '__main__':
    unittest.main()

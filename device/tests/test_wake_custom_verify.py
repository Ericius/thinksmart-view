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


class DistantSpeechTests(unittest.TestCase):
    meta = ([1.0, 1.2, 1.5, 1.85], 2.5)

    def setUp(self):
        self.check = wake_verify.CustomMatcher([H_RAW, X_RAW, M_RAW])

    @staticmethod
    def speech(background=0.004, voice=0.012):
        more = np.full(46400, background, dtype=np.float32)
        more[16000:29600] = voice
        return more

    def test_noun_endings_do_not_eat_continuous_commands(self):
        for label, noun, command in [
                ('你好小明', '你好小明星。', '星期几'),
                ('你好小白', '你好小白云', '云音乐放一首歌'),
                ('你好小鹿', '你好小路角', '打开相框'),
                ('你好小雪', '你好小学人', '人在哪里'),
                ('你好小蓝', '你好小蓝牙', '，牙齿怎么保护')]:
            m = wake_verify.CustomMatcher([assistant.preview_custom_wake_word(label)['raw']])
            self.assertEqual(m.judge(label, noun), 'compound', noun)
            self.assertEqual(m.judge(label, label + command), 'match', command)
            self.assertEqual(m.judge(label, label + '，' + noun[len(label):]), 'match')

    def test_foreground_retry_keeps_only_the_timed_phrase(self):
        more = self.speech()
        before = more.copy()
        for first in ('啊你好小黑', '你你好小黑', '你好大黑'):
            av = mock.Mock()
            av.transcribe.side_effect = [first, H + '开灯']
            later = mock.Mock(return_value=(more, None))
            self.assertEqual(self.check.check(av, H, more[:40000], self.meta, later)[0], H)
            later.assert_called_once_with()
            self.assertEqual(av.transcribe.call_count, 2)
            clip, meta = av.transcribe.call_args.args
            self.assertIsNone(meta)
            np.testing.assert_array_equal(clip, before[12480:36320])
        np.testing.assert_array_equal(more, before)

    def test_ambiguous_name_end_or_lost_onset_keeps_normal_retry(self):
        more = self.speech()
        for first in ('你好小灰', '梨好小黑开灯', '你好小'):
            av = mock.Mock()
            av.transcribe.side_effect = [first, H]
            self.assertEqual(self.check.check(av, H, more[:40000], self.meta, lambda: (more, None))[0], H)
            self.assertEqual(len(av.transcribe.call_args.args[0]), len(more))

    def test_suffix_cannot_stand_in_for_the_name(self):
        more = self.speech()
        for label, heard in [('小可同学', '小 k 同学'), ('小可同学', '小车同学'),
                             ('小白助手', '小贝助手'), ('小林管家', '小宁管家')]:
            m = wake_verify.CustomMatcher([assistant.preview_custom_wake_word(label)['raw']])
            av = mock.Mock()
            av.transcribe.side_effect = [heard, label]
            self.assertEqual(m.check(av, label, more[:40000], self.meta, lambda: (more, None))[0], label)
            self.assertEqual(len(av.transcribe.call_args.args[0]), len(more), label)

    def test_low_room_noise_only_filters_a_private_copy(self):
        more = self.speech(background=0.0005)
        before = more.copy()
        av = mock.Mock()
        av.transcribe.side_effect = ['你好大黑', H]
        self.assertEqual(self.check.check(av, H, more[:40000], self.meta, lambda: (more, None))[0], H)
        clip = av.transcribe.call_args.args[0]
        self.assertFalse(np.shares_memory(clip, more))
        self.assertEqual(clip.dtype, np.float32)
        self.assertAlmostEqual(float(clip[6000]), 0.0012)
        np.testing.assert_array_equal(more, before)

    def test_quoting_or_conflicting_speech_cannot_be_cut_into_a_call(self):
        more = self.speech()
        for first in ('他说你好小黑', '问你好小黑', '不要喊你好小黑', '啊你好小黑板',
                      '你3好小黑', '你好天气预报', '对你好小伙我们', '你好小黑板', H + X, M):
            av, later = mock.Mock(), mock.Mock(return_value=(more, None))
            av.transcribe.side_effect = [first, H]
            self.assertFalse(self.check.check(av, H, more[:40000], self.meta, later)[0], first)
            later.assert_not_called()

    def test_recovery_requires_the_literal_complete_name_and_new_audio(self):
        more = self.speech()
        for extra, second in [(None, H), (more[:40000], H), (more, '你好晓黑'), (more, '你好小'),
                              (more, '你好小黑板'), (more, X), (more, H + M)]:
            av = mock.Mock()
            av.transcribe.side_effect = ['啊你好小黑', second]
            later = mock.Mock(return_value=(extra, None))
            self.assertFalse(self.check.check(av, H, more[:40000], self.meta, later)[0], second)
            self.assertEqual(av.transcribe.call_count, 2 if extra is more else 1)
            later.assert_called_once_with()

    def test_no_new_retry_for_loud_or_unreliable_segments(self):
        more = self.speech()
        for audio, meta in [
                (self.speech(voice=0.05), self.meta), (self.speech(background=0.011), self.meta),
                (self.speech(voice=0), self.meta), (self.speech(background=np.nan), self.meta),
                (more, None), (more, ([], 2.5)), (more, ([1, 1.1, 1.2, 1.3], 2.5)),
                (more, ([1, 1.2, 1.5, 1.85], float('nan'))), (more, ([1, 1.4, 1.2, 1.85], 2.5)),
                (more, ([1, 1.2, 1.5, 1.85], 1.7)), (more, ([0.1, 0.5, 1.3, 1.7], 2.5))]:
            av, later = mock.Mock(), mock.Mock()
            av.transcribe.return_value = '啊你好小黑'
            self.assertFalse(self.check.check(av, H, audio[:40000], meta, later)[0])
            later.assert_not_called()

    def test_competing_speech_needs_literal_name_and_stable_continuation(self):
        more = self.speech(background=0.008)
        before = more.copy()
        for first, second, wanted in [
                ('啊你好小黑', H, H), ('回你好小黑今天', H + '今天几度', H),
                ('回你好小黑今天', H + '明天几度', ''), ('回你好小黑今天', H, ''),
                ('啊你好小黑', '你好晓黑', ''), ('嗯你好小黑', H + '板', ''),
                ('啊你好小黑', H + X, ''), ('啊你好小黑', '你好小', '')]:
            av = mock.Mock()
            av.transcribe.side_effect = [first, second]
            later = mock.Mock(return_value=(more, None))
            got = self.check.check(av, H, more[:40000], self.meta, later)
            self.assertEqual(got[0], wanted, (first, second))
            later.assert_called_once_with()
            self.assertEqual(av.transcribe.call_count, 2)
            np.testing.assert_array_equal(av.transcribe.call_args.args[0], before[12480:36320])
        np.testing.assert_array_equal(more, before)

    def test_competing_speech_cannot_crop_a_quote_or_longer_name(self):
        more = self.speech(background=0.008)
        for first in ('他说你好小黑开灯', '问你好小黑', '讨论你好小黑今天', '这个你好小黑今天',
                      '啊你好小黑板开灯', '啊你好小黑子', '你好小黑板', '嗯你好小黑' + M,
                      '请你好小黑今天', '嘿你好小灰今天', '你3好小黑', '你听到你好小黑吗',
                      '喂你好小黑', '昨天晚上你好小黑帮我', '啊你好小黑这句话'):
            av, later = mock.Mock(), mock.Mock(return_value=(more, None))
            av.transcribe.side_effect = [first, H + '今天']
            self.assertFalse(self.check.check(av, H, more[:40000], self.meta, later)[0], first)
            later.assert_not_called()

    def test_weak_command_needs_both_command_and_audio_after_the_hit(self):
        more = self.speech(background=0.0005)
        more[33600:35200] = 0.010
        before = more.copy()
        for first, second, wanted in [
                ('你好漂亮帮我', H + '帮我开灯', H), ('你好起到原音量', H + '音量', H),
                ('你好漂亮帮我', H, ''), ('你好漂亮帮我', H + '开灯', ''),
                ('你好漂亮帮我', '你好晓黑帮我', ''), ('你好漂亮帮我', H + '帮我' + X, '')]:
            av = mock.Mock()
            av.transcribe.side_effect = [first, second]
            got = self.check.check(av, H, more[:40000], self.meta, lambda: (more, None))
            self.assertEqual(got[0], wanted, (first, second))
            self.assertEqual(av.transcribe.call_count, 2)
            np.testing.assert_array_equal(av.transcribe.call_args.args[0], before[13440:33920])
        np.testing.assert_array_equal(more, before)
        for value in (0, 0.0005, np.nan):
            more[33600:35200] = value
            av = mock.Mock()
            av.transcribe.side_effect = ['你好漂亮帮我', H + '帮我']
            self.assertFalse(self.check.check(av, H, more[:40000], self.meta, lambda: (more, None))[0])
            self.assertEqual(av.transcribe.call_count, 1)

    def test_weak_greeting_or_unrelated_tail_never_enough(self):
        more = self.speech(background=0.0005)
        more[33600:35200] = 0.010
        for first in ('你好老公老家', '你好老婆好我', '你好天气预报', '你好老金',
                      '你好表亲', '你好天气帮', '请你替我帮我', '你好不是帮我', '你好今天一切都好帮我'):
            av, later = mock.Mock(), mock.Mock(return_value=(more, None))
            av.transcribe.side_effect = [first, H + '帮我']
            self.assertFalse(self.check.check(av, H, more[:40000], self.meta, later)[0], first)
            later.assert_not_called()

    def test_masked_call_needs_reliable_timing_and_complete_window(self):
        more = self.speech(background=0.008)
        for samples, meta, later_audio in [
                (more, self.meta, None), (more, self.meta, more[:40000]),
                (more, (self.meta[0], 1.9), more[:40100]),
                (more, (self.meta[0], float('nan')), more), (more, None, more),
                (self.speech(background=0.011), self.meta, more),
                (self.speech(background=0.014, voice=0.023), self.meta, more)]:
            av = mock.Mock()
            av.transcribe.side_effect = ['啊你好小黑', H]
            got = self.check.check(av, H, samples[:40000], meta, lambda: (later_audio, None))
            self.assertFalse(got[0])
            self.assertEqual(av.transcribe.call_count, 1)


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

    async def test_masked_custom_does_not_take_second_pass_ahead_of_builtin(self):
        c = self.c
        c.cfg['wake_custom_verify'] = True
        c._maybe_start_asr()
        more = DistantSpeechTests.speech(background=0.008)
        for label in (X, M):
            c._wake_more = collections.deque()
            def first(*_):
                c._wake_more.append((label, more, None, None))
                return '啊你好小黑'
            c.asr_verify.transcribe.side_effect = first
            c.asr_verify.transcribe.reset_mock()
            c.asr_verify.look.return_value = (label, 'asr_ok', label)
            word, _, _ = await c._second_look(c.kws, H, more[:40000], DistantSpeechTests.meta,
                                              collections.deque([more[40000:]]))
            self.assertEqual(word, label)
            self.assertEqual(c.asr_verify.transcribe.call_count, 1)
            self.assertIsNone(c._wake_more)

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

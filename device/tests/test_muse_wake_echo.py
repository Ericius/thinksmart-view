"""Offline wake checks with synthesized waveforms, no microphone, speaker or network."""
from __future__ import annotations

from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

import numpy as np

base = Path(__file__).resolve().parents[1]
for path in (base / 'xiaozhi-client', base / 'system/bin', Path('/opt/thinksmart/client/current')):
    if path.is_dir() and str(path) not in sys.path:
        sys.path.append(str(path))

from thinksmart_client import app, muse_reading as reader, wake_asr as wa

LONG = ([.32, .4, .64, .68, .8, .88, 1.04, 1.08, 1.24, 1.36], 1.6)
SHORT = ([.64, .68, .84, .92, 1.08, 1.12, 1.16, 1.20, 1.32, 1.48], 1.6)
FAST = ([.52, .6, .72, .76, .84, .88, .96, 1., 1.12, 1.2], 1.6)
MU, XZ = wa.MUSE_LABEL, wa.XIAOZHI_LABEL


def example(hz=2800, meta=LONG):
    stop = round(meta[0][-2] * 16000) - 1600
    samples = np.arange(25600) / 16000
    x = np.sin(2 * np.pi * 230 * samples)
    x[stop - 1440:stop] = np.sin(2 * np.pi * hz * samples[stop - 1440:stop])
    return (.05 * x).astype(np.float32)


class SimilarSpeech(unittest.TestCase):
    def listen(self, audio, meta=LONG, text='你好没有事', level=2, label=MU):
        av = wa.AsrVerifier('.')
        av.transcribe = Mock(return_value=text)
        tail = Mock(return_value=(np.pad(audio, (0, 640)), None))
        result = av.look(label, audio, meta, strict=level, later=tail)
        self.assertLessEqual(av.transcribe.call_count, 2)
        self.assertLessEqual(tail.call_count, 1)
        return result[:2]

    def test_bare_other_name_during_reading_and_clear_retry(self):
        audio = example()
        for level in (0, 1, 2):
            for text in ('小你好小泽', '小你好小杰'):
                self.assertEqual(self.listen(audio, text=text, level=level, label=XZ)[0], '')
            self.assertEqual(self.listen(audio, text='小你好小智', level=level, label=XZ)[0], XZ)
        for text in ('你好小杰', '你好小泽', '小你好小杰继续读'):
            self.assertEqual(self.listen(audio, text=text, level=1, label=XZ)[0], XZ)
        av = wa.AsrVerifier('.')
        av.transcribe = Mock(side_effect=['小你好小泽', XZ])
        self.assertEqual(av.look(XZ, audio, LONG, strict=1)[0], XZ)
        self.assertEqual(av.transcribe.call_count, 2)

    def test_two_independent_cues_required(self):
        for level in (0, 1, 2):
            with self.subTest(level=level):
                self.assertEqual(self.listen(example(), level=level), ('', 'asr_other_sh'))
                self.assertEqual(self.listen(example(6200), level=level)[0], MU)
                self.assertEqual(self.listen(example(meta=SHORT), SHORT, level=level)[0], MU)
                self.assertEqual(self.listen(example(meta=FAST), FAST, level=level)[0], '')
                self.assertEqual(self.listen(example() * .03, level=level)[0], '')

    def test_no_decision_from_click_hiss_silence_or_invalid_timing(self):
        x = example()
        for timing in (None, ([], 1.6), (LONG[0][:8], 1.6), (LONG[0], .1), (LONG[0], 9.),
                       (LONG[0], float('nan')), (LONG[0][::-1], 1.6), ([.8] * 10, 1.6)):
            self.assertEqual(self.listen(x, timing)[0], MU)
        hiss = .05 * np.sin(np.arange(len(x)) * (2 * np.pi * 2800 / 16000))
        click = np.zeros_like(x)
        click[17000] = .5
        for sound in (click, np.zeros_like(x), hiss, x[:600], x * float('nan')):
            self.assertEqual(self.listen(sound)[0], MU)

    def test_first_window_keeps_its_clock_when_backlog_grows(self):
        x = example()
        padded = np.pad(x, (0, 1920))
        self.assertEqual(self.listen(padded, (LONG[0], 1.72))[0], '')
        self.assertEqual(self.listen(x, (list(t + 20 for t in LONG[0]), 21.6))[0], '')
        self.assertEqual(self.listen(x, text='你好没有四')[0], MU)
        self.assertEqual(self.listen(x, text='你好没有丝')[0], MU)
        self.assertEqual(self.listen(x, text=MU)[0], MU)
        self.assertEqual(self.listen(x, text=XZ, label=XZ)[0], XZ)
        self.assertEqual(self.listen(x, text='你好没有时间')[0], '')


class ReaderGuard(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        rng = np.random.default_rng(42)
        self.ref, self.speech = rng.normal(0, .06, (2, 25600)).astype(np.float32)
        # Strong playback at the start, then a separate voice over weaker leakage.
        self.mic = .65 * self.ref
        self.mic[6400:] = self.speech[6400:] + .18 * self.ref[6400:]
        self.match = (self.mic, self.ref, False)
        self.player = NS(buffered=lambda: 0.)
        self.c = c = object.__new__(app.Client)
        c.cfg = {}
        c.audio = NS(player=self.player)
        c._asr_ready = lambda _: True
        c._local_strict_level = lambda: 2
        c._words_on = lambda: frozenset((MU, XZ))
        c.asr_verify = wa.AsrVerifier('.')
        c._muse_reader = self.job = reader.Reading(c, None, '', ['a'], lambda *_: '')
        self.job.owns = True
        self.job.reference.append(self.ref)

    async def test_fuzzy_muse_needs_playback_evidence_through_both_halves(self):
        faint = .05 * self.ref + .09 * self.speech
        self.assertFalse(reader._speaker_match(faint, self.ref)[2])
        guard = await self.job.wake_guard(faint, 0, 0, muse_hit=LONG)
        for why in ('asr_name_far', 'asr_name_far_2'):
            verify = Mock(return_value=(MU, why))
            self.assertEqual(guard(verify, None), ('', 'reading_echo'))
            verify.assert_called_once()
        for label, why in ((MU, 'asr_name'), (XZ, 'asr_xz_near')):
            self.assertEqual(guard(Mock(return_value=(label, why)), None), (label, why))
        # A quiet separate voice or an uncertain clock must not be suppressed.
        keep = (MU, 'asr_name_far_2')
        for span in (slice(5120, 12800), slice(12800, 23360)):
            mixed = faint.copy()
            mixed[span] = .06 * self.speech[span]
            check = await self.job.wake_guard(mixed, 0, 0, muse_hit=LONG)
            self.assertEqual(check(Mock(return_value=keep), None), keep)
        for signal, timing in ((faint, None), (faint, ([], 1.6)), (faint * 5, LONG)):
            check = await self.job.wake_guard(signal, 0, 0, muse_hit=timing)
            self.assertEqual(check(Mock(return_value=keep), None), keep)
        def pause_during_check(retry):
            self.job.version += 1
            return keep
        self.assertEqual(guard(pause_during_check, None), keep)

    def test_moderate_speaker_residual_alone_is_not_an_independent_call(self):
        self.assertTrue(reader._clean_first(self.mic, self.match, SHORT))
        self.assertFalse(reader._clean_first(self.mic, self.match, LONG))
        self.assertFalse(reader._clean_first(self.mic, self.match, None))
        overlap = self.mic.copy()
        overlap[:6400] = .25 * self.ref[:6400]
        self.assertTrue(reader._clean_first(overlap, (overlap, self.ref, False), SHORT))
        weak = .10 * self.mic
        self.assertFalse(reader._clean_first(weak, (weak, self.ref, False), SHORT))
        residual = .1 * self.ref + .20 * self.speech
        self.assertFalse(reader._clean_first(residual, (residual, self.ref, False), SHORT))
        self.assertFalse(reader._clean_first(self.speech, (self.speech, self.ref, False), SHORT))
        lead = self.mic.copy()
        lead[:6400], lead[6400:] = self.speech[:6400], .7 * self.ref[6400:]
        self.assertFalse(reader._clean_first(lead, (lead, self.ref, False), SHORT))

    async def test_assisted_first_pass_is_private_and_reuses_clean_prefix_for_retry(self):
        cmd = np.full(640, .05, dtype=np.float32)
        raw = self.mic.copy()
        full = np.concatenate((raw, cmd, cmd))
        self.c.asr_verify.transcribe = transcribe = Mock(side_effect=['背景声', MU])
        self.c._with_more_sound = Mock(return_value=(full, (SHORT[0], 1.68)))
        with patch.object(reader, '_speaker_match', return_value=self.match), \
                patch.object(reader, '_reduce_leak', wraps=reader._reduce_leak) as reduce:
            word, _, captured = await self.c._second_look(NS(), MU, self.mic, SHORT, [cmd])
        self.assertEqual(word, MU)
        reduce.assert_called_once()
        self.c._with_more_sound.assert_called_once()
        self.assertEqual(transcribe.call_count, 2)
        a, b = (call.args[0] for call in transcribe.call_args_list)
        self.assertLess(np.linalg.norm(a[:6400]), .01)
        np.testing.assert_array_equal(a, b[:len(a)])
        np.testing.assert_array_equal(b[len(raw):], full[len(raw):])
        np.testing.assert_array_equal(self.mic, raw)
        np.testing.assert_array_equal(captured, full[:len(captured)])

    async def test_no_extra_decodes_or_filter_on_unrelated_hits(self):
        for label, timing in ((XZ, SHORT), (MU, LONG), (MU, None)):
            self.c.asr_verify.transcribe = Mock(return_value=label)
            self.c._with_more_sound = Mock()
            with patch.object(reader, '_speaker_match', return_value=self.match), \
                    patch.object(reader, '_reduce_leak') as reduce:
                word, _, sound = await self.c._second_look(NS(), label, self.mic, timing, [])
            self.assertEqual(word, label)
            self.assertIs(sound, self.mic)
            self.c.asr_verify.transcribe.assert_called_once()
            self.c._with_more_sound.assert_not_called()
            reduce.assert_not_called()

    async def test_reference_expired_or_playback_only(self):
        with patch.object(reader, '_speaker_match', return_value=self.match) as match, \
                patch.object(reader, '_reduce_leak') as reduce:
            guard = await self.job.wake_guard(self.mic, 0, 0, muse_hit=SHORT)
            check, retry = Mock(), Mock()
            self.job.version += 1
            guard(check, retry)
            check.assert_called_once_with(retry)
            match.return_value = self.mic, self.ref, True
            guard = await self.job.wake_guard(self.mic, 0, 0, muse_hit=SHORT)
            self.assertEqual(guard(check, retry), ('', 'reading_echo'))
            check.assert_called_once()
            retry.assert_not_called()
            reduce.assert_called_once()  # prepared during the wait, never used after a pause

    async def test_failed_filter_falls_back_to_the_original_asr_pair(self):
        tail = np.pad(self.mic, (0, 640))
        self.c.asr_verify.transcribe = Mock(side_effect=['背景声', MU])
        self.c._with_more_sound = Mock(return_value=(tail, None))
        with patch.object(reader, '_speaker_match', return_value=self.match), \
                patch.object(reader, '_reduce_leak', side_effect=ValueError) as reduce, \
                self.assertLogs(reader.log, level='WARNING'):
            word, _, sound = await self.c._second_look(NS(), MU, self.mic, SHORT, [])
        self.assertEqual(word, MU)
        self.assertIs(sound, self.mic)
        reduce.assert_called_once()
        a, b = self.c.asr_verify.transcribe.call_args_list
        self.assertIs(a.args[0], self.mic)
        self.assertIs(b.args[0], tail)

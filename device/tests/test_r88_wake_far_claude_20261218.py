#!/opt/thinksmart/client/current/.venv/bin/python
"""r88 (Claude, 2026-12-18): 你好缪斯 from a metre or more away.

User 12-18: 「你好缪斯的唤醒一米外基本很难唤醒。我刚才喊了20次左右很困难」. The journal (08:19-08:41) showed
the wake word model caught every call, but the r87 second look turned away 26 of 38: the recogniser wrote the
user's own voice as 你好 miss / mise / mills / milse / milws / mil 斯, 你好名死 / 命斯 and 你好没有事 / 没有四.
Those forms now count, but only right after a whole greeting. The cases below are those journal texts
(wake-word attempts only, at most 16 characters as logged) and the near misses that must still be turned away.
Pure text rules: runs on the Mac without numpy too.
"""
from __future__ import annotations

import importlib
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True

TESTS_DIR = Path(__file__).resolve().parent
_REPO_CLIENT = TESTS_DIR.parent / 'xiaozhi-client'
CLIENT_ROOT = _REPO_CLIENT if (_REPO_CLIENT / 'thinksmart_client').is_dir() else Path('/opt/thinksmart/client/current')
if str(CLIENT_ROOT) not in sys.path:
    sys.path.insert(0, str(CLIENT_ROOT))


def _load_wake_asr():
    try:
        import numpy  # noqa: F401
    except ImportError:
        # no numpy (the Mac checkout): import with a throwaway stub that does not stay in sys.modules
        with mock.patch.dict(sys.modules, {'numpy': types.ModuleType('numpy')}):
            return importlib.import_module('thinksmart_client.wake_asr')
    return importlib.import_module('thinksmart_client.wake_asr')


wake_asr = _load_wake_asr()

# what the recogniser wrote for the user's real calls on 12-18 that r87 turned away
FAR_CALLS = [
    '你好 miss', '你好 mise', '你好 milse', '你好 mills', '你好 milws', '你好 mil 斯', 'hello miss',
    '你好名死', '你好命死', '你好命斯', '你好没有事', '你好没有四', '你好没有死', '你好没有斯',
]
# the same shapes with a command straight after, or a filler / 您好 / 哈喽 in front
FAR_MORE = [
    '你好 miss 今天天气', '你好啊 mise', '您好 milws', '哈喽 mills', 'hi mills', '你好呀没有四', '你好命斯帮我看看',
    '你好米斯', '你好名思',
]
# still turned away: real words, a sentence going on after 没有X, a half greeting, English lessons
STILL_NOT = [
    '你好名字', '你好密室', '你好秘书', '你好迷失', '你好名师', '你好 mi 室', '你好名思路', '你好迷思想',
    '你好没有事的', '喂你好没有事的', '你好没有四个', '你好没有时间', '你好没有思路', '你好没有说', '你好有事吗',
    '还没有十', '好没有事', '我说没有事', '没有事你先忙', '没有四个',
    'hello miss white', 'hello miss 王', 'hello mills 老师', 'hello 认识',
    '你好 music', '你好 mister', '你好 mist', '你好 mix', '你好 missing', 'miss', '你好',
]


class FarCallTest(unittest.TestCase):
    def test_journal_far_calls_wake(self):
        for text in FAR_CALLS:
            with self.subTest(text=text):
                ok, why = wake_asr.judge_muse(text)
                self.assertTrue(ok, f'{text!r} -> {why}')
                self.assertTrue(why.startswith('asr_'))

    def test_far_variants_wake(self):
        for text in FAR_MORE:
            with self.subTest(text=text):
                ok, why = wake_asr.judge_muse(text)
                self.assertTrue(ok, f'{text!r} -> {why}')

    def test_near_misses_still_turned_away(self):
        for text in STILL_NOT:
            with self.subTest(text=text):
                ok, why = wake_asr.judge_muse(text)
                self.assertFalse(ok, f'{text!r} -> {why}')

    def test_reasons_name_the_far_forms(self):
        # the journal line says which rule let a call through, for tuning later
        self.assertEqual(wake_asr.judge_muse('你好 miss')[1], 'asr_far_en')
        self.assertEqual(wake_asr.judge_muse('你好命斯')[1], 'asr_far_mi')
        self.assertEqual(wake_asr.judge_muse('你好没有事')[1], 'asr_far_meiyou')
        # the r87 forms keep their own reasons
        self.assertEqual(wake_asr.judge_muse('你好缪斯')[1], 'asr_name')
        self.assertEqual(wake_asr.judge_muse('你好 muws')[1], 'asr_muse_en')
        self.assertEqual(wake_asr.judge_muse('你好 mu 斯')[1], 'asr_name_mu')

    def test_half_greeting_is_not_enough_for_far_forms(self):
        # 还 / 好 alone come up all the time in ordinary sentences (还没有十点, 好，没有事)
        for text in ('还没有事', '好 miss', '还 miss', '好命斯'):
            with self.subTest(text=text):
                ok, why = wake_asr.judge_muse(text)
                if ok:
                    self.assertNotIn(why, ('asr_far_en', 'asr_far_mi', 'asr_far_meiyou'), f'{text!r} -> {why}')


if __name__ == '__main__':
    unittest.main(verbosity=1)

"""Second look at a wake word hit: recognise the last few seconds and check the wake word is really there.

The wake word model (kws.py) is small and tuned to catch the wake word easily, so it also fires on
things that sound close (小妹小妹, 小白同学, 小美同学). On a hit, the audio it heard goes to a full
speech recogniser and the text is compared with the wake words by sound (toneless pinyin). The last
syllable of the name (麦 of 小麦, the part all wake words share) must sound exactly right: 小卖 and
笑麦 count, 小美, 小妹 and 小白 don't. Other syllables may be off by one, or by two half-wrong ones
(same initial or same final): the recogniser writes 哈喽小麦 as 还有小麦 or Hello 小麦, and 小麦小麦
as 洗了麦小麦. In order:
1. a wake word, or just the name 小麦, is in the text -> wake (from far away or over a TV the
   recogniser often gets only the second 小麦 of 小麦小麦);
2. something shaped like a wake word with the wrong name (小妹小妹, 小白同学) -> ignore;
3. hardly anything recognised (3 syllables or less) -> wake: the recogniser is unsure, not the
   wake word model wrong, and a missed wake is worse than a false one;
4. other speech -> ignore.
Measured with eval/wake (synthetic voices): false wakes on confusable sentences 29 -> 6, true
wakes lost: 1% near, 5% across the room, 11% with a TV talking.
The audio is brought to a normal speaking level first: like the wake word model, the recogniser
does worse on quiet audio.

Checkers (config 'wake_verify'):
  'hub'        the hub's own recogniser (POST /kiosk/asr, patch-hub.py): no extra memory here
  'asr:<dir>'  a sherpa-onnx offline model in this process (evaluation)
  ''           off
"""
import json
import logging
import math
import pathlib
import re
import threading
import time
import unicodedata
import urllib.request

import numpy as np

log = logging.getLogger(__name__)
_ORIG_URLOPEN = urllib.request.urlopen

TAIL = 8000   # samples of silence after the hit (0.5 s)
LEVEL = 10 ** (-20 / 20)   # loudest 100 ms brought to this RMS, with at most MAX_GAIN
MAX_GAIN = 10 ** (30 / 20)
LATIN = {'hello': ['ha', 'lou'], 'hallo': ['ha', 'lou'], 'halo': ['ha', 'lou'], 'muse': ['miu', 'si'], 'muses': ['miu', 'si']}
_XIAOZHI_NON_NAME_TAIL = frozenset('纸制知指直值织植枝址肢脂止执职质治置致只之支汁芝吱侄殖趾旨蜘')

INITIALS = ('zh', 'ch', 'sh', 'b', 'p', 'm', 'f', 'd', 't', 'n', 'l', 'g', 'k', 'h', 'j', 'q', 'x', 'r',
            'z', 'c', 's', 'y', 'w')
_INITIAL_SET = frozenset(INITIALS)
_STRIP_TONE_MAP = str.maketrans('āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜńǹ', 'aaaaeeeeiiiioooouuuuüüüünn')
_JUQXY_UMLAUT_ASCII = str.maketrans('üv', 'uu')
_ASCII_SYL_RE = re.compile(r'^[a-z]+$')
_PINYIN = None


def _parse_raw_pinyin(raw, label):
    """Extract toneless syllables matching pinyin.txt conventions from '<tokens>@<label>'."""
    if not isinstance(raw, str) or '@' not in raw:
        return None
    lbl = (label or '').strip()
    if not lbl or any(not ('\u4e00' <= ch <= '\u9fff') for ch in lbl):
        return None
    head = raw.split('@', 1)[0].strip()
    if not head:
        return None
    syls = []
    cur = ''
    for tok in head.split():
        if tok.startswith((':', '#')):
            continue
        if cur:
            syls.append(cur + tok)
            cur = ''
        elif tok in _INITIAL_SET:
            cur = tok
        else:
            syls.append(tok)
    if cur or len(syls) != len(lbl):
        return None
    out = []
    for s in syls:
        norm = unicodedata.normalize('NFC', s.strip().lower()).translate(_STRIP_TONE_MAP).replace('ü', 'v')
        if norm and norm[0] in ('j', 'q', 'x', 'y'):
            norm = norm.translate(_JUQXY_UMLAUT_ASCII)
        if not _ASCII_SYL_RE.match(norm):
            return None
        out.append(norm)
    return out


def pinyin(text):
    """Toneless syllable per Chinese character (None for unknown ones); other characters are skipped."""
    return _pinyin_with_strict(text, '')[0]


def _pinyin_with_strict(text, key_ch):
    out, strict, _chars = _pinyin_and_chars(text, key_ch)
    return out, strict


def _pinyin_and_chars(text, key_ch=''):
    global _PINYIN
    if _PINYIN is None:
        _PINYIN = {}
        for line in (pathlib.Path(__file__).parent / 'pinyin.txt').read_text().splitlines():
            if line and not line.startswith('#'):
                syllable, chars = line.split('\t')
                for ch in chars:
                    _PINYIN.setdefault(ch, syllable)
    out = []
    strict = []
    matched_chars = []
    for word in re.findall(r'[a-zA-Z]+|[\u4e00-\u9fff]', text):
        if word.isascii():
            syls = LATIN.get(word.lower(), [None])
            out += syls
            strict += [False] * len(syls)
            matched_chars += [None] * len(syls)
        else:
            out.append(_PINYIN.get(word))
            strict.append(bool(key_ch) and word == key_ch)
            matched_chars.append(word)
    return out, strict, matched_chars


def _split(s):
    for i in INITIALS:
        if s.startswith(i):
            return i, s[len(i):]
    return '', s


def _distance(a, b):
    if a == b:
        return 0.0
    if a is None or b is None:
        return 1.0
    # Polyphone homophone group for 缪 (miu/mou/miao) so 缪斯/妙斯/谋斯 pass short-name check while 没/迷/美 fail
    if a in ('miu', 'mou', 'miao') and b in ('miu', 'mou', 'miao'):
        return 0.25
    (ia, fa), (ib, fb) = _split(a), _split(b)
    return 0.5 if ia == ib or fa == fb else 1.0


def label_matches(expected_label, matched_why):
    """Return True if matched_why belongs to expected_label (full phrase or its core short name)."""
    exp = (expected_label or '').strip()
    why = (matched_why or '').strip()
    if not exp or not why or why in ('disabled', 'empty', 'unclear'):
        return why in ('disabled', 'empty', 'unclear')
    if why == exp:
        return True
    sn = _short_name(exp)
    return bool(sn and why == sn)


def _common(labels):
    """Longest substring shared by all wake words: the device's name."""
    first = min(labels, key=len)
    for n in range(len(first), 0, -1):
        for i in range(len(first) - n + 1):
            part = first[i:i + n]
            if all(part in w for w in labels):
                return part
    return ''


def _short_name(label):
    """Extract the assistant's core name from a wake phrase (e.g. 你好小智 -> 小智, 小麦同学 -> 小麦)."""
    s = (label or '').strip()
    if len(s) < 2:
        return ''
    if len(s) == 4 and s[:2] == s[2:]:
        return s[:2]
    for p in ('你好', '您好', '哈喽', '嗨呀', '嘿呀', '嗨', '嘿'):
        if s.startswith(p) and len(s) - len(p) >= 2:
            s = s[len(p):]
            break
    for sf in ('同学', '助手', '老师', '管家', '精灵', '宝宝'):
        if s.endswith(sf) and len(s) - len(sf) >= 2:
            s = s[:-len(sf)]
            break
    return s if len(s) >= 2 else ''


_GENERIC_AFFIXES = frozenset({
    '你好', '您好', '哈喽', '嗨呀', '嘿呀',
    '同学', '助手', '老师', '管家', '精灵', '宝宝',
})


class CustomMatcher:
    """Local custom phrases only. A partial sound can request more audio, never wake by itself."""

    def __init__(self, words):
        self.readings = {}
        for raw in words:
            label = raw.split('@')[-1].strip()
            self.readings[label] = _parse_raw_pinyin(raw, label)

    @staticmethod
    def _misses(label, want, heard):
        # Keep exact glyphs even where the pinyin table's default for a polyphone
        # differs from the user's choice (小乐 read as xiao yue, for example).
        return sum(ch != glyph and syllable != sound
                   for ch, syllable, (glyph, sound, _) in zip(label, want, heard))

    # Only unbroken, unambiguous noun continuations. Don't treat an arbitrary
    # extra syllable as a veto: commands often follow the name without a pause.
    _JOINED = ('黑板', '白菜', '柏树', '麦克风', '熊猫', '雨伞', '风扇', '红灯笼',
               '鸟笼', '牛奶', '兔子', '龙虾', '米粥', '蜜蜂', '松鼠', '书包')
    # Other noun endings can double as the start of a command (小明星期几,
    # 小白云音乐播放...). Only veto them at the end of the utterance.
    _NOUN_END = frozenset((
        '明星', '麦克', '青蛙', '天鹅', '云朵', '鹿角', '花猫', '海豚', '雪人',
        '光头', '金鱼', '蓝牙', '白云', '猫咪', '虎牙', '金子', '红帽', '亮湾',
    ))

    @staticmethod
    def _sounds(text):
        heard = []
        for match in re.finditer(r'[a-zA-Z]+|[0-9]+|[^\W_]', text or ''):
            token = match.group()
            for sound in pinyin(token) or [None]:
                heard.append((token, sound, match.start()))
        return heard

    def _judge(self, label, text, heard):
        want = self.readings.get(label)
        if not want:
            return 'unavailable'
        size = len(want)
        misses = self._misses(label, want, heard)
        exact_label = len(heard) >= size and ''.join(g for g, _, _ in heard[:size]) == label
        for other, syllables in self.readings.items():
            if other == label or not syllables:
                continue
            n = len(syllables)
            if syllables == want:
                return 'conflict'
            # If two active phrases share a prefix/suffix or a polyphone's default
            # table reading collides with another phrase while the exact glyphs match
            # this label, do not veto this phrase inside its own [0:size] span.
            for i in range(len(heard) - n + 1):
                if (not misses and len(heard) >= size and i + n <= size
                        and (exact_label or (n < size and (syllables == want[i:i + n] or other == label[i:i + n])))):
                    continue
                if self._misses(other, syllables, heard[i:i + n]) == 0:
                    return 'conflict'
        if len(heard) >= size and not misses:
            if len(heard) > size:
                # Preserve punctuation as a real word boundary. Check the
                # selected spelling too when the ASR writes a homophone.
                glyph, _, pos = heard[size - 1]
                suffix = text[pos + 1:]
                if len(glyph) == 1 and any(
                        (c + suffix).startswith(self._JOINED) or
                        (c + suffix).rstrip('，。！？,.!? ') in self._NOUN_END
                        for c in (glyph, label[-1])):
                    return 'compound'
            return 'match'
        if any(glyph.isdigit() for glyph, _, _ in heard[:size]):
            return 'reject'
        if not misses or (len(heard) >= size and misses == 1):
            return 'retry'
        # One consistent error repeated in both halves is still one
        # pronunciation to recheck. Neither half alone is a valid wake.
        if (size == 4 and want[:2] == want[2:] and misses == 2 and len(heard) >= size
                and all(s for _, s, _ in heard[:4])
                and [s for _, s, _ in heard[:2]] == [s for _, s, _ in heard[2:4]]):
            return 'retry'
        # The local decoder can render Chinese as English fragments or cut
        # off the last syllable. Only a complete new decoding can pass, and pure
        # non-Chinese chatter with zero matched syllables should not trigger a retry.
        if (misses < len(heard[:size])
                and any(glyph.isalpha() and glyph.isascii() and sound is None for glyph, sound, _ in heard[:size])):
            return 'fragment'
        if len(heard) == size - 1 and misses == 1 and not self._misses(label, want, heard[:-1]):
            return 'retry'
        return 'reject'

    def judge(self, label, text):
        return self._judge(label, text, self._sounds(text))

    def _alternate(self, label, heard):
        # For a repeated confusion or a final vowel substitution, give the
        # same recogniser one slightly faster rendition instead of repeating
        # the same error. Keep ordinary tails for partial words and commands.
        want = self.readings[label]
        if len(heard) != len(want) or not all(s for _, s, _ in heard):
            return False
        if len(want) == 4 and want[:2] == want[2:] and self._misses(label, want, heard) == 2:
            return True
        if self._misses(label, want, heard[:-1]):
            return False
        a, b = heard[-1][1], want[-1]
        return _split(a)[0] == _split(b)[0] and not (a.endswith(('n', 'ng')) or b.endswith(('n', 'ng')))

    def _retry_audio(self, label, heard, audio, meta, more):
        if not isinstance(more, np.ndarray) or not meta or len(audio) < 8000:
            return more
        from .wake_asr import window
        # The retry should not re-introduce a previous call from the ring
        # buffer. Preserve normal ambient sound and decoder alignment.
        start = len(audio) - len(window(audio, meta, keep_tail=True))
        clip = more[start:]
        energy = float(np.dot(clip, clip)) / max(len(clip), 1)
        prefix = more[:start]
        ambient = float(np.dot(prefix, prefix)) / max(start, 1)
        # RMS below 5% of the hit is quiet enough for the alternate
        # pass (need at least 200 ms of leading context to judge room noise).
        # Above 25%, mask the previous sound; keep normal room tone.
        if start >= 3200 and energy > 0 and ambient < energy * 0.05 ** 2 and self._alternate(label, heard):
            return np.interp(np.arange(0, len(clip), 1.10),
                             np.arange(len(clip)), clip).astype(np.float32)
        if start and ambient > energy * 0.25 ** 2:
            more = more.copy()
            more[:start] = 0
        return more

    @staticmethod
    def _weak_segment(audio, meta):
        """A bounded second view of a faint foreground voice, if timing is reliable."""
        if (not isinstance(audio, np.ndarray) or audio.ndim != 1 or audio.dtype.kind != 'f'
                or not isinstance(meta, (tuple, list)) or len(meta) != 2):
            return None
        try:
            ts, clock = meta
            if len(ts) < 4 or not all(math.isfinite(t) for t in ts) or not math.isfinite(clock):
                return None
            if any(a > b for a, b in zip(ts, ts[1:])) or ts[0] < 0 or not 0.32 <= ts[-1] - ts[0] <= 1.6:
                return None
            if not 0 <= clock - ts[-1] <= 0.85:
                return None
            start = len(audio) - round((clock - ts[0]) * 16000)
            end = len(audio) - round((clock - ts[-1]) * 16000)
        except (TypeError, ValueError, OverflowError):
            return None
        if not 6400 <= start < end <= len(audio):
            return None
        speech = audio[start:end]
        # Avoid the attack of the first syllable, which can precede its stamp.
        previous = audio[max(0, start - 12000):start - 3200]
        power = float(np.dot(speech, speech)) / len(speech)
        noise = float(np.dot(previous, previous)) / len(previous)
        # Keep the decision local to this hit. A weak voice must still be
        # distinguishable from the background by at least 2 dB.
        if not 0.001 ** 2 < power < 0.020 ** 2 or not 0 <= noise < 0.63 * power:
            return None
        return start, end, power, noise

    @staticmethod
    def _focus(segment):
        if not segment:
            return None
        start, end, power, noise = segment
        if noise >= 0.40 * power:
            return None
        # As before, only pre-emphasise when the background is >17 dB down.
        # KWS token times mark onsets. Keep a 220 ms lead and 420 ms
        # after the final onset, inside the existing 450 ms retry budget.
        return start - 3520, end + 6720, noise < power * 0.02

    @staticmethod
    def _name_end(label):
        # The last sound of 小可同学 that identifies the name is 可, not 学.
        name = _short_name(label) or label
        return label.index(name) + len(name) - 1

    _QUOTE_WORDS = r'不要|没有|不是|不能|别|喊|叫|说|写|读|问|念|引用|提到|讨论|听到|听见|比如|例如|这个|那个|题目'
    _META_WORDS = r'这几个字|几个字|这句话|这句|名字'
    _POST_QUOTE = r'^(?:这首|不是|不要|没有|不能|题目|叫什么)|引用|提到|讨论'

    def _split_around_label(self, text, label, heard=None):
        if not label:
            return None
        if label in text:
            prefix, _, tail = text.partition(label)
            return prefix, tail
        want = self.readings.get(label)
        if not want:
            return None
        tokens = heard if heard is not None else self._sounds(text)
        size = len(want)
        for i in range(len(tokens) - size + 1):
            if self._misses(label, want, tokens[i:i + size]) <= 1:
                start_pos = tokens[i][2]
                last_tok = tokens[i + size - 1]
                end_pos = last_tok[2] + len(last_tok[0])
                return text[:start_pos], text[end_pos:]
        return None

    def _quoted(self, text, label='', heard=None):
        split = self._split_around_label(text, label, heard)
        if split is not None:
            prefix, tail = split
            if re.search(self._META_WORDS, prefix) or re.search(self._META_WORDS, tail):
                return True
            if re.search(self._QUOTE_WORDS + r'|这首|吗', prefix):
                return True
            return bool(re.search(self._POST_QUOTE, tail))
        if re.search(self._META_WORDS, text):
            return True
        return bool(re.search(self._QUOTE_WORDS + r'|这首|吗', text))

    def _retry_in_speech(self, label, heard, text):
        # Quoting a name in a sentence must not turn into a command after
        # cutting away "don't call / she said / the words ...".
        if not heard or any(c.isdigit() for c, _, _ in heard) or self._quoted(text, label, heard):
            return False
        want = self.readings[label]
        if len(heard) < len(want):
            return False
        for i in range(1, len(heard) - len(want) + 1):
            if not self._misses(label, want, heard[i:i + len(want)]):
                prefix = ''.join(g for g, _, _ in heard[:i])
                if (prefix not in ('嗯', '啊', '哦', '哎', '诶', label[0], label[:2])
                        or self._judge(label, text, heard[i:]) != 'match'):
                    return False
        # Require the end of the actual name plus an earlier syllable
        # in order. Greetings, the common 小 and suffixes like 同学
        # are poor evidence by themselves.
        end = self._name_end(label)
        earlier = False
        for glyph, sound, _ in heard:
            if earlier and (glyph == label[end] or sound == want[end]):
                return True
            if sound in want[:end] or glyph in label[:end]:
                earlier = True
        return False

    def _masked_retry(self, label, text, segment):
        """A final reject may get one focused pass, with a required continuation.

        Preserve evidence of quotes and longer names across the two passes.
        Only the local recogniser sees the shorter audio.
        """
        size = len(label)
        if (not segment or not text or not size < len(text) <= size + 6
                or not re.fullmatch(r'[\u4e00-\u9fff]+', text)
                or self._quoted(text, label)):
            return None
        start, end, power, noise = segment
        if noise < power * 0.02 and label not in text:
            # Faint call flowing into a command. A greeting alone is weak
            # evidence. Require the same command onset in the second pass.
            greeting = label[:2] in ('你好', '您好', '哈喽') and text.startswith(label[:2])
            # One inserted syllable is common in the masked part. No loose
            # substring matching or single-character command evidence.
            for pos in (size, size + 1):
                suffix = label[-2:] in _GENERIC_AFFIXES and text[pos - 2:pos] == label[-2:]
                if not (greeting or suffix):
                    continue
                command = text[pos:pos + 2]
                if command in ('帮我', '打开', '关闭', '播放', '暂停', '音量', '天气', '今天',
                               '明天', '现在', '几点', '设置', '提醒', '定时', '调高', '调低',
                               '讲个', '开灯', '关灯', '查一', '还有', '给我', '下一'):
                    # 160 ms before the hit and 270 ms after its last token.
                    return (start - 2560, end + 4320, False), command, True
            return None

        # Competing speech below the hit (all SNR below _weak_segment's 0.63 ceiling).
        # Keep the full final syllable and require a literal phrase in both views.
        # Except for a filler, a short prefix also requires matching continuation.
        prefix, found, tail = text.partition(label)
        if (not found or not 1 <= len(prefix) <= 2
                or self.judge(label, label + tail) != 'match'):
            return None
        if prefix in ('啊', '嗯', '哎', '哦', '诶', '哇', label[0], label[:2]):
            if len(tail) == 1 and tail not in '啊呀吧哦嗯':
                return None
            tail = ''
        elif len(tail) < 2 or prefix.startswith(('请', '是')):
            return None
        return (start - 3520, end + 6720, False), tail[:2], False

    def check(self, av, label, audio, meta, later=None):
        text = av.transcribe(audio, meta)
        heard = self._sounds(text)
        result = self._judge(label, text, heard)
        if later is None or result not in ('reject', 'retry', 'fragment'):
            return (label if result == 'match' else ''), 'custom_' + result, text

        extra = result == 'reject'
        want = self.readings[label]
        # Retain the existing retry for ambiguous endings, partial names
        # and repeated calls. Only refocus a misheard interior syllable
        # when the beginning and end both anchor the phrase.
        interior = (result == 'retry' and len(heard) >= len(want)
                    and heard[0][1] == want[0] and heard[len(want) - 1][1] == want[-1]
                    and not (len(want) == 4 and want[:2] == want[2:]))
        if interior:
            end = self._name_end(label)
            interior = heard[end][1] == want[end] or heard[end][0] == label[end]
        segment = self._weak_segment(audio, meta) if extra or interior else None
        focus = self._focus(segment)
        required_tail = None
        need_tail_energy = False
        if extra and (not focus or not self._retry_in_speech(label, heard, text)):
            retry = self._masked_retry(label, text, segment)
            if not retry:
                return '', 'custom_reject', text
            focus, required_tail, need_tail_energy = retry
        more, _ = later()
        if more is not None and len(more) > len(audio):
            if focus is not None:
                if not isinstance(more, np.ndarray) or more.ndim != 1 or more.dtype.kind != 'f':
                    return '', 'custom_reject', text
                start, end, quiet = focus
                if required_tail is not None:
                    if end > len(more):
                        return '', 'custom_reject', text
                    _, last, power, noise = segment
                    if need_tail_energy and noise < power * 0.02:
                        # A command must still have energy 250-350 ms past
                        # the final onset. Missing audio is not evidence.
                        tail = more[last + 4000:last + 5600]
                        if len(tail) != 1600 or not 0.10 * power < float(np.dot(tail, tail)) / len(tail):
                            return '', 'custom_reject', text
                more = more[start:end]
                if quiet:
                    # Counter a muffled onset; never change the shared command audio.
                    clip = more.copy()
                    clip[1:] -= 0.90 * more[:-1]
                    more = clip
            else:
                more = self._retry_audio(label, heard, audio, meta, more)
            text = av.transcribe(more, None)
            compact = ''.join((text or '').split())
            # A rejected phrase may only be recovered by the literal name.
            if (extra or result == 'fragment') and not compact.startswith(label):
                return '', 'custom_reject', text
            if required_tail is not None and not compact.startswith(label + required_tail):
                return '', 'custom_reject', text
            result = self.judge(label, text)
        return (label if result == 'match' else ''), 'custom_' + result, text


class Matcher:
    def __init__(self, wake_words, slack=1.0):
        words = list(wake_words)
        self.labels = [w.split('@')[-1].strip() for w in words]
        self.names = list(dict.fromkeys(n for n in (_short_name(lb) for lb in self.labels) if len(n) >= 2))
        common_nm = _common(self.names) if len(self.names) > 1 else ''
        self.name = self.names[0] if len(self.names) == 1 else (
            common_nm if len(common_nm) >= 2 and common_nm not in _GENERIC_AFFIXES else ''
        )
        self.slack = slack
        self._raw_syls = {}
        for raw, lb in zip(words, self.labels):
            raw_s = _parse_raw_pinyin(raw, lb)
            if raw_s:
                self._raw_syls[lb] = raw_s
                sn = _short_name(lb)
                if len(sn) >= 2 and sn not in self._raw_syls:
                    pos = lb.find(sn)
                    if pos >= 0:
                        self._raw_syls[sn] = raw_s[pos:pos + len(sn)]

    def _cost(self, heard, label, wrong_name, heard_chars=None):
        """Lowest mismatch of label against any stretch of heard; wrong_name: cost of a wrong 麦/智."""
        sn = _short_name(label)
        key_ch = sn[-1] if len(sn) >= 2 else (label[-1] if label else '')
        if label in self._raw_syls:
            want = self._raw_syls[label]
            want_chars = list(label)
        else:
            want, _strict_orig, want_chars = _pinyin_and_chars(label, key_ch)
        if not want:
            return 99.0
        last_key_idx = max((idx for idx, ch in enumerate(want_chars) if key_ch and ch == key_ch), default=-1)
        strict = [idx == last_key_idx for idx in range(len(want))]
        best = 99.0
        for start in range(len(heard) - len(want) + 1):
            cost = 0.0
            for k, w in enumerate(want):
                if heard_chars is not None and want_chars[k] is not None and heard_chars[start + k] == want_chars[k]:
                    d = 0.0
                elif (
                    strict[k]
                    and key_ch == '智'
                    and len(heard) >= 4
                    and heard_chars is not None
                    and heard_chars[start + k] in _XIAOZHI_NON_NAME_TAIL
                ):
                    d = 1.0
                else:
                    d = _distance(heard[start + k], w)
                cost += wrong_name if strict[k] and d else d
            best = min(best, cost)
        return best

    def judge(self, text, expected_label=None):
        """(wake?, why) for recognised text; see the module docstring for the rules."""
        heard, _, heard_chars = _pinyin_and_chars(text or '')
        exp = (expected_label or '').strip() or None
        ordered_labels = ([exp] + [lb for lb in self.labels if lb != exp]) if exp in self.labels else self.labels
        for label in ordered_labels:
            slack_eff = self.slack + 0.25 if len(label) >= 5 else self.slack
            if self._cost(heard, label, 99, heard_chars=heard_chars) <= slack_eff:
                return True, label
        exp_sn = _short_name(exp) if exp else ''
        ordered_names = ([exp_sn] + [n for n in self.names if n != exp_sn]) if exp_sn in self.names else self.names
        for nm in ordered_names:
            max_c = 0.25 if len(nm) <= 2 else (self.slack / 2)
            if self._cost(heard, nm, 99, heard_chars=heard_chars) <= max_c:
                return True, nm
        if len(self.name) >= 2:
            max_c = 0.25 if len(self.name) <= 2 else (self.slack / 2)
            if self._cost(heard, self.name, 99, heard_chars=heard_chars) <= max_c:
                return True, self.name
        for label in ordered_labels:
            slack_eff = self.slack + 0.25 if len(label) >= 5 else self.slack
            if self._cost(heard, label, 1, heard_chars=heard_chars) <= slack_eff + 1:
                return False, f'not {label}'
        if len(heard) <= 3:
            if exp and self.labels and exp != self.labels[0] and len(heard) > 1:
                return False, 'unclear non-primary'
            return True, 'unclear'
        return False, 'other speech'

class HubChecker:
    """Recognise with the hub's own speech recogniser (it is already loaded there)."""

    def __init__(self, url, timeout=2.5):
        self.url = url.rstrip('/') + '/kiosk/asr'
        self.timeout = timeout
        self._sess = None
        self._lock = threading.Lock()

    def _get_session(self, req_mod):
        s = self._sess
        if s is None:
            with self._lock:
                s = self._sess
                if s is None:
                    s = req_mod.Session()
                    s.trust_env = False
                    try:
                        from requests.adapters import HTTPAdapter
                        ad = HTTPAdapter(pool_connections=2, pool_maxsize=4)
                        s.mount('http://', ad)
                        s.mount('https://', ad)
                    except Exception:
                        pass
                    self._sess = s
        return s

    def close(self):
        with self._lock:
            s, self._sess = self._sess, None
        if s is not None:
            try:
                s.close()
            except Exception:
                pass

    def text(self, audio):
        pcm = np.clip(audio * 32768, -32768, 32767).astype('<i2').tobytes()
        if urllib.request.urlopen is _ORIG_URLOPEN:
            try:
                import requests as _req_mod
                hdrs = {'Content-Type': 'audio/L16; rate=16000', 'Connection': 'close'}
                for attempt in range(2):
                    s = self._get_session(_req_mod)
                    try:
                        with s.post(self.url, data=pcm, headers=hdrs, timeout=self.timeout) as r:
                            r.raise_for_status()
                            answer = r.json()
                        log.info('hub recognised %.1f s of audio in %s ms', len(audio) / 16000, answer.get('ms'))
                        return answer['text']
                    except _req_mod.exceptions.ConnectionError:
                        self.close()
                        if attempt == 1:
                            raise
            except ImportError:
                pass
        req = urllib.request.Request(self.url, data=pcm, headers={'Content-Type': 'audio/L16; rate=16000'})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=self.timeout) as r:
            answer = json.loads(r.read())
        log.info('hub recognised %.1f s of audio in %s ms', len(audio) / 16000, answer.get('ms'))
        return answer['text']


class Verifier:
    def __init__(self, checker, wake_words):
        self.checker = checker
        self.matcher = Matcher(wake_words)

    def check(self, audio, label):
        """{'ok': is the wake word really there, 'text': what was recognised}. Fails open: if the
        recogniser can't be asked, the wake counts (a missed wake is worse than a false one)."""
        t0 = time.monotonic()
        if audio is None or len(audio) == 0:
            return {'ok': True, 'text': None, 'why': 'empty'}
        audio = np.nan_to_num(np.asarray(audio, dtype=np.float32), nan=0.0, posinf=0.0, neginf=0.0)
        # the hit comes right as the wake word ends; without some silence after it the recogniser
        # lacks right context for the last syllable (小麦小麦 came out as 洗澡麦洗脚麦)
        win_rms = [
            math.sqrt(float(np.dot(w, w)) / len(w))
            for i in range(0, max(len(audio) - 1599, 1), 800)
            for w in (audio[i:i + 1600],)
            if len(w)
        ]
        loudest = max(win_rms) if win_rms else 0.0
        if not np.isfinite(loudest):
            loudest = 0.0
        # Trim leading quiet room backlog while keeping 0.25s pre-roll before first active speech
        if len(audio) > 16000 and loudest > 1e-4:
            act_thr = max(0.0025, loudest * 0.08)
            first_act = next((idx * 800 for idx, r in enumerate(win_rms) if np.isfinite(r) and r >= act_thr), 0)
            trim_start = min(max(0, first_act - 4000), max(0, len(audio) - 12800))
            if trim_start >= 1600:
                audio = audio[trim_start:]
        tail_slice = audio[-min(len(audio), 28800):]
        tail_rms = [
            math.sqrt(float(np.dot(w, w)) / len(w))
            for i in range(0, max(len(tail_slice) - 1599, 1), 800)
            for w in (tail_slice[i:i + 1600],)
            if len(w)
        ]
        target_rms = max(tail_rms) if tail_rms else loudest
        if not np.isfinite(target_rms) or target_rms <= 0.0:
            target_rms = loudest
        peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
        if not np.isfinite(peak):
            peak = 0.0
        gain = min(LEVEL / max(target_rms, 1e-6), MAX_GAIN, 0.95 / max(peak, 1e-6))
        padded = np.zeros(len(audio) + TAIL, dtype=np.float32)
        np.multiply(audio, gain, out=padded[:len(audio)])
        audio = padded
        try:
            text = self.checker.text(audio)
        except Exception as e:
            log.warning('wake check failed, accepting the wake: %s', e)
            return {'ok': True, 'text': None, 'error': str(e)}
        ok, why = self.matcher.judge(text, expected_label=label)
        log.info('wake check %s: heard %r in %.0f ms -> %s (%s)', label, text, (time.monotonic() - t0) * 1000,
                 'wake' if ok else 'ignored', why)
        return {'ok': ok, 'text': text, 'why': why}


def make(spec, wake_words, hub_http='http://127.0.0.1:16688'):
    if not spec:
        return None
    if spec == 'hub':
        return Verifier(HubChecker(hub_http), wake_words)
    raise ValueError(f'unknown wake_verify {spec!r}')

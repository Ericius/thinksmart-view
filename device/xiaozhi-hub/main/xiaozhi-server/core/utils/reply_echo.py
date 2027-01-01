"""Filter speech recognised from the speaker, preserving short user answers.

The ordinary playback filter ends at 0.8 s of post-reply voice. A separate, stricter
tail check is armed only on automatic local follow-up with immediate voice activity.
No audio samples are stored here.
"""

import re
import time
from difflib import SequenceMatcher

import numpy as np

# 最后一段回复音频发出后还算"回复期间"的秒数：设备还要把缓冲播完，回声约 0.4 秒后到麦克风，
# VAD 又要等 0.8 秒安静才把这句交给识别
WINDOW_AFTER = 4.0
MIN_SHARE = 0.6  # 识别出的字里，至少这么大比例也出现在回复里，才算回声
AFTER_END_USER = 0.8
TAIL_WINDOW = 5.5  # includes endpoint detection and ASR time
FIRST_VOICE = 0.55  # from actual auto-open, including VAD warmup
_PROMPT = re.compile(r"[?？]|(?:跟我[读说念]|跟读|复述|重复一遍|你来试试|你可以说|请[你再]?[读说念])|[吗呢么吧][。！.!…]*$")
_NON_WORD = re.compile(r"[\W_]+")


def _state(conn) -> dict:
    st = getattr(conn, "reply_echo", None)
    if st is None:
        st = {"sid": None, "text": "", "at": 0.0}
        conn.reply_echo = st
    return st


def note_reply(conn, text) -> None:
    """一句回复正在发给设备（text 为 None 表示这轮的音频发完了，只更新时间）。"""
    st = _state(conn)
    if st["sid"] != conn.sentence_id:  # 新的一轮回复：忘掉上一轮的（旧轮次尾包的 None 不冲掉新状态）
        if not text:
            return
        st.update(sid=conn.sentence_id, text="", done_wall=None, prompt=False)
    if text:
        st.pop("followup", None)
        st.pop("tail_gen", None)
        raw = str(text)
        words = _NON_WORD.sub("", raw)
        if words or "?" in raw or "？" in raw:
            st["prompt"] = bool(_PROMPT.search(raw.strip()[-96:]))
        st["text"] += words
        if len(st["text"]) > 4096:
            st["text"] = st["text"][-4096:]
        st["done_wall"] = None
    elif not st["text"]:
        return
    else:
        st["done_wall"] = time.time()  # 这轮音频估计播完的时刻（和 VAD 一样用墙钟）
    st["at"] = time.monotonic()


def followup_started(conn) -> None:
    """Listen starts a new generation. An explicit wake or button cancels any tail check."""
    st = _state(conn)
    st.pop("tail_gen", None)
    st.pop("followup", None)
    if (st.get("done_wall") and not st.get("prompt")
            and conn.client_listen_mode == "realtime" and st["sid"] == conn.sentence_id
            and getattr(conn, "_wake_route", "default") == "default"):
        now = time.monotonic()
        if 0 <= now - st["at"] < WINDOW_AFTER:
            st["followup"] = (conn.turn_gen, now)


def note_voice(conn) -> None:
    """Called on the rising VAD edge only. A second utterance always disarms the guard."""
    st = _state(conn)
    st.pop("tail_gen", None)
    opened = st.pop("followup", None)
    if opened and opened[0] == conn.turn_gen and 0 <= time.monotonic() - opened[1] <= FIRST_VOICE:
        st["tail_gen"] = opened[0]


def _armed(conn, st):
    return (st.get("tail_gen") is not None and st["tail_gen"] == conn.turn_gen
            and st["sid"] == conn.sentence_id and conn.client_listen_mode == "realtime"
            and getattr(conn, "_wake_route", "default") == "default")


def _tail_match(spoken, heard):
    # Never match a prefix, scattered words or an appended question. Only fold the
    # Mandarin homophones 他/她/它 in a long, otherwise identical ending.
    if len(heard) < 5 or len(heard) > min(len(spoken), 48):
        return False
    ending = spoken[-len(heard):]
    if ending == heard:
        return len(heard) >= 10 or sum('\u4e00' <= c <= '\u9fff' for c in heard) >= 3
    if len(heard) < 10:
        return False
    changes = [(a, b) for a, b in zip(ending, heard) if a != b]
    return len(changes) == 1 and all(c in "他她它" for c in changes[0])


def during_reply(conn) -> bool:
    st = _state(conn)
    window = TAIL_WINDOW if _armed(conn, st) else WINDOW_AFTER
    return bool(st["text"]) and (conn.client_is_speaking or time.monotonic() - st["at"] <= window)


def is_echo(conn, text, *, last_voice_ms=None) -> bool:
    """回复期间识别出的这句话是不是回复自己的回声。"""
    if getattr(conn, "client_listen_mode", None) == "manual":
        return False
    if not during_reply(conn):
        return False
    heard = _NON_WORD.sub("", str(text))
    if not heard:
        return False
    st = _state(conn)
    done = st.get("done_wall")
    raw_lv = (
        (getattr(conn, "_last_utterance_voice_ms", 0) or getattr(conn, "vad_last_voice_time", 0))
        if last_voice_ms is None
        else last_voice_ms
    )
    last_voice = (raw_lv or 0) / 1000.0
    st_txt = st["text"]
    if done and not conn.client_is_speaking:
        late = last_voice - done
        if late > AFTER_END_USER or time.monotonic() - st["at"] > WINDOW_AFTER:
            return (0 < late <= TAIL_WINDOW and _armed(conn, st)
                    and not _PROMPT.search(str(text).strip()) and _tail_match(st_txt, heard))
    if heard in st_txt:
        return True
    st_chars = set(st_txt)
    if sum(1 for c in heard if c in st_chars) / len(heard) < MIN_SHARE:
        return False
    blocks = SequenceMatcher(None, heard, st_txt, autojunk=False).get_matching_blocks()
    return sum(b.size for b in blocks) / len(heard) >= MIN_SHARE


def level_db(frames) -> float:
    """这句话里最响的 60ms 的音量（16kHz PCM 帧），单位 dBFS。只用于日志，方便调参时对照。"""
    raw = frames[0] if len(frames) == 1 else b"".join(frames)
    raw = raw[:len(raw) & ~1]
    if not raw:
        return -120.0
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32)
    pcm *= np.float32(1.0 / 32768.0)
    step = 960
    full_n = (len(pcm) // step) * step
    max_ms = 0.0
    if full_n:
        blks = pcm[:full_n].reshape(-1, step)
        max_ms = float(np.einsum("ij,ij->i", blks, blks).max()) / step
    if full_n < len(pcm):
        tail = pcm[full_n:]
        max_ms = max(max_ms, float(np.dot(tail, tail)) / len(tail))
    return float(20 * np.log10(max(float(np.sqrt(max_ms)), 1e-6)))

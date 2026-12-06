"""Non-invasive runtime AEC & MCP bridge for standalone thinksmart-qqmusic.service.

Loaded via PYTHONPATH=/usr/local/lib/thinksmart-aec-bridge drop-in; does not modify any
file inside /opt/thinksmart/client/, so XiaoZhi OTA updates (thinksmart-update) work cleanly.

XiaoZhi is developed by someone else and updates on its own, so this bridge must never break it:
- every hook passes the original call through untouched and swallows its own errors;
- if the audio hook fails even once it removes itself and closes the music socket, so
  thinksmart-qqmusic falls back to plain PipeWire playback (music keeps working, only the
  echo cancellation while music plays is lost);
- the music socket is only connected after the audio hook is installed, otherwise the music
  would be fed into a queue nobody reads (silence).
Messages go to the thinksmart-client journal with the prefix [qqmusic-bridge].
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import email.message
import http.client
import io
import json
import math
import os
import queue
import re
import select
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import weakref

SOCK_PATH = '/run/user/1000/qqmusic-aec.sock'
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_ORIG_NO_PROXY_OPENER = _NO_PROXY_OPENER
_ORIG_OPENER_OPEN = _NO_PROXY_OPENER.open
_ORIG_URLOPEN = urllib.request.urlopen
_KA_LOCAL = threading.local()
_SUMMARY_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=3)
FLUSH_MAGIC = b'QQM_FLUSH_BUFFER'
_pcm_q = queue.Queue(maxsize=12)  # 240ms max buffer for tight low-latency sync
_flush_seq = 0
_audio_hooked = threading.Event()  # the socket reader waits for this
_disabled = threading.Event()      # set when the audio hook had to remove itself
_speaker_held = threading.Event()  # set while XiaoZhi holds hardware sink at alarm_volume
_hold_meta = {'pending': 0, 'active': False, 'client': None}


STATUS_PATH = '/run/user/1000/qqmusic-bridge.json'
_status = {'audio_hook': False, 'voice_tools': False, 'disabled': False, 'note': ''}
_status_lock = threading.Lock()


def _open_local_bytes(url: str, *, data=None, headers=None, method='GET', timeout=8, max_read=65536) -> bytes:
    hdrs = dict(headers or {})
    if _NO_PROXY_OPENER is _ORIG_NO_PROXY_OPENER and _NO_PROXY_OPENER.open == _ORIG_OPENER_OPEN and urllib.request.urlopen is _ORIG_URLOPEN:
        sp = urllib.parse.urlsplit(url)
        if sp.scheme == 'http' and sp.hostname in ('127.0.0.1', 'localhost') and sp.port:
            conns = getattr(_KA_LOCAL, 'conns', None)
            if conns is None:
                conns = _KA_LOCAL.conns = {}
            key = (sp.hostname, sp.port)
            path_qs = (sp.path or '/') + (f'?{sp.query}' if sp.query else '')
            req_hdrs = {'Connection': 'keep-alive', **hdrs}
            if data is not None:
                req_hdrs['Content-Length'] = str(len(data))
            idempotent = method.upper() in ('GET', 'HEAD')
            for attempt in range(2):
                conn = conns.get(key)
                reused = False
                if conn is None:
                    conn = http.client.HTTPConnection(sp.hostname, sp.port, timeout=timeout)
                    conns[key] = conn
                else:
                    reused = conn.sock is not None
                    conn.timeout = timeout
                    if conn.sock is not None:
                        try:
                            conn.sock.settimeout(timeout)
                        except OSError:
                            pass
                try:
                    conn.request(method, path_qs, body=data, headers=req_hdrs)
                    resp = conn.getresponse()
                    raw = resp.read(max_read + 1)
                    if len(raw) > max_read or not resp.isclosed():
                        raw = raw[:max_read]
                        conns.pop(key, None)
                        try:
                            conn.close()
                        except Exception:
                            pass
                    if 200 <= resp.status < 300:
                        return raw
                    em = email.message.Message()
                    for hk, hv in resp.getheaders():
                        em[hk] = hv
                    raise urllib.error.HTTPError(url, resp.status, resp.reason, em, io.BytesIO(raw))
                except urllib.error.HTTPError:
                    raise
                except (http.client.HTTPException, OSError) as exc:
                    conns.pop(key, None)
                    try:
                        conn.close()
                    except Exception:
                        pass
                    can_retry = (
                        attempt == 0
                        and (
                            idempotent
                            or (reused and isinstance(exc, (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError)))
                        )
                    )
                    if not can_retry:
                        raise urllib.error.URLError(exc) from None
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with _NO_PROXY_OPENER.open(req, timeout=timeout) as r:
        return r.read(max_read)


def _log(msg: str) -> None:
    try:
        print(f'[qqmusic-bridge] {msg}', file=sys.stderr, flush=True)
    except Exception:
        pass


def _write_status(**changes) -> None:
    """Health file for humans/other AIs: cat /run/user/1000/qqmusic-bridge.json after a XiaoZhi update."""
    try:
        with _status_lock:
            _status.update(changes)
            if STATUS_PATH == '/run/user/1000/qqmusic-bridge.json' and not _is_client_argv(getattr(sys, 'orig_argv', None) or sys.argv):
                return
            data = dict(_status, xiaozhi=_client_version(), pid=os.getpid(),
                        updated=time.strftime('%Y-%m-%d %H:%M:%S'))
            tmp = f'{STATUS_PATH}.{os.getpid()}.{threading.get_ident()}.tmp'
            created = False
            try:
                if os.path.islink(STATUS_PATH):
                    raise OSError('Refusing symlink status path')
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0), 0o644)
                created = True
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    os.fchmod(f.fileno(), 0o644)
                    if os.getuid() == 0:
                        try:
                            os.fchown(f.fileno(), 1000, 1000)
                        except OSError:
                            pass
                    json.dump(data, f, ensure_ascii=False)
                if os.path.islink(STATUS_PATH):
                    raise OSError('Refusing symlink status path')
                os.replace(tmp, STATUS_PATH)
            finally:
                if created:
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
    except Exception:
        pass


def _client_version() -> str:
    try:
        return os.path.basename(os.path.realpath('/opt/thinksmart/client/current'))
    except Exception:
        return '?'


def _clear_pcm_q():
    global _flush_seq
    _flush_seq += 1
    while True:
        try:
            _pcm_q.get_nowait()
        except queue.Empty:
            break
    _flush_seq += 1


def _sock_readable_now(sock) -> bool:
    if not isinstance(sock, socket.socket):
        return True
    try:
        fd = sock.fileno()
        if fd < 0:
            return True
        if hasattr(select, 'poll'):
            p = select.poll()
            p.register(fd, select.POLLIN | select.POLLPRI | select.POLLERR | select.POLLHUP | select.POLLNVAL)
            return bool(p.poll(0))
        r, _, x = select.select([fd], [], [fd], 0.0)
        return bool(r or x)
    except (ValueError, OSError):
        return True


def _socket_reader():
    _audio_hooked.wait()
    try:
        import numpy as np
    except Exception as e:
        _log(f'numpy unavailable ({e!r}); music will use plain playback')
        return
    block = 960 * 2 * 4  # 7680 bytes = 20ms of 48kHz stereo float32
    while not _disabled.is_set():
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                try:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16384)
                except Exception:
                    pass
                s.settimeout(5.0)
                s.connect(SOCK_PATH)
                buf = bytearray()
                while not _disabled.is_set():
                    try:
                        chunk = s.recv(block - len(buf))
                    except socket.timeout:
                        continue
                    if not chunk:
                        _clear_pcm_q()
                        break
                    buf.extend(chunk)
                    if len(buf) == block:
                        raw_bytes = bytes(buf)
                        buf.clear()
                        if FLUSH_MAGIC in raw_bytes:
                            _clear_pcm_q()
                            if raw_bytes[:16] != FLUSH_MAGIC:
                                break
                            continue
                        arr = np.frombuffer(raw_bytes, dtype=np.float32).reshape(-1, 2).copy()
                        np.nan_to_num(arr, copy=False, nan=0.0, posinf=0.0, neginf=0.0)
                        np.clip(arr, -1.0, 1.0, out=arr)
                        # Block naturally to apply backpressure to ffmpeg (zero frame drops!)
                        my_seq = _flush_seq
                        drop_conn = False
                        while my_seq == _flush_seq and not _disabled.is_set():
                            try:
                                _pcm_q.put(arr, timeout=0.02 if _speaker_held.is_set() else 0.05)
                                break
                            except queue.Full:
                                if _sock_readable_now(s):
                                    try:
                                        peek = s.recv(65536, socket.MSG_PEEK | socket.MSG_DONTWAIT)
                                        if peek == b'':
                                            _clear_pcm_q()
                                            drop_conn = True
                                            break
                                        if FLUSH_MAGIC in peek:
                                            rem = peek.index(FLUSH_MAGIC) + len(FLUSH_MAGIC)
                                            rem += block - len(FLUSH_MAGIC)
                                            while rem > 0:
                                                drained = s.recv(min(rem, 16384))
                                                if not drained:
                                                    drop_conn = True
                                                    break
                                                rem -= len(drained)
                                            buf.clear()
                                            _clear_pcm_q()
                                            break
                                    except (BlockingIOError, InterruptedError):
                                        pass
                                    except OSError:
                                        _clear_pcm_q()
                                        drop_conn = True
                                        break
                                if _speaker_held.is_set():
                                    try:
                                        _pcm_q.get_nowait()
                                    except queue.Empty:
                                        pass
                                continue
                        if drop_conn:
                            break
        except Exception:
            time.sleep(5.0)
    _clear_pcm_q()
    _log('music socket closed; thinksmart-qqmusic now plays through PipeWire directly')


def _disable_music_mix(reason: str) -> None:
    if _disabled.is_set():
        return
    _disabled.set()
    _clear_pcm_q()
    _write_status(audio_hook=False, disabled=True, note=reason)
    _log(f'audio mix disabled itself: {reason} (XiaoZhi {_client_version()}); '
         'XiaoZhi is untouched, music falls back to plain playback')


_NP = None
_EMPTY_STEREO = None
_HAS_EVENT_FLAG = hasattr(_disabled, '_flag')
_HAS_PCM_DEQUE = hasattr(_pcm_q, 'queue')


def is_music_idle(state: dict | None) -> bool:
    if _disabled._flag if _HAS_EVENT_FLAG else _disabled.is_set():
        return True
    if _speaker_held._flag if _HAS_EVENT_FLAG else _speaker_held.is_set():
        return False
    if state is None or state['last_flush'] != _flush_seq or len(state['rem']) > 0:
        return False
    return (not _pcm_q.queue) if _HAS_PCM_DEQUE else _pcm_q.empty()


def mix_music_into_player(player, out, n: int, state: dict | None = None):
    """Native PCM mixer called directly from Player.pull (or fallback wrapper in unit tests)."""
    if _disabled.is_set():
        return out
    try:
        global _NP, _EMPTY_STEREO
        np = _NP
        if np is None:
            import numpy as _np_mod
            _EMPTY_STEREO = _np_mod.zeros((0, 2), dtype=_np_mod.float32)
            _NP = np = _np_mod
        st = state if state is not None else getattr(player, '_music_state', None)
        if st is None:
            st = {'rem': _EMPTY_STEREO, 'last_flush': _flush_seq}
            player._music_state = st
        if st['last_flush'] != _flush_seq:
            st['last_flush'] = _flush_seq
            st['rem'] = _EMPTY_STEREO
        if _speaker_held.is_set() and _hold_meta['pending'] == 0:
            cref = _hold_meta['client']
            cobj = cref() if cref is not None else None
            if cobj is not None and hasattr(cobj, 'held_volume') and cobj.held_volume is None:
                _hold_meta['active'] = False
                _speaker_held.clear()
        if not _speaker_held.is_set() and len(st['rem']) == 0 and (not _pcm_q.queue if hasattr(_pcm_q, 'queue') else _pcm_q.empty()):
            return out
        if not _speaker_held.is_set() and player.level == 0.0 and not player._sounding:
            m_got = 0
            while m_got < n:
                if st['last_flush'] != _flush_seq:
                    st['last_flush'] = _flush_seq
                    st['rem'] = _EMPTY_STEREO
                    break
                rem = st['rem']
                if len(rem) > 0:
                    take = min(n - m_got, len(rem))
                    out[m_got:m_got + take] = rem[:take]
                    st['rem'] = rem[take:]
                    m_got += take
                else:
                    try:
                        st['rem'] = _pcm_q.get_nowait()
                    except queue.Empty:
                        break
            if m_got > 0:
                # Crucial: update level and last_sound so Audio._work runs WebRTC AEC
                # (process_near + linear wake-word canceller) while music is playing!
                flat = out[:m_got].ravel()
                player.level = math.sqrt(float(np.dot(flat, flat)) / flat.size)
                player.last_sound = time.monotonic()
        else:
            # Player is outputting its own audio (e.g. alarm ring, tone preview, report chime):
            # drain n music frames per pull so the Unix socket never stalls into pacat fallback.
            dropped = 0
            while dropped < n:
                if st['last_flush'] != _flush_seq:
                    st['last_flush'] = _flush_seq
                    st['rem'] = _EMPTY_STEREO
                    break
                rem = st['rem']
                if len(rem) > 0:
                    take = min(n - dropped, len(rem))
                    st['rem'] = rem[take:]
                    dropped += take
                else:
                    try:
                        st['rem'] = _pcm_q.get_nowait()
                    except queue.Empty:
                        break
    except Exception as e:
        _disable_music_mix(f'{type(e).__name__}: {e}')
    return out


def _install_audio_hook(mod) -> None:
    Player = mod.Player
    if getattr(Player, '_NATIVE_MUSIC_MIX', False):
        _audio_hooked.set()
        _write_status(audio_hook=True)
        _log(f'native audio mixer active (XiaoZhi {_client_version()})')
        return
    import numpy as np
    orig_pull = Player.pull
    state = {'rem': np.zeros((0, 2), dtype=np.float32), 'last_flush': 0}

    def wrapped_pull(self, n, *args, **kwargs):
        out = orig_pull(self, n, *args, **kwargs)
        if _disabled.is_set():
            return out
        res = mix_music_into_player(self, out, n, state)
        if _disabled.is_set():
            try:
                Player.pull = orig_pull
            except Exception:
                pass
        return res

    Player.pull = wrapped_pull
    _audio_hooked.set()
    _write_status(audio_hook=True)
    _log(f'audio hook installed (XiaoZhi {_client_version()})')


_AMBIENT_IDS = ['rain', 'waves', 'forest', 'stream', 'night', 'sleep_piano', 'fireplace', 'library', 'singing_bowl',
                'white_noise', 'pink_noise', 'brown_noise', 'off']  # 2026-11-12: three generated noises
_AMBIENT_ALL_IDS = _AMBIENT_IDS[:-1] + ['deep_study', 'cozy_read', 'deep_sleep', 'off']
_AMBIENT_STOP_WORDS = frozenset({'off', 'stop', 'none', 'cancel', '0', 'false', '关闭', '关掉', '停止', '取消', '静音', '不叠加', '无'})
_AMBIENT_STOP_PREFIXES = ('关闭', '关掉', '停止', '取消', '别放', '停掉', '不要')
_AMBIENT_ALIASES = {
    '深度自习': 'deep_study', '沉浸自习': 'deep_study', '深度自习配方': 'deep_study',
    '围炉夜读': 'cozy_read', '阅读放空': 'cozy_read', '围炉夜读配方': 'cozy_read',
    '深度入眠': 'deep_sleep', '深度助眠': 'deep_sleep', '深度入眠配方': 'deep_sleep',
    '雨声': 'rain', '细雨': 'rain', '窗外细雨': 'rain', '下雨': 'rain', '下雨声': 'rain', '自然音': 'rain', '环境音': 'rain',
    '白噪音': 'white_noise', '柔和白噪音': 'white_noise', '粉噪音': 'pink_noise', '粉红噪音': 'pink_noise', '粉噪': 'pink_noise',
    '褐噪': 'brown_noise', '褐噪音': 'brown_noise', '静心褐噪': 'brown_noise', '低沉褐噪音': 'brown_noise', '棕噪音': 'brown_noise',
    '海浪': 'waves', '大海': 'waves', '海岸慢浪': 'waves', '潮汐': 'waves', '潮汐声': 'waves', '海浪声': 'waves',
    '森林': 'forest', '森林微风': 'forest', '微风': 'forest', '微风声': 'forest', '林间微风': 'forest', '山谷微风': 'forest', '风声': 'forest', '鸟鸣': 'forest',
    '溪流': 'stream', '溪流声': 'stream', '流水': 'stream', '流水声': 'stream', '山涧溪流': 'stream', '潺潺流水': 'stream', '溪水': 'stream',
    '虫鸣': 'night', '虫鸣声': 'night', '夏夜虫鸣': 'night',
    '轻琴': 'sleep_piano', '雨夜轻琴': 'sleep_piano', '助眠钢琴': 'sleep_piano', '睡眠钢琴': 'sleep_piano', '钢琴': 'sleep_piano', '助眠': 'sleep_piano', '助眠音': 'sleep_piano', '催眠': 'sleep_piano',
    '壁炉': 'fireplace', '壁炉声': 'fireplace', '柴火': 'fireplace', '柴火声': 'fireplace', '壁炉柴火': 'fireplace', '篝火': 'fireplace', '篝火声': 'fireplace', '烤火': 'fireplace', 'fire': 'fireplace',
    '书房': 'library', '图书馆': 'library', '翻书': 'library', '翻书声': 'library', '写字': 'library', '书房自习': 'library', '自习室': 'library',
    '颂钵': 'singing_bowl', '颂钵声': 'singing_bowl', '禅意颂钵': 'singing_bowl', '冥想': 'singing_bowl', '冥想音': 'singing_bowl', '钵音': 'singing_bowl', 'bowl': 'singing_bowl',
}


def _norm_ambient_arg(raw, default: str = '', allow_recipes: bool = True) -> str:
    if raw is False or raw == 0:
        return 'off'
    if raw is None or isinstance(raw, bool):
        return default
    s = str(raw).strip().lower().strip(' ，。！？,.!?《》"\'“”')
    if not s:
        return default
    if s in _AMBIENT_STOP_WORDS or any(s.startswith(p) and len(s) > len(p) for p in _AMBIENT_STOP_PREFIXES):
        return 'off'
    s = _AMBIENT_ALIASES.get(s, s)
    allowed = _AMBIENT_ALL_IDS if allow_recipes else _AMBIENT_IDS
    if s in allowed:
        return s
    for suf in ('环境音', '自然音', '白噪音', '背景音', '助眠音', '音效', '声音', '配方'):
        if s.endswith(suf) and len(s) > len(suf):
            stem = s[:-len(suf)].strip()
            mapped = _AMBIENT_ALIASES.get(stem, stem)
            if mapped in allowed:
                return mapped
    return default

MUSIC_TOOLS = [
    {
        'name': 'self.music.play',
        'description': '统一播放与助眠入口：使用 QQ 音乐无损曲库、高音质广播电台、少儿故事英语、相声评书或 U 盘曲库播放内容，同时负责开启或退出睡前助眠睡眠模式。当用户要求播放歌曲/歌手/排行榜/我喜欢的歌/每日推荐/歌单/U盘音乐，或播放电台广播（如中国之声/音乐之声/亚洲音乐台/怀旧金曲广播/爵士轻音乐台/天津相声广播/呼市交通广播/香港电台等）、少儿故事与英语名著（米小圈上学记/牛津树英语/新概念英语/唐诗三百首/凯叔讲故事/成语故事/睡前故事等，支持断点续播）、相声评书（郭德纲相声/单田芳评书/三国演义评书/水浒传评书/刘兰芳岳飞传等），或说「我要睡觉了」「开启睡眠模式」（query 填 sleep）、「关闭睡眠模式」「不睡了」（query 填 stop_sleep）、播放助眠声音并定时关闭（如「放海浪声30分钟后关」）时调用。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': '歌名、歌手名、歌单名、电台/故事/评书名、助眠声音名，或指令：随机填 random，入睡助眠填 sleep，退出助眠睡眠模式填 stop_sleep'},
                'sleep_minutes': {'type': 'integer', 'description': '可选：多少分钟后渐弱停止（1-480）'},
                'sleep_until': {'type': 'string', 'description': '可选：几点停止，24 小时制 HH:MM，例如 23:30'},
                'all_night': {'type': 'boolean', 'description': '可选：放一整夜（半小时后调轻，早 6:30 停）'},
            },
            'required': ['query'],
        },
    },
    {
        'name': 'self.music.control',
        'description': '控制音乐与电台播放及收藏查询：暂停(pause)、继续(resume)、停止(stop)、下一首/下一台(next)、上一首/上一台(prev)、单曲循环(single)、列表循环(loop)、随机播放(shuffle)、收藏当前歌曲到我喜欢(fav)、取消收藏当前歌曲(unfav)、查询当前正在播放什么歌(status)、打开音乐界面(open_ui)、打开电台界面(open_radio)。（关闭音乐界面回设备主页请调用 self.screen.navigate 传 page="home"）',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['pause', 'resume', 'stop', 'next', 'prev', 'single', 'loop', 'shuffle', 'fav', 'unfav', 'status', 'open_ui', 'open_radio']},
            },
            'required': ['action'],
        },
    },
    # round 109 + Step 5 unified music/sleep timer
    {
        'name': 'self.music.sleep_timer',
        'description': '音乐与助眠睡眠模式的定时关闭、延时或启停：最后 5 分钟音量慢慢变小后停止。当用户说「半小时后关音乐」「20分钟后停止播放」「放到23点半」「放一整夜」「听完这首就停」「再放三首就关」「延长半小时」（extend=true）、「关闭睡眠模式/退出助眠」（stop_sleep=true）、「取消定时关闭」（cancel=true）时调用。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'minutes': {'type': 'integer', 'description': '多少分钟后停止（或 extend=true 时延长的分钟数），1-480'},
                'tracks': {'type': 'integer', 'description': '再播几首后停止（包含正在播的这首），听完这首就停填 1'},
                'until': {'type': 'string', 'description': '几点停止，24 小时制 HH:MM，例如 23:30'},
                'all_night': {'type': 'boolean', 'description': '放一整夜：半小时后自动调小，早上 6:30 停止'},
                'extend': {'type': 'boolean', 'description': '延长当前助眠睡眠定时'},
                'stop_sleep': {'type': 'boolean', 'description': '关闭/退出睡前助眠睡眠模式'},
                'cancel': {'type': 'boolean', 'description': '取消定时关闭'},
            },
        },
    },
    {
        'name': 'self.study.focus',
        'description': '番茄专注计时：屏幕显示倒计时，到点用语音提醒休息，专注期间默认自动开启学习陪伴。当用户说「开始专注25分钟」「我要学习半小时」「开个番茄钟」「结束专注」「不专注了」时调用。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['start', 'stop']},
                'minutes': {'type': 'integer', 'description': '专注多少分钟，默认 25，范围 1-180'},
                'break_minutes': {'type': 'integer', 'description': '休息多少分钟，默认 5，范围 0-60'},
                'with_study': {'type': 'boolean', 'description': '是否同步开启学习陪伴，默认 true'},
                'ambient': {'type': 'string', 'enum': _AMBIENT_ALL_IDS, 'description': '可选专注背景自然音或混音配方'},
            },
            'required': ['action'],
        },
    },
    {
        'name': 'self.music.ambient',
        'description': '播放或关闭高音质自然环境音/双层混音配方：窗外细雨(rain)、海岸慢浪(waves)、林间微风(forest)、山涧溪流(stream)、夏夜虫鸣(night)、雨夜轻琴(sleep_piano)、壁炉柴火(fireplace)、书房自习(library)、禅意颂钵(singing_bowl)、深度自习配方(deep_study)、围炉夜读配方(cozy_read)、深度入眠配方(deep_sleep)、关闭(off)。支持可选 layer 叠加第二层环境音与 layer_gain(0.1-1.0)。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'preset': {'type': 'string', 'enum': _AMBIENT_ALL_IDS},
                'layer': {'type': 'string', 'enum': _AMBIENT_IDS, 'description': '可选叠加的第二层氛围音，不叠加填 off'},
                'layer_gain': {'type': 'number', 'description': '第二层叠加比例 0.1-1.0，默认 0.45'},
            },
            'required': ['preset'],
        },
    },
    {
        'name': 'self.home.timer',
        'description': '主页大屏计时器（倒计时提醒或正向秒表计次）：开始(start)、暂停(pause)、继续(resume)、计次分段(lap)、增减时长(add)、结束取消(stop)。支持 countdown（倒计时）和 stopwatch（正向计时/秒表）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['start', 'pause', 'resume', 'lap', 'add', 'stop']},
                'mode': {'type': 'string', 'enum': ['countdown', 'stopwatch'], 'description': 'countdown 为倒计时，stopwatch 为从0累计的正向秒表'},
                'minutes': {'type': 'number', 'description': '倒计时或增减分钟数，范围 0.1-180'},
                'seconds': {'type': 'integer', 'description': '可选精确秒数（倒计时 5-10800 秒，或 add 增减秒数）'},
                'label': {'type': 'string', 'description': '简短用途标签，如 做题限时、做卷测速、沉浸自习、练琴'},
                'ambient': {'type': 'string', 'enum': _AMBIENT_ALL_IDS, 'description': '可选计时背景自然音或混音配方'},
            },
            'required': ['action'],
        },
    },
    # 2026-11-12 (Claude): the message board and timed reminders
    {
        'name': 'self.home.message',
        'description': '家里的留言板（屏幕和家人手机之间）。用户要给家人留言时（如「给爸爸留言，我到家了」「告诉妈妈我作业写完了」）action 填 send，text 填留言内容，from 填说话的人是谁（知道的话）；用户问「有没有新留言」「读一下留言」时 action 填 read，会把未读留言读出来并标成已读。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['send', 'read']},
                'text': {'type': 'string', 'description': '留言内容（send 时必填，200 字以内）'},
                'from': {'type': 'string', 'enum': ['爸爸', '妈妈', '萌萌', '朵朵'], 'description': '谁留的言（知道的话）'},
            },
            'required': ['action'],
        },
    },
    {
        'name': 'self.home.reminder',
        'description': '定时提醒：到点在屏幕上弹出并朗读。比如「明早7点提醒朵朵带作业」「半小时后提醒我关火」「晚上9点提醒萌萌洗澡」：action 填 add，text 填要提醒的事，who 填被提醒的人（提醒自己可不填），时间用 day（today / tomorrow / 后天 或 YYYY-MM-DD）加 time（24 小时制 HH:MM），或者用 in_minutes（几分钟后）。「有哪些提醒」action 填 list；「取消带作业的提醒」action 填 cancel，keyword 填关键词。每天、工作日或每周几都要提醒的（如「每天晚上9点提醒萌萌洗澡」「工作日早上7点10分提醒朵朵带水杯」「每周一提醒带红领巾」）：repeat 填 daily / workdays / weekly，weekly 时 weekdays 填星期几（如 一、一三五），time 填 HH:MM。叫醒起床、要响铃的请用闹钟工具。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['add', 'list', 'cancel']},
                'text': {'type': 'string', 'description': '要提醒的事'},
                'who': {'type': 'string', 'enum': ['爸爸', '妈妈', '萌萌', '朵朵'], 'description': '提醒谁'},
                'day': {'type': 'string', 'description': 'today、tomorrow、后天，或 YYYY-MM-DD'},
                'time': {'type': 'string', 'description': '24 小时制 HH:MM，例如 07:00、21:30'},
                'in_minutes': {'type': 'integer', 'description': '几分钟后提醒（和 day/time 二选一）'},
                'keyword': {'type': 'string', 'description': '取消时用的关键词'},
                'repeat': {'type': 'string', 'enum': ['once', 'daily', 'workdays', 'weekly'], 'description': '重复：once 只一次（默认）、daily 每天、workdays 工作日（按国家放假安排，放假不提醒、调休上班照提醒）、weekly 每周'},
                'weekdays': {'type': 'string', 'description': 'repeat 为 weekly 时提醒的星期几，如 一、一三五、周六日'},
            },
            'required': ['action'],
        },
    },
    # 2026-11-12 (Antigravity): server health, US-optimized traffic quota, 3-carrier latency, cross-server compare, local tunnels, offline events, and voice screen open
    {
        'name': 'self.server.status',
        'description': '查询或打开哪吒服务器监控状态、跨机器横向对比（哪台服务器延迟最低/最快、哪台负载最高/磁盘最满）、美国优化线路剩余月流量与重置时间、美国优化或任意单机三网（联通/电信/移动）实时延迟与丢包、单台服务器负载与回程波形（如绿云/越南/法国/香港/德国/美国小鸡/日本小鸡）、本机反向隧道与Clash代理健康态、近期掉线与恢复记录、到期时间或年度续费账单总花销。当用户问「服务器都正常吗」「哪台服务器延迟最低」「哪台负载最高」「香港小鸡电信延迟多少」「隧道正常吗」「最近掉过线吗」「美国优化还剩多少流量」「现在三网延迟多少」「日本绿云怎么样」「服务器一年多少钱」「打开香港电信波形」「打开服务器账单」时调用；若用户要求在屏幕上打开或查看面板/波形/账单，将 open_ui 设为 true，并把用户提到的机器与运营商原词填入 query。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'focus': {
                    'type': 'string',
                    'enum': ['overview', 'traffic', 'carriers', 'server', 'compare', 'expiry', 'billing', 'events'],
                    'description': '查询侧重点：整体状态(overview)、美国优化流量(traffic)、美国优化三网延迟(carriers)、指定机器或指定运营商(server)、跨机对比排行(compare)、到期时间(expiry)、年费账单总花销(billing)、掉线与恢复记录(events)',
                },
                'query': {
                    'type': 'string',
                    'description': '可选关键词或原问题，如 哪台延迟最低、哪台负载最高、香港小鸡电信、日本绿云移动、美国优化、越南、隧道状态、掉线记录、年费、打开面板',
                },
                'open_ui': {
                    'type': 'boolean',
                    'description': '用户要求在屏幕上打开/切到服务器大盘、某台机器指定运营商波形图、三网延迟或集群账单总览时填 true；仅口头询问填 false',
                },
            },
        },
    },
    {
        'name': 'self.home.countdown',
        'description': (
            '管理家里屏幕上的「倒数日 / 生日 / 纪念日 / 累计正数日」（只管家里自己记的重要日子，不含法定节假日）。'
            '当用户问「还有多少天中考」「最近家里有什么日子」「妈妈生日还有几天」、或说「帮我加个倒数日…」「记一下农历十月十二妈妈生日」'
            '「记个正数日从今天开始背单词」「把萌萌中考置顶到主页」「删掉期末考倒数日」「打开倒数日页面」时调用。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {
                    'type': 'string',
                    'enum': ['list', 'query', 'add', 'update', 'delete', 'pin', 'unpin', 'open', 'close'],
                    'description': 'list(查全部)/query(查某条还有几天)/add(新增)/update(修改已有日期)/delete(删除)/pin(置顶到主页)/unpin(取消置顶)/open(打开倒数日页面)/close(关闭倒数日回主页)',
                },
                'title': {
                    'type': 'string',
                    'description': '名称（不超过24字），如 萌萌中考、妈妈生日、结婚纪念日、每日坚持阅读',
                },
                'keyword': {
                    'type': 'string',
                    'description': '查询、置顶或删除时的关键词，如 中考、妈妈生日、纪念日',
                },
                'kind': {
                    'type': 'string',
                    'enum': ['once', 'yearly_solar', 'yearly_lunar', 'countup'],
                    'description': 'once=单次目标倒数日，yearly_solar=每年公历生日/纪念日，yearly_lunar=每年农历生日/纪念日，countup=从某天起累计正数日',
                },
                'date': {
                    'type': 'string',
                    'description': '公历日期 YYYY-MM-DD 或 MM-DD（如 2027-06-20、05-20、今天、明天）',
                },
                'lunar_date': {
                    'type': 'string',
                    'description': '农历月日文本，如 十月十二、正月十五、腊月廿八、闰六月十五',
                },
                'lunar_month': {'type': 'integer', 'description': '农历月份 1-12'},
                'lunar_day': {'type': 'integer', 'description': '农历日期 1-30'},
                'lunar_leap': {'type': 'boolean', 'description': '是否闰月'},
                'start_year': {'type': 'integer', 'description': '可选起始年份（如出生年 2014 或结婚年 2015，用于计算周岁/周年）'},
                'category': {
                    'type': 'string',
                    'enum': ['exam', 'birthday', 'anniv', 'life'],
                    'description': '分类：exam(考试日程)/birthday(生日)/anniv(纪念日)/life(生活纪念)',
                },
                'pinned': {'type': 'boolean', 'description': '是否置顶到屏幕主页'},
                'open_ui': {'type': 'boolean', 'description': '同时在屏幕上打开倒数日页面时填 true'},
            },
            'required': ['action'],
        },
    },
    {
        'name': 'self.tutor.explain',
        'description': (
            '使用屏幕上的「AI动态黑板讲题」系统给孩子进行苏格拉底启发式画图讲题、拍草稿找错因、手写习作升格精批或错题换数复测（全九科支持语、数、英、物、化、生、地、史、道法及中英文启发式作文审题与习作批改、找规律降维与错题复测）。'
            '【铁律：凡是孩子或用户口头询问某道数学/物理/化学/生物/地理/历史/道法/语文阅读古诗/英语语法题怎么算、怎么做、怎么赏析，'
            '或说「打开AI讲题」「打开手机拍题」「打开自助听写」「帮我报听写…」「批改我的听写本」「讲一下刚才手机传过来的题」「看看我的草稿哪一步错了」「看看我写的作文怎么改」「考我一道错题本里的题」时，必须调用本工具（文字题填 action=explain 与完整 question；错题复测填 action=mistake_retest；自助听写或听写批改填 action=dictation 并把口头词语或批改要求填入 question），严禁在语音中直接说出算式或最终答案！】'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'action': {
                    'type': 'string',
                    'enum': ['open', 'open_phone', 'phone_snap', 'explain', 'camera_snap', 'mistake_retest', 'dictation'],
                    'description': 'open(打开AI讲题主页)/open_phone(打开手机扫码拍题与整页框选页)/phone_snap(直接讲解或批改刚才手机上传的题目/草稿)/explain(在动态黑板上画图讲解数学/物理/英语文字题)/camera_snap(用USB高拍仪抓拍桌面题目或草稿开讲)/mistake_retest(从错题本挑题脱敏换数复测)/dictation(打开中英文自助听写、按口头词语准备听写或用高拍仪批改听写本)',
                },
                'question': {
                    'type': 'string',
                    'description': '要讲解的题目内容（action=explain时填写）',
                },
                'mode': {
                    'type': 'string',
                    'enum': ['fast', 'deep', 'backup'],
                    'description': 'fast(默认主力GPT-6.1-Terra) / deep(深度讲解GPT-6.1-Sol) / backup(备用DeepSeek路线)',
                },
                'pedagogy': {
                    'type': 'string',
                    'enum': ['auto', 'elem', 'junior'],
                    'description': 'auto(智能适龄) / elem(小学画图份数法，给妹妹朵朵等小学生用，禁用x方程) / junior(初中方程与几何定理法，给姐姐萌萌等初中生用)',
                },
                'page': {
                    'type': 'integer',
                    'description': '可选作业夹页码（1-4），如用户说打开第2页作业或讲第2页的题时填 2',
                },
            },
            'required': ['action'],
        },
    },
    {
        'name': 'self.tutor.dictation',
        'description': (
            '中英文自助听写全程语音控制（动嘴不动手）：当孩子正在听写或准备听写，说「开始听写」「继续播报」（command="play"）、'
            '「再读一遍」「没听清重读一下」（command="replay"）、「下一个词」「下一题」（command="next"）、「上一个词」（command="prev"）、'
            '「暂停听写」「等一下还没写完」（command="pause"）、「听写错题本里的易错词」（command="start_mistakes"）、'
            '「听写这几个词：…」（command="start_words" 并填 words）、「拍课本词表听写」（command="start_camera"）、'
            '「批改我的听写本」（command="grade"）、「展开核对答案」（command="reveal"）、「重默刚才写错的词」（command="retry_wrong"）、'
            '「现在听写到第几个了」（command="status"）时调用。【铁律：听写未核对答案前严禁在语音回复中说出原词或拼写！】'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'command': {
                    'type': 'string',
                    'enum': ['play', 'replay', 'next', 'prev', 'pause', 'start_mistakes', 'start_words', 'start_camera', 'grade', 'reveal', 'retry_wrong', 'status', 'open'],
                    'description': '听写控制动作',
                },
                'words': {
                    'type': 'string',
                    'description': '可选：command="start_words" 时要听写的词语或英文单词列表（空格或逗号分隔）',
                },
                'idx': {
                    'type': 'integer',
                    'description': '可选：跳到第几个词（从1开始，如用户说跳到第5个词填 5）',
                },
            },
            'required': ['command'],
        },
    },
    {
        'name': 'self.study.summary',
        'description': (
            '查询孩子今日或近 7 天的专注学习时长、坐姿专注表现，以及 AI 讲题错题本进度（还剩几道薄弱题未毕业、今天有几道到期该复习、已攻克毕业几道）。'
            '当家长或孩子问「今天专注学了多久」「今天坐姿怎么样」「这周学习情况如何」「错题本还剩几道题」「今天有几道错题要复习」时调用。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'scope': {
                    'type': 'string',
                    'enum': ['all', 'today', 'week', 'mistakes'],
                    'description': '查询侧重点：all(学习时长+错题进度综合)、today(今日专注与坐姿)、week(近7天趋势)、mistakes(错题本与艾宾浩斯复习)',
                },
                'open_ui': {
                    'type': 'boolean',
                    'description': '若用户同时要求在屏幕上打开错题本/讲题主页查看，填 true',
                },
            },
        },
    },
]
_MY_TOOLS = (
    'self.music.play', 'self.music.control', 'self.music.sleep_timer', 'self.study.focus',
    'self.music.ambient', 'self.home.timer', 'self.home.message', 'self.home.reminder',
    'self.home.countdown', 'self.server.status', 'self.tutor.explain',
    'self.tutor.dictation', 'self.study.summary',
)


def _opt_bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        s = v.strip().lower()
        if s in ('true', '1', 'yes'):
            return True
        if s in ('false', '0', 'no'):
            return False
    return None


def _sleep_body(args_: dict) -> dict:
    # 2026-11-12: voice timers fade over their last 5 minutes (a third of shorter ones); until HH:MM; all night
    if _opt_bool(args_.get('cancel')) is True:
        return {'cancel': True}
    if _opt_bool(args_.get('all_night')) is True:
        return {'night': True}
    until = args_.get('until')
    if isinstance(until, str) and 0 < len(until.strip()) <= 8:
        return {'until': until.strip(), 'fade': 300}
    for key, lo, hi in (('minutes', 1, 480), ('tracks', 1, 50)):
        v = args_.get(key)
        if isinstance(v, bool) or v is None:
            continue
        try:
            n = int(float(v))
        except (TypeError, ValueError, OverflowError):
            continue
        if n >= lo:
            n = min(hi, n)
            return {key: n, 'fade': 300} if key == 'minutes' else {key: n}
    return {'minutes': 30, 'fade': 300}


def _focus_body(args_: dict) -> dict:
    raw_act = str(args_.get('action') or 'start').strip().lower()
    if raw_act in ('stop', 'cancel', 'end', 'off', '结束', '取消', '停止', '关闭') or any(
        k in raw_act for k in ('stop', 'cancel', '结束', '取消', '停止', '关闭')
    ):
        return {'action': 'stop'}
    v = args_.get('minutes', 25)
    try:
        n = int(float(v)) if not isinstance(v, bool) else 25
    except (TypeError, ValueError, OverflowError):
        n = 25
    out = {'action': 'start', 'minutes': n if 1 <= n <= 180 else 25}
    bv = args_.get('break_minutes')
    if bv is not None and not isinstance(bv, bool):
        try:
            bn = int(float(bv))
            if 0 <= bn <= 60:
                out['break_minutes'] = bn
        except (TypeError, ValueError, OverflowError):
            pass
    ws = _opt_bool(args_.get('with_study'))
    if ws is not None:
        out['with_study'] = ws
    amb = _norm_ambient_arg(args_.get('ambient'), default='', allow_recipes=True)
    if amb in _AMBIENT_ALL_IDS:
        out['ambient'] = amb
    return out


def _call_study_focus(body: dict) -> str:
    payload = json.dumps(body).encode('utf-8')
    try:
        return _open_local_bytes(
            'http://127.0.0.1:8095/api/home/focus',
            data=payload,
            headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8095', 'X-TS-Internal': '1'},
            method='POST',
            timeout=8,
        ).decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    except urllib.error.URLError:
        pass
    try:
        return _open_local_bytes(
            'http://127.0.0.1:8093/api/study/focus',
            data=payload,
            headers={'Content-Type': 'application/json'},
            method='POST',
            timeout=10,
        ).decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None


_TIMER_ACT_ALIASES = {
    'start': 'start', '开始': 'start',
    'pause': 'pause', '暂停': 'pause',
    'resume': 'resume', 'continue': 'resume', '继续': 'resume',
    'lap': 'lap', '计次': 'lap', '分段': 'lap',
    'add': 'add', '加时': 'add', '增加': 'add',
    'stop': 'stop', 'cancel': 'stop', 'reset': 'stop', 'ack': 'stop',
    'end': 'stop', 'clear': 'stop', 'off': 'stop',
    '取消': 'stop', '停止': 'stop', '关闭': 'stop', '重置': 'stop', '结束': 'stop',
}


_HOME_BASE = 'http://127.0.0.1:8095'


def get_home_desk_timer(include_done: bool = False) -> dict | None:
    req = urllib.request.Request(
        f'{_HOME_BASE}/api/home/state',
        headers={'Host': '127.0.0.1:8095'},
        method='GET',
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=1.5) as r:
            data = json.loads(r.read(65536).decode('utf-8', errors='replace'))
    except Exception:
        return None
    t = data.get('timer') if isinstance(data, dict) else None
    phases = ('running', 'paused', 'done') if include_done else ('running', 'paused')
    if isinstance(t, dict) and t.get('phase') in phases:
        return t
    return None


def _call_home_timer(args_: dict) -> str:
    raw_act = str(args_.get('action') or 'start').strip().lower()
    act = _TIMER_ACT_ALIASES.get(raw_act, raw_act)
    if act not in ('start', 'pause', 'resume', 'lap', 'add', 'stop'):
        raise ValueError(f'未知计时指令: {raw_act}')
    body = {'action': act}
    if act == 'start':
        lbl = str(args_.get('label') or '').strip()[:20]
        mode = str(args_.get('mode') or '').strip().lower()
        if mode == 'stopwatch' or (mode != 'countdown' and any(k in lbl for k in ('正向', '秒表', '测速'))):
            body['mode'] = 'stopwatch'
        else:
            raw_s = args_.get('seconds')
            sec = None
            if raw_s is not None and not isinstance(raw_s, bool):
                try:
                    sf = float(raw_s)
                    if math.isfinite(sf) and sf > 0:
                        sec = int(round(max(5.0, min(10800.0, sf))))
                except (TypeError, ValueError, OverflowError):
                    sec = None
            if sec is None:
                raw_m = args_.get('minutes', 15)
                try:
                    mf = float(raw_m) if not isinstance(raw_m, bool) else 15.0
                except (TypeError, ValueError, OverflowError):
                    mf = 15.0
                if not math.isfinite(mf) or mf <= 0:
                    mf = 15.0
                sec = int(round(max(5.0, min(10800.0, mf * 60.0))))
            body['seconds'] = sec
        if lbl:
            body['label'] = lbl
        amb = _norm_ambient_arg(args_.get('ambient'), default='', allow_recipes=True)
        if amb in _AMBIENT_ALL_IDS:
            body['ambient'] = amb
    elif act == 'add':
        raw_s = args_.get('seconds')
        delta = None
        if raw_s is not None and not isinstance(raw_s, bool):
            try:
                sf = float(raw_s)
                if math.isfinite(sf):
                    delta = int(round(sf))
            except (TypeError, ValueError, OverflowError):
                delta = None
        if delta is None:
            raw_m = args_.get('minutes', 1)
            try:
                mf = float(raw_m) if not isinstance(raw_m, bool) else 1.0
            except (TypeError, ValueError, OverflowError):
                mf = 1.0
            if not math.isfinite(mf):
                mf = 1.0
            delta = int(round(mf * 60.0))
        delta = max(-3600, min(3600, delta))
        body['seconds'] = delta if delta != 0 else 60
    req = urllib.request.Request(
        f'{_HOME_BASE}/api/home/timer',
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8095', 'X-TS-Internal': '1'},
        method='POST',
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=8) as r:
            return r.read(65536).decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None


_FAMILY = ('爸爸', '妈妈', '萌萌', '朵朵')


def _post_home_tool(body: dict) -> str:
    """2026-11-12: the home service's message board / reminder endpoint; returns the sentence 小麦 should say."""
    req = urllib.request.Request(
        'http://127.0.0.1:8095/api/home/messages/tool',
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8095', 'X-TS-Internal': '1'},
        method='POST',
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=8) as r:
            data = json.loads(r.read(65536).decode('utf-8', errors='replace'))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    if not isinstance(data, dict):
        raise RuntimeError('留言板没有回应')
    return str(data.get('text') or ('好的' if data.get('ok') else '没有办成'))


def _call_home_message(args_: dict) -> str:
    act = str(args_.get('action') or 'send').strip().lower()
    if act in ('read', 'list', 'check', '读', '读留言', '查看'):
        return _post_home_tool({'action': 'read'})
    text = str(args_.get('text') or '').strip()
    if not text:
        raise ValueError('留言内容是空的')
    who = args_.get('from') if args_.get('from') in _FAMILY else ''
    return _post_home_tool({'action': 'send', 'text': text[:200], 'from': who})


def _call_home_reminder(args_: dict) -> str:
    act = str(args_.get('action') or 'add').strip().lower()
    if act in ('list', 'reminders', '查看', '列表'):
        return _post_home_tool({'action': 'reminders'})
    if act in ('cancel', 'delete', 'remove', '取消', '删除'):
        return _post_home_tool({'action': 'cancel', 'keyword': str(args_.get('keyword') or args_.get('text') or '').strip()[:20]})
    body = {'action': 'remind', 'text': str(args_.get('text') or '').strip()[:200],
            'who': args_.get('who') if args_.get('who') in _FAMILY else ''}
    for k in ('day', 'time', 'at'):
        if isinstance(args_.get(k), str) and args_[k].strip():
            body[k] = args_[k].strip()[:20]
    if args_.get('in_minutes') is not None and not isinstance(args_.get('in_minutes'), bool):
        body['in_minutes'] = args_['in_minutes']
    if args_.get('repeat') in ('daily', 'workdays', 'weekly'):
        body['repeat'] = args_['repeat']
        if isinstance(args_.get('weekdays'), str) and args_['weekdays'].strip():
            body['weekdays'] = args_['weekdays'].strip()[:20]
    if not body['text']:
        raise ValueError('要提醒什么事没听清')
    return _post_home_tool(body)

def _call_home_countdown(args_: dict) -> str:
    act_raw = str(args_.get('action') or 'list').strip().lower()
    act_map = {
        '查看': 'list', '列表': 'list', '查询': 'query', '查': 'query',
        '添加': 'add', '新增': 'add', '新建': 'add', '记': 'add',
        '修改': 'update', '更新': 'update', '编辑': 'update', '改': 'update',
        '删除': 'delete', '取消': 'delete', '移除': 'delete',
        '置顶': 'pin', '取消置顶': 'unpin',
        '打开': 'open', '打开页面': 'open',
        '关闭': 'close', '关闭页面': 'close', '退出': 'close', '返回': 'close',
    }
    act = act_map.get(act_raw, act_raw)
    body = {'action': act}
    for k in ('title', 'keyword', 'kind', 'date', 'lunar_date', 'category', 'who'):
        if isinstance(args_.get(k), str) and args_[k].strip():
            body[k] = args_[k].strip()[:40]
    for ik in ('month', 'day', 'lunar_month', 'lunar_day', 'start_year'):
        v = args_.get(ik)
        if v is not None and not isinstance(v, bool):
            try:
                body[ik] = int(v)
            except (TypeError, ValueError, OverflowError):
                pass
    for bk in ('lunar_leap', 'pinned', 'open_ui', 'repeat'):
        if bk in args_:
            bv = _opt_bool(args_.get(bk))
            if bv is not None:
                body[bk] = bv
    q_txt = f"{body.get('title', '')} {body.get('keyword', '')}"
    if act in ('list', 'query') and any(k in q_txt for k in ('打开', '看页面', '看看倒数日', '调出', '切到')):
        body['open_ui'] = True
    req = urllib.request.Request(
        'http://127.0.0.1:8095/api/home/countdowns/tool',
        data=json.dumps(body).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8095', 'X-TS-Internal': '1'},
        method='POST',
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=8) as r:
            data = json.loads(r.read(65536).decode('utf-8', errors='replace'))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    if not isinstance(data, dict):
        raise RuntimeError('倒数日服务没有回应')
    return str(data.get('text') or ('好的' if data.get('ok') else '没有办成'))



_SERVER_OPEN_KW = ('打开', '看面板', '看看面板', '看波形', '波形图', '看详情', '切到', '切屏', '调出', '大盘', '显示面板', '展开面板', '弹出来', '点开')


def _call_server_status(args_: dict) -> str:
    focus = str(args_.get('focus') or '').strip()[:24]
    query = str(args_.get('query') or '').strip()[:80]
    open_ui = bool(_opt_bool(args_.get('open_ui')) is True or any(k in query for k in _SERVER_OPEN_KW))
    params = {'focus': focus, 'query': query}
    if open_ui:
        params['open_ui'] = '1'
    qs = urllib.parse.urlencode(params)
    req = urllib.request.Request(
        f'http://127.0.0.1:8092/api/voice_summary?{qs}',
        headers={'Host': '127.0.0.1:8092'},
        method='GET',
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=10) as r:
            data = json.loads(r.read(65536).decode('utf-8', errors='replace'))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    if not isinstance(data, dict) or not data.get('text'):
        raise RuntimeError('服务器监控暂时没有回应')
    return str(data['text'])


_TUTOR_BASE = 'http://127.0.0.1:8096'
_STUDY_BASE = 'http://127.0.0.1:8093'
_STUDY_PARENT_BASE = 'http://127.0.0.1:8094'

_DICT_CMD_ALIASES = {
    'play': 'play', 'start': 'play', 'resume': 'play', 'continue': 'play', '开始': 'play', '开始播报': 'play', '继续': 'play', '继续播报': 'play', '继续听写': 'play',
    'replay': 'replay', 'repeat': 'replay', 'again': 'replay', '再读一遍': 'replay', '重播': 'replay', '再来一遍': 'replay', '重读': 'replay',
    'next': 'next', '下一个': 'next', '下一个词': 'next', '下一题': 'next', '往下': 'next',
    'prev': 'prev', 'previous': 'prev', '上一个': 'prev', '上一个词': 'prev', '上一题': 'prev',
    'pause': 'pause', 'stop': 'pause', 'wait': 'pause', '暂停': 'pause', '暂停听写': 'pause', '等一下': 'pause',
    'start_mistakes': 'start_mistakes', 'mistakes': 'start_mistakes', '错词': 'start_mistakes', '错题本': 'start_mistakes', '听写错词': 'start_mistakes',
    'start_words': 'start_words', 'words': 'start_words',
    'start_camera': 'start_camera', 'camera': 'start_camera', '拍词表': 'start_camera', '拍课本': 'start_camera',
    'grade': 'grade', 'check': 'grade', '批改': 'grade', '批改听写': 'grade', '批改听写本': 'grade',
    'reveal': 'reveal', 'answer': 'reveal', '答案': 'reveal', '核对答案': 'reveal', '展开答案': 'reveal',
    'retry_wrong': 'retry_wrong', '重默': 'retry_wrong', '错词重默': 'retry_wrong',
    'status': 'status', 'progress': 'status', '进度': 'status', '第几个': 'status',
    'open': 'open', '打开': 'open',
}


def _infer_dictation_cmd_from_text(q: str) -> str:
    s = str(q or '').strip().lower()
    if not s:
        return ''
    if any(k in s for k in ('再读一遍', '重读', '再来一遍', '重播', '没听清')):
        return 'replay'
    if any(k in s for k in ('下一个', '下一词', '下一题', '后一个')):
        return 'next'
    if any(k in s for k in ('上一个', '上一词', '上一题', '前一个')):
        return 'prev'
    if any(k in s for k in ('暂停', '等一下', '别播了', '先停一下')):
        return 'pause'
    if any(k in s for k in ('继续播报', '继续听写', '开始播报')):
        return 'play'
    if any(k in s for k in ('错题本', '易错词', '错词抽查')):
        return 'start_mistakes'
    if any(k in s for k in ('重默', '错词巩固')):
        return 'retry_wrong'
    if any(k in s for k in ('核对答案', '展开答案', '看答案', '公布答案')):
        return 'reveal'
    if any(k in s for k in ('拍词表', '拍课本')):
        return 'start_camera'
    if any(k in s for k in ('第几个', '到哪了', '听写进度', '还有几个')):
        return 'status'
    return ''


def _call_tutor_dictation(args_: dict) -> str:
    raw_cmd = str(args_.get('command') or args_.get('action') or 'status').strip().lower()
    words = str(args_.get('words') or args_.get('question') or '').strip()[:600]
    cmd = _DICT_CMD_ALIASES.get(raw_cmd) or _infer_dictation_cmd_from_text(raw_cmd) or _infer_dictation_cmd_from_text(words)
    if not cmd:
        cmd = 'start_words' if words else 'open'
    payload: dict = {'action': 'dictation_ctl', 'command': cmd}
    if words:
        payload['words'] = words
    raw_idx = args_.get('idx')
    if raw_idx is not None and not isinstance(raw_idx, bool):
        try:
            idx_i = int(raw_idx)
            if 1 <= idx_i <= 36:
                payload['idx'] = idx_i - 1
        except (TypeError, ValueError, OverflowError):
            pass
    req = urllib.request.Request(
        f'{_TUTOR_BASE}/api/tutor/tool',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8096', 'X-TS-Internal': '1'},
        method='POST',
    )
    req_timeout = 28 if cmd in ('grade', 'start_camera') else 12
    try:
        with _NO_PROXY_OPENER.open(req, timeout=req_timeout) as r:
            data = json.loads(r.read(65536).decode('utf-8', errors='replace'))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    if not isinstance(data, dict) or not data.get('text'):
        raise RuntimeError('AI听写服务暂时没有回应')
    if cmd in ('play', 'replay', 'next', 'prev', 'start_mistakes', 'start_words', 'start_camera', 'retry_wrong') and data.get('ok') is not False:
        _suppress_active_client_followup()
    return str(data['text'])


def _call_study_summary(args_: dict) -> str:
    scope = str(args_.get('scope') or 'all').strip().lower()
    if scope not in ('all', 'today', 'week', 'mistakes'):
        scope = 'all'
    open_ui = _opt_bool(args_.get('open_ui')) is True

    study_st = None
    days_list = []
    mistakes_data = None

    def _fetch_study_st():
        req_s = urllib.request.Request(f'{_STUDY_BASE}/api/study', headers={'Host': '127.0.0.1:8093'}, method='GET')
        with _NO_PROXY_OPENER.open(req_s, timeout=3.5) as r:
            obj = json.loads(r.read(65536).decode('utf-8', errors='replace'))
            return obj if isinstance(obj, dict) else None

    def _fetch_days_7():
        req_d = urllib.request.Request(f'{_STUDY_PARENT_BASE}/api/parent/days?n=7', headers={'Host': '127.0.0.1:8094'}, method='GET')
        with _NO_PROXY_OPENER.open(req_d, timeout=3.5) as r:
            obj_d = json.loads(r.read(65536).decode('utf-8', errors='replace'))
            return obj_d['days'] if isinstance(obj_d, dict) and isinstance(obj_d.get('days'), list) else []

    def _fetch_mistakes():
        req_m = urllib.request.Request(f'{_TUTOR_BASE}/api/tutor/mistakes', headers={'Host': '127.0.0.1:8096'}, method='GET')
        with _NO_PROXY_OPENER.open(req_m, timeout=3.5) as r:
            obj_m = json.loads(r.read(131072).decode('utf-8', errors='replace'))
            return obj_m if isinstance(obj_m, dict) and obj_m.get('ok') else None

    _f_st = _SUMMARY_POOL.submit(_fetch_study_st) if scope in ('all', 'today', 'week') else None
    _f_dy = _SUMMARY_POOL.submit(_fetch_days_7) if scope in ('all', 'today', 'week') else None
    _f_mk = _SUMMARY_POOL.submit(_fetch_mistakes) if scope in ('all', 'mistakes') else None
    if _f_st is not None:
        try:
            study_st = _f_st.result(timeout=3.8)
        except Exception:
            pass
    if _f_dy is not None:
        try:
            days_list = _f_dy.result(timeout=3.8) or []
        except Exception:
            pass
    if _f_mk is not None:
        try:
            mistakes_data = _f_mk.result(timeout=3.8)
        except Exception:
            pass

    if open_ui:
        try:
            req_o = urllib.request.Request(
                f'{_TUTOR_BASE}/api/tutor/tool',
                data=json.dumps({'action': 'open', 'open_view': 'samples'}).encode('utf-8'),
                headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8096', 'X-TS-Internal': '1'},
                method='POST',
            )
            with _NO_PROXY_OPENER.open(req_o, timeout=4.0) as ro:
                ro.read(4096)
        except Exception:
            pass

    parts = []
    if scope in ('all', 'today', 'week') and (study_st is not None or days_list):
        valid_days = [d for d in (days_list or []) if isinstance(d, dict)]
        td_day = max(valid_days, key=lambda d: str(d.get('date') or '')) if valid_days else {}
        td_live = (study_st or {}).get('today') if isinstance((study_st or {}).get('today'), dict) else {}
        pres_min = int(round(float(td_day.get('present_seconds') or 0) / 60.0))
        foc_sec_min = int(round(float(td_day.get('focused_seconds') or 0) / 60.0))
        live_foc = td_live.get('focus')
        pomo_min = int(
            (live_foc.get('minutes') if isinstance(live_foc, dict) else 0)
            or td_live.get('focus_minutes')
            or td_day.get('focus_minutes')
            or 0
        )
        eff_today_min = max(foc_sec_min, pomo_min)
        rem_map = td_day.get('reminders') if isinstance(td_day.get('reminders'), dict) else {}
        live_rem = td_live.get('reminders')
        live_rem_cnt = (
            sum(int(v or 0) for v in live_rem.values())
            if isinstance(live_rem, dict)
            else int(td_live.get('reminders_count') or 0)
        )
        rem_cnt = sum(int(v or 0) for v in rem_map.values()) if rem_map else live_rem_cnt
        fc_now = (study_st or {}).get('focus') if isinstance((study_st or {}).get('focus'), dict) else {}
        in_prog_foc_min = 0
        if fc_now.get('phase') == 'focus':
            try:
                in_prog_foc_min = max(0, int((float(fc_now.get('minutes') or 0) * 60.0 - float(fc_now.get('remaining') or 0)) // 60))
            except (TypeError, ValueError, OverflowError):
                in_prog_foc_min = 0
        if eff_today_min == 0 and in_prog_foc_min > 0:
            eff_today_min = in_prog_foc_min
        if fc_now.get('active') or fc_now.get('phase') in ('focus', 'break'):
            rem_m = max(1, int(math.ceil(float(fc_now.get('remaining') or 60) / 60.0)))
            ph_s = '课间休息' if fc_now.get('phase') == 'break' else '番茄专注'
            parts.append(f'当前正在进行{ph_s}（还剩约 {rem_m} 分钟）')
        if eff_today_min > 0 or pres_min > 0:
            posture_s = '坐姿保持很端正，零提醒' if rem_cnt == 0 else f'期间坐姿提醒 {rem_cnt} 次'
            parts.append(f'今天已累计专注学习约 {eff_today_min} 分钟（书桌在座 {max(pres_min, eff_today_min)} 分钟，{posture_s}）')
        elif fc_now.get('phase') == 'focus':
            parts.append('本轮专注刚开始，继续加油')
        else:
            parts.append('今天暂时还没有记录到书桌专注时长')

        if scope in ('all', 'week') and len(days_list) > 1:
            wk_pres_sec = sum(float(d.get('present_seconds') or 0) for d in days_list[:7] if isinstance(d, dict))
            wk_foc_sec = sum(
                max(float(d.get('focused_seconds') or 0), float(d.get('focus_minutes') or 0) * 60.0)
                for d in days_list[:7] if isinstance(d, dict)
            )
            wk_days = sum(
                1 for d in days_list[:7]
                if isinstance(d, dict) and (float(d.get('present_seconds') or 0) >= 300 or float(d.get('focus_minutes') or 0) >= 5)
            )
            wk_min = int(round(max(wk_foc_sec, wk_pres_sec * 0.8) / 60.0))
            if wk_days > 0:
                parts.append(f'近 7 天共打卡学习 {wk_days} 天，累计专注约 {wk_min} 分钟')

    if scope in ('all', 'mistakes') and mistakes_data is not None:
        msum = mistakes_data.get('summary') if isinstance(mistakes_data.get('summary'), dict) else {}
        mlist = mistakes_data.get('mistakes') if isinstance(mistakes_data.get('mistakes'), list) else []
        act_c = int(msum.get('active_count') or 0)
        due_c = int(msum.get('due_count') or 0)
        grad_c = int(msum.get('graduated_count') or 0)
        if act_c == 0 and grad_c == 0:
            parts.append('错题本目前是空的，还没有待攻克的错题')
        elif act_c == 0:
            parts.append(f'太棒了！错题本里原有的 {grad_c} 道题已全部攻克毕业，目前零积压')
        else:
            _subj_cn = {
                'math': '数学', 'chinese': '语文', 'english': '英语',
                'physics': '物理', 'chemistry': '化学', 'history': '历史',
                'civics': '道法', 'politics': '道法', 'biology': '生物',
                'geography': '地理', 'science': '科学', 'other': '综合',
            }
            subj_counts: dict[str, int] = {}
            dict_cnt = 0
            for m in mlist:
                if not isinstance(m, dict) or m.get('graduated'):
                    continue
                if str(m.get('error_tag') or '').startswith('听写·'):
                    dict_cnt += 1
                raw_sb = str(m.get('subject') or m.get('cat_label') or '').strip()
                sb = _subj_cn.get(raw_sb.lower(), raw_sb) if raw_sb else ''
                if sb:
                    subj_counts[sb] = subj_counts.get(sb, 0) + 1
            top_subjs = '、'.join(f'{k}{v}道' for k, v in sorted(subj_counts.items(), key=lambda kv: -kv[1])[:3])
            due_txt = f'，其中今天有 {due_c} 道已到艾宾浩斯复习时间（可以说「考我一道错题」开始闯关）' if due_c > 0 else '，今天暂无到期急需复习的题目'
            grad_txt = f'，累计已攻克毕业 {grad_c} 道' if grad_c > 0 else ''
            dict_txt = f'（含 {dict_cnt} 个听写易错词，可说「听写错题本易错词」抽查）' if dict_cnt > 0 else ''
            subj_txt = f'，主要分布在{top_subjs}' if top_subjs else ''
            parts.append(f'AI 错题本目前还有 {act_c} 道未毕业薄弱题{subj_txt}{dict_txt}{due_txt}{grad_txt}')

    if not parts:
        raise RuntimeError('学习伴学与错题服务暂时没有回应')
    return '；'.join(parts) + '。'


def _call_tutor_tool(args_: dict) -> str:
    act_in = str(args_.get('action') or 'open').strip()
    q_in = str(args_.get('question') or '').strip()
    if act_in == 'dictation' and q_in:
        inferred = _infer_dictation_cmd_from_text(q_in)
        if inferred:
            return _call_tutor_dictation({'command': inferred, 'words': q_in})
    m_raw = str(args_.get('mode') or '').strip().lower()
    p_raw = str(args_.get('pedagogy') or '').strip().lower()
    payload = {
        'action': act_in,
        'question': q_in,
        'mode': m_raw if m_raw in ('deep', 'backup') else 'fast',
        'pedagogy': p_raw if p_raw in ('elem', 'junior') else 'auto',
    }
    raw_pg = args_.get('page')
    if raw_pg is not None and not isinstance(raw_pg, bool):
        try:
            pg_i = int(raw_pg)
            if 1 <= pg_i <= 4:
                payload['page'] = pg_i
        except (TypeError, ValueError, OverflowError):
            pass
    req = urllib.request.Request(
        f'{_TUTOR_BASE}/api/tutor/tool',
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8096', 'X-TS-Internal': '1'},
        method='POST',
    )
    req_timeout = 12 if (payload['action'] in ('open', 'open_phone') and not payload['question']) else 27
    try:
        with _NO_PROXY_OPENER.open(req, timeout=req_timeout) as r:
            data = json.loads(r.read(65536).decode('utf-8', errors='replace'))
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    if not isinstance(data, dict) or not data.get('text'):
        raise RuntimeError('AI讲题服务暂时没有回应')
    return str(data['text'])


def _call_music_ambient(args_: dict) -> str:
    preset = _norm_ambient_arg(args_.get('preset'), default='rain', allow_recipes=True)
    fwd = {'preset': preset}
    lay = _norm_ambient_arg(args_.get('layer'), default='', allow_recipes=False)
    if lay in _AMBIENT_IDS:
        fwd['layer'] = lay
    raw_lg = args_.get('layer_gain')
    if raw_lg is not None and not isinstance(raw_lg, bool):
        try:
            lg_f = float(raw_lg)
            if math.isfinite(lg_f):
                if lg_f > 1.001:
                    lg_f /= 100.0
                fwd['layer_gain'] = round(max(0.10, min(1.00, lg_f)), 2)
        except (TypeError, ValueError, OverflowError):
            pass
    req_home = urllib.request.Request(
        'http://127.0.0.1:8095/api/home/music',
        data=json.dumps({'action': 'ambient', **fwd}).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Host': '127.0.0.1:8095', 'X-TS-Internal': '1'},
        method='POST',
    )
    try:
        with _NO_PROXY_OPENER.open(req_home, timeout=6) as r:
            return r.read(65536).decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None
    except urllib.error.URLError:
        pass
    return _call_qqmusic_api('/api/music/ambient', fwd)


def _call_qqmusic_api(path: str, body: dict) -> str:
    try:
        return _open_local_bytes(
            f'http://127.0.0.1:8091{path}',
            data=json.dumps(body).encode('utf-8'),
            headers={'Content-Type': 'application/json'},
            method='POST',
            timeout=18,
        ).decode('utf-8', errors='replace')
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(4096).decode('utf-8', errors='replace').strip()
        finally:
            e.close()
        raise RuntimeError(detail or str(e)) from None


_SLEEP_START_WORDS = frozenset({'sleep', '睡觉', '睡眠', '睡眠模式', '开启睡眠', '开启睡眠模式', '我要睡觉了', '要睡觉了', '睡觉了', '晚安', '哄睡', '入睡', '助眠'})
_SLEEP_STOP_WORDS = frozenset({
    'stop_sleep', '关闭睡眠', '关闭睡眠模式', '退出睡眠', '退出睡眠模式', '结束睡眠', '结束睡眠模式',
    '取消睡眠', '取消睡眠模式', '关闭助眠', '停止助眠', '关掉助眠', '关掉睡眠', '关掉睡眠模式', '不睡了', '起床了', '我醒了', '醒了',
})
_SLEEP_SOUND_WORDS = frozenset({'助眠音乐', '睡眠音乐', '催眠曲', '摇篮曲', '助眠钢琴', '睡前轻音乐', '钢琴摇篮曲', '睡前音乐'})
_SLEEP_COMBO_WORDS = frozenset({'雨夜壁炉', '深度入眠', '林间溪涧', '溪边琴音', '海边夏夜', '炉边听雨', '白噪细雨', '粉噪海浪', '褐噪细雨', '溪畔冥想', '围炉轻琴'})
_SLEEP_EXTEND_WORDS = frozenset({'extend', '延长', '再放', '再放一会', '多放一会', '再放一会儿'})


def _extract_inline_sleep_timer(args_: dict) -> dict:
    if _opt_bool(args_.get('all_night')) is True:
        return {'night': True}
    raw_until = args_.get('sleep_until') or args_.get('until')
    if isinstance(raw_until, str) and 0 < len(raw_until.strip()) <= 8:
        return {'until': raw_until.strip()[:8]}
    raw_min = args_.get('sleep_minutes') if 'sleep_minutes' in args_ else args_.get('minutes')
    if raw_min is not None and not isinstance(raw_min, bool):
        try:
            m = int(float(raw_min))
            if m >= 1:
                return {'minutes': min(480, m)}
        except (TypeError, ValueError, OverflowError):
            pass
    return {}


def _call_music_fav_or_status(act: str) -> str:
    try:
        raw_st = _open_local_bytes('http://127.0.0.1:8091/api/music/status?omit_heavy=1', method='GET', timeout=4)
        st = json.loads(raw_st.decode('utf-8', errors='replace'))
    except Exception as e:
        raise RuntimeError(f'读取当前音乐状态失败: {e}') from None
    trk = (st.get('track') or {}) if isinstance(st, dict) else {}
    title = str(trk.get('title') or trk.get('name') or '').strip()
    singer = str(trk.get('singer') or trk.get('artist') or '').strip()
    mid = str(trk.get('mid') or '').strip()
    if act == 'status':
        amb = st.get('ambient') if isinstance(st, dict) else None
        if amb and (not title or not st.get('playing') or st.get('paused')):
            amb_name = str(amb.get('name') or amb.get('primary_name') or amb.get('preset') or '白噪音').strip() if isinstance(amb, dict) else str(amb).strip()
            return json.dumps({'ok': True, 'playing': True, 'ambient': amb, 'message': f'当前正在播放环境氛围音：{amb_name}'}, ensure_ascii=False)
        if not title:
            return json.dumps({'ok': True, 'playing': False, 'message': '当前没有正在播放的歌曲'}, ensure_ascii=False)
        state_lbl = '正在播放' if st.get('playing') else ('已暂停' if st.get('paused') else '当前曲目')
        who = f'{singer}的《{title}》' if singer else f'《{title}》'
        return json.dumps({'ok': True, 'playing': bool(st.get('playing')), 'paused': bool(st.get('paused')), 'track': trk, 'message': f'{state_lbl}：{who}'}, ensure_ascii=False)
    if not mid or not re.fullmatch(r'[0-9A-Za-z]{6,24}', mid):
        return json.dumps({'ok': False, 'error': '当前没有正在播放可收藏的 QQ 音乐歌曲'}, ensure_ascii=False)
    on_flag = (act != 'unfav')
    res_raw = _call_qqmusic_api('/api/music/fav', {'mid': mid, 'on': on_flag})
    try:
        res_obj = json.loads(res_raw)
    except Exception:
        res_obj = {'ok': True}
    if isinstance(res_obj, dict) and res_obj.get('ok'):
        who = f'{singer}的《{title}》' if singer else f'《{title}》'
        res_obj.setdefault('message', f"已把{who}{'加入我喜欢' if on_flag else '从我喜欢移除'}")
        return json.dumps(res_obj, ensure_ascii=False)
    return res_raw


def register_client(client) -> None:
    try:
        _hold_meta['client'] = weakref.ref(client)
    except TypeError:
        _hold_meta['client'] = client


def _suppress_active_client_followup() -> None:
    ref = _hold_meta.get('client')
    cli = ref() if callable(ref) else ref
    if cli is not None:
        cli._suppress_followup_once = True


def _call_music_play_unified(args_: dict) -> str:
    q_arg = str(args_.get('query') or '').strip()[:120] or 'random'
    q_clean = q_arg.lower().strip(' ，。！？,.!?《》"\'“”')
    if any(k in q_clean for k in ('取消收藏这首', '从我喜欢移除', '移出我喜欢', '不喜欢这首')):
        return _call_music_fav_or_status('unfav')
    if any(k in q_clean for k in ('收藏这首', '喜欢这首', '加入我喜欢', '加到我喜欢', '把这首歌收藏', '收藏当前')):
        return _call_music_fav_or_status('fav')
    timer = _extract_inline_sleep_timer(args_)
    if q_clean in _SLEEP_STOP_WORDS:
        return _call_qqmusic_api('/api/music/sleep_session', {'action': 'stop'})
    for sp in ('关闭', '关掉', '停止', '取消', '停掉', '别放'):
        if q_clean.startswith(sp):
            tail = q_clean[len(sp):].strip()
            if tail in ('睡眠', '睡眠模式', '助眠', '助眠模式') or tail in _SLEEP_SOUND_WORDS or tail in _SLEEP_COMBO_WORDS:
                return _call_qqmusic_api('/api/music/sleep_session', {'action': 'stop'})
    if q_clean in _SLEEP_EXTEND_WORDS:
        return _call_qqmusic_api('/api/music/sleep_session', {'action': 'extend', 'minutes': timer.get('minutes', 30)})
    if q_clean in _SLEEP_START_WORDS or q_clean in _SLEEP_SOUND_WORDS or q_clean in _SLEEP_COMBO_WORDS:
        sound = 'last' if q_clean in _SLEEP_START_WORDS else q_arg
        return _call_qqmusic_api('/api/music/sleep_session', {'action': 'start', 'sound': sound, **timer})
    if timer:
        try:
            s_raw = _call_qqmusic_api('/api/music/sleep_session', {'action': 'start', 'sound': q_arg, **timer})
            s_obj = json.loads(s_raw)
            if isinstance(s_obj, dict) and s_obj.get('ok'):
                return s_raw
        except Exception:
            pass
        p_raw = _call_qqmusic_api('/api/music/play', {'query': q_arg})
        try:
            p_obj = json.loads(p_raw)
        except Exception:
            p_obj = {}
        if isinstance(p_obj, dict) and p_obj.get('ok'):
            t_raw = _call_qqmusic_api('/api/music/sleep', {**timer, 'fade': 300})
            try:
                t_obj = json.loads(t_raw)
                if isinstance(t_obj, dict) and t_obj.get('message'):
                    p_obj['sleep_message'] = t_obj['message']
                    return json.dumps(p_obj, ensure_ascii=False)
            except Exception:
                pass
        return p_raw
    return _call_qqmusic_api('/api/music/play', {'query': q_arg})


def _call_music_sleep_unified(args_: dict) -> str:
    if _opt_bool(args_.get('stop_sleep')) is True:
        return _call_qqmusic_api('/api/music/sleep_session', {'action': 'stop'})
    if _opt_bool(args_.get('extend')) is True:
        timer = _extract_inline_sleep_timer(args_)
        return _call_qqmusic_api('/api/music/sleep_session', {'action': 'extend', 'minutes': timer.get('minutes', 30)})
    return _call_qqmusic_api('/api/music/sleep', _sleep_body(args_))


async def dispatch_ecosystem_tool(name: str, args_: dict) -> str:
    """Native async dispatcher for the 11 ThinkSmart ecosystem MCP tools."""
    loop = asyncio.get_running_loop()
    if name == 'self.music.play':
        return await loop.run_in_executor(None, _call_music_play_unified, args_)
    if name == 'self.music.sleep_timer':
        return await loop.run_in_executor(None, _call_music_sleep_unified, args_)
    if name == 'self.study.focus':
        return await loop.run_in_executor(None, _call_study_focus, _focus_body(args_))
    if name == 'self.music.ambient':
        return await loop.run_in_executor(None, _call_music_ambient, args_)
    if name == 'self.home.timer':
        return await loop.run_in_executor(None, _call_home_timer, args_)
    if name == 'self.home.message':
        return await loop.run_in_executor(None, _call_home_message, args_)
    if name == 'self.home.reminder':
        return await loop.run_in_executor(None, _call_home_reminder, args_)
    if name == 'self.home.countdown':
        return await loop.run_in_executor(None, _call_home_countdown, args_)
    if name == 'self.server.status':
        return await loop.run_in_executor(None, _call_server_status, args_)
    if name == 'self.tutor.explain':
        return await loop.run_in_executor(None, _call_tutor_tool, args_)
    if name == 'self.tutor.dictation':
        cmd_d = str(args_.get('command') or '').strip().lower()
        if cmd_d in ('play', 'replay', 'next', 'prev', 'start_mistakes', 'start_words', 'start_camera', 'retry_wrong'):
            _suppress_active_client_followup()
        return await loop.run_in_executor(None, _call_tutor_dictation, args_)
    if name == 'self.study.summary':
        return await loop.run_in_executor(None, _call_study_summary, args_)
    if name != 'self.music.control':
        raise ValueError(f'不支持的工具: {name}')
    act_arg = str(args_.get('action') or '').strip().lower()[:32]
    if not act_arg:
        raise ValueError('缺少音乐控制指令 action')
    if act_arg in ('fav', 'like', '收藏'):
        return await loop.run_in_executor(None, _call_music_fav_or_status, 'fav')
    if act_arg in ('unfav', 'unlike', '取消收藏'):
        return await loop.run_in_executor(None, _call_music_fav_or_status, 'unfav')
    if act_arg in ('status', 'now_playing', 'current'):
        return await loop.run_in_executor(None, _call_music_fav_or_status, 'status')
    return await loop.run_in_executor(None, _call_qqmusic_api, '/api/music/control', {'action': act_arg})


def _install_mcp_hook(mcp_mod) -> None:
    existing = {t.get('name') for t in mcp_mod.TOOLS if isinstance(t, dict)}
    mcp_mod.TOOLS.extend(t for t in MUSIC_TOOLS if t['name'] not in existing)
    if getattr(mcp_mod, '_NATIVE_ECOSYSTEM_TOOLS', False):
        _write_status(voice_tools=True)
        _log(f'native ecosystem MCP tools active (XiaoZhi {_client_version()})')
        return
    orig_handle = mcp_mod.handle

    async def wrapped_handle(payload, *args, **kwargs):
        try:
            mine = (isinstance(payload, dict) and payload.get('method') == 'tools/call'
                    and (payload.get('params') or {}).get('name') in _MY_TOOLS
                    and payload.get('id') is not None)
        except Exception:
            mine = False
        if mine:
            params = payload.get('params') or {}
            name = params.get('name')
            args_ = params.get('arguments')
            if isinstance(args_, str):
                try:
                    args_ = json.loads(args_)
                except Exception:
                    args_ = {}
            if not isinstance(args_, dict):
                args_ = {}
            req_id = payload.get('id')
            try:
                txt = await dispatch_ecosystem_tool(name, args_)
                return {'jsonrpc': '2.0', 'id': req_id, 'result': {'content': [{'type': 'text', 'text': txt}], 'isError': False}}
            except Exception as e:
                return {'jsonrpc': '2.0', 'id': req_id, 'result': {'content': [{'type': 'text', 'text': str(e)}], 'error': str(e), 'isError': True}}
        return await orig_handle(payload, *args, **kwargs)

    mcp_mod.handle = wrapped_handle
    _write_status(voice_tools=True)
    _log(f'voice music tools installed (XiaoZhi {_client_version()})')


def notify_speaker_hold_enter(client) -> None:
    try:
        _hold_meta['client'] = weakref.ref(client)
    except TypeError:
        pass
    _hold_meta['pending'] += 1
    _speaker_held.set()
    _clear_pcm_q()


def notify_speaker_hold_settled(client) -> None:
    actually_held = not hasattr(client, 'held_volume') or getattr(client, 'held_volume', None) is not None
    if actually_held:
        _hold_meta['active'] = True
        _speaker_held.set()
    elif _hold_meta['pending'] <= 1 and not _hold_meta['active']:
        _speaker_held.clear()


def notify_speaker_hold_abort(client) -> None:
    if _hold_meta['pending'] <= 1 and not _hold_meta['active'] and getattr(client, 'held_volume', None) is None:
        _speaker_held.clear()


def notify_speaker_hold_exit() -> None:
    _hold_meta['pending'] = max(0, _hold_meta['pending'] - 1)


def notify_speaker_release(client) -> None:
    if getattr(client, 'held_volume', None) is None:
        _hold_meta['active'] = False
        if _hold_meta['pending'] == 0:
            _speaker_held.clear()


def _install_speaker_hold_hook(app_mod) -> None:
    Client = app_mod.Client
    if getattr(Client, '_NATIVE_SPEAKER_HOLD', False):
        return
    orig_hold = Client._hold_speaker
    orig_release = Client._release_speaker

    async def wrapped_hold_speaker(self, *args, **kwargs):
        notify_speaker_hold_enter(self)
        try:
            res = await orig_hold(self, *args, **kwargs)
            notify_speaker_hold_settled(self)
            return res
        except BaseException:
            notify_speaker_hold_abort(self)
            raise
        finally:
            notify_speaker_hold_exit()

    async def wrapped_release_speaker(self, *args, **kwargs):
        try:
            return await orig_release(self, *args, **kwargs)
        finally:
            notify_speaker_release(self)

    Client._hold_speaker = wrapped_hold_speaker
    Client._release_speaker = wrapped_release_speaker


def _hook_watcher():
    hooked_audio = False
    hooked_mcp = False
    hooked_app = False
    started = time.monotonic()
    warned = False
    while not (hooked_audio and hooked_mcp and hooked_app):
        if not hooked_audio:
            mod = sys.modules.get('thinksmart_client.audio')
            if mod is not None and hasattr(mod, 'Player') and hasattr(mod.Player, 'pull'):
                try:
                    _install_audio_hook(mod)
                except Exception as e:
                    _write_status(audio_hook=False, disabled=True, note=f'{type(e).__name__}: {e}')
                    _log(f'audio hook not installed: {e!r}; music uses plain playback')
                hooked_audio = True
        if not hooked_mcp:
            mcp_mod = sys.modules.get('thinksmart_client.mcp')
            if mcp_mod is not None and hasattr(mcp_mod, 'TOOLS') and hasattr(mcp_mod, 'handle'):
                try:
                    _install_mcp_hook(mcp_mod)
                except Exception as e:
                    _write_status(voice_tools=False, note=f'{type(e).__name__}: {e}')
                    _log(f'voice music tools not installed: {e!r}')
                hooked_mcp = True
        if not hooked_app:
            app_mod = sys.modules.get('thinksmart_client.app')
            if (app_mod is not None and hasattr(app_mod, 'Client')
                    and hasattr(app_mod.Client, '_hold_speaker')
                    and hasattr(app_mod.Client, '_release_speaker')):
                try:
                    _install_speaker_hold_hook(app_mod)
                except Exception as e:
                    _log(f'speaker hold hook not installed: {e!r}')
                hooked_app = True
        elapsed = time.monotonic() - started
        if elapsed > 60 and not warned:
            warned = True
            missing = [
                name for ok, name in (
                    (hooked_audio, 'thinksmart_client.audio.Player'),
                    (hooked_mcp, 'thinksmart_client.mcp.handle'),
                    (hooked_app, 'thinksmart_client.app.Client'),
                ) if not ok
            ]
            _log(f'XiaoZhi {_client_version()} internals changed? still waiting for ' + ' '.join(missing))
        time.sleep(0.2 if elapsed < 60 else 5.0)


def _is_client_argv(argv) -> bool:
    if os.environ.get('THINKSMART_FORCE_QQMUSIC_BRIDGE') == '1':
        return True
    if not argv:
        return False
    if any(x == '--selftest' or x.endswith(('bt_helper.py', 'thinksmart-update')) for x in argv):
        return False
    if any(x in ('-c', 'pytest', 'unittest', 'py_compile', 'pip') for x in argv[1:4]):
        return False
    if any(argv[i] == '-m' and argv[i + 1] == 'thinksmart_client' for i in range(1, len(argv) - 1)):
        return True
    return os.path.basename(argv[0] or '') in ('thinksmart-client', 'thinksmart_client')


_LAST_CLIENT_TRIM_MONO = 0.0


_CLIENT_MALLOC_TRIM = None


def _get_client_malloc_trim():
    global _CLIENT_MALLOC_TRIM
    if _CLIENT_MALLOC_TRIM is None:
        try:
            import ctypes
            fn = ctypes.CDLL('libc.so.6').malloc_trim
            fn.argtypes = [ctypes.c_size_t]
            fn.restype = ctypes.c_int
            _CLIENT_MALLOC_TRIM = fn
        except Exception:
            _CLIENT_MALLOC_TRIM = False
    return _CLIENT_MALLOC_TRIM if callable(_CLIENT_MALLOC_TRIM) else None


def _trim_client_heap(collect: bool = False) -> bool:
    global _LAST_CLIENT_TRIM_MONO
    now_m = time.monotonic()
    if now_m - _LAST_CLIENT_TRIM_MONO < 30.0:
        return False
    _LAST_CLIENT_TRIM_MONO = now_m
    try:
        if collect:
            import gc
            gc.collect()
        trim_fn = _get_client_malloc_trim()
        if trim_fn is not None:
            trim_fn(0)
        return True
    except Exception:
        return False


def _start():
    orig_argv = getattr(sys, 'orig_argv', None) or sys.argv
    if not _is_client_argv(orig_argv):
        return
    nb = sys.modules.get('thinksmart_client.bridge')
    if nb is not None and nb is not sys.modules.get(__name__) and getattr(nb, '_installed_native', False):
        _disabled.set()
        return
    # Diagnostics only: `kill -USR2 <thinksmart-client pid>` dumps every thread's Python stack to the
    # journal. XiaoZhi does not use SIGUSR2; nothing happens unless someone sends it.
    try:
        import faulthandler
        import signal
        faulthandler.register(signal.SIGUSR2, file=sys.stderr, all_threads=True)
    except Exception:
        pass
    _write_status()
    try:
        threading.Thread(target=_socket_reader, daemon=True, name='qqmusic-bridge-sock').start()
        threading.Thread(target=_hook_watcher, daemon=True, name='qqmusic-bridge-hook').start()
        if os.environ.get('THINKSMART_FORCE_QQMUSIC_BRIDGE') != '1':
            _tm = threading.Timer(20.0, _trim_client_heap)
            _tm.daemon = True
            _tm.name = 'qqmusic-bridge-trim'
            _tm.start()
    except Exception as e:
        _log(f'bridge not started: {e!r}')




_installed_native = False


def install_native(audio_mod, mcp_mod, app_mod) -> None:
    """Explicitly install AEC audio mixing, 11 ThinkSmart voice MCP tools, speaker-hold sync,
    and post-boot heap reclamation inside native self-owned thinksmart_client."""
    global _installed_native
    if _installed_native:
        return
    _installed_native = True
    sc = sys.modules.get('sitecustomize')
    if sc is not None and sc is not sys.modules.get(__name__) and hasattr(sc, '_disabled'):
        sc._disabled.set()
    try:
        import faulthandler
        import signal
        faulthandler.register(signal.SIGUSR2, file=sys.stderr, all_threads=True)
    except Exception:
        pass
    try:
        _install_audio_hook(audio_mod)
    except Exception as e:
        _write_status(audio_hook=False, disabled=True, note=f'{type(e).__name__}: {e}')
        _log(f'native audio hook failed: {e!r}')
    try:
        _install_mcp_hook(mcp_mod)
    except Exception as e:
        _write_status(voice_tools=False, note=f'{type(e).__name__}: {e}')
        _log(f'native mcp hook failed: {e!r}')
    try:
        _install_speaker_hold_hook(app_mod)
    except Exception as e:
        _log(f'native speaker hold hook failed: {e!r}')
    try:
        threading.Thread(target=_socket_reader, daemon=True, name='qqmusic-bridge-sock').start()
        if os.environ.get('THINKSMART_FORCE_QQMUSIC_BRIDGE') != '1':
            _tm = threading.Timer(20.0, _trim_client_heap)
            _tm.daemon = True
            _tm.name = 'qqmusic-bridge-trim'
            _tm.start()
    except Exception as e:
        _log(f'native bridge background worker failed: {e!r}')
    _write_status(note='native')


if __name__ == 'sitecustomize':
    _start()

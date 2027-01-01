"""A bounded queue for the fnOS 'all songs' view. Page I/O never holds the player lock."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import math
import random
import threading
import time

import thinksmart_fn_library as lib
import thinksmart_subsonic as ss

_NEXT = ('next', '下一首', '换一首', '下一台', '换台', '下一集')
_PREV = ('prev', '上一首', '上一台', '上一集')
_prefetch = ThreadPoolExecutor(1, 'fn-ahead')
_slot = threading.BoundedSemaphore(1)
_CHANGED = '飞牛曲库已变化，请重新打开全部歌曲'
_RETRY = '暂时读不到下一批歌曲，请检查飞牛音乐后重试'


def _account(sub):
    # Never persist session tokens, the password or a password-derived fingerprint.
    return hashlib.sha256(repr((sub.get('url'), sub.get('username'))).encode()).hexdigest()


def _source(load):
    sub = ss._extract_sub_dict(load(), source='fnmusic')
    if not ss.is_subsonic_active(sub):
        raise ValueError('请先连接飞牛音乐')
    return sub


class Window:
    """A logical cursor, not an ever-growing playlist. Only retain the next window near EOF."""
    def __init__(self, load, token, total, account, seed=None):
        self.account = account
        self.load, self.token, self.total, self.seed = load, token, total, seed
        self.count = math.ceil(total / lib.SIZE) if total else None
        self.width = 2 if seed is not None and self.count else 1
        self.groups = math.ceil(self.count / self.width) if self.count else None
        self.start, self.stride = 0, 1
        if self.width == 2:
            rng = random.Random(seed)
            self.start = rng.randrange(self.count)
            self.stride = rng.randrange(1, self.count + 1)
            while math.gcd(self.count, self.stride) != 1:
                self.stride = rng.randrange(1, self.count + 1)
        self.at = 0
        self.ahead = self.revision = None

    def current(self, engine):
        return self.intent is engine._fn_intent and self.seq == engine._play_op_seq

    def source(self):
        sub = _source(self.load)
        if lib.scope(sub) != self.token:
            raise ValueError(_CHANGED)
        return sub

    def read(self, pos, direction, exclude=()):
        sub = self.source()
        end = time.monotonic() + 5
        # A group contains one page in order, or two interleaved pages in shuffle.
        # A coprime stride visits each page once without an array of all page numbers.
        for _ in range(min(8, self.groups or 8)):
            if self.groups:
                pos %= self.groups
            elif pos < 0:
                return None
            if self.width == 1:
                nums = [pos + 1]
            else:
                nums = [1 + (self.start + k * self.stride) % self.count
                        for k in (2 * pos, 2 * pos + 1) if k < self.count]
            parts = lib.pages(sub, self.token, nums, end)
            if any(p.total is not None and self.total is not None and p.total != self.total for p in parts):
                raise ValueError(_CHANGED)
            tracks = lib.unique(t for p in parts for t in p.rows if pos == self.at or t['mid'] not in exclude)
            if tracks:
                if self.seed is not None:
                    random.Random(self.seed + pos).shuffle(tracks)
                return pos, tracks
            if not self.groups and not parts[-1].more:
                if not pos:
                    break
                pos = 0
                continue
            pos += direction
        raise ValueError('这几页没有可播放的歌曲，请检查曲库权限')

    def following(self, direction, ids):
        if direction > 0 and self.seed is not None and self.groups and self.at + 1 == self.groups:
            # Fresh order at the end of the library, without changing the current queue until EOF.
            w = Window(self.load, self.token, self.total, self.account, random.getrandbits(60))
            pos, tracks = w.read(0, 1)
            if len(tracks) > 1 and tracks[0]['mid'] == ids[-1]:
                tracks[0], tracks[1] = tracks[1], tracks[0]
            return pos, tracks, w
        pair = self.read(self.at + direction, direction, set(ids))
        return (*pair, None) if pair else None

    def prefetched(self):
        f = self.ahead
        if f and (self.revision is not lib.revision() or f.cancelled() or f.done() and f.exception()):
            self.ahead = None
        return self.ahead

    def adjacent(self, direction, ids):
        future = self.prefetched()
        if direction > 0 and future:
            stamp = self.revision
            try:
                result = future.result(timeout=5.2)
            except Exception:
                if self.ahead is future:
                    self.ahead = None
                raise
            if stamp is lib.revision():
                return result
        return self.following(direction, ids)


def save_cursor(engine, keep):
    w = getattr(engine, '_fn_window', None)
    if not keep or not w or not w.total:
        return {}
    return {'fn_cursor': {'at': w.at, 'total': w.total, 'seed': w.seed, 'account': w.account,
                          'mode': engine.play_mode, 'first': engine.queue[0]['mid'],
                          'last': engine.queue[-1]['mid']}}


def restore_cursor(engine, data, load):
    """Reattach a saved window locally. Opening the player must never scan the NAS."""
    cur = data.get('fn_cursor')
    q = engine.queue
    if not isinstance(cur, dict) or not q:
        return None
    total, at, seed = cur.get('total'), cur.get('at'), cur.get('seed')
    if type(total) is not int or not len(q) <= total < 2**31 or type(at) is not int:
        return None
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**60):
        return None
    if not all(t.get('nas_source') == 'fnmusic' and t.get('is_subsonic') and
               t.get('mid') == 'fn:' + str(t.get('subsonic_id') or '') for t in q):
        return None
    if cur.get('first') != q[0]['mid'] or cur.get('last') != q[-1]['mid']:
        return None
    try:
        sub = _source(load)
    except Exception:
        return None
    if cur.get('account') != _account(sub):
        return None
    w = Window(load, lib.scope(sub), total, cur['account'], seed)
    if not 0 <= at < w.groups or len(q) > w.width * lib.SIZE:
        return None
    w.at = at
    if cur.get('mode') == 'loop' and engine.play_mode in ('shuffle', 'single'):
        engine._mode_before_radio, engine.play_mode = engine.play_mode, 'loop'
    return w


def _reserve(engine):
    # Capture the action before it queues for a NAS worker. A later stop or voice
    # command must win even if this job has not started yet.
    seq = engine._play_op_seq
    intent = engine._fn_intent = object()
    return intent, seq


def _begin(engine, load, request, reservation=None):
    if not isinstance(request, dict):
        raise ValueError('无效的播放请求')
    n, mid = request.get('page', 1), request.get('mid')
    if type(n) is not int or not 1 <= n <= 21474837 or (mid is not None and (not isinstance(mid, str) or not mid)):
        raise ValueError('无效的歌曲页码')
    intent, seq = reservation or _reserve(engine)
    if intent is not engine._fn_intent or seq != engine._play_op_seq:
        raise ValueError('播放请求已切换')
    sub = _source(load)
    token = lib.scope(sub)
    if request.get('scope') != token:
        raise ValueError(_CHANGED)
    shuffle = request.get('shuffle') is True
    if mid is None:
        n = 1
    first, = lib.pages(sub, token, [n], time.monotonic() + 5)
    if first.total == 0:
        raise ValueError('飞牛曲库里还没有歌曲')
    win = Window(load, token, first.total, _account(sub),
                 random.getrandbits(60) if shuffle and not mid else None)
    win.intent, win.seq = intent, seq
    win.at, tracks = win.read(n - 1, 1)
    idx = next((i for i, t in enumerate(tracks) if t['mid'] == mid), -1) if mid else 0
    if idx < 0 or (mid and win.at != n - 1):
        raise ValueError(_CHANGED)
    win.source()
    return win, tracks, idx


async def play(engine, load, request, io, ctrl):
    from aiohttp import web
    loop = asyncio.get_running_loop()
    try:
        win, tracks, idx = await loop.run_in_executor(io, _begin, engine, load, request, _reserve(engine))
        if not win.current(engine):
            raise ValueError('播放请求已切换')
        result = await loop.run_in_executor(ctrl, lambda: engine.play_tracks(
            tracks, idx, force_loop=True, fn_window=win))
    except ValueError as exc:
        msg = str(exc)
        if msg not in (_CHANGED, '播放请求已切换', '请先连接飞牛音乐', '飞牛曲库里还没有歌曲', '这几页没有可播放的歌曲，请检查曲库权限'):
            msg = _RETRY
        result = {'ok': False, 'error': msg}
    except Exception:
        result = {'ok': False, 'error': _RETRY}
    return web.json_response(result)


async def control(engine, action, body, ctrl, io):
    args = [action.strip(), body.get('index')]
    if body.get('seconds') is not None or body.get('source') is not None:
        args.append(body.get('seconds'))
    if body.get('source') is not None:
        args.append(body['source'])
    pool = io if getattr(engine, '_fn_window', None) and args[0].lower() in _NEXT + _PREV else ctrl
    return await asyncio.get_running_loop().run_in_executor(pool, engine.control, *args)


def _remaining(engine, direction):
    if engine.play_mode == 'shuffle' and len(engine.queue) > 1:
        pos = engine._shuffle_order_locked()[1]
    else:
        pos = engine.index
    return len(engine.queue) - 1 - pos if direction == 1 else pos


def warm_locked(engine):
    w = getattr(engine, '_fn_window', None)
    if not w or (w.groups == 1 and w.seed is None) or w.prefetched() or engine.play_mode == 'single' or _remaining(engine, 1) > 2:
        return
    if _slot.acquire(False):
        try:
            ids = [t['mid'] for t in engine.queue]
            w.revision = lib.revision()
            w.ahead = _prefetch.submit(w.following, 1, ids)
            w.ahead.add_done_callback(lambda _: _slot.release())
        except RuntimeError:
            _slot.release()


@dataclass
class Turn:
    window: Window
    state: tuple
    page: tuple | None = None
    error: str = ''

    def valid(self, engine):
        return self.window is engine._fn_window and self.state == _state(engine)

    def install(self, engine, direction):
        pos, tracks, replacement = self.page
        engine._fn_window = replacement or self.window
        engine._fn_window.at, engine._fn_window.ahead = pos, None
        engine.queue = [dict(t) for t in tracks]
        engine.index = 0 if direction > 0 else len(tracks) - 1
        engine.queue_seq += 1
        engine._shuf = None
        return -1  # different queue, even if both indices are zero


def _state(engine):
    return engine._gen, engine.queue_seq, engine.index, engine.play_mode, engine._play_op_seq


def prepare(engine, action, gen=None, force=False):
    """Prepare at a real boundary only. A stop, seek or source change invalidates late results."""
    if not getattr(engine, '_fn_window', None) or action not in _NEXT + _PREV:
        return None
    direction = 1 if action in _NEXT else -1
    with engine._lock:
        w = engine._fn_window
        if not w or (w.groups == 1 and w.seed is None) or not engine.queue:
            return None
        if gen is not None and (gen != engine._gen or not engine.playing or engine.paused
                                or (engine.play_mode == 'single' and not force)):
            return None
        if _remaining(engine, direction):
            return None
        turn = Turn(w, _state(engine))
        ids = [t['mid'] for t in engine.queue]
    try:
        turn.page = w.adjacent(direction, ids)
        w.source()
        if turn.page is None:
            return None
    except Exception as exc:
        turn.error = _CHANGED if str(exc) == _CHANGED else _RETRY
    return turn


def pause_locked(engine, message):
    engine.paused = True
    engine.just_started = False
    engine._skipped = (time.monotonic(), '飞牛音乐', message)
    return True


def playlist_window(tracks, start_index, radio):
    """Common queue limit for all music sources."""
    norm_tracks = []
    for x in (tracks if isinstance(tracks, list) else []):
        if not isinstance(x, dict):
            continue
        d = dict(x)
        rid = str(d.get('radio_id') or '')
        cov = str(d.get('cover') or '')
        if rid in radio and (not cov or cov.startswith('/api/music/radio/emblem/')):
            d['cover'] = radio[rid]['cover']
        norm_tracks.append(d)
    return bounded(norm_tracks, start_index)


def bounded(tracks, start_index):
    if not isinstance(tracks, list) or not tracks:
        return [], 0
    try:
        idx = 0 if isinstance(start_index, bool) else int(start_index)
    except (TypeError, ValueError, OverflowError):
        idx = 0
    idx = max(0, min(idx, len(tracks) - 1))
    if len(tracks) > 200:
        start = max(0, min(idx - 100, len(tracks) - 200))
        tracks = tracks[start:start + 200]
        idx -= start
    return tracks, idx

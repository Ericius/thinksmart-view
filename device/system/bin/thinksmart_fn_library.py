"""Bounded, account-scoped paging for fnOS. No background scan or song URL cache."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
import random
import secrets
import threading
import time

import thinksmart_fnmusic as fn
import thinksmart_subsonic as ss

SIZE = 100
BATCH = 80
MAX_PAGES = 6
MAX_JOBS = 6
TTL = 45
_lock = threading.Lock()
_pool = ThreadPoolExecutor(3, 'fn-page')
_cache = OrderedDict()
_sources = OrderedDict()
_pending = {}
_epoch = object()
_previous = {}


@dataclass(frozen=True)
class Page:
    number: int
    rows: tuple
    total: int | None
    more: bool
    scope: str


class Tracks(list):
    """Keep the normal list API for voice and attach metadata to this result only."""
    def __init__(self, rows, **info):
        super().__init__(dict(t) for t in rows)
        self.info = info


def revision():
    return _epoch


def clear():
    with _lock:
        _sources.clear()
        _cache.clear()
        _previous.clear()


def refresh(sub):
    """Refresh metadata without revoking an active queue or accepting late cache fills."""
    global _epoch
    token = scope(sub)
    with _lock:
        _epoch = object()
        for key in list(_cache):
            if key[0] == token:
                del _cache[key]


def scope(sub):
    key = fn._cfg_sig(sub), sub.get('name')
    with _lock:
        if key not in _sources:
            if len(_sources) >= 4:
                _previous.pop(_sources.popitem(last=False)[1], None)
            _sources[key] = secrets.token_hex(12)
        _sources.move_to_end(key)
        return _sources[key]


def _load(sub, token, n, size, timeout):
    data = fn._api(sub, 'GET', '/track/list', params={'size': size, 'page': n}, timeout=timeout)
    raw = data.get('list') if isinstance(data, dict) else data
    if not isinstance(raw, list) or len(raw) > size:
        raise ValueError('飞牛音乐返回了异常的分页，请刷新曲库')
    total = fn._num_int(data.get('total')) if isinstance(data, dict) else 0
    if not 0 < total <= 2**31 - 1:
        total = None
    end = (n - 1) * size + len(raw)
    if total is not None and (raw and end > total or end < total and len(raw) < size):
        raise ValueError('飞牛音乐曲库已变化，请重新读取')
    more = end < total if total is not None else len(raw) == size
    if total is None and not more and (raw or n == 1):
        total = end
    seen, rows = set(), []
    for item in raw:
        if not isinstance(item, dict) or item.get('accessStatus') not in (None, 0):
            continue
        guid = str(item.get('guid') or '').strip()
        if guid in seen or not ss._SONG_ID_RE.fullmatch(guid):
            continue
        seen.add(guid)
        t = fn._format_track(item, sub.get('name') or '飞牛音乐')
        # Cache display metadata only, never the full API document.
        for k in ('title', 'artist', 'album', 'quality', 'source'):
            t[k] = t[k][:256]
        for k in ('cover', 'thumb', 'album_id'):
            if len(t.get(k, '')) > 768:
                t.pop(k, None)
        rows.append(t)
    return Page(n, tuple(rows), total, more, token)


def _fetch(sub, token, n, size, timeout, optional=False):
    key = token, n, size
    with _lock:
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < TTL:
            _cache.move_to_end(key)
            f = Future()
            f.set_result(hit[1])
            return f
        job_key = (_epoch, key)
        if job_key in _pending:
            return _pending[job_key]
        # Even rapid "换一批" requests leave room for both halves of a playback window.
        if len(_pending) >= MAX_JOBS - (2 if optional else 0):
            raise RuntimeError('曲库正在读取，请稍后重试')
        f = _pool.submit(_load, sub.copy(), token, n, size, timeout)
        _pending[job_key] = f

    def done(job):
        with _lock:
            _pending.pop(job_key, None)
            if job_key[0] is not _epoch or token not in _sources.values() or job.cancelled() or job.exception():
                return
            p = job.result()
            for k, (_, old) in list(_cache.items()):
                if k[0] == token and old.total and p.total and old.total != p.total:
                    del _cache[k]
            _cache[key] = time.monotonic(), p
            _cache.move_to_end(key)
            while len(_cache) > MAX_PAGES:
                _cache.popitem(last=False)
    f.add_done_callback(done)
    return f


def pages(sub, token, numbers, deadline, *, size=SIZE, partial=False):
    jobs = []
    for n in numbers:
        left = deadline - time.monotonic()
        if not 1 <= n <= 1 + (2**31 - 2) // size:
            raise ValueError('歌曲页码无效')
        if left <= 0:
            break
        try:
            jobs.append(_fetch(sub, token, n, size, left, optional=partial))
        except RuntimeError:
            if not partial:
                raise
    ready, _ = wait(jobs, timeout=max(0, deadline - time.monotonic()))
    if token != scope(sub):
        raise RuntimeError('飞牛音乐配置已变化，请重新打开')
    if not partial and len(ready) != len(numbers):
        raise TimeoutError('读取飞牛音乐超时，请重试')
    return [j.result() for j in jobs if j in ready and not (partial and j.exception())]


def browse(sub, page, timeout):
    token = scope(sub)
    p, = pages(sub, token, [page], time.monotonic() + timeout)
    return Tracks(p.rows, page=p.number, total=p.total, more=p.more, size=SIZE, scope=token)


def unique(tracks):
    return list({t['mid']: t for t in tracks}.values())


def _take(pool, count, old):
    # Reduce consecutive repeats. All tracks still participate when the library is small.
    fresh, repeated = [], []
    for t in pool:
        (repeated if t['mid'] in old else fresh).append(t)
    take = random.sample(fresh, min(count, len(fresh)))
    if len(take) < count:
        take.extend(random.sample(repeated, min(count - len(take), len(repeated))))
    return take


@dataclass(frozen=True)
class Recent:
    total: int
    ids: frozenset
    pages: tuple = ()
    tail_count: int = 0


def _spread(full, count, avoid):
    # Draw from a range with at most three holes, never build a page index for a library.
    skip = sorted(avoid) if full - len(avoid) >= count else []
    result = random.sample(range(1, full - len(skip) + 1), count)
    for hole in skip:
        result = [n + int(n >= hole) for n in result]
    return result


def sample(sub, timeout):
    token = scope(sub)
    end = time.monotonic() + timeout
    first, = pages(sub, token, [1], end)
    total = first.total or len(first.rows)
    with _lock:
        last = _previous.get(token)
    if not last or last.total != total:
        last = Recent(total, frozenset())
    # For a small library sample the accessible songs together. This includes short
    # final pages, and leaves the previous batch out whenever 80 fresh songs exist.
    small = total <= 3 * SIZE
    size = SIZE if small else 40
    full, tail = divmod(total, size)
    quota = 0
    if small:
        needed = list(range(2, full + bool(tail) + 1))
    else:
        # The tail gets its share of the remaining population, not a whole page's
        # share. Make up misses from full pages without contacting any more hosts.
        if tail:
            quota = sum(i < tail - last.tail_count
                        for i in random.sample(range(total - len(last.ids)), BATCH))
        needed = _spread(full, 3 - int(bool(quota)), last.pages)
        if quota:
            needed.append(full + 1)
    extra = pages(sub, token, needed, min(end, time.monotonic() + 0.48), size=size, partial=True)
    got = [p for p in extra if p.total == first.total]
    short = ()
    if small:
        got.insert(0, first)
    elif quota and got and got[-1].number == full + 1:
        short = got.pop().rows
    chosen = _take(short, quota, last.ids)
    tail_ids = {t['mid'] for t in chosen}
    pool = unique(t for p in got for t in p.rows if t['mid'] not in tail_ids)
    chosen.extend(_take(pool, BATCH - len(chosen), last.ids))
    if len(chosen) < BATCH and not small:
        ids = {t['mid'] for t in chosen}
        rest = unique(t for rows in (short, first.rows) for t in rows if t['mid'] not in ids)
        chosen.extend(_take(rest, BATCH - len(chosen), last.ids))
    if not chosen and needed and not extra:
        raise RuntimeError('暂时无法读取更多歌曲，请重试')
    random.shuffle(chosen)
    ids = frozenset(t['mid'] for t in chosen)
    recent = Recent(total, ids, tuple(p.number for p in got) if not small else (),
                    sum(t['mid'] in ids for t in short))
    with _lock:
        if token in _sources.values():
            _previous[token] = recent
    return Tracks(chosen, total=first.total)

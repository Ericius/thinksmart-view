#!/usr/bin/env python3
"""音乐页（:8091）的小文件，和「一次搜完四个来源」。2026-12-29 Claude r145

页面按来源拆成几个小文件（sources / radio_ui / library_ui / search_ui / full_player），这里按名单发出去；
/api/music/find 把 QQ音乐、网易云、本机和 NAS 的结果合成一个列表给页面的搜索用。
/api/music/search 的用法不变（Muse 和小智在用），这里只是调用它，不改它。
"""
from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import re
import stat
from pathlib import Path
from typing import Any

from thinksmart_http import accepts_gzip, etag_matches

log = logging.getLogger('thinksmart-music-ui')

WEB_DIRS = (Path('/usr/local/share/thinksmart-qqmusic'), Path(__file__).resolve().parents[2] / 'qqmusic/web')
WEB_FILES = ('sources.css', 'sources.js', 'radio_ui.js', 'library_ui.js', 'library_pages.js', 'library_pages.css', 'search_ui.js', 'account_ui.js', 'full_player.css', 'full_player.js')
_MAX_BYTES = 512 * 1024
_CACHE: dict[str, dict[str, Any]] = {}
FIND_SOURCES = ('all', 'qq', 'ne', 'local')
NE_TIMEOUT_S = 6.0        # 搜全部时最多等网易云这么久
NAS_TIMEOUT_S = 7.0


def read_web_file(name: str) -> dict[str, Any] | None:
    """One of WEB_FILES: {'raw', 'gz', 'etag', 'ctype'}; read again only when the file on disk is another one."""
    if name not in WEB_FILES:
        return None
    for folder in WEB_DIRS:
        path = folder / name
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or st.st_size > _MAX_BYTES:
                continue
            key = (str(path), st.st_ino, st.st_mtime_ns, st.st_size)
            hit = _CACHE.get(name)
            if hit is None or hit['key'] != key:
                raw = path.read_bytes()
                gz = gzip.compress(raw, compresslevel=6, mtime=0)
                hit = {'key': key, 'raw': raw, 'gz': gz, 'etag': f'"{key[1]:x}-{key[2]:x}-{key[3]:x}"',
                       'ctype': 'text/css' if name.endswith('.css') else 'application/javascript'}
                _CACHE[name] = hit
            return hit
        except OSError:
            continue
    return None


def song_key(track: dict[str, Any]) -> str:
    """The same song from two services: title and singers without spaces, case and order."""
    title = re.sub(r'\s+', '', str(track.get('title') or '')).lower()
    names = sorted(x for x in re.split(r'[/、,，&;；\s]+', str(track.get('artist') or '').lower()) if x)
    return f"{title}|{'/'.join(names)}" if title else ''


def merge_tracks(own: list[dict], *online: list[dict]) -> list[dict]:
    """Songs at home first, then the online services one by one in turn; the same song only once."""
    out: list[dict] = []
    seen: set[str] = set()

    def add(track: Any) -> None:
        if not isinstance(track, dict):
            return
        key = song_key(track)
        if key and key in seen:
            return
        if key:
            seen.add(key)
        out.append(track)

    for t in own:
        add(t)
    for i in range(max((len(x) for x in online), default=0)):
        for lst in online:
            if i < len(lst):
                add(lst[i])
    return out


def is_own(track: dict[str, Any]) -> bool:
    return bool(track.get('is_local') or track.get('is_subsonic'))


def _int(value: Any, default: int, low: int, high: int) -> int:
    try:
        return default if isinstance(value, bool) else max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def register(app: Any, *, search: Any, json_body: Any, netease: Any = None, nas_sources: Any = None) -> None:
    """search(req, body) is the handler of /api/music/search; nas_sources() → the NAS sources in use."""
    from aiohttp import web

    async def _run(fn, *args):
        return await asyncio.get_running_loop().run_in_executor(None, fn, *args)

    async def web_file(req):
        hit = await _run(read_web_file, req.match_info.get('name') or req.path.lstrip('/'))
        if hit is None:
            raise web.HTTPNotFound()
        want_gz = accepts_gzip(req.headers.get('Accept-Encoding'))
        etag = f'{hit["etag"][:-1]}-gz"' if want_gz else hit['etag']
        headers = {'Cache-Control': 'no-cache', 'ETag': etag, 'Vary': 'Accept-Encoding', 'X-Content-Type-Options': 'nosniff'}
        if etag_matches(req.headers.get('If-None-Match'), etag):
            return web.Response(status=304, headers=headers)
        if want_gz:
            headers['Content-Encoding'] = 'gzip'
        return web.Response(body=hit['gz'] if want_gz else hit['raw'], content_type=hit['ctype'], charset='utf-8', headers=headers)

    async def _ask(req, body: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        """One question to /api/music/search, as a dict; never raises for a source that does not answer."""
        try:
            resp = await asyncio.wait_for(search(req, body), timeout) if timeout else await search(req, body)
            return json.loads(resp.body)
        except asyncio.TimeoutError:
            return {'ok': False, 'tracks': [], 'error': '这边没有回应，请稍后再试'}

    async def _ask_ne(query: str, limit: int, page: int, timeout: float) -> dict[str, Any]:
        try:
            return await asyncio.wait_for(_run(netease.search_http, query, limit, page), timeout)
        except asyncio.TimeoutError:
            return {'ok': False, 'tracks': [], 'error': '网易云没有回应，请稍后再试'}
        except Exception as exc:
            log.warning('netease search: %s', type(exc).__name__)
            return {'ok': False, 'tracks': [], 'error': '网易云没有回应，请稍后再试'}

    async def find(req):
        body = await json_body(req)
        query = str(body.get('query') or '').strip()[:120]
        limit, page = _int(body.get('limit', 30), 30, 1, 60), _int(body.get('page', 1), 1, 1, 50)
        src = str(body.get('source') or 'all').strip().lower()
        src = src if src in FIND_SOURCES else 'all'
        if not query:
            return web.json_response({'ok': True, 'tracks': [], 'page': page, 'has_more': False, 'source': src})
        ask = {'query': query, 'limit': limit, 'page': page}
        ne_ready = netease is not None and src in ('all', 'ne') and await _run(netease.is_logged_in)
        if src == 'ne':
            if not ne_ready:
                return web.json_response({'ok': False, 'tracks': [], 'login': 'ne', 'error': '还没有登录网易云', 'source': src})
            res = await _ask_ne(query, limit, page, 12.0)
            return web.json_response({**res, 'source': src}, status=200 if res.get('ok') else 502)
        if src == 'qq':
            res = await _ask(req, {**ask, 'source': 'qq'})
            return web.json_response(res, status=200 if res.get('ok') else 502)
        if src == 'local':
            places = await _run(nas_sources) if nas_sources is not None else []
            answers = await asyncio.gather(*(_ask(req, {**ask, 'source': s}, NAS_TIMEOUT_S) for s in ('local', *places)))
            good = [a for a in answers if a.get('ok')]
            if not good:
                return web.json_response({'ok': False, 'tracks': [], 'error': answers[0].get('error') or '没有搜成，请稍后再试', 'source': src}, status=502)
            bad = [a.get('error') for a in answers if not a.get('ok') and a.get('error')]
            tracks = merge_tracks(good[0].get('tracks') or [], *(a.get('tracks') or [] for a in good[1:]))
            if not tracks and bad:
                return web.json_response({'ok': False, 'tracks': [], 'error': bad[0], 'source': src}, status=502)
            return web.json_response({'ok': True, 'tracks': tracks, 'page': page, 'has_more': any(a.get('has_more') for a in good), 'source': src})
        main_q = _ask(req, {**ask, 'source': 'all'})
        if ne_ready:
            res, ne = await asyncio.gather(main_q, _ask_ne(query, limit, page, NE_TIMEOUT_S))
        else:
            res, ne = await main_q, None
        found = res.get('tracks') or []
        away = list(res.get('away') or [])
        if not res.get('ok') and not away:
            away.append('QQ 音乐')
        if ne is not None and not ne.get('ok'):
            away.append('网易云')
        tracks = merge_tracks([t for t in found if is_own(t)], [t for t in found if not is_own(t)], (ne or {}).get('tracks') or [])
        if not tracks and not res.get('ok'):
            return web.json_response({'ok': False, 'tracks': [], 'error': res.get('error') or '没有搜成，请稍后再试', 'source': src}, status=502)
        more = bool(res.get('has_more')) or bool((ne or {}).get('has_more'))
        return web.json_response({'ok': True, 'tracks': tracks, 'page': page, 'has_more': more, 'source': src, **({'away': away} if away else {})})

    for name in WEB_FILES:
        app.router.add_get(f'/{name}', web_file)
    app.router.add_post('/api/music/find', find)

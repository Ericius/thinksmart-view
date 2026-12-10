"""fnOS Music (飞牛音乐 / trim.music) native HTTP API client for ThinkSmart View.

Implements `/music/api/v1` authentication (SHA-256 password login + `music-token`
session cookie + `authx` MD5 request signature), library browsing (playlists,
albums, tracks, favorites, search), synced LRC lyrics, cover art proxy, and
Range-capable lossless audio streaming.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.client
import json
import math
import random
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

_SIGN_KEY = 'NDzZTVxnRKP8Z0jXg1VAMonaG8akvh'
_API_KEY = '6D5602D4-A342-4799-A0F0-BB795E7167D0'
_API_PREFIX = '/music/api/v1'
_MAX_API_BYTES = 4 * 1024 * 1024
_MAX_COVER_BYTES = 2 * 1024 * 1024
_COVER_CACHE_MAX = 48
_COVER_CACHE_BYTES = 8 * 1024 * 1024
_NEGATIVE_COVER_TTL = 300.0
_CACHE_ENTRY_MAX = 8
_STAR_CACHE_TTL = 20.0
_PL_CACHE_TTL = 45.0
_RASTER_TYPES = frozenset({'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/avif', 'image/bmp'})
_LOSSLESS_FORMATS = frozenset({'FLAC', 'WAV', 'ALAC', 'APE', 'AIFF', 'DSF', 'DFF', 'WV'})

_SESSION_LOCK = threading.Lock()
_SESSIONS: dict[str, dict[str, object]] = {}
_LOGIN_LOCKS_GUARD = threading.Lock()
_LOGIN_LOCKS: dict[str, threading.Lock] = {}
_COVER_LOCK = threading.Lock()
_COVER_CACHE: dict[tuple[str, str], tuple[float, bytes | None, str]] = {}
_STAR_LOCK = threading.Lock()
_STAR_CACHE: dict[str, tuple[float, set[str]]] = {}
_PL_LOCK = threading.Lock()
_PL_CACHE: dict[str, tuple[float, list[dict]]] = {}


def clear_caches() -> None:
    with _SESSION_LOCK:
        _SESSIONS.clear()
    with _COVER_LOCK:
        _COVER_CACHE.clear()
    with _STAR_LOCK:
        _STAR_CACHE.clear()
    with _PL_LOCK:
        _PL_CACHE.clear()


def _login_lock_for(sig: str) -> threading.Lock:
    with _LOGIN_LOCKS_GUARD:
        lk = _LOGIN_LOCKS.get(sig)
        if lk is None:
            if len(_LOGIN_LOCKS) >= _CACHE_ENTRY_MAX * 2:
                _LOGIN_LOCKS.clear()
            lk = threading.Lock()
            _LOGIN_LOCKS[sig] = lk
        return lk


def _cap_put(cache: dict, key: str, val, max_entries: int = _CACHE_ENTRY_MAX) -> None:
    cache.pop(key, None)
    while len(cache) >= max_entries:
        cache.pop(next(iter(cache)), None)
    cache[key] = val


def _subsonic_helpers():
    import thinksmart_subsonic as ss
    return ss


def _base_url_of(raw_url: str) -> str:
    sp = urllib.parse.urlsplit(raw_url)
    host = sp.hostname or ''
    host_fmt = f'[{host}]' if ':' in host else host
    netloc = f'{host_fmt}:{sp.port}' if sp.port is not None else host_fmt
    base_path = re.sub(r'(?:/music/api/v1|/music|/trim\.music|/v)/?$', '', sp.path or '', flags=re.I).rstrip('/')
    return f'{sp.scheme}://{netloc}{base_path}'


def _cfg_sig(sub: dict) -> str:
    creds = ('fnmusic', sub.get('url'), sub.get('username'), sub.get('subsonic_password'))
    return hashlib.sha256(repr(creds).encode('utf-8')).hexdigest()


def _device_id(sig: str) -> str:
    return hashlib.md5(f'thinksmart-view:{sig}'.encode('utf-8')).hexdigest()


def _sign_request(method: str, pathname: str, params: dict | None, body_text: str) -> str:
    if method.upper() == 'GET':
        items = sorted((k, v) for k, v in (params or {}).items() if v is not None)
        data = '&'.join(f'{k}={v}' for k, v in items)
    else:
        data = body_text or ''
    nonce = str(random.randint(100000, 999999))
    ts = str(int(time.time() * 1000))
    digest = hashlib.md5(data.encode('utf-8')).hexdigest()
    raw = f'{_SIGN_KEY}_{pathname}_{nonce}_{ts}_{digest}_{_API_KEY}'
    sig = hashlib.md5(raw.encode('utf-8')).hexdigest()
    return f'nonce={nonce}&timestamp={ts}&sign={sig}'


def _open_checked(req: urllib.request.Request, timeout: float):
    ss = _subsonic_helpers()
    sp = urllib.parse.urlsplit(req.full_url)
    if not sp.hostname or not ss._is_allowed_subsonic_host(sp.hostname, resolve_dns=False):
        raise ValueError('服务器地址不允许访问（仅允许局域网或公网地址）')
    return ss._DIRECT_OPENER.open(req, timeout=timeout)


def _close_http_err(err: urllib.error.HTTPError) -> None:
    with contextlib.suppress(Exception):
        err.close()


def _raw_request(sub: dict, method: str, path: str, params: dict | None = None, body: dict | None = None, *, token: str = '', timeout: float = 6.0):
    ss = _subsonic_helpers()
    url_base = str(sub.get('url') or '').strip()
    norm_url, err = ss.validate_subsonic_url(url_base, resolve_dns=False)
    if err or not norm_url:
        raise ValueError(err or '飞牛音乐服务器地址无效')
    base_url = _base_url_of(norm_url)
    pathname = _API_PREFIX + path
    qs = urllib.parse.urlencode(
        [(k, str(v)) for k, v in (params or {}).items() if v is not None],
        quote_via=urllib.parse.quote,
    )
    full_url = f'{base_url}{pathname}' + (f'?{qs}' if qs else '')
    body_text = '' if body is None else json.dumps(body, ensure_ascii=False, separators=(',', ':'))
    headers = {
        'User-Agent': 'ThinkSmartView-FnMusic/1.0',
        'Accept': 'application/json',
        'authx': _sign_request(method, pathname, params, body_text),
    }
    if body is not None:
        headers['Content-Type'] = 'application/json'
    if token:
        headers['Cookie'] = f'music-token={token}'
    data_bytes = None if body is None else body_text.encode('utf-8')
    req = urllib.request.Request(full_url, data=data_bytes, headers=headers, method=method.upper())
    try:
        with _open_checked(req, timeout=timeout) as resp:
            raw = ss._read_bounded(resp, _MAX_API_BYTES)
    except urllib.error.HTTPError as e:
        raw_err = b''
        with contextlib.suppress(Exception):
            raw_err = e.read(4096)
        _close_http_err(e)
        if e.code == 401:
            raise PermissionError('飞牛音乐登录会话已过期') from None
        try:
            j_err = json.loads(raw_err.decode('utf-8', 'replace'))
            msg = str(j_err.get('msg') or f'HTTP {e.code}')
            if j_err.get('code') == 99999 or 'token' in msg.lower():
                raise PermissionError('飞牛音乐登录会话已过期') from None
            raise RuntimeError(ss._redact_err_text(msg) or f'飞牛音乐 HTTP {e.code}') from None
        except PermissionError:
            raise
        except RuntimeError:
            raise
        except Exception:
            raise RuntimeError(f'飞牛音乐 HTTP {e.code}') from None
    except urllib.error.URLError as e:
        raise RuntimeError(f'无法连接飞牛音乐: {ss._redact_err_text(getattr(e, "reason", e))}') from None
    except (OSError, http.client.HTTPException) as e:
        raise RuntimeError(f'飞牛音乐通信失败: {ss._redact_err_text(e)}') from None

    try:
        j = json.loads(raw.decode('utf-8'))
    except Exception:
        raise RuntimeError('飞牛音乐返回了非 JSON 响应，请检查地址是否为 fnOS 服务端口') from None
    if not isinstance(j, dict):
        raise RuntimeError('飞牛音乐响应格式异常')
    if j.get('code') == 0:
        return j.get('data')
    msg = str(j.get('msg') or f'错误码 {j.get("code")}')
    if j.get('code') == 99999 or 'token' in msg.lower():
        raise PermissionError(ss._redact_err_text(msg) or '飞牛音乐登录会话已过期')
    raise RuntimeError(ss._redact_err_text(msg) or f'飞牛音乐错误码 {j.get("code")}')


def _login(sub: dict, *, store: bool = True, timeout: float = 6.0) -> str:
    sig = _cfg_sig(sub)
    username = str(sub.get('username') or '').strip()
    password = str(sub.get('subsonic_password') or '')
    if not username or not password:
        raise ValueError('请先填写飞牛音乐账号和密码')
    pw_hash = hashlib.sha256(password.encode('utf-8')).hexdigest()
    data = _raw_request(
        sub,
        'POST',
        '/user/password-login',
        body={'username': username, 'password': pw_hash, 'deviceId': _device_id(sig)},
        token='',
        timeout=timeout,
    )
    token = str((data or {}).get('userToken') or '').strip() if isinstance(data, dict) else ''
    if not token or any(c in token for c in ('\r', '\n', ';', '\x00')):
        raise RuntimeError('飞牛音乐登录失败：未返回有效会话令牌，请检查账号密码')
    if store:
        with _SESSION_LOCK:
            _cap_put(_SESSIONS, sig, {'token': token, 'at': time.monotonic()})
    return token


def _get_token(sub: dict, *, force: bool = False, failed_token: str = '', isolate: bool = False, timeout: float = 6.0) -> str:
    if isolate:
        return _login(sub, store=False, timeout=timeout)
    sig = _cfg_sig(sub)
    if not force and not failed_token:
        with _SESSION_LOCK:
            ent = _SESSIONS.get(sig)
            if ent and (time.monotonic() - float(ent.get('at') or 0)) < 1800:
                return str(ent['token'])
    with _login_lock_for(sig):
        if not force:
            with _SESSION_LOCK:
                ent = _SESSIONS.get(sig)
                if ent and (time.monotonic() - float(ent.get('at') or 0)) < 1800:
                    cur_tok = str(ent['token'])
                    if not failed_token or cur_tok != failed_token:
                        return cur_tok
        return _login(sub, store=True, timeout=timeout)


def _api(sub: dict, method: str, path: str, params: dict | None = None, body: dict | None = None, timeout: float = 6.0):
    token = _get_token(sub, timeout=timeout)
    try:
        return _raw_request(sub, method, path, params=params, body=body, token=token, timeout=timeout)
    except PermissionError:
        token = _get_token(sub, failed_token=token, timeout=timeout)
        return _raw_request(sub, method, path, params=params, body=body, token=token, timeout=timeout)


def _cover_urls(cover_id: str) -> tuple[str, str]:
    cid = str(cover_id or '').strip()
    if not cid:
        return '', ''
    q = urllib.parse.quote(cid, safe='')
    return f'/api/music/subsonic/cover/{q}?size=500&source=fnmusic', f'/api/music/subsonic/cover/{q}?size=240&source=fnmusic'


def _num_int(val) -> int:
    if isinstance(val, bool) or val is None:
        return 0
    try:
        f = float(val)
    except (TypeError, ValueError, OverflowError):
        return 0
    return int(round(f)) if math.isfinite(f) and f >= 0 else 0


def _format_track(t: dict, server_name: str = '飞牛音乐') -> dict:
    guid = str(t.get('guid') or '').strip()
    title = str(t.get('title') or '未知歌曲').strip()
    artists_raw = t.get('artists') if isinstance(t.get('artists'), list) else []
    artist = ' / '.join(str(a.get('name') or '').strip() for a in artists_raw if isinstance(a, dict) and a.get('name')) or '未知歌手'
    album_obj = t.get('album') if isinstance(t.get('album'), dict) else {}
    album = str(album_obj.get('name') or '').strip()
    cover_id = str(album_obj.get('coverId') or t.get('coverId') or '').strip()
    cover, cover_thumb = _cover_urls(cover_id)
    dur_raw = t.get('duration')
    try:
        # fnOS Music API returns track duration in milliseconds
        dur_f = float(dur_raw) if (dur_raw is not None and not isinstance(dur_raw, bool)) else 0.0
        dur = max(0, min(86400, int(round(dur_f / 1000.0)))) if math.isfinite(dur_f) else 0
    except (TypeError, ValueError, OverflowError):
        dur = 0
    spec = t.get('audioSpec') if isinstance(t.get('audioSpec'), dict) else {}
    fmt = str(spec.get('format') or spec.get('container') or spec.get('codec') or '').upper().lstrip('.')
    bit_depth = _num_int(spec.get('bitDepth'))
    sr = _num_int(spec.get('sampleRate'))
    br = _num_int(spec.get('bitRate'))
    if br > 10000:
        br = br // 1000
    is_lossless = fmt in _LOSSLESS_FORMATS
    if bit_depth >= 24 or sr >= 88200:
        badge = f'Hi-Res {fmt}' if fmt else 'Hi-Res'
    elif is_lossless:
        badge = f'无损 {fmt}'
    elif fmt and br:
        badge = f'{fmt} {br}k'
    else:
        badge = fmt or 'NAS'
    return {
        'mid': f'fn:{guid}',
        'subsonic_id': guid,
        'media_mid': '',
        'title': title,
        'artist': artist,
        'album': album,
        'cover': cover,
        'thumb': cover_thumb or cover,
        'duration': dur,
        'vip': False,
        'source': server_name or '飞牛音乐',
        'quality': badge,
        'url': None,
        'is_local': False,
        'is_live': False,
        'is_subsonic': True,
        'nas_source': 'fnmusic',
    }


def _track_list(data, server_name: str) -> list[dict]:
    rows = data.get('list') if isinstance(data, dict) and isinstance(data.get('list'), list) else []
    out = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        if item.get('accessStatus') not in (None, 0):
            continue
        if item.get('guid'):
            out.append(_format_track(item, server_name))
    return out


def ping(sub: dict, timeout: float = 6.0) -> dict[str, object]:
    ss = _subsonic_helpers()
    deadline = time.monotonic() + max(float(timeout or 6.0), 7.5)
    try:
        t1 = max(2.0, min(5.0, deadline - time.monotonic()))
        token = _get_token(sub, isolate=True, timeout=t1)
        t2 = max(2.0, deadline - time.monotonic())
        data = _raw_request(sub, 'GET', '/track/list', params={'page': 1, 'size': 1}, token=token, timeout=t2)
        total = int(data.get('total') or 0) if isinstance(data, dict) else 0
        ver = f'fnOS Music · {total} 首' if total else 'fnOS Music'
        return {
            'ok': True,
            'server_type': '飞牛音乐',
            'server_version': ver,
            'api_version': 'v1',
            'open_subsonic': False,
        }
    except Exception as e:
        return {'ok': False, 'error': ss._redact_err_text(e) or '连接飞牛音乐失败'}


def get_playlists(sub: dict, timeout: float = 5.0, force: bool = False) -> tuple[list[dict], str | None]:
    sig = _cfg_sig(sub)
    now = time.monotonic()
    if not force:
        with _PL_LOCK:
            hit = _PL_CACHE.get(sig)
            if hit and (now - hit[0]) < _PL_CACHE_TTL:
                return [dict(x) for x in hit[1]], None

    name = str(sub.get('name') or '飞牛音乐').strip() or '飞牛音乐'
    builtin = [
        {'id': 'fnmusic:random', 'name': f'{name} · 随机漫游', 'count': None, 'cover': '', 'is_subsonic': True, 'nas_source': 'fnmusic', 'kind': 'random'},
        {'id': 'fnmusic:starred', 'name': f'{name} · 收藏红心', 'count': None, 'cover': '', 'is_subsonic': True, 'nas_source': 'fnmusic', 'kind': 'starred'},
        {'id': 'fnmusic:albums', 'name': f'{name} · 专辑列表', 'count': None, 'cover': '', 'is_subsonic': True, 'nas_source': 'fnmusic', 'kind': 'albums'},
    ]
    try:
        data = _api(sub, 'GET', '/playlist/list', timeout=timeout)
        rows = data.get('list') if isinstance(data, dict) and isinstance(data.get('list'), list) else []
        counts: dict[str, int] = {}
        guids = [str(p.get('guid') or '') for p in rows if isinstance(p, dict) and p.get('guid')]
        if guids:
            with contextlib.suppress(Exception):
                det = _api(sub, 'GET', '/playlist/batch-detail', params={'guids': ','.join(guids[:60])}, timeout=timeout)
                for p in (det.get('list') or []) if isinstance(det, dict) else []:
                    if isinstance(p, dict) and p.get('guid'):
                        counts[str(p['guid'])] = int(p.get('trackCount') or 0)
        custom = []
        for p in rows:
            if not isinstance(p, dict) or not p.get('guid'):
                continue
            pid = str(p['guid'])
            c1, _ = _cover_urls(str(p.get('coverId') or ''))
            custom.append({
                'id': f'fnmusic:pl:{pid}',
                'name': str(p.get('name') or '未命名歌单').strip(),
                'count': counts.get(pid, int(p.get('trackCount') or 0)),
                'cover': c1,
                'is_subsonic': True,
                'nas_source': 'fnmusic',
                'kind': 'playlist',
            })
        res = builtin + custom
        with _PL_LOCK:
            _cap_put(_PL_CACHE, sig, (time.monotonic(), [dict(x) for x in res]))
        return res, None
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e) or '获取飞牛音乐歌单失败'


def get_albums(sub: dict, album_type: str = 'newest', size: int = 40, offset: int = 0, timeout: float = 5.0) -> tuple[list[dict], str | None]:
    sz = max(1, min(100, int(size or 40)))
    page = max(1, int(offset or 0) // sz + 1)
    try:
        data = _api(sub, 'GET', '/album/list', params={'page': page, 'size': sz}, timeout=timeout)
        rows = data.get('list') if isinstance(data, dict) and isinstance(data.get('list'), list) else []
        out = []
        for a in rows:
            if not isinstance(a, dict) or not a.get('guid'):
                continue
            aid = str(a['guid'])
            arts = a.get('artists') if isinstance(a.get('artists'), list) else []
            art_name = ' / '.join(str(x.get('name') or '').strip() for x in arts if isinstance(x, dict) and x.get('name')) or '群星'
            c1, c2 = _cover_urls(str(a.get('coverId') or ''))
            yr = 0
            rel = str(a.get('releaseDate') or '')
            m_yr = re.match(r'^(\d{4})', rel)
            if m_yr:
                yr = int(m_yr.group(1))
            out.append({
                'id': aid,
                'pl_id': f'fnmusic:album:{aid}',
                'name': str(a.get('name') or '未知专辑').strip(),
                'artist': art_name,
                'song_count': int(a.get('trackCount') or 0),
                'year': yr if yr > 0 else None,
                'cover': c2 or c1,
                'nas_source': 'fnmusic',
            })
        if album_type == 'random':
            random.shuffle(out)
        elif album_type == 'alphabeticalByName':
            out.sort(key=lambda x: x['name'].lower())
        elif album_type == 'alphabeticalByArtist':
            out.sort(key=lambda x: x['artist'].lower())
        return out, None
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e) or '获取专辑列表失败'


def get_playlist_tracks_checked(sub: dict, pl_id: str, timeout: float = 6.0) -> tuple[list[dict], str | None]:
    ss = _subsonic_helpers()
    pid = str(pl_id or '').strip()
    for pref in ('fnmusic:', 'subsonic:'):
        if pid.startswith(pref):
            pid = pid[len(pref):]
            break
    name = str(sub.get('name') or '飞牛音乐').strip() or '飞牛音乐'
    try:
        if pid == 'starred':
            data = _api(sub, 'GET', '/favorite-track/list', params={'page': 1, 'size': 200, 'sort': 'favoriteAt,desc'}, timeout=timeout)
            tracks = _track_list(data, name)
            for tr in tracks:
                tr['starred'] = True
            return tracks, None
        if pid in ('newest', 'recent'):
            data = _api(sub, 'GET', '/track/list', params={'page': 1, 'size': 120}, timeout=timeout)
            return _track_list(data, name), None
        if pid == 'random':
            data = _api(sub, 'GET', '/track/list', params={'page': 1, 'size': 200}, timeout=timeout)
            tracks = _track_list(data, name)
            total = int(data.get('total') or 0) if isinstance(data, dict) else 0
            if total > 200:
                max_page = max(2, min(50, (total + 199) // 200))
                rand_page = random.randint(1, max_page)
                if rand_page > 1:
                    with contextlib.suppress(Exception):
                        data2 = _api(sub, 'GET', '/track/list', params={'page': rand_page, 'size': 200}, timeout=timeout)
                        sampled = _track_list(data2, name)
                        if sampled:
                            tracks = sampled
            random.shuffle(tracks)
            return tracks[:80], None
        if pid.startswith('album:'):
            aid = pid[len('album:'):]
            if not ss._SONG_ID_RE.fullmatch(aid):
                return [], '无效专辑 ID'
            data = _api(sub, 'GET', '/track/album-detail/list', params={'albumGUID': aid, 'page': 1, 'size': 500, 'sort': 'trackNo,asc'}, timeout=timeout)
            return _track_list(data, name), None
        if pid.startswith('pl:'):
            real_id = pid[len('pl:'):]
            if not ss._SONG_ID_RE.fullmatch(real_id):
                return [], '无效歌单 ID'
            data = _api(sub, 'GET', '/track/playlist-detail/list', params={'playlistGUID': real_id, 'page': 1, 'size': 500, 'sort': 'trackAddedAt,asc'}, timeout=timeout)
            return _track_list(data, name), None
        return [], '未知歌单 ID'
    except Exception as e:
        return [], ss._redact_err_text(e) or '获取歌单曲目失败'


def search_songs_checked(sub: dict, query: str, limit: int = 30, offset: int = 0, timeout: float = 5.0) -> tuple[list[dict], str | None]:
    q = str(query or '').strip()
    if not q:
        return [], None
    name = str(sub.get('name') or '飞牛音乐').strip() or '飞牛音乐'
    try:
        data = _api(sub, 'GET', '/search/track', params={'q': q}, timeout=timeout)
        tracks = _track_list(data, name)
        off = max(0, int(offset or 0))
        lim = max(1, min(100, int(limit or 30)))
        return tracks[off:off + lim], None
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e) or '搜索飞牛音乐失败'


def get_lyrics(sub: dict, song_id: str, timeout: float = 4.0) -> list[dict]:
    ss = _subsonic_helpers()
    sid = str(song_id or '').strip()
    if not sid:
        return []
    try:
        data = _api(sub, 'GET', '/lyric/list', params={'trackGUID': sid}, timeout=timeout)
    except Exception:
        return []
    rows = data.get('list') if isinstance(data, dict) and isinstance(data.get('list'), list) else []
    if not rows:
        return []
    row = next((r for r in rows if isinstance(r, dict) and r.get('isLRC') and r.get('content')), None)
    if not row:
        row = next((r for r in rows if isinstance(r, dict) and r.get('content')), None)
    if not row:
        return []
    content = re.sub(r'\n*\[awlrc:[\s\S]*$', '', str(row.get('content') or '')).rstrip()
    parsed = ss._parse_lrc_lines(content)
    if parsed:
        return parsed
    if content.strip():
        plain = [cleaned for ln in content.replace('\r\n', '\n').splitlines() if (cleaned := ss._clean_lrc_text(ln))]
        if plain:
            return [
                {'time': 0.0 if i == 0 else 99999.0, 'text': txt, 'unsynced': True}
                for i, txt in enumerate(plain[:120])
            ]
    return []


def is_starred(sub: dict, song_id: str, timeout: float = 4.0) -> bool | None:
    sid = str(song_id or '').strip()
    if not sid:
        return False
    sig = _cfg_sig(sub)
    now = time.monotonic()
    with _STAR_LOCK:
        hit = _STAR_CACHE.get(sig)
        if hit and (now - hit[0]) < _STAR_CACHE_TTL:
            return sid in hit[1]
    try:
        data = _api(sub, 'GET', '/favorite-track/list', params={'page': 1, 'size': 300, 'sort': 'favoriteAt,desc'}, timeout=timeout)
        rows = data.get('list') if isinstance(data, dict) and isinstance(data.get('list'), list) else []
        ids = {str(r.get('guid') or '') for r in rows if isinstance(r, dict) and r.get('guid')}
        with _STAR_LOCK:
            _cap_put(_STAR_CACHE, sig, (time.monotonic(), ids))
        return sid in ids
    except Exception:
        return None


def set_star(sub: dict, song_id: str, on: bool, timeout: float = 4.0) -> dict[str, object]:
    sid = str(song_id or '').strip()
    if not sid:
        return {'ok': False, 'error': '无效歌曲 ID'}
    try:
        _api(
            sub,
            'POST',
            '/favorite-track/create' if on else '/favorite-track/delete',
            body={'trackGUID': sid},
            timeout=timeout,
        )
        sig = _cfg_sig(sub)
        with _STAR_LOCK:
            ent = _STAR_CACHE.get(sig)
            if ent:
                if on:
                    ent[1].add(sid)
                else:
                    ent[1].discard(sid)
        return {'ok': True, 'liked': bool(on), 'message': '已收藏到飞牛音乐' if on else '已取消飞牛音乐收藏'}
    except Exception as e:
        return {'ok': False, 'error': _subsonic_helpers()._redact_err_text(e) or '收藏操作失败'}


def open_stream(sub: dict, song_id: str, byte_range: str = '', timeout: float = 8.0):
    ss = _subsonic_helpers()
    sid = str(song_id or '').strip()
    if not sid:
        raise ValueError('无效歌曲 ID')
    norm_url, err = ss.validate_subsonic_url(str(sub.get('url') or ''), resolve_dns=False)
    if err or not norm_url:
        raise ValueError(err or '飞牛音乐服务器地址无效')
    base_url = _base_url_of(norm_url)
    pathname = f'{_API_PREFIX}/track/stream'
    params = {'guid': sid}
    full_url = f'{base_url}{pathname}?guid={urllib.parse.quote(sid, safe="")}'

    def _do_open(tok: str):
        headers = {
            'User-Agent': 'ThinkSmartView-FnMusic/1.0',
            'Accept-Encoding': 'identity',
            'Cookie': f'music-token={tok}',
            'authx': _sign_request('GET', pathname, params, ''),
        }
        if byte_range and re.fullmatch(r'bytes=\d{1,20}-\d{0,20}', byte_range):
            headers['Range'] = byte_range
        req = urllib.request.Request(full_url, headers=headers, method='GET')
        resp = _open_checked(req, timeout=timeout)
        ctype = (resp.headers.get('Content-Type') or '').split(';', 1)[0].strip().lower()
        if resp.status not in (200, 206):
            resp.close()
            raise RuntimeError(f'飞牛音频流状态异常 ({resp.status})')
        if ctype.startswith('application/json') or ctype == 'text/json':
            raw_j = b''
            with contextlib.suppress(Exception):
                raw_j = resp.read(4096)
            resp.close()
            _raise_if_token_expired_json(raw_j)
            raise RuntimeError('飞牛音乐未返回可播放的音频流')
        return resp

    token = _get_token(sub, timeout=timeout)
    for attempt in range(2):
        try:
            return _do_open(token)
        except PermissionError:
            if attempt == 0:
                token = _get_token(sub, failed_token=token, timeout=timeout)
                continue
            raise RuntimeError('飞牛音乐登录会话已过期') from None
        except urllib.error.HTTPError as e:
            code = e.code
            _close_http_err(e)
            if code == 401 and attempt == 0:
                token = _get_token(sub, failed_token=token, timeout=timeout)
                continue
            raise RuntimeError(f'飞牛音频流 HTTP {code}') from None


def _raise_if_token_expired_json(raw_j: bytes) -> None:
    try:
        j = json.loads(raw_j.decode('utf-8', 'replace'))
    except (ValueError, UnicodeDecodeError):
        return
    if isinstance(j, dict) and (j.get('code') == 99999 or 'token' in str(j.get('msg') or '').lower()):
        raise PermissionError('飞牛音乐登录会话已过期')


def _store_cover_cache(ckey: tuple[str, str], raw: bytes | None, ctype: str) -> None:
    with _COVER_LOCK:
        if raw is None:
            while len(_COVER_CACHE) >= _COVER_CACHE_MAX:
                oldest = min(_COVER_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _COVER_CACHE.pop(oldest, None)
            _COVER_CACHE[ckey] = (time.monotonic(), None, '')
            return
        while len(_COVER_CACHE) >= _COVER_CACHE_MAX or sum(len(v[1]) for v in _COVER_CACHE.values() if v[1]) + len(raw) > _COVER_CACHE_BYTES:
            if not _COVER_CACHE:
                break
            oldest = min(_COVER_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _COVER_CACHE.pop(oldest, None)
        _COVER_CACHE[ckey] = (time.monotonic(), raw, ctype)


def fetch_cover(sub: dict, cover_id: str, timeout: float = 5.0) -> tuple[bytes, str] | None:
    ss = _subsonic_helpers()
    cid = str(cover_id or '').strip()
    if not cid:
        return None
    sig = _cfg_sig(sub)
    ckey = (sig, cid)
    now = time.monotonic()
    with _COVER_LOCK:
        hit = _COVER_CACHE.get(ckey)
        if hit is not None:
            if hit[1] is None:
                if (now - hit[0]) < _NEGATIVE_COVER_TTL:
                    return None
            elif (now - hit[0]) < 1800:
                return hit[1], hit[2]
    norm_url, err = ss.validate_subsonic_url(str(sub.get('url') or ''), resolve_dns=False)
    if err or not norm_url:
        return None
    base_url = _base_url_of(norm_url)
    pathname = f'{_API_PREFIX}/static/cover'
    params = {'coverId': cid}
    full_url = f'{base_url}{pathname}?coverId={urllib.parse.quote(cid, safe="")}'

    def _do_fetch(tok: str):
        headers = {
            'User-Agent': 'ThinkSmartView-FnMusic/1.0',
            'Cookie': f'music-token={tok}',
            'authx': _sign_request('GET', pathname, params, ''),
        }
        req = urllib.request.Request(full_url, headers=headers, method='GET')
        with _open_checked(req, timeout=timeout) as resp:
            ctype = (resp.headers.get('Content-Type') or 'image/jpeg').split(';', 1)[0].strip().lower()
            if ctype == 'image/jpg':
                ctype = 'image/jpeg'
            if ctype.startswith('application/json') or ctype == 'text/json':
                raw_j = b''
                with contextlib.suppress(Exception):
                    raw_j = resp.read(4096)
                _raise_if_token_expired_json(raw_j)
                return None, ''
            if ctype not in _RASTER_TYPES:
                return None, ''
            raw = ss._read_bounded(resp, _MAX_COVER_BYTES)
            return raw, ctype

    raw = None
    ctype = ''
    try:
        token = _get_token(sub, timeout=timeout)
        for attempt in range(2):
            try:
                raw, ctype = _do_fetch(token)
                break
            except PermissionError:
                if attempt == 0:
                    token = _get_token(sub, failed_token=token, timeout=timeout)
                    continue
                return None
            except urllib.error.HTTPError as e:
                code = e.code
                _close_http_err(e)
                if code == 401 and attempt == 0:
                    token = _get_token(sub, failed_token=token, timeout=timeout)
                    continue
                if 400 <= code < 500:
                    _store_cover_cache(ckey, None, '')
                return None
    except Exception:
        return None
    if not raw or ctype not in _RASTER_TYPES:
        _store_cover_cache(ckey, None, '')
        return None
    _store_cover_cache(ckey, raw, ctype)
    return raw, ctype

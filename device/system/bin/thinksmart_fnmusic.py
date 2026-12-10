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
_STAR_CACHE_TTL = 20.0
_PL_CACHE_TTL = 45.0
_RASTER_TYPES = frozenset({'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/avif', 'image/bmp'})
_LOSSLESS_FORMATS = frozenset({'FLAC', 'WAV', 'ALAC', 'APE', 'AIFF', 'DSF', 'DFF', 'WV'})

_SESSION_LOCK = threading.Lock()
_SESSIONS: dict[str, dict[str, object]] = {}
_COVER_LOCK = threading.Lock()
_COVER_CACHE: dict[tuple[str, str], tuple[float, bytes, str]] = {}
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


def _subsonic_helpers():
    import thinksmart_subsonic as ss
    return ss


def _origin_of(raw_url: str) -> str:
    sp = urllib.parse.urlsplit(raw_url)
    host = sp.hostname or ''
    host_fmt = f'[{host}]' if ':' in host else host
    netloc = f'{host_fmt}:{sp.port}' if sp.port is not None else host_fmt
    return f'{sp.scheme}://{netloc}'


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
    if not sp.hostname or not ss._is_allowed_subsonic_host(sp.hostname, resolve_dns=True):
        raise ValueError('服务器地址不允许访问（仅允许局域网或公网地址）')
    opener = urllib.request.build_opener(
        ss._SubsonicHTTPHandler(),
        ss._SubsonicHTTPSHandler(),
        ss._SubsonicRedirectHandler(),
        urllib.request.ProxyHandler({}),
    )
    return opener.open(req, timeout=timeout)


def _raw_request(sub: dict, method: str, path: str, params: dict | None = None, body: dict | None = None, *, token: str = '', timeout: float = 6.0):
    ss = _subsonic_helpers()
    url_base = str(sub.get('url') or '').strip()
    norm_url, err = ss.validate_subsonic_url(url_base, resolve_dns=True)
    if err or not norm_url:
        raise ValueError(err or '飞牛音乐服务器地址无效')
    origin = _origin_of(norm_url)
    pathname = _API_PREFIX + path
    qs = urllib.parse.urlencode([(k, str(v)) for k, v in (params or {}).items() if v is not None])
    full_url = f'{origin}{pathname}' + (f'?{qs}' if qs else '')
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
        if e.code == 401:
            raise PermissionError('飞牛音乐登录会话已过期') from None
        try:
            j_err = json.loads(raw_err.decode('utf-8', 'replace'))
            msg = str(j_err.get('msg') or f'HTTP {e.code}')
            if j_err.get('code') == 99999 or 'token' in msg.lower():
                raise PermissionError('飞牛音乐登录会话已过期') from None
            raise RuntimeError(msg) from None
        except PermissionError:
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
        raise PermissionError(msg)
    raise RuntimeError(msg)


def _login(sub: dict, timeout: float = 6.0) -> str:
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
    if not token:
        raise RuntimeError('飞牛音乐登录失败：未返回会话令牌，请检查账号密码')
    with _SESSION_LOCK:
        _SESSIONS[sig] = {'token': token, 'at': time.monotonic()}
    return token


def _get_token(sub: dict, *, force: bool = False, timeout: float = 6.0) -> str:
    sig = _cfg_sig(sub)
    if not force:
        with _SESSION_LOCK:
            ent = _SESSIONS.get(sig)
            if ent and (time.monotonic() - float(ent.get('at') or 0)) < 1800:
                return str(ent['token'])
    return _login(sub, timeout=timeout)


def _api(sub: dict, method: str, path: str, params: dict | None = None, body: dict | None = None, timeout: float = 6.0):
    token = _get_token(sub, timeout=timeout)
    try:
        return _raw_request(sub, method, path, params=params, body=body, token=token, timeout=timeout)
    except PermissionError:
        token = _get_token(sub, force=True, timeout=timeout)
        return _raw_request(sub, method, path, params=params, body=body, token=token, timeout=timeout)


def _cover_urls(cover_id: str) -> tuple[str, str]:
    cid = str(cover_id or '').strip()
    if not cid:
        return '', ''
    q = urllib.parse.quote(cid, safe='')
    return f'/api/music/subsonic/cover/{q}?size=500', f'/api/music/subsonic/cover/{q}?size=240'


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
        dur = max(0, int(round(float(dur_raw) / 1000.0))) if dur_raw is not None else 0
    except (TypeError, ValueError):
        dur = 0
    spec = t.get('audioSpec') if isinstance(t.get('audioSpec'), dict) else {}
    fmt = str(spec.get('format') or spec.get('container') or spec.get('codec') or '').upper().lstrip('.')
    bit_depth = int(spec.get('bitDepth') or 0) if str(spec.get('bitDepth') or '').isdigit() else 0
    sr = int(spec.get('sampleRate') or 0) if str(spec.get('sampleRate') or '').isdigit() else 0
    br = int(spec.get('bitRate') or 0) if str(spec.get('bitRate') or '').isdigit() else 0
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
        'mid': f'sub:{guid}',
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
    try:
        token = _get_token(sub, force=True, timeout=timeout)
        data = _raw_request(sub, 'GET', '/track/list', params={'page': 1, 'size': 1}, token=token, timeout=timeout)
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
        return {'ok': False, 'error': str(e)}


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
        {'id': 'subsonic:random', 'name': f'{name} · 随机漫游', 'count': None, 'cover': '', 'is_subsonic': True, 'kind': 'random'},
        {'id': 'subsonic:starred', 'name': f'{name} · 收藏红心', 'count': None, 'cover': '', 'is_subsonic': True, 'kind': 'starred'},
        {'id': 'subsonic:albums', 'name': f'{name} · 专辑列表', 'count': None, 'cover': '', 'is_subsonic': True, 'kind': 'albums'},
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
                'id': f'subsonic:pl:{pid}',
                'name': str(p.get('name') or '未命名歌单').strip(),
                'count': counts.get(pid, int(p.get('trackCount') or 0)),
                'cover': c1,
                'is_subsonic': True,
                'kind': 'playlist',
            })
        res = builtin + custom
        with _PL_LOCK:
            _PL_CACHE[sig] = (time.monotonic(), [dict(x) for x in res])
        return res, None
    except Exception as e:
        return builtin, str(e)


def get_albums(sub: dict, album_type: str = 'newest', size: int = 40, offset: int = 0, timeout: float = 5.0) -> tuple[list[dict], str | None]:
    sz = max(1, min(100, int(size or 40)))
    page = max(1, int(offset or 0) // sz + 1)
    name = str(sub.get('name') or '飞牛音乐').strip() or '飞牛音乐'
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
                'pl_id': f'subsonic:album:{aid}',
                'name': str(a.get('name') or '未知专辑').strip(),
                'artist': art_name,
                'song_count': int(a.get('trackCount') or 0),
                'year': yr if yr > 0 else None,
                'cover': c2 or c1,
            })
        if album_type == 'random':
            random.shuffle(out)
        elif album_type == 'alphabeticalByName':
            out.sort(key=lambda x: x['name'].lower())
        elif album_type == 'alphabeticalByArtist':
            out.sort(key=lambda x: x['artist'].lower())
        return out, None
    except Exception as e:
        return [], str(e)


def get_playlist_tracks_checked(sub: dict, pl_id: str, timeout: float = 6.0) -> tuple[list[dict], str | None]:
    pid = str(pl_id or '').strip()
    name = str(sub.get('name') or '飞牛音乐').strip() or '飞牛音乐'
    try:
        if pid in ('subsonic:starred', 'starred'):
            data = _api(sub, 'GET', '/favorite-track/list', params={'page': 1, 'size': 200, 'sort': 'favoriteAt,desc'}, timeout=timeout)
            tracks = _track_list(data, name)
            for tr in tracks:
                tr['starred'] = True
            return tracks, None
        if pid in ('subsonic:newest', 'newest', 'subsonic:recent', 'recent'):
            data = _api(sub, 'GET', '/track/list', params={'page': 1, 'size': 120}, timeout=timeout)
            return _track_list(data, name), None
        if pid in ('subsonic:random', 'random'):
            data = _api(sub, 'GET', '/track/list', params={'page': 1, 'size': 200}, timeout=timeout)
            tracks = _track_list(data, name)
            random.shuffle(tracks)
            return tracks[:80], None
        if pid.startswith('subsonic:album:'):
            aid = pid[len('subsonic:album:'):]
            data = _api(sub, 'GET', '/track/album-detail/list', params={'albumGUID': aid, 'page': 1, 'size': 500, 'sort': 'trackNo,asc'}, timeout=timeout)
            return _track_list(data, name), None
        if pid.startswith('subsonic:pl:'):
            real_id = pid[len('subsonic:pl:'):]
            data = _api(sub, 'GET', '/track/playlist-detail/list', params={'playlistGUID': real_id, 'page': 1, 'size': 500, 'sort': 'trackAddedAt,asc'}, timeout=timeout)
            return _track_list(data, name), None
        return [], '未知歌单 ID'
    except Exception as e:
        return [], str(e)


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
        return [], str(e)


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
    return ss._parse_lrc_lines(content)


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
            _STAR_CACHE[sig] = (time.monotonic(), ids)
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
        return {'ok': False, 'error': str(e)}


def open_stream(sub: dict, song_id: str, byte_range: str = '', timeout: float = 8.0):
    ss = _subsonic_helpers()
    sid = str(song_id or '').strip()
    if not sid:
        raise ValueError('无效歌曲 ID')
    norm_url, err = ss.validate_subsonic_url(str(sub.get('url') or ''), resolve_dns=True)
    if err or not norm_url:
        raise ValueError(err or '飞牛音乐服务器地址无效')
    origin = _origin_of(norm_url)
    pathname = f'{_API_PREFIX}/track/stream'
    params = {'guid': sid}
    full_url = f'{origin}{pathname}?guid={urllib.parse.quote(sid, safe="")}'

    def _do_open(tok: str):
        headers = {
            'User-Agent': 'ThinkSmartView-FnMusic/1.0',
            'Cookie': f'music-token={tok}',
            'authx': _sign_request('GET', pathname, params, ''),
        }
        if byte_range:
            headers['Range'] = byte_range
        req = urllib.request.Request(full_url, headers=headers, method='GET')
        return _open_checked(req, timeout=timeout)

    token = _get_token(sub, timeout=timeout)
    try:
        return _do_open(token)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            token = _get_token(sub, force=True, timeout=timeout)
            return _do_open(token)
        raise RuntimeError(f'飞牛音频流 HTTP {e.code}') from None


def fetch_cover(sub: dict, cover_id: str, timeout: float = 5.0) -> tuple[bytes, str] | None:
    ss = _subsonic_helpers()
    cid = str(cover_id or '').strip()
    if not cid:
        return None
    sig = _cfg_sig(sub)
    ckey = (sig, cid)
    with _COVER_LOCK:
        hit = _COVER_CACHE.get(ckey)
        if hit and (time.monotonic() - hit[0]) < 1800:
            return hit[1], hit[2]
    norm_url, err = ss.validate_subsonic_url(str(sub.get('url') or ''), resolve_dns=True)
    if err or not norm_url:
        return None
    origin = _origin_of(norm_url)
    pathname = f'{_API_PREFIX}/static/cover'
    params = {'coverId': cid}
    full_url = f'{origin}{pathname}?coverId={urllib.parse.quote(cid, safe="")}'

    def _do_fetch(tok: str):
        headers = {
            'User-Agent': 'ThinkSmartView-FnMusic/1.0',
            'Cookie': f'music-token={tok}',
            'authx': _sign_request('GET', pathname, params, ''),
        }
        req = urllib.request.Request(full_url, headers=headers, method='GET')
        with _open_checked(req, timeout=timeout) as resp:
            raw = ss._read_bounded(resp, _MAX_COVER_BYTES)
            ctype = (resp.headers.get('Content-Type') or 'image/jpeg').split(';', 1)[0].strip().lower()
            return raw, ctype

    try:
        token = _get_token(sub, timeout=timeout)
        try:
            raw, ctype = _do_fetch(token)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                token = _get_token(sub, force=True, timeout=timeout)
                raw, ctype = _do_fetch(token)
            else:
                return None
    except Exception:
        return None
    if not raw or ctype not in _RASTER_TYPES:
        return None
    with _COVER_LOCK:
        while len(_COVER_CACHE) >= _COVER_CACHE_MAX or sum(len(v[1]) for v in _COVER_CACHE.values()) + len(raw) > _COVER_CACHE_BYTES:
            if not _COVER_CACHE:
                break
            oldest = min(_COVER_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _COVER_CACHE.pop(oldest, None)
        _COVER_CACHE[ckey] = (time.monotonic(), raw, ctype)
    return raw, ctype

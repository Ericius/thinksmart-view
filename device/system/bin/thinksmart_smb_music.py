"""Pure-Python SMB2/3 (smbprotocol) NAS music client for ThinkSmart View.

Zero kernel CIFS dependency and zero root mount required. Connects to LAN SMB
shares (`smb://host[:port]/share[/subpath]` or `\\\\host\\share[\\subpath]`),
indexes lossless/compressed audio files, reads folder covers / embedded FLAC &
ID3v2 covers / sidecar `.lrc` lyrics, and serves HTTP Range-capable 206 streams.
"""
from __future__ import annotations

import contextlib
import hashlib
import ipaddress
import logging
import mimetypes
import os
import random
import re
import socket
import stat
import struct
import sys
import threading
import time
import urllib.parse
from pathlib import Path

_AUDIO_EXTS = frozenset({
    '.flac', '.wav', '.mp3', '.m4a', '.aac', '.ogg', '.opus',
    '.ape', '.alac', '.aiff', '.aif', '.wv', '.dsf', '.dff',
})
_LOSSLESS_EXTS = frozenset({'.flac', '.wav', '.alac', '.ape', '.aiff', '.aif', '.wv', '.dsf', '.dff'})
_COVER_NAMES = ('cover.jpg', 'cover.jpeg', 'cover.png', 'cover.webp', 'folder.jpg', 'folder.jpeg', 'folder.png', 'front.jpg', 'front.png')
_SKIP_DIRS = frozenset({'@eaDir', '#recycle', '#snapshot', '@recycle', '$RECYCLE.BIN', 'System Volume Information', '.Trash', '.Spotlight-V100', 'lost+found'})
_SKIP_DIRS_LOWER = frozenset(s.lower() for s in _SKIP_DIRS)
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
_MIME_MAP = {
    '.flac': 'audio/flac',
    '.wav': 'audio/wav',
    '.mp3': 'audio/mpeg',
    '.m4a': 'audio/mp4',
    '.alac': 'audio/mp4',
    '.aac': 'audio/aac',
    '.ogg': 'audio/ogg',
    '.opus': 'audio/opus',
    '.ape': 'audio/x-ape',
    '.aiff': 'audio/aiff',
    '.aif': 'audio/aiff',
    '.wv': 'audio/x-wavpack',
    '.dsf': 'audio/x-dsf',
    '.dff': 'audio/x-dff',
}
_INDEX_TTL = 300.0
_INDEX_CACHE_MAX = 1
_MAX_DEPTH = 6
_MAX_TRACKS = 4000
_MAX_COVER_BYTES = 2 * 1024 * 1024
_COVER_CACHE_MAX = 48
_COVER_CACHE_BYTES = 8 * 1024 * 1024
_NEGATIVE_COVER_TTL = 300.0
_POOL_IDLE_TTL = 300.0
_RASTER_TYPES = frozenset({'image/jpeg', 'image/png', 'image/webp', 'image/gif', 'image/avif', 'image/bmp'})

_INDEX_LOCK = threading.Lock()
_INDEX_CACHE: dict[str, dict] = {}
_SCAN_INFLIGHT_LOCK = threading.Lock()
_SCAN_INFLIGHT: dict[str, dict] = {}
_COVER_LOCK = threading.Lock()
_COVER_CACHE: dict[tuple[str, str], tuple[float, bytes | None, str]] = {}
_POOL_LOCK = threading.Lock()
_POOLS: dict[str, dict[str, object]] = {}
_POOL_REAP_TIMER: threading.Timer | None = None


def _close_conn_cache(smbclient_mod, cache: dict | None) -> None:
    if smbclient_mod is not None and cache and hasattr(smbclient_mod, 'reset_connection_cache'):
        with contextlib.suppress(Exception):
            smbclient_mod.reset_connection_cache(fail_on_error=False, connection_cache=cache)


def _schedule_pool_reaper_locked() -> None:
    global _POOL_REAP_TIMER
    if _POOL_REAP_TIMER is not None:
        with contextlib.suppress(Exception):
            _POOL_REAP_TIMER.cancel()
        _POOL_REAP_TIMER = None
    if _POOLS:
        t = threading.Timer(_POOL_IDLE_TTL + 5.0, _reap_idle_pools)
        t.daemon = True
        t.start()
        _POOL_REAP_TIMER = t


def _reap_idle_pools() -> None:
    now = time.monotonic()
    stale: list[dict] = []
    with _POOL_LOCK:
        for k in list(_POOLS):
            if (now - float(_POOLS[k].get('at') or 0.0)) > _POOL_IDLE_TTL:
                stale.append(_POOLS.pop(k)['cache'])
        _schedule_pool_reaper_locked()
    if stale:
        smb_mod = sys.modules.get('smbclient')
        for c in stale:
            _close_conn_cache(smb_mod, c)


def _get_pool_cache(sub: dict, smbclient_mod) -> dict:
    sig = _cfg_sig(sub)
    now = time.monotonic()
    stale: list[dict] = []
    with _POOL_LOCK:
        for k in list(_POOLS):
            if k != sig or (now - float(_POOLS[k].get('at') or 0.0)) > _POOL_IDLE_TTL:
                stale.append(_POOLS.pop(k)['cache'])
        ent = _POOLS.get(sig)
        if ent is None:
            cache: dict = {}
            _POOLS[sig] = {'at': now, 'cache': cache}
        else:
            ent['at'] = now
            cache = ent['cache']
        _schedule_pool_reaper_locked()
    for c in stale:
        _close_conn_cache(smbclient_mod, c)
    return cache


def clear_caches() -> None:
    global _POOL_REAP_TIMER
    with _INDEX_LOCK:
        _INDEX_CACHE.clear()
    with _COVER_LOCK:
        _COVER_CACHE.clear()
    with _POOL_LOCK:
        stale = [ent['cache'] for ent in _POOLS.values()]
        _POOLS.clear()
        if _POOL_REAP_TIMER is not None:
            with contextlib.suppress(Exception):
                _POOL_REAP_TIMER.cancel()
            _POOL_REAP_TIMER = None
    smb_mod = sys.modules.get('smbclient')
    if smb_mod is not None:
        for c in stale:
            _close_conn_cache(smb_mod, c)
        _close_conn_cache(smb_mod, None)


def _subsonic_helpers():
    import thinksmart_subsonic as ss
    return ss


def _import_smbclient():
    for extra in (
        str(Path(__file__).resolve().parent.parent.parent / 'vendor'),
        '/opt/thinksmart-addons/vendor',
        '/usr/lib/python3/dist-packages',
    ):
        if extra and os.path.isdir(extra) and extra not in sys.path:
            sys.path.append(extra)
    try:
        import smbclient  # type: ignore
        if hasattr(smbclient, 'ClientConfig'):
            with contextlib.suppress(Exception):
                smbclient.ClientConfig(skip_dfs=True)
        for name in ('smbprotocol', 'smbclient', 'spnego'):
            logging.getLogger(name).setLevel(logging.WARNING)
        return smbclient
    except ImportError as e:
        raise RuntimeError('未安装 smbprotocol / python3-cryptography 依赖，请在设备检查 /opt/thinksmart-addons/vendor 与系统依赖') from e


def _split_host_port(raw_host: str) -> tuple[str | None, int | None, str | None]:
    hp = str(raw_host or '').strip()
    if not hp:
        return None, None, 'SMB 地址缺少主机 IP 或域名'
    if '@' in hp:
        return None, None, '请将账号密码填在下方输入框，不要写在地址中'
    if hp.startswith('['):
        rb = hp.find(']')
        if rb <= 1:
            return None, None, 'SMB 地址格式无效'
        host = hp[1:rb].strip()
        rest = hp[rb + 1:]
        if not rest:
            return host, None, None
        if not rest.startswith(':'):
            return None, None, 'SMB 端口号无效'
        port_s = rest[1:]
    elif hp.count(':') >= 2:
        # Bare IPv6 address (e.g. from UNC \\fd00::10\music)
        try:
            ipaddress.ip_address(hp)
        except ValueError:
            return None, None, 'SMB IPv6 地址无效'
        return hp, None, None
    elif ':' in hp:
        host, port_s = hp.rsplit(':', 1)
    else:
        return hp, None, None
    if not port_s.isdigit():
        return None, None, 'SMB 端口号无效'
    port = int(port_s)
    if not (1 <= port <= 65535):
        return None, None, 'SMB 端口号超出范围'
    return host.strip(), port, None


def validate_smb_url(raw_url: object, resolve_dns: bool = True) -> tuple[str | None, str | None]:
    """Validate and normalize `smb://host[:port]/share[/subpath]` or `\\\\host\\share[\\subpath]`."""
    s = str(raw_url if raw_url is not None else '').strip()
    if not s:
        return '', None
    if len(s) > 300 or any(ord(c) < 0x20 or ord(c) == 0x7f for c in s):
        return None, 'SMB 地址长度超限或包含非法字符'
    ss = _subsonic_helpers()
    if s.startswith('\\\\') or s.startswith('//') or '://' not in s:
        body = s.lstrip('\\/').replace('\\', '/')
        segs = body.split('/')
        host_part = segs[0] if segs else ''
        host, port, h_err = _split_host_port(host_part)
        if h_err or not host:
            return None, h_err or 'SMB 地址缺少主机 IP 或域名'
        raw_parts = segs[1:]
        parts = []
        for p in raw_parts:
            if not p or p == '.':
                continue
            if p == '..' or '\\' in p or any(ord(c) < 0x20 or ord(c) == 0x7f for c in p):
                return None, 'SMB 共享路径包含非法目录跳转'
            parts.append(p)
    else:
        try:
            sp = urllib.parse.urlsplit(s)
        except ValueError:
            return None, 'SMB 地址格式无效'
        if sp.scheme.lower() != 'smb':
            return None, 'SMB 地址须以 smb:// 或 \\\\ 开头'
        if sp.username is not None or sp.password is not None:
            return None, '请将账号密码填在下方输入框，不要写在地址中'
        if sp.query or sp.fragment:
            return None, 'SMB 地址不能包含 ? 或 # 查询片段'
        host = (sp.hostname or '').strip()
        if not host:
            return None, 'SMB 地址缺少主机 IP 或域名'
        try:
            port = sp.port
        except ValueError:
            return None, 'SMB 端口号无效'
        if port is not None and not (1 <= port <= 65535):
            return None, 'SMB 端口号超出范围'
        raw_parts = [p for p in (sp.path or '').replace('\\', '/').split('/') if p]
        parts = []
        for seg in raw_parts:
            dec = urllib.parse.unquote(seg)
            if not dec or dec == '.':
                continue
            if dec == '..' or '/' in dec or '\\' in dec or any(ord(c) < 0x20 or ord(c) == 0x7f for c in dec):
                return None, 'SMB 地址包含非法路径段'
            parts.append(dec)
    if not ss._is_allowed_subsonic_host(host, resolve_dns=resolve_dns):
        return None, 'SMB 主机不允许指向本机回环或链路本地地址'
    if not parts:
        return None, 'SMB 地址必须包含共享名，例如 smb://192.168.1.10/music'
    host_fmt = f'[{host}]' if ':' in host else host
    netloc = f'{host_fmt}:{port}' if (port is not None and port != 445) else host_fmt
    norm = f'smb://{netloc}/' + '/'.join(parts)
    return norm, None


def _resolve_smb_host(host: str, port: int) -> str:
    ss = _subsonic_helpers()
    try:
        ip_obj = ipaddress.ip_address(host)
        if ss._is_forbidden_ip(ip_obj):
            raise ValueError('SMB 主机不允许指向本机回环或链路本地地址')
        return host
    except ValueError as exc:
        if 'SMB 主机' in str(exc):
            raise
    try:
        addrs = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as e:
        raise ValueError(f'无法解析 SMB 主机地址: {ss._redact_err_text(e)}') from None
    if not addrs:
        raise ValueError('无法解析 SMB 主机地址')
    for entry in addrs:
        ip_s = entry[4][0].split('%', 1)[0]
        if ss._is_forbidden_ip(ipaddress.ip_address(ip_s)):
            raise ValueError('SMB 主机解析到禁止访问的地址')
    v4 = [entry[4][0].split('%', 1)[0] for entry in addrs if entry[0] == socket.AF_INET]
    return v4[0] if v4 else addrs[0][4][0].split('%', 1)[0]


def _parse_smb_target(raw_url: str, resolve_dns: bool = True) -> tuple[str, int, str, str]:
    norm, err = validate_smb_url(raw_url, resolve_dns=resolve_dns)
    if err or not norm:
        raise ValueError(err or 'SMB 共享地址无效')
    body = norm[len('smb://'):]
    netloc, _, path_part = body.partition('/')
    host, port_opt, h_err = _split_host_port(netloc)
    if h_err or not host:
        raise ValueError(h_err or 'SMB 共享地址无效')
    port = port_opt or 445
    if resolve_dns:
        host = _resolve_smb_host(host, port)
    parts = [p for p in path_part.split('/') if p]
    if not parts:
        raise ValueError('SMB 地址缺少共享名')
    share = parts[0]
    subpath = '/'.join(parts[1:])
    return host, port, share, subpath


def _smb_path(host: str, share: str, rel: str = '') -> str:
    rel_win = rel.replace('/', '\\').strip('\\')
    return f'\\\\{host}\\{share}\\{rel_win}' if rel_win else f'\\\\{host}\\{share}'


def _cfg_sig(sub: dict) -> str:
    creds = ('smb', sub.get('url'), sub.get('username'), sub.get('subsonic_password'))
    return hashlib.sha256(repr(creds).encode('utf-8')).hexdigest()


def _smb_kwargs(sub: dict, port: int, timeout: float, *, conn_cache: dict | None = None) -> dict:
    kw: dict = {
        'port': port,
        'connection_timeout': max(2.0, min(15.0, float(timeout or 6.0))),
        'require_signing': False,
    }
    if conn_cache is not None:
        kw['connection_cache'] = conn_cache
    user = str(sub.get('username') or '').strip()
    pw = str(sub.get('subsonic_password') or '')
    if user:
        kw['username'] = user
        kw['password'] = pw
    else:
        kw['username'] = 'Guest'
        kw['password'] = ''
    return kw


def _scandir_list(smbclient_mod, path: str, kw: dict) -> list:
    it = smbclient_mod.scandir(path, **kw)
    if hasattr(it, '__enter__'):
        with it as entries:
            return list(entries)
    try:
        return list(it)
    finally:
        if hasattr(it, 'close'):
            with contextlib.suppress(Exception):
                it.close()


def _short_id(prefix: str, text: str) -> str:
    return f'{prefix}_{hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]}'


def _parse_filename(fname: str, folder_name: str) -> tuple[str, str, str]:
    stem = os.path.splitext(fname)[0].strip()
    stem = re.sub(r'^\d{1,3}[\s._-]+', '', stem).strip() or stem
    artist = '未知歌手'
    title = stem or '未知歌曲'
    if ' - ' in stem:
        left, right = stem.split(' - ', 1)
        if left.strip() and right.strip():
            artist = left.strip()
            title = right.strip()
    album = folder_name or '根目录'
    return title, artist, album


def _scan_library(sub: dict, *, force: bool = False, timeout: float = 8.0) -> dict:
    sig = _cfg_sig(sub)
    while True:
        now = time.monotonic()
        if not force:
            with _INDEX_LOCK:
                hit = _INDEX_CACHE.get(sig)
                if hit and (now - hit['at']) < _INDEX_TTL:
                    return hit
        with _SCAN_INFLIGHT_LOCK:
            inflight = _SCAN_INFLIGHT.get(sig)
            if inflight is None:
                inflight = {'ev': threading.Event(), 'res': None, 'err': None}
                _SCAN_INFLIGHT[sig] = inflight
                is_owner = True
            else:
                is_owner = False
        if not is_owner:
            inflight['ev'].wait(timeout=max(5.0, min(30.0, float(timeout or 8.0) * 3.0)))
            if inflight['res'] is not None:
                return inflight['res']
            if inflight['err'] is not None:
                raise inflight['err']
            force = False
            continue
        break

    try:
        smbclient = _import_smbclient()
        host, port, share, root_sub = _parse_smb_target(str(sub.get('url') or ''), resolve_dns=True)
        cache = _get_pool_cache(sub, smbclient)
        kw = _smb_kwargs(sub, port, timeout, conn_cache=cache)
        server_name = str(sub.get('name') or 'SMB共享').strip() or 'SMB共享'

        tracks: list[dict] = []
        by_id: dict[str, dict] = {}
        folders: dict[str, dict] = {}
        covers: dict[str, dict] = {}  # cover_id -> {'kind': 'file'|'embedded', 'rel': str, 'mime': str}
        seen_fids: set[int] = set()
        deadline = time.monotonic() + min(25.0, max(10.0, float(timeout or 8.0) * 3.0))

        def _walk(rel_dir: str, depth: int) -> None:
            if depth > _MAX_DEPTH or len(tracks) >= _MAX_TRACKS or time.monotonic() > deadline:
                return
            full_dir = _smb_path(host, share, rel_dir)
            try:
                entries = _scandir_list(smbclient, full_dir, kw)
            except Exception:
                if depth == 0:
                    raise
                return
            entries.sort(key=lambda e: e.name.lower())

            # Pass 1: locate folder cover & sidecar .lrc map
            folder_cover_rel = ''
            lrc_by_stem: dict[str, str] = {}
            subdirs: list[str] = []
            audio_files: list[tuple[str, str, int]] = []
            for ent in entries:
                nm = ent.name
                if not nm or nm.startswith('.'):
                    continue
                smb_info = getattr(ent, 'smb_info', None)
                attrs = int(getattr(smb_info, 'file_attributes', 0) or 0) if smb_info is not None else 0
                if attrs & _FILE_ATTRIBUTE_REPARSE_POINT:
                    continue
                child_rel = f'{rel_dir}/{nm}' if rel_dir else nm
                try:
                    is_dir = ent.is_dir(follow_symlinks=False)
                except Exception:
                    is_dir = False
                if is_dir:
                    if nm.lower() in _SKIP_DIRS_LOWER:
                        continue
                    fid_num = int(getattr(smb_info, 'file_id', 0) or 0) if smb_info is not None else 0
                    if fid_num:
                        if fid_num in seen_fids:
                            continue
                        seen_fids.add(fid_num)
                    subdirs.append(child_rel)
                    continue
                low = nm.lower()
                if not folder_cover_rel and low in _COVER_NAMES:
                    folder_cover_rel = child_rel
                elif low.endswith('.lrc'):
                    lrc_by_stem[os.path.splitext(low)[0]] = child_rel
                else:
                    ext = os.path.splitext(low)[1]
                    if ext in _AUDIO_EXTS:
                        if smb_info is not None and hasattr(smb_info, 'end_of_file'):
                            sz = int(smb_info.end_of_file or 0)
                        else:
                            try:
                                sz = int(ent.stat(follow_symlinks=False).st_size)
                            except Exception:
                                sz = 0
                        audio_files.append((nm, child_rel, sz))

            if audio_files:
                rel_display = rel_dir[len(root_sub):].strip('/') if root_sub and rel_dir.startswith(root_sub) else rel_dir
                folder_label = os.path.basename(rel_display) if rel_display else (os.path.basename(root_sub) or share)
                dir_id = _short_id('smbd', rel_dir or '/')
                dir_cover_id = ''
                if folder_cover_rel:
                    dir_cover_id = _short_id('smbc', folder_cover_rel)
                    ctype = (mimetypes.guess_type(folder_cover_rel)[0] or 'image/jpeg').lower()
                    if ctype == 'image/jpg':
                        ctype = 'image/jpeg'
                    covers[dir_cover_id] = {'kind': 'file', 'rel': folder_cover_rel, 'mime': ctype}
                f_entry = folders.setdefault(dir_id, {
                    'id': dir_id,
                    'name': folder_label,
                    'rel': rel_display or '/',
                    'cover_id': dir_cover_id,
                    'tracks': [],
                })
                for nm, child_rel, sz in audio_files:
                    if len(tracks) >= _MAX_TRACKS:
                        break
                    ext = os.path.splitext(nm.lower())[1]
                    fmt = ext.lstrip('.').upper()
                    is_ll = ext in _LOSSLESS_EXTS
                    tid = _short_id('smb', child_rel)
                    title, artist, album = _parse_filename(nm, folder_label)
                    cid = dir_cover_id
                    if not cid and ext in ('.flac', '.mp3'):
                        cid = _short_id('smbe', child_rel)
                        covers[cid] = {'kind': 'embedded', 'rel': child_rel, 'ext': ext}
                    q_cid = urllib.parse.quote(cid, safe='') if cid else ''
                    c1 = f'/api/music/subsonic/cover/{q_cid}?size=500&source=smb' if q_cid else ''
                    c2 = f'/api/music/subsonic/cover/{q_cid}?size=240&source=smb' if q_cid else ''
                    lrc_rel = lrc_by_stem.get(os.path.splitext(nm.lower())[0], '')
                    item = {
                        'mid': f'smb:{tid}',
                        'subsonic_id': tid,
                        'media_mid': '',
                        'title': title,
                        'artist': artist,
                        'album': album,
                        'cover': c1,
                        'thumb': c2 or c1,
                        'duration': 0,
                        'vip': False,
                        'source': server_name or 'SMB共享',
                        'quality': f'无损 {fmt}' if is_ll else (fmt or 'SMB'),
                        'url': None,
                        'is_local': False,
                        'is_live': False,
                        'is_subsonic': True,
                        'nas_source': 'smb',
                        '_suffix': ext.lstrip('.'),
                        '_rel': child_rel,
                        '_size': sz,
                        '_lrc': lrc_rel,
                    }
                    tracks.append(item)
                    by_id[tid] = item
                    f_entry['tracks'].append(item)

            for sd in subdirs:
                if len(tracks) >= _MAX_TRACKS or time.monotonic() > deadline:
                    break
                _walk(sd, depth + 1)

        _walk(root_sub, 0)

        # Disambiguate duplicate leaf folder names (e.g. ArtistA/CD1 & ArtistB/CD1 -> ArtistA · CD1)
        name_counts: dict[str, int] = {}
        for f_ent in folders.values():
            nm = f_ent['name']
            name_counts[nm] = name_counts.get(nm, 0) + 1
        for f_ent in folders.values():
            if name_counts.get(f_ent['name'], 0) > 1 and '/' in f_ent['rel']:
                parent = os.path.basename(os.path.dirname(f_ent['rel']))
                if parent:
                    f_ent['name'] = f"{parent} · {f_ent['name']}"

        idx = {
            'at': time.monotonic(),
            'host': host,
            'port': port,
            'share': share,
            'tracks': tracks,
            'by_id': by_id,
            'folders': folders,
            'covers': covers,
        }
        with _INDEX_LOCK:
            while sig not in _INDEX_CACHE and len(_INDEX_CACHE) >= _INDEX_CACHE_MAX:
                oldest_sig = min(_INDEX_CACHE.items(), key=lambda kv: kv[1].get('at', 0.0))[0]
                _INDEX_CACHE.pop(oldest_sig, None)
            _INDEX_CACHE[sig] = idx
        inflight['res'] = idx
        return idx
    except Exception as e:
        inflight['err'] = e
        raise
    finally:
        with _SCAN_INFLIGHT_LOCK:
            if _SCAN_INFLIGHT.get(sig) is inflight:
                _SCAN_INFLIGHT.pop(sig, None)
            inflight['ev'].set()


def _public_track(t: dict) -> dict:
    return {k: v for k, v in t.items() if not k.startswith('_')}


def ping(sub: dict, timeout: float = 6.0) -> dict[str, object]:
    smbclient = None
    tmp_cache: dict = {}
    try:
        smbclient = _import_smbclient()
        host, port, share, root_sub = _parse_smb_target(str(sub.get('url') or ''), resolve_dns=True)
        kw = _smb_kwargs(sub, port, timeout, conn_cache=tmp_cache)
        root_p = _smb_path(host, share, root_sub)
        st = smbclient.stat(root_p, **kw)
        if not stat.S_ISDIR(st.st_mode):
            return {'ok': False, 'error': 'SMB 目标路径不是文件夹'}
        top = [e for e in _scandir_list(smbclient, root_p, kw) if e.name and not e.name.startswith('.') and e.name.lower() not in _SKIP_DIRS_LOWER]
        return {
            'ok': True,
            'server_type': 'SMB 共享',
            'server_version': f'已连通 · 根目录 {len(top)} 项',
            'api_version': 'SMB2/3',
            'open_subsonic': False,
        }
    except Exception as e:
        return {'ok': False, 'error': f'SMB 连接失败: {_subsonic_helpers()._redact_err_text(e)}'}
    finally:
        _close_conn_cache(smbclient, tmp_cache)


def get_playlists(sub: dict, timeout: float = 6.0, force: bool = False) -> tuple[list[dict], str | None]:
    name = str(sub.get('name') or 'SMB共享').strip() or 'SMB共享'
    try:
        idx = _scan_library(sub, force=force, timeout=timeout)
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e)
    out = [
        {'id': 'smb:random', 'name': f'{name} · 随机漫游', 'count': len(idx['tracks']), 'cover': '', 'is_subsonic': True, 'nas_source': 'smb', 'kind': 'random'},
        {'id': 'smb:albums', 'name': f'{name} · 文件夹列表', 'count': len(idx['folders']), 'cover': '', 'is_subsonic': True, 'nas_source': 'smb', 'kind': 'albums'},
    ]
    for fid, f in sorted(idx['folders'].items(), key=lambda kv: kv[1]['name'].lower()):
        cid = f.get('cover_id') or ''
        q_cid = urllib.parse.quote(cid, safe='') if cid else ''
        out.append({
            'id': f'smb:pl:{fid}',
            'name': f['name'],
            'count': len(f['tracks']),
            'cover': f'/api/music/subsonic/cover/{q_cid}?size=500&source=smb' if q_cid else '',
            'is_subsonic': True,
            'nas_source': 'smb',
            'kind': 'playlist',
        })
    return out, None


def get_albums(sub: dict, album_type: str = 'newest', size: int = 40, offset: int = 0, timeout: float = 6.0) -> tuple[list[dict], str | None]:
    name = str(sub.get('name') or 'SMB共享').strip() or 'SMB共享'
    try:
        idx = _scan_library(sub, timeout=timeout)
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e)
    albums = []
    for fid, f in idx['folders'].items():
        cid = f.get('cover_id') or ''
        q_cid = urllib.parse.quote(cid, safe='') if cid else ''
        first_art = f['tracks'][0]['artist'] if f['tracks'] else '文件夹'
        albums.append({
            'id': fid,
            'pl_id': f'smb:album:{fid}',
            'name': f['name'],
            'artist': first_art,
            'song_count': len(f['tracks']),
            'year': None,
            'cover': (f'/api/music/subsonic/cover/{q_cid}?size=240&source=smb' if q_cid else ''),
            'nas_source': 'smb',
        })
    if album_type == 'random':
        random.shuffle(albums)
    elif album_type == 'alphabeticalByArtist':
        albums.sort(key=lambda x: x['artist'].lower())
    else:
        albums.sort(key=lambda x: x['name'].lower())
    off = max(0, int(offset or 0))
    sz = max(1, min(100, int(size or 40)))
    return albums[off:off + sz], None


def get_playlist_tracks_checked(sub: dict, pl_id: str, timeout: float = 6.0) -> tuple[list[dict], str | None]:
    pid = str(pl_id or '').strip()
    for pref in ('smb:', 'subsonic:'):
        if pid.startswith(pref):
            pid = pid[len(pref):]
            break
    try:
        idx = _scan_library(sub, timeout=timeout)
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e)
    if pid in ('newest', 'starred'):
        return [_public_track(t) for t in idx['tracks'][:300]], None
    if pid == 'random':
        pool = list(idx['tracks'])
        random.shuffle(pool)
        return [_public_track(t) for t in pool[:100]], None
    if pid.startswith('pl:'):
        fid = pid[len('pl:'):]
        f = idx['folders'].get(fid)
        return ([_public_track(t) for t in f['tracks']], None) if f else ([], '未找到该文件夹')
    if pid.startswith('album:'):
        fid = pid[len('album:'):]
        f = idx['folders'].get(fid)
        return ([_public_track(t) for t in f['tracks']], None) if f else ([], '未找到该文件夹')
    return [], '未知歌单 ID'


def search_songs_checked(sub: dict, query: str, limit: int = 30, offset: int = 0, timeout: float = 6.0) -> tuple[list[dict], str | None]:
    q = str(query or '').strip().lower()
    if not q:
        return [], None
    try:
        idx = _scan_library(sub, timeout=timeout)
    except Exception as e:
        return [], _subsonic_helpers()._redact_err_text(e)
    hits = [
        _public_track(t)
        for t in idx['tracks']
        if q in t['title'].lower() or q in t['artist'].lower() or q in t['album'].lower()
    ]
    off = max(0, int(offset or 0))
    lim = max(1, min(100, int(limit or 30)))
    return hits[off:off + lim], None


def get_lyrics(sub: dict, song_id: str, timeout: float = 4.0) -> list[dict]:
    ss = _subsonic_helpers()
    try:
        idx = _scan_library(sub, timeout=timeout)
        trk = idx['by_id'].get(str(song_id or '').strip())
        if not trk or not trk.get('_lrc'):
            return []
        smbclient = _import_smbclient()
        cache = _get_pool_cache(sub, smbclient)
        kw = _smb_kwargs(sub, idx['port'], timeout, conn_cache=cache)
        with smbclient.open_file(_smb_path(idx['host'], idx['share'], trk['_lrc']), mode='rb', share_access='rwd', **kw) as f:
            raw = f.read(256 * 1024)
        for enc in ('utf-8-sig', 'gb18030', 'utf-16'):
            try:
                return ss._parse_lrc_lines(raw.decode(enc))
            except Exception:
                continue
    except Exception:
        pass
    return []


def _parse_flac_picture_block(block: bytes) -> tuple[bytes, str] | None:
    if len(block) <= 32:
        return None
    try:
        mime_len = struct.unpack('>I', block[4:8])[0]
        if mime_len > 256 or 8 + mime_len + 4 > len(block):
            return None
        mime = block[8:8 + mime_len].decode('ascii', 'ignore').lower()
        if mime == 'image/jpg':
            mime = 'image/jpeg'
        p = 8 + mime_len
        desc_len = struct.unpack('>I', block[p:p + 4])[0]
        p += 4 + desc_len + 16
        if p + 4 > len(block):
            return None
        data_len = struct.unpack('>I', block[p:p + 4])[0]
        p += 4
        if data_len <= 0 or p + data_len > len(block):
            return None
        img = block[p:p + data_len]
        if img and mime in _RASTER_TYPES:
            return img, mime
    except Exception:
        pass
    return None


def _extract_flac_picture(head: bytes) -> tuple[bytes, str] | None:
    if len(head) < 8 or head[:4] != b'fLaC':
        return None
    pos = 4
    while pos + 4 <= len(head):
        hdr = head[pos]
        is_last = bool(hdr & 0x80)
        btype = hdr & 0x7F
        blen = int.from_bytes(head[pos + 1:pos + 4], 'big')
        pos += 4
        if pos + blen > len(head):
            break
        if btype == 6:
            got = _parse_flac_picture_block(head[pos:pos + blen])
            if got:
                return got
        pos += blen
        if is_last:
            break
    return None


def _read_flac_picture_stream(fobj) -> tuple[bytes, str] | None:
    if fobj.read(4) != b'fLaC':
        return None
    for _ in range(64):
        hdr = fobj.read(4)
        if len(hdr) < 4:
            return None
        is_last = bool(hdr[0] & 0x80)
        btype = hdr[0] & 0x7F
        blen = int.from_bytes(hdr[1:4], 'big')
        if btype == 6 and 32 < blen <= _MAX_COVER_BYTES + 4096:
            block = fobj.read(blen)
            if len(block) < blen:
                return None
            got = _parse_flac_picture_block(block)
            if got:
                return got
        elif blen > 0:
            fobj.seek(blen, os.SEEK_CUR)
        if is_last:
            return None
    return None


def _extract_id3_picture(head: bytes) -> tuple[bytes, str] | None:
    if len(head) < 10 or head[:3] != b'ID3':
        return None
    ver = head[3]
    if ver not in (3, 4):
        return None
    flags = head[5]
    tag_size = ((head[6] & 0x7F) << 21) | ((head[7] & 0x7F) << 14) | ((head[8] & 0x7F) << 7) | (head[9] & 0x7F)
    tag = head[10:min(len(head), 10 + tag_size)]
    if ver == 3 and (flags & 0x80):
        tag = tag.replace(b'\xff\x00', b'\xff')
    pos = 0
    if flags & 0x40:
        if len(tag) < 4:
            return None
        if ver == 4:
            ext_sz = ((tag[0] & 0x7F) << 21) | ((tag[1] & 0x7F) << 14) | ((tag[2] & 0x7F) << 7) | (tag[3] & 0x7F)
            pos = max(4, ext_sz)
        else:
            ext_sz = struct.unpack('>I', tag[0:4])[0]
            pos = 4 + ext_sz
    while pos + 10 <= len(tag):
        fid = tag[pos:pos + 4]
        if fid == b'\x00\x00\x00\x00':
            break
        if ver == 4:
            fsize = ((tag[pos + 4] & 0x7F) << 21) | ((tag[pos + 5] & 0x7F) << 14) | ((tag[pos + 6] & 0x7F) << 7) | (tag[pos + 7] & 0x7F)
        else:
            fsize = struct.unpack('>I', tag[pos + 4:pos + 8])[0]
        frame_flags = struct.unpack('>H', tag[pos + 8:pos + 10])[0]
        pos += 10
        if fsize <= 0 or pos + fsize > len(tag):
            break
        if fid == b'APIC' and fsize > 12:
            body = tag[pos:pos + fsize]
            if ver == 4:
                if frame_flags & 0x0C:
                    pos += fsize
                    continue
                if frame_flags & 0x01:
                    if len(body) <= 4:
                        pos += fsize
                        continue
                    body = body[4:]
                if (flags & 0x80) or (frame_flags & 0x02):
                    body = body.replace(b'\xff\x00', b'\xff')
            if len(body) < 6:
                pos += fsize
                continue
            enc = body[0]
            nul = body.find(b'\x00', 1)
            if nul >= 1 and nul + 2 <= len(body):
                mime = body[1:nul].decode('ascii', 'ignore').lower() or 'image/jpeg'
                if mime == 'image/jpg':
                    mime = 'image/jpeg'
                p = nul + 2  # skip pic type
                desc_end = -1
                if enc in (1, 2):
                    for q in range(p, len(body) - 1, 2):
                        if body[q:q + 2] == b'\x00\x00':
                            desc_end = q + 2
                            break
                else:
                    d_end = body.find(b'\x00', p)
                    if d_end >= 0:
                        desc_end = d_end + 1
                if desc_end >= 0:
                    img = body[desc_end:]
                    if img and mime in _RASTER_TYPES:
                        return img, mime
        pos += fsize
    return None


def _read_id3_picture_stream(fobj) -> tuple[bytes, str] | None:
    hdr = fobj.read(10)
    if len(hdr) < 10 or hdr[:3] != b'ID3':
        return None
    tag_size = ((hdr[6] & 0x7F) << 21) | ((hdr[7] & 0x7F) << 14) | ((hdr[8] & 0x7F) << 7) | (hdr[9] & 0x7F)
    want = min(max(0, tag_size), _MAX_COVER_BYTES + 65536)
    if want <= 10:
        return None
    return _extract_id3_picture(hdr + fobj.read(want))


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
    try:
        idx = _scan_library(sub, timeout=timeout)
        meta = idx['covers'].get(cid)
        if not meta:
            _store_cover_cache(ckey, None, '')
            return None
        smbclient = _import_smbclient()
        cache = _get_pool_cache(sub, smbclient)
        kw = _smb_kwargs(sub, idx['port'], timeout, conn_cache=cache)
        fp = _smb_path(idx['host'], idx['share'], meta['rel'])
        if meta['kind'] == 'file':
            with smbclient.open_file(fp, mode='rb', share_access='rwd', **kw) as f:
                raw = f.read(_MAX_COVER_BYTES + 1)
            if len(raw) > _MAX_COVER_BYTES:
                _store_cover_cache(ckey, None, '')
                return None
            ctype = meta.get('mime') or 'image/jpeg'
        else:
            ext = meta.get('ext', '')
            with smbclient.open_file(fp, mode='rb', share_access='rwd', **kw) as f:
                extracted = _read_flac_picture_stream(f) if ext == '.flac' else _read_id3_picture_stream(f)
            if not extracted:
                _store_cover_cache(ckey, None, '')
                return None
            raw, ctype = extracted
        ctype = (ctype or 'image/jpeg').split(';', 1)[0].strip().lower()
        if ctype == 'image/jpg':
            ctype = 'image/jpeg'
        if not raw or ctype not in _RASTER_TYPES:
            _store_cover_cache(ckey, None, '')
            return None
        _store_cover_cache(ckey, raw, ctype)
        return raw, ctype
    except Exception:
        return None


class _SmbStreamResponse:
    """File-like HTTP stream adapter compatible with thinksmart-qqmusic `_nas_stream`."""

    def __init__(self, fobj, total_size: int, status: int, start: int, end: int, content_type: str):
        self._f = fobj
        self.status = status
        if status == 416:
            self._remaining = 0
            self.headers: dict[str, str] = {
                'Accept-Ranges': 'bytes',
                'Content-Range': f'bytes */{max(0, total_size)}',
                'Content-Length': '0',
            }
            self.close()
        else:
            is_partial = status == 206
            self._remaining = max(0, end - start + 1) if total_size > 0 else 0
            self.headers = {
                'Content-Type': content_type,
                'Accept-Ranges': 'bytes',
                'Content-Length': str(self._remaining),
            }
            if is_partial and total_size > 0:
                self.headers['Content-Range'] = f'bytes {start}-{end}/{total_size}'

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def read(self, n: int = 65536) -> bytes:
        if self._remaining <= 0 or self._f is None:
            return b''
        try:
            chunk = self._f.read(min(int(n or 65536), self._remaining))
        except OSError:
            raise
        except Exception as e:
            raise OSError(f'SMB 流读取失败: {_subsonic_helpers()._redact_err_text(e)}') from None
        if not chunk:
            self._remaining = 0
            return b''
        self._remaining -= len(chunk)
        return chunk

    def read1(self, n: int = 65536) -> bytes:
        return self.read(n)

    def close(self) -> None:
        if self._f is not None:
            try:
                self._f.close()
            except Exception:
                pass
            self._f = None


def _parse_byte_range(byte_range: str, total: int) -> tuple[int, int, int]:
    if not byte_range or total <= 0:
        return 200, 0, max(0, total - 1)
    m = re.match(r'^\s*bytes=(\d*)-(\d*)\s*$', byte_range)
    if not m:
        return 200, 0, max(0, total - 1)
    s_str, e_str = m.group(1), m.group(2)
    if s_str and e_str:
        start, end = int(s_str), min(int(e_str), total - 1)
    elif s_str:
        start, end = int(s_str), total - 1
    elif e_str:
        suffix = int(e_str)
        if suffix <= 0:
            return 416, 0, -1
        start, end = max(0, total - suffix), total - 1
    else:
        return 200, 0, total - 1
    if start > end or start >= total:
        return 416, 0, -1
    return 206, start, end


def cache_track_duration(sub: dict, song_id: str, duration_sec: int) -> None:
    if duration_sec <= 0:
        return
    sig = _cfg_sig(sub)
    sid = str(song_id or '').strip()
    with _INDEX_LOCK:
        idx = _INDEX_CACHE.get(sig)
        if idx and sid in idx['by_id']:
            idx['by_id'][sid]['duration'] = int(duration_sec)


def open_stream(sub: dict, song_id: str, byte_range: str = '', timeout: float = 8.0) -> _SmbStreamResponse:
    idx = _scan_library(sub, timeout=timeout)
    trk = idx['by_id'].get(str(song_id or '').strip())
    if not trk:
        raise ValueError('SMB 曲目不存在或已更新，请刷新曲库')
    smbclient = _import_smbclient()
    cache = _get_pool_cache(sub, smbclient)
    kw = _smb_kwargs(sub, idx['port'], timeout, conn_cache=cache)
    fp = _smb_path(idx['host'], idx['share'], trk['_rel'])
    try:
        fobj = smbclient.open_file(fp, mode='rb', share_access='rwd', **kw)
    except (OSError, ValueError):
        raise
    except Exception as e:
        raise OSError(f'SMB 打开音频失败: {_subsonic_helpers()._redact_err_text(e)}') from None
    try:
        fobj.seek(0, os.SEEK_END)
        total = int(fobj.tell() or trk.get('_size') or 0)
        fobj.seek(0, os.SEEK_SET)
        status, start, end = _parse_byte_range(byte_range, total)
        if status == 416:
            return _SmbStreamResponse(fobj, total, 416, 0, -1, 'application/octet-stream')
        if start > 0:
            fobj.seek(start, os.SEEK_SET)
        ext = '.' + str(trk.get('_suffix') or '').lower()
        ctype = _MIME_MAP.get(ext, 'application/octet-stream')
        return _SmbStreamResponse(fobj, total, status, start, end, ctype)
    except Exception:
        with contextlib.suppress(Exception):
            fobj.close()
        raise

"""Shared Digital Photo Frame storage, WebP transcoding, album CRUD, and NAS (WebDAV/SMB) sync engine.

Imported by both thinksmart-home (:8095) and thinksmart-admin (:8097) — zero extra daemon or RAM.
All data lives under `/var/lib/thinksmart-home/photos/` (owned by ubuntu:ubuntu, mode 0700).
"""
from __future__ import annotations

import base64
from collections import OrderedDict
import contextlib
import fcntl
import hashlib
import io
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import ssl
import stat
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
from pathlib import Path
from typing import Any, Callable

try:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 60_000_000
except Exception:  # pragma: no cover - Pillow is installed in /opt/thinksmart-addons/venv
    Image = None
    ImageOps = None

LOG = logging.getLogger('thinksmart_photos')

DEFAULT_HOME_STATE = Path(os.environ.get('THINKSMART_HOME_STATE', '/var/lib/thinksmart-home'))
MAX_PHOTOS = int(os.environ.get('THINKSMART_PHOTOS_MAX_COUNT', '1000'))
MAX_TOTAL_BYTES = int(os.environ.get('THINKSMART_PHOTOS_MAX_BYTES', str(500 * 1024 * 1024)))
MAX_RAW_UPLOAD_BYTES = int(os.environ.get('THINKSMART_PHOTOS_MAX_UPLOAD_BYTES', str(50 * 1024 * 1024)))
MAX_NON_JPEG_PIXELS = int(os.environ.get('THINKSMART_PHOTOS_MAX_NON_JPEG_PIXELS', '25000000'))
DISPLAY_MAX_LONG = int(os.environ.get('THINKSMART_PHOTOS_MAX_LONG', '1280'))
DISPLAY_MAX_SHORT = int(os.environ.get('THINKSMART_PHOTOS_MAX_SHORT', '800'))
DISPLAY_MAX_EDGE = DISPLAY_MAX_LONG
DISPLAY_TARGET_BYTES = int(os.environ.get('THINKSMART_PHOTOS_TARGET_BYTES', str(160 * 1024)))
THUMB_MAX_EDGE = 320

VALID_FIT_MODES = ('collage', 'blur', 'cover')
VALID_ORDERS = ('shuffle', 'newest', 'oldest')
VALID_NAS_PROTOCOLS = ('webdav', 'smb')
VALID_NAS_MODES = ('stream', 'cache')
MAX_STREAM_PHOTOS = int(os.environ.get('THINKSMART_PHOTOS_MAX_STREAM', '2000'))
RAM_DISPLAY_WINDOW = max(5, min(20, int(os.environ.get('THINKSMART_PHOTOS_RAM_WINDOW', '12'))))
RAM_THUMB_WINDOW = max(16, min(96, int(os.environ.get('THINKSMART_PHOTOS_RAM_THUMB_WINDOW', '48'))))
PREFETCH_BATCH_SIZE = 6
HEADER_PROBE_BYTES = 131072
META_PROBE_MAX_BATCH = 60
VALID_IMAGE_EXTS = frozenset({'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.gif', '.tif', '.tiff'})
PHOTO_ID_RE = re.compile(r'^[a-f0-9]{12}$')
ALBUM_ID_RE = re.compile(r'^[a-z0-9_-]{1,32}$')

DEFAULT_SETTINGS: dict[str, Any] = {
    'interval': 15,
    'order': 'shuffle',
    'fit_mode': 'collage',
    'active_album': '',
    'show_clock': True,
    'show_weather': True,
    'show_caption': True,
    'ken_burns': True,
}

DEFAULT_NAS: dict[str, Any] = {
    'enabled': False,
    'protocol': 'webdav',
    'mode': 'stream',
    'host': '',
    'share': '',
    'path': '/',
    'username': '',
    'password': '',
    'album': 'nas',
    'auto_sync_hours': 0,
    'prune_missing': False,
    'max_sync': 500,
    'tls_insecure': False,
    'last_sync_at': 0,
    'last_sync_ok': None,
    'last_sync_msg': '',
    'last_sync_added': 0,
}

DEFAULT_ALBUMS: list[dict[str, Any]] = [
    {'id': 'default', 'name': '家庭相册', 'builtin': True, 'created_at': 0},
]

_SYNC_LOCK = threading.Lock()
_SYNC_STATE: dict[str, Any] = {
    'running': False,
    'phase': 'idle',
    'scanned': 0,
    'added': 0,
    'skipped': 0,
    'pruned': 0,
    'failed': 0,
    'total': 0,
    'message': '',
    'started_at': 0,
    'finished_at': 0,
    'ok': None,
}

# ---- In-Memory Rolling Window Cache (0 eMMC wear, ~1.5 MB RAM for 8 display + 48 thumbs) ----
_RAM_LOCK = threading.Lock()
_TRANSCODE_SEM = threading.Semaphore(1)
_RAM_DISPLAY: OrderedDict[str, dict[str, Any]] = OrderedDict()
_RAM_THUMB: OrderedDict[str, dict[str, Any]] = OrderedDict()
_RAM_META: dict[str, dict[str, Any]] = {}
_META_DISK_MTIME: dict[str, tuple[int, int, int]] = {}
_META_WRITE_GEN: int = 0
_RAM_INDEX_SIG: dict[str, tuple[int, int, int]] = {}
_SCAN_TRUNCATED = threading.local()
_INFLIGHT: dict[tuple[str, str], threading.Event] = {}

_PREFETCH_COND = threading.Condition()
_PREFETCH_BATCH: list[tuple[str, Path | None]] = []
_PREFETCH_THREAD: threading.Thread | None = None

_FG_FETCH_LOCK = threading.Lock()
_FG_FETCH_COUNT = 0

_META_PROBE_COND = threading.Condition()
_META_PROBE_BATCH: list[tuple[str, Path | None]] = []
_META_PROBE_THREAD: threading.Thread | None = None
_META_PROBE_FAILED: dict[str, float] = {}
_BG_NAS_BACKOFF_LOCK = threading.Lock()
_BG_NAS_BACKOFF_UNTIL: float = 0.0

_SMB_POOL_LOCK = threading.Lock()
_SMB_IO_LOCK = threading.Lock()
_SMB_POOL_SIG: tuple[str, int, str, str, str] | None = None
_SMB_POOL_CACHE: dict[str, Any] = {}
_SMB_POOL_LAST_AT: float = 0.0
_SMB_POOL_REAPER: threading.Timer | None = None
_SMB_POOL_IDLE_SEC = 45.0


def _clear_smb_pool_locked_io() -> None:
    """Clear pooled SMB session cache; caller MUST already hold _SMB_IO_LOCK."""
    global _SMB_POOL_SIG, _SMB_POOL_CACHE, _SMB_POOL_REAPER
    old_cache = None
    with _SMB_POOL_LOCK:
        if _SMB_POOL_REAPER is not None:
            _SMB_POOL_REAPER.cancel()
            _SMB_POOL_REAPER = None
        if _SMB_POOL_CACHE:
            old_cache = _SMB_POOL_CACHE
            _SMB_POOL_CACHE = {}
        _SMB_POOL_SIG = None
    if old_cache:
        with contextlib.suppress(Exception):
            smb = sys.modules.get('smbclient')
            if smb is not None and hasattr(smb, 'reset_connection_cache'):
                smb.reset_connection_cache(fail_on_error=False, connection_cache=old_cache)


def _clear_smb_pool() -> None:
    with _SMB_IO_LOCK:
        _clear_smb_pool_locked_io()


def _clear_smb_pool_nonblocking() -> None:
    """Invalidate pooled SMB credentials immediately without blocking HTTP callers behind a stalled read."""
    global _SMB_POOL_SIG
    if _SMB_IO_LOCK.acquire(blocking=False):
        try:
            _clear_smb_pool_locked_io()
        finally:
            _SMB_IO_LOCK.release()
    else:
        with _SMB_POOL_LOCK:
            _SMB_POOL_SIG = None


def _reset_bg_nas_backoff() -> None:
    global _BG_NAS_BACKOFF_UNTIL
    with _BG_NAS_BACKOFF_LOCK:
        _BG_NAS_BACKOFF_UNTIL = 0.0


def _trip_bg_nas_backoff(exc: BaseException) -> float:
    """Pause background NAS workers after host/auth errors to prevent lock starvation and NAS account lockout."""
    global _BG_NAS_BACKOFF_UNTIL
    sec = 0.0
    if isinstance(exc, PhotoError):
        if exc.status in (401, 403):
            sec = 120.0
        elif exc.status in (502, 504):
            sec = 30.0
    elif isinstance(exc, (TimeoutError, socket.timeout, ConnectionRefusedError, OSError)):
        sec = 30.0
    if sec > 0:
        until = time.monotonic() + sec
        with _BG_NAS_BACKOFF_LOCK:
            if until > _BG_NAS_BACKOFF_UNTIL:
                _BG_NAS_BACKOFF_UNTIL = until
    return sec


def _bg_nas_backoff_active() -> bool:
    with _BG_NAS_BACKOFF_LOCK:
        return time.monotonic() < _BG_NAS_BACKOFF_UNTIL


def _schedule_smb_reaper_locked() -> None:
    global _SMB_POOL_REAPER
    if _SMB_POOL_REAPER is not None:
        return
    t = threading.Timer(_SMB_POOL_IDLE_SEC + 3.0, _reap_smb_pool)
    t.daemon = True
    t.start()
    _SMB_POOL_REAPER = t


def _reap_smb_pool() -> None:
    global _SMB_POOL_REAPER, _SMB_POOL_SIG, _SMB_POOL_CACHE
    if not _SMB_IO_LOCK.acquire(blocking=False):
        with _SMB_POOL_LOCK:
            _SMB_POOL_REAPER = None
            if _SMB_POOL_CACHE:
                _schedule_smb_reaper_locked()
        return
    drop_cache = None
    try:
        with _SMB_POOL_LOCK:
            _SMB_POOL_REAPER = None
            if _SMB_POOL_CACHE:
                if (time.monotonic() - _SMB_POOL_LAST_AT) >= _SMB_POOL_IDLE_SEC:
                    drop_cache = _SMB_POOL_CACHE
                    _SMB_POOL_CACHE = {}
                    _SMB_POOL_SIG = None
                else:
                    _schedule_smb_reaper_locked()
        if drop_cache:
            with contextlib.suppress(Exception):
                smb = sys.modules.get('smbclient')
                if smb is not None and hasattr(smb, 'reset_connection_cache'):
                    smb.reset_connection_cache(fail_on_error=False, connection_cache=drop_cache)
    finally:
        _SMB_IO_LOCK.release()


def _evict_ram_ids(ids: set[str] | list[str]) -> None:
    with _RAM_LOCK:
        for pid in ids:
            _RAM_DISPLAY.pop(pid, None)
            _RAM_THUMB.pop(pid, None)
            _RAM_META.pop(pid, None)


def _sync_meta_cache_from_disk(root: Path) -> None:
    """Lazily load shared remote photo dimensions/orientations (meta_cache.json) across Home & Admin."""
    mp = root / 'meta_cache.json'
    key = str(root)
    try:
        if mp.is_symlink():
            return
        st = mp.stat()
        sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return
    with _RAM_LOCK:
        if _META_DISK_MTIME.get(key) == sig:
            return
        gen_before = _META_WRITE_GEN
    try:
        raw = json.loads(mp.read_text(encoding='utf-8'))
    except Exception:
        return
    if not isinstance(raw, dict):
        return
    with _RAM_LOCK:
        if _META_WRITE_GEN != gen_before:
            # Another thread persisted fresher metadata while we were reading disk; skip stale rewind.
            return
        disk_keys: set[str] = set()
        for pid, m in raw.items():
            if PHOTO_ID_RE.fullmatch(str(pid)) and isinstance(m, dict):
                disk_keys.add(pid)
                _RAM_META[pid] = {
                    'w': int(m.get('w') or 0),
                    'h': int(m.get('h') or 0),
                    'orientation': str(m.get('orientation') or 'unknown'),
                    'bg_color': str(m.get('bg_color') or '#12151f'),
                    'taken_at': str(m.get('taken_at') or ''),
                }
        for old_pid in list(_RAM_META.keys()):
            if old_pid not in disk_keys:
                _RAM_META.pop(old_pid, None)
        _META_DISK_MTIME[key] = sig


def _sync_ram_cache_with_index(root: Path) -> None:
    """Evict stale cross-process RAM entries whenever index.json changes (e.g., Admin delete/edit)."""
    idx_p = root / 'index.json'
    key = str(root)
    try:
        if idx_p.is_symlink():
            return
        st = idx_p.stat()
        sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return
    with _RAM_LOCK:
        if _RAM_INDEX_SIG.get(key) == sig:
            return
    data = _read_index_unlocked(root)
    remote_by_id = {p['id']: p for p in data['photos'] if p.get('remote_ref')}
    with _RAM_LOCK:
        for cache_map in (_RAM_DISPLAY, _RAM_THUMB):
            for pid in list(cache_map.keys()):
                if pid not in remote_by_id:
                    cache_map.pop(pid, None)
        for pid in list(_RAM_META.keys()):
            rec = remote_by_id.get(pid)
            if rec is None:
                _RAM_META.pop(pid, None)
            elif rec.get('taken_at_cleared'):
                _RAM_META[pid]['taken_at'] = ''
        _RAM_INDEX_SIG[key] = sig


def _persist_meta_entry(root: Path, pid: str, meta: dict[str, Any], *, preserve_larger_dims: bool = False) -> None:
    """Persist lightweight learned metadata for NAS stream photos without bumping index.json rev."""
    global _META_WRITE_GEN
    mp = root / 'meta_cache.json'
    lp = root / '.meta.lock'
    try:
        _ensure_dirs(root)
        fd = os.open(lp, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            cur: dict[str, Any] = {}
            if mp.is_file() and not mp.is_symlink():
                with contextlib.suppress(Exception):
                    loaded = json.loads(mp.read_text(encoding='utf-8'))
                    if isinstance(loaded, dict):
                        cur = loaded
            save_meta = dict(meta)
            prev = cur.get(pid)
            if isinstance(prev, dict):
                if preserve_larger_dims and prev.get('orientation') == save_meta.get('orientation'):
                    pw, ph_v = int(prev.get('w') or 0), int(prev.get('h') or 0)
                    if max(pw, ph_v) > max(int(save_meta.get('w') or 0), int(save_meta.get('h') or 0)):
                        save_meta['w'] = pw
                        save_meta['h'] = ph_v
                if save_meta.get('bg_color') in ('', '#12151f') and prev.get('bg_color') not in ('', '#12151f', None):
                    save_meta['bg_color'] = str(prev['bg_color'])
                if not save_meta.get('taken_at') and prev.get('taken_at'):
                    save_meta['taken_at'] = str(prev['taken_at'])
            if prev == save_meta:
                with _RAM_LOCK:
                    _META_WRITE_GEN += 1
                    _RAM_META[pid] = dict(save_meta)
                return
            cur[pid] = save_meta
            if len(cur) > MAX_STREAM_PHOTOS + 200:
                # Trim oldest entries
                for k in list(cur.keys())[:200]:
                    cur.pop(k, None)
            _atomic_write_bytes(mp, json.dumps(cur, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), fsync=False)
            st = mp.stat()
            with _RAM_LOCK:
                _META_WRITE_GEN += 1
                for k, v in cur.items():
                    if PHOTO_ID_RE.fullmatch(str(k)) and isinstance(v, dict):
                        _RAM_META[k] = {
                            'w': int(v.get('w') or 0),
                            'h': int(v.get('h') or 0),
                            'orientation': str(v.get('orientation') or 'unknown'),
                            'bg_color': str(v.get('bg_color') or '#12151f'),
                            'taken_at': str(v.get('taken_at') or ''),
                        }
                _META_DISK_MTIME[str(root)] = (st.st_ino, st.st_mtime_ns, st.st_size)
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    except Exception:
        pass


def _prune_meta_cache(root: Path, drop_ids: set[str]) -> None:
    global _META_WRITE_GEN
    if not drop_ids:
        return
    mp = root / 'meta_cache.json'
    lp = root / '.meta.lock'
    if not mp.is_file():
        return
    try:
        fd = os.open(lp, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            loaded = json.loads(mp.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                changed = False
                for pid in drop_ids:
                    if pid in loaded:
                        loaded.pop(pid, None)
                        changed = True
                if changed:
                    _atomic_write_bytes(mp, json.dumps(loaded, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), fsync=False)
                    with _RAM_LOCK:
                        _META_WRITE_GEN += 1
                        for pid in drop_ids:
                            _RAM_META.pop(pid, None)
                        _META_DISK_MTIME.pop(str(root), None)
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    except Exception:
        pass


def _clear_meta_taken_at(root: Path, pids: set[str]) -> None:
    global _META_WRITE_GEN
    if not pids:
        return
    with _RAM_LOCK:
        for pid in pids:
            if pid in _RAM_META:
                _RAM_META[pid]['taken_at'] = ''
    mp = root / 'meta_cache.json'
    lp = root / '.meta.lock'
    if not mp.is_file() or mp.is_symlink():
        return
    try:
        fd = os.open(lp, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            loaded = json.loads(mp.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                changed = False
                for pid in pids:
                    ent = loaded.get(pid)
                    if isinstance(ent, dict) and ent.get('taken_at'):
                        ent['taken_at'] = ''
                        changed = True
                if changed:
                    _atomic_write_bytes(mp, json.dumps(loaded, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), fsync=False)
                    with _RAM_LOCK:
                        _META_WRITE_GEN += 1
                        _META_DISK_MTIME.pop(str(root), None)
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    except Exception:
        pass


def clear_ram_cache() -> None:
    global _META_WRITE_GEN
    with _RAM_LOCK:
        _META_WRITE_GEN += 1
        _RAM_DISPLAY.clear()
        _RAM_THUMB.clear()
        _RAM_META.clear()
        _META_DISK_MTIME.clear()
        _RAM_INDEX_SIG.clear()
    with _META_PROBE_COND:
        _META_PROBE_BATCH.clear()
        _META_PROBE_FAILED.clear()
    _reset_bg_nas_backoff()


def ram_cache_stats() -> dict[str, int]:
    with _RAM_LOCK:
        disp_bytes = sum(len(v['bytes']) for v in _RAM_DISPLAY.values())
        thumb_bytes = sum(len(v['bytes']) for v in _RAM_THUMB.values())
        return {
            'display_count': len(_RAM_DISPLAY),
            'display_window': RAM_DISPLAY_WINDOW,
            'display_bytes': disp_bytes,
            'thumb_count': len(_RAM_THUMB),
            'thumb_window': RAM_THUMB_WINDOW,
            'thumb_bytes': thumb_bytes,
        }


def _extract_date_from_name(name: str) -> str:
    s = str(name or '')
    m = re.search(r'(?<!\d)((?:19|20)\d{2})[-_.]?([01]\d)[-_.]?([0-3]\d)(?!\d)', s)
    if not m:
        return ''
    y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if 1970 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
        return f'{y:04d}-{mo:02d}-{da:02d}'
    return ''


def _public_photo_dict(p: dict[str, Any], *, slim: bool = False) -> dict[str, Any]:
    pid = p['id']
    is_remote = bool(p.get('remote_ref'))
    with _RAM_LOCK:
        rm = _RAM_META.get(pid) if is_remote else None
        in_ram = pid in _RAM_DISPLAY
    w = int((rm or {}).get('w') or p.get('w') or 0)
    h = int((rm or {}).get('h') or p.get('h') or 0)
    ori = str((rm or {}).get('orientation') or p.get('orientation') or 'unknown')
    bg = str((rm or {}).get('bg_color') or p.get('bg_color') or '#12151f')
    taken = '' if p.get('taken_at_cleared') else str(p.get('taken_at') or (rm or {}).get('taken_at') or '')
    size_bytes = 0 if is_remote else int(p.get('size_bytes') or 0)
    if slim:
        return {
            'id': pid,
            'album': p['album'],
            'caption': p['caption'],
            'taken_at': taken,
            'w': w,
            'h': h,
            'orientation': ori,
            'bg_color': bg,
            'favorite': p['favorite'],
            'name': p['name'],
            'size_bytes': size_bytes,
            'remote': is_remote,
            'cached': (not is_remote) or in_ram,
        }
    return {
        'id': pid,
        'album': p['album'],
        'name': p['name'],
        'caption': p['caption'],
        'taken_at': taken,
        'uploaded_at': p['uploaded_at'],
        'w': w,
        'h': h,
        'orientation': ori,
        'bg_color': bg,
        'favorite': p['favorite'],
        'hidden': p['hidden'],
        'source': p['source'],
        'size_bytes': size_bytes,
        'remote': is_remote,
    }


class PhotoError(ValueError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def photos_root(home_state: Path | None = None) -> Path:
    base = Path(home_state) if home_state is not None else Path(os.environ.get('THINKSMART_HOME_STATE', str(DEFAULT_HOME_STATE)))
    return base / 'photos'


def _ensure_dirs(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(root, 0o700)
    for sub in ('display', 'thumb', 'import'):
        p = root / sub
        p.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.chmod(p, 0o700)


@contextlib.contextmanager
def _index_lock(root: Path):
    _ensure_dirs(root)
    lp = root / '.index.lock'
    fd = os.open(lp, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _normalize_settings(raw: object) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_SETTINGS)
    try:
        iv = int(src.get('interval', out['interval']))
    except (TypeError, ValueError):
        iv = out['interval']
    out['interval'] = max(5, min(300, iv))
    ord_v = str(src.get('order') or out['order']).strip().lower()
    out['order'] = ord_v if ord_v in VALID_ORDERS else DEFAULT_SETTINGS['order']
    fm = str(src.get('fit_mode') or out['fit_mode']).strip().lower()
    out['fit_mode'] = fm if fm in VALID_FIT_MODES else DEFAULT_SETTINGS['fit_mode']
    aa = str(src.get('active_album') or '').strip()[:32]
    out['active_album'] = aa
    for bk in ('show_clock', 'show_weather', 'show_caption', 'ken_burns'):
        if bk in src:
            out[bk] = bool(src[bk])
    return out


def _normalize_nas(raw: object) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULT_NAS)
    out['enabled'] = bool(src.get('enabled', False))
    proto = str(src.get('protocol') or 'webdav').strip().lower()
    out['protocol'] = proto if proto in VALID_NAS_PROTOCOLS else 'webdav'
    mode = str(src.get('mode') or 'stream').strip().lower()
    out['mode'] = mode if mode in VALID_NAS_MODES else 'stream'
    out['host'] = str(src.get('host') or '').strip()[:240]
    out['share'] = str(src.get('share') or '').strip().strip('/\\')[:120]
    raw_p = str(src.get('path') or '/').strip().replace('\\', '/')
    if not raw_p.startswith('/'):
        raw_p = '/' + raw_p
    out['path'] = re.sub(r'/+', '/', raw_p)[:240] or '/'
    out['username'] = str(src.get('username') or '').strip()[:80]
    out['password'] = str(src.get('password') or '')[:160]
    alb = str(src.get('album') or 'nas').strip().lower()[:32]
    out['album'] = alb if ALBUM_ID_RE.fullmatch(alb) else 'nas'
    try:
        hrs = int(src.get('auto_sync_hours', 0))
    except (TypeError, ValueError):
        hrs = 0
    out['auto_sync_hours'] = hrs if hrs in (0, 1, 6, 12, 24) else 0
    out['prune_missing'] = bool(src.get('prune_missing', False))
    try:
        ms = int(src.get('max_sync', 500))
    except (TypeError, ValueError):
        ms = 500
    out['max_sync'] = max(10, min(MAX_STREAM_PHOTOS, ms))
    out['tls_insecure'] = bool(src.get('tls_insecure', False))
    try:
        out['last_sync_at'] = max(0, int(src.get('last_sync_at') or 0))
    except (TypeError, ValueError):
        out['last_sync_at'] = 0
    out['last_sync_ok'] = src.get('last_sync_ok') if isinstance(src.get('last_sync_ok'), bool) else None
    out['last_sync_msg'] = str(src.get('last_sync_msg') or '')[:200]
    try:
        out['last_sync_added'] = max(0, int(src.get('last_sync_added') or 0))
    except (TypeError, ValueError):
        out['last_sync_added'] = 0
    return out


def _redact_nas(nas: dict[str, Any]) -> dict[str, Any]:
    out = dict(nas)
    out['has_password'] = bool(out.get('password'))
    out['password'] = ''
    return out


def _normalize_index(raw: object) -> dict[str, Any]:
    src = raw if isinstance(raw, dict) else {}
    albums_in = src.get('albums') if isinstance(src.get('albums'), list) else []
    albums: list[dict[str, Any]] = []
    seen_a: set[str] = set()
    for a in albums_in:
        if not isinstance(a, dict):
            continue
        aid = str(a.get('id') or '').strip().lower()
        name = str(a.get('name') or '').strip()[:24]
        if not aid or not ALBUM_ID_RE.fullmatch(aid) or aid in seen_a or not name:
            continue
        seen_a.add(aid)
        albums.append({
            'id': aid,
            'name': name,
            'builtin': bool(a.get('builtin', aid == 'default')),
            'created_at': int(a.get('created_at') or 0),
        })
    if 'default' not in seen_a:
        albums.insert(0, dict(DEFAULT_ALBUMS[0]))
        seen_a.add('default')

    photos_in = src.get('photos') if isinstance(src.get('photos'), list) else []
    photos: list[dict[str, Any]] = []
    seen_p: set[str] = set()
    for p in photos_in:
        if not isinstance(p, dict):
            continue
        pid = str(p.get('id') or '').strip().lower()
        if not PHOTO_ID_RE.fullmatch(pid) or pid in seen_p:
            continue
        seen_p.add(pid)
        alb = str(p.get('album') or 'default').strip().lower()
        if alb not in seen_a:
            alb = 'default'
        remote_ref = str(p.get('remote_ref') or '').strip()[:512]
        remote_proto = str(p.get('remote_proto') or '').strip().lower()
        if remote_proto not in VALID_NAS_PROTOCOLS:
            remote_proto = ''
        w = max(0 if remote_ref else 1, int(p.get('w') or (0 if remote_ref else 1)))
        h = max(0 if remote_ref else 1, int(p.get('h') or (0 if remote_ref else 1)))
        ori = str(p.get('orientation') or '').strip().lower()
        if ori not in ('landscape', 'portrait', 'square', 'unknown'):
            if w > 0 and h > 0:
                ori = 'landscape' if w > h * 1.06 else ('portrait' if h > w * 1.06 else 'square')
            else:
                ori = 'unknown'
        bg = str(p.get('bg_color') or '#12151f').strip()
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', bg):
            bg = '#12151f'
        photos.append({
            'id': pid,
            'album': alb,
            'name': str(p.get('name') or '')[:80],
            'caption': str(p.get('caption') or '').strip()[:80],
            'taken_at': str(p.get('taken_at') or '').strip()[:16],
            'taken_at_cleared': bool(p.get('taken_at_cleared', False)),
            'uploaded_at': int(p.get('uploaded_at') or 0),
            'w': w,
            'h': h,
            'orientation': ori,
            'bg_color': bg.lower(),
            'favorite': bool(p.get('favorite', False)),
            'hidden': bool(p.get('hidden', False)),
            'source': str(p.get('source') or 'upload')[:20],
            'source_key': str(p.get('source_key') or '')[:320],
            'size_bytes': 0 if remote_ref else max(0, int(p.get('size_bytes') or 0)),
            'remote_ref': remote_ref,
            'remote_proto': remote_proto if remote_ref else '',
            'pinned_local': bool(p.get('pinned_local', False)) and not remote_ref,
            'opt_v': int(p.get('opt_v') or 0),
        })

    settings = _normalize_settings(src.get('settings'))
    if settings['active_album'] and settings['active_album'] != '__fav__' and settings['active_album'] not in seen_a:
        settings['active_album'] = ''
    nas = _normalize_nas(src.get('nas'))
    try:
        rev = max(1, int(src.get('rev') or 1))
    except (TypeError, ValueError):
        rev = 1
    return {
        'version': 1,
        'rev': rev,
        'albums': albums,
        'photos': photos,
        'settings': settings,
        'nas': nas,
    }


def _read_index_unlocked(root: Path) -> dict[str, Any]:
    ip = root / 'index.json'
    try:
        if ip.is_symlink():
            raise OSError('symlink index refused')
        raw = json.loads(ip.read_text(encoding='utf-8'))
    except (FileNotFoundError, ValueError, OSError):
        raw = {}
    return _normalize_index(raw)


def _write_index_unlocked(root: Path, data: dict[str, Any]) -> None:
    _ensure_dirs(root)
    data['rev'] = max(1, int(data.get('rev') or 1)) + 1
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp_name = tempfile.mkstemp(dir=root, prefix='.index.', suffix='.tmp')
    try:
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, root / 'index.json')
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _storage_summary(data: dict[str, Any]) -> dict[str, Any]:
    photos = data.get('photos') or ()
    used = sum(int(p.get('size_bytes') or 0) for p in photos if not p.get('remote_ref'))
    total_cnt = len(photos)
    remote_cnt = sum(1 for p in photos if p.get('remote_ref'))
    local_cnt = total_cnt - remote_cnt
    vis_cnt = sum(1 for p in photos if not p.get('hidden'))
    fav_cnt = sum(1 for p in photos if p.get('favorite') and not p.get('hidden'))
    rc = ram_cache_stats()
    return {
        'used_bytes': used,
        'quota_bytes': MAX_TOTAL_BYTES,
        'count': total_cnt,
        'local_count': local_cnt,
        'remote_count': remote_cnt,
        'visible_count': vis_cnt,
        'favorite_count': fav_cnt,
        'max_count': MAX_PHOTOS,
        'ram_cached': rc['display_count'],
        'ram_window': rc['display_window'],
    }


def _sync_status_path(root: Path) -> Path:
    return root / '.sync_status.json'


def get_sync_status(home_state: Path | None = None) -> dict[str, Any]:
    root = photos_root(home_state)
    sp = _sync_status_path(root)
    if sp.is_file() and not sp.is_symlink():
        try:
            st = json.loads(sp.read_text(encoding='utf-8'))
            if isinstance(st, dict):
                # Detect dead-process stale 'running' state via non-blocking flock probe
                if st.get('running'):
                    lp = root / '.sync.lock'
                    try:
                        fd = os.open(lp, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
                        try:
                            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                            # Lock was free -> previous sync process exited unexpectedly
                            st['running'] = False
                            if st.get('phase') in ('connecting', 'syncing'):
                                st['phase'] = 'idle'
                            fcntl.flock(fd, fcntl.LOCK_UN)
                        except BlockingIOError:
                            pass
                        finally:
                            os.close(fd)
                    except OSError:
                        pass
                return st
        except Exception:
            pass
    with _SYNC_LOCK:
        return dict(_SYNC_STATE)


def _set_sync_state(home_state: Path | None = None, **updates: Any) -> None:
    with _SYNC_LOCK:
        _SYNC_STATE.update(updates)
        snap = dict(_SYNC_STATE)
    try:
        root = photos_root(home_state)
        _ensure_dirs(root)
        _atomic_write_bytes(_sync_status_path(root), json.dumps(snap, ensure_ascii=False).encode('utf-8'), fsync=False)
    except Exception:
        pass


def list_library(home_state: Path | None = None, *, redact_nas: bool = True) -> dict[str, Any]:
    root = photos_root(home_state)
    _sync_meta_cache_from_disk(root)
    _sync_ram_cache_with_index(root)
    data = _read_index_unlocked(root)
    counts: dict[str, int] = {}
    for p in data['photos']:
        a = p['album']
        counts[a] = counts.get(a, 0) + 1
    albums = [{**a, 'count': counts.get(a['id'], 0)} for a in data['albums']]
    pub_photos = [_public_photo_dict(p, slim=False) for p in data['photos']]
    return {
        'ok': True,
        'rev': data['rev'],
        'albums': albums,
        'photos': pub_photos,
        'settings': data['settings'],
        'nas': _redact_nas(data['nas']) if redact_nas else dict(data['nas']),
        'storage': _storage_summary(data),
        'sync_status': get_sync_status(home_state),
    }


def list_playback(home_state: Path | None = None, *, album_override: str = '') -> dict[str, Any]:
    """Return playback-ready visible photos, albums, settings and rev for the device screen."""
    root = photos_root(home_state)
    _sync_meta_cache_from_disk(root)
    _sync_ram_cache_with_index(root)
    data = _read_index_unlocked(root)
    settings = data['settings']
    target = album_override.strip() if album_override else settings['active_album']
    visible = [p for p in data['photos'] if not p.get('hidden')]
    if target == '__fav__':
        filtered = [p for p in visible if p.get('favorite')]
    elif target:
        filtered = [p for p in visible if p.get('album') == target]
    else:
        filtered = list(visible)

    with _RAM_LOCK:
        ram_taken = {pid: str(m.get('taken_at') or '') for pid, m in _RAM_META.items()}

    def _eff_taken(x: dict[str, Any]) -> str:
        if x.get('taken_at_cleared'):
            return ''
        return str(x.get('taken_at') or (ram_taken.get(x['id'], '') if x.get('remote_ref') else ''))

    ord_mode = settings['order']
    if ord_mode == 'newest':
        filtered.sort(key=lambda x: (_eff_taken(x), x.get('uploaded_at') or 0), reverse=True)
    elif ord_mode == 'oldest':
        filtered.sort(key=lambda x: (_eff_taken(x) or '9999-99-99', x.get('uploaded_at') or 0))
    else:
        filtered.sort(key=lambda x: x.get('uploaded_at') or 0, reverse=True)

    counts: dict[str, int] = {}
    for p in visible:
        counts[p['album']] = counts.get(p['album'], 0) + 1
    albums = [{**a, 'count': counts.get(a['id'], 0)} for a in data['albums']]
    slim_photos = [_public_photo_dict(p, slim=True) for p in filtered]
    return {
        'ok': True,
        'rev': data['rev'],
        'total_visible': len(visible),
        'photos': slim_photos,
        'albums': albums,
        'settings': settings,
        'ram': ram_cache_stats(),
    }


def state_summary(home_state: Path | None = None) -> dict[str, Any]:
    root = photos_root(home_state)
    data = _read_index_unlocked(root)
    vis = sum(1 for p in data['photos'] if not p.get('hidden'))
    st = data['settings']
    return {
        'count': vis,
        'rev': data['rev'],
        'fit_mode': st['fit_mode'],
        'interval': st['interval'],
        'active_album': st['active_album'],
    }


def resolve_photo_file(pid: str, *, thumb: bool = False, home_state: Path | None = None) -> Path | None:
    clean_id = str(pid or '').strip().lower()
    if not PHOTO_ID_RE.fullmatch(clean_id):
        return None
    root = photos_root(home_state)
    sub = 'thumb' if thumb else 'display'
    p = root / sub / f'{clean_id}.webp'
    if p.is_symlink() or not p.is_file():
        return None
    return p


def _extract_taken_date(im) -> str:
    try:
        exif = im.getexif()
        if not exif:
            return ''
        sub = {}
        with contextlib.suppress(Exception):
            sub = exif.get_ifd(0x8769) or {}
        # 36867 = DateTimeOriginal, 36868 = DateTimeDigitized (in Exif Sub-IFD 0x8769), 306 = IFD0 DateTime
        candidates = (
            sub.get(36867),
            sub.get(36868),
            exif.get(36867),
            exif.get(36868),
            exif.get(306),
        )
        for val in candidates:
            if isinstance(val, str):
                m = re.match(r'^(\d{4})[:\-](\d{2})[:\-](\d{2})', val.strip())
                if m:
                    y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    if 1970 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
                        return f'{y:04d}-{mo:02d}-{da:02d}'
    except Exception:
        pass
    return ''


def _dominant_bg_hex(im) -> str:
    try:
        tiny = im.resize((16, 16), Image.Resampling.BILINEAR)
        px = list(tiny.getdata())
        if not px:
            return '#12151f'
        r = sum(c[0] for c in px) / len(px)
        g = sum(c[1] for c in px) / len(px)
        b = sum(c[2] for c in px) / len(px)
        # Keep rich, dark gallery matte tone (24% brightness)
        r_d = max(10, min(68, int(r * 0.24)))
        g_d = max(10, min(68, int(g * 0.24)))
        b_d = max(12, min(74, int(b * 0.26)))
        return f'#{r_d:02x}{g_d:02x}{b_d:02x}'
    except Exception:
        return '#12151f'


def _to_rgb(im):
    if im.mode == 'RGB':
        return im
    if im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info):
        rgba = im if im.mode == 'RGBA' else im.convert('RGBA')
        bg = Image.new('RGB', rgba.size, (16, 18, 26))
        bg.paste(rgba, mask=rgba.getchannel('A'))
        if rgba is not im:
            with contextlib.suppress(Exception):
                rgba.close()
        return bg
    return im.convert('RGB')


def _atomic_write_bytes(path: Path, data: bytes, *, fsync: bool = True) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix='.img.', suffix='.tmp')
    try:
        with contextlib.suppress(OSError):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
            f.flush()
            if fsync:
                os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise


def _apply_exif_orientation(im):
    """Apply EXIF orientation (1..8) so pixels are permanently upright, even on edge-case files."""
    try:
        return ImageOps.exif_transpose(im)
    except Exception:
        pass
    try:
        ori = int((im.getexif() or {}).get(274) or 1)
    except Exception:
        ori = 1
    if ori == 2:
        return im.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if ori == 3:
        return im.transpose(Image.Transpose.ROTATE_180)
    if ori == 4:
        return im.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if ori == 5:
        return im.transpose(Image.Transpose.TRANSPOSE)
    if ori == 6:
        return im.transpose(Image.Transpose.ROTATE_270)
    if ori == 7:
        return im.transpose(Image.Transpose.TRANSVERSE)
    if ori == 8:
        return im.transpose(Image.Transpose.ROTATE_90)
    return im


def _scale_dims_to_display_box(w: int, h: int) -> tuple[int, int]:
    """Scale raw pixel dimensions proportionally into the native screen long×short display box."""
    if w <= 0 or h <= 0:
        return 0, 0
    max_w, max_h = (DISPLAY_MAX_LONG, DISPLAY_MAX_SHORT) if w >= h else (DISPLAY_MAX_SHORT, DISPLAY_MAX_LONG)
    if w <= max_w and h <= max_h:
        return int(w), int(h)
    scale = min(max_w / float(w), max_h / float(h))
    return max(1, int(round(w * scale))), max(1, int(round(h * scale)))


def _probe_webp_header_dims(head_bytes: bytes) -> tuple[int, int] | None:
    """Parse (width, height) from a truncated WebP RIFF header (VP8 / VP8L / VP8X) when libwebp rejects partial streams."""
    if len(head_bytes) < 30 or head_bytes[:4] != b'RIFF' or head_bytes[8:12] != b'WEBP':
        return None
    chunk = head_bytes[12:16]
    if chunk == b'VP8X':
        # RFC 9649: EXIF chunk sits after bitstream (past 128 KB). Defer to full decode if EXIF flag (bit 3) is set.
        if head_bytes[20] & 0x08:
            return None
        w = int.from_bytes(head_bytes[24:27], 'little') + 1
        h = int.from_bytes(head_bytes[27:30], 'little') + 1
        return (w, h) if w > 0 and h > 0 else None
    if chunk == b'VP8L' and head_bytes[20] == 0x2F:
        bits = int.from_bytes(head_bytes[21:25], 'little')
        w = (bits & 0x3FFF) + 1
        h = ((bits >> 14) & 0x3FFF) + 1
        return (w, h) if w > 0 and h > 0 else None
    if chunk == b'VP8 ' and head_bytes[23:26] == b'\x9d\x01\x2a':
        w = int.from_bytes(head_bytes[26:28], 'little') & 0x3FFF
        h = int.from_bytes(head_bytes[28:30], 'little') & 0x3FFF
        return (w, h) if w > 0 and h > 0 else None
    return None


def _extract_date_from_exif_obj(exif: Any) -> str:
    if not exif:
        return ''
    sub = {}
    with contextlib.suppress(Exception):
        sub = exif.get_ifd(0x8769) or {}
    for val in (sub.get(36867), sub.get(36868), exif.get(36867), exif.get(36868), exif.get(306)):
        if isinstance(val, str):
            m = re.match(r'^(\d{4})[:\-](\d{2})[:\-](\d{2})', val.strip())
            if m:
                y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if 1970 <= y <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31:
                    return f'{y:04d}-{mo:02d}-{da:02d}'
    return ''


def _probe_image_header_meta(head_bytes: bytes, fallback_name: str = '') -> dict[str, Any] | None:
    """Parse upright (w, h, orientation, taken_at) from the first <=128 KB of an image without decoding pixels."""
    if not head_bytes or len(head_bytes) < 16:
        return None
    w = h = 0
    ori_tag = 1
    taken_at = ''
    if Image is not None:
        try:
            with Image.open(io.BytesIO(head_bytes)) as src:
                w, h = int(src.width or 0), int(src.height or 0)
                fmt = (src.format or '').upper()
                if fmt == 'PNG':
                    # PngImageFile.getexif() calls load() on truncated streams, but pre-IDAT eXIf is already in src.info.
                    raw_ex = src.info.get('exif') if isinstance(src.info, dict) else None
                    if isinstance(raw_ex, (bytes, bytearray)) and raw_ex:
                        with contextlib.suppress(Exception):
                            ex = Image.Exif()
                            ex.load(raw_ex)
                            ori_tag = int(ex.get(274) or 1)
                            taken_at = _extract_date_from_exif_obj(ex)
                else:
                    with contextlib.suppress(Exception):
                        exif = src.getexif()
                        if exif:
                            ori_tag = int(exif.get(274) or 1)
                            taken_at = _extract_date_from_exif_obj(exif)
        except Exception:
            w = h = 0
    if w <= 0 or h <= 0:
        dims = _probe_webp_header_dims(head_bytes)
        if dims is not None:
            w, h = dims
    if w <= 0 or h <= 0:
        return None
    if ori_tag in (5, 6, 7, 8):
        w, h = h, w
    dw, dh = _scale_dims_to_display_box(w, h)
    ori = 'landscape' if dw > dh * 1.06 else ('portrait' if dh > dw * 1.06 else 'square')
    return {
        'w': dw,
        'h': dh,
        'orientation': ori,
        'bg_color': '#12151f',
        'taken_at': taken_at or _extract_date_from_name(fallback_name),
    }


def _fit_screen_box(im, resamp, *, in_place: bool = False):
    """Resize upright image to fit the screen's native long×short box (1280×800 or 800×1280)."""
    w, h = im.size
    max_w, max_h = (DISPLAY_MAX_LONG, DISPLAY_MAX_SHORT) if w >= h else (DISPLAY_MAX_SHORT, DISPLAY_MAX_LONG)
    out = im if in_place else im.copy()
    if w > max_w or h > max_h:
        out.thumbnail((max_w, max_h), resamp)
    return out


def _encode_display_webp(im, *, fast_stream: bool = False) -> bytes:
    if fast_stream:
        buf = io.BytesIO()
        im.save(buf, format='WEBP', quality=78, method=0)
        return buf.getvalue()
    best = b''
    for q in (80, 74, 68):
        buf = io.BytesIO()
        im.save(buf, format='WEBP', quality=q, method=4)
        best = buf.getvalue()
        if len(best) <= DISPLAY_TARGET_BYTES:
            return best
    return best


def _transcode_photo_bytes(
    raw_bytes: bytes,
    *,
    fast_stream: bool = False,
    thumb_only: bool = False,
) -> tuple[bytes, bytes, int, int, str, str, str]:
    """Validate and transcode raw uploaded/synced bytes into (display_webp, thumb_webp, w, h, ori, bg, taken_at)."""
    if Image is None or ImageOps is None:
        raise PhotoError('系统缺少 Pillow 图像处理库', 500)
    if not raw_bytes or len(raw_bytes) < 16:
        raise PhotoError('图片文件为空或已损坏', 400)
    if len(raw_bytes) > MAX_RAW_UPLOAD_BYTES:
        raise PhotoError(f'单张图片不能超过 {MAX_RAW_UPLOAD_BYTES // (1024 * 1024)} MB', 413)
    target_edge = THUMB_MAX_EDGE if thumb_only else DISPLAY_MAX_LONG
    resamp = Image.Resampling.BILINEAR if fast_stream else Image.Resampling.LANCZOS
    webp_method = 0 if fast_stream else 4
    with _TRANSCODE_SEM:
        rgb = None
        try:
            with Image.open(io.BytesIO(raw_bytes)) as src:
                fmt = (src.format or '').upper()
                pix = int(src.width) * int(src.height)
                if fmt != 'JPEG' and pix > MAX_NON_JPEG_PIXELS:
                    raise PhotoError(f'非 JPEG 图片像素过大（>{MAX_NON_JPEG_PIXELS // 1_000_000}MP），已拒绝以防内存溢出', 413)
                taken_at = _extract_taken_date(src)
                if fmt == 'JPEG':
                    draft_edge = target_edge if fast_stream else (DISPLAY_MAX_LONG * 2)
                    with contextlib.suppress(Exception):
                        src.draft('RGB', (draft_edge, draft_edge))
                src.load()
                oriented = _apply_exif_orientation(src)
                try:
                    # Downscale before alpha compositing / RGB conversion so high-res RGBA PNG/WebP never spikes RAM
                    if thumb_only:
                        if oriented.width > THUMB_MAX_EDGE or oriented.height > THUMB_MAX_EDGE:
                            oriented.thumbnail((THUMB_MAX_EDGE, THUMB_MAX_EDGE), resamp)
                    else:
                        mw, mh = (DISPLAY_MAX_LONG, DISPLAY_MAX_SHORT) if oriented.width >= oriented.height else (DISPLAY_MAX_SHORT, DISPLAY_MAX_LONG)
                        if oriented.width > mw or oriented.height > mh:
                            oriented.thumbnail((mw, mh), resamp)
                    rgb = _to_rgb(oriented)
                    if rgb is src:
                        rgb = rgb.copy()
                finally:
                    if oriented is not src and oriented is not rgb:
                        with contextlib.suppress(Exception):
                            oriented.close()
        except PhotoError:
            raise
        except Exception as exc:
            raise PhotoError(f'无法解析图片格式（仅支持 JPG/PNG/WebP/BMP/GIF）：{exc}', 415) from None

        try:
            bg_color = _dominant_bg_hex(rgb)
            if thumb_only:
                rgb.thumbnail((THUMB_MAX_EDGE, THUMB_MAX_EDGE), resamp)
                w, h = rgb.size
                ori = 'landscape' if w > h * 1.06 else ('portrait' if h > w * 1.06 else 'square')
                thumb_buf = io.BytesIO()
                rgb.save(thumb_buf, format='WEBP', quality=72, method=webp_method)
                return b'', thumb_buf.getvalue(), w, h, ori, bg_color, taken_at

            disp = _fit_screen_box(rgb, resamp, in_place=True)
            w, h = disp.size
            ori = 'landscape' if w > h * 1.06 else ('portrait' if h > w * 1.06 else 'square')
            disp_bytes = _encode_display_webp(disp, fast_stream=fast_stream)

            disp.thumbnail((THUMB_MAX_EDGE, THUMB_MAX_EDGE), resamp)
            thumb_buf = io.BytesIO()
            disp.save(thumb_buf, format='WEBP', quality=72, method=webp_method)
            thumb_bytes = thumb_buf.getvalue()
            return disp_bytes, thumb_bytes, w, h, ori, bg_color, taken_at
        finally:
            if rgb is not None:
                with contextlib.suppress(Exception):
                    rgb.close()


def _ensure_album_unlocked(data: dict[str, Any], album_id: str, fallback_name: str = '') -> str:
    aid = str(album_id or 'default').strip().lower()[:32]
    if not ALBUM_ID_RE.fullmatch(aid):
        return 'default'
    for a in data['albums']:
        if a['id'] == aid:
            return aid
    if aid == 'nas' or fallback_name:
        want_name = (fallback_name or 'NAS 相册').strip()[:24] or 'NAS 相册'
        for a in data['albums']:
            if a.get('name') == want_name:
                return a['id']
        if len(data['albums']) >= 20:
            return 'default'
        data['albums'].append({
            'id': aid,
            'name': want_name,
            'builtin': False,
            'created_at': int(time.time()),
        })
        return aid
    return 'default'


def ingest_photo_bytes(
    raw_bytes: bytes,
    *,
    filename: str = '',
    album: str = 'default',
    album_name: str = '',
    caption: str = '',
    source: str = 'upload',
    source_key: str = '',
    pinned_local: bool = False,
    require_existing_id: str = '',
    home_state: Path | None = None,
) -> dict[str, Any]:
    """Transcode and add one photo to the gallery index atomically."""
    root = photos_root(home_state)
    clean_name = re.sub(r'[\r\n\x00/\\]+', '_', str(filename or '').strip())[:80] or 'photo.webp'
    clean_cap = str(caption or '').strip()[:80]
    clean_sk = str(source_key or '').strip()[:320]
    req_id = str(require_existing_id or '').strip().lower()
    # Fast quota pre-check before expensive Pillow transcoding for genuinely new local entries
    pre_data = _read_index_unlocked(root)
    if req_id and not any(p['id'] == req_id for p in pre_data['photos']):
        raise PhotoError('目标照片已被删除，已跳过移入本地', 404)
    already_local = bool(clean_sk and any(p.get('source_key') == clean_sk and not p.get('remote_ref') for p in pre_data['photos']))
    if not already_local:
        pre_local_cnt = sum(1 for p in pre_data['photos'] if not p.get('remote_ref'))
        pre_used = sum(int(p.get('size_bytes') or 0) for p in pre_data['photos'] if not p.get('remote_ref'))
        if pre_local_cnt >= MAX_PHOTOS:
            raise PhotoError(f'相册已达上限（最多 {MAX_PHOTOS} 张），请先删除不需要的照片', 507)
        if pre_used >= MAX_TOTAL_BYTES:
            raise PhotoError(f'相框存储空间已达上限（{MAX_TOTAL_BYTES // (1024 * 1024)} MB）', 507)
    disp_bytes, thumb_bytes, w, h, ori, bg_color, taken_at = _transcode_photo_bytes(raw_bytes)
    total_new = len(disp_bytes) + len(thumb_bytes)

    with _index_lock(root):
        data = _read_index_unlocked(root)
        used = sum(int(p.get('size_bytes') or 0) for p in data['photos'] if not p.get('remote_ref'))
        local_cnt = sum(1 for p in data['photos'] if not p.get('remote_ref'))
        if req_id or clean_sk:
            for existing in data['photos']:
                matched = (existing['id'] == req_id) if req_id else (existing.get('source_key') == clean_sk)
                if matched:
                    if not existing.get('remote_ref'):
                        if pinned_local and not existing.get('pinned_local'):
                            existing['pinned_local'] = True
                            _write_index_unlocked(root, data)
                        return existing
                    # Converting a NAS stream entry into a local cached copy in-place
                    if local_cnt >= MAX_PHOTOS:
                        raise PhotoError(f'本地相册已达上限（最多 {MAX_PHOTOS} 张），请先删除不需要的照片', 507)
                    if used + total_new > MAX_TOTAL_BYTES:
                        raise PhotoError(f'相框存储空间已达上限（{MAX_TOTAL_BYTES // (1024 * 1024)} MB）', 507)
                    pid = existing['id']
                    disp_p = root / 'display' / f'{pid}.webp'
                    thumb_p = root / 'thumb' / f'{pid}.webp'
                    try:
                        _atomic_write_bytes(disp_p, disp_bytes)
                        _atomic_write_bytes(thumb_p, thumb_bytes)
                        existing['w'] = w
                        existing['h'] = h
                        existing['orientation'] = ori
                        existing['bg_color'] = bg_color
                        if taken_at and not existing.get('taken_at') and not existing.get('taken_at_cleared'):
                            existing['taken_at'] = taken_at
                        existing['source'] = str(source or 'upload')[:20]
                        existing['size_bytes'] = total_new
                        existing['remote_ref'] = ''
                        existing['remote_proto'] = ''
                        existing['pinned_local'] = bool(pinned_local)
                        existing['opt_v'] = 1
                        _write_index_unlocked(root, data)
                    except Exception:
                        for fp_rm in (disp_p, thumb_p):
                            with contextlib.suppress(OSError):
                                fp_rm.unlink()
                        raise
                    _evict_ram_ids({pid})
                    _prune_meta_cache(root, {pid})
                    return existing
            if req_id:
                raise PhotoError('目标照片已被删除，已跳过移入本地', 404)
        if local_cnt >= MAX_PHOTOS:
            raise PhotoError(f'相册已达上限（最多 {MAX_PHOTOS} 张），请先删除不需要的照片', 507)
        if used + total_new > MAX_TOTAL_BYTES:
            raise PhotoError(f'相框存储空间已达上限（{MAX_TOTAL_BYTES // (1024 * 1024)} MB）', 507)

        eff_album = _ensure_album_unlocked(
            data, album, fallback_name=(album_name.strip()[:24] if album_name else ('NAS 相册' if album == 'nas' else ''))
        )
        existing_ids = {p['id'] for p in data['photos']}
        pid = secrets.token_hex(6)
        while pid in existing_ids:
            pid = secrets.token_hex(6)

        disp_p = root / 'display' / f'{pid}.webp'
        thumb_p = root / 'thumb' / f'{pid}.webp'
        try:
            _atomic_write_bytes(disp_p, disp_bytes)
            _atomic_write_bytes(thumb_p, thumb_bytes)

            entry = {
                'id': pid,
                'album': eff_album,
                'name': clean_name,
                'caption': clean_cap,
                'taken_at': taken_at or _extract_date_from_name(clean_name),
                'uploaded_at': int(time.time()),
                'w': w,
                'h': h,
                'orientation': ori,
                'bg_color': bg_color,
                'favorite': False,
                'hidden': False,
                'source': str(source or 'upload')[:20],
                'source_key': clean_sk,
                'size_bytes': total_new,
                'remote_ref': '',
                'remote_proto': '',
                'pinned_local': bool(pinned_local),
                'opt_v': 1,
            }
            data['photos'].insert(0, entry)
            _write_index_unlocked(root, data)
        except Exception:
            for fp_rm in (disp_p, thumb_p):
                with contextlib.suppress(OSError):
                    fp_rm.unlink()
            raise
        return entry


def update_photos(ids: list[str], patch: dict[str, Any], home_state: Path | None = None) -> dict[str, Any]:
    if not isinstance(ids, list) or not ids:
        raise PhotoError('请选择至少一张照片')
    target_ids = {str(x).strip().lower() for x in ids if PHOTO_ID_RE.fullmatch(str(x or '').strip().lower())}
    if not target_ids:
        raise PhotoError('照片 ID 无效')
    if not isinstance(patch, dict):
        raise PhotoError('修改参数格式不对')

    root = photos_root(home_state)
    cleared_taken_ids: set[str] = set()
    with _index_lock(root):
        data = _read_index_unlocked(root)
        valid_albums = {a['id'] for a in data['albums']}
        changed = 0
        for p in data['photos']:
            if p['id'] not in target_ids:
                continue
            if 'caption' in patch:
                p['caption'] = str(patch.get('caption') or '').strip()[:80]
            if 'favorite' in patch:
                p['favorite'] = bool(patch.get('favorite'))
            if 'hidden' in patch:
                p['hidden'] = bool(patch.get('hidden'))
            if 'album' in patch:
                alb = str(patch.get('album') or '').strip().lower()
                if alb not in valid_albums:
                    raise PhotoError('目标相册不存在')
                p['album'] = alb
            if 'taken_at' in patch:
                raw_t = str(patch.get('taken_at') or '').strip()[:16]
                if not raw_t:
                    with _RAM_LOCK:
                        rm_taken = str((_RAM_META.get(p['id']) or {}).get('taken_at') or '')
                    had_taken = bool(p.get('taken_at') or (p.get('remote_ref') and rm_taken))
                    p['taken_at'] = ''
                    if had_taken or patch.get('clear_taken_at'):
                        p['taken_at_cleared'] = True
                        cleared_taken_ids.add(p['id'])
                else:
                    norm_t = raw_t.replace('/', '-').replace('.', '-')
                    m_d = re.fullmatch(r'(\d{4})-(\d{1,2})(?:-(\d{1,2}))?', norm_t)
                    if not m_d:
                        raise PhotoError('拍摄日期格式应为 YYYY-MM-DD（如 2026-08-15）')
                    yy, mm = int(m_d.group(1)), int(m_d.group(2))
                    dd = int(m_d.group(3)) if m_d.group(3) else None
                    if not (1970 <= yy <= 2100 and 1 <= mm <= 12 and (dd is None or 1 <= dd <= 31)):
                        raise PhotoError('拍摄日期超出有效范围')
                    p['taken_at'] = f'{yy:04d}-{mm:02d}-{dd:02d}' if dd is not None else f'{yy:04d}-{mm:02d}'
                    p['taken_at_cleared'] = False
            changed += 1
        if changed:
            _write_index_unlocked(root, data)
    if cleared_taken_ids:
        _clear_meta_taken_at(root, cleared_taken_ids)
    return {'ok': True, 'updated': changed, **list_library(home_state)}


def delete_photos(ids: list[str], home_state: Path | None = None) -> dict[str, Any]:
    if not isinstance(ids, list) or not ids:
        raise PhotoError('请选择要删除的照片')
    target_ids = {str(x).strip().lower() for x in ids if PHOTO_ID_RE.fullmatch(str(x or '').strip().lower())}
    if not target_ids:
        raise PhotoError('照片 ID 无效')

    root = photos_root(home_state)
    removed_ids: list[str] = []
    with _index_lock(root):
        data = _read_index_unlocked(root)
        kept = []
        for p in data['photos']:
            if p['id'] in target_ids:
                removed_ids.append(p['id'])
            else:
                kept.append(p)
        if removed_ids:
            data['photos'] = kept
            _write_index_unlocked(root, data)
    if removed_ids:
        for pid in removed_ids:
            for sub in ('display', 'thumb'):
                with contextlib.suppress(OSError):
                    (root / sub / f'{pid}.webp').unlink()
        rem_set = set(removed_ids)
        _evict_ram_ids(rem_set)
        _prune_meta_cache(root, rem_set)
    return {'ok': True, 'deleted': len(removed_ids), **list_library(home_state)}


def mutate_album(action: str, *, album_id: str = '', name: str = '', home_state: Path | None = None) -> dict[str, Any]:
    act = str(action or '').strip().lower()
    clean_name = str(name or '').strip()[:24]
    root = photos_root(home_state)
    extra_res: dict[str, Any]
    with _index_lock(root):
        data = _read_index_unlocked(root)
        if act == 'create':
            if not clean_name:
                raise PhotoError('请输入相册名称')
            if len(data['albums']) >= 20:
                raise PhotoError('最多创建 20 个相册')
            if any(a['name'] == clean_name for a in data['albums']):
                raise PhotoError(f'相册「{clean_name}」已存在')
            aid = 'alb_' + secrets.token_hex(4)
            data['albums'].append({
                'id': aid,
                'name': clean_name,
                'builtin': False,
                'created_at': int(time.time()),
            })
            _write_index_unlocked(root, data)
            extra_res = {'album_id': aid}
        elif act == 'rename':
            aid = str(album_id or '').strip().lower()
            if not clean_name:
                raise PhotoError('请输入新的相册名称')
            target = next((a for a in data['albums'] if a['id'] == aid), None)
            if target is None:
                raise PhotoError('未找到该相册', 404)
            if any(a['id'] != aid and a['name'] == clean_name for a in data['albums']):
                raise PhotoError(f'相册「{clean_name}」已存在')
            target['name'] = clean_name
            _write_index_unlocked(root, data)
            extra_res = {'album_id': aid}
        elif act == 'delete':
            aid = str(album_id or '').strip().lower()
            if aid == 'default':
                raise PhotoError('默认「家庭相册」不能删除')
            before = len(data['albums'])
            data['albums'] = [a for a in data['albums'] if a['id'] != aid]
            if len(data['albums']) == before:
                raise PhotoError('未找到该相册', 404)
            for p in data['photos']:
                if p['album'] == aid:
                    p['album'] = 'default'
            if data['settings']['active_album'] == aid:
                data['settings']['active_album'] = ''
            if data['nas'].get('album') == aid:
                data['nas']['album'] = 'nas'
            _write_index_unlocked(root, data)
            extra_res = {'deleted_album': aid}
        else:
            raise PhotoError('不支持的相册操作')
    return {'ok': True, **extra_res, **list_library(home_state)}


def update_settings(patch: dict[str, Any], home_state: Path | None = None) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise PhotoError('设置格式错误')
    root = photos_root(home_state)
    with _index_lock(root):
        data = _read_index_unlocked(root)
        merged = dict(data['settings'])
        for k in ('interval', 'order', 'fit_mode', 'active_album', 'show_clock', 'show_weather', 'show_caption', 'ken_burns'):
            if k in patch:
                merged[k] = patch[k]
        norm = _normalize_settings(merged)
        valid_albums = {a['id'] for a in data['albums']}
        if norm['active_album'] and norm['active_album'] != '__fav__' and norm['active_album'] not in valid_albums:
            raise PhotoError('选择的相册不存在')
        data['settings'] = norm
        _write_index_unlocked(root, data)
    return {'ok': True, **list_library(home_state)}


# ---- NAS / fnOS (WebDAV & SMB) Security Guard + Sync Engine ----

def _is_disallowed_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_loopback or ip.is_unspecified or ip.is_link_local or ip.is_multicast)


def _assert_safe_nas_host(hostname: str) -> None:
    h = str(hostname or '').strip().strip('[]')
    if not h or any(c in h for c in (' ', '\t', '\r', '\n', '\x00', '/', '\\', '@', '?', '#')):
        raise PhotoError('NAS 主机地址格式无效')
    low = h.lower()
    if low in ('localhost', 'localhost.localdomain') or low.endswith('.localhost'):
        raise PhotoError('不允许连接本机回环地址', 400)
    try:
        ip = ipaddress.ip_address(h)
        if _is_disallowed_ip(ip):
            raise PhotoError('不允许连接回环或链路本地地址', 400)
        return
    except ValueError:
        pass
    # Hostname: resolve and verify none of its addresses are loopback / link-local
    try:
        infos = socket.getaddrinfo(h, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return  # let actual connect report unreachable host cleanly
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split('%', 1)[0])
        except ValueError:
            continue
        if _is_disallowed_ip(ip):
            raise PhotoError('NAS 主机解析到了不允许的回环/本地地址', 400)


def _build_webdav_base_url(nas: dict[str, Any]) -> str:
    raw_host = str(nas.get('host') or '').strip()
    if not raw_host:
        raise PhotoError('请填写 WebDAV 服务器地址（如 http://192.168.50.10:5005）')
    if '://' not in raw_host:
        raw_host = 'http://' + raw_host
    try:
        sp = urllib.parse.urlsplit(raw_host)
        port = sp.port
    except ValueError:
        raise PhotoError('WebDAV 地址或端口号格式无效') from None
    if sp.scheme not in ('http', 'https') or not sp.hostname:
        raise PhotoError('WebDAV 地址必须以 http:// 或 https:// 开头')
    if sp.username or sp.password:
        raise PhotoError('请把账号和密码填在下方输入框，不要写在网址里')
    _assert_safe_nas_host(sp.hostname)
    base_path = urllib.parse.unquote(sp.path).rstrip('/')
    sub_path = str(nas.get('path') or '/').strip().replace('\\', '/')
    if sub_path and sub_path != '/':
        if not sub_path.startswith('/'):
            sub_path = '/' + sub_path
        full_path = base_path + sub_path
    else:
        full_path = base_path or '/'
    quoted_path = '/'.join(urllib.parse.quote(seg, safe='') for seg in full_path.split('/'))
    if not quoted_path.startswith('/'):
        quoted_path = '/' + quoted_path
    if not quoted_path.endswith('/'):
        quoted_path += '/'
    netloc = sp.hostname if ':' not in sp.hostname else f'[{sp.hostname}]'
    if port:
        netloc = f'{netloc}:{port}'
    return f'{sp.scheme}://{netloc}{quoted_path}'


_SMB_SKIP_DIRS = frozenset({
    '@eadir', '#recycle', '#snapshot', '@recycle', '$recycle.bin',
    'system volume information', '.trash', '.spotlight-v100', 'lost+found',
})
_SMB_INIT_MOD: Any = None


def _import_smbclient():
    """Load bundled pure-Python SMB2/3 client (smbprotocol/smbclient) from thinksmart_smb_vendor.zip."""
    global _SMB_INIT_MOD
    cached = sys.modules.get('smbclient')
    if cached is not None and _SMB_INIT_MOD is cached:
        return cached
    here = Path(__file__).resolve().parent
    for extra in (
        str(here / 'thinksmart_smb_vendor.zip'),
        '/usr/local/bin/thinksmart_smb_vendor.zip',
        str(here.parent.parent / 'vendor'),
        '/opt/thinksmart-addons/vendor',
        '/usr/lib/python3/dist-packages',
    ):
        if extra and (os.path.isdir(extra) or os.path.isfile(extra)) and extra not in sys.path:
            sys.path.append(extra)
    os.environ.setdefault('SMB_EXPERIMENTAL_TRANSPORT_RECEIVE_TIMEOUT', '10')
    try:
        import smbclient  # type: ignore
        if hasattr(smbclient, 'ClientConfig'):
            with contextlib.suppress(Exception):
                smbclient.ClientConfig(skip_dfs=True, password='')
        for nm in ('smbprotocol', 'smbclient', 'spnego'):
            logging.getLogger(nm).setLevel(logging.CRITICAL)
        _SMB_INIT_MOD = smbclient
        return smbclient
    except ImportError as exc:
        raise PhotoError('系统缺少 SMB2/3 组件（thinksmart_smb_vendor.zip）', 500) from exc


def _parse_smb_target(nas: dict[str, Any]) -> tuple[str, int, str, list[str]]:
    """Parse and SSRF-validate SMB connection parameters into (host, port, share, sub_parts)."""
    raw_host = str(nas.get('host') or '').strip()
    if raw_host.lower().startswith('smb://'):
        raw_host = raw_host[6:]
    raw_host = raw_host.lstrip('\\/')
    if not raw_host:
        raise PhotoError('请填写 NAS 的局域网 IP 或主机名（如 192.168.50.190）')
    raw_host = raw_host.replace('\\', '/')
    inline_segs: list[str] = []
    if '/' in raw_host:
        host_part, rest = raw_host.split('/', 1)
        inline_segs = [s for s in rest.split('/') if s and s not in ('.', '..')]
    else:
        host_part = raw_host
    try:
        sp = urllib.parse.urlsplit('smb://' + host_part)
        raw_port = sp.port
    except ValueError:
        raise PhotoError('SMB 主机地址或端口无效') from None
    if not sp.hostname:
        raise PhotoError('SMB 主机地址无效')
    if sp.username is not None or sp.password is not None:
        raise PhotoError('请将账号和密码填在下方输入框，不要写在地址里')
    _assert_safe_nas_host(sp.hostname)
    port = int(raw_port or 445)
    if not (1 <= port <= 65535):
        raise PhotoError('SMB 端口号超出范围')

    share = str(nas.get('share') or '').strip().strip('/\\')
    extra_from_share: list[str] = []
    if not share and inline_segs:
        share = inline_segs[0]
        inline_segs = inline_segs[1:]
    if '/' in share or '\\' in share:
        parts = [s for s in share.replace('\\', '/').split('/') if s and s not in ('.', '..')]
        if len(parts) >= 2 and re.fullmatch(r'volume\d+', parts[0], re.I):
            # User pasted NAS local mount path like /volume1/photo -> extract share name
            share = parts[1]
            extra_from_share = parts[2:]
        else:
            raise PhotoError('SMB 共享名称只需填共享文件夹名（如 photo，不要填完整路径）')
    if not share:
        raise PhotoError('请填写 SMB 共享文件夹名（如 photo）')
    if any(c in share for c in ('\r', '\n', '\x00', '/', '\\')):
        raise PhotoError('SMB 共享名称包含非法字符')

    sub_raw = str(nas.get('path') or '/').strip().replace('\\', '/').strip('/')
    sub_parts = [s for s in (inline_segs + extra_from_share) if s and s not in ('.', '..')]
    if sub_raw:
        p_segs = [s for s in sub_raw.split('/') if s and s not in ('.', '..')]
        # If user pasted /volume1/<share>[/sub] into path, strip redundant /volumeN/<share> prefix
        if len(p_segs) >= 2 and re.fullmatch(r'volume\d+', p_segs[0], re.I) and p_segs[1].lower() == share.lower():
            p_segs = p_segs[2:]
        sub_parts.extend(p_segs)
    return sp.hostname, port, share, sub_parts


def _smb_unc(host: str, share: str, parts: list[str] | tuple[str, ...] = ()) -> str:
    segs = [share] + [p for p in parts if p]
    return '\\\\' + host + '\\' + '\\'.join(segs)


def _build_smb_url(nas: dict[str, Any], rel_path: str = '', *, is_dir: bool = True) -> str:
    host, port, share, sub_parts = _parse_smb_target(nas)
    segs = [share] + list(sub_parts)
    if rel_path:
        segs.extend(s for s in rel_path.replace('\\', '/').split('/') if s and s not in ('.', '..'))
    quoted = '/'.join(urllib.parse.quote(s, safe='') for s in segs)
    host_part = f'[{host}]' if ':' in host else host
    if port != 445:
        host_part = f'{host_part}:{port}'
    url = f'smb://{host_part}/{quoted}'
    if is_dir and not url.endswith('/'):
        url += '/'
    return url


def _webdav_headers(nas: dict[str, Any], extra: dict[str, str] | None = None) -> dict[str, str]:
    hdrs = {'User-Agent': 'ThinkSmart-PhotoFrame/1.0'}
    u = str(nas.get('username') or '')
    p = str(nas.get('password') or '')
    if u or p:
        tok = base64.b64encode(f'{u}:{p}'.encode('utf-8')).decode('ascii')
        hdrs['Authorization'] = f'Basic {tok}'
    if extra:
        hdrs.update(extra)
    return hdrs


def _webdav_ssl_ctx(nas: dict[str, Any]) -> ssl.SSLContext | None:
    if not nas.get('tls_insecure'):
        return None
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects on WebDAV requests to prevent SSRF pivots and Basic Auth leakage."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise PhotoError(f'WebDAV 服务器返回了不安全的重定向 (HTTP {code})，请填写最终直连地址', 502)


def _webdav_opener(nas: dict[str, Any]):
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
        urllib.request.HTTPSHandler(context=_webdav_ssl_ctx(nas)),
    )


def _assert_safe_xml_bytes(raw: bytes) -> None:
    """Reject DOCTYPE / ENTITY / external refs across all XML encodings (UTF-8, UTF-16, UTF-32)."""
    def _reject(*_a):
        raise PhotoError('WebDAV XML 响应包含不允许的 DOCTYPE/ENTITY 声明', 502)

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = _reject
    parser.EntityDeclHandler = _reject
    parser.UnparsedEntityDeclHandler = _reject
    parser.ExternalEntityRefHandler = lambda *_a: (_reject(), 0)[1]
    try:
        parser.Parse(raw, True)
    except PhotoError:
        raise
    except expat.ExpatError as exc:
        raise PhotoError(f'WebDAV 响应不是有效的 XML：{exc}', 502) from None


def _webdav_propfind(url: str, nas: dict[str, Any], timeout: float = 12.0) -> list[tuple[str, bool, str]]:
    """Return list of (full_url, is_dir, display_name) for direct children of a WebDAV folder."""
    body = (
        b'<?xml version="1.0" encoding="utf-8"?>'
        b'<d:propfind xmlns:d="DAV:"><d:prop><d:resourcetype/><d:getcontentlength/></d:prop></d:propfind>'
    )
    req = urllib.request.Request(
        url,
        data=body,
        headers=_webdav_headers(nas, {'Depth': '1', 'Content-Type': 'application/xml; charset=utf-8'}),
        method='PROPFIND',
    )
    opener = _webdav_opener(nas)
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(2 * 1024 * 1024)
    except PhotoError:
        raise
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise PhotoError('WebDAV 认证失败，请检查账号和密码', 401) from None
        if e.code == 404:
            raise PhotoError('WebDAV 目录不存在，请检查路径', 404) from None
        raise PhotoError(f'WebDAV 返回错误 HTTP {e.code}', 502) from None
    except Exception as exc:
        raise PhotoError(f'无法连接 WebDAV 服务器：{exc}', 502) from None

    _assert_safe_xml_bytes(raw)

    try:
        root_xml = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise PhotoError(f'WebDAV 响应不是有效的 XML：{exc}', 502) from None

    try:
        base_sp = urllib.parse.urlsplit(url)
        base_port = base_sp.port or (443 if base_sp.scheme == 'https' else 80)
    except ValueError:
        raise PhotoError('WebDAV 地址格式无效', 400) from None
    base_norm = urllib.parse.unquote(base_sp.path).rstrip('/')
    items: list[tuple[str, bool, str]] = []
    for resp_el in root_xml.iter():
        if not resp_el.tag.endswith('}response') and resp_el.tag != 'response':
            continue
        href = ''
        is_dir = False
        for child in resp_el.iter():
            tag = child.tag.rsplit('}', 1)[-1]
            if tag == 'href' and not href and child.text:
                href = child.text.strip()
            elif tag == 'collection':
                is_dir = True
        if not href:
            continue
        try:
            full_u = urllib.parse.urljoin(url, href)
            sp_u = urllib.parse.urlsplit(full_u)
            u_port = sp_u.port or (443 if sp_u.scheme == 'https' else 80)
        except ValueError:
            continue
        if sp_u.hostname != base_sp.hostname or sp_u.scheme != base_sp.scheme or u_port != base_port:
            continue
        cur_norm = urllib.parse.unquote(sp_u.path).rstrip('/')
        if cur_norm == base_norm:
            continue
        if base_norm and not cur_norm.startswith(base_norm + '/'):
            continue
        name = cur_norm.rsplit('/', 1)[-1]
        if not name or name.startswith('.'):
            continue
        low_nm = name.lower()
        if low_nm in _SMB_SKIP_DIRS or low_nm in ('thumbs.db', '.@__thumb'):
            continue
        if is_dir and not full_u.endswith('/'):
            full_u += '/'
        items.append((full_u, is_dir, name))
    return items


def _webdav_download(url: str, nas: dict[str, Any], timeout: float = 20.0) -> bytes:
    req = urllib.request.Request(url, headers=_webdav_headers(nas), method='GET')
    opener = _webdav_opener(nas)
    with opener.open(req, timeout=timeout) as resp:
        buf = bytearray()
        while True:
            chunk = resp.read(128 * 1024)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > MAX_RAW_UPLOAD_BYTES:
                raise PhotoError('远程图片过大，已跳过', 413)
        return bytes(buf)


def _webdav_download_head(url: str, nas: dict[str, Any], max_bytes: int = HEADER_PROBE_BYTES, timeout: float = 8.0) -> bytes:
    """Download only the leading <=128 KB of a WebDAV image for fast orientation/EXIF probing."""
    cap = max(4096, min(262144, int(max_bytes)))
    req = urllib.request.Request(
        url,
        headers=_webdav_headers(nas, {'Range': f'bytes=0-{cap - 1}'}),
        method='GET',
    )
    opener = _webdav_opener(nas)
    with opener.open(req, timeout=timeout) as resp:
        buf = bytearray()
        while len(buf) < cap:
            chunk = resp.read(min(65536, cap - len(buf)))
            if not chunk:
                break
            buf.extend(chunk)
        return bytes(buf)


def _smb_nt_status(exc: BaseException) -> int:
    for name in ('ntstatus', 'status'):
        val = getattr(exc, name, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return 0


def _smb_friendly_error(exc: BaseException, share: str = '') -> PhotoError:
    if isinstance(exc, PhotoError):
        return exc
    st = _smb_nt_status(exc)
    txt = str(exc)
    low = txt.lower()
    if st in (0xC000006D, 0xC000006E, 0xC0000072, 0xC0000022) or 'logon_failure' in low or 'access_denied' in low:
        return PhotoError('SMB 登录失败，请检查账号、密码或该账号对共享文件夹的读取权限', 401)
    if st == 0xC00000CC or 'bad_network_name' in low:
        return PhotoError(f'SMB 共享名「{share}」不存在，请填写共享文件夹名（如 photo，不要填 /volume1/photo）', 404)
    if st in (0xC0000034, 0xC000003A) or isinstance(exc, FileNotFoundError) or 'object_name_not_found' in low or 'object_path_not_found' in low:
        return PhotoError('SMB 子目录不存在；若照片就在共享根目录，请将子目录路径填为 /', 404)
    if isinstance(exc, (TimeoutError, socket.timeout)) or 'timed out' in low or 'timeout' in low:
        return PhotoError('连接 NAS SMB 超时，请检查局域网 IP、445 端口与 NAS 是否已开启 SMB2/SMB3', 502)
    if isinstance(exc, ConnectionRefusedError) or 'connection refused' in low:
        return PhotoError('NAS 拒绝了 445 端口连接，请在 NAS 设置中开启 SMB 服务', 502)
    return PhotoError(f'无法连接 SMB 共享：{txt[:160]}', 502)


def _smb_connect(smb: Any, nas: dict[str, Any], host: str, port: int, share: str, timeout: float, cache: dict) -> None:
    user = str(nas.get('username') or '').strip()
    pw = str(nas.get('password') or '') if user else ''
    session = smb.register_session(
        host,
        username=user or 'Guest',
        password=pw,
        port=port,
        connection_timeout=max(3.0, min(15.0, float(timeout))),
        connection_cache=cache,
        require_signing=bool(user),
    )
    if getattr(session, 'signing_key', None) is None:
        share_path = _smb_unc(host, share)
        share_low = share_path.lower()
        tct = getattr(session, 'tree_connect_table', None)
        already = False
        if isinstance(tct, dict):
            with contextlib.suppress(RuntimeError):
                already = any(str(getattr(t, 'share_name', '') or '').lower() == share_low for t in list(tct.values()))
        if not already:
            from smbprotocol.tree import TreeConnect  # type: ignore
            TreeConnect(session, share_path).connect(require_secure_negotiate=False)


def _smb_scan_dir(
    smb: Any,
    unc_dir: str,
    rel_prefix: str,
    cache: dict,
    *,
    port: int = 445,
    max_depth: int = 2,
    max_items: int = 300,
) -> tuple[list[tuple[str, str, str, int]], int]:
    """Scan SMB folder via SMB2/3 scandir. Returns ([(unc_path, rel_key, name, size)], top_dir_count)."""
    found: list[tuple[str, str, str, int]] = []
    queue: list[tuple[str, str, int]] = [(unc_dir, rel_prefix, 0)]
    seen_dirs = 0
    top_dir_cnt = 0
    while queue and len(found) < max_items * 2 and seen_dirs < 40:
        cur_unc, cur_rel, depth = queue.pop(0)
        seen_dirs += 1
        try:
            entries = list(smb.scandir(cur_unc, port=port, connection_cache=cache))
        except Exception:
            if depth == 0:
                raise
            _SCAN_TRUNCATED.value = True
            continue
        for entry in entries:
            name = str(getattr(entry, 'name', '') or '').strip()
            if not name or name in ('.', '..') or name.startswith('.'):
                continue
            low = name.lower()
            if low in _SMB_SKIP_DIRS or low == 'thumbs.db':
                continue
            try:
                st = entry.stat(follow_symlinks=False)
            except Exception:
                continue
            attrs = getattr(st, 'st_file_attributes', 0) or 0
            if attrs & 0x0400:  # FILE_ATTRIBUTE_REPARSE_POINT
                continue
            is_d = stat.S_ISDIR(st.st_mode)
            child_rel = f'{cur_rel}/{name}' if cur_rel else name
            child_unc = f'{cur_unc}\\{name}'
            if is_d:
                if depth == 0:
                    top_dir_cnt += 1
                if depth < max_depth:
                    queue.append((child_unc, child_rel, depth + 1))
                else:
                    _SCAN_TRUNCATED.value = True
            elif Path(name).suffix.lower() in VALID_IMAGE_EXTS:
                size = max(0, int(getattr(st, 'st_size', 0) or 0))
                found.append((child_unc, child_rel, name, size))
                if len(found) >= max_items * 2:
                    _SCAN_TRUNCATED.value = True
                    break
    found.sort(key=lambda it: it[1].lower())
    if queue or len(found) > max_items:
        _SCAN_TRUNCATED.value = True
    return found[:max_items], top_dir_cnt


def _smb_read_file(smb: Any, unc_path: str, cache: dict, *, port: int = 445) -> bytes:
    buf = bytearray()
    with smb.open_file(unc_path, mode='rb', buffering=0, port=port, connection_cache=cache) as fp:
        while True:
            chunk = fp.read(256 * 1024)
            if not chunk:
                break
            buf.extend(chunk)
            if len(buf) > MAX_RAW_UPLOAD_BYTES:
                raise PhotoError(f'远程图片超过 {MAX_RAW_UPLOAD_BYTES // (1024 * 1024)}MB，已跳过', 413)
    return bytes(buf)


def _smb_read_head(smb: Any, unc_path: str, cache: dict, *, port: int = 445, max_bytes: int = HEADER_PROBE_BYTES) -> bytes:
    cap = max(4096, min(262144, int(max_bytes)))
    buf = bytearray()
    with smb.open_file(unc_path, mode='rb', buffering=0, port=port, connection_cache=cache) as fp:
        while len(buf) < cap:
            chunk = fp.read(min(65536, cap - len(buf)))
            if not chunk:
                break
            buf.extend(chunk)
    return bytes(buf)


def _smb_test_folder(nas: dict[str, Any], timeout: float = 10.0) -> tuple[int, int]:
    host, port, share, sub_parts = _parse_smb_target(nas)
    smb = _import_smbclient()
    cache: dict = {}
    try:
        _smb_connect(smb, nas, host, port, share, timeout, cache)
        root_unc = _smb_unc(host, share, sub_parts)
        files, dir_cnt = _smb_scan_dir(smb, root_unc, '', cache, port=port, max_depth=0, max_items=500)
        return len(files), dir_cnt
    except Exception as exc:
        raise _smb_friendly_error(exc, share) from None
    finally:
        with contextlib.suppress(Exception):
            smb.reset_connection_cache(fail_on_error=False, connection_cache=cache)


def _smb_pool_read(unc_path: str, nas: dict[str, Any], timeout: float = 12.0, *, max_bytes: int = 0) -> bytes:
    """Read an SMB2/3 file (or its leading max_bytes header) using a short-lived idle-reaped session pool."""
    global _SMB_POOL_SIG, _SMB_POOL_CACHE, _SMB_POOL_LAST_AT
    host, port, share, _ = _parse_smb_target(nas)
    smb = _import_smbclient()
    user = str(nas.get('username') or '').strip()
    pw = str(nas.get('password') or '') if user else ''
    pw_hash = hashlib.sha256(pw.encode('utf-8')).hexdigest()[:16]
    sig = (host, port, share, user, pw_hash)

    with _SMB_IO_LOCK:
        for attempt in range(2):
            with _SMB_POOL_LOCK:
                if _SMB_POOL_SIG != sig:
                    old = _SMB_POOL_CACHE
                    _SMB_POOL_CACHE = {}
                    _SMB_POOL_SIG = sig
                else:
                    old = None
                cache = _SMB_POOL_CACHE
                _SMB_POOL_LAST_AT = time.monotonic()
                _schedule_smb_reaper_locked()
            if old:
                with contextlib.suppress(Exception):
                    smb.reset_connection_cache(fail_on_error=False, connection_cache=old)
            try:
                if not cache:
                    _smb_connect(smb, nas, host, port, share, timeout, cache)
                if max_bytes > 0:
                    raw = _smb_read_head(smb, unc_path, cache, port=port, max_bytes=max_bytes)
                else:
                    raw = _smb_read_file(smb, unc_path, cache, port=port)
                with _SMB_POOL_LOCK:
                    _SMB_POOL_LAST_AT = time.monotonic()
                    _schedule_smb_reaper_locked()
                return raw
            except Exception as exc:
                _clear_smb_pool_locked_io()
                st_code = _smb_nt_status(exc)
                low_err = str(exc).lower()
                no_retry = (
                    isinstance(exc, (PhotoError, FileNotFoundError, PermissionError, TimeoutError, socket.timeout, ConnectionRefusedError))
                    or st_code in (0xC000006D, 0xC000006E, 0xC0000072, 0xC0000022, 0xC00000CC, 0xC0000034, 0xC000003A)
                    or any(k in low_err for k in ('logon_failure', 'access_denied', 'bad_network_name', 'object_name_not_found', 'timed out', 'timeout', 'connection refused'))
                )
                if attempt == 0 and not no_retry:
                    continue
                raise _smb_friendly_error(exc, share) from None
    raise PhotoError('无法从 SMB 读取照片', 502)


def _validate_remote_ref_for_nas(ref: str, proto: str, nas: dict[str, Any]) -> None:
    """Verify remote_ref belongs to the currently configured & SSRF-validated NAS origin."""
    if not ref:
        raise PhotoError('远程照片路径缺失', 404)
    if proto == 'webdav':
        base_u = _build_webdav_base_url(nas)
        b_sp = urllib.parse.urlsplit(base_u)
        r_sp = urllib.parse.urlsplit(ref)
        b_port = b_sp.port or (443 if b_sp.scheme == 'https' else 80)
        r_port = r_sp.port or (443 if r_sp.scheme == 'https' else 80)
        if not r_sp.hostname or r_sp.scheme != b_sp.scheme or r_sp.hostname != b_sp.hostname or r_port != b_port:
            raise PhotoError('远程照片地址与当前 NAS 配置不匹配，请重新刷新 NAS 列表', 409)
        _assert_safe_nas_host(r_sp.hostname)
    else:
        host, _port, share, _ = _parse_smb_target(nas)
        expected_prefix = f'\\\\{host}\\{share}\\'.lower()
        if not ref.lower().startswith(expected_prefix):
            raise PhotoError('远程照片地址与当前 SMB 共享不匹配，请重新刷新 NAS 列表', 409)


def _fetch_remote_into_ram(
    pid: str,
    photo_rec: dict[str, Any],
    nas: dict[str, Any],
    *,
    want_display: bool,
    root: Path | None = None,
    foreground: bool = False,
) -> tuple[bytes, str, dict[str, Any]]:
    """Fetch & transcode one NAS-streamed photo into RAM rolling LRU cache (0 bytes on disk)."""
    global _FG_FETCH_COUNT
    ik = (pid, 'd' if want_display else 't')
    while True:
        with _RAM_LOCK:
            if want_display and pid in _RAM_DISPLAY:
                _RAM_DISPLAY.move_to_end(pid)
                hit = _RAM_DISPLAY[pid]
                return hit['bytes'], hit['etag'], dict(_RAM_META.get(pid) or {})
            if not want_display and pid in _RAM_THUMB:
                _RAM_THUMB.move_to_end(pid)
                hit = _RAM_THUMB[pid]
                return hit['bytes'], hit['etag'], dict(_RAM_META.get(pid) or {})
            ev = _INFLIGHT.get(ik)
            # If display fetch is already in flight and we want thumb, display populates BOTH!
            if ev is None and not want_display:
                ev = _INFLIGHT.get((pid, 'd'))
            if ev is None:
                ev = threading.Event()
                _INFLIGHT[ik] = ev
                break
        if not ev.wait(timeout=25.0):
            raise PhotoError('NAS 读取繁忙，请稍候重试', 504)
        # Re-loop to check cache (or cleanly claim ownership if previous fetch failed)
        with _RAM_LOCK:
            src_map = _RAM_DISPLAY if want_display else _RAM_THUMB
            if pid in src_map:
                src_map.move_to_end(pid)
                hit = src_map[pid]
                return hit['bytes'], hit['etag'], dict(_RAM_META.get(pid) or {})
            if _INFLIGHT.get(ik) is None:
                ev = threading.Event()
                _INFLIGHT[ik] = ev
                break

    if foreground:
        with _FG_FETCH_LOCK:
            _FG_FETCH_COUNT += 1
    try:
        ref = str(photo_rec.get('remote_ref') or '')
        proto = str(photo_rec.get('remote_proto') or nas.get('protocol') or 'smb')
        _validate_remote_ref_for_nas(ref, proto, nas)
        if proto == 'webdav':
            raw = _webdav_download(ref, nas, timeout=16.0)
        else:
            raw = _smb_pool_read(ref, nas, timeout=12.0)

        disp_bytes, thumb_bytes, w, h, ori, bg_color, exif_taken = _transcode_photo_bytes(
            raw, fast_stream=True, thumb_only=(not want_display)
        )
        taken_at = '' if photo_rec.get('taken_at_cleared') else str(photo_rec.get('taken_at') or exif_taken or _extract_date_from_name(photo_rec.get('name', '')))
        meta = {
            'w': w,
            'h': h,
            'orientation': ori,
            'bg_color': bg_color,
            'taken_at': taken_at,
        }
        disp_etag = f'"rd-{pid}-{len(disp_bytes):x}"'
        thumb_etag = f'"rt-{pid}-{len(thumb_bytes):x}"'
        with _RAM_LOCK:
            if len(_RAM_META) > MAX_STREAM_PHOTOS + 200:
                for k in list(_RAM_META.keys())[:200]:
                    _RAM_META.pop(k, None)
            prev_m = _RAM_META.get(pid)
            if not want_display and isinstance(prev_m, dict) and prev_m.get('orientation') == ori:
                pw, ph_v = int(prev_m.get('w') or 0), int(prev_m.get('h') or 0)
                if max(pw, ph_v) > max(w, h):
                    meta['w'] = pw
                    meta['h'] = ph_v
            _RAM_META[pid] = meta
            if want_display and disp_bytes:
                _RAM_DISPLAY[pid] = {'bytes': disp_bytes, 'etag': disp_etag, 'ts': time.monotonic()}
                _RAM_DISPLAY.move_to_end(pid)
                while len(_RAM_DISPLAY) > RAM_DISPLAY_WINDOW:
                    _RAM_DISPLAY.popitem(last=False)
            if thumb_bytes:
                _RAM_THUMB[pid] = {'bytes': thumb_bytes, 'etag': thumb_etag, 'ts': time.monotonic()}
                _RAM_THUMB.move_to_end(pid)
                while len(_RAM_THUMB) > RAM_THUMB_WINDOW:
                    _RAM_THUMB.popitem(last=False)
        if root is not None:
            _persist_meta_entry(root, pid, meta, preserve_larger_dims=(not want_display))
        _reset_bg_nas_backoff()
        if want_display:
            return disp_bytes, disp_etag, meta
        return thumb_bytes, thumb_etag, meta
    finally:
        if foreground:
            with _FG_FETCH_LOCK:
                _FG_FETCH_COUNT = max(0, _FG_FETCH_COUNT - 1)
        with _RAM_LOCK:
            if _INFLIGHT.get(ik) is ev:
                _INFLIGHT.pop(ik, None)
        ev.set()


def load_photo_media(
    pid: str,
    *,
    thumb: bool = False,
    home_state: Path | None = None,
) -> tuple[bytes, str, dict[str, Any], bool] | None:
    """Return (webp_bytes, etag, meta_dict, is_remote) for either a local disk or NAS-streamed photo."""
    clean_id = str(pid or '').strip().lower()
    if not PHOTO_ID_RE.fullmatch(clean_id):
        return None
    # 1. Fast path: local disk WebP
    local_fp = resolve_photo_file(clean_id, thumb=thumb, home_state=home_state)
    if local_fp is not None:
        try:
            st = local_fp.stat()
            etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
            return local_fp.read_bytes(), etag, {}, False
        except FileNotFoundError:
            pass

    # 2. Fast path: RAM rolling cache hit (validated against index.json & meta_cache.json mtime)
    root = photos_root(home_state)
    _sync_meta_cache_from_disk(root)
    _sync_ram_cache_with_index(root)
    with _RAM_LOCK:
        src_map = _RAM_THUMB if thumb else _RAM_DISPLAY
        if clean_id in src_map:
            src_map.move_to_end(clean_id)
            hit = src_map[clean_id]
            return hit['bytes'], hit['etag'], dict(_RAM_META.get(clean_id) or {}), True

    # 3. Lookup remote stream record in index.json
    data = _read_index_unlocked(root)
    rec = next((p for p in data['photos'] if p['id'] == clean_id), None)
    if rec is None or not rec.get('remote_ref'):
        return None
    webp_bytes, etag, meta = _fetch_remote_into_ram(
        clean_id, rec, data['nas'], want_display=(not thumb), root=root, foreground=True
    )
    return webp_bytes, etag, meta, True


def _wait_if_fg_active(max_wait: float = 1.5) -> None:
    deadline = time.monotonic() + max_wait
    while time.monotonic() < deadline:
        with _FG_FETCH_LOCK:
            if _FG_FETCH_COUNT <= 0:
                return
        time.sleep(0.08)


def _probe_remote_meta_once(pid: str, photo_rec: dict[str, Any], nas: dict[str, Any], root: Path) -> dict[str, Any] | None:
    """Quickly fetch only <=128 KB header of a remote photo to discover orientation/dimensions for smart collage."""
    ref = str(photo_rec.get('remote_ref') or '')
    proto = str(photo_rec.get('remote_proto') or nas.get('protocol') or 'smb')
    _validate_remote_ref_for_nas(ref, proto, nas)
    if proto == 'webdav':
        head = _webdav_download_head(ref, nas, max_bytes=HEADER_PROBE_BYTES, timeout=8.0)
    else:
        head = _smb_pool_read(ref, nas, timeout=8.0, max_bytes=HEADER_PROBE_BYTES)
    probed = _probe_image_header_meta(head, fallback_name=str(photo_rec.get('name') or ''))
    if not probed:
        return None
    if photo_rec.get('taken_at_cleared'):
        probed['taken_at'] = ''
    elif photo_rec.get('taken_at'):
        probed['taken_at'] = str(photo_rec['taken_at'])
    with _RAM_LOCK:
        prev = _RAM_META.get(pid)
        if isinstance(prev, dict) and prev.get('orientation') in ('landscape', 'portrait', 'square'):
            return dict(prev)
        if len(_RAM_META) > MAX_STREAM_PHOTOS + 200:
            for k in list(_RAM_META.keys())[:200]:
                _RAM_META.pop(k, None)
        _RAM_META[pid] = dict(probed)
    _persist_meta_entry(root, pid, probed, preserve_larger_dims=True)
    _reset_bg_nas_backoff()
    return probed


def _meta_probe_worker_loop() -> None:
    while True:
        with _META_PROBE_COND:
            while not _META_PROBE_BATCH:
                _META_PROBE_COND.wait(timeout=30.0)
                if not _META_PROBE_BATCH:
                    continue
            if _bg_nas_backoff_active():
                _META_PROBE_BATCH.clear()
                continue
            pid, hs = _META_PROBE_BATCH.pop(0)
        try:
            _wait_if_fg_active(2.0)
            if _bg_nas_backoff_active():
                continue
            root = photos_root(hs)
            _sync_meta_cache_from_disk(root)
            with _RAM_LOCK:
                cur_m = _RAM_META.get(pid)
                known = bool(isinstance(cur_m, dict) and cur_m.get('orientation') in ('landscape', 'portrait', 'square'))
            if known:
                continue
            now_m = time.monotonic()
            with _META_PROBE_COND:
                fail_at = _META_PROBE_FAILED.get(pid, 0.0)
            if fail_at and (now_m - fail_at) < 300.0:
                continue
            data = _read_index_unlocked(root)
            rec = next((p for p in data['photos'] if p['id'] == pid), None)
            if rec is None or not rec.get('remote_ref'):
                continue
            res = _probe_remote_meta_once(pid, rec, data['nas'], root)
            if res is None:
                with _META_PROBE_COND:
                    if len(_META_PROBE_FAILED) > 1000:
                        _META_PROBE_FAILED.clear()
                    _META_PROBE_FAILED[pid] = time.monotonic()
        except Exception as exc:
            tripped = _trip_bg_nas_backoff(exc)
            with _META_PROBE_COND:
                if tripped > 0:
                    _META_PROBE_BATCH.clear()
                else:
                    if len(_META_PROBE_FAILED) > 1000:
                        _META_PROBE_FAILED.clear()
                    _META_PROBE_FAILED[pid] = time.monotonic()
            LOG.debug('Photo meta probe skipped (%s): %s', pid, exc)
        time.sleep(0.02)


def queue_meta_probe(ids: list[str], *, home_state: Path | None = None) -> int:
    """Queue lightweight <=128 KB header probes for remote photos with unknown orientation."""
    global _META_PROBE_THREAD
    if not ids or _bg_nas_backoff_active():
        return 0
    clean: list[str] = []
    seen: set[str] = set()
    now_m = time.monotonic()
    with _RAM_LOCK:
        known_ids = {
            pid for pid, m in _RAM_META.items()
            if isinstance(m, dict) and m.get('orientation') in ('landscape', 'portrait', 'square')
        }
    with _META_PROBE_COND:
        for raw in ids[:META_PROBE_MAX_BATCH]:
            pid = str(raw or '').strip().lower()
            if not PHOTO_ID_RE.fullmatch(pid) or pid in seen or pid in known_ids:
                continue
            fail_at = _META_PROBE_FAILED.get(pid, 0.0)
            if fail_at and (now_m - fail_at) < 300.0:
                continue
            seen.add(pid)
            clean.append(pid)
        if not clean:
            return 0
        existing = {p for p, _ in _META_PROBE_BATCH}
        add_items = [(pid, home_state) for pid in clean if pid not in existing]
        if add_items:
            _META_PROBE_BATCH[:] = (add_items + _META_PROBE_BATCH)[:META_PROBE_MAX_BATCH]
        if _META_PROBE_THREAD is None or not _META_PROBE_THREAD.is_alive():
            _META_PROBE_THREAD = threading.Thread(
                target=_meta_probe_worker_loop, name='photo-meta-probe', daemon=True
            )
            _META_PROBE_THREAD.start()
        _META_PROBE_COND.notify_all()
        return len(add_items)


def _prefetch_worker_loop() -> None:
    while True:
        with _PREFETCH_COND:
            while not _PREFETCH_BATCH:
                _PREFETCH_COND.wait(timeout=30.0)
                if not _PREFETCH_BATCH:
                    continue
            if _bg_nas_backoff_active():
                _PREFETCH_BATCH.clear()
                continue
            pid, hs = _PREFETCH_BATCH.pop(0)
        try:
            _wait_if_fg_active(1.5)
            if _bg_nas_backoff_active():
                continue
            with _RAM_LOCK:
                already = pid in _RAM_DISPLAY
            if already:
                continue
            root = photos_root(hs)
            data = _read_index_unlocked(root)
            rec = next((p for p in data['photos'] if p['id'] == pid), None)
            if rec is None or not rec.get('remote_ref'):
                continue
            _fetch_remote_into_ram(pid, rec, data['nas'], want_display=True, root=root)
        except Exception as exc:
            if _trip_bg_nas_backoff(exc) > 0:
                with _PREFETCH_COND:
                    _PREFETCH_BATCH.clear()
            LOG.debug('Photo prefetch skipped (%s): %s', pid, exc)
        time.sleep(0.03)


def prefetch_photos(
    ids: list[str],
    *,
    home_state: Path | None = None,
    wait_first: bool = False,
    probe_unknown: bool = True,
) -> dict[str, Any]:
    """Queue up to PREFETCH_BATCH_SIZE upcoming NAS photos into RAM, probe unknown orientations, and return known meta."""
    global _PREFETCH_THREAD
    clean_ids: list[str] = []
    seen: set[str] = set()
    for raw in (ids or [])[:META_PROBE_MAX_BATCH]:
        pid = str(raw or '').strip().lower()
        if PHOTO_ID_RE.fullmatch(pid) and pid not in seen:
            seen.add(pid)
            clean_ids.append(pid)

    root = photos_root(home_state)
    _sync_meta_cache_from_disk(root)
    _sync_ram_cache_with_index(root)
    data = _read_index_unlocked(root)
    by_id = {p['id']: p for p in data['photos']}
    remote_ids = [pid for pid in clean_ids if pid in by_id and by_id[pid].get('remote_ref')]

    cached: list[str] = []
    queued: list[str] = []
    # Only the immediate lookahead slice needs full WebP display transcoding in RAM
    ram_targets = remote_ids[:PREFETCH_BATCH_SIZE + 2]
    with _RAM_LOCK:
        for pid in ram_targets:
            if pid in _RAM_DISPLAY:
                _RAM_DISPLAY.move_to_end(pid)
                cached.append(pid)
            else:
                queued.append(pid)

    if queued:
        if wait_first and not cached:
            # Synchronously warm only the 1st photo if explicitly requested (fast draft() decode)
            warm_now = queued[:1]
            queued = queued[1:]
            for pid in warm_now:
                try:
                    _fetch_remote_into_ram(pid, by_id[pid], data['nas'], want_display=True, root=root, foreground=True)
                    cached.append(pid)
                except Exception as exc:
                    LOG.debug('Warm prefetch failed (%s): %s', pid, exc)
        if queued and not _bg_nas_backoff_active():
            with _PREFETCH_COND:
                # Replace stale pending window with the latest requested lookahead batch
                _PREFETCH_BATCH[:] = [(pid, home_state) for pid in queued[:PREFETCH_BATCH_SIZE]]
                if _PREFETCH_THREAD is None or not _PREFETCH_THREAD.is_alive():
                    _PREFETCH_THREAD = threading.Thread(
                        target=_prefetch_worker_loop, name='photo-ram-prefetch', daemon=True
                    )
                    _PREFETCH_THREAD.start()
                _PREFETCH_COND.notify_all()

    meta_out: dict[str, dict[str, Any]] = {}
    unknown_remote: list[str] = []
    with _RAM_LOCK:
        for pid in clean_ids:
            m = _RAM_META.get(pid)
            if isinstance(m, dict):
                m_copy = dict(m)
                rec_p = by_id.get(pid)
                if isinstance(rec_p, dict) and rec_p.get('taken_at_cleared'):
                    m_copy['taken_at'] = ''
                meta_out[pid] = m_copy
                if pid in by_id and by_id[pid].get('remote_ref') and m_copy.get('orientation') not in ('landscape', 'portrait', 'square'):
                    unknown_remote.append(pid)
            elif pid in by_id and by_id[pid].get('remote_ref'):
                unknown_remote.append(pid)
    probed_queued = 0
    if probe_unknown and unknown_remote:
        # Probe unknown remote orientations quickly (<=128 KB headers) so smart collage works right away
        probed_queued = queue_meta_probe(unknown_remote, home_state=home_state)
    return {
        'ok': True,
        'cached': cached,
        'queued': queued[:PREFETCH_BATCH_SIZE],
        'probing': probed_queued,
        'unknown_count': len(unknown_remote),
        'meta': meta_out,
        'ram': ram_cache_stats(),
    }


def save_nas_config(patch: dict[str, Any], home_state: Path | None = None) -> dict[str, Any]:
    if not isinstance(patch, dict):
        raise PhotoError('NAS 参数格式无效')
    root = photos_root(home_state)
    with _index_lock(root):
        data = _read_index_unlocked(root)
        old_nas = data['nas']
        merged = dict(old_nas)
        for k in ('enabled', 'protocol', 'mode', 'host', 'share', 'path', 'username', 'album',
                  'auto_sync_hours', 'prune_missing', 'max_sync', 'tls_insecure'):
            if k in patch:
                merged[k] = patch[k]
        # Security: do not carry over old saved password if host, username, or protocol changed!
        host_changed = str(merged.get('host') or '').strip() != str(old_nas.get('host') or '').strip()
        user_changed = str(merged.get('username') or '').strip() != str(old_nas.get('username') or '').strip()
        proto_changed = str(merged.get('protocol') or '').strip().lower() != str(old_nas.get('protocol') or '').strip().lower()
        if patch.get('clear_password'):
            merged['password'] = ''
        elif isinstance(patch.get('password'), str) and patch['password'] != '':
            merged['password'] = patch['password']
        elif host_changed or user_changed or proto_changed:
            merged['password'] = ''
        norm = _normalize_nas(merged)
        if norm['host']:
            if norm['protocol'] == 'webdav':
                _build_webdav_base_url(norm)
            else:
                cleaned_h = norm['host']
                if cleaned_h.lower().startswith('smb://'):
                    cleaned_h = cleaned_h[6:]
                cleaned_h = cleaned_h.lstrip('\\/').replace('\\', '/')
                if norm['share'] or '/' in cleaned_h:
                    _parse_smb_target(norm)
                else:
                    try:
                        sp_h = urllib.parse.urlsplit('smb://' + cleaned_h)
                        _ = sp_h.port
                    except ValueError:
                        raise PhotoError('SMB 主机地址或端口无效') from None
                    if not sp_h.hostname:
                        raise PhotoError('SMB 主机地址无效')
                    _assert_safe_nas_host(sp_h.hostname)
        data['nas'] = norm
        _write_index_unlocked(root, data)
    _clear_smb_pool_nonblocking()
    _reset_bg_nas_backoff()
    with _META_PROBE_COND:
        _META_PROBE_FAILED.clear()
    return {'ok': True, 'nas': _redact_nas(norm)}


def test_nas_connection(patch: dict[str, Any] | None = None, home_state: Path | None = None) -> dict[str, Any]:
    root = photos_root(home_state)
    data = _read_index_unlocked(root)
    old_nas = data['nas']
    nas = dict(old_nas)
    if isinstance(patch, dict):
        for k in ('protocol', 'host', 'share', 'path', 'username', 'tls_insecure'):
            if k in patch:
                nas[k] = patch[k]
        host_changed = str(nas.get('host') or '').strip() != str(old_nas.get('host') or '').strip()
        user_changed = str(nas.get('username') or '').strip() != str(old_nas.get('username') or '').strip()
        proto_changed = str(nas.get('protocol') or '').strip().lower() != str(old_nas.get('protocol') or '').strip().lower()
        if isinstance(patch.get('password'), str) and patch['password'] != '':
            nas['password'] = patch['password']
        elif host_changed or user_changed or proto_changed:
            nas['password'] = ''
        nas = _normalize_nas(nas)
    if nas['protocol'] == 'webdav':
        url = _build_webdav_base_url(nas)
        entries = _webdav_propfind(url, nas, timeout=10.0)
        img_cnt = sum(1 for _, is_d, nm in entries if not is_d and Path(nm).suffix.lower() in VALID_IMAGE_EXTS)
        dir_cnt = sum(1 for _, is_d, _ in entries if is_d)
        return {
            'ok': True,
            'protocol': 'webdav',
            'image_count': img_cnt,
            'dir_count': dir_cnt,
            'message': f'WebDAV 连接成功：当前目录发现 {img_cnt} 张图片、{dir_cnt} 个子文件夹',
        }
    img_cnt, dir_cnt = _smb_test_folder(nas, timeout=10.0)
    return {
        'ok': True,
        'protocol': 'smb',
        'image_count': img_cnt,
        'dir_count': dir_cnt,
        'message': f'SMB (v2/v3) 连接成功：当前目录发现 {img_cnt} 张图片、{dir_cnt} 个子文件夹',
    }


def _collect_webdav_images(nas: dict[str, Any], max_items: int) -> list[tuple[str, str]]:
    root_url = _build_webdav_base_url(nas)
    queue_dirs: list[tuple[str, int]] = [(root_url, 0)]
    seen_dirs: set[str] = {root_url}
    found: list[tuple[str, str]] = []
    while queue_dirs and len(found) < max_items * 2:
        cur_url, depth = queue_dirs.pop(0)
        try:
            entries = _webdav_propfind(cur_url, nas, timeout=12.0)
        except Exception:
            if depth == 0:
                raise
            _SCAN_TRUNCATED.value = True
            continue
        entries.sort(key=lambda it: (it[1], it[2].lower()))
        for item_url, is_dir, name in entries:
            if is_dir:
                if depth < 2 and item_url not in seen_dirs and len(seen_dirs) < 30:
                    seen_dirs.add(item_url)
                    queue_dirs.append((item_url, depth + 1))
                elif item_url not in seen_dirs:
                    _SCAN_TRUNCATED.value = True
            elif Path(name).suffix.lower() in VALID_IMAGE_EXTS:
                found.append((item_url, name))
    if queue_dirs or len(found) > max_items:
        _SCAN_TRUNCATED.value = True
    return found[:max_items]


def sync_nas_blocking(
    home_state: Path | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    *,
    prefetch_after: bool = True,
    started_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Synchronize photos from configured NAS (WebDAV or SMB) with cross-process lock."""
    root = photos_root(home_state)
    _ensure_dirs(root)
    lock_path = root / '.sync.lock'
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(lock_fd)
        if started_event is not None:
            started_event.set()
        raise PhotoError('NAS 正在同步中，请稍候', 409) from None

    _set_sync_state(
        home_state,
        running=True, phase='connecting', scanned=0, added=0,
        skipped=0, pruned=0, failed=0, total=0,
        message='正在连接 NAS…', started_at=int(time.time()), finished_at=0, ok=None,
    )
    if started_event is not None:
        started_event.set()

    try:
        data = _read_index_unlocked(root)
        nas = data['nas']
        if not nas.get('host'):
            raise PhotoError('请先配置 NAS 地址再同步')
        proto = nas['protocol']
        mode = nas.get('mode', 'stream')
        max_sync = int(nas.get('max_sync') or 500)
        if mode == 'cache':
            max_sync = min(max_sync, MAX_PHOTOS)
        else:
            max_sync = min(max_sync, MAX_STREAM_PHOTOS)
        album_id = nas.get('album') or 'nas'

        smb_mod: Any = None
        smb_cache: dict | None = None
        smb_port = 445
        _SCAN_TRUNCATED.value = False
        try:
            if proto == 'webdav':
                remote_items: list[tuple[str, str, str, int]] = [
                    (u, u, nm, 0) for u, nm in _collect_webdav_images(nas, max_sync)
                ]
            else:
                host, port, share, sub_parts = _parse_smb_target(nas)
                smb_port = port
                smb_mod = _import_smbclient()
                smb_cache = {}
                try:
                    _smb_connect(smb_mod, nas, host, port, share, 12.0, smb_cache)
                    root_unc = _smb_unc(host, share, sub_parts)
                    scanned, _ = _smb_scan_dir(smb_mod, root_unc, '', smb_cache, port=port, max_depth=3, max_items=max_sync)
                except Exception as exc:
                    raise _smb_friendly_error(exc, share) from None
                base_key = f'smb://{host}:{port}/{share}/' + '/'.join(sub_parts)
                remote_items = [
                    (unc_p, f'{base_key}/{rel_k}', nm, sz)
                    for unc_p, rel_k, nm, sz in scanned
                ]
            scan_truncated = bool(getattr(_SCAN_TRUNCATED, 'value', False))

            if mode == 'stream':
                _set_sync_state(home_state, phase='syncing', total=len(remote_items), message=f'发现 {len(remote_items)} 张 NAS 照片，正在建立直连索引…')
                now_ts = int(time.time())
                added = skipped = converted = pruned = 0
                stream_ids_order: list[str] = []
                prefix = f'{proto}:'
                seen_remote_keys: set[str] = set()
                drop_ram: set[str] = set()
                unlink_disk_ids: set[str] = set()

                with _index_lock(root):
                    cur = _read_index_unlocked(root)
                    eff_album = _ensure_album_unlocked(cur, album_id, fallback_name='NAS 相册' if album_id == 'nas' else '')
                    by_sk = {p.get('source_key'): p for p in cur['photos'] if p.get('source_key')}
                    existing_ids = {p['id'] for p in cur['photos']}
                    new_entries: list[dict[str, Any]] = []

                    for idx, (remote_ref, key_src, name, sz_hint) in enumerate(remote_items, 1):
                        if sz_hint and sz_hint > MAX_RAW_UPLOAD_BYTES:
                            continue
                        skey = f'{proto}:' + hashlib.sha256(key_src.encode('utf-8')).hexdigest()[:24]
                        seen_remote_keys.add(skey)
                        clean_name = re.sub(r'[\r\n\x00/\\]+', '_', str(name or '').strip())[:80] or 'photo.jpg'
                        existing = by_sk.get(skey)
                        if existing is not None:
                            if not existing.get('remote_ref'):
                                if existing.get('pinned_local'):
                                    # Keep user's explicitly localized copy on disk; never overwrite album or unlink
                                    skipped += 1
                                    continue
                                unlink_disk_ids.add(existing['id'])
                                converted += 1
                            else:
                                skipped += 1
                            existing['remote_ref'] = remote_ref
                            existing['remote_proto'] = proto
                            existing['source'] = f'{proto}_stream'
                            existing['size_bytes'] = 0
                            if not existing.get('taken_at') and not existing.get('taken_at_cleared'):
                                existing['taken_at'] = _extract_date_from_name(clean_name)
                            stream_ids_order.append(existing['id'])
                            continue

                        pid = secrets.token_hex(6)
                        while pid in existing_ids:
                            pid = secrets.token_hex(6)
                        existing_ids.add(pid)
                        new_entries.append({
                            'id': pid,
                            'album': eff_album,
                            'name': clean_name,
                            'caption': '',
                            'taken_at': _extract_date_from_name(clean_name),
                            'uploaded_at': now_ts,
                            'w': 0,
                            'h': 0,
                            'orientation': 'unknown',
                            'bg_color': '#12151f',
                            'favorite': False,
                            'hidden': False,
                            'source': f'{proto}_stream',
                            'source_key': skey,
                            'size_bytes': 0,
                            'remote_ref': remote_ref,
                            'remote_proto': proto,
                        })
                        stream_ids_order.append(pid)
                        added += 1

                    if new_entries:
                        cur['photos'] = new_entries + cur['photos']

                    # Prune vanished remote_ref entries ONLY when scan was complete (never delete valid photos when truncated)
                    kept: list[dict[str, Any]] = []
                    for p in cur['photos']:
                        is_cross_proto_stream = bool(p.get('remote_ref')) and p.get('remote_proto') != proto
                        is_same_proto_stream = bool(p.get('remote_ref')) and p.get('remote_proto') == proto
                        is_stale_local_nas = (
                            not scan_truncated
                            and bool(nas.get('prune_missing'))
                            and not p.get('remote_ref')
                            and not p.get('pinned_local')
                            and p.get('source') in ('webdav', 'smb')
                            and str(p.get('source_key') or '').startswith(prefix)
                        )
                        if (is_cross_proto_stream or (not scan_truncated and is_same_proto_stream) or is_stale_local_nas) and p.get('source_key') not in seen_remote_keys:
                            pruned += 1
                            drop_ram.add(p['id'])
                            unlink_disk_ids.add(p['id'])
                        else:
                            kept.append(p)
                    cur['photos'] = kept

                    msg = f'直连索引已更新：共 {len(stream_ids_order)} 张（新增 {added}'
                    if converted:
                        msg += f'，释放本地缓存 {converted}'
                    if pruned:
                        msg += f'，移除失效 {pruned}'
                    msg += '），0 硬盘占用，滚动预缓前 5 张'

                    cur['nas']['last_sync_at'] = now_ts
                    cur['nas']['last_sync_ok'] = True
                    cur['nas']['last_sync_msg'] = msg[:200]
                    cur['nas']['last_sync_added'] = added
                    _write_index_unlocked(root, cur)

                for pid in unlink_disk_ids:
                    for sub in ('display', 'thumb'):
                        with contextlib.suppress(OSError):
                            (root / sub / f'{pid}.webp').unlink()
                if drop_ram:
                    _evict_ram_ids(drop_ram)
                    _prune_meta_cache(root, drop_ram)
                if prefetch_after and stream_ids_order:
                    with contextlib.suppress(Exception):
                        prefetch_photos(stream_ids_order[:META_PROBE_MAX_BATCH], home_state=home_state)
                _set_sync_state(
                    home_state,
                    running=False, phase='done', scanned=len(remote_items), added=added,
                    skipped=skipped, pruned=pruned, failed=0, ok=True, message=msg, finished_at=int(time.time()),
                )
                return get_sync_status(home_state)

            _set_sync_state(home_state, phase='syncing', total=len(remote_items), message=f'发现 {len(remote_items)} 张照片，开始增量同步到本地…')
            existing_local_keys = {
                p.get('source_key'): p['id']
                for p in data['photos']
                if p.get('source_key') and not p.get('remote_ref')
            }
            all_remote_keys = {
                f'{proto}:' + hashlib.sha256(key_src.encode('utf-8')).hexdigest()[:24]
                for _r_ref, key_src, _nm, _sz in remote_items
            }
            added = skipped = failed = 0
            quota_hit = False
            local_cnt_est = sum(1 for p in data['photos'] if not p.get('remote_ref'))
            local_used_est = sum(int(p.get('size_bytes') or 0) for p in data['photos'] if not p.get('remote_ref'))

            for idx, (remote_ref, key_src, name, sz_hint) in enumerate(remote_items, 1):
                skey = f'{proto}:' + hashlib.sha256(key_src.encode('utf-8')).hexdigest()[:24]
                if skey in existing_local_keys:
                    skipped += 1
                    if skipped == 1 or skipped % 20 == 0 or idx == len(remote_items):
                        _set_sync_state(home_state, scanned=idx, skipped=skipped, message=f'同步中 {idx}/{len(remote_items)}（新增 {added}，已存在 {skipped}）')
                    continue
                if local_cnt_est >= MAX_PHOTOS or local_used_est >= MAX_TOTAL_BYTES:
                    quota_hit = True
                    LOG.info('NAS cache sync stopped early (%s): local photo quota full (%d/%d)', name, local_cnt_est, MAX_PHOTOS)
                    break
                if sz_hint and sz_hint > MAX_RAW_UPLOAD_BYTES:
                    failed += 1
                    LOG.info('NAS photo skipped (%s): too large (%d bytes)', name, sz_hint)
                    continue
                try:
                    if proto == 'webdav':
                        raw = _webdav_download(remote_ref, nas)
                    else:
                        assert smb_mod is not None and smb_cache is not None
                        raw = _smb_read_file(smb_mod, remote_ref, smb_cache, port=smb_port)
                    rec_added = ingest_photo_bytes(
                        raw,
                        filename=name,
                        album=album_id,
                        source=proto,
                        source_key=skey,
                        home_state=home_state,
                    )
                    added += 1
                    local_cnt_est += 1
                    local_used_est += int(rec_added.get('size_bytes') or 0)
                except PhotoError as pe:
                    failed += 1
                    LOG.info('NAS photo skipped (%s): %s', name, pe.message)
                    if pe.status == 507:
                        quota_hit = True
                        break
                except Exception as exc:
                    failed += 1
                    LOG.info('NAS photo error (%s): %s', name, exc)
                _set_sync_state(
                    home_state,
                    scanned=idx, added=added, skipped=skipped, failed=failed,
                    message=f'同步中 {idx}/{len(remote_items)}（新增 {added}，跳过 {skipped}）',
                )
                if on_progress:
                    with contextlib.suppress(Exception):
                        on_progress(get_sync_status(home_state))
        finally:
            if smb_mod is not None and smb_cache is not None:
                with contextlib.suppress(Exception):
                    smb_mod.reset_connection_cache(fail_on_error=False, connection_cache=smb_cache)

        prefix = f'{proto}:'
        prune_local = bool(nas.get('prune_missing')) and not quota_hit and not scan_truncated
        drop_ids: list[str] = []
        with _index_lock(root):
            cur = _read_index_unlocked(root)
            kept_photos: list[dict[str, Any]] = []
            for p in cur['photos']:
                should_drop = False
                if p.get('remote_ref'):
                    # In cache mode, drop cross-protocol remote_ref always; drop same-protocol only on complete untruncated non-quota scan
                    if p.get('remote_proto') != proto or (not quota_hit and not scan_truncated and p.get('source_key') not in all_remote_keys):
                        should_drop = True
                elif (
                    prune_local
                    and not p.get('pinned_local')
                    and p.get('source') == proto
                    and str(p.get('source_key') or '').startswith(prefix)
                    and p['source_key'] not in all_remote_keys
                ):
                    should_drop = True
                if should_drop:
                    drop_ids.append(p['id'])
                else:
                    kept_photos.append(p)
            pruned = len(drop_ids)
            if pruned:
                cur['photos'] = kept_photos
            if quota_hit:
                msg = f'本地相册空间或数量已达上限（仅同步部分照片）：新增 {added} 张，已存在 {skipped} 张' + (f'，清理 {pruned} 张' if pruned else '')
            else:
                msg = f'同步完成：新增 {added} 张，已存在 {skipped} 张' + (f'，清理 {pruned} 张' if pruned else '') + (f'，跳过异常 {failed} 张' if failed else '')
            sync_ok = not quota_hit
            cur['nas']['last_sync_at'] = int(time.time())
            cur['nas']['last_sync_ok'] = sync_ok
            cur['nas']['last_sync_msg'] = msg[:200]
            cur['nas']['last_sync_added'] = added
            _write_index_unlocked(root, cur)
        if drop_ids:
            for pid in drop_ids:
                for sub in ('display', 'thumb'):
                    with contextlib.suppress(OSError):
                        (root / sub / f'{pid}.webp').unlink()
            drop_set = set(drop_ids)
            _evict_ram_ids(drop_set)
            _prune_meta_cache(root, drop_set)
        _set_sync_state(
            home_state,
            running=False, phase='done' if sync_ok else 'error',
            pruned=pruned, ok=sync_ok, message=msg, finished_at=int(time.time()),
        )
        return get_sync_status(home_state)
    except Exception as exc:
        err_msg = exc.message if isinstance(exc, PhotoError) else str(exc)
        with contextlib.suppress(Exception):
            with _index_lock(root):
                cur = _read_index_unlocked(root)
                cur['nas']['last_sync_at'] = int(time.time())
                cur['nas']['last_sync_ok'] = False
                cur['nas']['last_sync_msg'] = err_msg[:200]
                _write_index_unlocked(root, cur)
        _set_sync_state(home_state, running=False, phase='error', ok=False, message=err_msg[:200], finished_at=int(time.time()))
        if isinstance(exc, PhotoError):
            raise
        raise PhotoError(f'NAS 同步失败：{err_msg}', 502) from None
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(lock_fd)


def localize_photos(ids: list[str], home_state: Path | None = None) -> dict[str, Any]:
    """Download selected NAS-streamed photos into local screen-fitted upright WebP storage."""
    if not isinstance(ids, list) or not ids:
        raise PhotoError('请选择至少一张照片')
    target_ids = [str(x).strip().lower() for x in ids if PHOTO_ID_RE.fullmatch(str(x or '').strip().lower())]
    if not target_ids:
        raise PhotoError('照片 ID 无效')
    # Deduplicate while preserving order, cap per request so Admin stays responsive
    dedup_ids: list[str] = []
    seen: set[str] = set()
    for pid in target_ids:
        if pid not in seen:
            seen.add(pid)
            dedup_ids.append(pid)
    dedup_ids = dedup_ids[:60]

    root = photos_root(home_state)
    data = _read_index_unlocked(root)
    nas = data['nas']
    by_id = {p['id']: p for p in data['photos']}
    localized = 0
    skipped = 0
    failed = 0
    last_err = ''
    for pid in dedup_ids:
        rec = by_id.get(pid)
        if not rec:
            skipped += 1
            continue
        ref = str(rec.get('remote_ref') or '')
        if not ref:
            skipped += 1
            continue
        proto = str(rec.get('remote_proto') or nas.get('protocol') or 'smb')
        try:
            _validate_remote_ref_for_nas(ref, proto, nas)
            raw = _webdav_download(ref, nas, timeout=20.0) if proto == 'webdav' else _smb_pool_read(ref, nas, timeout=16.0)
            sk = str(rec.get('source_key') or f'{proto}:{ref}')[:320]
            ingest_photo_bytes(
                raw,
                filename=rec.get('name') or f'{pid}.jpg',
                album=rec.get('album') or 'default',
                caption=rec.get('caption') or '',
                source=proto,
                source_key=sk,
                pinned_local=True,
                require_existing_id=pid,
                home_state=home_state,
            )
            localized += 1
        except PhotoError as exc:
            if exc.status == 507:
                raise
            if exc.status == 404:
                skipped += 1
                continue
            failed += 1
            last_err = exc.message
        except Exception as exc:
            failed += 1
            last_err = str(exc)

    if localized == 0 and failed > 0:
        raise PhotoError(f'移入本地失败：{last_err or "无法从 NAS 读取照片"}', 502)
    return {
        'ok': True,
        'localized': localized,
        'skipped': skipped,
        'failed': failed,
        **list_library(home_state),
    }


def _iter_local_inbox_candidates(root: Path) -> list[tuple[Path, str, str]]:
    """Return list of (raw_image_path, album_id_hint, album_name_hint) found in `photos/import/` or dropped in `photos/`."""
    out: list[tuple[Path, str, str]] = []
    # 1. Dedicated drop-box `photos/import/` (direct files + 1-level subfolders)
    imp = root / 'import'
    if imp.is_dir() and not imp.is_symlink():
        try:
            with os.scandir(imp) as it:
                for ent in it:
                    if ent.name.startswith('.') or ent.is_symlink():
                        continue
                    p = Path(ent.path)
                    if ent.is_file(follow_symlinks=False):
                        if p.suffix.lower() in VALID_IMAGE_EXTS:
                            out.append((p, 'default', ''))
                    elif ent.is_dir(follow_symlinks=False):
                        sub_name = str(ent.name).strip()[:24]
                        sub_alb = 'imp_' + hashlib.sha256(sub_name.encode('utf-8')).hexdigest()[:10] if sub_name else 'default'
                        try:
                            with os.scandir(p) as sub_it:
                                for sub_ent in sub_it:
                                    if sub_ent.name.startswith('.') or sub_ent.is_symlink():
                                        continue
                                    sp = Path(sub_ent.path)
                                    if sub_ent.is_file(follow_symlinks=False) and sp.suffix.lower() in VALID_IMAGE_EXTS:
                                        out.append((sp, sub_alb, sub_name))
                        except OSError:
                            pass
        except OSError:
            pass
    # 2. Stray raw images copied directly into `photos/` root (never touches `display/`, `thumb/`, or JSON)
    if root.is_dir() and not root.is_symlink():
        try:
            with os.scandir(root) as it:
                for ent in it:
                    if ent.name.startswith('.') or ent.is_symlink() or not ent.is_file(follow_symlinks=False):
                        continue
                    p = Path(ent.path)
                    if p.suffix.lower() in VALID_IMAGE_EXTS:
                        out.append((p, 'default', ''))
        except OSError:
            pass
    return out


def has_local_inbox_files(home_state: Path | None = None) -> bool:
    return bool(_iter_local_inbox_candidates(photos_root(home_state)))


def _quarantine_inbox_file(root: Path, fp: Path) -> None:
    """Move unreadable/oversized inbox files into hidden `import/.failed/` so they never cause infinite retries."""
    qdir = root / 'import' / '.failed'
    with contextlib.suppress(OSError):
        qdir.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest = qdir / f'{int(time.time())}_{fp.name[:60]}'
        os.replace(fp, dest)


def ingest_local_inbox(home_state: Path | None = None, *, min_age_sec: float = 1.5, max_items: int = 40) -> dict[str, Any]:
    """Auto-transcode any raw images copied into `photos/import/` (or `photos/`) into screen-fitted upright WebP and remove originals."""
    root = photos_root(home_state)
    _ensure_dirs(root)
    cands = _iter_local_inbox_candidates(root)
    if not cands:
        return {'ok': True, 'imported': 0, 'failed': 0}

    lp = root / '.inbox.lock'
    fd = os.open(lp, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return {'ok': True, 'imported': 0, 'failed': 0, 'busy': True}

    imported = 0
    failed = 0
    quota_full = False
    now = time.time()
    try:
        idx_snap = _read_index_unlocked(root)
        local_cnt = sum(1 for p in idx_snap['photos'] if not p.get('remote_ref'))
        used_bytes = sum(int(p.get('size_bytes') or 0) for p in idx_snap['photos'] if not p.get('remote_ref'))
        if local_cnt >= MAX_PHOTOS or used_bytes >= MAX_TOTAL_BYTES:
            return {'ok': True, 'imported': 0, 'failed': 0, 'quota_full': True}

        for fp, alb_hint, alb_name in _iter_local_inbox_candidates(root)[:max(1, int(max_items))]:
            try:
                if fp.is_symlink() or not fp.is_file():
                    continue
                st = fp.stat()
                now_f = time.time()
                eff_ts = st.st_ctime if st.st_mtime > now_f + 1.0 else st.st_mtime
                if min_age_sec > 0 and (now_f - eff_ts) < min_age_sec:
                    continue
                if st.st_size < 16 or st.st_size > MAX_RAW_UPLOAD_BYTES:
                    failed += 1
                    _quarantine_inbox_file(root, fp)
                    continue
                raw = fp.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()[:24]
                ingest_photo_bytes(
                    raw,
                    filename=fp.name,
                    album=alb_hint if ALBUM_ID_RE.fullmatch(alb_hint) else 'default',
                    album_name=alb_name,
                    source='import',
                    source_key=f'local:{digest}',
                    pinned_local=True,
                    home_state=home_state,
                )
                with contextlib.suppress(OSError):
                    fp.unlink()
                imported += 1
            except PhotoError as exc:
                if exc.status == 507:
                    quota_full = True
                    break
                failed += 1
                LOG.warning('Local photo inbox skipped %s: %s', fp.name, exc.message)
                _quarantine_inbox_file(root, fp)
            except Exception as exc:
                failed += 1
                LOG.warning('Local photo inbox skipped %s: %s', fp.name, exc)
                _quarantine_inbox_file(root, fp)

        # Clean up now-empty subfolders under import/
        imp = root / 'import'
        if imp.is_dir():
            with contextlib.suppress(OSError):
                with os.scandir(imp) as it:
                    for ent in it:
                        if ent.is_dir(follow_symlinks=False) and not ent.name.startswith('.'):
                            with contextlib.suppress(OSError):
                                Path(ent.path).rmdir()
        return {'ok': True, 'imported': imported, 'failed': failed, 'quota_full': quota_full}
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)


def optimize_existing_local_photos(home_state: Path | None = None) -> dict[str, Any]:
    """Re-optimize any existing oversized local WebP photos once in-place to match the native screen box & size target."""
    root = photos_root(home_state)
    if not (root / 'index.json').is_file():
        return {'ok': True, 'optimized': 0, 'saved_bytes': 0}

    data = _read_index_unlocked(root)
    size_trigger = int(DISPLAY_TARGET_BYTES * 1.5)
    targets = [
        p['id'] for p in data['photos']
        if not p.get('remote_ref') and int(p.get('opt_v') or 0) < 1 and (
            max(int(p.get('w') or 0), int(p.get('h') or 0)) > DISPLAY_MAX_LONG
            or min(int(p.get('w') or 0), int(p.get('h') or 0)) > DISPLAY_MAX_SHORT
            or int(p.get('size_bytes') or 0) > size_trigger
        )
    ]
    if not targets:
        return {'ok': True, 'optimized': 0, 'saved_bytes': 0}

    optimized = 0
    saved_bytes = 0
    for pid in targets:
        disp_p = resolve_photo_file(pid, thumb=False, home_state=home_state)
        if disp_p is None:
            continue
        try:
            old_disp = disp_p.read_bytes()
            old_th_p = resolve_photo_file(pid, thumb=True, home_state=home_state)
            old_total = len(old_disp) + (old_th_p.stat().st_size if old_th_p else 0)
            disp_b, thumb_b, w, h, ori, bg_color, _taken = _transcode_photo_bytes(old_disp)
            new_total = len(disp_b) + len(thumb_b)
            with _index_lock(root):
                cur = _read_index_unlocked(root)
                rec = next((x for x in cur['photos'] if x['id'] == pid and not x.get('remote_ref')), None)
                if rec is None:
                    continue
                dim_shrunk = (w < int(rec.get('w') or 0)) or (h < int(rec.get('h') or 0))
                if dim_shrunk or new_total < old_total:
                    _atomic_write_bytes(root / 'display' / f'{pid}.webp', disp_b)
                    _atomic_write_bytes(root / 'thumb' / f'{pid}.webp', thumb_b)
                    rec['w'] = w
                    rec['h'] = h
                    rec['orientation'] = ori
                    rec['bg_color'] = bg_color
                    rec['size_bytes'] = new_total
                    optimized += 1
                    saved_bytes += max(0, old_total - new_total)
                rec['opt_v'] = 1
                _write_index_unlocked(root, cur)
        except Exception as exc:
            LOG.debug('Optimize local photo %s skipped: %s', pid, exc)
    return {'ok': True, 'optimized': optimized, 'saved_bytes': saved_bytes}

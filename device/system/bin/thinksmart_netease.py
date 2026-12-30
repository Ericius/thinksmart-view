"""Standalone NetEase Cloud Music source engine & HTTP route registrars for ThinkSmart View.

Zero extra pip dependencies: uses device-preinstalled `cryptography` (AES-128-CBC),
stdlib RSA modular exponentiation, and `qrcode` for QR login PNG generation.
Forces direct domestic HTTP connections (bypasses local Clash/HTTP proxy) so overseas
proxy nodes never grey out domestic NetEase tracks.

Endpoint flow & anonymous search fallback ideas adapted from ThinkSmart HomeView
(https://github.com/eskimokk/thinksmart-homeview, MIT License,
Copyright (c) 2026 ThinkSmart HomeView Contributors).
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import logging
import os
import random
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

log = logging.getLogger('thinksmart-netease')

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    HAS_CRYPTO = True
except Exception:
    HAS_CRYPTO = False

try:
    import qrcode as _qrcode
    HAS_QRCODE = True
except Exception:
    _qrcode = None
    HAS_QRCODE = False

NETEASE_BASE = 'https://music.163.com'
_PRESET_KEY = b'0CoJUm6Qyw8W8jud'
_AES_IV = b'0102030405060708'
_RSA_PUB_EXP = 0x10001
_RSA_MODULUS = int(
    '00e0b509f6259df8642dbc35662901477df22677ec152b5ff68ace615bb7b725152b3ab17a876aea8a5aa76d2e417629'
    'ec4ee341f56135fccf695280104e0312ecbda92557c93870114af6c9d05c4f7f0c3685b7a46bee255932575cce10b424'
    'd813cfe4875d3e82047b97ddef52741d546b8e289dc6935b3ece0462db0a22b8e7',
    16,
)
_B62 = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
_UA = (
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
    'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
)
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_MAX_RESP_BYTES = 4 * 1024 * 1024
_ID_RE = re.compile(r'^\d{1,20}$')
_LRC_TIME_RE = re.compile(r'\[(\d{1,3}):(\d{1,2})(?:\.(\d{1,3}))?\]')
_COOKIE_BAD_RE = re.compile(r'[\r\n;\x00-\x1f]')
_OTHER_SRC_RE = re.compile(r'(?<![a-z0-9])(?:qq|nas|smb|navidrome|subsonic|fnos|fnmusic)(?![a-z0-9])|u盘|本地|本机|飞牛|群晖|共享文件夹|局域网')

VALID_QUALITIES = ('lossless', 'exhigh', 'higher', 'standard')
_QUALITY_ORDER = {
    'lossless': ('lossless', 'exhigh', 'higher', 'standard'),
    'exhigh': ('exhigh', 'higher', 'standard'),
    'higher': ('higher', 'standard'),
    'standard': ('standard',),
}
_QUALITY_LABELS = {
    'lossless': 'SQ 无损',
    'hires': 'Hi-Res',
    'exhigh': 'HQ 极高',
    'higher': '较高',
    'standard': '标准',
}
_TOPLIST_IDS = {
    '热歌': '3778678', '热歌榜': '3778678',
    '飙升': '19723756', '飙升榜': '19723756',
    '新歌': '3779629', '新歌榜': '3779629',
    '原创': '2884035', '原创榜': '2884035',
}
_RISK_CODES = frozenset({-460, -462, 405, 509})
_STATE_LOCK = threading.RLock()


def _cfg_dir() -> Path:
    return Path(os.environ.get('QQMUSIC_CFG_DIR', '/home/ubuntu/.config/thinksmart-qqmusic'))


def _config_path() -> Path:
    return _cfg_dir() / 'netease.json'


def _clean_cookie_pair(k: Any, v: Any) -> tuple[str, str]:
    ks = _COOKIE_BAD_RE.sub('', str(k or '').strip())[:64]
    vs = _COOKIE_BAD_RE.sub('', str(v or '').strip())[:2048]
    if not ks or not vs or '=' in ks:
        return '', ''
    return ks, vs


def _parse_user_obj(usr: Any) -> dict[str, Any] | None:
    if not isinstance(usr, dict) or not usr.get('user_id') or isinstance(usr.get('user_id'), bool):
        return None
    try:
        uid = int(usr['user_id'])
        vip = int(usr.get('vip_type') or 0) if not isinstance(usr.get('vip_type'), bool) else 0
    except (TypeError, ValueError):
        return None
    if uid <= 0:
        return None
    return {
        'user_id': uid,
        'nickname': str(usr.get('nickname') or '')[:64],
        'avatar': _https_cover(str(usr.get('avatar') or ''), 120),
        'vip_type': max(0, vip),
    }


def _pkcs7_pad(data: bytes, block_size: int = 16) -> bytes:
    pad = block_size - (len(data) % block_size)
    return data + bytes([pad]) * pad


def _aes_cbc_b64(plaintext: bytes, key: bytes) -> bytes:
    if not HAS_CRYPTO:
        raise RuntimeError('系统缺少 cryptography 加密库，无法连接网易云音乐')
    cipher = Cipher(algorithms.AES(key), modes.CBC(_AES_IV))
    enc = cipher.encryptor()
    ct = enc.update(_pkcs7_pad(plaintext)) + enc.finalize()
    return base64.b64encode(ct)


def weapi_encrypt(payload: dict[str, Any], *, secret_key: bytes | None = None) -> dict[str, str]:
    """Standard NetEase /weapi double-AES-128-CBC + unpadded RSA-1024 payload encryption."""
    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    sec = secret_key if (secret_key and len(secret_key) == 16) else ''.join(secrets.choice(_B62) for _ in range(16)).encode('ascii')
    first = _aes_cbc_b64(raw, _PRESET_KEY)
    params = _aes_cbc_b64(first, sec).decode('ascii')
    rev_int = int.from_bytes(sec[::-1], 'big')
    enc_int = pow(rev_int, _RSA_PUB_EXP, _RSA_MODULUS)
    enc_sec_key = f'{enc_int:0256x}'
    return {'params': params, 'encSecKey': enc_sec_key}


def _default_state() -> dict[str, Any]:
    return {
        'cookies': {},
        'user': None,
        'quality': 'exhigh',
        'skip_trial': False,
    }


def load_state() -> dict[str, Any]:
    with _STATE_LOCK:
        p = _config_path()
        st = _default_state()
        try:
            if p.is_symlink() or not p.is_file():
                return st
            raw = json.loads(p.read_text(encoding='utf-8'))
            if not isinstance(raw, dict):
                return st
            ck = raw.get('cookies')
            if isinstance(ck, dict):
                clean_ck: dict[str, str] = {}
                for k, v in ck.items():
                    if not isinstance(v, str):
                        continue
                    ks, vs = _clean_cookie_pair(k, v)
                    if ks and vs:
                        clean_ck[ks] = vs
                st['cookies'] = clean_ck
            st['user'] = _parse_user_obj(raw.get('user'))
            q = str(raw.get('quality') or 'exhigh').strip().lower()
            st['quality'] = q if q in VALID_QUALITIES else 'exhigh'
            st['skip_trial'] = bool(raw.get('skip_trial'))
        except Exception:
            return _default_state()
        return st


def save_state(st: dict[str, Any]) -> dict[str, Any]:
    with _STATE_LOCK:
        dst = _config_path()
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink():
            raise OSError('拒绝写入符号链接配置文件')
        raw_ck = st.get('cookies') if isinstance(st.get('cookies'), dict) else {}
        clean_ck: dict[str, str] = {}
        for k, v in raw_ck.items():
            ks, vs = _clean_cookie_pair(k, v)
            if ks and vs:
                clean_ck[ks] = vs
        clean = {
            'cookies': clean_ck,
            'user': _parse_user_obj(st.get('user')),
            'quality': st.get('quality') if st.get('quality') in VALID_QUALITIES else 'exhigh',
            'skip_trial': bool(st.get('skip_trial')),
        }
        tmp = dst.parent / f'.netease.{os.getpid()}.{threading.get_ident()}.tmp'
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(tmp, flags, 0o600)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(clean, f, ensure_ascii=False, indent=2)
                f.write('\n')
                f.flush()
                with contextlib.suppress(OSError):
                    os.fsync(f.fileno())
            with contextlib.suppress(OSError):
                os.chmod(tmp, 0o600)
            os.replace(tmp, dst)
        except Exception:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        return clean


def _https_cover(url: str, size: int = 500) -> str:
    s = str(url or '').strip()
    if not s:
        return ''
    if s.startswith('http://'):
        s = 'https://' + s[7:]
    if not s.startswith('https://'):
        return ''
    sp = urllib.parse.urlsplit(s)
    host = (sp.hostname or '').lower()
    if not (host == '126.net' or host.endswith('.126.net')):
        return ''
    base = s.split('?', 1)[0]
    return f'{base}?param={size}y{size}' if size > 0 else base


def _parse_set_cookies(headers) -> dict[str, str]:
    out: dict[str, str] = {}
    raw_list = headers.get_all('Set-Cookie') if hasattr(headers, 'get_all') else []
    for line in raw_list or ():
        first = str(line).split(';', 1)[0].strip()
        if '=' in first:
            k, v = first.split('=', 1)
            ks, vs = _clean_cookie_pair(k, v)
            if ks and vs:
                out[ks] = vs
    return out


def _post_weapi(path: str, payload: dict[str, Any], *, cookies: dict[str, str] | None = None, timeout: float = 8.0) -> tuple[dict[str, Any], dict[str, str]]:
    ck = {'os': 'pc', 'appver': '8.10.90'}
    if cookies:
        for k, v in cookies.items():
            ks, vs = _clean_cookie_pair(k, v)
            if ks and vs:
                ck[ks] = vs
    body_obj = dict(payload)
    csrf = ck.get('__csrf', '')
    if csrf:
        body_obj.setdefault('csrf_token', csrf)
    enc = weapi_encrypt(body_obj)
    form = urllib.parse.urlencode(enc).encode('ascii')
    qs = f'?csrf_token={urllib.parse.quote(csrf)}' if csrf else ''
    url = f'{NETEASE_BASE}{path}{qs}'
    cookie_hdr = '; '.join(f'{k}={v}' for k, v in ck.items() if v)
    headers = {
        'User-Agent': _UA,
        'Referer': 'https://music.163.com/',
        'Origin': 'https://music.163.com',
        'Content-Type': 'application/x-www-form-urlencoded',
        'Cookie': cookie_hdr,
    }
    req = urllib.request.Request(url, data=form, headers=headers, method='POST')
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read(_MAX_RESP_BYTES + 1)
            if len(raw) > _MAX_RESP_BYTES:
                raise RuntimeError('网易云返回数据过大')
            new_ck = _parse_set_cookies(resp.headers)
            data = json.loads(raw.decode('utf-8', 'replace')) if raw else {}
            if not isinstance(data, dict):
                data = {}
            return data, new_ck
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'网易云接口错误（HTTP {exc.code}）') from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f'无法连接网易云音乐：{exc.reason}') from None
    except TimeoutError:
        raise RuntimeError('连接网易云音乐超时') from None
    except ValueError:
        raise RuntimeError('网易云返回格式异常') from None


def _api_code(data: dict[str, Any]) -> int:
    raw = data.get('code')
    if raw is None or isinstance(raw, bool):
        return 200
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 200


def _check_api_code(data: dict[str, Any]) -> None:
    code = _api_code(data)
    if code == 200:
        return
    if code == 301:
        raise ValueError('网易云登录已过期，请重新扫码登录')
    if code in _RISK_CODES:
        raise RuntimeError('网易云触发安全风控或请求过频，请稍后再试')
    msg = str(data.get('message') or data.get('msg') or '').strip()
    raise RuntimeError(msg or f'网易云接口异常（code {code}）')


def format_track(raw: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    sid = raw.get('id')
    if sid is None or isinstance(sid, bool):
        return None
    sid_s = str(int(sid)) if str(sid).isdigit() else ''
    if not _ID_RE.fullmatch(sid_s):
        return None
    artists = raw.get('ar') or raw.get('artists') or []
    art_str = ' / '.join(str(a.get('name') or '').strip() for a in artists if isinstance(a, dict) and a.get('name')) or '未知歌手'
    al = raw.get('al') or raw.get('album') or {}
    if not isinstance(al, dict):
        al = {}
    pic = str(al.get('picUrl') or raw.get('picUrl') or '')
    dur_ms = raw.get('dt') or raw.get('duration') or 0
    try:
        dur_sec = max(0, int(round(float(dur_ms) / 1000.0)))
    except (TypeError, ValueError):
        dur_sec = 0
    fee = int(raw.get('fee') or 0) if str(raw.get('fee') or '0').isdigit() else 0
    return {
        'mid': f'ne:{sid_s}',
        'media_mid': sid_s,
        'netease_id': sid_s,
        'is_netease': True,
        'title': str(raw.get('name') or '未知歌曲').strip()[:300],
        'artist': art_str[:300],
        'album': str(al.get('name') or '').strip()[:300],
        'cover': _https_cover(pic, 500),
        'thumb': _https_cover(pic, 150),
        'duration': dur_sec,
        'vip': fee == 1,
        'source': '网易云音乐',
        'quality': '',
        'url': None,
        'is_local': False,
        'is_live': False,
        'is_subsonic': False,
        'subsonic_id': '',
    }


def _make_qr_data_url(text: str) -> str:
    if not HAS_QRCODE or _qrcode is None:
        return ''
    qr = _qrcode.QRCode(box_size=6, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def parse_lrc(text: str) -> list[dict[str, Any]]:
    """Parse LRC text into `[{'time': float, 'text': str}, ...]` matching qqmusic/home contract."""
    if not text or not isinstance(text, str):
        return []
    out: list[dict[str, Any]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matches = list(_LRC_TIME_RE.finditer(line))
        if not matches:
            continue
        lyric = _LRC_TIME_RE.sub('', line).strip()
        if not lyric:
            continue
        for m in matches:
            mm = int(m.group(1))
            ss = int(m.group(2))
            frac = m.group(3) or '0'
            ms = int(frac.ljust(3, '0')[:3])
            out.append({'time': round(mm * 60 + ss + ms / 1000.0, 2), 'text': lyric[:200]})
    out.sort(key=lambda x: x['time'])
    return out


class NetEaseClient:
    """Thread-safe NetEase Cloud Music client."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._like_uid = 0
        self._like_ids: set[int] = set()
        self._like_at = 0.0
        self._like_gen = 0

    def _clear_like_cache(self) -> None:
        with self._lock:
            self._like_uid = 0
            self._like_ids = set()
            self._like_at = 0.0
            self._like_gen += 1

    def is_logged_in(self) -> bool:
        st = load_state()
        return bool((st.get('cookies') or {}).get('MUSIC_U'))

    def is_online(self) -> bool:
        req = urllib.request.Request(f'{NETEASE_BASE}/', headers={'User-Agent': _UA}, method='HEAD')
        try:
            with _NO_PROXY_OPENER.open(req, timeout=3.0):
                return True
        except urllib.error.HTTPError:
            return True
        except Exception:
            return False

    def public_status(self) -> dict[str, Any]:
        st = load_state()
        logged = bool((st.get('cookies') or {}).get('MUSIC_U'))
        return {
            'has_crypto': HAS_CRYPTO,
            'logged_in': logged,
            'user': st.get('user') if logged else None,
            'quality': st.get('quality', 'exhigh'),
            'skip_trial': bool(st.get('skip_trial')),
        }

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, dict):
            raise ValueError('配置格式无效')
        with self._lock:
            st = load_state()
            if 'quality' in patch:
                q = str(patch['quality'] or '').strip().lower()
                if q not in VALID_QUALITIES:
                    raise ValueError('不支持的音质档位')
                st['quality'] = q
            if 'skip_trial' in patch:
                st['skip_trial'] = bool(patch['skip_trial'])
            save_state(st)
        return self.public_status()

    def logout(self) -> dict[str, Any]:
        with self._lock:
            st = load_state()
            st['cookies'] = {}
            st['user'] = None
            save_state(st)
            self._clear_like_cache()
        return self.public_status()

    def qr_create(self) -> dict[str, Any]:
        data, _ = _post_weapi('/weapi/login/qrcode/unikey', {'type': 1})
        key = str(data.get('unikey') or '').strip()
        if not key:
            raise RuntimeError('未能获取网易云登录二维码，请稍后重试')
        url = f'https://music.163.com/login?codekey={urllib.parse.quote(key)}'
        return {
            'key': key,
            'url': url,
            'qr_data_url': _make_qr_data_url(url),
        }

    def _fetch_account(self, cookies: dict[str, str]) -> dict[str, Any] | None:
        data, _ = _post_weapi('/weapi/w/nuser/account/get', {}, cookies=cookies)
        _check_api_code(data)
        prof = data.get('profile')
        acc = data.get('account') or {}
        if isinstance(prof, dict) and prof.get('userId'):
            return {
                'user_id': int(prof['userId']),
                'nickname': str(prof.get('nickname') or '网易云用户')[:64],
                'avatar': _https_cover(str(prof.get('avatarUrl') or ''), 120),
                'vip_type': int(acc.get('vipType') or prof.get('vipType') or 0),
            }
        return None

    def qr_check(self, key: str) -> dict[str, Any]:
        k = str(key or '').strip()
        if not k or len(k) > 128:
            raise ValueError('二维码 key 无效')
        data, new_ck = _post_weapi('/weapi/login/qrcode/client/login', {'type': 1, 'key': k})
        code = int(data.get('code') or 0)
        msg_map = {
            800: '二维码已过期，请刷新重试',
            801: '请用网易云音乐 APP 扫码登录',
            802: '已扫码，请在手机上点确认登录',
            803: '登录成功',
        }
        if code == 803:
            fresh = {ck: cv for ck, cv in new_ck.items() if ck and cv}
            if not fresh.get('MUSIC_U'):
                return {'code': 803, 'message': '登录凭证不完整，请刷新二维码重试', 'logged_in': False}
            # Fetch profile outside self._lock so slow HTTP doesn't stall settings/like calls.
            user = None
            with contextlib.suppress(Exception):
                user = self._fetch_account(fresh)
            with self._lock:
                st = load_state()
                st['cookies'] = fresh
                st['user'] = user
                save_state(st)
                self._clear_like_cache()
            return {
                'code': 803,
                'message': '登录成功',
                'logged_in': True,
                'user': load_state().get('user'),
            }
        return {
            'code': code,
            'message': msg_map.get(code, str(data.get('message') or '等待扫码')),
            'logged_in': False,
        }

    def _authed_cookies(self) -> tuple[dict[str, str], dict[str, Any]]:
        st = load_state()
        ck = st.get('cookies') or {}
        if not ck.get('MUSIC_U'):
            raise ValueError('网易云音乐尚未登录，请先扫码登录')
        return ck, st

    def _ensure_user(self, ck: dict[str, str], st: dict[str, Any]) -> dict[str, Any] | None:
        if isinstance(st.get('user'), dict) and st['user'].get('user_id'):
            return st['user']
        usr = self._fetch_account(ck)
        if usr:
            with self._lock:
                cur = load_state()
                cur['user'] = usr
                save_state(cur)
        return usr

    def get_daily_songs(self) -> list[dict[str, Any]]:
        ck, _ = self._authed_cookies()
        data, _ = _post_weapi('/weapi/v3/discovery/recommend/songs', {}, cookies=ck)
        _check_api_code(data)
        songs = (data.get('data') or {}).get('dailySongs') or data.get('recommend') or []
        return [t for s in songs[:40] if (t := format_track(s))]

    def get_personal_fm(self) -> list[dict[str, Any]]:
        ck, _ = self._authed_cookies()
        data, _ = _post_weapi('/weapi/v1/radio/get', {}, cookies=ck)
        _check_api_code(data)
        songs = data.get('data') or []
        return [t for s in songs[:20] if (t := format_track(s))]

    def get_user_playlists(self, limit: int = 24) -> list[dict[str, Any]]:
        ck, st = self._authed_cookies()
        usr = self._ensure_user(ck, st)
        if not usr:
            raise ValueError('网易云登录已失效，请重新扫码登录')
        data, _ = _post_weapi('/weapi/user/playlist', {'uid': str(usr['user_id']), 'limit': min(50, limit), 'offset': 0}, cookies=ck)
        _check_api_code(data)
        out = []
        for p in (data.get('playlist') or [])[:limit]:
            if not isinstance(p, dict) or not p.get('id'):
                continue
            out.append({
                'id': str(p['id']),
                'name': str(p.get('name') or '未命名歌单')[:80],
                'cover': _https_cover(str(p.get('coverImgUrl') or ''), 300),
                'count': int(p.get('trackCount') or 0),
                'subscribed': bool(p.get('subscribed')),
            })
        return out

    def get_top_playlists(self, limit: int = 12) -> list[dict[str, Any]]:
        st = load_state()
        data, _ = _post_weapi(
            '/weapi/playlist/list',
            {'cat': '全部', 'order': 'hot', 'limit': min(30, limit), 'offset': 0, 'total': True},
            cookies=st.get('cookies') or {},
        )
        _check_api_code(data)
        out = []
        for p in (data.get('playlists') or [])[:limit]:
            if not isinstance(p, dict) or not p.get('id'):
                continue
            out.append({
                'id': str(p['id']),
                'name': str(p.get('name') or '')[:80],
                'cover': _https_cover(str(p.get('coverImgUrl') or ''), 300),
                'count': int(p.get('trackCount') or 0),
            })
        return out

    def get_playlist_tracks(self, playlist_id: str, limit: int = 120) -> dict[str, Any]:
        pid = str(playlist_id or '').strip()
        if not _ID_RE.fullmatch(pid):
            raise ValueError('无效的网易云歌单 ID')
        st = load_state()
        ck = st.get('cookies') or {}
        data, _ = _post_weapi('/weapi/v6/playlist/detail', {'id': pid, 'n': min(200, limit), 's': 0}, cookies=ck)
        _check_api_code(data)
        pl = data.get('playlist') or {}
        if not isinstance(pl, dict):
            pl = {}
        by_id: dict[str, dict[str, Any]] = {}
        inline_order: list[str] = []
        for s in (pl.get('tracks') or [])[:limit]:
            t = format_track(s)
            if t and t['netease_id'] not in by_id:
                by_id[t['netease_id']] = t
                inline_order.append(t['netease_id'])
        wanted_ids: list[str] = []
        seen_w: set[str] = set()
        for x in (pl.get('trackIds') or [])[:limit]:
            if isinstance(x, dict) and x.get('id') is not None and not isinstance(x.get('id'), bool):
                sid = str(x['id']).strip()
                if _ID_RE.fullmatch(sid) and sid not in seen_w:
                    seen_w.add(sid)
                    wanted_ids.append(sid)
        missing = [sid for sid in wanted_ids if sid not in by_id]
        for start in range(0, len(missing), 100):
            chunk = missing[start:start + 100]
            c_param = json.dumps([{'id': int(i)} for i in chunk], separators=(',', ':'))
            det, _ = _post_weapi('/weapi/v3/song/detail', {'c': c_param}, cookies=ck)
            _check_api_code(det)
            for s in (det.get('songs') or []):
                t = format_track(s)
                if t and t['netease_id'] not in by_id:
                    by_id[t['netease_id']] = t
        order = wanted_ids if wanted_ids else inline_order
        tracks = [by_id[sid] for sid in order if sid in by_id][:limit]
        return {
            'playlist': {
                'id': pid,
                'name': str(pl.get('name') or '网易云歌单')[:80],
                'cover': _https_cover(str(pl.get('coverImgUrl') or ''), 300),
                'count': int(pl.get('trackCount') or len(tracks)),
            },
            'tracks': tracks,
        }

    def is_liked(self, song_id: str) -> bool | None:
        sid = str(song_id or '').strip()
        if sid.startswith('ne:'):
            sid = sid[3:]
        if not _ID_RE.fullmatch(sid):
            return False
        st = load_state()
        ck = st.get('cookies') or {}
        if not ck.get('MUSIC_U'):
            return False
        try:
            usr = self._ensure_user(ck, st)
            if not usr:
                return None
            uid = int(usr['user_id'])
            now = time.monotonic()
            with self._lock:
                if self._like_uid == uid and (now - self._like_at) < 60.0:
                    return int(sid) in self._like_ids
                gen = self._like_gen
            data, _ = _post_weapi('/weapi/song/like/get', {'uid': uid}, cookies=ck, timeout=5.0)
            _check_api_code(data)
            ids = {int(x) for x in (data.get('ids') or []) if str(x).isdigit()}
            with self._lock:
                if gen == self._like_gen:
                    self._like_uid = uid
                    self._like_ids = ids
                    self._like_at = time.monotonic()
                    return int(sid) in self._like_ids
                return int(sid) in self._like_ids if self._like_uid == uid else (int(sid) in ids)
        except Exception:
            return None

    def like_track(self, song_id: str, on: bool) -> dict[str, Any]:
        sid = str(song_id or '').strip()
        if sid.startswith('ne:'):
            sid = sid[3:]
        if not _ID_RE.fullmatch(sid):
            return {'ok': False, 'error': '无效的网易云歌曲 ID'}
        try:
            ck, _ = self._authed_cookies()
            data, _ = _post_weapi(
                '/weapi/song/like',
                {'trackId': int(sid), 'like': bool(on), 'alg': 'itembased', 'time': 25},
                cookies=ck,
                timeout=6.0,
            )
            _check_api_code(data)
            with self._lock:
                self._like_gen += 1
                if on:
                    self._like_ids.add(int(sid))
                else:
                    self._like_ids.discard(int(sid))
            return {
                'ok': True,
                'mid': f'ne:{sid}',
                'liked': bool(on),
                'message': '已加入网易云「我喜欢」' if on else '已从网易云「我喜欢」移除',
            }
        except (ValueError, RuntimeError) as exc:
            return {'ok': False, 'error': str(exc)}

    def search_songs(self, query: str, limit: int = 25, page: int = 1) -> list[dict[str, Any]]:
        q = str(query or '').strip()[:100]
        if not q:
            return []
        st = load_state()
        ck = st.get('cookies') or {}
        lim = max(1, min(50, int(limit or 25)))
        off = max(0, (max(1, int(page or 1)) - 1) * lim)
        songs: list[dict[str, Any]] = []
        need_legacy = False
        try:
            data, _ = _post_weapi('/weapi/cloudsearch/get/web', {'s': q, 'type': 1, 'limit': lim, 'offset': off}, cookies=ck)
            _check_api_code(data)
            res = data.get('result')
            if isinstance(res, dict):
                songs = res.get('songs') or []
                cnt = int(res.get('songCount') or 0) if str(res.get('songCount') or '0').isdigit() else 0
                if not songs and cnt > 0 and off < cnt:
                    need_legacy = True
            else:
                need_legacy = True
        except Exception:
            need_legacy = True
        if need_legacy:
            data2, _ = _post_weapi('/weapi/search/get', {'s': q, 'type': '1', 'limit': str(lim), 'offset': str(off)}, cookies=ck)
            _check_api_code(data2)
            legacy = (data2.get('result') or {}).get('songs') or []
            if legacy:
                ids = [int(s['id']) for s in legacy if isinstance(s, dict) and s.get('id') and str(s['id']).isdigit()][:lim]
                if ids:
                    c_param = json.dumps([{'id': i} for i in ids], separators=(',', ':'))
                    with contextlib.suppress(Exception):
                        det, _ = _post_weapi('/weapi/v3/song/detail', {'c': c_param}, cookies=ck)
                        if _api_code(det) == 200 and det.get('songs'):
                            songs = det['songs']
                if not songs:
                    songs = legacy
        return [t for s in songs[:lim] if (t := format_track(s))]

    def resolve_track_url(self, song_id: str) -> tuple[dict[str, Any] | None, str, bool]:
        """Resolve audio stream URL. Returns `(vk_dict_or_none, error_text, song_only)`.

        `song_only=True` tells the player engine to skip immediately to the next track
        (e.g. VIP/trial skipped or copyright unavailable) instead of retrying 5x over 20s.
        """
        sid = str(song_id or '').strip()
        if sid.startswith('ne:'):
            sid = sid[3:]
        if not _ID_RE.fullmatch(sid):
            return None, '无效的网易云歌曲 ID', True
        st = load_state()
        ck = st.get('cookies') or {}
        pref = st.get('quality', 'exhigh')
        skip_trial = bool(st.get('skip_trial'))
        levels = _QUALITY_ORDER.get(pref, ('exhigh', 'higher', 'standard'))
        saw_trial = False
        for lvl in levels:
            try:
                data, _ = _post_weapi(
                    '/weapi/song/enhance/player/url/v1',
                    {'ids': f'[{sid}]', 'level': lvl, 'encodeType': 'flac' if lvl == 'lossless' else 'mp3'},
                    cookies=ck,
                    timeout=6.0,
                )
            except RuntimeError as exc:
                return None, str(exc), False
            code = _api_code(data)
            if code == 301:
                return None, '网易云登录已过期，请重新扫码登录', False
            if code in _RISK_CODES:
                return None, '网易云触发安全风控或请求过频，请稍后再试', False
            arr = data.get('data') or []
            item = arr[0] if (isinstance(arr, list) and arr and isinstance(arr[0], dict)) else None
            if not item:
                continue
            url = str(item.get('url') or '').strip()
            if not url:
                continue
            trial_info = item.get('freeTrialInfo')
            is_trial = bool(trial_info)
            if is_trial and skip_trial:
                saw_trial = True
                break  # NetEase already returns highest allowed stream; lower levels remain trial.
            got_lvl = str(item.get('level') or lvl).lower()
            q_lbl = _QUALITY_LABELS.get(got_lvl, _QUALITY_LABELS.get(lvl, '标准'))
            res_vk: dict[str, Any] = {
                'url': url,
                'quality': '试听 30s' if is_trial else q_lbl,
                'source': '网易云音乐',
                '_url_ts': time.monotonic(),
                'headers': {'Referer': 'https://music.163.com/'},
                'trial': is_trial,
            }
            if is_trial:
                trial_dur = 30
                if isinstance(trial_info, dict):
                    try:
                        diff = int(round(float(trial_info.get('end', 30)) - float(trial_info.get('start', 0))))
                        if 5 <= diff <= 120:
                            trial_dur = diff
                    except (TypeError, ValueError):
                        pass
                res_vk['duration'] = trial_dur
            else:
                try:
                    t_ms = float(item.get('time') or 0)
                    if t_ms >= 5000:
                        res_vk['duration'] = max(1, int(round(t_ms / 1000.0)))
                except (TypeError, ValueError):
                    pass
            return res_vk, '', True
        if saw_trial:
            return None, '这首歌在网易云需要黑胶 VIP（已开启自动跳过试听）', True
        return None, '网易云未返回这首歌的播放地址（可能需要 VIP 或无版权）', True

    def get_lyrics(self, song_id: str) -> list[dict[str, Any]]:
        sid = str(song_id or '').strip()
        if sid.startswith('ne:'):
            sid = sid[3:]
        if not _ID_RE.fullmatch(sid):
            return []
        st = load_state()
        try:
            data, _ = _post_weapi('/weapi/song/lyric', {'id': sid, 'lv': -1, 'tv': -1}, cookies=st.get('cookies') or {}, timeout=5.0)
            lrc_txt = str((data.get('lrc') or {}).get('lyric') or '')
            return parse_lrc(lrc_txt)
        except Exception:
            return []

    def voice_play_query(self, engine: Any, raw_q: str, cleaned_q: str) -> dict[str, Any]:
        """Handle voice playback requests explicitly targeting NetEase Cloud Music."""
        q = re.sub(r'(?i)(?:用|在|从|去|播放|放|听|打开)?(?:网易云音乐|网易云|云音乐|netease)', '', cleaned_q or raw_q).strip()
        q = re.sub(r'^(?:里(?:面|边)?的?|上?的?|帮我|给我|请|随机|随便|播放|放|播|来|听|打开|搜|搜索|找|一首|首歌|首|一下)+', '', q).strip()
        q = q.strip(' ，。！？,.!?《》"\'“”')
        ql = q.lower()
        raw_l = str(raw_q or '').lower()
        shuffled = '随机' in raw_q or '随便' in raw_q
        explicit_song = any(k in raw_l for k in ('一首', '首歌', '歌曲', '单曲', '原唱', '翻唱'))

        if ql in ('关闭', '关掉', '停止', '暂停', '停掉', '别放了', '不听了'):
            return engine.control('pause')

        if ql in ('换一首', '下一首', '切歌', '换首歌'):
            return engine.control('next')

        if any(k in ql for k in ('每日推荐', '日推', '今日推荐')):
            try:
                tracks = self.get_daily_songs()
            except (ValueError, RuntimeError) as exc:
                return {'ok': False, 'error': str(exc)}
            if not tracks:
                return {'ok': False, 'error': '网易云每日推荐为空，请先扫码登录'}
            if shuffled:
                random.shuffle(tracks)
            return engine.play_tracks(tracks, 0)

        if (any(k in ql for k in ('私人fm', '私人漫游')) or (not explicit_song and ql in ('fm', '漫游'))):
            try:
                tracks = self.get_personal_fm()
            except (ValueError, RuntimeError) as exc:
                return {'ok': False, 'error': str(exc)}
            if not tracks:
                return {'ok': False, 'error': '未能拉取网易云私人 FM，请先扫码登录'}
            return engine.play_tracks(tracks, 0)

        if ql in _TOPLIST_IDS:
            try:
                tracks = self.get_playlist_tracks(_TOPLIST_IDS[ql], limit=50).get('tracks') or []
            except (ValueError, RuntimeError) as exc:
                return {'ok': False, 'error': str(exc)}
            if tracks:
                if shuffled:
                    random.shuffle(tracks)
                return engine.play_tracks(tracks, 0)
            return {'ok': False, 'error': f'未能拉取网易云「{q}」'}

        want_personal_fav = any(k in ql for k in ('我喜欢', '喜欢的歌', '红心', '收藏', '我的歌单'))
        want_any = ql in ('', '歌', '音乐', '歌曲', '随便', '随机', '点歌', '好听的歌')
        if want_personal_fav or want_any:
            if self.is_logged_in():
                try:
                    pls = self.get_user_playlists(limit=12)
                    if pls:
                        res_pl = self.get_playlist_tracks(pls[0]['id'], limit=80)
                        tracks = res_pl.get('tracks') or []
                        if tracks:
                            if shuffled or want_any:
                                random.shuffle(tracks)
                            return engine.play_tracks(tracks, 0)
                except (ValueError, RuntimeError):
                    pass
                try:
                    tracks = self.get_daily_songs()
                    if tracks:
                        if shuffled or want_any:
                            random.shuffle(tracks)
                        return engine.play_tracks(tracks, 0)
                except (ValueError, RuntimeError) as exc:
                    if want_personal_fav:
                        return {'ok': False, 'error': str(exc)}
            elif want_personal_fav:
                return {'ok': False, 'error': '网易云音乐尚未登录，请在管理后台「设置 → 音乐」或大屏「音乐 → 账号」里扫码登录'}
            try:
                tracks = self.get_playlist_tracks(_TOPLIST_IDS['热歌榜'], limit=50).get('tracks') or []
                if tracks:
                    random.shuffle(tracks)
                    return engine.play_tracks(tracks, 0)
            except (ValueError, RuntimeError) as exc:
                return {'ok': False, 'error': str(exc)}
            return {'ok': False, 'error': '网易云音乐尚未登录，请先扫码登录'}

        # Only look up user playlists when user mentions "歌单" (avoid extra round-trip & substring hijack on song names).
        if self.is_logged_in() and '歌单' in raw_q:
            q_pl = re.sub(r'的?歌单$', '', q).replace('歌单', '').strip().lower()
            if q_pl:
                with contextlib.suppress(Exception):
                    pls = self.get_user_playlists(limit=24)
                    hit_pl = next((p for p in pls if p['name'].strip().lower() == q_pl), None) or next(
                        (p for p in pls if q_pl in p['name'].lower()), None
                    )
                    if hit_pl:
                        tracks = self.get_playlist_tracks(hit_pl['id'], limit=80).get('tracks') or []
                        if tracks:
                            if shuffled:
                                random.shuffle(tracks)
                            return engine.play_tracks(tracks, 0)

        try:
            tracks = self.search_songs(q, limit=25, page=1)
        except (ValueError, RuntimeError) as exc:
            return {'ok': False, 'error': str(exc)}
        if not tracks:
            return {'ok': False, 'error': f'未在网易云找到「{q}」'}
        return engine.play_tracks(tracks, 0)


_CLIENT = NetEaseClient()


def is_logged_in() -> bool:
    return _CLIENT.is_logged_in()


def is_online() -> bool:
    return _CLIENT.is_online()


def resolve_track_url(song_id: str) -> tuple[dict[str, Any] | None, str, bool]:
    return _CLIENT.resolve_track_url(song_id)


def get_lyrics(song_id: str) -> list[dict[str, Any]]:
    return _CLIENT.get_lyrics(song_id)


def load_lrc_async(engine: Any, track: dict[str, Any], gen: int) -> None:
    def _worker(nid: str, g: int) -> None:
        lrc = _CLIENT.get_lyrics(nid)
        changed = False
        with engine._lock:
            if g == engine._gen and lrc != engine.lyrics:
                engine.lyrics, engine.lyrics_seq, changed = lrc, engine.lyrics_seq + 1, True
        if changed:
            engine.save_session(defer=True)

    nid = str(track.get('netease_id') or track.get('mid') or '')
    threading.Thread(target=_worker, args=(nid, gen), daemon=True).start()


def retry_fresh_url(engine: Any, gen: int, track: dict[str, Any], seek_sec: float) -> bool:
    """Re-resolve an expired/dead cached NetEase URL once before giving up."""
    with engine._lock:
        if gen != engine._gen or not engine.playing or engine.paused:
            return True
        if 0 <= engine.index < len(engine.queue):
            cur = engine.queue[engine.index]
            cur['url'] = None
            cur['_url_ts'] = None
            cur['_retried'] = True
    track['url'] = None
    track['_url_ts'] = None
    track['_retried'] = True
    engine._start_current_track(seek_sec, gen)
    return True


def search_songs(query: str, limit: int = 25, page: int = 1) -> list[dict[str, Any]]:
    return _CLIENT.search_songs(query, limit=limit, page=page)


def is_liked(song_id: str) -> bool | None:
    return _CLIENT.is_liked(song_id)


def like_track(song_id: str, on: bool) -> dict[str, Any]:
    return _CLIENT.like_track(song_id, on)


def voice_like_track(cur_trk: dict[str, Any], on: bool = True, pub_fn: Any = None, bump_fav_fn: Any = None) -> dict[str, Any]:
    cur_title = str(cur_trk.get('title') or '当前歌曲').strip()
    nid = str(cur_trk.get('netease_id') or cur_trk.get('mid') or '')
    res = _CLIENT.like_track(nid, on)
    if res.get('ok'):
        if callable(bump_fav_fn):
            bump_fav_fn()
        verb = '加入网易云我喜欢' if on else '从网易云我喜欢移除'
        return {'ok': True, 'mode_only': True, 'favorited': bool(on), 'track': pub_fn(cur_trk) if pub_fn else cur_trk, 'message': f'已把《{cur_title}》{verb}'}
    return dict(res, mode_only=True)


def voice_play_query(engine: Any, raw_q: str, cleaned_q: str) -> dict[str, Any]:
    return _CLIENT.voice_play_query(engine, raw_q, cleaned_q)


def should_route_voice(src_norm: str, raw_ql: str) -> bool:
    if src_norm in ('netease', '163', 'cloudmusic'):
        return True
    if src_norm not in ('', 'auto'):
        return False
    if any(k in raw_ql for k in ('网易云', '云音乐')) or bool(re.search(r'(?<![a-z0-9])netease(?![a-z0-9])', raw_ql)):
        return True
    if _OTHER_SRC_RE.search(raw_ql):
        return False
    if _CLIENT.is_logged_in() and any(k in raw_ql for k in ('每日推荐', '日推', '私人fm', '私人漫游')):
        return True
    return False


def handle_fav_api(method: str, mid: str, on_val: Any, bump_fav_fn: Any = None) -> tuple[dict[str, Any], int]:
    if method == 'GET':
        return {'ok': True, 'mid': mid, 'liked': _CLIENT.is_liked(mid)}, 200
    if not isinstance(on_val, bool):
        return {'ok': False, 'error': '要收藏还是取消没说清'}, 400
    res = _CLIENT.like_track(mid, on_val)
    if res.get('ok') and callable(bump_fav_fn):
        bump_fav_fn()
    return res, (200 if res.get('ok') else 400)


def ffmpeg_env(base_env: Any, strip_proxy: bool) -> dict[str, str]:
    env = {**base_env, 'XDG_RUNTIME_DIR': '/run/user/1000', 'PULSE_SERVER': 'unix:/run/user/1000/pulse/native'}
    if strip_proxy:
        for k in list(env):
            if k.lower() in ('http_proxy', 'https_proxy', 'all_proxy'):
                env.pop(k, None)
    return env


def search_http(query: str, limit: int, page: int) -> dict[str, Any]:
    try:
        tracks = _CLIENT.search_songs(query, limit=limit, page=page)
        return {'ok': True, 'tracks': tracks, 'page': page, 'has_more': len(tracks) >= limit, 'source': 'netease'}
    except (ValueError, RuntimeError) as exc:
        return {'ok': False, 'tracks': [], 'error': str(exc), 'source': 'netease'}


def fallback_search_tracks(query: str, limit: int = 20) -> list[dict[str, Any]]:
    if not query or not _CLIENT.is_logged_in():
        return []
    try:
        return _CLIENT.search_songs(query, limit=limit, page=1)
    except Exception:
        return []


def restore_backup_state(parsed: dict[str, Any], old_obj: dict[str, Any] | None, *, preserve_secrets: bool, api_error_cls=None) -> dict[str, Any]:
    def _fail(msg: str):
        raise (api_error_cls(msg, 400) if api_error_cls is not None else ValueError(msg))

    if not isinstance(parsed, dict):
        _fail('qqmusic/netease.json 格式无效')
    raw_ck = parsed.get('cookies')
    if raw_ck is not None and not isinstance(raw_ck, dict):
        _fail('qqmusic/netease.json 的 cookies 字段无效')
    clean_ck: dict[str, str] = {}
    if isinstance(raw_ck, dict):
        for k, v in raw_ck.items():
            if isinstance(v, str):
                ks, vs = _clean_cookie_pair(k, v)
                if ks and vs:
                    clean_ck[ks] = vs
    user = _parse_user_obj(parsed.get('user'))
    if preserve_secrets and isinstance(old_obj, dict) and user is None and clean_ck.get('MUSIC_U'):
        user = _parse_user_obj(old_obj.get('user'))
    q = str(parsed.get('quality') or 'exhigh').strip().lower()
    return {
        'cookies': clean_ck,
        'user': user,
        'quality': q if q in VALID_QUALITIES else 'exhigh',
        'skip_trial': bool(parsed.get('skip_trial')),
    }


async def notify_restored_settings(sess: Any, qq_api: str, cfg_dir: Path) -> None:
    """Ask :8091 to invalidate queued NetEase URLs & like cache after backup restore."""
    import aiohttp
    p = Path(cfg_dir) / 'netease.json'
    if not p.is_file() or p.is_symlink():
        return
    with contextlib.suppress(Exception):
        raw = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            return
        q = str(raw.get('quality') or 'exhigh').strip().lower()
        body = {'quality': q if q in VALID_QUALITIES else 'exhigh', 'skip_trial': bool(raw.get('skip_trial'))}
        async with sess.post(f'{qq_api}/api/music/netease/settings', json=body, timeout=aiohttp.ClientTimeout(total=2.0)) as r:
            await r.read()


def _invalidate_queued_netease(engine: Any) -> None:
    _CLIENT._clear_like_cache()
    if engine is None or not hasattr(engine, '_lock'):
        return
    stopped_paused = False
    with engine._lock:
        if (
            getattr(engine, 'playing', False)
            and getattr(engine, 'paused', False)
            and not getattr(engine, 'ambient_preset', None)
            and 0 <= getattr(engine, 'index', -1) < len(getattr(engine, 'queue', ()))
            and isinstance(engine.queue[engine.index], dict)
            and engine.queue[engine.index].get('is_netease')
            and hasattr(engine, '_stop_proc_locked')
        ):
            stopped_paused = bool(engine._stop_proc_locked())
        active_idx = engine.index if (getattr(engine, 'playing', False) and not getattr(engine, 'paused', False)) else -1
        changed = False
        for idx, tr in enumerate(getattr(engine, 'queue', ())):
            if isinstance(tr, dict) and tr.get('is_netease'):
                if idx == active_idx:
                    tr['_url_ts'] = 0
                else:
                    tr['url'] = None
                    tr['_url_ts'] = None
                tr.pop('_retried', None)
                changed = True
        if changed and hasattr(engine, '_cached_q_seq'):
            engine._cached_q_seq = 0
    if stopped_paused and hasattr(engine, 'save_session'):
        with contextlib.suppress(Exception):
            engine.save_session(defer=True)


def register_music_routes(app: Any, *, engine: Any, ctrl_pool: Any, json_body_fn: Any) -> None:
    """Attach NetEase screen UI asset and REST routes onto thinksmart-qqmusic (:8091)."""
    from aiohttp import web

    async def netease_ui_js(_req):
        for cand in (
            Path('/usr/local/share/thinksmart-qqmusic/netease_ui.js'),
            Path(__file__).resolve().parents[2] / 'qqmusic/web/netease_ui.js',
        ):
            if not cand.is_symlink() and cand.is_file():
                return web.FileResponse(cand, headers={
                    'Cache-Control': 'no-cache',
                    'Content-Type': 'application/javascript; charset=utf-8',
                    'X-Content-Type-Options': 'nosniff',
                })
        raise web.HTTPNotFound()

    async def _run(fn):
        return await asyncio.get_running_loop().run_in_executor(None, fn)

    async def get_status(_req):
        st = await asyncio.get_running_loop().run_in_executor(ctrl_pool, _CLIENT.public_status)
        return web.json_response({'ok': True, **st}, headers={'Cache-Control': 'no-store'})

    async def post_settings(req):
        body = await json_body_fn(req)
        try:
            st = await asyncio.get_running_loop().run_in_executor(ctrl_pool, lambda: _CLIENT.update_settings(body))
            _invalidate_queued_netease(engine)
            return web.json_response({'ok': True, **st}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)

    async def post_qr_create(_req):
        try:
            res = await _run(_CLIENT.qr_create)
            return web.json_response({'ok': True, **res}, headers={'Cache-Control': 'no-store'})
        except (ValueError, RuntimeError) as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=502)

    async def post_qr_check(req):
        body = await json_body_fn(req)
        try:
            res = await _run(lambda: _CLIENT.qr_check(str(body.get('key') or '')))
            if res.get('logged_in'):
                _invalidate_queued_netease(engine)
            return web.json_response({'ok': True, **res}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=502)

    async def post_logout(_req):
        st = await asyncio.get_running_loop().run_in_executor(ctrl_pool, _CLIENT.logout)
        _invalidate_queued_netease(engine)
        return web.json_response({'ok': True, **st}, headers={'Cache-Control': 'no-store'})

    async def get_daily(_req):
        try:
            tracks = await _run(_CLIENT.get_daily_songs)
            return web.json_response({'ok': True, 'tracks': tracks}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=401)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=502)

    async def get_fm(_req):
        try:
            tracks = await _run(_CLIENT.get_personal_fm)
            return web.json_response({'ok': True, 'tracks': tracks}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=401)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=502)

    async def get_playlists(req):
        kind = str(req.query.get('kind') or 'user').strip().lower()
        try:
            if kind == 'top':
                pls = await _run(lambda: _CLIENT.get_top_playlists(16))
            else:
                pls = await _run(lambda: _CLIENT.get_user_playlists(24))
            return web.json_response({'ok': True, 'playlists': pls}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'playlists': [], 'error': str(exc)}, status=401)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'playlists': [], 'error': str(exc)}, status=502)

    async def get_playlist_tracks(req):
        pid = str(req.match_info.get('pid') or '').strip()
        try:
            res = await _run(lambda: _CLIENT.get_playlist_tracks(pid, 120))
            return web.json_response({'ok': True, **res}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=400)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=502)

    async def post_search(req):
        body = await json_body_fn(req)
        q = str(body.get('query') or '').strip()
        try:
            lim = max(1, min(50, int(body.get('limit') or 25)))
            pg = max(1, min(20, int(body.get('page') or 1)))
        except (TypeError, ValueError):
            lim, pg = 25, 1
        try:
            tracks = await _run(lambda: _CLIENT.search_songs(q, lim, pg))
            return web.json_response({'ok': True, 'tracks': tracks, 'page': pg, 'has_more': len(tracks) >= lim}, headers={'Cache-Control': 'no-store'})
        except (ValueError, RuntimeError) as exc:
            return web.json_response({'ok': False, 'tracks': [], 'error': str(exc)}, status=502)

    app.router.add_get('/netease_ui.js', netease_ui_js)
    app.router.add_get('/api/music/netease/status', get_status)
    app.router.add_post('/api/music/netease/settings', post_settings)
    app.router.add_post('/api/music/netease/qr/create', post_qr_create)
    app.router.add_post('/api/music/netease/qr/check', post_qr_check)
    app.router.add_post('/api/music/netease/logout', post_logout)
    app.router.add_get('/api/music/netease/daily', get_daily)
    app.router.add_get('/api/music/netease/fm', get_fm)
    app.router.add_get('/api/music/netease/playlists', get_playlists)
    app.router.add_get('/api/music/netease/playlist/{pid}', get_playlist_tracks)
    app.router.add_post('/api/music/netease/search', post_search)


def register_admin_routes(app: Any, admin: Any, *, qqmusic_api: str, no_store: dict, json_body_fn: Any, api_error_cls: Any) -> None:
    """Attach Admin UI asset & NetEase proxy endpoints onto thinksmart-admin (:8097)."""
    import aiohttp
    from aiohttp import web

    async def netease_admin_js(_req):
        for cand in (
            Path('/usr/local/share/thinksmart-admin/netease_admin.js'),
            Path(__file__).resolve().parents[2] / 'admin/web/netease_admin.js',
        ):
            if not cand.is_symlink() and cand.is_file():
                return web.FileResponse(cand, headers={
                    'Cache-Control': 'no-cache',
                    'Content-Type': 'application/javascript; charset=utf-8',
                    'X-Content-Type-Options': 'nosniff',
                })
        raise web.HTTPNotFound()

    async def _proxy(req, target_path: str):
        body = await json_body_fn(req, 4096) if req.method == 'POST' else None
        try:
            async with admin.sess.request(
                req.method,
                f'{qqmusic_api}{target_path}',
                headers={'Host': '127.0.0.1:8091'},
                json=body,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=12, sock_connect=2),
            ) as resp:
                raw = await resp.text()
                try:
                    data = json.loads(raw) if raw else {}
                except ValueError:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                if resp.status != 200 or not data.get('ok'):
                    # Never forward upstream 401: Admin UI treats HTTP 401 as admin-session logout.
                    st = resp.status if resp.status in (400, 403, 404, 409, 500, 502, 503, 504) else 502
                    raise api_error_cls(data.get('error') or '网易云操作失败', st)
                return web.json_response(data, headers=no_store)
        except api_error_cls:
            raise
        except asyncio.TimeoutError:
            raise api_error_cls('网易云服务响应超时，请稍后重试', 504) from None
        except (aiohttp.ClientError, ValueError, AttributeError):
            raise api_error_cls('音乐服务暂时不可用，请稍后重试', 502) from None

    app.router.add_get('/admin/netease_admin.js', netease_admin_js)
    app.router.add_get('/admin/api/netease/status', lambda r: _proxy(r, '/api/music/netease/status'))
    app.router.add_post('/admin/api/netease/settings', lambda r: _proxy(r, '/api/music/netease/settings'))
    app.router.add_post('/admin/api/netease/qr/create', lambda r: _proxy(r, '/api/music/netease/qr/create'))
    app.router.add_post('/admin/api/netease/qr/check', lambda r: _proxy(r, '/api/music/netease/qr/check'))
    app.router.add_post('/admin/api/netease/logout', lambda r: _proxy(r, '/api/music/netease/logout'))

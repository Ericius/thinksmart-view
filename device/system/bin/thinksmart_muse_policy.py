"""Shared Muse reverse-control permissions, Night DND policy, and intel-card helpers.

Stored under `/home/ubuntu/.config/thinksmart-client/muse_policy.json` (mode 0600,
owned by `ubuntu:ubuntu`) so `thinksmart-client` and `thinksmart-admin` share one
authoritative policy while the sandboxed `musegadget` account cannot read or tamper
with its own permissions.
"""
from __future__ import annotations

import contextlib
from datetime import datetime
import fcntl
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

for _sys_dir in ('/usr/local/bin', str(Path(__file__).resolve().parent)):
    if os.path.isdir(_sys_dir) and _sys_dir not in sys.path:
        sys.path.append(_sys_dir)

try:
    import thinksmart_tz as _tz
except Exception:
    _tz = None

POLICY_FILE_ENV = 'THINKSMART_MUSE_POLICY_FILE'
DEFAULT_POLICY_PATH = '/home/ubuntu/.config/thinksmart-client/muse_policy.json'

PERMISSION_SPECS: tuple[dict[str, object], ...] = (
    {
        'id': 'notify_card',
        'label': '语音播报、大喇叭与情报卡片',
        'desc': '允许 Muse 主动语音播报、临时大喇叭传话，以及在大屏推送带高亮指标和二维码的情报卡片',
        'default': True,
    },
    {
        'id': 'alarms',
        'label': '闹钟与定时提醒',
        'desc': '允许 Muse 在本机查看、创建、删除或停止闹钟、倒计时与语音提醒',
        'default': True,
    },
    {
        'id': 'device_status',
        'label': '查询设备状态',
        'desc': '允许 Muse 只读读取音量、亮度、屏幕休眠态、天气与当前播放状态',
        'default': True,
    },
    {
        'id': 'device_display',
        'label': '控制屏幕与音量',
        'desc': '允许 Muse 远程调节音量、亮度、亮屏/息屏、深浅主题、屏保、切页与一键切换家庭场景模式',
        'default': True,
    },
    {
        'id': 'device_music',
        'label': '控制音乐与助眠',
        'desc': '允许 Muse 播放/暂停/切歌、切换自然环境音与设置睡眠定时',
        'default': True,
    },
    {
        'id': 'home_read',
        'label': '读取家庭日常摘要',
        'desc': '允许 Muse 只读查看孩子课表、吃药打卡进度、天气、闹钟与倒数日',
        'default': True,
    },
    {
        'id': 'home_write',
        'label': '管理家庭留言、课表、打卡与倒数日',
        'desc': '允许 Muse 管理家庭留言板、双孩课表（调课/录课表）、吃药打卡与家庭倒数日',
        'default': True,
    },
)

PERMISSION_IDS: tuple[str, ...] = tuple(str(s['id']) for s in PERMISSION_SPECS)
_PERMISSION_LABELS: dict[str, str] = {str(s['id']): str(s['label']) for s in PERMISSION_SPECS}
DEFAULT_PERMISSIONS: dict[str, bool] = {str(s['id']): bool(s['default']) for s in PERMISSION_SPECS}

DEFAULT_NIGHT_DND: dict[str, object] = {
    'enabled': True,
    'start_hour': 23,
    'end_hour': 7,
    'respect_screen_off': True,
    'allow_urgent': True,
}

DEFAULT_PROACTIVE_REPORTS: dict[str, object] = {
    'enabled': True,
    'missed_alarm': True,
    'overdue_checkin': True,
    'overdue_minutes': 30,
    'server_offline': True,
    'late_night_light': False,
    'late_night_hour': 23,
    'late_night_lux': 1.5,
}
_PROACTIVE_BOOL_KEYS = ('enabled', 'missed_alarm', 'overdue_checkin', 'server_offline', 'late_night_light')
_PROACTIVE_INT_BOUNDS = {
    'overdue_minutes': (5, 180),
    'late_night_hour': (20, 23),
}
_PROACTIVE_FLOAT_BOUNDS = {
    'late_night_lux': (0.2, 500.0),
}

VALID_CARD_TONES = frozenset({'info', 'good', 'warn', 'alert'})
_CONTROL_WS_RE = re.compile(r'[\x00-\x1f\x7f\s]')

_LOCK = threading.Lock()
_CACHE: dict[str, object] = {'path': '', 'sig': None, 'policy': None}


def _allow_env_override() -> bool:
    if os.environ.get('SUDO_UID') or os.environ.get('SUDO_USER'):
        return False
    return True


def policy_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    if _allow_env_override():
        raw = (os.environ.get(POLICY_FILE_ENV) or '').strip()
        if raw:
            return Path(raw)
    return Path(DEFAULT_POLICY_PATH)


def invalidate_cache() -> None:
    with _LOCK:
        _CACHE['path'] = ''
        _CACHE['sig'] = None
        _CACHE['policy'] = None


def _default_policy() -> dict[str, object]:
    return {
        'version': 1,
        'permissions': dict(DEFAULT_PERMISSIONS),
        'night_dnd': dict(DEFAULT_NIGHT_DND),
        'proactive_reports': dict(DEFAULT_PROACTIVE_REPORTS),
    }


def _parse_int_range(val: object, lo: int, hi: int, default: int) -> int:
    if isinstance(val, bool):
        return default
    try:
        num = int(val)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return default
    return num if lo <= num <= hi else default


def _parse_strict_int_range(val: object, lo: int, hi: int, key: str) -> int:
    if isinstance(val, bool):
        raise ValueError(f'{key} 必须是 {lo} 到 {hi} 的整数')
    try:
        hv = int(val)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{key} 必须是 {lo} 到 {hi} 的整数') from None
    if isinstance(val, float) and not val.is_integer():
        raise ValueError(f'{key} 必须是 {lo} 到 {hi} 的整数')
    if not lo <= hv <= hi:
        raise ValueError(f'{key} 必须在 {lo} 到 {hi} 之间')
    return hv


def _norm_num(val: float) -> int | float:
    r = round(float(val), 2)
    return int(r) if r.is_integer() else r


def _parse_float_range(val: object, lo: float, hi: float, default: float) -> int | float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        if isinstance(val, str) and val.strip():
            try:
                num = float(val.strip())
            except (TypeError, ValueError, OverflowError):
                return _norm_num(default)
        else:
            return _norm_num(default)
    else:
        num = float(val)
    if not math.isfinite(num) or not (lo <= num <= hi):
        return _norm_num(default)
    return _norm_num(num)


def _parse_strict_float_range(val: object, lo: float, hi: float, key: str) -> int | float:
    if isinstance(val, bool):
        raise ValueError(f'{key} 必须是 {lo} 到 {hi} 之间的数字')
    try:
        if isinstance(val, str):
            s = val.strip()
            if not s:
                raise ValueError('empty')
            num = float(s)
        elif isinstance(val, (int, float)):
            num = float(val)
        else:
            raise ValueError('bad type')
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{key} 必须是 {lo} 到 {hi} 之间的数字') from None
    if not math.isfinite(num) or not (lo <= num <= hi):
        raise ValueError(f'{key} 必须在 {lo} 到 {hi} 之间')
    return _norm_num(num)


def normalize_policy(raw: object) -> dict[str, object]:
    base = _default_policy()
    if not isinstance(raw, dict):
        return base
    raw_perms = raw.get('permissions')
    perms = dict(DEFAULT_PERMISSIONS)
    if isinstance(raw_perms, dict):
        for key in PERMISSION_IDS:
            if key in raw_perms and isinstance(raw_perms[key], bool):
                perms[key] = raw_perms[key]
    raw_dnd = raw.get('night_dnd')
    dnd = dict(DEFAULT_NIGHT_DND)
    if isinstance(raw_dnd, dict):
        for bkey in ('enabled', 'respect_screen_off', 'allow_urgent'):
            if bkey in raw_dnd and isinstance(raw_dnd[bkey], bool):
                dnd[bkey] = raw_dnd[bkey]
        if 'start_hour' in raw_dnd:
            dnd['start_hour'] = _parse_int_range(raw_dnd.get('start_hour'), 0, 23, int(DEFAULT_NIGHT_DND['start_hour']))
        if 'end_hour' in raw_dnd:
            dnd['end_hour'] = _parse_int_range(raw_dnd.get('end_hour'), 0, 23, int(DEFAULT_NIGHT_DND['end_hour']))
    raw_pro = raw.get('proactive_reports')
    pro = dict(DEFAULT_PROACTIVE_REPORTS)
    if isinstance(raw_pro, dict):
        for bkey in _PROACTIVE_BOOL_KEYS:
            if bkey in raw_pro and isinstance(raw_pro[bkey], bool):
                pro[bkey] = raw_pro[bkey]
        for ikey, (lo, hi) in _PROACTIVE_INT_BOUNDS.items():
            if ikey in raw_pro:
                pro[ikey] = _parse_int_range(raw_pro.get(ikey), lo, hi, int(DEFAULT_PROACTIVE_REPORTS[ikey]))  # type: ignore[arg-type]
        for fkey, (flo, fhi) in _PROACTIVE_FLOAT_BOUNDS.items():
            if fkey in raw_pro:
                pro[fkey] = _parse_float_range(raw_pro.get(fkey), flo, fhi, float(DEFAULT_PROACTIVE_REPORTS[fkey]))  # type: ignore[arg-type]
    return {'version': 1, 'permissions': perms, 'night_dnd': dnd, 'proactive_reports': pro}


def _stat_sig(p: Path) -> tuple[int, int, int] | None:
    try:
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            return None
        return (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _read_policy_unlocked(p: Path) -> tuple[dict[str, object], tuple[int, int, int] | None]:
    try:
        if os.path.islink(p.parent) or os.path.islink(p):
            return _default_policy(), None
        flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(p, flags)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > 65536:
                return _default_policy(), None
            actual_sig = (st.st_ino, st.st_mtime_ns, st.st_size)
            with os.fdopen(fd, 'r', encoding='utf-8') as rf:
                fd = -1
                raw = json.loads(rf.read())
        finally:
            if fd >= 0:
                with contextlib.suppress(OSError):
                    os.close(fd)
        return normalize_policy(raw), actual_sig
    except (OSError, ValueError):
        return _default_policy(), None


def load_policy(path: str | Path | None = None) -> dict[str, object]:
    p = policy_path(path)
    p_str = str(p)
    with _LOCK:
        sig = _stat_sig(p)
        if _CACHE['path'] == p_str and _CACHE['sig'] == sig and isinstance(_CACHE['policy'], dict):
            return normalize_policy(_CACHE['policy'])
        data, actual_sig = _read_policy_unlocked(p)
        _CACHE['path'] = p_str
        _CACHE['sig'] = actual_sig
        _CACHE['policy'] = data
        return normalize_policy(data)


def _validate_patch(patch: dict) -> tuple[dict[str, bool], dict[str, object], dict[str, object]]:
    if not isinstance(patch, dict):
        raise ValueError('Muse 策略格式无效')
    perm_patch: dict[str, bool] = {}
    if 'permissions' in patch:
        raw_p = patch['permissions']
        if not isinstance(raw_p, dict):
            raise ValueError('permissions 必须是对象')
        for k, v in raw_p.items():
            if k not in DEFAULT_PERMISSIONS:
                raise ValueError(f'未知权限项: {k}')
            if not isinstance(v, bool):
                raise ValueError(f'权限 {k} 必须是布尔值')
            perm_patch[k] = v

    dnd_patch: dict[str, object] = {}
    if 'night_dnd' in patch:
        raw_d = patch['night_dnd']
        if not isinstance(raw_d, dict):
            raise ValueError('night_dnd 必须是对象')
        for k, v in raw_d.items():
            if k in ('enabled', 'respect_screen_off', 'allow_urgent'):
                if not isinstance(v, bool):
                    raise ValueError(f'{k} 必须是布尔值')
                dnd_patch[k] = v
            elif k in ('start_hour', 'end_hour'):
                dnd_patch[k] = _parse_strict_int_range(v, 0, 23, k)
            else:
                raise ValueError(f'未知夜间勿扰参数: {k}')

    pro_patch: dict[str, object] = {}
    if 'proactive_reports' in patch:
        raw_r = patch['proactive_reports']
        if not isinstance(raw_r, dict):
            raise ValueError('proactive_reports 必须是对象')
        for k, v in raw_r.items():
            if k in _PROACTIVE_BOOL_KEYS:
                if not isinstance(v, bool):
                    raise ValueError(f'{k} 必须是布尔值')
                pro_patch[k] = v
            elif k in _PROACTIVE_INT_BOUNDS:
                lo, hi = _PROACTIVE_INT_BOUNDS[k]
                pro_patch[k] = _parse_strict_int_range(v, lo, hi, k)
            elif k in _PROACTIVE_FLOAT_BOUNDS:
                flo, fhi = _PROACTIVE_FLOAT_BOUNDS[k]
                pro_patch[k] = _parse_strict_float_range(v, flo, fhi, k)
            else:
                raise ValueError(f'未知主动汇报参数: {k}')

    if not perm_patch and not dnd_patch and not pro_patch:
        raise ValueError('没有可保存的权限、夜间勿扰或主动汇报设置')
    return perm_patch, dnd_patch, pro_patch


def save_policy(patch: dict, path: str | Path | None = None) -> dict[str, object]:
    perm_patch, dnd_patch, pro_patch = _validate_patch(patch)
    p = policy_path(path)
    parent = p.parent
    if os.path.islink(parent) or os.path.islink(p):
        raise OSError(f'拒绝写入符号链接路径: {p}')
    parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    if os.path.islink(parent) or os.path.islink(p):
        raise OSError(f'拒绝写入符号链接路径: {p}')
    lock_p = parent / '.muse_policy.lock'
    if os.path.islink(lock_p):
        raise OSError(f'拒绝使用符号链接锁文件: {lock_p}')
    o_nofollow = getattr(os, 'O_NOFOLLOW', 0)

    with _LOCK:
        lfd = os.open(lock_p, os.O_CREAT | os.O_RDWR | o_nofollow, 0o600)
        try:
            fcntl.flock(lfd, fcntl.LOCK_EX)
            cur, _cur_sig = _read_policy_unlocked(p)
            perms = dict(cur['permissions'])  # type: ignore[arg-type]
            perms.update(perm_patch)
            dnd = dict(cur['night_dnd'])  # type: ignore[arg-type]
            dnd.update(dnd_patch)
            pro = dict(cur['proactive_reports'])  # type: ignore[arg-type]
            pro.update(pro_patch)
            updated = normalize_policy({'version': 1, 'permissions': perms, 'night_dnd': dnd, 'proactive_reports': pro})
            payload = json.dumps(updated, ensure_ascii=False, indent=2) + '\n'
            fd, tmp_name = tempfile.mkstemp(dir=str(parent), prefix='.muse_policy.', suffix='.tmp')
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as tf:
                    tf.write(payload)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.chmod(tmp_name, 0o600)
                os.replace(tmp_name, p)
            except Exception:
                with contextlib.suppress(OSError):
                    os.unlink(tmp_name)
                raise
            _CACHE['path'] = str(p)
            _CACHE['sig'] = _stat_sig(p)
            _CACHE['policy'] = normalize_policy(updated)
            return normalize_policy(updated)
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(lfd, fcntl.LOCK_UN)
            with contextlib.suppress(OSError):
                os.close(lfd)


def permission_label(permission: str) -> str:
    return _PERMISSION_LABELS.get(permission, permission)


def is_allowed(permission: str, path: str | Path | None = None, policy: dict | None = None) -> bool:
    pol = normalize_policy(policy) if policy is not None else load_policy(path)
    perms = pol.get('permissions') or {}
    return bool(perms.get(permission, False))


def public_snapshot(path: str | Path | None = None) -> dict[str, object]:
    pol = load_policy(path)
    return {
        **pol,
        'permission_specs': [dict(s) for s in PERMISSION_SPECS],
    }


def _client_screen_sleeping(client) -> bool:
    if client is None:
        return False
    phase = str(getattr(client, 'screen_phase', 'awake') or 'awake').strip().lower()
    if phase == 'blank':
        return True
    if bool(getattr(client, 'screen_night', False)):
        return True
    scr = getattr(client, 'screen', None)
    if scr is not None and bool(getattr(scr, 'dimmed', False)):
        return True
    disp = getattr(client, 'display', None)
    if disp is not None and callable(getattr(disp, 'snapshot', None)):
        try:
            snap = disp.snapshot()
            if isinstance(snap, dict) and snap.get('screen_on') is False:
                return True
        except Exception:
            pass
    return False


def _hour_in_window(hour: int, start_hour: int, end_hour: int) -> bool:
    if start_hour == end_hour:
        return False
    if start_hour > end_hour:
        return hour >= start_hour or hour < end_hour
    return start_hour <= hour < end_hour


def _quiet_remaining_s(client) -> int:
    if client is None:
        return 0
    try:
        q_until = float(getattr(client, '_quiet_until', 0.0) or 0.0)
    except (TypeError, ValueError, OverflowError):
        return 0
    rem = q_until - time.monotonic()
    return int(math.ceil(rem)) if rem > 0.0 else 0


def goodnight_scene_expired(
    since: int,
    *,
    now_dt: datetime | None = None,
    end_h: int | None = None,
    policy: dict | None = None,
    path: str | Path | None = None,
) -> bool:
    """Single authoritative expiry check for overnight goodnight scene across DND, snapshot, and restart."""
    try:
        since_i = int(since or 0)
    except (TypeError, ValueError):
        return False
    if since_i <= 0:
        return False
    if now_dt is None:
        if _tz is not None and callable(getattr(_tz, 'local_now', None)):
            now_dt = _tz.local_now()
        else:
            now_dt = datetime.now().astimezone()
    if end_h is None:
        pol = normalize_policy(policy) if policy is not None else load_policy(path)
        dnd = pol['night_dnd']  # type: ignore[index]
        end_h = int(dnd['end_hour'])  # type: ignore[index]
    now_ts = int(now_dt.timestamp())
    age_s = now_ts - since_i
    if age_s >= 14 * 3600:
        return True
    if age_s >= 3600:
        since_dt = datetime.fromtimestamp(since_i, tz=now_dt.tzinfo)
        if (now_dt.date() > since_dt.date() or since_dt.hour < end_h) and now_dt.hour >= end_h:
            return True
    return False


def _goodnight_scene_active(client, now_dt: datetime | None = None, end_h: int = 7) -> bool:
    sc = getattr(client, '_active_scene', None)
    if not (isinstance(sc, dict) and str(sc.get('name') or '').strip().lower() == 'goodnight'):
        return False
    try:
        since = int(sc.get('since') or 0)
    except (TypeError, ValueError):
        since = 0
    if since > 0 and goodnight_scene_expired(since, now_dt=now_dt, end_h=end_h):
        return False
    return True


def evaluate_dnd(
    client=None,
    *,
    urgent: bool = False,
    ignore_screen: bool = False,
    now_dt: datetime | None = None,
    policy: dict | None = None,
    path: str | Path | None = None,
) -> dict[str, object]:
    pol = normalize_policy(policy) if policy is not None else load_policy(path)
    dnd = pol['night_dnd']  # type: ignore[index]
    if now_dt is None:
        if _tz is not None and callable(getattr(_tz, 'local_now', None)):
            now_dt = _tz.local_now()
        else:
            now_dt = datetime.now().astimezone()
    start_h = int(dnd['start_hour'])  # type: ignore[index]
    end_h = int(dnd['end_hour'])  # type: ignore[index]
    in_window = _hour_in_window(now_dt.hour, start_h, end_h)
    screen_sleeping = False if ignore_screen else _client_screen_sleeping(client)
    dnd_enabled = bool(dnd['enabled'])  # type: ignore[index]
    respect_screen = bool(dnd['respect_screen_off'])  # type: ignore[index]
    allow_urgent = bool(dnd['allow_urgent'])  # type: ignore[index]

    active = bool(dnd_enabled and (in_window or (respect_screen and screen_sleeping)))
    urgent_flag = bool(urgent)
    urgent_override = bool(active and urgent_flag and allow_urgent)
    silent = bool(active and not urgent_override)

    if silent and urgent_flag:
        reason = 'night_dnd_strict'
    elif silent and screen_sleeping and not in_window:
        reason = 'night_dnd_screen'
    elif silent:
        reason = 'night_dnd_window'
    elif urgent_override:
        reason = 'urgent_override'
    else:
        reason = 'daytime'

    out: dict[str, object] = {
        'enabled': dnd_enabled,
        'active': active,
        'silent': silent,
        'reason': reason,
        'in_window': in_window,
        'screen_sleeping': screen_sleeping,
        'urgent_override': urgent_override,
        'allow_urgent': allow_urgent,
        'start_hour': start_h,
        'end_hour': end_h,
    }
    q_rem = _quiet_remaining_s(client)
    if q_rem > 0:
        q_ovr = bool(urgent_flag and allow_urgent)
        out['active'] = True
        out['quiet_scene'] = True
        out['quiet_remaining_s'] = q_rem
        if not out['silent']:
            out['silent'] = not q_ovr
            out['reason'] = 'urgent_override' if q_ovr else 'quiet_scene'
        if q_ovr:
            out['urgent_override'] = True
    elif _goodnight_scene_active(client, now_dt, end_h):
        gn_ovr = bool(urgent_flag and allow_urgent)
        out['active'] = True
        out['goodnight_scene'] = True
        if not out['silent']:
            out['silent'] = not gn_ovr
            out['reason'] = 'urgent_override' if gn_ovr else 'goodnight_scene'
        if gn_ovr:
            out['urgent_override'] = True
    return out


def strip_hatch_widgets(raw: object) -> tuple[str, bool]:
    """Remove `[[hatch_widget:...]]` blocks safely even when nested `[[...]]` arrays appear."""
    s = str(raw or '')
    marker = '[[hatch_widget:'
    if marker not in s:
        return s, False
    out: list[str] = []
    idx = 0
    n = len(s)
    found = False
    while idx < n:
        pos = s.find(marker, idx)
        if pos < 0:
            out.append(s[idx:])
            break
        found = True
        out.append(s[idx:pos])
        j = pos + 2
        depth = 2
        in_str = False
        esc = False
        while j < n and depth > 0:
            ch = s[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == '\\':
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == '[':
                    depth += 1
                elif ch == ']':
                    depth -= 1
            j += 1
        idx = j if depth == 0 else n
    return ''.join(out), found


def sanitize_http_url(raw: object) -> str:
    if not isinstance(raw, str):
        return ''
    s = raw.strip()
    if not s or _CONTROL_WS_RE.search(s):
        return ''
    if len(s.encode('utf-8')) > 900:
        return ''
    try:
        parsed = urlsplit(s)
    except ValueError:
        return ''
    scheme = (parsed.scheme or '').lower()
    if scheme not in ('http', 'https') or not parsed.hostname:
        return ''
    if parsed.username is not None or parsed.password is not None:
        return ''
    return parsed.geturl()


def sanitize_card(raw: object) -> dict[str, object] | None:
    if not isinstance(raw, dict):
        return None
    title = re.sub(r'\s+', ' ', str(raw.get('title') or '')).strip()[:80]
    body = str(raw.get('body') or '').strip()
    body = re.sub(r'\n{3,}', '\n\n', body)[:1200]
    if not title and not body:
        return None
    metric = re.sub(r'\s+', ' ', str(raw.get('metric') or '')).strip()[:48]
    delta = re.sub(r'\s+', ' ', str(raw.get('delta') or '')).strip()[:48]
    badge = re.sub(r'\s+', ' ', str(raw.get('badge') or '')).strip()[:24]
    tone_raw = str(raw.get('tone') or 'info').strip().lower()
    tone = tone_raw if tone_raw in VALID_CARD_TONES else 'info'
    url = sanitize_http_url(raw.get('url'))
    url_label = re.sub(r'\s+', ' ', str(raw.get('url_label') or '')).strip()[:32] if url else ''
    urgent = bool(raw.get('urgent') is True)
    dnd_silent = bool(raw.get('dnd_silent') is True)

    out: dict[str, object] = {
        'title': title or 'Muse 情报卡片',
        'body': body or title,
        'tone': tone,
    }
    if metric:
        out['metric'] = metric
    if delta:
        out['delta'] = delta
    if badge:
        out['badge'] = badge
    if url:
        out['url'] = url
        if url_label:
            out['url_label'] = url_label
    if urgent:
        out['urgent'] = True
    if dnd_silent:
        out['dnd_silent'] = True
    return out

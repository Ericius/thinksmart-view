"""Unix-socket reverse-control handlers exposed to sandboxed Muse commands.

All endpoints run inside `thinksmart-client` (`ubuntu`) and enforce:
1. Muse master plugin enabled (`409 disabled`)
2. Per-capability Admin permission checkbox (`403 forbidden`)
3. Per-feature plugin enabled where applicable (`409 disabled`)
4. Night DND quiet gating for audio announcements & card screen wakes
"""
from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta
import inspect
import json
import logging
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from typing import Callable

import aiohttp
from aiohttp import web

from . import bridge as _bridge, muse_api

for _sys_dir in ('/usr/local/bin', str(Path(__file__).resolve().parents[2] / 'system' / 'bin')):
    if os.path.isdir(_sys_dir) and _sys_dir not in sys.path:
        sys.path.append(_sys_dir)

try:
    import thinksmart_tz as _tz
except Exception:
    _tz = None

log = logging.getLogger(__name__)

DEFAULT_HOME_URL = 'http://127.0.0.1:8095'
DEFAULT_QQMUSIC_URL = 'http://127.0.0.1:8091'

_VALID_MUSIC_CONTROLS = frozenset({
    'pause', 'resume', 'stop', 'next', 'prev',
    'single', 'loop', 'shuffle', 'fav', 'unfav',
})
_VALID_MUSIC_ACTIONS = _VALID_MUSIC_CONTROLS | frozenset({'status', 'play', 'ambient', 'sleep_timer'})
_COUNTDOWN_READ_ACTIONS = frozenset({'list', 'query', 'check', 'get'})
_COUNTDOWN_WRITE_ACTIONS = frozenset({'add', 'create', 'set', 'update', 'edit', 'modify', 'pin', 'unpin', 'delete', 'remove', 'cancel'})
_ALARM_KINDS = frozenset({'alarm', 'reminder', 'timer'})
_MSG_ID_RE = re.compile(r'^[0-9a-f]{12}$')
_TIME_HHMMSS_RE = re.compile(r'^(\d{1,2}:\d{2}):\d{2}$')
_TIME_HHMM_RE = re.compile(r'^(\d{1,2}):(\d{2})$')
_BRIEF_ALL_SECTIONS = ('weather', 'alarms', 'schedules', 'checkins', 'countdowns', 'messages')
_WEEKDAY_CN = {'1': '周一', '2': '周二', '3': '周三', '4': '周四', '5': '周五', '6': '周六', '7': '周日'}
_MAX_SAY_TASKS = 3
_SCHED_DAY_MAP = {
    '1': '1', '一': '1', '周一': '1', '星期一': '1', '礼拜一': '1', 'mon': '1', 'monday': '1',
    '2': '2', '二': '2', '周二': '2', '星期二': '2', '礼拜二': '2', 'tue': '2', 'tuesday': '2',
    '3': '3', '三': '3', '周三': '3', '星期三': '3', '礼拜三': '3', 'wed': '3', 'wednesday': '3',
    '4': '4', '四': '4', '周四': '4', '星期四': '4', '礼拜四': '4', 'thu': '4', 'thursday': '4',
    '5': '5', '五': '5', '周五': '5', '星期五': '5', '礼拜五': '5', 'fri': '5', 'friday': '5',
    '6': '6', '六': '6', '周六': '6', '星期六': '6', '礼拜六': '6', 'sat': '6', 'saturday': '6',
    '7': '7', '日': '7', '天': '7', '周日': '7', '周天': '7', '星期日': '7', '星期天': '7', '礼拜日': '7', 'sun': '7', 'sunday': '7',
}
_CHECKIN_SLOT_ALIAS = {
    '早': '08:00', '早上': '08:00', '早晨': '08:00', '早饭': '08:00',
    '中': '12:30', '午': '12:30', '中午': '12:30', '午间': '12:30', '午饭': '12:30',
    '晚': '19:00', '晚上': '19:00', '晚间': '19:00', '晚饭': '19:00',
    '睡前': '21:00',
}
_CHECKIN_FUZZY_PERIODS = {
    '早': (5, 11), '早上': (5, 11), '早晨': (5, 11), '早饭': (5, 11),
    '中': (11, 16), '午': (11, 16), '中午': (11, 16), '午间': (11, 16), '午饭': (11, 16),
    '晚': (16, 21), '晚上': (16, 21), '晚间': (16, 21), '晚饭': (16, 21),
    '睡前': (20, 24),
}
_CHECKIN_READ_ACTIONS = frozenset({'list', 'query', 'get', 'check'})
_CHECKIN_WRITE_ACTIONS = frozenset({'punch', 'unpunch', 'create', 'add', 'update', 'toggle', 'delete', 'remove', 'reset_today'})
_SCHED_READ_ACTIONS = frozenset({'list', 'query', 'get', 'check'})
_SCHED_WRITE_ACTIONS = frozenset({'set_cell', 'swap', 'set_day', 'import_grid', 'update_kid', 'clear'})
_SCENE_ALIASES = {
    'normal': 'normal', 'wake': 'normal', 'restore': 'normal', '正常': 'normal', '正常模式': 'normal', '日常': 'normal', '日常模式': 'normal', '恢复': 'normal',
    'goodnight': 'goodnight', 'sleep': 'goodnight', 'night': 'goodnight', '晚安': 'goodnight', '晚安模式': 'goodnight', '哄睡': 'goodnight', '睡觉': 'goodnight',
    'quiet': 'quiet', 'meeting': 'quiet', 'nap': 'quiet', '静音': 'quiet', '静音模式': 'quiet', '免打扰': 'quiet', '午睡': 'quiet', '开会': 'quiet',
    'morning': 'morning', '早安': 'morning', '起床': 'morning',
    'status': 'status', '查询': 'status',
}

# Claude r70 (2026-12-14): Muse may say 大宝/二宝/爸/mom etc.; the home board only keeps exact family
# names (its FAMILY order: dad, mom, first kid, second kid), so map the common aliases onto that list.
_WHO_ALIAS_INDEX = {
    '爸': 0, '老爸': 0, '爸爸': 0, '父亲': 0, 'dad': 0, 'daddy': 0, 'father': 0,
    '妈': 1, '老妈': 1, '妈妈': 1, '母亲': 1, 'mom': 1, 'mum': 1, 'mommy': 1, 'mother': 1,
    '大宝': 2, '老大': 2, 'kid1': 2, '孩子1': 2,
    '二宝': 3, '老二': 3, 'kid2': 3, '孩子2': 3,
}
_SCENE_STATE_NAME = 'muse_scene.json'


def _map_family_who(raw: object, family: list[str]) -> str:
    """Return the family member a who/from value means, or '' when it names nobody on the board."""
    s = str(raw or '').strip()
    if not s or not family:
        return ''
    if s in family:
        return s
    idx = _WHO_ALIAS_INDEX.get(s.lower())
    if idx is not None and idx < len(family):
        return family[idx]
    hits = [f for f in family if f and (f in s or s in f)]
    return hits[0] if len(hits) == 1 else ''


def _confirm_flag(body: dict) -> tuple[bool, str | None]:
    raw = (body or {}).get('confirm')
    if raw is None:
        return False, None
    if not isinstance(raw, bool):
        return False, 'confirm 必须是布尔值'
    return raw, None


def _need_confirm_resp(what: str, **extra) -> web.Response:
    """Claude r70: bulk deletes and whole-table overwrites wait for the user's yes (confirm=true)."""
    out: dict[str, object] = {
        'ok': False,
        'need_confirm': True,
        'error': f'{what}，执行后无法恢复。请先把这件事原样告诉用户并得到明确同意，再带 confirm=true 重新调用。',
    }
    out.update(extra)
    return web.json_response(out, status=409)


def _scene_state_path(client) -> Path | None:
    env_p = (os.environ.get('THINKSMART_MUSE_SCENE_STATE') or '').strip()
    if env_p:
        return Path(env_p)
    a_dir = getattr(getattr(client, 'alarms', None), 'dir', None)
    return Path(a_dir) / _SCENE_STATE_NAME if a_dir else None


def save_scene_state(client) -> None:
    """Claude r70: keep quiet/goodnight on disk, so a client restart can still put the volume back."""
    p = _scene_state_path(client)
    if p is None:
        return
    sc = getattr(client, '_active_scene', None)
    name = str(sc.get('name') or 'normal') if isinstance(sc, dict) else 'normal'
    if name not in ('quiet', 'goodnight'):
        with contextlib.suppress(OSError):
            p.unlink()
        return
    q_until = float(getattr(client, '_quiet_until', 0.0) or 0.0)
    prev_v = sc.get('prev_volume')
    rec = {
        'name': name,
        'since': int(sc.get('since') or 0),
        'prev_volume': int(prev_v) if isinstance(prev_v, int) and not isinstance(prev_v, bool) and 0 < prev_v <= 100 else None,
        'quiet_until_wall': round(time.time() + (q_until - time.monotonic()), 1) if (name == 'quiet' and q_until > 0) else 0,
    }
    tmp_name = ''
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(p.parent), prefix=f'.{p.name}.', suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            json.dump(rec, fh, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
            with contextlib.suppress(OSError):
                os.fchmod(fh.fileno(), 0o600)
        os.replace(tmp_name, p)
        tmp_name = ''
    except OSError as exc:
        log.warning('cannot save the Muse scene state: %s', exc)
    finally:
        if tmp_name:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)


async def _client_cur_vol(client) -> int | None:
    if callable(getattr(client, 'device_volume', None)):
        with contextlib.suppress(Exception):
            v = await client.device_volume()
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(round(v))
    v = getattr(client, 'volume', None)
    return int(round(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


async def _client_set_vol(client, v: int) -> int | None:
    if callable(getattr(client, 'set_volume', None)):
        return await client.set_volume(max(0, min(100, int(v))), 'muse')
    return None


def _is_goodnight_expired(since: int, pol=None) -> bool:
    if since <= 0:
        return False
    if pol is None:
        pol = muse_api._muse_policy()
    exp_fn = getattr(pol, 'goodnight_scene_expired', None) if pol is not None else None
    if callable(exp_fn):
        return bool(exp_fn(since))
    return (time.time() - since) >= 14 * 3600


def _arm_quiet_restore(client, my_gen: int, delay_s: float, restore_v: int | None) -> None:
    """End a quiet scene after delay_s: normal mode, and the volume back if it is still muted."""

    async def _run() -> None:
        try:
            await asyncio.sleep(max(0.0, delay_s))
            lock = getattr(client, '_muse_scene_lock', None)
            if lock is None:
                lock = asyncio.Lock()
                client._muse_scene_lock = lock
            async with lock:
                if int(getattr(client, '_muse_scene_gen', 0)) != my_gen:
                    return
                client._quiet_until = 0.0
                cur_state = getattr(client, '_active_scene', None)
                if isinstance(cur_state, dict) and cur_state.get('name') == 'quiet':
                    client._active_scene = {'name': 'normal', 'since': int(time.time()), 'prev_volume': None}
                if restore_v is not None:
                    now_v = await _client_cur_vol(client)
                    if now_v is None or now_v <= 2:
                        await _client_set_vol(client, restore_v)
                await asyncio.to_thread(save_scene_state, client)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.debug('quiet scene restore failed', exc_info=True)

    client._scene_restore_task = asyncio.create_task(_run())


async def restore_scene_state(client) -> str | None:
    """Claude r70: at client start, resume a quiet scene that is still running or finish one that ran out
    while the client was down (volume back), and remember goodnight's volume for the morning."""
    p = _scene_state_path(client)
    if p is None or not p.is_file():
        return None
    try:
        rec = json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        rec = None
    if not isinstance(rec, dict):
        with contextlib.suppress(OSError):
            p.unlink()
        return None
    name = str(rec.get('name') or '')
    pv = rec.get('prev_volume')
    prev_v = int(pv) if isinstance(pv, int) and not isinstance(pv, bool) and 0 < pv <= 100 else None
    since = int(rec.get('since') or 0) if isinstance(rec.get('since'), (int, float)) else 0
    if name == 'quiet':
        try:
            rem = float(rec.get('quiet_until_wall') or 0) - time.time()
        except (TypeError, ValueError):
            rem = 0.0
        gen = int(getattr(client, '_muse_scene_gen', 0)) + 1
        client._muse_scene_gen = gen
        if 1.0 < rem <= 480 * 60 + 60:
            client._quiet_until = time.monotonic() + rem
            client._active_scene = {'name': 'quiet', 'since': since, 'prev_volume': prev_v}
            _arm_quiet_restore(client, gen, rem, prev_v)
            log.info('Muse quiet scene resumed after restart: %d s left', int(rem))
            return 'quiet_resumed'
        client._quiet_until = 0.0
        client._active_scene = {'name': 'normal', 'since': int(time.time()), 'prev_volume': None}
        if prev_v is not None:
            now_v = await _client_cur_vol(client)
            if now_v is None or now_v <= 2:
                await _client_set_vol(client, prev_v)
        with contextlib.suppress(OSError):
            p.unlink()
        log.info('Muse quiet scene ran out while the client was down: volume back to %s', prev_v)
        return 'quiet_restored'
    if name == 'goodnight':
        if _is_goodnight_expired(since):
            client._active_scene = {'name': 'normal', 'since': int(time.time()), 'prev_volume': None}
            with contextlib.suppress(OSError):
                p.unlink()
            log.info('Muse goodnight scene expired: reset to normal')
            return 'goodnight_expired'
        client._active_scene = {'name': 'goodnight', 'since': since, 'prev_volume': prev_v}
        return 'goodnight_resumed'
    with contextlib.suppress(OSError):
        p.unlink()
    return None


_MUSIC_ACTION_LABELS = {
    'pause': '已暂停播放',
    'resume': '已继续播放',
    'stop': '已停止播放',
    'next': '已切到下一首',
    'prev': '已切到上一首',
    'single': '已切换单曲循环',
    'loop': '已切换列表循环',
    'shuffle': '已切换随机播放',
    'fav': '已收藏当前曲目',
    'unfav': '已取消收藏',
}


def _summarize_music_result(action: str, parsed: dict, raw_out: object) -> tuple[str, str, str]:
    """Return clean (summary, title, artist) without exposing raw JSON payloads."""
    trk = parsed.get('track') if isinstance(parsed.get('track'), dict) else {}
    title = str(trk.get('title') or trk.get('name') or parsed.get('title') or '').strip()
    artist = str(trk.get('singer') or trk.get('artist') or parsed.get('artist') or '').strip()
    msg_val = str(parsed.get('message') or '').strip()
    if msg_val and not msg_val.startswith('{'):
        return msg_val[:240], title, artist
    if title:
        desc = f'{artist}《{title}》' if artist else f'《{title}》'
        st = str(parsed.get('state') or '').strip().lower()
        prefix = '正在播放：' if (action == 'play' or st == 'playing') else ''
        return f'{prefix}{desc}'[:240], title, artist
    amb_obj = parsed.get('ambient')
    if isinstance(amb_obj, dict):
        amb = str(amb_obj.get('name') or amb_obj.get('preset') or '').strip()
    else:
        amb = str(amb_obj or '').strip()
    if amb:
        return f'已切换助眠音：{amb}'[:240], '', ''
    timer_v = parsed.get('sleep') if parsed.get('sleep') is not None else parsed.get('sleep_timer')
    if timer_v:
        return f'已更新睡眠定时：{timer_v}'[:240], '', ''
    if isinstance(raw_out, str) and raw_out.strip() and not raw_out.strip().startswith('{'):
        return raw_out.strip()[:240], title, artist
    return (_MUSIC_ACTION_LABELS.get(action) or f'已完成音乐操作：{action}')[:240], title, artist


def _home_base() -> str:
    return (os.environ.get('THINKSMART_HOME_URL') or DEFAULT_HOME_URL).strip().rstrip('/') or DEFAULT_HOME_URL


def _music_base() -> str:
    return (os.environ.get('THINKSMART_QQMUSIC_URL') or DEFAULT_QQMUSIC_URL).strip().rstrip('/') or DEFAULT_QQMUSIC_URL


def _reject_json_const(token: str):
    raise ValueError(f'non-finite JSON constant: {token}')


async def _req_json_dict(request, *, required: bool = True) -> tuple[dict | None, web.Response | None]:
    try:
        raw = await request.text()
    except Exception:
        return None, web.json_response({'ok': False, 'error': '请求内容无法解析'}, status=400)
    if not raw or not raw.strip():
        if required:
            return None, web.json_response({'ok': False, 'error': '请求内容不能为空'}, status=400)
        return {}, None
    try:
        data = json.loads(raw, parse_constant=_reject_json_const)
    except (ValueError, TypeError):
        return None, web.json_response({'ok': False, 'error': '请求内容无法解析'}, status=400)
    if not isinstance(data, dict):
        return None, web.json_response({'ok': False, 'error': '无效参数'}, status=400)
    return data, None


def _opt_bool_strict(body: dict, key: str, default: bool = False) -> tuple[bool, str | None]:
    if key not in body or body[key] is None:
        return default, None
    val = body[key]
    if isinstance(val, bool):
        return val, None
    return default, f'{key} 必须是布尔值'


def _num_arg(val: object, lo: int, hi: int, name: str) -> int:
    if isinstance(val, bool):
        raise ValueError(f'{name} 必须是数字')
    try:
        fv = float(val)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{name} 必须是数字') from None
    if not math.isfinite(fv):
        raise ValueError(f'{name} 必须是有限数字')
    iv = int(round(fv))
    if not lo <= iv <= hi:
        raise ValueError(f'{name} 必须在 {lo} 到 {hi} 之间')
    return iv


def _int_strict(val: object, lo: int, hi: int, name: str) -> int:
    if isinstance(val, bool):
        raise ValueError(f'{name} 必须是整数')
    if isinstance(val, float) and (not math.isfinite(val) or not val.is_integer()):
        raise ValueError(f'{name} 必须是整数')
    try:
        iv = int(val)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{name} 必须是整数') from None
    if not lo <= iv <= hi:
        raise ValueError(f'{name} 必须在 {lo} 到 {hi} 之间')
    return iv


def _alarm_brief(it: dict) -> dict[str, object]:
    out: dict[str, object] = {}
    for k in ('id', 'kind', 'type', 'label', 'when', 'in', 'repeat'):
        v = it.get(k)
        if v not in (None, ''):
            out[k] = v
    if it.get('snoozed') is True:
        out['snoozed'] = True
    return out


def _norm_time_variants(raw: str) -> set[str]:
    s = str(raw or '').strip()
    m_ss = _TIME_HHMMSS_RE.fullmatch(s)
    if m_ss:
        s = m_ss.group(1)
    m = _TIME_HHMM_RE.fullmatch(s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return {f'{h}:{mi:02d}', f'{h:02d}:{mi:02d}'}
    return {s} if s else set()


def _alarm_time_matches(it: dict, variants: set[str]) -> bool:
    if not variants:
        return False
    when_s = str(it.get('when') or '')
    if any(re.search(rf'(?<!\d){re.escape(v)}(?!\d)', when_s) for v in variants):
        return True
    at_val = it.get('at')
    if not isinstance(at_val, bool) and isinstance(at_val, (int, float)):
        with contextlib.suppress(Exception):
            tz = _tz.get_local_tz() if _tz is not None else datetime.now().astimezone().tzinfo
            dt_local = datetime.fromtimestamp(float(at_val), tz)
            if f'{dt_local.hour:02d}:{dt_local.minute:02d}' in variants or f'{dt_local.hour}:{dt_local.minute:02d}' in variants:
                return True
    return False


def _is_med_alarm(it: dict) -> bool:
    lbl = str(it.get('label') or '').strip()
    return lbl.startswith('吃药提醒 · ') or '[吃药提醒]' in lbl


def _alarm_matches(it: dict, kw: str, time_vars: set[str]) -> bool:
    if time_vars and not _alarm_time_matches(it, time_vars):
        return False
    if not kw:
        return True
    kw_l = kw.lower()
    if any(kw_l in str(it.get(k) or '').lower() for k in ('label', 'when', 'type', 'repeat')):
        return True
    kw_vars = _norm_time_variants(kw) if _TIME_HHMM_RE.fullmatch(kw.strip()) or _TIME_HHMMSS_RE.fullmatch(kw.strip()) else set()
    return _alarm_time_matches(it, kw_vars)


def _msg_brief(m: dict) -> dict[str, object]:
    out: dict[str, object] = {}
    for k in ('id', 'text', 'who', 'source', 'kind', 'at', 'due', 'repeat', 'transcript'):
        v = m.get(k)
        if v not in (None, ''):
            out[k] = v
    if 'read_at' in m:
        out['read'] = m.get('read_at') is not None
    if m.get('fired') is True:
        out['fired'] = True
    return out


async def _maybe_await(res):
    return (await res) if inspect.isawaitable(res) else res


def _local_now_dt() -> datetime:
    if _tz is not None and callable(getattr(_tz, 'local_now', None)):
        return _tz.local_now()
    return datetime.now().astimezone()


def _parse_sched_day(raw: object, now_dt: datetime) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    s = raw.strip().lower()
    if s in ('today', '今天', '今日'):
        return str(now_dt.isoweekday())
    if s in ('tomorrow', '明天', '明日'):
        return str((now_dt + timedelta(days=1)).isoweekday())
    if s in ('后天',):
        return str((now_dt + timedelta(days=2)).isoweekday())
    return _SCHED_DAY_MAP.get(s)


def _resolve_kid(kids: list[dict], raw_kid: object) -> tuple[int | None, dict | None, str | None]:
    if not kids:
        return None, None, '课表数据为空'
    if raw_kid is None or (isinstance(raw_kid, str) and not raw_kid.strip()):
        return 0, kids[0], None
    q = str(raw_kid).strip().lower()
    for idx, kd in enumerate(kids):
        if str(kd.get('id') or '').lower() == q or str(kd.get('name') or '').strip().lower() == q:
            return idx, kd, None
    if q in ('1', '老大', '大宝', '第一个', 'kid1'):
        return 0, kids[0], None
    if q in ('2', '老二', '二宝', '第二个', 'kid2') and len(kids) > 1:
        return 1, kids[1], None
    sub_hits = [
        (idx, kd)
        for idx, kd in enumerate(kids)
        if (nm := str(kd.get('name') or '').strip().lower()) and (q in nm or nm in q)
    ]
    if len(sub_hits) == 1:
        return sub_hits[0][0], sub_hits[0][1], None
    if len(sub_hits) > 1:
        names = '、'.join(str(kd.get('name') or kd.get('id')) for _, kd in sub_hits)
        return None, None, f'找到多个匹配的孩子（{names}），请说全名或用 kid1/kid2'
    names = '、'.join(str(kd.get('name') or kd.get('id')) for kd in kids)
    return None, None, f'没有找到「{raw_kid}」，目前有：{names}'


def _sched_filled_cells(kid: dict) -> int:
    grid = kid.get('grid') if isinstance(kid.get('grid'), dict) else {}
    return sum(1 for col in grid.values() if isinstance(col, list) for cell in col if str(cell or '').strip())


def _compact_kid_schedule(kid: dict) -> dict[str, object]:
    periods = int(kid.get('periods') or 7)
    max_d = '6' if kid.get('has_sat') else '5'
    grid_raw = kid.get('grid') if isinstance(kid.get('grid'), dict) else {}
    grid_out: dict[str, list[str]] = {}
    for d in ('1', '2', '3', '4', '5', '6'):
        if d > max_d:
            continue
        col = grid_raw.get(d) if isinstance(grid_raw.get(d), list) else []
        grid_out[d] = [str(col[i] if i < len(col) else '') for i in range(periods)]
    return {
        'id': str(kid.get('id') or ''),
        'name': str(kid.get('name') or ''),
        'periods': periods,
        'am_periods': int(kid.get('am_periods') or 4),
        'has_sat': bool(kid.get('has_sat')),
        'grid': grid_out,
    }


def _resolve_checkin_slot(raw: object, item_times: list[str] | None = None) -> str:
    s = str(raw or '').strip()
    if s in _CHECKIN_FUZZY_PERIODS and item_times:
        lo_h, hi_h = _CHECKIN_FUZZY_PERIODS[s]
        cands = []
        for hm in item_times:
            m_t = _TIME_HHMM_RE.fullmatch(str(hm).strip())
            if m_t:
                hr = int(m_t.group(1))
                if lo_h <= hr < hi_h:
                    cands.append(hm)
        if cands:
            return cands[0]
    return _norm_slot_str(s)


def _norm_slot_str(raw: object) -> str:
    s = str(raw or '').strip()
    if s in _CHECKIN_SLOT_ALIAS:
        return _CHECKIN_SLOT_ALIAS[s]
    m_ss = _TIME_HHMMSS_RE.fullmatch(s)
    if m_ss:
        s = m_ss.group(1)
    m = _TIME_HHMM_RE.fullmatch(s)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f'{h:02d}:{mi:02d}'
    return ''


def _checkin_brief(it: dict, today_log: dict, due_map: dict) -> dict[str, object]:
    cid = str(it.get('id') or '')
    times = [str(hm) for hm in (it.get('times') or [])]
    slot_status = []
    for hm in times:
        k = f'{cid}|{hm}'
        done_at = today_log.get(k)
        slot_status.append({
            'slot': hm,
            'done': bool(done_at),
            **({'done_at': done_at} if done_at else {}),
            'due': bool(due_map.get(k)),
        })
    return {
        'id': cid,
        'title': str(it.get('title') or ''),
        'who': str(it.get('who') or ''),
        'cat': str(it.get('cat') or 'med'),
        'meal': str(it.get('meal') or '饭后'),
        'cyc': str(it.get('cyc') or 'daily'),
        'days': int(it.get('days') or 0),
        'enabled': bool(it.get('enabled', True)),
        'active_today': bool(it.get('active_today', True)),
        'day_badge': str(it.get('day_badge') or ''),
        'times': times,
        'slot_status': slot_status,
    }


async def _standalone_local_http(
    base: str,
    path: str,
    *,
    method: str = 'GET',
    payload: dict | None = None,
    timeout_s: float = 3.0,
) -> tuple[int, dict | None]:
    url = f"{base.rstrip('/')}{path}"
    hdrs: dict[str, str] = {'X-TS-Internal': '1'}
    if payload is not None:
        hdrs['Content-Type'] = 'application/json'
    try:
        async with aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=timeout_s)) as sess:
            req_fn = sess.post if method == 'POST' else sess.get
            kw: dict[str, object] = {'headers': hdrs}
            if payload is not None:
                kw['json'] = payload
            async with req_fn(url, **kw) as resp:
                raw_txt = await resp.text()
                data = None
                if raw_txt.strip():
                    with contextlib.suppress(ValueError):
                        parsed_d = json.loads(raw_txt)
                        if isinstance(parsed_d, dict):
                            data = parsed_d
                if data is None and raw_txt.strip() and resp.status >= 400:
                    data = {'ok': False, 'error': raw_txt.strip()[:240]}
                return int(resp.status), data
    except Exception as exc:
        log.debug('muse standalone local call failed %s: %s', url, exc)
        return 0, None


async def run_device_scene(
    client,
    body: dict,
    *,
    get_plugins: Callable[[], object],
    get_policy: Callable[[], object],
    check_perm: bool = True,
    http_call=None,
    say_fn=None,
) -> web.Response:
    """Shared scene executor for Muse Unix hook and big-screen Home UI quick controls."""
    plg = get_plugins()
    plg_fn = getattr(plg, 'is_plugin_enabled', None)

    def _plg_on(pid: str) -> bool:
        return bool(plg_fn(pid)) if callable(plg_fn) else True

    pol = get_policy()

    def _perm_allowed(perm_key: str) -> bool:
        if not check_perm:
            return True
        if pol is not None and callable(getattr(pol, 'is_allowed', None)):
            return bool(pol.is_allowed(perm_key))
        return True

    def _eval_dnd(urgent: bool = False, *, ignore_screen: bool = False) -> dict[str, object]:
        if pol is not None and callable(getattr(pol, 'evaluate_dnd', None)):
            return dict(pol.evaluate_dnd(client, urgent=urgent, ignore_screen=ignore_screen))
        return {'enabled': False, 'active': False, 'silent': False, 'reason': 'daytime', 'allow_urgent': True}

    raw_sc = str((body or {}).get('scene') or 'status').strip().lower()
    scene = _SCENE_ALIASES.get(raw_sc)
    if scene is None:
        return web.json_response({'ok': False, 'error': f'不支持的场景模式: {raw_sc}（支持 normal/goodnight/quiet/status）'}, status=400)

    if check_perm and not _plg_on('muse'):
        return web.json_response({'ok': False, 'disabled': True, 'error': 'Muse 插件未开启'}, status=409)

    if scene == 'status':
        if check_perm and not (_perm_allowed('device_display') or _perm_allowed('device_status')):
            return web.json_response({'ok': False, 'forbidden': True, 'permission': 'device_display', 'error': '管理后台未开启 Muse 屏幕控制或状态查询权限'}, status=403)
        snap = client._scene_snapshot() if callable(getattr(client, '_scene_snapshot', None)) else {'name': 'normal', 'quiet_remaining_s': 0, 'since': 0}
        return web.json_response({'ok': True, 'scene': snap, 'night_dnd': _eval_dnd(urgent=False)})

    if check_perm and not _perm_allowed('device_display'):
        lbl_fn = getattr(pol, 'permission_label', None) if pol is not None else None
        lbl = lbl_fn('device_display') if callable(lbl_fn) else 'device_display'
        return web.json_response({'ok': False, 'forbidden': True, 'permission': 'device_display', 'error': f'管理后台未开启 Muse「{lbl}」权限'}, status=403)

    # Validate ALL parameters BEFORE acquiring lock, cancelling active timers, or mutating state
    req_vol = None
    if body.get('volume') is not None:
        try:
            req_vol = _int_strict(body['volume'], 0, 100, 'volume')
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)

    mins = 30 if scene == 'goodnight' else (60 if scene == 'quiet' else 0)
    if scene == 'goodnight' and body.get('minutes') is not None:
        try:
            mins = _int_strict(body['minutes'], 0, 480, 'minutes')
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
    elif scene == 'quiet' and body.get('minutes') is not None:
        try:
            mins = _int_strict(body['minutes'], 1, 480, 'minutes')
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)

    speak_flag = True
    if scene == 'morning':
        speak_flag, sp_err = _opt_bool_strict(body, 'speak', True)
        if sp_err:
            return web.json_response({'ok': False, 'error': sp_err}, status=400)

    sv_mode = str(body.get('screensaver') or 'off').strip().lower()
    if scene == 'goodnight' and sv_mode not in ('off', 'blank', 'none', 'black', 'flip', 'classic', 'photo'):
        return web.json_response({'ok': False, 'error': 'screensaver 必须是 off / black / flip / classic / photo'}, status=400)

    lock = getattr(client, '_muse_scene_lock', None)
    if lock is None:
        lock = asyncio.Lock()
        client._muse_scene_lock = lock
    do_http = http_call or _standalone_local_http

    def _cancel_restore() -> int:
        nxt_g = int(getattr(client, '_muse_scene_gen', 0)) + 1
        client._muse_scene_gen = nxt_g
        old_t = getattr(client, '_scene_restore_task', None)
        if old_t is not None and not old_t.done():
            old_t.cancel()
        client._scene_restore_task = None
        return nxt_g

    async def _cur_vol() -> int | None:
        if callable(getattr(client, 'device_volume', None)):
            with contextlib.suppress(Exception):
                v = await client.device_volume()
                if isinstance(v, (int, float)):
                    return int(round(v))
        v = getattr(client, 'volume', None)
        return int(round(v)) if isinstance(v, (int, float)) else None

    async def _set_vol(v: int) -> int | None:
        if callable(getattr(client, 'set_volume', None)):
            return await client.set_volume(max(0, min(100, int(v))), 'muse')
        return None

    async def _blank_or_saver(sv_m: str) -> str:
        mode = (sv_m or 'off').strip().lower()
        if mode in ('black', 'flip', 'classic', 'photo') and callable(getattr(client, 'preview_screensaver', None)):
            if mode in ('flip', 'classic', 'photo') and str(getattr(client, 'screen_phase', 'awake') or 'awake').lower() == 'blank' and callable(getattr(client, 'control_display', None)):
                await client.control_display(power='on')
            await client.preview_screensaver(style=mode)
            return mode
        client._blank_after_reply = False
        client._preview_style = None
        client._screen_preview = False
        scr = getattr(client, 'screen', None)
        if scr is not None and callable(getattr(scr, 'blank_now', None)):
            scr.blank_now()
        client.screen_phase = 'blank'
        client.screen_night = False
        if callable(getattr(client, 'set_state', None)):
            client.set_state(getattr(client, 'state', 'idle'))
        ev = getattr(client, 'events', None)
        if ev is not None and callable(getattr(ev, 'publish', None)):
            ev.publish('screen', {'phase': 'blank', 'reason': 'muse_scene'})
        return 'off'

    async def _wake_screen(*, restore_auto_brightness: bool = False) -> None:
        if callable(getattr(client, 'control_display', None)):
            with contextlib.suppress(Exception):
                kw_cd = {'power': 'on', 'auto_brightness': True} if restore_auto_brightness else {'power': 'on'}
                await client.control_display(**kw_cd)
        if callable(getattr(client, 'wake_screensaver', None)):
            with contextlib.suppress(Exception):
                await client.wake_screensaver()
        client.screen_phase = 'awake'
        client.screen_night = False

    def _cancel_non_urgent_say() -> None:
        cancel_fn = getattr(client, 'cancel_internal_say', None)
        if callable(cancel_fn):
            for mtag in ('muse_replay', 'muse_reply', 'muse_done', 'muse-done', 'muse-notify', 'muse-card'):
                with contextlib.suppress(Exception):
                    cancel_fn(mtag)

    async def _stop_sleep_sound_if_active() -> bool:
        if not _plg_on('qqmusic') or (check_perm and not _perm_allowed('device_music')):
            return False
        st_m, m_json = await do_http(_music_base(), '/api/music/status?omit_heavy=1', timeout_s=2.0)
        if st_m == 200 and isinstance(m_json, dict) and (m_json.get('sleep_session') or m_json.get('ambient')):
            try:
                if m_json.get('sleep_session'):
                    await _bridge.dispatch_ecosystem_tool('self.music.sleep_timer', {'stop_sleep': True})
                elif m_json.get('ambient'):
                    await _bridge.dispatch_ecosystem_tool('self.music.ambient', {'preset': 'off'})
                return True
            except Exception:
                return False
        return False

    def _queue_morning_say(text: str) -> tuple[bool, str | None]:
        if say_fn is not None:
            return say_fn(text, tag='muse-notify')
        if not callable(getattr(client, 'say_internal', None)):
            return False, '语音客户端未就绪'
        tasks = getattr(client, '_proactive_tasks', None)
        if tasks is None:
            tasks = client._proactive_tasks = set()
        t = asyncio.create_task(client.say_internal(text.strip()[:240], tag='muse-notify'))
        tasks.add(t)
        t.add_done_callback(tasks.discard)
        return True, None

    async with lock:
        cur_sc = getattr(client, '_active_scene', None)
        if isinstance(cur_sc, dict) and cur_sc.get('name') == 'goodnight' and _is_goodnight_expired(int(cur_sc.get('since') or 0), pol=pol):
            cur_sc = {'name': 'normal', 'since': 0, 'prev_volume': None}
            client._active_scene = cur_sc
        saved_prev_vol = cur_sc.get('prev_volume') if isinstance(cur_sc, dict) else None

        if scene == 'goodnight':
            notes: list[str] = []
            try:
                sv_applied = await _blank_or_saver(sv_mode)
            except ValueError as exc:
                return web.json_response({'ok': False, 'error': str(exc)}, status=409)
            except OSError as exc:
                return web.json_response({'ok': False, 'error': str(exc) or '屏保切换失败'}, status=503)
            _cancel_restore()
            _cancel_non_urgent_say()
            client._quiet_until = 0.0
            cur_v = await _cur_vol()
            prev_v = saved_prev_vol if (isinstance(saved_prev_vol, int) and saved_prev_vol > 0) else (cur_v if (cur_v is not None and cur_v > 0) else None)
            sound = str(body.get('sound') or '雨声').strip()[:40]
            want_music = bool(mins > 0 and sound.lower() not in ('none', 'off', '无', '关') and _plg_on('qqmusic') and (not check_perm or _perm_allowed('device_music')))
            if req_vol is not None:
                target_v = req_vol
            elif cur_v is not None and cur_v > 35:
                target_v = 35
            elif want_music and (cur_v is None or cur_v < 15):
                target_v = min(prev_v, 25) if (isinstance(prev_v, int) and prev_v > 0) else 25
            else:
                target_v = None
            notes.append('已息屏' if sv_applied == 'off' else f'已切到 {sv_applied} 屏保')

            music_started = False
            music_error = ''
            if want_music:
                try:
                    m_raw = await _bridge.dispatch_ecosystem_tool('self.music.play', {'query': sound, 'sleep_minutes': mins})
                    m_obj = json.loads(m_raw) if isinstance(m_raw, str) and m_raw.strip().startswith('{') else {}
                    if isinstance(m_obj, dict) and m_obj.get('ok') is False:
                        music_error = str(m_obj.get('error') or '助眠音频启动失败')
                    else:
                        music_started = True
                        notes.append(f'已开启 {sound} 助眠（{mins} 分钟定时）')
                except Exception as exc:
                    music_error = str(exc) or '助眠音频启动失败'
            elif _plg_on('qqmusic') and (not check_perm or _perm_allowed('device_music')):
                st_m, m_json = await do_http(_music_base(), '/api/music/status?omit_heavy=1', timeout_s=2.0)
                if st_m == 200 and isinstance(m_json, dict) and (m_json.get('playing') or m_json.get('ambient') or m_json.get('sleep_session')):
                    with contextlib.suppress(Exception):
                        if m_json.get('playing'):
                            await _bridge.dispatch_ecosystem_tool('self.music.control', {'action': 'pause'})
                        if m_json.get('sleep_session'):
                            await _bridge.dispatch_ecosystem_tool('self.music.sleep_timer', {'stop_sleep': True})
                        elif m_json.get('ambient'):
                            await _bridge.dispatch_ecosystem_tool('self.music.ambient', {'preset': 'off'})
                        notes.append('已暂停播放')

            if target_v is not None:
                vv = await _set_vol(target_v)
                if vv is not None:
                    notes.append(f'音量调至 {vv}%')

            notes.append('非紧急消息已静默（闹钟保留）')
            client._active_scene = {'name': 'goodnight', 'since': int(time.time()), 'prev_volume': prev_v}
            await asyncio.to_thread(save_scene_state, client)
            out_gn: dict[str, object] = {'ok': True, 'scene': 'goodnight', 'notes': notes, 'message': '晚安模式已开启：' + '、'.join(notes)}
            if music_error:
                out_gn['music_error'] = music_error
            return web.json_response(out_gn)

        if scene == 'quiet':
            gen_cur = _cancel_restore()
            _cancel_non_urgent_say()
            cur_v = await _cur_vol()
            prev_v = saved_prev_vol if (isinstance(saved_prev_vol, int) and saved_prev_vol > 0) else (cur_v if (cur_v is not None and cur_v > 0) else None)
            notes = ['保持亮屏可用']
            if _plg_on('qqmusic') and (not check_perm or _perm_allowed('device_music')):
                st_m, m_json = await do_http(_music_base(), '/api/music/status?omit_heavy=1', timeout_s=2.0)
                if st_m == 200 and isinstance(m_json, dict) and (m_json.get('playing') or m_json.get('ambient') or m_json.get('sleep_session')):
                    with contextlib.suppress(Exception):
                        if m_json.get('playing'):
                            await _bridge.dispatch_ecosystem_tool('self.music.control', {'action': 'pause'})
                        if m_json.get('sleep_session'):
                            await _bridge.dispatch_ecosystem_tool('self.music.sleep_timer', {'stop_sleep': True})
                        elif m_json.get('ambient'):
                            await _bridge.dispatch_ecosystem_tool('self.music.ambient', {'preset': 'off'})
                        notes.append('已暂停播放')
            await _set_vol(0)
            notes.append('音量已静音至 0%')
            client._quiet_until = time.monotonic() + mins * 60
            client._active_scene = {'name': 'quiet', 'since': int(time.time()), 'prev_volume': prev_v}
            notes.append(f'非紧急播报将静默 {mins} 分钟（闹钟保留）')
            await asyncio.to_thread(save_scene_state, client)
            _arm_quiet_restore(client, gen_cur, float(mins * 60), prev_v)
            return web.json_response({'ok': True, 'scene': 'quiet', 'minutes': mins, 'message': '静音模式已开启：' + '、'.join(notes)})

        if scene == 'morning':
            _cancel_restore()
            client._quiet_until = 0.0
            was_goodnight = isinstance(cur_sc, dict) and cur_sc.get('name') == 'goodnight'
            await _wake_screen()
            notes = ['已唤醒屏幕']
            if was_goodnight and await _stop_sleep_sound_if_active():
                notes.append('已关闭夜间助眠声')
            cur_v = await _cur_vol()
            restore_v = req_vol if req_vol is not None else (saved_prev_vol if (isinstance(saved_prev_vol, int) and saved_prev_vol > 0) else (55 if (cur_v is not None and cur_v < 35) else None))
            if restore_v is not None:
                vv = await _set_vol(restore_v)
                if vv is not None:
                    notes.append(f'音量恢复至 {vv}%')
            client._active_scene = {'name': 'normal', 'since': int(time.time()), 'prev_volume': None}
            await asyncio.to_thread(save_scene_state, client)

            brief_parts: list[str] = []
            if _perm_allowed('home_read'):
                st_w, w_json = await do_http(_home_base(), '/api/home/weather', timeout_s=2.0)
                if st_w == 200 and isinstance(w_json, dict) and w_json.get('ok'):
                    nw = w_json.get('now') if isinstance(w_json.get('now'), dict) else {}
                    brief_parts.append(f"今天{w_json.get('city', '')}{nw.get('text', '')}，{nw.get('temp', '')}度")
                if _plg_on('schedule'):
                    st_s, s_json = await do_http(_home_base(), '/api/home/schedules', timeout_s=2.0)
                    if st_s == 200 and isinstance(s_json, dict):
                        wd = str(_local_now_dt().isoweekday())
                        if wd != '7':
                            for kd in (s_json.get('kids') or [])[:2]:
                                if isinstance(kd, dict):
                                    per_cap = int(kd.get('periods') or 9)
                                    sat_ok = True if 'has_sat' not in kd else bool(kd.get('has_sat'))
                                    if wd == '6' and not sat_ok:
                                        continue
                                    col = [str(s).strip() for s in (((kd.get('grid') or {}).get(wd) or [])[:per_cap]) if str(s).strip()]
                                    if col:
                                        brief_parts.append(f"{kd.get('name', '')}今日课程{'、'.join(col[:5])}")
            morning_txt = '早安！' + ('；'.join(brief_parts) if brief_parts else '祝今天心情愉快。')
            spoken = False
            if speak_flag and _perm_allowed('notify_card') and not _eval_dnd(urgent=False, ignore_screen=True).get('silent'):
                spoken, _ = _queue_morning_say(muse_api.clean_for_tts(morning_txt, max_chars=muse_api.MAX_SPEAK_CHARS) or morning_txt)
            return web.json_response({'ok': True, 'scene': 'morning', 'spoken': spoken, 'notes': notes, 'brief': morning_txt, 'message': f"早安模式已就绪：{'、'.join(notes)}"})

        # normal / wake
        _cancel_restore()
        client._quiet_until = 0.0
        await _wake_screen(restore_auto_brightness=True)
        notes = ['已唤醒屏幕并开启自动亮度']
        if await _stop_sleep_sound_if_active():
            notes.append('已关闭夜间助眠声')
        cur_v = await _cur_vol()
        if req_vol is not None:
            restore_v = req_vol
        elif isinstance(saved_prev_vol, int) and saved_prev_vol > 0:
            restore_v = saved_prev_vol
        elif cur_v is not None and cur_v <= 2:
            restore_v = 55
        else:
            restore_v = None
        if restore_v is not None:
            vv = await _set_vol(restore_v)
            if vv is not None:
                notes.append(f'音量已恢复至 {vv}%')
        client._active_scene = {'name': 'normal', 'since': int(time.time()), 'prev_volume': None}
        await asyncio.to_thread(save_scene_state, client)
        return web.json_response({'ok': True, 'scene': 'normal', 'notes': notes, 'message': '已切换为正常模式：' + '、'.join(notes)})


def register_hook_routes(
    hook: web.Application,
    client,
    *,
    get_plugins: Callable[[], object],
    get_policy: Callable[[], object],
    create_alarm_fn,
) -> None:
    """Attach all Unix-socket Muse reverse-control endpoints onto `hook`."""
    say_tasks: set[asyncio.Task] = set()
    _sess_box: dict[str, aiohttp.ClientSession | None] = {'sess': None}

    def _get_sess() -> aiohttp.ClientSession:
        sess = _sess_box['sess']
        if sess is None or sess.closed:
            sess = aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=6.0))
            _sess_box['sess'] = sess
        return sess

    async def _close_sess(_app) -> None:
        for t in list(say_tasks):
            if not t.done():
                t.cancel()
        if say_tasks:
            with contextlib.suppress(Exception):
                await asyncio.gather(*list(say_tasks), return_exceptions=True)
            say_tasks.clear()
        sess = _sess_box['sess']
        _sess_box['sess'] = None
        if sess is not None and not sess.closed:
            with contextlib.suppress(Exception):
                await sess.close()

    hook.on_cleanup.append(_close_sess)

    def _plg_on(pid: str) -> bool:
        plg = get_plugins()
        fn = getattr(plg, 'is_plugin_enabled', None)
        return bool(fn(pid)) if callable(fn) else True

    def _require_perm(perm_key: str) -> web.Response | None:
        if not _plg_on('muse'):
            return web.json_response({'ok': False, 'disabled': True, 'error': 'Muse 插件未开启'}, status=409)
        pol = get_policy()
        if pol is not None:
            is_ok = getattr(pol, 'is_allowed', None)
            if callable(is_ok) and not is_ok(perm_key):
                lbl_fn = getattr(pol, 'permission_label', None)
                lbl = lbl_fn(perm_key) if callable(lbl_fn) else perm_key
                return web.json_response(
                    {'ok': False, 'forbidden': True, 'permission': perm_key, 'error': f'管理后台未开启 Muse「{lbl}」权限'},
                    status=403,
                )
        return None

    def _eval_dnd(urgent: bool = False, *, ignore_screen: bool = False) -> dict[str, object]:
        pol = get_policy()
        if pol is not None and callable(getattr(pol, 'evaluate_dnd', None)):
            return dict(pol.evaluate_dnd(client, urgent=urgent, ignore_screen=ignore_screen))
        return {'enabled': False, 'active': False, 'silent': False, 'reason': 'daytime', 'allow_urgent': True}

    def _perm_allowed(perm_key: str) -> bool:
        pol = get_policy()
        if pol is not None and callable(getattr(pol, 'is_allowed', None)):
            return bool(pol.is_allowed(perm_key))
        return True

    def _quiet_muted_restore_volume() -> int | None:
        """Claude r70: quiet/goodnight can mute the speaker (volume <= 2). An urgent message that is
        allowed through must still be heard: return the volume to speak it at, or None otherwise."""
        sc = getattr(client, '_active_scene', None)
        if not isinstance(sc, dict):
            return None
        s_name = sc.get('name')
        if s_name == 'quiet':
            if float(getattr(client, '_quiet_until', 0.0) or 0.0) <= time.monotonic():
                return None
        elif s_name == 'goodnight':
            if _is_goodnight_expired(int(sc.get('since') or 0), pol=get_policy()):
                return None
        else:
            return None
        cur = getattr(client, 'volume', None)
        if not isinstance(cur, (int, float)) or isinstance(cur, bool) or cur > 2:
            return None
        pv = sc.get('prev_volume')
        return int(pv) if isinstance(pv, int) and not isinstance(pv, bool) and 0 < pv <= 100 else 50

    def _queue_say(text: str, tag: str = 'muse-notify', *, urgent: bool = False) -> tuple[bool, str | None]:
        if not callable(getattr(client, 'say_internal', None)):
            return False, '语音客户端未就绪'
        say_tasks.difference_update([t for t in say_tasks if t.done()])
        if len(say_tasks) >= _MAX_SAY_TASKS:
            return False, '语音播报队列已满，请稍后再试'
        loud_v = _quiet_muted_restore_volume() if urgent else None
        if loud_v is not None and callable(getattr(client, 'broadcast_internal', None)):
            # crash-safe hold: the speaker goes back to the muted level right after this message
            t = asyncio.create_task(client.broadcast_internal(text.strip()[:240], volume=loud_v, repeat=1, chime=True, tag=tag))
            say_tasks.add(t)
            t.add_done_callback(say_tasks.discard)
            return True, None
        t = asyncio.create_task(client.say_internal(text.strip()[:240], tag=tag))
        say_tasks.add(t)
        t.add_done_callback(say_tasks.discard)
        return True, None

    async def _log_inbox(text: str, status: str, *, silent: bool = False, urgent: bool = False, card: dict | None = None) -> dict | None:
        entry: dict[str, object] = {
            'role': 'muse',
            'status': status,
            'source': 'cloud',
            'text': text,
        }
        if silent:
            entry['silent'] = True
        if urgent:
            entry['urgent'] = True
        if card is not None:
            entry['card'] = card
        return await asyncio.to_thread(muse_api.append_inbox, entry)

    async def _local_http(base: str, path: str, *, method: str = 'GET', payload: dict | None = None, timeout_s: float = 3.0) -> tuple[int, dict | None]:
        url = f"{base.rstrip('/')}{path}"
        hdrs: dict[str, str] = {'X-TS-Internal': '1'}
        if payload is not None:
            hdrs['Content-Type'] = 'application/json'
        try:
            sess = _get_sess()
            req_fn = sess.post if method == 'POST' else sess.get
            kw: dict[str, object] = {'headers': hdrs, 'timeout': aiohttp.ClientTimeout(total=timeout_s)}
            if payload is not None:
                kw['json'] = payload
            async with req_fn(url, **kw) as resp:
                raw_txt = await resp.text()
                data = None
                if raw_txt.strip():
                    with contextlib.suppress(ValueError):
                        parsed_d = json.loads(raw_txt)
                        if isinstance(parsed_d, dict):
                            data = parsed_d
                if data is None and raw_txt.strip() and resp.status >= 400:
                    data = {'ok': False, 'error': raw_txt.strip()[:240]}
                return int(resp.status), data
        except Exception as exc:
            log.debug('muse hook local call failed %s: %s', url, exc)
            return 0, None

    # ---- Legacy upgraded: /say & /alarm ----

    async def hook_say(request):
        err_resp = _require_perm('notify_card')
        if err_resp is not None:
            return err_resp
        body, err = await _req_json_dict(request, required=True)
        if err is not None:
            return err
        text = body.get('text')
        if not isinstance(text, str) or not text.strip():
            return web.json_response({'ok': False, 'error': '缺少播报文本'}, status=400)
        urgent, u_err = _opt_bool_strict(body, 'urgent', False)
        if u_err:
            return web.json_response({'ok': False, 'error': u_err}, status=400)
        dnd = _eval_dnd(urgent=urgent)
        if dnd.get('silent'):
            return web.json_response({'ok': True, 'queued': False, 'silent': True, 'reason': dnd.get('reason', 'night_dnd')})
        raw_tag = str(body.get('tag') or 'muse-notify').strip()
        tag = raw_tag if raw_tag in ('muse-notify', 'muse-card') else 'muse-notify'
        ok_say, say_err = _queue_say(text, tag=tag, urgent=urgent)
        if not ok_say:
            status = 429 if say_err and '队列' in say_err else 503
            return web.json_response({'ok': False, 'error': say_err or '无法播报'}, status=status)
        return web.json_response({'ok': True, 'queued': True, 'silent': False, 'reason': dnd.get('reason', 'daytime')})

    async def _fetch_desk_timer() -> dict | None:
        st_c, st_j = await _local_http(_home_base(), '/api/home/state', timeout_s=2.0)
        if st_c == 200 and isinstance(st_j, dict):
            tmr = st_j.get('timer')
            if isinstance(tmr, dict) and tmr.get('phase') in ('running', 'paused'):
                return tmr
        return None

    async def _stop_desk_timer() -> tuple[dict | None, str | None]:
        tmr = await _fetch_desk_timer()
        if tmr is None:
            return None, None
        try:
            await _bridge.dispatch_ecosystem_tool('self.home.timer', {'action': 'stop'})
            return tmr, None
        except Exception as exc:
            return tmr, str(exc) or '停止主页倒计时失败'

    async def hook_alarm(request):
        err_resp = _require_perm('alarms')
        if err_resp is not None:
            return err_resp
        if not _plg_on('alarms'):
            return web.json_response({'ok': False, 'disabled': True, 'error': '闹钟 插件未开启'}, status=409)
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err
        act = str(body.get('action') or 'create').strip().lower()
        if act in ('create', 'add', 'set'):
            return await create_alarm_fn(client, body)

        kind = None
        if body.get('kind') not in (None, ''):
            raw_k = body.get('kind')
            if not isinstance(raw_k, str):
                return web.json_response({'ok': False, 'error': 'kind 必须是字符串'}, status=400)
            kind = raw_k.strip().lower()
            if kind not in _ALARM_KINDS:
                return web.json_response({'ok': False, 'error': 'kind 必须是 alarm、reminder 或 timer'}, status=400)

        av = client.alarm_view() if callable(getattr(client, 'alarm_view', None)) else {'items': [], 'synced': True}
        if not isinstance(av, dict):
            av = {'items': [], 'synced': True}

        if act in ('list', 'query', 'get'):
            items = [_alarm_brief(i) for i in (av.get('items') or []) if isinstance(i, dict) and (not kind or i.get('kind') == kind)]
            if kind in (None, 'timer'):
                tmr = await _fetch_desk_timer()
                if tmr is not None:
                    desk_item: dict[str, object] = {
                        'id': 0,
                        'kind': 'timer',
                        'type': '主页正向计时' if tmr.get('mode') == 'stopwatch' else '主页倒计时',
                        'phase': tmr.get('phase'),
                    }
                    if tmr.get('label'):
                        desk_item['label'] = str(tmr['label'])
                    if tmr.get('mode') != 'stopwatch' and tmr.get('remaining') is not None:
                        desk_item['remaining_seconds'] = int(round(float(tmr.get('remaining') or 0)))
                    items.insert(0, desk_item)
            ring_obj = av.get('ringing') if isinstance(av.get('ringing'), dict) else {}
            ringing = [_alarm_brief(i) for i in (ring_obj.get('items') or []) if isinstance(i, dict)]
            summary = '；'.join(
                (
                    f"#{it['id']} {it.get('when') or it.get('in') or it.get('type', '')} {it.get('label', '')}".strip()
                    + (f"（剩{it['remaining_seconds']}秒）" if isinstance(it.get('remaining_seconds'), int) else '')
                )
                for it in items
            ) or '当前没有闹钟或提醒'
            return web.json_response({
                'ok': True,
                'action': 'list',
                'items': items,
                'count': len(items),
                'ringing': ringing,
                'synced': bool(av.get('synced', True)),
                'summary': summary,
            })

        if act in ('delete', 'remove', 'cancel'):
            all_flag, a_err = _opt_bool_strict(body, 'all', False)
            if a_err:
                return web.json_response({'ok': False, 'error': a_err}, status=400)
            id_val = None
            if body.get('id') not in (None, ''):
                try:
                    id_val = _int_strict(body['id'], 0, 10**9, 'id')
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            raw_kw = body.get('keyword') if body.get('keyword') is not None else body.get('label')
            if raw_kw is not None and not isinstance(raw_kw, str):
                return web.json_response({'ok': False, 'error': 'keyword 必须是字符串'}, status=400)
            kw = str(raw_kw or '').strip()
            raw_t = body.get('time')
            if raw_t is not None and not isinstance(raw_t, str):
                return web.json_response({'ok': False, 'error': 'time 必须是字符串'}, status=400)
            time_vars = _norm_time_variants(str(raw_t or '')) if raw_t else set()

            raw_items = [i for i in (av.get('items') or []) if isinstance(i, dict) and (not kind or i.get('kind') == kind)]
            brief_cand = [_alarm_brief(i) for i in raw_items]
            del_fn = getattr(client, 'delete_alarm', None)
            if id_val != 0 and not callable(del_fn):
                return web.json_response({'ok': False, 'error': '闹钟删除能力未就绪'}, status=503)

            if id_val is not None:
                if id_val == 0:
                    tmr, t_err = await _stop_desk_timer()
                    if t_err:
                        return web.json_response({'ok': False, 'error': t_err}, status=502)
                    if tmr is None:
                        return web.json_response({'ok': False, 'error': '当前没有运行中的主页倒计时', 'items': brief_cand}, status=404)
                    d_item = {'id': 0, 'kind': 'timer', 'type': '主页正向计时' if tmr.get('mode') == 'stopwatch' else '主页倒计时'}
                    if tmr.get('label'):
                        d_item['label'] = str(tmr['label'])
                    return web.json_response({'ok': True, 'action': 'delete', 'deleted': [d_item], 'count': 1, 'message': '已停止主页倒计时'})
                gone = await _maybe_await(del_fn(id_val))
                if not gone:
                    return web.json_response({'ok': False, 'error': f'没有找到 id 为 {id_val} 的闹钟或提醒', 'items': brief_cand}, status=404)
                return web.json_response({
                    'ok': True,
                    'action': 'delete',
                    'deleted': [_alarm_brief(gone)],
                    'count': 1,
                    'message': f"已删除{gone.get('type') or '闹钟'}「{gone.get('label') or id_val}」",
                })

            if all_flag:
                conf_ok, conf_err = _confirm_flag(body)
                if conf_err:
                    return web.json_response({'ok': False, 'error': conf_err}, status=400)
                if not conf_ok:
                    del_cand = [_alarm_brief(i) for i in raw_items if not _is_med_alarm(i)]
                    tmr_now = await _fetch_desk_timer() if kind in (None, 'timer') else None
                    if tmr_now is not None:
                        del_cand.append({'id': 0, 'kind': 'timer', 'type': '主页正向计时' if tmr_now.get('mode') == 'stopwatch' else '主页倒计时'})
                    if del_cand:
                        return _need_confirm_resp(f'这会删除全部 {len(del_cand)} 个闹钟/提醒/计时（吃药提醒不受影响）', items=del_cand)
                deleted: list[dict[str, object]] = []
                for it in raw_items:
                    if _is_med_alarm(it):
                        continue
                    gone = await _maybe_await(del_fn(it['id']))
                    if gone:
                        deleted.append(_alarm_brief(gone))
                if kind in (None, 'timer'):
                    tmr, t_err = await _stop_desk_timer()
                    if tmr is not None and not t_err:
                        d_tmr = {'id': 0, 'kind': 'timer', 'type': '主页正向计时' if tmr.get('mode') == 'stopwatch' else '主页倒计时'}
                        if tmr.get('label'):
                            d_tmr['label'] = str(tmr['label'])
                        deleted.append(d_tmr)
                return web.json_response({
                    'ok': True,
                    'action': 'delete',
                    'deleted': deleted,
                    'count': len(deleted),
                    'message': f'已删除全部 {len(deleted)} 条闹钟/提醒' if deleted else '当前没有可删除的闹钟或提醒',
                })

            if kw or time_vars:
                hits = [i for i in raw_items if _alarm_matches(i, kw, time_vars)]
                if len(hits) > 1 and kw:
                    exact_hits = [i for i in hits if str(i.get('label') or '').strip().lower() == kw.lower()]
                    if len(exact_hits) == 1:
                        hits = exact_hits
                if not hits and kw and not time_vars and kind in (None, 'timer'):
                    tmr = await _fetch_desk_timer()
                    if tmr is not None:
                        t_hay = f"主页倒计时 主页正向计时 timer {tmr.get('label') or ''}".lower()
                        if kw.lower() in t_hay or (tmr.get('label') and str(tmr['label']).lower() in kw.lower()):
                            tmr, t_err = await _stop_desk_timer()
                            if t_err:
                                return web.json_response({'ok': False, 'error': t_err}, status=502)
                            if tmr is not None:
                                d_tmr = {'id': 0, 'kind': 'timer', 'type': '主页正向计时' if tmr.get('mode') == 'stopwatch' else '主页倒计时'}
                                if tmr.get('label'):
                                    d_tmr['label'] = str(tmr['label'])
                                return web.json_response({'ok': True, 'action': 'delete', 'deleted': [d_tmr], 'count': 1, 'message': '已停止主页倒计时'})
                if not hits:
                    return web.json_response({'ok': False, 'error': '未找到匹配的闹钟或提醒', 'items': brief_cand}, status=404)
                if len(hits) > 1:
                    return web.json_response({
                        'ok': False,
                        'error': '找到多条匹配的闹钟/提醒，请传 id 指定删除哪一条，或传 all=true 全部删除',
                        'matches': [_alarm_brief(i) for i in hits],
                    }, status=409)
                gone = await _maybe_await(del_fn(hits[0]['id']))
                if not gone:
                    return web.json_response({'ok': False, 'error': '该闹钟已被移除', 'items': brief_cand}, status=404)
                return web.json_response({
                    'ok': True,
                    'action': 'delete',
                    'deleted': [_alarm_brief(gone)],
                    'count': 1,
                    'message': f"已删除{gone.get('type') or '闹钟'}「{gone.get('label') or gone.get('id')}」",
                })

            non_med_items = [i for i in raw_items if not _is_med_alarm(i)]
            if len(raw_items) == 1 and non_med_items:
                gone = await _maybe_await(del_fn(raw_items[0]['id']))
                if not gone:
                    return web.json_response({'ok': False, 'error': '该闹钟已被移除'}, status=404)
                return web.json_response({
                    'ok': True,
                    'action': 'delete',
                    'deleted': [_alarm_brief(gone)],
                    'count': 1,
                    'message': f"已删除{gone.get('type') or '闹钟'}「{gone.get('label') or gone.get('id')}」",
                })
            if not raw_items:
                if kind in (None, 'timer'):
                    tmr, t_err = await _stop_desk_timer()
                    if tmr is not None and not t_err:
                        d_tmr = {'id': 0, 'kind': 'timer', 'type': '主页正向计时' if tmr.get('mode') == 'stopwatch' else '主页倒计时'}
                        if tmr.get('label'):
                            d_tmr['label'] = str(tmr['label'])
                        return web.json_response({'ok': True, 'action': 'delete', 'deleted': [d_tmr], 'count': 1, 'message': '已停止主页倒计时'})
                return web.json_response({'ok': False, 'error': '当前没有可删除的闹钟或提醒'}, status=404)
            return web.json_response({'ok': False, 'error': '请传 id、keyword/label 或 time 指定要删除的闹钟/提醒，或传 all=true 删除全部非吃药闹钟', 'items': brief_cand}, status=400)

        if act == 'stop':
            stop_fn = getattr(client, 'stop_alarm', None)
            if not callable(stop_fn):
                return web.json_response({'ok': False, 'error': '停止响铃能力未就绪'}, status=503)
            stopped = bool(await _maybe_await(stop_fn()))
            return web.json_response({'ok': True, 'action': 'stop', 'stopped': stopped, 'message': '已停止响铃' if stopped else '当前没有正在响的闹钟'})

        if act == 'snooze':
            snooze_fn = getattr(client, 'snooze_alarm', None)
            if not callable(snooze_fn):
                return web.json_response({'ok': False, 'error': '贪睡能力未就绪'}, status=503)
            mins = 10
            if body.get('minutes') not in (None, ''):
                try:
                    mins = _int_strict(body['minutes'], 1, 60, 'minutes')
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            found = await _maybe_await(snooze_fn(mins))
            if not found:
                return web.json_response({'ok': False, 'error': '当前没有正在响或 15 分钟内响过的闹钟'}, status=404)
            return web.json_response({'ok': True, 'action': 'snooze', 'minutes': mins, 'snoozed': [_alarm_brief(x) for x in found if isinstance(x, dict)], 'message': f'已贪睡 {mins} 分钟'})

        return web.json_response({'ok': False, 'error': f'不支持的闹钟操作: {act}'}, status=400)

    # ---- Pillar 3: /card (intel card + auto QR + Night DND) ----

    async def hook_card(request):
        err_resp = _require_perm('notify_card')
        if err_resp is not None:
            return err_resp
        body, err = await _req_json_dict(request, required=True)
        if err is not None:
            return err
        raw_title = body.get('title')
        raw_body = body.get('body')
        if not isinstance(raw_title, str) or not raw_title.strip():
            return web.json_response({'ok': False, 'error': '缺少卡片标题 title'}, status=400)
        if not isinstance(raw_body, str) or not raw_body.strip():
            return web.json_response({'ok': False, 'error': '缺少卡片正文 body'}, status=400)
        speak, s_err = _opt_bool_strict(body, 'speak', True)
        if s_err:
            return web.json_response({'ok': False, 'error': s_err}, status=400)
        urgent, u_err = _opt_bool_strict(body, 'urgent', False)
        if u_err:
            return web.json_response({'ok': False, 'error': u_err}, status=400)

        pol = get_policy()
        card = pol.sanitize_card(body) if (pol is not None and callable(getattr(pol, 'sanitize_card', None))) else None
        if card is None:
            return web.json_response({'ok': False, 'error': '情报卡片内容无效'}, status=400)
        dnd = _eval_dnd(urgent=urgent)
        is_silent = bool(dnd.get('silent'))
        card['urgent'] = urgent
        card['dnd_silent'] = is_silent

        line_parts = [str(card.get('title') or '').strip()]
        metric = str(card.get('metric') or '').strip()
        delta = str(card.get('delta') or '').strip()
        if metric:
            line_parts[0] = f"{line_parts[0]} · {metric}" + (f" ({delta})" if delta else '')
        elif delta:
            line_parts[0] = f"{line_parts[0]} · {delta}"
        if card.get('body'):
            line_parts.append(str(card['body']).strip())
        if card.get('url'):
            line_parts.append(str(card['url']).strip())
        display_text = '\n'.join(p for p in line_parts if p)

        saved = await _log_inbox(display_text, 'card', silent=is_silent, urgent=urgent, card=card)
        if not is_silent or dnd.get('urgent_override'):
            scr = getattr(client, 'screen', None)
            if scr is not None and callable(getattr(scr, 'poke', None)):
                with contextlib.suppress(Exception):
                    scr.poke()
        spoken = False
        if speak and not is_silent:
            tts_parts = [str(card.get('title') or '').strip()]
            if metric:
                tts_parts.append(metric + (f'，{delta}' if delta else ''))
            elif delta:
                tts_parts.append(delta)
            tts_parts.append(str(card.get('body') or '').strip())
            spoken_src = muse_api.clean_for_tts('。'.join(p for p in tts_parts if p), max_chars=muse_api.MAX_SPEAK_CHARS)
            if spoken_src:
                spoken, _ = _queue_say(spoken_src, tag='muse-card', urgent=urgent)

        url_dropped = bool(isinstance(body.get('url'), str) and body['url'].strip() and not card.get('url'))
        out_resp: dict[str, object] = {
            'ok': True,
            'logged': bool(saved),
            'id': (saved or {}).get('id', ''),
            'spoken': spoken,
            'silent': is_silent,
            'reason': dnd.get('reason', 'daytime'),
            'card': card,
        }
        if url_dropped:
            out_resp['url_dropped'] = True
        return web.json_response(out_resp)

    # ---- Pillar 1: /device/status, /device/display, /device/navigate, /device/music ----

    async def hook_device_status(request):
        err_resp = _require_perm('device_status')
        if err_resp is not None:
            return err_resp
        _body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err

        disp = getattr(client, 'display', None)
        b_snap = None
        if disp is not None and callable(getattr(disp, 'snapshot', None)):
            with contextlib.suppress(Exception):
                b_snap = disp.snapshot()
        if not isinstance(b_snap, dict) and callable(getattr(client, 'brightness', None)):
            with contextlib.suppress(Exception):
                b_snap = client.brightness()
        if not isinstance(b_snap, dict):
            b_snap = {'level': 50, 'auto': False, 'screen_on': True, 'dimmed': False}

        vol = getattr(client, 'volume', None)
        if callable(getattr(client, 'device_volume', None)):
            with contextlib.suppress(Exception):
                dv = await client.device_volume()
                if dv is not None:
                    vol = dv

        alarm_cnt = 0
        if callable(getattr(client, 'alarm_view', None)):
            with contextlib.suppress(Exception):
                av = client.alarm_view()
                if isinstance(av, dict):
                    alarm_cnt = len(av.get('items') or [])

        music_task = (
            _local_http(_music_base(), '/api/music/status?omit_heavy=1', timeout_s=2.0)
            if _plg_on('qqmusic')
            else asyncio.sleep(0, result=(0, None))
        )
        weather_task = _local_http(_home_base(), '/api/home/weather', timeout_s=2.0)
        (_m_st, m_json), (_w_st, w_json) = await asyncio.gather(music_task, weather_task)

        music_out: dict[str, object] | None = None
        if isinstance(m_json, dict):
            trk = m_json.get('track') if isinstance(m_json.get('track'), dict) else {}
            amb = m_json.get('ambient') if isinstance(m_json.get('ambient'), dict) else None
            music_out = {
                'playing': bool(m_json.get('playing')),
                'active': bool(m_json.get('playing') or amb),
                'paused': bool(m_json.get('paused')),
                'title': str(trk.get('title') or trk.get('name') or ''),
                'artist': str(trk.get('singer') or trk.get('artist') or ''),
                'mode': str(m_json.get('play_mode') or m_json.get('mode') or ''),
                'ambient': str(amb.get('name') or amb.get('preset') or '') if amb else '',
                'ambient_playing': bool(amb),
                'sleep_session': bool(m_json.get('sleep_session')),
            }

        weather_out: dict[str, object] | None = None
        if isinstance(w_json, dict) and w_json.get('ok'):
            now_w = w_json.get('now') if isinstance(w_json.get('now'), dict) else {}
            air_w = w_json.get('air') if isinstance(w_json.get('air'), dict) else {}
            weather_out = {
                'city': str(w_json.get('city') or ''),
                'temp': now_w.get('temp'),
                'text': str(now_w.get('text') or ''),
                'aqi': air_w.get('aqi'),
            }

        tz_info = _tz.format_tz_info() if _tz is not None else {'local_iso': datetime.now().astimezone().isoformat(timespec='seconds'), 'timezone': 'local'}
        return web.json_response({
            'ok': True,
            'time': tz_info.get('local_iso'),
            'timezone': tz_info.get('timezone'),
            'volume': vol,
            'alarm_volume': getattr(client, 'alarm_volume', None),
            'brightness': b_snap.get('level'),
            'auto_brightness': bool(b_snap.get('auto', False)),
            'lux': b_snap.get('lux'),
            'screen_on': bool(b_snap.get('screen_on', True)),
            'screen_phase': str(getattr(client, 'screen_phase', 'awake') or 'awake'),
            'screen_night': bool(getattr(client, 'screen_night', False)),
            'mic_on': bool(getattr(getattr(client, 'keys', None), 'mic_on', True)),
            'voice_state': str(getattr(client, 'state', 'idle') or 'idle'),
            'alarms_count': alarm_cnt,
            'night_dnd': _eval_dnd(urgent=False),
            'active_scene': client._scene_snapshot() if callable(getattr(client, '_scene_snapshot', None)) else {'name': 'normal', 'quiet_remaining_s': 0, 'since': 0},
            'music': music_out,
            'weather': weather_out,
        })

    async def hook_device_display(request):
        err_resp = _require_perm('device_display')
        if err_resp is not None:
            return err_resp
        body, err = await _req_json_dict(request, required=True)
        if err is not None:
            return err
        allowed_keys = {'volume', 'volume_change', 'alarm_volume', 'brightness', 'brightness_change', 'auto_brightness', 'power', 'theme', 'screensaver'}
        unknown = set(body) - allowed_keys
        if unknown:
            return web.json_response({'ok': False, 'error': f"不支持的参数: {', '.join(sorted(unknown))}"}, status=400)
        if not body:
            return web.json_response({'ok': False, 'error': '请至少提供一项控制参数'}, status=400)
        if 'volume' in body and 'volume_change' in body:
            return web.json_response({'ok': False, 'error': 'volume 与 volume_change 不能同时传入'}, status=400)
        if 'brightness' in body and 'brightness_change' in body:
            return web.json_response({'ok': False, 'error': 'brightness 与 brightness_change 不能同时传入'}, status=400)

        try:
            vol_target = None
            if 'volume' in body and body['volume'] is not None:
                vol_target = _num_arg(body['volume'], 0, 100, 'volume')
            elif 'volume_change' in body and body['volume_change'] is not None:
                chg_v = _num_arg(body['volume_change'], -100, 100, 'volume_change')
                cur_v = await client.device_volume() if callable(getattr(client, 'device_volume', None)) else getattr(client, 'volume', 50)
                if isinstance(cur_v, (int, float)):
                    base_v = cur_v
                else:
                    cv = getattr(client, 'volume', 50)
                    base_v = cv if isinstance(cv, (int, float)) else 50
                vol_target = max(0, min(100, int(round(base_v + chg_v))))

            al_vol_target = _num_arg(body['alarm_volume'], 0, 100, 'alarm_volume') if body.get('alarm_volume') is not None else None
            bri_level = _num_arg(body['brightness'], 0, 100, 'brightness') if body.get('brightness') is not None else None
            bri_chg = _num_arg(body['brightness_change'], -100, 100, 'brightness_change') if body.get('brightness_change') is not None else None

            auto_bri = None
            if 'auto_brightness' in body and body['auto_brightness'] is not None:
                if not isinstance(body['auto_brightness'], bool):
                    raise ValueError('auto_brightness 必须是布尔值')
                auto_bri = body['auto_brightness']

            theme = None
            if 'theme' in body and body['theme'] is not None:
                if not isinstance(body['theme'], str) or not body['theme'].strip():
                    raise ValueError('theme 必须是非空字符串')
                theme = body['theme'].strip()

            power = None
            if 'power' in body and body['power'] is not None:
                if not isinstance(body['power'], str) or not body['power'].strip():
                    raise ValueError('power 必须是非空字符串')
                p_low = body['power'].strip().lower()
                if p_low in ('off', 'blank', 'sleep', '息屏', '关屏', '熄屏'):
                    power = 'off'
                elif p_low in ('on', 'wake', '亮屏', '开屏', '唤醒'):
                    power = 'on'
                else:
                    raise ValueError(f'不支持的 power 参数: {body["power"]}')

            saver = None
            if 'screensaver' in body and body['screensaver'] is not None:
                if not isinstance(body['screensaver'], str) or not body['screensaver'].strip():
                    raise ValueError('screensaver 必须是非空字符串')
                saver = body['screensaver'].strip().lower()
                if saver not in ('flip', 'classic', 'photo', 'black', 'wake', 'off'):
                    raise ValueError('screensaver 必须是 flip / classic / photo / black / wake')

            if power is None and saver is None and theme is None and bri_level is None and bri_chg is None and auto_bri is None and vol_target is None and al_vol_target is None:
                raise ValueError('请至少提供一项有效控制参数')

            notes: list[str] = []
            applied: dict[str, object] = {}

            if vol_target is not None:
                v_out = await client.set_volume(vol_target, 'muse')
                applied['volume'] = v_out
                notes.append(f'音量已调至 {v_out}%')

            if al_vol_target is not None:
                av_out = await client.set_alarm_volume(volume=al_vol_target)
                applied['alarm_volume'] = av_out
                notes.append(f'闹钟音量已调至 {av_out}%')

            if any(x is not None for x in (theme, auto_bri, bri_level, bri_chg)):
                cd_out = await client.control_display(
                    power=None,
                    auto_brightness=auto_bri,
                    theme=theme,
                    level=bri_level,
                    change=bri_chg,
                )
                for k in ('theme', 'level', 'auto_brightness'):
                    if k in cd_out:
                        applied[k] = cd_out[k]
                if cd_out.get('message'):
                    notes.append(str(cd_out['message']))

            if power == 'on':
                cd_on = await client.control_display(power='on')
                applied['power'] = cd_on.get('power', 'on')
                notes.append('已点亮屏幕')

            if saver is not None and power != 'off':
                if saver in ('wake', 'off'):
                    await client.wake_screensaver()
                    applied['screensaver'] = 'wake'
                    notes.append('已退出屏保')
                else:
                    if (
                        saver in ('flip', 'classic', 'photo')
                        and str(getattr(client, 'screen_phase', 'awake') or 'awake').lower() == 'blank'
                        and callable(getattr(client, 'control_display', None))
                    ):
                        await client.control_display(power='on')
                    try:
                        sv_out = await client.preview_screensaver(style=saver)
                    except ValueError as exc:
                        return web.json_response({'ok': False, 'error': str(exc)}, status=409)
                    applied['screensaver'] = sv_out.get('style', saver)
                    notes.append(f'已切换至{saver}屏保')

            if power == 'off':
                client._blank_after_reply = False
                client._preview_style = None
                client._screen_preview = False
                scr = getattr(client, 'screen', None)
                if scr is not None and callable(getattr(scr, 'blank_now', None)):
                    scr.blank_now()
                client.screen_phase = 'blank'
                client.screen_night = False
                if callable(getattr(client, 'set_state', None)):
                    client.set_state(getattr(client, 'state', 'idle'))
                ev = getattr(client, 'events', None)
                if ev is not None and callable(getattr(ev, 'publish', None)):
                    ev.publish('screen', {'phase': 'blank', 'reason': 'muse'})
                applied['power'] = 'off'
                notes.append('已关闭屏幕进入休眠')

        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        except OSError as exc:
            return web.json_response({'ok': False, 'error': str(exc) or '屏幕控制失败'}, status=503)

        msg = '；'.join(notes) if notes else '设备显示设置已更新'
        return web.json_response({'ok': True, 'applied': applied, 'message': msg})

    async def hook_device_navigate(request):
        err_resp = _require_perm('device_display')
        if err_resp is not None:
            return err_resp
        body, err = await _req_json_dict(request, required=True)
        if err is not None:
            return err
        page = body.get('page')
        if not isinstance(page, str) or not page.strip():
            return web.json_response({'ok': False, 'error': '缺少目标页面 page'}, status=400)
        plg = get_plugins()
        pnav_fn = getattr(plg, 'plugin_for_nav_page', None)
        raw_pg = page.strip().lower()
        raw_sec = body.get('section').strip().lower() if isinstance(body.get('section'), str) else ''
        if raw_pg in ('settings', 'setting', 'config', '设置', '系统设置') and (
            raw_sec in ('sleep', '睡眠', '助眠') or (not raw_sec and ('睡眠' in raw_pg or '助眠' in raw_pg))
        ):
            probe_page = 'sleep'
        elif any(k in raw_pg for k in ('生词', '动词', '音标')):
            probe_page = 'dictionary'
        elif any(k in raw_pg for k in ('货币', '外币', '美元', '美金', '日元', '欧元', '港币', '英镑', '韩元')):
            probe_page = 'fx'
        elif any(k in raw_pg for k in ('眼药水', '维生素')):
            probe_page = 'checkins'
        elif '科学计算' in raw_pg:
            probe_page = 'calculator'
        else:
            probe_page = page.strip()
        nav_pid = pnav_fn(probe_page) if callable(pnav_fn) else None
        if nav_pid and not _plg_on(nav_pid):
            return web.json_response({'ok': False, 'disabled': True, 'error': f'{nav_pid} 插件未开启'}, status=409)
        try:
            res = client.navigate_screen(
                page=page.strip(),
                section=body.get('section') if isinstance(body.get('section'), str) else None,
                city=body.get('city') if isinstance(body.get('city'), str) else None,
                query=body.get('query') if isinstance(body.get('query'), str) else None,
            )
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        return web.json_response({'ok': True, **res})

    async def hook_device_music(request):
        err_resp = _require_perm('device_music')
        if err_resp is not None:
            return err_resp
        if not _plg_on('qqmusic'):
            return web.json_response({'ok': False, 'disabled': True, 'error': '音乐插件未开启'}, status=409)
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err
        action = str(body.get('action') or 'status').strip().lower()
        if action not in _VALID_MUSIC_ACTIONS:
            return web.json_response({'ok': False, 'error': f'不支持的音乐控制动作: {action}'}, status=400)

        if action in ('ambient', 'sleep_timer') and not _plg_on('sleep'):
            return web.json_response({'ok': False, 'disabled': True, 'error': '助眠睡眠插件未开启'}, status=409)

        if action == 'status':
            st_c, data = await _local_http(_music_base(), '/api/music/status?omit_heavy=1', timeout_s=3.0)
            if st_c != 200 or not isinstance(data, dict):
                return web.json_response({'ok': False, 'error': '无法读取音乐播放状态'}, status=502)
            trk = data.get('track') if isinstance(data.get('track'), dict) else {}
            amb = data.get('ambient')
            slp = data.get('sleep') if data.get('sleep') is not None else data.get('sleep_timer')
            return web.json_response({
                'ok': True,
                'action': 'status',
                'playing': bool(data.get('playing')),
                'active': bool(data.get('playing') or amb),
                'paused': bool(data.get('paused')),
                'mode': data.get('play_mode') if data.get('play_mode') is not None else data.get('mode'),
                'track': {'title': trk.get('title') or trk.get('name') or '', 'artist': trk.get('singer') or trk.get('artist') or ''},
                'ambient': amb,
                'sleep': slp,
                'sleep_timer': slp,
                'sleep_session': bool(data.get('sleep_session')),
            })

        try:
            if action == 'play':
                q = body.get('query')
                if not isinstance(q, str) or not q.strip():
                    return web.json_response({'ok': False, 'error': '播放动作需要提供歌名、电台或助眠音 query'}, status=400)
                play_args: dict[str, object] = {'query': q.strip()[:120]}
                raw_sm = body.get('sleep_minutes') if body.get('sleep_minutes') is not None else body.get('minutes')
                if raw_sm is not None:
                    play_args['sleep_minutes'] = _int_strict(raw_sm, 1, 480, 'minutes')
                raw_su = body.get('sleep_until') if body.get('sleep_until') is not None else body.get('until')
                if raw_su is not None:
                    if not isinstance(raw_su, str) or not raw_su.strip():
                        return web.json_response({'ok': False, 'error': 'until 必须是非空时间字符串'}, status=400)
                    play_args['sleep_until'] = raw_su.strip()[:8]
                if body.get('all_night') is not None:
                    an_val, an_err = _opt_bool_strict(body, 'all_night')
                    if an_err:
                        return web.json_response({'ok': False, 'error': an_err}, status=400)
                    play_args['all_night'] = an_val
                raw_out = await _bridge.dispatch_ecosystem_tool('self.music.play', play_args)
            elif action == 'ambient':
                preset = body.get('preset')
                if not isinstance(preset, str) or not preset.strip():
                    return web.json_response({'ok': False, 'error': '环境音动作需要提供 preset'}, status=400)
                norm_amb_fn = getattr(_bridge, '_norm_ambient_arg', None)
                if callable(norm_amb_fn):
                    chk_p = norm_amb_fn(preset.strip(), default='', allow_recipes=True)
                    if not chk_p:
                        return web.json_response({'ok': False, 'error': f'不支持的环境音 preset: {preset.strip()[:40]}'}, status=400)
                amb_args: dict[str, object] = {'preset': preset.strip()[:40]}
                if body.get('layer') is not None:
                    if not isinstance(body['layer'], str) or not body['layer'].strip():
                        return web.json_response({'ok': False, 'error': 'layer 必须是非空字符串'}, status=400)
                    if callable(norm_amb_fn) and not norm_amb_fn(body['layer'].strip(), default='', allow_recipes=False):
                        return web.json_response({'ok': False, 'error': f'不支持的叠加声景 layer: {body["layer"].strip()[:40]}'}, status=400)
                    amb_args['layer'] = body['layer'].strip()[:40]
                if body.get('layer_gain') is not None:
                    lg_raw = body['layer_gain']
                    if isinstance(lg_raw, bool):
                        return web.json_response({'ok': False, 'error': 'layer_gain 必须是 0.1 到 1.0 的数字'}, status=400)
                    try:
                        lg_f = float(lg_raw)
                    except (TypeError, ValueError, OverflowError):
                        return web.json_response({'ok': False, 'error': 'layer_gain 必须是 0.1 到 1.0 的数字'}, status=400)
                    if not math.isfinite(lg_f) or not 0.1 <= lg_f <= 1.0:
                        return web.json_response({'ok': False, 'error': 'layer_gain 必须在 0.1 到 1.0 之间'}, status=400)
                    amb_args['layer_gain'] = round(lg_f, 2)
                raw_out = await _bridge.dispatch_ecosystem_tool('self.music.ambient', amb_args)
            elif action == 'sleep_timer':
                st_args: dict[str, object] = {}
                if body.get('minutes') is not None:
                    st_args['minutes'] = _int_strict(body['minutes'], 1, 480, 'minutes')
                if body.get('tracks') is not None:
                    st_args['tracks'] = _int_strict(body['tracks'], 1, 50, 'tracks')
                if body.get('until') is not None:
                    if not isinstance(body['until'], str) or not body['until'].strip():
                        return web.json_response({'ok': False, 'error': 'until 必须是非空时间字符串'}, status=400)
                    st_args['until'] = body['until'].strip()[:8]
                has_true_bool = False
                for bk in ('all_night', 'extend', 'stop_sleep', 'cancel'):
                    if body.get(bk) is not None:
                        bv, berr = _opt_bool_strict(body, bk)
                        if berr:
                            return web.json_response({'ok': False, 'error': berr}, status=400)
                        if bv:
                            st_args[bk] = True
                            has_true_bool = True
                if not (has_true_bool or 'minutes' in st_args or 'tracks' in st_args or 'until' in st_args):
                    return web.json_response({'ok': False, 'error': 'sleep_timer 需要至少一个有效的定时或取消参数'}, status=400)
                raw_out = await _bridge.dispatch_ecosystem_tool('self.music.sleep_timer', st_args)
            else:
                raw_out = await _bridge.dispatch_ecosystem_tool('self.music.control', {'action': action})
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        except Exception as exc:
            raw_err = str(exc or '').strip()
            if raw_err.startswith('{'):
                with contextlib.suppress(ValueError):
                    err_obj = json.loads(raw_err)
                    if isinstance(err_obj, dict) and err_obj.get('error'):
                        return web.json_response({'ok': False, 'error': str(err_obj['error'])}, status=400)
            return web.json_response({'ok': False, 'error': raw_err or '音乐控制失败'}, status=502)

        parsed = {}
        if isinstance(raw_out, str) and raw_out.strip().startswith('{'):
            with contextlib.suppress(ValueError):
                obj = json.loads(raw_out)
                if isinstance(obj, dict):
                    parsed = obj
        if isinstance(parsed, dict) and parsed.get('ok') is False:
            return web.json_response({'ok': False, 'error': str(parsed.get('error') or '音乐控制未成功')}, status=400)
        msg, title, artist = _summarize_music_result(action, parsed, raw_out)
        resp_obj: dict[str, object] = {'ok': True, 'action': action, 'message': msg}
        if title:
            resp_obj['title'] = title
        if artist:
            resp_obj['artist'] = artist
        return web.json_response(resp_obj)

    # ---- Pillar 2: /home/message, /home/countdown, /home/brief ----

    async def hook_home_message(request):
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err
        act = str(body.get('action') or 'add').strip().lower()
        if act in ('list', 'read', 'get', 'query'):
            need_perm = 'home_read'
        elif act in ('add', 'post', 'send', 'create', 'delete', 'remove', 'cancel'):
            need_perm = 'home_write'
        else:
            return web.json_response({'ok': False, 'error': f'不支持的留言操作: {act}'}, status=400)
        err_resp = _require_perm(need_perm)
        if err_resp is not None:
            return err_resp

        if act in ('list', 'read', 'get', 'query'):
            lim = 15
            if body.get('limit') not in (None, ''):
                try:
                    lim = _int_strict(body['limit'], 1, 20, 'limit')
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            st_c, h_json = await _local_http(_home_base(), f'/api/home/messages?limit={lim}', timeout_s=3.0)
            if st_c != 200 or not isinstance(h_json, dict):
                return web.json_response({'ok': False, 'error': f'读取家庭留言失败 (HTTP {st_c})'}, status=502)
            items = [_msg_brief(m) for m in (h_json.get('messages') or []) if isinstance(m, dict)]
            summary = '；'.join(
                f"#{it.get('id', '')} {it.get('who') or it.get('source', '')}：{it.get('text', '')}".strip('： ')
                for it in items
            ) or '留言板目前没有留言'
            fam_l = [str(f) for f in (h_json.get('family') or []) if isinstance(f, str) and f.strip()]
            return web.json_response({'ok': True, 'action': 'list', 'items': items, 'count': len(items), 'summary': summary, 'family': fam_l})

        if act in ('delete', 'remove', 'cancel'):
            raw_id = body.get('id')
            if raw_id is not None and not isinstance(raw_id, str):
                return web.json_response({'ok': False, 'error': 'id 必须是字符串'}, status=400)
            msg_id = str(raw_id or '').strip()
            if msg_id and not _MSG_ID_RE.fullmatch(msg_id):
                return web.json_response({'ok': False, 'error': 'id 必须是 12 位十六进制留言编号'}, status=400)
            raw_kw = body.get('keyword')
            if raw_kw is not None and not isinstance(raw_kw, str):
                return web.json_response({'ok': False, 'error': 'keyword 必须是字符串'}, status=400)
            kw = str(raw_kw or '').strip()
            raw_who = body.get('who') if body.get('who') is not None else body.get('from')
            if raw_who is not None and not isinstance(raw_who, str):
                return web.json_response({'ok': False, 'error': 'who 必须是字符串'}, status=400)
            who_f = str(raw_who or '').strip()
            latest_flag, l_err = _opt_bool_strict(body, 'latest', False)
            if l_err:
                return web.json_response({'ok': False, 'error': l_err}, status=400)
            all_flag, a_err = _opt_bool_strict(body, 'all', False)
            if a_err:
                return web.json_response({'ok': False, 'error': a_err}, status=400)

            st_c, h_json = await _local_http(_home_base(), '/api/home/messages?limit=20', timeout_s=3.0)
            if st_c != 200 or not isinstance(h_json, dict):
                return web.json_response({'ok': False, 'error': f'读取家庭留言失败 (HTTP {st_c})'}, status=502)
            msgs = [m for m in (h_json.get('messages') or []) if isinstance(m, dict) and m.get('id')]
            fam_del = [str(f) for f in (h_json.get('family') or []) if isinstance(f, str) and f.strip()]
            if who_f:
                who_f = _map_family_who(who_f, fam_del) or who_f

            def _msg_matches(m: dict) -> bool:
                if kw:
                    hay = f"{m.get('text') or ''} {m.get('transcript') or ''}".lower()
                    if kw.lower() not in hay:
                        return False
                if who_f and who_f.lower() not in str(m.get('who') or '').strip().lower():
                    return False
                return True

            if act == 'cancel':
                pend = [m for m in msgs if m.get('due') and not m.get('fired')]
                brief_p = [_msg_brief(m) for m in pend]
                if not pend and not msg_id:
                    if all_flag:
                        return web.json_response({'ok': True, 'action': 'cancel', 'cancelled': [], 'count': 0, 'message': '当前没有待触发的留言提醒'})
                    return web.json_response({'ok': False, 'error': '当前没有待触发的留言提醒'}, status=404)
                if all_flag:
                    cancelled: list[dict[str, object]] = []
                    for pm in pend:
                        c_st, c_json = await _local_http(_home_base(), '/api/home/messages/cancel', method='POST', payload={'id': pm['id']}, timeout_s=4.0)
                        if c_st == 200 and isinstance(c_json, dict) and c_json.get('ok'):
                            cancelled.append(_msg_brief(pm))
                        elif c_st != 404:
                            return web.json_response({'ok': False, 'error': f'取消留言提醒失败 (HTTP {c_st})', 'cancelled': cancelled}, status=502)
                    if not cancelled:
                        return web.json_response({'ok': False, 'error': '没有可取消的待触发留言提醒', 'pending': brief_p}, status=404)
                    return web.json_response({'ok': True, 'action': 'cancel', 'cancelled': cancelled, 'count': len(cancelled), 'message': f'已取消全部 {len(cancelled)} 条待触发留言提醒'})
                if msg_id:
                    hit = next((m for m in pend if m.get('id') == msg_id), None)
                    hits = [hit] if hit is not None else []
                elif kw or who_f:
                    hits = [m for m in pend if _msg_matches(m)]
                    if latest_flag and hits:
                        hits = [hits[0]]
                elif latest_flag or len(pend) == 1:
                    hits = [pend[0]] if pend else []
                else:
                    hits = []
                if len(hits) > 1:
                    return web.json_response({'ok': False, 'error': '找到多条待触发留言提醒，请传 id 指定取消哪一条，或传 all=true 全部取消', 'matches': [_msg_brief(m) for m in hits]}, status=409)
                target_id = hits[0]['id'] if hits else msg_id
                if not target_id:
                    if kw or who_f:
                        return web.json_response({'ok': False, 'error': '没有找到匹配的待触发留言提醒', 'pending': brief_p}, status=404)
                    return web.json_response({'ok': False, 'error': '请传 id 或 keyword 指定要取消的留言提醒', 'pending': brief_p}, status=400 if len(pend) > 1 else 404)
                c_st, c_json = await _local_http(_home_base(), '/api/home/messages/cancel', method='POST', payload={'id': target_id}, timeout_s=4.0)
                if c_st == 404:
                    return web.json_response({'ok': False, 'error': '没有找到该待触发留言提醒', 'pending': brief_p}, status=404)
                if c_st < 200 or c_st >= 300 or not isinstance(c_json, dict) or not c_json.get('ok'):
                    return web.json_response({'ok': False, 'error': f'取消留言提醒失败 (HTTP {c_st})'}, status=502)
                c_brief = _msg_brief(hits[0]) if hits else {'id': target_id}
                return web.json_response({'ok': True, 'action': 'cancel', 'cancelled': c_brief, 'message': f"已取消留言提醒「{c_brief.get('text', target_id)}」"})

            brief_msgs = [_msg_brief(m) for m in msgs]
            if msg_id:
                hit = next((m for m in msgs if m.get('id') == msg_id), None)
                d_st, d_json = await _local_http(_home_base(), '/api/home/messages/delete', method='POST', payload={'id': msg_id}, timeout_s=4.0)
                if d_st == 404:
                    return web.json_response({'ok': False, 'error': str((d_json or {}).get('error') or '没有找到该留言'), 'items': brief_msgs}, status=404)
                if d_st < 200 or d_st >= 300 or not isinstance(d_json, dict) or not d_json.get('ok'):
                    return web.json_response({'ok': False, 'error': str((d_json or {}).get('error') or f'删除留言失败 (HTTP {d_st})')}, status=502)
                d_brief = _msg_brief(hit) if hit is not None else {'id': msg_id}
                return web.json_response({'ok': True, 'action': 'delete', 'deleted': [d_brief], 'count': 1, 'message': f"已删除留言「{d_brief.get('text', msg_id)}」"})

            if all_flag:
                targets = list(msgs)
                if not targets:
                    return web.json_response({'ok': True, 'action': 'delete', 'deleted': [], 'count': 0, 'message': '留言板目前没有留言'})
                conf_ok, conf_err = _confirm_flag(body)
                if conf_err:
                    return web.json_response({'ok': False, 'error': conf_err}, status=400)
                if not conf_ok:
                    return _need_confirm_resp(f'这会删除留言板上全部 {len(targets)} 条留言', items=[_msg_brief(m) for m in targets])
            elif latest_flag:
                cand = [m for m in msgs if _msg_matches(m)] if (kw or who_f) else msgs
                if not cand:
                    return web.json_response({'ok': False, 'error': '未找到可删除的留言', 'items': brief_msgs}, status=404)
                targets = [cand[0]]
            elif kw or who_f:
                cand = [m for m in msgs if _msg_matches(m)]
                if not cand:
                    return web.json_response({'ok': False, 'error': '未找到匹配的留言', 'items': brief_msgs}, status=404)
                if len(cand) > 1:
                    return web.json_response({'ok': False, 'error': '找到多条匹配的留言，请传 id 指定删除哪一条，或传 latest=true 删除最新一条 / all=true 全部删除', 'matches': [_msg_brief(m) for m in cand]}, status=409)
                targets = cand
            else:
                if len(msgs) == 1:
                    targets = msgs
                elif not msgs:
                    return web.json_response({'ok': False, 'error': '留言板目前没有留言'}, status=404)
                else:
                    return web.json_response({'ok': False, 'error': '当前有多条留言，请传 id、keyword，或传 latest=true / all=true', 'items': brief_msgs}, status=400)

            deleted: list[dict[str, object]] = []
            for m in targets:
                d_st, d_json = await _local_http(_home_base(), '/api/home/messages/delete', method='POST', payload={'id': m['id']}, timeout_s=4.0)
                if d_st == 200 and isinstance(d_json, dict) and d_json.get('ok'):
                    deleted.append(_msg_brief(m))
                elif d_st != 404:
                    return web.json_response({'ok': False, 'error': str((d_json or {}).get('error') or f'删除留言失败 (HTTP {d_st})'), 'deleted': deleted}, status=502)
            if not deleted:
                return web.json_response({'ok': False, 'error': '没有可删除的留言', 'items': brief_msgs}, status=404)
            msg_s = f'已删除全部 {len(deleted)} 条留言' if all_flag else f"已删除留言「{deleted[0].get('text', deleted[0].get('id', ''))}」"
            return web.json_response({'ok': True, 'action': 'delete', 'deleted': deleted, 'count': len(deleted), 'message': msg_s})

        raw_txt = body.get('text')
        if not isinstance(raw_txt, str) or not raw_txt.strip():
            return web.json_response({'ok': False, 'error': '留言内容不能为空'}, status=400)
        text = raw_txt.strip()[:200]
        raw_who = body.get('who') if body.get('who') is not None else body.get('from')
        who = str(raw_who or '').strip()[:16]
        speak, s_err = _opt_bool_strict(body, 'speak', False)
        if s_err:
            return web.json_response({'ok': False, 'error': s_err}, status=400)
        urgent, u_err = _opt_bool_strict(body, 'urgent', False)
        if u_err:
            return web.json_response({'ok': False, 'error': u_err}, status=400)

        who_ignored = ''
        family: list[str] = []
        if who:
            f_st, f_json = await _local_http(_home_base(), '/api/home/messages?limit=1', timeout_s=3.0)
            if f_st == 200 and isinstance(f_json, dict):
                family = [str(f) for f in (f_json.get('family') or []) if isinstance(f, str) and f.strip()]
            mapped = _map_family_who(who, family)
            if mapped:
                who = mapped
            elif family:
                who_ignored, who = who, ''

        dnd = _eval_dnd(urgent=urgent)
        is_silent = bool(dnd.get('silent'))
        st_c, h_json = await _local_http(
            _home_base(),
            '/api/home/messages',
            method='POST',
            payload={'text': text, 'who': who, 'quiet': is_silent},
            timeout_s=4.0,
        )
        if st_c < 200 or st_c >= 300 or not isinstance(h_json, dict) or not h_json.get('ok'):
            err_msg = str((h_json or {}).get('error') or f'家庭留言保存失败 (HTTP {st_c})')
            return web.json_response({'ok': False, 'error': err_msg}, status=st_c if 400 <= st_c < 500 else 502)

        spoken = False
        speak_denied = False
        if speak and not is_silent:
            if not _perm_allowed('notify_card'):
                speak_denied = True
            else:
                spoken_src = muse_api.clean_for_tts(f'家庭留言：{text}', max_chars=muse_api.MAX_SPEAK_CHARS)
                if spoken_src:
                    spoken, _ = _queue_say(spoken_src, tag='muse-notify', urgent=urgent)

        await _log_inbox(f'已写入家庭留言板：{text}', 'home', silent=is_silent, urgent=urgent)
        msg_out: dict[str, object] = {
            'ok': True,
            'action': 'add',
            'message': h_json.get('message'),
            'who': who,
            'silent': is_silent,
            'spoken': spoken,
            'reason': dnd.get('reason', 'daytime'),
        }
        if who_ignored:
            msg_out['who_ignored'] = who_ignored
            msg_out['family'] = family
            msg_out['note'] = f"留言已保存，但「{who_ignored}」不是留言板上的家庭成员，所以没有署名（可选：{'、'.join(family)}，也可以说大宝/二宝）"
        if speak_denied:
            msg_out['speak_denied'] = True
        return web.json_response(msg_out)

    async def hook_home_countdown(request):
        body, err = await _req_json_dict(request, required=True)
        if err is not None:
            return err
        act = str(body.get('action') or 'add').strip().lower()
        if act in _COUNTDOWN_READ_ACTIONS:
            need_perm = 'home_read'
        elif act in _COUNTDOWN_WRITE_ACTIONS:
            need_perm = 'home_write'
        else:
            return web.json_response({'ok': False, 'error': f'不支持的倒数日操作: {act}'}, status=400)
        err_resp = _require_perm(need_perm)
        if err_resp is not None:
            return err_resp
        if not _plg_on('countdown'):
            return web.json_response({'ok': False, 'disabled': True, 'error': '倒数日插件未开启'}, status=409)

        fwd: dict[str, object] = {'action': act}
        for sk in ('id', 'title', 'keyword', 'kind', 'date', 'lunar_date', 'category', 'who'):
            if sk in body and body[sk] is not None:
                if not isinstance(body[sk], str):
                    return web.json_response({'ok': False, 'error': f'{sk} 必须是字符串'}, status=400)
                if body[sk].strip():
                    fwd[sk] = body[sk].strip()[:(64 if sk == 'id' else 48)]
        for ik in ('lunar_month', 'lunar_day', 'start_year'):
            v = body.get(ik)
            if v is not None:
                if isinstance(v, bool) or (isinstance(v, float) and (not math.isfinite(v) or not v.is_integer())):
                    return web.json_response({'ok': False, 'error': f'{ik} 必须是整数'}, status=400)
                try:
                    fwd[ik] = int(v)
                except (TypeError, ValueError, OverflowError):
                    return web.json_response({'ok': False, 'error': f'{ik} 必须是整数'}, status=400)
        open_ui_denied = False
        for bk in ('lunar_leap', 'pinned', 'open_ui', 'all'):
            if bk in body and body[bk] is not None:
                if not isinstance(body[bk], bool):
                    return web.json_response({'ok': False, 'error': f'{bk} 必须是布尔值'}, status=400)
                if bk == 'open_ui' and body[bk] is True and not _perm_allowed('device_display'):
                    open_ui_denied = True
                    continue
                fwd[bk] = body[bk]

        if act in ('delete', 'remove', 'cancel') and fwd.get('all') is True:
            conf_ok, conf_err = _confirm_flag(body)
            if conf_err:
                return web.json_response({'ok': False, 'error': conf_err}, status=400)
            if not conf_ok:
                l_st, l_json = await _local_http(_home_base(), '/api/home/countdowns', timeout_s=3.0)
                if l_st != 200 or not isinstance(l_json, dict):
                    return web.json_response({'ok': False, 'error': f'读取倒数日失败 (HTTP {l_st})'}, status=502)
                cd_all = [e for e in (l_json.get('items') or []) if isinstance(e, dict) and e.get('id')]
                if cd_all:
                    return _need_confirm_resp(
                        f'这会删除家里全部 {len(cd_all)} 个倒数日/纪念日',
                        items=[{k: e.get(k) for k in ('id', 'title', 'date', 'days') if e.get(k) is not None} for e in cd_all[:20]],
                    )

        st_c, h_json = await _local_http(
            _home_base(),
            '/api/home/countdowns/tool',
            method='POST',
            payload=fwd,
            timeout_s=4.0,
        )
        if st_c < 200 or st_c >= 300 or not isinstance(h_json, dict) or not h_json.get('ok'):
            err_msg = str((h_json or {}).get('text') or (h_json or {}).get('error') or '倒数日操作失败')
            err_out: dict[str, object] = {'ok': False, 'error': err_msg}
            if isinstance(h_json, dict) and isinstance(h_json.get('items'), list):
                err_out['items'] = h_json['items']
            return web.json_response(err_out, status=400 if (h_json and h_json.get('ok') is False) else 502)

        res_txt = str(h_json.get('text') or '').strip()
        if act in _COUNTDOWN_WRITE_ACTIONS:
            await _log_inbox(f'倒数日更新：{res_txt or act}', 'home')
        ok_out: dict[str, object] = {'ok': True, 'action': act, 'text': res_txt}
        for fk in ('item', 'updated', 'items', 'removed', 'deleted', 'count'):
            if fk in h_json:
                ok_out[fk] = h_json[fk]
        if open_ui_denied:
            ok_out['open_ui_denied'] = True
        return web.json_response(ok_out)

    async def hook_home_brief(request):
        err_resp = _require_perm('home_read')
        if err_resp is not None:
            return err_resp
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err

        raw_secs = body.get('sections') if body else None
        if raw_secs is None:
            want = set(_BRIEF_ALL_SECTIONS)
        elif isinstance(raw_secs, list) and all(isinstance(x, str) for x in raw_secs):
            want = {x.strip().lower() for x in raw_secs if x.strip().lower() in _BRIEF_ALL_SECTIONS}
        elif isinstance(raw_secs, str) and raw_secs.strip():
            want = {x.strip().lower() for x in raw_secs.split(',') if x.strip().lower() in _BRIEF_ALL_SECTIONS}
        else:
            return web.json_response({'ok': False, 'error': 'sections 参数格式无效'}, status=400)
        if not want:
            want = set(_BRIEF_ALL_SECTIONS)

        home_url = _home_base()
        coros: dict[str, object] = {}
        if 'weather' in want:
            coros['weather'] = _local_http(home_url, '/api/home/weather', timeout_s=2.5)
        if 'schedules' in want and _plg_on('schedule'):
            coros['schedules'] = _local_http(home_url, '/api/home/schedules', timeout_s=2.5)
        if 'checkins' in want and _plg_on('checkins'):
            coros['checkins'] = _local_http(home_url, '/api/home/checkins', timeout_s=2.5)
        if 'countdowns' in want and _plg_on('countdown'):
            coros['countdowns'] = _local_http(home_url, '/api/home/countdowns', timeout_s=2.5)
        if 'messages' in want:
            coros['messages'] = _local_http(home_url, '/api/home/messages?limit=8', timeout_s=2.5)
        if 'messages' in want or 'alarms' in want:
            coros['state'] = _local_http(home_url, '/api/home/state', timeout_s=2.5)

        keys = list(coros.keys())
        vals = await asyncio.gather(*(coros[k] for k in keys)) if keys else []
        fetched = {k: v[1] for k, v in zip(keys, vals) if v[0] == 200 and isinstance(v[1], dict)}

        now_dt = _tz.local_now() if _tz is not None else datetime.now().astimezone()
        brief: dict[str, object] = {}
        summary_lines: list[str] = []

        if 'weather' in want:
            wj = fetched.get('weather')
            if isinstance(wj, dict) and wj.get('ok'):
                nw = wj.get('now') if isinstance(wj.get('now'), dict) else {}
                aw = wj.get('air') if isinstance(wj.get('air'), dict) else {}
                w_entry = {
                    'city': wj.get('city') or '',
                    'temp': nw.get('temp'),
                    'text': nw.get('text') or '',
                    'aqi': aw.get('aqi'),
                    'daily': (wj.get('daily') or [])[:3],
                }
                brief['weather'] = w_entry
                summary_lines.append(f"天气：{w_entry['city']} {w_entry['text']} {w_entry['temp']}°C" + (f" AQI {w_entry['aqi']}" if w_entry.get('aqi') is not None else ''))

        if 'alarms' in want:
            st_j = fetched.get('state') if isinstance(fetched.get('state'), dict) else {}
            tmr = st_j.get('timer') if isinstance(st_j.get('timer'), dict) else None
            desk_tmr = tmr if (tmr and tmr.get('phase') in ('running', 'paused')) else None
            if not _plg_on('alarms'):
                brief['alarms'] = {'disabled': True, 'desk_timer': desk_tmr}
            else:
                al_items = []
                if callable(getattr(client, 'alarm_view', None)):
                    with contextlib.suppress(Exception):
                        av = client.alarm_view()
                        for it in (av.get('items') or [])[:16]:
                            if isinstance(it, dict):
                                al_items.append({k: it[k] for k in ('id', 'kind', 'type', 'label', 'when', 'in', 'repeat') if it.get(k) not in (None, '')})
                brief['alarms'] = {'items': al_items[:12], 'desk_timer': desk_tmr}
                top_al = [x for x in al_items if not _is_med_alarm(x)][:3] or al_items[:3]
                al_parts = [f"{x.get('when') or x.get('in', '')} {x.get('label', '')}".strip() for x in top_al]
                if desk_tmr is not None:
                    tmr_lbl = str(desk_tmr.get('label') or ('正向计时' if desk_tmr.get('mode') == 'stopwatch' else '倒计时')).strip()
                    rem_s = int(round(float(desk_tmr.get('remaining') or 0))) if desk_tmr.get('mode') != 'stopwatch' else None
                    al_parts.append(f'{tmr_lbl}(剩{rem_s}秒)' if rem_s is not None else tmr_lbl)
                if al_parts:
                    summary_lines.append('闹钟/提醒：' + '；'.join(al_parts))

        if 'schedules' in want:
            if not _plg_on('schedule'):
                brief['schedules'] = {'disabled': True}
            elif isinstance(fetched.get('schedules'), dict):
                today_wd = str(now_dt.isoweekday())
                tmr_wd = str((now_dt + timedelta(days=1)).isoweekday())
                kids_out = []
                for kd in (fetched['schedules'].get('kids') or [])[:4]:
                    if not isinstance(kd, dict):
                        continue
                    grid = kd.get('grid') if isinstance(kd.get('grid'), dict) else {}
                    per_cap = int(kd.get('periods') or 9)
                    sat_ok = True if 'has_sat' not in kd else bool(kd.get('has_sat'))
                    td_raw = grid.get(today_wd) if (today_wd != '6' or sat_ok) else []
                    tm_raw = grid.get(tmr_wd) if (tmr_wd != '6' or sat_ok) else []
                    td_list = [str(s).strip() for s in (td_raw or [])[:per_cap] if str(s).strip()]
                    tm_list = [str(s).strip() for s in (tm_raw or [])[:per_cap] if str(s).strip()]
                    kids_out.append({
                        'name': str(kd.get('name') or ''),
                        'today_weekday': _WEEKDAY_CN.get(today_wd, today_wd),
                        'today_subjects': td_list,
                        'tomorrow_weekday': _WEEKDAY_CN.get(tmr_wd, tmr_wd),
                        'tomorrow_subjects': tm_list,
                    })
                brief['schedules'] = {'kids': kids_out}
                if kids_out:
                    summary_lines.append('课表：' + '；'.join(f"{k['name']}今日{'/'.join(k['today_subjects']) or '无课'}" for k in kids_out))

        if 'checkins' in want:
            if not _plg_on('checkins'):
                brief['checkins'] = {'disabled': True}
            elif isinstance(fetched.get('checkins'), dict):
                cj = fetched['checkins']
                c_out = {
                    'today': cj.get('today'),
                    'done': cj.get('done', 0),
                    'total': cj.get('total', 0),
                    'pending': cj.get('pending', 0),
                    'due_now': cj.get('due_now', 0),
                    'due_label': cj.get('due_label') or '',
                    'next_label': cj.get('next_label') or '',
                }
                brief['checkins'] = c_out
                summary_lines.append(f"打卡：{c_out['done']}/{c_out['total']} 已完成" + (f"，待办 {c_out['due_label']}" if c_out['due_label'] else ''))

        if 'countdowns' in want:
            if not _plg_on('countdown'):
                brief['countdowns'] = {'disabled': True}
            elif isinstance(fetched.get('countdowns'), dict):
                cd_items = [
                    {k: it.get(k) for k in ('id', 'title', 'days', 'date', 'target_date', 'rule_label', 'kind', 'pinned', 'who') if it.get(k) not in (None, '')}
                    for it in (fetched['countdowns'].get('items') or [])[:12]
                    if isinstance(it, dict)
                ]
                brief['countdowns'] = {'items': cd_items}
                if cd_items:
                    summary_lines.append('倒数日：' + '；'.join(f"{x.get('title', '')}({x.get('days', '')}天)" for x in cd_items[:3]))

        if 'messages' in want:
            st_j = fetched.get('state') if isinstance(fetched.get('state'), dict) else {}
            msgs = st_j.get('messages') if isinstance(st_j.get('messages'), dict) else {}
            msg_full = fetched.get('messages') if isinstance(fetched.get('messages'), dict) else None
            raw_list = (msg_full.get('messages') if msg_full is not None else msgs.get('recent')) or []
            rec = [_msg_brief(m) for m in raw_list[:8] if isinstance(m, dict)]
            if msg_full is not None and 'unread' not in msgs:
                unread_cnt = sum(1 for m in raw_list if isinstance(m, dict) and m.get('read_at') is None)
            else:
                unread_cnt = int(msgs.get('unread') or 0)
            brief['messages'] = {'unread': unread_cnt, 'recent': rec}
            if unread_cnt > 0:
                summary_lines.append(f'留言板：{unread_cnt} 条未读')

        return web.json_response({
            'ok': True,
            'generated_at': now_dt.isoformat(timespec='seconds'),
            'brief': brief,
            'summary': '\n'.join(summary_lines) or '暂无需要播报的家庭日常数据',
        })

    # ---- Feature 1, 2, 4, 9: /home/schedule, /home/checkin, /device/scene, /broadcast ----

    async def hook_home_schedule(request):
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err
        act = str(body.get('action') or 'list').strip().lower()
        if act in _SCHED_READ_ACTIONS:
            need_perm = 'home_read'
        elif act in _SCHED_WRITE_ACTIONS:
            need_perm = 'home_write'
        else:
            return web.json_response({'ok': False, 'error': f'不支持的课表操作: {act}'}, status=400)
        err_resp = _require_perm(need_perm)
        if err_resp is not None:
            return err_resp
        if not _plg_on('schedule'):
            return web.json_response({'ok': False, 'disabled': True, 'error': '双孩课程表插件未开启'}, status=409)

        st_c, s_json = await _local_http(_home_base(), '/api/home/schedules', timeout_s=3.0)
        if st_c != 200 or not isinstance(s_json, dict):
            return web.json_response({'ok': False, 'error': f'读取课表失败 (HTTP {st_c})'}, status=502)
        kids = [k for k in (s_json.get('kids') or []) if isinstance(k, dict)]

        if act in _SCHED_READ_ACTIONS:
            now_dt = _local_now_dt()
            if body.get('kid') is not None and str(body.get('kid')).strip():
                _, kd, kerr = _resolve_kid(kids, body.get('kid'))
                if kd is None:
                    return web.json_response({'ok': False, 'error': kerr or '未找到孩子课表'}, status=409 if (kerr and '多个' in kerr) else 404)
                sel_kids = [kd]
            else:
                sel_kids = kids
            compact = [_compact_kid_schedule(k) for k in sel_kids]
            filter_day = None
            if body.get('day') not in (None, ''):
                filter_day = _parse_sched_day(body['day'], now_dt)
                if filter_day is None:
                    return web.json_response({'ok': False, 'error': '星期参数无效（请用 1-6 或 周一..周六/今天/明天）'}, status=400)
                if filter_day == '7':
                    for ck in compact:
                        ck['grid'] = {'7': []}
                    return web.json_response({'ok': True, 'action': 'list', 'kids': compact, 'summary': '周日无课'})
                for ck in compact:
                    g = ck['grid']
                    ck['grid'] = {filter_day: g.get(filter_day, [])}
            parts = []
            for ck in compact:
                g = ck['grid']
                days_s = []
                for dk in sorted(g):
                    row = [s or '空' for s in g[dk]]
                    days_s.append(f"{_WEEKDAY_CN.get(dk, dk)}：{'/'.join(row)}")
                parts.append(f"{ck['name']}（{'；'.join(days_s)}）")
            return web.json_response({'ok': True, 'action': 'list', 'kids': compact, 'summary': '\n'.join(parts)})

        _, kd, kerr = _resolve_kid(kids, body.get('kid'))
        if kd is None:
            return web.json_response({'ok': False, 'error': kerr or '未找到孩子课表'}, status=409 if (kerr and '多个' in kerr) else 404)
        kid_id = str(kd.get('id') or 'kid1')
        kid_name = str(kd.get('name') or kid_id)
        periods = int(kd.get('periods') or 7)
        now_dt = _local_now_dt()

        conf_ok, conf_err = _confirm_flag(body)
        if conf_err:
            return web.json_response({'ok': False, 'error': conf_err}, status=400)
        if act == 'clear':
            filled_n = _sched_filled_cells(kd)
            if filled_n and not conf_ok:
                return _need_confirm_resp(f'这会清空{kid_name}的整张课程表（现有 {filled_n} 节课）', kid=kid_id, kid_name=kid_name, filled=filled_n)
            p_st, p_json = await _local_http(_home_base(), '/api/home/schedules', method='POST', payload={'action': 'clear_grid', 'kid': kid_id}, timeout_s=4.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': '清空课表失败'}, status=502)
            return web.json_response({'ok': True, 'action': 'clear', 'kid': kid_id, 'kid_name': kid_name, 'message': f'已清空{kid_name}的课程表'})

        if act == 'set_cell':
            d_key = _parse_sched_day(body.get('day'), now_dt)
            if d_key is None or d_key == '7':
                return web.json_response({'ok': False, 'error': '请提供有效的上课星期 day（1-6 或 周一..周六）'}, status=400)
            try:
                per = _int_strict(body.get('period'), 1, 9, 'period')
            except ValueError as exc:
                return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            raw_sub = body.get('subject')
            if raw_sub is not None and not isinstance(raw_sub, str):
                return web.json_response({'ok': False, 'error': 'subject 必须是字符串'}, status=400)
            subj = str(raw_sub or '').strip()[:8]
            p_st, p_json = await _local_http(
                _home_base(),
                '/api/home/schedules',
                method='POST',
                payload={'action': 'set_cell', 'kid': kid_id, 'day': d_key, 'period': per - 1, 'subject': subj},
                timeout_s=4.0,
            )
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': '修改课程表失败'}, status=502)
            extra_upd: dict[str, object] = {}
            if subj and per > periods:
                extra_upd['periods'] = min(9, per)
            if d_key == '6' and subj and not kd.get('has_sat'):
                extra_upd['has_sat'] = True
            if extra_upd:
                await _local_http(_home_base(), '/api/home/schedules', method='POST', payload={'action': 'update_kid', 'kid': kid_id, **extra_upd}, timeout_s=4.0)
            desc = f'已把{kid_name}{_WEEKDAY_CN[d_key]}第{per}节' + (f'改为「{subj}」' if subj else '清空')
            return web.json_response({'ok': True, 'action': 'set_cell', 'kid': kid_id, 'kid_name': kid_name, 'day': d_key, 'period': per, 'subject': subj, 'message': desc})

        if act == 'swap':
            f_day = _parse_sched_day(body.get('from_day') or body.get('day'), now_dt)
            if f_day is None or f_day == '7':
                return web.json_response({'ok': False, 'error': '请提供有效的原课程星期 from_day（1-6 或 周一..周六）'}, status=400)
            t_day_raw = body.get('to_day') or body.get('from_day') or body.get('day')
            t_day = _parse_sched_day(t_day_raw, now_dt)
            if t_day is None or t_day == '7':
                return web.json_response({'ok': False, 'error': '请提供有效的目标星期 to_day（1-6 或 周一..周六）'}, status=400)

            raw_g = kd.get('grid') if isinstance(kd.get('grid'), dict) else {}
            new_grid = {dk: list(raw_g.get(dk) or [''] * 9)[:9] for dk in ('1', '2', '3', '4', '5', '6')}
            for dk in new_grid:
                while len(new_grid[dk]) < 9:
                    new_grid[dk].append('')

            def _find_period(day_k: str, p_raw: object, s_raw: object, tag: str) -> tuple[int | None, web.Response | None]:
                if p_raw not in (None, ''):
                    try:
                        p1 = _int_strict(p_raw, 1, 9, tag)
                    except ValueError as exc:
                        return None, web.json_response({'ok': False, 'error': str(exc)}, status=400)
                    return p1 - 1, None
                if isinstance(s_raw, str) and s_raw.strip():
                    kw_s = s_raw.strip()
                    col = new_grid[day_k][:periods]
                    exact = [i for i, v in enumerate(col) if v and v == kw_s]
                    hits = exact if len(exact) == 1 else [i for i, v in enumerate(col) if v and (kw_s in v or v in kw_s)]
                    if not hits:
                        return None, web.json_response({'ok': False, 'error': f'{kid_name}{_WEEKDAY_CN[day_k]}没有找到「{kw_s}」课', 'day_schedule': col}, status=404)
                    if len(hits) > 1:
                        pos = '、'.join(f'第{i + 1}节' for i in hits)
                        return None, web.json_response({'ok': False, 'error': f'{kid_name}{_WEEKDAY_CN[day_k]}有多个「{kw_s}」（{pos}），请指定节次', 'day_schedule': col}, status=409)
                    return hits[0], None
                return None, web.json_response({'ok': False, 'error': f'请指定{tag}节次或课程名称'}, status=400)

            fp_idx, f_err = _find_period(f_day, body.get('from_period'), body.get('from_subject'), 'from_period')
            if f_err is not None or fp_idx is None:
                return f_err  # type: ignore[return-value]
            tp_idx, t_err = _find_period(t_day, body.get('to_period'), body.get('to_subject'), 'to_period')
            if t_err is not None or tp_idx is None:
                return t_err  # type: ignore[return-value]
            if (f_day, fp_idx) == (t_day, tp_idx):
                return web.json_response({'ok': False, 'error': '源课程与目标节次相同，无需对调'}, status=400)

            s_a = new_grid[f_day][fp_idx]
            s_b = new_grid[t_day][tp_idx]
            new_grid[f_day][fp_idx], new_grid[t_day][tp_idx] = s_b, s_a
            sw_pay: dict[str, object] = {'action': 'update_kid', 'kid': kid_id, 'grid': new_grid}
            max_sw_p = max(periods, fp_idx + 1, tp_idx + 1)
            if max_sw_p > periods and (s_a or s_b):
                sw_pay['periods'] = min(9, max_sw_p)
            if (f_day == '6' or t_day == '6') and any(new_grid['6']):
                sw_pay['has_sat'] = True
            p_st, p_json = await _local_http(
                _home_base(),
                '/api/home/schedules',
                method='POST',
                payload=sw_pay,
                timeout_s=4.0,
            )
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': '调课保存失败'}, status=502)
            a_lbl = f'{_WEEKDAY_CN[f_day]}第{fp_idx + 1}节（{s_a or "空"}）'
            b_lbl = f'{_WEEKDAY_CN[t_day]}第{tp_idx + 1}节（{s_b or "空"}）'
            return web.json_response({
                'ok': True,
                'action': 'swap',
                'kid': kid_id,
                'kid_name': kid_name,
                'from': {'day': f_day, 'period': fp_idx + 1, 'old': s_a, 'new': s_b},
                'to': {'day': t_day, 'period': tp_idx + 1, 'old': s_b, 'new': s_a},
                'message': f'已为{kid_name}对调 {a_lbl} 和 {b_lbl}',
            })

        if act == 'set_day':
            d_key = _parse_sched_day(body.get('day'), now_dt)
            if d_key is None or d_key == '7':
                return web.json_response({'ok': False, 'error': '请提供有效的星期 day（1-6 或 周一..周六）'}, status=400)
            raw_subs = body.get('subjects')
            if not isinstance(raw_subs, list) or not all(isinstance(x, str) for x in raw_subs):
                return web.json_response({'ok': False, 'error': 'subjects 必须是课程名称数组'}, status=400)
            col = [x.strip()[:8] for x in raw_subs[:9]]
            while len(col) < 9:
                col.append('')
            raw_g = kd.get('grid') if isinstance(kd.get('grid'), dict) else {}
            new_grid = {dk: list(raw_g.get(dk) or [''] * 9)[:9] for dk in ('1', '2', '3', '4', '5', '6')}
            new_grid[d_key] = col
            upd_pay: dict[str, object] = {'action': 'update_kid', 'kid': kid_id, 'grid': new_grid}
            eff_periods = max(periods, max((i + 1 for i, x in enumerate(col) if x), default=0))
            if eff_periods > periods:
                upd_pay['periods'] = min(9, eff_periods)
            if d_key == '6':
                upd_pay['has_sat'] = any(col)
            p_st, p_json = await _local_http(_home_base(), '/api/home/schedules', method='POST', payload=upd_pay, timeout_s=4.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': '保存单日课表失败'}, status=502)
            return web.json_response({
                'ok': True,
                'action': 'set_day',
                'kid': kid_id,
                'kid_name': kid_name,
                'day': d_key,
                'subjects': col[:eff_periods],
                'message': f"已更新{kid_name}{_WEEKDAY_CN[d_key]}课表：{'/'.join(x or '空' for x in col[:eff_periods])}",
            })

        if act == 'import_grid':
            raw_in_grid = body.get('grid')
            if not isinstance(raw_in_grid, dict) or not raw_in_grid:
                return web.json_response({'ok': False, 'error': 'import_grid 需要传入按星期组织的 grid 对象'}, status=400)
            new_grid = {dk: [''] * 9 for dk in ('1', '2', '3', '4', '5', '6')}
            max_len = 0
            parsed_days = 0
            for raw_dk, raw_col in raw_in_grid.items():
                dk = _parse_sched_day(str(raw_dk), now_dt)
                if dk is None or dk == '7':
                    return web.json_response({'ok': False, 'error': f'grid 包含无效星期键: {raw_dk}'}, status=400)
                if not isinstance(raw_col, list) or not all(isinstance(x, str) for x in raw_col):
                    return web.json_response({'ok': False, 'error': f'{raw_dk} 对应的课程列表无效'}, status=400)
                col = [x.strip()[:8] for x in raw_col[:9]]
                last_non_empty = max((i + 1 for i, x in enumerate(col) if x), default=0)
                max_len = max(max_len, last_non_empty)
                while len(col) < 9:
                    col.append('')
                new_grid[dk] = col
                parsed_days += 1
            if parsed_days == 0:
                return web.json_response({'ok': False, 'error': 'grid 没有有效课程数据'}, status=400)
            upd_pay = {'action': 'update_kid', 'kid': kid_id, 'grid': new_grid}
            if isinstance(body.get('name'), str) and body['name'].strip():
                upd_pay['name'] = body['name'].strip()[:12]
            if body.get('periods') is not None:
                try:
                    upd_pay['periods'] = _int_strict(body['periods'], 5, 9, 'periods')
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            elif max_len > periods:
                upd_pay['periods'] = min(9, max(5, max_len))
            if body.get('am_periods') is not None:
                try:
                    upd_pay['am_periods'] = _int_strict(body['am_periods'], 3, 5, 'am_periods')
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            if 'has_sat' in body and body['has_sat'] is not None:
                if not isinstance(body['has_sat'], bool):
                    return web.json_response({'ok': False, 'error': 'has_sat 必须是布尔值'}, status=400)
                upd_pay['has_sat'] = body['has_sat']
            else:
                upd_pay['has_sat'] = any(new_grid['6'])
            filled_n = _sched_filled_cells(kd)
            if filled_n and not conf_ok:
                return _need_confirm_resp(f'这会用新课表整张替换{kid_name}现有的课程表（现有 {filled_n} 节课）', kid=kid_id, kid_name=kid_name, filled=filled_n, days_parsed=parsed_days)
            p_st, p_json = await _local_http(_home_base(), '/api/home/schedules', method='POST', payload=upd_pay, timeout_s=4.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': '批量导入课表失败'}, status=502)
            out_kids = [k for k in (p_json.get('kids') or []) if isinstance(k, dict)]
            saved_kid = out_kids[0 if kid_id == 'kid1' else 1] if len(out_kids) > 1 else kd
            return web.json_response({
                'ok': True,
                'action': 'import_grid',
                'kid': _compact_kid_schedule(saved_kid),
                'days_imported': parsed_days,
                'message': f"已批量导入{saved_kid.get('name', kid_name)}的 {parsed_days} 天课程表",
            })

        # update_kid
        upd_pay = {'action': 'update_kid', 'kid': kid_id}
        if isinstance(body.get('name'), str) and body['name'].strip():
            upd_pay['name'] = body['name'].strip()[:12]
        for ik, lo, hi in (('periods', 5, 9), ('am_periods', 3, 5)):
            if body.get(ik) is not None:
                try:
                    upd_pay[ik] = _int_strict(body[ik], lo, hi, ik)
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        if 'has_sat' in body and body['has_sat'] is not None:
            if not isinstance(body['has_sat'], bool):
                return web.json_response({'ok': False, 'error': 'has_sat 必须是布尔值'}, status=400)
            upd_pay['has_sat'] = body['has_sat']
        if len(upd_pay) == 2:
            return web.json_response({'ok': False, 'error': 'update_kid 至少需要一项参数（name/periods/am_periods/has_sat）'}, status=400)
        p_st, p_json = await _local_http(_home_base(), '/api/home/schedules', method='POST', payload=upd_pay, timeout_s=4.0)
        if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
            return web.json_response({'ok': False, 'error': '更新孩子课表配置失败'}, status=502)
        new_name = str(upd_pay.get('name') or kid_name)
        return web.json_response({'ok': True, 'action': 'update_kid', 'kid': kid_id, 'kid_name': new_name, 'message': f'已更新{new_name}的课表设置'})

    async def hook_home_checkin(request):
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err
        act = str(body.get('action') or 'list').strip().lower()
        if act in _CHECKIN_READ_ACTIONS:
            need_perm = 'home_read'
        elif act in _CHECKIN_WRITE_ACTIONS:
            need_perm = 'home_write'
        else:
            return web.json_response({'ok': False, 'error': f'不支持的打卡操作: {act}'}, status=400)
        err_resp = _require_perm(need_perm)
        if err_resp is not None:
            return err_resp
        if not _plg_on('checkins'):
            return web.json_response({'ok': False, 'disabled': True, 'error': '吃药打卡插件未开启'}, status=409)

        st_c, c_json = await _local_http(_home_base(), '/api/home/checkins', timeout_s=3.0)
        if st_c != 200 or not isinstance(c_json, dict):
            return web.json_response({'ok': False, 'error': f'读取打卡状态失败 (HTTP {st_c})'}, status=502)
        raw_items = [x for x in (c_json.get('items') or []) if isinstance(x, dict)]
        today_log = c_json.get('today_log') if isinstance(c_json.get('today_log'), dict) else {}
        due_map = c_json.get('due_map') if isinstance(c_json.get('due_map'), dict) else {}
        brief_items = [_checkin_brief(it, today_log, due_map) for it in raw_items]

        if act in _CHECKIN_READ_ACTIONS:
            kw_q = str(body.get('keyword') or body.get('title') or '').strip().lower()
            who_q = str(body.get('who') or '').strip().lower()
            filtered = [
                it for it in brief_items
                if (not kw_q or kw_q in str(it['title']).lower() or kw_q in str(it['who']).lower())
                and (not who_q or who_q in str(it['who']).lower())
            ]
            sum_parts = []
            for it in filtered[:8]:
                st_str = '、'.join(f"{s['slot']}({'已打' if s['done'] else ('待打' if s['due'] else '未到')})" for s in it['slot_status'])
                sum_parts.append(f"#{it['id']} {it['who']}·{it['title']}[{st_str}]")
            return web.json_response({
                'ok': True,
                'action': 'list',
                'today': c_json.get('today'),
                'done': int(c_json.get('done') or 0),
                'total': int(c_json.get('total') or 0),
                'pending': int(c_json.get('pending') or 0),
                'due_now': int(c_json.get('due_now') or 0),
                'items': filtered,
                'summary': '；'.join(sum_parts) or '当前没有吃药或习惯打卡项目',
            })

        if act == 'reset_today':
            conf_ok, conf_err = _confirm_flag(body)
            if conf_err:
                return web.json_response({'ok': False, 'error': conf_err}, status=400)
            done_now = int(c_json.get('done') or 0)
            if done_now and not conf_ok:
                return _need_confirm_resp(f'这会清掉今天已打的 {done_now} 次吃药/习惯打卡记录', done=done_now)
            p_st, p_json = await _local_http(_home_base(), '/api/home/checkins', method='POST', payload={'action': 'reset_today'}, timeout_s=8.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': str((p_json or {}).get('error') or '重置今日打卡记录失败')}, status=p_st if 400 <= p_st < 500 else 502)
            return web.json_response({'ok': True, 'action': 'reset_today', 'done': int(p_json.get('done') or 0), 'total': int(p_json.get('total') or 0), 'message': '已清空今天的吃药打卡记录'})

        if act in ('create', 'add'):
            title = str(body.get('title') or '').strip()[:20]
            if not title:
                return web.json_response({'ok': False, 'error': '创建打卡提醒需要提供 title'}, status=400)
            pay: dict[str, object] = {'action': 'create', 'title': title}
            for sk in ('who', 'cat', 'meal', 'cyc'):
                if isinstance(body.get(sk), str) and body[sk].strip():
                    pay[sk] = body[sk].strip()[:16]
            if body.get('times') is not None:
                if not isinstance(body['times'], list) or not all(isinstance(x, str) for x in body['times']):
                    return web.json_response({'ok': False, 'error': 'times 必须是 HH:MM 字符串数组'}, status=400)
                norm_t = [_resolve_checkin_slot(x) for x in body['times']]
                if not norm_t or any(not nt for nt in norm_t):
                    return web.json_response({'ok': False, 'error': 'times 格式无效，请使用 HH:MM'}, status=400)
                pay['times'] = norm_t[:4]
            if body.get('days') is not None:
                try:
                    d_val = _int_strict(body['days'], 0, 90, 'days')
                    raw_cyc = str(pay.get('cyc') or 'daily').strip()
                    if d_val == 1 or (d_val == 0 and raw_cyc != 'daily'):
                        raise ValueError('days 必须在 2 到 90 之间')
                    pay['days'] = d_val
                except ValueError as exc:
                    return web.json_response({'ok': False, 'error': str(exc)}, status=400)

            def _alarm_ids_now() -> set:
                av_fn = getattr(client, 'alarm_view', None)
                av_now = av_fn() if callable(av_fn) else None
                return {i.get('id') for i in ((av_now or {}).get('items') or []) if isinstance(i, dict) and i.get('id') is not None} if isinstance(av_now, dict) else set()

            # Claude r70: the home links a desk alarm to every enabled item with times (any category),
            # inside this same POST; report what really happened instead of guessing from the category.
            ids_before = _alarm_ids_now()
            p_st, p_json = await _local_http(_home_base(), '/api/home/checkins', method='POST', payload=pay, timeout_s=8.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                err_m = str((p_json or {}).get('error') or '添加打卡提醒失败')
                return web.json_response({'ok': False, 'error': err_m}, status=p_st if 400 <= p_st < 500 else 502)
            created_it = (p_json.get('items') or [{}])[-1] if isinstance(p_json.get('items'), list) and p_json.get('items') else {}
            await _log_inbox(f"已添加打卡提醒：{created_it.get('who') or pay.get('who', '大宝')}·{title}", 'home')
            new_alarm_n = len(_alarm_ids_now() - ids_before)
            if new_alarm_n:
                sync_msg = f'，到点会响铃提醒（已同步 {new_alarm_n} 个桌面闹铃）'
            elif not _plg_on('alarms'):
                sync_msg = '（闹钟插件未开启，只记打卡，不会响铃）'
            else:
                sync_msg = '（桌面闹铃稍后自动同步）'
            return web.json_response({'ok': True, 'action': 'create', 'item': created_it, 'alarms_linked': new_alarm_n, 'done': int(p_json.get('done') or 0), 'total': int(p_json.get('total') or 0), 'message': f'已添加吃药/习惯打卡「{title}」{sync_msg}'})

        # Resolve target item for punch / unpunch / update / toggle / delete
        cid_in = str(body.get('id') or '').strip()[:16]
        kw_in = str(body.get('keyword') or ('' if act == 'update' else body.get('title')) or '').strip()
        who_in = str(body.get('who') or '').strip()
        hits: list[dict] = []
        if cid_in:
            hits = [x for x in raw_items if x.get('id') == cid_in]
        elif kw_in:
            kw_l = kw_in.lower()
            pool = [x for x in raw_items if not who_in or who_in.lower() in str(x.get('who') or '').lower()]
            exact = [x for x in pool if str(x.get('title') or '').strip().lower() == kw_l]
            hits = exact if len(exact) == 1 else [x for x in pool if kw_l in str(x.get('title') or '').lower()]
        elif who_in and act in ('punch', 'unpunch', 'toggle', 'delete', 'remove'):
            hits = [x for x in raw_items if who_in.lower() in str(x.get('who') or '').lower()]
        elif len(raw_items) == 1 and act in ('punch', 'unpunch', 'toggle'):
            hits = list(raw_items)
        else:
            return web.json_response({'ok': False, 'error': '请提供 id 或 keyword 指定哪一项打卡提醒', 'items': brief_items}, status=400 if raw_items else 404)

        if len(hits) > 1 and not cid_in and act in ('punch', 'unpunch'):
            active_hits = [x for x in hits if x.get('enabled') and x.get('active_today', True)]
            if active_hits:
                hits = active_hits

        if not hits:
            return web.json_response({'ok': False, 'error': '未找到匹配的打卡提醒', 'items': brief_items}, status=404)
        if len(hits) > 1:
            return web.json_response({'ok': False, 'error': '找到多项匹配的打卡提醒，请传 id 指定哪一项', 'matches': [_checkin_brief(x, today_log, due_map) for x in hits]}, status=409)
        target = hits[0]
        t_cid = str(target['id'])
        t_title = str(target.get('title') or '')

        if act in ('punch', 'unpunch'):
            if not target.get('enabled', True):
                return web.json_response({'ok': False, 'error': f'打卡提醒「{t_title}」当前已暂停，无法打卡或撤销'}, status=400)
            if not target.get('active_today', True):
                return web.json_response({'ok': False, 'error': f'打卡提醒「{t_title}」今日不在有效周期内，无需打卡'}, status=400)
            times = [str(hm) for hm in (target.get('times') or [])]
            slot = _resolve_checkin_slot(body.get('slot'), times) if body.get('slot') not in (None, '') else ''
            if body.get('slot') not in (None, '') and slot not in times:
                return web.json_response({'ok': False, 'error': f"该提醒时段为 {'、'.join(times)}，没有「{body.get('slot')}」时段"}, status=400)
            if not slot:
                if act == 'punch':
                    undone = [hm for hm in times if not today_log.get(f'{t_cid}|{hm}')]
                    if not undone:
                        return web.json_response({'ok': True, 'action': 'punch', 'already_done': True, 'done': int(c_json.get('done') or 0), 'total': int(c_json.get('total') or 0), 'message': f'今天「{t_title}」所有时段都已打过卡了'})
                    due_undone = [hm for hm in undone if due_map.get(f'{t_cid}|{hm}')]
                    slot = due_undone[0] if due_undone else undone[0]
                else:
                    done_slots = [hm for hm in times if today_log.get(f'{t_cid}|{hm}')]
                    if not done_slots:
                        return web.json_response({'ok': False, 'error': f'今天「{t_title}」还没有已打卡时段可撤销'}, status=404)
                    slot = done_slots[-1]
            p_st, p_json = await _local_http(_home_base(), '/api/home/checkins', method='POST', payload={'action': act, 'id': t_cid, 'slot': slot}, timeout_s=8.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': str((p_json or {}).get('error') or f'{act} 打卡失败')}, status=p_st if 400 <= p_st < 500 else 502)
            verb = '已完成打卡' if act == 'punch' else '已取消打卡'
            return web.json_response({
                'ok': True,
                'action': act,
                'id': t_cid,
                'title': t_title,
                'slot': slot,
                'done': int(p_json.get('done') or 0),
                'total': int(p_json.get('total') or 0),
                'pending': int(p_json.get('pending') or 0),
                'message': f'{verb}：{t_title}（{slot}），今日进度 {p_json.get("done", 0)}/{p_json.get("total", 0)}',
            })

        if act in ('delete', 'remove'):
            p_st, p_json = await _local_http(_home_base(), '/api/home/checkins', method='POST', payload={'action': 'delete', 'id': t_cid}, timeout_s=8.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': str((p_json or {}).get('error') or '删除打卡提醒失败')}, status=p_st if 400 <= p_st < 500 else 502)
            return web.json_response({'ok': True, 'action': 'delete', 'id': t_cid, 'title': t_title, 'message': f'已删除吃药/习惯打卡「{t_title}」，并已同步移除关联闹铃'})

        if act == 'toggle':
            pay_t: dict[str, object] = {'action': 'toggle', 'id': t_cid}
            if body.get('enabled') is not None:
                if not isinstance(body['enabled'], bool):
                    return web.json_response({'ok': False, 'error': 'enabled 必须是布尔值'}, status=400)
                pay_t['enabled'] = body['enabled']
            p_st, p_json = await _local_http(_home_base(), '/api/home/checkins', method='POST', payload=pay_t, timeout_s=8.0)
            if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
                return web.json_response({'ok': False, 'error': str((p_json or {}).get('error') or '切换打卡状态失败')}, status=p_st if 400 <= p_st < 500 else 502)
            nxt_it = next((x for x in (p_json.get('items') or []) if isinstance(x, dict) and x.get('id') == t_cid), None)
            now_en = bool((nxt_it or {}).get('enabled', False))
            return web.json_response({'ok': True, 'action': 'toggle', 'id': t_cid, 'title': t_title, 'enabled': now_en, 'message': f'已{"开启" if now_en else "暂停"}打卡提醒「{t_title}」'})

        # update
        pay_u: dict[str, object] = {'action': 'update', 'id': t_cid}
        if isinstance(body.get('title'), str) and body['title'].strip():
            pay_u['title'] = body['title'].strip()[:20]
        for sk in ('who', 'cat', 'meal', 'cyc'):
            if isinstance(body.get(sk), str) and body[sk].strip():
                pay_u[sk] = body[sk].strip()[:16]
        if body.get('times') is not None:
            if not isinstance(body['times'], list) or not all(isinstance(x, str) for x in body['times']):
                return web.json_response({'ok': False, 'error': 'times 必须是 HH:MM 字符串数组'}, status=400)
            norm_t = [_resolve_checkin_slot(x) for x in body['times']]
            if not norm_t or any(not nt for nt in norm_t):
                return web.json_response({'ok': False, 'error': 'times 格式无效，请使用 HH:MM'}, status=400)
            pay_u['times'] = norm_t[:4]
        if body.get('days') is not None:
            try:
                d_val = _int_strict(body['days'], 0, 90, 'days')
                raw_cyc = str(pay_u.get('cyc') or target.get('cyc') or 'daily').strip()
                if d_val == 1 or (d_val == 0 and raw_cyc != 'daily'):
                    raise ValueError('days 必须在 2 到 90 之间')
                pay_u['days'] = d_val
            except ValueError as exc:
                return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        if body.get('enabled') is not None:
            if not isinstance(body['enabled'], bool):
                return web.json_response({'ok': False, 'error': 'enabled 必须是布尔值'}, status=400)
            pay_u['enabled'] = body['enabled']
        p_st, p_json = await _local_http(_home_base(), '/api/home/checkins', method='POST', payload=pay_u, timeout_s=8.0)
        if p_st != 200 or not isinstance(p_json, dict) or not p_json.get('ok'):
            return web.json_response({'ok': False, 'error': str((p_json or {}).get('error') or '更新打卡提醒失败')}, status=p_st if 400 <= p_st < 500 else 502)
        return web.json_response({'ok': True, 'action': 'update', 'id': t_cid, 'title': pay_u.get('title', t_title), 'message': f'已更新打卡提醒「{pay_u.get("title", t_title)}」'})

    async def hook_device_scene(request):
        body, err = await _req_json_dict(request, required=False)
        if err is not None:
            return err
        return await run_device_scene(
            client,
            body or {},
            get_plugins=get_plugins,
            get_policy=get_policy,
            check_perm=True,
            http_call=_local_http,
            say_fn=_queue_say,
        )

    async def hook_broadcast(request):
        err_resp = _require_perm('notify_card')
        if err_resp is not None:
            return err_resp
        body, err = await _req_json_dict(request, required=True)
        if err is not None:
            return err
        raw_text = body.get('text')
        if not isinstance(raw_text, str) or not raw_text.strip():
            return web.json_response({'ok': False, 'error': '缺少广播内容 text'}, status=400)
        vol = 80
        if body.get('volume') is not None:
            try:
                vol = _int_strict(body['volume'], 40, 100, 'volume')
            except ValueError as exc:
                return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        rep = 1
        if body.get('repeat') is not None:
            try:
                rep = _int_strict(body['repeat'], 1, 2, 'repeat')
            except ValueError as exc:
                return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        chime, c_err = _opt_bool_strict(body, 'chime', True)
        if c_err:
            return web.json_response({'ok': False, 'error': c_err}, status=400)
        urgent, u_err = _opt_bool_strict(body, 'urgent', False)
        if u_err:
            return web.json_response({'ok': False, 'error': u_err}, status=400)
        who = str(body.get('who') or '').strip()[:16]
        body_clean = muse_api.clean_for_display(raw_text)[:200]
        spoken_src = f'{who}传话：{body_clean}' if who else body_clean
        tts_text = muse_api.clean_for_tts(spoken_src, max_chars=muse_api.MAX_SPEAK_CHARS) or spoken_src[:muse_api.MAX_SPEAK_CHARS]

        dnd = _eval_dnd(urgent=urgent)
        if dnd.get('silent'):
            await _log_inbox(f'大喇叭静默记录：{spoken_src}', 'notify', silent=True, urgent=urgent)
            return web.json_response({'ok': True, 'spoken': False, 'silent': True, 'reason': dnd.get('reason', 'night_dnd'), 'message': '当前处于静默时段，广播已转为文字记录'})

        blk_fn = getattr(client, '_say_internal_blocked', None)
        if (callable(blk_fn) and blk_fn()) or getattr(client, 'ring', None):
            return web.json_response({'ok': False, 'busy': True, 'error': '设备当前正在响铃或通话中，请稍后再广播'}, status=409)

        say_tasks.difference_update([t for t in say_tasks if t.done()])
        if len(say_tasks) >= _MAX_SAY_TASKS:
            return web.json_response({'ok': False, 'error': '语音播报队列已满，请稍后再试'}, status=429)

        bcast_fn = getattr(client, 'broadcast_internal', None)
        if callable(bcast_fn):
            t = asyncio.create_task(bcast_fn(tts_text, volume=vol, repeat=rep, chime=chime, tag='muse-broadcast'))
            say_tasks.add(t)
            t.add_done_callback(say_tasks.discard)
        else:
            ok_say, say_err = _queue_say(tts_text, tag='muse-notify')
            if not ok_say:
                return web.json_response({'ok': False, 'error': say_err or '无法广播'}, status=503)

        scr = getattr(client, 'screen', None)
        if scr is not None and callable(getattr(scr, 'poke', None)):
            with contextlib.suppress(Exception):
                scr.poke()
        await _log_inbox(f'大喇叭广播：{spoken_src}', 'notify', silent=False, urgent=urgent)
        return web.json_response({
            'ok': True,
            'spoken': True,
            'silent': False,
            'volume': vol,
            'repeat': rep,
            'chime': chime,
            'message': f'已用 {vol}% 音量大喇叭播报{" 2 遍" if rep >= 2 else ""}并将在结束后自动恢复原音量',
        })

    hook.router.add_post('/say', hook_say)
    hook.router.add_post('/alarm', hook_alarm)
    hook.router.add_post('/card', hook_card)
    hook.router.add_post('/broadcast', hook_broadcast)
    hook.router.add_post('/device/status', hook_device_status)
    hook.router.add_post('/device/display', hook_device_display)
    hook.router.add_post('/device/navigate', hook_device_navigate)
    hook.router.add_post('/device/music', hook_device_music)
    hook.router.add_post('/device/scene', hook_device_scene)
    hook.router.add_post('/home/message', hook_home_message)
    hook.router.add_post('/home/countdown', hook_home_countdown)
    hook.router.add_post('/home/schedule', hook_home_schedule)
    hook.router.add_post('/home/checkin', hook_home_checkin)
    hook.router.add_post('/home/brief', hook_home_brief)

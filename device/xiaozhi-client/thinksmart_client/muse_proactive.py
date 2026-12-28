"""Proactive device -> phone Muse reporting (missed alarms, overdue check-ins, Nezha alerts, night light)."""
from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timedelta
import json
import logging
import math
import os
from pathlib import Path
import re
import tempfile
import time

import aiohttp

from . import muse_api, plugins

try:
    import thinksmart_tz as _tz
except Exception:
    _tz = None

log = logging.getLogger(__name__)

DEFAULT_HOME_URL = 'http://127.0.0.1:8095'
DEFAULT_MONITOR_URL = 'http://127.0.0.1:8092'
_HM_RE = re.compile(r'^(\d{1,2}):(\d{2})$')
_PROACTIVE_SENT_TTL_S = 86400.0
_DEFAULT_PROD_POLICY = '/home/ubuntu/.config/thinksmart-client/muse_policy.json'
# Things that are reported once only wait here while Muse cannot be reached.
_LATE_MAX = 8
_LATE_KEEP_S = 12 * 3600.0
_ALARM_KEEP_S = 7 * 86400.0

_DEFAULT_PROACTIVE: dict[str, object] = {
    'enabled': True,
    'missed_alarm': True,
    'overdue_checkin': True,
    'overdue_minutes': 30,
    'server_offline': True,
    'late_night_light': False,
    'late_night_hour': 23,
    'late_night_lux': 1.5,
}


def _local_now() -> datetime:
    if _tz is not None and callable(getattr(_tz, 'local_now', None)):
        return _tz.local_now()
    return datetime.now().astimezone()


def _alert_id(badge: dict) -> str:
    """What the trouble is, without numbers that wander: 92% -> 93% is not news, another server is."""
    txt, kind = str(badge.get('text') or '').strip(), str(badge.get('alert_kind') or '')
    names = badge.get('alert_names')
    if kind not in ('offline', 'disk', 'mem', 'carrier', 'expiry', 'panel', 'kuma') or not isinstance(names, list) or not names:
        return txt
    return ':'.join([kind, ','.join(sorted(map(str, names)))] + ([txt] if kind in ('offline', 'expiry') else []))


def _alert_text(badge: dict, off_names: list[str]) -> str:
    txt, kind = str(badge.get('text') or '').strip() or '发现异常', str(badge.get('alert_kind') or '')
    names = '、'.join(str(n) for n in (badge.get('alert_names') or [])[:5])
    if kind == 'panel' and names:
        return f'服务器监控：{names}同时没有上报，已经超过 10 分钟。多半是监控面板那边的问题，服务器本身不一定有事。'
    if kind == 'expiry' and names:
        return f"服务器续费提醒：{names}{'已到期' if txt == '已到期' else f' {txt}内到期'}。"
    if off_names:
        detail = f"（离线节点：{'、'.join(off_names[:5])}）"
    elif names:
        detail = f'（{names}）'
    elif badge.get('probe_fresh') is False or kind == 'stale':
        detail = '（探针数据暂未刷新）'
    else:
        detail = ''
    return f"{'Kuma 服务' if kind == 'kuma' else '服务器监控'}告警：{txt}{detail}"


class MuseProactiveReporter:
    """Watches key device/family events and pushes concise updates to the owner's Muse chat."""

    def __init__(
        self,
        client,
        *,
        home_url: str | None = None,
        monitor_url: str | None = None,
        poll_interval: float = 60.0,
    ) -> None:
        self.client = client
        self._home_url_override = home_url
        self._monitor_url_override = monitor_url
        self.poll_interval = max(5.0, float(poll_interval))
        self._sent_keys: dict[str, float] = {}
        self._last_push_mono = 0.0
        self._monitor_bad = False
        self._kuma_alarm = None
        self._monitor_last_txt = ''
        self._light_hits = 0
        self._sess: aiohttp.ClientSession | None = None
        self._loaded_sent_path: str | None = None
        self._late: list[dict[str, object]] = []
        self._late_fails = 0
        self._late_skip = 0
        self._flushing = False
        self._save_lock = asyncio.Lock()
        self._alarm_saved: dict[str, object] | None = None
        self._owner = muse_api.rooms.load().owner
        self._load_sent()

    def _sync_owner(self) -> None:
        cur_owner = muse_api.rooms.current().owner
        if cur_owner and self._owner and cur_owner != self._owner:
            self._sent_keys.clear()
            self._monitor_bad = False
            self._monitor_last_txt = ''
            self._kuma_alarm = None
            self._alarm_saved = None
            self._last_push_mono = 0.0
        if cur_owner:
            self._owner = cur_owner

    def _sent_store_path(self) -> Path | None:
        env_s = str(os.environ.get('THINKSMART_MUSE_PROACTIVE_SENT') or '').strip()
        if env_s:
            return Path(env_s)
        if os.environ.get('THINKSMART_MUSE_POLICY_FILE') or self._home_url_override or self._monitor_url_override:
            return None
        mp = muse_api._muse_policy()
        pol_p = ''
        if mp is not None and callable(getattr(mp, 'policy_path', None)):
            with contextlib.suppress(Exception):
                pol_p = str(mp.policy_path())
        if pol_p and pol_p != _DEFAULT_PROD_POLICY:
            return None
        return Path(_DEFAULT_PROD_POLICY).parent / 'proactive_sent.json'

    def _load_sent(self) -> None:
        p = self._sent_store_path()
        if p is None:
            return
        self._loaded_sent_path = str(p)
        try:
            if not p.is_file():
                return
            raw = json.loads(p.read_text(encoding='utf-8'))
            if not isinstance(raw, dict):
                return
            now_w = time.time()
            cur_owner = muse_api.rooms.load().owner
            saved_owner = str(raw.get('_owner') or '')
            same_owner = not (cur_owner and saved_owner and cur_owner != saved_owner)
            if same_owner:
                for k, v in raw.items():
                    if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool):
                        ts = float(v)
                        if -300.0 <= (now_w - ts) <= _PROACTIVE_SENT_TTL_S:
                            self._sent_keys[k] = ts
                self._load_alarm(raw.get('_alarm'), now_w)
            self._late = [
                {k: str(m.get(k) or '') for k in ('text', 'category', 'source', 'card_summary')} | {
                    'at': float(m['at']), 'scope': str(m.get('scope', '')), 'uncertain': bool(m.get('uncertain'))}
                for m in (raw.get('_late') or [])[-_LATE_MAX:]
                if isinstance(m, dict) and m.get('text') and isinstance(m.get('at'), (int, float)) and not m.get('uncertain')
            ]
        except Exception:
            log.debug('load proactive_sent failed', exc_info=True)

    def _open_alarm(self) -> dict[str, object] | None:
        """The server trouble Muse was told about and that is not over yet."""
        if not self._monitor_bad:
            return None
        kuma = getattr(self, '_kuma_alarm', None)
        return {'text': self._monitor_last_txt, 'kuma': [kuma[0], sorted(kuma[1])] if kuma else None}

    def _load_alarm(self, raw: object, now_w: float) -> None:
        """Without this a restart in the middle of an outage swallows the all-clear."""
        if not isinstance(raw, dict) or not -300.0 <= now_w - float(raw.get('at') or 0) <= _ALARM_KEEP_S:
            return
        self._monitor_bad = True
        self._monitor_last_txt = str(raw.get('text') or '')
        kuma = raw.get('kuma')
        if isinstance(kuma, list) and len(kuma) == 2 and isinstance(kuma[1], list):
            self._kuma_alarm = (kuma[0], set(kuma[1]))
        self._alarm_saved = self._open_alarm()

    def _snapshot_sent_payload(self) -> tuple[Path | None, str]:
        self._alarm_saved = self._open_alarm()
        p = self._sent_store_path()
        if p is None:
            return None, ''
        now_w = time.time()
        pruned = {
            k: v for k, v in self._sent_keys.items()
            if isinstance(v, (int, float)) and -300.0 <= (now_w - float(v)) <= _PROACTIVE_SENT_TTL_S
        }
        cur_owner = muse_api.rooms.current().owner
        if cur_owner:
            pruned['_owner'] = cur_owner
        if self._late:
            pruned['_late'] = list(self._late)
        if self._alarm_saved:
            pruned['_alarm'] = {**self._alarm_saved, 'at': now_w}
        return p, json.dumps(pruned, ensure_ascii=False, separators=(',', ':'))

    @staticmethod
    def _write_sent_file(p: Path, data_s: str) -> None:
        if p.is_symlink() or p.parent.is_symlink():
            raise OSError(f'refusing symlink proactive store: {p}')
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp_n = ''
        try:
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=str(p.parent), prefix='.proactive_sent_', suffix='.tmp', delete=False) as tf:
                tmp_n = tf.name
                tf.write(data_s)
                tf.flush()
                os.fsync(tf.fileno())
            os.chmod(tmp_n, 0o600)
            os.replace(tmp_n, str(p))
            with contextlib.suppress(OSError):
                dfd = os.open(str(p.parent), os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
        except Exception:
            if tmp_n:
                with contextlib.suppress(OSError):
                    os.unlink(tmp_n)
            raise

    def _save_sent(self) -> None:
        p, data_s = self._snapshot_sent_payload()
        if p is None:
            return
        try:
            self._write_sent_file(p, data_s)
        except Exception:
            log.debug('save proactive_sent failed', exc_info=True)

    async def _save_sent_async(self) -> None:
        # Snapshot after acquiring the lock so a slow write cannot revive a sent item.
        async with self._save_lock:
            p, data_s = self._snapshot_sent_payload()
            if p is None:
                return
            try:
                await asyncio.to_thread(self._write_sent_file, p, data_s)
            except Exception:
                log.debug('save proactive_sent failed', exc_info=True)

    async def _ensure_sess(self) -> aiohttp.ClientSession:
        if self._sess is None or self._sess.closed:
            self._sess = aiohttp.ClientSession(trust_env=False, timeout=aiohttp.ClientTimeout(total=4.0))
        return self._sess

    async def aclose(self) -> None:
        sess = self._sess
        self._sess = None
        if sess is not None and not sess.closed:
            with contextlib.suppress(Exception):
                await sess.close()

    def _home_base(self) -> str:
        raw = self._home_url_override or os.environ.get('THINKSMART_HOME_URL') or DEFAULT_HOME_URL
        return str(raw).strip().rstrip('/') or DEFAULT_HOME_URL

    def _monitor_base(self) -> str:
        raw = self._monitor_url_override or os.environ.get('THINKSMART_MONITOR_URL') or DEFAULT_MONITOR_URL
        return str(raw).strip().rstrip('/') or DEFAULT_MONITOR_URL

    def _policy_cfg(self) -> dict[str, object]:
        cfg = dict(_DEFAULT_PROACTIVE)
        mp = muse_api._muse_policy()
        if mp is not None and callable(getattr(mp, 'load_policy', None)):
            with contextlib.suppress(Exception):
                pol = mp.load_policy()
                raw = pol.get('proactive_reports') if isinstance(pol, dict) else None
                if isinstance(raw, dict):
                    cfg.update(raw)
        return cfg

    def _can_push(self, key: str, cooldown_s: float = 3600.0, *, urgent: bool = False) -> bool:
        if not plugins.is_plugin_enabled('muse'):
            return False
        if not self._policy_cfg().get('enabled'):
            return False
        self._sync_owner()
        p = self._sent_store_path()
        if p is not None and str(p) != self._loaded_sent_path:
            self._load_sent()
        now_w = time.time()
        now_m = time.monotonic()
        if len(self._sent_keys) > 256:
            stale = [k for k, ts in self._sent_keys.items() if now_w - ts > _PROACTIVE_SENT_TTL_S]
            for k in stale:
                self._sent_keys.pop(k, None)
            if len(self._sent_keys) > 256:
                for k in list(sorted(self._sent_keys, key=self._sent_keys.__getitem__))[:64]:
                    self._sent_keys.pop(k, None)
        prev = self._sent_keys.get(key)
        if prev is not None and (now_w - prev) < cooldown_s:
            return False
        if not urgent and self._last_push_mono > 0.0 and (now_m - self._last_push_mono) < 15.0:
            return False
        return True

    def _mark_sent(self, key: str, *, flush: bool = True) -> None:
        self._sent_keys[key] = time.time()
        self._last_push_mono = time.monotonic()
        if flush:
            self._save_sent()

    @muse_api.rooms.pinned
    async def push_or_keep(self, text: str, *, category: str, source: str = 'device', later: str = '',
                           card_summary: str = '', card_reply=None, card_key: str = '', card_order: int = 0) -> bool:
        """Report something that happens only once. What Muse cannot take now is sent when it is back."""
        extra: dict[str, object] = {'return_inbox': False}
        if card_summary:
            extra['card_summary'] = card_summary
        if card_reply is not None:
            extra['card_reply'] = card_reply
        if card_key:
            extra['card_key'] = card_key
            extra['card_order'] = card_order
        st, out = await muse_api.push_report(self.client, text, category=category, source=source, **extra)
        if st == 200:
            return True
        if (out or {}).get('uncertain'):
            # Delivery outcome is unknown; never replay or occupy the retry queue.
            return False
        if st in (502, 503, 504) or (st == 409 and not (out or {}).get('disabled')):
            self._late.append({'text': (later or text)[:300], 'category': category, 'source': source, 'at': time.time(),
                               'scope': muse_api.rooms.current().delivery_scope(category), 'uncertain': False,
                               **({'card_summary': card_summary[:240]} if category == 'card_action' and card_summary else {})})
            del self._late[:-_LATE_MAX]
            if category == 'card_action':
                self._late_skip = 0
            await self._save_sent_async()
        return False

    def _late_batch(self) -> tuple[str, list[dict[str, object]]]:
        """As many of the waiting messages as fit into one, oldest first, each with its time."""
        now_dt, taken, parts = _local_now(), [], []
        route = muse_api.rooms.current()
        for m in self._late:
            if m.get('uncertain') or not muse_api.rooms.belongs(m, route):
                continue
            # Keep category and permission boundaries when constructing the excerpt.
            # Each interactive selection has its own ID, question and receipt.
            # Keep generic notices batchable and never replay a voice listener.
            if taken and (m.get('card_summary') or taken[0].get('card_summary')):
                break
            if taken and taken[0]['category'] != m['category']:
                continue
            at = datetime.fromtimestamp(float(m['at']), now_dt.tzinfo)
            part = f"{'昨天 ' if at.date() != now_dt.date() else ''}{at:%H:%M} {m['text']}"
            if taken and sum(map(len, parts)) + len(part) > 300:
                break
            taken.append(m)
            parts.append(part)
        return '当时没连上 Muse，现在补上：' + '；'.join(parts), taken

    async def _prune_late(self, cfg):
        if not self._late:
            return
        now_w = time.time()
        allow_alarm = cfg.get('enabled') and cfg.get('missed_alarm')
        fresh = [m for m in self._late if -300.0 <= now_w - float(m['at']) <= _LATE_KEEP_S
                 and (m['category'] != 'missed_alarm' or allow_alarm)]
        if len(fresh) != len(self._late):
            self._late = fresh
            self._late_skip = self._late_fails = 0
            await self._save_sent_async()

    @muse_api.rooms.pinned
    async def flush_late(self) -> int:
        """One drain at a time, including while a report is awaiting its receipt."""
        if self._flushing or not self._late:
            return 0
        self._flushing = True
        try:
            await self._prune_late(self._policy_cfg())
            return await self._send_late()
        finally:
            self._flushing = False

    async def _send_late(self) -> int:
        if self._late_skip > 0:
            self._late_skip -= 1
            return 0
        sent = 0
        while self._late:
            text, taken = self._late_batch()
            if not taken:
                break
            first = taken[0]
            extra: dict[str, object] = {'return_inbox': False}
            if first['category'] == 'card_action':
                if first.get('card_summary'):
                    extra['card_summary'] = str(first['card_summary'])
                from . import muse_card_reply
                ck = muse_card_reply.call_key(self.client)
                if ck:
                    extra['card_key'] = ck
                    extra['card_order'] = 0
            st, result = await muse_api.push_report(
                self.client, text, category=str(first['category']), source=str(first['source']), **extra)
            if (result or {}).get('uncertain'):
                self._late = [m for m in self._late if not any(m is t for t in taken)]
                await self._save_sent_async()
                break
            if st not in (200, 400):
                self._late_fails += 1
                self._late_skip = min(15, 2 ** min(self._late_fails, 10))
                break
            self._late = [m for m in self._late if not any(m is t for t in taken)]
            self._late_fails = 0
            await self._save_sent_async()
            sent += len(taken)
        return sent

    async def notify_missed_alarm(self, items: list[dict], started: float) -> bool:
        valid = [it for it in (items or ()) if isinstance(it, dict)]
        if not valid:
            return False
        cfg = self._policy_cfg()
        if not (cfg.get('enabled') and cfg.get('missed_alarm')):
            return False
        ids_s = ','.join(str(it.get('id') or idx) for idx, it in enumerate(valid))
        key = f'missed:{int(started)}:{ids_s}'
        if not self._can_push(key, cooldown_s=86400.0, urgent=True):
            return False

        parts: list[str] = []
        tz = _tz.get_local_tz() if (_tz is not None and callable(getattr(_tz, 'get_local_tz', None))) else _local_now().tzinfo
        for it in valid[:3]:
            lbl = str(it.get('label') or '').strip() or (
                '倒计时' if it.get('kind') == 'timer' else ('提醒' if it.get('kind') == 'reminder' else '闹钟')
            )
            hm_s = ''
            at_val = it.get('snoozed_until') or it.get('at')
            if not isinstance(at_val, bool) and isinstance(at_val, (int, float)) and float(at_val) > 0:
                with contextlib.suppress(Exception):
                    hm_s = datetime.fromtimestamp(float(at_val), tz).strftime('%H:%M')
            if not hm_s and isinstance(it.get('when'), str):
                hm_s = it['when'].strip()
            if not hm_s and not isinstance(started, bool) and isinstance(started, (int, float)) and float(started) > 0:
                with contextlib.suppress(Exception):
                    hm_s = datetime.fromtimestamp(float(started), tz).strftime('%H:%M')
            parts.append(f'{hm_s} {lbl}'.strip())
        what = f"「{'、'.join(parts)}」无人停止，已自动停止响铃。"
        if await self.push_or_keep(f'漏响闹钟提醒：刚才的{what}', category='missed_alarm', later=f'漏响闹钟提醒：{what}'):
            self._mark_sent(key, flush=False)
            await self._save_sent_async()
            return True
        return False

    async def _fetch_json(self, sess: aiohttp.ClientSession, url: str, timeout_s: float = 2.5) -> dict | None:
        try:
            async with sess.get(url, timeout=aiohttp.ClientTimeout(total=timeout_s)) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json(content_type=None)
                return data if isinstance(data, dict) else None
        except Exception:
            return None

    async def _push_periodic(self, text, category, keys):
        """Throttle an ambiguous send without claiming success or advancing alarm state."""
        status, out = await muse_api.push_report(self.client, text, category=category, source='device')
        if (out or {}).get('uncertain'):
            for key in keys:
                self._mark_sent(key, flush=False)
            await self._save_sent_async()
            return False
        return status == 200

    async def check_overdue_checkins(self, sess: aiohttp.ClientSession, now_dt: datetime | None = None) -> int:
        cfg = self._policy_cfg()
        if not (cfg.get('enabled') and cfg.get('overdue_checkin')):
            return 0
        if not plugins.is_plugin_enabled('checkins'):
            return 0
        data = await self._fetch_json(sess, f'{self._home_base()}/api/home/checkins', timeout_s=3.0)
        if not isinstance(data, dict) or not data.get('ok'):
            return 0
        today_s = str(data.get('today') or '').strip()
        if not today_s:
            return 0
        today_log = data.get('today_log') if isinstance(data.get('today_log'), dict) else {}
        due_map = data.get('due_map') if isinstance(data.get('due_map'), dict) else {}
        overdue_min = int(cfg.get('overdue_minutes') or 30)
        now_dt = now_dt or _local_now()
        now_eff = (now_dt.hour + (24 if now_dt.hour < 4 else 0)) * 60 + now_dt.minute

        due_candidates: list[tuple[str, str, str]] = []
        for it in data.get('items') or []:
            if not isinstance(it, dict) or not it.get('enabled') or not it.get('active_today'):
                continue
            cid = str(it.get('id') or '').strip()
            title = str(it.get('title') or '').strip()
            if not cid or not title:
                continue
            who = str(it.get('who') or '').strip()
            who_p = f'{who} 的 ' if who and who not in ('全家', '孩子') else ''
            for hm in it.get('times') or []:
                hm_s = str(hm or '').strip()
                slot_k = f'{cid}|{hm_s}'
                if slot_k in today_log or due_map.get(slot_k) is not True:
                    continue
                m = _HM_RE.fullmatch(hm_s)
                if not m:
                    continue
                sh, sm = int(m.group(1)), int(m.group(2))
                slot_eff = (sh + (24 if sh < 4 else 0)) * 60 + sm
                elapsed = now_eff - slot_eff
                if not (overdue_min <= elapsed <= 240):
                    continue
                dedup = f'checkin:{today_s}:{cid}:{hm_s}'
                if not self._can_push(dedup, cooldown_s=86400.0):
                    continue
                short_desc = f'{hm_s} {who_p}「{title}」（已超时 {elapsed} 分钟）'
                single_msg = f'漏打卡提醒：今天 {hm_s} {who_p}「{title}」已超时 {elapsed} 分钟仍未在屏幕打卡。'
                due_candidates.append((dedup, short_desc, single_msg))
        if not due_candidates:
            return 0
        if len(due_candidates) == 1:
            msg = due_candidates[0][2]
        else:
            joined = '；'.join(c[1] for c in due_candidates[:4])
            tail = f' 等共 {len(due_candidates)} 项' if len(due_candidates) > 4 else f'（共 {len(due_candidates)} 项）'
            msg = f'漏打卡提醒：今天 {joined}{tail}仍未在屏幕打卡。'
        if await self._push_periodic(msg, 'overdue_checkin', [c[0] for c in due_candidates]):
            for dedup, _, _ in due_candidates:
                self._mark_sent(dedup, flush=False)
            await self._save_sent_async()
            return len(due_candidates)
        return 0

    async def check_monitor_alert(self, sess: aiohttp.ClientSession) -> int:
        cfg = self._policy_cfg()
        if not (cfg.get('enabled') and cfg.get('server_offline')):
            return 0
        if not plugins.is_plugin_enabled('monitor'):
            return 0
        badge = await self._fetch_json(sess, f'{self._monitor_base()}/api/badge', timeout_s=2.5)
        if not isinstance(badge, dict) or not badge.get('ok'):
            return 0
        bad = bool(badge.get('bad'))
        ident = _alert_id(badge)
        instance = badge.get('kuma_instance')
        states = badge.get('kuma_status') or {}
        if self._kuma_alarm and self._kuma_alarm[0] != instance:
            # Disabling Kuma or switching endpoints does not resolve an incident.
            self._kuma_alarm = None
            self._monitor_bad = False
            self._monitor_last_txt = ''
        failed = set()
        if instance and states:
            cur_down = {k for k, v in states.items() if v == 0}
            if bad and badge.get('alert_kind') == 'kuma':
                failed = set(cur_down)
                if self._kuma_alarm:
                    # The count can stay the same while different services fail.
                    # Do not lose pending IDs when the notification is throttled.
                    pending = self._kuma_alarm[1]
                    if pending:
                        failed.update(k for k in pending if states.get(k) != 1)
                    # If churn exceeds one full dashboard, suppress the all-clear
                    # instead of keeping an unbounded set of deleted services.
                    if not pending or len(failed) > 128:
                        failed.clear()
                    self._kuma_alarm = (instance, failed)
            elif self._kuma_alarm and cur_down:
                # In 'both' mode a Nezha outage can take priority on the badge while
                # Kuma services remain down; preserve & extend active Kuma tracking.
                pending = self._kuma_alarm[1]
                if pending:
                    merged = set(cur_down) | {k for k in pending if states.get(k) != 1}
                    self._kuma_alarm = (instance, merged if len(merged) <= 128 else set())
        if bad:
            if not self._monitor_bad or (ident and ident != self._monitor_last_txt):
                dedup = f'mon_bad:{ident}'
                if not self._can_push(dedup, cooldown_s=900.0, urgent=True):
                    return 0
                has_inline_names = isinstance(badge.get('offline_names'), list)
                off_names: list[str] = [str(n) for n in badge['offline_names'] if n] if has_inline_names else []
                if not has_inline_names:
                    st_j = await self._fetch_json(sess, f'{self._monitor_base()}/api/state', timeout_s=2.0)
                    if isinstance(st_j, dict):
                        for srv in st_j.get('servers') or []:
                            if isinstance(srv, dict) and srv.get('alive') is False and srv.get('name'):
                                off_names.append(str(srv['name']))
                alert_kind = str(badge.get('alert_kind') or '').strip()
                if await self._push_periodic(_alert_text(badge, off_names), 'monitor_alert', [dedup]):
                    self._monitor_bad = True
                    self._monitor_last_txt = ident
                    if alert_kind == 'kuma' and instance:
                        self._kuma_alarm = (instance, failed)
                    elif not instance:
                        self._kuma_alarm = None
                    self._mark_sent(dedup, flush=False)
                    await self._save_sent_async()
                    return 1
            return 0
        if self._monitor_bad:
            nezha_fresh = badge.get('nezha_probe_fresh')
            if badge.get('probe_fresh') is False and not getattr(self, '_kuma_alarm', None) and nezha_fresh is not True:
                return 0      # the monitor has no fresh numbers itself, so this silence is not an all-clear
            if self._kuma_alarm:
                failed = self._kuma_alarm[1]
                if not failed:
                    # Churn suppressed all-clear; clear open alarm state silently so future outages still alert.
                    self._monitor_bad = False
                    self._monitor_last_txt = ''
                    self._kuma_alarm = None
                    return 0
                if not all(states.get(k) == 1 for k in failed):
                    return 0
            elif badge.get('alert_kind') == 'kuma' and not badge.get('probe_fresh') and nezha_fresh is not True:
                return 0
            dedup = 'mon_recover'
            if not self._can_push(dedup, cooldown_s=60.0, urgent=True):
                return 0
            recovery = '此前异常的 Kuma 服务已恢复。' if self._kuma_alarm else '服务器监控已恢复正常。'
            if await self._push_periodic(recovery, 'monitor_recover', [dedup]):
                self._monitor_bad = False
                self._monitor_last_txt = ''
                self._kuma_alarm = None
                self._mark_sent(dedup, flush=False)
                await self._save_sent_async()
                return 1
        return 0

    async def check_late_night_light(self, now_dt: datetime | None = None) -> int:
        cfg = self._policy_cfg()
        if not (cfg.get('enabled') and cfg.get('late_night_light')):
            self._light_hits = 0
            return 0
        now_dt = now_dt or _local_now()
        raw_h = cfg.get('late_night_hour')
        start_h = int(raw_h) if raw_h is not None and not isinstance(raw_h, bool) else 23
        raw_lux = cfg.get('late_night_lux')
        lux_thr = float(raw_lux) if raw_lux is not None and not isinstance(raw_lux, bool) else 1.5
        if lux_thr <= 0 or not math.isfinite(lux_thr):
            lux_thr = 1.5
        in_win = (start_h <= now_dt.hour < 4) if start_h <= 3 else (now_dt.hour >= start_h or now_dt.hour < 4)
        if not in_win:
            self._light_hits = 0
            return 0
        disp = getattr(self.client, 'display', None)
        if disp is None or not callable(getattr(disp, 'snapshot', None)):
            return 0
        snap = None
        with contextlib.suppress(Exception):
            snap = disp.snapshot()
        lux_raw = snap.get('lux') if isinstance(snap, dict) else None
        if isinstance(lux_raw, bool) or not isinstance(lux_raw, (int, float)) or not math.isfinite(float(lux_raw)):
            self._light_hits = 0
            return 0
        lux_val = float(lux_raw)
        if lux_val < lux_thr:
            self._light_hits = 0
            return 0
        self._light_hits += 1
        if self._light_hits < 2:
            return 0
        night_s = (now_dt - timedelta(hours=4)).date().isoformat()
        dedup = f'light:{night_s}'
        if not self._can_push(dedup, cooldown_s=43200.0):
            return 0
        lux_s = f'{lux_val:.1f}' if lux_val < 10.0 else str(int(round(lux_val)))
        msg = f'夜间忘关灯提醒：已过 {start_h:02d}:00，桌面环境光仍偏亮（约 {lux_s} lux），请确认是否忘记关灯。'
        if await self._push_periodic(msg, 'late_night_light', [dedup]):
            self._mark_sent(dedup, flush=False)
            await self._save_sent_async()
            return 1
        return 0

    async def run_once(self, sess: aiohttp.ClientSession | None = None) -> dict[str, int]:
        if sess is None:
            sess = await self._ensure_sess()
        counts = {'checkins': 0, 'monitor': 0, 'light': 0}
        for key, fn in (
            ('checkins', lambda: self.check_overdue_checkins(sess)),
            ('monitor', lambda: self.check_monitor_alert(sess)),
            ('light', lambda: self.check_late_night_light()),
        ):
            try:
                counts[key] = await fn()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.debug('muse proactive %s check error', key, exc_info=True)
        if self._open_alarm() != self._alarm_saved:
            await self._save_sent_async()
        return counts

    async def poll_once(self) -> None:
        self._sync_owner()
        cfg = self._policy_cfg()
        # A revoked automatic reminder must not reappear after reconnect or restart.
        await self._prune_late(cfg)
        if not plugins.is_plugin_enabled('muse') or not (cfg.get('enabled') or self._late):
            return
        probe = await asyncio.to_thread(muse_api.probe_muse, False)
        if probe.get('connected'):
            await self.flush_late()
            if cfg.get('enabled'):
                await self.run_once()

    async def run_loop(self) -> None:
        try:
            await asyncio.sleep(25.0)
            while True:
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    log.debug('muse proactive poll error', exc_info=True)
                await asyncio.sleep(self.poll_interval)
        finally:
            await self.aclose()

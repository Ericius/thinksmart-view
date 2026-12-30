"""One read-only change feed per active display. REST remains authoritative.

Only selected entity IDs are subscribed. No HA raw state, authentication token,
action or device details cross the wake-up channel.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import threading
import time

import thinksmart_ha_catalog as catalog

WAIT_SECONDS = 10
IDLE_SECONDS = 3


class Snapshots:
    """Coalesce overlapping reads without holding a mutex over network I/O."""

    def __init__(self):
        self.lock = threading.RLock()
        self.generation = 0
        self.inflight = {}
        self.dirty = set()
        self.counter = time.monotonic_ns()
        self._waiters = set()
        self._commands = {}

    @contextlib.contextmanager
    def command(self, eid, service):
        # Never queue a second tap behind a delayed service call. Stop remains
        # available during motion, and supersedes the earlier response.
        key = object()
        with self.lock:
            active = self._commands.get(eid)
            if active and (service not in ('stop_cover', 'stop_cover_tilt', 'stop', 'pause')
                           or active[1] == service):
                raise ValueError('该设备正在执行操作，请稍后再试')
            self._commands[eid] = (key, service)
        try:
            yield lambda: self._commands.get(eid, (None,))[0] is key
        finally:
            with self.lock:
                if self._commands.get(eid, (None,))[0] is key:
                    del self._commands[eid]

    @property
    def cursor(self):
        with self.lock:
            return str(self.counter)

    def changed(self, *, fence=False, ids=()):
        # Called both from the executor and from the home server event loop.
        with self.lock:
            if fence:
                self.generation += 1
            self.dirty.update(ids)
            self.counter += 1
            sleepers, self._waiters = self._waiters, set()
        for loop, event in sleepers:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(event.set)

    async def wait(self, cursor, timeout=WAIT_SECONDS):
        event = asyncio.Event()
        entry = (asyncio.get_running_loop(), event)
        with self.lock:
            if cursor != str(self.counter):
                return
            if len(self._waiters) >= 12:
                raise ValueError('too many observers')
            self._waiters.add(entry)
        try:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(event.wait(), timeout)
        finally:
            with self.lock:
                self._waiters.discard(entry)

    def cache_valid(self, signature):
        # Normal reads, including control validation, don't queue behind an
        # unrelated manual refresh if no change has been reported.
        job = self.inflight.get((signature, self.generation))
        return not self.dirty and not (job and job[1])

    def begin(self, signature):
        """Caller holds lock. All callers for this generation share a single result."""
        key = (signature, self.generation)
        if key in self.inflight:
            return self.inflight[key][0], None
        task = concurrent.futures.Future()
        dirty, self.dirty = self.dirty, set()
        self.inflight[key] = (task, dirty)
        return task, (key, dirty)

    def resolve(self, task, ticket, fetch):
        if ticket is None:
            return task.result(timeout=30)
        key, dirty = ticket
        try:
            result = fetch(key[1], dirty)
            task.set_result(result)
            return result
        except BaseException as exc:
            with self.lock:
                self.dirty.update(dirty)
            task.set_exception(exc)
            raise
        finally:
            with self.lock:
                self.inflight.pop(key, None)


class CachedStates:
    """Share one cache across REST, foreground hints and verified service replies."""

    def __init__(self, config, project, ttl):
        self._config, self._project, self._ttl = config, project, ttl
        self.snapshots = Snapshots()
        self._lock = self.snapshots.lock
        self._cache_at = 0.0
        self._cache_cfg_sig: tuple | None = None
        self._cached_entities: list[dict] = []
        self._last_connected = False
        self._last_error = ''
        self._last_updated = 0

    def invalidate(self) -> None:
        with self._lock:
            self._cache_at = 0.0
            self.snapshots.dirty.clear()
            self.snapshots.changed(fence=True)

    def verify_confirmation(self, cfg, eid, expected):
        """An alert on a web browser can block UI refresh while HA keeps changing."""
        if not isinstance(expected, list) or len(expected) != 7:
            raise ValueError('确认信息无效，请重新操作')
        row = self._fetch_one(cfg['url'], cfg['token'], eid, cfg['aliases'])
        if row and not row['unavailable'] and row['controllable']:
            a = row['attributes']
            if expected == [row['state'], row['friendly_name'], a.get('device_class'),
                            a.get('current_position'), a.get('current_tilt_position'),
                            a.get('member_count'), a.get('unit_of_measurement')]:
                return
        self.notice({eid}, None, None)
        raise ValueError('设备状态已变化，请刷新后重新确认')

    def notice(self, ids, baseline, cfg):
        """Never trust a socket delta for a command. Only mark selected states for a REST recheck."""
        with self._lock:
            # A new subscription can be the first sign that the network came
            # back. Even unchanged values need one authoritative REST check.
            if baseline is not None and (not self._last_connected or not self._cached_entities):
                self.snapshots.changed(ids=cfg['entities'])
                return
            if not self._cache_cfg_sig or not self._cached_entities:
                return
            selected = set(self._cache_cfg_sig[2])
            if baseline is not None:
                if self._cache_cfg_sig[:3] != (cfg['url'], cfg['token'], tuple(cfg['entities'])):
                    return
                # Reconcile the gap between the first GET and the subscription.
                ids = set()
                for old in self._cached_entities:
                    eid = old['entity_id']
                    raw = baseline.get(eid)
                    if not isinstance(raw, dict) or 's' not in raw:
                        if not old.get('missing'):
                            ids.add(eid)
                        continue
                    row = self._project({'entity_id': eid, 'state': raw['s'],
                                          'attributes': raw.get('a')}, cfg['aliases'])
                    attrs = dict(old['attributes'])
                    if 'temperature_unit' not in row['attributes']:
                        attrs.pop('temperature_unit', None)
                    if old.get('missing') or row['state'] != old['state'] or attrs != row['attributes']:
                        ids.add(eid)
            changed = ids & selected
            if changed:
                self.snapshots.changed(ids=changed)

    def clear_status(self, *, configured):
        with self._lock:
            self.invalidate()
            self._cached_entities = []
            self._cache_cfg_sig = None
            self._last_connected = False
            self._last_error = ''
            self._last_updated = 0
        return {'configured': configured, 'connected': configured, 'stale': False,
                'error': '', 'updated_at': int(time.time()) if configured else 0, 'entities': []}

    def get_cached_status(self, cfg: dict | None = None, *, _completed=False) -> dict:
        """Instant non-blocking status snapshot from memory (used by admin settings GET/POST)."""
        cur = cfg if isinstance(cfg, dict) else self._config()
        url, token, entities, aliases = cur['url'], cur['token'], cur['entities'], cur['aliases']
        if not url or not token or not entities:
            return {'connected': False, 'stale': False, 'error': '', 'updated_at': 0, 'entities': []}
        sig = (url, token, tuple(entities), tuple(sorted(aliases.items())))
        with self._lock:
            if self._cache_cfg_sig == sig and self._cached_entities:
                return {
                    'connected': self._last_connected,
                    'stale': not self._last_connected or (not _completed and not self.snapshots.cache_valid(sig))
                             or time.monotonic() - self._cache_at >= self._ttl,
                    'error': self._last_error,
                    'updated_at': self._last_updated,
                    'entities': [dict(e) for e in self._cached_entities],
                }
            if self._cached_entities and self._cache_cfg_sig and self._cache_cfg_sig[:2] == (url, token):
                by_id = {e['entity_id']: dict(e) for e in self._cached_entities}
                reordered = []
                for eid in entities:
                    if eid in by_id:
                        ent = by_id[eid]
                        ent['name'] = (aliases.get(eid) or ent.get('friendly_name') or eid)[:32]
                        if ent.get('device'):
                            ent['device'] = {**ent['device'], 'alias': aliases.get(eid) or ''}
                        reordered.append(ent)
                if reordered:
                    return {
                        'connected': self._last_connected,
                        'stale': True,
                        'error': self._last_error,
                        'updated_at': self._last_updated,
                        'entities': reordered,
                    }
        return {'connected': False, 'stale': False, 'error': '', 'updated_at': 0, 'entities': []}

    def _patch_cached_entity(self, cfg: dict, new_ent: dict, *, short_ttl: bool = False,
                             observation: bool = False) -> dict | None:
        sig = (cfg['url'], cfg['token'], tuple(cfg['entities']), tuple(sorted(cfg['aliases'].items())))
        ts_now = int(time.time())
        with self._lock:
            if self._cache_cfg_sig != sig or not self._cached_entities:
                return None
            prev = next((e for e in self._cached_entities if e['entity_id'] == new_ent['entity_id']), None)
            if not prev or prev.get('missing') or not self._last_connected:
                return None
            if 'temperature_unit' in prev.get('attributes', {}) and 'temperature_unit' not in new_ent.get('attributes', {}):
                unit = prev['attributes']['temperature_unit']
                new_ent['attributes']['temperature_unit'] = unit
                new_ent['extra'] = new_ent.get('extra', '').replace('°C', unit)
            if 'device' in prev:
                new_ent['device'] = prev['device']
            updated_list = [new_ent if e.get('entity_id') == new_ent['entity_id'] else e for e in self._cached_entities]
            self._cached_entities = updated_list
            if short_ttl:
                self._cache_at = min(self._cache_at, time.monotonic() - (self._ttl - 2.0))
            if not observation:
                self.snapshots.changed(fence=True)
            self._last_connected = True
            self._last_error = ''
            self._last_updated = ts_now
            return {
                'configured': True,
                'connected': True,
                'stale': False,
                'error': '',
                'updated_at': ts_now,
                'entities': [dict(e) for e in updated_list],
            }


def event_ids(event, selected):
    """A compact subscribe_entities event carries additions, changes and removals."""
    if not isinstance(event, dict):
        return set()
    result = set()
    for k in ('a', 'c', 'r'):
        batch = event.get(k)
        if isinstance(batch, (dict, list)):
            for eid in batch:
                if isinstance(eid, str) and eid in selected:
                    result.add(eid)
    return result


async def subscribe(cfg, resolve, current, receive):
    """Use the registry's pinned resolver/TLS host and disallow proxy or redirects."""
    import aiohttp
    url = cfg['url']
    selected = frozenset(cfg['entities'])
    if not selected or not url or not cfg['token']:
        return
    target = await asyncio.wait_for(asyncio.to_thread(resolve, url), 6)
    if not target or not current():
        return
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(catalog._no_redirect)
    conn = aiohttp.TCPConnector(resolver=catalog._Pinned(target), use_dns_cache=False)
    async with aiohttp.ClientSession(connector=conn, trust_env=False,
                                     timeout=aiohttp.ClientTimeout(total=8, sock_connect=3),
                                     cookie_jar=aiohttp.DummyCookieJar(), trace_configs=[trace]) as session:
        async with session.ws_connect(url + '/api/websocket', max_msg_size=4 * 1024 * 1024,
                                      heartbeat=20, compress=0) as ws:
            async def read():
                return await asyncio.wait_for(ws.receive_json(), 6)
            if (await read()).get('type') != 'auth_required' or not current():
                return
            await ws.send_json({'type': 'auth', 'access_token': cfg['token']})
            if (await read()).get('type') != 'auth_ok' or not current():
                return
            await ws.send_json({'id': 1, 'type': 'subscribe_entities', 'entity_ids': list(cfg['entities'])})
            reply = await read()
            if reply.get('id') != 1 or reply.get('type') != 'result' or reply.get('success') is not True:
                return
            initial = True
            while current():
                msg = await read() if initial else await ws.receive_json()
                if msg.get('id') != 1 or msg.get('type') != 'event':
                    continue
                event = msg.get('event')
                if not isinstance(event, dict) or not current():
                    return
                ids = event_ids(event, selected)
                if initial or ids:
                    receive(ids, event.get('a') if initial else None)
                initial = False


class ForegroundFeed:
    """Serve both clients with one HA subscription. No worker waits on an HTTP viewer."""

    def __init__(self, snapshots, revision, read_cfg, resolve, changed):
        self.states = snapshots
        self._revision = revision
        self._read_cfg = read_cfg
        self._resolve = resolve
        self._changed = changed
        self._task = self._timer = None
        self._scope = ''
        self._pending = set()
        self._until = 0.0
        self._closed = False
        self._viewers = 0
        self._idle = None
        self._online = False
        self._proven = None

    def _current(self, scope):
        return not self._closed and self._scope == scope and self._revision() == scope

    def _flush(self):
        self._timer = None
        ids, self._pending = self._pending, set()
        if ids and self._current(self._scope):
            self._changed(ids, None, None)

    async def _listen(self, scope):
        was_online = False
        try:
            cfg = await asyncio.to_thread(self._read_cfg)
            if not self._current(scope):
                return

            def receive(ids, baseline):
                nonlocal was_online
                if not self._current(scope):
                    return
                was_online = self._online = True
                self._proven = scope
                if isinstance(baseline, dict):
                    self._changed(ids, baseline, cfg)
                elif ids:
                    self._pending.update(ids)
                    if self._timer is None:
                        self._timer = asyncio.get_running_loop().call_later(0.16, self._flush)

            await subscribe(cfg, self._resolve, lambda: self._current(scope), receive)
        except Exception:
            # Older HA, a reverse proxy without WS, and authentication/transport
            # errors keep the REST path. Never log endpoint details or auth data.
            pass
        finally:
            if asyncio.current_task() is self._task:
                self._online = False
                self._until = time.monotonic() + (4 if was_online else 60)
                if was_online and self._current(scope):
                    self._changed(set(cfg['entities']), None, None)

    def _connect(self):
        if (self._task is None or self._task.done()) and time.monotonic() >= self._until:
            self._task = asyncio.create_task(self._listen(self._scope))

    def answered(self):
        """Home Assistant is back: a server that had a live feed need not wait out the long pause."""
        if self._scope and self._proven == self._scope and self._until - time.monotonic() > 4:
            self._until = 0
            if self._viewers and not self._closed:
                self._connect()

    def _stop(self):
        if self._idle:
            self._idle.cancel()
            self._idle = None
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._pending.clear()
        self._online = False
        previous, self._task = self._task, None
        if previous and not previous.done():
            previous.cancel()
        return previous

    def reset(self):
        self._stop()
        self._scope = ''
        self._until = 0
        self.states.changed(fence=True)

    async def close(self):
        self._closed = True
        task = self._stop()
        self.states.changed()
        if task:
            await asyncio.gather(task, return_exceptions=True)

    async def watch(self, request):
        from aiohttp import web
        cursor = request.query.get('watch', '')
        if not 1 <= len(cursor) <= 24 or not cursor.isascii() or not cursor.isdecimal():
            raise web.HTTPBadRequest()
        scope = self._revision()
        if self._closed or not scope:
            self._stop()
            return {'ok': True, 'changed': True, 'watch': '', 'listening': False}
        if scope != self._scope:
            self._stop()
            self._scope, self._until = scope, 0
        if self._idle:
            self._idle.cancel()
            self._idle = None
        self._connect()
        self._viewers += 1
        try:
            try:
                await self.states.wait(cursor)
            except ValueError:
                raise web.HTTPTooManyRequests() from None
            valid = self._current(scope)
            if not valid and scope == self._scope:
                self._stop()
            latest = self.states.cursor
            return {'ok': True, 'changed': cursor != latest or not valid,
                    'watch': latest if valid else '', 'listening': valid and self._online}
        finally:
            self._viewers -= 1
            if not self._viewers and not self._closed:
                self._idle = asyncio.get_running_loop().call_later(IDLE_SECONDS, self._stop)

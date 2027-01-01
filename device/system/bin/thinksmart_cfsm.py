"""Read-only CF-Server-Monitor client. No admin calls, raw server export or disk cache."""
from __future__ import annotations

import asyncio
from collections import deque
from contextlib import suppress
from datetime import datetime
import hashlib
import ipaddress
import json
import math
import re
import time

import aiohttp
from yarl import URL

MAX_BYTES = 2 * 1024 * 1024
MAX_NODES = 500
OFFLINE = 300
RECHECK = 60
POLL = 20
RETRY = 2
MAX_RETRY = 60
UNSUPPORTED = 120
IDLE = 600
LIVE = 18
ID = re.compile(r'[A-Za-z0-9_.:-]{1,64}')
LINES = (('cu', '联通'), ('ct', '电信'), ('cm', '移动'))
SIZES = {'ram_total': 'mem_total', 'ram_used': 'mem_used', 'disk_total': 'disk_total',
         'disk_used': 'disk_used', 'swap_total': 'swap_total', 'swap_used': 'swap_used'}
COUNTS = {'net_in_speed': 'net_in_speed', 'net_out_speed': 'net_out_speed',
          'net_rx': 'net_in_transfer', 'net_tx': 'net_out_transfer', 'processes': 'process_count',
          'tcp_conn': 'tcp_conn_count', 'udp_conn': 'udp_conn_count', 'cpu_cores': 'cpu_cores'}
FIELDS = frozenset((*SIZES, *COUNTS, 'cpu', 'region', 'os', 'arch', 'cpu_info', 'boot_time', 'load_avg', 'ip_v6',
                   'net_rx_monthly', 'net_tx_monthly', *(k + c for c, _ in LINES for k in ('ping_', 'loss_'))))
META = ('name', 'price', 'currency', 'expire_date', 'auto_renewal', 'billing_cycle',
        'traffic_limit', 'traffic_calc_type', 'reset_day')
AUTH_ERROR = 'CF 面板拒绝访问，请核对 App 访问口令或站点访问策略'
FORMAT_ERROR = '未识别到 CF 服务器列表，请核对面板地址与版本'


class CFError(ValueError):
    pass


def _check_ip(ip):
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    if not ip.is_global or ip.is_multicast:
        raise CFError('CF 面板需要可公开访问的 HTTPS 地址')


class _Resolver(aiohttp.resolver.ThreadedResolver):
    def __init__(self, proxy):
        super().__init__()
        self.proxy_host = URL(proxy).raw_host if proxy else None

    async def resolve(self, host, *args, **kwargs):
        records = await super().resolve(host, *args, **kwargs)
        if host != self.proxy_host:
            for row in records:
                _check_ip(ipaddress.ip_address(row['host']))
        return records


def _url(value, proxy=False):
    error = '请填写 HTTP 代理地址和端口' if proxy else '请填写 CF 面板的 HTTPS 地址，不含参数或接口路径'
    if not isinstance(value, str) or not 1 <= len(value) <= 512 or re.search(r'[\s\\?#%@\x00-\x1f]', value):
        raise CFError(error)
    try:
        addr = URL(value)
        host = addr.raw_host or ''
        if (addr.scheme != ('http' if proxy else 'https') or addr.user is not None or not addr.port
                or addr.path != '/' or not re.fullmatch('[a-zA-Z0-9.:-]+', host) or host.endswith('.')):
            raise CFError(error)
        if proxy and addr.explicit_port is None:
            raise CFError(error)
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            if ('.' not in host or host.endswith(('.localhost', '.local', '.internal'))
                    or not re.fullmatch(r'[\w.-]+\.[a-zA-Z][\w-]*', host, re.ASCII)):
                raise CFError(error)
        else:
            if proxy:
                if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
                    raise CFError(error)
            else:
                _check_ip(ip)
        return str(addr.origin()).rstrip('/')
    except CFError:
        raise
    except (ValueError, UnicodeError):
        raise CFError(error) from None


def configure(data, old=None):
    if not isinstance(data, dict):
        raise CFError('CF 面板配置无效')
    url = _url(data.get('url'))
    proxy = _url(data['proxy'], True) if data.get('proxy') else ''
    if proxy and URL(url).raw_host == URL(proxy).raw_host:
        raise CFError('代理地址不能指向面板自身')
    key = data.get('app_password', '')
    if not key and not data.get('clear') and isinstance(old, dict) and old.get('url') == url:
        key = old.get('app_password', '')
    if not isinstance(key, str) or (key and not re.fullmatch(r'[!-~]{16,32}', key)):
        raise CFError('请填 16–32 位 App 访问口令，公开面板可留空')
    return dict(url=url, proxy=proxy, app_password=key)


def from_form(data, cfg):
    return configure(dict(url=data.get('cf_url'), proxy=data.get('cf_proxy', ''),
                          app_password=data.get('cf_password', ''), clear=data.get('cf_clear') is True),
                     cfg.get('cf_monitor'))


def _session():
    async def reject_redirect(*_):
        raise CFError('请直接填写跳转后的 CF 面板地址')
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(reject_redirect)
    return trace


def session(cfg):
    return aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=2, resolver=_Resolver(cfg['proxy'])),
                                 timeout=aiohttp.ClientTimeout(total=8, sock_connect=4),
                                 trust_env=False, cookie_jar=aiohttp.DummyCookieJar(),
                                 trace_configs=[_session()])


def _options(cfg):
    headers = {'Accept': 'application/json'}
    if cfg['app_password']:
        headers['X-App-Password'] = cfg['app_password']
    return dict(headers=headers, proxy=cfg['proxy'] or None)


async def read_panel(client, cfg):
    try:
        async with client.get(cfg['url']+'/api/servers', allow_redirects=False, **_options(cfg)) as resp:
            if resp.status in (401, 403):
                raise CFError(AUTH_ERROR)
            if resp.status != 200:
                raise CFError(f'CF 面板返回 HTTP {resp.status}，请核对地址')
            buf = bytearray()
            async for block in resp.content.iter_chunked(32768):
                if len(buf) + len(block) > MAX_BYTES:
                    raise CFError('CF 服务器列表过大，请减少公开节点或采样数量')
                buf.extend(block)
            return await asyncio.to_thread(json.loads, buf)
    except CFError:
        raise
    except (ValueError, RecursionError):
        raise CFError(FORMAT_ERROR) from None
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError):
        raise CFError('暂时无法连接 CF 面板，请检查网络、证书和代理') from None


def _num(v, default=0, limit=1e19):
    if isinstance(v, bool):
        return default
    try:
        n = float(v)
        return n if 0 <= n <= limit else default
    except (TypeError, ValueError, OverflowError):
        return default


def _text(value, length=48):
    return ' '.join(value.split())[:length].encode('utf-8', 'replace').decode() if isinstance(value, str) else ''


def _time(ms):
    n = _num(ms, 0, 4102444800000)
    return n / 1000 if n >= 1e12 else 0


def _clean(data, keys):
    return {k: v for k in keys if k in data and (isinstance(v := data[k], (int, float, str)) or v is None)
            and (not isinstance(v, str) or len(v) <= 512)}


def _visible(row):
    return row.get('is_hidden', '0') in (False, 0, '0', 'false')


def _enabled(d, key):
    return d.get(key, True) in ('true', True, '1')


def _traffic(row, sid):
    rx, tx = (_num(row.get(k), None) for k in ('net_rx_monthly', 'net_tx_monthly'))
    if rx is None or tx is None:
        return None
    calc = row.get('traffic_calc_type', 'total')
    used = {'total': rx+tx, 'max': max(rx, tx), 'in': rx, 'out': tx,
            'rx': rx, 'tx': tx, 'upload': tx, 'download': rx}.get(calc)
    m = re.fullmatch(r'(\d+(?:\.\d+)?)\s*(G|T|P)B', _text(row.get('traffic_limit')).upper())
    if not m or used is None:
        return None
    limit = float(m[1]) * 1024 ** ('GTP'.index(m[2])+3)
    if not 0 < limit <= 1e19:
        return None
    return dict(server_id=sid, source='cf', available=True, complete=True,
                reset_day=int(_num(row.get('reset_day'), 1, 31)),
                used_bytes=used, limit_bytes=limit, remaining_bytes=max(0, limit-used))


def _node(row, sid, now, flags):
    last = row['seen']
    alive = -10 <= now-last < OFFLINE if last and last <= now + 10 else None
    result = dict(id=sid, name=_text(row.get('name')) or '未命名节点', alive=alive, last_active=last,
                  cpu=_num(row.get('cpu'), 0, 100), platform=_text(row.get('os'), 24),
                  arch=_text(row.get('arch'), 16), cpu_model=_text(row.get('cpu_info'), 80))
    if row.get('ip_v6') in (0, 1, '0', '1'):
        result['ipv6'] = row['ip_v6'] in (True, '1')
    country = _text(row.get('region'))
    if re.fullmatch('[a-zA-Z]{2}', country):
        result['country'] = country.lower()
    for k, attr in SIZES.items():
        result[attr] = int(_num(row.get(k), 0, 1e12)*1048576)
    for k, attr in COUNTS.items():
        result[attr] = int(_num(row.get(k)))
    for minute, value in zip((1, 5, 15), _text(row.get('load_avg')).split()):
        result['load_'+str(minute)] = _num(value)
    boot = _time(row.get('boot_time'))
    if boot and last >= boot:
        result['uptime'] = int(last-boot)
    if _enabled(flags, 'show_expire'):
        with suppress(ValueError, OverflowError):
            expiry = datetime.fromisoformat(_text(row.get('expire_date')))
            result['expires'] = expiry.isoformat()
            result['auto_renewal'] = row.get('auto_renewal') in (True, '1', 'true')
    if _enabled(flags, 'show_price') and _num(row.get('price'), 0, 1e8):
        symbol = _text(row.get('currency'), 8)
        result['price'] = symbol + str(row['price'])[:14]
        result['cycle'] = _text(row.get('billing_cycle'), 20)
    return result


def _probe(row, suffix):
    ping = row.get('ping_'+suffix, False)
    if ping is False:
        return None
    ms = _num(ping, None, 600000)
    if ping is not None and ms is None:
        return None
    loss = _num(row.get('loss_'+suffix), None, 100)
    status = 'bad' if ms is None or (loss or 0) >= 10 else 'warn' if (loss or 0) >= 2 else 'ok'
    return dict(ms=ms, loss=loss, status=status, stale=False)


class Board:
    """Keep only visible IDs and compact values. A push can never add a node."""
    def __init__(self, origin):
        self.origin = origin
        self.rows = {}
        self.flags = {}
        self.speed = {}
        self.down = {}
        self.events = deque(maxlen=32)
        self.rev = 0

    def replace(self, doc):
        servers = doc.get('servers') if isinstance(doc, dict) else None
        if not isinstance(servers, list) or len(servers) > MAX_NODES:
            raise CFError(FORMAT_ERROR if not isinstance(servers, list) else 'CF 面板最多支持 500 个节点')
        incoming = {}
        for raw in servers:
            if not isinstance(raw, dict):
                raise CFError(FORMAT_ERROR)
            if not _visible(raw):
                continue
            uid = raw.get('id')
            if not isinstance(uid, str) or not ID.fullmatch(uid) or uid in incoming:
                raise CFError(FORMAT_ERROR)
            # 'timestamp' is the configuration creation date, never a heartbeat.
            seen = _time(raw.get('last_updated'))
            row = _clean(raw, META)
            prior = self.rows.get(uid)
            if prior and prior['seen'] > seen and prior['seen'] <= time.time()+10:
                row.update(_clean(prior, FIELDS))
                seen = prior['seen']
            else:
                row.update(_clean(raw, FIELDS))
            row['seen'] = seen
            incoming[uid] = row
        flags = doc.get('sysConfig')
        self.flags = _clean(flags, ('show_tf', 'show_expire', 'show_price', 'show_three_net_details')) if isinstance(flags, dict) else {}
        self.speed = {k: v for k, v in self.speed.items() if k in incoming}
        self.down = {k: v for k, v in self.down.items() if k in incoming}
        if incoming.keys() != self.rows.keys():
            self.events.clear()
        self.rows = incoming
        self.rev += 1
        self.push(doc.get('latestReportUpdates'), replay=True)
        # HTTP-only sites may not send any replay samples. Don't invent rates
        # by repeating a value every time the screen polls its local cache.
        for uid, row in self.rows.items():
            if 0 < row['seen'] <= time.time()+10:
                self._rate(uid, row['seen'], row, rest=True)

    def _rate(self, uid, stamp, data, rest=False):
        if 'net_in_speed' not in data or 'net_out_speed' not in data:
            return
        history = self.speed.setdefault(uid, deque(maxlen=60))
        if history and (stamp <= history[-1][0] or (rest and stamp-history[-1][0] < 1)):
            return
        while history and stamp-history[0][0] > 120:
            history.popleft()
        history.append((stamp, [int(_num(data[k])) for k in ('net_out_speed', 'net_in_speed')]))

    def push(self, updates, replay=False):
        if not isinstance(updates, list):
            return
        for update in updates[:MAX_NODES]:
            if not isinstance(update, dict) or not isinstance(update.get('serverId'), str):
                continue
            uid = update['serverId']
            row, samples = self.rows.get(uid), update.get('samples')
            if not row or not isinstance(samples, list):
                continue
            # The REST aggregate normally includes the last sample already. Keep
            # earlier rates for the sparkline without rolling back current data.
            for sample in samples[-300:]:
                if not isinstance(sample, dict) or not isinstance(sample.get('data'), dict):
                    continue
                stamp = _time(sample.get('ts'))
                if not stamp or stamp > time.time()+10:
                    continue
                data = sample['data']
                if not _visible(data) and stamp >= row['seen']:
                    del self.rows[uid]
                    self.speed.pop(uid, None)
                    self.down.pop(uid, None)
                    self.events.clear()
                    self.rev += 1
                    break
                if stamp > row['seen'] or row['seen'] > time.time()+10:
                    fields = _clean(data, FIELDS)
                    if not fields:
                        continue
                    row.update(fields)
                    row['seen'] = stamp
                    self.rev += 1
                elif not replay or not _visible(data):
                    continue
                self._rate(uid, stamp, data)

    def snapshot(self, connected, age, received, error=''):
        # An idle cache cannot by itself prove an outage.
        now = received or time.time()
        nodes, isp, rules, speeds, off = [], {}, {}, {}, {}
        ids = set()
        for uid, row in self.rows.items():
            sid = int.from_bytes(hashlib.blake2s((self.origin+'\0'+uid).encode(), digest_size=6).digest(), 'big') or 1
            while sid in ids:
                sid += 1
            ids.add(sid)
            key = str(sid)
            node = _node(row, sid, now, self.flags)
            nodes.append(node)
            if node['alive'] is False:
                off[key] = node['last_active']+OFFLINE
            if connected and node['alive'] is not None:
                was = self.down.get(uid)
                down = off.get(key, 0)
                self.down[uid] = down
                if down and not was:
                    self.events.appendleft(dict(id=sid, name=node['name'], type='offline', at=down))
                elif was and not down:
                    self.events.appendleft(dict(id=sid, name=node['name'], type='recovered', at=now,
                                                offline_at=was, duration_s=max(1, round(now-was)), approx=True))
            if self.speed.get(uid) and node['alive']:
                speeds[key] = [v for stamp, v in self.speed[uid] if now-stamp <= 120]
            if _enabled(self.flags, 'show_tf'):
                quota = _traffic(row, sid)
                if quota:
                    rules[key] = quota
                    node['traffic_limit'] = _text(row['traffic_limit'], 16)
                for name, field in [('month_in', 'net_rx_monthly'), ('month_out', 'net_tx_monthly')]:
                    value = _num(row.get(field), None)
                    if value is not None:
                        node[name] = int(value)
            if _enabled(self.flags, 'show_three_net_details') and node['alive']:
                probes = {n: p for k, n in LINES if (p := _probe(row, k))}
                if probes:
                    isp[key] = probes
        main = nodes[0]['id'] if nodes else None
        return dict(servers=nodes, server_provider='cf', connected=connected, nezha_configured=True,
                    age=age, received_at=received, upstream_error=error, upstream_reason=error,
                    main_id=main, traffic=None, traffic_cached=None, quota_configured=False, extra_traffic=rules,
                    carriers=[], speed_hist=speeds, isp_map=isp, unicom_map={k: p['联通'] for k, p in isp.items() if '联通' in p},
                    offline_since=off, local_links=[], events=list(self.events), panel_gap=None)



async def test_panel(cfg):
    board = Board(cfg['url'])
    async with session(cfg) as client:
        board.replace(await read_panel(client, cfg))
    return len(board.rows)


class Feed:
    """One bounded reader per panel. REST determines visibility; WS supplies fresh sample deltas."""
    def __init__(self, raw):
        self.raw = raw
        self.board = Board('')
        self.task = None
        self.error = ''
        self.cfg = None
        self.ready = asyncio.Event()
        self.wake = asyncio.Event()
        self.received = self.updated = None
        self.until = self._last_push = 0.
        self.streaming = False
        self.id = str(time.monotonic_ns())
        self.memo = self.memo_key = None
        try:
            self.cfg = configure(raw)
            self.board.origin = self.cfg['url']
        except CFError as exc:
            self.error = str(exc)
            self.ready.set()

    def mark(self):
        self.received, self.updated = time.time(), time.monotonic()
        self.error = ''
        self.ready.set()

    def age(self):
        return None if self.updated is None else max(0., time.monotonic()-self.updated)

    def active(self):
        return time.monotonic() < self.until

    def snapshot(self):
        age = self.age()
        fresh = age is not None and age <= (RECHECK+15 if self.active() else IDLE+15) and not self.error
        key = (self.board.rev, self.received, fresh, self.error, self.streaming)
        if key != self.memo_key:
            snap = self.board.snapshot(fresh, age, self.received, self.error)
            snap.update(cf_feed=self.id, cf_live=self.streaming, cf_rev=self.board.rev)
            self.memo, self.memo_key = snap, key
        return dict(self.memo, age=round(age, 1) if age is not None else None)

    async def view(self, timeout, lease):
        first = not self.active()
        self.until = max(self.until, time.monotonic() + (LIVE if lease is None else min(LIVE, lease)))
        if first:
            if self.cfg and (self.age() is None or self.age() >= POLL):
                self.ready.clear()
            self.wake.set()
        if not self.ready.is_set() and self.task and timeout > 0:
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.ready.wait(), timeout)

    def health(self):
        age = self.age()
        return dict(server_provider='cf', configured=bool(self.cfg), connected=self.snapshot()['connected'],
                    servers=len(self.board.rows), viewer=self.active(), age=None if age is None else round(age),
                    error=self.error, reason=self.error, cf_live=self.streaming)

    def badge(self, out, kuma):
        snap = self.snapshot()
        nodes = snap['servers']
        healthy = snap['connected'] and bool(nodes)
        if healthy:
            for kind, label, bad, targets in (
                ('offline', '离线', True, [s for s in nodes if s['alive'] is False]),
                ('disk', '磁盘', True, [s for s in nodes if s['alive'] and s['disk_total'] and s['disk_used'] >= .95*s['disk_total']]),
                ('mem', '内存', False, [s for s in nodes if s['alive'] and s['mem_total'] and s['mem_used'] >= .95*s['mem_total']]),
            ):
                if targets:
                    names = [r['name'][:32] for r in targets[:5]]
                    if not bad and kuma and kuma['bad']:
                        break
                    return out(f'{len(targets)}{label}', not bad, bad, names=names, alert_kind=kind,
                               offline_names=names if kind == 'offline' else [], probe_fresh=True)
            if not (kuma and kuma['bad']):
                expiring = []
                for node in nodes:
                    if node.get('expires') and not node.get('auto_renewal'):
                        with suppress(ValueError, OverflowError, OSError):
                            expire = datetime.fromisoformat(node['expires']).timestamp()
                            expiring.append((math.ceil((expire-time.time())/86400) if expire>=time.time() else -1, node['name']))
                if expiring and min(expiring)[0] <= 14:
                    days = min(expiring)[0]
                    return out('已到期' if days < 0 else f'{days}天', days>3, days<=3, alert_kind='expiry',
                               names=[n for d,n in expiring if d == days][:5], probe_fresh=True)
        if kuma and kuma['text']:
            return dict(kuma, nezha_probe_fresh=bool(healthy))
        if self.error or (self.updated and not healthy):
            return out('待更新', True, False, alert_kind='panel')
        return out('', False, False, probe_fresh=healthy and all(s['alive'] is True for s in nodes))

    async def _listen(self, client, reload_config):
        cfg = self.cfg
        url = 'wss://' + cfg['url'][8:] + '/api/ws?subscribe=all'
        async with client.ws_connect(url, heartbeat=20, max_msg_size=MAX_BYTES,
                                     timeout=aiohttp.ClientWSTimeout(ws_close=1) if hasattr(aiohttp, 'ClientWSTimeout') else 1.0,
                                     **_options(cfg)) as socket:
            ids = None
            try:
                while self.active() and self.board.rows:
                    reload_config()
                    if self.board.rows.keys() != ids:
                        ids = frozenset(self.board.rows)
                        await socket.send_json(dict(type='subscribe', scope='all', ids=list(self.board.rows)))
                        subscribed, confirmed = time.monotonic(), False
                    try:
                        msg = await socket.receive(timeout=2)
                    except asyncio.TimeoutError:
                        msg = None
                    if msg is not None:
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            return False
                        data = json.loads(msg.data)
                        if not isinstance(data, dict):
                            return False
                        if data.get('type') == 'subscribed':
                            if data.get('count') != len(ids):
                                return False
                            confirmed = True
                        elif data.get('type') == 'batchUpdate':
                            rev = self.board.rev
                            self.board.push(data.get('updates'))
                            if self.board.rev != rev:
                                self.mark()
                                confirmed = True
                                self._last_push = self.updated
                                if not self.streaming:
                                    self.streaming = True
                                    self.wake.set()
                    # A successful handshake by itself is not evidence of live metrics.
                    if not confirmed and time.monotonic() - subscribed >= POLL:
                        return False
                    if self.streaming and time.monotonic() - self._last_push >= POLL:
                        self.streaming = False
                        self.wake.set()
                return True
            finally:
                self.streaming = False

    def _interval(self):
        if self.active():
            return RECHECK if self.streaming else POLL
        return RECHECK if any(self.board.down.values()) else IDLE

    async def run(self, reload_config):
        if not self.cfg:
            return
        failures = misses = 0
        retry = started = 0.
        last_http = float('-inf')
        reader = None
        async with session(self.cfg) as client:
            try:
                while True:
                    self.wake.clear()
                    reload_config()
                    now = time.monotonic()
                    if reader and reader.done():
                        try:
                            idle = reader.result()
                        except aiohttp.WSServerHandshakeError as exc:
                            # A site without WS support can still serve valid REST data.
                            idle = exc.status in (400, 401, 403, 404, 405, 426, 501) or (
                                exc.status == 503 and (not self._last_push or misses >= 2))
                            if idle:
                                retry = now + UNSUPPORTED
                        except (aiohttp.ClientError, OSError, ValueError, RecursionError, asyncio.TimeoutError):
                            idle = False
                        reader = None
                        if not idle:
                            if self._last_push >= started and now - started >= POLL:
                                misses = 0
                            retry = now + min(MAX_RETRY, RETRY * 2**misses)
                            misses = min(5, misses + 1)

                    # The WS reader stays alive while REST verifies the visible list.
                    # It may receive newer samples before that HTTP response arrives.
                    def deadline():
                        if failures:
                            return last_http + (min(60, 3*2**failures) if self.active() else 120)
                        return last_http + self._interval()

                    if now >= deadline():
                        try:
                            self.board.replace(await read_panel(client, self.cfg))
                            self.mark()
                            failures = 0
                        except CFError as exc:
                            self.error = str(exc)
                            failures = min(failures+1, 5)
                            if self.error == AUTH_ERROR:
                                self.board = Board(self.cfg['url'])
                                self.updated = self.received = None
                                self._last_push = 0.
                                self.memo = self.memo_key = None
                            self.ready.set()
                        last_http = time.monotonic()

                    if reader and (failures or not self.active() or not self.board.rows):
                        reader.cancel()
                        await asyncio.gather(reader, return_exceptions=True)
                        reader = None
                    due = deadline()
                    if not reader and self.active() and self.board.rows and not failures:
                        if time.monotonic() >= retry:
                            started = time.monotonic()
                            reader = asyncio.create_task(self._listen(client, reload_config))
                            reader.add_done_callback(lambda _: self.wake.set())
                        else:
                            due = min(due, retry)
                    if self.active():
                        due = min(due, self.until)
                    with suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self.wake.wait(), max(.01, due - time.monotonic()))
            finally:
                if reader:
                    reader.cancel()
                    await asyncio.gather(reader, return_exceptions=True)


def spoken(snap, query, matched, traffic, carrier):
    """Keep CF units, resets and missing-connection wording consistent with the cards."""
    if not snap['connected']:
        return 'CF 服务器面板暂时没有最新数据，请稍后再试。'
    if not snap['servers']:
        return 'CF 面板当前没有可见的服务器。'
    if traffic:
        rules = snap['extra_traffic']
        parts = []
        for node in ([matched] if matched else snap['servers']):
            rule = rules.get(str(node['id']))
            if not rule:
                continue
            day = rule['reset_day']
            reset = f'每月{day}日重置' if day else '不重置'
            remaining = rule['remaining_bytes'] / 2**30
            pct = round(100 * rule['used_bytes'] / rule['limit_bytes'])
            parts.append(f"{node['name']}，已用{pct}%，剩余约{remaining:.1f} GiB，{reset}")
        if not parts:
            return 'CF 面板没有提供对应的流量额度。'
        tail = f'。另外还有{len(parts)-5}台，可在看板中查看' if len(parts) > 5 else ''
        return '；'.join(parts[:5]) + tail + '。'
    if carrier and not matched:
        probes = snap['isp_map'].get(str(snap['main_id']), {})
        parts = []
        for name, item in probes.items():
            if any(n in query for _, n in LINES) and name not in query:
                continue
            ms = item['ms']
            parts.append(name + (f'{ms:.0f} 毫秒' if ms is not None else '超时'))
        if parts:
            return snap['servers'][0]['name'] + '，' + '，'.join(parts) + '。'
    return ''

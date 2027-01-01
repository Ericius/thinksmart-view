"""CF-Server-Monitor contracts and transitions. All panel responses are synthetic."""
import asyncio
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import WSMsgType
from aiohttp.test_utils import TestClient, TestServer

from test_monitor_kuma import MOD, CFG, base, km, METRICS
import thinksmart_cfsm as cf
import thinksmart_monitor_sources as sources

ORIGIN = 'https://panel.example.org'
PASSWORD = 'example-test-only-123'
OPT = dict(url=ORIGIN, app_password=PASSWORD, proxy='')


def fixture(**fields):
    row = dict(id='abc-1', name='测试主机', region='CN', last_updated=int(time.time()*1000)-2000,
               ram_total='4096', ram_used=1024, disk_total=10240, disk_used=3000, cpu=28.5,
               ping_cu=35, ping_ct=None, ping_cm=False, loss_cu=0, ip_v6=1,
               net_in_speed=1358, net_out_speed=1024, net_rx_monthly='1024', net_tx_monthly='4096',
               traffic_limit='1TB', traffic_calc_type='total', expire_date='2032-03-15',
               price='15', currency='¥', billing_cycle='month', private_key='sensitive')
    row.update(fields)
    return dict(servers=[row, dict(id='hidden', name='private-name', is_hidden='1')])


def updates(ts, **fields):
    return [dict(serverId='abc-1', samples=[dict(ts=ts, data=fields)])]


def snap(board):
    return board.snapshot(True, 0, time.time())


class Mapping(unittest.TestCase):
    def test_address_and_credential_scope(self):
        self.assertEqual(cf.configure(dict(url=ORIGIN+'/'), OPT), OPT)
        for url in ('http://panel.example.org', ORIGIN+'?secret=key', ORIGIN+'/path', 'https://me@panel.example.org',
                    'https://localhost', 'https://127.0.0.1', 'https://192.168.1.12', 'https://[::1]', 'https://127.1'):
            with self.assertRaises(cf.CFError):
                cf.configure(dict(url=url))
        for key in ('short', 'abcdefghijklmnop\n', ['abc'], 'x'*33):
            with self.assertRaises(cf.CFError):
                cf.configure(dict(url=ORIGIN, app_password=key))
        self.assertFalse(cf.configure(dict(url='https://b.example.org'), OPT)['app_password'])
        self.assertFalse(cf.configure(dict(url=ORIGIN, clear=True), OPT)['app_password'])
        self.assertEqual(cf.configure(dict(url=ORIGIN, proxy='http://127.0.0.1:7890'))['proxy'], 'http://127.0.0.1:7890')

    def test_public_snapshot_units_visibility(self):
        board = cf.Board(ORIGIN)
        board.replace(fixture())
        view = snap(board)
        row, = view['servers']
        self.assertEqual((row['cpu'], row['mem_used'], row['disk_total'], row['net_in_speed']), (28.5, 2**30, 10*2**30, 1358))
        self.assertTrue(row['alive'])
        self.assertTrue(row['ipv6'])
        sid = str(row['id'])
        self.assertEqual(view['extra_traffic'][sid]['used_bytes'], 5120)
        self.assertEqual(view['isp_map'][sid]['电信']['status'], 'bad')
        self.assertEqual(view['isp_map'][sid]['联通']['ms'], 35)
        self.assertNotIn('移动', view['isp_map'][sid])
        for field in ('private-name', 'sensitive', 'abc-1', 'ip_v6', ORIGIN):
            self.assertNotIn(field, json.dumps(view))
        board.replace(dict(fixture(), sysConfig=dict(show_price=False, show_expire=False, show_tf=False,
                                                      show_three_net_details=False)))
        view = snap(board)
        self.assertEqual(str(view['servers'][0]['id']), sid)
        self.assertFalse(view['extra_traffic'] or view['isp_map'])
        for key in ('price', 'cycle', 'month_in', 'expires'):
            self.assertNotIn(key, view['servers'][0])

    def test_invalid_and_oversize(self):
        board = cf.Board(ORIGIN)
        for doc in (None, {}, {'servers': [None]}, fixture(id=[]), {'servers': [{}]*501}):
            with self.assertRaises(cf.CFError):
                board.replace(doc)
        board.replace({'servers': [dict(id=str(i)) for i in range(500)]})
        self.assertEqual(len(snap(board)['servers']), 500)

    def test_replay_visibility_stale_packets_and_memory(self):
        board = cf.Board(ORIGIN)
        t = int(time.time()*1000)-5000
        old = updates(t-1, cpu=11, net_in_speed=10, net_out_speed=99)
        board.replace(dict(fixture(last_updated=t), latestReportUpdates=old))
        view = snap(board)
        self.assertEqual(next(iter(view['speed_hist'].values())), [[99, 10]])
        self.assertEqual(view['servers'][0]['cpu'], 28.5)
        for i in range(1,101):
            board.push(updates(t+i, cpu=43, net_in_speed=i, net_out_speed=2*i))
        board.push(updates(t, cpu=12))
        board.push(updates(t+1000000, cpu=17))
        board.replace(fixture(last_updated=t, name='新名字'))
        view = snap(board)
        self.assertEqual((view['servers'][0]['name'], view['servers'][0]['cpu']), ('新名字', 43))
        self.assertEqual(len(next(iter(view['speed_hist'].values()))), 60)
        board.push(updates(t+100, is_hidden=1))
        board.push(updates(t+101, cpu=23))
        self.assertFalse(board.rows or board.speed or snap(board)['servers'])

    def test_idle_age_never_creates_offline_event(self):
        board = cf.Board(ORIGIN)
        now = time.time()
        board.replace(fixture(last_updated=int(now*1000)-3000))
        with patch.object(cf.time, 'time', return_value=now+500):
            self.assertTrue(board.snapshot(True, 500, now)['servers'][0]['alive'])
            self.assertFalse(board.events)
        board.replace(fixture(last_updated=None, timestamp=int(now*1000)))
        # New panel with no last_updated should not use configuration creation time.
        fresh = cf.Board(ORIGIN)
        fresh.replace(fixture(last_updated=None, timestamp=int(now*1000)))
        self.assertIsNone(snap(fresh)['servers'][0]['alive'])
        fresh.replace(fixture(last_updated=int((now-610)*1000), timestamp=int(now*1000)))
        self.assertFalse(snap(fresh)['servers'][0]['alive'])
        fresh.push(updates(int(now*1000), cpu=22))
        self.assertEqual(snap(fresh)['events'][0]['type'], 'recovered')
        self.assertGreaterEqual(fresh.events[0]['duration_s'], 309)


class Settings(base.Base):
    async def save(self, payload, status=200, action='extra'):
        res = await self.client.post('/admin/api/settings/'+action, json=payload, headers=self.hdr())
        self.assertEqual(res.status, status, await res.text())
        self.assertNotIn(PASSWORD, await res.text())
        return await res.json()

    async def test_cf_preserves_nezha_and_kuma(self):
        await self.login()
        target = self.tmp/'mon-state/config.json'
        original = dict(nezha_host='https://nz.example.org', nezha_proxy='http://proxy.example.org:8888',
                        kuma=CFG, unrelated=True)
        target.write_text(json.dumps(original))
        payload = dict(monitor_source='cf', cf_url=ORIGIN, cf_password=PASSWORD, nezha_host='invalid')
        await self.save(payload)
        data = json.loads(target.read_bytes())
        self.assertEqual(data, dict(original, monitor_source='cf', cf_monitor=OPT))
        public = sources._monitor_public_settings(data)
        self.assertTrue(public['cf_key_saved'])
        self.assertNotIn(PASSWORD, str(public))
        await self.save(dict(payload, cf_url='http://localhost'), 400)
        self.assertEqual(data, json.loads(target.read_bytes()))
        await self.save(dict(monitor_source='cf_kuma', cf_url=ORIGIN, kuma_kind='public', kuma_url=CFG['url']))
        self.assertEqual(json.loads(target.read_bytes())['cf_monitor'], OPT)
        await self.save(dict(monitor_source='nezha'))
        self.assertEqual(json.loads(target.read_bytes()), dict(data, monitor_source='nezha'))
        await self.save(dict(monitor_source='cf', cf_url=ORIGIN, cf_clear=True))
        self.assertFalse(json.loads(target.read_bytes())['cf_monitor']['app_password'])
        await self.save(dict(monitor_source='nezha', forget_cf=True))
        self.assertEqual(json.loads(target.read_bytes()), dict(original, monitor_source='nezha'))

    async def test_probe_is_read_only(self):
        await self.login()
        form = dict(kind='cf', cf_url=ORIGIN, cf_password=PASSWORD)
        with patch.object(cf, 'test_panel', new=AsyncMock(return_value=8)) as probe:
            result = await self.save(form, action='test')
            self.assertIn('8 台', result['message'])
            probe.assert_awaited_once_with(OPT)
        with patch.object(cf, 'test_panel', new=AsyncMock(return_value=0)):
            await self.save(form, 502, action='test')
        self.assertFalse((self.tmp/'mon-state/config.json').exists())


class Receiver(unittest.IsolatedAsyncioTestCase):
    async def test_http_size_auth_and_redirect(self):
        client = MagicMock()
        resp = client.get.return_value.__aenter__.return_value
        resp.status = 200
        resp.content = MagicMock()
        resp.content.iter_chunked.return_value.__aiter__.return_value = [b'{"servers":', b'[]}']
        self.assertEqual(await cf.read_panel(client, OPT), {'servers': []})
        self.assertFalse(client.get.call_args.kwargs['allow_redirects'])
        self.assertEqual(client.get.call_args.kwargs['headers']['X-App-Password'], PASSWORD)
        resp.content.iter_chunked.return_value.__aiter__.return_value = [b' '*cf.MAX_BYTES, b'x']
        with self.assertRaises(cf.CFError):
            await cf.read_panel(client, OPT)
        for code in (301, 403, 500):
            resp.status = code
            with self.assertRaises(cf.CFError):
                await cf.read_panel(client, OPT)

    async def test_websocket_subscription_and_fallback(self):
        client = MagicMock()
        sock = client.ws_connect.return_value.__aenter__.return_value
        feed = cf.Feed(OPT)
        feed.board.replace(fixture())
        feed.until = time.monotonic()+1
        sock.receive.side_effect = [
            MagicMock(type=WSMsgType.TEXT, data=json.dumps(dict(type='batchUpdate', updates=updates(int(time.time()*1000), cpu=50)))),
            MagicMock(type=WSMsgType.CLOSE)]
        self.assertFalse(await feed._listen(client, lambda: None))
        sock.send_json.assert_awaited_once_with(dict(type='subscribe', scope='all', ids=['abc-1']))
        self.assertFalse(feed.streaming)
        self.assertEqual(feed.snapshot()['servers'][0]['cpu'], 50)
        self.assertTrue(feed.health()['connected'])

    async def test_reload_dual_and_no_unrelated_probes(self):
        with tempfile.TemporaryDirectory() as d, patch.object(km, 'fetch', new=AsyncMock(return_value=km.parse_metrics(METRICS))), \
                patch.object(cf, 'read_panel', new=AsyncMock(return_value=fixture())) as pull, \
                patch.object(cf.Feed, '_listen', new=AsyncMock(return_value=False)):
            path = Path(d)/'config.json'
            mon = MOD.Monitor(d, state_dir=d, auto_discover=True)
            def mode(m):
                path.write_text(json.dumps(dict(monitor_source=m, cf_monitor=OPT, kuma=CFG)))
                mon._override_checked = 0
            mode('cf')
            async with TestClient(TestServer(mon.app())) as client:
                async def get(path):
                    resp = await client.get(path)
                    self.assertEqual(resp.status, 200, path)
                    return await resp.json()
                states = await asyncio.gather(*(get('/api/state') for _ in range(6)))
                self.assertEqual(pull.await_count, 1)
                self.assertFalse(mon._has_configured_nezha())
                self.assertTrue(all(s['server_provider']=='cf' and len(s['servers'])==1 for s in states))
                self.assertEqual(await get('/assets/servers.json'), [])
                self.assertEqual((await client.get('/api/server_latency?id=1')).status, 404)
                await get('/api/voice_summary?query=服务器状态')
                self.assertEqual((await get('/api/health'))['servers'], 1)
                feed = mon._cf
                mode('cf_kuma')
                self.assertEqual((await get('/api/state'))['monitor_source'], 'both')
                self.assertIs(feed, mon._cf)
                self.assertEqual((await get('/api/state?view=kuma'))['server_provider'], 'cf')
                for _ in range(100):
                    if mon._kuma.rev:
                        break
                    await asyncio.sleep(.01)
                self.assertEqual(len((await get('/api/kuma'))['rows']), len(km.parse_metrics(METRICS)))
                feed.error = '网络不可用'
                self.assertFalse((await get('/api/state'))['connected'])
                self.assertNotEqual((await get('/api/badge'))['alert_kind'], 'offline')
                mode('kuma')
                self.assertFalse((await get('/api/state'))['servers'])
                self.assertIsNone(mon._cf)
                await asyncio.sleep(.05)
                self.assertTrue(feed.task.done())
                mode('nezha')
                self.assertNotIn('server_provider', await get('/api/state'))
                self.assertIsNone(mon._kuma)


class Refresh(unittest.IsolatedAsyncioTestCase):
    async def wait(self, predicate):
        async with asyncio.timeout(4):
            while not predicate():
                await asyncio.sleep(.01)

    def test_rest_only_rates_reset_and_voice(self):
        board = cf.Board(ORIGIN)
        t = int(time.time()*1000)-185000
        for offset in (0, 20, 40, 40, 180):
            board.replace(fixture(last_updated=t+1000*offset, reset_day=0, net_in_speed=offset))
        d = snap(board)
        self.assertEqual(next(iter(d['speed_hist'].values())), [[1024, 180]])
        self.assertEqual(next(iter(d['extra_traffic'].values()))['reset_day'], 0)
        self.assertIn('不重置', MOD.build_voice_summary(d, '测试主机流量'))
        self.assertIn('35 毫秒', MOD.build_voice_summary(d, '三网延迟'))
        self.assertNotIn('哪吒', MOD.build_voice_summary(dict(d, connected=False), '三网延迟'))
        before = board.rev
        board.push(updates(t+184000, invalid='ignore'))
        self.assertEqual(board.rev, before)

    async def test_subscription_change_and_silent_socket(self):
        client = MagicMock()
        sock = client.ws_connect.return_value.__aenter__.return_value
        feed = cf.Feed(OPT)
        feed.board.replace(fixture())
        feed.until = time.monotonic()+8
        frames = asyncio.Queue()
        async def receive(**kwargs):
            return MagicMock(type=WSMsgType.TEXT, data=json.dumps(await frames.get()))
        sock.receive.side_effect = receive
        task = asyncio.create_task(feed._listen(client, lambda: None))
        try:
            await self.wait(lambda: sock.send_json.await_count == 1)
            frames.put_nowait(dict(type='subscribed', count=1))
            await self.wait(lambda: sock.receive.await_count >= 2)
            self.assertFalse(feed.streaming)
            frames.put_nowait(dict(type='batchUpdate', updates=updates(int(time.time()*1000),cpu=80)))
            await self.wait(lambda: feed.streaming)
            feed.board.replace(fixture(id='next'))
            frames.put_nowait(dict(type='pong'))
            await self.wait(lambda: sock.send_json.await_count == 2)
            self.assertEqual(sock.send_json.call_args.args[0]['ids'], ['next'])
            frames.put_nowait(dict(type='subscribed', count=0))
            self.assertFalse(await asyncio.wait_for(task, 2))
            self.assertFalse(feed.streaming)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def test_reconnect_single_reader_and_lease(self):
        feed = cf.Feed(OPT)
        entered, active, peak = 0, 0, 0
        drop = asyncio.Event()
        async def stream(*_):
            nonlocal entered, active, peak
            entered += 1
            active += 1
            peak = max(active, peak)
            try:
                feed.streaming = True
                feed.wake.set()
                await drop.wait()
                drop.clear()
                return False
            finally:
                feed.streaming = False
                active -= 1
        with patch.object(cf, 'read_panel', new=AsyncMock(return_value=fixture())) as pull, \
             patch.object(cf, 'RECHECK', .12), patch.object(cf, 'RETRY', .04), \
             patch.object(feed, '_listen', new=stream):
            feed.task = asyncio.create_task(feed.run(lambda: None))
            try:
                await asyncio.gather(*(feed.view(.5, 10) for _ in range(8)))
                await self.wait(lambda: pull.await_count >= 2)
                self.assertEqual((entered, active), (1, 1))
                drop.set()
                await self.wait(lambda: entered == 2)
                self.assertEqual(peak, 1)
                feed.until = time.monotonic() - 1
                feed.wake.set()
                await self.wait(lambda: active == 0)
                before = pull.await_count
                await asyncio.sleep(.16)
                self.assertEqual(before, pull.await_count)
                await feed.view(.5, 10)
                await self.wait(lambda: entered == 3)
                self.assertEqual(peak, 1)
            finally:
                feed.task.cancel()
                await asyncio.gather(feed.task, return_exceptions=True)
            self.assertEqual(active, 0)

    async def test_rest_failure_keeps_no_revoked_nodes(self):
        feed = cf.Feed(OPT)
        wait = asyncio.Event()
        async def stream(*args):
            feed.streaming = True
            try:
                await wait.wait()
            finally:
                feed.streaming = False
        with patch.object(cf, 'read_panel', new=AsyncMock(side_effect=[fixture(),cf.CFError(cf.AUTH_ERROR)])), \
             patch.object(cf, 'RECHECK', .15), patch.object(feed, '_listen', new=stream):
            feed.task = asyncio.create_task(feed.run(lambda: None))
            try:
                await feed.view(1, 8)
                await self.wait(lambda: feed.streaming)
                self.assertTrue(feed.snapshot()['servers'])
                feed.wake.set()
                await self.wait(lambda: feed.error and not feed.streaming)
                d = feed.snapshot()
                for key in ('servers', 'speed_hist', 'offline_since', 'events', 'connected', 'cf_live'):
                    self.assertFalse(d[key])
            finally:
                feed.task.cancel()
                await asyncio.gather(feed.task, return_exceptions=True)

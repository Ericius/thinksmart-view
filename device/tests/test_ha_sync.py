"""Foreground notifications, REST consistency and concurrent actions (entirely local)."""
from __future__ import annotations

import asyncio
import concurrent.futures
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

try:
    from .ha_live_fixture import Fixture, ha
except ImportError:
    from ha_live_fixture import Fixture, ha
import thinksmart_ha_sync as live


class Commands(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root = Path(home.name)
        self.pool = concurrent.futures.ThreadPoolExecutor(5)
        self.addCleanup(self.pool.shutdown)
        self.client = ha.HomeAssistantClient(self.root)
        self.addCleanup(self.client.close)
        self.seen, self.release = threading.Event(), threading.Event()
        self.addCleanup(self.release.set)
        self.eid = 'input_boolean.desk'
        self.calls = []
        self.client._http_json = self.http
        self.save()

    def save(self):
        ha.save_config(self.root, dict(url='http://fixture.local:8123',token='test-only',entities=[self.eid]))

    def row(self, state):
        return dict(entity_id=self.eid, state=state, attributes={'friendly_name': '试验'})

    def http(self, url, token, path, method='GET', **_):
        self.calls.append(method)
        if method == 'POST':
            return [self.row('on')]
        if len(self.calls) > 1:
            self.seen.set()
            self.assertTrue(self.release.wait(4))
        return self.row('off')

    def test_read_that_started_before_control_cannot_undo_it(self):
        self.client.get_status()
        read = self.pool.submit(self.client.get_status, force=True)
        self.assertTrue(self.seen.wait(2))
        response = self.client.control(entity_id=self.eid, action='turn_on')
        self.assertEqual(response['entity']['state'], 'on')
        self.release.set()
        self.assertEqual(read.result(2)['entities'][0]['state'], 'on')
        self.assertEqual(self.client.get_cached_status()['entities'][0]['state'], 'on')

    def test_readers_share_one_request_and_dirty_data_is_not_actionable(self):
        self.client.get_status()
        self.client.notice({self.eid}, None, None)
        read = self.pool.submit(self.client.get_status)
        self.assertTrue(self.seen.wait(2))
        self.assertTrue(self.client.get_cached_status()['stale'])
        joined = threading.Event()
        actual = self.client.snapshots.begin

        def observe(sig):
            result = actual(sig)
            self.assertIsNone(result[1])
            if watch.call_count == 2:
                joined.set()
            return result

        with mock.patch.object(self.client.snapshots, 'begin', side_effect=observe) as watch:
            peers = [self.pool.submit(self.client.get_status, force=force) for force in (False,True)]
            self.assertTrue(joined.wait(2))
            self.release.set()
            for res in [read]+peers:
                self.assertFalse(res.result(2)['stale'])
        self.assertEqual(self.calls, ['GET','GET'])
        self.assertFalse(self.client.snapshots.inflight)

    def hold_post(self, state):
        def http(url, token, path, method='GET', **_):
            self.calls.append(path)
            if method == 'GET':
                return self.row(state)
            if path.endswith('/stop_cover'):
                return [self.row('closed')]
            self.seen.set()
            self.assertTrue(self.release.wait(4))
            return [self.row('opening' if state == 'closed' else 'on')]

        self.client._http_json = http
        future = self.pool.submit(self.client.control, entity_id=self.eid, action='turn_on')
        self.assertTrue(self.seen.wait(2))
        return future

    def test_duplicate_requests_never_queue_or_retry(self):
        pending = self.hold_post('off')
        with self.assertRaisesRegex(ValueError, '执行'):
            self.client.control(entity_id=self.eid, action='turn_on')
        self.release.set()
        self.assertEqual(pending.result(2)['entity']['state'], 'on')
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(self.client.snapshots._commands)

    def test_stop_supersedes_motion_and_rejects_late_response(self):
        self.eid = 'cover.curtain'
        self.save()
        pending = self.hold_post('closed')
        self.client.control(entity_id=self.eid, action='stop')
        self.release.set()
        with self.assertRaisesRegex(ValueError, '停止'):
            pending.result(2)
        self.assertTrue(self.calls[-1].endswith('/stop_cover'))
        self.assertEqual(self.client.get_cached_status()['entities'][0]['state'], 'closed')

    def test_switched_target_must_not_receive_a_previous_service_reply(self):
        pending = self.hold_post('off')
        self.eid = 'input_boolean.other'
        self.save()
        self.release.set()
        with self.assertRaisesRegex(ValueError, '配置'):
            pending.result(2)
        self.assertFalse(self.client.get_cached_status()['entities'])
        self.assertEqual(len(self.calls), 2)

    def test_gate_moved_while_waiting_for_confirmation(self):
        self.eid = 'cover.gate'
        self.save()
        def gate(position):
            return dict(entity_id=self.eid, state='open', attributes={
                'friendly_name': '车库门', 'device_class':'garage', 'current_position':position})

        with mock.patch.object(self.client, '_http_json', side_effect=[gate(20), gate(85)]) as http:
            self.client.get_status()
            with self.assertRaisesRegex(ValueError, '状态已变化'):
                self.client.control(entity_id=self.eid, action='turn_off',
                                    expected=['open','车库门','garage',20,None,None,None])
        self.assertEqual(http.call_count, 2)
        self.assertTrue(all(c.kwargs.get('method','GET')=='GET' for c in http.call_args_list))
        self.assertTrue(self.client.get_cached_status()['stale'])

    def test_confirmed_action_sent_once_only_on_matching_live_state(self):
        self.eid='cover.gate'
        self.save()
        row=self.row('closed')
        with mock.patch.object(self.client, '_http_json', side_effect=[row,row,[self.row('opening')]]) as http:
            self.client.get_status()
            self.client.control(entity_id=self.eid, action='turn_on',
                                expected=['closed','试验',None,None,None,None,None])
        self.assertEqual([c.kwargs.get('method','GET') for c in http.call_args_list],['GET','GET','POST'])
        self.assertEqual(http.call_args.args[2],'/api/services/cover/open_cover')


class ActivePanel(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        f = self.f = Fixture()
        self.addAsyncCleanup(f.close)
        await f.start()
        self.screen = f.home+'/api/home/ha/status'
        self.console = f.admin+'/admin/api/ha'

    async def get(self, url):
        async with self.f.http.get(url) as res:
            self.assertEqual(res.status, 200)
            self.assertNotIn('offline-fixture', await res.text())
            return await res.json()

    async def until(self, test):
        for _ in range(150):
            if test():
                return
            await asyncio.sleep(.01)
        self.fail('change feed did not reach expected state')

    async def test_subscription_is_shared_and_scoped(self):
        f = self.f
        st = await self.get(self.screen)
        self.assertFalse(f.subscriptions)
        with mock.patch.object(live, 'IDLE_SECONDS', .05):
            calls = [asyncio.create_task(self.get(base+'?watch='+st['watch'])) for base in (self.screen,self.console)]
            await self.until(lambda: f.streams and len(f.client.snapshots._waiters) == 2)
            self.assertEqual(f.subscriptions,[f.chosen])
            await f.update('sensor.other','secret')
            await asyncio.sleep(.24)
            self.assertFalse(any(t.done() for t in calls))
            await f.update('sensor.climate','27.5')
            hints = await asyncio.wait_for(asyncio.gather(*calls),2)
            self.assertEqual(hints[0],hints[1])
            self.assertEqual(set(hints[0]),{'ok','listening','watch','changed'})
            self.assertTrue(hints[0]['changed'] and hints[0]['listening'])
            await self.until(lambda: not f.streams)
            self.assertFalse(f.client.snapshots._waiters)
        reads = len(f.reads)
        home, web = await asyncio.gather(self.get(self.screen), self.get(self.console+'?refresh=sync'))
        self.assertEqual(home['entities'],web['status']['entities'])
        self.assertEqual(f.reads[reads:],['/api/states/sensor.climate'])
        self.assertFalse(f.commands)

    async def test_subscription_snapshot_catches_missed_attribute(self):
        old = await self.get(self.screen)
        await self.f.update('light.lamp','on',brightness=119)
        hint = await asyncio.wait_for(self.get(self.screen+'?watch='+old['watch']), 2)
        self.assertTrue(hint['changed'])
        new = await self.get(self.screen)
        self.assertEqual(next(e for e in new['entities'] if e['domain']=='light')['attributes']['brightness'],119)

    async def _restore_without_state_changes(self):
        # The network can return after a failed read with every lamp still off.
        self.f.online = False
        broken = await self.get(self.screen+'?force=1')
        self.assertFalse(broken['connected'])
        cursor = self.f.client.snapshots.cursor
        self.f.online = True
        hint = await asyncio.wait_for(self.get(self.console+'?watch='+cursor), 2)
        self.assertTrue(hint['changed'] and hint['listening'])
        self.assertFalse(self.f.client.get_cached_status()['connected'])
        restored = await self.get(self.screen)
        self.assertTrue(restored['connected'] and not restored['stale'])
        self.assertEqual(self.f.reads, ['/api/states'])
        self.assertFalse(self.f.commands)

    async def test_cold_restore_without_device_changes(self):
        await self._restore_without_state_changes()

    async def test_cached_restore_without_device_changes(self):
        await self.get(self.screen)
        self.f.reads.clear()
        await self._restore_without_state_changes()

    async def test_invalid_cursor_and_disabled_plugin(self):
        for url in (self.screen,self.console):
            for cursor in ('','unknown','2%26force%3D1','7'*25,'%D9%A3'):
                async with self.f.http.get(url+'?watch='+cursor) as res:
                    self.assertEqual(res.status,400)
            self.assertFalse(self.f.reads)
        self.f.enabled=False
        for url in (self.screen,self.console):
            self.assertEqual((await self.get(url+'?watch=1'))['watch'],'')
        self.assertFalse(self.f.subscriptions)

    async def test_unsupported_subscription_keeps_rest_and_backs_off(self):
        f=self.f
        f.allow_ws=False
        await self.get(self.screen)
        await self.get(self.screen+'?watch=1')
        await self.until(lambda: f.subscriptions)
        await f.update('input_boolean.desk','on')
        refreshed=await self.get(self.console+'?refresh=1')
        self.assertEqual(refreshed['status']['entities'][0]['state'],'on')
        await self.get(self.screen+'?watch=1')
        self.assertEqual(len(f.subscriptions),1)
        self.assertFalse(f.commands)

    async def test_watch_disconnect_and_same_id_recovery(self):
        f=self.f
        st = await self.get(self.screen)
        waiter=asyncio.create_task(self.get(self.screen+'?watch='+st['watch']))
        await self.until(lambda:f.streams)
        for ws in list(f.streams):
            await ws.close()
        hint=await asyncio.wait_for(waiter,2)
        self.assertTrue(hint['changed'])
        self.assertFalse(hint['listening'])
        f.online=False
        broken=await self.get(self.screen)
        self.assertTrue(broken['stale'])
        self.assertFalse(broken['connected'])
        f.online=True
        recovered=await self.get(self.screen+'?force=1')
        self.assertTrue(recovered['connected'])
        self.assertFalse(recovered['stale'])
        self.assertFalse(f.commands)

    async def test_waiter_limit_and_cancellation(self):
        snapshots=live.Snapshots()
        active=[asyncio.create_task(snapshots.wait(snapshots.cursor)) for _ in range(12)]
        await self.until(lambda:len(snapshots._waiters)==12)
        with self.assertRaises(ValueError):
            await snapshots.wait(snapshots.cursor)
        for task in active:
            task.cancel()
        await asyncio.gather(*active,return_exceptions=True)
        self.assertFalse(snapshots._waiters)
        self.assertEqual(live.event_ids({'c':{'x':{}},'a':{'a':{}},'r':['b',{},'c']},{'a','b','x'}),{'a','b','x'})


if __name__ == '__main__':
    unittest.main()

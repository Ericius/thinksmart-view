"""Offline route and failure tests. No SDK install, account, or audio required."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

device = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(device / 'system/bin'), str(device / 'xiaozhi-client'), str(device / 'tests')]
import thinksmart_muse_rooms as rooms
import thinksmart_muse_family as family
from thinksmart_client import muse_api as api, muse_voice, muse_proactive, muse_family
import thinksmart_muse_policy as policy
from test_voice_prepare import FakeSDK, factory


class Rooms(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        for ctx in (patch.object(rooms, 'STATE', self.path/'private/room.json'),
                    patch.object(rooms, 'OWNER', self.path/'owner'),
                    patch.object(api.plugins, 'is_plugin_enabled', return_value=True),
                    patch.object(api, '_is_sock_file', return_value=True),
                    patch.dict(os.environ, THINKSMART_MUSE_INBOX=str(self.path/'inbox.json'),
                               THINKSMART_MUSE_PROACTIVE_SENT=str(self.path/'queue.json'))):
            ctx.start()
            self.addCleanup(ctx.stop)
        rooms.OWNER.write_text('a'*64)
        self.client = SimpleNamespace(state='idle', say_internal=AsyncMock())
        self.sock = patch.object(api, '_unix_ndjson_request', side_effect=self.reply)
        self.send = self.sock.start()
        self.addCleanup(self.sock.stop)

    def reply(self, sock, body, timeout):
        r = rooms.load()
        target = body['request']['session_id'] if body.get('op') == 'fixed_report' else r.candidate
        return dict(ok=True, response=dict(message_id='m'+str(self.send.call_count), session_id=target), reply='已确认')

    async def action(self, action, **params):
        return await api.change_room(self.client, dict(action=action, revision=rooms.load().revision) | params)

    async def create(self):
        st, result = await self.action('create', name='书房')
        self.assertEqual(st, 200, result)
        r = rooms.load()
        self.assertEqual(r.target, str(uuid.UUID(r.candidate)))
        self.assertNotIn(r.owner, json.dumps(result))
        self.assertNotIn(r.target, json.dumps(result))
        self.assertFalse(result['room']['called'])
        self.assertEqual(stat.S_IMODE(rooms.STATE.stat().st_mode), 0o600)
        self.client.say_internal.assert_not_called()
        return r

    async def test_default_and_switch(self):
        self.assertEqual(rooms.current().wrap({'message':'a'}), {'message':'a'})
        api.append_inbox(dict(role='user', text='主会话'))
        r = await self.create()
        self.assertEqual(api.read_inbox(), [])
        st, result = await api.send_message(self.client, '专属')
        self.assertEqual(st, 200)
        self.assertEqual(result['message_id'], 'm2')
        self.assertEqual(self.send.call_args.args[1]['request']['session_id'], r.target)
        self.assertEqual((await self.action('rename', name='客厅'))[0], 200)
        self.assertEqual((await self.action('main'))[0], 200)
        self.assertEqual([it['text'] for it in api.read_inbox()], ['主会话'])
        self.assertNotIn('session_id', rooms.current().wrap({'message':'a'})['request'])
        self.assertEqual((await self.action('device'))[0], 200)
        self.assertEqual(rooms.load().name, '客厅')
        self.assertEqual(rooms.load().target, r.target)
        self.assertEqual([it['text'] for it in api.read_inbox()], ['专属','已确认'])
        self.assertEqual(self.send.call_count, 2)

    async def test_pairing_disk_and_backup_boundaries(self):
        r = await self.create()
        api.append_inbox(dict(role='user', text='私人内容'))
        rooms.OWNER.write_text('b'*64)
        self.assertEqual(rooms.load().problem,'paired_again')
        self.assertEqual(api.read_inbox(),[])
        self.assertEqual((await api.send_message(self.client,'不要发'))[0],409)
        self.assertEqual((await self.action('main'))[0],409)
        self.assertEqual((await self.action('reset'))[0],200)
        self.assertNotEqual(r.target, (await self.create()).target)
        self.assertEqual(api.read_inbox(),[])
        original = json.loads(rooms.STATE.read_text())
        for bad in ({}, dict(original,candidate='injected'), dict(original,verified=False),dict(original,enabled=1)):
            rooms.STATE.write_text(json.dumps(bad))
            self.assertEqual(rooms.load().problem, 'damaged')
            self.assertEqual((await api.push_report(self.client,'别发'))[0],409)
        rooms.STATE.unlink()
        self.assertTrue(rooms.load().problem)
        self.assertEqual(self.send.call_count,2)

    async def test_two_local_profiles_same_display_name_not_interchangeable(self):
        first = await self.create()
        api.append_inbox(dict(role='user', text='一号屏'))
        other = self.path / 'another'
        other.mkdir()
        with (patch.object(rooms, 'STATE', other/'private/room.json'),
              patch.object(rooms, 'OWNER', other/'owner'),
              patch.dict(os.environ, THINKSMART_MUSE_INBOX=str(other/'inbox.json'))):
            rooms.OWNER.write_text('b'*64)
            second = await self.create()
            self.assertEqual(first.name, second.name)
            self.assertNotEqual(first.target, second.target)
            self.assertNotEqual(first.reports, second.reports)
            self.assertNotEqual(first.public()['draft_key'], second.public()['draft_key'])
            self.assertFalse(rooms.belongs({'scope':first.scope}, second))
            st, _ = await self.action('main', revision=first.revision)
            self.assertEqual(st, 409)
            api.append_inbox(dict(role='user', text='二号屏'))
            self.assertEqual([m['text'] for m in api.read_inbox()], ['二号屏'])
        self.assertEqual(rooms.load(), first)
        self.assertEqual([m['text'] for m in api.read_inbox()], ['一号屏'])

    async def test_delayed_voice_write_keeps_destination(self):
        r = await self.create()
        manager = muse_voice.MuseVoiceManager(self.client)
        manager._call_inbox = api.inbox_path()
        manager._enqueue_inbox_write(dict(role='muse', text='通话一'))
        main = rooms.save(r, enabled=False)
        manager._call_inbox = api.inbox_path()
        await asyncio.gather(*manager._inbox_tasks)
        self.assertFalse(api.read_inbox())
        rooms.save(main, enabled=True)
        self.assertEqual([m['text'] for m in api.read_inbox()], ['通话一'])

    async def test_clear_only_displayed_room_with_its_own_previews(self):
        spec = importlib.util.spec_from_file_location('rooms_admin', device/'admin/thinksmart-admin.py')
        admin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(admin)
        admin.MUSE_INBOX_FILE = api.inbox_path()
        admin._require_muse_plugin = lambda: None
        server = SimpleNamespace(_muse_snapshot=AsyncMock(return_value={}))
        def seed(label):
            api.append_inbox(dict(role='user', text=label))
            path = rooms.preview_dir(self.path)/('1'*32 + '.jpg')
            path.parent.mkdir()
            path.write_bytes(b'preview')
            return path
        original = seed('保留')
        side = await self.create()
        scoped = seed('清空')
        stale = SimpleNamespace(headers={'X-TS-Room-Revision':side.revision})
        main = rooms.save(side, enabled=False)
        with self.assertRaises(admin.ApiError) as err:
            await admin._admin_muse_inbox_clear(server, stale)
        self.assertEqual(err.exception.status, 409)
        self.assertEqual(api.read_inbox()[0]['text'], '保留')
        side = rooms.save(main, enabled=True)
        self.assertEqual(api.read_inbox()[0]['text'], '清空')
        fresh = SimpleNamespace(headers={'X-TS-Room-Revision':side.revision})
        await admin._admin_muse_inbox_clear(server, fresh)
        self.assertFalse(api.read_inbox())
        self.assertFalse(scoped.exists())
        rooms.save(side, enabled=False)
        self.assertEqual(api.read_inbox()[0]['text'], '保留')
        self.assertTrue(original.exists())

    async def test_admin_card_route_and_stale_room(self):
        spec = importlib.util.spec_from_file_location('card_admin', device/'admin/thinksmart-admin.py')
        admin = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(admin)
        admin._require_muse_plugin = lambda: None
        selection = {'card_id': 'test-id', 'action_id': 'B'}
        admin.json_body = AsyncMock(return_value=selection)
        session = MagicMock()
        server = SimpleNamespace(sess=session)
        session.post.return_value.__aenter__.return_value = SimpleNamespace(
            status=200, json=AsyncMock(return_value={'ok': True}))
        side = await self.create()
        headers = {'X-TS-Room-Revision': side.revision, 'X-TS-Room-Key': side.scope}
        async def tap(h):
            return await admin._admin_muse_card_action(server, SimpleNamespace(headers=h))
        for wrong in ({}, headers | {'X-TS-Room-Key': '0' * 32}):
            with self.assertRaises(admin.ApiError) as err:
                await tap(wrong)
            self.assertEqual(err.exception.status, 409)
        admin.json_body.return_value = selection | {'session_id': side.reports}
        with self.assertRaises(admin.ApiError) as err:
            await tap(headers)
        self.assertEqual(err.exception.status, 400)
        session.post.assert_not_called()
        admin.json_body.return_value = selection
        self.assertEqual((await tap(headers)).status, 200)
        args = session.post.call_args.kwargs
        self.assertEqual(args['json'], selection)
        for k, value in (headers | {'X-TS-Card-Source': 'admin'}).items():
            self.assertEqual(args['headers'][k], value)
        rooms.save(side, enabled=False)
        with self.assertRaises(admin.ApiError) as err:
            await tap(headers)
        self.assertEqual(err.exception.status, 409)
        session.post.assert_called_once()

    async def test_pending_check_retry_and_no_automatic_send(self):
        self.send.side_effect = TimeoutError()
        self.assertEqual((await self.action('create'))[0],409)
        r = rooms.load()
        self.assertIsNone(r.target)
        self.assertTrue(r.public()['pending'])
        self.assertEqual((await self.action('create'))[0],409)
        self.assertEqual(self.send.call_count,1)
        self.send.side_effect = lambda *a: dict(ok=True,response={'message_id':'unbound'})
        self.assertEqual((await self.action('retry'))[0],409)
        self.assertEqual(rooms.load().candidate,r.candidate)
        self.send.side_effect = lambda *a: dict(ok=True,exists=True)
        self.assertEqual((await self.action('check'))[0],200)
        self.assertEqual(self.send.call_args.args[1]['op'],'check_room')
        self.assertNotIn('message',self.send.call_args.args[1])
        self.assertEqual(rooms.current().target,r.candidate)

    async def test_stale_initial_tab_cannot_create_for_the_next_pairing(self):
        tab = rooms.load().public()
        rooms.OWNER.write_text('b'*64)
        self.assertEqual(tab['revision'], rooms.load().revision)
        self.assertEqual((await self.action('create', draft_key=tab['draft_key']))[0], 409)
        self.send.assert_not_called()
        self.assertEqual((await self.action('create', draft_key=rooms.load().scope))[0], 200)

    async def test_unrelated_actions_do_not_resend_pending_test(self):
        self.send.side_effect = TimeoutError()
        self.assertEqual((await self.action('create'))[0], 409)
        pending = rooms.load()
        for action in ('reset', 'rename', 'create', 'device'):
            self.assertEqual((await self.action(action))[0], 409)
            self.assertEqual(rooms.load(), pending)
        self.assertEqual(self.send.call_count, 1)

    async def test_switch_excludes_new_deliveries(self):
        await self.create()
        self.send.reset_mock()
        self.client._muse_room_busy = True
        for st, body in (await api.send_message(self.client, '日常'),
                         await api.push_report(self.client, '早安', category='morning')):
            self.assertEqual(st, 409)
            self.assertFalse(body.get('disabled'))
        self.send.assert_not_called()

    async def test_only_fixed_actions_no_forgery_and_exclusive(self):
        for bad in (dict(action='create',session_id='x'),dict(action='enable'),dict(action='create',name='a\nb')):
            self.assertEqual((await api.change_room(self.client,bad))[0],400)
        self.assertEqual((await self.action('create',revision='stale'))[0],409)
        a,b = await asyncio.gather(self.action('create'), self.action('create'))
        self.assertEqual(sorted([a[0],b[0]]),[200,409])
        self.assertEqual(self.send.call_count,1)
        self.client.muse_voice = SimpleNamespace(active=True)
        self.assertEqual((await self.action('main'))[0],409)

    async def test_call_confirmation_only_current_generation(self):
        r = await self.create()
        manager = muse_voice.MuseVoiceManager(self.client)
        manager._room = r
        for gen, rev in ((manager._call_gen,'wrong'),(manager._call_gen-1,r.revision)):
            await manager._handle_ctrl_event(dict(type='room_verified',revision=rev), gen)
            self.assertFalse(rooms.load().called)
        await manager._handle_ctrl_event(dict(type='room_verified',revision=r.revision),manager._call_gen)
        self.assertTrue(rooms.load().called)
        self.assertEqual(rooms.load().revision,r.revision)

    async def test_late_reply_and_wrong_ack(self):
        r = await self.create()
        self.send.side_effect = lambda *a: dict(ok=True, response=dict(message_id='u',session_id='other'), reply='错了')
        self.assertEqual((await api.send_message(self.client,'消息'))[0],502)
        self.assertEqual(api.read_inbox(),[])
        with rooms.pin():
            newer = rooms.save(r, enabled=False)
            self.assertFalse(rooms.live())
            await asyncio.to_thread(api.append_inbox,dict(role='muse',text='迟到'))
            api._speak_nonblocking(self.client,'迟到','muse_done')
            await asyncio.sleep(0)
            self.client.say_internal.assert_not_called()
        self.assertEqual(api.read_inbox(),[])
        rooms.save(newer,enabled=True)
        self.assertEqual(api.read_inbox()[0]['text'],'迟到')

    async def test_daemon_prewarms_only_selected_room(self):
        r = await self.create()
        server = factory(FakeSDK)()
        server._owner = 'trusted'
        ticket = dict(thinksmart_voice='a'*32)
        async def request(body):
            return await server._local_request(json.dumps(body).encode())
        with patch.object(rooms, 'fingerprint', return_value=r.owner):
            self.assertTrue((await request(r.wrap(dict(op='prepare_voice',**ticket))))['ok'])
            self.addCleanup(server._voice_chat.close)
            self.assertEqual(server._voice_chat.target, r.target)
            await server._voice_chat.opened.wait()
            self.assertEqual(await request(r.wrap(dict(message='测',**ticket))),'final')
            self.assertEqual(server.session.starts,1)
            self.assertEqual(server.sends, [dict(message='测',session_id=r.target)])
            forged=r.wrap(dict(message='x'))
            forged['request']['session_id']='other'
            self.assertFalse((await request(forged))['ok'])
            rooms.save(r,enabled=False)
            self.assertFalse((await request(r.wrap(dict(message='过时'))))['ok'])
            self.assertEqual(len(server.sends),1)

    async def test_queued_card_choices_do_not_merge_or_follow_a_room_switch(self):
        side = await self.create()
        p = muse_proactive.MuseProactiveReporter(self.client)
        self.send.side_effect = FileNotFoundError()
        for name in ('card-aa', 'card-bb'):
            self.assertFalse(await p.push_or_keep(name, category='card_action', source='screen',
                                                  card_summary='选择 ' + name))
        p = muse_proactive.MuseProactiveReporter(self.client)  # also exercise durable replay
        main = rooms.save(side, enabled=False)
        self.send.reset_mock()
        self.send.side_effect = self.reply
        self.assertEqual(await p.flush_late(), 0)
        self.send.assert_not_called()
        rooms.save(main, enabled=True)
        self.assertEqual(await p.flush_late(), 2)
        self.assertEqual(self.send.call_count, 2)
        for call, name, other in zip(self.send.call_args_list, ('card-aa','card-bb'), ('card-bb','card-aa')):
            req = call.args[1]['request']
            self.assertEqual(req['session_id'], side.target)
            self.assertIn(name, req['message'])
            self.assertNotIn(other, req['message'])

    async def test_queues_are_durable_and_do_not_replay_ambiguous_results(self):
        r=await self.create()
        p=muse_proactive.MuseProactiveReporter(self.client)
        self.send.side_effect=FileNotFoundError()
        await p.push_or_keep('离线',category='report')
        await p.push_or_keep('手动',category='card_action')
        self.send.side_effect=TimeoutError()
        await p.push_or_keep('结果不明',category='report')
        p=muse_proactive.MuseProactiveReporter(self.client)
        store=family.Store(self.path/'family')
        now=int(time.time())
        with store.db() as c:
            store.put(c,'settings',dict(report=True))
            store.enqueue(c,'alert','家庭',now+60,now)
        main=rooms.save(r,enabled=False)
        self.send.side_effect=self.reply
        self.assertEqual(await p.flush_late(), 1)
        req = self.send.call_args.args[1]['request']
        self.assertEqual(req['session_id'], r.reports)
        self.assertIn('离线', req['message'])
        self.assertNotIn('结果不明', req['message'])
        self.assertNotIn('手动', req['message'])
        k, item = store.outgoing(now)
        self.assertEqual(item['scope'], r.delivery_scope('report'))
        self.assertFalse(rooms.belongs(item, rooms.Route(owner='b'*64)))
        rooms.save(main, enabled=True)
        self.assertEqual(await p.flush_late(), 1)
        manual = self.send.call_args.args[1]['request']
        self.assertEqual(manual['session_id'], r.conversation)
        self.assertNotIn('结果不明', manual['message'])
        self.assertIn('手动', manual['message'])
        self.assertEqual(store.outgoing(now), (k, item))
        store.sent(k,item['token'],None,now)
        self.assertIsNone(store.outgoing(now))
        self.assertEqual(await p.flush_late(),0)


    async def test_disabled_alarm_pruned_even_offline_manual_reply_retained(self):
        await self.create()
        for cfg in (dict(enabled=False, missed_alarm=True), dict(enabled=True, missed_alarm=False)):
            rep = muse_proactive.MuseProactiveReporter(self.client)
            self.send.side_effect = FileNotFoundError()
            await rep.push_or_keep('过期提醒', category='missed_alarm')
            await rep.push_or_keep('手动回复', category='card_action')
            with patch.object(rep, '_policy_cfg', return_value=cfg), patch.object(api, 'probe_muse', return_value={}):
                await rep.poll_once()
            rep = muse_proactive.MuseProactiveReporter(self.client)
            self.assertEqual([row['category'] for row in rep._late], ['card_action'])
            self.send.side_effect = self.reply
            self.assertEqual(await rep.flush_late(), 1)

    async def test_alert_time_window_uses_local_clock_and_permissions(self):
        from datetime import datetime, timezone
        import thinksmart_tz as tz
        r = await self.create()
        now = datetime(2026, 12, 28, 23, tzinfo=timezone.utc)
        with patch.object(tz, 'local_dt', side_effect=lambda ts: datetime.fromtimestamp(ts, timezone.utc)), \
                patch.object(policy, 'is_allowed', return_value=True):
            for hour in (7, 14, 21):
                with patch.object(rooms.time, 'time', return_value=now.replace(hour=hour).timestamp()):
                    rooms.remember_report(r, str(hour), 'monitor_alert', 'id'+str(hour))
            with patch.object(rooms.time, 'time', return_value=now.timestamp()):
                self.assertEqual(rooms.lookup_report(*rooms.recall_request('今早告警有哪些'))['text'], '7')
                self.assertEqual(rooms.lookup_report(*rooms.recall_request('今晚告警有哪些'))['text'], '21')
                self.assertIsNone(rooms.lookup_report(*rooms.recall_request('昨晚告警有哪些')))

    async def test_simultaneous_flush_sends_only_once(self):
        await self.create()
        rep = muse_proactive.MuseProactiveReporter(self.client)
        self.send.side_effect = FileNotFoundError()
        await rep.push_or_keep('只补一次', category='card_action')
        async def slow(*args, **kwargs):
            await asyncio.sleep(0.01)
            return 200, {}
        with patch.object(api, 'push_report', side_effect=slow) as deliver:
            counts = await asyncio.gather(rep.flush_late(), rep.flush_late())
            self.assertEqual(sum(counts), 1)
            deliver.assert_awaited_once()

    async def test_bad_report_content_and_specific_reference(self):
        r = await self.create()
        rooms.remember_report(r, '告警', 'monitor_alert', 'm1')
        self.assertEqual(rooms.report_state(r), 'ready')
        path = rooms._report_file(r)
        path.write_text(json.dumps(dict(scope=r.delivery_scope('report'), items=[])))
        self.assertEqual(rooms.report_state(r), 'ready')
        self.assertEqual(rooms._recent(r, time.time()), [])
        path.write_text(json.dumps(dict(scope=r.delivery_scope('report'), items=[{}])))
        self.assertEqual(rooms.report_state(r), 'unknown')
        for broken in ('{', '{"scope":"other","items":[]}', '[]'):
            path.write_text(broken)
            self.assertEqual(rooms.report_state(r), 'unknown')
        self.assertEqual(rooms.recall_request('昨天早上的简报说了什么'), ('morning', 1))
        self.assertEqual(rooms.recall_request('昨晚的监控告警说了什么'), ('monitor', 1, 'pm'))
        self.assertEqual(rooms.recall_request('今天早上的任务进度是什么'), ('family_task', 0, 'am'))
        self.assertEqual(rooms.recall_request('今天的早报里提到了哪些告警'), ('morning', 0))

    async def test_two_displays_share_only_the_account_default(self):
        addresses = set()
        for n in (1, 2):
            root = self.path / str(n)
            root.mkdir()
            with patch.object(rooms, 'STATE', root/'private/room.json'), patch.object(rooms, 'OWNER', root/'owner'):
                with patch.object(Path, 'read_text', return_value=str(n)*32):
                    identity = rooms.fingerprint('same-pairing-owner')
                rooms.OWNER.write_text(identity)
                r = await self.create()
                addresses.update((r.conversation, r.reports))
                self.assertEqual((await self.action('main'))[0], 200)
                self.assertNotIn('session_id', rooms.load().wrap({'message': '主会话'})['request'])
        self.assertEqual(len(addresses), 4)
        with patch.object(Path, 'read_text', return_value='1'*32):
            self.assertNotEqual(rooms.fingerprint('first-account'), rooms.fingerprint('second-account'))

    async def test_digest_schedule_respects_phone_setting_and_category(self):
        r = await self.create()
        st = family.Store(self.path/'family')
        runtime = muse_family.FamilyRuntime(self.client, lambda: True, lambda k: k == 'home_read',
                                           None, None, None, store=st)
        now = muse_family.tz.local_now()
        local = dict(slot='morning', title='本地早报', lines=['仅桌面'])
        shared = dict(slot='evening', title='晚报', lines=['同步手机'])
        self.assertTrue(st.save_edition(local, now))
        await runtime.tick(now)
        self.assertEqual(self.send.call_count, 1)  # Only the original room verification.
        with st.db() as con:
            st.put(con, 'settings', dict(phone=True))
        self.assertTrue(st.save_edition(shared, now))
        await runtime.tick(now)
        await runtime.tick(now)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(self.send.call_args.args[1]['request']['session_id'], r.reports)
        with patch.object(policy, 'is_allowed', return_value=True):
            self.assertIsNone(rooms.lookup_report('morning'))
            self.assertIn('同步手机', rooms.lookup_report('evening')['text'])

    async def test_periodic_report_unknown_ack_survives_restart(self):
        await self.create()
        now = muse_proactive._local_now().replace(hour=1)
        self.client.display = SimpleNamespace(snapshot=lambda: {'lux': 32})
        config = dict(enabled=True, late_night_light=True)
        with patch.object(muse_proactive.MuseProactiveReporter, '_policy_cfg', return_value=config):
            p = muse_proactive.MuseProactiveReporter(self.client)
            self.send.side_effect = FileNotFoundError()
            self.assertEqual(await p.check_late_night_light(now), 0)
            self.assertEqual(await p.check_late_night_light(now), 0)
            self.assertFalse(p._sent_keys)
            self.send.side_effect = TimeoutError()
            self.assertEqual(await p.check_late_night_light(now), 0)
            self.assertEqual(len(p._sent_keys), 1)
            count = self.send.call_count
            p = muse_proactive.MuseProactiveReporter(self.client)
            self.send.side_effect = self.reply
            self.assertEqual(await p.check_late_night_light(now), 0)
            self.assertEqual(await p.check_late_night_light(now), 0)
            self.assertEqual(self.send.call_count, count)
            self.assertEqual(rooms.report_state(rooms.load()), 'waiting')

    async def test_calls_stay_local_and_report_ack_is_required(self):
        self.assertIsNone(rooms.load().reports)
        self.assertEqual(api.inbox_path(call=True), api.inbox_path())
        r = await self.create()
        self.assertEqual(r.public()['reports'], 'waiting')
        self.assertNotEqual(r.target, r.reports)
        self.assertNotIn(r.reports, json.dumps(r.public()))
        daily = api.inbox_path()
        self.assertEqual((await self.action('rename', name='屏幕'))[0], 200)
        self.assertEqual((await self.action('main'))[0], 200)
        main = rooms.load()
        self.assertIsNone(main.target)
        self.assertEqual(main.conversation, r.target)
        self.assertEqual(main.reports, r.reports)
        self.assertEqual(daily, api.inbox_path(call=True))
        self.assertNotEqual(daily, api.inbox_path())
        self.send.side_effect = lambda *args: dict(ok=True, response=dict(message_id='x', session_id=r.target))
        st, result = await api.push_report(self.client, '错误回执')
        self.assertTrue(st == 502 and result['uncertain'])
        self.assertEqual(rooms.report_state(main), 'waiting')
        self.send.side_effect = self.reply
        st, result = await api.push_report(self.client, '早上好', category='morning')
        self.assertEqual(st, 200)
        self.assertEqual(result['delivery'], 'reports')
        self.assertEqual(self.send.call_args.args[1]['request']['session_id'], r.reports)
        self.assertEqual(rooms.report_state(main), 'ready')
        self.assertEqual(api.read_inbox(), [])
        self.assertEqual(await rooms.linked_question('刚才早报说了什么'), '刚才早报说了什么')
        await api.push_report(self.client, '转告一下', category='quick_relay')
        self.assertNotIn('session_id', self.send.call_args.args[1]['request'])
        self.assertEqual((await self.action('device'))[0], 200)
        self.assertEqual(api.read_inbox(), [])

    async def test_only_daemon_owned_report_destination(self):
        r = await self.create()
        daemon = factory(FakeSDK)()
        daemon._owner = 'paired'
        request = r.report_request('【联想设备主动汇报】已完成')
        payload = request['request']
        async def send(data):
            return await daemon._local_request(json.dumps(data).encode())
        with patch.object(rooms, 'fingerprint', return_value=r.owner):
            self.assertEqual(await send(request), 'final')
            for bad in (dict(payload, wait=1), dict(payload, session_id=r.target),
                        dict(payload, message='随便说说'), dict(payload, message='【联想设备主动汇报】'+'a'*513)):
                self.assertFalse((await send(dict(request, request=bad)))['ok'])
            self.assertFalse((await send(dict(request, op='chat')))['ok'])
            rooms.save(r, enabled=False)
            self.assertFalse((await send(request))['ok'])
        self.assertEqual(daemon.sends, [payload])

    async def test_explicit_follow_up_does_not_replace_the_local_question(self):
        r = await self.create()
        with patch.object(policy, 'is_allowed', return_value=True):
            for slot, body in [('morning','晨间代号甲'),('evening','晚间代号乙'),('report_test','测试丙')]:
                self.assertEqual((await api.push_report(self.client, body, category=slot))[0], 200)
            self.assertEqual(rooms.lookup_report('latest')['text'], '晚间代号乙')
            self.assertIsNone(rooms.lookup_report('morning', 1))
            query = '今天早报里提到了什么？'
            self.assertEqual((await api.send_message(self.client, query))[0], 200)
            req = self.send.call_args.args[1]['request']
            self.assertEqual(req['session_id'], r.target)
            self.assertIn('晨间代号甲', req['message'])
            self.assertNotIn('晚间代号乙', req['message'])
            self.assertEqual([row['text'] for row in api.read_inbox()], [query, '已确认'])
            with patch.object(rooms, 'lookup_report', side_effect=AssertionError):
                for text in ('现在几点', '今天的天气预报', '帮我写一份工作汇报', '取消今天的早报',
                             '明天早报有什么', '联合早报今天有什么', '把刚才的早报发给妈妈', '昨天和今天的早报'):
                    self.assertEqual(await rooms.linked_question(text), text)
            runtime = muse_family.FamilyRuntime(self.client, lambda: True, lambda k: True, None, None, None)
            body = dict(action='last_report', query='晚报说了什么')
            result = await runtime.handle(body)
            self.assertEqual(json.loads(result.text)['report']['text'], '晚间代号乙')
            self.assertEqual((await runtime.handle(dict(body, query='生成晚报'))).status, 400)
            runtime.allowed = lambda k: False
            self.assertEqual((await runtime.handle(body)).status, 403)

    async def test_reference_permission_expiry_boundaries_and_pairing(self):
        r = await self.create()
        path = rooms._report_file(r)
        for i in range(26):
            rooms.remember_report(r, '巡检'+str(i), 'monitor_alert', str(i))
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual(len(json.loads(path.read_text())['items']), 24)
        with patch.object(policy, 'is_allowed', side_effect=lambda k: k == 'home_read'):
            self.assertIsNone(rooms.lookup_report('latest'))
        with patch.object(policy, 'is_allowed', return_value=False):
            self.assertIsNone(rooms.lookup_report('monitor'))
        with patch.object(policy, 'is_allowed', return_value=True):
            self.assertEqual(rooms.lookup_report('monitor')['text'], '巡检25')
            with patch.object(rooms.time, 'time', return_value=time.time()+49*3600):
                self.assertIsNone(rooms.lookup_report('monitor'))
            path.chmod(0o644)
            self.assertIsNone(rooms.lookup_report('monitor'))
            self.assertEqual(rooms.report_state(r), 'unknown')
            path.chmod(0o600)
            with rooms.pin():
                rooms.OWNER.write_text('b'*64)
                self.assertIsNone(rooms.lookup_report('monitor'))
            self.assertEqual((await self.action('reset'))[0], 200)
            second = await self.create()
            self.assertNotEqual(second.reports, r.reports)
            self.assertIsNone(rooms.lookup_report('latest'))


if __name__ == '__main__':
    unittest.main()

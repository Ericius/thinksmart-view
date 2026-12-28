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
from unittest.mock import AsyncMock, patch
import uuid

device = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(device / 'system/bin'), str(device / 'xiaozhi-client'), str(device / 'tests')]
import thinksmart_muse_rooms as rooms
import thinksmart_muse_family as family
from thinksmart_client import muse_api as api, muse_voice, muse_proactive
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
        return dict(ok=True, response=dict(message_id='m', session_id=r.candidate), reply='已确认')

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
        self.assertEqual(result['message_id'], 'm')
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

    async def test_queues_are_durable_and_do_not_replay_ambiguous_results(self):
        r=await self.create()
        p=muse_proactive.MuseProactiveReporter(self.client)
        self.send.side_effect=FileNotFoundError()
        await p.push_or_keep('离线',category='report')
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
        self.assertEqual(await p.flush_late(),0)
        self.assertIsNone(store.outgoing(now))
        rooms.save(main,enabled=True)
        self.assertEqual(await p.flush_late(),1)
        self.assertNotIn('结果不明',self.send.call_args.args[1]['request']['message'])
        k,item=store.outgoing(now)
        store.sent(k,item['token'],None,now)
        self.assertIsNone(store.outgoing(now))
        self.assertEqual(await p.flush_late(),0)


if __name__ == '__main__':
    unittest.main()

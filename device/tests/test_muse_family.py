"""Offline tests with disposable DB, documents, policy, inbox and clock. Never contact a user."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import json
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

DEVICE = Path(__file__).resolve().parents[1]
REPO = (DEVICE / 'system/bin/thinksmart_muse_family.py').is_file()
BIN = DEVICE / 'system/bin' if REPO else Path('/usr/local/bin')
CLIENT = DEVICE / 'xiaozhi-client' if REPO else Path('/opt/thinksmart/client/current')
sys.path[:0] = [str(BIN), str(CLIENT)]
import thinksmart_muse_family as f
import thinksmart_muse_library as lib
import thinksmart_muse_storage as ws
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from thinksmart_client import muse_hook_handlers as hooks
from thinksmart_client import muse_api

NOW = datetime(2026, 12, 24, 8, tzinfo=timezone.utc)
CREATE = dict(action='create', request_id='req1', title='周五研学', items=['水壶', '学生证'])


def pdf():
    chunks = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Count 1 /Kids [3 0 R] >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    stream = b'BT /F1 16 Tf 20 150 Td (Family library sample) Tj ET'
    chunks.append(b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream')
    data = b'%PDF-1.4\n'
    offsets = []
    for i, chunk in enumerate(chunks):
        offsets.append(len(data))
        data += b'%d 0 obj\n' % (i + 1) + chunk + b'\nendobj\n'
    at = len(data)
    data += b'xref\n0 6\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % i for i in offsets)
    return data + b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % at


class Base:
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.object(f, 'ROOT', self.root / 'db'))
        self.enterContext(
            mock.patch.multiple(ws, CONFIG=self.root / 'config', LOCAL_ROOT=self.root / 'workspace')
        )
        self.st = f.Store()
        self.cfg = dict(morning_on=True, evening_on=True, sections=['tasks', 'weather'])
        self.st.configure(self.cfg, ('local', 'local'))


class Tasks(Base, unittest.TestCase):
    def test_idempotent_change_and_reboot(self):
        task, created = self.st.change(CREATE)
        self.assertTrue(created)
        self.assertFalse(f.Store().change(CREATE)[1])
        self.assertRaises(f.FamilyError, self.st.change, dict(CREATE, title='duplicate'))
        change = dict(action='set', id=task['id'], version=1, item_id=task['items'][0]['id'], done=True)
        done = self.st.change(change)[0]
        self.assertRaises(f.FamilyError, self.st.change, change)
        append = dict(
            action='append', id=task['id'], version=done['version'], items=['签字回执'], request_id='add'
        )
        updated = self.st.change(append)[0]
        self.assertFalse(self.st.change(append)[1])
        self.assertEqual(len(updated['items']), 3)
        self.assertTrue(f.Store().tasks()[0]['items'][0]['done'])
        self.assertEqual(updated['items'][0]['id'], task['items'][0]['id'])
        self.st.change(dict(change, version=updated['version'], done=False))
        self.assertNotIn('已完成', f.summary(self.st.tasks()[0]))

    def test_title_edit_keeps_existing_reminder(self):
        due = NOW.strftime('%Y-%m-%d %H:%M')
        task, _ = self.st.change(dict(CREATE, due=due))
        self.st.change(dict(action='snooze', id=task['id'], version=1, minutes=15), NOW.timestamp())
        self.st.change(dict(action='update', id=task['id'], version=2, due=due, title='改名'))
        self.assertFalse(self.st.reminders(NOW))
        self.assertEqual(len(self.st.reminders(NOW + timedelta(minutes=15))), 1)
        self.st.change(dict(action='update', id=task['id'], version=3, due=due, who='小明'))
        self.assertFalse(self.st.reminders(NOW + timedelta(minutes=16)))

    def test_explicit_pin_wins_over_automatic_pin(self):
        self.st.change(dict(CREATE, due='2026-12-24 09:30'))
        task, _ = self.st.change(dict(CREATE, request_id='other', pinned=False))
        self.st.change(dict(action='update', id=task['id'], version=1, pinned=True))
        self.assertEqual(self.st.tasks()[0]['id'], task['id'])
        self.assertEqual(self.st.tasks()[1]['due'], '2026-12-24 09:30')

    def test_deadline_snooze_and_history(self):
        t = self.st.change(dict(CREATE, due='2026-12-24 08:00'))[0]
        self.st.change(dict(action='snooze', id=t['id'], version=1, minutes=15), NOW.timestamp())
        self.assertFalse(self.st.reminders(NOW))
        self.assertEqual(len(self.st.reminders(NOW + timedelta(minutes=15))), 1)
        self.assertFalse(f.Store().reminders(NOW + timedelta(minutes=16)))
        for i, act in enumerate(['complete', 'restore', 'cancel', 'restore'], 2):
            self.st.change(dict(action=act, id=t['id'], version=i))
            self.assertEqual(len(self.st.tasks()), int(act == 'restore'))
            self.assertEqual(len(self.st.tasks(True)), 1)

    def test_profiles(self):
        self.assertEqual((f.DEFAULT['morning'], f.DEFAULT['evening']), ('08:00', '21:00'))
        self.assertFalse(
            any(f.DEFAULT[k] for k in ['morning_on', 'evening_on', 'speak', 'phone', 'library', 'cloud'])
        )
        for patch in [
            dict(morning='25:00'),
            dict(evening='08:00'),
            dict(sections=[]),
            dict(folder='../secret'),
            dict(folder=''),
            dict(library='yes'),
            dict(library_mode='remote'),
            dict(library=True, library_mode='nas'),
            dict(news_url='http://a'),
        ]:
            self.assertRaises(f.FamilyError, self.st.configure, patch, ('local', 'local'))
        self.assertRaises(f.FamilyError, self.st.change, dict(CREATE, due='00:00'))
        self.assertRaises(f.FamilyError, self.st.change, dict(CREATE, items=['x', 'x']))

    def test_two_stores_and_no_nas(self):
        with mock.patch.object(ws, '_connect', side_effect=AssertionError):
            self.st.change(CREATE)
            other = f.Store(self.root / 'other')
            self.assertFalse(other.tasks())
            self.assertFalse(other.settings()['morning_on'])
            self.assertFalse(self.st.scheduled(self.st.settings(), NOW.replace(hour=7, minute=59)))
            self.assertEqual(self.st.scheduled(self.st.settings(), NOW), 'morning')
            self.assertFalse(self.st.scheduled(self.st.settings(), NOW.replace(hour=8, minute=50)))

    def test_outbox_latest_expiry_and_no_silent_retry(self):
        self.st.configure(dict(report=True), ('local', 'local'))
        t = self.st.change(CREATE, 10)[0]
        k, v = self.st.outgoing(23)
        self.st.change(dict(action='complete', id=t['id'], version=1), 24)
        self.st.sent(k, v['token'], True, 25)
        self.assertFalse(self.st.outgoing(26))
        k, v = self.st.outgoing(40)
        self.assertIn('已完成', v['text'])
        self.st.sent(k, v['token'], False, 41)
        self.assertFalse(self.st.outgoing(42))
        self.assertFalse(self.st.outgoing(90000))

    def test_brief_sections_and_remaining_only(self):
        cfg = dict(f.DEFAULT, sections=list(f.SECTIONS))
        t = self.st.change(CREATE)[0]
        t['items'][0]['done'] = True
        raw = dict(
            weather=dict(daily=[dict(date='2026-12-25', text='小雨', min='10', max='16')]),
            messages=dict(unread=1, recent=[{'text': 'private text'}]),
            schedules=dict(kids=[dict(name='小明', tomorrow_subjects=['科学'])]),
            checkins=dict(total=3, done=2),
            alarms=dict(items=[dict(when='06:45')]),
        )
        out = f.edition('evening', NOW, cfg, [t], raw, health='服务器 1 台离线', news=['新闻'])
        text = ' '.join(out['lines'])
        for x in ['带伞', '学生证', '科学', '2/3', '06:45', '未读', '离线', '新闻']:
            self.assertIn(x, text)
        for x in ['水壶', 'private text']:
            self.assertNotIn(x, text)


class Library(Base, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.docs = ws.LOCAL_ROOT / '知识库'
        self.docs.mkdir(parents=True)
        self.st.configure(dict(library=True), lib.binding())
        self.read = lambda _cfg, tags: lib.scan_files(ws.Files(ws.LOCAL_ROOT), '知识库', tags)

    def sync(self):
        return lib.refresh(self.st, reader=self.read)

    def test_page_source_scope_and_incremental_updates(self):
        (self.docs / 'doc.pdf').write_bytes(pdf())
        p = self.docs / '学习.md'
        p.write_text('研学\n07:40 在东门集合')
        (ws.LOCAL_ROOT / 'private.txt').write_text('private outside')
        (self.docs / 'skip.txt').symlink_to(ws.LOCAL_ROOT / 'private.txt')
        (self.docs / 'scan.pdf').write_bytes(b'invalid')
        self.assertEqual(self.sync()['count'], 2)
        with mock.patch.object(lib, 'extract', side_effect=AssertionError):
            self.assertEqual(self.sync()['changed'], 0)
        self.assertFalse(lib.search(self.st, 'private'))
        r = lib.search(self.st, 'library')[0]
        self.assertEqual((r['page'], r['unit']), (1, '页'))
        self.assertIn('library', lib.search(self.st, '', tag=r['tag'], page=1)[0]['text'])
        self.assertEqual(lib.search(self.st, '几点集合')[0]['page'], 2)
        self.assertRaises(f.FamilyError, lib.search, self.st, '集合', cloud=True)
        p.write_text('集体出发改到 09:00')
        self.assertEqual(self.sync()['changed'], 1)
        self.assertFalse(lib.search(self.st, '集合'))
        p.unlink()
        self.sync()
        self.assertFalse(lib.search(self.st, '出发'))

    def test_offline_revocation_and_stale_index(self):
        (self.docs / 'a.txt').write_text('保修凭证')
        self.sync()
        self.assertTrue(lib.search(self.st, '保修'))
        with self.assertRaises(f.FamilyError):
            lib.refresh(self.st, reader=mock.Mock(side_effect=OSError()))
        self.assertRaises(f.FamilyError, lib.search, self.st, '保修')
        self.sync()
        with mock.patch.object(lib, 'binding', return_value=('nas', 'changed')):
            self.assertRaises(f.FamilyError, lib.search, self.st, '保修')
        self.assertTrue(self.st.settings()['library'])
        self.assertEqual(self.st.settings()['source'], 'nas')
        self.assertTrue(self.st.library_info()['queued'])
        with self.st.db() as c:
            self.assertEqual(c.execute('select count(*) from docs').fetchone()[0], 0)

    def test_independent_modes_and_grant_changes(self):
        (self.docs / 'one.txt').write_text('本机专属')
        self.sync()
        self.st.configure({'cloud': True}, lib.binding())
        self.assertEqual(self.st.settings()['library_mode'], 'auto')
        self.assertEqual(lib.binding(), ('local', 'local'))
        with mock.patch.object(ws, '_load', return_value={'revision': 'r1', 'default': 'local'}):
            self.assertEqual(lib.binding(), ('nas', 'r1'))
            self.assertEqual(lib.binding('local'), ('local', 'local'))
            self.assertEqual(lib.binding('nas'), ('nas', 'r1'))
            cfg = lib.reconcile(self.st)
            self.assertTrue(cfg['library'])
            self.assertFalse(cfg['cloud'])
            self.assertEqual(cfg['source'], 'nas')
            self.assertRaises(f.FamilyError, lib.search, self.st, '本机专属')
            self.assertRaises(f.FamilyError, lib.refresh, self.st, reader=mock.Mock(side_effect=OSError()))
            self.assertEqual(self.st.settings()['source'], 'nas')
        cfg = lib.reconcile(self.st)
        self.assertEqual(cfg['source'], 'local')
        self.assertTrue(cfg['library'])
        self.st.configure({'library_mode': 'local'}, lib.binding('local'))
        self.sync()
        with mock.patch.object(ws, '_load', return_value={'revision': 'r2', 'default': 'nas'}):
            cfg = lib.reconcile(self.st)
            self.assertEqual(cfg['source'], 'local')
            self.assertTrue(lib.search(self.st, '本机专属'))
            self.st.configure({'library_mode': 'nas'}, lib.binding('nas'))
        self.assertFalse(lib.reconcile(self.st)['library'])

    def test_default_change_keeps_current_nas_scope(self):
        self.st.configure({'library_mode': 'auto', 'library': True}, ('nas', 'r1'))
        self.st.configure({'cloud': True}, ('nas', 'r1'))
        with mock.patch.object(ws, '_load', return_value={'default': 'local', 'revision': 'r2'}):
            cfg = lib.reconcile(self.st, previous_default_revision='r1')
            self.assertEqual((cfg['source'], cfg['revision']), ('nas', 'r2'))
            self.assertTrue(cfg['cloud'])
        self.assertFalse(lib.reconcile(self.st)['cloud'])

    def test_no_results_after_removal_while_indexing(self):
        def swap(cfg, tags):
            self.st.revoke()
            return self.read(cfg, tags)

        with self.assertRaises(f.FamilyError):
            lib.refresh(self.st, reader=swap)
        self.assertFalse(self.st.settings()['library'])

    def test_rss_feed(self):
        with (
            mock.patch('socket.getaddrinfo', return_value=[(2, 1, 6, '', ('8.8.8.8', 443))]),
            mock.patch('http.client.HTTPSConnection') as get,
        ):
            reply = get.return_value.getresponse.return_value.__enter__.return_value
            reply.status = 200
            reply.read.return_value = b'<feed><entry><title>Sample</title></entry></feed>'
            self.assertEqual(lib.news('https://example.org/news'), ['Sample'])
            reply.status = 302
            self.assertRaises(f.FamilyError, lib.news, 'https://example.org/news')


class Service(Base, unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.perms = {'home_read', 'home_write', 'notify_card', 'storage_read'}
        self.light = True
        self.client = SimpleNamespace(
            screen=mock.Mock(),
            screen_phase='awake',
            events=mock.Mock(),
            display=SimpleNamespace(snapshot=lambda: dict(screen_on=self.light)),
        )
        self.policy = SimpleNamespace(
            is_allowed=self.perms.__contains__,
            evaluate_dnd=lambda *a, **kw: dict(silent=True, in_window=True),
            sanitize_card=lambda x: dict(x),
        )
        self.inbox = []

        def append(x):
            self.inbox.append(x)
            return dict(x, id=str(len(self.inbox)))

        self.enterContext(mock.patch.object(muse_api, 'append_inbox', side_effect=append))
        self.push = self.enterContext(mock.patch.object(muse_api, 'push_report', new_callable=mock.AsyncMock))
        hook = web.Application(client_max_size=65536)
        self.runtime = hooks.register_hook_routes(
            hook,
            self.client,
            get_plugins=lambda: SimpleNamespace(is_plugin_enabled=lambda x: x == 'muse'),
            get_policy=lambda: self.policy,
            create_alarm_fn=None,
        )
        self.runtime.collect = mock.AsyncMock(return_value=web.json_response({'brief': {}}))
        self.http = TestClient(TestServer(hook))
        await self.http.start_server()
        self.addAsyncCleanup(self.http.close)

    async def post(self, p):
        resp = await self.http.post('/family', json=p)
        return resp.status, await resp.json()

    async def test_cloud_and_screen_permission(self):
        status, created = await self.post(CREATE)
        self.assertEqual(status, 200, created)
        self.assertTrue(created['popup_queued'])
        self.assertFalse((await self.post(CREATE))[1]['changed'])
        self.assertEqual(len(self.inbox), 1)
        self.perms.remove('home_write')
        self.assertEqual((await self.post(CREATE))[0], 403)
        self.assertEqual((await self.post(dict(action='search', query='明天')))[0], 403)
        self.assertEqual((await self.post(dict(action='list')))[0], 200)
        self.perms.remove('home_read')
        self.assertEqual((await self.post(dict(action='list')))[0], 403)

    async def test_twice_per_day_and_silent_screen(self):
        self.st.change(CREATE)
        for moment in (NOW, NOW, NOW.replace(hour=9), NOW.replace(hour=21), NOW.replace(hour=21)):
            self.light = moment.hour == 8
            await self.runtime.tick(moment)
        self.assertEqual(len(self.inbox), 2)
        self.assertEqual(self.client.events.publish.call_count, 1)
        self.assertTrue(self.inbox[0]['card']['silent_popup'])
        self.assertFalse(self.inbox[1]['card'].get('silent_popup'))
        self.client.screen.poke.assert_not_called()
        self.push.assert_not_called()
        self.assertEqual(len(f.Store().recent()['editions']), 2)
        self.assertEqual((await self.post({'action': 'brief', 'slot': 'morning'}))[0], 200)
        self.assertEqual(len(self.inbox), 2)

    async def test_burst_of_due_reminders(self):
        when = NOW.replace(hour=12)
        for n in range(8):
            self.st.change(dict(CREATE, title='清单号'+str(n), request_id='id'+str(n), due='2026-12-24 12:00'))
        for n in range(4):
            await self.runtime.tick(when + timedelta(seconds=20*n))
        lines = ''.join(x['card']['body'] for x in self.inbox)
        self.assertEqual([lines.count('清单号'+str(n)) for n in range(8)], [1]*8)

    async def test_failed_reminder_is_retried(self):
        self.st.change(dict(CREATE, due='2026-12-24 12:00'))
        moment = NOW.replace(hour=12)
        with mock.patch.object(self.runtime, 'present', return_value={'logged': False}):
            await self.runtime.tick(moment)
        await self.runtime.tick(moment + timedelta(seconds=20))
        await self.runtime.tick(moment + timedelta(seconds=40))
        self.assertEqual(len(self.inbox), 1)

    async def test_failed_digest_card_does_not_lose_edition(self):
        with mock.patch.object(self.runtime, 'present', return_value={}):
            await self.runtime.tick(NOW)
        await self.runtime.tick(NOW + timedelta(seconds=20))
        await self.runtime.tick(NOW + timedelta(seconds=40))
        self.assertEqual(len(self.inbox), 1)
        self.assertEqual(len(self.st.recent()['editions']), 1)

    async def test_queued_scan_bypasses_short_cache(self):
        self.st.configure({'library':True}, lib.binding())
        self.runtime.last_scan = time.monotonic()
        self.st.request_scan()
        with mock.patch.object(lib, 'refresh', return_value={'count':1}) as refresh:
            result = await self.runtime.scan()
            refresh.assert_called_once()
            self.assertEqual(result['count'], 1)

    async def test_task_rescheduled_during_delivery(self):
        task, _ = self.st.change(dict(CREATE, due='2026-12-24 12:00'))
        moment = NOW.replace(hour=12)
        async def replan(*args, **kwargs):
            self.st.change(dict(action='snooze', id=task['id'], version=1, minutes=15), moment.timestamp())
            return {'logged': True}
        with mock.patch.object(self.runtime, 'present', side_effect=replan):
            await self.runtime.tick(moment)
        self.assertFalse(self.st.reminders(moment + timedelta(minutes=14)))
        self.assertEqual(len(self.st.reminders(moment + timedelta(minutes=15))), 1)

    async def test_explicit_pin_and_unpinned_tasks_sorted_by_date(self):
        self.st.change(dict(CREATE, pinned=True))
        self.st.change(dict(CREATE, request_id='day3', due='2026-12-27 08:00', pinned=False))
        self.st.change(dict(CREATE, request_id='day2', due='2026-12-26 08:00', pinned=False))
        rows = self.st.tasks()
        reply = await self.runtime.handle({'action': 'pin'}, screen=True)
        self.assertEqual(json.loads(reply.text)['pin']['id'], rows[0]['id'])
        self.assertEqual([r['due'] for r in rows], ['', '2026-12-26 08:00', '2026-12-27 08:00'])

    async def test_busy_delays_without_duplicate(self):
        self.client.ring = True
        await self.runtime.tick(NOW)
        self.assertFalse(self.inbox)
        self.client.ring = False
        await self.runtime.tick(NOW + timedelta(minutes=1))
        await self.runtime.tick(NOW + timedelta(minutes=2))
        self.assertEqual(len(self.inbox), 1)

    async def test_notice_to_evening_and_next_morning_offline(self):
        import thinksmart_muse_policy as policy

        self.policy.sanitize_card = policy.sanitize_card
        docs = ws.LOCAL_ROOT / '知识库'
        docs.mkdir(parents=True)
        (docs / '活动.md').write_text('集合安排\n水壶、学生证、午餐')
        self.st.configure(dict(library=True, sections=['tasks']), lib.binding())
        lib.refresh(
            self.st, reader=lambda cfg, tags: lib.scan_files(ws.Files(ws.LOCAL_ROOT), cfg['folder'], tags)
        )
        self.runtime.last_scan = time.monotonic()

        async def screen(action, **args):
            res = await self.runtime.handle(dict(action=action, **args), screen=True)
            self.assertEqual(res.status, 200)
            return json.loads(res.body)

        hit = (await screen('search', query='水壶'))['hits'][0]
        source = (await screen('source', tag=hit['tag'], page=hit['page']))['hits'][0]
        self.assertEqual(source['page'], 2)
        self.assertEqual(self.st.tasks(), [])
        task = (
            await screen('create', title='明日活动', items=source['text'].split('、'), request_id='confirm')
        )['task']

        async def check_item(t, index):
            result = await screen(
                'set', id=t['id'], version=t['version'], item_id=t['items'][index]['id'], done=True
            )
            return result['task']

        task = await check_item(task, 0)
        self.assertEqual((await screen('pin'))['pin']['done'], 1)
        evening = NOW.replace(hour=21)
        await self.runtime.tick(evening)
        self.assertEqual(len(self.inbox), 1)
        before = self.inbox[0]['card']['body']
        self.assertIn('学生证', before)
        self.assertNotIn('水壶', before)
        task = await check_item(task, 1)
        self.runtime.store = f.Store()
        await self.runtime.tick(evening + timedelta(minutes=2))
        await self.runtime.tick(NOW + timedelta(days=1))
        self.assertEqual(len(self.inbox), 2)
        after = self.inbox[1]['card']['body']
        self.assertNotIn('学生证', after)
        self.assertIn('午餐', after)
        self.assertNotIn('活动.md', after)
        self.assertEqual(len(self.st.recent()['editions']), 2)
        await check_item(task, 2)
        self.assertIsNone((await screen('pin'))['pin'])
        self.push.assert_not_called()
        self.client.screen.poke.assert_not_called()

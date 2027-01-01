"""No SDK, Internet or device state needed for the draft/preview boundary."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE/'system/bin') if (HERE/'system/bin').is_dir() else '/usr/local/bin')
import thinksmart_muse_saver as saver


class Design(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name)/'local'/'design.json'
        self.owner = 'paired-one'
        self.now = 1900000000
        self.start = [
            patch.object(saver, 'STATE', self.file),
            patch.object(saver, '_binding', side_effect=lambda: self.owner),
            patch.object(saver, 'time', **{'time.side_effect':lambda: self.now}),
        ]
        for p in self.start:
            p.start()
            self.addCleanup(p.stop)

    def read(self):
        return saver.transact({'action':'read'})

    def change(self, action, rev=None):
        return saver.transact({'action':action, 'rev':rev or self.read()['rev']})

    def phone(self, **cfg):
        return saver.transact(dict({'version':1, 'target':self.target}, **cfg), phone=True)

    def enable(self):
        self.target = self.change('enable')['target']
        self.assertRegex(self.target, r'^M[A-F0-9]{6}$')

    def test_permission_target_epoch_and_undo(self):
        self.assertFalse(self.read()['target'])
        self.target = 'M123ABC'
        with self.assertRaises(saver.Rejected):
            self.phone()
        self.assertFalse(self.file.exists())
        self.enable()
        with self.assertRaises(saver.Rejected):
            self.phone(target='wrong')
        rep = self.phone(note='欣赏星空')
        self.assertEqual(set(rep), {'ok','pending','message'})
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.file.parent.stat().st_mode & 0o777, 0o700)
        a = self.read()
        self.assertIsNone(a['current'])
        self.assertEqual(a['draft']['details'], 'date,weather,note')
        self.assertEqual(self.change('accept')['current'], a['draft'])
        self.assertIsNone(self.change('undo')['current'])
        self.assertEqual(self.change('undo')['current'], a['draft'])
        self.assertEqual(self.change('disable')['current'], a['draft'])
        with self.assertRaises(saver.Rejected):
            self.phone()
        self.assertIsNone(self.change('reset')['current'])
        old = self.target
        self.enable()
        self.assertNotEqual(self.target, old)
        self.phone()
        self.assertIsNone(self.change('disable')['draft'])
        self.enable()
        self.phone()
        self.owner = 'same-account-new-pairing'
        self.assertFalse(self.read()['target'])
        self.assertIsNone(self.read()['draft'])
        with self.assertRaises(saver.Rejected):
            self.phone()
        self.owner = ''
        self.assertFalse(self.read()['paired'])
        with self.assertRaises(saver.Rejected):
            self.change('enable', 'x')

    def test_expires_and_clock_rollback(self):
        self.enable()
        self.phone()
        r = self.read()
        self.now += saver.TTL - 1
        self.phone()
        self.assertEqual(self.read(), r)
        self.now += 1
        with self.assertRaises(saver.Rejected):
            self.change('accept',r['rev'])
        self.assertIsNone(self.read()['draft'])
        self.phone()
        self.now -= 1
        self.assertIsNone(self.read()['draft'])

    def test_duplicates_superseded_confirm_race(self):
        self.enable()
        self.phone(scene='sea')
        a = self.read()
        self.phone(scene='sea')
        self.assertEqual(a,self.read())
        with self.assertRaises(saver.Rejected) as err:
            self.phone(scene='orbit')
        self.assertEqual(err.exception.status,429)
        self.now += 6
        self.phone(scene='orbit')
        with self.assertRaises(saver.Rejected) as err:
            self.change('accept',a['rev'])
        self.assertEqual(err.exception.status,409)
        b = self.read()
        def apply(_):
            try:
                self.change('accept', b['rev'])
                return True
            except saver.Rejected:
                return False
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(apply, range(4))),1)
        self.assertEqual(self.read()['current']['scene'],'orbit')
        self.assertEqual(saver.transact({'action':'live'}),{'ok':True,'current':b['draft']})
        self.now += 6
        self.phone(scene='ridge')
        self.assertEqual(self.change('discard')['current'],b['draft'])

    def test_reject_unknown_or_active_content(self):
        self.enable()
        original = self.file.read_bytes()
        for bad in ({'style':'flip'}, {'action':'accept'}, {'slot':'photo'}, {'rev':'x'}, {'power':'on'},
                    {'brightness':10}, {'scene':'classic'}, {'svg':'x'}, {'layout':'left;'}, {'version':True},
                    {'version':2}, {'motion':1}, {'image':'x'}, {'url':'x'}, {'face':[]}, {'note':None},
                    {'details':'date,date'}, {'details':'messages'}, {'details':'note'}, {'palette':{}},
                    *({'note':x} for x in ('天'*33,'a\nb','\u202eb','＜img＞','/etc/shadow','<script>',
                                            'https://a','www.a.com','data:text','javascript:alert(1)'))):
            with self.subTest(bad=bad), self.assertRaises(saver.Rejected):
                self.phone(**bad)
        self.assertEqual(original,self.file.read_bytes())
        with self.assertRaises(saver.Rejected):
            self.change('apply')
        self.file.write_text('{}')
        self.assertFalse(self.read()['target'])
        self.file.unlink()
        self.file.symlink_to(self.file.parent/'missing')
        with self.assertRaises(OSError):
            self.read()

    async def test_channels(self):
        self.enable()
        on = True
        app, hook = web.Application(), web.Application()
        saver.register(app, lambda:on)
        saver.register(hook, lambda:on, phone=True)
        async with TestClient(TestServer(app)) as ui, TestClient(TestServer(hook)) as phone:
            u, p = '/api/muse/saver','/saver/design'
            h = {'Origin':str(ui.make_url('/')).rstrip('/'),'X-TS-Saver':'1'}
            read = {'action':'read'}
            new = {'target':self.target,'version':1}
            self.assertEqual((await phone.post(u,json=read)).status,404)
            self.assertEqual((await ui.post(p,json=new)).status,404)
            self.assertEqual((await ui.post(u,json=read)).status,403)
            for hh in ({'Origin':'http://outside.invalid'},{'Sec-Fetch-Site':'cross-site'},{'X-TS-Saver':'0'}):
                self.assertEqual((await ui.post(u,json=read,headers=h|hh)).status,403)
            self.assertEqual((await ui.post(u,json=new,headers=h)).status,400)
            self.assertEqual((await phone.post(p,json=new|read)).status,400)
            for v in ('{"a":1,"a":2}', 'a'*2049, '[]'):
                self.assertEqual((await phone.post(p,data=v,headers={'Content-Type':'application/json'})).status,400)
            self.assertTrue((await (await phone.post(p,json=new)).json())['pending'])
            r = await ui.post(u,json=read,headers=h)
            self.assertEqual(r.headers['Cache-Control'],'no-store')
            self.assertEqual((await r.json())['draft']['scene'],'stars')
            on = False
            self.assertEqual((await phone.post(p,json=new)).status,403)
            self.assertEqual((await ui.post(u,json=read,headers=h)).status,403)

    def test_command_contract(self):
        root = HERE/'configs' if (HERE/'configs').is_dir() else Path('/')
        item = json.loads((root/'etc/musegadget/commands.d/thinksmart.saver.design.json').read_text())
        self.assertEqual(item['exec'][-1],'saver_design')
        self.assertEqual(set(item['required']),{'version','target'})
        self.assertEqual(set(item['optional']),saver._KEYS-{'version'})


    async def test_admin_needs_login_and_forwards_only_to_client(self):
        import aiohttp
        from types import SimpleNamespace
        core = web.Application()
        saver.register(core,lambda: True)
        admin = web.Application()

        async def body(req, limit):
            self.assertLessEqual(req.content_length,limit)
            return await req.json()

        password = False
        auth = SimpleNamespace(record=lambda: password, check=lambda v: v == 'valid')
        async with TestServer(core) as server, aiohttp.ClientSession() as sess:
            saver.register_admin(admin, SimpleNamespace(auth=auth,sess=sess), str(server.make_url('/')).rstrip('/'),
                                 'cookie',lambda msg,code:web.HTTPForbidden(),body)
            async with TestClient(TestServer(admin)) as ui:
                url = '/admin/api/muse/saver'
                h = {'X-TS-Saver':'1','Cookie':'cookie=valid'}
                q = {'action':'read'}
                self.assertEqual((await ui.post(url,json=q,headers=h)).status,403)
                password = True
                for k in h:
                    self.assertEqual((await ui.post(url,json=q,headers={k:h[k]})).status,403)
                self.assertEqual(await (await ui.post(url,json=q,headers=h)).json(),self.read())
                for file in ('muse-art.js','muse-design.js'):
                    r = await ui.get(url+'/'+file)
                    self.assertEqual(r.status,200)
                    self.assertIn('javascript',r.content_type)
                    self.assertIn('export function',await r.text())
                self.assertEqual((await ui.get(url+'/settings.html')).status,404)

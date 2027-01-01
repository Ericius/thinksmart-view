"""Offline tests. No credentials, geolocation or live taxi requests."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient

DEVICE = Path(__file__).resolve().parents[1]
REPO = (DEVICE / 'system/bin/thinksmart_didi.py').is_file()
HOME = DEVICE / 'home/web' if REPO else Path('/usr/local/share/thinksmart-home')
BIN = DEVICE / 'system/bin' if REPO else Path('/usr/local/bin')
HUB = DEVICE / 'xiaozhi-hub' if REPO else Path('/home/ubuntu/xiaozhi-hub-server')
for path in (BIN, HUB / 'main/xiaozhi-server'):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import thinksmart_plugins as registry
import thinksmart_themes as themes
import thinksmart_didi as didi
import thinksmart_didi_mcp as api
from core.agent import didi_voice as voice

KEY = 'dummy-key-for-isolated-tests'
PROFILE = dict(action='save', rev='', city='北京市', key=KEY, places=[dict(label='家', address='示例街')])
POIS = [
    dict(display_name='示例园', city='北京市', address='测试地址', location=dict(lng=116.1, lat=39.9),
         sub_poi_list=[dict(display_name='北门', location=dict(lat=39.91, lng=116.11), poi_id='n1')]),
    dict(display_name='示例站', city='北京市', location=dict(lng=116.2, lat=39.9), poi_id='s1'),
]
LINK = 'https://example.didichuxing.com/ride?dummy=1&notebook=test'
SEARCH = dict(content=[dict(type='text', text=json.dumps(POIS))])
FARES = dict(structuredContent=dict(items=[
    dict(productName='快车', priceText='30元', productCategory=3),
    dict(productName='优享', priceText='42元', productCategory=5)]))


class Config(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / 'didi.json'

    def test_no_initial_files_and_private_save(self):
        self.assertFalse(didi.settings(self.root)['configured'])
        self.assertFalse(self.file.exists())
        cfg = didi.settings(self.root, PROFILE)
        self.assertTrue(cfg['configured'])
        self.assertNotIn(KEY, str(cfg))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.assertEqual(cfg['places'][0]['city'], '北京市')
        newer = didi.settings(self.root, dict(PROFILE, key='', rev=cfg['rev']))
        self.assertEqual(json.loads(self.file.read_bytes())['key'], KEY)
        with self.assertRaises(didi.BadInput):
            didi.settings(self.root, dict(action='clear', rev=cfg['rev']))
        didi.settings(self.root, dict(action='clear', rev=newer['rev']))
        self.assertFalse(self.file.exists())

    def test_invalid_config_and_duplicate_labels(self):
        for changes in (dict(places=PROFILE['places'] * 2), dict(city=''), dict(key='https://example.invalid/'),
                        dict(key='wrong key value'), dict(places=['bad']), dict(places=PROFILE['places'] * 13)):
            with self.assertRaises(didi.BadInput):
                didi.settings(self.root, dict(PROFILE, **changes))
            self.assertFalse(self.file.exists())
        self.file.write_text('{}')
        self.file.chmod(0o644)
        with self.assertRaises(didi.BadInput):
            didi.settings(self.root)

    def test_default_off_no_reset_for_prior_profiles(self):
        old = self.root / 'flags.json'
        with patch.dict(os.environ, {'THINKSMART_PLUGINS_FILE':str(old)}):
            for content in ('{}', 'bad json', '{"plugins":{"toolbox":true}}', '{"didi":"true"}'):
                old.write_text(content)
                self.assertFalse(voice.enabled())
                self.assertFalse(didi._enabled())
            old.write_text('{"plugins":{"didi":true}}')
            self.assertTrue(voice.enabled())
            self.assertTrue(didi._enabled())
        self.assertEqual(registry.plugin_for_nav_page('didi'), 'didi')
        for theme in ('classic','vista','gallery','buddy','spectrum'):
            before = [k for k in themes.default_dock_order(theme) if k != 'didi']
            self.assertEqual([k for k in themes.normalize_dock_order(theme,before) if k!='didi'],before)
            self.assertIn('didi', themes.normalize_dock_order(theme,before))

    def test_explicit_ride_only(self):
        for text, result in [('从家打车去公司','家|公司'), ('请打开滴滴出行',''), ('打车去机场','|机场'),
                             ('帮我打一辆车从家到机场','家|机场'), ('给我叫个车去北京西站。','|北京西站')]:
            self.assertEqual(voice.draft(text), result, text)
        for text in ('取消滴滴订单','打车去机场怎么用','别打车去公司','今天去公司','播放嘀嘀打车','叫车去A|B','打车使用教程'):
            self.assertIsNone(voice.draft(text),text)


class Formats(unittest.IsolatedAsyncioTestCase):
    def test_points_and_prices(self):
        self.assertEqual(len(api.locations(SEARCH)),3)
        self.assertEqual(api.locations(SEARCH)[1]['city'],'北京市')
        for x in [None,False,float('inf'),float('nan'),300,'invalid']:
            item = dict(POIS[1],location=dict(lng=x,lat=1))
            self.assertFalse(api.locations(dict(structuredContent=dict(pois=[item]))))
        self.assertEqual(api.fares(FARES)[0]['category'],'3')
        self.assertEqual(api.fares(dict(content=[dict(text=json.dumps(FARES['structuredContent']))])),api.fares(FARES))
        with self.assertRaises(api.RideError):
            api.route_args(*([api.locations(SEARCH)[1]]*2),estimate=True)

    def test_only_official_links(self):
        for value in ['https://didi.cn.evil.test/a', 'http://didi.cn/a', 'https://didi.cn@evil.test/a',
                      'javascript:void(0)', 'https://example.org/', 'https://didi.cn:999/abc',
                      'https://mcp.didichuxing.com/mcp-servers?key=test']:
            with self.assertRaises(api.RideError):
                api.ride_link(dict(content=[dict(text=value)]))
        self.assertEqual(api.ride_link(dict(structuredContent=dict(appLink=LINK))), LINK)
        self.assertEqual(api.ride_link(dict(content=[dict(text='[点这里]('+LINK+')')])),LINK)

    async def test_no_order_tool(self):
        for tool in ('taxi_create_order','taxi_cancel_order','taxi_call','tools/list','untrusted'):
            with self.assertRaises(api.RideError):
                await api.call(KEY,tool,{})

    async def test_offline_rpc_and_masking(self):
        async def rpc(req):
            self.assertEqual(req.query['key'], KEY)
            msg = await req.json()
            self.assertEqual(msg['method'], 'tools/call')
            self.assertEqual(msg['params']['name'], api.SEARCH)
            case = msg['params']['arguments']['keywords']
            if case == 'ok':
                return web.json_response(dict(id=msg['id'], result=SEARCH))
            if case == 'echo':
                return web.json_response(dict(id=msg['id'], result=dict(content=[dict(text=KEY)])))
            if case == 'bad':
                return web.Response(text=KEY,status=403)
            raise web.HTTPFound('/unexpected')
        app = web.Application()
        app.router.add_post('/', rpc)
        async with TestServer(app) as server:
            with patch.object(api,'ENDPOINT',str(server.make_url('/'))):
                self.assertEqual(await api.call(KEY,api.SEARCH,dict(keywords='ok')),SEARCH)
                for case in ('echo','bad','redirect'):
                    with self.assertRaises(api.RideError) as err:
                        await api.call(KEY, api.SEARCH, dict(keywords=case))
                    self.assertNotIn(KEY,str(err.exception))
        with patch.object(api.aiohttp,'ClientSession',side_effect=asyncio.TimeoutError(KEY)):
            with self.assertRaises(api.RideError) as err:
                await api.call(KEY,api.SEARCH,{})
            self.assertNotIn(KEY,str(err.exception))

    async def test_sse_json_and_limit(self):
        class Stream:
            def __init__(self,data,stream):
                self.data=data
                self.content=self
                self.content_type='text/event-stream' if stream else 'application/json'
            async def iter_chunked(self,n):
                for i in range(0,len(self.data),15):
                    yield self.data[i:i+15]
        raw=json.dumps(dict(id=13,result=SEARCH)).encode()
        self.assertEqual(await api._read(Stream(raw,False),13),SEARCH)
        stream=b': ping\r\n\r\ndata: {"method":"ping"}\n\nevent: message\ndata: '+raw+b'\r\n\r\n'
        self.assertEqual(await api._read(Stream(stream,True),13),SEARCH)
        with self.assertRaises(api.RideError):
            await api._read(Stream(raw,False),14)
        with patch.object(api,'MAX_BYTES',40),self.assertRaises(api.RideError):
            await api._read(Stream(raw,False),13)


class Screen(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.switch=self.root/'switch.json'
        self.enterContext(patch.dict(os.environ,{'THINKSMART_PLUGINS_FILE':str(self.switch)}))
        self.mock=self.enterContext(patch.object(api,'call',new_callable=AsyncMock))
        self.panel=didi.Panel(self.root/'didi.json')
        self.addCleanup(self.panel.clear)
        self.rev=didi.settings(self.root,PROFILE)['rev']
        self.switch.write_text('{"didi":true}')
        self.session=(await self.panel.action(dict(action='open')))['session']

    async def act(self,op,**kw):
        return await self.panel.action(dict(action=op,session=self.session,**kw))

    async def test_loopback_disabled_and_admin(self):
        app=web.Application()
        async def body(req,n=4096):
            return await req.json()
        def static(name,mime,headers):
            async def send(req):
                return web.Response(body=(HOME/name).read_bytes(),content_type=mime,headers=headers)
            return send
        didi.register_home(app,self.root,static,body)
        didi.register_admin(app,self.root,body,ValueError)
        async with TestClient(TestServer(app)) as client:
            path='/api/home/didi'
            headers={'X-TS-Didi':'1','Origin':str(client.make_url('/')).rstrip('/')}
            data=dict(action='open')
            for h in [{},{'Origin':headers['Origin']},{**headers,'Origin':'https://example.org'}]:
                self.assertEqual((await client.post(path,json=data,headers=h)).status,403)
            foreign={'Host':'example.org','Origin':'http://example.org','X-TS-Didi':'1'}
            self.assertEqual((await client.post(path,json=data,headers=foreign)).status,403)
            opened=await client.post(path,json=data,headers=headers)
            self.assertEqual(opened.status,200)
            self.assertNotIn(KEY,await opened.text())
            self.assertIn('no-store',opened.headers['Cache-Control'])
            self.assertNotIn(KEY,await (await client.get('/admin/api/didi')).text())
            self.assertEqual((await client.get('/didi')).status,200)
            self.switch.write_text('{"didi":false}')
            self.assertEqual((await client.post(path,json=data,headers=headers)).status,403)
            self.assertEqual((await client.get('/didi')).status,404)
            self.mock.assert_not_called()

    async def test_minimal_orderless_route(self):
        self.mock.side_effect=[SEARCH,FARES,dict(structuredContent=dict(url=LINK))]
        pts=(await self.act('search',city='北京市',query='示例'))['points']
        self.assertNotIn('lng',str(pts))
        with self.assertRaises(didi.BadInput):
            await self.act('estimate',start='invalid',end=pts[2]['id'])
        q=await self.act('estimate',start=pts[1]['id'],end=pts[2]['id'])
        self.assertEqual(self.mock.call_args.args[2]['from_poi_id'],'n1')
        for products in ([True],[2],[0,0],['3']):
            with self.assertRaises(didi.BadInput):
                await self.act('link',quote=q['quote'],products=products)
        link=await self.act('link',quote=q['quote'],products=[1,0])
        self.assertEqual(link['link'],LINK)
        self.assertEqual(self.mock.call_args.args[2]['product_category'],'5,3')
        self.assertEqual([c.args[1] for c in self.mock.call_args_list],[api.SEARCH,api.ESTIMATE,api.LINK])
        with patch.object(didi.time,'monotonic',return_value=self.panel.expires-100),self.assertRaises(didi.BadInput):
            await self.act('link',quote=q['quote'])
        await self.act('close')
        self.assertFalse(self.panel.points)
        with self.assertRaises(didi.BadInput):
            await self.act('search',city='北京市',query='示例')

    async def test_busy_and_late_results(self):
        for event in ['change','close','disable']:
            started=asyncio.Event()
            resumed=asyncio.Event()
            async def slow(*args):
                started.set()
                await resumed.wait()
                return SEARCH
            self.mock.side_effect=slow
            self.session=(await self.panel.action(dict(action='open')))['session']
            first=asyncio.create_task(self.act('search',city='北京市',query='A'))
            await started.wait()
            with self.assertRaises(didi.BadInput):
                await self.act('search',city='北京市',query='B')
            if event=='change':
                didi.settings(self.root,dict(PROFILE,rev=self.rev,city='杭州市'))
            if event=='close':
                await self.act('close')
            if event=='disable':
                self.switch.write_text('{"didi":false}')
            resumed.set()
            with self.assertRaises(didi.BadInput):
                await first
            self.assertFalse(self.panel.points)
        self.assertEqual(self.mock.call_count,3)

    async def test_no_key_no_network(self):
        didi.settings(self.root,dict(action='clear',rev=self.rev))
        self.session=(await self.panel.action(dict(action='open')))['session']
        with self.assertRaises(didi.BadInput):
            await self.act('search',city='北京市',query='测试')
        self.mock.assert_not_called()


if __name__ == '__main__':
    unittest.main()

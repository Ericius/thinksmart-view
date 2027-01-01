"""Offline tests. No credentials, geolocation or live taxi requests."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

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

    def test_aliases_and_partial_save(self):
        for labels in (('Ｈｏｍｅ','h OME'), ('公 司','公司'), ('A｜B',)):
            places = [dict(label=v,address='示例街') for v in labels]
            with self.assertRaises(didi.BadInput):
                didi.settings(self.root,dict(PROFILE,places=places))
        cfg=didi.settings(self.root,PROFILE)
        next_cfg=didi.settings(self.root,dict(action='save',city='其他市',rev=cfg['rev']))
        self.assertEqual(next_cfg['places'],cfg['places'])
        self.assertEqual(json.loads(self.file.read_bytes())['key'],KEY)
        # A pre-upgrade conflict must be repairable through the authenticated editor.
        raw=json.loads(self.file.read_bytes())
        raw['places']=[dict(label='A|B',address='测试')]
        self.file.write_text(json.dumps(raw))
        self.assertEqual(didi.settings(self.root)['places'][0]['label'],'A|B')
        with self.assertRaises(didi.BadInput):
            didi._read(self.file)
        didi.settings(self.root,dict(PROFILE,rev=raw['rev']))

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


    def test_overheard_retractions_questions_and_drafts(self):
        for phrase in ('打车去机场，不去了','从家打车去公司要多久','打车去机场吗','打车去机场改成车站',
                       '滴滴打车去机场，算了','打车去机场先不要叫','打车去机场还是高铁站','打车去机场？',
                       '帮我从家打车去公司明天上午','请给我叫个车去医院换成机场','打车去机场有车吗',
                       '打车去机场不用了','帮我叫车去机场取消','打车去机场然后下单','先别叫车去医院',
                       '打车去机场等一下','你好帮我打车去公司','打开滴滴打车的教程','打车去Ａ｜Ｂ',
                       '打车去机场多少钱可以上车','听说他打车去了北京','帮我打车去那里','打车去机场七点半',
                       None, [], '打车去'+'路'*200):
            with self.subTest(phrase=phrase):
                self.assertIsNone(voice.draft(phrase))
        for phrase,draft in [('从家到公司打个车','家|公司'),('麻烦你帮我叫一辆车去机场','|机场'),
                             ('打车去网吧','|网吧'),('叫一辆滴滴车去机场','|机场'),('打滴滴去机场','|机场'),
                             ('从家打车去机场，大概多少钱？','家|机场'),
                             ('帮我打车，从家到公司','家|公司'),('帮我从家到公司打个车','家|公司'),
                             ('给我叫个滴滴去Ａ座','|A座'),('打车去机场吧！','|机场')]:
            self.assertEqual(voice.draft(phrase),draft,phrase)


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

    def test_gate_coordinates_are_not_mixed(self):
        pts=api.locations(SEARCH)
        self.assertIn('示例园',pts[1]['address'])
        start,end=dict(pts[1],source='a'),dict(pts[2],source='b')
        args=api.route_args(start,end,estimate=True)
        self.assertFalse(any('poi' in k for k in args))
        self.assertEqual(args['from_lng'],'116.11')
        self.assertEqual(args['from_lat'],'39.91')
        raw=api.route_args(start,end,estimate=False)
        self.assertEqual(set(raw),{'from_lat','from_lng','to_lat','to_lng'})
        self.assertTrue(all(args[k]==v for k,v in raw.items()))

    def test_indistinguishable_options_are_not_offered(self):
        station=POIS[1]
        duplicate=dict(station,location=POIS[0]['location'])
        self.assertEqual(api.locations(dict(structuredContent=dict(pois=[station,duplicate]))),[])
        distinct=dict(duplicate,address='西广场')
        self.assertEqual(len(api.locations(dict(structuredContent=dict(pois=[station,distinct])))),2)
        option=FARES['structuredContent']['items'][0]
        self.assertFalse(api.fares(dict(structuredContent=dict(items=[option,dict(option,productCategory=9)]))))

    def test_explicit_unambiguous_price_only(self):
        def parse(*rows):
            return api.fares(dict(structuredContent=dict(items=list(rows))))
        row=dict(productName='普通',productCategory=3,priceText='约21.5元')
        for val in (None,False,'','-12','暂无','约-3元','2分钟','5折','12至8元','0元','-','---',float('inf')):
            self.assertFalse(parse(dict(row,priceText=val)),val)
        for cat in ('',None,False,'1,3','x'*81,'-1'):
            self.assertFalse(parse(dict(row,productCategory=cat)))
        self.assertFalse(parse(row,dict(row,priceText='40元')))
        self.assertFalse(parse(row,dict(row,productName='其他')))
        self.assertEqual(len(parse(row,row)),1)
        for price,shown in [(28,'28元'),('约33起','约33元起'),('￥35.50','￥35.50'),('18~24元','18~24元')]:
            self.assertEqual(parse(dict(row,priceText=price))[0]['price'],shown)
        # Never mix an empty structured response with a stale text fallback.
        self.assertFalse(api.fares(dict(structuredContent=dict(items=[]),
                                        content=[dict(text=json.dumps(FARES['structuredContent']))])))

    def test_only_official_links(self):
        for value in ['https://didi.cn.evil.test/a', 'http://didi.cn/a', 'https://didi.cn@evil.test/a',
                      'javascript:void(0)', 'https://example.org/', 'https://didi.cn:999/abc',
                      'https://mcp.didichuxing.com/mcp-servers?key=test', 'diditaxi://unrelated/action',
                      'https://didi.cn/go?redirect=https%3A%2F%2Fexample.org', 'https://didi.cn/',
                      'https://didi.cn/taxi_create_order',LINK+' '+LINK+'2',LINK+' didi://order',
                      'https://example.invalid/?next='+LINK]:
            with self.assertRaises(api.RideError):
                api.ride_link(dict(content=[dict(text=value)]))
        self.assertEqual(api.ride_link(dict(structuredContent=dict(appLink=LINK))), LINK)
        self.assertEqual(api.ride_link(dict(content=[dict(text='[点这里]('+LINK+')')])),LINK)

    async def test_voice_sends_only_a_local_draft(self):
        with patch.object(voice.aiohttp,'ClientSession') as factory:
            post=MagicMock()
            factory.return_value.__aenter__.return_value.post=post
            response=post.return_value.__aenter__.return_value
            response.status=200
            response.json.return_value={'ok':True}
            self.assertIn('手机确认',await voice.show('家|公司'))
            post.assert_called_once_with('http://127.0.0.1:8090/api/navigate',
                                         json={'page':'didi','query':'家|公司'},allow_redirects=False)
            response.status=409
            self.assertIn('还没开启',await voice.show(''))
            post.side_effect=asyncio.TimeoutError()
            self.assertIn('没有叫车',await voice.show(''))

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
            if case == 'rate':
                return web.Response(status=429)
            if case == 'bad':
                return web.Response(text=KEY,status=403)
            raise web.HTTPFound('/unexpected')
        app = web.Application()
        app.router.add_post('/', rpc)
        async with TestServer(app) as server:
            with patch.object(api,'ENDPOINT',str(server.make_url('/'))):
                self.assertEqual(await api.call(KEY,api.SEARCH,dict(keywords='ok')),SEARCH)
                for case in ('echo','bad','redirect','rate'):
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
        self.seq=getattr(self,'seq',0)+1
        return await self.panel.action(dict(action=op,session=self.session,seq=self.seq,**kw))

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
        route=dict(quote=q['quote'],start=pts[1]['id'],end=pts[2]['id'])
        for products in (None,[],[True],[2],[0,0],['3'],[-1],['5,3']):
            with self.assertRaises(didi.BadInput):
                await self.act('review',**route,products=products)
        with self.assertRaises(didi.BadInput):
            await self.act('review',**dict(route,end=pts[0]['id']),products=[1])
        with self.assertRaises(didi.BadInput):
            await self.act('link',quote=q['quote'],products=[1,0])
        chosen=await self.act('review',**route,products=[1,0])
        self.assertEqual([f['price'] for f in chosen['fares']],['42元','30元'])
        self.assertEqual([p['name'] for p in chosen['stops']],['北门','示例站'])
        args=dict(quote=q['quote'],review=chosen['review'])
        with self.assertRaises(didi.BadInput):
            await self.act('link',**args,products=[0])
        link=await self.act('link',**args)
        self.assertLessEqual(link['ttl'],q['ttl'])
        await self.act('status',quote=q['quote'],code=link['code'])
        with self.assertRaises(didi.BadInput):
            await self.act('link',**args)
        self.assertEqual(link['link'],LINK)
        self.assertEqual(self.mock.call_args.args[2]['product_category'],'5,3')
        self.assertEqual([c.args[1] for c in self.mock.call_args_list],[api.SEARCH,api.ESTIMATE,api.LINK])
        with patch.object(didi.time,'monotonic',return_value=self.panel.expires-100),self.assertRaises(didi.BadInput):
            await self.act('link',quote=q['quote'])
        await self.act('close')
        self.assertFalse(self.panel.points)
        with self.assertRaises(didi.BadInput):
            await self.act('search',city='北京市',query='示例')

    async def test_address_resolution_requires_search_and_valid_id(self):
        data=await self.act('open')
        self.session=data['session']
        self.assertNotIn('示例街',str(data))
        self.assertNotIn(KEY,str(data))
        opaque=data['places'][0]['id']
        for args in (dict(place='家'),dict(place=opaque,city='其他市'),dict(place=opaque,query='另一地址')):
            with self.assertRaises(didi.BadInput):
                await self.act('search',**args)
        self.mock.assert_not_called()
        self.mock.return_value=SEARCH
        await self.act('search',place=opaque)
        self.assertEqual(self.mock.call_args.args[2]['keywords'],'示例街')
        self.session=(await self.act('open'))['session']
        with self.assertRaises(didi.BadInput):
            await self.act('search',place=opaque)
        self.assertEqual(self.mock.call_count,1)

    async def test_pin_other_stop_and_invalidate_superseded_results(self):
        self.mock.return_value=SEARCH
        first=(await self.act('search',city='甲',query='起点'))['points']
        anchor=first[0]['id']
        for _ in range(14):
            last=(await self.act('search',keep=anchor,city='乙',query='目的地'))['points']
            self.assertIn(anchor,self.panel.points)
            self.assertLessEqual(len(self.panel.points),4)
        with self.assertRaises(didi.BadInput):
            await self.act('estimate',start=anchor,end=first[2]['id'])
        self.mock.return_value=FARES
        q=await self.act('estimate',start=anchor,end=last[2]['id'])
        self.mock.return_value=SEARCH
        await self.act('search',keep=anchor,city='乙',query='改目的地')
        with self.assertRaises(didi.BadInput):
            await self.act('review',start=anchor,end=last[2]['id'],quote=q['quote'],products=[0])
        self.assertNotIn(api.LINK,[c.args[1] for c in self.mock.call_args_list])

    async def selection(self):
        self.mock.side_effect=None
        self.mock.return_value=SEARCH
        pts=(await self.act('search',city='甲',query='地点'))['points']
        stops=dict(start=pts[0]['id'],end=pts[2]['id'])
        self.mock.return_value=FARES
        q=await self.act('estimate',**stops)
        r=await self.act('review',**stops,quote=q['quote'],products=[0])
        return stops,dict(quote=q['quote'],review=r['review'])

    async def test_price_failure_never_reuses_previous_choice(self):
        stops,args=await self.selection()
        self.mock.return_value=dict(structuredContent=dict(items=[]))
        with self.assertRaises(didi.BadInput):
            await self.act('estimate',**stops)
        with self.assertRaises(didi.BadInput):
            await self.act('link',**args)
        self.assertFalse(self.panel.quote)
        self.assertNotIn(api.LINK,[c.args[1] for c in self.mock.call_args_list])

    async def test_review_changed_expired_or_left(self):
        for event in ('review','back','reset','expire','replace','edit'):
            with self.subTest(event=event):
                stops,args=await self.selection()
                if event=='review':
                    await self.act('review',quote=args['quote'],products=[1],**stops)
                elif event=='expire':
                    self.panel.deadline=0
                elif event=='replace':
                    await self.act('estimate',**stops)
                elif event=='edit':
                    self.mock.return_value=SEARCH
                    await self.act('search',city='北京',query='地址')
                else:
                    await self.act(event)
                with self.assertRaises(didi.BadInput):
                    await self.act('link',**args)
                self.assertNotIn(api.LINK,[c.args[1] for c in self.mock.call_args_list])

    async def test_out_of_order_and_overlapping_link(self):
        _,args=await self.selection()
        with self.assertRaises(didi.BadInput):
            await self.panel.action(dict(action='link',seq=self.seq-1,session=self.session,**args))
        for event in ('reset','back','close','expire'):
            if event!='reset':
                self.session=(await self.act('open'))['session']
                _,args=await self.selection()
            started,resumed=asyncio.Event(),asyncio.Event()
            async def delayed(*_):
                started.set()
                await resumed.wait()
                return dict(structuredContent=dict(url=LINK))
            self.mock.side_effect=delayed
            first=asyncio.create_task(self.act('link',**args))
            await asyncio.wait_for(started.wait(),timeout=2)
            with self.assertRaises(didi.BadInput):
                await self.act('link',**args)
            if event=='expire':
                self.panel.deadline=0
            else:
                await self.act(event)
            resumed.set()
            with self.assertRaises(didi.BadInput):
                await first
            self.assertFalse(self.panel.code)
        self.assertEqual(sum(c.args[1]==api.LINK for c in self.mock.call_args_list),4)

    async def test_error_does_not_implicitly_retry(self):
        for bad in (api.RideError('超时'),dict(structuredContent=dict(url='https://example.org/'))):
            _,args=await self.selection()
            self.mock.side_effect=[bad]
            with self.assertRaises(api.RideError):
                await self.act('link',**args)
            with self.assertRaises(didi.BadInput):
                await self.act('link',**args)
            self.assertFalse(self.panel.code)
        self.assertEqual(sum(c.args[1]==api.LINK for c in self.mock.call_args_list),2)

    async def test_code_status_local_only_and_invalidated(self):
        for event in ('back','expire','profile','disable'):
            self.session=(await self.act('open'))['session']
            _,args=await self.selection()
            self.mock.return_value=dict(structuredContent=dict(url=LINK))
            reply=await self.act('link',**args)
            info=dict(quote=args['quote'],code=reply['code'])
            n=self.mock.call_count
            for _ in range(3):
                self.assertLessEqual((await self.act('status',**info))['ttl'],120000)
            if event=='expire':
                self.panel.deadline=0
            elif event=='profile':
                didi.settings(self.root,dict(PROFILE,rev=self.rev,city='杭州市'))
            elif event=='disable':
                self.switch.write_text('{"didi":false}')
            else:
                await self.act('back')
            with self.assertRaises(didi.BadInput):
                await self.act('status',**info)
            self.assertEqual(self.mock.call_count,n)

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

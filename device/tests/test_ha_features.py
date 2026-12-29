"""End-to-end command contracts and opt-in detail reads with no external HA connection."""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parents[1] / 'system' / 'bin'
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))
import thinksmart_ha as ha
import thinksmart_ha_features as fx
import thinksmart_ha_catalog as cat


def raw(domain, state='on', **attrs):
    return dict(entity_id=domain+'.demo', state=state, attributes=attrs)


class CapabilityTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.client = ha.HomeAssistantClient(self.folder, device_cards=True)
        self.addCleanup(self.client.close)
        self.rows = [
            raw('light', supported_features=4, supported_color_modes=['color_temp','hs'],
                min_color_temp_kelvin=2100, max_color_temp_kelvin=6200, effect_list=['Warm', 'Moon']),
            raw('fan', supported_features=14, direction='reverse', oscillating=False, preset_modes=['natural','sleep']),
            raw('cover', 'open', supported_features=132, current_position=20, current_tilt_position=50),
            raw('climate', 'heat_cool', min_temp=16, max_temp=32, target_temp_low=21, target_temp_high=26,
                supported_features=534, target_temp_step=0.5, preset_modes=['eco'], swing_horizontal_modes=['left']),
            raw('media_player', 'playing', supported_features=2|4|8|16|32|2048|32768|65536|262144, media_duration=120,
                source_list=['HDMI 1','TV'], sound_mode_list=['Cinema'], is_volume_muted=False, shuffle=True),
            raw('vacuum', 'docked', supported_features=16416, fan_speed_list=['Strong']),
            raw('water_heater', 'gas', supported_features=2, operation_list=['eco','gas']),
            raw('humidifier', supported_features=1, available_modes=['auto']),
            raw('number', '1', min=0.5, max=2, step=0.25),raw('input_number', '2', min=1, max=5, step=1),
            raw('select', 'a', options=['a','b','<em>', 'reset', 'unlock']),
            raw('input_select','轻柔',options=['轻柔','标准']),
            raw('camera','idle',access_token='must-never-appear',entity_picture='/api/private'),
            raw('lock','locked',code_format='private'),raw('sensor','43',device_class='energy',state_class='total_increasing'),
        ]
        self.config = ha.save_config(self.folder, dict(url='http://ha.local:8123', token='not-a-live-token',
            entities=[r['entity_id'] for r in self.rows]), panel=True)
        self.sent=[]
        def serve(url,token,path,*,method='GET',payload=None,**kwargs):
            if method=='GET':
                self.assertEqual(path, '/api/states')
                return self.rows
            self.sent.append((path,payload))
            return [r for r in self.rows if r['entity_id']==payload['entity_id']]
        for obj, key, fn in ((self.client,'_http_json',mock.Mock(side_effect=serve)),
                             (cat,'registry',mock.Mock(return_value={})),
                             (cat,'vacuum_areas',mock.Mock(return_value={'living':'客厅'}))):
            patcher=mock.patch.object(obj,key,fn)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.status=self.client.get_status(force=True)

    def test_01_all_advertised_actions(self):
        cases = [
            ('light_kelvin',2800,'light/turn_on',{'color_temp_kelvin':2800}),
            ('light_rgb',[255,64,33],'light/turn_on',{'rgb_color':[255,64,33]}),
            ('light_effect','Moon','light/turn_on',{'effect':'Moon'}),
            ('cover_position',52,'cover/set_cover_position',{'position':52}),
            ('cover_tilt',40,'cover/set_cover_tilt_position',{'tilt_position':40}),
            ('fan_oscillate',True,'fan/oscillate',{'oscillating':True}),
            ('fan_direction','forward','fan/set_direction',{'direction':'forward'}),
            ('fan_preset','natural','fan/set_preset_mode',{'preset_mode':'natural'}),
            ('climate_range',[19.5,25],'climate/set_temperature',{'target_temp_low':19.5,'target_temp_high':25}),
            ('climate_humidity',58,'climate/set_humidity',{'humidity':58}),
            ('climate_preset','eco','climate/set_preset_mode',{'preset_mode':'eco'}),
            ('climate_swing_h','left','climate/set_swing_horizontal_mode',{'swing_horizontal_mode':'left'}),
            ('media_source','HDMI 1','media_player/select_source',{'source':'HDMI 1'}),
            ('media_sound','Cinema','media_player/select_sound_mode',{'sound_mode':'Cinema'}),
            ('media_seek',98,'media_player/media_seek',{'seek_position':98}),
            ('media_volume',0.2,'media_player/volume_set',{'volume_level':0.2}),
            ('media_mute',True,'media_player/volume_mute',{'is_volume_muted':True}),
            ('media_next',None,'media_player/media_next_track',{}),
            ('media_previous',None,'media_player/media_previous_track',{}),
            ('media_shuffle',False,'media_player/shuffle_set',{'shuffle':False}),
            ('media_repeat','all','media_player/repeat_set',{'repeat':'all'}),
            ('vacuum_power','Strong','vacuum/set_fan_speed',{'fan_speed':'Strong'}),
            ('vacuum_area','living','vacuum/clean_area',{'cleaning_area_id':['living']}),
            ('heater_mode','eco','water_heater/set_operation_mode',{'operation_mode':'eco'}),
            ('humidifier_mode','auto','humidifier/set_mode',{'mode':'auto'}),
            ('number_value',1.25,'number/set_value',{'value':1.25}),
            ('input_number_value',4,'input_number/set_value',{'value':4}),
            ('select_value','b','select/select_option',{'option':'b'}),
            ('input_select_value','标准','input_select/select_option',{'option':'标准'})]
        self.assertEqual(set(fx.RULES), {c[0] for c in cases})
        for action, option, service, fields in cases:
            eid = service.split('/')[0]+'.demo'
            with self.subTest(action=action):
                row=next(e for e in self.status['entities'] if e['entity_id']==eid)
                self.assertIn(action, row['panel_controls'])
                self.client.control(entity_id=eid,action=action,option=option)
                self.assertEqual(self.sent.pop(),('/api/services/'+service,{'entity_id':eid,**fields}))

    def test_02_limit_service_and_types(self):
        for op, v in [('light_kelvin',10), ('light_rgb',[255,-1,34]), ('light_rgb',[True,0,0]),
                      ('light_effect','user_input'),('cover_position',102), ('cover_tilt',0.4),
                      ('climate_range',[28,15]), ('climate_range',[16,16]), ('climate_range',[20.1,28]),
                      ('climate_humidity',120),('fan_direction','sideways'),('fan_oscillate',1),
                      ('media_volume',2),('media_source','script.run'),('media_seek',float('nan')),
                      ('media_seek',121), ('media_next',{'entity_id':'all'}),('number_value',1.1),
                      ('input_number_value',False),('select_value','unlock'), ('select_value','reset'),
                      ('select_value', {'target':'all'}),('vacuum_area','unmapped')]:
            with self.subTest(op=op,v=v), self.assertRaises(ValueError):
                self.client.control(entity_id=fx.RULES[op][0]+'.demo',action=op,option=v)
        for eid,op in [('number.demo','toggle'),('input_select.demo','turn_off'),
                       ('light.demo','fan_preset'),('camera.demo','turn_on'),('lock.demo','unlock'),
                       ('light.unselected','light_kelvin'),('light.demo','shell_command')]:
            with self.subTest(eid=eid,op=op), self.assertRaises(ValueError):
                self.client.control(entity_id=eid,action=op,option=3200)
        self.assertEqual(self.sent,[])

    def test_03_stale_disabled_changed_config(self):
        for change in ({'connected':False},{'stale':True}):
            with mock.patch.object(self.client,'get_status',return_value={**self.status,**change}), self.assertRaises(ValueError):
                self.client.control(entity_id='fan.demo',action='fan_oscillate',option=True)
        with mock.patch.object(self.client,'_enabled',return_value=False),self.assertRaises(ValueError):
            self.client.control(entity_id='fan.demo',action='fan_oscillate',option=True)
        def change(*args):
            ha.save_config(self.folder,{'entities':['light.demo']})
            return {'living':'客厅'}
        with mock.patch.object(cat,'vacuum_areas',side_effect=change),self.assertRaises(ValueError):
            self.client.control(entity_id='vacuum.demo',action='vacuum_area',option='living')
        self.assertFalse(self.sent)

    def test_04_safety_projection(self):
        data=json.dumps(self.status)
        for s in ('access_token','must-never-appear','/api/private','code_format','not-a-live-token'):
            self.assertNotIn(s,data)
        for e in self.status['entities']:
            if e['domain'] in fx.DISPLAY_ONLY:
                self.assertFalse(e['controllable'])
                self.assertEqual(e['attributes'],{})
        self.assertFalse(ha._format_entity(raw('number','1234',friendly_name='password',min=1,max=9999))['controllable'])
        self.assertEqual(ha._format_entity(raw('media_player','on',supported_features=0,source_list=['tv']))['panel_controls'],[])
        self.assertEqual(ha._format_entity(raw('light','on',supported_color_modes=['onoff']))['panel_controls'],[])
        self.assertEqual(ha._format_entity(raw('fan','on',supported_features=0,preset_modes=['eco']))['panel_controls'],[])
        self.assertEqual(fx.bounds({'temperature_unit':'°F','min_temp':60,'max_temp':95}), (60,95))

    def test_sensitive_settings_do_not_become_normal_controls(self):
        names=['摄像机控制 录制模式', 'Gateway Alarming 用户自定义模式', '警戒报警功能 模式1', '电机转速 风速档位']
        rows=[dict(raw('select','on',friendly_name=n,options=['on','off']),entity_id='select.x'+str(i))
              for i,n in enumerate(names+['洗衣程序'])]
        result=cat.catalog(rows,{},self.config,ha._format_entity,ha.PANEL_DOMAINS,ha.ENTITY_ID_RE)
        self.assertEqual(result['blocked'],len(names))
        self.assertEqual(len(result['entities']),1)
        self.assertTrue(result['entities'][0]['common'])
        self.assertFalse(fx.option_ok('解除警戒'))
        self.assertFalse(fx.option_ok('disarm'))
        self.assertTrue(fx.option_ok('eco'))

    def test_05_camera_is_explicit_and_local(self):
        def read(eid, kind='camera', current=lambda:True):
            return fx.inspect_data(self.client,self.config,dict(entity_id=eid,kind=kind),current,None)
        with mock.patch.object(self.client,'_http_json',return_value=(b'jpeg','image/jpeg')) as send:
            for eid in ('camera.other','camera.demo?','sensor.demo','lock.demo'):
                with self.assertRaises(ValueError): read(eid)
            with self.assertRaises(ValueError): read('camera.demo',current=lambda:False)
            send.assert_not_called()
            self.assertEqual(read('camera.demo')[1],'image/jpeg')
            self.assertEqual(send.call_args.args[2],'/api/camera_proxy/camera.demo')
            self.assertTrue(send.call_args.kwargs['image'])
            with self.assertRaises(ValueError): read('camera.demo',current=mock.Mock(side_effect=[True,False]))
            with self.assertRaises(ValueError): read('camera.demo','history')
        for mime in ('image/png','image/svg+xml','text/html'):
            with self.assertRaises(ValueError): fx.image_bytes(b'<svg/>',mime)
        self.assertEqual(fx.image_bytes(b'\xff\xd8\xffabc','image/jpeg')[1],'image/jpeg')

    def test_06_areas_must_be_mapped(self):
        replies={1:{'options':{'vacuum':{'area_mapping':{'a':['1'],'b':[],'all':['3']}}}},
                 2:[dict(area_id=x,name=x.upper()) for x in ['a','b','c','all']]}
        self.assertEqual(cat._mapped_areas(replies),{'a':'A'})
        self.assertEqual(cat._mapped_areas({}),{})

    def test_07_history_is_scoped_and_bounded(self):
        eid='sensor.demo'
        def point(i,n,**kw):
            t=dt.datetime.fromtimestamp(i,dt.timezone.utc).isoformat()
            return {'state':str(n),'last_changed':t,**kw}
        series=[point(10,9,entity_id=eid),point(20,11),point(21,999,entity_id='sensor.other'),point(30,'unavailable'),
                point(40,0),point(50,2)]
        stats=fx.history([series],eid,{'device_class':'energy','state_class':'total_increasing'},0,80)
        self.assertEqual((stats['min'],stats['max'],stats['delta']),(0,11,4))
        self.assertIn((30,None),stats['points'])
        power=[point(0,500,entity_id=eid),point(3600,'unavailable'),point(5400,1000)]
        estimate=fx.history([power],eid,dict(device_class='power',unit_of_measurement='W'),0,7200)
        self.assertEqual(estimate['kwh'],1.0)
        series=[point(i,500 if i==3 else i%4,entity_id=eid) for i in range(8000)]
        stats=fx.history([series],eid,{},0,8000)
        self.assertLess(len(stats['points']),610)
        self.assertIn((3,500),stats['points'])
        with mock.patch.object(self.client,'_http_json',return_value=[series]) as send:
            for hours in (1,0,-2,999,True):
                with self.assertRaises(ValueError):
                    fx.inspect_data(self.client,self.config,dict(entity_id=eid,kind='history',hours=hours),lambda:True,None)
            send.assert_not_called()
            result=fx.inspect_data(self.client,self.config,dict(entity_id=eid,kind='history',hours=6),lambda:True,None)
            self.assertIn('filter_entity_id=sensor.demo',send.call_args.args[2])
            self.assertEqual(result['end']-result['start'],21600)



class DetailRouteTest(unittest.IsolatedAsyncioTestCase):
    async def test_panel_only_and_no_cache(self):
        from aiohttp import web
        app=mock.Mock()
        enabled=mock.Mock(return_value=True)
        async def read(req,limit):
            return {'kind':'camera','entity_id':'camera.demo'}
        async def run(fn):
            return fn()
        fx.register(app,None,lambda:{},enabled,lambda:'revision',None,run,read)
        route=app.router.add_post.call_args.args[1]
        origin='http://127.0.0.1:8095'
        with mock.patch.object(fx,'inspect_data',return_value=(b'image','image/png')) as fetch:
            for headers in ({}, {'Origin':origin}, {'X-TS-HA-View':'1'},
                            {'Origin':'http://127.0.0.1:8090','X-TS-HA-View':'1'}):
                with self.assertRaises(web.HTTPForbidden):
                    await route(mock.Mock(host='127.0.0.1:8095', headers=headers))
            req=mock.Mock(host='127.0.0.1:8095', headers={'Origin':origin,'X-TS-HA-View':'1'})
            enabled.return_value=False
            with self.assertRaises(web.HTTPForbidden):
                await route(req)
            fetch.assert_not_called()
            enabled.return_value=True
            response=await route(req)
            self.assertEqual(response.body,b'image')
            self.assertIn('no-store',response.headers['Cache-Control'])
            self.assertEqual(response.headers['X-Content-Type-Options'],'nosniff')

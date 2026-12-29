"""Display classification must never determine a command target."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / 'system' / 'bin'
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))
import thinksmart_ha as ha
import thinksmart_ha_catalog as cat


class LayoutTest(unittest.TestCase):
    def test_kinds(self):
        cases = [
            ('烟雾传感器', [('sensor','voltage'),('sensor','battery')], 'alarm'),
            ('Kitchen', [('binary_sensor','moisture'),('sensor','power')], 'alarm'),
            ('网关', [('light',''),('switch','switch')], 'hub'),
            ('触屏音箱', [('button',''),('switch','')], 'speaker'),
            ('空气净化器', [('fan',''),('sensor','temperature')], 'purifier'),
            ('米家压力IH电饭煲', [('sensor','enum')], 'cooking'),
            ('Bedroom', [('switch','outlet'),('sensor','power')], 'plug'),
            ('Presets', [('select','')], 'select'),
            ('Garden', [('sensor','battery'),('binary_sensor','window')], 'contact'),
            ('Motion', [('binary_sensor','occupancy')], 'presence'),
            ('Outlet', [('sensor','battery'),('climate','')], 'climate'),
            ('Washer', [('switch','switch'),('sensor','energy')], 'laundry'),
        ]
        for name, members, expected in cases:
            with self.subTest(name=name):
                self.assertEqual(cat._card_kind(name, members), expected)
                self.assertEqual(cat._card_kind(name, members[::-1]), expected)
        self.assertFalse(cat._common('sensor','电池 电压','sensor.batt','voltage',False))
        self.assertTrue(cat._common('binary_sensor','CO','binary_sensor.co','carbon_monoxide',False))
        self.assertFalse(cat._common('binary_sensor','CO','binary_sensor.co','carbon_monoxide',True))

    def test_areas(self):
        self.assertEqual(cat._area_label('Living Room'), 'Living Room')
        self.assertEqual(cat._area_label('北区 阳台'), '北区 · 阳台')
        self.assertEqual(cat._area_label('厨房 厨房'), '厨房')

    def setUp(self):
        self.rows, index = [], {}
        for n, area in enumerate(['北区 阳台', '西区 阳台']):
            for label, name, kind, value in [('温度','t','temperature','23'),('湿度','h','humidity','48')]:
                eid = f'sensor.{name}{n}'
                item = {'entity_id':eid,'state':value,'attributes':{'friendly_name':'温湿度传感器 '+label,'device_class':kind}}
                self.rows.append(ha._format_entity(item))
                index[eid]=(f'd{n}','温湿度传感器',area,False,False)
        cat.describe(self.rows, index, {})

    def speak(self, q):
        return cat.spoken_status(self.rows, q, ha.resolve_entity, '（离线缓存）')

    def test_queries(self):
        self.assertFalse(self.speak('阳台温湿度')['ok'])
        summary = self.speak('北区阳台的温湿度')
        self.assertTrue(summary['text'].startswith('（离线缓存）'))
        self.assertIn('温度23', summary['text'])
        self.assertIn('湿度48', summary['text'])
        self.assertEqual(len(summary['entities']), 2)
        self.assertEqual(self.speak('西区阳台湿度')['entity']['entity_id'],'sensor.h1')
        self.assertEqual(self.speak('sensor.h0')['entity']['entity_id'],'sensor.h0')
        self.assertFalse(self.speak('sensor.unknown')['ok'])

    def test_summary(self):
        result = self.speak('')
        self.assertEqual(result['entities'],self.rows)
        self.assertEqual(result['text'].count('温湿度传感器'),2)
        self.assertIn('北区',result['text'])
        self.assertIn('西区',result['text'])

    def test_reported_alarm_and_alias(self):
        item=ha._format_entity({'entity_id':'binary_sensor.a','state':'on',
                                'attributes':{'friendly_name':'温湿度传感器 漏水','device_class':'moisture'}})
        cat.describe([item],{'binary_sensor.a':('d0','温湿度传感器','北区 阳台',False,False)},{})
        self.rows.append(item)
        self.assertIn('漏水异常',self.speak('北区阳台温湿度')['text'])
        self.rows[0]['name']='家中温度'
        self.rows[0]['device']['alias']='家中温度'
        self.assertEqual(self.speak('家中温度')['entity']['entity_id'],'sensor.t0')

    def test_alarm_class_is_not_an_alarm_state(self):
        item=ha._format_entity({'entity_id':'sensor.v','state':'3.5',
                                'attributes':{'friendly_name':'烟雾传感器 电压','device_class':'voltage'}})
        cat.describe([item],{'sensor.v':('d0','烟雾传感器','Living Room',False,False)},{})
        self.assertEqual(item['device']['kind'],'alarm')
        self.assertFalse(item['controllable'])
        self.assertNotIn('异常',cat.spoken_status([item], '', ha.resolve_entity)['text'])


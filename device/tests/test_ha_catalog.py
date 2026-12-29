"""Regression checks for grouped HA discovery and the screen action boundary."""
from __future__ import annotations

import asyncio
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
import thinksmart_ha_catalog as cat


def state(eid, name, **attrs):
    return {'entity_id': eid, 'state': 'on', 'attributes': {'friendly_name': name, **attrs}}


class CatalogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.client = ha.HomeAssistantClient(self.folder)
        self.addCleanup(self.client.close)
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-only',
                                     'entities': ['input_boolean.test']})

    def test_complete_selection_after_200_and_safe_projection(self):
        long_id = 'sensor.' + 'a' * 112
        items = [state('switch.hour_' + str(i), '工作日时段 ' + str(i)) for i in range(230)]
        items += [state('input_boolean.test', '辅助开关'), state(long_id, '客厅温度', private='secret'),
                  state('button.cam_format_a_7_2', '摄像机'), state('button.wake', '摄像机 格式化'),
                  state('button.opaque', '检测', device_class='restart'), state('lock.front', '前门'),
                  state('switch.hour_0', '重复'), state('switch.heater', '开关机状态'), 'invalid']
        with mock.patch.object(self.client, '_http_json', side_effect=[{}, items]) as api, \
             mock.patch.object(cat, 'registry', return_value={}):
            result = self.client.test_and_discover()
        self.assertEqual(api.call_count, 2)
        self.assertEqual((result['blocked'], result['total'], result['registry']), (3, 233, False))
        mapping = {e['entity_id']: e for e in result['entities']}
        self.assertTrue(mapping[long_id]['common'])
        self.assertTrue(mapping['switch.heater']['common'])
        self.assertFalse(mapping['switch.hour_223']['common'])
        self.assertTrue(mapping['input_boolean.test']['selected'])
        self.assertNotIn('secret', json.dumps(result))
        self.assertNotIn('mock-only', json.dumps(result))
        self.assertEqual(ha.normalize_entities([long_id]), [long_id])

    def test_split_duplicate_names_and_hide_diagnostics(self):
        replies = {
            1: {'entities': [{'ei': 'sensor.a', 'di': 'real-A'}, {'ei': 'sensor.b', 'di': 'real-B'},
                             {'ei': 'sensor.c', 'di': 'real-B', 'ec': 0}]},
            2: [{'id': 'real-A', 'name': '温湿度', 'area_id': 'k', 'serial_number': 'private-serial'},
                {'id': 'real-B', 'name': 'test', 'name_by_user': '温湿度', 'area_id': 'h'}],
            3: [{'area_id': 'k', 'name': '厨房'}, {'area_id': 'h', 'name': '客厅'}],
        }
        rows = [state('sensor.' + c, '温湿度 温度') for c in 'abc']
        out = cat.catalog(rows, cat._index(replies), ha.load_config(self.folder), ha._format_entity,
                          ha.READABLE_DOMAINS, ha.ENTITY_ID_RE)
        self.assertEqual([g['area'] for g in out['groups']], ['厨房', '客厅'])
        self.assertEqual(sum(e['common'] for e in out['entities']), 2)
        self.assertNotIn('real-A', str(out))
        self.assertNotIn('private-serial', str(out))

    def test_maintenance_cannot_be_masked_by_alias_or_entered_as_raw_id(self):
        for eid in ('button.reset_counter', 'button.format_disk', 'switch.factory_reset', 'button.cam_pop_up_a_1'):
            with self.assertRaises(ValueError):
                ha.normalize_entities([eid])
        self.assertFalse(cat.restricted('switch.preset_warm'))
        self.assertFalse(cat.restricted('sensor.last_restart'))
        eid = 'button.card'
        ha.save_config(self.folder, {'entities': [eid], 'aliases': {eid: '开灯'}})
        row = ha._format_entity(state(eid, '内存卡 格式化'), {eid: '开灯'})
        self.assertFalse(row['controllable'])
        for rows in ([row], []):
            with mock.patch.object(self.client, 'get_status', return_value={'entities':rows}), \
                 mock.patch.object(self.client, '_http_json') as send:
                with self.assertRaises(ValueError):
                    self.client.control(entity_id=eid, action='press')
                send.assert_not_called()

    def test_registry_uses_validated_origin_and_fails_closed_on_redirect(self):
        with mock.patch.object(cat, 'registry') as index:
            with self.assertRaises(ValueError):
                self.client.test_and_discover(url_override='http://other.local:8123')
            index.assert_not_called()
        with self.assertRaises(ValueError):
            asyncio.run(cat._no_redirect())
        target = ('ha.local', 8123, '192.168.1.2')
        pin = cat._Pinned(target)
        self.assertEqual(asyncio.run(pin.resolve('ha.local', 8123))[0]['host'],target[-1])
        with self.assertRaises(ValueError):
            asyncio.run(pin.resolve('other.local', 8123))
        with mock.patch.object(cat, '_registry', side_effect=asyncio.TimeoutError):
            self.assertEqual(cat.registry('http://ha.local:8123', 'mock', lambda url: target), {})


if __name__ == '__main__':
    unittest.main()

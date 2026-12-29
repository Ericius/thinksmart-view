"""The tablet only gets selected functions and can request advertised controls."""
from __future__ import annotations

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


class DeviceCardsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.client = ha.HomeAssistantClient(self.folder, device_cards=True)
        self.addCleanup(self.client.close)
        self.ids = ['climate.a', 'sensor.a', 'climate.b']
        self.index = cat._index({
            1: {'entities': [{'ei': eid, 'di': 'private-' + eid[-1]} for eid in self.ids]},
            2: [{'id': 'private-' + ch, 'name': '空调', 'area_id': ch} for ch in 'ab'],
            3: [{'area_id': 'a', 'name': '客厅 客厅'}, {'area_id': 'b', 'name': '书房'}],
        })
        self.data = {
            'climate.a': {'state': 'cool', 'attributes': {
                'friendly_name': '空调 Climate', 'fan_modes': ['auto', 'medium'],
                'fan_mode': 'auto', 'swing_modes': ['off', 'both'], 'swing_mode': 'off'}},
            'sensor.a': {'state': '24', 'attributes': {'friendly_name': '空调 当前室内温度'}},
            'climate.b': {'state': 'off', 'attributes': {'friendly_name': '空调 Climate',
                                                          'fan_modes': ['medium']}},
            'sensor.extra': {'state': '1', 'attributes': {'friendly_name': '未选项'}},
        }
        self.calls = []
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-only',
                                     'entities': self.ids, 'aliases': {'sensor.a': '室温'}})
        def respond(url, token, path, *, method='GET', payload=None, **_):
            if method == 'GET':
                self.assertEqual(path, '/api/states')
                return [dict(entity_id=k, **v) for k, v in reversed(list(self.data.items()))]
            self.assertEqual(method, 'POST')
            self.calls.append((path, payload))
            eid = payload['entity_id']
            row = self.data[eid]
            row['attributes'] = {**row['attributes'], **{k:v for k,v in payload.items() if k != 'entity_id'}}
            return [dict(entity_id=eid, **row)]
        for obj, key, func in ((cat, 'registry', mock.Mock(return_value=self.index)),
                               (self.client, '_http_json', respond)):
            patcher = mock.patch.object(obj, key, func)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_group_scope_and_updates(self):
        rows = self.client.get_status(force=True)['entities']
        self.assertEqual([r['entity_id'] for r in rows], self.ids)
        first, second, third = (r['device'] for r in rows)
        self.assertEqual(first['key'], second['key'])
        self.assertNotEqual(first['key'], third['key'])
        self.assertEqual(second['alias'], '室温')
        self.assertEqual(first['area'], '客厅')
        self.assertNotIn('private-', str(rows))
        for key, value in [('fan_mode', 'medium'), ('swing_mode', 'both')]:
            result = self.client.control(entity_id='climate.a', action='set_' + key, option=value)
            self.assertEqual(self.calls[-1], ('/api/services/climate/set_' + key, {'entity_id':'climate.a', key:value}))
            self.assertEqual(result['status']['entities'][0]['device'], first)
            self.assertEqual(result['status']['entities'][0]['attributes'][key], value)
        self.assertEqual(cat.registry.call_count, 1)

    def test_reject_unselected_unsupported_and_stale(self):
        for eid, mode in [('climate.a', 'turbo'), ('climate.b', 'medium'), ('climate.c', 'auto'),
                          ('climate.a', 42), ('sensor.a', 'auto')]:
            with self.assertRaises(ValueError):
                self.client.control(entity_id=eid, action='set_fan_mode', option=mode)
        rows = self.client.get_status()
        with mock.patch.object(self.client, 'get_status', return_value=dict(rows, stale=True)):
            with self.assertRaises(ValueError):
                self.client.control(entity_id='climate.a', action='set_swing_mode', option='both')
        self.assertFalse(self.calls)

    def test_partial_snapshot_retains_only_selected_labels_and_recovers(self):
        original = self.client.get_status(force=True)['entities']
        ac = self.data.pop('climate.a')
        result = self.client.get_status(force=True)
        self.assertTrue(result['connected'])
        self.assertEqual([r['entity_id'] for r in result['entities']], self.ids)
        missing, sensor, other = result['entities']
        self.assertEqual(missing['device'], original[0]['device'])
        self.assertTrue(missing['missing'])
        self.assertTrue(missing['unavailable'])
        self.assertFalse(missing['is_on'] or missing['controllable'] or missing['panel_controls'])
        self.assertNotIn('fan_mode', missing['attributes'])
        self.assertEqual(sensor['device']['key'], missing['device']['key'])
        self.assertTrue(other['controllable'])
        with self.assertRaises(ValueError):
            self.client.control(entity_id='climate.a', action='turn_on')
        self.assertFalse(self.calls)
        self.data['climate.a'] = ac
        restored = self.client.get_status(force=True)['entities']
        self.assertEqual(restored, original)

    def test_missing_keeps_first_selected_branch_without_prior_cache(self):
        del self.data['sensor.a']
        rows = self.client.get_status(force=True)['entities']
        self.assertEqual([r['entity_id'] for r in rows], self.ids)
        self.assertEqual(rows[1]['name'], '室温')
        self.assertTrue(rows[1]['missing'])
        self.assertEqual(rows[0]['device']['key'], rows[1]['device']['key'])

    def test_no_basic_commands_on_cache_missing_or_unavailable(self):
        good = self.client.get_status(force=True)
        bad_row = dict(good['entities'][0], unavailable=True, state='unavailable')
        for change in ({'connected': False}, {'stale': True}, {'entities': []}, {'entities': [bad_row]}):
            with self.subTest(change=tuple(change)), mock.patch.object(self.client, 'get_status', return_value=dict(good, **change)):
                with self.assertRaises(ValueError):
                    self.client.control(entity_id='climate.a', action='turn_on')
        self.assertEqual(self.calls, [])

    def test_no_old_alias_or_state_when_switching_configuration(self):
        self.client.get_status(force=True)
        del self.data['sensor.a']
        ha.save_config(self.folder, {'aliases': {}, 'token': 'different-test-key'})
        rows = self.client.get_status(force=True)['entities']
        self.assertTrue(rows[1]['missing'])
        self.assertFalse(rows[1]['friendly_name'])
        self.assertNotEqual(rows[1]['name'], '室温')

    def test_recheck_after_network_failure_and_wrong_response(self):
        good = self.client.get_status(force=True)
        cfg = ha.load_config(self.folder)
        with mock.patch.object(self.client, '_http_json', side_effect=RuntimeError('断开')):
            state = self.client.get_status(force=True)
        self.assertTrue(state['stale'])
        self.assertIsNone(self.client._patch_cached_entity(cfg, good['entities'][0]))
        self.assertFalse(self.client.get_cached_status()['connected'])
        with mock.patch.object(self.client, '_http_json', return_value={'entity_id':'climate.b', 'state':'off'}):
            self.assertIsNone(self.client._fetch_one('http://ha.local:8123', 'mock-only', 'climate.a', {}))
        self.assertTrue(self.client.get_status(force=True)['connected'])

    def test_zero_and_alternate_unit(self):
        row = ha._format_entity({'entity_id':'sensor.zero','state':0,'attributes':{'unit_of_measurement':'%'}})
        self.assertEqual(row['state_text'], '0%')
        row = ha._format_entity({'entity_id':'climate.f','state':'heat','attributes':{
            'temperature':72,'current_temperature':68,'temperature_unit':'°F'}})
        self.assertIn('72°F', row['extra'])
        self.assertIn('68°F', row['extra'])

    def test_registry_unavailable_is_safe(self):
        cat.registry.return_value = {}
        rows = self.client.get_status(force=True)['entities']
        self.assertEqual(len(rows), len(self.ids))
        self.assertFalse(any('device' in r for r in rows))
        index = cat.DeviceIndex()
        index.remember(('a', 'b'), self.index)
        self.assertEqual(index.lookup(('a', 'b'), None), self.index)
        self.assertEqual(index.lookup(('a', 'c'), None), {})

    def test_switch_and_speaker_defaults(self):
        for title in ['闹钟 开关', '闹钟 工作状态', '工作日时段 1 开关']:
            self.assertFalse(cat._common('switch', title, 'switch.a', '', False))
        for title in ['插口 2', '速冷功能状态', '速冻功能状态', '电源']:
            self.assertTrue(cat._common('switch', title, 'switch.a', '', False))
        self.assertTrue(cat._common('button', '播放控制 暂停', 'button.pause', '', False))

    def test_more_controls(self):
        humid = dict(domain='humidifier', state='on', attributes={'min_humidity':30, 'max_humidity':70})
        media = dict(domain='media_player', state='playing', attributes={'supported_features':1025})
        self.assertEqual(cat.extra_service(humid, 'set_humidity', 55, True)[1], {'humidity':55})
        for value in (80, 15, True, '55'):
            with self.assertRaises(ValueError):
                cat.extra_service(humid, 'set_humidity', value, True)
        for action in ('volume_up', 'volume_down', 'media_play_pause'):
            self.assertEqual(cat.extra_service(media, action, None, True)[0], action)
            for row in (dict(media, unavailable=True), dict(media, attributes={}), dict(media, state='off')):
                with self.assertRaises(ValueError):
                    cat.extra_service(row, action, None, True)
        many = ['sensor.t_' + str(i) for i in range(129)]
        self.assertEqual(ha.normalize_entities(many[:-1]), many[:-1])
        with self.assertRaises(ValueError):
            ha.normalize_entities(many)


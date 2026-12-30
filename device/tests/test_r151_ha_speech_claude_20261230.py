"""r151: what the voice answers say about a home. All devices here are invented."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / 'system' / 'bin'
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))
import thinksmart_ha as ha
import thinksmart_ha_catalog as cat
import thinksmart_ha_features as features


def home(*devices, loose=()):
    """devices: (name, area, [(entity id, label, state, attributes)])."""
    rows, index = [], {}
    for n, (name, area, members) in enumerate(devices):
        for eid, label, state, attrs in members:
            rows.append(ha._format_entity({'entity_id': eid, 'state': state,
                                           'attributes': {'friendly_name': f'{name} {label}', **attrs}}))
            index[eid] = (f'd{n}', name, area, False, False)
    for eid, name, state, attrs in loose:
        rows.append(ha._format_entity({'entity_id': eid, 'state': state, 'attributes': {'friendly_name': name, **attrs}}))
    cat.describe(rows, index, {})
    return rows


PERCENT = {'unit_of_measurement': '%'}
ROOMS = (
    ('主卧空调', '主卧', [('climate.b', '空调', 'off', {'temperature': 25, 'current_temperature': 26.04})]),
    ('主卧床头灯', '主卧', [('light.b', '灯', 'on', {'brightness': 102})]),
    ('主卧温湿度', '主卧', [('sensor.t', '温度', '25.8333', {'device_class': 'temperature', 'unit_of_measurement': '°C'}),
                      ('sensor.h', '湿度', '61.2', {'device_class': 'humidity', **PERCENT})]),
    ('四键开关', '书房', [(f'switch.k{i}', label, state, {}) for i, (label, state) in enumerate(
        (('书房灯', 'on'), ('走廊灯', 'off'), ('阳台灯', 'off'), ('储物间灯', 'on')))]),
    ('入户门锁', '玄关', [('lock.f', '门锁', 'locked', {}),
                    ('sensor.lb', '电池电量', '72', {'device_class': 'battery', **PERCENT}),
                    ('binary_sensor.ld', '门状态', 'off', {'device_class': 'door'})]),
    ('阳台窗户', '阳台', [('binary_sensor.w', '窗户', 'on', {'device_class': 'window'}),
                    ('sensor.wb', '电池电量', '12', {'device_class': 'battery', **PERCENT})]),
)
ACTIONS = (('scene.home', '回家', 'unknown', {}), ('script.water', '浇花', 'off', {}))


class SpokenHomeTest(unittest.TestCase):
    def setUp(self):
        self.rows = home(*ROOMS, loose=ACTIONS)

    def ask(self, query):
        return cat.spoken_status(self.rows, query, ha.resolve_entity)

    def test_a_room_is_answered_as_a_whole(self):
        for query in ('主卧', '主卧里的设备', '主卧的情况'):
            with self.subTest(query=query):
                answer = self.ask(query)
                self.assertTrue(answer['ok'])
                self.assertEqual(answer['text'], '主卧：温度25.8°C，湿度61%；床头灯已开启，亮度40%；空调关着。')
        self.assertEqual({e['entity_id'] for e in self.ask('主卧')['entities']},
                         {'climate.b', 'light.b', 'sensor.t', 'sensor.h'})

    def test_every_channel_is_named(self):
        self.assertEqual(self.ask('四键开关')['text'], '四键开关，书房灯、储物间灯开着，走廊灯、阳台灯关着。')

    def test_a_lock_comes_with_its_door_and_battery(self):
        self.assertEqual(self.ask('入户门锁')['text'], '入户门锁已上锁，门已关闭，电量72%。')

    def test_a_label_that_the_name_already_says_is_not_repeated(self):
        self.assertEqual(self.ask('阳台窗户')['text'], '阳台窗户已打开，电量12%。')
        self.assertEqual(self.ask('主卧温湿度')['text'], '主卧温湿度，温度25.8°C，湿度61%。')

    def test_an_offline_side_reading_is_told_last(self):
        battery = ('sensor.gb', '电池电量', '87', {'device_class': 'battery', **PERCENT})
        rows = home(('标签', '书房', [('sensor.gs', '状态值', 'unavailable', {'device_class': 'enum', 'options': ['a']}), battery]),
                    ('水温计', '书房', [('sensor.wt', '水温', 'unavailable', {'device_class': 'temperature'}),
                                   (battery[0] + '2', *battery[1:])]))
        ask = lambda query: cat.spoken_status(rows, query, ha.resolve_entity)['text']
        self.assertEqual(ask('标签'), '标签，电量87%，状态值离线。')
        self.assertTrue(ask('水温计').startswith('水温计，'), ask('水温计'))
        self.assertLess(ask('水温计').index('离线'), ask('水温计').index('电量87%'))
        self.assertIn('标签，电量87%', ask('书房'))

    def test_scenes_and_scripts_say_how_to_run_them(self):
        self.assertEqual(self.ask('回家')['text'], '回家是场景，需要时说“启动回家”就行。')
        self.assertIn('浇花是脚本', self.ask('浇花')['text'])

    def test_the_whole_home_starts_with_what_needs_a_look(self):
        text = self.ask('')['text']
        self.assertTrue(text.startswith('阳台窗户已打开，电量12%；'), text)
        self.assertIn('主卧床头灯、四键开关开着', text)
        self.assertIn('入户门锁已上锁', text)
        self.assertTrue(text.endswith('另有1台可在屏上查看。'), text)
        self.assertNotIn('回家', text)

    def test_a_question_never_changes_the_rows(self):
        import copy
        before = copy.deepcopy(self.rows)
        for query in ('', '主卧', '四键开关', '回家', '没有这个房间'):
            self.ask(query)
        self.assertEqual(self.rows, before)


class StateWordTest(unittest.TestCase):
    def word(self, eid, state, **attrs):
        return ha._format_entity({'entity_id': eid, 'state': state, 'attributes': attrs})['state_text']

    def test_each_kind_has_its_own_words(self):
        self.assertEqual(self.word('automation.night', 'on'), '已启用')
        self.assertEqual(self.word('automation.night', 'off'), '已停用')
        self.assertEqual(self.word('script.water', 'off'), '脚本')
        self.assertEqual(self.word('script.water', 'on'), '运行中')
        self.assertEqual(self.word('weather.home', 'partlycloudy'), '多云')
        self.assertEqual(self.word('weather.home', 'unavailable'), '离线')
        self.assertEqual(self.word('switch.a', 'on'), '已开启')

    def test_the_note_beside_a_state(self):
        def note(eid, state, **attrs):
            return ha._format_entity({'entity_id': eid, 'state': state, 'attributes': attrs})['extra']
        self.assertEqual(note('climate.a', 'cool', temperature=26.0, current_temperature=27.5), '设定 26°C · 室内 27.5°C')
        self.assertEqual(note('climate.a', 'off', temperature=26, current_temperature=27.5), '室内 27.5°C')
        self.assertEqual(note('light.a', 'on', brightness=1), '1%')
        self.assertEqual(note('light.a', 'off', brightness=90), '')
        self.assertEqual(note('fan.a', 'on', percentage=33.3), '33%')
        self.assertEqual(note('cover.a', 'closed', current_position=0), '0%')

    def test_the_time_of_a_change_is_only_given_for_sensors_and_locks(self):
        raw = {'state': 'on', 'last_changed': '2026-06-20T00:00:00+00:00', 'attributes': {'device_class': 'window'}}
        self.assertEqual(ha._format_entity({'entity_id': 'binary_sensor.w', **raw})['since'], 1781913600)
        self.assertEqual(ha._format_entity({'entity_id': 'light.w', **raw})['since'], 0)
        for broken in ('', None, 'yesterday', 7):
            self.assertEqual(features.changed_at(broken), 0)


if __name__ == '__main__':
    unittest.main()

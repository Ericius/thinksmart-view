"""r151: one rounding and wording rule for smart home readings (screen, web admin, voice)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'device/system/bin'))

import thinksmart_ha as ha  # noqa: E402
import thinksmart_ha_features as features  # noqa: E402

MODEL = ROOT / 'device/home/web/ha_model.js'


def shown(entity_id, state, **attrs):
    return ha._format_entity({'entity_id': entity_id, 'state': state, 'attributes': attrs})


class ReadingTest(unittest.TestCase):
    def sensor(self, state, unit='', kind=None):
        attrs = {'unit_of_measurement': unit} if unit else {}
        if kind:
            attrs['device_class'] = kind
        return shown('sensor.demo', state, **attrs)

    def test_long_decimals_are_rounded_and_the_raw_state_is_kept(self):
        for state, unit, kind, text in (
                ('26.4333333333', '°C', 'temperature', '26.4°C'), ('58.2166', '%', 'humidity', '58%'),
                ('35.0', '%', 'battery', '35%'), ('128.4172', 'kWh', 'energy', '128.4kWh'),
                ('3.14159', 'kWh', 'energy', '3.14kWh'), ('1286.4', 'W', 'power', '1286W'),
                ('38', 'min', 'duration', '38分钟'), ('-0.04', '°C', 'temperature', '-0.04°C')):
            with self.subTest(state=state, unit=unit):
                row = self.sensor(state, unit, kind)
                self.assertEqual(row['state_text'], text)
                self.assertEqual(row['state'], state)

    def test_codes_words_and_missing_values_stay_as_they_are(self):
        self.assertEqual(self.sensor('1.10')['state_text'], '1.10')
        self.assertEqual(self.sensor('自动洗')['state_text'], '自动洗')
        self.assertTrue(self.sensor('unknown', '°C', 'temperature')['unavailable'])
        self.assertEqual(self.sensor('nan', '°C', 'temperature')['state_text'], 'nan°C')

    def test_settings_keep_their_exact_value(self):
        self.assertEqual(shown('number.demo', '0.125', unit_of_measurement='A')['state_text'], '0.125A')
        self.assertEqual(shown('number.demo', '35.0', unit_of_measurement='%')['state_text'], '35%')

    def test_current_temperature_is_rounded_but_the_target_is_not(self):
        row = shown('climate.demo', 'cool', temperature=22.25, current_temperature=23.456, temperature_unit='°C')
        self.assertEqual(row['attributes']['current_temperature'], 23.5)
        self.assertEqual(row['attributes']['temperature'], 22.25)
        self.assertIn('23.5°C', row['extra'])

    def test_binary_words_match_the_page(self):
        self.assertEqual(shown('binary_sensor.a', 'off', device_class='moisture')['state_text'], '正常')
        self.assertEqual(shown('binary_sensor.a', 'on', device_class='window')['state_text'], '已打开')
        self.assertEqual(shown('binary_sensor.a', 'on', device_class='occupancy')['state_text'], '有人')
        page = dict((k, (a, b)) for k, a, b in re.findall(
            r"(\w+):\['([^']+)','([^']+)'\]", MODEL.read_text(encoding='utf-8').split('const binaryText={')[1].split('};')[0]))
        self.assertEqual(page, features._BINARY_WORDS)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_history_numbers_use_the_same_rounding(self):
        cases = [(v, u, k) for v in (0, 0.004, 0.37, 7.46, 58.2166, 99.96, 128.4172, 1286.42, -3.26)
                 for u, k in (('°C', 'temperature'), ('%', 'humidity'), ('%', ''), ('W', 'power'), ('kWh', 'energy'), ('lx', ''))]
        script = ('global.window={};require(process.argv[1]);const c=JSON.parse(process.argv[2]);'
                  'console.log(JSON.stringify(c.map(x=>window.tsHaModel.shortNumber(...x))))')
        out = subprocess.run(['node', '-e', script, str(MODEL), json.dumps(cases)], capture_output=True, text=True, timeout=30, check=True)
        self.assertEqual(json.loads(out.stdout), [features.short_number(*c) for c in cases])


if __name__ == '__main__':
    unittest.main()

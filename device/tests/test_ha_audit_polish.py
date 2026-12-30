"""Regression tests for Smart Home deep-audit P0/P1 fixes (backend, catalog, history, voice)."""
from __future__ import annotations

import asyncio
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parents[1] / 'system' / 'bin'
CLIENT = Path(__file__).resolve().parents[1] / 'xiaozhi-client'
for _p in (str(BIN), str(CLIENT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import thinksmart_ha as ha
import thinksmart_ha_catalog as cat
import thinksmart_ha_features as fx


def _raw(eid: str, state: str = 'on', **attrs):
    return {'entity_id': eid, 'state': state, 'attributes': attrs}


class SmartHomeAuditPolishTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.client = ha.HomeAssistantClient(self.folder, device_cards=True)
        self.addCleanup(self.client.close)

    def test_catalog_common_led_lights_and_xiaomi_aux_switches(self):
        # LED lights must remain common, not demoted by `_ADVANCED` `led` token.
        self.assertTrue(cat._common('light', '客厅 LED 吸顶灯', 'light.living_led_ceiling', '', False))
        self.assertTrue(cat._common('light', '书桌灯带', 'light.desk_led_strip', '', False))
        # Xiaomi auxiliary toggles ending with " 开关" must stay advanced, not flood common cards.
        for aux in ('童锁 开关', '屏显 开关', '电辅热 开关', '负离子 开关', '断电记忆 开关', '蜂鸣器 开关'):
            self.assertFalse(cat._common('switch', aux, 'switch.ac_aux', '', False), aux)
        # Renamed main wall switches and 挡位 / 甲醛 sensors should be recognized.
        self.assertTrue(cat._common('switch', '主灯', 'switch.wall_1', '', False))
        self.assertTrue(cat._common('select', '最爱挡位', 'select.purifier_level', '', False))
        self.assertTrue(cat._common('sensor', '客厅甲醛', 'sensor.hcho', '', False))
        # Dangerous unlock / disarm / open_valve bypasses on button/switch must be restricted.
        self.assertTrue(cat.restricted('button.lock_unlock', '远程开锁'))
        self.assertTrue(cat.restricted('switch.main_valve', '开阀'))
        self.assertFalse(cat.restricted('sensor.lock_unlock_count', '开锁次数'))

    def test_describe_prefix_boundary_and_xiaomi_cleanup(self):
        rows = [
            ha._format_entity(_raw('sensor.t', '29.8', friendly_name='温湿度传感器  温湿度传感器 温度', unit_of_measurement='°C')),
            ha._format_entity(_raw('sensor.b', '50', friendly_name='门锁  电池 电池当前剩余电量百分比', device_class='battery', unit_of_measurement='%')),
            ha._format_entity(_raw('light.l', 'on', friendly_name='客厅灯光')),
        ]
        index = {
            'sensor.t': ('d1', '温湿度传感器', '伊泰华府 · 万达', False, False),
            'sensor.b': ('d2', '门锁', '伊泰华府 · 伊泰', False, False),
            'light.l': ('d3', '客厅灯', '客厅', False, False),
        }
        cat.describe(rows, index, {})
        self.assertEqual(rows[0]['device']['label'], '温度')
        self.assertEqual(rows[1]['device']['label'], '电池电量')
        self.assertEqual(rows[2]['device']['label'], '客厅灯光')

    def test_water_heater_custom_mode_85c_and_off_state_recovery(self):
        wh_custom = ha._format_entity(_raw(
            'water_heater.bath', '舒适浴',
            friendly_name='电热水器', temperature=75, min_temp=35, max_temp=80,
            supported_features=3, operation_list=['off', 'eco', '舒适浴'],
        ))
        self.assertTrue(wh_custom['is_on'])
        self.assertEqual(fx.bounds(wh_custom['attributes'], water=True), (35, 80))

        # Off-state water heater must still allow heater_mode to turn back on.
        wh_off = ha._format_entity(_raw(
            'water_heater.bath', 'off',
            friendly_name='电热水器', temperature=50, min_temp=35, max_temp=80,
            supported_features=2, operation_list=['off', 'eco', 'gas'],
        ))
        svc, fields = fx.service(wh_off, 'heater_mode', 'eco', True, lambda: {})
        self.assertEqual((svc, fields), ('set_operation_mode', {'operation_mode': 'eco'}))

        # Fallback from turn_on (HTTP 400) -> set_operation_mode.
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': ['water_heater.bath']})
        calls = []

        def fake_http(url, token, path, *, method='GET', payload=None, **kw):
            if method == 'GET':
                return _raw('water_heater.bath', 'off', friendly_name='电热水器', supported_features=2, operation_list=['off', 'eco'])
            calls.append((path, payload))
            if path.endswith('/turn_on'):
                raise ha._HaHttpError('unsupported', status_code=400)
            return [_raw('water_heater.bath', 'eco', friendly_name='电热水器', supported_features=2, operation_list=['off', 'eco'])]

        with mock.patch.object(self.client, '_http_json', side_effect=fake_http), \
             mock.patch.object(cat, 'registry', return_value={}):
            res = self.client.control(entity_id='water_heater.bath', action='turn_on')
        self.assertEqual(calls[-1], ('/api/services/water_heater/set_operation_mode', {'entity_id': 'water_heater.bath', 'operation_mode': 'eco'}))
        self.assertTrue(res['entity']['is_on'])

    def test_total_increasing_jitter_guard_and_7d_significant_changes(self):
        eid = 'sensor.meter'

        def pt(t, v):
            return {'entity_id': eid, 'state': str(v), 'last_changed': dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat()}

        # Small downward wobble (1234.50 -> 1234.56 -> 1234.55 -> 1235.00) must neither add +1234.55 nor double-count recovery!
        wobble = [pt(10, 1234.50), pt(20, 1234.56), pt(30, 1234.55), pt(40, 1235.00)]
        res = fx.history([wobble], eid, {'device_class': 'energy', 'state_class': 'total_increasing'}, 0, 100)
        self.assertAlmostEqual(res['delta'], 0.50, places=2)
        # Repeated oscillation around 100.0 -> 99.8 -> 100.0 yields 0.0 real consumption.
        osc = [pt(10, 100.0), pt(20, 99.8), pt(30, 100.0), pt(40, 99.8), pt(50, 100.0)]
        res_osc = fx.history([osc], eid, {'device_class': 'energy', 'state_class': 'total_increasing'}, 0, 100)
        self.assertAlmostEqual(res_osc['delta'], 0.0, places=4)

        # True reset (11 -> 0 -> 2) still sums properly to 4.
        reset_series = [pt(10, 9), pt(20, 11), pt(30, 0), pt(40, 2)]
        res2 = fx.history([reset_series], eid, {'device_class': 'energy', 'state_class': 'total_increasing'}, 0, 100)
        self.assertEqual(res2['delta'], 4)

        # 7d history uses significant_changes_only=1; unknown camera is previewable.
        cfg = ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': [eid, 'camera.gate']}, panel=True)
        status_stub = {
            'connected': True, 'stale': False,
            'entities': [
                ha._format_entity(_raw(eid, '10', device_class='energy')),
                ha._format_entity(_raw('camera.gate', 'unknown')),
            ],
        }
        with mock.patch.object(self.client, 'get_cached_status', return_value=status_stub), \
             mock.patch.object(self.client, '_http_json', side_effect=[[wobble], (b'\xff\xd8\xffok', 'image/jpeg')]) as req:
            fx.inspect_data(self.client, cfg, {'entity_id': eid, 'kind': 'history', 'hours': 168}, lambda: True, None)
            self.assertIn('significant_changes_only=1', req.call_args.args[2])
            img, mime = fx.inspect_data(self.client, cfg, {'entity_id': 'camera.gate', 'kind': 'camera'}, lambda: True, None)
            self.assertEqual(mime, 'image/jpeg')

    def test_alarm_cn_translations_entity_changed_and_voice_area_match(self):
        for raw_st, cn in [('armed_vacation', '度假布防'), ('arming', '布防中'), ('pending', '延时触发'), ('disarming', '撤防中')]:
            self.assertEqual(ha._format_entity(_raw('alarm_control_panel.home', raw_st))['state_text'], cn)

        e1 = ha._format_entity(_raw('light.l', 'on', color_temp_kelvin=3000))
        e2 = ha._format_entity(_raw('light.l', 'on', color_temp_kelvin=4500))
        self.assertTrue(ha.HomeAssistantClient._entity_changed(e1, e2))

        ac1 = ha._format_entity(_raw('climate.a', 'cool', friendly_name='空调'))
        ac1['device'] = {'key': 'd1', 'name': '空调', 'area': '一楼 · 主卧', 'label': '空调', 'alias': '', 'kind': 'climate'}
        ac2 = ha._format_entity(_raw('climate.b', 'off', friendly_name='空调'))
        ac2['device'] = {'key': 'd2', 'name': '空调', 'area': '一楼 · 客厅', 'label': '空调', 'alias': '', 'kind': 'climate'}
        matched, err = ha.resolve_entity('主卧空调', [ac1, ac2], require_controllable=True)
        self.assertEqual(err, '')
        self.assertEqual(matched['entity_id'], 'climate.a')

    def test_voice_blocks_unconfirmed_garage_cover_control(self):
        from aiohttp import web

        app = mock.Mock()
        routes = {}

        def add_post(path, handler):
            routes[path] = handler

        app.router.add_post.side_effect = add_post
        app.router.add_get.side_effect = lambda *a, **kw: None
        app.on_cleanup = []

        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': ['cover.garage']})
        garage = ha._format_entity(_raw('cover.garage', 'closed', friendly_name='车库门', device_class='garage', supported_features=15))

        async def run_io(fn):
            return fn()

        async def body_of(req, lim):
            return req._payload

        client = ha.register_home_routes(
            app, state_dir=self.folder, plg_on=lambda k: True, internal_check=lambda r: None,
            body_of=body_of, io_runner=run_io, static_file=lambda *a: None,
        )
        self.addCleanup(client.close)

        async def run_check():
            with mock.patch.object(client, 'get_status', return_value={'connected': True, 'stale': False, 'entities': [garage]}), \
                 mock.patch.object(client, '_http_json') as http_call:
                import json as _json
                req = mock.Mock(_payload={'op': 'control', 'target': '车库门', 'action': 'turn_on'})
                resp = await routes['/api/home/ha/voice'](req)
                body = _json.loads(resp.text)
                self.assertFalse(body['ok'])
                self.assertIn('不支持语音直接开关', body['text'])
                http_call.assert_not_called()

                # Compact voice status payload returns only {ok, text} without full entity bloat.
                req_st = mock.Mock(_payload={'op': 'status'})
                resp_st = await routes['/api/home/ha/voice'](req_st)
                body_st = _json.loads(resp_st.text)
                self.assertEqual(set(body_st.keys()), {'ok', 'text'})

                # Unknown op rejected cleanly.
                req_bad = mock.Mock(_payload={'op': 'delete_all'})
                resp_bad = await routes['/api/home/ha/voice'](req_bad)
                body_bad = _json.loads(resp_bad.text)
                self.assertFalse(body_bad['ok'])
                self.assertIn('不支持的智能家居操作', body_bad['text'])

        asyncio.run(run_check())

    def test_mcp_schema_valid_and_humidity_coercion(self):
        from thinksmart_client import ha_mcp

        tools = {t['name']: t for t in ha_mcp.HA_TOOLS}
        ctl_props = tools['self.home_assistant.control']['inputSchema']['properties']
        self.assertEqual(ctl_props['option']['type'], 'string')
        self.assertEqual(ctl_props['humidity']['type'], 'integer')
        self.assertEqual(ctl_props['humidity']['minimum'], 0)
        self.assertEqual(ctl_props['humidity']['maximum'], 100)

        captured = {}

        def fake_voice(payload):
            captured.update(payload)
            return '已设定'

        with mock.patch.object(ha_mcp._plugins, 'is_plugin_enabled', return_value=True), \
             mock.patch.object(ha_mcp, '_call_home_voice', side_effect=fake_voice):
            asyncio.run(ha_mcp.dispatch_ha_tool(
                'self.home_assistant.control',
                {'target': '加湿器', 'action': 'set_humidity', 'humidity': '55'},
            ))
        self.assertEqual(captured['option'], 55)
        self.assertIsInstance(captured['option'], int)

    def test_water_heater_idle_standby_and_missing_entity_keeps_ha_connected(self):
        for st in ('idle', 'standby', '关闭'):
            wh = ha._format_entity(_raw('water_heater.b', st, operation_list=['off', 'idle', 'standby', 'eco']))
            self.assertFalse(wh['is_on'], st)

        # Single deleted entity (404 on /api/states/<id>, 200 on /api/) stays connected with missing=True.
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': ['light.gone']})

        def fake_single_404(url, token, path, **kw):
            if path == '/api/states/light.gone':
                raise ha._HaHttpError('not found', status_code=404)
            if path == '/api/':
                return {'message': 'API running.'}
            raise AssertionError(path)

        with mock.patch.object(self.client, '_http_json', side_effect=fake_single_404), \
             mock.patch.object(cat, 'registry', return_value={}):
            st = self.client.get_status(force=True)
        self.assertTrue(st['connected'])
        self.assertEqual(len(st['entities']), 1)
        self.assertTrue(st['entities'][0]['missing'])

        # All-deleted multi-entity (GET /api/states returns 200 list without them) also stays connected.
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': ['light.a', 'light.b']})
        with mock.patch.object(self.client, '_http_json', return_value=[_raw('light.other', 'on')]), \
             mock.patch.object(cat, 'registry', return_value={}):
            st2 = self.client.get_status(force=True)
        self.assertTrue(st2['connected'])
        self.assertEqual([e['missing'] for e in st2['entities']], [True, True])

    def test_catalog_round2_labels_risk_led_strip_and_extra_service_cn(self):
        # Read-only lock/camera are NOT restricted; open_door switch IS restricted.
        self.assertFalse(cat.restricted('lock.entry', '门锁'))
        self.assertFalse(cat.restricted('camera.front', '门口摄像头'))
        self.assertTrue(cat.restricted('switch.open_door', '一键开门'))
        # Living LED strip switch must remain common.
        self.assertTrue(cat._common('switch', '客厅灯带', 'switch.living_led_strip', '', False))
        self.assertFalse(cat._common('switch', '状态灯', 'switch.status_led', '', False))
        # Distinct card kinds.
        self.assertEqual(cat._card_kind('虚拟开关', [('input_boolean', '虚拟开关')]), 'switch')
        self.assertEqual(cat._card_kind('北京天气', [('weather', '北京天气')]), 'temperature')
        self.assertEqual(cat._card_kind('爸爸', [('person', '爸爸')]), 'presence')
        # Chinese / case-insensitive fan & swing mode resolution.
        ac = ha._format_entity(_raw(
            'climate.ac', 'cool',
            fan_modes=['Auto', 'Low', 'Medium', 'High'],
            swing_modes=['off', 'vertical', 'both'],
        ))
        self.assertEqual(cat.extra_service(ac, 'set_fan_mode', '高风', True)[:2], ('set_fan_mode', {'fan_mode': 'High'}))
        self.assertEqual(cat.extra_service(ac, 'set_swing_mode', '上下左右', True)[:2], ('set_swing_mode', {'swing_mode': 'both'}))
        # Catalog labels clean Xiaomi prefixes identically to describe().
        rows = [
            _raw('sensor.door', 'unknown', friendly_name='门锁  门 工作状态'),
            _raw('sensor.pm', '18', friendly_name='空调  室内PM2.5实际值'),
            _raw('sensor.pmg', '优', friendly_name='空调  室内PM2.5等级'),
        ]
        idx = {
            'sensor.door': ('d1', '门锁', '玄关', False, False),
            'sensor.pm': ('d2', '空调', '客厅', False, False),
            'sensor.pmg': ('d2', '空调', '客厅', False, False),
        }
        cfg = {'entities': [], 'aliases': {}}
        out = cat.catalog(rows, idx, cfg, ha._format_entity, ha.PANEL_DOMAINS, ha.ENTITY_ID_RE)
        by_id = {m['entity_id']: m['label'] for m in out['entities']}
        self.assertEqual(by_id['sensor.door'], '门状态')
        self.assertEqual(by_id['sensor.pm'], 'PM2.5')
        self.assertEqual(by_id['sensor.pmg'], 'PM2.5等级')

    def test_features_mute_requires_bool_while_oscillate_allows_none(self):
        self.assertNotIn('media_mute', fx.available('media_player', {'supported_features': 8, 'is_volume_muted': None}))
        self.assertIn('media_mute', fx.available('media_player', {'supported_features': 8, 'is_volume_muted': False}))
        self.assertIn('fan_oscillate', fx.available('fan', {'supported_features': 2, 'oscillating': None}))

    def test_voice_compact_response_stop_cover_and_fan_percentage_on_turn_on(self):
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': ['fan.f', 'cover.c']})
        calls = []

        def fake_http(url, token, path, *, method='GET', payload=None, **kw):
            if method == 'GET' and path == '/api/states':
                return [
                    _raw('fan.f', 'off', friendly_name='客厅风扇', supported_features=1),
                    _raw('cover.c', 'opening', friendly_name='窗帘', supported_features=15),
                ]
            calls.append((path, payload))
            if 'fan' in path:
                return [_raw('fan.f', 'on', friendly_name='客厅风扇', supported_features=1, percentage=60)]
            return [_raw('cover.c', 'open', friendly_name='窗帘', supported_features=15)]

        with mock.patch.object(self.client, '_http_json', side_effect=fake_http), \
             mock.patch.object(cat, 'registry', return_value={}):
            self.client.control(entity_id='fan.f', action='turn_on', percentage=60)
            self.client.control(entity_id='cover.c', action='stop_cover')

        self.assertIn(('/api/services/fan/set_percentage', {'entity_id': 'fan.f', 'percentage': 60}), calls)
        self.assertIn(('/api/services/cover/stop_cover', {'entity_id': 'cover.c'}), calls)

    def test_round3_ssrf_mdns_ipv6_ll_and_empty_url_token_guard(self):
        # 0.0.0.0/8 and fullwidth IDNA loopback must be rejected.
        for bad in ('http://0.0.0.1:8123', 'http://0.1.2.3:8123', 'http://127。0。0。1:8123'):
            with self.assertRaises(ValueError, msg=bad):
                ha.validate_ha_url(bad)

        # mDNS host returning both IPv6 fe80:: link-local and LAN IPv4 must succeed and pin IPv4.
        fake_infos = [
            (10, 1, 6, '', ('fe80::1234%eth0', 8123, 0, 2)),
            (2, 1, 6, '', ('192.168.1.50', 8123)),
        ]
        with mock.patch('socket.getaddrinfo', return_value=fake_infos):
            pin = ha._check_resolved_host_safe('http://homeassistant.local:8123')
        self.assertEqual(pin, ('homeassistant.local', 8123, '192.168.1.50'))

        # IPv4 link-local 169.254.169.254 must STILL be rejected even alongside LAN IPv4.
        bad_infos = [
            (2, 1, 6, '', ('169.254.169.254', 8123)),
            (2, 1, 6, '', ('192.168.1.50', 8123)),
        ]
        with mock.patch('socket.getaddrinfo', return_value=bad_infos):
            with self.assertRaises(ValueError):
                ha._check_resolved_host_safe('http://evil.local:8123')

        # Empty URL must never persist an orphaned token or leak it on url_override discover.
        saved = ha.save_config(self.folder, {'url': '', 'token': 'orphan-secret'})
        self.assertEqual(saved['token'], '')
        # Even if ha.json manually had url='' + token='secret', url_override without token_override must fail.
        ha._config_path(self.folder).write_text('{"url":"","token":"manual-secret","entities":[],"aliases":{}}', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.client.test_and_discover(url_override='http://192.168.1.99:8123')

    def test_round3_voice_multimember_disambiguation_and_climate_hvac_temp(self):
        # Multi-member AC with switch & select on same device must resolve to climate.ac!
        ac = ha._format_entity(_raw('climate.ac', 'off', friendly_name='立式空调 空调', hvac_modes=['off', 'cool', 'heat'], min_temp=16, max_temp=30))
        ac['device'] = {'key': 'd1', 'name': '立式空调', 'area': '客厅', 'label': '空调', 'alias': '', 'kind': 'climate'}
        sw = ha._format_entity(_raw('switch.ac_aux', 'off', friendly_name='立式空调 电源'))
        sw['device'] = {'key': 'd1', 'name': '立式空调', 'area': '客厅', 'label': '电源', 'alias': '', 'kind': 'climate'}
        sel = ha._format_entity(_raw('select.ac_mode', '自动', friendly_name='立式空调 模式', options=['自动', '静音']))
        sel['device'] = {'key': 'd1', 'name': '立式空调', 'area': '客厅', 'label': '模式', 'alias': '', 'kind': 'climate'}
        ent, err = ha.resolve_entity('客厅的立式空调', [ac, sw, sel], require_controllable=True, action='turn_on', from_voice=True)
        self.assertEqual(err, '')
        self.assertEqual(ent['entity_id'], 'climate.ac')

        # turn_on + hvac_mode='cool' + temperature=26 sends hvac_mode in climate.set_temperature payload!
        # set_hvac_mode + hvac_mode='off' + temperature=26 sends set_hvac_mode(off), NOT set_temperature!
        ha.save_config(self.folder, {'url': 'http://ha.local:8123', 'token': 'mock-token', 'entities': ['climate.ac', 'script.goodnight', 'cover.shade']})
        calls = []

        def fake_http(url, token, path, *, method='GET', payload=None, **kw):
            if method == 'GET' and path == '/api/states':
                return [
                    _raw('climate.ac', 'off', friendly_name='立式空调', hvac_modes=['off', 'cool', 'heat'], min_temp=16, max_temp=30),
                    _raw('script.goodnight', 'off', friendly_name='晚安脚本'),
                    _raw('cover.shade', 'opening', friendly_name='客厅窗帘', supported_features=15),
                ]
            calls.append((path, payload))
            if 'climate' in path:
                return [_raw('climate.ac', payload.get('hvac_mode', 'cool'), friendly_name='立式空调', temperature=payload.get('temperature', 26), hvac_modes=['off', 'cool', 'heat'])]
            if 'script' in path:
                return [_raw('script.goodnight', 'off', friendly_name='晚安脚本')]
            return [_raw('cover.shade', 'open', friendly_name='客厅窗帘', supported_features=15)]

        with mock.patch.object(self.client, '_http_json', side_effect=fake_http), \
             mock.patch.object(cat, 'registry', return_value={}):
            self.client.control(entity_id='climate.ac', action='turn_on', hvac_mode='cool', temperature=26)
            self.client.control(entity_id='climate.ac', action='set_hvac_mode', hvac_mode='off', temperature=26)
            self.client.control(entity_id='script.goodnight', action='trigger')
            self.client.control(entity_id='cover.shade', action='pause')

        self.assertIn(('/api/services/climate/set_temperature', {'entity_id': 'climate.ac', 'temperature': 26.0, 'hvac_mode': 'cool'}), calls)
        self.assertIn(('/api/services/climate/set_hvac_mode', {'entity_id': 'climate.ac', 'hvac_mode': 'off'}), calls)
        self.assertIn(('/api/services/script/turn_on', {'entity_id': 'script.goodnight'}), calls)
        self.assertIn(('/api/services/cover/stop_cover', {'entity_id': 'cover.shade'}), calls)

    def test_round3_extra_service_mcp_safety_and_bounds(self):
        from thinksmart_client import ha_mcp

        # English -> Chinese fan_mode mapping & off-state error message.
        ac_cn = ha._format_entity(_raw('climate.ac', 'cool', fan_modes=['自动', '低', '中', '高'], supported_features=4))
        self.assertEqual(cat.extra_service(ac_cn, 'set_fan_mode', 'low', True)[:2], ('set_fan_mode', {'fan_mode': '低'}))
        self.assertEqual(cat.extra_service(ac_cn, 'set_humidity', 50, True)[:2], ('set_humidity', {'humidity': 50}))
        ac_off = ha._format_entity(_raw('climate.ac', 'off', fan_modes=['自动', '低']))
        with self.assertRaisesRegex(ValueError, '请先开启空调'):
            cat.extra_service(ac_off, 'set_fan_mode', 'low', True)

        # VOLUME_SET (bit 4) media_player supports volume_up / volume_down.
        mp = ha._format_entity(_raw('media_player.cast', 'playing', supported_features=4))
        self.assertEqual(cat.extra_service(mp, 'volume_up', None, True)[:2], ('volume_up', {}))

        # Fahrenheit thermostat without registry unit must not return inverted (45, 38) bounds.
        self.assertEqual(fx.bounds({'min_temp': 45, 'max_temp': 95}), (45, 95))

        # MCP rejects bool-as-int and inf OverflowError without crashing.
        captured = {}
        with mock.patch.object(ha_mcp._plugins, 'is_plugin_enabled', return_value=True), \
             mock.patch.object(ha_mcp, '_call_home_voice', side_effect=lambda p: (captured.update(p), 'ok')[1]):
            asyncio.run(ha_mcp.dispatch_ha_tool('self.home_assistant.control', {'target': '加湿器', 'action': 'set_humidity', 'humidity': True}))
            self.assertIs(captured['option'], True)
            asyncio.run(ha_mcp.dispatch_ha_tool('self.home_assistant.control', {'target': '加湿器', 'action': 'set_humidity', 'humidity': '1e309'}))
            self.assertEqual(captured['option'], '1e309')

    def test_admin_console_bundle_and_css_house_rules(self):
        import re
        admin_dir = Path(__file__).resolve().parents[1] / 'admin' / 'web'
        for name in ('ha_picker.js', 'ha_console.js', 'ha_admin.js'):
            text = (admin_dir / name).read_text(encoding='utf-8')
            self.assertIsNone(re.search(r'\d+\.\d+px', text), f'{name} has fractional px')
            self.assertNotIn('backdrop-filter', text, f'{name} uses backdrop-filter')

        app = mock.Mock()
        get_routes, post_routes = {}, {}
        app.router.add_get.side_effect = lambda p, h: get_routes.__setitem__(p, h)
        app.router.add_post.side_effect = lambda p, h: post_routes.__setitem__(p, h)

        class _ApiErr(Exception):
            def __init__(self, msg, status=400):
                super().__init__(msg)
                self.status = status

        class _FakeResp:
            status = 200
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            async def text(self): return '{"ok": false, "text": "没有找到叫「不存在」的设备。"}'

        admin = mock.Mock()
        admin.sess.request.return_value = _FakeResp()
        async def _json_body(_req, _max): return {'op': 'status', 'target': '不存在'}

        ha.register_admin_routes(
            app, admin, home_api='http://127.0.0.1:8095',
            no_store={'Cache-Control': 'no-store'}, json_body_fn=_json_body, api_error_cls=_ApiErr,
        )
        self.assertIn('/admin/ha_admin.js', get_routes)
        self.assertIn('/admin/api/ha/voice', post_routes)
        resp = asyncio.run(get_routes['/admin/ha_admin.js'](None))
        bundle = resp.body.decode('utf-8')
        self.assertIn('tsHaPicker', bundle)
        self.assertIn('tsHaConsole', bundle)
        self.assertIn('tsHaAdmin', bundle)
        fake_req = mock.Mock(method='POST', query={})
        with self.assertRaises(_ApiErr) as cm:
            asyncio.run(post_routes['/admin/api/ha/voice'](fake_req))
        self.assertEqual(cm.exception.status, 400)
        self.assertIn('没有找到叫「不存在」的设备', str(cm.exception))


if __name__ == '__main__':
    unittest.main()

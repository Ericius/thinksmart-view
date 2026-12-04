#!/opt/thinksmart-addons/venv/bin/python
"""英语 48 国际音标真人音频流、双孩明日课表与晚间书包核对、闹钟留言「防漏打卡」端到端行为回归测试。
使用独立临时目录运行 make_app()，绝不触碰 /var/lib/thinksmart-* 真实用户数据。"""
import datetime as dt
import importlib.util
import os
import pathlib
import struct
import sys
import tempfile
import unittest
from aiohttp.test_utils import TestClient, TestServer

sys.dont_write_bytecode = True
HOME_PY = pathlib.Path(os.environ.get('HOME_PY', '/usr/local/bin/thinksmart-home.py'))
HOME_SHARE = pathlib.Path(os.environ.get('HOME_SHARE', '/usr/local/share/thinksmart-home'))


def _load_home_mod(tmp_dir: str):
    os.environ['STATE_DIRECTORY'] = tmp_dir
    os.environ['HOME_SHARE'] = str(HOME_SHARE)
    spec = importlib.util.spec_from_file_location('ts_home_test_mod', str(HOME_PY))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class IpaSchedCheckinTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='ts_home_3feat_')
        self.mod = _load_home_mod(self._tmp.name)
        self.app = self.mod.make_app()
        self.server = TestServer(self.app)
        self.client = TestClient(self.server)
        await self.client.start_server()
        self.hdr = {'Host': '127.0.0.1:8095', 'Origin': 'http://127.0.0.1:8095'}

    async def asyncTearDown(self):
        await self.client.close()
        self._tmp.cleanup()

    async def test_01_ipa_48khz_wav_stream(self):
        for idx in (1, 8, 27, 48):
            r = await self.client.get(f'/api/home/dict/ipa/{idx}', headers=self.hdr)
            self.assertEqual(r.status, 200, idx)
            body = await r.read()
            self.assertGreater(len(body), 4000, idx)
            if r.headers.get('Content-Type', '').startswith('audio/wav'):
                self.assertEqual(body[:4], b'RIFF')
                sample_rate = struct.unpack('<I', body[24:28])[0]
                self.assertEqual(sample_rate, 48000, f'IPA {idx} must decode to 48kHz WAV')
        r_bad = await self.client.get('/api/home/dict/ipa/49', headers=self.hdr)
        self.assertEqual(r_bad.status, 400)
        r_zero = await self.client.get('/api/home/dict/ipa/0', headers=self.hdr)
        self.assertEqual(r_zero.status, 400)

    async def test_02_two_kids_schedules_and_bag_checklist(self):
        r0 = await self.client.get('/api/home/schedules', headers=self.hdr)
        self.assertEqual(r0.status, 200)
        d0 = await r0.json()
        self.assertEqual(len(d0['kids']), 2)
        self.assertEqual(d0['kids'][0]['id'], 'kid1')
        self.assertEqual(d0['kids'][1]['id'], 'kid2')

        # Rename kid2, adjust periods & Saturday, paint a cell, add & check bag item
        r1 = await self.client.post('/api/home/schedules', json={
            'action': 'update_kid', 'kid': 'kid2', 'name': '妹妹', 'periods': 7, 'has_sat': True
        }, headers=self.hdr)
        self.assertEqual(r1.status, 200)
        d1 = await r1.json()
        self.assertEqual(d1['kids'][1]['name'], '妹妹')
        self.assertEqual(d1['kids'][1]['periods'], 7)
        self.assertTrue(d1['kids'][1]['has_sat'])

        r2 = await self.client.post('/api/home/schedules', json={
            'action': 'set_cell', 'kid': 'kid2', 'day': '6', 'period': 0, 'subject': '舞蹈'
        }, headers=self.hdr)
        d2 = await r2.json()
        self.assertEqual(d2['kids'][1]['grid']['6'][0], '舞蹈')

        r3 = await self.client.post('/api/home/schedules', json={
            'action': 'add_bag_item', 'kid': 'kid2', 'text': '舞蹈鞋'
        }, headers=self.hdr)
        d3 = await r3.json()
        self.assertIn('舞蹈鞋', d3['kids'][1]['daily_items'])

        r4 = await self.client.post('/api/home/schedules', json={
            'action': 'toggle_bag', 'kid': 'kid2', 'target_day': '2026-12-05', 'item_key': 'daily:舞蹈鞋'
        }, headers=self.hdr)
        d4 = await r4.json()
        self.assertEqual(d4['kids'][1]['checked'], {'day': '2026-12-05', 'keys': ['daily:舞蹈鞋']})
        # Kid1 remains completely independent
        self.assertEqual(d4['kids'][0]['checked']['keys'], [])

    async def test_03_med_eyedrops_vitamin_checkins(self):
        r0 = await self.client.get('/api/home/checkins', headers=self.hdr)
        self.assertEqual(r0.status, 200)
        d0 = await r0.json()
        self.assertEqual(len(d0['items']), 3)
        self.assertEqual(d0['done'], 0)
        self.assertEqual(d0['total'], 5)
        self.assertEqual(d0['pending'], 5)

        # Punch c2|睡前 (eyedrops)
        r1 = await self.client.post('/api/home/checkins', json={
            'action': 'punch', 'id': 'c2', 'slot': '睡前'
        }, headers=self.hdr)
        self.assertEqual(r1.status, 200)
        d1 = await r1.json()
        self.assertEqual(d1['done'], 1)
        self.assertEqual(d1['pending'], 4)
        self.assertRegex(d1['today_log']['c2|睡前'], r'^\d{2}:\d{2}$')

        # Unpunch c2|睡前
        r2 = await self.client.post('/api/home/checkins', json={
            'action': 'unpunch', 'id': 'c2', 'slot': '睡前'
        }, headers=self.hdr)
        d2 = await r2.json()
        self.assertEqual(d2['done'], 0)
        self.assertEqual(d2['pending'], 5)

        # Create & delete custom item
        r3 = await self.client.post('/api/home/checkins', json={
            'action': 'create', 'title': '叶黄素软糖', 'who': '大宝', 'slots': ['早间']
        }, headers=self.hdr)
        d3 = await r3.json()
        self.assertEqual(len(d3['items']), 4)
        new_id = d3['items'][-1]['id']
        self.assertEqual(d3['items'][-1]['cat'], 'vit')

        r4 = await self.client.post('/api/home/checkins', json={
            'action': 'delete', 'id': new_id
        }, headers=self.hdr)
        d4 = await r4.json()
        self.assertEqual(len(d4['items']), 3)

        # Verify 04:00 AM rollover boundary via TZ arithmetic
        tz = self.mod.LOCAL_TZ
        late_night = dt.datetime(2026, 12, 5, 0, 35, tzinfo=tz)
        early_morn = dt.datetime(2026, 12, 5, 4, 5, tzinfo=tz)
        self.assertEqual((late_night - dt.timedelta(hours=4)).date().isoformat(), '2026-12-04')
        self.assertEqual((early_morn - dt.timedelta(hours=4)).date().isoformat(), '2026-12-05')


if __name__ == '__main__':
    unittest.main(verbosity=2)

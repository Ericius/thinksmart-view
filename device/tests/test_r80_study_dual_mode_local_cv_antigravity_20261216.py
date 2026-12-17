#!/opt/thinksmart-addons/venv/bin/python
"""Round 80 tests: ThinkSmart Study Companion dual-mode (on-device local CV + Mac VLM optional hybrid)."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_PARENTS = Path(__file__).resolve().parents
REPO_ROOT = _PARENTS[2] if len(_PARENTS) > 2 else Path('/')
STUDY_DIR = REPO_ROOT / 'device' / 'study'
if not STUDY_DIR.is_dir():
    STUDY_DIR = Path('/usr/local/bin')
for _p in (str(STUDY_DIR), str(REPO_ROOT / 'device' / 'system' / 'bin'), '/usr/local/bin'):
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class LocalAggregationAndHybridFusionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys_bin = REPO_ROOT / 'device' / 'system' / 'bin'
        worker_p = sys_bin / 'thinksmart_study_worker.py'
        local_p = sys_bin / 'thinksmart_study_local.py'
        if not worker_p.is_file():
            worker_p = STUDY_DIR / 'thinksmart_study_worker.py'
        if not local_p.is_file():
            local_p = STUDY_DIR / 'thinksmart_study_local.py'
        if not worker_p.is_file() or not local_p.is_file():
            raise unittest.SkipTest('study local CV modules not found')
        cls.worker = _load_mod('thinksmart_study_worker_r80', worker_p)
        cls.local = _load_mod('thinksmart_study_local_r80', local_p)

    def _frame(self, **kw):
        base = {
            'face': True, 'pose': True, 'person_obj': True,
            'phone_score': 0.0, 'book_score': 0.0, 'laptop_score': 0.0,
            'pitch': -24.0, 'yaw': 4.0, 'roll': 3.0,
            'dist_cm': 48.0, 'face_h_ratio': 0.24,
            'blink': 0.10, 'yawn': 0.05, 'gaze_away': 0.15,
            'shoulder_tilt_deg': 4.0, 'nose_shoulder_ratio': 0.42,
            'shoulder_width': 0.36, 'nose_y': 0.42,
            'emo': {'emotion': 'neutral', 'emotion_cn': '平静', 'emotion_prob': 0.82, 'valence': 0.05, 'arousal': -0.10},
        }
        base.update(kw)
        return base

    def test_01_empty_desk_returns_absent_without_vlm_escalation(self):
        frames = [self._frame(face=False, pose=False, person_obj=False) for _ in range(3)]
        res = self.worker.aggregate_burst(frames)
        self.assertFalse(res['present'])
        self.assertEqual(res['activity'], 'absent')
        self.assertFalse(res['needs_vlm'])

    def test_02_steady_head_down_paper_writing_is_focused_studying(self):
        # Normal child writing homework: looking down (-26 deg), steady head, normal blink in 1 of 3 frames
        frames = [
            self._frame(pitch=-26.0, yaw=5.0, blink=0.72),  # 1-frame natural blink
            self._frame(pitch=-27.0, yaw=3.0, blink=0.08),
            self._frame(pitch=-25.0, yaw=4.0, blink=0.10),
        ]
        res = self.worker.aggregate_burst(frames)
        self.assertTrue(res['present'])
        self.assertEqual(res['posture'], 'good')
        self.assertEqual(res['activity'], 'studying')
        self.assertTrue(res['focused'])
        self.assertFalse(res['too_close'])
        self.assertFalse(res['needs_vlm'])
        self.assertEqual(res['emotion'], 'neutral')
        self.assertEqual(res['emotion_cn'], '平静')

    def test_03_sustained_closed_eyes_and_lying_and_tilted_and_too_close(self):
        # Sustained closed eyes (2 of 3 frames) -> sleeping
        sleep_res = self.worker.aggregate_burst([
            self._frame(blink=0.65), self._frame(blink=0.70), self._frame(blink=0.20),
        ])
        self.assertEqual(sleep_res['activity'], 'sleeping')
        self.assertFalse(sleep_res['focused'])

        # Lying on desk -> lying + needs_vlm posture verify
        lie_res = self.worker.aggregate_burst([
            self._frame(nose_shoulder_ratio=0.04, face=False, pitch=None, yaw=None, roll=None, blink=None),
            self._frame(nose_shoulder_ratio=0.03, face=False, pitch=None, yaw=None, roll=None, blink=None),
            self._frame(nose_shoulder_ratio=0.05, face=False, pitch=None, yaw=None, roll=None, blink=None),
        ])
        self.assertEqual(lie_res['posture'], 'lying')
        self.assertTrue(lie_res['needs_vlm'])

        # Tilted + too close
        close_tilt = self.worker.aggregate_burst([
            self._frame(roll=26.0, dist_cm=23.0),
            self._frame(roll=25.0, dist_cm=24.0),
            self._frame(roll=8.0, dist_cm=45.0),
        ])
        self.assertEqual(close_tilt['posture'], 'tilted')
        self.assertTrue(close_tilt['too_close'])

    def test_04_phone_strong_vs_suspect_and_hybrid_fusion(self):
        # Weak single-frame phone suspect -> locally studying, escalates to Mac VLM for semantic confirmation
        sus = self.worker.aggregate_burst([
            self._frame(phone_score=0.39),
            self._frame(phone_score=0.0),
            self._frame(phone_score=0.0),
        ])
        self.assertEqual(sus['activity'], 'studying')
        self.assertTrue(sus['needs_vlm'])
        self.assertEqual(sus['vlm_reason'], 'phone_check')

        # Strong sustained phone -> locally phone + escalates
        strong = self.worker.aggregate_burst([
            self._frame(phone_score=0.58),
            self._frame(phone_score=0.62),
            self._frame(phone_score=0.10),
        ])
        self.assertEqual(strong['activity'], 'phone')
        self.assertFalse(strong['focused'])
        self.assertTrue(strong['needs_vlm'])

        # Hybrid escalation policy
        esc, reason = self.local.should_escalate_to_vlm(
            {'present': True, 'needs_vlm': False}, checks_since_vlm=2, vlm_every=4, manual=False, mac_configured=True,
        )
        self.assertFalse(esc)
        esc2, reason2 = self.local.should_escalate_to_vlm(
            {'present': True, 'needs_vlm': False}, checks_since_vlm=4, vlm_every=4, manual=False, mac_configured=True,
        )
        self.assertTrue(esc2)
        self.assertEqual(reason2, 'periodic_audit')
        esc3, _ = self.local.should_escalate_to_vlm(
            {'present': True, 'needs_vlm': True, 'vlm_reason': 'phone_check'},
            checks_since_vlm=0, vlm_every=4, manual=False, mac_configured=False,
        )
        self.assertFalse(esc3)

        # Merge preserves VLM semantics + local emotion/geometry
        merged = self.local.merge_local_and_vlm(
            {'present': True, 'posture': 'tilted', 'emotion': 'happiness', 'emotion_cn': '开心', 'valence': 0.6, 'arousal': 0.2, 'ms': 1800},
            {'present': True, 'posture': 'unknown', 'too_close': False, 'activity': 'studying', 'focused': True, 'note': '认真写作业', 'ms': 2400},
            'phone_check',
        )
        self.assertEqual(merged['engine_used'], 'hybrid')
        self.assertEqual(merged['activity'], 'studying')
        self.assertEqual(merged['posture'], 'tilted')
        self.assertEqual(merged['emotion_cn'], '开心')
        self.assertEqual(merged['local_ms'], 1800)
        self.assertEqual(merged['vlm_ms'], 2400)

    def test_04b_v2_baseline_compensation_fatigue_tilt_and_desk_proximity(self):
        # 1) Off-center desk baseline (ThinkSmart placed to left, normal yaw = +22 deg, dist = 55 cm, ns = 0.45)
        cal = self.worker.compute_baseline([
            self._frame(yaw=22.0, roll=2.0, dist_cm=55.0, face_h_ratio=0.22, nose_shoulder_ratio=0.45, shoulder_tilt_deg=3.0)
            for _ in range(3)
        ])
        self.assertAlmostEqual(cal['yaw'], 22.0, places=1)
        # Child facing paper normally at yaw=+25 (only +3 deg from baseline) -> focused studying, NOT daydreaming!
        ok_res = self.worker.aggregate_burst([
            self._frame(yaw=25.0, roll=3.0, dist_cm=52.0, face_h_ratio=0.23, nose_shoulder_ratio=0.42)
            for _ in range(3)
        ], baseline=cal, motion_score=4.5)
        self.assertTrue(ok_res['focused'])
        self.assertEqual(ok_res['activity'], 'studying')
        self.assertFalse(ok_res['too_close'])
        self.assertTrue(ok_res['metrics']['baseline_used'])

        # 2) Child leans sharply closer (36cm < 55*0.72=39.6) & slumps (ns=0.21 < 0.45*0.56=0.252) + tired emotion
        tired_emo = {'emotion': 'neutral', 'emotion_cn': '平静', 'emotion_prob': 0.7, 'valence': -0.16, 'arousal': -0.14}
        slump_res = self.worker.aggregate_burst([
            self._frame(yaw=24.0, roll=-26.0, dist_cm=36.0, nose_shoulder_ratio=0.13, emo=tired_emo)
            for _ in range(3)
        ], baseline=cal, motion_score=1.2)
        self.assertTrue(slump_res['too_close'])
        self.assertTrue(slump_res['fatigue'])
        self.assertIn('疲惫', slump_res['note'])
        self.assertTrue(slump_res['needs_vlm'])

        # 3) Severe head tilt without baseline (real child benchmark: roll=-29.9) triggers tilt_verify VLM escalation
        tilt_res = self.worker.aggregate_burst([
            self._frame(roll=-29.9, nose_shoulder_ratio=0.25)
            for _ in range(3)
        ])
        self.assertEqual(tilt_res['posture'], 'tilted')
        self.assertTrue(tilt_res['needs_vlm'])
        self.assertEqual(tilt_res['vlm_reason'], 'tilt_verify')

    def test_04c_active_writing_motion_prevents_false_sleep(self):
        # Active writing (high motion=32) with downward eyelids (blink=0.62) should NOT falsely trigger sleeping
        writing = self.worker.aggregate_burst([
            self._frame(blink=0.62, roll=-35.0, nose_shoulder_ratio=0.05, book_score=0.55)
            for _ in range(3)
        ], motion_score=32.0)
        self.assertNotEqual(writing['activity'], 'sleeping')
        self.assertEqual(writing['posture'], 'lying')
        self.assertIn('blink', writing['metrics'])

        # Still child with sustained closed eyes (motion=3.0, blink=0.68) -> sleeping + sleep_verify
        asleep = self.worker.aggregate_burst([
            self._frame(blink=0.68), self._frame(blink=0.71), self._frame(blink=0.20),
        ], motion_score=3.0)
        self.assertEqual(asleep['activity'], 'sleeping')
        self.assertTrue(asleep['needs_vlm'])
        self.assertEqual(asleep['vlm_reason'], 'sleep_verify')

    def test_04d_mixed_lying_slouch_same_side_wrists_and_absent_merge(self):
        # 1) lying + slouch + good 3-frame burst must classify as slouch (never good)
        r_mix = self.worker.aggregate_burst([
            self._frame(nose_shoulder_ratio=0.05),
            self._frame(nose_shoulder_ratio=0.16),
            self._frame(nose_shoulder_ratio=0.45),
        ])
        self.assertEqual(r_mix['posture'], 'slouch')

        # 2) Same-side keyed wrists must not spike when left wrist drops out
        r_wr = self.worker.aggregate_burst([
            self._frame(wrists={'L': (0.20, 0.80), 'R': (0.80, 0.80)}),
            self._frame(wrists={'R': (0.81, 0.80)}),
            self._frame(wrists={'L': (0.21, 0.80), 'R': (0.80, 0.81)}),
        ])
        self.assertLess(r_wr['metrics']['wrist_disp'], 0.05)

        # 3) merge_local_and_vlm must NOT copy emotion/fatigue onto absent VLM result
        loc = {'present': True, 'posture': 'good', 'emotion': 'neutral', 'emotion_cn': '平静', 'fatigue': True, 'metrics': {'motion': 1.0}}
        vlm_abs = {'present': False, 'posture': 'unknown', 'too_close': False, 'activity': 'absent', 'focused': False, 'note': '无人'}
        merged = self.local.merge_local_and_vlm(loc, vlm_abs, 'periodic_audit')
        self.assertNotIn('emotion', merged)
        self.assertNotIn('emotion_cn', merged)
        self.assertNotIn('fatigue', merged)

        # 4) Legacy v1 portrait baseline (with rot=90, no ns_v) must strip v1 nose_shoulder/face_h_ratio in portrait
        v1_port_base = {'rot': 90, 'dist_cm': 60.0, 'face_h_ratio': 0.20, 'nose_shoulder': 0.16, 'yaw': 0.0, 'roll': 0.0}
        r_v1p = self.worker.aggregate_burst([
            self._frame(dist_cm=55.0, face_h_ratio=0.356, nose_shoulder_ratio=0.42),
            self._frame(dist_cm=56.0, face_h_ratio=0.350, nose_shoulder_ratio=0.41),
            self._frame(dist_cm=55.0, face_h_ratio=0.355, nose_shoulder_ratio=0.43),
        ], baseline=v1_port_base, rot_deg=90)
        self.assertFalse(r_v1p['too_close'])
        self.assertEqual(r_v1p['posture'], 'good')

        # 5) Malformed ns_v in baseline must never crash aggregate_burst
        r_bad_nsv = self.worker.aggregate_burst([self._frame()], baseline={'ns_v': 'v2', 'rot': 90}, rot_deg=90)
        self.assertEqual(r_bad_nsv['posture'], 'good')


class DualModeStudyCompanionTests(unittest.TestCase):
    def test_05_hybrid_allows_start_without_mac_and_falls_back_cleanly(self):
        if os.name == 'nt':
            self.skipTest('POSIX-only study service test')
        study_p = STUDY_DIR / 'thinksmart-study.py'
        if not study_p.is_file():
            self.skipTest('thinksmart-study.py not found')
        with tempfile.TemporaryDirectory() as td:
            env = {'STATE_DIRECTORY': td}
            with mock.patch.dict(os.environ, env, clear=False):
                st_mod = _load_mod('thinksmart_study_r80', study_p)
                c = st_mod.Companion()
                cfg_hybrid = dict(st_mod.DEFAULTS, engine='hybrid', vision_url='http://127.0.0.1:1/study/v1', hybrid_vlm_every=2)
                cfg_mac = dict(st_mod.DEFAULTS, engine='mac', vision_url='http://127.0.0.1:1/study/v1')

                async def _run():
                    # 1) When local engine is ready, hybrid allows starting even if Mac is offline
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, 'vision_reachable', return_value=False):
                        ok_h, err_h, mac_off_h = await c.can_start_vision(cfg_hybrid)
                        self.assertTrue(ok_h)
                        self.assertEqual(err_h, '')
                        self.assertFalse(mac_off_h)
                        # Classic 'mac' mode still refuses when Mac is offline
                        ok_m, err_m, mac_off_m = await c.can_start_vision(cfg_mac)
                        self.assertFalse(ok_m)
                        self.assertTrue(mac_off_m)
                        self.assertIn('Mac', err_m)

                    # 2) Hybrid judge gracefully falls back to local when Mac raises ConnectionError
                    fake_local = {
                        'present': True, 'posture': 'good', 'too_close': False,
                        'activity': 'studying', 'focused': True, 'note': '坐姿端正，专心学习，情绪平静',
                        'needs_vlm': True, 'vlm_reason': 'phone_check',
                        'emotion': 'neutral', 'emotion_cn': '平静', 'ms': 1500, 'frames': 3, 'rot': 0,
                        'engine_used': 'local',
                    }
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, '_mac_configured', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(fake_local)), \
                            mock.patch.object(c, 'judge_mac', side_effect=ConnectionError('mac down')):
                        res = await c.judge(cfg_hybrid, [b'\xff\xd8\xff'], 0)
                        self.assertEqual(res['engine_used'], 'local_fallback')
                        self.assertEqual(res['activity'], 'studying')
                        self.assertEqual(res['emotion_cn'], '平静')

                    # 3) Hybrid judge fuses local + Mac when Mac succeeds
                    fake_vlm = {
                        'present': True, 'posture': 'good', 'too_close': False,
                        'activity': 'phone', 'focused': False, 'note': '孩子在低头看手机',
                        'ms': 2200, 'frames': 3, 'rot': 0, 'engine_used': 'mac',
                    }
                    c._mac_backoff_until = 0.0
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, '_mac_configured', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(fake_local)), \
                            mock.patch.object(c, 'judge_mac', return_value=dict(fake_vlm)):
                        res2 = await c.judge(cfg_hybrid, [b'\xff\xd8\xff'], 0)
                        self.assertEqual(res2['engine_used'], 'hybrid')
                        self.assertEqual(res2['activity'], 'phone')
                        self.assertEqual(res2['emotion_cn'], '平静')
                        self.assertEqual(res2['vlm_reason'], 'phone_check')

                asyncio.run(_run())

    def test_06_cloud_hybrid_catalog_encoding_accuracy_and_fallback(self):
        if os.name == 'nt':
            self.skipTest('POSIX-only study service test')
        study_p = STUDY_DIR / 'thinksmart-study.py'
        if not study_p.is_file():
            self.skipTest('thinksmart-study.py not found')
        import base64
        import io
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            hub_yaml = Path(td) / 'hub.yaml'
            hub_yaml.write_text(
                'selected_module:\n'
                '  LLM: DeepSeekLLM\n'
                'LLM:\n'
                '  ClaudeCLI:\n'
                '    type: claude_cli\n'
                '  BadKeyLLM:\n'
                '    api_key: 你的api_key\n'
                '    url: https://example.com/v1\n'
                '    model_name: bad-model\n'
                '  DeepSeekLLM:\n'
                '    api_key: sk-test-deepseek-secret-9999\n'
                '    url: http://127.0.0.1:55522/v1\n'
                '    model_name: deepseek-v4.1-flash-sg\n'
                '  OpenAILLM:\n'
                '    api_key: sk-test-openai-secret-8888\n'
                '    url: http://127.0.0.1:55522/v1\n'
                '    model_name: gpt-6.1-terra\n',
                encoding='utf-8',
            )
            env = {'STATE_DIRECTORY': td, 'STUDY_HUB_CONFIG': str(hub_yaml)}
            with mock.patch.dict(os.environ, env, clear=False):
                st_mod = _load_mod('thinksmart_study_r80_cloud', study_p)
                st_mod._HUB_LLM_CACHE = (None, None)
                c = st_mod.Companion()

                # 1) Catalog & public info never expose api_key
                cfg_ch = dict(st_mod.DEFAULTS, engine='cloud_hybrid', cloud_llm_entry='')
                pub = st_mod.public_cloud_llm_info(cfg_ch)
                self.assertTrue(pub['ready'])
                self.assertEqual(pub['active_entry'], 'DeepSeekLLM')
                self.assertEqual(pub['active_model'], 'deepseek-v4.1-flash-sg')
                self.assertEqual(len(pub['options']), 2)
                self.assertNotIn('sk-test', json.dumps(pub))

                # Explicit entry override '' follows hub selected even if cfg chose OpenAILLM
                cfg_oai = dict(cfg_ch, cloud_llm_entry='OpenAILLM')
                self.assertEqual(st_mod.resolve_cloud_llm(cfg_oai)['entry'], 'OpenAILLM')
                self.assertEqual(st_mod.resolve_cloud_llm(cfg_oai, entry_override='')['entry'], 'DeepSeekLLM')

                # 2) Native-resolution upright frame encoder (1280x720 rotated 90 CW -> 720x1280, zero downscale)
                buf = io.BytesIO()
                Image.new('RGB', (1280, 720), (40, 120, 200)).save(buf, format='JPEG', quality=92)
                b64s = st_mod._encode_cloud_frames_b64([buf.getvalue()], 90)
                self.assertEqual(len(b64s), 1)
                with Image.open(io.BytesIO(base64.b64decode(b64s[0]))) as out_im:
                    self.assertEqual(out_im.size, (720, 1280))
                # rot=0 passes raw bytes untouched
                b64_raw = st_mod._encode_cloud_frames_b64([buf.getvalue()], 0)
                self.assertEqual(base64.b64decode(b64_raw[0]), buf.getvalue())

                # 3) Sensor hint formatting
                hint = st_mod._cloud_sensor_hint(
                    {'posture': 'slouch', 'metrics': {'dist_cm': 34.2, 'phone_score': 0.35, 'blink': 0.56}},
                    lux=6.4,
                )
                self.assertIn('34cm', hint)
                self.assertIn('手机', hint)
                self.assertIn('6.4lux', hint)

                async def _run():
                    # Empty desk -> 0 cloud calls
                    absent_local = {
                        'present': False, 'posture': 'unknown', 'too_close': False,
                        'activity': 'absent', 'focused': False, 'note': '书桌前暂未检测到人',
                        'needs_vlm': False, 'ms': 800, 'frames': 3, 'rot': 0, 'engine_used': 'local',
                    }
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(absent_local)), \
                            mock.patch.object(c, 'judge_cloud_llm', side_effect=AssertionError('must not call cloud on empty desk')):
                        r_abs = await c.judge(cfg_ch, [b'\xff\xd8\xff'], 0)
                        self.assertFalse(r_abs['present'])

                    # Present child (even when needs_vlm=False) -> ALWAYS calls cloud for maximum accuracy!
                    present_local = {
                        'present': True, 'posture': 'good', 'too_close': False,
                        'activity': 'studying', 'focused': True, 'note': '坐姿端正',
                        'needs_vlm': False, 'emotion': 'neutral', 'emotion_cn': '平静',
                        'fatigue': False, 'ms': 1400, 'frames': 3, 'rot': 0, 'engine_used': 'local',
                    }
                    fake_cloud = {
                        'present': True, 'posture': 'slouch', 'too_close': True,
                        'activity': 'studying', 'focused': True, 'note': '低头弯腰写作业，离书本较近',
                        'ms': 1600, 'frames': 3, 'rot': 0, 'engine_used': 'cloud_llm',
                        'cloud_model': 'deepseek-v4.1-flash-sg', 'cloud_tokens': 820,
                    }
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(present_local)), \
                            mock.patch.object(c, 'judge_cloud_llm', return_value=dict(fake_cloud)) as m_cloud:
                        r_ch = await c.judge(cfg_ch, [b'\xff\xd8\xff'], 0)
                        self.assertEqual(m_cloud.call_count, 1)
                        self.assertEqual(r_ch['engine_used'], 'cloud_hybrid')
                        self.assertEqual(r_ch['posture'], 'slouch')
                        self.assertEqual(r_ch['emotion_cn'], '平静')
                        self.assertEqual(r_ch['cloud_model'], 'deepseek-v4.1-flash-sg')
                        self.assertEqual(r_ch['vlm_reason'], 'cloud_always')

                    # Cloud error -> graceful fallback to local
                    c._cloud_backoff_until = 0.0
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(present_local)), \
                            mock.patch.object(c, 'judge_cloud_llm', side_effect=ConnectionError('cloud 502')):
                        r_fb = await c.judge(cfg_ch, [b'\xff\xd8\xff'], 0)
                        self.assertEqual(r_fb['engine_used'], 'local_fallback')
                        self.assertIn('cloud_err', r_fb['vlm_reason'])

                    # Consecutive local issue bypasses backoff and retries once so cloud confirms before reminder
                    bad_local = dict(present_local, posture='slouch', too_close=True, note='弯腰离太近')
                    c.streak['posture'] = 1
                    c._cloud_backoff_until = 1e18  # active backoff window
                    confirm_cloud = dict(fake_cloud, posture='good', too_close=False, note='正常低头写作业')
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(bad_local)), \
                            mock.patch.object(c, 'judge_cloud_llm', side_effect=[ConnectionError('transient'), dict(confirm_cloud)]) as m_conf:
                        r_conf = await c.judge(cfg_ch, [b'\xff\xd8\xff'], 0)
                        self.assertEqual(m_conf.call_count, 2)
                        self.assertEqual(r_conf['engine_used'], 'cloud_hybrid')
                        self.assertEqual(r_conf['vlm_reason'], 'local_consecutive_confirm')
                        self.assertEqual(r_conf['posture'], 'good')
                        self.assertEqual(c._cloud_backoff_until, 0.0)
                        self.assertEqual(c._local_issue_streak['posture'], 0)

                    # Pure 'local' mode NEVER calls cloud even on consecutive local issues
                    cfg_local = dict(st_mod.DEFAULTS, engine='local')
                    with mock.patch.object(c, 'local_ready', return_value=True), \
                            mock.patch.object(c, 'judge_local', return_value=dict(bad_local)), \
                            mock.patch.object(c, 'judge_cloud_llm', side_effect=AssertionError('local must stay 100% offline')):
                        r_loc = await c.judge(cfg_local, [b'\xff\xd8\xff'], 0)
                        self.assertEqual(r_loc['engine_used'], 'local')

                asyncio.run(_run())


class StudyLocalBundleInstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys_bin = REPO_ROOT / 'device' / 'system' / 'bin'
        if not sys_bin.is_dir():
            sys_bin = Path('/usr/local/bin')
        ota_p = sys_bin / 'thinksmart_ota.py'
        deps_p = sys_bin / 'thinksmart_deps.py'
        if not ota_p.is_file() or not deps_p.is_file():
            raise unittest.SkipTest('thinksmart_ota / thinksmart_deps not found')
        cls.ota = _load_mod('thinksmart_ota_r80', ota_p)
        cls.deps = _load_mod('thinksmart_deps_r80', deps_p) if os.name != 'nt' else None
        builder_p = REPO_ROOT / 'tools' / 'build_study_local_bundle.py'
        cls.builder = _load_mod('build_study_local_bundle_r80', builder_p) if builder_p.is_file() else None

    def test_07_ota_protects_study_local_and_validates_payloads(self):
        self.assertTrue(self.ota.is_protected_user_path('/opt/thinksmart-study-local'))
        self.assertTrue(self.ota.is_protected_user_path('/opt/thinksmart-study-local/models/face_landmarker.task'))
        for act in ('study-local-status', 'study-local-uninstall'):
            p, err = self.ota.validate_ota_payload({'action': act})
            self.assertIsNone(err)
            self.assertEqual(p, {'action': act})
        p_in, err_in = self.ota.validate_ota_payload({'action': 'study-local-install', 'force': True})
        self.assertIsNone(err_in)
        self.assertEqual(p_in, {'action': 'study-local-install', 'force': True})
        _, bad_err = self.ota.validate_ota_payload({'action': 'study-local-install', 'force': 'yes'})
        self.assertIsNotNone(bad_err)

    def test_08_bundle_builder_install_rollback_and_uninstall(self):
        if os.name == 'nt':
            self.skipTest('POSIX-only bundle install/uninstall sandbox test')
        import hashlib
        import io
        import tarfile

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            src_dir = td_p / 'src'
            for m in ('face_landmarker.task', 'pose_landmarker_full.task', 'nanodet-plus-m_416.onnx', 'enet_b0_8_va_mtl.onnx'):
                p = src_dir / 'models' / m
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b'M' * 120000)
            for pkg in ('mediapipe', 'onnxruntime', 'google/protobuf'):
                p = src_dir / 'site-packages' / pkg / '__init__.py'
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text('# stub\n', encoding='utf-8')
            # Add forbidden/cache files to ensure builder strips them
            (src_dir / 'site-packages' / 'cv2').mkdir(parents=True, exist_ok=True)
            (src_dir / 'site-packages' / 'cv2' / '__init__.py').write_text('x', encoding='utf-8')
            (src_dir / 'site-packages' / 'mediapipe' / '__pycache__').mkdir(parents=True, exist_ok=True)
            (src_dir / 'site-packages' / 'mediapipe' / '__pycache__' / 'a.pyc').write_bytes(b'pyc')

            out_dir = td_p / 'dist'
            if self.builder is not None:
                rc_b = self.builder.main(['--src', str(src_dir), '--version', '2.0.0', '--out-dir', str(out_dir)])
                self.assertEqual(rc_b, 0)
                tar_p = out_dir / 'thinksmart-study-local-arm64-v2.tar.gz'
                sha_p = out_dir / 'thinksmart-study-local-arm64-v2.tar.gz.sha256'
                self.assertTrue(tar_p.is_file())
                self.assertTrue(sha_p.is_file())
                with tarfile.open(tar_p, 'r:gz') as tf:
                    names = tf.getnames()
                    self.assertIn('manifest.json', names)
                    self.assertFalse(any('cv2' in n or '__pycache__' in n for n in names))
                tar_bytes = tar_p.read_bytes()
                tar_sha = sha_p.read_text(encoding='utf-8').split()[0]
            else:
                # Build synthetic tarball directly when running standalone on device without tools/
                out_dir.mkdir(parents=True, exist_ok=True)
                tar_p = out_dir / 'thinksmart-study-local-arm64-v2.tar.gz'
                man = json.dumps({'schema': 1, 'version': '2.0.0', 'profile': 'pro'}).encode('utf-8')
                with tarfile.open(tar_p, 'w:gz') as tf:
                    mi = tarfile.TarInfo('manifest.json')
                    mi.size = len(man)
                    tf.addfile(mi, io.BytesIO(man))
                    for top in ('models', 'site-packages'):
                        for fp in (src_dir / top).rglob('*'):
                            if fp.is_file() and 'cv2' not in fp.parts and '__pycache__' not in fp.parts:
                                tf.add(fp, arcname=fp.relative_to(src_dir).as_posix())
                tar_bytes = tar_p.read_bytes()
                tar_sha = hashlib.sha256(tar_bytes).hexdigest()

            root_dir = td_p / 'rootfs'
            state_dir = td_p / 'state'
            worker_stub = root_dir / 'usr' / 'local' / 'bin' / 'thinksmart_study_worker.py'
            worker_stub.parent.mkdir(parents=True, exist_ok=True)
            worker_stub.write_text('#!/usr/bin/env python3\n', encoding='utf-8')

            rel_json = json.dumps([{
                'tag_name': 'v1.2.3',
                'draft': False,
                'assets': [
                    {
                        'name': 'thinksmart-study-local-arm64-v2.tar.gz',
                        'size': len(tar_bytes),
                        'digest': f'sha256:{tar_sha}',
                        'browser_download_url': 'https://github.com/fubin0478/thinksmart-view/releases/download/v1.2.3/thinksmart-study-local-arm64-v2.tar.gz',
                    }
                ],
            }]).encode('utf-8')

            def _fake_dl(url, *, max_bytes, dest_file=None, **_kw):
                if 'releases?per_page=' in url:
                    return rel_json
                if dest_file is not None:
                    dest_file.write_bytes(tar_bytes)
                    return b''
                return tar_bytes

            # 1) Before install: not installed
            st0 = self.deps.collect_study_local_status(state_dir=state_dir, root_prefix=str(root_dir), job_active_fn=lambda _u: False)
            self.assertFalse(st0['installed'])
            self.assertEqual(st0['disk_bytes'], 0)

            # 2) Bad SHA-256 aborts cleanly
            bad_rel = json.dumps([{
                'tag_name': 'v1.2.3',
                'draft': False,
                'assets': [{
                    'name': 'thinksmart-study-local-arm64-v2.tar.gz',
                    'size': len(tar_bytes),
                    'digest': 'sha256:' + ('0' * 64),
                    'browser_download_url': 'https://github.com/fubin0478/thinksmart-view/releases/download/v1.2.3/thinksmart-study-local-arm64-v2.tar.gz',
                }],
            }]).encode('utf-8')
            rc_bad = self.deps.run_study_local_install(
                state_dir=state_dir, root_prefix=str(root_dir),
                download_fn=lambda u, **kw: bad_rel if 'releases?' in u else _fake_dl(u, **kw),
                selftest_fn=lambda _d, **_kw: (True, 'ok', {}),
            )
            self.assertEqual(rc_bad, 1)
            self.assertFalse((root_dir / 'opt' / 'thinksmart-study-local').exists())

            # 3) Happy-path install succeeds and reports Pro + disk_bytes
            rc_ok = self.deps.run_study_local_install(
                state_dir=state_dir, root_prefix=str(root_dir),
                download_fn=_fake_dl,
                selftest_fn=lambda _d, **_kw: (True, 'load=1200ms', {'pose': 'full'}),
            )
            self.assertEqual(rc_ok, 0)
            st1 = self.deps.collect_study_local_status(state_dir=state_dir, root_prefix=str(root_dir), job_active_fn=lambda _u: False)
            self.assertTrue(st1['installed'])
            self.assertEqual(st1['profile'], 'pro')
            self.assertEqual(st1['release_tag'], 'v1.2.3')
            self.assertGreater(st1['disk_bytes'], 400000)

            # 4) Failed selftest during reinstall rolls back to existing good install
            rc_rb = self.deps.run_study_local_install(
                force=True, state_dir=state_dir, root_prefix=str(root_dir),
                download_fn=_fake_dl,
                selftest_fn=lambda _d, **_kw: (False, 'SIGILL mock', {}),
            )
            self.assertEqual(rc_rb, 1)
            st_rb = self.deps.collect_study_local_status(state_dir=state_dir, root_prefix=str(root_dir), job_active_fn=lambda _u: False)
            self.assertTrue(st_rb['installed'])

            # 5) Uninstall removes /opt/thinksmart-study-local and reclaims all disk_bytes
            u_res = self.deps.run_study_local_uninstall(
                state_dir=state_dir, root_prefix=str(root_dir), job_active_fn=lambda _u: False,
            )
            self.assertTrue(u_res['ok'])
            self.assertFalse(u_res['installed'])
            self.assertGreater(u_res['freed_bytes'], 400000)
            self.assertEqual(u_res['disk_bytes'], 0)
            self.assertFalse((root_dir / 'opt' / 'thinksmart-study-local').exists())

    def test_09_clash_and_muse_uninstall_and_ota_card_order(self):
        # 1) OTA payload validation accepts clash-uninstall
        p_cu, err_cu = self.ota.validate_ota_payload({'action': 'clash-uninstall'})
        self.assertIsNone(err_cu)
        self.assertEqual(p_cu, {'action': 'clash-uninstall'})

        # 2) Admin HTML places cfgOtaCard strictly ABOVE cfgDepsCard & provides uninstall buttons for Clash/Muse/Study only
        adm_html = REPO_ROOT / 'device' / 'admin' / 'web' / 'index.html'
        if not adm_html.is_file():
            adm_html = Path('/usr/local/share/thinksmart-admin/index.html')
        if adm_html.is_file():
            html = adm_html.read_text(encoding='utf-8')
            pos_ota = html.find('id="cfgOtaCard"')
            pos_deps = html.find('id="cfgDepsCard"')
            self.assertGreater(pos_ota, 0)
            self.assertGreater(pos_deps, pos_ota)
            for bid in ('btnClashUninstall', 'btnMuseUninstallSdk', 'btnStudyLocalUninstall'):
                self.assertIn(f'id="{bid}"', html)
            self.assertNotIn('btnDepsUninstall', html)

        if os.name == 'nt':
            return

        # 3) Clash sandbox uninstall removes binary/UI/geoip, reclaims bytes, preserves user config.yaml & subscription.json
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            root_d = td_p / 'rootfs'
            st_d = td_p / 'state'
            (root_d / 'usr' / 'bin').mkdir(parents=True, exist_ok=True)
            (root_d / 'etc' / 'systemd' / 'system').mkdir(parents=True, exist_ok=True)
            (root_d / 'etc' / 'mihomo' / 'ui').mkdir(parents=True, exist_ok=True)
            (root_d / 'usr' / 'bin' / 'mihomo').write_bytes(b'\x7fELF' + b'X' * 200000)
            os.chmod(root_d / 'usr' / 'bin' / 'mihomo', 0o755)
            (root_d / 'etc' / 'systemd' / 'system' / 'mihomo.service').write_text('[Unit]\n', encoding='utf-8')
            (root_d / 'etc' / 'mihomo' / 'ui' / 'index.html').write_text('<html>ui</html>', encoding='utf-8')
            (root_d / 'etc' / 'mihomo' / 'country.mmdb').write_bytes(b'M' * 50000)
            (root_d / 'etc' / 'mihomo' / 'geosite.dat').write_bytes(b'G' * 60000)
            (root_d / 'etc' / 'mihomo' / 'config.yaml').write_text('mixed-port: 7890\n', encoding='utf-8')
            (root_d / 'etc' / 'mihomo' / 'subscription.json').write_text('{"source":"url"}\n', encoding='utf-8')

            st_before = self.deps.collect_clash_status(
                state_dir=st_d, root_prefix=str(root_d),
                unit_active_fn=lambda _u: False, unit_enabled_fn=lambda _u: False, job_active_fn=lambda _u: False,
            )
            self.assertTrue(st_before['installed'])
            self.assertGreater(st_before['disk_bytes'], 300000)

            res_u = self.deps.run_clash_uninstall(
                state_dir=st_d, root_prefix=str(root_d),
                unit_active_fn=lambda _u: False, unit_enabled_fn=lambda _u: False, job_active_fn=lambda _u: False,
            )
            self.assertTrue(res_u['ok'])
            self.assertFalse(res_u['installed'])
            self.assertFalse(res_u['has_files'])
            self.assertGreater(res_u['freed_bytes'], 300000)
            self.assertEqual(res_u['disk_bytes'], 0)
            self.assertFalse((root_d / 'usr' / 'bin' / 'mihomo').exists())
            self.assertFalse((root_d / 'etc' / 'mihomo' / 'ui').exists())
            self.assertTrue((root_d / 'etc' / 'mihomo' / 'config.yaml').is_file())
            self.assertTrue((root_d / 'etc' / 'mihomo' / 'subscription.json').is_file())

        # 4) Muse sandbox uninstall removes venv + storage.img cleanly while preserving token proxy.conf
        muse_ctl = REPO_ROOT / 'device' / 'system' / 'sbin' / 'thinksmart-muse-ctl'
        if not muse_ctl.is_file():
            muse_ctl = Path('/usr/local/sbin/thinksmart-muse-ctl')
        if muse_ctl.is_file():
            import subprocess
            with tempfile.TemporaryDirectory() as td:
                td_p = Path(td)
                opt_m = td_p / 'opt_muse'
                venv_py = opt_m / 'venv' / 'bin' / 'python'
                venv_py.parent.mkdir(parents=True, exist_ok=True)
                venv_py.write_text('#!/bin/sh\n', encoding='utf-8')
                os.chmod(venv_py, 0o755)
                (opt_m / 'venv' / 'blob.bin').write_bytes(b'B' * 150000)
                st_m = td_p / 'state'
                st_m.mkdir(parents=True, exist_ok=True)
                img_p = td_p / 'storage.img'
                img_p.write_bytes(b'I' * 200000)
                mnt_p = td_p / 'space'
                mnt_p.mkdir(parents=True, exist_ok=True)
                proxy_p = td_p / 'proxy.conf'
                proxy_p.write_text('[Service]\nEnvironment=MUSE_SDK_TOKEN=mgst_keep\n', encoding='utf-8')
                env_m = {
                    **os.environ,
                    'THINKSMART_MUSE_VENV': str(opt_m / 'venv'),
                    'THINKSMART_MUSE_STATE_DIR': str(st_m),
                    'THINKSMART_MUSE_RUN_DIR': str(td_p / 'run'),
                    'THINKSMART_MUSE_CTL_RUN_DIR': str(td_p / 'ctl_run'),
                    'THINKSMART_MUSE_STORAGE_IMG': str(img_p),
                    'THINKSMART_MUSE_STORAGE_MOUNT': str(mnt_p),
                    'THINKSMART_MUSE_PROXY_CONF': str(proxy_p),
                }
                for k in ('SUDO_UID', 'SUDO_USER', 'INVOCATION_ID'):
                    env_m.pop(k, None)
                r1 = subprocess.run([sys.executable, '-B', str(muse_ctl), 'status'], env=env_m, capture_output=True, text=True, check=True)
                ms1 = json.loads(r1.stdout.strip().splitlines()[-1])
                self.assertTrue(ms1['installed'])
                self.assertGreater(ms1['disk_bytes'], 300000)

                r2 = subprocess.run([sys.executable, '-B', str(muse_ctl), 'uninstall'], env=env_m, capture_output=True, text=True, check=True)
                ms2 = json.loads(r2.stdout.strip().splitlines()[-1])
                self.assertTrue(ms2['ok'])
                self.assertFalse(ms2['installed'])
                self.assertFalse(ms2['has_files'])
                self.assertGreater(ms2['freed_bytes'], 300000)
                self.assertEqual(ms2['disk_bytes'], 0)
                self.assertFalse(opt_m.exists())
                self.assertFalse(img_p.exists())
                self.assertTrue(proxy_p.is_file())

                # 5) After uninstall, _mount-storage must NOT recreate storage.img when venv is absent
                r3 = subprocess.run([sys.executable, '-B', str(muse_ctl), '_mount-storage'], env=env_m, capture_output=True, text=True, check=True)
                self.assertEqual(r3.returncode, 0)
                self.assertFalse(img_p.exists())

    def test_10_deep_audit_hardening_regressions(self):
        # 1) Admin HTML hardening markers
        adm_html = REPO_ROOT / 'device' / 'admin' / 'web' / 'index.html'
        if not adm_html.is_file():
            adm_html = Path('/usr/local/share/thinksmart-admin/index.html')
        if adm_html.is_file():
            html = adm_html.read_text(encoding='utf-8')
            self.assertIn('_studyLocalBusy = false;', html)
            self.assertIn('_studyCalBusy = false;', html)
            self.assertIn('btnStudyLocalGoPlugins', html)
            self.assertIn('b._reqId === reqId', html)
            self.assertIn("'btnStudyClearCal'", html)
            self.assertIn('stopStudyLocalPoll();', html)

        # 2) thinksmart-ota-ctl _SHARED_LIB_MODS includes study_local & study_worker
        ota_ctl_p = REPO_ROOT / 'device' / 'system' / 'sbin' / 'thinksmart-ota-ctl'
        if not ota_ctl_p.is_file():
            ota_ctl_p = Path('/usr/local/sbin/thinksmart-ota-ctl')
        if ota_ctl_p.is_file():
            ota_src = ota_ctl_p.read_text(encoding='utf-8')
            self.assertIn("'/usr/local/bin/thinksmart_study_local.py': {'study'}", ota_src)
            self.assertIn("'/usr/local/bin/thinksmart_study_worker.py': {'study'}", ota_src)

        if os.name == 'nt':
            return

        # 3) Cloud error redaction & SSRF URL guard in thinksmart-study.py
        study_p = STUDY_DIR / 'thinksmart-study.py'
        if study_p.is_file():
            study_mod = _load_mod('r80_study_mod_hardening', study_p)
            secret_key = 'sk' + '-realtestsecretkey1234567890abcdef'
            msg_long = ('x' * 205) + f'Incorrect API key provided: {secret_key}'
            red = study_mod._redact_cloud_err(msg_long, secret_key)
            self.assertNotIn('realtestsecret', red)
            fake_gkey = 'AIza' + 'SyTestKey1234567890'
            self.assertNotIn('SyTestKey123456', study_mod._redact_cloud_err(f'bad {fake_gkey}?key=mysecret123', 'short8ch'))
            self.assertNotIn('mysecret123', study_mod._redact_cloud_err('https://x?key=mysecret123&a=1', ''))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://169.254.169.254/latest/meta-data'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://[::ffff:127.0.0.1]:8093/api/study'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://[::ffff:169.254.169.254]/latest/meta-data'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://localhost.:8093/api/study'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://foo.localhost:8093/v1'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://127.1:8093/v1'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://0x7f000001:8093/v1'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://:@api.deepseek.com/v1'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://127.0.0.1:7890/v1'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('http://127.0.0.1:8093/api/study'))
            self.assertFalse(study_mod._is_safe_cloud_llm_url('https://api.example.com/v1?foo=bar'))
            self.assertTrue(study_mod._is_safe_cloud_llm_url('https://api.deepseek.com/v1'))
            self.assertTrue(study_mod._is_loopback_or_private_url('http://100.64.1.2:8080/v1'))

        # 4) Semver parsing for major-only asset names & stray-digit rejection
        self.assertEqual(self.deps._parse_semver_tuple('v2'), (2, 0, 0))
        self.assertIsNone(self.deps._parse_semver_tuple('alpha-20250101'))
        self.assertIsNone(self.deps._parse_semver_tuple('arm64-v2'))
        self.assertFalse(self.deps._is_version_newer('v2', '2.0.0'))
        self.assertTrue(self.deps._is_version_newer('v3', '2.0.0'))
        self.assertTrue(self.deps._is_version_newer('v1.19.35', 'v1.19.35-beta.1'))

        # 5) Fail-closed SHA-256 on remote study-local install & path-traversal rejection in tar extraction
        import io
        import tarfile
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            root_d = td_p / 'rootfs'
            st_d = td_p / 'state'
            no_sha_rel = json.dumps([{
                'tag_name': 'v1.2.3', 'draft': False, 'prerelease': False,
                'assets': [{
                    'name': 'thinksmart-study-local-arm64-v2.tar.gz',
                    'size': 1024,
                    'browser_download_url': 'https://github.com/fubin0478/thinksmart-view/releases/download/v1.2.3/thinksmart-study-local-arm64-v2.tar.gz',
                }],
            }]).encode('utf-8')
            rc_nosha = self.deps.run_study_local_install(
                state_dir=st_d, root_prefix=str(root_d),
                download_fn=lambda _u, **_kw: no_sha_rel,
                selftest_fn=lambda _d, **_kw: (True, 'ok', {}),
            )
            self.assertEqual(rc_nosha, 1)

            # Malicious absolute path must NOT be stripped by lstrip('./')
            evil_tar = td_p / 'evil.tar.gz'
            with tarfile.open(evil_tar, 'w:gz') as tf:
                ti = tarfile.TarInfo('/models/evil.onnx')
                ti.size = 4
                tf.addfile(ti, io.BytesIO(b'evil'))
            with self.assertRaises(RuntimeError):
                self.deps._safe_extract_study_local_tar(evil_tar, td_p / 'out_evil')

    def test_17_ota_incoming_manifest_and_legacy_system_bin_study_worker_delivery(self):
        # 1) Both study_local and study_worker live in device/system/bin so legacy v1.2.0-v1.2.3 OTAs
        #    (which dynamically glob system/bin/*) deliver them in a single upgrade hop.
        sys_bin = REPO_ROOT / 'device' / 'system' / 'bin'
        if sys_bin.is_dir():
            self.assertTrue((sys_bin / 'thinksmart_study_local.py').is_file())
            self.assertTrue((sys_bin / 'thinksmart_study_worker.py').is_file())
            ota_mod = _load_mod('r80_ota_mod_check', sys_bin / 'thinksmart_ota.py')
            m_map = {it['remote_path']: it for it in ota_mod.collect_device_manifest(REPO_ROOT / 'device')}
            self.assertIn('/usr/local/bin/thinksmart_study_local.py', m_map)
            self.assertIn('/usr/local/bin/thinksmart_study_worker.py', m_map)
            self.assertEqual(m_map['/usr/local/bin/thinksmart_study_local.py']['mode'], 0o644)
            self.assertEqual(m_map['/usr/local/bin/thinksmart_study_worker.py']['mode'], 0o755)

        if os.name == 'nt':
            return

        # 2) thinksmart-ota-ctl _collect_release_manifest prefers incoming release's manifest
        #    and enforces protected-user-path and dev_dir containment invariants.
        ota_ctl_p = REPO_ROOT / 'device' / 'system' / 'sbin' / 'thinksmart-ota-ctl'
        if not ota_ctl_p.is_file():
            ota_ctl_p = Path('/usr/local/sbin/thinksmart-ota-ctl')
        if not ota_ctl_p.is_file():
            self.skipTest('thinksmart-ota-ctl not found')
        import importlib.machinery
        loader = importlib.machinery.SourceFileLoader('r80_ota_ctl_mod', str(ota_ctl_p))
        spec = importlib.util.spec_from_loader('r80_ota_ctl_mod', loader)
        assert spec and spec.loader
        ctl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ctl)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            dev_d = td_p / 'dev'
            (dev_d / 'system' / 'bin').mkdir(parents=True)
            (dev_d / 'brandnew').mkdir(parents=True)
            new_f = dev_d / 'brandnew' / 'future_helper.py'
            new_f.write_text('print("future")\n', encoding='utf-8')
            (dev_d / 'system' / 'bin' / 'thinksmart_ota.py').write_text(
                'from pathlib import Path\n'
                'def collect_device_manifest(dev_dir, root_prefix="", hardware_model=""):\n'
                '    p = Path(dev_dir) / "brandnew" / "future_helper.py"\n'
                '    return [{"module": "study", "local_path": str(p), "remote_path": "/usr/local/bin/future_helper.py", '
                '"disk_path": str(Path(root_prefix) / "usr/local/bin/future_helper.py"), "owner": "root", "mode": 0o755, "sha256": ""}]\n',
                encoding='utf-8',
            )
            sb = td_p / 'sb'
            res_m = ctl._collect_release_manifest(dev_d, root_prefix=str(sb), hardware_model='cd-18781y')
            self.assertEqual([x['remote_path'] for x in res_m], ['/usr/local/bin/future_helper.py'])
            self.assertEqual(len(res_m[0]['sha256']), 64)
            self.assertTrue(res_m[0]['disk_path'].startswith(str(sb)))

            # Incoming manifest attempting to overwrite a protected user path must be hard-rejected
            (dev_d / 'system' / 'bin' / 'thinksmart_ota.py').write_text(
                'from pathlib import Path\n'
                'def collect_device_manifest(dev_dir, root_prefix="", hardware_model=""):\n'
                '    p = Path(dev_dir) / "brandnew" / "future_helper.py"\n'
                '    return [{"module": "configs", "local_path": str(p), "remote_path": "/etc/thinksmart-plugins.json", '
                '"disk_path": "/etc/thinksmart-plugins.json", "owner": "root", "mode": 0o644, "sha256": ""}]\n',
                encoding='utf-8',
            )
            with self.assertRaises(RuntimeError):
                ctl._collect_release_manifest(dev_d, root_prefix=str(sb), hardware_model='cd-18781y')

            # Incoming manifest attempting to read outside dev_dir must be hard-rejected
            outside = td_p / 'secret.txt'
            outside.write_text('secret', encoding='utf-8')
            (dev_d / 'system' / 'bin' / 'thinksmart_ota.py').write_text(
                f'def collect_device_manifest(dev_dir, root_prefix="", hardware_model=""):\n'
                f'    return [{{"module": "system", "local_path": {str(outside)!r}, "remote_path": "/usr/local/bin/leak.txt", '
                f'"disk_path": "/usr/local/bin/leak.txt", "owner": "root", "mode": 0o644, "sha256": ""}}]\n',
                encoding='utf-8',
            )
            with self.assertRaises(RuntimeError):
                ctl._collect_release_manifest(dev_d, root_prefix=str(sb), hardware_model='cd-18781y')


if __name__ == '__main__':
    unittest.main()

"""Independent v2.1.2..v2.1.3 deep audit regression suite (all 5 domains)."""
from __future__ import annotations

import asyncio
import datetime as dt
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np

DEV = Path(__file__).resolve().parents[1]
REPO = DEV.parent
sys.path.insert(0, str(DEV / 'system' / 'bin'))
sys.path.insert(0, str(DEV / 'xiaozhi-client'))
sys.path.insert(0, str(REPO / 'tools'))

import thinksmart_muse_rooms as rooms
import thinksmart_muse_policy as policy
import thinksmart_ota as ota
import thinksmart_themes as themes
from thinksmart_client import (
    assistant,
    config as client_config,
    muse_api,
    muse_card_reply,
    muse_family,
    muse_proactive,
    muse_voice,
    wake_verify,
)

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page



def _load_script(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class Domain1MuseRoomsAndDaemonTests(unittest.TestCase):
    def test_intercom_serves_admin_muse_room_js_prelogin_and_admin_sets_nosniff(self):
        ic_src = (DEV / 'intercom' / 'thinksmart-intercom.py').read_text(encoding='utf-8')
        adm_src = (DEV / 'admin' / 'thinksmart-admin.py').read_text(encoding='utf-8')
        self.assertIn('"/admin/muse-room.js"', ic_src)
        self.assertIn("'X-Content-Type-Options': 'nosniff'", adm_src)
        adm_html = (DEV / 'admin' / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("s.src = './muse-room.js'", adm_html)

    def test_rooms_first_save_lock_outside_state_dir_and_enospc_safe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state_dir = root / 'muse-rooms'
            state = state_dir / 'room.json'
            owner_file = root / 'room-owner'
            owner_file.write_text('a' * 64, encoding='utf-8')
            cand = '11111111-1111-4111-8111-111111111111'
            with patch.object(rooms, 'STATE', state), \
                    patch.object(rooms, 'OWNER', owner_file):
                base = rooms.load()
                self.assertEqual(base.problem, '')
                # Simulate ENOSPC during initial write before directory exists.
                with patch.object(os, 'rename', side_effect=OSError(28, 'No space left on device')):
                    with self.assertRaises(OSError):
                        rooms.save(base, candidate=cand, name='客厅')
                # Directory must not be left behind as an empty directory that bricks load() into damaged.
                self.assertFalse(state_dir.exists())
                recovered = rooms.load()
                self.assertEqual(recovered.problem, '')
                # Real save succeeds and lock file lives outside state_dir.
                saved = rooms.save(recovered, candidate=cand, name='客厅')
                self.assertEqual(saved.candidate, cand)
                self.assertTrue(state.is_file())
                self.assertFalse((state_dir / '.lock').exists())
                self.assertTrue((root / '.muse-rooms.lock').exists())

    def test_rooms_report_test_does_not_evict_and_recall_and_skew(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            state = root / 'muse-rooms' / 'room.json'
            owner_file = root / 'room-owner'
            owner_file.write_text('b' * 64, encoding='utf-8')
            cand = '22222222-2222-4222-8222-222222222222'
            with patch.object(rooms, 'STATE', state), \
                    patch.object(rooms, 'OWNER', owner_file):
                route = rooms.save(rooms.load(), candidate=cand, verified=True, enabled=True, name='卧室')
                now = int(time.time())
                for i in range(24):
                    rooms.remember_report(route, f'真实早报{i}', 'morning', f'rid-{i}')
                # report_test must not append or evict real report history.
                rooms.remember_report(route, '测试早报', 'report_test', 'rid-test')
                recent = rooms._recent(route, now + 5)
                self.assertEqual(len(recent), 24)
                self.assertTrue(all(r['category'] != 'report_test' for r in recent))
                # Minor backward clock skew (-60s) must still keep reports visible.
                self.assertEqual(len(rooms._recent(route, now - 60)), 24)
                # Recall request rules.
                self.assertIsNone(rooms.recall_request('明天早报有什么'))
                self.assertEqual(rooms.recall_request('昨晚的汇报说了什么'), ('latest', 1, 'pm'))
                self.assertEqual(rooms.recall_request('今早的汇报内容'), ('latest', 0, 'am'))
                self.assertEqual(rooms.recall_request('今天的早报明天要带什么'), ('morning', 0))

    def test_muse_ctl_paired_valid_clear_room_and_sdk_probes(self):
        ctl = _load_script('ts_muse_ctl_r146', DEV / 'system' / 'sbin' / 'thinksmart-muse-ctl')
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            owner_file = run_dir / 'room-owner'
            owner_file.write_text('owner-a', encoding='utf-8')
            with patch.object(ctl, '_run_dir', return_value=run_dir):
                ctl._clear_room_owner()
                self.assertFalse(owner_file.exists())
            with patch.object(ctl, '_read_pairing_summary', return_value=(True, 'Muse-1', 'n1')), \
                    patch.object(ctl, '_pairing_mark_allows', return_value=False):
                self.assertFalse(ctl._paired_valid()[0])
            with patch.object(ctl, '_read_pairing_summary', return_value=(True, 'Muse-1', 'n1')), \
                    patch.object(ctl, '_pairing_mark_allows', return_value=True):
                self.assertTrue(ctl._paired_valid()[0])
        ctl_src = (DEV / 'system' / 'sbin' / 'thinksmart-muse-ctl').read_text(encoding='utf-8')
        for marker in ('open_side_chat', 'select_vm', 'thread_id', '_clear_voice_lease_cache'):
            self.assertIn(marker, ctl_src)

    def test_muse_voice_friendly_error_order_and_node_id(self):
        mv = _load_script('ts_muse_voice_r146', DEV / 'system' / 'sbin' / 'thinksmart-muse-voice')
        self.assertNotIn('重新配对', mv._friendly_error(RuntimeError('HTTP 502 Bad Gateway')))
        self.assertNotIn('重新配对', mv._friendly_error(RuntimeError('HTTP 503 Service Unavailable')))
        self.assertNotIn('重新配对', mv._friendly_error(RuntimeError('http 0 connection reset')))
        self.assertNotIn('重新配对', mv._friendly_error(RuntimeError('HTTP 404 Not Found')))
        self.assertNotIn('重新配对', mv._friendly_error(RuntimeError("VoiceCall.__init__() got an unexpected keyword argument 'thread_id'")))
        self.assertIn('重新配对', mv._friendly_error(RuntimeError('HTTP 401 unauthorized token')))
        mv_src = (DEV / 'system' / 'sbin' / 'thinksmart-muse-voice').read_text(encoding='utf-8')
        self.assertIn('_refresh_pairing, config, service, muse_api, pairing, node_id, api_root', mv_src)
        self.assertIn('from_barge_in', mv_src)
        self.assertIn('user_speech_started', mv_src)

    def test_muse_run_decoupled_routing_and_open_side_chat_guard(self):
        run_src = (DEV / 'system' / 'sbin' / 'thinksmart-muse-run').read_text(encoding='utf-8')
        self.assertIn('has_voice_prefetch', run_src)
        self.assertIn('open_side_chat', run_src)
        self.assertIn("route.problem or route.revision != 'initial'", run_src)

    def test_muse_family_last_report_respects_monitor_read_permission(self):
        rt = muse_family.FamilyRuntime(
            SimpleNamespace(),
            enabled=lambda: True,
            allowed=lambda k: k != 'monitor_read',
            collect=lambda: {},
            publish=lambda *a, **kw: None,
            monitor=None,
        )
        resp = asyncio.run(rt.handle({'action': 'last_report', 'query': '今天早上的监控告警说了什么'}))
        self.assertEqual(resp.status, 403)
        body = json.loads(resp.text)
        self.assertFalse(body['ok'])
        self.assertTrue(body.get('forbidden'))
        self.assertIn('服务器监控', body['error'])


class Domain2MuseCardsAndVoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_card_reply_note_receipt_and_strict_id_and_public_text(self):
        ck = 'a' * 24
        route = rooms.Route(owner='o' * 64)
        voice = SimpleNamespace(
            _card_receipts={}, _card_reply=None, _card_order=0, _room=route,
            _muted=False, _connected_at=1, card_key=ck, active=True, _stopping=False,
        )
        client = SimpleNamespace(muse_voice=voice)
        with patch.object(muse_api.rooms, 'live', return_value=True), \
                patch.object(muse_api.rooms, 'current', return_value=route):
            ok = muse_card_reply.note_receipt(client, ck, 1, {'session_id': 'sid-1', 'message_id': 'msg-reverse-1'})
            self.assertTrue(ok)
            self.assertEqual(voice._card_receipts.get(('sid-1', 'msg-reverse-1')), 1)

        # _public_text must not fall back to raw reply when explicit messages list has no matching row.
        self.assertEqual(
            muse_card_reply._public_text(
                {'reply': 'internal', 'transcript': {'messages': [{'id': 'other', 'role': 'assistant', 'text': 'hi'}]}},
                'msg-1',
                'fallback-internal',
            ),
            '',
        )

        # _already_spoken skips duplicate speech/upsert on strict ID match with non-empty heard text.
        req = muse_card_reply.Answer.__new__(muse_card_reply.Answer)
        req.sent = asyncio.get_running_loop().create_future()
        req.sent.set_result({'message_id': 'u-100'})
        req.reply_id = 'r-1'
        req.native_replies = []
        req.note_native('r-1', 'u-100', '好的，收到')
        self.assertTrue(req._already_spoken('另外一句不同的话'))
        # Unrelated turn with identical text must NOT steal this turn.
        req2 = muse_card_reply.Answer.__new__(muse_card_reply.Answer)
        req2.sent = asyncio.get_running_loop().create_future()
        req2.sent.set_result({'message_id': 'u-200'})
        req2.reply_id = 'r-2'
        req2.native_replies = []
        req2.note_native('r-2', 'u-999', '好的，收到')
        self.assertFalse(req2._already_spoken('好的，收到'))

    async def test_voice_local_barge_flush_and_speech_started_and_stop_trim(self):
        player = MagicMock()
        client = SimpleNamespace(
            audio=SimpleNamespace(player=player),
            events=MagicMock(),
            set_state=MagicMock(),
            play=MagicMock(),
            _set_voice_route=MagicMock(),
        )
        mgr = muse_voice.MuseVoiceManager(client)
        mgr._call_gen = 7
        mgr._state = 'listening'
        mgr._connected_at = int(time.time())
        mgr._card_reply = MagicMock()
        with patch.object(mgr, '_new_card_turn') as new_turn:
            await mgr._handle_ctrl_event({'type': 'playback_flushed', 'from_barge_in': True}, 7)
            new_turn.assert_not_called()
            await mgr._handle_ctrl_event({'type': 'playback_flushed'}, 7)
            new_turn.assert_called_once()
            await mgr._handle_ctrl_event({'type': 'user_speech_started', 'item_id': 'u-live-1'}, 7)
            self.assertEqual(new_turn.call_count, 2)
        player.trim.reset_mock()
        await mgr.stop(reason='hangup')
        player.trim.assert_called_with(0)

    def test_hook_question_group_null_and_alarm_logged(self):
        hook = _load_script('ts_muse_hook_r146', DEV / 'system' / 'bin' / 'thinksmart-muse-hook')
        captured = {}
        def fake_post(path, payload, timeout=10.0):
            captured['path'] = path
            captured['payload'] = payload
            return 0, {'ok': True}
        with patch.object(hook, '_post_hook_endpoint', side_effect=fake_post):
            rc, out = hook._cmd_card({'title': '标题', 'body': '正文', 'question_group': None})
        self.assertEqual(rc, 0)
        self.assertNotIn('question_group', captured['payload'])
        with patch.object(hook, '_post_hook_endpoint', return_value=(0, {'ok': True, 'logged': False})):
            rc2, out2 = hook._cmd_alarm({'action': 'list'})
        self.assertEqual(rc2, 0)
        self.assertIs(out2['logged'], False)

    def test_policy_popup_call_key_and_silent_popup_retire_and_dedup(self):
        ck = 'b' * 24
        norm = policy.sanitize_card({'title': '仅展示', 'popup': True, 'call_key': ck})
        self.assertEqual(norm['call_key'], ck)
        items = [
            {'id': 'c1', 'at': 1000, 'silent': True, 'card': {'title': '旧题', 'question_group': 'quiz', 'call_key': '', 'silent_popup': True}},
        ]
        muse_api._retire_question(items, {'id': 'c2', 'at': 1010, 'silent': True, 'card': {'question_group': 'quiz', 'call_key': '', 'silent_popup': True}})
        self.assertTrue(items[0]['card'].get('replaced'))

    async def test_proactive_uncertain_not_appended_to_late(self):
        with tempfile.TemporaryDirectory() as td:
            sent_path = Path(td) / 'proactive.json'
            with patch.dict(os.environ, {'THINKSMART_MUSE_PROACTIVE_SENT': str(sent_path)}), \
                    patch.object(muse_api, 'push_report', new=AsyncMock(return_value=(504, {'ok': False, 'uncertain': True, 'error': 'timeout'}))):
                mon = muse_proactive.MuseProactiveReporter(SimpleNamespace())
                ok = await mon.push_or_keep('测试消息', category='card_action', card_key='c' * 24)
                self.assertFalse(ok)
                self.assertEqual(mon._late, [])

    def test_overlay_and_admin_card_hardening(self):
        ov = (DEV / 'monitor' / 'web' / 'home_overlay.js').read_text(encoding='utf-8')
        self.assertIn('request.confirming = true', ov)
        self.assertIn("addEventListener('ts-ui-data'", ov)
        self.assertIn('r.json().catch(() => null)', ov)
        adm = (DEV / 'admin' / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('musePendingChoices.clear()', adm)


class Domain3WakewordAndRadioTests(unittest.TestCase):
    meta = ([1.0, 1.2, 1.5, 1.85], 2.5)

    @staticmethod
    def speech(background=0.004, voice=0.012):
        more = np.full(46400, background, dtype=np.float32)
        more[16000:29600] = voice
        return more

    def test_noun_end_continuous_command_and_snr_monotonicity(self):
        label = '你好小明'
        raw = assistant.preview_custom_wake_word(label)['raw']
        m = wake_verify.CustomMatcher([raw])
        # Continuous command starting with 明星 -> 星期几 must succeed; bare compound 明星 must fail.
        more = self.speech(background=0.008)
        av = MagicMock()
        av.transcribe.side_effect = ['啊你好小明星期几', '你好小明星期几']
        self.assertEqual(m.check(av, label, more[:40000], self.meta, lambda: (more, None))[0], label)
        av2 = MagicMock()
        av2.transcribe.side_effect = ['啊你好小明星', '你好小明星']
        self.assertEqual(m.check(av2, label, more[:40000], self.meta, lambda: (more, None))[0], '')

        # SNR monotonicity: middle SNR band (0.02..0.20, e.g. background=0.003, voice=0.012 -> 0.0625)
        # and quiet room (background=0.0005) must both allow '回你好小明今天'.
        for bg in (0.0005, 0.003, 0.008):
            buf = self.speech(background=bg)
            av3 = MagicMock()
            av3.transcribe.side_effect = ['回你好小明今天', '你好小明今天几度']
            got = m.check(av3, label, buf[:40000], self.meta, lambda b=buf: (b, None))
            self.assertEqual(got[0], label, f'failed at bg={bg}')

    def test_symmetric_quote_filter_and_followup_commands(self):
        label = '你好小黑'
        raw = 'n ǐ h ǎo x iǎo h ēi @你好小黑'
        m = wake_verify.CustomMatcher([raw])
        more = self.speech(background=0.004)
        # TV quote words with misheard wakeword must be blocked in _retry_in_speech.
        for bad in ('比如你好大黑', '讨论你好大黑', '他问你好大黑', '念你好大黑'):
            av, later = MagicMock(), MagicMock(return_value=(more, None))
            av.transcribe.side_effect = [bad, label]
            self.assertEqual(m.check(av, label, more[:40000], self.meta, later)[0], '', bad)
            later.assert_not_called()
        # Real follow-up commands containing 吗 / 说 / 读 / 叫 after the wakeword must NOT be blocked.
        for good, second in [
            ('啊你好小黑今天下雨吗', label + '今天下雨吗'),
            ('回你好小黑说个笑话', label + '说个笑话'),
            ('回你好小黑读一下', label + '读一下'),
        ]:
            av = MagicMock()
            av.transcribe.side_effect = [good, second]
            self.assertEqual(m.check(av, label, more[:40000], self.meta, lambda: (more, None))[0], label, good)

    def test_polyphone_suffix_english_fragment_and_retry_start(self):
        le_raw = assistant.preview_custom_wake_word('你好小乐', ['nǐ', 'hǎo', 'xiǎo', 'lè'])['raw']
        yue_raw = assistant.preview_custom_wake_word('你好小月')['raw']
        m = wake_verify.CustomMatcher([le_raw, yue_raw])
        self.assertEqual(m.judge('你好小乐', '你好小乐'), 'match')
        self.assertEqual(m.judge('你好小乐', '你好小乐你好小月'), 'conflict')

        # Suffix-embedded shorter phrase must not veto a longer active name.
        short_raw = assistant.preview_custom_wake_word('小黑同学')['raw']
        long_raw = assistant.preview_custom_wake_word('好小黑同学')['raw']
        m2 = wake_verify.CustomMatcher([short_raw, long_raw])
        self.assertEqual(m2.judge('好小黑同学', '好小黑同学开灯'), 'match')

        # Pure English TV chatter with 0 matched Chinese syllables must be 'reject', not 'fragment'.
        self.assertEqual(m.judge('你好小月', 'Thank you'), 'reject')

        # _retry_audio must not trigger quiet speedup when start < 3200.
        raw_mai = assistant.preview_custom_wake_word('你好小麦')['raw']
        m3 = wake_verify.CustomMatcher([raw_mai])
        audio = np.full(16000, 0.01, dtype=np.float32)
        more = np.full(20000, 0.01, dtype=np.float32)
        heard = m3._sounds('你好小妹')
        out = m3._retry_audio('你好小麦', heard, audio, ([0.0, 0.8], 1.0), more)
        self.assertEqual(len(out), len(more))

    def test_custom_wake_add_conflict_saves_inactive(self):
        cfg = dict(client_config.DEFAULTS, wake_words=[assistant.XIAOZHI_DEFAULT_WAKE_WORD], wake_custom_verify=True)
        res = assistant.build_custom_mutation(cfg, 'add', text='你好小纸', activate=True)
        self.assertFalse(res['activated'])
        self.assertIn('你好小纸', res['note'])
        self.assertIn('同音', res['note'])
        self.assertEqual(res['patch']['wake_words'], [assistant.XIAOZHI_DEFAULT_WAKE_WORD])
        self.assertEqual(len(res['patch']['custom_wake_words']), 1)

    def test_radio_live_lyrics_no_hardcoded_wake_label(self):
        qq_src = (DEV / 'qqmusic' / 'thinksmart-qqmusic.py').read_text(encoding='utf-8')
        self.assertNotIn("可喊“你好小智”随时换台", qq_src)
        home_html = (DEV / 'home' / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('if (st && st.music && st.music.track && st.music.track.is_live) paintHomeLyric();', home_html)


class Domain4WeatherAndThemesTests(unittest.IsolatedAsyncioTestCase):
    def _load_home(self, tmp_dir: Path):
        spec = importlib.util.spec_from_file_location('home_r146', DEV / 'home' / 'thinksmart-home.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.STATE = tmp_dir
        m.weather_credentials = lambda: ('test.invalid', 'api-key-123')
        m.qweather_jwt_fast = AsyncMock(return_value=None)
        m.qweather_headers = lambda key: ({'X-QW-Api-Key': key}, False)
        m.weather_cities = lambda: ['北京', '上海']
        m.load_config = lambda: {'city': '北京', 'extra_cities': ['上海']}
        m.get_config_city = lambda: '北京'
        m._local_tz = lambda: dt.timezone.utc
        return m

    async def test_weather_jwt_flip_with_api_key_preserves_cache_and_wall_jump_resets(self):
        with tempfile.TemporaryDirectory() as td:
            m = self._load_home(Path(td))
            now_wall = [1798243200.0]
            now_mono = [1000.0]
            m.time = SimpleNamespace(time=lambda: now_wall[0], monotonic=lambda: now_mono[0])
            w = m.Weather()
            with m._QW_JWT_LOCK:
                m._QW_JWT['cfg'] = {'kid': 'k1'}
                m._QW_JWT['sig'] = 'sig1'
                m._QW_JWT['bad_until_mono'] = 0.0
            m._qw_jwt_prod_fast = lambda: (True, None)
            w._sync_creds()
            w.components[('h', 'k', ())] = (9999.0, None, {'ok': True})
            w.fetched = 1000.0
            # Flip jwt_usable to False (JWT rejected -> cooldown) while API key is configured.
            with m._QW_JWT_LOCK:
                m._QW_JWT['bad_until_mono'] = 2000.0
            w._sync_creds()
            self.assertIn(('h', 'k', ()), w.components)
            self.assertEqual(w.fetched, 1000.0)
            # Now simulate an NTP wall-clock jump of +3600s without monotonic jump.
            w.component_failures[('h', 'x', ())] = (2000.0, 2, '')
            w.free_failed[('u', ())] = 2000.0
            now_wall[0] += 3600.0
            w._sync_creds()
            self.assertEqual(w.component_failures, {})
            self.assertEqual(w.free_failed, {})
            self.assertIsNone(w.fetched)

    def test_weather_ledger_westward_tz_corrupt_recovery_and_cold_warm_delay(self):
        with tempfile.TemporaryDirectory() as td:
            m = self._load_home(Path(td))
            fixed = dt.datetime(2026, 12, 27, 15, 0, tzinfo=dt.timezone.utc)
            class Clock(dt.datetime):
                @classmethod
                def now(cls, tz=None):
                    return fixed
            m.dt = SimpleNamespace(datetime=Clock, date=dt.date, timedelta=dt.timedelta)
            usage_file = m.STATE / 'qweather-usage.json'
            # Westward TZ switch: ledger day is 1 day ahead ('2026-12-28'), total=5 -> still allowed without resetting total!
            usage_file.write_text(json.dumps({'day': '2026-12-28', 'total': 5, 'calls': {}}), encoding='utf-8')
            m._reserve_qw_request('/weather/v1/current', home=True)
            saved = json.loads(usage_file.read_text(encoding='utf-8'))
            self.assertEqual(saved['day'], '2026-12-28')
            self.assertEqual(saved['total'], 6)
            # Multi-day future skew must still block.
            usage_file.write_text(json.dumps({'day': '2026-12-30', 'total': 1, 'calls': {}}), encoding='utf-8')
            with self.assertRaises(m._QWBudget):
                m._reserve_qw_request('/weather/v1/current', home=True)
            # Corrupt/truncated JSON recovers cleanly instead of bricking forever.
            usage_file.write_text('{corrupt', encoding='utf-8')
            m._reserve_qw_request('/weather/v1/current', home=True)
            self.assertEqual(json.loads(usage_file.read_text(encoding='utf-8'))['total'], 1)
            # next_warm_delay wakes at WEATHER_RETRY (90s) after cold-start failure.
            m.time = SimpleNamespace(time=lambda: 1798243200.0, monotonic=lambda: 1000.0)
            w = m.Weather()
            w.failed = 1000.0
            w.failed_city = '北京'
            self.assertEqual(w.next_warm_delay(), m.WEATHER_RETRY)
            # _live_alerts tolerates minor backward skew (-120s).
            det = {'ok': True, 'alerts_at': 1798243320, 'alerts': [{'title': '大风', 'lifted': False, 'ends': 0}]}
            self.assertEqual(len(m._live_alerts(det, 1798243200)), 1)

    def test_themes_tools_includes_tide_and_vista_and_study_tools_fixes(self):
        tools_slot = next(s for s in themes._SHARED_DOCK_SLOTS if s['id'] == 'tools')
        self.assertIn('tide', tools_slot['plugin_dep'])
        self.assertIn('潮汐', tools_slot['desc'])
        home_html = (DEV / 'home' / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('loadWeather._warmed = false;', home_html)
        st_js = (DEV / 'home' / 'web' / 'study_tools.js').read_text(encoding='utf-8')
        self.assertIn('performance.now', st_js)


class Domain5OtaSyncAndGuidesTests(unittest.TestCase):
    def test_ota_av_check_runs_without_preserve_av_and_protects_state_prefix(self):
        self.assertIn('/home/ubuntu/.local/state/thinksmart-', ota._PROTECTED_PREFIXES)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Without preserve-av.json, check_av_compatibility must still reject incompatible display script
            # when /etc/thinksmart-display/calibration.json exists on disk.
            cal = root / 'etc' / 'thinksmart-display' / 'calibration.json'
            cal.parent.mkdir(parents=True)
            cal.write_text('{}', encoding='utf-8')
            old_disp = root / 'old_display.py'
            old_disp.write_text('def set_brightness(): pass\n', encoding='utf-8')
            with self.assertRaisesRegex(RuntimeError, '音画校准'):
                ota.check_av_compatibility('/usr/local/bin/thinksmart_display.py', old_disp, root_prefix=str(root))

    def test_deps_unknown_muse_commit_marks_update_available(self):
        deps_src = (DEV / 'system' / 'bin' / 'thinksmart_deps.py').read_text(encoding='utf-8')
        self.assertIn("res['commit_unknown'] = True", deps_src)
        adm_html = (DEV / 'admin' / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertNotIn('(j.muse?.installed && !j.muse.installed_commit)', adm_html)

    def test_sync_device_manifest_invariants_and_inbox_perms(self):
        sync_src = (REPO / 'tools' / 'sync_device.py').read_text(encoding='utf-8')
        self.assertIn('required_by=("admin",)', sync_src)
        self.assertNotIn('0o660', sync_src)
        self.assertNotIn('0o664', sync_src)
        self.assertIn('os.fchmod(fd_m, 0o600)', sync_src)
        self.assertIn('thinksmart-muse-voice.service', sync_src)
        ota_ctl_src = (DEV / 'system' / 'sbin' / 'thinksmart-ota-ctl').read_text(encoding='utf-8')
        self.assertIn('thinksmart-muse-voice.service', ota_ctl_src)
        self.assertIn('tas5805m-guard.timer', ota_ctl_src)

    def test_device_guides_have_headroom_below_sdk_limit(self):
        for rel in ('configs/etc/musegadget/device_guide.md', 'hardware/sd-x501f/etc/musegadget/device_guide.md'):
            size = (DEV / rel).stat().st_size
            self.assertLessEqual(size, 3900, f'{rel} is {size} B (too close to 4096 B SDK cap)')


class Round2AdversarialFixTests(unittest.IsolatedAsyncioTestCase):
    def test_sync_device_remote_av_policy_safe_without_preserve_av(self):
        import sync_device as sd
        fake_os = SimpleNamespace(path=SimpleNamespace(isfile=lambda _p: False))
        ns = {'os': fake_os}
        exec(sd._REMOTE_AV_POLICY, ns)
        self.assertIn('av_policy', ns)
        self.assertIsNone(ns['av_policy'])
        self.assertEqual(ns['local_av'], frozenset())
        sync_src = (REPO / 'tools' / 'sync_device.py').read_text(encoding='utf-8')
        self.assertIn("if av_policy is not None and hasattr(av_policy, 'check_av_compatibility'):", sync_src)
        self.assertIn('and not muse_voice_active', sync_src)
        self.assertIn("'study', 'tutor'", sync_src)
        self.assertIn("'qqmusic'", sync_src)

    def test_install_sh_and_ota_ctl_round2_guards(self):
        inst = (DEV / 'install.sh').read_text(encoding='utf-8')
        self.assertIn('/etc/thinksmart-display/calibration.json', inst)
        self.assertIn('zz-view-tone-*.conf', inst)
        self.assertIn('/home/ubuntu/.local/state', inst)
        self.assertIn('systemctl is-active --quiet thinksmart-client.service && ! systemctl is-active --quiet thinksmart-muse-voice.service', inst)
        ota_ctl = (DEV / 'system' / 'sbin' / 'thinksmart-ota-ctl').read_text(encoding='utf-8')
        self.assertIn('_MUSE_RESTART_PATHS', ota_ctl)
        self.assertIn("skip_units={'musegadget.service'}", ota_ctl)
        self.assertIn('if muse_voice_busy and mod == \'client\':', ota_ctl)
        self.assertIn('not intercom_busy and not muse_voice_busy', ota_ctl)

    def test_rooms_dangling_symlink_and_unpinned_machine_id(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dangling_dir = root / 'muse-rooms'
            os.symlink(str(root / 'nonexistent-target'), str(dangling_dir))
            state = dangling_dir / 'room.json'
            owner_file = root / 'room-owner'
            owner_file.write_text('c' * 64, encoding='utf-8')
            with patch.object(rooms, 'STATE', state), patch.object(rooms, 'OWNER', owner_file):
                r = rooms.load()
                self.assertEqual(r.problem, 'damaged')
        # _machine_id must not be permanently cached across different simulated hosts.
        with patch.object(Path, 'read_text', return_value='1' * 32):
            fp1 = rooms.fingerprint('owner-x')
        with patch.object(Path, 'read_text', return_value='2' * 32):
            fp2 = rooms.fingerprint('owner-x')
        self.assertNotEqual(fp1, fp2)

    async def test_voice_stop_idle_does_not_trim_player_and_socket_output_local_flush(self):
        player = MagicMock()
        client = SimpleNamespace(
            audio=SimpleNamespace(player=player),
            events=MagicMock(),
            set_state=MagicMock(),
            play=MagicMock(),
            _set_voice_route=MagicMock(),
        )
        mgr = muse_voice.MuseVoiceManager(client)
        self.assertFalse(mgr.active)
        await mgr.stop(reason='user')
        player.trim.assert_not_called()

        # _SocketVoiceOutput.flush() respects consume_local_flush callback.
        mv = _load_script('ts_muse_voice_r146_r2', DEV / 'system' / 'sbin' / 'thinksmart-muse-voice')
        tx = MagicMock()
        flag = [True]
        def consume():
            if flag[0]:
                flag[0] = False
                return True
            return False
        out = mv._SocketVoiceOutput(tx, consume_local_flush=consume)
        out.flush()
        out.flush()
        self.assertEqual(tx.flush_audio.call_args_list[0].kwargs, {'local': True})
        self.assertEqual(tx.flush_audio.call_args_list[1].kwargs, {'local': False})

    async def test_card_bg_send_sync_and_call_vs_done_inbox_dedup_and_proactive_owner(self):
        ck = 'd' * 24
        route = rooms.Route(owner='o' * 64)
        voice = SimpleNamespace(
            _card_receipts={}, _card_reply=None, _card_order=0, _room=route,
            _muted=False, _connected_at=1, card_key=ck, active=True, _stopping=False,
            _card_bg_sends=0, _card_bg_idle=None,
        )
        client = SimpleNamespace(muse_voice=voice)
        with patch.object(muse_api.rooms, 'live', return_value=True), \
                patch.object(muse_api.rooms, 'current', return_value=route):
            bv = muse_card_reply.begin_bg_send(client, ck)
            self.assertIs(bv, voice)
            self.assertEqual(voice._card_bg_sends, 1)
            self.assertFalse(voice._card_bg_idle.is_set())
            muse_card_reply.note_receipt(client, ck, 1, {'session_id': 'sid-1', 'message_id': 'm-old'})
            muse_card_reply.end_bg_send(bv)
            self.assertEqual(voice._card_bg_sends, 0)
            self.assertTrue(voice._card_bg_idle.is_set())

        # _commit_inbox_batch deduplicates incoming status='call' against existing status='done' for same reply_to.
        with tempfile.TemporaryDirectory() as td:
            inb = Path(td) / 'inbox.json'
            with patch.object(muse_api.rooms, 'current', return_value=route):
                muse_api._commit_inbox_batch(
                    [{'role': 'muse', 'text': '文字答复', 'status': 'done', 'reply_to': 'mid-7', 'source': 'screen'}],
                    replace_running_reply_to='mid-7',
                    path=inb,
                )
                muse_api._commit_inbox_batch(
                    [{'role': 'muse', 'text': '语音答复', 'status': 'call', 'reply_to': 'mid-7', 'source': 'voice_call'}],
                    path=inb,
                )
            rows = json.loads(inb.read_text(encoding='utf-8'))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['status'], 'call')
            self.assertEqual(rows[0]['text'], '语音答复')

        # MuseProactiveReporter resets in-memory dedup/alarm state on runtime owner switch.
        with patch.object(muse_api.rooms, 'load', return_value=rooms.Route(owner='1' * 64)):
            rep = muse_proactive.MuseProactiveReporter(SimpleNamespace())
        rep._sent_keys['k1'] = time.time()
        rep._monitor_bad = True
        with patch.object(muse_api.rooms, 'current', return_value=rooms.Route(owner='2' * 64)):
            rep._sync_owner()
        self.assertEqual(rep._sent_keys, {})
        self.assertFalse(rep._monitor_bad)
        self.assertEqual(rep._owner, '2' * 64)

    def test_wake_verify_round2_retry_tail_quoted_symmetry_and_abab_none(self):
        label = '你好小黑'
        raw = 'n ǐ h ǎo x iǎo h ēi @你好小黑'
        m = wake_verify.CustomMatcher([raw, assistant.preview_custom_wake_word('小麦小麦')['raw'],
                                       assistant.preview_custom_wake_word('我的名字')['raw']])
        # 1. _retry_audio must NOT clip off newly collected retry tail when len(clip) > 38400.
        audio = np.full(50880, 0.01, dtype=np.float32)
        more = np.full(55200, 0.01, dtype=np.float32)
        more[-3200:] = 0.09
        ret = m._retry_audio(label, m._sounds('你好小'), audio, ([0.6, 1.1, 1.6, 2.1], 2.6), more)
        self.assertEqual(len(ret), len(more))
        np.testing.assert_array_equal(ret[-3200:], more[-3200:])

        # 2. _quoted blocks post-label TV songs/negations, allows homophone follow-up, and doesn't self-block '我的名字'.
        more_tv = np.full(46400, 0.008, dtype=np.float32)
        more_tv[16000:29600] = 0.012
        meta = ([1.0, 1.2, 1.5, 1.85], 2.5)
        for tv in ('在放你好小黑这首歌', '回你好小黑不是我', '回你好小黑不要听', '回你好小黑叫什么'):
            av, later = MagicMock(), MagicMock(return_value=(more_tv, None))
            av.transcribe.side_effect = [tv, label]
            self.assertEqual(m.check(av, label, more_tv[:40000], meta, later)[0], '', tv)
            later.assert_not_called()
        self.assertFalse(m._quoted('啊你好晓黑今天下雨吗', label))
        self.assertFalse(m._quoted('我的名字开灯', '我的名字'))

        # 3. ABAB repeat branch must not treat None == None as repeated syllable.
        self.assertEqual(m.judge('小麦小麦', '小 a 小 b'), 'fragment')

    def test_weather_wall_jump_corrupt_day_effective_creds_and_warm_delay(self):
        with tempfile.TemporaryDirectory() as td:
            spec = importlib.util.spec_from_file_location('home_r146_r2', DEV / 'home' / 'thinksmart-home.py')
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            m.STATE = Path(td)
            m.weather_credentials = lambda: ('test.invalid', 'api-key-123')
            m.weather_cities = lambda: ['北京', '上海']
            m.load_config = lambda: {'city': '北京', 'extra_cities': ['上海']}
            m.get_config_city = lambda: '北京'
            m._local_tz = lambda: dt.timezone.utc
            now_wall = [1798243200.0]
            now_mono = [1000.0]
            m.time = SimpleNamespace(time=lambda: now_wall[0], monotonic=lambda: now_mono[0])
            w = m.Weather()
            w._sync_creds()
            w.components[('h', 'k', ())] = (9999.0, None, {'ok': True})
            w.rain = {'city': '北京', 'updated': now_wall[0]}
            w.last_force = 995.0
            # Wall-clock jump must clear components, outlook, and last_force.
            now_wall[0] += 3600.0
            w._sync_creds()
            self.assertEqual(w.components, {})
            self.assertIsNone(w.rain)
            self.assertEqual(w.last_force, 0.0)
            # _same_effective_creds preserves fetched when only jwt_usable flips with API key set.
            self.assertTrue(w._same_effective_creds(('h', 'k', 's', True), ('h', 'k', 's', False)))
            self.assertFalse(w._same_effective_creds(('h', None, 's', True), ('h', None, 's', False)))
            # next_warm_delay wakes promptly (1s) if fail_at + WEATHER_RETRY <= now, not 300s.
            w.failed = 900.0
            w.failed_city = '北京'
            self.assertEqual(w.next_warm_delay(), 1.0)
            # Corrupt non-ISO day string in qweather-usage.json resets cleanly instead of bricking.
            usage_file = m.STATE / 'qweather-usage.json'
            usage_file.write_text(json.dumps({'day': 'bad-date', 'total': 99, 'calls': {}}), encoding='utf-8')
            m._reserve_qw_request('/weather/v1/current', home=True)
            self.assertEqual(json.loads(usage_file.read_text(encoding='utf-8'))['total'], 1)

    def test_qqmusic_and_admin_round2_contracts(self):
        qq_html = music_page(DEV / 'qqmusic' / 'web' / 'index.html')
        self.assertNotIn('你好小智', qq_html)
        ov_js = (DEV / 'monitor' / 'web' / 'home_overlay.js').read_text(encoding='utf-8')
        self.assertIn("v.port === '8091'", ov_js)
        self.assertIn('museActBusy.id === museActShownId && museActBusy.call === call', ov_js)
        adm_html = (DEV / 'admin' / 'web' / 'index.html').read_text(encoding='utf-8')
        self.assertIn('_museRoomJsTries < 2', adm_html)
        self.assertIn('renderWakeWordList(res?.voice?.wakeup, true)', adm_html)
        # Admin room header check blocks initial revision without draft_key when paired.
        spec = importlib.util.spec_from_file_location('adm_r146_r2', DEV / 'admin' / 'thinksmart-admin.py')
        adm = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(adm)
        paired_init = rooms.Route(owner='e' * 64)
        self.assertTrue(adm._admin_room_header_bad(paired_init, 'initial', None))
        self.assertFalse(adm._admin_room_header_bad(paired_init, 'initial', paired_init.scope))


if __name__ == '__main__':
    unittest.main()

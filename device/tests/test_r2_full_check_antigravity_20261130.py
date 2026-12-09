#!/opt/thinksmart-addons/venv/bin/python -B
"""Round 2 full-stack deep inspection & regression test suite (2026-11-30).

All tests run hermetically in temporary directories without waking the physical display,
emitting speaker audio, or touching live user state directories.
"""
import asyncio
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
sys.dont_write_bytecode = True


def _load_mod(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, Path(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _hub_probe(hub_py: str, hub_root: str, probe: str, timeout: float):
    """2026-12-09 Claude r29: run a hub probe in its own temp dir. The hub logger writes <cwd>/tmp/server.log,
    so a probe run from the hub folder put test_03's simulated '/kiosk/asr 识别失败: asr backend down' into the
    live hub log (12-03 .. 12-08), where it reads like a real failure."""
    with tempfile.TemporaryDirectory() as td:
        pp = os.environ.get('PYTHONPATH')
        env = dict(os.environ, PYTHONPATH=hub_root + (os.pathsep + pp if pp else ''))
        return subprocess.run([hub_py, '-B', '-c', probe], cwd=td, env=env, capture_output=True, text=True, timeout=timeout)


def _read(path: str) -> str:
    return Path(path).read_text(encoding='utf-8')


class Round2FullCheckTests(unittest.TestCase):
    def test_01_hub_tts_indexstream_base_and_openai_guards(self):
        hub_root = '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server'
        hub_py = f'{hub_root}/.venv/bin/python'
        probe = r"""
import math
from core.providers.tts.base import TTSProviderBase
from core.providers.tts.index_stream import TTSProvider as IndexTTS
from core.providers.tts.openai import TTSProvider as OpenAITTS

# 1. TTSProviderBase & IndexStreamTTS preserve dict self.config (fixes P0 AttributeError on first sentence)
idx = IndexTTS({'api_url': 'http://127.0.0.1:11996/tts', 'voice': 'xiaohe', 'first_prebuffer_frames': 3}, True)
assert isinstance(idx.config, dict) and idx.config.get('first_prebuffer_frames') == 3

# 2. _has_speakable_text skips markdown/punctuation-only chunks while keeping real speech
for junk in ('', '   ', '***', '---', '……', '！@#￥%', '```', '()[]{}'):
    assert not TTSProviderBase._has_speakable_text(junk), f'expected False for {junk!r}'
for good in ('好', '1', 'OK', '**你好**', '3.14'):
    assert TTSProviderBase._has_speakable_text(good), f'expected True for {good!r}'

# 3. _quote_safe_cut treats Chinese “ as opener unless German „ is present
txt_zh = '他说：“第一句很短。第二句也很清楚。”后面还有话。'
cut_zh = TTSProviderBase._quote_safe_cut(txt_zh, txt_zh.index('。'), ('。', '！', '？'))
assert cut_zh > txt_zh.index('”'), cut_zh

# 4. OpenAITTS guards bool/NaN/Inf speed and redacts API key in HTTP error snippets
oa_nan = OpenAITTS({'api_key': 'sk-testsecretkey12345', 'speed': 'nan'}, True)
assert oa_nan.speed == 1.0
oa_bool = OpenAITTS({'api_key': 'sk-testsecretkey12345', 'speed': True}, True)
assert oa_bool.speed == 1.0

print('R2_HUB_TTS_OK')
"""
        r = _hub_probe(hub_py, hub_root, probe, 30)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
        self.assertIn('R2_HUB_TTS_OK', r.stdout)

    def test_02_hub_asr_echo_turn_abort_and_mcp_future(self):
        hub_root = '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server'
        hub_py = f'{hub_root}/.venv/bin/python'
        probe = r"""
import asyncio, json, time
from core.utils import reply_echo
from core.handle.sendAudioHandle import send_stt_message
from core.handle.receiveAudioHandle import check_bind_device
from core.connection import ConnectionHandler

# 1. reply_echo respects _last_utterance_voice_ms / last_voice_ms after reset_audio_states() and skips manual PTT mode
class _DummyConn:
    def __init__(self):
        self.sentence_id = 'sid_echo_1'
        self.vad_last_voice_time = 0.0  # already cleared by reset_audio_states()
        self._last_utterance_voice_ms = 0.0
        self.client_listen_mode = 'realtime'
        self.config = {}
        self.session_id = 's1'
        self.client_abort = True
        self.client_is_speaking = False
        self.bind_code = '123456'
        self.sent = []
        class _WS:
            def __init__(self, outer): self._o = outer
            async def send(self, msg): self._o.sent.append(json.loads(msg))
        self.websocket = _WS(self)
        class _Log:
            def bind(self, **_kw): return self
            def info(self, *_a): pass
            def error(self, *_a): pass
            def debug(self, *_a): pass
        self.logger = _Log()

c = _DummyConn()
reply_echo.note_reply(c, '今天北京天气晴朗气温二十度非常适合出门散步')
reply_echo.note_reply(c, None)  # sets done_wall = time.time()
done_ms = c.reply_echo['done_wall'] * 1000.0
c._last_utterance_voice_ms = done_ms + 200.0
assert reply_echo.is_echo(c, '今天北京天气晴朗气温二十度') is True
c._last_utterance_voice_ms = done_ms + 2000.0
assert reply_echo.is_echo(c, '今天北京天气晴朗气温二十度') is False
c._last_utterance_voice_ms = done_ms + 200.0
c.client_listen_mode = 'manual'
assert reply_echo.is_echo(c, '今天北京天气晴朗气温二十度') is False

# 2. send_stt_message honors client_abort and check_bind_device sends display-only message (no tts:start)
async def _chk_stt():
    await send_stt_message(c, '你好')
    assert c.sent == [] and c.client_is_speaking is False
    await check_bind_device(c)
    assert len(c.sent) == 1 and c.sent[0]['type'] == 'stt' and c.client_is_speaking is False
asyncio.run(_chk_stt())

# 3. ConnectionHandler.chat_and_close sets close_after_chat BEFORE chat(), and _clean_response_garbage keeps balanced quotes
seen_close_flag = []
class _CloseProbe:
    chat_and_close = ConnectionHandler.chat_and_close
    def __init__(self):
        self.close_after_chat = False
        self.logger = c.logger
    def chat(self, _txt):
        seen_close_flag.append(self.close_after_chat)
cp = _CloseProbe()
cp.chat_and_close('bye')
assert seen_close_flag == [True], seen_close_flag

clean_fn = ConnectionHandler._clean_response_garbage
assert clean_fn('故事讲完了。"}}') == '故事讲完了。'
assert clean_fn('He said "hello"') == 'He said "hello"'
assert clean_fn('参见 [1]') == '参见 [1]'
assert clean_fn('He said "hello""}') == 'He said "hello"'

print('R2_HUB_TURN_OK')
"""
        r = _hub_probe(hub_py, hub_root, probe, 30)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
        self.assertIn('R2_HUB_TURN_OK', r.stdout)

        asr_base = _read(f'{hub_root}/core/providers/asr/base.py')
        self.assertLess(asr_base.index('conn.reset_audio_states()'), asr_base.index('await self.handle_voice_stop('))
        mcp_src = _read(f'{hub_root}/core/providers/tools/device_mcp/mcp_handler.py')
        self.assertIn('result_future.exception()', mcp_src)

    def test_03_hub_kiosk_asr_tts_reload_chatdb_and_plugins(self):
        hub_root = '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server'
        hub_py = f'{hub_root}/.venv/bin/python'
        probe = r"""
import asyncio, inspect, json, tempfile
import numpy as np
from pathlib import Path
from core.admin.admin_handler import AdminHandler
from core.agent.chat_history import ChatDB, _display_text
from core.providers.tools.server_plugins.plugin_executor import ServerPluginExecutor
from core.providers.tools.unified_tool_handler import UnifiedToolHandler
from plugins_func.register import Action, ActionResponse
from plugins_func.functions.get_weather import get_weather, local_query
from plugins_func.functions.change_role import change_role
from plugins_func.functions.get_time import get_lunar
from plugins_func.functions.play_music import _sleep_timer_args
from plugins_func.functions.handle_exit_intent import handle_exit_intent

# 1. AdminHandler.handle_kiosk_asr resamples 48kHz -> 16kHz and returns 502 on ASR runtime error
seen_pcm = []
class _FakeASR:
    def recognize_pcm(self, pcm):
        seen_pcm.append(len(pcm))
        if len(seen_pcm) == 2:
            raise RuntimeError('asr backend down')
        return '测试成功'

class _FakeWS:
    _asr = _FakeASR()

class _FakeContent:
    def __init__(self, b): self._b = b
    async def read(self, n=-1): return self._b if n < 0 else self._b[:n]

class _FakeReq:
    def __init__(self, b, ctype='audio/L16; rate=48000'):
        self.remote = '127.0.0.1'
        self.headers = {'Content-Type': ctype}
        self.content = _FakeContent(b)

ah = AdminHandler({'selected_module': {}}, ws_server=_FakeWS())
pcm_48k = (np.zeros(48000, dtype='<i2')).tobytes()  # 1.0s @ 48kHz = 96000 bytes -> 1.0s @ 16kHz = 32000 bytes
async def _chk_kiosk():
    r1 = await ah.handle_kiosk_asr(_FakeReq(pcm_48k))
    assert r1.status == 200 and seen_pcm == [32000], (r1.status, seen_pcm)
    r2 = await ah.handle_kiosk_asr(_FakeReq(pcm_48k))
    assert r2.status == 502, r2.status
asyncio.run(_chk_kiosk())

# 2. _decode_tts_http_bytes never emits raw[44:] static on corrupt WAV
bad_wav = b'RIFF' + b'\x00' * 800
assert AdminHandler._decode_tts_http_bytes(bad_wav, 'audio/wav') == b''
good_pcm = b'\x01\x00' * 300
assert AdminHandler._decode_tts_http_bytes(good_pcm, 'application/octet-stream') == good_pcm

# 3. ChatDB busy_timeout=5000, chunked delete_ids (>1000 vars), and _display_text str guard
with tempfile.TemporaryDirectory() as td:
    cdb = ChatDB(Path(td) / 'chat.db')
    bt = cdb._conn.execute('PRAGMA busy_timeout').fetchone()[0]
    assert bt >= 5000, bt
    ids = [cdb.insert('d1', 'm1', 'user', f'msg-{i}') for i in range(1150)]
    cdb.delete_ids(ids)
    assert cdb.recent('d1', 'm1', 10) == []
    cdb.close()

assert _display_text('{"speaker":"小明","content":"你好"}') == '你好'
assert _display_text('{"content":[1,2,3]}') == '{"content":[1,2,3]}'

# 4. Plugins & UnifiedToolHandler edge cases
class _PlugConn:
    config = {'plugins': 'corrupted_non_dict'}
    client_ip = ''
    close_after_chat = False

pc = _PlugConn()
assert isinstance(local_query(pc), str) and local_query(pc)
cr_res = change_role(pc, role=None, role_name=True)
assert cr_res.action == Action.RESPONSE
ex_res = handle_exit_intent(pc, say_goodbye=True)
assert ex_res.response == '再见，祝您生活愉快！'
assert _sleep_timer_args(all_night='true') == {'night': True}

assert not inspect.iscoroutinefunction(get_lunar)
assert 'YYYY-MM-DD' in get_lunar(date=12345).result
ok_lunar = get_lunar(date=' 2026-11-30 ')
assert '农历信息' in ok_lunar.result
oob_lunar = get_lunar(date='2200-01-01')
assert oob_lunar.action == Action.REQLLM and '2200-01-01' in oob_lunar.result

spe = ServerPluginExecutor(pc)
assert spe._get_plugin_description('get_weather') == ''

uth = UnifiedToolHandler.__new__(UnifiedToolHandler)
import logging; uth.logger = logging.getLogger('uth_r2')
async def _chk_uth():
    r_bad = await uth.handle_llm_function_call(pc, {'arguments': '{}'})
    assert r_bad.action == Action.ERROR
    c_none = uth._combine_responses([ActionResponse(action=Action.NONE, response='')])
    assert c_none.action == Action.NONE
    c_req = uth._combine_responses([ActionResponse(action=Action.NONE), ActionResponse(action=Action.REQLLM, result='x')])
    assert c_req.action == Action.REQLLM
asyncio.run(_chk_uth())

print('R2_HUB_PLUGINS_OK')
"""
        r = _hub_probe(hub_py, hub_root, probe, 35)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
        self.assertIn('R2_HUB_PLUGINS_OK', r.stdout)

        adm_src = _read(f'{hub_root}/core/admin/admin_handler.py')
        self.assertIn('if "plugins" in raw_secs or "Intent" in raw_secs or "Intent" in sections or "weather_city" in merged:', adm_src)

    def test_04_client_mcp_bridge_wake_verify_home_and_qqmusic(self):
        croot = '/opt/thinksmart/client/current'
        cli_py = f'{croot}/.venv/bin/python'
        probe_cli = r"""
import asyncio
import numpy as np
from thinksmart_client import mcp, bridge, wake_verify
from thinksmart_client.app import Client

# 1. mcp.handle guards non-dict payload/params and string "false" on alarm.cancel(all="false")
class _DummyCli:
    def __init__(self):
        self.deleted = []
    def alarm_view(self):
        return {'items': [{'id': 1, 'kind': 'alarm', 'time': '07:00'}], 'missed': [], 'synced': True}
    async def delete_alarm(self, i):
        self.deleted.append(i)
        return {'id': i, 'kind': 'alarm', 'time': '07:00'}

dc = _DummyCli()
async def _chk_mcp():
    assert (await mcp.handle(['not_dict'], client=dc)) is None
    r_false = await mcp.handle({
        'jsonrpc': '2.0', 'id': 11, 'method': 'tools/call',
        'params': {'name': 'self.alarm.cancel', 'arguments': {'all': 'false'}},
    }, client=dc)
    assert r_false['result']['isError'] is True and dc.deleted == [], (r_false, dc.deleted)
    r_vol = await mcp.handle({
        'jsonrpc': '2.0', 'id': 12, 'method': 'tools/call',
        'params': {'name': 'self.audio_speaker.set_volume', 'arguments': {}},
    }, client=dc)
    assert r_vol['result']['isError'] is True
    r_avol = await mcp.handle({
        'jsonrpc': '2.0', 'id': 13, 'method': 'tools/call',
        'params': {'name': 'self.alarm.set_volume', 'arguments': {}},
    }, client=dc)
    assert r_avol['result']['isError'] is True

    # Client._check_wake handles verifier=None race cleanly
    dummy_app = type('C', (), {'verifier': None, '_check_wake': Client._check_wake})()
    w_res = await dummy_app._check_wake('你好小智', np.zeros(1600, dtype=np.float32))
    assert w_res['ok'] is True
asyncio.run(_chk_mcp())

# 2. bridge._opt_bool handles string booleans consistently
assert bridge._sleep_body({'cancel': 'true'}) == {'cancel': True}
assert bridge._sleep_body({'all_night': 'true'}) == {'night': True}
assert bridge._focus_body({'action': 'start', 'with_study': 'false'})['with_study'] is False
assert bridge._extract_inline_sleep_timer({'all_night': 'true'}) == {'night': True}

# 3. wake_verify handles empty and NaN audio safely
class _StubChecker:
    def text(self, _a): return '你好小智'
vf = wake_verify.Verifier(_StubChecker(), ['n ǐ h ǎo x iǎo zh ì @你好小智'])
assert vf.check(np.array([], dtype=np.float32), '你好小智')['ok'] is True
nan_aud = np.array([np.nan, np.inf, -np.inf, 0.1] * 400, dtype=np.float32)
assert vf.check(nan_aud, '你好小智')['ok'] is True

print('R2_CLIENT_OK')
"""
        r = subprocess.run([cli_py, '-B', '-c', probe_cli], cwd=croot, capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)
        self.assertIn('R2_CLIENT_OK', r.stdout)

        # Home Weather: _ensure_loc re-inserts self.loc and get_with_seq preserves non-home detail cache
        with tempfile.TemporaryDirectory() as td:
            env_bk = dict(os.environ)
            home_mod = None
            try:
                os.environ['STATE_DIRECTORY'] = str(Path(td) / 'home')
                os.environ['HOME_IIO_DIR'] = str(Path(td) / 'iio')
                os.environ['HOME_QW_JWT_DIR'] = str(Path(td) / 'qw')
                os.environ['STUDY_STATE_DIR'] = str(Path(td) / 'study')
                os.environ['QQMUSIC_CFG_DIR'] = str(Path(td) / 'qq')
                home_mod = _load_mod('ts_home_r2', '/usr/local/bin/thinksmart-home.py')
                wc = home_mod.Weather()
                wc.loc = {'query': '上海', 'id': '101020100', 'name': '上海', 'adm1': '上海市', 'adm2': '上海', 'lat': '31.2', 'lon': '121.4'}
                wc.locs.clear()
                loc_out = asyncio.run(wc._ensure_loc(None, 'h', 'k', '上海'))
                self.assertEqual(loc_out['id'], '101020100')
                self.assertIn('上海', wc.locs)

                # QQMusic: _advance_on_eof pauses cleanly when all queued tracks are missing local/USB files
                qq_mod = _load_mod('ts_qq_r2', '/usr/local/bin/thinksmart-qqmusic.py')
                eng = qq_mod.engine
                eng.playing = True
                eng.paused = False
                eng._gen = 7
                eng.queue = [{'title': 'Missing USB Song', 'is_local': True, 'url': '/nonexistent_r2_dir/a.mp3'}]
                eng.index = 0
                eng._save_session_safe = lambda **_kw: None
                eng._send_aec_flush = lambda: None
                eng._advance_on_eof(7, force_next=True)
                self.assertTrue(eng.paused)
            finally:
                if home_mod is not None and hasattr(home_mod, '_IO_POOL'):
                    home_mod._IO_POOL.shutdown(wait=False)
                os.environ.clear()
                os.environ.update(env_bk)
        qq_src = _read('/usr/local/bin/thinksmart-qqmusic.py')
        self.assertIn("Blocked HTTPS to HTTP redirect downgrade", qq_src)
        self.assertIn('_HTTP_CONN_POOL.clear()', qq_src)

    def test_05_tutor_admin_intercom_and_ui_invariants(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            sig_file = root / 'tutor-open.json'
            env_bk = dict(os.environ)
            try:
                os.environ['TUTOR_STATE'] = str(root / 'tutor_state')
                os.environ['TUTOR_STUDY_CONFIG'] = str(root / 'study_cfg.json')
                os.environ['TUTOR_STUDY_SECRET'] = str(root / 'study.secret')
                os.environ['TUTOR_OPEN_SIGNAL'] = str(sig_file)
                os.environ['TUTOR_DISPLAY_SOCK'] = str(root / 'disp.sock')
                os.environ['TUTOR_IIO_DIR'] = str(root / 'iio')
                tutor_mod = _load_mod('ts_tutor_r2', '/usr/local/bin/thinksmart-tutor.py')
                if hasattr(tutor_mod, 'UVCCameraManager'):
                    tutor_mod.UVCCameraManager.discover = lambda self: {'connected': False, 'device': '', 'name': ''}
                eng = tutor_mod.TutorEngine()
                woke = []
                if isinstance(getattr(eng, 'cowrite', None), tutor_mod.CoWriteMonitor):
                    eng.cowrite._poke_display_wake = lambda force=False: woke.append(force) or True
                eng.trigger_open_ui('board')
                self.assertTrue(sig_file.is_file())
                # Isolated test signal path MUST NOT wake the physical screen
                self.assertEqual(woke, [])

                # Parallel _ensure_cowrite_mistake_stem in prepare_print_sheet
                eng.mistakes = [
                    {'id': f'm{i}', 'title': f'题{i}', 'subject': 'math', 'question': f'x+{i}=10', 'error_tag': '计算'}
                    for i in range(4)
                ]
                async def _slow_stem(_m, save=False):
                    await asyncio.sleep(0.15)
                    return False
                eng._ensure_cowrite_mistake_stem = _slow_stem
                t0 = time.monotonic()
                sheet = asyncio.run(eng.prepare_print_sheet('original'))
                elapsed = time.monotonic() - t0
                self.assertTrue(sheet.get('ok'))
                self.assertEqual(len(sheet.get('items') or []), 4)
                self.assertLess(elapsed, 0.45)  # 4 * 0.15s = 0.60s sequential vs ~0.15s parallel
            finally:
                os.environ.clear()
                os.environ.update(env_bk)

        tutor_src = _read('/usr/local/bin/thinksmart-tutor.py')
        self.assertIn('timeout_s=22.0', tutor_src)
        self.assertIn('timeout=24.0', tutor_src)
        tutor_html = _read('/usr/local/share/thinksmart-tutor/index.html')
        self.assertIn('input, textarea { user-select: text; }', tutor_html)
        self.assertIn("prevActEl.id === 'quizTxtInp'", tutor_html)

        adm_src = _read('/usr/local/bin/thinksmart-admin.py')
        self.assertIn('timeout=aiohttp.ClientTimeout(total=115, sock_connect=2)', adm_src)
        adm_html = _read('/usr/local/share/thinksmart-admin/index.html')
        self.assertIn("action: 'check_now', speak: false }, timeout: 120000", adm_html)

        ic_src = _read('/usr/local/bin/thinksmart-intercom.py')
        self.assertIn('.cd-add-btn { height: 44px; padding: 0 16px; border-radius: 12px; border: 2px solid var(--accent); background: var(--surface-2);', ic_src)


if __name__ == '__main__':
    unittest.main(verbosity=2)

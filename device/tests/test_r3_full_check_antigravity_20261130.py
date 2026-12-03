#!/opt/thinksmart-addons/venv/bin/python -B
"""Round 3 full-stack deep inspection & regression test suite (2026-11-30).

All tests run hermetically in temporary directories without waking the physical display,
emitting speaker audio, or touching live user state directories.
"""
import asyncio
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
sys.dont_write_bytecode = True

IS_DEVICE = Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server').is_dir()
REPO_ROOT = Path(__file__).resolve().parents[2] if Path(__file__).exists() else Path.cwd()


def _dev_or_repo(dev_path: str, repo_rel: str) -> Path:
    dp = Path(dev_path)
    if IS_DEVICE and dp.exists():
        return dp
    return REPO_ROOT / repo_rel


def _load_mod(name: str, path: Path):
    import importlib.machinery
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class Round3FullCheckTests(unittest.TestCase):
    def test_01_hub_web_search_config_wakeup_pipeline_and_reload(self):
        if IS_DEVICE:
            hub_root = Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server')
            hub_py = str(hub_root / '.venv' / 'bin' / 'python')
        else:
            hub_root = REPO_ROOT / 'device' / 'xiaozhi-hub' / 'main' / 'xiaozhi-server'
            hub_py = sys.executable
            if not hub_root.is_dir():
                self.skipTest('Hub directory unavailable')

        if IS_DEVICE:
            probe = r"""
import asyncio
import os
import tempfile
import types
from pathlib import Path

from core.admin import config_store, pipeline
from core.utils.wakeup_word import WakeupWordsConfig
from core.utils import tts_phrase_cache
from plugins_func.functions import web_search

# 1. web_search: out-of-town POI queries do NOT prepend local city ("北京") or rewrite to Beijing-only landmarks
os.environ["THINKSMART_DEFAULT_CITY"] = "北京"
assert web_search._enrich_local_query("成都太古里附近有什么餐厅") == "成都太古里附近有什么餐厅"
assert web_search._enrich_local_query("上海大悦城停车场怎么走") == "上海大悦城停车场怎么走"
assert web_search._enrich_local_query("大悦城附近有什么韩餐").startswith("北京 ")
assert "成都" in web_search._find_explicit_cities("成都太古里")
assert web_search._find_explicit_cities("今天股市和超市怎么样") == []

# Non-ASCII API key raises SearchError cleanly instead of raw UnicodeEncodeError
async def _chk_non_ascii_key():
    settings = {"api_key": "中文密钥非ASCII", "base_url": "https://api.example.com", "model": "test-model", "max_uses": 3}
    try:
        await web_search.search(settings, "今日天气")
    except web_search.SearchError as e:
        assert e.kind == web_search.CONFIG
    else:
        raise AssertionError("Expected SearchError for non-ASCII api_key")
asyncio.run(_chk_non_ascii_key())

# 2. config_store: None YAML sections in .config.yaml are upgraded to CommentedMap without AttributeError
with tempfile.TemporaryDirectory() as td:
    cfg_p = Path(td) / ".config.yaml"
    cfg_p.write_text("LLM: null\nselected_module: null\nadmin: null\n", encoding="utf-8")
    merged = {"LLM": {"TestLLM": {"type": "openai", "model_name": "gpt-4o", "api_key": "sk-old", "url": "https://x/v1"}}}
    changed = config_store.update_entry("LLM", "TestLLM", {"model_name": "gpt-5.4"}, merged, path=cfg_p)
    assert "model_name" in changed
    config_store.select_entry("LLM", "TestLLM", merged, path=cfg_p)
    config_store.set_password_hash("hash123", path=cfg_p)
    assert config_store.get_password_hash(path=cfg_p) == "hash123"

# 3. pipeline._template_text: blocks ../ path traversal outside project root
assert pipeline._template_text({"prompt_template": "../../../../etc/passwd"}) == ""
assert pipeline._template_text({"prompt_template": "/etc/passwd"}) == ""

# 4. WakeupWordsConfig: external deletion invalidates cache within TTL & failed save does not poison cache
with tempfile.TemporaryDirectory() as td:
    ww = WakeupWordsConfig.__new__(WakeupWordsConfig)
    import threading
    ww.config_file = os.path.join(td, ".wakeup_words.yaml")
    ww.assets_dir = os.path.join(td, "assets")
    ww._ensure_directories()
    ww._mem_lock = threading.RLock()
    ww._config_cache = None
    ww._config_sig = None
    ww._last_load_time = 0
    ww._cache_ttl = 60
    ww._lock_timeout = 1
    wav_p = os.path.join(ww.assets_dir, "demo.wav")
    with open(wav_p, "wb") as fh:
        fh.write(b"0" * 16384)
    ww.update_wakeup_response("xiaohe", wav_p, "我在呢")
    assert ww.get_wakeup_response("xiaohe") is not None
    os.unlink(ww.config_file)
    assert ww.get_wakeup_response("xiaohe") is None

    orig_save = ww._save_config
    def _boom(_cfg):
        raise IOError("disk full")
    ww._save_config = _boom
    try:
        ww.update_wakeup_response("bad_voice", wav_p, "测试")
    except IOError:
        pass
    ww._save_config = orig_save
    assert ww.get_wakeup_response("bad_voice") is None

# 5. tts_phrase_cache.prewarm: empty prompt list returns None immediately without spawning tts-prewarm thread
assert tts_phrase_cache.prewarm({"enable_stop_tts_notify": False, "plugins": {}}) is None
assert not any(t.name == "tts-prewarm" for t in threading.enumerate())

print("R3_HUB_OK")
"""
            proc = subprocess.run(
                [hub_py, '-B', '-c', probe],
                cwd=str(hub_root),
                env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                capture_output=True,
                text=True,
                timeout=35,
            )
            self.assertEqual(proc.returncode, 0, msg=f'Hub R3 probe failed:\n{proc.stdout}\n{proc.stderr}')
            self.assertIn('R3_HUB_OK', proc.stdout)

        admin_src = (hub_root / 'core' / 'admin' / 'admin_handler.py').read_text(encoding='utf-8')
        self.assertIn('self._blocking(conn._init_prompt_enhancement)', admin_src)
        self.assertIn('on_custom_persona', admin_src)
        self.assertIn('evicted_llm_names', admin_src)

    def test_02_client_alarms_config_opus_range_and_settings(self):
        client_pkg = _dev_or_repo('/opt/thinksmart/client/1.0.0-self', 'device/xiaozhi-client')
        if str(client_pkg) not in sys.path:
            sys.path.insert(0, str(client_pkg))

        added_stubs = []
        for mod_name in ('numpy', 'sounddevice', 'soxr'):
            try:
                __import__(mod_name)
            except ImportError:
                sys.modules[mod_name] = types.ModuleType(mod_name)
                added_stubs.append(mod_name)

        import ctypes
        from unittest import mock
        try:
            if IS_DEVICE:
                from thinksmart_client import alarms as alarms_mod
                from thinksmart_client import config as config_mod
                from thinksmart_client import opus as opus_mod
            else:
                if 'thinksmart_client.audio' not in sys.modules:
                    aud_stub = types.ModuleType('thinksmart_client.audio')
                    aud_stub.OUT_RATE = 24000
                    sys.modules['thinksmart_client.audio'] = aud_stub
                    added_stubs.append('thinksmart_client.audio')
                with mock.patch.object(ctypes, 'CDLL', return_value=mock.MagicMock()):
                    from thinksmart_client import alarms as alarms_mod
                    from thinksmart_client import config as config_mod
                    from thinksmart_client import opus as opus_mod
        finally:
            for mod_name in added_stubs:
                sys.modules.pop(mod_name, None)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 1. Alarms.load: corrupt / non-dict / non-int id quarantine cleanly without partial state
            al_dir = td_p / 'alarms_dir'
            al_dir.mkdir()
            al_p = al_dir / 'alarms.json'
            al_p.write_text('["not-a-dict"]', encoding='utf-8')
            al = alarms_mod.Alarms(directory=al_dir)
            self.assertEqual(al.items, [])
            self.assertEqual(al.next_id, 1)
            self.assertTrue(any(p.name.startswith('alarms.json.bad') for p in al_dir.iterdir()))

            al_p.write_text(json.dumps({
                'next_id': 1,
                'items': [
                    {'id': 2, 'kind': 'alarm', 'at': 1890000000.0, 'label': '起床'},
                    {'id': 'bad', 'kind': 'alarm', 'at': 1890000000.0},
                    {'id': True, 'kind': 'alarm', 'at': 1890000000.0},
                ],
                'missed': [{'id': 2, 'noted': 1700000000.0, 'label': '起床'}, 'bad_entry'],
            }), encoding='utf-8')
            al.load()
            self.assertEqual(len(al.items), 1)
            self.assertEqual(al.items[0]['id'], 2)
            self.assertGreaterEqual(al.next_id, 3)
            self.assertEqual(len(al.missed), 1)

            # Corrupt next_id quarantines cleanly and resets items/missed/next_id without half-populated state
            al_p.write_text(json.dumps({
                'next_id': True,
                'items': [{'id': 5, 'kind': 'alarm', 'at': 1890000000.0}],
            }), encoding='utf-8')
            al.load()
            self.assertEqual(al.items, [])
            self.assertEqual(al.next_id, 1)

            # 2. config.save: refuses symlink target and enforces 0o644 regular file mode
            cfg_dir = td_p / 'cfg'
            cfg_dir.mkdir()
            cfg_file = cfg_dir / 'config.json'
            real_target = td_p / 'secret_target.json'
            real_target.write_text('{}', encoding='utf-8')
            os.chmod(real_target, 0o600)
            os.symlink(real_target, cfg_file)
            orig_cfg_path = config_mod.PATH
            config_mod.PATH = cfg_file
            try:
                with self.assertRaises(OSError):
                    config_mod.save(volume=50)
                self.assertEqual(stat.S_IMODE(os.lstat(real_target).st_mode), 0o600)
                cfg_file.unlink()
                config_mod.save(volume=55)
                self.assertEqual(stat.S_IMODE(os.lstat(cfg_file).st_mode), 0o644)
                config_mod.save(volume=60)
                self.assertEqual(json.loads(cfg_file.read_text(encoding='utf-8'))['volume'], 60)
            finally:
                config_mod.PATH = orig_cfg_path

            # 3. opus.read_ogg: truncated / malformed Ogg files raise clean ValueError instead of IndexError/struct.error
            bad_ogg = td_p / 'truncated.ogg'
            bad_ogg.write_bytes(b'OggS' + b'\x00' * 10)
            with self.assertRaises(ValueError):
                list(opus_mod.read_ogg(bad_ogg))
            bad_seg = td_p / 'bad_seg.ogg'
            bad_seg.write_bytes(b'OggS' + bytes([0] * 22 + [3, 255, 255]))
            with self.assertRaises(ValueError):
                list(opus_mod.read_ogg(bad_seg))

        # 4. web.py Range 404 guard & app.js evict_from / evict_ids mid-turn model switch
        web_src = (client_pkg / 'thinksmart_client' / 'web.py').read_text(encoding='utf-8')
        self.assertIn("if not path.is_file():", web_src)
        self.assertIn("await display.close()", web_src)
        app_py_src = (client_pkg / 'thinksmart_client' / 'app.py').read_text(encoding='utf-8')
        self.assertIn("'evict_from': old", app_py_src)
        v2_js_path = _dev_or_repo('/opt/thinksmart/client/1.0.0-self/web/v2/app.js', 'device/xiaozhi-client/web/v2/app.js')
        v2_js = v2_js_path.read_text(encoding='utf-8')
        self.assertIn('t.evict_from', v2_js)
        self.assertIn('t.evict_ids', v2_js)

        # 5. settings_api.py: 502 on assistant write does not re-query unreachable Hub
        sapi_src = (client_pkg / 'thinksmart_client' / 'settings_api.py').read_text(encoding='utf-8')
        self.assertIn("if part == 'assistant' and e.status >= 502:", sapi_src)

    def test_03_tutor_cancelled_pipeline_dictation_snap_and_external_reload(self):
        tutor_p = _dev_or_repo('/usr/local/bin/thinksmart-tutor.py', 'device/tutor/thinksmart-tutor.py')
        mob_p = _dev_or_repo('/usr/local/share/thinksmart-tutor/mobile.html', 'device/tutor/web/mobile.html')
        mob_src = mob_p.read_text(encoding='utf-8')
        self.assertIn('pendingDictAction', mob_src)
        self.assertIn('j.dictation.last_error', mob_src)

        if not IS_DEVICE:
            tutor_src = tutor_p.read_text(encoding='utf-8')
            self.assertIn('cand_dirs = (_dictation_snap_dir(), SNAP_DIR)', tutor_src)
            self.assertIn('self._cancel_pre_session_tasks()', tutor_src)
            return

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            env_bk = dict(os.environ)
            try:
                os.environ['TUTOR_STATE'] = str(td_p)
                os.environ['TUTOR_STUDY_CONFIG'] = str(td_p / 'study_cfg.json')
                os.environ['TUTOR_STUDY_SECRET'] = str(td_p / 'study.secret')
                os.environ['TUTOR_OPEN_SIGNAL'] = str(td_p / 'tutor-open.json')
                os.environ['TUTOR_DISPLAY_SOCK'] = str(td_p / 'disp.sock')
                os.environ['TUTOR_IIO_DIR'] = str(td_p / 'iio')
                mod = _load_mod('ts_tutor_r3_mod', tutor_p)
                if hasattr(mod, 'UVCCameraManager'):
                    mod.UVCCameraManager.discover = lambda self: {'connected': False, 'device': '', 'name': ''}
                mod.STATE_DIR = td_p
                mod.SNAP_DIR = td_p / 'snaps'
                mod.HIST_PATH = td_p / 'history.json'
                mod.MISTAKE_PATH = td_p / 'mistakes.json'
                mod.PREFS_PATH = td_p / 'prefs.json'

                async def _run_tutor_checks():
                    import contextlib
                    from aiohttp.test_utils import TestClient, TestServer
                    eng = mod.TutorEngine()
                    # 1. Cancelled _run_live_pipeline transitions zombie session to error instead of hanging in streaming
                    gate = asyncio.Event()
                    class _SlowHttp:
                        @contextlib.asynccontextmanager
                        async def post(self, *_a, **_kw):
                            await gate.wait()
                            yield None
                    eng.http = _SlowHttp()
                    sess_pub = eng.start_live_problem(question='已知 x + 3 = 8，求 x 的值。', silent_tts=True)
                    sid = sess_pub['id']
                    await asyncio.sleep(0.05)
                    eng._cancel_previous_session_work()
                    await asyncio.sleep(0.05)
                    self.assertEqual(eng.sessions[sid]['status'], 'error')
                    self.assertFalse(eng.is_lesson_in_progress())

                    # 2. Dictation external restore + /api/tutor/snap/dc_*.jpg resolution
                    eng.dictation.start_from_text('environment 保护环境\n锲而不舍', title='测试听写')
                    self.assertEqual(eng.dictation.public_state()['total_count'], 2)
                    # Preserve in-memory cowrite recent_sessions when disk file unchanged
                    eng.cowrite._save_state()
                    eng.cowrite.recent_sessions = [{'ts': 123, 'total': 3, 'first_pass_ok': 3, 'accuracy_pct': 100, 'corrected': 0, 'mastered': 3, 'focus_min': 5, 'weak_topics': []}]
                    eng.cowrite._ensure_loaded()
                    self.assertEqual(len(eng.cowrite.recent_sessions), 1)
                    # External overwrite of dictation_state.json reloads cleanly
                    dc_sp = mod._dictation_state_path()
                    ext_payload = {
                        'seq': 99,
                        'session_id': 'dc_restored',
                        'title': '备份恢复词表',
                        'phase': 'ready',
                        'current_idx': 'bad_int_str',
                        'items': [{'word': 'perseverance', 'hint': 'n. 毅力', 'lang': 'en'}],
                    }
                    time_ns_bump = os.stat(dc_sp).st_mtime_ns + 1_000_000
                    dc_sp.write_text(json.dumps(ext_payload, ensure_ascii=False), encoding='utf-8')
                    os.utime(dc_sp, ns=(time_ns_bump, time_ns_bump))
                    st_reloaded = eng.dictation.public_state()
                    self.assertEqual(st_reloaded['title'], '备份恢复词表')
                    self.assertEqual(st_reloaded['total_count'], 1)
                    self.assertIn('extracting', st_reloaded)
                    self.assertIn('last_error', st_reloaded)

                    dc_dir = mod._dictation_snap_dir()
                    dc_dir.mkdir(parents=True, exist_ok=True)
                    dc_name = 'dc_674a1234_abcd1234.jpg'
                    (dc_dir / dc_name).write_bytes(b'\xff\xd8\xff\xe0' + b'\x00' * 256 + b'\xff\xd9')

                    app = mod.make_app(eng)
                    async with TestClient(TestServer(app)) as cli:
                        hdr_host = {'Host': f'127.0.0.1:{cli.server.port}'}
                        r = await cli.get(f'/api/tutor/snap/{dc_name}', headers=hdr_host)
                        self.assertEqual(r.status, 200)
                        self.assertEqual(r.headers.get('Content-Type'), 'image/jpeg')

                        # History progress ETag covers items beyond history[0]
                        eng.history = [
                            {'id': 'h1', 'title': '题1', 'question': '1+1', 'steps': [], 'progress': {'solved': False}},
                            {'id': 'h2', 'title': '题2', 'question': '2+2', 'steps': [], 'progress': {'solved': False}},
                        ]
                        r1 = await cli.get('/api/tutor/state', headers=hdr_host)
                        et1 = r1.headers.get('ETag')
                        eng.history[1]['progress']['solved'] = True
                        r2 = await cli.get('/api/tutor/state', headers={**hdr_host, 'If-None-Match': et1})
                        self.assertEqual(r2.status, 200)
                        self.assertNotEqual(r2.headers.get('ETag'), et1)

                    for t in list(eng.bg_tasks):
                        t.cancel()
                    if eng.bg_tasks:
                        await asyncio.gather(*eng.bg_tasks, return_exceptions=True)

                asyncio.run(_run_tutor_checks())
            finally:
                os.environ.clear()
                os.environ.update(env_bk)

    def test_04_home_music_intercom_kiosk_admin_monitor_and_backup(self):
        # 1. Home asr_endpoint strips non-ASCII / placeholder api_key
        home_p = _dev_or_repo('/usr/local/bin/thinksmart-home.py', 'device/home/thinksmart-home.py')
        home_src = home_p.read_text(encoding='utf-8')
        self.assertIn("raw_key.encode('latin-1')", home_src)
        self.assertGreaterEqual(home_src.count('inbox._sync_disk_locked()'), 4)

        # 2. QQMusic sleep_preview race guards & round6 contract tokens preserved
        qq_p = _dev_or_repo('/usr/local/bin/thinksmart-qqmusic.py', 'device/qqmusic/thinksmart-qqmusic.py')
        qq_src = qq_p.read_text(encoding='utf-8')
        self.assertIn('preview_tok =', qq_src)
        self.assertIn('if self._preview is not preview_tok:', qq_src)
        self.assertIn('self._sleep_starting', qq_src)
        self.assertIn('self._sleep_op_seq', qq_src)

        # 3. Intercom wake_screen honors ALS dark-room auto-brightness curve & JP tunnel honors env overrides
        ic_p = _dev_or_repo('/usr/local/bin/thinksmart-intercom.py', 'device/intercom/thinksmart-intercom.py')
        ic_src = ic_p.read_text(encoding='utf-8')
        self.assertIn('thinksmart-als.json', ic_src)
        jp_sh = REPO_ROOT / 'device' / 'intercom' / 'thinksmart-intercom-tunnel-jp.sh'
        if jp_sh.exists():
            jp_src = jp_sh.read_text(encoding='utf-8')
            self.assertIn('INTERCOM_JP_REMOTE_HOST', jp_src)
            self.assertIn('INTERCOM_SOCKS_PROXY', jp_src)

        # 4. Kiosk WPA2 UTF-8 byte length + sync_user_scripts before load_uri + welcome.html TextEncoder
        kiosk_p = _dev_or_repo('/usr/local/bin/thinksmart-kiosk.py', 'device/kiosk/thinksmart-kiosk.py')
        kiosk_src = kiosk_p.read_text(encoding='utf-8')
        self.assertIn("password.encode('utf-8')", kiosk_src)
        self.assertGreaterEqual(kiosk_src.count('sync_user_scripts()'), 4)
        welcome_p = _dev_or_repo('/usr/local/share/thinksmart-kiosk/welcome.html', 'device/kiosk/web/welcome.html')
        welcome_src = welcome_p.read_text(encoding='utf-8')
        self.assertIn('TextEncoder', welcome_src)
        self.assertIn('maxlength="64"', welcome_src)

        # 5. Admin _probe_client_idle uses ?once=1&brief=1; Monitor standalone hides dead brightness button
        adm_p = _dev_or_repo('/usr/local/bin/thinksmart-admin.py', 'device/admin/thinksmart-admin.py')
        adm_src = adm_p.read_text(encoding='utf-8')
        self.assertIn("'/events?once=1&brief=1'", adm_src)
        ov_p = _dev_or_repo('/usr/local/share/thinksmart-monitor/home_overlay.js', 'device/monitor/web/home_overlay.js')
        ov_src = ov_p.read_text(encoding='utf-8')
        self.assertIn("if (framed && !$('tsBrightness'))", ov_src)
        self.assertNotIn('ensureBrightnessDom', ov_src)
        self.assertNotIn('tsBrightnessPanel', ov_src)

        # 6. thinksmart-backup _read_archive_bounded rejects oversized & non-regular files
        bkp_p = _dev_or_repo('/usr/local/sbin/thinksmart-backup', 'device/system/sbin/thinksmart-backup')
        bkp_mod = _load_mod('ts_backup_r3_mod', bkp_p)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            reg_f = td_p / 'tiny.tar.gz'
            reg_f.write_bytes(b'12345')
            self.assertEqual(bkp_mod._read_archive_bounded(reg_f), b'12345')
            orig_max = bkp_mod.MAX_BACKUP_IMPORT_BYTES
            bkp_mod.MAX_BACKUP_IMPORT_BYTES = 4
            try:
                with self.assertRaises(ValueError):
                    bkp_mod._read_archive_bounded(reg_f)
            finally:
                bkp_mod.MAX_BACKUP_IMPORT_BYTES = orig_max

    def test_05_mac_companion_and_sync_retention(self):
        mc_dir = REPO_ROOT / 'mac-companion'
        if not mc_dir.is_dir():
            # Running directly on the embedded device where mac-companion is not deployed
            return

        # 1. speech_text: mid-sentence a.m./p.m. leaves no trailing period, 0:05 -> twelve oh five, 7 p.m. -> in the evening
        added_n2w_stub = False
        try:
            import num2words  # noqa: F401
        except ImportError:
            n2w = types.ModuleType('num2words')
            _MAP = {0: 'zero', 5: 'five', 7: 'seven', 12: 'twelve', 14: 'fourteen', 30: 'thirty'}
            n2w.num2words = lambda n, **_kw: _MAP.get(int(n), str(n))
            sys.modules['num2words'] = n2w
            added_n2w_stub = True
        try:
            st_mod = _load_mod('mc_speech_text_r3', mc_dir / 'voice-server' / 'speech_text.py')
            out1 = st_mod.interpretation_speech_text('The train leaves at 7:30 p.m. tomorrow.', 'English')
            self.assertIn('seven thirty in the evening tomorrow', out1)
            self.assertNotIn('evening. tomorrow', out1)
            out2 = st_mod.interpretation_speech_text('Wake up at 7 a.m. please.', 'English')
            self.assertIn('seven in the morning please', out2)
            out3 = st_mod.interpretation_speech_text('At 0:05 we sleep.', 'English')
            self.assertIn('twelve oh five', out3)
            out4 = st_mod.interpretation_speech_text('Invalid 14:30 p.m. stays safe.', 'English')
            self.assertNotIn('fourteen thirty in the', out4)
        finally:
            if added_n2w_stub:
                sys.modules.pop('num2words', None)

        # 2. vision_bridge: hot-reloads secret file on mtime/size change & strips unclosed <think>
        vb_src = (mc_dir / 'study-vision' / 'vision_bridge.py').read_text(encoding='utf-8')
        self.assertIn('def _get_secret()', vb_src)
        self.assertIn('<think>(?:.*?</think>', vb_src)

        # 3. public_gateway & voice-server: token >=16 chars, aiter_bytes, GPU lease renewal, DeepSeek auth_override
        pg_src = (mc_dir / 'voice-server' / 'public_gateway.py').read_text(encoding='utf-8')
        self.assertIn('len(TOKEN.strip()) < 16', pg_src)
        self.assertIn('resp.aiter_bytes()', pg_src)
        self.assertIn('"accept-encoding"', pg_src)
        vs_src = (mc_dir / 'voice-server' / 'server.py').read_text(encoding='utf-8')
        self.assertIn('_renew_study_vision_pause', vs_src)
        self.assertIn('language != "auto"', vs_src)
        self.assertIn('auth_override=ds_auth', vs_src)
        ts_src = (mc_dir / 'voice-server' / 'tts_speedups.py').read_text(encoding='utf-8')
        self.assertIn('self.speech_tokenizer.decoder.reset_streaming_state()', ts_src)
        self.assertIn('mx.clear_cache()', ts_src)

        # 4. sync_device.py backup pruning
        sync_src = (REPO_ROOT / 'tools' / 'sync_device.py').read_text(encoding='utf-8')
        self.assertIn("startswith('thinksmart-sync-20')", sync_src)


if __name__ == '__main__':
    unittest.main(verbosity=2)

#!/opt/thinksmart-addons/venv/bin/python
"""Round-1 deep audit regression checks (2026-12-06 Antigravity)."""
import importlib.util
import ipaddress
import os
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


REPO_DEV = Path(__file__).resolve().parent.parent
for p in (str(REPO_DEV / 'system/bin'), '/usr/local/bin', '/opt/thinksmart/client/1.0.0-self', '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server'):
    if os.path.isdir(p) and p not in sys.path:
        sys.path.insert(0, p)


def _src(rel_dev: str, fallback: str) -> str:
    p = REPO_DEV / rel_dev
    if p.is_file():
        return p.read_text('utf-8')
    return Path(fallback).read_text('utf-8')


def _load_mod(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestRound1DeepAudit(unittest.TestCase):
    def test_01_thinksmart_http_weak_etag_matches(self):
        import thinksmart_http as th
        self.assertTrue(th.etag_matches('"abc"', '"abc"'))
        self.assertTrue(th.etag_matches('W/"abc"', '"abc"'))
        self.assertTrue(th.etag_matches('"other", W/"abc"', '"abc"'))
        self.assertTrue(th.etag_matches('W/"abc"', 'W/"abc"'))
        self.assertTrue(th.etag_matches('*', '"abc"'))
        self.assertFalse(th.etag_matches('"xyz"', '"abc"'))
        self.assertFalse(th.etag_matches('', '"abc"'))

    def test_02_kiosk_web_process_paused_bubblewrap_and_kiosk_mode_awk(self):
        kiosk_p = str(REPO_DEV / 'kiosk/thinksmart-kiosk.py')
        if not os.path.isfile(kiosk_p):
            kiosk_p = '/usr/local/bin/thinksmart-kiosk.py'
        k_src = Path(kiosk_p).read_text('utf-8')
        self.assertIn('kb_allow_list', k_src)
        self.assertNotIn('None, kb_block_list', k_src)
        self.assertNotIn('set_enable_offline_web_application_cache', k_src)

        # Synthetic /proc with direct child & Bubblewrap grandchild
        with tempfile.TemporaryDirectory() as td:
            for pid, comm, st, ppid in (
                ('100', 'bwrap', 'S', '42'),
                ('101', 'WebKitWebProces', 'T', '100'),
                ('200', 'WebKitWebProces', 'T', '999'),
            ):
                pdir = Path(td) / pid
                pdir.mkdir()
                (pdir / 'stat').write_text(f'{pid} ({comm}) {st} {ppid} 0 0', 'utf-8')
            # Extract web_process_paused directly without importing GTK in headless tests
            ns = {'os': os}
            m = re.search(r'(def web_process_paused\(.*?\n    return False\n)', k_src, re.S)
            self.assertIsNotNone(m)
            exec(m.group(1), ns)
            self.assertTrue(ns['web_process_paused'](parent=42, proc=td))
            self.assertFalse(ns['web_process_paused'](parent=888, proc=td))

        km_src = _src('kiosk/kiosk-mode', '/usr/local/bin/kiosk-mode')
        self.assertIn('ENVIRON["VAL"]', km_src)
        if os.path.isfile('/usr/local/bin/kiosk-mode'):
            with tempfile.NamedTemporaryFile('w', suffix='.conf', delete=False) as tf:
                tf.write('URL=http://old\n')
                tmp_c = tf.name
            try:
                cmd = f"""
set_key_test() {{
    tmp='{tmp_c}'
    v=$(printf '%s' "$2" | tr -d '\\r\\n')
    KEY="$1" VAL="$v" awk 'BEGIN{{k=ENVIRON["KEY"]; v=ENVIRON["VAL"]; done=0}} index($0, k "=") == 1 {{print k "=" v; done=1; next}} {{print}} END{{if (!done) print k "=" v}}' "$tmp" > "${{tmp}}.awk" && mv -f "${{tmp}}.awk" "$tmp"
}}
set_key_test URL 'http://127.0.0.1:8090/?a=1&b=2|c\\d'
"""
                subprocess.run(['sh', '-c', cmd], check=True)
                self.assertEqual(Path(tmp_c).read_text('utf-8').strip(), r'URL=http://127.0.0.1:8090/?a=1&b=2|c\d')
            finally:
                with os.fdopen(os.open('/dev/null', os.O_RDONLY), 'rb'):
                    pass
                Path(tmp_c).unlink(missing_ok=True)

    def test_03_qqmusic_toplist_force_refresh_param(self):
        page = REPO_DEV / 'qqmusic/web/index.html'
        qq_html = music_page(page if page.is_file() else Path('/usr/local/share/thinksmart-qqmusic/index.html'))
        self.assertIn('async function loadToplist(topId, forceRefresh = false)', qq_html)

    def test_04_intercom_has_wan_header_and_forwarding(self):
        ic_path = str(REPO_DEV / 'intercom/thinksmart-intercom.py') if (REPO_DEV / 'intercom/thinksmart-intercom.py').is_file() else '/usr/local/bin/thinksmart-intercom.py'
        ic_src = Path(ic_path).read_text('utf-8')
        self.assertIn('_watch_wan_revoked', ic_src)
        if importlib.util.find_spec('aiohttp') is None:
            self.skipTest('aiohttp only installed on device venv')
        ic = _load_mod('_ts_ic_r1', ic_path)
        self.assertTrue(ic._has_wan_header({'X-TS-WAN': '0, 1'}))
        self.assertFalse(ic._has_wan_header({'X-TS-WAN': '0'}))
        spoof = ic._admin_fwd_headers({'Host': '192.168.1.2:18091', 'X-TS-WAN': '1'}, '192.168.1.23')
        self.assertNotIn('X-TS-WAN', spoof)
        tun = ic._admin_fwd_headers({'Host': 'example.com', 'X-TS-WAN': '0, 1'}, '127.0.0.1')
        self.assertEqual(tun.get('X-TS-WAN'), '1')

    def test_05_admin_wan_header_local_ip_block_and_verify_count(self):
        adm_path = str(REPO_DEV / 'admin/thinksmart-admin.py') if (REPO_DEV / 'admin/thinksmart-admin.py').is_file() else '/usr/local/bin/thinksmart-admin.py'
        adm_src = Path(adm_path).read_text('utf-8')
        self.assertEqual(adm_src.count('await _verify_outbound_url('), 12)
        self.assertIn("getattr(self.job, 'state', '') == 'running'", adm_src)
        if importlib.util.find_spec('aiohttp') is None:
            self.skipTest('aiohttp only installed on device venv')
        adm = _load_mod('_ts_adm_r1', adm_path)
        self.assertTrue(adm._has_wan_header({'X-TS-WAN': '0, 1'}))
        self.assertFalse(adm._has_wan_header({'X-TS-WAN': '0'}))
        fake_req = types.SimpleNamespace(headers={'X-TS-Peer': '127.0.0.1', 'X-TS-WAN': '0, 1'})
        self.assertTrue(adm.is_wan_request(fake_req))
        with mock.patch.object(adm, '_local_interface_ips', return_value=frozenset({ipaddress.ip_address('192.168.50.229')})):
            with self.assertRaises(adm.ApiError):
                adm._check_ip_target(ipaddress.ip_address('192.168.50.229'), 8097, 'Test')
        self.assertIsNone(adm._clash_proxy_for_url('https://api.openai.com/v1/models', is_local=True))

    def test_06_hub_init_state_nomem_and_security_headers(self):
        hub_root = str(REPO_DEV / 'xiaozhi-hub/main/xiaozhi-server') if (REPO_DEV / 'xiaozhi-hub/main/xiaozhi-server').is_dir() else '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server'
        conn_src = Path(hub_root, 'core/connection.py').read_text('utf-8')
        self.assertIn('getattr(conn, "_connection_opus_decoder", None) is None', conn_src)
        self.assertIn('getattr(self.memory, "is_noop", False)', conn_src)
        sil_src = Path(hub_root, 'core/providers/vad/silero.py').read_text('utf-8')
        self.assertIn('getattr(conn, "_vad_state", None) is None', sil_src)
        nomem_src = Path(hub_root, 'core/providers/memory/nomem/nomem.py').read_text('utf-8')
        self.assertRegex(nomem_src, r'(?m)^\s*is_noop\s*=\s*True\b')
        tmp_src = Path(hub_root, 'core/handle/textMessageProcessor.py').read_text('utf-8')
        self.assertNotIn('await conn.websocket.send(message)', tmp_src)
        adm_h_src = Path(hub_root, 'core/admin/admin_handler.py').read_text('utf-8')
        self.assertIn('**SECURITY_HEADERS', adm_h_src)
        m_ch = re.search(r'async def handle_kiosk_chat_history\(.*?\n\s*return ', adm_h_src, re.S)
        self.assertIsNotNone(m_ch)
        self.assertIn('**SECURITY_HEADERS', adm_h_src[m_ch.start():])

    def test_07_tutor_state_lock_and_early_ocr_contract(self):
        tut_src = _src('tutor/thinksmart-tutor.py', '/usr/local/bin/thinksmart-tutor.py')
        self.assertIn('self._state_lock = threading.RLock()', tut_src)
        self.assertIn('_idle_buffer_reaper', tut_src)
        self.assertIn('if parsed_count == 1 and ocr_task is None', tut_src)

    def test_08_home_cal_today_schedule_labels(self):
        home_src = _src('home/thinksmart-home.py', '/usr/local/bin/thinksmart-home.py')
        self.assertIn('cal_today = now_dt.date()', home_src)
        self.assertIn('vocab_memo_lock = threading.Lock()', home_src)
        self.assertIn('sched_memo_lock = threading.Lock()', home_src)
        self.assertIn('checkin_memo_lock = threading.Lock()', home_src)


if __name__ == '__main__':
    unittest.main(verbosity=2)

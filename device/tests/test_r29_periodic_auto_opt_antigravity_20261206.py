#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for Pass-2 Periodic Cleanup & Auto-Optimization (2026-12-06)."""
from __future__ import annotations

import asyncio
import contextlib
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import socket
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.dont_write_bytecode = True

HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / 'home' / 'thinksmart-home.py').is_file()
DEV_DIR = HERE.parent if IS_REPO else None

try:
    import aiohttp  # noqa: F401
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and DEV_DIR is not None:
        p = DEV_DIR / repo_rel
        if p.exists():
            return p
    return pathlib.Path(installed)


def _load_mod(name: str, path: pathlib.Path, extra_dirs: tuple[pathlib.Path, ...] = ()):
    for d in (*extra_dirs, _resolve('/usr/local/bin', 'system/bin'), _resolve('/usr/local/bin', 'kiosk'), path.parent):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        loader = importlib.machinery.SourceFileLoader(name, str(path))
        spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestPass2PeriodicAutoOpt(unittest.TestCase):
    def test_01_qqmusic_sock_liveness_probe_sweep_and_quality_offload(self):
        qq_p = _resolve('/usr/local/bin/thinksmart-qqmusic.py', 'qqmusic/thinksmart-qqmusic.py')
        qq_src = qq_p.read_text('utf-8')
        self.assertIn('_sweep_http_conn_pool(25.0)', qq_src)
        self.assertIn("_QQ_CFG_DIR / 'cache'", qq_src)
        self.assertIn("Path('/var/lib/thinksmart-qqmusic/cache')", qq_src)
        self.assertIn('run_in_executor(ctrl_pool, _apply_quality_engine)', qq_src)

        if not HAS_AIOHTTP:
            return
        qq = _load_mod('r29_qq', qq_p)
        # MagicMock stays alive so test_device_audit mock sockets pass
        self.assertFalse(qq._is_pooled_sock_dead(mock.MagicMock()))

        # Real socketpair (including non-zero socket timeout as used by HTTPConnection):
        # open idle -> alive in <50ms (must never block for sock.gettimeout()!);
        # peer sends close byte -> dead; peer closes FIN -> dead
        s1, s2 = socket.socketpair()
        try:
            s1.settimeout(5.0)
            t0 = qq.time.monotonic()
            self.assertFalse(qq._is_pooled_sock_dead(s1))
            self.assertLess(qq.time.monotonic() - t0, 0.1)
            s2.sendall(b'\x15\x03\x03')  # simulated TLS alert waiting in Recv-Q
            self.assertTrue(qq._is_pooled_sock_dead(s1))
        finally:
            s1.close()
            s2.close()

        a1, a2 = socket.socketpair()
        try:
            a2.close()  # clean FIN -> CLOSE-WAIT
            self.assertTrue(qq._is_pooled_sock_dead(a1))
        finally:
            a1.close()

        # _sweep_http_conn_pool evicts dead socketpair immediately
        x1, x2 = socket.socketpair()
        y1, y2 = socket.socketpair()
        try:
            x2.close()  # x1 is CLOSE-WAIT
            c_dead = types.SimpleNamespace(sock=x1, close=x1.close)
            c_live = types.SimpleNamespace(sock=y1, close=y1.close)
            with qq._HTTP_POOL_LOCK:
                qq._HTTP_CONN_POOL.clear()
                qq._HTTP_CONN_POOL[('https', 'dead.example', 443)] = [(c_dead, 1e18)]
                qq._HTTP_CONN_POOL[('https', 'live.example', 443)] = [(c_live, 1e18)]
            with mock.patch.object(qq.time, 'monotonic', return_value=1e18 + 1.0):
                closed = qq._sweep_http_conn_pool(25.0)
            self.assertEqual(closed, 1)
            self.assertNotIn(('https', 'dead.example', 443), qq._HTTP_CONN_POOL)
            self.assertIn(('https', 'live.example', 443), qq._HTTP_CONN_POOL)
        finally:
            qq._HTTP_CONN_POOL.clear()
            for s in (x1, x2, y1, y2):
                try:
                    s.close()
                except OSError:
                    pass

    def test_02_hub_gc_session_store_and_newsnow_caps(self):
        hub_root = _resolve(
            '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server',
            'xiaozhi-hub/main/xiaozhi-server',
        )
        gc_src = (hub_root / 'core/utils/gc_manager.py').read_text('utf-8')
        self.assertNotIn('if collected > 0:', gc_src)
        self.assertIn('malloc_trim(0)', gc_src)
        self.assertIn('PRAGMA optimize', gc_src)

        nn_src = (hub_root / 'plugins_func/functions/get_news_from_newsnow.py').read_text('utf-8')
        self.assertIn('if len(filtered) > 500:', nn_src)
        self.assertIn('if len(clean_all) > 16:', nn_src)

        # Keepalive=90.0 in openai.py must stay untouched (test_round6 invariant)
        oai_src = (hub_root / 'core/providers/llm/openai/openai.py').read_text('utf-8')
        self.assertIn('keepalive_expiry=90.0', oai_src)

        ss_mod = _load_mod('r29_ss', hub_root / 'core/agent/session_store.py')
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / 'agent_sessions.json'
            st = ss_mod.SessionStore(p, 'ns')
            now = 2_000_000_000.0
            for i in range(70):
                st.touch(f'dev_{i:02d}', f'sid_{i}', now=now + i)
            st.touch('old_dev', 'sid_old', now=now - 100 * 86400)
            # Trigger prune at current ts
            st.touch('cur_dev', 'sid_cur', now=now + 100)
            raw = json.loads(p.read_text('utf-8'))
            self.assertNotIn('old_dev', raw['ns'])
            self.assertLessEqual(len(raw['ns']), 64)
            self.assertIn('cur_dev', raw['ns'])

    def test_03_tutor_reaper_dedupe_mistake_drop_and_disk_sweep(self):
        tut_p = _resolve('/usr/local/bin/thinksmart-tutor.py', 'tutor/thinksmart-tutor.py')
        tut_src = tut_p.read_text('utf-8')
        self.assertIn('reaped_marker = last_act', tut_src)
        self.assertIn('deep_reaped_marker = last_act', tut_src)
        self.assertIn('eng._sweep_disk_storage', tut_src)
        self.assertIn('dropped = self.mistakes[80:]', tut_src)

        if not HAS_AIOHTTP:
            return
        tut = _load_mod('r29_tut', tut_p)
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            snaps = root / 'snaps'
            snaps.mkdir()
            (root / '.orphan.123.tmp').write_bytes(b't' * 100)
            os.utime(root / '.orphan.123.tmp', (1.0, 1.0))
            orphan_stage = root / 'phone_stage_orphan.jpg'
            orphan_stage.write_bytes(b'x' * 512)
            os.utime(orphan_stage, (1.0, 1.0))
            live_stage = root / 'phone_stage_live1.jpg'
            live_stage.write_bytes(b'y' * 512)
            old_snap = snaps / 'old_unref.jpg'
            old_snap.write_bytes(b'a' * 2048)
            os.utime(old_snap, (10.0, 10.0))
            live_snap = snaps / 'live_ref.jpg'
            live_snap.write_bytes(b'b' * 2048)

            fake_eng = types.SimpleNamespace(
                _get_state_lock=lambda: contextlib.nullcontext(),
                _collect_live_snap_names=lambda: {'live_ref.jpg'},
                sessions={},
                phone_studio=types.SimpleNamespace(pages=[{'id': 'live1'}], _ensure_loaded=lambda: None),
            )
            with mock.patch.object(tut, 'STATE_DIR', root), mock.patch.object(tut, 'SNAP_DIR', snaps):
                removed = tut.TutorEngine._sweep_disk_storage(fake_eng, max_snap_bytes=3000)
            self.assertGreaterEqual(removed, 3)
            self.assertFalse((root / '.orphan.123.tmp').exists())
            self.assertFalse(orphan_stage.exists())
            self.assertTrue(live_stage.exists())
            self.assertFalse(old_snap.exists())
            self.assertTrue(live_snap.exists())

    def test_04_home_and_study_async_offload_and_log_cap(self):
        home_p = _resolve('/usr/local/bin/thinksmart-home.py', 'home/thinksmart-home.py')
        home_src = home_p.read_text('utf-8')
        self.assertIn('_ASR_EP_CACHE', home_src)
        self.assertIn('_IO_POOL.submit(_reap_old)', home_src)
        self.assertIn('toolbox_reapers.append(_reap_toolbox_caches)', home_src)

        study_p = _resolve('/usr/local/bin/thinksmart-study.py', 'study/thinksmart-study.py')
        study_src = study_p.read_text('utf-8')
        self.assertIn('await asyncio.to_thread(_build_day_body)', study_src)
        self.assertIn('await asyncio.to_thread(_build_days_payload)', study_src)
        self.assertIn('await asyncio.to_thread(self._write_voice_pcm', study_src)
        self.assertIn('TS_STUDY_LOG_MAX_BYTES', study_src)

        if HAS_AIOHTTP:
            hm = _load_mod('r29_home', home_p)
            with tempfile.TemporaryDirectory() as td:
                cfg = pathlib.Path(td) / '.config.yaml'
                cfg.write_text('MacASR:\n  base_url: https://mac.local:8443/v1/audio/transcriptions\n  model_name: m1\n', 'utf-8')
                hm._ASR_EP_CACHE['key'] = None
                hm._ASR_EP_CACHE['val'] = None
                ep1 = hm.asr_endpoint(cfg)
                self.assertEqual(ep1['model'], 'm1')
                with mock.patch.object(hm, '_read_regular_bytes', side_effect=AssertionError('should hit memo')):
                    ep2 = hm.asr_endpoint(cfg)
                self.assertEqual(ep2['model'], 'm1')

    def test_05_monitor_intercom_and_storage_maint_sparse_journal(self):
        mon_src = _resolve('/usr/local/bin/thinksmart-monitor.py', 'monitor/thinksmart-monitor.py').read_text('utf-8')
        self.assertIn('keepalive_timeout=15.0', mon_src)
        self.assertIn('**_conn_kw(4)', mon_src)
        self.assertIn('self._srv_latency_cache.pop(sid_k, None)', mon_src)

        ic_src = _resolve('/usr/local/bin/thinksmart-intercom.py', 'intercom/thinksmart-intercom.py').read_text('utf-8')
        self.assertEqual(ic_src.count('keepalive_timeout=20.0'), 2)
        self.assertIn('await asyncio.to_thread(self.set_webkit_paused, True)', ic_src)
        self.assertIn('await asyncio.to_thread(self.set_webkit_paused, False)', ic_src)
        self.assertIn('ADMIN_STATE_DIR == Path("/var/lib/thinksmart-admin")', ic_src)

        maint_p = _resolve('/usr/local/sbin/thinksmart-storage-maint', 'system/sbin/thinksmart-storage-maint')
        maint = _load_mod('r29_maint2', maint_p)
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            bks, tmp_d, jrn_d = root / 'b', root / 't', root / 'j'
            for d in (bks, tmp_d, jrn_d):
                d.mkdir()
            # Sparse journal file (e.g. 4MB apparent, tiny blocks on disk)
            sp = jrn_d / 'system.journal'
            with open(sp, 'wb') as f:
                f.truncate(4 * 1024 * 1024)
            self.assertLess(maint._journal_allocated_bytes(jrn_d), 4 * 1024 * 1024)

            db_p = root / 'chat.db'
            con = sqlite3.connect(str(db_p))
            con.execute('CREATE TABLE messages (id INTEGER PRIMARY KEY, device TEXT, model TEXT, role TEXT, content TEXT, tool_calls TEXT, tool_call_id TEXT, created REAL)')
            con.execute('INSERT INTO messages (device, model, role, content, created) VALUES ("d","m","user","hi",1.0)')
            con.commit()
            con.close()
            env = {
                **os.environ,
                'PYTHONDONTWRITEBYTECODE': '1',
                'TS_BACKUPS_DIR': str(bks),
                'TS_SYNC_TMP_DIR': str(tmp_d),
                'TS_JOURNAL_DIR': str(jrn_d),
                'TS_HUB_CHAT_DB': str(db_p),
                'TS_SKIP_JOURNALCTL': '1',
            }
            r = subprocess.run([sys.executable, '-B', str(maint_p), 'prune'], env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(r.returncode, 0, r.stderr)
            out = json.loads(r.stdout.strip())
            self.assertFalse(out['trimmed_chat_db'])
            self.assertTrue(out['optimized_chat_db'])


if __name__ == '__main__':
    unittest.main()

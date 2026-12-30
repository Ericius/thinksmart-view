#!/opt/thinksmart-addons/venv/bin/python
"""Regression tests for Round 1 Full-System Deep Audit, Fixes & Optimization (2026-12-06)."""
from __future__ import annotations

import ast
import asyncio
import base64
import collections
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

try:
    from .test_music_page import music_page
except ImportError:      # run as a single file
    from test_music_page import music_page


HERE = pathlib.Path(__file__).resolve().parent
IS_REPO = (HERE.parent / "home" / "thinksmart-home.py").is_file()
DEV_DIR = HERE.parent if IS_REPO else None
REPO_ROOT = DEV_DIR.parent if IS_REPO else None

try:
    from aiohttp.test_utils import make_mocked_request
    HAS_AIOHTTP = True
except ImportError:
    HAS_AIOHTTP = False


def _resolve(installed: str, repo_rel: str) -> pathlib.Path:
    if IS_REPO and DEV_DIR is not None:
        p = DEV_DIR / repo_rel
        if p.exists():
            return p
    return pathlib.Path(installed)


def _load_mod(name: str, path: pathlib.Path, extra_sys_path: pathlib.Path | None = None):
    if extra_sys_path is not None:
        sp = str(extra_sys_path)
        if sp not in sys.path:
            sys.path.insert(0, sp)
    sys_bin = _resolve("/usr/local/bin", "system/bin")
    if str(sys_bin) not in sys.path:
        sys.path.insert(0, str(sys_bin))
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


class TestRound1DeepAudit(unittest.TestCase):
    def test_01_systemd_units_and_readwritepaths(self):
        adm_svc = _resolve("/etc/systemd/system/thinksmart-admin.service", "configs/systemd-system/thinksmart-admin.service").read_text("utf-8")
        self.assertIn("thinksmart-admin-secret.service", adm_svc)
        self.assertIn("LoadCredential=proxy.secret:/etc/thinksmart-admin-proxy.secret", adm_svc)
        self.assertIn("-/home/ubuntu/.config/thinksmart-failover", adm_svc)
        self.assertIn("-/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/tmp", adm_svc)
        self.assertIn("-/home/ubuntu/.cache/pip", adm_svc)

        sec_svc = _resolve("/etc/systemd/system/thinksmart-admin-secret.service", "configs/systemd-system/thinksmart-admin-secret.service").read_text("utf-8")
        self.assertIn("ConditionFileNotEmpty=!/etc/thinksmart-admin-proxy.secret", sec_svc)
        self.assertIn("chmod 0600", sec_svc)

        sock_unit = _resolve("/etc/systemd/system/thinksmart-storage-maint.socket", "configs/systemd-system/thinksmart-storage-maint.socket").read_text("utf-8")
        self.assertIn("ListenStream=/run/thinksmart-storage-maint.sock", sock_unit)
        self.assertIn("Accept=yes", sock_unit)
        self.assertIn("SocketMode=0600", sock_unit)

        worker_unit = _resolve("/etc/systemd/system/thinksmart-storage-maint@.service", "configs/systemd-system/thinksmart-storage-maint@.service").read_text("utf-8")
        self.assertIn("ExecStart=/usr/local/sbin/thinksmart-storage-maint prune", worker_unit)

    def test_02_intercom_admin_proxy_secret_and_admin_hardening(self):
        adm_p = _resolve("/usr/local/bin/thinksmart-admin.py", "admin/thinksmart-admin.py")
        ic_p = _resolve("/usr/local/bin/thinksmart-intercom.py", "intercom/thinksmart-intercom.py")
        adm_src = adm_p.read_text("utf-8")
        ic_src = ic_p.read_text("utf-8")

        self.assertEqual(adm_src.count("await _verify_outbound_url("), 12)
        self.assertIn("out_b, _ = await _communicate_bounded(proc, None, 12.0)", adm_src)
        self.assertIn("X-TS-Proxy-Secret", ic_src)
        self.assertIn("x-ts-proxy-secret", ic_src)

        if not HAS_AIOHTTP:
            return
        adm = _load_mod("ts_adm_r26_audit", adm_p)
        ic = _load_mod("ts_ic_r26_audit", ic_p)

        # Without CREDENTIALS_DIRECTORY, unit-test compatibility remains active
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CREDENTIALS_DIRECTORY", None)
            req_plain = make_mocked_request("GET", "/admin/api/session", headers={"Host": "127.0.0.1:8097", "X-TS-Peer": "127.0.0.1"})
            self.assertTrue(adm._trusted_proxy(req_plain))

        # With CREDENTIALS_DIRECTORY containing proxy.secret, forged loopback headers without secret are rejected
        with tempfile.TemporaryDirectory() as td:
            td_p = pathlib.Path(td)
            sec_f = td_p / "proxy.secret"
            sec_f.write_text("0123456789abcdef0123456789abcdef", encoding="utf-8")
            with mock.patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": td, "ADMIN_VPN_TUNNEL_NETS": ""}, clear=False):
                adm._PROXY_SECRET_CACHE.update(path="", sig=None, val="")
                hdrs_spoof = {
                    "Host": "tun.example.com:18443",
                    "X-TS-Peer": "127.0.0.1",
                    "X-Forwarded-Proto": "https",
                    "X-Real-IP": "100.64.0.1",
                }
                req_spoof = make_mocked_request("GET", "/admin/", headers=hdrs_spoof)
                self.assertFalse(adm._trusted_proxy(req_spoof))
                self.assertFalse(adm.is_vpn_tunnel(req_spoof))
                self.assertEqual(adm.client_key(req_spoof), "direct")
                self.assertEqual(adm.entry_host_proto(req_spoof)[1], "http")

                req_ok = make_mocked_request("GET", "/admin/", headers={**hdrs_spoof, "X-TS-Proxy-Secret": "0123456789abcdef0123456789abcdef"})
                self.assertTrue(adm._trusted_proxy(req_ok))
                # Without private ADMIN_VPN_TUNNEL_NETS configured, :18443 is NOT passwordless
                self.assertFalse(adm.is_vpn_tunnel(req_ok))

            with mock.patch.dict(os.environ, {"CREDENTIALS_DIRECTORY": td, "ADMIN_VPN_TUNNEL_NETS": "100.64.0.0/10"}, clear=False):
                self.assertFalse(adm.is_vpn_tunnel(req_spoof))
                self.assertTrue(adm._trusted_proxy(req_ok))
                self.assertTrue(adm.is_vpn_tunnel(req_ok))
                self.assertEqual(adm.client_key(req_ok), "100.64.0.1")

            # Intercom _admin_fwd_headers strips client-supplied X-TS-Proxy-Secret and injects real secret
            with mock.patch.object(ic, "_ADMIN_PROXY_SECRET_PATH", sec_f):
                ic._ADMIN_PROXY_SECRET_CACHE.update(sig="unset", val="")
                fwd = ic._admin_fwd_headers({"Host": "192.168.1.10:18091", "X-TS-Proxy-Secret": "evil"}, "192.168.1.20")
                self.assertEqual(fwd["X-TS-Proxy-Secret"], "0123456789abcdef0123456789abcdef")

        # Internal / single-label DNS failure fails closed as local=True
        with mock.patch.object(adm.socket, "getaddrinfo", side_effect=OSError("nxdomain")):
            self.assertTrue(asyncio.run(adm._verify_outbound_url("http://intranet-svc/api", "LLM"))["local"])
            self.assertTrue(asyncio.run(adm._verify_outbound_url("http://nas.internal/api", "LLM"))["local"])
            self.assertFalse(asyncio.run(adm._verify_outbound_url("https://api.openai.com/v1", "LLM"))["local"])

        # Restore backup rejects malformed admin/auth.json
        with tempfile.TemporaryDirectory() as td:
            td_b = pathlib.Path(td)
            bk_b = td_b / "backups"
            bk_b.mkdir(mode=0o700)
            bad_tar = td_b / "bad_auth.tar.gz"
            import hashlib, tarfile, io
            sp_auth = next(s for s in adm._backup_specs() if s["arc"] == "admin/auth.json")
            bad_auth_b = b'{"algo":"plain","hash":"nope_bad_algo"}'
            man = {
                "format": adm.BACKUP_FORMAT,
                "mode": "full",
                "created_at": int(time.time()),
                "file_count": 1,
                "files": [{
                    "arc": "admin/auth.json",
                    "module": sp_auth["module"],
                    "label": sp_auth["label"],
                    "kind": sp_auth["kind"],
                    "size": len(bad_auth_b),
                    "sha256": hashlib.sha256(bad_auth_b).hexdigest(),
                }],
            }
            man_b = json.dumps(man).encode("utf-8")
            with tarfile.open(bad_tar, "w:gz") as tf:
                for arc_name, raw_d in (("BACKUP_MANIFEST.json", man_b), ("admin/auth.json", bad_auth_b)):
                    ti = tarfile.TarInfo(arc_name)
                    ti.size = len(raw_d)
                    tf.addfile(ti, io.BytesIO(raw_d))
            with mock.patch.object(adm, "STATE_DIR", td_b), mock.patch.object(adm, "RESTORE_BACKUP_DIR", bk_b):
                with self.assertRaises(adm.ApiError) as ctx:
                    adm.restore_backup_archive(bad_tar.read_bytes(), preserve_secrets=False)
                self.assertIn("登录凭据格式损坏", ctx.exception.msg)

    def test_03_kiosk_ipc_token_and_8092_keyboard_skip(self):
        kiosk_p = _resolve("/usr/local/bin/thinksmart-kiosk.py", "kiosk/thinksmart-kiosk.py")
        src = kiosk_p.read_text("utf-8")
        tree = ast.parse(src)
        defined = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        for nm in ("home_check_verdict", "web_process_paused", "home_status_path", "same_origin", "HomeSelfCheck"):
            self.assertIn(nm, defined)
        self.assertIn("ipc_token = secrets.token_hex(16)", src)
        self.assertIn("hmac.compare_digest(str(msg.get('_token') or ''), ipc_token)", src)
        self.assertIn("location.port!=='8092'", src)
        self.assertIn("local_pages = ['http://127.0.0.1/*', 'http://localhost/*']", src)

    def test_04_qqmusic_toplist_origin_and_etag_matches(self):
        q_html = music_page(_resolve("/usr/local/share/thinksmart-qqmusic/index.html", "qqmusic/web/index.html"))
        self.assertIn("async function loadToplist(topId, forceRefresh = false)", q_html)
        self.assertIn("e.origin === PO && e.data", q_html)

        q_py = _resolve("/usr/local/bin/thinksmart-qqmusic.py", "qqmusic/thinksmart-qqmusic.py").read_text("utf-8")
        self.assertNotIn("req.headers.get('If-None-Match') == etag", q_py)

    def test_05_client_sse_snapshots_and_silent_close(self):
        app_p = _resolve("/opt/thinksmart/client/1.0.0-self/thinksmart_client/app.py", "xiaozhi-client/thinksmart_client/app.py")
        src = app_p.read_text("utf-8")
        self.assertIn("self.events.publish('message', dict(m))", src)
        self.assertIn("[dict(x) for x in self.threads", src)
        self.assertIn("self._silent_close = False", src)

    def test_06_hub_hello_handle_wakeup_and_mp3_stereo_align(self):
        hh_p = _resolve("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/handle/helloHandle.py", "xiaozhi-hub/main/xiaozhi-server/core/handle/helloHandle.py")
        hh_src = hh_p.read_text("utf-8")
        self.assertIn("await asyncio.to_thread(_persist_wakeup_audio)", hh_src)

        ww_p = _resolve("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/utils/wakeup_word.py", "xiaozhi-hub/main/xiaozhi-server/core/utils/wakeup_word.py")
        ww_src = ww_p.read_text("utf-8")
        self.assertIn("if not os.path.exists(self.config_file):", ww_src)

        mp3_p = _resolve("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/utils/mp3_decode.py", "xiaozhi-hub/main/xiaozhi-server/core/utils/mp3_decode.py")
        mp3_src = mp3_p.read_text("utf-8")
        self.assertIn("align_mask = ~3 if channels.value == 2 else ~1", mp3_src)

    def test_07_tutor_fixes_and_prefs_isolation(self):
        tut_p = _resolve("/usr/local/bin/thinksmart-tutor.py", "tutor/thinksmart-tutor.py")
        src = tut_p.read_text("utf-8")
        self.assertIn("return web.json_response(eng.update_progress(sid, body))", src)
        self.assertNotIn("await asyncio.to_thread(eng.update_progress", src)
        self.assertIn("def _prefs_path() -> Path:", src)
        self.assertIn("resp_hdrs['X-TTS-Fallback'] = '1'", src)
        self.assertIn("_close_tutor_accel_fds()", src)

        tut_html = _resolve("/usr/local/share/thinksmart-tutor/index.html", "tutor/web/index.html").read_text("utf-8")
        self.assertIn("audioEl.duration <= 0.25", tut_html)

        if HAS_AIOHTTP:
            tut = _load_mod("ts_tut_r26_audit", tut_p)
            with tempfile.TemporaryDirectory() as td:
                td_p = pathlib.Path(td)
                with mock.patch.object(tut, "HIST_PATH", td_p / "history.json"):
                    self.assertEqual(tut._prefs_path(), td_p / "prefs.json")

            # _trim_sessions safely handles object.__new__ without _seq_events
            eng_bare = object.__new__(tut.TutorEngine)
            eng_bare.sessions = collections.OrderedDict((f"s{i}", {"status": "ready"}) for i in range(4))
            eng_bare.active_session_id = "s3"
            eng_bare._trim_sessions(max_len=2)
            self.assertEqual(len(eng_bare.sessions), 2)

    def test_08_home_study_monitor_overlay_and_proximity(self):
        home_p = _resolve("/usr/local/bin/thinksmart-home.py", "home/thinksmart-home.py")
        home_src = home_p.read_text("utf-8")
        self.assertNotIn("_read_json", home_src)
        self.assertIn("async def _read_stream_bounded(", home_src)
        self.assertIn("def _consume_fut_exc(", home_src)
        self.assertIn("while lbl_s.startswith(MED_ALARM_PREFIX):", home_src)

        tools_js = _resolve("/usr/local/share/thinksmart-home/study_tools.js", "home/web/study_tools.js").read_text("utf-8")
        self.assertIn("const liveKid = (liveKids && (liveKids[stTool.scKid === 'kid2' ? 1 : 0] || liveKids[0])) || kid;", tools_js)

        study_p = _resolve("/usr/local/bin/thinksmart-study.py", "study/thinksmart-study.py")
        study_src = study_p.read_text("utf-8")
        self.assertIn("yday_sig", study_src)
        self.assertNotIn("request.headers.get('If-None-Match') == etag", study_src)

        mon_p = _resolve("/usr/local/bin/thinksmart-monitor.py", "monitor/thinksmart-monitor.py")
        mon_src = mon_p.read_text("utf-8")
        self.assertIn("type(s.get('id')) is int", mon_src)
        self.assertNotIn("request.headers.get('If-None-Match') == etag", mon_src)
        if HAS_AIOHTTP:
            mon = _load_mod("ts_mon_r26_audit", mon_p)
            self.assertEqual(mon.Monitor._clean_nezha_origin("status.internal.test"), "https://status.internal.test")
            for bad in ("http://127.0.0.1:8090", "https://localhost:8080", "http://169.254.169.254", "https://[::1]:8443"):
                self.assertEqual(mon.Monitor._clean_nezha_origin(bad), "")

        ov_js = _resolve("/usr/local/share/thinksmart-monitor/home_overlay.js", "monitor/web/home_overlay.js").read_text("utf-8")
        self.assertIn("tutorAudioPausedForVoice", ov_js)

        prox_src = _resolve("/usr/local/bin/vcnl4200-proximity-daemon.py", "system/bin/vcnl4200-proximity-daemon.py").read_text("utf-8")
        self.assertIn("self._bl_fd = -1", prox_src)

    def test_09_sync_failover_keys_and_mac_companion_when_in_repo(self):
        fk_p = _resolve("/usr/local/sbin/thinksmart-set-failover-keys", "system/sbin/thinksmart-set-failover-keys")
        fk_src = fk_p.read_text("utf-8")
        self.assertIn("def _redact_err(", fk_src)

        if not IS_REPO or REPO_ROOT is None:
            return
        sync_src = (REPO_ROOT / "tools" / "sync_device.py").read_text("utf-8")
        self.assertIn("tempfile.mkdtemp(prefix='ts_sync_', dir='/tmp')", sync_src)
        self.assertIn("StrictHostKeyChecking=accept-new", sync_src)
        self.assertIn("'journal_bytes'", sync_src)

        vb_p = REPO_ROOT / "mac-companion" / "study-vision" / "vision_bridge.py"
        vb_src = vb_p.read_text("utf-8")
        self.assertIn("_HEALTH_MEMO", vb_src)
        self.assertIn("        i += seg_len\n    return False", vb_src)

        vs_p = REPO_ROOT / "mac-companion" / "voice-server" / "server.py"
        vs_src = vs_p.read_text("utf-8")
        self.assertIn('detail="ASR transcription failed"', vs_src)
        self.assertNotIn('f"Upstream relay error: {e}"', vs_src)
        self.assertIn("max_relay_resp = 16 * 1024 * 1024", vs_src)


if __name__ == "__main__":
    unittest.main(verbosity=1)

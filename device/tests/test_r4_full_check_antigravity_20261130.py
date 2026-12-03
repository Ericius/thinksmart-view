#!/opt/thinksmart-addons/venv/bin/python
"""Round 4 full-stack regression tests (2026-11-30 Antigravity).

Hermetic, zero-audio, zero-display-wake, zero-live-state-mutation suite covering:
1. Admin streaming backup inspection (gzip-bomb / path-prefix / member cap), post-restore WAN clamp & snapshot pruning,
   and sbin / install / mac-companion hygiene.
2. Monitor servers_cache mtime precedence & traffic_ledger hot-reload, Study secret fail-closed & pre-NTP switch/voice-cache
   reload, Intercom camera_ended reaping, Screen-wake 2-0038 close/resolve, and Idle-blanker fs_event/dev_lost handling.
3. XiaoZhi Hub PromptManager emoji/language cache isolation, ChatDB.clear version=1 barrier against in-flight summaries,
   call_names PCM guard & sentence_id propagation, and ConnectionHandler multi-dialogue prompt sync & tool-turn closure.
4. Voice Client Events.publish level cap & voice_wake vad_ended recovery, QQMusic sleep_session_start -> sleep_preview
   lifecycle + concurrent play_tracks protection, and Tutor frontend session-id & dictation view guards.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import importlib.util
import io
import json
import os
import plistlib
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")


def _ensure_optional_web_stubs() -> None:
    try:
        import aiohttp  # noqa: F401
        return
    except ModuleNotFoundError:
        pass
    web_mod = types.ModuleType("aiohttp.web")
    web_mod.middleware = lambda fn: fn
    web_mod.AppKey = lambda name, _tp=None: name
    for attr in (
        "Application", "Response", "StreamResponse", "FileResponse", "WebSocketResponse",
        "HTTPException", "HTTPFound", "HTTPPermanentRedirect", "json_response",
    ):
        setattr(web_mod, attr, type(attr, (), {"__init__": lambda self, *a, **kw: None}))
    aio_mod = types.ModuleType("aiohttp")
    aio_mod.web = web_mod
    aio_mod.WSMsgType = types.SimpleNamespace(TEXT=1, BINARY=2, CLOSE=8, CLOSED=257, ERROR=258)
    for attr in ("ClientSession", "ClientTimeout", "ClientError", "ClientPayloadError", "TCPConnector"):
        setattr(aio_mod, attr, type(attr, (Exception if "Error" in attr else object,), {"__init__": lambda self, *a, **kw: None}))
    sys.modules["aiohttp"] = aio_mod
    sys.modules["aiohttp.web"] = web_mod
    yarl_mod = types.ModuleType("yarl")
    yarl_mod.URL = str
    sys.modules.setdefault("yarl", yarl_mod)


_ensure_optional_web_stubs()


def _find_paths() -> dict[str, Path]:
    here = Path(__file__).resolve().parent
    repo_dev = here.parent
    if (repo_dev / "admin/thinksmart-admin.py").is_file():
        root = repo_dev.parent
        return {
            "mode": Path("repo"),
            "root": root,
            "admin": repo_dev / "admin/thinksmart-admin.py",
            "admin_html": repo_dev / "admin/web/index.html",
            "backup_sbin": repo_dev / "system/sbin/thinksmart-backup",
            "search_sbin": repo_dev / "system/sbin/thinksmart-set-search-keys",
            "update_sbin": repo_dev / "system/sbin/thinksmart-update",
            "review_sbin": repo_dev / "system/sbin/thinksmart-review",
            "install_sh": repo_dev / "install.sh",
            "sync_py": root / "tools/sync_device.py",
            "build_py": root / "tools/build_baremetal_package.py",
            "mac_install": root / "mac-companion/install-mac.sh",
            "mac_manage": root / "mac-companion/voice-server/manage.sh",
            "monitor": repo_dev / "monitor/thinksmart-monitor.py",
            "home_ov": repo_dev / "monitor/web/home_overlay.js",
            "mon_html": repo_dev / "monitor/web/index.html",
            "wake": repo_dev / "system/bin/screen-wake-daemon.py",
            "udev_ts": repo_dev / "configs/etc/udev/rules.d/99-vp5-touchscreen-input.rules",
            "blanker": repo_dev / "kiosk/idle-blanker.py",
            "study": repo_dev / "study/thinksmart-study.py",
            "intercom": repo_dev / "intercom/thinksmart-intercom.py",
            "hub_srv": repo_dev / "xiaozhi-hub/main/xiaozhi-server",
            "client_pkg": repo_dev / "xiaozhi-client",
            "qqmusic": repo_dev / "qqmusic/thinksmart-qqmusic.py",
            "tutor_html": repo_dev / "tutor/web/index.html",
        }
    return {
        "mode": Path("device"),
        "root": Path("/opt/thinksmart-addons"),
        "admin": Path("/usr/local/bin/thinksmart-admin.py"),
        "admin_html": Path("/usr/local/share/thinksmart-admin/index.html"),
        "backup_sbin": Path("/usr/local/sbin/thinksmart-backup"),
        "search_sbin": Path("/usr/local/sbin/thinksmart-set-search-keys"),
        "update_sbin": Path("/usr/local/sbin/thinksmart-update"),
        "review_sbin": Path("/usr/local/sbin/thinksmart-review"),
        "install_sh": Path("/nonexistent"),
        "sync_py": Path("/nonexistent"),
        "build_py": Path("/nonexistent"),
        "mac_install": Path("/nonexistent"),
        "mac_manage": Path("/nonexistent"),
        "monitor": Path("/usr/local/bin/thinksmart-monitor.py"),
        "home_ov": Path("/usr/local/share/thinksmart-monitor/home_overlay.js"),
        "mon_html": Path("/usr/local/share/thinksmart-monitor/index.html"),
        "wake": Path("/usr/local/bin/screen-wake-daemon.py"),
        "udev_ts": Path("/etc/udev/rules.d/99-vp5-touchscreen-input.rules"),
        "blanker": Path("/usr/local/bin/idle-blanker.py"),
        "study": Path("/usr/local/bin/thinksmart-study.py"),
        "intercom": Path("/usr/local/bin/thinksmart-intercom.py"),
        "hub_srv": Path("/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server"),
        "client_pkg": Path("/opt/thinksmart/client/1.0.0-self"),
        "qqmusic": Path("/usr/local/bin/thinksmart-qqmusic.py"),
        "tutor_html": Path("/usr/local/share/thinksmart-tutor/index.html"),
    }


PATHS = _find_paths()
for _extra_sys_p in (
    PATHS["blanker"].parent,
    Path("/usr/local/bin"),
):
    if _extra_sys_p.is_dir() and str(_extra_sys_p) not in sys.path:
        sys.path.insert(0, str(_extra_sys_p))


def _load_mod(name: str, path: Path, env_patch: dict[str, str] | None = None):
    old_env = {}
    if env_patch:
        for k, v in env_patch.items():
            old_env[k] = os.environ.get(k)
            os.environ[k] = v
    try:
        if sys.version_info >= (3, 10):
            loader = importlib.machinery.SourceFileLoader(name, str(path))
            spec = importlib.util.spec_from_loader(name, loader)
            mod = importlib.util.module_from_spec(spec)
            loader.exec_module(mod)
            return mod
        import ast
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        fut = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations", asname=None)], level=0, lineno=1, col_offset=0)
        ins_idx = 1 if (tree.body and isinstance(tree.body[0], ast.Expr) and isinstance(getattr(tree.body[0], "value", None), ast.Constant)) else 0
        tree.body.insert(ins_idx, fut)
        mod = types.ModuleType(name)
        mod.__file__ = str(path)
        exec(compile(tree, str(path), "exec"), mod.__dict__)
        return mod
    finally:
        if env_patch:
            for k, old_v in old_env.items():
                if old_v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old_v


class Round4FullCheckTests(unittest.TestCase):
    def test_01_admin_backup_streaming_and_sbin_hygiene(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            adm = _load_mod(
                "ts_admin_r4",
                PATHS["admin"],
                {
                    "ADMIN_STATE": str(td_p / "admin"),
                    "ADMIN_RESTORE_BACKUP_DIR": str(td_p / "admin/restore-backups"),
                    "ADMIN_UPDATE_STATE": str(td_p / "update"),
                    "ADMIN_MUSIC_LOCAL": str(td_p / "music_local"),
                    "ADMIN_MUSIC_HUB": str(td_p / "music_hub"),
                    "ADMIN_MUSIC_USB": str(td_p / "music_usb"),
                    "ADMIN_MIHOMO_CFG": str(td_p / "mihomo/config.yaml"),
                    "ADMIN_HUB_DIR": str(td_p / "hub"),
                    "ADMIN_HOME_STATE": str(td_p / "home"),
                    "ADMIN_STUDY_STATE": str(td_p / "study"),
                    "ADMIN_TUTOR_STATE": str(td_p / "tutor"),
                    "ADMIN_MONITOR_STATE": str(td_p / "monitor"),
                    "ADMIN_CLIENT_CFG": str(td_p / "client/config.json"),
                    "ADMIN_CLIENT_ALARMS": str(td_p / "client/alarms.json"),
                    "ADMIN_QQ_CFG_DIR": str(td_p / "qqmusic"),
                    "ADMIN_QW_CFG_DIR": str(td_p / "qweather"),
                    "ADMIN_QQ_API": "http://127.0.0.1:9",
                    "ADMIN_MONITOR_API": "http://127.0.0.1:9",
                    "ADMIN_CLIENT_API": "http://127.0.0.1:9",
                },
            )
            adm.QQ_CFG_DIR = td_p / "qqmusic"
            adm.HUB_DIR = td_p / "hub"

            # 1a. Streaming tar.gz decompression bomb (> MAX_BACKUP_UNPACK_BYTES compressed into ~3 KB)
            orig_unpack = adm.MAX_BACKUP_UNPACK_BYTES
            adm.MAX_BACKUP_UNPACK_BYTES = 256 * 1024
            try:
                raw_buf = io.BytesIO()
                with tarfile.open(fileobj=raw_buf, mode="w:gz", compresslevel=9) as tf_bomb:
                    payload_bomb = b"A" * (3 * 1024 * 1024)
                    ti_b = tarfile.TarInfo(name="BACKUP_MANIFEST.json")
                    ti_b.size = len(payload_bomb)
                    tf_bomb.addfile(ti_b, io.BytesIO(payload_bomb))
                self.assertLess(len(raw_buf.getvalue()), 16384)
                with self.assertRaises(adm.ApiError) as ctx_bomb:
                    adm.inspect_backup_archive(raw_buf.getvalue())
                self.assertEqual(ctx_bomb.exception.status, 413)
            finally:
                adm.MAX_BACKUP_UNPACK_BYTES = orig_unpack

            # 1b. './../evil' path traversal prefix must NOT be stripped by lstrip('./')
            evil_buf = io.BytesIO()
            with tarfile.open(fileobj=evil_buf, mode="w:gz") as tf:
                ti = tarfile.TarInfo(name="./../evil.json")
                ti.size = 2
                tf.addfile(ti, io.BytesIO(b"{}"))
            with self.assertRaises(adm.ApiError) as ctx_path:
                adm.inspect_backup_archive(evil_buf.getvalue())
            self.assertIn("非法路径", ctx_path.exception.msg)

            # 1c. Member count cap enforced incrementally
            many_buf = io.BytesIO()
            with tarfile.open(fileobj=many_buf, mode="w:gz") as tf:
                for idx in range(adm.MAX_BACKUP_MEMBERS + 2):
                    ti = tarfile.TarInfo(name=f"dir_{idx}/")
                    ti.type = tarfile.DIRTYPE
                    tf.addfile(ti)
            with self.assertRaises(adm.ApiError) as ctx_cnt:
                adm.inspect_backup_archive(many_buf.getvalue())
            self.assertIn("数量过多", ctx_cnt.exception.msg)

            # 1d. Post-restore WAN clamp when archive auth.json has empty hash + prune to 10 snapshots
            (td_p / "admin").mkdir(parents=True, exist_ok=True)
            (td_p / "admin/auth.json").write_text(
                json.dumps({"username": "admin", "hash": "scrypt$existing", "updated_at": 1}),
                encoding="utf-8",
            )
            rb_dir = td_p / "admin/restore-backups"
            rb_dir.mkdir(parents=True, exist_ok=True)
            for i in range(13):
                old_d = rb_dir / f"thinksmart-restore-20260101-0000{i:02d}-aaaa"
                old_d.mkdir()
                os.utime(old_d, (1700000000 + i, 1700000000 + i))

            auth_empty_bytes = b"{}\n"
            wan_on_bytes = b'{"enabled": true}\n'
            manifest_obj = {
                "format": adm.BACKUP_FORMAT,
                "mode": "full",
                "created_at": 1700000100,
                "files": [
                    {
                        "arc": "admin/auth.json",
                        "size": len(auth_empty_bytes),
                        "sha256": hashlib.sha256(auth_empty_bytes).hexdigest(),
                    },
                    {
                        "arc": "admin/wan_access.json",
                        "size": len(wan_on_bytes),
                        "sha256": hashlib.sha256(wan_on_bytes).hexdigest(),
                    },
                ],
            }
            man_bytes = json.dumps(manifest_obj).encode("utf-8")
            valid_buf = io.BytesIO()
            with tarfile.open(fileobj=valid_buf, mode="w:gz") as tf:
                for arc_n, b_payload in (
                    ("BACKUP_MANIFEST.json", man_bytes),
                    ("admin/auth.json", auth_empty_bytes),
                    ("admin/wan_access.json", wan_on_bytes),
                ):
                    ti = tarfile.TarInfo(name=arc_n)
                    ti.size = len(b_payload)
                    tf.addfile(ti, io.BytesIO(b_payload))

            res = adm.restore_backup_archive(valid_buf.getvalue())
            self.assertTrue(res["ok"])
            wan_after = json.loads((td_p / "admin/wan_access.json").read_text(encoding="utf-8"))
            self.assertFalse(wan_after["enabled"])
            kept_snaps = list(rb_dir.glob("thinksmart-restore-*"))
            self.assertEqual(len(kept_snaps), 10)

            # 1e. thinksmart-backup _chown_ubuntu_if_root walks intermediate home ancestors
            bk_mod = _load_mod("ts_backup_sbin_r4", PATHS["backup_sbin"])
            fake_home = td_p / "fake_ubuntu"
            nested_file = fake_home / ".local/share/thinksmart-client/alarms/alarms.json"
            nested_file.parent.mkdir(parents=True, exist_ok=True)
            nested_file.write_text("[]", encoding="utf-8")
            adm.CLIENT_ALARMS_PATH = nested_file
            chowned = []
            orig_euid = os.geteuid
            orig_pwnam = bk_mod.pwd.getpwnam
            orig_chown = os.chown
            try:
                os.geteuid = lambda: 0
                bk_mod.pwd.getpwnam = lambda _u: types.SimpleNamespace(pw_uid=1000, pw_gid=1000, pw_dir=str(fake_home))
                os.chown = lambda p, u, g, follow_symlinks=True: chowned.append(Path(p))
                bk_mod._chown_ubuntu_if_root(adm)
            finally:
                os.geteuid = orig_euid
                bk_mod.pwd.getpwnam = orig_pwnam
                os.chown = orig_chown
            self.assertIn(fake_home / ".local", chowned)
            self.assertIn(fake_home / ".local/share", chowned)

            # 1f. Admin web index.html & sbin structural checks
            adm_html = PATHS["admin_html"].read_text(encoding="utf-8")
            self.assertIn("cfgDirty.clear();", adm_html)
            self.assertIn("/opt/thinksmart/client/1.0.0-self/**", PATHS["review_sbin"].read_text(encoding="utf-8"))
            self.assertIn("STATE.is_symlink() or STATUS.is_symlink()", PATHS["update_sbin"].read_text(encoding="utf-8"))
            self.assertIn("fd_owned = False", PATHS["search_sbin"].read_text(encoding="utf-8"))
            if PATHS["mac_install"].is_file():
                mac_inst = PATHS["mac_install"].read_text(encoding="utf-8")
                self.assertIn("{sub(k): sub(val) for k, val in v.items()}", mac_inst)
                mac_mgr = PATHS["mac_manage"].read_text(encoding="utf-8")
                self.assertIn("tail_logs()", mac_mgr)

    def test_02_monitor_study_intercom_wake_blanker(self):
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            assets_d = td_p / "assets"
            state_d = td_p / "state"
            assets_d.mkdir()
            state_d.mkdir()
            (assets_d / "traffic.json").write_text(
                json.dumps(
                    {
                        "server_id": 99,
                        "local_rules": {
                            "1": {"server_id": 1, "reset_day": 1, "limit_bytes": 1000000000, "mode": "both"}
                        },
                    }
                ),
                encoding="utf-8",
            )
            mon_mod = _load_mod("ts_monitor_r4", PATHS["monitor"])
            # Newer assets/servers.json vs older state/servers_cache.json -> servers.json wins
            srv_p = assets_d / "servers.json"
            cache_p = state_d / "servers_cache.json"
            cache_p.write_text(json.dumps([{"id": 1, "name": "StaleCache"}]), encoding="utf-8")
            os.utime(cache_p, (1700000000, 1700000000))
            srv_p.write_text(json.dumps([{"id": 1, "name": "FreshSeed"}, {"id": 2, "name": "Node2"}]), encoding="utf-8")
            os.utime(srv_p, (1700000100, 1700000100))

            m = mon_mod.Monitor(assets_d, state_dir=state_d, auto_discover=True)
            self.assertEqual([s["name"] for s in m.seed], ["FreshSeed", "Node2"])

            # Hot-reload traffic_ledger.json when externally modified on disk
            now_dt = mon_mod.dt.datetime.fromtimestamp(1764400000.0, tz=mon_mod.SH_TZ)
            start_dt, end_dt = mon_mod.compute_billing_cycle(1, now_dt)
            ledger_p = state_d / "traffic_ledger.json"
            ledger_p.write_text(
                json.dumps(
                    {
                        "servers": {
                            "1": {
                                "from": start_dt.isoformat(),
                                "to": end_dt.isoformat(),
                                "acc_in": 123456,
                                "acc_out": 654321,
                                "last_in": 123456,
                                "last_out": 654321,
                                "complete": True,
                                "updated_at": 1764399900.0,
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )
            extra = m._build_local_extra_traffic(1764400000.0)
            self.assertEqual(extra["1"]["used_bytes"], 123456 + 654321)

            # Study: secret fail-closed + pre-NTP switch(False)
            study_state = td_p / "study"
            study_state.mkdir()
            st_mod = _load_mod("ts_study_r4", PATHS["study"], {"STATE_DIRECTORY": str(study_state)})
            comp = st_mod.Companion()
            sec_p = study_state / "secret"
            sec_p.write_text("aa" * 32 + "\n", encoding="utf-8")
            os.chmod(sec_p, 0o600)
            self.assertEqual(comp._ensure_secret(), bytes.fromhex("aa" * 32))
            sec_p.write_text("not-valid-hex!!\n", encoding="utf-8")
            os.utime(sec_p, (time.time() + 5, time.time() + 5))
            with self.assertRaises(PermissionError):
                comp._ensure_secret()
            self.assertIsNone(comp.secret)

            # Pre-NTP enabled_at in future -> switch(False) must still persist enabled=False on disk
            (study_state / "config.json").write_text(
                json.dumps({"enabled": True, "enabled_at": int(time.time()) + 86400}),
                encoding="utf-8",
            )
            st_mod._CONFIG_CACHE = (None, None)
            cfg_loaded = st_mod.load_config()
            self.assertFalse(cfg_loaded["enabled"])
            self.assertTrue(st_mod._PRE_NTP_PENDING)
            comp.switch(False, "user", announce=False)
            raw_after = json.loads((study_state / "config.json").read_text(encoding="utf-8"))
            self.assertFalse(raw_after["enabled"])
            self.assertEqual(raw_after["enabled_at"], 0)

            # Intercom camera_ended reaps proc & clears cam_proc even when demand dropped
            ic_src = PATHS["intercom"].read_text(encoding="utf-8")
            self.assertIn("if not _demand_now():", ic_src)
            self.assertIn('"call_busy"}, timeout=1.0, max_buf=None', ic_src)

            # Screen-wake & idle-blanker & monitor web checks
            wake_mod = _load_mod("ts_wake_r4", PATHS["wake"])
            r_fd, w_fd = os.pipe()
            os.close(w_fd)
            wake_mod._active_touch_fd = r_fd
            wake_mod._close_active_touch_fd()
            self.assertIsNone(wake_mod._active_touch_fd)
            with self.assertRaises(OSError):
                os.fstat(r_fd)
            self.assertIn('KERNELS=="2-0038"', PATHS["udev_ts"].read_text(encoding="utf-8"))
            bl_src = PATHS["blanker"].read_text(encoding="utf-8")
            self.assertIn("drain.fs_event = True", bl_src)
            self.assertIn("drain.dev_lost = True", bl_src)
            self.assertIn("readyTimer = setTimeout", PATHS["home_ov"].read_text(encoding="utf-8"))
            self.assertIn("e.origin === PO && e.source === window.parent", PATHS["mon_html"].read_text(encoding="utf-8"))

    def test_03_hub_prompt_tts_callnames_chathistory(self):
        hub_srv = PATHS["hub_srv"]
        # Test ChatDB.clear version=1 barrier directly via sqlite3 / chat_history source or Hub venv
        hub_venv_py = hub_srv / ".venv/bin/python"
        probe_code = r"""
import asyncio, inspect, os, sys, tempfile, types
from pathlib import Path

with tempfile.TemporaryDirectory() as td:
    from core.agent.chat_history import ChatDB
    cdb = ChatDB(os.path.join(td, "chat.db"))
    try:
        # Brand new device with messages but NO device_memory row yet
        cdb.insert("dev-r4", "DeepSeekLLM", "user", "你好", created=1.0)
        cdb.insert("dev-r4", "DeepSeekLLM", "assistant", "你好呀", created=2.0)
        assert cdb.memory("dev-r4")["version"] == 0
        deleted = cdb.clear("dev-r4")
        assert deleted == 2
        mem_after = cdb.memory("dev-r4")
        assert mem_after["version"] == 1, mem_after
        # In-flight background summarization from before clear (expect_version=0) MUST fail CAS!
        ok_stale = cdb.set_memory("dev-r4", "旧对话摘要不应复活", "DeepSeekLLM", expect_version=0)
        assert ok_stale is False
        assert cdb.memory("dev-r4")["summary"] == ""
    finally:
        cdb._conn.close()

from core.utils import prompt_manager as pm_mod
pm_src = inspect.getsource(pm_mod)
assert "device_prompt:{device_id}:{today_date}" in pm_src
assert ":e{int(bool(emoji_enabled))}:{language}" in pm_src

from core.agent import call_names as cn_mod
cn_src = inspect.getsource(cn_mod)
assert 'getattr(conn, "audio_format", "opus") != "pcm"' in cn_src
assert "speak_txt(conn, reply, sentence_id=sid)" in cn_src

from core import connection as conn_mod
c_src = inspect.getsource(conn_mod.ConnectionHandler)
assert 'for dlg in ((getattr(self, "hub_route", None) or {}).get("dialogues") or {}).values():' in c_src
assert "content_detail=text, sentence_id=sentence_id" in c_src
print("R4_HUB_PROBE_OK")
"""
        if hub_venv_py.is_file():
            proc = subprocess.run(
                [str(hub_venv_py), "-B", "-c", probe_code],
                cwd=str(hub_srv),
                env={**os.environ, "PYTHONPATH": str(hub_srv), "PYTHONDONTWRITEBYTECODE": "1"},
                capture_output=True,
                text=True,
                timeout=25,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertIn("R4_HUB_PROBE_OK", proc.stdout)
        else:
            # Local Mac without Hub .venv: run direct SQLite logic on ChatDB extracted from chat_history.py + AST checks
            ch_src = (hub_srv / "core/agent/chat_history.py").read_text(encoding="utf-8")
            self.assertIn("INSERT INTO device_memory(device, summary, version, source, updated)", ch_src)
            self.assertIn("with _sync_lock:", ch_src)
            pm_src = (hub_srv / "core/utils/prompt_manager.py").read_text(encoding="utf-8")
            self.assertIn("device_prompt:{device_id}:{today_date}", pm_src)
            self.assertIn(":e{int(bool(emoji_enabled))}:{language}", pm_src)
            cn_src = (hub_srv / "core/agent/call_names.py").read_text(encoding="utf-8")
            self.assertIn('getattr(conn, "audio_format", "opus") != "pcm"', cn_src)
            self.assertIn("speak_txt(conn, reply, sentence_id=sid)", cn_src)
            c_src = (hub_srv / "core/connection.py").read_text(encoding="utf-8")
            self.assertIn('for dlg in ((getattr(self, "hub_route", None) or {}).get("dialogues") or {}).values():', c_src)
            self.assertIn("content_detail=text, sentence_id=sentence_id", c_src)

    def test_04_client_qqmusic_and_tutor_frontend(self):
        # 4a. Client Events.publish level cap & state non-starvation
        cli_root = PATHS["client_pkg"]
        cli_venv_py = cli_root / ".venv/bin/python"
        if cli_venv_py.is_file():
            cli_probe = r"""
import asyncio
from thinksmart_client.app import Events

async def _run():
    ev = Events()
    q = asyncio.Queue()
    ev.queues.add(q)
    for i in range(520):
        ev.publish("level", {"mic": 0.1, "out": 0.0})
    assert q.qsize() == 4, q.qsize()
    ev.publish("state", {"state": "idle"})
    assert q.qsize() == 5
    items = [q.get_nowait()[0] for _ in range(q.qsize())]
    assert items[-1] == "state"
    print("R4_CLI_OK")

asyncio.run(_run())
"""
            proc = subprocess.run(
                [str(cli_venv_py), "-B", "-c", cli_probe],
                cwd=str(cli_root),
                env={**os.environ, "PYTHONPATH": str(cli_root), "PYTHONDONTWRITEBYTECODE": "1"},
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
            self.assertIn("R4_CLI_OK", proc.stdout)
        else:
            app_src = (cli_root / "thinksmart_client/app.py").read_text(encoding="utf-8")
            self.assertIn("if event == 'level' and q.qsize() >= 4:", app_src)
            self.assertIn("was_vad_ended = bool(self.vad_ended)", app_src)

        # 4b. QQMusic sleep_session_start -> sleep_session_stop -> sleep_preview & concurrent play_tracks
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            qq = _load_mod("ts_qqmusic_r4", PATHS["qqmusic"])
            qq.SLEEP_STATE_PATH = td_p / "sleep.json"
            qq._sunrise_mark_stopped = lambda: None
            qq._yield_airplay_audio_if_active = lambda: None

            e = object.__new__(qq.QQMusicEngine)
            e._lock = threading.Lock()
            e.volume = 55
            e.playing = False
            e.paused = False
            e.ambient_preset = None
            e.ambient_layer = None
            e.ambient_layer_gain = 0.45
            e.sleep_mode = None
            e.sleep_deadline = 0.0
            e.sleep_started_mono = 0.0
            e.sleep_ends_wall = 0.0
            e.sleep_tracks_left = 0
            e.sleep_fade = 0.0
            e.sleep_night = False
            e.sleep_total = 0
            e.sleep_session = None
            e._preview = None
            e._wake = None
            e._sleep_state = {"wake": True, "wake_time": "07:00", "sleep_volume": 25, "last": None, "last_started": None, "restore": None}
            e.set_volume = lambda v: setattr(e, "volume", int(v)) or {"ok": True, "volume": e.volume}
            e.set_ambient = lambda p, volume=None, layer=None, layer_gain=None: (
                setattr(e, "ambient_preset", None if p == "off" else p) or {"ok": True}
            )
            e.control = lambda a, *_args, **_kw: (
                setattr(e, "playing", False) if a == "stop" else None
            ) or {"ok": True}

            r_start = e.sleep_session_start(sound="rain", minutes=30, volume=20)
            self.assertTrue(r_start["ok"])
            self.assertEqual(e._sleep_active_start_seq, 0)
            # While session is active, preview is rejected
            self.assertFalse(e.sleep_preview(sound="waves", seconds=10)["ok"])
            # Stop session immediately (ambient_preset cleared first so it ends synchronously without 2.5s fade)
            e.ambient_preset = None
            r_stop = e.sleep_session_stop()
            self.assertTrue(r_stop["ok"])
            self.assertIsNone(e.sleep_session)
            # Now sleep_preview MUST succeed (regression test for sticky _sleep_active_start_seq!)
            r_pv = e.sleep_preview(sound="waves", volume=18, seconds=10)
            self.assertTrue(r_pv["ok"], r_pv)

            # Concurrent external play_tracks while sleep_session_start fetches playlist must win & keep playing
            e.sleep_preview_stop()
            in_fetch = threading.Event()
            allow_finish = threading.Event()
            orig_fetch = qq.qq_playlist_tracks
            orig_playable = qq._qq_playable_tracks
            try:
                def _slow_fetch(_pid, _lim):
                    in_fetch.set()
                    allow_finish.wait(timeout=3.0)
                    return [{"mid": "slp1", "title": "SleepTrack", "playable": True}]

                qq.qq_playlist_tracks = _slow_fetch
                qq._qq_playable_tracks = lambda trs: list(trs)

                def _fake_play_tracks(trs, idx=0):
                    with e._lock:
                        if not getattr(qq._SLEEP_START_TLS, "in_sleep_start", False):
                            e._sleep_op_seq = getattr(e, "_sleep_op_seq", 0) + 1
                            e._sleep_replaced_seq = e._sleep_op_seq
                        e.playing = True
                        e.paused = False
                        e.current = trs[idx]
                    return {"ok": True}

                e.play_tracks = _fake_play_tracks
                out_box = {}
                valid_pid = qq.SLEEP_PLAYLISTS[0]["id"]
                t = threading.Thread(
                    target=lambda: out_box.setdefault(
                        "res", e.sleep_session_start(sound={"kind": "playlist", "id": valid_pid}, minutes=30)
                    )
                )
                t.start()
                self.assertTrue(in_fetch.wait(timeout=2.0))
                e.play_tracks([{"mid": "usr1", "title": "UserSong"}], 0)
                allow_finish.set()
                t.join(timeout=3.0)
                self.assertFalse(out_box["res"]["ok"])
                self.assertTrue(e.playing)
                self.assertEqual(e.current["mid"], "usr1")
            finally:
                qq.qq_playlist_tracks = orig_fetch
                qq._qq_playable_tracks = orig_playable

        # 4c. Tutor web frontend session-id & dictation visibility guards
        tutor_html = PATHS["tutor_html"].read_text(encoding="utf-8")
        self.assertGreaterEqual(tutor_html.count("if (!session || session.id !== reqSid) return;"), 9)
        self.assertIn("currentView !== 'dictation' || !subVis || document.hidden", tutor_html)


if __name__ == "__main__":
    unittest.main()

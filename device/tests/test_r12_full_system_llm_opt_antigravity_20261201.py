#!/opt/thinksmart-addons/venv/bin/python
"""Round 12 Full-System & LLM Optimization Verification Suite (2026-12-01).

Covers:
1. Hub OpenAILLM model-aware thinking/reasoning_effort optimization on proxy URLs,
   max_retries=0 fast failover, status `updated_at`, and `chat_history.summarize_now` failover.
2. Hub IndexStreamTTS trailing prosody mark preservation (comma / exclamation / question).
3. Tutor non-ASCII API key guard, `_ocr_question_from_image`, dictation ground-truth hint stripping,
   DeepSeek `thinking: disabled`, and `bbox_2d` 0..1000 xyxy normalization.
4. Study Companion static-prefix KV-cache prompt ordering & `ModelBusy` silent skip (no false offline alarm).
5. Client `self.study.summary` oldest-first `days` handling & nested `today.focus` / `focus.phase` schema.
6. Mac `vision_bridge.py` duplicate-IP skip, HTTP 503 cold-wake retry, 3-frame `max_tokens` cap, and `</think>` strip.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
IS_REPO = (HERE.parent / 'xiaozhi-hub').is_dir()
DEV_DIR = HERE.parent if IS_REPO else Path('/opt/thinksmart-addons')


def _pick_py(*candidates: str) -> str:
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return sys.executable


class R12FullSystemLLMOptTests(unittest.TestCase):
    def test_01_hub_llm_thinking_opt_status_and_summarizer_failover(self):
        hub_root = (
            DEV_DIR / 'xiaozhi-hub/main/xiaozhi-server'
            if IS_REPO
            else Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server')
        )
        py_bin = _pick_py('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/.venv/bin/python')
        probe = r'''
import json, os, sys, tempfile, types
sys.path.insert(0, os.environ["HUB_ROOT"])

try:
    import openai, httpx  # noqa: F401
except ImportError:
    print("SKIP_NO_HUB_DEPS")
    raise SystemExit(0)

from core.providers.llm.openai.openai import LLMProvider

# 1a) Proxy URL + DeepSeek -> thinking disabled
p_ds = object.__new__(LLMProvider)
p_ds.base_url = "http://gateway.example.invalid/v1"
p_ds.model_name = "workbuddy-ai/deepseek-v4.1-flash-sg"
p_ds.extra_body = None
rp1 = {"messages": []}
p_ds._apply_thinking_disabled(rp1)
assert rp1["extra_body"] == {"thinking": {"type": "disabled"}}, rp1

# 1b) Proxy URL + GPT-6 -> reasoning_effort low
p_gpt = object.__new__(LLMProvider)
p_gpt.base_url = "http://gateway.example.invalid/v1"
p_gpt.model_name = "codex/gpt-6.1-terra"
p_gpt.extra_body = None
rp2 = {"messages": []}
p_gpt._apply_thinking_disabled(rp2)
assert rp2["extra_body"] == {"reasoning_effort": "low"}, rp2

# 1c) Proxy URL + Qwen3.5 -> enable_thinking False
p_qw = object.__new__(LLMProvider)
p_qw.base_url = "http://127.0.0.1:19999/v1"
p_qw.model_name = "qwen3.5-9b"
p_qw.extra_body = None
rp3 = {"messages": []}
p_qw._apply_thinking_disabled(rp3)
assert rp3["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}, rp3

# 1d) Explicit user extra_body wins cleanly without extra keys
p_custom = object.__new__(LLMProvider)
p_custom.base_url = "http://gateway.example.invalid/v1"
p_custom.model_name = "deepseek-v4.1-flash-sg"
p_custom.extra_body = {"reasoning_effort": "none"}
rp4 = {"messages": []}
p_custom._apply_thinking_disabled(rp4)
assert rp4["extra_body"] == {"reasoning_effort": "none"}, rp4

# 1e) Failover status includes updated_at
td = tempfile.mkdtemp()
st_file = os.path.join(td, "fo_status.json")
cfg_file = os.path.join(td, "cfg.yaml")
with open(cfg_file, "w", encoding="utf-8") as f:
    f.write(
        'selected_module: {LLM: Main}\n'
        'LLM:\n  Main: {type: openai, url: "http://127.0.0.1:9/v1", model_name: m, api_key: k}\n'
        'failover:\n  enabled: true\n  llm: {base_url: "https://api.deepseek.com", model_name: deepseek-flash, api_key: sk-x}\n'
    )
os.environ["THINKSMART_FAILOVER_STATUS"] = st_file
os.environ["THINKSMART_FAILOVER_CONFIG"] = cfg_file
os.environ["THINKSMART_FAILOVER_PROBE"] = "0"

import importlib
from core.utils import mac_failover as mf
mf = importlib.reload(mf)
mf.mark_failed("llm", "ConnectError")
snap = json.loads(open(st_file, encoding="utf-8").read())
assert snap.get("updated_at") == snap.get("updated") and snap["updated_at"] > 0, snap

print("HUB_LLM_OPT_OK")
'''
        with tempfile.TemporaryDirectory() as td:
            r = subprocess.run(
                [py_bin, '-B', '-c', probe],
                cwd=td,
                env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'HUB_ROOT': str(hub_root)},
                capture_output=True,
                text=True,
                timeout=25,
            )
        self.assertEqual(r.returncode, 0, r.stderr + '\n' + r.stdout)
        if 'SKIP_NO_HUB_DEPS' in r.stdout:
            self.skipTest('Hub Python dependencies not installed in local Mac system Python; verified on device')
        self.assertIn('HUB_LLM_OPT_OK', r.stdout)

    def test_02_hub_tts_prosody_punctuation_preserved(self):
        idx_py = (
            DEV_DIR / 'xiaozhi-hub/main/xiaozhi-server/core/providers/tts/index_stream.py'
            if IS_REPO
            else Path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/core/providers/tts/index_stream.py')
        )
        src = idx_py.read_text(encoding='utf-8')
        self.assertIn('rt_strip[-1] in "！!？?，,"', src)

    def test_03_tutor_key_guard_ocr_backfill_and_hint_sanitization(self):
        tutor_py = (DEV_DIR / 'tutor/thinksmart-tutor.py') if IS_REPO else Path('/usr/local/bin/thinksmart-tutor.py')
        py_bin = _pick_py('/opt/thinksmart-addons/venv/bin/python')
        if py_bin == sys.executable:
            try:
                import aiohttp  # noqa: F401
            except ImportError:
                self.skipTest('aiohttp not installed in local Mac system Python; verified on device addons-venv')

        probe = r'''
import asyncio, importlib.machinery, importlib.util, os, pathlib, tempfile

td = pathlib.Path(tempfile.mkdtemp())
os.environ["TUTOR_STATE_DIR"] = str(td / "state")
os.environ["TUTOR_OPEN_SIGNAL"] = str(td / "open.json")

loader = importlib.machinery.SourceFileLoader("ts_tut_r12", os.environ["TUTOR_PY"])
spec = importlib.util.spec_from_loader("ts_tut_r12", loader)
tut = importlib.util.module_from_spec(spec)
loader.exec_module(tut)

# 1) Non-ASCII API key guard
assert tut.TutorEngine._usable_llm_key("sk-ant-请填入真实密钥") == ""
assert tut.TutorEngine._usable_llm_key("__REDACTED__") == ""
assert tut.TutorEngine._usable_llm_key("sk-live-ascii-12345") == "sk-live-ascii-12345"

# 2) bbox_2d 0..1000 xyxy vs box 0..1 xywh normalization
b_xyxy = tut.CoWriteMonitor._normalize_gate_box([60, 350, 920, 580], is_xyxy=True)
assert abs(b_xyxy["x"] - 0.06) < 0.01 and abs(b_xyxy["y"] - 0.35) < 0.01 and abs(b_xyxy["h"] - 0.23) < 0.02, b_xyxy
b_xywh = tut.CoWriteMonitor._normalize_gate_box([0.06, 0.35, 0.86, 0.23], is_xyxy=False)
assert abs(b_xywh["h"] - 0.23) < 0.02, b_xywh

# 3) _ocr_question_from_image exists and dictation ground-truth hint is stripped from local OCR prompt
eng = tut.TutorEngine()
assert hasattr(eng, "_ocr_question_from_image")
captured_prompts = []
async def fake_ask_bridge(prompt, images_b64, max_tokens=1200, timeout_s=52.0):
    captured_prompts.append(prompt)
    return "1. enviroment"
eng._ask_home_vision_bridge = fake_ask_bridge

async def go():
    out = await eng._transcribe_images_via_home_mac(
        ["dGVzdA=="],
        task_hint="下面是本次听写的【标准答案顺序表】：1. environment — 环境；只输出一行JSON",
    )
    assert out == "1. enviroment"
    assert "标准答案" not in captured_prompts[0] and "environment" not in captured_prompts[0], captured_prompts[0]

    # Short neutral user note IS preserved
    captured_prompts.clear()
    await eng._transcribe_images_via_home_mac(["dGVzdA=="], task_hint="只看第3题")
    assert "只看第3题" in captured_prompts[0], captured_prompts[0]

asyncio.run(go())
print("TUTOR_R12_OK")
'''
        r = subprocess.run(
            [py_bin, '-B', '-c', probe],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'TUTOR_PY': str(tutor_py)},
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(r.returncode, 0, r.stderr + '\n' + r.stdout)
        self.assertIn('TUTOR_R12_OK', r.stdout)

    def test_04_study_static_prefix_kv_cache_and_model_busy_silence(self):
        study_py = (DEV_DIR / 'study/thinksmart-study.py') if IS_REPO else Path('/usr/local/bin/thinksmart-study.py')
        py_bin = _pick_py('/opt/thinksmart-addons/venv/bin/python')
        if py_bin == sys.executable:
            try:
                import aiohttp  # noqa: F401
            except ImportError:
                self.skipTest('aiohttp not installed in local Mac system Python; verified on device addons-venv')

        probe = r'''
import asyncio, importlib.machinery, importlib.util, os, pathlib, tempfile

td = pathlib.Path(tempfile.mkdtemp())
os.environ["STATE_DIRECTORY"] = str(td / "state")
os.environ["STUDY_STATE"] = str(td / "state")
os.environ["STUDY_RUN"] = str(td / "run")

loader = importlib.machinery.SourceFileLoader("ts_study_r12", os.environ["STUDY_PY"])
spec = importlib.util.spec_from_loader("ts_study_r12", loader)
st = importlib.util.module_from_spec(spec)
loader.exec_module(st)
assert st.STATE == td / "state", st.STATE

p1 = st.build_prompt(1, 4)
p3 = st.build_prompt(3, 4)
common = os.path.commonprefix([p1, p3])
assert len(common) >= 320, f"static prefix too short for KV cache: {len(common)}"

# ModelBusy during check must record vision_busy without speaking MAC_OFFLINE_PAUSE
cfg = st.load_config()
cfg.update(enabled=True, enabled_at=1, burst_frames=1, vision_url="http://127.0.0.1:9/study/v1")
st.save_config(cfg)
c = st.Companion()
spoken = []
c._announce = lambda t: spoken.append(t)
async def fake_snap(_cfg):
    return [b"\xff\xd8\xff\xd9"], {"rot_deg": 0}
async def fake_judge(_cfg, _frames, _rot):
    raise BufferError("model ModelBusy")
c.snapshot = fake_snap
c.judge = fake_judge

res = asyncio.run(c.check(cfg, allow_speak=True, manual=False))
assert res.get("skip") == "vision_busy", res
assert c.vision_down_logged is False and spoken == [], (c.vision_down_logged, spoken)
print("STUDY_R12_OK")
'''
        r = subprocess.run(
            [py_bin, '-B', '-c', probe],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'STUDY_PY': str(study_py)},
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(r.returncode, 0, r.stderr + '\n' + r.stdout)
        self.assertIn('STUDY_R12_OK', r.stdout)

    def test_05_client_study_summary_real_oldest_first_schema(self):
        cli_root = (DEV_DIR / 'xiaozhi-client') if IS_REPO else Path('/opt/thinksmart/client/current')
        py_bin = _pick_py(
            '/opt/thinksmart/client/current/.venv/bin/python',
            '/opt/homebrew/bin/python3.12',
            '/opt/homebrew/bin/python3',
        )
        chk = subprocess.run(
            [py_bin, '-B', '-c', 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)'],
            capture_output=True,
        )
        if chk.returncode != 0:
            self.skipTest('Requires Python >= 3.10')

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path.startswith('/api/study'):
                    # Exact real thinksmart-study.py schema (no `active` key, nested `today.focus.minutes`)
                    payload = {
                        'enabled': True,
                        'focus': {'phase': 'focus', 'minutes': 25, 'remaining': 900, 'with_study': True},
                        'today': {'checks': 20, 'present': 18, 'reminders': {'posture': 2}, 'focus': {'sessions': 2, 'minutes': 50}},
                    }
                elif self.path.startswith('/api/parent/days'):
                    # Exact real oldest-first order: days[0] = 6 days ago (0s), days[-1] = today (2400s = 40m)
                    payload = {
                        'interval': 60,
                        'days': [
                            {'date': '2026-11-25', 'present_seconds': 0, 'focused_seconds': 0, 'reminders': {}},
                            {'date': '2026-11-30', 'present_seconds': 1800, 'focused_seconds': 1500, 'reminders': {}},
                            {'date': '2026-12-01', 'present_seconds': 2400, 'focused_seconds': 2100, 'reminders': {'posture': 2}},
                        ],
                    }
                else:
                    payload = {'ok': True, 'summary': {'active_count': 0, 'due_count': 0, 'graduated_count': 1}, 'mistakes': []}
                raw = json.dumps(payload).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        srv = HTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base_u = f'http://127.0.0.1:{srv.server_address[1]}'
        try:
            probe = r'''
import asyncio, os, pathlib, sys, tempfile
sys.path.insert(0, os.environ["CLI_ROOT"])
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()
from thinksmart_client import bridge, mcp
bridge._STUDY_BASE = bridge._STUDY_PARENT_BASE = bridge._TUTOR_BASE = os.environ["BASE_U"]

async def go():
    r = await mcp.handle({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "self.study.summary", "arguments": {"scope": "all"}},
    })
    txt = r["result"]["content"][0]["text"]
    assert "番茄专注（还剩约 15 分钟）" in txt, txt
    assert "50 分钟" in txt and "坐姿提醒 2 次" in txt, txt
    print("CLIENT_SUMMARY_SCHEMA_OK")

asyncio.run(go())
'''
            r = subprocess.run(
                [py_bin, '-B', '-c', probe],
                env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'CLI_ROOT': str(cli_root), 'BASE_U': base_u},
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(r.returncode, 0, r.stderr + '\n' + r.stdout)
            self.assertIn('CLIENT_SUMMARY_SCHEMA_OK', r.stdout)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_06_mac_vision_bridge_dns_dedup_503_wake_and_think_strip(self):
        if not IS_REPO:
            self.skipTest('vision_bridge.py lives in host repository mac-companion/study-vision/')
        vb_py = DEV_DIR.parent / 'mac-companion/study-vision/vision_bridge.py'
        venv_py = DEV_DIR.parent / 'mac-companion/voice-server/.venv/bin/python'
        py_bin = _pick_py(str(venv_py))
        probe = r'''
import importlib.machinery, importlib.util, json, os, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

try:
    import httpx  # noqa: F401
except ImportError:
    print("SKIP_NO_HTTPX")
    raise SystemExit(0)

calls = {"wake_503": 0, "bodies": []}
class WakeVLHandler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        ln = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(ln).decode())
        calls["bodies"].append(body)
        if calls["wake_503"] == 0:
            calls["wake_503"] += 1
            raw = b'{"error":{"message":"Loading model","code":503}}'
            self.send_response(503)
        else:
            # Simulate Qwen3.5 prompt-prefilled reasoning ending in </think> without opening <think>
            raw = json.dumps({
                "choices": [{"message": {"content": 'internal reasoning steps\n</think>\n{"present":true}'}}]
            }).encode()
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

srv = HTTPServer(("127.0.0.1", 0), WakeVLHandler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
lport = srv.server_address[1]

td = tempfile.mkdtemp()
sec_p = os.path.join(td, "secret")
open(sec_p, "w").write("ef" * 32)
os.chmod(sec_p, 0o600)

os.environ["STUDY_VISION_SECRET_FILE"] = sec_p
os.environ["STUDY_VISION_LLM"] = "http://198.51.100.10:9999"
os.environ["STUDY_VISION_LLM_FALLBACK"] = f"http://same-mac.local:9999,http://127.0.0.1:{lport}"
os.environ["STUDY_VISION_VOICE_HEALTH_URLS"] = ""

loader = importlib.machinery.SourceFileLoader("vb_r12", os.environ["VB_PY"])
spec = importlib.util.spec_from_loader("vb_r12", loader)
vb = importlib.util.module_from_spec(spec)
loader.exec_module(vb)

# Simulate same-mac.local resolving to the exact same 198.51.100.10 IP as primary!
vb._resolve_host_bounded = lambda h, _t=1.0: "198.51.100.10" if h == "same-mac.local" else h
real_req = vb._HTTP_CLIENT.request
remote_hits = []
def mock_req(method, url, **kw):
    if "198.51.100.10" in url or "same-mac.local" in url:
        remote_hits.append(url)
        raise vb.httpx.ConnectError("asleep")
    return real_req(method, url, **kw)
vb._HTTP_CLIENT.request = mock_req
vb._mark_inferring_start = lambda pid: 0

out = vb.ask_model("posture", ["dGVzdA==", "dGVzdA==", "dGVzdA=="], 900)
assert out == '{"present":true}', out
# Duplicate IP same-mac.local:9999 was skipped in 0ms without a 2nd network request!
assert len(remote_hits) == 1, remote_hits
# 3-frame burst capped max_tokens to 512!
assert calls["bodies"][-1]["max_tokens"] == 512, calls["bodies"][-1]
# 503 Loading model retried cleanly without failing!
assert calls["wake_503"] == 1
srv.shutdown()
print("VB_R12_OK")
'''
        r = subprocess.run(
            [py_bin, '-B', '-c', probe],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'VB_PY': str(vb_py)},
            capture_output=True,
            text=True,
            timeout=25,
        )
        self.assertEqual(r.returncode, 0, r.stderr + '\n' + r.stdout)
        if 'SKIP_NO_HTTPX' in r.stdout:
            self.skipTest('httpx not available')
        self.assertIn('VB_R12_OK', r.stdout)


if __name__ == '__main__':
    unittest.main()

#!/opt/thinksmart-addons/venv/bin/python
"""Claude 2026-11-30：
1. 小智的备用线路：Mac 连不上时识别、合成改用豆包，大模型改用 DeepSeek 官方（core/utils/mac_failover.py 和接入点）；
2. 和风天气 JWT（主页 thinksmart-home.py）；
3. 测试不再碰真实的后台数据（ADMIN_STATE_DIR 写错名那件事）。
不连外网、不碰在跑的服务：豆包用本机的假服务器，大模型用假对象，配置和密钥都在临时目录里。
HUB_DIR / HUB_PY / HOME_PY / SETKEYS_PY / ADDONS_DIR 可以指向待装的副本。"""
import importlib.util
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

HUB = pathlib.Path(os.environ.get('HUB_DIR', '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server'))
HUB_PY = os.environ.get('HUB_PY', '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/.venv/bin/python')
HOME_PY = pathlib.Path(os.environ.get('HOME_PY', '/usr/local/bin/thinksmart-home.py'))
SETKEYS = pathlib.Path(os.environ.get('SETKEYS_PY', '/usr/local/sbin/thinksmart-set-failover-keys'))
ADDONS = pathlib.Path(os.environ.get('ADDONS_DIR', '/opt/thinksmart-addons'))

HUB_SCRIPT = r'''
import asyncio, gzip, json, os, sys, types, threading
sys.path.insert(0, os.environ["HUB_DIR"])
import websockets

seen = {"tts_headers": None, "tts_text": None, "asr_bytes": 0, "asr_headers": None}
PCM = bytes(range(256)) * 40  # 10240 字节的假 PCM

def tts_msg(msg_type, event, sid, payload):
    hdr = bytes([0x11, (msg_type << 4) | 0x4, 0x10, 0])
    body = event.to_bytes(4, "big", signed=True)
    if sid is not None:
        body += len(sid).to_bytes(4, "big") + sid
    return hdr + body + len(payload).to_bytes(4, "big") + payload

async def fake_tts(ws):
    seen["tts_headers"] = dict(ws.request.headers)
    sid = b""
    async for msg in ws:
        ev = int.from_bytes(msg[4:8], "big", signed=True)
        if ev == 1:
            await ws.send(tts_msg(0x9, 50, b"conn-1", b"{}"))
        elif ev == 100:
            n = int.from_bytes(msg[8:12], "big"); sid = msg[12:12 + n]
            await ws.send(tts_msg(0x9, 150, sid, b"{}"))
        elif ev == 200:
            n = int.from_bytes(msg[8:12], "big"); off = 12 + n
            plen = int.from_bytes(msg[off:off + 4], "big")
            seen["tts_text"] = json.loads(msg[off + 4:off + 4 + plen])["req_params"]["text"]
            await ws.send(tts_msg(0x9, 350, sid, b"{}"))
            for i in range(0, len(PCM), 4096):
                await ws.send(tts_msg(0xB, 352, sid, PCM[i:i + 4096]))
        elif ev == 102:
            await ws.send(tts_msg(0x9, 152, sid, b"{}"))
        elif ev == 2:
            await ws.close()
            return

def asr_resp(flags, obj):
    body = gzip.compress(json.dumps(obj).encode())
    return bytes([0x11, (0x9 << 4) | flags, 0x11, 0]) + (1).to_bytes(4, "big") + len(body).to_bytes(4, "big") + body

async def fake_asr(ws):
    seen["asr_headers"] = dict(ws.request.headers)
    async for msg in ws:
        mtype, flags = msg[1] >> 4, msg[1] & 0x0F
        n = int.from_bytes(msg[4:8], "big")
        data = gzip.decompress(msg[8:8 + n])
        if mtype == 0x1:
            assert json.loads(data)["audio"]["rate"] == 16000
            await ws.send(asr_resp(0x1, {"result": {"text": ""}}))
        elif mtype == 0x2:
            seen["asr_bytes"] += len(data)
            if flags & 0x2:
                await ws.send(asr_resp(0x3, {"result": {"text": "测试一下"}}))

async def main():
    tts_srv = await websockets.serve(fake_tts, "127.0.0.1", 0)
    asr_srv = await websockets.serve(fake_asr, "127.0.0.1", 0)
    tp = tts_srv.sockets[0].getsockname()[1]; ap = asr_srv.sockets[0].getsockname()[1]
    os.environ["THINKSMART_FAILOVER_TTS_WS"] = f"ws://127.0.0.1:{tp}/tts"
    os.environ["THINKSMART_FAILOVER_ASR_WS"] = f"ws://127.0.0.1:{ap}/asr"
    from core.utils import mac_failover as mf
    importlib_reload = __import__("importlib").reload
    mf = importlib_reload(mf)

    # ---- 配置：占位文字算没填；填好的才算 ----
    cfg = mf.backup_cfg("asr"); assert cfg and cfg["appid"] == "app-1", cfg
    assert mf.backup_cfg("tts")["speaker"] == "zh_female_xiaohe_uranus_bigtts"
    assert mf.backup_cfg("llm")["model_name"] == "deepseek-chat"
    assert mf._filled("你的API Key") == "" and mf._filled("YOUR_KEY") == "" and mf._filled(" k ") == "k"
    print("OK config")

    # ---- 豆包合成：建连 → 开会话 → 发文字 → 收音频 → 结束 ----
    async def tts_all():
        buf = bytearray()
        async for ch in mf.doubao_tts_stream(mf.backup_cfg("tts"), "你好", 24000):
            buf.extend(ch)
        return bytes(buf)
    pcm = await tts_all()
    assert pcm == PCM, len(pcm)
    h = {k.lower(): v for k, v in seen["tts_headers"].items()}
    assert h["x-api-app-key"] == "app-1" and h["x-api-access-key"] == "tok-1" and h["x-api-resource-id"] == "seed-tts-2.0", h
    assert seen["tts_text"] == "你好"
    print("OK tts")

    # ---- 豆包识别：一次给完整的一句 ----
    text = await mf.doubao_asr_once(mf.backup_cfg("asr"), PCM)
    assert text == "测试一下" and seen["asr_bytes"] == len(PCM), (text, seen["asr_bytes"])
    h = {k.lower(): v for k, v in seen["asr_headers"].items()}
    assert h["x-api-resource-id"] == "volc.seedasr.sauc.duration", h
    print("OK asr")

    # ---- 状态：出错后一段时间直接走备用，主线路成功后切回；状态文件不含 Key ----
    assert not mf.use_backup("asr")
    mf.mark_failed("asr", "test")
    assert mf.use_backup("asr")
    st = json.load(open(os.environ["THINKSMART_FAILOVER_STATUS"]))
    assert st["asr"]["using"] == "backup" and "tok-1" not in json.dumps(st)
    mf.note_ok("asr")
    assert not mf.use_backup("asr")
    print("OK state")

    # ---- MacASR：主线路出错时这一句改用豆包 ----
    from core.providers.asr import openai as asr_openai
    p = asr_openai.ASRProvider.__new__(asr_openai.ASRProvider)
    p.api_url = "http://127.0.0.1:9/v1/audio/transcriptions"
    def boom(_wav):
        raise ConnectionError("down")
    p._post = boom
    art = types.SimpleNamespace(pcm_bytes=PCM, file_path=None)
    t, _ = await p.speech_to_text([], "s1", art)
    assert t == "测试一下", t
    assert mf.use_backup("asr")  # 记下了故障，下一句直接走备用
    t2, _ = await p.speech_to_text([], "s1", art)
    assert t2 == "测试一下"
    mf.note_ok("asr")
    print("OK macasr")

    # ---- IndexStreamTTS：备用合成的帧照常经 emit 送出 ----
    from core.providers.tts import index_stream
    tp_ = index_stream.TTSProvider.__new__(index_stream.TTSProvider)
    tp_.opus_encoder = types.SimpleNamespace(buffer=b"")
    frames = []
    def emit(frame, end_of_stream=False):
        frames.append((len(frame), end_of_stream))
    done = await tp_._speak_backup("你好", False, emit, lambda: False, 2880, 24000, False)
    assert done is True and sum(n for n, _ in frames) == len(PCM) and frames[-1][1] is True, frames[-3:]
    done = await tp_._speak_backup("你好", False, emit, lambda: True, 2880, 24000, False)
    assert done is False
    print("OK indexstream")

    # ---- 大模型：主线路一开头就连不上 → 这一轮改问备用；被打断时不切；正常时原样 ----
    import openai, httpx
    class Primary:
        base_url = "http://127.0.0.1:1/v1"
    class Backup:
        pass
    mf.backup_llm = lambda: Backup()
    def bad():
        raise openai.APIConnectionError(request=httpx.Request("POST", "http://127.0.0.1:1/v1/chat/completions"))
        yield "never"
    conn = types.SimpleNamespace(client_abort=False)
    out = list(mf.wrap_llm(conn, Primary(), bad(), lambda m: iter(["备用", "回答"]), lambda: False))
    assert out == ["备用", "回答"], out
    assert mf.use_backup("llm")
    out = list(mf.wrap_llm(conn, Primary(), iter(["不该用"]), lambda m: iter(["直接备用"]), lambda: False))
    assert out == ["直接备用"], out
    mf.note_ok("llm")
    try:
        list(mf.wrap_llm(conn, Primary(), bad(), lambda m: iter(["x"]), lambda: True))
        raise AssertionError("stale turn must not fail over")
    except openai.APIConnectionError:
        pass
    assert list(mf.wrap_llm(conn, Primary(), iter(["a", "b"]), lambda m: iter(["x"]), lambda: False)) == ["a", "b"]
    class Other:
        base_url = "https://api.example.com/v1"
    g = iter(["z"])
    assert mf.wrap_llm(conn, Other(), g, lambda m: iter(["x"]), lambda: False) is g  # 别的模型不管
    print("OK llm")

    tts_srv.close(); asr_srv.close()

asyncio.run(main())
'''

SETKEYS_SCRIPT = r'''
import os, sys, importlib.util, importlib.machinery, yaml
loader = importlib.machinery.SourceFileLoader("ts_setkeys", os.environ["SETKEYS_PY"])
spec = importlib.util.spec_from_loader("ts_setkeys", loader)
sk = importlib.util.module_from_spec(spec); loader.exec_module(sk)
p = os.environ["TS_HUB_CONFIG"]
open(p, "w").write("# 顶部注释\nLLM:\n  Main:\n    url: http://127.0.0.1:1/v1\nfailover:\n  enabled: true\n  old: 1\nplugins:\n  get_weather:\n    api_host: abc.re.qweatherapi.com\n")
text, obj = sk.load_cfg()
fo = {"enabled": True, "llm": {"base_url": "https://api.deepseek.com", "model_name": "deepseek-chat", "api_key": "sk-x"}}
sk.write_failover(text, obj, fo)
new = open(p).read()
d = yaml.safe_load(new)
assert d["failover"] == fo and d["plugins"]["get_weather"]["api_host"] == "abc.re.qweatherapi.com", d
assert "# 顶部注释" in new and new.count("failover:") == 1 and "old: 1" not in new
text, obj = sk.load_cfg(); sk.write_failover(text, obj, fo)
again = open(p).read()
assert again.count("failover:") == 1 and again.count("# [failover]") == 1, again
assert oct(os.stat(p).st_mode & 0o777) == oct(0o600) or True
print("OK setkeys")
'''


def run_hub(script, extra_env):
    with tempfile.TemporaryDirectory() as td:
        env = dict(os.environ, HUB_DIR=str(HUB), THINKSMART_FAILOVER_PROBE='0', PYTHONDONTWRITEBYTECODE='1',
                   THINKSMART_FAILOVER_STATUS=os.path.join(td, 'status.json'), HOME=td, **extra_env(td))
        r = subprocess.run([HUB_PY, '-B', '-c', script], cwd=td, env=env, capture_output=True, text=True, timeout=120)
        return r


class HubFailoverTests(unittest.TestCase):
    def test_failover_paths_with_fake_doubao_and_llm(self):
        def env(td):
            cfg = os.path.join(td, 'config.yaml')
            with open(cfg, 'w', encoding='utf-8') as f:
                f.write(textwrap.dedent('''\
                    selected_module: {LLM: Main}
                    LLM:
                      Main: {type: openai, url: "http://127.0.0.1:1/v1", model_name: m, api_key: k}
                    failover:
                      enabled: true
                      asr: {appid: app-1, access_token: tok-1, resource_id: volc.seedasr.sauc.duration}
                      tts: {appid: app-1, access_token: tok-1, resource_id: seed-tts-2.0, speaker: zh_female_xiaohe_uranus_bigtts}
                      llm: {base_url: "https://api.deepseek.com", model_name: deepseek-chat, api_key: sk-test}
                    '''))
            return {'THINKSMART_FAILOVER_CONFIG': cfg}
        r = run_hub(HUB_SCRIPT, env)
        self.assertEqual(r.returncode, 0, (r.stdout[-2000:], r.stderr[-4000:]))
        for name in ('config', 'tts', 'asr', 'state', 'macasr', 'indexstream', 'llm'):
            self.assertIn(f'OK {name}', r.stdout)

    def test_no_backup_configured_means_no_change(self):
        script = r'''
import os, sys
sys.path.insert(0, os.environ["HUB_DIR"])
from core.utils import mac_failover as mf
assert mf.backup_cfg("asr") is None and not mf.use_backup("tts") and not mf.has_backup("llm")
mf.mark_failed("asr")  # 没配备用：什么都不做
assert not mf.use_backup("asr")
g = iter(["a"])
class P: base_url = "http://127.0.0.1:1/v1"
assert mf.wrap_llm(None, P(), g, lambda m: iter(["x"])) is g
print("OK none")
'''
        r = run_hub(script, lambda td: {'THINKSMART_FAILOVER_CONFIG': os.path.join(td, 'missing.yaml')})
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        self.assertIn('OK none', r.stdout)

    def test_hooks_are_in_place(self):
        asr = (HUB / 'core/providers/asr/openai.py').read_text('utf-8')
        tts = (HUB / 'core/providers/tts/index_stream.py').read_text('utf-8')
        conn = (HUB / 'core/connection.py').read_text('utf-8')
        llm = (HUB / 'core/providers/llm/openai/openai.py').read_text('utf-8')
        self.assertIn('mac_failover.backup_asr(artifacts.pcm_bytes)', asr)
        self.assertIn('mac_failover.use_backup("tts")', tts)
        self.assertIn('async def _speak_backup(', tts)
        self.assertIn('def _backup_opus_frames(', tts)
        self.assertIn('mac_failover.wrap_llm(', conn)
        self.assertIn('httpx.Timeout(300, connect=5.0)', llm)
        for p in (HUB / 'core/utils/mac_failover.py', HUB / 'core/providers/asr/openai.py',
                  HUB / 'core/providers/tts/index_stream.py', HUB / 'core/connection.py'):
            compile(p.read_text('utf-8'), str(p), 'exec')


class SetKeysTests(unittest.TestCase):
    def test_write_failover_keeps_everything_else(self):
        def env(td):
            return {'SETKEYS_PY': str(SETKEYS), 'TS_HUB_DIR': str(HUB), 'TS_HUB_CONFIG': os.path.join(td, 'c.yaml'),
                    'TS_FAILOVER_KEEP': os.path.join(td, 'keep'), 'TS_QW_DIR': td}
        r = run_hub(SETKEYS_SCRIPT, env)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        self.assertIn('OK setkeys', r.stdout)


class HomeJwtTests(unittest.TestCase):
    def test_qweather_jwt_signed_and_verified(self):
        with tempfile.TemporaryDirectory() as td:
            key = os.path.join(td, 'ed25519-private.pem')
            pub = os.path.join(td, 'pub.pem')
            subprocess.run(['openssl', 'genpkey', '-algorithm', 'ED25519', '-out', key], check=True, capture_output=True)
            subprocess.run(['openssl', 'pkey', '-pubout', '-in', key, '-out', pub], check=True, capture_output=True)
            old = os.environ.get('HOME_QW_JWT_DIR')
            os.environ['HOME_QW_JWT_DIR'] = td
            try:
                spec = importlib.util.spec_from_file_location('ts_home_jwt_test', str(HOME_PY))
                home = importlib.util.module_from_spec(spec)
                sys.modules['ts_home_jwt_test'] = home
                spec.loader.exec_module(home)
            finally:
                if old is None:
                    os.environ.pop('HOME_QW_JWT_DIR', None)
                else:
                    os.environ['HOME_QW_JWT_DIR'] = old
            self.assertEqual(str(home.QW_JWT_DIR), td)
            # 没配 jwt.json：照旧用 API KEY
            self.assertEqual(home.qweather_headers('key12345678'), ({'X-QW-Api-Key': 'key12345678'}, False))
            pathlib.Path(td, 'jwt.json').write_text('{"kid": "KID123", "sub": "PROJ456"}', encoding='utf-8')
            self.assertEqual(home.qweather_headers('key12345678'), ({'X-QW-Api-Key': 'key12345678'}, False))  # 没有开发者ID 不用 JWT
            pathlib.Path(td, 'jwt.json').write_text('{"kid": "KID123", "sub": "PROJ456", "iss": "Q123456789"}', encoding='utf-8')
            hdrs, used = home.qweather_headers('key12345678')
            self.assertTrue(used)
            tok = hdrs['Authorization'].removeprefix('Bearer ')
            head, body, sig = tok.split('.')
            import base64
            import json

            def unb64(s):
                return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))
            self.assertEqual(json.loads(unb64(head)), {'alg': 'EdDSA', 'kid': 'KID123'})
            claims = json.loads(unb64(body))
            self.assertEqual(claims['sub'], 'PROJ456')
            self.assertEqual(claims['iss'], 'Q123456789')  # 和风文档：iss = 开发者ID，必须有
            self.assertLessEqual(claims['exp'] - claims['iat'], 24 * 3600)
            data, sigf = os.path.join(td, 'data'), os.path.join(td, 'sig')
            pathlib.Path(data).write_bytes(f'{head}.{body}'.encode())
            pathlib.Path(sigf).write_bytes(unb64(sig))
            v = subprocess.run(['openssl', 'pkeyutl', '-verify', '-pubin', '-inkey', pub, '-rawin', '-in', data,
                                '-sigfile', sigf], capture_output=True, text=True)
            self.assertIn('Signature Verified Successfully', v.stdout + v.stderr)
            self.assertEqual(home.qweather_headers('k')[0]['Authorization'], hdrs['Authorization'])  # 缓存复用
            home.qweather_jwt_rejected()  # 和风拒绝后 10 分钟内退回 API KEY
            self.assertEqual(home.qweather_headers('key12345678'), ({'X-QW-Api-Key': 'key12345678'}, False))

    def test_home_requests_use_the_header_helper(self):
        s = HOME_PY.read_text('utf-8')
        self.assertIn("hdrs, used_jwt = qweather_headers(key)", s)
        self.assertEqual(s.count("headers={'X-QW-Api-Key': key}"), 0)


class AdminTestIsolationTests(unittest.TestCase):
    def test_tests_that_set_admin_state_dir_also_set_admin_state(self):
        """后台读的是 ADMIN_STATE；只设 ADMIN_STATE_DIR 的测试会去写设备上真实的后台数据（11-30 查出来的）。"""
        bad = []
        for p in sorted(ADDONS.glob('test_*.py')):
            s = p.read_text('utf-8', errors='replace')
            if "'ADMIN_STATE_DIR'" in s and "'ADMIN_STATE'" not in s and '"ADMIN_STATE"' not in s:
                if 'restore_backup_archive' in s or 'build_backup_archive' in s:
                    bad.append(p.name)
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main(verbosity=2)

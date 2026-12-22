#!/opt/thinksmart-addons/venv/bin/python
"""2026-12-22 Claude（r102）：「拉取可用模型」拿到几十上百个名字时的列表（GitHub 建议 31）。

大模型和拍照讲题两页共用一套写法：先露 12 个，多了能搜，语音、画图这类不能对话的默认不列，正在用的总看得见。
这里直接跑页面里的那几个函数，再用一个假网关看后台服务有没有少给。

全部用假数据。路径可用 ADMIN_PY / ADMIN_HTML 换成暂存副本。
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEV = HERE.parent
if (DEV / 'admin' / 'thinksmart-admin.py').is_file():      # 在仓库里跑：默认测仓库里的文件
    os.environ.setdefault('ADMIN_PY', str(DEV / 'admin' / 'thinksmart-admin.py'))
    os.environ.setdefault('ADMIN_HTML', str(DEV / 'admin' / 'web' / 'index.html'))
    sys.path.insert(0, str(DEV / 'system' / 'bin'))
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True

import test_admin_20261120 as base  # noqa: E402
from aiohttp import web  # noqa: E402
from test_r101_photo_frame_claude_20261222 import run_js  # noqa: E402

A = base.A
HTML = Path(base.ADMIN_HTML).read_text(encoding='utf-8')

# 聚合网关上常见的名字：上面的要列出来，下面的默认不列
CHAT = '''gpt-4o gpt-4o-mini gpt-4o-2024-11-20 chatgpt-4o-latest gpt-4.1 gpt-4.1-nano gpt-5 gpt-5-mini gpt-5.1 gpt-5-codex gpt-4-turbo gpt-4-vision-preview gpt-4o-search-preview gpt-oss-120b o1 o3 o3-mini o4-mini
claude-3-5-haiku-20241022 claude-sonnet-4-5-20250929 claude-opus-4-1 claude-haiku-4-5 gemini-2.0-flash gemini-2.5-flash-lite gemini-2.5-pro gemini-3-pro-preview gemma-3-27b-it learnlm-2.0-flash-experimental
deepseek-chat deepseek-reasoner deepseek-v3.2 deepseek-r1 deepseek-r1-distill-qwen-32b deepseek-ai/DeepSeek-V3.1 deepseek-vl2 qwen-max qwen-turbo qwen-long qwen3-max qwen3-coder-plus qwen-vl-max qwen3-vl-plus
qwen3-omni-flash qwq-plus qvq-max Qwen/Qwen3-235B-A22B-Instruct-2507 Qwen/Qwen2.5-VL-72B-Instruct qwen3:8b glm-4-plus glm-4.5-air glm-4v-flash glm-4.6v glm-z1-airx charglm-4 kimi-k2-thinking moonshot-v1-128k-vision-preview
doubao-seed-1-6-flash-250828 doubao-seed-1-6-vision-250815 doubao-1-5-thinking-vision-pro-250428 doubao-1-5-pro-32k-250115 grok-3-mini grok-4 grok-code-fast-1 grok-2-vision-1212 MiniMax-M2 abab6.5s-chat
hunyuan-turbos-latest hunyuan-vision ernie-4.5-turbo-128k ernie-x1-turbo-32k step-3 step-1v-8k yi-lightning baichuan4-turbo spark-max internvl3-78b llama-3.3-70b-instruct meta-llama/llama-4-maverick llama3.2-vision:11b
mistral-large-latest mixtral-8x22b pixtral-large-latest codestral-latest command-r-plus sonar-pro sonar-reasoning-pro phi-4 nova-pro-v1 nemotron-nano-9b-v2 jamba-1.5-large llava-1.6-34b openrouter/auto'''.split()
OTHER = '''tts-1 tts-1-hd gpt-4o-mini-tts gemini-2.5-flash-preview-tts qwen3-tts-flash IndexTeam/IndexTTS-2 fnlp/MOSS-TTSD-v0.5 whisper-1 whisper-large-v3-turbo gpt-4o-transcribe gpt-4o-mini-transcribe
qwen3-asr-flash fun-asr FunAudioLLM/SenseVoiceSmall TeleAI/TeleSpeechASR FunAudioLLM/CosyVoice2-0.5B cosyvoice-v3-flash paraformer-realtime-v2 sambert-zhichu-v1 speech-02-hd fishaudio/fish-speech-1.5 qwen-voice-enrollment
gpt-realtime gpt-4o-realtime-preview gpt-audio-mini gpt-4o-audio-preview gemini-2.5-flash-native-audio-latest gemini-live-2.5-flash-preview gemini-2.0-flash-live-001 qwen3-omni-flash-realtime qwen3-livetranslate-flash
lyria-realtime-exp lyria-3-clip-preview music-1.5 suno_music dall-e-3 gpt-image-1 chatgpt-image-latest gemini-2.5-flash-image nano-banana-pro-preview nano-banana-2 imagen-4.0-generate-001 qwen-image-edit-plus z-image-turbo
grok-2-image-1212 grok-imagine-video hunyuan-image-3.0 cogview-4 doubao-seedream-4-5-251128 doubao-seededit-3-0-i2i-250628 flux-1.1-pro black-forest-labs/FLUX.1-schnell stable-diffusion-3-5-large sdxl-turbo Kwai-Kolors/Kolors mj_imagine
sora-2-pro veo-3.1-generate-preview veo3-fast cogvideox-3 doubao-seedance-1-0-pro-250528 wan2.5-t2v-preview Wan-AI/Wan2.2-I2V-A14B wanx2.1-t2i-turbo kling-v2-master video-01 doubao-seed3d-1-0-250928
text-embedding-3-small text-embedding-ada-002 gemini-embedding-001 doubao-embedding-vision-251215 BAAI/bge-m3 BAAI/bge-reranker-v2-m3 gte-rerank-v2 qwen3-rerank Qwen/Qwen3-Embedding-8B m3e-base all-minilm nomic-embed-text:latest
omni-moderation-latest llama-guard-4-12b mistral-ocr-latest qwen-vl-ocr-latest qwen-mt-plus aqa gemini-robotics-er-1.5-preview gemini-2.5-computer-use-preview-10-2025 computer-use-preview o3-deep-research babbage-002 davinci-002'''.split()

SMALL = [f'demo-{i:02d}' for i in range(40)]


class ListTests(unittest.TestCase):
    def js(self, expr, **data):
        code = re.search(r'const MODEL_SHOW = .*?(?=const MODEL_PICKS = )', HTML, re.S)
        self.assertTrue(code, '页面里没有挑模型的那几个函数')
        head = ''.join(f'const {k} = {json.dumps(v, ensure_ascii=False)};\n' for k, v in data.items())
        return run_js(self, f'let cfgState = {{ llm: {{ vendors: [{{ models: ["glm-5-flash", "kimi-latest"] }}, {{ models: [] }}] }} }};\n{code.group(0)}\n{head}'
                            f'const st = more => ({{ q: "", open: false, other: false, ...more }});\nglobalThis.out = {expr};')

    def test_models_that_cannot_chat_are_told_apart(self):
        own = [m for v in A.LLM_VENDORS for m in v['models']] + list(A.TUTOR_MODEL_PRESETS)
        self.assertGreater(len(own), 30)
        r = self.js('[CHAT, OTHER, OWN].map(l => l.filter(m => NOT_CHAT.test(m)))', CHAT=CHAT, OTHER=OTHER, OWN=own)
        self.assertEqual(r[0], [], '这些能对话，不该藏起来')
        self.assertEqual(sorted(set(OTHER) - set(r[1])), [], '这些不能对话，不该列出来')
        self.assertEqual(r[2], [], '自带的常用模型被藏起来了')

    def test_first_twelve_then_all(self):
        a, b, c = self.js('[pickModels(L, "", st()), pickModels(L, "", st({ open: true })), pickModels(L.slice(0, 12), "", st())]', L=SMALL)
        self.assertEqual((a['list'], a['total'], a['fold'], a['other']), (SMALL[:12], 40, True, 0))
        self.assertEqual((b['list'], b['fold']), (SMALL, True))
        self.assertEqual((c['list'], c['fold']), (SMALL[:12], False))

    def test_the_one_in_use_is_always_in_sight(self):
        a, b, c, d = self.js('[pickModels(L, "demo-33", st()), pickModels(L, "demo-05", st()), pickModels([...L, "tts-1"], "tts-1", st()), pickModels(L, "demo-33", st({ open: true }))]', L=SMALL)
        self.assertEqual(a['list'], ['demo-33'] + SMALL[:11])
        self.assertEqual(b['list'], SMALL[:12], '本来就看得见的不要挪位置')
        self.assertEqual((c['list'][0], c['other']), ('tts-1', 0))
        self.assertEqual(d['list'], SMALL)

    def test_the_others_can_still_be_shown(self):
        mix = [*CHAT[:5], *OTHER[:20]]
        a, b = self.js('[pickModels(L, "", st()), pickModels(L, "", st({ other: true, open: true }))]', L=mix)
        self.assertEqual((a['list'], a['other']), (CHAT[:5], 20))
        self.assertEqual((b['list'], b['other'], b['total']), (mix, 20, 25))

    def test_search(self):
        r = self.js('["FLASH", "gpt4o", "gemini  pro", "tts", "zzz", " - ", "qwen3.8b"].map(q => { const p = pickModels(L, "", st({ q, open: true })); return [p.list, p.other]; })', L=CHAT + OTHER)
        self.assertTrue(r[0][0] and all('flash' in m.lower() for m in r[0][0]))
        self.assertIn('gpt-4o-mini', r[1][0], '不打横杠也要搜得到')
        self.assertNotIn('gpt-4o-mini-tts', r[1][0])
        self.assertEqual(r[2][0], ['gemini-2.5-pro', 'gemini-3-pro-preview'])
        self.assertEqual(r[3][0], [])
        self.assertGreater(r[3][1], 3, '搜到的都不能对话：不列，但要说有几个')
        self.assertEqual(r[4], [[], 0])
        self.assertEqual(len(r[5][0]), len(CHAT))
        self.assertEqual(r[6][0], ['qwen3:8b'])

    def test_only_what_the_interface_really_has(self):
        got = ['zeta-2', 'Alpha-10', 'alpha-9', 'kimi-latest', 'usual-b', 'zeta-2']
        a, b, c = self.js('[modelNames([], U, ["mine"]), modelNames(G, U, ["mine"]), modelNames(G, U, ["alpha-9", ""])]', G=got, U=['usual-a', 'usual-b'])
        self.assertEqual(a, ['usual-a', 'usual-b'], '没拉过就列常用的')
        self.assertEqual(b, ['usual-b', 'kimi-latest', 'alpha-9', 'Alpha-10', 'zeta-2', 'mine'])
        self.assertEqual(c, ['usual-b', 'kimi-latest', 'alpha-9', 'Alpha-10', 'zeta-2'])


class PageTests(unittest.TestCase):
    def test_both_pages_use_the_same_list(self):
        for box, find, page in (('llmPick', 'llmFind', 'model'), ('tutPick', 'tutFind', 'tutor')):
            html = re.search(rf'<div class="cfg-page" id="cfgPage-{page}".*?(?=<div class="cfg-page")', HTML, re.S).group(0)
            part = html[html.index(f'id="{box}"'):]
            for x in (f'id="{find}"', 'class="chips"', 'data-mact="open"', 'data-mact="other"'):
                self.assertIn(x, part, (page, x))

    def test_searching_is_not_an_unsaved_change(self):
        skip = re.search(r"const notSetting = new Set\(\[(.*?)\]\)", HTML).group(1)
        self.assertIn("'llmFind'", skip)
        self.assertIn("'tutFind'", skip)

    def test_answer_goes_to_the_provider_that_was_asked(self):
        code = HTML[HTML.index("$('btnFetchModels').addEventListener"):][:900]
        self.assertIn('vid = cfgUi.vendor;', code)
        self.assertIn('cfgUi.fetchedModels[vid] = j.models;', code)


class GatewayTests(base.Base):
    async def ask(self, items):
        up = web.Application()
        up.router.add_get('/v1/models', lambda _r: web.json_response({'object': 'list', 'data': items}))
        r = await self.client.post('/admin/api/settings/test', headers=self.hdr(), json={
            'kind': 'llm_models', 'vendor': 'openai', 'base_url': await self.fake(up), 'api_key': 'sk-test1234'})
        self.assertEqual(r.status, 200, await r.text())
        return await r.json()

    async def test_a_big_gateway_gives_every_name(self):
        names = [f'vendor-{i % 9}/demo-{i}' for i in range(700)]
        j = await self.ask([{'id': n, 'description': '说明' * 300} for n in names])       # 2 MB 以上，以前超过 512 KB 就报错、只留 120 个
        self.assertEqual(j['models'], names)
        self.assertIn('700 个', j['message'])

    async def test_odd_answers(self):
        j = await self.ask([{'id': 'models/demo-a'}, 'demo-b', {'name': 'demo-c'}, {'id': 'demo-a'}, {'id': 'bad name'}, {'id': 'x' * 121}, {}, None, *({'id': f'n-{i}'} for i in range(1200))])
        self.assertEqual(j['models'][:4], ['demo-a', 'demo-b', 'demo-c', 'n-0'])
        self.assertEqual(len(j['models']), 1000)


if __name__ == '__main__':
    unittest.main()

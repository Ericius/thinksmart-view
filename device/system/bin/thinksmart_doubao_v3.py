"""Seed TTS 3.0. Shared by the voice gateway and the authenticated preview."""
from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import uuid
import wave

import aiohttp

ENGINE = 'DoubaoV3TTS'
MODEL = 'doubao-seed-tts-3.0'
ENDPOINT = 'https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{}/streaming'
VOICES = {
    'multi_female_tuanzi_v3_uranus_bigtts': '团子',
    'multi_male_m191_v3_uranus_bigtts': '云舟',
    'multi_female_wenrouxiaoya_v3_uranus_bigtts': '温柔小雅',
    'multi_male_taocheng_v3_uranus_bigtts': '小天',
    'multi_female_zhixingnv_v3_uranus_bigtts': '知性女声',
}
DEFAULT = next(iter(VOICES))
RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)
MAX_PCM = 8 * 1024 * 1024
MAX_LINE = 1024 * 1024


class SynthesisError(RuntimeError):
    """Only local, non-sensitive diagnostics may cross the settings boundary."""


def key_ready(key):
    return (isinstance(key, str) and bool(re.fullmatch(r'[!-~]{1,512}', key))
            and not re.search(r'\*{3}|your[-_]|^(?:null|none|xxx|changeme|local)$', key, re.I))


def settings(values):
    voice = values.get('voice', DEFAULT)
    if not isinstance(voice, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,127}', voice):
        raise ValueError('豆包音色 ID 限 1～128 位字母、数字、下划线或短横线，以字母或数字开头')
    result = {'voice': voice}
    for field, label in (('speed', '语速'), ('volume', '音量')):
        value = values.get(field, 1.0)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.5 <= value <= 2.0:
            raise ValueError('豆包' + label + '应在 0.5～2.0 倍之间')
        result[field] = round(float(value), 2)
    return result


def describe(config):
    try:
        params = settings(config)
    except ValueError:
        params = settings({})
    return dict(params, voices=VOICES, key_set=key_ready(config.get('api_key')))


async def _lines(chunks):
    tail = bytearray()
    received = 0
    async for chunk in chunks:
        received += len(chunk)
        if received > MAX_PCM * 2:
            raise SynthesisError('豆包响应过长，请缩短文本')
        parts = chunk.split(b'\n')
        for i, part in enumerate(parts):
            tail.extend(part)
            if len(tail) > MAX_LINE:
                raise SynthesisError('豆包单条事件过大')
            if i < len(parts) - 1:
                if tail.strip():
                    yield bytes(tail)
                tail.clear()
    if tail.strip():
        yield bytes(tail)


async def read_pcm(chunks):
    # Commit a phrase only on CLOSED. A truncated phrase must not play before
    # the existing failover path speaks it again.
    pcm = bytearray()
    ready = False
    async for line in _lines(chunks):
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            raise SynthesisError('豆包返回的事件格式异常') from None
        event = row.get('event') if isinstance(row, dict) else None
        if event == 'error':
            raise SynthesisError('豆包合成失败，请检查音色、项目权限与额度')
        if not ready and event == 'ready':
            ready = True
        elif ready and event == 'audio' and isinstance(row.get('audio'), str):
            try:
                pcm.extend(base64.b64decode(row['audio'], validate=True))
            except ValueError:
                raise SynthesisError('豆包音频解码失败') from None
            if len(pcm) > MAX_PCM:
                raise SynthesisError('豆包音频过长，请缩短文本')
        elif ready and event == 'alignment':
            continue
        elif ready and event == 'final':
            if row.get('is_final') is not True or row.get('reason') != 'TTS_STREAM_FINAL_REASON_CLOSED':
                raise SynthesisError('豆包合成未正常结束')
            if len(pcm) < 2 or len(pcm) % 2:
                raise SynthesisError('豆包返回的音频为空或不完整')
            return bytes(pcm)
        else:
            raise SynthesisError('豆包返回了异常的事件序列')
    raise SynthesisError('豆包音频传输中断')


def session():
    return aiohttp.ClientSession(trust_env=False, cookie_jar=aiohttp.DummyCookieJar(),
                                 auto_decompress=False, headers={'Accept-Encoding': 'identity'})


async def synthesize(config, text, rate=24000, timeout=15, client=None):
    opts = settings(config)
    key = config.get('api_key')
    if not key_ready(key):
        raise ValueError('请填写已开通豆包语音合成 3.0 的 API Key')
    if not isinstance(text, str) or not text.strip() or len(text) > 10000 or rate not in RATES:
        raise ValueError('豆包合成文本或采样率无效')
    url = ENDPOINT.format(opts.pop('voice'))
    body = {'text': text, 'model_id': MODEL, 'voice_settings': opts,
            'output_format': {'format': 'pcm', 'sample_rate': rate}}
    headers = {'X-Api-Key': key, 'X-Request-Id': str(uuid.uuid4())}
    deadline = aiohttp.ClientTimeout(total=min(timeout, 60), connect=4, sock_read=8)
    http = client if client is not None else session()
    try:
        async with http.post(url, json=body, headers=headers, timeout=deadline, allow_redirects=False) as resp:
            if resp.status != 200:
                detail = {
                    400: '请检查音色 ID 和合成参数', 401: '请检查 API Key',
                    403: '请确认项目已开通合成 3.0 和对应音色', 429: '请检查并发限制或剩余额度',
                }.get(resp.status, '请稍后再试')
                raise SynthesisError(f'豆包合成返回 HTTP {resp.status}，{detail}')
            return await read_pcm(resp.content.iter_chunked(16384))
    except asyncio.TimeoutError:
        raise SynthesisError('豆包合成超时') from None
    except (aiohttp.ClientError, OSError):
        raise SynthesisError('无法连接豆包合成服务，请检查网络') from None
    finally:
        if client is None:
            await http.close()


def wav(pcm, rate=24000):
    out = io.BytesIO()
    with wave.open(out, 'wb') as fp:
        fp.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
        fp.writeframes(pcm)
    return out.getvalue()

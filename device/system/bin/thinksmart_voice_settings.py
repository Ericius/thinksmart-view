"""Voice settings for the admin service. No imports from writable hub code."""
from __future__ import annotations

import base64
import time

import thinksmart_doubao_v3 as seed


def openai_view(cfg, clean, mask):
    key_set, hint = mask(cfg.get('api_key'))
    try:
        speed = round(max(.5, min(2., float(cfg.get('speed') if cfg.get('speed') is not None else 1.))), 2)
    except (TypeError, ValueError):
        speed = 1.
    fmt = clean(cfg.get('format')).lower()
    return {
        'api_url': clean(cfg.get('api_url')) or 'https://api.openai.com/v1/audio/speech',
        'model': clean(cfg.get('model')) or 'tts-1',
        'voice': clean(cfg.get('voice')) or 'alloy',
        'format': fmt if fmt in ('pcm', 'wav', 'mp3') else 'mp3',
        'speed': speed,
        'key_set': key_set,
        'key_hint': hint,
        'models': ['Qwen3-TTS-12Hz-1.7B-Base-bf16', 'tts-1', 'tts-1-hd', 'gpt-4o-mini-tts'],
        'voices': ['xiaohe', 'alloy', 'nova', 'shimmer', 'echo', 'onyx'],
    }


def _entry(entries, name):
    cfg = entries.get(name)
    return cfg if isinstance(cfg, dict) else {}


def seed_view(ttss, asr):
    return dict(seed.describe(_entry(ttss, seed.ENGINE)), can_reuse=seed.key_ready(asr.get('api_key')))


def resolve(ttss, asr_key, draft, required=True):
    if not isinstance(draft, dict):
        raise ValueError('豆包语音合成设置格式错误')
    stored = _entry(ttss, seed.ENGINE)
    cfg = seed.settings({**stored, **draft})
    key = draft.get('api_key', '')
    reuse, clear = draft.get('reuse_asr', False), draft.get('clear_api_key', False)
    if not isinstance(key, str) or not isinstance(reuse, bool) or not isinstance(clear, bool):
        raise ValueError('请检查豆包密钥设置')
    key = key.strip()
    if sum((bool(key), reuse, clear)) > 1:
        raise ValueError('豆包合成密钥只能选择一种操作')
    if reuse:
        if not seed.key_ready(asr_key):
            raise ValueError('请先保存豆包语音识别的新版 API Key，旧版 Access Token 不能复用')
        key = asr_key
    elif not key and not clear:
        key = stored.get('api_key', '')
    if (key or required) and not seed.key_ready(key):
        raise ValueError('请填写有效的合成 API Key，清除前请先切换到其他声音')
    return dict(cfg, type='doubao_v3', api_key=key)


def append_seed_ops(ops, ttss, asrs, tts_in, selected, error):
    active = selected == seed.ENGINE
    if 'doubao_v3' not in tts_in and not active:
        return
    # Resolve reuse against the final ASR state in the same locked transaction.
    # Only the server ever sees the saved key. Later ASR edits are independent.
    asr_key = _entry(asrs, 'DoubaoStreamASRV2').get('api_key')
    for op in ops:
        if op.get('path') == ['ASR', 'DoubaoStreamASRV2', 'api_key']:
            asr_key = op['value']
    draft = tts_in.get('doubao_v3', {})
    try:
        cfg = resolve(ttss, asr_key, draft, active)
    except ValueError as exc:
        raise error(str(exc)) from None
    previous = _entry(ttss, seed.ENGINE)
    if not previous and not cfg['api_key']:
        return
    for key, value in cfg.items():
        if value != previous.get(key):
            ops.append({'op': 'set', 'path': ['TTS', seed.ENGINE, key], 'value': value})


async def preview(merged, draft, text, start, error):
    asr_key = _entry(merged.get('ASR') or {}, 'DoubaoStreamASRV2').get('api_key')
    try:
        cfg = resolve(merged.get('TTS') or {}, asr_key, draft)
        pcm = await seed.synthesize(cfg, text)
    except ValueError as exc:
        raise error(str(exc)) from None
    except seed.SynthesisError as exc:
        raise error(str(exc), 502) from None
    ms = round((time.monotonic() - start) * 1000)
    duration = round(len(pcm) / 48000, 1)
    return dict(ms=ms, duration=duration, mime='audio/wav',
                audio_b64=base64.b64encode(seed.wav(pcm)).decode('ascii'),
                message=f'豆包 3.0 已合成 {duration} 秒音频，用时 {ms} 毫秒')

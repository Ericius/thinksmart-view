"""Resolve the shared speech module both in a checkout and on the device."""
import sys
from pathlib import Path

_lib = next((p / 'system/bin' for p in Path(__file__).resolve().parents if p.name == 'device'),
            Path('/usr/local/bin'))
if str(_lib) not in sys.path:
    sys.path.append(str(_lib))
import thinksmart_doubao_v3 as seed


def patch(merged, key, value):
    config = (merged.get('TTS') or {}).get(seed.ENGINE) or {}
    if config.get('type') != 'doubao_v3' or not seed.key_ready(config.get('api_key')):
        raise ValueError('请先在网页后台配置豆包语音合成 3.0')
    field = key.removeprefix('doubao_v3_')
    if field == 'voice' and value not in (*seed.VOICES, config.get('voice')):
        raise ValueError('请在网页后台填写自定义音色 ID')
    # The touchscreen has no credential or URL fields.
    return (('TTS', seed.ENGINE, field), seed.settings({field: value})[field], 'TTS')


async def preview(handler, merged, values):
    """Local-only, paid, short fixed sentence. No config writes or fallback."""
    import base64
    import time
    fields = {'doubao_v3_voice', 'doubao_v3_speed', 'doubao_v3_volume'}
    if not isinstance(values, dict) or set(values) != fields:
        raise ValueError('请检查试听参数')
    cfg = dict((merged.get('TTS') or {}).get(seed.ENGINE) or {})
    for key, value in values.items():
        path, checked, _ = patch(merged, key, value)
        cfg[path[-1]] = checked
    if getattr(handler, '_seed_preview_active', False) or time.monotonic() < getattr(handler, '_seed_preview_next', 0):
        return handler._error('请稍后再试听', 429)
    handler._seed_preview_active = True
    try:
        pcm = await seed.synthesize(cfg, '你好，这是豆包的声音。', timeout=10)
        if len(pcm) > 48000 * 12:
            return handler._error('试听音频过长', 502)
        return handler._json({'ok': True, 'audio': base64.b64encode(seed.wav(pcm)).decode('ascii')})
    except seed.SynthesisError as exc:
        return handler._error(str(exc), 502)
    finally:
        handler._seed_preview_active = False
        handler._seed_preview_next = time.monotonic() + 1

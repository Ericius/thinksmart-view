"""A preview is local, read-only and must never dispatch a speaker command."""
from aiohttp import web


async def preview_voice(request, client, values, hub):
    def result(status, **data):
        return web.json_response(data, status=status, headers={'Cache-Control': 'no-store'})

    if request.remote not in ('127.0.0.1', '::1') or request.headers.get('Origin') != 'http://' + request.host:
        return result(403, ok=False, error='仅限本机设置页试听')
    allowed = {'doubao_v3_voice', 'doubao_v3_speed', 'doubao_v3_volume'}
    if not isinstance(values, dict) or set(values) != allowed:
        return result(400, ok=False, error='请检查试听参数')

    def busy():
        return (client.state != 'idle' or client.ring or getattr(client, '_verifying_wake', 0)
                or getattr(getattr(client, '_muse_reader', None), 'active', False)
                or getattr(client, '_internal_say_playing', False)
                or client._intercom_active() or client._muse_call_active())

    if busy():
        return result(409, ok=False, error='请在设备空闲时试听')
    status, data = await hub({'preview': values}, timeout=12.0)
    if status != 200 or not (data or {}).get('audio'):
        return result(status or 502, ok=False, error=(data or {}).get('error') or '语音网关未响应')
    if busy():
        return result(409, ok=False, error='已取消试听')
    return result(200, ok=True, audio=data['audio'])

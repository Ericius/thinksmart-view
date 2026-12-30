"""Shared screen layout and authenticated Home Assistant admin proxy for ThinkSmart View.

The existing proxy is adapted in part from ThinkSmart HomeView
(https://github.com/eskimokk/thinksmart-homeview, MIT License, Copyright (c) 2026 ThinkSmart HomeView Contributors).
"""
from __future__ import annotations

import asyncio
import json
import threading
from functools import partial
from pathlib import Path
from typing import Any

# Only the home service persists HA settings. Serialize its two writer paths, but never
# hold this lock while contacting HA or waiting for the browser.
config_lock = threading.RLock()


class LayoutChanged(ValueError):
    def __init__(self):
        super().__init__('本屏配置已更改，请重新读取后再操作。')


def with_favorites(cfg: dict, pins, *, strict: bool = False) -> dict:
    """Missing means legacy screen-only pins. [] follows the first page in display order."""
    if pins is None and not strict:
        return cfg
    if not isinstance(pins, list) or len(pins) > 6:
        if strict:
            raise ValueError('常用设备最多选择 6 张卡片。')
        return cfg
    selected = set(cfg['entities'])
    keep = []
    for eid in pins:
        if isinstance(eid, str) and eid in selected and not eid.startswith('scene.') and eid not in keep:
            keep.append(eid)
        elif strict:
            raise ValueError('常用设备必须来自本屏已选的设备，且不能重复。')
    return {**cfg, 'favorites': keep}


def register_favorites(app, enabled, save, body_of, io_runner):
    """The local screen can save pins only. It cannot edit any HA connection settings."""
    from aiohttp import web

    async def favorites(request):
        if (request.remote not in ('127.0.0.1', '::1', '::ffff:127.0.0.1')
                or request.headers.get('X-TS-HA-View') != '1'
                or request.host not in ('localhost:8095', '127.0.0.1:8095')
                or request.headers.get('Origin') != 'http://' + request.host
                or not enabled()):
            raise web.HTTPForbidden()
        data = await body_of(request, 4096)
        if not isinstance(data, dict) or set(data) != {'favorites', 'revision'} or not data.get('revision'):
            raise web.HTTPBadRequest()
        try:
            rev = await io_runner(lambda: save(data))
            return web.json_response({'ok': True, 'revision': rev}, headers={'Cache-Control': 'no-store'})
        except LayoutChanged as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=409)
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        except OSError:
            return web.json_response({'ok': False, 'error': '常用设备保存失败，请重试。'}, status=500)

    app.router.add_post('/api/home/ha/favorites', favorites)


def register_admin_routes(app: Any, admin, *, home_api: str, no_store: dict, json_body_fn, api_error_cls) -> None:
    """Attach Admin UI asset & proxy endpoints for Home Assistant onto thinksmart-admin."""
    import aiohttp
    from aiohttp import web

    async def ha_admin_js(_request):
        for cand in (
            Path('/usr/local/share/thinksmart-admin/ha_admin.js'),
            Path(__file__).resolve().parents[2] / 'admin/web/ha_admin.js',
        ):
            if not cand.is_symlink() and cand.is_file():
                model = (cand.parents[2] / 'home/web/ha_model.js' if cand.parent.name == 'web'
                         else cand.parents[1] / 'thinksmart-home/ha_model.js')
                files = [model, cand.with_name('ha_picker.js'), cand.with_name('ha_controls.js'),
                         cand.with_name('ha_live.js'), cand.with_name('ha_console.js'),
                         cand.with_name('ha_layout.js'), cand.with_name('ha_sort.js'), cand]
                if any(f.is_symlink() or not f.is_file() for f in files):
                    raise web.HTTPNotFound()
                # Same authenticated, allowlisted endpoint for the LAN and remote admin.
                return web.Response(body=b'\n'.join(f.read_bytes() for f in files), headers={
                    'Cache-Control': 'no-cache',
                    'Content-Type': 'application/javascript; charset=utf-8',
                    'X-Content-Type-Options': 'nosniff',
                })
        raise web.HTTPNotFound()

    async def _proxy(request, target_path: str, max_bytes: int = 16384):
        body = await json_body_fn(request, max_bytes) if request.method == 'POST' else None
        try:
            async with admin.sess.request(
                request.method,
                f'{home_api}{target_path}',
                headers={'X-TS-Internal': '1'},
                json=body,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=25, sock_connect=2),
            ) as resp:
                raw = await resp.text()
                try:
                    data = json.loads(raw) if raw else {}
                except ValueError:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                if resp.status != 200 or not data.get('ok'):
                    st = resp.status if resp.status in (400, 403, 404, 409, 500, 502, 503, 504) else (400 if data.get('text') else 502)
                    raise api_error_cls(data.get('error') or data.get('text') or 'Home Assistant 操作失败', st)
                return web.json_response(data, headers=no_store)
        except api_error_cls:
            raise
        except asyncio.TimeoutError:
            raise api_error_cls('Home Assistant 服务响应超时，请稍后重试', 504) from None
        except (aiohttp.ClientError, ValueError, AttributeError):
            raise api_error_cls('主页服务暂时不可用，请稍后重试', 502) from None

    async def read_settings(req):
        suffix = ''
        if 'watch' in req.query:
            cursor = req.query['watch']
            if not 1 <= len(cursor) <= 24 or not cursor.isascii() or not cursor.isdecimal():
                raise web.HTTPBadRequest()
            suffix = '?watch=' + cursor
        elif req.query.get('refresh') in ('1', 'sync'):
            suffix = '?refresh=' + req.query['refresh']
        return await _proxy(req, '/api/home/ha/settings' + suffix)

    app.router.add_get('/admin/ha_admin.js', ha_admin_js)
    app.router.add_get('/admin/api/ha', read_settings)
    for suffix, limit in (('', 131072), ('/discover', 8192), ('/call', 4096), ('/voice', 4096)):
        target = '/api/home/ha' + (suffix or '/settings')
        app.router.add_post('/admin/api/ha' + suffix, partial(_proxy, target_path=target, max_bytes=limit))

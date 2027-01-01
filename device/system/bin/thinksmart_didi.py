"""Settings in the authenticated admin service, short-lived selections in the home service."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
import secrets
import stat
import tempfile
import time
import unicodedata

from aiohttp import web

import thinksmart_plugins as registry

NO_STORE = {'Cache-Control': 'no-store, private', 'Referrer-Policy': 'no-referrer'}
MAX_PLACES = 12


class BadInput(Exception):
    pass


def _string(value, limit, *, empty=False):
    if not isinstance(value, str):
        raise BadInput('请检查填写的内容')
    s = value.strip()
    if (not s and not empty) or len(s) > limit or any(unicodedata.category(c).startswith('C') for c in s):
        raise BadInput('请检查城市、地址和名称的长度及格式')
    return s


def _profile(data):
    city = _string(data.get('city', ''), 32, empty=True)
    key = _string(data.get('key', ''), 512, empty=True)
    if key and (not key.isascii() or len(key) < 8 or any(c.isspace() for c in key) or '://' in key):
        raise BadInput('请填写滴滴 MCP Key，不要粘贴整条网址')
    places = data.get('places', [])
    if not isinstance(places, list) or len(places) > MAX_PLACES:
        raise BadInput('最多保存 12 个常用地点')
    clean, seen = [], set()
    for place in places:
        if not isinstance(place, dict):
            raise BadInput('请检查常用地点')
        label = _string(place.get('label'), 14)
        if label.casefold() in seen:
            raise BadInput('常用地点的简称不能相同')
        seen.add(label.casefold())
        clean.append(dict(label=label, city=_string(place.get('city') or city, 32),
                          address=_string(place.get('address'), 72)))
    return dict(key=key, city=city, places=clean)


def _read(path):
    try:
        st = path.lstat()
    except FileNotFoundError:
        return _profile({}), ''
    if not stat.S_ISREG(st.st_mode) or st.st_size > 32768 or st.st_mode & 0o077:
        raise BadInput('滴滴配置文件权限或大小异常')
    try:
        data = json.loads(path.read_bytes())
        if not isinstance(data, dict):
            raise ValueError
        return _profile(data), _string(data.get('rev'), 64)
    except (ValueError, RecursionError):
        raise BadInput('无法读取滴滴配置') from None


def settings(folder: Path, body=None):
    path = folder / 'didi.json'
    cfg, rev = _read(path)
    if body is not None:
        if body.get('rev') != rev:
            raise BadInput('配置已更新，请重新打开设置')
        if body.get('action') == 'clear':
            path.unlink(missing_ok=True)
            return settings(folder)
        if body.get('action') != 'save':
            raise BadInput('不支持的设置操作')
        cfg = _profile(dict(body, key=body.get('key') or cfg['key']))
        if not cfg['city'] or not cfg['key']:
            raise BadInput('请填写常用城市和滴滴 MCP Key')
        rev = secrets.token_hex(12)
        fd, tmp = tempfile.mkstemp(prefix='.didi-', dir=folder)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as out:
                json.dump(dict(cfg, rev=rev), out, ensure_ascii=False)
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp, path)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return dict(configured=bool(cfg['key']), city=cfg['city'], places=cfg['places'], rev=rev)


def register_admin(app, folder, json_body, api_error):
    async def config(request):
        body = await json_body(request) if request.method == 'POST' else None
        try:
            # Admin's authenticated, CSRF-checked endpoint owns all writes.
            return web.json_response(dict(ok=True, **settings(folder, body)), headers=NO_STORE)
        except BadInput as exc:
            raise api_error(str(exc), 400) from None
        except OSError:
            raise api_error('无法访问设备上的滴滴设置', 500) from None

    app.router.add_get('/admin/api/didi', config)
    app.router.add_post('/admin/api/didi', config)


def _enabled():
    return registry.effective_flags().get('didi') is True


def _revision():
    try:
        st = registry.plugins_file_path().stat()
        return st.st_ino, st.st_mtime_ns
    except OSError:
        return None


def _token():
    return secrets.token_urlsafe(15)


class Panel:
    """One physical screen. Reopening it invalidates every earlier selection."""
    def __init__(self, path):
        self.path = path
        self.lock = asyncio.Lock()
        self.timer = None
        self.clear()

    def clear(self):
        if self.timer:
            self.timer.cancel()
        self.timer = None
        self.session = ''
        self.rev = None
        self.points = {}
        self.quote = None
        self.expires = 0

    def current(self, session, rev):
        if (session != self.session or not session or time.monotonic() >= self.expires
                or self.rev != (rev, _revision()) or not _enabled()):
            raise BadInput('页面已过期，请重新打开滴滴打车')

    def begin(self, cfg, rev):
        self.clear()
        self.session = _token()
        self.rev = rev, _revision()
        self.expires = time.monotonic() + 300
        self.timer = asyncio.get_running_loop().call_later(300, self.clear)
        return dict(session=self.session, configured=bool(cfg['key']), city=cfg['city'], places=cfg['places'])

    async def action(self, data):
        from thinksmart_didi_mcp import SEARCH, ESTIMATE, LINK, call, fares, locations, ride_link, route_args
        op = data.get('action')
        cfg, rev = _read(self.path)
        if op == 'open':
            return self.begin(cfg, rev)
        session = data.get('session')
        self.current(session, rev)
        if op == 'close':
            self.clear()
            return {}
        if not cfg['key']:
            raise BadInput('请先在网页后台配置滴滴 MCP Key')
        if self.lock.locked():
            raise BadInput('正在查询，请稍后再试')

        async def invoke(name, args):
            async with self.lock:
                resp = await call(cfg['key'], name, args)
            # A disable, a new page or a credential change also revokes in-flight results.
            self.current(session, _read(self.path)[1])
            return resp

        if op == 'search':
            args = dict(city=_string(data.get('city'), 32), keywords=_string(data.get('query'), 72),
                        show_fields='sub_poi_list')
            choices = locations(await invoke(SEARCH, args))
            results = []
            for pt in choices:
                token = _token()
                self.points[token] = pt
                results.append(dict(id=token, name=pt['name'], address=pt['address'], city=pt['city']))
            while len(self.points) > 160:
                self.points.pop(next(iter(self.points)))
            return dict(points=results)

        if op == 'estimate':
            self.quote = None
            a, b = (_string(data.get(k), 48) for k in ('start', 'end'))
            if a not in self.points or b not in self.points:
                raise BadInput('请重新搜索并选择上车点和目的地')
            pair = (self.points[a], self.points[b])
            rows = fares(await invoke(ESTIMATE, route_args(*pair, estimate=True)))
            ticket = _token()
            self.quote = ticket, pair, rows, time.monotonic()+120
            return dict(quote=ticket, fares=[dict(name=x['name'], price=x['price']) for x in rows])

        if op == 'link':
            if not self.quote or self.quote[0] != data.get('quote') or time.monotonic() >= self.quote[3]:
                raise BadInput('估价已过期，请重新估价')
            _, pair, rows, _ = self.quote
            args = route_args(*pair, estimate=False)
            which = data.get('products', [])
            if (not isinstance(which, list) or len(which) > len(rows)
                    or any(type(i) is not int or not 0 <= i < len(rows) for i in which)
                    or len(set(which)) != len(which)):
                raise BadInput('请重新选择车型')
            if which:
                args['product_category'] = ','.join(rows[i]['category'] for i in which)
            return dict(link=ride_link(await invoke(LINK, args)))
        raise BadInput('不支持的操作')


def register_home(app, folder, static_file, body_of):
    panel = Panel(folder / 'didi.json')

    async def request_ride(request):
        try:
            local = urlsplit('http://' + request.host).hostname in ('127.0.0.1', '::1', 'localhost')
        except ValueError:
            local = False
        if (not local or request.remote not in ('127.0.0.1', '::1', '::ffff:127.0.0.1')
                or request.headers.get('Origin') != 'http://' + request.host
                or request.content_type != 'application/json' or request.headers.get('X-TS-Didi') != '1'):
            raise web.HTTPForbidden()
        if not _enabled():
            panel.clear()
            return web.json_response(dict(ok=False, error='滴滴打车已关闭'), status=403, headers=NO_STORE)
        from thinksmart_didi_mcp import RideError
        try:
            data = await body_of(request, 4096)
            result = await panel.action(data)
            if not _enabled():
                panel.clear()
                raise BadInput('滴滴打车已关闭')
            return web.json_response(dict(ok=True, **result), headers=NO_STORE)
        except (BadInput, RideError) as exc:
            return web.json_response(dict(ok=False, error=str(exc)), status=400, headers=NO_STORE)
        except OSError:
            return web.json_response(dict(ok=False, error='请在后台检查滴滴配置'), status=503, headers=NO_STORE)

    async def stop(_app):
        panel.clear()

    app.on_cleanup.append(stop)
    app.router.add_post('/api/home/didi', request_ride)
    policy = ("default-src 'none'; script-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; "
              "img-src 'self' data:; frame-ancestors 'self' http://127.0.0.1:8090 http://localhost:8090; "
              "form-action 'none'; base-uri 'none'")
    for ext, mime in (('html', 'text/html'), ('js', 'application/javascript'), ('css', 'text/css')):
        name = 'didi.' + ext
        handler = static_file(name, mime, dict(NO_STORE, **{'Content-Security-Policy': policy}))

        async def asset(request, serve=handler):
            if not _enabled():
                raise web.HTTPNotFound()
            return await serve(request)

        app.router.add_get('/didi' if ext == 'html' else '/' + name, asset)

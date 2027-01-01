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


def _profile(data, *, legacy=False):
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
        alias = ''.join(unicodedata.normalize('NFKC', label).split()).casefold()
        if not legacy and (not alias or '|' in alias):
            raise BadInput('简称不能包含分隔符')
        if not legacy and alias in seen:
            raise BadInput('常用地点的简称不能相同')
        seen.add(alias)
        clean.append(dict(label=label, city=_string(place.get('city') or city, 32),
                          address=_string(place.get('address'), 72)))
    return dict(key=key, city=city, places=clean)


def _read(path, *, legacy=False):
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
        return _profile(data, legacy=legacy), _string(data.get('rev'), 64)
    except (ValueError, RecursionError):
        raise BadInput('无法读取滴滴配置') from None


def settings(folder: Path, body=None):
    path = folder / 'didi.json'
    # Old aliases that now conflict must still be editable and removable by the owner.
    cfg, rev = _read(path, legacy=True)
    if body is not None:
        if not isinstance(body, dict) or body.get('rev') != rev:
            raise BadInput('配置已更新，请重新打开设置')
        if body.get('action') == 'clear':
            path.unlink(missing_ok=True)
            return settings(folder)
        if body.get('action') != 'save':
            raise BadInput('不支持的设置操作')
        cfg = _profile(dict(body, key=body.get('key') or cfg['key'],
                            places=body.get('places', cfg['places'])))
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


class Expired(BadInput):
    """The screen must remove any cached QR and selections."""


class Panel:
    """One display. Voice only provides editable text, never a selected point or a quote."""

    def __init__(self, path):
        self.path = path
        self.timer = self.pending = None
        self.clear()

    def invalidate(self):
        self.quote = self.review = self.code = None
        self.deadline = 0

    def cancel(self):
        task, self.pending = self.pending, None
        if task is not None and not task.done():
            task.cancel()

    def clear(self):
        if self.timer:
            self.timer.cancel()
        self.cancel()
        self.timer = None
        self.session = ''
        self.rev = None
        self.points = {}
        self.places = {}
        self.seq = 0
        self.expires = 0
        self.invalidate()

    def current(self, session, rev):
        if not session or self.session != session:
            raise Expired('页面已过期，请重新打开滴滴打车')
        if time.monotonic() >= self.expires or self.rev != (rev, _revision()) or not _enabled():
            self.clear()
            raise Expired('设置已更新或页面已过期，请重新打开滴滴打车')

    def begin(self, cfg, rev):
        self.clear()
        if not _enabled():
            raise Expired('滴滴打车已关闭')
        self.session = _token()
        self.rev = rev, _revision()
        self.expires = time.monotonic() + 300
        self.timer = asyncio.get_running_loop().call_later(300, self.clear)
        self.places = {_token(): p for p in cfg['places']}
        # A voice draft only needs labels. Resolve the stored street address on explicit search.
        places = [dict(id=k, label=p['label'], city=p['city']) for k, p in self.places.items()]
        return dict(session=self.session, configured=bool(cfg['key']), city=cfg['city'], places=places)

    def ttl(self, token):
        ms = int((self.deadline - time.monotonic()) * 1000)
        if not self.quote or self.quote['id'] != token or ms <= 0:
            raise BadInput('估价已过期，请重新估价')
        return ms

    async def action(self, data):
        from thinksmart_didi_mcp import SEARCH, ESTIMATE, LINK, call, fares, locations, ride_link, route_args
        if not isinstance(data, dict):
            raise BadInput('请重新打开滴滴打车')
        op, session = data.get('action'), data.get('session')
        if op == 'close' and session and session == self.session:
            self.clear()
            return {}
        cfg, rev = _read(self.path)
        if op == 'open':
            return self.begin(cfg, rev)
        self.current(session, rev)
        if not cfg['key']:
            raise BadInput('请先在网页后台配置滴滴 MCP Key')
        if op == 'status':
            if not self.code or self.code != data.get('code'):
                raise BadInput('打车码已失效')
            return dict(ttl=self.ttl(data.get('quote')))
        if op not in ('search', 'estimate', 'review', 'link', 'reset', 'back'):
            raise BadInput('不支持的操作')
        seq = data.get('seq')
        if type(seq) is not int or not self.seq < seq <= 2**31-1:
            raise BadInput('操作已过期，请重新选择')
        if op in ('reset', 'back'):
            self.seq = seq
            self.cancel()
            self.review = self.code = None
            if op == 'reset':
                self.invalidate()
            return {}
        if self.pending is not None:
            raise BadInput('正在查询，请稍后再试')
        self.seq = seq

        async def invoke(name, args):
            # Only one outstanding request per display. A new session never waits for a closed one.
            task = self.pending = asyncio.create_task(call(cfg['key'], name, args))
            try:
                resp = await task
            except asyncio.CancelledError:
                if self.pending is not task:
                    raise BadInput('本次查询已结束') from None
                raise
            finally:
                if self.pending is task:
                    self.pending = None
            self.current(session, _read(self.path)[1])
            if seq != self.seq:
                raise BadInput('行程已更改，请重新查询')
            return resp

        if op == 'search':
            self.invalidate()
            if 'place' in data:
                place = self.places.get(_string(data['place'], 48))
                if not place or 'city' in data or 'query' in data:
                    raise BadInput('请重新选择常用地点')
                city, query = place['city'], place['address']
            else:
                city, query = _string(data.get('city'), 32), _string(data.get('query'), 72)
            # Pin only the opposite stop, even when re-searching many pages of results.
            keep = _string(data.get('keep', ''), 48, empty=True)
            if keep and keep not in self.points:
                raise BadInput('请重新选择另一处地点')
            args = dict(city=city, keywords=query, show_fields='sub_poi_list')
            choices = locations(await invoke(SEARCH, args))
            self.points = {keep: self.points[keep]} if keep else {}
            results = []
            for pt in choices:
                token = _token()
                self.points[token] = pt
                results.append(dict(id=token, name=pt['name'], address=pt['address'], city=pt['city']))
            return dict(points=results)

        if op == 'estimate':
            self.invalidate()
            a, b = (_string(data.get(k), 48) for k in ('start', 'end'))
            if a not in self.points or b not in self.points:
                raise BadInput('请重新搜索并选择上车点和目的地')
            pair = (self.points[a], self.points[b])
            rows = fares(await invoke(ESTIMATE, route_args(*pair, estimate=True)))
            if not rows:
                raise BadInput('暂时没有可核对的车型报价，请重新估价')
            ticket = _token()
            self.deadline = min(time.monotonic()+120, self.expires)
            self.quote = dict(id=ticket, pair=pair, rows=rows, start=a, end=b)
            return dict(quote=ticket, ttl=self.ttl(ticket),
                        fares=[dict(name=x['name'], price=x['price']) for x in rows])

        ticket = data.get('quote')
        ttl = self.ttl(ticket)
        if op == 'review':
            self.review = self.code = None
            rows = self.quote['rows']
            which = data.get('products')
            if (data.get('start') != self.quote['start'] or data.get('end') != self.quote['end']):
                raise BadInput('行程已变化，请重新估价')
            if (not isinstance(which, list) or not which or len(which) > len(rows)
                    or any(type(i) is not int or not 0 <= i < len(rows) for i in which)
                    or len(set(which)) != len(which)):
                raise BadInput('请至少选择一种有效车型')
            selected = [rows[i] for i in which]
            self.review = dict(id=_token(), categories=','.join(r['category'] for r in selected))
            return dict(review=self.review['id'], ttl=ttl,
                        stops=[{k: pt[k] for k in ('name', 'city', 'address')} for pt in self.quote['pair']],
                        fares=[dict(name=r['name'], price=r['price']) for r in selected])
        if (not self.review or data.get('review') != self.review['id']
                or set(data) != {'session', 'seq', 'action', 'quote', 'review'}):
            raise BadInput('请重新核对行程和车型')
        # Consume once before I/O. The client cannot substitute coordinates or a different product.
        args = route_args(*self.quote['pair'], estimate=False)
        args['product_category'] = self.review['categories']
        self.review = None
        link = ride_link(await invoke(LINK, args))
        ttl = self.ttl(ticket)
        self.code = _token()
        return dict(link=link, code=self.code, ttl=ttl)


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
        except Expired as exc:
            return web.json_response(dict(ok=False, error=str(exc), expired=True), status=409, headers=NO_STORE)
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

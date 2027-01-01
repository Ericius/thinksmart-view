"""ThinkSmart-owned Muse screensaver. The SDK socket can only propose a draft.

All writes go through the same client process. The private state is intentionally
outside both the user configuration export and the Muse-accessible inbox.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import threading
import time
import unicodedata

import thinksmart_muse_rooms as rooms

STATE = Path('/home/ubuntu/.local/state/thinksmart-saver/design.json')
EPOCH = Path('/var/lib/thinksmart-muse-saver.epoch')
TTL = 86400
_CHOICES = {
    'scene': ('stars', 'ridge', 'sea', 'orbit'),
    'palette': ('midnight', 'jade', 'ember', 'iris', 'slate'),
    'layout': ('center', 'left', 'right'),
    'size': ('large', 'medium', 'small'),
    'face': ('light', 'bold', 'mono'),
    'spacing': ('regular', 'airy', 'tight'),
}
_KEYS = set(_CHOICES) | {'version', 'motion', 'details', 'note'}
_LOCK = threading.Lock()


class Rejected(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _id():
    return secrets.token_hex(16)


def validate(raw):
    if not isinstance(raw, dict) or raw.keys() - _KEYS or type(raw.get('version')) is not int or raw['version'] != 1:
        raise Rejected('请只提交第 1 版 Muse 屏保设计字段')
    out = {'version': 1}
    for key, allowed in _CHOICES.items():
        v = raw.get(key, allowed[0])
        if not isinstance(v, str) or v not in allowed:
            raise Rejected('不支持的设计选项：' + key)
        out[key] = v
    out['motion'] = raw.get('motion', False)
    if type(out['motion']) is not bool:
        raise Rejected('动效开关必须是布尔值')
    note = raw.get('note', '')
    if not isinstance(note, str) or len(note) > 32:
        raise Rejected('短句最多 32 个字')
    note = unicodedata.normalize('NFKC', note)
    if (len(note) > 32 or not note.isprintable() or
            re.search(r'[<>/\\{}\[\]`$;@=]|[.:]//|[a-z0-9]\.[a-z]{2}|(?:data|javascript|file|https?):', note, re.I)):
        raise Rejected('请使用普通短句，不含链接、路径、代码或控制字符')
    out['note'] = note.strip()
    details = raw.get('details', 'date,weather' + (',note' if out['note'] else ''))
    if not isinstance(details, str) or len(details) > 24:
        raise Rejected('请用逗号分隔日期、天气和短句')
    fields = [x.strip() for x in details.split(',')] if details else []
    if len(fields) != len(set(fields)) or set(fields) - {'date', 'weather', 'note'}:
        raise Rejected('仅可排列 date、weather、note，不能重复')
    if ('note' in fields) != bool(out['note']):
        raise Rejected('只在显示 note 时提供公开短句')
    out['details'] = ','.join(fields)
    return out


def _binding():
    route = rooms.load()
    if route.problem or not route.owner:
        return ''
    try:
        st = EPOCH.lstat()
    except FileNotFoundError:
        return route.owner + ':0'
    if not stat.S_ISREG(st.st_mode) or st.st_uid != 0 or st.st_size != 32 or st.st_mode & 0o022:
        return ''
    token = EPOCH.read_text('ascii')
    return route.owner + ':' + token if re.fullmatch('[0-9a-f]{32}', token) else ''


def _empty(owner):
    return dict(owner=owner, rev=hashlib.sha256(('initial/'+owner).encode()).hexdigest()[:32], target='', current=None, previous=None,
                undo=False, draft=None, created=0, last=0)


def _read(owner):
    base = _empty(owner)
    if STATE.parent.is_symlink() or (STATE.parent.exists() and
            (STATE.parent.stat().st_uid != os.geteuid() or STATE.parent.stat().st_mode & 0o077)):
        raise OSError('invalid directory')
    try:
        st = STATE.lstat()
    except FileNotFoundError:
        return base
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & 0o077 or st.st_size > 8192:
        raise OSError('invalid design file')
    try:
        s = json.loads(STATE.read_bytes())
        if (not isinstance(s, dict) or s.keys() != base.keys() or s['owner'] != owner
                or not re.fullmatch('[a-f0-9]{32}', s['rev'])
                or not re.fullmatch('(?:M[0-9A-F]{6})?', s['target'])
                or type(s['undo']) is not bool or type(s['last']) is not int or type(s['created']) is not int):
            return base
        for k in ('current', 'previous', 'draft'):
            if s[k] is not None:
                s[k] = validate(s[k])
        return s
    except (TypeError, ValueError, RecursionError, UnicodeError):
        return base


def _save(s):
    STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if STATE.parent.is_symlink() or STATE.parent.stat().st_uid != os.geteuid():
        raise OSError('invalid directory')
    s['rev'] = _id()
    with tempfile.NamedTemporaryFile('w', dir=STATE.parent, delete=False) as f:
        try:
            json.dump(s, f, ensure_ascii=False, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
            if s['owner'] != _binding():
                raise Rejected('配对已变化，请重新打开', 409)
            os.replace(f.name, STATE)
        finally:
            with contextlib.suppress(OSError):
                os.unlink(f.name)


def _drop(s):
    s.update(draft=None, created=0)


def transact(body, *, phone=False):
    """phone is assigned by the Unix socket handler, never a request field."""
    with _LOCK:
        owner = _binding()
        now = int(time.time())
        if not isinstance(body, dict):
            raise Rejected('请求格式不正确')
        action = body.get('action') if not phone else None
        if not owner:
            if action == 'live':
                return dict(ok=True, current=None)
            if action == 'read':
                return dict(ok=True, paired=False)
            raise Rejected('请先在本机确认 Muse 配对状态', 403)
        s = _read(owner)
        if s['draft'] and (not s['target'] or not 0 <= now - s['created'] < TTL):
            _drop(s)
            _save(s)
        if phone:
            if not s['target'] or body.get('target') != s['target']:
                raise Rejected('请在目标设备「设置 → 显示 → Muse 屏保设计」授权，并提供正确编号', 403)
            draft = validate({k:v for k,v in body.items() if k != 'target'})
            if draft != s['draft']:
                if 0 <= now - s['last'] < 5:
                    raise Rejected('操作频繁，5 秒后再试', 429)
                s.update(draft=draft, created=now, last=now)
                _save(s)
            return {'ok': True, 'pending': True, 'message': 'Muse 屏保草稿已送达。请用户在设备或已登录后台预览并确认，24 小时内有效，尚未应用。'}
        if action == 'live' and set(body) == {'action'}:
            return dict(ok=True, current=s['current'])
        if action != 'read' or set(body) != {'action'}:
            if set(body) != {'action','rev'} or action not in ('enable','disable','accept','discard','undo','reset'):
                raise Rejected('不支持此操作')
            if body['rev'] != s['rev']:
                raise Rejected('设计已经变化，请刷新并重新预览', 409)
            if action in ('enable','disable'):
                if (action == 'enable') != bool(s['target']):
                    s['target'] = 'M' + secrets.token_hex(3).upper() if action == 'enable' else ''
                    _drop(s)
                    s['last'] = 0
            elif action == 'undo':
                if not s['undo']:
                    raise Rejected('暂无历史版本',409)
                s.update(current=s['previous'], previous=s['current'])
            elif action == 'reset':
                if s['current']:
                    s.update(current=None, previous=s['current'], undo=True)
                _drop(s)
            else:
                if not s['target'] or not s['draft']:
                    raise Rejected('草稿已失效，请重新设计',409)
                if action == 'accept' and s['draft'] != s['current']:
                    s.update(previous=s['current'], current=s['draft'], undo=True)
                _drop(s)
            _save(s)
        return dict(ok=True, paired=True, target=s['target'], rev=s['rev'], current=s['current'],
                    draft=s['draft'], expires=s['created'] + TTL if s['draft'] else 0, undo=s['undo'])


def _pairs(seq):
    v = dict(seq)
    if len(v) != len(seq):
        raise ValueError()
    return v


def register(app, enabled, *, phone=False):
    from aiohttp import web

    async def serve(request):
        status = 200
        try:
            if not phone:
                origin = request.headers.get('Origin', '')
                if (origin != 'http://' + request.host or request.headers.get('X-TS-Saver') != '1'
                        or request.headers.get('Sec-Fetch-Site', 'same-origin') != 'same-origin'):
                    raise Rejected('请从设备或后台打开',403)
            if request.content_type != 'application/json' or not 0 < (request.content_length or 0) <= 2048:
                raise Rejected('请发送小于 2 KB 的设计')
            if not enabled():
                raise Rejected('请先启用 Muse',403)
            raw = json.loads(await request.read(), object_pairs_hook=_pairs)
            data = await asyncio.to_thread(transact, raw, phone=phone)
        except Rejected as e:
            status, data = e.status, dict(ok=False,error=str(e))
        except (ValueError, TypeError, RecursionError):
            status, data = 400, dict(ok=False,error='设计格式不正确')
        except (OSError,RuntimeError):
            status, data = 503, dict(ok=False,error='暂时无法访问设备设计')
        return web.json_response(data, status=status, headers={'Cache-Control':'no-store'})

    app.router.add_post('/saver/design' if phone else '/api/muse/saver', serve)
    if not phone:
        async def cleanup(_):
            async def expire():
                while True:
                    await asyncio.sleep(900)
                    with contextlib.suppress(OSError,ValueError):
                        if STATE.exists():
                            await asyncio.to_thread(transact, {'action':'live'})
            task = asyncio.create_task(expire())
            yield
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        app.cleanup_ctx.append(cleanup)


def room_asset():
    from aiohttp import web
    path = Path('/usr/local/share/thinksmart-home/muse-room.js')
    if not path.is_file():
        path = Path(__file__).resolve().parents[2]/'home/web/muse-room.js'
    if path.is_symlink() or not path.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(path, headers={'Cache-Control':'no-cache','Content-Type':'application/javascript',
                                          'X-Content-Type-Options':'nosniff'})


def register_admin(app, admin, api, cookie, error, json_body):
    import aiohttp
    from aiohttp import web
    path = '/admin/api/muse/saver'

    async def asset(request):
        name = request.match_info['name']
        root = Path('/opt/thinksmart/client/1.0.0-self/web/v2')
        if not root.is_dir():
            root = Path(__file__).resolve().parents[2]/'xiaozhi-client/web/v2'
        return web.FileResponse(root/name, headers={'Cache-Control':'no-cache','Content-Type':'application/javascript'})

    async def proxy(request):
        if not admin.auth.record() or not admin.auth.check(request.cookies.get(cookie)):
            raise error('请先设置后台密码并登录，或在设备上操作',403)
        if request.headers.get('X-TS-Saver') != '1':
            raise error('请从本机后台打开',403)
        data = await json_body(request, 2048)
        try:
            async with admin.sess.post(api+'/api/muse/saver', json=data, allow_redirects=False,
                                       headers={'Origin':api,'X-TS-Saver':'1'},
                                       timeout=aiohttp.ClientTimeout(total=6)) as res:
                return web.json_response(await res.json(),status=res.status,headers={'Cache-Control':'no-store'})
        except (aiohttp.ClientError, ValueError, asyncio.TimeoutError):
            raise error('暂时无法连接设备，请刷新',503)
    app.router.add_post(path,proxy)
    app.router.add_get(path+r'/{name:muse-(?:art|design)\.js}',asset)

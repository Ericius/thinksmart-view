"""Muse SDK drop-in on the Unix hook; kiosk is only a controller for a live job."""
from __future__ import annotations

import asyncio

from aiohttp import web

from . import muse_api

_LIMIT = 10_000
_ERRORS = {
    'disabled': 'Muse 插件未开启',
    'permission': '请先允许 Muse 主动说话、弹卡片',
    'room': '请确认 Muse 已配对并重新选择当前对话',
    'quiet': '正在免打扰时段，未安排朗读',
    'unavailable': '暂时无法核对朗读权限',
}


def _scope():
    route = muse_api.rooms.load()
    if not route.problem and route.owner:
        return route.scope, route.revision


def _check(client, scope):
    try:
        if not muse_api.plugins.is_plugin_enabled('muse'):
            return 'disabled'
        if not scope or scope != _scope():
            return 'room'
        policy = muse_api._muse_policy()
        if not policy or not policy.is_allowed('notify_card'):
            return 'permission'
        if policy.evaluate_dnd(client, urgent=False).get('silent') is not False:
            return 'quiet'
        return ''
    except Exception:
        return 'unavailable'


def _error(message, status=400, **extra):
    return web.json_response(dict(ok=False, error=message, **extra), status=status)


def _ok(job=None, **extra):
    return web.json_response(dict(ok=True, **(job.info() if job else dict(status='idle')), **extra))


def _parts(text):
    from .muse_reading import split_text
    return split_text(muse_api.speech_text(text))


async def command(client, body, *, local=False):
    action = body.get('action')
    if action not in ('start', 'status', 'pause', 'resume', 'restart', 'stop'):
        return _error('无效的朗读操作')
    if action == 'start':
        if local:
            return _error('只能由 Muse 发起朗读', 403)
        title, text = body.get('title', ''), body.get('text')
        if (not isinstance(text, str) or not 0 < len(text) <= _LIMIT or not text.strip()
                or not isinstance(title, str) or len(title) > 60 or body.keys() - {'action', 'title', 'text'}):
            return _error('正文限 1 至 10000 字，标题不超过 60 字')
        try:
            (title + text).encode()
        except UnicodeError:
            return _error('正文或标题编码无效')
        title = ' '.join(title.split()) or 'Muse 朗读'
    elif body.keys() - {'action', 'job_id', 'version'}:
        return _error('朗读控制不支持附带新内容')

    job = getattr(client, '_muse_reader', None)
    user_gen = getattr(client, '_user_gen', None)
    if action not in ('start', 'status') or 'job_id' in body:
        if not job or body.get('job_id') != job.job_id:
            return _error('原朗读已结束或已切换', 409)
        if local and (type(body.get('version')) is not int or body['version'] != job.version):
            return _error('状态已变化，请重试', 409)
    # On-device pause/stop must work immediately, including when permissions change.
    immediate = local and action in ('pause', 'stop')
    version = job.version if job else None
    if not immediate:
        scope = _scope()
        guard = lambda expected: _check(client, expected)
        problem = await asyncio.to_thread(guard, scope)
        parts = None
        if not problem and action == 'start':
            parts = await asyncio.to_thread(_parts, text)
            if not parts:
                return _error('没有可朗读的正文')
        # The user may have touched the card while validation was running.
        if job is not getattr(client, '_muse_reader', None) or (job and version != job.version):
            return _error('朗读状态已变化，请重新查询', 409)
        if job and job.scope != scope:
            job.stop('room')
            return _error(_ERRORS['room'], 409)
        if problem:
            if job:
                job.stop(problem)
            return _error(_ERRORS[problem], 403, reason=problem)
        if scope != _scope():
            return _error(_ERRORS['room'], 409)
    if action == 'status':
        return _ok(job)
    if action == 'stop':
        job.stop()
        return _ok()
    if action == 'pause':
        job.pause()
        return _ok(job)
    if action == 'start' and job and job.state != 'finished':
        if job.parts == parts and job.title == title:
            return _ok(job, duplicate=True)
        return _error('已有朗读，请先停止当前任务', 409, busy=True)
    if user_gen != client._user_gen or getattr(client, '_muse_room_busy', False):
        return _error('对话已变化，请重新发起朗读', 409)
    if client.ring or client._intercom_active() or client._muse_call_active():
        return _error('通话或闹铃期间不可朗读', 409, busy=True)
    if action == 'start':
        from .muse_reading import Reading
        if job:
            job.stop('replaced')
        job = client._muse_reader = Reading(client, scope, title, parts, guard)
    elif action == 'resume' and job.state != 'paused':
        return _error('仅可继续已暂停的朗读', 409)
    job.begin(restart=action == 'restart')
    return _ok(job)


def register(app, client, json_dict, *, local):
    async def handle(request):
        body, error = await json_dict(request)
        return error if error is not None else await command(client, body, local=local)

    async def shutdown(_app):
        job = getattr(client, '_muse_reader', None)
        if job:
            job.stop('shutdown')

    app.router.add_post('/api/muse/read' if local else '/read', handle)
    app.on_shutdown.append(shutdown)

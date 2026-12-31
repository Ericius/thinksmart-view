"""On-demand HA camera relay. Only media bytes reach the local screen."""
from __future__ import annotations

import asyncio
import json
import os
import re
import time
from pathlib import Path

import aiohttp
from aiohttp import web

from thinksmart_ha_catalog import _Pinned, _no_redirect

_MAX_IMAGE = 3 * 1024 * 1024
_MAX_SEGMENT = 12 * 1024 * 1024
_PLAYLIST = re.compile(r'/api/hls/[0-9a-f]{16,128}/master_playlist\.m3u8')
_SEGMENT = re.compile(r'(?:\./)?segment/([0-9]{1,12})(?:\.([0-9]{1,5}))?\.m4s')
_HEADERS = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}


_PHASE = Path('/run/user') / str(os.getuid()) / 'thinksmart-screen-phase.json'


def screen_visible():
    # The blanker may suspend WebKit before it can deliver visibilitychange.
    try:
        state = json.loads(_PHASE.read_bytes())
        return isinstance(state, dict) and state.get('phase') == 'awake'
    except FileNotFoundError:
        return True  # Standalone installations without the kiosk blanker.
    except (OSError, ValueError):
        return False


def allowed(client, cfg, eid):
    if not isinstance(eid, str) or not re.fullmatch(r'camera\.[a-z0-9_]+', eid) or eid not in cfg['entities']:
        return False
    status = client.get_cached_status(cfg)
    return bool(status.get('connected') and not status.get('stale') and any(
        e['entity_id'] == eid and e['domain'] == 'camera' and not e.get('missing')
        and e['state'] not in ('off', 'unavailable') for e in status.get('entities', [])))


async def _playlist(session, cfg, eid):
    # HA's WebSocket returns a short-lived capability. Never pass it to the page.
    async with session.ws_connect(cfg['url'] + '/api/websocket', max_msg_size=65536,
                                  receive_timeout=9) as ws:
        if (await ws.receive_json()).get('type') != 'auth_required':
            raise ValueError
        await ws.send_json({'type': 'auth', 'access_token': cfg['token']})
        if (await ws.receive_json()).get('type') != 'auth_ok':
            raise ValueError
        await ws.send_json({'id': 1, 'type': 'camera/stream', 'entity_id': eid, 'format': 'hls'})
        msg = await ws.receive_json()
        if not (msg.get('type') == 'result' and msg.get('id') == 1 and msg.get('success')):
            raise ValueError
        path = msg['result']['url']
        if not _PLAYLIST.fullmatch(path):
            raise ValueError
        return cfg['url'] + path.rsplit('/', 1)[0] + '/'


async def _get(session, url, limit=65536):
    # A transient error on one idempotent fragment should not end the video session.
    try:
        return await _read(session, url, limit)
    except (aiohttp.ClientConnectionError, aiohttp.ClientPayloadError, asyncio.TimeoutError):
        await asyncio.sleep(.15)
        return await _read(session, url, limit)


async def _read(session, url, limit):
    async with session.get(url, allow_redirects=False) as r:
        if r.status in (502, 503, 504):
            raise aiohttp.ClientConnectionError('upstream unavailable')
        if r.status != 200 or (r.content_length or 0) > limit:
            raise ValueError
        buf = bytearray()
        async for chunk in r.content.iter_chunked(65536):
            if len(buf) + len(chunk) > limit:
                raise ValueError
            buf.extend(chunk)
        if not buf:
            raise ValueError
        return buf


def _segments(text):
    # HA includes the completed segments *and* their low latency parts.
    # Once we begin a partial segment, never replay its complete copy.
    if not text.startswith('#EXTM3U'):
        raise ValueError
    result = {}
    for line in text.splitlines():
        if line.startswith('#EXT-X-PART:'):
            uri = re.search(r'URI="([^"]+)"', line)
            line = uri[1] if uri else ''
        elif not line or line.startswith('#'):
            continue
        link = _SEGMENT.fullmatch(line)
        if not link:
            raise ValueError
        seq = int(link[1])
        done, parts = result.setdefault(seq, (False, []))
        if link[2] is None:
            result[seq] = (True, parts)
        else:
            if int(link[2]) != len(parts):
                raise ValueError
            parts.append(line.removeprefix('./'))
    return result


async def _hls(session, cfg, eid):
    base = await _playlist(session, cfg, eid)
    master = (await _get(session, base + 'master_playlist.m3u8')).decode()
    codecs = re.search(r'CODECS="([a-zA-Z0-9., -]{1,110})"', master)
    if not master.startswith('#EXTM3U') or not codecs:
        raise ValueError
    mime = 'video/mp4; codecs="' + codecs[1] + '"'
    init = await _get(session, base + 'init.mp4', 1024 * 1024)
    if init[4:8] != b'ftyp' or b'moov' not in init:
        raise ValueError
    yield mime, init
    seq = None
    part = 0
    last = time.monotonic()
    while time.monotonic() - last < 12:
        entries = _segments((await _get(session, base + 'playlist.m3u8')).decode())
        if not entries:
            await asyncio.sleep(.35)
            continue
        if seq is None:
            # Start at a keyframe near the live edge, including the current open GOP.
            seq = max(entries)
        if seq < min(entries):
            raise ValueError
        while seq in entries:
            done, parts = entries[seq]
            if done and not part:
                buf = await _get(session, base + f'segment/{seq}.m4s', _MAX_SEGMENT)
                yield mime, buf
                last = time.monotonic()
            else:
                if part > len(parts):
                    raise ValueError
                for name in parts[part:]:
                    yield mime, await _get(session, base + name, _MAX_SEGMENT)
                    last = time.monotonic()
                    part += 1
                if not done:
                    break
            seq += 1
            part = 0
        await asyncio.sleep(.35 if part else .5)


async def _mjpeg(session, cfg, eid):
    # The HA proxy also works for cameras that supply only native MJPEG.
    async with session.get(cfg['url'] + '/api/camera_proxy_stream/' + eid,
                           headers={'Authorization': 'Bearer ' + cfg['token']},
                           allow_redirects=False, timeout=aiohttp.ClientTimeout(sock_connect=4, sock_read=9)) as r:
        if r.status != 200 or r.content_type != 'multipart/x-mixed-replace':
            raise ValueError
        reader = aiohttp.MultipartReader.from_response(r)
        previous = 0
        async for frame in reader:
            if not isinstance(frame, aiohttp.BodyPartReader):
                raise ValueError
            buf = bytearray()
            while chunk := await frame.read_chunk(65536):
                if len(buf) + len(chunk) > _MAX_IMAGE:
                    raise ValueError
                buf.extend(chunk)
            if not buf.startswith(b'\xff\xd8\xff') or not buf.endswith(b'\xff\xd9'):
                raise ValueError
            now = time.monotonic()
            if now - previous >= .065:
                previous = now
                yield 'application/x-ts-jpeg', len(buf).to_bytes(4, 'big') + buf


async def relay(request, cfg, eid, mode, resolve, current, stop=None):
    response = None
    flush = False

    async def pump():
        nonlocal response, flush
        target = await asyncio.wait_for(asyncio.to_thread(resolve, cfg['url']), 5)
        if not target or not current():
            return
        trace = aiohttp.TraceConfig()
        trace.on_request_redirect.append(_no_redirect)
        connector = aiohttp.TCPConnector(resolver=_Pinned(target), use_dns_cache=False)
        async with aiohttp.ClientSession(connector=connector, trust_env=False, trace_configs=[trace],
                                         cookie_jar=aiohttp.DummyCookieJar(),
                                         timeout=aiohttp.ClientTimeout(total=13, sock_connect=4)) as session:
            stream = (_hls if mode == 'video' else _mjpeg)(session, cfg, eid)
            framed = mode == 'video' and request.headers.get('X-TS-Fragments') == '1'
            try:
                async for mime, buf in stream:
                    if not current():
                        break
                    if response is None:
                        media = ({'Content-Type': 'application/octet-stream', 'X-TS-Media': mime}
                                 if framed else {'Content-Type': mime})
                        response = web.StreamResponse(headers={**_HEADERS, **media})
                        await response.prepare(request)
                    flush = False
                    if framed:
                        await response.write(len(buf).to_bytes(4, 'big'))
                    await response.write(buf)
                    flush = framed
            finally:
                await stream.aclose()

    worker = asyncio.create_task(pump())
    closing = asyncio.create_task((stop or asyncio.Event()).wait())
    until = time.monotonic() + 61
    try:
        while not worker.done() and not closing.done() and time.monotonic() < until:
            transport = request.transport
            if transport is None or transport.is_closing() or not current() or not screen_visible():
                break
            done, _ = await asyncio.wait({worker, closing}, timeout=.25, return_when=asyncio.FIRST_COMPLETED)
            if not done and flush:
                # Keep WebKit from holding the tail of a fragment until the next GOP.
                # A zero-length marker is local only and never enters MediaSource.
                try:
                    async with asyncio.timeout(1):
                        await response.write(bytes(4))
                except (ConnectionError, asyncio.TimeoutError, RuntimeError):
                    break
    finally:
        closing.cancel()
        worker.cancel()
        # Upstream errors can contain private stream URLs. Do not log or forward them.
        await asyncio.gather(worker, closing, return_exceptions=True)
    if response is not None:
        return response
    return web.json_response({'error': '此摄像头未提供可用视频'}, status=502, headers=_HEADERS)

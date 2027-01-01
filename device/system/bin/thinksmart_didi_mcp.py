"""Small, explicitly allowlisted DiDi MCP client for a shared household display."""
from __future__ import annotations

import asyncio
import json
import math
import re
import secrets
from urllib.parse import urlsplit

import aiohttp

ENDPOINT = 'https://mcp.didichuxing.com/mcp-servers'
SEARCH = 'maps_textsearch'
ESTIMATE = 'taxi_estimate'
LINK = 'taxi_generate_ride_app_link'
TOOLS = frozenset((SEARCH, ESTIMATE, LINK))
MAX_BYTES = 512 * 1024


class RideError(Exception):
    """Only fixed, human-readable messages may cross the server boundary."""


def _result(obj, rpc_id):
    if not isinstance(obj, dict) or obj.get('id') != rpc_id or obj.get('error'):
        raise RideError('滴滴未接受请求，请检查密钥和服务权限')
    result = obj.get('result')
    if not isinstance(result, dict) or result.get('isError'):
        raise RideError('滴滴暂时无法处理这条路线，请核对地点和服务权限')
    return result


async def _read(resp, rpc_id):
    # Some deployments use JSON, others send a single event on a long-lived SSE stream.
    stream = resp.content_type == 'text/event-stream'
    size, buf, lines = 0, bytearray(), []
    async for part in resp.content.iter_chunked(16384):
        size += len(part)
        if size > MAX_BYTES:
            raise RideError('滴滴返回数据过大，请稍后重试')
        buf.extend(part)
        if not stream:
            continue
        while b'\n' in buf:
            line, _, buf = buf.partition(b'\n')
            line = line.rstrip(b'\r')
            if line.startswith(b'data:'):
                lines.append(line[5:].lstrip())
            if not line and lines:
                item = json.loads(b'\n'.join(lines))
                lines.clear()
                if isinstance(item, dict) and item.get('id') == rpc_id:
                    return _result(item, rpc_id)
    if stream:
        if buf.startswith(b'data:'):
            lines.append(buf[5:].strip())
        buf = b'\n'.join(lines)
    return _result(json.loads(buf), rpc_id)


async def call(key: str, name: str, args: dict) -> dict:
    if not key or name not in TOOLS:
        raise RideError('请检查滴滴插件配置')
    ident = secrets.randbelow(2**31 - 1) + 1
    body = {'jsonrpc': '2.0', 'id': ident, 'method': 'tools/call',
            'params': {'name': name, 'arguments': args}}
    try:
        timeout = aiohttp.ClientTimeout(total=11, connect=4, sock_read=8)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            async with session.post(ENDPOINT, params={'key': key}, json=body,
                                    headers={'Accept': 'application/json, text/event-stream'},
                                    allow_redirects=False) as resp:
                if resp.status in (401, 403):
                    raise RideError('请在网页后台检查滴滴密钥和权限')
                if resp.status == 429:
                    raise RideError('查得太频繁了，请稍后再试')
                if resp.status != 200:
                    raise RideError('滴滴服务暂时不可用')
                result = await _read(resp, ident)
                if key in json.dumps(result, ensure_ascii=False):
                    raise RideError('滴滴返回异常，请稍后重试')
                return result
    except (ValueError, RecursionError, aiohttp.ClientError, OSError, asyncio.TimeoutError):
        # Exceptions can embed the request URL, including the credential.
        raise RideError('连接滴滴失败，请检查网络后重试') from None


def _objects(result):
    structured = result.get('structuredContent')
    if isinstance(structured, dict):
        yield structured
    content = result.get('content')
    for item in content if isinstance(content, list) else ():
        if isinstance(item, dict) and isinstance(item.get('text'), str):
            raw = item['text'].strip()
            try:
                yield json.loads(raw)
            except (ValueError, RecursionError):
                yield raw


def _text(value, limit=90):
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return ' '.join(str(value).split())[:limit]
    return ''


def _coordinate(raw, bound):
    try:
        val = float(raw)
        if not isinstance(raw, bool) and math.isfinite(val) and abs(val) <= bound:
            return str(val)
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def locations(result):
    found, seen = [], set()
    for data in _objects(result):
        if isinstance(data, dict):
            data = data.get('pois') or data.get('items') or data.get('data')
        if not isinstance(data, list):
            continue
        for parent in data[:10]:
            if not isinstance(parent, dict):
                continue
            subs = parent.get('sub_poi_list')
            for p in [parent] + (subs[:5] if isinstance(subs, list) else []):
                if not isinstance(p, dict):
                    continue
                pos = p.get('location')
                if not isinstance(pos, dict):
                    continue
                lat, lng = _coordinate(pos.get('lat'), 90), _coordinate(pos.get('lng'), 180)
                name = _text(p.get('display_name') or p.get('name'))
                if not name or lat is None or lng is None or (float(lat) == float(lng) == 0):
                    continue
                if (lng, lat, name) in seen:
                    continue
                seen.add((lng, lat, name))
                address = _text(p.get('address_all') or p.get('address') or parent.get('address_all'))
                if p is not parent and not address:
                    address = _text(parent.get('display_name'))
                found.append(dict(name=name, address=address, city=_text(p.get('city') or parent.get('city'), 32),
                                  lat=lat, lng=lng, poi_id=_text(p.get('poi_id') or p.get('poiId'), 256),
                                  source=_text(p.get('poi_id_source') or parent.get('poi_id_source'), 50)))
                if len(found) >= 32:
                    return found
        if found:
            break
    return found


def route_args(start, end, *, estimate):
    if (start['lng'], start['lat']) == (end['lng'], end['lat']):
        raise RideError('上车点和目的地相同，请重新选择')
    args = {}
    for prefix, point in (('from', start), ('to', end)):
        for attr in ('lng', 'lat'):
            args[prefix + '_' + attr] = point[attr]
        if estimate:
            args[prefix + '_name'] = point['name']
            if point.get('poi_id'):
                args[prefix + '_poi_id'] = point['poi_id']
    if estimate and start.get('source') and start['source'] == end.get('source'):
        args['poi_id_source'] = start['source']
    return args


def fares(result):
    for obj in _objects(result):
        if not isinstance(obj, dict) or not isinstance(obj.get('items'), list):
            continue
        rows, seen = [], set()
        for item in obj['items'][:40]:
            if not isinstance(item, dict):
                continue
            name = _text(item.get('productName'), 32)
            fare = _text(item.get('priceText'), 40)
            cat = _text(item.get('productCategory'), 80)
            if name and fare and cat not in seen and re.fullmatch(r'[a-zA-Z0-9_.:-]+', cat):
                seen.add(cat)
                rows.append(dict(name=name, price=fare, category=cat))
        if rows:
            return rows
    return []


def ride_link(result):
    # No generic URLs from prose, embedded tracking pages or third-party QR services.
    def candidates(item, depth=0):
        if depth > 4:
            return
        if isinstance(item, dict):
            for k, v in item.items():
                if re.search(r'(?:url|link|scheme|data|result)', k, re.I):
                    yield from candidates(v, depth+1)
        elif isinstance(item, list):
            for v in item[:6]:
                yield from candidates(v, depth+1)
        elif isinstance(item, str):
            yield from re.findall(r"""(?:https|diditaxi|didi)://[^\s<>"'\x00-\x1f，。、“”【】]+""", item)
    for obj in _objects(result):
        for link in candidates(obj):
            link = link.rstrip(').,;]）\x60').replace('&amp;', '&')
            try:
                u = urlsplit(link)
                host = u.hostname or ''
                if not host or u.username is not None or u.port or '\\' in link or not link.isascii():
                    continue
                if not 14 <= len(link) <= 2100 or any(ord(c) < 33 for c in link):
                    continue
                if u.scheme in ('diditaxi', 'didi') or (
                        u.scheme == 'https' and host != 'mcp.didichuxing.com'
                        and re.fullmatch(r'(?:[a-zA-Z0-9-]+\.)*(?:didichuxing\.com|xiaojukeji\.com|didi\.cn|didiglobal\.com)', host)):
                    return link
            except ValueError:
                continue
    raise RideError('没有收到可用的滴滴链接，请重试或在手机上叫车')

"""Small, explicitly allowlisted DiDi MCP client for a shared household display."""
from __future__ import annotations

import asyncio
import json
import math
import re
import secrets
import unicodedata
from urllib.parse import unquote, urlsplit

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
    if (not isinstance(obj, dict) or type(obj.get('id')) is not int or obj['id'] != rpc_id
            or 'error' in obj):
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
                if key in unquote(json.dumps(result, ensure_ascii=False)):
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
        text = str(value).strip()
        if len(text) <= limit and not any(unicodedata.category(c).startswith('C') for c in text):
            return text
    return ''


def _coordinate(raw, bound):
    try:
        val = float(raw)
        if not isinstance(raw, bool) and math.isfinite(val) and abs(val) <= bound:
            return str(val)
    except (ValueError, TypeError, OverflowError):
        pass
    return None


def _distinct(rows, fields):
    # Different coordinates/products must not look identical on the confirmation screen.
    seen, conflict = {}, set()
    for row in rows:
        key = tuple(''.join(row[f].split()).casefold() for f in fields)
        if key in seen and row != seen[key]:
            conflict.add(key)
        seen[key] = row
    return [row for key, row in seen.items() if key not in conflict]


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
                address = _text(p.get('address_all') or p.get('address') or parent.get('address_all') or parent.get('address'), 220)
                if p is not parent:
                    # Same-named gates are common. Show the parent without mixing its ID with this point.
                    parent_name = _text(parent.get('display_name') or parent.get('name'))
                    if parent_name and parent_name not in address and parent_name not in name:
                        address = ' · '.join(filter(None, (parent_name, address)))
                found.append(dict(name=name, address=address, city=_text(p.get('city') or parent.get('city'), 32),
                                  lat=lat, lng=lng, poi_id=_text(p.get('poi_id') or p.get('poiId'), 256),
                                  source=_text(p.get('poi_id_source') or parent.get('poi_id_source'), 50)))
        if found:
            break
    return _distinct(found, ('city', 'name', 'address'))[:32]


def route_args(start, end, *, estimate):
    if all(float(start[k]) == float(end[k]) for k in ('lng', 'lat')):
        raise RideError('上车点和目的地相同，请重新选择')
    args = {}
    for prefix, point in (('from', start), ('to', end)):
        for attr in ('lng', 'lat'):
            args[prefix + '_' + attr] = point[attr]
        if estimate:
            args[prefix + '_name'] = point['name']
            if point.get('poi_id'):
                args[prefix + '_poi_id'] = point['poi_id']
    if estimate:
        sources = {pt['source'] for pt in (start, end) if pt.get('poi_id') and pt.get('source')}
        if len(sources) == 1:
            args['poi_id_source'] = sources.pop()
        elif len(sources) > 1:
            # The API has a single provider field. Retain the exact coordinates and names.
            args.pop('from_poi_id', None)
            args.pop('to_poi_id', None)
    return args


# priceText is denominated in yuan. Never present a wait estimate or discount as a fare.
_AMOUNT = r'[0-9]{1,6}(?:\.[0-9]{1,2})?'
_PRICE = re.compile(
    rf'(?:预计|预估|大约|约|一口价|优惠后|折后|起步价)?\s*[¥￥]?\s*({_AMOUNT})'
    rf'(?:\s*元?\s*[-–—~～至]\s*[¥￥]?\s*({_AMOUNT}))?\s*元?(?:起|左右|以内)?'
)


def fares(result):
    for obj in _objects(result):
        if not isinstance(obj, dict) or not isinstance(obj.get('items'), list):
            continue
        rows, ambiguous = {}, set()
        for item in obj['items'][:40]:
            if not isinstance(item, dict):
                continue
            name = _text(item.get('productName'), 32)
            fare = _text(item.get('priceText'), 40)
            cat = _text(item.get('productCategory'), 80)
            if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]*', cat):
                continue
            price = _PRICE.fullmatch(fare)
            if (not name or not price or float(price[1]) <= 0
                    or price[2] and float(price[2]) < float(price[1])):
                ambiguous.add(cat)
                continue
            if not any(c in fare for c in '¥￥元'):
                at = price.end(2 if price[2] else 1)
                fare = fare[:at] + '元' + fare[at:]
            row = dict(name=name, price=fare, category=cat)
            if cat in rows and row != rows[cat]:
                ambiguous.add(cat)
            rows[cat] = row
        # Never combine a price from one channel with an identifier from another.
        valid = (row for cat, row in rows.items() if cat not in ambiguous)
        return _distinct(valid, ('name', 'price'))
    return []


_RIDE_HOST = re.compile(r'(?:[a-z0-9-]+\.)*(?:didichuxing\.com|xiaojukeji\.com|didi\.cn|didiglobal\.com)')
_LINK_KEYS = {'url', 'link', 'applink', 'appurl', 'rideapplink', 'rideappurl', 'rideurl', 'ridelink',
              'deeplink', 'shorturl', 'shortlink', 'jumpurl', 'h5url', 'scheme', 'schema', 'data', 'result'}


def _candidates(item, depth=0):
    if depth > 4:
        return
    if isinstance(item, dict):
        for k, v in item.items():
            if k.lower().replace('_', '') in _LINK_KEYS:
                yield from _candidates(v, depth+1)
    elif isinstance(item, list):
        for part in item[:6]:
            yield from _candidates(part, depth+1)
    elif isinstance(item, str):
        # Match whole links in plain or Markdown messages, never a substring of another URL.
        for url in re.findall(r"""(?:^|[\s([<："'\x60（])((?:https?|diditaxi|didi)://[^\s<>"'\x60\x00-\x1f，。、“”【】]+)""", item):
            yield url.rstrip(').,;]）').replace('&amp;', '&')


def _safe_url(url):
    if not 14 <= len(url) <= 2100 or not url.isascii() or any(ord(c) < 33 or ord(c) == 127 for c in url):
        return False
    try:
        u = urlsplit(url)
        host = u.hostname or ''
        if (u.scheme != 'https' or host != u.netloc.lower() or not _RIDE_HOST.fullmatch(host)
                or host == 'mcp.didichuxing.com' or u.path in ('', '/') and not u.query):
            return False
    except ValueError:
        return False
    # Do not pass an embedded redirect, a raw app command or an order-management action to a scanner.
    tail = url[len('https://')+len(u.netloc):]
    for _ in range(4):
        low = tail.lower()
        if ('//' in low or '\\' in low or any(ord(c) < 32 or ord(c) == 127 for c in low)
                or re.search(r'(?:javascript|data|intent|diditaxi|didi|https?):|(?:create|cancel|pay)[_-]?order|'
                             r'(?:[?&#])(?:url|redirect(?:_?uri|_?url)?|callback|returnurl|scheme|target)=', low)):
            return False
        decoded = unquote(tail)
        if decoded == tail:
            return True
        tail = decoded
    return False


def ride_link(result):
    # Only the link tool is allowed to supply a QR destination. Reject ambiguous responses.
    candidates = {link for obj in _objects(result) for link in _candidates(obj)}
    if len(candidates) == 1:
        url = candidates.pop()
        if _safe_url(url):
            return url
    raise RideError('未收到唯一可核验的滴滴网页链接，请在手机上核对行程')

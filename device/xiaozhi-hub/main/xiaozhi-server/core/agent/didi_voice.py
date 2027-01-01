"""Recognize only explicit ride requests. Pass a draft to the local screen, never place an order."""
from __future__ import annotations

import re
import asyncio

import aiohttp

_PREFIX = r'(?:(?:请|麻烦)(?:你)?|帮我|给我|我要|我想|我想要){0,3}'
_TAXI = r'(?:滴滴打车|打(?:一?辆|个|一?台)?车|叫(?:一?辆|个|一?台)?(?:滴滴|出租车|网约车|车)|打个滴滴)'
_STOP = re.compile(r'不要|别打|不想|取消|退单|接单|查询订单|多少钱以[上下]|能不能|怎么办|怎么用|教程|为什么|故事|歌词|客服电话')


def draft(text):
    s = re.sub(r'[\s，,。！？!?、]', '', text)
    if len(s) > 86 or _STOP.search(s):
        return None
    if re.fullmatch(_PREFIX + r'(?:(?:打开|进入|启动)(?:一下)?(?:滴滴(?:打车|出行)?|打车(?:页面)?)|' + _TAXI + r')(?:吧|一下)?', s):
        return ''
    m = re.fullmatch(_PREFIX + r'(?:从(.{1,36}?))?' + _TAXI + r'(?:从(.{1,36}?))?(?:到|去)(.{1,40}?)(?:大概多少钱|要多少钱|多少钱|吧)?', s)
    if not m or (m[1] and m[2]):
        return None
    start, end = m[1] or m[2] or '', m[3]
    if any(not re.fullmatch(r'[\w·（）()\-]+', x) for x in (start, end) if x):
        return None
    return start + '|' + end


def enabled():
    # Same plugin registry as the screen. Avoid calling navigate on a disabled installation.
    try:
        import thinksmart_plugins
        return thinksmart_plugins.effective_flags().get('didi') is True
    except (ImportError, OSError):
        return False


async def show(query):
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=2), trust_env=False) as http:
            async with http.post('http://127.0.0.1:8090/api/navigate', json={'page': 'didi', 'query': query},
                                 allow_redirects=False) as resp:
                if resp.status == 409:
                    return '滴滴打车还没开启，可以在插件中心打开。'
                if resp.status == 200 and (await resp.json()).get('ok'):
                    return '请在屏幕上核对地点，扫码后在手机上确认叫车。'
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError, ValueError, AttributeError):
        pass
    return '打车页面暂时无法打开，没有叫车。'

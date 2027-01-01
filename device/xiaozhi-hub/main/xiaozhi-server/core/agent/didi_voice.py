"""Recognize only explicit ride requests. Pass a draft to the local screen, never place an order."""
from __future__ import annotations

import asyncio
import re
import unicodedata

import aiohttp

_PREFIX = r'(?:(?:请|麻烦)(?:你)?|帮我|给我|我要|我想要?|现在){0,3}'
_TAXI = r'(?:滴滴(?:打车|叫车)|打(?:一?辆|一?个|一?台)?车|叫(?:一?辆|一?个|一?台)?(?:滴滴车?|出租车|网约车|车)|打(?:个)?滴滴)'
_STOP = re.compile(
    r'不要|别(?:打|叫|去|帮|给|下单|约)|不用|不必|没要|不想|不打|不叫|不去|不需要|不对|是不是|不能|算了|'
    r'取消|撤销|停下|等等|等一等|先别|先不|退单|接单|下单|支付|付款|订单|改成|改到|改去|换成|换到|换个|或者|还是|'
    r'提前|预约|定时|明天|后天|稍后|等会|等一下|一会|今晚|下午|早上|上午|晚上|点半|分钟后|小时后|明早|过会|'
    r'(?:[0-9一二三四五六七八九十两]{1,3})(?:点(?:钟|整|一刻|半)?|:\d{2})|'
    r'能(?:不)?能|怎么办|怎么|如何|多久|多长时间|几分钟|多远|要不要|可以|应不应该|值得|要多|多少钱以[上下]|'
    r'需要|费用|车费|价钱|多钱|几块|估计|大概|贵不贵|教程|为什么|故事|歌词|客服电话|不[了行]|再说|有车|能否|是否|[吗呢么嘛]$|[?;|]'
)
_PLACE = r'[\w·()\-]'
_OPEN = re.compile(_PREFIX + r'(?:(?:打开|进入|启动)(?:一下)?(?:滴滴(?:打车|出行)?|打车(?:页面)?)|' + _TAXI + r')(?:吧|一下)?')
_FARE = re.compile(r'(?:大约|大概|预计|估计)?(?:需要|得|要|得花|要花)?多少钱$')
_NORMAL = re.compile(_PREFIX + rf'(?:从({_PLACE}{{1,36}}?))?{_TAXI}(?:从({_PLACE}{{1,36}}?))?(?:到|去)({_PLACE}{{1,40}})')
_TRAILING = re.compile(_PREFIX + rf'从({_PLACE}{{1,36}}?)(?:到|去)({_PLACE}{{1,40}}?){_TAXI}')


def draft(text):
    if not isinstance(text, str) or len(text) > 180:
        return None
    s = re.sub(r'\s+', '', unicodedata.normalize('NFKC', text)).strip('.,。!')
    if len(s) > 86 or not s:
        return None
    # A quoted example, correction, negative, future trip or question isn't an instruction.
    if _OPEN.fullmatch(s):
        return ''
    fare = _FARE.search(s.rstrip('?'))
    if fare:
        s = s[:fare.start()].rstrip(',')
    if _STOP.search(s):
        return None
    s = re.sub(r'^(?:请|帮我|麻烦你|给我),', '', s)
    s = re.sub(r'(?<=车),(?=从|到|去)', '', s)
    s = re.sub(r',(?=打车|叫车)', '', s)
    if s.endswith('吧') and not s.endswith(('酒吧', '网吧', '水吧', '书吧', '清吧')):
        s = s[:-1]
    m = _NORMAL.fullmatch(s)
    if m and not (m[1] and m[2]):
        start, end = m[1] or m[2] or '', m[3]
    else:
        m = _TRAILING.fullmatch(s)
        if not m:
            return None
        start, end = m.groups()
    if any(re.search(r'打车|叫车|多少钱|一下$|^哪[里儿]|^[去到]|^(?:那儿|这里|那里|这儿)$', x)
           for x in (start, end)):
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
                    return '请在屏幕上选择地点和车型，最后用手机确认。'
    except (aiohttp.ClientError, OSError, asyncio.TimeoutError, ValueError, AttributeError):
        pass
    return '打车页面暂时无法打开，没有叫车。'

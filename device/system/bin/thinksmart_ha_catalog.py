"""Read-only HA discovery. Registry data only decorates the allowed /api/states rows."""
from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import threading
import time
from typing import Any

# Match the original name as well as the ID. User aliases must not mask a risky button.
_RISK = re.compile(
    r'格式化|恢复出厂|还原出厂|重置|复位|重启|弹出|清空|清除数据|擦除|解绑|删除|销毁|'
    r'上传视频|录制视频并上传|视频流|流配置信息|'
    r'开锁|解锁|解防|撤防|解除警戒|远程开门|一键开门|门锁开门|打开门锁|开阀|打开阀门|'
    r'(?<![a-z0-9])(?:format(?:ting)?|factory[_ -]?reset|restore[_ -]?defaults|reset|'
    r'wipe|erase|delete|purge|eject|pop_up|unbind|reboot|restart|shutdown|unlock|disarm|'
    r'open[_ -]?(?:door|lock|valve)|unlatch|'
    r'upload_video|(?:start|stop)_(?:p2p_)?stream|get_stream_configuration)(?![a-z0-9])', re.I)
_ADVANCED = re.compile(
    r'工作日|休息日|时段|定时|预约|闹钟|星期|是否运行|场景自动化|按键|提示音|指示灯|'
    r'蜂鸣器|存储卡管理|固件|硬件|版本|日志|调试|剩余空间|已使用时间|倒计时|'
    r'(?<![a-z0-9])(?:schedule|timer|weekday|weekend|diagnostic|firmware|config)(?![a-z0-9])', re.I)
_AUX_SWITCH = re.compile(
    r'童锁|物理控制锁|屏显|屏幕显示|灯光显示|指示灯|提示音|电辅热|负离子|防直吹|自清洁|'
    r'节能模式|睡眠模式|断电记忆|蜂鸣器|干燥|杀菌|除菌|'
    r'(?<![a-z0-9])(?:child[_ -]?lock|buzzer|beep|indicator|(?:status|power|indicator)[_ -]?led|led[_ -]?indicator)(?![a-z0-9])', re.I)
_METRIC = re.compile(
    r'温度|湿度|电量|电池|电压低|功率|用电量|用水量|用气量|剩余寿命|当前剩余|剩余时间|'
    r'工作状态|运行状态|运行节点|洗涤阶段|光照度|烟雾浓度|火焰|浸水|水浸|漏水|PM2[._]?5|二氧化碳|甲醛|TVOC|'
    r'(?<![a-z0-9])(?:temperature|humidity|power|battery|pm25|illuminance|hcho|tvoc)(?![a-z0-9])', re.I)
_MAIN = frozenset(('light', 'fan', 'climate', 'cover', 'media_player', 'vacuum',
                   'humidifier', 'water_heater', 'input_boolean', 'scene', 'weather'))
_GROUP_NAMES = {
    'scene': '场景', 'script': '脚本', 'automation': '自动化', 'input_boolean': '辅助开关',
    'person': '人员', 'weather': '天气', 'button': '其他按钮', 'binary_sensor': '其他传感器',
    'number': '数值设置', 'input_number': '辅助数值', 'select': '选项设置', 'input_select': '辅助选项',
    'camera': '摄像头', 'lock': '门锁状态', 'alarm_control_panel': '安防状态', 'valve': '阀门状态',
    'sensor': '其他传感器', 'light': '其他灯光', 'switch': '其他开关',
}
_DEFAULTS = {'light': '灯光', 'climate': '空调', 'switch': '电源', 'fan': '风扇',
             'media_player': '播放控制', 'vacuum': '清扫', 'cover': '窗帘',
             'humidifier': '加湿', 'water_heater': '热水器'}


def restricted(eid: str, friendly: str = '', device_class: str = '') -> bool:
    if eid.split('.', 1)[0] in {'sensor', 'binary_sensor', 'weather', 'person', 'camera', 'lock', 'alarm_control_panel', 'valve'}:
        return False
    return device_class == 'restart' or bool(_RISK.search(f'{eid} {friendly}'))


def _common(domain, name, eid, device_class, secondary):
    if domain in ('camera', 'lock', 'alarm_control_panel', 'valve'):
        return False
    if domain == 'button' and not secondary:
        return bool(re.search(r'(播放控制 (播放|暂停)|电视控制 (音量[加减]|关机选项)|BLE本地控制 开机)$', name))
    if secondary or domain in ('button', 'script', 'automation', 'person'):
        return False
    if (domain in ('select','number') and not re.search('诊断|计划|自动化|高级|定时|预约',name)
            and re.search(r'^(?:洗涤水温|洗衣程序|烘干程序|干燥程序|干燥程度|温度等级|脱水转速|目标湿度|目标温度)$', name)):
        return True
    if domain == 'sensor' and device_class == 'voltage' and re.search('电池|battery',name,re.I):
        return False
    if _ADVANCED.search(name) or _ADVANCED.search(eid):
        return False
    if domain in _MAIN:
        return True
    if domain in ('input_select', 'input_number'):
        return True
    if domain in ('number', 'select'):
        if re.search(r'断电记忆|上电|补偿|偏移|校准|阈值', name):
            return False
        return bool(re.search(r'模式|[档挡]位|风速|风量|摆风|亮度|色温|风向|目标温|水温|湿度|水位|音量|转速|吸力|(?:^|[ _])(?:mode|brightness|speed|preset|temperature|humidity|suction|volume)(?:$|[ _])', name, re.I))
    if domain == 'switch':
        if _AUX_SWITCH.search(name) or _AUX_SWITCH.search(eid):
            return False
        return bool(device_class == 'outlet' or re.search(r'^(?:power|outlet|relay|switch|channel|gang|socket)(?:[ _-]?\d+)?$|^(?:[一二三四五六七八九十]|左|右|中)[路键]?(?:开关|插座)?$', name, re.I)
                    or re.search(r'总开关|开关机状态|(?:^| )(开关|电源|通电)$|夜灯开关|速冻|速冷|新风|(?:插口|插座|开关|通道) *[0-9]+$|(?<!指示)(?<!夜)(?<!氛围)(?:主灯|灯带|吊灯|吸顶灯|台灯|壁灯|射灯|筒灯|落地灯)$|^(?:饮水机|加湿器|鱼缸|水泵|暖气|取暖器)$', name)
                    or re.search(r'_(?:onoffstatus|power|outlet)$', eid))
    if re.search(r'设置|设定|(?<![a-z0-9])(?:status|power|indicator)[_ -]?led|led[_ -]?indicator(?![a-z0-9])', f'{name} {eid}', re.I):
        return False
    return device_class in {
        'temperature', 'humidity', 'power', 'energy', 'water', 'battery', 'pm10', 'aqi', 'current', 'pressure', 'illuminance', 'pm25', 'carbon_dioxide',
        'motion', 'door', 'garage_door', 'window', 'opening', 'moisture', 'smoke', 'gas', 'occupancy',
        'presence', 'carbon_monoxide', 'safety', 'problem', 'tamper', 'heat', 'volatile_organic_compounds', 'volatile_organic_compounds_parts',
    } or bool(_METRIC.search(name) or _METRIC.search(eid))


class _Pinned:
    """Connect to the already validated address while preserving the Host header and TLS name."""
    def __init__(self, target):
        self.host, self.port, self.ip = target

    async def resolve(self, host, port=0, family=socket.AF_UNSPEC):
        if host != self.host or port != self.port:
            raise ValueError('unexpected HA endpoint')
        family = socket.AF_INET6 if ipaddress.ip_address(self.ip).version == 6 else socket.AF_INET
        return [dict(hostname=host, host=self.ip, port=port, family=family,
                     proto=socket.IPPROTO_TCP, flags=socket.AI_NUMERICHOST)]

    async def close(self):
        pass


async def _no_redirect(*_):
    raise ValueError('HA registry redirects are not allowed')


async def _registry(url, token, target, vacuum=''):
    import aiohttp
    trace = aiohttp.TraceConfig()
    trace.on_request_redirect.append(_no_redirect)
    connector = aiohttp.TCPConnector(resolver=_Pinned(target), use_dns_cache=False)
    requests = [{'type': 'config/' + k} for k in (
        'entity_registry/list_for_display', 'device_registry/list', 'area_registry/list')]
    requests.append({'type': 'get_config'})
    if vacuum:
        requests = [{'type': 'config/entity_registry/get', 'entity_id': vacuum}, {'type': 'config/area_registry/list'}]
    async with aiohttp.ClientSession(connector=connector, trust_env=False,
                                     timeout=aiohttp.ClientTimeout(total=8, sock_connect=3),
                                     cookie_jar=aiohttp.DummyCookieJar(), trace_configs=[trace]) as session:
        async with session.ws_connect(url + '/api/websocket', max_msg_size=8 * 1024 * 1024,
                                      receive_timeout=5.0) as ws:
            if (await ws.receive_json()).get('type') != 'auth_required':
                return {}
            await ws.send_json({'type': 'auth', 'access_token': token})
            if (await ws.receive_json()).get('type') != 'auth_ok':
                return {}
            for key, query in enumerate(requests, 1):
                await ws.send_json({'id': key, **query})
            replies = {}
            seen_ids = set()
            for _ in range(len(requests) + 16):
                if len(seen_ids) >= len(requests):
                    break
                msg = await ws.receive_json()
                if msg.get('type') == 'result' and msg.get('id') in range(1, len(requests) + 1):
                    seen_ids.add(msg['id'])
                    if msg.get('success'):
                        replies[msg['id']] = msg['result']
            if vacuum:
                return _mapped_areas(replies)
            return _index(replies)


def _mapped_areas(replies):
    mapped = replies.get(1, {}).get('options', {}).get('vacuum', {}).get('area_mapping') or {}
    return {a['area_id']: a['name'][:80] for a in replies.get(2, []) if isinstance(a.get('name'), str)
            and isinstance(a.get('area_id'), str) and a['area_id'] not in ('all', 'none', '')
            and isinstance(mapped.get(a['area_id']), list) and mapped[a['area_id']]}


def vacuum_areas(url, token, resolve, eid):
    if not eid.startswith('vacuum.'):
        return {}
    try:
        target = resolve(url)
        if isinstance(target, tuple) and len(target) == 3:
            return asyncio.run(asyncio.wait_for(_registry(url, token, target, eid), 9))
    except Exception:
        pass
    return {}


class _DeviceMap(dict):
    unit = ''


def _area_label(raw: str) -> str:
    """Keep multiword room names intact. Some integrations repeat home and room."""
    words = ' '.join(str(raw or '').split())
    if re.fullmatch(r'[\u3400-\u9fff\d]+(?: [\u3400-\u9fff\d]+)+', words):
        return ' · '.join(dict.fromkeys(words.split()))
    return words


# Presentation only. Nothing here decides membership, permissions or service calls.
_CLASS_KIND = {
    'door': 'contact', 'garage_door': 'contact', 'window': 'contact', 'opening': 'contact',
    'motion': 'presence', 'occupancy': 'presence', 'presence': 'presence',
    'temperature': 'temperature', 'humidity': 'humidity', 'illuminance': 'sun',
    'pm25': 'air', 'pm10': 'air', 'carbon_dioxide': 'air', 'aqi': 'air',
    'volatile_organic_compounds': 'air', 'atmospheric_pressure': 'air',
    'power': 'energy', 'energy': 'energy', 'current': 'energy', 'voltage': 'energy',
    'water': 'water', 'battery': 'battery', 'outlet': 'plug', 'lock': 'lock',
}
_ALARMS = {'moisture', 'smoke', 'gas', 'carbon_monoxide', 'safety', 'tamper', 'problem', 'heat'}
_APPLIANCES = (
    ('alarm', r'烟雾|烟感|燃气报警|漏水|水浸|一氧化碳报警|\b(?:smoke|carbon monoxide|gas alarm|water leak)\b'),
    ('hub', r'网关|中枢|\b(?:hub|gateway|bridge)\b'),
    ('purifier', r'净化器|空气净化|新风机|\b(?:purifier|air[_ -]?cleaner)\b'),
    ('speaker', r'音箱|音响|播放器|电视机|\b(?:speaker|soundbar)\b'),
    ('cooking', r'电饭煲|电饭锅|电磁炉|消毒器|杀菌|微波炉|烤箱|蒸箱|空气炸锅|咖啡机|\b(?:cooker|oven|microwave|air fryer)\b'),
    ('lock', r'门锁|保管箱|门禁锁|\b(?:door ?lock|deadbolt|smart lock)\b'),
    ('fridge', r'冰箱|冰柜|冷柜|\b(?:fridge|freezer|refrigerator)\b'),
    ('laundry', r'洗衣|干衣|烘干机|洗碗|\b(?:washer|dryer|dishwasher|washing machine)\b'),
    ('water_heater', r'热水器|\bwater heater\b'),
    ('camera', r'摄像|监控器|\bcamera\b'),
    ('plug', r'插座|排插|插线板|\b(?:outlet|power strip|smart plug)\b'),
)


def _card_kind(name, members):
    domains = {d for d, _ in members}
    for domain in ('climate', 'lock', 'camera', 'alarm_control_panel', 'valve',
                   'water_heater', 'vacuum', 'cover', 'humidifier', 'media_player', 'fan'):
        if domain in domains:
            if domain == 'fan' and re.search(r'空气净化|新风机|air purifier', name, re.I):
                return 'purifier'
            return {'media_player': 'media', 'alarm_control_panel': 'alarm'}.get(domain, domain)
    if any(d == 'binary_sensor' and c in _ALARMS for d, c in members):
        return 'alarm'
    for kind, pattern in _APPLIANCES:
        if re.search(pattern, name, re.I):
            return kind
    if 'light' in domains:
        return 'light'
    if 'switch' in domains:
        return 'plug' if ('switch', 'outlet') in members else 'switch'
    kinds = {_CLASS_KIND.get(c) for _, c in members}
    for kind in ('lock', 'contact', 'presence', 'air', 'temperature', 'humidity', 'energy', 'water', 'sun'):
        if kind in kinds:
            return kind
    if re.search(r'水浸|漏水|烟雾|烟感|燃气报警', name):
        return 'alarm'
    if re.search(r'温湿度|温度计', name):
        return 'temperature'
    if 'battery' in kinds:
        return 'battery'
    for domain in ('select', 'number', 'input_select', 'input_number', 'sensor', 'binary_sensor'):
        if domain in domains:
            return 'sensor' if domain == 'binary_sensor' else domain.removeprefix('input_')
    if 'input_boolean' in domains:
        return 'switch'
    if 'weather' in domains:
        return 'temperature'
    if 'person' in domains:
        return 'presence'
    return 'scene'


def _index(replies: dict) -> dict:
    # Keep only display labels, never forward identifiers, serials, URLs or connection metadata.
    areas = {x['area_id']: x.get('name', '') for x in replies.get(3, [])}
    devices = {d['id']: (str(i), d) for i, d in enumerate(replies.get(2, []))}
    index = _DeviceMap()
    index.unit = (replies.get(4) or {}).get('unit_system', {}).get('temperature', '')
    for e in replies.get(1, {}).get('entities', []):
        if e.get('di') not in devices:
            continue
        key, d = devices[e['di']]
        name = str(d.get('name_by_user') or d.get('name') or d.get('model') or '未命名设备')[:80]
        area = areas.get(e.get('ai') or d.get('area_id')) or ''
        system = d.get('entry_type') == 'service' or e.get('pl') in ('backup', 'hassio')
        index[e['ei']] = ('d' + key, name, area[:64], 'ec' in e, system)
    return index


def registry(url, token, resolve):
    """Optional metadata. An older HA or proxy without WebSockets can still serve all states."""
    try:
        target = resolve(url)
        if isinstance(target, tuple) and len(target) == 3:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(asyncio.wait_for(_registry(url, token, target), timeout=9))
    except Exception:
        # No connection details or credentials in logs or admin responses.
        pass
    return {}


def _clean_entity_label(raw_text: str, device_name: str, domain: str, *, strip_prefix: bool = True) -> str:
    label = str(raw_text or '')
    if strip_prefix and device_name:
        for _ in range(2):
            if label.startswith(device_name) and (len(label) == len(device_name) or label[len(device_name)] in ' ·-*_/：:|'):
                label = label[len(device_name):].strip(' ·-*_/：:|')
            else:
                break
    label = re.split('[,，。]', label)[0].strip()
    label = re.sub(r'\s+', ' ', label)
    if label in ('开关 开关', '开关机状态', '摄像机控制 所属服务的总开关', '摄像机控制 开关'):
        label = '电源'
    elif '剩余电量百分比' in label:
        label = '电池电量'
    elif label == '门 工作状态':
        label = '门状态'
    elif label == '室内PM2.5实际值':
        label = 'PM2.5'
    elif label == '室内PM2.5等级':
        label = 'PM2.5等级'
    if label.lower() == domain or not label:
        label = _DEFAULTS.get(domain, device_name or raw_text)
    return label


def catalog(rows: list, index: dict, cfg: dict, format_entity, allowed, valid_id) -> dict[str, Any]:
    selected = set(cfg['entities'])
    groups, entities, seen, members = {}, [], set(), {}
    blocked = 0
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        eid = str(raw.get('entity_id') or '').strip().lower()
        domain = eid.split('.', 1)[0]
        if domain not in allowed or not valid_id.fullmatch(eid) or eid in seen:
            continue
        seen.add(eid)
        attrs = raw.get('attributes')
        attrs = attrs if isinstance(attrs, dict) else {}
        friendly = str(attrs.get('friendly_name') or '').strip()
        cls = str(attrs.get('device_class') or '')
        if restricted(eid, friendly, cls):
            blocked += 1
            continue
        ent = format_entity(raw, cfg['aliases'])
        if domain in ('number', 'input_number', 'select', 'input_select') and not ent['controllable']:
            blocked += 1
            continue
        fallback = _GROUP_NAMES.get(domain, '其他设备')
        key, name, area, secondary, system = index.get(eid, ('x' + fallback, fallback, '', False, True))
        groups.setdefault(key, dict(id=key, name=name, area=_area_label(area), other=system))
        members.setdefault(key, []).append((domain, cls))
        label = _clean_entity_label(friendly, name, domain, strip_prefix=key.startswith('d'))
        short = label
        common = _common(domain, friendly if not key.startswith('d') else label, eid, cls, secondary)
        if domain in ('switch','select','number','button') and re.search(
                r'摄像机控制|警戒|移动侦测|录像|录制|警报|安防|Gateway Alarming|隐私|防误删|报警设置',friendly,re.I):
            common = False
        if key.startswith('d') and domain == 'sensor' and re.search('目标温度|当前室内温度', label):
            common = not secondary
        if domain in ('camera', 'lock', 'valve', 'alarm_control_panel'):
            short = {'camera':'摄像头预览 · 点击后取图', 'lock':'门锁状态 · 只读',
                     'valve':'阀门状态 · 只读', 'alarm_control_panel':'安防状态 · 只读'}[domain]
            if not key.startswith('d'):
                short = (friendly or eid) + ' · ' + short
        item = {k: ent[k] for k in ('entity_id', 'domain', 'name', 'state_text', 'is_on', 'extra', 'controllable', 'unavailable')}
        item.update(group=key, selected=eid in selected, common=common,
                    label=(short or friendly or eid)[:80], friendly_name=friendly[:160])
        entities.append(item)
    for key, group in groups.items():
        group['kind'] = _card_kind(group['name'], members[key])
    entities.sort(key=lambda e: (not e['selected'], not e['common'], not e['controllable'], e['label']))
    return dict(entities=entities, total=len(entities), groups=list(groups.values()),
                blocked=blocked, registry=bool(index))


class DeviceIndex:
    """Registry lookup separate from state polling. A new origin/session starts with an empty map."""
    def __init__(self):
        self._lock = threading.Lock()
        self._refresh_lock = threading.Lock()
        self._scope = None
        self._map = {}
        self._until = 0.0
        self._gen = 0

    def remember(self, scope, index):
        if index:
            with self._lock:
                self._gen += 1
                self._scope, self._map = scope, index
                self._until = time.monotonic() + 1800

    def lookup(self, scope, resolve):
        with self._lock:
            if self._scope == scope and self._until > time.monotonic():
                return self._map
        with self._refresh_lock:
            with self._lock:
                if self._scope == scope and self._until > time.monotonic():
                    return self._map
                if self._scope != scope:
                    self._gen += 1
                    self._scope = scope
                    self._map = {}
                    self._until = 0.0
                my_gen = self._gen
            result = registry(*scope, resolve)
            # Do not collapse all cards on a transient registry error or overwrite a newer scope.
            with self._lock:
                if self._gen != my_gen or self._scope != scope:
                    return self._map if self._scope == scope else result
                if result or (getattr(result, 'unit', '') and not self._map):
                    self._map = result
                self._until = time.monotonic() + (1800 if result else 45)
                return self._map


def describe(rows, index, aliases):
    grouped = {}
    for e in rows:
        eid = e['entity_id']
        if e['domain'] in ('climate', 'water_heater', 'weather') and getattr(index, 'unit', '') in ('°C','°F'):
            e['attributes']['temperature_unit'] = index.unit
            e['extra'] = e.get('extra', '').replace('°C', index.unit)
        meta = index.get(eid)
        if not meta:
            continue
        key, name, area, _, system = meta
        if system or e['domain'] in ('scene', 'automation', 'script', 'input_boolean'):
            continue
        label = _clean_entity_label(e.get('friendly_name') or e['name'], name, e['domain'])
        e['device'] = dict(key=key, name=name, area=_area_label(area), label=label, alias=aliases.get(eid, ''))
        grouped.setdefault(key, []).append(e)
    for items in grouped.values():
        members = [(x['domain'], str(x['attributes'].get('device_class') or '')) for x in items]
        kind = _card_kind(items[0]['device']['name'], members)
        for x in items:
            x['device']['kind'] = kind


def _spoken_label(text):
    return re.sub(r'[\s·_\-的]', '', str(text or '').casefold())


_SPOKEN_LEVEL = {'light': '亮度', 'fan': '风速', 'cover': '开合度'}
_SPOKEN_ACTION = {'scene': ('场景', '启动'), 'script': ('脚本', '执行'), 'button': ('按钮', '按一下')}
_SPOKEN_FIRST = ('climate', 'water_heater', 'media_player', 'light', 'fan', 'vacuum',
                 'humidifier', 'cover', 'lock', 'valve', 'alarm_control_panel', 'camera')


def _class_of(e):
    kind = e.get('attributes', {}).get('device_class')
    return 'opening' if kind in ('door', 'window', 'garage_door') else kind


def _in_alarm(e):
    return e['domain'] == 'binary_sensor' and e.get('state') == 'on' and _class_of(e) in _ALARMS


def _low_battery(e):
    try:
        return (_class_of(e) == 'battery' and e['attributes'].get('unit_of_measurement') == '%' and
                0 <= float(e['state']) <= 20)
    except ValueError:
        return False


def _spoken_state(e):
    a, note = e.get('attributes') or {}, (e.get('extra') or '').replace(' · ', '，')
    if note:
        note = _SPOKEN_LEVEL.get(e['domain'], '') + note
    elif e['domain'] == 'media_player' and e.get('state') == 'playing':
        note = str(a.get('media_title') or '')[:40]
    elif e['domain'] == 'vacuum' and a.get('battery_level') is not None:
        note = f'电量{a["battery_level"]}%'
    elif e['domain'] == 'humidifier' and e.get('is_on'):
        note = '，'.join(f'{word}{a[key]}%' for word, key in (('湿度', 'current_humidity'), ('目标', 'humidity'))
                        if a.get(key) is not None)
    return e['state_text'] + ('，' + note if note else '')


def _spoken_part(e, title):
    """One reading. A label that the device name already says is left out."""
    meta, kind = e.get('device') or {}, _class_of(e)
    label = str(meta.get('alias') or meta.get('label') or '').removeprefix(title).strip()
    if _in_alarm(e):
        return (label or '传感器') + '异常'
    if kind == 'battery' or '剩余电量百分比' in label:
        label = '电量'
    elif kind == 'opening':
        label = label.removesuffix('状态')
    said = label in title and kind not in ('temperature', 'humidity') or label in ('状态', '工作状态', '开关', '电源')
    return ('' if said else label) + _spoken_state(e)


def _spoken_card(items, title='', brief=False):
    device = items[0].get('device') or {}
    title = title or device.get('name') or items[0]['name']
    if all(x.get('state') == 'unavailable' for x in items):
        return title + '离线'

    def rank(x):
        if _in_alarm(x):
            return -1
        if x['domain'] in _SPOKEN_FIRST:
            return _SPOKEN_FIRST.index(x['domain'])
        if x['domain'] in _SPOKEN_ACTION:
            return 40
        if _class_of(x) == 'battery':
            return 30
        # A side reading that is offline is told after the ones that work.
        side = x.get('unavailable') and x['domain'] == 'sensor' and _class_of(x) in (None, 'enum')
        return 35 if side and not _METRIC.search((x.get('device') or {}).get('label') or x['name']) else 20
    ordered = sorted(items, key=rank)
    best = ordered[0]
    # Name every channel of a wall switch or a double lamp. Two of four would be a wrong answer.
    channels = [x for x in ordered if x['domain'] == (best['domain'] if 0 <= rank(best) < 20 else 'switch')]
    if len(channels) > 1 and rank(best) >= 0 and channels[0]['controllable']:
        groups = [[(x.get('device') or {}).get('alias') or (x.get('device') or {}).get('label') or x['name']
                   for x in channels if bool(x.get('is_on')) is on and not x.get('unavailable')] for on in (True, False)]
        text = '，'.join('、'.join(names[:8]) + word for names, word in zip(groups, ('开着', '关着')) if names)
        return f'{title}，{text or "离线"}'
    if 0 <= rank(best) < 20:
        name = device_alias if (device_alias := (best.get('device') or {}).get('alias')) and not brief else title
        if device.get('kind') in ('hub', 'camera') and best['domain'] == 'light':
            name += '灯光'
        wanted = {'lock': ('opening', 'battery'), 'fan': ('pm25',)}.get(best['domain'], ())
        more = [x for x in ordered[1:] if _class_of(x) in wanted and not x.get('unavailable')]
        return '，'.join([name + _spoken_state(best)] + ([] if brief else [_spoken_part(x, '') for x in more[:2]]))
    parts = [_spoken_part(x, title) for i, x in enumerate(ordered)
             if not i or rank(x) < (30 if brief and not _low_battery(x) else 40)][:2 if brief else 3]
    glue = '' if parts[0].startswith(best['state_text']) else '，'
    return title + glue + '，'.join(parts)


def _spoken_overview(groups, names, room):
    """What needs a look, what is running, then the readings. A room is told in full, a whole home in short."""
    urgent, running, readings, on, idle = [], [], [], [], []
    for group in groups:
        name = names(group)
        works = [x for x in group if x.get('controllable') and x['domain'] not in _SPOKEN_ACTION]
        busy = [x for x in works if x.get('is_on')]
        if any(_in_alarm(x) or _low_battery(x) for x in group):
            urgent.append(_spoken_card(group, name, brief=True))
        elif busy and not room and not any(x['domain'] in ('climate', 'vacuum') for x in busy):
            on.append(name)
        elif busy:
            running.append(_spoken_card(group, name, brief=True))
        elif works and all(x.get('state') in ('off', 'closed') for x in works):
            idle.append(name)
        elif any(x['domain'] not in _SPOKEN_ACTION for x in group):
            kinds = {_class_of(x) for x in group} | {x['domain'] for x in group}
            order = 0 if 'temperature' in kinds else 1 if 'lock' in kinds else 2
            readings.append((order, len(readings), _spoken_card(group, name, brief=True)))
    readings = [text for *_, text in sorted(readings)]
    shown, rest = (12, 0) if room else (4, len(idle))
    lines = urgent[:4] + (readings[:shown] + running[:shown] if room else running[:shown])
    if on:
        lines.append('、'.join(on[:8]) + (f'等{len(on)}台' if len(on) > 8 else '') + '开着')
    if room and idle:
        lines.append('、'.join(idle[:8]) + (f'等{len(idle)}台' if len(idle) > 8 else '') + '关着')
    if not room:
        lines += readings[:shown]
    rest += sum(max(0, len(x) - n) for x, n in ((urgent, 4), (running, shown), (readings, shown)))
    return '；'.join(lines) + (f'；另有{rest}台可在屏上查看' if rest and lines else '')


def spoken_status(entities, query, resolve, prefix=''):
    """Group read-only spoken answers. Never use the room or product rules to dispatch commands."""
    groups = {}
    for e in entities:
        meta = e.get('device') or {}
        key = meta.get('key') or e['entity_id']
        groups.setdefault(key, []).append(e)
    norm = _spoken_label(query)

    def single():
        e, err = resolve(query, entities, require_controllable=False)
        if e is None:
            return {'ok': False, 'text': err}
        if e['domain'] in _SPOKEN_ACTION and not e.get('unavailable'):
            kind, verb = _SPOKEN_ACTION[e['domain']]
            return {'ok': True, 'text': f'{prefix}{e["name"]}是{kind}，需要时说“{verb}{e["name"]}”就行。', 'entity': e}
        return {'ok': True, 'text': f'{prefix}{e["name"]}当前{_spoken_state(e)}。', 'entity': e}

    def called(group):
        return (group[0].get('device') or {}).get('name') or group[0]['name']
    if not query:
        titles = [called(g) for g in groups.values()]

        def full(group):
            area = (group[0].get('device') or {}).get('area', '') if titles.count(called(group)) > 1 else ''
            return area + called(group)
        text = _spoken_overview(list(groups.values()), full, False)
        return {'ok': True, 'text': prefix + (text or '目前只配置了场景和按钮') + '。', 'entities': entities}
    # Keep ID, exact entity names and aliases on the original resolver.
    if not norm or any(norm == _spoken_label((e.get('device') or {}).get('alias')) or
                       norm == _spoken_label(e.get('name')) or query.casefold() == e['entity_id'] for e in entities):
        return single()
    found, room = [], []
    asked = re.sub(r'(?:里面|里|房间)?(?:全部|所有)?(?:设备|情况|状态)?$', '', norm)
    for group in groups.values():
        device = group[0].get('device') or {}
        if not device:
            continue
        area = device.get('area') or ''
        names = {device['name']}
        if device.get('kind') == 'temperature' and '温湿度' in device['name']:
            names.add('温湿度')
        places = {area, area.split(' · ')[-1]}
        if asked and asked in {_spoken_label(p) for p in places}:
            room.append(group)
        if any(norm == _spoken_label(p+n) for p in places | {''} for n in names):
            found.append(group)
            continue
        matches = []
        for e in group:
            m = e['device']
            labels = {m.get('label'), m.get('alias'), e.get('friendly_name')}
            key = e.get('attributes', {}).get('device_class')
            if key in ('temperature','humidity') and not re.search('目标|设定|target',m.get('label',''),re.I):
                labels.add('温度' if key=='temperature' else '湿度')
            if any(p and n and norm==_spoken_label(p+n) for p in places for n in labels):
                matches.append(e)
        if matches:
            found.append(matches)
    if len(found) == 1:
        items = found[0]
        result = {'ok': True, 'text': prefix + _spoken_card(items) + '。'}
        if len(items) == 1:
            result['entity'] = items[0]
        else:
            result['entities'] = items
        return result
    if found:
        return {'ok': False, 'text': '有多台同名设备，请说出完整区域和设备名称。'}
    if room:
        areas = {g[0]['device']['area'] for g in room}
        place = areas.copy().pop() if len(areas) == 1 else ''
        leaf = place.split(' · ')[-1]

        def inside(group):
            name = called(group)
            return (name.removeprefix(leaf) or name) if leaf else group[0]['device']['area'] + name
        text = re.sub(r'(^|；)温湿度(?:传感器|计)?，(?=温度|湿度)', r'\1', _spoken_overview(room, inside, True))
        return {'ok': True, 'text': f'{prefix}{place + "：" if place else ""}{text}。', 'entities': [e for g in room for e in g]}
    return single()


def extra_service(ent, act, value, connected):
    """Only expose named, advertised capabilities to the tablet. Never take a raw service or target."""
    attrs = ent.get('attributes') or {}
    dom = ent['domain']
    if ent.get('unavailable') or not connected:
        raise ValueError('设备未连接，请刷新后重试')
    if act in ('set_fan_mode', 'set_swing_mode'):
        key = act[4:]
        allowed = attrs.get(key + 's')
        if dom != 'climate' or not isinstance(allowed, list) or not isinstance(value, str) or not value or len(value) > 64:
            raise ValueError('当前空调不支持这个档位')
        if ent.get('state') == 'off':
            raise ValueError('请先开启空调')
        synonym_groups = (
            {'auto', '自动'},
            {'low', '低风', '低', '低速'},
            {'medium', 'middle', 'mid', '中风', '中', '中速'},
            {'high', '高风', '高', '高速'},
            {'silent', 'quiet', '静音'},
            {'diffuse', '柔风'},
            {'turbo', 'strong', '强劲', '强力'},
            {'off', '关闭', '关'},
            {'on', '开启', '开'},
            {'vertical', '上下', '上下摆风'},
            {'horizontal', '左右', '左右摆风'},
            {'both', '上下左右', '双向', '全向'},
        )
        chosen = value if value in allowed else None
        if chosen is None:
            v_low = value.strip().lower()
            chosen = next((a for a in allowed if str(a).strip().lower() == v_low), None)
        if chosen is None:
            v_low = value.strip().lower()
            group = next((g for g in synonym_groups if v_low in g), None)
            if group:
                chosen = next((a for a in allowed if str(a).strip().lower() in group), None)
        if chosen is None:
            raise ValueError(f'当前空调不支持这个档位，可选：{"、".join(str(x) for x in allowed[:8])}')
        return act, {key: chosen}, '已调整风速' if key == 'fan_mode' else '已调整摆风'
    if act == 'set_humidity':
        lo, hi = attrs.get('min_humidity'), attrs.get('max_humidity')
        lo = max(0, lo) if type(lo) in (int, float) else (30 if dom == 'climate' else 0)
        hi = min(100, hi) if type(hi) in (int, float) else (99 if dom == 'climate' else 100)
        if dom == 'climate':
            flags = attrs.get('supported_features')
            if not (type(flags) is int and flags & 4):
                raise ValueError('该空调不支持调节湿度')
            if ent.get('state') == 'off':
                raise ValueError('请先开启空调')
        elif dom != 'humidifier':
            raise ValueError('该设备不支持调节湿度')
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError('目标湿度超出设备范围')
        return act, {'humidity': value}, '已调整湿度'
    if act in ('volume_up', 'volume_down', 'media_play_pause'):
        features = attrs.get('supported_features')
        bit = (1024 | 4) if act.startswith('volume_') else (1 if ent.get('state') == 'playing' else 16384)
        if dom != 'media_player' or type(features) is not int or not features & bit or ent.get('state') == 'off':
            raise ValueError('未提供此媒体控制')
        return act, {}, '已发送媒体控制'
    raise ValueError('此操作不受支持')

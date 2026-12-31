"""Capability checks for the View HA panel. Only allow explicit, typed HA requests."""
from __future__ import annotations

import datetime as dt
import math
import re
import time
import urllib.parse

import thinksmart_ha_catalog as catalog

VALUE_DOMAINS = frozenset(('number', 'input_number', 'select', 'input_select'))
DISPLAY_ONLY = frozenset(('lock', 'camera', 'valve', 'alarm_control_panel'))
# Each operation binds a domain, service, payload field, type and optional feature flags.
# Neither the service name nor a caller-provided target list is forwarded to HA.
RULES = {
    'light_kelvin': ('light', 'turn_on', 'color_temp_kelvin', 'kelvin', 0),
    'light_rgb': ('light', 'turn_on', 'rgb_color', 'rgb', 0),
    'light_effect': ('light', 'turn_on', 'effect', 'effect_list', 4),
    'cover_position': ('cover', 'set_cover_position', 'position', 'percent', 4),
    'cover_tilt': ('cover', 'set_cover_tilt_position', 'tilt_position', 'percent', 128),
    'climate_range': ('climate', 'set_temperature', '', 'range', 2),
    'climate_preset': ('climate', 'set_preset_mode', 'preset_mode', 'preset_modes', 16),
    'climate_swing_h': ('climate', 'set_swing_horizontal_mode', 'swing_horizontal_mode', 'swing_horizontal_modes', 512),
    'climate_humidity': ('climate', 'set_humidity', 'humidity', 'humidity_level', 4),
    'fan_oscillate': ('fan', 'oscillate', 'oscillating', 'bool', 2),
    'fan_direction': ('fan', 'set_direction', 'direction', 'direction_list', 4),
    'fan_preset': ('fan', 'set_preset_mode', 'preset_mode', 'preset_modes', 8),
    'media_source': ('media_player', 'select_source', 'source', 'source_list', 2048),
    'media_sound': ('media_player', 'select_sound_mode', 'sound_mode', 'sound_mode_list', 65536),
    'media_seek': ('media_player', 'media_seek', 'seek_position', 'seconds', 2),
    'media_volume': ('media_player', 'volume_set', 'volume_level', 'volume', 4),
    'media_mute': ('media_player', 'volume_mute', 'is_volume_muted', 'bool', 8),
    'media_next': ('media_player', 'media_next_track', '', 'key', 32),
    'media_previous': ('media_player', 'media_previous_track', '', 'key', 16),
    'media_shuffle': ('media_player', 'shuffle_set', 'shuffle', 'bool', 32768),
    'media_repeat': ('media_player', 'repeat_set', 'repeat', 'repeat_list', 262144),
    'vacuum_power': ('vacuum', 'set_fan_speed', 'fan_speed', 'fan_speed_list', 32),
    'vacuum_area': ('vacuum', 'clean_area', 'cleaning_area_id', 'area', 16384),
    'heater_mode': ('water_heater', 'set_operation_mode', 'operation_mode', 'operation_list', 2),
    'humidifier_mode': ('humidifier', 'set_mode', 'mode', 'available_modes', 1),
    'select_value': ('select', 'select_option', 'option', 'options', 0),
    'input_select_value': ('input_select', 'select_option', 'option', 'options', 0),
    'number_value': ('number', 'set_value', 'value', 'number', 0),
    'input_number_value': ('input_number', 'set_value', 'value', 'number', 0),
}
SERVICES = {}
for _dom, _svc, *_rest in RULES.values():
    SERVICES.setdefault(_dom, set()).add(_svc)

_LISTS = {'effect_list', 'preset_modes', 'swing_horizontal_modes', 'source_list',
          'sound_mode_list', 'fan_speed_list', 'operation_list', 'available_modes',
          'options', 'supported_color_modes'}
_NUMS = {'min_color_temp_kelvin', 'max_color_temp_kelvin', 'color_temp_kelvin',
         'min_mireds', 'max_mireds', 'color_temp', 'target_temp_high', 'target_temp_low',
         'current_tilt_position', 'media_position', 'media_duration', 'min', 'max', 'step'}
_TEXT = {'color_mode', 'effect', 'preset_mode', 'swing_horizontal_mode', 'direction', 'source',
         'sound_mode', 'media_position_updated_at', 'fan_speed', 'operation_mode', 'mode',
         'state_class', 'temperature_unit', 'repeat', 'media_artist', 'hvac_action'}
_SENSITIVE = re.compile(r'警戒|警报|报警|安防|布撤防|防误删|录像|录制|隐私|移动侦测|摄像机控制|'
                        r'门禁|童锁|防盗|电机转速|马达转速|滤芯寿命|服务器下发|配置|配网|'
                        r'(?<![a-z0-9])(?:alarming|alarm|record|recording|surveillance|privacy|'
                        r'camera|security|locking|doorlock|lock|arm|armed|siren|valve|tamper|accidental)(?![a-z0-9])|'
                        r'开锁|解锁|解防|撤防|布防|开门|配对|密[码钥]|令牌|凭据|校准|重置|升级固件|'
                        r'(?<![a-z0-9])(unlock|disarm|passcode|password|pin|secret|token|'
                        r'keypad|calibration|pairing|factory|firmware)(?![a-z0-9])', re.I)


def num(v):
    return type(v) in (float, int) and -1e12 < v < 1e12 and math.isfinite(v)


def option_ok(x):
    return (isinstance(x, str) and 0 < len(x) <= 128 and not re.search(r'[\x00-\x1f]', x)
            and not _SENSITIVE.search(x) and not catalog.restricted('select.option', x)
            and '://' not in x)


def restricted_value(eid, name):
    return bool(_SENSITIVE.search(f'{eid} {name}'))


def fields(domain, attrs):
    """Project simple attributes only, never tokens, pictures, streams, URLs or service data."""
    if domain in DISPLAY_ONLY:
        return {}
    out = {k: attrs[k] for k in _NUMS if num(attrs.get(k))}
    for k in _TEXT:
        if isinstance(attrs.get(k), str):
            out[k] = attrs[k][:128]
    for k in ('oscillating', 'shuffle'):
        if type(attrs.get(k)) is bool:
            out[k] = attrs[k]
    for k in _LISTS:
        values = attrs.get(k)
        if isinstance(values, (list, tuple)):
            out[k] = list(dict.fromkeys(x for x in values[:256] if option_ok(x)))
    if domain == 'light':
        for target, source in (('min_color_temp_kelvin', 'max_mireds'),
                               ('max_color_temp_kelvin', 'min_mireds'), ('color_temp_kelvin', 'color_temp')):
            if target not in out and out.get(source, 0) > 0:
                out[target] = round(1_000_000 / out[source])
        rgb = attrs.get('rgb_color')
        if isinstance(rgb, (list, tuple)) and len(rgb) == 3 and all(type(x) is int and 0 <= x <= 255 for x in rgb):
            out['rgb_color'] = list(rgb)
    return out


def bounds(a, water=False):
    low, high = a.get('min_temp'), a.get('max_temp')
    unit = a.get('temperature_unit')
    f = unit == '°F' or (not unit and not water and num(high) and high > 45)
    limits = ((50, 185) if f else (10, 85)) if water else ((41, 100) if f else (5, 38))
    fallback = ((50, 149) if f else (10, 65)) if water else ((61, 90) if f else (16, 32))
    lo = max(limits[0], low if num(low) else fallback[0])
    hi = min(limits[1], high if num(high) else fallback[1])
    if lo > hi:
        return fallback
    return lo, hi


def choices(a, kind):
    if kind == 'direction_list':
        return ['forward', 'reverse']
    if kind == 'repeat_list':
        return ['off', 'one', 'all']
    return a[kind] if isinstance(a.get(kind), list) else []


def available(domain, a):
    flags = a.get('supported_features')
    modes = set(x for x in a.get('supported_color_modes', []) if isinstance(x, str))
    out = []
    for op, (dom, _, field, kind, flag) in RULES.items():
        if dom != domain:
            continue
        if flag and not (type(flags) is int and flags & flag):
            # Some integrations supply a preset list without flags. Never infer a switch.
            if flags is not None or kind not in _LISTS or not choices(a, kind):
                continue
        if kind in _LISTS and not choices(a, kind):
            continue
        if kind == 'kelvin' and ('color_temp' not in modes or
                                 not 0 < a.get('min_color_temp_kelvin', 0) < a.get('max_color_temp_kelvin', 0) <= 65535):
            continue
        if kind == 'rgb' and not modes.intersection({'hs', 'xy', 'rgb', 'rgbw', 'rgbww'}):
            continue
        if kind == 'range' and not (num(a.get('target_temp_low')) and num(a.get('target_temp_high'))):
            continue
        if kind == 'number' and not (num(a.get('min')) and num(a.get('max')) and a['min'] < a['max']
                                     and num(a.get('step', 1)) and a.get('step', 1) > 0):
            continue
        if kind == 'seconds' and not 0 < a.get('media_duration', 0) <= 864000:
            continue
        if kind == 'bool' and type(a.get(field)) is not bool and op != 'fan_oscillate':
            continue
        out.append(op)
    return out


def service(ent, op, value, connected, area_lookup):
    dom, svc, field, kind, _ = RULES[op]
    a = ent.get('attributes') or {}
    if not connected or ent.get('unavailable') or not ent.get('controllable'):
        raise ValueError('设备未连接，请刷新后重试')
    if dom != ent['domain'] or op not in available(dom, a):
        raise ValueError('设备未提供此功能')
    if ent.get('state') == 'off' and dom in ('climate', 'media_player', 'fan', 'humidifier'):
        raise ValueError('请先开启设备')
    if dom in VALUE_DOMAINS and restricted_value(ent['entity_id'], ent.get('friendly_name', '')):
        raise ValueError('此设置不支持从屏幕更改')
    if kind == 'key':
        if value is not None:
            raise ValueError('此操作不接受参数')
        return svc, {}
    if kind == 'area':
        if not isinstance(value, str) or value not in area_lookup():
            raise ValueError('房间未映射，请在 HA 中检查扫地机的区域')
        return svc, {field: [value]}
    if kind == 'range':
        lo, hi = bounds(a)
        step = a.get('target_temp_step', 1)
        if not (isinstance(value, list) and len(value) == 2 and all(num(x) for x in value)
                and lo <= value[0] < value[1] <= hi and num(step) and step > 0
                and all(on_step(x, lo, step) for x in value)):
            raise ValueError('温控区间无效，请检查上下限和步长')
        return svc, dict(target_temp_low=value[0], target_temp_high=value[1])
    if kind == 'rgb':
        valid = isinstance(value, list) and len(value) == 3 and all(type(x) is int and 0 <= x <= 255 for x in value)
    elif kind == 'bool':
        valid = type(value) is bool
    elif kind == 'percent':
        valid = type(value) is int and 0 <= value <= 100
    elif kind == 'kelvin':
        valid = type(value) is int and math.ceil(a['min_color_temp_kelvin']) <= value <= math.floor(a['max_color_temp_kelvin'])
    elif kind == 'seconds':
        valid = num(value) and 0 <= value <= a['media_duration']
    elif kind == 'volume':
        valid = num(value) and 0 <= value <= 1
    elif kind == 'humidity_level':
        low, high = a.get('min_humidity', 30), a.get('max_humidity', 99)
        valid = (type(value) is int and num(low) and num(high) and
                 max(0, math.ceil(low)) <= value <= min(100, math.floor(high)))
    elif kind == 'number':
        valid = (num(value) and a['min'] <= value <= a['max']
                 and on_step(value, a['min'], a.get('step', 1)))
    else:
        valid = option_ok(value) and value in choices(a, kind)
    if not valid:
        raise ValueError('选项或数值超出设备允许范围')
    return svc, {field: value}


def on_step(value, low, step):
    parts = (value-low) / step
    return math.isfinite(parts) and abs(parts-round(parts)) <= 1e-6


def history(raw, eid, a, start, end):
    """Keep extrema, gaps and the time axis. Calculate deltas only for cumulative meters."""
    points = []
    for series in raw if isinstance(raw, list) else ():
        if not isinstance(series, list) or not series or not isinstance(series[0], dict):
            continue
        # HA omits entity_id from intermediate samples in minimal_response.
        if series[0].get('entity_id') != eid:
            continue
        for item in series:
            if not isinstance(item, dict) or item.get('entity_id', eid) != eid:
                continue
            try:
                at = dt.datetime.fromisoformat(item['last_changed'].replace('Z', '+00:00')).timestamp()
            except (AttributeError, KeyError, ValueError, TypeError, OverflowError):
                continue
            if at > end + 5:
                continue
            try:
                val = float(item.get('state'))
            except (ValueError, TypeError, OverflowError):
                val = None
            points.append((max(start, min(at, end)), val if num(val) else None))
        break
    points.sort(key=lambda x: x[0])
    valid = [v for _, v in points if v is not None]
    if not valid:
        raise ValueError('暂无数值记录，请检查 HA 的历史记录设置')
    result = dict(min=min(valid), max=max(valid), start=int(start), end=int(end))
    if len(valid) > 1 and a.get('device_class') in {'energy', 'gas', 'water', 'volume'}:
        if a.get('state_class') == 'total_increasing':
            # Track high-water mark so small downward sensor jitter neither adds noise nor double-counts recovery.
            total = 0.0
            prev = valid[0]
            for y in valid[1:]:
                if y >= prev:
                    total += (y - prev)
                    prev = y
                elif prev > 0 and (prev - y) <= max(0.5, prev * 0.1):
                    continue
                else:
                    total += max(0.0, y)
                    prev = y
            result['delta'] = round(total, 6)
        elif a.get('state_class') == 'total':
            result['delta'] = round(valid[-1]-valid[0], 6)
    if a.get('device_class') == 'power' and a.get('unit_of_measurement') in ('W','kW'):
        intervals = [(max(0, t2-t1), value) for (t1,value),(t2,_) in
                     zip(points, points[1:]+[(end, None)]) if value is not None]
        if intervals and all(value >= 0 for _,value in intervals) and any(dt_s for dt_s,_ in intervals):
            watt_seconds = sum(duration*value for duration,value in intervals)
            result['kwh'] = round(watt_seconds / (3600 if a['unit_of_measurement'] == 'kW' else 3600000), 5)
    # Bound chart and DOM size even when the sensor reports every few seconds.
    buckets = {}
    for ts, v in points:
        buckets.setdefault(int((ts-start)*120/(end-start)), []).append((int(ts), v))
    line = []
    for block in buckets.values():
        indices = [j for j, (_, val) in enumerate(block) if val is not None]
        keep = {0, len(block)-1}
        if indices:
            keep.update((min(indices, key=lambda j: block[j][1]), max(indices, key=lambda j: block[j][1])))
        if len(indices) < len(block):
            keep.add(next(j for j, (_, x) in enumerate(block) if x is None))
        line.extend(block[j] for j in sorted(keep))
    result['points'] = line
    return result


def image_bytes(raw, mime):
    # HA may return an upstream error page instead of an image. Never expose HTML or SVG.
    mime = mime.partition(';')[0].strip().lower()
    if ((mime == 'image/jpeg' and raw.startswith(b'\xff\xd8\xff'))
            or (mime == 'image/png' and raw.startswith(b'\x89PNG\r\n\x1a\n'))
            or (mime == 'image/webp' and raw[:4] == b'RIFF' and raw[8:12] == b'WEBP')):
        return raw, mime
    raise ValueError('摄像头未返回可显示的图片')


def inspect_data(client, cfg, data, current, resolve):
    eid, kind = data.get('entity_id'), data.get('kind')
    if not isinstance(eid, str) or eid not in cfg['entities'] or not current():
        raise ValueError('该功能未在本屏启用')
    status = client.get_cached_status(cfg)
    ent = next((r for r in status.get('entities', []) if r['entity_id'] == eid), None)
    if not ent or ent.get('missing') or not status.get('connected') or status.get('stale'):
        raise ValueError('请先刷新设备状态')
    dom = ent['domain']
    a = ent.get('attributes') or {}
    url, token = cfg['url'], cfg['token']
    if kind == 'history' and dom == 'sensor':
        hours = data.get('hours', 24)
        if type(hours) is not int or hours not in (6, 24, 168):
            raise ValueError('不支持的时间范围')
        end = int(time.time())
        start = end - 3600*hours
        stamp = dt.datetime.fromtimestamp(start, dt.timezone.utc).isoformat()
        sig_only = '1' if hours >= 168 else '0'
        path = '/api/history/period/' + urllib.parse.quote(stamp, safe=':') + '?' + urllib.parse.urlencode({
            'filter_entity_id': eid, 'minimal_response': '1', 'no_attributes': '1', 'significant_changes_only': sig_only})
        result = history(client._http_json(url, token, path, max_bytes=3*1024*1024, timeout=9), eid, a, start, end)
    elif kind == 'camera' and dom == 'camera' and ent['state'] not in ('unavailable', 'off'):
        result = client._http_json(url, token, '/api/camera_proxy/'+eid, image=True, timeout=7, max_bytes=3*1024*1024)
    elif kind == 'areas' and dom == 'vacuum' and 'vacuum_area' in available(dom, a):
        result = {'areas': catalog.vacuum_areas(url, token, resolve, eid)}
    else:
        raise ValueError('设备未提供此功能')
    if not current():
        raise ValueError('本屏设置已变更')
    return result


def register(app, client, load, enabled, revision, resolve, io_runner, body_of):
    from aiohttp import web
    import asyncio
    slots = asyncio.Semaphore(2)
    video_slot = asyncio.Lock()
    preview = None
    headers = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'}

    async def inspect_view(request):
        nonlocal preview
        # These local detail requests have no admin, intercom or voice forwarding route.
        if (request.headers.get('X-TS-HA-View') != '1'
                or request.headers.get('Origin') != 'http://' + request.host
                or request.host not in ('localhost:8095', '127.0.0.1:8095')
                or not enabled()):
            raise web.HTTPForbidden()
        data = await body_of(request, 2048)
        sid = data.get('preview')
        if data.get('kind') == 'stop_video':
            if preview and sid == preview[0] and sid:
                preview[1].set()
            return web.Response(status=204, headers=headers)
        if data.get('kind') in ('video', 'mjpeg', 'camera'):
            from thinksmart_ha_video import screen_visible
            if not screen_visible():
                return web.json_response({'error': '预览已暂停'}, headers=headers, status=403)
        base_rev = revision()
        cfg = load()

        def current():
            return bool(enabled() and base_rev and base_rev == revision() and cfg == load())
        if data.get('kind') in ('video', 'mjpeg'):
            from thinksmart_ha_video import allowed, relay
            eid = data.get('entity_id')
            if not current() or not allowed(client, cfg, eid):
                return web.json_response({'error': '请检查摄像头状态和选择'}, headers=headers, status=403)
            if sid is not None and (not isinstance(sid, str) or not re.fullmatch('[0-9a-f]{32}', sid)):
                raise web.HTTPBadRequest()
            # WebKit can keep reading a streaming POST even after JS aborts it.
            # The newest local selection owns the player. Late stops match only their own attempt.
            if preview:
                preview[1].set()
            mine = preview = (sid, asyncio.Event())
            try:
                async with video_slot:
                    if mine[1].is_set() or not current():
                        return web.Response(status=204, headers=headers)
                    return await relay(request, cfg, eid, data['kind'], resolve,
                                       lambda: enabled() and base_rev == revision(), mine[1])
            finally:
                if preview is mine:
                    preview = None
        if slots.locked():
            return web.json_response({'error': '正在读取其他设备，请稍后重试'}, headers=headers, status=429)
        try:
            async with slots:
                result = await io_runner(lambda: inspect_data(client, cfg, data, current, resolve))
            if isinstance(result, tuple):
                return web.Response(body=result[0], content_type=result[1], headers=headers)
            return web.json_response({'ok': True, **result}, headers=headers)
        except ValueError as exc:
            return web.json_response({'error': str(exc)[:96]}, status=400, headers=headers)
        except TimeoutError:
            return web.json_response({'error': '读取超时，请缩小时间范围或稍后重试'}, status=504, headers=headers)
        except (RuntimeError, OSError) as exc:
            msg = str(exc)
            if getattr(exc, 'status_code', 0) == 504 or '超时' in msg:
                return web.json_response({'error': '读取超时，请缩小时间范围或稍后重试'}, status=504, headers=headers)
            if '过大' in msg:
                err = '历史数据点过多，请改看 6 小时或 24 小时'
            elif '401' in msg or '403' in msg or '令牌' in msg:
                err = 'HA 访问令牌或权限不足，请检查连接设置'
            else:
                err = '暂时无法读取，请检查 HA 权限及设备连接'
            return web.json_response({'error': err}, status=502, headers=headers)

    app.router.add_post('/api/home/ha/inspect', inspect_view)


# One wording for every reading. The screen, the web admin and the voice answers all show
# state_text; the raw number stays in `state` for controls and history.
_TIME_UNITS = {'min': '分钟', 'h': '小时', 's': '秒', 'd': '天'}
_BINARY_WORDS = {
    'smoke': ('检测到烟雾', '正常'), 'moisture': ('检测到水浸', '正常'), 'gas': ('检测到气体', '正常'),
    'carbon_monoxide': ('一氧化碳报警', '正常'), 'heat': ('过热', '正常'), 'tamper': ('防拆报警', '正常'),
    'safety': ('异常', '正常'), 'problem': ('异常', '正常'), 'battery': ('低电量', '正常'),
    'connectivity': ('已连接', '已断开'), 'opening': ('已打开', '已关闭'), 'occupancy': ('有人', '无人'),
    'presence': ('在家', '离家'), 'motion': ('有移动', '无移动'), 'lock': ('未锁定', '已锁定'),
    'running': ('运行中', '已停止'), 'plug': ('已插入', '已拔出'), 'vibration': ('有振动', '无振动'),
}


def _plain(number: float) -> str:
    text = f'{number:.6f}'.rstrip('0').rstrip('.')
    return '0' if text in ('', '-0') else text


def short_number(value: object, unit: str = '', kind: str = '') -> str | None:
    """Round a reading for display. None means that the value is not a plain number."""
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    size = abs(number)
    if unit in ('°C', '°F', '℃', '℉'):
        digits = 1
    elif unit == '%':
        digits = 0 if size >= 10 or kind in ('humidity', 'battery') else 1
    elif unit == 'W':
        digits = 0 if size >= 100 else 1
    elif unit in ('kWh', 'Wh'):
        digits = 1 if size >= 100 else 2
    else:
        digits = 2
    rounded = round(number, digits)
    # A small but real reading must not turn into a plain zero.
    return _plain(rounded if rounded or not number else float(f'{number:.2g}'))


def reading(domain: str, state: str, unit: str, kind: object = '') -> str:
    text = None
    kind = kind if isinstance(kind, str) else ''
    if domain == 'sensor' and (unit or kind):  # A bare number may be a version or a code.
        text = short_number(state, unit, kind)
    elif domain in ('number', 'input_number'):
        try:
            number = float(state)
            text = _plain(number) if math.isfinite(number) else None
        except ValueError:
            pass
    return (state if text is None else text) + _TIME_UNITS.get(unit, unit)


def binary_word(kind: object, on: bool) -> str:
    key = 'opening' if kind in ('door', 'window', 'garage_door') else kind
    words = _BINARY_WORDS.get(key) if isinstance(key, str) else None
    return words[0 if on else 1] if words else ''


_WEATHER_WORDS = {
    'sunny': '晴', 'clear-night': '晴', 'partlycloudy': '多云', 'cloudy': '阴', 'fog': '雾', 'hail': '冰雹',
    'lightning': '雷电', 'lightning-rainy': '雷阵雨', 'rainy': '雨', 'pouring': '大雨', 'snowy': '雪',
    'snowy-rainy': '雨夹雪', 'windy': '大风', 'windy-variant': '大风', 'exceptional': '天气异常',
}


def state_text(domain: str, state: str, attrs: dict, words: dict[str, str]) -> str:
    """The word for a state, in the terms of its own kind: an automation is enabled, not switched on."""
    low = state.lower()
    if low != 'unavailable':
        if domain in ('scene', 'button', 'script'):
            return {'scene': '场景', 'button': '按钮'}.get(domain) or ('运行中' if low == 'on' else '脚本')
        if low != 'unknown':
            if domain == 'sensor' or domain in VALUE_DOMAINS:
                return reading(domain, state, str(attrs.get('unit_of_measurement') or '').strip()[:12],
                               attrs.get('device_class'))
            if domain == 'automation' and low in ('on', 'off'):
                return '已启用' if low == 'on' else '已停用'
            if domain == 'weather':
                return _WEATHER_WORDS.get(low, state)
            if domain == 'binary_sensor' and low in ('on', 'off'):
                return binary_word(attrs.get('device_class'), low == 'on') or words[low]
    return words.get(low, state)


def short_note(domain: str, state: str, attrs: dict) -> str:
    """The second half of a status line: target and measured temperature, or a level in percent."""
    low = state.lower()
    if domain in ('climate', 'water_heater'):
        unit = '°F' if attrs.get('temperature_unit') == '°F' else '°C'
        target = short_number(attrs.get('temperature'), unit) if low != 'off' else None
        now = short_number(attrs.get('current_temperature'), unit)
        return ' · '.join(([f'设定 {target}{unit}'] if target else []) +
                          ([f'{"水温" if domain == "water_heater" else "室内"} {now}{unit}'] if now else []))
    key = {'light': 'brightness', 'fan': 'percentage', 'cover': 'current_position'}.get(domain)
    value = attrs.get(key) if key and (low == 'on' or domain == 'cover') else None
    if not num(value):
        return ''
    return f'{max(1, min(100, round(value * 100 / 255))) if domain == "light" else round(value)}%'


def changed_at(raw: object) -> int:
    """Seconds since 1970 of the last change of state, 0 when Home Assistant did not say."""
    try:
        return int(dt.datetime.fromisoformat(str(raw)).timestamp())
    except (ValueError, OverflowError, OSError):
        return 0

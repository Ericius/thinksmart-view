"""Home Assistant voice control MCP tools for thinksmart-client."""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from . import plugins as _plugins

HOME_HA_VOICE_URL = 'http://127.0.0.1:8095/api/home/ha/voice'
HA_CONFIG_PATH = Path(os.environ.get('THINKSMART_HA_CONFIG', '/var/lib/thinksmart-home/ha.json'))
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_NAMES_CACHE: dict[str, object] = {'path': '', 'sig': None, 'all': (), 'ctrl': (), 'total': 0, 'ctrl_total': 0}
_LABEL_STRIP_RE = re.compile(r'[\x00-\x1f\x7f【】\[\]<>#`]+')
_VOICE_CTRL_DOMAINS = frozenset({
    'light', 'switch', 'fan', 'climate', 'cover', 'scene', 'script',
    'input_boolean', 'media_player', 'vacuum', 'humidifier', 'water_heater', 'automation', 'button',
})

HA_TOOLS = [
    {
        'name': 'self.home_assistant.status',
        'description': '查询 Home Assistant 智能家居设备的开关、温度或传感器状态（可传 target 查单个设备，不传则查全部已配置设备）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'target': {'type': 'string', 'description': '可选：设备中文名或 entity_id，如 客厅灯、卧室空调'},
            },
        },
    },
    {
        'name': 'self.home_assistant.control',
        'description': '控制 Home Assistant 已配置的智能家居设备（灯、插座、风扇、空调、窗帘、扫地机、场景、按钮、自动化等）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'target': {'type': 'string', 'description': '必填：设备名称或 entity_id，如 客厅灯、书桌台灯、回家场景'},
                'action': {
                    'type': 'string',
                    'enum': [
                        'turn_on', 'turn_off', 'toggle', 'set_temperature', 'set_brightness', 'set_hvac_mode',
                        'set_percentage', 'set_fan_mode', 'set_swing_mode', 'set_humidity',
                        'volume_up', 'volume_down', 'media_play_pause',
                        'activate', 'press', 'trigger', 'stop', 'pause',
                    ],
                    'description': '控制动作：turn_on打开/turn_off关闭/toggle切换/set_temperature调温/set_brightness调亮度/set_hvac_mode切模式/set_percentage调风速/set_fan_mode空调风速/set_swing_mode摆风/set_humidity调湿度/volume_up音量加/volume_down音量减/media_play_pause播放暂停/activate启动场景/press按下按钮/trigger触发自动化/stop停止/pause暂停',
                },
                'temperature': {'type': 'number', 'minimum': 5, 'maximum': 85, 'description': '可选：空调/热水器目标温度（摄氏度）'},
                'brightness_pct': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'description': '可选：灯光亮度百分比（1-100）'},
                'percentage': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'description': '可选：风扇风速百分比（1-100）'},
                'humidity': {'type': 'integer', 'minimum': 0, 'maximum': 100, 'description': '可选：加湿器目标湿度百分比（0-100）'},
                'option': {'type': 'string', 'description': '可选：空调风速或摆风档位名称（如 auto/low/medium/high/vertical/both）'},
                'hvac_mode': {
                    'type': 'string',
                    'enum': ['cool', 'heat', 'heat_cool', 'auto', 'dry', 'fan_only', 'off'],
                    'description': '可选：空调运行模式',
                },
            },
            'required': ['target', 'action'],
        },
    },
]

HA_TOOL_NAMES = frozenset(t['name'] for t in HA_TOOLS)


def _clean_label(raw: object, *, limit: int = 32) -> str:
    s = _LABEL_STRIP_RE.sub(' ', str(raw or ''))
    return ' '.join(s.split())[:limit]


def _configured_entity_labels(path: Path | None = None, *, controllable_only: bool = False) -> tuple[tuple[str, ...], int]:
    """Read sanitized configured entity labels from local ha.json (inode+mtime cached, zero network I/O)."""
    p = path or HA_CONFIG_PATH
    p_str = str(p)
    try:
        st = p.lstat()
        sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        _NAMES_CACHE.update({'path': p_str, 'sig': None, 'all': (), 'ctrl': (), 'total': 0, 'ctrl_total': 0})
        return (), 0
    if _NAMES_CACHE['path'] == p_str and _NAMES_CACHE['sig'] == sig:
        key = 'ctrl' if controllable_only else 'all'
        tkey = 'ctrl_total' if controllable_only else 'total'
        return tuple(_NAMES_CACHE[key]), int(_NAMES_CACHE[tkey])  # type: ignore[arg-type]
    all_names: list[str] = []
    ctrl_names: list[str] = []
    total = 0
    ctrl_total = 0
    try:
        if not p.is_symlink():
            raw = json.loads(p.read_text(encoding='utf-8'))
            if isinstance(raw, dict) and str(raw.get('url') or '').strip() and str(raw.get('token') or '').strip():
                aliases = raw.get('aliases') if isinstance(raw.get('aliases'), dict) else {}
                ents = raw.get('entities') if isinstance(raw.get('entities'), list) else []
                valid_eids = [str(e or '').strip().lower() for e in ents if str(e or '').strip()]
                total = len(valid_eids)
                for s_eid in valid_eids:
                    alias = _clean_label(aliases.get(s_eid) or '', limit=32)
                    label = alias or _clean_label(s_eid, limit=80)
                    if not label:
                        continue
                    if len(all_names) < 32:
                        all_names.append(label)
                    if s_eid.split('.', 1)[0] in _VOICE_CTRL_DOMAINS:
                        ctrl_total += 1
                        if len(ctrl_names) < 32:
                            ctrl_names.append(label)
    except Exception:
        all_names, ctrl_names, total, ctrl_total = [], [], 0, 0
    _NAMES_CACHE.update({
        'path': p_str, 'sig': sig,
        'all': tuple(all_names), 'ctrl': tuple(ctrl_names),
        'total': total, 'ctrl_total': ctrl_total,
    })
    return (tuple(ctrl_names), ctrl_total) if controllable_only else (tuple(all_names), total)


def with_ha_entities(tool: dict, path: Path | None = None) -> dict:
    """Annotate HA MCP tool descriptions with configured entity names so the LLM picks exact targets."""
    if not isinstance(tool, dict) or tool.get('name') not in HA_TOOL_NAMES:
        return tool
    ctrl_only = tool.get('name') == 'self.home_assistant.control'
    labels, total = _configured_entity_labels(path, controllable_only=ctrl_only)
    if not labels:
        return tool
    suffix = f'等共 {total} 个设备' if total > len(labels) else ''
    out = dict(tool)
    out['description'] = f"{out.get('description', '')} 当前已配置设备：{'、'.join(labels)}{suffix}。"
    return out


def _call_home_voice(payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        HOME_HA_VOICE_URL,
        data=data,
        headers={'Content-Type': 'application/json', 'X-TS-Internal': '1'},
        method='POST',
    )
    try:
        with _NO_PROXY_OPENER.open(req, timeout=18.0) as resp:
            body = json.loads(resp.read(262144).decode('utf-8'))
            if isinstance(body, dict) and body.get('text'):
                return str(body['text'])
            return '已完成智能家居操作。' if (isinstance(body, dict) and body.get('ok')) else '智能家居操作失败。'
    except urllib.error.HTTPError as exc:
        try:
            err_body = json.loads(exc.read(8192).decode('utf-8'))
            if isinstance(err_body, dict) and (err_body.get('text') or err_body.get('error')):
                return str(err_body.get('text') or err_body.get('error'))
        except Exception:
            pass
        return f'智能家居服务返回错误（HTTP {exc.code}）。'
    except Exception:
        return '暂时无法连接到主页智能家居服务，请稍后再试。'


async def dispatch_ha_tool(name: str, args: dict) -> str:
    if not _plugins.is_plugin_enabled('home_assistant'):
        return 'Home Assistant 智能家居插件尚未开启，请先在「设置 → 内容与服务 → 智能家居」中打开。'
    if name == 'self.home_assistant.status':
        payload = {'op': 'status', 'target': str(args.get('target') or '').strip()}
    elif name == 'self.home_assistant.control':
        payload = {
            'op': 'control',
            'target': str(args.get('target') or args.get('entity_id') or '').strip(),
            'action': str(args.get('action') or 'toggle').strip(),
        }
        def _coerce_int(v: object) -> object:
            if isinstance(v, bool):
                return v
            try:
                f = float(str(v).strip()) if isinstance(v, str) else float(v)  # type: ignore[arg-type]
                if math.isfinite(f):
                    return int(round(f))
            except (TypeError, ValueError, OverflowError):
                pass
            return v

        if args.get('temperature') is not None:
            payload['temperature'] = args['temperature']
        if args.get('brightness_pct') is not None:
            payload['brightness_pct'] = args['brightness_pct']
        if args.get('hvac_mode') is not None:
            payload['hvac_mode'] = args['hvac_mode']
        if args.get('percentage') is not None:
            payload['percentage'] = _coerce_int(args['percentage'])
        if args.get('humidity') is not None:
            payload['option'] = _coerce_int(args['humidity'])
        elif args.get('option') is not None:
            opt_val = args['option']
            if payload['action'] == 'set_humidity' and not isinstance(opt_val, bool):
                opt_val = _coerce_int(opt_val)
            payload['option'] = opt_val
    else:
        raise ValueError(f'未知智能家居工具: {name}')
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _call_home_voice, payload)

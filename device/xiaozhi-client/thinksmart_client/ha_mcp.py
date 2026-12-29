"""Home Assistant voice control MCP tools for thinksmart-client."""
from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from . import plugins as _plugins

HOME_HA_VOICE_URL = 'http://127.0.0.1:8095/api/home/ha/voice'
HA_CONFIG_PATH = Path(os.environ.get('THINKSMART_HA_CONFIG', '/var/lib/thinksmart-home/ha.json'))
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_NAMES_CACHE: dict[str, object] = {'path': '', 'sig': None, 'names': ()}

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
        'description': '控制 Home Assistant 已配置的智能家居设备（灯、插座、风扇、空调、窗帘、扫地机、场景、按钮等）。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'target': {'type': 'string', 'description': '必填：设备名称或 entity_id，如 客厅灯、书桌台灯、回家场景'},
                'action': {
                    'type': 'string',
                    'enum': ['turn_on', 'turn_off', 'toggle', 'set_temperature', 'set_brightness', 'set_hvac_mode', 'activate', 'press', 'stop', 'pause'],
                    'description': '控制动作：turn_on打开/turn_off关闭/toggle切换/set_temperature调温/set_brightness调亮度/set_hvac_mode切模式/activate启动场景/press按下按钮/stop停止/pause暂停',
                },
                'temperature': {'type': 'number', 'minimum': 10, 'maximum': 65, 'description': '可选：空调/热水器目标温度（摄氏度）'},
                'brightness_pct': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'description': '可选：灯光亮度百分比（1-100）'},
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


def _configured_entity_labels(path: Path | None = None) -> tuple[str, ...]:
    """Read configured entity labels from local ha.json (mtime-cached, zero network I/O)."""
    p = path or HA_CONFIG_PATH
    p_str = str(p)
    try:
        st = p.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        _NAMES_CACHE.update({'path': p_str, 'sig': None, 'names': ()})
        return ()
    if _NAMES_CACHE['path'] == p_str and _NAMES_CACHE['sig'] == sig:
        return tuple(_NAMES_CACHE['names'])  # type: ignore[arg-type]
    names: list[str] = []
    try:
        if not p.is_symlink():
            raw = json.loads(p.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                aliases = raw.get('aliases') if isinstance(raw.get('aliases'), dict) else {}
                for eid in (raw.get('entities') or [])[:16]:
                    s_eid = str(eid or '').strip().lower()
                    if not s_eid:
                        continue
                    label = str(aliases.get(s_eid) or '').strip()
                    names.append(label or s_eid)
    except Exception:
        names = []
    res = tuple(names)
    _NAMES_CACHE.update({'path': p_str, 'sig': sig, 'names': res})
    return res


def with_ha_entities(tool: dict, path: Path | None = None) -> dict:
    """Annotate HA MCP tool descriptions with configured entity names so the LLM picks exact targets."""
    if not isinstance(tool, dict) or tool.get('name') not in HA_TOOL_NAMES:
        return tool
    labels = _configured_entity_labels(path)
    if not labels:
        return tool
    out = dict(tool)
    out['description'] = f"{out.get('description', '')} 当前已配置设备：{'、'.join(labels)}。"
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
        with _NO_PROXY_OPENER.open(req, timeout=8.0) as resp:
            body = json.loads(resp.read(65536).decode('utf-8'))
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
        return 'Home Assistant 智能家居插件尚未开启，请先在「设置 → 功能开关」中打开。'
    if name == 'self.home_assistant.status':
        payload = {'op': 'status', 'target': str(args.get('target') or '').strip()}
    elif name == 'self.home_assistant.control':
        payload = {
            'op': 'control',
            'target': str(args.get('target') or args.get('entity_id') or '').strip(),
            'action': str(args.get('action') or 'toggle').strip(),
        }
        if args.get('temperature') is not None:
            payload['temperature'] = args['temperature']
        if args.get('brightness_pct') is not None:
            payload['brightness_pct'] = args['brightness_pct']
        if args.get('hvac_mode') is not None:
            payload['hvac_mode'] = args['hvac_mode']
    else:
        raise ValueError(f'未知智能家居工具: {name}')
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _call_home_voice, payload)

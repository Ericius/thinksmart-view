"""Home Assistant minimal quick-control engine & HTTP route registrars for ThinkSmart View.

Adapted in part from ThinkSmart HomeView (https://github.com/eskimokk/thinksmart-homeview,
MIT License, Copyright (c) 2026 ThinkSmart HomeView Contributors).
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import functools
import http.client
import ipaddress
import json
import math
import os
import re
import socket
import ssl
import stat
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import thinksmart_ha_catalog as catalog
import thinksmart_ha_features as features

HA_CONFIG_FILENAME = 'ha.json'
CACHE_TTL_SEC = 15.0
MAX_ENTITIES = 128
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_DISCOVER_BYTES = 16 * 1024 * 1024
HTTP_TIMEOUT_SEC = 5.0
_POST_CTRL_DELAY_SEC = 0.22
_POST_CTRL_RETRY_SEC = 0.28

ENTITY_ID_RE = re.compile(r'^[a-z0-9_]{1,40}\.[a-z0-9_]{1,214}$')
IDENT_RE = re.compile(r'^[a-z0-9_]{1,48}$')
_ALIAS_STRIP_RE = re.compile(r'[\x00-\x1f\x7f【】\[\]<>#`]+')
_NON_CANONICAL_IPV4_RE = re.compile(r'^(?:0x[0-9a-f]+|\d+)$')

CONTROLLABLE_DOMAINS = features.VALUE_DOMAINS | frozenset({
    'light', 'switch', 'fan', 'climate', 'cover', 'scene', 'script',
    'input_boolean', 'media_player', 'vacuum', 'humidifier',
    'water_heater', 'automation', 'button',
})
READABLE_DOMAINS = CONTROLLABLE_DOMAINS | frozenset({
    'sensor', 'binary_sensor', 'weather', 'person',
})
PANEL_DOMAINS = READABLE_DOMAINS | features.DISPLAY_ONLY
_STATELESS_DOMAINS = frozenset({'scene', 'button', 'script'})

ALLOWED_SERVICES: dict[str, frozenset[str]] = {
    'light': frozenset({'turn_on', 'turn_off', 'toggle'}),
    'switch': frozenset({'turn_on', 'turn_off', 'toggle'}),
    'fan': frozenset({'turn_on', 'turn_off', 'toggle', 'set_percentage'}),
    'climate': frozenset({'turn_on', 'turn_off', 'set_temperature', 'set_hvac_mode', 'set_fan_mode', 'set_swing_mode'}),
    'cover': frozenset({'open_cover', 'close_cover', 'stop_cover', 'toggle'}),
    'scene': frozenset({'turn_on'}),
    'script': frozenset({'turn_on', 'turn_off', 'toggle'}),
    'input_boolean': frozenset({'turn_on', 'turn_off', 'toggle'}),
    'media_player': frozenset({'turn_on', 'turn_off', 'toggle', 'media_play_pause', 'media_pause', 'media_stop', 'volume_up', 'volume_down'}),
    'vacuum': frozenset({'start', 'pause', 'stop', 'return_to_base'}),
    'humidifier': frozenset({'turn_on', 'turn_off', 'toggle', 'set_humidity'}),
    'water_heater': frozenset({'turn_on', 'turn_off', 'set_temperature'}),
    'automation': frozenset({'turn_on', 'turn_off', 'toggle', 'trigger'}),
    'button': frozenset({'press'}),
}

for _domain, _services in features.SERVICES.items():
    ALLOWED_SERVICES[_domain] = ALLOWED_SERVICES.get(_domain, frozenset()) | frozenset(_services)

ALLOWED_HVAC_MODES = frozenset({'off', 'heat', 'cool', 'heat_cool', 'auto', 'dry', 'fan_only'})

_STATE_CN = {
    'locked': '已上锁', 'unlocked': '未上锁', 'unlocking': '开锁中', 'locking': '上锁中', 'jammed': '锁舌卡住',
    'armed_away': '离家布防', 'disarmed': '已撤防', 'armed_home': '居家布防', 'triggered': '已报警',
    'armed_vacation': '度假布防', 'armed_custom_bypass': '自定义布防',
    'arming': '布防中', 'pending': '延时触发', 'disarming': '撤防中',
    'streaming': '传输中', 'recording': '录像中', 'armed_night': '夜间布防',
    'on': '已开启', 'off': '已关闭', 'open': '已打开', 'closed': '已关闭',
    'opening': '正在打开', 'closing': '正在关闭', 'playing': '播放中',
    'paused': '已暂停', 'idle': '空闲', 'standby': '待机',
    'cool': '制冷', 'heat': '制热', 'auto': '自动', 'dry': '除湿',
    'fan_only': '送风', 'heat_cool': '冷暖自动', 'cleaning': '清扫中',
    'docked': '已回充', 'returning': '回充中', 'error': '异常', 'home': '在家',
    'not_home': '离家', 'unavailable': '离线', 'unknown': '未知',
    'eco': '节能', 'electric': '电加热', 'performance': '高效',
    'high_demand': '强力', 'heat_pump': '热泵', 'gas': '燃气',
}

_ACTIVE_STATES = frozenset({
    'on', 'open', 'opening', 'playing', 'cleaning',
    'cool', 'heat', 'auto', 'dry', 'fan_only', 'heat_cool',
    'eco', 'electric', 'performance', 'high_demand', 'heat_pump', 'gas',
})

_ICON_BY_DOMAIN = {
    'light': 'light', 'switch': 'switch', 'input_boolean': 'switch',
    'fan': 'fan', 'climate': 'climate', 'water_heater': 'climate',
    'cover': 'cover', 'scene': 'scene', 'script': 'scene', 'button': 'scene',
    'automation': 'scene', 'media_player': 'media', 'vacuum': 'vacuum',
    'humidifier': 'humidifier', 'sensor': 'sensor', 'binary_sensor': 'sensor',
    'weather': 'sensor', 'person': 'sensor',
}


class _HaHttpError(RuntimeError):
    def __init__(self, msg: str, status_code: int = 0):
        super().__init__(msg)
        self.status_code = status_code


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError('Home Assistant 接口不允许重定向')


_PINNED_TARGET = threading.local()


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def connect(self):
        pin = getattr(_PINNED_TARGET, 'value', None)
        if not (pin and pin[0] == self.host and pin[1] == self.port):
            raise OSError('unexpected HA endpoint')
        self.sock = socket.create_connection((pin[2], self.port), self.timeout, self.source_address)
        if self._tunnel_host:
            self._tunnel()


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        pin = getattr(_PINNED_TARGET, 'value', None)
        if not (pin and pin[0] == self.host and pin[1] == self.port):
            raise OSError('unexpected HA endpoint')
        raw_sock = socket.create_connection((pin[2], self.port), self.timeout, self.source_address)
        try:
            if self._tunnel_host:
                self.sock = raw_sock
                self._tunnel()
                server_hostname = self._tunnel_host
            else:
                server_hostname = self.host
            self.sock = self._context.wrap_socket(raw_sock, server_hostname=server_hostname)
        except Exception:
            with contextlib.suppress(OSError):
                raw_sock.close()
            raise


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_PinnedHTTPConnection, req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self):
        super().__init__(context=ssl.create_default_context())

    def https_open(self, req):
        return self.do_open(_PinnedHTTPSConnection, req, context=self._context)


_NO_PROXY_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _PinnedHTTPHandler(),
    _PinnedHTTPSHandler(),
    _NoRedirect(),
)


def _is_forbidden_ip(ip_obj) -> bool:
    cands = [ip_obj]
    for attr in ('ipv4_mapped', 'sixtofour'):
        v = getattr(ip_obj, attr, None)
        if v is not None:
            cands.append(v)
    teredo = getattr(ip_obj, 'teredo', None)
    if isinstance(teredo, tuple):
        cands.extend(x for x in teredo if x is not None)
    for cand in cands:
        if (
            cand.is_loopback
            or cand.is_link_local
            or cand.is_multicast
            or cand.is_unspecified
            or cand.is_reserved
            or (isinstance(cand, ipaddress.IPv4Address) and cand.packed[0] == 0)
        ):
            return True
    return False


def validate_ha_url(raw_url: str) -> str:
    """Validate and normalize a Home Assistant base URL (LAN/domain allowed, loopback/metadata blocked)."""
    s = str(raw_url or '').strip()
    if not s:
        return ''
    if len(s) > 256 or any(ord(c) < 32 or ord(c) == 127 for c in s):
        raise ValueError('Home Assistant 地址格式无效或过长')
    try:
        parsed = urllib.parse.urlsplit(s)
    except ValueError as exc:
        raise ValueError('Home Assistant 地址格式无效') from exc
    if parsed.scheme not in ('http', 'https'):
        raise ValueError('Home Assistant 地址必须以 http:// 或 https:// 开头')
    if parsed.username is not None or parsed.password is not None:
        raise ValueError('Home Assistant 地址不能包含用户名或密码')
    if parsed.query or parsed.fragment:
        raise ValueError('Home Assistant 地址不能包含查询参数或锚点')
    host = (parsed.hostname or '').strip().lower().rstrip('.')
    if not host or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in host) or '%' in host:
        raise ValueError('Home Assistant 地址缺少有效主机名')
    if not host.isascii():
        try:
            host = host.encode('idna').decode('ascii').lower().rstrip('.')
        except UnicodeError as exc:
            raise ValueError('Home Assistant 主机名格式无效') from exc
    if not host or host in ('localhost', 'ip6-localhost', 'ip6-loopback') or host.endswith('.localhost'):
        raise ValueError('不允许连接本机回环地址作为 Home Assistant 服务')
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_forbidden_ip(ip_obj):
            raise ValueError('不允许连接回环、链路本地或无效 IP 地址')
        host = ip_obj.compressed
    else:
        # Reject non-canonical IPv4 forms such as 127.1, 0x7f000001, 2130706433, 0177.0.0.1
        last_lbl = host.rsplit('.', 1)[-1]
        if _NON_CANONICAL_IPV4_RE.fullmatch(last_lbl):
            raise ValueError('不允许使用非标准数字 IP 地址')
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError('Home Assistant 端口号无效') from exc
    if port is not None and not (1 <= port <= 65535):
        raise ValueError('Home Assistant 端口号超出范围')
    path = (parsed.path or '').rstrip('/')
    if path:
        raise ValueError('请仅填写 Home Assistant 根地址（例如 http://192.168.1.10:8123）')
    host_fmt = f'[{host}]' if ':' in host else host
    port_fmt = f':{port}' if port is not None else ''
    return f'{parsed.scheme}://{host_fmt}{port_fmt}'


def _check_resolved_host_safe(url: str) -> tuple[str, int, str] | None:
    """Resolve host once, verify all IPs are non-forbidden, and return `(orig_host, port, pinned_ip)`."""
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or '').strip()
    if not host or '%' in host:
        raise ValueError('Home Assistant 主机名无效')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    try:
        ip_lit = ipaddress.ip_address(host)
    except ValueError:
        ip_lit = None
    if ip_lit is not None:
        if _is_forbidden_ip(ip_lit):
            raise ValueError('不允许连接受限本机地址')
        return (host, port, ip_lit.compressed)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise RuntimeError(f'无法解析 Home Assistant 主机地址：{exc}') from None
    if not infos:
        raise RuntimeError('无法解析 Home Assistant 主机地址')
    pinned_ip = ''
    saw_v6_ll = False
    for info in infos:
        addr = info[4][0].split('%', 1)[0]
        try:
            ip_obj = ipaddress.ip_address(addr)
        except ValueError:
            continue
        # mDNS hosts (e.g. homeassistant.local) commonly advertise an IPv6 fe80:: AAAA alongside LAN IPv4.
        # Skip IPv6 link-local instead of rejecting the entire host, while still blocking IPv4 169.254/16 & loopback.
        if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.is_link_local:
            saw_v6_ll = True
            continue
        if _is_forbidden_ip(ip_obj):
            raise ValueError('目标域名解析到受限本机地址，已拒绝连接')
        if not pinned_ip:
            pinned_ip = ip_obj.compressed
    if not pinned_ip:
        if saw_v6_ll:
            raise ValueError('目标域名仅解析到受限链路本地地址，已拒绝连接')
        raise RuntimeError('无法解析有效的 Home Assistant 地址')
    return (host, port, pinned_ip)


def normalize_entities(raw, *, panel=False) -> list[str]:
    """Parse and deduplicate entity_id list (from list or comma/newline text)."""
    if raw is None:
        return []
    if isinstance(raw, str):
        items = [x.strip() for x in re.split(r'[\s,，;；]+', raw) if x.strip()]
    elif isinstance(raw, (list, tuple)):
        items = [str(x or '').strip() for x in raw]
    else:
        raise ValueError('实体列表格式无效')
    out: list[str] = []
    seen: set[str] = set()
    for eid in items:
        eid_low = eid.lower()
        if not eid_low or eid_low in seen:
            continue
        if not ENTITY_ID_RE.fullmatch(eid_low):
            raise ValueError(f'无效的实体 ID：{eid[:48]}（格式如 light.living_room）')
        domain = eid_low.split('.', 1)[0]
        if domain not in (PANEL_DOMAINS if panel else READABLE_DOMAINS):
            raise ValueError(f'暂不支持的实体类型：{domain}（支持灯光、开关、空调、风扇、窗帘、场景、传感器等）')
        if catalog.restricted(eid_low):
            raise ValueError('无法将重置、格式化等维护操作添加到屏幕')
        seen.add(eid_low)
        out.append(eid_low)
        if len(out) > MAX_ENTITIES:
            raise ValueError(f'每屏最多选择 {MAX_ENTITIES} 项功能，请取消部分选择')
    return out


def _clean_alias(raw: Any) -> str:
    s = _ALIAS_STRIP_RE.sub(' ', str(raw or ''))
    return ' '.join(s.split())[:32]


def normalize_aliases(raw, allowed_entities: list[str]) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    allowed = set(allowed_entities)
    out: dict[str, str] = {}
    for k, v in raw.items():
        eid = str(k or '').strip().lower()
        name = _clean_alias(v)
        if eid in allowed and name:
            out[eid] = name
    return out


def _clean_token(raw: Any, *, strict: bool = True) -> str:
    if raw is not None and not isinstance(raw, str):
        if strict:
            raise ValueError('访问令牌格式无效')
        return ''
    t = (raw or '').strip()
    if not t:
        return ''
    if len(t) > 1024 or any(ord(ch) < 32 or ord(ch) == 127 for ch in t):
        if strict:
            raise ValueError('访问令牌格式无效')
        return ''
    return t


def _config_path(state_dir: Path) -> Path:
    return Path(state_dir) / HA_CONFIG_FILENAME


def load_config(state_dir: Path) -> dict:
    p = _config_path(state_dir)
    default = {'url': '', 'token': '', 'entities': [], 'aliases': {}}
    try:
        if p.is_symlink() or not p.is_file():
            return default
        raw = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            return default
        url = str(raw.get('url') or '').strip()
        try:
            url = validate_ha_url(url) if url else ''
        except ValueError:
            url = ''
        token = _clean_token(raw.get('token'), strict=False)
        entities: list[str] = []
        raw_ents = raw.get('entities')
        if isinstance(raw_ents, list):
            seen: set[str] = set()
            for item in raw_ents:
                eid = str(item or '').strip().lower()
                if ENTITY_ID_RE.fullmatch(eid) and eid.split('.', 1)[0] in PANEL_DOMAINS and eid not in seen:
                    seen.add(eid)
                    entities.append(eid)
                    if len(entities) >= MAX_ENTITIES:
                        break
        aliases = normalize_aliases(raw.get('aliases'), entities)
        return {'url': url, 'token': token, 'entities': entities, 'aliases': aliases}
    except Exception:
        return default


def panel_available(state_dir: Path) -> bool:
    """Read only local configuration. Never contact HA just to build the dock."""
    cfg = load_config(state_dir)
    return bool(cfg['url'] and cfg['token'] and cfg['entities'])


@functools.lru_cache(maxsize=4)
def _panel_rev(state_dir: Path, file_key: tuple) -> str:
    # Never keep credentials in this cache or expose them to the home screen.
    return str(time.monotonic_ns()) if panel_available(state_dir) else ''


def panel_revision(state_dir: Path) -> str:
    """Empty hides the launcher. A different revision invalidates the open panel."""
    try:
        st = _config_path(state_dir).lstat()
        if not stat.S_ISREG(st.st_mode):
            return ''
        return _panel_rev(state_dir, (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
    except OSError:
        return ''


def save_config(state_dir: Path, patch: dict, *, panel=False) -> dict:
    if not isinstance(patch, dict):
        raise ValueError('配置格式无效')
    cur = load_config(state_dir)
    url = cur['url']
    url_changed = False
    if 'url' in patch:
        url = validate_ha_url(str(patch.get('url') or ''))
        url_changed = (url.rstrip('/').lower() != cur['url'].rstrip('/').lower())
    token = cur['token']
    new_tok_given = False
    if patch.get('clear_token') is True:
        token = ''
    elif 'token' in patch and patch['token'] is not None:
        t_in = _clean_token(patch.get('token'), strict=True)
        if t_in:
            token = t_in
            new_tok_given = True
    # Security: never bind an old saved token to a different or empty Home Assistant URL.
    if not url or (url_changed and not new_tok_given):
        token = ''
    entities = cur['entities']
    if 'entities' in patch:
        entities = normalize_entities(patch.get('entities'), panel=panel)
    aliases = cur['aliases']
    if 'aliases' in patch:
        aliases = normalize_aliases(patch.get('aliases'), entities)
    else:
        aliases = normalize_aliases(aliases, entities)

    cfg = {'url': url, 'token': token, 'entities': entities, 'aliases': aliases}
    dst = _config_path(state_dir)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_symlink():
        raise OSError('拒绝写入符号链接配置文件')
    tmp = dst.parent / f'.{HA_CONFIG_FILENAME}.{os.getpid()}.{threading.get_ident()}.tmp'
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(tmp, flags, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            with contextlib.suppress(OSError):
                os.fsync(f.fileno())
        with contextlib.suppress(OSError):
            os.chmod(tmp, 0o600)
        os.replace(tmp, dst)
    except Exception:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return cfg


def sanitize_for_admin(cfg: dict, *, enabled: bool = False) -> dict:
    tok = str(cfg.get('token') or '')
    hint = f'••••{tok[-4:]}' if len(tok) >= 8 else ('已保存' if tok else '')
    return {
        'enabled': bool(enabled),
        'configured': bool(cfg.get('url') and tok),
        'url': str(cfg.get('url') or ''),
        'token_set': bool(tok),
        'token_hint': hint,
        'entities': list(cfg.get('entities') or []),
        'aliases': dict(cfg.get('aliases') or {}),
    }


def sanitize_for_backup(obj: dict) -> dict:
    if not isinstance(obj, dict):
        return {}
    out = dict(obj)
    if out.get('token'):
        out['token'] = ''
    return out


def restore_backup_config(parsed: dict, old_obj: dict | None, *, preserve_secrets: bool, api_error_cls=None) -> dict:
    """Validate restored HA config and prevent old token exfiltration if URL host changed."""
    def _fail(msg: str):
        raise (api_error_cls(msg, 400) if api_error_cls is not None else ValueError(msg))

    if not isinstance(parsed, dict):
        _fail('home/ha.json 格式无效')
    url_raw = str(parsed.get('url') or '').strip()
    url_clean = ''
    if url_raw:
        try:
            url_clean = validate_ha_url(url_raw)
        except ValueError as exc:
            _fail(str(exc))
    parsed['url'] = url_clean
    parsed['token'] = _clean_token(parsed.get('token'), strict=False)
    if preserve_secrets and isinstance(old_obj, dict):
        if url_clean.rstrip('/').lower() != str(old_obj.get('url') or '').rstrip('/').lower():
            parsed['token'] = ''
    raw_ents = parsed.get('entities')
    ents_clean: list[str] = []
    if isinstance(raw_ents, list):
        seen: set[str] = set()
        for item in raw_ents:
            eid = str(item or '').strip().lower()
            if (
                ENTITY_ID_RE.fullmatch(eid)
                and eid.split('.', 1)[0] in PANEL_DOMAINS
                and not catalog.restricted(eid)
                and eid not in seen
            ):
                seen.add(eid)
                ents_clean.append(eid)
                if len(ents_clean) >= MAX_ENTITIES:
                    break
    aliases_clean = normalize_aliases(parsed.get('aliases'), ents_clean)
    tok_clean = parsed['token'] if url_clean else ''
    parsed.clear()
    parsed.update({'url': url_clean, 'token': tok_clean, 'entities': ents_clean, 'aliases': aliases_clean})
    return parsed


def _finite_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _format_entity(raw_state: dict, alias_map: dict[str, str] | None = None) -> dict:
    eid = str(raw_state.get('entity_id') or '').strip().lower()
    domain = eid.split('.', 1)[0] if '.' in eid else ''
    attrs = raw_state.get('attributes') if isinstance(raw_state.get('attributes'), dict) else {}
    value = raw_state.get('state')
    state = (str(value).strip() if value is not None else '') or 'unknown'
    st_low = state.lower()
    friendly = str(attrs.get('friendly_name') or '').strip()
    alias = (alias_map or {}).get(eid) or ''
    name = (alias or friendly or eid)[:32]
    controllable = domain in CONTROLLABLE_DOMAINS and not catalog.restricted(eid, friendly, attrs.get('device_class'))
    if domain in features.VALUE_DOMAINS and features.restricted_value(eid, friendly):
        controllable = False
        state = st_low = 'unavailable'
        attrs = {}
    is_on = (
        (st_low not in ('off', 'idle', 'standby', '关闭', 'unavailable', 'unknown'))
        if domain == 'water_heater'
        else (st_low in _ACTIVE_STATES and domain not in features.VALUE_DOMAINS)
    )
    unavailable = (st_low == 'unavailable') if domain in (_STATELESS_DOMAINS | {'camera'}) else (st_low in ('unavailable', 'unknown'))

    unit = str(attrs.get('unit_of_measurement') or '').strip()[:12]
    extra = ''
    if domain in ('climate', 'water_heater'):
        cur_t = attrs.get('current_temperature')
        tgt_t = attrs.get('temperature')
        temp_unit = '°F' if attrs.get('temperature_unit') == '°F' else '°C'
        parts = []
        if tgt_t is not None and st_low != 'off':
            parts.append(f'设{tgt_t}{temp_unit}')
        if cur_t is not None:
            lbl = '水温' if domain == 'water_heater' else '室内'
            parts.append(f'{lbl}{cur_t}{temp_unit}')
        extra = ' · '.join(parts)
    elif domain == 'light' and st_low == 'on' and attrs.get('brightness') is not None:
        b_num = _finite_float(attrs.get('brightness'))
        if b_num is not None:
            pct = max(1, min(100, round(b_num * 100 / 255)))
            extra = f'{pct}%'
    elif domain == 'fan' and st_low == 'on' and attrs.get('percentage') is not None:
        extra = f"{attrs['percentage']}%"
    elif domain == 'cover' and attrs.get('current_position') is not None:
        extra = f"{attrs['current_position']}%"

    if domain in ('sensor', 'number', 'input_number', 'select', 'input_select') and st_low not in ('unavailable', 'unknown'):
        state_text = f'{state}{unit}'
    elif domain == 'scene' and st_low != 'unavailable':
        state_text = '场景'
    elif domain == 'button' and st_low != 'unavailable':
        state_text = '按钮'
    elif domain == 'script' and st_low == 'unknown':
        state_text = '脚本'
    else:
        state_text = _STATE_CN.get(st_low, state)

    safe_attrs: dict[str, object] = {}
    for k in (
        'friendly_name', 'unit_of_measurement', 'brightness', 'temperature', 'current_temperature',
        'min_temp', 'max_temp', 'target_temp_step', 'hvac_modes', 'percentage', 'current_position',
        'supported_features', 'percentage_step', 'device_class', 'humidity',
        'fan_mode', 'fan_modes', 'swing_mode', 'swing_modes', 'volume_level', 'is_volume_muted',
        'min_humidity', 'max_humidity', 'current_humidity', 'battery_level', 'media_title',
    ):
        if k in attrs and attrs[k] is not None:
            safe_attrs[k] = attrs[k]
    safe_attrs.update(features.fields(domain, attrs))
    if domain in features.DISPLAY_ONLY:
        safe_attrs = {}
    for key in ('hvac_modes', 'fan_modes', 'swing_modes'):
        if key in safe_attrs:
            values = safe_attrs[key]
            safe_attrs[key] = [x for x in values[:80] if features.option_ok(x)] if isinstance(values, list) else []
    if 'media_title' in safe_attrs:
        title = safe_attrs.pop('media_title')
        if isinstance(title, str) and '://' not in title:
            safe_attrs['media_title'] = title[:160]
    # Expose only a count to the panel. A scene can also include non-selected entities.
    if domain == 'scene' and isinstance(attrs.get('entity_id'), list):
        safe_attrs['member_count'] = len(attrs['entity_id'])
    return {
        'entity_id': eid,
        'domain': domain,
        'name': name,
        'friendly_name': friendly[:96],
        'state': state,
        'state_text': state_text[:24],
        'is_on': is_on,
        'unavailable': unavailable,
        'controllable': controllable,
        'panel_controls': features.available(domain, safe_attrs) if controllable else [],
        'icon_kind': _ICON_BY_DOMAIN.get(domain, 'switch'),
        'extra': extra[:32],
        'attributes': safe_attrs,
    }


def _norm_match_text(s: str) -> str:
    return re.sub(r'[\s_\-·.,，。！？!?:："\'「」『』（）()]+', '', str(s or '').strip().lower())


_ACTION_DOMAINS: dict[str, frozenset[str]] = {
    'set_temperature': frozenset(('climate', 'water_heater')),
    'set_hvac_mode': frozenset(('climate',)),
    'set_fan_mode': frozenset(('climate',)),
    'set_swing_mode': frozenset(('climate',)),
    'set_brightness': frozenset(('light',)),
    'set_percentage': frozenset(('fan',)),
    'set_humidity': frozenset(('humidifier', 'climate')),
    'volume_up': frozenset(('media_player',)),
    'volume_down': frozenset(('media_player',)),
    'media_play_pause': frozenset(('media_player',)),
    'press': frozenset(('button',)),
    'trigger': frozenset(('automation', 'script', 'scene', 'button')),
}
_PRIMARY_DOMAIN_RANK = (
    'climate', 'water_heater', 'media_player', 'light', 'fan', 'vacuum',
    'humidifier', 'cover', 'switch', 'input_boolean', 'scene', 'script', 'automation', 'button',
)


def _pick_same_device(cands: list[dict], action: str = '') -> dict | None:
    """If all candidates belong to the exact same physical HA device, pick the primary entity."""
    keys = {
        str((e.get('device') or {}).get('key') or '')
        for e in cands
        if isinstance(e.get('device'), dict)
    }
    if len(keys) != 1 or '' in keys:
        return None
    sub = cands
    want_doms = _ACTION_DOMAINS.get(action)
    if want_doms:
        by_act = [e for e in sub if e.get('domain') in want_doms]
        if len(by_act) == 1:
            return by_act[0]
        if by_act:
            sub = by_act
    def _rank(e: dict) -> tuple[int, int]:
        d = e.get('domain', '')
        d_idx = _PRIMARY_DOMAIN_RANK.index(d) if d in _PRIMARY_DOMAIN_RANK else 99
        return (d_idx, 1 if e.get('unavailable') else 0)
    ranked = sorted(sub, key=_rank)
    best_dom = ranked[0].get('domain')
    # Only disambiguate automatically when the top domain is strictly unique on this device (never pick gang 1 of a 2-gang switch).
    if sum(1 for e in ranked if e.get('domain') == best_dom) == 1:
        return ranked[0]
    return None


def resolve_entity(
    query: str,
    entities: list[dict],
    *,
    require_controllable: bool = False,
    action: str = '',
    from_voice: bool = False,
) -> tuple[dict | None, str]:
    """Match a user/voice device name or entity_id against configured entities."""
    q_raw = str(query or '').strip()
    if not q_raw:
        return None, '请说明要操作的设备名称。'
    pool = [
        e for e in entities
        if (not require_controllable or e.get('controllable'))
        and (not from_voice or e.get('domain') not in features.VALUE_DOMAINS)
    ]
    if not pool:
        if require_controllable and entities:
            ro, _ = resolve_entity(q_raw, entities, require_controllable=False)
            if ro is not None:
                if ro.get('domain') in features.VALUE_DOMAINS:
                    return None, f'「{ro["name"]}」需要在屏幕上调节具体数值或选项。'
                return None, f'「{ro["name"]}」是只读传感器，不能执行开关控制。'
        return None, '还没有配置可控的智能家居设备，请先在管理后台添加设备。'

    q_low = q_raw.lower()
    for e in pool:
        if e.get('entity_id') == q_low:
            return e, ''
    q_norm = _norm_match_text(q_raw)
    if not q_norm:
        return None, '设备名称无效。'
    q_variants = [q_norm]
    q_no_de = q_norm.replace('的', '')
    if q_no_de and q_no_de != q_norm:
        q_variants.append(q_no_de)

    # 1. Exact alias (`name`) takes priority over raw `friendly_name` and device area+name
    for getter in (lambda e: e.get('name', ''), lambda e: e.get('friendly_name', '')):
        exact = [e for e in pool if q_norm == _norm_match_text(getter(e))]
        if not exact and q_no_de != q_norm:
            exact = [e for e in pool if q_no_de == _norm_match_text(getter(e)).replace('的', '')]
        if len(exact) == 1:
            return exact[0], ''
        if len(exact) > 1:
            picked = _pick_same_device(exact, action)
            if picked is not None:
                return picked, ''
            names = '、'.join(e['name'] for e in exact[:5])
            return None, f'找到多个同名设备：{names}，请说明具体哪一个。'

    # 1b. Exact match against Device Registry `area + device_name` (e.g. "主卧空调" / "立式空调")
    def _dev_cands(e: dict) -> tuple[str, ...]:
        dev = e.get('device') if isinstance(e.get('device'), dict) else None
        if not dev:
            return ()
        dname = str(dev.get('name') or '')
        darea = str(dev.get('area') or '')
        leaf = darea.split(' · ')[-1] if darea else ''
        dlabel = str(dev.get('label') or '')
        vals = [dname, darea + dname, leaf + dname, leaf + dlabel, dname + dlabel]
        return tuple(_norm_match_text(v).replace('的', '') for v in vals if v)

    exact_dev = [e for e in pool if any(qv in _dev_cands(e) for qv in q_variants)]
    if len(exact_dev) == 1:
        return exact_dev[0], ''
    if len(exact_dev) > 1:
        picked = _pick_same_device(exact_dev, action)
        if picked is not None:
            return picked, ''
        names = '、'.join(e['name'] for e in exact_dev[:5])
        return None, f'匹配到多个设备：{names}，请说明要控制哪一个。'

    # 2. Fuzzy match (tolerate possessive "的", guard reverse-substring with len(c) >= 2)
    partial = []
    for e in pool:
        name_cands = (
            _norm_match_text(e.get('name', '')),
            _norm_match_text(e.get('friendly_name', '')),
            *_dev_cands(e),
        )
        eid_norm = _norm_match_text(e.get('entity_id', ''))
        cands_all = tuple(dict.fromkeys((*name_cands, *(c.replace('的', '') for c in name_cands if c))))
        if any(
            qv and c and (qv in c or (len(c) >= 2 and c in qv))
            for qv in q_variants
            for c in cands_all
        ) or (eid_norm and any(qv and qv in eid_norm for qv in q_variants)):
            partial.append(e)
    if len(partial) == 1:
        return partial[0], ''
    if len(partial) > 1:
        picked = _pick_same_device(partial, action)
        if picked is not None:
            return picked, ''
        direct = [e for e in partial if any(qv in _norm_match_text(e.get('name', '')).replace('的', '') for qv in q_variants)]
        if len(direct) == 1:
            return direct[0], ''
        if len(direct) > 1:
            picked_d = _pick_same_device(direct, action)
            if picked_d is not None:
                return picked_d, ''
        names = '、'.join(e['name'] for e in partial[:5])
        return None, f'匹配到多个设备：{names}，请说明要控制哪一个。'

    if require_controllable and len(entities) > len(pool):
        ro, _ = resolve_entity(q_raw, entities, require_controllable=False)
        if ro is not None:
            if from_voice and ro.get('domain') in features.VALUE_DOMAINS:
                return None, f'「{ro["name"]}」需要在屏幕上调节具体数值或选项。'
            if not ro.get('controllable'):
                return None, f'「{ro["name"]}」是只读传感器，不能执行开关控制。'

    avail = '、'.join(e['name'] for e in pool[:8])
    return None, f'没有找到叫「{q_raw}」的设备。已配置的设备有：{avail}。'


class HomeAssistantClient:
    """Thread-safe Home Assistant REST client with TTL caching and strict entity scoping."""

    def __init__(self, state_dir: Path, *, enabled=None, device_cards=False):
        self.state_dir = Path(state_dir)
        self._enabled = enabled
        self._devices = catalog.DeviceIndex() if device_cards else None
        self._lock = threading.Lock()
        self._cache_at = 0.0
        self._cache_cfg_sig: tuple | None = None
        self._cached_entities: list[dict] = []
        self._last_connected = False
        self._last_error = ''
        self._last_updated = 0
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=4, thread_name_prefix='ts-ha')

    def close(self) -> None:
        self._pool.shutdown(wait=False)

    def invalidate(self) -> None:
        with self._lock:
            self._cache_at = 0.0

    def get_cached_status(self, cfg: dict | None = None) -> dict:
        """Instant non-blocking status snapshot from memory (used by admin settings GET/POST)."""
        cur = cfg if isinstance(cfg, dict) else load_config(self.state_dir)
        url, token, entities, aliases = cur['url'], cur['token'], cur['entities'], cur['aliases']
        if not url or not token or not entities:
            return {'connected': False, 'stale': False, 'error': '', 'updated_at': 0, 'entities': []}
        sig = (url, token, tuple(entities), tuple(sorted(aliases.items())))
        with self._lock:
            if self._cache_cfg_sig == sig and self._cached_entities:
                return {
                    'connected': self._last_connected,
                    'stale': not self._last_connected,
                    'error': self._last_error,
                    'updated_at': self._last_updated,
                    'entities': [dict(e) for e in self._cached_entities],
                }
            if self._cached_entities and self._cache_cfg_sig and self._cache_cfg_sig[:2] == (url, token):
                by_id = {e['entity_id']: dict(e) for e in self._cached_entities}
                reordered = []
                for eid in entities:
                    if eid in by_id:
                        ent = by_id[eid]
                        ent['name'] = (aliases.get(eid) or ent.get('friendly_name') or eid)[:32]
                        reordered.append(ent)
                if reordered:
                    return {
                        'connected': self._last_connected,
                        'stale': True,
                        'error': self._last_error,
                        'updated_at': self._last_updated,
                        'entities': reordered,
                    }
        return {'connected': False, 'stale': False, 'error': '', 'updated_at': 0, 'entities': []}

    def _http_json(
        self,
        base_url: str,
        token: str,
        path: str,
        *,
        method: str = 'GET',
        payload: dict | None = None,
        timeout: float = HTTP_TIMEOUT_SEC,
        max_bytes: int = MAX_RESPONSE_BYTES,
        image: bool = False,
    ):
        pinned = _check_resolved_host_safe(base_url)
        url = f'{base_url}{path}'
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
        headers = {
            'Authorization': f'Bearer {token}',
            'Accept': 'image/jpeg,image/png,image/webp' if image else 'application/json',
        }
        if data is not None:
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        prev_pin = getattr(_PINNED_TARGET, 'value', None)
        _PINNED_TARGET.value = pinned
        try:
            with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
                raw = resp.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    raise _HaHttpError('Home Assistant 返回数据过大', 413)
                ctype = resp.headers.get('Content-Type', '') if image else ''
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise _HaHttpError('Home Assistant 令牌无效或权限不足（HTTP 401/403）', exc.code) from None
            if exc.code == 404:
                raise _HaHttpError('Home Assistant 实体或接口不存在（HTTP 404）', exc.code) from None
            raise _HaHttpError(f'Home Assistant 返回错误（HTTP {exc.code}）', exc.code) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise _HaHttpError('连接 Home Assistant 超时', 504) from None
            raise _HaHttpError(f'无法连接 Home Assistant：{exc.reason}', 0) from None
        except TimeoutError:
            raise _HaHttpError('连接 Home Assistant 超时', 504) from None
        except (http.client.HTTPException, OSError) as exc:
            raise _HaHttpError(f'连接 Home Assistant 异常：{exc}', 0) from None
        finally:
            _PINNED_TARGET.value = prev_pin
        if image:
            return features.image_bytes(raw, ctype)
        try:
            return json.loads(raw.decode('utf-8')) if raw else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise _HaHttpError('Home Assistant 返回了非 JSON 数据', 0) from None

    def _fetch_one(self, url: str, token: str, eid: str, aliases: dict[str, str]) -> dict | None:
        raw = self._http_json(url, token, f'/api/states/{urllib.parse.quote(eid, safe=".")}')
        if isinstance(raw, dict) and str(raw.get('entity_id') or '').strip().lower() == eid:
            return _format_entity(raw, aliases)
        return None

    def get_status(self, *, force: bool = False) -> dict:
        cfg = load_config(self.state_dir)
        url, token, entities, aliases = cfg['url'], cfg['token'], cfg['entities'], cfg['aliases']
        if not url or not token:
            with self._lock:
                self._cached_entities = []
                self._cache_cfg_sig = None
                self._cache_at = 0.0
                self._last_connected = False
                self._last_error = ''
            return {
                'configured': False,
                'connected': False,
                'stale': False,
                'error': '',
                'updated_at': 0,
                'entities': [],
            }
        if not entities:
            with self._lock:
                self._cached_entities = []
                self._cache_cfg_sig = None
                self._cache_at = 0.0
                self._last_connected = False
                self._last_error = ''
            return {
                'configured': True,
                'connected': True,
                'stale': False,
                'error': '',
                'updated_at': int(time.time()),
                'entities': [],
            }

        sig = (url, token, tuple(entities), tuple(sorted(aliases.items())))
        now = time.monotonic()
        with self._lock:
            if (
                not force
                and self._cache_cfg_sig == sig
                and self._cached_entities
                and (now - self._cache_at) < CACHE_TTL_SEC
            ):
                return {
                    'configured': True,
                    'connected': self._last_connected,
                    'stale': not self._last_connected,
                    'error': self._last_error,
                    'updated_at': self._last_updated,
                    'entities': [dict(e) for e in self._cached_entities],
                }

        index_job = (self._pool.submit(self._devices.lookup, (url, token), _check_resolved_host_safe)
                     if self._devices and any(x.split('.')[0] not in ('input_boolean', 'scene', 'script', 'person', 'weather', 'automation') for x in entities)
                     else None)
        fresh: list[dict] = []
        errors: list[str] = []
        ha_reachable = False
        need_per_entity = len(entities) == 1

        # Prefer a single GET /api/states call for >=2 entities (5s cap vs 40s outage stall).
        if not need_per_entity:
            try:
                raw_all = self._http_json(url, token, '/api/states', timeout=HTTP_TIMEOUT_SEC, max_bytes=MAX_DISCOVER_BYTES)
                if isinstance(raw_all, list):
                    ha_reachable = True
                    wanted = set(entities)
                    by_id: dict[str, dict] = {}
                    for raw_item in raw_all:
                        if not isinstance(raw_item, dict):
                            continue
                        rid = str(raw_item.get('entity_id') or '').strip().lower()
                        if rid in wanted:
                            by_id[rid] = _format_entity(raw_item, aliases)
                    fresh = [by_id[eid] for eid in entities if eid in by_id]
                    if not fresh:
                        errors.append('所选实体在 Home Assistant 中未找到')
                else:
                    need_per_entity = True
            except RuntimeError as exc:
                if '返回数据过大' in str(exc):
                    ha_reachable = True
                    need_per_entity = True
                else:
                    errors.append(str(exc))

        if need_per_entity:
            deadline = time.monotonic() + HTTP_TIMEOUT_SEC + 2.5
            futures = [(eid, self._pool.submit(self._fetch_one, url, token, eid, aliases)) for eid in entities]
            not_found = 0
            for idx, (_eid, fut) in enumerate(futures):
                rem = max(0.05, deadline - time.monotonic())
                try:
                    item = fut.result(timeout=rem)
                    if item:
                        ha_reachable = True
                        fresh.append(item)
                except concurrent.futures.TimeoutError:
                    for _, rem_fut in futures[idx:]:
                        rem_fut.cancel()
                    errors.append('连接 Home Assistant 超时')
                    break
                except _HaHttpError as exc:
                    if exc.status_code == 404:
                        not_found += 1
                    msg = str(exc).strip()
                    if msg:
                        errors.append(msg)
                except Exception as exc:
                    msg = str(exc).strip()
                    if msg:
                        errors.append(msg)
            if not ha_reachable and not_found == len(entities):
                with contextlib.suppress(Exception):
                    if isinstance(self._http_json(url, token, '/api/', timeout=3.0), dict):
                        ha_reachable = True

        # Retain the selected channels even if one (or all) states were omitted while HA is reachable.
        if (fresh or ha_reachable) and len(fresh) < len(entities):
            with self._lock:
                previous = {r['entity_id']: r for r in self._cached_entities} if self._cache_cfg_sig == sig else {}
            present = {r['entity_id']: r for r in fresh}
            for eid in entities:
                if eid in present:
                    continue
                # Never reuse a reading or any control capability from the old snapshot.
                prev = previous.get(eid, {})
                labels = {k:v for k,v in prev.get('attributes', {}).items() if k in ('friendly_name', 'device_class')}
                missing = _format_entity(dict(entity_id=eid, state='unavailable', attributes=labels), aliases)
                missing.update(missing=True, state_text='状态缺失', controllable=False, panel_controls=[])
                present[eid] = missing
            fresh = [present[eid] for eid in entities]

        if fresh and index_job:
            with contextlib.suppress(Exception):
                catalog.describe(fresh, index_job.result(timeout=10), aliases)
        elif index_job:
            index_job.cancel()
        first_err = next((e for e in errors if e), '')
        ts_now = int(time.time())
        with self._lock:
            if fresh:
                self._cached_entities = fresh
                self._cache_cfg_sig = sig
                self._cache_at = time.monotonic()
                self._last_connected = True
                self._last_error = first_err
                self._last_updated = ts_now
                return {
                    'configured': True,
                    'connected': True,
                    'stale': False,
                    'error': self._last_error,
                    'updated_at': ts_now,
                    'entities': [dict(e) for e in fresh],
                }
            # Total failure: keep stale cached entities for resilience if same config
            self._last_connected = False
            self._last_error = first_err or 'Home Assistant 无响应'
            self._cache_at = time.monotonic() - (CACHE_TTL_SEC - 4.0)  # retry sooner (4s)
            stale_items = [dict(e) for e in self._cached_entities] if self._cache_cfg_sig == sig else []
            return {
                'configured': True,
                'connected': False,
                'stale': bool(stale_items),
                'error': self._last_error,
                'updated_at': self._last_updated,
                'entities': stale_items,
            }

    def test_and_discover(self, *, url_override: str | None = None, token_override: str | None = None) -> dict:
        cfg = load_config(self.state_dir)
        has_url_ov = url_override is not None and bool(str(url_override).strip())
        has_tok_ov = token_override is not None and bool(str(token_override).strip())
        url = validate_ha_url(url_override) if has_url_ov else cfg['url']
        # Security: never forward saved token to a different (or newly set) URL supplied in discover request.
        if has_url_ov and not has_tok_ov and (not cfg['url'] or url.rstrip('/').lower() != cfg['url'].rstrip('/').lower()):
            raise ValueError('更改 Home Assistant 地址后请重新填写访问令牌')
        token = _clean_token(token_override, strict=True) if has_tok_ov else cfg['token']
        if not url or not token:
            raise ValueError('请先填写 Home Assistant 地址和长期访问令牌')
        ping = self._http_json(url, token, '/api/', timeout=6.0)
        try:
            raw_states = self._http_json(url, token, '/api/states', timeout=8.0, max_bytes=MAX_DISCOVER_BYTES)
        except RuntimeError as exc:
            if '返回数据过大' in str(exc):
                return {
                    'connected': True,
                    'truncated': True,
                    'message': '连接成功，但实例实体总数过大，请在下方手动填写实体 ID',
                    'total': 0,
                    'entities': [],
                }
            raise
        if not isinstance(raw_states, list):
            raw_states = []
        index = catalog.registry(url, token, _check_resolved_host_safe)
        if self._devices and (url, token) == (cfg['url'], cfg['token']):
            self._devices.remember((url, token), index)
        return {
            'connected': True,
            'message': str((ping or {}).get('message') or 'API running.'),
            **catalog.catalog(raw_states, index, cfg, _format_entity, PANEL_DOMAINS if self._devices else READABLE_DOMAINS, ENTITY_ID_RE),
        }

    def _patch_cached_entity(self, cfg: dict, new_ent: dict, *, short_ttl: bool = False) -> dict | None:
        sig = (cfg['url'], cfg['token'], tuple(cfg['entities']), tuple(sorted(cfg['aliases'].items())))
        ts_now = int(time.time())
        with self._lock:
            if self._cache_cfg_sig != sig or not self._cached_entities:
                return None
            prev = next((e for e in self._cached_entities if e['entity_id'] == new_ent['entity_id']), None)
            if not prev or prev.get('missing') or not self._last_connected:
                return None
            if 'temperature_unit' in prev.get('attributes', {}):
                unit = prev['attributes']['temperature_unit']
                new_ent['attributes']['temperature_unit'] = unit
                new_ent['extra'] = new_ent.get('extra', '').replace('°C', unit)
            if 'device' in prev:
                new_ent['device'] = prev['device']
            updated_list = [new_ent if e.get('entity_id') == new_ent['entity_id'] else e for e in self._cached_entities]
            if not any(e.get('entity_id') == new_ent['entity_id'] for e in updated_list):
                return None
            self._cached_entities = updated_list
            self._cache_at = time.monotonic() - (CACHE_TTL_SEC - 2.0) if short_ttl else time.monotonic()
            self._last_connected = True
            self._last_error = ''
            self._last_updated = ts_now
            return {
                'configured': True,
                'connected': True,
                'stale': False,
                'error': '',
                'updated_at': ts_now,
                'entities': [dict(e) for e in updated_list],
            }

    @staticmethod
    def _entity_changed(old_ent: dict, new_ent: dict) -> bool:
        if new_ent.get('state') != old_ent.get('state'):
            return True
        oa = old_ent.get('attributes') or {}
        na = new_ent.get('attributes') or {}
        return any(na.get(k) != oa.get(k) for k in (
            'temperature', 'brightness', 'percentage', 'current_position', 'current_tilt_position',
            'fan_mode', 'swing_mode', 'swing_horizontal_mode', 'humidity', 'volume_level',
            'color_temp_kelvin', 'rgb_color', 'effect', 'oscillating', 'direction', 'preset_mode',
            'target_temp_low', 'target_temp_high', 'source', 'sound_mode', 'is_volume_muted',
            'shuffle', 'repeat', 'fan_speed', 'operation_mode', 'mode',
            'media_position', 'media_title', 'media_artist',
        ))

    def control(
        self,
        *,
        entity_id: str = '',
        target: str = '',
        action: str = 'toggle',
        temperature: float | None = None,
        brightness_pct: int | None = None,
        hvac_mode: str = '',
        percentage: int | None = None,
        option: Any = None,
        from_voice: bool = False,
    ) -> dict:
        cfg = load_config(self.state_dir)
        if not cfg['url'] or not cfg['token']:
            raise ValueError('Home Assistant 尚未配置，请先在管理后台填写地址和访问令牌。')
        if not cfg['entities']:
            raise ValueError('还没有配置 Home Assistant 设备，请先在管理后台添加实体。')

        st = self.get_status(force=False)
        entities = st.get('entities') or []
        if not st.get('connected') or st.get('stale') or not entities:
            raise ValueError('无法确认设备当前状态，请刷新后重试')

        act_aliases = {
            'on': 'turn_on', 'open': 'turn_on', '打开': 'turn_on', '开启': 'turn_on', '开': 'turn_on',
            'off': 'turn_off', 'close': 'turn_off', '关闭': 'turn_off', '关掉': 'turn_off', '关': 'turn_off',
            '切换': 'toggle', '反转': 'toggle',
            'activate': 'turn_on', 'run': 'turn_on', '执行': 'turn_on', '启动': 'turn_on', 'press': 'press',
            'trigger': 'trigger', '触发': 'trigger',
            'stop': 'stop', 'stop_cover': 'stop', 'pause': 'pause', '停止': 'stop', '暂停': 'pause',
            'temp': 'set_temperature', 'temperature': 'set_temperature', '调温': 'set_temperature',
            'brightness': 'set_brightness', '亮度': 'set_brightness',
            'mode': 'set_hvac_mode', '模式': 'set_hvac_mode',
        }
        act = act_aliases.get(str(action or 'toggle').strip().lower(), str(action or 'toggle').strip().lower())

        ent, err = resolve_entity(
            entity_id or target,
            entities,
            require_controllable=True,
            action=act,
            from_voice=from_voice,
        )
        if ent is None:
            raise ValueError(err)

        eid = ent['entity_id']
        if entity_id and eid != entity_id.strip().lower():
            raise ValueError('所选设备已变更，请刷新后重试')
        if eid not in cfg['entities']:
            raise ValueError('仅允许控制已在后台配置的 Home Assistant 设备')
        domain = ent['domain']
        if catalog.restricted(eid, ent.get('friendly_name', ''), (ent.get('attributes') or {}).get('device_class')):
            raise ValueError('不能从联想屏执行设备维护操作')
        if ent.get('unavailable') or ent.get('missing'):
            raise ValueError('设备离线或状态未知，请刷新后重试')
        if domain not in CONTROLLABLE_DOMAINS:
            raise ValueError(f'「{ent["name"]}」是只读传感器，不能执行开关控制')

        if from_voice and domain == 'cover' and act != 'stop' and (ent.get('attributes') or {}).get('device_class') in ('door', 'garage', 'garage_door', 'gate'):
            raise ValueError(f'为了安全，「{ent["name"]}」不支持语音直接开关，请在屏幕上确认操作。')
        payload: dict[str, object] = {'entity_id': eid}
        service = ''
        reply_verb = '已操作'
        is_explicit_stop = act in ('turn_off', 'stop', 'pause')
        pre_turn_on = False
        hm_map = {'制冷': 'cool', '制热': 'heat', '自动': 'auto', '除湿': 'dry', '送风': 'fan_only', '冷暖自动': 'heat_cool', '关闭': 'off'}
        hm_norm = hm_map.get(str(hvac_mode or '').strip().lower(), str(hvac_mode or '').strip().lower()) if hvac_mode else ''

        if act in features.RULES:
            if not entity_id or not self._devices:
                raise ValueError('请从屏幕详情操作')
            service, fields = features.service(
                ent, act, option, st.get('connected') and not st.get('stale'),
                lambda: catalog.vacuum_areas(cfg['url'], cfg['token'], _check_resolved_host_safe, eid))
            payload.update(fields)
            reply_verb = '已发送设置'
        elif domain in features.VALUE_DOMAINS:
            raise ValueError('此设备需要指定具体数值或选项')
        elif act in ('set_fan_mode', 'set_swing_mode', 'set_humidity', 'volume_up', 'volume_down', 'media_play_pause'):
            service, fields, reply_verb = catalog.extra_service(ent, act, option, st.get('connected') and not st.get('stale'))
            payload.update(fields)
        elif act == 'turn_on' and domain == 'humidifier' and option is not None:
            service, fields, reply_verb = catalog.extra_service(ent, 'set_humidity', option, st.get('connected') and not st.get('stale'))
            payload.update(fields)
            if not ent.get('is_on'):
                pre_turn_on = True
        elif act == 'set_percentage' or (not is_explicit_stop and percentage is not None and domain == 'fan'):
            if domain != 'fan' or ent.get('unavailable'):
                raise ValueError('该设备当前不可调速')
            attrs = ent.get('attributes') or {}
            flags = attrs.get('supported_features')
            if not (type(flags) is int and flags & 1) and not (
                flags is None and _finite_float(attrs.get('percentage')) is not None
            ):
                raise ValueError('该风扇不支持调速')
            if type(percentage) is not int or not 1 <= percentage <= 100:
                raise ValueError('风速必须是 1 到 100 的整数')
            service = 'set_percentage'
            payload['percentage'] = percentage
            reply_verb = f'已将风速调至 {percentage}%'
        elif (act == 'set_hvac_mode' or hm_norm == 'off') or (not is_explicit_stop and hm_norm and temperature is None and domain == 'climate'):
            if domain != 'climate':
                raise ValueError(f'「{ent["name"]}」不支持空调模式切换')
            modes = (ent.get('attributes') or {}).get('hvac_modes')
            if hm_norm not in ALLOWED_HVAC_MODES or (isinstance(modes, list) and hm_norm not in modes):
                raise ValueError(f'不支持的空调模式：{hvac_mode}')
            service = 'set_hvac_mode'
            payload['hvac_mode'] = hm_norm
            reply_verb = f'已切换为{_STATE_CN.get(hm_norm, hm_norm)}模式'
        elif act == 'set_temperature' or (not is_explicit_stop and temperature is not None and domain in ('climate', 'water_heater')):
            if domain not in ('climate', 'water_heater'):
                raise ValueError(f'「{ent["name"]}」不支持调节温度')
            if temperature is None or isinstance(temperature, bool):
                raise ValueError('请提供目标温度')
            t_val = _finite_float(temperature)
            if t_val is None:
                raise ValueError('目标温度格式无效')
            lo_t, hi_t = features.bounds(ent.get('attributes') or {}, domain == 'water_heater')
            if not (lo_t <= t_val <= hi_t):
                raise ValueError(f'目标温度超出安全范围（{lo_t:g} 到 {hi_t:g} 度）')
            service = 'set_temperature'
            payload['temperature'] = round(t_val, 1)
            unit = (ent.get('attributes') or {}).get('temperature_unit', '°C')
            if domain == 'climate' and hm_norm:
                modes = (ent.get('attributes') or {}).get('hvac_modes')
                if hm_norm not in ALLOWED_HVAC_MODES or (isinstance(modes, list) and hm_norm not in modes):
                    raise ValueError(f'不支持的空调模式：{hvac_mode}')
                payload['hvac_mode'] = hm_norm
                reply_verb = f'已设为{_STATE_CN.get(hm_norm, hm_norm)} {payload["temperature"]}{unit}'
            else:
                if act == 'turn_on' and not ent.get('is_on'):
                    pre_turn_on = True
                reply_verb = f'已将温度设为 {payload["temperature"]}{unit}'
        elif act == 'set_brightness' or (not is_explicit_stop and brightness_pct is not None and domain == 'light'):
            if domain != 'light':
                raise ValueError(f'「{ent["name"]}」不支持调节亮度')
            if brightness_pct is None or isinstance(brightness_pct, bool):
                raise ValueError('请提供亮度百分比（1 到 100）')
            b_val = _finite_float(brightness_pct)
            if b_val is None:
                raise ValueError('亮度百分比格式无效')
            pct = max(1, min(100, int(round(b_val))))
            service = 'turn_on'
            payload['brightness_pct'] = pct
            reply_verb = f'已将亮度调至 {pct}%'
        elif domain == 'scene':
            if act not in ('turn_on', 'toggle', 'trigger'):
                raise ValueError(f'场景「{ent["name"]}」仅支持启动，不支持「{action}」')
            service, reply_verb = 'turn_on', '已启动场景'
        elif domain == 'script':
            if act in ('turn_on', 'trigger'):
                service, reply_verb = 'turn_on', '已执行脚本'
            elif act == 'turn_off':
                service, reply_verb = 'turn_off', '已停止脚本'
            elif act == 'toggle':
                service, reply_verb = 'toggle', '已切换脚本'
            else:
                raise ValueError(f'脚本「{ent["name"]}」不支持操作：{action}')
        elif domain == 'button':
            if act not in ('press', 'turn_on', 'toggle', 'trigger'):
                raise ValueError(f'按钮「{ent["name"]}」仅支持触发，不支持「{action}」')
            service, reply_verb = 'press', '已触发'
        elif domain == 'automation':
            if act == 'trigger':
                service, reply_verb = 'trigger', '已触发'
            elif act == 'turn_on':
                service, reply_verb = 'turn_on', '已开启'
            elif act == 'turn_off':
                service, reply_verb = 'turn_off', '已关闭'
            elif act == 'toggle':
                service = 'toggle'
                reply_verb = '已关闭' if ent.get('is_on') else '已开启'
            else:
                raise ValueError(f'不支持的操作：{action}')
        elif domain == 'cover':
            if act == 'turn_on':
                service, reply_verb = 'open_cover', '已打开'
            elif act == 'turn_off':
                service, reply_verb = 'close_cover', '已关闭'
            elif act in ('stop', 'pause'):
                service, reply_verb = 'stop_cover', '已停止'
            elif act == 'toggle':
                is_open = str(ent.get('state') or '').lower() in ('open', 'opening')
                service = 'close_cover' if is_open else 'open_cover'
                reply_verb = '已关闭' if is_open else '已打开'
            else:
                raise ValueError(f'窗帘不支持操作：{action}')
        elif domain == 'vacuum':
            if act == 'turn_off':
                service, reply_verb = 'return_to_base', '已安排回充'
            elif act == 'pause':
                service, reply_verb = 'pause', '已暂停'
            elif act == 'stop':
                service, reply_verb = 'stop', '已停止'
            elif act == 'turn_on':
                service, reply_verb = 'start', '已开始清扫'
            elif act == 'toggle':
                cleaning = str(ent.get('state') or '').lower() == 'cleaning'
                service = 'return_to_base' if cleaning else 'start'
                reply_verb = '已安排回充' if cleaning else '已开始清扫'
            else:
                raise ValueError(f'扫地机不支持操作：{action}')
        elif domain == 'media_player':
            if act == 'turn_on':
                service, reply_verb = 'turn_on', '已开启'
            elif act == 'turn_off':
                service, reply_verb = 'turn_off', '已关闭'
            elif act == 'pause':
                service, reply_verb = 'media_pause', '已暂停'
            elif act == 'stop':
                service, reply_verb = 'media_stop', '已停止'
            elif act == 'toggle':
                st_mp = str(ent.get('state') or '').lower()
                if st_mp in ('playing', 'paused'):
                    service = 'media_play_pause'
                    reply_verb = '已暂停' if st_mp == 'playing' else '已继续播放'
                else:
                    service = 'toggle'
                    reply_verb = '已关闭' if ent.get('is_on') else '已开启'
            else:
                raise ValueError(f'不支持的操作：{action}')
        elif domain == 'water_heater':
            if act == 'turn_off':
                service, reply_verb = 'turn_off', '已关闭'
            elif act == 'turn_on':
                service, reply_verb = 'turn_on', '已开启'
            elif act == 'toggle':
                if ent.get('is_on'):
                    service, reply_verb = 'turn_off', '已关闭'
                else:
                    service, reply_verb = 'turn_on', '已开启'
            else:
                raise ValueError(f'不支持的操作：{action}')
        elif domain == 'climate':
            if act in ('turn_off', 'stop'):
                service, reply_verb = 'turn_off', '已关闭'
            elif act == 'turn_on':
                service, reply_verb = 'turn_on', '已开启'
            elif act == 'toggle':
                is_off = str(ent.get('state') or '').lower() == 'off'
                service = 'turn_on' if is_off else 'turn_off'
                reply_verb = '已开启' if is_off else '已关闭'
            else:
                raise ValueError(f'空调不支持操作：{action}')
        else:
            if act == 'turn_on':
                service, reply_verb = 'turn_on', '已开启'
            elif act == 'turn_off':
                service, reply_verb = 'turn_off', '已关闭'
            elif act == 'toggle':
                service = 'toggle'
                reply_verb = '已关闭' if ent.get('is_on') else '已开启'
            else:
                raise ValueError(f'不支持的操作：{action}')

        if not IDENT_RE.fullmatch(service) or service not in ALLOWED_SERVICES.get(domain, frozenset()):
            raise ValueError(f'设备类型 {domain} 不支持服务 {service}')

        def check_current():
            # A status lookup can take seconds. Recheck permission before sending a command.
            if self._enabled is not None and not self._enabled():
                raise ValueError('智能家居已关闭')
            if load_config(self.state_dir) != cfg:
                raise ValueError('智能家居配置已更改，请刷新后重试')

        check_current()
        if pre_turn_on:
            try:
                self._http_json(cfg['url'], cfg['token'], f'/api/services/{domain}/turn_on', method='POST', payload={'entity_id': eid}, timeout=6.0)
            except _HaHttpError as pre_exc:
                if domain == 'climate' and pre_exc.status_code in (400, 404, 500):
                    raw_modes = (ent.get('attributes') or {}).get('hvac_modes')
                    modes = [str(m).lower() for m in raw_modes] if isinstance(raw_modes, list) else []
                    pick = next((m for m in ('auto', 'cool', 'heat', 'heat_cool', 'fan_only', 'dry') if m in modes), '')
                    if pick:
                        self._http_json(cfg['url'], cfg['token'], '/api/services/climate/set_hvac_mode', method='POST', payload={'entity_id': eid, 'hvac_mode': pick}, timeout=6.0)
                elif domain == 'water_heater' and pre_exc.status_code in (400, 404, 500):
                    raw_ops = (ent.get('attributes') or {}).get('operation_list')
                    ops = [str(x) for x in raw_ops] if isinstance(raw_ops, list) else []
                    off_words = {'off', 'standby', 'idle', '关闭'}
                    pick = next((x for x in ops if x.lower() in ('eco', 'gas', 'electric', 'heat_pump', 'performance', 'normal', 'standard')), '') or next((x for x in ops if x.lower() not in off_words), '')
                    if pick:
                        self._http_json(cfg['url'], cfg['token'], '/api/services/water_heater/set_operation_mode', method='POST', payload={'entity_id': eid, 'operation_mode': pick}, timeout=6.0)
                else:
                    raise
            check_current()
        try:
            svc_resp = self._http_json(cfg['url'], cfg['token'], f'/api/services/{domain}/{service}', method='POST', payload=payload, timeout=6.0)
        except _HaHttpError as exc:
            # Only fall back to set_hvac_mode on service-unsupported HTTP errors (never on 401/403/timeout/network).
            if domain == 'climate' and service in ('turn_on', 'turn_off') and exc.status_code in (400, 404, 500):
                raw_modes = (ent.get('attributes') or {}).get('hvac_modes')
                modes = [str(m).lower() for m in raw_modes] if isinstance(raw_modes, list) else []
                if service == 'turn_off':
                    pick = 'off' if 'off' in modes else ''
                else:
                    pick = next((m for m in ('auto', 'cool', 'heat', 'heat_cool', 'fan_only', 'dry') if m in modes), '')
                    if not pick:
                        pick = next((m for m in modes if m in ALLOWED_HVAC_MODES and m != 'off'), '')
                if pick:
                    check_current()
                    svc_resp = self._http_json(
                        cfg['url'], cfg['token'], '/api/services/climate/set_hvac_mode',
                        method='POST', payload={'entity_id': eid, 'hvac_mode': pick}, timeout=6.0,
                    )
                    reply_verb = '已关闭' if pick == 'off' else f'已开启（{_STATE_CN.get(pick, pick)}）'
                else:
                    raise
            elif domain == 'water_heater' and service in ('turn_on', 'turn_off') and exc.status_code in (400, 404, 500):
                raw_ops = (ent.get('attributes') or {}).get('operation_list')
                ops = [str(x) for x in raw_ops] if isinstance(raw_ops, list) else []
                off_words = {'off', 'standby', 'idle', '关闭'}
                if service == 'turn_off':
                    pick = next((x for x in ops if x.lower() == 'off'), '') or next((x for x in ops if x.lower() in off_words), '')
                    if not pick:
                        raise ValueError('该热水器不支持直接关闭，请切换运行模式') from None
                else:
                    pick = next((x for x in ops if x.lower() in ('eco', 'gas', 'electric', 'heat_pump', 'performance', 'normal', 'standard')), '')
                    if not pick:
                        pick = next((x for x in ops if x.lower() not in off_words), '')
                if pick:
                    check_current()
                    svc_resp = self._http_json(
                        cfg['url'], cfg['token'], '/api/services/water_heater/set_operation_mode',
                        method='POST', payload={'entity_id': eid, 'operation_mode': pick}, timeout=6.0,
                    )
                    reply_verb = '已关闭' if pick.lower() in off_words else f'已开启（{_STATE_CN.get(pick.lower(), pick)}）'
                else:
                    raise
            else:
                raise

        # Prefer fast single-entity refresh + in-place cache patch; tolerate async Zigbee/MQTT state updates.
        new_ent = None
        side_ents: list[dict] = []
        cfg_set = set(cfg['entities'])
        if isinstance(svc_resp, list):
            for st_obj in svc_resp:
                if not isinstance(st_obj, dict):
                    continue
                rid = str(st_obj.get('entity_id') or '').strip().lower()
                if rid == eid:
                    new_ent = _format_entity(st_obj, cfg['aliases'])
                elif rid in cfg_set:
                    side_ents.append(_format_entity(st_obj, cfg['aliases']))
        if new_ent is None:
            if domain not in _STATELESS_DOMAINS and _POST_CTRL_DELAY_SEC > 0:
                time.sleep(_POST_CTRL_DELAY_SEC)
            with contextlib.suppress(Exception):
                new_ent = self._fetch_one(cfg['url'], cfg['token'], eid, cfg['aliases'])
            if (
                new_ent is not None
                and domain not in _STATELESS_DOMAINS
                and not self._entity_changed(ent, new_ent)
                and _POST_CTRL_RETRY_SEC > 0
            ):
                time.sleep(_POST_CTRL_RETRY_SEC)
                with contextlib.suppress(Exception):
                    retry_ent = self._fetch_one(cfg['url'], cfg['token'], eid, cfg['aliases'])
                    if retry_ent is not None:
                        new_ent = retry_ent

        affects_others = domain in (_STATELESS_DOMAINS | {'automation'})
        state_changed = new_ent is not None and self._entity_changed(ent, new_ent)
        for se in side_ents:
            self._patch_cached_entity(cfg, se, short_ttl=affects_others)
        updated = self._patch_cached_entity(cfg, new_ent, short_ttl=(affects_others or not state_changed)) if new_ent is not None else None
        if updated is None:
            self.invalidate()
            updated = self.get_status(force=True)
            if new_ent is None:
                new_ent = next((e for e in (updated.get('entities') or []) if e.get('entity_id') == eid), ent)

        if service == 'toggle' and new_ent is not ent and not new_ent.get('unavailable'):
            if new_ent.get('is_on') != ent.get('is_on'):
                reply_verb = '已开启' if new_ent.get('is_on') else '已关闭'
        msg = f'{reply_verb}「{new_ent["name"]}」。'
        return {
            'entity': new_ent,
            'message': msg,
            'status': updated,
        }


def register_home_routes(app: Any, *, state_dir: Path, plg_on, internal_check, body_of, io_runner, static_file) -> HomeAssistantClient:
    """Attach all Home Assistant static assets & API routes onto thinksmart-home."""
    from aiohttp import web
    def _enabled() -> bool:
        try:
            return bool(plg_on('home_assistant'))
        except Exception:
            return False

    ha = HomeAssistantClient(state_dir, enabled=_enabled, device_cards=True)

    async def _cleanup(_app):
        ha.close()

    app.on_cleanup.append(_cleanup)

    async def get_status(request):
        en = _enabled()
        rev = panel_revision(state_dir) if en else ''
        headers = {'Cache-Control': 'no-store'}
        if en and request.query.get('summary') == '1':
            return web.json_response({'ok': True, 'enabled': True, 'configured': bool(rev)}, headers=headers)
        if rev:
            force = request.query.get('force') == '1'
            st = await io_runner(lambda: ha.get_status(force=force))
            # A slow reply for a previous server or selection must never reopen its controls.
            en = _enabled()
            if en and panel_revision(state_dir) == rev:
                return web.json_response({'ok': True, 'enabled': True, **st}, headers=headers)
        return web.json_response(
            {'ok': True, 'enabled': en, 'configured': False, 'connected': False, 'entities': []},
            headers=headers,
        )

    async def post_call(request):
        if not _enabled():
            return web.json_response({'ok': False, 'disabled': True, 'error': 'Home Assistant 插件未开启'}, status=409)
        data = await body_of(request, 4096)
        try:
            res = await io_runner(lambda: ha.control(
                entity_id=str(data.get('entity_id') or ''),
                target=str(data.get('target') or ''),
                action=str(data.get('action') or 'toggle'),
                percentage=data.get('percentage'),
                option=data.get('option'),
                temperature=data.get('temperature'),
                brightness_pct=data.get('brightness_pct'),
                hvac_mode=str(data.get('hvac_mode') or ''),
            ))
            return web.json_response({'ok': True, **res}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=502)

    async def handle_settings(request):
        internal_check(request)
        if request.method == 'POST':
            data = await body_of(request, 131072)
            try:
                cfg = await io_runner(lambda: save_config(state_dir, data, panel=True))
                ha.invalidate()
            except ValueError as exc:
                return web.json_response({'ok': False, 'error': str(exc)}, status=400)
            except OSError:
                return web.json_response({'ok': False, 'error': '保存 Home Assistant 配置失败'}, status=500)
        else:
            cfg = await io_runner(lambda: load_config(state_dir))
        en = _enabled()
        if en and request.method == 'GET' and request.query.get('refresh') == '1' and cfg['url'] and cfg['token'] and cfg['entities']:
            st = await io_runner(lambda: ha.get_status(force=True))
        else:
            st = ha.get_cached_status(cfg) if en else {'connected': False, 'entities': [], 'error': ''}
        return web.json_response(
            {'ok': True, **sanitize_for_admin(cfg, enabled=en), 'status': st},
            headers={'Cache-Control': 'no-store'},
        )

    async def post_discover(request):
        internal_check(request)
        data = await body_of(request, 8192)
        try:
            res = await io_runner(lambda: ha.test_and_discover(
                url_override=data.get('url'),
                token_override=data.get('token'),
            ))
            return web.json_response({'ok': True, **res}, headers={'Cache-Control': 'no-store'})
        except ValueError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=400)
        except RuntimeError as exc:
            return web.json_response({'ok': False, 'error': str(exc)}, status=502)

    async def post_voice(request):
        internal_check(request)
        if not _enabled():
            return web.json_response({'ok': False, 'text': '请先在管理后台「设置 → 内容与服务 → 智能家居」中开启 Home Assistant。'})
        data = await body_of(request, 4096)
        if str(data.get('action', '')).strip().lower() in features.RULES:
            return web.json_response({'ok': False, 'text': '请从屏幕详情操作'})
        op = str(data.get('op') or 'status').strip().lower()
        if op == 'status':
            st = await io_runner(lambda: ha.get_status(force=True))
            if not st.get('configured'):
                return web.json_response({'ok': False, 'text': 'Home Assistant 还没有配置地址和访问令牌，请先在手机管理后台完成配置。'})
            ents = st.get('entities') or []
            if not st.get('connected') and not ents:
                return web.json_response({'ok': False, 'text': st.get('error') or '暂时无法连接到 Home Assistant，请检查局域网连接或服务地址。'})
            if not ents:
                return web.json_response({'ok': True, 'text': 'Home Assistant 已连接，但还没有在后台选择要控制的设备。'})
            stale_pfx = '（离线缓存）' if st.get('stale') else ''
            q = str(data.get('target') or '').strip()
            spoken = catalog.spoken_status(ents, q, resolve_entity, stale_pfx)
            return web.json_response({'ok': bool(spoken.get('ok')), 'text': str(spoken.get('text') or '')})
        if op != 'control':
            return web.json_response({'ok': False, 'text': f'不支持的智能家居操作：{op}'})
        try:
            res = await io_runner(lambda: ha.control(
                entity_id=str(data.get('entity_id') or ''),
                target=str(data.get('target') or ''),
                action=str(data.get('action') or 'toggle'),
                temperature=data.get('temperature'),
                brightness_pct=data.get('brightness_pct'),
                hvac_mode=str(data.get('hvac_mode') or ''),
                percentage=data.get('percentage'),
                option=data.get('option'),
                from_voice=True,
            ))
            return web.json_response({'ok': True, 'text': res['message']})
        except (ValueError, RuntimeError) as exc:
            return web.json_response({'ok': False, 'text': str(exc)})

    async def preflight(_request):
        return web.Response(status=204)

    features.register(app, ha, lambda: load_config(state_dir), _enabled, lambda: panel_revision(state_dir),
                      _check_resolved_host_safe, io_runner, body_of)
    for asset in ('ha_recipes.js', 'ha_features.js', 'ha_cards.js', 'ha_panel.js',
                  'ha_features.css', 'ha_cards.css', 'ha_panel.css'):
        app.router.add_get('/' + asset, static_file(asset, 'text/css' if asset.endswith('.css') else 'application/javascript'))
    app.router.add_get('/api/home/ha/status', get_status)
    app.router.add_post('/api/home/ha/call', post_call)
    app.router.add_get('/api/home/ha/settings', handle_settings)
    app.router.add_post('/api/home/ha/settings', handle_settings)
    app.router.add_post('/api/home/ha/discover', post_discover)
    app.router.add_post('/api/home/ha/voice', post_voice)
    for p in ('/api/home/ha/status', '/api/home/ha/call'):
        app.router.add_route('OPTIONS', p, preflight)
    return ha


def register_admin_routes(app: Any, admin, *, home_api: str, no_store: dict, json_body_fn, api_error_cls) -> None:
    """Attach Admin UI asset & proxy endpoints for Home Assistant onto thinksmart-admin."""
    import aiohttp
    from aiohttp import web

    async def ha_admin_js(_request):
        for cand in (
            Path('/usr/local/share/thinksmart-admin/ha_admin.js'),
            Path(__file__).resolve().parents[2] / 'admin/web/ha_admin.js',
        ):
            if not cand.is_symlink() and cand.is_file():
                picker = cand.with_name('ha_picker.js')
                console = cand.with_name('ha_console.js')
                if picker.is_symlink() or not picker.is_file() or console.is_symlink() or not console.is_file():
                    raise web.HTTPNotFound()
                # Same authenticated, allowlisted endpoint for the LAN and remote admin.
                return web.Response(body=picker.read_bytes() + b'\n' + console.read_bytes() + b'\n' + cand.read_bytes(), headers={
                    'Cache-Control': 'no-cache',
                    'Content-Type': 'application/javascript; charset=utf-8',
                    'X-Content-Type-Options': 'nosniff',
                })
        raise web.HTTPNotFound()

    async def _proxy(request, target_path: str, max_bytes: int = 16384):
        body = await json_body_fn(request, max_bytes) if request.method == 'POST' else None
        try:
            async with admin.sess.request(
                request.method,
                f'{home_api}{target_path}',
                headers={'X-TS-Internal': '1'},
                json=body,
                allow_redirects=False,
                timeout=aiohttp.ClientTimeout(total=25, sock_connect=2),
            ) as resp:
                raw = await resp.text()
                try:
                    data = json.loads(raw) if raw else {}
                except ValueError:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                if resp.status != 200 or not data.get('ok'):
                    st = resp.status if resp.status in (400, 403, 404, 409, 500, 502, 503, 504) else (400 if data.get('text') else 502)
                    raise api_error_cls(data.get('error') or data.get('text') or 'Home Assistant 操作失败', st)
                return web.json_response(data, headers=no_store)
        except api_error_cls:
            raise
        except asyncio.TimeoutError:
            raise api_error_cls('Home Assistant 服务响应超时，请稍后重试', 504) from None
        except (aiohttp.ClientError, ValueError, AttributeError):
            raise api_error_cls('主页服务暂时不可用，请稍后重试', 502) from None

    app.router.add_get('/admin/ha_admin.js', ha_admin_js)
    app.router.add_get('/admin/api/ha', lambda req: _proxy(req, '/api/home/ha/settings' + ('?refresh=1' if req.query.get('refresh') == '1' else '')))
    app.router.add_post('/admin/api/ha', lambda req: _proxy(req, '/api/home/ha/settings', 131072))
    app.router.add_post('/admin/api/ha/discover', lambda req: _proxy(req, '/api/home/ha/discover', 8192))
    app.router.add_post('/admin/api/ha/call', lambda req: _proxy(req, '/api/home/ha/call', 4096))
    app.router.add_post('/admin/api/ha/voice', lambda req: _proxy(req, '/api/home/ha/voice', 4096))

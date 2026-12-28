"""System dependency health check/repair and Clash (mihomo) installer for ThinkSmart View.

Pure stdlib module shared between thinksmart-ota-ctl (root) and offline tests.
All external downloads strictly enforce HTTPS against allowlisted GitHub hosts,
bounded response sizes, redirect host validation, and SHA256 verification where
manifests exist.
"""
from __future__ import annotations

import contextlib
try:
    import fcntl  # type: ignore
except ImportError:  # pragma: no cover - Windows local tests
    fcntl = None  # type: ignore
import grp
import gzip
import hashlib
import http.client
import io
import ipaddress
import json
import os
import posixpath
import pwd
import re
import shlex
import shutil
import socket
import ssl
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TRUSTED_DOWNLOAD_HOSTS = frozenset({
    'api.github.com',
    'github.com',
    'codeload.github.com',
    'objects.githubusercontent.com',
    'release-assets.githubusercontent.com',
    'raw.githubusercontent.com',
})

MIHOMO_RELEASES_API = 'https://api.github.com/repos/MetaCubeX/mihomo/releases/latest'
MUSE_SDK_COMMIT_API = 'https://api.github.com/repos/meta/muse-gadget-sdk/commits/main'
STUDY_LOCAL_RELEASES_API = 'https://api.github.com/repos/fubin0478/thinksmart-view/releases?per_page=50'
STUDY_LOCAL_DIR = '/opt/thinksmart-study-local'
STUDY_LOCAL_ASSET_RE = re.compile(r'^thinksmart-study-local-arm64-(v[0-9A-Za-z._-]+)\.tar\.gz$')
STUDY_LOCAL_MIN_FREE_BYTES = 400 * 1024 * 1024
STUDY_LOCAL_MAX_TAR_BYTES = 220 * 1024 * 1024
STUDY_LOCAL_MAX_UNPACK_BYTES = 450 * 1024 * 1024
STUDY_LOCAL_MAX_FILES = 15000
STUDY_LOCAL_JOB_UNIT = 'thinksmart-study-local-job.service'
STUDY_LOCAL_STATE_FILE = 'study-local-install-state.json'
WAKE_ASR_VERIFY_DIR = '/opt/thinksmart/client/1.0.0-self/models/asr-verify'
WAKE_ASR_VERIFY_CODE_FILE = '/opt/thinksmart/client/1.0.0-self/thinksmart_client/wake_asr.py'
WAKE_ASR_VERIFY_URL = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-paraformer-zh-small-2024-03-09.tar.bz2'
WAKE_ASR_VERIFY_MODEL_SHA256 = '3ef6c19369b912f7caf3cef8e545c5ccd1a33d9d7ec792a46668dc41c4b229ec'
WAKE_ASR_VERIFY_TOKENS_SHA256 = '4b2d964e18b9cf139b473003b6698fb2ed9a2a5ec55b93daa677b28f578897aa'
WAKE_ASR_VERIFY_MAX_TAR_BYTES = 110 * 1024 * 1024
WAKE_ASR_VERIFY_MIN_FREE_BYTES = 220 * 1024 * 1024
WAKE_ASR_VERIFY_README = (
    '# asr-verify (r87/r88)\n\n'
    'Second look at 你好缪斯 / 你好小智 on this device (thinksmart_client/wake_asr.py). Audio never leaves the device.\n\n'
    'Model: sherpa-onnx-paraformer-zh-small-2024-03-09 (model.int8.onnx, tokens.txt).\n'
    f'Download: {WAKE_ASR_VERIFY_URL}\n'
    f'sha256 model.int8.onnx {WAKE_ASR_VERIFY_MODEL_SHA256}\n'
    f'sha256 tokens.txt      {WAKE_ASR_VERIFY_TOKENS_SHA256}\n'
)
METACUBEXD_TAR_URL = 'https://github.com/MetaCubeX/metacubexd/releases/latest/download/compressed-dist.tgz'
COUNTRY_MMDB_URL = 'https://github.com/MetaCubeX/meta-rules-dat/releases/latest/download/country.mmdb'
GEOSITE_DAT_URL = 'https://github.com/MetaCubeX/meta-rules-dat/releases/latest/download/geosite.dat'
PREBUILT_RAW_BASE = 'https://raw.githubusercontent.com/fubin0478/thinksmart-view/{ref}/device/prebuilt/arm64'

REQUIRED_APT_SPECS: tuple[tuple[str, str], ...] = (
    ('nftables', 'Muse 防局域网逃逸防火墙'),
    ('python3-cryptography', 'SMB 共享曲库与安全加密'),
    ('python3-venv', 'Python 独立虚拟环境与内置 pip'),
    ('python3-dbus', '蓝牙与 D-Bus 系统通信'),
    ('python3-gi', 'GObject / WebKit 图形接口'),
    ('python3-qrcode', '手机扫码二维码生成'),
    ('qrencode', '终端二维码工具'),
    ('exfatprogs', 'exFAT U 盘曲库支持'),
    ('ntfs-3g', 'NTFS U 盘曲库支持'),
    ('uxplay', 'AirPlay 无线投屏基础依赖'),
    ('gstreamer1.0-gl', 'AirPlay 视频渲染'),
    ('gstreamer1.0-plugins-bad', 'AirPlay 编解码插件'),
    ('gstreamer1.0-plugins-good', 'GStreamer 常用媒体插件'),
    ('gstreamer1.0-libav', 'GStreamer 音视频解码'),
    ('gstreamer1.0-alsa', 'GStreamer 音频输出'),
    ('avahi-daemon', 'mDNS / AirPlay 局域网发现'),
    ('ffmpeg', '音乐转码与流媒体播放'),
    ('pulseaudio-utils', '音频设备控制'),
    ('libfdk-aac2', '蓝牙高清 AAC 编码依赖'),
    ('v4l-utils', '前置摄像头 / 高拍仪控制'),
    ('i2c-tools', '光感与重力传感器工具'),
    ('python3-smbus2', 'I2C 传感器读取'),
    ('python3-aiohttp', '核心异步 Web 服务框架'),
    ('python3-numpy', '音频与数值处理库'),
    ('python3-yaml', 'YAML 配置解析'),
    ('python3-ruamel.yaml', '保留注释的 YAML 读写'),
    ('python3-pil', '图片处理与封面缩略图'),
    ('libheif1', '电子相框 iPhone HEIC 解码库'),
    ('libheif-plugin-libde265', '电子相框 HEIC/H.265 解码插件'),
    ('weston', '触控屏 Wayland 合成器'),
    ('gir1.2-webkit2-4.1', '大屏 WebKit 渲染引擎'),
    ('wireplumber', 'PipeWire 音频策略管理'),
    ('libspa-0.2-bluetooth', 'PipeWire 蓝牙音频插件'),
)

HW_GROUPS: tuple[str, ...] = ('audio', 'video', 'input', 'plugdev', 'netdev', 'i2c', 'bluetooth')

PREBUILT_ARM64_SPECS: tuple[tuple[str, str, int, str], ...] = (
    ('s5kc505a_cam_helper', '/usr/local/bin/s5kc505a_cam_helper', 0o755, '前置摄像头 ISP 采集守护'),
    ('uxplay', '/usr/local/bin/uxplay', 0o755, 'AirPlay 投屏增强主程序'),
    ('libview_profile_7504d4d4398c83e3.so', '/usr/local/lib/libview_profile_7504d4d4398c83e3.so', 0o755, 'AirPlay 单入口显示模式识别'),
    ('libuxplay_autorotate.so', '/usr/local/lib/libuxplay_autorotate.so', 0o755, '投屏重力自动旋屏库'),
    (
        'libspa-codec-bluez5-aac.so',
        '/usr/lib/aarch64-linux-gnu/spa-0.2/bluez5/libspa-codec-bluez5-aac.so',
        0o644,
        '蓝牙高清 AAC 音频编码插件',
    ),
)

CONTROL_SOCKETS: tuple[tuple[str, str], ...] = (
    ('thinksmart-plugin-ctl.socket', '插件开关提权守护'),
    ('thinksmart-ota-ctl.socket', 'OTA 更新与维护守护'),
    ('thinksmart-muse-ctl.socket', 'Muse 云电脑提权守护'),
    ('thinksmart-storage-maint.socket', '存储清理维护守护'),
)

MIHOMO_CONFIG_TEMPLATE = """\
# ThinkSmart View Mihomo 代理默认配置（导入节点后生效）
mixed-port: 7890
allow-lan: false
mode: rule
log-level: info
external-controller: 127.0.0.1:9090
external-ui: /etc/mihomo/ui
"""

MIHOMO_SYSTEMD_UNIT = """\
[Unit]
Description=mihomo Daemon, Another Clash Kernel.
After=network.target NetworkManager.service systemd-networkd.service iwd.service

[Service]
Type=simple
LimitNPROC=500
LimitNOFILE=1000000
Restart=always
ExecStartPre=/usr/bin/sleep 1s
ExecStart=/usr/bin/mihomo -d /etc/mihomo
ExecReload=/bin/kill -HUP $MAINPID

[Install]
WantedBy=multi-user.target
"""

_SHA256_RE = re.compile(r'^[0-9a-fA-F]{64}$')
_GIT_SHA_RE = re.compile(r'^[0-9a-fA-F]{40}$')


def _boot_id() -> str:
    try:
        return Path('/proc/sys/kernel/random/boot_id').read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def _default_state_dir() -> Path:
    return Path(os.environ.get('THINKSMART_OTA_STATE_DIR') or '/var/lib/thinksmart-ota')


def _resolve_path(remote_path: str, root_prefix: str = '') -> Path:
    rp = '/' + str(remote_path or '').lstrip('/')
    if not root_prefix:
        return Path(rp)
    return Path(root_prefix) / rp.lstrip('/')


def _atomic_write_bytes(path: Path, data: bytes, *, mode: int = 0o644, dir_mode: int = 0o755) -> None:
    if path.is_symlink() or path.parent.is_symlink():
        raise RuntimeError(f'拒绝写入符号链接路径: {path}')
    path.parent.mkdir(mode=dir_mode, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.tmp', dir=str(path.parent))
    tmp_p = Path(tmp_name)
    try:
        with os.fdopen(fd, 'wb') as out_f:
            fd = -1
            out_f.write(data)
            out_f.flush()
            os.fsync(out_f.fileno())
        os.chmod(tmp_p, mode)
        os.replace(tmp_p, path)
    finally:
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)
        if tmp_p.exists() and tmp_p != path:
            with contextlib.suppress(OSError):
                tmp_p.unlink()


def _atomic_write_text(path: Path, text: str, *, mode: int = 0o644, dir_mode: int = 0o755) -> None:
    _atomic_write_bytes(path, text.encode('utf-8'), mode=mode, dir_mode=dir_mode)


def _atomic_write_json(path: Path, obj: object, *, mode: int = 0o644) -> None:
    _atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + '\n', mode=mode)


def _run_cmd(cmd: list[str], *, timeout: float = 30.0, env: dict[str, str] | None = None) -> tuple[int, str, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors='replace', timeout=timeout, env=env, check=False)
        return r.returncode, (r.stdout or '').strip(), (r.stderr or '').strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, '', str(exc)[:220]


def _find_tool(name: str) -> str:
    hit = shutil.which(name)
    if hit:
        return hit
    for prefix in ('/usr/sbin', '/sbin', '/usr/bin', '/bin'):
        cand = f'{prefix}/{name}'
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return ''


def redact_secrets(text: object) -> str:
    """Redact credentials, tokens, and embedded URL passwords from user-facing errors."""
    raw = str(text or '')
    raw = re.sub(r'://[^\s:/@]+:[^\s/@]+@', '://***@', raw)
    raw = re.sub(r'\bmgst_[A-Za-z0-9._-]+\b', 'mgst_****', raw)
    raw = re.sub(r'\bsk-[A-Za-z0-9._-]{8,}\b', 'sk-****', raw)
    raw = re.sub(r'(?i)\bBearer\s+[A-Za-z0-9._-]{8,}\b', 'Bearer ****', raw)
    raw = re.sub(r'(?i)([?&](?:token|key|api_key|apikey|secret|password|pwd|auth|pass)=)[^&\s\'"]+', r'\1****', raw)
    return raw


_PROTECTED_PROXY_LOOPBACK_PORTS = frozenset({
    22, 8000, 8003,
    8090, 8091, 8092, 8093, 8094, 8095, 8096, 8097, 8098,
    9090, 16688, 16689, 18022, 18023, 18090, 18091, 18092,
})


_LOOPBACK_HOST_NAMES = frozenset({'localhost', 'localhost.localdomain', 'ip6-localhost', 'ip6-loopback'})


def _is_noncanonical_numeric_host(host: str) -> bool:
    parts = host.split('.')
    return bool(parts) and all(bool(re.fullmatch(r'(?:0x[0-9a-f]+|0[0-7]+|\d+)', p)) for p in parts)


def _check_proxy_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, eff_port: int) -> str | None:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if ip_obj.is_unspecified or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
        return '代理地址不能指向受限或保留 IP'
    if ip_obj.is_loopback and eff_port in _PROTECTED_PROXY_LOOPBACK_PORTS:
        return '代理端口指向受保护的本机内部服务，已拦截'
    return None


def validate_proxy_url(raw: object) -> tuple[str, str | None]:
    """Validate optional HTTP/HTTPS proxy URL with SSRF guards on internal/reserved addresses."""
    if raw is None:
        return '', None
    s = str(raw).strip()
    if not s:
        return '', None
    if len(s) > 256 or any(ch.isspace() or ord(ch) < 32 for ch in s):
        return '', '代理地址不能包含空格或控制字符'
    try:
        parsed = urllib.parse.urlsplit(s)
        port = parsed.port
    except ValueError:
        return '', '代理地址或端口格式无效'
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return '', '代理地址仅支持 http:// 或 https:// 协议'
    if parsed.username is not None or parsed.password is not None:
        return '', '代理地址不支持内嵌账号密码'
    if parsed.path not in ('', '/') or parsed.query or parsed.fragment:
        return '', '代理地址不应包含路径或查询参数'
    if port is not None and not (1 <= port <= 65535):
        return '', '代理端口无效'
    host = parsed.hostname.lower().rstrip('.')
    if not host or '%' in host:
        return '', '代理主机名无效'
    eff_port = port if port is not None else (443 if parsed.scheme == 'https' else 80)
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        err_ip = _check_proxy_ip(ip_obj, eff_port)
        if err_ip:
            return '', err_ip
    elif host in _LOOPBACK_HOST_NAMES or host.endswith('.localhost'):
        if eff_port in _PROTECTED_PROXY_LOOPBACK_PORTS:
            return '', '代理端口指向受保护的本机内部服务，已拦截'
    elif _is_noncanonical_numeric_host(host):
        return '', '不支持非常规数字格式的代理主机名'
    else:
        try:
            infos = socket.getaddrinfo(host, eff_port, 0, socket.SOCK_STREAM)
        except OSError:
            infos = []
        for _fam, _st, _pr, _cn, sockaddr in infos:
            ip_s = str(sockaddr[0]).split('%', 1)[0]
            try:
                resolved = ipaddress.ip_address(ip_s)
            except ValueError:
                continue
            err_r = _check_proxy_ip(resolved, eff_port)
            if err_r:
                return '', err_r
    return s.rstrip('/'), None


def is_trusted_download_url(url: str) -> bool:
    """Verify download URL is HTTPS on an allowlisted GitHub release/raw host."""
    try:
        parsed = urllib.parse.urlsplit(str(url or ''))
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == 'https'
        and parsed.hostname in TRUSTED_DOWNLOAD_HOSTS
        and parsed.username is None
        and parsed.password is None
        and port in (None, 443)
    )


def _tcp_reachable(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _active_wifi_http_proxy(wifi_proxy_env: Path = Path('/etc/thinksmart-wifi-proxy.env')) -> str:
    try:
        if wifi_proxy_env.is_symlink() or not wifi_proxy_env.is_file():
            return ''
        vals: dict[str, str] = {}
        for line in wifi_proxy_env.read_text(encoding='utf-8').splitlines():
            k, sep, raw_v = line.strip().partition('=')
            if not sep or not k:
                continue
            v = raw_v.strip()
            if v:
                with contextlib.suppress(ValueError):
                    parts = shlex.split(v)
                    v = parts[0] if parts else ''
            vals[k.strip()] = v.strip('\'"')
        if vals.get('TS_WIFI_PROXY_MODE') != 'manual' or vals.get('TS_WIFI_PROXY_SCHEME') != 'http':
            return ''
        norm, err = validate_proxy_url(vals.get('TS_WIFI_PROXY_URL') or '')
        if err or not norm:
            return ''
        sp = urllib.parse.urlsplit(norm)
        if sp.hostname and _tcp_reachable(sp.hostname, sp.port or 80):
            return norm
    except (OSError, ValueError):
        return ''
    return ''


def resolve_proxy_routes(
    explicit_proxy: str = '',
    *,
    wifi_proxy_env: Path = Path('/etc/thinksmart-wifi-proxy.env'),
    tcp_check_fn=_tcp_reachable,
) -> list[str]:
    """Return ordered, deduplicated HTTP proxy routes ending with direct ('')."""
    routes: list[str] = []
    norm_exp, err = validate_proxy_url(explicit_proxy)
    if not err and norm_exp:
        routes.append(norm_exp)
    wifi_px = _active_wifi_http_proxy(wifi_proxy_env)
    if wifi_px and wifi_px not in routes:
        routes.append(wifi_px)
    if tcp_check_fn('127.0.0.1', 7890) and 'http://127.0.0.1:7890' not in routes:
        routes.append('http://127.0.0.1:7890')
    routes.append('')
    return routes


class _TrustedRedirectHandler(urllib.request.HTTPRedirectHandler):
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_307

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not is_trusted_download_url(newurl):
            raise urllib.error.URLError(f'受限下载策略已拦截不受信任的重定向目标: {newurl}')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_trusted_https(
    url: str,
    *,
    max_bytes: int,
    dest_file: Path | None = None,
    proxy_routes: list[str] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 25,
    total_timeout: int = 180,
    progress_cb=None,
) -> bytes:
    """Download from a trusted GitHub HTTPS URL with redirect, size, and timeout guards."""
    if not is_trusted_download_url(url):
        raise RuntimeError(f'下载地址不在受信 GitHub 域名白名单内: {redact_secrets(url)}')
    ctx = ssl.create_default_context()
    hdrs = {'User-Agent': 'ThinkSmart-View-Deps/1.0'}
    if headers:
        hdrs.update(headers)
    routes = list(proxy_routes) if proxy_routes else resolve_proxy_routes()
    deadline = time.monotonic() + max(timeout * 2, total_timeout)
    last_exc: Exception | None = None

    for px in routes:
        rem = deadline - time.monotonic()
        if rem <= 0:
            last_exc = TimeoutError('下载超过总时限')
            break
        handlers: list[urllib.request.BaseHandler] = []
        if px:
            handlers.append(urllib.request.ProxyHandler({'https': px, 'http': px}))
        else:
            handlers.append(urllib.request.ProxyHandler({}))
        handlers.extend([urllib.request.HTTPSHandler(context=ctx), _TrustedRedirectHandler()])
        opener = urllib.request.build_opener(*handlers)
        req = urllib.request.Request(url, headers=hdrs, method='GET')
        try:
            with opener.open(req, timeout=min(float(timeout), rem)) as resp:
                code = getattr(resp, 'status', 200) or 200
                if code != 200:
                    raise RuntimeError(f'下载源返回 HTTP {code}')
                try:
                    content_len = int(resp.headers.get('Content-Length') or 0)
                except (TypeError, ValueError):
                    content_len = 0
                if content_len > max_bytes:
                    raise RuntimeError(f'响应体积超出上限 ({max_bytes // (1024 * 1024)} MiB)')
                read_chunk = getattr(resp, 'read1', resp.read)
                total = 0
                if dest_file is not None:
                    last_cb_t = 0.0
                    with open(dest_file, 'wb') as out_f:
                        while True:
                            chunk = read_chunk(65536)
                            if time.monotonic() > deadline:
                                raise RuntimeError('文件下载超时')
                            if not chunk:
                                break
                            total += len(chunk)
                            if total > max_bytes:
                                raise RuntimeError('下载体积超出安全上限')
                            out_f.write(chunk)
                            if callable(progress_cb):
                                now_cb = time.monotonic()
                                if (now_cb - last_cb_t) >= 2.0:
                                    last_cb_t = now_cb
                                    with contextlib.suppress(Exception):
                                        progress_cb(total, content_len)
                    if total <= 0 or (content_len > 0 and total != content_len):
                        raise RuntimeError('文件下载不完整')
                    if callable(progress_cb):
                        with contextlib.suppress(Exception):
                            progress_cb(total, content_len)
                    return b''
                buf = bytearray()
                while True:
                    chunk = read_chunk(32768)
                    if time.monotonic() > deadline:
                        raise RuntimeError('读取远程数据超时')
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        raise RuntimeError('下载体积超出安全上限')
                    buf.extend(chunk)
                if total <= 0 or (content_len > 0 and total != content_len):
                    raise RuntimeError('远程响应不完整')
                return bytes(buf)
        except urllib.error.HTTPError as exc:
            code = getattr(exc, 'code', 0)
            rem = ''
            with contextlib.suppress(Exception):
                rem = str((exc.headers or {}).get('X-RateLimit-Remaining') or '')
            with contextlib.suppress(Exception):
                exc.close()
            if code in (403, 429) and (rem == '0' or 'github.com' in url):
                last_exc = RuntimeError('GitHub 嫌查得太勤，过一会儿再试，或在「安装时走代理」里填个代理')
            else:
                last_exc = exc
            if dest_file is not None and dest_file.exists():
                with contextlib.suppress(OSError):
                    dest_file.unlink()
            continue
        except Exception as exc:
            last_exc = exc
            if dest_file is not None and dest_file.exists():
                with contextlib.suppress(OSError):
                    dest_file.unlink()
            continue

    raise RuntimeError(redact_secrets(f'下载失败: {last_exc}')[:220])


def read_task_state(state_path: Path, default_msg: str = '') -> dict[str, object]:
    base: dict[str, object] = {
        'active': False,
        'state': 'idle',
        'step': '',
        'progress': 0,
        'started_at': 0,
        'finished_at': 0,
        'message': default_msg,
        'error': '',
        'updated_at': 0,
        'boot_id': '',
        'repaired': [],
    }
    try:
        if state_path.is_file() and not state_path.is_symlink():
            raw = json.loads(state_path.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                base.update(raw)
    except Exception:
        pass
    return base


def write_task_state(state_path: Path, **updates) -> dict[str, object]:
    cur = read_task_state(state_path)
    cur.update(updates)
    cur['updated_at'] = int(time.time())
    cur['boot_id'] = _boot_id()
    _atomic_write_json(state_path, cur, mode=0o644)
    return cur


def clear_stale_task_state(state_path: Path, *, unit_active: bool) -> dict[str, object]:
    st = read_task_state(state_path)
    if not st.get('active'):
        return st
    cur_boot = _boot_id()
    st_boot = str(st.get('boot_id') or '')
    rebooted = bool(cur_boot and st_boot and cur_boot != st_boot)
    age_stale = abs(time.time() - float(st.get('updated_at') or 0)) > 15.0
    if (rebooted or age_stale) and not unit_active:
        msg = '上次后台任务意外中断（已自动解锁）'
        return write_task_state(
            state_path,
            active=False,
            state='failed',
            finished_at=int(time.time()),
            message=msg,
            error=msg,
        )
    return st


def _dpkg_status_is_installed(status: str) -> bool:
    parts = str(status or '').strip().split()
    return len(parts) == 3 and parts[0] in ('install', 'hold') and parts[1] == 'ok' and parts[2] == 'installed'


def _default_dpkg_statuses(pkgs: tuple[str, ...]) -> dict[str, bool]:
    dpkg_q = _find_tool('dpkg-query')
    out: dict[str, bool] = {p: False for p in pkgs}
    if not dpkg_q or not pkgs:
        return out
    rc, stdout, _ = _run_cmd([dpkg_q, '-W', '-f=${Package}\t${Status}\n', *pkgs], timeout=8.0)
    del rc
    for line in stdout.splitlines():
        pkg, sep, status = line.partition('\t')
        if sep and pkg in out and _dpkg_status_is_installed(status):
            out[pkg] = True
    return out


def _default_unit_active(unit: str) -> bool:
    sc = _find_tool('systemctl')
    if not sc:
        return False
    rc, _, _ = _run_cmd([sc, 'is-active', '--quiet', unit], timeout=4.0)
    return rc == 0


def _default_job_unit_active(unit: str) -> bool:
    """Return True if a transient Type=oneshot or service unit is still running."""
    sc = _find_tool('systemctl')
    if not sc:
        return False
    rc, out, _ = _run_cmd([sc, 'show', '-p', 'ActiveState', '--value', unit], timeout=4.0)
    return rc == 0 and out.strip() in ('active', 'activating', 'deactivating', 'reloading')


def _default_unit_enabled(unit: str) -> bool:
    sc = _find_tool('systemctl')
    if not sc:
        return False
    rc, out, _ = _run_cmd([sc, 'is-enabled', unit], timeout=4.0)
    return rc == 0 and out.strip() in ('enabled', 'enabled-runtime', 'static', 'indirect')


def _default_ubuntu_groups() -> tuple[set[str], set[str]]:
    """Return (existing_hw_groups, ubuntu_member_hw_groups)."""
    existing: set[str] = set()
    member_of: set[str] = set()
    try:
        pw_u = pwd.getpwnam('ubuntu')
    except KeyError:
        return existing, member_of
    for gname in HW_GROUPS:
        try:
            gr = grp.getgrnam(gname)
        except KeyError:
            continue
        existing.add(gname)
        if 'ubuntu' in gr.gr_mem or pw_u.pw_gid == gr.gr_gid:
            member_of.add(gname)
    return existing, member_of


def _venv_python_ok(vpy: Path, *, require_system_site: bool = False) -> tuple[bool, str]:
    try:
        exists_exec = vpy.is_file() and os.access(vpy, os.X_OK)
    except OSError:
        exists_exec = False
    if not exists_exec:
        return False, '虚拟环境不存在'
    if require_system_site:
        cfg_p = vpy.parent.parent / 'pyvenv.cfg'
        try:
            cfg_is_file = cfg_p.is_file()
        except OSError:
            cfg_is_file = False
        if cfg_is_file:
            with contextlib.suppress(OSError):
                txt = cfg_p.read_text(encoding='utf-8', errors='replace')
                if re.search(r'^include-system-site-packages\s*=\s*false\b', txt, re.M):
                    return False, '缺少系统站点包透传 (include-system-site-packages = true)'
    return True, '已就绪'


def _unit_file_exists(unit: str, root_prefix: str = '') -> bool:
    for d in ('/etc/systemd/system', '/lib/systemd/system', '/usr/lib/systemd/system'):
        if _resolve_path(f'{d}/{unit}', root_prefix).is_file():
            return True
    return False


def _mihomo_plugin_enabled() -> bool:
    try:
        sys_bin = str(Path(__file__).resolve().parent)
        if sys_bin not in sys.path:
            sys.path.insert(0, sys_bin)
        import thinksmart_plugins as plg
        return bool(plg.is_plugin_enabled('mihomo'))
    except Exception:
        return True


def collect_deps_check(
    *,
    state_dir: Path | None = None,
    root_prefix: str = '',
    dpkg_query_fn=_default_dpkg_statuses,
    unit_active_fn=_default_unit_active,
    job_active_fn=None,
    machine: str | None = None,
    ubuntu_groups_fn=_default_ubuntu_groups,
) -> dict[str, object]:
    """Inspect all required system apt packages, venvs, ARM64 hardware components, and optional models."""
    st_dir = state_dir or _default_state_dir()
    mach = (machine if machine is not None else os.uname().machine).lower()
    is_arm64 = mach in ('aarch64', 'arm64')

    pkg_names = tuple(p for p, _ in REQUIRED_APT_SPECS)
    dpkg_map = dpkg_query_fn(pkg_names)
    missing_apt = [p for p in pkg_names if not dpkg_map.get(p)]

    apt_items = [
        {
            'id': f'apt:{pkg}',
            'name': pkg,
            'desc': label,
            'ok': bool(dpkg_map.get(pkg)),
            'repairable': True,
            'optional': False,
        }
        for pkg, label in REQUIRED_APT_SPECS
    ]

    def _safe_is_file(p: Path) -> bool:
        try:
            return p.is_file()
        except OSError:
            return False

    def _safe_is_dir(p: Path) -> bool:
        try:
            return p.is_dir()
        except OSError:
            return False

    def _safe_exec_file(p: Path) -> bool:
        try:
            return p.is_file() and os.access(p, os.X_OK)
        except OSError:
            return False

    rt_items: list[dict[str, object]] = []
    addons_vpy = _resolve_path('/opt/thinksmart-addons/venv/bin/python', root_prefix)
    addons_ok, addons_note = _venv_python_ok(addons_vpy, require_system_site=True)
    rt_items.append({
        'id': 'venv:addons',
        'name': '/opt/thinksmart-addons/venv',
        'desc': f'服务核心 Python 虚拟环境（{addons_note}）',
        'ok': addons_ok,
        'repairable': True,
        'optional': False,
    })

    cli_vpy_cur = _resolve_path('/opt/thinksmart/client/current/.venv/bin/python', root_prefix)
    cli_vpy_self = _resolve_path('/opt/thinksmart/client/1.0.0-self/.venv/bin/python', root_prefix)
    cli_ok = _safe_exec_file(cli_vpy_cur) or _safe_exec_file(cli_vpy_self)
    envs_root = _resolve_path('/opt/thinksmart/envs', root_prefix)
    has_env_pool = False
    if _safe_is_dir(envs_root):
        try:
            has_env_pool = any(_safe_is_file(d / 'bin' / 'python') for d in envs_root.iterdir() if _safe_is_dir(d))
        except OSError:
            has_env_pool = False
    rt_items.append({
        'id': 'venv:client',
        'name': '语音客户端 .venv',
        'desc': '小智客户端离线唤醒与音频运行环境' if cli_ok else ('缺少客户端 .venv 链接' if has_env_pool else '缺少客户端 .venv（需底层基础镜像或离线包）'),
        'ok': cli_ok,
        'repairable': bool(has_env_pool or cli_ok),
        'optional': not has_env_pool,
    })

    hub_vpy = _resolve_path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/.venv/bin/python', root_prefix)
    hub_req = _resolve_path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/requirements.txt', root_prefix)
    hub_ok = _safe_exec_file(hub_vpy)
    rt_items.append({
        'id': 'venv:hub',
        'name': '小智网关 .venv',
        'desc': 'xiaozhi-hub 本地识别/对话/记忆引擎运行环境',
        'ok': hub_ok,
        'repairable': _safe_is_file(hub_req),
        'optional': False,
    })

    existing_grps, member_grps = ubuntu_groups_fn()
    missing_grps = sorted(existing_grps - member_grps)
    i2c_conf_ok = _safe_is_file(_resolve_path('/etc/modules-load.d/thinksmart-i2c.conf', root_prefix))
    grp_ok = (not missing_grps) and i2c_conf_ok
    rt_items.append({
        'id': 'hw:groups_i2c',
        'name': '硬件权限组与 I2C 模块',
        'desc': 'ubuntu 硬件组与 i2c-dev 自启配置' if grp_ok else (
            f"缺少权限组 {', '.join(missing_grps)}" if missing_grps else '缺少 /etc/modules-load.d/thinksmart-i2c.conf'
        ),
        'ok': grp_ok,
        'repairable': True,
        'optional': False,
    })

    if is_arm64:
        for fname, dst, _mode, desc in PREBUILT_ARM64_SPECS:
            fp = _resolve_path(dst, root_prefix)
            rt_items.append({
                'id': f'prebuilt:{fname}',
                'name': fname,
                'desc': f'{desc} ({dst})',
                'ok': _safe_is_file(fp),
                'repairable': True,
                'optional': False,
            })

    for sock_u, desc in CONTROL_SOCKETS:
        if _unit_file_exists(sock_u, root_prefix) or unit_active_fn(sock_u):
            rt_items.append({
                'id': f'socket:{sock_u}',
                'name': sock_u,
                'desc': desc,
                'ok': bool(unit_active_fn(sock_u)),
                'repairable': True,
                'optional': False,
            })

    cam_ok = _resolve_path('/dev/video0', root_prefix).exists()
    rt_items.append({
        'id': 'hw:video0',
        'name': '前置摄像头 /dev/video0',
        'desc': '前置摄像头节点就绪' if cam_ok else '未检测到 /dev/video0（如刚写入 DTB 请重启一次设备）',
        'ok': cam_ok,
        'repairable': False,
        'optional': True,
    })

    opt_items: list[dict[str, object]] = []
    kws_ok = _resolve_path('/opt/thinksmart/client/1.0.0-self/models/kws-zh/encoder.onnx', root_prefix).is_file()
    opt_items.append({
        'id': 'model:kws-zh',
        'name': '本地唤醒词模型 (kws-zh)',
        'desc': '离线语音唤醒模型' if kws_ok else '未找到模型（需基础镜像或离线包提供）',
        'ok': kws_ok,
        'repairable': False,
        'optional': True,
    })
    wake_asr_dir = _resolve_path(WAKE_ASR_VERIFY_DIR, root_prefix)
    wake_asr_code_ok = _resolve_path(WAKE_ASR_VERIFY_CODE_FILE, root_prefix).is_file()
    wake_asr_ok = (wake_asr_dir / 'model.int8.onnx').is_file() and (wake_asr_dir / 'tokens.txt').is_file()
    opt_items.append({
        'id': 'model:wake-asr-verify',
        'name': '离线唤醒复核模型 (Paraformer-zh-small)',
        'desc': (
            '本地高精度二次校验已就绪（79 MB，大幅降低误唤醒并增强远场识别）'
            if wake_asr_ok
            else '还没装（约 74 MB），点「补齐」就会下载'
        ),
        'ok': wake_asr_ok,
        'repairable': bool(wake_asr_code_ok and not wake_asr_ok),
        'optional': True,
    })
    vad_ok = _resolve_path(
        '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/models/snakers4_silero-vad/src/silero_vad/data/silero_vad.onnx',
        root_prefix,
    ).is_file()
    opt_items.append({
        'id': 'model:silero-vad',
        'name': '人声检测模型 (SileroVAD)',
        'desc': '本地语音端点检测模型' if vad_ok else '未找到模型（请使用离线包或复制 models 目录）',
        'ok': vad_ok,
        'repairable': False,
        'optional': True,
    })
    zip_dir = _resolve_path(
        '/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/models/sherpa-onnx-x-asr-zipformer-transducer-zh-en-punct-int8-2026-06-03',
        root_prefix,
    )
    sv_dir = _resolve_path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server/models/SenseVoiceSmall', root_prefix)
    asr_ok = (zip_dir.is_dir() and any(zip_dir.iterdir())) or (sv_dir.is_dir() and (sv_dir / 'model.int8.onnx').is_file())
    opt_items.append({
        'id': 'model:local-asr',
        'name': '本地语音识别模型 (ASR)',
        'desc': '本地 Zipformer / SenseVoice 识别模型' if asr_ok else '未放置本地 ASR 模型（改用云端 ASR 不影响）',
        'ok': asr_ok,
        'repairable': False,
        'optional': True,
    })
    clash_bin_ok = _resolve_path('/usr/bin/mihomo', root_prefix).is_file()
    clash_ui_ok = (
        _resolve_path('/etc/mihomo/ui/index.html', root_prefix).is_file()
        or _resolve_path('/etc/mihomo/ui/200.html', root_prefix).is_file()
    )
    opt_items.append({
        'id': 'opt:clash',
        'name': 'Clash / Mihomo 科学代理',
        'desc': '已安装内核与 MetaCubeXD 面板' if (clash_bin_ok and clash_ui_ok) else '还没装，要用就在下面点「安装」',
        'ok': clash_bin_ok and clash_ui_ok,
        'repairable': False,
        'optional': True,
        'action_tab': 'clash',
    })
    muse_ok = _resolve_path('/opt/musegadget/venv/bin/python', root_prefix).is_file()
    opt_items.append({
        'id': 'opt:muse',
        'name': 'Meta Muse SDK 环境',
        'desc': '已安装到 /opt/musegadget/venv' if muse_ok else '还没装，要用就在下面点「安装」',
        'ok': muse_ok,
        'repairable': False,
        'optional': True,
        'action_tab': 'muse',
    })

    categories = [
        {'id': 'apt', 'title': '系统基础依赖包 (apt)', 'items': apt_items},
        {'id': 'runtime', 'title': '运行环境、权限组与硬件增强', 'items': rt_items},
        {'id': 'optional', 'title': '模型与可选扩展功能', 'items': opt_items},
    ]

    all_items = apt_items + rt_items + opt_items
    total = len(all_items)
    ok_count = sum(1 for it in all_items if it['ok'])
    missing_required = sum(1 for it in all_items if not it['ok'] and not it['optional'])
    missing_optional = sum(1 for it in all_items if not it['ok'] and it['optional'])
    repairable_count = sum(1 for it in all_items if not it['ok'] and it['repairable'])

    job_fn = (
        job_active_fn
        if job_active_fn is not None
        else (_default_job_unit_active if unit_active_fn is _default_unit_active else unit_active_fn)
    )
    repair_st = clear_stale_task_state(
        st_dir / 'deps-repair-state.json',
        unit_active=bool(job_fn('thinksmart-deps-job.service')),
    )
    return {
        'ok': True,
        'summary': {
            'total': total,
            'ok_count': ok_count,
            'missing_required': missing_required,
            'missing_optional': missing_optional,
            'repairable_count': repairable_count,
            'healthy': missing_required == 0,
        },
        'missing_apt': missing_apt,
        'categories': categories,
        'repair': repair_st,
    }


def _parse_sha256sums(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        parts = s.split()
        if len(parts) >= 2 and _SHA256_RE.fullmatch(parts[0]):
            fname = posixpath.basename(parts[1].lstrip('*'))
            if fname:
                out[fname] = parts[0].lower()
        elif len(parts) == 1 and _SHA256_RE.fullmatch(parts[0]) and '' not in out:
            out[''] = parts[0].lower()
    return out


def ensure_wake_asr_verify_model(
    *,
    proxy_routes: list[str] | None = None,
    root_prefix: str = '',
    download_fn=download_trusted_https,
    run_cmd_fn=_run_cmd,
    euid: int | None = None,
    restart_client: bool = True,
    progress_cb=None,
    min_free_bytes: int = WAKE_ASR_VERIFY_MIN_FREE_BYTES,
    expected_model_sha256: str = WAKE_ASR_VERIFY_MODEL_SHA256,
    expected_tokens_sha256: str = WAKE_ASR_VERIFY_TOKENS_SHA256,
) -> tuple[bool, bool, str]:
    """Download, SHA256-verify, and atomically install Paraformer-zh-small int8 to models/asr-verify.

    Returns (ok, installed_now, message). Always removes downloaded temp archive immediately.
    """
    dst_dir = _resolve_path(WAKE_ASR_VERIFY_DIR, root_prefix)
    cur_euid = os.geteuid() if euid is None else int(euid)
    if (dst_dir / 'model.int8.onnx').is_file() and (dst_dir / 'tokens.txt').is_file():
        return True, False, '离线唤醒复核模型已就绪'
    if os.path.islink(dst_dir):
        return False, False, f'拒绝写入符号链接目录: {dst_dir}'

    probe_p = dst_dir
    while not probe_p.exists() and probe_p != probe_p.parent:
        probe_p = probe_p.parent
    try:
        free_b = shutil.disk_usage(str(probe_p)).free
    except OSError:
        free_b = None
    if free_b is not None and free_b < int(min_free_bytes):
        need_mb = int(min_free_bytes) // (1024 * 1024)
        free_mb = free_b // (1024 * 1024)
        return False, False, f'可用磁盘空间不足 {need_mb} MB（当前约 {free_mb} MB），已跳过离线唤醒复核模型下载'

    routes = list(proxy_routes) if proxy_routes is not None else resolve_proxy_routes('')
    models_parent = dst_dir.parent
    models_parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.ts-wake-asr-', dir=str(models_parent)) as td:
        td_p = Path(td)
        dl_tar = td_p / 'paraformer.tar.bz2'
        dl_kw: dict[str, object] = {
            'max_bytes': WAKE_ASR_VERIFY_MAX_TAR_BYTES,
            'dest_file': dl_tar,
            'proxy_routes': routes,
            'timeout': 30,
            'total_timeout': 360,
        }
        if download_fn is download_trusted_https and progress_cb is not None:
            dl_kw['progress_cb'] = progress_cb
        try:
            res_bytes = download_fn(WAKE_ASR_VERIFY_URL, **dl_kw)
            if not dl_tar.is_file() and isinstance(res_bytes, (bytes, bytearray)) and res_bytes:
                dl_tar.write_bytes(res_bytes)
        except Exception as exc:
            return False, False, f'下载离线唤醒复核模型失败: {redact_secrets(exc)[:140]}'
        if not dl_tar.is_file() or dl_tar.stat().st_size < 16:
            return False, False, '下载离线唤醒复核模型结果为空'

        want_files: dict[str, tuple[int, str]] = {
            'model.int8.onnx': (95 * 1024 * 1024, expected_model_sha256.lower()),
            'tokens.txt': (2 * 1024 * 1024, expected_tokens_sha256.lower()),
        }
        extracted: dict[str, Path] = {}
        try:
            with tarfile.open(dl_tar, mode='r:*') as tf:
                for member in tf.getmembers():
                    if not member.isfile() or member.issym() or member.islnk():
                        continue
                    bn = posixpath.basename(member.name.replace('\\', '/'))
                    if bn not in want_files or bn in extracted:
                        continue
                    cap_b, want_sha = want_files[bn]
                    if member.size <= 0 or member.size > cap_b:
                        return False, False, f'{bn} 体积异常（{member.size} 字节），已中止安装'
                    src_f = tf.extractfile(member)
                    if src_f is None:
                        continue
                    out_p = td_p / bn
                    h_sha = hashlib.sha256()
                    total_w = 0
                    with src_f, open(out_p, 'wb') as wf:
                        while True:
                            chunk = src_f.read(1024 * 1024)
                            if not chunk:
                                break
                            total_w += len(chunk)
                            if total_w > cap_b:
                                return False, False, f'{bn} 解压体积超出上限，已中止安装'
                            h_sha.update(chunk)
                            wf.write(chunk)
                    got_sha = h_sha.hexdigest().lower()
                    if want_sha and got_sha != want_sha:
                        return False, False, f'{bn} SHA256 校验不匹配（got {got_sha[:12]}），已拒绝写入'
                    extracted[bn] = out_p
                    if len(extracted) == len(want_files):
                        break
        except (tarfile.TarError, OSError, EOFError) as exc:
            return False, False, f'解压离线唤醒复核模型失败: {redact_secrets(exc)[:140]}'
        finally:
            with contextlib.suppress(OSError):
                dl_tar.unlink()

        if len(extracted) != len(want_files):
            missing_f = ', '.join(sorted(set(want_files) - set(extracted)))
            return False, False, f'压缩包缺少模型文件: {missing_f}'

        dst_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
        for bn, src_p in extracted.items():
            final_p = dst_dir / bn
            if os.path.islink(final_p):
                return False, False, f'拒绝覆盖符号链接: {final_p}'
            os.chmod(src_p, 0o644)
            if os.name == 'posix' and cur_euid == 0:
                with contextlib.suppress(OSError):
                    os.lchown(src_p, 0, 0)
            os.replace(src_p, final_p)
        _atomic_write_text(dst_dir / 'README.md', WAKE_ASR_VERIFY_README, mode=0o644)
        if os.name == 'posix' and cur_euid == 0:
            with contextlib.suppress(OSError):
                os.lchown(dst_dir / 'README.md', 0, 0)
                os.chown(dst_dir, 0, 0)

    if restart_client and not root_prefix and cur_euid == 0 and not os.path.exists('/run/user/1000/intercom-call-active'):
        sc_bin = _find_tool('systemctl')
        if sc_bin:
            run_cmd_fn([sc_bin, 'try-restart', 'thinksmart-client.service'], timeout=25.0)
    return True, True, '已安装并校验离线唤醒复核模型 (Paraformer-zh-small)'


def _installed_repo_ref(state_dir: Path) -> str:
    try:
        inst = json.loads((state_dir / 'installed.json').read_text(encoding='utf-8'))
        commit = str((inst or {}).get('commit') or '').strip()
        if _GIT_SHA_RE.fullmatch(commit):
            return commit.lower()
    except Exception:
        pass
    return 'main'


def _purge_apt_lists(lists_dir: Path | None = None) -> int:
    """Remove cached apt package index files after apt-get finishes (preserves lock & partial dir)."""
    target = lists_dir if lists_dir is not None else Path('/var/lib/apt/lists')
    freed = 0
    try:
        if not target.is_dir() or target.is_symlink():
            return 0
        for entry in target.iterdir():
            name = entry.name
            if name == 'lock':
                continue
            try:
                st = entry.lstat()
            except OSError:
                continue
            if stat.S_ISLNK(st.st_mode):
                continue
            if name == 'partial' and stat.S_ISDIR(st.st_mode):
                try:
                    for sub in entry.iterdir():
                        try:
                            sst = sub.lstat()
                            if not stat.S_ISLNK(sst.st_mode) and stat.S_ISREG(sst.st_mode):
                                sub.unlink(missing_ok=True)
                                freed += sst.st_size
                        except OSError:
                            pass
                except OSError:
                    pass
                continue
            if stat.S_ISREG(st.st_mode):
                try:
                    entry.unlink(missing_ok=True)
                    freed += st.st_size
                except OSError:
                    pass
    except OSError:
        pass
    return freed


def _apt_install_with_proxy(
    missing_apt: list[str],
    proxy_routes: list[str],
    run_cmd_fn=_run_cmd,
    *,
    prefer_proxy: bool = False,
    apt_lists_dir: Path | None = None,
) -> tuple[bool, str]:
    apt_bin = _find_tool('apt-get')
    if not apt_bin:
        return False, '缺少 apt-get 工具，无法安装系统依赖包'
    base_env = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive'}
    # Respect explicit user proxy first only when prefer_proxy is True; otherwise direct first then proxy fallback
    ordered_routes: list[str] = []
    if prefer_proxy and proxy_routes and proxy_routes[0]:
        ordered_routes.append(proxy_routes[0])
    if '' not in ordered_routes:
        ordered_routes.append('')
    for p in proxy_routes:
        if p and p not in ordered_routes:
            ordered_routes.append(p)
    last_err = ''
    lists_target = apt_lists_dir if apt_lists_dir is not None else (Path('/var/lib/apt/lists') if run_cmd_fn is _run_cmd else None)
    apt_touched = False
    try:
        for px in ordered_routes:
            env = dict(base_env)
            proxy_opts: list[str] = []
            if px:
                proxy_opts = ['-o', f'Acquire::http::Proxy={px}', '-o', f'Acquire::https::Proxy={px}']
            else:
                for ek in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy'):
                    env.pop(ek, None)
            apt_touched = True
            rc_u, out_u, err_u = run_cmd_fn([apt_bin, *proxy_opts, 'update', '-qq'], timeout=120.0, env=env)
            if rc_u != 0:
                last_err = redact_secrets(err_u or out_u or f'apt-get update exit {rc_u}')[-200:]
                if px:
                    continue
            rc_i, out_i, err_i = run_cmd_fn(
                [apt_bin, *proxy_opts, 'install', '-y', '--no-install-recommends', *missing_apt],
                timeout=300.0,
                env=env,
            )
            if rc_i == 0:
                run_cmd_fn([apt_bin, 'clean'], timeout=30.0, env=env)
                return True, 'ok'
            last_err = redact_secrets(err_i or out_i or f'apt-get install exit {rc_i}')[-200:]
        return False, f'apt 安装失败: {last_err}'
    finally:
        if apt_touched and lists_target is not None:
            _purge_apt_lists(lists_target)


def run_deps_repair(
    *,
    proxy_url: str = '',
    state_dir: Path | None = None,
    root_prefix: str = '',
    dpkg_query_fn=_default_dpkg_statuses,
    unit_active_fn=_default_unit_active,
    run_cmd_fn=_run_cmd,
    download_fn=download_trusted_https,
    machine: str | None = None,
    ubuntu_groups_fn=_default_ubuntu_groups,
    euid: int | None = None,
) -> int:
    """Repair missing apt packages, hardware groups/i2c, venvs, ARM64 prebuilt binaries, and sockets."""
    st_dir = state_dir or _default_state_dir()
    st_path = st_dir / 'deps-repair-state.json'
    st_dir.mkdir(mode=0o755, parents=True, exist_ok=True)

    norm_px, px_err = validate_proxy_url(proxy_url)
    if px_err:
        write_task_state(st_path, active=False, state='failed', step='prepare', progress=0, finished_at=int(time.time()), message=px_err, error=px_err)
        return 1

    routes = resolve_proxy_routes(norm_px)
    mach = (machine if machine is not None else os.uname().machine).lower()
    is_arm64 = mach in ('aarch64', 'arm64')
    cur_euid = os.geteuid() if euid is None else int(euid)
    repaired: list[str] = []
    errors: list[str] = []
    first_err_step = ''

    def _add_err(step_name: str, msg: str) -> None:
        nonlocal first_err_step
        if not first_err_step:
            first_err_step = step_name
        errors.append(msg)

    def _step(step: str, pct: int, msg: str) -> None:
        write_task_state(st_path, active=True, state='running', step=step, progress=pct, message=msg, error='', repaired=list(repaired))

    try:
        pkg_names = tuple(p for p, _ in REQUIRED_APT_SPECS)
        dpkg_map = dpkg_query_fn(pkg_names)
        missing_apt = [p for p in pkg_names if not dpkg_map.get(p)]
        if missing_apt:
            _step('apt', 20, f"正在补齐 {len(missing_apt)} 个系统依赖包（{', '.join(missing_apt[:4])}{'…' if len(missing_apt) > 4 else ''}）…")
            if cur_euid == 0 or root_prefix:
                ok_apt, why_apt = _apt_install_with_proxy(
                    missing_apt,
                    routes,
                    run_cmd_fn=run_cmd_fn,
                    prefer_proxy=bool(norm_px),
                )
                if ok_apt:
                    repaired.append(f'apt ({len(missing_apt)} 项)')
                else:
                    _add_err('apt', why_apt)
            else:
                _add_err('apt', '需要 root 权限补齐系统 apt 依赖')

        _step('groups', 48, '正在检查硬件权限组与 I2C 模块配置…')
        existing_grps, member_grps = ubuntu_groups_fn()
        missing_grps = sorted(existing_grps - member_grps)
        if missing_grps:
            usermod = _find_tool('usermod')
            if usermod and (cur_euid == 0 or root_prefix):
                for grp_name in missing_grps:
                    rc_g, _, err_g = run_cmd_fn([usermod, '-aG', grp_name, 'ubuntu'], timeout=10.0)
                    if rc_g == 0:
                        repaired.append(f'用户组 {grp_name}')
                    else:
                        _add_err('groups', f'添加用户组 {grp_name} 失败: {err_g[:80]}')
        i2c_conf = _resolve_path('/etc/modules-load.d/thinksmart-i2c.conf', root_prefix)
        if not i2c_conf.is_file():
            _atomic_write_text(i2c_conf, 'i2c-dev\n', mode=0o644)
            repaired.append('thinksmart-i2c.conf')
        if not root_prefix and cur_euid == 0:
            modprobe = _find_tool('modprobe')
            if modprobe:
                run_cmd_fn([modprobe, 'i2c-dev'], timeout=5.0)

        _step('venv', 62, '正在检查并修复 Python 虚拟环境…')
        addons_vpy = _resolve_path('/opt/thinksmart-addons/venv/bin/python', root_prefix)
        addons_venv = addons_vpy.parent.parent
        py_cfg = addons_venv / 'pyvenv.cfg'
        if not addons_vpy.is_file():
            base_py = '/usr/bin/python3' if os.path.isfile('/usr/bin/python3') else sys.executable
            rc_v, _, err_v = run_cmd_fn([base_py, '-m', 'venv', '--system-site-packages', str(addons_venv)], timeout=90.0)
            if rc_v == 0:
                repaired.append('/opt/thinksmart-addons/venv')
            else:
                _add_err('venv', f'创建 /opt/thinksmart-addons/venv 失败: {err_v[:120]}')
        elif py_cfg.is_file():
            cfg_txt = py_cfg.read_text(encoding='utf-8', errors='replace')
            if re.search(r'^include-system-site-packages\s*=\s*false\b', cfg_txt, re.M):
                new_cfg = re.sub(r'^include-system-site-packages\s*=\s*false\b', 'include-system-site-packages = true', cfg_txt, flags=re.M)
                _atomic_write_text(py_cfg, new_cfg, mode=0o644)
                repaired.append('addons pyvenv.cfg')

        cli_dir = _resolve_path('/opt/thinksmart/client/1.0.0-self', root_prefix)
        cli_venv_link = cli_dir / '.venv'
        envs_root = _resolve_path('/opt/thinksmart/envs', root_prefix)
        if cli_dir.is_dir() and not cli_venv_link.exists() and envs_root.is_dir():
            if cli_venv_link.is_symlink():
                with contextlib.suppress(OSError):
                    cli_venv_link.unlink()
            for env_d in sorted(envs_root.iterdir()):
                if (env_d / 'bin' / 'python').is_file():
                    os.symlink(f'../../envs/{env_d.name}', cli_venv_link)
                    repaired.append('xiaozhi-client .venv 链接')
                    break

        hub_dir = _resolve_path('/home/ubuntu/xiaozhi-hub-server/main/xiaozhi-server', root_prefix)
        hub_vpy = hub_dir / '.venv' / 'bin' / 'python'
        hub_req = hub_dir / 'requirements.txt'
        hub_core_req = hub_dir / 'requirements-hub-core.txt'
        if hub_dir.is_dir() and hub_req.is_file() and not hub_vpy.is_file():
            hub_venv_p = hub_dir / '.venv'
            base_py = '/usr/bin/python3' if os.path.isfile('/usr/bin/python3') else sys.executable
            rc_hv, _, err_hv = run_cmd_fn([base_py, '-m', 'venv', str(hub_venv_p)], timeout=90.0)
            if rc_hv == 0 and (hub_venv_p / 'bin' / 'pip').is_file():
                pip_args = (
                    [str(hub_venv_p / 'bin' / 'pip'), 'install', '--no-cache-dir', '-c', str(hub_req), '-r', str(hub_core_req)]
                    if hub_core_req.is_file()
                    else [str(hub_venv_p / 'bin' / 'pip'), 'install', '--no-cache-dir', '-r', str(hub_req)]
                )
                rc_hp = 1
                err_hp = ''
                pip_routes: list[str] = []
                for r_px in routes:
                    if r_px not in pip_routes:
                        pip_routes.append(r_px)
                if '' not in pip_routes:
                    pip_routes.append('')
                for r_px in pip_routes:
                    pip_env = {**os.environ}
                    if r_px:
                        pip_env['HTTP_PROXY'] = r_px
                        pip_env['HTTPS_PROXY'] = r_px
                    else:
                        for ek in ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy'):
                            pip_env.pop(ek, None)
                    rc_hp, _, err_hp = run_cmd_fn(pip_args, timeout=240.0, env=pip_env)
                    if rc_hp == 0:
                        break
                if rc_hp == 0:
                    if not root_prefix and cur_euid == 0:
                        with contextlib.suppress(KeyError, OSError):
                            pw_u = pwd.getpwnam('ubuntu')
                            os.chown(hub_venv_p, pw_u.pw_uid, pw_u.pw_gid)
                            for r_d, dirs_l, files_l in os.walk(hub_venv_p):
                                for dn in dirs_l:
                                    with contextlib.suppress(OSError):
                                        os.lchown(os.path.join(r_d, dn), pw_u.pw_uid, pw_u.pw_gid)
                                for fn in files_l:
                                    with contextlib.suppress(OSError):
                                        os.lchown(os.path.join(r_d, fn), pw_u.pw_uid, pw_u.pw_gid)
                    repaired.append('xiaozhi-hub .venv')
                else:
                    if hub_venv_p.is_dir() and not hub_venv_p.is_symlink():
                        shutil.rmtree(hub_venv_p, ignore_errors=True)
                    _add_err('venv', f'安装 xiaozhi-hub 依赖失败: {redact_secrets(err_hp)[:120]}')
            elif rc_hv != 0:
                if hub_venv_p.is_dir() and not hub_venv_p.is_symlink():
                    shutil.rmtree(hub_venv_p, ignore_errors=True)
                _add_err('venv', f'创建 xiaozhi-hub .venv 失败: {err_hv[:120]}')
            else:
                if hub_venv_p.is_dir() and not hub_venv_p.is_symlink():
                    shutil.rmtree(hub_venv_p, ignore_errors=True)
                _add_err('venv', 'xiaozhi-hub .venv 缺少 pip，请确认 python3-venv 已完整安装')

        if is_arm64:
            missing_prebuilt = [
                spec for spec in PREBUILT_ARM64_SPECS
                if not _resolve_path(spec[1], root_prefix).is_file()
            ]
            if missing_prebuilt:
                _step('prebuilt', 80, f"正在下载并校验 {len(missing_prebuilt)} 个 ARM64 硬件增强组件…")
                ref = _installed_repo_ref(st_dir)
                raw_base = PREBUILT_RAW_BASE.format(ref=ref)
                sums_map: dict[str, str] | None = None
                try:
                    sums_raw = download_fn(f'{raw_base}/SHA256SUMS', max_bytes=65536, proxy_routes=routes, timeout=20, total_timeout=60)
                    sums_map = _parse_sha256sums(sums_raw.decode('utf-8', errors='replace'))
                except Exception as exc:
                    if ref != 'main':
                        try:
                            sums_raw = download_fn(
                                f"{PREBUILT_RAW_BASE.format(ref='main')}/SHA256SUMS",
                                max_bytes=65536,
                                proxy_routes=routes,
                                timeout=20,
                                total_timeout=60,
                            )
                            raw_base = PREBUILT_RAW_BASE.format(ref='main')
                            sums_map = _parse_sha256sums(sums_raw.decode('utf-8', errors='replace'))
                        except Exception as exc2:
                            _add_err('prebuilt', f'下载硬件组件校验清单失败: {redact_secrets(exc2)[:120]}')
                    else:
                        _add_err('prebuilt', f'下载硬件组件校验清单失败: {redact_secrets(exc)[:120]}')

                need_ldconfig = False
                if sums_map is not None:
                    for fname, dst, mode, _desc in missing_prebuilt:
                        expected_sha = sums_map.get(fname)
                        if not expected_sha:
                            _add_err('prebuilt', f'SHA256SUMS 中缺少 {fname}')
                            continue
                        try:
                            blob = download_fn(f'{raw_base}/{fname}', max_bytes=8 * 1024 * 1024, proxy_routes=routes, timeout=30, total_timeout=120)
                        except Exception as dl_exc:
                            _add_err('prebuilt', f'下载 {fname} 失败: {redact_secrets(dl_exc)[:120]}')
                            continue
                        actual_sha = hashlib.sha256(blob).hexdigest().lower()
                        if actual_sha != expected_sha.lower():
                            _add_err('prebuilt', f'{fname} SHA256 校验不匹配，已拒绝写入')
                            continue
                        _atomic_write_bytes(_resolve_path(dst, root_prefix), blob, mode=mode)
                        repaired.append(fname)
                        if dst.endswith('.so'):
                            need_ldconfig = True
                if need_ldconfig and not root_prefix and cur_euid == 0:
                    ldcfg = _find_tool('ldconfig')
                    if ldcfg:
                        run_cmd_fn([ldcfg], timeout=10.0)

        wake_asr_dir = _resolve_path(WAKE_ASR_VERIFY_DIR, root_prefix)
        wake_asr_code_ok = _resolve_path(WAKE_ASR_VERIFY_CODE_FILE, root_prefix).is_file()
        wake_asr_ok = (wake_asr_dir / 'model.int8.onnx').is_file() and (wake_asr_dir / 'tokens.txt').is_file()
        if wake_asr_code_ok and not wake_asr_ok and (cur_euid == 0 or root_prefix):
            _step('wake_asr', 84, '正在下载并校验离线唤醒复核模型 (Paraformer-zh-small, ~74 MB)…')
            last_wa_pct = [84, 0.0]

            def _on_wa_prog(done_b: int, tot_b: int) -> None:
                denom = tot_b if tot_b > 0 else 77920048
                frac = min(1.0, done_b / denom) if denom > 0 else 0.3
                pct = min(90, 84 + int(round(frac * 6)))
                now_t = time.monotonic()
                if pct == last_wa_pct[0] and (now_t - last_wa_pct[1]) < 4.0:
                    return
                last_wa_pct[0] = pct
                last_wa_pct[1] = now_t
                done_mb = done_b / (1024 * 1024)
                _step('wake_asr', pct, f'正在下载离线唤醒复核模型（{done_mb:.1f} MB / 74.3 MB）…')

            ok_wa, inst_wa, msg_wa = ensure_wake_asr_verify_model(
                proxy_routes=routes,
                root_prefix=root_prefix,
                download_fn=download_fn,
                run_cmd_fn=run_cmd_fn,
                euid=cur_euid,
                restart_client=True,
                progress_cb=_on_wa_prog,
            )
            if inst_wa:
                repaired.append('wake-asr-verify')
            elif not ok_wa and '可用磁盘空间不足' not in msg_wa:
                _add_err('wake_asr', msg_wa)

        _step('sockets', 92, '正在检查系统控制套接字状态…')
        sc_bin = _find_tool('systemctl')
        if sc_bin and not root_prefix and cur_euid == 0:
            for sock_u, _desc in CONTROL_SOCKETS:
                if _unit_file_exists(sock_u, root_prefix) and not unit_active_fn(sock_u):
                    rc_s, _, err_s = run_cmd_fn([sc_bin, 'enable', '--now', sock_u], timeout=15.0)
                    if rc_s == 0:
                        repaired.append(sock_u)
                    else:
                        _add_err('sockets', f'启动 {sock_u} 失败: {err_s[:80]}')

        after = collect_deps_check(
            state_dir=st_dir,
            root_prefix=root_prefix,
            dpkg_query_fn=dpkg_query_fn,
            unit_active_fn=unit_active_fn,
            machine=mach,
            ubuntu_groups_fn=ubuntu_groups_fn,
        )
        miss_req = int((after.get('summary') or {}).get('missing_required') or 0)
        if errors:
            err_msg = '；'.join(errors)[:220]
            write_task_state(
                st_path,
                active=False,
                state='failed',
                step=first_err_step or 'prepare',
                progress=95 if miss_req else 100,
                finished_at=int(time.time()),
                message=f'部分依赖未补齐：{err_msg}',
                error=err_msg,
                repaired=repaired,
            )
            return 1

        done_msg = (
            f"已完成补齐（{', '.join(repaired)}），核心运行环境健康。"
            if repaired
            else '所有核心系统依赖与硬件组件均已就绪，无需额外补齐。'
        )
        write_task_state(
            st_path,
            active=False,
            state='done',
            step='done',
            progress=100,
            finished_at=int(time.time()),
            message=done_msg,
            error='',
            repaired=repaired,
        )
        return 0
    except Exception as exc:
        err_s = redact_secrets(str(exc) or type(exc).__name__)[:220]
        write_task_state(
            st_path,
            active=False,
            state='failed',
            finished_at=int(time.time()),
            message=f'依赖补齐失败：{err_s}',
            error=err_s,
            repaired=repaired,
        )
        return 1


def _find_mihomo_unit(root_prefix: str = '') -> Path | None:
    for p in ('/etc/systemd/system/mihomo.service', '/lib/systemd/system/mihomo.service', '/usr/lib/systemd/system/mihomo.service'):
        cand = _resolve_path(p, root_prefix)
        if cand.is_file():
            return cand
    return None


def _inspect_mihomo_config(cfg_path: Path) -> tuple[bool, bool, bool]:
    """Return (exists, has_external_controller, has_user_proxies)."""
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return False, False, False
    try:
        txt = cfg_path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return True, False, False
    has_ctrl = bool(re.search(r'(?m)^\s*external-controller\s*:', txt))
    has_proxies = False
    lines = txt.splitlines()
    for idx, ln in enumerate(lines):
        m = re.match(r'^\s*(?:proxies|proxy-providers)\s*:(.*)$', ln)
        if not m:
            continue
        rest = re.split(r'\s+#', m.group(1), maxsplit=1)[0].strip()
        if rest and not rest.startswith('#'):
            if rest.lower() not in ('[]', '{}', 'null', '~'):
                has_proxies = True
                break
            continue
        for nxt in lines[idx + 1:]:
            if not nxt.strip() or nxt.lstrip().startswith('#'):
                continue
            if re.match(r'^\s+(?:-\s+|\S+:)', nxt):
                has_proxies = True
            break
        if has_proxies:
            break
    return True, has_ctrl, has_proxies


def collect_clash_status(
    *,
    state_dir: Path | None = None,
    root_prefix: str = '',
    unit_active_fn=_default_unit_active,
    unit_enabled_fn=_default_unit_enabled,
    job_active_fn=None,
    plugin_enabled_fn=_mihomo_plugin_enabled,
    run_cmd_fn=_run_cmd,
    include_disk_bytes: bool = True,
) -> dict[str, object]:
    """Return current Clash (mihomo) core, panel, rules, service, and installer status."""
    st_dir = state_dir or _default_state_dir()
    bin_p = _resolve_path('/usr/bin/mihomo', root_prefix)
    bin_ok = bin_p.is_file() and os.access(bin_p, os.X_OK)
    version = ''
    if bin_ok and not root_prefix:
        rc_v, out_v, _ = run_cmd_fn([str(bin_p), '-v'], timeout=3.0)
        if rc_v == 0 and out_v:
            m = re.search(r'v\d+\.\d+\.\d+[^\s]*', out_v)
            version = m.group(0) if m else out_v.splitlines()[0][:64]

    unit_ok = _find_mihomo_unit(root_prefix) is not None
    ui_ok = (
        _resolve_path('/etc/mihomo/ui/index.html', root_prefix).is_file()
        or _resolve_path('/etc/mihomo/ui/200.html', root_prefix).is_file()
    )
    mmdb_ok = _resolve_path('/etc/mihomo/country.mmdb', root_prefix).is_file()
    geosite_ok = _resolve_path('/etc/mihomo/geosite.dat', root_prefix).is_file()
    cfg_exists, cfg_ctrl, cfg_proxies = _inspect_mihomo_config(_resolve_path('/etc/mihomo/config.yaml', root_prefix))
    plg_on = bool(plugin_enabled_fn())
    svc_active = bool(unit_active_fn('mihomo.service'))
    svc_enabled = bool(unit_enabled_fn('mihomo.service'))
    job_fn = (
        job_active_fn
        if job_active_fn is not None
        else (_default_job_unit_active if unit_active_fn is _default_unit_active else unit_active_fn)
    )
    inst_st = clear_stale_task_state(
        st_dir / 'clash-install-state.json',
        unit_active=bool(job_fn('thinksmart-clash-job.service')),
    )
    disk_bytes = _clash_reclaimable_bytes(root_prefix) if (include_disk_bytes and not inst_st.get('active')) else 0
    has_files = bool(bin_ok or unit_ok or ui_ok or mmdb_ok or geosite_ok or disk_bytes > 0)
    return {
        'ok': True,
        'installed': bool(bin_ok and unit_ok and ui_ok),
        'has_files': has_files,
        'disk_bytes': disk_bytes,
        'binary_ok': bin_ok,
        'version': version,
        'unit_ok': unit_ok,
        'ui_ok': ui_ok,
        'mmdb_ok': mmdb_ok,
        'geosite_ok': geosite_ok,
        'config_exists': cfg_exists,
        'config_has_controller': cfg_ctrl,
        'config_has_proxies': cfg_proxies,
        'service_active': svc_active,
        'service_enabled': svc_enabled,
        'plugin_enabled': plg_on,
        'installing': inst_st,
    }


_CLASH_DATA_FILES = (
    'country.mmdb', 'Country.mmdb',
    'geosite.dat', 'GeoSite.dat',
    'geoip.dat', 'GeoIP.dat',
    'cache.db', 'cache.db-wal', 'cache.db-shm',
)


def _unmask_mihomo_unit_if_devnull(root_prefix: str = '') -> None:
    unit_p = _resolve_path('/etc/systemd/system/mihomo.service', root_prefix)
    if unit_p.is_symlink():
        with contextlib.suppress(OSError):
            if os.readlink(unit_p) == '/dev/null':
                unit_p.unlink()


def _clash_reclaimable_bytes(root_prefix: str = '') -> int:
    """Measure reclaimable disk bytes occupied by Clash core, UI, and GeoIP/cache files (excludes user configs)."""
    total = 0
    for bp_s in ('/usr/bin/mihomo', '/usr/local/bin/mihomo'):
        bp = _resolve_path(bp_s, root_prefix)
        with contextlib.suppress(OSError):
            if not bp.is_symlink() and bp.is_file():
                total += int(bp.lstat().st_size)
    etc_m = _resolve_path('/etc/mihomo', root_prefix)
    if etc_m.is_dir() and not etc_m.is_symlink():
        total += _dir_tree_bytes(etc_m / 'ui')
        seen_inodes: set[tuple[int, int]] = set()
        for fn in _CLASH_DATA_FILES:
            fp = etc_m / fn
            with contextlib.suppress(OSError):
                st = fp.lstat()
                if stat.S_ISREG(st.st_mode):
                    key = (st.st_dev, st.st_ino)
                    if key not in seen_inodes:
                        seen_inodes.add(key)
                        total += int(st.st_size)
    return total


def run_clash_uninstall(
    *,
    state_dir: Path | None = None,
    root_prefix: str = '',
    run_cmd_fn=_run_cmd,
    unit_active_fn=_default_unit_active,
    unit_enabled_fn=_default_unit_enabled,
    job_active_fn=_default_job_unit_active,
    plugin_enabled_fn=_mihomo_plugin_enabled,
) -> dict[str, object]:
    """Uninstall Clash / Mihomo binary, MetaCubeXD UI, and GeoIP rules without removing system apt deps or user configs."""
    st_dir = state_dir or _default_state_dir()
    st_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    st_path = st_dir / 'clash-install-state.json'
    if not root_prefix and job_active_fn('thinksmart-clash-job.service'):
        return {'ok': False, 'error': 'Clash / Mihomo 正在安装中，请完成后再卸载'}

    etc_m = _resolve_path('/etc/mihomo', root_prefix)
    if etc_m.is_symlink():
        return {'ok': False, 'error': '拒绝操作符号链接目录 /etc/mihomo'}

    lock_p = st_dir / 'clash-sub.lock'
    with open(lock_p, 'a+b') as lock_f:
        if fcntl is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return {'ok': False, 'error': '正在处理 Clash 订阅任务，请稍候再卸载'}
        try:
            sc_bin = _find_tool('systemctl')
            if sc_bin and not root_prefix and os.geteuid() == 0:
                run_cmd_fn([sc_bin, 'disable', '--now', 'mihomo.service'], timeout=20.0)
                for _ in range(8):
                    if not unit_active_fn('mihomo.service'):
                        break
                    time.sleep(0.35)

            before_bytes = _clash_reclaimable_bytes(root_prefix)

            dpkg_bin = _find_tool('dpkg')
            if dpkg_bin and not root_prefix and os.geteuid() == 0:
                rc_q, out_q, _ = run_cmd_fn([dpkg_bin, '-s', 'mihomo'], timeout=8.0)
                if rc_q == 0 and 'not-installed' not in (out_q or ''):
                    env_dp = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive'}
                    run_cmd_fn([dpkg_bin, '-r', 'mihomo'], timeout=60.0, env=env_dp)

            _unmask_mihomo_unit_if_devnull(root_prefix)
            for bp_s in (
                '/usr/bin/mihomo',
                '/usr/local/bin/mihomo',
                '/etc/systemd/system/mihomo.service',
                '/usr/lib/systemd/system/mihomo.service',
                '/lib/systemd/system/mihomo.service',
            ):
                bp = _resolve_path(bp_s, root_prefix)
                if bp.exists() and not bp.is_symlink():
                    with contextlib.suppress(OSError):
                        bp.unlink()

            if sc_bin and not root_prefix and os.geteuid() == 0:
                run_cmd_fn([sc_bin, 'daemon-reload'], timeout=15.0)
                run_cmd_fn([sc_bin, 'reset-failed', 'mihomo.service'], timeout=5.0)

            extra_stage_freed = 0
            if etc_m.is_dir() and not etc_m.is_symlink():
                ui_d = etc_m / 'ui'
                if ui_d.exists() and not ui_d.is_symlink():
                    shutil.rmtree(ui_d, ignore_errors=True)
                for fn in _CLASH_DATA_FILES:
                    fp = etc_m / fn
                    if fp.is_symlink() or fp.is_file():
                        with contextlib.suppress(OSError):
                            fp.unlink()
                with contextlib.suppress(OSError):
                    for child in etc_m.iterdir():
                        if child.name.startswith(('.ui.staging', '.ui.flat', '.ui.old.', '.ui-stage.')) and not child.is_symlink():
                            extra_stage_freed += _dir_tree_bytes(child)
                            shutil.rmtree(child, ignore_errors=True)

            still_bin = any(
                _resolve_path(bp_s, root_prefix).exists() and not _resolve_path(bp_s, root_prefix).is_symlink()
                for bp_s in ('/usr/bin/mihomo', '/usr/local/bin/mihomo')
            )
            if still_bin:
                return {'ok': False, 'error': '无法删除 mihomo 主程序，请检查文件权限或磁盘状态后重试'}

            after_bytes = _clash_reclaimable_bytes(root_prefix)
            freed_bytes = max(0, before_bytes - after_bytes) + extra_stage_freed

            freed_mb = freed_bytes / (1024 * 1024)
            msg = (
                f'已卸载 Clash / Mihomo 内核、面板与规则库，共释放约 {freed_mb:.1f} MB 空间（节点订阅配置已保留，系统基础依赖未改动）。'
                if freed_bytes > 0
                else 'Clash / Mihomo 组件已清理完成。'
            )
            write_task_state(
                st_path,
                active=False,
                state='idle',
                step='idle',
                progress=0,
                finished_at=int(time.time()),
                message=msg,
                error='',
            )
            res = collect_clash_status(
                state_dir=st_dir,
                root_prefix=root_prefix,
                unit_active_fn=unit_active_fn,
                unit_enabled_fn=unit_enabled_fn,
                job_active_fn=job_active_fn,
                plugin_enabled_fn=plugin_enabled_fn,
                run_cmd_fn=run_cmd_fn,
            )
            res['freed_bytes'] = freed_bytes
            res['note'] = msg
            return res
        except Exception as exc:
            return {'ok': False, 'error': redact_secrets(str(exc) or type(exc).__name__)[:220]}
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)


def _select_mihomo_asset(release_meta: dict) -> tuple[str, str, str]:
    """Select (download_url, kind['deb'|'gz'], asset_name) for Linux arm64."""
    assets = release_meta.get('assets') if isinstance(release_meta, dict) else None
    if not isinstance(assets, list):
        raise RuntimeError('GitHub Release 缺少资产列表')

    deb_strict: list[tuple[str, str]] = []
    deb_any: list[tuple[str, str]] = []
    gz_strict: list[tuple[str, str]] = []
    for item in assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get('name') or '')
        url = str(item.get('browser_download_url') or '')
        if not name or not is_trusted_download_url(url):
            continue
        low = name.lower()
        if any(bad in low for bad in ('compatible', 'go120', 'alpha', 'beta', 'rc', 'sha256', '.sha', '.sig')):
            continue
        if re.fullmatch(r'mihomo-linux-arm64-v\d+\.\d+\.\d+\.deb', name):
            deb_strict.append((url, name))
        elif name.startswith('mihomo-linux-arm64-') and name.endswith('.deb'):
            deb_any.append((url, name))
        elif re.fullmatch(r'mihomo-linux-arm64-v\d+\.\d+\.\d+\.gz', name):
            gz_strict.append((url, name))

    if deb_strict:
        return deb_strict[0][0], 'deb', deb_strict[0][1]
    if deb_any:
        return deb_any[0][0], 'deb', deb_any[0][1]
    if gz_strict:
        return gz_strict[0][0], 'gz', gz_strict[0][1]
    raise RuntimeError('未在 MetaCubeX/mihomo 最新版本中找到 Linux ARM64 安装包')


def _safe_extract_ui_tar(tgz_bytes: bytes, ui_dir: Path) -> None:
    """Safely extract MetaCubeXD tarball and sync in-place to preserve ui_dir inode."""
    if ui_dir.is_symlink() or ui_dir.parent.is_symlink():
        raise RuntimeError(f'拒绝符号链接面板目录: {ui_dir}')
    ui_dir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    ui_dir.mkdir(mode=0o755, parents=True, exist_ok=True)

    staging = ui_dir.parent / '.ui.staging'
    if staging.is_symlink():
        raise RuntimeError(f'拒绝符号链接临时目录: {staging}')
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(mode=0o755, parents=True, exist_ok=True)

    max_members = 1500
    max_total_bytes = 64 * 1024 * 1024
    max_gzip_bytes = 80 * 1024 * 1024
    extracted_bytes = 0
    member_count = 0

    class _BoundedGzipFile(gzip.GzipFile):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._seen = 0

        def read(self, size: int = -1) -> bytes:
            rem = (max_gzip_bytes + 1) - self._seen
            if rem <= 0:
                raise RuntimeError('MetaCubeXD 压缩包解压后体积超出安全上限')
            req_n = rem if (size is None or size < 0 or size > rem) else size
            data = super().read(req_n)
            self._seen += len(data)
            if self._seen > max_gzip_bytes:
                raise RuntimeError('MetaCubeXD 压缩包解压后体积超出安全上限')
            return data

    stg_resolved = staging.resolve()
    try:
        with _BoundedGzipFile(fileobj=io.BytesIO(tgz_bytes), mode='rb') as gz_f:
            with tarfile.open(fileobj=gz_f, mode='r|') as tf:
                for m in tf:
                    member_count += 1
                    if member_count > max_members:
                        raise RuntimeError('MetaCubeXD 压缩包文件数超出安全上限')
                    if m.issym() or m.islnk() or m.ischr() or m.isblk() or m.isfifo() or getattr(m, 'sparse', None):
                        raise RuntimeError(f'MetaCubeXD 包含不允许的链接、稀疏或设备节点: {m.name}')
                    if m.name.startswith('/') or '\\' in m.name or '\x00' in m.name:
                        raise RuntimeError(f'MetaCubeXD 包含非法或绝对路径: {m.name}')
                    raw_rel = m.name[2:] if m.name.startswith('./') else m.name
                    raw_rel = raw_rel.lstrip('/')
                    if not raw_rel or raw_rel == '.':
                        continue
                    norm_rel = posixpath.normpath(raw_rel)
                    if norm_rel in ('', '.') or norm_rel == '..' or norm_rel.startswith('../'):
                        raise RuntimeError(f'MetaCubeXD 包含越界路径: {m.name}')
                    dst = (staging / norm_rel).resolve()
                    if not dst.is_relative_to(stg_resolved):
                        raise RuntimeError(f'MetaCubeXD 路径校验失败: {m.name}')
                    if m.isdir():
                        dst.mkdir(mode=0o755, parents=True, exist_ok=True)
                    elif m.isreg():
                        extracted_bytes += int(m.size or 0)
                        if extracted_bytes > max_total_bytes:
                            raise RuntimeError('MetaCubeXD 解压体积超出安全上限')
                        dst.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                        src_f = tf.extractfile(m)
                        if src_f is None:
                            raise RuntimeError(f'无法读取面板文件: {m.name}')
                        with src_f, open(dst, 'wb') as out_f:
                            shutil.copyfileobj(src_f, out_f)
                        os.chmod(dst, 0o644)
            # Drain remaining gzip stream to enforce gzip CRC32/ISIZE trailer verification
            while gz_f.read(65536):
                pass

        # Support either flat compressed-dist or single dist/ wrapper directory
        if not ((staging / 'index.html').is_file() or (staging / '200.html').is_file()):
            dist_sub = staging / 'dist'
            if dist_sub.is_dir() and ((dist_sub / 'index.html').is_file() or (dist_sub / '200.html').is_file()):
                flat_tmp = ui_dir.parent / '.ui.flat'
                if flat_tmp.exists():
                    shutil.rmtree(flat_tmp, ignore_errors=True)
                dist_sub.rename(flat_tmp)
                shutil.rmtree(staging, ignore_errors=True)
                flat_tmp.rename(staging)

        if not ((staging / 'index.html').is_file() or (staging / '200.html').is_file()):
            raise RuntimeError('MetaCubeXD 压缩包中缺少 index.html / 200.html')

        # Transactional in-place swap preserves ui_dir inode while keeping rollback on partial move failure
        old_backup = ui_dir.parent / f'.ui.old.{os.getpid()}'
        if old_backup.exists():
            shutil.rmtree(old_backup, ignore_errors=True)
        old_backup.mkdir(mode=0o755, parents=True, exist_ok=True)
        moved_old: list[str] = []
        moved_new: list[str] = []
        try:
            for child in list(ui_dir.iterdir()):
                shutil.move(str(child), str(old_backup / child.name))
                moved_old.append(child.name)
            for child in list(staging.iterdir()):
                shutil.move(str(child), str(ui_dir / child.name))
                moved_new.append(child.name)
        except Exception:
            for nm in moved_new:
                p_rm = ui_dir / nm
                with contextlib.suppress(OSError):
                    if p_rm.is_dir() and not p_rm.is_symlink():
                        shutil.rmtree(p_rm, ignore_errors=True)
                    else:
                        p_rm.unlink(missing_ok=True)
            for nm in moved_old:
                src_old = old_backup / nm
                if src_old.exists() or src_old.is_symlink():
                    with contextlib.suppress(OSError):
                        shutil.move(str(src_old), str(ui_dir / nm))
            raise
        finally:
            shutil.rmtree(old_backup, ignore_errors=True)
        for root_d, dirs, files in os.walk(ui_dir):
            with contextlib.suppress(OSError):
                os.chmod(root_d, 0o755)
            for dn in dirs:
                with contextlib.suppress(OSError):
                    os.chmod(os.path.join(root_d, dn), 0o755)
            for fn in files:
                with contextlib.suppress(OSError):
                    os.chmod(os.path.join(root_d, fn), 0o644)
    finally:
        if staging.exists():
            with contextlib.suppress(OSError):
                shutil.rmtree(staging, ignore_errors=True)


def _ensure_case_alias(target: Path, alias: Path) -> None:
    """Create alias symlink unless the filesystem already treats alias and target as the same inode."""
    if alias.is_symlink():
        with contextlib.suppress(OSError):
            if os.readlink(alias) in (target.name, str(target)):
                return
        alias.unlink()
    elif alias.exists():
        with contextlib.suppress(OSError):
            if target.exists() and os.path.samefile(alias, target):
                return
        alias.unlink()
    os.symlink(str(target), alias)


def run_clash_install(
    *,
    proxy_url: str = '',
    force: bool = False,
    state_dir: Path | None = None,
    root_prefix: str = '',
    download_fn=download_trusted_https,
    run_cmd_fn=_run_cmd,
    unit_active_fn=_default_unit_active,
    plugin_enabled_fn=_mihomo_plugin_enabled,
) -> int:
    """Download and install mihomo core, MetaCubeXD UI, GeoIP databases, and service unit."""
    del force
    st_dir = state_dir or _default_state_dir()
    st_path = st_dir / 'clash-install-state.json'
    st_dir.mkdir(mode=0o755, parents=True, exist_ok=True)

    norm_px, px_err = validate_proxy_url(proxy_url)
    if px_err:
        write_task_state(st_path, active=False, state='failed', step='prepare', progress=0, finished_at=int(time.time()), message=px_err, error=px_err)
        return 1

    routes = resolve_proxy_routes(norm_px)

    def _step(step: str, pct: int, msg: str) -> None:
        write_task_state(st_path, active=True, state='running', step=step, progress=pct, message=msg, error='')

    try:
        etc_mihomo = _resolve_path('/etc/mihomo', root_prefix)
        if etc_mihomo.is_symlink():
            raise RuntimeError('拒绝符号链接目录: /etc/mihomo')
        had_ui_before = (etc_mihomo / 'ui').is_dir()
        had_cfg_before = (etc_mihomo / 'config.yaml').is_file()

        _step('fetch_meta', 12, '正在获取 MetaCubeX / Mihomo 最新 ARM64 版本信息…')
        meta_raw = download_fn(
            MIHOMO_RELEASES_API,
            max_bytes=2 * 1024 * 1024,
            proxy_routes=routes,
            headers={'Accept': 'application/vnd.github+json'},
            timeout=20,
            total_timeout=60,
        )
        release_meta = json.loads(meta_raw.decode('utf-8'))
        asset_url, asset_kind, asset_name = _select_mihomo_asset(release_meta)

        _step('download_core', 28, f'正在下载内核 {asset_name}…')
        with tempfile.TemporaryDirectory(prefix='ts-mihomo-') as td:
            dl_p = Path(td) / asset_name
            download_fn(asset_url, max_bytes=48 * 1024 * 1024, dest_file=dl_p, proxy_routes=routes, timeout=45, total_timeout=240)
            dpkg_bin = ''
            core_bytes = b''
            if asset_kind == 'deb':
                dpkg_deb = _find_tool('dpkg-deb')
                if dpkg_deb:
                    rc_chk, _, err_chk = run_cmd_fn([dpkg_deb, '--info', str(dl_p)], timeout=10.0)
                    if rc_chk != 0:
                        raise RuntimeError(f'下载的 deb 包校验失败: {err_chk[:120]}')
                dpkg_bin = _find_tool('dpkg')
                if not dpkg_bin:
                    raise RuntimeError('缺少 dpkg 命令，无法安装 .deb 内核包')
            else:
                with gzip.open(dl_p, 'rb') as gz_f:
                    core_bytes = gz_f.read(64 * 1024 * 1024 + 1)
                if len(core_bytes) > 64 * 1024 * 1024:
                    raise RuntimeError('mihomo 二进制解压体积超出安全上限')
                if not core_bytes.startswith(b'\x7fELF'):
                    raise RuntimeError('mihomo 解压结果不是有效的 Linux ELF 可执行文件')

            _step('download_ui', 48, '正在下载 MetaCubeXD 控制面板…')
            tgz_bytes = download_fn(METACUBEXD_TAR_URL, max_bytes=32 * 1024 * 1024, proxy_routes=routes, timeout=45, total_timeout=240)

            _step('download_geo', 66, '正在下载规则数据库（country.mmdb / geosite.dat）…')
            mmdb_bytes = download_fn(COUNTRY_MMDB_URL, max_bytes=32 * 1024 * 1024, proxy_routes=routes, timeout=45, total_timeout=240)
            geo_bytes = download_fn(GEOSITE_DAT_URL, max_bytes=32 * 1024 * 1024, proxy_routes=routes, timeout=45, total_timeout=240)

            _step('install_core', 80, f'正在安装 {asset_name} 并部署面板与规则库…')
            if asset_kind == 'deb':
                env_dp = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive'}
                dp_cmd = [
                    dpkg_bin,
                    '--force-confdef',
                    '--force-confold',
                    *(['--root', root_prefix] if root_prefix else []),
                    '-i',
                    str(dl_p),
                ]
                rc_dp, out_dp, err_dp = run_cmd_fn(dp_cmd, timeout=90.0, env=env_dp)
                if rc_dp != 0:
                    raise RuntimeError(f'安装 {asset_name} 失败: {redact_secrets(err_dp or out_dp)[:160]}')
            else:
                _atomic_write_bytes(_resolve_path('/usr/bin/mihomo', root_prefix), core_bytes, mode=0o755)

        _unmask_mihomo_unit_if_devnull(root_prefix)
        if _find_mihomo_unit(root_prefix) is None:
            _atomic_write_text(_resolve_path('/etc/systemd/system/mihomo.service', root_prefix), MIHOMO_SYSTEMD_UNIT, mode=0o644)

        etc_mihomo.mkdir(mode=0o700, parents=True, exist_ok=True)
        _safe_extract_ui_tar(tgz_bytes, etc_mihomo / 'ui')

        _atomic_write_bytes(etc_mihomo / 'country.mmdb', mmdb_bytes, mode=0o644, dir_mode=0o700)
        _ensure_case_alias(etc_mihomo / 'country.mmdb', etc_mihomo / 'Country.mmdb')

        _atomic_write_bytes(etc_mihomo / 'geosite.dat', geo_bytes, mode=0o644, dir_mode=0o700)
        _ensure_case_alias(etc_mihomo / 'geosite.dat', etc_mihomo / 'GeoSite.dat')

        _step('config_service', 92, '正在检查配置文件并启动 mihomo 服务…')
        sub_lock_p = st_dir / 'clash-sub.lock'
        with open(sub_lock_p, 'a+', encoding='utf-8') as sub_lock_f:
            if fcntl is not None:
                fcntl.flock(sub_lock_f.fileno(), fcntl.LOCK_EX)
            try:
                cfg_p = etc_mihomo / 'config.yaml'
                cfg_exists, cfg_ctrl, cfg_proxies = _inspect_mihomo_config(cfg_p)
                if not cfg_exists or (not cfg_ctrl and not cfg_proxies):
                    _atomic_write_text(cfg_p, MIHOMO_CONFIG_TEMPLATE, mode=0o600, dir_mode=0o700)

                plg_on = bool(plugin_enabled_fn())
                sc_bin = _find_tool('systemctl')
                if sc_bin and not root_prefix and os.geteuid() == 0:
                    run_cmd_fn([sc_bin, 'daemon-reload'], timeout=15.0)
                    if plg_on:
                        run_cmd_fn([sc_bin, 'enable', 'mihomo.service'], timeout=12.0)
                        rc_r, out_r, err_r = run_cmd_fn([sc_bin, 'restart', 'mihomo.service'], timeout=25.0)
                        if rc_r != 0:
                            raise RuntimeError(f'启动 mihomo.service 失败: {redact_secrets(err_r or out_r)[:160]}')

                svc_up = False
                if plg_on:
                    real_systemd = (not root_prefix and os.geteuid() == 0 and unit_active_fn is _default_unit_active)
                    if real_systemd:
                        for _ in range(12):
                            if unit_active_fn('mihomo.service') and _tcp_reachable('127.0.0.1', 9090, timeout=0.5):
                                svc_up = True
                                break
                            time.sleep(0.4)
                    else:
                        svc_up = bool(unit_active_fn('mihomo.service'))
                if plg_on and not root_prefix and os.geteuid() == 0 and not svc_up:
                    raise RuntimeError('mihomo.service 未进入运行状态或 9090 面板端口未监听，请检查配置或系统日志')
            finally:
                if fcntl is not None:
                    with contextlib.suppress(OSError):
                        fcntl.flock(sub_lock_f.fileno(), fcntl.LOCK_UN)

        msg = (
            'Clash / Mihomo 安装与启动完成！可在面板中导入订阅或切换节点。'
            if plg_on
            else 'Clash 装好了。它的开关还关着，到「功能开关」里打开「网络代理」就能用。'
        )
        write_task_state(
            st_path,
            active=False,
            state='done',
            step='done',
            progress=100,
            finished_at=int(time.time()),
            message=msg,
            error='',
        )
        need_admin_restart = (not had_ui_before or not had_cfg_before)
        if sc_bin and not root_prefix and os.geteuid() == 0 and unit_active_fn('thinksmart-admin.service'):
            rc_pid, out_pid, _ = run_cmd_fn([sc_bin, 'show', '-p', 'MainPID', '--value', 'thinksmart-admin.service'], timeout=4.0)
            if rc_pid == 0:
                pid_s = (out_pid or '').strip()
                if pid_s.isdigit() and int(pid_s) > 1:
                    with contextlib.suppress(OSError):
                        mi_txt = Path(f'/proc/{pid_s}/mountinfo').read_text(encoding='utf-8', errors='replace')
                        ui_lines = [ln for ln in mi_txt.splitlines() if '/run/thinksmart-admin/clash-ui' in ln]
                        if not ui_lines or any('//deleted' in ln for ln in ui_lines):
                            need_admin_restart = True
            if need_admin_restart:
                sd_run = _find_tool('systemd-run')
                if sd_run:
                    run_cmd_fn(
                        [sd_run, '--on-active=3s', '--collect', '--quiet', sc_bin, 'try-restart', 'thinksmart-admin.service'],
                        timeout=10.0,
                    )
        return 0
    except Exception as exc:
        err_s = redact_secrets(str(exc) or type(exc).__name__)[:220]
        write_task_state(
            st_path,
            active=False,
            state='failed',
            finished_at=int(time.time()),
            message=f'Clash 安装失败：{err_s}',
            error=err_s,
        )
        return 1


def _parse_semver_tuple(raw: str) -> tuple[int, ...] | None:
    s = str(raw or '').strip()
    if not s:
        return None
    # Prefer standard dotted semver (e.g. v1.19.35, 2.0.0) without grabbing stray numbers in alpha-9c8a2f / arm64-v2
    m = re.search(r'(?:^|[^0-9A-Za-z])v?(\d+)\.(\d+)(?:\.(\d+))?', s, re.IGNORECASE)
    if m:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))
    # Fallback: anchored major-only version token (e.g. "v2", "v2-rc1")
    m_maj = re.fullmatch(r'v?(\d+)(?:-[0-9A-Za-z._-]+)?', s, re.IGNORECASE)
    if m_maj:
        return (int(m_maj.group(1)), 0, 0)
    return None


def _is_version_newer(latest: str, current: str) -> bool:
    lat = str(latest or '').strip()
    cur = str(current or '').strip()
    if not lat or not cur:
        return False
    lt = _parse_semver_tuple(lat)
    ct = _parse_semver_tuple(cur)
    if lt is not None and ct is not None:
        if lt != ct:
            return lt > ct
        # Same numeric tuple: treat stable release as newer than prerelease (e.g. v1.19.35 > v1.19.35-beta.1)
        return ('-' in cur) and ('-' not in lat)
    return lat.lstrip('vV') != cur.lstrip('vV')


def latest_muse_sdk_commit(proxy_url: str = '') -> str:
    """Resolve main once so Git and archive retries install exactly the same tree."""
    raw = download_trusted_https(
        MUSE_SDK_COMMIT_API, max_bytes=1024 * 1024, proxy_routes=resolve_proxy_routes(proxy_url),
        headers={'Accept': 'application/vnd.github+json'}, timeout=8, total_timeout=22,
    )
    sha = str(json.loads(raw).get('sha') or '').lower()
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('无法确认 Meta 官方 Muse SDK 提交版本')
    return sha


def read_muse_sdk_meta(root_prefix: str = '', *, venv: Path | None = None) -> tuple[str, str]:
    """Read installed Muse SDK version and git commit SHA from /opt/musegadget/venv dist-info."""
    ver = ''
    commit = ''
    venv = venv or _resolve_path('/opt/musegadget/venv', root_prefix)
    lib_dir = venv / 'lib'
    if not lib_dir.is_dir():
        return ver, commit
    try:
        for meta_p in sorted(lib_dir.glob('python*/site-packages/musegadget-*.dist-info/METADATA')):
            if not meta_p.is_file() or meta_p.is_symlink():
                continue
            for ln in meta_p.read_text(encoding='utf-8', errors='ignore').splitlines()[:40]:
                if ln.startswith('Version:'):
                    ver = ln.split(':', 1)[1].strip()[:32]
                    break
            du_p = meta_p.parent / 'direct_url.json'
            if du_p.is_file() and not du_p.is_symlink():
                try:
                    du = json.loads(du_p.read_text(encoding='utf-8', errors='ignore'))
                    cid = str(((du.get('vcs_info') or {}).get('commit_id') or '')).strip()
                    if re.fullmatch(r'[0-9a-fA-F]{7,40}', cid):
                        commit = cid.lower()
                except Exception:
                    pass
            if ver or commit:
                break
    except OSError:
        pass
    # A GitHub archive or a prebuilt wheel has no VCS entry in direct_url.json.
    receipt = venv / '.thinksmart-sdk.json'
    if ver and not commit:
        try:
            if receipt.is_file() and not receipt.is_symlink():
                data = json.loads(receipt.read_text(encoding='utf-8'))
                sha = data.get('commit') if isinstance(data, dict) else None
                if isinstance(sha, str) and re.fullmatch(r'[0-9a-f]{40}', sha):
                    commit = sha
        except (ValueError, OSError):
            pass
    return ver, commit


def check_components_updates(
    *,
    proxy_url: str = '',
    state_dir: Path | None = None,
    root_prefix: str = '',
    download_fn=download_trusted_https,
    run_cmd_fn=_run_cmd,
) -> dict[str, object]:
    """Check upstream latest versions for Clash / Mihomo and Meta Muse SDK (on-demand)."""
    norm_px, px_err = validate_proxy_url(proxy_url)
    if px_err:
        return {'ok': False, 'error': px_err}
    routes = resolve_proxy_routes(norm_px)
    checked_at = int(time.time())

    # 1. Clash / Mihomo latest release check
    clash_st = collect_clash_status(state_dir=state_dir, root_prefix=root_prefix, run_cmd_fn=run_cmd_fn, include_disk_bytes=False)
    cur_clash_ver = str(clash_st.get('version') or '').strip()
    clash_base: dict[str, object] = {
        'ok': False,
        'installed': bool(clash_st.get('installed')),
        'installed_version': cur_clash_ver,
        'latest_version': '',
        'published_at': '',
        'update_available': False,
        'error': '',
    }
    clash_slot: list[dict[str, object]] = []

    def _check_clash() -> None:
        res = dict(clash_base)
        try:
            raw_rel = download_fn(
                MIHOMO_RELEASES_API,
                max_bytes=2 * 1024 * 1024,
                proxy_routes=routes,
                headers={'Accept': 'application/vnd.github+json'},
                timeout=10,
                total_timeout=22,
            )
            rel = json.loads(raw_rel.decode('utf-8'))
            tag = str(rel.get('tag_name') or '').strip()
            res['latest_version'] = tag
            res['published_at'] = str(rel.get('published_at') or '')[:20]
            res['ok'] = bool(tag)
            if tag and res['installed'] and cur_clash_ver:
                res['update_available'] = _is_version_newer(tag, cur_clash_ver)
        except Exception as exc:
            res['error'] = redact_secrets(str(exc) or type(exc).__name__)[:160]
        clash_slot.append(res)

    # 2. Meta Muse SDK latest commit on main branch
    muse_py = _resolve_path('/opt/musegadget/venv/bin/python', root_prefix)
    muse_installed = muse_py.is_file()
    muse_ver, muse_commit = read_muse_sdk_meta(root_prefix=root_prefix) if muse_installed else ('', '')
    muse_base: dict[str, object] = {
        'ok': False,
        'installed': muse_installed,
        'installed_version': muse_ver,
        'installed_commit': muse_commit,
        'latest_commit': '',
        'latest_date': '',
        'update_available': False,
        'error': '',
    }
    muse_slot: list[dict[str, object]] = []

    def _check_muse() -> None:
        res = dict(muse_base)
        try:
            raw_cm = download_fn(
                MUSE_SDK_COMMIT_API,
                max_bytes=1 * 1024 * 1024,
                proxy_routes=routes,
                headers={'Accept': 'application/vnd.github+json'},
                timeout=10,
                total_timeout=22,
            )
            cm = json.loads(raw_cm.decode('utf-8'))
            sha = str(cm.get('sha') or '').strip().lower()
            cdate = str((((cm.get('commit') or {}).get('committer') or {}).get('date') or ''))[:20]
            if re.fullmatch(r'[0-9a-f]{7,40}', sha):
                res['latest_commit'] = sha
                res['latest_date'] = cdate
                res['ok'] = True
                if muse_installed and muse_commit:
                    res['update_available'] = not (sha.startswith(muse_commit) or muse_commit.startswith(sha))
                elif muse_installed:
                    res['update_available'] = True
                    res['commit_unknown'] = True
        except Exception as exc:
            res['error'] = redact_secrets(str(exc) or type(exc).__name__)[:160]
        muse_slot.append(res)

    # 3. Study Local Vision Engine latest release asset check
    sl_st = collect_study_local_status(state_dir=state_dir, root_prefix=root_prefix, include_disk_bytes=False)
    cur_sl_ver = str(sl_st.get('version') or '').strip()
    cur_sl_tag = str(sl_st.get('release_tag') or '').strip()
    cur_sl_sha = str(sl_st.get('bundle_sha256') or '').strip().lower()
    sl_base: dict[str, object] = {
        'ok': False,
        'installed': bool(sl_st.get('installed')),
        'installed_version': cur_sl_ver,
        'installed_tag': cur_sl_tag,
        'latest_version': '',
        'latest_tag': '',
        'asset_name': '',
        'asset_size': 0,
        'update_available': False,
        'error': '',
    }
    sl_slot: list[dict[str, object]] = []

    def _check_study_local() -> None:
        res = dict(sl_base)
        try:
            raw_rels = download_fn(
                STUDY_LOCAL_RELEASES_API,
                max_bytes=2 * 1024 * 1024,
                proxy_routes=routes,
                headers={'Accept': 'application/vnd.github+json'},
                timeout=10,
                total_timeout=22,
            )
            rels = json.loads(raw_rels.decode('utf-8'))
            picked = _select_study_local_asset(rels if isinstance(rels, list) else [])
            if picked is None:
                res['ok'] = True
                res['error'] = 'GitHub Release 尚未发布本机视觉离线包资产'
            else:
                tag, a_name, _a_url, a_size, sha_hex, _sha_url, a_ver = picked
                res['ok'] = True
                res['latest_tag'] = tag
                res['latest_version'] = a_ver or tag
                res['asset_name'] = a_name
                res['asset_size'] = int(a_size or 0)
                if res['installed']:
                    if cur_sl_sha and sha_hex and cur_sl_sha == sha_hex.lower():
                        res['update_available'] = False
                    elif cur_sl_tag and tag:
                        res['update_available'] = _is_version_newer(tag, cur_sl_tag) if tag != cur_sl_tag else False
                    elif cur_sl_ver and a_ver:
                        res['update_available'] = _is_version_newer(a_ver, cur_sl_ver)
        except Exception as exc:
            res['error'] = redact_secrets(str(exc) or type(exc).__name__)[:160]
        sl_slot.append(res)

    t_c = threading.Thread(target=_check_clash, daemon=True)
    t_m = threading.Thread(target=_check_muse, daemon=True)
    t_s = threading.Thread(target=_check_study_local, daemon=True)
    t_c.start()
    t_m.start()
    t_s.start()
    deadline = time.monotonic() + 24.0
    t_c.join(timeout=max(0.0, deadline - time.monotonic()))
    t_m.join(timeout=max(0.0, deadline - time.monotonic()))
    t_s.join(timeout=max(0.0, deadline - time.monotonic()))

    clash_info = clash_slot[0] if clash_slot else {**clash_base, 'error': '检查 Clash 版本超时，请稍后重试'}
    muse_info = muse_slot[0] if muse_slot else {**muse_base, 'error': '检查 Muse SDK 版本超时，请稍后重试'}
    sl_info = sl_slot[0] if sl_slot else {**sl_base, 'error': '查离线看图的版本超时了，过一会儿再试'}

    any_ok = bool(clash_info['ok'] or muse_info['ok'] or sl_info['ok'])
    updates_cnt = (
        int(bool(clash_info['update_available']))
        + int(bool(muse_info['update_available']))
        + int(bool(sl_info['update_available']))
    )
    return {
        'ok': any_ok,
        'checked_at': checked_at,
        'updates_count': updates_cnt,
        'clash': clash_info,
        'muse': muse_info,
        'study_local': sl_info,
        'error': '' if any_ok else (str(clash_info['error'] or muse_info['error'] or sl_info['error'] or '检查组件更新失败')),
    }


# ============================== Clash 订阅导入与管理 ==============================

CLASH_SUB_MAX_BYTES = 2 * 1024 * 1024  # 2 MiB max Clash/Mihomo YAML config
CLASH_SUB_META_PATH = '/etc/mihomo/subscription.json'
CLASH_SUB_META_BAK_PATH = '/etc/mihomo/subscription.json.bak'
CLASH_CONFIG_PATH = '/etc/mihomo/config.yaml'
CLASH_CONFIG_BAK_PATH = '/etc/mihomo/config.yaml.bak'
_CLASH_SUB_SAFE_QUERY_KEYS = frozenset({'flag', 'target', 'type', 'ver', 'emoji', 'udp', 'scv', 'tfo', 'list'})
_CLASH_PROVIDER_SAFE_PATH_RE = re.compile(r'^[A-Za-z0-9._/-]+$')


def _is_blocked_sub_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return bool(
        ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
        or ip_obj.is_reserved
    )


def validate_clash_subscription_url(raw: object) -> tuple[str, str | None]:
    """Validate Clash/Mihomo subscription HTTP(S) URL with SSRF loopback/link-local guards."""
    s = str(raw or '').strip()
    if not s:
        return '', '请输入 Clash / Mihomo 订阅链接'
    if len(s) > 2048 or any(ch.isspace() or ord(ch) < 32 for ch in s):
        return '', '订阅链接格式无效（长度超限或包含空白/控制字符）'
    try:
        sp = urllib.parse.urlsplit(s)
    except ValueError:
        return '', '订阅链接格式无效'
    if sp.scheme.lower() not in ('http', 'https') or not sp.hostname:
        return '', '订阅链接必须以 http:// 或 https:// 开头'
    if sp.username is not None or sp.password is not None:
        return '', '订阅链接不支持内嵌账号密码'
    host = sp.hostname.lower().rstrip('.')
    if not host or '%' in host:
        return '', '订阅链接主机名无效'
    if host in _LOOPBACK_HOST_NAMES or host.endswith('.localhost'):
        return '', '订阅链接不能指向本机地址'
    try:
        port = sp.port
    except ValueError:
        return '', '订阅链接端口无效'
    if port is not None and not (1 <= port <= 65535):
        return '', '订阅链接端口无效'
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_blocked_sub_ip(ip_obj):
            return '', '订阅链接不能指向本机回环或链路本地地址'
    elif _is_noncanonical_numeric_host(host):
        return '', '订阅链接不支持非常规数字格式的主机名'
    return s, None


def mask_subscription_url(url: str) -> str:
    """Return a display-safe masked subscription URL with tokens/secrets redacted."""
    s = str(url or '').strip()
    if not s:
        return ''
    try:
        sp = urllib.parse.urlsplit(s)
    except ValueError:
        return '***'
    netloc = sp.hostname or ''
    if sp.port:
        netloc = f'{netloc}:{sp.port}'
    segs = [seg for seg in (sp.path or '').split('/') if seg]
    masked_segs: list[str] = []
    for idx, seg in enumerate(segs):
        prev = segs[idx - 1].lower() if idx > 0 else ''
        if prev in ('link', 'sub', 'subscribe', 'token', 's') or len(seg) >= 16:
            masked_segs.append(seg[:3] + '***' if len(seg) > 6 else '***')
        else:
            masked_segs.append(seg)
    path_s = '/' + '/'.join(masked_segs) if masked_segs else ''
    query_s = ''
    if sp.query:
        pairs = urllib.parse.parse_qsl(sp.query, keep_blank_values=True)
        q_parts = []
        for k, v in pairs[:8]:
            if k.lower() in _CLASH_SUB_SAFE_QUERY_KEYS and len(v) <= 24:
                q_parts.append(f'{k}={v}')
            else:
                q_parts.append(f'{k}=****')
        query_s = '?' + '&'.join(q_parts)
    return f'{sp.scheme}://{netloc}{path_s}{query_s}'


def parse_subscription_userinfo(header_val: object) -> dict[str, int]:
    """Parse standard Clash Subscription-Userinfo header into bounded non-negative ints."""
    out: dict[str, int] = {}
    raw = str(header_val or '').strip()
    if not raw:
        return out
    for part in raw.split(';'):
        k, sep, v = part.strip().partition('=')
        if not sep:
            continue
        kl = k.strip().lower()
        if kl not in ('upload', 'download', 'total', 'expire'):
            continue
        try:
            num = int(float(v.strip()))
        except (TypeError, ValueError):
            continue
        if num >= 0:
            out[kl] = num
    return out


def _read_mihomo_secret(cfg_path: Path) -> str:
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return ''
    try:
        for line in cfg_path.read_text(encoding='utf-8', errors='replace').splitlines():
            m = re.match(r'^secret:[ \t]*(.*?)[ \t]*$', line.rstrip('\r\n'))
            if not m:
                continue
            v = m.group(1)
            if v[:1] in ('"', "'"):
                q = v[0]
                end = v.find(q, 1)
                v = v[1:end] if end > 0 else v[1:]
            else:
                v = re.split(r'\s+#', v, maxsplit=1)[0].strip()
            return v
    except OSError:
        pass
    return ''


def _count_mihomo_yaml_stats(cfg_path: Path) -> dict[str, int]:
    stats = {'proxy_count': 0, 'provider_count': 0, 'group_count': 0}
    if not cfg_path.is_file() or cfg_path.is_symlink():
        return stats
    try:
        import yaml  # type: ignore
        loader = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)
        data = yaml.load(cfg_path.read_text(encoding='utf-8', errors='replace'), Loader=loader)
        if isinstance(data, dict):
            if isinstance(data.get('proxies'), list):
                stats['proxy_count'] = len(data['proxies'])
            if isinstance(data.get('proxy-providers'), dict):
                stats['provider_count'] = len(data['proxy-providers'])
            if isinstance(data.get('proxy-groups'), list):
                stats['group_count'] = len(data['proxy-groups'])
    except Exception:
        pass
    return stats


def _sanitize_provider_paths(mapping: object, subdir: str) -> None:
    """Confine proxy-providers / rule-providers file paths strictly under ./<subdir>/ and validate HTTP URLs."""
    if not isinstance(mapping, dict):
        return
    prefix = f'{subdir}/'
    for name, item in mapping.items():
        if not isinstance(item, dict):
            continue
        ptype = str(item.get('type') or '').strip().lower()
        if ptype == 'http' and item.get('url') is not None:
            u_norm, u_err = validate_clash_subscription_url(item.get('url'))
            if u_err or not u_norm:
                raise RuntimeError(f'订阅中的 Provider ({name}) URL 不安全：{u_err}')
            _verify_sub_host_dns(u_norm, allow_resolve_fail=True)
        hc = item.get('health-check')
        if isinstance(hc, dict) and hc.get('url') is not None:
            hc_u, hc_err = validate_clash_subscription_url(hc.get('url'))
            if hc_err or not hc_u:
                raise RuntimeError(f'订阅中的 Provider ({name}) health-check URL 不安全：{hc_err}')
            _verify_sub_host_dns(hc_u, allow_resolve_fail=True)
        raw_p = item.get('path')
        if raw_p is None:
            continue
        if not isinstance(raw_p, str):
            raise RuntimeError(f'Provider {name} 的 path 字段类型无效')
        s = raw_p.strip()
        if not s:
            item.pop('path', None)
            continue
        if '\\' in s or '\x00' in s or s.startswith('/'):
            raise RuntimeError(f'订阅中的 Provider ({name}) 包含不安全的绝对或非法路径，已拒绝')
        raw_parts = [part for part in s.split('/') if part]
        if any(part == '..' for part in raw_parts):
            raise RuntimeError(f'订阅中的 Provider ({name}) 包含越界路径，已拒绝')
        while s.startswith('./'):
            s = s[2:]
        norm = posixpath.normpath(s)
        if not norm or norm in ('.', '..') or norm.startswith('../') or '/..' in norm or norm.startswith('/'):
            raise RuntimeError(f'订阅中的 Provider ({name}) 包含越界路径，已拒绝')
        norm_segs = [seg for seg in norm.split('/') if seg]
        safe_ascii = bool(_CLASH_PROVIDER_SAFE_PATH_RE.fullmatch(norm)) and all(not seg.startswith('.') for seg in norm_segs)
        if safe_ascii and norm.startswith(prefix) and len(norm) > len(prefix):
            confined = norm
        elif safe_ascii and '/' not in norm:
            confined = f'{prefix}{norm}'
        else:
            safe_base = re.sub(r'[^A-Za-z0-9._-]+', '_', str(name or 'provider')).strip('._-')[:36] or 'provider'
            digest = hashlib.sha256(f'{name}\x00{raw_p}'.encode('utf-8', errors='replace')).hexdigest()[:8]
            ext = '.mrs' if norm.lower().endswith('.mrs') else '.yaml'
            confined = f'{prefix}{safe_base}_{digest}{ext}'
        item['path'] = f'./{confined}'


def _assert_yaml_tree_bounded(obj: object, *, max_nodes: int = 120_000, max_depth: int = 32) -> None:
    """Walk expanded YAML graph without container memoization to block Billion-Laughs alias DAG bombs."""
    seen_nodes = 0
    stack: list[tuple[object, int, bool]] = [(obj, 0, False)]
    ancestors: set[int] = set()
    while stack:
        cur, depth, leaving = stack.pop()
        if leaving:
            ancestors.discard(id(cur))
            continue
        seen_nodes += 1
        if seen_nodes > max_nodes:
            raise RuntimeError('YAML 结构过于庞大或包含过度别名展开，已拒绝解析')
        if isinstance(cur, (dict, list, tuple)):
            if depth >= max_depth:
                raise RuntimeError('YAML 嵌套层级过深，已拒绝解析')
            cid = id(cur)
            if cid in ancestors:
                raise RuntimeError('YAML 包含循环引用，已拒绝解析')
            ancestors.add(cid)
            stack.append((cur, depth, True))
            if isinstance(cur, dict):
                for k, v in cur.items():
                    stack.append((v, depth + 1, False))
                    stack.append((k, depth + 1, False))
            else:
                for item in cur:
                    stack.append((item, depth + 1, False))


def _load_clash_yaml_bounded(txt: str):
    import yaml  # type: ignore

    base_loader = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)
    max_nodes = 120_000

    class _BoundedSafeLoader(base_loader):  # type: ignore[misc,valid-type]
        _node_cnt = 0

        def construct_object(self, node, deep=False):
            self._node_cnt += 1
            if self._node_cnt > max_nodes:
                raise RuntimeError('YAML 结构过于庞大或包含过度别名展开，已拒绝解析')
            return super().construct_object(node, deep=deep)

    loaded = yaml.load(txt, Loader=_BoundedSafeLoader)
    _assert_yaml_tree_bounded(loaded, max_nodes=max_nodes)
    return loaded


def _sanitize_dns_listen(dns_obj: dict) -> bool:
    """Drop dns.listen if it binds outside loopback or collides with privileged/internal ports."""
    raw = dns_obj.get('listen')
    if raw is None:
        return False
    s = str(raw).strip()
    if not s:
        dns_obj.pop('listen', None)
        return False
    try:
        sp = urllib.parse.urlsplit('dns://' + s)
        host = (sp.hostname or '').lower().rstrip('.')
        port = sp.port
    except ValueError:
        dns_obj.pop('listen', None)
        return True
    if host not in ('127.0.0.1', '::1') or port is None or port < 1024 or port == 5353 or port in _PROTECTED_PROXY_LOOPBACK_PORTS or port == 7890:
        dns_obj.pop('listen', None)
        return True
    return False


def normalize_clash_config_yaml(
    raw_text: str,
    *,
    existing_secret: str = '',
) -> tuple[str, dict[str, int], list[str]]:
    """Validate and normalize Clash/Mihomo YAML while preserving ThinkSmart local ports & controller."""
    if not isinstance(raw_text, str):
        raise RuntimeError('配置内容必须为文本')
    txt = raw_text.lstrip('\ufeff').strip()
    if not txt:
        raise RuntimeError('订阅或配置内容为空')
    if len(txt.encode('utf-8')) > CLASH_SUB_MAX_BYTES:
        raise RuntimeError(f'配置体积超过上限（最大 {CLASH_SUB_MAX_BYTES // (1024 * 1024)} MiB）')

    head_low = txt[:512].lower()
    if head_low.startswith(('<!doctype html', '<html', '<?xml')) or ('<html' in head_low and '<head' in head_low):
        raise RuntimeError('订阅返回的是网页（HTML）而非 Clash YAML 配置，请检查订阅链接是否有效或已过期')
    if re.match(r'^(?:vmess|vless|ss|ssr|trojan|hysteria2?|tuic)://', txt, re.I):
        raise RuntimeError('内容为原始节点 URI 列表而非 Clash YAML，请使用机场提供的 Clash / Mihomo 订阅链接')
    if '\n' not in txt and ':' not in txt[:120] and re.fullmatch(r'[A-Za-z0-9+/=_-]{32,}', txt):
        raise RuntimeError('订阅内容疑似 Base64 通用格式而非 Clash YAML，请选用机场的 Clash / Mihomo 专用订阅链接')

    try:
        import yaml  # type: ignore
    except ImportError as exc:
        raise RuntimeError(f'缺少 PyYAML 解析依赖: {exc}') from exc

    try:
        data = _load_clash_yaml_bounded(txt)
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f'YAML 语法解析失败：{redact_secrets(exc)[:180]}') from exc

    if not isinstance(data, dict):
        raise RuntimeError('配置顶层必须是 Clash YAML 键值对象（请确认不是 Base64 或纯文本）')

    proxies = data.get('proxies')
    providers = data.get('proxy-providers')
    has_proxies = isinstance(proxies, list) and len(proxies) > 0
    has_providers = isinstance(providers, dict) and len(providers) > 0
    if not has_proxies and not has_providers:
        raise RuntimeError('配置中未找到有效节点（proxies 或 proxy-providers 均为空），已拒绝覆盖当前配置')

    _sanitize_provider_paths(data.get('proxy-providers'), 'proxy_provider')
    _sanitize_provider_paths(data.get('rule-providers'), 'rule_provider')

    notes: list[str] = []
    # Enforce ThinkSmart View local proxy & MetaCubeXD controller contract
    data['mixed-port'] = 7890
    data['allow-lan'] = False
    data['bind-address'] = '127.0.0.1'
    data['external-controller'] = '127.0.0.1:9090'
    data['external-ui'] = '/etc/mihomo/ui'
    for danger_key in (
        'port',
        'socks-port',
        'redir-port',
        'tproxy-port',
        'listeners',
        'tunnels',
        'ebpf',
        'geox-url',
        'geo-auto-update',
        'geo-update-interval',
        'external-controller-unix',
        'external-controller-tls',
        'external-controller-pipe',
        'external-controller-cors',
        'external-doh-server',
        'external-ui-url',
        'external-ui-name',
        'authentication',
        'skip-auth-prefixes',
        'hosts',
        'tls',
        'ntp',
    ):
        data.pop(danger_key, None)

    if isinstance(data.get('dns'), dict):
        _sanitize_dns_listen(data['dns'])

    if existing_secret:
        data['secret'] = existing_secret
    else:
        data.pop('secret', None)

    raw_mode = str(data.get('mode') or '').strip().lower()
    if raw_mode not in ('rule', 'global', 'direct'):
        data['mode'] = 'rule'
    else:
        data['mode'] = raw_mode

    if isinstance(data.get('tun'), dict) and data['tun'].get('enable'):
        data['tun']['enable'] = False
        notes.append('已自动关闭订阅中的 TUN 模式，避免影响局域网访问与远程隧道')

    stats = {
        'proxy_count': len(proxies) if isinstance(proxies, list) else 0,
        'provider_count': len(providers) if isinstance(providers, dict) else 0,
        'group_count': len(data['proxy-groups']) if isinstance(data.get('proxy-groups'), list) else 0,
    }
    base_dumper = getattr(yaml, 'CSafeDumper', yaml.SafeDumper)

    class _NoAliasDumper(base_dumper):  # type: ignore[misc,valid-type]
        def ignore_aliases(self, _data):
            return True

    normalized = yaml.dump(data, Dumper=_NoAliasDumper, allow_unicode=True, sort_keys=False, width=4096)
    if len(normalized.encode('utf-8')) > 4 * 1024 * 1024:
        raise RuntimeError('规范化后的 YAML 配置体积超出安全上限，已拒绝写入')
    return normalized, stats, notes


class _SubBlockedError(RuntimeError):
    """Non-retryable SSRF / policy block error during subscription download."""


_LOCAL_IF_IPS_CACHE: tuple[float, frozenset[str]] = (0.0, frozenset())


def _local_interface_ips() -> frozenset[str]:
    global _LOCAL_IF_IPS_CACHE
    now = time.monotonic()
    if (now - _LOCAL_IF_IPS_CACHE[0]) < 30.0:
        return _LOCAL_IF_IPS_CACHE[1]
    ips: set[str] = set()
    ip_bin = _find_tool('ip')
    if ip_bin:
        rc, out, _ = _run_cmd([ip_bin, '-o', 'addr', 'show'], timeout=2.0)
        if rc == 0 and out:
            for m in re.finditer(r'\binet6?\s+([0-9a-fA-F:.]+)/\d+', out):
                with contextlib.suppress(ValueError):
                    ips.add(str(ipaddress.ip_address(m.group(1))))
    res = frozenset(ips)
    _LOCAL_IF_IPS_CACHE = (now, res)
    return res


def _check_sub_ip_allowed(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, port: int) -> None:
    if _is_blocked_sub_ip(ip_obj):
        raise _SubBlockedError('订阅地址解析为受限本机/链路本地 IP，已拦截')
    norm_ip = ip_obj.ipv4_mapped if (isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None) else ip_obj
    if str(norm_ip) in _local_interface_ips() and port in _PROTECTED_PROXY_LOOPBACK_PORTS:
        raise _SubBlockedError('订阅地址指向本机受保护服务端口，已拦截')


def _verify_sub_host_dns(url: str, *, allow_resolve_fail: bool = False) -> None:
    sp = urllib.parse.urlsplit(url)
    host = (sp.hostname or '').lower().rstrip('.')
    if not host:
        raise _SubBlockedError('订阅主机名为空')
    port = sp.port or (443 if sp.scheme.lower() == 'https' else 80)
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        _check_sub_ip_allowed(ip_obj, port)
        return
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except OSError as exc:
        if allow_resolve_fail:
            return
        raise RuntimeError(f'无法解析订阅域名 {host}: {exc}') from exc
    for _fam, _st, _pr, _cn, sockaddr in infos:
        ip_s = str(sockaddr[0]).split('%', 1)[0]
        with contextlib.suppress(ValueError):
            _check_sub_ip_allowed(ipaddress.ip_address(ip_s), port)


def _create_pinned_sub_socket(host: str, port: int, timeout: float | None, source_address=None) -> socket.socket:
    """Resolve DNS once, verify every resolved IP is allowed, and connect directly (anti DNS-rebinding)."""
    clean_h = (host or '').strip('[]').lower().rstrip('.')
    if not clean_h:
        raise _SubBlockedError('订阅主机名为空')
    infos = socket.getaddrinfo(clean_h, port, 0, socket.SOCK_STREAM)
    if not infos:
        raise OSError(f'无法解析订阅主机 {clean_h}')
    for _fam, _st, _pr, _cn, sockaddr in infos:
        ip_s = str(sockaddr[0]).split('%', 1)[0]
        with contextlib.suppress(ValueError):
            _check_sub_ip_allowed(ipaddress.ip_address(ip_s), int(port))
    last_err: OSError | None = None
    for fam, stype, proto, _cn, sockaddr in infos:
        sock = None
        try:
            sock = socket.socket(fam, stype, proto)
            if timeout is not None:
                sock.settimeout(timeout)
            if source_address:
                sock.bind(source_address)
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_err = exc
            if sock is not None:
                with contextlib.suppress(OSError):
                    sock.close()
    raise last_err or OSError(f'无法连接订阅服务器 {clean_h}:{port}')


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = _create_pinned_sub_socket(self.host, self.port, self.timeout, self.source_address)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        raw = _create_pinned_sub_socket(self.host, self.port, self.timeout, self.source_address)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            with contextlib.suppress(OSError):
                raw.close()
            raise


class _PinnedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_PinnedHTTPConnection, req)


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_PinnedHTTPSConnection, req, context=self._context)


class _ClashSubRedirectHandler(urllib.request.HTTPRedirectHandler):
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_307

    def __init__(self, check_dns: bool) -> None:
        super().__init__()
        self._check_dns = check_dns
        self._hops = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._hops += 1
        if self._hops > 5:
            raise _SubBlockedError('订阅重定向次数过多（超过 5 次）')
        norm, err = validate_clash_subscription_url(newurl)
        if err or not norm:
            raise _SubBlockedError(f'订阅重定向目标被拦截：{err or "无效地址"}')
        if str(getattr(req, 'type', '') or '').lower() == 'https':
            if urllib.parse.urlsplit(norm).scheme.lower() != 'https':
                raise _SubBlockedError('拒绝从 HTTPS 订阅降级重定向到明文 HTTP')
        _verify_sub_host_dns(norm, allow_resolve_fail=(not self._check_dns))
        return super().redirect_request(req, fp, code, msg, headers, norm)


def download_clash_subscription(
    url: str,
    *,
    explicit_proxy: str = '',
    max_bytes: int = CLASH_SUB_MAX_BYTES,
    timeout: int = 14,
    total_timeout: int = 25,
    tcp_check_fn=_tcp_reachable,
) -> tuple[str, dict[str, int]]:
    """Fetch Clash/Mihomo subscription YAML (direct first, then proxy fallback) with SSRF/size/gzip guards."""
    norm_url, err = validate_clash_subscription_url(url)
    if err or not norm_url:
        raise RuntimeError(err or '订阅地址无效')
    norm_px, px_err = validate_proxy_url(explicit_proxy)
    if px_err:
        raise RuntimeError(px_err)

    # Prefer direct first (so broken/empty Clash doesn't block fetching a fresh airport subscription);
    # if explicit proxy is given, try explicit proxy first, then direct, then local :7890 fallback.
    routes: list[str] = []
    if norm_px:
        routes.append(norm_px)
    routes.append('')
    wifi_px = _active_wifi_http_proxy()
    if wifi_px and wifi_px not in routes:
        routes.append(wifi_px)
    if tcp_check_fn('127.0.0.1', 7890) and 'http://127.0.0.1:7890' not in routes:
        routes.append('http://127.0.0.1:7890')

    # Fail-closed DNS SSRF screen before trying any route (including local proxies).
    _verify_sub_host_dns(norm_url, allow_resolve_fail=any(bool(r) for r in routes))

    ctx = ssl.create_default_context()
    hdrs = {
        'User-Agent': 'clash.meta/1.19 (mihomo; ThinkSmart-View)',
        'Accept': 'application/yaml, text/yaml, text/plain, */*',
    }
    deadline = time.monotonic() + float(total_timeout)
    last_exc: Exception | None = None

    for px in routes:
        rem = deadline - time.monotonic()
        if rem <= 0:
            last_exc = TimeoutError('拉取订阅超过总时限')
            break
        try:
            _verify_sub_host_dns(norm_url, allow_resolve_fail=bool(px))
            if px:
                handlers: list[urllib.request.BaseHandler] = [
                    urllib.request.ProxyHandler({'https': px, 'http': px}),
                    urllib.request.HTTPSHandler(context=ctx),
                    _ClashSubRedirectHandler(check_dns=False),
                ]
            else:
                handlers = [
                    urllib.request.ProxyHandler({}),
                    _PinnedHTTPHandler(),
                    _PinnedHTTPSHandler(context=ctx),
                    _ClashSubRedirectHandler(check_dns=True),
                ]
            opener = urllib.request.build_opener(*handlers)
            req = urllib.request.Request(norm_url, headers=hdrs, method='GET')
            with opener.open(req, timeout=min(float(timeout), rem)) as resp:
                code = getattr(resp, 'status', 200) or 200
                if code != 200:
                    raise RuntimeError(f'订阅服务器返回 HTTP {code}')
                try:
                    cl = int(resp.headers.get('Content-Length') or 0)
                except (TypeError, ValueError):
                    cl = 0
                if cl > max_bytes:
                    raise RuntimeError(f'订阅体积超出上限（最大 {max_bytes // (1024 * 1024)} MiB）')
                read_chunk = getattr(resp, 'read1', resp.read)
                buf = bytearray()
                while True:
                    chunk = read_chunk(32768)
                    if time.monotonic() > deadline:
                        raise RuntimeError('读取订阅数据超时')
                    if not chunk:
                        break
                    buf.extend(chunk)
                    if len(buf) > max_bytes:
                        raise RuntimeError(f'订阅体积超出上限（最大 {max_bytes // (1024 * 1024)} MiB）')
                if not buf:
                    raise RuntimeError('订阅服务器返回空内容')
                if cl > 0 and len(buf) != cl:
                    raise RuntimeError('订阅数据下载不完整，请重试')
                raw_bytes = bytes(buf)
                ce = str(resp.headers.get('Content-Encoding') or '').lower()
                if 'gzip' in ce or raw_bytes[:2] == b'\x1f\x8b':
                    try:
                        with gzip.GzipFile(fileobj=io.BytesIO(raw_bytes)) as gzf:
                            decomp = gzf.read(max_bytes + 1)
                    except OSError as gexc:
                        raise RuntimeError(f'订阅 gzip 解压失败：{gexc}') from gexc
                    if len(decomp) > max_bytes:
                        raise RuntimeError(f'订阅解压体积超出上限（最大 {max_bytes // (1024 * 1024)} MiB）')
                    raw_bytes = decomp
                userinfo = parse_subscription_userinfo(resp.headers.get('Subscription-Userinfo') or '')
                text = raw_bytes.decode('utf-8', errors='replace')
                return text, userinfo
        except _SubBlockedError:
            raise
        except urllib.error.HTTPError as exc:
            last_exc = exc
            with contextlib.suppress(Exception):
                exc.close()
            continue
        except Exception as exc:
            last_exc = exc
            continue

    raise RuntimeError(redact_secrets(f'拉取订阅失败：{last_exc}')[:220])


def _read_clash_sub_meta(meta_path: Path) -> dict[str, object]:
    if not meta_path.is_file() or meta_path.is_symlink():
        return {}
    try:
        d = json.loads(meta_path.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def collect_clash_subscription_status(
    *,
    root_prefix: str = '',
    unit_active_fn=_default_unit_active,
) -> dict[str, object]:
    """Return safe, redacted Clash subscription metadata & live config summary (never exposes raw URL token)."""
    cfg_p = _resolve_path(CLASH_CONFIG_PATH, root_prefix)
    bak_p = _resolve_path(CLASH_CONFIG_BAK_PATH, root_prefix)
    meta_p = _resolve_path(CLASH_SUB_META_PATH, root_prefix)
    meta_bak_p = _resolve_path(CLASH_SUB_META_BAK_PATH, root_prefix)

    meta = _read_clash_sub_meta(meta_p)
    saved_url = str(meta.get('url') or '').strip()
    stats = _count_mihomo_yaml_stats(cfg_p)
    cfg_exists, cfg_ctrl, cfg_proxies = _inspect_mihomo_config(cfg_p)
    userinfo = meta.get('userinfo') if isinstance(meta.get('userinfo'), dict) else {}
    clean_ui = {
        k: int(userinfo[k])
        for k in ('upload', 'download', 'total', 'expire')
        if k in userinfo and isinstance(userinfo[k], (int, float)) and userinfo[k] >= 0
    }
    return {
        'ok': True,
        'has_saved_url': bool(saved_url),
        'url_masked': mask_subscription_url(saved_url) if saved_url else '',
        'source': str(meta.get('source') or ('yaml' if cfg_proxies else '')),
        'updated_at': int(meta.get('updated_at') or 0),
        'proxy_count': int(stats['proxy_count']),
        'provider_count': int(stats['provider_count']),
        'group_count': int(stats['group_count']),
        'config_exists': cfg_exists,
        'config_has_controller': cfg_ctrl,
        'config_has_proxies': bool(cfg_proxies or stats['proxy_count'] > 0 or stats['provider_count'] > 0),
        'has_backup': bak_p.is_file() and not bak_p.is_symlink(),
        'service_active': bool(unit_active_fn('mihomo.service')),
        'userinfo': clean_ui,
    }


def _validate_mihomo_config_file(
    cfg_file: Path,
    mihomo_dir: Path,
    *,
    root_prefix: str = '',
    run_cmd_fn=_run_cmd,
) -> None:
    bin_p = _resolve_path('/usr/bin/mihomo', root_prefix)
    if not bin_p.is_file() or not os.access(bin_p, os.X_OK):
        return
    rc, out, err = run_cmd_fn([str(bin_p), '-t', '-d', str(mihomo_dir), '-f', str(cfg_file)], timeout=12.0)
    if rc != 0:
        detail = redact_secrets(err or out or f'mihomo -t 退出码 {rc}')[:220]
        raise RuntimeError(f'Mihomo 配置校验未通过：{detail}')


def _restart_mihomo_and_verify(
    *,
    root_prefix: str = '',
    run_cmd_fn=_run_cmd,
    unit_active_fn=_default_unit_active,
    plugin_enabled_fn=_mihomo_plugin_enabled,
) -> tuple[bool, str]:
    if root_prefix or not plugin_enabled_fn():
        return True, ''
    sc_bin = _find_tool('systemctl')
    if not sc_bin:
        return True, ''
    rc, out, err = run_cmd_fn([sc_bin, 'restart', 'mihomo.service'], timeout=15.0)
    if rc != 0:
        return False, redact_secrets(err or out or 'systemctl restart mihomo 失败')[:180]
    real_systemd = (unit_active_fn is _default_unit_active)
    for _ in range(12):
        if unit_active_fn('mihomo.service'):
            if not real_systemd or _tcp_reachable('127.0.0.1', 9090, timeout=0.5):
                if real_systemd:
                    time.sleep(0.25)
                    if not unit_active_fn('mihomo.service'):
                        return False, 'mihomo 服务启动后异常退出'
                return True, ''
        time.sleep(0.4)
    return False, 'mihomo 服务重启后未能监听 9090 面板端口或未能保持运行状态'


def import_clash_subscription(
    *,
    mode: str,
    url: str = '',
    use_saved: bool = False,
    yaml_text: str = '',
    proxy_url: str = '',
    state_dir: Path | None = None,
    root_prefix: str = '',
    download_sub_fn=download_clash_subscription,
    run_cmd_fn=_run_cmd,
    unit_active_fn=_default_unit_active,
    plugin_enabled_fn=_mihomo_plugin_enabled,
) -> dict[str, object]:
    """Import Clash/Mihomo subscription via URL or pasted YAML, verify with `mihomo -t`, apply atomically with auto-rollback."""
    st_dir = state_dir or _default_state_dir()
    st_dir.mkdir(parents=True, exist_ok=True)
    lock_p = st_dir / 'clash-sub.lock'
    mihomo_dir = _resolve_path('/etc/mihomo', root_prefix)
    cfg_p = _resolve_path(CLASH_CONFIG_PATH, root_prefix)
    bak_p = _resolve_path(CLASH_CONFIG_BAK_PATH, root_prefix)
    meta_p = _resolve_path(CLASH_SUB_META_PATH, root_prefix)
    meta_bak_p = _resolve_path(CLASH_SUB_META_BAK_PATH, root_prefix)

    with open(lock_p, 'a+', encoding='utf-8') as lock_f:
        if fcntl is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return {'ok': False, 'error': '正在处理另一个 Clash 订阅导入任务，请稍候重试'}
        try:
            m_low = str(mode or '').strip().lower()
            if m_low not in ('url', 'yaml'):
                return {'ok': False, 'error': '导入方式仅支持 url 或 yaml'}

            existing_meta = _read_clash_sub_meta(meta_p)
            userinfo: dict[str, int] = {}
            eff_url = ''
            if m_low == 'url':
                if use_saved:
                    eff_url = str(existing_meta.get('url') or '').strip()
                    if not eff_url:
                        return {'ok': False, 'error': '尚未保存订阅链接，请先粘贴订阅链接导入'}
                else:
                    eff_url = str(url or '').strip()
                eff_url, u_err = validate_clash_subscription_url(eff_url)
                if u_err or not eff_url:
                    return {'ok': False, 'error': u_err or '订阅地址无效'}
                raw_yaml, userinfo = download_sub_fn(eff_url, explicit_proxy=proxy_url)
            else:
                raw_yaml = str(yaml_text or '')

            existing_secret = _read_mihomo_secret(cfg_p)
            norm_yaml, stats, notes = normalize_clash_config_yaml(raw_yaml, existing_secret=existing_secret)

            mihomo_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            val_tmp = mihomo_dir / '.config.yaml.validate.tmp'
            try:
                _atomic_write_text(val_tmp, norm_yaml, mode=0o600, dir_mode=0o700)
                _validate_mihomo_config_file(val_tmp, mihomo_dir, root_prefix=root_prefix, run_cmd_fn=run_cmd_fn)
            finally:
                with contextlib.suppress(OSError):
                    if val_tmp.exists():
                        val_tmp.unlink()

            if not root_prefix:
                if not _resolve_path('/usr/bin/mihomo', root_prefix).is_file() or _find_mihomo_unit(root_prefix) is None:
                    return {'ok': False, 'error': 'Clash 还没装，先到「系统更新」里安装，再导入订阅'}

            plg_on = bool(plugin_enabled_fn())

            had_old = cfg_p.is_file() and not cfg_p.is_symlink()
            old_bytes = cfg_p.read_bytes() if had_old else b''
            had_bak = bak_p.is_file() and not bak_p.is_symlink()
            prev_bak_bytes = bak_p.read_bytes() if had_bak else b''
            had_meta = meta_p.is_file() and not meta_p.is_symlink()
            old_meta_bytes = meta_p.read_bytes() if had_meta else b''
            had_meta_bak = meta_bak_p.is_file() and not meta_bak_p.is_symlink()
            prev_meta_bak_bytes = meta_bak_p.read_bytes() if had_meta_bak else b''
            norm_bytes = norm_yaml.encode('utf-8')
            wrote_bak = False
            if had_old and old_bytes and old_bytes != norm_bytes:
                _atomic_write_bytes(bak_p, old_bytes, mode=0o600, dir_mode=0o700)
                if had_meta and old_meta_bytes:
                    _atomic_write_bytes(meta_bak_p, old_meta_bytes, mode=0o600, dir_mode=0o700)
                elif meta_bak_p.exists() and not meta_bak_p.is_symlink():
                    with contextlib.suppress(OSError):
                        meta_bak_p.unlink()
                wrote_bak = True

            _atomic_write_bytes(cfg_p, norm_bytes, mode=0o600, dir_mode=0o700)

            ok_svc, svc_err = _restart_mihomo_and_verify(
                root_prefix=root_prefix,
                run_cmd_fn=run_cmd_fn,
                unit_active_fn=unit_active_fn,
                plugin_enabled_fn=plugin_enabled_fn,
            )
            if not ok_svc:
                with contextlib.suppress(Exception):
                    if had_old and old_bytes:
                        _atomic_write_bytes(cfg_p, old_bytes, mode=0o600, dir_mode=0o700)
                    elif cfg_p.exists():
                        cfg_p.unlink()
                    if wrote_bak:
                        if had_bak and prev_bak_bytes:
                            _atomic_write_bytes(bak_p, prev_bak_bytes, mode=0o600, dir_mode=0o700)
                        elif bak_p.exists():
                            bak_p.unlink()
                        if had_meta_bak and prev_meta_bak_bytes:
                            _atomic_write_bytes(meta_bak_p, prev_meta_bak_bytes, mode=0o600, dir_mode=0o700)
                        elif meta_bak_p.exists() and not meta_bak_p.is_symlink():
                            meta_bak_p.unlink()
                    if had_old and old_bytes:
                        _restart_mihomo_and_verify(
                            root_prefix=root_prefix,
                            run_cmd_fn=run_cmd_fn,
                            unit_active_fn=unit_active_fn,
                            plugin_enabled_fn=plugin_enabled_fn,
                        )
                return {'ok': False, 'error': f'新订阅启动失败，已自动回滚原配置：{svc_err}'}

            meta_obj: dict[str, object] = {
                'source': m_low,
                'url': eff_url if m_low == 'url' else '',
                'updated_at': int(time.time()),
                'proxy_count': int(stats['proxy_count']),
                'provider_count': int(stats['provider_count']),
                'group_count': int(stats['group_count']),
                'userinfo': userinfo if m_low == 'url' else {},
            }
            _atomic_write_json(meta_p, meta_obj, mode=0o600)

            st = collect_clash_subscription_status(root_prefix=root_prefix, unit_active_fn=unit_active_fn)
            cnt_desc = (
                f'{stats["proxy_count"]} 个节点'
                if stats['proxy_count'] > 0
                else f'{stats["provider_count"]} 个节点集合'
            )
            msg = (
                f'订阅导入成功（{cnt_desc}，{stats["group_count"]} 个策略组），Clash 已生效'
                if plg_on
                else f'订阅导入成功（{cnt_desc}，{stats["group_count"]} 个策略组），配置已保存，开启 Clash 插件后生效'
            )
            if notes:
                msg += '；' + '；'.join(notes)
            return {
                'ok': True,
                'message': msg,
                'notes': notes,
                'status': st,
            }
        except Exception as exc:
            return {'ok': False, 'error': redact_secrets(str(exc) or type(exc).__name__)[:220]}
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)

def rollback_clash_subscription(
    *,
    state_dir: Path | None = None,
    root_prefix: str = '',
    run_cmd_fn=_run_cmd,
    unit_active_fn=_default_unit_active,
    plugin_enabled_fn=_mihomo_plugin_enabled,
) -> dict[str, object]:
    """Restore /etc/mihomo/config.yaml from /etc/mihomo/config.yaml.bak after `mihomo -t` check."""
    st_dir = state_dir or _default_state_dir()
    st_dir.mkdir(parents=True, exist_ok=True)
    lock_p = st_dir / 'clash-sub.lock'
    mihomo_dir = _resolve_path('/etc/mihomo', root_prefix)
    cfg_p = _resolve_path(CLASH_CONFIG_PATH, root_prefix)
    bak_p = _resolve_path(CLASH_CONFIG_BAK_PATH, root_prefix)
    meta_p = _resolve_path(CLASH_SUB_META_PATH, root_prefix)
    meta_bak_p = _resolve_path(CLASH_SUB_META_BAK_PATH, root_prefix)

    with open(lock_p, 'a+', encoding='utf-8') as lock_f:
        if fcntl is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return {'ok': False, 'error': '正在处理另一个 Clash 订阅任务，请稍候重试'}
        try:
            if not bak_p.is_file() or bak_p.is_symlink():
                return {'ok': False, 'error': '没有可恢复的上一版 Clash 配置备份'}
            _validate_mihomo_config_file(bak_p, mihomo_dir, root_prefix=root_prefix, run_cmd_fn=run_cmd_fn)
            bak_bytes = bak_p.read_bytes()
            cur_bytes = cfg_p.read_bytes() if (cfg_p.is_file() and not cfg_p.is_symlink()) else b''
            _atomic_write_bytes(cfg_p, bak_bytes, mode=0o600, dir_mode=0o700)
            ok_svc, svc_err = _restart_mihomo_and_verify(
                root_prefix=root_prefix,
                run_cmd_fn=run_cmd_fn,
                unit_active_fn=unit_active_fn,
                plugin_enabled_fn=plugin_enabled_fn,
            )
            if not ok_svc:
                if cur_bytes:
                    with contextlib.suppress(Exception):
                        _atomic_write_bytes(cfg_p, cur_bytes, mode=0o600, dir_mode=0o700)
                        _restart_mihomo_and_verify(
                            root_prefix=root_prefix,
                            run_cmd_fn=run_cmd_fn,
                            unit_active_fn=unit_active_fn,
                            plugin_enabled_fn=plugin_enabled_fn,
                        )
                return {'ok': False, 'error': f'恢复备份失败：{svc_err}'}
            if cur_bytes:
                _atomic_write_bytes(bak_p, cur_bytes, mode=0o600, dir_mode=0o700)
            cur_meta_bytes = meta_p.read_bytes() if (meta_p.is_file() and not meta_p.is_symlink()) else b''
            if meta_bak_p.is_file() and not meta_bak_p.is_symlink():
                meta = _read_clash_sub_meta(meta_bak_p)
            else:
                meta = {'source': 'yaml', 'url': '', 'userinfo': {}}
            if cur_meta_bytes:
                _atomic_write_bytes(meta_bak_p, cur_meta_bytes, mode=0o600, dir_mode=0o700)
            elif meta_bak_p.exists() and not meta_bak_p.is_symlink():
                with contextlib.suppress(OSError):
                    meta_bak_p.unlink()
            stats = _count_mihomo_yaml_stats(cfg_p)
            meta['updated_at'] = int(time.time())
            meta['proxy_count'] = int(stats['proxy_count'])
            meta['provider_count'] = int(stats['provider_count'])
            meta['group_count'] = int(stats['group_count'])
            _atomic_write_json(meta_p, meta, mode=0o600)
            plg_on = bool(plugin_enabled_fn())
            st = collect_clash_subscription_status(root_prefix=root_prefix, unit_active_fn=unit_active_fn)
            rb_msg = (
                '已恢复上一版 Clash 配置并重启生效'
                if plg_on
                else '已恢复上一版 Clash 配置（「网络代理」还关着，打开后生效）'
            )
            return {'ok': True, 'message': rb_msg, 'status': st}
        except Exception as exc:
            return {'ok': False, 'error': redact_secrets(str(exc) or type(exc).__name__)[:220]}
        finally:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)


# ============================== 本机学习视觉引擎（离线大模型）一键安装与卸载 ==============================

def _dir_tree_bytes(path: Path) -> int:
    """Safely measure total file bytes under a directory without following symlinks."""
    total = 0
    if not path.exists() or path.is_symlink():
        return 0
    try:
        for root, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
            for fn in files:
                fp = Path(root) / fn
                with contextlib.suppress(OSError):
                    st = fp.lstat()
                    if stat.S_ISREG(st.st_mode):
                        total += int(st.st_size)
    except OSError:
        pass
    return total


def _chown_root_tree(path: Path) -> None:
    """Ensure /opt/thinksmart-study-local is owned by root:root (read-only for ubuntu) when running as root."""
    if os.name != 'posix' or os.geteuid() != 0:
        return
    with contextlib.suppress(OSError):
        os.lchown(path, 0, 0)
        os.chmod(path, 0o755)
    for root, dirs, files in os.walk(path, followlinks=False):
        with contextlib.suppress(OSError):
            os.lchown(root, 0, 0)
            os.chmod(root, 0o755)
        for nm in files:
            fp = os.path.join(root, nm)
            with contextlib.suppress(OSError):
                st = os.lstat(fp)
                os.lchown(fp, 0, 0)
                if stat.S_ISREG(st.st_mode):
                    os.chmod(fp, 0o755 if (st.st_mode & 0o111) else 0o644)


def _study_plugin_enabled() -> bool:
    try:
        import thinksmart_plugins as _tp  # type: ignore
        return bool(_tp.is_plugin_enabled('study'))
    except Exception:
        return True


def _study_local_free_bytes(base_dir: Path) -> int | None:
    probe = base_dir
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        return int(shutil.disk_usage(probe).free)
    except OSError:
        return None


def _open_study_local_lock(st_dir: Path):
    st_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    lock_p = st_dir / 'study-local.lock'
    if lock_p.is_symlink():
        raise RuntimeError('拒绝使用符号链接锁文件')
    flags = os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(str(lock_p), flags, 0o600)
    return os.fdopen(fd, 'a+b')


def collect_study_local_status(
    *,
    state_dir: Path | None = None,
    root_prefix: str = '',
    job_active_fn=_default_job_unit_active,
    plugin_enabled_fn=_study_plugin_enabled,
    include_disk_bytes: bool = True,
) -> dict[str, object]:
    """Inspect on-device Study Companion local CV runtime & models (/opt/thinksmart-study-local)."""
    st_dir = state_dir or _default_state_dir()
    st_path = st_dir / STUDY_LOCAL_STATE_FILE
    job_up = False if root_prefix else bool(job_active_fn(STUDY_LOCAL_JOB_UNIT))
    installing = clear_stale_task_state(st_path, unit_active=job_up)
    if job_up and not installing.get('active'):
        installing['active'] = True
        installing['state'] = 'running'

    base_dir = _resolve_path(STUDY_LOCAL_DIR, root_prefix)
    site_dir = base_dir / 'site-packages'
    models_dir = base_dir / 'models'
    worker_p = _resolve_path('/usr/local/bin/thinksmart_study_worker.py', root_prefix)

    dir_exists = base_dir.is_dir() and not base_dir.is_symlink()
    mp_ok = (site_dir / 'mediapipe').is_dir()
    ort_ok = (site_dir / 'onnxruntime').is_dir()
    face_ok = (models_dir / 'face_landmarker.task').is_file()
    pose_full_ok = (models_dir / 'pose_landmarker_full.task').is_file()
    pose_lite_ok = (models_dir / 'pose_landmarker_lite.task').is_file()
    pose_ok = pose_full_ok or pose_lite_ok
    obj_ok = (
        ((models_dir / 'nanodet-plus-m_416.onnx').is_file() and ort_ok)
        or ((models_dir / 'efficientdet_lite0.tflite').is_file() and mp_ok)
    )
    emo_ok = (
        ((models_dir / 'enet_b0_8_va_mtl.onnx').is_file() or (models_dir / 'mbf_va_mtl.onnx').is_file())
        and ort_ok
    )
    worker_ok = worker_p.is_file()
    installed = bool(dir_exists and mp_ok and face_ok and pose_ok and worker_ok)
    is_pro = bool(
        installed
        and pose_full_ok
        and (models_dir / 'nanodet-plus-m_416.onnx').is_file()
        and (models_dir / 'enet_b0_8_va_mtl.onnx').is_file()
        and ort_ok
    )
    disk_bytes = _dir_tree_bytes(base_dir) if (dir_exists and include_disk_bytes and not installing.get('active')) else 0
    has_any_entry = False
    if dir_exists and not installed and not installing.get('active'):
        if disk_bytes > 0:
            has_any_entry = True
        else:
            with contextlib.suppress(OSError):
                has_any_entry = any(base_dir.iterdir())
    partial = bool(has_any_entry)

    manifest: dict[str, object] = {}
    man_p = base_dir / 'manifest.json'
    if man_p.is_file() and not man_p.is_symlink():
        with contextlib.suppress(OSError, ValueError):
            raw_m = json.loads(man_p.read_text(encoding='utf-8'))
            if isinstance(raw_m, dict):
                manifest = raw_m

    version = str(manifest.get('version') or ('2.0.0' if is_pro else ('1.0.0' if installed else ''))).strip()
    release_tag = str(manifest.get('release_tag') or '').strip()
    bundle_sha256 = str(manifest.get('bundle_sha256') or '').strip().lower()
    free_b = _study_local_free_bytes(base_dir)
    return {
        'ok': True,
        'installed': installed,
        'partial': partial,
        'profile': 'pro' if is_pro else ('standard' if installed else 'none'),
        'version': version,
        'release_tag': release_tag,
        'bundle_sha256': bundle_sha256,
        'dir': str(base_dir),
        'disk_bytes': disk_bytes,
        'free_bytes': int(free_b or 0),
        'worker_ok': worker_ok,
        'mediapipe_ok': mp_ok,
        'onnxruntime_ok': ort_ok,
        'face_ok': face_ok,
        'pose_ok': pose_ok,
        'object_ok': obj_ok,
        'emotion_ok': emo_ok,
        'plugin_enabled': bool(plugin_enabled_fn()),
        'installing': installing,
    }


def _select_study_local_asset(releases: list) -> tuple[str, str, str, int, str, str, str] | None:
    """Find the newest non-draft/non-prerelease GitHub Release carrying thinksmart-study-local-arm64-*.tar.gz."""
    if not isinstance(releases, list):
        return None
    for rel in releases:
        if not isinstance(rel, dict) or rel.get('draft') or rel.get('prerelease'):
            continue
        assets = rel.get('assets')
        if not isinstance(assets, list):
            continue
        matched = []
        sha_map: dict[str, str] = {}
        sums_url = ''
        for a in assets:
            if not isinstance(a, dict):
                continue
            name = str(a.get('name') or '').strip()
            dl_url = str(a.get('browser_download_url') or '').strip()
            if not name or not dl_url or not is_trusted_download_url(dl_url):
                continue
            if name.endswith('.sha256'):
                sha_map[name[:-len('.sha256')]] = dl_url
            elif name.lower() in ('sha256sums', 'sha256sums.txt', 'checksums.txt'):
                sums_url = dl_url
            else:
                m = STUDY_LOCAL_ASSET_RE.fullmatch(name)
                if m:
                    matched.append((m.group(1), name, dl_url, int(a.get('size') or 0), str(a.get('digest') or '').strip()))
        if not matched:
            continue
        # Prefer highest version asset in this release
        matched.sort(key=lambda item: _parse_semver_tuple(item[0]) or (0, 0, 0), reverse=True)
        a_ver, a_name, a_url, a_size, a_digest = matched[0]
        sha_hex = ''
        if a_digest.lower().startswith('sha256:'):
            cand = a_digest.split(':', 1)[1].strip().lower()
            if _SHA256_RE.fullmatch(cand):
                sha_hex = cand
        sha_url = sha_map.get(a_name) or sums_url
        tag = str(rel.get('tag_name') or '').strip()
        return tag, a_name, a_url, a_size, sha_hex, sha_url, a_ver
    return None


def _safe_extract_study_local_tar(tar_path: Path, dest_dir: Path) -> dict[str, object]:
    """Safely stream-extract verified study-local tarball into dest_dir with bounded gzip & strict path/link/hash guards."""
    if dest_dir.is_symlink():
        raise RuntimeError('拒绝解压到符号链接目标目录')
    dest_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(dest_dir, 0o755)
    dest_real = dest_dir.resolve()
    file_count = 0
    member_count = 0
    total_bytes = 0
    max_members = STUDY_LOCAL_MAX_FILES + 2500
    max_gzip_bytes = STUDY_LOCAL_MAX_UNPACK_BYTES + 32 * 1024 * 1024
    seen_paths: set[str] = set()

    class _BoundedGzipFile(gzip.GzipFile):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self._seen = 0

        def read(self, size: int = -1) -> bytes:
            rem = (max_gzip_bytes + 1) - self._seen
            if rem <= 0:
                raise RuntimeError('离线包解压流体积超出安全上限')
            req_n = rem if (size is None or size < 0 or size > rem) else size
            data = super().read(req_n)
            self._seen += len(data)
            if self._seen > max_gzip_bytes:
                raise RuntimeError('离线包解压流体积超出安全上限')
            return data

    with open(tar_path, 'rb') as raw_f, _BoundedGzipFile(fileobj=raw_f, mode='rb') as gz_f:
        with tarfile.open(fileobj=gz_f, mode='r|') as tf:
            for member in tf:
                member_count += 1
                if member_count > max_members:
                    raise RuntimeError('离线包条目数量超出安全上限')
                raw_orig = str(member.name or '')
                if raw_orig.startswith('/') or '\\' in raw_orig or '\x00' in raw_orig:
                    raise RuntimeError(f'离线包包含非法路径: {raw_orig[:80]}')
                raw_name = raw_orig
                while raw_name.startswith('./'):
                    raw_name = raw_name[2:]
                if not raw_name or raw_name == '.':
                    continue
                if raw_name.startswith('/'):
                    raise RuntimeError(f'离线包包含绝对路径: {raw_orig[:80]}')
                norm = posixpath.normpath(raw_name)
                if norm in ('.', '..') or norm.startswith('../') or '/..' in norm:
                    raise RuntimeError(f'离线包路径越界: {raw_orig[:80]}')
                if member.issym() or member.islnk() or member.isdev() or member.isfifo() or getattr(member, 'sparse', None):
                    raise RuntimeError(f'离线包包含不允许的链接、稀疏或特殊节点: {norm[:80]}')
                if member.size is not None and int(member.size) < 0:
                    raise RuntimeError(f'离线包包含非法文件大小: {norm[:80]}')
                top = norm.split('/', 1)[0]
                if norm == 'manifest.json':
                    if not member.isreg():
                        raise RuntimeError('离线包 manifest.json 必须为普通文件')
                    if int(member.size or 0) > 256 * 1024:
                        raise RuntimeError('离线包 manifest.json 体积异常')
                elif top not in ('models', 'site-packages'):
                    continue
                target = (dest_real / norm).resolve()
                if target != dest_real and dest_real not in target.parents:
                    raise RuntimeError(f'离线包目标越界: {norm[:80]}')
                if member.isdir():
                    target.mkdir(mode=0o755, parents=True, exist_ok=True)
                    continue
                if not member.isreg():
                    raise RuntimeError(f'离线包包含不支持的条目类型: {norm[:80]}')
                if norm in seen_paths:
                    raise RuntimeError(f'离线包包含重复文件路径: {norm[:80]}')
                seen_paths.add(norm)
                file_count += 1
                if file_count > STUDY_LOCAL_MAX_FILES:
                    raise RuntimeError('离线包文件数量超出安全上限')
                total_bytes += int(member.size or 0)
                if total_bytes > STUDY_LOCAL_MAX_UNPACK_BYTES:
                    raise RuntimeError('离线包解压体积超出安全上限')
                target.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
                src_f = tf.extractfile(member)
                if src_f is None:
                    continue
                with src_f, open(target, 'xb') as out_f:
                    shutil.copyfileobj(src_f, out_f, length=65536)
                os.chmod(target, 0o755 if (member.mode & 0o111) else 0o644)
        # Drain remaining gzip stream so CRC32/ISIZE trailer is strictly verified
        while gz_f.read(65536):
            pass

    if not (dest_real / 'site-packages' / 'mediapipe').is_dir():
        raise RuntimeError('离线包校验失败：缺少 mediapipe 运行库')
    if not (dest_real / 'models' / 'face_landmarker.task').is_file():
        raise RuntimeError('离线包校验失败：缺少 face_landmarker.task')
    if not (
        (dest_real / 'models' / 'pose_landmarker_full.task').is_file()
        or (dest_real / 'models' / 'pose_landmarker_lite.task').is_file()
    ):
        raise RuntimeError('离线包校验失败：缺少骨骼姿态模型')

    manifest: dict[str, object] = {}
    man_p = dest_real / 'manifest.json'
    if man_p.is_file() and not man_p.is_symlink():
        try:
            parsed = json.loads(man_p.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f'离线包 manifest.json 格式损坏: {exc}') from exc
        if not isinstance(parsed, dict):
            raise RuntimeError('离线包 manifest.json 必须为 JSON 对象')
        manifest = parsed

    model_hashes = manifest.get('model_sha256')
    if model_hashes is not None:
        if not isinstance(model_hashes, dict):
            raise RuntimeError('离线包 manifest.json 的 model_sha256 格式非法')
        for m_name, want_h in model_hashes.items():
            if not isinstance(m_name, str) or not m_name or '/' in m_name or '\\' in m_name or '..' in m_name:
                raise RuntimeError(f'离线包 model_sha256 包含非法模型名: {m_name!r}')
            if not isinstance(want_h, str) or not _SHA256_RE.fullmatch(want_h.strip()):
                raise RuntimeError(f'离线包 model_sha256 包含非法哈希值: {m_name}')
            mp = dest_real / 'models' / m_name
            if not mp.is_file() or mp.is_symlink():
                raise RuntimeError(f'离线包模型缺失：{m_name}')
            hm = hashlib.sha256()
            with open(mp, 'rb') as mf:
                for ch in iter(lambda: mf.read(1024 * 1024), b''):
                    hm.update(ch)
            if hm.hexdigest().lower() != want_h.strip().lower():
                raise RuntimeError(f'离线包模型 SHA-256 校验失败：{m_name}')
    return manifest


def _stop_study_local_worker(*, root_prefix: str = '', run_cmd_fn=_run_cmd) -> None:
    """Stop any running thinksmart_study_worker.py child (ubuntu user only) via /proc scan."""
    _ = run_cmd_fn
    if root_prefix or os.name != 'posix':
        return
    try:
        target_uid = pwd.getpwnam('ubuntu').pw_uid
    except KeyError:
        return
    my_pid = os.getpid()
    pids: list[int] = []
    proc_root = Path('/proc')
    if not proc_root.is_dir():
        return
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == my_pid:
            continue
        try:
            st = entry.stat()
            if st.st_uid != target_uid:
                continue
            raw_cmd = (entry / 'cmdline').read_bytes()
        except OSError:
            continue
        args = [a.decode('utf-8', errors='ignore') for a in raw_cmd.split(b'\x00') if a]
        if len(args) >= 2 and 'python' in os.path.basename(args[0]) and any(a == '/usr/local/bin/thinksmart_study_worker.py' for a in args[1:]):
            pids.append(pid)
    if not pids:
        return
    for pid in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.kill(pid, 15)
    deadline = time.monotonic() + 1.5
    while pids and time.monotonic() < deadline:
        alive = []
        for pid in pids:
            try:
                os.kill(pid, 0)
                stat_txt = (proc_root / str(pid) / 'stat').read_text(encoding='utf-8', errors='ignore')
                rp = stat_txt.rfind(')')
                if rp > 0 and stat_txt[rp + 1:].strip().startswith('Z'):
                    continue
                alive.append(pid)
            except (ProcessLookupError, OSError):
                pass
        pids = alive
        if pids:
            time.sleep(0.1)
    for pid in pids:
        with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
            os.kill(pid, 9)


def _verify_study_local_worker(base_dir: Path, *, root_prefix: str = '') -> tuple[bool, str, dict]:
    """Run an isolated startup/quit handshake on thinksmart_study_worker.py to prove ARM64 runtime health."""
    if root_prefix:
        return True, 'sandbox', {}
    worker_p = Path('/usr/local/bin/thinksmart_study_worker.py')
    py_bin = Path('/opt/thinksmart-addons/venv/bin/python')
    if not worker_p.is_file():
        return False, '缺少 /usr/local/bin/thinksmart_study_worker.py（请先执行系统在线更新补齐运行文件）', {}
    if not py_bin.is_file():
        return False, '缺少系统虚拟环境 /opt/thinksmart-addons/venv/bin/python', {}
    env = {
        'PATH': os.environ.get('PATH', '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'),
        'HOME': '/home/ubuntu',
        'STUDY_LOCAL_BASE_DIR': str(base_dir),
        'STUDY_LOCAL_SITE_DIR': str(base_dir / 'site-packages'),
        'STUDY_LOCAL_MODELS_DIR': str(base_dir / 'models'),
        'STUDY_LOCAL_EMOTION': '1',
        'OMP_NUM_THREADS': '2',
        'OPENBLAS_NUM_THREADS': '2',
        'MALLOC_ARENA_MAX': '2',
    }
    pop_kw: dict[str, object] = {
        'stdin': subprocess.PIPE,
        'stdout': subprocess.PIPE,
        'stderr': subprocess.PIPE,
        'env': env,
    }
    if os.name == 'posix' and os.geteuid() == 0:
        try:
            pw = pwd.getpwnam('ubuntu')
        except KeyError:
            return False, '缺少 ubuntu 运行用户，拒绝以 root 执行离线视觉自检', {}
        pop_kw['user'] = pw.pw_uid
        pop_kw['group'] = pw.pw_gid
        pop_kw['extra_groups'] = []
    proc = None
    try:
        proc = subprocess.Popen([str(py_bin), '-B', str(worker_p)], **pop_kw)
        assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
        out_b, err_b = proc.communicate(input=b'{"cmd":"quit"}\n', timeout=30.0)
        lines = [ln for ln in out_b.decode('utf-8', errors='replace').splitlines() if ln.strip()]
        if not lines:
            err_s = redact_secrets(err_b.decode('utf-8', errors='replace').strip())[:160]
            return False, f'离线视觉自检无输出 (rc={proc.returncode}): {err_s}', {}
        hello = json.loads(lines[0])
        if not isinstance(hello, dict) or not hello.get('ready'):
            return False, f'离线视觉自检握手失败: {str(hello)[:120]}', {}
        return True, f"load={hello.get('load_ms', 0)}ms", hello.get('models') if isinstance(hello.get('models'), dict) else {}
    except subprocess.TimeoutExpired:
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()
                proc.wait(timeout=2.0)
        return False, '离线看图自检超时（30 秒）', {}
    except Exception as exc:
        if proc is not None and proc.poll() is None:
            with contextlib.suppress(OSError):
                proc.kill()
                proc.wait(timeout=2.0)
        return False, redact_secrets(f'离线视觉自检异常：{exc}')[:160], {}


def _prune_study_local_temps(opt_parent: Path) -> None:
    if not opt_parent.is_dir() or opt_parent.is_symlink():
        return
    with contextlib.suppress(OSError):
        for child in opt_parent.iterdir():
            if child.name.startswith(('.thinksmart-study-local.stage.', '.thinksmart-study-local.bak.', '.ts-study-local-dl-')) and not child.is_symlink():
                shutil.rmtree(child, ignore_errors=True)


def run_study_local_install(
    *,
    proxy_url: str = '',
    force: bool = False,
    state_dir: Path | None = None,
    root_prefix: str = '',
    download_fn=download_trusted_https,
    run_cmd_fn=_run_cmd,
    selftest_fn=_verify_study_local_worker,
    local_bundle_path: str = '',
) -> int:
    """Download, SHA256-verify, selftest, and atomically deploy the ARM64 study-local vision bundle."""
    st_dir = state_dir or _default_state_dir()
    st_path = st_dir / STUDY_LOCAL_STATE_FILE
    started_at = int(time.time())
    norm_px, px_err = validate_proxy_url(proxy_url)
    if px_err:
        write_task_state(
            st_path,
            active=False, state='failed', step='prepare', progress=0,
            started_at=started_at, finished_at=int(time.time()),
            message=f'参数校验失败：{px_err}', error=px_err,
        )
        return 1

    base_dir = _resolve_path(STUDY_LOCAL_DIR, root_prefix)
    opt_parent = base_dir.parent
    allow_env_bundle = bool(root_prefix or os.geteuid() != 0 or (not os.environ.get('INVOCATION_ID') and not os.environ.get('SUDO_UID')))
    env_bundle = os.environ.get('THINKSMART_STUDY_LOCAL_BUNDLE_FILE', '') if allow_env_bundle else ''
    bundle_override = str(local_bundle_path or env_bundle).strip()

    lock_f = None
    try:
        lock_f = _open_study_local_lock(st_dir)
        if fcntl is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                write_task_state(
                    st_path,
                    active=False, state='failed', step='prepare', progress=0,
                    started_at=started_at, finished_at=int(time.time()),
                    message='离线看图正在安装或卸载，等它做完',
                    error='离线看图正在安装或卸载，等它做完',
                )
                return 1

        write_task_state(
            st_path,
            active=True, state='running', step='prepare', progress=8,
            started_at=started_at, finished_at=0,
            message='正在检查磁盘可用空间与下载通道…', error='',
        )
        if base_dir.is_symlink():
            raise RuntimeError('离线看图的文件夹是个链接，不往里装')
        opt_parent.mkdir(mode=0o755, parents=True, exist_ok=True)
        _prune_study_local_temps(opt_parent)

        free_b = _study_local_free_bytes(base_dir)
        if not root_prefix and free_b is not None and free_b < STUDY_LOCAL_MIN_FREE_BYTES:
            free_mb = free_b / (1024 * 1024)
            raise RuntimeError(f'设备剩余空间不足（当前可用 {free_mb:.0f} MB，安装需要至少 400 MB）')

        routes = resolve_proxy_routes(norm_px)
        release_tag = ''
        asset_name = ''
        asset_url = ''
        asset_size = 0
        want_sha = ''
        sha_url = ''
        asset_ver = ''

        cur_manifest: dict[str, object] = {}
        man_cur = base_dir / 'manifest.json'
        if man_cur.is_file() and not man_cur.is_symlink():
            with contextlib.suppress(OSError, ValueError):
                parsed_c = json.loads(man_cur.read_text(encoding='utf-8'))
                if isinstance(parsed_c, dict):
                    cur_manifest = parsed_c

        with tempfile.TemporaryDirectory(prefix='.ts-study-local-dl-', dir=str(opt_parent)) as dl_td:
            dl_tar = Path(dl_td) / 'bundle.tar.gz'
            if bundle_override:
                src_p = Path(bundle_override)
                if not src_p.is_file() or src_p.is_symlink():
                    raise RuntimeError(f'指定的本地离线包不存在：{bundle_override}')
                if src_p.stat().st_size > STUDY_LOCAL_MAX_TAR_BYTES:
                    raise RuntimeError('指定的本地离线包体积超出安全上限')
                write_task_state(
                    st_path,
                    active=True, state='running', step='download', progress=45,
                    message=f'正在读取本地离线包 {src_p.name}…',
                )
                shutil.copy2(src_p, dl_tar)
                asset_name = src_p.name
                sha_side = src_p.with_name(src_p.name + '.sha256')
                if sha_side.is_file() and not sha_side.is_symlink():
                    s_map = _parse_sha256sums(sha_side.read_text(encoding='utf-8', errors='ignore'))
                    want_sha = s_map.get(src_p.name) or s_map.get('') or next(iter(s_map.values()), '')
                    if not want_sha or not _SHA256_RE.fullmatch(want_sha):
                        raise RuntimeError(f'本地校验文件格式无效：{sha_side.name}')
            else:
                write_task_state(
                    st_path,
                    active=True, state='running', step='fetch_meta', progress=18,
                    message='正在查询 GitHub Release 最新本机视觉离线包…',
                )
                raw_rels = download_fn(
                    STUDY_LOCAL_RELEASES_API,
                    max_bytes=2 * 1024 * 1024,
                    proxy_routes=routes,
                    headers={'Accept': 'application/vnd.github+json'},
                    timeout=18,
                    total_timeout=45,
                )
                rels = json.loads(raw_rels.decode('utf-8'))
                picked = _select_study_local_asset(rels if isinstance(rels, list) else [])
                if picked is None:
                    raise RuntimeError('GitHub 上没找到离线看图的安装包（thinksmart-study-local-arm64-*.tar.gz）')
                release_tag, asset_name, asset_url, asset_size, want_sha, sha_url, asset_ver = picked
                if not want_sha and sha_url:
                    raw_sha = download_fn(
                        sha_url,
                        max_bytes=256 * 1024,
                        proxy_routes=routes,
                        timeout=15,
                        total_timeout=35,
                    ).decode('utf-8', errors='ignore')
                    s_map = _parse_sha256sums(raw_sha)
                    want_sha = s_map.get(asset_name) or (s_map.get('') or next(iter(s_map.values()), '') if sha_url.endswith('.sha256') else '')
                if not want_sha or not _SHA256_RE.fullmatch(want_sha):
                    raise RuntimeError('GitHub Release 缺少有效的 SHA-256 校验值，已拒绝安装')

                # Honor force=False: skip re-downloading ~84 MB if the exact verified SHA-256 is already installed
                if (
                    not force
                    and str(cur_manifest.get('bundle_sha256') or '').lower() == want_sha.lower()
                    and collect_study_local_status(state_dir=st_dir, root_prefix=root_prefix, job_active_fn=lambda _u: True, include_disk_bytes=False).get('installed')
                ):
                    if release_tag and str(cur_manifest.get('release_tag') or '').strip() != release_tag:
                        updated_man = dict(cur_manifest, release_tag=release_tag)
                        with contextlib.suppress(OSError):
                            _atomic_write_json(base_dir / 'manifest.json', updated_man, mode=0o644)
                            if os.name == 'posix' and os.geteuid() == 0:
                                os.lchown(base_dir / 'manifest.json', 0, 0)
                    ver_lbl = str(cur_manifest.get('version') or asset_ver or '2.0.0').lstrip('vV')
                    write_task_state(
                        st_path,
                        active=False, state='done', step='done', progress=100,
                        finished_at=int(time.time()),
                        message=f'离线看图 v{ver_lbl} 已经是最新的，不用再下载',
                        error='',
                    )
                    return 0

                sz_mb = f'{asset_size / (1024 * 1024):.1f} MB' if asset_size > 0 else '约 84 MB'
                write_task_state(
                    st_path,
                    active=True, state='running', step='download', progress=25,
                    message=f'正在下载 {asset_name}（{sz_mb}）…',
                )
                last_prog = [25, 0.0]

                def _on_dl_prog(done_b: int, tot_b: int) -> None:
                    denom = tot_b if tot_b > 0 else asset_size
                    frac = min(1.0, done_b / denom) if denom > 0 else 0.3
                    pct = min(67, 25 + int(round(frac * 42)))
                    now_t = time.monotonic()
                    if pct == last_prog[0] and (now_t - last_prog[1]) < 4.0:
                        return
                    last_prog[0] = pct
                    last_prog[1] = now_t
                    done_mb = done_b / (1024 * 1024)
                    tot_txt = f' / {denom / (1024 * 1024):.1f} MB' if denom > 0 else ''
                    write_task_state(
                        st_path,
                        active=True, state='running', step='download', progress=pct,
                        message=f'正在下载 {asset_name}（{done_mb:.1f} MB{tot_txt}）…',
                    )

                dl_kw: dict[str, object] = {
                    'max_bytes': STUDY_LOCAL_MAX_TAR_BYTES,
                    'dest_file': dl_tar,
                    'proxy_routes': routes,
                    'timeout': 30,
                    'total_timeout': 480,
                }
                if download_fn is download_trusted_https:
                    dl_kw['progress_cb'] = _on_dl_prog
                res_bytes = download_fn(asset_url, **dl_kw)
                if not dl_tar.is_file() and isinstance(res_bytes, (bytes, bytearray)) and res_bytes:
                    dl_tar.write_bytes(res_bytes)

            write_task_state(
                st_path,
                active=True, state='running', step='verify', progress=72,
                message='正在校验 SHA-256 完整性并解压模型与运行库…',
            )
            h_sha = hashlib.sha256()
            with open(dl_tar, 'rb') as rf:
                for ch in iter(lambda: rf.read(1024 * 1024), b''):
                    h_sha.update(ch)
            got_sha = h_sha.hexdigest().lower()
            if want_sha and got_sha != want_sha.lower():
                raise RuntimeError('离线包 SHA-256 校验不匹配，已中止安装（防止下载损坏）')

            stage_dir = Path(tempfile.mkdtemp(prefix='.thinksmart-study-local.stage.', dir=str(opt_parent)))
            bak_dir = opt_parent / f'.thinksmart-study-local.bak.{os.getpid()}.{int(time.time())}'
            shutil.rmtree(bak_dir, ignore_errors=True)
            moved_bak = False
            swapped = False
            try:
                manifest = _safe_extract_study_local_tar(dl_tar, stage_dir)
                # Reclaim ~84 MB tarball immediately after extraction succeeds
                with contextlib.suppress(OSError):
                    dl_tar.unlink(missing_ok=True)
                manifest['installed_at'] = int(time.time())
                manifest['bundle_sha256'] = got_sha
                if release_tag:
                    manifest['release_tag'] = release_tag
                if asset_name:
                    manifest['asset_name'] = asset_name
                if asset_ver and not manifest.get('version'):
                    manifest['version'] = asset_ver.lstrip('vV')
                _atomic_write_json(stage_dir / 'manifest.json', manifest, mode=0o644)
                _chown_root_tree(stage_dir)

                # Selftest staged directory BEFORE touching any live installation
                write_task_state(
                    st_path,
                    active=True, state='running', step='selftest', progress=84,
                    message='正在执行 ARM64 离线模型启动自检…',
                )
                ok_st, st_msg, _st_models = selftest_fn(stage_dir, root_prefix=root_prefix)
                if not ok_st:
                    raise RuntimeError(st_msg or '离线看图自检没通过')

                write_task_state(
                    st_path,
                    active=True, state='running', step='install', progress=94,
                    message='正在原子替换至 /opt/thinksmart-study-local…',
                )
                _stop_study_local_worker(root_prefix=root_prefix, run_cmd_fn=run_cmd_fn)
                if base_dir.exists():
                    os.replace(base_dir, bak_dir)
                    moved_bak = True
                os.replace(stage_dir, base_dir)
                swapped = True
            except BaseException:
                if swapped:
                    _stop_study_local_worker(root_prefix=root_prefix, run_cmd_fn=run_cmd_fn)
                    with contextlib.suppress(OSError):
                        shutil.rmtree(base_dir, ignore_errors=True)
                if moved_bak and bak_dir.exists() and not base_dir.exists():
                    with contextlib.suppress(OSError):
                        os.replace(bak_dir, base_dir)
                shutil.rmtree(stage_dir, ignore_errors=True)
                raise
            # Post-swap cleanup of old backup is best-effort and MUST sit outside the rollback try/except
            if moved_bak and bak_dir.exists():
                shutil.rmtree(bak_dir, ignore_errors=True)

        disk_mb = _dir_tree_bytes(base_dir) / (1024 * 1024)
        ver_lbl = str(manifest.get('version') or asset_ver or '2.0.0').lstrip('vV')
        write_task_state(
            st_path,
            active=False,
            state='done',
            step='done',
            progress=100,
            finished_at=int(time.time()),
            message=f'离线看图 v{ver_lbl} 装好了（占 {disk_mb:.0f} MB），到「设置 → 学习陪伴」里就能用',
            error='',
        )
        return 0
    except Exception as exc:
        err_s = redact_secrets(str(exc) or type(exc).__name__)[:220]
        write_task_state(
            st_path,
            active=False,
            state='failed',
            finished_at=int(time.time()),
            message=f'离线看图没装成：{err_s}',
            error=err_s,
        )
        return 1
    finally:
        if lock_f is not None:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
            with contextlib.suppress(OSError):
                lock_f.close()


def run_study_local_uninstall(
    *,
    state_dir: Path | None = None,
    root_prefix: str = '',
    run_cmd_fn=_run_cmd,
    job_active_fn=_default_job_unit_active,
) -> dict[str, object]:
    """Uninstall /opt/thinksmart-study-local cleanly, stop any worker, and reclaim ~151 MB disk space."""
    st_dir = state_dir or _default_state_dir()
    st_path = st_dir / STUDY_LOCAL_STATE_FILE
    if not root_prefix and job_active_fn(STUDY_LOCAL_JOB_UNIT):
        return {'ok': False, 'error': '离线看图正在安装，装完再卸载'}

    base_dir = _resolve_path(STUDY_LOCAL_DIR, root_prefix)
    if base_dir.is_symlink():
        return {'ok': False, 'error': '拒绝卸载符号链接路径'}

    lock_f = None
    try:
        lock_f = _open_study_local_lock(st_dir)
        if fcntl is not None:
            try:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return {'ok': False, 'error': '离线看图正在安装或卸载，等它做完再试'}

        _stop_study_local_worker(root_prefix=root_prefix, run_cmd_fn=run_cmd_fn)
        freed_bytes = _dir_tree_bytes(base_dir) if base_dir.is_dir() else 0
        if base_dir.exists():
            try:
                shutil.rmtree(base_dir)
            except OSError as exc:
                return {'ok': False, 'error': f'删除模型目录失败：{exc}'}
        # Stop again after rmtree in case thinksmart-study spawned a worker from its 3s status cache mid-deletion
        _stop_study_local_worker(root_prefix=root_prefix, run_cmd_fn=run_cmd_fn)

        # Clean up any leftover staging/backup directories under /opt
        opt_parent = base_dir.parent
        if opt_parent.is_dir() and not opt_parent.is_symlink():
            with contextlib.suppress(OSError):
                for child in opt_parent.iterdir():
                    if child.name.startswith(('.thinksmart-study-local.stage.', '.thinksmart-study-local.bak.', '.ts-study-local-dl-')) and not child.is_symlink():
                        freed_bytes += _dir_tree_bytes(child)
                        shutil.rmtree(child, ignore_errors=True)

        freed_mb = freed_bytes / (1024 * 1024)
        msg = (
            f'离线看图卸载好了，腾出约 {freed_mb:.1f} MB。学习记录和坐姿校准都还在'
            if freed_bytes > 0
            else '离线看图已经清理干净'
        )
        write_task_state(
            st_path,
            active=False,
            state='idle',
            step='idle',
            progress=0,
            finished_at=int(time.time()),
            message=msg,
            error='',
        )
        res = collect_study_local_status(state_dir=st_dir, root_prefix=root_prefix, job_active_fn=job_active_fn)
        res['freed_bytes'] = freed_bytes
        res['note'] = msg
        return res
    finally:
        if lock_f is not None:
            if fcntl is not None:
                with contextlib.suppress(OSError):
                    fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
            with contextlib.suppress(OSError):
                lock_f.close()

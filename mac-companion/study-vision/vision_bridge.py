#!/usr/bin/env python3
"""Encrypted bridge between the ThinkSmart View study monitor and the local Qwen3.5-9B vision model.

The device reaches this Mac through LAN or the token-gated public_gateway.py
(route /<token>/study/v1 -> 127.0.0.1:8084/study/v1). Pictures of the child must not cross the
network readable, so every request and reply is sealed end to end with a shared secret
(stdlib only, the same code runs on the device):

  keys      enc/mac = HMAC-SHA256(secret, "study-vision enc|mac <direction>")
  cipher    ciphertext = plaintext XOR SHAKE256(enc_key || nonce)        (16-byte random nonce)
  integrity tag = HMAC-SHA256(mac_key, "v1|<ts>|" || nonce || ciphertext)  (encrypt-then-MAC)
  replay    requests older/newer than 120 s or with a seen nonce are refused;
            the reply carries the request nonce and is sealed in the other direction.

Nothing is kept: the pictures (one check = a burst of up to 4 frames, in time order) live in memory
for the one model call. When the device stands in portrait / upside down, it sends its gravity-sensor
rotation and all burst frames are turned upright in one batch with macOS's built-in `sips` in a
private temp dir (0700, removed immediately) before the model sees them.
Secret: ~/.config/study-vision/secret (hex, chmod 600).
Model: llama-server (STUDY_VISION_LLM, default http://127.0.0.1:8083).
"""
from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import httpx

_LOCAL_ENV_JSON = Path(__file__).resolve().parent / ".env.json"
if _LOCAL_ENV_JSON.is_file() and not _LOCAL_ENV_JSON.is_symlink():
    try:
        for _ek, _ev in json.loads(_LOCAL_ENV_JSON.read_text(encoding="utf-8")).items():
            if isinstance(_ek, str) and isinstance(_ev, (str, int)):
                os.environ.setdefault(_ek, str(_ev))
    except (OSError, ValueError):
        pass

SECRET_FILE = os.environ.get("STUDY_VISION_SECRET_FILE", os.path.expanduser("~/.config/study-vision/secret"))
_SECRET_CACHE = {"sig": None, "bytes": b""}
_SECRET_LOCK = threading.Lock()


def _get_secret() -> bytes:
    p = Path(SECRET_FILE)
    if p.is_symlink():
        raise RuntimeError(f"refusing symlink study-vision secret: {p}")
    st = p.stat()
    sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    with _SECRET_LOCK:
        if _SECRET_CACHE["sig"] == sig and len(_SECRET_CACHE["bytes"]) >= 16:
            return _SECRET_CACHE["bytes"]
        sec = bytes.fromhex(p.read_text(encoding="utf-8").strip())
        if len(sec) < 16:
            raise RuntimeError(f"study-vision secret must be at least 16 bytes (32 hex chars): {p}")
        _SECRET_CACHE["sig"] = sig
        _SECRET_CACHE["bytes"] = sec
        return sec


LLM = os.environ.get("STUDY_VISION_LLM", "http://127.0.0.1:8083").strip().rstrip("/")
LLM_FALLBACK = os.environ.get("STUDY_VISION_LLM_FALLBACK", "").strip().rstrip("/")
MODEL_NAME = os.environ.get("STUDY_VISION_MODEL", "qwen3.5-9b").strip() or "qwen3.5-9b"
LLM_API_KEY_ENV = os.environ.get("STUDY_VISION_API_KEY", "").strip()
LLM_API_KEY_FILE = Path(
    os.path.expanduser(os.environ.get("STUDY_VISION_API_KEY_FILE", "~/.config/study-vision/llm_api_key"))
)
PORT = int(os.environ.get("STUDY_VISION_PORT", "8084"))
MAX_BODY = 8 * 1024 * 1024
MAX_IMAGES = 4          # a check sends a short burst of frames (3, 4 s apart) in time order
MAX_AGE = 120

CACHE = Path(os.path.expanduser("~/Library/Caches/study-vision"))
LOG_DIR = Path(os.path.expanduser("~/Library/Logs/study-vision"))
LOG_FILES = ("bridge.out.log", "bridge.err.log", "llm.out.log", "llm.err.log")
LOG_MAX_BYTES = 10 * 1024 * 1024
LOG_ROTATE_INTERVAL = 300.0
_log_rotate_lock = threading.Lock()
_last_log_rotate = 0.0
_seen = {}


def _rotate_logs_if_needed(force: bool = False) -> None:
    """Copy-and-truncate study-vision LaunchAgent logs exceeding 10 MB without breaking open FDs."""
    global _last_log_rotate
    now = time.monotonic()
    if not force and (now - _last_log_rotate) < LOG_ROTATE_INTERVAL:
        return
    if not _log_rotate_lock.acquire(blocking=force):
        return
    try:
        now = time.monotonic()
        if not force and (now - _last_log_rotate) < LOG_ROTATE_INTERVAL:
            return
        _last_log_rotate = now
        for name in LOG_FILES:
            p = LOG_DIR / name
            try:
                if p.exists() and p.stat().st_size > LOG_MAX_BYTES:
                    shutil.copy2(p, LOG_DIR / f"{name}.1")
                    os.truncate(p, 0)
            except OSError:
                pass
    finally:
        _log_rotate_lock.release()


_seen_lock = threading.Lock()
_model_lock = threading.Lock()  # llama-server has one slot; queue requests here
MAX_IMAGE_BYTES = 2 * 1024 * 1024


class ModelBusy(RuntimeError):
    pass


# ---- sealing (identical on the device) -------------------------------------------------
def _keys(direction):
    sec = _get_secret()
    enc = hmac.new(sec, b"study-vision enc " + direction.encode(), hashlib.sha256).digest()
    mac = hmac.new(sec, b"study-vision mac " + direction.encode(), hashlib.sha256).digest()
    return enc, mac


def _xor(data, enc, nonce):
    if not data:
        return b""
    ks = hashlib.shake_256(enc + nonce).digest(len(data))
    return (int.from_bytes(data, "big") ^ int.from_bytes(ks, "big")).to_bytes(len(data), "big")


def seal(direction, obj):
    enc, mac = _keys(direction)
    nonce, ts = os.urandom(16), int(time.time())
    ct = _xor(json.dumps(obj, ensure_ascii=False).encode(), enc, nonce)
    tag = hmac.new(mac, b"v1|%d|" % ts + nonce + ct, hashlib.sha256).digest()
    b64 = lambda b: base64.b64encode(b).decode()
    return {"v": 1, "ts": ts, "nonce": b64(nonce), "ct": b64(ct), "tag": b64(tag)}


def unseal(direction, env):
    enc, mac = _keys(direction)
    if not isinstance(env, dict) or type(env.get("v")) is not int or env["v"] != 1 or type(env.get("ts")) is not int:
        raise PermissionError("bad envelope")
    ts = env["ts"]
    nonce, ct, tag = (base64.b64decode(env[k], validate=True) for k in ("nonce", "ct", "tag"))
    want = hmac.new(mac, b"v1|%d|" % ts + nonce + ct, hashlib.sha256).digest()
    canonical = base64.b64encode(nonce).decode()
    if len(nonce) != 16 or len(tag) != 32 or env["nonce"] != canonical or not hmac.compare_digest(tag, want):
        raise PermissionError("bad seal")
    if abs(time.time() - ts) > MAX_AGE:
        raise PermissionError("stale")
    data = json.loads(_xor(ct, enc, nonce))
    if not isinstance(data, dict):
        raise ValueError("request must be an object")
    return data, canonical


def _fresh_nonce(nonce):
    now = time.time()
    with _seen_lock:
        for k in [k for k, t in _seen.items() if now - t > 2 * MAX_AGE]:
            del _seen[k]
        if nonce in _seen:
            return False
        while len(_seen) >= 4096:
            _seen.pop(next(iter(_seen)), None)
        _seen[nonce] = now
        return True


def _jpeg_dimensions_safe(raw: bytes, max_dim: int = 6144) -> bool:
    """Inspect JPEG SOF headers before invoking external sips/ffmpeg to block decompression bombs."""
    i = 2
    n = len(raw)
    while i + 4 <= n:
        if raw[i] != 0xFF:
            i += 1
            continue
        while i < n and raw[i] == 0xFF:
            i += 1
        if i >= n:
            break
        marker = raw[i]
        i += 1
        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            continue
        if marker == 0xDA or i + 2 > n:
            break
        seg_len = (raw[i] << 8) | raw[i + 1]
        if seg_len < 2 or i + seg_len > n:
            return False
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if seg_len < 7:
                return False
            h = (raw[i + 3] << 8) | raw[i + 4]
            w = (raw[i + 5] << 8) | raw[i + 6]
            return 0 < w <= max_dim and 0 < h <= max_dim and (w * h) <= 25_000_000
        i += seg_len
    return False


def upright_batch(frames_b64, rotate):
    """Turn all camera frames clockwise by `rotate` degrees in a single `sips` invocation."""
    raws = []
    for image_b64 in frames_b64:
        if not isinstance(image_b64, str) or len(image_b64) > 4 * ((MAX_IMAGE_BYTES + 2) // 3):
            raise ValueError("image size")
        raw = base64.b64decode(image_b64, validate=True)
        if not 4 <= len(raw) <= MAX_IMAGE_BYTES or not raw.startswith(b"\xff\xd8\xff") or not _jpeg_dimensions_safe(raw):
            raise ValueError("image must be JPEG")
        raws.append(raw)
    if rotate not in (90, 180, 270) or not raws:
        return list(frames_b64)
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as d:
        paths = []
        for idx, raw in enumerate(raws):
            path = os.path.join(d, f"f{idx}.jpg")
            with open(path, "wb") as f:
                f.write(raw)
            paths.append(path)
        if os.path.exists("/usr/bin/sips"):
            subprocess.run(["/usr/bin/sips", "-r", str(rotate), *paths], capture_output=True, timeout=10, check=True)
            out_paths = paths
        else:
            vf = {90: "transpose=1", 180: "transpose=2,transpose=2", 270: "transpose=2"}[rotate]
            out_paths = []
            for idx, path in enumerate(paths):
                rpath = os.path.join(d, f"r{idx}.jpg")
                subprocess.run(
                    ["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", path, "-vf", vf, "-q:v", "3", rpath],
                    capture_output=True,
                    timeout=10,
                    check=True,
                )
                out_paths.append(rpath)
        out = []
        for path in out_paths:
            with open(path, "rb") as f:
                out.append(base64.b64encode(f.read()).decode())
        return out


def upright(image_b64, rotate):
    """Turn the camera frame clockwise by `rotate` degrees (the intercom's gravity-sensor rot_deg)."""
    return upright_batch([image_b64], rotate)[0]


# ---- voice/GPU coordination ------------------------------------------------------------
VOICE_HEALTH_URLS = [
    u.strip()
    for u in os.environ.get(
        "STUDY_VISION_VOICE_HEALTH_URLS",
        "http://127.0.0.1:8010/health,http://127.0.0.1:8011/health",
    ).split(",")
    if u.strip()
]
VOICE_WAIT_MAX_S = float(os.environ.get("STUDY_VISION_VOICE_WAIT_MAX", "14.0"))
VOICE_QUIET_S = float(os.environ.get("STUDY_VISION_VOICE_QUIET", "2.5"))
VOICE_ASR_QUIET_S = float(os.environ.get("STUDY_VISION_VOICE_ASR_QUIET", "4.2"))
TOTAL_MODEL_TIMEOUT_S = float(os.environ.get("STUDY_VISION_TOTAL_TIMEOUT", "75.0"))
INFERRING_MARKER = CACHE / "inferring.json"
GPU_HOLD_DIR = Path(os.path.expanduser("~/Library/Caches/xiaozhi-voice/gpu-holds"))
_LLM_PARSED = urlparse(LLM)
_LLM_PORT = _LLM_PARSED.port or 8083
_cached_llm_pid = {"pid": 0, "ts": 0.0}
_llm_pid_lock = threading.Lock()


def _is_pid_alive(pid: int) -> bool:
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _is_local_llama_pid(pid: int, port: int = 0) -> bool:
    if pid <= 1 or pid == os.getpid() or not _is_pid_alive(pid):
        return False
    chk_port = port or _LLM_PORT
    try:
        res = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True,
            text=True,
            timeout=1.0,
        )
        cmd = (res.stdout or "").strip()
        return "llama-server" in cmd and bool(re.search(rf"(?:^|\s|=){chk_port}(?:\s|$)", cmd))
    except Exception:
        return False


def _find_llm_pid(port: int = 0, force: bool = False) -> int:
    chk_port = port or _LLM_PORT
    if not port and _LLM_PARSED.hostname not in (None, "", "127.0.0.1", "localhost"):
        return 0
    now = time.monotonic()
    with _llm_pid_lock:
        cached = int(_cached_llm_pid["pid"])
        same_port = _cached_llm_pid.get("port") == chk_port
        if cached > 1 and same_port and (now - _cached_llm_pid["ts"]) < 600.0 and _is_pid_alive(cached):
            return cached
        if not force and (cached == 0 and same_port and _cached_llm_pid["ts"] > 0.0 and (now - _cached_llm_pid["ts"]) < 2.0):
            return 0
        try:
            res = subprocess.run(
                ["lsof", "-b", "-nPt", f"-iTCP:{chk_port}", "-sTCP:LISTEN"],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            for line in (res.stdout or "").splitlines():
                line = line.strip()
                if line.isdigit():
                    pid = int(line)
                    if _is_local_llama_pid(pid, chk_port):
                        _cached_llm_pid["pid"] = pid
                        _cached_llm_pid["port"] = chk_port
                        _cached_llm_pid["ts"] = now
                        return pid
        except Exception:
            pass
        _cached_llm_pid["pid"] = 0
        _cached_llm_pid["port"] = chk_port
        _cached_llm_pid["ts"] = now
        return 0


@contextlib.contextmanager
def _gpu_hold_flock():
    GPU_HOLD_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(GPU_HOLD_DIR / ".lock"), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _is_voice_busy_or_recent(interactive: bool = False) -> bool:
    for url in VOICE_HEALTH_URLS:
        try:
            with urllib.request.urlopen(url, timeout=0.3) as r:
                data = json.loads(r.read(65536))
            if (
                data.get("voice_active")
                or data.get("tts_busy")
                or data.get("asr_busy")
                or data.get("translation_busy")
            ):
                return True
            if not interactive:
                asr_age = data.get("last_asr_age_s")
                if isinstance(asr_age, (int, float)) and asr_age < VOICE_ASR_QUIET_S:
                    return True
                age = data.get("last_voice_age_s")
                if isinstance(age, (int, float)) and age < VOICE_QUIET_S:
                    return True
        except Exception:
            pass
    return False


def _wait_for_voice_quiet(max_wait: float = VOICE_WAIT_MAX_S, interactive: bool = False) -> float:
    if max_wait <= 0 or not VOICE_HEALTH_URLS:
        return 0.0
    t0 = time.monotonic()
    waited = 0.0
    while _is_voice_busy_or_recent(interactive=interactive):
        waited = time.monotonic() - t0
        if waited >= max_wait:
            return waited
        time.sleep(min(0.25, max_wait - waited))
    return time.monotonic() - t0


def _mark_inferring_start(pid: int, port: int = 0) -> int:
    if pid <= 1 or not _is_pid_alive(pid):
        pid = _find_llm_pid(port, force=True)
    if pid <= 1:
        return 0
    CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = CACHE / f".inferring.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps({"pid": pid, "port": int(port or _LLM_PORT), "ts": time.time()}), encoding="utf-8")
    os.replace(tmp, INFERRING_MARKER)
    return pid


def _clear_inferring_and_resume(target_pid: int = 0, port: int = 0) -> None:
    try:
        with _gpu_hold_flock():
            with contextlib.suppress(OSError):
                INFERRING_MARKER.unlink(missing_ok=True)
            now = time.time()
            live_for_target = 0
            for p in GPU_HOLD_DIR.glob("*.lease"):
                remove = False
                try:
                    data = json.loads(p.read_text(encoding="utf-8"))
                    owner_pid = int(data.get("owner_pid") or 0)
                    tpid = int(data.get("target_pid") or 0)
                    exp = float(data.get("exp") or 0.0)
                    is_grace = bool(data.get("grace"))
                    if exp <= now or not _is_pid_alive(owner_pid) or is_grace:
                        remove = True
                    elif target_pid <= 1 or tpid == target_pid:
                        live_for_target += 1
                except Exception:
                    remove = True
                if remove:
                    with contextlib.suppress(OSError):
                        p.unlink(missing_ok=True)
            if target_pid > 1 and live_for_target == 0 and _is_local_llama_pid(target_pid, port):
                with contextlib.suppress(OSError):
                    os.kill(target_pid, signal.SIGCONT)
    except Exception:
        with contextlib.suppress(OSError):
            INFERRING_MARKER.unlink(missing_ok=True)


# ---- model call ------------------------------------------------------------------------
_HTTP_CLIENT = httpx.Client(
    limits=httpx.Limits(max_keepalive_connections=4, max_connections=8, keepalive_expiry=300.0),
    http2=False,
)


def _llm_headers(extra=None):
    headers = dict(extra or {})
    if LLM_API_KEY_ENV:
        headers["Authorization"] = f"Bearer {LLM_API_KEY_ENV}"
        return headers
    try:
        if LLM_API_KEY_FILE.exists():
            key = LLM_API_KEY_FILE.read_text(encoding="utf-8").strip()
            if key:
                headers["Authorization"] = f"Bearer {key}"
    except OSError:
        pass
    return headers


def _resolve_llm_url(base: str, path: str) -> str:
    if path == "/v1/chat/completions":
        if base.endswith("/chat/completions"):
            return base
        if base.endswith(("/v1", "/v3", "/v4")):
            return base + "/chat/completions"
    elif path == "/health":
        b = base[:-len("/chat/completions")] if base.endswith("/chat/completions") else base
        if b.endswith(("/v1", "/v3", "/v4")):
            return b + "/models"
        return b + path
    return base + path


_BASE_DEAD_UNTIL: dict[str, float] = {}
_BASE_DEAD_LOCK = threading.Lock()
DEAD_BASE_COOLDOWN_S = float(os.environ.get("STUDY_VISION_DEAD_COOLDOWN", "180.0"))
_DNS_CACHE: dict[str, tuple[str, float]] = {}
_DNS_LOCK = threading.Lock()


def _is_local_base(base: str) -> bool:
    host = (urlparse(base).hostname or "").lower()
    return host in ("", "127.0.0.1", "localhost", "::1")


def _resolve_host_bounded(host: str, timeout_s: float = 1.0) -> str:
    h = (host or "").strip()
    if not h or h in ("127.0.0.1", "localhost", "::1") or re.fullmatch(r"\d+\.\d+\.\d+\.\d+", h):
        return "127.0.0.1" if h == "localhost" else h
    now = time.monotonic()
    with _DNS_LOCK:
        hit = _DNS_CACHE.get(h)
        if hit and hit[1] > now:
            return hit[0]
    box: list[str] = []

    def _lookup() -> None:
        with contextlib.suppress(Exception):
            infos = socket.getaddrinfo(h, None, socket.AF_INET, socket.SOCK_STREAM)
            if infos:
                box.append(str(infos[0][4][0]))

    t = threading.Thread(target=_lookup, daemon=True)
    t.start()
    t.join(timeout_s)
    ip = box[0] if box else ""
    with _DNS_LOCK:
        _DNS_CACHE[h] = (ip, time.monotonic() + (120.0 if ip else 30.0))
    return ip


def _ordered_llm_bases() -> list[str]:
    raw_list = [LLM]
    for item in str(LLM_FALLBACK or "").split(","):
        u = item.strip().rstrip("/")
        if u and u not in raw_list:
            raw_list.append(u)
    now = time.monotonic()
    healthy = []
    cooled = []
    with _BASE_DEAD_LOCK:
        for b in raw_list:
            if not b:
                continue
            if _BASE_DEAD_UNTIL.get(b, 0.0) > now:
                cooled.append(b)
            else:
                healthy.append(b)
    return healthy + cooled


def _mark_base_status(base: str, ok: bool) -> None:
    with _BASE_DEAD_LOCK:
        if ok:
            _BASE_DEAD_UNTIL.pop(base, None)
        elif not _is_local_base(base):
            _BASE_DEAD_UNTIL[base] = time.monotonic() + DEAD_BASE_COOLDOWN_S


def _llm_request(method, path, json_bytes=None, timeout=10.0, interactive: bool = False):
    bases = _ordered_llm_bases()
    headers = _llm_headers({"Content-Type": "application/json"} if json_bytes is not None else None)
    last_exc = None
    is_infer = (method == "POST" and path == "/v1/chat/completions")
    failed_endpoints: set[tuple[str, int]] = set()
    for i, base in enumerate(bases):
        parsed_b = urlparse(base)
        b_host = parsed_b.hostname or ""
        b_port = parsed_b.port or (443 if parsed_b.scheme == "https" else 80)
        local_gpu = is_infer and _is_local_base(base)
        resolved_ip = "127.0.0.1" if _is_local_base(base) else _resolve_host_bounded(b_host, 1.0)
        if not resolved_ip:
            last_exc = httpx.ConnectError(f"DNS lookup timed out for {b_host}")
            _mark_base_status(base, False)
            if i + 1 < len(bases):
                continue
            raise last_exc
        if (resolved_ip, b_port) in failed_endpoints:
            _mark_base_status(base, False)
            if i + 1 < len(bases):
                continue
            if last_exc is not None:
                raise last_exc
        vl_pid = 0
        local_port = 0
        req_timeout = timeout
        if local_gpu:
            local_port = parsed_b.port or _LLM_PORT
            pre_pid = _find_llm_pid(local_port)
            port_up = pre_pid > 1
            if not port_up and local_port:
                try:
                    with socket.create_connection(("127.0.0.1", int(local_port)), timeout=0.15):
                        port_up = True
                except OSError:
                    port_up = False
            waited = _wait_for_voice_quiet(interactive=interactive) if port_up else 0.0
            if waited >= 0.3:
                print(time.strftime("%H:%M:%S"), f"study wait_voice_quiet {waited:.2f}s", flush=True)
            vl_pid = _mark_inferring_start(pre_pid, local_port)
            eff_total = max(25.0, TOTAL_MODEL_TIMEOUT_S - waited)
            req_timeout = httpx.Timeout(eff_total, connect=3.0)
        elif isinstance(timeout, httpx.Timeout):
            req_timeout = httpx.Timeout(timeout.read or 45.0, connect=min(timeout.connect or 1.8, 1.8))
        else:
            req_timeout = httpx.Timeout(float(timeout), connect=min(float(timeout), 1.8))
        try:
            target_url = _resolve_llm_url(base, path)
            for wake_try in range(3):
                resp = _HTTP_CLIENT.request(
                    method, target_url, content=json_bytes, headers=headers, timeout=req_timeout
                )
                if resp.status_code == 503 and wake_try < 2 and "loading" in (resp.text or "").lower():
                    time.sleep(1.2)
                    continue
                break
            resp.raise_for_status()
            _mark_base_status(base, True)
            if i > 0 and is_infer:
                print(time.strftime("%H:%M:%S"), f"vision failover -> {b_host}:{b_port}", flush=True)
            return resp
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            code = exc.response.status_code if exc.response is not None else 0
            if code >= 500 or code in (408, 429):
                if not _is_local_base(base):
                    failed_endpoints.add((resolved_ip, b_port))
                _mark_base_status(base, False)
                if i + 1 < len(bases):
                    continue
            raise
        except httpx.TransportError as exc:
            last_exc = exc
            if not _is_local_base(base):
                failed_endpoints.add((resolved_ip, b_port))
            _mark_base_status(base, False)
            if i + 1 < len(bases):
                continue
            raise
        finally:
            if local_gpu:
                _clear_inferring_and_resume(vl_pid, local_port)
    raise last_exc


def ask_model(prompt, images_b64, max_tokens, interactive: bool = False):
    parts = [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b}} for b in images_b64]
    mt_cap = 512 if len(images_b64) >= 3 else 1536
    eff_mt = max(16, min(int(max_tokens), mt_cap))
    # Place static instruction text before images so llama-server --cache-ram hits prefix KV cache across checks
    body = {
        "model": MODEL_NAME,
        "temperature": 0.1,
        "max_tokens": eff_mt,
        "chat_template_kwargs": {"enable_thinking": False},
        "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}] + parts}],
    }
    payload = json.dumps(body).encode()
    lock_wait = 35.0 if (interactive or int(max_tokens) >= 250) else 20.0
    if not _model_lock.acquire(timeout=lock_wait):
        raise ModelBusy("another check is still processing")
    try:
        r = _llm_request(
            "POST",
            "/v1/chat/completions",
            json_bytes=payload,
            timeout=httpx.Timeout(TOTAL_MODEL_TIMEOUT_S, connect=1.8),
            interactive=interactive,
        )
        data = r.json()
    finally:
        _model_lock.release()
    choices = data.get("choices") if isinstance(data, dict) else None
    msg = choices[0].get("message", {}) if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    content = msg.get("content") if isinstance(msg, dict) else ""
    if isinstance(content, list):
        content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
    if not isinstance(content, str):
        content = ""
    cleaned = re.sub(r"^(?:\s*<think>)?.*?</think>\s*", "", content, flags=re.DOTALL)
    return re.sub(r"^\s*<think>.*", "", cleaned, flags=re.DOTALL).strip()


_POST_SEM = threading.Semaphore(4)


_HEALTH_MEMO = [0.0, False]


class Handler(BaseHTTPRequestHandler):
    server_version = "study-vision"

    def setup(self):
        super().setup()
        self.connection.settimeout(30)

    def log_message(self, fmt, *args):  # no request lines with addresses in the log
        pass

    def _send(self, code, obj):
        raw = json.dumps(obj).encode()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError, TimeoutError, OSError):
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

    def do_GET(self):
        _rotate_logs_if_needed()
        if self.path == "/health":
            return self._send(200, {"status": "ok", "ok": True})
        if self.path != "/study/health":
            return self._send(404, {"error": "not found"})
        now_m = time.monotonic()
        if _HEALTH_MEMO[0] > 0.0 and (now_m - _HEALTH_MEMO[0]) < 2.0:
            ok = _HEALTH_MEMO[1]
        else:
            try:
                _llm_request("GET", "/health", timeout=3.0)
                ok = True
            except Exception:
                ok = False
            _HEALTH_MEMO[0] = now_m
            _HEALTH_MEMO[1] = ok
        self._send(200, {"ok": True, "model_ready": ok, "model": MODEL_NAME})

    def do_POST(self):
        _rotate_logs_if_needed()
        if self.path != "/study/v1":
            return self._send(404, {"error": "not found"})
        if not _POST_SEM.acquire(timeout=15.0):
            return self._send(429, {"error": "busy"})
        try:
            return self._handle_study_post()
        finally:
            _POST_SEM.release()

    def _handle_study_post(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._send(400, {"error": "invalid length"})
        if not 0 < length <= MAX_BODY:
            return self._send(413, {"error": "size"})
        try:
            req, nonce = unseal("req", json.loads(self.rfile.read(length)))
            if not _fresh_nonce(nonce):
                raise PermissionError("replay")
        except Exception:
            return self._send(403, {"error": "denied"})
        started = time.monotonic()
        try:
            rotate = req.get("rotate", 0)
            if type(rotate) is not int or rotate not in (0, 90, 180, 270):
                raise ValueError("rotation")
            frames = req.get("images_b64") or [req.get("image_b64", "")]   # old single-frame clients too
            if not isinstance(frames, list) or not 0 < len(frames) <= MAX_IMAGES:
                raise ValueError("frames")
            prompt = req.get("prompt")
            if not isinstance(prompt, str) or not 0 < len(prompt) <= 8000:
                raise ValueError("prompt")
            images = upright_batch(frames, rotate)
            raw_mt = req.get("max_tokens")
            is_inter = bool(req.get("interactive"))
            text = ask_model(
                prompt,
                images,
                200 if raw_mt is None or isinstance(raw_mt, bool) else raw_mt,
                interactive=is_inter,
            )
            reply = {
                "ok": True,
                "re": nonce,
                "text": text,
                "rotated": rotate,
                "frames": len(images),
                "ms": int((time.monotonic() - started) * 1000),
            }
        except Exception as e:
            reply = {"ok": False, "re": nonce, "error": type(e).__name__}
        print(
            time.strftime("%H:%M:%S"),
            "study check",
            "ok" if reply["ok"] else reply["error"],
            f'{reply.get("frames", 0)}f',
            f'{reply.get("ms", 0)}ms',
            flush=True,
        )
        self._send(200, seal("resp", reply))


class _VisionServer(ThreadingHTTPServer):
    daemon_threads = True


if __name__ == "__main__":
    _get_secret()
    _rotate_logs_if_needed(force=True)
    _resumed_any = False
    for _cand_b in _ordered_llm_bases():
        if _cand_b and _is_local_base(_cand_b):
            _cp = urllib.parse.urlparse(_cand_b).port or _LLM_PORT
            _clear_inferring_and_resume(_find_llm_pid(_cp), _cp)
            _resumed_any = True
    if not _resumed_any:
        _clear_inferring_and_resume(0)
    _VisionServer(("127.0.0.1", PORT), Handler).serve_forever()

"""Token-protected public entrance to the local voice models (ASR, TTS, translation) and study-vision.

The router forwards an external port to this process; it relays only the model routes of the
8010 voice service and never the /upstream, /local-llm, or /slm relays. The token goes in the path,
because xiaozhi providers can only set a URL for some of these:

    http://<host>:<port>/<token>/tts
    http://<host>:<port>/<token>/v1/audio/transcriptions
    http://<host>:<port>/<token>/translation/v1/chat/completions
    http://<host>:<port>/<token>/study/v1     (ThinkSmart View study monitor -> study-vision bridge;
                                               the body is sealed end to end, see study-vision/vision_bridge.py)

GET /health stays open and only returns {"status":"ok"} so upstream health probes succeed without
exposing internal state.

Config: ~/.config/thinksmart-voice/public_gateway.json  {"port": 8080, "token": "..."}
"""
import asyncio
import hmac
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask

_LOCAL_ENV_JSON = Path(__file__).resolve().parent / ".env.json"
if _LOCAL_ENV_JSON.is_file() and not _LOCAL_ENV_JSON.is_symlink():
    try:
        for _ek, _ev in json.loads(_LOCAL_ENV_JSON.read_text(encoding="utf-8")).items():
            if isinstance(_ek, str) and isinstance(_ev, (str, int)):
                os.environ.setdefault(_ek, str(_ev))
    except (OSError, ValueError):
        pass

CONFIG_PATH = Path(
    os.path.expanduser(os.environ.get("GATEWAY_CONFIG_FILE", "~/.config/thinksmart-voice/public_gateway.json"))
)
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
TOKEN = CONFIG.get("token") if isinstance(CONFIG, dict) else None
if not isinstance(TOKEN, str) or len(TOKEN.strip()) < 16:
    raise RuntimeError("public_gateway.json must define a string 'token' of at least 16 chars")
TOKEN = TOKEN.strip()
_SIBLING_VISION_ENV = Path(__file__).resolve().parent.parent / "study-vision" / ".env.json"
if "GATEWAY_STUDY_UPSTREAM" not in os.environ and _SIBLING_VISION_ENV.is_file() and not _SIBLING_VISION_ENV.is_symlink():
    try:
        _sv_port_raw = json.loads(_SIBLING_VISION_ENV.read_text(encoding="utf-8")).get("STUDY_VISION_PORT")
        _sv_port = int(str(_sv_port_raw).strip()) if _sv_port_raw is not None else 0
        if 1 <= _sv_port <= 65535:
            os.environ.setdefault("GATEWAY_STUDY_UPSTREAM", f"http://127.0.0.1:{_sv_port}")
    except (OSError, ValueError, TypeError, AttributeError):
        pass
UPSTREAM = os.environ.get("GATEWAY_UPSTREAM", "http://127.0.0.1:8010")
STUDY_UPSTREAM = os.environ.get("GATEWAY_STUDY_UPSTREAM", "http://127.0.0.1:8084")
ALLOWED = (
    ("POST", "tts"),
    ("POST", "v1/audio/speech"),
    ("POST", "v1/audio/transcriptions"),
    ("GET", "v1/models"),
    ("GET", "translation/v1/"),
    ("POST", "translation/v1/"),
    ("POST", "study/v1"),
    ("GET", "study/health"),
)
HOP_HEADERS = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "authorization", "accept-encoding"}

MAX_BODY_BYTES = 16 * 1024 * 1024
logger = logging.getLogger("xiaozhi-gateway")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
client = httpx.AsyncClient(
    timeout=httpx.Timeout(120.0, connect=3.0),
    limits=httpx.Limits(max_keepalive_connections=32, max_connections=64, keepalive_expiry=300.0),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        await client.aclose()


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def _safe_log_path(path: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "?", str(path or ""))[:200]


def _allowed(method: str, path: str) -> bool:
    if not path or "\\" in path or "%" in path or path.startswith("/") or "\x00" in path:
        return False
    if not _SAFE_PATH_RE.fullmatch(path):
        return False
    if any(seg in ("", ".", "..") for seg in path.rstrip("/").split("/")):
        return False
    return any(method == m and (path == p or (p.endswith("/") and path.startswith(p))) for m, p in ALLOWED)


@app.get("/health")
async def health():
    return {"status": "ok"}


_RELAY_SEM = asyncio.Semaphore(8)


@app.api_route("/{token}/{path:path}", methods=["GET", "POST"])
async def relay(token: str, path: str, request: Request):
    client_ip = request.client.host if request.client else "?"
    safe_p = _safe_log_path(path)
    if not hmac.compare_digest(token.encode("utf-8", "surrogatepass"), TOKEN.encode("utf-8")):
        logger.warning("rejected bad token from %s for /%s", client_ip, safe_p)
        return JSONResponse({"error": "not found"}, status_code=404)
    if not _allowed(request.method, path):
        logger.warning("rejected %s /%s from %s (not a model route)", request.method, safe_p, client_ip)
        return JSONResponse({"error": "not found"}, status_code=404)

    route_cap = 262144 if path in ("tts", "v1/audio/speech") else MAX_BODY_BYTES
    cl_hdr = request.headers.get("content-length")
    if cl_hdr:
        try:
            if int(cl_hdr) > route_cap:
                return JSONResponse({"detail": "Payload too large"}, status_code=413)
        except ValueError:
            pass
    await _RELAY_SEM.acquire()
    sem_released = False

    def _release_sem() -> None:
        nonlocal sem_released
        if not sem_released:
            sem_released = True
            _RELAY_SEM.release()

    try:
        chunks = []
        total_bytes = 0
        async for chunk in request.stream():
            total_bytes += len(chunk)
            if total_bytes > route_cap:
                _release_sem()
                return JSONResponse({"detail": "Payload too large"}, status_code=413)
            chunks.append(chunk)
        body_bytes = b"".join(chunks)

        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
        base = (STUDY_UPSTREAM if path in ("study/v1", "study/health") else UPSTREAM).rstrip("/")
        upstream = client.build_request(
            request.method, f"{base}/{path}", params=request.query_params, headers=headers, content=body_bytes
        )
        norm_path = upstream.url.path.lstrip("/")
        if not _allowed(request.method, norm_path):
            _release_sem()
            logger.warning("rejected normalized %s /%s from %s", request.method, safe_p, client_ip)
            return JSONResponse({"error": "not found"}, status_code=404)
        try:
            resp = await client.send(upstream, stream=True)
        except httpx.HTTPError as exc:
            _release_sem()
            logger.warning(
                "upstream error for %s /%s from %s: %s: %s",
                request.method, safe_p, client_ip, type(exc).__name__, exc,
            )
            return JSONResponse({"error": "upstream unavailable"}, status_code=502)
    except BaseException:
        _release_sem()
        raise
    logger.info("%s /%s from %s -> %d", request.method, safe_p, client_ip, resp.status_code)
    out_headers = {k: v for k, v in resp.headers.items() if k.lower() not in HOP_HEADERS | {"content-encoding"}}

    closed = False

    async def close_upstream():
        nonlocal closed
        try:
            if not closed:
                closed = True
                await resp.aclose()
        finally:
            _release_sem()

    async def body():
        try:
            async for chunk in resp.aiter_bytes():
                yield chunk
        except httpx.HTTPError as exc:
            logger.warning(
                "upstream stream interrupted for %s /%s from %s: %s: %s",
                request.method, safe_p, client_ip, type(exc).__name__, exc,
            )
        finally:
            await close_upstream()

    return StreamingResponse(
        body(),
        status_code=resp.status_code,
        headers=out_headers,
        media_type=resp.headers.get("content-type"),
        background=BackgroundTask(close_upstream),
    )


@app.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
async def everything_else(rest: str):
    return Response(status_code=404)


if __name__ == "__main__":
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    uvicorn.run(app, host="0.0.0.0", port=int(CONFIG.get("port", 8080)), log_level="warning")

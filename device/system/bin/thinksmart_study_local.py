#!/opt/thinksmart-addons/venv/bin/python -B
"""Async controller and Hybrid VLM fusion helpers (V2 Pro) for ThinkSmart on-device study CV.

Manages the isolated native ARM64 worker subprocess (`thinksmart_study_worker.py`)
so local MediaPipe + ONNXRuntime models load on demand while study companion is ON
and release 100% of their RAM as soon as study companion is turned OFF or idle.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import os
import sys
import time
from pathlib import Path

LOG = logging.getLogger('study.local')

DEFAULT_BASE_DIR = Path('/opt/thinksmart-study-local')
POSE_CANDIDATES = ('pose_landmarker_full.task', 'pose_landmarker_lite.task')
OBJ_CANDIDATES = ('nanodet-plus-m_416.onnx', 'efficientdet_lite0.tflite')
EMO_CANDIDATES = ('enet_b0_8_va_mtl.onnx', 'mbf_va_mtl.onnx')


def _local_dirs() -> tuple[Path, Path]:
    base = Path(os.environ.get('STUDY_LOCAL_BASE_DIR', str(DEFAULT_BASE_DIR)))
    site_dir = Path(os.environ.get('STUDY_LOCAL_SITE_DIR', str(base / 'site-packages')))
    models_dir = Path(os.environ.get('STUDY_LOCAL_MODELS_DIR', str(base / 'models')))
    return site_dir, models_dir


def _worker_script() -> Path:
    env_p = os.environ.get('STUDY_LOCAL_WORKER', '').strip()
    if env_p:
        return Path(env_p)
    here = Path(__file__).resolve().parent / 'thinksmart_study_worker.py'
    if here.is_file():
        return here
    return Path('/usr/local/bin/thinksmart_study_worker.py')


def _first_present(models_dir: Path, names: tuple[str, ...]) -> str:
    for nm in names:
        if (models_dir / nm).is_file():
            return nm
    return ''


_STATUS_CACHE: tuple[tuple[str, str, str], float, dict] | None = None
_STATUS_CACHE_TTL = 3.0


def local_engine_status() -> dict:
    """Fast filesystem probe (zero heavy imports, 3s TTL cache) reporting on-device CV readiness."""
    global _STATUS_CACHE
    site_dir, models_dir = _local_dirs()
    worker_p = _worker_script()
    cache_key = (str(site_dir), str(models_dir), str(worker_p))
    now = time.monotonic()
    if _STATUS_CACHE is not None and _STATUS_CACHE[0] == cache_key and (now - _STATUS_CACHE[1]) < _STATUS_CACHE_TTL:
        return dict(_STATUS_CACHE[2])
    mp_ok = (site_dir / 'mediapipe').is_dir()
    ort_ok = (site_dir / 'onnxruntime').is_dir()
    face_m = 'face_landmarker.task' if (models_dir / 'face_landmarker.task').is_file() else ''
    pose_m = _first_present(models_dir, POSE_CANDIDATES)
    obj_m = _first_present(models_dir, OBJ_CANDIDATES)
    emo_m = _first_present(models_dir, EMO_CANDIDATES)
    missing_req = []
    if not face_m:
        missing_req.append('face_landmarker.task')
    if not pose_m:
        missing_req.append('pose_landmarker_full.task')
    present_opt = [m for m in (obj_m, emo_m) if m]
    obj_ready = bool((obj_m.endswith('.onnx') and ort_ok) or (obj_m.endswith('.tflite') and mp_ok))
    emo_ready = bool(emo_m and ort_ok)
    worker_ok = worker_p.is_file()
    ready = bool(mp_ok and not missing_req and worker_ok)
    is_pro = bool(pose_m == 'pose_landmarker_full.task' and obj_m == 'nanodet-plus-m_416.onnx' and emo_m == 'enet_b0_8_va_mtl.onnx')
    res = {
        'ready': ready,
        'profile': 'pro' if is_pro else ('standard' if ready else 'none'),
        'worker_ok': worker_ok,
        'mediapipe_ok': mp_ok,
        'onnxruntime_ok': ort_ok,
        'models_ok': not missing_req,
        'missing_models': missing_req,
        'optional_models': present_opt,
        'selected_models': {
            'face': face_m, 'pose': pose_m, 'object': obj_m, 'emotion': emo_m,
        },
        'emotion_ready': emo_ready,
        'object_ready': obj_ready,
        'models_dir': str(models_dir),
    }
    _STATUS_CACHE = (cache_key, now, res)
    return dict(res)


def should_escalate_to_vlm(
    local_res: dict,
    *,
    checks_since_vlm: int,
    vlm_every: int,
    manual: bool,
    mac_configured: bool,
) -> tuple[bool, str]:
    """Decide whether Hybrid mode should escalate this burst to Mac VLM for semantic verification."""
    if not mac_configured:
        return False, ''
    if manual:
        return True, 'manual_verify'
    if not local_res.get('present'):
        return False, ''
    if local_res.get('needs_vlm'):
        return True, str(local_res.get('vlm_reason') or 'local_trigger')
    if vlm_every > 0 and checks_since_vlm >= vlm_every:
        return True, 'periodic_audit'
    return False, ''


def merge_local_and_vlm(local_res: dict, vlm_res: dict, vlm_reason: str = '') -> dict:
    """Fuse local CV telemetry (posture geometry, emotion, fatigue, VA) with Mac VLM semantic judgment."""
    merged = dict(vlm_res)
    if merged.get('present') and merged.get('posture') == 'unknown' and local_res.get('posture') in ('good', 'slouch', 'lying', 'tilted'):
        merged['posture'] = local_res['posture']
    if merged.get('present'):
        for k in ('emotion', 'emotion_cn', 'valence', 'arousal', 'fatigue'):
            if k in local_res and local_res[k] is not None:
                merged[k] = local_res[k]
    if 'metrics' in local_res and local_res['metrics'] is not None:
        merged['metrics'] = local_res['metrics']
    merged['engine_used'] = 'hybrid'
    merged['vlm_reason'] = vlm_reason or 'hybrid'
    if local_res.get('ms') is not None:
        merged['local_ms'] = local_res['ms']
    if vlm_res.get('ms') is not None:
        merged['vlm_ms'] = vlm_res['ms']
    return merged


class LocalStudyEngine:
    """On-demand async manager for the isolated local CV worker subprocess."""

    def __init__(self, idle_unload_s: float = 240.0):
        self._lock = asyncio.Lock()
        self._proc: asyncio.subprocess.Process | None = None
        self._last_used = 0.0
        self._load_ms = 0
        self._last_ms = 0
        self._models_info: dict = {}
        self.idle_unload_s = max(30.0, float(idle_unload_s))

    def status(self) -> dict:
        st = local_engine_status()
        running = bool(self._proc is not None and self._proc.returncode is None)
        st.update({
            'worker_running': running,
            'load_ms': self._load_ms if running else 0,
            'last_ms': self._last_ms,
        })
        if self._models_info and running:
            st['loaded_models'] = dict(self._models_info)
        return st

    async def _ensure_worker(self, emotion: bool = True) -> asyncio.subprocess.Process:
        if self._proc is not None and self._proc.returncode is None:
            return self._proc
        st = local_engine_status()
        if not st['ready']:
            miss = ', '.join(st['missing_models']) if st['missing_models'] else 'mediapipe/worker'
            raise RuntimeError(f'本机离线视觉引擎未就绪（缺少：{miss}）')
        site_dir, models_dir = _local_dirs()
        worker_p = _worker_script()
        env = dict(os.environ)
        env['STUDY_LOCAL_SITE_DIR'] = str(site_dir)
        env['STUDY_LOCAL_MODELS_DIR'] = str(models_dir)
        env['STUDY_LOCAL_EMOTION'] = '1' if emotion else '0'
        env['OMP_NUM_THREADS'] = '2'
        env['OPENBLAS_NUM_THREADS'] = '2'
        env['MALLOC_ARENA_MAX'] = '2'
        proc = await asyncio.create_subprocess_exec(
            sys.executable, '-B', str(worker_p),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            limit=2 * 1024 * 1024,
        )
        try:
            if proc.stdout is None:
                raise RuntimeError('local worker missing stdout pipe')
            raw_line = await asyncio.wait_for(proc.stdout.readline(), timeout=25.0)
            if not raw_line:
                raise RuntimeError(f'local worker exited during startup (rc={proc.returncode})')
            hello = json.loads(raw_line.decode('utf-8'))
            if not isinstance(hello, dict) or not hello.get('ready'):
                raise RuntimeError(f'local worker invalid handshake: {hello!r}')
            self._proc = proc
            self._load_ms = int(hello.get('load_ms') or 0)
            self._models_info = hello.get('models') if isinstance(hello.get('models'), dict) else {}
            self._last_used = time.monotonic()
            LOG.info('local study CV worker ready in %d ms (%s)', self._load_ms, self._models_info)
            return proc
        except BaseException:
            self._proc = None
            await self._kill_proc(proc, force=isinstance(sys.exc_info()[1], asyncio.CancelledError))
            raise

    @staticmethod
    async def _reap_proc_bounded(proc: asyncio.subprocess.Process, timeout: float = 2.0) -> bool:
        """Wait up to timeout for proc exit while preserving CancelledError and never leaking detached task exceptions."""
        cancelled = False
        reap = asyncio.create_task(asyncio.wait_for(proc.wait(), timeout=timeout))
        reap.add_done_callback(lambda t: None if t.cancelled() else t.exception())
        while not reap.done():
            try:
                await asyncio.shield(reap)
            except asyncio.CancelledError:
                cancelled = True
            except Exception:
                break
        return cancelled

    @classmethod
    async def _kill_proc(cls, proc: asyncio.subprocess.Process | None, *, force: bool = False) -> None:
        if proc is None:
            return
        if proc.stdin is not None:
            with contextlib.suppress(Exception):
                proc.stdin.close()
        cancelled = False
        if proc.returncode is None:
            if force:
                with contextlib.suppress(ProcessLookupError, OSError):
                    proc.kill()
                cancelled = await cls._reap_proc_bounded(proc, timeout=2.0) or cancelled
            else:
                with contextlib.suppress(ProcessLookupError, OSError):
                    proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=2.0)
                except asyncio.CancelledError:
                    cancelled = True
                except Exception:
                    pass
                if proc.returncode is None:
                    with contextlib.suppress(ProcessLookupError, OSError):
                        proc.kill()
                    cancelled = await cls._reap_proc_bounded(proc, timeout=2.0) or cancelled
        if cancelled:
            raise asyncio.CancelledError()

    async def _close_locked(self) -> bool:
        proc = self._proc
        self._proc = None
        if proc is None:
            return False
        cancelled = False
        try:
            if proc.returncode is None and proc.stdin is not None:
                try:
                    proc.stdin.write(b'{"cmd":"quit"}\n')
                    await asyncio.wait_for(proc.stdin.drain(), timeout=1.0)
                    await asyncio.wait_for(proc.wait(), timeout=1.5)
                except asyncio.CancelledError:
                    cancelled = True
                except Exception:
                    pass
        finally:
            try:
                await self._kill_proc(proc, force=cancelled)
            except asyncio.CancelledError:
                cancelled = True
        LOG.info('local study CV worker stopped (RAM released)')
        if cancelled:
            raise asyncio.CancelledError()
        return True

    async def close(self) -> None:
        async with self._lock:
            await self._close_locked()

    async def maybe_unload_idle(self, max_idle_s: float | None = None) -> bool:
        async with self._lock:
            if self._proc is None or self._proc.returncode is not None:
                self._proc = None
                return False
            limit = self.idle_unload_s if max_idle_s is None else max(5.0, float(max_idle_s))
            if self._last_used > 0 and (time.monotonic() - self._last_used) >= limit:
                return await self._close_locked()
            return False

    def is_running(self) -> bool:
        return bool(self._proc is not None and self._proc.returncode is None)

    async def _rpc(self, payload: dict, *, emotion: bool = True, timeout: float = 28.0) -> dict:
        async with self._lock:
            proc = await self._ensure_worker(emotion=emotion)
            line_b = (json.dumps(payload, separators=(',', ':')) + '\n').encode('utf-8')
            try:
                if proc.stdin is None or proc.stdout is None:
                    raise RuntimeError('local worker stdio pipes closed')
                proc.stdin.write(line_b)
                await asyncio.wait_for(proc.stdin.drain(), timeout=5.0)
                resp_line = await asyncio.wait_for(proc.stdout.readline(), timeout=timeout)
                if not resp_line:
                    raise RuntimeError('local worker closed stdout unexpectedly')
                resp = json.loads(resp_line.decode('utf-8'))
            except BaseException:
                self._proc = None
                await self._kill_proc(proc, force=isinstance(sys.exc_info()[1], asyncio.CancelledError))
                raise
            self._last_used = time.monotonic()
            if not isinstance(resp, dict) or not resp.get('ok'):
                raise RuntimeError(str((resp or {}).get('error') or 'local worker failed'))
            return resp

    async def analyze_burst(
        self,
        frames_jpeg: list[bytes],
        rot_deg: int = 0,
        *,
        emotion: bool = True,
        baseline: dict | None = None,
        low_light: bool = False,
        timeout: float = 28.0,
    ) -> dict:
        if not frames_jpeg:
            raise ValueError('empty frames')
        payload = {
            'cmd': 'analyze',
            'rot': int(rot_deg or 0) % 360,
            'emotion': bool(emotion),
            'low_light': bool(low_light),
            'frames_b64': [base64.b64encode(f).decode('ascii') for f in frames_jpeg],
        }
        if isinstance(baseline, dict) and baseline:
            payload['baseline'] = baseline
        resp = await self._rpc(payload, emotion=emotion, timeout=timeout)
        res = resp.get('result')
        if not isinstance(res, dict):
            raise RuntimeError('local worker missing result')
        if isinstance(resp.get('models'), dict):
            self._models_info = dict(resp['models'])
        self._last_ms = int(res.get('ms') or 0)
        res['engine_used'] = 'local'
        return res

    async def calibrate_burst(
        self,
        frames_jpeg: list[bytes],
        rot_deg: int = 0,
        *,
        timeout: float = 25.0,
    ) -> dict:
        if not frames_jpeg:
            raise ValueError('empty frames')
        payload = {
            'cmd': 'calibrate',
            'rot': int(rot_deg or 0) % 360,
            'frames_b64': [base64.b64encode(f).decode('ascii') for f in frames_jpeg],
        }
        resp = await self._rpc(payload, emotion=False, timeout=timeout)
        cal = resp.get('baseline')
        if not isinstance(cal, dict):
            raise RuntimeError('local worker missing baseline')
        return cal

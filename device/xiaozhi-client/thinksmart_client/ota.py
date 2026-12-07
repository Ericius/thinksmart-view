"""Fail-open wrapper around /usr/local/bin/thinksmart_ota.py for thinksmart-client."""
from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

_OTA_MOD = None


def _load_mod():
    global _OTA_MOD
    if _OTA_MOD is not None:
        return _OTA_MOD
    for cand in (
        '/usr/local/bin/thinksmart_ota.py',
        str(Path(__file__).resolve().parents[2] / 'system' / 'bin' / 'thinksmart_ota.py'),
    ):
        if os.path.isfile(cand):
            try:
                spec = importlib.util.spec_from_file_location('thinksmart_ota', cand)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules.setdefault('thinksmart_ota', mod)
                    spec.loader.exec_module(mod)
                    _OTA_MOD = mod
                    return mod
            except Exception:
                pass
    return None


def build_local_status() -> dict:
    m = _load_mod()
    if m is not None:
        return m.build_local_status()
    return {
        'ok': True, 'busy': False, 'state': 'idle', 'progress': 0,
        'message': '', 'config': {'channel': 'release', 'auto_update': False},
        'installed': {'version': '1.0.0'}, 'check': None, 'backups': [],
    }


async def call_ota_ctl_async(payload: dict, timeout: float = 40.0) -> dict:
    m = _load_mod()
    if m is None:
        return {'ok': False, 'error': 'OTA 更新模块未安装'}
    return await m.call_ota_ctl_async(payload, timeout=timeout)


def validate_ota_payload(body: object) -> tuple[dict | None, str | None]:
    m = _load_mod()
    if m is None:
        return None, 'OTA 更新模块未安装'
    return m.validate_ota_payload(body)

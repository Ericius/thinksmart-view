#!/usr/bin/env python3
"""Build a verified ARM64 Study Companion Local CV bundle for GitHub Release distribution.

Creates:
  - thinksmart-study-local-arm64-v<major>.tar.gz  (models + ARMv8.0-A site-packages + manifest.json)
  - thinksmart-study-local-arm64-v<major>.tar.gz.sha256

Usage:
  # Pull directly from a verified 8-inch ThinkSmart View over SSH (recommended on Windows/macOS):
  python tools/build_study_local_bundle.py --ssh thinksmart-8 --version 2.0.0 --out-dir dist

  # Or build locally on the ARM64 device itself:
  python3 tools/build_study_local_bundle.py --src /opt/thinksmart-study-local --version 2.0.0 --out-dir /tmp/dist
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import posixpath
import re
import shlex
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

REQUIRED_MODELS = (
    'face_landmarker.task',
    'pose_landmarker_full.task',
    'nanodet-plus-m_416.onnx',
    'enet_b0_8_va_mtl.onnx',
)
REQUIRED_PKGS = ('mediapipe', 'onnxruntime', 'google/protobuf')
FORBIDDEN_PKGS = ('cv2', 'matplotlib')


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _should_skip_rel(rel_posix: str) -> bool:
    parts = [p for p in rel_posix.split('/') if p]
    if not parts:
        return True
    for seg in parts:
        if seg in ('__pycache__', '.pytest_cache', '.mypy_cache') or seg.startswith('.'):
            return True
        if seg.endswith(('.pyc', '.pyo')):
            return True
    if parts[0] == 'site-packages' and len(parts) >= 2 and parts[1] in FORBIDDEN_PKGS:
        return True
    return False


def _validate_local_src(src_dir: Path) -> dict[str, str]:
    models_dir = src_dir / 'models'
    site_dir = src_dir / 'site-packages'
    if not models_dir.is_dir() or not site_dir.is_dir():
        raise SystemExit(f'错误：源目录缺少 models/ 或 site-packages/：{src_dir}')
    model_hashes: dict[str, str] = {}
    for m in REQUIRED_MODELS:
        mp = models_dir / m
        if not mp.is_file() or mp.stat().st_size < 100_000:
            raise SystemExit(f'错误：缺少或损坏必需模型：{mp}')
        model_hashes[m] = _sha256_file(mp)
    for pkg in REQUIRED_PKGS:
        pp = site_dir / pkg
        if not pp.is_dir():
            raise SystemExit(f'错误：site-packages 缺少运行库目录：{pp}')
    return model_hashes


def _build_from_local_dir(src_dir: Path, out_tar: Path, version: str) -> dict[str, object]:
    model_hashes = _validate_local_src(src_dir)
    manifest = {
        'schema': 1,
        'bundle': 'thinksmart-study-local-arm64',
        'version': version,
        'arch': 'aarch64',
        'profile': 'pro',
        'built_at': int(time.time()),
        'models': {
            'face': 'face_landmarker.task',
            'pose': 'pose_landmarker_full.task',
            'object': 'nanodet-plus-m_416.onnx',
            'emotion': 'enet_b0_8_va_mtl.onnx',
        },
        'model_sha256': model_hashes,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    out_tar.parent.mkdir(parents=True, exist_ok=True)
    tmp_tar = out_tar.with_name(f'.{out_tar.name}.{os.getpid()}.tmp')
    file_count = 0
    try:
        with tarfile.open(tmp_tar, 'w:gz', compresslevel=6) as tf:
            mi = tarfile.TarInfo('manifest.json')
            mi.size = len(manifest_bytes)
            mi.mode = 0o644
            mi.mtime = int(manifest['built_at'])
            tf.addfile(mi, io.BytesIO(manifest_bytes))
            file_count += 1

            for top_name in ('models', 'site-packages'):
                top_dir = src_dir / top_name
                for root, dirs, files in os.walk(top_dir):
                    dirs[:] = sorted(d for d in dirs if d != '__pycache__' and not d.startswith('.'))
                    rel_root = Path(root).relative_to(src_dir).as_posix()
                    if _should_skip_rel(rel_root):
                        dirs[:] = []
                        continue
                    for fn in sorted(files):
                        fp = Path(root) / fn
                        if fp.is_symlink():
                            continue
                        rel_p = posixpath.join(rel_root, fn)
                        if _should_skip_rel(rel_p):
                            continue
                        st = fp.lstat()
                        if not stat.S_ISREG(st.st_mode):
                            continue
                        ti = tf.gettarinfo(str(fp), arcname=rel_p)
                        ti.uid = 0
                        ti.gid = 0
                        ti.uname = ''
                        ti.gname = ''
                        ti.mode = 0o755 if (st.st_mode & 0o111) else 0o644
                        with open(fp, 'rb') as f:
                            tf.addfile(ti, f)
                        file_count += 1
        os.replace(tmp_tar, out_tar)
    finally:
        if tmp_tar.exists():
            tmp_tar.unlink()
    manifest['file_count'] = file_count
    return manifest


def _build_from_ssh(ssh_host: str, remote_src: str, out_tar: Path, version: str, skip_selftest: bool) -> tuple[dict[str, object], int, int]:
    if not ssh_host or ssh_host.startswith('-'):
        raise SystemExit(f'错误：无效 SSH 主机名：{ssh_host!r}')
    remote_py = f"""
import hashlib, io, json, os, posixpath, stat, subprocess, sys, tarfile, tempfile, time
from pathlib import Path

src_dir = Path({remote_src!r})
req_models = {REQUIRED_MODELS!r}
req_pkgs = {REQUIRED_PKGS!r}
forb_pkgs = {FORBIDDEN_PKGS!r}

if not {skip_selftest!r}:
    worker_p = Path('/usr/local/bin/thinksmart_study_worker.py')
    if not worker_p.is_file():
        raise SystemExit('remote missing /usr/local/bin/thinksmart_study_worker.py')
    env = dict(
        os.environ,
        STUDY_LOCAL_BASE_DIR=str(src_dir),
        STUDY_LOCAL_SITE_DIR=str(src_dir / 'site-packages'),
        STUDY_LOCAL_MODELS_DIR=str(src_dir / 'models'),
        STUDY_LOCAL_EMOTION='1',
    )
    p = subprocess.Popen(
        ['/opt/thinksmart-addons/venv/bin/python', '-B', str(worker_p)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
    )
    try:
        out_b, err_b = p.communicate(input=b'{{"cmd":"quit"}}\\n', timeout=30)
        lines = [ln for ln in out_b.decode('utf-8', 'replace').splitlines() if ln.strip()]
        hello = json.loads(lines[0]) if lines else {{}}
        if not isinstance(hello, dict) or not hello.get('ready'):
            err = err_b.decode('utf-8', 'replace')[:300]
            raise SystemExit(f'worker self-test failed: {{hello}} {{err}}')
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait(timeout=3)
        raise SystemExit('worker self-test timed out (30s)')
    finally:
        if p.poll() is None:
            p.kill()
            p.wait(timeout=3)

model_hashes = {{}}
for m in req_models:
    mp = src_dir / 'models' / m
    if not mp.is_file() or mp.stat().st_size < 100000:
        raise SystemExit(f'missing model: {{mp}}')
    h = hashlib.sha256()
    with open(mp, 'rb') as f:
        for ch in iter(lambda: f.read(1048576), b''):
            h.update(ch)
    model_hashes[m] = h.hexdigest()

for pkg in req_pkgs:
    if not (src_dir / 'site-packages' / pkg).is_dir():
        raise SystemExit(f'missing pkg: {{pkg}}')

manifest = {{
    'schema': 1,
    'bundle': 'thinksmart-study-local-arm64',
    'version': {version!r},
    'arch': 'aarch64',
    'profile': 'pro',
    'built_at': int(time.time()),
    'models': {{
        'face': 'face_landmarker.task',
        'pose': 'pose_landmarker_full.task',
        'object': 'nanodet-plus-m_416.onnx',
        'emotion': 'enet_b0_8_va_mtl.onnx',
    }},
    'model_sha256': model_hashes,
}}
manifest_b = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\\n').encode('utf-8')
tmp_fd, tmp_name = tempfile.mkstemp(prefix='ts-study-local-bundle-', suffix='.tar.gz', dir='/tmp')
os.close(tmp_fd)
tmp_out = Path(tmp_name)
cnt = 0
try:
    with tarfile.open(tmp_out, 'w:gz', compresslevel=6) as tf:
        mi = tarfile.TarInfo('manifest.json')
        mi.size = len(manifest_b)
        mi.mode = 0o644
        mi.mtime = int(manifest['built_at'])
        tf.addfile(mi, io.BytesIO(manifest_b))
        cnt += 1
        for top_name in ('models', 'site-packages'):
            top_dir = src_dir / top_name
            for root, dirs, files in os.walk(top_dir):
                dirs[:] = sorted(d for d in dirs if d != '__pycache__' and not d.startswith('.'))
                rel_root = Path(root).relative_to(src_dir).as_posix()
                parts = rel_root.split('/')
                if parts[0] == 'site-packages' and len(parts) >= 2 and parts[1] in forb_pkgs:
                    dirs[:] = []
                    continue
                for fn in sorted(files):
                    if fn.startswith('.') or fn.endswith(('.pyc', '.pyo')):
                        continue
                    fp = Path(root) / fn
                    if fp.is_symlink():
                        continue
                    st = fp.lstat()
                    if not stat.S_ISREG(st.st_mode):
                        continue
                    rel_p = posixpath.join(rel_root, fn)
                    ti = tf.gettarinfo(str(fp), arcname=rel_p)
                    ti.uid = 0; ti.gid = 0; ti.uname = ''; ti.gname = ''
                    ti.mode = 0o755 if (st.st_mode & 0o111) else 0o644
                    with open(fp, 'rb') as f:
                        tf.addfile(ti, f)
                    cnt += 1
    print(json.dumps({{'ok': True, 'path': str(tmp_out), 'files': cnt, 'size': tmp_out.stat().st_size, 'manifest': manifest}}), flush=True)
except BaseException:
    tmp_out.unlink(missing_ok=True)
    raise
"""
    print(f'[1/3] 正在 {ssh_host} 上校验模型自检并构建离线包…', flush=True)
    proc = subprocess.run(
        ['ssh', '--', ssh_host, '/opt/thinksmart-addons/venv/bin/python -B -'],
        input=remote_py.encode('utf-8'),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).decode('utf-8', 'replace').strip()
        raise SystemExit(f'远端打包失败：{err}')
    lines = [ln for ln in proc.stdout.decode('utf-8', 'replace').splitlines() if ln.strip()]
    info = json.loads(lines[-1])
    remote_tar = str(info['path'])
    if not re.fullmatch(r'/tmp/ts-study-local-bundle-[A-Za-z0-9_.-]+\.tar\.gz', remote_tar):
        raise SystemExit(f'远端返回了非预期的临时归档路径：{remote_tar!r}')
    out_tar.parent.mkdir(parents=True, exist_ok=True)
    tmp_local = out_tar.with_name(f'.{out_tar.name}.{os.getpid()}.tmp')
    files_v, unpacked_v = 0, 0
    try:
        print(f'[2/3] 正在拉取归档 ({info["size"] / (1024 * 1024):.1f} MB, {info["files"]} 个文件)…', flush=True)
        rc = subprocess.run(['scp', '--', f'{ssh_host}:{remote_tar}', str(tmp_local)], check=False).returncode
        if rc != 0:
            raise SystemExit(f'scp 拉取失败 (rc={rc})')
        print('[3/3] 正在校验归档完整性与模型 SHA-256…', flush=True)
        files_v, unpacked_v = _verify_tar_integrity(tmp_local)
        os.replace(tmp_local, out_tar)
    finally:
        if tmp_local.exists():
            tmp_local.unlink()
        subprocess.run(['ssh', '--', ssh_host, f'rm -f -- {shlex.quote(remote_tar)}'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    manifest = dict(info['manifest'])
    manifest['file_count'] = info['files']
    return manifest, files_v, unpacked_v


def _verify_tar_integrity(tar_path: Path) -> tuple[int, int]:
    files = 0
    total_bytes = 0
    manifest: dict[str, object] | None = None
    model_actual_hashes: dict[str, str] = {}
    found_pkgs: set[str] = set()
    max_unpack_bytes = 450 * 1024 * 1024
    max_files = 15000
    with tarfile.open(tar_path, 'r:gz') as tf:
        for m in tf.getmembers():
            if m.name.startswith('/') or '\\' in m.name or '\x00' in m.name or '..' in m.name.split('/'):
                raise SystemExit(f'安全校验失败：非法路径 {m.name}')
            if m.issym() or m.islnk() or m.isdev() or m.isfifo() or getattr(m, 'sparse', None):
                raise SystemExit(f'安全校验失败：归档包含不允许的链接、稀疏或设备节点 {m.name}')
            if m.isfile():
                files += 1
                total_bytes += int(m.size or 0)
                if files > max_files or total_bytes > max_unpack_bytes:
                    raise SystemExit('安全校验失败：归档文件数或解压体积超出上限')
                if m.name == 'manifest.json':
                    f = tf.extractfile(m)
                    if f is None:
                        raise SystemExit('校验失败：无法读取 manifest.json')
                    parsed = json.loads(f.read().decode('utf-8'))
                    if not isinstance(parsed, dict):
                        raise SystemExit('校验失败：manifest.json 非 JSON 对象')
                    manifest = parsed
                elif m.name.startswith('models/'):
                    m_name = m.name.split('/', 1)[1]
                    f = tf.extractfile(m)
                    if f is not None:
                        h = hashlib.sha256()
                        for ch in iter(lambda: f.read(1048576), b''):
                            h.update(ch)
                        model_actual_hashes[m_name] = h.hexdigest().lower()
                elif m.name.startswith('site-packages/'):
                    sub = m.name[len('site-packages/'):]
                    top_pkg = sub.split('/', 1)[0]
                    if top_pkg in FORBIDDEN_PKGS:
                        raise SystemExit(f'安全校验失败：归档包含禁止打包的依赖 {top_pkg}')
                    for req_p in REQUIRED_PKGS:
                        if sub.startswith(req_p + '/'):
                            found_pkgs.add(req_p)
    if manifest is None:
        raise SystemExit('校验失败：归档缺少 manifest.json')
    missing_m = [m for m in REQUIRED_MODELS if m not in model_actual_hashes]
    if missing_m:
        raise SystemExit(f'校验失败：归档缺少必需模型 {missing_m}')
    missing_p = [p for p in REQUIRED_PKGS if p not in found_pkgs]
    if missing_p:
        raise SystemExit(f'校验失败：归档缺少必需运行库 {missing_p}')
    want_hashes = manifest.get('model_sha256')
    if not isinstance(want_hashes, dict):
        raise SystemExit('校验失败：manifest.json 缺少 model_sha256')
    for m_name in REQUIRED_MODELS:
        want_h = str(want_hashes.get(m_name) or '').strip().lower()
        if not want_h or model_actual_hashes.get(m_name) != want_h:
            raise SystemExit(f'校验失败：模型 {m_name} SHA-256 与 manifest 不一致')
    return files, total_bytes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Build ARM64 ThinkSmart Study Local CV release bundle.')
    ap.add_argument('--ssh', default='', help='SSH host alias of verified ARM64 device (e.g. thinksmart-8)')
    ap.add_argument('--src', default='/opt/thinksmart-study-local', help='Source directory on device or local host')
    ap.add_argument('--version', default='2.0.0', help='Bundle semantic version (default: 2.0.0)')
    ap.add_argument('--out-dir', default='dist', help='Output directory for .tar.gz and .sha256')
    ap.add_argument('--skip-selftest', action='store_true', help='Skip worker self-test on remote device')
    args = ap.parse_args(argv)

    major = str(args.version).lstrip('vV').split('.', 1)[0] or '2'
    if not re.fullmatch(r'\d+', major):
        raise SystemExit(f'错误：无效版本号：{args.version!r}')
    out_dir = Path(args.out_dir).resolve()
    out_tar = out_dir / f'thinksmart-study-local-arm64-v{major}.tar.gz'
    out_sha = out_dir / f'{out_tar.name}.sha256'

    if args.ssh:
        manifest, files, unpacked_bytes = _build_from_ssh(args.ssh, args.src, out_tar, args.version, args.skip_selftest)
    else:
        manifest = _build_from_local_dir(Path(args.src).resolve(), out_tar, args.version)
        print('[3/3] 正在校验归档完整性与模型 SHA-256…', flush=True)
        files, unpacked_bytes = _verify_tar_integrity(out_tar)

    digest = _sha256_file(out_tar)
    tmp_sha = out_sha.with_name(f'.{out_sha.name}.{os.getpid()}.tmp')
    try:
        tmp_sha.write_text(f'{digest}  {out_tar.name}\n', encoding='utf-8')
        os.replace(tmp_sha, out_sha)
    finally:
        if tmp_sha.exists():
            tmp_sha.unlink()
    print(
        f'BUILD_OK: {out_tar} ({out_tar.stat().st_size / (1024 * 1024):.2f} MB 压缩 / '
        f'{unpacked_bytes / (1024 * 1024):.1f} MB 解压, {files} files, v{manifest["version"]})'
    )
    print(f'SHA256:   {digest}  -> {out_sha}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

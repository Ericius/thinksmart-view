#!/usr/bin/env python3
"""Optional on-device OCR. Run with sudo on Ubuntu 24.04 arm64. No system package upgrades."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

# Pinned from signed Ubuntu noble and noble-security main/universe ARM64 indices.
PACKAGES = {
    'tesseract-ocr': [
        'pool/universe/t/tesseract/tesseract-ocr_5.3.4-1build5_arm64.deb',
        'd6e51e837f5eb9038628e84d8539a4f1fe6643e26f8db4946a397a710601e536',
    ],
    'libarchive13t64': [
        'pool/main/liba/libarchive/libarchive13t64_3.7.2-2ubuntu0.10_arm64.deb',
        '98d0fd3ce65677b5a3c12efb9fa23acd8f756fcc86921f41f2577be8b168f8ba',
    ],
    'liblept5': [
        'pool/universe/l/leptonlib/liblept5_1.82.0-3build4_arm64.deb',
        'ade7e6886511ab34b36ce5207ce4f00f1b030a6939fcdac4a9c1d6eaf3d83284',
    ],
    'libgif7': [
        'pool/main/g/giflib/libgif7_5.2.2-1ubuntu1.2_arm64.deb',
        'ef7849d9887be357725efc55c71456e1b6d4911e88314121471f715f0f0bc0c4',
    ],
    'libtesseract5': [
        'pool/universe/t/tesseract/libtesseract5_5.3.4-1build5_arm64.deb',
        'e0c53e9b7f5b42f0250b288d5a4d3590ea5bf09ab5e937a8b05a0fbc56d63eea',
    ],
    'tesseract-ocr-eng': [
        'pool/universe/t/tesseract-lang/tesseract-ocr-eng_4.1.0-2_all.deb',
        'b1996b3113c78663f4dd16cf18aa1f288b07e9624f8d4a0ddbd7d9b52a234ba7',
    ],
    'tesseract-ocr-chi-sim': [
        'pool/universe/t/tesseract-lang/tesseract-ocr-chi-sim_4.1.0-2_all.deb',
        'beef79c68f0d283e8612dbfee06b1fb0aa1ab1a05f06c9fac239858155af7b9b',
    ],
    'poppler-utils': [
        'pool/main/p/poppler/poppler-utils_24.02.0-1ubuntu9.11_arm64.deb',
        'c5ee7c7eb63eaa1f7bc040d97c6d54a39aa5d6853ac6b84ccc75428b1443cfb0',
    ],
    'libpoppler134': [
        'pool/main/p/poppler/libpoppler134_24.02.0-1ubuntu9.11_arm64.deb',
        '92e53f2b6b975a2c24a690dca92046e2112c7e4e79508628184234e20c06a65d',
    ],
}
DEST = Path('/opt/thinksmart/muse-ocr')


def install():
    if (
        os.geteuid()
        or os.uname().machine != 'aarch64'
        or 'VERSION_CODENAME=noble' not in Path('/etc/os-release').read_text()
    ):
        raise SystemExit('Run as root on an Ubuntu 24.04 arm64 display.')
    if DEST.exists():
        raise SystemExit('OCR directory already exists. Leaving the installed version unchanged.')
    DEST.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(DEST.parent).free < 96 * 1024**2:
        raise SystemExit('Insufficient space for OCR installation.')
    with tempfile.TemporaryDirectory(dir=DEST.parent) as tmp:
        stage = Path(tmp) / 'ocr'
        for name, (path, sha) in PACKAGES.items():
            package = Path(tmp) / (name + '.deb')
            for mirror in ['ports.ubuntu.com', 'mirrors.tuna.tsinghua.edu.cn', 'mirrors.aliyun.com']:
                r = subprocess.run(
                    [
                        'curl',
                        '-fsSL',
                        '--proto',
                        '=https',
                        '--max-time',
                        '60',
                        '--max-filesize',
                        '12000000',
                        'https://' + mirror + '/ubuntu-ports/' + path,
                        '-o',
                        str(package),
                    ]
                )
                if r.returncode == 0 and hashlib.sha256(package.read_bytes()).hexdigest() == sha:
                    break
            else:
                raise SystemExit('Package unavailable or checksum mismatch: ' + name)
            subprocess.run(['dpkg-deb', '-x', str(package), str(stage)], check=True)
            package.unlink()
        model = stage / 'usr/share/tesseract-ocr/5/tessdata/chi_sim.traineddata'
        better = Path(tmp) / 'chi_sim.traineddata'
        subprocess.run(
            [
                'curl',
                '-fsSL',
                '--proto',
                '=https',
                '--max-time',
                '100',
                '--max-filesize',
                '20000000',
                'https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/chi_sim.traineddata',
                '-o',
                str(better),
            ],
            check=True,
        )
        if (
            hashlib.sha256(better.read_bytes()).hexdigest()
            != '4fef2d1306c8e87616d4d3e4c6c67faf5d44be3342290cf8f2f0f6e3aa7e735b'
        ):
            raise SystemExit('Unexpected tessdata_best model, refusing installation')
        better.chmod(0o644)
        better.replace(model)
        env = {
            'LD_LIBRARY_PATH': str(stage / 'usr/lib/aarch64-linux-gnu'),
            'TESSDATA_PREFIX': str(stage / 'usr/share/tesseract-ocr/5/tessdata'),
        }
        langs = subprocess.check_output(
            [stage / 'usr/bin/tesseract', '--list-langs'], env=env, text=True
        ).splitlines()
        assert 'eng' in langs and 'chi_sim' in langs
        for exe in ('pdftoppm', 'pdftotext'):
            subprocess.run([stage / 'usr/bin' / exe, '-v'], env=env, check=True)
        stage.chmod(0o755)
        stage.rename(DEST)
    print('Installed Muse OCR in', DEST)


if __name__ == '__main__':
    install()

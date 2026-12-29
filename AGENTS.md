# AGENTS.md

ThinkSmart View (CD-18781Y): MSM8953 / 2 GB RAM / 8 GB eMMC Ubuntu 24.04 smart display.

## Irreducible Rules
- **No-growth cap (只减不增 · 禁止扩大现有文件)**: all existing large/monolithic files (`home/web/index.html`, `admin/web/index.html`, `thinksmart-home.py`, `thinksmart-admin.py`, `tutor/`, `qqmusic/`, `intercom/`, `monitor/`, `study/`) are strictly **shrink-only (只减不增)** — **never enlarge them** for any new feature, new UI, or new design. Every new feature or design must be built as independent small files (target ≤ 600–800 lines per file), leaving at most minimal wiring (≤ 10–15 lines) in legacy entry files and extracting equivalent/larger old blocks out when touching legacy areas. Consult [`docs/CODE_MAP.md`](docs/CODE_MAP.md) first before searching large files; do not blindly bulk-split untouched legacy monoliths (238 regression tests check static markers).
- **Hardware safety**: never emit unsolicited audio or restart `thinksmart-mic`, `pipewire*`, `wireplumber`, `tas5782m-preinit`, or `thinksmart-intercom-tunnel*`.
- **Timezone & local-first**: read live timezone via `thinksmart_tz` (no hardcoded Shanghai offsets); intercept deterministic local-only voice queries cleanly without invoking the LLM or mutating chat history.
- **Python portability**: add `from __future__ import annotations` when using `X | Y` unions.
- **Verification**: run `python3 -B tools/sync_device.py --check` and targeted `python3 -B -m unittest` suites.

# AGENTS.md

ThinkSmart View (CD-18781Y): MSM8953 / 2 GB RAM / 8 GB eMMC Ubuntu 24.04 smart display.

## Irreducible Rules
- **Code navigation & modular growth**: consult [`docs/CODE_MAP.md`](docs/CODE_MAP.md) first before searching large files (`home/web/index.html`, `admin/web/index.html`, `thinksmart-home.py`, `thinksmart-admin.py`, `tutor/`, `qqmusic/`). Do not bulk-split legacy monoliths blindly (238 regression tests check static markers); instead keep legacy files capped and place new features / tablet capabilities into independent small modules.
- **Hardware safety**: never emit unsolicited audio or restart `thinksmart-mic`, `pipewire*`, `wireplumber`, `tas5782m-preinit`, or `thinksmart-intercom-tunnel*`.
- **Timezone & local-first**: read live timezone via `thinksmart_tz` (no hardcoded Shanghai offsets); intercept deterministic local-only voice queries cleanly without invoking the LLM or mutating chat history.
- **Python portability**: add `from __future__ import annotations` when using `X | Y` unions.
- **Verification**: run `python3 -B tools/sync_device.py --check` and targeted `python3 -B -m unittest` suites.

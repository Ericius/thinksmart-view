<div align="center">

# ThinkSmart View (`CD-18781Y`)

### All-in-One Open-Source AI Voice Desktop Hub · Lossless NAS Music · Interactive AI Blackboard · Touch Network & Modular Full-Stack System

[![Latest Release](https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&color=0b7470)](https://github.com/fubin0478/thinksmart-view/releases/latest)
[![GitHub Stars](https://img.shields.io/github/stars/fubin0478/thinksmart-view?style=flat&color=d97706)](https://github.com/fubin0478/thinksmart-view/stargazers)
[![Hardware](https://img.shields.io/badge/Hardware-Lenovo%20CD--18781Y%20(APQ8053)-2a2d31)](https://github.com/fubin0478/thinksmart-view)
[![OS](https://img.shields.io/badge/OS-Ubuntu%2024.04%20ARM64-E95420)](https://github.com/justhalfbit/thinksmart-ubuntu-image)
[![Standalone](https://img.shields.io/badge/Standalone-%240%20Ready%20(No%20Mac%20Required)-10b981)](docs/USER_GUIDE_EN.md)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

**[🇨🇳 简体中文](README.md)** · **[🇺🇸 English](README_EN.md)** · **[📘 Setup & LLM Guide](docs/USER_GUIDE_EN.md)** · **[⚡ 30s Quick Start](#30-second-quick-start)** · **[✨ Capabilities](#core-capabilities)** · **[📸 Showcase](#live-ui-showcase)** · **[🚀 Install](#brand-new-machine-complete-installation-guide)** · **[🔄 OTA](#release-history--one-click-ota-updates)** · **[❓ FAQ](#frequently-asked-questions-faq)**

<p>
Turn a Lenovo <b>ThinkSmart View (<code>CD-18781Y</code>: APQ8053 / 2GB RAM / 8GB eMMC / 8" <code>1280×800</code> IPS Touch Display / TAS5782M Hi-Fi Amp / Dual DMIC / Front Camera / Accelerometer)</b> into a standalone <b>Ubuntu 24.04 + Wayland (Weston) + PipeWire</b> voice desktop hub, lossless NAS/QQ music station, interactive AI blackboard tutor, and web admin console—with an optional <b>Apple Silicon Mac (<code>MLX</code> / <code>llama.cpp</code>)</b> companion.
</p>

| 🎙️ Native Voice & Custom Wake | 📶 Touch Network & Plugin Center | 🎵 Lossless NAS & AI Tutor | 🔄 Zero-Loss One-Click OTA |
| :---: | :---: | :---: | :---: |
| 3 Presets + 4–5 Char Custom Words<br/>Top Dynamic Capsule + 11 Rich Cards | On-Screen Wi-Fi / DNS / Proxy<br/>15 Plugin Toggles + Live RAM Stats | OpenSubsonic / Navidrome Direct Stream<br/>Dynamic Vector Blackboard + 4-in-1 Toolbox | GitHub Stable Release Only<br/>Code-Protected Secrets + Auto-Rollback |

</div>

| Unified Home (8-Tile Dock · Sunrise Arc · Med Reminders) | Custom 4–5 Char Chinese Wake Words · Polyphone Switcher · Trial Test |
| :---: | :---: |
| ![Unified Home Light](docs/images/v103-home-light.png) | ![Custom Wake Words and Trial Test](docs/images/v103-custom-wakeword.png) |
| **Redesigned Settings → Network (Wi-Fi Card · Custom DNS · Proxy)** | **NAS Lossless Library (OpenSubsonic / Navidrome) · r28 Typography** |
| ![Redesigned Network Settings](docs/images/v105-wifi-network.png) | ![NAS Lossless Music Library](docs/images/v103-nas-music.png) |

---

## 30-Second Quick Start

| Your Device State | Recommended Path | Est. Time | Jump To |
| --- | --- | :---: | --- |
| **Brand-New / Factory Firmware** | Flash `Ubuntu 24.04` via EDL, then run one-shot installer | 20–25 min | [Stage 1: Flash Ubuntu Base](#stage-1-flash-base-ubuntu-2404-image-15-min) |
| **Already Running `thinksmart-ubuntu-image`** | `git clone` and run `install.sh --apply` | 2–3 min | [Stage 2: One-Shot Deploy](#stage-2-one-shot-full-stack-deployment-23-min) |
| **Running `v1.0.2` – `v1.0.4`** | Tap **Settings → System → Check Update → Update Now** | 1–2 min | [Release History & OTA](#release-history--one-click-ota-updates) |
| **Older `v1.0.0` / `v1.0.1`** | Run one-time OTA updater bootstrap, then upgrade in UI | ~2 min | [Expand SSH Bootstrap](#release-history--one-click-ota-updates) |

> [!TIP]
> **Standalone Ready at $0 (No Mac Required)**: Offline Chinese keyword spotting (`Sherpa-ONNX`), local ASR, and **14 free EdgeTTS voices** run directly on the Lenovo unit. Add just **1 cloud LLM API key** (e.g., Zhipu's free `glm-4-flash`, DeepSeek, or Qwen) to unlock every core feature. The Apple Silicon Mac companion is strictly optional for local voice cloning and local vision inference.

---

## Core Capabilities

Current Stable Release: **`v1.0.5`**

| Pillar | Highlights & Engineering Details |
| --- | --- |
| **🎙️ Native XiaoZhi Voice & Custom Wake Words** | • **3 Official Presets + 4–5 Char Custom Chinese Wake Words**: Presets `你好小智`, `小爱同学`, `你好豆包` (undeletable fallback); `6,764`-char GB2312 toned-pinyin table mapped to `kws-zh` with blue polyphone tone chips, anti-false-wake filters, up to `2` active words, and zero-restart hot-reload<br/>• **18s Isolated Trial Wake Test**: Strict per-trial input isolation lets you verify sensitivity live without triggering an LLM turn or stopping a ringing alarm<br/>• **Top Dynamic Capsule + 11 Rich Cards**: Interactive floating cards over any screen with soft music ducking (`listen_duck`), `11` built-in `self.*` MCP tools, `64kbps` Opus, streaming TTS, and native WebRTC AEC |
| **📶 Touch Network Center · 10-Section Settings & Plugin Center** | • **Redesigned Settings → Network (`v1.0.5`)**: Unified status card showing connected Wi-Fi, IP, gateway, DNS, and proxy, paired with nearby/hidden Wi-Fi picker and locked horizontal scroll<br/>• **Custom DNS & System Proxy**: DHCP or manual DNS (AliDNS / DNSPod / 114DNS / Cloudflare presets) with live connectivity probing; Off / Manual HTTP·SOCKS5 / PAC proxy (with local Clash `127.0.0.1:7890` and gateway presets), automatic WebKit/APT/OTA/Hub sync, and safe rollback via privileged `thinksmart-net-ctl`<br/>• **10 Settings Sections + 15-Toggle Plugin Center**: `Display / Sound / Network / XiaoZhi / Chat / Weather / Music / Study / Plugins / System` with Pinyin city search, AirPlay mirroring, Bluetooth speaker switch, live per-service RAM readout, explicit `Not Installed` badges for absent optional units (`mihomo.service`), and unified r28 `>=15px` integer-px typography |
| **🎵 Lossless NAS Music, QQ Music & Radio** | • **OpenSubsonic / Navidrome NAS Music**: Stream bit-perfect `FLAC / WAV` from Synology/Navidrome with HTTP `206` seeking, random discovery, album wall sorting, centered `Back to Albums` control, two-way favorites sync, and lyric cleanup<br/>• **Unified Local Library Tab**: Switch seamlessly across NAS Music, local lossless tracks, and USB drives<br/>• **QQ Music + 76 HD Radio/Audiobook Streams + Dual-Layer Sleep Soundscapes** |
| **📐 AI Blackboard Tutor & 4-in-1 Toolbox** | • **AI Blackboard Tutor (Portrait `800×1280` Recommended)**: Dynamic vector blackboard, Socratic 4-step hints, Ebbinghaus mistake book; phone QR upload prioritizes real physical LAN IPs across subnets; **configurable LLM/vision timeouts** (image mode defaults to `60s` first-token / `110s` first-content / `240s` total with auto-linkage for slow local prefill); USB Doc-Cam silent co-write & dictation<br/>• **4-in-1 Desktop Toolbox + Med Reminders**: **Scientific Calculator**, **English Dictionary** (with **48-IPA audio board** & 132 irregular verbs), **Dual-Child Big-Font Timetable**, **31-Currency Live FX Converter**, and spoken medication schedules |
| **📹 AEC3 Video Intercom & Nezha Monitor** | • **Full-Duplex Video Intercom (`:18091`)**: `15fps` front-camera calling with zero idle CPU usage, `CAP_SETUID` fix, and **WebRTC AEC3 acoustic echo cancellation**<br/>• **Nezha v1 Auto-Discovery Dashboard**: Point Admin at your Nezha v1 dashboard URL to auto-list all public nodes, 3-carrier minute latencies, and `public_note` billing/renewal alerts |
| **🔄 One-Click OTA Updates & Unified Admin** | • **GitHub Stable Release OTA**: One-click upgrade from **Settings → System** or Admin, optional `03:30` idle auto-update, preflight AST/bash validation, and automatic health-check rollback; code-protected paths preserve `admin` password, Wi-Fi, API keys, wake words, `chat.db`, alarms, sessions, and `.venv`<br/>• **Unified Web Admin (`:18091/admin/`)**: Default **`admin/admin`**, **`WAN: OFF`** (`403` by default), `20` live diagnostics, and sanitized/full system backup & restore |

---

## Live UI Showcase

### A. Dynamic Capsule · Custom DNS · Plugin Center & `v1.0.5` OTA

| Top Dynamic Capsule + Interactive Weather Card | Settings → Network · Custom DNS Presets & Probe |
| :---: | :---: |
| ![Dynamic Voice Capsule](docs/images/fusion-voice-capsule.png) | ![Custom DNS Presets and Probe](docs/images/v105-dns-config.png) |
| **Plugin Center (15 Toggles & Live RAM Stats)** | **Settings → System `v1.0.5` · One-Click OTA & Rollback** |
| ![Plugin Center Toggles](docs/images/v103-plugins-center.png) | ![OTA System v1.0.5](docs/images/v105-ota-system.png) |

<details>
<summary>Expand: Dark Home View, Portrait Home (<code>800×1280</code>), Sound/AirPlay & Pinyin City Search</summary>

| Dark Unified Home | Portrait Home (`800×1280`) | Sound Tuning (AirPlay / BT) | Live Pinyin City Search |
| :---: | :---: | :---: | :---: |
| ![Dark Home](docs/images/fusion-home-landscape.png) | ![Portrait Home](docs/images/fusion-home-portrait.png) | ![Sound Settings](docs/images/settings-9sec-sound.png) | ![Weather City Search](docs/images/settings-weather-search.png) |

</details>

### B. AI Blackboard Tutor & 4-in-1 Study Toolbox

| Phone QR Photo Upload (Real LAN IP + r28 UI) | Portrait Dynamic Blackboard (`800×1280`) | USB Doc-Cam Silent Co-Write (`800×1280`) |
| :---: | :---: | :---: |
| ![AI Tutor QR Upload](docs/images/v103-tutor-qr-light.png) | ![Portrait AI Blackboard](docs/images/tutor-portrait-blackboard.png) | ![USB Doc-Cam Co-Write](docs/images/tutor-doccam-cowrite.png) |

| English Dictionary & 48-IPA Board | Scientific Calculator (Exact Simplification) | 31-Currency Live FX Converter |
| :---: | :---: | :---: |
| ![English Dictionary](docs/images/toolbox-dict.png) | ![Scientific Calculator](docs/images/toolbox-calc.png) | ![Live FX Converter](docs/images/toolbox-fx.png) |

<details>
<summary>Expand: Portrait Dictionary Keyboard, Phone Crop Studio & Landscape Blackboard</summary>

| Portrait Dictionary | Phone Crop Studio | Landscape Blackboard |
| :---: | :---: | :---: |
| ![Portrait Dictionary](docs/images/toolbox-portrait-dict.png) | ![Phone Crop Studio](docs/images/tutor-mobile-upload.png) | ![Landscape Blackboard](docs/images/tutor-landscape-blackboard.png) |

</details>

### C. Unified Web Admin (`:18091/admin/`) & Media / Server Dashboards

| Unified LLM Hub & `WAN: OFF` Gate | Dedicated 3-Tier AI Tutor Models | Built-in EdgeTTS & Offline Sherpa-ONNX ASR |
| :---: | :---: | :---: |
| ![Admin LLM Settings](docs/images/admin-settings-llm.png) | ![Admin AI Tutor Settings](docs/images/admin-settings-tutor.png) | ![Admin Voice Settings](docs/images/admin-settings-voice.png) |

| Lossless QQ Music & 76 HD Radio Streams | Pomodoro Focus & Dual-Layer Soundscapes | Nezha Server Probe Dashboard |
| :---: | :---: | :---: |
| ![Lossless Music and Radio](docs/images/music-radio.jpg) | ![Focus and Soundscape](docs/images/focus-soundscape.jpg) | ![Server Monitor](docs/images/server-monitor.jpg) |

---

## Release History & One-Click OTA Updates

| Version | Highlights | Upgrade Path |
| --- | --- | --- |
| **`v1.0.5`** | Redesigned touch **Settings → Network** (Wi-Fi/IP/Gateway/DNS/Proxy status card, custom DNS presets & probing, HTTP/SOCKS5/PAC proxy with automatic rollback); AI Tutor slow vision prefill timeout linkage; Plugin Center `Not Installed` badges; centered NAS `Back to Albums` button; wake-trial isolation & OTA recovery/preflight hardening | `v1.0.2`–`v1.0.4`: one-click in UI |
| **`v1.0.4`** | Community fixes (#5/#8/#9 & PR #10): track `data/.config.example.yaml` + `install.sh` fallback; Plugin Center support for absent optional units (`mihomo.service`); Admin display fallback directly to `:8090` when monitor disabled; configurable AI Tutor LLM/vision timeouts; stricter wake-trial isolation & OTA commit pinning | `v1.0.2`/`v1.0.3`: one-click in UI |
| **`v1.0.3`** | Custom 4–5 char Chinese wake words (polyphone tones, anti-false-wake, 18s trial test) & new presets (`你好小智 / 小爱同学 / 你好豆包`); Intercom `CAP_SETUID` + WebRTC AEC3; AI Tutor real LAN IP QR upload; r28 UI font/button overhaul; nightly OTA & checksum hardening | `v1.0.2`: one-click in UI |
| **`v1.0.2`** | OpenSubsonic / Navidrome NAS lossless music + unified Local Library tab; zero-jitter touch keyboard; protected config OTA & emergency rollback; Plugin Center lock hardening | `v1.0.0`/`v1.0.1`: run one-time SSH bootstrap below first |
| **`v1.0.1`** | GitHub Stable Release OTA updater & rollback, AI Tutor & Plugin Center enhancements | — |
| **`v1.0.0`** | Initial native unified full-stack release | — |

> [!NOTE]
> **Upgrading from `v1.0.2`+**: Tap **Settings → System → Check Update → Update Now** on the touchscreen (or in Web Admin). Takes ~1–2 minutes and preserves all local settings, API keys, Wi-Fi, wake words, alarms, and chat history.

<details>
<summary>⚠️ Upgrading from <code>v1.0.0</code> / <code>v1.0.1</code> to <code>v1.0.5</code> (One-Time SSH OTA Bootstrap, No Reflash Required)</summary>

Units running `v1.0.0` or `v1.0.1` contain an older pre-flight check bug that parses the extensionless Bash script `thinksmart-airplay-tune` as Python. Run this one-time SSH command to update the local OTA updater first, then one-click upgrade to `v1.0.5` in the UI:

```bash
bash -c '
set -e
PROXY=""
(echo > /dev/tcp/127.0.0.1/7890) 2>/dev/null && PROXY="-x http://127.0.0.1:7890"
BASE="https://raw.githubusercontent.com/fubin0478/thinksmart-view/v1.0.5/device/system"
curl -fsSL $PROXY "$BASE/bin/thinksmart_ota.py" -o /tmp/thinksmart_ota.py || curl -fsSL "$BASE/bin/thinksmart_ota.py" -o /tmp/thinksmart_ota.py
curl -fsSL $PROXY "$BASE/sbin/thinksmart-ota-ctl" -o /tmp/thinksmart-ota-ctl || curl -fsSL "$BASE/sbin/thinksmart-ota-ctl" -o /tmp/thinksmart-ota-ctl
python3 -B -c "import ast, pathlib, sys; [ast.parse(pathlib.Path(p).read_text(encoding=sys.argv[1])) for p in sys.argv[2:]]" utf-8 /tmp/thinksmart_ota.py /tmp/thinksmart-ota-ctl
sudo install -m 0644 /tmp/thinksmart_ota.py /usr/local/bin/thinksmart_ota.py
sudo install -m 0755 /tmp/thinksmart-ota-ctl /usr/local/sbin/thinksmart-ota-ctl
rm -f /tmp/thinksmart_ota.py /tmp/thinksmart-ota-ctl
echo "OTA updater updated! Now open Settings -> System on the device to install v1.0.5."
'
```

</details>

---

## Brand-New Machine Complete Installation Guide

> [!IMPORTANT]
> **Model Check**: Supports **ONLY Lenovo ThinkSmart View `CD-18781Y`** (Qualcomm `APQ8053`, 2GB RAM, 8GB eMMC). Does **NOT** support ThinkSmart View Plus. No power button—boots automatically on power-in.

### Stage 1: Flash Base Ubuntu 24.04 Image (~15 min)

> [!TIP]
> If your unit is **already running** [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) with Wi-Fi and SSH working, **skip straight to [Stage 2](#stage-2-one-shot-full-stack-deployment-23-min)**!

1. Install [`bkerler/edl`](https://github.com/bkerler/edl) on Windows/macOS/Linux (Windows: install **`WinUSB`** via [Zadig](https://zadig.akeo.ie/) on `QUSB__BULK (05C6:9008)`) and download:
   - `lk2nd.img`: [`rickx/ubuntu-thinksmart` prebuilt/lk2nd.img](https://github.com/rickx/ubuntu-thinksmart/raw/main/prebuilt/lk2nd.img) (`SHA256: c81b036c75028c3d5aa915c72c89e075bc044360fe964c2ec0afb1d4a6f5209b`)
   - `bootstrap-pmos-ssh-generic-qcom-msm8953.img`: [`rickx/ubuntu-thinksmart` bootstrap-2026-05-22](https://github.com/rickx/ubuntu-thinksmart/releases/tag/bootstrap-2026-05-22) (`SHA256: 7d79db19b0911647bf6ab0a9a2924ef5cf83b4674798a54acdcbd41cdf07921b`)
   - `thinksmart-ubuntu-20261101.img.xz`: [`justhalfbit/thinksmart-ubuntu-image` Releases](https://github.com/justhalfbit/thinksmart-ubuntu-image/releases) (decompress to `~3.46 GB` `.img`).

<details>
<summary>Expand Full EDL (9008) Backup, GPT Partition Rewrite & Flash Commands</summary>

2. Enter EDL (unplug power 30s, connect USB-C to host, hold `Volume +` and `Volume −` while plugging in power for 3–5s until screen stays black) and dump your unique factory eMMC backup:
   ```bash
   edl printgpt 2>&1 | tee gpt-before.txt     # Confirm APQ8053 & total_blocks:15269888
   edl rf stock-full-emmc-unit1.bin           # Full ~7.8 GB factory eMMC backup
   ```
3. Flash `lk2nd` + `bootstrap` (re-enter EDL if needed) and rewrite GPT on device (`root` login on screen):
   ```bash
   edl w boot lk2nd.img
   edl w system bootstrap-pmos-ssh-generic-qcom-msm8953.img
   edl reset
   # On the device screen console (login as root):
   sudo /usr/local/sbin/apply-ubuntu-gpt.sh
   ```
4. Unplug 30s, re-enter EDL, flash Ubuntu 24.04, connect Wi-Fi on welcome screen, and change default `ubuntu` & `root` SSH passwords:
   ```bash
   edl w system thinksmart-ubuntu-20261101.img
   edl reset
   ```

</details>

### Stage 2: One-Shot Full-Stack Deployment (~2–3 min)

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # Read-only structure & AST syntax check
sudo bash device/install.sh --apply     # Full idempotent install (camera DTB, UxPlay 1.74, AAC, all services)
sudo reboot                             # Reboot once to activate hardware & prewarmed services
```

<details>
<summary>Option B: Offline Bare-Metal Bundle & One-Step Backup Restore</summary>

Build a standalone bundle with `python tools/build_baremetal_package.py --out-dir ./dist`, and optionally export a backup from an existing unit via Admin → System Backup / Restore (or `sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-backup.tar.gz`):

```bash
mkdir -p /tmp/ts-installer
tar -xzf /tmp/thinksmart-baremetal-installer-*.tar.gz -C /tmp/ts-installer
bash /tmp/ts-installer/install.sh --check
sudo bash /tmp/ts-installer/install.sh --apply
# Optional one-step restore:
# sudo bash /tmp/ts-installer/install.sh --apply --restore-backup /tmp/ts-backup.tar.gz
sudo reboot
```

</details>

### Stage 3: Post-Reboot Verification & 3-Minute Setup

1. Run `/usr/local/bin/diagnose-wake.sh` and confirm `0 errors, 0 warnings`.
2. Open **`http://<device-lan-ip>:18091/admin/`** (check your device IP under **Settings → System**, or tap **Settings → XiaoZhi → 接口密钥、人设与联网搜索** to show the QR link), change the default **`admin` / `admin`** password, and add **one LLM API key** under **Large Models** (see **[📘 Setup & LLM Guide](docs/USER_GUIDE_EN.md)**).

> [!WARNING]
> **USB Power & Multi-Device Tip**: Stand the unit upright in **Portrait (`800×1280`)** for AI Tutor, and always connect USB Document Cameras or USB flash drives through an **externally powered 5V/PD USB Hub** (`thinksmart-usb-host` + `thinksmart-usb-watchdog` handle recovery automatically). Disable or differentiate the intercom tunnel port if running multiple units online.

---

## Repository Layout & Architecture

<details>
<summary>Expand: Tracked <code>525</code>-File Layout & Maintenance Commands</summary>

- [`device/`](device/): `525` tracked device files across [`xiaozhi-client/`](device/xiaozhi-client/), [`xiaozhi-hub/`](device/xiaozhi-hub/), [`home/`](device/home/), [`qqmusic/`](device/qqmusic/), [`monitor/`](device/monitor/), [`intercom/`](device/intercom/), [`study/`](device/study/), [`tutor/`](device/tutor/), [`admin/`](device/admin/), [`kiosk/`](device/kiosk/), [`system/`](device/system/) (`thinksmart-net-ctl`, `thinksmart-plugin-ctl`, `thinksmart_wakeword*`, `thinksmart_ota*`, `thinksmart-ota-ctl`), [`prebuilt/arm64/`](device/prebuilt/arm64/), [`configs/`](device/configs/) (including NetworkManager proxy dispatcher `90-thinksmart-wifi-proxy`), [`tests/`](device/tests/), and [`install.sh`](device/install.sh).
- [`tools/`](tools/): `sync_device.py` (525-file SHA256 diff, atomic backup & live sync) and `build_baremetal_package.py`.
- [`mac-companion/`](mac-companion/): Optional Apple Silicon `MLX` voice cloning (`Qwen3-ASR` + `Qwen3-TTS`) & `Qwen3.5-9B` E2EE study-vision companion.
- [`docs/`](docs/): Bilingual guides ([`USER_GUIDE.md`](docs/USER_GUIDE.md) / [`USER_GUIDE_EN.md`](docs/USER_GUIDE_EN.md)).

```bash
python tools/sync_device.py --host root@<device-ip> --diff
python tools/sync_device.py --host root@<device-ip> --apply --verify
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-full.tar.gz
```

</details>

---

## Frequently Asked Questions (FAQ)

<details>
<summary>Expand 6 Most Common Questions (Nezha Discovery, $0 Standalone Use, OTA Safety, Custom Wake Rules, DNS/Proxy Rollback, USB Hub)</summary>

1. **Does Nezha Monitor automatically display whatever servers my Nezha dashboard monitors?** — Yes. Enter your Nezha v1 URL in Admin and the screen auto-discovers all publicly visible nodes (plus 3-carrier latencies and `public_note` billing cycles). Hide a node from guests in Nezha to exclude it.
2. **Can it run completely standalone without an Apple Silicon Mac?** — Yes, 100%. Offline Chinese KWS (`Sherpa-ONNX`), local ASR, and 14 free EdgeTTS voices run directly on the Lenovo unit. Only 1 cloud LLM key is required (free `glm-4-flash` works at $0).
3. **Will OTA updates overwrite my API keys, Wi-Fi, wake words, or chat history?** — No. All user secrets, configs, `chat.db`, alarms, and `.venv` live under code-protected paths that OTA never overwrites or deletes, and failed health checks auto-roll back.
4. **Why are custom wake words limited to 4–5 common Simplified Chinese characters?** — To balance near-instant hit rates with minimal false wakes on a 2GB ARM64 device, `6,764` GB2312 toned characters are supported (with blue polyphone tone chips), blocking ASCII/single-char repeats/common spoken phrases while allowing ABAB pairs and up to `2` active words.
5. **What if I enter a broken DNS or proxy setting on the touchscreen?** — Tap **Test DNS / Test Connection / Test PAC** before saving; if applying changes via `thinksmart-net-ctl` breaks activation or fails checks, it automatically restores the previous working snapshot, and LAN addresses always bypass proxies.
6. **Why does an external USB Doc-Cam or flash drive disconnect without an external hub?** — The bottom Type-C OTG port has limited power budget; always connect high-draw USB cameras or drives via an **externally powered 5V/PD USB Hub**.

</details>

---

## Security · Credits & License

- **Sanitized & Zero-Credential Repo**: Zero real passwords, API keys, cookies, refresh tokens, or EXIF metadata in Git; all secrets and `scrypt` admin hashes are generated locally under `0600`/`0700` permissions, with `/admin/`, `/tutor/`, and `/study/` returning HTTP `403` on WAN unless explicitly enabled.
- **Upstream Credits**: [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) · [`rickx/ubuntu-thinksmart`](https://github.com/rickx/ubuntu-thinksmart) · `xiaozhi-esp32-server` · `Sherpa-ONNX` · `UxPlay`
- **License**: Copyright (c) 2026 fubin0478. Released under the [GNU General Public License v3.0 (GPL-3.0)](LICENSE) (hardware binaries in [`device/prebuilt/arm64/`](device/prebuilt/arm64/) follow their respective upstream open-source licenses; see [`device/prebuilt/arm64/README.md`](device/prebuilt/arm64/README.md)).

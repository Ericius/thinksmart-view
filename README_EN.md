<div align="center">

# ThinkSmart View

**Turn a spare Lenovo ThinkSmart View (CD-18781Y) into a standalone home AI voice desktop display**

AI voice assistant · Lossless NAS music · AI blackboard tutor · Touch network settings · Plugin center

[![Release](https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&color=0b7470)](https://github.com/fubin0478/thinksmart-view/releases/latest)
[![Hardware](https://img.shields.io/badge/Hardware-CD--18781Y-2a2d31)](https://github.com/fubin0478/thinksmart-view)
[![Ubuntu](https://img.shields.io/badge/Ubuntu-24.04%20ARM64-E95420)](https://github.com/justhalfbit/thinksmart-ubuntu-image)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

[简体中文](README.md) · **English** · [Quick start](#quick-start) · [Installation](#installation) · [Setup guide](docs/USER_GUIDE_EN.md) · [FAQ](#faq)

</div>

<table>
  <tr>
    <td width="50%" align="center">
      <b>Unified Home</b><br/>
      <img src="docs/images/v103-home-light.png" alt="Unified Home" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>NAS Lossless Music</b><br/>
      <img src="docs/images/v105-nas-music.png" alt="NAS Lossless Music" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>Dynamic Capsule + Rich Cards</b><br/>
      <img src="docs/images/fusion-voice-capsule.png" alt="Dynamic Capsule + Rich Cards" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Landscape Dynamic Blackboard</b><br/>
      <img src="docs/images/tutor-landscape-blackboard.png" alt="Landscape Dynamic Blackboard" width="100%" />
    </td>
  </tr>
</table>

## Overview

A standalone **Ubuntu 24.04 + Wayland (Weston) + PipeWire** system that turns the unit into a voice desktop hub, a lossless NAS / QQ music station, an interactive AI blackboard tutor and a web admin console.

- **Standalone**: offline Chinese keyword spotting (`Sherpa-ONNX`), local ASR and 14 free EdgeTTS voices run directly on the Lenovo unit
- **Free to start**: add just one cloud LLM API key (for example Zhipu's free `glm-4-flash`, DeepSeek or Qwen) to unlock every core feature
- **Mac optional**: the Apple Silicon Mac companion is only for local voice cloning and local vision inference

**Hardware**: Lenovo ThinkSmart View `CD-18781Y` (APQ8053 · 2GB RAM · 8GB eMMC · 8" 1280×800 IPS touch display · TAS5782M Hi-Fi amp · dual DMIC · front camera · accelerometer)

## Quick start

Pick the path that matches your device:

- **Brand-new / factory firmware** (20–25 min): [flash Ubuntu 24.04 via EDL](#stage-1-flash-the-ubuntu-2404-base-image), then run the [one-shot installer](#stage-2-one-shot-install)
- **Already running `thinksmart-ubuntu-image`** (2–3 min): go straight to the [one-shot install](#stage-2-one-shot-install): `git clone`, then run `install.sh --apply`
- **Already running ThinkSmart View** (1–2 min): tap **Settings → System → Check Update → Update Now**; release notes are on [Releases](https://github.com/fubin0478/thinksmart-view/releases)

## Features

> Features of the current stable release, **v1.1.1**.

### 🎙️ Voice assistant & custom wake words

- **Offline wake words**: three official presets `你好小智`, `小爱同学` and `你好豆包` (an undeletable fallback), plus your own 4–5 character Chinese wake words; up to 2 active at once, hot-reloaded without a restart
- **18-second trial wake test**: say it once and check the sensitivity live, without triggering an LLM turn or stopping a ringing alarm
- **Zero-LLM local direct-TTS fast responder (`fast_time`)**: concise local-state queries (time, date, weekday, lunar calendar, volume, brightness, ALS lux, home weather, timers, alarms, messages, playing music, LAN IP, CPU temp/RAM/disk) route straight to TTS in milliseconds with zero LLM tokens and without polluting `chat.db`, while complex or out-of-town prompts pass through to the LLM
- **Top dynamic capsule + 11 rich cards**: interactive cards float over any screen

<details>
<summary>Technical details</summary>

- 6,764-character GB2312 toned-pinyin table mapped to `kws-zh`, with blue polyphone tone chips
- Anti-false-wake filters
- Strict per-trial input isolation for the trial test
- Soft music ducking (`listen_duck`), 11 built-in `self.*` MCP tools, 64 kbps Opus, streaming TTS and native WebRTC AEC

</details>

### 📶 Touch network center, settings & plugin center

- **Settings → Network** (redesigned in v1.0.5): one status card shows the connected Wi-Fi, IP, gateway, DNS and proxy, with a nearby / hidden Wi-Fi picker below
- **Custom DNS & system proxy**: DHCP or manual DNS with live connectivity probing; proxy Off / Manual HTTP·SOCKS5 / PAC, with safe rollback through the privileged `thinksmart-net-ctl`
- **Three-style clock screensavers & true Pure-Black physical screen-off**: choose **Classic** or **Retro Flip** dials (4 landscape/portrait layouts showing lunar date, weather and upcoming alarms/timers along the bottom bar) or the **`Pure Black`** physical off style in **Settings → Display** — selecting Pure Black cuts the WLED hardware backlight directly (`brightness=0`) for zero light bleed; clearly separates the main screensaver toggle (`屏保总开关`) from the style picker, adds a global anti-mis-touch wake shield, focus/QR/tutor hold coordination, and single-tap protection (`tapguard.js`)
- **10 settings sections + 16-toggle plugin center** with a live per-service RAM readout

<details>
<summary>Technical details</summary>

- Sections: Display / Sound / Network / XiaoZhi / Chat / Weather / Music / Study / Plugins / System
- Also in settings: Pinyin city search, AirPlay mirroring and a Bluetooth speaker switch
- DNS presets: AliDNS / DNSPod / 114DNS / Cloudflare; proxy presets: local Clash (`127.0.0.1:7890`) and gateway
- Proxy changes sync automatically to WebKit, APT, OTA and the hub
- Locked horizontal scroll on the network page
- Absent optional units (such as `mihomo.service`) show an explicit `Not Installed` badge
- Unified typography: integer-px font sizes of at least 15px

</details>

### 🎵 Lossless NAS / fnOS Music / SMB libraries, local tracks & QQ Music

- **Three independent private music sources** (**OpenSubsonic / Navidrome**, **fnOS Music / 飞牛音乐**, and **SMB / Samba shares**):
  - Each source has its own toggle and custom library name inside a unified collapsible **Settings → Music** card, and switches seamlessly inside the **Local Library** tab
  - **fnOS Music**: native login, playlists, albums, favorites, lyrics and automatic session re-login
  - **SMB Shares**: works with Synology, fnOS and PC shared folders with guest/account SMB signing detection, background incremental scanning and local disk cache
- **Enhanced local & USB playback**: smart `Artist - Title` parsing, subfolder album grouping, folder & embedded cover art, local `.lrc` lyrics and dedicated `source=local` search/mixed results
- **QQ Music + 76 HD radio / audiobook streams + dual-layer sleep soundscapes**

<details>
<summary>Technical details</summary>

- HTTP 206 seeking, random discovery, album/folder sorting, two-way favorites sync and lyric cleanup
- Local/USB refreshes skip unnecessary LAN scans and preserve NAS caches; clear inline errors with one-tap Reconnect

</details>

### 📐 AI blackboard tutor & 5-in-1 desktop toolbox

- **AI blackboard tutor** (portrait 800×1280 recommended): dynamic vector blackboard, Socratic 4-step hints and an Ebbinghaus mistake book
- **Phone QR upload & USB document camera**: silent co-write and dictation with a doc-cam
- **Redesigned World Clock & 5-in-1 desktop toolbox**:
  - **World Clock**: adaptive typography cards for 1–9+ cities in landscape and portrait with per-city live weather, high/low temps, day/night progress bars, sunrise/sunset, daylight duration, DST, contact-window hints, a two-layer smooth **Day/Night World Map**, a ±12 h snapping quarter-hour time scrubber synced to hourly forecasts, and 76-city instant search
  - Plus scientific calculator, English dictionary, dual-child big-font timetable and 31-currency live FX converter, alongside spoken medication schedules

<details>
<summary>Technical details</summary>

- Phone QR upload prefers real physical LAN IPs, across subnets
- Configurable LLM / vision timeouts; image mode defaults to 60 s first token / 110 s first content / 240 s total, with auto-linkage for slow local prefill
- English dictionary: 48-IPA audio board and 132 irregular verbs

</details>

### 📹 AEC3 video intercom & Nezha monitor

- **Full-duplex video intercom** (`:18091`): 15 fps front-camera calls with WebRTC AEC3 echo cancellation, zero idle CPU usage and a `CAP_SETUID` fix
- **Nezha v1 auto-discovery dashboard**: point Admin at your Nezha v1 dashboard URL to list all public nodes, 3-carrier minute latencies and `public_note` billing / renewal alerts

### 🔄 One-click OTA updates & unified admin

- **GitHub Stable Release OTA**: upgrade from **Settings → System** or Admin; optional 03:30 idle auto-update; preflight AST / bash validation and automatic rollback when the health check fails
- **Your data stays**: code-protected paths preserve the `admin` password, Wi-Fi, API keys, wake words, `chat.db`, alarms, sessions and `.venv`
- **Unified web admin** (`:18091/admin/`): default `admin` / `admin` (change on first login); unified mandatory login across all entrypoints, WAN access off by default (HTTP 403), socket-activated idle auto-sleep, 20 live diagnostics, and sanitized / full backup & restore

## Screenshots

<table>
  <tr>
    <td width="50%" align="center">
      <b>Redesigned World Clock · Live Weather & Day/Night</b><br/>
      <img src="docs/images/v110-worldclock-clocks.png" alt="Redesigned World Clock with Live Weather" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>World Clock · Day/Night Map & Time Scrubber</b><br/>
      <img src="docs/images/v110-worldclock-map.png" alt="World Clock Day/Night Map" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>fnOS Music · SMB · OpenSubsonic Library</b><br/>
      <img src="docs/images/v110-music-sources.png" alt="fnOS Music and SMB Library" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Settings → Music · Unified 3-Source Card</b><br/>
      <img src="docs/images/v110-settings-music.png" alt="Settings Unified Music Sources Card" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>Settings → Display · Pure-Black Physical Off</b><br/>
      <img src="docs/images/v110-settings-display.png" alt="Pure-Black Physical Screensaver Settings" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>System · GitHub One-Click OTA</b><br/>
      <img src="docs/images/v105-ota-system.png" alt="OTA System Update" width="100%" />
    </td>
  </tr>
</table>

<details>
<summary>More screens: clock screensavers · wake words & network · toolbox · portrait views · web admin · Nezha monitor</summary>

<table>
  <tr>
    <td width="50%" align="center">
      <b>Custom Wake Words · Trial Test</b><br/>
      <img src="docs/images/v103-custom-wakeword.png" alt="Custom Wake Words and Trial Test" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Settings → Network · Wi-Fi / DNS / Proxy</b><br/>
      <img src="docs/images/v105-wifi-network.png" alt="Settings Network Wi-Fi DNS Proxy" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>Plugin Center Toggles & RAM</b><br/>
      <img src="docs/images/v103-plugins-center.png" alt="Plugin Center Toggles" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Pure-Black Flip Clock Screensaver</b><br/>
      <img src="docs/images/v108-screensaver-flip.png" alt="Pure-Black Flip Clock Screensaver" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" align="center">
      <b>Pure-Black Classic Clock Screensaver</b><br/>
      <img src="docs/images/v108-screensaver-classic.png" alt="Pure-Black Classic Clock Screensaver" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Nezha Server Monitor</b><br/>
      <img src="docs/images/server-monitor.jpg" alt="Server Monitor" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33.33%" align="center">
      <b>English Dict & 48-IPA Board</b><br/>
      <img src="docs/images/toolbox-dict.png" alt="English Dictionary" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>Scientific Calculator</b><br/>
      <img src="docs/images/toolbox-calc.png" alt="Scientific Calculator" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>Doc-Cam Co-Write</b><br/>
      <img src="docs/images/tutor-doccam-cowrite.png" alt="USB Doc-Cam Co-Write" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" align="center">
      <b>Portrait Blackboard</b><br/>
      <img src="docs/images/tutor-portrait-blackboard.png" alt="Portrait AI Blackboard" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>Portrait Home</b><br/>
      <img src="docs/images/fusion-home-portrait.png" alt="Portrait Home" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" align="center">
      <b>Admin Unified LLM Hub</b><br/>
      <img src="docs/images/admin-settings-llm.png" alt="Admin LLM Settings" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>3-Tier AI Tutor Models</b><br/>
      <img src="docs/images/admin-settings-tutor.png" alt="Admin AI Tutor Settings" width="100%" />
    </td>
  </tr>
</table>

</details>

## Installation

> [!IMPORTANT]
> **Supports ONLY the Lenovo ThinkSmart View `CD-18781Y`** (Qualcomm APQ8053, 2GB RAM, 8GB eMMC). The ThinkSmart View Plus is **not** supported. There is no power button: the unit boots as soon as it gets power.

A brand-new unit takes two stages: flash the Ubuntu base image, then run the one-shot installer. Stage 3 covers the checks and first-time setup.

### Stage 1: Flash the Ubuntu 24.04 base image

About 15 minutes.

> [!TIP]
> If your unit is **already running** [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) with Wi-Fi and SSH working, skip straight to [Stage 2](#stage-2-one-shot-install).

1. **Prepare your computer and files**
   - Install [`bkerler/edl`](https://github.com/bkerler/edl) on Windows / macOS / Linux. On Windows, install **WinUSB** via [Zadig](https://zadig.akeo.ie/) for `QUSB__BULK (05C6:9008)`
   - Download:
     - [`lk2nd.img`](https://github.com/rickx/ubuntu-thinksmart/raw/main/prebuilt/lk2nd.img) from `rickx/ubuntu-thinksmart` (prebuilt)
     - [`bootstrap-pmos-ssh-generic-qcom-msm8953.img`](https://github.com/rickx/ubuntu-thinksmart/releases/tag/bootstrap-2026-05-22) from `rickx/ubuntu-thinksmart` (bootstrap-2026-05-22)
     - `thinksmart-ubuntu-20261101.img.xz` from [`justhalfbit/thinksmart-ubuntu-image` Releases](https://github.com/justhalfbit/thinksmart-ubuntu-image/releases), decompressed to a ~3.46 GB `.img`
   - Check the SHA256 of the first two files:
     ```text
     c81b036c75028c3d5aa915c72c89e075bc044360fe964c2ec0afb1d4a6f5209b  lk2nd.img
     7d79db19b0911647bf6ab0a9a2924ef5cf83b4674798a54acdcbd41cdf07921b  bootstrap-pmos-ssh-generic-qcom-msm8953.img
     ```

<details>
<summary>Steps 2–4: EDL backup, GPT rewrite and flashing (expand for the full commands)</summary>

2. **Enter EDL (9008) and back up your unique factory eMMC**: unplug power for 30 s, connect USB-C to the computer, then hold `Volume +` and `Volume −` while plugging in power for 3–5 s until the screen stays black:
   ```bash
   edl printgpt 2>&1 | tee gpt-before.txt     # Confirm APQ8053 & total_blocks:15269888
   edl rf stock-full-emmc-unit1.bin           # Full ~7.8 GB factory eMMC backup
   ```
3. **Flash `lk2nd` + bootstrap and rewrite the GPT** (re-enter EDL if needed; log in as `root` on the device screen):
   ```bash
   edl w boot lk2nd.img
   edl w system bootstrap-pmos-ssh-generic-qcom-msm8953.img
   edl reset
   # On the device screen console (login as root):
   sudo /usr/local/sbin/apply-ubuntu-gpt.sh
   ```
4. **Flash Ubuntu 24.04**: unplug for 30 s, re-enter EDL and flash; then connect Wi-Fi on the welcome screen and change the default `ubuntu` and `root` SSH passwords:
   ```bash
   edl w system thinksmart-ubuntu-20261101.img
   edl reset
   ```

</details>

### Stage 2: One-shot install

About 2–3 minutes.

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # Read-only structure & AST syntax check
sudo bash device/install.sh --apply     # Full idempotent install (camera DTB, UxPlay 1.74, AAC, all services)
sudo reboot                             # Reboot once to activate hardware & prewarmed services
```

<details>
<summary>Option B: offline bare-metal bundle & one-step backup restore</summary>

1. **Prepare the bundle and a backup**
   - Build a standalone bundle:
     ```bash
     python tools/build_baremetal_package.py --out-dir ./dist
     ```
   - Optionally export a backup from an existing unit via Admin → System Backup / Restore, or:
     ```bash
     sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-backup.tar.gz
     ```
2. **Install on the new unit**:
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

### Stage 3: Verify and first-time setup

About 3 minutes.

1. **Run the read-only health check** and confirm `0 errors, 0 warnings`:
   ```bash
   /usr/local/bin/diagnose-wake.sh
   ```
2. **Open the web admin** at `http://<device-lan-ip>:18091/admin/`
   - Find the device IP under **Settings → System**, or tap **Settings → XiaoZhi → 接口密钥、人设与联网搜索** to show the QR link
   - Change the default **`admin` / `admin`** password
   - Add **one LLM API key** under **Large Models** (see the **[📘 Setup & LLM Guide](docs/USER_GUIDE_EN.md)**)

> [!WARNING]
> **USB power & multiple units**
> - Stand the unit upright in portrait (800×1280) for the AI tutor
> - Always connect USB document cameras or USB flash drives through an **externally powered 5V / PD USB hub** (`thinksmart-usb-host` + `thinksmart-usb-watchdog` handle recovery automatically)
> - Disable or differentiate the intercom tunnel port if running multiple units online

## Architecture & development

<details>
<summary>Repository layout (545 tracked device files)</summary>

- [`device/`](device/): 545 tracked device files across [`xiaozhi-client/`](device/xiaozhi-client/), [`xiaozhi-hub/`](device/xiaozhi-hub/), [`home/`](device/home/), [`qqmusic/`](device/qqmusic/), [`monitor/`](device/monitor/), [`intercom/`](device/intercom/), [`study/`](device/study/), [`tutor/`](device/tutor/), [`admin/`](device/admin/), [`kiosk/`](device/kiosk/), [`system/`](device/system/) (`thinksmart-net-ctl`, `thinksmart-plugin-ctl`, `thinksmart_fnmusic.py`, `thinksmart_smb_music.py`, `thinksmart_smb_vendor.zip`, `thinksmart_wakeword*`, `thinksmart_ota*`, `thinksmart-ota-ctl`), [`prebuilt/arm64/`](device/prebuilt/arm64/), [`configs/`](device/configs/) (including the NetworkManager proxy dispatcher `90-thinksmart-wifi-proxy`), [`tests/`](device/tests/) and [`install.sh`](device/install.sh)
- [`tools/`](tools/): `sync_device.py` (545-file SHA256 diff, atomic backup & live sync) and `build_baremetal_package.py`
- [`mac-companion/`](mac-companion/): optional Apple Silicon MLX voice cloning (Qwen3-ASR + Qwen3-TTS) & Qwen3.5-9B E2EE study-vision companion
- [`docs/`](docs/): bilingual guides ([`USER_GUIDE.md`](docs/USER_GUIDE.md) / [`USER_GUIDE_EN.md`](docs/USER_GUIDE_EN.md))

</details>

### Common commands

```bash
python tools/sync_device.py --host root@<device-ip> --diff
python tools/sync_device.py --host root@<device-ip> --apply --verify
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-full.tar.gz
```

## FAQ

<details>
<summary>Does Nezha Monitor automatically display whatever servers my Nezha dashboard monitors?</summary>

Yes. Enter your Nezha v1 URL in Admin and the screen auto-discovers all publicly visible nodes, plus 3-carrier latencies and `public_note` billing cycles. Hide a node from guests in Nezha to exclude it.

</details>

<details>
<summary>Can it run completely standalone without an Apple Silicon Mac?</summary>

Yes, 100%. Offline Chinese KWS (`Sherpa-ONNX`), local ASR and 14 free EdgeTTS voices run directly on the Lenovo unit. Only one cloud LLM key is required, and the free `glm-4-flash` works at $0.

</details>

<details>
<summary>Will OTA updates overwrite my API keys, Wi-Fi, wake words or chat history?</summary>

No. All user secrets, configs, `chat.db`, alarms and `.venv` live under code-protected paths that OTA never overwrites or deletes, and a failed health check rolls back automatically.

</details>

<details>
<summary>Why are custom wake words limited to 4–5 common Simplified Chinese characters?</summary>

To balance near-instant hit rates with minimal false wakes on a 2GB ARM64 device.

- 6,764 GB2312 toned characters are supported, with blue polyphone tone chips
- ASCII, single-character repeats and common spoken phrases are blocked
- ABAB pairs are allowed, with up to 2 active words

</details>

<details>
<summary>What if I enter a broken DNS or proxy setting on the touchscreen?</summary>

Tap **Test DNS / Test Connection / Test PAC** before saving. If applying the change through `thinksmart-net-ctl` breaks activation or fails the checks, it automatically restores the previous working snapshot, and LAN addresses always bypass the proxy.

</details>

<details>
<summary>Why does an external USB doc-cam or flash drive disconnect without an external hub?</summary>

The bottom Type-C OTG port has a limited power budget. Always connect high-draw USB cameras or drives through an **externally powered 5V / PD USB hub**.

</details>

## Security

- **Sanitized, zero-credential repo**: no real passwords, API keys, cookies, refresh tokens or EXIF metadata in Git; all secrets and `scrypt` admin hashes are generated locally under `0600` / `0700` permissions
- **Unified auth & LAN-first**: `/admin/`, `/tutor/`, `/study/` and intercom enforce unified admin login with zero default bypass tunnels, loopback-bound sub-services, strict unauthenticated allowlisting, live WebSocket session revocation, and HTTP `403` on WAN unless explicitly enabled

## Credits & license

- **Upstream credits**: [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) · [`rickx/ubuntu-thinksmart`](https://github.com/rickx/ubuntu-thinksmart) · `xiaozhi-esp32-server` · `Sherpa-ONNX` · `UxPlay`
- **License**: Copyright (c) 2026 fubin0478. Released under the [GNU General Public License v3.0 (GPL-3.0)](LICENSE); hardware binaries in [`device/prebuilt/arm64/`](device/prebuilt/arm64/) follow their respective upstream open-source licenses, see [`device/prebuilt/arm64/README.md`](device/prebuilt/arm64/README.md)

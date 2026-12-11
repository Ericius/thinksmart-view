# Post-Install Configuration & LLM Selection Guide (`v1.1.0`)

**[🇨🇳 简体中文](USER_GUIDE.md) | [🇺🇸 English](USER_GUIDE_EN.md)** · **[🏠 Back to English Overview](../README_EN.md)**

Once `sudo bash device/install.sh --apply && sudo reboot` completes, hardware drivers, the unified desktop home, **Top Dynamic Voice Capsule & 11 Rich Cards**, **10-Section Touch Settings (with Custom Wake Words & Plugin Center)**, **Unified Web Admin Console (`/admin/`)**, **AI Blackboard Tutor (`/tutor/`)**, **3-Source Lossless Music (OpenSubsonic / fnOS Music / SMB)**, the **5-in-1 Desktop Toolbox (with redesigned World Clock)**, 76 radio/audiobook streams, sleep soundscapes, statutory-holiday calendar, WebRTC AEC3 video intercom, Nezha v1 auto-discovery monitor, AirPlay, Bluetooth speaker mode, and GitHub one-click OTA updates are all resident and ready.

---

## 1. Required vs. Out-of-the-Box Features

| Category | Feature Module | What You Need | Required? | Cost Reference |
| --- | --- | --- | --- | --- |
| **Core Required** | **XiaoZhi Voice Assistant (`你好小智` + Custom 4–5 Char Chinese Wake Words), Screen Control & AI Tutor Fallback** | One cloud LLM API key (DeepSeek / Qwen / Zhipu GLM / Doubao / OpenAI-compatible) | **Yes (only required item)** | Zhipu `glm-4-flash` is **free**; typical home use is ~$0.2–$1/month |
| **Recommended for Tutor** | **AI Blackboard Tutor (Phone Photo / Doc-Cam Silent Co-Write / Dictation)** | 3-tier Vision (VL) + Reasoning LLM keys (**inherits XiaoZhi's LLM if left blank**) + **externally powered 5V/PD USB Hub** for USB Doc-Cam/drives | Strongly recommended for photo homework | `qwen-vl-plus` / free `glm-4v-flash` / `gpt-4o` |
| **Recommended** | **Live Weather, 24h Curve, AQI & Sunrise/Sunset Auto-Theme** | **QWeather** `API Host` + `API Key` ([dev.qweather.com](https://dev.qweather.com/)) | Recommended | Free personal developer tier |
| **Optional** | **Private Lossless Library (OpenSubsonic / fnOS Music / SMB Shares)** | OpenSubsonic/Navidrome, fnOS Music, or SMB share URL & credentials (SMB also supports guest shares; configured under **Settings → Music** unified card or Web Admin) | Optional (bit-perfect FLAC/WAV, folder/embedded covers, `.lrc` lyrics) | $0 (self-hosted NAS / shares) |
| **Optional** | **QQ Music SQ FLAC & Playlists** | Scan QR code on the Music screen with mobile QQ / WeChat (auto-renews session) | Optional (76 radio streams & NAS work without login) | Free / VIP for SQ FLAC |
| **Optional** | **Nezha Server Probe Dashboard** | Enter your **Nezha v1 dashboard domain** in Web Admin | Optional (can be toggled off in Plugin Center to save ~37 MB RAM) | $0 (auto-discovers all public nodes + 3-carrier latency + `public_note` billing) |
| **Zero-Config** | **10-Section Settings (Wi-Fi / AirPlay / Pinyin City Search / Custom Wake Words / Plugin Center / OTA Updates), Admin Console (`admin/admin`), Full Backup/Restore, 4-in-1 Toolbox (incl. Timetable & 48-IPA Board), Med Reminders, 76 Radio Streams, Noise Mixer, Offline Sherpa-ONNX ASR & 14 EdgeTTS Voices** | **No external accounts or keys required** | Ready out of the box | **$0** |

---

## 2. On-Screen 10-Section Settings · Custom Wake Words · Plugin Center & OTA

1. **On-Screen 10-Section Settings** (tap **Settings** on the bottom Dock or say *"你好小智，打开设置"*):
   - **Display & Sound**: Responsive touch sliders for brightness (with ALS auto-dimming) and volume, light/dark theme & orientation controls, **3-style clock screensavers & Pure-Black physical screen-off** (**Classic** / **Flip** / **Pure Black** — Pure Black cuts hardware WLED backlight `brightness=0` directly; dedicated main screensaver switch, live **Preview**, 1–10 min idle entry, night lights-out direct blanking), plus instant toggles for **AirPlay Mirroring** and **Bluetooth Speaker** mode.
   - **Network**: View live Wi-Fi, IP, gateway, DNS, and proxy status on one card, scan and join nearby/hidden Wi-Fi networks, customize **DNS** (with AliDNS/DNSPod/114DNS/Cloudflare presets & probe), or configure **system proxy** (HTTP/SOCKS5/PAC with WebKit sync and safe rollback).
   - **XiaoZhi & Chat**:
     - **Official Presets**: `你好小智`, `小爱同学`, `你好豆包` (undeletable fallback).
     - **Custom Chinese Wake Words**: Enter **4–5 common Simplified Chinese characters** (`6,764`-char toned-pinyin table, blocks spaces/ASCII/repeated homophones/daily spoken phrases, allows ABAB pairs), tap blue polyphone chips to switch tones, keep up to `2` active words at once (up to `5` saved) with zero-restart hot-reload, and test live with the **18s Trial Wake Test** (chimes without triggering an LLM turn or stopping alarms).
     - Tune sensitivity, hub re-verify, follow-up window, active LLM, and 14 key-free EdgeTTS voices; concise deterministic queries (time, lunar date, volume, brightness, weather, timers, alarms, music, IP, CPU/RAM/disk) use the **zero-LLM direct-TTS fast responder (`fast_time`)**.
   - **Weather / Music / Study**: Search any Chinese city/county by **Pinyin (e.g., `beijing`, `suzhou`) or Chinese name** for home weather and up to 8 favorite cities (with the redesigned **World Clock** featuring live weather, day/night map, and ±12 h time scrubber in the **5-in-1 Toolbox**); configure **OpenSubsonic / fnOS Music / SMB** independently in the collapsible **Settings → Music** card; local & USB tracks parse `Artist - Title`, folder/embedded covers, and `.lrc` lyrics automatically.
   - **Plugin Center**: Toggle `16` background services (AI Tutor / Nezha / Study Monitor / AirPlay / Mihomo Proxy) and Toolbox tools (incl. World Clock) with real-time per-service RAM readout.
   - **System**: Inspect current version (e.g., `1.1.0`), CPU temperature, RAM, and storage; run **one-click GitHub Stable Release OTA checks & updates**, toggle `03:30` idle auto-update, or trigger automatic/manual rollback without touching user configs.
2. **Unified Web Admin Console (`http://<device-lan-ip>:18091/admin/`)**:
   - **Default Login**: **`admin` / `admin`** (change on first login; unified mandatory authentication across `/admin/`, `/tutor/`, `/study/`, and intercom with zero default bypass tunnels and live WebSocket session revocation; WAN access defaults to **`外网:关` / `WAN: OFF`** returning HTTP `403` until manually toggled).
   - **One-Click System Backup & Migration**: Export a **Sanitized Backup** (secrets stripped) or **Full Migration Backup** (including hot-backed `chat.db`, QQ/NAS sessions, wake words, alarms, cities, and keys) and restore onto any unit with SHA256 verification.

---

## 3. AI Blackboard Tutor, AEC3 Intercom & LLM Pairing Tips

- **Real LAN IP Phone QR Upload**: Phone upload QR codes (`http://<real-lan-ip>:18091/tutor/`) automatically prioritize physical LAN interfaces across subnets while filtering TUN proxies and stale addresses.
- **Full-Duplex AEC3 Video Intercom**: Restored `CAP_SETUID` call-start capability and WebRTC AEC3 echo cancellation with zero idle CPU usage.
- **Hardware Setup**: Stand the device upright in **Portrait (`800×1280`)** orientation and always connect USB Document Cameras or USB flash drives through an **externally powered 5V/PD USB Hub**.
- **Voice Chat LLM (`< 0.6s` TTFT)**: Use fast tool-capable models (`deepseek-chat`, `qwen-flash`, `glm-4-flash`, `gpt-4o-mini`)—avoid setting slow reasoning models as the daily voice assistant.
- **AI Tutor 3-Tier Models & Configurable Timeouts**: Pair a Vision-Language model (`qwen-vl-max` / `qwen-vl-plus` / `gpt-4o`) as **Primary Fast**, a reasoning model (`deepseek-reasoner` / `qwen3-max`) as **Deep Reasoning**, and an independent provider as **Backup**. For slower local vision or thinking models, adjust streaming/vision timeouts under Web Admin **AI Tutor → Advanced Timeout Settings** or in `/var/lib/thinksmart-tutor/prefs.json` (`llm_timeouts`; image requests default to `110s` first-content / `240s` total).
- **Optional Apple Silicon Companion (`mac-companion/`)**: Run `bash mac-companion/install-mac.sh` on an M-series Mac for local `Qwen3-ASR` + `Qwen3-TTS` streaming voice cloning and `Qwen3.5-9B` E2EE study-vision inference.

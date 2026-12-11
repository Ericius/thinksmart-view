# Architecture and development

[Back to the overview](../README_EN.md) · [简体中文](ARCHITECTURE.md) · **English** · [Full installation guide](INSTALL_EN.md) · [Setup guide](USER_GUIDE_EN.md)

The system runs on **Ubuntu 24.04 (ARM64)** with Weston (Wayland) for the display and PipeWire for sound. Every feature is its own service and can be switched off separately.

## Overview

```mermaid
flowchart LR
    phone["Phone or<br/>computer"]

    subgraph device["ThinkSmart View"]
        kiosk["Full-screen UI<br/>Weston + WebKit"]
        client["Voice client<br/>:8090"]
        hub["Conversation hub<br/>:16688 / :16689"]
        home["Home and toolbox<br/>:8095"]
        music["Music<br/>:8091"]
        monitor["Server dashboard<br/>:8092"]
        tutor["AI tutor<br/>:8096"]
        study["Study companion<br/>:8094"]
        admin["Web admin<br/>:8097"]
        gate["Sign-in gate<br/>and video calls<br/>:18091"]
    end

    cloud["LLM<br/>EdgeTTS speech<br/>QWeather"]
    mac["Mac companion<br/>Voice, images<br/>(optional)"]

    kiosk --> client
    kiosk --> home
    kiosk --> music
    kiosk --> monitor
    kiosk --> tutor
    client <--> hub
    phone --> gate
    gate --> admin
    gate --> tutor
    gate --> study
    device --> cloud
    device -.-> mac
```

## Repository layout

There are 545 managed files on the device, each checked by SHA256 during an update.

- [`device/xiaozhi-client/`](../device/xiaozhi-client/): voice client with wake words, recording, echo cancellation, the settings page and the screensaver
  - Runs from `/opt/thinksmart/client/1.0.0-self`, port `:8090`
- [`device/xiaozhi-hub/`](../device/xiaozhi-hub/): conversation hub with speech recognition, the LLM, speech output and tools
  - Runs from `/home/ubuntu/xiaozhi-hub-server`, ports `:16688` and `:16689`
- [`device/home/`](../device/home/): home screen, toolbox, alarms, messages, countdowns and medication reminders
  - Runs from `/usr/local/bin/thinksmart-home.py`, port `:8095`
- [`device/qqmusic/`](../device/qqmusic/): music, radio, audiobooks and ambient sounds
  - Runs from `/usr/local/bin/thinksmart-qqmusic.py`, port `:8091`
- [`device/monitor/`](../device/monitor/): server dashboard, and the voice cards that float above every page
  - Runs from `/usr/local/bin/thinksmart-monitor.py`, port `:8092`
- [`device/tutor/`](../device/tutor/): AI tutor, document camera, dictation and mistake book. Exits after 20 idle minutes to free memory
  - Runs from `/usr/local/bin/thinksmart-tutor.py`, port `:8096`
- [`device/admin/`](../device/admin/): web admin. Exits after 10 idle minutes to free memory
  - Runs from `/usr/local/bin/thinksmart-admin.py`, port `:8097`
- [`device/intercom/`](../device/intercom/): video calls, and the single entry point for phones and computers
  - Runs from `/usr/local/bin/thinksmart-intercom.py`, port `:18091`
- [`device/study/`](../device/study/): posture and focus companion, and the statistics page for parents
  - Runs from `/usr/local/bin/thinksmart-study.py`, port `:8094`
- [`device/kiosk/`](../device/kiosk/), [`device/system/`](../device/system/): full-screen interface, on-screen keyboard, screen-off, dimming, AirPlay, network, plugins, updates and backup tools
  - Run from `/usr/local/bin/` and `/usr/local/sbin/`
- [`device/prebuilt/arm64/`](../device/prebuilt/arm64/), [`device/configs/`](../device/configs/): camera driver, AirPlay rotation library, Bluetooth AAC plugin, system services and audio settings
- [`device/tests/`](../device/tests/): tests
- [`tools/`](../tools/): sync and packaging tools for your computer
- [`mac-companion/`](../mac-companion/): optional Mac companion for local voice cloning and local image understanding

## Technical details

### Voice

- Wake words use the Sherpa-ONNX `kws-zh` model, and speech recognition also runs on the device. A toned-pinyin table of 6,764 common Simplified Chinese characters lets custom wake words work at once, with no training
- Single characters, repeated sounds and everyday phrases are refused, to avoid false wake-ups. The trial test lasts 18 seconds and is fully separate from normal conversations
- Echo cancellation uses native WebRTC AEC; audio travels as 64 kbps Opus, and speech is played while it is being generated
- 11 `self.*` tools control the screen, music, alarms and more
- Short questions about the time, lunar date, weather, alarms, volume or device status are answered locally, without the LLM and without an entry in the chat history. Longer questions and other cities go to the LLM
- If you wake it while music is playing, the volume goes down gently first

### Display and screensaver

- The pure black style sets the backlight driver (WLED) to 0; it does not just show a black picture
- When a tap closes the screensaver, an invisible layer catches the touch, and `tapguard.js` drops the extra click that the browser sends
- The screensaver stays away during focus sessions, QR code screens and tutoring
- Text is at least 15 px everywhere, with clear contrast in light and dark mode

### Network

- DNS and proxy changes go through `thinksmart-net-ctl`. It checks the connection afterwards and restores the old settings if the network fails
- DNS presets: AliDNS, DNSPod, 114DNS and Cloudflare. The proxy supports HTTP, SOCKS5 and PAC, and is shared with the browser, APT, online updates and the conversation hub
- Addresses on the local network are always reached directly

### Music

- Every source supports seeking (HTTP 206), shuffle, sorting by album or folder, favorites and lyric clean-up
- fnOS Music signs in through its native API and signs in again when the session expires; SMB detects guest access and accounts that need signing
- SMB folders are scanned in the background and indexed on the device, so thousands of songs open quickly

### AI tutor

- The QR code uses the real address on your home network and skips virtual interfaces created by a proxy
- For photos, the default limits are 60 seconds to the first byte, 110 seconds to the first text and 240 seconds in total. Change them in the web admin or under `llm_timeouts` in `prefs.json`

### Video calls and server dashboard

- The front camera (S5KC505A) runs at 15 frames per second with WebRTC AEC3 echo cancellation, and uses no processor time when nobody is calling
- Traffic periods and expiry dates come from the `public_note` of each server in Nezha

### Updates, web admin and security

- Online updates follow stable GitHub releases only. Automatic updates run at 03:30 and are skipped during playback, calls and focus sessions
- Files are checked before an update and tested after it; if a test fails, the previous files come back. User data is on a protected list and is never touched
- All services listen on the device only. Phones and computers go through `:18091` and have to sign in; changing the password, signing out or turning off remote access closes open connections at once
- Keys and passwords stay on the device with `0600` / `0700` permissions, and the admin password is stored with `scrypt`
- To protect the storage chip, Python writes no bytecode files, and logs and caches are limited in size

## Common commands

Sync code from your computer to the device:

```bash
# Compare the repository with the device, change nothing
python tools/sync_device.py --host root@<device-ip> --diff

# Back up, sync the changed files, then check
python tools/sync_device.py --host root@<device-ip> --apply --verify
```

Export a backup on the device:

```bash
# Sanitized backup (no keys or logins, safe to share)
sudo /usr/local/sbin/thinksmart-backup export --mode sanitized --out /tmp/ts-sanitized.tar.gz

# Full backup (all keys and chat history, keep it private)
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-full.tar.gz
```

Build the offline installer:

```bash
python tools/build_baremetal_package.py --out-dir ./dist
```

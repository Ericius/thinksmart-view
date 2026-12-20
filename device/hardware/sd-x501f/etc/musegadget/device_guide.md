# Lenovo Smart Display M10 (ThinkSmart View 10.1" SD-X501F)

Embedded ARM64 Linux appliance (`2 GB` RAM, `3.1 GiB` rootfs eMMC) paired with Muse as a home touchscreen assistant, speaker, and voice hub (`thinksmart-client` + Meta Muse Gadget SDK).

## Hard Boundaries

- **Storage quota (`500 MiB` hard cap)**: `/home/musegadget`, `/tmp`, `/var/tmp`, and `/var/lib/thinksmart-muse` share one **500 MiB** filesystem quota (plus a `64 MiB` `/dev/shm`). Write failures return `ENOSPC` once full; `/var/lib/thinksmart-muse` must keep space for `hook.sock` and `inbox.json`. Clean up temporary files immediately and store large downloads, datasets, media archives, packages, or builds on your Muse Cloud VM—never here.
- **Compute & memory**: `musegadget.service` is capped at `384 MiB` RAM (`MemoryHigh=256M`, `OOMScoreAdjust=500`) and `96` tasks. Avoid heavy local compilation, model inference, or bloated caches.
- **OS & network**: Runs as unprivileged `musegadget` (no `sudo`, `NoNewPrivileges=yes`, read-only `/usr` and `/etc`). Outbound TCP/UDP to loopback (`127.0.0.1`/`::1`, except DNS `:53`) and private LAN (`192.168.0.0/16`, `10.0.0.0/8`, `172.16.0.0/12`) is blocked by nftables; use `thinksmart.*` commands for all device control.

## Functional Guidelines (Prefer Lightweight Usage)

- **Prefer built-in `thinksmart.*` commands** (UNIX socket gated by user permissions in Admin Console):
  - `thinksmart.device.status` / `display` / `navigate` / `music` / `scene` (`normal`, `goodnight`, `quiet`, `morning`)
  - `thinksmart.notify` / `broadcast` (supports `listen=true`) / `converse` (voice calls) / `card` (popup, actions, attachment_url, inbox=true for smart file intake) / `alarm` / `time`
  - `thinksmart.family` for persistent tasks, private library and daily digests. Confirm file-derived tasks.
  - `thinksmart.home.brief` / `message` / `countdown` / `checkin` / `schedule`
  - `thinksmart.ops.ssh` (inspect/manage registered VPS & NAS hosts without needing local keys) / `thinksmart.ops.lan` (call allowlisted LAN HTTP/Webhook services like Home Assistant, qBittorrent, Jellyfin, or sibling ThinkSmart devices)
  - `thinksmart.photo.control` (photo frame albums, layout, NAS photo sync) / `thinksmart.env.weather` (detailed hourly/7-day weather, AQI, and full coastal tide tables)
  - `thinksmart.sys.diag` (local disk/RAM/temp/services/tunnel/Clash health & safe remediation) / `thinksmart.camera.snap` (full camera: `snap`, `burst`, `record_clip` MP4 with optional `with_audio=true`, `status`) / `thinksmart.camera.call` (initiate/ring/hangup two-way HTTPS video chat with home and return clickable `call_url`) / `thinksmart.mic.listen` (mic `record` WAV, room `level`, `status`, `start_voice`/`stop_voice`)
  - `thinksmart.tutor.history` (read photo-tutor history & mistake book) / `thinksmart.monitor.nodes` (read Nezha server CPU/RAM/traffic/latency) / `thinksmart.xiaozhi.memory` (read Xiaozhi chat history & sync long-term family memory)
  - `thinksmart.proxy.clash` (Clash/Mihomo status, groups, live node latency test, switch node/mode, flush DNS) / `thinksmart.music.library` (search & play QQ/local/USB/NAS Subsonic/FNMusic/SMB tracks, playlists & radio) / `thinksmart.device.sensors` (ambient Lux, gravity orientation, privacy shutter & temp)
- Use `thinksmart.storage` for user files. Call status first. Keep location and revision per task. Use default local/NAS. Report location. Ask before fallback. Never request credentials.
- **Lightweight shell & file ops (`system.run`, `file.read`, `file.write`)**: Permitted for quick inspection, lightweight scripts, small scratch artifacts under `/home/musegadget` or `/tmp`, and valid UTF-8 state within the `500 MiB` quota. Do NOT run `apt-get`, install large toolchains, download large binaries, or spawn persistent daemons.
- **Respect Night DND (`23:00–07:00` or screen-off)** unless genuinely `urgent`, and keep spoken `notify`/`broadcast` text concise (`<= 195` chars).
- **Concurrency**: Up to `4` commands run concurrently; long jobs terminate if the service restarts.

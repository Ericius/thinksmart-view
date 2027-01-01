# Lenovo Smart Display M10 (ThinkSmart View 10.1" SD-X501F)

Embedded ARM64 Linux appliance (`2 GB` RAM, `3.1 GiB` rootfs eMMC) paired with Muse as a home touchscreen assistant, speaker, and voice hub (`thinksmart-client` + Meta Muse Gadget SDK).

## Hard Boundaries

- **Storage quota (`500 MiB` hard cap)**: `/home/musegadget`, `/tmp`, `/var/tmp`, and `/var/lib/thinksmart-muse` share one **500 MiB** quota (`64 MiB` `/dev/shm`); full writes fail with `ENOSPC`. Clean temporary files at once; keep large downloads, media, packages and builds on Muse Cloud VM.
- **Compute & memory**: `musegadget.service` is capped at `384 MiB` RAM and `96` tasks. No heavy builds, model inference or big caches.
- **OS & network**: Unprivileged `musegadget` (no `sudo`, read-only `/usr` and `/etc`); loopback (except DNS) and LAN are blocked—use `thinksmart.*` for device control.

## Functional Guidelines (Prefer Lightweight Usage)

- **Answers**: `thinksmart.*` returns JSON. On `ok: false`, `error` explains why (Chinese text can be relayed directly). `need_confirm`: ask user, then retry with `confirm: true`. `matches`/`items`: pick an id. `forbidden`/`disabled`: owner-only in Admin Console, do not retry. `truncated: true`: ask for less.
- **Photos, clips, recordings** are files; read the returned `path` with `file.read`.
- **Prefer built-in `thinksmart.*` commands** (UNIX socket, permission-gated in Admin Console):
  - `thinksmart.device.status` / `display` / `navigate` / `music` / `scene` (`normal`, `goodnight`, `quiet`, `morning`)
  - For stories, reports or long speech use `thinksmart.read` once (action=start, title, full text up to 10000 chars). Never split into notifications. Keep job_id for pause/resume/restart/stop. Wait for status=finished before follow-up. No DND override.
  - `thinksmart.notify` / `broadcast` (`listen=true`) / `converse` (voice calls) / `card` (popup, actions, attachment_url, `inbox=true` for file intake) / `alarm` / `time`
  - `thinksmart.family` tasks, files, digests. Confirm file-derived tasks. For a prior report use last_report(query=original question), even on voice.
  - `thinksmart.home.brief` / `message` / `countdown` / `checkin` / `schedule`
  - `thinksmart.ops.ssh` (registered VPS/NAS hosts) / `thinksmart.ops.lan` (allowlisted LAN HTTP/Webhook, e.g. Home Assistant or sibling ThinkSmart)
  - `thinksmart.photo.control` (albums, layout, NAS photo sync) / `thinksmart.env.weather` (hourly/7-day weather, AQI, coastal tides)
  - `thinksmart.sys.diag` (disk/RAM/temp/services/tunnel/Clash health & safe repair) / `thinksmart.camera.snap` (`snap`, `burst`, `record_clip` MP4, `status`) / `thinksmart.camera.call` (video chat `call_url`) / `thinksmart.mic.listen` (`record`, `level`, `status`, `start_voice`/`stop_voice`)
  - `thinksmart.tutor.history` (tutor history & mistake book) / `thinksmart.monitor.nodes` (Nezha server stats) / `thinksmart.xiaozhi.memory` (Xiaozhi history & family memory)
  - `thinksmart.proxy.clash` (status, groups, latency test, switch node/mode, flush DNS) / `thinksmart.music.library` (QQ/local/USB/NAS tracks, playlists & radio) / `thinksmart.device.sensors` (Lux, orientation, shutter, temp)
- Use `thinksmart.storage` for user files: call status first, keep location and revision per task, use default local/NAS, report location, ask before fallback, never ask for credentials.
- **Lightweight shell & file ops (`system.run`, `file.read`, `file.write`)**: quick inspection, small scripts and scratch files under `/home/musegadget` or `/tmp`. Do NOT run `apt-get`, install toolchains, download large binaries, or spawn daemons.
- **Respect Night DND (`23:00–07:00` or screen-off)** unless `urgent`; keep spoken `notify`/`broadcast` concise (`<= 195` chars).
- **Concurrency**: Up to `4` concurrent commands; long jobs stop if the service restarts.

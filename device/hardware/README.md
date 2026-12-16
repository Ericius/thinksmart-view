# Hardware Overlays (`device/hardware/<model>/`)

ThinkSmart View (8" `CD-18781Y`) and Lenovo Smart Display M10 (10.1" `SD-X501F`) share the same upper-layer services, web UIs, and OTA release stream (`device/`). Only hardware-specific tuning, udev rules, display wait hooks, and DSP firmware live under `device/hardware/<model>/`.

## Supported Models

| Model ID | Device | Base Config Source | Overlay Directory |
| :--- | :--- | :--- | :--- |
| `cd-18781y` | Lenovo ThinkSmart View (8", TAS5782M) | `device/configs/` (default) | *(none required; inherits defaults)* |
| `sd-x501f` | Lenovo Smart Display M10 (10.1", JD9365 + TAS5805M) | `device/configs/` + overlay | `device/hardware/sd-x501f/` |

## Detection Priority (OTA, `sync_device.py`, `install.sh`)

1. Explicit override (`--hardware <model>` or `THINKSMART_HARDWARE_MODEL`).
2. Protected device identity file `/etc/thinksmart-hardware.json` (never overwritten by OTA):
   ```json
   {
     "model": "sd-x501f",
     "name": "Lenovo Smart Display M10 (10.1\")",
     "panel": "jd9365",
     "amp": "tas5805m"
   }
   ```
3. Automatic fallback probe for already-flashed `sd-x501f` devices without `/etc/thinksmart-hardware.json` (checks `/usr/local/sbin/tas5805m-apply-profile`, `/etc/udev/rules.d/99-sdx501f-goodix-touch.rules`, `/usr/lib/firmware/tas5805m_dsp_lenovo_sdx501f.bin`, or loaded kernel modules `snd_soc_tas5805m_sdx501f` / `panel_lenovo_blueberry_jd9365`).
4. Fallback default: `cd-18781y`.

## Overlay Directory Mapping

Files placed under `device/hardware/<model>/` automatically override matching destination paths from `device/configs/` or add model-specific files:

- `etc/...` → `/etc/...`
- `systemd-system/...` → `/etc/systemd/system/...`
- `systemd-user/...` → `/home/ubuntu/.config/systemd/user/...`
- `user-wireplumber/...` → `/home/ubuntu/.config/wireplumber/main.lua.d/...`
- `user-wireplumber-bt/...` → `/home/ubuntu/.config/wireplumber/bluetooth.lua.d/...`
- `user-pipewire/...` → `/home/ubuntu/.config/pipewire/...`
- `system/bin/...` → `/usr/local/bin/...`
- `system/sbin/...` → `/usr/local/sbin/...`
- `firmware/...` → `/usr/lib/firmware/...` (canonical non-symlink path on usrmerge Linux where `/lib -> usr/lib`)

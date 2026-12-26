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

## 10.1-inch audio path (SD-X501F)

The 10.1" system image was cloned from the 8" one, so it shares the ALSA card name (`cd-18781y`), the device tree name and, until 2026-12-18, the 8" `pmos-audio-route.service`. The speakers sit on a different path:

| | 8" CD-18781Y | 10.1" SD-X501F |
| :--- | :--- | :--- |
| Mixer route | `PRI_MI2S_RX Audio Mixer MultiMedia1` on, plus on-board codec switches (`pmos-audio-route.service` from the image) | `QUAT_MI2S_RX Audio Mixer MultiMedia1` on, `PRI_MI2S_RX ...` off |
| Amplifier | TAS5782M (`tas5782m-preinit.service`) | TAS5805M on `/dev/i2c-1` address `0x2c` (DT `tas5805m@2c`, codec of `quaternary-mi2s-dai-link`), driver `snd_soc_tas5805m_sdx501f`, DSP profile `tas5805m_dsp_lenovo_sdx501f.bin` |

Overlay files for the 10.1" path:

- `systemd-system/pmos-audio-route.service`: replaces the 8" unit of the same name (already enabled on the image). It runs `tas5805m-guard route` after `alsa-restore.service` and pulls in the guard timer.
- `systemd-system/tas5805m-guard.timer` + `.service`: `tas5805m-guard fix` 45 s after boot, then every 2 minutes. `install.sh` and `sync_device.py` also enable the timer when the file exists, which is only on the 10".
- `system/sbin/tas5805m-guard`: if the route is wrong, it sets it back. If the speaker PCM is `RUNNING`, PLAY is requested (`0x03`), and the amp is faulted or not in PLAY on two reads 3 s apart, it applies the DSP profile again with `tas5805m-apply-profile`, at most 3 times in 30 minutes. It prints nothing while healthy. Use `tas5805m-guard status` for a read-only JSON view.

Healthy amp while a stream is open: `0x37=0x09` (48 kHz), `0x38=0x20` (32×fs), `0x39=0x08`, `0x68=0x03` (PLAY), `0x70`–`0x72` all `0x00`. The driver logs a `TAS5805M PLAY: fs=… pstate=… flt=…` line at stream start in `dmesg`.

Failure seen at the boot of 2026-12-18: the driver switched the amp to PLAY before the I2S clock was stable. It logged `fs=0x00 … pstate=0x01 flt=01/00/00` (sleep, channel fault latched) and the speakers stayed silent, although PipeWire and the PCM were running. Applying the profile again with the stream running brought back the healthy values above. Race in the image: `pmos-audio-route.service` (8" route) and `alsa-restore.service` (saved 10" route) both run at boot, and whichever runs last wins.

### Keeping a calibrated 10.1-inch unit across updates

SD-X501F devices use the release's audio defaults unless a local administrator opts a specific machine into preservation. The root-owned record `/etc/thinksmart-display/preserve-av.json` and its parent must not be writable by group or others. The record contains version 1, `model` matching `sd-x501f`, `preserve` set to true, `machine_sha256` for the stripped machine ID, and a `sha256` map of absolute paths to the approved digests. A null digest for the panel option records its intended absence. Keep this file and the backups off Git.

The list in `thinksmart_ota._AV_PATHS` restricts the map to the amplifier firmware, the selected PipeWire and WirePlumber settings and the panel driver option. Paths are selected by name. Digests provide a reference for verification. The installer, local sync and OTA skip those entries, including the firmware's usrmerge alias. Rollback and interrupted updates use the destination's current selection even for earlier snapshots. Application code can still be upgraded. When changing the calibration APIs or the Weston session format, update the compatibility check and test both layouts before releasing.

To resume package defaults, keep the device backup and move the preservation record out of the active location before the next install. This does not change the current volume, brightness, individual display curve or ICC. Reimaging the storage needs a separate restore. Never copy a calibration between panels.

### Microphones and the mic mute switch (both models)

The microphones are the same on both screens: two DMICs on the on-board codec (DMIC1 → DEC1, DMIC2 → DEC2). `thinksmart-mic` reads them from `hw:cd18781y,1`. The 10.1" needs no microphone route of its own.

Both screens also have the same mic mute slide switch: gpio-keys `Mic Mute` (switch code 4) on TLMM gpio86, active low.

- Mics on: the line is low (`gpio86 : in low` in `/sys/kernel/debug/gpio`), and the switch reads 1.
- Switch at mute: the line is high and the mics are cut in hardware. On the 10.1" the capture was flat, about −87 dBFS with both channels identical.
- The client logs `keys: … mic off|on` when it starts and `mic switch: off|on` when the switch moves.
- While the switch is off, the client ignores the wake word. The screen reacts only when someone taps the voice button.

Seen on 2026-12-19: the 10.1" never woke because its switch had been left at mute. Once the switch was on, the room floor was about −52 dBFS, close to the 8"'s −60 dBFS.

To check without playing or keeping any audio: `journalctl -u thinksmart-client -g 'mic switch|input devices'` and `grep gpio86 /sys/kernel/debug/gpio`.

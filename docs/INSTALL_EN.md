# Full installation guide

[Back to the overview](../README_EN.md) · [简体中文](INSTALL.md) · **English** · [Setup guide](USER_GUIDE_EN.md)

> [!IMPORTANT]
> Only the Lenovo ThinkSmart View **`CD-18781Y`** is supported (Qualcomm APQ8053, 2 GB RAM, 8 GB storage, 8-inch touchscreen; the model is printed on the back or bottom). The ThinkSmart View Plus and other models will not work. There is no power button: the device starts as soon as it has power.

A new device needs three steps, about 20–25 minutes in total:

1. [Flash Ubuntu 24.04](#step-1-flash-ubuntu-2404) (about 15 minutes)
2. [Install this system](#step-2-install-this-system) (2–3 minutes)
3. [Check and set up](#step-3-check-and-set-up) (about 3 minutes)

> [!TIP]
> If the device already runs [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) with working Wi-Fi and SSH, start at [step 2](#step-2-install-this-system).

## Step 1: Flash Ubuntu 24.04

### 1. Prepare a computer and the files

- A Windows, macOS or Linux computer with more than 20 GB of free space, and a USB-C cable that carries data
- The flashing tool [`bkerler/edl`](https://github.com/bkerler/edl). On Windows, the first time the device is in EDL mode, use [Zadig](https://zadig.akeo.ie/) to install the **WinUSB** driver for `QUSB__BULK (05C6:9008)`

Download these three files into one folder:

- [`lk2nd.img`](https://github.com/rickx/ubuntu-thinksmart/raw/main/prebuilt/lk2nd.img) from `rickx/ubuntu-thinksmart`
- [`bootstrap-pmos-ssh-generic-qcom-msm8953.img`](https://github.com/rickx/ubuntu-thinksmart/releases/tag/bootstrap-2026-05-22) from `rickx/ubuntu-thinksmart`, release bootstrap-2026-05-22
- `thinksmart-ubuntu-20261101.img.xz` from the [`justhalfbit/thinksmart-ubuntu-image` releases](https://github.com/justhalfbit/thinksmart-ubuntu-image/releases); unpack it to an `.img` file (about 3.46 GB) with `xz -dk` or 7-Zip

Check the SHA256 of the first two files before you continue:

```text
c81b036c75028c3d5aa915c72c89e075bc044360fe964c2ec0afb1d4a6f5209b  lk2nd.img
7d79db19b0911647bf6ab0a9a2924ef5cf83b4674798a54acdcbd41cdf07921b  bootstrap-pmos-ssh-generic-qcom-msm8953.img
```

### 2. Enter EDL mode and back up the factory firmware (required)

To enter EDL (9008) mode:

1. Unplug the power and the USB cable and wait **30 seconds**
2. Connect the USB cable to the computer
3. **Hold "Volume +" and "Volume −" on top of the device together**, plug in the power, and let go after 3–5 seconds. A screen that stays black means it worked

Check the hardware, then back up the whole factory storage. It contains the serial number and radio calibration of this one device:

```bash
edl printgpt 2>&1 | tee gpt-before.txt
# Make sure the output shows CPU detected: "APQ8053" and total_blocks:15269888, then back up everything (about 7.8 GB):
edl rf stock-full-emmc-machine1.bin
```

> [!WARNING]
> This backup belongs to this one device and cannot be replaced by another. Keep it safe, and do not skip it.

### 3. Flash the boot files and change the partition table

If the device has left EDL mode, unplug it for 30 seconds and enter EDL again as above:

```bash
edl w boot lk2nd.img
edl w system bootstrap-pmos-ssh-generic-qcom-msm8953.img
edl reset
```

When the `postmarketOS` text console appears, log in as `root` with the on-screen keyboard and run:

```bash
sudo /usr/local/sbin/apply-ubuntu-gpt.sh
```

When you see **`GPT rewrite complete.`**, unplug the power and wait 30 seconds.

### 4. Flash Ubuntu 24.04 and go online

Enter EDL mode once more:

```bash
edl w system thinksmart-ubuntu-20261101.img
edl reset
```

- The first start expands the system to the full storage by itself
- Connect to Wi-Fi on the welcome screen and write down the `<device-ip>`
- Log in over SSH as `ubuntu@<device-ip>` and change the default passwords right away with `passwd` and `sudo passwd root`

## Step 2: Install this system

Log in to the device over SSH and run:

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # Check files and scripts only, changes nothing
sudo bash device/install.sh --apply     # Install everything (camera driver, AirPlay, audio, all services)
sudo reboot                             # Restart to finish
```

## Step 3: Check and set up

### 1. Run the self-check

```bash
/usr/local/bin/diagnose-wake.sh
```

Everything is fine when the last line reads **`诊断结果：0 个错误，0 个警告。`** (0 errors, 0 warnings).

### 2. Open the web admin

Open `http://<device-ip>:18091/admin/` on a phone or computer. The device IP is shown on the screen under **设置 → 系统** (Settings → System). You can also open **设置 → 小智 → 接口密钥、人设与联网搜索** on the screen, tap **看地址** (show address) and scan the QR code.

- Sign in with **`admin`** / **`admin`**. Change the password right away at the top right of the page, or on the device:

  ```bash
  printf 'admin:NEW_PASSWORD\n' | sudo /usr/local/sbin/thinksmart-set-admin-password
  ```

- Add one API key under **设置 → 大模型** (Settings → LLM), for example Zhipu's free `glm-4-flash`, DeepSeek or Alibaba Cloud's `qwen-flash`, and you can start talking

For what weather, music and the tutor need, see the [setup guide](USER_GUIDE_EN.md).

> [!WARNING]
> - Always connect **document cameras** and **USB drives** through a **USB hub with its own 5V or PD power supply**
> - If several devices are online at the same time, disable or change the remote intercom tunnel port on the second one

### 3. Optional SSH listener recovery

Enable this separately on each display that uses the default Ubuntu SSH service and socket on local IPv4 port 22. It is off by default. If the legacy `view8-ssh-guard.timer` is already enabled, keep using it. The new timer skips that device to avoid duplicate checks.

Checks start about four minutes after boot and repeat about three minutes after each run. Four consecutive silent handshakes or four consecutive refusals can trigger a restart of the SSH listener after checks for process identity, available resources and valid SSH configuration. Attempts are at least 30 minutes apart and limited to two per rolling six hours within one boot. New connections may briefly be unavailable during recovery. The guard never enables disabled SSH, restarts the display or restarts a reverse tunnel. A network or tunnel outage can still leave the local check healthy.

```sh
sudo systemctl enable --now thinksmart-ssh-guard.timer
systemctl list-timers thinksmart-ssh-guard.timer
sudo cat /run/thinksmart-ssh-guard/last.json
```

The guard keeps up to 48 event records in `/var/lib/thinksmart-ssh-guard/events.json`. To stop the checks and disable them at boot, run

```sh
sudo systemctl disable --now thinksmart-ssh-guard.timer
sudo systemctl stop thinksmart-ssh-guard.service
```

## Offline installer and moving to a new device

Use this when the network is slow, or to move your settings from an old device to a new one.

**Export a backup on the old device**: in the web admin, open **设置 → 设备与系统 → 整机配置备份导出与恢复** (Settings → Device and system → Backup and restore) and choose the sanitized or the full backup. Or run:

```bash
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-backup.tar.gz
```

**Build the offline installer on your computer** (it includes all runtimes, the offline voice models and `mihomo`):

```bash
python tools/build_baremetal_package.py --out-dir ./dist
```

**Install it on the new device**, restoring the backup in the same step if you like. Copy the installer (and the backup) to `/tmp` on the new device, then run:

```bash
mkdir -p /tmp/ts-installer
tar -xzf /tmp/thinksmart-baremetal-installer-*.tar.gz -C /tmp/ts-installer
bash /tmp/ts-installer/install.sh --check
sudo bash /tmp/ts-installer/install.sh --apply
# To restore a backup while installing, use this line instead:
# sudo bash /tmp/ts-installer/install.sh --apply --restore-backup /tmp/ts-backup.tar.gz
sudo reboot
```

## Updating later

On the screen, tap **设置 → 系统 → 检查更新 → 立即更新** (Settings → System → Check for updates → Update now). It takes 1–2 minutes. Wi-Fi, keys, passwords, wake words, alarms and chat history stay untouched, and if the new version fails its self-check, the device returns to the previous one. See the [releases](https://github.com/fubin0478/thinksmart-view/releases) for what changed.

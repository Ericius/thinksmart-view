# 完整安装教程

[返回首页](../README.md) · **简体中文** · [English](INSTALL_EN.md) · [配置指南](USER_GUIDE.md)

> [!IMPORTANT]
> 只支持联想 ThinkSmart View **`CD-18781Y`**（高通 APQ8053、2GB 内存、8GB 存储、8 英寸触控屏，型号印在机身背面或底部），不支持 ThinkSmart View Plus 和其他型号。机器没有电源键，插上电就会开机。

全新的机器要走完三步，一共大约 20～25 分钟：

1. [刷入 Ubuntu 24.04](#第一步刷入-ubuntu-2404)（约 15 分钟）
2. [安装本系统](#第二步安装本系统)（2～3 分钟）
3. [检查和首次设置](#第三步检查和首次设置)（约 3 分钟）

> [!TIP]
> 如果机器已经刷过 [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image)，并且能连 Wi-Fi、能用 SSH 登录，请直接从[第二步](#第二步安装本系统)开始。

## 第一步：刷入 Ubuntu 24.04

### 1. 准备电脑和文件

- 一台 Windows、macOS 或 Linux 电脑（剩余空间大于 20 GB），一根能传数据的 USB-C 线
- 安装刷机工具 [`bkerler/edl`](https://github.com/bkerler/edl)。Windows 第一次进入 EDL 时，先用 [Zadig](https://zadig.akeo.ie/) 给 `QUSB__BULK (05C6:9008)` 安装 **WinUSB** 驱动

在同一个文件夹里下载这 3 个文件：

- [`lk2nd.img`](https://github.com/rickx/ubuntu-thinksmart/raw/main/prebuilt/lk2nd.img)：来自 `rickx/ubuntu-thinksmart`
- [`bootstrap-pmos-ssh-generic-qcom-msm8953.img`](https://github.com/rickx/ubuntu-thinksmart/releases/tag/bootstrap-2026-05-22)：来自 `rickx/ubuntu-thinksmart` 的 bootstrap-2026-05-22
- `thinksmart-ubuntu-20261101.img.xz`：来自 [`justhalfbit/thinksmart-ubuntu-image` 的 Releases](https://github.com/justhalfbit/thinksmart-ubuntu-image/releases)，用 `xz -dk` 或 7-Zip 解压成 `.img`（约 3.46 GB）

核对前两个文件的 SHA256，一致再往下做：

```text
c81b036c75028c3d5aa915c72c89e075bc044360fe964c2ec0afb1d4a6f5209b  lk2nd.img
7d79db19b0911647bf6ab0a9a2924ef5cf83b4674798a54acdcbd41cdf07921b  bootstrap-pmos-ssh-generic-qcom-msm8953.img
```

### 2. 进入 EDL，备份原厂固件（必做）

进入 EDL（9008）模式：

1. 拔掉电源线和 USB 线，静置 **30 秒**
2. 用 USB 线连上电脑
3. **同时按住机身顶部的「音量 +」和「音量 −」**，插上圆口电源，保持 3～5 秒再松开。屏幕一直黑着，就说明进去了

核对硬件，然后把这台机器独有的原厂数据（含序列号和射频校准）整盘备份下来：

```bash
edl printgpt 2>&1 | tee gpt-before.txt
# 确认输出里有 CPU detected: "APQ8053" 和 total_blocks:15269888，再备份整盘（约 7.8 GB）：
edl rf stock-full-emmc-machine1.bin
```

> [!WARNING]
> 这份备份只属于这一台机器，别的机器替代不了。请妥善保存，不要跳过。

### 3. 刷入引导，改写分区表

如果已经退出 EDL，先断电 30 秒，再按住「音量 +」和「音量 −」插电，重新进入 EDL：

```bash
edl w boot lk2nd.img
edl w system bootstrap-pmos-ssh-generic-qcom-msm8953.img
edl reset
```

屏幕出现 `postmarketOS` 的黑底白字终端后，用屏幕上的键盘以 `root` 登录，执行：

```bash
sudo /usr/local/sbin/apply-ubuntu-gpt.sh
```

看到 **`GPT rewrite complete.`** 后拔掉电源，静置 30 秒。

### 4. 刷入 Ubuntu 24.04 并联网

再次按住「音量 +」和「音量 −」插电，进入 EDL：

```bash
edl w system thinksmart-ubuntu-20261101.img
edl reset
```

- 第一次开机会自动把系统分区扩到整块存储
- 在屏幕的欢迎页上连好 Wi-Fi，记下 `<设备IP>`
- 用 SSH 登录 `ubuntu@<设备IP>`，马上用 `passwd` 和 `sudo passwd root` 改掉默认密码

## 第二步：安装本系统

用 SSH 登录设备，依次执行：

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # 先检查目录和脚本，不改动任何东西
sudo bash device/install.sh --apply     # 一键安装（摄像头驱动、投屏、音频和全部服务）
sudo reboot                             # 重启后生效
```

## 第三步：检查和首次设置

### 1. 运行自检

```bash
/usr/local/bin/diagnose-wake.sh
```

最后一行显示 **`诊断结果：0 个错误，0 个警告。`** 就是正常的。

### 2. 打开网页后台

用手机或电脑打开 `http://<设备IP>:18091/admin/`。设备 IP 在屏幕的「设置 → 系统」里能看到；也可以在「设置 → 小智 → 接口密钥、人设与联网搜索」点「看地址」，用手机扫码打开。

- 初始账号 **`admin`**，密码 **`admin`**。登录后请马上在右上角改密码，也可以在设备上执行：

  ```bash
  printf 'admin:新密码\n' | sudo /usr/local/sbin/thinksmart-set-admin-password
  ```

- 在「设置 → 大模型」里填一个 API Key（智谱免费的 `glm-4-flash`、DeepSeek、阿里云百炼的 `qwen-flash` 都可以），就能开口对话了

天气、音乐、讲题等功能还需要准备什么，见[配置指南](USER_GUIDE.md)。

> [!WARNING]
> - 外接**高拍仪**或 **U 盘**，一定要用**自带 5V 或 PD 电源的 USB Hub**
> - 有多台设备同时在线时，请停用或改掉第二台的公网对讲隧道端口，避免冲突

### 3. SSH 自动恢复（可选）

如需远程维护，可在每台屏上单独开启。默认关闭，适用于使用 Ubuntu 标准 SSH 服务和套接字、在本机 IPv4 的 22 端口监听的设备。已经启用旧版 `view8-ssh-guard.timer` 的设备可继续使用旧版，新任务会跳过，避免重复检查。

开机约 4 分钟后开始，每轮结束约 3 分钟后再次检查。本机连续四次握手无响应或连续四次被拒绝，且进程未变、资源足够、SSH 配置校验通过时，才尝试重启 SSH 监听服务。两次尝试至少间隔 30 分钟，同一次开机的任意 6 小时内最多尝试两次。恢复时新连接可能短暂受影响。检查器不会开启已关闭的 SSH，也不会重启设备或反向隧道。外网中断或隧道单独失效时，本机检查可能仍正常。

```sh
sudo systemctl enable --now thinksmart-ssh-guard.timer
systemctl list-timers thinksmart-ssh-guard.timer
sudo cat /run/thinksmart-ssh-guard/last.json
```

异常记录保存在 `/var/lib/thinksmart-ssh-guard/events.json`，最多 48 条。停止并取消开机检查可执行

```sh
sudo systemctl disable --now thinksmart-ssh-guard.timer
sudo systemctl stop thinksmart-ssh-guard.service
```

## 离线安装包和换机恢复

网络不好，或者要把旧机器的设置搬到新机器时用这个办法。

**在旧机器上导出备份**：打开网页后台，进入「设置 → 重启与备份」，点「导出完整备份」；只想带走设置、不带密钥，就点「导出不含密钥的」。也可以用命令：

```bash
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-backup.tar.gz
```

**在电脑上制作离线安装包**（包含全部运行环境、离线语音模型和 `mihomo`）：

```bash
python tools/build_baremetal_package.py --out-dir ./dist
```

**在新机器上安装**，可以顺便恢复备份。先把安装包（和备份包）复制到新机器的 `/tmp`，再执行：

```bash
mkdir -p /tmp/ts-installer
tar -xzf /tmp/thinksmart-baremetal-installer-*.tar.gz -C /tmp/ts-installer
bash /tmp/ts-installer/install.sh --check
sudo bash /tmp/ts-installer/install.sh --apply
# 安装时一起恢复备份，就改用这一句：
# sudo bash /tmp/ts-installer/install.sh --apply --restore-backup /tmp/ts-backup.tar.gz
sudo reboot
```

## 以后怎么更新

在屏幕上点「设置 → 系统 → 检查更新 → 立即更新」，1～2 分钟就好。你的 Wi-Fi、密钥、密码、唤醒词、闹钟和聊天记录都不会动；新版本自检没通过，会自动退回更新前的版本。每个版本改了什么，见[更新日志](https://github.com/fubin0478/thinksmart-view/releases)。

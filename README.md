<div align="center">

# ThinkSmart View (`CD-18781Y`)

### 开源一体化 AI 语音桌面中枢 · NAS 无损曲库 · 动态黑板讲题 · 插件化全栈系统

[![Latest Release](https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&color=0b7470)](https://github.com/fubin0478/thinksmart-view/releases/latest)
[![Hardware](https://img.shields.io/badge/Hardware-Lenovo%20CD--18781Y%20(APQ8053)-2a2d31)](https://github.com/fubin0478/thinksmart-view)
[![OS](https://img.shields.io/badge/OS-Ubuntu%2024.04%20ARM64-E95420)](https://github.com/justhalfbit/thinksmart-ubuntu-image)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

**[🇨🇳 简体中文](README.md)** | **[🇺🇸 English](README_EN.md)** · **[📘 配置与大模型选型指南](docs/USER_GUIDE.md)** · **[🚀 一键装机](#-全新机器从零安装完整指南)** · **[🔄 在线更新](#-版本演进与一键-ota-更新)** · **[❓ 常见问题](#-常见问题-faq)**

<p>
将闲置联想 <b>ThinkSmart View（<code>CD-18781Y</code>：APQ8053 / 2GB RAM / 8GB eMMC / 8" <code>1280×800</code> 触控屏 / TAS5782M Hi-Fi 功放 / 双数字麦 / 前置摄像头 / 重力传感器）</b><br/>
改造为运行于 <b>Ubuntu 24.04 + Wayland (Weston) + PipeWire</b> 的全能桌面智能终端，<br/>
并可选搭配 <b>Apple Silicon Mac（<code>MLX</code> / <code>llama.cpp</code>）</b> 本地语音克隆与端到端加密视觉伴学伴侣。
</p>

</div>

| 融合桌面主页（八格底栏 · 日出弧线 · 吃药提醒） | 自定义 4～5 字中文唤醒词 · 多音字切换 · 试喊检测 |
| :---: | :---: |
| ![融合桌面主页](docs/images/v103-home-light.png) | ![自定义唤醒词与试喊检测](docs/images/v103-custom-wakeword.png) |
| **NAS 无损曲库（OpenSubsonic / Navidrome）· r28 清晰大字** | **10 分区设置中心 · 15 项插件可视化开关与内存实时监控** |
| ![NAS 无损曲库与大字界面](docs/images/v103-nas-music.png) | ![插件中心开关与内存管理](docs/images/v103-plugins-center.png) |

---

## 核心功能一览（`v1.0.5`）

| 能力域 | 核心特性与最新进展 |
| --- | --- |
| **🎙️ 原生融合小智 & 自定义唤醒** | • **三大官方预设**：`你好小智`、`小爱同学`、`你好豆包`（不可删除兜底）<br/>• **自定义 4～5 字中文唤醒词**：内置 `6,764` 字 GB2312 带调拼音库直连 `kws-zh` 模型；支持**蓝色多音字点选切换声调**、自动拦截单字/同音连读/高频日常口语防误醒、最多同时启用 `2` 个，添加即免重启热生效并同步网关<br/>• **18 秒隔离「试喊检测」**：喊一声当场验证灵敏度，不触发 LLM 对话、也不打断正在响铃的闹钟<br/>• **顶部灵动胶囊 + 11 类交互卡片**：唤醒原地浮出天气、音乐、闹钟、计时、倒数日、留言、新闻、服务器、AI 讲题、亮度、音量卡片；内置 11 项 `self.*` 控屏工具、`64kbps` Opus、流式 TTS 与原生 WebRTC AEC |
| **🎵 NAS 无损音乐 & QQ 音乐 & 电台** | • **NAS 私人曲库（OpenSubsonic / Navidrome）**：支持群晖 / Navidrome 等服务端，**FLAC / WAV 无损原盘直出**、`206` 分段拖动、随机漫游、专辑墙排序、红心收藏双向同步与歌词清洗<br/>• **独立「本地曲库」聚合页**：将 NAS 音乐、本机无损目录与 U 盘曲目统一收纳在音乐左侧边栏，来源一键切换<br/>• **QQ 音乐绿钻 + 76 路电台听书 + 双层助眠声景**：扫码登录自动续期，支持日间听歌唤醒自动柔降音量（`listen_duck`） |
| **📐 AI 黑板讲题 & 桌面工具箱** | • **AI 拍照讲题（推荐竖版 `800×1280`）**：矢量动态黑板 + 苏格拉底分步引导 + 艾宾浩斯错题本；**手机扫码传图智能优选真实物理局域网 IP**（跨网段可用、过滤 TUN 代理网卡）；**支持管理后台或 `prefs.json` 自定义流式大模型超时**（拍题图片默认放宽至 `60s` 首字节 / `110s` 首段正文 / `240s` 总超时，并支持慢首字节/预填充自动联动），完美适配本地视觉与慢思考模型；外接高拍仪支持停笔静默伴写、错因标红与中英自助听写<br/>• **四合一桌面工具箱**：**科学计算器**（根式/分数精确化简 + 历史纸带）、**初高中英语词典**（含 **48 国际音标真人点读板** + 132 组不规则动词 + 生词本）、**双孩大字课程表**（自动高亮明日课程）、**全球 31 币种实时汇率**<br/>• **大字吃药提醒**：集成在主页留言板与「闹钟留言」，支持按钟点、疗程天数与饭前/饭后到点响铃播报 |
| **📹 家庭可视对讲 & 哪吒探针** | • **全双工可视对讲（`:18091`）**：基于前置 `S5KC505A` 摄像头 `15fps` 视频通话，空闲 `0%` 占用休眠；`v1.0.3` 恢复通话 `CAP_SETUID` 权限并接入 **WebRTC AEC3 回声消除**<br/>• **哪吒服务器监控自动同步**：管理后台填写哪吒 v1 面板地址后，自动发现并展示公开节点、三网分钟延迟（联通/电信/移动）及 `public_note` 月流量账期/续费提醒 |
| **🎛️ 10 分区设置 & 插件中心** | • **10 分区触控设置**：`显示 / 声音 / 网络 / 小智 / 对话 / 天气 / 音乐 / 学习 / 插件中心 / 系统`；其中全新 **「网络」设置卡片**一屏展示已连 Wi-Fi、IP、网关、DNS 与代理状态，支持内置阿里/腾讯/114/Cloudflare 预设的 **自定义 DNS 与连通探测**，以及支持 HTTP/SOCKS5/PAC、WebKit 同步与断网回退的 **系统代理配置**；同时支持拼音/汉字全国区县搜城（最多 8 城）、AirPlay 重力旋转投屏、蓝牙音箱开关<br/>• **插件中心**：支持后台独立服务（AI 讲题 / 哪吒 / 伴学 / AirPlay / Mihomo 代理）与工具箱共 `15` 项开关，实时查看内存占用并直接标识未安装的可选服务，不用即可一键释放<br/>• **全界面 r28 视觉统一**：统一音乐、讲题、主页与设置页字号（`≥15px` 整数像素）、按钮触控区及日出日落自动深/浅主题高对比度配色 |
| **🔄 一键 OTA 更新 & 统一管理后台** | • **GitHub 正式版一键 OTA 升级**：仅追踪 GitHub Stable Release，支持「设置 → 系统」或后台一键升级、可选 `03:30` 凌晨空闲自动更新（播放/通话/专注时跳过）与自检失败自动回滚<br/>• **代码级用户数据防覆盖**：升级与回滚绝不覆盖 `admin` 密码、Wi-Fi、API Key、唤醒词、聊天记录 `chat.db`、闹钟、音乐登录态及 `.venv`<br/>• **统一 Web 管理后台（`:18091/admin/`）**：初始账号 **`admin/admin`**，公网默认关闭（`外网:关` 返回 `403`）；内置 `20` 项自检与整机脱敏/完整备份导出恢复 |

---

## 🔄 版本演进与一键 OTA 更新

| 版本 | 发布重点 | 老版本升级方式 |
| --- | --- | --- |
| **`v1.0.5`** | 全新「设置 → 网络」触控界面（Wi-Fi 状态卡片、阿里/腾讯/114/Cloudflare DNS 一键预设与探测、HTTP/SOCKS5/PAC 代理与断网自动回退）；AI 拍题慢首字节/预填充超时联动；插件中心直显「未安装」徽章；NAS 专辑「返回专辑」按钮居中；试喊输入隔离与 OTA 恢复/预检加固 | `v1.0.2`～`v1.0.4` 直接在界面点击升级 |
| **`v1.0.4`** | 修复 GitHub 社区反馈：`data/.config.example.yaml` 纳入仓库与 `install.sh` 装机兜底（`#5`）；插件中心兼容在线装机缺失可选单元（`PR #10`）；停用监控后后台调光直连 `:8090` 跳过 `:8092`（`#8`）；AI 讲题支持自定义流式/视觉超时（`#9`）；试喊检测与 OTA 提交校验边界加固 | `v1.0.2`/`v1.0.3` 直接在界面点击升级 |
| **`v1.0.3`** | 自定义 4～5 字中文唤醒词（含多音字切换、防误醒、18 秒试喊检测）与三大预设焕新；家庭对讲 WebRTC AEC3 回声消除；AI 讲题真局域网 IP 扫码；全界面 r28 大字与对比度统一；OTA 夜间更新与校验加固 | `v1.0.2` 直接在界面点击升级 |
| **`v1.0.2`** | NAS 音乐（OpenSubsonic / Navidrome）+「本地曲库」聚合页；全页软键盘防抖；OTA 防覆盖保护、紧急回滚与插件中心加固 | `v1.0.0`/`v1.0.1` 需执行下方一次性过渡命令 |
| **`v1.0.1`** | 集成 GitHub 稳定版 OTA 在线更新与回滚机制、AI 讲题与插件中心增强 | — |
| **`v1.0.0`** | 全栈原生融合首发版（语音双核心收编、灵动胶囊、工具箱、AI 黑板讲题、Mac 伴侣） | — |

- **`v1.0.2` 及以上版本升级**：直接在设备大屏 **「设置 → 系统 → 检查更新 → 立即更新」**（或在统一后台「系统与设备」页面点击检查并安装），全程约 1～2 分钟，自动平滑重启且**保留全部个人配置与聊天数据**。

<details>
<summary>⚠️ <code>v1.0.0</code> / <code>v1.0.1</code> 设备升级到 <code>v1.0.5</code> 必看（一次性过渡步骤，无需刷机）</summary>

`v1.0.0` / `v1.0.1` 设备本地自带的旧版 OTA 更新器会把无扩展名的 Bash 脚本 `thinksmart-airplay-tune` 误当成 Python 解析，导致界面直接点更新时报错。只需通过 SSH 登录设备执行下面这组一次性升级更新器命令（已含代理探测、语法预检与权限保护），即可在界面一键直升 `v1.0.5` 正式版：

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
echo "OTA 更新器升级完成！请前往设备「设置 → 系统」或管理后台点击「检查更新 → 立即更新」。"
'
```

</details>

---

## 实机成品界面总览

### A. 灵动胶囊 · 自定义唤醒 · 10 分区触控设置与一键 OTA

| 唤醒「你好小智」灵动胶囊 + 富媒体交互卡片 | 设置 → 系统 `v1.0.3` · 一键检查更新与自动回滚 |
| :---: | :---: |
| ![灵动胶囊与富媒体卡片](docs/images/fusion-voice-capsule.png) | ![系统版本与GitHub在线更新](docs/images/v103-ota-system.png) |

| 声音调优（AirPlay 投屏 / 蓝牙音箱开关） | 天气拼音/汉字实时搜城（最多 8 城） |
| :---: | :---: |
| ![声音与投屏设置](docs/images/settings-9sec-sound.png) | ![天气拼音搜城](docs/images/settings-weather-search.png) |

<details>
<summary>点击展开：深色桌面主页、触屏 Wi-Fi 选网与立式竖屏主页（<code>800×1280</code>）</summary>

| 深色融合桌面主页 | 触屏 Wi-Fi 选网与后台扫码 | 立式竖屏主页「接下来」日程条 |
| :---: | :---: | :---: |
| ![深色融合主页](docs/images/fusion-home-landscape.png) | ![网络WiFi与后台扫码](docs/images/settings-wifi-admin.png) | ![立式竖屏主页](docs/images/fusion-home-portrait.png) |

</details>

### B. AI 拍题黑板老师 & 四合一桌面工具箱

| AI 讲题手机扫码传图（真局域网 IP + r28 大字） | 竖版动态电子黑板（推荐立式 `800×1280`） | 高拍仪停笔静默伴写与错因巡检 |
| :---: | :---: | :---: |
| ![AI讲题手机扫码传图](docs/images/v103-tutor-qr-light.png) | ![竖版动态电子黑板](docs/images/tutor-portrait-blackboard.png) | ![高拍仪静默伴写](docs/images/tutor-doccam-cowrite.png) |

| 初高中英语词典 & 48 国际音标点读板 | 科学计算器（根式/分数精确化简） | 全球 31 币种实时汇率换算 |
| :---: | :---: | :---: |
| ![英语词典与触控大键盘](docs/images/toolbox-dict.png) | ![科学计算器](docs/images/toolbox-calc.png) | ![全球31币种实时汇率](docs/images/toolbox-fx.png) |

<details>
<summary>点击展开：竖屏词典大键盘、手机上传裁切台与横版电子黑板</summary>

| 立式竖屏词典大键盘 | 手机作业切题工作台 | 横版动态电子黑板 |
| :---: | :---: | :---: |
| ![立式竖屏词典](docs/images/toolbox-portrait-dict.png) | ![手机拍照传题工作台](docs/images/tutor-mobile-upload.png) | ![横版电子黑板](docs/images/tutor-landscape-blackboard.png) |

> 工具箱支持深浅双主题与小智语音直达（如：「你好小智，查一下英语单词 perseverance」「打开生词本」「美金汇率换算」）。

</details>

### C. 统一管理后台（`:18091/admin/`）· 专注声景 · 哪吒监控看板

| 全栈大模型总控 & `外网:关` 门控 | AI 讲题独立 3 档视觉与推理模型 | 语音合成 EdgeTTS & 离线识别 |
| :---: | :---: | :---: |
| ![管理后台大模型总控](docs/images/admin-settings-llm.png) | ![AI讲题独立模型配置](docs/images/admin-settings-tutor.png) | ![语音合成与离线识别](docs/images/admin-settings-voice.png) |

| QQ 音乐 & 76 路高清电台 / 听书 | 番茄专注计时与双层自然声景 | 哪吒服务器实时探针与账期流量 |
| :---: | :---: | :---: |
| ![QQ音乐与高清电台](docs/images/music-radio.jpg) | ![专注计时与自然声景](docs/images/focus-soundscape.jpg) | ![服务器实时监控看板](docs/images/server-monitor.jpg) |

---

## 🚀 全新机器从零安装完整指南

> ⚠️ **机型严格核对**：本系统**仅支持 Lenovo ThinkSmart View `CD-18781Y`**（高通 `APQ8053`，8 英寸触控屏，机身背面/底部铭牌印有 `CD-18781Y`）。不支持 ThinkSmart View Plus 或其他型号。机器无电源键，插电即开机。

整套新机安装分为 **「第一阶段：刷入 Ubuntu 24.04 底包」** 与 **「第二阶段：一键安装本仓库全栈系统」** 两步，全程约 **20～25 分钟**。

### 第一阶段：原厂新机刷入 Ubuntu 24.04 底包（约 15 分钟）

> 若您的机器**已经刷过** [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) 且能连 Wi-Fi SSH 登录，请**直接跳到「第二阶段」**！

1. **电脑端准备工具与底包**：准备一台 Windows / macOS / Linux 电脑（剩余磁盘 `> 20 GB`）与一根可传数据的 USB-C 线，安装 [`bkerler/edl`](https://github.com/bkerler/edl)（Windows 首次进 EDL 需用 [Zadig](https://zadig.akeo.ie/) 为 `QUSB__BULK (05C6:9008)` 安装 **`WinUSB`** 驱动），并在工作目录下载校验以下 3 个文件：
   - **`lk2nd.img`**（仅原厂首刷需要）：[`rickx/ubuntu-thinksmart` prebuilt/lk2nd.img](https://github.com/rickx/ubuntu-thinksmart/raw/main/prebuilt/lk2nd.img)（SHA256: `c81b036c75028c3d5aa915c72c89e075bc044360fe964c2ec0afb1d4a6f5209b`）
   - **`bootstrap-pmos-ssh-generic-qcom-msm8953.img`**（仅原厂首刷需要）：[`rickx/ubuntu-thinksmart` bootstrap-2026-05-22](https://github.com/rickx/ubuntu-thinksmart/releases/tag/bootstrap-2026-05-22)（SHA256: `7d79db19b0911647bf6ab0a9a2924ef5cf83b4674798a54acdcbd41cdf07921b`）
   - **`thinksmart-ubuntu-20261101.img.xz`**：[`justhalfbit/thinksmart-ubuntu-image` Releases](https://github.com/justhalfbit/thinksmart-ubuntu-image/releases)，使用 `xz -dk` 或 7-Zip 解压为 `.img`（约 `3.46 GB`）。

<details>
<summary>点击展开完整 EDL（9008）备份、GPT 分区改写与 Ubuntu 底包刷机命令</summary>

2. **进入 EDL（9008）并整盘备份原厂固件（必做）**：
   - 拔掉电源线与 USB 线静置 **30 秒**；插上 USB 线连接电脑；**同时按住机身顶部「音量 +」和「音量 −」不放**，插上圆口电源保持 **3～5 秒**后松开（屏幕保持全黑即为进入 EDL）。
   - 验证硬件并备份独一无二的原厂 eMMC（含序列号与射频校准）：
     ```bash
     edl printgpt 2>&1 | tee gpt-before.txt
     # 确认包含 CPU detected: "APQ8053" 与 total_blocks:15269888 后备份整盘（约 7.8 GB）：
     edl rf stock-full-emmc-machine1.bin
     ```
3. **刷入引导并改写 GPT 分区表**：
   - 若刚退出 EDL，断电 30 秒后按住「音量 + / −」插电重进 EDL：
     ```bash
     edl w boot lk2nd.img
     edl w system bootstrap-pmos-ssh-generic-qcom-msm8953.img
     edl reset
     ```
   - 等屏幕进入 `postmarketOS` 黑底白字终端后，用屏幕软键盘以 `root` 登录并执行：
     ```bash
     sudo /usr/local/sbin/apply-ubuntu-gpt.sh
     ```
   - 看到 **`GPT rewrite complete.`** 后拔电静置 **30 秒**。
4. **刷入 Ubuntu 24.04 底包并配网**：
   - 再次按住「音量 + / −」插电进入 EDL：
     ```bash
     edl w system thinksmart-ubuntu-20261101.img
     edl reset
     ```
   - 首次开机 `/` 自动扩满整盘，在触控欢迎页连上 Wi-Fi 并获取 `<设备局域网IP>`，SSH 登录 `ubuntu@<设备局域网IP>` 后立即使用 `passwd` 与 `sudo passwd root` 修改默认密码。

</details>

### 第二阶段：一键安装本仓库一体化全栈系统（约 2～3 分钟）

#### 方式 A：设备联网直接一键安装（推荐）

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # 只读结构与脚本 AST 语法校验
sudo bash device/install.sh --apply     # 一键全量部署（摄像头 DTB / UxPlay 1.74 / AAC / 全部服务）
sudo reboot                             # 重启以激活驱动、PipeWire 音频规则与常驻预热服务
```

<details>
<summary>方式 B：全离线裸机装机包安装 / 从老机器一键克隆迁移配置</summary>

1. 在老机器网页后台 `http://<老机器IP>:18091/admin/` →「系统与设备」→ **「整机配置备份导出与恢复」** 导出 **「脱敏配置包」** 或 **「完整迁移备份包」**（或命令 `sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-backup.tar.gz`）；开发机执行 `python tools/build_baremetal_package.py --out-dir ./dist` 可构建含全量 `.venv`、离线语音模型与 `mihomo` 的离线装机包。
2. 在新机器部署（支持安装同时一步恢复备份）：
   ```bash
   mkdir -p /tmp/ts-installer
   tar -xzf /tmp/thinksmart-baremetal-installer-*.tar.gz -C /tmp/ts-installer
   bash /tmp/ts-installer/install.sh --check
   sudo bash /tmp/ts-installer/install.sh --apply
   # 或连同备份包恢复：
   # sudo bash /tmp/ts-installer/install.sh --apply --restore-backup /tmp/ts-backup.tar.gz
   sudo reboot
   ```

</details>

### 第三阶段：重启后 3 分钟健康自检与首次配置

1. **运行整机只读健康自检**：
   ```bash
   /usr/local/bin/diagnose-wake.sh
   ```
   确认末尾输出 **`诊断结果：0 个错误，0 个警告。`**。
2. **登录统一网页管理后台（`http://<设备局域网IP>:18091/admin/`）**（也可在屏幕「设置 → 网络」用手机直接扫码进入）：
   - 初始账号 **`admin`**、初始密码 **`admin`**（登录后建议在右上角立刻改密，或执行 `printf 'admin:新密码\n' | sudo /usr/local/sbin/thinksmart-set-admin-password`）。
   - 在 **「大模型」** 卡片填入任意一家云端大模型 API Key（如智谱免费 `glm-4-flash`、DeepSeek、阿里云百炼 `qwen-flash` 等）即可立即开口对话；更多分项配置与选型见 **[📘 安装后配置与大模型选型指南](docs/USER_GUIDE.md)**。
3. *(硬件建议)* AI 讲题推荐 **竖版立式（`800×1280`）**；外接 **USB 高拍仪**或 **U 盘**时务必通过**带独立 5V/PD 外接电源的有源 USB Hub** 连接（内置 `thinksmart-usb-host` 与 `thinksmart-usb-watchdog` 自动守护）；多台设备同时在线时，请停用或区分第二台的公网对讲隧道端口。

---

## 系统架构与模块矩阵

<details>
<summary>点击展开：系统交互架构图（Mermaid）与全栈目录对照表</summary>

```mermaid
flowchart LR
    subgraph Device["Lenovo ThinkSmart View (Ubuntu 24.04 ARM64 · 1280×800 / 立式 800×1280)"]
        Kiosk["thinksmart-kiosk.py<br/>Weston + WebKit2GTK (680MB 调优) + 软键盘"]
        Client["xiaozhi-client 1.0.0-self (:8090)<br/>常驻唤醒(预设+4-5字自定义) / WebRTC AEC / 10区设置 / 11 项 MCP 工具"]
        Hub["xiaozhi-hub (:16688 / :16689)<br/>原生合入 64kbps Opus / 流式快切 TTS / 本地离线 ASR"]
        Overlay["home_overlay.js + kiosk_overlay.js<br/>顶部灵动胶囊 + 11 类富媒体卡片 + 子页常驻秒切"]
        Home["thinksmart-home (:8095)<br/>主页 / 工具箱(计算·词典48音标·双孩课表·汇率) / 吃药提醒"]
        Music["thinksmart-qqmusic (:8091)<br/>NAS无损(OpenSubsonic) + QQ音乐 SQ + 76 电台/听书 + 助眠声景"]
        Monitor["thinksmart-monitor (:8092)<br/>哪吒 v1 自动发现探针 + 三网延迟 + 月流量账本"]
        Intercom["thinksmart-intercom (:8093 / :18091)<br/>WebRTC AEC3 可视对讲 + /admin/ /tutor/ /study/ 安全门卫"]
        Tutor["thinksmart-tutor (:8096 常驻)<br/>AI 黑板微课 / 手机真IP扫码传图 / 高拍仪伴写 / 中英听写"]
        Admin["thinksmart-admin (:8097 常驻)<br/>统一后台 / 20 项自检 / NAS与插件管理 / 整机备份恢复"]
        Study["thinksmart-study (:8094)<br/>3 连拍 E2EE 坐姿专注守护 + 番茄钟 + 家长看板"]
    end

    subgraph Mac["Apple Silicon Mac 本地算力伴侣 (可选, M1/M2/M3/M4)"]
        Gateway["public_gateway.py<br/>令牌鉴权模型网关"]
        Voice["voice-server (:8010 / :8011)<br/>MLX Qwen3-ASR + Qwen3-TTS 流式语音克隆"]
        Vision["vision_bridge.py + llama-server<br/>SHAKE256+HMAC 解密 + Qwen3.5-9B 视觉推理"]
    end

    Kiosk --> Client
    Client <--> Hub
    Kiosk --> Overlay
    Overlay --> Home & Music & Monitor & Tutor
    Intercom --> Admin & Tutor & Study
    Study -->|"E2EE"| Gateway --> Vision & Voice
    Hub -.->|"可选本地语音/LLM"| Gateway
```

| 目录 | 设备运行路径 | 说明 |
| --- | --- | --- |
| [`device/xiaozhi-client/`](device/xiaozhi-client/) | `/opt/thinksmart/client/1.0.0-self` (`current` 软链) | 自主版语音客户端：Sherpa-ONNX 中文字词唤醒、硬件 WebRTC AEC 桥接、11 项 `self.*` 控屏工具、`:8090` 10 分区触控设置、自定义唤醒词与 18 秒「试喊检测」 |
| [`device/xiaozhi-hub/`](device/xiaozhi-hub/) | `/home/ubuntu/xiaozhi-hub-server` | 自主版语音对话中枢：原生合入 `64kbps` Opus、流式 TTS 首句快切、本机离线 ASR、音乐/天气/联网搜索插件与连接池复用 |
| [`device/home/`](device/home/) | `/usr/local/bin/thinksmart-home.py` (`:8095`) | 融合桌面主页与四合一工具箱：科学计算器、英语词典与 48 国际音标真人点读板、双孩大字课程表、31 币种实时汇率、闹钟留言与大字吃药提醒、多城天气、日历与倒数日 |
| [`device/qqmusic/`](device/qqmusic/) | `/usr/local/bin/thinksmart-qqmusic.py` (`:8091`) | NAS 无损音乐（OpenSubsonic / Navidrome）+ QQ 音乐 HD（扫码绿钻自动续期）+「本地曲库」聚合页、76 路电台/听书断点续播与双层助眠白噪音 |
| [`device/monitor/`](device/monitor/) | `/usr/local/bin/thinksmart-monitor.py` (`:8092`) | 哪吒 v1 多节点自动发现监控看板（三网延迟 + `public_note` 月流量账本）+ 顶层全屏路由与灵动胶囊叠加层 `home_overlay.js` |
| [`device/tutor/`](device/tutor/) | `/usr/local/bin/thinksmart-tutor.py` (`:8096`) | 常驻内存 AI 拍题黑板老师：苏格拉底 4 步启发、手机真局域网 IP 扫码作业夹、USB 高拍仪静默伴写、中英自助听写与艾宾浩斯错题本 |
| [`device/admin/`](device/admin/) | `/usr/local/bin/thinksmart-admin.py` (`:8097`) | 常驻内存统一 Web 管理后台：大模型/语音/唤醒词/NAS/插件全链路管理、20 项自检、Clash 代理面板与整机备份导出恢复 |
| [`device/intercom/`](device/intercom/) | `/usr/local/bin/thinksmart-intercom.py` (`:18091`) | 前置摄像头 `15fps` 全双工 WebRTC AEC3 可视对讲（空闲零占用休眠）+ `/admin/`、`/tutor/`、`/study/` 内外网三通道安全门卫 |
| [`device/study/`](device/study/) | `/usr/local/bin/thinksmart-study.py` (`:8094`) | 书桌坐姿与专注陪伴守护（`SHAKE256 + HMAC` 端到端密封三连拍、零照片落盘、手机家长统计页 `/study/`） |
| [`device/kiosk/`](device/kiosk/) & [`device/system/`](device/system/) | `/usr/local/bin/*` + `/usr/local/sbin/*` | WebKit2GTK 全屏容器、防抖软键盘、ALS 环境光调光、息屏休眠、`UxPlay 1.74` 投屏、USB 看门狗、自定义唤醒词词表 `thinksmart_wakeword*` 与 `thinksmart_ota*` / `thinksmart-backup` |
| [`device/prebuilt/arm64/`](device/prebuilt/arm64/) & [`device/configs/`](device/configs/) | `/boot/*.dtb` + `/etc/systemd/*` + PipeWire | 经 SHA256 校验的前置摄像头设备树补丁、软 ISP 采集器、AirPlay 重力旋转库、蓝牙 AAC 插件与底层音频防爆音规则 |
| [`tools/`](tools/) | 开发机跨平台维护工具 | `sync_device.py`（`521` 项受管文件 SHA256 零漂移对比、原子备份与热同步）与 `build_baremetal_package.py`（生成全离线裸机装机包） |
| [`mac-companion/`](mac-companion/) | Apple Silicon Mac 选配算力端 | `MLX` 本地 `Qwen3-ASR` + `Qwen3-TTS` 多风格流式语音克隆与 `Qwen3.5-9B` 端到端加密伴学视觉桥接 |

### 日常开发同步与整机备份命令速查

```bash
# 1. 开发机只读对比主仓库与设备线上 521 项受管文件差异
python tools/sync_device.py --host root@<设备IP> --diff

# 2. 原子备份并增量热同步有变更模块至真机 + 自动运行唤醒与红线自检
python tools/sync_device.py --host root@<设备IP> --apply --verify

# 3. 设备端导出脱敏配置包 / 完整迁移备份包
sudo /usr/local/sbin/thinksmart-backup export --mode sanitized --out /tmp/ts-sanitized.tar.gz
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-full.tar.gz
```

</details>

---

## ❓ 常见问题 FAQ

<details>
<summary>点击展开 5 个最常问问题解答（哪吒同步、低成本使用、OTA 安全、唤醒词规则、USB Hub）</summary>

1. **哪吒监控是不是监控了哪些服务器，大屏就自动展示哪些？需要写死节点 ID 吗？**
   - 是的，完全自动发现同步。在统一后台填入你的哪吒 v1 面板域名后，大屏会自动拉取面板里**对访客公开的所有节点**，按哪吒原有排序展示并自动解析三网分钟延迟与 `public_note` 中的流量周期/到期日；若有节点不想上屏，在哪吒后台设为对游客隐藏即可。
2. **没有 Apple Silicon Mac 伴侣，这台机器能完整使用吗？日常成本高吗？**
   - 可以 **100% 完整独立运行**（Mac 伴侣仅用于可选本地语音克隆和本地视觉推理）。机器端已内置离线中文唤醒（Sherpa-ONNX）、离线识别与 14 种免费 EdgeTTS 音色；只需要配置 **1 个大模型 API Key**，选用智谱 `glm-4-flash` + `glm-4v-flash` 可做到 **0 元成本**，使用 DeepSeek / 通义主力模型一般家用每月约 **1～5 元**。
3. **点击 OTA 在线更新或自动更新，会不会覆盖我的 Wi-Fi、API Key、密码或聊天记录？**
   - 不会。OTA 更新器内置受保护路径清单，所有用户配置、密钥、后台密码、闹钟、音乐登录态、聊天记录数据库 `chat.db` 与离线虚拟环境都在代码级受到写保护，绝不会被覆盖或清理；若新版本自检失败还会自动回滚到更新前快照。
4. **自定义唤醒词为什么限定 4～5 个常用简体汉字？有什么限制？**
   - 离线小模型在 2GB ARM64 设备上长期常驻监听，4～5 个汉字且声调丰富时能兼顾秒级命中率与防误醒。系统内置 `6,764` 个常用简体汉字的带调拼音字典，禁止英文/数字/标点、禁止同字连读（如「哈哈哈哈」）和高频日常口语（如「打开音乐」），支持 **ABAB 叠词**和**多音字点选切换声调**，最多同时启用 `2` 个唤醒词。
5. **为什么外接 USB 高拍仪或 U 盘有时会掉线或无法识别？**
   - ThinkSmart View 底部 Type-C OTG 供电能力有限，无法直接驱动带补光灯的高拍仪或高速 U 盘。**请务必通过带独立 5V/PD 外接电源的有源 USB Hub 连接**；系统内建的 `thinksmart-usb-host` 与 `thinksmart-usb-watchdog` 也会在拔插或异常时自动守护自愈。

</details>

---

## 隐私安全与开源许可

- **仓库全量脱敏与零凭据**：仓库不含任何真实密码、API Key、Cookie、Refresh Token、公网域名或图片元数据；所有密钥与口令哈希（`scrypt`）仅在设备本地 `0600`/`0700` 目录内生成与读写。
- **内网优先 + `外网:关` 显式门控**：`/admin/`、`/tutor/`、`/study/` 默认对公网严格返回 `403`，仅限家庭局域网或管理员在后台显式授权开启后放行。
- **eMMC 护盘与音频保护**：全系统禁止 Python 字节码落盘（`PYTHONDONTWRITEBYTECODE=1`）、日志缓存封顶、`zram` 调优，同步与 OTA 工具均内置 MSM8953 音频栈与活跃通话防打断保护。
- **License**：Copyright (c) 2026 fubin0478. 本项目采用 [GNU General Public License v3.0 (GPL-3.0)](LICENSE) 开源许可协议发布（[`device/prebuilt/arm64/`](device/prebuilt/arm64/) 下预编译组件遵循各自上游开源协议，详见 [`device/prebuilt/arm64/README.md`](device/prebuilt/arm64/README.md)）。

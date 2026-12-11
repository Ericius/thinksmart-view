<div align="center">

# ThinkSmart View

**把闲置的联想 ThinkSmart View（CD-18781Y）改造成一台独立运行的家庭 AI 语音桌面屏**

AI 语音助手 · NAS 无损音乐 · 动态黑板讲题 · 触控网络设置 · 插件中心

[![Release](https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&color=0b7470)](https://github.com/fubin0478/thinksmart-view/releases/latest)
[![Hardware](https://img.shields.io/badge/Hardware-CD--18781Y-2a2d31)](https://github.com/fubin0478/thinksmart-view)
[![Ubuntu](https://img.shields.io/badge/Ubuntu-24.04%20ARM64-E95420)](https://github.com/justhalfbit/thinksmart-ubuntu-image)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

**简体中文** · [English](README_EN.md) · [快速开始](#快速开始) · [安装教程](#安装教程) · [配置指南](docs/USER_GUIDE.md) · [常见问题](#常见问题)

</div>

<table>
  <tr>
    <td width="50%" align="center">
      <b>融合桌面主页</b><br/>
      <img src="docs/images/v103-home-light.png" alt="融合桌面主页" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>NAS 无损曲库 · 音乐页</b><br/>
      <img src="docs/images/v105-nas-music.png" alt="NAS 无损曲库 · 音乐页" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>灵动胶囊与富媒体卡片</b><br/>
      <img src="docs/images/fusion-voice-capsule.png" alt="灵动胶囊与富媒体卡片" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>横屏动态电子黑板</b><br/>
      <img src="docs/images/tutor-landscape-blackboard.png" alt="横屏动态电子黑板" width="100%" />
    </td>
  </tr>
</table>

## 简介

基于 **Ubuntu 24.04 + Wayland（Weston）+ PipeWire**，把整台机器变成独立运行的全触控桌面终端。

- **不依赖电脑**：离线中文唤醒（Sherpa-ONNX）、离线语音识别和 14 种免费 EdgeTTS 音色都在机器上运行，不接电脑、不配 Mac 也能 100% 独立使用
- **0 元起步**：在管理后台填 1 个云端大模型 API Key（如智谱免费的 `glm-4-flash`、DeepSeek、通义千问），日常就能完整使用全部功能
- **Mac 伴侣可选**：Apple Silicon Mac 只用于可选的本地语音克隆和本地视觉推理（伴学）

**适用硬件**：联想 ThinkSmart View `CD-18781Y`（高通 APQ8053 · 2GB 内存 · 8GB eMMC · 8 英寸 1280×800 触控屏 · TAS5782M Hi-Fi 功放 · 双数字麦克风 · 前置摄像头 · 重力传感器）

## 快速开始

按你的设备现在的状态选一条：

- **原厂系统 / 全新未拆封**（约 20～25 分钟）：[EDL 刷入 Ubuntu 24.04 底包](#第一阶段刷入-ubuntu-2404-底包)，再[一键安装本系统](#第二阶段一键安装本系统)
- **已刷好 `thinksmart-ubuntu-image`**（约 2～3 分钟）：直接[一键安装](#第二阶段一键安装本系统)，`git clone` 后运行 `install.sh --apply`
- **已在运行本系统**（约 1～2 分钟）：屏幕上「设置 → 系统 → 检查更新 → 立即更新」原地升级，版本说明见 [Releases](https://github.com/fubin0478/thinksmart-view/releases)

## 功能亮点

> 以下为当前正式版 **v1.1.0** 的功能。

### 🎙️ 语音助手与自定义唤醒

- **离线唤醒词**：三个官方预设「你好小智」「小爱同学」「你好豆包」（不可删除，作为兜底），也可以自定义 4～5 字中文唤醒词；最多同时启用 2 个，免重启生效并同步网关
- **试喊检测**：18 秒内喊一声，当场看灵敏度；不触发大模型对话，也不打断正在响的闹钟
- **本机零思考语音快答**：问时间 / 日期 / 星期 / 农历及音量、亮度、光感、主城实况天气、计时、闹钟、留言、在听音乐、局域网 IP / CPU 温度 / 内存 / 存储等纯查询短句直接送 TTS 秒答，绕过大模型（零 Token 零延时）且不污染对话历史；复杂句与外地查询自动放行大模型
- **灵动胶囊 + 11 类交互卡片**：天气、音乐、闹钟、计时、倒数日、留言、新闻、服务器、AI 讲题、亮度、音量，在任意画面顶部原地浮出

<details>
<summary>技术细节</summary>

- 内置 6,764 字 GB2312 带调拼音库，直连 `kws-zh`；多音字以蓝色标出，可点选切换声调
- 自动拦截单字、同音连读和高频口语，防止误唤醒
- 试喊检测按会话严格隔离输入
- 11 项 `self.*` 控屏工具、64kbps Opus、流式 TTS、原生 WebRTC AEC

</details>

### 📶 触控网络、设置与插件中心

- **设置 → 网络**（v1.0.5 新版）：一屏看当前 Wi-Fi、IP、路由器网关、DNS 和代理状态；下方「附近 Wi-Fi」可刷新、手动添加隐藏网络、点选即连
- **自定义 DNS 与系统代理**：DHCP / 手动 DNS，代理可选关闭、手动 HTTP·SOCKS5 或自动 PAC；带实时连通探测，异常自动回退，不会失联
- **三样式时钟屏保与「纯黑」物理熄屏**：「设置 → 显示」支持开启 `大时钟` / `翻页时钟`（横竖屏四套钟面，底栏同屏显示农历、主城天气与闹钟/计时提醒）及 **`纯黑` 物理熄屏样式**——选择「纯黑」到达等待时间后直连硬件 WLED 背光彻底断电（`brightness=0` 零漏光真省电），并拆明「屏保总开关」与样式互不干扰；内置透明防误触护罩、专注/扫码/讲题防进屏保协调及全局单触防双触发（`tapguard.js`）
- **10 个设置分区 + 16 项插件中心**：插件中心实时显示每个服务的内存占用，不需要的服务一键关闭、释放内存

<details>
<summary>技术细节</summary>

- 10 个分区：显示 / 声音 / 网络 / 小智 / 对话 / 天气 / 音乐 / 学习 / 插件 / 系统
- DNS 预设：阿里、腾讯 DNSPod、114、Cloudflare / Google
- 代理预设：本机 Clash（`127.0.0.1:7890`）、旁路由；代理设置自动同步到桌面浏览器、APT、OTA 和网关
- 网络页锁定横向误滑
- 在线装机时缺少的可选服务（如 `mihomo.service`）直接显示琥珀色「未安装」徽章
- 全界面统一视觉：字号不小于 15px、整数像素，深浅主题自动切换并保持高对比

</details>

### 🎵 音乐：NAS / 飞牛音乐 / SMB 三源无损、本地曲库与 QQ 音乐

- **三源合一私有无损曲库**（OpenSubsonic / Navidrome + **飞牛音乐 fnOS Music** + **SMB 共享文件夹**）：
  - 三大 NAS 来源各自独立开关、自定义曲库名称，统一收进「设置 → 音乐」单卡折叠面板；音乐页「本地曲库」一键切换
  - **飞牛音乐**：原生接口直连登录、歌单 / 专辑 / 收藏 / 歌词完整支持，票据过期自动重登
  - **SMB 共享**：支持群晖、飞牛与电脑共享目录，自动识别访客免密或账号 SMB 签名，后台增量扫描＋磁盘索引缓存秒开数千首无损
- **本机与 U 盘目录增强**：智能拆分 `歌手 - 歌名` 与多级子目录专辑，支持目录封面及内嵌封面、`.lrc` 本地歌词，新增 `只搜 本地/U盘` 与全源混排搜索
- **QQ 音乐绿钻 + 76 路电台 / 听书 + 双层助眠声景**：扫码登录，自动续期

<details>
<summary>技术细节</summary>

- 全源支持 HTTP 206 分段拖动、随机漫游、专辑/文件夹排序、红心收藏与歌词清洗
- 仅刷本地/U盘时跳过网络曲库缓存清空与冗余局域网扫描；断开时提示原因与「重新连接」
- 白天听歌时被唤醒，音量自动柔和降低（`listen_duck`）

</details>

### 📐 学习：AI 黑板讲题与五合一桌面工具箱

- **AI 拍照讲题**（推荐竖屏 800×1280）：矢量动态黑板、苏格拉底式分步引导、艾宾浩斯错题本
- **手机扫码传图、外接高拍仪**：高拍仪支持停笔静默伴写、错因标红和中英自助听写
- **全新世界时钟 & 五合一桌面工具箱**：
  - **重新设计的世界时钟**：横竖屏按 1～9+ 城大字自适应卡片排版，每张卡片同屏展示**各城市实时天气与高低温度**、昼夜进度条、日出日落、昼长、夏令时及「适合联系 / 睡觉时间」；内置**双底图加速「昼夜地图」**实时渲染全球晨昏线，支持 **±12 小时整刻钟时间换算滑块**（自动联动对应整点天气预报）与 76 城快速添加
  - 其余四项效率工具：科学计算器、初高中英语词典、双孩大字课程表、全球 31 币种实时汇率；主页还有大字吃药提醒（响铃打卡）

<details>
<summary>技术细节</summary>

- 手机扫码传图会自动选用真实的物理局域网 IP（跨网段可用，过滤 TUN 网卡）
- 超时可在管理后台或 `prefs.json` 自定义；拍题默认放宽到首字节 60s、首段正文 110s、总超时 240s，慢速视觉预填充时自动联动
- 计算器：根式 / 分数精确化简、历史纸带
- 英语词典：48 个国际音标真人点读板、132 组不规则动词、生词本
- 课程表：自动高亮明日课程

</details>

### 📹 可视对讲与服务器监控

- **全双工可视对讲**（`:18091`）：前置摄像头 15fps 视频通话，WebRTC AEC3 回声消除，清晰不啸叫；空闲时休眠，零占用
- **哪吒监控自动发现**：后台填入哪吒 v1 面板域名，自动拉取全部公开节点、三网分钟级延迟和月流量账期 / 续费提醒

<details>
<summary>技术细节</summary>

- 摄像头为前置 S5KC505A；修复了通话权限
- 流量账期和续费提醒读自各节点的 `public_note`

</details>

### 🔄 在线更新与管理后台

- **一键 OTA**：只跟踪 GitHub 正式版（Stable Release）；可在凌晨 03:30 空闲时自动更新，播放、通话、专注时跳过；更新前预检，自检失败自动回滚
- **不碰你的数据**：代码级保护，绝不覆盖密钥、密码、Wi-Fi、唤醒词、聊天记录（`chat.db`）和 `.venv`
- **网页管理后台**（`:18091/admin/`）：初始账号密码 `admin` / `admin`（请首次登录后尽快修改）；全通道统一强制登录鉴权，外网访问默认关闭（返回 403）；闲置自动休眠按需唤醒；内置 20 项健康自检，支持整机脱敏 / 完整备份的导出与恢复

## 实机截图

<table>
  <tr>
    <td width="50%" align="center">
      <b>全新世界时钟 · 天气与昼夜条</b><br/>
      <img src="docs/images/v110-worldclock-clocks.png" alt="全新世界时钟 · 天气与昼夜条" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>世界时钟 · 全球昼夜地图与换算</b><br/>
      <img src="docs/images/v110-worldclock-map.png" alt="世界时钟 · 全球昼夜地图与换算" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>飞牛音乐 & SMB 三源无损曲库</b><br/>
      <img src="docs/images/v110-music-sources.png" alt="飞牛音乐与 SMB 三源无损曲库" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>设置 → 音乐 · 三源折叠配置卡</b><br/>
      <img src="docs/images/v110-settings-music.png" alt="设置音乐三源折叠配置卡" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>设置 → 显示 · 纯黑物理熄屏开关</b><br/>
      <img src="docs/images/v110-settings-display.png" alt="纯黑物理熄屏设置" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>系统 · GitHub 一键在线更新</b><br/>
      <img src="docs/images/v105-ota-system.png" alt="系统一键在线更新" width="100%" />
    </td>
  </tr>
</table>

<details>
<summary>更多截图：时钟屏保 · 唤醒/网络/插件 · 桌面工具箱 · 竖屏 · 管理后台 · 哪吒监控</summary>

<table>
  <tr>
    <td width="50%" align="center">
      <b>自定义唤醒词 · 试喊检测</b><br/>
      <img src="docs/images/v103-custom-wakeword.png" alt="自定义唤醒词 · 试喊检测" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>设置 → 网络 · Wi-Fi / DNS / 代理</b><br/>
      <img src="docs/images/v105-wifi-network.png" alt="设置 → 网络 · Wi-Fi / DNS / 代理" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>插件中心开关与实时内存</b><br/>
      <img src="docs/images/v103-plugins-center.png" alt="插件中心开关与实时内存" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>纯黑翻页时钟屏保</b><br/>
      <img src="docs/images/v108-screensaver-flip.png" alt="纯黑翻页时钟屏保" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" align="center">
      <b>纯黑大字时钟屏保</b><br/>
      <img src="docs/images/v108-screensaver-classic.png" alt="纯黑大字时钟屏保" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>哪吒服务器监控看板</b><br/>
      <img src="docs/images/server-monitor.jpg" alt="哪吒服务器监控看板" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33.33%" align="center">
      <b>英语词典与 48 音标</b><br/>
      <img src="docs/images/toolbox-dict.png" alt="英语词典与 48 音标" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>科学计算器</b><br/>
      <img src="docs/images/toolbox-calc.png" alt="科学计算器" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>高拍仪静默伴写</b><br/>
      <img src="docs/images/tutor-doccam-cowrite.png" alt="高拍仪静默伴写" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" align="center">
      <b>竖屏动态黑板</b><br/>
      <img src="docs/images/tutor-portrait-blackboard.png" alt="竖屏动态黑板" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>竖屏桌面主页</b><br/>
      <img src="docs/images/fusion-home-portrait.png" alt="竖屏桌面主页" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="50%" align="center">
      <b>管理后台大模型总控</b><br/>
      <img src="docs/images/admin-settings-llm.png" alt="管理后台大模型总控" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>AI 讲题 3 档模型</b><br/>
      <img src="docs/images/admin-settings-tutor.png" alt="AI 讲题 3 档模型" width="100%" />
    </td>
  </tr>
</table>

</details>

## 安装教程

> [!IMPORTANT]
> **只支持 Lenovo ThinkSmart View `CD-18781Y`**（高通 APQ8053，8 英寸触控屏，机身背面 / 底部铭牌印有 `CD-18781Y`），不支持 ThinkSmart View Plus 或其他型号。机器没有电源键，插电即开机。

全新机器分两步：先刷入 Ubuntu 24.04 底包，再一键安装本系统，全程约 20～25 分钟。装好后按第三阶段自检和配置。

### 第一阶段：刷入 Ubuntu 24.04 底包

约 15 分钟。

> [!TIP]
> 如果机器**已经刷过** [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image)，并且能连 Wi-Fi、SSH 登录，请直接跳到[第二阶段](#第二阶段一键安装本系统)。

1. **准备电脑和文件**
   - 一台 Windows / macOS / Linux 电脑（剩余磁盘 > 20 GB），一根能传数据的 USB-C 线
   - 安装 [`bkerler/edl`](https://github.com/bkerler/edl)。Windows 第一次进 EDL 时，先用 [Zadig](https://zadig.akeo.ie/) 给 `QUSB__BULK (05C6:9008)` 安装 **WinUSB** 驱动
   - 在工作目录下载以下 3 个文件：
     - [`lk2nd.img`](https://github.com/rickx/ubuntu-thinksmart/raw/main/prebuilt/lk2nd.img)：来自 `rickx/ubuntu-thinksmart` 的 prebuilt，仅原厂首刷需要
     - [`bootstrap-pmos-ssh-generic-qcom-msm8953.img`](https://github.com/rickx/ubuntu-thinksmart/releases/tag/bootstrap-2026-05-22)：来自 `rickx/ubuntu-thinksmart` 的 bootstrap-2026-05-22，仅原厂首刷需要
     - `thinksmart-ubuntu-20261101.img.xz`：来自 [`justhalfbit/thinksmart-ubuntu-image` Releases](https://github.com/justhalfbit/thinksmart-ubuntu-image/releases)，用 `xz -dk` 或 7-Zip 解压成 `.img`（约 3.46 GB）
   - 核对前两个文件的 SHA256：
     ```text
     c81b036c75028c3d5aa915c72c89e075bc044360fe964c2ec0afb1d4a6f5209b  lk2nd.img
     7d79db19b0911647bf6ab0a9a2924ef5cf83b4674798a54acdcbd41cdf07921b  bootstrap-pmos-ssh-generic-qcom-msm8953.img
     ```

<details>
<summary>第 2～4 步：进入 EDL 备份原厂固件 → 改写分区表 → 刷入底包（点击展开完整命令）</summary>

2. **进入 EDL（9008）并整盘备份原厂固件（必做）**
   - 拔掉电源线和 USB 线，静置 **30 秒**；插上 USB 线连接电脑；**同时按住机身顶部「音量 +」和「音量 −」**，插上圆口电源，保持 3～5 秒后松开（屏幕一直黑着，就是进入了 EDL）
   - 核对硬件，并备份这台机器独有的原厂 eMMC（含序列号和射频校准）：
     ```bash
     edl printgpt 2>&1 | tee gpt-before.txt
     # 确认输出里有 CPU detected: "APQ8053" 和 total_blocks:15269888，再备份整盘（约 7.8 GB）：
     edl rf stock-full-emmc-machine1.bin
     ```
3. **刷入引导并改写 GPT 分区表**
   - 如果刚退出 EDL，先断电 30 秒，再按住「音量 + / −」插电，重新进入 EDL：
     ```bash
     edl w boot lk2nd.img
     edl w system bootstrap-pmos-ssh-generic-qcom-msm8953.img
     edl reset
     ```
   - 屏幕进入 `postmarketOS` 黑底白字终端后，用屏幕软键盘以 `root` 登录并执行：
     ```bash
     sudo /usr/local/sbin/apply-ubuntu-gpt.sh
     ```
   - 看到 **`GPT rewrite complete.`** 后拔电，静置 30 秒
4. **刷入 Ubuntu 24.04 底包并联网**
   - 再次按住「音量 + / −」插电进入 EDL：
     ```bash
     edl w system thinksmart-ubuntu-20261101.img
     edl reset
     ```
   - 第一次开机会自动把 `/` 扩满整盘；在触控欢迎页连上 Wi-Fi，记下 `<设备局域网IP>`
   - SSH 登录 `ubuntu@<设备局域网IP>`，立即用 `passwd` 和 `sudo passwd root` 修改默认密码

</details>

### 第二阶段：一键安装本系统

约 2～3 分钟。

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # 只读检查：目录结构与脚本 AST 语法
sudo bash device/install.sh --apply     # 一键全量部署（摄像头 DTB / UxPlay 1.74 / AAC / 全部服务）
sudo reboot                             # 重启，激活驱动、PipeWire 音频规则和常驻预热服务
```

<details>
<summary>方式 B：离线装机包安装 / 从旧机器一键迁移配置</summary>

1. **准备备份和装机包**
   - 旧机器：打开网页后台 `http://<老机器IP>:18091/admin/` →「系统与设备」→「整机配置备份导出与恢复」，导出「脱敏配置包」或「完整迁移备份包」；也可以用命令导出：
     ```bash
     sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-backup.tar.gz
     ```
   - 开发机：构建包含全量 `.venv`、离线语音模型和 `mihomo` 的离线装机包：
     ```bash
     python tools/build_baremetal_package.py --out-dir ./dist
     ```
2. **在新机器上安装**（可以在安装时一步恢复备份）：
   ```bash
   mkdir -p /tmp/ts-installer
   tar -xzf /tmp/thinksmart-baremetal-installer-*.tar.gz -C /tmp/ts-installer
   bash /tmp/ts-installer/install.sh --check
   sudo bash /tmp/ts-installer/install.sh --apply
   # 或者连同备份包一起恢复：
   # sudo bash /tmp/ts-installer/install.sh --apply --restore-backup /tmp/ts-backup.tar.gz
   sudo reboot
   ```

</details>

### 第三阶段：重启后自检与首次配置

约 3 分钟。

1. **运行整机只读健康自检**
   ```bash
   /usr/local/bin/diagnose-wake.sh
   ```
   结尾显示 **`诊断结果：0 个错误，0 个警告。`** 即为正常。
2. **登录网页管理后台** `http://<设备局域网IP>:18091/admin/`
   - 设备 IP 可以在屏幕「设置 → 系统」里查看；也可以在「设置 → 小智 → 接口密钥、人设与联网搜索」点「看地址」，扫码打开
   - 初始账号 **`admin`**、密码 **`admin`**。登录后建议立刻在右上角改密，或执行：
     ```bash
     printf 'admin:新密码\n' | sudo /usr/local/sbin/thinksmart-set-admin-password
     ```
   - 在「大模型」卡片填入任意一家云端大模型 API Key（如智谱免费的 `glm-4-flash`、DeepSeek、阿里云百炼 `qwen-flash`），就能开口对话。更多分项配置与选型见 **[📘 安装后配置与大模型选型指南](docs/USER_GUIDE.md)**

> [!WARNING]
> **外接 USB 设备与多台设备**
> - AI 讲题推荐竖屏（800×1280）摆放
> - 外接 **USB 高拍仪**或 **U 盘**时，务必通过**带独立 5V / PD 供电的有源 USB Hub** 连接（系统内置 `thinksmart-usb-host` 和 `thinksmart-usb-watchdog` 自动守护）
> - 多台设备同时在线时，请停用或区分第二台的公网对讲隧道端口

## 架构与开发

<details>
<summary>系统架构图（Mermaid）</summary>

```mermaid
flowchart LR
    subgraph Device["Lenovo ThinkSmart View (Ubuntu 24.04 ARM64 · 1280×800 / 立式 800×1280)"]
        Kiosk["thinksmart-kiosk.py<br/>Weston + WebKit2GTK (680MB 调优) + 软键盘"]
        Client["xiaozhi-client 1.0.0-self (:8090)<br/>常驻唤醒(预设+4-5字自定义) / WebRTC AEC / 10区设置 / 11 项 MCP 工具"]
        Hub["xiaozhi-hub (:16688 / :16689)<br/>原生合入 64kbps Opus / 流式快切 TTS / 本地离线 ASR"]
        Overlay["home_overlay.js + kiosk_overlay.js<br/>顶部灵动胶囊 + 11 类富媒体卡片 + 子页常驻秒切"]
        Home["thinksmart-home (:8095)<br/>主页 / 五合一工具箱(计算·词典·课表·汇率·世界时钟) / 吃药提醒"]
        Music["thinksmart-qqmusic (:8091)<br/>OpenSubsonic + 飞牛音乐 + SMB共享 + 本地/U盘 + QQ音乐"]
        Monitor["thinksmart-monitor (:8092)<br/>哪吒 v1 自动发现探针 + 三网延迟 + 月流量账本"]
        Intercom["thinksmart-intercom (:18091)<br/>WebRTC AEC3 可视对讲 + /admin/ /tutor/ /study/ 安全门卫"]
        Tutor["thinksmart-tutor (:8096 按需休眠)<br/>AI 黑板微课 / 手机真IP扫码传图 / 高拍仪伴写 / 中英听写"]
        Admin["thinksmart-admin (:8097 按需休眠)<br/>统一后台 / 20 项自检 / NAS与插件管理 / 整机备份恢复"]
        Study["thinksmart-study (:8094)<br/>3 连拍 E2EE 坐姿专注守护 + 番茄钟 + 家长看板"]
        SystemCtl["thinksmart-net-ctl / plugin-ctl / ota-ctl<br/>特权网络(Wi-Fi/DNS/代理) · 插件切换 · GitHub OTA"]
    end

    subgraph Mac["Apple Silicon Mac 本地算力伴侣 (可选, M1/M2/M3/M4)"]
        Gateway["public_gateway.py<br/>令牌鉴权模型网关"]
        Voice["voice-server (:8010 / :8011)<br/>MLX Qwen3-ASR + Qwen3-TTS 流式语音克隆"]
        Vision["vision_bridge.py + llama-server<br/>SHAKE256+HMAC 解密 + Qwen3.5-9B 视觉推理"]
    end

    Kiosk --> Client
    Client <--> Hub
    Client --> SystemCtl
    Kiosk --> Overlay
    Overlay --> Home & Music & Monitor & Tutor
    Intercom --> Admin & Tutor & Study
    Study -->|"E2EE"| Gateway --> Vision & Voice
    Hub -.->|"可选本地语音/LLM"| Gateway
```

</details>

<details>
<summary>目录与设备运行路径（600 项受管文件）</summary>

| 目录 | 设备运行路径 | 说明 |
| --- | --- | --- |
| [`device/xiaozhi-client/`](device/xiaozhi-client/) | `/opt/thinksmart/client/1.0.0-self`（`current` 软链） | 自主版语音客户端：Sherpa-ONNX 中文字词唤醒、硬件 WebRTC AEC 桥接、11 项 `self.*` 控屏工具、`:8090` 10 分区触控设置（含三源音乐折叠卡与三样式屏保）、自定义唤醒词与 18 秒「试喊检测」 |
| [`device/xiaozhi-hub/`](device/xiaozhi-hub/) | `/home/ubuntu/xiaozhi-hub-server` | 自主版语音对话中枢：原生合入 64kbps Opus、流式 TTS 首句快切、本机离线 ASR、音乐 / 天气 / 联网搜索插件与连接池复用 |
| [`device/home/`](device/home/) | `/usr/local/bin/thinksmart-home.py`（`:8095`） | 融合桌面主页与五合一工具箱：科学计算器、英语词典与 48 国际音标真人点读板、双孩大字课程表、31 币种实时汇率、全新世界时钟（实时天气 / 昼夜地图 / 时间换算）、闹钟留言与大字吃药提醒 |
| [`device/qqmusic/`](device/qqmusic/) | `/usr/local/bin/thinksmart-qqmusic.py`（`:8091`） | OpenSubsonic + 飞牛音乐（fnOS）+ SMB 共享 + 本地/U盘曲库（封面与 `.lrc` 歌词）+ QQ 音乐 HD + 76 路电台 / 听书断点续播与双层助眠白噪音 |
| [`device/monitor/`](device/monitor/) | `/usr/local/bin/thinksmart-monitor.py`（`:8092`） | 哪吒 v1 多节点自动发现监控看板（三网延迟 + `public_note` 月流量账本）+ 顶层全屏路由与灵动胶囊叠加层 `home_overlay.js` |
| [`device/tutor/`](device/tutor/) | `/usr/local/bin/thinksmart-tutor.py`（`:8096`） | 按需休眠的 AI 拍题黑板老师（闲置 20 分钟自动释放内存）：苏格拉底 4 步启发、手机真局域网 IP 扫码作业夹、高拍仪静默伴写、中英自助听写、艾宾浩斯错题本与可配置的流式 / 视觉超时 |
| [`device/admin/`](device/admin/) | `/usr/local/bin/thinksmart-admin.py`（`:8097`） | 按需休眠的统一 Web 管理后台（闲置 10 分钟自动释放内存）：大模型 / 语音 / 唤醒词 / NAS（OpenSubsonic·飞牛·SMB）/ 插件全链路管理、20 项自检、Clash 代理面板与整机备份导出恢复 |
| [`device/intercom/`](device/intercom/) | `/usr/local/bin/thinksmart-intercom.py`（`:18091`） | 前置摄像头 15fps 全双工 WebRTC AEC3 可视对讲（空闲零占用休眠）+ `/admin/`、`/tutor/`、`/study/` 内外网三通道安全门卫 |
| [`device/study/`](device/study/) | `/usr/local/bin/thinksmart-study.py`（`:8094`） | 书桌坐姿与专注陪伴守护（`SHAKE256 + HMAC` 端到端密封三连拍、零照片落盘、手机家长统计页 `/study/`） |
| [`device/kiosk/`](device/kiosk/) 与 [`device/system/`](device/system/) | `/usr/local/bin/*` + `/usr/local/sbin/*` | WebKit2GTK 全屏容器、全局防双触 `tapguard.js`、防抖软键盘、纯黑物理熄屏 `idle-blanker.py`、ALS 调光、UxPlay 1.74、`thinksmart-net-ctl`、`thinksmart-plugin-ctl`、`thinksmart_fnmusic.py`、`thinksmart_smb_music.py`、`thinksmart_ota*` 与 `thinksmart-backup` |
| [`device/prebuilt/arm64/`](device/prebuilt/arm64/) 与 [`device/configs/`](device/configs/) | `/boot/*.dtb` + `/etc/systemd/*` + NetworkManager / PipeWire | 经 SHA256 校验的前置摄像头设备树补丁、软 ISP 采集器、AirPlay 重力旋转库、蓝牙 AAC 插件、Wi-Fi 代理分发钩子与底层音频防爆音规则 |
| [`tools/`](tools/) | 开发机跨平台维护工具 | `sync_device.py`（600 项受管文件 SHA256 零漂移对比、原子备份与热同步）与 `build_baremetal_package.py`（生成全离线裸机装机包） |
| [`mac-companion/`](mac-companion/) | Apple Silicon Mac 选配算力端 | MLX 本地 Qwen3-ASR + Qwen3-TTS 多风格流式语音克隆与 Qwen3.5-9B 端到端加密伴学视觉桥接 |

</details>

### 常用命令

```bash
# 1. 开发机只读对比：仓库与设备上的 600 项受管文件
python tools/sync_device.py --host root@<设备IP> --diff

# 2. 原子备份并增量同步有变化的模块到设备，再自动运行唤醒与红线自检
python tools/sync_device.py --host root@<设备IP> --apply --verify

# 3. 设备端导出脱敏配置包 / 完整迁移备份包
sudo /usr/local/sbin/thinksmart-backup export --mode sanitized --out /tmp/ts-sanitized.tar.gz
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-full.tar.gz
```

## 常见问题

<details>
<summary>哪吒监控里监控了哪些服务器，屏幕就自动显示哪些吗？需要写死节点 ID 吗？</summary>

是的，全自动发现同步，不用写节点 ID。在管理后台填入哪吒 v1 面板域名后，屏幕会自动拉取面板里**对访客公开的所有节点**，按哪吒原有排序显示，并自动解析三网分钟级延迟和 `public_note` 里的流量周期 / 到期日。不想上屏的节点，在哪吒后台设为对游客隐藏即可。

</details>

<details>
<summary>没有 Apple Silicon Mac，这台机器能完整使用吗？日常费用高吗？</summary>

可以 **100% 完整独立运行**，Mac 伴侣只用于可选的本地语音克隆和本地视觉推理。机器上已内置离线中文唤醒（Sherpa-ONNX）、离线识别和 14 种免费 EdgeTTS 音色，只需要配置 **1 个大模型 API Key**：选用智谱 `glm-4-flash` + `glm-4v-flash` 可以做到 **0 元**；用 DeepSeek / 通义的主力模型，一般家用每月约 **1～5 元**。

</details>

<details>
<summary>在线更新或自动更新，会覆盖我的 Wi-Fi、API Key、密码或聊天记录吗？</summary>

不会。更新器内置受保护路径清单：所有用户配置、密钥、后台密码、闹钟、音乐登录态、聊天记录数据库 `chat.db` 和离线虚拟环境都在代码层面写保护，不会被覆盖或清理。新版本自检失败时，还会自动回滚到更新前的快照。

</details>

<details>
<summary>自定义唤醒词为什么限定 4～5 个常用简体汉字？有哪些限制？</summary>

离线小模型要在 2GB 内存的 ARM64 设备上长期常驻监听，4～5 个声调丰富的汉字能同时兼顾秒级命中和防误醒。

- 内置 6,764 个常用简体汉字的带调拼音字典
- 不能用英文、数字、标点；不能同字连读（如「哈哈哈哈」），也不能用高频日常口语（如「打开音乐」）
- 支持 ABAB 叠词，多音字可点选切换声调
- 最多同时启用 2 个唤醒词

</details>

<details>
<summary>在「设置 → 网络」里改 DNS 或代理填错了怎么办？会彻底失联吗？</summary>

不会。保存前可以先用「测试 DNS / 测试连通 / 测试 PAC」验证。配置由特权助手 `thinksmart-net-ctl` 应用：如果网卡激活或探测出现异常，会自动回退到修改前的 DNS / 代理快照；局域网内网地址也始终强制绕过代理直连。

</details>

<details>
<summary>为什么外接 USB 高拍仪或 U 盘有时会掉线、无法识别？</summary>

ThinkSmart View 底部 Type-C OTG 的供电能力有限，带不动有补光灯的高拍仪或高速 U 盘。**请务必通过带独立 5V / PD 供电的有源 USB Hub 连接**；系统内置的 `thinksmart-usb-host` 和 `thinksmart-usb-watchdog` 也会在拔插或异常时自动守护、自愈。

</details>

## 隐私与安全

- **仓库全量脱敏、零凭据**：仓库里不含任何真实密码、API Key、Cookie、Refresh Token、公网域名或图片元数据；所有密钥和口令哈希（`scrypt`）只在设备本地 `0600` / `0700` 目录里生成和读写
- **统一强制鉴权，外网默认关闭**：`/admin/`、`/tutor/`、`/study/` 与可视对讲全通道统一要求管理员登录（移除默认隧道免密），子服务收紧至本机回环监听，未登录严格白名单放行，改密 / 登出 / 关闭外网时 WebSocket 连接实时吊销；公网默认返回 `403`，仅管理员显式开启后放行
- **eMMC 护盘与音频保护**：全系统禁止 Python 字节码落盘（`PYTHONDONTWRITEBYTECODE=1`）、日志与缓存封顶、`zram` 调优；同步和 OTA 工具都内置 MSM8953 音频栈与通话中防打断保护

## 致谢与许可

- **致谢上游开源社区**：[`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) · [`rickx/ubuntu-thinksmart`](https://github.com/rickx/ubuntu-thinksmart) · `xiaozhi-esp32-server` · `Sherpa-ONNX` · `UxPlay`
- **开源协议**：本项目以 [GNU General Public License v3.0（GPL-3.0）](LICENSE) 开源；[`device/prebuilt/arm64/`](device/prebuilt/arm64/) 下的硬件驱动与底层二进制组件遵循各自上游的开源许可，详见 [`device/prebuilt/arm64/README.md`](device/prebuilt/arm64/README.md)

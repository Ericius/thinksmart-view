<div align="center">

# ThinkSmart View (`CD-18781Y`)

### 开源一体化 AI 语音桌面中枢 · NAS 无损曲库 · 动态黑板讲题 · 全触控网络与插件化全栈系统

[![Release](https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&color=0b7470)](https://github.com/fubin0478/thinksmart-view/releases/latest)
[![Hardware](https://img.shields.io/badge/Hardware-CD--18781Y-2a2d31)](https://github.com/fubin0478/thinksmart-view)
[![Ubuntu](https://img.shields.io/badge/Ubuntu-24.04%20ARM64-E95420)](https://github.com/justhalfbit/thinksmart-ubuntu-image)
[![License](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)

**简体中文** | [English](README_EN.md) · [配置指南](docs/USER_GUIDE.md) · [安装教程](#全新机器从零安装完整指南) · [在线更新](#版本演进与一键-ota-更新)

<p>
将闲置联想 <b>ThinkSmart View（<code>CD-18781Y</code>：APQ8053 / 2GB RAM / 8GB eMMC / 8" <code>1280×800</code> 触控屏 / TAS5782M Hi-Fi 功放 / 双数字麦 / 前置摄像头 / 重力传感器）</b><br/>
改造为独立运行的 <b>Ubuntu 24.04 + Wayland (Weston) + PipeWire</b> 全能桌面智能终端，亦可选配 <b>Apple Silicon Mac</b> 本地语音克隆与视觉伴学。
</p>

</div>

<table>
  <tr>
    <td width="50%" align="center">
      <b>融合桌面主页</b><br/>
      <img src="docs/images/v103-home-light.png" alt="融合桌面主页" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>自定义唤醒词 · 试喊检测</b><br/>
      <img src="docs/images/v103-custom-wakeword.png" alt="自定义唤醒词与试喊检测" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>设置 → 网络 · Wi-Fi / DNS / 代理</b><br/>
      <img src="docs/images/v105-wifi-network.png" alt="全新设置网络界面" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>NAS 无损曲库 · r28 大字</b><br/>
      <img src="docs/images/v103-nas-music.png" alt="NAS 无损曲库与大字界面" width="100%" />
    </td>
  </tr>
</table>

---

## 30 秒看懂怎么上车

| 你的设备当前状态 | 推荐路径 | 预计耗时 | 入口 |
| --- | --- | :---: | --- |
| **原厂未拆封 / 原厂系统新机** | EDL 刷入 `Ubuntu 24.04` 底包 + 一键部署全栈脚本 | 20～25 分钟 | [从零安装第一阶段](#第一阶段原厂新机刷入-ubuntu-2404-底包约-15-分钟) |
| **已刷好 `thinksmart-ubuntu-image`** | 直接 `git clone` 并运行 `install.sh --apply` | 2～3 分钟 | [一键全量安装](#第二阶段一键安装本仓库一体化全栈系统约-23-分钟) |
| **已在运行 `v1.0.2` ～ `v1.0.4`** | 大屏「设置 → 系统 → 检查更新 → 立即更新」原地升级 | 1～2 分钟 | [查看 OTA 升级说明](#版本演进与一键-ota-更新) |
| **老版本 `v1.0.0` / `v1.0.1`** | 先执行一次更新器过渡脚本，再在界面一键升 `v1.0.5` | 约 2 分钟 | [展开过渡升级命令](#版本演进与一键-ota-更新) |

> [!TIP]
> **零 Mac 依赖 · 0 元即可起步**：机器端已内置离线中文唤醒（`Sherpa-ONNX`）、离线语音识别与 **14 种免费 EdgeTTS 音色**。无需电脑或 Mac 伴侣即可 100% 独立使用；只需在管理后台填入 **1 个云端大模型 API Key**（如智谱免费 `glm-4-flash` / DeepSeek / 通义千问），日常即可完整体验全部功能。Apple Silicon Mac 伴侣仅用于可选的本地语音克隆与本地视觉推理。

---

## 核心能力全景

当前正式版本：**`v1.0.5`**

| 能力域 | 核心特性与工程打磨 |
| --- | --- |
| **🎙️ 原生融合小智 & 自定义唤醒** | • **三大官方预设 + 4～5 字自定义中文唤醒词**：预设 `你好小智`、`小爱同学`、`你好豆包`（不可删除兜底）；内置 `6,764` 字 GB2312 带调拼音库直连 `kws-zh`，支持**蓝色多音字点选切换声调**，自动拦截单字/同音连读/高频口语防误醒，最多同时启用 `2` 个且免重启热生效并同步网关<br/>• **18 秒隔离「试喊检测」**：跨试喊会话严格隔离输入，喊一声当场验灵敏度，不触发 LLM 对话、也不打断正在响铃的闹钟<br/>• **顶部灵动胶囊 + 11 类交互卡片**：在任意画面原地浮出天气、音乐、闹钟、计时、倒数日、留言、新闻、服务器、AI 讲题、亮度、音量卡片；内置 `11` 项 `self.*` 控屏工具、`64kbps` Opus、流式 TTS 与原生 WebRTC AEC |
| **📶 触控网络中心 & 10 分区设置 & 插件中心** | • **全新「设置 → 网络」触控中心（`v1.0.5`）**：一屏直看当前 Wi-Fi、IP、路由器网关、DNS 与代理状态，下方直出「附近 Wi-Fi」列表（刷新 / 手动添加隐藏网络 / 点选即连），并锁定横向误滑<br/>• **自定义 DNS & 系统级代理**：支持 DHCP / 手动 DNS（内置阿里、腾讯 DNSPod、114、Cloudflare/Google 预设）与实时连通探测；支持关闭 / 手动 HTTP·SOCKS5 / 自动 PAC 代理（内置本机 Clash `127.0.0.1:7890` 与旁路由预设），自动同步桌面浏览器、APT、OTA 与网关，异常自动回退不失联<br/>• **10 分区设置 + 15 项插件中心**：涵盖 `显示 / 声音 / 网络 / 小智 / 对话 / 天气 / 音乐 / 学习 / 插件中心 / 系统`；插件中心实时显示各服务内存占用，并对在线装机缺失的可选服务（如 `mihomo.service`）直接展示琥珀色 **「未安装」** 徽章，无需即一键释放内存；全界面通过 r28 视觉统一（`≥15px` 整数像素与高对比深浅自动主题） |
| **🎵 NAS 无损音乐 & QQ 音乐 & 电台** | • **NAS 私人无损曲库（OpenSubsonic / Navidrome）**：支持群晖 / Navidrome，**FLAC / WAV 原盘直出**、`206` 分段拖动、随机漫游、专辑墙排序、专辑页居中返回、红心收藏双向同步与歌词清洗<br/>• **独立「本地曲库」聚合页**：将 NAS 音乐、本机无损目录与 U 盘曲目统一收纳在音乐左侧边栏，来源一键切换<br/>• **QQ 音乐绿钻 + 76 路电台/听书 + 双层助眠声景**：扫码登录自动续期，支持日间听歌唤醒自动柔降音量（`listen_duck`） |
| **📐 AI 黑板讲题 & 四合一桌面工具箱** | • **AI 拍照讲题（推荐立式 `800×1280`）**：矢量动态黑板 + 苏格拉底分步引导 + 艾宾浩斯错题本；手机扫码传图智能优选真实物理局域网 IP（跨网段可用、过滤 TUN 网卡）；支持管理后台或 `prefs.json` 自定义超时，拍题默认放宽至 `60s` 首字节 / `110s` 首段正文 / `240s` 总超时并支持慢视觉预填充自动联动；外接高拍仪支持停笔静默伴写、错因标红与中英自助听写<br/>• **四合一桌面工具箱 + 大字吃药提醒**：**科学计算器**（根式/分数精确化简 + 历史纸带）、**初高中英语词典**（含 **48 国际音标真人点读板** + 132 组不规则动词 + 生词本）、**双孩大字课程表**（自动高亮明日课程）、**全球 31 币种实时汇率**与主页吃药响铃打卡 |
| **📹 家庭可视对讲 & 哪吒探针自动同步** | • **全双工可视对讲（`:18091`）**：基于前置 `S5KC505A` 摄像头 `15fps` 视频通话，空闲 `0%` 占用休眠；接入 **WebRTC AEC3 回声消除** 并修复通话权限，清晰不啸叫<br/>• **哪吒服务器监控自动发现**：后台填入哪吒 v1 面板域名后自动拉取全部公开节点、三网分钟延迟与 `public_note` 月流量账期/续费提醒 |
| **🔄 一键 OTA 更新 & 统一管理后台** | • **GitHub 正式版一键 OTA**：仅追踪 GitHub Stable Release，支持 `03:30` 空闲自动更新（播放/通话/专注时跳过）、预检校验与自检失败自动回滚；代码级保护绝不覆盖用户密钥、密码、Wi-Fi、唤醒词、`chat.db` 与 `.venv`<br/>• **统一 Web 管理后台（`:18091/admin/`）**：初始 **`admin/admin`**，公网默认 **`外网:关`** 返回 `403`；内置 `20` 项健康自检与整机脱敏/完整备份导出恢复 |

---

## 实机成品界面画廊

### A. 灵动胶囊 · 自定义 DNS · 插件中心与 `v1.0.5` 一键 OTA

<table>
  <tr>
    <td width="50%" align="center">
      <b>灵动胶囊与富媒体卡片</b><br/>
      <img src="docs/images/fusion-voice-capsule.png" alt="灵动胶囊与富媒体卡片" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>自定义 DNS 预设与探测</b><br/>
      <img src="docs/images/v105-dns-config.png" alt="自定义DNS预设与探测" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <b>插件中心 15 项开关与内存</b><br/>
      <img src="docs/images/v103-plugins-center.png" alt="插件中心开关与内存管理" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>系统 v1.0.5 一键在线更新</b><br/>
      <img src="docs/images/v105-ota-system.png" alt="系统版本与GitHub在线更新v105" width="100%" />
    </td>
  </tr>
</table>

<details>
<summary>点击展开：深色融合主页、声音/AirPlay 设置与天气拼音搜城</summary>

<table>
  <tr>
    <td width="33.33%" align="center">
      <b>深色融合主页</b><br/>
      <img src="docs/images/fusion-home-landscape.png" alt="深色融合主页" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>声音与 AirPlay 设置</b><br/>
      <img src="docs/images/settings-9sec-sound.png" alt="声音与投屏设置" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>天气拼音搜城</b><br/>
      <img src="docs/images/settings-weather-search.png" alt="天气拼音搜城" width="100%" />
    </td>
  </tr>
</table>

</details>

### B. AI 拍题黑板老师 & 四合一桌面工具箱

<table>
  <tr>
    <td width="50%" align="center">
      <b>手机扫码传图（真局域网 IP）</b><br/>
      <img src="docs/images/v103-tutor-qr-light.png" alt="AI讲题手机扫码传图" width="100%" />
    </td>
    <td width="50%" align="center">
      <b>横版动态电子黑板</b><br/>
      <img src="docs/images/tutor-landscape-blackboard.png" alt="横版电子黑板" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33.33%" align="center">
      <b>英语词典与 48 音标</b><br/>
      <img src="docs/images/toolbox-dict.png" alt="英语词典与触控大键盘" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>科学计算器</b><br/>
      <img src="docs/images/toolbox-calc.png" alt="科学计算器" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>31 币种实时汇率</b><br/>
      <img src="docs/images/toolbox-fx.png" alt="全球31币种实时汇率" width="100%" />
    </td>
  </tr>
</table>

<details>
<summary>点击展开：立式竖屏视图（<code>800×1280</code> 动态黑板 · 高拍仪伴写 · 竖屏主页 · 词典键盘）</summary>

<table>
  <tr>
    <td width="25%" align="center">
      <b>立式动态黑板</b><br/>
      <img src="docs/images/tutor-portrait-blackboard.png" alt="竖版动态电子黑板" width="100%" />
    </td>
    <td width="25%" align="center">
      <b>高拍仪静默伴写</b><br/>
      <img src="docs/images/tutor-doccam-cowrite.png" alt="高拍仪静默伴写" width="100%" />
    </td>
    <td width="25%" align="center">
      <b>立式桌面主页</b><br/>
      <img src="docs/images/fusion-home-portrait.png" alt="立式竖屏主页" width="100%" />
    </td>
    <td width="25%" align="center">
      <b>立式词典键盘</b><br/>
      <img src="docs/images/toolbox-portrait-dict.png" alt="立式竖屏词典" width="100%" />
    </td>
  </tr>
</table>

> 工具箱支持深浅双主题与小智语音直达（如：「你好小智，查一下英语单词 perseverance」「打开生词本」「美金汇率换算」）。

</details>

### C. 统一管理后台（`:18091/admin/`）· 音乐电台 · 专注声景 · 哪吒探针

<table>
  <tr>
    <td width="33.33%" align="center">
      <b>大模型总控与外网门控</b><br/>
      <img src="docs/images/admin-settings-llm.png" alt="管理后台大模型总控" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>AI 讲题 3 档模型</b><br/>
      <img src="docs/images/admin-settings-tutor.png" alt="AI讲题独立模型配置" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>EdgeTTS 与离线识别</b><br/>
      <img src="docs/images/admin-settings-voice.png" alt="语音合成与离线识别" width="100%" />
    </td>
  </tr>
</table>

<table>
  <tr>
    <td width="33.33%" align="center">
      <b>QQ 音乐与 76 路电台</b><br/>
      <img src="docs/images/music-radio.jpg" alt="QQ音乐与高清电台" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>专注计时与助眠声景</b><br/>
      <img src="docs/images/focus-soundscape.jpg" alt="专注计时与自然声景" width="100%" />
    </td>
    <td width="33.33%" align="center">
      <b>哪吒服务器监控看板</b><br/>
      <img src="docs/images/server-monitor.jpg" alt="服务器实时监控看板" width="100%" />
    </td>
  </tr>
</table>

---

## 版本演进与一键 OTA 更新

| 版本 | 发布重点 | 升级方式 |
| --- | --- | --- |
| **`v1.0.5`** | 全新「设置 → 网络」触控中心（Wi-Fi 状态卡片、阿里/腾讯/114/Cloudflare DNS 一键预设与探测、HTTP/SOCKS5/PAC 代理与断网自动回退）；AI 拍题慢首字节/预填充超时联动；插件中心直显「未安装」徽章；NAS 专辑「← 返回专辑」按钮居中；试喊输入隔离与 OTA 恢复/预检加固 | `v1.0.2`～`v1.0.4` 直接在界面点击升级 |
| **`v1.0.4`** | 社区反馈闭环修复：`data/.config.example.yaml` 正式纳入仓库与 `install.sh` 兜底（`#5`）；插件中心兼容在线装机缺失可选单元（`PR #10`）；停用监控后后台调光直连 `:8090` 跳过 `:8092`（`#8`）；AI 讲题支持自定义流式/视觉超时（`#9`）；试喊检测与 OTA 提交校验加固 | `v1.0.2`/`v1.0.3` 直接在界面点击升级 |
| **`v1.0.3`** | 自定义 4～5 字中文唤醒词（多音字切换、防误醒、18 秒试喊检测）与三大预设焕新；家庭对讲 WebRTC AEC3 回声消除；AI 讲题真局域网 IP 扫码；全界面 r28 大字与对比度统一；OTA 夜间更新与校验加固 | `v1.0.2` 直接在界面点击升级 |
| **`v1.0.2`** | NAS 音乐（OpenSubsonic / Navidrome）+「本地曲库」聚合页；全页软键盘防抖；OTA 防覆盖保护、紧急回滚与插件中心加固 | `v1.0.0`/`v1.0.1` 需执行下方一次性过渡命令 |
| **`v1.0.1`** | 集成 GitHub 稳定版 OTA 在线更新与回滚机制、AI 讲题与插件中心增强 | — |
| **`v1.0.0`** | 全栈原生融合首发版（语音双核心收编、灵动胶囊、工具箱、AI 黑板讲题、Mac 伴侣） | — |

> [!NOTE]
> **`v1.0.2` 及以上版本升级**：直接在设备大屏 **「设置 → 系统 → 检查更新 → 立即更新」**（或在统一后台「系统与设备」页面点击检查并安装），全程约 1～2 分钟，自动平滑重启且**完整保留 API Key、Wi-Fi、唤醒词、闹钟与聊天记录**。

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

## 全新机器从零安装完整指南

> [!IMPORTANT]
> **机型严格核对**：本系统**仅支持 Lenovo ThinkSmart View `CD-18781Y`**（高通 `APQ8053`，8 英寸触控屏，机身背面/底部铭牌印有 `CD-18781Y`）。不支持 ThinkSmart View Plus 或其他型号。机器无电源键，插电即开机。

整套新机安装分为 **「第一阶段：刷入 Ubuntu 24.04 底包」** 与 **「第二阶段：一键安装本仓库全栈系统」** 两步，全程约 **20～25 分钟**。

### 第一阶段：原厂新机刷入 Ubuntu 24.04 底包（约 15 分钟）

> [!TIP]
> 若您的机器**已经刷过** [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) 且能连 Wi-Fi SSH 登录，请**直接跳到「[第二阶段](#第二阶段一键安装本仓库一体化全栈系统约-23-分钟)」**！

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
2. **登录统一网页管理后台（`http://<设备局域网IP>:18091/admin/`）**（可在屏幕「设置 → 系统」查看设备 IP，或在「设置 → 小智 → 接口密钥、人设与联网搜索」点击「看地址」扫码打开）：
   - 初始账号 **`admin`**、初始密码 **`admin`**（登录后建议在右上角立刻改密，或执行 `printf 'admin:新密码\n' | sudo /usr/local/sbin/thinksmart-set-admin-password`）。
   - 在 **「大模型」** 卡片填入任意一家云端大模型 API Key（如智谱免费 `glm-4-flash`、DeepSeek、阿里云百炼 `qwen-flash` 等）即可立即开口对话；更多分项配置与选型见 **[📘 安装后配置与大模型选型指南](docs/USER_GUIDE.md)**。

> [!WARNING]
> **外接 USB 硬件供电与多机注意事项**：AI 讲题推荐 **竖版立式（`800×1280`）** 摆放；外接 **USB 高拍仪**或 **U 盘**时务必通过**带独立 5V/PD 外接电源的有源 USB Hub** 连接（内置 `thinksmart-usb-host` 与 `thinksmart-usb-watchdog` 自动守护）；多台设备同时在线时，请停用或区分第二台的公网对讲隧道端口。

---

## 系统架构与模块矩阵

<details>
<summary>点击展开：系统交互架构图（Mermaid）与全栈 <code>525</code> 项受管文件对照表</summary>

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
        Intercom["thinksmart-intercom (:18091)<br/>WebRTC AEC3 可视对讲 + /admin/ /tutor/ /study/ 安全门卫"]
        Tutor["thinksmart-tutor (:8096 常驻)<br/>AI 黑板微课 / 手机真IP扫码传图 / 高拍仪伴写 / 中英听写"]
        Admin["thinksmart-admin (:8097 常驻)<br/>统一后台 / 20 项自检 / NAS与插件管理 / 整机备份恢复"]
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

| 目录 | 设备运行路径 | 说明 |
| --- | --- | --- |
| [`device/xiaozhi-client/`](device/xiaozhi-client/) | `/opt/thinksmart/client/1.0.0-self` (`current` 软链) | 自主版语音客户端：Sherpa-ONNX 中文字词唤醒、硬件 WebRTC AEC 桥接、11 项 `self.*` 控屏工具、`:8090` 10 分区触控设置（含 Wi-Fi / DNS / 代理）、自定义唤醒词与 18 秒「试喊检测」 |
| [`device/xiaozhi-hub/`](device/xiaozhi-hub/) | `/home/ubuntu/xiaozhi-hub-server` | 自主版语音对话中枢：原生合入 `64kbps` Opus、流式 TTS 首句快切、本机离线 ASR、音乐/天气/联网搜索插件与连接池复用 |
| [`device/home/`](device/home/) | `/usr/local/bin/thinksmart-home.py` (`:8095`) | 融合桌面主页与四合一工具箱：科学计算器、英语词典与 48 国际音标真人点读板、双孩大字课程表、31 币种实时汇率、闹钟留言与大字吃药提醒、多城天气、日历与倒数日 |
| [`device/qqmusic/`](device/qqmusic/) | `/usr/local/bin/thinksmart-qqmusic.py` (`:8091`) | NAS 无损音乐（OpenSubsonic / Navidrome）+ QQ 音乐 HD（扫码绿钻自动续期）+「本地曲库」聚合页、76 路电台/听书断点续播与双层助眠白噪音 |
| [`device/monitor/`](device/monitor/) | `/usr/local/bin/thinksmart-monitor.py` (`:8092`) | 哪吒 v1 多节点自动发现监控看板（三网延迟 + `public_note` 月流量账本）+ 顶层全屏路由与灵动胶囊叠加层 `home_overlay.js` |
| [`device/tutor/`](device/tutor/) | `/usr/local/bin/thinksmart-tutor.py` (`:8096`) | 常驻内存 AI 拍题黑板老师：苏格拉底 4 步启发、手机真局域网 IP 扫码作业夹、高拍仪静默伴写、中英自助听写、艾宾浩斯错题本与可配置流式/视觉超时 |
| [`device/admin/`](device/admin/) | `/usr/local/bin/thinksmart-admin.py` (`:8097`) | 常驻内存统一 Web 管理后台：大模型/语音/唤醒词/NAS/插件全链路管理、20 项自检、Clash 代理面板与整机备份导出恢复 |
| [`device/intercom/`](device/intercom/) | `/usr/local/bin/thinksmart-intercom.py` (`:18091`) | 前置摄像头 `15fps` 全双工 WebRTC AEC3 可视对讲（空闲零占用休眠）+ `/admin/`、`/tutor/`、`/study/` 内外网三通道安全门卫 |
| [`device/study/`](device/study/) | `/usr/local/bin/thinksmart-study.py` (`:8094`) | 书桌坐姿与专注陪伴守护（`SHAKE256 + HMAC` 端到端密封三连拍、零照片落盘、手机家长统计页 `/study/`） |
| [`device/kiosk/`](device/kiosk/) & [`device/system/`](device/system/) | `/usr/local/bin/*` + `/usr/local/sbin/*` | WebKit2GTK 全屏容器、防抖软键盘、ALS 环境光调光、`UxPlay 1.74` 投屏、USB 看门狗、`thinksmart-net-ctl`（Wi-Fi/DNS/代理）、`thinksmart-plugin-ctl`、`thinksmart_wakeword*`、`thinksmart_ota*` 与 `thinksmart-backup` |
| [`device/prebuilt/arm64/`](device/prebuilt/arm64/) & [`device/configs/`](device/configs/) | `/boot/*.dtb` + `/etc/systemd/*` + NetworkManager / PipeWire | 经 SHA256 校验的前置摄像头设备树补丁、软 ISP 采集器、AirPlay 重力旋转库、蓝牙 AAC 插件、Wi-Fi 代理分发钩子与底层音频防爆音规则 |
| [`tools/`](tools/) | 开发机跨平台维护工具 | `sync_device.py`（`525` 项受管文件 SHA256 零漂移对比、原子备份与热同步）与 `build_baremetal_package.py`（生成全离线裸机装机包） |
| [`mac-companion/`](mac-companion/) | Apple Silicon Mac 选配算力端 | `MLX` 本地 `Qwen3-ASR` + `Qwen3-TTS` 多风格流式语音克隆与 `Qwen3.5-9B` 端到端加密伴学视觉桥接 |

### 日常开发同步与整机备份命令速查

```bash
# 1. 开发机只读对比主仓库与设备线上 525 项受管文件差异
python tools/sync_device.py --host root@<设备IP> --diff

# 2. 原子备份并增量热同步有变更模块至真机 + 自动运行唤醒与红线自检
python tools/sync_device.py --host root@<设备IP> --apply --verify

# 3. 设备端导出脱敏配置包 / 完整迁移备份包
sudo /usr/local/sbin/thinksmart-backup export --mode sanitized --out /tmp/ts-sanitized.tar.gz
sudo /usr/local/sbin/thinksmart-backup export --mode full --out /tmp/ts-full.tar.gz
```

</details>

---

## 常见问题 FAQ

<details>
<summary>点击展开 6 个最常问问题解答（哪吒同步、零成本使用、OTA 安全、唤醒词规则、DNS/代理防失联、USB Hub）</summary>

1. **哪吒监控是不是监控了哪些服务器，大屏就自动展示哪些？需要写死节点 ID 吗？**
   - 是的，完全自动发现同步。在统一后台填入你的哪吒 v1 面板域名后，大屏会自动拉取面板里**对访客公开的所有节点**，按哪吒原有排序展示并自动解析三网分钟延迟与 `public_note` 中的流量周期/到期日；若有节点不想上屏，在哪吒后台设为对游客隐藏即可。
2. **没有 Apple Silicon Mac 伴侣，这台机器能完整使用吗？日常成本高吗？**
   - 可以 **100% 完整独立运行**（Mac 伴侣仅用于可选本地语音克隆和本地视觉推理）。机器端已内置离线中文唤醒（Sherpa-ONNX）、离线识别与 14 种免费 EdgeTTS 音色；只需要配置 **1 个大模型 API Key**，选用智谱 `glm-4-flash` + `glm-4v-flash` 可做到 **0 元成本**，使用 DeepSeek / 通义主力模型一般家用每月约 **1～5 元**。
3. **点击 OTA 在线更新或自动更新，会不会覆盖我的 Wi-Fi、API Key、密码或聊天记录？**
   - 不会。OTA 更新器内置受保护路径清单，所有用户配置、密钥、后台密码、闹钟、音乐登录态、聊天记录数据库 `chat.db` 与离线虚拟环境都在代码级受到写保护，绝不会被覆盖或清理；若新版本自检失败还会自动回滚到更新前快照。
4. **自定义唤醒词为什么限定 4～5 个常用简体汉字？有什么限制？**
   - 离线小模型在 2GB ARM64 设备上长期常驻监听，4～5 个汉字且声调丰富时能兼顾秒级命中率与防误醒。系统内置 `6,764` 个常用简体汉字的带调拼音字典，禁止英文/数字/标点、禁止同字连读（如「哈哈哈哈」）和高频日常口语（如「打开音乐」），支持 **ABAB 叠词**和**多音字点选切换声调**，最多同时启用 `2` 个唤醒词。
5. **在屏幕「设置 → 网络」里改 DNS 或配代理如果填错了怎么办？会彻底失联吗？**
   - 不会。保存前可使用 **「测试 DNS / 测试连通 / 测试 PAC」** 先行验证；通过特权助手 `thinksmart-net-ctl` 应用配置时，若网卡激活或探测异常会自动回退到修改前的 DNS / 代理快照，局域网内网地址也始终强制绕过代理直连。
6. **为什么外接 USB 高拍仪或 U 盘有时会掉线或无法识别？**
   - ThinkSmart View 底部 Type-C OTG 供电能力有限，无法直接驱动带补光灯的高拍仪或高速 U 盘。**请务必通过带独立 5V/PD 外接电源的有源 USB Hub 连接**；系统内建的 `thinksmart-usb-host` 与 `thinksmart-usb-watchdog` 也会在拔插或异常时自动守护自愈。

</details>

---

## 隐私安全 · 致谢与开源许可

- **仓库全量脱敏与零凭据**：仓库不含任何真实密码、API Key、Cookie、Refresh Token、公网域名或图片元数据；所有密钥与口令哈希（`scrypt`）仅在设备本地 `0600`/`0700` 目录内生成与读写。
- **内网优先 + `外网:关` 显式门控**：`/admin/`、`/tutor/`、`/study/` 默认对公网严格返回 `403`，仅限家庭局域网或管理员在后台显式授权开启后放行。
- **eMMC 护盘与音频保护**：全系统禁止 Python 字节码落盘（`PYTHONDONTWRITEBYTECODE=1`）、日志缓存封顶、`zram` 调优，同步与 OTA 工具均内置 MSM8953 音频栈与活跃通话防打断保护。
- **致谢上游开源社区**：[`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image) · [`rickx/ubuntu-thinksmart`](https://github.com/rickx/ubuntu-thinksmart) · `xiaozhi-esp32-server` · `Sherpa-ONNX` · `UxPlay`
- **开源协议**：本项目按 [GNU General Public License v3.0 (GPL-3.0)](LICENSE) 协议开源（[`device/prebuilt/arm64/`](device/prebuilt/arm64/) 下的硬件驱动与底层二进制组件遵循各自上游开源许可，详见 [`device/prebuilt/arm64/README.md`](device/prebuilt/arm64/README.md)）。

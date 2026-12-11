<p align="center">
  <img src="docs/images/cover.webp" alt="木桌上的 ThinkSmart View，屏幕上是世界时钟，旁边放着耳机和笔" width="100%">
</p>

<h1 align="center">ThinkSmart View</h1>

<p align="center">
  <b>把闲置的联想 ThinkSmart View，变成家里的 AI 语音桌面屏</b><br>
  语音助手 · 天气日历 · 无损音乐 · AI 讲题 · 世界时钟
</p>

<p align="center">
  <a href="https://github.com/fubin0478/thinksmart-view/releases/latest"><img src="https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&label=%E6%9C%80%E6%96%B0%E7%89%88%E6%9C%AC&color=0b7470" alt="最新版本"></a>
  <a href="#安装教程"><img src="https://img.shields.io/badge/%E9%80%82%E7%94%A8%E6%9C%BA%E5%9E%8B-CD--18781Y-2a2d31" alt="适用机型 CD-18781Y"></a>
  <a href="https://github.com/justhalfbit/thinksmart-ubuntu-image"><img src="https://img.shields.io/badge/Ubuntu-24.04%20ARM64-E95420" alt="Ubuntu 24.04 ARM64"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-blue" alt="GPL-3.0"></a>
</p>

<p align="center">
  <b>简体中文</b> · <a href="README_EN.md">English</a><br>
  <a href="#主要功能">主要功能</a>&nbsp;· <a href="#v11-新功能">新功能</a>&nbsp;· <a href="#安装教程">安装教程</a>&nbsp;· <a href="docs/USER_GUIDE.md">配置指南</a>&nbsp;· <a href="https://github.com/fubin0478/thinksmart-view/releases">更新日志</a>&nbsp;· <a href="#常见问题">常见问题</a>
</p>

ThinkSmart View 原本是联想的办公会议屏。装上这套系统，它就是一台独立的家庭桌面屏：说话能用，点屏幕也能用，横放竖放都合适。

- **插电就能用**：唤醒和语音识别都在设备上完成，不用另外开一台电脑
- **可以不花钱**：只需要填一个大模型 API Key，智谱的 `glm-4-flash` 就是免费的
- **资料留在家里**：聊天记录、留言和密钥都存在设备上，管理后台默认只能在家里打开
- **升级很省心**：新版本在屏幕上点一下就能装，自检没通过会自动退回上一版

<sub>最上面是设计示意图，下面都是真实界面，里面的人名、歌曲和服务器是演示内容。</sub>

## 主要功能

### 语音助手

说一声「你好小智」，就能聊天、查天气、放歌、定闹钟、调屏幕。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/voice-dark.webp">
    <img src="docs/images/voice-light.webp" alt="语音助手：回答天气问题时，屏幕顶部浮出天气卡片" width="100%">
  </picture>
</p>

- 唤醒词可以自己起：除了「你好小智」「小爱同学」「你好豆包」，还能加 4～5 个字的名字，在屏幕上试喊一声就知道灵不灵
- 回答时，屏幕顶部会浮出天气、音乐、闹钟、留言等 11 种卡片，在哪个页面都能看到
- 时间、农历、天气、闹钟、音量、设备状态由设备直接回答，不经过大模型，也不花钱
- 14 种免费音色可选，大模型可以随时换

### 桌面主页

时间、天气、日历、正在放的歌和家人的留言，都在一页上。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.webp">
    <img src="docs/images/home-light.webp" alt="桌面主页：横屏和竖屏两种排版" width="100%">
  </picture>
</p>

- 实时天气、三天预报和空气质量，日出日落用一条弧线画出来
- 日历带农历、节气、法定节假日和调休，家人生日会倒数
- 竖起来放，画面会自动转成竖版排版

### 音乐

NAS 里的无损音乐、QQ 音乐和电台，都在一个播放器里。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/music-dark.webp">
    <img src="docs/images/music-light.webp" alt="音乐：飞牛音乐曲库和歌词" width="100%">
  </picture>
</p>

- 私有曲库支持 OpenSubsonic / Navidrome、飞牛音乐和 SMB 共享文件夹，可以同时开着用
- 本机和 U 盘里的歌会自动认出歌名、封面和 `.lrc` 歌词
- QQ 音乐扫码登录，绿钻能听无损；另外还有 76 路电台和听书
- 可以用 AirPlay 投屏，也可以当蓝牙音箱

### AI 讲题

拍一道题，它会像老师一样画图、一步步提问，带着孩子自己想出来，而不是直接给答案。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/tutor-dark.webp">
    <img src="docs/images/tutor-light.webp" alt="AI 讲题：在黑板上画出梯形的高，再分步提问" width="100%">
  </picture>
</p>

- 手机扫码传作业照片，或者在书桌上接一台高拍仪
- 接上高拍仪后，写作业时它安静地看着，停笔几秒就检查整页，标出错在哪一步
- 做错的题自动收进错题本，到时间提醒复习
- 中英文听写：拍一张单词表就能开始，写完拍照批改

### 工具箱

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/toolbox-dark.webp">
    <img src="docs/images/toolbox-light.webp" alt="工具箱：科学计算器、英语词典、课程表和汇率换算" width="100%">
  </picture>
</p>

- **科学计算器**：根号和分数给出精确结果，算过的都有记录
- **英语词典**：初高中词汇、48 个音标点读、132 个不规则动词和生词本
- **课程表**：两个孩子各一张，自动突出下一个上课日
- **汇率换算**：输入一个数，31 种货币同时换算

### 留言和提醒

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/family-dark.webp">
    <img src="docs/images/family-light.webp" alt="留言板和吃药提醒" width="100%">
  </picture>
</p>

- **留言板**：家人用手机发文字或语音，屏幕上马上看到，也能在屏幕上录音回复
- **吃药提醒**：设好饭前饭后和时间，到点像闹钟一样响，吃完点一下打卡
- **闹钟和倒数日**：闹钟会跟着法定节假日和调休走，生日和旅行提前倒数
- **视频通话**：手机打开网页，就能和家里的屏幕通话

### 专注和睡眠

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/focus-dark.webp">
    <img src="docs/images/focus-light.webp" alt="专注计时和睡眠声音" width="100%">
  </picture>
</p>

- **专注**：番茄钟或正向计时，配雨声、海浪、柴火等 12 种环境声，两种可以叠在一起
- **睡眠**：到时间声音慢慢变小，早上再用慢慢变亮的屏幕和渐强的声音叫醒你
- **学习陪伴**（可选）：用摄像头看坐姿和专注度，走神了轻轻提醒

### 服务器和插件

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/manage-dark.webp">
    <img src="docs/images/manage-light.webp" alt="服务器看板和插件中心" width="100%">
  </picture>
</p>

- **服务器看板**：填上哪吒 v1 面板的地址，自动列出所有服务器的负载、流量、到期时间和三网延迟
- **插件中心**：每个后台服务占多少内存都看得到，不用的直接关掉
- **网页后台**：用手机或电脑管理大模型、音色、曲库和备份，内置 20 项健康自检

## v1.1 新功能

### 世界时钟

各地几点、天气怎么样、现在方不方便联系，一屏就能看清。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/worldclock-dark.webp">
    <img src="docs/images/worldclock-light.webp" alt="世界时钟：横屏的城市卡片和竖屏的昼夜地图" width="100%">
  </picture>
</p>

- 每个城市一张大字卡片：时间、实时天气、日出日落、夏令时，还会提示「适合联系」或「睡觉时间」
- 拖动下面的时间条，前后 12 小时随便换算，所有城市一起变
- 昼夜地图直接看出哪里是白天、哪里是黑夜
- 内置 76 个城市，中文、拼音、英文都能搜

### 时钟屏保

放着不用的时候，它就是一台好看的桌面钟。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/screensaver-dark.webp">
    <img src="docs/images/screensaver-light.webp" alt="时钟屏保：横屏的翻页时钟和竖屏的大时钟" width="100%">
  </picture>
</p>

- 大时钟、翻页时钟、纯黑三种样式，左右滑动就能换，横放竖放各有一套排版
- 「纯黑」会把屏幕背光彻底关掉，夜里一点光都没有
- 1～10 分钟没人操作就自动进入，点一下只退出屏保，不会误点到下面的按钮

### 还有这些

- **飞牛音乐和 SMB 共享**：和原来的 NAS 曲库放在一起，随时切换（[音乐](#音乐)）
- **常用问题秒答**：时间、天气、闹钟这类问题由设备直接回答，不等大模型（[语音助手](#语音助手)）
- **在屏幕上设置网络**：连 Wi-Fi、改 DNS、设代理都不用电脑，填错了会自动恢复
- **在线更新**：「设置 → 系统」点一下就升级，也可以让它凌晨自动更新
- **插件中心**：16 个开关，用不到的功能关掉就能省内存（[服务器和插件](#服务器和插件)）

想知道它是怎么做出来的，可以看[架构与开发](docs/ARCHITECTURE.md)。

## 安装教程

> [!IMPORTANT]
> 只支持联想 ThinkSmart View **`CD-18781Y`**（2GB 内存、8GB 存储，型号印在机身背面或底部），不支持 ThinkSmart View Plus 和其他型号。

先看看你的机器是哪种情况：

- **还是原厂系统**：先照着[完整安装教程](docs/INSTALL.md)，用电脑刷入 Ubuntu 24.04（约 15 分钟），再执行下面的安装命令
- **已经刷好 [`thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image)**：直接执行下面的安装命令（2～3 分钟）
- **已经装过这套系统**：在屏幕上点「设置 → 系统 → 检查更新 → 立即更新」（1～2 分钟）

用 SSH 登录设备，依次执行：

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # 先检查，不改动任何东西
sudo bash device/install.sh --apply     # 一键安装全部功能
sudo reboot                             # 重启后生效
```

重启后，用手机或电脑打开 `http://<设备IP>:18091/admin/`：

1. 用初始账号 **`admin`**、密码 **`admin`** 登录，并马上改掉密码
2. 在「设置 → 大模型」里填一个 API Key
3. 对着屏幕说「你好小智」

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/web-admin-dark.webp">
    <img src="docs/images/web-admin-light.webp" alt="网页后台：电脑和手机上的大模型设置页" width="100%">
  </picture>
</p>

设备 IP 在屏幕的「设置 → 系统」里能看到。天气、音乐、讲题等功能要准备什么，见[配置指南](docs/USER_GUIDE.md)。

> [!TIP]
> 高拍仪和 U 盘要接在**自带电源的 USB Hub** 上。设备底部的接口供电不够，直接插容易掉线。

## 文档

- [完整安装教程](docs/INSTALL.md)：备份原厂固件、刷入 Ubuntu、离线安装包、换机恢复
- [配置指南](docs/USER_GUIDE.md)：要准备哪些账号、大模型怎么选、曲库和唤醒词怎么设
- [架构与开发](docs/ARCHITECTURE.md)：系统架构图、代码目录、各功能的技术细节、常用命令
- [更新日志](https://github.com/fubin0478/thinksmart-view/releases)：每个版本改了什么

## 常见问题

<details>
<summary><b>没有 Mac 也能用吗？每个月要花多少钱？</b></summary>

能用，功能是完整的。Mac 只用来做本地语音克隆和本地看图，属于可选项。

日常只需要一个大模型 API Key：用智谱的 `glm-4-flash` 和 `glm-4v-flash` 可以做到 0 元；用 DeepSeek 或通义千问，一般家庭每月大约 1～5 元。

</details>

<details>
<summary><b>在线更新会不会覆盖我的设置和聊天记录？</b></summary>

不会。Wi-Fi、API Key、密码、唤醒词、闹钟、音乐登录和聊天记录都受保护，更新时不会覆盖也不会删除。新版本自检没通过，还会自动退回更新前的版本。

</details>

<details>
<summary><b>自己起的唤醒词有什么要求？</b></summary>

- 4～5 个常用的简体汉字，不能用英文、数字和标点
- 不能是同一个字连着念（哈哈哈哈），也不能是平时常说的话（打开音乐），不然容易误唤醒
- 多音字可以点一下换读音
- 最多保存 5 个，同时启用 2 个

这样限制，是为了在 2GB 内存的设备上既叫得灵，又不会乱响应。

</details>

<details>
<summary><b>DNS 或代理填错了，会不会连不上设备？</b></summary>

不会。保存前可以先测试；保存后如果网络不通，会自动恢复成原来的设置。家里局域网的地址始终直连，不走代理。

</details>

<details>
<summary><b>服务器看板要一台台手动添加吗？</b></summary>

不用。在网页后台填上哪吒 v1 面板的地址，面板里对访客公开的服务器都会自动出现。不想显示的，在哪吒后台设为对访客隐藏就行。

</details>

<details>
<summary><b>高拍仪或 U 盘为什么会掉线？</b></summary>

设备底部的 Type-C 口供电有限，带不动有补光灯的高拍仪和高速 U 盘。请换成自带 5V 或 PD 电源的 USB Hub。

</details>

## 隐私与安全

- **仓库里没有任何密码和密钥**：它们只在你的设备上生成和保存
- **后台必须登录，外网默认关闭**：通话、讲题和后台共用一个管理员账号；从外面访问默认会被拒绝，要你亲手打开；改密码后，已登录的网页会立刻失效
- **哪些内容会离开设备**：默认设置下，语音识别在设备上完成；对话文字会发给你自己选的大模型，朗读使用微软 EdgeTTS

## 致谢与许可

- **上游项目**：[`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image)、[`rickx/ubuntu-thinksmart`](https://github.com/rickx/ubuntu-thinksmart)、[`xiaozhi-esp32-server`](https://github.com/xinnan-tech/xiaozhi-esp32-server)、[`Sherpa-ONNX`](https://github.com/k2-fsa/sherpa-onnx)、[`UxPlay`](https://github.com/FDH2/UxPlay)
- **贡献者**：[swizardlv](https://github.com/swizardlv) 带来了世界时钟、飞牛音乐和 SMB 共享的最初版本，[linysky](https://github.com/linysky) 找到并修复了插件中心和在线更新的问题，[khao1110](https://github.com/khao1110) 提了很多有用的建议
- **开源协议**：[GPL-3.0](LICENSE)。[`device/prebuilt/arm64/`](device/prebuilt/arm64/) 里的驱动和底层组件按各自上游的许可分发，见[说明](device/prebuilt/arm64/README.md)

觉得有用的话，欢迎点个 Star；遇到问题请到 [Issues](https://github.com/fubin0478/thinksmart-view/issues) 告诉我们。

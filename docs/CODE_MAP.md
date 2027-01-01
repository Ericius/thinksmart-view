# ThinkSmart View 核心文件与模块分区索引（CODE_MAP）

> **用途**：帮助开发者与 AI 在修改大文件前**直接定位模块所在文件与大致行号区间**，避免全文盲搜、降低多任务并发修改冲突。  
> **维护约定**：行号为近期基准快照（±几十行浮动属正常，请以标注的锚点函数/注释名精确定位）；新增独立模块时请同步补入本索引。

---

## 1. 服务、端口与安装路径全景

| 服务 / 进程 | 端口 | 源码路径（`device/` 下） | 设备端安装路径 | 职责概要 |
| :--- | :--- | :--- | :--- | :--- |
| `thinksmart-client` | `127.0.0.1:8090` | `xiaozhi-client/thinksmart_client/` | `/opt/thinksmart/client/current/` | 语音唤醒/KWS、音频采集、蓝牙/无线麦遥控器、Muse 钩子、大屏外层壳 |
| `thinksmart-qqmusic` | `127.0.0.1:8091` | `qqmusic/thinksmart-qqmusic.py` + `qqmusic/web/` | `/usr/local/bin/` + `/usr/local/share/thinksmart-qqmusic/` | QQ 音乐、本地/U盘/NAS/飞牛/Subsonic 曲库、网络电台、白噪音助眠、频谱 SSE |
| `thinksmart-monitor` | `127.0.0.1:8092` | `monitor/thinksmart-monitor.py` + `monitor/web/` | `/usr/local/bin/` + `/usr/local/share/thinksmart-monitor/` | 哪吒探针服务器监控 + `home_overlay.js` 大屏顶层外壳/屏保/通知/转屏 |
| `thinksmart-study` | `127.0.0.1:8094` | `study/thinksmart-study.py` | `/usr/local/bin/` | 学习陪伴视觉（坐姿/专注/离线 MediaPipe+ONNX 或云端视觉）、家长页 |
| `thinksmart-home` | `127.0.0.1:8095` | `home/thinksmart-home.py` + `home/web/` | `/usr/local/bin/` + `/usr/local/share/thinksmart-home/` | 大屏主页、天气/农历/倒数日/闹钟留言/吃药/工具箱/相框/金融行情/Muse 页 |
| `thinksmart-tutor` | `127.0.0.1:8096` | `tutor/thinksmart-tutor.py` + `tutor/web/` | `/usr/local/bin/` + `/usr/local/share/thinksmart-tutor/` | AI 讲题、电子黑板、UVC 高拍仪、手机拍题、自助听写、伴写看板 |
| `thinksmart-admin` | `127.0.0.1:8097`（socket 按需激活） | `admin/thinksmart-admin.py` + `admin/web/` | `/usr/local/bin/` + `/usr/local/share/thinksmart-admin/` | 手机/PC 网页管理后台（主题/相框/歌曲/Clash/行情/无线麦/Muse/OTA/备份） |
| `thinksmart-intercom` | `0.0.0.0:18091`（对外入口） | `intercom/thinksmart-intercom.py` | `/usr/local/bin/` | 家庭视频通话 + 手机端统一反代入口（`/admin/`、留言、拍题、学习页） |
| `xiaozhi-hub` | 本地 WS/HTTP（`ubuntu --user`） | `xiaozhi-hub/main/xiaozhi-server/` | `/home/ubuntu/xiaozhi-hub-server/` | 本地小智服务端（ASR/LLM/TTS、主备容灾、工具插件、Muse 桥接） |
| `thinksmart-kiosk` | Wayland `cage` | `kiosk/thinksmart-kiosk.py` + `idle-blanker.py` | `/usr/local/bin/` | 大屏 WebKitGTK 全屏壳、亮灭屏/防烧屏/自检、背光与显示控制 |

---

## 2. 已拆分的独立业务模块（改这些功能优先直接改小文件）

### 2.1 后端共享模块（`device/system/bin/` → `/usr/local/bin/`）
| 模块文件 | 体积 | 职责 |
| :--- | :--- | :--- |
| `thinksmart_themes.py` | 25 KB | 主题商店目录（5 套主题）、全局统一底栏排序与隐藏开关 |
| `thinksmart_plugins.py` | 27 KB | 全局功能插件开关中心（默认启停与有效标志） |
| `thinksmart_market.py` | 136 KB | 金融行情核心引擎（多源行情/板块/热力图/自选/应急兜底） |
| `thinksmart_photos.py` | 258 KB | 电子相框存储、相册管理、NAS/SMB 同步与 Immich 同步 |
| `thinksmart_deps.py` | 183 KB | 环境依赖体检、自动补齐、Clash/学习视觉离线大模型包安装 |
| `thinksmart_ota.py` | 48 KB | GitHub Release 在线更新与回滚 |
| `thinksmart_wakeword.py` | 15 KB | 自定义语音唤醒词预览与模型热更新 |
| `thinksmart_tz.py` | 26 KB | 实时时区读取与跨时区统一辅助（严禁硬编码上海时区） |
| `thinksmart_fnmusic.py` / `thinksmart_smb_music.py` / `thinksmart_subsonic.py` / `thinksmart_netease.py` | 20–92 KB | 飞牛音乐、SMB 共享曲库、OpenSubsonic/Navidrome、网易云音乐（原生直连免新依赖） |
| `thinksmart_study_local.py` / `thinksmart_study_worker.py` | 15 / 38 KB | ARM64 本地学习视觉推理封装与独立子进程 worker |
| `thinksmart_muse_ops.py` | 174 KB | Muse 运维权限（SSH 密钥/主机白名单、局域网 HTTP 白名单、审计日志） |
| `thinksmart_muse_policy.py` / `family.py` / `inbox.py` / `library.py` / `rooms.py` / `storage.py` | 18–40 KB | Muse 权限策略、家庭成员、收件箱、知识库、语音房间与存储 |
| `thinksmart-airplay.py` | 60 KB | AirPlay 投屏与音频接收桥接 |
| `screen-wake-daemon.py` / `vcnl4200-proximity-daemon.py` / `gpu-watchdog.py` | 6–25 KB | 亮屏唤醒记录、VCNL4200 接近光感守护、Adreno GPU 看门狗 |
| `device/system/sbin/thinksmart-wifi-watchdog` + `99-thinksmart-regdom.conf` | 8 KB | 5GHz CN 监管域、Wi-Fi 关省电与 90s `ath10k_sdio` 假连自愈看门狗 |
| `thinksmart_ha.py` + `thinksmart_ha_web.py` + `10-thinksmart-ipqos.conf` + `90-thinksmart-quiet-console.conf` | 82 / 6 KB | Home Assistant 控制引擎、独立的本屏常用写入与管理代理（默认关闭）、SSH 双向无线 `IPQoS none` 与静默控制台硬化 |

### 2.2 前端已拆分模块（`device/home/web/` → `/usr/local/share/thinksmart-home/`）
| 文件 | 体积 | 职责 |
| :--- | :--- | :--- |
| `apps.json` | 3 KB | 主页底栏默认应用定义（必须与 `thinksmart_themes.py` 保持一致） |
| `gallery.js` | 69 KB | 「画报」主题（相框/天气画报全屏、夜里暗钟、点一下展开） |
| `buddy.js` | 56 KB | 「小伙伴」主题（球球表情动画、语音音量联动、戳一戳） |
| `spectrum.js` + `spectrum.css` | 62 / 31 KB | 「光谱」主题（实时音频频谱光环、歌词、桌钟、全应用面板） |
| `vista.js` + `vista.css` | 26 / 88 KB | 「窗景」主题（随天气时段换风景照、磨砂玻璃与全站样式） |
| `photo_core.js` + `photo_frame.js` + `photo_frame.css` | 9 / 47 / 11 KB | 电子相框画廊与全屏轮播 |
| `study_tools.js` + `study_tools.css` | 224 / 77 KB | 学习工具箱（词典/音标/课程表/汇率/世界时钟/潮汐）前端 |
| `market.html` | 100 KB | 独立全屏金融行情页面（含经典/光谱/窗景三套主题配色） |
| `muse-family.js` + `muse-room.js` | 28 / 8 KB | Muse 家庭成员卡片与实时语音通话房间 |
| `ha_panel.js` + `ha_panel.css`（及 `admin/web/ha_admin.js`） | 33 / 17 / 48 KB | Home Assistant 底栏入口和五主题独立面板。每屏独立保存最多六张常用卡，房间按 HA 区域、别名或名称前缀分组，场景批量操作先确认。后台「设置 → 内容与服务 → 智能家居」位于服务器监控下方（`#cfg-ha`），独立控制开关、连接和设备。底栏随主页状态 `ha_rev` 刷新，关闭、缺少地址或令牌、未选有效设备时隐藏。入口检测只读本地配置，分组开关不控制智能家居。 |
| `ha_recipes.js` | 27 KB | [内置的社区组件](HA_PICKER.md#内置的社区组件)。由 `tools/vendor_ha_recipes.py` 校验归档并生成，包含筛选、类型排序、模式图标、读数与能力推荐逻辑及上游许可证。先于其他 HA 面板脚本加载。 |
| `ha_model.js` | 32 KB | 屏幕与后台共用的设备分组、场景、告警、常用顺序、确认规则、前台变动通知，以及「先显示、后确认」和连点合并（`wishes()`），先于卡片引入。 |
| `system/bin/thinksmart_ha_video.py` | 10 KB | 联想屏 HA 摄像头卡片的 HLS 分片和 MJPEG 转发，仅限当前屏幕选中的摄像头。 |
| `system/bin/thinksmart_ha_sync.py` | 18 KB | HA 已选实体的前台订阅和按需更新、并发读合并、操作过期保护和状态缓存。后台与设备共享主页服务的订阅。 |
| `admin/web/ha_console.js` + `ha_controls.js` + `ha_live.js` + `ha_layout.js` + `ha_sort.js` | 37 / 22 / 10 / 10 / 4 KB | 网页控制台、分类型控件、前台刷新和排队发送、横竖屏排布预览与常用编排、拖动排序。排布不发送家电指令。 |
| `ha_faces.js` + `ha_faces.css` | 27 / 15 KB | 每种设备卡片的正面：名称、一个主要数字或状态、一排操作，以及 1 到 6 张卡片在横屏和竖屏上的位置。 |
| `ha_cards.js` + `ha_cards.css` | 17 / 7 KB | 按 HA 设备组合已选实体，提供设备类型与状态分类、需关注、区域筛选、滑动翻页和详情框架。面板负责常用、确认和发送指令。 |
| `ha_features.js` + `ha_features.css` + `system/bin/thinksmart_ha_features.py` | 35 / 7 / 26 KB | 按 HA 能力显示灯光、温控、媒体、风扇、扫地机、窗帘、通用数值与选择等控制。服务端检查当前状态、设备和参数范围，按需读取指定传感器曲线、摄像头画面和扫地机区域。趋势图支持触控和键盘逐点查看。 |
| `system/bin/thinksmart_ha_catalog.py` + `admin/web/ha_picker.js` | 35 / 26 KB | [按设备选择 HA 功能](HA_PICKER.md)。从允许的状态列表构建清单，按注册表设备、类型和区域归类，整台勾选常用项，单选高级项。提供卡片调序和只读语音状态摘要，阻止格式化、重置等操作。管理端通过原有 `/admin/ha_admin.js` 按依赖顺序加载共享模型与后台脚本。 |
| `qqmusic/web/sources.js` + `sources.css` | 17 / 18 KB | 音乐页四个来源（QQ音乐 / 网易云 / 电台 / 本地）的公共部分：左边选来源、上面一行选分组、封面墙、列表页的开合、「正在播放」的记号；QQ 的歌单墙和排行榜也在这里 |
| `qqmusic/web/radio_ui.js` / `library_ui.js` / `netease_ui.js` | 19 / 26 / 8 KB | 电台（分类、节目单、续播）、本地（NAS / 飞牛 / SMB / 本机 / U盘）、网易云（推荐、歌单）各自的内容。都在主脚本前面载入，主脚本里的变量用到时才读 |
| `qqmusic/web/account_ui.js` | 20 KB | 左边「账号」一页：QQ音乐和网易云的登录、换账号、退出、音质，登录快到期的提醒。同一时间只有一张二维码，看得见才去问，离开就停 |
| `qqmusic/web/search_ui.js` + `system/bin/thinksmart_music_ui.py` | 20 / 9 KB | 一次搜完四个来源的搜索页；后台把上面这些小文件按名单发出去，并提供 `POST /api/music/find`（家里的歌在前，QQ 和网易云轮流排，同一首只出现一次，谁没回应就说谁） |
| `qqmusic/web/full_player.js` + `full_player.css` | 14 / 16 KB | 全屏播放页：封面停在水面上，水面就是进度条，倒影跟着声音起波纹。歌名、歌词、按钮还是音乐页自己的，样式表只换位置；没开着、盖着或暂停时不画也不听。天和倒影趁没点开时先画好；不读封面的像素（别家网站的图读了会出错） |
| `admin/web/netease_admin.js` | 7 KB | 网易云在管理后台的扫码登录卡片 |

### 2.3 语音客户端 & 服务端模块化目录
- **`device/xiaozhi-client/thinksmart_client/`**：`app.py`（主流程）、`bridge.py`（大屏事件桥）、`web.py`（8090 壳服务）、`mcp.py` / `ha_mcp.py`（设备 MCP 与 Home Assistant 语音控家居）、`kws.py` / `wake_asr.py` / `wake_verify.py`（唤醒与校验）、`remote_ble.py` / `remote_mic.py`（小米/Chromecast 蓝牙语音遥控器）、`muse_hook_handlers.py` / `muse_api.py` / `muse_voice.py` / `muse_proactive.py`（Muse 能力与语音通话）、`alarms.py`（闹钟调度）。
- **`device/xiaozhi-hub/main/xiaozhi-server/`**：`core/connection.py`（会话主循环）、`core/agent/`（`fast_time.py` 本地快答、`llm_router.py`、`muse_bridge.py`、`chat_history.py`、`call_names.py`）、`core/utils/mac_failover.py`（主备容灾）、`core/providers/`（ASR/LLM/TTS/MCP）、`plugins_func/functions/`（天气/新闻/搜索/点歌）。
- **`device/monitor/web/home_overlay.js`**（4,926 行）：8090 顶层外壳逻辑——屏保状态机、横竖屏 90° 旋转容器、全局悬浮通知、语音状态同步与全局亮度/主题广播。

---

## 3. 核心大文件内部模块行号分区索引

> 下列 6 个核心文件体量较大，修改前先对照下表直接 `read_file(StartLine, EndLine)` 精确读取对应区间。

### 3.1 `device/home/web/index.html`（~13,000 行 · 大屏主页）
| 行号区间 | 分区 | 核心锚点 / 内容 |
| :--- | :--- | :--- |
| `L9 – L2163` | 主 CSS（深浅色 + 竖屏 + 各子页） | 时间天气(`L78`)、日历(`L130`)、音乐(`L159`)、侧卡(`L201`)、底栏(`L251`)、弹窗(`L274`)、计时睡眠(`L382`)、科学计算(`L506`)、天气页(`L723`)、浅色主题(`L843`)、留言板(`L1020`)、倒数日(`L1106`)、竖版适配(`L1466`)、闹钟留言一体化(`L1741`)、吃药提醒(`L1964`) |
| `L2164 – L2585` | 附加样式块 | `study_tools.css` 引入、窄间隔号(`claude-r24`)、竖屏字号(`ts-portrait-font-opt`)、Muse 页面样式(`L2246`) |
| `L2587 – L3008` | HTML DOM 骨架 | 主屏与底栏(`#side` L2665、`#dock` L2668)、倒数日(`#cpage` L2671)、Muse(`#musePage` L2715)、天气(`#wpage` L2810)、计时睡眠(`#tpage` L2857)、工具箱(`#toolPage` L2955)、通用弹窗(`#modal` L3007) |
| `L3008 – L3190` | **公共 `tsBubble` 弹窗** | 全站 7 页共用的消息气泡（改这里后需跑 `tools/sync_bubble.py` 同步其余 6 页） |
| `L3192 – L4470` | 核心状态、时钟、日历、天气 | `syncSaverHold`(`L3294`)、时钟(`L3346`)、日历轮播(`L3408`)、接下来(`L3474`)、天气页与 `openWeatherPage`(`L3740` / `L4038`) |
| `L4471 – L5130` | 底栏、主题应用、插件开关、轮询 | `renderDock`(`L4521`)、`applyHomeTheme`(`L4716`)、`openMarket`(`L4901`)、`poll` & `render`(`L4985`–`L5130`) |
| `L5131 – L6172` | 音乐卡片、歌词、声景与弹窗辅助 | 音乐同步与声景(`L5131`)、通用 modal 封装(`L5754`) |
| `L6173 – L7142` | 专注计时 & 助眠睡眠 | 番茄/正计时(`L6173`)、助眠会话与夜间界面(`L6686`) |
| `L7143 – L7992` | 科学计算器 | **`tsSciCalcCore`**(`L7143`，与 AI 讲题页共用核心逻辑)、主页计算器 UI(`L7631`) |
| `L7993 – L10389` | 侧卡、闹钟留言、吃药提醒、静默动画 | 侧卡状态(`L7993`)、双向语音留言/闹钟/吃药(`L8641` / `openMessages` L9288)、静止动画控制(`L10221`) |
| `L10390 – L11255` | 倒数日 / 纪念日 / 生日 | `#cpage` 与触控编辑器(`openCountdownPage` L10535) |
| `L11256 – L12792` | Muse 云电脑大屏页 | 对话、卡片、家庭场景、语音通话控制 |
| `L12793 – L13002` | 外置脚本加载与竖屏滑动适配 | 依次加载 `qrcode.js`、`study_tools.js`、`muse-room.js`、`muse-family.js` 及竖屏手势转换（注意 `gallery.js`/`buddy.js` 位于最尾） |

### 3.2 `device/home/thinksmart-home.py`（~13,936 行 · 主页后端 `:8095`）
| 行号区间 | 分区 | 核心锚点 / 内容 |
| :--- | :--- | :--- |
| `L1 – L575` | 配置读写与主题读取 | 文件辅助(`L353`)、`_home_theme_copy`、`get_config_city`(`L561`)、`get_config_home_theme`(`L568`) |
| `L576 – L4166` | 和风天气引擎 | JWT 鉴权(`L909`)、预算限流与缓存、`class Weather`(`L2328`) |
| `L4167 – L4445` | 农历与万年历 | `lunar_python` 节假日/调休/节气计算 |
| `L4446 – L5818` | 留言板、语音录制、桌面计时器 | `class Inbox`(`L4556`)、`SpeakerClipPlayer`(`L5034`)、`ScreenVoiceRecorder`(`L5261`)、`DeskTimer`(`L5423`) |
| `L5819 – L6818` | 家庭倒数日持久化与 HTTP 工具 | `class CountdownStore`(`L6429`) |
| `L6819 – L10468` | `make_app` 核心状态路由 | `/api/home/state`、语音转写/快捷回复(`L9293`)、倒数日路由(`L9588`) |
| `L10469 – L11976` | 学习工具箱后端路由 | 英语词典(`L10469`)、实时汇率(`L10928`)、48 国际音标(`L11225`)、课程表(`L11296`)、世界时钟与多城天气(`L11557` / `L11740`) |
| `L11977 – L13548` | 吃药提醒与潮汐预报 | 吃药提醒(`L11977`)、潮汐与天文兜底(`L12884`) |
| `L13549 – L13936` | 电子相框 API 与启动入口 | 调用 `thinksmart_photos` 暴露大屏相框路由 |

### 3.3 `device/admin/web/index.html`（~15,856 行 · 管理后台前端）
| 行号区间 | 分区 | 核心锚点 / 内容 |
| :--- | :--- | :--- |
| `L12 – L1356` | 后台全站 CSS | 按钮/登录/壳/卡片(`L13`)、歌曲(`L196`)、Clash(`L293`)、主题商店(`L343`)、设置页(`L576`)、维护更新(`L980`)、访问安全(`L1118`) |
| `L1359 – L3995` | HTML 各功能视图 `<section>` | 登录(`L1417`)、金融行情(`data-view="market"` L1467)、无线麦遥控器(`data-view="remote-mic"` L1508)、Muse(`data-view="muse"` L1574)、歌曲(`data-view="songs"` L2077)、主题商店(`data-view="themes"` L2164)、电子相框(`data-view="photos"` L2251)、设置中心(`data-view="cfg"` L2525) |
| `L3996 – L4180` | 公共 `tsBubble` 样式与脚本 | 由 `tools/sync_bubble.py` 同步 |
| `L4181 – L4650` | 通用工具、深浅色、导航与嵌入页 | 通用(`L4251`)、深浅色(`L4344`)、导航(`L4411`)、嵌入手机页(`L4568`) |
| `L4651 – L5681` | 本地歌曲、NAS/飞牛/SMB 曲库 | 本地歌曲(`L4651`)、NAS/飞牛/共享(`L5331`) |
| `L5682 – L6173` | Clash 代理与订阅管理 | Clash 面板(`L5682`)、订阅导入与回滚(`L5836`) |
| `L6174 – L10319` | 设置中心与运维面板 | 设置列表与搜设置(`L6174` / `L6450`)、主备容灾与和风 JWT(`L9357`)、亮屏记录(`L9540`)、小智对话记录(`L9582`)、整机备份恢复(`L10130`)、弹层/轮询(`L10218`–`L10319`) |
| `L10320 – L11394` | 登录、插件开关中心、主题商店 | 登录(`L10320`)、功能开关(`L10616`)、主题商店预览与底栏排序(`L10666`–`L11394`) |
| `L11395 – L12376` | 金融行情后台 & 无线麦遥控器 | `marketUI`(`L11395`)、无线麦键位与蓝牙配对(`L12028`) |
| `L12377 – L13097` | 系统体检、组件安装与 GitHub OTA | 组件检查与安装(`L12377`)、OTA 在线更新(`L12890`) |
| `L13098 – L14816` | Muse 云电脑管理后台 | 配对、权限开关、SSH/局域网白名单、家庭成员、存储与审计(`L13098`) |
| `L14817 – L15856` | 电子相框管理后台 | 上传、相册、播放、NAS 同步、Immich 同步(`L14817`) |

### 3.4 `device/admin/thinksmart-admin.py`（~13,798 行 · 管理后台后端 `:8097`）
| 行号区间 | 分区 | 核心锚点 / 内容 |
| :--- | :--- | :--- |
| `L1 – L964` | 认证、限流与外网访问门控 | `ApiError`(`L285`)、`Auth`(`L412`)、`Limiter`(`L561`)、`WanGate`(`L605`) |
| `L965 – L1699` | 本地歌曲库、回收站、U 盘导入、Clash | `Trash`(`L1246`)、`ImportJob`(`L1468`)、Clash 辅助(`L1591`) |
| `L1700 – L3406` | 统一配置中心（模型/API/小智 YAML）辅助 | 密钥脱敏、主备容灾、表单校验(`L1700`) |
| `L3407 – L5488` | `class Admin` 前半部分接口 | 页面(`L3461`)、登录(`L3532`)、主题商店(`L3994`)、电子相框(`L4027`)、歌曲(`L4498`)、U 盘导入(`L5100`)、Clash(`L5169`) |
| `L5489 – L10896` | `class Admin` 配置/Muse/无线麦/行情/OTA 接口 | 统一配置中心(`L5489`)、`get_settings`(`L6958`)、`get_chat_history`(`L6981`)、Muse/OPS/行情/无线麦/体检/OTA |
| `L10897 – L13369` | 整机配置备份导出与恢复 | 打包校验、加密/敏感项处理与原子恢复(`L10897`) |
| `L13370 – L13798` | `make_app` 全部路由注册表 & 启动入口 | **查任何 `/admin/api/*` 对应 handler 直接先看 `L13421–L13540`** |

### 3.5 其他专项大服务速查
- **`device/qqmusic/thinksmart-qqmusic.py`**（~13,429 行）：助眠白噪音(`L414`)、QQ/微信扫码登录(`L2000`)、音源解析(`L2479`)、本机自然声合成 `_AmbientMaker`(`L3372`)、我喜欢(`L3907`)、登录过期提醒(`L4034`)、网络电台/故事/相声(`L4608`–`L5732`)、频谱 `_OutputSpectrum`(`L5733`)、`QQMusicEngine`(`L5809`)、助眠会话与试听(`L7477`/`L7809`)、洗牌随机(`L9443`)、`make_app`(`L11540`)。
- **`device/qqmusic/web/index.html`**（~3,900 行）：CSS(`L9–L1184`)、DOM(`L1186–L1636`)、主脚本(`L1644`)：播放状态、歌词、进度、QQ 歌单与排行榜、长列表分段画(`L2006`)、我喜欢(`L3241`)、睡眠定时(`L3396`)、竖屏适配(`L3713`)。来源、账号、搜索、全屏播放页在旁边的小文件里（见 2.2）。大屏用 CPU 画网页：滚动的行和封面不要加 `content-visibility`，每秒刷新的地方字没变就别重写（`test_r150_music_smooth` 守着）。测试读这一页用 `device/tests/test_music_page.py`，它把小文件拼回来。
- **`device/tutor/thinksmart-tutor.py`**（~19,392 行）：苏格拉底讲题防剧透(`L2131`)、`TutorVoiceRecorder`(`L4840`)、`UVCCameraManager`(`L4951`)、`PhoneStudioManager`(`L5835`)、`CoWriteMonitor`(`L7317`)、`DictationManager`(`L10299`)、`TutorEngine`(`L11195`)、`make_app`(`L16272`)。
- **`device/tutor/web/index.html`**（~16,067 行）：CSS(`L27–L2437`)、触控数学键盘(`L3499`)、屏幕录音(`L3578`)、九年级静默伴写(`L4693`)、手机拍题(`L5936`)、讲题入口(`L6656`)、2D 动态黑板(`L10943`)、点图导读(`L12202`)、草稿画笔(`L12393`)、竖版手势/点读/划线(`L13525`)、高拍仪框选(`L14423`)、自助听写(`L14684`)、悬浮科学计算器(`L15338`)。
- **`device/intercom/thinksmart-intercom.py`**（~7,203 行）：回声消除 `IntercomAec`(`L202`)、通话服务 `IntercomServer`(`L3627`)、学习页代理(`L5359`)、手机留言/闹钟/倒数日/拍题中继(`L5489–L6260`)、`/admin/` 反代(`L6261–L6883`)。
- **`device/study/thinksmart-study.py`**（~4,049 行）：配置与密钥(`L248`)、视觉加密封装(`L848`)、`class Companion`(`L951`：相机 L1096、视觉 L1224、语音 L1783、主循环 L2468、番茄提醒 L2738)、家长页数据(`L3101`)。
- **`device/monitor/thinksmart-monitor.py`**（~4,255 行）& `web/index.html`（~3,013 行）：`class Monitor`(`L1765`)、4×2 网格与三网延迟/账单弹窗。

---

## 4. 跨文件强联动约束与避坑提醒

1. **回归测试绑定（238 个测试文件）**：超过 100 个单测直接按路径静态检查 `home/web/index.html`、`admin/web/index.html`、`thinksmart-home.py`、`thinksmart-admin.py` 的字面标记与 CSS 规范（如整数 `px`、字重仅 `400/700`、大屏字号 ≥ `15px`）。**老文件不要做无必要的整体搬迁，改动后务必跑对应回归测试与 `python3 -B tools/sync_device.py --check`。**
2. **全局 `tsBubble` 弹窗同步**：只修改 `device/home/web/index.html` 内的 `tsBubble` 区块，改完后必须执行 `python3 tools/sync_bubble.py` 同步到其余 6 个页面。
3. **科学计算器双端共用**：`home/web/index.html`（`L7143`）与 `tutor/web/index.html`（`L15339`）共用同一份 `tsSciCalcCore`，改计算核心需两处保持一致。
4. **底栏按钮目录一致性**：`device/home/web/apps.json`、`device/system/bin/thinksmart_themes.py`（`_SHARED_DOCK_SLOTS`）、以及 `device/admin/web/index.html`（`_TS_DOCK_ICONS` / `_TS_SHOT_ORDER`）必须同步维护。
5. **硬件隔离红线**：8 寸联想（`CD-18781Y`）与 10 寸联想（`SD-X501F`）的 DTB、面板/功放驱动（`tas5782m` vs `tas5805m`）和摄像头程序互不兼容，切勿交叉覆盖。

---

## 5. 新功能与后续平板开发拆分规范（硬性红线）

- **全仓大文件「只减不增 · 严禁继续扩大」（强制规则）**：
  - 凡是**新增功能、新增页面、新增接口、新增主题或新设计**，**严禁继续扩大**任何已有核心大文件（`home/web/index.html`、`admin/web/index.html`、`thinksmart-home.py`、`thinksmart-admin.py`、`qqmusic/`、`tutor/`、`intercom/`、`monitor/`、`study/`）的行数与体积；
  - 新功能/新设计必须拆分为**独立小文件**（建议单文件控制在 300～800 行以内）：后端放 `device/system/bin/thinksmart_<feature>.py` 或独立子目录，前端放独立 `.html` 或 `.js`/`.css`；
  - 若必须在老入口文件挂接路由或引入脚本（原则上不超过 10～15 行），优先顺手将相邻旧逻辑外置抽离，保证老文件**总行数只减不增**。
- **“动哪拆哪”**：不专门停工重拆稳定的老代码（保护 238 个回归测试）；仅在修改或扩展某个旧板块时顺手外置并同步更新对应单测。
- **平板系列（如 Surface Go 3 / x86_64）**：所有平板专属新能力（影音中心、浏览器托管、MPV 硬解、双摄桥接、内存调度等）从第一行起即放进独立插件目录，严格执行小文件模块化，确保零构建部署且多 AI 并行开发无冲突。

### 出行插件与主题预览

- 滴滴打车默认关闭，独立开关见 `device/system/bin/thinksmart_plugins.py`。网页后台「功能开关 → 出行」中的「设置」按需加载 `device/admin/web/didi_admin.js`。密钥与最多 12 个常用地点保存在设备 `/var/lib/thinksmart-home/didi.json`（0600），不写入仓库。关闭开关保留配置，可在设置中删除。
- `device/system/bin/thinksmart_didi.py` 注册后台与主页接口。`thinksmart_didi_mcp.py` 仅查地点、估价和生成滴滴 App 行程链接。`device/home/web/didi.{html,css,js}` 只在打开时加载，复用本地 `qrcode.js`。仅展示同一次估价的车型与价格，核对起终点、车型后凭一次性凭证生成单个滴滴 HTTPS 链接的二维码。改路线、重估、切换配置或超时会使原凭证失效。手机扫码后在滴滴 App 确认，设备不直接下单、付款或取消订单。
- `core/agent/didi_voice.py` 识别明确的叫车指令，经 `/api/navigate` 与 `home_overlay.js` 传入临时起终点。语音只填草稿，常用地址由服务端在点选或搜索时解析。关闭时跳过本地打车处理，桌面、语音入口与查询接口分别检查开关。离线回归见 `device/tests/test_didi.py`。

admin/web/theme-<主题>-<land|port>-<dark|light>.webp 是横竖屏 × 深浅色四张桌面实拍图。
预览按用户顺序从图末尾的底栏逐格取图。改格子或样式时需重拍并更新 _TS_SHOT_VER。
经典用 rk36。画报用 kit84（相框、点按、天气画报，第三块由 gw89 + mksheet84 更新），仅点按显示底栏。
小伙伴用 kit85（球球黑底、点按经典桌面）。窗景用 kit117 的 store.cjs + mkstore.py，透明图标按 _TS_VISTA 摆。
r89 只更新画报第三块（1218），r144 只更新窗景的单色 Muse 图标（1226）。

<p align="center">
  <img src="docs/images/cover.webp" alt="A ThinkSmart View showing a world clock on a wooden desk, next to headphones and a pen" width="100%">
</p>

<h1 align="center">ThinkSmart View</h1>

<p align="center">
  <b>Turn a spare Lenovo ThinkSmart View into an AI voice display for your home</b><br>
  Voice assistant · Weather &amp; calendar · Lossless music · AI tutor · World clock
</p>

<p align="center">
  <a href="https://github.com/fubin0478/thinksmart-view/releases/latest"><img src="https://img.shields.io/github/v/release/fubin0478/thinksmart-view?display_name=tag&label=Release&color=0b7470" alt="Latest release"></a>
  <a href="#installation"><img src="https://img.shields.io/badge/Hardware-CD--18781Y-2a2d31" alt="Hardware CD-18781Y"></a>
  <a href="https://github.com/justhalfbit/thinksmart-ubuntu-image"><img src="https://img.shields.io/badge/Ubuntu-24.04%20ARM64-E95420" alt="Ubuntu 24.04 ARM64"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-blue" alt="GPL-3.0"></a>
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <b>English</b><br>
  <a href="#main-features">Main features</a>&nbsp;· <a href="#new-in-v11">What's new</a>&nbsp;· <a href="#installation">Installation</a>&nbsp;· <a href="docs/USER_GUIDE_EN.md">Setup guide</a>&nbsp;· <a href="https://github.com/fubin0478/thinksmart-view/releases">Releases</a>&nbsp;· <a href="#faq">FAQ</a>
</p>

The ThinkSmart View was built as an office meeting display. With this system it becomes a standalone home screen you can talk to or tap, in landscape or portrait.

- **Works on its own**: wake words and speech recognition run on the device, so no extra computer is needed
- **Can be free to run**: all it needs is one LLM API key, and Zhipu's `glm-4-flash` costs nothing
- **Your data stays home**: chats, messages and keys are stored on the device, and the admin page opens only from your home network by default
- **Easy to update**: install new versions with one tap on the screen; if the self-check fails, it goes back to the previous version

<sub>The top picture is a design mock-up. Everything below shows the real interface, with made-up names, songs and servers. The interface and the voice assistant are in Chinese.</sub>

## Main features

### Voice assistant

Say "你好小智" to chat, check the weather, play music, set alarms or control the screen.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/voice-dark.webp">
    <img src="docs/images/voice-light.webp" alt="Voice assistant: a weather card appears at the top of the screen with the answer" width="100%">
  </picture>
</p>

- Choose your own wake word: besides the presets 你好小智, 小爱同学 and 你好豆包, add a Chinese name of 4–5 characters and test it on the screen right away
- Answers come with one of 11 cards (weather, music, alarms, messages and more) at the top of whatever page you are on
- Time, lunar date, weather, alarms, volume and device status are answered by the device, with no LLM and no cost
- 14 free voices, and you can switch the LLM at any time

### Home screen

Time, weather, calendar, the current song and family messages, all on one page.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-dark.webp">
    <img src="docs/images/home-light.webp" alt="Home screen in landscape and portrait" width="100%">
  </picture>
</p>

- Live weather, a three-day forecast and air quality, with sunrise and sunset drawn as an arc
- Calendar with the lunar date, solar terms and Chinese public holidays, plus a countdown to birthdays
- Stand the device upright and the layout turns to portrait by itself

### Music

Lossless music from your NAS, QQ Music and radio in one player.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/music-dark.webp">
    <img src="docs/images/music-light.webp" alt="Music: an fnOS Music library with lyrics" width="100%">
  </picture>
</p>

- Private libraries: OpenSubsonic / Navidrome, fnOS Music and SMB shared folders, all usable at the same time
- Songs on the device or a USB drive get their title, cover and `.lrc` lyrics automatically
- Sign in to QQ Music with a QR code (lossless with a VIP account); 76 radio and audiobook streams are included
- Works as an AirPlay display and as a Bluetooth speaker

### AI tutor

Take a photo of a problem. Like a teacher, it draws, asks step by step and helps the child work it out instead of giving the answer away.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/tutor-dark.webp">
    <img src="docs/images/tutor-light.webp" alt="AI tutor: drawing the height of a trapezoid on the blackboard and asking step by step" width="100%">
  </picture>
</p>

- Scan a QR code to send homework photos from a phone, or connect a document camera
- With a document camera it watches quietly, checks the page when the pen stops and marks the step that went wrong
- Missed problems go into a mistake book and come back for review at the right time
- Chinese and English dictation: photograph a word list to start, then photograph the result to have it checked

### Toolbox

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/toolbox-dark.webp">
    <img src="docs/images/toolbox-light.webp" alt="Toolbox: scientific calculator, English dictionary, timetable and currency converter" width="100%">
  </picture>
</p>

- **Scientific calculator**: exact results for roots and fractions, with a history of what you worked out
- **English dictionary**: school vocabulary, 48 phonetic symbols with audio, 132 irregular verbs and a personal word list
- **Timetable**: one for each of two children, with the next school day highlighted
- **Currency converter**: 31 currencies at once

### Messages and reminders

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/family-dark.webp">
    <img src="docs/images/family-light.webp" alt="Message board and medication reminders" width="100%">
  </picture>
</p>

- **Message board**: family members send text or voice from their phones and it appears on the screen right away; reply by recording on the screen
- **Medication reminders**: set the times and before or after meals; it rings like an alarm, and one tap marks the dose as taken
- **Alarms and countdowns**: alarms follow Chinese public holidays and make-up workdays; birthdays and trips count down
- **Video calls**: open a web page on your phone to call the screen at home

### Focus and sleep

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/focus-dark.webp">
    <img src="docs/images/focus-light.webp" alt="Focus timer and sleep sounds" width="100%">
  </picture>
</p>

- **Focus**: countdown or stopwatch with 12 ambient sounds such as rain, waves and a fireplace; two can be layered
- **Sleep**: the sound fades out at the time you set, and a slowly brighter screen and rising sound wake you in the morning
- **Study companion** (optional): uses the camera to watch posture and attention and gives a gentle reminder

### Servers and plugins

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/manage-dark.webp">
    <img src="docs/images/manage-light.webp" alt="Server dashboard and plugin center" width="100%">
  </picture>
</p>

- **Server dashboard**: enter your Nezha v1 address and every server appears with its load, traffic, expiry date and latency
- **Plugin center**: see how much memory each service uses and switch off what you don't need
- **Web admin**: manage the LLM, voices, music libraries and backups from a phone or computer, with 20 built-in health checks

## New in v1.1

### World clock

See the time and weather in every city, and whether it is a good moment to call.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/worldclock-dark.webp">
    <img src="docs/images/worldclock-light.webp" alt="World clock: city cards in landscape and the day/night map in portrait" width="100%">
  </picture>
</p>

- One large card per city with local time, live weather, sunrise, sunset and daylight saving, plus a hint such as "good time to call" or "asleep"
- Drag the time bar to look up to 12 hours ahead or back; all cities move together
- The day/night map shows at a glance where it is light and where it is dark
- 76 built-in cities, searchable in Chinese, Pinyin or English

### Clock screensaver

When nobody is using it, it is simply a good-looking desk clock.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/screensaver-dark.webp">
    <img src="docs/images/screensaver-light.webp" alt="Clock screensaver: flip clock in landscape and large clock in portrait" width="100%">
  </picture>
</p>

- Three styles: large clock, flip clock and pure black; swipe to change, with separate landscape and portrait layouts
- Pure black switches the backlight off completely, so the room stays dark at night
- It starts after 1–10 idle minutes, and a tap only closes it, so you never hit a button underneath by accident

### Also new

- **fnOS Music and SMB shares**: they sit next to your existing NAS library, one tap apart ([Music](#music))
- **Instant answers**: time, weather and alarm questions are answered by the device itself ([Voice assistant](#voice-assistant))
- **Network settings on the screen**: join Wi-Fi, change DNS or set a proxy without a computer; a wrong setting is undone automatically
- **Online updates**: tap once under **设置 → 系统** (Settings → System), or let it update itself at night
- **Plugin center**: 16 switches to turn off what you don't use and free up memory ([Servers and plugins](#servers-and-plugins))

Curious how it works? See [Architecture and development](docs/ARCHITECTURE_EN.md).

## Installation

> [!IMPORTANT]
> Only the Lenovo ThinkSmart View **`CD-18781Y`** is supported (2 GB RAM, 8 GB storage; the model is printed on the back or bottom). The ThinkSmart View Plus and other models will not work.

Find your situation first:

- **Factory system**: follow the [full installation guide](docs/INSTALL_EN.md) to flash Ubuntu 24.04 from a computer (about 15 minutes), then run the commands below
- **Already on [`thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image)**: run the commands below (2–3 minutes)
- **Already running this system**: on the screen, tap **设置 → 系统 → 检查更新 → 立即更新** (Settings → System → Check for updates → Update now, 1–2 minutes)

Log in to the device over SSH and run:

```bash
git clone https://github.com/fubin0478/thinksmart-view.git
cd thinksmart-view
bash device/install.sh --check          # Check only, changes nothing
sudo bash device/install.sh --apply     # Install everything
sudo reboot                             # Restart to finish
```

After the restart, open `http://<device-ip>:18091/admin/` on a phone or computer:

1. Sign in with **`admin`** / **`admin`** and change the password right away
2. Add one API key under **设置 → 大模型** (Settings → LLM)
3. Say "你好小智" to the screen

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/web-admin-dark.webp">
    <img src="docs/images/web-admin-light.webp" alt="Web admin: the LLM settings page on a computer and a phone" width="100%">
  </picture>
</p>

The device IP is shown under **设置 → 系统** (Settings → System). For what weather, music and the tutor need, see the [setup guide](docs/USER_GUIDE_EN.md).

> [!TIP]
> Connect document cameras and USB drives through a **USB hub with its own power supply**. The port on the device cannot power them reliably.

## Documentation

- [Full installation guide](docs/INSTALL_EN.md): back up the factory firmware, flash Ubuntu, install offline, move to a new unit
- [Setup guide](docs/USER_GUIDE_EN.md): which accounts you need, choosing an LLM, music libraries and wake words
- [Architecture and development](docs/ARCHITECTURE_EN.md): system diagram, repository layout, technical details and common commands
- [Releases](https://github.com/fubin0478/thinksmart-view/releases): what changed in each version

## FAQ

<details>
<summary><b>Does it work without a Mac? What does it cost per month?</b></summary>

Yes, with every feature. A Mac is optional and only used for local voice cloning and local image understanding.

You only need one LLM API key. Zhipu's `glm-4-flash` and `glm-4v-flash` are free; with DeepSeek or Qwen, a typical home spends about ¥1–5 ($0.2–$1) per month.

</details>

<details>
<summary><b>Will an update overwrite my settings or chat history?</b></summary>

No. Wi-Fi, API keys, passwords, wake words, alarms, music logins and chat history are protected and are never overwritten or deleted. If the new version fails its self-check, the device returns to the previous one.

</details>

<details>
<summary><b>What are the rules for custom wake words?</b></summary>

- 4–5 common Simplified Chinese characters; no letters, digits or punctuation
- No single repeated character and no everyday phrases, because they would wake the device by accident
- Tap a character with several readings to change its tone
- Save up to 5, with 2 active at a time

These limits keep it responsive without false wake-ups on a device with 2 GB of memory.

</details>

<details>
<summary><b>Can a wrong DNS or proxy setting lock me out?</b></summary>

No. You can test before saving, and if the network stops working after a change, the old settings come back automatically. Addresses on your home network never go through the proxy.

</details>

<details>
<summary><b>Do I have to add servers to the dashboard one by one?</b></summary>

No. Enter your Nezha v1 address in the web admin and all servers visible to guests appear automatically. Hide a server from guests in Nezha to keep it off the screen.

</details>

<details>
<summary><b>Why does my document camera or USB drive disconnect?</b></summary>

The USB-C port on the device supplies little power, not enough for a camera with a light or a fast USB drive. Use a USB hub with its own 5V or PD power supply.

</details>

## Privacy and security

- **No passwords or keys in this repository**: they are created and stored only on your device
- **Sign-in is required and remote access is off by default**: calls, the tutor and the admin page share one admin account; access from outside your home is refused until you turn it on, and changing the password signs everyone out
- **What leaves the device**: by default, speech is recognized on the device; the text of a conversation goes to the LLM you chose, and replies are spoken by Microsoft EdgeTTS

## Credits and license

- **Upstream projects**: [`justhalfbit/thinksmart-ubuntu-image`](https://github.com/justhalfbit/thinksmart-ubuntu-image), [`rickx/ubuntu-thinksmart`](https://github.com/rickx/ubuntu-thinksmart), [`xiaozhi-esp32-server`](https://github.com/xinnan-tech/xiaozhi-esp32-server), [`Sherpa-ONNX`](https://github.com/k2-fsa/sherpa-onnx), [`UxPlay`](https://github.com/FDH2/UxPlay)
- **Contributors**: [swizardlv](https://github.com/swizardlv) wrote the first versions of the world clock, fnOS Music and SMB support; [linysky](https://github.com/linysky) found and fixed problems in the plugin center and online updates; [khao1110](https://github.com/khao1110) sent many useful suggestions
- **License**: [GPL-3.0](LICENSE). Drivers and low-level components in [`device/prebuilt/arm64/`](device/prebuilt/arm64/) keep their upstream licenses, see the [notes](device/prebuilt/arm64/README.md)

If you find this useful, a star is welcome. For problems, please open an [issue](https://github.com/fubin0478/thinksmart-view/issues).

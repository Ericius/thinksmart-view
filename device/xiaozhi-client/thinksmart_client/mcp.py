"""Device tools the hub's models may call (MCP over the xiaozhi channel): speaker volume, sleep hours,
screen brightness, countdowns / alarms / reminders and their volume.

For alarms the model passes what the user meant (a duration, or a clock time with a date, a repeat
rule, what it is about); the device works out the time point and answers with it for the model to
repeat (alarms.py)."""
import asyncio
import json
import logging
import math
import re
import time

from . import bridge

log = logging.getLogger(__name__)
_NATIVE_ECOSYSTEM_TOOLS = True

TOOLS = [
    {
        'name': 'self.audio_speaker.set_volume',
        'description': '设置或相对调节设备扬声器的音量（0-100），两个参数传一个即可：'
                       '「音量调到 50」传 volume=50；「声音大一点」传 change=15，「声音小一点」传 change=-15（无需先读当前音量）。',
        'inputSchema': {'type': 'object',
                        'properties': {'volume': {'type': 'integer', 'minimum': 0, 'maximum': 100},
                                       'change': {'type': 'integer', 'minimum': -100, 'maximum': 100,
                                                  'description': '在当前音量基础上加减'}}},
    },
    {
        'name': 'self.audio_speaker.get_volume',
        'description': '读取设备扬声器当前的音量（0-100）。',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    {
        'name': 'self.screen.set_brightness',
        'description': '调节设备屏幕亮度，两个参数只传一个。亮度 0-100：0 是最暗（仍看得清），100 最亮。'
                       '「屏幕亮一点」change=20，「暗一点」change=-20（「再亮一点」同样传 change，不用先读）；'
                       '「调到最亮」brightness=100，「调到最暗」brightness=0，「亮度调到 60」brightness=60。'
                       '口头调过之后自动切为手动亮度并保持。（如果要完全关屏息屏或切换深浅色主题，请调用 self.screen.display）',
        'inputSchema': {'type': 'object',
                        'properties': {'brightness': {'type': 'integer', 'minimum': 0, 'maximum': 100},
                                       'change': {'type': 'integer', 'minimum': -100, 'maximum': 100,
                                                  'description': '在当前亮度上加减'}}},
    },
    {
        'name': 'self.screen.display',
        'description': '控制设备屏幕电源（息屏关闭背光休眠 / 点亮屏幕）、环境光自动亮度开关，以及全机界面深色 / 浅色 / 自动主题切换。'
                       '当用户说「关屏」「息屏」「把屏幕关了休息」「点亮屏幕」「亮屏」（传 power="off" 或 "on"），'
                       '或说「切换深色模式」「换成浅色主题」「夜间模式」「主题调成自动」（传 theme="dark" / "light" / "auto"），'
                       '或说「开启自动亮度」「恢复感光亮度」（传 auto_brightness=true）时调用。',
        'inputSchema': {
            'type': 'object',
            'properties': {
                'power': {'type': 'string', 'enum': ['off', 'on'], 'description': 'off=说完这句立即息屏关背光，on=点亮唤醒屏幕'},
                'theme': {'type': 'string', 'enum': ['dark', 'light', 'auto'], 'description': 'dark=深色夜间主题，light=浅色日间主题，auto=按日出日落自动切换'},
                'auto_brightness': {'type': 'boolean', 'description': '是否开启环境光传感器自动调节亮度'},
                'brightness': {'type': 'integer', 'minimum': 0, 'maximum': 100, 'description': '可选同时设定屏幕亮度百分比'},
                'change': {'type': 'integer', 'minimum': -100, 'maximum': 100, 'description': '可选相对增减亮度'},
            },
        },
    },
    {
        'name': 'self.screen.get_brightness',
        'description': '读取屏幕当前亮度（level: 0-100）。',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    {
        'name': 'self.screen.navigate',
        'description': (
            '切换设备屏幕显示的页面，或从任意子页面/设置/弹窗回到设备主页（主界面）。'
            '设备的「主页 / 主界面 / 我们主页 / 桌面 / 首页」是默认主屏幕（显示大时钟、实时天气、日历农历、音乐卡片与快捷磁贴）。'
            '【铁律：凡是用户说「回主页」「回主界面」「回我们主页」「回到主页」「回桌面」「打开主页」「退出当前页面」「关闭当前页面」「返回主屏」，'
            '或从音乐/电台/服务器/AI讲题/设置/天气详情/倒数日/闹钟/留言板/计时/睡眠等任意界面要求返回或退出时，必须调用本工具并传 page="home"，'
            '严禁不调用工具只在口头说已经回到主页了！】'
            '同时支持语音直达各页面：主页(home)、QQ音乐(music)、广播电台(radio)、服务器监控(server)、AI讲题(tutor)、学习工具箱(tools)、科学计算器(calculator)、英语词典与48国际音标(dictionary，可带 query 查词或填 音标)、双孩课程表(schedule)、汇率换算(fx)、'
            '天气详情(weather)、闹钟页(alarms)、家庭留言板(messages)、吃药提醒(checkins)、倒数日(countdown)、计时专注(timer)、助眠睡眠(sleep)、'
            '系统设置(settings，可配 section 打开对应分类：display显示/sound声音与蓝牙投屏/net网络WiFi/voice小智/chat对话记录/weather天气城市/music音乐/study学习/sys系统)。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'page': {
                    'type': 'string',
                    'enum': ['home', 'music', 'radio', 'server', 'tutor', 'tools', 'calculator', 'dictionary', 'schedule', 'fx', 'weather', 'alarms', 'messages', 'checkins', 'countdown', 'timer', 'sleep', 'settings'],
                    'description': '目标页面：回主页填 home；学习工具箱填 tools；计算器填 calculator；英语词典/48国际音标/不规则动词/生词本填 dictionary；双孩课程表填 schedule；全球实时汇率换算填 fx；吃药提醒填 checkins',
                },
                'section': {
                    'type': 'string',
                    'enum': ['display', 'sound', 'net', 'voice', 'chat', 'weather', 'music', 'study', 'sys'],
                    'description': '可选：当 page="settings" 时直达的设置分类（如查看聊天对话填 chat，Wi-Fi网络填 net，天气城市填 weather，音乐填 music）',
                },
                'city': {
                    'type': 'string',
                    'description': '可选：当 page="weather" 时指定查看的城市名',
                },
                'query': {
                    'type': 'string',
                    'description': '可选：当 page="dictionary" 时自动查询的英文单词或中文词语',
                },
            },
            'required': ['page'],
        },
    },
    {
        'name': 'self.alarm.create',
        'description': '新建设备的响铃闹钟（专管起床叫醒、固定钟点响铃，例如「明早 7 点叫我起床」「定个工作日 6 点半的闹钟」）。\n'
                       '【主系统优先规则】：\n'
                       '1. 用户说「倒计时 N 分钟」「计时 N 分钟」「开个秒表」时，请优先调用主页大屏工具 self.home.timer（在主页圆环实时显示）；\n'
                       '2. 用户说「半小时后提醒我关火」「明早 7 点提醒朵朵带水杯」「晚上 9 点提醒萌萌洗澡」等日常事项提醒时，请优先调用主页看板工具 self.home.reminder；\n'
                       '3. 只有需要大音量持续响铃叫醒的闹钟（kind="alarm"）才调用本工具。只传用户的意思，具体几点由设备算好返回，你照返回的 when（和 repeat）跟用户复述一遍。\n'
                       '某个钟点传 time（24 小时制 HH:MM，「早上 7 点」07:00、「晚上 7 点」19:00），'
                       '是哪天用 days_from_today（今天 0、明天 1、后天 2）或 date（YYYY-MM-DD），都不传就是最近的那个钟点；多久以后传 hours/minutes/seconds。\n'
                       '循环用 repeat：daily 每天；workdays 工作日（按国家放假安排：放假不响，调休上班的周末照响；只要周一到周五、不管放假，就用 weekly 配 weekdays [1,2,3,4,5]）；weekly 每周几配 weekdays（1-7）；monthly 每月几号配 month_day。label 是简短标签。',
        'inputSchema': {'type': 'object',
                        'properties': {'kind': {'type': 'string', 'enum': ['timer', 'alarm', 'reminder']},
                                       'hours': {'type': 'number'}, 'minutes': {'type': 'number'},
                                       'seconds': {'type': 'number'},
                                       'time': {'type': 'string', 'description': 'HH:MM，24 小时制'},
                                       'days_from_today': {'type': 'integer', 'minimum': 0},
                                       'date': {'type': 'string', 'description': 'YYYY-MM-DD'},
                                       'repeat': {'type': 'string', 'enum': ['daily', 'workdays', 'weekly', 'monthly']},
                                       'weekdays': {'type': 'array', 'items': {'type': 'integer', 'minimum': 1, 'maximum': 7}},
                                       'month_day': {'type': 'integer', 'minimum': 1, 'maximum': 31},
                                       'label': {'type': 'string'}, 'say': {'type': 'string'}},
                        'required': ['kind']},
    },
    {
        'name': 'self.alarm.list',
        'description': '列出设备上还没响的闹钟（「我有哪些闹钟」「明天几点叫我」），每条有 id、type、when、in、repeat、label；取消某一条前先用它找到 id。（查主页日常提醒用 self.home.reminder）',
        'inputSchema': {'type': 'object',
                        'properties': {'kind': {'type': 'string', 'enum': ['timer', 'alarm', 'reminder'],
                                                'description': '只看这一种，不传就全部'}}},
    },
    {
        'name': 'self.alarm.cancel',
        'description': '取消设备上的响铃闹钟：传 id（先用 self.alarm.list 找到）；用户明确说「全部闹钟取消」时传 all=true。正在响的也能取消。（取消主页计时器用 self.home.timer，取消日常提醒用 self.home.reminder）',
        'inputSchema': {'type': 'object',
                        'properties': {'id': {'type': 'integer'}, 'all': {'type': 'boolean'},
                                       'kind': {'type': 'string', 'enum': ['timer', 'alarm', 'reminder']}}},
    },
    {
        'name': 'self.alarm.snooze',
        'description': '再睡一会儿：用户叫停刚响的闹钟后说「再睡 10 分钟」「过 5 分钟再叫我」时调用，'
                       '让正在响或 15 分钟内响过的那一条过 minutes 分钟（默认 10）再响一次，内容和循环都不变。'
                       '返回 success=false 表示没有这样的一条，这时问用户要不要设一个几分钟后的闹钟。',
        'inputSchema': {'type': 'object',
                        'properties': {'minutes': {'type': 'integer', 'minimum': 1, 'maximum': 60}}},
    },
    {
        'name': 'self.alarm.set_volume',
        'description': '设置闹钟音量（倒计时、闹钟、提醒响铃的音量，和平时的设备音量分开），两个参数只传一个：'
                       '「闹钟声音大一点」change=10，「闹钟音量调到 80」volume=80。平时说话的音量用 self.audio_speaker.set_volume。',
        'inputSchema': {'type': 'object',
                        'properties': {'volume': {'type': 'integer', 'minimum': 0, 'maximum': 100},
                                       'change': {'type': 'integer', 'minimum': -100, 'maximum': 100}}},
    },
    {
        'name': 'self.alarm.get_volume',
        'description': '读取闹钟音量（0-100）。',
        'inputSchema': {'type': 'object', 'properties': {}},
    },
    *bridge.MUSIC_TOOLS,
]

ALARM_WHEN = ('hours', 'minutes', 'seconds', 'time', 'date', 'days_from_today')


def _alarm_args(args):
    """self.alarm.create's arguments as Client.create_alarm takes them."""
    rule = args.get('repeat')
    if isinstance(rule, dict):
        repeat = dict(rule)
        if repeat.get('days') is None and args.get('weekdays') is not None:
            repeat['days'] = args.get('weekdays')
        if repeat.get('day') is None and args.get('month_day') is not None:
            repeat['day'] = args.get('month_day')
    elif rule:
        repeat = {'type': rule, 'days': args.get('weekdays'), 'day': args.get('month_day')}
    else:
        repeat = None
    return {'kind': args.get('kind'), 'label': args.get('label') or '', 'say': args.get('say') or '',
            'repeat': repeat, **{k: args[k] for k in ALARM_WHEN if args.get(k) is not None}}


def _brief(view):
    return {k: view[k] for k in ('id', 'type', 'label', 'when', 'in', 'repeat') if view.get(k) not in (None, '')}


_VOL_RE = re.compile(r'([\d.]+)')
_ORIG_SUBPROC_EXEC = asyncio.create_subprocess_exec
_VOL_MEMO = [0.0, None]


async def _wpctl_rc(*args):
    try:
        p = await asyncio.create_subprocess_exec(
            'wpctl', *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except OSError:
        return -1, ''
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout=5.0)
        return p.returncode, out.decode()
    except BaseException as exc:
        try:
            p.kill()
        except ProcessLookupError:
            pass
        try:
            await p.wait()
        except Exception:
            pass
        if isinstance(exc, asyncio.TimeoutError):
            return -1, ''
        raise


async def _wpctl(*args):
    return (await _wpctl_rc(*args))[1]


_ORIG_WPCTL_CODE = _wpctl.__code__


async def sink_ready():
    out = await _wpctl('inspect', '@DEFAULT_AUDIO_SINK@')
    return bool(out and 'auto_null' not in out)


async def get_volume():
    use_memo = (_wpctl.__code__ is _ORIG_WPCTL_CODE and asyncio.create_subprocess_exec is _ORIG_SUBPROC_EXEC)
    if use_memo and _VOL_MEMO[1] is not None and (time.monotonic() - _VOL_MEMO[0]) < 1.5:
        return _VOL_MEMO[1]
    m = _VOL_RE.search(await _wpctl('get-volume', '@DEFAULT_AUDIO_SINK@'))
    vol = round(float(m.group(1)) * 100) if m else None
    if use_memo and vol is not None:
        _VOL_MEMO[0] = time.monotonic()
        _VOL_MEMO[1] = vol
    return vol


async def set_volume(volume):
    v = max(0, min(100, int(volume)))
    if _wpctl.__code__ is _ORIG_WPCTL_CODE and asyncio.create_subprocess_exec is _ORIG_SUBPROC_EXEC:
        rc, _ = await _wpctl_rc('set-volume', '@DEFAULT_AUDIO_SINK@', f'{v / 100:.2f}')
        if rc == 0:
            _VOL_MEMO[0] = time.monotonic()
            _VOL_MEMO[1] = v
        else:
            _VOL_MEMO[0] = 0.0
            _VOL_MEMO[1] = None
        return
    await _wpctl('set-volume', '@DEFAULT_AUDIO_SINK@', f'{v / 100:.2f}')


def _dumps(value):
    return json.dumps(value, ensure_ascii=False)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ('true', '1', 'yes')
    return False


async def handle(payload, client=None):
    """One JSON-RPC request from the hub; returns the reply payload (None for notifications)."""
    if not isinstance(payload, dict):
        return None
    raw_params = payload.get('params')
    params = raw_params if isinstance(raw_params, dict) else {}
    method, req_id = payload.get('method'), payload.get('id')
    if req_id is None:
        return None

    def result(value):
        return {'jsonrpc': '2.0', 'id': req_id, 'result': value}

    def error(message):
        return {'jsonrpc': '2.0', 'id': req_id, 'error': {'code': -32601, 'message': message}}

    if method == 'initialize':
        return result({'protocolVersion': '2024-11-05', 'capabilities': {'tools': {}},
                       'serverInfo': {'name': 'thinksmart-client', 'version': '0.1.0'}})
    if method == 'tools/list':
        return result({'tools': TOOLS})
    if method == 'tools/call':
        name = params.get('name')
        raw_args = params.get('arguments')
        if isinstance(raw_args, str):
            try:
                raw_args = json.loads(raw_args)
            except Exception:
                raw_args = {}
        args = raw_args if isinstance(raw_args, dict) else {}
        if name == 'self.music.control' and client and str(args.get('action') or '').strip().lower() in ('close_ui', 'close', 'home', 'back', 'exit', '回主页', '主界面'):
            try:
                return result({'content': [{'type': 'text', 'text': _dumps(client.navigate_screen('home'))}], 'isError': False})
            except Exception as e:
                log.exception('music close_ui navigate failed')
                return result({'content': [{'type': 'text', 'text': str(e)}], 'error': str(e), 'isError': True})
        if name in bridge._MY_TOOLS:
            try:
                txt = await bridge.dispatch_ecosystem_tool(name, args)
                return result({'content': [{'type': 'text', 'text': txt}], 'isError': False})
            except Exception as e:
                log.exception('ecosystem tool %s failed', name)
                return result({'content': [{'type': 'text', 'text': str(e)}], 'error': str(e), 'isError': True})
        try:
            if name == 'self.audio_speaker.set_volume' and client:
                raw_vol = args.get('volume')
                raw_chg = args.get('change')
                if (raw_vol is None or isinstance(raw_vol, bool)) and (raw_chg is None or isinstance(raw_chg, bool)):
                    raise ValueError('要传有效的 volume 或 change 参数')
                if raw_vol is not None and not isinstance(raw_vol, bool):
                    target_vol = raw_vol
                else:
                    f_chg = float(raw_chg)
                    if not math.isfinite(f_chg):
                        raise ValueError('change 必须是有限数字')
                    cur_v = await client.device_volume()
                    base_v = cur_v if isinstance(cur_v, (int, float)) else getattr(client, 'volume', 50)
                    target_vol = max(0, min(100, int(round(base_v + f_chg))))
                text = json.dumps({'success': True, 'volume': await client.set_volume(target_vol, 'voice')})
            elif name == 'self.audio_speaker.get_volume' and client:
                text = json.dumps({'volume': await client.device_volume()})
            elif name == 'self.screen.set_brightness' and client:
                if any(args.get(k) is not None for k in ('power', 'theme', 'auto_brightness')):
                    text = _dumps(await client.control_display(
                        power=args.get('power'),
                        auto_brightness=_as_bool(args.get('auto_brightness')) if 'auto_brightness' in args else None,
                        theme=args.get('theme'),
                        level=args.get('brightness'),
                        change=args.get('change'),
                    ))
                else:
                    text = json.dumps({'success': True, **await client.set_brightness(
                        level=args.get('brightness'), change=args.get('change'))})
            elif name == 'self.screen.display' and client:
                ab_arg = _as_bool(args.get('auto_brightness')) if args.get('auto_brightness') is not None else None
                text = _dumps(await client.control_display(
                    power=args.get('power'),
                    auto_brightness=ab_arg,
                    theme=args.get('theme'),
                    level=args.get('brightness'),
                    change=args.get('change'),
                ))
            elif name == 'self.screen.get_brightness' and client:
                text = json.dumps(client.brightness())
            elif name == 'self.screen.navigate' and client:
                text = _dumps(client.navigate_screen(
                    page=args.get('page', 'home'),
                    section=args.get('section'),
                    city=args.get('city'),
                    query=args.get('query'),
                ))
            elif name == 'self.alarm.create' and client:
                # 线上真实语音会话若误把纯倒计时发给 self.alarm.create(kind='timer')，优先桥接到主页大屏圆环计时器
                if (
                    args.get('kind') == 'timer'
                    and not args.get('time')
                    and not args.get('date')
                    and args.get('days_from_today') is None
                    and not args.get('repeat')
                    and not any(isinstance(args.get(k), bool) for k in ('hours', 'minutes', 'seconds'))
                    and getattr(getattr(client, 'hub', None), 'connected', False)
                ):
                    try:
                        raw_s = (
                            float(args.get('hours') or 0) * 3600
                            + float(args.get('minutes') or 0) * 60
                            + float(args.get('seconds') or 0)
                        )
                        tot_s = int(round(raw_s)) if math.isfinite(raw_s) else -1
                    except (TypeError, ValueError, OverflowError):
                        tot_s = -1
                    if 5 <= tot_s <= 10800:
                        try:
                            htxt = await bridge.dispatch_ecosystem_tool('self.home.timer', {
                                'action': 'start',
                                'mode': 'countdown',
                                'seconds': tot_s,
                                'label': str(args.get('label') or '').strip()[:24],
                            })
                            h_ok = False
                            if isinstance(htxt, str) and htxt.strip():
                                if htxt.lstrip().startswith('{'):
                                    try:
                                        hj = json.loads(htxt)
                                        h_ok = isinstance(hj, dict) and hj.get('ok') is not False and not hj.get('error')
                                    except Exception:
                                        h_ok = False
                                else:
                                    h_ok = ('失败' not in htxt and '不可用' not in htxt)
                            if h_ok:
                                return result({'content': [{'type': 'text', 'text': _dumps({
                                    'success': True, 'routed': 'self.home.timer',
                                    'type': '主页倒计时', 'seconds': tot_s,
                                    'label': str(args.get('label') or '').strip(), 'message': htxt,
                                })}], 'isError': False})
                        except Exception:
                            pass
                text = _dumps({'success': True, **_brief(await client.create_alarm(**_alarm_args(args)))})
            elif name == 'self.alarm.list' and client:
                view = client.alarm_view()
                items = [_brief(i) for i in view['items'] if not args.get('kind') or i['kind'] == args['kind']]
                if args.get('kind') in (None, 'timer') and getattr(getattr(client, 'hub', None), 'connected', False):
                    ht = await asyncio.get_running_loop().run_in_executor(None, bridge.get_home_desk_timer)
                    if isinstance(ht, dict) and not (args.get('kind') == 'timer' and ht.get('mode') == 'stopwatch'):
                        rem_s = int(round(float(ht.get('remaining') or 0)))
                        el_s = int(round(float(ht.get('elapsed') or 0)))
                        items.insert(0, {
                            'id': 0,
                            'type': '主页正向计时' if ht.get('mode') == 'stopwatch' else '主页倒计时',
                            'phase': ht.get('phase'),
                            **(
                                {'elapsed_seconds': el_s}
                                if ht.get('mode') == 'stopwatch'
                                else {'in': f'{rem_s // 60}分{rem_s % 60}秒' if rem_s >= 60 else f'{rem_s}秒', 'remaining_seconds': rem_s}
                            ),
                            **({'label': ht['label']} if ht.get('label') else {}),
                        })
                text = _dumps({'items': items, 'missed_recently': len(view['missed']),
                               **({} if view['synced'] else {'note': '设备时间还没同步，闹钟暂停中'})})
            elif name == 'self.alarm.cancel' and client:
                all_flag = _as_bool(args.get('all'))
                raw_id = args.get('id')
                is_timer_kind = args.get('kind') == 'timer'
                if all_flag or (is_timer_kind and raw_id is None):
                    ids = [
                        i['id'] for i in client.alarm_view()['items']
                        if (not args.get('kind') or i['kind'] == args['kind'])
                        and not str(i.get('label') or '').startswith('吃药提醒 · ')
                    ]
                elif raw_id is not None:
                    if isinstance(raw_id, bool):
                        raise ValueError('id 要是整数')
                    if isinstance(raw_id, float) and not raw_id.is_integer():
                        raise ValueError('id 要是整数')
                    try:
                        ids = [int(raw_id)]
                    except (TypeError, ValueError, OverflowError):
                        raise ValueError('id 要是整数') from None
                else:
                    raise ValueError('要传 id，或者 all=true')
                gone = [_brief(v) for v in [await client.delete_alarm(i) for i in ids if i != 0] if v]
                want_home_timer = (
                    (all_flag and args.get('kind') in (None, 'timer'))
                    or (is_timer_kind and raw_id is None and not gone)
                    or raw_id == 0
                )
                if want_home_timer and getattr(getattr(client, 'hub', None), 'connected', False):
                    def _probe_ht():
                        try:
                            return bridge.get_home_desk_timer(include_done=True)
                        except TypeError:
                            return bridge.get_home_desk_timer()
                    ht = await asyncio.get_running_loop().run_in_executor(None, _probe_ht)
                    if isinstance(ht, dict) and not (is_timer_kind and ht.get('mode') == 'stopwatch'):
                        htxt = await bridge.dispatch_ecosystem_tool('self.home.timer', {'action': 'stop'})
                        gone.append({
                            'id': 0,
                            'type': '主页正向计时' if ht.get('mode') == 'stopwatch' else '主页倒计时',
                            **({'label': ht['label']} if ht.get('label') else {}),
                            'message': htxt,
                        })
                text = _dumps({'success': True, 'cancelled': gone} if gone or all_flag else
                              {'success': False, 'reason': '当前没有正在运行的倒计时' if raw_id is None else f"没有 id 为 {raw_id} 的，先用 self.alarm.list 查"})
            elif name == 'self.alarm.snooze' and client:
                raw_min = args.get('minutes')
                if raw_min is None:
                    minutes = 10
                elif isinstance(raw_min, bool):
                    raise ValueError('延后时间要在 1 到 60 分钟之间')
                else:
                    try:
                        f_min = float(raw_min)
                    except (TypeError, ValueError, OverflowError):
                        raise ValueError('延后时间要在 1 到 60 分钟之间') from None
                    if not math.isfinite(f_min) or not f_min.is_integer() or not 1 <= int(f_min) <= 60:
                        raise ValueError('延后时间要在 1 到 60 分钟之间')
                    minutes = int(f_min)
                found = await client.snooze_alarm(minutes)
                text = _dumps({'success': True, 'minutes': minutes, 'snoozed': [_brief(v) for v in found]} if found else
                              {'success': False, 'reason': '现在没有正在响、也没有 15 分钟内响过的闹钟',
                               'suggest': f'问用户要不要设一个 {minutes} 分钟后的闹钟（self.alarm.create）'})
            elif name == 'self.alarm.set_volume' and client:
                if args.get('volume') is None and args.get('change') is None:
                    raise ValueError('要传 volume 或 change')
                text = json.dumps({'success': True, 'volume': await client.set_alarm_volume(
                    volume=args.get('volume'), change=args.get('change'))})
            elif name == 'self.alarm.get_volume' and client:
                text = json.dumps({'volume': client.alarm_volume})
            else:
                return error(f'Unknown tool: {name}')
        except Exception as e:
            log.exception('tool %s failed', name)
            return result({'content': [{'type': 'text', 'text': str(e)}], 'error': str(e), 'isError': True})
        return result({'content': [{'type': 'text', 'text': text}], 'isError': False})
    return error(f'Method not implemented: {method}')

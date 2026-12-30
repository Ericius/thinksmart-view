/* HA Admin Console — mirrors ThinkSmart View tablet cards with full live remote control. */
(() => {
  'use strict';
  const style = `
#haAdminCard .hc-kpi-row{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:12px}
#haAdminCard .hc-kpi{display:flex;flex-direction:column;align-items:flex-start;gap:2px;padding:10px 12px;border-radius:14px;border:1px solid var(--line);background:var(--surface-2);text-align:left;min-height:60px}
#haAdminCard .hc-kpi strong{font-size:20px;line-height:1.2;font-variant-numeric:tabular-nums}
#haAdminCard .hc-kpi span{font-size:12px;color:var(--muted)}
#haAdminCard .hc-kpi[aria-pressed=true]{background:var(--acc-soft);border-color:var(--accent);color:var(--acc-ink)}
#haAdminCard .hc-kpi.warn strong{color:var(--bad-ink)}
#haAdminCard .hc-kpi.ok strong{color:var(--ok-ink)}
#haAdminCard .hc-scenes{display:flex;gap:8px;overflow:auto hidden;scrollbar-width:none;padding:2px 0;margin-top:12px}
#haAdminCard .hc-scenes::-webkit-scrollbar{display:none}
#haAdminCard .hc-sc-btn{flex:0 0 auto;min-height:46px;padding:8px 16px;border-radius:16px;border:0;font-size:14px;font-weight:700;display:inline-flex;align-items:center;gap:8px;color:#fff;background:linear-gradient(115deg,#8b5a34,#b87a4b)}
#haAdminCard .hc-sc-btn[data-art=movie]{background:linear-gradient(115deg,#43487d,#656db0)}
#haAdminCard .hc-sc-btn[data-art=night]{background:linear-gradient(115deg,#254c66,#3f789a)}
#haAdminCard .hc-sc-btn:disabled{opacity:.45;cursor:default}
#haAdminCard .hc-bar-row{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px}
#haAdminCard .hc-pills{display:flex;gap:6px;overflow:auto hidden;scrollbar-width:none;flex:1 1 200px;min-width:0}
#haAdminCard .hc-pills::-webkit-scrollbar{display:none}
#haAdminCard .hc-pill{flex:none;min-height:36px;padding:0 12px;border-radius:18px;border:1px solid var(--line);background:var(--surface-2);color:var(--muted);font-size:13px;font-weight:700;white-space:nowrap}
#haAdminCard .hc-pill[aria-pressed=true]{background:var(--accent);color:var(--on-fill);border-color:transparent}
#haAdminCard .hc-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start;gap:10px;margin-top:12px}
#haAdminCard .hc-card{--hc-tone:var(--accent);--hc-soft:var(--acc-soft);display:flex;flex-direction:column;gap:10px;padding:14px;border-radius:18px;border:1px solid var(--line);background:var(--surface);min-width:0}
#haAdminCard .hc-card[data-tone=gold]{--hc-tone:#b87400;--hc-soft:#f7e8c8}
#haAdminCard .hc-card[data-tone=blue]{--hc-tone:#1565a8;--hc-soft:#d9ecfc}
#haAdminCard .hc-card[data-tone=lilac]{--hc-tone:#6b46b5;--hc-soft:#ebe3fa}
#haAdminCard .hc-card[data-tone=red]{--hc-tone:var(--bad-ink);--hc-soft:var(--bad-soft);border-color:var(--bad-line,var(--bad-ink))}
#haAdminCard .hc-card.is-on:not([data-tone=red]){border-color:var(--hc-tone)}
#haAdminCard .hc-card.is-off{--hc-tone:var(--muted);--hc-soft:var(--surface-2)}
#haAdminCard .hc-card.is-muted{opacity:.76}
#haAdminCard .hc-card.is-lead{grid-column:1/-1}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]) #haAdminCard .hc-card[data-tone=gold]{--hc-tone:#f6c85e;--hc-soft:#3d311a}:root:not([data-theme=light]) #haAdminCard .hc-card[data-tone=blue]{--hc-tone:#7cc4ff;--hc-soft:#1a3147}:root:not([data-theme=light]) #haAdminCard .hc-card[data-tone=lilac]{--hc-tone:#c5a8ff;--hc-soft:#2d2444}}
:root[data-theme=dark] #haAdminCard .hc-card[data-tone=gold]{--hc-tone:#f6c85e;--hc-soft:#3d311a}
:root[data-theme=dark] #haAdminCard .hc-card[data-tone=blue]{--hc-tone:#7cc4ff;--hc-soft:#1a3147}
:root[data-theme=dark] #haAdminCard .hc-card[data-tone=lilac]{--hc-tone:#c5a8ff;--hc-soft:#2d2444}
#haAdminCard .hc-hd{display:flex;align-items:center;gap:10px;min-width:0}
#haAdminCard .hc-ic{width:40px;height:40px;border-radius:13px;background:var(--hc-soft);color:var(--hc-tone);display:grid;place-items:center;flex:none}
#haAdminCard .hc-ic svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}
#haAdminCard .hc-meta{flex:1;min-width:0}
#haAdminCard .hc-meta b{display:block;font-size:15px;line-height:1.3;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .hc-meta small{display:block;font-size:12px;color:var(--muted);line-height:1.35;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .hc-card[data-tone=red] .hc-meta small{color:var(--bad-ink);font-weight:700}
#haAdminCard .hc-hd-act{display:flex;align-items:center;gap:6px;flex:none}
#haAdminCard .hc-more-btn{width:34px;height:34px;border-radius:10px;border:1px solid var(--line);background:var(--surface-2);color:var(--muted);display:grid;place-items:center;font-size:16px;font-weight:700;padding:0}
#haAdminCard .hc-more-btn[aria-expanded=true]{background:var(--acc-soft);color:var(--acc-ink);border-color:var(--accent)}
#haAdminCard .hc-ro-tag{font-size:12px;font-weight:700;padding:3px 8px;border-radius:10px;background:var(--surface-2);color:var(--muted)}
#haAdminCard .hc-metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
#haAdminCard .hc-metrics:has(>:only-child){grid-template-columns:minmax(0,1fr)}
#haAdminCard .hc-m{padding:8px 10px;border-radius:12px;background:var(--surface-2);min-width:0}
#haAdminCard .hc-m span{display:block;font-size:12px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .hc-m b{display:block;font-size:18px;line-height:1.3;font-variant-numeric:tabular-nums;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .hc-m.alert b{color:var(--bad-ink)}
#haAdminCard .hc-step{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:4px;border-radius:14px;background:var(--surface-2)}
#haAdminCard .hc-step button{width:42px;height:38px;border-radius:10px;border:1px solid var(--line);background:var(--surface);font-size:18px;font-weight:700;display:grid;place-items:center;flex:none}
#haAdminCard .hc-step b{font-size:18px;font-variant-numeric:tabular-nums;text-align:center;flex:1;min-width:0}
#haAdminCard .hc-chips{display:flex;flex-wrap:wrap;gap:6px}
#haAdminCard .hc-chips:has(>button:nth-child(5):last-child){display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:5px}
#haAdminCard .hc-chips button{flex:1 1 56px;min-height:36px;padding:0 6px;border-radius:11px;border:1px solid var(--line);background:var(--surface-2);font-size:13px;font-weight:700;white-space:nowrap}
#haAdminCard .hc-chips:has(>button:nth-child(5):last-child) button{padding:0 3px;font-size:12px}
#haAdminCard .hc-chips button[aria-pressed=true]{background:var(--accent);color:var(--on-fill);border-color:transparent}
#haAdminCard .hc-slider-row{display:flex;align-items:center;gap:10px}
#haAdminCard .hc-slider-row input[type=range]{flex:1;min-width:0;accent-color:var(--hc-tone);height:32px;cursor:pointer}
#haAdminCard .hc-slider-row output{min-width:44px;text-align:right;font-size:13px;font-weight:700;color:var(--hc-tone);font-variant-numeric:tabular-nums}
#haAdminCard .hc-prog-wrap{display:grid;gap:4px}
#haAdminCard .hc-prog-lbl{display:flex;justify-content:space-between;font-size:12px;color:var(--muted)}
#haAdminCard .hc-prog{height:8px;border-radius:6px;background:var(--surface-2);overflow:hidden}
#haAdminCard .hc-prog i{display:block;height:100%;border-radius:6px;background:var(--hc-tone)}
#haAdminCard .hc-spec{height:8px;border-radius:6px;background:linear-gradient(90deg,#ffb14b,#ffe0a9,#fff7e0,#dcefff,#a6d6ff)}
#haAdminCard .hc-card.is-off .hc-spec{opacity:.4}
#haAdminCard .hc-dot{display:inline-block;width:11px;height:11px;border-radius:50%;background:var(--dot);border:1px solid rgba(0,0,0,.2);vertical-align:-1px;margin-right:5px}
#haAdminCard .hc-note{font-size:13px;color:var(--muted);line-height:1.4;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .hc-branches{display:grid;gap:6px}
#haAdminCard .hc-br{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:7px 10px;border-radius:12px;background:var(--surface-2)}
#haAdminCard .hc-br span{font-size:13px;font-weight:700;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#haAdminCard .hc-br small{font-size:12px;color:var(--muted);margin-left:6px;font-weight:400}
#haAdminCard .hc-drawer{display:grid;gap:10px;padding-top:10px;border-top:1px solid var(--line)}
#haAdminCard .hc-dsec{display:grid;gap:6px}
#haAdminCard .hc-dlbl{display:flex;justify-content:space-between;align-items:center;font-size:12px;font-weight:700;color:var(--muted)}
#haAdminCard .hc-swatches{display:grid;grid-template-columns:repeat(8,minmax(0,1fr));gap:6px}
#haAdminCard .hc-swatches button{height:32px;border-radius:10px;border:2px solid rgba(0,0,0,.15);background:var(--sw);padding:0}
#haAdminCard .hc-swatches button[aria-pressed=true]{outline:2px solid var(--text);outline-offset:1px}
#haAdminCard .hc-foot{display:flex;align-items:center;justify-content:space-between;gap:8px;padding-top:6px;border-top:1px dashed var(--line);font-size:12px;color:var(--muted)}
@media(max-width:720px){
 #haAdminCard .hc-grid{grid-template-columns:minmax(0,1fr)}
 #haAdminCard .hc-kpi-row{grid-template-columns:repeat(2,minmax(0,1fr))}
 #haAdminCard .hc-swatches{grid-template-columns:repeat(4,minmax(0,1fr))}
}
`;

  const MODES = {
    auto:'自动',cool:'制冷',heat:'制热',dry:'除湿',fan_only:'送风',heat_cool:'冷暖',
    high:'高风',medium:'中风',middle:'中风',mid:'中风',low:'低风',silent:'静音',quiet:'静音',
    diffuse:'柔风',turbo:'强劲',vertical:'上下',horizontal:'左右',both:'上下左右',on:'开启',off:'关闭',
    eco:'节能',none:'无',sleep:'睡眠',comfort:'舒适',boost:'强劲',away:'离家',home:'在家',
    normal:'标准',standard:'标准',natural:'自然风',nature:'自然风',breeze:'微风',smart:'智能',
    favorite:'最爱',idle:'待机',standby:'待机',performance:'高效',high_demand:'强力',
    electric:'电加热',gas:'燃气',heat_pump:'热泵',forward:'正转',reverse:'反转',
    one:'单曲',all:'列表',left:'向左',right:'向右',center:'居中',error:'异常',
  };
  const modeTxt = v => { const k = String(v || '').toLowerCase(); return Object.hasOwn(MODES, k) ? MODES[k] : String(v || ''); };
  const BINARY = {
    smoke:['检测到烟雾','正常'],moisture:['检测到水浸','正常'],gas:['检测到气体','正常'],
    carbon_monoxide:['一氧化碳报警','正常'],heat:['过热','正常'],tamper:['防拆报警','正常'],
    safety:['异常','正常'],problem:['异常','正常'],battery:['低电量','正常'],connectivity:['已连接','已断开'],
    opening:['已打开','已关闭'],occupancy:['有人','无人'],presence:['在家','离家'],motion:['有移动','无移动'],
    lock:['未锁定','已锁定'],running:['运行中','已停止'],plug:['已插入','已拔出'],vibration:['有振动','无振动'],
  };
  const HAZARD = new Set(['smoke','moisture','gas','carbon_monoxide','problem','tamper','safety','heat']);
  const PATHS = {
    light:'M9 18h6M10 21h4M9 15c0-2-3-3-3-7a6 6 0 0 1 12 0c0 4-3 5-3 7z',
    climate:'M4 4h16a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M5 14v-3h14v3M8 17l-1 3m5-3v4m4-4 1 3',
    cover:'M2 4h20M4 4v16l6-2V4m10 0v16l-6-2V4M7 4v8m10-8v8',
    fan:'M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0M12 10c0-5 3-9 6-7 3 3-2 7-6 7M14 12c5 0 9 3 7 6-3 3-7-2-7-6M12 14c0 5-3 9-6 7-3-3 2-7 6-7M10 12c-5 0-9-3-7-6 3-3 7 2 7 6',
    media:'M2 4h20v14H2zM9 21h6M10 8l5 3-5 3z',
    vacuum:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M5 15a8 8 0 0 0 14 0M14 9a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
    water_heater:'M12 2c1 6-6 9-6 14a6 6 0 0 0 12 0c0-3-1-6-3-7l-1 5z',
    humidifier:'M12 2C9 6 5 10 5 15a7 7 0 1 0 14 0c0-5-4-9-7-13M9 15a3 3 0 0 0 3 3',
    lock:'M6 10h12a2 2 0 0 1 2 2v9H4v-9a2 2 0 0 1 2-2M7 10V7a5 5 0 1 1 10 0v3M12 14v3',
    camera:'M2 5h13v14H2zM15 10l7-4v12l-7-4',
    alarm:'M6 16h12l-1-3V9a5 5 0 0 0-10 0v4zM10 20q2 2 4 0',
    valve:'M6 3h12M12 3v6M3 9l18 10V9L3 19z',
    plug:'M8 3v5m8-5v5M5 8h14v3a7 7 0 0 1-14 0zM12 18v3',
    switch:'M12 3v9m-5-6a8 8 0 1 0 10 0',
    temperature:'M9 14V5a3 3 0 0 1 6 0v9a5 5 0 1 1-6 0M12 9v8',
    energy:'M14 2 4 14h7l-1 8 10-12h-7z',
    fridge:'M5 2h14v20H5zM5 10h14M8 6v1M8 13v3',
    laundry:'M4 2h16v20H4zM4 7h16M16 14a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
    sensor:'M2 12h5l3-8 4 16 3-8h5',
    number:'M3 8h5m4 0h9M3 16h10m4 0h4M8 5v6h4V5zM13 13v6h4v-6z',
    select:'M3 5h18v14H3zM8 10l4 4 4-4',
    scene:'M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z',
    warn:'M12 3 2 21h20ZM12 9v5m0 3v.1',
  };
  const COLORS = [[255,74,59,'红'],[255,146,32,'橙'],[255,226,60,'黄'],[67,211,96,'绿'],[28,210,218,'青'],[35,117,255,'蓝'],[148,74,255,'紫'],[255,67,153,'粉']];

  const num = v => v != null && v !== '' && Number.isFinite(Number(v));
  const attrs = e => e?.attributes || {};
  const cls = e => String(attrs(e).device_class || '').replace(/^(door|window|garage_door)$/, 'opening');
  const rawLbl = e => e?.device?.label || e?.friendly_name || e?.name || '';
  const isStrictAux = e => /指示灯|提示音|蜂鸣器|静音|童锁|定时|工作日|时段|闹钟|屏显|断电记忆|(?:^|[ _-])(?:indicator|backlight|child lock|beep|mute|status[ _-]?led|power[ _-]?led|indicator[ _-]?led|led[ _-]?indicator|timer)(?:$|[ _-])/i.test(rawLbl(e));
  const isAux = e => isStrictAux(e) || /夜灯|氛围灯|灯效|电辅热|负离子|防直吹|自清洁|节能模式|睡眠模式|干燥|杀菌|除菌|除湿|新风|加湿|净化|除味|警戒|移动侦测|录像|隐私/.test(rawLbl(e));
  const isSetting = e => /^(input_)?(number|select)$/.test(e.domain);
  const supports = (e, bit) => attrs(e).supported_features == null || !!(attrs(e).supported_features & bit);
  const hasCtrl = (e, k) => Array.isArray(e.panel_controls) && e.panel_controls.includes(k);
  const tempUnit = e => attrs(e).temperature_unit === '°F' ? '°F' : '°C';
  const iconSvg = k => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${PATHS[k] || PATHS.sensor}"/></svg>`;

  function cleanLabel(e) {
    if (e.device?.alias) return e.device.alias;
    const n = rawLbl(e).replace(/^(?:温湿度传感器|环境参数|电视控制|BLE本地控制|播放控制|智能音箱|摄像机控制|开关) +/i, '');
    if (/^(电源|总开关|开关|开关机状态|开关状态|开关机|power|onoff|outlet|switch|main switch)$/i.test(n)) return '电源';
    if (/剩余电量百分比/.test(n)) return '电池电量';
    if (/^门 工作状态/.test(n)) return '门状态';
    if (/^室内PM2[.]5实际值/i.test(n)) return 'PM2.5';
    if (/^室内PM2[.]5等级/i.test(n)) return 'PM2.5等级';
    return n.replace(/^温度值$/, '温度').replace(/^当前室内温度$/, '室温').replace(/^相对湿度$/, '湿度')
      .replace(/^目标温度$/, '设定温度').replace(/功能状态$/, '') || e.name || e.entity_id;
  }

  function readout(e) {
    if (e.missing) return '未在 HA 找到';
    if (e.state === 'unknown') return '未知';
    if (e.unavailable) return '离线';
    const k = cls(e);
    if (e.domain === 'binary_sensor' && ['on', 'off'].includes(e.state) && Object.hasOwn(BINARY, k))
      return BINARY[k][e.state === 'on' ? 0 : 1];
    if (e.domain === 'lock' && e.state === 'jammed') return '锁舌卡住';
    if (e.domain === 'vacuum' && e.state === 'error') return '设备异常';
    if (e.domain === 'water_heater' && (!e.state_text || e.state_text === e.state)) return modeTxt(e.state);
    return e.state_text || e.state || '未知';
  }

  function lowBat(e) {
    const a = attrs(e);
    return !e.unavailable && e.domain === 'sensor' && a.unit_of_measurement === '%' &&
      (cls(e) === 'battery' || /电量|电池/.test(rawLbl(e))) && num(e.state) && +e.state >= 0 && +e.state <= 20;
  }

  function warnOf(e) {
    if (e.unavailable) return '';
    const k = cls(e);
    if (lowBat(e)) return '电量偏低';
    if (e.domain === 'binary_sensor' && e.state === 'on' && (HAZARD.has(k) || k === 'battery')) return readout(e);
    if (e.domain === 'alarm_control_panel' && e.state === 'triggered') return '警报触发';
    if (e.domain === 'lock' && e.state === 'jammed') return '锁舌卡住';
    if (e.domain === 'vacuum' && e.state === 'error') return '设备异常';
    return '';
  }

  function rankOf(e) {
    const d = e.domain;
    if (d === 'climate') return 0;
    if (['lock','camera','alarm_control_panel','valve','water_heater','vacuum','cover','humidifier','media_player','fan'].includes(d)) return 1;
    if (d === 'light' && !isAux(e)) return 2;
    if (d === 'switch' && !isAux(e) && /^(?:power|main switch|开关|电源|总开关|开关机状态|开关机)$/i.test(rawLbl(e))) return 3;
    if (d === 'light' || d === 'switch') return isAux(e) ? 6 : 5;
    if (isSetting(e)) return 7;
    if (d === 'button') return 9;
    return 8;
  }

  function kindOf(e, name, items) {
    const d = e.domain;
    if (d === 'media_player' || (items.some(x => x.domain === 'button' && /播放控制|电视控制/.test(rawLbl(x))) && /电视|音箱|音响|播放器/.test(name))) return 'media';
    if (['camera','lock','valve','climate','water_heater','fan','vacuum','cover','humidifier'].includes(d)) return d;
    if (d === 'alarm_control_panel') return 'alarm';
    if (d === 'light' && !isAux(e)) return 'light';
    if (e.device?.kind && !['scene','media'].includes(e.device.kind)) return e.device.kind;
    if (/门锁/.test(name)) return 'lock';
    if (/冰箱/.test(name)) return 'fridge';
    if (/洗衣|干衣|洗碗/.test(name)) return 'laundry';
    if (d === 'switch' && (cls(e) === 'outlet' || /排插|插座/.test(name))) return 'plug';
    if (isSetting(e)) return d.replace(/^input_/, '');
    if (items.some(x => x.domain === 'binary_sensor' && HAZARD.has(cls(x))) || /水浸|烟雾/.test(name)) return 'alarm';
    if (items.some(x => cls(x) === 'temperature') || /温湿度/.test(name)) return 'temperature';
    if (['energy','power','current','voltage'].includes(cls(e))) return 'energy';
    return e.icon_kind || d;
  }

  function packCards(rows) {
    const map = new Map();
    const scenes = [];
    for (const e of rows) {
      if (e.domain === 'scene') { scenes.push(e); continue; }
      const k = e.device?.key ? 'd:' + e.device.key : 'e:' + e.entity_id;
      if (!map.has(k)) map.set(k, []);
      map.get(k).push(e);
    }
    const cards = [...map.values()].map(items => {
      const e = items.reduce((p, x) => rankOf(x) < rankOf(p) ? x : p);
      const d = e.domain, g = e.device;
      const switches = items.filter(x => x.domain === 'switch');
      const rawCh = items.filter(x => x.domain === d);
      const nonAuxCh = rawCh.filter(x => !(rawCh.length > 1 ? isAux(x) : isStrictAux(x)));
      const channels = nonAuxCh.length ? nonAuxCh : rawCh;
      const multi = channels.length > 1 && ['light','cover','fan','climate'].includes(d);
      const mainSw = x => /^(?:电源|开关|总开关|开关机状态|开关状态|开关机|电源开关|插座|插口|power|main switch|switch|onoff|outlet|plug|socket|relay|channel)$/i.test(rawLbl(x));
      const baseKind = kindOf(e, g?.name || e.name || '', items);
      const nonAuxSw = switches.filter(x => !(switches.length > 1 ? isAux(x) : isStrictAux(x)));
      const singlePlug = d === 'switch' && nonAuxSw.length === 1 && !isStrictAux(e) && (['plug','switch'].includes(baseKind) || cls(e) === 'outlet') && !/速冻|速冷|童锁|定时/.test(rawLbl(e));
      const separate = multi || (d === 'switch' && !singlePlug && ((nonAuxSw.length > 1 && !/总开关|main switch/i.test(rawLbl(e))) || !mainSw(e) || isAux(e)));
      let name = g?.name || e.name || e.entity_id;
      if (g?.alias && !separate && (items.length === 1 || (e.controllable && d !== 'button'))) name = g.alias;
      if (!g?.alias && /电视$/.test(name) && name.length > 7 && !/客厅|卧室|书房|餐厅/.test(name)) name = '电视';
      if (g?.area && !g.alias && /^(温湿度传感器|温湿度)$/.test(name)) {
        const place = g.area.split(' · ').pop();
        if (place && place.length <= 6) name = place + '温湿度';
      }
      const groupKind = kindOf(e, name, items);
      const fault = items.find(x => warnOf(x) && cls(x) !== 'battery') || items.find(warnOf);
      const alert = fault ? warnOf(fault) : '';
      const absent = items.filter(x => x.missing).length;
      const down = items.every(x => x.unavailable && !x.missing && x.state !== 'unknown');
      const lockEventOnly = groupKind === 'lock' && items.some(x => !x.unavailable && !x.missing) && !items.some(x => x.missing || (x.unavailable && x.state !== 'unknown'));
      const missing = absent > 0 || (!lockEventOnly && items.some(x => x.unavailable && x.domain !== 'button'));
      const is_on = separate ? channels.some(x => x.is_on && !x.unavailable) : !!e.is_on;
      const controllable = separate ? channels.some(x => x.controllable) : !!e.controllable;
      const unavailable = separate ? channels.every(x => x.unavailable) : (lockEventOnly ? false : !!e.unavailable);
      const area = (g?.area || '').split(' · ').pop() || '';
      return {
        key: g?.key ? 'd:' + g.key : 'e:' + e.entity_id,
        entity_id: e.entity_id, domain: d, name, area, primary: e, members: items, channels,
        groupKind, separate, is_on, alert, down, missing, absent, controllable, unavailable,
      };
    });
    return { cards, scenes };
  }

  function fanSpeeds(e) {
    const step = Number(attrs(e).percentage_step);
    const count = step > 0 ? Math.round(100 / step) : 3;
    if (!supports(e, 1) || count < 2 || (!num(attrs(e).percentage) && attrs(e).supported_features == null)) return [];
    if (count === 2) return [50, 100];
    return [Math.max(1, Math.round(count / 3)), Math.round(2 * count / 3), count].map(n => Math.max(1, Math.floor(n * 100 / count)));
  }

  function climateRange(e) {
    const a = attrs(e), f = tempUnit(e) === '°F';
    const lo = num(a.min_temp) ? Math.max(f ? 41 : 5, +a.min_temp) : (f ? 61 : 16);
    const hi = num(a.max_temp) ? Math.min(f ? 100 : 38, +a.max_temp) : (f ? 90 : 32);
    const step = num(a.target_temp_step) && +a.target_temp_step >= 0.5 && +a.target_temp_step <= 2 ? +a.target_temp_step : 1;
    return { lo, hi, step };
  }

  function mount(root, esc, { getState, sendCmd, refreshLive, goTab, jumpToCard }) {
    let filter = 'all', areaFilter = '', expanded = new Set();

    function toneOf(c) {
      if (c.alert || c.absent) return 'red';
      if (c.down) return 'muted';
      if (c.domain === 'climate' && c.primary.state === 'heat') return 'gold';
      if (['light','energy'].includes(c.groupKind)) return 'gold';
      if (['climate','temperature','fan','fridge','purifier','water_heater'].includes(c.groupKind)) return 'blue';
      if (['lock','alarm','media','camera'].includes(c.groupKind)) return 'lilac';
      return 'mint';
    }

    function cardTypeBadge(c) {
      if (['lock','camera','alarm_control_panel','valve'].includes(c.domain) || (c.groupKind === 'lock' && !c.controllable)) return '只读安全卡';
      if (c.domain === 'climate' && !c.separate) return '大屏主卡';
      if (c.separate) return '分路控制卡';
      if (!c.controllable) return '传感器卡';
      return '标准控制卡';
    }

    function toggleBtn(e, name, off) {
      if (isSetting(e) || !e.controllable || ['button','cover','vacuum','script','automation'].includes(e.domain)) return '';
      if (e.domain === 'media_player' && (!supports(e, e.state === 'off' ? 128 : 256) || ['playing','paused'].includes(e.state))) return '';
      const on = e.domain === 'media_player' ? !['off','unknown','unavailable'].includes(e.state) : !!e.is_on;
      const act = on ? 'turn_off' : 'turn_on';
      return `<button type="button" class="plg-sw${on ? ' on' : ''}" role="switch" aria-checked="${on}"
        aria-label="${esc((on ? '关闭' : '开启') + name)}" data-hc-act="${act}" data-hc-eid="${esc(e.entity_id)}"${off ? ' disabled' : ''}></button>`;
    }

    function renderDrawer(c, off) {
      const e = c.primary, a = attrs(e), d = e.domain, id = esc(e.entity_id);
      const secs = [];
      const chips = (title, act, list, cur, isFx = true, mapFn = modeTxt) => {
        if (!Array.isArray(list) || !list.length) return;
        secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>${esc(title)}</span><span>${esc(mapFn(cur) || '')}</span></div>
          <div class="hc-chips">${list.slice(0, 12).map(v => `<button type="button" data-hc-act="${esc(act)}" data-hc-eid="${id}"
            data-hc-opt="${esc(JSON.stringify(v))}"${isFx ? ' data-hc-fx="1"' : ''} aria-pressed="${v === cur}"${off || (e.state === 'off' && act !== 'heater_mode' && d !== 'light' && !isSetting(e)) ? ' disabled' : ''}>${esc(mapFn(v))}</button>`).join('')}</div></div>`);
      };
      if (d === 'climate') {
        chips('风速', 'set_fan_mode', a.fan_modes, a.fan_mode, false);
        chips('摆风', 'set_swing_mode', a.swing_modes, a.swing_mode, false);
        if (hasCtrl(e, 'climate_swing_h')) chips('左右摆风', 'climate_swing_h', a.swing_horizontal_modes, a.swing_horizontal_mode);
        if (hasCtrl(e, 'climate_preset')) chips('温控预设', 'climate_preset', a.preset_modes, a.preset_mode);
        if (hasCtrl(e, 'climate_humidity')) {
          const hlo = num(a.min_humidity) ? Math.max(0, Math.ceil(+a.min_humidity)) : 30;
          const hhi = num(a.max_humidity) ? Math.min(100, Math.floor(+a.max_humidity)) : 99;
          const hv = num(a.humidity) ? Math.round(+a.humidity) : 50;
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>目标湿度</span><output>${hv}%</output></div>
            <div class="hc-slider-row"><input type="range" min="${hlo}" max="${hhi}" step="1" value="${hv}" data-hc-range="climate_humidity" data-hc-eid="${id}"${off || e.state === 'off' ? ' disabled' : ''}></div></div>`);
        }
      }
      if (d === 'light') {
        if (hasCtrl(e, 'light_kelvin') && num(a.min_color_temp_kelvin) && num(a.max_color_temp_kelvin)) {
          const klo = Math.ceil(+a.min_color_temp_kelvin), khi = Math.floor(+a.max_color_temp_kelvin);
          const kv = num(a.color_temp_kelvin) ? Math.round(+a.color_temp_kelvin) : Math.round((klo + khi) / 2);
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>色温 (${klo}–${khi} K)</span><output>${kv} K</output></div>
            <div class="hc-slider-row"><input type="range" min="${klo}" max="${khi}" step="50" value="${kv}" data-hc-range="light_kelvin" data-hc-eid="${id}"${off ? ' disabled' : ''}></div></div>`);
        }
        if (hasCtrl(e, 'light_rgb')) {
          const cur = Array.isArray(a.rgb_color) && a.rgb_color.length >= 3 ? a.rgb_color : null;
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>快捷颜色</span><span>${e.state === 'on' && a.color_mode === 'color_temp' ? '当前色温' : ''}</span></div>
            <div class="hc-swatches">${COLORS.map(([r,g,b,n]) => {
              const active = cur && Math.abs(cur[0]-r)<=18 && Math.abs(cur[1]-g)<=18 && Math.abs(cur[2]-b)<=18;
              return `<button type="button" aria-label="${n}色" aria-pressed="${!!active}" style="--sw:rgb(${r},${g},${b})"
                data-hc-act="light_rgb" data-hc-eid="${id}" data-hc-opt="${esc(JSON.stringify([r,g,b]))}" data-hc-fx="1"${off ? ' disabled' : ''}></button>`;
            }).join('')}</div></div>`);
        }
        if (hasCtrl(e, 'light_effect')) chips('灯效', 'light_effect', a.effect_list, a.effect, true, x => x);
      }
      if (d === 'cover') {
        if (hasCtrl(e, 'cover_position')) {
          const pos = num(a.current_position) ? Math.round(+a.current_position) : null;
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>快捷开合</span><span>${pos != null ? pos + '%' : ''}</span></div>
            <div class="hc-chips">${[[0,'全关'],[25,'25%'],[50,'50%'],[75,'75%'],[100,'全开']].map(([v,t]) =>
              `<button type="button" data-hc-act="cover_position" data-hc-eid="${id}" data-hc-opt="${v}" data-hc-fx="1" aria-pressed="${pos === v}"${off ? ' disabled' : ''}>${t}</button>`).join('')}</div></div>`);
        }
        if (hasCtrl(e, 'cover_tilt')) {
          const tv = num(a.current_tilt_position) ? Math.round(+a.current_tilt_position) : 50;
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>叶片角度</span><output>${tv}%</output></div>
            <div class="hc-slider-row"><input type="range" min="0" max="100" step="5" value="${tv}" data-hc-range="cover_tilt" data-hc-eid="${id}"${off ? ' disabled' : ''}></div></div>`);
        }
      }
      if (d === 'fan') {
        if (num(a.percentage_step) && +a.percentage_step > 0 && +a.percentage_step <= 25 && supports(e, 1)) {
          const fs = Math.max(1, Math.round(+a.percentage_step)), exact = 100 % fs === 0;
          const pv = num(a.percentage) ? Math.round(+a.percentage) : (exact ? fs : 50);
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>风速百分比</span><output>${pv}%</output></div>
            <div class="hc-slider-row"><input type="range" min="${exact ? fs : 1}" max="100" step="${exact ? fs : 1}" value="${pv}" data-hc-range="set_percentage" data-hc-eid="${id}"${off || !e.is_on ? ' disabled' : ''}></div></div>`);
        }
        if (hasCtrl(e, 'fan_oscillate')) chips('摇头', 'fan_oscillate', [true, false], a.oscillating, true, v => v ? '开' : '关');
        if (hasCtrl(e, 'fan_preset')) chips('风扇模式', 'fan_preset', a.preset_modes, a.preset_mode);
        if (hasCtrl(e, 'fan_direction')) chips('风向', 'fan_direction', ['forward', 'reverse'], a.direction);
      }
      if (d === 'water_heater' && hasCtrl(e, 'heater_mode')) chips('加热模式', 'heater_mode', a.operation_list, a.operation_mode || e.state);
      if (d === 'humidifier' && hasCtrl(e, 'humidifier_mode')) chips('运行模式', 'humidifier_mode', a.available_modes, a.mode);
      if (d === 'vacuum') {
        if (hasCtrl(e, 'vacuum_power')) chips('清扫吸力', 'vacuum_power', a.fan_speed_list, a.fan_speed);
        if (supports(e, 8)) secs.push(`<div class="hc-chips"><button type="button" data-hc-act="stop" data-hc-eid="${id}"${off || ['docked','idle'].includes(e.state) ? ' disabled' : ''}>停止清扫</button></div>`);
      }
      if (c.groupKind === 'media') {
        const btns = c.members.filter(x => x.domain === 'button');
        if (btns.length) {
          secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>遥控按键</span></div>
            <div class="hc-chips">${btns.map(b => `<button type="button" data-hc-act="press" data-hc-eid="${esc(b.entity_id)}"${off || b.unavailable ? ' disabled' : ''}>${esc(cleanLabel(b))}</button>`).join('')}</div></div>`);
        }
        if (d === 'media_player') {
          if (hasCtrl(e, 'media_volume')) {
            const vv = Math.round(100 * (Number(a.volume_level) || 0));
            secs.push(`<div class="hc-dsec"><div class="hc-dlbl"><span>音量</span><output>${vv}%</output></div>
              <div class="hc-slider-row"><input type="range" min="0" max="100" step="2" value="${vv}" data-hc-range="media_volume" data-hc-eid="${id}"${off || e.state === 'off' ? ' disabled' : ''}></div></div>`);
          }
          if (hasCtrl(e, 'media_source')) chips('输入源', 'media_source', a.source_list, a.source, true, x => x);
          if (hasCtrl(e, 'media_sound')) chips('声音模式', 'media_sound', a.sound_mode_list, a.sound_mode, true, x => x);
          const extras = [];
          if (hasCtrl(e, 'media_mute')) extras.push(`<button type="button" data-hc-act="media_mute" data-hc-eid="${id}" data-hc-opt="${!a.is_volume_muted}" data-hc-fx="1" aria-pressed="${!!a.is_volume_muted}"${off || e.state === 'off' ? ' disabled' : ''}>静音 · ${a.is_volume_muted ? '开' : '关'}</button>`);
          if (hasCtrl(e, 'media_shuffle')) extras.push(`<button type="button" data-hc-act="media_shuffle" data-hc-eid="${id}" data-hc-opt="${!a.shuffle}" data-hc-fx="1" aria-pressed="${!!a.shuffle}"${off || e.state === 'off' ? ' disabled' : ''}>随机 · ${a.shuffle ? '开' : '关'}</button>`);
          if (extras.length) secs.push(`<div class="hc-chips">${extras.join('')}</div>`);
        }
      }
      if (c.separate && c.channels.length > 0 && c.members.some(x => !x.controllable)) {
        // E.g. fridge/laundry: show sub-switches inside drawer
        const sws = c.members.filter(x => x.controllable);
        if (sws.length) {
          secs.push(`<div class="hc-branches">${sws.map(x => `<div class="hc-br"><span>${esc(cleanLabel(x))}<small>${esc(readout(x))}</small></span>${toggleBtn(x, cleanLabel(x), off || x.unavailable)}</div>`).join('')}</div>`);
        }
      }
      const subSensors = c.members.filter(x => !x.controllable && x !== e);
      if (subSensors.length > 2) {
        secs.push(`<div class="hc-metrics">${subSensors.slice(2, 6).map(x => `<div class="hc-m${warnOf(x) ? ' alert' : ''}"><span>${esc(cleanLabel(x))}</span><b>${esc(readout(x))}</b></div>`).join('')}</div>`);
      }
      secs.push(`<div class="hc-foot"><span>大屏样式：${cardTypeBadge(c)} · ${c.members.length} 项</span>
        <button type="button" class="btn sm" data-hc-edit-card="${esc(c.key)}">改名 / 调序 ›</button></div>`);
      return `<div class="hc-drawer">${secs.join('')}</div>`;
    }

    function renderCard(c, s, lead) {
      const e = c.primary, a = attrs(e), d = c.domain, id = esc(e.entity_id);
      const off = !!s.busy || !s.enabled || c.down || !s.savedEntities.has(e.entity_id);
      const isOpen = expanded.has(c.key);
      const tone = toneOf(c);
      const isOffCard = c.controllable && !c.is_on && !c.down && !['scene','button','script'].includes(d) && !isSetting(e) && !(d === 'media_player' && ['paused','idle','standby'].includes(e.state));
      const summary = c.down ? '设备离线' : c.alert || (c.absent ? `缺少 ${c.absent} 项` : '') ||
        (c.separate ? (c.channels.length > 1 ? `${c.channels.filter(x => x.is_on && !x.unavailable).length} / ${c.channels.length} 项开启` : `${cleanLabel(e)} · ${readout(e)}`) :
        d === 'vacuum' && num(a.battery_level) ? `${readout(e)} · 电量 ${Math.round(+a.battery_level)}%` :
        c.controllable ? readout(e) : '');
      const subTxt = [summary, c.area && !c.name.includes(c.area) ? c.area : ''].filter(Boolean).join(' · ');

      let rightAct = '';
      if (['lock','camera','alarm_control_panel','valve'].includes(d) || (c.groupKind === 'lock' && !c.controllable)) {
        rightAct = '<span class="hc-ro-tag">只读</span>';
      } else if (!c.separate && !c.down && !e.unavailable) {
        rightAct = toggleBtn(e, c.name, off);
        if (!rightAct && d === 'media_player' && ['playing','paused'].includes(e.state) && supports(e, e.state === 'playing' ? 1 : 16384)) {
          rightAct = `<button type="button" class="btn sm tint" data-hc-act="media_play_pause" data-hc-eid="${id}"${off ? ' disabled' : ''}>${e.state === 'playing' ? '暂停' : '播放'}</button>`;
        }
      }

      let body = '';
      if (c.separate) {
        const sensors = c.members.filter(x => !x.controllable);
        if (sensors.length) {
          body = `<div class="hc-metrics">${sensors.slice(0, 2).map(x => `<div class="hc-m${warnOf(x) ? ' alert' : ''}"><span>${esc(cleanLabel(x))}</span><b>${esc(readout(x))}</b></div>`).join('')}</div>`;
        } else {
          body = `<div class="hc-branches">${c.channels.slice(0, 4).map(x => `<div class="hc-br"><span>${esc(cleanLabel(x))}<small>${esc(readout(x))}</small></span>${toggleBtn(x, cleanLabel(x), off || x.unavailable || !s.savedEntities.has(x.entity_id))}</div>`).join('')}</div>`;
        }
      } else if (d === 'climate') {
        const indoor = c.members.find(x => x.domain === 'sensor' && /室内温度|current.*temp/i.test(rawLbl(x)));
        const pm = c.members.find(x => cls(x) === 'pm25' || (/PM2[.]?5/i.test(rawLbl(x)) && !/等级|grade/i.test(rawLbl(x))));
        const grade = c.members.find(x => /PM2[.]?5.*(等级|grade)/i.test(rawLbl(x)));
        const curT = num(a.current_temperature) ? `${a.current_temperature}${tempUnit(e)}` : (indoor ? readout(indoor) : '');
        const mList = [];
        if (curT) mList.push(`<div class="hc-m"><span>室内温度</span><b>${esc(curT)}</b></div>`);
        if (pm) mList.push(`<div class="hc-m"><span>PM2.5</span><b>${esc(readout(pm))}${grade ? ' ' + esc(readout(grade)) : ''}</b></div>`);
        if (mList.length) body += `<div class="hc-metrics">${mList.join('')}</div>`;
        if (num(a.temperature)) {
          const { lo, hi, step } = climateRange(e), cur = Number(a.temperature);
          const dis = off || !e.is_on || e.state === 'fan_only';
          const loVal = Math.round((cur - step) * 10) / 10, hiVal = Math.round((cur + step) * 10) / 10;
          body += `<div class="hc-step">
            <button type="button" aria-label="降温" data-hc-act="set_temperature" data-hc-eid="${id}" data-hc-temp="${loVal}"${dis || loVal < lo ? ' disabled' : ''}>−</button>
            <b>${cur}${tempUnit(e)}</b>
            <button type="button" aria-label="升温" data-hc-act="set_temperature" data-hc-eid="${id}" data-hc-temp="${hiVal}"${dis || hiVal > hi ? ' disabled' : ''}>＋</button>
          </div>`;
        }
        const hModes = (Array.isArray(a.hvac_modes) ? a.hvac_modes : []).filter(m => ['auto','cool','heat','dry','fan_only','heat_cool'].includes(m));
        if (hModes.length) {
          body += `<div class="hc-chips">${hModes.map(m => `<button type="button" data-hc-act="set_hvac_mode" data-hc-eid="${id}" data-hc-mode="${esc(m)}" aria-pressed="${e.state === m}"${off ? ' disabled' : ''}>${esc(modeTxt(m))}</button>`).join('')}</div>`;
        }
      } else if (d === 'light') {
        const cues = [];
        let dotHtml = '';
        if (e.is_on) {
          if (['rgb','rgbw','rgbww','hs','xy'].includes(String(a.color_mode || '')) && Array.isArray(a.rgb_color) && a.rgb_color.length >= 3) {
            dotHtml = `<i class="hc-dot" style="--dot:rgb(${a.rgb_color.slice(0,3).join(',')})"></i>彩色`;
          } else if (num(a.color_temp_kelvin)) cues.push(`${Math.round(+a.color_temp_kelvin)} K`);
          if (a.effect && !/^(none|off)$/i.test(String(a.effect))) cues.push(a.effect);
        }
        if (dotHtml || cues.length) body += `<div class="hc-note">${dotHtml}${dotHtml && cues.length ? ' · ' : ''}${esc(cues.join(' · '))}</div>`;
        if (e.is_on && num(a.brightness)) {
          const pct = Math.min(100, Math.max(1, Math.round(Number(a.brightness) * 100 / 255)));
          body += `<div class="hc-slider-row"><input type="range" min="1" max="100" step="1" value="${pct}" aria-label="${esc(c.name)}亮度" data-hc-range="set_brightness" data-hc-eid="${id}"${off ? ' disabled' : ''}><output>${pct}%</output></div>`;
        } else if (hasCtrl(e, 'light_kelvin')) {
          body += '<div class="hc-spec" aria-hidden="true"></div>';
        }
      } else if (d === 'cover') {
        const pos = num(a.current_position) ? Math.min(100, Math.max(0, Math.round(+a.current_position))) : null;
        if (pos != null) {
          body += `<div class="hc-prog-wrap"><div class="hc-prog-lbl"><span>开合度</span><b>${pos}%</b></div><div class="hc-prog"><i style="width:${pos}%"></i></div></div>`;
        }
        if (supports(e, 1) || supports(e, 2) || supports(e, 8)) {
          const mov = ['opening','closing'].includes(e.state);
          body += `<div class="hc-chips">
            <button type="button" data-hc-act="turn_on" data-hc-eid="${id}"${off || !supports(e, 1) || e.state === 'opening' || (pos === 100 && !mov) ? ' disabled' : ''}>开</button>
            <button type="button" data-hc-act="stop" data-hc-eid="${id}"${off || !supports(e, 8) ? ' disabled' : ''}>停</button>
            <button type="button" data-hc-act="turn_off" data-hc-eid="${id}"${off || !supports(e, 2) || e.state === 'closing' || (pos === 0 && !mov) ? ' disabled' : ''}>关</button>
          </div>`;
        }
      } else if (d === 'fan') {
        const pm = c.members.find(x => cls(x) === 'pm25' || (/PM2[.]?5/i.test(rawLbl(x)) && !/等级|grade/i.test(rawLbl(x))));
        const notes = [];
        if (pm && !pm.unavailable) notes.push('PM2.5 ' + readout(pm));
        if (e.is_on && a.preset_mode) notes.push(modeTxt(a.preset_mode));
        if (e.is_on && typeof a.oscillating === 'boolean') notes.push(a.oscillating ? '摇头中' : '定向');
        if (notes.length) body += `<div class="hc-note">${esc(notes.join(' · '))}</div>`;
        const sp = fanSpeeds(e);
        if (sp.length) {
          const cur = num(a.percentage) ? sp.reduce((l, r) => Math.abs(l - +a.percentage) <= Math.abs(r - +a.percentage) ? l : r) : -1;
          body += `<div class="hc-chips">${sp.map((pct, i) => `<button type="button" data-hc-act="set_percentage" data-hc-eid="${id}" data-hc-pct="${pct}" aria-pressed="${e.is_on && +a.percentage > 0 && cur === pct}"${off || !e.is_on ? ' disabled' : ''}>${(sp.length === 2 ? '低高' : '低中高')[i]}速</button>`).join('')}</div>`;
        }
      } else if (d === 'water_heater' || d === 'humidifier') {
        const isH = d === 'humidifier', u = isH ? '%' : tempUnit(e);
        const cur = isH ? a.current_humidity : a.current_temperature;
        if (num(cur)) body += `<div class="hc-note">当前 ${cur}${u}</div>`;
        const val = isH ? a.humidity : a.temperature;
        if (num(val)) {
          const lo = isH ? (num(a.min_humidity) ? +a.min_humidity : 0) : (num(a.min_temp) ? +a.min_temp : 10);
          const hi = isH ? (num(a.max_humidity) ? +a.max_humidity : 100) : (num(a.max_temp) ? +a.max_temp : 65);
          const step = !isH && num(a.target_temp_step) && +a.target_temp_step > 0 ? Math.min(+a.target_temp_step, 5) : 1;
          const dn = Math.round((+val - step) * 10) / 10, up = Math.round((+val + step) * 10) / 10;
          const dis = off || e.state === 'off';
          body += `<div class="hc-step">
            <button type="button" data-hc-act="${isH ? 'set_humidity' : 'set_temperature'}" data-hc-eid="${id}" ${isH ? `data-hc-opt="${dn}"` : `data-hc-temp="${dn}"`}${dis || dn < lo ? ' disabled' : ''}>−</button>
            <b>${val}${u}</b>
            <button type="button" data-hc-act="${isH ? 'set_humidity' : 'set_temperature'}" data-hc-eid="${id}" ${isH ? `data-hc-opt="${up}"` : `data-hc-temp="${up}"`}${dis || up > hi ? ' disabled' : ''}>＋</button>
          </div>`;
        }
      } else if (d === 'vacuum') {
        if (a.fan_speed) body += `<div class="hc-note">吸力 ${esc(modeTxt(a.fan_speed))}</div>`;
        body += `<div class="hc-chips">
          ${supports(e, 8192) ? `<button type="button" data-hc-act="turn_on" data-hc-eid="${id}"${off || e.state === 'cleaning' ? ' disabled' : ''}>清扫</button>` : ''}
          ${supports(e, 4) ? `<button type="button" data-hc-act="pause" data-hc-eid="${id}"${off || !['cleaning','returning'].includes(e.state) ? ' disabled' : ''}>暂停</button>` : ''}
          ${supports(e, 16) ? `<button type="button" data-hc-act="turn_off" data-hc-eid="${id}"${off || ['docked','returning'].includes(e.state) ? ' disabled' : ''}>回充</button>` : ''}
        </div>`;
      } else if (c.groupKind === 'media') {
        const now = c.down ? '' : [a.media_title, a.media_artist].filter(Boolean).join(' · ');
        if (now) body += `<div class="hc-note">${esc(now)}</div>`;
        if (d === 'media_player' && !c.down) {
          const mpOff = off || e.state === 'off';
          const btns = [];
          if (hasCtrl(e, 'media_previous')) btns.push(`<button type="button" data-hc-act="media_previous" data-hc-eid="${id}" data-hc-fx="1"${mpOff ? ' disabled' : ''}>上一首</button>`);
          if (supports(e, e.state === 'playing' ? 1 : 16384) && attrs(e).supported_features != null)
            btns.push(`<button type="button" data-hc-act="media_play_pause" data-hc-eid="${id}"${mpOff ? ' disabled' : ''}>${e.state === 'playing' ? '暂停' : '播放'}</button>`);
          if (hasCtrl(e, 'media_next')) btns.push(`<button type="button" data-hc-act="media_next" data-hc-eid="${id}" data-hc-fx="1"${mpOff ? ' disabled' : ''}>下一首</button>`);
          if (supports(e, 1024) || supports(e, 4)) {
            btns.push(`<button type="button" data-hc-act="volume_down" data-hc-eid="${id}"${mpOff ? ' disabled' : ''}>音量−</button>`);
            btns.push(`<button type="button" data-hc-act="volume_up" data-hc-eid="${id}"${mpOff ? ' disabled' : ''}>音量+</button>`);
          }
          if (btns.length) body += `<div class="hc-chips">${btns.join('')}</div>`;
        }
      } else if (isSetting(e)) {
        if (d.endsWith('select') && Array.isArray(a.options) && a.options.length) {
          body = `<div class="hc-chips">${a.options.slice(0, 6).map(v => `<button type="button" data-hc-act="${d}_value" data-hc-eid="${id}" data-hc-opt="${esc(JSON.stringify(v))}" data-hc-fx="1" aria-pressed="${e.state === v}"${off ? ' disabled' : ''}>${esc(modeTxt(v))}</button>`).join('')}</div>`;
        } else if (d.endsWith('number') && num(a.min) && num(a.max)) {
          const st = num(a.step) && +a.step > 0 ? +a.step : 1, cur = num(e.state) ? +e.state : +a.min;
          const dn = Math.max(+a.min, +(cur - st).toFixed(4)), up = Math.min(+a.max, +(cur + st).toFixed(4));
          body = `<div class="hc-step">
            <button type="button" data-hc-act="${d}_value" data-hc-eid="${id}" data-hc-opt="${dn}" data-hc-fx="1"${off || cur <= +a.min ? ' disabled' : ''}>−</button>
            <b>${esc(readout(e))}</b>
            <button type="button" data-hc-act="${d}_value" data-hc-eid="${id}" data-hc-opt="${up}" data-hc-fx="1"${off || cur >= +a.max ? ' disabled' : ''}>＋</button>
          </div>`;
        }
      } else if (d === 'button' || d === 'script' || d === 'automation') {
        const act = d === 'button' ? 'press' : d === 'script' ? 'turn_on' : 'toggle';
        body = `<div class="hc-chips"><button type="button" data-hc-act="${act}" data-hc-eid="${id}"${off ? ' disabled' : ''}>${d === 'automation' ? '切换自动化' : '立即执行'}</button></div>`;
      } else {
        const sensors = c.members.filter(x => !x.controllable);
        if (sensors.length) {
          body = `<div class="hc-metrics">${sensors.slice(0, 2).map(x => `<div class="hc-m${warnOf(x) ? ' alert' : ''}"><span>${esc(cleanLabel(x))}</span><b>${esc(readout(x))}</b></div>`).join('')}</div>`;
        }
      }

      const clsList = ['hc-card', c.is_on ? 'is-on' : '', isOffCard ? 'is-off' : '', c.down ? 'is-muted' : '', lead ? 'is-lead' : ''].filter(Boolean).join(' ');
      return `<article class="${clsList}" data-tone="${tone}" data-hc-card="${esc(c.key)}">
        <div class="hc-hd">
          <span class="hc-ic">${iconSvg(c.alert ? 'warn' : c.groupKind)}</span>
          <div class="hc-meta"><b>${esc(c.name)}</b><small>${esc(subTxt || '正常')}</small></div>
          <div class="hc-hd-act">${rightAct}
            <button type="button" class="hc-more-btn" data-hc-toggle="${esc(c.key)}" aria-expanded="${isOpen}" aria-label="展开${esc(c.name)}更多控制">⋯</button>
          </div>
        </div>
        ${body}
        ${isOpen ? renderDrawer(c, off) : ''}
      </article>`;
    }

    function render() {
      const box = root.querySelector('#haConsolePanel');
      if (!box) return;
      const s = getState();
      if (!s.url || !s.tokenSet) {
        box.innerHTML = `<div class="card"><div class="ha-empty">还没有连接 Home Assistant。先填好地址和访问令牌，就能在手机和联想大屏同步控制全屋设备。<div class="ha-acts"><button type="button" class="btn sm solid" data-hc-go="connect">去配置连接</button></div></div></div>`;
        return;
      }
      if (!s.entities.length) {
        box.innerHTML = `<div class="card"><div class="ha-empty">已连上 Home Assistant，但还没有给本屏选择设备。<div class="ha-acts"><button type="button" class="btn sm solid" data-hc-go="pick">去选择设备</button></div></div></div>`;
        return;
      }
      const liveRows = s.entities.map(id => {
        const e = s.liveById[id] || s.discovered.find(x => x.entity_id === id);
        if (e) return e;
        return { entity_id: id, domain: id.split('.')[0], name: s.aliases[id] || id, state: 'unavailable', state_text: s.enabled ? '读取中' : '未开启', unavailable: true, controllable: false };
      });
      const { cards, scenes } = packCards(liveRows);
      const onCount = cards.filter(c => c.controllable && c.is_on && !c.down).length;
      const needCount = cards.filter(c => c.alert || c.missing || c.down).length;
      const areas = [...new Set(cards.map(c => c.area).filter(Boolean))];
      if (areaFilter && !areas.includes(areaFilter)) areaFilter = '';

      const shown = cards.filter(c => {
        if (filter === 'on' && !(c.controllable && c.is_on && !c.down)) return false;
        if (filter === 'need' && !(c.alert || c.missing || c.down)) return false;
        if (areaFilter && c.area !== areaFilter) return false;
        return true;
      });
      const lead = shown.length >= 2 && shown[0].domain === 'climate' && !shown[0].separate ? shown[0] : null;
      const offNote = !s.enabled ? `<div class="note warn" style="margin-top:10px">智能家居总开关当前已关闭，大屏入口已隐藏。打开顶部开关后即可实时遥控。</div>` : '';

      const kpiHtml = `<div class="hc-kpi-row">
        <button type="button" class="hc-kpi" data-hc-flt="all" aria-pressed="${filter === 'all' && !areaFilter}"><strong>${cards.length}</strong><span>设备卡片</span></button>
        <button type="button" class="hc-kpi ok" data-hc-flt="on" aria-pressed="${filter === 'on'}"><strong>${onCount}</strong><span>已开启</span></button>
        <button type="button" class="hc-kpi${needCount ? ' warn' : ''}" data-hc-flt="need" aria-pressed="${filter === 'need'}"><strong>${needCount}</strong><span>需关注</span></button>
        <button type="button" class="hc-kpi" data-hc-go="layout"><strong>${scenes.length}</strong><span>快捷场景</span></button>
      </div>`;

      const sceneHtml = scenes.length ? `<div class="hc-scenes" aria-label="快捷场景">${scenes.map(sc => {
        const art = /晚安|睡眠|离家|夜间|night/i.test(sc.name) ? 'night' : /观影|电影|影院|movie/i.test(sc.name) ? 'movie' : 'home';
        const dis = !!s.busy || !s.enabled || sc.unavailable || !s.savedEntities.has(sc.entity_id);
        return `<button type="button" class="hc-sc-btn" data-art="${art}" data-hc-act="turn_on" data-hc-eid="${esc(sc.entity_id)}"${dis ? ' disabled' : ''}>${iconSvg('scene')}<span>${esc(sc.name)}</span></button>`;
      }).join('')}</div>` : '';

      const filterBar = `<div class="hc-bar-row">
        <div class="hc-pills">
          <button type="button" class="hc-pill" data-hc-area="" aria-pressed="${!areaFilter && filter === 'all'}">全部</button>
          ${areas.map(ar => `<button type="button" class="hc-pill" data-hc-area="${esc(ar)}" aria-pressed="${areaFilter === ar}">${esc(ar)}</button>`).join('')}
        </div>
        <button type="button" class="btn sm" id="btnHaLiveRefresh"${!s.enabled || s.busy ? ' disabled' : ''}>${s.busy === 'live' ? '刷新中…' : '刷新状态'}</button>
      </div>`;

      const gridHtml = shown.length
        ? `<div class="hc-grid" id="hcAdminGrid">${shown.map(c => renderCard(c, s, c === lead)).join('')}</div>`
        : `<div class="ha-empty" style="margin-top:12px">${filter === 'need' ? '当前所有设备状态正常，没有需要关注的告警。' : filter === 'on' ? '目前没有处于开启状态的设备。' : '当前筛选下没有设备卡片。'}</div>`;

      box.innerHTML = `<div class="card">
        <div class="card-hd"><h2>实时卡片控制台</h2><span class="sub">${s.enabled ? (s.liveConnected ? '已实时同步' : '待刷新') : '总开关已关闭'}</span></div>
        ${offNote}${kpiHtml}${sceneHtml}${filterBar}${gridHtml}
      </div>`;
    }

    function bind() {
      root.addEventListener('click', ev => {
        const panel = root.querySelector('#haConsolePanel');
        if (!panel || !panel.contains(ev.target)) return;
        const go = ev.target.closest('[data-hc-go]');
        if (go) { goTab(go.dataset.hcGo); return; }
        const editCard = ev.target.closest('[data-hc-edit-card]');
        if (editCard) { jumpToCard(editCard.dataset.hcEditCard); return; }
        if (ev.target.closest('#btnHaLiveRefresh')) { refreshLive(); return; }
        const flt = ev.target.closest('[data-hc-flt]');
        if (flt) { filter = flt.dataset.hcFlt; if (filter === 'all') areaFilter = ''; render(); return; }
        const ar = ev.target.closest('[data-hc-area]');
        if (ar) { areaFilter = ar.dataset.hcArea; if (!areaFilter) filter = 'all'; render(); return; }
        const tog = ev.target.closest('[data-hc-toggle]');
        if (tog) {
          const k = tog.dataset.hcToggle;
          if (expanded.has(k)) expanded.delete(k); else expanded.add(k);
          render();
          return;
        }
        const btn = ev.target.closest('[data-hc-act]');
        if (!btn || btn.disabled) return;
        const eid = btn.dataset.hcEid, act = btn.dataset.hcAct;
        const payload = { entity_id: eid, action: act };
        if (btn.dataset.hcTemp != null) payload.temperature = Number(btn.dataset.hcTemp);
        if (btn.dataset.hcMode != null) payload.hvac_mode = btn.dataset.hcMode;
        if (btn.dataset.hcPct != null) payload.percentage = Number(btn.dataset.hcPct);
        if (btn.dataset.hcOpt != null) {
          try { payload.option = JSON.parse(btn.dataset.hcOpt); }
          catch (_) { payload.option = btn.dataset.hcOpt; }
        }
        sendCmd(payload, btn.textContent.trim() || btn.getAttribute('aria-label') || '');
      });
      root.addEventListener('input', ev => {
        const inp = ev.target.closest('#haConsolePanel input[data-hc-range]');
        if (!inp) return;
        const out = inp.closest('.hc-slider-row')?.querySelector('output') || inp.closest('.hc-dsec')?.querySelector('output');
        if (!out) return;
        const k = inp.dataset.hcRange;
        out.textContent = k === 'light_kelvin' ? `${inp.value} K` : `${inp.value}%`;
      });
      root.addEventListener('change', ev => {
        const inp = ev.target.closest('#haConsolePanel input[data-hc-range]');
        if (!inp || inp.disabled) return;
        const eid = inp.dataset.hcEid, k = inp.dataset.hcRange, val = Number(inp.value);
        const payload = { entity_id: eid, action: k };
        if (k === 'set_brightness') payload.brightness_pct = Math.round(val);
        else if (k === 'set_percentage') payload.percentage = Math.round(val);
        else if (k === 'media_volume') payload.option = Math.round(val) / 100;
        else payload.option = Math.round(val);
        sendCmd(payload, '调节参数');
      });
    }

    bind();
    return { render, packCards };
  }

  window.tsHaConsole = { style, mount, packCards };
})();

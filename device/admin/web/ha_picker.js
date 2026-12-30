/* HA admin only. Served before ha_admin.js on the same endpoint. */
(() => {
  'use strict';
  const style = `
#haAdminCard [hidden]{display:none!important}
#haAdminCard .hp-connect{margin-bottom:14px;padding-bottom:14px;border-bottom:1px solid var(--line)}
#haAdminCard summary{list-style:none;cursor:pointer}
#haAdminCard summary::-webkit-details-marker{display:none}
#haAdminCard .hp-head,#haAdminCard .hp-title,#haAdminCard .hp-main,#haAdminCard .hp-tool,#haAdminCard .hp-group>summary,#haAdminCard .hp-connect>summary{display:flex;align-items:center;gap:10px}
#haAdminCard .hp-head,#haAdminCard .hp-tool{flex-wrap:wrap;justify-content:space-between}
#haAdminCard .hp-connect>summary{font-size:14px;font-weight:600;min-height:32px}
#haAdminCard .hp-connect>summary span{margin-left:auto;font-weight:400}
#haAdminCard .hp-connect>summary::after,#haAdminCard .hp-group>summary::after,#haAdminCard .hp-more>summary::after,#haAdminCard .ha-raw>summary::before{content:"";display:inline-block;border:solid var(--muted);border-width:0 2px 2px 0;width:7px;height:7px;flex-shrink:0;transform:rotate(-45deg);margin:0 4px 0 1px}
#haAdminCard .ha-raw>summary::before{margin-right:10px}
#haAdminCard .hp-connect[open]>summary::after,#haAdminCard .hp-group[open]>summary::after,#haAdminCard .hp-more[open]>summary::after,#haAdminCard .ha-raw[open]>summary::before{transform:rotate(45deg)}
#haAdminCard .hp-head h2{margin:0;font-size:17px;font-weight:650}
#haAdminCard .hp-head .btn{min-height:40px}
#haAdminCard #haPickSearch{width:100%;min-height:44px;margin:12px 0;font-size:16px}
#haAdminCard .hp-filter{display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap}
#haAdminCard .hp-filter select{flex:1 1 120px;min-width:120px;max-width:100%;appearance:none;-webkit-appearance:none;height:44px;padding:0 28px 0 12px;font-size:15px;border-radius:12px;color:inherit;background:linear-gradient(45deg,transparent 50%,currentColor 50%) right 16px center/5px 5px no-repeat,linear-gradient(135deg,currentColor 50%,transparent 50%) right 11px center/5px 5px no-repeat,var(--surface-2);border:1px solid var(--line);text-overflow:ellipsis}
#haAdminCard .hp-filter select:focus-visible{outline:2px solid var(--accent)}
#haAdminCard .hp-filter button{font-size:13px}
#haAdminCard .hp-block{position:relative;min-width:0}
#haAdminCard .hp-current{border:1px solid var(--line);border-radius:14px;min-width:0;background:var(--surface)}
#haAdminCard .hp-current>summary{display:flex;align-items:center;gap:10px;padding:8px 16px 8px 44px;min-height:60px}
#haAdminCard .hp-block>.hp-current:first-child>summary{padding-left:12px}
#haAdminCard .hp-current>summary::after{content:"";width:8px;height:8px;margin-right:3px;flex:none;border:solid var(--muted);border-width:0 2px 2px 0;transform:translateY(-2px) rotate(45deg)}
#haAdminCard .hp-current[open]>summary::after{transform:translateY(2px) rotate(225deg)}
#haAdminCard .hp-block>.ts-dock-grip{position:absolute;left:6px;top:7px;z-index:1;scroll-margin:calc(var(--tb,64px) + 16px) 0 120px}
#haAdminCard .hp-block.dragging{z-index:2}
#haAdminCard .hp-block.dragging>.ts-dock-grip{cursor:grabbing;color:var(--accent)}
#haAdminCard .hp-block.dragging>.hp-current{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent),0 12px 26px -8px rgba(0,0,0,.45)}
#haAdminCard .hp-current .ha-sel-item{margin:0 8px 8px;border:0;border-radius:10px}
#haAdminCard .hp-current b{overflow-wrap:anywhere}
#haAdminCard .hp-tabs{display:flex;align-items:center;gap:2px;border-radius:12px;background:var(--surface-2);padding:3px}
#haAdminCard .hp-tabs button{border:0;padding:0 13px;background:transparent;border-radius:10px;min-height:36px;font:inherit;font-size:14px;color:var(--muted);cursor:pointer}
#haAdminCard .hp-tabs [aria-pressed=true]{background:var(--surface);color:var(--acc-ink);font-weight:650;box-shadow:0 1px 4px rgba(0,0,0,.09)}
#haAdminCard .hp-tabs button:disabled{cursor:default}
#haAdminCard .hp-info{margin:8px 0 0;font-size:13px;color:var(--muted);line-height:1.5}
#haAdminCard .hp-group{background:var(--surface);border-bottom:1px solid var(--line)}
#haAdminCard .hp-group:last-child{border-bottom:0}
#haAdminCard .hp-group[open]{background:var(--surface-2)}
#haAdminCard .hp-group>summary{padding:12px 14px;min-height:64px;line-height:1.4}
#haAdminCard .hp-device{display:grid;place-items:center;min-height:44px;width:34px;flex:none;cursor:pointer}
#haAdminCard .hp-device input{appearance:auto;accent-color:var(--accent);width:21px;height:21px;margin:0;cursor:pointer}
#haAdminCard .hp-icon{width:36px;height:36px;border-radius:12px;display:grid;place-items:center;background:var(--surface-2);color:var(--muted);flex-shrink:0}
#haAdminCard .hp-group[open] .hp-icon,#haAdminCard .hp-group[data-picked] .hp-icon{background:var(--accent);color:var(--on-fill)}
#haAdminCard .hp-icon svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
#haAdminCard .hp-meta{flex:1;min-width:0;overflow-wrap:anywhere}
#haAdminCard .hp-meta b{display:block;font-weight:600;font-size:15px}
#haAdminCard .hp-meta small{display:block;line-height:1.5;font-size:12px;color:var(--muted);margin-top:2px}
#haAdminCard .hp-title{flex-wrap:wrap;gap:4px 10px}
#haAdminCard .hp-mark{color:var(--acc-ink);font-weight:600;font-size:13px;white-space:nowrap}
#haAdminCard .hp-off{color:var(--muted);font-weight:400;font-size:12px}
#haAdminCard .hp-list{overflow:auto;max-height:clamp(320px,55vh,620px);margin-top:12px;border:1px solid var(--line);border-radius:14px;scrollbar-gutter:stable}
#haAdminCard .hp-items{padding:0 10px 10px}
#haAdminCard .hp-row{display:flex;align-items:center;cursor:pointer;gap:10px;line-height:1.45;background:var(--surface);min-height:48px;padding:10px 12px;border-radius:10px;overflow-wrap:anywhere;margin-top:3px}
#haAdminCard .hp-row input{appearance:auto;margin:0;flex-shrink:0;width:20px;height:20px;accent-color:var(--accent);cursor:pointer}
#haAdminCard .hp-row .hp-name{font-size:14px;flex:1 1 0;min-width:0}
#haAdminCard .hp-row input:checked+.hp-name{color:var(--acc-ink);font-weight:600}
#haAdminCard .hp-row small{display:block;color:var(--muted);font-weight:400;font-size:12px}
#haAdminCard .hp-now{font-size:13px;color:var(--muted);max-width:32%;text-align:right}
#haAdminCard .hp-more>summary{display:flex;align-items:center;justify-content:space-between;padding:10px 12px;min-height:44px;line-height:1.4;color:var(--muted);font-size:14px}
#haAdminCard .hp-count{margin:10px 0 0;text-align:right}
#haAdminCard .hp-list :focus-visible,#haAdminCard .hp-tabs :focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
@media(max-width:520px){
 #haAdminCard .hp-group>summary{gap:8px;padding:10px 12px 10px 6px}
 #haAdminCard .hp-icon{width:32px;height:32px;border-radius:10px}
 #haAdminCard .hp-icon svg{width:19px;height:19px}
 #haAdminCard .hp-items{padding:0 6px 6px}
 #haAdminCard .hp-list{max-height:52vh;scrollbar-gutter:auto}
 #haAdminCard .hp-tabs button{min-height:38px;padding:0 12px}
 #haAdminCard .hp-row{padding:10px 8px}
}
`;
  const markup = `
    <div class="hp-head"><h2>选择设备</h2><button type="button" class="btn sm tint" id="btnHaDiscover">读取设备</button></div>
    <div class="hp-info" id="hpIntro" role="status"></div>
    <div id="haPickWrap" hidden>
      <input class="inp" id="haPickSearch" type="search" aria-label="搜索全部设备和功能" placeholder="搜索设备、房间、功能或实体 ID" autocomplete="off" spellcheck="false">
      <div class="hp-filter" hidden>
        <select id="hpRoom" aria-label="按区域筛选"></select><select id="hpKind" aria-label="按类型筛选"></select>
        <button id="hpRoomAll" type="button" class="btn sm" hidden>全选本区常用</button>
        <button id="hpReset" type="button" class="btn sm" hidden>清除筛选</button>
      </div>
      <div class="hp-tool">
        <div class="hp-tabs" role="group" aria-label="设备范围">
          <button type="button" data-hp-tab="common">常用</button>
          <button type="button" data-hp-tab="all">全部</button>
          <button type="button" data-hp-tab="selected">已选</button>
        </div>
        <div id="hpStats" class="ha-hint" aria-live="polite"></div>
      </div>
      <div class="hp-list" id="haPickList" aria-label="可选设备"></div>
      <p class="ha-hint hp-count" id="hpCount"></p>
    </div>`;
  const kinds={hub:'网关',cooking:'厨电',speaker:'影音',purifier:'净化器',light:'灯光',plug:'开关插座',switch:'开关插座',climate:'温控',humidifier:'加湿除湿',fan:'风扇',
    water_heater:'热水器',fridge:'厨电',laundry:'洗护',media:'影音',camera:'摄像头',cover:'窗帘门窗',
    alarm:'门锁安防',lock:'门锁安防',contact:'门锁安防',vacuum:'清扫',presence:'人体感应',energy:'用电',
    temperature:'温湿度',humidity:'温湿度',air:'空气质量',battery:'电池',sensor:'传感器',number:'调节设置',
    select:'调节设置',scene:'快捷操作',valve:'阀门',water:'用水',sun:'光照'};
  const kindName=g=>Object.hasOwn(kinds,g.kind)?kinds[g.kind]:g.other?'其他':'其他设备';
  const named=[[/门锁|智能锁/,'lock'],[/空调/,'climate'],[/摄像/,'camera'],[/插座|插线/,'plug'],[/灯/,'light'],[/冰箱/,'fridge'],
    [/洗衣|干衣/,'laundry'],[/热水/,'water_heater'],[/温湿/,'temperature'],[/传感/,'sensor'],[/开关/,'switch']];
  function icon(g,title=g.name) {
    const C=window.tsHaConsole, byName=named.find(([re])=>re.test(title))?.[1];
    const scene=(g.ids?.[0]||g.rows?.[0]?.entity_id||'').startsWith('scene.');
    const kind=g.kind==='sensor'&&byName==='lock'?'lock':C.hasIcon(g.kind)?g.kind:byName||'button';
    return `<span class="hp-icon" aria-hidden="true">${scene?C.sceneIcon(window.tsHaModel.sceneArt(title)):C.iconSvg(kind)}</span>`;
  }

  function mount(root, esc, getState, selectCommon) {
    const $ = s => root.querySelector(s);
    const list = $('#haPickList'), search = $('#haPickSearch');
    const area=$('#hpRoom'), type=$('#hpKind'), resetFilters=$('#hpReset'), roomAll=$('#hpRoomAll');
    let registryById=new Map();
    const tabs = [...root.querySelectorAll('[data-hp-tab]')];
    const intro = $('#hpIntro'), btn = $('#btnHaDiscover');
    let groups = [], query = '', scope = 'common', note = '';
    const guide = '勾选设备，常用功能会一起选上。点名称可以单选，或添加高级功能。只影响这一台屏。';
    const norm = s => String(s || '').toLowerCase().replace(/\s+/g, '');
    const isPicked = x => getState().entities.includes(x.entity_id);
    const picked = rows => rows.filter(isPicked).length;
    const summarize = g => {
      const parts = [g.area];
      if (query) parts.push(g.rows.length + ' 项匹配');
      else if (scope === 'selected') parts.push('本屏显示');
      else {
        const n = g.rows.filter(x => x.common).length;
        if (n) parts.push(n + ' 项常用');
        if (g.rows.length > n) parts.push((g.rows.length - n) + ' 项高级');
      }
      return esc(parts.filter(Boolean).join(' · '));
    };

    function row(x, forceId) {
      const s = getState(), id = x.entity_id, alias = s.aliases[id];
      const label = x.label || x.friendly_name || x.name || id;
      const sub = [alias && alias !== label ? '别名 ' + alias : '', !x.common && query ? '高级' : '',
        forceId || (query && norm(id).includes(norm(query))) ? id : ''].filter(Boolean).join(' · ');
      const st = x.state_text || (x.unavailable ? '离线' : '');
      return `<label class="hp-row" title="${esc([x.friendly_name,id].filter(Boolean).join(' · '))}">
        <input type="checkbox" data-ha-pick="${esc(id)}" ${isPicked(x) ? 'checked' : ''}>
        <span class="hp-name">${esc(label)}${sub ? '<small>' + esc(sub) + '</small>' : ''}</span>
        <span class="hp-now">${esc(st || '')}</span></label>`;
    }

    const rowsHtml = (rows, allDup) => {
      const used = new Set(), dup = new Set(allDup || []);
      if (!allDup) {
        for (const x of rows) {
          if (used.has(x.label)) dup.add(x.label);
          used.add(x.label);
        }
      }
      return rows.map(x => row(x, dup.has(x.label))).join('');
    };

    function populate(details, g) {
      const box = details.querySelector('.hp-items');
      if (box.childElementCount) return;
      // Search specific controls across the entire catalog, including folded settings.
      const split = scope !== 'selected' || query;
      const front = [], more = [];
      const seen = new Set(), allDup = new Set();
      for (const x of g.rows) {
        if (seen.has(x.label)) allDup.add(x.label);
        seen.add(x.label);
        if (!x.common && !isPicked(x) && split && !g.exact) more.push(x);
        else front.push(x);
      }
      box.innerHTML = rowsHtml(front, allDup);
      if (more.length) {
        const ext = document.createElement('details');
        ext.className = 'hp-more';
        ext.innerHTML = `<summary>高级功能（${more.length}）</summary><div></div>`;
        const load = () => {
          if (ext.open && !ext.lastElementChild.childElementCount) ext.lastElementChild.innerHTML = rowsHtml(more, allDup);
        };
        ext.addEventListener('toggle', load);
        box.append(ext);
        if (!front.length) { ext.open = true; load(); }
      }
    }

    function cards() {
      const s=getState(), byKey=new Map();
      const discById = new Map((s.discovered || []).map(x => [x.entity_id, x]));
      for (const id of s.entities) {
        const item=s.liveById[id] || discById.get(id), found=registryById.get(id);
        const meta=found ? (found.other?null:found) : item?.device;
        const separate=/^(scene|automation|script|input_boolean)\./.test(id);
        const key=meta&&!separate?'d:'+(meta.key||meta.id):'e:'+id;
        if (!byKey.has(key)) byKey.set(key,{key,name:meta&&!separate?meta.name:s.aliases[id]||item?.friendly_name||item?.name||id,
          area:meta?.area,kind:meta?.kind||item?.domain,ids:[]});
        byKey.get(key).ids.push(id);
      }
      return [...byKey.values()];
    }
    const summary=list=>{
      const scenes=list.filter(g=>g.ids[0].startsWith('scene.')).length;
      return [scenes<list.length||!scenes?list.length-scenes+' 张卡':'',scenes?scenes+' 个场景':'',getState().entities.length+' / 128 项'].filter(Boolean).join(' · ');
    };
    function selected(box,rows) {
      const list=cards(), s=getState(), C=window.tsHaConsole;
      const kinds=new Map(C.packCards(C.selectedRows(s)).cards.map(c=>[c.key,c.groupKind]));
      const discById = new Map((s.discovered || []).map(x => [x.entity_id, x]));
      const open=new Set([...box.querySelectorAll('details[open]')].map(el=>el.dataset.card));
      const prior=new Set([...box.querySelectorAll('details')].map(el=>el.dataset.card));
      const parts=new Map(s.entities.map((id,i)=>[id,rows[i]]));
      box.innerHTML=list.map(g=>{
        const expanded=open.has(g.key)||(!prior.has(g.key)&&list.length===1);
        const lookup=id=>s.liveById[id] || discById.get(id);
        const missingAll=g.ids.every(id=>lookup(id)?.missing || (s.discovered.length>0 && !lookup(id)));
        const down=!missingAll && g.ids.every(id=>lookup(id)?.unavailable && lookup(id).state_text!=='未知');
        const what=g.ids[0].startsWith('scene.')?'场景':g.ids.length>1||!g.area?g.ids.length+' 项功能':'';
        const meta=[g.area,what,missingAll?'未找到':down?'离线':''].filter(Boolean).join(' · ');
        return `<div class="hp-block">${list.length>1?window.tsHaSort.grip(esc(g.name)):''}<details class="hp-current" data-card="${esc(g.key)}"${expanded?' open':''}>
          <summary>${icon({...g,kind:kinds.get(g.key)||g.kind})}<span class="hp-meta"><b>${esc(g.name)}</b><small>${esc(meta)}</small></span></summary>
          ${g.ids.map(id=>parts.get(id)).join('')}</details></div>`;
      }).join('');
    }
    let lastRoomCommonIds = [];
    function syncRoomAll() {
      const chosenSet = new Set(getState().entities);
      const unpicked = lastRoomCommonIds.filter(id => !chosenSet.has(id));
      roomAll.hidden = !area.value || !!query || !lastRoomCommonIds.length || scope === 'selected';
      roomAll.disabled = !unpicked.length;
      roomAll.textContent = unpicked.length ? (type.value ? `全选筛选常用 (${unpicked.length})` : `全选本区常用 (${unpicked.length})`) : '本区常用已全选';
      roomAll.dataset.ids = JSON.stringify(unpicked);
    }
    function update() {
      $('#hpCount').textContent = summary(cards()) + (getState().dirty ? ' · 待保存' : '');
      for (const d of list.querySelectorAll('details.hp-group')) {
        const rows = groups[Number(d.dataset.hpGroup)].rows;
        const count = picked(rows);
        const whole = d.querySelector('[data-hp-common]');
        if (whole) {
          const common = rows.filter(x=>x.common);
          const n = picked(common);
          whole.checked = n === common.length;
          whole.indeterminate = n > 0 && n < common.length;
        }
        for (const cb of d.querySelectorAll('[data-ha-pick]')) {
          cb.checked = getState().entities.includes(cb.dataset.haPick);
        }
        d.toggleAttribute('data-picked', !!count);
        d.querySelector('.hp-mark').textContent = count ? `已选 ${count}` : '';
      }
      syncRoomAll();
    }

    function render(reset = false) {
      const wrap = $('#haPickWrap');
      wrap.hidden = groups.length === 0;
      const configured = getState().url && getState().tokenSet;
      btn.dataset.name = groups.length ? '刷新设备' : configured ? '读取设备' : '测试连接并读取设备';
      if (!btn.disabled) btn.textContent = btn.dataset.name;
      intro.textContent = note || (groups.length
        ? guide : '读取设备清单后，可按房间或功能搜索。');
      if (!groups.length) { list.replaceChildren(); return; }
      const current = reset ? new Set() : new Set([...list.querySelectorAll('.hp-group[open]')].map(d => d.dataset.hpGroup));
      const openMore = reset ? new Set() : new Set([...list.querySelectorAll('.hp-group .hp-more[open]')].map(m => m.closest('.hp-group')?.dataset.hpGroup));
      const scroll = reset ? 0 : list.scrollTop;
      const terms = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
      const matches = value => terms.every(t => value.includes(norm(t)));
      const found = [];
      resetFilters.hidden=!(type.value||area.value);
      for (const g of groups) {
        if (type.value && kindName(g)!==type.value || area.value && (g.area||'未分区')!==area.value) continue;
        let rows = g.rows, exact = false;
        if (query) {
          const groupText = norm(g.name + ' ' + (g.area || '') + ' ' + kindName(g));
          if (!matches(groupText)) {
            rows = rows.filter(x => matches(groupText + x.words + norm(getState().aliases[x.entity_id])));
            exact = true;
          }
        } else if (scope === 'selected') rows = rows.filter(isPicked);
        else if (scope === 'common' && !rows.some(x => x.common || isPicked(x))) continue;
        if (rows.length) found.push({...g, rows, exact});
      }
      lastRoomCommonIds = area.value && !query
        ? [...new Set(found.filter(g => !g.other).flatMap(g => groups[g.i].rows.filter(x => x.common).map(x => x.entity_id)))]
        : [];
      syncRoomAll();
      for (const b of tabs) b.setAttribute('aria-pressed', String(b.dataset.hpTab === (query ? 'all' : scope)));
      const devices = found.filter(g => !g.other).length, others = found.length - devices;
      $('#hpStats').textContent = (query ? (area.value||type.value?'筛选内搜索':'全库搜索')+' · ' : '') +
        [devices && devices + ' 台设备', others && others + ' 组其他'].filter(Boolean).join(' · ') || '0 项';
      if (!found.length) {
        $('#hpStats').textContent = '0 项';
        const empty = type.value||area.value ? '当前筛选下没有设备，可清除筛选。' : query ? '没有匹配的设备或功能，试试更短的关键词。' :
          scope === 'selected' ? (getState().entities.length ? '已选功能未出现在清单中，请查看下方本屏列表。' : '尚未选择功能。') : '切换到「全部」查看高级功能。';
        list.innerHTML = `<div class="ha-empty">${empty}</div>`;
        update();
        return;
      }
      list.innerHTML = found.map(g => {
        const common = groups[g.i].rows.filter(x=>x.common);
        const pick = !g.other && common.length && !g.exact && scope !== 'selected'
          ? `<label class="hp-device" title="选择或取消常用功能"><input type="checkbox" data-hp-common="${g.i}" aria-label="${esc(g.name)} 常用功能"></label>` : '';
        const offline = g.rows.every(x => x.unavailable && x.state_text !== '未知');
        const title = g.other && groups[g.i].rows.length === 1 ? g.rows[0].label || g.name : g.name;
        return `<details class="hp-group" data-hp-group="${g.i}"><summary>
          ${pick}${icon(g,title)}<span class="hp-meta"><span class="hp-title"><b>${esc(title)}</b>
          ${offline ? '<span class="hp-off">离线</span>' : ''}</span><small>${summarize(g)}</small></span>
          <span class="hp-mark"></span></summary><div class="hp-items"></div></details>`;
      }).join('');
      [...list.children].forEach((d,i) => {
        const g = found[i];
        d.addEventListener('toggle', () => { if (d.open) populate(d,g); });
        if (found.length === 1 || current.has(String(g.i)) || (query && (found.length <= 6 || g.exact && g.rows.length <= 4))) {
          d.open = true;
          populate(d,g);
          if (openMore.has(String(g.i))) {
            const m = d.querySelector('.hp-more');
            if (m) m.open = true;
          }
        }
      });
      list.scrollTop = scroll;
      update();
    }

    function load(result) {
      const map = new Map((result.groups || []).map(g => [g.id, {...g, area:String(g.area||'').trim(), rows:[]}]));
      const registry = !!result.registry;
      for (const x of result.entities || []) {
        const key = x.group || x.domain;
        if (!map.has(key)) map.set(key, {name:key, other:true, rows:[]});
        map.get(key).rows.push({...x, common:x.common !== false,
          words:norm([x.name,x.friendly_name,x.label,x.entity_id,x.domain].join(' '))});
      }
      groups = [...map.values()].filter(g => g.rows.length);
      groups.sort((a,b) => Number(!!picked(b.rows)) - Number(!!picked(a.rows)) ||
        Number(a.other) - Number(b.other) || a.name.localeCompare(b.name, 'zh-CN'));
      registryById=new Map();
      groups.forEach((g,i) => { g.i = i; for (const x of g.rows) registryById.set(x.entity_id,g); });
      const options=(el,name,values)=>{
        const was=el.value, choices=[...new Set(values)].sort((a,b)=>a.localeCompare(b,'zh-CN'));
        el.replaceChildren(new Option(name,''),...choices.map(v=>new Option(v,v)));
        el.value=choices.includes(was)?was:'';
        el.hidden=choices.length<=1;
      };
      options(area,'全部区域',groups.map(g=>g.area||'未分区'));
      options(type,'全部类型',groups.map(kindName));
      area.parentElement.hidden=area.hidden&&type.hidden;
      note = result.truncated ? result.message : !groups.length ? '没有找到可选功能，请检查 HA 访问权限。'
        : !registry ? '暂时读不到设备分组，已按类型列出。搜索仍覆盖所有可选功能。'
        : guide;
      if (result.blocked) note += '已隐藏 ' + result.blocked + ' 项安防、隐私或维护操作。';
      render(true);
    }
    function clear() {
      registryById.clear();area.value=type.value='';
      groups = []; search.value = query = note = ''; scope = 'common';
      render(true);
    }
    // The button while the list is being read.
    function finding(on) {
      const name = on ? '读取中…' : btn.dataset.name || btn.textContent;
      btn.disabled = on;
      if (btn.textContent !== name) btn.textContent = name;
    }
    function error(message) { intro.textContent = (groups.length ? '保留上次清单。' : '') + message; }
    function loading() { if (!groups.length) intro.textContent = '正在读取 Home Assistant 的设备清单…'; }
    list.addEventListener('click', event => {
      if (event.target.closest('.hp-device')) event.stopPropagation();
    });
    list.addEventListener('change', event => {
      const input = event.target.closest('[data-hp-common]');
      if (!input) return;
      const rows = groups[Number(input.dataset.hpCommon)].rows.filter(x => x.common);
      selectCommon(rows.map(x => x.entity_id), input.checked);
      update();
    });
    roomAll.onclick=()=>{
      try {
        const ids = JSON.parse(roomAll.dataset.ids || '[]');
        if (ids.length) { selectCommon(ids, true); update(); }
      } catch (_) {}
    };
    area.onchange=type.onchange=()=>render(true);
    resetFilters.onclick=()=>{area.value=type.value='';render(true);};
    search.addEventListener('input', () => { query = search.value.trim(); render(true); });
    for (const b of tabs) b.addEventListener('click', () => {
      scope = b.dataset.hpTab;
      search.value = query = '';
      render(true);
    });
    function patch(ent) {
      if (!ent?.entity_id) return;
      for (const g of groups) {
        const hit = g.rows.find(x => x.entity_id === ent.entity_id);
        if (hit) {
          hit.state_text = ent.state_text;
          hit.extra = ent.extra;
          hit.unavailable = ent.unavailable;
          hit.controllable = ent.controllable;
          hit.is_on = ent.is_on;
          break;
        }
      }
    }
    return {clear, load, render, error, loading, finding, update, patch, cards, summary, selected, changed() { if (scope === 'selected' && !query) render(); else update(); }};
  }

  window.tsHaPicker = {style, markup, mount};
})();

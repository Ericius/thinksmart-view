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
#haAdminCard .hc-sc-btn[data-art=away]{background:linear-gradient(115deg,#195451,#25766d)}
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
#haAdminCard .hc-hvac:has(>button:nth-child(5):last-child){display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:5px}
#haAdminCard .hc-chips button{flex:1 1 56px;min-height:36px;padding:0 6px;border-radius:11px;border:1px solid var(--line);background:var(--surface-2);font-size:13px;font-weight:700;white-space:nowrap}
#haAdminCard .hc-hvac:has(>button:nth-child(5):last-child) button{padding:0 3px;font-size:13px}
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
#haAdminCard .hc-top{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
#haAdminCard .hc-top h2{margin-right:auto}
#haAdminCard .hc-top .sub{font-variant-numeric:tabular-nums}
#haAdminCard .hc-ident{display:flex;flex:1;align-items:center;gap:10px;background:none;padding:0;border:0;min-width:0;text-align:left;color:inherit}
#haAdminCard .hc-ident .hc-meta b,#haAdminCard .hc-ident .hc-meta small{white-space:normal;overflow-wrap:anywhere}
#haAdminCard .hc-ident .hc-meta b{font-size:16px}
#haAdminCard .hc-ident .hc-meta small{font-size:13px;margin-top:3px}
#haAdminCard .hc-drawer>*{min-width:0}
#haAdminCard .hc-card[hidden],#haAdminCard .hc-grid[hidden],#haAdminCard .ha-empty[hidden]{display:none!important}
#haAdminCard .hc-card .hc-hd{scroll-margin-top:90px}
#haAdminCard .hc-card .hc-more-btn{width:40px;height:40px;font-size:18px}
#haAdminCard .hc-card .hc-m b,#haAdminCard .hc-card .hc-m span,#haAdminCard .hc-card .hc-br span,#haAdminCard .hc-note{white-space:normal;overflow-wrap:anywhere}
#haAdminCard .hc-card .hc-m span,#haAdminCard .hc-dlbl,#haAdminCard .hc-br small{font-size:13px}
#haAdminCard .hc-expand{display:flex;align-items:center;justify-content:space-between;gap:6px;min-height:40px;padding:5px 12px;border:0;border-radius:12px;background:var(--surface-2);color:var(--text);font-size:14px;font-weight:700;margin-top:auto}
#haAdminCard .hc-expand span{font-size:20px;color:var(--muted)}
#haAdminCard .hc-sc-btn{max-width:min(100%,290px);overflow-wrap:anywhere}
#haAdminCard .hc-sc-btn svg{width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:2}
#haAdminCard .hc-sc-btn span{min-width:0;line-height:1.35;text-align:left}
#haAdminCard .hc-find{display:grid;grid-template-columns:minmax(0,1fr) minmax(110px,28%);gap:8px;margin-top:10px}
#haAdminCard :is(.hc-find,.hc-card) .inp{width:100%;max-width:100%;min-width:0;min-height:42px;font-size:15px}
#haAdminCard .hc-pills{margin-top:10px}
#haAdminCard .hc-pills .hc-pill{min-height:40px;max-width:95%;overflow:hidden;text-overflow:ellipsis}
#haAdminCard .hc-sub{display:grid;gap:8px;min-width:0}
#haAdminCard .hc-br small{display:block;margin:3px 0 0}
#haAdminCard .hc-step small{display:block;font-size:13px;font-weight:400;color:var(--muted)}
#haAdminCard .hc-step b{padding:4px;overflow-wrap:anywhere}
#haAdminCard .hc-slider-row{font-size:13px;color:var(--muted);font-weight:700;min-height:42px}
#haAdminCard .hc-slider-row input[type=range]{width:0;height:44px;margin:0;touch-action:pan-y}
#haAdminCard .hc-slider-row output{color:var(--text);white-space:nowrap}
#haAdminCard .hc-pair{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr) auto;align-items:end;gap:6px;font-size:13px;color:var(--muted)}
#haAdminCard .hc-pair input{margin-top:5px}
#haAdminCard .hc-pair button{background:var(--accent);color:var(--on-fill);border-radius:12px;padding:0 14px;min-height:42px;white-space:nowrap}
#haAdminCard .hc-chips button,#haAdminCard .hc-step button{min-height:42px;overflow-wrap:anywhere}
#haAdminCard .hc-chips.hc-options{display:flex;flex-wrap:wrap}
#haAdminCard .hc-chips.hc-options button{font-size:14px;flex-basis:72px}
#haAdminCard .hc-card button:disabled{opacity:.5;cursor:default}
#haAdminCard .hc-swatches button{height:44px}
#haAdminCard .hc-dsec:has(.hc-swatches){container-type:inline-size}
@container(max-width:393px){#haAdminCard .hc-swatches{grid-template-columns:repeat(4,minmax(0,1fr))}}
#haAdminCard .hc-grid{align-items:stretch}
#haAdminCard .hc-grid:has(.is-open){align-items:start}
#haAdminCard .hc-card.is-open .hc-meta :is(b,small){white-space:normal;overflow-wrap:anywhere}
#haAdminCard .hc-card.is-open .hc-hd{align-items:flex-start}
#haAdminCard .hc-card.is-open .hc-ident{align-items:flex-start}
#haAdminCard .hc-m>span svg{width:16px;height:16px;fill:none;stroke:var(--hc-tone);stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;vertical-align:-3px;margin-right:4px}
#haAdminCard .hc-card.readings>.hc-metrics{flex:1;min-height:68px}
#haAdminCard .hc-card.readings>.hc-metrics .hc-m{display:flex;flex-direction:column;justify-content:center;gap:3px}
#haAdminCard .hc-card.readings>.hc-metrics .hc-m b{font-size:21px}
#haAdminCard .hc-card.readings>.hc-metrics .hc-m b.long{font-size:16px}
#haAdminCard .hc-card .hc-note:empty{display:none}
#haAdminCard .hc-card .plg-sw{position:relative}
#haAdminCard .hc-card .plg-sw:before{content:"";position:absolute;inset:-7px -2px}
#haAdminCard .hc-card.is-lead .hc-step{background:var(--hc-soft)}
#haAdminCard .hc-dsec{grid-template-columns:minmax(0,1fr)}
#haAdminCard #haConsolePanel :is(select.inp, input.inp){min-height:44px;max-width:100%}
#haAdminCard #haConsolePanel select.inp{
 -webkit-appearance:none;appearance:none;height:44px;padding-right:27px;text-overflow:ellipsis;
 background-image:linear-gradient(45deg,transparent 50%,currentColor 50%),linear-gradient(135deg,currentColor 50%,transparent 50%);
 background-position:right 15px center,right 10px center;background-size:5px 5px;background-repeat:no-repeat
}
@media(forced-colors:active){#haAdminCard #haConsolePanel select.inp{appearance:auto;background-image:none}}
#haAdminCard .hc-dlbl span{overflow-wrap:anywhere}
@media(min-width:1050px){
 #haAdminCard .hc-grid>.hc-card.readings>.hc-metrics .hc-m{padding:14px}
 #haAdminCard .hc-grid>.hc-card.readings>.hc-metrics .hc-m b:not(.long){font-size:26px}
 #haAdminCard .hc-grid>.hc-card.readings>.hc-metrics .hc-m span{font-size:15px}
 #haAdminCard .hc-grid>.hc-card.is-lead{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:center}
 #haAdminCard .hc-grid>.hc-card.is-lead>:is(.hc-hd,.hc-drawer,.hc-expand,.hc-hvac){grid-column:1/-1}
 #haAdminCard .hc-grid>.hc-card.is-lead .hc-hvac button{font-size:14px}
}
@media(max-width:480px){
 #haAdminCard .hc-card{padding:12px;gap:9px}
 #haAdminCard .hc-top .sub{font-size:12px}
 #haAdminCard .hc-kpi-row{grid-template-columns:repeat(4,minmax(0,1fr));gap:5px}
 #haAdminCard .hc-kpi{padding:8px 2px;align-items:center}
 #haAdminCard .hc-meta b{font-size:15px}
 #haAdminCard .hc-hd,#haAdminCard .hc-ident{gap:6px}
 #haAdminCard .hc-card .hc-ic{width:34px;height:36px}
 #haAdminCard .hc-step button{width:44px}
 #haAdminCard #haConsolePanel :is(input.inp,select.inp){font-size:16px;padding-left:8px}
}
@media(max-width:360px){
 #haAdminCard .hc-top .sub{order:4;flex-basis:100%}
 #haAdminCard .hc-card .hc-hd-act{gap:4px}
 #haAdminCard .hc-card .hc-hvac{display:flex;flex-wrap:wrap}
 #haAdminCard .hc-hvac button{flex:1 1 60px}
}
`;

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
    humidity:'M12 2C9 6 5 10 5 15a7 7 0 1 0 14 0c0-5-4-9-7-13M9 17l6-6M9 11v.2m6 5.6v.2',
    air:'M3 8h12a3 3 0 1 0-3-3M3 12h16a2 2 0 1 0-2-2M5 16h9a3 3 0 1 1-3 3',
    battery:'M4 6h14a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2M23 10v4M6 10v4m4-4v4m4-4v4',
    presence:'M15 5a3 3 0 1 1-6 0 3 3 0 0 1 6 0M5 21v-5a7 7 0 0 1 14 0v5',
    contact:'M4 3h12v18H4zM12 11v2m7-7h2v12h-2',
    sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
    hub:'M5 18h14a2 2 0 1 0 0-4H5a2 2 0 1 0 0 4M5 6a10 10 0 0 1 14 0M8 9a6 6 0 0 1 8 0m-4 2v.2',
    speaker:'M5 3h14v18H5zM12 7v.2M16 14a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
    cooking:'M4 8h16v9a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3zM2 8h20M9 5h6M4 12H2m18 0h2',
    script:'M5 3v18l15-9z',
    button:'M8 6h8a5 5 0 0 1 0 10H8A5 5 0 0 1 8 6ZM8 11h.1M12 11h.1M16 11h.1',
    energy:'M14 2 4 14h7l-1 8 10-12h-7z',
    fridge:'M5 2h14v20H5zM5 10h14M8 6v1M8 13v3',
    laundry:'M4 2h16v20H4zM4 7h16M16 14a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z',
    sensor:'M2 12h5l3-8 4 16 3-8h5',
    number:'M3 8h5m4 0h9M3 16h10m4 0h4M8 5v6h4V5zM13 13v6h4v-6z',
    select:'M3 5h18v14H3zM8 10l4 4 4-4',
    scene:'M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5z',
    away:'M11 4H4v16h7M9 12h12m-5-5 5 5-5 5',
    night:'M20.5 14.2a9 9 0 0 1-10.8-11A9 9 0 1 0 20.5 14.2Z',
    movie:'M3 4h18v14H3zM9 21h6M10 8l5 3-5 3z',
    warn:'M12 3 2 21h20ZM12 9v5m0 3v.1',
  };
  Object.assign(PATHS,{water:PATHS.humidifier,purifier:PATHS.air,opening:PATHS.contact,automation:PATHS.hub,
    power:PATHS.energy,voltage:PATHS.energy,pm25:PATHS.air,input_boolean:PATHS.switch});
  const M=window.tsHaModel, controls=window.tsHaControls;
  const iconSvg=k=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${Object.hasOwn(PATHS,k)?PATHS[k]:PATHS.sensor}"/></svg>`;
  const sceneIcon=art=>iconSvg(art==='home'?'scene':art);
  function packCards(rows) {
    const cards=M.pack(rows,true),areaFor=M.roomNames(cards);
    for (const c of cards) c.room=areaFor(c);
    return {cards,scenes:rows.filter(e=>e.domain==='scene')};
  }
  function selectedRows(s) {
    const discovered=new Map(s.discovered.map(e=>[e.entity_id,e]));
    return s.entities.map(id=>{
      const e=s.liveById[id]||discovered.get(id);
      const dom=id.split('.')[0],alias=s.aliases[id]||'';
      if (!e) return {entity_id:id,domain:dom,name:alias||id,state:'unknown',state_text:'待读取',unavailable:true,waiting:true};
      const group=s.groups?.get(e.group);
      let meta=e.device;
      if (!meta&&group&&!group.other&&!/^(scene|automation|script|input_boolean)$/.test(dom))
        meta={key:group.id,name:group.name,area:group.area,label:e.label,kind:group.kind};
      const lost=s.liveConnected&&s.savedEntities.has(id)&&!s.liveIds.has(id);
      return {...e,...(lost?{missing:true,unavailable:true,is_on:false,state:'unknown',attributes:{}}:{}),
        domain:dom,name:alias||e.friendly_name||e.name||id,device:meta?{...meta,alias}:null};
    });
  }
  function tone(c) {
    if (c.alert||c.absent) return 'red';
    if (c.down) return 'muted';
    if (c.domain==='climate'&&c.primary.state==='heat') return 'gold';
    if (['light','energy','sun'].includes(c.groupKind)) return 'gold';
    if (['climate','temperature','humidity','fan','fridge','purifier','water_heater','water','air'].includes(c.groupKind)) return 'blue';
    if (['lock','alarm','media','camera','speaker','presence','contact'].includes(c.groupKind)) return 'lilac';
    return 'mint';
  }
  function subline(c) {
    const e=c.primary;
    if (e.waiting) return '等待读取';
    const hint=M.statusHint(c);
    if (hint) return hint;
    if (c.separate&&c.channels.length>1) {
      const n=c.channels.filter(M.isOn).length;
      return `${n} / ${c.channels.length} 路开启${c.missing?' · 部分离线':''}`;
    }
    if (e.domain==='button'&&e.state==='unknown') return '按键';
    if (c.missing&&!e.unavailable) return '部分状态不可用';
    if (e.unavailable) return M.readout(e);
    if (c.separate) return M.label(e)+' · '+M.readout(e);
    if (e.controllable||e.domain==='lock'||e.domain==='camera'||e.domain==='valve'||e.domain==='alarm_control_panel') return M.readout(e);
    return c.members.length>1?c.members.length+' 项读数':'只读';
  }
  // A thermometer changing must not replace a keyboard editor, a touch target
  // or the IME composition buffer of a different card. Match by ID, never index.
  function updateConsole(box,html) {
    const template=document.createElement('template');
    template.innerHTML=html;
    const key=n=>n.dataset.hcCard||n.id||n.classList[0]||n.localName;
    function patch(parent,fresh) {
      const old=new Map([...parent.children].map(n=>[key(n),n]));
      let i=0;
      for (const next of [...fresh.children]) {
        const k=key(next), prev=old.get(k);
        old.delete(k);
        let el=prev;
        if (!prev) el=next;
        else if (next.id==='hcAdminGrid'||next.classList.contains('hc-find')) patch(prev,next);
        else if (next.hasAttribute('data-hc-card')) {
          const markup=next.outerHTML;
          if (prev._hcMarkup!==markup) {
            // Keep an unsent dual-setpoint pair only on the same entity,
            // with the same targets, limits, step and current permissions.
            const pair=prev.querySelector('.hc-pair');
            if (pair?.isEqualNode(next.querySelector('.hc-pair'))) {
              for(const a of next.attributes) prev.setAttribute(a.name,a.value);
              patch(prev,next);
            } else el=next;
          }
          el._hcMarkup=markup;
        } else if (next.id!=='hcSearch' && !prev.isEqualNode(next)) {
          if (next.classList.contains('hc-drawer')&&prev.querySelector('.hc-pair')&&
              prev.querySelector('.hc-pair').isEqualNode(next.querySelector('.hc-pair'))) {
            const a=prev.querySelector('.hc-pair'),b=next.querySelector('.hc-pair');
            b.querySelectorAll('input').forEach((n,i)=>{n.value=a.querySelectorAll('input')[i].value;});
          }
          el=next;
        }
        if(el!==prev&&prev) prev.replaceWith(el);
        if(parent.children[i]!==el) parent.insertBefore(el,parent.children[i]||null);
        i++;
      }
      for(const el of old.values()) el.remove();
    }
    patch(box.firstElementChild,template.content.firstElementChild);
  }
  function mount(root,esc,{getState,sendCmd,refreshLive,goTab,jumpToCard,showToast}) {
    const box=root.querySelector('#haConsolePanel'), ui=controls.create(esc);
    const expanded=new Set();
    let filter='all',areaFilter='',query='',kind='',drag=null;
    function renderCard(c,s,lead){
      const e=c.primary,open=expanded.has(c.key);
      const on=M.isOn(c), key=esc(c.key);
      const cls=['hc-card',on?'is-on':c.controllable&&!c.down&&!c.alert&&!M.setting(e)&&!['scene','script','button'].includes(e.domain)?'is-off':'',
        c.down?'is-muted':'',lead?'is-lead':'',open?'is-open':'',!c.controllable?'readings':''].filter(Boolean).join(' ');
      const name=esc(c.name);
      const summary=[subline(c),c.room&&!c.name.includes(c.room)?c.room:''].filter(Boolean).join(' · ');
      const power=!c.separate&&!e.unavailable&&!e.missing?ui.power(e,c.name,s):'';
      const passive=['lock','camera','alarm_control_panel','valve'].includes(c.domain)||(c.groupKind==='lock'&&!c.controllable);
      const {face,drawer,caption}=ui.contents(c,s,open);
      const button=`data-hc-toggle="${key}" aria-expanded="${open}"`;
      const hint=open?'收起':'展开';
      return `<article class="${cls}" data-tone="${tone(c)}" data-hc-card="${key}" aria-label="${name}">
        <div class="hc-hd">
          <button type="button" class="hc-ident" ${button} aria-label="${hint}${name}的详情">
            <span class="hc-ic">${iconSvg(c.alert?'warn':c.groupKind)}</span>
            <span class="hc-meta"><b>${name}</b><small>${esc(summary)}</small></span>
          </button>
          <div class="hc-hd-act">${power||(passive?'<span class="hc-ro-tag">只读</span>':'')}
            <button type="button" class="hc-more-btn" ${button} aria-label="${hint}${name}更多功能">${open?'−':'⋯'}</button></div>
        </div>
        ${face}
        ${caption&&!open?`<button type="button" class="hc-expand" ${button}>${esc(caption)}<span>›</span></button>`:''}
        ${open?`<div class="hc-drawer">${drawer}<div class="hc-foot"><span>${c.members.length} 项功能</span>
          <button type="button" class="btn sm" data-hc-edit-card="${key}"${s.busy?' disabled':''}>改名 / 调序 ›</button></div></div>`:''}
      </article>`;
    }
    const match=(name,words)=>words.every(x=>name.includes(x));
    function refreshGrid(){
      const grid=box.querySelector('#hcAdminGrid');
      if (!grid) return;
      const words=query.trim().toLowerCase().split(/\s+/).filter(Boolean);
      const allowed=filter==='scenes';
      const empty=box.querySelector('#hcEmpty');
      let shown=0,last;
      for(const card of grid.querySelectorAll('article')){
        const visible=!allowed && match(card._search,words) && (!kind||card._type===kind);
        card.hidden=!visible;
        if (visible) {++shown;last=card;}
        card.style.gridColumn='';
      }
      if(shown===1) last.style.gridColumn='1/-1';
      grid.hidden=!shown;
      if (empty) {
        empty.hidden=shown>0||allowed;
        empty.textContent=words.length||kind||areaFilter?'没有符合条件的设备。':filter==='need'?'目前没有需关注的设备。':filter==='on'?'目前没有开启的设备。':'只有快捷场景，尚未选择设备。';
      }
    }
    function render(quiet=false){
      const s=getState();
      if (!box||s.tab!=='console') return;
      if (!s.url||!s.tokenSet||!s.entities.length){
        const connect=!s.url||!s.tokenSet;
        box.innerHTML=`<div class="card"><div class="ha-empty">${connect?'先配置 Home Assistant 地址和访问令牌。':'还没有给本屏选择设备。'}
          <div class="ha-acts"><button type="button" class="btn sm solid" data-hc-go="${connect?'connect':'pick'}">${connect?'配置连接':'选择设备'}</button></div></div></div>`;
        return;
      }
      const {cards,scenes}=packCards(selectedRows(s));
      const areas=[...new Set(cards.map(c=>c.room).filter(Boolean))];
      const totalOn=cards.filter(M.isOn).length, need=cards.filter(c=>!c.primary.waiting&&M.needsAttention(c)).length;
      if (areaFilter&&!areas.includes(areaFilter)) areaFilter='';
      if (filter==='scenes'&&!scenes.length) filter='all';
      const sceneView=filter==='scenes';
      const shown=cards.filter(c=>(filter!=='on'||M.isOn(c))&&(filter!=='need'||(!c.primary.waiting&&M.needsAttention(c)))&&(!areaFilter||c.room===areaFilter));
      const types=[...new Set(shown.map(c=>M.typeOf(c)))];
      if (kind&&!types.includes(kind)) kind='';
      const lead=shown.length%2===1&&shown[0].domain==='climate'&&!shown[0].separate?shown[0]:null;
      const preview=s.dirty||s.rawDirty;
      const stale=!s.liveConnected;
      const warning=!s.enabled?'总开关已关闭，屏幕入口已隐藏。':preview?'正在预览未保存的排布。保存或撤销后可控制设备。':
        s.liveError||(!s.busy&&stale?'暂未读到实时状态，请刷新后再试。':'');
      const stamp=s.updatedAt?new Date(s.updatedAt*1000).toLocaleTimeString('zh-CN',{hour12:false}):'';
      const liveLabel=s.busy==='live'?'刷新中…':s.busy==='control'?'执行中…':!s.enabled?'已关闭':preview?'排布预览':stale?'未同步':(stamp?'更新于 '+stamp:'已同步');
      const kpi=(k,n,t,klass='')=>`<button type="button" class="hc-kpi ${klass}" data-hc-flt="${k}" aria-pressed="${filter===k&&!(k==='all'&&areaFilter)}"${k==='scenes'&&!n?' disabled':''}><strong>${n}</strong><span>${t}</span></button>`;
      const stats=kpi('all',cards.length,'全部设备')+kpi('on',totalOn,'已开启','ok')+kpi('need',need,'需关注',need?'warn':'')+kpi('scenes',scenes.length,'场景');
      const quick=(sceneView||filter==='all'&&!areaFilter)&&scenes.length?`<div class="hc-scenes" aria-label="快捷场景">${scenes.map(sc=>{
        const art=M.sceneArt(sc.name);
        return `<button type="button" class="hc-sc-btn" data-art="${art}" data-hc-act="turn_on" data-hc-eid="${esc(sc.entity_id)}"${controls.available(s,sc)?'':' disabled'}>${sceneIcon(art)}<span>${esc(sc.name)}</span></button>`;
      }).join('')}</div>`:'';
      const areaPills=areas.length?`<div class="hc-pills">${['',...areas].map(x=>`<button type="button" class="hc-pill" data-hc-area="${esc(x)}" aria-pressed="${areaFilter===x}">${esc(x||'全部区域')}</button>`).join('')}</div>`:'';
      const search=cards.length>=7||query||kind?`<div class="hc-find">
        <input id="hcSearch" class="inp" type="search" placeholder="搜索设备、房间或功能" aria-label="搜索设备" value="${esc(query)}">
        <select class="inp" id="hcType" aria-label="设备分类"><option value="">全部分类</option>${types.map(t=>`<option value="${esc(t)}"${kind===t?' selected':''}>${esc(t)}</option>`).join('')}</select>
      </div>`:'';
      const left=box.querySelector('.hc-pills')?.scrollLeft||0,sl=box.querySelector('.hc-scenes')?.scrollLeft||0;
      const current=document.activeElement;
      const focus=box.contains(current)?current:null;
      const oldCard=focus?.closest('[data-hc-card]')?.dataset.hcCard;
      const tabs='button,input,select';
      const index=oldCard?[...focus.closest('[data-hc-card]').querySelectorAll(tabs)].indexOf(focus):-1;
      const html=`<div class="card">
        <div class="card-hd hc-top"><h2>设备控制</h2><span class="sub" role="status">${esc(liveLabel)}</span>
          <button type="button" class="btn sm" id="btnHaLiveRefresh"${!s.enabled||s.busy||preview?' disabled':''}>刷新</button></div>
        ${warning?`<div class="note warn" role="status">${esc(warning)}</div>`:''}
        <div class="hc-kpi-row">${stats}</div>${quick}
        ${sceneView?'':areaPills+search+`<div class="hc-grid" id="hcAdminGrid">${shown.map(c=>renderCard(c,s,c===lead)).join('')}</div><div id="hcEmpty" class="ha-empty" hidden></div>`}
      </div>`;
      if (quiet===true && box.querySelector('.hc-top')) updateConsole(box,html);
      else box.innerHTML=html;
      const pills=box.querySelector('.hc-pills'),rail=box.querySelector('.hc-scenes');
      if (pills) pills.scrollLeft=left;
      if (rail) rail.scrollLeft=sl;
      let refocus=null;
      box.querySelectorAll('article').forEach((el,i)=>{
        const c=shown[i];
        if (!el._hcMarkup) el._hcMarkup=el.outerHTML;
        el._search=[c.name,c.room,c.area,M.typeOf(c),...c.members.flatMap(e=>[e.entity_id,M.label(e),e.name,e.friendly_name])].join(' ').toLowerCase();
        el._type=M.typeOf(c);
        if (oldCard===c.key && index>=0) refocus=el.querySelectorAll(tabs)[index];
      });
      refreshGrid();
      if (focus?.isConnected) return;
      if (refocus) refocus.focus({preventScroll:true});
      else if (focus?.id) root.querySelector('#'+focus.id)?.focus({preventScroll:true});
    }
    async function issue(el){
      let payload;
      try { payload=controls.command(el); }catch(e){showToast(e.message);return;}
      const hint=el.getAttribute('aria-label')||el.textContent.trim();
      const accepted=await sendCmd(payload,hint);
      if (!accepted) render();
    }
    box.addEventListener('click',ev=>{
      const b=ev.target.closest('button');
      if (!b||b.disabled||!box.contains(b)) return;
      const ds=b.dataset;
      if (ds.hcGo) return goTab(ds.hcGo);
      if (ds.hcEditCard) return jumpToCard(ds.hcEditCard);
      if (b.id==='btnHaLiveRefresh') return refreshLive();
      if (ds.hcFlt) {
        filter=ds.hcFlt;areaFilter=kind=query='';
        render();
        box.querySelector('[data-hc-flt="'+filter+'"]')?.focus({preventScroll:true});
      } else if (ds.hcArea!=null) {
        areaFilter=ds.hcArea;
        render();
        const next=[...box.querySelectorAll('[data-hc-area]')].find(v=>v.dataset.hcArea===areaFilter);
        next?.focus({preventScroll:true});
        next?.scrollIntoView({block:'nearest',inline:'nearest'});
      } else if (ds.hcToggle){
        const k=ds.hcToggle;
        if (expanded.has(k)) expanded.delete(k);else expanded.add(k);
        render();
        const card=[...box.querySelectorAll('[data-hc-card]')].find(v=>v.dataset.hcCard===k);
        card?.querySelector('.hc-more-btn')?.focus({preventScroll:true});
        if (expanded.has(k)&&card?.getBoundingClientRect().bottom>innerHeight)
          card.querySelector('.hc-hd').scrollIntoView({block:'start'});
      } else if (ds.hcAct) {
        if (b.getAttribute('aria-pressed')==='true'&&!['media_mute','media_shuffle'].includes(ds.hcAct)) return;
        issue(b);
      }
    });
    box.addEventListener('input',ev=>{
      const el=ev.target;
      if (el.id==='hcSearch'){query=el.value;refreshGrid();return;}
      if (el.dataset.hcRange) el.closest('label').querySelector('output').textContent=controls.fmt(el.dataset.hcRange,+el.value);
    });
    box.addEventListener('change',ev=>{
      const el=ev.target;
      if (el.id==='hcType'){kind=el.value;refreshGrid();return;}
      if (el.disabled||!box.contains(el)) return;
      if ((el.dataset.hcRange&&el.value!==el.defaultValue&&drag?.slider!==el)||(el.tagName==='SELECT'&&el.dataset.hcAct)) issue(el);
    });
    box.addEventListener('keydown',ev=>{
      if(ev.key==='Enter' && !ev.isComposing && ev.target.type==='number') {
        ev.preventDefault();
        ev.target.closest('.hc-pair')?.querySelector('[data-hc-act]')?.click();
      }
    });
    box.addEventListener('pointerdown',ev=>{
      if (!ev.isPrimary) return;
      drag={id:ev.pointerId,slider:ev.target.matches('input[type=range]:enabled')?ev.target:null};
    });
    function release(ev){
      if(!drag || (ev.type==='blur'?ev.target!==window:ev.pointerId!==drag.id)) return;
      const {slider}=drag;
      drag=null;
      if(!slider||!box.contains(slider)) return;
      if(ev.type!=='pointerup') return render();
      // On touch WebKit, pointerup may be the only end event. A native
      // change replaces the old input synchronously before this fallback.
      setTimeout(()=>{
        if (!drag&&box.contains(slider)&&!slider.disabled&&slider.value!==slider.defaultValue) issue(slider);
      },0);
    }
    for (const ev of ['pointerup','pointercancel','blur']) window.addEventListener(ev,release,true);
    function destroy(){
      for (const ev of ['pointerup','pointercancel','blur']) window.removeEventListener(ev,release,true);
    }
    return {render,packCards,destroy,interacting:()=>!!drag,
      clearTyping:()=>{drag=null;},reset:()=>{filter='all';areaFilter=kind=query='';expanded.clear();drag=null;}};
  }
  window.tsHaConsole={style,mount,packCards,selectedRows,iconSvg,sceneIcon,tone,subline};
})();

'use strict';
const assert = require('node:assert/strict');

// Use the real panel and its HTTP contract, with all requests intercepted by openPage.
module.exports = async function checkHaPanel(browser, openPage) {
  const state = {ok:true, ha_rev:'1', plugins:{home_assistant:true}, home_theme:{active:'vista'},
    alarms:[], messages:{recent:[]}, music:{playing:false}};
  const make = (id, name, attrs={}, value='on') => {
    const domain = id.split('.')[0];
    return {entity_id:id, domain, name, attributes:attrs, controllable:domain!=='sensor',
      state:value, state_text:value, is_on:!['off','unavailable','unknown'].includes(value), unavailable:value==='unavailable'};
  };
  const rows = [
    make('light.a','客厅灯',{brightness:200}), make('climate.b','客厅空调',{temperature:24.5,target_temp_step:0.5,max_temp:25},'cool'),
    make('cover.c','客厅窗帘',{current_position:50,supported_features:11},'open'), make('light.d','卧室灯',{},'off'),
    make('fan.e','卧室风扇',{percentage:33,percentage_step:100/3,supported_features:49}),
    make('sensor.f','客厅温度',{unit_of_measurement:'°C'},'22'), make('input_boolean.g','辅助开关',{},'off'),
    make('switch.h','卧室插座',{},'unavailable'), make('scene.i','晚安',{member_count:3},'unknown'),
    make('scene.j','观影',{member_count:1},'unknown'),
    make('scene.away','离家',{member_count:3},'unknown'),
  ];
  const writes = [];
  let items = rows, online = true;
  const status = () => ({ok:true,enabled:true,configured:true,connected:online,stale:!online,entities:items});
  const {page:p,errors} = await openPage(browser,'home',1280,async (url,req) => {
    if (url === '/api/home/state') return {json:state};
    if (url === '/api/home/ha/status') return {json:status()};
    if (url === '/api/home/ha/call') {
      const command = req.postDataJSON(), e = rows.find(r => r.entity_id === command.entity_id);
      writes.push(command);
      if (command.temperature) e.attributes.temperature=command.temperature;
      if (command.percentage) e.attributes.percentage=command.percentage;
      if (command.brightness_pct) e.attributes.brightness=Math.round(255*command.brightness_pct/100);
      if (command.action==='turn_off') { e.state='off'; e.is_on=false; }
      await new Promise(resolve => setTimeout(resolve,65));
      return {json:{ok:true,status:status(),entity:e}};
    }
  });
  const panel = p.locator('#haPage'), at = selector => panel.locator(selector);
  const click = selector => at(selector).tap();
  const open = async () => {
    await p.evaluate(()=>window.__tsHaPanel.open());
    await at('.ha-unit').first().waitFor();
  };
  const ids = () => at('#haGrid [data-unit]').evaluateAll(els=>els.map(el=>el.dataset.unit));
  const idle = async () => p.waitForFunction(()=>!document.querySelector('#haPage [aria-busy=true],#haRefresh:disabled'));
  const verify = async expected => {
    await idle();
    assert.deepEqual(writes.splice(0),[expected]);
  };
  try {
    await p.waitForFunction(()=>window.__tsHaPanel?.available());
    await open();
    assert.deepEqual(await ids(),rows.slice(0,6).map(e=>e.entity_id));
    assert.deepEqual(await at('#haScenes [data-scene]').evaluateAll(nodes=>nodes.map(n=>n.dataset.scene)),['night','movie','away']);
    await click('[data-unit="scene.away"]');
    assert.match(await at('#haConfirm').innerText(),/离家/);
    await click('#haAccept');
    await verify({entity_id:'scene.away',action:'turn_on'});
    await click('[data-command=warmer]');
    await verify({entity_id:'climate.b',action:'set_temperature',temperature:25});
    assert(await at('[data-command=warmer]').isDisabled());
    // Three quick taps are one wish, shown at once and sent once.
    for (let i=0;i<3;i++) await at('[data-command=cooler]').evaluate(el=>el.click());
    assert.match(await at('[data-unit="climate.b"] .hc-face').innerText(),/23\.5/);
    assert.equal(writes.length,0);
    await verify({entity_id:'climate.b',action:'set_temperature',temperature:23.5});
    await click('[data-command=fan-100]');
    await verify({entity_id:'fan.e',action:'set_percentage',percentage:100});
    assert.equal(await at('[data-command=fan-100]').getAttribute('aria-pressed'),'true');
    await click('[data-command=stop]');
    await verify({entity_id:'cover.c',action:'stop'});
    const slider = at('input[type=range]');
    await slider.evaluate(el=>{
      for(const v of ['50','60','70']) { el.value=v; el.dispatchEvent(new Event('input',{bubbles:true})); }
    });
    assert.equal(await at('output').textContent(),'70%');
    assert.equal(writes.length,0);
    await slider.dispatchEvent('change');
    await verify({entity_id:'light.a',action:'set_brightness',brightness_pct:70});
    // Touch WebKit need not dispatch change after input. Check the actual tap as well.
    const box = await slider.boundingBox();
    const posted = p.waitForRequest(req => new URL(req.url()).pathname === '/api/home/ha/call');
    await p.touchscreen.tap(box.x + box.width * 0.3, box.y + box.height / 2);
    const level = (await posted).postDataJSON().brightness_pct;
    assert(level >= 20 && level <= 40);
    await verify({entity_id:'light.a',action:'set_brightness',brightness_pct:level});
    await click('[data-unit="scene.i"]');
    assert(await at('#haConfirm').isVisible());
    await p.keyboard.press('Escape');
    assert(!await at('#haConfirm').isVisible());
    assert.equal(writes.length,0);
    await click('[data-unit="scene.i"]');
    await click('#haAccept');
    await verify({entity_id:'scene.i',action:'turn_on'});
    await click('[data-unit="scene.j"]');
    await verify({entity_id:'scene.j',action:'turn_on'});
    await click('[data-filter="room:卧室"]');
    assert.deepEqual(await ids(),['light.d','fan.e','switch.h']);
    await click('[data-filter=全部]');
    await click('#haPages button:last-child');
    assert.deepEqual(await ids(),['input_boolean.g','switch.h']);
    assert.match(await at('[data-unit="switch.h"]').innerText(),/设备离线/);
    assert.equal(await at('[data-unit="switch.h"] [data-command]').count(),0);
    await p.setViewportSize({width:800,height:1280});
    assert(!await at('#haEdit').isVisible());        // only the favourites can be edited
    await click('[data-filter=常用]');
    await click('#haEdit');
    await click('[data-unit="climate.b"] [data-order=up]');
    await click('[data-unit="light.d"] [data-order=remove]');
    await click('[data-unit="input_boolean.g"] [data-order=add]');
    await click('#haSave');
    await click('#haBack');
    await open();
    assert.deepEqual(await ids(),['climate.b','light.a','cover.c','fan.e','sensor.f','input_boolean.g']);
    await click('[data-unit="scene.i"]');
    online=false;
    await p.evaluate(()=>window.__tsHaPanel.refresh());
    await idle();
    assert(!await at('#haConfirm').isVisible());
    assert.equal(await at('#haGrid button:enabled,#haScenes button:enabled,#haGrid input:enabled').count(),0);
    online=true;
    items=[rows[6]];
    state.ha_rev='2';
    await p.evaluate(()=>poll());
    await at('.ha-power').waitFor();
    assert(!await at('#haFilters').isVisible());
    assert(!await at('#haScenes').isVisible());
    await at('.ha-power').evaluate(el=>{el.click();el.click();});
    await verify({entity_id:'input_boolean.g',action:'turn_on'});
    state.ha_rev='';
    await p.evaluate(()=>poll());
    await panel.waitFor({state:'hidden'});
    assert.deepEqual(errors,[]);
  } finally {
    await p.close();
  }
};

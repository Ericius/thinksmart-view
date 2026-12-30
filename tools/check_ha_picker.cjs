'use strict';
const assert = require('node:assert/strict');

// A slow or enormous HA device must not crowd the picker, hide other rooms or change any screen.
module.exports = async function checkHaPicker(browser, openPage) {
  const groups = [
    {id:'d1', name:'燃气热水器',area:'厨房'}, {id:'d2',name:'温湿度传感器', area:'客厅'},
    {id:'d3', name:'温湿度传感器',area:'书房'}, {id:'d4',name:'冰箱',area:'厨房'},
    {id:'d5',name:'网关',area:'弱电箱'}, {id:'x1',name:'辅助开关',other:true},
  ];
  function item(group,entity_id,label,common=true,unavailable=false) {
    const domain = entity_id.split('.')[0];
    return {group,entity_id,domain,label,common,unavailable,controllable:domain!=='sensor',
      state_text:unavailable?'离线':domain==='sensor'?'20 ℃':'已关闭',
      name:label, friendly_name:groups.find(g=>g.id===group).name+' '+label};
  }
  for (const g of groups) g.kind=({d1:'water_heater',d2:'temperature',d3:'temperature',d4:'fridge',d5:'hub'})[g.id];
  const one = 'input_boolean.test', long = 'sensor.' + 'x'.repeat(95) + '_temperature';
  const entities = [item('x1',one,'联想屏联动测试'), item('d1','switch.heater','电源'),
    ...Array.from({length:224}, (_,i)=>item('d1','switch.slot_'+i,'工作日时段 '+i,false)),
    item('d2',long,'温度'), item('d3','sensor.study','温度'),
    item('d4','sensor.freezer','冷冻室温度',true,true),
    item('d4','sensor.fridge','冷藏室温度',true,true),
    item('d5','button.diagnose','设备诊断 <img src=x>',false)];
  for (const width of [390,1440]) {
    const writes = [], controls = [];
    let finds = 0;
    const cfg = {ok:true,enabled:true,url:'http://ha.local:8123',token_set:true,
      entities:[one],aliases:{},status:{entities:entities.slice(0,1)}};
    const {page:p,errors} = await openPage(browser,'admin',width,async (url,req)=>{
      if (url === '/admin/api/ha') {
        if (req.method()==='POST') {
          const body=req.postDataJSON();
          writes.push(body);
          Object.assign(cfg,body);
        }
        return {json:cfg};
      }
      if (url === '/admin/api/ha/call') controls.push(url);
      if (url === '/admin/api/ha/discover') {
        finds++;
        return {json:{ok:true,registry:true,groups,entities,blocked:3}};
      }
      return {json:{ok:true,logged_in:true,plugins:{home_assistant:true},themes:[],settings:{},items:[]}};
    });
    await p.evaluate(w => {document.documentElement.dataset.theme=w===390?'light':'dark';location.hash='cfg-ha';},width);
    const by = s => p.locator(s);
    const goTab = name => by(`[data-ha-tab="${name}"]`).click();
    const search = q => by('#haPickSearch').fill(q);
    const pick = id => by('[data-ha-pick="'+id+'"]');
    const groupsEl = by('.hp-group');
    // The list loads by itself, the button reads it again.
    await goTab('pick');
    await groupsEl.first().waitFor();
    assert.equal(finds,1);
    await by('#btnHaDiscover:enabled').click();
    await by('#btnHaDiscover:enabled').waitFor();
    assert.equal(finds,2);
    assert.equal(await groupsEl.count(),5);
    assert.equal(await by('#haPickList [data-ha-pick]').count(),0);
    assert.match(await by('#hpIntro').textContent(),/隐藏 3 项/);
    assert.equal(await by('#hpConnect').evaluate(d=>d.open),false);
    assert.equal(await by('#haAdminCard').evaluate(d=>d.scrollWidth<=d.clientWidth+1),true);
    assert.equal(await by('.hp-group').filter({hasText:'温湿度传感器'}).count(),2);
    const heater=by('.hp-group').filter({hasText:'燃气热水器'});
    await heater.locator('summary').first().click();
    await pick('switch.heater').waitFor();
    assert.equal(await by('.hp-more[open]').count(),0);
    assert.equal(await heater.locator('[data-ha-pick]').count(),1);
    await heater.locator('[data-hp-common]').check();
    assert(await pick('switch.heater').isChecked());
    assert.equal(await by('#haSelList .ha-sel-item').count(),2);
    await heater.locator('[data-hp-common]').uncheck();
    assert.equal(await by('#haSelList .ha-sel-item').count(),1);
    if (process.env.HA_TEST_SHOTS) await by('#haPickWrap').locator('..').screenshot({
      path:process.env.HA_TEST_SHOTS+'/picker-'+width+'.png'});
    await by('.hp-more summary').click();
    await pick('switch.slot_223').waitFor({state:'attached'});
    await search('时段 223');
    assert.equal(await groupsEl.count(),1);
    await pick('switch.slot_223').check();
    assert.equal(await by('#haSelList .ha-sel-item').count(),2);
    assert.match(await by('#hpCount').textContent(),/2 \/ 128/);
    await search('客厅 温度');
    assert.equal(await groupsEl.count(),1);
    await pick(long).check();
    await search('冷藏');
    assert.equal(await groupsEl.count(),1);
    assert.match(await groupsEl.first().textContent(),/离线/);
    await search('格式化');
    assert.equal(await groupsEl.count(),0);
    await by('[data-hp-tab=all]').click();
    assert.equal(await groupsEl.count(),6);
    await search('diagnose');
    await pick('button.diagnose').waitFor();
    assert.equal(await by('.hp-row img').count(),0);
    await by('[data-hp-tab=selected]').click();
    assert.equal(await groupsEl.count(),3);
    await search('slot_223');
    await pick('switch.slot_223').uncheck();
    await goTab('layout');
    await by('details:has([data-ha-alias="'+long+'"]) > summary').click();
    await by('[data-ha-alias="'+long+'"]').fill('客厅温度');
    await goTab('pick');
    await by('[data-hp-tab=selected]').click();
    assert.equal(await groupsEl.count(),2);
    assert.deepEqual(writes,[]);
    await by('#btnHaSave').click();
    await by('#haStickySave').waitFor({state:'hidden'});
    assert.deepEqual(writes,[{url:cfg.url,entities:[one,long],aliases:{[long]:'客厅温度'}}]);
    await search('客厅温度');
    assert.equal(await pick(long).isChecked(),true);
    await goTab('layout');
    await by('[data-ha-del="'+long+'"]').click();
    await goTab('pick');
    await search('温度');
    assert.equal(await pick(long).isChecked(),false);
    await by('[data-hp-tab=common]').click();
    await by('#hpRoom').selectOption('厨房');
    assert.equal(await groupsEl.count(),2);
    await by('#hpKind').selectOption('厨电');
    assert.equal(await groupsEl.count(),1);
    await groupsEl.locator('[data-hp-common]').check();
    await by('#hpReset').click();
    await by('#hpRoom').selectOption('书房');
    await groupsEl.locator('[data-hp-common]').check();
    await by('#hpReset').click();
    await goTab('layout');
    assert.equal(await by('.hp-current').count(),3);
    assert.equal(await by('.hp-current').nth(1).locator('.ha-sel-item').count(),2);
    assert.match(await by('#haCount').innerText(),/3 张卡/);
    await by('.hp-current > summary').nth(1).click();
    await by('[data-ha-up="sensor.fridge"]').click();
    assert.equal((await by('#haRawEntities').inputValue()).split('\n')[1],'sensor.fridge');
    await by('[data-ha-up="sensor.freezer"]').click();
    // Order: arrow keys on the grip, then the same way back and forth with a drag.
    const order = async () => (await by('#haRawEntities').inputValue()).split('\n');
    const grip = i => by('.hp-block .ts-dock-grip').nth(i);
    await grip(1).press('ArrowUp');
    assert.deepEqual(await order(),['sensor.freezer','sensor.fridge',one,'sensor.study']);
    const drag = async (from,to) => {
      await grip(from).evaluate(e=>e.scrollIntoView({block:'center'}));
      const a = await grip(from).boundingBox(), x = a.x+a.width/2;
      await p.mouse.move(x,a.y+a.height/2);
      await p.mouse.down();
      const b = await grip(to).boundingBox(), end = b.y+b.height/2+(to>from?16:-16);   // opened cards close when a drag starts
      for (let i=1;i<=8;i++) await p.mouse.move(x,a.y+a.height/2+(end-a.y-a.height/2)*i/8);
      await p.mouse.up();
    };
    await drag(0,1);
    assert.deepEqual(await order(),[one,'sensor.freezer','sensor.fridge','sensor.study']);
    await drag(1,0);
    assert.deepEqual(await order(),['sensor.freezer','sensor.fridge',one,'sensor.study']);
    assert.equal(await by('#haAdminCard').evaluate(d=>d.scrollWidth<=d.clientWidth+1),true);
    if (process.env.HA_TEST_SHOTS) await by('.hp-current[open] summary').evaluateAll(nodes=>nodes.forEach(n=>n.parentElement.open=false));
    if (process.env.HA_TEST_SHOTS) await by('#haSelList').locator('..').screenshot({
      path:process.env.HA_TEST_SHOTS+'/selected-'+width+'.png'});
    await by('#btnHaSave').click();
    await by('#haStickySave').waitFor({state:'hidden'});
    assert.deepEqual(writes.at(-1).entities,['sensor.freezer','sensor.fridge',one,'sensor.study']);
    await goTab('connect');
    await by('#hpConnect summary').click();
    await by('#haUrlInp').fill('http://other.local:8123');
    await goTab('pick');
    assert.equal(await by('#haPickWrap').isVisible(),false);
    await goTab('console');
    assert.equal(await by('#haAdminCard').evaluate(d=>d.scrollWidth<=d.clientWidth+1),true);
    assert.deepEqual(controls,[]);
    assert.deepEqual(errors,[]);
    await p.close();
  }
};

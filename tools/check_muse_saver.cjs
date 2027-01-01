// Offline WebKit test. Invoked from check_muse_desktop.cjs with the real settings and overlay.
'use strict';
const assert=require('node:assert/strict'), path=require('node:path');
const sample={version:1,scene:'ridge',palette:'jade',size:'large',motion:true,layout:'left',
  face:'light',spacing:'regular',details:'date,weather,note',note:'山风有信，日子有光'};
module.exports=async function designs(page,{width,height,phase,desk,shot,reads,admin=false}) {
  let rev=1,target='',draft=null,current=null,undo=false;
  const calls=[],output=process.env.MUSE_OUTPUT;
  const endpoint='**/api/muse/saver';
  const handle=async r=>{
    const req=r.request(),{action,rev:seen}=req.postDataJSON();
    assert.equal(req.headers()['x-ts-saver'],'1');
    assert.equal(req.headers().origin,new URL(req.url()).origin);
    calls.push(action);
    if(action==='live')return r.fulfill({json:{ok:true,current}});
    if(action!=='read'){
      if(seen!==rev)return r.fulfill({status:409,json:{ok:false,error:'设计已经变化'}});
      if(action==='enable')target='M12FE87';
      if(action==='accept'){current=draft;draft=null;undo=true}
      rev++;
    }
    return r.fulfill({json:{ok:true,paired:true,rev,draft,current,target,undo}});
  };
  await page.route(endpoint,handle);
  const entry=page.locator(admin?'#devMuseDesign':'#svDesign');
  await entry.scrollIntoViewIfNeeded();
  await page.waitForTimeout(350);
  await entry.tap();
  const dialog=page.locator('#museDesignDialog'),button=id=>dialog.locator('#'+id);
  await dialog.waitFor();
  const capture=async tag=>{
    await page.waitForTimeout(250);
    if(output)await page.screenshot({path:path.join(output,(admin?'web-':'device-')+width+'-'+tag+'.png')});
  };
  await button('enable').tap();
  await button('target').waitFor();
  assert.equal(await button('target').innerText(),'M12FE87');
  draft={...sample};rev++;
  await button('read').tap();
  await button('accept').waitFor();
  await capture('draft');
  assert.equal(await dialog.locator('.note').innerText(),sample.note);
  for(const m of ['port','land']){
    await button(m).tap();
    await page.waitForTimeout(90);
    const [w,h]=await dialog.locator('.ms-art').evaluate(e=>[e.clientWidth,e.clientHeight]);
    assert(w>80&&h>80&&((m==='port')===(w<h)),[w,h,m]);
  }
  await button('accept').tap();
  assert.equal(current,null);
  draft={...sample,note:'新草稿需重新预览'};rev++;
  await button('accept').tap();
  await dialog.getByText('设计已经变化').waitFor();
  assert.equal(current,null);
  await button('read').tap();
  await dialog.getByText(draft.note).waitFor();
  await button('accept').tap();
  await button('accept').tap();
  await button('reset').waitFor();
  await button('close').tap();
  await dialog.waitFor({state:'detached'});
  assert.equal(calls.filter(x=>x==='accept').length,2);
  if(!admin){
    const old=reads();
    await phase('saver');
    await desk.locator('.ms-art .time').waitFor();
    await shot('custom');
    assert.equal(await desk.locator('.note').innerText(),current.note);
    assert.equal(await desk.locator('.md-panel').count(),0);
    assert.equal(reads(),old,'family data requested for a custom design');
    await phase('blank');
    await desk.locator('.ms-art').waitFor({state:'detached'});
    await phase('awake');
    await page.waitForTimeout(470);
  }
  await page.unroute(endpoint,handle);
  console.log('PASS',admin?'admin':'kiosk',width,'design, consent, new draft conflicts, apply, cleanup');
};

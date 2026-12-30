'use strict';
const assert = require('node:assert/strict');

// Drive the real admin switch and desktop with a shared, local-only test backend.
module.exports = async function checkHaDock(browser, openPage) {
  const device = {entity_id:'light.room', name:'书房灯', domain:'light', state_text:'已打开', controllable:true};
  const saved = {ok:true, enabled:false, url:'http://ha.local:8123', token_set:true, aliases:{}, entities:[device.entity_id]};
  const json = data => ({json:data});
  const flags = () => ({home_assistant:saved.enabled, weather:true, qqmusic:true, monitor:true, tutor:true, market:true, muse:true});
  const admin = await openPage(browser, 'admin', 1440, async (url, req) => {
    const post = req.method() === 'POST';
    if (url === '/admin/api/plugins') {
      if (post) {
        const patch = req.postDataJSON().plugins;
        assert.deepEqual(Object.keys(patch), ['home_assistant']);
        saved.enabled = patch.home_assistant;
      }
      return json({ok:true, plugins:[], flags:flags()});
    }
    if (url === '/admin/api/ha') {
      if (post) saved.entities = req.postDataJSON().entities;
      return json(saved);
    }
    if (url === '/admin/api/ha/discover') return json({ok:true,entities:[device]});
    return json({ok:true,logged_in:true,plugins:flags(),themes:[],items:[],settings:{}});
  });
  const a = admin.page;
  await a.evaluate(() => location.hash = 'cfg-ha');
  const sw = a.locator('#haEnable:enabled');
  await sw.waitFor();
  const theme = {active:'classic',dock_hidden:[]};
  const calls = [];
  let slow = false, offline = false;
  const {page:p,errors} = await openPage(browser,'home',1280,async (url,req) => {
    if (url === '/api/home/state') {
      const visible = saved.enabled && saved.entities.length && saved.token_set && saved.url;
      return json({ok:true, plugins:flags(), ha_rev:visible ? '12' : '', home_theme:theme,
        alarms:[], messages:{recent:[]}, music:{playing:false}});
    }
    if (url.startsWith('/api/home/ha/')) {
      calls.push(new URL(req.url()).search);
      if (slow) await new Promise(resolve => setTimeout(resolve,600));
      return json({ok:true,enabled:true,configured:true,connected:!offline,stale:offline,entities:[device]});
    }
  });
  const panel = p.locator('#haPage');
  const dock = p.locator('#dock [data-app="home_assistant"]');
  const sp = p.locator('#tsSpectrum .desktools [data-act="ha"]');
  const applications = p.locator('#tsSpectrum .sp-grid [data-act="app"]').filter({hasText:'智能家居'});
  async function check(show) {
    await p.evaluate(() => poll());
    await p.waitForFunction(expected => window.__tsHaPanel?.available() === expected, show);
    assert.equal(await dock.count(), Number(show));
    if (!show) assert(!await panel.isVisible());
    if (theme.active === 'spectrum') {
      const showGrid = await p.locator('#tsSpectrum .waveview[data-mode=apps]').count();
      assert.equal(await (showGrid ? applications : sp).isVisible(), show);
      assert.equal(await sp.evaluate(button => button.hidden), !show);
    }
  }
  async function toggle(on) {
    await sw.click();
    await sw.waitFor();
    assert.equal(await sw.getAttribute('aria-checked'),String(on));
    assert.equal(saved.enabled,on);
    await check(on);
  }
  await check(false);
  for (const name of ['classic','vista','buddy','gallery','spectrum']) {
    theme.active = name;
    for (const width of [1280,800]) {
      await p.setViewportSize({width,height:width === 800 ? 1280 : 800});
      await p.evaluate(() => poll());
      await p.waitForFunction(t => document.documentElement.dataset.homeTheme === t, name);
      await toggle(true);
      const slots = await p.locator('#dock [data-app]').evaluateAll(items => items.map(el => el.dataset.app));
      assert.equal(new Set(slots).size, slots.length);
      assert(slots.includes('settings') && slots.includes('home_assistant'));
      if (name === 'spectrum') {
        await p.locator('#tsSpectrum [data-act="apps"]').first().click();
        await applications.waitFor();
      }
      theme.dock_hidden = ['home_assistant'];
      await p.evaluate(() => poll());
      await p.waitForFunction(() => !document.querySelector('#dock [data-app="home_assistant"]'));
      if (name === 'spectrum') {
        assert(await sp.evaluate(button => button.hidden));
        assert.equal(await applications.count(),0);
      }
      theme.dock_hidden = [];
      await check(true);
      if (name === 'spectrum') await applications.click();
      else await p.evaluate(() => window.__tsHaPanel.open());
      await panel.waitFor();
      await p.locator('.ha-unit').first().waitFor();
      await toggle(false);
      if (name === 'spectrum') {
        assert.equal(await applications.count(),0);
        await p.locator('#tsSpectrum .l-logo[data-act=home]').click();
      }
    }
  }
  theme.active = 'classic';
  await toggle(true);
  await p.waitForFunction(() => document.documentElement.dataset.homeTheme === 'classic');
  slow = true;
  const request = p.waitForRequest(r => r.url().includes('/api/home/ha/status'));
  await dock.click();
  await request;
  await a.locator('[data-ha-tab="layout"]').click();
  await a.locator('[data-ha-del]').click();
  await check(true); // still a draft
  await a.locator('#btnHaSave').click();
  await sw.waitFor();
  await check(false);
  await p.waitForTimeout(650);
  assert(!await panel.isVisible());
  assert.equal(await dock.count(),0);
  slow = false;
  await a.locator('[data-ha-tab="pick"]').click();
  await a.locator('#btnHaDiscover').click();
  await a.locator('[data-ha-pick]').first().check();
  await a.locator('#hpSave').click();
  await sw.waitFor();
  await check(true);
  await p.evaluate(() => setVisible(false));
  await dock.waitFor({state:'detached'});
  await sw.click();
  await sw.waitFor();
  assert.equal(saved.enabled,false);
  await p.evaluate(() => setVisible(true));
  await check(false);
  await toggle(true);
  offline = true;
  await dock.click();
  await p.locator('.ha-unit').first().waitFor();
  assert.equal(await p.locator('#haConnection').innerText(),'离线缓存');
  assert(await p.locator('#haGrid [data-command=main]').first().isDisabled());
  await toggle(false);
  assert(!calls.some(q => q.includes('summary')));
  assert.deepEqual([...admin.errors,...errors],[]);
  await a.close();
  await p.close();
};

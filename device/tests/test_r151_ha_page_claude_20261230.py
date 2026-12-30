"""r151 (Claude, 2026-12-30): the redesigned smart home page.

Quick taps become one command, digits are never cut, the new files load in the right order,
and the live feed comes back together with Home Assistant. Everything here is local.
"""
from __future__ import annotations

import asyncio
import re
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

try:
    from .ha_live_fixture import Fixture
except ImportError:
    from ha_live_fixture import Fixture
import thinksmart_ha_sync as live

DEVICE = Path(__file__).resolve().parents[1]
WEB = DEVICE / 'home' / 'web'
NODE = shutil.which('node')

HARNESS = r'''
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
globalThis.window=globalThis;
vm.runInThisContext(fs.readFileSync(process.argv[1],'utf8'));
const M=window.tsHaModel, rest=ms=>new Promise(r=>setTimeout(r,ms));
const thing=(id,state,attributes={})=>({entity_id:id,domain:id.split('.')[0],name:'测试',state,state_text:state,
  is_on:!['off','unavailable'].includes(state),attributes,controllable:true,unavailable:false,panel_controls:[]});
const ac=t=>thing('climate.a','cool',{temperature:t,min_temp:16,max_temp:30,target_temp_step:.5});
const desk=(answer,extra={})=>{
  const sent=[], w=M.wishes({delay:25,redraw(){},...extra,send:async(id,data,leaving)=>{sent.push([id,data,leaving]);return answer(sent.length);}});
  return {w,sent};
};
const temperature=(w,e)=>w.show(e).attributes.temperature;
(async()=>{
'''


@unittest.skipUnless(NODE, 'node is not installed here')
class QuickTaps(unittest.TestCase):
    def js(self, body):
        done = subprocess.run([NODE, '-e', HARNESS + body + '\n})().catch(e=>{console.error(e);process.exit(1);});',
                               str(WEB / 'ha_model.js')], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])

    def test_three_taps_are_one_command_shown_at_once(self):
        self.js(r'''
          const {w,sent}=desk(async()=>{await rest(20);return true;}), e=ac(26);
          for (const v of [26.5,27,27.5]) w.ask(e,'temperature',v);
          assert.equal(temperature(w,e),27.5);          // before anything was sent
          assert(w.pending('climate.a'));
          await rest(90);
          assert.deepEqual(sent,[['climate.a',{action:'set_temperature',temperature:27.5},false]]);
          w.settle([ac(26)]);                           // an old report must not turn the figure back
          assert.equal(temperature(w,ac(26)),27.5);
          w.settle([ac(27.5)]);
          assert.equal(w.show(e),e);
        ''')

    def test_a_tap_while_the_first_command_runs_is_not_lost(self):
        self.js(r'''
          const {w,sent}=desk(async()=>{await rest(60);return true;}), e=ac(26);
          w.ask(e,'temperature',26.5,0); await rest(15);
          w.ask(e,'temperature',27,0);   await rest(5);
          w.ask(e,'temperature',27.5,0);
          await rest(170);
          assert.deepEqual(sent.map(x=>x[1].temperature),[26.5,27.5]);
          // The device is busy with something else: the value waits and goes out afterwards.
          const busy=desk(async n=>n>1||null);
          busy.w.ask(e,'temperature',28,0); await rest(300);
          assert.deepEqual(busy.sent.map(x=>x[1].temperature),[28,28]);
          assert.equal(temperature(busy.w,e),28);
        ''')

    def test_a_refused_value_goes_back_and_leaving_sends_the_last_one(self):
        self.js(r'''
          const {w}=desk(async()=>false), e=ac(26);
          w.ask(e,'temperature',27,0); await rest(20);
          assert.equal(w.show(e),e);
          const last=desk(async()=>true,{delay:5000});
          last.w.ask(e,'temperature',27); last.w.flush();
          assert.deepEqual(last.sent,[['climate.a',{action:'set_temperature',temperature:27},true]]);
          last.w.clear();
        ''')

    def test_what_the_device_decides_itself_wins(self):
        self.js(r'''
          const {w}=desk(async()=>true), e=ac(26);
          w.ask(e,'temperature',29,0); await rest(20);
          w.settle([ac(28)]);                           // its own limit
          assert.equal(w.show(e),e);
          const at=(p,s)=>thing('cover.c',s,{current_position:p});
          w.ask(at(10,'open'),'cover_position',80,0); await rest(20);
          w.settle([at(40,'opening')]);                 // still travelling
          assert.equal(w.show(at(40,'opening')).wants.cover_position,80);
          w.settle([at(80,'open')]);
          assert.equal(w.show(at(80,'open')).wants,undefined);
          w.ask(e,'temperature',27,0); await rest(20);
          w.settle([]);                                 // the function is gone
          assert.equal(w.show(e),e);
        ''')

    def test_steps_stop_at_the_limits(self):
        self.js(r'''
          assert.deepEqual(M.nextStep(ac(29.5),'warmer'),{key:'temperature',value:30});
          assert.equal(M.nextStep(ac(30),'warmer'),null);
          assert.equal(M.nextStep({...ac(26),state:'off',is_on:false},'warmer'),null);
          assert.equal(M.nextStep({...ac(26),state:'fan_only'},'cooler'),null);
          const damp=thing('humidifier.h','on',{humidity:50,min_humidity:30,max_humidity:51});
          assert.deepEqual(M.nextStep(damp,'more'),{key:'humidity',value:51});
          assert.equal(M.nextStep({...damp,attributes:{...damp.attributes,humidity:51}},'more'),null);
          assert.equal(M.nextStep(thing('light.l','on'),'more'),null);
        ''')

    def test_a_working_reading_leads_and_a_switched_off_tv_is_no_fault(self):
        self.js(r'''
          const part=(id,label,state,device_class,name,controllable=false)=>({...thing(id,state,{device_class}),name:label,controllable,
            unavailable:state==='unavailable',device:{key:name,name,label,area:'书房'}});
          const battery=part('sensor.b','电池电量','87','battery','标签');
          assert(M.useful(battery)<M.useful(part('sensor.s','状态值','unavailable','enum','标签')));
          // A thermometer without its temperature is offline, whatever its battery says.
          assert(M.useful(part('sensor.t','温度','unavailable','temperature','标签'))<M.useful(battery));
          const one=(...x)=>M.pack([part(...x,true)])[0], off='unavailable';
          for (const c of [one('media_player.a','电视',off,'tv','书房大屏'),one('media_player.b','播放',off,undefined,'书房电视机')])
            assert(c.down&&c.resting&&!M.needsAttention(c));
          for (const c of [one('media_player.c','播放',off,'speaker','书房音箱'),one('light.d','灯',off,undefined,'书房灯')])
            assert(!c.resting&&M.needsAttention(c));
        ''')


class Files(unittest.TestCase):
    SHEETS = ('ha_panel.css', 'ha_faces.css', 'ha_cards.css', 'ha_features.css')
    SCRIPTS = ('ha_recipes.js', 'ha_model.js', 'ha_features.js', 'ha_faces.js', 'ha_cards.js', 'ha_panel.js')

    def text(self, name):
        return (WEB / name).read_text(encoding='utf-8')

    def test_house_rules_of_every_sheet(self):
        for name in self.SHEETS:
            css = self.text(name)
            with self.subTest(sheet=name):
                self.assertIsNone(re.search(r'\d\.\d+px', css))
                for slow in ('backdrop-filter', 'content-visibility', 'infinite'):    # the screens paint with the CPU
                    self.assertFalse(slow in css, slow)
                self.assertLessEqual(set(re.findall(r'font-weight\s*:\s*(\w+)', css)), {'400', '700'})
                sizes = re.findall(r'(?:font-size|--(?:num|met|word|cap|name))\s*:\s*(\d+)px', css)
                self.assertGreaterEqual(min(map(int, sizes)), 15)

    def test_digits_shrink_to_whole_pixels(self):
        css = self.text('ha_faces.css')
        for selector in ('.hc-big>b', '.hc-metric b'):
            rule = re.search(re.escape('#haPage ' + selector) + r' \{ font-size:([^;]+);', css).group(1)
            self.assertRegex(rule, r'^round\(down,min\(.*--len.*\),1px\)$')

    def test_load_order_and_size(self):
        page = self.text('index.html')
        for names, form in ((self.SHEETS, '<link rel="stylesheet" href="/{}">'), (self.SCRIPTS, '<script src="/{}" defer></script>')):
            places = [page.index(form.format(name)) for name in names]
            self.assertEqual(places, sorted(places), names)
        for name in self.SHEETS + self.SCRIPTS:
            self.assertLessEqual(self.text(name).count('\n'), 800, name + ' grew too long')


class FeedRecovery(unittest.IsolatedAsyncioTestCase):
    """Home Assistant restarts: the live feed must not wait out the pause meant for servers without one."""

    async def asyncSetUp(self):
        self.opened, self.up, self.drop = 0, True, asyncio.Event()
        self.revision = 'one'
        states = live.Snapshots()
        self.rest = asyncio.Event()

        async def wait(_cursor):
            await self.rest.wait()

        async def subscribe(_cfg, _resolve, _current, receive):
            self.opened += 1
            if not self.up:
                raise OSError('refused')
            receive(set(), {})
            await self.drop.wait()
            raise ConnectionResetError

        states.wait = wait
        patch = mock.patch.object(live, 'subscribe', subscribe)
        patch.start()
        self.addCleanup(patch.stop)
        self.feed = live.ForegroundFeed(states, lambda: self.revision, lambda: {'entities': []}, None, lambda *_: None)
        self.addAsyncCleanup(self.feed.close)
        self.addCleanup(self.rest.set)

    async def settle(self):
        for _ in range(100):
            await asyncio.sleep(.002)
            if self.feed._task is None or self.feed._task.done() or self.feed._online:
                return
        self.fail('the feed did not settle')

    def view(self):
        task = asyncio.create_task(self.feed.watch(SimpleNamespace(query={'watch': '1'})))
        self.addAsyncCleanup(asyncio.gather, task, return_exceptions=True)
        return task

    async def outage(self):
        """The socket ends, and the attempt four seconds later is refused as well."""
        self.up = False
        self.drop.set()
        await self.settle()
        self.feed._until = 0
        self.feed._connect()
        await self.settle()
        self.assertGreater(self.feed._until - time.monotonic(), 50)
        self.up = True
        self.drop.clear()

    async def test_first_answer_reopens_the_feed_for_a_waiting_screen(self):
        self.view()
        await self.settle()
        self.assertTrue(self.feed._online)
        await self.outage()
        self.assertEqual(self.opened, 2)
        self.feed.answered()
        await self.settle()
        self.assertEqual(self.opened, 3)
        self.assertTrue(self.feed._online)
        self.feed.answered()                       # nothing to do while it runs
        self.assertEqual(self.opened, 3)

    async def test_no_screen_no_connection(self):
        self.view()
        await self.settle()
        await self.outage()
        self.feed._viewers = 0
        self.feed.answered()
        await asyncio.sleep(.01)
        self.assertEqual(self.opened, 2)
        self.assertLessEqual(self.feed._until, time.monotonic())    # the next screen opens it at once

    async def test_a_server_without_a_feed_keeps_the_long_pause(self):
        self.up = False
        self.view()
        await self.settle()
        until = self.feed._until
        self.assertGreater(until - time.monotonic(), 50)
        self.feed.answered()
        self.assertEqual((self.feed._until, self.opened), (until, 1))

    async def test_only_an_answer_of_home_assistant_counts(self):
        f = Fixture()
        self.addAsyncCleanup(f.close)
        await f.start()
        with mock.patch.object(live.ForegroundFeed, 'answered') as answered:
            for online in (True, False):
                f.online = online
                async with f.http.get(f.home + '/api/home/ha/status?force=1') as reply:
                    self.assertEqual((await reply.json())['connected'], online)
        self.assertEqual(answered.call_count, 1)


if __name__ == '__main__':
    unittest.main()

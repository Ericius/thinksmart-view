"""r151 (Claude, 2026-12-30): the smart home pages of the web admin.

A running command does not lock the page, read-only devices stay read-only, there is one place to save,
and every script is part of the bundle. The page itself is exercised by tools/check_ha_{console,picker,sync}.cjs.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import unittest
from pathlib import Path

DEVICE = Path(__file__).resolve().parents[1]
REPO = DEVICE.parent
ADMIN = DEVICE / 'admin' / 'web'
NODE = shutil.which('node')

HARNESS = r'''
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict');
globalThis.window=globalThis;
for (const f of process.argv.slice(1)) vm.runInThisContext(fs.readFileSync(f,'utf8'));
const M=window.tsHaModel, H=window.tsHaControls, esc=s=>String(s??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const thing=(id,state,attributes={},extra={})=>({entity_id:id,domain:id.split('.')[0],name:'测试',state,state_text:state,
  is_on:!['off','unavailable'].includes(state),attributes,controllable:true,unavailable:false,panel_controls:[],...extra});
const page=(rows,busy='')=>({enabled:true,liveConnected:true,busy,dirty:false,rawDirty:false,clearToken:false,
  savedEntities:new Set(rows.map(e=>e.entity_id)),liveIds:new Set(rows.map(e=>e.entity_id))});
const card=(...members)=>({key:'d:x',name:'测试',primary:members[0],members,groupKind:members[0].domain,domain:members[0].domain});
'''


def read(name):
    return (ADMIN / name).read_text(encoding='utf-8')


@unittest.skipUnless(NODE, 'node is not installed here')
class Controls(unittest.TestCase):
    def js(self, body):
        done = subprocess.run([NODE, '-e', HARNESS + body, str(DEVICE / 'home/web/ha_model.js'), str(ADMIN / 'ha_controls.js')],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr[-1500:])

    def test_only_a_running_command_leaves_the_controls_usable(self):
        self.js(r'''
          const e=thing('light.a','on');
          for (const busy of ['','control']) assert(H.available(page([e],busy),e),busy);
          for (const busy of ['save','read','switch','discover']) assert(!H.available(page([e],busy),e),busy);
          for (const change of [{enabled:false},{liveConnected:false},{dirty:true},{rawDirty:true},{clearToken:true},{liveIds:new Set()}])
            assert(!H.available({...page([e]),...change},e),JSON.stringify(Object.keys(change)));
          for (const change of [{unavailable:true},{missing:true},{controllable:false}]) assert(!H.available(page([e]),{...e,...change}));
        ''')

    def test_locks_cameras_and_valves_have_no_controls(self):
        self.js(r'''
          const ui=H.create(esc);
          for (const id of ['lock.a','camera.a','valve.a','alarm_control_panel.a']) {
            const e=thing(id,'on'), c=card(e), s=page([e]);
            assert(!H.operable(c),id);
            assert(!H.available(s,e),id);
            const {face,drawer}=ui.contents(c,s,true);
            assert(!/data-hc-(act|range)/.test(face+drawer+ui.power(e,c.name,s)),id);
          }
          // Its own switch still makes a lock a device that can be operated.
          assert(H.operable(card(thing('lock.a','locked'),thing('switch.light','off'))));
        ''')

    def test_a_lamp_that_is_off_can_be_dimmed_on(self):
        self.js(r'''
          const e=thing('light.a','off',{supported_color_modes:['brightness']}), {face}=H.create(esc).contents(card(e),page([e]),false);
          assert.match(face,/data-hc-range="set_brightness"/);
          assert.match(face,/<output[^>]*>关<\/output>/);
        ''')

    def test_what_a_command_will_show(self):
        self.js(r'''
          const lamp=thing('light.a','off'), garage=thing('cover.a','open',{device_class:'garage'}), ac=thing('climate.a','cool');
          assert.deepEqual(H.wanted(lamp,{entity_id:'light.a',action:'turn_on'}),['on',true]);
          assert.equal(H.wanted(garage,{entity_id:'cover.a',action:'cover_position',option:20}),null);     // asks first
          assert.deepEqual(H.wanted(ac,{entity_id:'climate.a',action:'set_temperature',temperature:25}),['temperature',25]);
        ''')

    def test_a_waiting_button_does_not_answer(self):
        self.js(r'''
          const e=thing('cover.a','closed',{supported_features:11}), ui=H.create(esc), c=card(e), s=page([e]);
          assert(!/data-wait/.test(ui.contents(c,s,false).face));
          ui.sent.add(H.tagOf('cover.a','turn_on'));
          assert.equal((ui.contents(c,s,false).face.match(/data-wait aria-disabled="true"/g)||[]).length,1);
        ''')


class Page(unittest.TestCase):
    def test_every_script_is_in_the_bundle(self):
        here = {p.name for p in ADMIN.glob('ha_*.js')}
        server = (DEVICE / 'system/bin/thinksmart_ha_web.py').read_text(encoding='utf-8')
        served = re.findall(r"cand\.with_name\('(ha_\w+\.js)'\)", server)
        self.assertEqual(set(served) | {'ha_admin.js'}, here)
        self.assertEqual(len(served), len(set(served)))
        checks = (REPO / 'tools/check_home_themes.cjs').read_text(encoding='utf-8')
        listed = re.search(r"const pieces = \[([^\]]+)\]", checks)
        self.assertEqual(re.findall(r"'(ha_\w+\.js)'", listed[1]), served + ['ha_admin.js'])

    def test_one_place_to_save(self):
        text = ''.join(read(p.name) for p in ADMIN.glob('ha_*.js'))
        self.assertEqual(text.count('id="btnHaSave"'), 1)
        for gone in ('hpSave', 'btnHaConnSave', 'btnHaStickySave', 'data-move='):
            self.assertFalse(gone in text, gone)

    def test_only_reading_and_saving_lock_the_form(self):
        admin = read('ha_admin.js')
        self.assertIn("state.busy !== 'control'", admin)
        self.assertIn("if (!quiet) state.busy = 'discover';", admin)      # reading the list by itself locks nothing
        self.assertIn('discoverDevices({ quiet: true });', admin)

    def test_the_grip_keeps_the_page_still_under_a_finger(self):
        shell = (ADMIN / 'index.html').read_text(encoding='utf-8')
        self.assertRegex(shell, r'\.ts-dock-grip\s*\{[^}]*touch-action:\s*none')
        sort = read('ha_sort.js')
        for event in ('pointercancel', 'blur', 'keydown'):
            self.assertIn("'" + event + "'", sort)

    def test_the_files_stay_small(self):
        for name, most in (('ha_admin.js', 1013), ('ha_console.js', 600), ('ha_controls.js', 400), ('ha_live.js', 300),
                           ('ha_layout.js', 200), ('ha_sort.js', 120), ('ha_picker.js', 430)):
            self.assertLessEqual(read(name).count('\n'), most, name)


if __name__ == '__main__':
    unittest.main()

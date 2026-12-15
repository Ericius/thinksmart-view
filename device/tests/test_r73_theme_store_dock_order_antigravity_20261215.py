"""Unit tests for Theme Store catalog, per-theme dock ordering, admin API, and home live sync."""
from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

try:
    import aiohttp  # type: ignore
except ImportError:
    aiohttp = None

TESTS_DIR = Path(__file__).resolve().parent
DEV_DIR = TESTS_DIR.parent
IS_REPO = (DEV_DIR / 'system' / 'bin' / 'thinksmart_themes.py').is_file()
SYS_BIN = (DEV_DIR / 'system' / 'bin') if IS_REPO else Path('/usr/local/bin')
ADMIN_PY = (DEV_DIR / 'admin' / 'thinksmart-admin.py') if IS_REPO else Path('/usr/local/bin/thinksmart-admin.py')
ADMIN_HTML = (DEV_DIR / 'admin' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-admin/index.html')
HOME_PY = (DEV_DIR / 'home' / 'thinksmart-home.py') if IS_REPO else Path('/usr/local/bin/thinksmart-home.py')
HOME_HTML = (DEV_DIR / 'home' / 'web' / 'index.html') if IS_REPO else Path('/usr/local/share/thinksmart-home/index.html')
HOME_APPS = (DEV_DIR / 'home' / 'web' / 'apps.json') if IS_REPO else Path('/usr/local/share/thinksmart-home/apps.json')
STUDY_CSS = (DEV_DIR / 'home' / 'web' / 'study_tools.css') if IS_REPO else Path('/usr/local/share/thinksmart-home/study_tools.css')
if str(SYS_BIN) not in sys.path:
    sys.path.insert(0, str(SYS_BIN))


def _load_mod(name: str, path: Path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    assert spec is not None
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class ThemeStoreCoreTests(unittest.TestCase):
    def setUp(self):
        self.themes = _load_mod('thinksmart_themes_r73', SYS_BIN / 'thinksmart_themes.py')

    def test_01_catalog_normalization_and_fallback_never_drops_buttons(self):
        defaults = self.themes.default_dock_order('classic')
        self.assertEqual(defaults[0], 'xiaozhi')
        self.assertIn('muse', defaults)
        self.assertIn('settings', defaults)

        # Partial order + duplicates + unknown IDs -> keeps valid order, drops junk, appends missing slots
        norm = self.themes.normalize_dock_order('classic', ['music', 'xiaozhi', 'music', 'unknown_btn', 123])
        self.assertEqual(norm[:2], ['music', 'xiaozhi'])
        self.assertEqual(len(norm), len(defaults))
        self.assertEqual(set(norm), set(defaults))

        # Corrupt raw config falls back safely to classic default
        payload = self.themes.active_home_theme_payload({'active_theme': 'nonexistent', 'themes': 'bad'})
        self.assertEqual(payload['active'], 'classic')
        self.assertEqual(payload['dock_order'], defaults)

    def test_02_apply_update_preserves_cities_and_validates_inputs(self):
        orig = {'city': '呼和浩特', 'extra_cities': ['北京', '三亚'], 'city_ids': {'北京': '101010100'}}
        new_ord = ['settings', 'xiaozhi', 'music', 'photos', 'muse', 'focus', 'tools', 'messages', 'server', 'tutor']
        updated, err, msg = self.themes.apply_theme_update(orig, {'theme_id': 'classic', 'dock_order': new_ord})
        self.assertIsNone(err)
        self.assertIn('经典桌面', msg)
        self.assertEqual(updated['city'], '呼和浩特')
        self.assertEqual(updated['extra_cities'], ['北京', '三亚'])
        self.assertEqual(updated['city_ids'], {'北京': '101010100'})
        self.assertEqual(updated['active_theme'], 'classic')
        self.assertEqual(updated['themes']['classic']['dock_order'], new_ord)

        # Reset restores default order while keeping cities intact
        reset_cfg, err_r, _ = self.themes.apply_theme_update(updated, {'theme_id': 'classic', 'reset_dock_order': True})
        self.assertIsNone(err_r)
        self.assertEqual(reset_cfg['themes']['classic']['dock_order'], self.themes.default_dock_order('classic'))
        self.assertEqual(reset_cfg['city'], '呼和浩特')

        # Reject unknown theme, unknown button ID, unknown field, conflicting reset+order
        for bad_patch in (
            {},
            {'active_theme': 'ghost'},
            {'theme_id': 'classic', 'dock_order': ['xiaozhi', 'hacked_id']},
            {'theme_id': 'classic', 'dock_order': ['xiaozhi'], 'reset_dock_order': True},
            {'evil_key': 1},
        ):
            res, e, _ = self.themes.apply_theme_update(orig, bad_patch)
            self.assertIsNone(res)
            self.assertIsNotNone(e, f'Should reject {bad_patch!r}')

    def test_03_plugin_visibility_flags_in_admin_response(self):
        resp = self.themes.build_admin_themes_response(
            {},
            plugin_flags={'muse': False, 'tutor': False, 'monitor': True, 'focus': False, 'sleep': True},
        )
        self.assertTrue(resp['ok'])
        classic = resp['themes'][0]
        by_id = {s['id']: s for s in classic['dock_slots']}
        self.assertTrue(by_id['xiaozhi']['visible'])
        self.assertFalse(by_id['muse']['visible'])
        self.assertFalse(by_id['tutor']['visible'])
        self.assertTrue(by_id['server']['visible'])
        self.assertTrue(by_id['focus']['visible'])  # sleep=True keeps focus/sleep tile visible

    def test_04_ui_static_markers_in_admin_and_home(self):
        import re
        adm_html = ADMIN_HTML.read_text(encoding='utf-8')
        for marker in (
            "id: 'themes'",
            'data-view="themes"',
            'id="themeStoreListView"',
            'id="themeDetailView"',
            'id="themeCardGrid"',
            'id="themeDockList"',
            'id="themeDockPreview"',
            'id="btnThemeDockSave"',
            'id="btnThemeDockReset"',
            "api('api/themes'",
            'photos: \'frame\'',
            '_TS_PREVIEW_RENDERERS',
            '_themeHasUnsaved',
            '${sideHtml}${calHtml}',
        ):
            self.assertIn(marker, adm_html, f'Missing admin theme marker: {marker}')

        # Every classic dock slot must have an explicit icon entry in _TS_DOCK_ICONS and match apps.json
        m_ic = re.search(r'const _TS_DOCK_ICONS = \{(.*?)\};', adm_html, re.S)
        self.assertIsNotNone(m_ic, 'Missing _TS_DOCK_ICONS map')
        ic_keys = set(re.findall(r'([a-z_]+)\s*:', m_ic.group(1)))
        defaults = self.themes.default_dock_order('classic')
        self.assertTrue(set(defaults).issubset(ic_keys), f'Missing icon keys: {set(defaults) - ic_keys}')

        apps = json.loads(HOME_APPS.read_text(encoding='utf-8'))
        app_ids = [a['id'] for a in apps['apps'] if a.get('group') == 'app' and not a.get('hidden')]
        self.assertEqual(defaults, app_ids)

        adm_css = '\n'.join(re.findall(r'<style[^>]*>(.*?)</style>', adm_html, re.S))
        self.assertEqual(re.findall(r'\d+\.\d+px', adm_css), [])

        home_html = HOME_HTML.read_text(encoding='utf-8')
        for marker in ('homeThemeState', 'applyHomeTheme', 'st.home_theme', 'dock_order', 'html[data-theme="light"] .app[data-app="photos"]'):
            self.assertIn(marker, home_html, f'Missing home theme marker: {marker}')

        # Portrait dock-8 must never hide the music button
        study_css = STUDY_CSS.read_text(encoding='utf-8')
        self.assertNotIn('.dock-8 .app[data-app="music"] { display: none', study_css)

    def test_05_apply_update_preserves_unknown_theme_keys(self):
        orig = {
            'active_theme': 'classic',
            'themes': {
                'classic': {'dock_order': self.themes.default_dock_order('classic'), 'accent': '#ff9900'},
                'future_clock': {'density': 'compact'},
            },
        }
        updated, err, _ = self.themes.apply_theme_update(orig, {'theme_id': 'classic', 'reset_dock_order': True})
        self.assertIsNone(err)
        self.assertEqual(updated['themes']['classic'].get('accent'), '#ff9900')
        self.assertEqual(updated['themes']['future_clock'], {'density': 'compact'})


@unittest.skipIf(aiohttp is None, 'aiohttp not installed')
class ThemeStoreAdminApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_get_and_post_themes_end_to_end(self):
        from aiohttp.test_utils import TestClient, TestServer

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            home_dir = root / 'home'
            home_dir.mkdir()
            cfg_p = home_dir / 'config.json'
            cfg_p.write_text(json.dumps({'city': '北京', 'extra_cities': ['上海']}, ensure_ascii=False), encoding='utf-8')
            env_ov = {
                'ADMIN_STATE': str(root / 'admin'),
                'ADMIN_HOME_STATE': str(home_dir),
                'ADMIN_MIHOMO_CFG': str(root / 'missing.yaml'),
            }
            with mock.patch.dict(os.environ, env_ov, clear=False):
                adm_mod = _load_mod('thinksmart_admin_r73', ADMIN_PY)
                app = adm_mod.make_app(adm_mod.Admin())
                hdr = {'X-TS-Peer': '127.0.0.1', 'X-TS-Admin': '1'}
                async with TestClient(TestServer(app)) as cl:
                    r1 = await cl.get('/admin/api/themes', headers=hdr)
                    self.assertEqual(r1.status, 200)
                    j1 = await r1.json()
                    self.assertEqual(j1['active_theme'], 'classic')
                    self.assertTrue(j1['themes'][0]['is_default_order'])

                    custom_ord = ['music', 'photos', 'xiaozhi', 'muse', 'focus', 'tools', 'messages', 'server', 'tutor', 'settings']
                    r2 = await cl.post('/admin/api/themes', json={'theme_id': 'classic', 'dock_order': custom_ord}, headers=hdr)
                    self.assertEqual(r2.status, 200)
                    j2 = await r2.json()
                    self.assertEqual(j2['themes'][0]['dock_order'], custom_ord)
                    self.assertFalse(j2['themes'][0]['is_default_order'])

                    # Verify disk persisted cleanly AND preserved city/extra_cities
                    saved = json.loads(cfg_p.read_text(encoding='utf-8'))
                    self.assertEqual(saved['city'], '北京')
                    self.assertEqual(saved['extra_cities'], ['上海'])
                    self.assertEqual(saved['themes']['classic']['dock_order'], custom_ord)

                    # Invalid button ID -> 400
                    r3 = await cl.post('/admin/api/themes', json={'theme_id': 'classic', 'dock_order': ['bad_id']}, headers=hdr)
                    self.assertEqual(r3.status, 400)

                    # Reset back to default
                    r4 = await cl.post('/admin/api/themes', json={'theme_id': 'classic', 'reset_dock_order': True}, headers=hdr)
                    self.assertEqual(r4.status, 200)
                    j4 = await r4.json()
                    self.assertTrue(j4['themes'][0]['is_default_order'])


if __name__ == '__main__':
    unittest.main()

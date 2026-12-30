"""Membership, race and consent checks for the shared Smart Home card studio."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiohttp import web

BIN = Path(__file__).resolve().parents[1] / 'system' / 'bin'
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))
import thinksmart_ha as ha


class TestScreenLayout(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / ha.HA_CONFIG_FILENAME
        self.ids = ['switch.r' + str(i) for i in range(8)] + ['scene.meal']
        self.cfg = ha.save_config(self.root, {'url': 'http://test.local:8123', 'token': 'fixture',
                                            'entities': self.ids, 'aliases': {self.ids[1]: '书房灯'}})
        self.routes = {}
        self.enabled = True
        app = mock.Mock(on_cleanup=[])
        app.router.add_post.side_effect = lambda p, cb: self.routes.__setitem__('POST ' + p, cb)
        app.router.add_get.side_effect = lambda p, cb: self.routes.__setitem__('GET ' + p, cb)

        async def body(req, _size):
            return req.payload

        async def run(func):
            return func()

        self.client = ha.register_home_routes(
            app, state_dir=self.root, plg_on=lambda _: self.enabled, body_of=body,
            io_runner=run, internal_check=lambda _: None, static_file=lambda *a: None)
        self.addCleanup(self.client.close)
        self.rev = ha.panel_revision(self.root)

    def req(self, path, data=None, method='POST', **kwargs):
        standard = dict(headers={'Origin': 'http://127.0.0.1:8095', 'X-TS-HA-View': '1'},
                        remote='127.0.0.1', host='127.0.0.1:8095', query={})
        req = SimpleNamespace(**{**standard, **kwargs}, payload=data, method=method)
        return asyncio.run(self.routes[method + ' /api/home/ha/' + path](req))

    def test_legacy_is_unchanged_until_explicit_save(self):
        before = self.path.read_bytes()
        j = json.loads(self.req('settings', method='GET').text)
        self.assertIsNone(j['favorites'])
        self.assertNotIn('token', j)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(j['revision'], self.rev)
        pins = [self.ids[4], self.ids[1]]
        with mock.patch.object(self.client, '_http_json') as http:
            r = self.req('favorites', {'favorites': pins, 'revision': self.rev})
            self.assertEqual(r.status, 200)
            self.assertNotIn('fixture', r.text)
            self.assertEqual(ha.load_config(self.root), {**self.cfg, 'favorites': pins})
            rev = json.loads(r.text)['revision']
            self.assertNotEqual(rev, self.rev)
            status = {'configured': True, 'connected': True, 'entities': []}
            with mock.patch.object(self.client, 'get_status', return_value=status):
                self.assertEqual(json.loads(self.req('status', method='GET').text)['favorites'], pins)
            current = json.loads(self.req('settings', method='GET').text)
            self.assertEqual(current['favorites'], pins)
            saved = self.req('settings', {'favorites': [], 'revision': rev})
            self.assertEqual(json.loads(saved.text)['favorites'], [])
            http.assert_not_called()
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_screen_cannot_change_connection_or_accept_forwarded_writes(self):
        original = self.path.read_bytes()
        payload = {'favorites': self.ids[:2], 'revision': self.rev}
        for extra in ({'remote': '192.0.2.9'}, {'headers': {}}, {'host': 'ha.invalid:8095'},
                      {'headers': {'Origin': 'http://example.invalid', 'X-TS-HA-View': '1'}}):
            with self.subTest(extra=extra), self.assertRaises(web.HTTPForbidden):
                self.req('favorites', payload, **extra)
        for bad_data in ({**payload, 'url': ''}, {**payload, 'token': ''}, {**payload, 'entities': []},
                         {'favorites': []}, {'revision': self.rev}, []):
            with self.assertRaises(web.HTTPBadRequest):
                self.req('favorites', bad_data)
        self.enabled = False
        with self.assertRaises(web.HTTPForbidden):
            self.req('favorites', payload)
        self.assertEqual(original, self.path.read_bytes())

    def test_out_of_scope_or_duplicate_drafts_are_atomic(self):
        before = self.path.read_bytes()
        for pins in (self.ids[:7], ['scene.meal'], ['switch.unknown'], [self.ids[0]]*2,
                     ['switch.r1', None], 1, 'switch.r2', None, [{}]):
            with self.subTest(pins=pins):
                result = self.req('favorites', {'revision': self.rev, 'favorites': pins})
                self.assertEqual(result.status, 400)
                self.assertEqual(before, self.path.read_bytes())

    def test_prune_and_restore(self):
        cfg = ha.save_config(self.root, {'favorites': self.ids[4:7]})
        self.assertEqual(cfg['favorites'], self.ids[4:7])
        smaller = ha.save_config(self.root, {'entities': self.ids[:5]})
        self.assertEqual(smaller['favorites'], [self.ids[4]])
        backup = ha.sanitize_for_backup(smaller)
        backup['favorites'].extend(['scene.no', self.ids[2], self.ids[4], self.ids[-1]])
        clean = ha.restore_backup_config(backup, None, preserve_secrets=False)
        self.assertEqual(clean['favorites'], [self.ids[4], self.ids[2]])
        self.assertFalse(clean['token'])
        changed = ha.save_config(self.root, {'url': 'http://other.local:8123'})
        self.assertEqual(changed['favorites'], [])
        self.assertFalse(changed['token'])

    def test_conflict_does_not_write_or_control_replaced_server(self):
        ha.save_config(self.root, {'aliases': {self.ids[0]: '新名称'}})
        unchanged = self.path.read_bytes()
        with mock.patch.object(self.client, '_http_json') as request:
            for path, data in [('favorites', {'favorites': []}), ('settings', {'aliases': {}}),
                               ('call', {'entity_id': self.ids[0], 'action': 'turn_on'})]:
                self.assertEqual(self.req(path, {**data, 'revision': self.rev}).status, 409)
            request.assert_not_called()
        self.assertEqual(self.path.read_bytes(), unchanged)

    def test_two_editors_cannot_clobber_each_other(self):
        def save(eid):
            try:
                ha.save_config(self.root, {'favorites': [eid], 'revision': self.rev})
                return True
            except ha.LayoutChanged:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(save, self.ids[:4]))
        self.assertEqual(sum(results), 1)
        self.assertEqual(ha.load_config(self.root)['favorites'], [self.ids[results.index(True)]])

    def test_old_cache_is_display_only(self):
        client = self.client
        client._cached_entities = [{'entity_id': self.ids[0], 'state': 'off'}]
        client._cache_cfg_sig = (self.cfg['url'], self.cfg['token'], tuple(self.ids),
                                 tuple(sorted(self.cfg['aliases'].items())))
        client._last_connected = True
        client._cache_at = time.monotonic()
        self.assertFalse(client.get_cached_status()['stale'])
        client._cache_at -= ha.CACHE_TTL_SEC + 1
        self.assertTrue(client.get_cached_status()['stale'])
        self.assertEqual(len(client.get_cached_status()['entities']), 1)
        client.invalidate()
        self.assertTrue(client.get_cached_status()['stale'])

    def test_local_bundle_complete(self):
        webroot = BIN.parents[1]
        definition = (webroot / 'home' / 'web' / 'index.html').read_text(encoding='utf8')
        self.assertLess(definition.index('/ha_model.js'), definition.index('/ha_cards.js'))
        for name in ('ha_layout.js', 'ha_live.js', 'ha_controls.js'):
            text = (webroot / 'admin' / 'web' / name).read_text(encoding='utf8')
            self.assertNotRegex(text, r'\d+\.\d+px')
            self.assertNotIn('backdrop-filter', text)

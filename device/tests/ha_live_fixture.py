"""Isolated Home Assistant and both application transports. Nothing leaves loopback."""
from __future__ import annotations

import asyncio
import contextlib
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

BIN = Path(__file__).resolve().parents[1] / 'system' / 'bin'
if str(BIN) not in sys.path:
    sys.path.insert(0, str(BIN))
import thinksmart_ha as ha


class Fixture:
    def __init__(self):
        self.stack = contextlib.AsyncExitStack()
        self.enabled = self.online = self.allow_ws = True
        self.streams = set()
        self.subscriptions = []
        self.commands = []
        self.curtain_stopped = asyncio.Event()
        self.reads = []
        self.rows = {}
        self.add('input_boolean.desk', '书桌开关', 'off')
        self.add('light.lamp', '落地灯', 'on', brightness=153, supported_color_modes=['brightness'])
        self.add('sensor.climate', '卧室温度', '19', device_class='temperature', unit_of_measurement='°C')
        self.add('scene.home', '回家', 'unknown', entity_id=['input_boolean.desk', 'light.lamp'])
        self.chosen = list(self.rows)
        self.add('sensor.other', '未选择', 'unused-only-in-test')

    def add(self, eid, name, state, **attrs):
        self.rows[eid] = {'entity_id': eid, 'state': state, 'attributes': {'friendly_name': name, **attrs}}

    async def emit(self, event):
        for ws in list(self.streams):
            await ws.send_json({'id': 1, 'type': 'event', 'event': event})

    async def update(self, eid, state, **attrs):
        row = self.rows[eid]
        row['state'] = state
        row['attributes'].update(attrs)
        await self.emit({'c': {eid: {'+': {'s': state, 'a': attrs}}}})

    async def socket(self, req):
        ws = web.WebSocketResponse()
        await ws.prepare(req)
        try:
            await ws.send_json({'type': 'auth_required'})
            assert await ws.receive_json() == {'type': 'auth', 'access_token': 'offline-fixture'}
            await ws.send_json({'type': 'auth_ok'})
            msg = await ws.receive_json()
            assert msg.get('type') == 'subscribe_entities'
            self.subscriptions.append(msg['entity_ids'])
            await ws.send_json({'id': 1, 'type': 'result', 'success': self.allow_ws})
            if self.allow_ws:
                items = {eid: {'s': v['state'], 'a': v['attributes']}
                         for eid, v in self.rows.items() if eid in msg['entity_ids']}
                await ws.send_json({'type': 'event', 'id': 1, 'event': {'a': items}})
                self.streams.add(ws)
                async for _ in ws:
                    raise AssertionError('unexpected client message')
        finally:
            self.streams.discard(ws)
            await ws.close()
        return ws

    async def rest(self, req):
        assert req.headers.get('Authorization') == 'Bearer offline-fixture'
        if not self.online:
            raise web.HTTPServiceUnavailable()
        if req.method == 'GET':
            self.reads.append(req.path)
            if req.path == '/api/states':
                return web.json_response(list(self.rows.values()))
            eid = req.match_info.get('eid')
            if eid not in self.rows:
                raise web.HTTPNotFound()
            return web.json_response(self.rows[eid])
        data = await req.json()
        eid = data['entity_id']
        assert eid in self.chosen
        self.commands.append((req.path, data))
        if eid == 'cover.drape' and req.path.endswith('/open_cover'):
            self.curtain_stopped.clear()
            await self.update(eid, 'opening', current_position=42)
            late = dict(self.rows[eid], attributes=dict(self.rows[eid]['attributes']))
            await asyncio.wait_for(self.curtain_stopped.wait(), 4)
            await asyncio.sleep(0.15)
            return web.json_response([late])
        elif eid == 'cover.drape' and req.path.endswith('/stop_cover'):
            await self.update(eid, 'open', current_position=55)
            self.curtain_stopped.set()
        elif eid.startswith('scene.'):
            await self.update('input_boolean.desk', 'on')
        else:
            next_state = 'off' if req.path.endswith('/turn_off') else 'on'
            attrs = {}
            if 'brightness_pct' in data:
                attrs['brightness'] = round(data['brightness_pct'] * 2.55)
            if 'temperature' in data:
                next_state = self.rows[eid]['state']
                attrs['temperature'] = data['temperature']
            await self.update(eid, next_state, **attrs)
        return web.json_response([self.rows[eid]])

    async def serve(self, app):
        server = TestServer(app, host='127.0.0.1')
        await server.start_server()
        self.stack.push_async_callback(server.close)
        return str(server.make_url('')).rstrip('/')

    async def start(self):
        ha_app = web.Application()
        ha_app.router.add_get('/api/websocket', self.socket)
        ha_app.router.add_get('/api/states', self.rest)
        ha_app.router.add_get('/api/states/{eid}', self.rest)
        ha_app.router.add_post('/api/services/{domain}/{action}', self.rest)
        mock_host = await self.serve(ha_app)
        port = int(mock_host.rsplit(':', 1)[-1])
        url = f'http://fixture.local:{port}'

        def endpoint(base):
            assert base == url
            return ('fixture.local', port, '127.0.0.1')

        self.stack.enter_context(mock.patch.object(ha, '_check_resolved_host_safe', side_effect=endpoint))
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        ha.save_config(self.root, dict(url=url, token='offline-fixture', entities=self.chosen), panel=True)

        async def body(req, _limit):
            return await req.json()

        def internal(req):
            if req.headers.get('X-TS-Internal') != '1':
                raise web.HTTPForbidden()

        async def asset(_req):
            raise web.HTTPNotFound()

        home = web.Application()
        self.client = ha.register_home_routes(
            home, state_dir=self.root, plg_on=lambda _: self.enabled, body_of=body,
            io_runner=asyncio.to_thread, internal_check=internal, static_file=lambda *_: asset)
        self.client._devices.lookup = lambda *_: {}
        self.home = await self.serve(home)
        self.http = await self.stack.enter_async_context(ClientSession())

        class ApiError(Exception):
            pass

        @web.middleware
        async def errors(request, handler):
            try:
                return await handler(request)
            except ApiError as e:
                return web.json_response({'ok': False, 'error': e.args[0]}, status=e.args[1])

        admin = web.Application(middlewares=[errors])
        ha.register_admin_routes(admin, SimpleNamespace(sess=self.http), home_api=self.home,
                                 no_store={'Cache-Control': 'no-store'}, json_body_fn=body, api_error_cls=ApiError)
        self.admin = await self.serve(admin)

    async def close(self):
        await self.stack.aclose()


async def main():
    """A JSON line per browser-test request, including locally injected device changes."""
    import json
    f = Fixture()
    f.add('climate.dual', '双温区空调', 'heat_cool', target_temp_low=18, target_temp_high=28,
          min_temp=16, max_temp=32, target_temp_step=0.5, hvac_modes=['heat_cool','off'], supported_features=2)
    f.add('climate.desk', '书房温控', 'heat', temperature=24, min_temp=16, max_temp=24.25,
          target_temp_step=0.25, hvac_modes=['heat', 'off'], supported_features=1)
    f.add('cover.drape', '客厅窗帘', 'open', current_position=35, device_class='curtain', supported_features=15)
    f.add('sensor.hall', '客厅温度', '20', device_class='temperature', unit_of_measurement='°C')
    f.chosen = [eid for eid in f.rows if eid != 'sensor.other']
    try:
        await f.start()
        print(json.dumps(dict(home=f.home, admin=f.admin, revision=ha.panel_revision(f.root))), flush=True)
        while line := await asyncio.to_thread(sys.stdin.readline):
            message = json.loads(line)
            if 'update' in message:
                await f.update(*message['update'], **message.get('attrs', {}))
            if 'burst' in message:
                for v in message['burst']:
                    await f.update('light.lamp', 'on', brightness=v)
            if 'online' in message:
                f.online = bool(message['online'])
                await f.emit({'c': {'sensor.climate': {}}})
            if 'enabled' in message:
                f.enabled = bool(message['enabled'])
                f.client.snapshots.changed()
            if message.get('disconnect'):
                for ws in list(f.streams):
                    await ws.close()
            print(json.dumps(dict(subscriptions=f.subscriptions, streams=len(f.streams),
                                  commands=f.commands, reads=f.reads)), flush=True)
    finally:
        await f.close()


if __name__ == '__main__':
    asyncio.run(main())

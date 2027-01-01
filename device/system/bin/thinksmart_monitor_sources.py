"""Settings and lifecycle for optional server-monitor providers."""
import asyncio
import time


MODES = ('nezha', 'kuma', 'both', 'cf', 'cf_kuma')
CF_MODES = ('cf', 'cf_kuma')


class MonitorSources:
    _cf = None

    def _sync_cf(self):
        if not self._in_service:
            return
        enabled = self._override_cfg.get('monitor_source') in CF_MODES
        raw = self._override_cfg.get('cf_monitor')
        if self._cf:
            old = self._cf
            if enabled and old.raw == raw and (not old.cfg or not old.task.done()):
                return
            old.ready.set()
            if old.task:
                old.task.cancel()
            self._cf = None
        if enabled:
            from thinksmart_cfsm import Feed
            self._cf = Feed(raw)
            if self._cf.cfg:
                self._cf.task = asyncio.create_task(self._cf.run(self._runtime_override))

    def _source(self):
        source = getattr(self, '_override_cfg', {}).get('monitor_source')
        # Keep the original server/service view contract used by voice and clients.
        if source == 'cf_kuma':
            return 'both'
        return source if source in ('kuma', 'both') else 'nezha'

    def _sync_kuma(self):
        if not getattr(self, '_in_service', False):
            return
        cfg = self._override_cfg.get('kuma') if self._source() != 'nezha' else None
        if self._kuma:
            if self._kuma.cfg == cfg and not self._kuma.task.done():
                return
            self._kuma.task.cancel()
            self._kuma = None
        if isinstance(cfg, dict):
            try:
                from thinksmart_kuma import Feed
                feed = Feed(cfg, self._override_cfg_path.with_name('kuma-history.gz'))
            except (ImportError, TypeError, ValueError, RecursionError):
                # A partial update or unreadable Kuma config must not block Nezha.
                return
            self._kuma_generation += 1
            self._kuma = feed
            self._kuma.task = asyncio.create_task(self._kuma.run(self._runtime_override))

    def _kuma_revision(self):
        feed = self._kuma
        if not feed:
            return ''
        view = feed.view()
        return f"{self._kuma_generation}.{feed.rev}.{int(view['stale'])}.{int(bool(view['notice']))}"


def _monitor_public_settings(cfg):
    out = {}
    if isinstance(cfg, dict) and cfg.get('monitor_source') in MODES:
        out['monitor_source'] = cfg['monitor_source']
    kuma = cfg.get('kuma') if isinstance(cfg, dict) else None
    if isinstance(kuma, dict):
        out.update({
            'monitor_source': cfg.get('monitor_source', 'nezha'),
            'kuma_url': kuma.get('url', ''),
            'kuma_kind': kuma.get('kind', 'public'),
            'kuma_key_saved': bool(kuma.get('key')),
        })
    cf = cfg.get('cf_monitor') if isinstance(cfg, dict) else None
    if isinstance(cf, dict):
        out.update(cf_url=cf.get('url', ''), cf_proxy=cf.get('proxy', ''),
                   cf_key_saved=bool(cf.get('app_password')))
    return out


def _kuma_settings(data, cfg, ApiError):
    from thinksmart_kuma import configure, KumaError
    try:
        return configure({'kind': data.get('kuma_kind'), 'url': data.get('kuma_url'),
                          'key': data.get('kuma_key')}, cfg.get('kuma'))
    except KumaError as exc:
        raise ApiError(str(exc)) from None


def _cf_settings(data, cfg, ApiError):
    from thinksmart_cfsm import from_form, CFError
    try:
        return from_form(data, cfg)
    except CFError as exc:
        raise ApiError(str(exc)) from None


def update(cfg, data, source, ApiError):
    if source is None:
        return
    if source in ('kuma', 'both', 'cf_kuma'):
        cfg['kuma'] = _kuma_settings(data, cfg, ApiError)
    elif data.get('forget_kuma') is True:
        cfg.pop('kuma', None)
    if source in CF_MODES:
        cfg['cf_monitor'] = _cf_settings(data, cfg, ApiError)
    elif data.get('forget_cf') is True:
        cfg.pop('cf_monitor', None)
    cfg['monitor_source'] = source


async def test_source(kind, data, cfg, t0, ApiError, jok):
    if kind == 'cf':
        from thinksmart_cfsm import test_panel, CFError
        try:
            count = await test_panel(_cf_settings(data, cfg, ApiError))
        except CFError as exc:
            raise ApiError(str(exc), 502) from None
        if not count:
            raise ApiError('面板已连接，没有可见服务器，请检查节点的公开设置', 502)
        message = f'已连接 CF 面板，{count} 台可见服务器'
    else:
        from thinksmart_kuma import fetch, KumaError
        try:
            rows = await fetch(_kuma_settings(data, cfg, ApiError))
        except KumaError as exc:
            raise ApiError(str(exc), 502) from None
        up = sum(r['status'] == 1 for r in rows)
        message = f'连接成功，{len(rows)} 个服务中 {up} 个正常'
    ms = round((time.monotonic() - t0) * 1000)
    return jok(ms=ms, message=f'{message} · {ms} ms')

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

    def _state_key(self, snap):
        if 'cf_feed' in snap:
            # Every change of CF's node list or fields increments cf_rev.
            # Avoid sorting hundreds of unchanged quotas and probes per viewer.
            return ('cf', snap['cf_feed'], snap['cf_rev'], snap['cf_live'], snap['connected'],
                    snap['received_at'], snap.get('upstream_error'), snap.get('monitor_source'),
                    snap.get('kuma_rev'), snap.get('kuma_down'))
        tr = snap['traffic']
        links_sig = tuple((l['id'], l['status'], l['detail']) for l in snap['local_links'])
        umap_sig = tuple(sorted((k, v.get('ms'), v.get('status')) for k, v in snap['unicom_map'].items()))
        isp_sig = tuple(sorted(
            (sk, tuple(sorted((ik, iv.get('ms'), iv.get('loss'), iv.get('status'), iv.get('stale')) for ik, iv in sv.items())))
            for sk, sv in snap['isp_map'].items() if isinstance(sv, dict)
        ))
        extra_sig = tuple(sorted(
            (k, v.get('from'), v.get('complete'), v.get('used_bytes'), v.get('limit_bytes'), v.get('calibrated'), v.get('remaining_bytes'))
            for k, v in snap['extra_traffic'].items()
        ))
        carriers_sig = tuple(
            (c.get('name'), c.get('latest_ms'), c.get('loss_pct'), c.get('status'), c.get('stale'), c.get('end_ts'))
            for c in snap['carriers'] if isinstance(c, dict)
        )
        return (snap.get('monitor_source'), snap.get('kuma_rev'), self._seq, len(self.servers), snap['received_at'], snap['connected'],
                snap['age'] is not None, snap.get('nezha_configured'), snap.get('upstream_error'),
                self._traffic_seq, bool(tr and tr.get('available')),
                bool(snap['traffic_cached']), extra_sig, carriers_sig,
                len(self._events), len(snap['offline_since']), links_sig, umap_sig, isp_sig)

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

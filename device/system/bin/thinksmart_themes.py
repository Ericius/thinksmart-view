"""Extensible Home Theme Store catalog & per-theme dock ordering helpers for ThinkSmart View.

Shared single source of truth between thinksmart-home (port 8090/8095) and thinksmart-admin (:8097).
Theme selections and per-theme customizations are persisted inside `/var/lib/thinksmart-home/config.json`
so existing whole-system backup/restore and live mtime-based state sync work automatically with zero
new files or services.

To add a new theme in the future, append its descriptor (with its own `dock_slots` and `capabilities`)
to `HOME_THEMES_CATALOG` and implement its layout on the homepage.
"""
from __future__ import annotations

from typing import Any

DEFAULT_THEME_ID = 'classic'
DEFAULT_OFF_PLUGINS = frozenset({'muse'})

HOME_THEMES_CATALOG: tuple[dict[str, Any], ...] = (
    {
        'id': 'classic',
        'name': '经典桌面',
        'en_name': 'Classic',
        'version': '1.0',
        'badge': '默认主题',
        'summary': '经典时间天气主屏 + 日历音乐双卡片 + 底部功能栏，支持横竖屏自适应与深浅色双模式。',
        'tags': ('横竖屏自适应', '深浅色双模式', '底栏可排序'),
        'preview_style': 'classic',
        'capabilities': {
            'dock_order': True,
        },
        'dock_slots': (
            {'id': 'xiaozhi', 'title': '小智', 'color': '#7c8cff', 'desc': '语音助手对话入口', 'plugin_dep': None},
            {'id': 'muse', 'title': 'Muse', 'color': '#1677ff', 'desc': 'Muse 云电脑与实时语音通话', 'plugin_dep': 'muse'},
            {'id': 'music', 'title': '音乐', 'color': '#3ddc97', 'desc': '本地曲库 / QQ 音乐 / NAS 音乐', 'plugin_dep': None},
            {'id': 'photos', 'title': '相框', 'color': '#f472b6', 'desc': '电子相框画廊与 NAS 照片同步', 'plugin_dep': 'photos'},
            {'id': 'focus', 'title': '专注睡眠', 'color': '#ff8a5c', 'desc': '番茄专注计时与白噪音助眠', 'plugin_dep': ('focus', 'sleep')},
            {'id': 'tools', 'title': '工具箱', 'color': '#22c3d6', 'desc': '计算器 / 词典 / 课程表 / 汇率 / 世界时钟', 'plugin_dep': ('calc', 'dict', 'schedule', 'fx', 'worldclock')},
            {'id': 'messages', 'title': '闹钟留言', 'color': '#f5c04a', 'desc': '闹钟 / 家庭留言 / 吃药提醒', 'plugin_dep': None},
            {'id': 'server', 'title': '服务器', 'color': '#5ab8ff', 'desc': '哪吒探针服务器监控', 'plugin_dep': 'monitor'},
            {'id': 'tutor', 'title': 'AI讲题', 'color': '#a78bfa', 'desc': '拍照识题分步讲解', 'plugin_dep': 'tutor'},
            {'id': 'settings', 'title': '设置', 'color': '#a3aec2', 'desc': '亮度、主题、网络与音量', 'plugin_dep': None},
        ),
    },
)

_THEME_MAP: dict[str, dict[str, Any]] = {t['id']: t for t in HOME_THEMES_CATALOG}


def list_theme_ids() -> tuple[str, ...]:
    return tuple(t['id'] for t in HOME_THEMES_CATALOG)


def get_theme_def(theme_id: object) -> dict[str, Any] | None:
    if not isinstance(theme_id, str):
        return None
    return _THEME_MAP.get(theme_id.strip())


def default_dock_order(theme_id: str = DEFAULT_THEME_ID) -> list[str]:
    tdef = get_theme_def(theme_id) or _THEME_MAP[DEFAULT_THEME_ID]
    return [str(slot['id']) for slot in (tdef.get('dock_slots') or ())]


def normalize_dock_order(theme_id: str, raw_order: object) -> list[str]:
    """Return a clean, deduplicated dock button order strictly matching `theme_id`'s valid slots.

    Any unknown or duplicate IDs are discarded; any valid slots omitted from `raw_order` (e.g. newly
    added features after an OTA update) are appended in the theme's default order so no button can
    ever disappear.
    """
    defaults = default_dock_order(theme_id)
    valid_set = set(defaults)
    out: list[str] = []
    seen: set[str] = set()
    if isinstance(raw_order, list):
        for item in raw_order:
            if not isinstance(item, str):
                continue
            sid = item.strip()
            if sid in valid_set and sid not in seen:
                out.append(sid)
                seen.add(sid)
    for sid in defaults:
        if sid not in seen:
            out.append(sid)
            seen.add(sid)
    return out


def _plugin_on(plugin_flags: dict[str, Any] | None, pid: str) -> bool:
    flags = plugin_flags if isinstance(plugin_flags, dict) else {}
    if pid in flags:
        return flags[pid] is not False
    return pid not in DEFAULT_OFF_PLUGINS


def slot_visible_for_plugins(slot: dict[str, Any], plugin_flags: dict[str, Any] | None) -> bool:
    dep = slot.get('plugin_dep')
    if dep is None:
        return True
    if isinstance(dep, str):
        return _plugin_on(plugin_flags, dep)
    if isinstance(dep, (tuple, list)):
        return any(_plugin_on(plugin_flags, str(p)) for p in dep)
    return True


def extract_theme_store_state(raw_home_cfg: object) -> dict[str, Any]:
    """Extract normalized `{active_theme, themes}` from raw `/var/lib/thinksmart-home/config.json`."""
    raw = raw_home_cfg if isinstance(raw_home_cfg, dict) else {}
    raw_active = raw.get('active_theme')
    active_id = raw_active.strip() if isinstance(raw_active, str) and raw_active.strip() in _THEME_MAP else DEFAULT_THEME_ID
    raw_themes = raw.get('themes') if isinstance(raw.get('themes'), dict) else {}
    # Backward compatibility if legacy top-level dock_order ever existed
    legacy_dock = raw.get('dock_order') if isinstance(raw.get('dock_order'), list) else None

    themes_out: dict[str, dict[str, Any]] = {}
    # Preserve unknown/future theme dicts verbatim so downgrades or Theme #2/#3 configs are never lost
    for raw_tid, raw_val in raw_themes.items():
        if isinstance(raw_tid, str) and raw_tid not in _THEME_MAP and isinstance(raw_val, dict):
            themes_out[raw_tid] = dict(raw_val)
    for tdef in HOME_THEMES_CATALOG:
        tid = tdef['id']
        t_raw = raw_themes.get(tid) if isinstance(raw_themes.get(tid), dict) else {}
        cand_order = t_raw.get('dock_order')
        if cand_order is None and tid == DEFAULT_THEME_ID and legacy_dock is not None:
            cand_order = legacy_dock
        merged_t = dict(t_raw)
        merged_t['dock_order'] = normalize_dock_order(tid, cand_order)
        themes_out[tid] = merged_t
    return {
        'active_theme': active_id,
        'themes': themes_out,
    }


def active_home_theme_payload(raw_home_cfg: object) -> dict[str, Any]:
    """Return compact runtime payload broadcast via `/api/home/state` to the kiosk homepage."""
    st = extract_theme_store_state(raw_home_cfg)
    active_id = st['active_theme']
    t_cfg = st['themes'].get(active_id) or {'dock_order': default_dock_order(active_id)}
    return {
        'active': active_id,
        'dock_order': list(t_cfg['dock_order']),
    }


def build_admin_themes_response(
    raw_home_cfg: object,
    plugin_flags: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build full Theme Store catalog & per-theme customizable slot state for the admin web UI."""
    st = extract_theme_store_state(raw_home_cfg)
    active_id = st['active_theme']
    items: list[dict[str, Any]] = []
    for tdef in HOME_THEMES_CATALOG:
        tid = tdef['id']
        defaults = default_dock_order(tid)
        cur_order = st['themes'][tid]['dock_order']
        slots_by_id = {str(s['id']): s for s in (tdef.get('dock_slots') or ())}
        ordered_slots = []
        for sid in cur_order:
            s = slots_by_id[sid]
            ordered_slots.append({
                'id': sid,
                'title': str(s['title']),
                'color': str(s['color']),
                'desc': str(s.get('desc') or ''),
                'visible': slot_visible_for_plugins(s, plugin_flags),
            })
        items.append({
            'id': tid,
            'name': str(tdef['name']),
            'en_name': str(tdef.get('en_name') or ''),
            'version': str(tdef.get('version') or '1.0'),
            'badge': str(tdef.get('badge') or ''),
            'summary': str(tdef.get('summary') or ''),
            'tags': list(tdef.get('tags') or ()),
            'preview_style': str(tdef.get('preview_style') or tid),
            'active': tid == active_id,
            'capabilities': dict(tdef.get('capabilities') or {}),
            'dock_order': list(cur_order),
            'default_dock_order': list(defaults),
            'is_default_order': cur_order == defaults,
            'dock_slots': ordered_slots,
        })
    return {
        'ok': True,
        'active_theme': active_id,
        'themes': items,
    }


def apply_theme_update(
    raw_home_cfg: object,
    patch: object,
) -> tuple[dict[str, Any] | None, str | None, str]:
    """Validate and apply a theme switch and/or per-theme dock_order update onto home config dict.

    Returns `(updated_cfg, error_message, success_message)`.
    Never discards existing keys (`city`, `extra_cities`, `city_ids`, or other themes' settings).
    """
    if not isinstance(patch, dict) or not patch:
        return None, '缺少有效的主题设置内容', ''

    allowed_keys = {'active_theme', 'theme_id', 'dock_order', 'reset_dock_order'}
    unknown = set(patch.keys()) - allowed_keys
    if unknown:
        return None, f'不支持的主题设置字段：{", ".join(sorted(unknown))}', ''

    cfg = dict(raw_home_cfg) if isinstance(raw_home_cfg, dict) else {}
    cur_store = extract_theme_store_state(cfg)
    active_id = cur_store['active_theme']
    themes_map = {tid: dict(val) for tid, val in cur_store['themes'].items()}

    msgs: list[str] = []

    if 'active_theme' in patch:
        cand_active = patch['active_theme']
        if not isinstance(cand_active, str) or cand_active.strip() not in _THEME_MAP:
            return None, '所选主题不存在', ''
        active_id = cand_active.strip()
        msgs.append(f'已切换至主题「{_THEME_MAP[active_id]["name"]}」')

    target_tid = active_id
    if 'theme_id' in patch:
        cand_tid = patch['theme_id']
        if not isinstance(cand_tid, str) or cand_tid.strip() not in _THEME_MAP:
            return None, '目标主题不存在', ''
        target_tid = cand_tid.strip()

    if patch.get('reset_dock_order') is True:
        if 'dock_order' in patch:
            return None, '不能同时指定 dock_order 与 reset_dock_order', ''
        tdef = _THEME_MAP[target_tid]
        if not (tdef.get('capabilities') or {}).get('dock_order'):
            return None, f'主题「{tdef["name"]}」不支持底栏按钮排序', ''
        themes_map[target_tid]['dock_order'] = default_dock_order(target_tid)
        msgs.append(f'已恢复「{tdef["name"]}」默认按钮顺序')
    elif 'dock_order' in patch:
        tdef = _THEME_MAP[target_tid]
        if not (tdef.get('capabilities') or {}).get('dock_order'):
            return None, f'主题「{tdef["name"]}」不支持底栏按钮排序', ''
        raw_ord = patch['dock_order']
        if not isinstance(raw_ord, list) or not raw_ord or any(not isinstance(x, str) or not x.strip() for x in raw_ord):
            return None, '底栏按钮顺序格式无效', ''
        valid_ids = set(default_dock_order(target_tid))
        bad_ids = [x.strip() for x in raw_ord if x.strip() not in valid_ids]
        if bad_ids:
            return None, f'包含该主题不支持的功能按钮：{", ".join(bad_ids[:5])}', ''
        themes_map[target_tid]['dock_order'] = normalize_dock_order(target_tid, raw_ord)
        msgs.append(f'已保存「{tdef["name"]}」功能按钮顺序，大屏即将自动刷新')

    if not msgs:
        return None, '没有检测到可保存的主题变更', ''

    cfg['active_theme'] = active_id
    cfg['themes'] = themes_map
    cfg.pop('dock_order', None)
    return cfg, None, '；'.join(msgs)

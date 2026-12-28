"""Local Muse destination. Only the screen client changes the binding.

The daemon attests the current device/pairing. Keep the user choice outside
transferable settings. A turn, including work it spawns, keeps one snapshot.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, replace
import fcntl
from functools import lru_cache, wraps
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid

STATE = Path('/home/ubuntu/.local/state/thinksmart-muse/room.json')
OWNER = Path('/run/musegadget/room-owner')
TEST = '正在验证本机对话，请只回复“收到”，不调用工具，不播报。'
BLOCKED = '无法确认对话位置，请在 Muse 的「对话位置」里检查配对与会话。'
CHANGED = '对话位置已变化，请刷新后再试。'
_turn = ContextVar('muse_room', default=None)


def fingerprint(owner) -> str:
    if not owner:
        return ''
    device = Path('/etc/machine-id').read_text().strip()
    if not re.fullmatch('[a-f0-9]{32}', device):
        raise ValueError('missing device identity')
    return hashlib.sha256(('thinksmart-muse/v1/' + device + '/' + str(owner)).encode()).hexdigest()


def _atomic(path, data, gid=None):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as out:
        try:
            out.write(data)
            out.flush()
            if gid is not None:
                os.fchown(out.fileno(), -1, gid)
                os.fchmod(out.fileno(), 0o640)
            os.fsync(out.fileno())
            os.replace(out.name, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            try:
                os.unlink(out.name)
            except FileNotFoundError:
                pass


def publish_owner(config, gid):
    """Called only by the privileged launcher. No tokens leave the daemon."""
    try:
        key = fingerprint(config.pairing_owner(config.load_json(config.PAIRING_FILE)))
    except Exception:
        key = ''
    _atomic(OWNER, key, gid)


@dataclass(frozen=True)
class Route:
    owner: str = ''
    revision: str = 'initial'
    name: str = ''
    candidate: str = ''
    enabled: bool = False
    verified: bool = False
    called: bool = False
    legacy: bool = True
    problem: str = ''

    @property
    def target(self):
        return self.candidate if self.enabled else None

    @property
    def scope(self):
        return hashlib.sha256((self.owner + '/' + (self.target or 'main')).encode()).hexdigest()[:32]

    def public(self, default='本机'):
        return dict(mode='blocked' if self.problem else 'device' if self.enabled else 'main',
                    name=self.name or default, revision=self.revision, problem=self.problem,
                    draft_key='' if self.problem else self.scope,
                    verified=self.verified, called=self.called, ready=bool(self.owner),
                    pending=bool(self.candidate and not self.verified), test=TEST)

    def wrap(self, request):
        if self.problem:
            raise ValueError(BLOCKED)
        if self.revision == 'initial':
            return request
        # An older daemon does not understand this envelope. With no top-level
        # message it cannot accidentally deliver a managed request to main.
        payload = dict(request)
        if self.target:
            payload['session_id'] = self.target
        return {'thinksmart_room': self.revision, 'request': payload}

    def accepts(self, response):
        if not isinstance(response, dict) or not response.get('ok') or self.problem:
            return False
        if not self.target:
            return True
        ack = acknowledgement(response)
        return ack.get('session_id') == self.target and bool(ack.get('message_id'))


def acknowledgement(reply):
    body = reply.get('response')
    if not isinstance(body, dict):
        body = reply
    return body['result'] if isinstance(body.get('result'), dict) else body


def _signature(p):
    try:
        s = p.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(s.st_mode) or s.st_size > 2048:
        raise ValueError('invalid room metadata')
    return s.st_ino, s.st_mtime_ns, s.st_size


@lru_cache(maxsize=4)
def _owner(path, sig):
    if sig:
        key = path.read_text()
        if re.fullmatch('[a-f0-9]{64}', key):
            return key
    return ''


def valid_name(name):
    return isinstance(name, str) and len(name) <= 24 and name.isprintable()


@lru_cache(maxsize=4)
def _decode(path, sig):
    data = json.loads(path.read_text())
    r = Route(**data)
    if (data.keys() != asdict(r).keys() or r.problem != '' or not valid_name(r.name)
            or not re.fullmatch('[a-f0-9]{64}', r.owner)
            or not re.fullmatch('[a-f0-9]{32}', r.revision)
            or any(type(v) is not bool for v in (r.enabled, r.verified, r.called, r.legacy))
            or not isinstance(r.candidate, str)
            or (r.candidate and str(uuid.UUID(r.candidate, version=4)) != r.candidate)
            or (r.verified and not r.candidate) or ((r.called or r.enabled) and not r.verified)):
        raise ValueError('inconsistent binding')
    return r


def load():
    try:
        owner = _owner(OWNER, _signature(OWNER))
    except (OSError, ValueError):
        owner = ''
    try:
        sig = _signature(STATE)
        if sig is None and not STATE.parent.exists():
            return Route(owner=owner)
        if sig is None or STATE.parent.is_symlink():
            raise ValueError('missing binding')
        r = _decode(STATE, sig)
        if owner != r.owner:
            return Route(owner=owner, problem='paired_again' if owner else 'offline', revision='blocked')
        return r
    except (OSError, ValueError, TypeError, AttributeError):
        return Route(owner=owner, problem='damaged', revision='blocked')


def current():
    return _turn.get() or load()


def live():
    r = _turn.get()
    if r is None:
        return True
    now = load()
    return not now.problem and now.revision == r.revision and now.scope == r.scope


@contextmanager
def pin():
    token = _turn.set(current())
    try:
        yield current()
    finally:
        _turn.reset(token)


def pinned(func):
    @wraps(func)
    async def run(*args, **kwargs):
        with pin():
            return await func(*args, **kwargs)
    return run


def belongs(item, route):
    if route.problem:
        return False
    if item.get('scope'):
        return item['scope'] == route.scope
    # Legacy pending items are not attributed to a newly paired account.
    return not route.owner and route.revision == 'initial'


def inbox(path):
    r = current()
    if r.problem:
        # A blocked binding must never expose another account's messages.
        return path.parent / '.room-unavailable' / 'inbox.json'
    return path if r.legacy and not r.enabled else path.with_name('inbox-' + r.scope + '.json')


def preview_dir(parent):
    """Clearing or pruning a room must not remove previews in another one."""
    r = current()
    if r.problem:
        raise OSError(BLOCKED)
    return parent / ('card-previews' if r.legacy and not r.enabled else 'card-previews-' + r.scope)


def save(previous, *, reset=False, **updates):
    """Compare and swap on the client only. No file lock held over I/O to Muse."""
    if not previous.owner or (previous.problem and not reset):
        raise ValueError(BLOCKED)
    STATE.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    if STATE.parent.is_symlink():
        raise ValueError(BLOCKED)
    with open(STATE.parent / '.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        now = load()
        if previous.revision == 'initial' and _signature(STATE) is None and now.owner == previous.owner:
            now = previous
        if previous != now:
            raise ValueError(CHANGED)
        if reset:
            now = Route(owner=previous.owner, legacy=False)
        # Call confirmation and cosmetic renames do not invalidate running turns.
        revision = now.revision
        if reset or revision == 'initial' or set(updates) - {'called', 'name'}:
            revision = uuid.uuid4().hex
        new = replace(now, revision=revision, **updates)
        _atomic(STATE, json.dumps(asdict(new), ensure_ascii=False))
        return new

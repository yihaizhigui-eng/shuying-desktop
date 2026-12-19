"""Reuse full observation validation only while Windows denies media changes."""
from __future__ import annotations

from contextlib import ExitStack
from contextvars import ContextVar
from functools import wraps
from pathlib import Path

from .contract import EditError, local_file
from .source_guard import protect_source_files
from .storage import checkpoint_digest


_current = ContextVar('joint_observation_ownership', default=None)


class ObservationOwnership:
    def __init__(self):
        self.owners = ExitStack()
        self.paths = set()
        self.validated = set()
        self.closed = False

    def close(self):
        self.closed = True
        self.validated.clear()
        self.paths.clear()
        self.owners.close()

    def validate(self, records):
        from .clip_frames import validate_observations as full_validation
        if self.closed:
            raise EditError('观察证据所有权已经释放，不能复用验证。')
        for record in records:
            identity = checkpoint_digest(record)
            if identity in self.validated:
                continue
            media = record.get('media', {})
            explicit = media.get('explicitFrames', {})
            names = [media.get('file')]
            if record.get('request', {}).get('tool') == 'inspect_clip':
                names += [explicit.get('manifest')]
                names += [frame.get('file') for frame in explicit.get('frames', [])]
            paths = set()
            for name in names:
                path = local_file(name, '观察证据')
                # Production observations already store resolved absolute paths.
                # Refuse aliases instead of caching a mutable symlink locator.
                if not isinstance(name, str) or Path(name) != path:
                    raise EditError('观察证据路径不是已解析的绝对路径，不能持有稳定文件身份。')
                paths.add(path)
            additional = paths - self.paths
            if additional:
                self.owners.enter_context(protect_source_files(sorted(additional)))
                self.paths.update(additional)
            full_validation([record])
            self.validated.add(identity)


def validate_observations(records):
    owner = _current.get()
    if owner is None:
        from .clip_frames import validate_observations as full_validation
        return full_validation(records)
    return owner.validate(records)


def protect_observations(function):
    """One explicit joint session owns its cache; no cross-job success state."""
    @wraps(function)
    def run(*args, **kwargs):
        owner = ObservationOwnership()
        token = _current.set(owner)
        try:
            return function(*args, **kwargs)
        finally:
            _current.reset(token)
            owner.close()
    return run

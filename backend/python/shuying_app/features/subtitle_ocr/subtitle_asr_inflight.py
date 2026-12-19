# -*- coding: utf-8 -*-
"""Single-flight coordination for identical in-progress subtitle ASR work.

The existing subtitle ASR cache only becomes visible once the child process
finishes.  A prefetch and a fallback can overlap before that point.  This
module coalesces only that in-progress interval; completed-cache validation
and the actual ASR result remain owned by the caller.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class _InFlightEntry:
    done: threading.Event = field(default_factory=threading.Event)
    result: Any = None
    error: BaseException | None = None


class SubtitleAsrInFlightLease:
    """A producer/waiter handle for one in-progress ASR invocation."""

    def __init__(self, registry, key: object, entry: _InFlightEntry, is_producer: bool) -> None:
        self._registry = registry
        self._key = key
        self._entry = entry
        self.is_producer = is_producer
        self._completed = False

    def wait(self) -> Any:
        """Wait for the producer and return its unmodified result."""

        self._entry.done.wait()
        if self._entry.error is not None:
            raise self._entry.error
        return self._entry.result

    def complete(self, result: Any) -> None:
        """Publish one completed ASR result to every currently waiting caller."""

        if not self.is_producer or self._completed:
            return
        self._entry.result = result
        self._completed = True
        self._finish()

    def fail(self, error: BaseException) -> None:
        """Wake waiters when an unexpected producer exception escapes."""

        if not self.is_producer or self._completed:
            return
        self._entry.error = error
        self._completed = True
        self._finish()

    def _finish(self) -> None:
        self._entry.done.set()
        with self._registry._lock:
            if self._registry._entries.get(self._key) is self._entry:
                self._registry._entries.pop(self._key, None)


class SubtitleAsrInFlightRegistry:
    """Run one producer for a cache key and share its exact result with waiters."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[object, _InFlightEntry] = {}

    def acquire(self, key: object) -> SubtitleAsrInFlightLease:
        """Claim a key or receive a lease that waits for the existing producer."""

        with self._lock:
            entry = self._entries.get(key)
            is_producer = entry is None
            if entry is None:
                entry = _InFlightEntry()
                self._entries[key] = entry
        return SubtitleAsrInFlightLease(self, key, entry, is_producer)

    def run(self, key: object, producer: Callable[[], Any]) -> tuple[Any, bool]:
        """Return ``(result, is_producer)`` for an identical ASR invocation.

        Only calls that overlap in time are joined.  Once the producer finishes
        the entry is discarded so the caller's normal memory/persistent cache
        remains the authority for later invocations.
        """

        lease = self.acquire(key)
        if lease.is_producer:
            try:
                lease.complete(producer())
            except BaseException as error:
                lease.fail(error)
        else:
            return lease.wait(), False
        return lease.wait(), True


_subtitle_asr_inflight_registry = SubtitleAsrInFlightRegistry()


def get_subtitle_asr_inflight_registry() -> SubtitleAsrInFlightRegistry:
    """Return the process-wide registry shared by independent OCR runners."""

    return _subtitle_asr_inflight_registry


__all__ = [
    "SubtitleAsrInFlightLease",
    "SubtitleAsrInFlightRegistry",
    "get_subtitle_asr_inflight_registry",
]

# -*- coding: utf-8 -*-
"""Background, single-flight punctuation restoration for timed subtitles.

FunASR's punctuation model is an independent ``AutoModel`` inference.  The
bridge can therefore start it while dialogue-role marking is in progress and
consume the completed result later.  A completed result is never copied over
blindly: punctuation is projected onto the current timed text only when every
source speech word still occurs exactly once on its original timed line.
This permits a leading ``[角色]`` label while refusing any stale OCR text.
"""

from __future__ import annotations

import copy
import re
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shuying_app.features.subtitle_ocr.subtitle_punctuation_restore import (
    MODEL_PUNCTUATION,
    TIMED_SUBTITLE_RE,
    restore_subtitle_punctuation,
    split_leading_subtitle_role_marker,
)


SUBTITLE_PUNCTUATION_PREFETCH_POLICY = "subtitle-punctuation-prefetch-v1"
PunctuationRestorer = Callable[..., tuple[str, dict[str, Any]]]
_INLINE_ROLE_MARKER_RE = re.compile(r"\[[^\]\r\n]{1,40}\]")


def _role_marker_character_indexes(value: str) -> set[int]:
    return {
        index
        for match in _INLINE_ROLE_MARKER_RE.finditer(str(value or ""))
        for index in range(match.start(), match.end())
    }


def _is_core_character(character: str) -> bool:
    return bool(character) and not character.isspace() and not unicodedata.category(character).startswith("P")


def _core_stream(value: str) -> str:
    text = str(value or "")
    marker_indexes = _role_marker_character_indexes(text)
    return "".join(
        character
        for index, character in enumerate(text)
        if index not in marker_indexes and _is_core_character(character)
    )


def _model_punctuation_positions(value: str) -> dict[int, str]:
    """Return model punctuation at positions after each non-punctuation word char."""

    positions: dict[int, str] = {}
    core_count = 0
    text = str(value or "")
    marker_indexes = _role_marker_character_indexes(text)
    for index, character in enumerate(text):
        if index in marker_indexes:
            continue
        if _is_core_character(character):
            core_count += 1
        elif character in MODEL_PUNCTUATION:
            positions[core_count] = positions.get(core_count, "") + character
    return positions


def _parse_timed_lines(value: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for raw_line in str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        match = TIMED_SUBTITLE_RE.match(raw_line)
        if match is None:
            rows.append({"raw": raw_line, "timed": ""})
            continue
        rows.append(
            {
                "raw": raw_line,
                "timed": "1",
                "prefix": match.group("prefix"),
                "start": match.group("start"),
                "end": match.group("end"),
                "spacing": match.group("spacing"),
                "text": match.group("text"),
            }
        )
    return rows


def _timestamp_key(value: str) -> int | None:
    """Normalize a supported subtitle timestamp to milliseconds."""

    parts = str(value or "").replace(",", ".").split(":")
    try:
        if len(parts) == 2:
            return round((int(parts[0]) * 60 + float(parts[1])) * 1000)
        if len(parts) == 3:
            return round((int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])) * 1000)
    except (TypeError, ValueError):
        return None
    return None


def _unique_target_offset(source_words: str, target_words: str) -> int | None:
    """Find the source words exactly once in the current line's word stream."""

    if not source_words:
        return 0 if not target_words else None
    first = target_words.find(source_words)
    if first < 0 or target_words.find(source_words, first + 1) >= 0:
        return None
    return first


def _project_line_punctuation(source: str, punctuated_source: str, target: str) -> str | None:
    """Add only source-approved punctuation to an aligned target line."""

    _source_role, source_body = split_leading_subtitle_role_marker(source)
    _punctuated_role, punctuated_source_body = split_leading_subtitle_role_marker(punctuated_source)
    target_role, target_body = split_leading_subtitle_role_marker(target)
    source_words = _core_stream(source_body)
    if source_words != _core_stream(punctuated_source_body):
        return None
    target_words = _core_stream(target_body)
    target_offset = _unique_target_offset(source_words, target_words)
    if target_offset is None:
        return None

    source_positions = _model_punctuation_positions(source_body)
    punctuated_positions = _model_punctuation_positions(punctuated_source_body)
    additions = {
        target_offset + source_position: punctuation
        for source_position, punctuation in punctuated_positions.items()
        if punctuation and not source_positions.get(source_position)
    }
    if not additions:
        return target
    target_positions = _model_punctuation_positions(target_body)
    marker_indexes = _role_marker_character_indexes(target_body)
    output: list[str] = []
    core_count = 0
    for index, character in enumerate(target_body):
        output.append(character)
        if index in marker_indexes:
            continue
        if not _is_core_character(character):
            continue
        core_count += 1
        punctuation = additions.get(core_count)
        if punctuation and not target_positions.get(core_count):
            output.append(punctuation)
    return f"{target_role}{''.join(output)}"


def project_prefetched_subtitle_punctuation(
    source_timed_text: str,
    punctuated_source_timed_text: str,
    target_timed_text: str,
) -> str | None:
    """Project precomputed punctuation onto an aligned current timed subtitle.

    The target's timing prefix and every original character are retained.  The
    only possible mutation is adding model punctuation after speech characters
    that are unchanged from the prefetched source.  ``None`` means a source
    line no longer aligns safely and the caller must restore the target fresh.
    """

    source_rows = _parse_timed_lines(source_timed_text)
    punctuated_rows = _parse_timed_lines(punctuated_source_timed_text)
    target_rows = _parse_timed_lines(target_timed_text)
    if len(source_rows) != len(punctuated_rows) or len(source_rows) != len(target_rows):
        return None

    output: list[str] = []
    for source, punctuated_source, target in zip(source_rows, punctuated_rows, target_rows):
        if bool(source["timed"]) != bool(punctuated_source["timed"]) or bool(source["timed"]) != bool(target["timed"]):
            return None
        if not source["timed"]:
            if source["raw"] != punctuated_source["raw"] or source["raw"] != target["raw"]:
                return None
            output.append(target["raw"])
            continue
        source_times = (_timestamp_key(source["start"]), _timestamp_key(source["end"]))
        punctuated_times = (_timestamp_key(punctuated_source["start"]), _timestamp_key(punctuated_source["end"]))
        target_times = (_timestamp_key(target["start"]), _timestamp_key(target["end"]))
        if None in source_times or source_times != punctuated_times or source_times != target_times:
            return None
        projected = _project_line_punctuation(source["text"], punctuated_source["text"], target["text"])
        if projected is None:
            return None
        output.append(f"{target['prefix']}{target['spacing']}{projected}")
    return "\n".join(output)


@dataclass
class _PrefetchEntry:
    done: threading.Event = field(default_factory=threading.Event)
    result: tuple[str, dict[str, Any]] | None = None
    error: BaseException | None = None


class SubtitlePunctuationPrefetchRegistry:
    """Join only overlapping punctuation prefetches with an identical input."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[tuple[object, ...], _PrefetchEntry] = {}

    def acquire(
        self,
        key: tuple[object, ...],
        producer: Callable[[], tuple[str, dict[str, Any]]],
    ) -> tuple[_PrefetchEntry, bool]:
        """Start one background producer or return its in-flight entry."""

        with self._lock:
            entry = self._entries.get(key)
            is_producer = entry is None
            if entry is None:
                entry = _PrefetchEntry()
                self._entries[key] = entry
        if is_producer:
            worker = threading.Thread(
                target=self._run,
                args=(key, entry, producer),
                name="subtitle-punctuation-prefetch",
                daemon=True,
            )
            try:
                worker.start()
            except BaseException as error:  # pragma: no cover - OS thread failure guard
                entry.error = error
                entry.done.set()
                with self._lock:
                    if self._entries.get(key) is entry:
                        self._entries.pop(key, None)
        return entry, not is_producer

    def _run(
        self,
        key: tuple[object, ...],
        entry: _PrefetchEntry,
        producer: Callable[[], tuple[str, dict[str, Any]]],
    ) -> None:
        try:
            result = producer()
            if not isinstance(result, tuple) or len(result) != 2:
                raise RuntimeError("subtitle punctuation restorer returned an invalid result")
            text, report = result
            if not isinstance(text, str) or not isinstance(report, dict):
                raise RuntimeError("subtitle punctuation restorer returned an invalid result")
            entry.result = (text, copy.deepcopy(report))
        except BaseException as error:  # background work must always wake the finalizer
            entry.error = error
        finally:
            entry.done.set()
            with self._lock:
                if self._entries.get(key) is entry:
                    self._entries.pop(key, None)


class SubtitlePunctuationPrefetch:
    """One background punctuation inference that can be safely consumed later."""

    def __init__(
        self,
        source_timed_text: str,
        entry: _PrefetchEntry,
        *,
        shared: bool,
    ) -> None:
        self.source_timed_text = str(source_timed_text or "")
        self._entry = entry
        self.shared = shared

    def consume(
        self,
        target_timed_text: str,
        *,
        wait_timeout_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Wait for the prefetch and project it only onto unchanged speech words."""

        target = str(target_timed_text or "")
        complete = self._entry.done.wait(wait_timeout_seconds)
        if complete and self._entry.result is not None:
            prefetched_text, prefetched_report = self._entry.result
            projected = project_prefetched_subtitle_punctuation(
                self.source_timed_text,
                prefetched_text,
                target,
            )
            if projected is not None:
                report = copy.deepcopy(prefetched_report)
                report["prefetch"] = {
                    "policy": SUBTITLE_PUNCTUATION_PREFETCH_POLICY,
                    "used": True,
                    "singleFlightShared": self.shared,
                    "sourceAligned": True,
                    "waited": True,
                }
                return projected, report
            raise RuntimeError(
                "subtitle punctuation target changed after prefetch; refusing a second model run"
            )
        if not complete:
            raise TimeoutError("subtitle punctuation prefetch did not finish")
        if self._entry.error is not None:
            raise RuntimeError(str(self._entry.error)) from self._entry.error
        raise RuntimeError("subtitle punctuation prefetch finished without a result")

_subtitle_punctuation_prefetch_registry = SubtitlePunctuationPrefetchRegistry()


def get_subtitle_punctuation_prefetch_registry() -> SubtitlePunctuationPrefetchRegistry:
    """Return the process-wide registry used by independent subtitle tasks."""

    return _subtitle_punctuation_prefetch_registry


def start_subtitle_punctuation_prefetch(
    timed_text: str,
    *,
    prefer_local_model: bool = True,
    runtime_root: str | Path | None = None,
    timeout_seconds: float = 45.0,
    device: str = "auto",
    restorer: PunctuationRestorer = restore_subtitle_punctuation,
    registry: SubtitlePunctuationPrefetchRegistry | None = None,
) -> SubtitlePunctuationPrefetch:
    """Start one non-blocking restore for a timed OCR result.

    The returned handle may be consumed with dialogue labels added to the same
    lines.  Matching prefetches share one in-progress FunASR process only; a
    completed entry is deliberately not kept as a general result cache.
    """

    source = str(timed_text or "")
    options = {
        "prefer_local_model": bool(prefer_local_model),
        "runtime_root": runtime_root,
        "timeout_seconds": float(timeout_seconds),
        "device": str(device or "auto"),
    }
    key = (
        source,
        options["prefer_local_model"],
        str(Path(runtime_root).resolve()) if runtime_root is not None else "",
        options["timeout_seconds"],
        options["device"],
        id(restorer),
    )
    active_registry = registry or get_subtitle_punctuation_prefetch_registry()
    entry, shared = active_registry.acquire(key, lambda: restorer(source, **options))
    return SubtitlePunctuationPrefetch(
        source,
        entry,
        shared=shared,
    )


def consume_subtitle_punctuation_prefetch(
    prefetch: SubtitlePunctuationPrefetch | None,
    timed_text: str,
    *,
    wait_timeout_seconds: float | None = None,
    device: str = "auto",
) -> tuple[str, dict[str, Any]]:
    """Consume a handle, or run one direct restore when no handle was started."""

    target = str(timed_text or "")
    if isinstance(prefetch, SubtitlePunctuationPrefetch):
        return prefetch.consume(target, wait_timeout_seconds=wait_timeout_seconds)
    restored, report = restore_subtitle_punctuation(target, prefer_local_model=True, device=device)
    projected = project_prefetched_subtitle_punctuation(target, restored, target)
    if projected is None or not isinstance(report, dict):
        raise RuntimeError("direct punctuation result failed the word/timestamp guard")
    safe_report = copy.deepcopy(report)
    safe_report["prefetch"] = {
        "policy": SUBTITLE_PUNCTUATION_PREFETCH_POLICY,
        "used": False,
        "mode": "direct",
    }
    return projected, safe_report


__all__ = [
    "SUBTITLE_PUNCTUATION_PREFETCH_POLICY",
    "SubtitlePunctuationPrefetch",
    "SubtitlePunctuationPrefetchRegistry",
    "consume_subtitle_punctuation_prefetch",
    "get_subtitle_punctuation_prefetch_registry",
    "project_prefetched_subtitle_punctuation",
    "start_subtitle_punctuation_prefetch",
]

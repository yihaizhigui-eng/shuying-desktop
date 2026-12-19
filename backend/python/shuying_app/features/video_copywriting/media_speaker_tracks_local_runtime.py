# -*- coding: utf-8 -*-
"""Strict offline speaker diarization runtime for no-bucket evidence."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence


SPEAKER_DIARIZATION_VERSION = "shuying-sherpa-onnx-diarization-word-overlap-v3"
_TURN_CACHE_SCHEMA_VERSION = 1
_DEFAULT_CLUSTER_THRESHOLD = 1.10
_MODE = "sherpa_onnx_offline_diarization"
_FORBIDDEN_SUCCESS_MARKERS = ("fallback", "heuristic", "rule_energy", "continuity")
_HARDWARE_CONTRACT = {
    "minimum_device": "cpu",
    "gpu_required": False,
    "gpu_acceleration": "speed_only",
    "audio_coverage": "complete",
    "segment_policy": "preserve_all_or_fail",
    "media_transport": "local_file_only",
}
_TURN_RE = re.compile(
    r"^\s*(?P<start>\d+(?:\.\d+)?)\s*(?:--|->)\s*"
    r"(?P<end>\d+(?:\.\d+)?)\s+speaker[_-]?(?P<speaker>\d+)\s*$",
    re.IGNORECASE,
)


class SpeakerDiarizationContractError(RuntimeError):
    """Raised when commercial local speaker evidence cannot be produced."""


@dataclass(frozen=True)
class SpeakerTurn:
    start: float
    end: float
    speaker: int


class SpeakerTurnIndex:
    """Interval index for exact speaker-turn overlap queries."""

    def __init__(self, turns: Sequence[SpeakerTurn]):
        self.turns = sorted(turns, key=lambda item: (item.start, item.end, item.speaker))
        self.starts = [item.start for item in self.turns]
        self.prefix_max_ends: list[float] = []
        maximum = 0.0
        for item in self.turns:
            maximum = max(maximum, item.end)
            self.prefix_max_ends.append(maximum)

    def overlapping(self, start: float, end: float) -> list[SpeakerTurn]:
        if not self.turns or end <= start:
            return []
        right = bisect_left(self.starts, end)
        left = bisect_right(self.prefix_max_ends, start, 0, right)
        return [
            item
            for item in self.turns[left:right]
            if item.start < end and item.end > start
        ]


@dataclass(frozen=True)
class SpeakerRuntimeResources:
    root: Path
    executable: Path
    segmentation_model: Path
    embedding_model: Path
    manifest_path: Path
    manifest: dict[str, Any]


def _runtime_roots() -> list[Path]:
    module_root = Path(__file__).resolve().parents[3]
    configured = str(os.environ.get("SHUYING_RUNTIME_LOCAL") or "").strip()
    roots = [Path(configured)] if configured else []
    roots.extend(
        [
            module_root / "runtime_local",
            module_root / "r",
            Path(getattr(__import__("sys"), "executable", "")).resolve().parent / "r",
        ]
    )
    result: list[Path] = []
    seen: set[str] = set()
    for root in roots:
        key = os.path.normcase(os.path.abspath(str(root)))
        if key not in seen:
            seen.add(key)
            result.append(root)
    return result


def _speaker_resource_candidates() -> Iterable[Path]:
    override = str(os.environ.get("SHUYING_SPEAKER_DIARIZATION_ROOT") or "").strip()
    if override:
        yield Path(override)
        return
    for runtime_root in _runtime_roots():
        yield runtime_root / "resources" / "extra_resources" / "speaker_diarization"
        yield runtime_root / "extra_resources" / "speaker_diarization"


_SHA256_CACHE_LOCK = threading.Lock()
_SHA256_CACHE: dict[tuple[Any, ...], str] = {}
_SHA256_CACHE_MIN_BYTES = 64 * 1024


def _sha256(path: Path) -> str:
    cache_key: tuple[Any, ...] | None = None
    try:
        stat = path.stat()
        if stat.st_size >= _SHA256_CACHE_MIN_BYTES:
            mtime_ns = int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000)))
            if getattr(stat, "st_dev", 0) and getattr(stat, "st_ino", 0):
                cache_key = ("ino", int(stat.st_dev), int(stat.st_ino), int(stat.st_size), mtime_ns)
            else:
                cache_key = (
                    "path",
                    os.path.normcase(os.path.abspath(str(path))),
                    int(stat.st_size),
                    mtime_ns,
                )
            with _SHA256_CACHE_LOCK:
                cached = _SHA256_CACHE.get(cache_key)
            if cached is not None:
                return cached
    except OSError:
        cache_key = None

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
    value = digest.hexdigest()
    if cache_key is not None:
        with _SHA256_CACHE_LOCK:
            if len(_SHA256_CACHE) >= 128:
                _SHA256_CACHE.pop(next(iter(_SHA256_CACHE)))
            _SHA256_CACHE[cache_key] = value
    return value


def _speaker_cpu_threads() -> int:
    default = max(1, min((os.cpu_count() or 2) - 1, 8))
    try:
        return max(
            1,
            min(
                int(os.environ.get("SHUYING_SPEAKER_DIARIZATION_CPU_THREADS", default)),
                max(os.cpu_count() or 1, 1),
            ),
        )
    except (TypeError, ValueError):
        return default


def _speaker_cluster_threshold(manifest: dict[str, Any]) -> float:
    clustering = manifest.get("clustering") or {}
    try:
        value = float(os.environ.get("SHUYING_SPEAKER_CLUSTER_THRESHOLD", _DEFAULT_CLUSTER_THRESHOLD))
    except (TypeError, ValueError):
        value = _DEFAULT_CLUSTER_THRESHOLD
    if not math.isfinite(value):
        value = _DEFAULT_CLUSTER_THRESHOLD
    # The bundled manifest records provenance. The calibrated application
    # default is code-owned so ordinary app hotfixes can update it without
    # replacing model assets.
    return max(0.50, min(value, 1.50))


def _required_file(root: Path, manifest: dict[str, Any], key: str) -> Path:
    spec = (manifest.get("files") or {}).get(key)
    if not isinstance(spec, dict):
        raise SpeakerDiarizationContractError(f"说话人资源清单缺少 {key}。")
    relative = str(spec.get("path") or "").strip()
    expected_hash = str(spec.get("sha256") or "").strip().lower()
    expected_size = int(spec.get("size", 0) or 0)
    if not relative or len(expected_hash) != 64 or expected_size <= 0:
        raise SpeakerDiarizationContractError(f"说话人资源清单中的 {key} 不完整。")
    path = (root / relative).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError as error:
        raise SpeakerDiarizationContractError(f"说话人资源 {key} 越出资源目录。") from error
    if not path.is_file():
        raise SpeakerDiarizationContractError(f"缺少本地说话人资源：{relative}")
    if path.stat().st_size != expected_size:
        raise SpeakerDiarizationContractError(f"本地说话人资源大小不符：{relative}")
    if _sha256(path).lower() != expected_hash:
        raise SpeakerDiarizationContractError(f"本地说话人资源哈希不符：{relative}")
    return path


def discover_speaker_runtime() -> SpeakerRuntimeResources:
    failures: list[str] = []
    for root in _speaker_resource_candidates():
        manifest_path = root / "manifest.json"
        if not manifest_path.is_file():
            failures.append(str(manifest_path))
            continue
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if str(manifest.get("engine") or "") != "sherpa-onnx-offline-speaker-diarization":
                raise SpeakerDiarizationContractError("说话人资源清单引擎标识不正确。")
            hardware_contract = manifest.get("hardware_contract")
            if hardware_contract != _HARDWARE_CONTRACT:
                raise SpeakerDiarizationContractError("说话人资源清单不满足正式 CPU/完整音频合同。")
            executable = _required_file(root, manifest, "executable")
            segmentation = _required_file(root, manifest, "segmentation_model")
            embedding = _required_file(root, manifest, "embedding_model")
            for dependency_key in manifest.get("required_runtime_files") or []:
                _required_file(root, manifest, str(dependency_key))
            return SpeakerRuntimeResources(
                root=root,
                executable=executable,
                segmentation_model=segmentation,
                embedding_model=embedding,
                manifest_path=manifest_path,
                manifest=manifest,
            )
        except (OSError, ValueError, json.JSONDecodeError, SpeakerDiarizationContractError) as error:
            failures.append(f"{manifest_path}: {error}")
    detail = failures[0] if failures else "未找到候选目录"
    raise SpeakerDiarizationContractError(
        f"本地说话人分离运行时未就绪：{detail}"
    )


def parse_sherpa_speaker_turns(output: str) -> list[SpeakerTurn]:
    turns: list[SpeakerTurn] = []
    for raw_line in str(output or "").splitlines():
        match = _TURN_RE.match(raw_line)
        if not match:
            continue
        start = float(match.group("start"))
        end = float(match.group("end"))
        if end <= start:
            continue
        turns.append(SpeakerTurn(start=start, end=end, speaker=int(match.group("speaker"))))
    turns.sort(key=lambda item: (item.start, item.end, item.speaker))
    if not turns:
        raise SpeakerDiarizationContractError("本地说话人引擎未输出任何有效 speaker turn。")
    return turns


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _validated_segments(audio_segments: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    source = list(audio_segments or [])
    if not source:
        raise SpeakerDiarizationContractError("没有可处理的 ASR 片段。")
    if any(not isinstance(item, dict) for item in source):
        raise SpeakerDiarizationContractError("ASR 片段包含无效结构，禁止静默丢段。")
    result: list[dict[str, Any]] = []
    for index, item in enumerate(source, 1):
        try:
            start = float(item.get("start"))
            end = float(item.get("end"))
        except (TypeError, ValueError) as error:
            raise SpeakerDiarizationContractError(
                f"ASR 片段 {index} 缺少有效时间轴，禁止静默丢段。"
            ) from error
        if not math.isfinite(start) or not math.isfinite(end) or start < 0.0 or end <= start:
            raise SpeakerDiarizationContractError(
                f"ASR 片段 {index} 时间轴无效，禁止静默丢段。"
            )
        raw_words = item.get("words")
        if not isinstance(raw_words, list) or not raw_words:
            raise SpeakerDiarizationContractError(
                f"ASR segment {index} is missing structured word timestamps."
            )
        words = []
        for word_index, word in enumerate(raw_words, 1):
            if not isinstance(word, dict):
                raise SpeakerDiarizationContractError(
                    f"ASR segment {index} word {word_index} has an invalid structure."
                )
            try:
                word_start = float(word.get("start"))
                word_end = float(word.get("end"))
            except (TypeError, ValueError) as error:
                raise SpeakerDiarizationContractError(
                    f"ASR segment {index} word {word_index} has an invalid time interval."
                ) from error
            if (
                not math.isfinite(word_start)
                or not math.isfinite(word_end)
                or word_start < 0.0
                or word_end < word_start
                or word_start < start - 1.0
                or word_end > end + 1.0
            ):
                raise SpeakerDiarizationContractError(
                    f"ASR segment {index} word {word_index} has an invalid time interval."
                )
            copied_word = dict(word)
            copied_word.update({"start": word_start, "end": word_end})
            words.append(copied_word)
        copied_item = dict(item)
        copied_item["words"] = words
        result.append(copied_item)
    return result


def _turn_overlap(start: float, end: float, turn: SpeakerTurn) -> float:
    return max(0.0, min(end, turn.end) - max(start, turn.start))


def _turn_union_coverage(
    start: float,
    end: float,
    turns: Sequence[SpeakerTurn],
) -> float:
    """Return timeline coverage by any real speaker turn without double-counting overlap."""

    intervals = sorted(
        (max(start, turn.start), min(end, turn.end))
        for turn in turns
        if _turn_overlap(start, end, turn) > 0.0
    )
    if not intervals:
        return 0.0
    covered = 0.0
    merged_start, merged_end = intervals[0]
    for interval_start, interval_end in intervals[1:]:
        if interval_start <= merged_end:
            merged_end = max(merged_end, interval_end)
            continue
        covered += merged_end - merged_start
        merged_start, merged_end = interval_start, interval_end
    return covered + (merged_end - merged_start)


def assign_speaker_turns_to_segments(
    audio_segments: Sequence[dict[str, Any]],
    turns: Sequence[SpeakerTurn],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    source_segments = _validated_segments(audio_segments)
    turn_index = SpeakerTurnIndex(turns)
    annotated: list[dict[str, Any]] = []
    tagged_duration = 0.0
    total_duration = 0.0
    total_words = 0
    timed_words = 0
    tagged_words = 0
    speaker_ids: set[int] = set()
    untagged_segments = 0
    for segment in source_segments:
        copied = dict(segment)
        start = _as_float(copied.get("start"))
        end = max(_as_float(copied.get("end"), start), start)
        words = list(copied["words"])
        copied["words"] = _assign_speaker_to_words(words, turn_index)
        segment_word_duration = 0.0
        segment_covered_duration = 0.0
        speaker_overlap: dict[int, float] = {}
        for word in words:
            word_start = float(word["start"])
            word_end = float(word["end"])
            word_duration = word_end - word_start
            segment_word_duration += word_duration
            total_words += 1
            if word_duration > 0.0:
                timed_words += 1
            overlapping_turns = turn_index.overlapping(word_start, word_end)
            covered = min(
                _turn_union_coverage(word_start, word_end, overlapping_turns),
                word_duration,
            )
            segment_covered_duration += covered
            if covered > 0.0:
                tagged_words += 1
            for turn in overlapping_turns:
                overlap = _turn_overlap(word_start, word_end, turn)
                if overlap > 0.0:
                    speaker_overlap[turn.speaker] = speaker_overlap.get(turn.speaker, 0.0) + overlap
        total_duration += segment_word_duration
        tagged_duration += segment_covered_duration
        ranked_speakers = sorted(
            speaker_overlap.items(),
            key=lambda pair: (pair[1], -pair[0]),
            reverse=True,
        )
        if not ranked_speakers or ranked_speakers[0][1] <= 0.0:
            untagged_segments += 1
            copied["speaker_ids"] = []
            copied["speaker_track_detected"] = False
            copied["speaker_status"] = "speaker_unassigned"
            copied["speaker_confidence"] = 0.0
            copied["speaker_track_version"] = SPEAKER_DIARIZATION_VERSION
            calibration = copied.get("asr_ai_calibration")
            calibration = dict(calibration) if isinstance(calibration, dict) else {}
            calibration.update(
                {
                    "speaker_verified": False,
                    "speaker_reason": "no_speaker_turn_overlap",
                }
            )
            copied["asr_ai_calibration"] = calibration
            annotated.append(copied)
            continue
        matched_speakers = sorted(speaker for speaker, overlap in ranked_speakers if overlap > 0.0)
        primary_speaker, primary_overlap = ranked_speakers[0]
        speaker_ids.update(matched_speakers)
        copied["speaker"] = f"SPEAKER_{primary_speaker:02d}"
        copied["speaker_id"] = primary_speaker
        copied["speaker_ids"] = matched_speakers
        copied["speaker_track"] = primary_speaker
        copied["speaker_confidence"] = round(
            min(1.0, primary_overlap / max(segment_word_duration, 0.001)),
            4,
        )
        copied["speaker_track_version"] = SPEAKER_DIARIZATION_VERSION
        copied["speaker_track_detected"] = True
        copied["speaker_status"] = "speech_overlap_verified"
        copied["audio_presence_verified"] = True
        annotated.append(copied)
    if not annotated:
        raise SpeakerDiarizationContractError("没有可融合的 ASR 片段。")
    if len(annotated) != len(source_segments):
        raise SpeakerDiarizationContractError("本地说话人融合未保留全部 ASR 片段。")
    coverage = tagged_words / max(timed_words, 1)
    interval_overlap_ratio = tagged_duration / max(total_duration, 0.001)
    if coverage < 0.72:
        raise SpeakerDiarizationContractError(
            f"本地说话人轨迹覆盖率不足：{coverage:.1%}，最低要求 72%。"
        )
    return annotated, {
        "speaker_count": len(speaker_ids),
        "source_segments": len(source_segments),
        "tagged_segments": len(annotated),
        "speaker_tagged_segments": len(annotated) - untagged_segments,
        "untagged_segments": untagged_segments,
        "segment_preservation_ratio": 1.0,
        "coverage_ratio": round(coverage, 4),
        "coverage_basis": "asr_word_intervals",
        "word_count": total_words,
        "timed_word_count": timed_words,
        "speaker_tagged_words": tagged_words,
        "word_interval_overlap_ratio": round(interval_overlap_ratio, 4),
    }


def _assign_speaker_to_words(
    words: Sequence[dict[str, Any]],
    turn_index: SpeakerTurnIndex,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for word in words:
        copied = dict(word)
        start = _as_float(copied.get("start"))
        end = max(_as_float(copied.get("end"), start), start)
        ranked = sorted(
            (
                (turn, _turn_overlap(start, end, turn))
                for turn in turn_index.overlapping(start, end)
            ),
            key=lambda pair: pair[1],
            reverse=True,
        )
        if not ranked or ranked[0][1] <= 0.0:
            copied["speaker_track_detected"] = False
            copied["speaker_status"] = "speaker_unassigned"
            copied["speaker_confidence"] = 0.0
            result.append(copied)
            continue
        turn, overlap = ranked[0]
        copied["speaker"] = f"SPEAKER_{turn.speaker:02d}"
        copied["speaker_id"] = turn.speaker
        copied["speaker_confidence"] = round(
            min(1.0, overlap / max(end - start, 0.001)),
            4,
        )
        copied["speaker_track_detected"] = True
        copied["speaker_status"] = "speech_overlap_verified"
        result.append(copied)
    return result


class LocalSpeakerDiarizationEngine:
    def __init__(self, cache_dir: Path, ffmpeg_path: Any, timeout_seconds: int = 3600):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.ffmpeg_path = Path(str(ffmpeg_path or ""))
        self.timeout_seconds = max(int(timeout_seconds), 60)

    def status(self) -> dict[str, Any]:
        try:
            resources = discover_speaker_runtime()
        except SpeakerDiarizationContractError as error:
            return {
                "version": SPEAKER_DIARIZATION_VERSION,
                "available": False,
                "mode": _MODE,
                "minimum_device": "cpu",
                "gpu_required": False,
                "reason": str(error),
            }
        return {
            "version": SPEAKER_DIARIZATION_VERSION,
            "available": True,
            "mode": _MODE,
            "minimum_device": "cpu",
            "execution_device": "cpu",
            "gpu_required": False,
            "gpu_acceleration": "speed_only",
            "cpu_threads": _speaker_cpu_threads(),
            "runtime_root": str(resources.root),
            "engine_version": str(resources.manifest.get("engine_version") or ""),
        }

    def annotate_segments(
        self,
        audio_segments: Sequence[dict[str, Any]],
        audio_path: Any = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        segments = _validated_segments(audio_segments)
        source = Path(str(audio_path or ""))
        if not source.is_file():
            raise SpeakerDiarizationContractError(f"本地音频/视频不存在：{source}")
        if not self.ffmpeg_path.is_file():
            raise SpeakerDiarizationContractError("未找到 ffmpeg，无法在本地抽取说话人音频。")
        resources = discover_speaker_runtime()
        started = time.perf_counter()
        cache_path, cache_key = self._turn_cache_path(source, resources)
        turns = self._load_turn_cache(cache_path, cache_key)
        cache_hit = turns is not None
        if turns is None:
            work_dir = Path(tempfile.mkdtemp(prefix="diarization-", dir=str(self.cache_dir)))
            wav_path = work_dir / "speaker-audio.wav"
            try:
                self._extract_pcm(source, wav_path)
                turns, raw_output = self._run_sherpa(resources, wav_path)
                self._save_turn_cache(cache_path, cache_key, turns)
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)
        stable_turn_output = json.dumps(
            [[item.start, item.end, item.speaker] for item in turns],
            ensure_ascii=True,
            separators=(",", ":"),
        )
        annotated, quality = assign_speaker_turns_to_segments(segments, turns)
        mode = _MODE
        if any(marker in mode for marker in _FORBIDDEN_SUCCESS_MARKERS):
            raise SpeakerDiarizationContractError("禁止将规则或连续性模式标记为说话人分离成功。")
        meta = {
            "version": SPEAKER_DIARIZATION_VERSION,
            "enabled": True,
            "mode": mode,
            "backends": ["sherpa-onnx", "pyannote-segmentation-3.0", "3dspeaker-campplus"],
            "turn_count": len(turns),
            "turn_cache_hit": cache_hit,
            "turn_cache_path": str(cache_path),
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "media_transport": "local_file_only",
            "network_calls": 0,
            "minimum_device": "cpu",
            "execution_device": "cpu",
            "gpu_required": False,
            "gpu_acceleration": "speed_only",
            "cpu_threads": _speaker_cpu_threads(),
            "complete_audio_processed": True,
            "engine_version": str(resources.manifest.get("engine_version") or ""),
            "raw_output_sha256": hashlib.sha256(stable_turn_output.encode("utf-8")).hexdigest(),
            **quality,
        }
        return annotated, meta

    def diarize_turns(self, audio_path: Any) -> list[SpeakerTurn]:
        """Return the measured speaker turns for a bounded local audio/video file.

        The native subtitle identity path needs the actual within-row turn
        boundaries.  ``annotate_segments`` intentionally returns only the
        segment projection, so exposing the already-used Sherpa turn result
        here keeps both paths on the same source-of-truth diarizer.
        """

        source = Path(str(audio_path or ""))
        if not source.is_file():
            raise SpeakerDiarizationContractError(f"本地音频/视频不存在：{source}")
        if not self.ffmpeg_path.is_file():
            raise SpeakerDiarizationContractError("未找到 ffmpeg，无法在本地抽取说话人音频。")
        resources = discover_speaker_runtime()
        cache_path, cache_key = self._turn_cache_path(source, resources)
        turns = self._load_turn_cache(cache_path, cache_key)
        if turns is not None:
            return turns
        work_dir = Path(tempfile.mkdtemp(prefix="diarization-turns-", dir=str(self.cache_dir)))
        wav_path = work_dir / "speaker-audio.wav"
        try:
            self._extract_pcm(source, wav_path)
            turns, _raw_output = self._run_sherpa(resources, wav_path)
            self._save_turn_cache(cache_path, cache_key, turns)
            return turns
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

    def _turn_cache_path(
        self,
        source: Path,
        resources: SpeakerRuntimeResources,
    ) -> tuple[Path, str]:
        stat = source.stat()
        threshold = _speaker_cluster_threshold(resources.manifest)
        identity = {
            "schema": _TURN_CACHE_SCHEMA_VERSION,
            "version": SPEAKER_DIARIZATION_VERSION,
            "source_path": os.path.normcase(str(source.resolve())),
            "source_size": int(stat.st_size),
            "source_mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1_000_000_000))),
            "engine_version": str(resources.manifest.get("engine_version") or ""),
            "segmentation_sha256": str(
                ((resources.manifest.get("files") or {}).get("segmentation_model") or {}).get("sha256") or ""
            ),
            "embedding_sha256": str(
                ((resources.manifest.get("files") or {}).get("embedding_model") or {}).get("sha256") or ""
            ),
            "cluster_threshold": threshold,
            "min_duration_on": 0.0,
            "min_duration_off": 0.0,
        }
        cache_key = hashlib.sha256(
            json.dumps(identity, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        return self.cache_dir / f"{cache_key}.speaker-turns.json", cache_key

    @staticmethod
    def _load_turn_cache(path: Path, cache_key: str) -> list[SpeakerTurn] | None:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(payload, dict)
                or payload.get("schema_version") != _TURN_CACHE_SCHEMA_VERSION
                or payload.get("cache_key") != cache_key
                or not isinstance(payload.get("turns"), list)
            ):
                return None
            turns = [
                SpeakerTurn(float(item[0]), float(item[1]), int(item[2]))
                for item in payload["turns"]
                if isinstance(item, list) and len(item) == 3 and float(item[1]) > float(item[0])
            ]
            return sorted(turns, key=lambda item: (item.start, item.end, item.speaker)) or None
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None

    @staticmethod
    def _save_turn_cache(path: Path, cache_key: str, turns: Sequence[SpeakerTurn]) -> None:
        payload = {
            "schema_version": _TURN_CACHE_SCHEMA_VERSION,
            "cache_key": cache_key,
            "version": SPEAKER_DIARIZATION_VERSION,
            "turns": [[item.start, item.end, item.speaker] for item in turns],
        }
        temp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temp_path.write_text(
            json.dumps(payload, ensure_ascii=True, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(temp_path, path)

    def _extract_pcm(self, source: Path, target: Path) -> None:
        command = [
            str(self.ffmpeg_path),
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-y",
            "-i",
            str(source),
        ]
        command.extend([
            "-vn",
            "-map_metadata",
            "-1",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(target),
        ])
        result = subprocess.run(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_seconds,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0 or not target.is_file() or target.stat().st_size <= 44:
            detail = str(result.stderr or "").strip()[:240]
            raise SpeakerDiarizationContractError(f"本地说话人音频抽取失败：{detail}")

    def _run_sherpa(
        self,
        resources: SpeakerRuntimeResources,
        wav_path: Path,
    ) -> tuple[list[SpeakerTurn], str]:
        threshold = _speaker_cluster_threshold(resources.manifest)
        work_dir = wav_path.parent
        segmentation_model = self._stage_ascii_runtime_file(
            resources,
            "segmentation_model",
            resources.segmentation_model,
            work_dir / "segmentation.onnx",
        )
        embedding_model = self._stage_ascii_runtime_file(
            resources,
            "embedding_model",
            resources.embedding_model,
            work_dir / "embedding.onnx",
        )
        cpu_threads = _speaker_cpu_threads()
        command = [
            str(resources.executable),
            "--clustering.num-clusters=-1",
            f"--clustering.cluster-threshold={threshold:.3f}",
            "--segmentation.provider=cpu",
            f"--segmentation.num-threads={cpu_threads}",
            f"--segmentation.pyannote-model={segmentation_model.name}",
            "--embedding.provider=cpu",
            f"--embedding.num-threads={cpu_threads}",
            f"--embedding.model={embedding_model.name}",
            "--min-duration-on=0",
            "--min-duration-off=0",
            wav_path.name,
        ]
        environment = os.environ.copy()
        environment["PATH"] = str(resources.executable.parent) + os.pathsep + environment.get("PATH", "")
        for proxy_key in (
            "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"
        ):
            environment.pop(proxy_key, None)
        environment["NO_PROXY"] = "*"
        environment["HF_HUB_OFFLINE"] = "1"
        environment["TRANSFORMERS_OFFLINE"] = "1"
        result = subprocess.run(
            command,
            cwd=str(work_dir),
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=self.timeout_seconds,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        output = "\n".join(part for part in (result.stdout, result.stderr) if part)
        if result.returncode != 0:
            raise SpeakerDiarizationContractError(
                f"Sherpa 本地说话人分离失败（{result.returncode}）：{output[-400:]}"
            )
        return parse_sherpa_speaker_turns(output), output

    @staticmethod
    def _stage_ascii_runtime_file(
        resources: SpeakerRuntimeResources,
        manifest_key: str,
        source: Path,
        target: Path,
    ) -> Path:
        spec = (resources.manifest.get("files") or {}).get(manifest_key) or {}
        expected_size = int(spec.get("size", 0) or 0)
        expected_hash = str(spec.get("sha256") or "").strip().lower()
        if not target.exists():
            try:
                os.link(source, target)
            except OSError:
                shutil.copy2(source, target)
        if (
            not target.is_file()
            or target.stat().st_size != expected_size
            or _sha256(target).lower() != expected_hash
        ):
            raise SpeakerDiarizationContractError(
                f"本地说话人资源任务副本校验失败：{manifest_key}"
            )
        try:
            target.name.encode("ascii")
        except UnicodeEncodeError as error:
            raise SpeakerDiarizationContractError("说话人原生运行参数必须使用 ASCII 文件名。") from error
        return target

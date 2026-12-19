"""Measured, non-identifying voice comparisons for one bounded video reel."""

from __future__ import annotations

import os
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any


_EMBEDDING_SESSION_LOCK = threading.Lock()
_EMBEDDING_SESSION_CACHE: dict[tuple[str, str], Any] = {}


def _is_real_ort_session(session: Any) -> bool:
    return type(session).__module__.startswith("onnxruntime")


def _get_embedding_session(resources: Any) -> Any:
    import onnxruntime as ort

    model_path = os.path.normcase(os.path.abspath(str(resources.embedding_model)))
    model_sha256 = str(
        ((resources.manifest.get("files") or {}).get("embedding_model") or {}).get("sha256") or ""
    )
    key = (model_path, model_sha256)
    with _EMBEDDING_SESSION_LOCK:
        session = _EMBEDDING_SESSION_CACHE.get(key)
        if session is not None:
            return session
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        # Deliberate portable CPU inference for the bounded reel.
        session = ort.InferenceSession(
            str(resources.embedding_model),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        if len(_EMBEDDING_SESSION_CACHE) >= 4:
            _EMBEDDING_SESSION_CACHE.pop(next(iter(_EMBEDDING_SESSION_CACHE)))
        _EMBEDDING_SESSION_CACHE[key] = session
        return session


def _resolve_reference_vector(
    reference: dict[str, Any],
    anchor_audio: Any,
    start: float,
    end: float,
    session: Any,
) -> Any | None:
    if not _is_real_ort_session(session):
        return _embed_audio_clip(anchor_audio, start, end, session)
    cache_meta = (
        id(session),
        int(len(anchor_audio)),
        max(0, round(float(start) * 16000)),
        min(int(len(anchor_audio)), round(float(end) * 16000)),
    )
    cached = reference.get("_cached_embedding")
    if isinstance(cached, tuple) and len(cached) == 2 and cached[0] == cache_meta:
        return cached[1]
    vector = _embed_audio_clip(anchor_audio, start, end, session)
    reference["_cached_embedding"] = (cache_meta, vector)
    return vector


def detect_row_audio_boundaries(
    waveform: Any,
    rows: list[dict[str, Any]],
    *,
    sample_rate: int = 16000,
) -> list[dict[str, Any]]:
    """Expose strong within-row acoustic valleys as review evidence.

    This is a boundary cue only.  It never assigns a speaker or creates
    subtitle parts.  The identity model must still confirm a real turn from
    the supplied audio and continuous video.  The cue follows the same
    overlap-first principle used by WhisperX word/speaker alignment, while
    remaining independent of subtitle wording.
    """

    import numpy as np

    audio = np.asarray(waveform, dtype=np.float32)
    if audio.ndim != 1 or not np.isfinite(audio).all() or not len(audio):
        return []
    frame = max(1, round(sample_rate * 0.02))
    hop = max(1, round(sample_rate * 0.01))
    if len(audio) < frame * 8:
        return []
    squared = audio * audio
    energies = np.sqrt(
        np.convolve(squared, np.ones(frame, dtype=np.float32) / frame, mode="valid")
    )
    centers = np.arange(0, len(energies), hop, dtype=np.int64)
    values = energies[centers]
    result: list[dict[str, Any]] = []
    for row in rows:
        row_id = str(row.get("rowId") or "").strip()
        try:
            start = float(row.get("reelStart"))
            end = float(row.get("reelEnd"))
        except (TypeError, ValueError):
            continue
        if not row_id or not np.isfinite([start, end]).all() or end - start < 0.45:
            continue
        left_bound = int(max(0.0, start + 0.16) * sample_rate)
        right_bound = int(min(len(audio) / sample_rate, end - 0.16) * sample_rate)
        if right_bound <= left_bound:
            continue
        candidate_indices = [
            int(index)
            for index, center in enumerate(centers)
            if left_bound <= center < right_bound
        ]
        if not candidate_indices:
            continue
        row_values = values[candidate_indices]
        baseline = float(np.median(row_values))
        best: tuple[float, int] | None = None
        for position, index in enumerate(candidate_indices):
            center_value = float(values[index])
            left_values = values[candidate_indices[max(0, position - 10):position]]
            right_values = values[candidate_indices[position + 1:position + 11]]
            if len(left_values) < 4 or len(right_values) < 4:
                continue
            left = float(np.median(left_values))
            right = float(np.median(right_values))
            if center_value <= 1e-7 or baseline <= 1e-7:
                continue
            # A short acoustic valley must be materially below both adjacent
            # speech regions and leave enough audio on either side to be a
            # plausible utterance boundary.
            score = min(left, right) / center_value
            if center_value > baseline * 0.9 or score < 1.18:
                continue
            boundary = float(centers[index] + frame / 2) / sample_rate
            if boundary - start < 0.18 or end - boundary < 0.18:
                continue
            candidate = (score, index)
            if best is None or candidate[0] > best[0]:
                best = candidate
        if best is None:
            continue
        index = best[1]
        boundary = float(centers[index] + frame / 2) / sample_rate
        result.append(
            {
                "rowId": row_id,
                "boundarySeconds": round(boundary, 3),
                "rowStart": round(start, 3),
                "rowEnd": round(end, 3),
                "confidence": "candidate",
                "basis": "audio_energy_valley",
            }
        )
    return result


def compare_row_voices(audio: Any, rows: list[dict[str, Any]], session: Any) -> list[dict[str, Any]]:
    import numpy as np
    from subtitle_speaker_directml import _fbank

    waveform = np.asarray(audio, dtype=np.float32)
    if waveform.ndim != 1 or not np.isfinite(waveform).all():
        raise ValueError("声音对照收到无效音频")
    vectors: list[Any] = []
    measured: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        row_id = str(row["rowId"])
        start, end = float(row["reelStart"]), float(row["reelEnd"])
        if row_id in seen or not np.isfinite([start, end]).all() or start < 0 or end <= start:
            raise ValueError("声音对照的字幕时间无效")
        seen.add(row_id)
        clip = waveform[round(start * 16000):round(end * 16000)]
        if round(end * 16000) > len(waveform) + 1600:
            raise ValueError("声音对照的字幕时间超出证据片段")
        if len(clip) < 4000 or float(np.max(np.abs(clip))) < 1e-7:
            continue  # Too short or digitally silent: no measured voice evidence.
        vector = np.asarray(session.run(None, {session.get_inputs()[0].name: _fbank(clip)[None]})[0][0], dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if vector.ndim != 1 or not np.isfinite(vector).all() or norm <= 1e-8:
            raise ValueError("声音对照模型未返回有效结果")
        vectors.append(vector / norm)
        measured.append({"id": row_id, "seconds": round(len(clip) / 16000, 3)})
    if not vectors:
        return []
    similarities = np.stack(vectors) @ np.stack(vectors).T
    for index, item in enumerate(measured):
        neighbors = sorted(
            (other for other in range(len(measured)) if other != index),
            key=lambda other: (-float(similarities[index, other]), measured[other]["id"]),
        )[:3]
        item["nearest"] = [
            {"id": measured[other]["id"], "cosine": round(float(similarities[index, other]), 4)}
            for other in neighbors
        ]
    return measured


def _embed_audio_clip(audio: Any, start: float, end: float, session: Any) -> Any | None:
    """Embed one measured speaker turn, preserving very short utterances."""

    import numpy as np
    from subtitle_speaker_directml import _fbank

    waveform = np.asarray(audio, dtype=np.float32)
    left = max(0, round(float(start) * 16000))
    right = min(len(waveform), round(float(end) * 16000))
    if right <= left:
        return None
    clip = waveform[left:right]
    # CAMPPlus accepts padded short clips; rejecting everything below 250 ms
    # made short replies disappear from the old row-level pass.
    if len(clip) < 1600 or float(np.max(np.abs(clip))) < 1e-7:
        return None
    vector = np.asarray(
        session.run(None, {session.get_inputs()[0].name: _fbank(clip)[None]})[0][0],
        dtype=np.float32,
    )
    norm = float(np.linalg.norm(vector))
    if vector.ndim != 1 or not np.isfinite(vector).all() or norm <= 1e-8:
        raise ValueError("声音对照模型未返回有效结果")
    return vector / norm


def annotate_nested_overlap_diagnostics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Annotate diarizer geometry that cannot prove sequential speaker turns."""

    for row in rows:
        segments = row.get("segments") or []
        overlap_diagnostics: list[dict[str, Any]] = []
        for left_index, left in enumerate(segments):
            for right in segments[left_index + 1:]:
                left_start = float(left.get("start") or 0.0)
                left_end = float(left.get("end") or 0.0)
                right_start = float(right.get("start") or 0.0)
                right_end = float(right.get("end") or 0.0)
                overlap_start = max(left_start, right_start)
                overlap_end = min(left_end, right_end)
                overlap = overlap_end - overlap_start
                if overlap <= 0:
                    continue
                left_seconds = max(0.0, left_end - left_start)
                right_seconds = max(0.0, right_end - right_start)
                shorter = min(left_seconds, right_seconds)
                longer = max(left_seconds, right_seconds)
                if shorter <= 0 or longer <= 0:
                    continue
                contained = overlap >= shorter * 0.92
                short_segment = shorter <= 0.45
                if contained and short_segment:
                    short_item, long_item = (
                        (left, right) if left_seconds <= right_seconds else (right, left)
                    )
                    overlap_diagnostics.append(
                        {
                            "type": "nested_short_overlap",
                            "shortId": str(short_item.get("id") or ""),
                            "longId": str(long_item.get("id") or ""),
                            "shortTrackId": str(short_item.get("trackId") or ""),
                            "longTrackId": str(long_item.get("trackId") or ""),
                            "overlapSeconds": round(overlap, 3),
                            "shortCoverage": round(overlap / shorter, 3),
                            "sequentialBoundary": False,
                        }
                    )
        if overlap_diagnostics:
            row["overlapDiagnostics"] = overlap_diagnostics
    return rows


def compare_turn_voices(
    audio: Any,
    rows: list[dict[str, Any]],
    turns: list[Any],
    session: Any,
) -> list[dict[str, Any]]:
    """Compare each subtitle row's actual diarized voice turns.

    Turn boundaries come from the bundled Sherpa/pyannote diarizer. This
    function only measures similarity; it never assigns a character name.
    """

    import numpy as np

    waveform = np.asarray(audio, dtype=np.float32)
    if waveform.ndim != 1 or not np.isfinite(waveform).all():
        raise ValueError("声音对照收到无效音频")
    measured: list[dict[str, Any]] = []
    vectors: list[Any] = []
    seen: set[str] = set()
    for row in rows:
        row_id = str(row.get("rowId") or "")
        start = float(row.get("reelStart"))
        end = float(row.get("reelEnd"))
        if not row_id or row_id in seen or not np.isfinite([start, end]).all() or start < 0 or end <= start:
            raise ValueError("声音对照的字幕时间无效")
        seen.add(row_id)
        for turn_index, turn in enumerate(turns):
            turn_start = float(getattr(turn, "start", 0.0))
            turn_end = float(getattr(turn, "end", 0.0))
            overlap_start = max(start, turn_start)
            overlap_end = min(end, turn_end)
            if overlap_end <= overlap_start:
                continue
            vector = _embed_audio_clip(waveform, overlap_start, overlap_end, session)
            if vector is None:
                continue
            measured.append(
                {
                    "id": f"{row_id}:p{sum(1 for item in measured if item['rowId'] == row_id) + 1}",
                    "rowId": row_id,
                    "trackId": f"SPEAKER_{int(getattr(turn, 'speaker', turn_index)):02d}",
                    "start": round(overlap_start, 3),
                    "end": round(overlap_end, 3),
                    "seconds": round(overlap_end - overlap_start, 3),
                    "_vector": vector,
                }
            )
            vectors.append(vector)
    if not vectors:
        return []

    similarity = np.stack(vectors) @ np.stack(vectors).T
    for index, item in enumerate(measured):
        nearest = sorted(
            (
                other for other in range(len(measured))
                if other != index and measured[other]["rowId"] != item["rowId"]
            ),
            key=lambda other: (-float(similarity[index, other]), measured[other]["id"]),
        )[:3]
        item["nearest"] = [
            {
                "id": measured[other]["id"],
                "rowId": measured[other]["rowId"],
                "trackId": measured[other]["trackId"],
                "cosine": round(float(similarity[index, other]), 4),
            }
            for other in nearest
        ]

    by_row: dict[str, dict[str, Any]] = {}
    for item in measured:
        row = by_row.setdefault(
            str(item["rowId"]),
            {"id": str(item["rowId"]), "seconds": 0.0, "segments": []},
        )
        row["seconds"] = round(float(row["seconds"]) + float(item["seconds"]), 3)
        row["segments"].append(
            {
                key: value
                for key, value in item.items()
                if key not in {"_vector"}
            }
        )
    annotate_nested_overlap_diagnostics(list(by_row.values()))
    for row in by_row.values():
        nearest_by_row: dict[str, float] = {}
        for segment in row["segments"]:
            for neighbor in segment.get("nearest") or []:
                neighbor_row = str(neighbor["rowId"])
                nearest_by_row[neighbor_row] = max(
                    nearest_by_row.get(neighbor_row, -1.0),
                    float(neighbor["cosine"]),
                )
        row["nearest"] = [
            {"id": row_id, "cosine": round(value, 4)}
            for row_id, value in sorted(
                nearest_by_row.items(),
                key=lambda pair: (-pair[1], pair[0]),
            )[:3]
        ]
    return [by_row[row_id] for row_id in sorted(by_row)]


def compare_external_voice_references(
    audio: Any,
    rows: list[dict[str, Any]],
    references: list[dict[str, Any]],
    reference_audio: Any,
    session: Any,
    boundaries: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Compare current reel voices with confirmed single-speaker anchors.

    The diarizer is intentionally allowed to miss very short replies.  In
    that case a row-level embedding can still be compared with a voice anchor
    from an earlier reel.  This function only returns measured similarities;
    it never turns a similarity into a character name.
    """

    import numpy as np

    current_audio = np.asarray(audio, dtype=np.float32)
    anchor_audio = np.asarray(reference_audio, dtype=np.float32)
    if (
        current_audio.ndim != 1
        or anchor_audio.ndim != 1
        or not np.isfinite(current_audio).all()
        or not np.isfinite(anchor_audio).all()
    ):
        raise ValueError("跨卷声音对照收到无效音频")
    clean_refs: list[dict[str, Any]] = []
    for reference in references or []:
        if not isinstance(reference, dict):
            continue
        try:
            start = float(reference["start"])
            end = float(reference["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if start < 0 or end <= start or end * 16000 > len(anchor_audio) + 1600:
            continue
        role = str(reference.get("role") or "").strip()
        if not role:
            continue
        vector = _resolve_reference_vector(reference, anchor_audio, start, end, session)
        if vector is not None:
            clean_refs.append({"role": role, "rowId": str(reference.get("rowId") or ""), "vector": vector})
    if not clean_refs:
        return []
    result: list[dict[str, Any]] = []
    for row in rows or []:
        row_id = str(row.get("rowId") or "").strip()
        try:
            start = float(row["reelStart"])
            end = float(row["reelEnd"])
        except (KeyError, TypeError, ValueError):
            continue
        intervals = [(start, end)]
        for boundary in boundaries or []:
            if str(boundary.get("rowId") or "") != row_id:
                continue
            try:
                cut = float(boundary["boundarySeconds"])
            except (KeyError, TypeError, ValueError):
                continue
            if start + 0.18 < cut < end - 0.18:
                intervals = [(start, cut), (cut, end)]
                break
        interval_results = []
        for interval_start, interval_end in intervals:
            vector = _embed_audio_clip(current_audio, interval_start, interval_end, session)
            if vector is None:
                interval_results.append({"start": round(interval_start, 3), "end": round(interval_end, 3), "nearest": []})
                continue
            scores = []
            for reference in clean_refs:
                scores.append({
                    "role": reference["role"],
                    "rowId": reference["rowId"],
                    "cosine": round(float(np.dot(vector, reference["vector"])), 4),
                })
            scores.sort(key=lambda item: (-item["cosine"], item["role"], item["rowId"]))
            interval_results.append({
                "start": round(interval_start, 3),
                "end": round(interval_end, 3),
                "nearest": scores,
            })
        result.append({"rowId": row_id, "nearest": interval_results[0]["nearest"] if len(interval_results) == 1 else [], "segments": interval_results})
    return result


def compare_voice_segments_against_references(
    audio: Any,
    segments: list[dict[str, Any]],
    references: list[dict[str, Any]],
    reference_audio: Any,
    session: Any,
) -> list[dict[str, Any]]:
    """Score source intervals against the complete voice-anchor bank.

    Native-video groups are processed in time order, so a later, stronger
    single-speaker anchor was historically unavailable to an earlier short
    reply. This helper only returns measurements; the caller decides whether
    the score is strong enough to change a role. Segment coordinates are
    source-audio coordinates, allowing one final pass across all reels.
    """

    import numpy as np

    current_audio = np.asarray(audio, dtype=np.float32)
    anchor_audio = np.asarray(reference_audio, dtype=np.float32)
    if (
        current_audio.ndim != 1
        or anchor_audio.ndim != 1
        or not np.isfinite(current_audio).all()
        or not np.isfinite(anchor_audio).all()
    ):
        raise ValueError("全局声音复核收到无效音频")

    clean_refs: list[dict[str, Any]] = []
    for reference in references or []:
        if not isinstance(reference, dict):
            continue
        try:
            start = float(reference["start"])
            end = float(reference["end"])
        except (KeyError, TypeError, ValueError):
            continue
        role = str(reference.get("role") or "").strip()
        if not role or start < 0 or end <= start or end * 16000 > len(anchor_audio) + 1600:
            continue
        vector = _resolve_reference_vector(reference, anchor_audio, start, end, session)
        if vector is not None:
            clean_refs.append({"role": role, "rowId": str(reference.get("rowId") or ""), "vector": vector})
    if not clean_refs:
        return []

    result: list[dict[str, Any]] = []
    for segment in segments or []:
        if not isinstance(segment, dict):
            continue
        try:
            start = float(segment["start"])
            end = float(segment["end"])
        except (KeyError, TypeError, ValueError):
            continue
        vector = _embed_audio_clip(current_audio, start, end, session)
        if vector is None:
            continue
        scores = [
            {
                "role": reference["role"],
                "rowId": reference["rowId"],
                "cosine": round(float(np.dot(vector, reference["vector"])), 4),
            }
            for reference in clean_refs
        ]
        scores.sort(key=lambda item: (-item["cosine"], item["role"], item["rowId"]))
        result.append(
            {
                "segmentId": str(segment.get("segmentId") or segment.get("id") or ""),
                "rowId": str(segment.get("rowId") or ""),
                "start": round(start, 3),
                "end": round(end, 3),
                "nearest": scores[:5],
            }
        )
    return result


def prepare_native_reel_voice_local(
    reel_path: Path,
    group: dict[str, Any],
    *,
    ffmpeg_path: Path,
) -> dict[str, Any]:
    """Run reel-local audio decode, speaker diarization, and turn embeddings."""
    import numpy as np
    from shuying_app.features.video_copywriting.media_speaker_tracks_local_runtime import (
        LocalSpeakerDiarizationEngine,
        discover_speaker_runtime,
    )

    started = time.monotonic()
    resources = discover_speaker_runtime()
    decoded = subprocess.run(
        [str(ffmpeg_path), "-v", "error", "-i", str(reel_path), "-vn", "-ar", "16000", "-ac", "1", "-f", "f32le", "pipe:1"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if decoded.returncode != 0 or not decoded.stdout or len(decoded.stdout) % 4:
        raise RuntimeError("人物标注的声音对照读取失败，已保留提取的字幕")
    session = _get_embedding_session(resources)
    parent_dir = reel_path.parent if isinstance(reel_path, Path) and reel_path.parent.is_dir() else None
    temp_kwargs: dict[str, Any] = {"prefix": "subtitle-native-voice-turns-"}
    if parent_dir is not None:
        temp_kwargs["dir"] = str(parent_dir)
    with tempfile.TemporaryDirectory(**temp_kwargs) as cache_dir:
        engine = LocalSpeakerDiarizationEngine(Path(cache_dir), Path(ffmpeg_path), timeout_seconds=180)
        turns = engine.diarize_turns(reel_path)
    audio = np.frombuffer(decoded.stdout, dtype=np.float32)
    rows = compare_turn_voices(
        audio,
        group.get("rows") or [],
        turns,
        session,
    )
    boundaries = detect_row_audio_boundaries(audio, group.get("rows") or [])
    return {
        "resources": resources,
        "session": session,
        "audio": audio,
        "turns": turns,
        "rows": rows,
        "boundaries": boundaries,
        "localElapsedSeconds": time.monotonic() - started,
    }


def build_native_voice_evidence(
    reel_path: Path,
    group: dict[str, Any],
    *,
    ffmpeg_path: Path,
    external_references: list[dict[str, Any]] | None = None,
    reference_audio: Any | None = None,
    precomputed_local: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Measure diarized within-row voices before the identity request."""
    started = time.monotonic()
    local_data = (
        precomputed_local
        if isinstance(precomputed_local, dict)
        else prepare_native_reel_voice_local(reel_path, group, ffmpeg_path=ffmpeg_path)
    )
    resources = local_data["resources"]
    session = local_data["session"]
    audio = local_data["audio"]
    turns = local_data["turns"]
    rows = local_data["rows"]
    boundaries = local_data["boundaries"]
    prior_elapsed = float(local_data.get("localElapsedSeconds") or 0.0) if isinstance(precomputed_local, dict) else 0.0
    external_voice_references = compare_external_voice_references(
        audio,
        group.get("rows") or [],
        external_references or [],
        reference_audio,
        session,
        boundaries=boundaries,
    ) if external_references and reference_audio is not None else []
    return {
        "version": "subtitle-native-voice-comparison-v2",
        "model": "3dspeaker-campplus-zh-en",
        "diarizer": "sherpa-onnx-pyannote-segmentation-3.0",
        "modelSha256": resources.manifest["files"]["embedding_model"]["sha256"],
        "executionDevice": "cpu",
        "rowCount": len(rows),
        "turnCount": len(turns),
        "rows": rows,
        "audioBoundaries": boundaries,
        "externalVoiceReferences": external_voice_references,
        "elapsedSeconds": round(prior_elapsed + (time.monotonic() - started), 3),
        "roleAssignments": 0,
    }

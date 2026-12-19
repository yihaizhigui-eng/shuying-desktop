# -*- coding: utf-8 -*-
"""Full-frame shot detection and lossless shot-keyframe coverage planning."""

from __future__ import annotations

import math
import time
from collections import Counter


class ShotKeyframeCoverageError(RuntimeError):
    """Raised when complete local visual coverage cannot be proved."""


class ShotKeyframeCoverageCancelled(ShotKeyframeCoverageError):
    """Raised when the active recognition task changes during the full scan."""


def build_shot_keyframe_coverage(owner, video_path, duration, task_id=None):
    """Scan every decoded frame and plan ordered keyframes for every detected shot."""

    scan = scan_full_video_shot_motion(owner, video_path, duration, task_id=task_id)
    plan = plan_shot_keyframe_coverage(
        scan["frame_metrics"],
        scan["cut_frame_indices"],
        fps=scan["fps"],
        duration=scan["duration"],
    )
    plan["scan"] = {
        key: value
        for key, value in scan.items()
        if key not in {"frame_metrics", "cut_frame_indices"}
    }
    plan["audit"].update(
        {
            "all_frames_scanned": True,
            "decoded_frame_total": len(scan["frame_metrics"]),
            "frame_skip": 0,
            "decode_route": scan.get("decode_route", ""),
            "hardware_independent_selection": True,
            "resource_scaling": "batch_only",
        }
    )
    return plan


def scan_full_video_shot_motion(owner, video_path, duration, task_id=None):
    """Run PySceneDetect content scoring over every decoded frame without frame skipping."""

    try:
        import cv2
        from scenedetect import StatsManager, open_video
        from scenedetect.detectors import ContentDetector
    except Exception as error:
        raise ShotKeyframeCoverageError(
            f"PySceneDetect/OpenCV runtime unavailable for complete shot coverage: {error}"
        ) from error

    video = None
    raw_capture = None
    decode_route = "PySceneDetect CPU/OpenCV"
    frame_metrics = []
    hard_cut_frames = []
    last_frame_index = None
    scan_started = time.monotonic()
    last_progress = 0.0

    try:
        opener = getattr(owner, "open_video_copywriting_scenedetect_stream", None)
        if callable(opener):
            opened = opener(video_path, fps=0.0)
            if isinstance(opened, tuple):
                video = opened[0]
                if len(opened) > 1:
                    decode_route = str(opened[1] or decode_route)
                if len(opened) > 2:
                    raw_capture = opened[2]
            else:
                video = opened
        else:
            video = open_video(str(video_path), backend="opencv")
        if video is None:
            raise ShotKeyframeCoverageError("video decoder did not return a readable stream")

        fps = _positive_float(getattr(video, "frame_rate", 0.0), default=0.0)
        if fps <= 0.0:
            media_info = getattr(owner, "video_copywriting_media_info", {}) or {}
            fps = _positive_float(media_info.get("fps"), default=0.0)
        if fps <= 0.0:
            raise ShotKeyframeCoverageError("video frame rate is unavailable")

        stats = StatsManager()
        min_scene_frames = max(1, int(round(fps * 0.18)))
        detector = ContentDetector(threshold=27.0, min_scene_len=min_scene_frames)
        detector.stats_manager = stats
        stats.register_metrics(detector.get_metrics())

        _emit_progress(
            owner,
            "Full-frame shot scan started | frame_skip=0 | content and motion scoring enabled",
            task_id,
            force=True,
        )
        while True:
            if _task_cancelled(owner, task_id):
                raise ShotKeyframeCoverageCancelled("shot coverage scan cancelled")
            frame = video.read()
            if frame is False or frame is None:
                break
            position = getattr(video, "position", None)
            if position is None:
                raise ShotKeyframeCoverageError("decoder omitted the current frame position")
            frame_index = int(getattr(position, "frame_num", len(frame_metrics)))
            timestamp = _positive_float(getattr(position, "seconds", 0.0), default=frame_index / fps)
            if last_frame_index is not None and frame_index != last_frame_index + 1:
                raise ShotKeyframeCoverageError(
                    f"decoder frame sequence is incomplete: {last_frame_index} -> {frame_index}"
                )
            last_frame_index = frame_index

            analysis_frame = _resize_for_content_scoring(cv2, frame)
            cuts = detector.process_frame(position, analysis_frame)
            score_value = stats.get_metrics(position, ("content_val",))[0]
            score = max(_positive_float(score_value, default=0.0), 0.0)
            frame_metrics.append(
                {
                    "frame_index": frame_index,
                    "time": timestamp,
                    "content_score": score,
                }
            )
            hard_cut_frames.extend(int(getattr(cut, "frame_num", frame_index)) for cut in cuts)

            now = time.monotonic()
            if now - last_progress >= 2.0:
                last_progress = now
                known_duration = max(_positive_float(duration, default=0.0), 0.0)
                ratio = min(timestamp / known_duration, 1.0) if known_duration > 0.0 else 0.0
                _emit_progress(
                    owner,
                    f"Full-frame shot scan {ratio:.1%} | decoded {len(frame_metrics)} frames | skipped 0",
                    task_id,
                )
    except ShotKeyframeCoverageError:
        raise
    except Exception as error:
        raise ShotKeyframeCoverageError(f"full-frame shot scan failed: {error}") from error
    finally:
        try:
            if video is not None and hasattr(video, "release"):
                video.release()
            elif video is not None:
                capture = getattr(video, "capture", None)
                if capture is not None and hasattr(capture, "release"):
                    capture.release()
        except Exception:
            pass
        try:
            if raw_capture is not None and raw_capture is not video:
                raw_capture.release()
        except Exception:
            pass

    if not frame_metrics:
        raise ShotKeyframeCoverageError("full-frame shot scan decoded zero frames")

    adaptive_cut_frames = _adaptive_cut_frame_indices(
        frame_metrics,
        min_scene_frames=max(1, int(round(fps * 0.18))),
    )
    min_scene_frames = max(1, int(round(fps * 0.18)))
    cut_frame_indices = _coalesce_cut_frame_indices(
        [*hard_cut_frames, *adaptive_cut_frames],
        first_frame=int(frame_metrics[0]["frame_index"]),
        last_frame=int(frame_metrics[-1]["frame_index"]),
        min_scene_frames=min_scene_frames,
    )
    actual_duration = max(
        _positive_float(duration, default=0.0),
        float(frame_metrics[-1]["time"]) + (1.0 / fps),
    )
    elapsed = max(time.monotonic() - scan_started, 0.0)
    _emit_progress(
        owner,
        (
            f"Full-frame shot scan complete | decoded {len(frame_metrics)} frames | "
            f"cuts {len(cut_frame_indices)} | elapsed {elapsed:.1f}s"
        ),
        task_id,
        force=True,
    )
    return {
        "frame_metrics": frame_metrics,
        "cut_frame_indices": cut_frame_indices,
        "fps": fps,
        "duration": actual_duration,
        "decode_route": decode_route,
        "scan_seconds": round(elapsed, 3),
        "hard_cut_total": len(set(hard_cut_frames)),
        "adaptive_cut_total": len(set(adaptive_cut_frames)),
    }


def plan_shot_keyframe_coverage(frame_metrics, cut_frame_indices, *, fps, duration=None):
    """Select complete, uncapped keyframe coverage from full-frame motion metrics."""

    metrics = _normalize_frame_metrics(frame_metrics, fps=fps)
    if not metrics:
        raise ShotKeyframeCoverageError("shot coverage planner received no frame metrics")
    fps = _positive_float(fps, default=0.0)
    if fps <= 0.0:
        raise ShotKeyframeCoverageError("shot coverage planner requires a positive frame rate")

    cut_set = {int(value) for value in cut_frame_indices or ()}
    shots = []
    current = []
    for metric in metrics:
        if current and int(metric["frame_index"]) in cut_set:
            shots.append(current)
            current = []
        current.append(metric)
    if current:
        shots.append(current)

    points = []
    shot_audits = []
    reason_counts = Counter()
    for shot_index, shot_metrics in enumerate(shots, 1):
        selected = _select_shot_keyframes(shot_metrics, shot_index=shot_index, fps=fps)
        if not selected:
            raise ShotKeyframeCoverageError(f"shot {shot_index} has no selected keyframe")
        points.extend(selected)
        shot_reasons = Counter()
        for point in selected:
            for reason in point["selection_reasons"]:
                reason_counts[reason] += 1
                shot_reasons[reason] += 1
        required = {"shot_start", "shot_middle", "shot_end", "action_peak"}
        present = set(shot_reasons)
        if not required.issubset(present):
            missing = ", ".join(sorted(required - present))
            raise ShotKeyframeCoverageError(f"shot {shot_index} is missing required selections: {missing}")
        shot_audits.append(
            {
                "shot_index": shot_index,
                "start_frame": int(shot_metrics[0]["frame_index"]),
                "end_frame": int(shot_metrics[-1]["frame_index"]),
                "start_time": round(float(shot_metrics[0]["time"]), 6),
                "end_time": round(float(shot_metrics[-1]["time"]), 6),
                "frame_total": len(shot_metrics),
                "selected_frame_total": len(selected),
                "selection_reasons": dict(sorted(shot_reasons.items())),
            }
        )

    points.sort(key=lambda item: (float(item["time"]), int(item["frame_index"])))
    shot_total = len(shots)
    covered_shots = {int(point["shot_index"]) for point in points}
    max_visual_gap = _max_visual_gap(points)
    actual_duration = max(
        _positive_float(duration, default=0.0),
        float(metrics[-1]["time"]) + (1.0 / fps),
    )
    audit = {
        "status": "success" if len(covered_shots) == shot_total else "failed",
        "shot_total": shot_total,
        "shot_covered": len(covered_shots),
        "shot_coverage_ratio": round(len(covered_shots) / max(shot_total, 1), 6),
        "max_visual_gap": round(max_visual_gap, 6),
        "selection_reasons": dict(sorted(reason_counts.items())),
        "selected_frame_total": len(points),
        "scanned_frame_total": len(metrics),
        "duration": round(actual_duration, 6),
        "fixed_bucket_frame_cap": None,
        "hardware_independent_selection": True,
        "resource_scaling": "batch_only",
    }
    if audit["shot_coverage_ratio"] != 1.0:
        raise ShotKeyframeCoverageError(
            f"shot coverage is incomplete: {audit['shot_covered']}/{audit['shot_total']}"
        )
    return {"points": points, "shots": shot_audits, "audit": audit, "fps": fps}


def partition_keyframe_points(plan, bucket_ranges):
    """Assign every selected frame to exactly one batch bucket without dropping any."""

    points = list((plan or {}).get("points") or [])
    ranges = [
        (max(float(start or 0.0), 0.0), max(float(end or start or 0.0), float(start or 0.0)))
        for start, end in bucket_ranges or ()
    ]
    if points and not ranges:
        raise ShotKeyframeCoverageError("no batch bucket is available for selected keyframes")
    partitioned = [[] for _range in ranges]
    for point in points:
        timestamp = float(point.get("time", 0.0) or 0.0)
        selected_index = None
        for index, (start, end) in enumerate(ranges):
            is_last = index == len(ranges) - 1
            if timestamp >= start - 1e-6 and (timestamp < end - 1e-6 or (is_last and timestamp <= end + 1e-6)):
                selected_index = index
                break
        if selected_index is None:
            selected_index = min(
                range(len(ranges)),
                key=lambda index: _interval_distance(timestamp, ranges[index]),
            )
        partitioned[selected_index].append(dict(point))
    assigned = sum(len(items) for items in partitioned)
    if assigned != len(points):
        raise ShotKeyframeCoverageError(
            f"batch partition dropped selected keyframes: {assigned}/{len(points)}"
        )
    for items in partitioned:
        items.sort(key=lambda item: (float(item["time"]), int(item["frame_index"])))
    return partitioned


def reconcile_extracted_keyframes(frame_infos, planned_points, *, fps):
    """Attach shot metadata to extracted frames and report every missing planned frame."""

    frames = [dict(item) for item in frame_infos or () if isinstance(item, dict)]
    planned = [dict(item) for item in planned_points or () if isinstance(item, dict)]
    tolerance = max(0.002, 0.45 / max(_positive_float(fps, default=1.0), 1.0))
    remaining = set(range(len(planned)))
    reconciled = []
    for frame in frames:
        try:
            timestamp = float(frame.get("time", 0.0) or 0.0)
        except (TypeError, ValueError):
            reconciled.append(frame)
            continue
        candidates = [
            index
            for index in remaining
            if abs(float(planned[index].get("time", 0.0) or 0.0) - timestamp) <= tolerance
        ]
        if not candidates:
            reconciled.append(frame)
            continue
        match_index = min(
            candidates,
            key=lambda index: abs(float(planned[index].get("time", 0.0) or 0.0) - timestamp),
        )
        remaining.remove(match_index)
        point = planned[match_index]
        frame.update(
            {
                "shot_index": int(point["shot_index"]),
                "shot_frame_index": int(point["frame_index"]),
                "shot_keyframe_id": str(point["keyframe_id"]),
                "selection_reasons": list(point["selection_reasons"]),
                "motion_score": float(point.get("motion_score", 0.0) or 0.0),
            }
        )
        reconciled.append(frame)
    missing = [planned[index] for index in sorted(remaining)]
    reconciled.sort(key=lambda item: float(item.get("time", 0.0) or 0.0))
    return reconciled, missing


def audit_extracted_keyframe_coverage(plan, frame_infos):
    """Build final extracted-frame audit; success requires every planned keyframe and shot."""

    expected = {
        str(point.get("keyframe_id")): point
        for point in (plan or {}).get("points") or ()
        if str(point.get("keyframe_id") or "")
    }
    actual = {
        str(frame.get("shot_keyframe_id")): frame
        for frame in frame_infos or ()
        if isinstance(frame, dict) and str(frame.get("shot_keyframe_id") or "")
    }
    missing_ids = sorted(set(expected) - set(actual))
    shot_total = int(((plan or {}).get("audit") or {}).get("shot_total", 0) or 0)
    covered_shots = {
        int(frame.get("shot_index", 0) or 0)
        for frame in actual.values()
        if int(frame.get("shot_index", 0) or 0) > 0
    }
    actual_points = [
        {
            "time": float(frame.get("time", 0.0) or 0.0),
            "frame_index": int(frame.get("shot_frame_index", 0) or 0),
        }
        for frame in actual.values()
    ]
    plan_audit = dict((plan or {}).get("audit") or {})
    audit = {
        **plan_audit,
        "status": "success" if not missing_ids and len(covered_shots) == shot_total else "failed",
        "shot_total": shot_total,
        "shot_covered": len(covered_shots),
        "shot_coverage_ratio": round(len(covered_shots) / max(shot_total, 1), 6),
        "max_visual_gap": round(_max_visual_gap(actual_points), 6),
        "planned_frame_total": len(expected),
        "extracted_frame_total": len(actual),
        "missing_frame_total": len(missing_ids),
        "missing_keyframe_ids": missing_ids[:24],
    }
    return audit


def _select_shot_keyframes(shot_metrics, *, shot_index, fps):
    selected = {}
    count = len(shot_metrics)

    def add(metric, reason, priority):
        frame_index = int(metric["frame_index"])
        entry = selected.setdefault(
            frame_index,
            {
                "frame_index": frame_index,
                "time": float(metric["time"]),
                "motion_score": float(metric.get("content_score", 0.0) or 0.0),
                "selection_reasons": set(),
                "priority": 1,
            },
        )
        entry["selection_reasons"].add(str(reason))
        entry["priority"] = max(int(entry["priority"]), int(priority))

    first = shot_metrics[0]
    middle = shot_metrics[(count - 1) // 2]
    last = shot_metrics[-1]
    action_candidates = shot_metrics[1:] or shot_metrics
    action_peak = max(
        action_candidates,
        key=lambda item: (float(item.get("content_score", 0.0) or 0.0), -int(item["frame_index"])),
    )
    add(first, "shot_start", 5)
    add(middle, "shot_middle", 4)
    add(last, "shot_end", 5)
    add(action_peak, "action_peak", 5)

    shot_seconds = max(float(last["time"]) - float(first["time"]) + (1.0 / fps), 1.0 / fps)
    scores = [float(item.get("content_score", 0.0) or 0.0) for item in action_candidates]
    mean_score = sum(scores) / max(len(scores), 1)
    high_motion = mean_score >= 10.0 or _quantile(scores, 0.90) >= 24.0
    very_short_frames = max(1, int(math.ceil(fps * 0.60)))

    if count <= very_short_frames or shot_seconds <= 0.60:
        for metric in shot_metrics:
            add(metric, "short_cut_dense", 4)
    else:
        if shot_seconds <= 1.50:
            spacing = 0.30
            density_reason = "short_cut_dense"
            density_priority = 4
        elif high_motion:
            spacing = 0.50
            density_reason = "high_motion_dense"
            density_priority = 4
        else:
            spacing = 2.00
            density_reason = "temporal_gap_guard"
            density_priority = 2
        target = float(first["time"]) + spacing
        while target < float(last["time"]) - (0.25 / fps):
            nearest = min(shot_metrics, key=lambda item: abs(float(item["time"]) - target))
            add(nearest, density_reason, density_priority)
            target += spacing

    peak_threshold = max(8.0, _quantile(scores, 0.75))
    last_peak_time = -1e9
    for index in range(1, count - 1):
        metric = shot_metrics[index]
        score = float(metric.get("content_score", 0.0) or 0.0)
        if score < peak_threshold:
            continue
        if score < float(shot_metrics[index - 1].get("content_score", 0.0) or 0.0):
            continue
        if score < float(shot_metrics[index + 1].get("content_score", 0.0) or 0.0):
            continue
        timestamp = float(metric["time"])
        if timestamp - last_peak_time < 0.25:
            continue
        add(metric, "motion_peak", 4)
        last_peak_time = timestamp

    points = []
    for frame_index in sorted(selected):
        item = selected[frame_index]
        reasons = sorted(item.pop("selection_reasons"))
        item.update(
            {
                "shot_index": int(shot_index),
                "keyframe_id": f"shot-{shot_index:06d}-frame-{frame_index:09d}",
                "selection_reasons": reasons,
                "reason": f"shot {shot_index}: " + "+".join(reasons),
            }
        )
        points.append(item)
    return points


def _normalize_frame_metrics(frame_metrics, *, fps):
    fps = _positive_float(fps, default=0.0)
    normalized = []
    seen = set()
    for offset, item in enumerate(frame_metrics or ()):
        if not isinstance(item, dict):
            continue
        frame_index = int(item.get("frame_index", offset) or 0)
        if frame_index in seen:
            continue
        seen.add(frame_index)
        timestamp = _positive_float(
            item.get("time"),
            default=(frame_index / fps if fps > 0.0 else float(offset)),
        )
        normalized.append(
            {
                "frame_index": frame_index,
                "time": timestamp,
                "content_score": max(_positive_float(item.get("content_score"), default=0.0), 0.0),
            }
        )
    normalized.sort(key=lambda item: (int(item["frame_index"]), float(item["time"])))
    return normalized


def _adaptive_cut_frame_indices(frame_metrics, *, window_width=2, min_scene_frames=1):
    scores = [float(item.get("content_score", 0.0) or 0.0) for item in frame_metrics]
    cuts = []
    last_cut = int(frame_metrics[0]["frame_index"]) if frame_metrics else 0
    for index in range(window_width, len(scores) - window_width):
        target_score = scores[index]
        neighbors = scores[index - window_width : index] + scores[index + 1 : index + window_width + 1]
        average_score = sum(neighbors) / max(len(neighbors), 1)
        if average_score < 0.00001:
            adaptive_ratio = 255.0 if target_score >= 15.0 else 0.0
        else:
            adaptive_ratio = min(target_score / average_score, 255.0)
        frame_index = int(frame_metrics[index]["frame_index"])
        if (
            adaptive_ratio >= 3.0
            and target_score >= 15.0
            and frame_index - last_cut >= max(1, int(min_scene_frames))
        ):
            cuts.append(frame_index)
            last_cut = frame_index
    return cuts


def _coalesce_cut_frame_indices(values, *, first_frame, last_frame, min_scene_frames):
    accepted = []
    last_accepted = int(first_frame)
    for value in sorted({int(item) for item in values or ()}):
        if value <= int(first_frame) or value > int(last_frame):
            continue
        if value - last_accepted < max(1, int(min_scene_frames)):
            continue
        accepted.append(value)
        last_accepted = value
    return accepted


def _resize_for_content_scoring(cv2, frame, max_edge=384):
    height, width = frame.shape[:2]
    longest = max(height, width)
    if longest <= max_edge:
        return frame
    scale = float(max_edge) / float(longest)
    return cv2.resize(
        frame,
        (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
        interpolation=cv2.INTER_AREA,
    )


def _max_visual_gap(points):
    times = sorted({round(float(item.get("time", 0.0) or 0.0), 6) for item in points or ()})
    if len(times) < 2:
        return 0.0
    return max(right - left for left, right in zip(times, times[1:]))


def _quantile(values, ratio):
    ordered = sorted(float(value) for value in values or ())
    if not ordered:
        return 0.0
    position = max(0.0, min(float(ratio), 1.0)) * (len(ordered) - 1)
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def _positive_float(value, *, default):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(number):
        return float(default)
    return max(number, 0.0)


def _interval_distance(timestamp, interval):
    start, end = interval
    if start <= timestamp <= end:
        return 0.0
    return min(abs(timestamp - start), abs(timestamp - end))


def _task_cancelled(owner, task_id):
    if task_id is None:
        return False
    return task_id != getattr(owner, "video_copywriting_task_id", task_id)


def _emit_progress(owner, detail, task_id, force=False):
    callback = getattr(owner, "append_video_copywriting_backend_progress", None)
    if not callable(callback):
        return
    try:
        callback(
            "Shot-level visual coverage",
            None,
            str(detail),
            task_id=task_id,
            force=bool(force),
        )
    except Exception:
        pass


__all__ = [
    "ShotKeyframeCoverageCancelled",
    "ShotKeyframeCoverageError",
    "audit_extracted_keyframe_coverage",
    "build_shot_keyframe_coverage",
    "partition_keyframe_points",
    "plan_shot_keyframe_coverage",
    "reconcile_extracted_keyframes",
    "scan_full_video_shot_motion",
]

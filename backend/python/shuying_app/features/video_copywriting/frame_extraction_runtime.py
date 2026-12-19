# -*- coding: utf-8 -*-
"""FFmpeg frame extraction runtime helpers."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)

from .frame_extraction_config import iter_ffmpeg_video_input_commands


def parse_video_copywriting_frame_point(point_info):
    if isinstance(point_info, dict):
        second = float(point_info.get("time", 0.0) or 0.0)
        reason = str(point_info.get("reason") or "密集补帧")
        priority = int(point_info.get("priority", 1) or 1)
    else:
        second = float(point_info or 0.0)
        reason = "密集补帧"
        priority = 1
    return second, reason, priority


def make_video_copywriting_frame_output_path(output_dir, frame_cache_dir, clip_index, frame_index, second):
    try:
        frame_ms = int(round(max(float(second or 0.0), 0.0) * 1000))
    except (TypeError, ValueError):
        frame_ms = 0
    if frame_cache_dir:
        return frame_cache_dir / f"frame_{frame_ms:010d}_s720_q4.jpg"
    return output_dir / f"clip_{clip_index:03d}_frame_{frame_index:02d}_{frame_ms}.jpg"


def is_saved_video_copywriting_frame(path):
    try:
        return Path(path).exists() and Path(path).stat().st_size > 0
    except OSError:
        return False


def build_video_copywriting_frame_extract_result(frame_index, second, reason, priority, output_path=None, saved=False, cached=False, batch=False):
    info = {"time": second, "path": output_path, "reason": reason, "priority": priority} if saved else None
    return {
        "index": frame_index,
        "info": info,
        "time": second,
        "reason": reason,
        "priority": priority,
        "saved": bool(saved),
        "cached": bool(cached),
        "batch": bool(batch),
    }


def extract_video_copywriting_frame_batch(ffmpeg, video_path, point_pairs, ctx):
    point_pairs = list(point_pairs or [])
    if not point_pairs:
        return []
    batch_disabled = os.environ.get("SHUYING_DISABLE_BATCH_FRAME_EXTRACT", "").strip().lower() in {"1", "true", "yes", "on"}
    results_by_index = {}
    batch_items = []
    for frame_index, point_info in point_pairs:
        second, reason, priority = parse_video_copywriting_frame_point(point_info)
        output_path = make_video_copywriting_frame_output_path(
            ctx["output_dir"],
            ctx["frame_cache_dir"],
            ctx["clip_index"],
            frame_index,
            second,
        )
        if is_saved_video_copywriting_frame(output_path):
            results_by_index[frame_index] = build_video_copywriting_frame_extract_result(
                frame_index,
                max(float(second or 0.0), 0.0),
                reason,
                priority,
                output_path,
                saved=True,
                cached=True,
                batch=False,
            )
            continue
        try:
            if output_path.exists():
                output_path.unlink()
        except OSError:
            pass
        batch_items.append(
            {
                "index": frame_index,
                "time": max(float(second or 0.0), 0.0),
                "reason": reason,
                "priority": priority,
                "output_path": output_path,
            }
        )
    if not batch_items:
        return [results_by_index[index] for index, _point in point_pairs if index in results_by_index]
    if batch_disabled or len(batch_items) < 3:
        for item in batch_items:
            results_by_index[item["index"]] = build_video_copywriting_frame_extract_result(
                item["index"],
                item["time"],
                item["reason"],
                item["priority"],
                item["output_path"],
                saved=False,
            )
        ordered = [results_by_index.get(index) for index, _point in point_pairs if index in results_by_index]
        return ordered if any(result and result.get("info") for result in ordered) else None
    seek_start = max(min(item["time"] for item in batch_items) - 0.35, 0.0)
    seek_end = max(item["time"] for item in batch_items) + 0.45
    decode_seconds = max(seek_end - seek_start, 0.5)
    split_labels = "".join(f"[b{index}]" for index in range(len(batch_items)))
    filters = [f"[0:v]split={len(batch_items)}{split_labels}"]
    for index, item in enumerate(batch_items):
        rel = max(item["time"] - seek_start, 0.0)
        filters.append(
            f"[b{index}]trim=start={rel:.3f}:end={rel + 0.160:.3f},"
            f"setpts=PTS-STARTPTS,scale=720:-2[o{index}]"
        )
    filter_complex = ";".join(filters)
    prefix_args = [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{seek_start:.3f}",
        "-t",
        f"{decode_seconds:.3f}",
    ]
    timeout_seconds = max(28, min(240, decode_seconds * 2.5 + len(batch_items) * 0.9 + 12))
    try:
        for base_command in iter_ffmpeg_video_input_commands(
            ffmpeg,
            video_path,
            prefix_args,
            thread_limit=max(1, int(ctx.get("extract_thread_limit", 2) or 2)),
        ):
            command = [*base_command, "-filter_complex", filter_complex]
            for index, item in enumerate(batch_items):
                command.extend(["-map", f"[o{index}]", "-frames:v", "1", "-q:v", "4", str(item["output_path"])])
            result = subprocess.run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=get_background_process_creationflags(ctx["creationflags"]),
                env=build_background_process_env(thread_budget=ctx.get("extract_thread_limit", 2)),
                timeout=timeout_seconds,
            )
            if result.returncode != 0:
                continue
            saved_count = 0
            for item in batch_items:
                output_path = item["output_path"]
                saved = is_saved_video_copywriting_frame(output_path)
                if saved:
                    saved_count += 1
                results_by_index[item["index"]] = build_video_copywriting_frame_extract_result(
                    item["index"],
                    item["time"],
                    item["reason"],
                    item["priority"],
                    output_path,
                    saved=saved,
                    batch=True,
                )
            if saved_count > 0:
                return [results_by_index.get(index) for index, _point in point_pairs if index in results_by_index]
    except Exception:
        pass
    for item in batch_items:
        results_by_index.setdefault(
            item["index"],
            build_video_copywriting_frame_extract_result(
                item["index"],
                item["time"],
                item["reason"],
                item["priority"],
                item["output_path"],
                saved=False,
            ),
        )
    ordered = [results_by_index.get(index) for index, _point in point_pairs if index in results_by_index]
    return ordered if any(result and result.get("info") for result in ordered) else None


def extract_one_video_copywriting_frame(self, ffmpeg, video_path, frame_index, point_info, task_id, ctx):
    if task_id != self.video_copywriting_task_id:
        return {"index": frame_index, "info": None, "time": 0.0, "reason": "已取消", "priority": 0, "saved": False}
    second, reason, priority = parse_video_copywriting_frame_point(point_info)
    output_path = make_video_copywriting_frame_output_path(
        ctx["output_dir"],
        ctx["frame_cache_dir"],
        ctx["clip_index"],
        frame_index,
        second,
    )
    if is_saved_video_copywriting_frame(output_path):
        return build_video_copywriting_frame_extract_result(frame_index, second, reason, priority, output_path, saved=True, cached=True)
    saved = False
    try:
        for base_command in iter_ffmpeg_video_input_commands(
            ffmpeg,
            video_path,
            [
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{max(float(second or 0.0), 0.0):.2f}",
            ],
            thread_limit=ctx["extract_thread_limit"],
        ):
            result = subprocess.run(
                [
                    *base_command,
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=720:-2",
                    "-q:v",
                    "4",
                    str(output_path),
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=get_background_process_creationflags(ctx["creationflags"]),
                env=build_background_process_env(thread_budget=ctx.get("extract_thread_limit", 2)),
                timeout=22,
            )
            if result.returncode == 0 and is_saved_video_copywriting_frame(output_path):
                saved = True
                break
    except Exception:
        pass
    return build_video_copywriting_frame_extract_result(frame_index, second, reason, priority, output_path, saved=saved)

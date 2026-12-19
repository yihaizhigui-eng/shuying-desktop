# -*- coding: utf-8 -*-
"""Video copywriting clip frame extraction helpers."""

from __future__ import annotations

import concurrent.futures
import os
import subprocess
import tempfile
from pathlib import Path

from shuying_app.services.process_manager import get_background_process_creationflags

from .frame_extraction_config import (
    configure_video_copywriting_frame_extraction_dependencies,
    get_ffmpeg_path,
    get_video_frame_batch_extract_size,
    get_video_frame_extract_workers,
    iter_ffmpeg_video_input_commands,
)
from .frame_extraction_runtime import (
    extract_one_video_copywriting_frame,
    extract_video_copywriting_frame_batch,
)


def _get_video_copywriting_frame_extract_thread_limit(default=2):
    mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().lower()
    raw = os.environ.get("SHUYING_FRAME_EXTRACT_FFMPEG_THREADS", "").strip()
    if raw:
        try:
            return max(1, min(int(float(raw)), 4))
        except (TypeError, ValueError):
            pass
    if mode in {"stagger", "smooth", "safe"}:
        return 1
    try:
        from shuying_app.workers.resource_planner_resources import get_ffmpeg_worker_threads

        return max(1, min(int(get_ffmpeg_worker_threads(limit=4) or default), 4))
    except Exception:
        return max(1, min(int(default or 2), 4))


class VideoCopywritingFrameExtractionMixin:
    def extract_video_copywriting_clip_frames(self, video_path, clip, task_id, clip_index, max_frames=None, subtitles=None, progress_callback=None, preselected_points=None):
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            return []
        start = float(clip.get("start_time", 0.0) or 0.0)
        end = float(clip.get("end_time", start) or start)
        scenes = clip.get("scenes", []) or []
        if preselected_points is not None:
            points = list(preselected_points or [])
        else:
            if max_frames is None:
                max_frames = self.get_video_copywriting_extreme_frame_limit(start, end, scenes, subtitles)
            points = self.select_video_copywriting_frame_points(start, end, scenes, max_frames=max_frames, subtitles=subtitles)
        output_dir = Path(tempfile.gettempdir()) / "video_copywriting_frames" / f"task_{task_id}"
        output_dir.mkdir(parents=True, exist_ok=True)
        frame_cache_dir = self.get_video_copywriting_frame_cache_dir(video_path)
        creationflags = get_background_process_creationflags()
        total_points = max(len(points), 1)
        worker_count = min(get_video_frame_extract_workers(), total_points)
        batch_extract_size = get_video_frame_batch_extract_size()
        extract_thread_limit = _get_video_copywriting_frame_extract_thread_limit()
        ctx = {
            "batch_extract_size": batch_extract_size,
            "clip_index": clip_index,
            "creationflags": creationflags,
            "extract_thread_limit": extract_thread_limit,
            "frame_cache_dir": frame_cache_dir,
            "output_dir": output_dir,
            "total_points": total_points,
            "worker_count": worker_count,
        }
        frame_infos = []
        completed = 0

        def publish_progress(result):
            if not callable(progress_callback):
                return
            try:
                progress_callback(
                    {
                        "attempted": completed,
                        "total": total_points,
                        "success": len(frame_infos),
                        "time": result.get("time"),
                        "reason": result.get("reason"),
                        "priority": result.get("priority"),
                        "saved": result.get("saved"),
                        "cached": result.get("cached"),
                        "batch": result.get("batch"),
                        "batch_size": batch_extract_size,
                        "workers": worker_count,
                        "thread_limit": extract_thread_limit,
                    }
                )
            except Exception:
                pass

        remaining_points = list(enumerate(points, 1))
        batched_remaining_points = []
        for chunk_start in range(0, len(remaining_points), batch_extract_size):
            if task_id != self.video_copywriting_task_id:
                return []
            chunk = remaining_points[chunk_start : chunk_start + batch_extract_size]
            batch_results = extract_video_copywriting_frame_batch(ffmpeg, video_path, chunk, ctx)
            if not batch_results:
                batched_remaining_points.extend(chunk)
                continue
            result_by_index = {
                int(result.get("index", 0) or 0): result
                for result in batch_results
                if isinstance(result, dict)
            }
            for frame_index, point_info in chunk:
                result = result_by_index.get(frame_index)
                if result and result.get("info"):
                    completed += 1
                    frame_infos.append((result["index"], result["info"]))
                    publish_progress(result)
                else:
                    batched_remaining_points.append((frame_index, point_info))
        remaining_points = batched_remaining_points

        if remaining_points and (worker_count <= 1 or len(remaining_points) <= 2):
            for frame_index, point_info in remaining_points:
                if task_id != self.video_copywriting_task_id:
                    return []
                result = extract_one_video_copywriting_frame(self, ffmpeg, video_path, frame_index, point_info, task_id, ctx)
                completed += 1
                if result.get("info"):
                    frame_infos.append((result["index"], result["info"]))
                publish_progress(result)
        elif remaining_points:
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=worker_count)
            futures = [
                executor.submit(extract_one_video_copywriting_frame, self, ffmpeg, video_path, frame_index, point_info, task_id, ctx)
                for frame_index, point_info in remaining_points
            ]
            try:
                for future in concurrent.futures.as_completed(futures):
                    if task_id != self.video_copywriting_task_id:
                        for item in futures:
                            item.cancel()
                        return []
                    try:
                        result = future.result()
                    except Exception:
                        result = {"index": 0, "info": None, "time": None, "reason": "抽帧失败", "priority": 0, "saved": False}
                    completed += 1
                    if result.get("info"):
                        frame_infos.append((result["index"], result["info"]))
                    publish_progress(result)
            finally:
                try:
                    executor.shutdown(wait=False, cancel_futures=True)
                except TypeError:
                    executor.shutdown(wait=False)
        frame_infos = [item for _index, item in sorted(frame_infos, key=lambda value: value[0])]
        frame_infos = self.enrich_video_copywriting_frames_with_visual_embeddings(frame_infos, task_id=task_id, clip_index=clip_index)
        return frame_infos


__all__ = [
    "VideoCopywritingFrameExtractionMixin",
    "configure_video_copywriting_frame_extraction_dependencies",
    "get_ffmpeg_path",
    "get_video_frame_batch_extract_size",
    "get_video_frame_extract_workers",
    "iter_ffmpeg_video_input_commands",
]

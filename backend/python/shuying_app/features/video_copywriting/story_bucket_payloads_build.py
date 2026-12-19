# -*- coding: utf-8 -*-
"""Story bucket payload aggregation."""

from __future__ import annotations

import math
import os

from . import story_bucket_payloads_config as cfg


_NATIVE_VIDEO_MEDIA_ROUTES = frozenset(
    {
        "local_video_bucket_inline",
        "local_video_bucket_relay_url",
        "local_video_bucket_gemini_file_uri",
        "user_bucket_signed_url",
    }
)


def _get_active_media_route_state(self):
    state = getattr(self, "video_copywriting_media_route_state", None)
    if not isinstance(state, dict) or not state.get("locked"):
        raise RuntimeError("剧情桶聚合前未锁定原生视频路线，已停止识别。")
    state_task_id = state.get("task_id")
    active_task_id = getattr(self, "video_copywriting_task_id", None)
    if (
        state_task_id is not None
        and active_task_id is not None
        and str(state_task_id) != str(active_task_id)
    ):
        raise RuntimeError("剧情桶媒体路线属于其他识别任务，已停止识别。")
    route = str(state.get("media_transport_route") or "").strip()
    if route not in _NATIVE_VIDEO_MEDIA_ROUTES:
        raise RuntimeError(
            f"剧情桶不允许使用非原生视频路线：{route or '未声明'}；"
            "抽帧、本地 VLM 和纯文字替代路线均已关闭。"
        )
    if not isinstance(state.get("has_user_bucket"), bool):
        raise RuntimeError("剧情桶原生视频路线缺少客户桶状态，已停止识别。")
    return state


def _merge_story_bucket_frames(primary, secondary):
    merged = []
    seen = set()
    for info in list(primary or []) + list(secondary or []):
        if not isinstance(info, dict):
            continue
        path = str(info.get("path") or "").strip()
        try:
            timestamp = round(float(info.get("time", 0.0) or 0.0), 6)
        except (TypeError, ValueError):
            timestamp = 0.0
        key = (path.casefold(), timestamp) if path else ("", timestamp)
        if key in seen:
            continue
        seen.add(key)
        merged.append(info)
    merged.sort(key=lambda item: float(item.get("time", 0.0) or 0.0))
    return merged


def _story_bucket_source_item_text_chars(item):
    if not isinstance(item, dict):
        return 0
    values = (
        item.get("video_bucket_text"),
        item.get("subtitle_text"),
        item.get("audio_text"),
        item.get("source_clip_summary"),
        item.get("story_bucket_summary"),
    )
    return sum(len(str(value or "")) for value in values)


def _story_bucket_count_text_lines(value):
    text = str(value or "")
    if not text:
        return 0
    return sum(1 for line in text.splitlines() if line.strip())


def _story_bucket_source_item_detail_nodes(item, seconds):
    if not isinstance(item, dict):
        return 1
    declared_nodes = item.get("event_nodes")
    if isinstance(declared_nodes, (list, tuple, dict)):
        node_count = len(declared_nodes)
    elif isinstance(declared_nodes, str):
        node_count = _story_bucket_count_text_lines(declared_nodes)
    else:
        node_count = 0
    clip = item.get("clip") if isinstance(item.get("clip"), dict) else {}
    scene_count = len(clip.get("scenes") or [])
    frame_count = len(item.get("frame_infos") or [])
    text_line_count = max(
        _story_bucket_count_text_lines(item.get("video_bucket_text")),
        _story_bucket_count_text_lines(item.get("subtitle_text")),
        _story_bucket_count_text_lines(item.get("audio_text")),
    )
    try:
        duration_nodes = int(math.ceil(max(float(seconds or 0.0), 0.0) / max(float(cfg.VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS or 4.0), 1.0)))
    except (TypeError, ValueError):
        duration_nodes = 1
    return max(1, node_count, scene_count, frame_count, text_line_count, duration_nodes)


def build_video_copywriting_story_bucket_payloads(
    self,
    video_path,
    source_clip_payloads,
    subtitles,
    audio_segments,
    audio_info,
    duration,
    task_id=None,
):
    route_state = _get_active_media_route_state(self)
    source_items = [
        item for item in list(source_clip_payloads or [])
        if isinstance(item, dict) and isinstance(item.get("clip"), dict)
    ]
    if not source_items:
        raise RuntimeError("视频识别未生成剧情桶源片段，已停止识别。")
    source_items.sort(
        key=lambda item: (
            float(((item.get("clip") or {}).get("start_time", 0.0)) or 0.0),
            int(item.get("index", 0) or 0),
        )
    )
    duration = max(float(duration or 0.0), 0.0)
    bucket_policy = self.resolve_video_copywriting_story_bucket_policy(duration, len(source_items))
    target_seconds = float(bucket_policy.get("target_seconds") or cfg.VIDEO_COPYWRITING_STORY_BUCKET_TARGET_SECONDS)
    min_seconds = float(bucket_policy.get("min_seconds") or cfg.VIDEO_COPYWRITING_STORY_BUCKET_MIN_SECONDS)
    max_seconds = float(bucket_policy.get("max_seconds") or cfg.VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS)
    max_source_clips = int(bucket_policy.get("max_source_clips_per_bucket") or 0)
    max_detail_nodes = int(bucket_policy.get("max_detail_nodes_per_bucket") or 0)
    max_source_text_chars = int(bucket_policy.get("max_source_text_chars_per_bucket") or 0)
    buckets = []
    current = []

    def item_start(item):
        try:
            return float(((item.get("clip") or {}).get("start_time", 0.0)) or 0.0)
        except (TypeError, ValueError):
            return 0.0

    def item_end(item):
        start_value = item_start(item)
        try:
            return max(float(((item.get("clip") or {}).get("end_time", start_value)) or start_value), start_value)
        except (TypeError, ValueError):
            return start_value

    def item_seconds(item):
        return max(item_end(item) - item_start(item), 0.0)

    def current_detail_nodes(items):
        return sum(_story_bucket_source_item_detail_nodes(source_item, item_seconds(source_item)) for source_item in items)

    def current_text_chars(items):
        return sum(_story_bucket_source_item_text_chars(source_item) for source_item in items)

    for item in source_items:
        if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", task_id):
            return []
        if not current:
            current = [item]
            continue
        start = item_start(current[0])
        current_end = item_end(current[-1])
        next_end = item_end(item)
        current_span = max(current_end - start, 0.0)
        next_span = max(next_end - start, 0.0)
        remaining_after_next = max(duration - next_end, 0.0)
        current_has_minimum_span = current_span >= min_seconds
        should_close = False
        if current_span >= target_seconds and remaining_after_next >= min_seconds:
            should_close = True
        elif (
            duration >= 10 * 60
            and next_span > target_seconds * 1.12
            and current_has_minimum_span
            and remaining_after_next >= min_seconds
        ):
            should_close = True
        elif next_span > max_seconds and current_has_minimum_span:
            should_close = True
        elif (
            max_source_clips > 0
            and len(current) >= max_source_clips
            and current_has_minimum_span
            and remaining_after_next >= min_seconds
        ):
            should_close = True
        elif (
            max_detail_nodes > 0
            and current_detail_nodes(current) + _story_bucket_source_item_detail_nodes(item, item_seconds(item)) > max_detail_nodes
            and current_has_minimum_span
            and remaining_after_next >= min_seconds
        ):
            should_close = True
        elif (
            max_source_text_chars > 0
            and current_text_chars(current) + _story_bucket_source_item_text_chars(item) > max_source_text_chars
            and current_has_minimum_span
            and remaining_after_next >= min_seconds
        ):
            should_close = True
        if should_close:
            buckets.append(current)
            current = [item]
        else:
            current.append(item)
    if current:
        if buckets and max(item_end(current[-1]) - item_start(current[0]), 0.0) < min_seconds * 0.55:
            buckets[-1].extend(current)
        else:
            buckets.append(current)

    story_payloads = []
    total = len(buckets)
    for bucket_index, bucket_items in enumerate(buckets, 1):
        if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", task_id):
            return []
        bucket_start = item_start(bucket_items[0])
        bucket_end = max(item_end(bucket_items[-1]), bucket_start)
        media_context_items = []
        if bucket_index > 1 and buckets[bucket_index - 2]:
            media_context_items = [buckets[bucket_index - 2][-1]]
        media_start = (
            min(item_start(context_item) for context_item in media_context_items)
            if media_context_items
            else bucket_start
        )
        bucket_clip = self.build_video_copywriting_story_bucket_clip(bucket_items, bucket_start, bucket_end)
        frame_infos = self.select_video_copywriting_story_bucket_frames(
            bucket_items,
            bucket_start,
            bucket_end,
        )
        source_frame_count = sum(len(item.get("frame_infos") or []) for item in bucket_items)
        force_frame_extract = os.environ.get("SHUYING_FORCE_STORY_BUCKET_FRAME_EXTRACT", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        should_extract_direct_frames = bool(
            force_frame_extract
            or not cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_FIRST_TRANSPORT
        )
        if not frame_infos and should_extract_direct_frames:
            actual_task_id = task_id if task_id is not None else getattr(self, "video_copywriting_task_id", None)
            try:
                extract_kwargs = {
                    "max_frames": None,
                    "subtitles": subtitles,
                }
                direct_frame_infos = self.extract_video_copywriting_clip_frames(
                    video_path,
                    bucket_clip,
                    actual_task_id,
                    bucket_index,
                    **extract_kwargs,
                )
            except Exception as error:
                direct_frame_infos = []
                try:
                    self.append_backend_log(
                        f"story bucket {bucket_index}/{total} frame evidence extraction failed: {str(error)[:160]}",
                        level="ERROR",
                    )
                except Exception:
                    pass
            if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", task_id):
                return []
            usable_direct_frames = [
                info
                for info in list(direct_frame_infos or [])
                if isinstance(info, dict) and str(info.get("path") or "").strip()
            ]
            if usable_direct_frames:
                source_frame_count = max(source_frame_count, len(usable_direct_frames))
                for frame_offset, info in enumerate(usable_direct_frames, 1):
                    if not isinstance(info, dict):
                        continue
                    info["source_clip_index"] = 0
                    info["story_bucket_frame_index"] = frame_offset
                    info["frame_source"] = "story_bucket_direct"
                    reason = str(info.get("reason") or "story bucket representative frame")
                    if "story bucket" not in reason.lower():
                        info["reason"] = f"story bucket representative frame/{reason}"
                frame_infos = _merge_story_bucket_frames(usable_direct_frames, frame_infos)
        elif not frame_infos:
            try:
                self.append_backend_log(
                    f"story bucket {bucket_index}/{total} uses videoBucket+txt evidence first; direct frame extraction deferred."
                )
            except Exception:
                pass
        source_indexes = [
            int(item.get("index", 0) or 0)
            for item in bucket_items
            if int(item.get("index", 0) or 0) > 0
        ]
        source_clip_summary = self.summarize_video_copywriting_story_bucket_source(bucket_items)
        payload = {
            "index": bucket_index,
            "total": total,
            "kind": "story_bucket",
            "clip": bucket_clip,
            "frame_infos": frame_infos,
            "subtitle_text": self.format_video_copywriting_subtitle_evidence(subtitles, bucket_start, bucket_end),
            "audio_text": self.format_video_copywriting_audio_evidence(audio_segments, bucket_start, bucket_end),
            "audio_info": audio_info,
            "source_clip_indexes": source_indexes,
            "source_clip_count": len(bucket_items),
            "source_frame_count": source_frame_count,
            "source_clip_summary": source_clip_summary,
            "source_clip_payloads": bucket_items,
            "bucket_seconds": round(max(bucket_end - bucket_start, 0.0), 3),
            "native_video_request_start_seconds": round(max(media_start, 0.0), 3),
            "native_video_request_end_seconds": round(max(bucket_end, media_start), 3),
            "native_video_context_start_seconds": round(max(media_start, 0.0), 3),
            "native_video_context_end_seconds": round(max(bucket_start, media_start), 3),
            "native_video_context_source_clip_indexes": [
                int(context_item.get("index", 0) or 0)
                for context_item in media_context_items
                if int(context_item.get("index", 0) or 0) > 0
            ],
            "story_bucket_policy": dict(bucket_policy),
        }
        event_nodes = self.build_video_copywriting_event_timeline_nodes(payload)
        for node in event_nodes:
            if not isinstance(node, dict):
                continue
            try:
                node_start = float(node.get("start", 0.0) or 0.0)
                node_end = max(float(node.get("end", node_start) or node_start), node_start)
            except (TypeError, ValueError):
                continue
            input_start = max(node_start - media_start, 0.0)
            input_end = max(node_end - media_start, input_start)
            node["input_media_start"] = round(input_start, 3)
            node["input_media_end"] = round(input_end, 3)
            node["input_media_start_text"] = self.format_video_copywriting_time(input_start)
            node["input_media_end_text"] = self.format_video_copywriting_time(input_end)
        payload["event_nodes"] = event_nodes
        payload["event_node_count"] = len(event_nodes)
        payload["structure_card"] = self.build_video_copywriting_story_structure_card(payload)
        story_payloads.append(payload)
    for item in story_payloads:
        item["total"] = len(story_payloads)
        clip = item.get("clip") or {}
        clip["story_bucket_total"] = len(story_payloads)
        clip["story_bucket_policy"] = dict(bucket_policy)
    return story_payloads

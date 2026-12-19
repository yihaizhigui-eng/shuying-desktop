# -*- coding: utf-8 -*-
"""Video copywriting local story bucket evidence preparation."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import math
import os
import re
import subprocess
import uuid
from pathlib import Path

from shuying_app.features.video_copywriting.native_video_media_plan import (
    GEMINI_FILES_API_SINGLE_FILE_MAX_BYTES,
    build_gemini_file_media_groups,
)

_deps = {}
BUCKET_PROXY_RETRY_ATTEMPTS = 3
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES = 1024 * 1024
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM = 960
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES = 420 * 1024
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT = 6
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT = 8
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS = 36
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES = 8 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES = 18 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT = 6
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS = 60
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = 12 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = 240
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = "96k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = "900k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = "1800k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = "story-bucket-video-v1"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = "video/mp4"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = "1200k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = 960
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = 64 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = 0.65


def configure_video_copywriting_evidence_sidecar_local_dependencies(**deps):
    global BUCKET_PROXY_RETRY_ATTEMPTS, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO
    _deps.update(deps)
    BUCKET_PROXY_RETRY_ATTEMPTS = deps.get("BUCKET_PROXY_RETRY_ATTEMPTS", BUCKET_PROXY_RETRY_ATTEMPTS)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting evidence payload dependency not configured: {name}")
    return value


def format_bucket_proxy_error_summary(*args, **kwargs):
    return _dep("format_bucket_proxy_error_summary")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_tos_module(*args, **kwargs):
    return _dep("get_tos_module")(*args, **kwargs)


def get_video_copywriting_bucket_upload_workers(*args, **kwargs):
    return _dep("get_video_copywriting_bucket_upload_workers")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def save_bucket_proxy_settings(*args, **kwargs):
    return _dep("save_bucket_proxy_settings")(*args, **kwargs)


class VideoCopywritingEvidenceSidecarLocalMixin:
        def _run_video_copywriting_native_media_command(self, command, *, timeout):
            return subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )

        def get_video_copywriting_native_media_keyframes(self, video_path):
            ffprobe = get_ffprobe_path()
            if not ffprobe:
                raise RuntimeError("无法定位 ffprobe，不能按关键帧安全切分超 2GB 原片。")
            result = self._run_video_copywriting_native_media_command(
                [
                    str(ffprobe),
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_packets",
                    "-show_entries",
                    "packet=pts_time,flags",
                    "-of",
                    "csv=p=0",
                    str(video_path),
                ],
                timeout=600,
            )
            if result.returncode != 0:
                detail = (result.stderr or "").strip().replace("\n", " ")[:240]
                raise RuntimeError(f"读取原片关键帧失败：{detail or 'ffprobe error'}")
            keyframes = []
            for line in (result.stdout or "").splitlines():
                fields = [field.strip() for field in line.split(",")]
                if len(fields) < 2 or "K" not in fields[-1]:
                    continue
                try:
                    keyframes.append(max(float(fields[0]), 0.0))
                except (TypeError, ValueError):
                    continue
            if not keyframes:
                raise RuntimeError("原片没有可读取的视频关键帧，不能无损切分超 2GB 媒体。")
            return sorted(set(keyframes))

        @staticmethod
        def align_video_copywriting_native_media_group_to_keyframes(start, end, keyframes):
            before = [value for value in keyframes if value <= start + 0.001]
            after = [value for value in keyframes if value >= end - 0.001]
            aligned_start = before[-1] if before else 0.0
            aligned_end = after[0] if after else end
            return aligned_start, max(aligned_end, end, aligned_start + 0.05)

        def prepare_video_copywriting_native_media_segment(
            self,
            video_path,
            group,
            group_index,
            keyframes,
            task_id,
        ):
            if task_id != getattr(self, "video_copywriting_task_id", None):
                raise RuntimeError("视频识别任务已取消。")
            desired_start = float(group["start_seconds"])
            desired_end = float(group["end_seconds"])
            start, end = self.align_video_copywriting_native_media_group_to_keyframes(
                desired_start,
                desired_end,
                keyframes,
            )
            root = self.get_video_copywriting_local_evidence_root(video_path)
            if not root:
                raise RuntimeError("无法创建原生视频媒体缓存目录。")
            media_root = root / "nativeMedia"
            media_root.mkdir(parents=True, exist_ok=True)
            start_ms = int(round(start * 1000.0))
            end_ms = int(round(end * 1000.0))
            output_path = media_root / f"media_{group_index:04d}_{start_ms:010d}_{end_ms:010d}.mp4"
            meta_path = output_path.with_suffix(".meta.json")
            source = Path(video_path).resolve()
            source_stat = source.stat()
            expected_meta = {
                "source": str(source),
                "source_size": int(source_stat.st_size),
                "source_mtime_ns": int(getattr(source_stat, "st_mtime_ns", 0) or 0),
                "start_seconds": start,
                "end_seconds": end,
            }
            try:
                cached_meta = json.loads(meta_path.read_text(encoding="utf-8"))
                if (
                    cached_meta == expected_meta
                    and output_path.is_file()
                    and 0 < output_path.stat().st_size < GEMINI_FILES_API_SINGLE_FILE_MAX_BYTES
                ):
                    return output_path, start, end
            except (OSError, json.JSONDecodeError):
                pass

            ffmpeg = get_ffmpeg_path()
            if not ffmpeg:
                raise RuntimeError("无法定位 ffmpeg，不能按剧情桶边界切分超 2GB 原片。")
            temp_path = output_path.with_name(f"{output_path.name}.{uuid.uuid4().hex}.tmp.mp4")
            command = [
                str(ffmpeg),
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-ss",
                f"{start:.6f}",
                "-i",
                str(source),
                "-t",
                f"{max(end - start, 0.05):.6f}",
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
                "-movflags",
                "+faststart",
                str(temp_path),
            ]
            try:
                result = self._run_video_copywriting_native_media_command(
                    command,
                    timeout=max(600, int((end - start) * 0.5)),
                )
                if result.returncode != 0 or not temp_path.is_file():
                    detail = (result.stderr or "").strip().replace("\n", " ")[:240]
                    raise RuntimeError(f"原生视频媒体切分失败：{detail or 'ffmpeg error'}")
                size = temp_path.stat().st_size
                if size <= 0 or size >= GEMINI_FILES_API_SINGLE_FILE_MAX_BYTES:
                    raise RuntimeError(
                        f"原生视频媒体分片仍超过 Gemini 2GB 单文件限制：{size} 字节。"
                    )
                os.replace(temp_path, output_path)
                meta_path.write_text(json.dumps(expected_meta, ensure_ascii=False, indent=2), encoding="utf-8")
                return output_path, start, end
            finally:
                try:
                    if temp_path.exists():
                        temp_path.unlink()
                except OSError:
                    pass

        def prepare_video_copywriting_gemini_file_media_plan(self, video_path, clip_payloads, task_id):
            items = [
                item
                for item in (clip_payloads or [])
                if isinstance(item, dict)
                and self.get_video_copywriting_unit_kind(item) == "story_bucket"
                and str(item.get("media_transport_route") or "").strip()
                == "local_video_bucket_gemini_file_uri"
                and str(item.get("native_video_input") or "").strip() == "gemini_file"
            ]
            if not items or all(str(item.get("native_video_media_local_path") or "").strip() for item in items):
                return 1 if items else 0
            source_text = str(items[0].get("native_video_media_source_local_path") or video_path or "").strip()
            source = Path(source_text)
            try:
                source_size = source.stat().st_size if source.is_file() else 0
            except OSError:
                source_size = 0
            if source_size <= 0:
                raise RuntimeError("Gemini Files API 媒体规划缺少可读取的原片。")
            if source_size < GEMINI_FILES_API_SINGLE_FILE_MAX_BYTES:
                resolved = str(source.resolve())
                for item in items:
                    item["native_video_media_local_path"] = resolved
                    item["native_video_media_source_start_seconds"] = 0.0
                    item["native_video_media_source_end_seconds"] = None
                return 1

            groups = build_gemini_file_media_groups(items, source_size)
            keyframes = self.get_video_copywriting_native_media_keyframes(source)
            for group_index, group in enumerate(groups, 1):
                path, media_start, media_end = self.prepare_video_copywriting_native_media_segment(
                    source,
                    group,
                    group_index,
                    keyframes,
                    task_id,
                )
                for item in group["items"]:
                    item["native_video_media_local_path"] = str(path)
                    item["native_video_media_source_start_seconds"] = media_start
                    item["native_video_media_source_end_seconds"] = media_end
            return len(groups)

        def prepare_video_copywriting_local_story_bucket_evidence(self, video_path, clip_payloads, task_id, reason="", list_payloads=None):
            clip_payloads = list(clip_payloads or [])
            if not clip_payloads:
                return False
            list_payloads = list(list_payloads or clip_payloads)
            root = self.get_video_copywriting_local_evidence_root(video_path)
            if not root:
                self.append_backend_log("本地剧情桶证据包不可用：无法创建本地缓存目录", level="ERROR")
                return False
            prefix = self.build_video_copywriting_bucket_prefix(video_path)
            physical_media_count = self.prepare_video_copywriting_gemini_file_media_plan(
                video_path,
                clip_payloads,
                task_id,
            )
            ready_frames = 0
            ready_videos = 0
            text_count = 0
            manifest_count = 0
            for item in clip_payloads:
                if task_id != getattr(self, "video_copywriting_task_id", None):
                    return False
                if not isinstance(item, dict):
                    continue
                clip_index = int(item.get("index", 0) or 0)
                unit_kind = self.get_video_copywriting_unit_kind(item)
                cache_disabled = getattr(
                    self,
                    "is_video_copywriting_recognition_result_cache_disabled",
                    lambda: False,
                )()
                if cache_disabled:
                    for key in (
                        "video_bucket_text",
                        "video_bucket_writing_text",
                        "video_bucket_raw_text",
                        "video_bucket_recognition_text",
                    ):
                        item.pop(key, None)
                unit_folder = f"story_buckets/bucket_{clip_index:04d}" if unit_kind == "story_bucket" else f"clips/clip_{clip_index:04d}"
                local_unit_dir = root / Path(unit_folder.replace("/", os.sep))
                try:
                    (local_unit_dir / "frames").mkdir(parents=True, exist_ok=True)
                except OSError:
                    continue
                native_media_path = None
                native_media_text = str(item.get("native_video_media_local_path") or "").strip()
                if (
                    unit_kind == "story_bucket"
                    and str(item.get("media_transport_route") or "").strip()
                    in {
                        "local_video_bucket_inline",
                        "local_video_bucket_gemini_file_uri",
                    }
                    and str(item.get("native_video_input") or "").strip() == "gemini_file"
                    and native_media_text
                ):
                    candidate = Path(native_media_text)
                    try:
                        if candidate.is_file() and candidate.stat().st_size > 0:
                            native_media_path = candidate
                    except OSError:
                        native_media_path = None
                prepared_video = native_media_path
                if prepared_video is None:
                    prepared_video = self.prepare_video_copywriting_story_bucket_local_video_file(
                        video_path,
                        item,
                        prefix,
                        task_id,
                    )
                if prepared_video:
                    if native_media_path is None:
                        item["local_video_path"] = str(prepared_video)
                        item["bucket_video_local_path"] = str(prepared_video)
                    item["local_video_available"] = True
                    ready_videos += 1
                    try:
                        text_path = self.get_video_copywriting_story_bucket_sidecar_text_path(
                            video_path,
                            item,
                            media_path=prepared_video,
                        )
                        if not text_path:
                            raise OSError("unable to resolve story bucket text path")
                        text_path.parent.mkdir(parents=True, exist_ok=True)
                        text_payload = ""
                        if text_path.exists() and not cache_disabled:
                            try:
                                existing_text = text_path.read_text(encoding="utf-8")
                            except OSError:
                                existing_text = ""
                            existing_raw = self.extract_valid_video_copywriting_video_bucket_recognition_raw(
                                existing_text,
                                item=item,
                                clip_index=clip_index,
                            )
                            has_source_tracks = bool(
                                item.get("video_bucket_writing_entries")
                                or item.get("video_bucket_corrected_entries")
                                or item.get("video_bucket_raw_text")
                                or item.get("video_bucket_recognition_text")
                            )
                            if existing_raw and not has_source_tracks:
                                text_payload = existing_text.strip() + "\n"
                                item["video_bucket_raw_text"] = existing_raw
                                item["video_bucket_recognition_text"] = existing_raw
                        if not text_payload:
                            text_payload = self.build_video_copywriting_video_bucket_text_evidence(item)
                            text_path.write_text(text_payload, encoding="utf-8")
                        item["local_video_text_path"] = str(text_path)
                        item["video_bucket_text"] = text_payload
                        text_count += 1
                    except OSError:
                        item["local_video_text_path"] = ""
                if unit_kind == "story_bucket":
                    item["local_manifest_available"] = False
                    item["local_manifest_path"] = ""
                    item["local_evidence_root"] = str(root)
                    continue
                for frame_index, info in enumerate(item.get("frame_infos") or [], 1):
                    if not isinstance(info, dict):
                        continue
                    frame_path = Path(str(info.get("path") or ""))
                    if not frame_path.exists():
                        continue
                    frame_ms = int(round(float(info.get("time", 0.0) or 0.0) * 1000))
                    local_key = f"{prefix}/{unit_folder}/frames/frame_{frame_index:03d}_{frame_ms}.jpg"
                    info["local_evidence_key"] = local_key
                    info["local_evidence_path"] = str(frame_path)
                    info["local_evidence_ready"] = True
                    ready_frames += 1
                if not (item.get("frame_infos") or []):
                    continue
                manifest = self.build_video_copywriting_transport_manifest(video_path, item, clip_payloads)
                manifest_path = local_unit_dir / "manifest.json"
                try:
                    temp_path = manifest_path.with_name(f"{manifest_path.name}.{uuid.uuid4().hex}.tmp")
                    temp_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                    os.replace(temp_path, manifest_path)
                    item["local_manifest_key"] = f"{prefix}/{unit_folder}/manifest.json"
                    item["local_manifest_path"] = str(manifest_path)
                    item["local_manifest_available"] = True
                    item["local_evidence_root"] = str(root)
                    manifest_count += 1
                except OSError:
                    item["local_manifest_available"] = False
            video_bucket_list_path = self.write_video_copywriting_video_bucket_sidecars(video_path, list_payloads)
            if video_bucket_list_path:
                self.append_backend_log(f"视频桶列表已写入：{video_bucket_list_path}")
            reason_text = f" | {reason}" if str(reason or "").strip() else ""
            unit_label = self.get_video_copywriting_item_unit_label(clip_payloads[0] if clip_payloads else {})
            self.append_video_copywriting_backend_progress(
                "本地证据包",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                (
                    f"本地{unit_label}证据包已就绪 | 物理媒体 {physical_media_count} | 剧情桶 {ready_videos}/{len(clip_payloads)} | txt {text_count}/{len(clip_payloads)} | 旧抽帧路线已禁用{reason_text}"
                    if unit_label == "剧情桶"
                    else f"本地{unit_label}证据包已就绪 | 帧图 {ready_frames}/{sum(len((item or {}).get('frame_infos') or []) for item in clip_payloads)} | manifest {manifest_count}/{len(clip_payloads)}{reason_text}"
                ),
                task_id=task_id,
                force=True,
                task_key="local-story-bucket-evidence",
            )
            self.append_video_copywriting_backend_progress(
                "本地视频桶",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                f"本地{unit_label}视频桶已就绪 | 原生媒体 {ready_videos}/{len(clip_payloads)} | txt {text_count}/{len(clip_payloads)} | 图片证据 0{reason_text}",
                task_id=task_id,
                force=True,
                task_key="local-video-bucket-evidence",
            )
            if unit_label == "剧情桶":
                if ready_videos != len(clip_payloads) or text_count != len(clip_payloads):
                    self.append_backend_log(
                        f"本地剧情桶原生媒体未全量就绪：媒体 {ready_videos}/{len(clip_payloads)}，txt {text_count}/{len(clip_payloads)}；已停止进入AI，避免缺桶视频冒充识别成功。",
                        level="ERROR",
                    )
                    return False
                return True
            return ready_videos > 0 or text_count > 0 or (ready_frames > 0 and manifest_count > 0)

# -*- coding: utf-8 -*-
"""Video copywriting bucket evidence preparation workflow facade."""

from __future__ import annotations

from shuying_app.features.video_copywriting import evidence_video_bucket_prepare_config as _config
from shuying_app.features.video_copywriting.evidence_video_bucket_prepare_config import (
    configure_evidence_video_bucket_prepare_dependencies,
    format_bucket_proxy_error_summary,
    get_ffmpeg_path,
    get_ffprobe_path,
    get_tos_module,
    get_video_copywriting_bucket_upload_workers,
    redact_ai_secret,
    save_bucket_proxy_settings,
)
from shuying_app.features.video_copywriting.evidence_video_bucket_prepare_sync import (
    VideoCopywritingEvidenceVideoBucketSyncMixin,
)


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "BUCKET_PROXY_RETRY_ATTEMPTS",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES",
        "VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT",
        "VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingEvidenceVideoBucketPrepareMixin(VideoCopywritingEvidenceVideoBucketSyncMixin):
    def prepare_video_copywriting_bucket_evidence(
        self,
        video_path,
        clip_payloads,
        task_id,
        selected_model=None,
        list_payloads=None,
    ):
        evidence_payloads = list(clip_payloads or [])
        list_payloads = list(list_payloads or evidence_payloads)
        if not evidence_payloads:
            return True
        settings = self.get_bucket_proxy_effective_settings()
        if not settings:
            return self.prepare_video_copywriting_local_story_bucket_evidence(
                video_path,
                evidence_payloads,
                task_id,
                reason="未启用桶代理，按本地剧情桶证据包批量识别",
                list_payloads=list_payloads,
            )
        if get_tos_module() is None:
            self.append_backend_log("桶证据包跳过：当前环境未安装 tos SDK，继续使用本地直传证据", level="ERROR")
            return self.prepare_video_copywriting_local_story_bucket_evidence(
                video_path,
                evidence_payloads,
                task_id,
                reason="桶 SDK 不可用",
                list_payloads=list_payloads,
            )
        try:
            self.append_video_copywriting_backend_progress(
                "桶证据包",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                "正在预检桶代理配置",
                task_id=task_id,
                force=True,
            )
            client, resolved_settings, probe_error = self.resolve_bucket_proxy_tos_client_with_retry(
                settings,
                task_id=task_id,
            )
            if client is None or resolved_settings is None:
                summary = format_bucket_proxy_error_summary(probe_error)
                self.append_backend_log(
                    f"桶证据包预检重试 {_config.BUCKET_PROXY_RETRY_ATTEMPTS} 次仍失败，已回退本地直传：{summary}。请检查 AccessKey、SecretKey、Region 和桶权限。",
                    level="ERROR",
                )
                return self.prepare_video_copywriting_local_story_bucket_evidence(
                    video_path,
                    evidence_payloads,
                    task_id,
                    reason="桶预检失败，按本地剧情桶证据包批量识别",
                    list_payloads=list_payloads,
                )
            if resolved_settings != settings:
                try:
                    self.bucket_proxy_settings = save_bucket_proxy_settings(resolved_settings)
                except OSError:
                    self.bucket_proxy_settings = resolved_settings
            active_settings = resolved_settings or settings
            bucket_name = str(active_settings.get("bucket_name") or "").strip()
            prefix = self.build_video_copywriting_bucket_prefix(video_path)
            self.append_video_copywriting_backend_progress(
                "桶证据包",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                f"桶文件夹：{prefix}",
                task_id=task_id,
                force=True,
            )
            bucket_cache, bucket_cache_path = self.load_video_copywriting_bucket_cache(
                video_path,
                active_settings,
                prefix,
            )
            bucket_cache.setdefault("videos", {})
            video_stats = self.prepare_video_copywriting_story_bucket_video_evidence(
                video_path,
                evidence_payloads,
                client,
                bucket_name,
                active_settings,
                prefix,
                bucket_cache,
                bucket_cache_path,
                task_id,
                selected_model=selected_model,
            )
            ready_videos = int((video_stats or {}).get("ready", 0) or 0) if isinstance(video_stats, dict) else 0
            total_videos = int((video_stats or {}).get("total", 0) or 0) if isinstance(video_stats, dict) else 0
            if total_videos > 0 and ready_videos >= total_videos:
                list_path = self.write_video_copywriting_video_bucket_sidecars(
                    video_path,
                    list_payloads or evidence_payloads,
                )
                self.append_video_copywriting_backend_progress(
                    "桶视频证据",
                    getattr(self, "backend_live_progress_target_ratio", 0.0),
                    f"桶视频证据可用 | 小视频 {ready_videos}/{total_videos} | 不上传图片证据",
                    task_id=task_id,
                    force=True,
                    task_key="bucket-story-video-ready",
                )
                if list_path:
                    self.append_backend_log(f"视频桶列表已写入：{list_path}")
                self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
                return True
            self.append_backend_log(
                f"桶视频证据未全量可用：小视频 {ready_videos}/{total_videos}，本轮改为重新生成本地 videoBucket + txt，不切换帧图路线。",
                level="WARN",
            )
            return self.prepare_video_copywriting_local_story_bucket_evidence(
                video_path,
                evidence_payloads,
                task_id,
                reason="桶视频不可用，使用本地视频桶 + txt 证据",
                list_payloads=list_payloads,
            )
        except Exception as error:
            self.append_backend_log(f"桶证据包不可用，回退本地直传：{redact_ai_secret(str(error))[:180]}", level="ERROR")
            return self.prepare_video_copywriting_local_story_bucket_evidence(
                video_path,
                evidence_payloads,
                task_id,
                reason="桶证据包异常，按本地剧情桶证据包批量识别",
                list_payloads=list_payloads,
            )


__all__ = [
    "VideoCopywritingEvidenceVideoBucketPrepareMixin",
    "configure_evidence_video_bucket_prepare_dependencies",
    "_dep",
    "format_bucket_proxy_error_summary",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "get_tos_module",
    "get_video_copywriting_bucket_upload_workers",
    "redact_ai_secret",
    "save_bucket_proxy_settings",
]

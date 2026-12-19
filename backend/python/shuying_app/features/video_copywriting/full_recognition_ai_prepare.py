# -*- coding: utf-8 -*-
"""Preparation stage for adaptive AI full-recognition batches."""

from __future__ import annotations

import os
from pathlib import Path

from .full_recognition_config import redact_ai_secret
from shuying_app.services.vision_model_capabilities import is_shuying_official_provider


def story_bucket_worker_limit(provider, story_bucket_video_ready, worker_count):
    """Return the allowed worker count for the selected media transport."""

    try:
        count = max(1, int(worker_count or 1))
    except (TypeError, ValueError, OverflowError):
        count = 1
    if story_bucket_video_ready and is_shuying_official_provider(provider):
        return 1
    return count


def _story_bucket_expected_duration(item):
    clip = (item or {}).get("clip") if isinstance((item or {}).get("clip"), dict) else {}
    try:
        start = float(
            (item or {}).get("native_video_request_start_seconds")
            if (item or {}).get("native_video_request_start_seconds") is not None
            else clip.get("start_time", 0.0)
        )
        end = float(
            (item or {}).get("native_video_request_end_seconds")
            if (item or {}).get("native_video_request_end_seconds") is not None
            else clip.get("end_time", start)
        )
        return max(end - start, 0.05)
    except (TypeError, ValueError):
        try:
            return max(float((item or {}).get("bucket_seconds") or 0.0), 0.05)
        except (TypeError, ValueError):
            return 0.05


def _story_bucket_local_video_path(item):
    for key in ("native_video_media_local_path", "bucket_video_local_path", "local_video_path"):
        text = str((item or {}).get(key) or "").strip()
        if text:
            return Path(text)
    return None


def _inspect_ready_story_bucket_local_videos(self, payloads):
    total = 0
    ready = 0
    issues = []
    for item in payloads or []:
        if self.get_video_copywriting_unit_kind(item) != "story_bucket":
            continue
        total += 1
        index = int((item or {}).get("index", total) or total)
        path = _story_bucket_local_video_path(item)
        if not path:
            issues.append(f"{index}:缺少本地视频路径")
            continue
        try:
            exists = path.exists() and path.is_file()
        except OSError:
            exists = False
        if not exists:
            issues.append(f"{index}:本地视频不存在")
            continue
        if str((item or {}).get("native_video_media_local_path") or "").strip():
            ready += 1
            continue
        expected_duration = _story_bucket_expected_duration(item)
        try:
            is_ready = self.is_video_copywriting_story_bucket_video_file_ready(path, expected_duration)
        except Exception:
            is_ready = False
        if not is_ready:
            issues.append(f"{index}:本地视频未通过时长/大小/meta校验")
            continue
        ready += 1
    return total, ready, issues


def prepare_video_copywriting_full_recognition_ai_batches(self, video_path, selected_model, provider, task_id, state):
    clip_payloads = state["clip_payloads"]
    pending_clip_payloads = state["pending_clip_payloads"]
    clip_results = state["clip_results"]
    total = state["total"]
    reused_clips = state["reused_clips"]
    pending_count = state["pending_count"]
    recognition_start = state["recognition_start"]
    prepare_span = state["prepare_span"]
    ai_span = state["ai_span"]
    recognition_unit_label = state["recognition_unit_label"]
    bucket_ready = state["bucket_ready"]
    provider_capability_profile = state.get("provider_capability_profile") or {}
    if pending_clip_payloads:
        self.after(
            0,
            lambda recognition_unit_label=recognition_unit_label: self.set_video_copywriting_progress(
                recognition_start + prepare_span,
                "正在批量送入AI模型",
                hint=f"多{recognition_unit_label}成批、多批次并发识别，未完成会保留断点重跑",
                cap=0.91,
                running=True,
            ),
        )
    if pending_clip_payloads:
        provider_capability_profile = self.load_video_copywriting_provider_capability_profile(selected_model, provider)
        if provider_capability_profile:
            self.append_backend_log("已读取接口画像；本轮按当前模型能力选择视频URL、本地 videoBucket、关键帧和结构证据链。")
    bucket_frame_count = sum(
        1
        for item in pending_clip_payloads
        for info in item.get("frame_infos") or []
        if str((info or {}).get("bucket_url") or "").strip()
    )
    bucket_manifest_count = sum(1 for item in pending_clip_payloads if str((item or {}).get("bucket_manifest_url") or "").strip())
    bucket_video_count = sum(1 for item in pending_clip_payloads if str((item or {}).get("bucket_video_url") or "").strip())
    local_video_count = sum(
        1
        for item in pending_clip_payloads
        if str(
            (item or {}).get("native_video_media_local_path")
            or (item or {}).get("bucket_video_local_path")
            or (item or {}).get("local_video_path")
            or ""
        ).strip()
    )
    local_frame_count = sum(
        1
        for item in pending_clip_payloads
        for info in item.get("frame_infos") or []
        if (
            (info or {}).get("local_evidence_ready")
            or str((info or {}).get("local_evidence_path") or "").strip()
            or str((info or {}).get("path") or "").strip()
        )
    )
    local_manifest_count = sum(
        1
        for item in pending_clip_payloads
        if str((item or {}).get("local_manifest_path") or "").strip() or (item or {}).get("local_manifest_available")
    )
    pending_frame_total = sum(len(item.get("frame_infos") or []) for item in pending_clip_payloads)
    if pending_clip_payloads:
        provider_capability_profile = self.apply_video_copywriting_provider_capability_profile(
            task_id,
            pending_clip_payloads,
            selected_model=selected_model,
            provider=provider,
        )
        bucket_frame_count = sum(
            1
            for item in pending_clip_payloads
            for info in item.get("frame_infos") or []
            if str((info or {}).get("bucket_url") or "").strip()
            and not (info or {}).get("bucket_local_retry")
        )
        bucket_manifest_count = sum(
            1
            for item in pending_clip_payloads
            if str((item or {}).get("bucket_manifest_url") or "").strip()
            and not (item or {}).get("bucket_local_retry")
        )
        bucket_video_count = sum(1 for item in pending_clip_payloads if str((item or {}).get("bucket_video_url") or "").strip())
        local_video_count = sum(
            1
            for item in pending_clip_payloads
            if str(
                (item or {}).get("native_video_media_local_path")
                or (item or {}).get("bucket_video_local_path")
                or (item or {}).get("local_video_path")
                or ""
            ).strip()
        )
        local_frame_count = sum(
            1
            for item in pending_clip_payloads
            for info in item.get("frame_infos") or []
            if (
                (info or {}).get("local_evidence_ready")
                or str((info or {}).get("local_evidence_path") or "").strip()
                or str((info or {}).get("path") or "").strip()
            )
        )
        local_manifest_count = sum(
            1
            for item in pending_clip_payloads
            if str((item or {}).get("local_manifest_path") or "").strip() or (item or {}).get("local_manifest_available")
        )
    story_bucket_count, ready_local_story_videos, local_story_video_issues = _inspect_ready_story_bucket_local_videos(
        self,
        pending_clip_payloads,
    )
    if story_bucket_count:
        local_video_count = ready_local_story_videos
        if ready_local_story_videos < story_bucket_count:
            detail = "；".join(local_story_video_issues[:12])
            raise RuntimeError(
                "本地剧情桶 videoBucket 未全量就绪，已停止进入AI，避免缺桶视频冒充识别成功："
                f"本地视频 {ready_local_story_videos}/{story_bucket_count}"
                + (f"；{detail}" if detail else "")
            )
    if pending_clip_payloads and bucket_video_count > 0:
        self.append_backend_log(
            f"远程桶视频预检开始：候选视频 {bucket_video_count}/{pending_count}，模型 {selected_model or '自动'}。"
        )
        video_ai_ok, video_ai_message = self.validate_video_copywriting_ai_remote_video_access(
            pending_clip_payloads,
            selected_model,
            task_id,
        )
        if not video_ai_ok:
            self.append_backend_log(
                f"桶视频路线未启用本轮AI批次，继续使用本地 videoBucket + txt 证据：{redact_ai_secret(video_ai_message)[:180]}",
                level="INFO",
            )
        else:
            self.append_backend_log(
                f"远程桶视频预检完成：{redact_ai_secret(video_ai_message)[:180]}"
            )
    if pending_clip_payloads:
        self.append_backend_log(
            f"正在创建AI批次计划：待识别{recognition_unit_label} {pending_count}/{total}。"
        )
    adaptive_batch_state = self.create_video_copywriting_adaptive_ai_batch_state(pending_clip_payloads)
    self.video_copywriting_adaptive_ai_batch_state = adaptive_batch_state
    self.video_copywriting_adaptive_ai_batch_state_task_id = task_id
    start_max_clips, start_max_frames = self.get_video_copywriting_adaptive_ai_batch_limits(adaptive_batch_state)
    estimated_batches = self.build_video_copywriting_ai_batches(
        pending_clip_payloads,
        max_clips=start_max_clips,
        max_frames=start_max_frames,
    )
    estimated_batch_count = len(estimated_batches)
    if pending_clip_payloads:
        self.append_backend_log(
            f"AI批次计划已生成：预计批次 {estimated_batch_count}，起始档位 {start_max_clips}段/{start_max_frames}帧。"
        )
    max_workers = self.get_video_copywriting_ai_batch_workers(estimated_batch_count, clip_payloads=pending_clip_payloads) if estimated_batches else 1
    worker_override = os.environ.get("SHUYING_AI_BATCH_WORKERS", "").strip()
    profile_for_worker_cache = adaptive_batch_state.get("profile", {}) if isinstance(adaptive_batch_state, dict) else {}
    if pending_clip_payloads and not worker_override and bool(profile_for_worker_cache.get("story_bucket_video_ready")) and estimated_batch_count >= 12:
        try:
            short_bucket_provider_cap = int(profile_for_worker_cache.get("provider_worker_cap") or 1)
        except (TypeError, ValueError):
            short_bucket_provider_cap = 1
        try:
            short_bucket_local_cap = int(profile_for_worker_cache.get("local_hardware_workers") or 1)
        except (TypeError, ValueError):
            short_bucket_local_cap = 1
        try:
            profile_story_worker_cap = int(profile_for_worker_cache.get("adaptive_max_workers") or 1)
        except (TypeError, ValueError):
            profile_story_worker_cap = 1
        short_bucket_cap = max(
            1,
            min(4, short_bucket_provider_cap, short_bucket_local_cap, profile_story_worker_cap, estimated_batch_count),
        )
        if short_bucket_cap > max_workers:
            max_workers = short_bucket_cap
            adaptive_batch_state["current_workers"] = max(
                short_bucket_cap,
                int(adaptive_batch_state.get("current_workers", 1) or 1),
            )
            adaptive_batch_state["max_workers"] = max(
                short_bucket_cap,
                int(adaptive_batch_state.get("max_workers", 1) or 1),
            )
            adaptive_batch_state["last_adjustment"] = f"短剧情桶并发 {short_bucket_cap} 路"
    executor_max_workers = max_workers
    ignore_provider_worker_cache = bool(profile_for_worker_cache.get("ignore_provider_worker_cache"))
    if pending_clip_payloads and not worker_override and not ignore_provider_worker_cache:
        try:
            safe_workers = int((provider_capability_profile or {}).get("safe_workers", 0) or 0)
        except (TypeError, ValueError):
            safe_workers = 0
        try:
            probe_workers = int((provider_capability_profile or {}).get("probe_max_workers", 0) or 0)
        except (TypeError, ValueError):
            probe_workers = 0
        if safe_workers > 0:
            provider_worker_limit = max(1, min(executor_max_workers, max(safe_workers, probe_workers or safe_workers)))
            executor_max_workers = provider_worker_limit
            adaptive_batch_state["provider_worker_limit"] = provider_worker_limit
            adaptive_batch_state["max_workers"] = max(
                1,
                min(
                    int(adaptive_batch_state.get("max_workers", provider_worker_limit) or provider_worker_limit),
                    provider_worker_limit,
                ),
            )
            adaptive_batch_state["current_workers"] = max(
                1,
                min(
                    int(adaptive_batch_state.get("current_workers", safe_workers) or safe_workers),
                    safe_workers,
                    adaptive_batch_state["max_workers"],
                ),
            )
    if pending_clip_payloads:
        executor_max_workers = max(
            1,
            min(
                executor_max_workers,
                max(estimated_batch_count, 1),
                8,
            ),
        )
        adaptive_batch_state["executor_max_workers"] = executor_max_workers
        state_worker_limit = max(1, int(adaptive_batch_state.get("max_workers", executor_max_workers) or executor_max_workers))
        adaptive_batch_state["max_workers"] = max(1, min(state_worker_limit, executor_max_workers))
        max_workers = executor_max_workers
        official_story_worker_limit = story_bucket_worker_limit(
            provider,
            profile_for_worker_cache.get("story_bucket_video_ready"),
            executor_max_workers,
        )
        if official_story_worker_limit < executor_max_workers:
            # The official Gemini video endpoint must receive story-bucket
            # requests serially. Parallel workers create simultaneous TLS
            # handshakes and the aggregate closes them with SSL EOF before
            # model work starts. Keep this transport limit after all adaptive
            # and environment based worker calculations.
            executor_max_workers = official_story_worker_limit
            adaptive_batch_state["executor_max_workers"] = official_story_worker_limit
            adaptive_batch_state["current_workers"] = official_story_worker_limit
            adaptive_batch_state["max_workers"] = official_story_worker_limit
            max_workers = official_story_worker_limit
        if worker_override:
            adaptive_batch_state["current_workers"] = max_workers
            adaptive_batch_state["max_workers"] = max_workers
        adaptive_batch_state["current_workers"] = max(
            1,
            min(
                int(adaptive_batch_state.get("current_workers", max_workers) or max_workers),
                int(adaptive_batch_state.get("max_workers", max_workers) or max_workers),
                max_workers,
                max(estimated_batch_count, 1),
            ),
        )
        if not self.is_video_copywriting_ai_provider_verified(selected_model):
            adaptive_batch_state["provider_probe_workers"] = int(adaptive_batch_state.get("current_workers", 1) or 1)
            profile = adaptive_batch_state.get("profile", {}) if isinstance(adaptive_batch_state, dict) else {}
            default_probe_workers = 2
            first_probe_workers = self.get_video_copywriting_env_int(
                "SHUYING_AI_PROVIDER_PROBE_WORKERS",
                default_probe_workers,
                1,
                4,
            )
            adaptive_batch_state["current_workers"] = max(
                1,
                min(
                    int(first_probe_workers or 1),
                    int(adaptive_batch_state.get("provider_probe_workers", 1) or 1),
                    max_workers,
                    max(estimated_batch_count, 1),
                ),
            )
            adaptive_batch_state["max_workers"] = max(1, min(int(adaptive_batch_state.get("max_workers", max_workers) or max_workers), max_workers))
            if adaptive_batch_state["current_workers"] > 1:
                adaptive_batch_state["last_adjustment"] = f"首批官网API并发探针 {adaptive_batch_state['current_workers']} 路"
        adaptive_batch_state["min_workers"] = max(
            1,
            min(
                int(adaptive_batch_state.get("min_workers", 1) or 1),
                int(adaptive_batch_state.get("current_workers", 1) or 1),
                max_workers,
            ),
        )
        profile = adaptive_batch_state.get("profile", {}) if isinstance(adaptive_batch_state, dict) else {}
        self.append_backend_log(
            "AI并发规划："
            f"执行器 {max_workers} 路 | 起始 {adaptive_batch_state.get('current_workers', 1)} 路 "
            f"| 自适应上限 {adaptive_batch_state.get('max_workers', max_workers)} 路 "
            f"| 本地硬件建议 {profile.get('local_hardware_workers', 1)} 路 "
            f"| 云端上限 {profile.get('provider_worker_cap', max_workers)} 路 "
            f"| 剧情桶视频就绪 {bool(profile.get('story_bucket_video_ready'))}。"
        )
    self.append_video_copywriting_backend_progress(
        "AI批量全感知识别",
        recognition_start + prepare_span,
        (
            (
                f"待识别{recognition_unit_label} {pending_count}/{total} | 已复用 {reused_clips} | 预计批次 {estimated_batch_count} "
                f"| 并发 {self.format_video_copywriting_adaptive_ai_worker_detail(adaptive_batch_state, max_workers)} "
                f"| 档位 {start_max_clips}段/{start_max_frames}帧 "
                f"| 上限 {adaptive_batch_state.get('max_clips', start_max_clips)}段/{adaptive_batch_state.get('max_frames', start_max_frames)}帧 "
                f"| 远程视频 {bucket_video_count}/{pending_count} | 本地视频 {local_video_count}/{pending_count} "
                f"| 图片证据 {bucket_frame_count + local_frame_count}/{pending_frame_total}"
            )
            if pending_clip_payloads
            else f"待识别{recognition_unit_label} 0/{total} | 已复用 {reused_clips} | 全部命中缓存，无需提交AI批次"
        ),
        task_id=task_id,
        force=True,
    )
    if pending_clip_payloads and bucket_video_count <= 0 and local_video_count > 0:
        self.append_backend_log(
            f"未配置或未命中远程桶，本轮使用本地 videoBucket + txt 批量识别：剧情桶 {pending_count}，本地视频 {local_video_count}/{pending_count}。"
        )
    elif pending_clip_payloads and (not bucket_ready or (bucket_frame_count + local_frame_count + bucket_video_count + local_video_count) <= 0):
        self.append_backend_log(
            f"证据包未完整可用：远程视频 {bucket_video_count}/{pending_count}，本地视频 {local_video_count}/{pending_count}，图片证据 {bucket_frame_count + local_frame_count}/{pending_frame_total}。",
            level="ERROR",
        )
    return {
        "adaptive_batch_state": adaptive_batch_state,
        "ai_span": ai_span,
        "bucket_frame_count": bucket_frame_count,
        "bucket_manifest_count": bucket_manifest_count,
        "bucket_ready": bucket_ready,
        "bucket_video_count": bucket_video_count,
        "clip_payloads": clip_payloads,
        "clip_results": clip_results,
        "estimated_batch_count": estimated_batch_count,
        "local_frame_count": local_frame_count,
        "local_manifest_count": local_manifest_count,
        "local_video_count": local_video_count,
        "max_workers": max_workers,
        "pending_clip_payloads": pending_clip_payloads,
        "pending_count": pending_count,
        "pending_frame_total": pending_frame_total,
        "prepare_span": prepare_span,
        "provider_capability_profile": provider_capability_profile,
        "recognition_start": recognition_start,
        "recognition_unit_label": recognition_unit_label,
        "reused_clips": reused_clips,
        "start_max_clips": start_max_clips,
        "start_max_frames": start_max_frames,
        "total": total,
    }

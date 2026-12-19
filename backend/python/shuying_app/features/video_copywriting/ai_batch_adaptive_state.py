# -*- coding: utf-8 -*-
"""Video copywriting adaptive AI batch state creation."""

from __future__ import annotations

VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = 2


def configure_video_copywriting_ai_batch_adaptive_state_dependencies(**deps):
    global VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT
    VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT", VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT)


class VideoCopywritingAIBatchAdaptiveStateMixin:
        def create_video_copywriting_adaptive_ai_batch_state(self, clip_payloads):
            profile = self.get_video_copywriting_ai_batch_profile(clip_payloads)
            max_clips = int(profile.get("max_clips", 1) or 1)
            max_frames = int(profile.get("max_frames", 1) or 1)
            workers = int(profile.get("workers", 1) or 1)
            max_workers = int(profile.get("adaptive_max_workers", workers) or workers)
            ignore_provider_worker_cache = bool(profile.get("ignore_provider_worker_cache"))
            capability_profile = getattr(self, "video_copywriting_provider_capability_profile", {}) or {}
            try:
                cached_frame_limit = int(capability_profile.get("start_frame_limit", 0) or 0)
            except (TypeError, ValueError):
                cached_frame_limit = 0
            if cached_frame_limit > 0 and not ignore_provider_worker_cache:
                max_frames = max(1, min(max_frames, cached_frame_limit))
            min_frames = int(profile.get("adaptive_min_frames", max_frames) or max_frames)
            adaptive_max_frames = int(profile.get("adaptive_max_frames", max_frames) or max_frames)
            if cached_frame_limit > 0 and not ignore_provider_worker_cache:
                min_frames = max(1, min(min_frames, cached_frame_limit))
                adaptive_max_frames = max(max_frames, min(adaptive_max_frames, cached_frame_limit))
            try:
                cached_workers = int(capability_profile.get("safe_workers", 0) or 0)
            except (TypeError, ValueError):
                cached_workers = 0
            try:
                cached_probe_workers = int(capability_profile.get("probe_max_workers", 0) or 0)
            except (TypeError, ValueError):
                cached_probe_workers = 0
            if cached_workers > 0 and not ignore_provider_worker_cache:
                workers = max(1, min(workers, cached_workers))
                max_workers = max(1, min(max_workers, max(cached_workers, cached_probe_workers or cached_workers)))
            try:
                cached_remote_attempts = int(capability_profile.get("remote_min_attempt_limit", 0) or 0)
            except (TypeError, ValueError):
                cached_remote_attempts = 0
            remote_min_attempt_limit = VIDEO_COPYWRITING_AI_REMOTE_MIN_ATTEMPT_LIMIT
            if cached_remote_attempts > 0:
                remote_min_attempt_limit = max(1, min(remote_min_attempt_limit, cached_remote_attempts))
            return {
                "profile": profile,
                "current_clips": max_clips,
                "current_frames": max_frames,
                "min_clips": int(profile.get("adaptive_min_clips", 1) or 1),
                "max_clips": int(profile.get("adaptive_max_clips", max_clips) or max_clips),
                "min_frames": min_frames,
                "max_frames": adaptive_max_frames,
                "current_workers": workers,
                "min_workers": int(profile.get("adaptive_min_workers", 1) or 1),
                "max_workers": max(workers, max_workers),
                "last_stable_workers": max(1, min(workers, max(workers, max_workers))),
                "success_streak": 0,
                "worker_success_streak": 0,
                "failure_streak": 0,
                "submitted_batches": 0,
                "completed_batches": 0,
                "split_failures": 0,
                "remote_fetch_failures": 0,
                "remote_transport_failures": 0,
                "remote_min_transport_failures": 0,
                "remote_min_attempt_limit": remote_min_attempt_limit,
                "successful_items": 0,
                "failed_items": 0,
                "last_adjustment": "初始档位",
                "throttle_reason": "",
            }

        def get_video_copywriting_adaptive_ai_batch_limits(self, state):
            state = state or {}
            return (
                max(1, int(state.get("current_clips", 1) or 1)),
                max(1, int(state.get("current_frames", 1) or 1)),
            )

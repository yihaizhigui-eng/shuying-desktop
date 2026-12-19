# -*- coding: utf-8 -*-
"""Video copywriting adaptive AI batch outcome recording."""

from __future__ import annotations


class VideoCopywritingAIBatchAdaptiveOutcomeMixin:
    def record_video_copywriting_adaptive_ai_batch_outcome(self, state, succeeded, batch_size=0, split_retry=False, running_workers=None):
        if not isinstance(state, dict):
            return
        state["completed_batches"] = int(state.get("completed_batches", 0) or 0) + 1
        try:
            batch_size = max(int(batch_size or 0), 0)
        except (TypeError, ValueError):
            batch_size = 0
        if succeeded and not split_retry:
            state["successful_items"] = int(state.get("successful_items", 0) or 0) + max(batch_size, 1)
            state["success_streak"] = int(state.get("success_streak", 0) or 0) + 1
            state["worker_success_streak"] = int(state.get("worker_success_streak", 0) or 0) + 1
            state["failure_streak"] = 0
            old_workers = int(state.get("current_workers", 1) or 1)
            try:
                observed_workers = max(1, int(running_workers or 0))
            except (TypeError, ValueError):
                observed_workers = 0
            if observed_workers <= 0:
                observed_workers = old_workers
            state["last_stable_workers"] = max(
                1,
                max(
                    int(state.get("last_stable_workers", 1) or 1),
                    observed_workers,
                ),
            )
            try:
                executor_workers = max(1, int(state.get("executor_max_workers", state.get("max_workers", old_workers)) or old_workers))
            except (TypeError, ValueError):
                executor_workers = old_workers
            try:
                current_max_workers = max(1, int(state.get("max_workers", old_workers) or old_workers))
            except (TypeError, ValueError):
                current_max_workers = old_workers
            allow_worker_increase = state["worker_success_streak"] >= 2
            if (
                allow_worker_increase
                and current_max_workers < executor_workers
                and old_workers >= current_max_workers
            ):
                state["max_workers"] = min(executor_workers, current_max_workers + 1)
                state["worker_success_streak"] = 0
            elif allow_worker_increase:
                state["worker_success_streak"] = 0
            if state["success_streak"] >= 3:
                old_clips = int(state.get("current_clips", 1) or 1)
                old_frames = int(state.get("current_frames", 1) or 1)
                next_clips = min(int(state.get("max_clips", old_clips) or old_clips), old_clips + 1)
                next_frames = min(int(state.get("max_frames", old_frames) or old_frames), max(old_frames + 48, int(old_frames * 1.18)))
                state["current_clips"] = max(1, next_clips)
                state["current_frames"] = max(1, next_frames)
                if next_clips != old_clips or next_frames != old_frames:
                    state["success_streak"] = 0
            current_workers = int(state.get("current_workers", 1) or 1)
            max_workers = int(state.get("max_workers", current_workers) or current_workers)
            if allow_worker_increase:
                state["current_workers"] = max(1, min(max_workers, current_workers + 1))
            else:
                state["current_workers"] = max(1, min(max_workers, current_workers))
            if int(state.get("current_workers", old_workers) or old_workers) > old_workers:
                state["last_adjustment"] = f"连续稳定，AI并发升到 {state['current_workers']}"
            elif int(state.get("max_workers", max_workers) or max_workers) > current_max_workers:
                state["last_adjustment"] = f"连续稳定，开启 {state['max_workers']} 并发探测"
            else:
                state["last_adjustment"] = "批次稳定完成，保持当前档位"
            state["throttle_reason"] = ""
            return
        state["failure_streak"] = int(state.get("failure_streak", 0) or 0) + 1
        state["success_streak"] = 0
        state["worker_success_streak"] = 0
        state["failed_items"] = int(state.get("failed_items", 0) or 0) + max(batch_size, 1)
        if split_retry:
            state["split_failures"] = int(state.get("split_failures", 0) or 0) + 1
        profile = state.get("profile", {}) if isinstance(state.get("profile"), dict) else {}
        old_clips = int(state.get("current_clips", 1) or 1)
        old_frames = int(state.get("current_frames", 1) or 1)
        old_workers = int(state.get("current_workers", 1) or 1)
        try:
            observed_workers = max(1, int(running_workers or 0))
        except (TypeError, ValueError):
            observed_workers = 0
        if observed_workers <= 0:
            observed_workers = old_workers
        try:
            last_stable_workers = max(1, int(state.get("last_stable_workers", 1) or 1))
        except (TypeError, ValueError):
            last_stable_workers = 1
        shrink_by = 2 if state["failure_streak"] >= 2 else 1
        next_clips = max(int(state.get("min_clips", 1) or 1), old_clips - shrink_by)
        next_frames = max(int(state.get("min_frames", 1) or 1), min(old_frames - 48, int(old_frames * 0.72)))
        if batch_size and batch_size <= 2:
            next_clips = min(next_clips, max(1, int(batch_size)))
        if profile.get("story_bucket_ready"):
            next_clips = max(1, int(state.get("min_clips", 1) or 1))
        state["current_clips"] = max(1, next_clips)
        state["current_frames"] = max(1, next_frames)
        min_workers = int(state.get("min_workers", 1) or 1)
        if observed_workers > last_stable_workers:
            next_workers = last_stable_workers
        else:
            next_workers = observed_workers - 1
        state["current_workers"] = max(1, max(min_workers, next_workers))
        state["throttle_reason"] = "批次拆分/补跑"
        if state["current_workers"] < old_workers or state["current_frames"] < old_frames or state["current_clips"] < old_clips:
            if profile.get("story_bucket_ready"):
                state["last_adjustment"] = f"剧情桶失败，已降到 {state['current_workers']}并发"
            else:
                state["last_adjustment"] = (
                    f"已自动调度到 {state['current_clips']}段/{state['current_frames']}帧/"
                    f"{state['current_workers']}并发"
                )
        else:
            state["last_adjustment"] = "自动调度保持当前安全档"

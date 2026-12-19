# -*- coding: utf-8 -*-
"""Adaptive concurrent execution for full-recognition AI batches."""

from __future__ import annotations

import concurrent.futures
import time
from collections import deque

from .full_recognition_ai_result import handle_video_copywriting_ai_batch_result
from .full_recognition_config import redact_ai_secret
from .recognition_errors import VideoCopywritingRecognitionFatalError


def refresh_video_copywriting_ai_batch_start_progress(self, task_id, ctx):
    clip_results = ctx["clip_results"]
    total = ctx["total"]
    recognition_start = ctx["recognition_start"]
    prepare_span = ctx["prepare_span"]
    ai_span = ctx["ai_span"]
    reused_clips = ctx["reused_clips"]
    pending_clip_payloads = ctx["pending_clip_payloads"]
    estimated_batch_count = ctx["estimated_batch_count"]
    start_max_clips = ctx["start_max_clips"]
    start_max_frames = ctx["start_max_frames"]
    adaptive_batch_state = ctx["adaptive_batch_state"]
    max_workers = ctx["max_workers"]
    self.refresh_video_copywriting_ai_total_progress(
        clip_results,
        total,
        recognition_start,
        prepare_span,
        ai_span,
        reused_clips,
        task_id,
        detail=(
            (
                f"预计批次 {estimated_batch_count} | 自适应 {start_max_clips}段/{start_max_frames}帧 "
                f"| 并发 {self.format_video_copywriting_adaptive_ai_worker_detail(adaptive_batch_state, max_workers)}"
            )
            if pending_clip_payloads
            else "全部命中缓存，无需提交AI批次"
        ),
        force=True,
    )


def submit_video_copywriting_adaptive_ai_batches(
    self,
    executor,
    video_path,
    selected_model,
    task_id,
    ctx,
    pending_ai_items,
    future_to_batch,
    future_to_meta=None,
):
    adaptive_batch_state = ctx["adaptive_batch_state"]
    max_workers = ctx["max_workers"]
    total = ctx["total"]
    recognition_start = ctx["recognition_start"]
    prepare_span = ctx["prepare_span"]
    target_workers = max(
        1,
        min(
            int(adaptive_batch_state.get("current_workers", max_workers) or max_workers),
            max_workers,
        ),
    )
    initial_inflight = len(future_to_batch)
    planned_batches = []
    if self.is_video_copywriting_ai_provider_blocked(selected_model, task_id=task_id):
        return
    while pending_ai_items and initial_inflight + len(planned_batches) < target_workers:
        if self.is_video_copywriting_ai_provider_blocked(selected_model, task_id=task_id):
            return
        batch_max_clips, batch_max_frames = self.get_video_copywriting_adaptive_ai_batch_limits(adaptive_batch_state)
        batch = self.build_video_copywriting_ai_batch_from_queue(pending_ai_items, batch_max_clips, batch_max_frames)
        if not batch:
            break
        batch_label = self.format_video_copywriting_batch_label(batch)
        batch_model = selected_model
        planned_batches.append((batch, batch_label, batch_model, batch_max_clips, batch_max_frames))

    actual_running_workers = max(1, initial_inflight + len(planned_batches))
    for planned_offset, (batch, batch_label, batch_model, batch_max_clips, batch_max_frames) in enumerate(planned_batches, start=1):
        adaptive_batch_state["submitted_batches"] = int(adaptive_batch_state.get("submitted_batches", 0) or 0) + 1
        submitted_workers = initial_inflight + planned_offset
        for batch_item in batch:
            if isinstance(batch_item, dict):
                batch_item["_ai_running_workers"] = actual_running_workers
                batch_item["_ai_target_workers"] = target_workers
                batch_item["_ai_submitted_workers"] = submitted_workers
                batch_item["_ai_batch_frame_limit"] = batch_max_frames
        future = executor.submit(
            self.recognize_video_copywriting_clip_batch,
            video_path,
            batch,
            total,
            batch_model,
            task_id,
        )
        future_to_batch[future] = batch
        if future_to_meta is not None:
            future_to_meta[future] = {
                "batch": batch,
                "batch_label": batch_label,
                "submitted_at": time.monotonic(),
                "last_progress_at": 0.0,
                "target_workers": target_workers,
            }
        self.append_video_copywriting_backend_progress(
            "AI批量全感知识别",
            getattr(self, "backend_live_progress_target_ratio", recognition_start + prepare_span),
            (
                f"提交批次 {batch_label} | 档位 {batch_max_clips}段/{batch_max_frames}帧 "
                f"| 并发 {len(future_to_batch)}/{target_workers} | 待提交 {len(pending_ai_items)}"
            ),
            task_id=task_id,
            force=True,
            task_key=f"ai-adaptive-submit-{batch_label}",
        )


def execute_video_copywriting_full_recognition_ai_batches(self, video_path, selected_model, task_id, ctx):
    pending_clip_payloads = ctx["pending_clip_payloads"]
    if not pending_clip_payloads:
        return True

    adaptive_batch_state = ctx["adaptive_batch_state"]
    max_workers = ctx["max_workers"]
    recognition_start = ctx["recognition_start"]
    prepare_span = ctx["prepare_span"]
    pending_ai_items = deque(pending_clip_payloads)
    future_to_batch = {}
    future_to_meta = {}
    wait_poll_seconds = self.get_video_copywriting_env_int("SHUYING_AI_BATCH_WAIT_POLL_SECONDS", 6, 2, 30)
    slow_seconds = self.get_video_copywriting_env_int("SHUYING_AI_BATCH_SLOW_SECONDS", 90, 30, 600)
    slow_fanout_limit = self.get_video_copywriting_env_int("SHUYING_AI_SLOW_FANOUT_MAX", 2, 0, 4)

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    shutdown_wait = True

    def stop_pending_futures(wait=False):
        nonlocal shutdown_wait
        shutdown_wait = bool(wait)
        for pending in future_to_batch:
            pending.cancel()
        executor.shutdown(wait=bool(wait), cancel_futures=True)

    def persist_running_successes_after_failure(failed_batch_label):
        nonlocal shutdown_wait
        pending_ai_items.clear()
        remaining = list(future_to_batch.items())
        for pending, _batch in remaining:
            pending.cancel()
        shutdown_wait = True
        executor.shutdown(wait=True, cancel_futures=True)
        saved_batches = 0
        saved_clips = 0
        for pending, batch in remaining:
            future_to_batch.pop(pending, None)
            future_to_meta.pop(pending, None)
            if pending.cancelled():
                continue
            batch_label = self.format_video_copywriting_batch_label(batch)
            try:
                batch_results = pending.result()
                before_saved_clips = len(ctx["clip_results"])
                batch_clean = handle_video_copywriting_ai_batch_result(
                    self,
                    video_path,
                    selected_model,
                    task_id,
                    batch,
                    batch_results,
                    ctx,
                    used_split_retry=False,
                )
            except Exception as inflight_error:
                self.append_backend_log(
                    f"AI批次[{batch_label}] 在批次 {failed_batch_label} 失败后结束，但未形成可保存结果："
                    f"{redact_ai_secret(str(inflight_error) or inflight_error.__class__.__name__)[:180]}",
                    level="WARN",
                )
                continue
            if batch_clean:
                saved_batches += 1
                saved_clips += max(0, len(ctx["clip_results"]) - before_saved_clips)
        if saved_batches:
            self.append_backend_log(
                f"AI批次[{failed_batch_label}] 失败后已保存另外 {saved_batches} 个在途成功批次/"
                f"{saved_clips} 个剧情桶，供下次断点续跑；本轮仍判定失败且不生成残缺证据包。",
                level="WARN",
            )
        return saved_batches

    try:
        submit_video_copywriting_adaptive_ai_batches(
            self,
            executor,
            video_path,
            selected_model,
            task_id,
            ctx,
            pending_ai_items,
            future_to_batch,
            future_to_meta,
        )
        while future_to_batch:
            if task_id != self.video_copywriting_task_id:
                stop_pending_futures(wait=False)
                return False
            if self.is_video_copywriting_ai_provider_blocked(selected_model, task_id=task_id):
                stop_pending_futures(wait=False)
                reason = self.get_video_copywriting_ai_provider_block_reason()
                self.append_backend_log(
                    f"AI批量识别已停止：当前 AI 通道不可用，保留已完成剧情桶并等待下次断点续跑。{redact_ai_secret(reason)[:180]}",
                    level="ERROR",
                )
                return False
            done_futures, _ = concurrent.futures.wait(
                tuple(future_to_batch.keys()),
                timeout=wait_poll_seconds,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            if not done_futures:
                now = time.monotonic()
                metas = [meta for future, meta in future_to_meta.items() if future in future_to_batch]
                oldest_meta = max(
                    metas,
                    key=lambda meta: now - float(meta.get("submitted_at", now) or now),
                ) if metas else {}
                elapsed = int(max(0.0, now - float(oldest_meta.get("submitted_at", now) or now)))
                batch_label = str(oldest_meta.get("batch_label") or "-")
                last_progress_at = float(oldest_meta.get("last_progress_at", 0.0) or 0.0)
                if now - last_progress_at >= max(wait_poll_seconds, 1):
                    oldest_meta["last_progress_at"] = now
                    detail_prefix = "慢请求观察" if elapsed >= slow_seconds else "等待模型"
                    self.append_video_copywriting_backend_progress(
                        "AI批量全感知识别",
                        getattr(self, "backend_live_progress_target_ratio", recognition_start + prepare_span),
                        (
                            f"{detail_prefix} {elapsed}s | 批次 {batch_label} | 运行中 {len(future_to_batch)}/"
                            f"{max_workers} | 已完成 {len(ctx['clip_results'])}/{ctx['total']} | 待提交 {len(pending_ai_items)}"
                        ),
                        task_id=task_id,
                        force=True,
                        task_key="ai-adaptive-waiting",
                    )
                profile = adaptive_batch_state.get("profile", {}) if isinstance(adaptive_batch_state, dict) else {}
                if (
                    elapsed >= slow_seconds
                    and pending_ai_items
                    and slow_fanout_limit > 0
                    and profile.get("story_bucket_ready")
                ):
                    try:
                        current_workers = int(adaptive_batch_state.get("current_workers", 1) or 1)
                    except (TypeError, ValueError):
                        current_workers = 1
                    try:
                        allowed_workers = min(
                            int(adaptive_batch_state.get("max_workers", max_workers) or max_workers),
                            max_workers,
                        )
                    except (TypeError, ValueError):
                        allowed_workers = max_workers
                    slow_fanout_count = int(adaptive_batch_state.get("slow_fanout_count", 0) or 0)
                    if current_workers < allowed_workers and slow_fanout_count < slow_fanout_limit:
                        adaptive_batch_state["current_workers"] = min(allowed_workers, current_workers + 1)
                        adaptive_batch_state["slow_fanout_count"] = slow_fanout_count + 1
                        adaptive_batch_state["last_adjustment"] = (
                            f"慢请求补位，临时扩展到 {adaptive_batch_state['current_workers']} 并发"
                        )
                        self.append_video_copywriting_backend_progress(
                            "AI批量全感知识别",
                            getattr(self, "backend_live_progress_target_ratio", recognition_start + prepare_span),
                            (
                                f"慢请求补位 | 并发 {current_workers}->{adaptive_batch_state['current_workers']} "
                                f"| 待提交 {len(pending_ai_items)}"
                            ),
                            task_id=task_id,
                            force=True,
                            task_key="ai-adaptive-slow-fanout",
                        )
                        submit_video_copywriting_adaptive_ai_batches(
                            self,
                            executor,
                            video_path,
                            selected_model,
                            task_id,
                            ctx,
                            pending_ai_items,
                            future_to_batch,
                            future_to_meta,
                        )
                continue
            for future in done_futures:
                batch = future_to_batch.pop(future, [])
                future_to_meta.pop(future, None)
                batch_label = self.format_video_copywriting_batch_label(batch)
                used_split_retry = False
                try:
                    batch_results = future.result()
                except VideoCopywritingRecognitionFatalError as batch_error:
                    persist_running_successes_after_failure(batch_label)
                    message = redact_ai_secret(str(batch_error) or batch_error.__class__.__name__)
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 已判定整体识别失败，停止剩余批次：{message[:240]}",
                        level="ERROR",
                    )
                    self.after(
                        0,
                        lambda message=message: self.finish_video_copywriting_recognition(
                            task_id,
                            False,
                            message,
                        ),
                    )
                    raise
                except Exception as batch_error:
                    persist_running_successes_after_failure(batch_label)
                    message = redact_ai_secret(str(batch_error) or batch_error.__class__.__name__)
                    self.append_backend_log(
                        f"AI批次[{batch_label}] 失败，已停止剩余批次：{message[:240]}",
                        level="ERROR",
                    )
                    self.after(
                        0,
                        lambda message=message, batch_label=batch_label: self.finish_video_copywriting_recognition(
                            task_id,
                            False,
                            f"AI批次[{batch_label}] 失败：{message[:240]}",
                        ),
                    )
                    raise VideoCopywritingRecognitionFatalError(
                        f"AI批次[{batch_label}] 失败：{message[:240]}"
                    ) from batch_error
                batch_clean = handle_video_copywriting_ai_batch_result(
                    self,
                    video_path,
                    selected_model,
                    task_id,
                    batch,
                    batch_results,
                    ctx,
                    used_split_retry=used_split_retry,
                )
                if self.is_video_copywriting_ai_provider_blocked(selected_model, task_id=task_id):
                    stop_pending_futures(wait=False)
                    return False
                if batch_clean and not self.is_video_copywriting_ai_provider_verified(selected_model):
                    self.mark_video_copywriting_ai_provider_verified(selected_model, task_id=task_id)
                    probe_workers = int(adaptive_batch_state.get("provider_probe_workers", 0) or 0)
                    if probe_workers > 1:
                        adaptive_batch_state["current_workers"] = max(
                            1,
                            min(
                                probe_workers,
                                int(adaptive_batch_state.get("max_workers", max_workers) or max_workers),
                                max_workers,
                            ),
                        )
                    adaptive_batch_state["last_adjustment"] = "首批探针通过，恢复自适应并发"
                try:
                    batch_running_workers = max(
                        int((item or {}).get("_ai_running_workers", 0) or 0)
                        for item in batch
                    ) if batch else 0
                except (TypeError, ValueError):
                    batch_running_workers = 0
                self.record_video_copywriting_adaptive_ai_batch_outcome(
                    adaptive_batch_state,
                    batch_clean,
                    batch_size=len(batch),
                    split_retry=False,
                    running_workers=batch_running_workers,
                )
                self.get_video_copywriting_adaptive_ai_batch_limits(adaptive_batch_state)
                self.append_video_copywriting_backend_progress(
                    "AI批量全感知识别",
                    getattr(self, "backend_live_progress_target_ratio", recognition_start + prepare_span),
                    "自适应状态 | "
                    + self.format_video_copywriting_adaptive_ai_state_detail(
                        adaptive_batch_state,
                        pending_count=len(pending_ai_items),
                        max_workers=max_workers,
                    ),
                    task_id=task_id,
                    force=True,
                    task_key="ai-adaptive-state",
                )
            submit_video_copywriting_adaptive_ai_batches(
                self,
                executor,
                video_path,
                selected_model,
                task_id,
                ctx,
                pending_ai_items,
                future_to_batch,
                future_to_meta,
            )
    finally:
        executor.shutdown(wait=shutdown_wait, cancel_futures=True)
    return True

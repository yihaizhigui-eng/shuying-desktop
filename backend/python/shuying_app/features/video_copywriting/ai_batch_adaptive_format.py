# -*- coding: utf-8 -*-
"""Video copywriting adaptive AI state display formatting."""

from __future__ import annotations


class VideoCopywritingAIBatchAdaptiveFormatMixin:
        def format_video_copywriting_adaptive_ai_worker_detail(self, state, max_workers=None):
            state = state or {}
            try:
                current_workers = max(1, int(state.get("current_workers", 1) or 1))
            except (TypeError, ValueError):
                current_workers = 1
            try:
                safe_max_workers = max(1, int(state.get("max_workers", current_workers) or current_workers))
            except (TypeError, ValueError):
                safe_max_workers = current_workers
            try:
                executor_workers = max(1, int(max_workers if max_workers is not None else state.get("executor_max_workers", safe_max_workers) or safe_max_workers))
            except (TypeError, ValueError):
                executor_workers = safe_max_workers
            detail = f"{current_workers}/{safe_max_workers}"
            if executor_workers > safe_max_workers:
                detail += f"（探测上限{executor_workers}）"
            return detail

        def format_video_copywriting_adaptive_ai_state_detail(self, state, pending_count=0, max_workers=None):
            state = state or {}
            try:
                max_workers = int(max_workers if max_workers is not None else state.get("max_workers", 1) or 1)
            except (TypeError, ValueError):
                max_workers = 1
            parts = [
                f"已完成批次 {int(state.get('completed_batches', 0) or 0)}",
                f"当前 {int(state.get('current_clips', 1) or 1)}段/{int(state.get('current_frames', 1) or 1)}帧",
                f"并发 {self.format_video_copywriting_adaptive_ai_worker_detail(state, max_workers)}",
                f"待提交 {max(int(pending_count or 0), 0)}",
            ]
            success_items = int(state.get("successful_items", 0) or 0)
            failed_items = int(state.get("failed_items", 0) or 0)
            if success_items or failed_items:
                parts.append(f"稳定 {success_items} / 补跑 {failed_items}")
            remote_fetch = int(state.get("remote_fetch_failures", 0) or 0)
            remote_transport = int(state.get("remote_transport_failures", 0) or 0)
            split_failures = int(state.get("split_failures", 0) or 0)
            if remote_fetch or remote_transport or split_failures:
                parts.append(f"自动调度 桶{remote_fetch}/网关{remote_transport}/补跑{split_failures}")
            adjustment = str(state.get("last_adjustment") or "").strip()
            if adjustment:
                parts.append(adjustment)
            return " | ".join(parts)

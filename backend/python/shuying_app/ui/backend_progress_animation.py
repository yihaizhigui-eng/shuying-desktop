# -*- coding: utf-8 -*-
"""Backend progress animation helpers."""

from __future__ import annotations

import re
import threading
import time
import tkinter as tk
from datetime import datetime

from shuying_app.ui.components.widgets import AvatarIcon, NavCard, ProviderChoiceButton, TopFlowItem

_deps = {}


def configure_backend_progress_animation_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"backend console dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class BackendProgressAnimationMixin:
        def schedule_backend_live_progress_animation(self):
            if getattr(self, "backend_live_progress_job", None):
                return
            try:
                self.backend_live_progress_job = self.after(180, self.animate_backend_live_progress)
            except tk.TclError:
                self.backend_live_progress_job = None

        def cancel_backend_live_progress_animation(self):
            job = getattr(self, "backend_live_progress_job", None)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
            self.backend_live_progress_job = None

        def animate_backend_live_progress(self):
            self.backend_live_progress_job = None
            now = time.monotonic()
            with getattr(self, "backend_log_lock", threading.Lock()):
                has_stage = bool(str(getattr(self, "backend_live_progress_stage", "") or "").strip())
                current = max(0.0, min(float(getattr(self, "backend_live_progress_ratio", 0.0) or 0.0), 1.0))
                raw_target = getattr(self, "backend_live_progress_target_ratio", current)
                target = current if raw_target is None else max(0.0, min(float(raw_target), 1.0))
                raw_cap = getattr(self, "backend_live_progress_cap_ratio", target)
                cap = target if raw_cap is None else max(target, min(float(raw_cap), 1.0))
                last_at = float(getattr(self, "backend_live_progress_last_animation_at", 0.0) or 0.0)
                elapsed = max(0.08, min(now - last_at, 0.45)) if last_at > 0 else 0.18
                self.backend_live_progress_last_animation_at = now
                can_soft_advance = False
                if has_stage and current >= target and target < cap:
                    reserve = 0.0 if cap >= 0.999 else 0.006
                    soft_cap = max(target, cap - reserve)
                    if target < soft_cap:
                        target = min(soft_cap, target + max(0.00008, 0.006 * elapsed))
                        can_soft_advance = target < soft_cap
                        self.backend_live_progress_target_ratio = target
                        self.backend_live_progress_text_dirty = True
                if has_stage and current < target:
                    gap = target - current
                    max_rate = 0.018 if target < 0.94 else 0.026
                    step_cap = max(0.001, max_rate * elapsed)
                    step = min(max(gap * 0.12, 0.0008), step_cap)
                    current = min(target, current + step)
                    self.backend_live_progress_ratio = current
                    self.backend_live_progress_text_dirty = True
                    if hasattr(self, "rebuild_backend_live_progress_text_if_needed"):
                        self.rebuild_backend_live_progress_text_if_needed(min_interval=0.65)
                    else:
                        self.backend_live_progress_text = self.build_backend_live_progress_text()
                elif has_stage:
                    if hasattr(self, "rebuild_backend_live_progress_text_if_needed"):
                        self.rebuild_backend_live_progress_text_if_needed(min_interval=0.65)
                    else:
                        self.backend_live_progress_text = self.build_backend_live_progress_text()
            if hasattr(self, "request_backend_console_refresh"):
                self.request_backend_console_refresh(650)
            else:
                self.refresh_backend_console_text()
            if has_stage and (current < target or can_soft_advance):
                self.schedule_backend_live_progress_animation()

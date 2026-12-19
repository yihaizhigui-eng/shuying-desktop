# -*- coding: utf-8 -*-
"""Wash result text and export action state helpers."""

from __future__ import annotations

import tkinter as tk

from shuying_app.features.ai_metrics import split_script_metrics_block, strip_incomplete_script_metrics_block

_deps = {}


def configure_wash_ui_state_output_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash UI state dependency not configured: {name}")
    return value


def rounded_gradient_rect(*args, **kwargs):
    return _dep("rounded_gradient_rect")(*args, **kwargs)


def rounded_rect(*args, **kwargs):
    return _dep("rounded_rect")(*args, **kwargs)

class WashUIStateOutputMixin:
    def get_visible_wash_output_text(self, text):
        clean = strip_incomplete_script_metrics_block(str(text or ""))
        clean, _metrics = split_script_metrics_block(clean)
        return clean.strip()

    def get_wash_output_live_stats(self, text):
        clean = self.get_visible_wash_output_text(text)
        if not clean:
            return 0, 0
        lines = [line for line in clean.splitlines() if str(line or "").strip()]
        try:
            chars = self.count_wash_text_chars(clean)
        except Exception:
            chars = len("".join(clean.split()))
        return len(lines), chars

    def get_wash_output_stats_state(self, label_text=None):
        label = str(label_text or "")
        if "生成失败" in label:
            return "error"
        if "处理完成" in label or "最终质检完成" in label:
            return "done"
        if getattr(self, "wash_running", False) or getattr(self, "selected_running", False):
            return "running"
        return "idle"

    def update_generated_stats_label(self, label, text=None, state="idle"):
        if label is None or not label.winfo_exists():
            return
        if text is None:
            text = self.get_wash_output_text()
        lines, chars = self.get_wash_output_live_stats(text)
        state_text = str(state or "idle")
        if state_text == "running":
            display = f"实时生成 {lines} 行 / {chars} 字"
            color = "#ffd863"
        elif state_text == "done":
            display = f"生成完成 {lines} 行 / {chars} 字"
            color = "#66f2a6"
        elif state_text == "error":
            display = f"生成中断 {lines} 行 / {chars} 字"
            color = self.colors.get("red", "#ff5c86")
        else:
            display = f"已生成 {lines} 行 / {chars} 字"
            color = self.colors.get("muted", "#8fa4bf")
        label.configure(text=display, fg=color)

    def update_selected_generated_stats(self, text=None, state="idle"):
        label = getattr(self, "selected_generated_stats_label", None)
        self.update_generated_stats_label(label, text=text, state=state)

    def update_wash_generated_stats(self, text=None, state="idle"):
        label = getattr(self, "wash_generated_stats_label", None)
        self.update_generated_stats_label(label, text=text, state=state)

    def get_wash_output_text(self):
        if hasattr(self, "result_editor") and self.result_editor.winfo_exists():
            return self.result_editor.get("1.0", tk.END).strip()
        return self.wash_last_result.strip()

    def get_ai_rewrite_context_text(self):
        output = self.get_wash_output_text()
        if output:
            return output

        getter = getattr(self, "get_script", None)
        if callable(getter):
            try:
                script = str(getter() or "").strip()
            except Exception:
                script = ""
            if script:
                return script

        editor = getattr(self, "editor", None)
        if editor is not None:
            try:
                if editor.winfo_exists():
                    return editor.get("1.0", tk.END).strip()
            except Exception:
                return ""
        return ""

    def has_ai_rewrite_context(self):
        return bool(self.get_ai_rewrite_context_text())

    def has_exportable_wash_result(self):
        return bool(getattr(self, "wash_result_ready", False) and self.get_wash_output_text())

    def update_wash_output_actions(self):
        enabled = self.has_exportable_wash_result()
        state = tk.NORMAL if enabled else tk.DISABLED
        for name in ("wash_export_button", "wash_top_export_button", "wash_header_export_button", "selected_export_button"):
            button = getattr(self, name, None)
            if button is not None and button.winfo_exists():
                button.configure(state=state)
        busy = (
            getattr(self, "wash_running", False)
            or getattr(self, "selected_running", False)
            or getattr(self, "ai_rewrite_running", False)
        )
        rewrite_enabled = self.has_ai_rewrite_context()
        rewrite_state = tk.NORMAL if rewrite_enabled and not busy else tk.DISABLED
        for name in ("wash_ai_rewrite_button", "selected_ai_rewrite_button"):
            button = getattr(self, name, None)
            if button is not None and button.winfo_exists():
                button.configure(state=rewrite_state)

    def set_wash_output_text(self, text, label_text=None, label_color=None):
        if label_text == "修改后：处理完成":
            job = getattr(self, "wash_partial_output_job", None)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
            self.wash_partial_output_job = None
            self.wash_pending_partial_output = None
        text = self.normalize_voiceover_numbers(self.get_visible_wash_output_text(text))
        self.wash_last_result = text
        if hasattr(self, "result_editor") and self.result_editor.winfo_exists():
            self.result_editor.configure(state=tk.NORMAL)
            self.result_editor.delete("1.0", tk.END)
            if text:
                self.result_editor.insert("1.0", text)
            self.result_editor.configure(state=tk.DISABLED)
            self.result_editor.see(tk.END)
            self.draw_wash_result_scrollbar()
        if label_text == "修改后：处理完成":
            label_text = self.format_wash_result_label(text)
        if label_text is not None:
            self.set_wash_result_label(label_text, label_color)
        state = self.get_wash_output_stats_state(label_text)
        label_text_value = str(label_text or "")
        if label_text_value.startswith("精选成稿") or getattr(self, "active_module", "") == "selected":
            self.update_selected_generated_stats(text, state=state)
        else:
            self.update_wash_generated_stats(text, state=state)
        self.update_wash_output_actions()

    def clear_wash_output(self, label_text="修改后：等待生成"):
        self.wash_result_ready = False
        self.set_wash_output_text("", label_text=label_text, label_color=self.colors["muted"])

    def publish_wash_partial_output(self, task_id, text):
        if task_id != self.wash_task_id:
            return
        self.wash_pending_partial_output = (task_id, str(text or ""))
        if getattr(self, "wash_partial_output_job", None):
            return
        self.wash_partial_output_job = self.after(120, self.flush_wash_partial_output)

    def flush_wash_partial_output(self):
        self.wash_partial_output_job = None
        payload = getattr(self, "wash_pending_partial_output", None)
        self.wash_pending_partial_output = None
        if not payload:
            return
        task_id, text = payload
        if task_id != self.wash_task_id:
            return
        if hasattr(self, "get_wash_live_result_label_text"):
            label_text = self.get_wash_live_result_label_text()
        else:
            label_text = "修改后：实时生成中"
        self.set_wash_output_text(text, label_text=label_text, label_color="#ffd863")

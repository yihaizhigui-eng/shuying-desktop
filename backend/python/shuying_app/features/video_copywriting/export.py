# -*- coding: utf-8 -*-
"""Video copywriting export formatting and increment ratio display helpers."""

from __future__ import annotations

import json
import re
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from shuying_app.config.export_locations import default_export_directory, try_remember_export_path
from shuying_app.features.ai_metrics import merge_script_metrics


class VideoCopywritingExportMixin:
    VIDEO_COPYWRITING_INCREMENT_RATIO_UI_TIMEOUT_MS = 12000

    def get_video_copywriting_exportable_script(self):
        return str(getattr(self, "video_copywriting_last_script", "") or "").strip()

    def get_video_copywriting_current_script_char_count(self):
        script = self.get_video_copywriting_exportable_script()
        if not script:
            return 0
        if hasattr(self, "count_video_copywriting_script_chars"):
            try:
                return int(self.count_video_copywriting_script_chars(script) or 0)
            except Exception:
                pass
        return len(re.sub(r"\s+", "", script))

    def refresh_video_copywriting_script_word_count_label(self):
        if (
            not hasattr(self, "video_copywriting_script_word_count_label")
            or not self.video_copywriting_script_word_count_label.winfo_exists()
        ):
            return
        char_count = self.get_video_copywriting_current_script_char_count()
        if char_count <= 0:
            self.video_copywriting_script_word_count_label.configure(text="当前文案字数：--", fg="#8fa4bf")
            return
        self.video_copywriting_script_word_count_label.configure(
            text=f"当前文案字数：{char_count:,}",
            fg="#43d5ff",
        )

    def format_video_copywriting_export_script(self, text, preserve_increment_labels=False):
        raw = str(text or "").strip()
        if not raw:
            return ""
        if hasattr(self, "normalize_video_copywriting_dialogue_line_markup"):
            raw = self.normalize_video_copywriting_dialogue_line_markup(raw)
        raw = self.normalize_video_copywriting_split_dialogue_role_lines(raw)
        raw = raw.replace("平安所以", "平安。\n所以")
        raw = re.sub(r"(\[[^\]\n]{1,40}\])\s*[:：]\s*", r"\1", raw)
        raw = self.normalize_video_copywriting_inline_dialogue_layout(raw)
        raw = self.normalize_video_copywriting_split_dialogue_role_lines(raw)
        output = []
        pending = []
        max_voiceover_chars = 220
        protected_tail_lines = (
            "故事到这里就结束了",
        )

        def flush_pending():
            if not pending:
                return
            paragraph = "".join(pending).strip()
            pending.clear()
            if not paragraph:
                return
            if self.count_wash_text_chars(paragraph) <= max_voiceover_chars:
                output.append(paragraph.strip())
                return
            parts = [
                part.strip()
                for part in re.findall(r"[^。！？!?\n]+(?:[。！？!?]+[”\"'’」』]?|$)", paragraph)
                if part and part.strip()
            ] or [paragraph]
            packed = ""
            for part in parts:
                candidate = (packed + part).strip() if packed else part
                if packed and self.count_wash_text_chars(candidate) > max_voiceover_chars:
                    output.append(packed.strip())
                    packed = part
                else:
                    packed = candidate
            if packed:
                output.append(re.sub(r"[，,；;、]+$", "。", packed.strip()))

        for raw_line in raw.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                flush_pending()
                continue
            protected_found = False
            for protected in protected_tail_lines:
                if protected not in line:
                    continue
                before, after = line.split(protected, 1)
                if before.strip():
                    pending.append(before.strip())
                    flush_pending()
                else:
                    flush_pending()
                output.append(protected)
                line = after.strip()
                protected_found = True
                break
            if protected_found:
                if line:
                    pending.append(line)
                continue
            if self.is_increment_label_line(line):
                flush_pending()
                output.append(line)
                continue
            if self.is_video_copywriting_dialogue_line(line):
                flush_pending()
                output.append(line)
                continue
            if self.is_wash_dialogue_line_for_similarity(line):
                flush_pending()
                output.append(line)
                continue
            pending.append(line)
        flush_pending()

        cleaned = [
            line
            for line in output
            if str(line or "").strip()
            and not (
                re.fullmatch(r"(?:\[[^\]\n]{1,40}\]\s*)+", str(line or "").strip())
                and not self.is_increment_label_line(str(line or "").strip())
            )
        ]
        result = "\n".join(cleaned).strip()
        return result.strip()

    def normalize_video_copywriting_split_dialogue_role_lines(self, text):
        current = str(text or "").strip()
        if not current:
            return ""
        lines = [str(line or "").strip() for line in current.splitlines()]
        output = []
        index = 0
        changed = False

        def is_plain_role_marker(line):
            match = re.fullmatch(r"\[([^\]\n]{1,40})\]", str(line or "").strip())
            if not match:
                return ""
            role = match.group(1).strip()
            if hasattr(self, "strip_dialogue_marker_word"):
                role = self.strip_dialogue_marker_word(role)
            if not role:
                return ""
            if hasattr(self, "is_video_copywriting_internal_bracket_label_name") and self.is_video_copywriting_internal_bracket_label_name(role):
                return ""
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role") and self.is_video_copywriting_invalid_dialogue_role(role):
                return ""
            return role

        while index < len(lines):
            line = lines[index]
            if not line:
                index += 1
                continue
            role = is_plain_role_marker(line)
            if role and index + 1 < len(lines):
                next_line = lines[index + 1].strip()
                if (
                    next_line
                    and not next_line.startswith("[")
                    and not self.is_increment_label_line(next_line)
                ):
                    output.append(f"[{role}]{next_line}")
                    index += 2
                    changed = True
                    continue
            output.append(line)
            index += 1
        result = "\n".join(output).strip()
        if changed:
            try:
                self.append_backend_log("已修复对白角色名和台词被错误换行的问题。", level="WARN")
            except Exception:
                pass
        return result or current

    def normalize_video_copywriting_inline_dialogue_layout(self, text):
        current = str(text or "")
        if "[" not in current or "]" not in current:
            return current

        blocked_role_tokens = (
            "增量",
            "逻辑",
            "动机",
            "镜头",
            "导演",
            "伏笔",
            "分析",
            "解说",
            "旁白",
            "情绪",
            "节奏",
            "结构",
            "幕",
            "章节",
            "标题",
        )

        def looks_like_dialogue_marker(role):
            role = str(role or "").strip()
            if not role or len(role) > 12:
                return False
            if any(token in role for token in blocked_role_tokens):
                return False
            if hasattr(self, "strip_dialogue_marker_word"):
                role = self.strip_dialogue_marker_word(role)
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role") and self.is_video_copywriting_invalid_dialogue_role(role):
                return False
            return True

        marker_pattern = re.compile(r"\[([^\]\n]{1,20})\]\s*(?=\S)")
        rebuilt_lines = []
        for raw_line in current.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                rebuilt_lines.append("")
                continue
            matches = [
                match
                for match in marker_pattern.finditer(line)
                if looks_like_dialogue_marker(match.group(1))
            ]
            if not matches:
                rebuilt_lines.extend(self.split_video_copywriting_dialogue_line_tail_narration(line))
                continue
            pieces = []
            if matches[0].start() > 0:
                before = line[: matches[0].start()].strip()
                if before:
                    pieces.append(before)
            for index, match in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(line)
                piece = line[match.start() : end].strip()
                if piece:
                    pieces.append(piece)
            for piece in pieces:
                rebuilt_lines.extend(self.split_video_copywriting_dialogue_line_tail_narration(piece))
        return "\n".join(line for line in rebuilt_lines if str(line or "").strip()).strip()

    def split_video_copywriting_dialogue_line_tail_narration(self, line):
        current = str(line or "").strip()
        if not current or not self.is_video_copywriting_dialogue_line(current):
            return [current] if current else []
        marker_end = current.find("]")
        if marker_end <= 0:
            return [current]
        body = current[marker_end + 1 :].strip()
        if not body:
            return [current]
        narrative_start = (
            r"(?:[\u4e00-\u9fff]{1,12}(?:说|说道|说完|问|回应|低头|抬头|站|坐|走|转身|靠|看|盯|伸手|"
            r"拿起|放下|推|拦|追|挥|沉默|笑|皱眉|点头|摇头|愣|急|继续|把|将|从|朝|向)|"
            r"另一边|一旁|旁边|门口|包厢|客厅|夜店|医院|警局|现场|场景|镜头|画面|转眼|随后|接着|此时|这时|"
            r"夜晚|白天|问题来了|这一切)"
        )
        split_match = re.search(rf"([。！？!?…]+)(?={narrative_start})", body)
        if not split_match:
            return [current]
        dialogue_part = current[: marker_end + 1] + body[: split_match.end()].strip()
        narration_part = body[split_match.end() :].strip()
        result = [dialogue_part.strip()]
        if narration_part:
            result.append(narration_part)
        return result

    def refresh_video_copywriting_increment_ratio_label(self):
        self.refresh_video_copywriting_script_word_count_label()
        if not hasattr(self, "video_copywriting_ratio_summary_label") or not self.video_copywriting_ratio_summary_label.winfo_exists():
            return
        ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        pending = bool(getattr(self, "video_copywriting_increment_ratio_pending", False))
        estimated = bool(getattr(self, "video_copywriting_increment_ratio_estimated", False))
        if ratio is None:
            increment_text = "计算中..." if pending else "--"
        else:
            increment_text = self.format_wash_increment_ratio_percent(ratio)
            if estimated:
                increment_text = f"约 {increment_text}"
        original_requirement = getattr(self, "video_copywriting_current_original_ratio_requirement", {})
        if isinstance(original_requirement, dict) and original_requirement.get("label"):
            original_target_text = str(original_requirement.get("label"))
        else:
            original_percent = self.get_video_copywriting_original_ratio_percent()
            original_target_text = f"{original_percent}%" if original_percent else "--"
        script = self.get_video_copywriting_exportable_script()
        original_out_of_range = False
        if script:
            try:
                actual_original_ratio = self.calculate_video_copywriting_original_dialogue_ratio(script)
                original_text = f"实测 {actual_original_ratio:.1f}% / 目标 {original_target_text}"
                target_ratio, lower_bound, upper_bound = self.get_video_copywriting_original_ratio_bounds()
                if target_ratio is not None:
                    original_out_of_range = actual_original_ratio < lower_bound or actual_original_ratio > upper_bound
            except Exception:
                original_text = original_target_text
        else:
            original_text = original_target_text
        color = (
            "#ffd863"
            if pending
            else "#8fa4bf"
            if ratio is None
            else "#ff5c7a"
            if original_out_of_range
            else "#ffd863"
            if float(ratio) >= 25
            else "#66f2a6"
        )
        self.video_copywriting_ratio_summary_label.configure(
            text=f"增量：{increment_text} / 原片对白：{original_text}",
            fg=color,
        )

    def on_video_copywriting_original_ratio_changed(self):
        self.refresh_video_copywriting_increment_ratio_label()
        self.refresh_video_copywriting_video_state()

    def update_video_copywriting_export_button_state(self):
        enabled = bool(self.get_video_copywriting_exportable_script())
        running = bool(
            getattr(self, "video_copywriting_chat_running", False)
            or getattr(self, "video_copywriting_increment_supplement_running", False)
        )
        if hasattr(self, "video_copywriting_export_button") and self.video_copywriting_export_button.winfo_exists():
            self.video_copywriting_export_button.configure(state=tk.NORMAL if enabled else tk.DISABLED)
        if (
            hasattr(self, "video_copywriting_supplement_increment_button")
            and self.video_copywriting_supplement_increment_button.winfo_exists()
        ):
            self.video_copywriting_supplement_increment_button.configure(
                state=tk.NORMAL if enabled and not running else tk.DISABLED
            )

    def get_video_copywriting_evidence_alignment_for_export(self, script):
        clean_script = str(script or "").strip()
        if not clean_script:
            return {}
        loader = getattr(self, "load_video_copywriting_last_script_evidence_alignment", None)
        alignment = loader({}) if callable(loader) else {}
        expected_hash = ""
        if hasattr(self, "strip_video_copywriting_script_for_evidence_alignment"):
            try:
                import hashlib

                expected_hash = hashlib.sha1(
                    self.strip_video_copywriting_script_for_evidence_alignment(clean_script).encode(
                        "utf-8",
                        errors="ignore",
                    )
                ).hexdigest()[:16]
            except Exception:
                expected_hash = ""
        if (
            isinstance(alignment, dict)
            and alignment
            and (not expected_hash or str(alignment.get("script_hash") or "") == expected_hash)
        ):
            return alignment
        builder = getattr(self, "align_and_save_video_copywriting_script_evidence", None)
        if not callable(builder):
            return alignment if isinstance(alignment, dict) else {}
        try:
            context = {
                "project_evidence_path": getattr(self, "video_copywriting_project_evidence_path", ""),
                "video_path": self.video_copywriting_video_path.get().strip()
                if hasattr(self, "video_copywriting_video_path")
                else "",
            }
            return builder(clean_script, context)
        except Exception as error:
            try:
                self.append_backend_log(f"导出前刷新文案证据对齐失败：{str(error)[:180]}", level="WARN")
            except Exception:
                pass
            return alignment if isinstance(alignment, dict) else {}

    def export_video_copywriting_evidence_alignment_files(self, script_path, alignment):
        if not isinstance(alignment, dict) or not alignment:
            return "", ""
        target = Path(script_path)
        formatter = getattr(self, "format_video_copywriting_script_evidence_alignment_text", None)
        if not callable(formatter):
            return "", ""
        text_path = target.with_name(f"{target.stem}-evidence-alignment.txt")
        json_path = target.with_name(f"{target.stem}-evidence-alignment.json")
        try:
            text_path.write_text(formatter(alignment), encoding="utf-8")
            json_path.write_text(json.dumps(alignment, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as error:
            try:
                self.append_backend_log(f"证据对齐报告导出失败：{str(error)[:180]}", level="WARN")
            except Exception:
                pass
            return "", ""
        return str(text_path), str(json_path)

    def calculate_video_copywriting_increment_ratio_async(
        self,
        script,
        estimated_ratio=None,
        user_text="",
        used_model="",
        model_candidates=None,
    ):
        clean_script = str(script or "").strip()
        self.video_copywriting_increment_ratio_task_id += 1
        task_id = self.video_copywriting_increment_ratio_task_id
        if not clean_script:
            self.video_copywriting_increment_ratio_running = False
            self.video_copywriting_increment_ratio_pending = False
            self.video_copywriting_increment_ratio_estimated = False
            self.video_copywriting_last_script_increment_ratio = None
            self.refresh_video_copywriting_increment_ratio_label()
            self.update_video_copywriting_export_button_state()
            return
        self.video_copywriting_increment_ratio_running = True
        self.video_copywriting_increment_ratio_pending = True
        if estimated_ratio is not None:
            try:
                model_ratio = max(0.0, min(float(estimated_ratio), 100.0))
            except (TypeError, ValueError):
                model_ratio = None
            if model_ratio is not None:
                self.video_copywriting_increment_ratio_running = False
                self.video_copywriting_increment_ratio_pending = False
                self.video_copywriting_increment_ratio_estimated = False
                self.video_copywriting_last_script_increment_ratio = model_ratio
                self.refresh_video_copywriting_increment_ratio_label()
                self.update_video_copywriting_export_button_state()
                return

        context = getattr(self, "video_copywriting_active_chat_context", {})
        context = context if isinstance(context, dict) else {}
        if context.get("video_recognition_word_count_only") is True:
            self.video_copywriting_increment_ratio_running = False
            self.video_copywriting_increment_ratio_pending = False
            self.video_copywriting_increment_ratio_estimated = False
            self.video_copywriting_last_script_increment_ratio = None
            self.refresh_video_copywriting_increment_ratio_label()
            self.update_video_copywriting_export_button_state()
            return
        generation_task_kind = str(context.get("generation_task_kind") or "").strip()
        can_review = (
            generation_task_kind == "video_recognition_script_generation"
            and callable(getattr(self, "run_video_recognition_script_quality_review", None))
        )
        if not can_review:
            self.video_copywriting_increment_ratio_running = False
            self.video_copywriting_increment_ratio_pending = False
            self.video_copywriting_increment_ratio_estimated = False
            self.video_copywriting_last_script_increment_ratio = None
            self.refresh_video_copywriting_increment_ratio_label()
            self.update_video_copywriting_export_button_state()
            return

        self.video_copywriting_last_script_increment_ratio = None
        self.video_copywriting_increment_ratio_estimated = False
        self.refresh_video_copywriting_increment_ratio_label()
        self.after(
            self.VIDEO_COPYWRITING_INCREMENT_RATIO_UI_TIMEOUT_MS,
            lambda task_id=task_id: self.timeout_video_copywriting_increment_ratio(task_id),
        )

        def worker():
            ratio = None
            metrics = {}
            try:
                review = self.run_video_recognition_script_quality_review(
                    clean_script,
                    user_text=user_text or context.get("last_user_text") or "",
                    target_info=context.get("target_info"),
                    chat_context=context,
                    model_candidates=model_candidates or context.get("model_candidates") or [],
                    used_model=used_model,
                    task_id=task_id,
                )
                metrics = merge_script_metrics(
                    context.get("agent_ai_metrics"),
                    context.get("agent_quality_payload"),
                    review,
                )
                ratio = metrics.get("increment_ratio")
                if isinstance(review, dict) and review:
                    context["video_recognition_script_quality_review"] = review
                    context["agent_ai_metrics"] = dict(metrics)
                    quality_payload = dict(context.get("agent_quality_payload") or {})
                    quality_payload.setdefault("text", clean_script)
                    quality_payload["quality_review"] = review
                    quality_payload["metrics"] = dict(metrics)
                    quality_payload["ai_metrics"] = dict(metrics)
                    for key in (
                        "increment_ratio",
                        "dialogue_ratio",
                        "source_dialogue_ratio",
                        "similarity_percent",
                    ):
                        if metrics.get(key) is not None:
                            quality_payload[key] = metrics.get(key)
                    context["agent_quality_payload"] = quality_payload
                    self.video_copywriting_active_chat_context = dict(context)
                    self.video_copywriting_last_script_quality_review = review
            except Exception as error:
                try:
                    self.append_backend_log(
                        f"视频识别文案占比只读评估失败，本次不使用本地语义估算：{str(error)[:120] or type(error).__name__}",
                        level="WARN",
                    )
                except Exception:
                    pass
            self.after(
                0,
                lambda task_id=task_id, ratio=ratio, metrics=metrics: self.finish_video_copywriting_increment_ratio(
                    task_id,
                    ratio,
                    metrics=metrics,
                ),
            )

        threading.Thread(target=worker, daemon=True).start()

    def timeout_video_copywriting_increment_ratio(self, task_id):
        if task_id != self.video_copywriting_increment_ratio_task_id:
            return
        if not getattr(self, "video_copywriting_increment_ratio_pending", False):
            return
        self.video_copywriting_increment_ratio_running = False
        self.video_copywriting_increment_ratio_pending = False
        self.video_copywriting_increment_ratio_estimated = False
        self.video_copywriting_last_script_increment_ratio = None
        try:
            self.append_backend_log("增量占比 AI 语义精算超时，本次显示未获取；后台结果返回后会自动刷新。", level="WARN")
        except Exception:
            pass
        self.refresh_video_copywriting_increment_ratio_label()
        self.update_video_copywriting_export_button_state()

    def finish_video_copywriting_increment_ratio(self, task_id, ratio, metrics=None):
        if task_id != self.video_copywriting_increment_ratio_task_id:
            return
        self.video_copywriting_increment_ratio_running = False
        self.video_copywriting_increment_ratio_pending = False
        if ratio is not None:
            self.video_copywriting_last_script_increment_ratio = ratio
            self.video_copywriting_increment_ratio_estimated = False
        if isinstance(metrics, dict) and metrics:
            context = getattr(self, "video_copywriting_active_chat_context", {})
            context = context if isinstance(context, dict) else {}
            merged = merge_script_metrics(
                context.get("agent_ai_metrics"),
                context.get("agent_quality_payload"),
                metrics,
            )
            if merged:
                context["agent_ai_metrics"] = dict(merged)
                quality_payload = dict(context.get("agent_quality_payload") or {})
                quality_payload["metrics"] = dict(merged)
                quality_payload["ai_metrics"] = dict(merged)
                for key in (
                    "increment_ratio",
                    "dialogue_ratio",
                    "source_dialogue_ratio",
                    "similarity_percent",
                ):
                    if merged.get(key) is not None:
                        quality_payload[key] = merged.get(key)
                context["agent_quality_payload"] = quality_payload
                self.video_copywriting_active_chat_context = dict(context)
        self.refresh_video_copywriting_increment_ratio_label()
        self.update_video_copywriting_export_button_state()

    def export_video_copywriting_script(self):
        script = self.get_video_copywriting_exportable_script()
        if not script:
            messagebox.showinfo("提示", "当前没有可导出的文案。")
            return
        safe_name = re.sub(r'[\\/:*?"<>|]', "", self.get_movie_name()).strip("[]") or "视频文案"
        path = filedialog.asksaveasfilename(
            title="导出文案",
            defaultextension=".txt",
            initialdir=str(default_export_directory()),
            initialfile=f"{safe_name}-文案.txt",
            filetypes=(("TXT 文档", "*.txt"), ("所有文件", "*.*")),
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as file:
                file.write(script)
        except OSError as error:
            messagebox.showerror("导出失败", f"文件无法保存：\n{error}")
            return
        try_remember_export_path(path)
        alignment = self.get_video_copywriting_evidence_alignment_for_export(script)
        text_report, json_report = self.export_video_copywriting_evidence_alignment_files(path, alignment)
        if text_report or json_report:
            messagebox.showinfo("完成", "文案已导出，并已同步导出证据对齐报告。")
        else:
            messagebox.showinfo("完成", "文案已导出。当前未生成可用证据对齐报告。")

# -*- coding: utf-8 -*-
"""Video copywriting chat message send orchestration."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.video_copywriting.generation_targets import (
    video_copywriting_requires_dialogue_output_format,
)

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20


def configure_video_copywriting_chat_session_send_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_TURNS
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingChatSessionSendMixin:
        def send_video_copywriting_message(self):
            if self.video_copywriting_chat_running or getattr(self, "video_copywriting_increment_supplement_running", False):
                return
            if not self.video_copywriting_last_result.strip():
                messagebox.showinfo("提示", "请先完成视频识别。")
                return
            if self.get_video_copywriting_memory_turn_count() >= VIDEO_COPYWRITING_CHAT_MEMORY_TURNS:
                messagebox.showinfo("提示", "当前对话已达到 20 轮，请点击“新建对话”后继续。")
                self.set_video_copywriting_status("已达到 20 轮，请新建对话", "#ffd863")
                self.refresh_video_copywriting_video_state()
                return
            text = self.get_video_copywriting_input_text()
            if not text:
                return
            previous_script = str(getattr(self, "video_copywriting_last_script", "") or "").strip()
            provider = self.get_active_ai_provider_settings()
            selected_model = self.video_copywriting_chat_model_var.get().strip()
            runtime_model = self.resolve_ai_runtime_model(selected_model, provider)
            if not runtime_model and not is_model_placeholder(selected_model):
                messagebox.showinfo("模型未配置", "当前 API 平台没有可用的文本模型，请先在 AI 设置里识别或选择文本模型。")
                return
            locked_model = runtime_model
            if not locked_model and is_model_placeholder(selected_model):
                locked_model = str((provider or {}).get("model") or "").strip()
            model_candidates = self.get_video_copywriting_chat_model_candidates(
                locked_model or selected_model,
                provider,
                allow_fallback=False,
            )
            if not model_candidates:
                messagebox.showinfo("模型未配置", "当前 API 平台没有可用的文本模型，请先在 AI 设置里识别或选择文本模型。")
                return
            video_path = self.video_copywriting_video_path.get().strip()
            chat_context = {
                "recognized_text": self.video_copywriting_last_result.strip(),
                "history_messages": self.build_video_copywriting_memory_messages(),
                "memory_turn_count": self.get_video_copywriting_memory_turn_count(),
                "current_script": previous_script,
                "current_script_chars": self.count_video_copywriting_script_chars(previous_script) if previous_script else 0,
                "movie_name": self.get_movie_name(),
                "video_path": video_path,
                "project_evidence_path": getattr(self, "video_copywriting_project_evidence_path", ""),
                "style_instruction": "",
                "require_full_writing_evidence": True,
                "strict_full_writing_evidence": True,
            }
            if previous_script and hasattr(self, "load_video_copywriting_last_script_evidence_alignment"):
                try:
                    previous_alignment = self.load_video_copywriting_last_script_evidence_alignment(chat_context)
                except Exception:
                    previous_alignment = {}
                if isinstance(previous_alignment, dict) and previous_alignment:
                    chat_context["script_evidence_alignment"] = previous_alignment
                    alignment_path = str(previous_alignment.get("alignment_path") or "").strip()
                    if alignment_path:
                        chat_context["script_evidence_alignment_path"] = alignment_path
            target_info = self.get_video_copywriting_generation_target_info(text)
            if hasattr(self, "resolve_video_copywriting_generation_target_info_for_chat"):
                target_info = self.resolve_video_copywriting_generation_target_info_for_chat(
                    text,
                    chat_context=chat_context,
                    current_target_info=target_info,
                )
            if isinstance(target_info, dict):
                target_min = int(target_info.get("min", 0) or 0)
                target_max = int(target_info.get("max", 0) or 0)
                chat_context["target_info"] = dict(target_info)
                chat_context["active_task_contract"] = {
                    "target_info": dict(target_info),
                    "inherited": bool(target_info.get("inherited")),
                    "source": str(target_info.get("source") or ""),
                    "rewrite_request": bool(
                        getattr(self, "is_video_copywriting_contextual_rewrite_request", lambda _text: False)(text)
                    ),
                    "previous_script_chars": chat_context.get("current_script_chars", 0),
                }
                if target_min:
                    chat_context["word_min"] = target_min
                if target_max:
                    chat_context["word_max"] = target_max
            if hasattr(self, "apply_video_copywriting_ratio_contract_to_chat_context"):
                ratio_contract = self.apply_video_copywriting_ratio_contract_to_chat_context(
                    text,
                    chat_context=chat_context,
                    target_info=target_info if isinstance(target_info, dict) else None,
                )
                if ratio_contract and isinstance(target_info, dict):
                    target_info = dict(target_info)
                    target_info["ratio_contract"] = dict(ratio_contract)
            if hasattr(self, "get_video_copywriting_original_ratio_percent"):
                original_ratio = self.get_video_copywriting_original_ratio_percent()
                if original_ratio is not None and "original_ratio_requirement" not in chat_context:
                    chat_context["original_ratio"] = float(original_ratio)
            if video_copywriting_requires_dialogue_output_format(text, chat_context):
                chat_context["output_format"] = "[角色名]台词"
            if hasattr(self, "resolve_video_copywriting_latest_project_manifest_for_video"):
                try:
                    fresh_path = self.resolve_video_copywriting_latest_project_manifest_for_video(
                        chat_context["project_evidence_path"],
                        video_path=video_path,
                    )
                except Exception:
                    fresh_path = ""
                if fresh_path:
                    chat_context["project_evidence_path"] = fresh_path
                    self.video_copywriting_project_evidence_path = fresh_path
            try:
                state = self.require_video_copywriting_full_writing_evidence_for_generation(
                    chat_context["project_evidence_path"]
                )
                chat_context["full_writing_evidence_state"] = state
            except Exception as error:
                error_text = redact_ai_secret(str(error or "完整全感知写作证据缺失。").strip())
                try:
                    self.append_backend_log("文案生成已拦截：未拿到完整全感知写作证据。", level="ERROR")
                except Exception:
                    pass
                status_color = (
                    self.colors.get("red", "#ff5f6d")
                    if isinstance(getattr(self, "colors", None), dict)
                    else "#ff5f6d"
                )
                self.set_video_copywriting_status("完整全感知证据缺失", status_color)
                self.refresh_video_copywriting_video_state()
                messagebox.showerror("完整全感知证据缺失", error_text[:1200])
                return
            self.append_backend_log("文案生成已通过完整全感知写作证据校验，后台将使用完整结构化写作轨。")
            long_generation = True
            long_target_info = target_info if isinstance(target_info, dict) else {}
            if previous_script:
                pending_detail = "已提交完整全感知写作证据、用户提示词和上一版文案上下文。"
            else:
                pending_detail = "已提交完整全感知写作证据和用户提示词。"
            self.video_copywriting_chat_task_id += 1
            task_id = self.video_copywriting_chat_task_id
            self.video_copywriting_chat_running = True
            self.video_copywriting_chat_cancel_requested = False
            if hasattr(self, "video_copywriting_input") and self.video_copywriting_input.winfo_exists():
                self.video_copywriting_input.delete("1.0", tk.END)
                self.video_copywriting_input_has_placeholder = False
                self.set_video_copywriting_input_placeholder(force=True)
            self.append_video_copywriting_message("user", text, render=False)
            self.set_video_copywriting_pending_stage(
                "正在按智能解说生成中",
                pending_detail,
                tail_text="模型返回第一个字后会实时显示在这里。",
            )
            self.set_video_copywriting_status("正在按智能解说生成中", "#ffd863")
            self.refresh_video_copywriting_video_state()
            threading.Thread(
                target=self._video_copywriting_chat_worker,
                args=(task_id, text, model_candidates, chat_context, long_generation, long_target_info),
                daemon=True,
            ).start()

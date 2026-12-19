# -*- coding: utf-8 -*-
"""Video copywriting chat prompt construction and completion handling."""

from __future__ import annotations

from shuying_app.features.ai_metrics import merge_script_metrics
from shuying_app.features.video_copywriting.fact_source_mapping import (
    validate_video_copywriting_fact_sources,
)

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20


def configure_video_copywriting_chat_messages_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_TURNS
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get(
        "VIDEO_COPYWRITING_CHAT_MEMORY_TURNS",
        VIDEO_COPYWRITING_CHAT_MEMORY_TURNS,
    )


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingChatMessagesMixin:
    def record_video_copywriting_ai_fingerprint(self, text, context=None, used_model="", source="视频文案AI生成稿"):
        value = str(text or "").strip()
        recorder = getattr(self, "record_style_memory_ai_generated_text", None)
        if not callable(recorder) or not value:
            return False
        context = context if isinstance(context, dict) else {}
        try:
            return bool(
                recorder(
                    source,
                    value,
                    context={
                        "movie_name": str(context.get("movie_name") or "").strip(),
                        "model": str(used_model or "").strip(),
                    },
                )
            )
        except Exception as error:
            self.append_backend_log(f"AI 成稿防回流指纹记录失败：{error}", level="WARN")
            return False

    def finish_video_copywriting_chat_with_best_available_draft(
        self,
        task_id,
        draft,
        warning_message,
        *,
        user_text="",
        used_model="",
        warning_code="video_copywriting_best_available_draft",
        fallback_source="generated_first_draft",
    ):
        """Deliver a non-empty, source-locked script when a later step fails.

        Review, evidence alignment, and quality optimization happen after the
        model has returned a usable draft. A long-form planner can also stop
        before the model call but still leave a verified source-only draft.
        Neither case may turn the task into an empty failure result.
        """

        safe_draft = str(draft or "").strip()
        if not safe_draft:
            return False
        source = str(fallback_source or "generated_first_draft").strip() or "generated_first_draft"
        context = getattr(self, "video_copywriting_active_chat_context", {})
        context = dict(context) if isinstance(context, dict) else {}
        message = str(warning_message or "质量优化未完成，已保留当前可用首稿。").strip()
        warning = {
            "code": str(warning_code or "video_copywriting_best_available_draft"),
            "message": message,
            "severity": "warning",
            "fallbackSource": source,
        }
        quality_payload = dict(context.get("agent_quality_payload") or {})
        quality_issues = list(quality_payload.get("quality_issues") or [])
        if warning not in quality_issues:
            quality_issues.append(warning)
        quality_payload.update(
            {
                "text": safe_draft,
                "quality_issues": quality_issues,
                "quality_warning": True,
                "qualityWarning": True,
                "quality_accepted": False,
                "qualityAccepted": False,
                "best_available_fallback_used": True,
                "bestAvailableFallbackUsed": True,
                "fallback_source": source,
                "fallbackSource": source,
            }
        )
        context["agent_quality_payload"] = quality_payload
        context["delivery_warning"] = warning
        self.video_copywriting_active_chat_context = context
        self.append_backend_log(
            f"文案质量优化未完成，已保留并交付当前可用首稿：{message[:240]}",
            level="WARN",
        )
        self.finish_video_copywriting_chat(
            task_id,
            True,
            safe_draft,
            user_text,
            used_model,
        )
        return True

    def finish_video_copywriting_chat(self, task_id, success, payload, user_text="", used_model=""):
        if task_id != self.video_copywriting_chat_task_id:
            return
        def is_pending_placeholder(value):
            checker = getattr(self, "is_video_copywriting_pending_placeholder", None)
            if not callable(checker):
                return False
            try:
                return bool(checker(value))
            except Exception:
                return False

        context = getattr(self, "video_copywriting_active_chat_context", {})
        if not isinstance(context, dict):
            context = {}
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None:
            try:
                if self.is_video_copywriting_chat_cancelled(task_id):
                    runtime.cancel_component_task("video_copywriting", task_id)
                else:
                    agent_payload = payload
                    quality_payload = context.get("agent_quality_payload")
                    if success and isinstance(quality_payload, dict):
                        agent_payload = dict(quality_payload)
                        agent_payload.setdefault("text", str(payload or "").strip())
                    runtime.finish_component_task("video_copywriting", task_id, success, agent_payload)
            except Exception as error:
                self.append_backend_log(f"总Agent记录视频文案结果失败：{str(error)[:180]}", level="WARN")
        realtime_job = getattr(self, "video_copywriting_realtime_draft_job", None)
        if realtime_job:
            try:
                self.after_cancel(realtime_job)
            except Exception:
                pass
        pending_generated_text = self.get_video_copywriting_pending_reply_text().strip()
        pending_is_placeholder = is_pending_placeholder(pending_generated_text)
        payload_text = str(payload or "").strip()
        if success and len(payload_text) <= 420 and is_pending_placeholder(payload_text):
            success = False
            payload = "模型本次没有返回可展示正文。"
        self.video_copywriting_realtime_draft_job = None
        self.video_copywriting_pending_realtime_draft = None
        self.video_copywriting_chat_running = False
        if self.is_video_copywriting_chat_cancelled(task_id):
            if pending_generated_text and not pending_is_placeholder:
                self.record_video_copywriting_ai_fingerprint(
                    pending_generated_text,
                    context=context,
                    used_model=used_model,
                    source="视频文案AI未完成稿",
                )
            self.clear_video_copywriting_pending_reply()
            if not self.get_video_copywriting_pending_reply_text().strip():
                self.append_video_copywriting_message("assistant", "已终止生成。")
            self.video_copywriting_chat_cancel_requested = False
            self.set_video_copywriting_status("已终止生成", "#ffd863")
            self.refresh_video_copywriting_video_state()
            return
        if success:
            result = str(payload or "").strip()
            recognition_chat_mode = str(context.get("recognition_chat_mode") or context.get("chat_mode") or "").strip()
            if recognition_chat_mode == "evidence_chat":
                self.add_video_copywriting_memory_turn(user_text, result)
                self.video_copywriting_last_answer = result
                self.video_copywriting_last_answer_mode = recognition_chat_mode
                if self.video_copywriting_messages and self.video_copywriting_messages[-1].get("role") == "assistant_pending":
                    self.video_copywriting_messages[-1] = {"role": "assistant", "content": result}
                    self.render_video_copywriting_messages()
                else:
                    self.append_video_copywriting_message("assistant", result)
                self.clear_video_copywriting_pending_reply()
                if self.get_video_copywriting_memory_turn_count() >= VIDEO_COPYWRITING_CHAT_MEMORY_TURNS:
                    self.set_video_copywriting_status("已达到 20 轮，请新建对话", "#ffd863")
                elif used_model:
                    self.set_video_copywriting_status(f"回复完成 · {used_model}", "#66f2a6")
                else:
                    self.set_video_copywriting_status("回复完成", "#66f2a6")
                self.refresh_video_copywriting_video_state()
                return
            self.record_video_copywriting_ai_fingerprint(result, context=context, used_model=used_model)
            if hasattr(self, "log_video_copywriting_scene_bridge_warnings"):
                try:
                    self.log_video_copywriting_scene_bridge_warnings(result, context)
                except Exception as error:
                    self.append_backend_log(f"场景桥接本地检测失败，已跳过：{error}", level="WARN")
            if hasattr(self, "log_video_copywriting_increment_placement_warnings"):
                try:
                    self.log_video_copywriting_increment_placement_warnings(result)
                except Exception as error:
                    self.append_backend_log(f"增量落点本地检测失败，已跳过：{error}", level="WARN")
            self.add_video_copywriting_memory_turn(user_text, result)
            self.video_copywriting_last_script = result
            fact_source_validation = validate_video_copywriting_fact_sources(
                result,
                context.get("model_fact_sources") or [],
                context.get("project_evidence_path") or "",
            )
            context["model_fact_source_validation"] = fact_source_validation
            self.video_copywriting_active_chat_context = dict(context)
            self.append_backend_log(
                "模型隐藏事实来源核验："
                f"有效 {fact_source_validation.get('valid_mapping_count', 0)}/"
                f"{fact_source_validation.get('submitted_mapping_count', 0)}，"
                f"无效 {fact_source_validation.get('invalid_mapping_count', 0)}；"
                "本地只核验正文原文摘录和真实事件编号，不改写正文。"
            )
            if hasattr(self, "align_and_save_video_copywriting_script_evidence"):
                try:
                    self.align_and_save_video_copywriting_script_evidence(
                        result,
                        context,
                        user_text=user_text,
                        used_model=used_model,
                    )
                except Exception as error:
                    self.append_backend_log(f"文案证据对齐失败，正文已正常保留：{str(error)[:180]}", level="WARN")
            model_metrics = merge_script_metrics(
                context.get("agent_ai_metrics"),
                context.get("agent_quality_payload"),
                context.get("video_recognition_script_quality_review"),
            )
            word_count_only = context.get("video_recognition_word_count_only") is True
            model_increment_ratio = model_metrics.get("increment_ratio")
            quality_payload = context.get("agent_quality_payload")
            quality_payload = quality_payload if isinstance(quality_payload, dict) else {}
            try:
                metrics_audit_call_count = int(
                    quality_payload.get("metricsAuditCallCount")
                    or quality_payload.get("metrics_audit_call_count")
                    or context.get("metricsAuditCallCount")
                    or context.get("metrics_audit_call_count")
                    or 0
                )
            except (TypeError, ValueError):
                metrics_audit_call_count = 0
            if word_count_only:
                self.video_copywriting_increment_ratio_running = False
                self.video_copywriting_increment_ratio_pending = False
                self.video_copywriting_increment_ratio_estimated = False
                self.video_copywriting_last_script_increment_ratio = None
            elif model_increment_ratio is not None:
                try:
                    self.video_copywriting_increment_ratio_running = False
                    self.video_copywriting_increment_ratio_pending = False
                    self.video_copywriting_increment_ratio_estimated = False
                    self.video_copywriting_last_script_increment_ratio = float(model_increment_ratio)
                except (TypeError, ValueError):
                    self.calculate_video_copywriting_increment_ratio_async(
                        result,
                        user_text=user_text,
                        used_model=used_model,
                    )
            elif metrics_audit_call_count > 0:
                # The post-generation auditor already ran once and returned no
                # usable ratio.  Keep the UI at "not obtained" instead of
                # silently starting a second remote audit.
                self.video_copywriting_increment_ratio_running = False
                self.video_copywriting_increment_ratio_pending = False
                self.video_copywriting_increment_ratio_estimated = False
                self.video_copywriting_last_script_increment_ratio = None
            else:
                self.calculate_video_copywriting_increment_ratio_async(
                    result,
                    user_text=user_text,
                    used_model=used_model,
                )
            if hasattr(self, "schedule_video_copywriting_edit_budget_map"):
                try:
                    self.schedule_video_copywriting_edit_budget_map(self.video_copywriting_last_script, context)
                except Exception as error:
                    self.append_backend_log(f"剪辑辅助启动失败：{error}", level="WARN")
            if self.video_copywriting_messages and self.video_copywriting_messages[-1].get("role") == "assistant_pending":
                self.video_copywriting_messages[-1] = {"role": "assistant", "content": result}
                self.render_video_copywriting_messages()
            else:
                self.append_video_copywriting_message("assistant", result)
            self.clear_video_copywriting_pending_reply()
            if self.get_video_copywriting_memory_turn_count() >= VIDEO_COPYWRITING_CHAT_MEMORY_TURNS:
                self.set_video_copywriting_status("已达到 20 轮，请新建对话", "#ffd863")
            elif used_model:
                self.set_video_copywriting_status(f"回复完成 · {used_model}", "#66f2a6")
            else:
                self.set_video_copywriting_status("回复完成", "#66f2a6")
        else:
            issue = self.describe_video_copywriting_ai_issue(payload, "接口临时波动，暂未生成可用内容。")
            self.clear_video_copywriting_pending_reply()
            self.append_backend_log(
                f"述影式文案本轮未返回完整正文，用户侧不展示失败报告；内部原因：{redact_ai_secret(str(payload))[:240]}",
                level="WARN",
            )
            self.video_copywriting_last_generation_transport_error = str(payload or issue).strip()
            self.video_copywriting_last_incomplete_script = (
                pending_generated_text.strip()
                if pending_generated_text and not pending_is_placeholder
                else ""
            )
            if self.video_copywriting_last_incomplete_script:
                self.append_backend_log(
                    "本轮未完整结束的流式文本已记录为未完成状态，不作为正式成稿提交。",
                    level="WARN",
                )
                self.append_video_copywriting_message(
                    "assistant",
                    "模型本次没有完整返回正文，可以直接再发一次需求。",
                )
                self.set_video_copywriting_status("模型未完整返回正文", "#ffd863")
            else:
                self.append_video_copywriting_message("assistant", "模型这次没有返回可展示正文，可以直接再发一次需求。")
                self.set_video_copywriting_status("模型未返回正文", "#ffd863")
        self.refresh_video_copywriting_increment_ratio_label()
        self.update_video_copywriting_export_button_state()
        self.refresh_video_copywriting_video_state()

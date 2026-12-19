# -*- coding: utf-8 -*-
"""Wash pipeline validation, task lifecycle, and main worker helpers."""

from __future__ import annotations

import concurrent.futures
import json
import re
import threading
import traceback
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.script_workspace.ending_contract import (
    GeneratedEndingRejectedError,
    count_ending_chars,
    get_ending_contract,
)
from shuying_app.features.script_workspace.ending_ownership import strip_replaceable_outro
from shuying_app.features.script_workspace.movie_ending import compose_movie_ending, generate_movie_ending
from shuying_app.features.script_workspace.opening_contract import (
    compose_opening_body,
    count_opening_chars,
    generate_contract_opening,
)
from shuying_app.features.script_workspace.retention_rhythm import evaluate_retention_metrics
from shuying_app.features.script_workspace.tv_ending import (
    compose_tv_ending,
    generate_tv_ending,
    prepare_tv_body_for_dedicated_ending,
)
from shuying_app.features.script_workspace.length_target import (
    build_length_target_context,
    parse_custom_target,
    resolve_length_target_context,
)
from shuying_app.features.video_copywriting.source_identity import ensure_video_copywriting_source_identity
from shuying_app.features.wash import pipeline_lifecycle_config as _config
from shuying_app.features.wash.pipeline_lifecycle_config import (
    AIManager,
    AggregateAIAPI,
    configure_wash_pipeline_lifecycle_dependencies,
    is_retryable_ai_error,
    redact_ai_secret,
)


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {"AI_SETTINGS_PATH", "WASH_SIMILARITY_LIMIT", "WASH_SIMILARITY_REPAIR_TARGET", "AITransientError"}:
        return getattr(_config, name)
    raise AttributeError(name)


class WashPipelineLifecycleMixin:
    @staticmethod
    def _wash_compact_generated_compare_text(value):
        return re.sub(r"\s+", "", str(value or "")).strip()

    def wash_generated_candidate_is_distinct_from_sources(self, candidate_text, *source_texts):
        candidate = str(candidate_text or "").strip()
        if not candidate:
            return False
        candidate_compact = self._wash_compact_generated_compare_text(candidate)
        if not candidate_compact:
            return False
        for source_text in source_texts:
            source_compact = self._wash_compact_generated_compare_text(source_text)
            if source_compact and candidate_compact == source_compact:
                return False
        return True

    def get_wash_quality_hard_issues(self, report):
        if report is None:
            return []
        return [issue for issue in getattr(report, "issues", []) if getattr(issue, "severity", "") == "error"]

    def get_wash_quality_delivery_issues(self, report):
        if report is None:
            return []
        delivery_issues = []
        for issue in getattr(report, "issues", []) or []:
            code = str(getattr(issue, "code", "") or "").strip()
            severity = str(getattr(issue, "severity", "") or "").strip()
            if severity == "error" or code == "word_count":
                delivery_issues.append(issue)
        return delivery_issues

    def merge_wash_quality_hard_issues_into_payload(self, payload, hard_issues):
        if not isinstance(payload, dict) or not hard_issues:
            return payload
        messages = [
            str(item).strip()
            for item in payload.get("quality_issue_messages") or []
            if str(item).strip()
        ]
        codes = [
            str(item).strip()
            for item in payload.get("quality_issue_codes") or []
            if str(item).strip()
        ]
        for issue in hard_issues:
            code = str(getattr(issue, "code", "") or "").strip()
            message = str(getattr(issue, "message", "") or "").strip()
            if code and code not in codes:
                codes.append(code)
            if message and message not in messages:
                messages.append(message)
        payload["quality_delivery_warning"] = True
        payload["quality_issue_codes"] = codes
        payload["quality_issue_messages"] = messages
        if "word_count" in codes and not str(payload.get("length_issue") or "").strip():
            current = int(payload.get("effective_word_count") or payload.get("word_count") or 0)
            word_issue_text = "；".join(messages)
            word_is_over = bool(re.search(r"(超出|超过|偏多|上限)", word_issue_text)) and not re.search(
                r"(不足|低于|少于|下限)",
                word_issue_text,
            )
            if word_is_over:
                payload["length_issue"] = f"字数略超出目标：当前 {current} 字，文案已正常展示，可导出使用。"
            else:
                payload["length_issue"] = f"字数仅作透明提醒：当前 {current} 字，文案已正常展示，可导出使用。"
        return payload

    def validate_wash_ai_config(self):
        self.ai_api_settings = self.ai_api.load()
        provider = self.get_active_ai_provider_settings()
        selected_model = self.dialogue_model_var.get().strip()
        if not provider.get("api_key"):
            return None, "请先在右上角设置里填写 AI API 令牌。"
        if provider.get("api_type") != "litellm" and not provider.get("base_url"):
            return None, "当前 API 平台尚未接入，请先在设置里选择可用平台。"
        runtime_model = self.resolve_ai_runtime_model(selected_model, provider)
        if not runtime_model:
            return None, "当前 API 平台尚未配置可用模型，请换一个平台或联系管理员更新预设。"
        return runtime_model, ""

    def start_wash_generation(self):
        if self.wash_running:
            return
        if not hasattr(self, "editor") or not self.editor.winfo_exists():
            return

        required_message = self.validate_wash_required_fields()
        if required_message:
            messagebox.showinfo("提示", required_message)
            return

        script = self.get_script()
        if not script:
            messagebox.showinfo("提示", "请先导入 TXT 文案，或在左侧粘贴要处理的文案。")
            return
        normalized_script = self.normalize_imported_script_text(script)
        if normalized_script and normalized_script != script:
            script = normalized_script
            self.editor.delete("1.0", tk.END)
            self.editor.insert("1.0", script)

        selected_model, message = self.validate_wash_ai_config()
        if message:
            messagebox.showinfo("提示", message)
            return

        if self.has_exportable_wash_result() and hasattr(self, "record_style_memory_weak_negative"):
            try:
                self.record_style_memory_weak_negative(
                    "爆款快速重生成",
                    self.get_wash_output_text(),
                    context={
                        "movie_name": self.get_movie_name(),
                        "presenter_name": self.get_presenter_name(),
                        "mode": "wash",
                        "model": selected_model,
                    },
                    reason="regenerate",
                )
            except Exception as error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"学习库重生成弱反馈记录失败：{error}", level="WARN")

        presenter_context = self.get_presenter_context()
        movie_opening_var = getattr(self, "wash_movie_opening_var", None)
        supplement_opening_var = getattr(self, "wash_supplement_opening_var", None)
        supplement_ending_var = getattr(self, "wash_supplement_ending_var", None)
        tv_ending_var = getattr(self, "wash_tv_ending_var", None)
        movie_opening = bool(movie_opening_var.get()) if movie_opening_var is not None else False
        tv_opening = bool(supplement_opening_var.get()) if supplement_opening_var is not None else False
        supplement_ending = bool(supplement_ending_var.get()) if supplement_ending_var is not None else False
        tv_ending = bool(tv_ending_var.get()) if tv_ending_var is not None else False
        if movie_opening:
            tv_opening = False
            tv_ending = False
            if supplement_opening_var is not None:
                supplement_opening_var.set(False)
            if tv_ending_var is not None:
                tv_ending_var.set(False)
        if tv_ending and supplement_ending:
            supplement_ending = False
            supplement_ending_var.set(False)
        if tv_opening and supplement_ending:
            supplement_ending = False
            supplement_ending_var.set(False)
        supplement_opening = bool(movie_opening or tv_opening)
        opening_type = "movie" if movie_opening else ("tv" if tv_opening else "")
        opening_style = ""
        if supplement_opening and hasattr(self, "wash_opening_style_var"):
            opening_style = str(self.wash_opening_style_var.get() or "").strip()
            if opening_style == "自动选择":
                opening_style = ""
        context = {
            "movie_name": self.movie_name.get().strip(),
            "reference_link": self.get_reference_link(),
            "supplement_opening": supplement_opening,
            "movie_opening": movie_opening,
            "tv_opening": tv_opening,
            "opening_type": opening_type,
            "supplement_ending": supplement_ending,
            "tv_ending": tv_ending,
            "opening_style": opening_style,
            **presenter_context,
        }
        context.update(build_length_target_context(self, "wash", script))
        self.wash_task_id += 1
        task_id = self.wash_task_id
        self.wash_cancel_requested = False
        self.wash_running = True
        self.clear_wash_completion_status()
        self.wash_last_result = ""
        self.wash_generated_body_text = ""
        self.wash_tv_ending_text = ""
        self.wash_result_ready = False
        self.wash_source_text = script
        self.wash_current_stage_status = ""
        self.clear_wash_output("修改后：开始生成")
        self.set_wash_running_state(True)
        self.set_wash_state_status("start")

        threading.Thread(
            target=self._wash_pipeline_worker,
            args=(task_id, script, selected_model, context),
            daemon=True,
        ).start()

    def validate_wash_required_fields(self):
        missing = []
        if not self.presenter_name.get().strip():
            missing.append("署名")
        if parse_custom_target(getattr(self, "wash_custom_target_chars", None)) is None:
            missing.append("目标字数")
        if not missing:
            return ""
        target = self.presenter_entry if "署名" in missing else getattr(self, "wash_word_count_button", None)
        if target is not None and target.winfo_exists():
            target.focus_set()
        return f"请先填写{'、'.join(missing)}，填写后才能开始 AI 生成。"

    def stop_wash_generation(self):
        if not self.wash_running:
            return
        stopped_task_id = self.wash_task_id
        snapshots = getattr(self, "wash_script_component_snapshots", None)
        stopped_snapshot = (
            dict(snapshots.get(str(stopped_task_id)) or {})
            if isinstance(snapshots, dict)
            else {}
        )
        retained_delivery = str(stopped_snapshot.get("delivery_text") or "").strip()
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None:
            try:
                runtime.cancel_component_task("wash", self.wash_task_id)
            except Exception:
                pass
        self.wash_cancel_requested = True
        self.wash_task_id += 1
        self.wash_running = False
        self.clear_wash_completion_status()
        self.wash_result_ready = False
        self.wash_current_stage_status = ""
        self.update_wash_output_actions()
        self.set_wash_running_state(False)
        self.set_wash_status("已停止生成。", self.colors["muted"])
        if retained_delivery:
            self.set_wash_output_text(
                retained_delivery,
                label_text="修改后：已停止 · 已保留已生成组件",
                label_color=self.colors["muted"],
            )
        else:
            self.set_wash_result_label("修改后：已停止", self.colors["muted"])
        if hasattr(self, "update_wash_generated_stats"):
            self.update_wash_generated_stats(state="error")

    def is_wash_task_cancelled(self, task_id):
        runtime = getattr(self, "agent_runtime", None)
        agent_cancelled = bool(
            runtime is not None
            and runtime.is_component_task_cancelled("wash", task_id)
        )
        return self.wash_cancel_requested or task_id != self.wash_task_id or agent_cancelled

    def _persist_wash_script_component_snapshot(
        self,
        task_id,
        *,
        body_text="",
        original_opening_text=None,
        opening_text=None,
        opening_type="",
        movie_ending_text=None,
        tv_ending_text=None,
        rejected_movie_ending_text=None,
        rejected_tv_ending_text=None,
        rejection_error="",
        delivery_text="",
    ):
        """Monotonically retain each completed optional script component.

        Opening and ending are independent model results.  Once one result is
        non-empty, a later cancellation, audit exception, or empty component
        must not turn it back into an empty string.  This snapshot is not a
        successful final delivery and never makes the draft exportable.
        """

        task_key = str(task_id)
        snapshots = getattr(self, "wash_script_component_snapshots", None)
        if not isinstance(snapshots, dict):
            snapshots = {}
            self.wash_script_component_snapshots = snapshots
        snapshot = dict(snapshots.get(task_key) or {})

        incoming = {
            "body_text": body_text,
            "original_opening_text": original_opening_text,
            "opening_text": opening_text,
            "movie_ending_text": movie_ending_text,
            "tv_ending_text": tv_ending_text,
            "rejected_movie_ending_text": rejected_movie_ending_text,
            "rejected_tv_ending_text": rejected_tv_ending_text,
            "rejection_error": rejection_error,
            "delivery_text": delivery_text,
        }
        persisted = {}
        for key, value in incoming.items():
            if value is None:
                continue
            clean = str(value or "").strip()
            if not clean:
                continue
            snapshot[key] = clean
            persisted[key] = clean
        clean_opening_type = str(opening_type or "").strip().lower()
        if persisted.get("opening_text") and clean_opening_type:
            snapshot["opening_type"] = clean_opening_type

        snapshots[task_key] = snapshot
        if task_id == getattr(self, "wash_task_id", None):
            self.wash_generated_body_text = str(snapshot.get("body_text") or "")
            self.wash_original_opening_text = str(snapshot.get("original_opening_text") or "")
            self.wash_opening_text = str(snapshot.get("opening_text") or "")
            self.wash_movie_ending_text = str(snapshot.get("movie_ending_text") or "")
            self.wash_tv_ending_text = str(snapshot.get("tv_ending_text") or "")
            self.wash_rejected_movie_ending_text = str(
                snapshot.get("rejected_movie_ending_text") or ""
            )
            self.wash_rejected_tv_ending_text = str(
                snapshot.get("rejected_tv_ending_text") or ""
            )
            retained_delivery = str(snapshot.get("delivery_text") or "").strip()
            if retained_delivery:
                self.wash_last_result = retained_delivery
            self.wash_result_ready = False

        persist_component = getattr(self, "persist_wash_script_component", None)
        if callable(persist_component) and task_id == getattr(self, "wash_task_id", None):
            component_payload = {}
            if persisted.get("opening_text"):
                component_payload["opening_text"] = persisted["opening_text"]
                component_payload["opening_type"] = clean_opening_type
            if persisted.get("movie_ending_text"):
                component_payload["movie_ending_text"] = persisted["movie_ending_text"]
            if persisted.get("tv_ending_text"):
                component_payload["tv_ending_text"] = persisted["tv_ending_text"]
            if persisted.get("rejected_movie_ending_text"):
                component_payload["movie_ending_text"] = persisted[
                    "rejected_movie_ending_text"
                ]
            if persisted.get("rejected_tv_ending_text"):
                component_payload["tv_ending_text"] = persisted[
                    "rejected_tv_ending_text"
                ]
            if component_payload:
                persist_component(**component_payload)

        retained_delivery = str(snapshot.get("delivery_text") or "").strip()
        if task_id == getattr(self, "wash_task_id", None) and retained_delivery:
            self.after(
                0,
                lambda task_id=task_id, text=retained_delivery: None
                if task_id != getattr(self, "wash_task_id", None)
                else self.set_wash_output_text(
                    text,
                    label_text="修改后：组件已生成 · 等待整体验收",
                    label_color="#ffd863",
                ),
            )
        return dict(snapshot)

    def build_wash_global_guard_context(self, source_text, context):
        lines = [self.clean_wash_line_spacing(line) for line in str(source_text or "").splitlines()]
        lines = [line for line in lines if line]
        if not lines:
            return ""
        roles = []
        for line in lines:
            match = re.match(r"^\[([^\]\n]{1,24})\]", line)
            if match:
                role = self.strip_dialogue_marker_word(match.group(1))
                if role and role not in roles and not self.is_unknown_dialogue_role(role):
                    roles.append(role)
        names = []
        name_pattern = re.compile(r"阿[\u4e00-\u9fff]{1,3}|[\u4e00-\u9fff]{1,4}(?:哥|姐|叔|爷|佛|警官|警司)")
        for line in lines[:220]:
            for match in name_pattern.finditer(line):
                name = match.group(0)
                if name not in names:
                    names.append(name)
        protected_facts = []
        fact_pattern = re.compile(r"(儿子|女儿|父亲|母亲|爸爸|妈妈|哥哥|姐姐|弟弟|妹妹|卧底|警察|毒枭|人质|五年|十年|\d+年|\d+天|\d+人)")
        for line in lines:
            if fact_pattern.search(line):
                normalized = self.truncate_inline_text(line, 72)
                if normalized not in protected_facts:
                    protected_facts.append(normalized)
            if len(protected_facts) >= 12:
                break

        def sample_block(items):
            return "\n".join(f"- {self.truncate_inline_text(item, 82)}" for item in items if item)

        first = lines[:6]
        mid_start = max(len(lines) // 2 - 3, 0)
        middle = lines[mid_start : mid_start + 6]
        ending = lines[-6:] if len(lines) > 6 else []
        pieces = [
            "全局剧情护栏（完整成稿必须遵守）：",
            f"- 片名：{context.get('movie_name') or '未确认'}",
            "- 不要编造原文没有的人物、死因、反转、结局、评价或豆瓣评分。",
            "- 保持人物关系、时间线、数字、亲属关系、人称和性别称谓，不要把儿子/女儿、他/她、数字年份互改。",
            self.format_movie_rating_context_for_prompt((context or {}).get("rating_context")),
        ]
        if roles or names:
            combined_names = []
            for item in roles + names:
                if item not in combined_names:
                    combined_names.append(item)
            pieces.append("- 已知人物/称谓：" + "、".join(combined_names[:24]))
        if protected_facts:
            pieces.append("关键事实原文：\n" + sample_block(protected_facts))
        pieces.append("原文开头参考：\n" + sample_block(first))
        if middle:
            pieces.append("原文中段参考：\n" + sample_block(middle))
        if ending:
            pieces.append("原文结尾参考：\n" + sample_block(ending))
        return "\n\n".join(piece for piece in pieces if piece).strip()

    def _wash_pipeline_worker(self, task_id, source_text, selected_model, context):
        runtime_getter = getattr(self, "get_agent_runtime_for_task", None)
        runtime = runtime_getter() if callable(runtime_getter) else getattr(self, "agent_runtime", None)
        if runtime is not None:
            agent_context = dict(context or {})
            agent_context["source_text"] = source_text
            fallback_length_context = resolve_length_target_context(
                "wash",
                source_text,
                mode="custom",
                custom_target_chars=agent_context.get("custom_target_chars"),
                supplement_ending=bool(agent_context.get("supplement_ending")),
                source_chars=int(self.count_wash_text_chars(source_text) or 0),
            )
            for key, value in fallback_length_context.items():
                agent_context.setdefault(key, value)
            agent_context.setdefault("increment_ratio_min", 25.0)
            agent_context.setdefault("increment_ratio_max", 30.0)
            agent_context.setdefault("similarity_limit", 50.0)
            agent_context.setdefault("output_format", "[角色名]台词 / 【角色名】台词（保持原稿括号样式）")
            return runtime.run_component_task(
                "wash",
                task_id,
                instruction="按照当前爆款洗稿设置处理整篇文案",
                model=selected_model,
                context=agent_context,
                executor=lambda: self._wash_pipeline_worker_impl(
                    task_id,
                    source_text,
                    selected_model,
                    agent_context,
                ),
            )
        return self._wash_pipeline_worker_impl(task_id, source_text, selected_model, context)

    def _wash_pipeline_worker_impl(self, task_id, source_text, selected_model, context):
        # Keep generated drafts recoverable as soon as they exist.  The source
        # draft itself remains user input, not an exportable AI result.
        payload = {}
        body_source = str(source_text or "").strip()
        final_text = ""
        body_text = ""
        delivery_text = ""
        original_opening = ""
        opening_text = ""
        movie_ending_text = ""
        tv_ending_text = ""
        try:
            context = context if isinstance(context, dict) else {}
            api = AggregateAIAPI(_config.AI_SETTINGS_PATH)
            request_settings = api.settings.setdefault("request", {})
            request_settings["timeout"] = max(int(request_settings.get("timeout", 60) or 60), 420)
            self.schedule_wash_stage_status(task_id, "1/6 识别电影信息")
            try:
                ensure_video_copywriting_source_identity(
                    context,
                    evidence_text=source_text,
                    movie_name=context.get("movie_name") or "",
                )
            except Exception as identity_error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"自动作品定位卡生成失败，爆款洗稿已按原稿继续：{identity_error}", level="WARN")
            context["movie_name"] = self.resolve_wash_movie_name(api, task_id, source_text, selected_model, context)
            try:
                context["rating_context"] = self.get_movie_rating_context(context.get("movie_name", ""), source_text)
            except Exception as rating_error:
                context["rating_context"] = {"available": False, "selected": None, "candidates": []}
                self.append_backend_log(f"平台评分实时检索失败，爆款洗稿将禁止编造具体评分：{redact_ai_secret(str(rating_error))[:120]}", level="WARN")
            if self.is_wash_task_cancelled(task_id):
                return
            self.schedule_wash_stage_status(task_id, "2/6 建立剧情护栏")
            context["wash_full_source_chars"] = self.count_wash_text_chars(source_text)
            context["global_guard"] = self.build_wash_global_guard_context(source_text, context)

            requested_supplement_opening = bool((context or {}).get("supplement_opening"))
            movie_opening = bool((context or {}).get("movie_opening"))
            explicit_tv_opening = bool((context or {}).get("tv_opening"))
            legacy_tv_opening = bool(
                requested_supplement_opening
                and not movie_opening
                and not explicit_tv_opening
            )
            tv_opening = bool(explicit_tv_opening or legacy_tv_opening)
            supplement_ending = bool((context or {}).get("supplement_ending"))
            tv_ending = bool((context or {}).get("tv_ending"))
            segment_research_enabled = bool(
                (context or {}).get("segment_research_enabled")
                or (context or {}).get("segmentResearchEnabled")
            )
            if segment_research_enabled:
                movie_opening = False
                tv_opening = False
                supplement_ending = False
                tv_ending = False
            elif movie_opening:
                tv_opening = False
                tv_ending = False
            elif explicit_tv_opening:
                movie_opening = False
                supplement_ending = False
            else:
                if supplement_ending:
                    tv_opening = False
                if tv_ending and supplement_ending:
                    supplement_ending = False
            if tv_ending and supplement_ending:
                supplement_ending = False
            supplement_opening = bool(movie_opening or tv_opening)
            opening_type = "movie" if movie_opening else ("tv" if tv_opening else "")
            context["supplement_opening"] = supplement_opening
            context["movie_opening"] = movie_opening
            context["tv_opening"] = tv_opening
            context["opening_type"] = opening_type
            context["supplement_ending"] = supplement_ending
            context["tv_ending"] = tv_ending
            if supplement_opening and str((context or {}).get("opening_style") or "").strip() == "对白开头":
                original_opening, body_source = self.split_wash_full_original_opening(source_text)
            else:
                original_opening, body_source = "", source_text
            context["wash_original_opening"] = original_opening
            context["wash_original_opening_seconds"] = self.estimate_wash_full_original_opening_seconds(original_opening)
            context["wash_body_source_chars"] = self.count_wash_text_chars(body_source)

            context["source_increment_ratio"] = None
            self.schedule_wash_stage_status(task_id, "3/6 生成爆款正文")
            final_text = self.run_wash_full_generation(
                api,
                task_id,
                body_source,
                selected_model,
                context,
                "",
            )
            if self.is_wash_task_cancelled(task_id):
                return

            dialogue_repaired = False

            def guard_wash_dialogue(text, phase):
                if not self.wash_full_dialogue_lines_preserved(body_source, text):
                    self.append_backend_log(
                        f"爆款正文{phase}发现受保护对白不一致；本地代码不改写，"
                        "该失败项仅作为本地只读质量提醒保留，单次正文不会自动改写。",
                        level="WARN",
                    )
                return str(text or "").strip()

            def prepare_body_for_optional_ending(text):
                clean = str(text or "").strip()
                if tv_ending:
                    prepared = prepare_tv_body_for_dedicated_ending(clean)
                elif supplement_ending:
                    prepared = strip_replaceable_outro(clean)
                else:
                    return clean
                if self.wash_full_dialogue_lines_preserved(body_source, prepared):
                    return prepared
                self.append_backend_log(
                    "爆款原稿旧结尾包含受保护对白；为保证对白逐条、逐字、逐序保留，已跳过旧结尾剥离。",
                    level="WARN",
                )
                return clean

            final_text = self.normalize_increment_blocks_away_from_dialogue(
                self.normalize_wash_increment_line_breaks(final_text)
            )
            final_text = self.preserve_increment_labels_for_display(final_text)
            final_text = self.normalize_voiceover_numbers(final_text)
            final_text = self.normalize_movie_rating_claims(final_text, context.get("rating_context"))
            final_text = prepare_body_for_optional_ending(final_text)
            final_text = guard_wash_dialogue(final_text, "初稿")
            if not final_text:
                raise RuntimeError("AI 接口有响应，但没有返回文案内容。")
            self.after(
                0,
                lambda text=final_text, task_id=task_id: None
                if self.is_wash_task_cancelled(task_id)
                else self.publish_wash_partial_output(task_id, text),
            )

            self.schedule_wash_stage_status(task_id, "4/6 验收爆款正文")
            if self.is_wash_task_cancelled(task_id):
                return
            final_text = self.normalize_increment_blocks_away_from_dialogue(
                self.normalize_wash_increment_line_breaks(final_text)
            )
            final_text = self.preserve_increment_labels_for_display(final_text)
            final_text = self.normalize_voiceover_numbers(final_text)
            final_text = self.normalize_movie_rating_claims(final_text, context.get("rating_context"))
            final_text = guard_wash_dialogue(final_text, "本地验收")
            # The writer owns exactly one body request.  Quality findings stay
            # read-only and are reported after delivery; they never reopen the
            # content-generation route for any model family.
            one_pass_delivery = True
            repair_rounds = 0
            ending_repaired = False
            increment_repaired = False
            length_repaired = False
            body_quality_report = self.audit_wash_full_body_quality(
                api,
                selected_model,
                body_source,
                final_text,
                context,
                include_semantic_audit=False,
            )
            if body_quality_report.get("semantic_audit_gap"):
                self.append_backend_log(body_quality_report["semantic_audit_gap"], level="WARN")

            def build_wash_quality_payload():
                semantic_audit = dict(body_quality_report.get("semantic_audit") or {})
                semantic_audit_gap = str(
                    body_quality_report.get("semantic_audit_gap") or ""
                ).strip()
                metrics = {
                    key: value
                    for key, value in semantic_audit.items()
                    if key
                    not in {
                        "available",
                        "issues",
                        "reason",
                        "weak_spots",
                        "retention_quality_passed",
                        "retention_quality_issues",
                    }
                }
                ending_passed, ending_reason = True, ""
                ending_char_count = None
                increment_ratio = metrics.get("increment_ratio")
                ai_similarity = body_quality_report.get("similarity")
                semantic_issues = list(semantic_audit.get("issues") or [])
                reuse_report = dict(body_quality_report.get("narration_reuse") or {})
                quality_messages = [semantic_audit_gap] if semantic_audit_gap else []
                return {
                    "text": final_text,
                    "source_text": body_source,
                    "word_count": int(self.count_wash_text_chars(final_text) or 0),
                    "effective_word_count": int(self.count_wash_text_chars(final_text) or 0),
                    "word_tolerance": 0,
                    "increment_ratio": increment_ratio,
                    "dialogue_ratio": body_quality_report.get("dialogue_ratio"),
                    "source_dialogue_ratio": body_quality_report.get("source_dialogue_ratio"),
                    "ai_metrics": metrics,
                    "body_semantic_audit": semantic_audit,
                    "semantic_audit_available": bool(body_quality_report.get("semantic_audit_available")),
                    "semantic_audit_passed": bool(body_quality_report.get("semantic_audit_available")) and not semantic_issues,
                    "semantic_audit_issues": semantic_issues,
                    "quality_delivery_warning": bool(semantic_audit_gap),
                    "quality_issue_messages": quality_messages,
                    "similarity": ai_similarity,
                    "local_similarity": self.calculate_wash_similarity(body_source, final_text),
                    "auto_repair_rounds": repair_rounds,
                    "repair_rounds": repair_rounds,
                    "ending_repair_applied": ending_repaired,
                    "ending_repair_reason": "" if ending_passed else ending_reason,
                    "ending_type": "movie" if supplement_ending else ("tv" if tv_ending else ""),
                    "ending_char_count": ending_char_count,
                    "ending_pending": bool(tv_ending or supplement_ending),
                    "source_increment_ratio": context.get("source_increment_ratio"),
                    "increment_repair_applied": increment_repaired,
                    "increment_repair_reason": "；".join(str(item) for item in semantic_issues),
                    "length_repair_applied": length_repaired,
                    "dialogue_repair_applied": dialogue_repaired,
                    "dialogue_issue": str(body_quality_report.get("dialogue_issue") or ""),
                    "dialogue_gap_alignment_audit": dict(
                        body_quality_report.get("dialogue_gap_alignment_audit") or {}
                    ),
                    "dialogue_gap_alignment_passed": bool(
                        body_quality_report.get("dialogue_gap_alignment_passed", True)
                    ),
                    "length_issue": str(body_quality_report.get("length_issue") or ""),
                    "density_issue": str(body_quality_report.get("density_issue") or ""),
                    "narration_reuse_audit": reuse_report,
                    "narration_reuse_passed": bool(reuse_report.get("passed", True)),
                    "reused_narration_line_count": int(reuse_report.get("reused_line_count") or 0),
                    "one_shot_mode": repair_rounds == 0,
                    "supplement_opening": supplement_opening,
                    "movie_opening": movie_opening,
                    "tv_opening": tv_opening,
                    "opening_type": opening_type,
                    "supplement_ending": supplement_ending,
                }

            payload = build_wash_quality_payload()
            runtime = getattr(self, "agent_runtime", None)

            body_audit_owned_agent_codes = {
                "increment_ratio",
                "increment_ratio_missing",
                "original_ratio",
                "original_ratio_missing",
            }

            def actionable_agent_body_issues(issues, *, full_delivery=False):
                # Before supplementary components are assembled, a body-only
                # ratio cannot represent the delivery ratio.  After assembly,
                # the final agent audit owns increment_ratio and must surface
                # it against the complete delivery instead of filtering it.
                ignored_codes = (
                    {"original_ratio", "original_ratio_missing"}
                    if full_delivery
                    else body_audit_owned_agent_codes
                )
                return [
                    issue
                    for issue in issues
                    if str(getattr(issue, "code", "") or "").strip()
                    not in ignored_codes
                ]

            if runtime is not None:
                final_report = runtime.review_component_result("wash", task_id, payload)
                delivery_issues = self.get_wash_quality_delivery_issues(final_report)
                actionable_delivery_issues = actionable_agent_body_issues(delivery_issues)
                if actionable_delivery_issues:
                    payload = self.merge_wash_quality_hard_issues_into_payload(payload, actionable_delivery_issues)
                    issue_text = "；".join(str(getattr(issue, "message", "") or "") for issue in actionable_delivery_issues[:5])
                    self.append_backend_log(
                        f"爆款洗稿统一质检提醒，已按可交付展示：{issue_text}",
                        level="WARN",
                    )
            else:
                delivery_issues = []

            def actionable_agent_body_issue_messages(issues):
                return [
                    str(getattr(issue, "message", "") or "").strip()
                    for issue in actionable_agent_body_issues(issues)
                    if str(getattr(issue, "message", "") or "").strip()
                ]

            combined_body_issues = list(body_quality_report.get("issues") or [])
            combined_body_issues.extend(actionable_agent_body_issue_messages(delivery_issues))
            combined_body_issues = list(dict.fromkeys(combined_body_issues))
            if combined_body_issues and not one_pass_delivery:
                initial_length_issue_text = str(body_quality_report.get("length_issue") or "")
                initial_length_issue = bool(initial_length_issue_text)
                initial_semantic_issue = bool(
                    (body_quality_report.get("semantic_audit") or {}).get("issues")
                )
                unresolved = combined_body_issues
                for repair_attempt in range(1, 3):
                    body_quality_report["issues"] = unresolved
                    self.append_backend_log(
                        f"爆款正文开始第 {repair_attempt}/2 次受控修复；修复前版本已保留。"
                    )
                    repaired_text, repaired = self.repair_wash_full_body_quality_once(
                        api,
                        task_id,
                        body_source,
                        final_text,
                        selected_model,
                        context,
                        body_quality_report,
                    )
                    if self.is_wash_task_cancelled(task_id):
                        return
                    if not repaired:
                        self.append_backend_log(
                            f"爆款正文第 {repair_attempt}/2 次受控修复未产生新版本，继续保留当前正文。",
                            level="WARN",
                        )
                        continue

                    candidate_text = self.normalize_increment_blocks_away_from_dialogue(
                        self.normalize_wash_increment_line_breaks(repaired_text)
                    )
                    candidate_text = self.preserve_increment_labels_for_display(candidate_text)
                    candidate_text = self.normalize_voiceover_numbers(candidate_text)
                    candidate_text = self.normalize_movie_rating_claims(
                        candidate_text,
                        context.get("rating_context"),
                    )
                    candidate_text = prepare_body_for_optional_ending(candidate_text)
                    if not candidate_text or not self.wash_full_dialogue_lines_preserved(
                        body_source,
                        candidate_text,
                    ):
                        self.append_backend_log(
                            f"爆款正文第 {repair_attempt}/2 次修复结果为空或破坏锁定对白，已丢弃该候选并保留上一版。",
                            level="WARN",
                        )
                        continue

                    final_text = guard_wash_dialogue(
                        candidate_text,
                        f"第 {repair_attempt}/2 次受控修复",
                    )
                    repair_rounds += 1
                    self.after(
                        0,
                        lambda text=final_text, task_id=task_id: None
                        if self.is_wash_task_cancelled(task_id)
                        else self.publish_wash_partial_output(task_id, text),
                    )
                    body_quality_report = self.audit_wash_full_body_quality(
                        api,
                        selected_model,
                        body_source,
                        final_text,
                        context,
                        include_semantic_audit=False,
                    )
                    if body_quality_report.get("semantic_audit_gap"):
                        self.append_backend_log(
                            body_quality_report["semantic_audit_gap"],
                            level="WARN",
                        )
                    payload = build_wash_quality_payload()
                    recheck_delivery_issues = []
                    if runtime is not None:
                        recheck_report = runtime.review_component_result(
                            "wash",
                            task_id,
                            payload,
                        )
                        recheck_delivery_issues = self.get_wash_quality_delivery_issues(
                            recheck_report
                        )
                    unresolved = list(body_quality_report.get("issues") or [])
                    unresolved.extend(
                        actionable_agent_body_issue_messages(recheck_delivery_issues)
                    )
                    unresolved = list(dict.fromkeys(unresolved))
                    if not unresolved:
                        self.append_backend_log(
                            f"爆款正文第 {repair_attempt}/2 次受控修复已通过只读复验。"
                        )
                        break

                length_repaired = bool(repair_rounds and initial_length_issue)
                increment_repaired = bool(repair_rounds and initial_semantic_issue)
                payload = build_wash_quality_payload()
                if unresolved:
                    existing_messages = [
                        str(item).strip()
                        for item in payload.get("quality_issue_messages") or []
                        if str(item).strip()
                    ]
                    payload["quality_delivery_warning"] = True
                    payload["quality_issue_messages"] = list(
                        dict.fromkeys([*existing_messages, *unresolved])
                    )
                    payload["semantic_audit_passed"] = False
                    payload["semantic_audit_issues"] = list(
                        dict.fromkeys(
                            [
                                *list(payload.get("semantic_audit_issues") or []),
                                *unresolved,
                            ]
                        )
                    )
                    self.append_backend_log(
                        "爆款正文两次修复额度结束后仍有质量提醒，最佳可用稿已保留并允许导出："
                        + "；".join(unresolved[:8]),
                        level="WARN",
                    )
            elif combined_body_issues:
                self.append_backend_log(
                    "爆款正文已按单次生成策略保留首稿；"
                    "本地只读质检未触发自动远程修复。",
                    level="INFO",
                )
            payload["qualityRepairLimit"] = 0
            payload["quality_repair_limit"] = 0
            payload["qualityRepairDisabled"] = True
            payload["quality_repair_disabled"] = True
            payload["qualityRepairDisabledReason"] = "single_generation_delivery"
            payload["quality_repair_disabled_reason"] = "single_generation_delivery"
            length_issue = str(payload.get("length_issue") or "")
            density_issue = str(payload.get("density_issue") or "")
            ending_repair_reason = str(payload.get("ending_repair_reason") or "")
            if length_issue:
                length_is_over = bool(re.search(r"(超出|超过|偏多|上限)", length_issue)) and not re.search(
                    r"(不足|低于|少于|下限)",
                    length_issue,
                )
                if length_is_over:
                    self.append_backend_log(f"爆款洗稿统一质检字数记录：{length_issue}")
                else:
                    self.append_backend_log(f"爆款洗稿统一质检字数提示：{length_issue}", level="WARN")
            if density_issue:
                self.append_backend_log(f"爆款洗稿统一质检叙事密度记录：{density_issue}")
            if ending_repair_reason:
                self.append_backend_log(f"爆款洗稿统一质检结尾提示：{ending_repair_reason}", level="WARN")
            body_text = final_text.strip()
            opening_text = ""
            movie_ending_text = ""
            tv_ending_text = ""
            delivery_text = body_text

            def add_optional_component_warning(message, *, opening=False, ending=False):
                warning = str(message or "").strip()
                if not warning:
                    return
                payload["quality_delivery_warning"] = True
                payload["quality_issue_messages"] = list(
                    dict.fromkeys(
                        [
                            *list(payload.get("quality_issue_messages") or []),
                            warning,
                        ]
                    )
                )
                if opening or ending:
                    payload["bodyRetained"] = True
                    payload["body_retained"] = True
                    payload["exportable"] = True
                if ending:
                    payload["ending_repair_reason"] = warning
                self.append_backend_log(
                    f"{warning}；正文和已成功组件继续保留，任务仍可导出。",
                    level="WARN",
                )

            def new_wash_stage_api():
                stage_api = AggregateAIAPI(_config.AI_SETTINGS_PATH)
                stage_request = stage_api.settings.setdefault("request", {})
                stage_request["timeout"] = max(int(stage_request.get("timeout", 60) or 60), 180)
                return stage_api

            opening_context = {
                **context,
                "body_text": body_text,
                "opening_type": opening_type,
                "movie_opening": movie_opening,
                "tv_opening": tv_opening,
            }
            ending_context = {
                **context,
                "body_text": body_text,
                "rating_context": context.get("rating_context"),
            }

            if supplement_opening:
                opening_label = "电影补开头" if movie_opening else "电视剧补开头"
                self.schedule_wash_stage_status(task_id, f"5/6 生成{opening_label}")
                opening_failure = ""
                try:
                    opening_text = generate_contract_opening(
                        new_wash_stage_api(),
                        AIManager,
                        selected_model,
                        body_text,
                        "wash",
                        context=opening_context,
                        original_opening=original_opening,
                    )
                except Exception as error:
                    opening_text = str(getattr(error, "generated_text", "") or "").strip()
                    opening_failure = (
                        f"爆款{opening_label}生成或校验失败："
                        f"{redact_ai_secret(str(error))[:160]}"
                    )
                    if opening_text:
                        add_optional_component_warning(
                            opening_failure,
                            opening=True,
                        )
                if self.is_wash_task_cancelled(task_id):
                    return
                if not str(opening_text or "").strip():
                    add_optional_component_warning(
                        opening_failure
                        or f"爆款{opening_label}没有返回可用开头",
                        opening=True,
                    )
                    delivery_text = compose_opening_body(
                        original_opening,
                        "",
                        body_text,
                    )
                else:
                    opening_text = str(opening_text).strip()
                    delivery_text = compose_opening_body(original_opening, opening_text, body_text)
                    self._persist_wash_script_component_snapshot(
                        task_id,
                        body_text=body_text,
                        original_opening_text=original_opening,
                        opening_text=opening_text,
                        opening_type=opening_type,
                        delivery_text=delivery_text,
                    )
                    self.append_backend_log(
                        f"爆款{opening_label}已基于完整正文单独生成：{count_opening_chars(opening_text)} 字，正文目标字数不包含这部分。"
                    )
            elif original_opening:
                delivery_text = compose_opening_body(original_opening, "", body_text)

            if tv_ending:
                self.schedule_wash_stage_status(task_id, "6/6 生成电视剧专用结尾")
                tv_ending_failure = ""
                try:
                    tv_ending_text = generate_tv_ending(
                        new_wash_stage_api(),
                        AIManager,
                        selected_model,
                        body_text,
                        "wash",
                        context=ending_context,
                    )
                except GeneratedEndingRejectedError as error:
                    rejected_text = str(error.generated_text or "").strip()
                    if rejected_text:
                        self._persist_wash_script_component_snapshot(
                            task_id,
                            body_text=body_text,
                            original_opening_text=original_opening,
                            rejected_tv_ending_text=rejected_text,
                            rejection_error=error.validation_error,
                            delivery_text=compose_tv_ending(delivery_text, rejected_text),
                        )
                        tv_ending_text = rejected_text
                        ending_warning = f"电视剧专用结尾质量提醒：{error.validation_error}"
                        add_optional_component_warning(ending_warning, ending=True)
                    else:
                        tv_ending_failure = (
                            "电视剧专用结尾生成结果未通过校验："
                            f"{error.validation_error}"
                        )
                except Exception as error:
                    tv_ending_text = ""
                    tv_ending_failure = (
                        "电视剧专用结尾生成失败："
                        f"{redact_ai_secret(str(error))[:160]}"
                    )
                if self.is_wash_task_cancelled(task_id):
                    return
                if not str(tv_ending_text or "").strip():
                    add_optional_component_warning(
                        tv_ending_failure
                        or "爆款电视剧专用结尾没有返回可用结尾",
                        ending=True,
                    )
                else:
                    tv_ending_text = str(tv_ending_text).strip()
                    delivery_text = compose_tv_ending(delivery_text, tv_ending_text)
                    self._persist_wash_script_component_snapshot(
                        task_id,
                        body_text=body_text,
                        original_opening_text=original_opening,
                        tv_ending_text=tv_ending_text,
                        delivery_text=delivery_text,
                    )
            elif supplement_ending:
                self.schedule_wash_stage_status(task_id, "6/6 生成电影专用结尾")
                movie_ending_failure = ""
                try:
                    movie_ending_text = generate_movie_ending(
                        new_wash_stage_api(),
                        AIManager,
                        selected_model,
                        body_text,
                        "wash",
                        context=ending_context,
                    )
                except GeneratedEndingRejectedError as error:
                    rejected_text = str(error.generated_text or "").strip()
                    if rejected_text:
                        self._persist_wash_script_component_snapshot(
                            task_id,
                            body_text=body_text,
                            original_opening_text=original_opening,
                            rejected_movie_ending_text=rejected_text,
                            rejection_error=error.validation_error,
                            delivery_text=compose_movie_ending(delivery_text, rejected_text),
                        )
                        movie_ending_text = rejected_text
                        ending_warning = f"电影专用结尾质量提醒：{error.validation_error}"
                        add_optional_component_warning(ending_warning, ending=True)
                    else:
                        movie_ending_failure = (
                            "电影专用结尾生成结果未通过校验："
                            f"{error.validation_error}"
                        )
                except Exception as error:
                    movie_ending_text = ""
                    movie_ending_failure = (
                        "电影专用结尾生成失败："
                        f"{redact_ai_secret(str(error))[:160]}"
                    )
                if self.is_wash_task_cancelled(task_id):
                    return
                if not str(movie_ending_text or "").strip():
                    add_optional_component_warning(
                        movie_ending_failure
                        or "爆款电影专用结尾没有返回可用结尾",
                        ending=True,
                    )
                else:
                    movie_ending_text = str(movie_ending_text).strip()
                    delivery_text = compose_movie_ending(delivery_text, movie_ending_text)
                    self._persist_wash_script_component_snapshot(
                        task_id,
                        body_text=body_text,
                        original_opening_text=original_opening,
                        movie_ending_text=movie_ending_text,
                        delivery_text=delivery_text,
                    )

            assembled_opening_text = compose_opening_body(original_opening, opening_text, "")
            self.schedule_wash_stage_status(task_id, "完成拼接，审计交付指标")
            reviewed_metrics = self.review_wash_full_delivery_metrics(
                new_wash_stage_api(),
                selected_model,
                source_text,
                body_text,
                assembled_opening_text,
                movie_ending_text,
                tv_ending_text,
                delivery_text,
            )
            reviewed_metrics = dict(reviewed_metrics or {})
            metrics_audit_complete = bool(reviewed_metrics.get("metricsAuditComplete"))
            payload["metricsAuditComplete"] = metrics_audit_complete
            payload["metrics_audit_complete"] = metrics_audit_complete
            payload["metricsAuditReadOnly"] = True
            payload["metrics_audit_read_only"] = True
            payload["metricsAuditCallCount"] = 1
            payload["metrics_audit_call_count"] = 1
            self.wash_full_last_metrics = dict(reviewed_metrics)
            payload["ai_metrics"] = dict(reviewed_metrics)
            if metrics_audit_complete:
                payload["source_dialogue_ratio"] = reviewed_metrics.get("source_dialogue_ratio")
                payload["increment_ratio"] = reviewed_metrics.get("increment_ratio")
                payload["dialogue_ratio"] = reviewed_metrics.get("dialogue_ratio")
                payload["similarity"] = reviewed_metrics.get("similarity_percent")
            else:
                self.append_backend_log("爆款最终拼接后的只读指标审计未返回完整结果。", level="WARN")

            retention_passed, retention_issues = evaluate_retention_metrics(
                reviewed_metrics,
                "wash",
                require_all=True,
            )
            payload["retention_quality_passed"] = retention_passed
            payload["retention_quality_issues"] = retention_issues
            if retention_issues:
                add_optional_component_warning(
                    "平台留存与节奏审计提醒：" + "；".join(retention_issues[:8])
                )

            payload["body_text"] = body_text
            payload["source_text"] = source_text
            payload["opening_text"] = opening_text
            payload["original_opening_text"] = original_opening
            payload["movie_ending_text"] = movie_ending_text
            payload["tv_ending_text"] = tv_ending_text
            payload["tv_ending"] = tv_ending
            if tv_ending:
                ending_contract = get_ending_contract("wash", "tv")
                payload["ending_type"] = "tv"
                payload["ending_char_count"] = count_ending_chars(tv_ending_text)
                payload["ending_pending"] = False
                payload["ending_word_target"] = ending_contract.target_chars
                payload["ending_word_min"] = ending_contract.min_chars
                payload["ending_word_max"] = ending_contract.max_chars
                if hasattr(self, "append_backend_log"):
                    ending_chars = payload.get("ending_char_count")
                    if isinstance(ending_chars, (int, float)) and ending_contract.min_chars <= int(ending_chars) <= ending_contract.max_chars:
                        self.append_backend_log(
                            f"爆款电视剧专用结尾首轮统计通过：{int(ending_chars)} 字，"
                            f"要求 {ending_contract.min_chars}-{ending_contract.max_chars} 字。"
                        )
                    else:
                        self.append_backend_log("爆款电视剧专用结尾字数未进入合同区间。", level="WARN")
            elif supplement_ending:
                ending_contract = get_ending_contract("wash", "movie")
                payload["ending_char_count"] = count_ending_chars(movie_ending_text)
                payload["ending_pending"] = False
                payload["ending_word_target"] = ending_contract.target_chars
                payload["ending_word_min"] = ending_contract.min_chars
                payload["ending_word_max"] = ending_contract.max_chars
                if hasattr(self, "append_backend_log"):
                    ending_chars = int(payload.get("ending_char_count") or 0)
                    if ending_contract.min_chars <= ending_chars <= ending_contract.max_chars:
                        self.append_backend_log(
                            f"爆款电影专用结尾首轮统计通过：{ending_chars} 字，"
                            f"要求 {ending_contract.min_chars}-{ending_contract.max_chars} 字。"
                        )
                    else:
                        self.append_backend_log(
                            "爆款电影专用结尾字数未进入合同区间。",
                            level="WARN",
                        )
            else:
                payload["ending_pending"] = False
            payload["body_word_count"] = int(self.count_wash_text_chars(body_text) or 0)
            payload["text"] = delivery_text
            payload["word_count"] = int(self.count_wash_text_chars(delivery_text) or 0)
            payload["effective_word_count"] = payload["body_word_count"]
            payload["exportable"] = True
            self._persist_wash_script_component_snapshot(
                task_id,
                body_text=body_text,
                original_opening_text=original_opening,
                opening_text=opening_text,
                opening_type=opening_type,
                movie_ending_text=movie_ending_text,
                tv_ending_text=tv_ending_text,
                delivery_text=delivery_text,
            )
            if runtime is not None:
                final_delivery_report = runtime.review_component_result("wash", task_id, payload)
                delivery_issues = self.get_wash_quality_delivery_issues(final_delivery_report)
                actionable_delivery_issues = actionable_agent_body_issues(
                    delivery_issues,
                    full_delivery=True,
                )
                if actionable_delivery_issues:
                    payload = self.merge_wash_quality_hard_issues_into_payload(payload, actionable_delivery_issues)
                    issue_text = "；".join(str(getattr(issue, "message", "") or "") for issue in actionable_delivery_issues[:5])
                    self.append_backend_log(
                        f"爆款最终交付仍有质检提醒，已按可交付预览展示：{issue_text}",
                        level="WARN",
                    )
        except Exception as error:
            if not self.is_wash_task_cancelled(task_id):
                snapshots = getattr(self, "wash_script_component_snapshots", None)
                snapshot = (
                    dict(snapshots.get(str(task_id)) or {})
                    if isinstance(snapshots, dict)
                    else {}
                )
                fallback_text = ""
                fallback_body_text = ""
                fallback_candidates = (
                    (delivery_text, (source_text,), body_text or final_text),
                    (snapshot.get("delivery_text"), (source_text,), snapshot.get("body_text")),
                    (body_text, (body_source, source_text), body_text),
                    (snapshot.get("body_text"), (body_source, source_text), snapshot.get("body_text")),
                    (final_text, (body_source, source_text), final_text),
                )
                for candidate, source_candidates, candidate_body in fallback_candidates:
                    candidate = str(candidate or "").strip()
                    if self.wash_generated_candidate_is_distinct_from_sources(
                        candidate,
                        *source_candidates,
                    ):
                        fallback_text = candidate
                        fallback_body_text = str(candidate_body or candidate).strip()
                        break
                fallback_reason = redact_ai_secret(str(error))[:240]
                if not fallback_text:
                    failure_message = (
                        "爆款洗稿流程异常，且没有保留到可交付的生成正文；"
                        "原稿不会作为爆款成品返回，请稍后重试。"
                    )
                    if hasattr(self, "append_backend_log"):
                        try:
                            self.append_backend_log(
                                "爆款洗稿流程异常，未交付原稿兜底："
                                f"{redact_ai_secret(str(error))[:180]}\n{traceback.format_exc()}",
                                level="WARN",
                            )
                        except Exception:
                            pass
                    self.after(
                        0,
                        lambda message=f"{failure_message}（{fallback_reason}）", task_id=task_id: self.finish_wash_pipeline(
                            False,
                            message,
                            task_id=task_id,
                        ),
                    )
                    return
                fallback_payload = dict(payload) if isinstance(payload, dict) else {}
                existing_messages = [
                    str(item).strip()
                    for item in fallback_payload.get("quality_issue_messages") or []
                    if str(item).strip()
                ]
                fallback_warning = (
                    "生成流程出现异常，系统已自动保留当前最佳可用稿；"
                    "建议核对黄色质量提醒后再导出。"
                )
                fallback_payload.update(
                    {
                        "text": fallback_text,
                        "body_text": fallback_body_text,
                        "source_text": str(source_text or "").strip(),
                        "word_count": int(self.count_wash_text_chars(fallback_text) or 0),
                        "effective_word_count": int(
                            self.count_wash_text_chars(fallback_body_text)
                            or 0
                        ),
                        "quality_delivery_warning": True,
                        "quality_issue_messages": list(
                            dict.fromkeys([*existing_messages, fallback_warning])
                        ),
                        "fallback_used": True,
                        "fallback_reason": fallback_reason,
                        "exportable": True,
                    }
                )
                if hasattr(self, "append_backend_log"):
                    try:
                        self.append_backend_log(
                            "爆款洗稿流程异常，已降级交付当前最佳可用稿："
                            f"{redact_ai_secret(str(error))[:180]}\n{traceback.format_exc()}",
                            level="WARN",
                        )
                    except Exception:
                        pass
                self.after(
                    0,
                    lambda data=fallback_payload, task_id=task_id: self.finish_wash_pipeline(
                        True,
                        data,
                        task_id=task_id,
                    ),
                )
            return

        self.after(0, lambda data=payload, task_id=task_id: self.finish_wash_pipeline(True, data, task_id=task_id))

# -*- coding: utf-8 -*-
"""Selected-script background pipeline worker."""

from __future__ import annotations

import re
import time

from shuying_app.features.copywriting_quality_floor import (
    normalize_copywriting_oral_line_breaks,
)
from shuying_app.features.opening_strategy_memory import build_recent_anonymous_opening_trace_instruction
from shuying_app.features.script_workspace.ending_contract import (
    GeneratedEndingRejectedError,
    count_ending_chars,
    get_ending_contract,
)
from shuying_app.features.script_workspace.movie_ending import compose_movie_ending, generate_movie_ending
from shuying_app.features.script_workspace.opening_contract import (
    compose_opening_body,
    count_opening_chars,
    generate_contract_opening,
)
from shuying_app.features.script_workspace.tv_ending import (
    compose_tv_ending,
    generate_tv_ending,
    prepare_tv_body_for_dedicated_ending,
)
from shuying_app.features.selected.quality_contract import (
    SELECTED_EVIDENCE_MODE_RECOVERY,
    SELECTED_EVIDENCE_MODE_SOURCE_LOCKED,
    build_selected_source_locked_evidence,
    resolve_selected_evidence_mode,
    selected_source_boundary_sufficient,
)
from shuying_app.features.selected.dialogue_blocks import (
    protected_dialogue_lines_preserved,
)
from shuying_app.services.ai_errors import AINoVisibleTextError
from shuying_app.services.story_evidence_policy import apply_story_evidence_policy
from shuying_app.features.video_copywriting.source_identity import ensure_video_copywriting_source_identity

_deps = {}


def configure_selected_logic_worker_dependencies(**deps):
    _deps.update(deps)
    globals().update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"selected logic dependency not configured: {name}")
    return value


def _selected_research_failure_details(value, *, _depth=0):
    """Keep useful nested lookup failures without leaking an entire research pack."""

    if not isinstance(value, dict) or _depth > 2:
        return []
    details = []
    for key in (
        "official_web_search_error",
        "public_episode_search_error",
        "public_movie_search_error",
        "error",
        "reason",
    ):
        detail = str(value.get(key) or "").strip()
        if detail and detail not in details:
            details.append(detail[:220])
    for key in ("movie_lookup", "tv_lookup"):
        for detail in _selected_research_failure_details(value.get(key), _depth=_depth + 1):
            if detail not in details:
                details.append(detail)
    return details[:8]


_SELECTED_TERMINAL_USAGE_KEYS = (
    "input_tokens",
    "output_tokens",
    "completion_tokens",
    "total_tokens",
)
_SELECTED_SAFE_FINISH_REASONS = frozenset(
    {
        "length",
        "max_tokens",
        "max_output_tokens",
        "max_completion_tokens",
        "refusal",
        "end_turn",
        "stop_sequence",
        "tool_use",
    }
)


def _selected_no_visible_text_failure_metadata(error):
    """Keep only auditable no-visible-text facts through a worker failure.

    The headless PC bridge receives the worker's user-facing failure string,
    not the original exception.  Retain the small, provider-issued facts it
    needs for the terminal task event without attaching generated text, hidden
    reasoning, prompts, or a provider error body to the runner.
    """

    pending = [error]
    seen = set()
    while pending:
        candidate = pending.pop(0)
        if candidate is None or id(candidate) in seen:
            continue
        seen.add(id(candidate))
        if isinstance(candidate, AINoVisibleTextError):
            raw_usage = getattr(candidate, "usage", None)
            usage = raw_usage if isinstance(raw_usage, dict) else {}
            usage_summary = {}
            for key in _SELECTED_TERMINAL_USAGE_KEYS:
                value = usage.get(key)
                if isinstance(value, bool):
                    continue
                try:
                    numeric = int(value)
                except (TypeError, ValueError):
                    continue
                if isinstance(value, float) and value != numeric:
                    continue
                if numeric >= 0:
                    usage_summary[key] = numeric
            finish_reason = str(getattr(candidate, "finish_reason", "") or "").strip().lower()
            if finish_reason not in _SELECTED_SAFE_FINISH_REASONS:
                finish_reason = ""
            try:
                max_tokens = int(getattr(candidate, "max_tokens", 0) or 0)
            except (TypeError, ValueError):
                max_tokens = 0
            has_usage = any(value > 0 for value in usage_summary.values())
            return {
                "attempt_started": True,
                "attempt_charged": True if has_usage else None,
                "charge_evidence": "provider_usage" if has_usage else "unknown_after_provider_response",
                "usage": usage_summary,
                "finish_reason": finish_reason,
                "max_tokens": max(0, max_tokens),
            }
        for nested in (
            getattr(candidate, "__cause__", None),
            getattr(candidate, "__context__", None),
        ):
            if nested is not None and id(nested) not in seen:
                pending.append(nested)
    return None


def resolve_selected_semantic_repair_budget(length_repair_attempted):
    """Keep semantic repair budget independent of advisory word counts."""

    return 2


def resolve_selected_total_repair_rounds(length_repair_attempted, semantic_attempt_count):
    """Report semantic repair rounds; length observations never consume it."""

    try:
        semantic_count = max(0, int(semantic_attempt_count or 0))
    except (TypeError, ValueError):
        semantic_count = 0
    return min(2, semantic_count)


def resolve_selected_dialogue_safe_delivery(
    source_text,
    candidate_text,
    body_text,
    *,
    original_opening="",
):
    """Return only a final candidate with the complete locked-dialogue ledger.

    Optional opening and ending text is disposable when it would make the
    delivered dialogue sequence differ from the user source.  The body is a
    safe rollback only after the original dialogue cold-open is reattached.
    """

    candidate = str(candidate_text or "")
    if candidate.strip() and protected_dialogue_lines_preserved(source_text, candidate):
        return candidate, False

    body = str(body_text or "")
    fallback = (
        compose_opening_body(original_opening, "", body)
        if str(original_opening or "").strip()
        else body
    )
    if fallback.strip() and protected_dialogue_lines_preserved(source_text, fallback):
        return fallback, True
    return "", True


def build_selected_one_pass_source_lock_research(movie_name, source_text):
    """Build the selected route's local evidence pack without an extra model call."""

    return apply_story_evidence_policy(
        {
            "available": False,
            "title": str(movie_name or "").strip(),
            "provider": "selected_one_pass_source_locked",
            "scope": "selected",
            "cache_hit": False,
            "source_count": 0,
            "reason": "精选一稿模式仅使用用户原稿事实，不启动额外剧情研究模型调用。",
        },
        source_text,
        source_label="用户原稿",
    )


class SelectedLogicWorkerMixin:
    def _selected_pipeline_worker(self, task_id, source_text, selected_model, context):
        # Selected follows the same one-pass product route as hot rewrite.
        # The writer produces one draft, while the bridge only counts it.
        return self._selected_pipeline_worker_impl(task_id, source_text, selected_model, context)

    def _selected_pipeline_worker_impl(self, task_id, source_text, selected_model, context):
        task_started_at = time.monotonic()
        stage_timings = {}
        context = context if isinstance(context, dict) else {}
        # A runner can be reused by the desktop UI.  Never let the prior
        # request's terminal billing facts leak into a later failure.
        setattr(self, "selected_terminal_no_visible_text_metadata", None)
        one_pass_delivery = True
        context["selected_one_pass_delivery"] = one_pass_delivery
        best_available_text = ""
        best_body_text = ""
        best_available_stage = "未生成正文"
        payload = {}
        try:
            api = AggregateAIAPI(AI_SETTINGS_PATH)
            request_settings = api.settings.setdefault("request", {})
            request_settings["timeout"] = max(int(request_settings.get("timeout", 60) or 60), 420)
            try:
                ensure_video_copywriting_source_identity(
                    context,
                    evidence_text=source_text,
                    movie_name=context.get("movie_name") or "",
                )
            except Exception as identity_error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"自动作品定位卡生成失败，精选作品已按原稿继续：{identity_error}", level="WARN")
            try:
                context["rating_context"] = self.get_movie_rating_context(context.get("movie_name", ""), source_text)
            except Exception as rating_error:
                context["rating_context"] = {"available": False, "selected": None, "candidates": []}
                self.append_backend_log(f"平台评分实时检索失败，精选作品将禁止编造具体评分：{redact_ai_secret(str(rating_error))[:120]}", level="WARN")

            context["selected_full_source_chars"] = self.count_wash_text_chars(source_text)
            if hasattr(self, "build_wash_global_guard_context"):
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
                # A one-sitting movie script may use both the movie opening
                # and movie ending.  Only cross-type TV components conflict.
                tv_opening = False
                tv_ending = False
            elif explicit_tv_opening:
                # Explicit TV opening may coexist with the TV ending, but not
                # with either movie component.
                movie_opening = False
                supplement_ending = False
            else:
                # Backward compatibility: the old supplement_opening field
                # means TV opening.  Old opening + movie ending payloads keep
                # the movie ending and suppress the ambiguous legacy opening.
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
            if supplement_opening and str(context.get("opening_style") or "").strip() == "对白开头":
                original_opening, body_source = self.split_selected_original_opening(source_text)
            else:
                original_opening, body_source = "", source_text
            if tv_ending or supplement_ending:
                from shuying_app.features.script_workspace.ending_ownership import strip_replaceable_outro

                # Remove the competitor/source outro before any research or
                # writing call.  Cleaning only after generation makes the
                # model spend part of the requested body budget rewriting the
                # old conclusion, then drops the body below the user's target.
                source_before_outro = body_source
                stripped_body_source = strip_replaceable_outro(source_before_outro)
                if protected_dialogue_lines_preserved(
                    source_before_outro,
                    stripped_body_source,
                ):
                    body_source = stripped_body_source
                else:
                    body_source = source_before_outro
                    if hasattr(self, "append_backend_log"):
                        self.append_backend_log(
                            "精选原稿旧结尾中包含锁定对白；为保证逐条、逐字、逐序保留，已跳过旧结尾预剥离。",
                            level="WARN",
                        )
                removed_chars = max(
                    0,
                    self.count_wash_text_chars(source_before_outro)
                    - self.count_wash_text_chars(body_source),
                )
                context["selected_source_outro_removed_chars"] = removed_chars
                if removed_chars and hasattr(self, "append_backend_log"):
                    self.append_backend_log(
                        f"精选生成前已剥离原稿旧结尾：{removed_chars} 字；正文将从最后剧情事实继续。"
                    )
            context["selected_original_opening"] = original_opening
            if not str(body_source or "").strip() and str(source_text or "").strip():
                # Optional opening/outro extraction must never erase the only
                # user-owned fact boundary.  Revert to the imported draft so a
                # missing web result still has a safe source-locked route.
                original_opening = ""
                body_source = source_text
                context["selected_original_opening"] = ""
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(
                        "精选预处理没有留下正文，已恢复完整原稿并继续生成。",
                        level="WARN",
                    )
            context["selected_original_opening_seconds"] = self.estimate_selected_original_opening_seconds(original_opening)
            context["selected_body_source_chars"] = self.count_wash_text_chars(body_source)
            context["selected_source_boundary_sufficient"] = selected_source_boundary_sufficient(body_source)
            if self.is_selected_task_cancelled(task_id):
                return
            if original_opening:
                self.after(
                    0,
                    lambda task_id=task_id, text=self.format_selected_live_output(original_opening=original_opening): None
                    if self.is_selected_task_cancelled(task_id)
                    else self.publish_selected_partial_output(task_id, text, "精选成稿：保留原声对白开头"),
                )

            self.after(
                0,
                lambda task_id=task_id: None
                if self.is_selected_task_cancelled(task_id)
                else self.set_wash_status(
                    "正在按原稿事实边界准备精选正文。",
                    "#ffd863",
                ),
            )
            research_started_at = time.monotonic()
            research_pack = build_selected_one_pass_source_lock_research(
                context.get("movie_name") or "",
                body_source,
            )
            stage_timings["researchSeconds"] = round(time.monotonic() - research_started_at, 3)
            detected_title = str(research_pack.get("title") or "").strip()
            if detected_title:
                context["movie_name"] = detected_title
            context["selected_story_research"] = research_pack
            context["selected_research_available"] = bool(research_pack.get("available"))
            context["selected_research_text"] = (
                str(
                    research_pack.get("research_text")
                    or (research_pack.get("evidence_text") if context["selected_research_available"] else "")
                    or ""
                ).strip()
            )
            evidence_mode = str(
                research_pack.get("evidence_mode")
                or research_pack.get("evidenceMode")
                or resolve_selected_evidence_mode(
                    research_available=context["selected_research_available"],
                    source_text=body_source,
                )
            )
            context["selected_evidence_mode"] = evidence_mode
            research_failures = _selected_research_failure_details(research_pack)
            context["selected_research_failures"] = list(research_failures)
            if evidence_mode == SELECTED_EVIDENCE_MODE_SOURCE_LOCKED:
                source_lock_text = str(
                    research_pack.get("generation_evidence_text")
                    or research_pack.get("generationEvidenceText")
                    or build_selected_source_locked_evidence(body_source)
                )
                context["selected_source_locked_evidence"] = source_lock_text
                context["selected_generation_reference_text"] = source_lock_text
                self.after(
                    0,
                    lambda task_id=task_id: None
                    if self.is_selected_task_cancelled(task_id)
                    else self.set_wash_status(
                        "外部剧情资料暂未取得，已切换为原稿事实锁定模式。",
                        "#ffd863",
                    ),
                )
                if hasattr(self, "append_backend_log"):
                    detail = "；".join(research_failures[:4])
                    self.append_backend_log(
                        "精选剧情研究未命中，原稿事实边界充分，已继续生成；"
                        "只允许使用当前原稿中的人物、事件、数字和对白。"
                        + (f" 研究详情：{redact_ai_secret(detail)[:500]}" if detail else ""),
                        level="WARN",
                    )
            elif evidence_mode == SELECTED_EVIDENCE_MODE_RECOVERY:
                raise RuntimeError(
                    "请先导入或粘贴要生成精选作品的原始文案。"
                )
            else:
                context["selected_generation_reference_text"] = context.get("selected_research_text")

            generation_context = dict(context)
            generation_context.update(
                {
                    "supplement_opening": False,
                    "movie_opening": False,
                    "tv_opening": False,
                    "opening_type": "",
                    "supplement_ending": False,
                    "tv_ending": False,
                    "selected_requested_supplement_opening": supplement_opening,
                    "selected_requested_movie_opening": movie_opening,
                    "selected_requested_tv_opening": tv_opening,
                    "selected_requested_opening_type": opening_type,
                    "selected_requested_supplement_ending": supplement_ending,
                    "selected_requested_tv_ending": tv_ending,
                    "segment_research_enabled": segment_research_enabled,
                    "segmentResearchEnabled": segment_research_enabled,
                }
            )

            self.after(
                0,
                lambda task_id=task_id: None
                if self.is_selected_task_cancelled(task_id)
                else self.set_wash_status("正在先生成精选剧情正文，结果会实时显示。", "#ffd863"),
            )
            generation_started_at = time.monotonic()
            final_text = self.run_selected_full_generation(api, task_id, body_source, selected_model, generation_context, original_opening)
            stage_timings["generationSeconds"] = round(time.monotonic() - generation_started_at, 3)
            for dialogue_key in (
                "dialogue_placeholder_count",
                "dialogue_placeholder_chars",
                "dialogue_placeholder_accepted",
                "dialogue_placeholder_reason",
                "increment_boundary_open_count",
                "increment_boundary_close_count",
                "increment_boundary_balanced",
            ):
                if dialogue_key in generation_context:
                    context[dialogue_key] = generation_context.get(dialogue_key)
            # The full-generation call receives a derivative context so its
            # task-local options cannot mutate later optional stages.  Copy
            # back only the already-sanitized provider token totals needed by
            # the bridge's terminal billing evidence; never retain response
            # text blocks or hidden-thinking data in task context.
            full_usage = generation_context.get("selected_full_usage")
            if isinstance(full_usage, dict):
                context["selected_full_usage"] = dict(full_usage)
            if self.is_selected_task_cancelled(task_id):
                return

            final_text = str(final_text or "").strip()
            if not final_text:
                raise RuntimeError("AI 接口有响应，但没有返回文案内容。")
            if not protected_dialogue_lines_preserved(body_source, final_text):
                raise RuntimeError(
                    "精选正文的锁定对白总数、顺序或文字与原稿不一致。"
                )

            # The supplier owns the single generated body.  Length is a
            # read-only metric; it must never trigger local compression,
            # another model call, a blocked export, or a failed task.
            selected_length_repair_attempted = False
            selected_length_repair_applied = False
            selected_length_repair_action = ""
            selected_length_repair_before_chars = int(self.count_wash_text_chars(final_text) or 0)
            selected_length_repair_after_chars = selected_length_repair_before_chars
            generation_context["selected_length_closeout_strategy"] = "single_generation_length_observation"
            stage_timings["lengthCloseoutSeconds"] = 0.0
            generation_context["selected_length_repair_attempted"] = selected_length_repair_attempted
            generation_context["selected_length_repair_applied"] = selected_length_repair_applied
            generation_context["selected_length_repair_action"] = selected_length_repair_action
            generation_context["selected_length_repair_before_chars"] = selected_length_repair_before_chars
            generation_context["selected_length_repair_after_chars"] = selected_length_repair_after_chars
            for closeout_key in (
                "selected_length_repair_attempted",
                "selected_length_repair_applied",
                "selected_length_repair_action",
                "selected_length_repair_before_chars",
                "selected_length_repair_after_chars",
                "selected_length_closeout_strategy",
                "selected_length_patch_meta",
                "selected_length_dialogue_ledger_reason",
                "selected_length_dialogue_gap_alignment",
                "selected_length_oral_fragment_audit",
            ):
                if closeout_key in generation_context:
                    context[closeout_key] = generation_context.get(closeout_key)
            selected_content_generation_call_count = (
                1
                + int(bool(generation_context.get("selected_dialogue_format_recovery_attempted")))
            )
            best_available_text = final_text
            best_body_text = final_text
            best_available_stage = (
                "精选正文长度收口稿" if selected_length_repair_applied else "精选正文首稿"
            )

            # Selected keeps all post-generation checks read-only.  Length
            # drift is recorded, not repaired through another paid writer call.
            stage_timings["semanticAuditSeconds"] = 0.0

            stage_timings["semanticRepairSeconds"] = 0.0
            stage_timings["semanticReauditSeconds"] = 0.0
            if not final_text:
                raise RuntimeError("精选正文没有留下可用口播内容。")
            if not protected_dialogue_lines_preserved(body_source, final_text):
                raise RuntimeError(
                    "精选正文的锁定对白总数、顺序或文字与原稿不一致。"
                )
            best_available_text = final_text
            best_body_text = final_text
            best_available_stage = (
                "精选正文长度收口稿" if selected_length_repair_applied else "精选正文首稿"
            )
            oral_rhythm_break_count = 0
            self.after(
                0,
                lambda task_id=task_id, text=final_text: None
                if self.is_selected_task_cancelled(task_id)
                else self.publish_selected_partial_output(task_id, text, "精选成稿：剧情正文生成完成"),
            )

            def merge_selected_delivery_quality_warnings(
                target_payload,
                length_issue="",
                oral_break_count=0,
            ):
                warning_messages = []
                oral_fragment_report = context.get("selected_length_oral_fragment_audit")
                oral_fragment_failed = (
                    isinstance(oral_fragment_report, dict)
                    and oral_fragment_report
                    and not oral_fragment_report.get("passed", True)
                )
                if int(oral_break_count or 0) > 0 or oral_fragment_failed:
                    warning_messages.append(
                        "精选正文出现单字、单词或连续碎短行，建议导出前人工复核"
                    )
                if not warning_messages:
                    return target_payload
                target_payload["quality_delivery_warning"] = True
                target_payload["quality_issue_messages"] = list(
                    dict.fromkeys(
                        [
                            *list(target_payload.get("quality_issue_messages") or []),
                            *warning_messages,
                        ]
                    )
                )
                return target_payload

            def build_selected_quality_payload():
                word_count = int(self.count_wash_text_chars(final_text) or 0)
                _source_chars, target_low, target_high = self.get_selected_length_target_range(context, source_text)
                if target_low and word_count < target_low:
                    length_issue = f"当前约 {word_count} 字，低于目标下限 {target_low} 字"
                elif target_high and word_count > target_high:
                    length_issue = f"当前约 {word_count} 字，超过目标上限 {target_high} 字"
                else:
                    length_issue = ""
                quality_payload = {
                    "text": final_text,
                    "source_text": source_text,
                    "source_chars": int(self.count_wash_text_chars(source_text) or 0),
                    "word_count": word_count,
                    "effective_word_count": word_count,
                    "word_tolerance": 0,
                    "content_check_policy": "word_count_only",
                    "ai_metrics": {},
                    "selected_story_research": dict(context.get("selected_story_research") or {}),
                    "selected_research_available": bool(context.get("selected_research_available")),
                    "selected_source_boundary_sufficient": bool(context.get("selected_source_boundary_sufficient")),
                    "selected_evidence_mode": str(context.get("selected_evidence_mode") or ""),
                    "selected_research_failures": list(context.get("selected_research_failures") or []),
                    "segment_research_enabled": segment_research_enabled,
                    "oral_rhythm_break_count": oral_rhythm_break_count,
                    "ending_type": "movie" if supplement_ending else ("tv" if tv_ending else ""),
                    "ending_pending": bool(supplement_ending or tv_ending),
                    # Keep the deterministic count/range fields for display;
                    # the range is advisory and never a delivery blocker.
                    "word_count_in_range": not bool(length_issue),
                    "wordCountInRange": not bool(length_issue),
                    "word_count_issue": length_issue,
                    "wordCountIssue": length_issue,
                    "length_warning": bool(length_issue),
                    "lengthWarning": bool(length_issue),
                    "length_issue": length_issue,
                    "lengthIssue": length_issue,
                    "dialogue_placeholder_count": int(context.get("dialogue_placeholder_count") or 0),
                    "dialogue_placeholder_chars": int(context.get("dialogue_placeholder_chars") or 0),
                    "dialogue_placeholder_accepted": bool(context.get("dialogue_placeholder_accepted")),
                    "dialogue_placeholder_reason": str(context.get("dialogue_placeholder_reason") or ""),
                    "increment_boundary_open_count": int(
                        context.get("increment_boundary_open_count") or 0
                    ),
                    "increment_boundary_close_count": int(
                        context.get("increment_boundary_close_count") or 0
                    ),
                    "increment_boundary_balanced": bool(
                        context.get("increment_boundary_balanced", True)
                    ),
                    "selected_length_repair_attempted": selected_length_repair_attempted,
                    "selected_length_repair_applied": selected_length_repair_applied,
                    "selected_length_repair_action": selected_length_repair_action,
                    "selected_length_repair_before_chars": selected_length_repair_before_chars,
                    "selected_length_repair_after_chars": selected_length_repair_after_chars,
                    "selected_length_closeout_strategy": str(
                        context.get("selected_length_closeout_strategy") or ""
                    ),
                    "selected_content_generation_call_count": selected_content_generation_call_count,
                    "supplement_opening": supplement_opening,
                    "movie_opening": movie_opening,
                    "tv_opening": tv_opening,
                    "opening_type": opening_type,
                    "supplement_ending": supplement_ending,
                }
                merge_selected_delivery_quality_warnings(
                    quality_payload,
                    length_issue=length_issue,
                    oral_break_count=oral_rhythm_break_count,
                )
                return quality_payload

            payload = build_selected_quality_payload()
            if self.is_selected_task_cancelled(task_id):
                return
            payload.update(build_selected_quality_payload())

            body_text = final_text.strip()
            # Remove the replaceable TV outro before either supplement sees the
            # body.  The user-visible writing order remains body -> opening ->
            # ending; the opening reads the completed body only.
            if tv_ending and not segment_research_enabled:
                body_text = prepare_tv_body_for_dedicated_ending(body_text)
            dialogue_block_repaired = False
            dialogue_block_issue = ""
            delivery_text = compose_opening_body(original_opening, "", body_text) if original_opening else body_text
            opening_text = ""
            movie_ending_text = ""
            tv_ending_text = ""

            opening_context = {
                **context,
                "movie_name": context.get("movie_name") or self.get_movie_name(),
                "presenter_name": context.get("presenter_name") or self.get_presenter_name(),
                "presenter_profile": context.get("presenter_profile") or self.get_presenter_profile(),
                "opening_style": context.get("opening_style") or "",
                "body_text": body_text,
                "opening_type": opening_type,
                "movie_opening": movie_opening,
                "tv_opening": tv_opening,
                "opening_learning_trace": build_recent_anonymous_opening_trace_instruction(
                    "selected_movie" if opening_type == "movie" else "selected",
                    limit=4,
                ),
            }
            opening_evidence_text = "\n\n".join(
                item
                for item in (
                     str(body_source or "").strip(),
                    str(context.get("selected_generation_reference_text") or "").strip(),
                )
                if item
            )
            ending_context = {
                **context,
                "movie_name": context.get("movie_name") or self.get_movie_name(),
                "presenter_name": context.get("presenter_name") or self.get_presenter_name(),
                "presenter_profile": context.get("presenter_profile") or self.get_presenter_profile(),
                "rating_context": context.get("rating_context"),
            }

            def new_selected_stage_api():
                stage_api = AggregateAIAPI(AI_SETTINGS_PATH)
                stage_request = stage_api.settings.setdefault("request", {})
                stage_request["timeout"] = max(int(stage_request.get("timeout", 60) or 60), 180)
                return stage_api

            def run_optional_stage(name, callback):
                started_at = time.monotonic()
                value = callback()
                return name, value, round(time.monotonic() - started_at, 3)

            def generate_selected_opening():
                try:
                    return generate_contract_opening(
                        new_selected_stage_api(),
                        AIManager,
                        selected_model,
                        opening_evidence_text or source_text,
                        "selected",
                        context=opening_context,
                        original_opening=original_opening,
                    )
                finally:
                    resolved_opening_style = str(
                        opening_context.get("resolved_opening_style") or ""
                    ).strip()
                    if resolved_opening_style:
                        payload["selectedOpeningStyle"] = resolved_opening_style
                        payload["selected_opening_style"] = resolved_opening_style

            optional_jobs = []
            if supplement_opening:
                optional_jobs.append(("opening", generate_selected_opening))
            if tv_ending and not segment_research_enabled:
                optional_jobs.append(
                    (
                        "ending",
                        lambda: generate_tv_ending(
                            new_selected_stage_api(),
                            AIManager,
                            selected_model,
                            body_text,
                            "selected",
                            context=ending_context,
                        ),
                    )
                )
            elif supplement_ending and not segment_research_enabled:
                optional_jobs.append(
                    (
                        "ending",
                        lambda: generate_movie_ending(
                            new_selected_stage_api(),
                            AIManager,
                            selected_model,
                            body_text,
                            "selected",
                            context=ending_context,
                        ),
                    )
                )

            optional_results = {}

            def record_optional_component_warning(component_name, label, error):
                reason = redact_ai_secret(str(error or "没有返回可用内容"))[:220]
                warning = f"精选{label}生成未完成：{reason}；已保留当前正文并允许导出。"
                payload["quality_delivery_warning"] = True
                if component_name in {"opening", "ending"}:
                    payload["bodyRetained"] = True
                    payload["body_retained"] = True
                    payload["exportable"] = True
                payload["optional_component_warnings"] = list(
                    dict.fromkeys(
                        [
                            *list(payload.get("optional_component_warnings") or []),
                            warning,
                        ]
                    )
                )
                payload["quality_issue_messages"] = list(
                    dict.fromkeys(
                        [
                            *list(payload.get("quality_issue_messages") or []),
                            warning,
                        ]
                    )
                )
                self.append_backend_log(warning, level="WARN")

            if optional_jobs:
                opening_label = "电影补开头" if opening_type == "movie" else "电视剧补开头"
                for name, callback in optional_jobs:
                    optional_status = (
                        f"正在生成精选{opening_label}。"
                        if name == "opening"
                        else "正在生成精选专用结尾。"
                    )
                    self.after(
                        0,
                        lambda status=optional_status, task_id=task_id: None
                        if self.is_selected_task_cancelled(task_id)
                        else self.set_wash_status(status, "#ffd863"),
                    )
                    try:
                        name, value, elapsed = run_optional_stage(name, callback)
                    except GeneratedEndingRejectedError as error:
                        rejected_text = str(error.generated_text or "").strip()
                        persist_component = getattr(self, "persist_selected_script_component", None)
                        if rejected_text and callable(persist_component):
                            if error.ending_type == "tv":
                                persist_component(tv_ending_text=rejected_text)
                            else:
                                persist_component(movie_ending_text=rejected_text)
                        ending_label = "电视剧" if error.ending_type == "tv" else "电影"
                        if not rejected_text:
                            record_optional_component_warning(
                                name,
                                f"{ending_label}专用结尾",
                                error.validation_error or error,
                            )
                            name, value, elapsed = name, "", 0.0
                        else:
                            ending_warning = f"{ending_label}专用结尾质量提醒：{error.validation_error}"
                            payload["quality_delivery_warning"] = True
                            payload["bodyRetained"] = True
                            payload["body_retained"] = True
                            payload["exportable"] = True
                            payload["ending_repair_reason"] = ending_warning
                            payload["quality_issue_messages"] = list(
                                dict.fromkeys(
                                    [
                                        *list(payload.get("quality_issue_messages") or []),
                                        ending_warning,
                                    ]
                                )
                            )
                            payload["optional_component_warnings"] = list(
                                dict.fromkeys(
                                    [
                                        *list(payload.get("optional_component_warnings") or []),
                                        ending_warning,
                                    ]
                                )
                            )
                            self.append_backend_log(
                                f"{ending_warning}；已保留原生成结尾，任务继续完成并允许导出。",
                                level="WARN",
                            )
                            name, value, elapsed = name, rejected_text, 0.0
                    except Exception as optional_error:
                        component_label = opening_label if name == "opening" else (
                            "电视剧专用结尾" if tv_ending else "电影专用结尾"
                        )
                        record_optional_component_warning(name, component_label, optional_error)
                        retained_candidate = (
                            str(getattr(optional_error, "generated_text", "") or "").strip()
                            if name == "opening"
                            else ""
                        )
                        name, value, elapsed = name, retained_candidate, 0.0
                    stage_timings[f"{name}Seconds"] = elapsed
                    component_text = str(value or "").strip()
                    if not component_text:
                        component_label = opening_label if name == "opening" else (
                            "电视剧专用结尾" if tv_ending else "电影专用结尾"
                        )
                        if not any(
                            f"精选{component_label}生成未完成" in str(item)
                            for item in payload.get("optional_component_warnings") or []
                        ):
                            record_optional_component_warning(
                                name,
                                component_label,
                                "模型没有返回可用内容",
                            )
                        optional_results[name] = ""
                        continue
                    component_text, component_breaks = normalize_copywriting_oral_line_breaks(component_text)
                    oral_rhythm_break_count += component_breaks
                    optional_results[name] = component_text
                    persist_component = getattr(self, "persist_selected_script_component", None)
                    if callable(persist_component):
                        if name == "opening":
                            persist_component(
                                opening_text=component_text,
                                opening_type=opening_type,
                            )
                        elif tv_ending and not segment_research_enabled:
                            persist_component(tv_ending_text=component_text)
                        elif supplement_ending and not segment_research_enabled:
                            persist_component(movie_ending_text=component_text)
                    if self.is_selected_task_cancelled(task_id):
                        return
            stage_timings.setdefault("openingSeconds", 0.0)
            stage_timings.setdefault("endingSeconds", 0.0)
            if self.is_selected_task_cancelled(task_id):
                return

            if supplement_opening:
                opening_label = "电影补开头" if opening_type == "movie" else "电视剧补开头"
                opening_text = str(optional_results.get("opening") or "").strip()
                if opening_text:
                    delivery_text = compose_opening_body(original_opening, opening_text, body_text)
                    self.append_backend_log(
                        f"精选{opening_label}已单独生成：{count_opening_chars(opening_text)} 字，正文改写字数不包含这部分。"
                    )

            if tv_ending and not segment_research_enabled:
                tv_ending_text = str(optional_results.get("ending") or "").strip()
                if tv_ending_text:
                    delivery_text = compose_tv_ending(delivery_text, tv_ending_text)
                ending_contract = get_ending_contract("selected", "tv")
                payload["ending_type"] = "tv"
                payload["ending_char_count"] = count_ending_chars(tv_ending_text)
                payload["ending_pending"] = False
                payload["ending_word_target"] = ending_contract.target_chars
                payload["ending_word_min"] = ending_contract.min_chars
                payload["ending_word_max"] = ending_contract.max_chars
                if tv_ending_text:
                    self.append_backend_log(
                        f"精选电视剧专用结尾已单独生成：{payload['ending_char_count']} 字，正文改写字数不包含这部分。"
                    )
            elif supplement_ending and not segment_research_enabled:
                movie_ending_text = str(optional_results.get("ending") or "").strip()
                if movie_ending_text:
                    delivery_text = compose_movie_ending(delivery_text, movie_ending_text)
                ending_contract = get_ending_contract("selected", "movie")
                payload["ending_type"] = "movie"
                payload["ending_char_count"] = count_ending_chars(movie_ending_text)
                payload["ending_pending"] = False
                payload["ending_word_target"] = ending_contract.target_chars
                payload["ending_word_min"] = ending_contract.min_chars
                payload["ending_word_max"] = ending_contract.max_chars
                if movie_ending_text:
                    self.append_backend_log(
                        f"精选电影专用结尾已单独生成：{payload['ending_char_count']} 字，正文改写字数不包含这部分。"
                    )
            else:
                payload["ending_pending"] = False

            if not delivery_text:
                raise RuntimeError("精选完整交付没有留下可用口播内容。")
            delivery_text, dialogue_delivery_rolled_back = resolve_selected_dialogue_safe_delivery(
                source_text,
                delivery_text,
                body_text,
                original_opening=original_opening,
            )
            if not delivery_text:
                raise RuntimeError(
                    "精选完整交付的锁定对白总数、顺序或文字与原稿不一致，"
                    "且没有可安全回退的正文。"
                )
            if dialogue_delivery_rolled_back:
                dialogue_rollback_warning = (
                    "精选可选组件会改变锁定对白序列；已回退到严格对齐的正文交付稿。"
                )
                payload["quality_delivery_warning"] = True
                payload["bodyRetained"] = True
                payload["body_retained"] = True
                payload["quality_issue_messages"] = list(
                    dict.fromkeys(
                        [
                            *list(payload.get("quality_issue_messages") or []),
                            dialogue_rollback_warning,
                        ]
                    )
                )
                self.append_backend_log(dialogue_rollback_warning, level="WARN")
            best_available_text = str(delivery_text or body_text or final_text).strip()
            best_body_text = str(body_text or final_text).strip()
            best_available_stage = "已拼接可用组件的精选交付稿"

            stage_timings["fullDeliverySemanticAuditSeconds"] = 0.0

            payload["body_text"] = body_text
            payload["opening_text"] = opening_text
            payload["opening_type"] = opening_type
            payload["movie_opening"] = movie_opening
            payload["tv_opening"] = tv_opening
            payload["movie_ending_text"] = movie_ending_text
            payload["tv_ending_text"] = tv_ending_text
            payload["tv_ending"] = tv_ending
            payload["segment_research_enabled"] = segment_research_enabled
            payload["segmentResearchEnabled"] = segment_research_enabled
            payload["oral_rhythm_break_count"] = oral_rhythm_break_count
            payload["selected_source_boundary_sufficient"] = bool(
                context.get("selected_source_boundary_sufficient")
            )
            payload["selected_evidence_mode"] = str(context.get("selected_evidence_mode") or "")
            payload["selected_research_failures"] = list(context.get("selected_research_failures") or [])
            payload["body_word_count"] = int(self.count_wash_text_chars(body_text) or 0)
            payload["opening_word_count"] = int(count_opening_chars(opening_text) if opening_text else 0)
            payload["ending_word_count"] = int(count_ending_chars(movie_ending_text or tv_ending_text) if (movie_ending_text or tv_ending_text) else 0)
            payload["text"] = delivery_text
            payload["word_count"] = int(self.count_wash_text_chars(delivery_text) or 0)
            payload["effective_word_count"] = payload["body_word_count"]
            # A model's length drift is a read-only statistic.  It must never
            # turn a non-empty supplier draft into a software-side export gate.
            payload["exportable"] = bool(delivery_text)
            payload["dialogue_block_repair_applied"] = bool(dialogue_block_repaired)
            payload["dialogue_block_issue"] = dialogue_block_issue
            merge_selected_delivery_quality_warnings(
                payload,
                length_issue=payload.get("length_issue") or "",
                oral_break_count=oral_rhythm_break_count,
            )
            stage_timings["finalAuditSeconds"] = 0.0
            stage_timings["totalSeconds"] = round(time.monotonic() - task_started_at, 3)
            payload["timings"] = dict(stage_timings)
            self.after(
                0,
                lambda task_id=task_id, text=delivery_text: None
                if self.is_selected_task_cancelled(task_id)
                else self.publish_selected_partial_output(task_id, text, "精选成稿：首稿已完成，正在统计字数"),
            )
        except Exception as error:
            terminal_no_visible_metadata = _selected_no_visible_text_failure_metadata(error)
            if terminal_no_visible_metadata is not None:
                # ``finish_selected_pipeline(False, ...)`` intentionally keeps
                # the GUI-facing payload as a short string.  The headless
                # bridge reads this separate, numeric-only handoff to emit the
                # correct selected_failed billing contract.
                setattr(
                    self,
                    "selected_terminal_no_visible_text_metadata",
                    terminal_no_visible_metadata,
                )
            if not self.is_selected_task_cancelled(task_id):
                safe_reason = redact_ai_secret(str(error))[:260]
                failure_message = (
                    f"精选整篇单次生成未完成：{safe_reason}；"
                    "本次没有返回旧稿、半成稿或其他任务结果。"
                )
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(failure_message, level="ERROR")
                self.after(
                    0,
                    lambda message=failure_message, task_id=task_id: self.finish_selected_pipeline(
                        False,
                        message,
                        task_id=task_id,
                    ),
                )
            return

        self.after(0, lambda data=payload, task_id=task_id: self.finish_selected_pipeline(True, data, task_id=task_id))

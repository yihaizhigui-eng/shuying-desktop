# -*- coding: utf-8 -*-
"""Jiying-style full-context video copywriting generation."""

from __future__ import annotations

import time
import hashlib
import json
import os
import re
from pathlib import Path

from shuying_app.features.ai_metrics import (
    merge_script_metrics,
    split_script_metrics_block,
    strip_incomplete_script_metrics_block,
)
from shuying_app.features.copywriting_sampling import (
    new_copywriting_request_sampling,
    resolve_copywriting_temperature,
)
from shuying_app.features.video_copywriting.generation_targets import (
    split_video_copywriting_dialogue_role_line,
    video_copywriting_requires_dialogue_output_format,
)
from shuying_app.features.video_copywriting.long_form_delivery import (
    VideoCopywritingLongFormDeliveryMixin,
    adapt_video_copywriting_default_target_info_to_evidence,
)
from shuying_app.features.video_copywriting.source_identity import (
    build_video_copywriting_source_identity,
    is_video_copywriting_placeholder_title,
)
from shuying_app.features.video_copywriting.structured_generation import (
    build_video_copywriting_generation_ratio_contract,
    extract_partial_script_from_generation_json,
    normalize_video_copywriting_script_text,
    parse_video_copywriting_generation_payload,
    video_copywriting_script_only_response_format,
    video_copywriting_generation_response_format,
)
from shuying_app.features.video_copywriting.fact_source_mapping import (
    validate_video_copywriting_fact_sources,
)
from shuying_app.services.ai_gateway_task_profiles import (
    get_ai_task_profile,
    get_ai_task_request_timeout,
)
from shuying_app.services.ai_errors import (
    AITransientError,
)
from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
    SHUYING_LENGTH_STOP_SENTINEL,
)
from shuying_app.services.story_evidence_policy import (
    apply_story_research_enrichment,
    collect_story_research_enrichment,
)

_deps = {}


_VIDEO_RECOGNITION_SEMANTIC_METRIC_KEYS = (
    "increment_ratio",
    "dialogue_retention_score",
    "knowledge_gain_score",
    "surprise_score",
    "expression_score",
    "emotional_resonance_score",
    "conflict_strength",
    "rhythm_density",
    "increment_type_coverage",
    "increment_type_coverage_passed",
    "integration_naturalness_score",
    "dedupe_risk",
    "dialogue_ratio",
    "source_dialogue_ratio",
    "similarity_percent",
)
_VIDEO_RECOGNITION_DIALOGUE_SEMANTIC_METRIC_KEYS = frozenset(
    {
        "dialogue_retention_score",
        "dialogue_ratio",
        "source_dialogue_ratio",
    }
)
_VIDEO_RECOGNITION_INCREMENT_CONDITIONAL_METRIC_KEYS = frozenset(
    {"increment_type_coverage_passed"}
)


def configure_video_copywriting_chat_long_generation_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def should_request_video_recognition_source_identity_model_confirmation(
    generation_task_kind="",
    *,
    recognition_evidence_chat=False,
):
    """Keep the optional identity model call out of first-draft script delivery.

    The script prompt already carries the deterministic local/evidence identity
    card. Its one body request must be the model's first content request.
    Evidence chat retains its existing confirmation behavior.
    """
    return bool(
        str(generation_task_kind or "").strip()
        == "video_recognition_script_generation"
        and recognition_evidence_chat
    )


class VideoCopywritingChatLongGenerationMixin(VideoCopywritingLongFormDeliveryMixin):
    @staticmethod
    def get_required_video_recognition_semantic_metric_keys(
        *,
        dialogue_required=False,
        increment_required=False,
    ):
        return tuple(
            key
            for key in _VIDEO_RECOGNITION_SEMANTIC_METRIC_KEYS
            if (
                (dialogue_required or key not in _VIDEO_RECOGNITION_DIALOGUE_SEMANTIC_METRIC_KEYS)
                and (
                    increment_required
                    or key not in _VIDEO_RECOGNITION_INCREMENT_CONDITIONAL_METRIC_KEYS
                )
            )
        )

    @classmethod
    def validate_video_recognition_semantic_metrics_contract(
        cls,
        audited_metrics,
        *,
        dialogue_required=False,
        increment_required=False,
    ):
        metrics = audited_metrics if isinstance(audited_metrics, dict) else {}
        required_keys = cls.get_required_video_recognition_semantic_metric_keys(
            dialogue_required=dialogue_required,
            increment_required=increment_required,
        )
        missing = tuple(key for key in required_keys if metrics.get(key) is None)
        increment_coverage_failed = bool(
            increment_required
            and metrics.get("increment_type_coverage_passed") is not True
        )
        dedupe_risk_invalid = str(metrics.get("dedupe_risk") or "").strip() not in {
            "低",
            "中",
            "高",
        }
        if missing or increment_coverage_failed or dedupe_risk_invalid:
            raise RuntimeError(
                "video recognition increment audit returned incomplete semantic metrics"
            )
        return required_keys

    def supports_video_copywriting_strict_han_schema(self, model_candidates):
        """Return whether this exact route has passed the strict-pattern probe."""

        candidates = list(model_candidates or [])
        if len(candidates) != 1:
            return False
        try:
            runtime_model, requested_provider_key = self.parse_video_copywriting_model_candidate(
                candidates[0]
            )
            resolved_provider_key, provider = self.ai_api.get_provider(requested_provider_key)
        except Exception:
            return False
        declared = (provider or {}).get("video_copywriting_strict_han_schema")
        if declared is not None:
            return bool(declared)
        return bool(
            str(resolved_provider_key or "").strip() == "shuying_official"
            and str(runtime_model or "").strip().lower() == "gpt-5.5"
        )

    @staticmethod
    def normalize_video_copywriting_chat_target_info(target_info=None):
        info = dict(target_info or {}) if isinstance(target_info, dict) else {}
        contract = build_output_length_contract(
            target_info=info,
            task_kind="video_recognition_script_generation",
            source="video_copywriting",
            hard_stop=False,
            structured_json=False,
        )
        if contract is None:
            return info
        info["target"] = int(contract.target_chars)
        info["min"] = int(contract.min_chars)
        info["max"] = int(contract.max_chars)
        return info

    def should_use_video_copywriting_direct_long_generation(self, model_candidates, chat_context=None, target_count=None):
        return bool(model_candidates)

    def get_video_copywriting_generation_count_profile(self, user_text="", target_info=None):
        profile = {}
        if hasattr(self, "parse_video_copywriting_requirement_profile"):
            try:
                profile = self.parse_video_copywriting_requirement_profile(user_text, target_count=target_info)
            except Exception:
                profile = {}
        if not isinstance(profile, dict):
            profile = {}
        if isinstance(target_info, dict):
            profile["target_info"] = dict(target_info or {})
        return profile

    def count_video_copywriting_script_chars_by_generation_rules(self, text, user_text="", target_info=None):
        target_info = target_info if isinstance(target_info, dict) else {}
        # In this component, a customer's 字数 request measures正文内容 rather
        # than punctuation or optional speaker-label presentation characters.
        # The same counter is used for explicit single values and ranges so the
        # prompt, stream meter, quality review and final acceptance cannot drift.
        if bool(target_info.get("explicit")):
            content_counter = getattr(self, "count_video_copywriting_content_chars", None)
            if callable(content_counter):
                return int(content_counter(text))
            return sum(
                1
                for char in str(text or "")
                if "\u4e00" <= char <= "\u9fff"
            )
        profile = self.get_video_copywriting_generation_count_profile(user_text, target_info)
        parts = []
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            is_dialogue = False
            if hasattr(self, "is_video_copywriting_dialogue_line"):
                try:
                    is_dialogue = bool(self.is_video_copywriting_dialogue_line(line))
                except Exception:
                    is_dialogue = False
            if not is_dialogue:
                dialogue_split = split_video_copywriting_dialogue_role_line(line)
                if dialogue_split:
                    label = str(dialogue_split[0] or "").strip()
                    non_dialogue_label = bool(
                        re.search(
                            r"(增量|逻辑|动机|镜头|伏笔|导演|人物|剧情|影评|观后感|金句|感悟|升华|互动|转折|铺垫|悬念|反转)",
                            label,
                        )
                    )
                    is_dialogue = not non_dialogue_label
            if profile.get("exclude_dialogue_from_count") and is_dialogue:
                continue
            if profile.get("exclude_increment_labels_from_count"):
                line = re.sub(r"\[[^\]\n]{1,30}\]", "", line)
            parts.append(line)
        value = "\n".join(parts)
        if profile.get("exclude_punctuation_from_count"):
            value = re.sub(r"[^\w\u4e00-\u9fff]", "", value)
        return self.count_video_copywriting_script_chars(value)

    def evaluate_video_copywriting_structured_contract_candidate(
        self,
        script,
        *,
        fact_sources=None,
        user_text="",
        target_info=None,
        project_evidence_path="",
    ):
        info = target_info if isinstance(target_info, dict) else {}
        try:
            chars = int(
                self.count_video_copywriting_script_chars_by_generation_rules(
                    script,
                    user_text=user_text,
                    target_info=info,
                )
                or 0
            )
        except Exception:
            chars = len(str(script or "").strip())
        issues = []
        minimum = maximum = 0
        if bool(info.get("explicit")):
            try:
                minimum = int(info.get("min", 0) or 0)
                maximum = int(info.get("max", 0) or 0)
            except (TypeError, ValueError):
                minimum = maximum = 0
            if minimum and maximum and not minimum <= chars <= maximum:
                issues.append(
                    f"字数参考偏差（仅透明统计）：实际 {chars} 字，参考范围 {minimum}-{maximum} 字；不影响交付。"
                )
        if hasattr(self, "find_video_copywriting_timecode_evidence_leak_lines"):
            try:
                timecode_leaks = self.find_video_copywriting_timecode_evidence_leak_lines(script)
            except Exception:
                timecode_leaks = []
            if timecode_leaks:
                issues.append(
                    "模型正文混入时间码/证据行，疑似把后台识别证据直接输出："
                    + "；".join(str(item or "").strip() for item in timecode_leaks[:3] if str(item or "").strip())
                )

        fact_source_validation = {}
        if str(project_evidence_path or "").strip() and fact_sources:
            fact_source_validation = validate_video_copywriting_fact_sources(
                script,
                fact_sources or [],
                project_evidence_path,
            )
            if fact_source_validation.get("ok") is not True:
                issues.append(
                    "模型事实来源映射未通过："
                    f"有效 {fact_source_validation.get('valid_mapping_count', 0)}/"
                    f"{fact_source_validation.get('submitted_mapping_count', 0)}，"
                    f"无效 {fact_source_validation.get('invalid_mapping_count', 0)}。"
                )
        return {
            "ok": bool(str(script or "").strip()) and not issues,
            "chars": chars,
            "min": minimum,
            "max": maximum,
            "issues": issues,
            "fact_source_validation": fact_source_validation,
        }

    @staticmethod
    def format_video_copywriting_fact_source_retry_detail(validation):
        data = validation if isinstance(validation, dict) else {}
        invalid = data.get("invalid_mappings") or []
        details = []
        for item in invalid[:3]:
            quote = str((item or {}).get("script_quote") or "").strip()
            reasons = ",".join(str(reason) for reason in ((item or {}).get("reasons") or []) if reason)
            if quote:
                details.append(f"quote={quote[:80]}；reason={reasons or 'unknown'}")
            elif reasons:
                details.append(f"reason={reasons}")
        return "；".join(details)

    @staticmethod
    def extract_video_copywriting_final_outcome_delivery_checklist_from_messages(messages):
        _ = messages
        return ""

    @staticmethod
    def is_video_recognition_script_nonblocking_name_notice(issue):
        text = str(issue or "").strip()
        if not text:
            return False
        if not re.search(r"(人物命名|角色命名|角色名|确认角色|稳定角色|姓名)", text):
            return False
        if re.search(r"(错写|事实错误|张冠李戴|混淆|编造|不存在|误认|相反|错误)", text):
            return False
        return bool(re.search(r"(核对风险|建议核对|未列出|未列入|证据.*出现|对白里出现)", text))

    @staticmethod
    def video_recognition_script_user_requested_opening_hook(user_text=""):
        return bool(
            re.search(
                r"(钩子|黄金三秒|冷开场|爆款开头|开头抓|开场抓|高光开头|第一句|开篇吸引|开场吸引)",
                str(user_text or ""),
                re.I,
            )
        )

    @staticmethod
    def is_video_recognition_script_opening_hook_only_issue(issue):
        text = str(issue or "").strip()
        if not text:
            return False
        if not re.search(r"(钩子|黄金三秒|冷开场|爆款开头|开头|开场|开篇|第一句)", text):
            return False
        if re.search(r"(全篇|整篇|整体|通篇|全文|主要|严重|大量|连续|多数).{0,24}(书面|剧情概述|剧情简介|流水账|平铺直叙|不像.*解说|不像.*口播|音画同步|句子过长|结构复杂)", text):
            return False
        if re.search(r"(书面剧情概述|书面剧情梗概|剧情资料摘要|百科概述|不像电影解说口播|不像可售卖电影解说)", text):
            return False
        hard_markers = re.compile(
            r"(全篇|整体|主要|严重).{0,16}"
            r"(书面|书面化|剧情概述|剧情简介|百科|资料摘要|流水账|平铺直叙|像.*小说|阅读小说|不像.*电影解说|不像.*口播|口播感|音画同步|视觉引导|句子过长|长句密集|结构复杂|情绪起伏|不适合配音)"
            r"|(?:书面化剧情概述|像是在阅读小说|音画同步感极弱|缺乏音画同步|缺少短句节奏|长句密集|缺乏情绪起伏|不适合配音朗读)"
        )
        return not bool(hard_markers.search(text))

    @staticmethod
    def merge_video_recognition_script_repair_issues(*groups):
        merged = []
        for group in groups:
            for item in group or []:
                text = str(item or "").strip()
                if text and text not in merged:
                    merged.append(text)
        return merged

    @staticmethod
    def resolve_video_recognition_script_repair_landing_band(
        target,
        minimum,
        maximum,
        repair_attempt=1,
        actual_chars=0,
    ):
        try:
            target = int(target or 0)
            minimum = int(minimum or 0)
            maximum = int(maximum or 0)
            repair_attempt = max(int(repair_attempt or 1), 1)
            actual_chars = int(actual_chars or 0)
        except (TypeError, ValueError):
            return 0, 0
        if target <= 0 or minimum <= 0 or maximum <= 0:
            return 0, 0
        if minimum >= maximum:
            return minimum, maximum
        acceptance_width = max(maximum - minimum, 1)
        explicit_single_target = bool(target and minimum < target < maximum)
        if explicit_single_target and acceptance_width <= max(300, int(round(target * 0.16))):
            general_low_pad = max(80, min(120, int(round(acceptance_width * 0.50))))
            general_high_pullback = max(80, min(120, int(round(acceptance_width * 0.50))))
        else:
            general_low_pad = max(20, min(80, int(round(acceptance_width * 0.40))))
            general_high_pullback = max(10, min(30, int(round(acceptance_width * 0.10))))
        landing_low = max(minimum, target - general_low_pad)
        landing_high = min(maximum, target - general_high_pullback)
        if actual_chars > maximum:
            landing_low = max(minimum, target - general_low_pad)
            landing_high = min(
                maximum,
                target - general_high_pullback,
            )
        elif actual_chars and actual_chars < minimum:
            deficit = minimum - actual_chars
            if deficit <= max(20, int(round(acceptance_width * 0.10))):
                landing_low = max(minimum, target - general_low_pad)
                landing_high = min(maximum, target - general_high_pullback)
            else:
                landing_low = max(
                    minimum,
                    target - max(10, min(30, int(round(acceptance_width * 0.10)))),
                )
                landing_high = min(
                    maximum,
                    target + max(30, min(70, int(round(acceptance_width * 0.30)))),
                )
        if landing_high <= landing_low and maximum > landing_low:
            minimum_span = max(10, min(20, int(round(acceptance_width * 0.10))))
            landing_high = min(maximum, landing_low + minimum_span)
        if landing_high < landing_low:
            landing_high = landing_low
        if repair_attempt > 1:
            minimum_span = max(10, min(20, int(round(acceptance_width * 0.10))))
            if actual_chars and actual_chars < minimum:
                deficit = minimum - actual_chars
                if deficit > max(20, int(round(acceptance_width * 0.10))):
                    lift = min(max(0, repair_attempt - 1) * 20, 40)
                    landing_low = min(maximum, landing_low + lift)
                    landing_high = min(maximum, max(landing_high + lift, landing_low + minimum_span))
            elif actual_chars > maximum:
                pullback = min(max(0, repair_attempt - 1) * 20, 40)
                landing_high = max(landing_low + minimum_span, landing_high - pullback)
                landing_high = min(maximum, landing_high)
            elif minimum <= actual_chars <= maximum and repair_attempt >= 3:
                pullback = min(max(0, repair_attempt - 2) * 20, 40)
                landing_high = max(landing_low + minimum_span, landing_high - pullback)
                landing_high = min(maximum, landing_high)
        if landing_high <= landing_low and maximum > landing_low:
            minimum_span = max(10, min(20, int(round(acceptance_width * 0.10))))
            landing_high = min(maximum, landing_low + minimum_span)
        if landing_high < landing_low:
            landing_low = landing_high
        return landing_low, landing_high

    @staticmethod
    def build_video_recognition_script_repair_output_length_contract(
        target_info=None,
        repair_attempt=1,
        actual_chars=0,
    ):
        info = target_info if isinstance(target_info, dict) else {}
        try:
            target = int(info.get("target", 0) or 0)
            minimum = int(info.get("min", 0) or 0)
            maximum = int(info.get("max", 0) or 0)
            actual_chars = int(actual_chars or 0)
        except (TypeError, ValueError):
            return None
        if target <= 0 or minimum <= 0 or maximum <= 0:
            return None
        contract = build_output_length_contract(
            target_info={
                "explicit": True,
                "is_range": True,
                "target": target,
                "min": minimum,
                "max": maximum,
            },
            task_kind="video_recognition_script_generation",
            source="video_recognition_script_repair_advisory",
            hard_stop=False,
            structured_json=False,
        )
        return contract.to_dict() if contract else None

    @staticmethod
    def collect_video_recognition_script_quality_review_hard_issues(review, user_text=""):
        payload = review if isinstance(review, dict) else {}
        level = str(payload.get("level") or "").strip().lower()
        hook_required = VideoCopywritingChatLongGenerationMixin.video_recognition_script_user_requested_opening_hook(user_text)
        raw_blocking_issues = [
            str(item or "").strip()
            for item in (payload.get("blocking_issues") or [])
            if str(item or "").strip()
        ]
        blocking_issues = [
            item
            for item in raw_blocking_issues
            if not VideoCopywritingChatLongGenerationMixin.is_video_recognition_script_nonblocking_name_notice(item)
            and (
                hook_required
                or not VideoCopywritingChatLongGenerationMixin.is_video_recognition_script_opening_hook_only_issue(item)
            )
        ]
        quality_issues = [
            str(item or "").strip()
            for source in (
                payload.get("quality_issues") or [],
                payload.get("suggestions") or [],
                payload.get("major_issues") or [],
            )
            for item in source
            if str(item or "").strip()
            and (
                hook_required
                or not VideoCopywritingChatLongGenerationMixin.is_video_recognition_script_opening_hook_only_issue(item)
            )
        ]
        major_issues = [
            str(item or "").strip()
            for item in (payload.get("major_issues") or [])
            if str(item or "").strip()
        ]
        for item in major_issues:
            if (
                item not in quality_issues
                and (
                    hook_required
                    or not VideoCopywritingChatLongGenerationMixin.is_video_recognition_script_opening_hook_only_issue(item)
                )
            ):
                quality_issues.append(item)
        severe_genre_issues = []
        genre_marker = re.compile(
            r"(全篇|整体|主要|严重).{0,16}"
            r"(书面|书面化|剧情概述|剧情简介|百科|资料摘要|流水账|平铺直叙|像.*小说|阅读小说|不像.*电影解说|不像.*口播|口播感|网感|短句节奏|音画同步|视觉引导|句子过长|长句密集|结构复杂|情绪起伏|不适合配音)"
            r"|(?:书面剧情概述|书面剧情梗概|书面化剧情概述|剧情资料摘要|百科概述|流水账|平铺直叙|像是在阅读小说|不像电影解说口播|不像可售卖电影解说|音画同步感极弱|缺乏音画同步|缺少短句节奏|句子过长|长句密集|结构复杂|缺乏情绪起伏|不适合配音朗读)"
        )
        for item in [*blocking_issues, *quality_issues, str(payload.get("reason") or "")]:
            if not item:
                continue
            if genre_marker.search(item) and item not in severe_genre_issues:
                severe_genre_issues.append(item)
        core_scores_strong = False
        try:
            core_scores_strong = (
                int(float(payload.get("commercial_oral_fit") or 0)) >= 80
                and int(float(payload.get("learning_library_fit") or 0)) >= 75
                and int(float(payload.get("story_flow_fit") or 0)) >= 80
            )
        except (TypeError, ValueError):
            core_scores_strong = False
        if core_scores_strong and severe_genre_issues:
            hard_style_marker = re.compile(
                r"(事实错误|假对白|人物混淆|范围内结果没写完|后台说明|过程话|时间码|桶编号|"
                r"资料摘要|流水账|平铺直叙|像是在阅读小说|句子过长|长句密集|结构复杂|"
                r"不适合配音|音画同步感极弱)"
            )
            severe_genre_issues = [
                item for item in severe_genre_issues if hard_style_marker.search(item)
            ]
        score_checks = (
            ("commercial_oral_fit", 70, "商业口播贴合度不足"),
            ("story_flow_fit", 68, "电影解说叙事推进不足"),
        )
        score_issues = []
        for key, floor, label in score_checks:
            try:
                score = int(float(payload.get(key) or 0))
            except (TypeError, ValueError):
                score = 0
            if score and score < floor:
                score_issues.append(f"{label}：{score}。")
        issues = []
        if level == "fail" and (blocking_issues or score_issues or not raw_blocking_issues):
            issues.append("成稿硬验收判定为 fail。")
        if payload.get("pass") is False and severe_genre_issues:
            issues.append("成稿硬验收判定为 pass=false，且存在商业体裁根问题。")
        if blocking_issues:
            issues.append("成稿硬验收存在阻断问题：" + "；".join(blocking_issues[:3]))
        if severe_genre_issues:
            issues.append("成稿硬验收发现商业体裁根问题：" + "；".join(severe_genre_issues[:3]))
        issues.extend(score_issues)
        formal_score_issues = []
        try:
            style_score = float(payload.get("style_match_score") or 0)
        except (TypeError, ValueError):
            style_score = 0
        try:
            overall_score = float(payload.get("overall_score") or 0)
        except (TypeError, ValueError):
            overall_score = 0
        if style_score and style_score <= 4 and not (core_scores_strong and not severe_genre_issues):
            formal_score_issues.append(f"学习库/电影解说风格分过低：{style_score:g}/10。")
        if (
            overall_score
            and overall_score <= 5
            and severe_genre_issues
            and not (core_scores_strong and not score_issues)
        ):
            formal_score_issues.append(f"独立商业总分过低：{overall_score:g}/10。")
        issues.extend(formal_score_issues)
        return issues

    def build_video_recognition_script_commercial_repair_messages(
        self,
        original_messages,
        failed_script,
        issues,
        target_info=None,
        repair_attempt=1,
        actual_chars=0,
    ):
        messages = [dict(message) for message in (original_messages or []) if isinstance(message, dict)]
        issue_text = "；".join(
            str(issue or "").strip()
            for issue in (issues or [])[:8]
            if str(issue or "").strip()
        )
        info = target_info if isinstance(target_info, dict) else {}
        try:
            target = int(info.get("target", 0) or 0)
            minimum = int(info.get("min", 0) or 0)
            maximum = int(info.get("max", 0) or 0)
        except (TypeError, ValueError):
            target = minimum = maximum = 0
        try:
            actual = int(actual_chars or 0)
        except (TypeError, ValueError):
            actual = 0
        mandatory_adjust_line = ""
        self_count_bias_line = ""
        natural_budget_line = ""
        if target and minimum and maximum:
            if actual > maximum:
                actual_status = f"上一版有效正文 {actual} 字，高于参考范围"
            elif actual and actual < minimum:
                actual_status = f"上一版有效正文 {actual} 字，低于参考范围"
            elif actual:
                actual_status = f"上一版有效正文 {actual} 字，字数仅作参考"
            else:
                actual_status = "上一版字数不可用"
            safe_line = (
                f"{actual_status}；上一版字数只作诊断，不按上一版机械增删。"
                f"本次基于上一版完整正文做整稿受控修订，围绕证据和明确质量问题自然收束；"
                f"{minimum}-{maximum} 字仅作完成后的透明统计，不是验收边界或第二目标。"
            )
            if actual > maximum:
                self_count_bias_line = (
                    "中文字符计数口径：每个汉字、数字、字母和标点都算 1 个可见字符，只有空格和换行不计入；"
                    "不要按中文词数、英文 token 数、自然段数或朗读时长估算。"
                    "上一版软件实测已经超标；这次在保留证据支持的事实顺序、主线闭环和口播质感基础上做整稿压缩修订，只压缩复读、空泛解释和低信息过场，"
                    "不因字数偏大压缩正文；只修复明确的事实、格式或表达问题，实际篇幅完整保留。"
                )
                natural_budget_line = (
                    "整稿表达提示：先保留上一版正确的剧情推动点和关系压力点；"
                    "只在确有重复或低信息表达时自然合并，不以字数差值决定删改。"
                )
            elif actual and actual < minimum:
                self_count_bias_line = (
                    "中文字符计数口径：每个汉字、数字、字母和标点都算 1 个可见字符，只有空格和换行不计入；"
                    "不要按中文词数、英文 token 数、自然段数或朗读时长估算。"
                    "上一版字数偏短不触发扩写；只在明确缺失事实或承接时补当前证据内的直接后果、人物关系压力或下一步危险。"
                )
            else:
                self_count_bias_line = (
                    "中文字符计数口径：每个汉字、数字、字母和标点都算 1 个可见字符，只有空格和换行不计入；"
                    "不要按中文词数、英文 token 数、自然段数或朗读时长估算。"
                    "上一版字数仅作诊断，本次只修复明确质量问题，不借机扩写或压缩。"
                )
            mandatory_adjust_line = (
                "不要根据上一版差值去估算“删多少字”或“补多少字”；"
                "先保留上一版已被证据支持的人物、顺序、因果和故事闭环，再重新规划本篇容量，"
                "只处理已列出的事实、结构或表达问题，保留证据支持的结局、主线因果、人物选择和直接后果；"
                "不因字数差值进行压缩、补写或重新规划篇幅。"
            )
            target_line = (
                f"本次仍按同一合同输出修正后的完整正文：目标 {target} 字仅作写作参考，"
                f"{minimum}-{maximum} 字仅作完成后的透明统计；偏离不触发长度修复或阻止交付。"
                + (safe_line if safe_line else "按当前证据自然完成并完整保留实际篇幅。")
            )
        else:
            target_line = (
                "本次仍按同一合同输出修正后的完整正文；字数只作写作参考并在交付后透明统计，"
                "按当前证据、用户要求和明确质量问题自然完成，不因字数偏离阻止交付。"
            )
        precision_line = ""
        if target and minimum and maximum:
            issue_compact = str(issue_text or "")
            fragmented_issue = any(
                marker in issue_compact
                for marker in ("\u77ed\u788e", "\u8fc7\u77ed", "\u5355\u5b57\u77ed\u8bcd", "\u788e\u7247\u884c", "\u5206\u884c", "\u53e3\u64ad\u5206\u884c")
            )
            precision_line = (
                "字数只作篇幅参考并在交付后透明统计，"
                "不设置落点硬约束，不因超过或低于参考范围删改、补写或延迟收束。"
            )
            if actual and minimum <= actual <= maximum:
                precision_line += (
                    "上一版字数仅作诊断；本次只修复明确质量问题，篇幅和表达由模型按剧情自然决定。"
                )
            if fragmented_issue:
                precision_line += (
                    "\u77ed\u788e\u884c\u4fee\u6b63\u53ea\u80fd\u505a\u7b49\u91cf\u5408\u5e76\uff1a"
                    "\u5408\u5e76\u76f8\u90bb\u77ed\u53e5\u3001\u5220\u6389\u590d\u8bfb\u8f6c\u573a\u548c\u7a7a\u6cdb\u5f62\u5bb9\uff0c"
                    "\u4e0d\u5f97\u4e3a\u4e86\u8ba9\u884c\u53d8\u957f\u800c\u589e\u5199\u65b0\u5267\u60c5\u3001\u65b0\u80cc\u666f\u6216\u65b0\u603b\u7ed3\u3002"
                )
        quality_floor_repair_line = (
            "交付底线修复硬约束：如果未通过原因包含“极限承诺”“绝对化”或类似提醒，新稿必须删除营销式承诺和引流话；"
            "禁止出现“全网第一、全网唯一、唯一选择、最强、100%、百分百、必火、稳赚、包过、三天见效、月入过万、不看后悔”等表达；"
            "只能用当前剧情里的真实冲突、风险、选择代价和悬念抓注意力，不能用绝对话替代口播张力。"
            "如果未通过原因包含“擦边猎奇”“暴力血腥”“侵犯”“关系越界”或类似提醒，新稿必须把相关内容改成剧情后果、人物处境和风险升级；"
            "不得细写伤害过程、侵犯细节、性化表达、感官刺激或犯罪方法，不得把毒品交易、威胁和暴力写成教程或爽点。"
            "安全表达修正只做等量替换：把有风险的词句换成克制表述，同时删掉同等长度的空泛渲染、重复转场或尾段复读；"
            "不得因为修安全词而新增情节解释、背景说明、总结段、钩子句或额外悬念渲染。"
        )
        truncator = getattr(self, "truncate_video_copywriting_context_text", None)
        failed_script_text = str(failed_script or "").strip()
        failed_context_limit = 16000
        if callable(truncator):
            failed_revision_text = truncator(failed_script_text, failed_context_limit)
        else:
            failed_revision_text = failed_script_text[:failed_context_limit]
        failed_revision_notice = ""
        if len(failed_script_text) > len(str(failed_revision_text or "")):
            failed_revision_notice = (
                f"上一版正文较长，下面保留前 {len(str(failed_revision_text or ''))} 个字符供整稿修订；"
                "未展示部分仍以上方完整识别证据为事实边界。"
            )
        final_outcome_delivery_checklist = ""
        ending_priority_line = ""
        if re.search(r"(结局|终局|片尾|最大冲突|落点)", issue_text):
            ending_priority_line = (
                "结局修正要求：请重新回看完整原片级证据、字幕/ASR、画面时间线和剧情资料增强，"
                "由模型自行判断本轮故事真实落点并写成闭环。"
                "识别资料里的本地摘要、主线表或片尾提示只作参考线索，不是剧情硬锁；"
                "如果摘要与原片级证据冲突，以原片级证据为准。"
                "如果字数紧，删除中段背景复述、心理解释、同义转场、空泛评价和重复动作，"
                "不要因为压字数把真实结局写丢。"
            )
        style_priority_line = ""
        if re.search(r"(后台|时间码|桶编号|识别资料|过程说明|剧情正文以外)", issue_text):
            style_priority_line = (
                "正文形态修正要求：请去掉后台说明、时间码、桶编号、识别资料字段或过程话，"
                "按用户原话、当前证据和上一版待修正文输出可直接交付的修正版正文。"
            )
        if re.search(r"(书面剧情概述|剧情概述|百科|读后感|不像.*解说|不像.*口播|口播感|音画同步|长句|宏观概括|心理描写)", issue_text):
            style_priority_line += (
                "电影解说体裁修正要求：上一版主要像剧情资料摘要、百科概述或书面读后感；"
                "修正版由模型按用户原话和风格预设重新组织成可直接使用的完整电影解说正文，"
                "不是把上一版拆短、删长句或局部换词。"
                "优先把关键场面、人物选择、对白后果、关系压力和下一步麻烦讲清，"
                "减少连续抽象心理判断、宏观主题总结和长串背景解释；"
                "把长因果拆成几口气能读完的口语短句，用画面动作、表情、空间变化和现场后果推动剧情，"
                "不要连续依赖“她知道、她觉得、她意识到、她很清楚”这类书面心理概述。"
                "每次跨场合并都要说清新线索、新压力或关系变化，不能只写“随后、与此同时、另一边”来流水账跳场；"
                "每个展开段至少要有当下场面、人物动作或对白后果中的一种，避免只做背景资料整理。"
                "参考往期人工电影解说稿的共性：正文是一篇连续的完整故事介绍，开头、正文和收束自然连在一起，"
                "不要把每个识别桶、时间段或人物履历拆成独立空行段落。"
                "允许模型自然补入贴剧情的解说判断句，讲清这场戏为什么危险、选择代价在哪里、局势怎样反咬回来；"
                "判断句必须回到当前画面和已发生事实，不能变成脱离剧情的影评段或固定爆款金句。"
                "本次修正应改成连续自然口播句相邻换行推进，不靠空行把每个场景切成资料块，"
                "也不能继续输出整块长段；这不是固定行宽、固定句式或强制创作模板。"
                "把“第一步、随后、与此同时、她联系某人、她去见某人”这类资料句式，改成现场画面或动作入口，"
                "再接人物选择、直接后果和下一处压力；但不得套固定钩子、固定段落数或固定单行字数。"
            )
        repair_block = (
            "\n\n【同模型商业验收修正】\n"
            f"这是第 {repair_attempt} 次商业修正请求；不更换模型、不裁剪证据、不本地补写、不拼接上一版。\n"
            "上一版作为待修正文，不是事实证据来源；事实边界以上方完整识别证据、字幕/ASR、画面时间线和剧情资料增强为准。"
            "保留上一版里已被证据支持的人物、事件顺序、因果链和故事闭环；修掉明确的体裁、事实或安全问题。"
            "禁止只续写、只局部补丁、复制错误事实或照搬上一版问题结构。"
            "模型必须基于上方完整识别证据和下方上一版待修正文，输出修正后的完整正文；"
            "这里允许的是模型对整篇做受控压缩、扩写、合并、等量替换和事实校正，禁止的是本地截断、补写或拼接。\n"
            f"未通过原因：{issue_text or '商业验收未通过'}。\n"
            f"{ending_priority_line}\n"
            f"{style_priority_line}\n"
            f"{target_line}\n"
            f"{self_count_bias_line}\n"
            f"{natural_budget_line}\n"
            f"{mandatory_adjust_line}\n"
            f"{precision_line}\n"
            f"{quality_floor_repair_line}\n"
            "成稿形态修正：用户未明确要求配音分行时，不强制一行一段或固定单行字数；"
            "请按完整影视解说文案重新成稿，默认像往期人工稿那样用连续自然口播句相邻换行推进；"
            "不把每个证据桶或场景翻成独立空行段，也不把正文切成短句清单；由模型决定段落、转场、开头和收尾。\n"
            "输出前逐项自检：故事闭环且事实来自当前原片证据；无未要求的对白格式；无泛角色名；犯罪、伤害、侵犯和关系越界内容只讲剧情后果并用克制表达；只输出正文，不输出修正说明。\n"
            f"{failed_revision_notice}\n"
            "【上一版待修正文，供整稿受控修订，不作为事实证据】\n"
            + str(failed_revision_text or "").strip()
        )
        if not messages:
            return [{"role": "user", "content": repair_block.strip()}]
        for index in range(len(messages) - 1, -1, -1):
            if str(messages[index].get("role") or "").lower() == "user":
                messages[index]["content"] = str(messages[index].get("content") or "") + repair_block
                break
        else:
            messages.append({"role": "user", "content": repair_block.strip()})
        if messages and str(messages[0].get("role") or "").lower() == "system":
            messages[0]["content"] = (
                str(messages[0].get("content") or "")
                + "本轮如收到商业验收修正块，必须输出修正后的完整正文，不得解释、不得只做局部补丁、不得复用失败稿里的错误事实。"
                + "如修正块包含结局问题，必须由模型综合完整原片证据自行判断真实落点；本地摘要不能替代原片证据。"
            )
        return messages

    def build_video_copywriting_single_pass_length_retry_messages(
        self,
        messages,
        draft,
        actual_chars,
        target_info=None,
    ):
        return []

    def run_video_copywriting_explicit_length_candidate_loop(
        self,
        *,
        initial_messages,
        initial_result,
        initial_model,
        target_info,
        request_next_candidate,
        user_text="",
    ):
        """Deprecated length retry path.

        Single-pass generation now records length drift and returns the first
        model draft.  This helper intentionally never requests another body.
        """
        current_result = str(initial_result or "").strip()
        current_model = str(initial_model or "").strip()
        return current_result, current_model

    def run_video_copywriting_model_request_until_complete(
        self,
        *,
        task_id,
        stage_label,
        request_complete_draft,
    ):
        """Issue exactly one writer request and return only that draft.

        Transport, configuration, empty-output, and length-limit failures are
        surfaced to the caller.  They must never trigger a second paid writer
        request; the separate post-generation audit is the only later model
        call allowed by this workflow.
        """
        del stage_label
        if self.is_video_copywriting_chat_cancelled(task_id):
            return "", ""
        result, used_model = request_complete_draft()
        if str(result or "").strip():
            return result, used_model
        raise AITransientError("模型本次没有返回可展示正文；单次生稿线路不会自动重试。")

    def get_video_copywriting_generation_display_allowance_ratio(self, user_text="", target_info=None):
        profile = self.get_video_copywriting_generation_count_profile(user_text, target_info)
        if hasattr(self, "get_video_copywriting_prompt_display_allowance_ratio"):
            try:
                allowance = self.get_video_copywriting_prompt_display_allowance_ratio(profile)
                return max(0.03, min(0.58, float(allowance)))
            except Exception:
                pass
        allowance = 0.03
        if profile.get("exclude_dialogue_from_count"):
            ratio_text = str(profile.get("dialogue_ratio") or "")
            nums = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", ratio_text)]
            if nums:
                high = min(max(nums) / 100.0, 0.42)
                allowance += (high / max(1.0 - high, 0.58)) * 0.72
            elif profile.get("dialogue_requested"):
                allowance += 0.13
            else:
                allowance += 0.08
        if profile.get("exclude_punctuation_from_count"):
            allowance += 0.07
        if profile.get("exclude_increment_labels_from_count"):
            allowance += 0.015
        if profile.get("exclude_dialogue_from_count") and profile.get("exclude_punctuation_from_count"):
            allowance = max(allowance, 0.22)
        if (
            profile.get("exclude_dialogue_from_count")
            and profile.get("exclude_punctuation_from_count")
            and profile.get("exclude_increment_labels_from_count")
        ):
            allowance = max(allowance, 0.24)
        if profile.get("sentence_per_line"):
            allowance += 0.08
        return max(0.03, min(0.58, allowance))

    def build_video_copywriting_inline_audit_review(self, model_metrics=None, chars=0):
        metrics = dict(model_metrics or {})
        blocking = list(metrics.get("blocking_issues") or [])
        warnings = list(metrics.get("warnings") or [])
        level = str(metrics.get("quality_level") or "pass").strip().lower()
        if level not in {"pass", "warning", "fail"}:
            level = "warning" if blocking or warnings else "pass"
        if blocking:
            level = "fail"
        score = 100
        if level == "warning":
            score = 82
        elif level == "fail":
            score = 55
        review = {
            "ok": level != "fail",
            "level": level,
            "score": score,
            "commercial_oral_fit": score,
            "learning_library_fit": score,
            "story_flow_fit": score,
            "opening_hook_fit": score,
            "blocking_issues": [str(item).strip()[:180] for item in blocking if str(item).strip()][:5],
            "quality_issues": [str(item).strip()[:180] for item in warnings if str(item).strip()][:8],
            "suggestions": [],
            "strengths": [],
            "reason": str(metrics.get("summary") or "同一次生成内已返回隐藏自检。")[:260],
            "model": str(metrics.get("model") or "").strip()[:80],
            "provider_key": "",
            "source": "inline_generation_metrics",
            "raw": metrics,
        }
        review["metrics"] = {
            "script_chars": int(chars or metrics.get("word_count") or 0),
            "increment_ratio": metrics.get("increment_ratio"),
            "dialogue_ratio": metrics.get("dialogue_ratio"),
            "source_dialogue_ratio": metrics.get("source_dialogue_ratio"),
            "similarity_percent": metrics.get("similarity_percent"),
            "word_volume_ratio": metrics.get("word_volume_ratio"),
            "word_count_status": metrics.get("word_count_status"),
            "dialogue_status": metrics.get("dialogue_status"),
            "increment_status": metrics.get("increment_status"),
            "similarity_status": metrics.get("similarity_status"),
            "ending_completed": metrics.get("ending_completed"),
            "has_fake_dialogue": metrics.get("has_fake_dialogue"),
            "has_fact_error": metrics.get("has_fact_error"),
            "meets_user_instruction": metrics.get("meets_user_instruction"),
        }
        return review

    def get_video_copywriting_dialogue_evidence_cached(self, recognized_text, max_items=1000):
        started = time.time()
        dialogue_cache_key = hashlib.blake2b(
            str(recognized_text or "").encode("utf-8", errors="ignore"),
            digest_size=12,
        ).hexdigest()
        dialogue_cache = getattr(self, "video_copywriting_dialogue_evidence_cache", None)
        if not isinstance(dialogue_cache, dict):
            dialogue_cache = {}
            self.video_copywriting_dialogue_evidence_cache = dialogue_cache
        cached_dialogue = dialogue_cache.get(dialogue_cache_key)
        if cached_dialogue is not None:
            self.append_backend_log(
                f"timing: dialogue evidence reused from memory cache, elapsed={time.time() - started:.2f}s."
            )
            return list(cached_dialogue)
        dialogue = self.extract_video_copywriting_dialogue_evidence(
            recognized_text,
            max_items=max_items,
        )
        dialogue_cache.clear()
        dialogue_cache[dialogue_cache_key] = list(dialogue or [])
        self.append_backend_log(
            f"timing: dialogue evidence extracted, elapsed={time.time() - started:.2f}s."
        )
        return dialogue

    def get_video_copywriting_adaptive_full_generation_max_tokens(
        self,
        user_text,
        target_info=None,
        *,
        model="",
    ):
        info = target_info if isinstance(target_info, dict) else self.get_video_copywriting_generation_target_info(user_text)
        info = dict(info or {})
        target_min = int(info.get("min", 0) or 0)
        target_max = int(info.get("max", 0) or info.get("target", 0) or 0)
        target_value = int(info.get("target", 0) or target_max or 0)
        target_chars = max(target_min, target_max, target_value, len(str(user_text or "")), 1)
        profile = {}
        try:
            profile = self.get_video_copywriting_generation_count_profile(user_text, info)
        except Exception:
            profile = {}
        profile = profile if isinstance(profile, dict) else {}
        display_allowance = self.get_video_copywriting_generation_display_allowance_ratio(user_text, info)
        expected_display_chars = int(target_chars * (1.0 + display_allowance))
        if hasattr(self, "get_video_copywriting_prompt_display_budget"):
            try:
                _display_min, display_target, display_max = self.get_video_copywriting_prompt_display_budget(
                    profile,
                    target_min=target_min,
                    target_value=target_value,
                    target_max=target_max,
                )
                if display_max:
                    expected_display_chars = int(display_target or display_max)
            except Exception:
                pass
        long_exclusion_target = bool(
            target_min >= 6500
            and (
                profile.get("exclude_dialogue_from_count")
                or profile.get("exclude_punctuation_from_count")
                or profile.get("exclude_increment_labels_from_count")
                or profile.get("sentence_per_line")
            )
        )
        if long_exclusion_target:
            expected_display_chars = max(expected_display_chars, int(target_chars * 1.18))
            expected_display_chars = max(expected_display_chars, int(target_chars * 1.50))
            if target_chars <= 10000:
                expected_display_chars = min(expected_display_chars, int(target_chars * 1.68))
            else:
                expected_display_chars = min(expected_display_chars, int(target_chars * 1.45))
        return estimate_visible_text_output_token_budget(
            expected_display_chars,
            model=model,
            task_kind="video_recognition_script_generation",
        )

    def get_video_copywriting_full_generation_temperature(self, model_candidates=None, user_text="", target_info=None):
        del model_candidates
        return resolve_copywriting_temperature(
            **self.get_video_copywriting_full_sampling_profile(
                user_text=user_text,
                target_info=target_info,
            )
        )

    def get_video_copywriting_full_sampling_profile(self, user_text="", target_info=None):
        info = target_info if isinstance(target_info, dict) else self.get_video_copywriting_generation_target_info(user_text)
        info = dict(info or {})
        try:
            profile = self.get_video_copywriting_generation_count_profile(user_text, info)
        except Exception:
            profile = {}
        profile = profile if isinstance(profile, dict) else {}
        precision_sensitive = bool(
            profile.get("increment_ratio")
            or profile.get("dialogue_ratio")
            or profile.get("dialogue_requested")
            or profile.get("increment_requested")
            or profile.get("exclude_dialogue_from_count")
            or profile.get("exclude_punctuation_from_count")
            or profile.get("exclude_increment_labels_from_count")
            or profile.get("sentence_per_line")
        )
        active_context = getattr(self, "video_copywriting_active_chat_context", {})
        active_context = active_context if isinstance(active_context, dict) else {}
        source_identity = active_context.get("source_identity")
        source_identity = source_identity if isinstance(source_identity, dict) else {}
        evidence_text = str(
            active_context.get("writing_evidence_reference")
            or active_context.get("video_content_reference")
            or active_context.get("recognized_text")
            or ""
        ).strip()
        evidence_uncertain = bool(
            (source_identity.get("model_checked") and not source_identity.get("identity_confirmed"))
            or (evidence_text and len(evidence_text) < 220)
        )
        return {
            "precision_sensitive": precision_sensitive,
            "evidence_sparse": evidence_uncertain,
            "creativity": str(active_context.get("copywriting_creativity") or "standard").strip().lower(),
        }

    def get_video_copywriting_full_generation_sampling_options(
        self,
        messages=None,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        candidates = list(model_candidates or [])
        model_text = ""
        if candidates:
            try:
                runtime_model, _provider_key = self.parse_video_copywriting_model_candidate(candidates[0])
                model_text = str(runtime_model or candidates[0] or "").strip().lower()
            except Exception:
                model_text = str(candidates[0] or "").strip().lower()
        del messages
        return new_copywriting_request_sampling(
            model_text,
            include_temperature=False,
            **self.get_video_copywriting_full_sampling_profile(
                user_text=user_text,
                target_info=target_info,
            ),
        )

    def extract_video_copywriting_structured_script_shell(self, text):
        current = str(text or "").strip()
        if not current:
            return ""
        patterns = (
            r"<shuying_final_script>\s*(.*?)\s*</shuying_final_script>",
            r"<final_script>\s*(.*?)\s*</final_script>",
            r"<<<SHUYING_FINAL_SCRIPT>>>\s*(.*?)\s*<<<END_SHUYING_FINAL_SCRIPT>>>",
        )
        for pattern in patterns:
            match = re.search(pattern, current, flags=re.I | re.S)
            if match:
                extracted = str(match.group(1) or "").strip()
                if extracted:
                    if hasattr(self, "append_backend_log"):
                        try:
                            self.append_backend_log("文案生成：已抽取一次成稿结构化外壳内正文。")
                        except Exception:
                            pass
                    return extracted
        open_match = re.search(r"<shuying_final_script>\s*", current, flags=re.I)
        if open_match:
            extracted = current[open_match.end():].strip()
            if extracted:
                if hasattr(self, "append_backend_log"):
                    try:
                        self.append_backend_log("文案生成：结构化外壳缺少结束标签，已抽取开始标签后的正文用于验收。", level="WARN")
                    except Exception:
                        pass
                return extracted
        return current

    def clean_video_copywriting_model_output_boundary(self, text):
        current = str(text or "").strip()
        if not current:
            return ""
        try:
            current = self.extract_video_copywriting_structured_script_shell(current)
        except Exception:
            pass
        current = re.sub(r"^```(?:txt|text|markdown)?\s*", "", current, flags=re.I).strip()
        current = re.sub(r"\s*```$", "", current).strip()
        for sentinel in (SHUYING_LENGTH_STOP_SENTINEL, "</SHUYING_END>", "<<<SHUYING_END>>>"):
            current = current.replace(sentinel, "")
        return normalize_video_copywriting_script_text(current)

    def build_video_copywriting_source_locked_delivery_draft(self, chat_context=None):
        """Legacy compatibility hook; recognition evidence is never a draft."""

        _ = chat_context
        return ""

    def prepare_video_copywriting_full_generation_result_for_validation(
        self,
        result,
        *,
        user_text="",
        target_info=None,
        chat_context=None,
    ):
        result = str(result or "").strip()
        if not result:
            return "", 0, "模型返回为空。"
        try:
            result = self.clean_video_copywriting_model_output_boundary(result)
        except Exception:
            pass
        try:
            chars = int(
                self.count_video_copywriting_script_chars_by_generation_rules(
                    result,
                    user_text=user_text,
                    target_info=target_info,
                )
            )
        except Exception:
            chars = self.count_video_copywriting_script_chars(result)
        incomplete_reason = ""
        all_issues = []
        if hasattr(self, "collect_video_copywriting_mechanical_validation_issues"):
            try:
                mechanical_issues = self.collect_video_copywriting_mechanical_validation_issues(
                    result,
                    user_text=user_text,
                    target_info=target_info,
                    chat_context=chat_context,
                )
            except Exception:
                mechanical_issues = []
            if mechanical_issues:
                for issue in mechanical_issues:
                    if not hasattr(self, "is_video_copywriting_blocking_validation_issue") or self.is_video_copywriting_blocking_validation_issue(issue):
                        all_issues.append(issue)
        if hasattr(self, "collect_video_copywriting_delivery_hard_issues"):
            try:
                delivery_issues = self.collect_video_copywriting_delivery_hard_issues(
                    result,
                    user_text=user_text,
                    target_info=target_info,
                    chat_context=chat_context,
                )
            except Exception:
                delivery_issues = []
            if delivery_issues:
                all_issues.extend(delivery_issues)
        if all_issues:
            unique_issues = []
            for issue in all_issues:
                issue = str(issue or "").strip()
                if issue and issue not in unique_issues:
                    unique_issues.append(issue)
            incomplete_reason = "；".join(unique_issues[:6])
        return result, chars, incomplete_reason

    def finalize_video_copywriting_long_generation_result(self, task_id, text, user_text="", used_model="", target_info=None, chat_context=None):
        current = str(text or "").strip()
        if not current:
            return "", used_model or ""
        if self.is_video_copywriting_chat_cancelled(task_id):
            raise RuntimeError("用户已取消当前文案生成。")
        finalized = self.clean_video_copywriting_model_output_boundary(current)
        self.after_video_copywriting_chat_task(
            task_id,
            lambda: (
                self.set_video_copywriting_pending_stage(
                    "正在整理文案终稿",
                    "只做外壳提取和验收记录，不本地改写、不补字、不插对白。",
                    preserve_draft=True,
                ),
                self.set_video_copywriting_status("文案终稿整理中", "#ffd863"),
            ),
        )
        _ = user_text, target_info, chat_context
        return finalized or current, used_model or ""

    def prepare_video_recognition_story_enrichment(self, task_id, recognized_text, chat_context=None):
        """Collect verified story middleware and expose failures explicitly."""

        context = chat_context if isinstance(chat_context, dict) else {}
        identity = context.get("source_identity") if isinstance(context.get("source_identity"), dict) else {}
        title = str(identity.get("title") or identity.get("confirmed_title") or context.get("movie_name") or "").strip()
        video_path_getter = getattr(getattr(self, "video_copywriting_video_path", None), "get", None)
        raw_video_path = str(context.get("video_path") or "").strip()
        if not raw_video_path and callable(video_path_getter):
            try:
                raw_video_path = str(video_path_getter() or "").strip()
            except Exception:
                raw_video_path = ""
        existing = context.get("story_enrichment")
        if not isinstance(existing, dict):
            existing = context.get("storyEnrichment") if isinstance(context.get("storyEnrichment"), dict) else {}
        existing_title = str(existing.get("title") or "").strip()
        identity_confirmed = bool(
            identity.get("model_checked")
            and identity.get("identity_confirmed")
            and title
        )
        media_type = str(identity.get("media_type") or "unknown").strip().lower()
        def episode_number(value):
            if isinstance(value, bool):
                return None
            try:
                number = int(float(value))
            except (TypeError, ValueError):
                match = re.search(r"(?<!\d)(\d{1,3})(?!\d)", str(value or ""))
                if not match:
                    return None
                number = int(match.group(1))
            return number if 1 <= number <= 999 else None

        desired_episode_start = episode_number(identity.get("episode_start") or identity.get("episode"))
        desired_episode_end = episode_number(identity.get("episode_end")) or desired_episode_start
        existing_episode_start = episode_number(existing.get("episode_start") or existing.get("episode"))
        existing_episode_end = episode_number(existing.get("episode_end")) or existing_episode_start
        episode_scope_reusable = bool(
            desired_episode_start is None
            or (
                existing_episode_start == desired_episode_start
                and existing_episode_end == desired_episode_end
            )
        )
        reusable = bool(
            existing
            and (existing.get("enrichment_available") or existing.get("enrichmentAvailable"))
            and str(existing.get("evidence_text") or existing.get("research_text") or "").strip()
            and title
            and identity_confirmed
            and re.sub(r"\s+", "", existing_title).lower() == re.sub(r"\s+", "", title).lower()
            and episode_scope_reusable
        )

        multi_episode_without_cache = bool(
            not reusable
            and desired_episode_start is not None
            and desired_episode_end is not None
            and desired_episode_start != desired_episode_end
        )

        if not identity_confirmed and media_type != "non_media":
            enrichment = apply_story_research_enrichment(
                {
                    "available": False,
                    "title": "",
                    "media_type": media_type,
                    "provider": "story_research_identity_unconfirmed",
                    "error_code": "story_research_identity_unconfirmed",
                    "scope": "recognition_chat",
                    "cache_hit": False,
                    "generation_allowed": True,
                    "enrichment_status": "video_evidence_only",
                    "reason": "片源身份尚未获得明确确认，未发起外部剧情检索；本轮只使用完整视频证据。",
                },
                fallback_title="",
            )
        else:
            self.after_video_copywriting_chat_task(
                task_id,
                lambda: (
                    self.set_video_copywriting_pending_stage(
                        "正在补充剧情资料",
                        "正在按已确认片源自动核对剧情简介、人物姓名和关系背景。",
                        tail_text="取得的资料会原样加入模型上下文；未取得时会明确记录接口问题。",
                    ),
                    self.set_video_copywriting_status("正在补充剧情资料", "#ffd863"),
                ),
            )
            try:
                if reusable:
                    enrichment = apply_story_research_enrichment(existing, fallback_title=title)
                    enrichment["cache_hit"] = True
                    enrichment["cacheHit"] = True
                elif multi_episode_without_cache:
                    enrichment = apply_story_research_enrichment(
                        {
                            "available": False,
                            "title": title,
                            "media_type": media_type,
                            "provider": "story_research_multi_episode_video_evidence_only",
                            "error_code": "story_research_multi_episode_video_evidence_only",
                            "scope": "recognition_chat",
                            "cache_hit": False,
                            "reason": (
                                "当前视频覆盖多集范围，且没有完全匹配该范围的已核验剧情资料缓存；"
                                "为避免外部资料返回单集或错集数拖慢/误导写作，本轮只用完整视频证据。"
                            ),
                        },
                        fallback_title=title,
                    )
                else:
                    enrichment = collect_story_research_enrichment(
                        self,
                        title,
                        source_text=str(recognized_text or ""),
                        scope="recognition_chat",
                        source_identity=identity,
                        require_structured_synopsis=True,
                        raw_movie_name=str(context.get("movie_name") or "").strip(),
                        raw_video_path=raw_video_path,
                    )
            except Exception as error:
                enrichment = apply_story_research_enrichment(
                    {
                        "available": False,
                        "title": title,
                        "media_type": media_type,
                        "provider": "story_enrichment_unavailable",
                        "reason": f"外部剧情资料补充异常：{redact_ai_secret(str(error))[:180]}",
                    },
                    fallback_title=title,
                )

        enrichment_episode_start = episode_number(enrichment.get("episode_start") or enrichment.get("episode"))
        enrichment_episode_end = episode_number(enrichment.get("episode_end")) or enrichment_episode_start
        enrichment_scope_matches = bool(
            desired_episode_start is None
            or (
                enrichment_episode_start == desired_episode_start
                and enrichment_episode_end == desired_episode_end
            )
        )
        if (
            (enrichment.get("enrichment_available") or enrichment.get("enrichmentAvailable"))
            and not enrichment_scope_matches
        ):
            self.append_backend_log(
                "视频识别剧情资料集数范围与当前片源不一致，已阻止外部资料注入，改为只用完整视频证据写作："
                f"片源={desired_episode_start}-{desired_episode_end}，资料={enrichment_episode_start}-{enrichment_episode_end}。",
                level="WARN",
            )
            enrichment = apply_story_research_enrichment(
                {
                    "available": False,
                    "title": title,
                    "media_type": str(identity.get("media_type") or "unknown"),
                    "provider": "story_research_scope_mismatch",
                    "error_code": "story_research_scope_mismatch",
                    "scope": "recognition_chat",
                    "cache_hit": False,
                    "reason": "外部剧情资料返回的集数范围与当前视频文件/定位卡不一致，未注入首稿提示词。",
                },
                fallback_title=title,
            )

        if not (
            enrichment.get("enrichment_available")
            or enrichment.get("enrichmentAvailable")
            or enrichment.get("not_applicable")
            or enrichment.get("notApplicable")
        ):
            enrichment = dict(enrichment)
            enrichment["enrichment_status"] = "video_evidence_only"
            enrichment["enrichmentStatus"] = "video_evidence_only"
            enrichment["generation_allowed"] = True
            enrichment["generationAllowed"] = True
            enrichment["attempt_charged"] = True
            enrichment["attemptCharged"] = True

        context["story_enrichment"] = enrichment
        context["storyEnrichment"] = enrichment
        context["story_enrichment_available"] = bool(enrichment.get("enrichment_available"))
        context["story_enrichment_status"] = str(enrichment.get("enrichment_status") or "failed")
        context["story_research_text"] = str(enrichment.get("evidence_text") or "")
        context["storyResearchText"] = context["story_research_text"]
        publisher = getattr(self, "publish_video_recognition_story_enrichment", None)
        if callable(publisher):
            try:
                publisher(enrichment, identity)
            except Exception as publish_error:
                self.append_backend_log(
                    f"剧情资料状态写入任务缓存失败，但已取得的资料本身未改变：{redact_ai_secret(str(publish_error))[:120]}",
                    level="WARN",
                )
        if enrichment.get("enrichment_available"):
            source_count = int(enrichment.get("source_count") or len(enrichment.get("sources") or []))
            cache_label = "，复用缓存" if enrichment.get("cache_hit") else ""
            self.append_backend_log(
                f"视频识别剧情资料增强完成：作品《{enrichment.get('title') or title}》，可核验来源 {source_count} 个{cache_label}；"
                "外部资料只辅助姓名、关系和背景，当前视频证据仍是最高事实边界。"
            )
        elif enrichment.get("not_applicable") or enrichment.get("notApplicable"):
            self.append_backend_log("当前视频已识别为非影视素材，剧情资料增强不适用；写作仅使用完整视频证据。")
        elif str(enrichment.get("error_code") or enrichment.get("errorCode") or "") in {
            "story_research_identity_unconfirmed",
            "story_research_multi_episode_video_evidence_only",
        }:
            self.append_backend_log("当前视频没有可核验的影视身份，未发起外部剧情检索；写作仅使用完整视频证据。")
        else:
            self.append_backend_log(
                "视频识别剧情资料接口本轮没有返回可核验资料；不会伪造补充资料或宣称已完成补充。"
                f" 原因：{str(enrichment.get('reason') or '未取得可核验来源')[:160]}",
                level="WARN",
            )
        return enrichment

    def run_video_copywriting_long_chat_generation(self, task_id, user_text, model_candidates, chat_context=None, target_count=None):
        overall_started = time.time()
        ai = AIManager(self.ai_api)
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        self.video_copywriting_long_form_pending_publish_signature = ""
        self.video_copywriting_active_chat_context = dict(chat_context)
        generation_task_kind = (
            self.get_video_recognition_script_task_kind()
            if hasattr(self, "get_video_recognition_script_task_kind")
            else "video_copywriting_full_generation"
        )
        chat_context["generation_task_kind"] = generation_task_kind
        chat_context["last_user_text"] = str(user_text or "")
        chat_context["model_candidates"] = list(model_candidates or [])
        self.after_video_copywriting_chat_task(
            task_id,
            lambda: (
                self.set_video_copywriting_pending_stage(
                    "正在读取完整证据",
                    "正在准备完整识别资料，数据包原样进入写作链路。",
                    tail_text="这一步只做读取和复用缓存，不压缩、不删减证据。",
                ),
                self.set_video_copywriting_status("正在读取完整证据", "#ffd863"),
            ),
        )
        evidence_started = time.time()
        recognized_text = self.ensure_video_copywriting_full_writing_evidence_for_chat(
            chat_context.get("recognized_text") or self.video_copywriting_last_result.strip(),
            chat_context,
        )
        evidence_elapsed = time.time() - evidence_started
        chat_context["recognized_text"] = recognized_text
        recognition_evidence_chat = False
        if generation_task_kind == "video_recognition_script_generation":
            try:
                recognition_evidence_chat = bool(
                    getattr(self, "is_video_recognition_evidence_chat_request", lambda _text, _context=None: False)(
                        user_text,
                        chat_context,
                    )
                )
            except Exception:
                recognition_evidence_chat = False
        if recognized_text != self.video_copywriting_last_result.strip():
            self.video_copywriting_last_result = recognized_text
            self.append_backend_log("写作证据已切换为电影解说剧情骨架 + 画面细节轨。")
        cached_source_identity = (
            chat_context.get("source_identity")
            if isinstance(chat_context.get("source_identity"), dict)
            else {}
        )
        reuse_confirmed_identity = bool(
            cached_source_identity.get("model_checked")
            and cached_source_identity.get("identity_confirmed")
            and str(cached_source_identity.get("title") or "").strip()
        )
        try:
            source_identity = (
                dict(cached_source_identity)
                if reuse_confirmed_identity
                else build_video_copywriting_source_identity(
                    chat_context=chat_context,
                    evidence_text=recognized_text,
                    video_path=chat_context.get("video_path") or getattr(self.video_copywriting_video_path, "get", lambda: "")().strip(),
                    movie_name=chat_context.get("movie_name") or self.get_movie_name(),
                    project_manifest_path=chat_context.get("project_evidence_path") or "",
                )
            )
            chat_context["source_identity"] = source_identity
            identity_title = str(source_identity.get("title") or "").strip()
            if identity_title and is_video_copywriting_placeholder_title(chat_context.get("movie_name") or self.get_movie_name()):
                chat_context["movie_name"] = identity_title
        except Exception as identity_error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    f"自动作品定位卡生成失败，继续使用完整识别证据：{redact_ai_secret(str(identity_error))[:120]}",
                    level="WARN",
                )
        if (
            generation_task_kind == "video_recognition_script_generation"
            and hasattr(self, "confirm_video_recognition_source_identity")
        ):
            if reuse_confirmed_identity:
                source_identity = dict(cached_source_identity)
                source_identity["cache_hit"] = True
                self.append_backend_log(
                    f"片源身份确认：复用同一视频上一轮已确认的《{source_identity.get('title')}》身份卡。"
                )
            elif should_request_video_recognition_source_identity_model_confirmation(
                generation_task_kind,
                recognition_evidence_chat=recognition_evidence_chat,
            ):
                self.after_video_copywriting_chat_task(
                    task_id,
                    lambda: (
                        self.set_video_copywriting_pending_stage(
                            "正在确认片源身份",
                            "正在让当前模型判断片名和集数是否能准确确认。",
                            tail_text="确认失败时不会用文件名兜底，首稿仍使用完整识别资料原样写作。",
                        ),
                        self.set_video_copywriting_status("正在确认片源身份", "#ffd863"),
                    ),
                )
                source_identity = self.confirm_video_recognition_source_identity(
                    ai,
                    model_candidates=model_candidates,
                    task_id=task_id,
                    user_text=user_text,
                    chat_context=chat_context,
                    recognized_text=recognized_text,
                )
            else:
                self.append_backend_log(
                    "正文首篇保留本地候选和完整识别证据，不单独请求模型确认片源身份。"
                )
            chat_context["source_identity"] = source_identity
            confirmed_title = str(source_identity.get("title") or "").strip()
            local_candidate_title = str(source_identity.get("local_candidate_title") or "").strip()
            video_path_value = str(
                chat_context.get("video_path") or getattr(self.video_copywriting_video_path, "get", lambda: "")().strip()
            ).strip()
            current_movie_name = str(chat_context.get("movie_name") or "").strip()
            if source_identity.get("identity_confirmed") and confirmed_title:
                chat_context["movie_name"] = confirmed_title
            elif current_movie_name and (
                (video_path_value and current_movie_name == Path(video_path_value).stem)
                or (local_candidate_title and current_movie_name == local_candidate_title)
            ):
                chat_context["movie_name"] = ""
        if generation_task_kind == "video_recognition_script_generation":
            story_enrichment = self.prepare_video_recognition_story_enrichment(
                task_id,
                recognized_text,
                chat_context,
            )
            if not bool(story_enrichment.get("generation_allowed")):
                error_code = str(
                    story_enrichment.get("error_code")
                    or story_enrichment.get("errorCode")
                    or "story_research_unavailable"
                ).strip()
                reason = redact_ai_secret(
                    str(story_enrichment.get("reason") or "剧情资料接口未返回可核验资料")
                )[:240]
                raise RuntimeError(f"剧情资料补充失败（{error_code}）：{reason}")
        if "rating_context" not in chat_context and hasattr(self, "get_movie_rating_context"):
            try:
                rating_movie_name = str(chat_context.get("movie_name") or self.get_movie_name() or "").strip()
                source_identity = chat_context.get("source_identity") if isinstance(chat_context.get("source_identity"), dict) else {}
                if source_identity.get("model_checked") and not source_identity.get("identity_confirmed"):
                    rating_movie_name = ""
                if rating_movie_name:
                    chat_context["rating_context"] = self.get_movie_rating_context(
                        rating_movie_name,
                        recognized_text,
                        chat_context.get("video_path") or getattr(self.video_copywriting_video_path, "get", lambda: "")().strip(),
                    )
                else:
                    chat_context["rating_context"] = {"available": False, "selected": None, "candidates": []}
                rating_context = chat_context.get("rating_context") if isinstance(chat_context.get("rating_context"), dict) else {}
                selected_rating = rating_context.get("selected") if isinstance(rating_context.get("selected"), dict) else {}
                selected_source = str((selected_rating or {}).get("source") or "")
                if (
                    re.search(r"豆瓣", str(user_text or ""))
                    and selected_rating
                    and "豆瓣" not in selected_source
                    and hasattr(self, "build_estimated_movie_rating_context")
                ):
                    chat_context["rating_context"] = self.build_estimated_movie_rating_context(
                        rating_movie_name,
                        recognized_text,
                        chat_context.get("video_path") or getattr(self.video_copywriting_video_path, "get", lambda: "")().strip(),
                        candidates=rating_context.get("candidates") if isinstance(rating_context.get("candidates"), list) else None,
                    )
            except Exception as rating_error:
                chat_context["rating_context"] = {"available": False, "selected": None, "candidates": []}
                try:
                    self.append_backend_log(f"生成前评分上下文获取失败，已禁用评分硬补：{redact_ai_secret(str(rating_error))[:120]}", level="WARN")
                except Exception:
                    pass
        video_content_reference = str(
            chat_context.get("video_content_reference")
            or chat_context.get("writing_evidence_reference")
            or recognized_text
            or ""
        ).strip()
        if (
            recognized_text
            and not bool(chat_context.get("evidence_reference_compacted"))
            and len(str(recognized_text)) >= len(video_content_reference)
        ):
            video_content_reference = str(recognized_text).strip()
        chat_context["video_content_reference"] = video_content_reference
        chat_context["writing_evidence_reference"] = video_content_reference
        recognition_evidence_chat = False
        if generation_task_kind == "video_recognition_script_generation":
            try:
                recognition_evidence_chat = bool(
                    getattr(self, "is_video_recognition_evidence_chat_request", lambda _text, _context=None: False)(
                        user_text,
                        chat_context,
                    )
                )
            except Exception:
                recognition_evidence_chat = False
            if recognition_evidence_chat:
                generation_task_kind = "video_recognition_evidence_chat"
                chat_context["generation_task_kind"] = generation_task_kind
                chat_context["recognition_chat_mode"] = "evidence_chat"
                chat_context["use_recognition_evidence_chat_prompt"] = True
                chat_context["skip_auto_skill_prompt"] = True
                chat_context["use_recognition_light_prompt"] = False
                for key in (
                    "ratio_contract",
                    "increment_ratio",
                    "increment_ratio_min",
                    "increment_ratio_max",
                    "original_ratio",
                    "original_ratio_min",
                    "original_ratio_max",
                    "original_ratio_requirement",
                    "agent_requirements",
                ):
                    chat_context.pop(key, None)
                self.append_backend_log("视频识别续聊已识别为官网式证据对话，本轮不进入文案生成合同。")
        if "dialogue_evidence" not in chat_context:
            try:
                dialogue_started = time.time()
                chat_context["dialogue_evidence"] = self.get_video_copywriting_dialogue_evidence_cached(
                    recognized_text,
                    max_items=1000,
                )
                self.append_backend_log(f"文案生成耗时拆分：对白证据提取 {time.time() - dialogue_started:.2f}s。")
            except Exception:
                chat_context["dialogue_evidence"] = []
        if recognition_evidence_chat:
            target_info = {
                "min": 0,
                "max": 0,
                "target": 0,
                "explicit": False,
                "source": "recognition_evidence_chat",
            }
        else:
            target_info = target_count if isinstance(target_count, dict) else self.get_video_copywriting_generation_target_info(user_text)
        if not recognition_evidence_chat and hasattr(self, "resolve_video_copywriting_generation_target_info_for_chat"):
            target_info = self.resolve_video_copywriting_generation_target_info_for_chat(
                user_text,
                chat_context=chat_context,
                current_target_info=target_info,
            )
        target_info = dict(target_info or ({} if recognition_evidence_chat else self.get_video_copywriting_generation_target_info(user_text)))
        if not recognition_evidence_chat:
            target_info = adapt_video_copywriting_default_target_info_to_evidence(
                target_info,
                video_content_reference,
            )
            target_info = self.normalize_video_copywriting_chat_target_info(target_info)
        if not recognition_evidence_chat and target_info.get("default_target_adapted") and hasattr(self, "append_backend_log"):
            self.append_backend_log(
                "未填写具体字数，已按当前识别证据自适应目标字数："
                f"{target_info.get('original_default_target')} -> {target_info.get('target')} 字"
            )
        chat_context["target_info"] = dict(target_info)
        active_contract = chat_context.get("active_task_contract")
        if not isinstance(active_contract, dict):
            active_contract = {}
            chat_context["active_task_contract"] = active_contract
        active_contract.setdefault("target_info", dict(target_info))
        active_contract.setdefault("inherited", bool(target_info.get("inherited")))
        active_contract.setdefault("source", str(target_info.get("source") or ""))
        active_contract.setdefault(
            "rewrite_request",
            bool(getattr(self, "is_video_copywriting_contextual_rewrite_request", lambda _text: False)(user_text)),
        )
        active_contract.setdefault("previous_script_chars", chat_context.get("current_script_chars", 0))
        if (
            generation_task_kind == "video_recognition_script_generation"
            and isinstance(chat_context.get("ratio_contract"), dict)
        ):
            ratio_contract = dict(chat_context.get("ratio_contract") or {})
            if ratio_contract:
                target_info = dict(target_info)
                target_info["ratio_contract"] = dict(ratio_contract)
                chat_context["target_info"] = dict(target_info)
                active_contract["ratio_contract"] = dict(ratio_contract)
                self.append_backend_log(
                    "视频识别文案续聊复用 bridge 已解析的比例合同，不再重复执行本地复杂比例解析。"
                )
        elif (
            generation_task_kind != "video_recognition_script_generation"
            and not recognition_evidence_chat
            and hasattr(self, "apply_video_copywriting_ratio_contract_to_chat_context")
        ):
            ratio_contract = self.apply_video_copywriting_ratio_contract_to_chat_context(
                user_text,
                chat_context=chat_context,
                target_info=target_info,
            )
            if ratio_contract:
                target_info = dict(target_info)
                target_info["ratio_contract"] = dict(ratio_contract)
                chat_context["target_info"] = dict(target_info)
        generation_requirements = None
        if (
            generation_task_kind == "video_recognition_script_generation"
            and isinstance(chat_context.get("agent_requirements"), dict)
            and chat_context.get("agent_requirements")
        ):
            generation_requirements = chat_context.get("agent_requirements")
            self.append_backend_log(
                "视频识别文案续聊复用 bridge 已构造的 Agent 任务单，不再重复刷新本地质量需求。"
            )
        elif not recognition_evidence_chat and hasattr(self, "get_video_copywriting_agent_quality_requirements"):
            try:
                generation_requirements = self.get_video_copywriting_agent_quality_requirements(
                    user_text=user_text,
                    target_info=target_info,
                    chat_context=chat_context,
                )
                if hasattr(generation_requirements, "model_dump"):
                    chat_context["agent_requirements"] = generation_requirements.model_dump(mode="json")
                elif isinstance(generation_requirements, dict):
                    chat_context["agent_requirements"] = dict(generation_requirements)
            except Exception as requirement_error:
                generation_requirements = None
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(
                        f"视频识别文案生成合同刷新失败，继续使用现有任务上下文：{requirement_error}",
                        level="WARN",
                    )
        self.after_video_copywriting_chat_task(
            task_id,
            lambda: (
                self.set_video_copywriting_pending_stage(
                    "正在拼装提示词",
                    (
                        "正在合并用户问题、完整识别资料、对白证据和联网剧情资料。"
                        if recognition_evidence_chat
                        else "正在合并用户提示词、完整识别资料、当前生效的风格和剧情补充资料。"
                    ),
                    tail_text="拼装完成后会提交当前选中的模型，并等待首字流式返回。",
                ),
                self.set_video_copywriting_status("正在拼装提示词", "#ffd863"),
            ),
        )
        if generation_task_kind == "video_recognition_script_generation":
            chat_context["skip_auto_skill_prompt"] = True
            chat_context["use_recognition_light_prompt"] = True
            self.append_backend_log(
                "视频识别文案续聊跳过自动 Skill 提示词拼装：只保留完整识别证据、上下文记忆、自动风格预设和用户本轮要求，正文全部由当前大模型生成。"
            )
        prompt_started = time.time()
        self.append_backend_log(
            "证据对话提示词拼装开始：正在组合证据、上一版上下文和当前用户问题。"
            if recognition_evidence_chat
            else "文案生成提示词拼装开始：正在组合证据、上一版上下文和当前用户要求。"
        )
        messages = self.build_video_copywriting_jiying_full_script_messages(user_text, chat_context, target_info)
        # Prompt construction may attach account-scoped, non-identifying writing
        # route metadata. Keep the active context in sync so provider seed
        # calculation and delivery diagnostics see the same route.
        self.video_copywriting_active_chat_context = dict(chat_context)
        self.append_backend_log(
            ("证据对话提示词基础拼装完成：" if recognition_evidence_chat else "文案生成提示词基础拼装完成：")
            + f"messages={len(messages or [])}，耗时 {time.time() - prompt_started:.2f}s。"
        )
        if chat_context.get("use_recognition_evidence_chat_prompt"):
            self.append_backend_log("视频识别证据对话跳过文案专用策略二次拼装，直接提交当前官网式对话 prompt。")
        elif chat_context.get("use_recognition_light_prompt"):
            self.append_backend_log("视频识别文案轻量续聊跳过专用策略二次拼装，直接提交当前轻量 prompt。")
        elif hasattr(self, "apply_video_recognition_script_generation_strategy"):
            try:
                messages = self.apply_video_recognition_script_generation_strategy(
                    messages,
                    model_candidates=model_candidates,
                    user_text=user_text,
                    target_info=target_info,
                )
                if hasattr(self, "append_backend_log"):
                    model_family = (
                        self.get_video_recognition_script_model_family(model_candidates)
                        if hasattr(self, "get_video_recognition_script_model_family")
                        else "generic"
                    )
                    self.append_backend_log(
                        f"视频识别文案生成已走独立路线：task={generation_task_kind}，model_family={model_family}。"
                    )
            except Exception as strategy_error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(
                        f"视频识别专用生成策略加载失败，已退回基础整稿请求：{strategy_error}",
                        level="WARN",
                    )
        prompt_dump_path = str(os.environ.get("SHUYING_VIDEO_COPYWRITING_DUMP_PROMPT_PATH", "") or "").strip()
        if prompt_dump_path:
            try:
                dump_target = Path(prompt_dump_path)
                if dump_target.suffix.lower() != ".json":
                    dump_target.mkdir(parents=True, exist_ok=True)
                    dump_target = dump_target / f"video_copywriting_prompt_{int(time.time())}.json"
                else:
                    dump_target.parent.mkdir(parents=True, exist_ok=True)
                dump_target.write_text(
                    json.dumps(
                        {
                            "target_info": target_info,
                            "messages": messages,
                            "prompt_chars": sum(
                                len(str(message.get("content", "") or ""))
                                for message in messages
                                if isinstance(message, dict)
                            ),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                self.append_backend_log(f"文案生成诊断：已保存本轮模型 prompt 到 {dump_target}")
            except Exception as error:
                self.append_backend_log(f"文案生成诊断 prompt 保存失败：{error}", level="WARN")
        prompt_elapsed = time.time() - prompt_started
        skill_names = [str(name or "").strip() for name in (chat_context.get("auto_applied_skill_names") or []) if str(name or "").strip()]
        if skill_names:
            self.append_backend_log("文案生成自动应用 Skill：" + "、".join(skill_names))
        prompt_chars = sum(len(str(message.get("content", "") or "")) for message in messages if isinstance(message, dict))
        try:
            budget_model = self.get_video_recognition_script_model_text(model_candidates)
        except Exception:
            budget_model = str((model_candidates or [""])[0] or "")
        if prompt_chars > 70000:
            self.append_backend_log(
                f"文案生成请求体仍偏大（约 {prompt_chars} 字）；完整证据不会被裁剪，若启用超长交付，每个连续片段仍会收到同一份完整证据。",
                level="WARN",
            )
        if chat_context.get("use_recognition_evidence_chat_prompt"):
            base_max_tokens = self.get_video_copywriting_adaptive_full_generation_max_tokens(
                user_text,
                target_info,
                model=budget_model,
            )
            max_tokens = base_max_tokens
            self.append_backend_log(
                "视频识别证据对话不套字数合同，按单次官网式对话预算请求当前模型。"
            )
        elif chat_context.get("use_recognition_light_prompt"):
            base_max_tokens = self.get_video_copywriting_adaptive_full_generation_max_tokens(
                user_text,
                target_info,
                model=budget_model,
            )
            if hasattr(self, "get_video_recognition_script_generation_max_tokens"):
                try:
                    base_max_tokens = self.get_video_recognition_script_generation_max_tokens(
                        base_max_tokens,
                        model_candidates=model_candidates,
                        user_text=user_text,
                        target_info=target_info,
                    )
                except Exception:
                    pass
            # The body writer is a single paid request.  Give that request the
            # full calculated budget instead of capping it at the old segment
            # threshold and then issuing additional segment writers.
            max_tokens = int(base_max_tokens)
            self.append_backend_log(
                "视频识别文案已计算完整字数合同所需输出预算："
                f"约 {base_max_tokens} tokens；当前单次/每片段预设安全预算 {max_tokens} tokens。"
                "这不是整篇业务总上限，实际网关还会按当前局部长度合同与模型能力校准。"
            )
        else:
            base_max_tokens = self.get_video_copywriting_adaptive_full_generation_max_tokens(
                user_text,
                target_info,
                model=budget_model,
            )
            max_tokens = base_max_tokens
            if hasattr(self, "get_video_recognition_script_generation_max_tokens"):
                try:
                    max_tokens = self.get_video_recognition_script_generation_max_tokens(
                        base_max_tokens,
                        model_candidates=model_candidates,
                        user_text=user_text,
                        target_info=target_info,
                    )
                except Exception:
                    max_tokens = base_max_tokens
        display_allowance = self.get_video_copywriting_generation_display_allowance_ratio(
            user_text,
            target_info,
        )
        requested_segmented_delivery = bool(
            generation_task_kind == "video_recognition_script_generation"
            and not recognition_evidence_chat
            and self.should_use_video_copywriting_segmented_long_delivery(
                target_info,
                display_allowance=display_allowance,
                required_max_tokens=base_max_tokens,
                model=budget_model,
            )
        )
        long_form_segment_count = 1
        segmented_long_delivery = False
        chat_context["segmented_long_delivery"] = False
        chat_context["long_form_segment_count"] = 1
        chat_context["single_writer_enforced"] = True
        if requested_segmented_delivery:
            self.append_backend_log(
                "用户字数合同超过旧版分段阈值；当前按单次生稿契约给首次 writer 完整预算，"
                "不会拆段或在截断后重发正文。",
                level="WARN",
            )
        length_contract_hard_stop = False
        length_contract = (
            None
            if recognition_evidence_chat
            else build_output_length_contract(
                target_info=target_info,
                task_kind=generation_task_kind,
                source="video_copywriting",
                hard_stop=length_contract_hard_stop,
                structured_json=False,
            )
        )
        structured_ratio_contract = {}
        structured_response_format = None
        if (
            generation_task_kind == "video_recognition_script_generation"
            and bool(target_info.get("explicit"))
            and not video_copywriting_requires_dialogue_output_format(user_text, chat_context)
            and self.supports_video_copywriting_strict_han_schema(model_candidates)
        ):
            try:
                strict_target_chars = int(target_info.get("target", 0) or 0)
                strict_min_chars = int(target_info.get("min", 0) or 0)
                strict_max_chars = int(target_info.get("max", 0) or 0)
            except (TypeError, ValueError):
                strict_target_chars = strict_min_chars = strict_max_chars = 0
            structured_response_format = video_copywriting_script_only_response_format(
                target_chinese_chars=strict_target_chars,
                min_chinese_chars=strict_min_chars,
                max_chinese_chars=strict_max_chars,
                require_fact_sources=False,
            )
        structured_output_enabled = bool(structured_response_format)
        if (
            structured_output_enabled
            and hasattr(self, "get_video_recognition_structured_script_generation_max_tokens")
        ):
            try:
                structured_max_tokens = self.get_video_recognition_structured_script_generation_max_tokens(
                    max_tokens,
                    model_candidates=model_candidates,
                    user_text=user_text,
                    target_info=target_info,
                )
            except Exception:
                structured_max_tokens = max_tokens
            try:
                structured_max_tokens = int(structured_max_tokens or 0)
            except (TypeError, ValueError):
                structured_max_tokens = 0
            if structured_max_tokens > max_tokens:
                self.append_backend_log(
                    "文案生成结构化输出已追加隐藏字段预算："
                    f"正文合同预算 {max_tokens} tokens -> 结构化请求预算 {structured_max_tokens} tokens。"
                )
                max_tokens = structured_max_tokens
        generation_profile = get_ai_task_profile(generation_task_kind)
        single_pass_generation = generation_task_kind == "video_recognition_script_generation"
        if single_pass_generation:
            chat_context["ratio_metrics_required"] = False
            chat_context["disable_video_recognition_script_quality_review_ai"] = True
            chat_context["video_recognition_word_count_only"] = True
        try:
            structured_script_preview_timeout = float(generation_profile.get("stream_script_preview_timeout") or 0)
        except (TypeError, ValueError):
            structured_script_preview_timeout = 0.0
        if structured_output_enabled:
            structured_script_preview_timeout = 0.0
        # Keep the displayed estimate on the same shared budget formula as the
        # transport.  The actual call below deliberately passes ``None`` so
        # transport can recalculate from the final messages/output shape.
        request_timeout = get_ai_task_request_timeout(
            generation_task_kind,
            prompt_chars=prompt_chars,
            max_tokens=max_tokens,
        )
        self.append_backend_log(
            f"文案生成耗时拆分：证据准备 {evidence_elapsed:.2f}s，提示词拼装 {prompt_elapsed:.2f}s，请求体 {prompt_chars} 字；只请求当前模型 {model_candidates[0] if model_candidates else '未选择'}。"
        )
        context_label = "完整识别资料 + 用户问题" if recognition_evidence_chat else "完整识别资料 + 用户提示词"
        if str(chat_context.get("current_script") or "").strip():
            context_label += " + 上一版文案上下文"
        self.append_backend_log(
            (
                f"证据对话：{context_label}，请求体约 {prompt_chars} 字，单次预设安全预算 {max_tokens} tokens，超时 {request_timeout}s。"
                if recognition_evidence_chat
                else (
                    f"文案生成：{context_label}，目标 {self.format_video_copywriting_target_word_label(target_info)}，请求体约 {prompt_chars} 字，"
                    f"{'每片段' if segmented_long_delivery else '单次'}预设安全预算 {max_tokens} tokens，"
                    f"实际网关按局部长度合同校准，超时 {request_timeout}s。"
                )
            )
        )
        if structured_output_enabled:
            self.append_backend_log(
                "文案生成已启用当前通道实测通过的最小结构化正文输出：schema 只要求 script 正文，"
                "不再要求模型填写隐藏剧情计划、隐藏长度表或逐字正则；模型按用户字数要求生成，本地不补写、不截断、不换模型。"
            )
            if structured_ratio_contract:
                self.append_backend_log(
                    "文案生成已把本轮比例要求写入模型 schema："
                    + json.dumps(structured_ratio_contract, ensure_ascii=False, sort_keys=True)
                )
            try:
                script_schema = (
                    (structured_response_format or {})
                    .get("json_schema", {})
                    .get("schema", {})
                    .get("properties", {})
                    .get("script", {})
                )
            except Exception:
                script_schema = {}
            if script_schema:
                self.append_backend_log(
                    "文案生成已把本轮 script 可见长度护栏写入模型 schema："
                    + json.dumps(
                        {
                            "minLength": script_schema.get("minLength"),
                            "maxLength": script_schema.get("maxLength"),
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                )
        elif recognition_evidence_chat:
            self.append_backend_log(
                "视频识别续聊已切换为官网式证据对话：不使用结构化 JSON schema，不要求模型返回 metrics 字段，"
                "不套文案字数和比例合同。"
            )
        elif generation_task_kind == "video_recognition_script_generation":
            self.append_backend_log(
                "视频识别文案已切换为官网对话框式正文直出：不使用结构化 JSON schema，不要求模型返回 metrics 字段；"
                + (
                    f"超长字数合同由同一模型按 {long_form_segment_count} 个连续剧情片段完整交付；本地只验收和合并，不填字、不截断、不改写。"
                    if segmented_long_delivery
                    else "当前容量由模型单次完成，不启用本地流式截停、补写或压缩。"
                )
            )
        self.after_video_copywriting_chat_task(
            task_id,
            lambda: (
                self.set_video_copywriting_pending_stage(
                    (
                        "正在等待模型回复"
                        if recognition_evidence_chat
                        else
                        "正在等待模型首字返回"
                        if chat_context.get("use_recognition_light_prompt")
                        else "正在等待模型结构化首字返回"
                        if structured_output_enabled
                        else "正在等待模型首字返回"
                    ),
                    f"提示词已拼装并提交{context_label}。",
                    tail_text=(
                        (
                            "模型回复会实时显示；本轮只做证据问答，不生成或覆盖当前文案。"
                            if recognition_evidence_chat
                            else
                            f"模型返回第一个字后会实时显示；超长正文将连续生成 {long_form_segment_count} 个剧情片段并合成一篇完整正文。"
                            if segmented_long_delivery
                            else "模型返回第一个字后会实时显示；当前字数由一次请求完成，不启用本地填充或截断。"
                        )
                        if chat_context.get("use_recognition_light_prompt")
                        else
                        "模型返回 script 字段后会实时展示正文；如果接口长时间不吐字，会自动结束并提示错误。"
                        if structured_output_enabled
                        else "模型返回第一个字后会实时显示；如果接口长时间不吐字，会自动结束并提示错误。"
                    ),
                ),
                self.set_video_copywriting_status(
                    (
                        "正在等待模型回复"
                        if recognition_evidence_chat
                        else
                        "正在等待模型首字返回"
                        if chat_context.get("use_recognition_light_prompt")
                        else "正在等待模型结构化首字返回"
                        if structured_output_enabled
                        else "正在等待模型首字返回"
                    ),
                    "#ffd863",
                ),
            ),
        )
        started = time.time()
        result = ""
        used_model = ""
        last_stream_update = 0.0
        last_stream_chars = 0
        first_stream_at = 0.0
        last_structured_wait_update = 0.0
        last_structured_raw_chars = 0
        self.append_backend_log(
            "证据对话由模型按用户问题直接回答，本地不改写为文案。"
            if recognition_evidence_chat
            else "文案生成由模型按完整剧情与用户字数要求控制，本地不截断正文。"
        )

        def on_stream_delta(_piece, full_text):
            nonlocal last_stream_update, last_stream_chars, first_stream_at, last_structured_wait_update, last_structured_raw_chars
            if self.is_video_copywriting_chat_cancelled(task_id):
                raise RuntimeError("用户已取消当前文案生成。")
            if not first_stream_at:
                first_stream_at = time.time()
                self.append_backend_log(f"文案生成耗时拆分：模型首字耗时 {first_stream_at - started:.2f}s。")
            if structured_output_enabled:
                draft = extract_partial_script_from_generation_json(full_text)
            else:
                draft = strip_incomplete_script_metrics_block(str(full_text or ""))
            if not draft:
                if structured_output_enabled:
                    now = time.time()
                    raw_chars = len(str(full_text or ""))
                    if (
                        structured_script_preview_timeout > 0
                        and first_stream_at
                        and now - first_stream_at > structured_script_preview_timeout
                    ):
                        raise RuntimeError(
                            f"模型已返回结构化内容，但超过 {int(structured_script_preview_timeout)} 秒仍未进入 script 正文字段；"
                            "已停止等待，避免长时间卡在文案生成中。"
                        )
                    if raw_chars > 0 and (
                        now - last_structured_wait_update >= 3.0
                        or raw_chars - last_structured_raw_chars >= 420
                    ):
                        last_structured_wait_update = now
                        last_structured_raw_chars = raw_chars
                        self.after_video_copywriting_chat_task(
                            task_id,
                            lambda raw_chars=raw_chars: self.set_video_copywriting_pending_stage(
                                "模型已开始返回结构化内容",
                                f"已收到约 {raw_chars} 个结构化字符，正在等待 script 正文段进入流式预览。",
                                tail_text="本轮不会用本地正文兜底；模型必须返回 script 正文字段后才展示成稿。",
                            ),
                        )
                return
            draft_chars = self.count_video_copywriting_script_chars(draft)
            draft_rule_chars = self.count_video_copywriting_script_chars_by_generation_rules(
                draft,
                user_text,
                target_info,
            )
            now = time.time()
            if draft_chars < 12:
                return
            if now - last_stream_update < 0.45 and draft_rule_chars - last_stream_chars < 90:
                return
            last_stream_update = now
            last_stream_chars = draft_rule_chars
            self.show_video_copywriting_realtime_draft(
                task_id,
                draft,
                stage_text=(
                    f"正在实时回复，已收到约 {draft_chars} 字"
                    if recognition_evidence_chat
                    else f"正在实时生成文案，按本轮口径约 {draft_rule_chars} 字"
                ),
                detail_text=(
                    "当前回答会持续自动增加。"
                    if recognition_evidence_chat
                    else f"当前显示约 {draft_chars} 字，正文会持续自动增加。"
                ),
            )

        try:
            if recognition_evidence_chat:
                generation_temperature = 0.2
                generation_sampling = {"top_p": 0.9}
            elif single_pass_generation:
                generation_temperature = None
                generation_sampling = {}
            else:
                # A customer-facing full script must use the selected model's
                # own official sampling defaults.  Do not tune its creativity
                # from local length/evidence heuristics and do not pin a seed.
                generation_temperature = None
                generation_sampling = {}
            if generation_sampling:
                try:
                    sampling_bits = []
                    if generation_sampling.get("top_p") is not None:
                        sampling_bits.append(f"top_p={generation_sampling.get('top_p')}")
                    if generation_sampling.get("seed") is not None:
                        sampling_bits.append(f"seed={generation_sampling.get('seed')}")
                    if sampling_bits:
                        self.append_backend_log("文案生成采样稳定参数：" + "，".join(sampling_bits))
                except Exception:
                    pass
            stream_delta_callback = on_stream_delta
            try:
                structured_target_chars = int(target_info.get("target", 0) or 0)
            except (TypeError, ValueError):
                structured_target_chars = 0
            long_single_pass_generation = bool(
                single_pass_generation
                and (structured_target_chars >= 4000 or int(max_tokens or 0) >= 10000)
            )
            if single_pass_generation and not long_single_pass_generation:
                stream_delta_callback = None
                self.append_backend_log(
                    "视频识别短篇整稿使用官方 generateContent 一次完整返回：输出较短，无需建立 SSE 流。"
                )
            elif structured_output_enabled and single_pass_generation:
                self.append_backend_log(
                    "视频识别文案长结构化整稿使用流式保活：聚合/中转长输出需要持续接收数据；仍只接受完整 JSON 和本地硬验收通过的正文。"
                )
            elif chat_context.get("use_recognition_light_prompt"):
                self.append_backend_log(
                    "视频识别文案轻量续聊继续使用单次流式请求：模型增量会实时写入预览，失败或截断均不重发正文。"
                )
            short_gemini_thinking_level = None
            short_gemini_include_thoughts = None
            if (
                single_pass_generation
                and not long_single_pass_generation
                and any("gemini" in str(candidate or "").strip().lower() for candidate in model_candidates[:1])
            ):
                short_gemini_thinking_level = "low"
                short_gemini_include_thoughts = False
                self.append_backend_log(
                    "视频识别短篇单次成稿已自动固定 Gemini low thinking；本轮不返回思考内容。"
                )
            result, used_model = self.run_video_copywriting_model_request_until_complete(
                task_id=task_id,
                stage_label="识别证据对话" if recognition_evidence_chat else "述影式整稿",
                request_complete_draft=lambda: self.call_video_copywriting_chat_with_candidates(
                    ai,
                    messages,
                    model_candidates,
                    task_id,
                    stage_label="识别证据对话" if recognition_evidence_chat else "述影式整稿",
                    temperature=generation_temperature,
                    top_p=generation_sampling.get("top_p"),
                    seed=generation_sampling.get("seed"),
                    max_tokens=max_tokens,
                    # The final request owns its live prompt/output budget;
                    # do not freeze it to the outer estimate above.
                    request_timeout=None,
                    on_stream_delta=stream_delta_callback,
                    retries=0,
                    retry_delays=(),
                    task_kind=generation_task_kind,
                    output_length_contract=None if recognition_evidence_chat else (length_contract.to_dict() if length_contract else None),
                    response_format=structured_response_format,
                    gemini_thinking_level=short_gemini_thinking_level,
                    gemini_include_thoughts=short_gemini_include_thoughts,
                )
            )
            if self.is_video_copywriting_chat_cancelled(task_id):
                return
        except Exception as error:
            elapsed = time.time() - started
            self.append_backend_log(
                "述影式完整请求失败："
                f"模型={','.join(str(item) for item in (model_candidates or [])[:3]) or '未选择'}；"
                f"请求体约 {prompt_chars} 字；{'每片段' if segmented_long_delivery else '单次'}预设安全预算 {max_tokens} tokens；"
                f"实际网关按局部长度合同校准；耗时 {elapsed:.1f}s；"
                f"错误={redact_ai_secret(str(error))[:500]}",
                level="ERROR",
            )
            self.after_video_copywriting_chat_task(
                task_id,
                lambda error=error: self.finish_video_copywriting_chat(
                    task_id,
                    False,
                    "完整识别资料 + 用户提示词请求失败："
                    + redact_ai_secret(str(error))[:360]
                    + f"\n\n请求规模：请求体约 {prompt_chars} 字，"
                    + f"{'每片段' if segmented_long_delivery else '单次'}预设安全预算 {max_tokens} tokens；"
                    + f"实际网关会按局部长度合同校准，超时 {request_timeout}s。",
                    user_text,
                    used_model,
                ),
            )
            return
        elapsed = time.time() - started
        if structured_output_enabled:
            parsed_script, structured_metrics = parse_video_copywriting_generation_payload(result)
            if not parsed_script:
                self.append_backend_log(
                    "模型本次没有返回符合合同的结构化正文；已停止交付，不展示原始 JSON，不补写、不清洗、不二次请求。",
                    level="ERROR",
                )
                self.after_video_copywriting_chat_task(
                    task_id,
                    lambda: self.finish_video_copywriting_chat(
                        task_id,
                        False,
                        "模型本次没有返回符合合同的结构化正文。",
                        user_text,
                        used_model,
                    ),
                )
                return
            else:
                result = parsed_script
                chat_context.pop("model_fact_sources", None)
                model_metrics = merge_script_metrics(structured_metrics)
                self.append_backend_log(
                    "文案结构化响应解析完成：正文取自 script 字段。"
                )
        else:
            result, model_metrics = split_script_metrics_block(str(result or ""))
            model_metrics = merge_script_metrics(model_metrics)
            parsed_script, structured_metrics = parse_video_copywriting_generation_payload(result)
            if parsed_script:
                result = parsed_script
                chat_context.pop("model_fact_sources", None)
                model_metrics = merge_script_metrics(model_metrics, structured_metrics)
                self.append_backend_log(
                    "文案非结构化通道收到 JSON 外壳，已只取 script 正文。"
                )
        if single_pass_generation:
            model_metrics = {}
        first_model_draft = str(result or "")
        chat_context["agent_ai_metrics"] = model_metrics
        if result and not first_stream_at:
            self.append_backend_log(f"文案生成耗时拆分：非流式完整返回耗时 {elapsed:.2f}s。")
        if not result:
            self.after_video_copywriting_chat_task(
                task_id,
                lambda: self.finish_video_copywriting_chat(task_id, False, "模型本次没有返回可展示正文。", user_text, used_model),
            )
            return
        if single_pass_generation:
            validation_summary = ""
            try:
                result = self.clean_video_copywriting_model_output_boundary(result)
            except Exception:
                result = str(result or "").strip()
            first_model_draft = str(result or "")
            project_evidence_path = (
                chat_context.get("project_evidence_path")
                or chat_context.get("project_manifest_path")
                or getattr(self, "video_copywriting_project_evidence_path", "")
                or ""
            )
            contract_eval = self.evaluate_video_copywriting_structured_contract_candidate(
                result,
                fact_sources=None,
                user_text=user_text,
                target_info=target_info,
                project_evidence_path=project_evidence_path,
            )
            chars = int(contract_eval.get("chars") or 0)
            validation_issues = list(contract_eval.get("issues") or [])
            fact_source_validation = contract_eval.get("fact_source_validation") or {}
            chat_context["model_structured_contract_validation"] = dict(contract_eval)
            if fact_source_validation:
                chat_context["model_fact_source_validation"] = fact_source_validation
            if validation_issues:
                validation_summary = "；".join(validation_issues)
                chat_context["local_deterministic_validation_issues"] = list(validation_issues)
                recorded_deviations = [
                    str(item or "").strip()
                    for item in (chat_context.get("commercial_delivery_recorded_deviations") or [])
                    if str(item or "").strip()
                ]
                recorded_deviations.extend(str(item or "").strip() for item in validation_issues if str(item or "").strip())
                chat_context["commercial_delivery_recorded_deviations"] = list(dict.fromkeys(recorded_deviations))[:20]
                self.append_backend_log(
                    "视频识别文案本地确定性验收记录到偏差：" + validation_summary
                    + " 正文保持写作模型首次返回；不二次请求、不本地修复、不拦截交付。",
                    level="WARN",
                )
            self.append_backend_log(
                "视频识别文案正文只采用当前写作模型的整稿返回；本地仅清理代码围栏并执行确定性硬验收，"
                "不执行机械创作规则、本地补写或替代交付。"
            )
        else:
            result, chars, validation_summary = self.prepare_video_copywriting_full_generation_result_for_validation(
                result,
                user_text=user_text,
                target_info=target_info,
                chat_context=chat_context,
            )
        if validation_summary:
            self.append_backend_log(
                "文案首稿验收提示：" + validation_summary + "。不本地修改或重新生成正文。",
                level="WARN",
            )
        self.append_backend_log(
            f"文案生成耗时拆分：生成阶段 {elapsed:.2f}s，总耗时 {time.time() - overall_started:.2f}s，"
            f"按本轮口径正文约 {chars} 字。"
        )
        try:
            result, used_model = self.finalize_video_copywriting_long_generation_result(
                task_id,
                result,
                user_text=user_text,
                used_model=used_model,
                target_info=target_info,
                chat_context=chat_context,
            )
        except Exception as error:
            if self.is_video_copywriting_chat_cancelled(task_id):
                return
            self.append_backend_log(
                f"文案终稿外壳整理失败，保留模型原稿：{redact_ai_secret(str(error))[:240]}",
                level="WARN",
            )
        if single_pass_generation:
            result = first_model_draft
            trailing_metrics = {}
        else:
            result, trailing_metrics = split_script_metrics_block(result)
        model_metrics = merge_script_metrics(model_metrics, trailing_metrics)
        if single_pass_generation:
            model_metrics = {}
        chat_context["agent_ai_metrics"] = model_metrics
        chat_context["skip_video_copywriting_post_generation_ai_review"] = bool(model_metrics)
        inline_review = self.build_video_copywriting_inline_audit_review(model_metrics, chars=chars)
        chat_context["video_recognition_script_quality_review"] = inline_review
        inline_quality_payload = {
            "text": result,
            "metrics": dict(model_metrics or {}),
            "ai_metrics": dict(model_metrics or {}),
            "quality_review": inline_review,
            "source": "inline_generation_metrics" if model_metrics else "plain_text_generation",
            "ratio_metrics_required": bool(model_metrics),
        }
        for key in (
            "increment_ratio",
            "dialogue_ratio",
            "source_dialogue_ratio",
            "similarity_percent",
            "word_count",
            "effective_word_count",
            "body_word_count",
        ):
            if model_metrics.get(key) is not None:
                inline_quality_payload[key] = model_metrics.get(key)
        chat_context["agent_quality_payload"] = inline_quality_payload
        self.video_copywriting_last_script_quality_review = dict(inline_review)
        if model_metrics:
            self.append_backend_log(
                "文案首稿携带模型自检指标："
                f"增量={model_metrics.get('increment_ratio', '--')}%，"
                f"对白={model_metrics.get('dialogue_ratio', '--')}%，"
                f"相似度={model_metrics.get('similarity_percent', '--')}%，"
                f"level={inline_review.get('level', 'pass')}。"
            )
        else:
            self.append_backend_log(
                "本轮正文直出不要求携带隐藏指标；成稿后只做本地确定性验收，不改正文、不补写。",
                level="INFO",
            )
        humanization_review = None
        if single_pass_generation:
            self.append_backend_log(
                "视频识别文案采用模型整稿合同输出：本地确定性验收只记录硬结果，"
                "不做本地补写、不拦截已通过合同的模型原稿、不替换为本地正文。"
            )
        elif chat_context.get("skip_video_copywriting_post_generation_ai_review"):
            try:
                result, used_model, humanization_review = self.run_video_copywriting_humanization_review_pass(
                    task_id,
                    result,
                    user_text=user_text,
                    chat_context=chat_context,
                    model_candidates=model_candidates,
                    used_model=used_model,
                    max_repair_rounds=1,
                )
            except Exception as error:
                if self.is_video_copywriting_chat_cancelled(task_id):
                    return
                self.append_backend_log(
                    "AI味审查或定点修正异常，已保留首稿并继续硬指标验收："
                    + redact_ai_secret(str(error))[:260],
                    level="WARN",
                )
        else:
            self.append_backend_log(
                "首稿未带结构化质检字段，AI味审查不再阻塞当前文案整理；继续执行统一硬指标质检。",
                level="WARN",
            )
        dialogue_contract_required = self.is_video_recognition_dialogue_audit_required(
            user_text=user_text,
            target_info=target_info,
            chat_context=chat_context,
        )
        increment_contract_required = self.is_video_recognition_increment_audit_required(
            user_text=user_text,
            target_info=target_info,
            chat_context=chat_context,
        )
        semantic_metric_keys = _VIDEO_RECOGNITION_SEMANTIC_METRIC_KEYS
        try:
            review = self.run_video_recognition_script_quality_review(
                result,
                user_text=user_text,
                target_info=target_info,
                chat_context=chat_context,
                model_candidates=model_candidates,
                used_model=used_model,
                task_id=task_id,
            )
            if not isinstance(review, dict) or not review:
                raise RuntimeError("video recognition increment audit returned no verifiable result")
            if single_pass_generation:
                result = first_model_draft
            audited_metrics = merge_script_metrics(review)
            review_source = str(review.get("source") or "").strip()
            local_deterministic_review = review_source == "local_deterministic_validation"
            local_word_count_review = review_source == "local_word_count_only"
            local_nonsemantic_review = local_deterministic_review or local_word_count_review
            review_passed = bool(
                review.get("pass") is True
                and str(review.get("level") or "").strip().lower() != "fail"
                and review.get("ok") is not False
            )
            if single_pass_generation:
                # The writer's inline self-report is never accepted as the final
                # metric source. Keep local word counts, then overlay only the
                # enabled audit metrics. The default local validator has no
                # semantic-model metrics.
                model_metrics = merge_script_metrics(
                    {
                        "word_count": chars,
                        "effective_word_count": chars,
                        "body_word_count": chars,
                    },
                    audited_metrics,
                )
            else:
                model_metrics = merge_script_metrics(model_metrics, audited_metrics)
            if not local_nonsemantic_review:
                self.validate_video_recognition_semantic_metrics_contract(
                    audited_metrics,
                    dialogue_required=dialogue_contract_required,
                    increment_required=increment_contract_required,
                )
            chat_context["video_recognition_script_quality_review"] = dict(review)
            chat_context["agent_ai_metrics"] = dict(model_metrics)
            audit_payload = dict(chat_context.get("agent_quality_payload") or {})
            for key in semantic_metric_keys:
                audit_payload.pop(key, None)
            audit_payload.update(
                {
                    "text": result,
                    "quality_review": dict(review),
                    "metrics": dict(model_metrics),
                    "ai_metrics": dict(model_metrics),
                    "source": (
                        "post_generation_local_word_count_only"
                        if local_word_count_review
                        else
                        "post_generation_local_deterministic_validation"
                        if local_deterministic_review
                        else "post_generation_read_only_metrics_audit"
                    ),
                    "metricsAuditComplete": True,
                    "metrics_audit_complete": True,
                    "metricsAuditReadOnly": True,
                    "metrics_audit_read_only": True,
                    "metricsAuditCallCount": 0 if local_nonsemantic_review else 1,
                    "metrics_audit_call_count": 0 if local_nonsemantic_review else 1,
                    "qualityReviewAvailable": True,
                    "quality_review_available": True,
                    "qualityReviewPassed": review_passed,
                    "quality_review_passed": review_passed,
                }
            )
            for key in semantic_metric_keys:
                if model_metrics.get(key) is not None:
                    audit_payload[key] = model_metrics[key]
            chat_context["agent_quality_payload"] = audit_payload
            chat_context["metricsAuditComplete"] = True
            chat_context["metrics_audit_complete"] = True
            chat_context["metricsAuditReadOnly"] = True
            chat_context["metrics_audit_read_only"] = True
            chat_context["metricsAuditCallCount"] = 0 if local_nonsemantic_review else 1
            chat_context["metrics_audit_call_count"] = 0 if local_nonsemantic_review else 1
            chat_context["qualityReviewAvailable"] = True
            chat_context["quality_review_available"] = True
            chat_context["qualityReviewPassed"] = review_passed
            chat_context["quality_review_passed"] = review_passed
            self.video_copywriting_active_chat_context = dict(chat_context)
            self.video_copywriting_last_script_quality_review = dict(review)
            if single_pass_generation:
                review_issues = self.collect_video_recognition_script_quality_review_hard_issues(
                    review,
                    user_text=user_text,
                )
                if review_issues:
                    recorded_deviations = [
                        str(item or "").strip()
                        for item in (chat_context.get("commercial_delivery_recorded_deviations") or [])
                        if str(item or "").strip()
                    ]
                    recorded_deviations.extend(
                        str(item or "").strip()
                        for item in review_issues[:12]
                        if str(item or "").strip()
                    )
                    chat_context["commercial_delivery_recorded_deviations"] = list(
                        dict.fromkeys(recorded_deviations)
                    )[:20]
                    if local_deterministic_review:
                        chat_context["commercial_delivery_failed"] = True
                        chat_context["commercial_delivery_failure_reasons"] = list(
                            dict.fromkeys(review_issues)
                        )[:12]
                    self.video_copywriting_active_chat_context = dict(chat_context)
                    issue_prefix = (
                        "视频识别文案本地确定性验收记录到问题："
                        if local_deterministic_review
                        else "视频识别文案独立评审记录到问题："
                    )
                    self.append_backend_log(
                        issue_prefix
                        + "；".join(review_issues[:6])
                        + (
                            " 本地只记录硬结果，不重写、不补写、不拦截模型首次正文。"
                            if local_deterministic_review
                            else " 本地只记录评审结果，不重写、不补写、不拦截原稿。"
                        ),
                        level="WARN",
                    )
        except Exception as error:
            if self.is_video_copywriting_chat_cancelled(task_id):
                return
            failure = redact_ai_secret(str(error))[:600]
            if single_pass_generation:
                self.append_backend_log(
                    f"视频识别文案非阻塞质量记录未完成，已按字数口径继续交付模型原稿：{failure}",
                    level="WARN",
                )
            else:
                self.append_backend_log(f"Video copywriting increment audit failed: {failure}", level="ERROR")
            audit_payload = dict(chat_context.get("agent_quality_payload") or {})
            for key in semantic_metric_keys:
                audit_payload.pop(key, None)
            if single_pass_generation:
                result = first_model_draft
                model_metrics = merge_script_metrics(
                    {
                        "word_count": chars,
                        "effective_word_count": chars,
                        "body_word_count": chars,
                    }
                )
                chat_context["agent_ai_metrics"] = dict(model_metrics)
                chat_context["video_recognition_script_quality_review"] = {
                    "ok": True,
                    "pass": True,
                    "level": "pass",
                    "source": "local_word_count_only_recovery",
                    "reason": "仅统计字数；非必要质量记录异常已转为警告",
                    "metrics": dict(model_metrics),
                }
                audit_payload["metrics"] = dict(model_metrics)
                audit_payload["ai_metrics"] = dict(model_metrics)
            audit_payload.update(
                {
                    "text": result,
                    "source": (
                        "post_generation_local_word_count_only_recovery"
                        if single_pass_generation
                        else "post_generation_read_only_metrics_audit_failed"
                    ),
                    "metricsAuditComplete": True if single_pass_generation else False,
                    "metrics_audit_complete": True if single_pass_generation else False,
                    "metricsAuditReadOnly": True,
                    "metrics_audit_read_only": True,
                    "metricsAuditCallCount": 0 if single_pass_generation else 1,
                    "metrics_audit_call_count": 0 if single_pass_generation else 1,
                    "qualityReviewAvailable": True if single_pass_generation else False,
                    "quality_review_available": True if single_pass_generation else False,
                    "qualityReviewPassed": True if single_pass_generation else False,
                    "quality_review_passed": True if single_pass_generation else False,
                }
            )
            if not single_pass_generation:
                audit_payload["metricsAuditError"] = failure
                audit_payload["metrics_audit_error"] = failure
            chat_context["agent_quality_payload"] = audit_payload
            chat_context["metricsAuditComplete"] = True if single_pass_generation else False
            chat_context["metrics_audit_complete"] = True if single_pass_generation else False
            chat_context["metricsAuditReadOnly"] = True
            chat_context["metrics_audit_read_only"] = True
            chat_context["metricsAuditCallCount"] = 0 if single_pass_generation else 1
            chat_context["metrics_audit_call_count"] = 0 if single_pass_generation else 1
            chat_context["qualityReviewAvailable"] = True if single_pass_generation else False
            chat_context["quality_review_available"] = True if single_pass_generation else False
            chat_context["qualityReviewPassed"] = True if single_pass_generation else False
            chat_context["quality_review_passed"] = True if single_pass_generation else False
            self.video_copywriting_active_chat_context = dict(chat_context)
            if single_pass_generation:
                self.video_copywriting_last_script_quality_review = dict(
                    chat_context["video_recognition_script_quality_review"]
                )
                self.video_copywriting_active_chat_context = dict(chat_context)
                self.append_backend_log(
                    "视频识别文案只保留字数验收结果；模型首次正文仍原样交付，"
                    "不会重试语义统计、重写正文或改走其他路线。",
                    level="WARN",
                )
            else:
                if str(chat_context.get("generation_task_kind") or "").strip() == "video_recognition_script_generation":
                    self.video_copywriting_last_script_quality_review = {}
                    chat_context["commercial_delivery_failed"] = True
                    chat_context["commercial_delivery_failure_reasons"] = [
                        "独立质量评审未取得可靠结果：" + failure
                    ]
                    self.video_copywriting_active_chat_context = dict(chat_context)
                    self.after_video_copywriting_chat_task(
                        task_id,
                        lambda failure=failure: self.finish_video_copywriting_chat(
                            task_id,
                            False,
                            "独立质量评审未取得可靠结果：" + failure,
                            user_text,
                            used_model,
                        ),
                    )
                    return
                self.after_video_copywriting_chat_task(
                    task_id,
                    lambda failure=failure, draft=result: self.finish_video_copywriting_chat_with_best_available_draft(
                        task_id,
                        draft,
                        failure,
                        user_text=user_text,
                        used_model=used_model,
                        warning_code="video_copywriting_increment_audit_failed",
                    ),
                )
                return
        if not single_pass_generation:
            try:
                result, used_model, _quality_payload, _quality_report = self.run_video_copywriting_agent_quality_gate(
                    task_id,
                    result,
                    user_text=user_text,
                    target_info=target_info,
                    chat_context=chat_context,
                    model_candidates=model_candidates,
                    used_model=used_model,
                    max_repair_rounds=2,
                )
                if _quality_report is None or not _quality_report.passed:
                    failed_codes = ", ".join(
                        dict.fromkeys(
                            str(issue.code)
                            for issue in (_quality_report.issues if _quality_report is not None else [])
                            if str(getattr(issue, "code", "")).strip()
                        )
                    )
                    raise RuntimeError(
                        "video copywriting failed the increment and delivery quality gate"
                        + (f": {failed_codes}" if failed_codes else "")
                    )
                model_metrics = merge_script_metrics(
                    model_metrics,
                    chat_context.get("agent_ai_metrics"),
                    _quality_payload,
                )
                chat_context["agent_ai_metrics"] = dict(model_metrics)
            except Exception as error:
                if self.is_video_copywriting_chat_cancelled(task_id):
                    return
                failure = redact_ai_secret(str(error))[:600]
                self.append_backend_log(f"视频文案统一质检失败：{failure}", level="ERROR")
                if str(chat_context.get("generation_task_kind") or "").strip() == "video_recognition_script_generation":
                    chat_context["commercial_delivery_failed"] = True
                    chat_context["commercial_delivery_failure_reasons"] = [
                        "视频文案统一质检失败：" + failure
                    ]
                    self.video_copywriting_active_chat_context = dict(chat_context)
                    self.after_video_copywriting_chat_task(
                        task_id,
                        lambda failure=failure: self.finish_video_copywriting_chat(
                            task_id,
                            False,
                            "视频文案统一质检失败：" + failure,
                            user_text,
                            used_model,
                        ),
                    )
                    return
                self.after_video_copywriting_chat_task(
                    task_id,
                    lambda failure=failure, draft=result: self.finish_video_copywriting_chat_with_best_available_draft(
                        task_id,
                        draft,
                        failure,
                        user_text=user_text,
                        used_model=used_model,
                        warning_code="video_copywriting_quality_gate_failed",
                    ),
                )
                return
        try:
            chars = self.count_video_copywriting_script_chars_by_generation_rules(
                result,
                user_text=user_text,
                target_info=target_info,
            )
        except Exception:
            chars = self.count_video_copywriting_script_chars(result)
        if single_pass_generation:
            result = first_model_draft
        model_metrics = merge_script_metrics(
            model_metrics,
            chat_context.get("agent_ai_metrics"),
            chat_context.get("agent_quality_payload"),
            {
                "word_count": chars,
                "effective_word_count": chars,
                "body_word_count": chars,
            },
        )
        chat_context["agent_ai_metrics"] = dict(model_metrics)
        quality_payload = dict(chat_context.get("agent_quality_payload") or {})
        quality_payload["text"] = result
        quality_payload["metrics"] = dict(model_metrics)
        quality_payload["ai_metrics"] = dict(model_metrics)
        for key in (
            "increment_ratio",
            "dialogue_ratio",
            "source_dialogue_ratio",
            "similarity_percent",
            "word_count",
            "effective_word_count",
            "body_word_count",
        ):
            if model_metrics.get(key) is not None:
                quality_payload[key] = model_metrics.get(key)
        chat_context["agent_quality_payload"] = quality_payload
        active_long_form_context = getattr(self, "video_copywriting_active_chat_context", {})
        active_long_form_context = active_long_form_context if isinstance(active_long_form_context, dict) else {}
        for long_form_key in (
            "long_form_delivery_checkpoint",
            "long_form_pending_publish_signature",
        ):
            if long_form_key in active_long_form_context:
                chat_context[long_form_key] = active_long_form_context[long_form_key]
        pending_publish_signature = str(
            getattr(self, "video_copywriting_long_form_pending_publish_signature", "") or ""
        ).strip()
        if pending_publish_signature:
            chat_context["long_form_pending_publish_signature"] = pending_publish_signature
        self.video_copywriting_active_chat_context = dict(chat_context)
        if single_pass_generation and chat_context.get("commercial_delivery_failed"):
            failure_reasons = [
                str(item or "").strip()
                for item in (chat_context.get("commercial_delivery_failure_reasons") or [])
                if str(item or "").strip()
            ]
            failure_message = "；".join(failure_reasons[:6]) or "本地确定性硬验收未通过。"
            self.append_backend_log(
                "述影式长文生成未交付：本地确定性硬验收未通过；"
                + failure_message,
                level="ERROR",
            )
            self.after_video_copywriting_chat_task(
                task_id,
                lambda failure_message=failure_message: self.finish_video_copywriting_chat(
                    task_id,
                    False,
                    "本地确定性硬验收未通过：" + failure_message,
                    user_text,
                    used_model,
                ),
            )
            return
        self.append_backend_log(
            f"述影式长文生成完成：模型 {used_model or '当前模型'}，总耗时 "
            f"{time.time() - overall_started:.1f}s，按本轮口径正文约 {chars} 字；"
            "正文为当前模型整稿返回，本地确定性验收结果已记录且未改动正文。"
        )
        self.after_video_copywriting_chat_task(
            task_id,
            lambda result=result, used_model=used_model: (
                self.set_video_copywriting_streaming_reply(result),
                self.finish_video_copywriting_chat(task_id, True, result, user_text, used_model),
            ),
        )

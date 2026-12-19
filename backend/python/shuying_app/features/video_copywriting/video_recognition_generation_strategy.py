# -*- coding: utf-8 -*-
"""Generation strategy isolated to the video-recognition copywriting flow.

This layer does not rewrite, trim, or repair model output. It only shapes the
single model request for the video-recognition component so it no longer shares
delivery heuristics with selected/wash copywriting flows.
"""

from __future__ import annotations

import json
import math
import re

from shuying_app.features.copywriting_increment_contract import build_increment_counting_contract
from shuying_app.features.copywriting_sampling import (
    new_copywriting_request_sampling,
    resolve_copywriting_temperature,
)
from shuying_app.features.video_copywriting.source_identity import (
    build_video_recognition_source_identity_confirmation_messages,
    build_video_recognition_source_identity_response_format,
    merge_video_copywriting_source_identity_confirmation,
    parse_video_recognition_source_identity_confirmation_response,
)
from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
)


VIDEO_RECOGNITION_SCRIPT_TASK_KIND = "video_recognition_script_generation"
VIDEO_RECOGNITION_SOURCE_IDENTITY_TASK_KIND = "video_recognition_source_identity"


class VideoRecognitionGenerationStrategyMixin:
    @staticmethod
    def normalize_video_recognition_generation_target_info(target_info=None):
        info = dict(target_info or {}) if isinstance(target_info, dict) else {}
        contract = build_output_length_contract(
            target_info=info,
            task_kind=VIDEO_RECOGNITION_SCRIPT_TASK_KIND,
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

    def get_video_recognition_script_task_kind(self):
        return VIDEO_RECOGNITION_SCRIPT_TASK_KIND

    def get_video_recognition_source_identity_task_kind(self):
        return VIDEO_RECOGNITION_SOURCE_IDENTITY_TASK_KIND

    @staticmethod
    def _video_recognition_source_identity_response_schema(response_format=None):
        response = response_format if isinstance(response_format, dict) else {}
        json_schema = response.get("json_schema") if isinstance(response.get("json_schema"), dict) else {}
        schema = json_schema.get("schema") if isinstance(json_schema.get("schema"), dict) else {}
        return schema

    @staticmethod
    def _video_recognition_source_identity_schema_array_limit(schema):
        """Read an array capacity from the response contract, not a token tier."""

        item_schema = schema if isinstance(schema, dict) else {}
        try:
            maximum = int(item_schema.get("maxItems") or 0)
        except (TypeError, ValueError):
            maximum = 0
        if maximum > 0:
            return maximum
        description = str(item_schema.get("description") or "")
        match = re.search(r"(?:最多|至多|不超过)\s*(\d+)", description)
        if not match:
            return 0
        try:
            return max(int(match.group(1)), 0)
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def _video_recognition_source_identity_schema_default_value(schema):
        """Build the largest declared primitive only when the schema declares one."""

        item_schema = schema if isinstance(schema, dict) else {}
        enum_values = item_schema.get("enum")
        if isinstance(enum_values, (list, tuple)) and enum_values:
            return max(
                enum_values,
                key=lambda value: len(json.dumps(value, ensure_ascii=False, separators=(",", ":"))),
            )
        if "const" in item_schema:
            return item_schema.get("const")
        kind = str(item_schema.get("type") or "").strip().lower()
        if kind == "boolean":
            return True
        if kind in {"integer", "number"}:
            maximum = item_schema.get("maximum")
            return maximum if isinstance(maximum, (int, float)) else 0
        if kind == "string":
            try:
                maximum = int(item_schema.get("maxLength") or 0)
            except (TypeError, ValueError):
                maximum = 0
            return "文" * maximum if maximum > 0 else ""
        if kind == "array":
            limit = VideoRecognitionGenerationStrategyMixin._video_recognition_source_identity_schema_array_limit(
                item_schema
            )
            item = item_schema.get("items") if isinstance(item_schema.get("items"), dict) else {}
            return [
                VideoRecognitionGenerationStrategyMixin._video_recognition_source_identity_schema_default_value(item)
                for _index in range(limit)
            ]
        if kind == "object":
            properties = item_schema.get("properties") if isinstance(item_schema.get("properties"), dict) else {}
            return {
                str(key): VideoRecognitionGenerationStrategyMixin._video_recognition_source_identity_schema_default_value(value)
                for key, value in properties.items()
                if isinstance(value, dict)
            }
        return ""

    @staticmethod
    def _video_recognition_source_identity_material_lines(value):
        """Keep evidence values tied to the request while letting the parser cap them."""

        return [
            line.strip()
            for line in re.split(r"[\r\n]+", str(value or ""))
            if line and line.strip()
        ]

    def build_video_recognition_source_identity_compact_result_contract(
        self,
        *,
        response_format=None,
        user_text="",
        chat_context=None,
        recognized_text="",
        messages=None,
    ):
        """Build the largest currently accepted compact JSON result.

        The transcript is input context, not an output-length target.  Instead
        of turning a longer recognition transcript into an arbitrary larger
        completion ceiling, feed its currently available evidence points
        through the same parser that accepts the model result.  This makes the
        budget react to the live schema and usable task material while keeping
        the utility response compact.
        """

        response = response_format if isinstance(response_format, dict) else {}
        schema = self._video_recognition_source_identity_response_schema(response)
        properties = schema.get("properties") if isinstance(schema.get("properties"), dict) else {}
        context = chat_context if isinstance(chat_context, dict) else {}
        local_identity = context.get("source_identity") if isinstance(context.get("source_identity"), dict) else {}

        title_candidates = (
            local_identity.get("title"),
            local_identity.get("confirmed_title"),
            context.get("movie_name"),
            context.get("source_title"),
        )
        title = max((str(value or "").strip() for value in title_candidates), key=len, default="")
        episode_candidates = (
            local_identity.get("episode_label"),
            context.get("episode_label"),
            context.get("source_episode_label"),
        )
        episode_label = max((str(value or "").strip() for value in episode_candidates), key=len, default="")
        evidence = [
            str(value or "").strip()
            for value in (local_identity.get("evidence_sources") or [])
            if str(value or "").strip()
        ]
        evidence.extend(self._video_recognition_source_identity_material_lines(recognized_text))
        if not evidence:
            evidence.extend(self._video_recognition_source_identity_material_lines(user_text))
        if not evidence:
            for message in messages or []:
                if isinstance(message, dict) and str(message.get("role") or "").strip().lower() == "user":
                    evidence.extend(self._video_recognition_source_identity_material_lines(message.get("content")))
        evidence_schema = properties.get("evidence") if isinstance(properties.get("evidence"), dict) else {}
        evidence_limit = self._video_recognition_source_identity_schema_array_limit(evidence_schema)
        if evidence_limit > 0:
            evidence = evidence[:evidence_limit]

        normalized = parse_video_recognition_source_identity_confirmation_response(
            json.dumps(
                {
                    "identity_confirmed": True,
                    "title": title,
                    "media_type": str(local_identity.get("media_type") or context.get("media_type") or "unknown_media"),
                    "episode_label": episode_label,
                    "confidence": 100,
                    "can_use_world_knowledge": False,
                    "evidence": evidence,
                    "reason": str(local_identity.get("reason") or user_text or "").strip(),
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        current_values = {
            "identity_confirmed": bool(normalized.get("identity_confirmed")),
            "title": str(normalized.get("title") or ""),
            "media_type": str(normalized.get("media_type") or "unknown"),
            "episode_label": str(normalized.get("episode_label") or ""),
            "confidence": int(normalized.get("model_confidence_percent") or 0),
            "can_use_world_knowledge": bool(normalized.get("can_use_world_knowledge")),
            "evidence": list(normalized.get("evidence_sources") or []),
            "reason": str(normalized.get("reason") or ""),
        }
        compact_result = {}
        for key, property_schema in properties.items():
            if not isinstance(property_schema, dict):
                continue
            field_name = str(key)
            if field_name in current_values:
                compact_result[field_name] = current_values[field_name]
            else:
                compact_result[field_name] = self._video_recognition_source_identity_schema_default_value(
                    property_schema
                )
        return json.dumps(compact_result, ensure_ascii=False, separators=(",", ":"))

    def get_video_recognition_source_identity_max_output_chars(self, **kwargs):
        compact_result = self.build_video_recognition_source_identity_compact_result_contract(**kwargs)
        return len(compact_result)

    def plan_video_recognition_source_identity_output_tokens(
        self,
        *,
        model_candidates=None,
        response_format=None,
        user_text="",
        chat_context=None,
        recognized_text="",
        messages=None,
    ):
        """Use the shared cross-model estimator for this request's JSON contract."""

        model_text = self.get_video_recognition_script_model_text(model_candidates)
        return estimate_visible_text_output_token_budget(
            self.get_video_recognition_source_identity_max_output_chars(
                response_format=response_format,
                user_text=user_text,
                chat_context=chat_context,
                recognized_text=recognized_text,
                messages=messages,
            ),
            model_text,
            task_kind=VIDEO_RECOGNITION_SOURCE_IDENTITY_TASK_KIND,
        )

    def confirm_video_recognition_source_identity(
        self,
        ai,
        model_candidates=None,
        task_id=None,
        user_text="",
        chat_context=None,
        recognized_text="",
    ):
        context = chat_context if isinstance(chat_context, dict) else {}
        local_identity = context.get("source_identity") if isinstance(context.get("source_identity"), dict) else {}
        task_kind = self.get_video_recognition_source_identity_task_kind()
        unconfirmed = {
            "model_checked": True,
            "identity_confirmed": False,
            "title": "",
            "media_type": "unknown",
            "episode_label": "",
            "confidence": 0.0,
            "confidence_label": "低",
            "can_use_world_knowledge": False,
            "evidence_sources": [],
            "reason": "片源身份未准确确认。",
            "source": "model_confirmation",
        }
        if not model_candidates:
            return merge_video_copywriting_source_identity_confirmation(local_identity, unconfirmed)
        messages = build_video_recognition_source_identity_confirmation_messages(
            user_text=user_text,
            chat_context=context,
            evidence_text=recognized_text,
            local_identity=local_identity,
        )
        response_format = build_video_recognition_source_identity_response_format()
        max_tokens = self.plan_video_recognition_source_identity_output_tokens(
            model_candidates=model_candidates,
            response_format=response_format,
            user_text=user_text,
            chat_context=context,
            recognized_text=recognized_text,
            messages=messages,
        )
        try:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log("片源身份确认：正在调用当前选中的大模型做准确确认，不使用本地片名兜底。")
            result, used_model = self.call_video_copywriting_chat_with_candidates(
                ai,
                messages,
                list(model_candidates or [])[:1],
                task_id,
                stage_label="片源身份确认",
                max_tokens=max_tokens,
                retries=0,
                retry_delays=(),
                task_kind=task_kind,
                response_format=response_format,
            )
            confirmation = parse_video_recognition_source_identity_confirmation_response(result)
            merged = merge_video_copywriting_source_identity_confirmation(local_identity, confirmation)
            if hasattr(self, "append_backend_log"):
                if merged.get("identity_confirmed"):
                    self.append_backend_log(
                        f"片源身份确认：模型 {used_model or '当前模型'} 已确认《{merged.get('title')}》，正式写作将只把片名当理解坐标。"
                    )
                else:
                    reason = str(merged.get("reason") or "证据不足").strip()
                    self.append_backend_log(
                        f"片源身份确认：模型未准确确认片名，正式写作禁止使用文件名/疑似片名扩写；原因：{reason[:120]}",
                        level="WARN",
                    )
            return merged
        except Exception as error:
            reason = f"片源身份确认模型调用失败，已按未确认片源继续：{str(error)[:180]}"
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(reason, level="WARN")
            unconfirmed["reason"] = "身份确认模型调用失败；不得使用本地候选片名或文件名扩写。"
            return merge_video_copywriting_source_identity_confirmation(local_identity, unconfirmed)

    def is_video_recognition_script_dialogue_opening_requested(self, user_text=""):
        text = re.sub(r"\s+", "", str(user_text or ""))
        if not text:
            return False
        opening_terms = r"(开头|开场|第一行|开篇|开局|前面|片头)"
        dialogue_terms = r"(对白|台词|原声|原片|角色说|爆款对白|高光对白|热门对白)"
        return bool(
            re.search(opening_terms + r".{0,36}" + dialogue_terms, text)
            or re.search(dialogue_terms + r".{0,36}" + opening_terms, text)
        )

    def get_video_recognition_script_count_profile(self, user_text="", target_info=None):
        try:
            profile = self.get_video_copywriting_generation_count_profile(user_text, target_info)
        except Exception:
            profile = {}
        if not isinstance(profile, dict):
            profile = {}
        info = self.normalize_video_recognition_generation_target_info(target_info)
        ratio_contract = info.get("ratio_contract") if isinstance(info.get("ratio_contract"), dict) else {}

        def inherited_ratio_label(name):
            item = ratio_contract.get(name) if isinstance(ratio_contract, dict) else {}
            if not isinstance(item, dict):
                return ""
            label = str(item.get("label") or "").strip()
            if label:
                return label
            try:
                low = float(item.get("min", 0.0) or 0.0)
                high = float(item.get("max", low) or low)
            except (TypeError, ValueError):
                return ""
            if abs(low - high) <= 0.0001:
                return f"{low:g}%"
            return f"{min(low, high):g}%-{max(low, high):g}%"

        increment_label = inherited_ratio_label("increment_ratio")
        if increment_label and not str(profile.get("increment_ratio") or "").strip():
            profile["increment_ratio"] = increment_label
            profile["increment_requested"] = True
        dialogue_label = inherited_ratio_label("dialogue_ratio")
        if dialogue_label and not str(profile.get("dialogue_ratio") or "").strip():
            profile["dialogue_ratio"] = dialogue_label
            profile["dialogue_requested"] = True
        return profile

    def get_video_recognition_script_dynamic_plan(self, user_text="", target_info=None):
        profile = self.get_video_recognition_script_count_profile(user_text, target_info)
        try:
            plan = self.build_video_copywriting_dynamic_budget_plan(
                profile,
                user_text=user_text,
                target_count=target_info,
            )
        except Exception:
            plan = {}
        return plan if isinstance(plan, dict) else {}

    def get_video_recognition_script_dialogue_budget(self, user_text="", target_info=None):
        profile = self.get_video_recognition_script_count_profile(user_text, target_info)
        if not profile.get("dialogue_ratio"):
            return {}
        plan = self.get_video_recognition_script_dynamic_plan(user_text, target_info)
        try:
            budget = self.build_video_copywriting_dialogue_budget_values(plan, profile)
        except Exception:
            budget = {}
        return budget if isinstance(budget, dict) else {}

    def build_video_recognition_script_story_budget_lines(
        self,
        target_min=0,
        target_max=0,
        target_value=0,
        family="generic",
        count_sensitive=False,
    ):
        _ = (target_min, target_max, target_value)
        if family == "gpt" and count_sensitive:
            model_hint = "GPT 可把用户字数当作容量参考；以完整、清晰的有证据支撑的故事为先，自然收束。"
        elif family == "gpt":
            model_hint = "GPT 可参考用户字数组织篇幅；故事完整后自然收束，不为数字改写正文。"
        elif family == "gemini":
            model_hint = "Gemini 容易在思考里绕远，正文只保留可直接配画面的叙事句，不输出推理过程。"
        else:
            model_hint = "模型以完整故事和自然结尾为先，不把结尾压成一句摘要。"
        return [
            "长度完成原则：不要把目标字数拆成固定段落、几幕预算或比例分配；按本次选定的主线、支线、人物线、关系线、组合线、专题或分集范围自然展开，一次成稿。",
            model_hint,
            "字数参考只用于模型组织篇幅和软件完成后的透明统计；不把统计口径变成正文生成或交付门槛。",
            "字数偏离不改变故事完成条件：不因数字补写、压缩、截断、重试、换模或延迟收束；以证据完整、事实正确、对白可靠和自然结尾为先。",
            "不要用新支线、片外剧情、尾部总结、影评、主题升华、背景科普、重复解释、乱码或符号制造篇幅；只在故事清晰需要时展开已有证据。",
            "扩写方向由模型基于完整识别资料和本次叙事范围内部决定；软件不会二次补写，证据不足的位置只能按事实边界自然带过。",
            "写到结尾前只需确认故事线范围内结果和因果已讲清；统计口径不作为收尾门槛。",
            "优先保留范围内结果、关键因果、用户指定开头/结尾和真实对白约束；不要为数字改写或删除事实。",
        ]

    def build_video_recognition_script_short_line_budget_line(self, target_min=0, target_max=0, family="generic"):
        _ = (target_min, target_max, family)
        return ""

    def get_video_recognition_script_model_text(self, model_candidates=None):
        candidates = list(model_candidates or [])
        if not candidates:
            return ""
        candidate = candidates[0]
        try:
            runtime_model, _provider_key = self.parse_video_copywriting_model_candidate(candidate)
            return str(runtime_model or candidate or "").strip().lower()
        except Exception:
            return str(candidate or "").strip().lower()

    def get_video_recognition_script_model_family(self, model_candidates=None):
        model_text = self.get_video_recognition_script_model_text(model_candidates)
        if "gemini" in model_text:
            return "gemini"
        if "gpt" in model_text or "openai" in model_text:
            return "gpt"
        if "claude" in model_text:
            return "claude"
        return "generic"

    def get_video_recognition_script_generation_temperature(
        self,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        sampling_profile = self.get_video_recognition_script_sampling_profile(
            user_text=user_text,
            target_info=target_info,
        )
        return resolve_copywriting_temperature(**sampling_profile)

    def get_video_recognition_script_sampling_profile(self, user_text="", target_info=None):
        profile = self.get_video_recognition_script_count_profile(user_text, target_info)
        ratio_sensitive = bool(profile.get("increment_ratio") or profile.get("dialogue_ratio"))
        count_sensitive = bool(
            ratio_sensitive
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
        creativity = str(active_context.get("copywriting_creativity") or "standard").strip().lower()
        return {
            "precision_sensitive": bool(ratio_sensitive or count_sensitive),
            "evidence_sparse": evidence_uncertain,
            "creativity": creativity,
        }

    def get_video_recognition_script_generation_sampling_options(
        self,
        messages=None,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        model_text = self.get_video_recognition_script_model_text(model_candidates)
        del messages
        options = new_copywriting_request_sampling(
            model_text,
            include_temperature=False,
            **self.get_video_recognition_script_sampling_profile(
                user_text=user_text,
                target_info=target_info,
            ),
        )
        return options

    def get_video_recognition_script_generation_max_tokens(
        self,
        base_max_tokens,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        try:
            base = int(base_max_tokens or 0)
        except (TypeError, ValueError):
            base = 0
        info = self.normalize_video_recognition_generation_target_info(target_info)
        try:
            target_max = int(info.get("max", 0) or 0)
        except (TypeError, ValueError):
            target_max = 0
        try:
            target_min = int(info.get("min", 0) or 0)
        except (TypeError, ValueError):
            target_min = 0
        try:
            target_value = int(info.get("target", 0) or 0)
        except (TypeError, ValueError):
            target_value = 0
        target_chars = max(target_min, target_max, target_value, len(str(user_text or "")), 1)
        model_text = self.get_video_recognition_script_model_text(model_candidates)
        planned = estimate_visible_text_output_token_budget(
            target_chars,
            model_text,
            task_kind=VIDEO_RECOGNITION_SCRIPT_TASK_KIND,
        )
        # Callers may deliberately provide a larger request-specific budget.
        # Never silently reduce that direct value, but do not invent a feature
        # default when it is absent: the shared planner is the fallback.
        return max(base, planned)

    def get_video_recognition_structured_script_generation_max_tokens(
        self,
        base_max_tokens,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        try:
            base = int(base_max_tokens or 0)
        except (TypeError, ValueError):
            base = 0
        info = self.normalize_video_recognition_generation_target_info(target_info)
        try:
            target_max = int(info.get("max", 0) or 0)
        except (TypeError, ValueError):
            target_max = 0
        try:
            target_min = int(info.get("min", 0) or 0)
        except (TypeError, ValueError):
            target_min = 0
        try:
            target_value = int(info.get("target", 0) or 0)
        except (TypeError, ValueError):
            target_value = 0
        target_chars = max(target_min, target_max, target_value, len(str(user_text or "")), 1)
        # Structured delivery returns one user-facing script string. Keep enough
        # room for the JSON envelope itself; this is a transport ceiling only,
        # never a visible-length target or hidden writing ledger.
        structured_chars = max(
            int(math.ceil(target_chars * 1.70)),
            target_chars + 1400,
        )
        model_text = self.get_video_recognition_script_model_text(model_candidates)
        planned = estimate_visible_text_output_token_budget(
            structured_chars,
            model_text,
            task_kind=VIDEO_RECOGNITION_SCRIPT_TASK_KIND,
        )
        return max(base, planned)

    @staticmethod
    def video_recognition_script_ratio_acceptance_bounds(low, high, tolerance=2.0):
        try:
            low_value = float(low)
            high_value = float(high)
        except (TypeError, ValueError):
            return None, None
        low_value, high_value = min(low_value, high_value), max(low_value, high_value)
        if abs(low_value - high_value) <= 0.0001:
            high_value += max(0.0, float(tolerance or 0.0))
        return max(0.0, low_value), min(100.0, high_value)

    @staticmethod
    def video_recognition_script_ratio_chars(base, ratio):
        try:
            return max(0, int(float(base or 0) * float(ratio or 0) / 100.0))
        except (TypeError, ValueError):
            return 0

    @staticmethod
    def video_recognition_script_dialogue_chars(base, ratio, exclude_dialogue_from_count=False):
        try:
            base = float(base or 0)
            ratio = float(ratio or 0)
        except (TypeError, ValueError):
            return 0
        if exclude_dialogue_from_count:
            return max(0, int(base * ratio / max(100.0 - ratio, 1.0)))
        return max(0, int(base * ratio / 100.0))

    def build_video_recognition_script_ratio_budget_lines(self, user_text="", target_info=None):
        profile = self.get_video_recognition_script_count_profile(user_text, target_info)
        plan = self.get_video_recognition_script_dynamic_plan(user_text, target_info)
        info = self.normalize_video_recognition_generation_target_info(target_info)
        try:
            target_min = int(info.get("min", 0) or plan.get("min", 0) or 0)
            target_max = int(info.get("max", 0) or info.get("target", 0) or plan.get("max", 0) or 0)
            target_value = int(info.get("target", 0) or plan.get("target", 0) or 0)
        except Exception:
            target_min = target_max = target_value = 0
        if target_value <= 0 and target_min and target_max:
            target_value = int((target_min + target_max) / 2)
        if target_value <= 0:
            target_value = target_max or target_min or 0
        if target_value <= 0:
            return []
        lines = []

        increment_low = plan.get("increment_low")
        increment_high = plan.get("increment_high")
        accepted_increment_low, accepted_increment_high = self.video_recognition_script_ratio_acceptance_bounds(
            increment_low,
            increment_high,
        )
        if accepted_increment_low is not None and accepted_increment_high is not None:
            increment_label = f"{float(increment_low):g}%"
            if abs(float(increment_low) - float(increment_high)) > 0.0001:
                increment_label = f"{float(increment_low):g}%-{float(increment_high):g}%"
            lines.append(
                f"增量比例参考：用户本轮要求增量 {increment_label}，允许区间 {accepted_increment_low:g}%-{accepted_increment_high:g}%。"
                "深度解读指有效增量正文的内容和完成度，不按标签数量、出现次数或几句短评执行；"
                "软件不把比例换算成额外字数目标。"
            )
            lines.append(
                "增量只作为用户明确的表达要求和交付后统计；不得因比例偏离补写、压缩、重试或第二次正文请求。"
            )
            lines.append(
                "增量深度执行：每一处有效增量都必须同时具备剧情锚点、推理动作和观看收益；"
                "不能用空泛影评、复读总结、标签、片外硬科普或分析腔短句冒充深度解读字数。"
            )
            lines.append(
                "增量计数口径："
                + build_increment_counting_contract(
                    target_ratio=f"{increment_label}（验收允许区间 {accepted_increment_low:g}%-{accepted_increment_high:g}%）",
                    allow_labels=False,
                )
            )

        dialogue_low = plan.get("dialogue_low")
        dialogue_high = plan.get("dialogue_high")
        accepted_dialogue_low, accepted_dialogue_high = self.video_recognition_script_ratio_acceptance_bounds(
            dialogue_low,
            dialogue_high,
        )
        if accepted_dialogue_low is not None and accepted_dialogue_high is not None:
            dialogue_label = f"{float(dialogue_low):g}%"
            if abs(float(dialogue_low) - float(dialogue_high)) > 0.0001:
                dialogue_label = f"{float(dialogue_low):g}%-{float(dialogue_high):g}%"
            lines.append(
                f"对白比例参考：用户本轮要求成稿真实对白 {dialogue_label}，允许区间 {accepted_dialogue_low:g}%-{accepted_dialogue_high:g}%。"
                "真实台词只能来自可靠同场证据；软件不把比例换算成额外字数目标。"
            )
            if abs(float(dialogue_low) - float(dialogue_high)) <= 0.0001:
                lines.append(
                    f"对白目标显示规则：用户写 {float(dialogue_low):g}% 时，{float(dialogue_low):g}% 是目标值；"
                    f"允许区间上限为 {accepted_dialogue_high:g}%，源素材对白比例只作背景统计。"
                )
            lines.append(
                "对白比例口径：dialogue_ratio 只统计最终 script 里的真实台词正文；source_dialogue_ratio 可以记录源素材比例，但不能替代用户本轮的成稿对白目标。"
            )
            lines.append(
                "对白白名单：最终稿里的独立[角色名]台词必须逐字来自可引用同场对白候选；无法逐字确认时改用旁白转述。"
            )
            lines.append(
                "对白场景锁：台词只能放回原剧情节点，不得把不同对白事件合并、改写或挪到其他场次。"
            )
        return lines

    @staticmethod
    def video_recognition_script_increment_depth_line(increment_label="", target_value=0):
        _ = (increment_label, target_value)
        return (
            "深度解读指有效增量内容和完整推理；"
            "增量必须由当前剧情锚点触发，写清推理动作和观看收益，不能只写几句短评、标签或空泛影评。"
            "软件不把比例换算成额外字数目标，也不因比例偏离补写或压缩正文。"
        )

    def build_video_recognition_script_model_calibration_prompt(
        self,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        info = self.normalize_video_recognition_generation_target_info(target_info)
        try:
            target_min = int(info.get("min", 0) or 0)
            target_max = int(info.get("max", 0) or info.get("target", 0) or 0)
            target_value = int(info.get("target", 0) or 0)
        except Exception:
            target_min = target_max = target_value = 0
        if target_value <= 0 and target_min and target_max:
            target_value = int((target_min + target_max) / 2)
        family = self.get_video_recognition_script_model_family(model_candidates)
        model_text = self.get_video_recognition_script_model_text(model_candidates)

        lines = [
            "【视频识别文案生成专用模型画像】",
            "本段只服务视频识别组件的单次整稿生成，不适用于精选作品、爆款洗稿或其他入口。",
            "本地只提供证据、预算、统计和验收；正文长短、节奏、对白使用和结尾完成度由你在本次回答里一次性完成。",
            "首稿停止条件只服从所选范围闭环：讲完高信息剧情不等于任务完成；必须沿本次范围内已出现且有证据的剧情自然展开，不能扩入无关主线或片外事件。字数只是完成后的透明统计，偏短或偏长都不延迟自然收尾。",
            "扩写不是固定分段施工，也不是最后补尾巴；由你基于完整识别资料和本次叙事范围内部判断可扩写方向，并把人物选择、直接后果、关系压力、风险变化和因果承接自然放回相关证据。",
            "最终 script 只使用自然简体中文口播、常规中文标点、必要数字和已验证说话人标签，不写任何剧情正文以外的字符，不输出英文字母串。",
            "用户未明确要求配音分行、每句一行或固定排版时，不强制一行一段、固定单行字数、空行数量或段落数量；按完整影视解说文案自然成稿，避免把证据桶逐条翻译成独立段落或短句清单。",
            "写完最后一个自然中文剧情句后立刻停止 script，不追加非剧情标记、填充字符、隐藏字符或重复尾巴。",
            "不要输出本段标题、画像说明、预算表、自检过程或内部说明，最终只输出文案正文。",
            "开头、段落、转场、详略、对白使用和结尾由用户提示词、当前生效的风格和模型对证据的理解自行决定；用户未指定时，本地不规定固定开篇方式。",
            "不要把证据字段、时间点、分段编号、内部说明或识别过程写进正文。",
            "高价值画面细节不是装饰：证据中如果出现伤口位置、血迹、止血/包扎、手部翻找、拿出/撕开/按住具体物件等剧情细节，写到对应场面时必须把它作为动作和后果写进叙事承接，不能压成“受伤”“狼狈”或一句过场。",
            "交付前按往期人工电影解说稿方式自检：正文要像一篇连续的完整故事介绍，靠画面动作、人物选择、直接后果和下一步麻烦推进；不要停留在“第一步、随后、与此同时、她联系某人、她去见某人”的资料句式。",
        ]
        if target_min and target_max:
            short_target = target_max <= 4500
            first_line_dialogue = self.is_video_recognition_script_dialogue_opening_requested(user_text)
            count_profile = self.get_video_recognition_script_count_profile(user_text, target_info)
            count_sensitive = bool(
                count_profile.get("exclude_dialogue_from_count")
                or count_profile.get("exclude_punctuation_from_count")
                or count_profile.get("exclude_increment_labels_from_count")
                or count_profile.get("sentence_per_line")
            )
            increment_requested = bool(
                count_profile.get("increment_requested")
                or count_profile.get("increment_ratio")
                or re.search(r"(增量|信息占比|语义占比|深度解析|作者感悟|个人感悟)", str(user_text or ""))
            )
            if family == "gemini":
                lines.append(
                    "用户给出的字数只作写作参考和完成后的透明统计；"
                    "同一次回复里按证据自然写完整，完成故事后自然收束，不设置模型补偿目标。"
                )
                lines.append(
                    "贴近目标后只能交代本次故事线的范围内结果和用户指定结尾，禁止继续扩写分析腔、镜头清单、泛心理长段或重复动作。"
                )
            elif family == "gpt" and count_sensitive:
                lines.append(
                    "本轮用户字数与计数口径只作写作提示和完成后的透明统计；"
                    "页面可见长度不派生第二个写作目标。"
                )
                lines.append(
                    "页面可见长度和内部汉字计数只作统计；不要因任何偏离补写、压缩或阻止自然收尾。"
                )
                lines.append(
                    "对白、标签、标点和排版可以影响页面长度，但不构成第二个写作目标。"
                )
            elif family == "gpt":
                lines.append(
                    f"目标值是 {target_value} 个中文汉字，{target_min}-{target_max} 个中文汉字只作写作参考和完成后的透明统计。"
                )
                lines.append(
                    "本轮按用户当前对话合同写稿。字数只作写作参考和完成后的透明统计；"
                    "不得设置模型心算补偿目标或第二个施工字数，完成证据完整故事后自然收束。"
                )
                lines.append(
                    "目标中线优先只作为理解用户意图的软参考，不是硬门或必须命中的数字；"
                    "完成证据完整故事后即可自然收束。"
                )
                lines.append(
                    "不要为了显得深度而扩写分析腔、排比句、清单式视听术语或重复心理解释；增量和观点必须由具体剧情缺口触发，并同时具备剧情锚点、推理动作和观看收益。"
                )
                lines.append(
                    "软件有效正文按 Unicode Unified_Ideograph 中文汉字计数；标点、空格、换行、拉丁字母、数字、隐藏字符和行首[角色名]/【角色名】标签都不计入用户字数。不要用重复标签、标点、数字或排版冒充正文容量。"
                )
                lines.append(
                    "有效正文容量由本次范围内已出现且有证据的剧情自然承载；低信息过场可以合并，但不能省略关键因果或范围内结果。"
                )
            else:
                lines.append(
                    "用户给出的字数只作写作参考和完成后的透明统计；先保证所选故事线写到范围内结果，再自然收束表达。"
                )
            lines.extend(self.build_video_recognition_script_story_budget_lines())
            lines.extend(self.build_video_recognition_script_ratio_budget_lines(user_text, target_info))
            if count_sensitive:
                lines.append(
                    "有效正文容量按用户口径完成；真实对白、标点和换行造成的可见增量另算，不能挤占真实剧情容量。"
                )
            if short_target:
                short_line_budget = self.build_video_recognition_script_short_line_budget_line(
                    target_min=target_min,
                    target_max=target_max,
                    family=family,
                )
                if short_line_budget:
                    lines.append(short_line_budget)
                if increment_requested:
                    increment_depth_line = self.video_recognition_script_increment_depth_line(
                        count_profile.get("increment_ratio") or user_text,
                        target_value=target_value,
                    )
                    if increment_depth_line:
                        lines.append(increment_depth_line)
                    lines.append(
                        "短稿容量原则：压缩重复动作和低信息过场，把容量留给所选故事线闭环与用户明确要求的有效理解；增量可局部解码、跨场归纳或形成贯穿判断，但不按固定句数、段长和间隔切块。"
                    )
                    lines.append(
                        "增量标签写法："
                        + build_increment_counting_contract(
                            target_ratio="用户本轮要求的比例",
                            allow_labels=True,
                        )
                    )
                else:
                    lines.append(
                        "短稿容量原则：压缩重复动作和低信息过场，把容量留给所选故事线闭环、人物选择、直接后果和关系压力；用户未要求增量时，不设置增量类型、数量、比例或标签。"
                    )
                lines.append(
                    "对白容量原则：如果用户要求对白比例，占比到达本轮解析区间后停止新增对白；剩余真实台词只能转成旁白复述，不能继续按[角色名]台词堆行数。"
                )
            lines.append(
                "范围内关键事实锁：如果死亡、重伤、倒地、痛哭、家人遇害等伤亡事实直接改变本次所选故事线的结果，就不能省略或弱化成离开、失望、情绪崩溃；"
                "整片主线写到影片结局，支线、人物线、关系线、专题或分集只写到各自范围内结果，不扩入无关终局。"
            )
            if not count_sensitive:
                lines.append(
                    "字数口径：即使用户没有额外声明扣除项，本轮仍按软件有效正文统计；只数 Unicode Unified_Ideograph 中文汉字，标点、空格、换行、拉丁字母、数字、隐藏字符和行首[角色名]/【角色名】说话人标签都不计入用户字数。"
                    "只能靠真实剧情、人物选择、直接后果和关系压力补足，不能靠尾部总结、乱码、重复标签、标点数字或填充字符。"
                )
            if first_line_dialogue:
                lines.append(
                    "开头硬格式：用户要求对白/原片/原声开头时，最终正文第一行必须是[角色名]真实台词；任何旁白钩子、解说判断或主题句都必须放在真实对白之后。"
                )
                lines.append(
                    "旧默认覆盖：前面若出现“开头不要寒暄、优先用剧情入口衔接”之类默认风格，只在用户没有要求对白/原片/原声开头时生效；本次不得用旁白开头替代真实对白开头。"
                )
        else:
            lines.append("用户没有明确可靠字数时，不继承旧任务长度模板，按用户本次提示词的容量需求自然完成整稿。")

        if re.search(r"gpt|gemini|claude|openai", model_text):
            lines.append(f"当前识别到的生成模型：{model_text}。模型画像只用于控制本次输出稳定性，不改变用户提示词需求。")
        return "\n".join(lines).strip()

    def build_video_recognition_script_final_user_contract_prompt(
        self,
        user_text="",
        target_info=None,
    ):
        info = self.normalize_video_recognition_generation_target_info(target_info)

        lines = [
            "【最终用户合同｜最后执行】",
            "上面的内容都是素材和规则参考；现在像官网对话框一样，直接按用户这句话输出最终正文。",
            f"用户原话：{str(user_text or '').strip()}",
            "证据只作为事实边界；创作方式由用户原话、当前生效的风格和模型理解决定，不按识别资料句式逐条转写。",
            "高价值画面细节合同：如果证据里有“高价值画面细节轨”或同类原始细节，正文讲到对应剧情时必须保留具体物件、动作链、伤口/血迹位置和直接后果；不要把“拿出卫生用品按住侧腹伤口止血”改写成“她受了伤”。",
            "用户没有明确要求钩子、冷开场、爆款开头或指定第一句时，本地不规定第一行怎么写。",
            "输出形式：只输出可复制的中文口播正文；不要 JSON、metrics、字段名、标题、验收报告、解释说明或后台统计。",
        ]
        if info.get("explicit") or info.get("duration_target"):
            lines.extend(
                [
                    "长度参考：用户给出的字数或时长只作写作提示和完成后的透明统计；本次按完整证据自然成稿，不设置内部补偿目标。",
                    "软件只在交付后按统一口径记录实际汉字数；统计偏离不改变故事完成条件，模型可在证据完整、事实正确和口播自然时收束。",
                    "不要输出标题、重复尾句、同义复读、符号串、英文串、数字串、标点串或乱码；只输出证据内真实剧情、人物选择、直接后果和关系压力。",
                    "排版要求：用户未明确要求配音分行、每句一行或固定排版时，不强制一行一段或固定单行字数；按完整影视解说文案自然成稿。",
                ]
            )


        ratio_contract = info.get("ratio_contract") if isinstance(info.get("ratio_contract"), dict) else {}
        increment = ratio_contract.get("increment_ratio") if isinstance(ratio_contract, dict) else {}
        dialogue = ratio_contract.get("dialogue_ratio") if isinstance(ratio_contract, dict) else {}
        if isinstance(increment, dict) and increment:
            label = str(increment.get("label") or "").strip()
            if not label:
                label = self.format_video_copywriting_ratio_contract_label(
                    increment.get("min"),
                    increment.get("max"),
                )
            if label:
                lines.append(
                    f"增量合同：语义增量占比按用户要求控制在 {label} 附近，允许最多向上浮动 2 个百分点；"
                    "有效增量必须同时具备剧情锚点、推理动作和观看收益，不写空泛影评，不按类型菜单施工。"
                )
        if isinstance(dialogue, dict) and dialogue:
            label = str(dialogue.get("label") or "").strip()
            if not label:
                label = self.format_video_copywriting_ratio_contract_label(
                    dialogue.get("min"),
                    dialogue.get("max"),
                )
            if label:
                lines.append(f"对白合同：真实原片对白/台词占比按用户要求控制在 {label} 附近，允许最多向上浮动 2 个百分点；对白只能来自可靠同场证据。")
        lines.append(
            "一次成稿：完整正文只需满足当前事实、对白和自然口播要求；字数由软件在完成后按同一汉字口径统计，偏离不阻止收尾。不要在结尾复制句子凑长度，用已证实剧情节点自然展开后收束。"
        )
        return "\n".join(line for line in lines if str(line or "").strip()).strip()

    def apply_video_recognition_script_generation_strategy(
        self,
        messages,
        model_candidates=None,
        user_text="",
        target_info=None,
    ):
        del model_candidates, user_text, target_info
        # The recognition-script prompt builder already emits the complete
        # model-owned contract. This boundary must never append another local
        # writing brief or rewrite the user's/evidence messages afterward.
        return [dict(message) for message in messages or [] if isinstance(message, dict)]

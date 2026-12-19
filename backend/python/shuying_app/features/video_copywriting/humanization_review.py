# -*- coding: utf-8 -*-
"""Conditional AI-tone review and anchor-based correction for final scripts."""

from __future__ import annotations

import re

from shuying_app.agent_runtime.agents.humanization_review import (
    HumanizationReview,
    HumanizationReviewAgent,
)
from shuying_app.services.ai_errors import redact_ai_secret
from shuying_app.services.ai_runtime_api import AIManager
from shuying_app.features.video_copywriting.output_budget import (
    plan_video_copywriting_output_budget,
)


class VideoCopywritingHumanizationReviewMixin:
    def get_video_copywriting_humanization_review_agent(self):
        runtime = getattr(self, "agent_runtime", None)
        supervisor = getattr(runtime, "supervisor", None)
        agent = getattr(supervisor, "humanization_agent", None)
        return agent or HumanizationReviewAgent()

    def get_video_copywriting_humanizer_skill_excerpt(self, user_text=""):
        getter = getattr(self, "get_global_writing_skill_items", None)
        if not callable(getter):
            return ""
        try:
            items = getter(mode="video_copywriting")
        except Exception:
            return ""
        excerpts = []
        for info, raw in items or []:
            name = str(getattr(info, "name", "") or "").strip().lower()
            if name not in {"koubo-human-voice", "humanizer"}:
                continue
            builder = getattr(self, "build_global_skill_excerpt", None)
            if callable(builder):
                try:
                    excerpt = str(builder(info, raw, user_text=user_text) or "").strip()
                    if excerpt:
                        excerpts.append(excerpt)
                    continue
                except Exception:
                    pass
            excerpt = str(raw or "").strip()
            if excerpt:
                excerpts.append(excerpt)
        return "\n\n".join(excerpts)[:3600]

    def get_video_copywriting_humanization_voice_reference(self, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        parts = []
        style_instruction = str(context.get("style_instruction") or "").strip()
        if style_instruction:
            parts.append(style_instruction[:1400])
        profile_builder = getattr(self, "get_style_memory_humanization_profile_text", None)
        if callable(profile_builder):
            try:
                learned_profile = str(profile_builder(limit=2200) or "").strip()
            except Exception:
                learned_profile = ""
            if learned_profile:
                parts.append("可信真人样本累计档案：\n" + learned_profile)
        memory_builder = getattr(self, "build_video_copywriting_compact_style_memory_instruction", None)
        if callable(memory_builder):
            try:
                memory = str(memory_builder() or "").strip()
            except Exception:
                memory = ""
            if memory and not any("可信真人样本累计档案" in part for part in parts):
                parts.append(memory[:1200])
        return "\n\n".join(parts)[:3600]

    def resolve_video_copywriting_humanization_review_model(self, model_candidates=None, used_model=""):
        candidates = list(model_candidates or [])
        selected = str((candidates or [used_model])[0] or used_model or "").strip()
        runtime_model = selected
        provider_key = ""
        parser = getattr(self, "parse_video_copywriting_model_candidate", None)
        if callable(parser) and selected:
            try:
                runtime_model, provider_key = parser(selected)
            except Exception:
                runtime_model = selected
                provider_key = ""
        return str(runtime_model or used_model or "gpt-5.5").strip(), str(provider_key or "").strip()

    def run_video_copywriting_humanization_review(
        self,
        script,
        *,
        user_text="",
        chat_context=None,
        model_candidates=None,
        used_model="",
    ):
        current = str(script or "").strip()
        agent = self.get_video_copywriting_humanization_review_agent()
        if not current:
            return agent.fallback_review(current, user_instruction=user_text)
        model, provider_key = self.resolve_video_copywriting_humanization_review_model(
            model_candidates=model_candidates,
            used_model=used_model,
        )
        humanizer_skill = self.get_video_copywriting_humanizer_skill_excerpt(user_text=user_text)
        voice_reference = self.get_video_copywriting_humanization_voice_reference(chat_context)
        messages = agent.build_messages(
            current,
            user_instruction=user_text,
            humanizer_skill=humanizer_skill,
            voice_reference=voice_reference,
        )
        try:
            ai = AIManager(self.ai_api)
            try:
                _provider_key, provider = self.ai_api.get_provider(provider_key)
            except Exception:
                provider = {}
            request_budget = plan_video_copywriting_output_budget(
                messages,
                model=model,
                provider=provider,
                task_kind="video_copywriting_humanization_review",
                source="video_copywriting_humanization_review",
            )
            response = ai.chat(
                messages,
                provider_key=provider_key,
                model=model,
                temperature=0.0,
                max_tokens=request_budget.max_tokens,
                output_length_contract=request_budget.output_length_contract,
                retries=1,
                retry_delays=(1.5,),
                task_kind="video_copywriting_humanization_review",
            )
            review = agent.normalize_review(
                ai.api.extract_text(response),
                current,
                user_instruction=user_text,
                source="ai",
            )
            review.model = model
            review.provider_key = provider_key
            return review
        except Exception as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "AI味审查 Agent 连接失败，已切换本地规则兜底："
                    + redact_ai_secret(str(error))[:220],
                    level="WARN",
                )
            review = agent.fallback_review(current, user_instruction=user_text)
            review.model = model
            review.provider_key = provider_key
            return review

    def is_video_copywriting_humanization_candidate_safe(self, source, candidate, user_text=""):
        before = str(source or "").replace("\r\n", "\n").strip()
        after = str(candidate or "").replace("\r\n", "\n").strip()
        if not before or not after:
            return False
        before_dialogue = [
            line.strip() for line in before.splitlines()
            if getattr(self, "is_video_copywriting_dialogue_line", lambda _line: False)(line)
        ]
        after_dialogue = [
            line.strip() for line in after.splitlines()
            if getattr(self, "is_video_copywriting_dialogue_line", lambda _line: False)(line)
        ]
        if before_dialogue != after_dialogue:
            return False
        label_pattern = re.compile(r"^\[([^\]\n]{1,40})\]")
        non_dialogue_label = re.compile(
            r"增量|逻辑|动机|伏笔|镜头|导演|人物心理|剧情|影评|观后感|金句|感悟|升华|互动|转折|铺垫|悬念|反转"
        )
        before_labels = [
            match.group(1)
            for line in before.splitlines()
            if (match := label_pattern.match(line.strip())) and non_dialogue_label.search(match.group(1))
        ]
        after_labels = [
            match.group(1)
            for line in after.splitlines()
            if (match := label_pattern.match(line.strip())) and non_dialogue_label.search(match.group(1))
        ]
        if before_labels != after_labels:
            return False
        if re.findall(r"\d+(?:\.\d+)?%?", before) != re.findall(r"\d+(?:\.\d+)?%?", after):
            return False
        if re.search(r"固定收尾|必须放在最后", str(user_text or "")):
            before_lines = [line.strip() for line in before.splitlines() if line.strip()]
            after_lines = [line.strip() for line in after.splitlines() if line.strip()]
            if before_lines and after_lines and before_lines[-1] != after_lines[-1]:
                return False
        ratio = len(after) / max(len(before), 1)
        return 0.82 <= ratio <= 1.18

    @staticmethod
    def format_video_copywriting_humanization_review_log(review: HumanizationReview):
        status = "通过" if review.passed else "需要定点修正"
        categories = "、".join(
            dict.fromkeys(item.category for item in review.findings if item.category)
        )
        detail = f"，问题={categories}" if categories else ""
        return f"AI味审查 Agent：{status}，score={review.score}{detail}"

    def store_video_copywriting_humanization_review(self, review, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        payload = review.model_dump(mode="json")
        context["humanization_review"] = payload
        context["video_recognition_script_quality_review"] = {
            "ok": bool(review.passed),
            "level": "pass" if review.passed else "warning",
            "score": int(review.score or 0),
            "commercial_oral_fit": int(review.score or 0),
            "quality_issues": [item.reason for item in review.findings],
            "suggestions": [item.suggestion for item in review.findings],
            "reason": review.summary,
            "model": review.model,
            "provider_key": review.provider_key,
            "source": review.source,
        }
        self.video_copywriting_last_script_quality_review = dict(
            context["video_recognition_script_quality_review"]
        )
        return context

    def run_video_copywriting_humanization_review_pass(
        self,
        task_id,
        script,
        *,
        user_text="",
        chat_context=None,
        model_candidates=None,
        used_model="",
        max_repair_rounds=1,
    ):
        current = str(script or "").strip()
        context = chat_context if isinstance(chat_context, dict) else {}
        if not current:
            return current, used_model, HumanizationReview(passed=False, score=0, summary="正文为空")
        if context.get("skip_video_copywriting_post_generation_ai_review"):
            review = HumanizationReview(
                passed=True,
                score=100,
                summary="模型质检已随首稿一次返回，跳过生成后 AI 味二次调用。",
                source="ai",
                model=str(used_model or ""),
            )
            context.setdefault("humanization_review", review.model_dump(mode="json"))
            return current, used_model, review
        review = self.run_video_copywriting_humanization_review(
            current,
            user_text=user_text,
            chat_context=context,
            model_candidates=model_candidates,
            used_model=used_model,
        )
        self.store_video_copywriting_humanization_review(review, context)
        if hasattr(self, "append_backend_log"):
            self.append_backend_log(self.format_video_copywriting_humanization_review_log(review))
        if review.passed or not review.findings:
            return current, used_model, review
        if hasattr(self, "append_backend_log"):
            self.append_backend_log(
                "AI味审查只记录提醒，已保留模型首稿，不自动改写、不定点修复、不二次生成正文。",
                level="WARN",
            )
        _ = max_repair_rounds, task_id, model_candidates
        return current, used_model, review

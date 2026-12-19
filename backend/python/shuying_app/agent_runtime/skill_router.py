# -*- coding: utf-8 -*-
"""Conservative skill selection for component agents."""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any


_ALWAYS_WRITING_SKILLS = {
    "shuying-ip-writer",
    "koubo-human-voice",
}

_REVIEW_SKILLS = {"humanizer", "writing-review"}

_MODE_KEYWORDS = {
    "video_copywriting": ("视频", "电影", "剧情", "解说", "角色", "对白", "video", "script"),
    "selected": ("精选", "改写", "润色", "开头", "结尾", "selected", "rewrite"),
    "merge": ("二合一", "主文案", "辅文案", "主稿", "辅稿", "整合", "尾段", "结尾", "merge", "two_in_one"),
    "wash": ("爆款", "洗稿", "改写", "相似度", "增量", "wash", "rewrite"),
}

_MODE_ALIASES = {
    "video_copywriting": {"video_copywriting", "video", "copywriting", "script", "视频文案", "视频识别", "文案", "解说"},
    "selected": {"selected", "rewrite", "精选", "精选作品", "精选改写"},
    "merge": {"merge", "two_in_one", "二合一", "主稿整合", "文案整合"},
    "wash": {"wash", "rewrite", "爆款", "洗稿", "爆款洗稿"},
}


def _safe_lower(value: Any) -> str:
    return str(value or "").strip().lower()


def _split_terms(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        source = value
    else:
        source = (value,)
    terms = []
    for item in source:
        for part in re.split(r"[,，、;；\n|/]+", str(item or "")):
            text = unicodedata.normalize("NFKC", part).strip().lower()
            if text and text not in terms:
                terms.append(text)
    return terms


def _normalize_match_text(value: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or "")).strip().lower())


def _term_matches(term: str, text: str) -> bool:
    keyword = _normalize_match_text(term)
    haystack = _normalize_match_text(text)
    if not keyword or not haystack:
        return False
    if re.fullmatch(r"[a-z0-9_.+-]+", keyword):
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", haystack))
    return keyword in haystack


def _matched_terms(terms: list[str], text: str) -> list[str]:
    return [term for term in terms if _term_matches(term, text)]


def _extract_json_object(text: str) -> dict[str, Any]:
    value = str(text or "").strip()
    if not value:
        return {}
    value = re.sub(r"^```(?:json)?\s*", "", value, flags=re.I).strip()
    value = re.sub(r"\s*```$", "", value).strip()
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        pass
    start = value.find("{")
    end = value.rfind("}")
    if start >= 0 and end > start:
        try:
            parsed = json.loads(value[start : end + 1])
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


class AgentSkillDispatchAgent:
    """Small LLM-backed dispatcher that decides which installed skills apply."""

    def __init__(self, max_skills: int = 6):
        self.max_skills = max(int(max_skills or 1), 1)

    @staticmethod
    def _candidate_payload(
        pair: tuple[Any, str],
        score: int,
        match_detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        item, raw = pair
        body = AgentSkillRouter.strip_skill_frontmatter(raw)
        detail = match_detail if isinstance(match_detail, dict) else {}
        return {
            "name": str(getattr(item, "name", "") or "").strip(),
            "display_name": str(getattr(item, "display_name", "") or "").strip(),
            "source": str(getattr(item, "source", "") or "").strip(),
            "description": str(getattr(item, "description", "") or "").strip()[:700],
            "auto_apply": bool(getattr(item, "auto_apply", False))
            or bool(AgentSkillRouter.raw_auto_apply(raw)),
            "triggers": list(getattr(item, "triggers", ()) or [])[:16],
            "modes": list(getattr(item, "modes", ()) or [])[:8],
            "invocation_policy": str(detail.get("invocation_policy") or "semantic"),
            "skill_type": str(getattr(item, "skill_type", "") or "").strip(),
            "rule_score": int(score or 0),
            "matched_triggers": list(detail.get("matched_triggers") or []),
            "explicitly_requested": bool(detail.get("explicitly_requested")),
            "required_by_policy": bool(detail.get("required_by_policy")),
            "body_excerpt": body[:900],
        }

    def build_messages(self, *, mode: str, user_text: str, candidates: list[dict[str, Any]]) -> list[dict[str, str]]:
        payload = {
            "current_mode": mode,
            "user_request": str(user_text or "")[:1600],
            "max_select": self.max_skills,
            "candidates": candidates,
        }
        return [
            {
                "role": "system",
                "content": (
                    "你是述影AI客户端的 Skill 调度 Agent。你的任务只是在已安装 Skill 中选择当前任务应该调用的 Skill。"
                    "不要创作文案，不要修改 Skill，不要输出解释性段落。"
                    "选择规则：1. 当前用户请求、流程 mode、Skill description/triggers/modes/auto_apply 都要考虑；"
                    "2. required_by_policy=true、matched_triggers 非空或 explicitly_requested=true 的 Skill 是硬性选中项，不得遗漏；"
                    "3. invocation_policy=semantic 的候选才需要你进一步判断；"
                    "4. 不要选择明显无关的 Skill；5. 最多选择 max_select 个；"
                    "6. 输出严格 JSON，格式为 {\"selected\":[{\"name\":\"skill-name\",\"reason\":\"一句话理由\"}]}"
                ),
            },
            {
                "role": "user",
                "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            },
        ]

    def select(
        self,
        items: list[tuple[Any, str]],
        *,
        mode: str,
        user_text: str,
        rule_scores: dict[str, int],
        match_details: dict[str, dict[str, Any]] | None,
        ai_complete,
    ) -> tuple[list[tuple[Any, str]], dict[str, Any]]:
        if not callable(ai_complete) or not items:
            return [], {"source": "agent_unavailable", "selected": [], "error": "AI dispatcher unavailable"}
        by_name = {
            str(getattr(item, "name", "") or "").strip().lower(): (item, raw)
            for item, raw in items
            if str(getattr(item, "name", "") or "").strip()
        }
        details_by_name = match_details if isinstance(match_details, dict) else {}
        candidates = []
        for pair in items:
            name = str(getattr(pair[0], "name", "") or "").strip().lower()
            candidates.append(self._candidate_payload(pair, rule_scores.get(name, 0), details_by_name.get(name)))
        messages = self.build_messages(mode=mode, user_text=user_text, candidates=candidates)
        raw = ai_complete(messages)
        parsed = _extract_json_object(raw)
        if not isinstance(parsed.get("selected"), list):
            return [], {"source": "agent_invalid", "selected": [], "error": "AI dispatcher returned invalid JSON"}
        selected_payload = parsed.get("selected")
        selected = []
        details = []
        seen = set()
        for entry in selected_payload:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name") or "").strip().lower()
            if not name or name in seen or name not in by_name:
                continue
            seen.add(name)
            pair = by_name[name]
            selected.append(pair)
            item, _raw = pair
            details.append(
                {
                    "name": str(getattr(item, "name", "") or "").strip(),
                    "display_name": str(getattr(item, "display_name", "") or getattr(item, "name", "")).strip(),
                    "reason": str(entry.get("reason") or "调度 Agent 判定与当前任务匹配").strip()[:180],
                    "score": rule_scores.get(name, 0),
                    "source": "agent",
                }
            )
            if len(selected) >= self.max_skills:
                break
        return selected, {"source": "agent", "selected": details, "error": ""}


class AgentSkillRouter:
    def __init__(self, max_skills: int = 6):
        self.max_skills = max(int(max_skills or 1), 1)
        self.dispatch_agent = AgentSkillDispatchAgent(self.max_skills)
        self.last_report: dict[str, Any] = {"source": "none", "selected": [], "error": ""}

    @staticmethod
    def _skill_text(item: Any, raw: str) -> str:
        return "\n".join(
            (
                str(getattr(item, "name", "") or ""),
                str(getattr(item, "display_name", "") or ""),
                str(getattr(item, "description", "") or ""),
                " ".join(str(value) for value in (getattr(item, "triggers", ()) or ())),
                " ".join(str(value) for value in (getattr(item, "modes", ()) or ())),
                str(getattr(item, "skill_type", "") or ""),
                " ".join(str(value) for value in (getattr(item, "domains", ()) or ())),
            )
        ).lower()

    @staticmethod
    def strip_skill_frontmatter(raw: str) -> str:
        value = str(raw or "").strip()
        if value.startswith("---"):
            end = value.find("\n---", 3)
            if end >= 0:
                value = value[end + 4 :]
        return value.strip()

    @staticmethod
    def raw_auto_apply(raw: str) -> bool:
        return bool(
            re.search(
                r"(?im)^\s*(?:auto_apply|always_apply|自动调用)\s*:\s*(?:true|yes|是|开启|启用|1|on)",
                str(raw or ""),
            )
        )

    @staticmethod
    def _invocation_policy(item: Any, raw: str = "") -> str:
        name = str(getattr(item, "name", "") or "").strip().lower()
        modes = _split_terms(getattr(item, "modes", ()) or ())
        triggers = _split_terms(getattr(item, "triggers", ()) or ())
        if name in _ALWAYS_WRITING_SKILLS:
            return "always"
        explicit = str(getattr(item, "invocation_policy", "") or "").strip().lower()
        if explicit in {"always", "mode", "keyword", "semantic"}:
            return explicit
        if bool(getattr(item, "auto_apply", False)) or AgentSkillRouter.raw_auto_apply(raw):
            return "mode" if modes else "always"
        if triggers:
            return "keyword"
        if modes:
            return "mode"
        return "semantic"

    @staticmethod
    def _component_auto_applies(item: Any, mode: str, invocation_policy: str) -> bool:
        name = str(getattr(item, "name", "") or "").strip().lower()
        if name in _ALWAYS_WRITING_SKILLS:
            return True
        if name in _REVIEW_SKILLS and str(mode or "") in {"selected", "merge", "wash"}:
            return True
        if invocation_policy == "always":
            return True
        return invocation_policy == "mode" and AgentSkillRouter._mode_matches(item, mode)

    @staticmethod
    def _mode_matches(item: Any, mode: str) -> bool:
        modes = set(_split_terms(getattr(item, "modes", ()) or ()))
        if not modes:
            return True
        aliases = _MODE_ALIASES.get(str(mode or ""), {str(mode or "").lower()})
        return bool(modes & aliases)

    def _score_pair(self, pair: tuple[Any, str], *, mode: str, instruction: str, index: int) -> tuple[int, str]:
        item, raw = pair
        name = str(getattr(item, "name", "") or "").strip().lower()
        display_name = str(getattr(item, "display_name", "") or "").strip().lower()
        text = self._skill_text(item, raw)
        invocation_policy = self._invocation_policy(item, raw)
        score = 0
        reasons = []
        if name in _ALWAYS_WRITING_SKILLS:
            score += 100
            reasons.append("内置核心写作 Skill")
        if name in _REVIEW_SKILLS:
            if mode in {"selected", "merge", "wash"}:
                score += 65
                reasons.append("当前流程需要终稿审查")
            elif any(term in instruction for term in ("去ai", "去 ai", "ai味", "ai 味", "真人感", "口语化", "润色", "审查")):
                score += 65
                reasons.append("用户明确要求真人感或去 AI 味")
            else:
                score -= 40
        if bool(getattr(item, "auto_apply", False)) or self.raw_auto_apply(raw):
            score += 80
            reasons.append("标记为自动调用")
        elif invocation_policy == "always":
            score += 80
            reasons.append("全局自动调用策略")
        elif invocation_policy == "mode":
            score += 70
            reasons.append("组件自动调用策略")
        if self._mode_matches(item, mode):
            mode_terms = set(_split_terms(getattr(item, "modes", ()) or ()))
            if mode_terms:
                score += 35
                reasons.append("适用流程匹配")
        else:
            score -= 35
            reasons.append("适用流程不匹配")
        mode_keywords = _MODE_KEYWORDS.get(str(mode or ""), ())
        matched_mode_keywords = [keyword for keyword in mode_keywords if keyword.lower() in text]
        if matched_mode_keywords:
            score += min(len(matched_mode_keywords) * 8, 32)
            reasons.append("描述命中当前流程")
        triggers = _split_terms(getattr(item, "triggers", ()) or ())
        matched_triggers = _matched_terms(triggers, instruction)
        if matched_triggers:
            score += min(len(matched_triggers) * 45, 90)
            reasons.append("触发词命中用户需求")
        if instruction:
            if name and name in instruction:
                score += 70
                reasons.append("用户明确提到 Skill 名")
            if display_name and display_name in instruction:
                score += 70
                reasons.append("用户明确提到 Skill 显示名")
            instruction_terms = {term for term in re.findall(r"[\w\u4e00-\u9fff]{2,}", instruction) if len(term) >= 2}
            term_hits = sum(1 for term in instruction_terms if term in text)
            if term_hits:
                score += min(term_hits * 2, 20)
                reasons.append("用户需求与说明语义重合")
        if score > 0 and not reasons:
            reasons.append("规则匹配")
        return score, "、".join(reasons) or "未命中调度规则"

    @staticmethod
    def _explicitly_requested(item: Any, instruction: str) -> bool:
        if not instruction:
            return False
        name = str(getattr(item, "name", "") or "").strip().lower()
        display_name = str(getattr(item, "display_name", "") or "").strip().lower()
        return bool((name and _term_matches(name, instruction)) or (display_name and _term_matches(display_name, instruction)))

    @staticmethod
    def _report_item(item: Any, **values: Any) -> dict[str, Any]:
        payload = {
            "name": str(getattr(item, "name", "") or "").strip(),
            "display_name": str(getattr(item, "display_name", "") or getattr(item, "name", "")).strip(),
        }
        payload.update(values)
        return payload

    def select_with_report(
        self,
        items: list[tuple[Any, str]],
        *,
        mode: str,
        user_text: str = "",
        ai_complete=None,
    ) -> tuple[list[tuple[Any, str]], dict[str, Any]]:
        instruction = str(user_text or "").lower()
        scored: list[tuple[int, int, tuple[Any, str], str]] = []
        rule_scores: dict[str, int] = {}
        rule_reasons: dict[str, str] = {}
        match_details: dict[str, dict[str, Any]] = {}
        gated_skips: list[dict[str, Any]] = []
        for index, pair in enumerate(items):
            item, raw = pair
            name = str(getattr(item, "name", "") or "").strip().lower()
            triggers = _split_terms(getattr(item, "triggers", ()) or ())
            matched_triggers = _matched_terms(triggers, instruction)
            explicitly_requested = self._explicitly_requested(item, instruction)
            explicit_modes = _split_terms(getattr(item, "modes", ()) or ())
            invocation_policy = self._invocation_policy(item, raw)
            if explicit_modes and not self._mode_matches(item, mode):
                gated_skips.append(
                    self._report_item(
                        item,
                        reason=f"当前流程 {mode} 不在 Skill 声明的适用流程内",
                        source="gate",
                        gate="mode",
                        required_modes=explicit_modes,
                        invocation_policy=invocation_policy,
                        matched_triggers=matched_triggers,
                    )
                )
                continue
            required_by_policy = self._component_auto_applies(item, mode, invocation_policy)
            if invocation_policy == "keyword" and not triggers:
                gated_skips.append(
                    self._report_item(
                        item,
                        reason="Skill 设置为关键词触发，但没有声明触发关键词",
                        source="gate",
                        gate="trigger_config",
                        invocation_policy=invocation_policy,
                        required_triggers=[],
                        matched_triggers=[],
                    )
                )
                continue
            if invocation_policy == "keyword" and not matched_triggers and not explicitly_requested:
                gated_skips.append(
                    self._report_item(
                        item,
                        reason="未命中 Skill 声明的触发关键词",
                        source="gate",
                        gate="trigger",
                        invocation_policy=invocation_policy,
                        required_triggers=triggers,
                        matched_triggers=[],
                    )
                )
                continue
            match_details[name] = {
                "matched_triggers": matched_triggers,
                "required_triggers": triggers,
                "explicitly_requested": explicitly_requested,
                "invocation_policy": invocation_policy,
                "required_by_policy": required_by_policy,
            }
            score, reason = self._score_pair(pair, mode=mode, instruction=instruction, index=index)
            rule_scores[name] = score
            rule_reasons[name] = reason
            if score > 0:
                scored.append((score, -index, pair, reason))
        if not scored:
            fallback = []
            fallback_report = {
                "source": "rule_empty",
                "selected": [],
                "skipped": gated_skips,
                "evaluated_count": len(items),
                "eligible_count": 0,
                "error": "",
            }
        else:
            scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
            required_scored = [
                entry
                for entry in scored
                if (
                    match_details.get(str(getattr(entry[2][0], "name", "") or "").strip().lower(), {}).get("required_by_policy")
                    or match_details.get(str(getattr(entry[2][0], "name", "") or "").strip().lower(), {}).get("matched_triggers")
                    or match_details.get(str(getattr(entry[2][0], "name", "") or "").strip().lower(), {}).get("explicitly_requested")
                )
            ]
            optional_scored = [entry for entry in scored if entry not in required_scored]
            remaining_slots = max(self.max_skills - len(required_scored), 0)
            fallback = [entry[2] for entry in [*required_scored, *optional_scored[:remaining_slots]]]
            fallback_ids = {id(pair[0]) for pair in fallback}
            fallback = [pair for pair in items if id(pair[0]) in fallback_ids]
            fallback_report = {
                "source": "rule",
                "selected": [
                    {
                        "name": str(getattr(item, "name", "") or "").strip(),
                        "display_name": str(getattr(item, "display_name", "") or getattr(item, "name", "")).strip(),
                        "reason": rule_reasons.get(str(getattr(item, "name", "") or "").strip().lower(), "规则匹配"),
                        "score": rule_scores.get(str(getattr(item, "name", "") or "").strip().lower(), 0),
                        "source": (
                            "automatic"
                            if match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("required_by_policy")
                            else (
                                "trigger"
                                if match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("matched_triggers")
                                else "rule"
                            )
                        ),
                        "invocation_policy": str(
                            match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("invocation_policy")
                            or "semantic"
                        ),
                        "matched_triggers": list(
                            match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("matched_triggers")
                            or []
                        ),
                        "required_triggers": list(
                            match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("required_triggers")
                            or []
                        ),
                        "explicitly_requested": bool(
                            match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("explicitly_requested")
                        ),
                        "required_by_policy": bool(
                            match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("required_by_policy")
                        ),
                    }
                    for item, _raw in fallback
                ],
                "skipped": gated_skips,
                "evaluated_count": len(items),
                "eligible_count": len(scored),
                "error": "",
            }
        agent_candidates = [pair for score, _index, pair, _reason in scored if score > 0]
        required_agent_candidates = [
            pair
            for pair in agent_candidates
            if match_details.get(str(getattr(pair[0], "name", "") or "").strip().lower(), {}).get("required_by_policy")
            or match_details.get(str(getattr(pair[0], "name", "") or "").strip().lower(), {}).get("matched_triggers")
            or match_details.get(str(getattr(pair[0], "name", "") or "").strip().lower(), {}).get("explicitly_requested")
        ]
        optional_agent_candidates = [
            pair
            for pair in agent_candidates
            if not match_details.get(str(getattr(pair[0], "name", "") or "").strip().lower(), {}).get("required_by_policy")
            and not match_details.get(str(getattr(pair[0], "name", "") or "").strip().lower(), {}).get("matched_triggers")
            and not match_details.get(str(getattr(pair[0], "name", "") or "").strip().lower(), {}).get("explicitly_requested")
        ]
        if callable(ai_complete) and optional_agent_candidates:
            try:
                agent_selected, agent_report = self.dispatch_agent.select(
                    optional_agent_candidates,
                    mode=mode,
                    user_text=user_text,
                    rule_scores=rule_scores,
                    match_details=match_details,
                    ai_complete=ai_complete,
                )
                if str(agent_report.get("source") or "") == "agent" and not agent_report.get("error"):
                    selected_by_name = {
                        str(getattr(item, "name", "") or "").strip().lower(): (item, raw)
                        for item, raw in agent_selected
                    }
                    for pair in required_agent_candidates:
                        candidate_name = str(getattr(pair[0], "name", "") or "").strip().lower()
                        selected_by_name[candidate_name] = pair
                    ordered_selected = []
                    for pair in agent_candidates:
                        candidate_name = str(getattr(pair[0], "name", "") or "").strip().lower()
                        if candidate_name in selected_by_name:
                            ordered_selected.append(pair)
                    required_names = {
                        str(getattr(pair[0], "name", "") or "").strip().lower()
                        for pair in required_agent_candidates
                    }
                    allowed_optional = max(self.max_skills - len(required_names), 0)
                    kept_optional = 0
                    limited_selected = []
                    for pair in ordered_selected:
                        candidate_name = str(getattr(pair[0], "name", "") or "").strip().lower()
                        if candidate_name in required_names:
                            limited_selected.append(pair)
                        elif kept_optional < allowed_optional:
                            limited_selected.append(pair)
                            kept_optional += 1
                    ordered_selected = limited_selected
                    selected_names = {
                        str(getattr(item, "name", "") or "").strip().lower() for item, _raw in ordered_selected
                    }
                    agent_details_by_name = {
                        str(entry.get("name") or "").strip().lower(): entry
                        for entry in (agent_report.get("selected") or [])
                        if isinstance(entry, dict)
                    }
                    report_selected = []
                    for item, _raw in ordered_selected:
                        selected_name = str(getattr(item, "name", "") or "").strip().lower()
                        detail = match_details.get(selected_name, {})
                        agent_detail = agent_details_by_name.get(selected_name, {})
                        reason = str(agent_detail.get("reason") or rule_reasons.get(selected_name) or "调度 Agent 判定与当前任务匹配")
                        source = (
                            "automatic"
                            if detail.get("required_by_policy")
                            else ("trigger" if detail.get("matched_triggers") else ("explicit" if detail.get("explicitly_requested") else "agent"))
                        )
                        report_selected.append(
                            self._report_item(
                                item,
                                reason=reason,
                                score=rule_scores.get(selected_name, 0),
                                source=source,
                                invocation_policy=str(detail.get("invocation_policy") or "semantic"),
                                matched_triggers=list(detail.get("matched_triggers") or []),
                                required_triggers=list(detail.get("required_triggers") or []),
                                explicitly_requested=bool(detail.get("explicitly_requested")),
                                required_by_policy=bool(detail.get("required_by_policy")),
                            )
                        )
                    agent_not_selected = [
                        self._report_item(
                            item,
                            reason="调度 Agent 根据任务语义判定本轮不需要",
                            source="agent",
                            gate="agent",
                            invocation_policy=str(
                                match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("invocation_policy")
                                or "semantic"
                            ),
                            matched_triggers=list(
                                match_details.get(str(getattr(item, "name", "") or "").strip().lower(), {}).get("matched_triggers")
                                or []
                            ),
                        )
                        for item, _raw in optional_agent_candidates
                        if str(getattr(item, "name", "") or "").strip().lower() not in selected_names
                    ]
                    agent_report = dict(agent_report)
                    agent_report.update(
                        {
                            "selected": report_selected,
                            "skipped": [*gated_skips, *agent_not_selected],
                            "evaluated_count": len(items),
                            "eligible_count": len(scored),
                        }
                    )
                    self.last_report = agent_report
                    return ordered_selected, agent_report
                fallback_report = dict(fallback_report)
                fallback_report["source"] = "rule_after_agent"
                fallback_report["error"] = agent_report.get("error", "")
            except Exception as error:
                fallback_report = dict(fallback_report)
                fallback_report["source"] = "rule_after_agent_error"
                fallback_report["error"] = str(error)[:300]
        self.last_report = fallback_report
        return fallback, fallback_report

    def select(self, items: list[tuple[Any, str]], *, mode: str, user_text: str = "", ai_complete=None) -> list[tuple[Any, str]]:
        selected, _report = self.select_with_report(items, mode=mode, user_text=user_text, ai_complete=ai_complete)
        return selected

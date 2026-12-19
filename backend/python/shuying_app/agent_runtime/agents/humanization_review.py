# -*- coding: utf-8 -*-
"""Small, read-only agent for detecting AI-shaped movie commentary prose."""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from ..contracts import QualityIssue
from shuying_app.features.video_copywriting.generation_targets import (
    split_video_copywriting_dialogue_role_line,
    strip_video_copywriting_dialogue_role_label_from_line,
)


_NON_DIALOGUE_LABEL_RE = re.compile(
    r"增量|逻辑|动机|伏笔|镜头|导演|人物心理|剧情|影评|观后感|金句|感悟|升华|互动|转折|铺垫|悬念|反转"
)
_AI_PATTERN_RULES = {
    "formula_contrast": (
        re.compile(r"不是.{0,24}而是"),
        re.compile(r"你以为.{0,28}(?:其实|可|结果)"),
        re.compile(r"表面.{0,24}(?:其实|但|可|里面)"),
    ),
    "stock_transition": (
        re.compile(r"但问题来了|到这儿还没完|他以为自己稳了|真正的问题(?:不是|在于)"),
        re.compile(r"与此同时|值得注意的是|从某种意义上说|这也意味着"),
    ),
    "empty_depth": (
        re.compile(r"引人深思|不禁让人思考|命运的齿轮|折射出|体现了|象征着"),
        re.compile(r"这场戏.{0,18}(?:关键|有意思|信息很多|信息贼拉多)"),
    ),
    "forced_reaction": (
        re.compile(r"好家伙|贼拉|懵圈|完犊子|这小子"),
    ),
}


class HumanizationFinding(BaseModel):
    category: str = "other"
    anchor: str = ""
    reason: str = ""
    suggestion: str = ""
    severity: str = "warning"


class HumanizationReview(BaseModel):
    passed: bool = True
    score: int = 100
    summary: str = ""
    findings: list[HumanizationFinding] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    source: str = "ai"
    model: str = ""
    provider_key: str = ""


class HumanizationReviewAgent:
    """Review-only sub-agent; all edits are delegated to the targeted repair agent."""

    display_name = "AI味审查 Agent"
    pass_score = 86
    max_findings = 8

    @staticmethod
    def _is_dialogue_line(line: str) -> bool:
        split = split_video_copywriting_dialogue_role_line(line)
        return bool(split and split[1] and not _NON_DIALOGUE_LABEL_RE.search(split[0]))

    @staticmethod
    def _line_body(line: str) -> str:
        return strip_video_copywriting_dialogue_role_label_from_line(line)

    @staticmethod
    def _line_prefix(line: str, width: int = 6) -> str:
        body = HumanizationReviewAgent._line_body(line)
        body = re.sub(r"^[，。！？!?、：:；;\s]+", "", body)
        return body[:width] if len(body) >= width else ""

    def analyze_local(self, script: str, user_instruction: str = "") -> dict[str, Any]:
        current = str(script or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        lines = [line.strip() for line in current.splitlines() if line.strip()]
        line_counts = Counter(lines)
        narration = [
            (index, line)
            for index, line in enumerate(lines)
            if not self._is_dialogue_line(line)
        ]
        lengths = [
            len(re.sub(r"[\s，。！？!?；;：:、‘’“”\"']", "", self._line_body(line)))
            for _index, line in narration
        ]
        pattern_hits: dict[str, list[str]] = {}
        candidate_indexes: set[int] = set()
        for category, patterns in _AI_PATTERN_RULES.items():
            hits = []
            for index, line in narration:
                if any(pattern.search(line) for pattern in patterns):
                    hits.append(line)
                    candidate_indexes.add(index)
            pattern_hits[category] = hits

        prefix_map: dict[str, list[tuple[int, str]]] = {}
        for index, line in narration:
            prefix = self._line_prefix(line)
            if prefix:
                prefix_map.setdefault(prefix, []).append((index, line))
        repeated_starts = {
            prefix: [line for _index, line in values]
            for prefix, values in prefix_map.items()
            if len(values) >= 3
        }
        for values in prefix_map.values():
            if len(values) >= 3:
                candidate_indexes.update(index for index, _line in values)

        required_catchphrases = [
            word
            for word in ("好家伙", "贼拉", "懵圈", "完犊子", "这小子")
            if word in str(user_instruction or "")
        ]
        unique_candidate_anchors = []
        for index in sorted(candidate_indexes):
            line = lines[index]
            if line_counts[line] == 1 and line not in unique_candidate_anchors:
                unique_candidate_anchors.append(line)
            if len(unique_candidate_anchors) >= 24:
                break

        mean_length = statistics.mean(lengths) if lengths else 0.0
        stdev = statistics.pstdev(lengths) if len(lengths) > 1 else 0.0
        return {
            "line_count": len(lines),
            "narration_line_count": len(narration),
            "dialogue_line_count": len(lines) - len(narration),
            "mean_narration_line_length": round(mean_length, 2),
            "line_length_variation": round(stdev / mean_length, 3) if mean_length else 0.0,
            "pattern_counts": {key: len(value) for key, value in pattern_hits.items()},
            "catchphrase_counts": {
                word: current.count(word)
                for word in ("好家伙", "贼拉", "懵圈", "完犊子", "这小子")
                if current.count(word)
            },
            "user_required_catchphrases": required_catchphrases,
            "repeated_line_starts": {
                key: len(value) for key, value in sorted(repeated_starts.items(), key=lambda item: -len(item[1]))[:12]
            },
            "candidate_anchors": unique_candidate_anchors,
            "candidate_indexes": sorted(candidate_indexes),
        }

    def build_review_excerpt(self, script: str, metrics: dict[str, Any], max_chars: int = 18000) -> str:
        lines = [line.strip() for line in str(script or "").replace("\r\n", "\n").splitlines() if line.strip()]
        if not lines:
            return ""
        full = "\n".join(f"L{index + 1:04d}\t{line}" for index, line in enumerate(lines))
        if len(full) <= max_chars:
            return full

        selected = set(range(min(28, len(lines))))
        selected.update(range(max(0, len(lines) - 28), len(lines)))
        for index in metrics.get("candidate_indexes") or []:
            for nearby in (index - 1, index, index + 1):
                if 0 <= nearby < len(lines):
                    selected.add(nearby)
        sample_count = min(54, len(lines))
        if sample_count > 1:
            for sample_index in range(sample_count):
                selected.add(round(sample_index * (len(lines) - 1) / (sample_count - 1)))
        output = []
        used = 0
        for index in sorted(selected):
            item = f"L{index + 1:04d}\t{lines[index]}"
            if output and used + len(item) + 1 > max_chars:
                break
            output.append(item)
            used += len(item) + 1
        return "\n".join(output)

    def build_messages(
        self,
        script: str,
        *,
        user_instruction: str = "",
        humanizer_skill: str = "",
        voice_reference: str = "",
    ) -> list[dict[str, str]]:
        metrics = self.analyze_local(script, user_instruction=user_instruction)
        excerpt = self.build_review_excerpt(script, metrics)
        prompt = f"""你是述影的 AI 味审查 Agent。你只审查电影解说成稿，不改写正文。

审查目标：
一、判断普通解说是否存在模板句成片重复、口癖硬插、假深度、机械转场、句式过度工整、情绪反应失真或聊天机器人套话。
二、判断文案是否像一个真实电影解说博主根据当前剧情自然讲述，而不是模型按规则逐项打卡。
三、用户明确要求的口癖、固定开头、固定结尾、增量标签和排版不能仅因出现而判错；只有堆叠、位置生硬或明显破坏语境时才指出。
四、[角色名]/【角色名】台词是受保护原声，不审查、不修改。角色名、数字、时间线、结局和剧情事实也不是本 Agent 的改写对象。
五、问题必须落到可修改的位置。anchor 必须逐字复制待审正文中的一整行，不能带 L0001 编号，不能使用重复出现的相同行，也不能选角色对白行。
六、最多返回八个最影响真人感的问题。局部略书面但整体自然时应通过，不要为了证明自己有用而硬挑问题。
七、评分达到 {self.pass_score} 且没有明显问题才 passed=true。

当前运行时 humanizer Skill：
{str(humanizer_skill or "未提供")[:3600]}

当前账号/用户口吻参考：
{str(voice_reference or "未提供")[:3600]}

用户本次要求：
{str(user_instruction or "未提供")[:6000]}

本地只读统计：
{json.dumps({key: value for key, value in metrics.items() if key != "candidate_indexes"}, ensure_ascii=False)}

待审正文，行号只用于定位，anchor 中不要包含行号：
{excerpt}

只输出 JSON：
{{
  "score": 0,
  "passed": false,
  "summary": "一句话判断",
  "issues": [
    {{
      "category": "template_repetition|forced_catchphrase|fake_depth|mechanical_transition|uniform_rhythm|chatbot_artifact|other",
      "anchor": "逐字复制的一整行原文",
      "reason": "为什么这行显得像 AI",
      "suggestion": "只改表达、不改事实的方向",
      "severity": "error|warning"
    }}
  ]
}}"""
        return [
            {
                "role": "system",
                "content": "你是述影 AI 味审查 Agent，只输出 JSON 审查结果，禁止重写正文。",
            },
            {"role": "user", "content": prompt},
        ]

    @staticmethod
    def _parse_json(raw: Any) -> dict[str, Any]:
        text = str(raw or "").strip()
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return {}
        try:
            data = json.loads(match.group(0))
        except (TypeError, ValueError, json.JSONDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def normalize_review(
        self,
        raw: Any,
        script: str,
        *,
        user_instruction: str = "",
        source: str = "ai",
    ) -> HumanizationReview:
        data = raw if isinstance(raw, dict) else self._parse_json(raw)
        metrics = self.analyze_local(script, user_instruction=user_instruction)
        current = str(script or "").replace("\r\n", "\n")
        try:
            score = max(0, min(100, int(round(float(data.get("score", 0))))))
        except (TypeError, ValueError):
            score = 0
        findings = []
        for item in data.get("issues") or data.get("findings") or []:
            if not isinstance(item, dict):
                continue
            anchor = str(item.get("anchor") or "").strip()
            if not anchor or current.count(anchor) != 1 or self._is_dialogue_line(anchor):
                continue
            severity = str(item.get("severity") or "warning").strip().lower()
            if severity in {"high", "critical", "fail"}:
                severity = "error"
            elif severity not in {"error", "warning"}:
                severity = "warning"
            findings.append(
                HumanizationFinding(
                    category=str(item.get("category") or "other").strip()[:60] or "other",
                    anchor=anchor,
                    reason=str(item.get("reason") or item.get("detail") or "表达仍有明显 AI 模板感").strip()[:300],
                    suggestion=str(item.get("suggestion") or item.get("repair") or "只重组当前句表达，保留全部事实和专名").strip()[:300],
                    severity=severity,
                )
            )
            if len(findings) >= self.max_findings:
                break
        passed = bool(data.get("passed")) and score >= self.pass_score
        if any(item.severity == "error" for item in findings):
            passed = False
        return HumanizationReview(
            passed=passed,
            score=score,
            summary=str(data.get("summary") or data.get("reason") or "").strip()[:400],
            findings=findings,
            metrics=metrics,
            source=source,
        )

    def fallback_review(self, script: str, *, user_instruction: str = "") -> HumanizationReview:
        metrics = self.analyze_local(script, user_instruction=user_instruction)
        narration_count = max(int(metrics.get("narration_line_count") or 0), 1)
        required = set(metrics.get("user_required_catchphrases") or [])
        findings = []
        score = 100

        adaptive_pattern_limit = max(2, round(narration_count / 85))
        for category, count in (metrics.get("pattern_counts") or {}).items():
            limit = adaptive_pattern_limit
            if category == "forced_reaction" and required:
                limit = max(limit * 3, len(required) * 2)
            if int(count or 0) <= limit:
                continue
            score -= min(22, (int(count) - limit) * 3)
            for anchor in metrics.get("candidate_anchors") or []:
                if any(pattern.search(anchor) for pattern in _AI_PATTERN_RULES.get(category, ())):
                    findings.append(
                        HumanizationFinding(
                            category=category,
                            anchor=anchor,
                            reason="同类句式或口癖在全文出现过密，读起来像按模板打卡。",
                            suggestion="保留当前剧情事实，改用贴住动作和人物反应的自然说法。",
                            severity="error" if int(count) > limit * 2 else "warning",
                        )
                    )
                    break

        repeated = metrics.get("repeated_line_starts") or {}
        repeated_limit = max(3, round(narration_count / 70))
        if any(int(count or 0) > repeated_limit for count in repeated.values()):
            score -= 12
        variation = float(metrics.get("line_length_variation") or 0.0)
        if narration_count >= 24 and variation < 0.24:
            score -= 8
        findings = findings[: self.max_findings]
        passed = score >= self.pass_score and not any(item.severity == "error" for item in findings)
        return HumanizationReview(
            passed=passed,
            score=max(0, score),
            summary="本地规则兜底审查通过。" if passed else "本地规则发现明显重复模板或节奏过度一致。",
            findings=findings,
            metrics=metrics,
            source="local_fallback",
        )

    @staticmethod
    def to_quality_issues(review: HumanizationReview) -> list[QualityIssue]:
        if review.passed:
            return []
        return [
            QualityIssue(
                code="humanization",
                message=f"AI味审查：{item.reason}",
                severity="error",
                location=item.anchor,
                expected="保留全部剧情事实、角色名、数字和标签，仅把当前句改成自然真人口播",
                actual=item.category,
                repair_action=item.suggestion or "只替换当前唯一原句，不增删剧情，不修改对白。",
            )
            for item in review.findings
            if item.anchor
        ]

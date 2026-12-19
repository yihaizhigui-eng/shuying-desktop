# -*- coding: utf-8 -*-
"""Shared quality agent that normalizes component results into one report."""

from __future__ import annotations

from typing import Any

from ..contracts import AgentComponent, AgentRequirements, QualityIssue, QualityReport
from shuying_app.features.merge import audit_merge_ending, audit_merge_originality
from shuying_app.features.selected.quality_contract import evaluate_selected_semantic_metrics


class QualityReviewAgent:
    display_name = "统一质检 Agent"

    @staticmethod
    def _number(value: Any) -> float | None:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _boolean(value: Any) -> bool | None:
        if isinstance(value, bool):
            return value
        if value in (None, ""):
            return None
        text = str(value).strip().lower()
        if text in {"1", "true", "yes", "y", "ok", "pass", "passed", "是", "已", "已追加", "通过"}:
            return True
        if text in {"0", "false", "no", "n", "fail", "failed", "否", "未", "未追加", "不通过"}:
            return False
        return None

    @staticmethod
    def _outside(value: float, low: float | None, high: float | None) -> bool:
        return (low is not None and value < low) or (high is not None and value > high)

    @staticmethod
    def _ratio_bounds_with_exact_upper_tolerance(
        low: float | None,
        high: float | None,
        *,
        tolerance: float = 2.0,
    ) -> tuple[float | None, float | None]:
        if low is None or high is None:
            return low, high
        try:
            low_value = float(low)
            high_value = float(high)
        except (TypeError, ValueError):
            return low, high
        if abs(low_value - high_value) <= 0.0001:
            return low_value, high_value + max(0.0, float(tolerance or 0.0))
        return low_value, high_value

    @staticmethod
    def _range_text(low: float | None, high: float | None, suffix: str = "") -> str:
        def part(value: float | None) -> str:
            return f"{value:g}" if value is not None else "不限"

        if low is None and high is None:
            return ""
        if low == high:
            return f"{low:g}{suffix}"
        return f"{part(low)}-{part(high)}{suffix}"

    @staticmethod
    def _semantic_ratio_severity(component: AgentComponent | str) -> str:
        return "error"

    def review(
        self,
        component: AgentComponent,
        success: bool,
        payload: Any,
        requirements: AgentRequirements | dict[str, Any] | None = None,
    ) -> QualityReport:
        if isinstance(requirements, dict):
            requirements = AgentRequirements.model_validate(requirements)
        requirements = requirements or AgentRequirements()
        if not success:
            return QualityReport(
                passed=False,
                issues=[
                    QualityIssue(
                        code="component_failed",
                        message=str(payload or "组件任务执行失败")[:500],
                        severity="error",
                        location="组件主流程",
                        expected="成功生成可交付结果",
                        actual="任务失败",
                        repair_action="保留已成功结果；本轮只记录组件未返回正文。",
                    )
                ],
            )
        if not isinstance(payload, dict):
            return QualityReport(passed=True)

        issues: list[QualityIssue] = []
        nested_metrics = payload.get("metrics") if isinstance(payload.get("metrics"), dict) else {}

        def payload_value(*keys: str) -> Any:
            for key in keys:
                if key in payload and payload.get(key) not in (None, ""):
                    return payload.get(key)
                if key in nested_metrics and nested_metrics.get(key) not in (None, ""):
                    return nested_metrics.get(key)
            return None

        metrics = {}
        for key in (
            "word_count",
            "effective_word_count",
            "similarity",
            "increment_ratio",
            "dialogue_ratio",
            "source_dialogue_ratio",
            "ending_type",
            "ending_char_count",
            "main_control_ratio",
            "secondary_material_ratio",
            "front_structure_preserve_ratio",
            "tail_rewrite_ratio",
            "secondary_story_aligned",
            "secondary_coverage_override",
            "shuying_ending_appended",
            "merge_ending_chars",
            "mergeEndingChars",
            "merge_ending_has_closure_cue",
            "mergeEndingHasClosureCue",
        ):
            value = payload_value(key)
            if value is not None:
                metrics[key] = value

        word_count = self._number(payload_value("effective_word_count", "effectiveWordCount"))
        if word_count is None:
            word_count = self._number(payload_value("word_count", "wordCount"))
        word_low = float(requirements.word_min) if requirements.word_min is not None else None
        word_high = float(requirements.word_max) if requirements.word_max is not None else None
        if requirements.word_exact is not None:
            tolerance = max(0, int(payload_value("word_tolerance", "wordTolerance") or 0))
            word_low = float(requirements.word_exact - tolerance)
            word_high = float(requirements.word_exact + tolerance)
        if word_count is not None and self._outside(word_count, word_low, word_high):
            is_word_over = word_high is not None and word_count > word_high
            length_advisory_components = {
                AgentComponent.VIDEO_COPYWRITING,
                AgentComponent.SELECTED,
                AgentComponent.MERGE,
                AgentComponent.WASH,
            }
            is_length_advisory_component = (
                component in length_advisory_components
                or str(component) in {item.value for item in length_advisory_components}
            )
            # Writing length is a model-owned preference, not a software
            # acceptance gate.  Record both under- and over-target results as
            # warnings so a deviation cannot fail, repair, or block delivery.
            word_issue_severity = (
                "warning"
                if is_length_advisory_component
                else ("error" if not is_word_over else "warning")
            )
            message = "有效正文字数略超出任务单要求" if is_word_over else "有效正文字数未达到任务单要求"
            repair_action = (
                "文案已完整生成，字数仅作透明提醒；不因偏离压缩、补写、重试或阻止交付。"
                if is_length_advisory_component
                else (
                    "文案已完整生成，可展示为黄色提醒；用户需要更贴近字数时再压缩低信息句。"
                    if is_word_over
                    else "只在对应剧情节点分散补写，不得整篇重写。"
                )
            )
            issues.append(
                QualityIssue(
                    code="word_count",
                    message=message,
                    severity=word_issue_severity,
                    location="全文容量",
                    expected=self._range_text(word_low, word_high, "字"),
                    actual=f"{word_count:g}字",
                    repair_action=repair_action,
                )
            )

        ending_low = (
            float(requirements.ending_word_min)
            if requirements.ending_word_min is not None
            else None
        )
        ending_high = (
            float(requirements.ending_word_max)
            if requirements.ending_word_max is not None
            else None
        )
        ending_count = self._number(payload_value("ending_char_count", "endingCharCount"))
        ending_pending = bool(payload_value("ending_pending", "endingPending"))
        if requirements.ending_type and ending_count is None and not ending_pending:
            issues.append(
                QualityIssue(
                    code="ending_word_count_missing",
                    message="结尾任务已启用，但组件没有返回独立结尾字数",
                    severity="error",
                    location="独立结尾区域",
                    expected=self._range_text(ending_low, ending_high, "字"),
                    actual="未获取",
                    repair_action="只重新提取或生成结尾区域，不得改动剧情正文。",
                )
            )
        elif ending_count is not None and self._outside(ending_count, ending_low, ending_high):
            issues.append(
                QualityIssue(
                    code="ending_word_count",
                    message="独立结尾字数偏离参考范围",
                    severity="warning",
                    location="独立结尾区域",
                    expected=self._range_text(ending_low, ending_high, "字"),
                    actual=f"{ending_count:g}字",
                    repair_action="字数仅作透明提醒；保留模型原生成结尾，不因偏离重写、补写、截断、重试或阻止交付。",
                )
            )

        increment_ratio = self._number(payload_value("increment_ratio", "incrementRatio"))
        increment_low = requirements.increment_ratio_min
        increment_high = requirements.increment_ratio_max
        increment_low, increment_high = self._ratio_bounds_with_exact_upper_tolerance(
            increment_low,
            increment_high,
        )
        semantic_ratio_severity = self._semantic_ratio_severity(component)
        ratio_metrics_required = self._boolean(payload_value("ratio_metrics_required", "ratioMetricsRequired"))
        is_video_copywriting = (
            component == AgentComponent.VIDEO_COPYWRITING
            or str(component) == AgentComponent.VIDEO_COPYWRITING.value
        )
        if increment_ratio is not None and self._outside(increment_ratio, increment_low, increment_high):
            issues.append(
                QualityIssue(
                    code="increment_ratio",
                    message="模型返回的语义增量占比未达标",
                    severity=semantic_ratio_severity,
                    location="全文分散增量位置",
                    expected=self._range_text(increment_low, increment_high, "%"),
                    actual=f"{increment_ratio:g}%",
                    repair_action="只调整贴住当前剧情事实的理解句：偏低时补具体剧情缺口，偏高时压缩无证、重复或空泛解释。",
                )
            )
        elif (
            increment_ratio is None
            and (increment_low is not None or increment_high is not None)
            and not (is_video_copywriting and ratio_metrics_required is False)
        ):
            issues.append(
                QualityIssue(
                    code="increment_ratio_missing",
                    message="模型没有返回语义增量占比",
                    severity=semantic_ratio_severity,
                    location="软件内部统计块",
                    expected=self._range_text(increment_low, increment_high, "%"),
                    actual="未获取",
                    repair_action="只记录模型未返回语义统计；不用本地关键词估算，不二次补取，不改正文。",
                )
            )

        is_selected = component == AgentComponent.SELECTED or str(component) == AgentComponent.SELECTED.value
        if is_selected:
            semantic_audit_available = self._boolean(
                payload_value("semantic_audit_available", "semanticAuditAvailable")
            )
            if semantic_audit_available is not True:
                issues.append(
                    QualityIssue(
                        code="selected_semantic_audit_missing",
                        message="精选成稿没有取得独立语义审计结果",
                        severity="error",
                        location="精选独立语义审计",
                        expected="独立复核增量占比、深度、分布和剧情锚点覆盖",
                        actual="未获取",
                        repair_action="保留预览但不标记为可导出；重新生成并完成独立审计。",
                    )
                )
            else:
                semantic_metrics = dict(payload) if isinstance(payload, dict) else {}
                audit_payload = payload_value("semantic_audit", "semanticAudit")
                if isinstance(audit_payload, dict):
                    semantic_metrics.update(audit_payload)
                semantic_passed, semantic_issues = evaluate_selected_semantic_metrics(semantic_metrics)
                metrics.update(
                    {
                        key: semantic_metrics.get(key)
                        for key in (
                            "deep_increment_ratio",
                            "increment_depth_score",
                            "increment_distribution_score",
                            "anchor_coverage_ratio",
                            "generic_commentary_ratio",
                            "semantic_audit_confidence",
                        )
                        if semantic_metrics.get(key) is not None
                    }
                )
                if not semantic_passed:
                    issues.append(
                        QualityIssue(
                            code="selected_semantic_depth",
                            message="精选增量深度硬门禁未通过：" + "；".join(semantic_issues[:5]),
                            severity="error",
                            location="全文关键事件簇",
                            expected="35%-40% 有效增量，且硬深度、四要素、分布和锚点覆盖同时达标",
                            actual="；".join(semantic_issues[:5]),
                            repair_action="重新生成整篇精选稿，优先补具体剧情缺口：剧情锚点、推理动作和观看收益必须同时成立。",
                        )
                    )

        dialogue_ratio = self._number(payload_value("dialogue_ratio", "dialogueRatio"))
        source_dialogue_ratio = self._number(payload_value("source_dialogue_ratio", "sourceDialogueRatio"))
        dialogue_low = requirements.original_ratio_min
        dialogue_high = requirements.original_ratio_max
        has_explicit_dialogue_requirement = dialogue_low is not None or dialogue_high is not None
        if dialogue_low is None and dialogue_high is None and source_dialogue_ratio is not None:
            tolerance = float(payload_value("dialogue_ratio_tolerance", "dialogueRatioTolerance") or 1.5)
            expected_dialogue_ratio = source_dialogue_ratio
            if is_selected:
                source_chars = self._number(payload_value("source_chars", "sourceChars"))
                if source_chars is not None and source_chars > 0 and word_count is not None and word_count > 0:
                    expected_dialogue_ratio = source_dialogue_ratio * source_chars / word_count
                    metrics["expected_dialogue_ratio_after_growth"] = expected_dialogue_ratio
            dialogue_low = max(0.0, expected_dialogue_ratio - tolerance)
            dialogue_high = expected_dialogue_ratio + tolerance
        elif has_explicit_dialogue_requirement:
            dialogue_low, dialogue_high = self._ratio_bounds_with_exact_upper_tolerance(
                dialogue_low,
                dialogue_high,
            )
        if dialogue_ratio is not None and self._outside(dialogue_ratio, dialogue_low, dialogue_high):
            issues.append(
                QualityIssue(
                    code="original_ratio",
                    message="模型返回的原片/真实对白占比未达标",
                    severity=semantic_ratio_severity,
                    location="原片对白分布",
                    expected=self._range_text(dialogue_low, dialogue_high, "%"),
                    actual=f"{dialogue_ratio:g}%",
                    repair_action="只在原剧情节点取舍已验证对白；不得编台词、改台词或跨场搬运。",
                )
            )
        elif (
            dialogue_ratio is None
            and (
                dialogue_low is not None
                or dialogue_high is not None
                or component in {AgentComponent.SELECTED, AgentComponent.WASH}
            )
            and not (is_video_copywriting and ratio_metrics_required is False)
        ):
            issues.append(
                QualityIssue(
                    code="original_ratio_missing",
                    message="模型没有返回原片/真实对白占比",
                    severity=semantic_ratio_severity,
                    location="软件内部统计块",
                    expected=(
                        self._range_text(dialogue_low, dialogue_high, "%")
                        or "返回 source_dialogue_ratio 与 dialogue_ratio"
                    ),
                    actual="未获取",
                    repair_action="只记录模型未返回语义统计；不用本地关键词估算，不二次补取，不改正文。",
                )
            )
        elif (
            component in {AgentComponent.VIDEO_COPYWRITING, AgentComponent.SELECTED, AgentComponent.WASH}
            and source_dialogue_ratio is None
            and not (is_video_copywriting and ratio_metrics_required is False)
        ):
            issues.append(
                QualityIssue(
                    code="original_ratio_missing",
                    message="模型没有返回原稿真实对白占比",
                    severity=semantic_ratio_severity,
                    location="软件内部统计块",
                    expected="同时返回 source_dialogue_ratio 与 dialogue_ratio",
                    actual="source_dialogue_ratio 未获取",
                    repair_action="只记录模型未返回语义统计；不二次补取，不改正文。",
                )
            )

        if component == AgentComponent.MERGE:
            secondary_coverage_override = self._boolean(
                payload_value("secondary_coverage_override", "secondaryCoverageOverride")
            ) is True
            merge_specs = (
                (
                    "main_control_ratio",
                    ("main_control_ratio", "mainControlRatio"),
                    requirements.main_control_ratio_min if requirements.main_control_ratio_min is not None else 68.0,
                    requirements.main_control_ratio_max if requirements.main_control_ratio_max is not None else 72.0,
                    "主文案控制比例",
                    "主文案必须控制框架、时间线、人物关系和核心语义。",
                ),
                (
                    "secondary_material_ratio",
                    ("secondary_material_ratio", "secondaryMaterialRatio"),
                    requirements.secondary_material_ratio_min if requirements.secondary_material_ratio_min is not None else 28.0,
                    requirements.secondary_material_ratio_max if requirements.secondary_material_ratio_max is not None else 32.0,
                    "辅文案素材比例",
                    "辅文案只能作为受控第二参考素材，不能整篇混合。",
                ),
                (
                    "front_structure_preserve_ratio",
                    ("front_structure_preserve_ratio", "frontStructurePreserveRatio"),
                    requirements.front_structure_preserve_ratio_min if requirements.front_structure_preserve_ratio_min is not None else 60.0,
                    requirements.front_structure_preserve_ratio_max if requirements.front_structure_preserve_ratio_max is not None else 70.0,
                    "前段结构保留比例",
                    "成稿前段必须按主文案结构稳定推进。",
                ),
                (
                    "tail_rewrite_ratio",
                    ("tail_rewrite_ratio", "tailRewriteRatio"),
                    requirements.tail_rewrite_ratio_min if requirements.tail_rewrite_ratio_min is not None else 80.0,
                    requirements.tail_rewrite_ratio_max if requirements.tail_rewrite_ratio_max is not None else 100.0,
                    "尾段重写比例",
                    "尾段和述影专用结尾必须实质重写。",
                ),
            )
            for code, keys, low, high, label, repair_action in merge_specs:
                value = self._number(payload_value(*keys))
                expected = self._range_text(low, high, "%") if high < 100 else f"不低于 {low:g}%"
                if value is None:
                    issues.append(
                        QualityIssue(
                            code=f"{code}_missing",
                            message=f"模型没有返回{label}",
                            severity="error",
                            location="二合一主控统计块",
                            expected=expected,
                            actual="未获取",
                            repair_action="只记录模型未返回二合一主控统计；不二次补取，不改正文。",
                        )
                    )
                    continue
                metrics[code] = value
                allow_secondary_gap_coverage = (
                    code == "secondary_material_ratio"
                    and secondary_coverage_override
                    and value > high
                )
                if self._outside(value, low, high) and not allow_secondary_gap_coverage:
                    issues.append(
                        QualityIssue(
                            code=code,
                            message=f"{label}未达标",
                            severity="error",
                            location="二合一主控统计块",
                            expected=expected,
                            actual=f"{value:g}%",
                            repair_action=repair_action,
                        )
                    )
            merge_bool_specs = (
                (
                    "secondary_story_aligned",
                    ("secondary_story_aligned", "secondaryStoryAligned"),
                    "B稿剧情节点对齐",
                    "辅文案必须只取与剧情资料同一节点匹配的内容；可分散补缺，不能跨段乱拼或整篇混入。",
                ),
                (
                    "shuying_ending_appended",
                    ("shuying_ending_appended", "shuyingEndingAppended"),
                    "述影专用结尾",
                    "成稿尾段之后必须追加述影专用结尾。",
                ),
            )
            for code, keys, label, repair_action in merge_bool_specs:
                value = self._boolean(payload_value(*keys))
                if value is not None:
                    metrics[code] = value
                if value is True:
                    continue
                issues.append(
                    QualityIssue(
                        code=f"{code}_missing" if value is None else code,
                        message=f"{label}未返回" if value is None else f"{label}未达标",
                        severity="error",
                        location="二合一主控统计块",
                        expected="true",
                        actual="未获取" if value is None else "false",
                        repair_action=repair_action,
                    )
                )
            main_text = str(payload_value("source_text", "sourceText", "main_text", "mainText") or "").strip()
            secondary_text = str(
                payload_value("secondary_text", "secondaryText", "referenceText", "assistText", "secondary") or ""
            ).strip()
            result_text = str(payload_value("text", "result_text", "resultText", "body_text", "bodyText") or "").strip()
            if main_text and secondary_text and result_text:
                originality_report = audit_merge_originality(
                    main_text=main_text,
                    secondary_text=secondary_text,
                    result_text=result_text,
                )
                originality_metrics = originality_report.get("metrics") if isinstance(originality_report.get("metrics"), dict) else {}
                metrics.update(originality_metrics)
                for raw_issue in originality_report.get("issues") or []:
                    try:
                        issue = QualityIssue.model_validate(raw_issue)
                    except Exception:
                        continue
                    if issue.code not in {item.code for item in issues}:
                        issues.append(issue)
            if result_text:
                ending_report = audit_merge_ending(result_text)
                ending_metrics = ending_report.get("metrics") if isinstance(ending_report.get("metrics"), dict) else {}
                metrics.update(ending_metrics)
                existing_codes = {item.code for item in issues}
                for raw_issue in ending_report.get("issues") or []:
                    try:
                        issue = QualityIssue.model_validate(raw_issue)
                    except Exception:
                        continue
                    if issue.code not in existing_codes:
                        issues.append(issue)
                        existing_codes.add(issue.code)

        similarity = self._number(payload_value("similarity", "similarity_percent", "similarityPercent"))
        if similarity is not None and requirements.similarity_limit is not None and similarity > requirements.similarity_limit:
            issues.append(
                QualityIssue(
                    code="similarity",
                    message="本地相似度超过任务单上限",
                    severity="error",
                    location="普通解说高相似句",
                    expected=f"不超过 {requirements.similarity_limit:g}%",
                    actual=f"{similarity:g}%",
                    repair_action="只改高相似普通解说句的骨架和切入角度，真实对白保持不变。",
                )
            )

        issue_fields = (
            ("length_issue", "word_count", "字数检查", "error", "全文容量", "只在对应剧情节点定点增删。"),
            ("density_issue", "density", "叙事密度检查", "warning", "剧情拍点", "压缩空泛分析，补回被概括的重要动作和因果。"),
            ("ending_repair_reason", "ending", "结尾检查", "error", "全文结尾", "只替换或补齐结尾范围，不动前文。"),
            ("increment_repair_reason", "increment", "增量检查", "warning", "语义统计", "只记录只读评估返回的增量问题，不改正文。"),
        )
        existing_codes = {item.code for item in issues}
        for field, code, label, severity, location, repair_action in issue_fields:
            message = str(payload_value(field) or "").strip()
            if message and code not in existing_codes:
                issue_severity = severity
                if field == "length_issue" and component in {
                    AgentComponent.SELECTED,
                    AgentComponent.MERGE,
                    AgentComponent.WASH,
                    AgentComponent.VIDEO_COPYWRITING,
                }:
                    issue_severity = "warning"
                issues.append(
                    QualityIssue(
                        code=code,
                        message=f"{label}：{message[:500]}",
                        severity=issue_severity,
                        location=location,
                        repair_action=repair_action,
                    )
                )
        for raw_issue in payload.get("quality_issues") or []:
            try:
                issue = raw_issue if isinstance(raw_issue, QualityIssue) else QualityIssue.model_validate(raw_issue)
            except Exception:
                continue
            if issue.code not in {item.code for item in issues}:
                issues.append(issue)
        return QualityReport(
            passed=not any(item.severity == "error" for item in issues),
            issues=issues,
            metrics=metrics,
            repair_rounds=int(payload.get("repair_rounds", 0) or 0),
        )

    @staticmethod
    def repairable_issues(report: QualityReport) -> list[QualityIssue]:
        repairable_codes = {
            "word_count",
            "length",
            "increment_ratio",
            "increment_ratio_missing",
            "original_ratio",
            "original_ratio_missing",
            "similarity",
            "ending",
            "ending_word_count_missing",
            "main_control_ratio",
            "main_control_ratio_missing",
            "secondary_material_ratio",
            "secondary_material_ratio_missing",
            "front_structure_preserve_ratio",
            "front_structure_preserve_ratio_missing",
            "tail_rewrite_ratio",
            "tail_rewrite_ratio_missing",
            "secondary_story_aligned",
            "secondary_story_aligned_missing",
            "shuying_ending_appended",
            "shuying_ending_appended_missing",
            "merge_ending_too_short",
            "merge_ending_forbidden_interaction",
            "merge_ending_internal_terms",
            "merge_ending_weak_closure",
            "merge_ending_missing_summary_elevation",
            "merge_ending_missing_full_summary",
            "merge_ending_missing_emotional_elevation",
            "merge_ending_weak_continuity",
            "main_verbatim_overlap",
            "secondary_verbatim_overlap",
            "story_coverage",
            "dialogue_evidence",
            "format",
            "humanization",
            "user_requirement",
        }
        return [
            issue
            for issue in report.issues
            if issue.severity == "error" and issue.code in repairable_codes
        ]

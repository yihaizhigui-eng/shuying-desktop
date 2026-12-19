# -*- coding: utf-8 -*-
"""Safe, anchor-based targeted repairs for generated scripts."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from shuying_app.features.video_copywriting.generation_targets import (
    split_video_copywriting_dialogue_role_line,
)

from .contracts import AgentComponent, QualityIssue, RepairPlan
from .prompting import build_agent_task_contract_block


@dataclass
class RepairApplyResult:
    text: str
    applied: int = 0
    rejected: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)


def extract_verified_dialogue_lines(text: str, max_items: int = 180) -> list[str]:
    """Return exact source dialogue lines that a repair is allowed to reuse."""
    invalid_roles = {"角色名", "说话人", "未确认", "待确认", "未知"}
    result: list[str] = []
    for raw_line in str(text or "").replace("\r\n", "\n").splitlines():
        line = str(raw_line or "").strip()
        split = split_video_copywriting_dialogue_role_line(line)
        if not split:
            continue
        role = str(split[0] or "").strip()
        body = str(split[1] or "").strip()
        if not role or role in invalid_roles or not body:
            continue
        verified = f"[{role}]{body}"
        if verified not in result:
            result.append(verified)
        if len(result) >= max(1, int(max_items or 1)):
            break
    return result


def build_targeted_repair_messages(
    component: AgentComponent | str,
    text: str,
    issues: list[QualityIssue | dict[str, Any]],
    *,
    context: dict[str, Any] | None = None,
    user_instruction: str = "",
    verified_dialogue_lines: list[str] | tuple[str, ...] | None = None,
    evidence_reference: str = "",
) -> list[dict[str, str]]:
    component_enum = component if isinstance(component, AgentComponent) else AgentComponent(str(component))
    normalized = []
    for item in issues:
        issue = item if isinstance(item, QualityIssue) else QualityIssue.model_validate(item)
        normalized.append(
            {
                "code": issue.code,
                "问题类型": issue.message,
                "严重程度": issue.severity,
                "具体位置": issue.location,
                "目标值": issue.expected,
                "当前值": issue.actual,
                "修复方式": issue.repair_action,
            }
        )
    issue_codes = {str(item.get("code") or "").strip() for item in normalized}
    task_contract = build_agent_task_contract_block(
        context,
        component_enum,
        user_instruction=user_instruction,
    )
    verified_dialogue = []
    for raw_line in verified_dialogue_lines or ():
        line = str(raw_line or "").replace("\r\n", "\n").strip()
        if line and line not in verified_dialogue:
            verified_dialogue.append(line)
    dialogue_rule = (
        "一、不要修改任何已验证的 [角色名]台词原句，也不要在对白前后紧贴增量。"
        "只有质检项 code=original_ratio 时，才允许从下方证据池原样插入完整对白行；"
        "一个字、标点和角色名都不能改。code=dialogue_evidence 时，如证据池存在同一句台词的正确角色，"
        "只能原样替换成证据池中的完整对白行；否则把不可靠对白改成普通旁白，禁止生成新对白。"
        if verified_dialogue
        else
        "一、不要修改任何已验证的 [角色名]台词原句，也不要在对白前后紧贴增量。"
        "只有质检项 code=dialogue_evidence 时，才允许把该条不可靠对白改成普通旁白，禁止生成新的 [角色名]台词。"
    )
    verified_dialogue_block = ""
    if verified_dialogue:
        verified_dialogue_block = (
            "\n\n可原样使用的对白证据池（仅供 code=original_ratio 插入，或 code=dialogue_evidence 校正角色）：\n"
            + json.dumps(verified_dialogue[:180], ensure_ascii=False)
        )
    instruction_text = str(user_instruction or "").strip()
    sentence_line_rule = ""
    if re.search(r"每句(?:话)?一行|一句一行|一行一句|自然句一行|一个自然句一行", instruction_text):
        sentence_line_rule = "\n六、用户要求一句一行，content 中每个完整自然句必须独占一行；不能把多个句号句挤成一个段落。"
    evidence_text = str(evidence_reference or "").strip()
    evidence_block = ""
    if evidence_text:
        evidence_block = (
            "\n\n完整电影事实证据（只用于补回遗漏剧情和核对位置，禁止把字段名、时间码或审查话写进正文）：\n"
            + evidence_text
        )
    humanizer_skill = str((context or {}).get("humanizer_skill_excerpt") or "").strip()
    humanizer_block = ""
    if "humanization" in issue_codes and humanizer_skill:
        humanizer_block = (
            "\n\n当前运行时去AI味 Skill（只用于理解审查标准，不得覆盖用户原始要求）：\n"
            + humanizer_skill[:3600]
        )
    humanization_rule = ""
    if "humanization" in issue_codes:
        humanization_rule = (
            "\n七、code=humanization 只允许 replace 一整行普通解说。必须保留该行全部剧情事实、人物名、数字、时间、"
            "方括号标签和加粗结构；禁止插入新句、删除原句、修改角色对白或借机扩写观点。"
        )
    prompt = f"""{task_contract}

【本轮只做定点修复】
下面正文已经完成，禁止整篇重写，禁止改变正确剧情、人物关系、时间顺序、真实对白和用户已经满意的句子。
只处理质检表列出的硬问题。每个操作必须用正文里唯一存在的原句或连续原文作为 anchor。

操作类型只有三种：
- insert_before：在 anchor 前插入 content。
- insert_after：在 anchor 后插入 content。
- replace：只把 anchor 替换成 content；需要删除时 content 为空。

    硬规则：
    {dialogue_rule}
    二、补字必须分散到对应剧情位置，不能集中补在结尾。字数不足时，优先根据完整电影事实证据补回遗漏动作、因果、人物关系和剧情节点，禁止靠重复主题、空泛影评或同义反复灌字；删字只删重复解释、空泛分析和低信息描写。
    三、修增量只改与当前剧情事实紧邻的分析句；修相似度只改普通解说句。
    四、最多返回十个操作。不能可靠定位时不要猜，宁可少返回。
    五、只输出 JSON，不输出完整正文、Markdown 或解释。
    六、如果质检问题只有 increment_ratio_missing、original_ratio_missing 或 source_dialogue_ratio 缺失，正文可以原样保留，operations 返回空数组，但 metrics 必须填写完整数字；软件不会在本地替你补算这些比例。{sentence_line_rule}{humanization_rule}

质检表：
{json.dumps(normalized, ensure_ascii=False)}{verified_dialogue_block}

用户原始要求执行边界：
用户原话只用于不冲突的风格、语气和局部修改偏好；如果其中的字数、原文行数、相似度阈值、增量比例、对白格式或输出格式与上方权威任务单/质检表冲突，必须忽略用户原话里的旧指标。

用户本次原始要求：
{instruction_text[:7000] or "无"}{evidence_block}{humanizer_block}

待修正文：
{str(text or '').strip()}

输出格式：
{{
  "operations": [
    {{"operation": "insert_after|insert_before|replace", "anchor": "正文中唯一存在的原文", "content": "修复后的自然口播句", "issue_code": "对应code", "reason": "为什么只改这里"}}
  ],
      "metrics": {{"increment_ratio": 20.0, "dialogue_ratio": 5.0, "source_dialogue_ratio": 5.0}},
      "summary": "本轮定点修复说明"
    }}"""
    return [
        {
            "role": "system",
            "content": "你是述影定点修稿 Agent。只能输出 JSON 补丁，禁止输出或重写整篇正文。",
        },
        {"role": "user", "content": prompt},
    ]


def parse_repair_plan(raw: Any) -> RepairPlan:
    text = str(raw or "").strip()
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return RepairPlan(summary="模型没有返回可解析的定点修复 JSON。")
    try:
        payload = json.loads(match.group(0))
    except (TypeError, ValueError, json.JSONDecodeError):
        return RepairPlan(summary="模型返回的定点修复 JSON 无法解析。")
    try:
        return RepairPlan.model_validate(payload if isinstance(payload, dict) else {})
    except Exception:
        return RepairPlan(summary="模型返回的定点修复操作不符合协议。")


def _contains_dialogue_line(value: str) -> bool:
    return any(
        (split := split_video_copywriting_dialogue_role_line(line)) and split[1]
        for line in str(value or "").splitlines()
    )


def _dialogue_lines(value: str) -> list[str]:
    return [
        str(line or "").strip()
        for line in str(value or "").replace("\r\n", "\n").splitlines()
        if (split := split_video_copywriting_dialogue_role_line(str(line or ""))) and split[1]
    ]


def apply_repair_plan(
    text: str,
    plan: RepairPlan | dict[str, Any],
    *,
    verified_dialogue_lines: list[str] | tuple[str, ...] | None = None,
) -> RepairApplyResult:
    current = str(text or "").replace("\r\n", "\n").strip()
    repair_plan = plan if isinstance(plan, RepairPlan) else RepairPlan.model_validate(plan)
    result = RepairApplyResult(text=current, metrics=dict(repair_plan.metrics or {}))
    verified_dialogue = {
        str(line or "").replace("\r\n", "\n").strip()
        for line in (verified_dialogue_lines or ())
        if str(line or "").strip()
    }
    for index, item in enumerate(repair_plan.operations[:10], start=1):
        operation = str(item.operation or "").strip().lower()
        anchor = str(item.anchor or "").replace("\r\n", "\n").strip()
        content = str(item.content or "").replace("\r\n", "\n").strip()
        if operation not in {"insert_before", "insert_after", "replace"}:
            result.rejected.append(f"第 {index} 项操作类型无效")
            continue
        if not anchor or len(anchor) > 800:
            result.rejected.append(f"第 {index} 项定位文本为空或过长")
            continue
        if current.count(anchor) != 1:
            result.rejected.append(f"第 {index} 项定位文本不是唯一原文")
            continue
        issue_code = str(item.issue_code or "").strip()
        dialogue_repair_allowed = issue_code == "dialogue_evidence"
        original_ratio_repair = issue_code == "original_ratio"
        if issue_code == "humanization":
            if operation != "replace":
                result.rejected.append(f"第 {index} 项去AI味修复不是单行替换")
                continue
            if not content or "\n" in content or _contains_dialogue_line(anchor) or _contains_dialogue_line(content):
                result.rejected.append(f"第 {index} 项去AI味修复试图删行、拆行或修改对白")
                continue
            anchor_label = re.match(r"^(\[[^\]\n]{1,40}\]|【[^】\n]{1,40}】)", anchor)
            content_label = re.match(r"^(\[[^\]\n]{1,40}\]|【[^】\n]{1,40}】)", content)
            if bool(anchor_label) != bool(content_label) or (
                anchor_label and content_label and anchor_label.group(1) != content_label.group(1)
            ):
                result.rejected.append(f"第 {index} 项去AI味修复改变了方括号标签")
                continue
            if anchor.count("**") != content.count("**"):
                result.rejected.append(f"第 {index} 项去AI味修复改变了加粗结构")
                continue
            number_pattern = r"\d+(?:\.\d+)?%?"
            if re.findall(number_pattern, anchor) != re.findall(number_pattern, content):
                result.rejected.append(f"第 {index} 项去AI味修复改变了数字")
                continue
            length_ratio = len(content) / max(len(anchor), 1)
            if not 0.55 <= length_ratio <= 1.8:
                result.rejected.append(f"第 {index} 项去AI味修复改动幅度过大")
                continue
        if operation == "replace" and _contains_dialogue_line(anchor):
            removes_complete_dialogue = original_ratio_repair and not content
            if not dialogue_repair_allowed and not removes_complete_dialogue:
                result.rejected.append(f"第 {index} 项试图修改真实对白")
                continue
        content_dialogue = _dialogue_lines(content)
        if content_dialogue:
            exact_verified_insert = (
                (original_ratio_repair or dialogue_repair_allowed)
                and bool(verified_dialogue)
                and all(line in verified_dialogue for line in content_dialogue)
            )
            if not exact_verified_insert:
                result.rejected.append(f"第 {index} 项试图新增或改写未经验证的真实对白")
                continue
        if operation == "insert_before":
            replacement = f"{content}\n{anchor}" if content else anchor
        elif operation == "insert_after":
            replacement = f"{anchor}\n{content}" if content else anchor
        else:
            replacement = content
        current = current.replace(anchor, replacement, 1)
        result.applied += 1
    result.text = re.sub(r"\n{3,}", "\n\n", current).strip()
    return result

# -*- coding: utf-8 -*-
"""Selected-script AI calls, chunking, and retry helpers."""

from __future__ import annotations

import re
import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.agent_runtime.contracts import AgentComponent
from shuying_app.agent_runtime.prompting import build_agent_quality_protocol_block, build_agent_task_contract_block
from shuying_app.features.ai_metrics import (
    METRICS_END,
    METRICS_START,
    split_script_metrics_block,
    strip_incomplete_script_metrics_block,
)
from shuying_app.features.copywriting_sampling import (
    build_copywriting_expression_freedom_contract,
    new_copywriting_request_sampling,
    resolve_copywriting_temperature,
)
from shuying_app.features.copywriting_quality_floor import audit_copywriting_oral_fragments
from shuying_app.features.four_elements_audit import normalize_audit_metrics
from shuying_app.features.narration_reuse import (
    audit_narration_line_reuse,
)
from shuying_app.features.script_workspace.length_target import get_context_length_range
from shuying_app.features.script_workspace.length_expansion_patch import (
    apply_model_expansion_patch,
    build_expansion_patch_catalog,
)
from shuying_app.features.selected.dialogue_blocks import (
    assemble_dialogue_narration_response,
    audit_protected_dialogue_gap_alignment,
    build_dialogue_narration_plan,
    dialogue_narration_contract,
    dialogue_narration_increment_boundaries,
    dialogue_narration_response_format,
    dialogue_placeholder_contract,
    mask_protected_dialogue_lines,
    parse_protected_dialogue_line,
    protected_dialogue_lines_preserved,
    render_dialogue_narration_preview,
    render_dialogue_placeholders_for_preview,
    restore_dialogue_placeholders,
)
from shuying_app.features.selected.quality_contract import SELECTED_INCREMENT_MAX, SELECTED_INCREMENT_MIN
from shuying_app.services.ai_models import (
    is_gemini_pro_model,
    is_glm_openai_chat_model,
    normalize_ai_model_alias,
)
from shuying_app.services.ai_errors import AINoVisibleTextError, AITransientError
from shuying_app.services.output_length_control import (
    estimate_structured_json_reserve_tokens,
    estimate_visible_text_output_token_budget,
)

_deps = {}

SELECTED_FULL_GENERATION_TASK_KIND = "selected_full_generation"
SELECTED_GLM_VISIBLE_FIRST_MIN_OUTPUT_TOKENS = 12000


def configure_selected_logic_ai_dependencies(**deps):
    _deps.update(deps)
    globals().update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"selected logic dependency not configured: {name}")
    return value


def selected_provider_usage_summary(value):
    """Return only provider-issued integer token totals safe for task events.

    Keep the transport response, text blocks, and any reasoning breakdown out
    of the selected-work context.  The caller needs only aggregate counts to
    distinguish a known billed request from an unknown charge state.
    """

    if not isinstance(value, dict):
        return {}
    summary = {}
    for key in (
        "input_tokens",
        "output_tokens",
        "completion_tokens",
        "total_tokens",
    ):
        raw_value = value.get(key)
        if isinstance(raw_value, bool):
            continue
        try:
            token_count = int(raw_value)
        except (TypeError, ValueError):
            continue
        if isinstance(raw_value, float) and raw_value != token_count:
            continue
        if token_count >= 0:
            summary[key] = token_count
    return summary


class SelectedLogicAIMixin:
    def preserve_increment_labels_for_display(self, text):
        raw_lines = str(text or "").splitlines()
        output = []
        for raw_line in raw_lines:
            line = str(raw_line or "").replace("\u3000", " ").strip()
            if not line:
                output.append("")
                continue
            match = re.match(
                r"^\s*[\[【]\s*(增量|[^\]】\r\n]{1,40}增量)"
                r"(?:[：:][^\]】]*)?\s*[\]】]\s*(.*)$",
                line,
            )
            if not match:
                output.append(line)
                continue
            marker = match.group(1).strip()
            body = match.group(2).strip().lstrip("：:，,、").strip()
            body = re.sub(r"^\*+", "", body).strip()
            body = re.sub(r"\*+$", "", body).strip()
            output.append(f"[{marker}]{body}" if body else f"[{marker}]")
        return "\n".join(output).strip()

    def get_selected_similarity_limit(self):
        try:
            limit = float(WASH_SIMILARITY_LIMIT)
        except (TypeError, ValueError):
            return 50.0
        return limit * 100 if limit <= 1 else limit

    def normalize_selected_model_name(self, model):
        return normalize_ai_model_alias(model)

    def is_selected_gemini_pro_model(self, model):
        return is_gemini_pro_model(model)

    def get_selected_temperature(self, stage, model):
        del model
        if stage in ("body", "body_chunk", "full"):
            return resolve_copywriting_temperature()
        return 0.68

    def get_selected_sampling_options(self, stage, model, source_text="", context=None):
        creative_stage = stage in ("body", "body_chunk", "full")
        if not creative_stage:
            options = new_copywriting_request_sampling(model)
            options["temperature"] = self.get_selected_temperature(stage, model)
            return options
        # The full customer-facing script must use the selected provider's own
        # sampling defaults.  Do not turn source length or creativity hints
        # into hidden API sampler controls.
        del model, source_text, context
        return {}

    def get_selected_output_token_budget(
        self,
        max_chars,
        model="",
        *,
        task_kind="",
        structured_response_format=None,
        structured_json_gap_count=0,
    ):
        """Derive one customer-request budget from its visible output contract.

        The output ceiling belongs to the requested text and JSON shape, not to
        a model-name bucket.  In particular, do not reserve a client-side
        Claude thinking allowance here: native adaptive thinking, when a
        provider enables it, shares this same request-derived ceiling.
        """

        try:
            chars = max(int(max_chars or 0), 1)
        except (TypeError, ValueError):
            chars = 1
        reserve = estimate_structured_json_reserve_tokens(
            structured_response_format,
            model=model or "",
            additional_slot_count=structured_json_gap_count,
        ) if structured_response_format else 0
        budget = estimate_visible_text_output_token_budget(
            chars,
            model=model or "",
            task_kind=task_kind,
            extra_reserve=reserve,
            structured_json=bool(structured_response_format),
        )
        if (
            str(task_kind or "").strip().lower() == SELECTED_FULL_GENERATION_TASK_KIND
            and is_glm_openai_chat_model(model)
        ):
            budget = max(budget, SELECTED_GLM_VISIBLE_FIRST_MIN_OUTPUT_TOKENS)
        return budget

    @staticmethod
    def get_selected_dialogue_narration_planning_chars(
        narration_target,
        narration_max,
        narration_plan=None,
    ):
        """Give a complete ledger response enough room to close its JSON.

        The user length target is advisory for this one-shot workflow.  A
        dialogue ledger still requires one value for every writable B slot, and
        the model may need more narration than the nominal target to explain
        each plot transition.  Plan from the live gap count and source material
        while keeping the expansion bounded to eight times the requested
        narration target; the delivery contract itself remains unchanged.
        """

        def positive(value):
            try:
                return max(int(value or 0), 0)
            except (TypeError, ValueError):
                return 0

        target = max(positive(narration_target), positive(narration_max), 1)
        plan = narration_plan
        gaps = tuple(getattr(plan, "gaps", ()) or ())
        if not gaps:
            return target
        gap_count = len(gaps)
        source_chars = sum(
            max(positive(getattr(gap, "source_chars", 0)), 0)
            for gap in gaps
        )
        # The evidence term keeps long, multi-scene ledgers closable; the
        # multiplier is bounded so a very long source cannot create an
        # unbounded output request.
        evidence_budget = min(
            source_chars,
            max(target * 8, gap_count * 384),
        )
        return max(target, target + evidence_budget)

    def get_selected_visible_first_reasoning_options(self, stage, model, task_kind):
        """Prefer visible text over model-side thinking for full selected drafts."""

        if (
            str(stage or "").strip().lower() == "full"
            and str(task_kind or "").strip().lower() == SELECTED_FULL_GENERATION_TASK_KIND
            and is_glm_openai_chat_model(model)
        ):
            return {"thinking": {"type": "disabled"}}
        return {}

    def get_selected_gemini_output_token_budget(self, target_high, model=""):
        """Compatibility wrapper for callers that previously used a Gemini fork.

        Gemini now uses the same request-derived, model-aware planner as every
        other selected-model route; it no longer has a separate fixed floor.
        """

        return self.get_selected_output_token_budget(
            target_high,
            model=model or "gemini",
            task_kind="selected_full_generation",
        )

    def get_selected_max_tokens(self, stage, source_text, context=None, model=None):
        context = context if isinstance(context, dict) else {}
        chars = len(str(source_text or ""))
        try:
            source_chars = int(context.get("selected_full_source_chars") or 0)
        except (TypeError, ValueError):
            source_chars = 0
        _target_low, target_high = get_context_length_range(source_chars, context)
        requested_chars = target_high if stage == "full" and target_high > 0 else max(chars, source_chars, 1)
        task_kind = SELECTED_FULL_GENERATION_TASK_KIND if stage == "full" else f"selected_{stage or 'generation'}"
        return self.get_selected_output_token_budget(
            requested_chars,
            model=model or "",
            task_kind=task_kind,
        )

    def extract_selected_source_dialogue_roles(self, source_text):
        roles = []
        for raw_line in str(source_text or "").splitlines():
            parsed = parse_protected_dialogue_line(raw_line)
            if parsed is None:
                continue
            role = parsed.role
            if role not in roles:
                roles.append(role)
        return roles

    def normalize_selected_pseudo_dialogue_markers(self, text, source_text):
        source_roles = set(self.extract_selected_source_dialogue_roles(source_text))
        if not source_roles:
            return str(text or "").strip()
        blocked_prefixes = ("增量", "系统", "备注", "旁白", "解说")
        normalized_lines = []
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            parsed = parse_protected_dialogue_line(raw_line)
            if parsed is None:
                normalized_lines.append(line)
                continue
            role, body = parsed.role, parsed.body
            if role in source_roles or any(role.startswith(prefix) for prefix in blocked_prefixes):
                normalized_lines.append(parsed.line)
                continue
            normalized_lines.append(f"{role}，{body.lstrip()}")
        return "\n".join(normalized_lines).strip()

    @staticmethod
    def _compact_selected_semantic_reference(text, max_chars=22000):
        current = str(text or "").strip()
        if len(current) <= max_chars:
            return current
        head_chars = int(max_chars * 0.62)
        tail_chars = max_chars - head_chars
        return f"{current[:head_chars]}\n\n[中段因长度已压缩]\n\n{current[-tail_chars:]}"

    def get_selected_length_repair_action(self, text, context=None):
        _source_chars, target_min, target_max = self.get_selected_length_target_range(context, text)
        current_chars = self.count_wash_text_chars(text)
        # Selected length is advisory. Never schedule local compression,
        # expansion, or a second supplier call for drift outside the target.
        return "", current_chars, target_min, target_max

    @staticmethod
    def get_selected_length_construction_target(context, target_min, target_max):
        """Return the user-entered target, never a value derived from a range edge."""

        context = context if isinstance(context, dict) else {}
        try:
            target_chars = int(context.get("target_chars") or 0)
        except (TypeError, ValueError):
            target_chars = 0
        if target_chars <= 0:
            raise ValueError("精选正文修复缺少用户输入的唯一目标字数。")
        return target_chars

    def build_selected_length_repair_prompt(
        self,
        evidence_text,
        current_text,
        context,
        action,
        current_chars,
        target_min,
        target_max,
        dialogue_plan=None,
    ):
        context = context if isinstance(context, dict) else {}
        construction_target = self.get_selected_length_construction_target(
            context,
            target_min,
            target_max,
        )
        dedicated_ending = bool(
            context.get("selected_requested_tv_ending")
            or context.get("selected_requested_supplement_ending")
            or context.get("tv_ending")
            or context.get("supplement_ending")
        )
        if action == "expand":
            direction = (
                f"当前正文清理旧结尾后只有 {current_chars} 字，低于下限 {target_min} 字。"
                f"用户输入的唯一施工目标是 {construction_target} 字；请围绕这个数字补足正文。"
                f"{target_min}-{target_max} 字只供软件完成后事后验收，不能把下限、上限或区间内其他数字当成第二施工目标。"
                "新增内容必须分散补在现有剧情节点，只补已有事实的动作过程、前后因果、人物动机、关系压力、"
                "选择后果和场景承接；不能集中追加在全文末尾。"
            )
        else:
            direction = (
                f"当前正文有 {current_chars} 字，超过上限 {target_max} 字。"
                f"用户输入的唯一施工目标是 {construction_target} 字；请围绕这个数字压缩正文。"
                f"{target_min}-{target_max} 字只供软件完成后事后验收，不能把下限、上限或区间内其他数字当成第二施工目标。"
                "正文压缩不等于剧情压缩：只压缩同一剧情节点里的重复复述、空泛判断、套话转场、冗余情绪和低信息解释；"
                "当前正文已有的起因、人物行动与选择、直接后果、关系变化、关键决定、反转、对白证据和范围内结果必须逐个保留。"
                "禁止把多场戏、连续行动或一组因果链概括成一句；如果目标字数与剧情闭环确实冲突，宁可保留完整剧情，"
                "也不能删剧情硬凑字数；软件发现压缩质量问题时只会提醒，仍会保留当前成稿并允许导出。"
            )
        narration_reuse_report = context.get("selected_narration_reuse_audit")
        narration_reuse_lines = (
            list(narration_reuse_report.get("reused_lines") or [])
            if isinstance(narration_reuse_report, dict)
            else []
        )
        if narration_reuse_lines:
            reuse_preview = " / ".join(str(line)[:60] for line in narration_reuse_lines[:8])
            direction += (
                " 同一轮还必须修复普通旁白整行照抄：下面点名的原稿旁白不能在修复稿中整行原样出现，"
                "要在保留剧情事实的前提下改叙述角度、句式和承接；锁定对白仍然一字不改。"
                f"待重构行：{reuse_preview}。"
            )
        edit_scope_rule = (
            "点名的复用旁白必须重构叙述角度、句式和承接；除此之外只做完成本轮字数目标所需的局部调整，禁止整篇换骨架。"
            if narration_reuse_lines
            else
            "保持现有剧情顺序、人物称呼、完整自然句口播排版和观看角度；只做完成本轮字数目标所需的局部调整，禁止整篇重写。"
        )
        ending_rule = (
            "软件会在本正文之后单独生成专用结尾。本轮最后八句只能写最后一组新发生的剧情事实、人物动作和直接后果；"
            "禁止回顾全文、概括人物一生、升华主题、总结历史意义、祝福、互动、预告或追加第二个结尾。"
            if dedicated_ending
            else
            "只保留当前正文原有的收束强度，禁止新增第二个结尾、互动、预告或脱离剧情的上价值段。"
        )
        evidence = self._compact_selected_semantic_reference(evidence_text, max_chars=24000)
        if dialogue_plan is not None and getattr(dialogue_plan, "count", 0):
            current = str(getattr(dialogue_plan, "layout_text", "") or "")
            output_rule = (
                "你只执行一次精选正文的目标字数收口。锁定对白只作为剧情证据，"
                "只返回 response schema 要求的 plan_id 与 narration 对象；"
                "narration 对象必须且只能包含这些键：本次 response schema 中列出的对应写作位置；"
                "值只写旁白，不要输出标题、解释、清单、统计块、Markdown 或任何对白；"
                "对象键和 plan_id 只是协议元数据，任何位置编号、协议标签或内部说明都不得复制进字符串值。"
            )
            dialogue_rule = (
                "- 当前只读对白资料中的完整锁定对白只读且只用于理解剧情；"
                "你不得在 narration 对象的任何对应位置值中复写、改写、新增或搬动对白，后端会按对象键装配原稿。"
            )
            ledger_rule = dialogue_narration_contract(
                dialogue_plan,
                total_target=construction_target,
                min_target=target_min,
                max_target=target_max,
            )
        else:
            current = self._compact_selected_semantic_reference(current_text, max_chars=24000)
            output_rule = (
                "你只执行一次精选正文的目标字数收口。输出完整修正后的口播正文，"
                "不要输出标题、解释、清单、JSON、统计块或 Markdown。"
            )
            dialogue_rule = (
                "- 当前正文中所有以 [角色名] 或 【角色名】 开头的对白行都是锁定行，必须逐字、逐条、逐序保留；"
                "不许改写、删除、合并、挪动，也不许新增对白行。"
            )
            ledger_rule = ""
        return f"""{output_rule}

硬合同：
- {direction}
- 事实边界只来自下方剧情证据和当前正文；禁止新增人物、身份、对白、事件、死因、反转、评分、年份或结局。
{dialogue_rule}
- {edit_scope_rule}
- {ending_rule}
- 每个非对白行都必须是一句能独立读通的自然口播；严禁让单个字、单个词或两三个短词独占一行，严禁把同一句的主语、动作、判断和后果拆成连续蹦字行来制造节奏。
- 述影本地按去掉空白后的全部可见字符计数；正文只按用户输入的 {construction_target} 字施工，软件完成后再用 {target_min}-{target_max} 字边界验收。
{ledger_rule}

剧情证据：
{evidence}

当前正文：
{current}"""

    def repair_selected_length_once(self, api, source_text, current_text, selected_model, context):
        action, current_chars, target_min, target_max = self.get_selected_length_repair_action(current_text, context)
        if not action:
            return str(current_text or "").strip(), False
        context = context if isinstance(context, dict) else {}
        construction_target = self.get_selected_length_construction_target(
            context,
            target_min,
            target_max,
        )
        if action == "shrink":
            from shuying_app.features.script_workspace.deterministic_length_compression import (
                compress_low_information_narration,
            )

            compressed, compression_meta = compress_low_information_narration(
                current_text,
                target_min=target_min,
                target_max=target_max,
                count_chars=self.count_wash_text_chars,
                protect_edge_lines=8,
            )
            if compression_meta.get("accepted"):
                compressed = self.normalize_selected_dialogue_format(compressed)
                compressed = self.normalize_increment_blocks_away_from_dialogue(
                    self.normalize_wash_increment_line_breaks(compressed)
                )
                compressed = self.preserve_increment_labels_for_display(compressed)
                compressed = str(compressed or "").strip()
                compressed_chars = self.count_wash_text_chars(compressed)
                if (
                    compressed
                    and target_min <= compressed_chars <= target_max
                    and protected_dialogue_lines_preserved(current_text, compressed)
                ):
                    if isinstance(context, dict):
                        context["selected_length_closeout_strategy"] = "deterministic_local_compression"
                        context["selected_length_compression_meta"] = dict(compression_meta)
                    if hasattr(self, "append_backend_log"):
                        self.append_backend_log(
                            "精选长度本地收口完成："
                            f"{int(compression_meta.get('beforeChars') or current_chars)} -> {compressed_chars} 字。",
                            level="INFO",
                        )
                    return compressed, compressed != str(current_text or "").strip()
        narration_reuse_report = context.get("selected_narration_reuse_audit")
        narration_reuse_pending = bool(
            isinstance(narration_reuse_report, dict)
            and not narration_reuse_report.get("passed", True)
        )
        if action == "expand" and not narration_reuse_pending:
            missing_chars = max(0, construction_target - current_chars)
            needed_min = max(0, target_min - current_chars)
            needed_max = max(0, target_max - current_chars)
            repair_capacity = max(0, target_max - current_chars)
            patch_count = 3 if needed_min >= 700 else (2 if missing_chars > 110 else 1)
            catalog = build_expansion_patch_catalog(
                current_text,
                source_text,
                count_chars=self.count_wash_text_chars,
            )
            anchor_catalog = "\n".join(
                f"{item['id']}｜{item['line']}｜下一行：{item['nextLine']}"
                for item in catalog["anchors"]
            )
            support_catalog = "\n".join(
                f"{item['id']}｜{item['line']}"
                for item in catalog["supports"]
            )
            current = self._compact_selected_semantic_reference(current_text, max_chars=24000)
            patch_prompt = f"""你只给现有精选正文补足缺少的内容，不重写全文。只输出一个 JSON 对象，不要 Markdown、解释或统计。

JSON 格式：
{{"patches":[{{"anchor_id":"A1","support_ids":["S1","S2"],"insert_text":"插在锚点与它的下一行之间的新口播段"}}]}}

硬合同：
- 用户输入的 {construction_target} 字仍是完整正文唯一施工目标；补丁只是修复现有正文，不得再给全部 insert_text、单个 insert_text 或正文差额另设字数施工目标。
- 软件应用全部补丁并组成完整正文后，只用 {target_min}-{target_max} 字做固定浮动记录；该区间不是第二施工目标，也不得瞄准其中的上下限或中点。
- 当前正文 {current_chars} 字，软件记录当前与固定浮动范围的差距；全部 insert_text 不得把这个差距当成独立创作目标，仍只能围绕用户输入的 {construction_target} 字自然贴近。
- 输出 {patch_count} 个补丁。anchor_id 只能从“可用锚点目录”选择，不能自造或重复；软件会把补段准确插在该锚点与目录标明的下一行之间。
- 每个 insert_text 都按锚点处真实缺失的动作、因果或承接自然展开；所有补丁应用后的完整正文要主动贴近用户总目标，但不得把补丁拆成独立字数预算。若需要三个补丁，每个补丁应选不同剧情阶段，分别补动作过程、证据后果或人物选择压力，不能三段重复同一层意思。
- 每个补丁必须提供 1-6 个 support_ids，并从“原稿证据目录”选择；insert_text 的每个判断都必须由这些支持证据直接推出。
- insert_text 只能补当前锚点已有事实的动作过程、直接因果、关系压力、明确风险、选择后果或场景承接；禁止新增人物、事件、对白、结局、评分、年份和无证细节。
- insert_text 的每条非动作句都必须在同一行写明人物名或具体对象、原稿已经发生的动作/对白/命令，以及由它直接推出的后果；禁止只写“他、他们、这一步、真正、其实、所以、不是……而是……”再接抽象判断，空泛评论目标为 0。
- 每个 insert_text 只深化锚点行已经发生的当前事件，禁止提前搬用目录中的下一行或更后面的事件；首句必须自然接住锚点，末句必须能直接接回下一行，不能复述、改写或预告下一行。
- 禁止补写原稿没出现的经历、未说出口的内心独白、额外目的、假设性事故场景、行动路线或具体执行步骤；不能把可能性写成确定事实。
- 新段必须是可直接配音的自然短行，不能写标题、标签、总结、升华、互动、预告或第二个结尾，也不能出现任何 [角色名] 对白。
- insert_text 的每一行都必须自己说完整，禁止以逗号、顿号、冒号或分号结尾；禁止写半句再让下一行补主语、谓语、判断或后果。
- 不改、不删、不重复当前正文，补丁之间不能表达同一层意思。

可用锚点目录：
{anchor_catalog}

原稿证据目录：
{support_catalog}

当前正文：
{current}"""
            patch_response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": "selected_length_expansion_patch",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "patches": {
                                "type": "array",
                                "minItems": patch_count,
                                "maxItems": patch_count,
                                "items": {
                                    "type": "object",
                                    "additionalProperties": False,
                                    "properties": {
                                        "anchor_id": {"type": "string"},
                                        "support_ids": {
                                            "type": "array",
                                            "minItems": 1,
                                            "maxItems": 6,
                                            "items": {"type": "string"},
                                        },
                                        "insert_text": {
                                            "type": "string",
                                        },
                                    },
                                    "required": ["anchor_id", "support_ids", "insert_text"],
                                },
                            }
                        },
                        "required": ["patches"],
                    },
                },
            }
            patch_manager = AIManager(api)
            patch_messages = [
                {
                    "role": "system",
                    "content": "你是述影精选正文的局部扩写编辑。只返回严格 JSON，补写必须受现有证据约束。",
                },
                {"role": "user", "content": patch_prompt},
            ]
            response = patch_manager.chat(
                patch_messages,
                model=self.normalize_selected_model_name(selected_model),
                temperature=0.12,
                max_tokens=self.get_selected_output_token_budget(
                    repair_capacity,
                    selected_model,
                    task_kind="selected_length_repair",
                    structured_response_format=patch_response_format,
                ),
                retries=1,
                retry_delays=(1.5,),
                task_kind="selected_length_repair",
                response_format=patch_response_format,
            )
            raw_patch = api.extract_text(response)
            patched, patch_meta = apply_model_expansion_patch(
                current_text,
                raw_patch,
                target_min=target_min,
                target_max=target_max,
                count_chars=self.count_wash_text_chars,
                support_text=source_text,
            )
            patch_meta = {**dict(patch_meta or {}), "validationRetryAttempted": False}
            if isinstance(context, dict):
                context["selected_length_patch_meta"] = dict(patch_meta or {})
                context["selected_length_closeout_strategy"] = "model_evidence_patch"
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "精选长度补丁校验："
                    f"{str((patch_meta or {}).get('reason') or ('accepted' if (patch_meta or {}).get('accepted') else 'unknown'))}；"
                    f"补丁数 {int((patch_meta or {}).get('patchCount') or 0)}；"
                    f"新增 {int((patch_meta or {}).get('insertedChars') or 0)} 字。",
                    level="INFO" if (patch_meta or {}).get("accepted") else "WARN",
                )
            if not patch_meta.get("accepted"):
                return str(current_text or "").strip(), False
            return patched, patched != str(current_text or "").strip()
        _length_layout, length_dialogue_plan = build_dialogue_narration_plan(
            current_text
        )
        dialogue_ledger_mode = bool(length_dialogue_plan.count)
        if dialogue_ledger_mode and length_dialogue_plan.dialogue_chars > target_max:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "精选长度收口拒绝：锁定对白字数已经超过正文固定浮动记录上沿，无法只靠旁白收口。",
                    level="WARN",
                )
            return str(current_text or "").strip(), False
        prompt = self.build_selected_length_repair_prompt(
            source_text,
            current_text,
            context,
            action,
            current_chars,
            target_min,
            target_max,
            dialogue_plan=length_dialogue_plan if dialogue_ledger_mode else None,
        )
        manager = AIManager(api)
        system_content = (
            "你是述影精选正文的字数收口编辑。只能在现有事实和剧情顺序内做局部增删，"
            "只按用户输入的唯一目标字数施工；记录边界不是第二目标。"
            "压字数只能删重复解释，不能压缩剧情链；非对白必须写成完整自然句，禁止单字、单词或碎词独占一行。"
        )
        call_kwargs = {
            "model": self.normalize_selected_model_name(selected_model),
            "temperature": 0.12,
            "max_tokens": self.get_selected_output_token_budget(
                target_max,
                selected_model,
                task_kind="selected_length_repair",
            ),
            "retries": 1,
            "retry_delays": (1.5,),
            "task_kind": "selected_length_repair",
            "output_length_contract": {
                "target_chars": construction_target,
                "min_chars": target_min,
                "max_chars": target_max,
                "hard_stop": False,
                "task_kind": "selected_length_repair",
                "source": "selected_length_repair",
                "count_mode": "visible_text",
            },
        }
        if dialogue_ledger_mode:
            narration_target = max(
                0,
                construction_target - length_dialogue_plan.dialogue_chars,
            )
            narration_min = max(
                0,
                target_min - length_dialogue_plan.dialogue_chars,
            )
            narration_max = max(
                narration_target,
                target_max - length_dialogue_plan.dialogue_chars,
            )
            system_content += (
                "锁定对白只作只读剧情证据，绝不由模型回传。"
                "只返回严格 JSON：plan_id 原样返回，narration 必须是对象，键必须且只能是本次对应写作位置；"
                "后端会用原稿对白确定性装配完整正文。"
            )
            call_kwargs["task_kind"] = "selected_dialogue_narration_generation"
            response_format = dialogue_narration_response_format(
                length_dialogue_plan,
                provider_compatible=True,
            )
            call_kwargs["response_format"] = response_format
            structured_json_reserve_tokens = estimate_structured_json_reserve_tokens(
                response_format,
                model=selected_model,
                additional_slot_count=len(length_dialogue_plan.gaps),
            )
            narration_capacity = self.get_selected_dialogue_narration_planning_chars(
                narration_target,
                narration_max,
                length_dialogue_plan,
            )
            call_kwargs["max_tokens"] = self.get_selected_output_token_budget(
                narration_capacity,
                selected_model,
                task_kind="selected_dialogue_narration_generation",
                structured_response_format=response_format,
                structured_json_gap_count=len(length_dialogue_plan.gaps),
            )
            if narration_target > 0 and narration_max > 0:
                call_kwargs["output_length_contract"] = {
                    "target_chars": narration_target,
                    "min_chars": max(0, narration_min),
                    "max_chars": max(narration_target, narration_max),
                    "hard_stop": False,
                    "structured_json": True,
                    "structured_json_reserve_tokens": structured_json_reserve_tokens,
                    "structured_json_planning_chars": narration_capacity,
                    "task_kind": "selected_dialogue_narration_generation",
                    "source": "selected_length_repair_dialogue_ledger",
                    "count_mode": "dialogue_narration_blocks",
                }
            else:
                call_kwargs.pop("output_length_contract", None)
        else:
            system_content += "必须锁定全部角色对白，只输出修正后的完整正文。"
        response = manager.chat(
            [
                {
                    "role": "system",
                    "content": system_content,
                },
                {"role": "user", "content": prompt},
            ],
            **call_kwargs,
        )
        raw_repaired = api.extract_text(response)
        if dialogue_ledger_mode:
            repaired, accepted, ledger_reason = assemble_dialogue_narration_response(
                length_dialogue_plan,
                raw_repaired,
            )
            context["selected_length_dialogue_ledger_reason"] = ledger_reason
            context["selected_length_closeout_strategy"] = "dialogue_ledger_narration"
            if not accepted:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(
                        f"精选长度收口对白资料装配拒绝：reason={ledger_reason}。",
                        level="WARN",
                    )
                return str(current_text or "").strip(), False
        else:
            repaired = self.clean_wash_ai_result(raw_repaired)
            repaired, _metrics = split_script_metrics_block(repaired)
            repaired = self.normalize_selected_dialogue_format(repaired)
            repaired = self.normalize_increment_blocks_away_from_dialogue(
                self.normalize_wash_increment_line_breaks(repaired)
            )
            repaired = self.preserve_increment_labels_for_display(repaired)
            repaired = str(repaired or "").strip()
        if not repaired:
            return str(current_text or "").strip(), False

        # Reject the candidate instead of relocating missing dialogue locally:
        # appending a restored line at the end could silently break story order.
        if not protected_dialogue_lines_preserved(current_text, repaired):
            return str(current_text or "").strip(), False
        gap_alignment_report = audit_protected_dialogue_gap_alignment(
            source_text,
            repaired,
        )
        context["selected_length_dialogue_gap_alignment"] = dict(gap_alignment_report)
        if not gap_alignment_report.get("passed", True):
            if hasattr(self, "append_backend_log"):
                preview = "；".join(str(item) for item in gap_alignment_report.get("issues") or [])[:180]
                self.append_backend_log(
                    f"精选长度收口拒绝：锁定对白夹层顺序疑似错位。{preview}",
                    level="WARN",
                )
            return str(current_text or "").strip(), False
        repaired_chars = self.count_wash_text_chars(repaired)
        if not target_min <= repaired_chars <= target_max:
            return str(current_text or "").strip(), False
        if action == "shrink":
            oral_fragment_report = audit_copywriting_oral_fragments(repaired)
            context["selected_length_oral_fragment_audit"] = dict(oral_fragment_report)
            if not oral_fragment_report.get("passed", False):
                if hasattr(self, "append_backend_log"):
                    preview = " / ".join(oral_fragment_report.get("matches") or [])[:180]
                    self.append_backend_log(
                        f"精选压缩稿口播提醒：出现单字、单词或连续碎短行；成稿仍会保留并允许导出。{preview}",
                        level="WARN",
                    )
        if narration_reuse_pending:
            repaired_reuse_report = audit_narration_line_reuse(source_text, repaired)
            if not repaired_reuse_report.get("passed", True):
                return str(current_text or "").strip(), False
        return repaired, repaired != str(current_text or "").strip()

    def call_selected_ai_step(self, api, stage, prompt, selected_model, source_text, rating_context=None, on_delta=None, context=None):
        selected_model = self.normalize_selected_model_name(selected_model)
        dialogue_narration_mode = bool(
            stage == "full" and (context or {}).get("dialogue_narration_mode")
        )
        inline_opening = bool((context or {}).get("supplement_opening"))
        deferred_opening = bool((context or {}).get("selected_requested_supplement_opening"))
        opening_type = str(
            (context or {}).get("selected_requested_opening_type")
            or (context or {}).get("opening_type")
            or "tv"
        ).strip().lower()
        opening_label = "电影补开头" if opening_type == "movie" else "电视剧补开头"
        if inline_opening:
            if opening_type == "movie":
                opening_system_rule = (
                    f"用户已勾选{opening_label}：完成连续剧情正文后，参考样本和当前剧情自由选择陈述、动作、对白后果、冲突、关系、反差、物件、规则、结果铺垫、情绪或可选疑问作为入口，没有必选形式。"
                    "整段按实际缺口补足陌生观众听懂所需的最低人物关系、背景或现场因果；疑问只是可选入口，不规定首句、末句、字数、句数或承接桥。"
                    "不能照搬正文首句或提前泄露结局；没有手动选择对白开头时，不得自动抽取、编造或前置角色对白。"
                )
            else:
                opening_system_rule = (
                    f"用户已勾选{opening_label}：必须先完成连续剧情正文，再读取完整正文反推独立开头。"
                    "按实际缺口补足陌生观众听懂所需的最低人物关系、处境或现场因果；参考七篇真人稿与完整正文，自由选择陈述、动作、"
                    "对白后果、冲突、关系、反差、物件、规则、结果铺垫、情绪、疑问或其他真实成立的入口。疑问句可以使用，也可以完全不用，"
                    "不设问号、疑问词或未决问题门禁，不规定首句、信息顺序、字数、句数或承接桥。"
                    "不能照搬正文首句或提前泄露结局；没有手动选择对白开头时，不得自动抽取、编造或前置角色对白。"
                )
        elif deferred_opening:
            opening_system_rule = (
                f"用户已要求软件在正文生成后单独生成{opening_label}；本轮只写连续剧情正文，"
                "禁止在正文首部偷加钩子、抽取对白或提前写独立开头，正文从原稿首个剧情事件自然起讲。"
            )
        else:
            opening_system_rule = (
                "用户未勾选电影补开头或电视剧补开头：禁止另造、抽取、挪动或风格化补开头；"
                "正文从原稿首个剧情事实起讲，但普通旁白仍须原创重构，不能继承原句、原段落骨架或原观看角度。"
            )
        length_system_guard = ""
        if stage == "full":
            try:
                _source_chars, target_low, target_high = self.get_selected_length_target_range(context, source_text)
                target_chars = int((context or {}).get("target_chars") or 0)
            except (TypeError, ValueError):
                target_low = target_high = target_chars = 0
            if target_chars <= 0:
                raise ValueError("生成精选正文前必须输入有效的目标字数。")
            if target_low > 0 and target_high > 0:
                if dialogue_narration_mode:
                    narration_target = int(
                        (context or {}).get("dialogue_narration_target_chars") or 0
                    )
                    dialogue_chars = int(
                        (context or {}).get("dialogue_placeholder_chars") or 0
                    )
                    length_system_guard = (
                        f"字数参考：用户最终正文期望约 {target_chars} 字；"
                        f"其中 {dialogue_chars} 字锁定对白由软件在模型返回后原样装配，模型不得输出这些对白。"
                        f"本轮 JSON 的旁白容量可参考约 {max(0, narration_target)} 字，但不设置最低或最高硬门；"
                        "无论实际旁白或装配后正文偏长、偏短，软件都必须保留原稿、记录统计并允许继续完成，不得在本次回答内压缩、补写或截断。"
                        f"{SELECTED_INCREMENT_MIN:.0f}%-{SELECTED_INCREMENT_MAX:.0f}% 由模型按剧情自然组织，"
                        "电影/电视剧补开头和专用结尾由软件另行生成，不得写进本轮旁白块。"
                    )
                else:
                    length_system_guard = (
                        f"唯一施工目标是用户输入的 {target_chars} 字（写作参考，不是软件硬门）；"
                        "正文始终贴近用户输入的目标字数只是模型写作方向，不是软件要求的精确结果；"
                        f"{target_low}-{target_high} 字只在正文完成后作为软件统计字段，不参与停止判断，也不能成为第二目标；"
                        "不能把记录上下限当作提前停止或继续扩写的施工数字。"
                        "不要预先扣除或预留标点、方括号角色名、数字和对白，因为这些内容全部计入软件有效字数；"
                        "必须围绕原稿剧情线索和自动剧情资料，在所选故事范围内重构和补足深层理解；"
                        f"{SELECTED_INCREMENT_MIN:.0f}%-{SELECTED_INCREMENT_MAX:.0f}% 是最终语义构成，不等于净增字数。"
                        "增量由证据触发，可做局部解码、跨场证据链或贯穿性判断，不能用短感慨凑数，也不能换算成字符子目标、固定节点、句数、段长或类型配额。"
                        "模型一次输出自然完整正文；软件只读记录实际字数，不因偏离目标而截断、压缩、补写、重跑、阻止导出或报错；"
                        "电影/电视剧补开头和专用结尾由软件另行生成，不得占用或抵扣本轮正文目标。"
                    )
        if dialogue_narration_mode:
            oral_number_rule = (
                "narration 对象全部对应位置值内不能出现阿拉伯数字，必须写成中文口播数字；"
                "plan_id 属于 API 结构，不受这条正文规则影响。"
            )
            writer_output_rule = (
                "本轮写作模型只按 API 严格结构化响应返回 plan_id 和 narration；"
                "narration 必须是对象，对象必须且只能包含这些键：本次 response schema 中列出的对应写作位置，"
                "每个键值只能放可直接口播的普通旁白，不得复写、改写或新增角色对白。"
                "对象键和 plan_id 只是协议元数据；任何位置编号、协议标签、结构化术语或内部说明都不得写进任何字符串，"
                "也不要在正文前加位置标签。"
                "不得用零宽字符、不可见字符、罕见汉字循环串、无意义名字串或任何填充字符凑字数。"
                "不要在对应位置值中追加统计块、自检说明或内部说明。"
            )
        else:
            oral_number_rule = (
                "除 [角色名] 与 【角色名】 锁定对白行外，解说文案不能出现阿拉伯数字，必须写成中文口播数字，"
            )
            writer_output_rule = (
                "不要写成长段分析，只输出可直接用于口播的完整正文。"
                "本轮写作模型禁止追加统计块、JSON、自检说明或任何后台字段；字数由软件只读统计，"
                "相似度、增量、自然度、空泛评论和四要素都必须在本次首稿内部完成；软件不会在正文完成后审核内容、修补或重写。本地代码不创作正文。"
            )
        movie_commentary_readability_rule = (
            self.build_selected_movie_commentary_readability_contract()
            if hasattr(self, "build_selected_movie_commentary_readability_contract")
            else (
                "【精选电影解说可懂性合同】成稿首先必须像电影解说，"
                "让陌生观众听懂人物、案件、证据和反转；不能写成连续证据链分析或影评摘要。"
            )
        )
        system = (
            "你是资深影视解说精选文案重构撰稿人。必须按当前软件任务单给出的硬性指标写作，"
            f"{length_system_guard}"
            "故事完整性只对本次所选范围负责：整片主线、单条支线、人物线、关系线、主线加支线、事件专题、顺时间直讲或分集都可成立；大多数情况下必须讲清范围怎样进入、关键选择与转折、关系或风险变化以及范围内结果，不能默认扩成整片主线。"
            f"{movie_commentary_readability_rule}"
            "用户原稿只负责界定本次剧情范围、人物关系、事实链、真实时序、关键反转与结果和锁定对白；除这些内容外，原稿其余写法和判断全部不可继承。"
            "原稿中明确写成 [角色名] 或 【角色名】 的锁定对白必须逐条、逐字、逐序保留，原有重复次数不能变化；除锁定对白外，原稿普通旁白的原句、段落骨架、开头切法、转场、观察角度、判断落点、情绪表达和结尾说法一律不继承。"
            "必须先拆事实内核，把允许范围压成不带原句措辞的事实卡，再按当前证据独立决定使用一个中心判断、多个互相支撑的视角或自然换位，从事实卡重新组织因果单元、信息承接、人物选择、关系变化和作者判断；这不是固定模板。"
            "旁白相似度只用于成稿后的普通解说重复风险检查，不是写作目标；不要为了追风险值扩写、绕写或新增无关表达。"
            "普通旁白相似度低于百分之五十是交付硬线：先排除必须原样保留的角色对白，再主动改掉原稿旁白的开句方式、承接顺序、观察角度和判断落点；不能逐句换词，也不能因为保持真实剧情顺序就照搬原稿复述骨架。"
            "原创重构必须执行具体动作：先把原稿旁白压成不带原句措辞的事实卡，再按真实事件簇重新组织；不设固定原稿行数与成稿段落的映射，尤其不能保持一行对一行。"
            "同一事件至少同时改变开句方式、信息编组、承接顺序、观察角度、判断落点中的两项；输出前若发现连续两行普通旁白仍能和原稿连续两行一一对应，必须在同一次回答里重新编组。"
            "不得靠新增无关事实、拉长句子、堆空泛感慨或改写统计口径降低相似度；低于百分之五十才允许交付。"
            "空泛评论的施工目标必须压到全文百分之三以内，百分之六仍是不可越过的交付硬上限；每个判断都要在同一条完整口播行中同时写出具体人物、可指出的动作/对白/命令和直接后果，删掉换一部作品仍成立的万能感慨；只要使用‘这不是……而是……’，整组就必须留在同一行并带事实锚点，禁止把‘真正……’‘到这一步……’拆成短词组行来代替剧情分析。"
            "锁定对白只能按原位置恢复，不能靠复制对白凑原创；自动剧情资料无法核实的新对白一律不编造。"
            "增量必须高密度、分散、贴剧情并且有因果深度，获得感、惊喜感、表达力、感染力必须同时成立。"
            "增量必须由当前剧情缺口触发，每条都同时具备剧情锚点、推理动作和观看收益，"
            "每个增量块必须显式完成三步证据链：首句点明当前对应写作位置可回指的具体人物、动作、对白、命令或可见证据；中段解释一个由该证据推出的原因、误判、风险、关系变化或选择代价；末句落回当前场面的直接后果、下一拍压力或观众因此获得的具体观看收益。缺少任一步就不是有效增量，必须在本次回答内重写后再输出。"
            "禁止以‘这类戏’、‘这种安排’、‘观众容易’、‘最狠的地方’、‘真正的关键’、‘到这一步’等无事实锚点的泛化句起块，也禁止使用删掉片名后对任何作品都成立的万能感慨凑比例。"
            "可以解释原因、风险、误判、代价、关系换位或前后呼应，但这些只是推理结果，不是固定类型菜单，"
            "并和前后句自然连读，不能为了凑比例硬插，"
            "有效增量块必须用标准类型标签（如 [人物心理增量]、[镜头语言增量]）开始、用 [增量结束] 结束，二者一一配对、顺序正确且不得嵌套；增量块数量和篇幅只服从全文增量比例与真实剧情缺口，不设固定处数；每个增量块必须是稍长一点的完整解读块，不是短评碎片；类型名只能出现在块开头标签中，普通 F 类剧情承接必须在标签外；连续角色对白块内部不插分析，对白块结束后可以直接解读潜台词、人物反应和关系变化，"
            "结尾结构清单只允许作为内部写作框架，禁止输出步骤名、任务词、方括号总结句，"
            "禁止使用“片名 + 讲的就是 / 讲的是 / 这就是”这类标题式公式句，"
            f"{opening_system_rule}"
            "排版必须自然口播一句一行，使用正常中文标点，不能短词组拆行，不能使用顿号堆叠和三连标签句，"
            "本次原稿即使是无标点字幕稿，成稿也必须补齐口播所需的逗号、句号、问号或感叹号；事实动作可以简洁，但每一行都必须是能独立成立的完整自然句，不能为追求短行把主语、动作、判断和直接后果拆开；换行只放在完整语义单元之后，标点服务语义和配音，禁止靠重复标点凑字数，"
            "文案必须在首稿里自带真人口播感：像有经验的影视解说博主在讲故事，"
            "有判断、有停顿、有情绪反应，但不油、不端、不套模板；"
            "主生成阶段就要写出自然人味，不把口播感留给后续处理。"
            "输出前必须在内部自检重复风险、增量占比、目标字数、结尾结构、剧情完整度和格式；如果内部判断不达标，先在同一次回答里修正文稿，再输出完整最终稿，不要输出自检过程。"
            f"{oral_number_rule}"
            f"{self.get_ai_script_compliance_rule()}"
            f"{writer_output_rule}"
        )
        if context is not None:
            deferred_tv_ending = bool((context or {}).get("selected_requested_tv_ending"))
            deferred_movie_ending = bool((context or {}).get("selected_requested_supplement_ending"))
            if deferred_tv_ending or deferred_movie_ending:
                system += (
                    "最高优先级补充：用户已经要求软件在正文完成后单独生成专用结尾；"
                    "本轮正文不能自然升华、回顾主线或提前收束，只能写足目标字数并停在最后一个新发生的剧情事实及直接后果。"
                )
            elif not bool((context or {}).get("supplement_ending")):
                system += (
                    "最高优先级补充：用户未勾选补结尾，本次禁止新增脱离剧情的第二个结尾或套固定结尾；"
                    "保留独立证据中的终点事实，但原稿末句只作事实证据，不得继承其句式骨架、判断词或历史意义套话。"
                    "允许原创重构末段表达和情绪落点，只从具体行动压力、人物选择代价、关系立场变化或当前悬念中选择一个自然收束；"
                    "禁止添加豆瓣评分、祝福或二选一互动问题。"
                )
        system += "\n" + build_agent_task_contract_block(
            context or {},
            AgentComponent.SELECTED,
            user_instruction=prompt,
        )
        system += "\n" + build_agent_quality_protocol_block()
        if stage == "full":
            system += "\n" + build_copywriting_expression_freedom_contract()
        if hasattr(self, "append_global_skill_to_system"):
            system = self.append_global_skill_to_system(system, mode="selected", user_text=prompt)
        if stage == "full":
            system += (
                "\n以下精选组件独立合同高于旧版 Skill、历史学习稿、旧类型库和旧提示词；发生冲突时忽略旧规则。\n"
                f"{self.build_selected_narrative_scope_contract()}\n"
                f"{movie_commentary_readability_rule}\n"
                f"{self.build_selected_source_reconstruction_contract()}\n"
                f"{self.build_selected_open_increment_reasoning_contract()}\n"
                f"{self.build_selected_legacy_priority_contract()}\n"
                "【最高优先级：精选首稿空泛评论零容忍】逐行检查所有非对白判断：判断行必须自己包含可识别的人物/具体对象、已经发生的动作或对白，以及由它直接推出的后果；"
                "只写‘他、他们、这一步、这件事、真正、其实、所以’并依赖相邻行补全意思的一律合并或删除。‘不是……而是……’前后两部分不得跨行。"
                "‘这一步很狠’‘这一下更重要’‘这个矛盾最难’这类没有在本行点明事件与后果的判断同样删除或事实化。"
                "同一组剧情证据只保留一层最有价值的新理解，禁止换词重复解释；检查完仍有任一空泛判断时，不得输出，先在本次回答内部改成事实推进句。"
                "删除空泛句后不允许提前收尾，必须用剧情研究卡和原稿共同核验的动作、人物反应、命令、直接后果及必要因果承接补足用户正文区间；不得调用范围外剧情或模型记忆补字。"
            )
            narration_guard = str(
                (context or {}).get("dialogue_narration_contract") or ""
            ).strip()
            placeholder_guard = str(
                (context or {}).get("dialogue_placeholder_contract") or ""
            ).strip()
            if narration_guard:
                system += "\n【最高优先级：锁定对白只读资料与旁白分块协议】\n" + narration_guard
            elif placeholder_guard:
                system += "\n【最高优先级：锁定对白占位协议】\n" + placeholder_guard
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        task_kind = SELECTED_FULL_GENERATION_TASK_KIND if stage == "full" else f"selected_{stage or 'generation'}"
        call_kwargs = {
            **self.get_selected_sampling_options(
                stage,
                selected_model,
                source_text=source_text,
                context=context,
            ),
            "max_tokens": self.get_selected_max_tokens(stage, source_text, context=context, model=selected_model),
            "model": selected_model,
            "task_kind": task_kind,
        }
        if stage == "full":
            try:
                _source_chars, target_low, target_high = self.get_selected_length_target_range(context, source_text)
                target_chars = int((context or {}).get("target_chars") or 0)
            except (TypeError, ValueError):
                target_low = target_high = target_chars = 0
            if target_chars <= 0:
                raise ValueError("生成精选正文前必须输入有效的目标字数。")
            if dialogue_narration_mode:
                narration_target = int(
                    (context or {}).get("dialogue_narration_target_chars") or 0
                )
                narration_min = int(
                    (context or {}).get("dialogue_narration_min_chars") or 0
                )
                narration_max = int(
                    (context or {}).get("dialogue_narration_max_chars") or 0
                )
                call_kwargs["task_kind"] = "selected_dialogue_narration_generation"
                response_format = (context or {}).get(
                    "dialogue_narration_response_format"
                )
                call_kwargs["response_format"] = response_format
                narration_gap_count = int(
                    (context or {}).get("dialogue_narration_gap_count")
                    or int((context or {}).get("dialogue_narration_group_count") or 0) + 1
                )
                structured_json_reserve_tokens = estimate_structured_json_reserve_tokens(
                    response_format,
                    model=selected_model,
                    additional_slot_count=narration_gap_count,
                )
                # Length is advisory. When locked dialogue exceeds the
                # reference range, retain enough capacity for the complete
                # ledger-shaped response instead of collapsing the request to
                # a one-character narration budget.
                source_chars = int(
                    (context or {}).get("selected_full_source_chars")
                    or self.count_wash_text_chars(source_text)
                    or 0
                )
                narration_capacity = max(
                    self.get_selected_dialogue_narration_planning_chars(
                        narration_target,
                        narration_max,
                        (context or {}).get("dialogue_narration_plan"),
                    ),
                    source_chars,
                    dialogue_chars,
                    1,
                )
                # Always pass an enabled advisory contract for the ledger
                # request, including the case where locked dialogue already
                # exceeds the user's reference range and leaves no positive
                # narration target.  Omitting the contract makes the shared
                # request layer infer a legacy length contract from the
                # prompt and append ``<SHUYING_END>``.
                call_kwargs["output_length_contract"] = {
                    "target_chars": max(1, narration_target, narration_capacity),
                    "min_chars": max(1, narration_min),
                    "max_chars": max(1, narration_target, narration_max, narration_capacity),
                    "hard_stop": False,
                    # A structured dialogue-ledger response is still a
                    # full customer-visible document.  Do not attach the
                    # legacy length sentinel to this branch: an upstream
                    # ``finish_reason=stop`` with no JSON body is a real
                    # empty-generation failure, not a length warning.
                    "suppress_length_stop_sentinel": True,
                    "structured_json": True,
                    "structured_json_reserve_tokens": structured_json_reserve_tokens,
                    "structured_json_planning_chars": narration_capacity,
                    "task_kind": "selected_dialogue_narration_generation",
                    "source": "selected_dialogue_narration_generation",
                    "count_mode": "dialogue_narration_blocks",
                }
                call_kwargs["max_tokens"] = self.get_selected_output_token_budget(
                    narration_capacity,
                    selected_model,
                    task_kind="selected_dialogue_narration_generation",
                    structured_response_format=response_format,
                    structured_json_gap_count=narration_gap_count,
                )
            elif target_chars > 0 and target_low > 0 and target_high > 0:
                call_kwargs["output_length_contract"] = {
                    "target_chars": target_chars,
                    "min_chars": target_low,
                    "max_chars": target_high,
                    # The body model must return copy only; a sentinel would
                    # leak an internal field into the model output contract.
                    "hard_stop": False,
                    "suppress_length_stop_sentinel": True,
                    "task_kind": SELECTED_FULL_GENERATION_TASK_KIND,
                    "source": "selected_full_generation",
                    "count_mode": "visible_text",
                }
                call_kwargs.update(
                    self.get_selected_visible_first_reasoning_options(
                        stage,
                        selected_model,
                        call_kwargs.get("task_kind"),
                    )
                )
        try:
            one_shot_stage = stage == "full"
            if on_delta:
                def build_stream_call_kwargs():
                    stream_kwargs = dict(call_kwargs)
                    stream_kwargs["_stream_emit_immediately"] = True
                    cancel_event = getattr(self, "selected_stream_cancel_event", None)
                    if cancel_event is not None:
                        stream_kwargs["_stream_cancel_event"] = cancel_event
                    should_stop = getattr(self, "selected_stream_should_stop", None)
                    if callable(should_stop):
                        stream_kwargs["_stream_should_stop"] = should_stop
                    if one_shot_stage and "selected_stream_total_timeout" in (context or {}):
                        try:
                            timeout = float((context or {}).get("selected_stream_total_timeout") or 0)
                        except (TypeError, ValueError):
                            timeout = 0.0
                        if timeout > 0:
                            stream_kwargs["_stream_total_timeout"] = max(60.0, timeout)
                    return stream_kwargs

                def stream_delta(_piece, full_text):
                    if dialogue_narration_mode:
                        partial = str(full_text or "")
                    elif one_shot_stage:
                        # The customer-facing full draft is already a cumulative
                        # provider stream.  Cleaning each growing snapshot can
                        # delete or reformat text that was shown one delta ago,
                        # which turns a real append-only stream into an apparent
                        # rewrite.  Keep the supplier text byte-for-byte here;
                        # final validation remains read-only.
                        partial = str(full_text or "")
                    else:
                        partial = strip_incomplete_script_metrics_block(
                            self.clean_wash_ai_result(full_text)
                        )
                    return on_delta(partial)

                if one_shot_stage:
                    response = AIManager(api).chat_stream(
                        messages,
                        retries=0,
                        retry_delays=(),
                        on_delta=stream_delta,
                        **build_stream_call_kwargs(),
                    )
                else:
                    try:
                        response = AIManager(api).chat_stream(
                            messages,
                            retries=1,
                            retry_delays=(2.0,),
                            on_delta=stream_delta,
                            **build_stream_call_kwargs(),
                        )
                    except AINoVisibleTextError:
                        # Claude can complete a billable stream using hidden
                        # reasoning without producing customer-visible copy.
                        # That is not a transport failure: do not turn it
                        # into a second, chargeable non-streaming request.
                        raise
                    except Exception:
                        response = AIManager(api).chat(
                            messages,
                            retries=2,
                            retry_delays=(2.0, 5.0),
                            **call_kwargs,
                        )
            else:
                if one_shot_stage:
                    response = AIManager(api).chat(
                        messages,
                        retries=0,
                        retry_delays=(),
                        **call_kwargs,
                    )
                else:
                    response = AIManager(api).chat(
                        messages,
                        retries=2,
                        retry_delays=(2.0, 5.0),
                        **call_kwargs,
                    )
        except AITransientError as error:
            raise AITransientError(f"精选文案 {stage} 阶段连接不稳定，首稿未形成：{error}") from error
        if stage == "full" and isinstance(context, dict) and isinstance(response, dict):
            choices = response.get("choices") if isinstance(response.get("choices"), list) else []
            first_choice = choices[0] if choices and isinstance(choices[0], dict) else {}
            finish_reason = str(first_choice.get("finish_reason") or response.get("finish_reason") or "").strip()
            usage = selected_provider_usage_summary(response.get("usage"))
            completion_tokens = usage.get("completion_tokens")
            if completion_tokens is None:
                completion_tokens = usage.get("output_tokens")
            context["selected_full_finish_reason"] = finish_reason
            context["selected_full_completion_tokens"] = completion_tokens
            context["selected_full_max_tokens"] = int(call_kwargs.get("max_tokens") or 0)
            context["selected_full_usage"] = usage
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "精选首稿模型结束信息："
                    f"finish_reason={finish_reason or 'unknown'}；"
                    f"completion_tokens={completion_tokens if completion_tokens is not None else 'unknown'}；"
                    f"max_tokens={int(call_kwargs.get('max_tokens') or 0)}。"
                )
        if dialogue_narration_mode:
            result = str(api.extract_text(response) or "").strip()
            if not result:
                raise RuntimeError("AI 接口有响应，但没有返回旁白分块数据。")
            return result
        raw_result = str(api.extract_text(response) or "")
        if stage == "full":
            # Full-document generation is a one-pass provider result.  Do not
            # run it through the legacy wash cleaner or increment formatter:
            # both mutate the model's completed manuscript and previously
            # converted explicit [增量结束] boundaries into Markdown bold.
            result, _legacy_metrics = split_script_metrics_block(raw_result)
            self.selected_full_last_metrics = {}
        else:
            result = self.clean_wash_ai_result(raw_result)
            result, metrics = split_script_metrics_block(result)
            metrics = normalize_audit_metrics(metrics)
            result = self.normalize_selected_dialogue_format(result)
        result = self.normalize_movie_rating_claims(result, rating_context)
        if stage in ("body", "body_chunk"):
            result = self.normalize_increment_blocks_away_from_dialogue(
                self.normalize_wash_increment_line_breaks(result)
            )
            result = self.preserve_increment_labels_for_display(result)
        if not result:
            raise RuntimeError("AI 接口有响应，但没有返回文案内容。")
        return result

    @staticmethod
    def selected_dialogue_narration_format_recovery_eligible(reason):
        text = str(reason or "")
        recoverable_prefixes = (
            "dialogue_narration_unexpected_dialogue:",
            "dialogue_narration_gap_count_mismatch:",
            "dialogue_narration_gap_key_mismatch:",
        )
        return any(text.startswith(prefix) for prefix in recoverable_prefixes)

    def recover_selected_dialogue_narration_format_once(
        self,
        api,
        narration_plan,
        selected_model,
        source_text,
        context,
    ):
        contract = str((context or {}).get("dialogue_narration_contract") or "").strip()
        if not contract:
            try:
                _source_chars, target_low, target_high = self.get_selected_length_target_range(
                    context,
                    source_text,
                )
                target_chars = int((context or {}).get("target_chars") or 0)
            except (TypeError, ValueError):
                target_low = target_high = target_chars = 0
            contract = dialogue_narration_contract(
                narration_plan,
                total_target=target_chars,
                min_target=target_low,
                max_target=target_high,
            )
        prompt = (
            "You are repairing a structured narration response for ShuYing selected-script generation.\n"
            "This is not a rewrite. Use the locked dialogue ledger only as read-only story evidence.\n"
            "Return only the JSON object required by the response schema: plan_id and narration.\n"
            "The narration property must be an object keyed only by the current B gap ids; each value must contain narration only.\n"
            "Do not include any bracketed dialogue line, speaker label, Markdown, title, explanation, or full script.\n\n"
            "[Read-only dialogue/narration ledger]\n"
            f"{contract}\n\n"
            "[Layout]\n"
            f"{str(getattr(narration_plan, 'layout_text', '') or '')}\n"
        )
        recovery_context = dict(context or {})
        recovery_context["dialogue_narration_response_format"] = dialogue_narration_response_format(
            narration_plan,
            provider_compatible=True,
        )
        recovery_context["dialogue_narration_contract"] = contract
        raw = self.call_selected_ai_step(
            api,
            "full",
            prompt,
            selected_model,
            source_text,
            rating_context=(context or {}).get("rating_context"),
            context=recovery_context,
        )
        return assemble_dialogue_narration_response(narration_plan, raw)

    def run_selected_full_generation(self, api, task_id, source_text, selected_model, context, original_opening):
        self.selected_full_last_metrics = {}
        context["selected_model"] = self.normalize_selected_model_name(selected_model)
        protected_dialogue = [
            parsed
            for line in str(source_text or "").splitlines()
            if (parsed := parse_protected_dialogue_line(line)) is not None
        ]
        dialogue_count = len(protected_dialogue)
        dialogue_chars = sum(self.count_wash_text_chars(parsed.line) for parsed in protected_dialogue)
        _source_chars, _target_min, target_max = self.get_selected_length_target_range(
            context,
            source_text,
        )
        context["dialogue_placeholder_count"] = dialogue_count
        context["dialogue_placeholder_chars"] = dialogue_chars
        narration_plan = None
        context["dialogue_narration_mode"] = dialogue_count > 0
        context["dialogue_narration_layout"] = ""
        context["dialogue_narration_plan"] = None
        context["dialogue_narration_response_format"] = None
        context["dialogue_narration_contract"] = ""
        context["dialogue_narration_target_chars"] = 0
        context["dialogue_narration_min_chars"] = 0
        context["dialogue_narration_max_chars"] = 0
        context["dialogue_narration_group_count"] = 0
        context["dialogue_narration_gap_count"] = 0
        context["dialogue_placeholder_contract"] = ""
        context["full_document_single_pass"] = True
        if dialogue_count:
            layout, narration_plan = build_dialogue_narration_plan(source_text)
            target_chars = int(context.get("target_chars") or 0)
            narration_target = max(0, target_chars - dialogue_chars)
            narration_min = max(0, int(_target_min or 0) - dialogue_chars)
            narration_max = max(0, int(target_max or 0) - dialogue_chars)
            context["dialogue_narration_layout"] = layout
            context["dialogue_narration_plan"] = narration_plan
            context["dialogue_narration_response_format"] = (
                dialogue_narration_response_format(
                    narration_plan,
                    narration_target=narration_target,
                    narration_min=narration_min,
                    narration_max=narration_max,
                    provider_compatible=True,
                )
            )
            context["dialogue_narration_contract"] = dialogue_narration_contract(
                narration_plan,
                total_target=target_chars,
                min_target=_target_min,
                max_target=target_max,
            )
            context["dialogue_narration_target_chars"] = narration_target
            context["dialogue_narration_min_chars"] = narration_min
            context["dialogue_narration_max_chars"] = narration_max
            context["dialogue_narration_group_count"] = narration_plan.group_count
            context["dialogue_narration_gap_count"] = len(narration_plan.gaps)
        full_prompt = self.build_selected_full_prompt(source_text, original_opening, context)

        def full_delta(partial):
            if self.is_selected_task_cancelled(task_id):
                return False
            display_text = (
                render_dialogue_narration_preview(narration_plan, partial)
                if narration_plan is not None
                else str(partial or "").strip()
            )
            if not display_text:
                return True
            try:
                if bool((context or {}).get("supplement_opening")) and self.count_wash_text_chars(display_text) >= 80:
                    display_text = self.ensure_selected_intro_between_opening_and_body(display_text, context)
            except Exception:
                display_text = str(partial or "").strip()
            self.after(
                0,
                lambda text=display_text, task_id=task_id: None
                if self.is_selected_task_cancelled(task_id)
                else self.publish_selected_partial_output(task_id, text, "精选成稿：实时生成中"),
            )
            return True

        restored = self.call_selected_ai_step(
            api,
            "full",
            full_prompt,
            selected_model,
            source_text,
            rating_context=context.get("rating_context"),
            on_delta=full_delta,
            context=context,
        )
        if narration_plan is not None:
            restored, accepted, reason = assemble_dialogue_narration_response(
                narration_plan,
                restored,
                strict=True,
            )
        else:
            accepted = protected_dialogue_lines_preserved(source_text, restored)
            reason = "full_document_dialogue_preserved" if accepted else "full_document_dialogue_changed"
        context["selected_dialogue_format_recovery_attempted"] = False
        context["selected_dialogue_format_recovery_applied"] = False
        context["dialogue_placeholder_accepted"] = accepted
        context["dialogue_placeholder_reason"] = reason
        if not accepted:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "精选锁定对白装配失败："
                    f"reason={reason}；dialogue_count={dialogue_count}；"
                    f"finish_reason={context.get('selected_full_finish_reason') or 'unknown'}。",
                    level="ERROR",
                )
            raise RuntimeError(
                "锁定对白资料装配校验失败："
                f"{reason}；本次成稿已拒绝，软件没有修补、重试、改写或补造任何对白。"
            )
        increment_open, increment_close, increment_balanced = (
            dialogue_narration_increment_boundaries(restored)
        )
        context["increment_boundary_open_count"] = increment_open
        context["increment_boundary_close_count"] = increment_close
        context["increment_boundary_balanced"] = increment_balanced
        if not increment_balanced:
            raise RuntimeError(
                "精选增量边界校验失败："
                f"[增量] {increment_open} 个，[增量结束] {increment_close} 个；"
                "本次成稿已拒绝，软件没有修补、重试或启动交付后审计。"
            )
        if dialogue_count and not protected_dialogue_lines_preserved(source_text, restored):
            raise RuntimeError(
                "锁定对白最终校验失败：软件装配后的对白与原稿不完全一致；"
                "本次成稿已拒绝，不会写入或覆盖结果。"
            )
        if dialogue_count and hasattr(self, "append_backend_log"):
            self.append_backend_log(
                f"完整原稿单次生成对白校验通过：{dialogue_count}/{dialogue_count} 条。"
            )
        return restored

    def split_selected_opening_for_increment_repair(self, text, context=None):
        clean = str(text or "").strip()
        if not clean:
            return "", ""

        original_opening = str((context or {}).get("selected_original_opening") or "").strip()
        original_chars = self.count_wash_text_chars(original_opening) if original_opening else 0
        min_chars = max(180, min(520, original_chars + 180))
        max_chars = max(min_chars + 80, 620)
        sentence_ends = [match.end() for match in re.finditer(r"[。！？!?][”’』」》]*", clean)]
        fallback_pos = 0
        for pos in sentence_ends:
            prefix = clean[:pos].strip()
            prefix_chars = self.count_wash_text_chars(prefix)
            if prefix_chars >= min_chars:
                return clean[:pos].rstrip(), clean[pos:].strip()
            if prefix_chars <= max_chars:
                fallback_pos = pos
        if fallback_pos:
            return clean[:fallback_pos].rstrip(), clean[fallback_pos:].strip()

        line_pos = 0
        for match in re.finditer(r"\n+", clean):
            prefix = clean[:match.end()].strip()
            prefix_chars = self.count_wash_text_chars(prefix)
            if prefix_chars >= min_chars:
                return clean[:match.end()].rstrip(), clean[match.end():].strip()
            line_pos = match.end()
        if line_pos:
            return clean[:line_pos].rstrip(), clean[line_pos:].strip()
        return "", clean

    def remove_existing_selected_intro_lines(self, text, context=None):
        lines = []
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if line and hasattr(self, "is_wash_intro_line") and self.is_wash_intro_line(line, context or {}):
                continue
            lines.append(raw_line)
        return "\n".join(lines).strip()

    def split_selected_intro_position(self, text, context=None):
        clean = str(text or "").strip()
        if not clean:
            return "", ""

        opening, rest = self.split_selected_opening_for_increment_repair(clean, context)
        if opening.strip() and rest.strip():
            return opening.rstrip(), rest.strip()
        if opening.strip() and self.count_wash_text_chars(opening) < self.count_wash_text_chars(clean):
            return opening.rstrip(), ""

        min_chars = 120
        original_opening = str((context or {}).get("selected_original_opening") or "").strip()
        if original_opening and clean.startswith(original_opening):
            min_chars = min(max(self.count_wash_text_chars(original_opening) + 80, 160), 520)

        for match in re.finditer(r"\n\s*\n+", clean):
            prefix = clean[:match.end()].strip()
            if self.count_wash_text_chars(prefix) >= 60:
                return clean[:match.end()].rstrip(), clean[match.end():].strip()

        line_pos = 0
        for match in re.finditer(r"\n+", clean):
            prefix = clean[:match.end()].strip()
            if self.count_wash_text_chars(prefix) >= min_chars:
                return clean[:match.end()].rstrip(), clean[match.end():].strip()
            line_pos = match.end()
        if line_pos and self.count_wash_text_chars(clean[:line_pos]) >= 60:
            return clean[:line_pos].rstrip(), clean[line_pos:].strip()

        sentence_ends = [match.end() for match in re.finditer(r"[。！？!?][”’』」》]*", clean)]
        fallback_pos = 0
        for index, pos in enumerate(sentence_ends, start=1):
            prefix_chars = self.count_wash_text_chars(clean[:pos])
            if prefix_chars >= min_chars or index >= 4:
                return clean[:pos].rstrip(), clean[pos:].strip()
            fallback_pos = pos
        if fallback_pos and self.count_wash_text_chars(clean[:fallback_pos]) >= 60:
            return clean[:fallback_pos].rstrip(), clean[fallback_pos:].strip()

        target_chars = max(min_chars, 160)
        if self.count_wash_text_chars(clean) > target_chars + 40:
            return clean[:target_chars].rstrip(), clean[target_chars:].strip()
        return clean, ""

    def normalize_selected_post_intro_bridge(self, text, context=None):
        lines = str(text or "").splitlines()
        output = []
        replaced = False
        movie_name = str((context or {}).get("movie_name") or "").strip().strip("《》")
        title_pattern = rf"《?{re.escape(movie_name)}》?" if movie_name else r"《[^》]{1,40}》"
        bad_prefix_pattern = (
            rf"^(?:{title_pattern})?"
            r"(?:这场|这个|这段|这部|这一次|真正的)?"
            r"[^，。！？!?；;\n]{0,28}?"
            r"(?:天地对决|生死对决|正邪较量|命运齿轮|故事|真正的故事|开局|局|风波|麻烦)?"
            r"[，,：:]?"
            r"\s*(?P<verb>得从|还得从|要从|要先从|还要从|先从|开始于|起于)\s*"
            r"(?P<tail>[^。！？!?；;\n]{2,80}(?:说起|讲起|开始|发生|展开|聊起|看起)?[。！？!?]?)$"
        )
        for raw_line in lines:
            line = str(raw_line or "").strip()
            if not replaced and line:
                compact = re.sub(r"\s+", "", line)
                if re.search(r"^(?:《[^》]{1,40}》|这部电影|这部片|这场)", compact) or "天地对决" in compact or "正邪较量" in compact:
                    try:
                        match = re.match(bad_prefix_pattern, line)
                    except re.error:
                        match = None
                    if match:
                        tail = match.group("tail").strip()
                        tail = re.sub(r"^(?:那|这)?(?:一切|故事|事情)?", "", tail).strip()
                        if tail:
                            if not re.search(r"[。！？!?]$", tail):
                                tail += "。"
                            output.append(f"故事还得从{tail}")
                            replaced = True
                            continue
            output.append(raw_line)
        return "\n".join(output).strip()

    def ensure_selected_intro_between_opening_and_body(self, text, context=None):
        intro = ""
        if hasattr(self, "get_context_wash_intro_sentence"):
            intro = self.get_context_wash_intro_sentence(context or {})
        intro = str(intro or "").strip()
        clean = str(text or "").strip()
        if not intro or not clean:
            return clean
        clean = self.remove_existing_selected_intro_lines(clean, context)
        opening, rest = self.split_selected_intro_position(clean, context)
        rest = self.normalize_selected_post_intro_bridge(rest, context)
        if opening.strip() and rest.strip():
            return f"{opening.strip()}\n\n{intro}\n\n{rest.strip()}".strip()
        if opening.strip():
            return f"{opening.strip()}\n\n{intro}".strip()
        return f"{intro}\n\n{clean}".strip()

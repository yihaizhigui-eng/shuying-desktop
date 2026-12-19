# -*- coding: utf-8 -*-
"""Local guards for protected dialogue in selected and wash scripts."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import re

from shuying_app.features.copywriting_increment_taxonomy import (
    INCREMENT_MARKER_LABEL_BY_KEY,
)


_BLOCKED_ROLE_PREFIXES = ("增量", "系统", "备注", "旁白", "解说", "作者", "博主", "主播")
_ROLE_SUFFIX_WORDS = ("台词", "对白", "说话", "发言", "角色")


@dataclass(frozen=True)
class SelectedDialogueLine:
    role: str
    body: str
    line: str
    key: str


@dataclass(frozen=True)
class SelectedDialogueBlock:
    lines: tuple[str, ...]
    keys: tuple[str, ...]
    roles: tuple[str, ...]


@dataclass(frozen=True)
class ProtectedDialoguePlaceholder:
    """One immutable source-dialogue slot used during model generation."""

    slot_id: str
    placeholder_line: str
    dialogue_line: str
    dialogue_key: str


@dataclass(frozen=True)
class ProtectedDialoguePlaceholderPlan:
    """A lossless dialogue mask whose placeholders keep the same char budget."""

    entries: tuple[ProtectedDialoguePlaceholder, ...]

    @property
    def count(self) -> int:
        return len(self.entries)

    @property
    def dialogue_chars(self) -> int:
        return sum(_visible_chars(item.dialogue_line) for item in self.entries)

    @property
    def placeholder_chars(self) -> int:
        return sum(_visible_chars(item.placeholder_line) for item in self.entries)


@dataclass(frozen=True)
class LockedDialogueGroup:
    """One contiguous, immutable group of source-dialogue lines."""

    group_id: str
    entries: tuple[ProtectedDialoguePlaceholder, ...]

    @property
    def lines(self) -> tuple[str, ...]:
        return tuple(item.dialogue_line for item in self.entries)

    @property
    def slot_ids(self) -> tuple[str, ...]:
        return tuple(item.slot_id for item in self.entries)


@dataclass(frozen=True)
class DialogueNarrationGap:
    """One model-writable narration gap around immutable dialogue groups."""

    gap_id: str
    source_text: str

    @property
    def source_chars(self) -> int:
        return _visible_chars(self.source_text)


@dataclass(frozen=True)
class DialogueLedger:
    """Read-only dialogue evidence plus the writable narration layout.

    The model sees every original dialogue line as story evidence, but its
    structured response contains narration gaps only.  Final dialogue is
    always assembled locally from ``entries``.
    """

    plan_id: str
    source_text: str
    entries: tuple[ProtectedDialoguePlaceholder, ...]
    groups: tuple[LockedDialogueGroup, ...]
    gaps: tuple[DialogueNarrationGap, ...]
    layout_text: str

    @property
    def count(self) -> int:
        """Number of immutable source-dialogue lines (legacy metric)."""

        return len(self.entries)

    @property
    def group_count(self) -> int:
        return len(self.groups)

    @property
    def dialogue_chars(self) -> int:
        return sum(_visible_chars(item.dialogue_line) for item in self.entries)

    @property
    def gap_ids(self) -> tuple[str, ...]:
        return tuple(item.gap_id for item in self.gaps)

    @property
    def story_evidence(self) -> str:
        """Complete original dialogue, exposed as read-only plot evidence."""

        return "\n".join(item.dialogue_line for item in self.entries)

    @property
    def full_dialogue_evidence(self) -> str:
        return self.story_evidence


# A descriptive alias for callers that do not use the product's Ledger name.
DialogueNarrationPlan = DialogueLedger


_DIALOGUE_PLACEHOLDER_ID_RE = re.compile(r"D\d{3,}")
_DIALOGUE_GAP_ID_RE = re.compile(r"B\d{3,}")
_DIALOGUE_GROUP_ID_RE = re.compile(r"G\d{3,}")
_DIALOGUE_ANY_LEDGER_ID_RE = re.compile(r"[BDG]\d{3,}")
# Keep increment boundary syntax inside the provider's structured-output
# contract.  JSON-schema regex engines used by the upstream gateway do not
# support lookaround, so this portable pattern requires any emitted increment
# marker sequence to contain a complete opening/closing pair.  The local
# validator below remains authoritative for exact non-nested pairing.
_INCREMENT_OPEN_LABEL_PATTERN = "|".join(
    re.escape(label) for label in INCREMENT_MARKER_LABEL_BY_KEY.values()
)
_INCREMENT_OPEN_MARKER_PATTERN = rf"(?:\[增量\]|\[(?:{_INCREMENT_OPEN_LABEL_PATTERN})\])"
_INCREMENT_MARKER_PATTERN = rf"(?:{_INCREMENT_OPEN_MARKER_PATTERN}|\[增量结束\])"
_BALANCED_INCREMENT_BLOCKS_PATTERN = (
    rf"^(?:[\s\S]*{_INCREMENT_OPEN_MARKER_PATTERN}[\s\S]*\[增量结束\][\s\S]*)?$"
)
_DIALOGUE_GAP_LABEL_PREFIX_RE = re.compile(
    r"^\s*(?:[【\[]\s*)?"
    r"B\d{3,}"
    r"(?:\s*(?:[】\]]|[|｜][^】\]\r\n]*[】\]]))?"
    r"\s*(?:[:：\-—、.]\s*)?"
)
_INVISIBLE_TEXT_CONTROL_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)
_PUNCT_OR_SPACE_RE = re.compile(r"[\s，。！？!?；;：:、…—\-~～·“”‘’（）()《》〈〉「」『』,.]+")
_DIALOGUE_GAP_LEADING_ID_RE = re.compile(
    r"^\s*[^A-Za-z0-9\r\n]{0,8}\s*(B\d{3,})(?=$|[^A-Za-z0-9])"
)
_MIN_REPETITIVE_FILLER_UNIQUE_CHARS = 8
_EXPLICIT_PROTECTED_DIALOGUE_RE = re.compile(
    r"^\s*(?:\[([^\]\r\n]{1,32})\]|【([^】\r\n]{1,32})】)\s*(\S.*)$"
)


def _visible_chars(text: str) -> int:
    clean = _INVISIBLE_TEXT_CONTROL_RE.sub("", str(text or ""))
    return len(re.sub(r"\s+", "", clean))


def _dialogue_placeholder_line(slot_id: str, visible_chars: int) -> str:
    """Build a distinctive slot with exactly the dialogue line's char count."""

    slot_id = str(slot_id or "").strip()
    target = max(int(visible_chars or 0), len(slot_id))
    # Natural Chinese placeholder characters are counted much more reliably by
    # writing models than a run of decorative symbols.  This keeps the model's
    # mental length estimate close to the software's visible-character count.
    framed = f"【{slot_id}对白】"
    if target >= len(framed):
        padding_seed = "占位保留原稿"
        padding_needed = target - len(framed)
        padding = (padding_seed * ((padding_needed // len(padding_seed)) + 1))[:padding_needed]
        return framed + padding
    return slot_id + "※" * (target - len(slot_id))


def mask_protected_dialogue_lines(
    source_text: str,
) -> tuple[str, ProtectedDialoguePlaceholderPlan]:
    """Replace protected dialogue with fixed slots before a writing call.

    Each slot consumes exactly the same visible-character budget as the source
    dialogue it represents.  The model therefore cannot under/over-count the
    requested body merely because the locked dialogue text is hidden.
    """

    entries: list[ProtectedDialoguePlaceholder] = []
    masked_lines: list[str] = []
    for raw_line in str(source_text or "").splitlines():
        # Only explicit ``[角色名]台词`` and ``【角色名】台词`` source lines are
        # immutable.  Colon-form text remains available to the legacy repair
        # parser, but must never be mistaken for a protected source slot.
        parsed = parse_protected_dialogue_line(raw_line)
        if parsed is None:
            masked_lines.append(raw_line)
            continue
        slot_id = f"D{len(entries) + 1:03d}"
        placeholder = _dialogue_placeholder_line(
            slot_id,
            _visible_chars(parsed.line),
        )
        entries.append(
            ProtectedDialoguePlaceholder(
                slot_id=slot_id,
                placeholder_line=placeholder,
                dialogue_line=parsed.line,
                dialogue_key=parsed.key,
            )
        )
        masked_lines.append(placeholder)
    return "\n".join(masked_lines), ProtectedDialoguePlaceholderPlan(tuple(entries))


def _dialogue_ledger_plan_id(source_text: str) -> str:
    digest = hashlib.sha256(
        ("dialogue-ledger-v1\0" + str(source_text or "")).encode("utf-8")
    ).hexdigest()[:20]
    return f"DLG-{digest}"


def _render_dialogue_ledger_layout(
    plan_id: str,
    gaps: tuple[DialogueNarrationGap, ...],
    groups: tuple[LockedDialogueGroup, ...],
) -> str:
    rendered = [
        f"【对白剧情资料｜{plan_id}】",
        "可写位置是可改写旁白；只读位置是完整原稿对白，只读且仅用于理解剧情。",
        "可写位置后面的原稿文字和原稿字符数只是该剧情位置的事实证据与顺序锚点，不是本次输出容量；"
        "不得按原稿字数复写，当前请求的总量与每槽上限以长度合同和 response schema 为准。",
    ]
    for index, gap in enumerate(gaps):
        rendered.append(
            f"【{gap.gap_id}｜可改写旁白｜原稿 {gap.source_chars} 个可见字符】"
        )
        rendered.append(gap.source_text if gap.source_text else "（原稿此处无旁白）")
        if index >= len(groups):
            continue
        group = groups[index]
        slot_range = (
            group.slot_ids[0]
            if len(group.slot_ids) == 1
            else f"{group.slot_ids[0]}-{group.slot_ids[-1]}"
        )
        rendered.append(
            f"【{group.group_id}｜锁定对白 {slot_range}｜只读剧情证据】"
        )
        rendered.extend(group.lines)
    return "\n".join(rendered)


def build_dialogue_narration_plan(
    source_text: str,
) -> tuple[str, DialogueLedger]:
    """Split source into writable gaps and locked dialogue groups.

    Every run of consecutive explicit ``[角色]``/``【角色】`` lines becomes one
    group.  Consequently there is always exactly one more narration gap than
    dialogue groups, including empty gaps before or after dialogue.
    """

    source = str(source_text or "")
    gap_line_sets: list[list[str]] = [[]]
    group_entry_sets: list[list[ProtectedDialoguePlaceholder]] = []
    active_group: list[ProtectedDialoguePlaceholder] | None = None
    all_entries: list[ProtectedDialoguePlaceholder] = []

    for raw_line in source.splitlines():
        parsed = parse_protected_dialogue_line(raw_line)
        if parsed is None:
            if active_group is not None:
                group_entry_sets.append(active_group)
                active_group = None
                gap_line_sets.append([])
            gap_line_sets[-1].append(raw_line)
            continue

        if active_group is None:
            active_group = []
        slot_id = f"D{len(all_entries) + 1:03d}"
        entry = ProtectedDialoguePlaceholder(
            slot_id=slot_id,
            placeholder_line=_dialogue_placeholder_line(
                slot_id,
                _visible_chars(parsed.line),
            ),
            dialogue_line=parsed.line,
            dialogue_key=parsed.key,
        )
        active_group.append(entry)
        all_entries.append(entry)

    if active_group is not None:
        group_entry_sets.append(active_group)
        gap_line_sets.append([])

    groups = tuple(
        LockedDialogueGroup(
            group_id=f"G{index + 1:03d}",
            entries=tuple(entries),
        )
        for index, entries in enumerate(group_entry_sets)
    )
    gaps = tuple(
        DialogueNarrationGap(
            gap_id=f"B{index:03d}",
            source_text="\n".join(lines),
        )
        for index, lines in enumerate(gap_line_sets)
    )
    plan_id = _dialogue_ledger_plan_id(source)
    layout_text = _render_dialogue_ledger_layout(plan_id, gaps, groups)
    plan = DialogueLedger(
        plan_id=plan_id,
        source_text=source,
        entries=tuple(all_entries),
        groups=groups,
        gaps=gaps,
        layout_text=layout_text,
    )
    return layout_text, plan


def _target_value(value: object) -> int | None:
    try:
        if value is None or isinstance(value, bool):
            return None
        return max(0, int(value))
    except (TypeError, ValueError):
        return None


def dialogue_narration_capacity_plan(
    plan: DialogueLedger,
    narration_target: int | None,
) -> tuple[tuple[str, int], ...]:
    """Split one current narration target across the current B slots.

    This is deliberately a deterministic weighted split, not a fixed model or
    word-count profile.  Each B slot receives capacity in proportion to the
    amount of writable source material at that exact story position.  The
    aggregate always remains the user's narration target after locked dialogue
    is removed, and the caller only exposes it as an internal progress aid.
    """

    target = _target_value(narration_target)
    gaps = tuple(plan.gaps or ()) if isinstance(plan, DialogueLedger) else ()
    if target is None or target <= 0 or not gaps:
        return ()
    source_weights = [max(int(gap.source_chars or 0), 0) for gap in gaps]
    # A genuinely empty B slot has no local story evidence to expand.  Keep it
    # empty and distribute the current request's capacity to writable slots;
    # only an all-dialogue source falls back to an even split.
    weights = source_weights if any(source_weights) else [1] * len(gaps)
    total_weight = sum(weights)
    if total_weight <= 0:
        return ()
    allocations = [(target * weight) // total_weight for weight in weights]
    remainder = target - sum(allocations)
    # Largest remainder allocation keeps the total exact and remains stable
    # when two B slots have the same source size.
    ranked = sorted(
        range(len(gaps)),
        key=lambda index: (
            (target * weights[index]) % total_weight,
            weights[index],
            -index,
        ),
        reverse=True,
    )
    for index in ranked[:remainder]:
        allocations[index] += 1
    return tuple(
        (gap.gap_id, allocations[index])
        for index, gap in enumerate(gaps)
    )


def dialogue_narration_capacity_bounds(
    plan: DialogueLedger,
    narration_target: int | None,
    narration_min: int | None = None,
) -> tuple[tuple[str, int, int], ...]:
    """Return one dynamic minimum/target pair for each writable B slot.

    Both totals are derived from the current user request after immutable
    dialogue has been removed.  The tuples are prompt-planning hints only: the
    product records the assembled full-text count but does not reject, rewrite,
    or block export when the model lands outside the requested range.
    """

    target_capacities = dict(dialogue_narration_capacity_plan(plan, narration_target))
    if not target_capacities:
        return ()
    minimum_capacities = dict(
        dialogue_narration_capacity_plan(plan, narration_min)
    )
    return tuple(
        (
            gap_id,
            min(
                target_chars,
                max(0, int(minimum_capacities.get(gap_id, 0) or 0)),
            ),
            target_chars,
        )
        for gap_id, target_chars in target_capacities.items()
    )


def dialogue_narration_capacity_instruction(
    plan: DialogueLedger,
    narration_target: int | None,
    narration_min: int | None = None,
) -> str:
    """Render the per-request, non-output B-slot capacity plan."""

    capacities = dialogue_narration_capacity_bounds(
        plan,
        narration_target,
        narration_min,
    )
    if not capacities:
        return ""
    require_opening_context = bool(plan.count and (narration_target or 0) > 0)
    rendered_parts: list[str] = []
    for gap_id, minimum, target in capacities:
        if gap_id == "B000" and require_opening_context:
            rendered_parts.append(
                "首个可写位置先写两到四句可一次听懂的剧情入口，"
                "若两到四句仍不足以交代谁在场、在哪里、当前冲突和触发下一拍的因果，就继续补到可懂为止，"
                "首个可写位置的可懂性优先于按原稿体量分配的单槽容量，所占容量从后续位置目标内调剂"
            )
        elif target > 0:
            rendered_parts.append(f"{gap_id} 建议约 {target} 字（仅供分配参考）")
        else:
            rendered_parts.append(f"{gap_id} 无原位素材，可留空")
    rendered = "；".join(rendered_parts)
    return (
        "本轮各写作位置建议容量由当前用户目标、锁定对白长度和各位置原稿体量自动计算："
        f"{rendered}。"
        "首个可写位置的可懂性优先于名义容量；这些数字只用于沿剧情顺序提供写作参考，"
        "不是最低/最高硬门、第二个用户目标或要输出的标签。软件不会因合计偏长或偏短而压缩、补写、重跑、报错或阻止导出。"
        "不得把一个位置的剧情挪到相邻位置凑数。"
    )


def dialogue_narration_contract(
    plan: DialogueLedger,
    total_target: int | None = None,
    min_target: int | None = None,
    max_target: int | None = None,
    *,
    allow_additional_dialogue: bool = False,
) -> str:
    """Return the model contract for narration-only structured generation."""

    total = _target_value(total_target)
    minimum = _target_value(min_target)
    maximum = _target_value(max_target)
    target_parts: list[str] = []
    narration_target = max(0, (total or 0) - plan.dialogue_chars)
    narration_min = max(0, (minimum or 0) - plan.dialogue_chars)
    narration_max = (
        max(0, maximum - plan.dialogue_chars)
        if maximum is not None
        else None
    )
    if total is not None:
        target_parts.append(
            f"最终全文目标约 {total} 字，其中锁定对白已占 {plan.dialogue_chars} 个软件可见字符，"
            f"全部 B 段旁白合计目标约 {narration_target} 字。"
        )
    if minimum is not None or maximum is not None:
        if narration_max is None:
            target_parts.append(f"全部 B 段旁白合计参考约 {narration_target or narration_min} 字。")
        else:
            if narration_max < narration_min:
                narration_max = narration_min
            target_parts.append(
                f"全部 B 段旁白合计参考 {narration_min}-{narration_max} 字；偏离只记录实际统计，不影响交付或导出。"
            )
            target_parts.append(
                "JSON 计数只用于本地统计：只把 narration 对象每个位置值去掉空白后的正文相加；"
                "plan_id、键名、引号、逗号、括号、花括号和 JSON 的 \\n 转义一律不计。"
            )
    # Capacity values help the model distribute context across the ledger, but
    # are never a software acceptance gate or a reason to rewrite the body.
    capacity_floor = narration_target if narration_target > 0 else narration_min
    capacity_target = narration_target if narration_target > 0 else narration_max
    capacity_instruction = dialogue_narration_capacity_instruction(
        plan,
        capacity_target,
        capacity_floor,
    )
    if capacity_instruction:
        target_parts.append(capacity_instruction)

    gap_list = "、".join(plan.gap_ids)
    require_opening_context = bool(plan.count and narration_target > 0 and plan.gap_ids)
    opening_context_rule = (
        "首个可写位置的可懂性高于按原稿体量分配的单槽容量："
        "必须用两到四个完整口播句交代谁和谁、当前时空/案件场景、危机或对峙以及触发下一拍的因果；"
        "首个可写位置不得留空，多占的容量从后续位置目标内调剂，全部位置总目标和最终全文范围不变。"
        if require_opening_context
        else ""
    )
    empty_slot_rule = (
        "除上述必填的首个可写位置外，某个剧情位置无需旁白时可返回空字符串，"
        if require_opening_context
        else "允许某个剧情位置无需旁白时返回空字符串，"
    )
    dialogue_value_rule = (
        "每个键的值只写该位置的新旁白正文；本次若提示列出辅稿对白证据池，"
        "允许在对应写作位置逐字照录其中的候选对白，但只能使用列出的原文，不能改角色、字词、标点、顺序或重复；"
        "字符串值中绝不能出现 B000、B001 等槽位编号。"
        if allow_additional_dialogue
        else "每个键的值只写该位置的新旁白正文，不带 B/G/D 编号、标题、解释、Markdown 或角色对白。"
    )
    dialogue_evidence_rule = (
        "只读对白证据是 A 稿锁定对白，软件会按原位逐字装回；"
        "本次若提供了辅稿对白证据池，辅助对白只能在对应写作位置中逐字照录，"
        "且至少选用一整组连续的原文对白。"
        if allow_additional_dialogue
        else "只读对白证据是 A 稿锁定对白，软件会按原位逐字装回；模型返回值不得复述这些对白。"
    )
    ledger_metadata_rule = (
        "对象键、协议编号和 plan_id 只是协议元数据，不是旁白正文；任何字符串值都不得出现位置编号、"
        "协议标签、结构化术语或内部说明；尤其不得出现 ASCII 字母 B 后紧跟三位或更多数字的槽位编号。"
    )
    return (
        f"对白剧情结构化合同（plan_id={plan.plan_id}）：原稿共有 {plan.count} 条锁定对白、"
        f"{plan.group_count} 个连续对白组；{gap_list} 是按剧情位置排列的可写旁白槽。"
        + "只读对白证据展示的是完整原稿对白，是理解人物、动作、因果和剧情推进的只读依据；"
        + dialogue_evidence_rule
        + "你只返回严格 JSON：plan_id 必须原样返回；narration 必须是对象，"
        f"对象必须且只能包含这些键：{gap_list}。"
        + dialogue_value_rule
        + ledger_metadata_rule
        + "普通流水旁白属于 F 类剧情事实、动作、过程、场景、承接和直接后果，必须保留在增量标签之外，负责把前后对白和事件连成可连续配音的故事；只有 I 类有效理解增量可以放进带类型的 [人物心理增量]... [增量结束]。"
        + "【F 类普通流水硬格式】每个非空 B 槽值都必须至少包含一句不在任何增量标记之间的普通剧情叙述；B000 必须以普通剧情事实、动作或冲突承接开头，不能以 [增量] 或 [类型增量] 开头；任何 B 槽都不得把整槽、整段或全部旁白包在增量标记中。正确形态：普通剧情承接。[人物心理增量]贴住当前证据解释其原因和风险。[增量结束]普通动作继续推进。错误形态：[人物心理增量]把整段剧情全部包住。[增量结束]。"
        + "不得把整槽、整段或全部普通旁白套进增量标签。普通 F 类应占非空 B 槽的主体，增量标签只包住局部解释；不要为了达到增量目标给每个对白间隙都加标签。"
        + "每个旁白值中的有效增量块必须用一个标准类型标签开始，并在同一写作位置内用 [增量结束] 结束；"
        + "类型标签只能从标准增量类型库选择，例如 [人物心理增量]、[镜头语言增量]；"
        + "结束标记必须逐字使用 ASCII 方括号包裹的精确字面量 [增量结束]，"
        + "禁止输出 [/增量结束]、[增量/结束]、全角括号变体、Markdown 加粗或 XML/HTML 标签变体；"
        + "两个标记必须一一配对、顺序正确且不得嵌套。"
        + "每个有效增量块还必须通过同一条剧情证据链完成三步：首句点明当前写作位置可回指的具体人物、动作、对白、命令或可见证据；中段解释一个由该证据推出的原因、误判、风险、关系变化或选择代价；末句落回当前场面的直接后果、下一拍压力或观众因此获得的具体观看收益。"
        + "缺少其中任一步、只写抽象观点或删掉作品名仍对任何影视作品成立的块，都视为无效增量，必须在本次回答内重写后再输出；禁止用‘这类戏’、‘这种安排’、‘观众容易’、‘最狠的地方’、‘真正的关键’、‘到这一步’等无事实锚点的句子起块或凑比例。"
        + opening_context_rule
        + "每个写作位置只能改写同一位置原本夹在相邻对白之间的剧情、承接和理解增量；"
        + "如果原位是剧情 A 后接对白 a，就必须把 A 的场面、动作、过程或风险承接写在 a 前面的对应位置，"
        + "不能返回空槽再把 A 写到 a 后面；后一个位置只能写 a 之后才发生或才允许解释的剧情。"
        + "禁止把后面才发生的尾声、自首、复盘、真相解释或结局收束提前塞进前一个位置，"
        + "也禁止让原稿最后一组锁定对白后还有大量剧情时，最终成稿以这组对白结尾。"
        + "对象键已经代表对应位置，禁止在字符串值里再写成“编号：旁白”“【编号｜可改写旁白】旁白”这类带编号的内容。"
        + "禁止使用零宽字符、不可见字符、罕见汉字循环串、无意义名字串或任何填充字符凑字数；字数只能来自剧情口播正文。"
        + empty_slot_rule
        + "但不得缺键、增键、改键或输出非字符串值。"
        + "".join(target_parts)
    )


def dialogue_narration_response_format(
    plan: DialogueLedger,
    narration_target: int | None = None,
    narration_min: int | None = None,
    narration_max: int | None = None,
    *,
    allow_additional_dialogue: bool = False,
    provider_compatible: bool = False,
    secondary_dialogue_groups: list[list[str]] | None = None,
) -> dict:
    """Build a strict, plan-specific JSON schema for narration gaps only.

    ``provider_compatible`` keeps the wire schema to the common strict
    structured-output subset.  Local validation remains authoritative for
    increment markers, dialogue leakage, and evidence order; those checks do
    not need to be repeated as per-string regex constraints in the provider
    schema.  The compact wire shape avoids a real gateway failure mode where
    a large per-slot description/pattern schema is ignored and the model
    starts drafting a self-correction note instead of returning JSON.
    """

    gap_order = ", ".join(plan.gap_ids)
    preferred_caps = dict(dialogue_narration_capacity_plan(plan, narration_target))
    minimum_caps = dict(dialogue_narration_capacity_plan(plan, narration_min))
    maximum_caps = dict(dialogue_narration_capacity_plan(plan, narration_max))

    def property_description(gap_id: str) -> str:
        preferred = int(preferred_caps.get(gap_id, 0) or 0)
        minimum = int(minimum_caps.get(gap_id, 0) or 0)
        maximum = int(maximum_caps.get(gap_id, 0) or 0)
        if gap_id == "B000":
            budget = (
                f"Preferred allocation is about {preferred} visible characters; this is guidance only. "
                "Use the additional opening context that is necessary; do not pad or trim solely for a number. "
                if preferred or maximum
                else ""
            )
            opening = (
                "This is the first opening gap. It must make a first-time listener understand who is present, "
                "where/when the scene is, what conflict is active, and what directly triggers the next beat. "
                "Readability outranks per-position capacity; the global narration budget still applies. "
            )
        else:
            budget = (
                f"Preferred allocation is about {preferred} visible characters; this is guidance only and has no hard maximum. "
                if preferred or maximum
                else ""
            )
            opening = ""
        dialogue_rule = (
            "The prompt may list an approved secondary-dialogue evidence pool; "
            "you may include only exact listed lines at the matching plot position, "
            "without changing role, wording, punctuation, or order. Never put slot ids such as B000 or B001 inside a string value. "
            if allow_additional_dialogue
            else "Do not include dialogue. "
        )
        ledger_metadata_rule = (
            "The object key is protocol metadata, not narration. Never copy any position id, plan id, protocol label, "
            "structured-output wording, or internal term into a string value; in particular, never emit an ASCII B followed by three or more digits in a string value. "
            "对象键和 plan_id 只是协议元数据，不是旁白正文；任何位置编号、协议标签、结构化术语或内部说明，"
            "都不得出现在任何字符串值中。"
        )
        return (
            f"{opening}{budget}{dialogue_rule}"
            + ledger_metadata_rule
            + "普通流水旁白属于 F 类，必须留在增量标签之外以连接前后事件；每个非空值至少有一句普通 F 类剧情事实/动作承接，B000 必须以普通 F 类叙述开头；只有 I 类有效理解增量可以使用标准类型标签（如 [人物心理增量]、[镜头语言增量]）... [增量结束]，不得把整段或全部普通旁白都标成增量。"
            + "正确值形态示例：普通剧情承接。[人物心理增量]基于当前证据解释原因和风险。[增量结束]普通动作继续推进。禁止值形态：[人物心理增量]整段剧情。[增量结束]。"
            + "Use one standard typed opening marker such as [人物心理增量] or [镜头语言增量], followed by the exact closing literal [增量结束]; legacy text may still contain the exact boundary literals [增量] and [增量结束], but new output must identify the increment type; "
            + "never use [/增量结束], [增量/结束], full-width bracket variants, Markdown, XML, or HTML. "
            + "Each increment block must be a three-step evidence chain: begin with a concrete person, action, dialogue, command, or visible evidence from this slot; explain one causal inference, misjudgment, risk, relationship shift, or choice cost; and end with the direct consequence, next-beat pressure, or concrete viewer payoff. Blocks missing any step or beginning with generic phrases such as '这类戏', '这种安排', '观众容易', '最狠的地方', '真正的关键', or '到这一步' are invalid and must be rewritten. "
            + "Do not include nested JSON."
        )

    normalized_secondary_groups = tuple(
        tuple(str(line) for line in group if str(line).strip())
        for group in (secondary_dialogue_groups or [])
        if any(str(line).strip() for line in group)
    )
    secondary_schema_contract = ""
    if allow_additional_dialogue and normalized_secondary_groups:
        groups_text = "\n\n".join(
            f"Group {index}:\n" + "\n".join(group)
            for index, group in enumerate(normalized_secondary_groups, start=1)
        )
        secondary_schema_contract = (
            " APPROVED SECONDARY-DIALOGUE EVIDENCE (B DRAFT): "
            "At least one complete contiguous group below MUST be copied verbatim, line by line, "
            "into the narration string for its matching plot position. This is mandatory, not optional. "
            "Do not paraphrase, split, reorder, duplicate, or invent dialogue; do not copy the group label "
            "or any slot id into a string value.\n"
            + groups_text
        )

    if provider_compatible:
        narration_properties = {
            gap_id: {"type": "string"}
            for gap_id in plan.gap_ids
        }
        total_description = (
            "Return one narration string for every exact writable gap key in order. "
            "Use empty strings only when that plot position has no narration."
            + secondary_schema_contract
        )
        plan_id_description = "Return the exact protocol id."
    else:
        narration_properties = {
            gap_id: {
                "type": "string",
                "description": property_description(gap_id),
                "pattern": _BALANCED_INCREMENT_BLOCKS_PATTERN,
            }
            for gap_id in plan.gap_ids
        }
        total_description = (
        f"Object keyed by the exact writable gap ids [{gap_order}]. "
        "Each value is only the narration at that plot position. "
        + (
            "If the prompt includes secondary-dialogue evidence, at least one listed contiguous group "
            "must be adopted verbatim in its matching slot; unlisted dialogue is forbidden, and slot ids such as B000/B001 must stay out of string values. "
            if allow_additional_dialogue
            else ""
        )
        + "Every increment block must use one standard typed opening marker such as [人物心理增量] or [镜头语言增量], followed by the exact closing literal [增量结束]; "
        "[/增量结束], [增量/结束], full-width bracket variants, Markdown, XML, and HTML are forbidden. "
        + (
            f"After whitespace removal, all values together should target about {max(int(narration_target or 0), 0)} "
            "visible characters as a non-binding reference; actual length is accepted and recorded as produced."
            if narration_target is not None or narration_min is not None or narration_max is not None
            else ""
        )
        )
        total_description += secondary_schema_contract
        plan_id_description = "Return the exact protocol id."
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "dialogue_ledger_narration",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "plan_id": {
                        "type": "string",
                        "enum": [plan.plan_id],
                        "description": plan_id_description,
                    },
                    "narration": {
                        "type": "object",
                        "additionalProperties": False,
                        "description": total_description + (
                            " Empty values are allowed where the plot position needs no narration."
                            if not provider_compatible
                            else ""
                        ),
                        "properties": narration_properties,
                        "required": list(plan.gap_ids),
                    },
                },
                "required": ["plan_id", "narration"],
            },
        },
    }


class _DuplicateDialogueLedgerKey(ValueError):
    pass


def _strict_json_object(pairs: list[tuple[str, object]]) -> dict:
    result: dict = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateDialogueLedgerKey(str(key))
        result[key] = value
    return result


def _strip_json_code_fence(text: str) -> str:
    clean = str(text or "").strip()
    clean = re.sub(r"^```(?:json)?\s*", "", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\s*```$", "", clean)
    return clean.strip()


def _normalize_dialogue_narration_value(text: str) -> str:
    """Decode transport-level double-escaped line breaks after JSON parsing."""

    current = str(text or "")
    if "\\" not in current:
        return current
    return (
        current.replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\r", "\n")
    )


def _load_dialogue_narration_json(clean: str) -> object:
    """Load the strict ledger object, even when a text model wraps it."""

    text = str(clean or "").strip()
    decoder = json.JSONDecoder(object_pairs_hook=_strict_json_object)
    starts = [0] if text.startswith("{") else []
    starts.extend(match.start() for match in re.finditer(r"\{", text) if match.start() not in starts)
    first_error: Exception | None = None
    for start in starts:
        try:
            payload, _end = decoder.raw_decode(text[start:])
        except _DuplicateDialogueLedgerKey:
            raise
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            if first_error is None:
                first_error = exc
            continue
        if isinstance(payload, dict):
            return payload
    if first_error is not None:
        raise first_error
    return json.loads(text, object_pairs_hook=_strict_json_object)


def _source_dialogue_keys(plan: DialogueLedger | None) -> tuple[set[str], set[str]]:
    if not isinstance(plan, DialogueLedger):
        return set(), set()
    line_keys: set[str] = set()
    body_keys: set[str] = set()
    for entry in plan.entries:
        parsed = parse_protected_dialogue_line(entry.dialogue_line)
        if parsed is None:
            continue
        line_keys.add(parsed.key)
        body_keys.add(re.sub(r"\s+", "", parsed.body))
    return line_keys, body_keys


def _dialogue_body_replay_key(text: str) -> str:
    key = re.sub(r"\s+", "", str(text or ""))
    key = key.strip("“”\"'‘’")
    return re.sub(r"[。！？!?，,、；;：:…]+$", "", key)


def _strip_source_dialogue_replay_from_narration(
    text: str,
    *,
    plan: DialogueLedger | None,
) -> tuple[str, bool]:
    """Remove exact source-dialogue replays leaked into writable B slots.

    The immutable G slots still restore those source lines once.  This only
    de-duplicates model output from the same response; unknown dialogue remains
    for the normal hard rejection path.
    """

    if not isinstance(plan, DialogueLedger):
        return str(text or ""), False
    source_line_keys, source_body_keys = _source_dialogue_keys(plan)
    source_body_replay_keys = {
        _dialogue_body_replay_key(body_key)
        for body_key in source_body_keys
        if _dialogue_body_replay_key(body_key)
    }
    stripped_any = False
    kept_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "")
        protected = parse_protected_dialogue_line(line)
        if protected is not None:
            if (
                protected.key in source_line_keys
                or _dialogue_body_replay_key(protected.body) in source_body_replay_keys
            ):
                stripped_any = True
                continue
            kept_lines.append(line)
            continue
        parsed = parse_selected_dialogue_line(line)
        if parsed is not None and (
            parsed.key in source_line_keys
            or _dialogue_body_replay_key(parsed.body) in source_body_replay_keys
        ):
            stripped_any = True
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines).strip(), stripped_any


def _strip_unexpected_bracket_dialogue_from_narration(
    text: str,
    *,
    allowed_additional_dialogue_text: str = "",
) -> tuple[str, bool]:
    allowed_lines = {
        item.line
        for item in extract_protected_dialogue_lines(allowed_additional_dialogue_text)
    }
    stripped_any = False
    kept_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "")
        if parse_protected_dialogue_line(line) is not None and line not in allowed_lines:
            stripped_any = True
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines).strip(), stripped_any


def _narration_contains_dialogue(
    text: str,
    *,
    plan: DialogueLedger | None = None,
) -> bool:
    source_line_keys, source_body_keys = _source_dialogue_keys(plan)
    for line in str(text or "").splitlines():
        if not str(line or "").strip():
            continue
        if parse_protected_dialogue_line(line) is not None:
            return True
        parsed = parse_selected_dialogue_line(line)
        if parsed is None:
            continue
        if not isinstance(plan, DialogueLedger):
            return True
        body_key = re.sub(r"\s+", "", parsed.body)
        if parsed.key in source_line_keys or body_key in source_body_keys:
            return True
        if any(
            len(source_body_key) >= 6 and source_body_key in body_key
            for source_body_key in source_body_keys
        ):
            return True
    return False


def _narration_contains_disallowed_dialogue(
    text: str,
    *,
    plan: DialogueLedger | None = None,
    allowed_additional_dialogue_text: str = "",
) -> bool:
    """Reject dialogue in a writable gap unless it is exact B-side evidence.

    The merge writer may elect to include an exact secondary-source dialogue
    line.  A-side dialogue is still assembled locally and must never be
    repeated in a narration value.
    """

    source_line_keys, source_body_keys = _source_dialogue_keys(plan)
    allowed_lines = {
        item.line
        for item in extract_protected_dialogue_lines(allowed_additional_dialogue_text)
    }
    source_lines = {
        item.dialogue_line for item in plan.entries
    } if isinstance(plan, DialogueLedger) else set()
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "")
        protected = parse_protected_dialogue_line(line)
        if protected is not None:
            if line in allowed_lines and line not in source_lines:
                continue
            return True
        parsed = parse_selected_dialogue_line(line)
        if parsed is None:
            continue
        if (
            parsed.key in source_line_keys
            or re.sub(r"\s+", "", parsed.body) in source_body_keys
        ):
            return True
        # Colon-form text is accepted as narration analysis unless it exactly
        # replays an A-side dialogue line.  It is not an immutable source slot.
    return False


def _strip_dialogue_gap_labels(text: str) -> str:
    """Remove model-leaked writable B-slot labels without touching dialogue."""

    cleaned_lines: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "")
        previous = None
        while previous != line:
            previous = line
            line = _DIALOGUE_GAP_LABEL_PREFIX_RE.sub("", line, count=1)
        cleaned_lines.append(line.strip())
    return "\n".join(cleaned_lines).strip()


def _dialogue_gap_item_id(value: object) -> str:
    if isinstance(value, dict):
        for key in ("gap_id", "gapId", "id", "key"):
            candidate = str(value.get(key) or "").strip()
            if re.fullmatch(r"B\d{3,}", candidate):
                return candidate
        return ""
    if not isinstance(value, str):
        return ""
    match = _DIALOGUE_GAP_LEADING_ID_RE.search(value)
    return match.group(1) if match else ""


def _dialogue_gap_item_text(value: object) -> object:
    if not isinstance(value, dict):
        return value
    for key in ("text", "narration", "content", "value", "body"):
        if key in value:
            return value.get(key)
    return ""


def _normalize_dialogue_narration_values(
    plan: DialogueLedger,
    narration: list[object],
) -> tuple[list[object], str, str]:
    expected_count = len(plan.gaps)
    item_gap_ids = [_dialogue_gap_item_id(item) for item in narration]
    if not any(item_gap_ids):
        if len(narration) == expected_count:
            return narration, "", ""
        if len(narration) == expected_count + 1:
            head = _dialogue_gap_item_text(narration[0])
            tail = _dialogue_gap_item_text(narration[-1])
            if isinstance(tail, str) and not _strip_dialogue_gap_labels(tail).strip():
                return narration[:-1], "trimmed_empty_trailing_gap", ""
            if (
                isinstance(head, str)
                and not _strip_dialogue_gap_labels(head).strip()
                and plan.gaps
                and not plan.gaps[0].source_text.strip()
            ):
                return narration[1:], "trimmed_empty_leading_gap", ""
        return narration, "", ""

    if not all(item_gap_ids):
        return narration, "", "dialogue_narration_partial_gap_ids"
    indexed: dict[str, object] = {}
    trailing_values: list[str] = []
    expected_ids = set(plan.gap_ids)
    last_gap_id = plan.gap_ids[-1] if plan.gap_ids else ""
    last_gap_number = int(last_gap_id[1:]) if last_gap_id else -1
    for raw_item in narration:
        gap_id = _dialogue_gap_item_id(raw_item)
        text_value = _dialogue_gap_item_text(raw_item)
        if not isinstance(text_value, str):
            return narration, "", "dialogue_narration_non_string_labeled_gap"
        if gap_id in expected_ids:
            if gap_id in indexed:
                if _strip_dialogue_gap_labels(text_value).strip():
                    return narration, "", "dialogue_narration_duplicate_gap_id"
                continue
            indexed[gap_id] = text_value
            continue
        try:
            gap_number = int(gap_id[1:])
        except ValueError:
            return narration, "", "dialogue_narration_bad_gap_id"
        if gap_number <= last_gap_number:
            return narration, "", "dialogue_narration_unknown_gap_id"
        cleaned_extra = _strip_dialogue_gap_labels(text_value)
        if cleaned_extra:
            trailing_values.append(cleaned_extra)

    if set(indexed) != expected_ids:
        return narration, "", "dialogue_narration_missing_gap_id"

    ordered = [indexed[gap_id] for gap_id in plan.gap_ids]
    if trailing_values and ordered:
        last_value = _strip_dialogue_gap_labels(str(ordered[-1] or ""))
        ordered[-1] = "\n".join(
            item for item in [last_value, *trailing_values] if item
        )
    reason = ""
    if tuple(item_gap_ids) != plan.gap_ids or trailing_values:
        reason = "aligned_by_gap_ids"
    return ordered, reason, ""


def _normalize_dialogue_narration_mapping(
    plan: DialogueLedger,
    narration: dict[object, object],
) -> tuple[list[object], str, str]:
    expected_ids = set(plan.gap_ids)
    actual_ids = {str(key) for key in narration.keys()}
    missing = [gap_id for gap_id in plan.gap_ids if gap_id not in actual_ids]
    extra = sorted(gap_id for gap_id in actual_ids if gap_id not in expected_ids)
    if missing:
        details = []
        details.append("missing=" + ",".join(missing))
        if extra:
            details.append("extra=" + ",".join(extra))
        return [], "", "dialogue_narration_gap_key_mismatch:" + ";".join(details)
    ordered = [narration[gap_id] for gap_id in plan.gap_ids]
    reason = "aligned_by_gap_ids" if list(narration.keys()) != list(plan.gap_ids) else "keyed_by_gap_ids"
    if extra:
        reason += ":ignored_extra_gap_ids"
    return ordered, reason, ""


def _dialogue_narration_integrity_issue(text: str) -> str:
    raw = str(text or "")
    invisible_count = len(_INVISIBLE_TEXT_CONTROL_RE.findall(raw))
    if invisible_count >= 3:
        return "dialogue_narration_invisible_control_chars"
    cleaned = _INVISIBLE_TEXT_CONTROL_RE.sub("", raw)
    compact = _PUNCT_OR_SPACE_RE.sub("", cleaned)
    if len(compact) >= 300:
        unique_chars = len(set(compact))
        unique_ratio = unique_chars / max(len(compact), 1)
        punctuation_count = len(re.findall(r"[，。！？!?；;：:、]", cleaned))
        if (
            unique_chars >= _MIN_REPETITIVE_FILLER_UNIQUE_CHARS
            and unique_ratio < 0.12
            and punctuation_count <= max(1, len(compact) // 300)
        ):
            return "dialogue_narration_repetitive_filler"
    return ""


def dialogue_narration_increment_boundaries(text: str) -> tuple[int, int, bool]:
    """Count increment markers and verify that they form non-nested pairs."""

    tokens = re.findall(
        rf"({_INCREMENT_OPEN_MARKER_PATTERN}|\[增量结束\])",
        str(text or ""),
    )
    depth = 0
    balanced = True
    for token in tokens:
        if token != "[增量结束]":
            if depth != 0:
                balanced = False
            depth += 1
        else:
            if depth != 1:
                balanced = False
            depth -= 1
    open_count = sum(token != "[增量结束]" for token in tokens)
    close_count = tokens.count("[增量结束]")
    return open_count, close_count, balanced and depth == 0 and open_count == close_count


def dialogue_narration_plain_narration_chars(text: str) -> int:
    """Count visible narration that stays outside increment marker blocks."""

    raw = str(text or "")
    marker_re = re.compile(_INCREMENT_MARKER_PATTERN)
    depth = 0
    plain_chars = 0
    cursor = 0
    for match in marker_re.finditer(raw):
        if depth == 0:
            plain_chars += _visible_chars(raw[cursor : match.start()])
        if match.group(0) != "[增量结束]":
            depth += 1
        else:
            depth = max(depth - 1, 0)
        cursor = match.end()
    if depth == 0:
        plain_chars += _visible_chars(raw[cursor:])
    return plain_chars


def _dialogue_narration_plain_narration_missing(
    plan: DialogueLedger,
    values: list[str],
    *,
    allow_additional_dialogue: bool = False,
) -> bool:
    """Reject a multi-gap draft whose entire narration is marked as increment."""

    nonempty_source_gaps = sum(bool(gap.source_text.strip()) for gap in plan.gaps)
    if nonempty_source_gaps < 2:
        return False
    if not any(dialogue_narration_increment_boundaries(value)[0] for value in values):
        return False
    # Merge may place an exact B-side dialogue evidence group inside an
    # increment block; that dialogue is itself visible non-narrative content,
    # and the merge-specific evidence/order gates validate it separately.
    if allow_additional_dialogue:
        return False
    nonempty_values = [str(value or "").strip() for value in values if str(value or "").strip()]
    if (
        nonempty_values
        and not allow_additional_dialogue
        and re.match(_INCREMENT_OPEN_MARKER_PATTERN, nonempty_values[0])
    ):
        return True
    return sum(dialogue_narration_plain_narration_chars(value) for value in values) == 0


def _assemble_dialogue_narration_values(
    plan: DialogueLedger,
    values: list[str],
) -> str:
    output_lines: list[str] = []
    for index, gap in enumerate(plan.gaps):
        narration = str(values[index] or "").strip()
        if narration:
            output_lines.extend(narration.splitlines())
        if index < len(plan.groups):
            output_lines.extend(plan.groups[index].lines)
    return "\n".join(output_lines).strip("\r\n")


def _assemble_strict_dialogue_narration_response(
    plan: DialogueLedger,
    raw_text: str,
    *,
    allowed_additional_dialogue_text: str = "",
) -> tuple[str, bool, str]:
    """Accept only the exact response schema used by one-pass writers.

    This path deliberately performs no wrapper extraction, slot alignment,
    dialogue stripping, source-text restoration, or semantic response repair.
    It only decodes line-break escape artifacts after JSON parsing so the
    provider's exact dialogue strings remain comparable to source evidence.
    The provider still returns the complete ordered B-slot object once, or
    the caller rejects the body before delivery.
    """

    clean = str(raw_text or "").strip()
    if not clean:
        return "", False, "dialogue_narration_empty_response"
    try:
        payload = json.loads(clean, object_pairs_hook=_strict_json_object)
    except _DuplicateDialogueLedgerKey as exc:
        return "", False, f"dialogue_narration_duplicate_key:{exc}"
    except (TypeError, ValueError, json.JSONDecodeError):
        return "", False, "dialogue_narration_invalid_json"

    if not isinstance(payload, dict) or set(payload) != {"plan_id", "narration"}:
        return "", False, "dialogue_narration_invalid_payload_keys"
    if payload.get("plan_id") != plan.plan_id:
        return "", False, "dialogue_narration_plan_id_mismatch"
    narration = payload.get("narration")
    if not isinstance(narration, dict):
        return "", False, "dialogue_narration_invalid_narration_shape"

    expected_ids = list(plan.gap_ids)
    actual_ids = [str(key) for key in narration.keys()]
    missing = [gap_id for gap_id in expected_ids if gap_id not in actual_ids]
    extra = [gap_id for gap_id in actual_ids if gap_id not in set(expected_ids)]
    if missing or extra:
        details = []
        if missing:
            details.append("missing=" + ",".join(missing))
        if extra:
            details.append("extra=" + ",".join(extra))
        return "", False, "dialogue_narration_gap_key_mismatch:" + ";".join(details)
    if actual_ids != expected_ids:
        return "", False, (
            "dialogue_narration_gap_key_order_mismatch:"
            f"expected={','.join(expected_ids)};actual={','.join(actual_ids)}"
        )

    values: list[str] = []
    for gap_id in expected_ids:
        value = narration.get(gap_id)
        if not isinstance(value, str):
            return "", False, f"dialogue_narration_non_string_gap:{gap_id}"
        value = _normalize_dialogue_narration_value(value).strip()
        integrity_issue = _dialogue_narration_integrity_issue(value)
        if integrity_issue:
            return "", False, f"{integrity_issue}:{gap_id}"
        increment_open, increment_close, increment_balanced = (
            dialogue_narration_increment_boundaries(value)
        )
        if not increment_balanced:
            return "", False, (
                f"dialogue_narration_increment_boundary_mismatch:{gap_id}:"
                f"open={increment_open};close={increment_close}"
            )
        if _DIALOGUE_ANY_LEDGER_ID_RE.search(value):
            return "", False, f"dialogue_narration_embedded_ledger_id:{gap_id}"
        if _narration_contains_disallowed_dialogue(
            value,
            plan=plan,
            allowed_additional_dialogue_text=allowed_additional_dialogue_text,
        ):
            return "", False, f"dialogue_narration_unexpected_dialogue:{gap_id}"
        values.append(value)

    if _dialogue_narration_plain_narration_missing(
        plan,
        values,
        allow_additional_dialogue=bool(allowed_additional_dialogue_text),
    ):
        return "", False, "dialogue_narration_plain_narration_missing"

    assembled = _assemble_dialogue_narration_values(plan, values)
    if not protected_dialogue_lines_preserved_with_evidence(
        plan.source_text,
        assembled,
        allowed_additional_dialogue_text=allowed_additional_dialogue_text,
    ):
        return "", False, "dialogue_narration_exact_validation_failed"
    return assembled, True, "dialogue_narration_assembled_strict"


def assemble_dialogue_narration_response(
    plan: DialogueLedger,
    raw_text: str,
    *,
    strict: bool = False,
    allowed_additional_dialogue_text: str = "",
) -> tuple[str, bool, str]:
    """Parse narration JSON and deterministically restore original dialogue.

    A failed response never returns the model's raw JSON as user-facing text.
    A wrong array length, a non-string item, dialogue, or an embedded ledger id
    is rejected before any assembly is attempted.
    """

    if strict:
        return _assemble_strict_dialogue_narration_response(
            plan,
            raw_text,
            allowed_additional_dialogue_text=allowed_additional_dialogue_text,
        )

    clean = _strip_json_code_fence(raw_text)
    if not clean:
        return "", False, "dialogue_narration_empty_response"
    try:
        payload = _load_dialogue_narration_json(clean)
    except _DuplicateDialogueLedgerKey as exc:
        return "", False, f"dialogue_narration_duplicate_key:{exc}"
    except (TypeError, ValueError, json.JSONDecodeError):
        return "", False, "dialogue_narration_invalid_json"

    if not isinstance(payload, dict) or set(payload) != {"plan_id", "narration"}:
        return "", False, "dialogue_narration_invalid_payload_keys"
    if payload.get("plan_id") != plan.plan_id:
        return "", False, "dialogue_narration_plan_id_mismatch"
    narration = payload.get("narration")
    if isinstance(narration, dict):
        narration, normalized_reason, normalized_error = (
            _normalize_dialogue_narration_mapping(
                plan,
                narration,
            )
        )
    elif isinstance(narration, list):
        narration, normalized_reason, normalized_error = (
            _normalize_dialogue_narration_values(
                plan,
                narration,
            )
        )
    else:
        return "", False, "dialogue_narration_invalid_narration_shape"
    if normalized_error:
        return "", False, normalized_error
    if len(narration) != len(plan.gaps):
        return "", False, (
            "dialogue_narration_gap_count_mismatch:"
            f"expected={len(plan.gaps)};actual={len(narration)}"
        )

    values: list[str] = []
    cleanup_reasons: list[str] = []
    for index, gap_id in enumerate(plan.gap_ids):
        value = narration[index]
        if not isinstance(value, str):
            return "", False, f"dialogue_narration_non_string_gap:{gap_id}"
        value = _normalize_dialogue_narration_value(value)
        value = _strip_dialogue_gap_labels(value)
        value, stripped_source_dialogue = _strip_source_dialogue_replay_from_narration(
            value,
            plan=plan,
        )
        if stripped_source_dialogue and not value and plan.gaps[index].source_text.strip():
            value = plan.gaps[index].source_text.strip()
        value, stripped_unexpected_dialogue = (
            _strip_unexpected_bracket_dialogue_from_narration(
                value,
                allowed_additional_dialogue_text=allowed_additional_dialogue_text,
            )
        )
        if (
            stripped_unexpected_dialogue
            and not value
            and plan.gaps[index].source_text.strip()
        ):
            return "", False, f"dialogue_narration_unexpected_dialogue:{gap_id}"
        if stripped_unexpected_dialogue and "stripped_unexpected_dialogue" not in cleanup_reasons:
            cleanup_reasons.append("stripped_unexpected_dialogue")
        integrity_issue = _dialogue_narration_integrity_issue(value)
        if integrity_issue:
            return "", False, f"{integrity_issue}:{gap_id}"
        if _DIALOGUE_ANY_LEDGER_ID_RE.search(value):
            return "", False, f"dialogue_narration_embedded_ledger_id:{gap_id}"
        if _narration_contains_disallowed_dialogue(
            value,
            plan=plan,
            allowed_additional_dialogue_text=allowed_additional_dialogue_text,
        ):
            return "", False, f"dialogue_narration_unexpected_dialogue:{gap_id}"
        values.append(value)

    if _dialogue_narration_plain_narration_missing(plan, values):
        return "", False, "dialogue_narration_plain_narration_missing"

    assembled = _assemble_dialogue_narration_values(plan, values)
    expected_dialogue = [item.dialogue_line for item in plan.entries]
    actual_dialogue = [
        item.line for item in extract_protected_dialogue_lines(assembled)
    ]
    if actual_dialogue != expected_dialogue:
        return "", False, "dialogue_narration_exact_validation_failed"
    reason = "dialogue_narration_assembled"
    suffixes = [item for item in [normalized_reason, *cleanup_reasons] if item]
    if suffixes:
        reason += ":" + ":".join(suffixes)
    return assembled, True, reason


def _extract_partial_json_string_property(
    text: str,
    property_name: str,
) -> tuple[str, bool] | None:
    match = re.search(
        rf'"{re.escape(str(property_name or ""))}"\s*:\s*"',
        str(text or ""),
    )
    if not match:
        return None
    index = match.end()
    chars: list[str] = []
    escape_map = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }
    raw = str(text or "")
    while index < len(raw):
        char = raw[index]
        if char == '"':
            return "".join(chars), True
        if char != "\\":
            chars.append(char)
            index += 1
            continue
        index += 1
        if index >= len(raw):
            return "".join(chars), False
        escaped = raw[index]
        if escaped == "u":
            hex_value = raw[index + 1 : index + 5]
            if len(hex_value) < 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", hex_value):
                return "".join(chars), False
            chars.append(chr(int(hex_value, 16)))
            index += 5
            continue
        chars.append(escape_map.get(escaped, escaped))
        index += 1
    return "".join(chars), False


def _extract_partial_json_string_array_property(
    text: str,
    property_name: str,
) -> tuple[list[tuple[str, bool]], bool] | None:
    raw = str(text or "")
    match = re.search(
        rf'"{re.escape(str(property_name or ""))}"\s*:\s*\[',
        raw,
    )
    if not match:
        return None
    index = match.end()
    items: list[tuple[str, bool]] = []
    escape_map = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }
    while True:
        while index < len(raw) and raw[index].isspace():
            index += 1
        if index >= len(raw):
            return items, False
        if raw[index] == "]":
            return items, True
        if items:
            if raw[index] != ",":
                return items, False
            index += 1
            while index < len(raw) and raw[index].isspace():
                index += 1
            if index >= len(raw):
                return items, False
        if raw[index] != '"':
            return items, False
        index += 1
        chars: list[str] = []
        complete = False
        while index < len(raw):
            char = raw[index]
            if char == '"':
                index += 1
                complete = True
                break
            if char != "\\":
                chars.append(char)
                index += 1
                continue
            index += 1
            if index >= len(raw):
                break
            escaped = raw[index]
            if escaped == "u":
                hex_value = raw[index + 1 : index + 5]
                if len(hex_value) < 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", hex_value):
                    break
                chars.append(chr(int(hex_value, 16)))
                index += 5
                continue
            if escaped not in escape_map:
                return items, False
            chars.append(escape_map[escaped])
            index += 1
        items.append(("".join(chars), complete))
        if not complete:
            return items, False


def _read_partial_json_string(raw: str, index: int) -> tuple[str, bool, int] | None:
    if index >= len(raw) or raw[index] != '"':
        return None
    index += 1
    chars: list[str] = []
    escape_map = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }
    while index < len(raw):
        char = raw[index]
        if char == '"':
            return "".join(chars), True, index + 1
        if char != "\\":
            chars.append(char)
            index += 1
            continue
        index += 1
        if index >= len(raw):
            return "".join(chars), False, index
        escaped = raw[index]
        if escaped == "u":
            hex_value = raw[index + 1 : index + 5]
            if len(hex_value) < 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", hex_value):
                return "".join(chars), False, index
            chars.append(chr(int(hex_value, 16)))
            index += 5
            continue
        if escaped not in escape_map:
            return None
        chars.append(escape_map[escaped])
        index += 1
    return "".join(chars), False, index


def _extract_partial_json_string_object_property(
    text: str,
    property_name: str,
) -> tuple[list[tuple[str, str, bool]], bool] | None:
    raw = str(text or "")
    match = re.search(
        rf'"{re.escape(str(property_name or ""))}"\s*:\s*\{{',
        raw,
    )
    if not match:
        return None
    index = match.end()
    items: list[tuple[str, str, bool]] = []
    while True:
        while index < len(raw) and raw[index].isspace():
            index += 1
        if index >= len(raw):
            return items, False
        if raw[index] == "}":
            return items, True
        if items:
            if raw[index] != ",":
                return items, False
            index += 1
            while index < len(raw) and raw[index].isspace():
                index += 1
            if index >= len(raw):
                return items, False
        key_result = _read_partial_json_string(raw, index)
        if key_result is None:
            return items, False
        key, key_complete, index = key_result
        if not key_complete:
            return items, False
        while index < len(raw) and raw[index].isspace():
            index += 1
        if index >= len(raw) or raw[index] != ":":
            return items, False
        index += 1
        while index < len(raw) and raw[index].isspace():
            index += 1
        value_result = _read_partial_json_string(raw, index)
        if value_result is None:
            return items, False
        value, value_complete, index = value_result
        items.append((key, value, value_complete))
        if not value_complete:
            return items, False


def extract_completed_dialogue_narration_slots(
    plan: DialogueLedger,
    raw_text: str,
) -> tuple[dict[str, str], bool, str]:
    """Recover only verified, fully closed narration strings from a truncation.

    This is intentionally narrower than final assembly: it is only for a
    response whose JSON object was cut off at the end.  The returned mapping
    contains the leading, model-writable B slots that are complete and safe to
    reuse.  It never contains a partial string, model dialogue, ledger ids, an
    unrecognised slot label, or data from an unverified ledger plan.
    """

    clean = _strip_json_code_fence(raw_text)
    if not clean:
        return {}, False, "dialogue_narration_partial_empty_response"

    try:
        json.loads(clean, object_pairs_hook=_strict_json_object)
    except _DuplicateDialogueLedgerKey as exc:
        return {}, False, f"dialogue_narration_partial_duplicate_key:{exc}"
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    else:
        # A complete response must follow the normal, complete-response
        # assembler.  Partial recovery must never bypass that contract.
        return {}, False, "dialogue_narration_partial_not_truncated"

    streamed_plan_id = _extract_partial_json_string_property(clean, "plan_id")
    if streamed_plan_id is None or not streamed_plan_id[1]:
        return {}, False, "dialogue_narration_partial_plan_id_incomplete"
    if streamed_plan_id[0] != plan.plan_id:
        return {}, False, "dialogue_narration_partial_plan_id_mismatch"

    # Recover only the strict schema's known prefix.  In particular, do not
    # search arbitrary malformed JSON for a plan id and then trust a later
    # narration payload from an unknown stream shape.
    expected_plan_literal = json.dumps(plan.plan_id, ensure_ascii=False)
    expected_opening = re.compile(
        rf'^\s*\{{\s*"plan_id"\s*:\s*{re.escape(expected_plan_literal)}'
        r'\s*,\s*"narration"\s*:\s*(?:\[|\{)'
    )
    if not expected_opening.match(clean):
        return {}, False, "dialogue_narration_partial_payload_opening_invalid"

    extracted_array = _extract_partial_json_string_array_property(
        clean,
        "narration",
    )
    extracted_object = (
        None
        if extracted_array is not None
        else _extract_partial_json_string_object_property(clean, "narration")
    )
    if extracted_array is None and extracted_object is None:
        return {}, False, "dialogue_narration_partial_narration_missing"

    slots: dict[str, str] = {}
    if extracted_array is not None:
        items, array_closed = extracted_array
        if len(items) > len(plan.gaps):
            return {}, False, "dialogue_narration_partial_gap_count_exceeds_plan"
        if array_closed and not re.search(r"\]\s*$", clean):
            return {}, False, "dialogue_narration_partial_unknown_trailing_content"
        stream_items = [
            (plan.gap_ids[index], value, complete)
            for index, (value, complete) in enumerate(items)
        ]
    else:
        items, object_closed = extracted_object or ([], False)
        if len(items) > len(plan.gaps):
            return {}, False, "dialogue_narration_partial_gap_count_exceeds_plan"
        if object_closed and not re.search(r"\}\s*$", clean):
            return {}, False, "dialogue_narration_partial_unknown_trailing_content"
        stream_items = items

    seen_gap_ids: set[str] = set()
    for index, (gap_id, value, complete) in enumerate(stream_items):
        if index >= len(plan.gap_ids):
            return {}, False, "dialogue_narration_partial_gap_count_exceeds_plan"
        expected_gap_id = plan.gap_ids[index]
        labeled_gap_id = _dialogue_gap_item_id(value)
        if gap_id != expected_gap_id or (labeled_gap_id and labeled_gap_id != gap_id):
            return {}, False, "dialogue_narration_partial_gap_id_mismatch"
        if gap_id in seen_gap_ids:
            return {}, False, "dialogue_narration_partial_duplicate_gap_id"
        seen_gap_ids.add(gap_id)
        if not complete:
            break
        value = _strip_dialogue_gap_labels(value)
        value, stripped_source_dialogue = _strip_source_dialogue_replay_from_narration(
            value,
            plan=plan,
        )
        if stripped_source_dialogue and not value and plan.gaps[index].source_text.strip():
            value = plan.gaps[index].source_text.strip()
        integrity_issue = _dialogue_narration_integrity_issue(value)
        if integrity_issue:
            return {}, False, f"{integrity_issue}:{gap_id}"
        if _DIALOGUE_ANY_LEDGER_ID_RE.search(value):
            return {}, False, f"dialogue_narration_embedded_ledger_id:{gap_id}"
        if _narration_contains_dialogue(value, plan=plan):
            return {}, False, f"dialogue_narration_unexpected_dialogue:{gap_id}"
        slots[gap_id] = value

    if not slots:
        return {}, False, "dialogue_narration_partial_no_completed_slots"

    # This mirrors final assembly's immutable-dialogue check before any caller
    # can reuse the recovered strings.  Missing later B slots are deliberately
    # empty here; their source dialogue still must remain exact and ordered.
    provisional_values = [slots.get(gap_id, "") for gap_id in plan.gap_ids]
    provisional = _assemble_dialogue_narration_values(plan, provisional_values)
    expected_dialogue = [item.dialogue_line for item in plan.entries]
    actual_dialogue = [
        item.line for item in extract_protected_dialogue_lines(provisional)
    ]
    if actual_dialogue != expected_dialogue:
        return {}, False, "dialogue_narration_partial_exact_validation_failed"

    return (
        slots,
        True,
        f"dialogue_narration_partial_slots_extracted:count={len(slots)}",
    )


def render_dialogue_narration_preview(
    plan: DialogueLedger,
    partial: str,
    *,
    allowed_additional_dialogue_text: str = "",
) -> str:
    """Render safe streaming narration while hydrating dialogue locally."""

    raw = str(partial or "")
    if not raw:
        return ""
    assembled, accepted, _reason = assemble_dialogue_narration_response(
        plan,
        raw,
        allowed_additional_dialogue_text=allowed_additional_dialogue_text,
    )
    if accepted:
        return assembled
    try:
        # A syntactically complete but contract-invalid response (wrong item
        # count/type, dialogue, ids, stale plan, etc.) must disappear from the
        # preview just as it is rejected by final assembly.
        json.loads(_strip_json_code_fence(raw))
    except (TypeError, ValueError, json.JSONDecodeError):
        pass
    else:
        return ""

    streamed_plan_id = _extract_partial_json_string_property(raw, "plan_id")
    if (
        streamed_plan_id is None
        or not streamed_plan_id[1]
        or streamed_plan_id[0] != plan.plan_id
    ):
        return ""

    extracted_array = _extract_partial_json_string_array_property(raw, "narration")
    extracted_object = (
        None
        if extracted_array is not None
        else _extract_partial_json_string_object_property(raw, "narration")
    )
    if extracted_array is None and extracted_object is None:
        return ""
    if extracted_array is not None:
        stream_items = [
            (plan.gap_ids[index], narration, complete)
            for index, (narration, complete) in enumerate(extracted_array[0][: len(plan.gaps)])
        ]
    else:
        stream_items = list((extracted_object or ([], False))[0][: len(plan.gaps)])
    rendered_lines: list[str] = []
    seen_gap_ids: set[str] = set()
    for index, (gap_id, narration, complete) in enumerate(stream_items):
        if index >= len(plan.gap_ids):
            break
        if gap_id != plan.gap_ids[index] or gap_id in seen_gap_ids:
            return ""
        seen_gap_ids.add(gap_id)
        narration = _strip_dialogue_gap_labels(narration)
        if _dialogue_narration_integrity_issue(narration):
            break
        if _DIALOGUE_ANY_LEDGER_ID_RE.search(narration):
            break
        if _narration_contains_disallowed_dialogue(
            narration,
            plan=plan,
            allowed_additional_dialogue_text=allowed_additional_dialogue_text,
        ):
            break
        clean_narration = narration.strip()
        if clean_narration:
            rendered_lines.extend(clean_narration.splitlines())
        if not complete:
            break
        if index < len(plan.groups):
            rendered_lines.extend(plan.groups[index].lines)
    return "\n".join(rendered_lines).strip("\r\n")


def dialogue_placeholder_contract(
    plan: ProtectedDialoguePlaceholderPlan,
    *,
    allowed_additional_dialogue_text: str = "",
) -> str:
    additional_count = len(
        extract_protected_dialogue_lines(allowed_additional_dialogue_text)
    )
    if not plan.entries:
        if not additional_count:
            return ""
        return (
            f"辅稿对白证据合同：A 稿没有锁定对白，B 稿提供了 {additional_count} 条候选原文对白。"
            "只允许选择与当前矛盾直接相关的连续 B 稿对白，并在原剧情位置逐行逐字照录；"
            "不能改角色、改字、拼接、重复或输出 A/B 两稿都没有的新对白。"
            "增量块只允许使用标准类型开头标签（如 [人物心理增量]、[镜头语言增量]）和精确结束字面量 [增量结束]，禁止输出 [/增量结束]、[增量/结束]、全角括号、Markdown、XML 或 HTML 变体。"
        )
    first = plan.entries[0].slot_id
    last = plan.entries[-1].slot_id
    additional_rule = (
        f"占位行之外，只允许从辅稿对白证据池中选用原文已有的 {additional_count} 条候选对白；"
        "选中的辅稿对白必须整行逐字照录，不能改角色、改字、拼接、重复或脱离原剧情位置，"
        "也不能输出 A/B 两稿都没有的新对白。"
        if additional_count
        else "禁止在占位行之外输出任何 [角色名] 或 【角色名】 对白、角色台词或新增对白。"
    )
    return (
        f"对白装配硬合同：原稿的 {plan.count} 条锁定对白已经替换为 {first}-{last} 占位行。"
        f"这些占位行合计正好占 {plan.placeholder_chars} 个软件可见字符，与原稿锁定对白字数完全相同；"
        "占位行不是旁白，也不是待改写文本；必须在原剧情位置逐行原样输出，占位行的总数、"
        "编号、顺序和每行全部字符必须与原稿材料完全一致，不能复制、删除、改写、拆分或挪动。"
        f"{additional_rule}"
        "增量块只允许使用标准类型开头标签（如 [人物心理增量]、[镜头语言增量]）和精确结束字面量 [增量结束]，禁止输出 [/增量结束]、[增量/结束]、全角括号、Markdown、XML 或 HTML 变体。"
        "软件只会在编号数量完整、编号唯一且顺序正确时，把用户原稿的锁定对白按编号原样装配回正文；"
        "编号周围的占位填充字符即使漂移也会被整行丢弃，不会进入成稿；"
        "任何编号缺失、额外、重复或乱序都会拒绝本次成稿。"
    )


def _placeholder_lines_in_text(text: str) -> list[str]:
    return [
        str(line or "")
        for line in str(text or "").splitlines()
        if _DIALOGUE_PLACEHOLDER_ID_RE.search(str(line or ""))
    ]


def restore_dialogue_placeholders(
    plan: ProtectedDialoguePlaceholderPlan,
    result_text: str,
    *,
    allowed_additional_dialogue_text: str = "",
) -> tuple[str, bool, str]:
    """Assemble source dialogue when ids are complete, unique and ordered.

    Older models sometimes preserve ``D001`` while changing decorative filler
    characters around it.  The id is the authority; the whole id-bearing line
    is discarded and replaced with the corresponding source dialogue.  A
    missing, duplicated, unknown, or reordered id is still a hard failure.
    """

    clean = str(result_text or "").strip("\r\n")
    if not plan.entries:
        if extract_protected_dialogue_lines(clean) and not protected_dialogue_lines_preserved_with_evidence(
            "",
            clean,
            allowed_additional_dialogue_text=allowed_additional_dialogue_text,
        ):
            return clean, False, "unexpected_protected_dialogue"
        return clean, True, "no_protected_dialogue"
    source_dialogue = "\n".join(item.dialogue_line for item in plan.entries)
    if protected_dialogue_lines_preserved_with_evidence(
        source_dialogue,
        clean,
        allowed_additional_dialogue_text=allowed_additional_dialogue_text,
    ):
        return clean, True, "dialogue_already_exact"
    expected_ids = [item.slot_id for item in plan.entries]
    actual_ids = _DIALOGUE_PLACEHOLDER_ID_RE.findall(clean)
    if (
        actual_ids != expected_ids
        or len(actual_ids) != len(set(actual_ids))
    ):
        return clean, False, (
            "dialogue_placeholder_sequence_mismatch:"
            f"expected={expected_ids};actual={actual_ids}"
        )

    replacements = {item.slot_id: item.dialogue_line for item in plan.entries}
    restored_lines: list[str] = []
    for raw_line in clean.splitlines():
        slot_ids = _DIALOGUE_PLACEHOLDER_ID_RE.findall(str(raw_line or ""))
        if not slot_ids:
            restored_lines.append(raw_line)
            continue
        restored_lines.extend(replacements[slot_id] for slot_id in slot_ids)
    restored = "\n".join(restored_lines)
    if not protected_dialogue_lines_preserved_with_evidence(
        source_dialogue,
        restored,
        allowed_additional_dialogue_text=allowed_additional_dialogue_text,
    ):
        return clean, False, "dialogue_placeholder_restore_validation_failed"
    return restored, True, "dialogue_placeholders_restored"


def render_dialogue_placeholders_for_preview(
    plan: ProtectedDialoguePlaceholderPlan,
    partial_text: str,
) -> str:
    """Render an append-only streaming preview without exposing slot markers.

    A provider stream grows token by token.  Replacing a slot as soon as its
    final character arrives rewrites the already-visible partial slot and
    breaks that append-only contract.  Keep a possible slot line private until
    its terminating newline proves the line complete, then append the original
    dialogue once.  Ordinary narration is still returned immediately.
    """

    if not plan.entries:
        return str(partial_text or "")
    replacements = {item.slot_id: item.dialogue_line for item in plan.entries}
    placeholder_candidates = tuple(
        candidate
        for item in plan.entries
        for candidate in (item.slot_id, item.placeholder_line, f"【{item.slot_id}对白】")
    )
    parts = str(partial_text or "").splitlines(keepends=True)
    rendered: list[str] = []
    for index, raw_part in enumerate(parts):
        part = str(raw_part or "")
        line = part.rstrip("\r\n")
        line_ending = part[len(line):]
        line_complete = bool(line_ending)
        slot_ids = _DIALOGUE_PLACEHOLDER_ID_RE.findall(line)
        replacement = replacements.get(slot_ids[0]) if len(slot_ids) == 1 else None
        if replacement is not None:
            if line_complete:
                rendered.append(replacement + line_ending)
            continue
        is_unterminated_tail = index == len(parts) - 1 and not line_complete
        stripped_line = line.lstrip()
        possible_slot_tail = bool(stripped_line) and any(
            candidate.startswith(stripped_line)
            for candidate in placeholder_candidates
        )
        if is_unterminated_tail and (slot_ids or possible_slot_tail):
            continue
        rendered.append(part)
    return "".join(rendered)


def _clean_dialogue_role(role: str) -> str:
    clean = str(role or "").strip().rstrip(" :：_—-")
    while True:
        before = clean
        for word in _ROLE_SUFFIX_WORDS:
            if clean.endswith(word):
                clean = clean[: -len(word)].strip().rstrip(" :：_—-")
                break
        if clean == before:
            break
    clean = re.sub(r"\s+", "", clean)
    return clean.strip("[]【】()（）:：、，,.。 ")


def parse_protected_dialogue_line(line: str) -> SelectedDialogueLine | None:
    """Parse one immutable bracket-labelled dialogue line losslessly.

    Both supported bracket styles are valid product input.  ``line`` keeps
    the user's exact characters (including bracket style and spacing), while
    ``key`` remains a normalized legacy comparison key for local repair code.
    """

    raw_line = str(line or "")
    match = _EXPLICIT_PROTECTED_DIALOGUE_RE.match(raw_line)
    if not match:
        return None
    role = match.group(1) or match.group(2) or ""
    raw_body = str(match.group(3) or "")
    role_key = _clean_dialogue_role(role)
    if (
        not role_key
        or role_key in INCREMENT_MARKER_LABEL_BY_KEY.values()
        or role_key.startswith(_BLOCKED_ROLE_PREFIXES)
        or re.search(r"[，。！？!?；;、]", role_key)
    ):
        return None
    body = raw_body.strip()
    literal_body = re.match(r"^(?:台词|对白)\s*[：:]\s*(\S.*)$", body)
    if literal_body:
        body = str(literal_body.group(1) or "").strip()
    if not body:
        return None
    body_key = re.sub(r"\s+", "", body)
    return SelectedDialogueLine(
        role=role_key,
        body=body,
        line=raw_line,
        key=f"[{role_key}]{body_key}",
    )


def parse_selected_dialogue_line(line: str) -> SelectedDialogueLine | None:
    protected = parse_protected_dialogue_line(line)
    if protected is not None:
        return protected
    text = str(line or "").replace("\u3000", " ").strip()
    match = re.match(
        r"^([\u4e00-\u9fffA-Za-z0-9·•《》（）()]{1,18})\s*[：:]\s*(\S.*)$",
        text,
    )
    if not match:
        return None
    role, body = match.groups()
    role_key = _clean_dialogue_role(role)
    if (
        not role_key
        or role_key.startswith(_BLOCKED_ROLE_PREFIXES)
        or re.search(r"[，。！？!?；;、]", role_key)
    ):
        return None
    body = str(body or "").strip()
    if not body:
        return None
    body_key = re.sub(r"\s+", "", body)
    source_line = f"[{role_key}]{body}"
    return SelectedDialogueLine(
        role=role_key,
        body=body,
        line=source_line,
        key=f"[{role_key}]{body_key}",
    )


def extract_selected_dialogue_blocks(text: str, min_lines: int = 2) -> list[SelectedDialogueBlock]:
    blocks: list[SelectedDialogueBlock] = []
    current: list[SelectedDialogueLine] = []

    def flush_current() -> None:
        nonlocal current
        if len(current) >= min_lines:
            blocks.append(
                SelectedDialogueBlock(
                    lines=tuple(item.line for item in current),
                    keys=tuple(item.key for item in current),
                    roles=tuple(item.role for item in current),
                )
            )
        current = []

    for raw_line in str(text or "").splitlines():
        parsed = parse_selected_dialogue_line(raw_line)
        if parsed is None:
            flush_current()
            continue
        current.append(parsed)
    flush_current()
    return blocks


def extract_protected_dialogue_lines(text: str) -> list[SelectedDialogueLine]:
    protected: list[SelectedDialogueLine] = []
    for raw_line in str(text or "").splitlines():
        parsed = parse_protected_dialogue_line(raw_line)
        if parsed is not None:
            protected.append(parsed)
    return protected


def _find_contiguous(values: list[str | None], needle: tuple[str, ...], start: int) -> int:
    if not needle:
        return -1
    start = max(0, min(start, len(values)))
    max_start = len(values) - len(needle)
    for index in range(start, max_start + 1):
        if tuple(values[index : index + len(needle)]) == needle:
            return index
    return -1


def _find_ordered_positions(
    values: list[str | None],
    needle: tuple[str, ...],
    start: int,
) -> list[int] | None:
    if not needle:
        return None
    positions: list[int] = []
    target_index = 0
    start = max(0, min(start, len(values)))
    for index in range(start, len(values)):
        if values[index] == needle[target_index]:
            positions.append(index)
            target_index += 1
            if target_index >= len(needle):
                return positions
    return None


def _find_ordered_subset_positions(
    values: list[str | None],
    needle: tuple[str, ...],
    start: int,
) -> list[int]:
    if not needle:
        return []
    positions: list[int] = []
    target_index = 0
    start = max(0, min(start, len(values)))
    for index in range(start, len(values)):
        value = values[index]
        if value is None:
            continue
        while target_index < len(needle) and needle[target_index] != value:
            target_index += 1
        if target_index >= len(needle):
            break
        positions.append(index)
        target_index += 1
    return positions


def _replacement_threshold(block_length: int) -> int:
    if block_length <= 2:
        return 1
    return max(2, (block_length + 1) // 2)


def _replace_region(
    lines: list[str],
    block: SelectedDialogueBlock,
    positions: list[int],
) -> tuple[list[str], bool, int]:
    first = positions[0]
    last = positions[-1]
    matched_positions = set(positions)
    moved_lines = [
        lines[index]
        for index in range(first, last + 1)
        if index not in matched_positions and str(lines[index] or "").strip()
    ]
    replacement = list(block.lines) + moved_lines
    updated = lines[:first] + replacement + lines[last + 1 :]
    return updated, updated != lines, first + len(replacement)


def _repair_one_dialogue_block(
    lines: list[str],
    block: SelectedDialogueBlock,
    cursor: int,
) -> tuple[list[str], bool, int]:
    parsed = [parse_selected_dialogue_line(line) for line in lines]
    keys = [item.key if item else None for item in parsed]
    roles = [item.role if item else None for item in parsed]

    contiguous_start = _find_contiguous(keys, block.keys, cursor)
    if contiguous_start >= 0:
        positions = list(range(contiguous_start, contiguous_start + len(block.keys)))
        return _replace_region(lines, block, positions)

    positions = _find_ordered_positions(keys, block.keys, cursor)
    if positions:
        return _replace_region(lines, block, positions)

    subset_positions = _find_ordered_subset_positions(keys, block.keys, cursor)
    if len(subset_positions) >= _replacement_threshold(len(block.keys)):
        return _replace_region(lines, block, subset_positions)

    role_positions = _find_ordered_positions(roles, block.roles, cursor)
    if role_positions:
        return _replace_region(lines, block, role_positions)

    role_subset_positions = _find_ordered_subset_positions(roles, block.roles, cursor)
    if len(role_subset_positions) >= _replacement_threshold(len(block.roles)):
        return _replace_region(lines, block, role_subset_positions)

    return lines, False, cursor


def selected_dialogue_blocks_preserved(source_text: str, result_text: str) -> bool:
    blocks = extract_selected_dialogue_blocks(source_text)
    if not blocks:
        return True
    result_lines = [line.strip() for line in str(result_text or "").splitlines() if line.strip()]
    result_keys = [
        parsed.key if (parsed := parse_selected_dialogue_line(line)) is not None else None
        for line in result_lines
    ]
    cursor = 0
    for block in blocks:
        found = _find_contiguous(result_keys, block.keys, cursor)
        if found < 0:
            return False
        cursor = found + len(block.keys)
    return True


def protected_dialogue_lines_preserved(source_text: str, result_text: str) -> bool:
    expected = extract_protected_dialogue_lines(source_text)
    actual = extract_protected_dialogue_lines(result_text)
    return [item.line for item in actual] == [item.line for item in expected]


def protected_dialogue_lines_preserved_with_evidence(
    required_source_text: str,
    result_text: str,
    *,
    allowed_additional_dialogue_text: str = "",
) -> bool:
    """Keep required dialogue exact while allowing evidence-backed additions.

    Merge treats A-draft dialogue as immutable and may selectively adopt exact
    B-draft dialogue.  Every emitted dialogue line must therefore exist in the
    combined A/B evidence with no extra duplication, while all A lines must
    still appear in their original order and multiplicity.
    """

    if not allowed_additional_dialogue_text:
        return protected_dialogue_lines_preserved(required_source_text, result_text)

    required = [
        item.line for item in extract_protected_dialogue_lines(required_source_text)
    ]
    additional = [
        item.line
        for item in extract_protected_dialogue_lines(
            allowed_additional_dialogue_text
        )
    ]
    actual = [item.line for item in extract_protected_dialogue_lines(result_text)]
    required_counts = Counter(required)
    additional_counts = Counter(additional)
    # A/B 中完全相同的对白不是两次独立授权，不能借跨稿重复
    # 多输出一遍。A 稿出现过的行只保留 A 稿原有次数；仅 B 稿
    # 存在的行才按 B 稿原始次数进入证据池。
    allowed_counts = Counter(required_counts)
    for line, count in additional_counts.items():
        if line not in required_counts:
            allowed_counts[line] = count
    actual_counts = Counter(actual)
    if any(count > allowed_counts.get(line, 0) for line, count in actual_counts.items()):
        return False

    cursor = 0
    for line in actual:
        if cursor < len(required) and line == required[cursor]:
            cursor += 1
    return cursor == len(required)


def _dialogue_gap_result_lines(text: str) -> list[str]:
    return [
        str(raw_line or "").strip()
        for raw_line in str(text or "").splitlines()
        if str(raw_line or "").strip()
    ]


def _dialogue_gap_visible_chars(text: str) -> int:
    return _visible_chars(text)


def _result_gaps_for_source_dialogue_groups(
    source_text: str,
    result_text: str,
) -> tuple[DialogueLedger, list[str]] | None:
    _layout, plan = build_dialogue_narration_plan(source_text)
    if not plan.groups:
        return plan, []

    result_lines = _dialogue_gap_result_lines(result_text)
    cursor = 0
    gaps: list[str] = []
    for group in plan.groups:
        group_lines = tuple(str(line or "").strip() for line in group.lines)
        group_index = _find_contiguous(result_lines, group_lines, cursor)
        if group_index < 0:
            return None
        gaps.append("\n".join(result_lines[cursor:group_index]))
        cursor = group_index + len(group_lines)
    gaps.append("\n".join(result_lines[cursor:]))
    return plan, gaps


def audit_protected_dialogue_gap_alignment(
    source_text: str,
    result_text: str,
) -> dict:
    """Check that large narration gaps around locked dialogue did not collapse.

    The dialogue ledger guarantees exact dialogue text, but a model can still
    put the narration that belongs after a dialogue group into the previous
    writable slot.  That leaves the final assembled script with a mid-story
    quote as the last line.  This guard catches that structural order break.
    """

    source_dialogue = extract_protected_dialogue_lines(source_text)
    if not source_dialogue:
        return {"passed": True, "issues": [], "gapStats": []}
    if not protected_dialogue_lines_preserved(source_text, result_text):
        return {
            "passed": False,
            "issues": ["锁定对白的总数、顺序或文字发生变化，无法进行对白夹层顺序审计"],
            "gapStats": [],
        }

    split_result = _result_gaps_for_source_dialogue_groups(source_text, result_text)
    if split_result is None:
        return {
            "passed": False,
            "issues": ["成稿中无法按原稿对白组定位旁白夹层，疑似对白位置错乱"],
            "gapStats": [],
        }
    plan, result_gaps = split_result
    if not plan.groups:
        return {"passed": True, "issues": [], "gapStats": []}

    issues: list[str] = []
    gap_stats: list[dict[str, int | str]] = []
    for index, source_gap in enumerate(plan.gaps):
        result_gap = result_gaps[index] if index < len(result_gaps) else ""
        source_chars = int(source_gap.source_chars)
        result_chars = int(_dialogue_gap_visible_chars(result_gap))
        gap_stats.append(
            {
                "gapId": source_gap.gap_id,
                "sourceChars": source_chars,
                "resultChars": result_chars,
            }
        )
        if source_chars < 24:
            continue
        minimum_result_chars = min(120, max(12, int(round(source_chars * 0.06))))
        if result_chars >= minimum_result_chars:
            continue
        if index == 0:
            label = "首组锁定对白之前"
        elif index == len(plan.gaps) - 1:
            label = "最后一组锁定对白之后"
        else:
            label = f"{source_gap.gap_id} 对白夹层"
        issues.append(
            f"{label}原稿有 {source_chars} 字旁白，成稿只剩 {result_chars} 字，疑似把该位置剧情挪到相邻对白前后"
        )

    source_last_gap_chars = int(plan.gaps[-1].source_chars)
    result_lines = _dialogue_gap_result_lines(result_text)
    if (
        source_last_gap_chars >= 24
        and result_lines
        and parse_protected_dialogue_line(result_lines[-1]) is not None
    ):
        issues.append(
            f"原稿最后一组锁定对白后仍有 {source_last_gap_chars} 字剧情/收束，成稿却以锁定对白结尾，疑似原片揭露顺序被改变"
        )

    return {"passed": not issues, "issues": list(dict.fromkeys(issues)), "gapStats": gap_stats}


def protected_dialogue_gap_alignment_preserved(source_text: str, result_text: str) -> bool:
    return bool(audit_protected_dialogue_gap_alignment(source_text, result_text).get("passed"))


def selected_dialogue_lines_preserved(source_text: str, result_text: str) -> bool:
    return protected_dialogue_lines_preserved(source_text, result_text)


def selected_dialogue_fully_preserved(source_text: str, result_text: str) -> bool:
    return (
        protected_dialogue_lines_preserved(source_text, result_text)
        and selected_dialogue_blocks_preserved(source_text, result_text)
    )


def _find_later_expected_key(expected: list[SelectedDialogueLine], cursor: int, key: str) -> int:
    for index in range(cursor + 1, len(expected)):
        if expected[index].key == key:
            return index
    return -1


def repair_protected_dialogue_lines_locally(source_text: str, result_text: str) -> tuple[str, bool]:
    clean_result = str(result_text or "").strip()
    expected = extract_protected_dialogue_lines(source_text)
    if not clean_result or not expected:
        return clean_result, False

    lines = [line.strip() for line in clean_result.splitlines() if line.strip()]
    repaired_lines: list[str] = []
    cursor = 0
    changed = False

    for line in lines:
        parsed = parse_selected_dialogue_line(line)
        if parsed is None:
            repaired_lines.append(line)
            continue

        if cursor >= len(expected):
            changed = True
            continue

        current = expected[cursor]
        if parsed.key == current.key or parsed.role == current.role:
            repaired_lines.append(current.line)
            changed = changed or line != current.line
            cursor += 1
            continue

        later = _find_later_expected_key(expected, cursor, parsed.key)
        if later >= 0:
            for missing in expected[cursor:later]:
                repaired_lines.append(missing.line)
                changed = True
            repaired_lines.append(expected[later].line)
            changed = changed or line != expected[later].line
            cursor = later + 1
            continue

        changed = True

    if cursor < len(expected):
        repaired_lines.extend(item.line for item in expected[cursor:])
        changed = True

    output = "\n".join(repaired_lines).strip()
    if not selected_dialogue_blocks_preserved(source_text, output):
        output, block_changed = repair_selected_dialogue_blocks_locally(source_text, output)
        changed = changed or block_changed
    return output, changed


def repair_selected_dialogue_blocks_locally(source_text: str, result_text: str) -> tuple[str, bool]:
    clean_result = str(result_text or "").strip()
    blocks = extract_selected_dialogue_blocks(source_text)
    if not clean_result or not blocks:
        return clean_result, False

    lines = [line.strip() for line in clean_result.splitlines() if line.strip()]
    cursor = 0
    repaired = False
    for block in blocks:
        lines, changed, cursor = _repair_one_dialogue_block(lines, block, cursor)
        repaired = repaired or changed

    output = "\n".join(lines).strip()
    return output, repaired

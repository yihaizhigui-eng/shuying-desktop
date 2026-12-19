# -*- coding: utf-8 -*-
"""Shared script length targeting for selected and wash workflows."""

from __future__ import annotations

import math
import re
import tkinter as tk
from dataclasses import dataclass
from tkinter import messagebox

from shuying_app.features.script_workspace.ending_contract import get_ending_contract


AUTONOMOUS_LENGTH_TOLERANCE_CHARS = 300
# 用户输入的是正文施工目标，不是逐字合同。精选、爆款与二合一共享
# 固定约 300 字交付浮动；长度偏差只记录指标，不触发付费压缩或失败交付。
ONE_SHOT_LENGTH_TOLERANCE_CHARS = AUTONOMOUS_LENGTH_TOLERANCE_CHARS
STORY_COVERAGE_MIN_RATIO = 0.55
NARRATION_CHARS_PER_MINUTE = 240

_DIALOGUE_LINE_RE = re.compile(r"^\s*(?:\[[^\]\r\n]{1,24}\]|【[^】\r\n]{1,24}】)\s*\S")


def one_shot_preferred_target(target_chars: int, word_min: int, word_max: int) -> int:
    """Compatibility alias: the user's target is also the only construction target."""

    del word_max
    return max(1, int(target_chars or word_min or 1))


def automatic_script_length_tolerance(target_chars: int) -> int:
    del target_chars
    return AUTONOMOUS_LENGTH_TOLERANCE_CHARS


@dataclass(frozen=True)
class ScriptLengthTarget:
    source_chars: int
    mode: str
    requested_target_chars: int | None
    target_chars: int
    word_min: int
    word_max: int
    story_floor_chars: int
    adjusted_for_story: bool

    def as_context(self) -> dict:
        return {
            "target_length_mode": self.mode,
            "custom_target_chars": self.requested_target_chars if self.mode == "custom" else None,
            "requested_target_chars": self.requested_target_chars,
            "target_chars": self.target_chars,
            "word_min": self.word_min,
            "word_max": self.word_max,
            "story_floor_chars": self.story_floor_chars,
            "target_adjusted_for_story": self.adjusted_for_story,
            "target_capped_for_default": False,
            "length_target_explicit": True,
            "length_target_source": "user_input",
        }


def count_script_chars(text: str) -> int:
    return len(re.sub(r"\s+", "", str(text or "")))


def parse_custom_target(value) -> int | None:
    text = str(value or "").strip().replace(",", "").replace("，", "")
    if not text or not re.fullmatch(r"\d+", text):
        return None
    try:
        parsed = int(text)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def require_custom_target(value) -> int:
    target = parse_custom_target(value)
    if target is None:
        raise ValueError("生成前必须输入有效的目标字数。")
    return target


def estimate_story_floor(source_text: str, source_chars: int | None = None) -> int:
    source_chars = int(source_chars or count_script_chars(source_text) or 0)
    if source_chars <= 0:
        return 0

    lines = [line.strip() for line in str(source_text or "").splitlines() if line.strip()]
    line_count = len(lines)
    dialogue_lines = [line for line in lines if _DIALOGUE_LINE_RE.match(line)]
    dialogue_chars = sum(count_script_chars(line) for line in dialogue_lines)
    narration_lines = line_count - len(dialogue_lines)
    avg_line_chars = source_chars / max(line_count, 1)
    narration_line_floor = 10
    if line_count >= 80 and avg_line_chars < 14:
        narration_line_floor = 14
    elif line_count >= 50 and avg_line_chars < 18:
        narration_line_floor = 12
    event_floor = dialogue_chars + narration_lines * narration_line_floor
    ratio_floor = math.ceil(source_chars * STORY_COVERAGE_MIN_RATIO)
    absolute_floor = 160 if source_chars >= 160 else source_chars
    dense_line_floor = 0
    if line_count >= 30:
        if avg_line_chars < 12:
            preserved_lines = math.ceil(line_count * 0.80)
        elif avg_line_chars < 20:
            preserved_lines = math.ceil(line_count * 0.86)
        else:
            preserved_lines = math.ceil(line_count * 0.90)
        dense_line_floor = preserved_lines * max(narration_line_floor, 12)
    return max(absolute_floor, ratio_floor, event_floor, dense_line_floor)


def resolve_script_length_target(
    source_text: str,
    mode: str = "custom",
    custom_target_chars: int | None = None,
    *,
    component: str = "wash",
    source_chars: int | None = None,
    minimum_output_chars: int | None = None,
) -> ScriptLengthTarget:
    source_chars = int(source_chars or count_script_chars(source_text) or 0)
    story_floor = max(estimate_story_floor(source_text, source_chars), int(minimum_output_chars or 0))
    target_chars = require_custom_target(custom_target_chars)
    tolerance = automatic_script_length_tolerance(target_chars)
    word_min = max(1, target_chars - tolerance)
    word_max = target_chars + tolerance

    return ScriptLengthTarget(
        source_chars,
        "custom",
        target_chars,
        target_chars,
        word_min,
        word_max,
        story_floor,
        False,
    )


def _component_minimum_output_chars(host, component: str, source_text: str, source_chars: int) -> int:
    story_floor = estimate_story_floor(source_text, source_chars)
    prefix = "selected" if component == "selected" else "wash"
    supplement_var = getattr(host, f"{prefix}_supplement_ending_var", None)
    try:
        supplement_ending = bool(supplement_var.get()) if supplement_var is not None else False
    except Exception:
        supplement_ending = False
    if not supplement_ending:
        return story_floor
    ending_contract = get_ending_contract(prefix, "movie")
    return story_floor + int(ending_contract.min_chars)


def resolve_length_target_context(
    component: str,
    source_text: str,
    *,
    mode: str = "custom",
    custom_target_chars: int | None = None,
    supplement_ending: bool = False,
    source_chars: int | None = None,
) -> dict:
    prefix = "selected" if component == "selected" else "wash"
    source_chars = int(source_chars or count_script_chars(source_text) or 0)
    minimum_output_chars = estimate_story_floor(source_text, source_chars)
    if supplement_ending:
        minimum_output_chars += int(get_ending_contract(prefix, "movie").min_chars)
    result = resolve_script_length_target(
        source_text,
        mode,
        custom_target_chars,
        component=prefix,
        source_chars=source_chars,
        minimum_output_chars=minimum_output_chars,
    ).as_context()
    result["target_component"] = prefix
    result["one_shot_preferred_chars"] = one_shot_preferred_target(
        result["target_chars"],
        result["word_min"],
        result["word_max"],
    )
    return result


def build_length_target_context(host, component: str, source_text: str) -> dict:
    prefix = "selected" if component == "selected" else "wash"
    custom_target = getattr(host, f"{prefix}_custom_target_chars", None)
    counter = getattr(host, "count_wash_text_chars", None)
    source_chars = counter(source_text) if callable(counter) else count_script_chars(source_text)
    supplement_var = getattr(host, f"{prefix}_supplement_ending_var", None)
    try:
        supplement_ending = bool(supplement_var.get()) if supplement_var is not None else False
    except Exception:
        supplement_ending = False
    return resolve_length_target_context(
        prefix,
        source_text,
        mode="custom",
        custom_target_chars=custom_target,
        supplement_ending=supplement_ending,
        source_chars=source_chars,
    )


def get_context_length_range(source_chars: int, context: dict | None = None) -> tuple[int, int]:
    context = context or {}
    try:
        word_min = int(context.get("word_min") or 0)
    except (TypeError, ValueError):
        word_min = 0
    try:
        word_max = int(context.get("word_max") or 0)
    except (TypeError, ValueError):
        word_max = 0
    if word_min > 0 or word_max > 0:
        word_min = word_min or word_max
        word_max = max(word_max or word_min, word_min)
        return word_min, word_max
    return 0, 0


def build_length_strategy_contract(context: dict | None, source_chars: int) -> str:
    context = context or {}
    selected_mode = str(context.get("target_component") or "").strip().lower() == "selected"
    word_min, word_max = get_context_length_range(source_chars, context)
    target_chars = int(context.get("target_chars") or word_min or 0)
    requested = parse_custom_target(context.get("requested_target_chars"))
    if target_chars <= 0 or word_min <= 0 or word_max <= 0:
        raise ValueError("生成前必须输入有效的目标字数。")
    target_line = (
        f"用户本次输入的 {requested or target_chars} 字是唯一施工目标，必须围绕这个数字组织正文；"
        f"{word_min}-{word_max} 字只供软件在正文完成后做固定浮动记录，不是第二施工目标，"
        "不得瞄准区间中点、上限、补偿值或任何内部预留值。"
    )

    if target_chars > source_chars:
        direction = (
            "新增字数必须按这个顺序使用：先补原稿遗漏的剧情事实和必要因果桥，再补锚定具体场景的硬深度，最后才做口语节奏润色。"
            "禁止用重复复述、万能影评、情绪套话或同义句拉长。"
        )
    elif target_chars < source_chars:
        direction = (
            "这是全片分散精简任务，不是删剧情任务。只简化低价值动作细节、环境铺陈、重复情绪、重复转场和不影响因果的支线表达；"
            "主线事件、人物关系变化、关键决定、前因后果、反转、对白证据和结局必须完整保留，结尾不能被集中压缩。"
        )
    else:
        direction = "保持剧情颗粒度，只重组表达和提升硬深度，不靠删事件或加空话调整字数。"

    dialogue_rule = (
        "精选原稿中明确写成 [角色名] 或 【角色名】 的锁定对白属于受保护证据，"
        "必须逐条、逐字、逐序原样保留；不能为了字数改写、删减、重复、合并或调序，也不能新增无可靠来源的对白。"
        if selected_mode
        else "爆款中明确写成 [角色名] 或 【角色名】 的原片对白属于受保护证据，不能为了字数改字、删减、重复、合并或调序。"
    )

    return f"""【字数与剧情完整性参考】
- {target_line}
- 禁止根据原稿字数、增量占比或作品类型自动增加、减少或猜测目标字数。
- {direction}
    - {dialogue_rule}
    - 字数只是容量参考，不是删除剧情的命令；剧情完整度永远高于贴数字。
- “硬深度”只能写当前场景可验证的原因、代价、潜台词或关系变化，每条必须能指回具体动作、物件、表情、台词或局势；任何能套到别的电影上的空泛判断都删掉。
- 调整长度必须分散到全片，不能在开头一次加完或减完，也不能牺牲最后的结局交代。
    - 首稿输出前可围绕用户的目标 {requested or target_chars} 字组织篇幅并自然收口。软件完成后只记录实际字数和 {word_min}-{word_max} 字参考范围；若首稿有偏差，偏差只作为提醒记录，不触发补写、压缩、重试、第二次正文请求或失败交付。"""


def build_originality_reconstruction_contract() -> str:
    return """【原创重构硬合同】
- 不按原稿逐行、逐句、一一对应改写，也不做同义词替换。先在内部提取事实层：场景、人物、动作、结果、关系变化、因果、对白证据和未交代的衔接。
- 再按连续事件簇重新组织讲述：可以合并同一动作链，也可以拆开关键冲突，但必须保持时间顺序和事实完整。
- 重新决定每段从谁的处境切入、先讲原因还是结果、在哪里停顿、哪里插入判断；不能沿用原稿连续多句的主谓宾顺序、转场位置和情绪落点。
- 相似度只用于成稿后的重复风险检查，不是写作目标。禁止为了追低相似度扩写无关内容、绕写事实或制造新剧情。
- 深度必须“长在戏上”：只写这个场景独有的原因、代价、潜台词或关系变化；删掉“人性复杂、命运弄人、事情没那么简单”这类换片也成立的软分析。"""


def format_estimated_duration(chars: int) -> str:
    seconds = max(0, round(int(chars or 0) * 60 / NARRATION_CHARS_PER_MINUTE))
    minutes, seconds = divmod(seconds, 60)
    if minutes >= 60:
        hours, minutes = divmod(minutes, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


def _center_dialog(host, dialog, width: int, height: int) -> None:
    if hasattr(host, "center_dialog"):
        host.center_dialog(dialog, width, height)
        return
    dialog.update_idletasks()
    x = max(0, (dialog.winfo_screenwidth() - width) // 2)
    y = max(0, (dialog.winfo_screenheight() - height) // 2)
    dialog.geometry(f"{width}x{height}+{x}+{y}")


def open_script_length_target_dialog(host, component: str) -> None:
    from shuying_app.ui.components.widgets import RoundedTextButton

    prefix = "selected" if component == "selected" else "wash"
    if bool(getattr(host, "selected_running" if prefix == "selected" else "wash_running", False)):
        return
    source_text = str(host.get_script() if hasattr(host, "get_script") else "").strip()
    if not source_text:
        messagebox.showinfo("提示", "请先导入或粘贴文案，再设置目标字数。")
        return

    dialog_attr = f"{prefix}_length_target_dialog"
    existing = getattr(host, dialog_attr, None)
    if existing is not None and existing.winfo_exists():
        existing.lift()
        existing.focus_force()
        return

    counter = getattr(host, "count_wash_text_chars", None)
    source_chars = counter(source_text) if callable(counter) else count_script_chars(source_text)
    current_custom = getattr(host, f"{prefix}_custom_target_chars", None)
    minimum_output_chars = _component_minimum_output_chars(host, prefix, source_text, source_chars)

    dialog = tk.Toplevel(host)
    setattr(host, dialog_attr, dialog)
    dialog.title("设置字数")
    dialog.configure(bg="#08101d")
    dialog.transient(host)
    dialog.grab_set()
    dialog.resizable(False, False)
    _center_dialog(host, dialog, 500, 330)
    if hasattr(host, "install_window_manager_app_close"):
        host.install_window_manager_app_close(dialog, dialog.destroy)
    else:
        dialog.protocol("WM_DELETE_WINDOW", dialog.destroy)
    dialog.bind("<Escape>", lambda _event: dialog.destroy())

    colors = getattr(host, "colors", {})
    text_color = colors.get("text", "#f4f7fb")
    muted = colors.get("muted", "#8391a6")
    cyan = colors.get("cyan", "#21d7f3")
    green = colors.get("green", "#17b86a")
    red = colors.get("red", "#f05270")

    shell = tk.Frame(dialog, bg="#08101d", highlightthickness=1, highlightbackground="#22304a")
    shell.pack(fill=tk.BOTH, expand=True, padx=14, pady=14)
    shell.columnconfigure(1, weight=1)

    tk.Label(
        shell,
        text="目标字数",
        bg="#08101d",
        fg=text_color,
        font=("Microsoft YaHei UI", 14, "bold"),
        anchor="w",
    ).grid(row=0, column=0, columnspan=3, sticky="ew", padx=20, pady=(18, 4))
    tk.Label(
        shell,
        text="生成前必须输入字数；系统不会按原稿长度或增量占比自动推算。",
        bg="#08101d",
        fg=muted,
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).grid(row=1, column=0, columnspan=3, sticky="ew", padx=20, pady=(0, 16))

    custom_var = tk.StringVar(value=str(current_custom or ""))
    tk.Label(
        shell,
        text=f"当前原稿约 {source_chars} 字",
        bg="#08101d",
        fg="#a9b8cc",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    ).grid(row=2, column=0, columnspan=3, sticky="ew", padx=20)

    tk.Label(
        shell,
        text="目标字数",
        bg="#08101d",
        fg=text_color,
        font=("Microsoft YaHei UI", 10, "bold"),
    ).grid(row=3, column=0, sticky="w", padx=(20, 10), pady=(14, 0))
    entry = tk.Entry(
        shell,
        textvariable=custom_var,
        bg="#0d1728",
        fg=text_color,
        insertbackground=cyan,
        relief=tk.FLAT,
        justify=tk.RIGHT,
        font=("Microsoft YaHei UI", 12, "bold"),
        width=12,
    )
    entry.grid(row=3, column=1, sticky="w", ipady=7, pady=(14, 0))
    tk.Label(
        shell,
        text="字",
        bg="#08101d",
        fg=muted,
        font=("Microsoft YaHei UI", 10, "bold"),
    ).grid(row=3, column=2, sticky="w", padx=(8, 20), pady=(14, 0))

    preview = tk.Label(
        shell,
        text="",
        bg="#08101d",
        fg="#ffd863",
        font=("Microsoft YaHei UI", 9),
        anchor="w",
        justify=tk.LEFT,
        wraplength=430,
    )
    preview.grid(row=4, column=0, columnspan=3, sticky="ew", padx=20, pady=(16, 0))
    error_label = tk.Label(
        shell,
        text="",
        bg="#08101d",
        fg=red,
        font=("Microsoft YaHei UI", 9),
        anchor="w",
    )
    error_label.grid(row=5, column=0, columnspan=3, sticky="ew", padx=20, pady=(8, 0))

    def refresh_preview(*_args):
        requested = parse_custom_target(custom_var.get())
        if requested is None:
            error_label.configure(text="目标字数为必填项，请输入大于零的整数。")
            preview.configure(text="请输入希望生成的目标字数。", fg="#9fb2c9")
            return
        error_label.configure(text="")
        spec = resolve_script_length_target(
            source_text,
            "custom",
            requested,
            source_chars=source_chars,
            minimum_output_chars=minimum_output_chars,
        )
        if requested < source_chars:
            preview.configure(
                text=(
                    f"本次以 {spec.word_min}-{spec.word_max} 字作篇幅提示，全片均匀精简低价值细节，"
                    f"主线、转折和结局保持完整；预计配音时长约 {format_estimated_duration(spec.target_chars)}。"
                ),
                fg="#ffd863",
            )
        else:
            preview.configure(
                text=(
                    f"本次以 {spec.word_min}-{spec.word_max} 字作篇幅提示，先补剧情缺口，再补场景硬深度；"
                    f"预计配音时长约 {format_estimated_duration(spec.target_chars)}。"
                ),
                fg="#9fd9bc",
            )

    custom_var.trace_add("write", refresh_preview)
    refresh_preview()

    def confirm():
        custom_target = parse_custom_target(custom_var.get())
        if custom_target is None:
            error_label.configure(text="目标字数为必填项，请输入大于零的整数。")
            entry.focus_set()
            return
        setattr(host, f"{prefix}_length_target_mode", "custom")
        setattr(host, f"{prefix}_custom_target_chars", custom_target)
        dialog.destroy()

    actions = tk.Frame(shell, bg="#08101d")
    actions.grid(row=6, column=0, columnspan=3, sticky="e", padx=20, pady=(22, 18))
    RoundedTextButton(actions, "取消", dialog.destroy, "#273149", width=78, height=34).pack(side=tk.LEFT, padx=(0, 10))
    RoundedTextButton(actions, "确定", confirm, green, width=86, height=34).pack(side=tk.LEFT)
    dialog.bind("<Return>", lambda _event: confirm())
    entry.focus_set()
    entry.select_range(0, tk.END)

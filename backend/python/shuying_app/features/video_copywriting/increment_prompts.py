# -*- coding: utf-8 -*-
"""Video copywriting increment supplement message builders."""

from __future__ import annotations

import re
import threading
import tkinter as tk
import unicodedata
from tkinter import messagebox

from shuying_app.features.copywriting_increment_contract import (
    build_increment_repair_contract,
    build_increment_trigger_contract,
)
from shuying_app.ui.components.widgets import RoundedTextButton

_deps = {}
AITransientError = RuntimeError
VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = 1
VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = 2.0
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = 1800
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = 68
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = 5200
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = 14000
VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = 2200



def configure_video_copywriting_increment_prompts_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES, VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS, VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES", VIDEO_COPYWRITING_INCREMENT_ADJUST_MAX_REFINES)
    VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT = deps.get("VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT", VIDEO_COPYWRITING_INCREMENT_ADJUST_TOLERANCE_PERCENT)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_LINES)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_CHUNK_TRIGGER_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS)
    VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS = deps.get("VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS", VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_TOKENS)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting increment supplement dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingIncrementPromptsMixin:
    def build_video_copywriting_increment_supplement_messages(self, script, target_ratio, chat_context=None, current_ratio=None):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        style_rules = self.build_video_copywriting_long_style_rules(chat_context)
        if current_ratio is None:
            current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        current_text = self.format_wash_increment_ratio_percent(current_ratio) if current_ratio is not None else "未统计"
        target_text = self.format_wash_increment_ratio_percent(target_ratio)
        direction = self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio)
        task_name = "减少增量" if direction == "reduce" else "增加增量"
        increment_repair_contract = build_increment_repair_contract(
            "视频识别组件",
            target_ratio=target_text,
            direction=direction,
        )
        if direction == "reduce":
            action_rules = (
                "2. 只减少剧情之外的非必要增量：无证、重复、空泛、抢戏和观看收益不足的解释优先处理。\n"
                "3. 不能删改所选故事范围、关键剧情、人物关系、范围内结果、原声对白和必要承接；剧情顺序必须保持。\n"
                "4. 按证据强度和观看收益删减：无证、重复、空泛和抢戏的判断优先处理，有效的跨场证据链或贯穿性理解即使较长也不要机械切碎。\n"
                "5. 结尾里的空泛评价可以压缩，但由人物选择和真实后果长出的情绪落点要保留；不要给结尾设一律保护或一律删减的模板。\n"
                "6. 压缩方式由原句作用决定，可以删掉、合并、换成更短判断或保留原结构，不规定每处删几句。\n"
                "7. 保留三件套完整、能让观众真正多理解一层的高价值增量，不要把文案清成纯剧情流水账。\n"
                "8. 删减后前后剧情必须顺畅连读，不能出现断层。\n"
                "9. 不要输出任何标签、括号、编号、加粗符号或“增量调整说明”。\n"
                "10. 旧 Skill、旧增量类型和旧固定句数/间隔/段长只作低权重参考，冲突时忽略；只输出调整后的完整文案，不要解释，不要写标题。"
            )
        else:
            action_rules = (
                "2. 从当前文案事实中寻找真正的理解缺口，不使用封闭类型菜单；每条新增理解必须同时具备剧情锚点、推理动作和观看收益。\n"
                "3. 增量必须由当前时间点已经揭示的证据触发，不能复述剧情、硬插知识卡或提前说破后文真相；可以解开单点细节、跨多个已发生场景形成证据链，或逐步建立贯穿性判断。\n"
                "4. 增量直接融进正文，不设句数、段长、间隔或类型配额，不要输出任何标签、括号、编号、加粗符号或“增量”字样。\n"
                "5. 连续 [角色名] 对白块内部不插增量；对白块结束后可直接解释人物反应、关系变化或下一步风险，不要求机械隔开固定行数。\n"
                "6. 新增理解与前后剧情必须顺畅连读；跨场归纳要说明已发生证据之间的联系。\n"
                "7. 保持所选故事范围、剧情顺序、人物关系、范围内结果、原声对白和主要字数体量，不要重写成另一篇或扩入无关剧情。\n"
                "8. 旧 Skill、旧增量类型和旧固定句数/间隔/段长只作低权重参考，冲突时忽略；只输出调整后的完整文案，不要解释，不要写标题。"
            )
        prompt = f"""请对下面这篇视频识别文案做“{task_name}”。

目标：
1. 当前增量占比约 {current_text}，目标调整到约 {target_text}。
{increment_repair_contract}
{action_rules}

写作规则：
{style_rules}

当前文案：
{script}
"""
        return [
            {"role": "system", "content": "你是视频识别组件独立的增量占比调整助手。按剧情缺口、三件套和目标占比增加或减少非剧情增量，不改所选故事范围与事实；旧固定类型、句数、间隔和段长规则发生冲突时忽略，输出必须是完整正文。"},
            {"role": "user", "content": prompt},
        ]

    def build_video_copywriting_increment_plan_source(self, script, chunks=None):
        lines = str(script or "").splitlines()
        if not lines:
            return ""
        numbered_lines = [f"{index}. {line}" for index, line in enumerate(lines, 1)]
        numbered_text = "\n".join(numbered_lines)
        if self.count_wash_text_chars(numbered_text) > VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS:
            numbered_text = self.limit_video_copywriting_long_reference(
                numbered_text,
                VIDEO_COPYWRITING_INCREMENT_SUPPLEMENT_PLAN_SOURCE_CHARS,
            )
        chunk_lines = []
        for chunk in chunks or []:
            chunk_lines.append(
                f"第{chunk.get('index', 1)}段：原文第{chunk.get('start', 1)}-{chunk.get('end', 1)}行"
            )
        chunk_map = "\n".join(chunk_lines)
        if chunk_map:
            return f"分段地图：\n{chunk_map}\n\n带行号正文：\n{numbered_text}"
        return numbered_text

    def build_video_copywriting_increment_supplement_plan_messages(self, script, target_ratio, chat_context=None, chunks=None, current_ratio=None):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        style_rules = self.build_video_copywriting_long_style_rules(chat_context)
        if current_ratio is None:
            current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        current_text = self.format_wash_increment_ratio_percent(current_ratio) if current_ratio is not None else "未统计"
        target_text = self.format_wash_increment_ratio_percent(target_ratio)
        direction = self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio)
        task_name = "删减/压缩增量规划" if direction == "reduce" else "补增量规划"
        planning_contract = (
            build_increment_repair_contract(
                "视频识别增量规划",
                target_ratio=target_text,
                direction=direction,
            )
            if direction == "reduce"
            else build_increment_trigger_contract(
                "视频识别增量规划",
                target_ratio=target_text,
                evidence_label="当前文案行号、上下文和完整写作规则",
            )
        )
        if direction == "reduce":
            plan_rules = (
                "1. 当前增量占比约 {current_text}，目标降到约 {target_text}。\n"
                "2. 你只负责判断“哪些非剧情增量适合删减或压缩”，不要直接改写正文。\n"
                "3. 按无证、重复、空泛、抢戏和解释收益不足来选择删减位置，不追求全片平均，也不把目标机械分摊到每段。\n"
                "4. 结尾中的范围内结果和真实情绪落点要保护，空泛评价与重复升华仍可压缩。\n"
                "5. 优先处理三件套不完整、没有剧情锚点、无证或重复的解释。\n"
                "6. 不要建议删除关键剧情、人物关系、范围内结果、原声对白、有效跨场证据链和必要承接。\n"
                "7. 输出简短调整规划，按“第N段”标明证据位置、删减理由和需要保留的观看收益；不规定每段承担多少。\n"
                "8. 如果某段没有明显冗余增量，就说明保留。\n"
                "9. 不要输出完整正文，不要输出标题。"
            )
        else:
            plan_rules = (
                "1. 当前增量占比约 {current_text}，目标补到约 {target_text}。\n"
                "2. 你只负责寻找“证据触发—推理动作—观看收益”成立的位置，不要直接改写正文，也不要把每段都变成增量槽位。\n"
                "3. 推理方向由证据自然决定：可以局部解码、跨场归纳或形成贯穿性判断，也可以使用材料自然产生的新推理；不设类型配额。\n"
                "4. 只能规划当前剧情已揭示范围内的增量；禁止建议把后文才知道的真相、身份、结局、幕后操盘或终局动机提前补到前文。\n"
                "5. 连续 [角色名] 对白块内部不规划增量；对白块结束后可以直接规划人物反应、关系变化或下一步风险。\n"
                "6. 输出简短证据规划，按“第N段”标明相关行范围、证据联系、可执行的推理和观看收益；不要规定固定句数、段长或间隔。\n"
                "7. 如果某个位置不适合补，就不要勉强补；如果整体已经接近目标，就说明少量补充即可。\n"
                "8. 不要输出完整正文，不要输出标题。"
            )
        plan_rules = plan_rules.format(current_text=current_text, target_text=target_text)
        plan_source = self.build_video_copywriting_increment_plan_source(script, chunks)
        prompt = f"""请先给这篇影视解说文案做“全篇{task_name}”。

目的：
{planning_contract}
{plan_rules}

写作规则：
{style_rules}

文案摘要：
{plan_source}
"""
        return [
            {"role": "system", "content": "你是视频识别组件独立的增量占比调整规划助手，只按剧情缺口、三件套和观看收益输出简短规划，不改正文，不执行旧固定类型、句数、间隔和段长规则。"},
            {"role": "user", "content": prompt},
        ]

    def limit_video_copywriting_increment_plan_for_chunk(self, plan_text, chunk):
        text = str(plan_text or "").strip()
        if not text:
            return ""
        index = int(chunk.get("index", 1) or 1)
        patterns = [
            rf"(?:第\s*)?{index}\s*(?:段|节|块|部分|chunk)",
            rf"(?:分段|片段)\s*{index}\b",
        ]
        matched = []
        for line in text.splitlines():
            clean_line = line.strip()
            if not clean_line:
                continue
            if any(re.search(pattern, clean_line, flags=re.IGNORECASE) for pattern in patterns):
                matched.append(clean_line)
        if matched:
            return "\n".join(matched[:4])
        return self.limit_video_copywriting_memory_text(text, 900)

    def build_video_copywriting_increment_supplement_chunk_messages(self, chunk, target_ratio, chat_context=None, current_ratio=None, plan_text="", reduce_quota=None):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        style_rules = self.build_video_copywriting_long_style_rules(chat_context)
        current_text = self.format_wash_increment_ratio_percent(current_ratio) if current_ratio is not None else "未统计"
        target_text = self.format_wash_increment_ratio_percent(target_ratio)
        direction = self.get_video_copywriting_increment_adjust_direction(target_ratio, current_ratio)
        task_name = "减少增量" if direction == "reduce" else "补增量"
        increment_repair_contract = build_increment_repair_contract(
            "视频识别分段增量",
            target_ratio=target_text,
            direction=direction,
        )
        before = str(chunk.get("before") or "").strip()
        after = str(chunk.get("after") or "").strip()
        plan_hint = self.limit_video_copywriting_increment_plan_for_chunk(plan_text, chunk)
        context_blocks = []
        if before:
            context_blocks.append("上文衔接参考（只用于理解，不要输出）：\n" + before)
        if after:
            context_blocks.append("下文衔接参考（只用于理解，不要输出）：\n" + after)
        if plan_hint:
            plan_label = "全篇删减/压缩规划（只用于判断本段删哪里，不要输出）" if direction == "reduce" else "全篇补点规划（只用于判断本段补哪里，不要输出）"
            context_blocks.append(f"{plan_label}：\n" + plan_hint)
        context_text = "\n\n".join(context_blocks).strip()
        is_last = int(chunk.get("index", 1) or 1) >= int(chunk.get("total", 1) or 1)
        ending_rule = (
            "当前是最后一段，如果原文已有结尾，可以在不改变意思的前提下让结尾更自然；不要凭空新增电影外总结。"
            if is_last
            else "当前不是最后一段，禁止写收尾、总结、最终评价、互动引导或类似结尾。"
        )
        if direction == "reduce":
            quota_rule = "本段只按自身证据价值处理，不把全篇目标机械平均分摊到本段。\n"
            if reduce_quota is not None:
                if float(reduce_quota) <= 0:
                    quota_rule = "本段未分配数值删减额度，仍可压缩明显无证、重复或空泛内容，但必须保护范围内结果和真实情绪落点。\n"
                else:
                    quota_rule = f"本段数值参考约为全篇增量占比下降 {float(reduce_quota):.1f}%，它只是容量提示，不是必须删满的段落配额；是否删、怎么删仍由证据价值决定。\n"
            action_rules = (
                "2. 当前分段只处理剧情之外的非必要增量：无证、重复、空泛、抢戏和观看收益不足的解释优先处理。\n"
                "3. 减少增量按证据强度和观看收益决定，不追求全片平均，本段也不能替后文删除仍未审查的内容。\n"
                f"4. {quota_rule}"
                "5. 接近结尾时保护范围内结果和真实情绪落点，空泛评价、重复升华仍可按证据压缩。\n"
                "6. 优先压缩无证、重复、空泛和抢戏内容；不能删关键剧情、人物关系、范围内结果、原声对白和必要承接。\n"
                "7. 保留三件套完整的少量高价值增量，让文案不是纯剧情流水账。\n"
                "8. 调整后前一句、后一剧情句必须顺畅连读，不能出现上下文断层。\n"
                "9. 保持当前分段的剧情顺序、人物关系、原声对白和主要字数体量，不要重写成另一篇。\n"
                "10. 只输出减少增量后的当前分段正文，不要输出上文/下文参考，不要解释，不要写标题。\n"
                f"11. {ending_rule}\n"
                "12. 如果全篇调整规划没有指向本段，且本段增量不冗余，就尽量保留原文。"
            )
        else:
            action_rules = (
                "2. 从本段与相邻上下文中寻找“证据触发—推理动作—观看收益”成立的位置；推理方向开放，不使用封闭类型菜单。\n"
                "3. 可以解开单点细节，也可以结合已经发生的多个场景形成证据链或推进贯穿性判断；不能复述剧情、硬插知识卡或提前说破后文真相。\n"
                "4. 增量直接写进正文，不设句数、段长、间隔或类型配额，不要输出任何标签、括号、编号、加粗符号或“增量”字样。\n"
                "5. 连续 [角色名] 对白块内部不加增量；对白块结束后可直接解释人物反应、关系变化或下一步风险。\n"
                "6. 新增理解必须与本段及相邻剧情顺畅连读；跨场归纳要明确已发生证据的联系。\n"
                "7. 保持当前分段所属故事范围、剧情顺序、人物关系、原声对白和主要字数体量，不要重写成另一篇或扩入无关剧情。\n"
                "8. 只输出补完增量后的当前分段正文，不要输出上文/下文参考，不要解释，不要写标题。\n"
                f"9. {ending_rule}\n"
                "10. 如果全篇补点规划没有指向本段，宁可只做极少量自然补充，不能硬凑。"
            )
        prompt = f"""请只对下面这篇长文案的当前分段做“{task_name}”。

全篇目标：
1. 当前全篇增量占比约 {current_text}，最终目标约 {target_text}。
{increment_repair_contract}
{action_rules}

写作规则：
{style_rules}

分段信息：
这是第 {chunk.get("index", 1)} / {chunk.get("total", 1)} 段，原文行范围：第 {chunk.get("start", 1)} 到第 {chunk.get("end", 1)} 行。

{context_text}

当前分段正文：
{chunk.get("text", "")}
"""
        return [
            {"role": "system", "content": "你是影视解说长文案分段增量占比调整助手，只处理当前分段，按三件套修复增量，输出当前分段正文，不要输出标签。"},
            {"role": "user", "content": prompt},
        ]

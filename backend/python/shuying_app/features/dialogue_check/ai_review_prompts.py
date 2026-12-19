# -*- coding: utf-8 -*-
"""Dialogue check AI prompt builders."""

from __future__ import annotations

import concurrent.futures
import difflib
import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

_deps = {}
AI_SETTINGS_PATH = Path("ai_settings.json")


def configure_dialogue_ai_review_prompts_dependencies(**deps):
    global AI_SETTINGS_PATH
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check AI review dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


class DialogueCheckAIReviewPromptsMixin:
    def build_dialogue_chunk_prompt(self, video_path, txt_path, ocr_info, pair, audio_info):
        asr_repair_text = (pair.get("audio_repair") or {}).get("text") or "本段未发现独立 ASR 补漏候选。"
        asr_repair_total = int((pair.get("audio_repair") or {}).get("total_candidates") or 0)
        return f"""请核对当前字幕分段，并输出当前分段修正后的 TXT。

这是长字幕任务的第 {pair['index']} / {pair['total']} 段。所有分段都会被软件依次处理并合并，所以你只需要认真处理当前分段，不要输出未提供的其他段落。

处理目标：
1. 综合“画面 OCR 字幕”“音频 ASR 转写”和“用户 TXT 字幕”三方证据，校正用户 TXT 字幕里的明显错别字、漏字、多字、顺序错误和严重断句问题。
2. 不改故事内容，不额外发挥剧情，不把普通解说改成另一种文案。
3. 原声对白片段必须在行首标记为：[角色名或明确身份]后直接接对白内容。主角、反复出现的重要角色必须写电影里的人物名字。
4. 不重要且无法确认姓名的临时角色，可以用 [男人]、[女人]、[男子]、[女子]、[老人]、[小孩]、[警察] 这类明确身份；物体或设备发声可以用 [广播]、[电视]、[手机]、[音乐盒]。
5. 禁止输出 [未知角色]、[不明角色]、[配角1]、[男主]、[女主]、[路人] 这类占位或模糊称呼，也不要临时编造名字。
6. 方括号里面只能写电影人物真实名字、明确身份或具体发声物体名，不要写“台词”或“对白”两个字；正确示例：[阿蓝]你怎么来了、[军官]快走、[收音机]紧急通知；错误示例：[阿蓝 台词]你怎么来了、[配角1]快走、[未知角色]你是谁。
7. 只有电影人物原声对白或明确物体发声需要加标记；普通旁白、解说、转场描述不要加。
8. 最终修正版以“用户导入 TXT 字幕”为底稿；画面 OCR 更适合判断屏幕字幕，音频 ASR 更适合纠正 OCR 误识别。两者冲突时，结合上下文判断，不要盲信任一来源。
9. 音频 ASR 能听到相近文字，只能证明音轨附近有这句话，不能单独证明它是电影人物原声对白；旁白/解说音轨同样会被 ASR 识别出来。
10. 如果句子是剧情概括、解说口吻或转场说明，例如“自从知道……后”“后来……”“没想到……”“原来……”“为了……”“此时……”，即使 ASR 中出现相近文字，也不要加角色标记。
11. 如果 TXT 原本把解说句误标成 [角色名]，请去掉该标记，保留原文字；只有确认是电影角色直接说出口的对白，才保留或补充 [角色名]。
12. 音频、OCR、TXT 三方冲突时，优先保证不误标：无法确认角色或无法确认是原声对白时，保持未标记，不要猜。
13. 禁止仅凭上下文或剧情常识改动语义核心词：人名、角色名、数字、时间、亲属关系、身份称谓、人称代词、性别称谓都必须保留用户 TXT 原文。
14. 特别禁止互改“儿子/女儿”“他/她”“哥哥/姐姐/弟弟/妹妹”“爸爸/妈妈”等词；这类词只有用户 TXT 本身写错且视频 OCR/音频 ASR 都明确支持时才可修改，否则必须保留原文。
15. 下方“ASR 补漏候选”是程序检测到的：音频 ASR 中出现、但当前 OCR/TXT 没有稳定命中的句子。若它和当前上下文顺序吻合，并且不是口播解说/环境噪声/重复幻听，请把它新增到本段修正版中；不要因为用户 TXT 原本缺失就丢掉。
16. 新增补漏行时保持自然顺序，尽量放在相邻 OCR/TXT 句子之间；无法确认位置时放在本段最接近语义的位置。

输出要求：
只输出当前分段修正后的 TXT，放在代码块里，不要输出解释。本段允许因为 ASR 补漏候选而比用户 TXT 多出少量行。

文件信息：
原视频：{Path(video_path).name}
TXT：{Path(txt_path).name}
OCR 统计：{ocr_info}
音频 ASR 状态：{audio_info}
ASR 补漏候选总数：{asr_repair_total}

当前分段范围：
视频 OCR 行：{pair['video']['start']}-{pair['video']['end']}
TXT 行：{pair['txt']['start']}-{pair['txt']['end']}
音频 ASR 行：{pair['audio']['start']}-{pair['audio']['end']}

原视频 OCR 字幕当前分段：
{pair['video']['text']}

音频 ASR 转写当前分段：
{pair['audio']['text'] or "未启用或未识别到音频转写。"}

ASR 补漏候选：
{asr_repair_text}

用户导入 TXT 字幕当前分段：
{pair['txt']['text']}
"""

    def build_dialogue_check_prompt(self, video_path, txt_path, video_text, txt_text, ocr_info):
        diff_summary = self.build_dialogue_diff_summary(video_text, txt_text)
        return f"""请核对“原视频 OCR 字幕”和“用户导入 TXT 字幕”是否一致，并输出修正后的完整 TXT。

处理目标：
1. 根据原视频 OCR 字幕校正用户 TXT 字幕里的明显错别字、漏字、多字、顺序错误和严重断句问题。
2. 不改故事内容，不额外发挥剧情，不把普通解说改成另一种文案。
3. 原声对白片段必须在行首标记为：[角色名或明确身份]后直接接对白内容。主角、反复出现的重要角色必须写电影里的人物名字。
4. 不重要且无法确认姓名的临时角色，可以用 [男人]、[女人]、[男子]、[女子]、[老人]、[小孩]、[警察] 这类明确身份；物体或设备发声可以用 [广播]、[电视]、[手机]、[音乐盒]。
5. 禁止输出 [未知角色]、[不明角色]、[配角1]、[男主]、[女主]、[路人] 这类占位或模糊称呼，也不要临时编造名字。
6. 方括号里面只能写电影人物真实名字、明确身份或具体发声物体名，不要写“台词”或“对白”两个字；正确示例：[阿蓝]你怎么来了、[军官]快走、[收音机]紧急通知；错误示例：[阿蓝 台词]你怎么来了、[配角1]快走、[未知角色]你是谁。
7. 只有电影人物原声对白或明确物体发声需要加标记；普通旁白、解说、转场描述不要加。
8. 如果用户 TXT 原本已经有 [某某]台词 或 [某某 台词] 旧标记，请改成 [某某]后直接接对白内容；如果括号里是未知/配角编号/路人这类占位，请去掉标记或换成明确身份。

核对原则：
1. 原视频 OCR 字幕来自视频画面，可能有少量识别误差；请结合上下文判断，不要因为个别 OCR 错字过度判错。
2. 重点找 TXT 是否缺少句子、多出句子、顺序错误、明显错字、断句严重不一致。
3. 最终修正版以“用户导入 TXT 字幕”为底稿，以“原视频 OCR 字幕”为校对依据。
4. 尽量保持原 TXT 行顺序和分行习惯；需要补缺漏时可以新增行，需要合并严重断句时可以合并。
5. 输出中文，结构清楚，便于剪辑人员直接处理。
6. 禁止仅凭上下文或剧情常识改动语义核心词：人名、角色名、数字、时间、亲属关系、身份称谓、人称代词、性别称谓都必须保留用户 TXT 原文。
7. 特别禁止互改“儿子/女儿”“他/她”“哥哥/姐姐/弟弟/妹妹”“爸爸/妈妈”等词；这类词无法由视频 OCR 和音频 ASR 同时确认时，必须保留原文。

请按这个格式输出：
核对结论：完全一致 / 基本一致 / 不一致
一致度：0-100
主要问题：
需要修改的 TXT 片段：
原声对白标记说明：

修正后的完整 TXT：
```txt
在这里输出修正后的完整字幕文本。
```

注意：
- “修正后的完整 TXT”必须是可以直接复制使用的最终版本。
- 修正版里要修正错别字，并给原声对白加 [角色名] 标记，方括号后直接接对白内容。
- 不要只给建议，必须给出完整修正版。

文件信息：
原视频：{Path(video_path).name}
TXT：{Path(txt_path).name}
OCR 统计：{ocr_info}

本地行级差异摘要：
{diff_summary}

原视频 OCR 字幕：
{self.limit_dialogue_api_text(video_text)}

用户导入 TXT 字幕：
{self.limit_dialogue_api_text(txt_text)}
"""

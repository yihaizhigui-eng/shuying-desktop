# -*- coding: utf-8 -*-
"""Read the trusted, anonymous style profile without the legacy UI mixin.

Opening and ending workers also run in the PC bridge, where ``StyleMemoryMixin``
is not available.  This module keeps those workers on the same trusted profile
while preserving the source-policy boundary: only the anonymous accumulated
profile is exposed, never stored sample text or project facts.
"""

from __future__ import annotations

import json
from pathlib import Path

from shuying_app.features.style_memory.langmem_optimizer import validate_humanization_profile


_TOPIC_KEYWORDS = {
    "body": (
        "句式",
        "节奏",
        "转场",
        "口语",
        "人物状态",
        "分析性表达",
    ),
    "opening": (
        "开头",
        "对白",
        "动作",
        "后果",
        "危急",
        "冲突",
        "关系",
        "反差",
        "物件",
        "规则",
        "情绪",
        "转场",
        "机械连接",
    ),
    "ending": (
        "段落收束",
        "结尾",
        "叙事结果",
        "后果提示",
        "下一步悬念",
        "评分",
        "关注引导",
        "品牌口号",
        "价值升华",
    ),
}
_SOURCE_POLICY_KEYWORDS = ("只学习", "只提炼表达方式", "不能覆盖用户本次提示词")
_FIXED_TOPIC_RULES = {
    "body": (
        "- 先把当前场面发生了什么讲清楚，再顺着人物行动、局势变化和直接后果推进，不能用空泛概括代替过程。",
        "- 句式长短跟着剧情压力自然变化：突发、冲突和判断可以短，连续动作与复杂因果要用完整口语句说清。",
        "- 每次转场都必须带来新的时间、地点、人物行动、信息或压力，禁止用无内容的机械连接词凑段落。",
        "- 人物状态先通过动作、选择、迟疑、试探、掩饰或爆发呈现，再给一句贴住当前场面的简洁判断。",
        "- 分析和增量只能解释当前剧情里的动机、风险、潜台词、关系变化或选择代价，不能写成脱离剧情的评论文章。",
        "- 口语反应要少而准；禁止 AI 腔、三连标签句、对称金句、固定口癖堆叠和模板化价值升华。",
        "- 只学习正文讲法；当前素材事实、真实对白和用户本次要求始终优先，字数仅作篇幅参考与交付后统计。",
    ),
    "opening": (
        "- 只完整阅读已经生成的正文，再结合可信真人样本的进入方式反推开头；专用结尾尚未生成，不得参与选点。",
        "- 参考样本和当前剧情自由选择进入方式；陈述、动作、真实对白后的后果、冲突、关系、反差、物件、规则、结果铺垫或情绪都可以成立，入口形式不固定。",
        "- 默认观众第一次接触当前作品；整段按所选入口的实际缺口，自然补足观众听懂所需的最低人物关系、处境、背景或现场因果，缺什么补什么。",
        "- 疑问句可以使用，也可以完全不用；疑问句、问号、‘为什么’或其他疑问词都不是开头门禁。无论是否提问，都要留下由完整正文继续展开的具体人物压力、关系变化或信息缺口。",
        "- 学习样本怎样进入剧情、怎样组织节奏和怎样承接后文，不把所有样本改写成软件统一的开头公式。",
        "- 参考样本里依赖原作品前情才能成立的省略不能照搬；背景只补到当前入口能听懂，不扩写成剧情摘要。",
        "- 不固定首句、末句、疑问词、问句数量、段落数量、信息位置或承接桥，也不要求回到正文第一场；开头与正文按当前内容自然相接。",
        "- 禁止使用‘这一集真正讲的是’‘回头看这一集’‘这一集讲的是’‘看完这一集’等 AI 报题、复盘或总结口吻。",
        "- ‘在一个……的年月、当一个……、我们总以为……、如果……那么……’只能临场使用，不能固定连用成四段模板，也不能迁移样本句壳。",
        "- 个人见解必须来自当前人物、动作、关系、局势或已经发生的后果，并由正文多处证据支撑；可以融进叙事，不强制另写‘我认为’或对称金句。",
        "- 只学习讲法，不迁移旧项目原句、人物、片名和事实；当前素材事实与用户本次要求始终优先。",
    ),
    "ending": (
        "- 先完整阅读当前正文，再参考可信真人样本怎样收住故事；结果、关系、选择、代价、情绪、观点或余味都可以成为落点。",
        "- 不固定第一句、前两句、最后一句、段落数量、退场词或升华步骤；收束方式由当前故事和参考样本决定。",
        "- 人物结果尚未形成时，可以停在正文已经指向的具体压力或下一步；不能补写材料之外的结局。",
        "- 除非用户明确要求，不添加评分推荐、固定关注引导、IP 口号或追更话术。",
        "- 只学习收束方式；不能迁移旧项目事实、人物、对白、数字和结局。",
    ),
}


def _default_profile_path() -> Path:
    # Import the light-weight store module instead of the Tk application
    # facade.  ``StyleMemoryStore`` resolves the same LOCALAPPDATA directory
    # used by the learning UI and keeps packaged/runtime fallbacks intact.
    from shuying_app.app.app_config_stores import STYLE_MEMORY_STORE

    return STYLE_MEMORY_STORE.ensure_dir() / "humanization_profile.json"


def _clip_complete_lines(text: str, limit: int) -> str:
    selected: list[str] = []
    used = 0
    for raw_line in str(text or "").splitlines():
        line = raw_line.rstrip()
        if not line:
            continue
        extra = len(line) + (1 if selected else 0)
        if selected and used + extra > limit:
            break
        if not selected and len(line) > limit:
            return line[:limit].rstrip()
        selected.append(line)
        used += extra
    return "\n".join(selected).strip()


def load_trusted_humanization_profile(
    *,
    profile_path: str | Path | None = None,
    limit: int = 2400,
) -> str:
    """Return the validated anonymous profile, or an empty string on failure."""

    try:
        path = Path(profile_path) if profile_path is not None else _default_profile_path()
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    profile = str(payload.get("current_profile") or "").strip()
    if not profile or not validate_humanization_profile(profile):
        return ""
    return _clip_complete_lines(profile, max(200, int(limit or 2400)))


def build_trusted_style_instruction(topic: str, *, profile_text: str = "", limit: int = 1400) -> str:
    """Enable fixed anonymous rules from a validated trusted profile.

    Profile sentences are never copied into a generation prompt.  Validation
    without the historical samples cannot prove that an old proper noun never
    slipped into a future profile, so the file is only a feature signal and
    the emitted instruction is software-owned, fixed and fact-free.
    """

    topic_key = str(topic or "").strip().lower()
    if topic_key in {"general", "draft", "first_draft", "正文"}:
        topic_key = "body"
    keywords = _TOPIC_KEYWORDS.get(topic_key)
    if not keywords:
        return ""
    profile = str(profile_text or "").strip() or load_trusted_humanization_profile(limit=2400)
    if not profile or not validate_humanization_profile(profile):
        return ""

    if not any(keyword in profile for keyword in _SOURCE_POLICY_KEYWORDS + keywords):
        return ""
    fixed_rules = _FIXED_TOPIC_RULES[topic_key]
    rules = _clip_complete_lines("\n".join(fixed_rules), max(320, int(limit or 1400)))
    if not rules:
        return ""
    return "【可信真人样本累计规则：只学表达，不迁移旧项目事实】\n" + rules

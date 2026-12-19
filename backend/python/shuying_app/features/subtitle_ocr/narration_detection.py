# -*- coding: utf-8 -*-
"""Shared local guards for narration/commentary subtitle lines."""

from __future__ import annotations

import re
import unicodedata


_DIALOGUE_STARTERS = (
    "你",
    "我",
    "咱",
    "俺",
    "我们",
    "你们",
    "喂",
    "哎",
    "诶",
    "别",
    "不要",
    "快",
    "走",
    "站住",
    "等等",
    "闭嘴",
    "放手",
    "救命",
    "干什么",
    "为什么",
    "怎么",
    "谁",
)

_NARRATIVE_STARTERS = (
    "自从",
    "后来",
    "随后",
    "于是",
    "这时",
    "此时",
    "紧接着",
    "与此同时",
    "没想到",
    "谁知",
    "谁料",
    "不料",
    "岂料",
    "怎料",
    "哪成想",
    "没成想",
    "本打算",
    "本想",
    "可没想到",
    "却没想到",
    "哪知道",
    "原来",
    "为了",
    "因为",
    "由于",
    "当",
    "在",
    "经过",
    "得知",
    "发现",
    "面对",
    "看着",
    "听到",
    "来到",
    "回到",
    "另一边",
    "故事",
    "电影",
    "镜头",
    "画面",
)

_COMMENTARY_STARTERS = (
    "其实",
    "结果",
    "可惜",
    "于是",
    "就这样",
    "看起来",
    "显然",
    "这说明",
    "这意味着",
    "也就是说",
    "换句话说",
    "说白了",
)

_CONNECTIVE_STARTERS = (
    "而且",
    "并且",
    "甚至",
    "况且",
    "更何况",
    "但是",
    "但",
    "不过",
    "可",
    "结果",
    "于是",
    "随后",
    "紧接着",
    "同时",
)

_THIRD_PERSON_STARTERS = (
    "他",
    "她",
    "它",
    "他们",
    "她们",
    "二人",
    "两人",
    "这个男人",
    "这个女人",
    "那个男人",
    "那个女人",
    "男人",
    "女人",
    "女孩",
    "男孩",
    "老人",
    "小孩",
)

_THIRD_PERSON_MODIFIERS = (
    "也",
    "还",
    "已经",
    "正在",
    "开始",
    "终于",
    "却",
    "又",
    "一直",
    "从来",
    "仍然",
    "依然",
    "简直",
    "甚至",
    "居然",
    "反而",
    "只好",
    "只能",
    "下意识",
    "特意",
    "随口",
    "没有",
)

_NARRATIVE_PREDICATE_RE = re.compile(
    r"(有自己的|干得|还算不错|干得不错|干得很好|干得还行|爱死.*了|"
    r"发现|知道|意识到|觉得|认为|决定|拒绝|来到|回到|离开|变成|成为|成了|"
    r"继续|准备|打算|以为|找到了|失去了|得到了|成功|失败|可惜|明显|"
    r"吃了一口|递来的|断定|盯上|看了一眼|记在心上|转身离开|印证|"
    r"舍不得吃|买了|送.*给|讨好|解释说|带着.*走进|走过.*看到|"
    r"看透|看破|看穿|不愧是|熟读|轻而易举|各怀鬼胎|看似|实际上|"
    r"之所以|缓兵之计|栽赃陷害|意味着|可见)"
)

# Commentary often starts with a character's name and immediately evaluates
# that character, for example ``高启强不愧是熟读孙子兵法的男人``.  This
# narrow name-first rule covers that form without treating every named line
# as narration.
_NAMED_SUBJECT_COMMENTARY_RE = re.compile(
    r"^[\u4e00-\u9fffA-Za-z·・]{2,8}"
    r"(?:不愧是|果然|显然|轻而易举(?:地)?|之所以|看破|看穿|看透|"
    r"各怀鬼胎|看似|实际上|可见|熟读|简直|意味着|"
    r"已经被|正是|竟然|居然)"
)

# A rhetorical question can look like dialogue to punctuation-based rules,
# but this shape is the common opening of movie-commentary narration:
# ``为什么 + named subject + only/just/却... + observable action``. Keep it
# narrow so ordinary questions such as ``为什么你不来`` remain dialogue.
_RHETORICAL_NARRATION_RE = re.compile(
    r"^(?:为什么|怎么)"
    r"(?!你|我|咱|俺|他|她|它|我们|你们)"
    r"(?=[\u4e00-\u9fffA-Za-z·・]{2,8}"
    r"(?:仅仅|只是|只因|却|竟然|竟|居然|偏偏|就|还))"
)
_NARRATIVE_CONTINUATION_RE = re.compile(
    r"^(?:就|便|却|还|并|因此|从而)(?:立刻|马上|又|直接|随即)?"
    r".*(?:断定|盯上|印证|看了一眼|记在心上|转身离开|舍不得吃|买了|离开)"
)
_NARRATIVE_OBJECT_ACTION_RE = re.compile(
    r"^(?:将|把).*(?:记在心上|转身离开|印证|离开)"
)

_FIRST_OR_SECOND_PERSON_RE = re.compile(r"(你|我|咱|俺|我们|你们)")
_COMMENTARY_INTRO_STARTERS = (
    "大家好",
    "哈喽",
    "hello",
    "我是",
    "这里是",
    "欢迎来到",
    "今天",
    "本期",
    "这期",
)
_COMMENTARY_INTRO_CUES_RE = re.compile(
    r"(专讲|解说|影评|讲片|说电影|聊电影|看电影|给大家讲|带大家看|带你看|"
    r"带你|来看|深度分析|一起走进|接下来|本片|这部电影|这部影片|这部片|"
    r"这部剧|这部电视剧|主角|男主|女主|导演|观众|镜头|画面)"
)
_NARRATIVE_TURN_RE = re.compile(
    r"^(?:谁知(?!道)|谁料|不料|岂料|怎料|哪成想|没成想|本打算|本想|可没想到|却没想到|哪知道)"
)

# These markers describe a scene transition or an observable event.  They
# are intentionally kept separate from ``_NARRATIVE_STARTERS``: the latter
# is also used by the ordinary line classifier, while this list is consumed
# only by the whole-video speaker pass as high-confidence structural
# evidence.  A single marker is not enough to relabel a voice; the speaker
# pass still requires repeated, nearby evidence.
_STRUCTURAL_NARRATION_STARTERS = (
    "说完",
    "只见",
    "回去后",
    "不多时",
    "随后",
    "之后",
    "刚见到",
    "随即",
    "然后",
    "紧接着",
    "另一边",
    "就在",
    "待",
    "没等",
    "平复好",
    "收拾好",
    "夜晚",
    "很快",
    "最终",
    "后来",
    "而后",
    "过后",
    "再后来",
    "次日",
    "当晚",
    "与此同时",
    "此时",
    "这时",
)
# These words can also start an ordinary reply (for example, “待会儿见” or
# “然后走吧”).  They are accepted as structural evidence only when the same
# line contains an observable event/action; repeated-window logic then deals
# with short OCR fragments such as a lone “不多时”。
_STRUCTURAL_NARRATION_WEAK_STARTERS = frozenset(
    {"随后", "之后", "然后", "就在", "待", "很快", "后来", "此时", "这时"}
)
_STRUCTURAL_NARRATION_SCENE_HEADINGS = frozenset({"夜晚", "清晨", "黎明", "傍晚", "次日", "当晚"})
_STRUCTURAL_NARRATION_PARTICLES = (
    "便",
    "又",
    "则",
    "正在",
    "已经",
    "突然",
    "终于",
    "却",
    "因为",
    "接着",
    "那边",
    "可谓",
    "主动",
)
_STRUCTURAL_NARRATION_ACTION_RE = re.compile(
    r"(取|拿|给|让|将|把|上前|点香|留下|显现|出现|交流|联系|联络|询问|准备|提醒|"
    r"计算|得到|得出|发现|找到|带|结|感应|进入|躺|离开|回来|下山|上山|做客|"
    r"听到|看到|知道|决定|认为|觉得|过得|混得|成长|修行|来到|发生|展开|继续|"
    r"称|叫|拜|行礼|问起|平复|失去|压住|捆|注入|浮起|坠落|倒下|相识|收拢|"
    r"串联|进|走|掐断|起契约|立下契约|调息|结巴|住下|坐在|不受控制|编织|梦乡|收拾)"
)
_STRUCTURAL_NARRATION_SUBJECT_RE = re.compile(
    r"^(?:他|她|它|他们|她们|二人|两人|女孩|男孩|老人|小孩|"
    r"[\u4e00-\u9fff·・A-Za-z0-9]{2,8})"
    r"(?:便|又|则|正在|已经|突然|终于|却|因为|接着|那边|可谓|主动)"
)
_DIRECT_ADDRESS_RE = re.compile(
    r"^(?:吉祥|您好|你好|多谢|谢谢|拜见|告辞|老爷|大人|先生|姑娘|娘娘|少帅|将军|"
    r"师父|老板|妈妈|爸爸|爸|妈|夫人|小姐)$"
)


def compact_subtitle_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = re.sub(r"^\[[^\]\n]{1,40}\]\s*", "", text).strip()
    text = re.sub(r"[\s\u3000]+", "", text)
    return text


def has_dialogue_surface(text: str) -> bool:
    compact = compact_subtitle_text(text)
    if not compact:
        return False
    if re.search(r"[?？！!]$", compact):
        return True
    if compact.startswith(_DIALOGUE_STARTERS):
        return True
    stripped = re.sub(r"^(?:但是|可是|不过|但|可|而且|并且|然后)[，,。:：、]*", "", compact)
    if stripped != compact and stripped.startswith(_DIALOGUE_STARTERS):
        return True
    if _FIRST_OR_SECOND_PERSON_RE.search(compact) and re.search(r"(吗|呢|吧|嘛|啦|啊|呀|么)$", compact):
        return True
    return False


def is_likely_commentary_intro_text(text: str) -> bool:
    compact = compact_subtitle_text(text)
    if len(compact) < 6:
        return False
    if not compact.startswith(_COMMENTARY_INTRO_STARTERS):
        return False
    return bool(_COMMENTARY_INTRO_CUES_RE.search(compact))


def _strip_connective(compact: str) -> str:
    for starter in sorted(_CONNECTIVE_STARTERS, key=len, reverse=True):
        if compact.startswith(starter):
            return compact[len(starter) :].lstrip("，,。:：、")
    return compact


def _contains_narrative_predicate(compact: str) -> bool:
    return bool(_NARRATIVE_PREDICATE_RE.search(compact))


def _is_rhetorical_narration(compact: str) -> bool:
    if _RHETORICAL_NARRATION_RE.match(compact):
        return _contains_narrative_predicate(compact)
    if _NARRATIVE_CONTINUATION_RE.match(compact):
        return True
    if _NARRATIVE_OBJECT_ACTION_RE.match(compact):
        return True
    return False


def is_likely_narration_or_commentary_text(text: str) -> bool:
    compact = compact_subtitle_text(text)
    if len(compact) < 6:
        return False
    if is_likely_commentary_intro_text(compact):
        return True
    if _NARRATIVE_TURN_RE.match(compact):
        return True
    # Check this before punctuation/dialogue-surface detection: commentary
    # questions end in ``？`` after OCR punctuation restoration, while their
    # named-subject + observable-action structure is still narration.
    if _is_rhetorical_narration(compact):
        return True
    if has_dialogue_surface(compact):
        return False
    if compact.startswith(_NARRATIVE_STARTERS):
        return True
    if re.search(r"(之后|以后|过后|同时|最终|终于)$", compact):
        return True
    if compact.startswith(_COMMENTARY_STARTERS):
        return True

    if (
        not _FIRST_OR_SECOND_PERSON_RE.search(compact)
        and _NAMED_SUBJECT_COMMENTARY_RE.match(compact)
    ):
        return True

    remainder = _strip_connective(compact)
    if remainder != compact and not has_dialogue_surface(remainder) and _contains_narrative_predicate(remainder):
        return True

    if compact.startswith(_THIRD_PERSON_STARTERS) and _contains_narrative_predicate(compact):
        return True

    if not _FIRST_OR_SECOND_PERSON_RE.search(compact):
        named_subject = r"^[\u4e00-\u9fffA-Za-z0-9·・]{1,8}(?:%s)" % "|".join(
            re.escape(item) for item in _THIRD_PERSON_MODIFIERS
        )
        if re.match(named_subject, compact) and _contains_narrative_predicate(compact):
            return True
        if re.search(r"(有自己的事业|干得还算不错|干得不错|干得很好|简直爱死.*了)", compact):
            return True

    return False


def is_likely_structural_narration_text(text: str) -> bool:
    """Return only high-confidence, scene-structure narration evidence.

    This deliberately does not replace :func:`is_likely_narration_or_commentary_text`.
    It is a stricter signal for the whole-video speaker analysis, where a
    repeated nearby run can distinguish a narrator's voice from a character
    who happens to say one third-person sentence.  Direct-address and
    first/second-person lines are rejected before any positive rule.
    """

    compact = compact_subtitle_text(text)
    if not compact:
        return False
    if compact in _STRUCTURAL_NARRATION_SCENE_HEADINGS:
        return True
    if len(compact) < 4 and compact != "另一边":
        return False
    if has_dialogue_surface(compact) or _FIRST_OR_SECOND_PERSON_RE.search(compact):
        return False
    if _DIRECT_ADDRESS_RE.fullmatch(compact):
        return False
    if re.search(r"(?:吗|呢|吧|嘛|啦|啊|呀|么)[。！？!?]?$", compact):
        return False

    if compact.startswith(_STRUCTURAL_NARRATION_STARTERS):
        starter = next(
            (
                candidate
                for candidate in sorted(_STRUCTURAL_NARRATION_STARTERS, key=len, reverse=True)
                if compact.startswith(candidate)
            ),
            "",
        )
        if starter in _STRUCTURAL_NARRATION_WEAK_STARTERS:
            # Do not treat a conversational transition as narration merely
            # because it begins with one of the shared connective words.
            if not _STRUCTURAL_NARRATION_ACTION_RE.search(compact[len(starter) :]):
                return False
        return True

    # A named/third-person subject followed by a narrative particle and an
    # observable action is strong evidence even when OCR split off the scene
    # transition in the preceding subtitle row.
    if _STRUCTURAL_NARRATION_SUBJECT_RE.match(compact) and _STRUCTURAL_NARRATION_ACTION_RE.search(compact):
        return True

    # Keep suffix-only fragments conservative: they become useful only when
    # the speaker pass places them between repeated structural markers.
    if re.search(r"(?:之后|以后|过后|同时|最终|终于|的时候)$", compact):
        return bool(_STRUCTURAL_NARRATION_ACTION_RE.search(compact))
    return False

# -*- coding: utf-8 -*-
"""Keep one owner for the final commentary ending.

The rewrite body must still contain the last real plot result.  When a
dedicated movie or TV ending is requested, however, source-style summaries,
theme elevation, interaction prompts and sign-offs belong to the dedicated
ending task and must not be copied into the body as a second ending.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


_DIALOGUE_RE = re.compile(r"^\s*(?:\[[^\]\r\n]{1,24}\]|【[^】\r\n]{1,24}】)")
_STRONG_OUTRO_RE = re.compile(
    r"(?:"
    r"故事到这里(?:也)?就结束|今天就聊到这里|感谢你把这段时间|期待(?:在)?下一部|"
    r"^我看完|^看完(?:这部|这段|以后|之后)|^我的感觉|^我(?:始终)?觉(?:着|得)|豆瓣|"
    r"(?:这个|这段)故事(?:告诉|提醒|让)我们|这部(?:电影|影片|片子|剧|作品)(?:告诉|提醒|让人|真正|最|值得)|"
    r"如果是你|如果你是|换成你|你会(?:怎么|如何|选择)|"
    r"希望(?:你|我们|每个|所有)|愿(?:你|我们|每个|所有)|"
    r"下一集|下集|后续剧集|下期|不见不散|拭目以待|"
    r"点赞|关注|评论区|转发|点个赞|"
    r"^回头看|^总之|^我始终觉得|^放在现实生活里|^放到现实生活里|"
    r"这(?:场|段).{0,16}(?:悲剧|闹剧|故事).{0,20}(?:始于|根源|从头到尾)|"
    r"(?:其实|说到底).{0,24}(?:真相|本质)|真正的朋友|"
    r"(?:足以改变|历史的门槛|拉开(?:了)?(?:序幕|大幕)|进入倒计时)|"
    r"那.{0,60}又(?:会|将|要|用).{0,60}(?:呢|？)|又用什么办法|又耍了多少|这里的细节(?:就)?更多"
    r")",
    flags=re.IGNORECASE,
)
_THEME_OUTRO_RE = re.compile(
    r"(?:"
    r"说到底|归根结底|到头来|真正(?:困住|可怕|重要|残酷|值得)|"
    r"这才是|或许这就是|也许这就是|"
    r"人性|人生|命运|现实|生活|选择|代价|底线|勇气|自由|尊严|余味|后劲|警示|提醒|"
    r"遗憾|真相|体面|意义|看清|写照|缩影"
    r")",
    flags=re.IGNORECASE,
)
_PLOT_ACTION_RE = re.compile(
    r"(?:"
    r"来到|回到|赶到|逃到|走进|冲进|进入|离开|出发|返回|"
    r"发现|看到|听到|得知|决定|答应|拒绝|下令|抓住|逮捕|释放|营救|获救|"
    r"开枪|袭击|杀死|去世|牺牲|受伤|住院|判刑|入狱|结婚|分手|重逢|站起|"
    r"安慰|原谅|和解|解开|"
    r"拿出|交出|带走|留下(?:了)?(?:证据|信|东西)|"
    r"第二天|当晚|随后|紧接着|与此同时|多年后"
    r")"
)
_LEADING_CONNECTOR_RE = re.compile(r"^(?:而|但|可|所以|因此|于是|最终|最后|其实|只是|因为|这一次|这一刻)")
_RECAP_OUTRO_RE = re.compile(
    r"(?:"
    r"^(?:从(?!头到尾).{1,36}到.{1,36}|回头看|纵观|总之)|"
    r"^这部(?:《[^》]{1,40}》)?(?:电影|影片|片子|剧|作品)?(?:真的是)?(?:让我|使我)|"
    r"^终于从.{1,30}(?:成了|变成|走向)|^也等于|"
    r"不只是.{1,36}更是|这(?:场|段|件).{0,18}(?:悲剧|闹剧|故事|冲突).{0,20}(?:始于|根源|说明)|"
    r"成年人的.{0,12}真相"
    r")"
)
_PENDING_EVENT_CLOSURE_RE = re.compile(
    r"(?:这(?:场|次|一步|件事|一幕)|(?:真正的)?(?:行动|冲突|较量|计划|风暴))"
    r".{0,28}(?:还没|尚未|没有).{0,14}(?:开始|发生|落地|到来|结束|收场)"
)
_ABSTRACT_METAPHOR_CLOSURE_RE = re.compile(
    r"(?:已经|早已|却|就|先).{0,38}"
    r"(?:一条线|底线|退路|命运|答案|代价|伏笔|结局|方向|选择|棋局|界线)"
    r".{0,28}(?:划|摆|堵|压|写|定|埋|留|推|放|选|交|逼)"
)


@dataclass(frozen=True)
class EndingOwnershipSplit:
    body: str
    replaceable_outro: str = ""
    confidence: str = "none"

    @property
    def detected(self) -> bool:
        return bool(self.replaceable_outro.strip())


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", str(value or ""))


def _is_dialogue(line: str) -> bool:
    return bool(_DIALOGUE_RE.match(str(line or "")))


def _is_strong_outro(line: str) -> bool:
    return bool(_STRONG_OUTRO_RE.search(_compact(line)))


def _is_plot_action(line: str) -> bool:
    compact = _compact(line)
    if not compact or _is_dialogue(compact):
        return bool(compact)
    return bool(_PLOT_ACTION_RE.search(compact))


def _is_theme_outro(line: str) -> bool:
    compact = _compact(line)
    if not compact or _is_dialogue(compact) or _is_plot_action(compact):
        return False
    return bool(_THEME_OUTRO_RE.search(compact))


def _is_recap_outro(line: str) -> bool:
    compact = _compact(line)
    if not compact or _is_dialogue(compact):
        return False
    return bool(_RECAP_OUTRO_RE.search(compact))


def _is_outro_support(line: str) -> bool:
    compact = _compact(line)
    if not compact or _is_dialogue(compact) or _is_plot_action(compact):
        return False
    if _is_strong_outro(compact) or _is_theme_outro(compact) or _is_recap_outro(compact):
        return True
    # Short continuation lines frequently complete a theme sentence split for
    # voice-over pacing (for example, "只有代价").  They are only consumed
    # after a real outro anchor has already been found.
    return len(compact) <= 24 and bool(_LEADING_CONNECTOR_RE.match(compact))


def _logical_lines(value: str) -> list[str]:
    """Split unusually long prose paragraphs for sentence-level tail ownership."""

    logical: list[str] = []
    for raw_line in str(value or "").splitlines():
        line = raw_line.rstrip()
        # A protected source-dialogue row is one immutable unit. Splitting a
        # long row into sentences would strip the role marker from later
        # sentences and could misclassify an outro-like phrase as narration.
        if _is_dialogue(line):
            logical.append(line)
            continue
        punctuation_count = len(re.findall(r"[。！？!?]", line))
        if len(_compact(line)) <= 60 and punctuation_count < 2:
            logical.append(line)
            continue
        pieces = [
            item.strip()
            for item in re.split(r"(?<=[。！？!?])\s*", line)
            if item.strip()
        ]
        logical.extend(pieces or [line])
    return logical


def split_replaceable_outro(text: str) -> EndingOwnershipSplit:
    """Conservatively split a replaceable commentary outro from a script.

    The detector only considers the final part of a multi-line script and
    never starts at a dialogue or concrete plot-action line.  This protects
    the actual ending facts while catching summaries, elevation, interaction
    prompts, next-episode teasers and fixed sign-offs.
    """

    value = str(text or "").strip()
    if not value:
        return EndingOwnershipSplit(body="")

    lines = _logical_lines(value)
    nonempty_indexes = [index for index, line in enumerate(lines) if line.strip()]
    if len(nonempty_indexes) < 3:
        return EndingOwnershipSplit(body=value)

    # Creator scripts are often one short spoken line per row.  A 24-line
    # window missed long, gradual conclusions such as recap -> character
    # judgment -> historical meaning -> teaser.  Scan a wider final band, but
    # still require an explicit outro/recap cue before removing anything.
    record_start = max(1, len(nonempty_indexes) - 48, int(len(nonempty_indexes) * 0.45))
    tail_records = nonempty_indexes[record_start:]
    if not tail_records:
        return EndingOwnershipSplit(body=value)

    strong_positions = [
        position
        for position in range(record_start, len(nonempty_indexes))
        if not _is_dialogue(lines[nonempty_indexes[position]])
        and (
            _is_strong_outro(lines[nonempty_indexes[position]])
            or _is_recap_outro(lines[nonempty_indexes[position]])
        )
    ]

    confidence = "high"
    if strong_positions:
        # Some creator drafts announce "the story is over" too early and then
        # continue with the actual epilogue.  Never let that premature cue
        # swallow later concrete plot actions; move the ownership boundary to
        # the first real outro cue after the last such action.
        start_position = None
        for candidate in strong_positions:
            later_plot_fact = any(
                _is_dialogue(lines[nonempty_indexes[position]])
                or (
                    _is_plot_action(lines[nonempty_indexes[position]])
                    and not _is_strong_outro(lines[nonempty_indexes[position]])
                    and not _is_recap_outro(lines[nonempty_indexes[position]])
                )
                for position in range(candidate + 1, len(nonempty_indexes))
            )
            if not later_plot_fact:
                start_position = candidate
                break
        if start_position is None:
            return EndingOwnershipSplit(body=value)
    else:
        # An outro can be written as a few abstract short lines without an
        # explicit "故事结束/我觉得" cue.  Require at least two consecutive
        # thematic lines at the very end before treating it as replaceable.
        suffix_positions: list[int] = []
        for position in range(len(nonempty_indexes) - 1, record_start - 1, -1):
            line = lines[nonempty_indexes[position]]
            if _is_theme_outro(line) or _is_recap_outro(line) or (suffix_positions and _is_outro_support(line)):
                suffix_positions.append(position)
                continue
            break
        if len(suffix_positions) < 2:
            return EndingOwnershipSplit(body=value)
        start_position = min(suffix_positions)
        confidence = "medium"

    # Pull in theme lines immediately before an explicit cue, but stop before
    # the last concrete plot fact.  This is the key safety boundary.
    while start_position > record_start:
        previous_line = lines[nonempty_indexes[start_position - 1]]
        if _is_dialogue(previous_line):
            break
        # A short factual epilogue often begins with “而/因为”.  The generic
        # connector rule is useful when walking forward through an already
        # identified abstract suffix, but is too broad when pulling backward
        # from a later review cue: it can otherwise consume the character's
        # final state.  Only explicit theme/recap/outro lines may move this
        # boundary backward.
        if not (
            _is_strong_outro(previous_line)
            or _is_theme_outro(previous_line)
            or _is_recap_outro(previous_line)
        ):
            break
        start_position -= 1

    start_line_index = nonempty_indexes[start_position]
    body = "\n".join(lines[:start_line_index]).strip()
    outro = "\n".join(lines[start_line_index:]).strip()
    if not body or not outro:
        return EndingOwnershipSplit(body=value)

    body_chars = len(_compact(body))
    outro_chars = len(_compact(outro))
    total_chars = body_chars + outro_chars
    if body_chars < 80 or (total_chars and outro_chars / total_chars > 0.42):
        return EndingOwnershipSplit(body=value)

    return EndingOwnershipSplit(body=body, replaceable_outro=outro, confidence=confidence)


def strip_replaceable_outro(text: str) -> str:
    split = split_replaceable_outro(text)
    return split.body if split.detected else str(text or "").strip()


def split_dedicated_body_outro(text: str) -> EndingOwnershipSplit:
    """Split a generated pre-ending closure from a dedicated-ending body.

    The general source detector stays deliberately conservative. Generated
    bodies need one additional guard for a common two-part model summary such
    as ``这场行动还没开始 / 他已经先把一条线划下``. It is not a new plot
    event; it is a metaphorical pre-ending that duplicates the dedicated
    ending. Requiring both the pending-event frame and an abstract metaphor
    keeps concrete final actions intact.
    """

    general = split_replaceable_outro(text)
    if general.detected:
        return general
    value = str(text or "").strip()
    if not value:
        return general
    lines = _logical_lines(value)
    nonempty_indexes = [index for index, line in enumerate(lines) if line.strip()]
    if len(nonempty_indexes) < 3:
        return general

    start_floor = max(1, len(nonempty_indexes) - 8)
    for position in range(start_floor, len(nonempty_indexes)):
        suffix_indexes = nonempty_indexes[position:]
        suffix_lines = [lines[index].strip() for index in suffix_indexes]
        suffix_compact = _compact("".join(suffix_lines))
        # The removal boundary must begin on the pending-event sentence
        # itself.  Looking across the first two suffix lines lets a concrete
        # action immediately before it become the candidate start and deletes
        # one valid plot fact too early.
        anchor_compact = _compact(suffix_lines[0])
        if not _PENDING_EVENT_CLOSURE_RE.search(anchor_compact):
            continue
        if not _ABSTRACT_METAPHOR_CLOSURE_RE.search(suffix_compact):
            continue
        if any(_is_dialogue(line) for line in suffix_lines):
            continue
        start_line_index = suffix_indexes[0]
        body = "\n".join(lines[:start_line_index]).strip()
        outro = "\n".join(lines[start_line_index:]).strip()
        body_chars = len(_compact(body))
        outro_chars = len(_compact(outro))
        if body_chars < 80 or not outro_chars or outro_chars > 180:
            continue
        return EndingOwnershipSplit(
            body=body,
            replaceable_outro=outro,
            confidence="medium",
        )
    return general


def strip_body_for_dedicated_ending(text: str) -> str:
    split = split_dedicated_body_outro(text)
    return split.body if split.detected else str(text or "").strip()


def build_ending_ownership_instruction(source_text: str, ending_label: str) -> str:
    """Build a prompt block that gives the dedicated ending sole ownership."""

    split = split_replaceable_outro(source_text)
    label = str(ending_label or "专用结尾").strip() or "专用结尾"
    lines = [
        f"【结尾互斥规则：{label}拥有唯一收尾权】",
        "先识别原稿最后一个新发生的剧情事实，正文必须写到这个事实及其直接后果。",
        "原稿在此之后若还有重复总结、主题升华、观后感、评分、祝福、互动提问、关注引导、下集/下期提示或固定收尾，全部视为可替换旧结尾；不得搬运、仿写、换词保留或在正文末尾提前收束。",
        f"正文停在最后一个剧情结果，最后只允许后续{label}任务收尾一次；不能把剧情结局本身删掉。",
    ]
    if label == "电视剧专用结尾":
        lines.append(
            "正文末尾不得再写剧情化总结尾或隐喻式预收束，例如‘这场行动还没开始，他已经先把一条线划下’；这种判断、比喻和余味全部交给后续专用结尾。"
        )
    if split.detected:
        detected = split.replaceable_outro.strip()
        if len(detected) > 1200:
            detected = detected[:1200].rstrip() + "……"
        lines.extend(
            [
                "软件已保守识别出下面这段可替换旧结尾，仅用于排除，不能写入正文：",
                "<replaceable_source_outro>",
                detected,
                "</replaceable_source_outro>",
            ]
        )
    return "\n".join(lines)

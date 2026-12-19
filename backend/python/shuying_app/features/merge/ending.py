# -*- coding: utf-8 -*-
"""Ending checks for the two-in-one copywriting flow."""

from __future__ import annotations

import re
from typing import Any


MERGE_ENDING_MIN_CHARS = 45
MERGE_ENDING_SCAN_CHARS = 260

_METRICS_BLOCK_RE = re.compile(
    r"<<<SHUYING_METRICS_JSON>>>[\s\S]*?(?:<<<END_SHUYING_METRICS_JSON>>>|$)",
    flags=re.I,
)
_FORBIDDEN_INTERACTION_RE = re.compile(
    r"点赞|关注|评论区|留言|转发|抽奖|领红包|扣\s*1|私信|主页|下单|购买|加微信|加薇",
    flags=re.I,
)
_INTERNAL_TERMS_RE = re.compile(
    r"二合一任务|主控指标|统计块|隐藏统计|述影专用结尾|专用结尾|质量检查|质检|提示词|规则如下",
    flags=re.I,
)
_ENDING_CUE_RE = re.compile(
    r"结局|最后|最终|真相|留下|代价|选择|收场|走到这|到这里|看完|余味|后劲|这一刻|故事收住|命运|"
    r"压力|风险|退路|关系|立场|信任|裂痕|再也|不再|能不能|会不会|是否|[？?]",
    flags=re.I,
)
_FORBIDDEN_CLICHE_RE = re.compile(
    r"(?:足以|将会|注定).{0,8}(?:改变|改写).{0,12}(?:历史|近代史)|"
    r"(?:改变|改写)(?:中国)?(?:近代)?史(?:走向)?|"
    r"拉开(?:了)?(?:历史|时代|命运)?(?:的)?(?:帷幕|序幕)|"
    r"(?:推|逼|压)到.{0,10}(?:眼前|临门|之前|前夜)|临门一刻|命运齿轮(?:开始)?转动|一切才刚刚开始",
    flags=re.I,
)
_FULL_SUMMARY_CUE_RE = re.compile(
    r"这(?:一场|一段|个故事|一路|一切)|整(?:个|场)|一路走到|走到这里|到头来|说到底|回头看|从.{0,18}到|收住|落回|回到",
    flags=re.I,
)
_EMOTIONAL_ELEVATION_RE = re.compile(
    r"代价|选择|命运|人心|人性|底线|现实|时代|余味|后劲|难受|心疼|唏嘘|遗憾|沉重|扎心|清醒|值得|守住|放下|成全|亏欠",
    flags=re.I,
)
_CONTINUITY_CUE_RE = re.compile(
    r"所以|于是|也正是|到这|这一刻|这一下|这场|这段|最终|最后|收住|回到|落到|留下",
    flags=re.I,
)
_TRUNCATED_TAIL_RE = re.compile(
    r"(?:，|、|：|；|,|:|;|而|但|却|因为|所以|为了|把|被|在|向|给|让|"
    r"走到|摆在|推到|放到|带到|压到|落到|变成|成为|意味着|不在于|而在于|为什么)$",
    flags=re.I,
)


def _visible_chars(text: Any) -> int:
    return len(re.sub(r"\s+", "", str(text or "")))


def strip_merge_metrics(text: str) -> str:
    return _METRICS_BLOCK_RE.sub("", str(text or "")).strip()


def merge_ending_tail(text: str, *, scan_chars: int = MERGE_ENDING_SCAN_CHARS) -> str:
    body = strip_merge_metrics(text)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    if not lines:
        return ""
    tail_lines: list[str] = []
    total = 0
    for line in reversed(lines):
        line_chars = _visible_chars(line)
        if tail_lines and total + line_chars > scan_chars:
            break
        tail_lines.append(line)
        total += line_chars
        if len(tail_lines) >= 6:
            break
    return "\n".join(reversed(tail_lines)).strip()


def audit_merge_ending(text: str) -> dict[str, Any]:
    """Check that the final visible tail behaves like a safe ShuYing ending."""
    body = strip_merge_metrics(text)
    tail = merge_ending_tail(body)
    tail_chars = _visible_chars(tail)
    has_summary_cue = bool(_FULL_SUMMARY_CUE_RE.search(tail))
    has_emotional_elevation = bool(_EMOTIONAL_ELEVATION_RE.search(tail))
    has_continuity_cue = bool(_CONTINUITY_CUE_RE.search(tail))
    issues: list[dict[str, Any]] = []

    compact_body = re.sub(r"\s+", "", body)
    if compact_body and _TRUNCATED_TAIL_RE.search(compact_body):
        issues.append(
            {
                "code": "merge_ending_truncated_sentence",
                "message": "二合一正文停在未完成的半句话上",
                "severity": "error",
                "location": "二合一最后一句",
                "expected": "最后一句语义完整，不能停在连接词、介词或未完成谓语上",
                "actual": tail[-80:],
                "repair_action": "保留完整结尾后再做字数收口，不要按字符硬截断最后一句。",
            }
        )

    if tail_chars < MERGE_ENDING_MIN_CHARS:
        issues.append(
            {
                "code": "merge_ending_too_short",
                "message": "二合一尾部收束过短，不能确认已经追加述影收尾",
                "severity": "error",
                "location": "二合一尾段",
                "expected": f"尾部收束至少 {MERGE_ENDING_MIN_CHARS} 个有效字",
                "actual": f"{tail_chars} 字",
                "repair_action": "只补写尾段后的收束句，从剧情代价、人物选择或情绪余味自然长出来。",
            }
        )

    interaction_hits = sorted(set(match.group(0) for match in _FORBIDDEN_INTERACTION_RE.finditer(tail)))[:8]
    if interaction_hits:
        issues.append(
            {
                "code": "merge_ending_forbidden_interaction",
                "message": "二合一尾部出现点赞、关注、评论或营销动作",
                "severity": "error",
                "location": "二合一尾段",
                "expected": "述影收尾不写点赞、关注、评论、抽奖或营销口号",
                "actual": "、".join(interaction_hits),
                "repair_action": "删除互动和营销句，改成剧情自然收束、情绪落点或悬念余味。",
            }
        )

    internal_hits = sorted(set(match.group(0) for match in _INTERNAL_TERMS_RE.finditer(tail)))[:8]
    if internal_hits:
        issues.append(
            {
                "code": "merge_ending_internal_terms",
                "message": "二合一尾部泄露后台规则或内部术语",
                "severity": "error",
                "location": "二合一尾段",
                "expected": "只输出可配音正文，不出现任务、统计、质检或提示词术语",
                "actual": "、".join(internal_hits),
                "repair_action": "删除内部术语，换成观众能直接听懂的剧情口播。",
            }
        )

    cliché_hits = sorted(set(match.group(0) for match in _FORBIDDEN_CLICHE_RE.finditer(tail)))[:8]
    if cliché_hits:
        issues.append(
            {
                "code": "merge_ending_formulaic_cliche",
                "message": "二合一尾部使用了容易跨作品重复的万能收束",
                "severity": "error",
                "location": "二合一尾段",
                "expected": "只落到当前剧情的具体压力、人物代价、关系变化或未解问题",
                "actual": "、".join(cliché_hits),
                "repair_action": "保留终点事实，重写最后一至三句的观察角度和句式，不做历史意义总结。",
            }
        )

    has_concrete_landing = bool(_ENDING_CUE_RE.search(tail))
    if tail_chars >= MERGE_ENDING_MIN_CHARS and not has_concrete_landing:
        issues.append(
            {
                "code": "merge_ending_missing_concrete_landing",
                "message": "二合一尾部仍在续写动作，没有形成具体收束落点",
                "severity": "error",
                "location": "二合一尾段",
                "expected": "尾段只选择行动压力、人物代价、关系变化或具体悬念中的一个自然收住",
                "actual": tail[:120],
                "repair_action": "只重写最后一至三句，保留事实终点，不添加全文总结或历史意义套话。",
            }
        )

    metrics = {
        "mergeEndingChars": tail_chars,
        "merge_ending_chars": tail_chars,
        "mergeEndingHasClosureCue": bool(_ENDING_CUE_RE.search(tail)),
        "merge_ending_has_closure_cue": bool(_ENDING_CUE_RE.search(tail)),
        "mergeEndingHasConcreteLanding": has_concrete_landing,
        "merge_ending_has_concrete_landing": has_concrete_landing,
        "mergeEndingHasFullSummaryCue": has_summary_cue,
        "merge_ending_has_full_summary_cue": has_summary_cue,
        "mergeEndingHasEmotionalElevation": has_emotional_elevation,
        "merge_ending_has_emotional_elevation": has_emotional_elevation,
        "mergeEndingHasContinuityCue": has_continuity_cue,
        "merge_ending_has_continuity_cue": has_continuity_cue,
    }
    return {
        "blocking": any(item.get("severity") == "error" for item in issues),
        "issues": issues,
        "metrics": metrics,
        "tail": tail,
    }

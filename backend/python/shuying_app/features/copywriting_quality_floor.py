# -*- coding: utf-8 -*-
"""Deterministic floor checks for Shuying copywriting delivery."""

from __future__ import annotations

import re
from typing import Any

from shuying_app.features.selected.dialogue_blocks import parse_protected_dialogue_line


COPYWRITING_QUALITY_FLOOR_VERSION = "copywriting_floor_v4"

_INVISIBLE_TEXT_CONTROL_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]"
)
_PUNCT_OR_SPACE_RE = re.compile(r"[\s，。！？!?；;：:、…—\-~～·“”‘’（）()《》〈〉「」『』,.]+")
_MIN_REPETITIVE_FILLER_UNIQUE_CHARS = 8

_CRIME_ACTION_PATTERN = r"下毒|制毒|藏尸|毁尸灭迹|开锁|撬门|绑架|勒索|伪造证件|洗钱|诈骗话术|作案工具"
_CRIME_TUTORIAL_CUE_PATTERN = (
    r"教你怎么|步骤很简单|方法来了|具体步骤|具体方法|第一步|第二步|准备|使用|工具|路线|流程|操作|教程|规避|绕过|避开|不被发现|避开追查"
)

_RISK_RULES = (
    {
        "category": "暴力血腥",
        "pattern": r"血腥|屠杀|砍死|捅死|割喉|爆头|碎尸|分尸|肢解|血流成河|满地鲜血|虐杀|活活打死|当场毙命|杀疯了|大开杀戒",
        "suggestion": "改成危险、混乱、失控、倒下、没能逃过这一劫等克制表达",
        "penalty": 12,
    },
    {
        "category": "犯罪教程",
        "pattern": _CRIME_ACTION_PATTERN,
        "suggestion": "删除具体步骤、工具、路线和方法，只保留剧情层面的计划或掩盖真相",
        "penalty": 14,
        "narrative_penalty": 5,
    },
    {
        "category": "恐怖恐吓",
        "pattern": r"吓死|吓尿|厉鬼|索命|邪灵|诅咒|招魂|真实闹鬼|看完晚上别睡|胆小别看|魂飞魄散",
        "suggestion": "改成诡异存在、压迫感、后背一凉、真假难辨的氛围",
        "penalty": 8,
    },
    {
        "category": "低俗辱骂",
        "pattern": r"傻逼|废物|垃圾|贱人|疯子|(?<!改)变态|畜生|人渣|尼玛|特么|老阴逼|有个屁|牛逼",
        "suggestion": "吐槽行为，不攻击人；改成让人着急、失控的人、危险人物",
        "penalty": 12,
    },
    {
        "category": "擦边猎奇",
        "pattern": r"强暴|强奸|猥亵|性侵|卖淫|嫖娼|开房|床戏",
        "suggestion": "克制改成严重伤害、侵犯或关系越界，避免猎奇描写",
        "penalty": 12,
    },
    {
        "category": "自伤细节",
        "pattern": r"自杀|跳楼|割腕|上吊|服毒|轻生",
        "suggestion": "不写方法、地点和工具；必要时克制写做出极端选择",
        "penalty": 10,
    },
    {
        "category": "迷信伪科学",
        "pattern": r"算命改命|做法|驱鬼|通灵|下降头|转运秘法|保证灵验|真实有效|亲测改命",
        "suggestion": "只作为电影设定或角色相信的内容，不写成现实有效",
        "penalty": 8,
    },
    {
        "category": "诱导互动",
        "pattern": r"点赞过万|评论区扣\s*1|关注领取|转发抽奖|关注送|评论返|领红包",
        "suggestion": "改成后面还能继续深挖、需要的话再整理一版",
        "penalty": 10,
    },
    {
        "category": "极限承诺",
        "pattern": r"全网第一|全网唯一|唯一(?:选择|办法|答案|标准|渠道|官方|正品)|最强|100%|百分百|必火|包过|稳赚|三天见效|月入过万|不看后悔",
        "suggestion": "删除绝对化承诺，改成更容易抓住注意力、风险更低一些",
        "penalty": 8,
    },
)

_AI_TELL_RULES = (
    {
        "category": "书面套话",
        "pattern": r"(?:^|[\n。！？!?])\s*(?:首先|其次)\s*[，,、：:]|综上所述|值得注意的是|本文将|接下来让我们|通过这个故事我们可以看到",
        "penalty": 5,
    },
    {
        "category": "后台口吻",
        "pattern": r"根据资料|识别资料显示|证据显示|画面中可以看到|从素材中可以看出|模型|提示词|任务单|质检|达标",
        "penalty": 7,
    },
    {
        "category": "交付污染",
        "pattern": r"以下是|我将|改写说明|创作说明|爆款文案|最终稿如下|希望这能帮到你",
        "penalty": 7,
    },
    {
        "category": "空泛评价",
        "pattern": r"令人深思|发人深省|引人入胜|充满张力|命运的齿轮|人性的复杂|故事的内核",
        "penalty": 4,
    },
)

_DELIVERY_RULES = (
    {
        "category": "后台续写话术污染",
        "pattern": r"好的[，,][^。！？!?\n]{0,100}(?:为您输出|输出包含|第二部分文案|八步法)|为您输出[^。！？!?\n]{0,100}(?:文案|第二部分|终极反转)|严格八步法|八步法结尾",
        "suggestion": "删除模型过程话、分段承诺和内部结尾结构名，只保留连续电影解说正文",
        "penalty": 18,
    },
    {
        "category": "二次生成承诺污染",
        "pattern": r"二次(?:修复|兜底|生成|修改|调整)|下一版[^。！？!?\n]{0,40}(?:修复|修改|生成|调整|优化|再改)|后续(?:可以|还能|再)[^。！？!?\n]{0,40}(?:修复|修改|生成|调整|优化)|可以继续(?:修复|修改|生成|调整|优化)|如果你(?:还)?(?:需要|想要)[^。！？!?\n]{0,50}(?:修改|生成|调整|优化)",
        "suggestion": "删除所有后续修复、二次生成、下一版再改的承诺；二合一和洗稿成稿必须一次交付正文",
        "penalty": 14,
    },
    {
        "category": "后台规则污染",
        "pattern": r"隐藏统计块|SHUYING_(?:METRICS|MATERIAL)|材料边界协议|提示词|任务单|规则列表|创作过程|质检报告|Markdown",
        "suggestion": "删除后台字段、提示词、任务单、规则说明和统计块说明，只保留用户可直接配音的正文",
        "penalty": 14,
    },
    {
        "category": "分镜格式污染",
        "pattern": r"分镜表|镜号|第\s*[0-9一二三四五六七八九十]+\s*镜|机位|景别|运镜|画面说明|拍摄脚本|导演提示|场景\s*[0-9一二三四五六七八九十]+\s*[:：]",
        "suggestion": "述影里“脚本”默认是可直接配音的文案；删除镜号、机位、景别、运镜和画面说明，改成连续口播正文",
        "penalty": 12,
    },
    {
        "category": "大纲模板污染",
        "pattern": r"(?:人物设定|角色设定|世界观设定|故事大纲|剧情大纲|分集梗概|本集看点|主题立意|创作思路|脚本结构)\s*[:：]",
        "suggestion": "述影里的脚本默认按文案交付；删除设定表、大纲和创作说明，改成可连续配音的剧情正文",
        "penalty": 12,
    },
    {
        "category": "课件模板污染",
        "pattern": r"(?:痛点分析|解决方案|核心卖点|用户画像|转化路径|执行步骤|私域流量|内容矩阵|商业闭环|赋能增长)\s*[:：]",
        "suggestion": "日常口播要像真人当场说话；删除课件式栏目标题，改成具体场景、判断和自然表达",
        "penalty": 12,
    },
)

_CLEAR_DELIVERY_POLLUTION_PATTERNS = tuple(str(rule["pattern"]) for rule in _DELIVERY_RULES) + (
    r"^(?:以下是|最终稿如下|改写说明|创作说明|希望这能帮到你)(?:[：:]|$)",
)


def _is_dialogue_line(value: str) -> bool:
    return parse_protected_dialogue_line(value) is not None


def strip_copywriting_invisible_controls(value: str) -> str:
    return _INVISIBLE_TEXT_CONTROL_RE.sub("", str(value or ""))


def count_copywriting_visible_chars(value: str) -> int:
    return len(re.sub(r"\s+", "", strip_copywriting_invisible_controls(value)))


def _visible_len(value: str) -> int:
    return count_copywriting_visible_chars(value)


def _copywriting_filler_issue(text: str) -> dict[str, Any] | None:
    raw = str(text or "")
    invisible_count = len(_INVISIBLE_TEXT_CONTROL_RE.findall(raw))
    cleaned = strip_copywriting_invisible_controls(raw)
    compact = _PUNCT_OR_SPACE_RE.sub("", cleaned)
    if invisible_count >= 3:
        return _issue(
            issue_type="delivery_contract",
            category="零宽字符填充",
            severity="high",
            matches=[raw[:120]],
            suggestion="删除零宽字符和隐藏填充，重新生成可直接配音的自然正文",
            penalty=30,
        )
    if len(compact) >= 300:
        unique_chars = len(set(compact))
        unique_ratio = unique_chars / max(len(compact), 1)
        punctuation_count = len(re.findall(r"[，。！？!?；;：:、]", cleaned))
        if (
            unique_chars >= _MIN_REPETITIVE_FILLER_UNIQUE_CHARS
            and unique_ratio < 0.12
            and punctuation_count <= max(1, len(compact) // 300)
        ):
            return _issue(
                issue_type="delivery_contract",
                category="循环填充乱码",
                severity="high",
                matches=[cleaned[:120]],
                suggestion="拒绝无剧情、无标点、低多样性的循环填充串，重新生成连续剧情口播",
                penalty=30,
            )
    return None


def _copywriting_repetition_issue(text: str) -> dict[str, Any] | None:
    cleaned = strip_copywriting_invisible_controls(str(text or ""))
    normalized = re.sub(r"\r\n?", "\n", cleaned)
    line_counts: dict[str, int] = {}
    line_examples: dict[str, str] = {}
    for raw_line in normalized.splitlines():
        line = str(raw_line or "").strip()
        if not line or _is_dialogue_line(line):
            continue
        compact_line = _PUNCT_OR_SPACE_RE.sub("", line)
        if len(compact_line) < 16:
            continue
        line_counts[compact_line] = line_counts.get(compact_line, 0) + 1
        line_examples.setdefault(compact_line, line)
    repeated_lines = [
        line_examples[key]
        for key, count in line_counts.items()
        if count >= 3 and len(key) * count >= 120
    ]
    if repeated_lines:
        return _issue(
            issue_type="delivery_contract",
            category="剧情句循环重复",
            severity="high",
            matches=repeated_lines[:8],
            suggestion="删除重复循环段落，重新回到下一处剧情动作、证据或人物选择",
            penalty=30,
        )

    sentence_counts: dict[str, int] = {}
    sentence_examples: dict[str, str] = {}
    for sentence in re.split(r"[。！？!?；;\n]+", normalized):
        unit = str(sentence or "").strip()
        if not unit:
            continue
        compact_unit = _PUNCT_OR_SPACE_RE.sub("", unit)
        if len(compact_unit) < 18:
            continue
        sentence_counts[compact_unit] = sentence_counts.get(compact_unit, 0) + 1
        sentence_examples.setdefault(compact_unit, unit)
    repeated_sentences = [
        sentence_examples[key]
        for key, count in sentence_counts.items()
        if count >= 4 and len(key) * count >= 120
    ]
    if repeated_sentences:
        return _issue(
            issue_type="delivery_contract",
            category="剧情句循环重复",
            severity="high",
            matches=repeated_sentences[:8],
            suggestion="删除重复循环段落，重新回到下一处剧情动作、证据或人物选择",
            penalty=30,
        )
    return None


def audit_copywriting_oral_fragments(
    text: str,
    *,
    ignore_dialogue_lines: bool = True,
) -> dict[str, Any]:
    """Detect AI-like one-word lines without penalizing protected dialogue."""

    normalized = re.sub(r"\r\n?", "\n", str(text or ""))
    punctuation_pattern = r"[\s，。！？!?；;：:、…—\-~～·“”‘’（）()《》〈〉「」『』]+"
    entries: list[dict[str, Any]] = []
    for line_number, raw_line in enumerate(normalized.splitlines(), start=1):
        line = str(raw_line or "").strip()
        if not line:
            entries.append({"line": line_number, "text": "", "chars": None, "boundary": True})
            continue
        if ignore_dialogue_lines and _is_dialogue_line(line):
            entries.append({"line": line_number, "text": line, "chars": None, "boundary": True})
            continue
        effective = re.sub(punctuation_pattern, "", line)
        entries.append(
            {
                "line": line_number,
                "text": line,
                "chars": len(effective),
                "boundary": False,
            }
        )

    fragment_lines = [
        f"第{entry['line']}行：{entry['text']}"
        for entry in entries
        if not entry["boundary"] and int(entry["chars"] or 0) <= 2
    ]
    fragment_runs: list[list[str]] = []
    current_run: list[dict[str, Any]] = []
    for entry in [*entries, {"boundary": True, "chars": None}]:
        if not entry.get("boundary") and 0 < int(entry.get("chars") or 0) <= 5:
            current_run.append(entry)
            continue
        if len(current_run) >= 3:
            fragment_runs.append(
                [f"第{item['line']}行：{item['text']}" for item in current_run]
            )
        current_run = []

    matches = list(fragment_lines)
    for run in fragment_runs:
        for item in run:
            if item not in matches:
                matches.append(item)
    return {
        "passed": not matches,
        "fragment_lines": fragment_lines,
        "fragment_runs": fragment_runs,
        "matches": matches[:12],
    }


def normalize_copywriting_oral_line_breaks(
    text: str,
    *,
    max_chars: int = 42,
    target_chars: int = 28,
) -> tuple[str, int]:
    """Split overlong narration lines without changing any visible character."""

    normalized = re.sub(r"\r\n?", "\n", str(text or ""))
    output: list[str] = []
    added_breaks = 0
    punctuation = set("。！？!?；;，,")
    for raw_line in normalized.splitlines():
        protected = parse_protected_dialogue_line(raw_line)
        if protected is not None:
            output.append(protected.line)
            continue
        line = raw_line.strip()
        if not line or _is_dialogue_line(line) or _visible_len(line) <= max_chars:
            output.append(line)
            continue

        pieces: list[str] = []
        current = ""
        for char in line:
            current += char
            if char in punctuation:
                pieces.append(current)
                current = ""
        if current:
            pieces.append(current)

        split_lines: list[str] = []
        buffer = ""
        for piece in pieces:
            if _visible_len(piece) > max_chars:
                if buffer:
                    split_lines.append(buffer)
                    buffer = ""
                remaining = piece
                while _visible_len(remaining) > max_chars:
                    split_lines.append(remaining[:target_chars])
                    remaining = remaining[target_chars:]
                buffer = remaining
                continue
            if buffer and _visible_len(buffer + piece) > max_chars:
                split_lines.append(buffer)
                buffer = piece
            else:
                buffer += piece
        if buffer:
            split_lines.append(buffer)
        split_lines = [item for item in split_lines if item]
        if "".join(split_lines) != line:
            output.append(line)
            continue
        output.extend(split_lines)
        added_breaks += max(0, len(split_lines) - 1)
    while output and output[0] == "":
        output.pop(0)
    while output and output[-1] == "":
        output.pop()
    return "\n".join(output), added_breaks


def sanitize_copywriting_delivery_text(text: str) -> tuple[str, list[str]]:
    """Remove unmistakable control-plane lines while preserving narrative copy."""

    kept: list[str] = []
    removed: list[str] = []
    last_nonblank_key = ""
    for raw_line in re.sub(r"\r\n?", "\n", str(text or "")).splitlines():
        line = str(raw_line or "").strip()
        if not line:
            if kept and kept[-1] != "":
                kept.append("")
            continue
        protected_dialogue = parse_protected_dialogue_line(raw_line)
        if protected_dialogue is not None:
            # Source dialogue is immutable, even when its literal wording
            # resembles a control-plane phrase such as "二次修复".
            kept.append(protected_dialogue.line)
            continue
        if any(re.search(pattern, line, flags=re.I) for pattern in _CLEAR_DELIVERY_POLLUTION_PATTERNS):
            if line not in removed:
                removed.append(line)
            continue
        compact_line = _PUNCT_OR_SPACE_RE.sub("", line)
        if (
            last_nonblank_key
            and compact_line == last_nonblank_key
            and len(compact_line) >= 16
            and not _is_dialogue_line(line)
        ):
            if line not in removed:
                removed.append(line)
            continue
        kept.append(line)
        last_nonblank_key = compact_line
    while kept and not kept[-1]:
        kept.pop()
    return "\n".join(kept), removed


def _snippets(text: str, pattern: str, *, limit: int = 8) -> list[str]:
    results: list[str] = []
    for match in re.finditer(pattern, text, flags=re.I):
        start = max(match.start() - 14, 0)
        end = min(match.end() + 14, len(text))
        value = text[start:end].replace("\n", " ").strip()
        if value and value not in results:
            results.append(value)
        if len(results) >= limit:
            break
    return results


def _has_crime_tutorial_context(text: str, snippets: list[str]) -> bool:
    source = str(text or "")
    cue_pattern = _CRIME_TUTORIAL_CUE_PATTERN
    action_pattern = _CRIME_ACTION_PATTERN
    for snippet in snippets:
        if re.search(cue_pattern, snippet, flags=re.I):
            return True
    sentence_pattern = rf"(?:{cue_pattern})[^。！？!?\n]{{0,80}}(?:{action_pattern})|(?:{action_pattern})[^。！？!?\n]{{0,80}}(?:{cue_pattern})"
    return bool(re.search(sentence_pattern, source, flags=re.I))


_WEAK_OPENING_PREFIX_RE = re.compile(
    r"大家好|今天给大家|欢迎来到|以下是|最终稿如下|本文将|接下来让我们|"
    r"这部(?:电影|影片|剧)[^。！？!?\n]{0,24}(?:讲述|讲的是|主要讲)|"
    r"(?:影片|电影|故事)(?:一)?(?:开始|开头|发生在)"
)

_CONCRETE_OPENING_HOOK_RE = re.compile(
    r"刚[^。！？!?\n]{0,30}(?:就|却)|一[^。！？!?\n]{0,18}就|"
    r"没想到|突然|竟然|发现|看见|撞见|等她回来|孩子身边|"
    r"逼|威胁|逃命|追杀|被抓|被绑|出事|倒下|危险|危机|"
    r"反差|选择|真相|门口|房间|枪|刀|货|钱"
)


def _has_copywriting_opening_hook(line: str) -> bool:
    opening = str(line or "").strip()
    if not opening or _WEAK_OPENING_PREFIX_RE.search(opening):
        return False
    opening_sentence = re.split(r"[。！？!?\n]", opening, maxsplit=1)[0].strip() or opening
    length = _visible_len(opening_sentence)
    if length <= 38:
        return True
    return bool(length <= 96 and _CONCRETE_OPENING_HOOK_RE.search(opening_sentence))


def _issue(
    *,
    issue_type: str,
    category: str,
    severity: str,
    matches: list[str],
    suggestion: str,
    penalty: int,
) -> dict[str, Any]:
    return {
        "type": issue_type,
        "category": category,
        "severity": severity,
        "matches": list(matches or [])[:8],
        "suggestion": suggestion,
        "penalty": int(penalty or 0),
    }


def audit_copywriting_quality_floor(
    text: str,
    *,
    ignore_dialogue_lines: bool = True,
    strict_oral_line_lengths: bool = True,
) -> dict[str, Any]:
    """Return a deterministic floor audit for a final copywriting draft.

    This is intentionally conservative: it checks delivery/safety floor issues,
    not plot truth, evidence coverage, semantic increment, or similarity.
    """
    normalized = re.sub(r"\r\n?", "\n", str(text or "")).strip()
    raw_lines = [line.strip() for line in normalized.splitlines() if line.strip()]
    lines = [line for line in raw_lines if not (ignore_dialogue_lines and _is_dialogue_line(line))]
    audit_text = "\n".join(lines)
    score = 100
    issues: list[dict[str, Any]] = []

    filler_issue = _copywriting_filler_issue(audit_text)
    if filler_issue is not None:
        score -= int(filler_issue.get("penalty") or 0)
        issues.append(filler_issue)

    repetition_issue = _copywriting_repetition_issue(audit_text)
    if repetition_issue is not None:
        score -= int(repetition_issue.get("penalty") or 0)
        issues.append(repetition_issue)

    for rule in _RISK_RULES:
        hits = _snippets(audit_text, str(rule["pattern"]))
        if not hits:
            continue
        penalty = int(rule["penalty"])
        category = str(rule["category"])
        suggestion = str(rule["suggestion"])
        issue_type = "platform_risk"
        severity = "high" if penalty >= 12 else "medium"
        if category == "暴力血腥":
            severity = "medium"
        if category == "犯罪教程" and not _has_crime_tutorial_context(audit_text, hits):
            penalty = int(rule.get("narrative_penalty") or 5)
            category = "犯罪剧情安全提醒"
            suggestion = "确认只写剧情、动机和后果，不展开步骤、工具、路线或规避方法"
            issue_type = "platform_notice"
            severity = "medium"
        score -= penalty
        issues.append(
            _issue(
                issue_type=issue_type,
                category=category,
                severity=severity,
                matches=hits,
                suggestion=suggestion,
                penalty=penalty,
            )
        )

    for rule in _AI_TELL_RULES:
        hits = _snippets(audit_text, str(rule["pattern"]))
        if not hits:
            continue
        penalty = int(rule["penalty"])
        score -= penalty
        issues.append(
            _issue(
                issue_type="ai_or_delivery_tell",
                category=str(rule["category"]),
                severity="medium" if penalty >= 7 else "low",
                matches=hits,
                suggestion="删除过程话和套话，改成直接剧情口播或真人表达",
                penalty=penalty,
            )
        )

    for rule in _DELIVERY_RULES:
        hits = _snippets(audit_text, str(rule["pattern"]))
        if not hits:
            continue
        penalty = int(rule["penalty"])
        score -= penalty
        issues.append(
            _issue(
                issue_type="delivery_contract",
                category=str(rule["category"]),
                severity="high",
                matches=hits,
                suggestion=str(rule["suggestion"]),
                penalty=penalty,
            )
        )

    long_lines = [line for line in lines if _visible_len(line) > 42] if strict_oral_line_lengths else []
    if long_lines:
        penalty = min(12, 4 + len(long_lines))
        score -= penalty
        issues.append(
            _issue(
                issue_type="oral_rhythm",
                category="口播行过长",
                severity="medium",
                matches=long_lines[:8],
                suggestion="拆成自然停顿，避免整段墙式长段",
                penalty=penalty,
            )
        )

    dense_paragraphs = [line for line in lines if "。" in line and _visible_len(line) > 90] if strict_oral_line_lengths else []
    if dense_paragraphs:
        penalty = min(8, 3 + len(dense_paragraphs))
        score -= penalty
        issues.append(
            _issue(
                issue_type="oral_rhythm",
                category="段落过密",
                severity="medium",
                matches=dense_paragraphs[:5],
                suggestion="按口播节奏分行，避免整段长文本直接交付给配音",
                penalty=penalty,
            )
        )

    oral_fragment_report = audit_copywriting_oral_fragments(
        normalized,
        ignore_dialogue_lines=ignore_dialogue_lines,
    )
    if not oral_fragment_report["passed"]:
        penalty = min(12, 6 + len(oral_fragment_report["matches"]))
        score -= penalty
        issues.append(
            _issue(
                issue_type="oral_rhythm",
                category="单字短词碎片行",
                severity="medium",
                matches=oral_fragment_report["matches"],
                suggestion="把蹦字、蹦词和连续碎短行合并成带人物、动作与后果的完整自然口播句",
                penalty=penalty,
            )
        )

    score = max(0, min(100, int(score)))
    blocking_issue_types = {"platform_risk", "delivery_contract"}
    blocking = any(issue.get("severity") == "high" for issue in issues) or (
        score < 85 and any(issue.get("type") in blocking_issue_types for issue in issues)
    )
    return {
        "version": COPYWRITING_QUALITY_FLOOR_VERSION,
        "score": score,
        "blocking": bool(blocking),
        "line_count": len(raw_lines),
        "checked_line_count": len(lines),
        "char_count_no_space": _visible_len(normalized),
        "issues": issues,
        "unchecked": [
            "事实准确",
            "剧情完整",
            "人物关系",
            "证据覆盖",
            "真实对白来源",
            "相似度",
            "语义增量比例",
            "原片/对白比例",
        ],
    }


def format_copywriting_quality_floor_issue(report: dict[str, Any], *, blocking_label: str = "平台安全底线未通过") -> str:
    report = report if isinstance(report, dict) else {}
    issues = [item for item in (report.get("issues") or []) if isinstance(item, dict)]
    score = int(report.get("score") or 0)
    if not issues:
        return ""
    label = blocking_label if report.get("blocking") else "交付底线提醒"
    parts = []
    for item in issues[:4]:
        category = str(item.get("category") or "未知问题")
        suggestion = str(item.get("suggestion") or "").strip()
        parts.append(f"{category}：{suggestion}" if suggestion else category)
    return f"{label}：底线分 {score}/100；" + "；".join(parts)

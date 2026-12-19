# -*- coding: utf-8 -*-
"""Independent opening generation and validation for script workspace tasks."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from shuying_app.services.output_length_control import (
    build_output_length_contract,
    estimate_structured_json_reserve_tokens,
)


# A supplement opening is a cold open, not a miniature synopsis.  Both TV and
# movie openings use the completed body plus verified human-reference methods
# to choose a story-specific entry.  The reference templates change only the
# entry method.  Movie components share one approximately 190-225-character
# planning reference; it is deliberately not a post-generation rejection
# range.  TV keeps its independent legacy planning.
TV_OPENING_MIN_CHARS = 70
TV_OPENING_TARGET_CHARS = 140
TV_OPENING_MAX_CHARS = 240
MOVIE_OPENING_MIN_CHARS = 190
MOVIE_OPENING_TARGET_CHARS = 200
MOVIE_OPENING_MAX_CHARS = 225

# Compatibility aliases: callers that do not declare an opening type continue
# to receive the existing TV-opening safety envelope.
OPENING_MIN_CHARS = TV_OPENING_MIN_CHARS
OPENING_TARGET_CHARS = TV_OPENING_TARGET_CHARS
OPENING_MAX_CHARS = TV_OPENING_MAX_CHARS


@dataclass(frozen=True)
class OpeningContract:
    component: str
    label: str
    target_chars: int
    min_chars: int
    max_chars: int
    range_text: str
    task_kind: str


@dataclass(frozen=True)
class OpeningLengthPlan:
    """A source-aware writing reference, not a post-generation length gate."""

    min_chars: int
    target_chars: int
    max_chars: int
    basis: str


class OpeningValidationError(RuntimeError):
    """A recoverable opening-component validation failure.

    Component pipelines can catch this error, keep the already generated body,
    retain ``generated_text`` when the model returned a usable candidate, and
    present the audit result as a warning without turning the whole task into a
    failed delivery. ``code`` is deliberately stable for callers and tests;
    the human-readable message may become more specific over time.
    """

    recoverable = True

    def __init__(self, code: str, message: str, *, details=None, generated_text: Any = ""):
        self.code = str(code or "opening_validation_failed")
        self.details = dict(details or {})
        self.generated_text = str(generated_text or "").strip()
        super().__init__(str(message or "独立开头未通过校验。"))

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": str(self),
            "recoverable": True,
            "details": dict(self.details),
            "generated_text": self.generated_text,
        }


_OPENING_CONTRACTS = {
    ("wash", "tv"): OpeningContract(
        component="wash",
        label="爆款电视剧补开头",
        target_chars=TV_OPENING_TARGET_CHARS,
        min_chars=TV_OPENING_MIN_CHARS,
        max_chars=TV_OPENING_MAX_CHARS,
        range_text="按剧情、主题和正文承接动态规划",
        task_kind="wash_opening",
    ),
    ("selected", "tv"): OpeningContract(
        component="selected",
        label="精选电视剧补开头",
        target_chars=TV_OPENING_TARGET_CHARS,
        min_chars=TV_OPENING_MIN_CHARS,
        max_chars=TV_OPENING_MAX_CHARS,
        range_text="按剧情、主题和正文承接动态规划",
        task_kind="selected_opening",
    ),
    ("wash", "movie"): OpeningContract(
        component="wash",
        label="爆款电影补开头",
        target_chars=MOVIE_OPENING_TARGET_CHARS,
        min_chars=MOVIE_OPENING_MIN_CHARS,
        max_chars=MOVIE_OPENING_MAX_CHARS,
        range_text="约190-225字，按整部电影的核心冲突和正文承接动态规划",
        task_kind="wash_movie_opening",
    ),
    ("selected", "movie"): OpeningContract(
        component="selected",
        label="精选电影补开头",
        target_chars=MOVIE_OPENING_TARGET_CHARS,
        min_chars=MOVIE_OPENING_MIN_CHARS,
        max_chars=MOVIE_OPENING_MAX_CHARS,
        range_text="约190-225字，按整部电影的核心冲突和正文承接动态规划",
        task_kind="selected_movie_opening",
    ),
    ("merge", "movie"): OpeningContract(
        component="merge",
        label="二合一电影补开头",
        target_chars=MOVIE_OPENING_TARGET_CHARS,
        min_chars=MOVIE_OPENING_MIN_CHARS,
        max_chars=MOVIE_OPENING_MAX_CHARS,
        range_text="约190-225字，按整部电影的核心冲突和正文承接动态规划",
        task_kind="merge_movie_opening",
    ),
}

_CODE_FENCE_RE = re.compile(r"^```(?:text|txt|markdown)?\s*|\s*```$", flags=re.IGNORECASE)
_LABEL_RE = re.compile(r"^(?:#+\s*)?(?:开头|爆款开头|深度开头|电影补开头|电视剧补开头|补开头|独立开头|opening)\s*[：:]?\s*", re.I)
_STORY_INTRO_LABEL_RE = re.compile(r"^(?:#+\s*)?(?:故事引入|起讲承接语|承接语|故事承接|正文引入)\s*[：:]?\s*", re.I)
_SENTENCE_RE = re.compile(r"[^。！？!?]+[。！？!?]?", re.S)
_OPENING_RISK_TERMS: tuple[str, ...] = ()
_ANCHOR_STOP_FRAGMENTS = {
    "一个",
    "前一",
    "一秒",
    "下一",
    "问题",
    "到底",
    "还是",
    "大家",
    "我是",
    "接下",
    "我们",
    "深度",
    "分析",
    "背后",
    "这个",
    "这场",
    "时候",
    "什么",
}
_OPENING_INTERNAL_PHRASES = (
    "自动检索到的剧情资料",
    "本次未取得外部剧情资料",
    "软件自动剧情研究",
    "独立剧情证据",
    "叙事框架卡",
    "软件内部统计块",
    "识别结果显示",
    "证据显示",
)
_OPENING_OBVIOUS_INTERNAL_PHRASES = tuple(
    phrase for phrase in _OPENING_INTERNAL_PHRASES if phrase != "证据显示"
)
_INTERNAL_SOURCE_LABEL_RE = re.compile(
    r"^【(?:自动检索到的剧情资料|本次未取得外部剧情资料|独立剧情证据|叙事框架卡|"
    r"软件内部统计块|剧情资料|系统说明|模型提示|审计结果)[^】]*】$"
)
_THEME_SIGNAL_RE = re.compile(
    r"(?:不是.{0,45}而是|真正.{0,18}(?:是|在于|被)|说到底|讲的(?:从来)?不是|"
    r"意味着|付出的?代价|最后的代价|选择.{0,18}代价|欲望.{0,18}代价|"
    r"权力.{0,18}(?:信任|信用|代价)|信任.{0,18}(?:失去|透支|代价))"
)
_GENERIC_THEME_RE = re.compile(r"^(?:人性复杂|命运无常|善有善报恶有恶报|一切都是命运|爱能战胜一切)[。！？!?]?$" )
_OPENING_PROCESS_EXPRESSION_RE = re.compile(
    r"(?:^|[\n。！？!?；;])\s*(?:"
    r"首先|其次|"
    r"最后(?=\s*(?:[，,、：:]|我们|再|要|需要|来看|说|总结))|"
    r"综上(?:所述)?|本文(?:将|主要|讨论|介绍)|本片主要讲述|以下是|开头如下|标题\s*[：:]"
    r")",
    re.I,
)
_OPENING_META_INTRO_RE = re.compile(
    r"^(?:大家好|我是(?:你们的)?|今天(?:我)?(?:来|给大家)|欢迎来到|接下来(?:让我们)?|"
    r"问题来了|我们(?:今天)?(?:来)?(?:聊|看|分析)|这期视频(?:我们)?(?:来)?(?:聊|看|分析)|"
    r"画面一开始|镜头一开始|画面一转|镜头给到)",
    re.I,
)
_OPENING_GENERIC_ONLY_RE = re.compile(
    r"^(?:人性(?:真的)?(?:很|太)?复杂|命运(?:总是)?无常|善有善报恶有恶报|"
    r"一切(?:都)?是命运|爱能战胜一切|这是一个关于(?:人性|命运|爱|正义)的故事|"
    r"这部(?:电影|影片|作品)(?:告诉|提醒)我们.{0,24})[。！？!?]*$"
)
_MANUAL_SUSPENSE_ANSWER_LEAK_RE = re.compile(
    r"(?:"
    r"(?:既然|当|原来|其实|事实上|结果(?:是)?|最终|最后|后来).{0,60}"
    r"(?:"
    r"(?:真相|答案|凶手|主谋|幕后(?:黑手|主使)?|真实身份|死因|结局).{0,8}(?:是|就是)"
    r"|安排.{0,10}(?:顶罪|替罪)|伪造|买通|串通|陷害|认罪|自首|逃走|牺牲|死亡|被捕|入狱|揭开|发现|证明|证实"
    r")"
    r".{0,18}(?:[，,；;]|(?:之后|以后|后)(?:[，,；;]|$))"
    r"|(?:已经|早已).{0,18}"
    r"(?:安排.{0,10}(?:顶罪|替罪)|伪造|买通|串通|陷害|认罪|自首|逃走|牺牲|死亡|被捕|入狱|揭开|发现|证明|证实)"
    r".{0,18}(?:[，,；;]|(?:之后|以后|后)(?:[，,；;]|$))"
    r")"
)
_SCENE_ANCHOR_STOP_FRAGMENTS = _ANCHOR_STOP_FRAGMENTS | {
    "他们",
    "自己",
    "已经",
    "开始",
    "故事",
    "事情",
    "人物",
    "选择",
    "现场",
    "第一",
    "这一",
    "那一",
    "真正",
}
_FULL_SOURCE_GROUNDING_STOP_FRAGMENTS = _SCENE_ANCHOR_STOP_FRAGMENTS | {
    "电影",
    "影片",
    "故事",
    "人物",
    "结果",
    "最后",
    "后来",
    "已经",
    "没有",
    "一个人",
    "这件事",
    "这一切",
    "为什么",
    "谁能想到",
}


def _component_value(component: Any) -> str:
    value = getattr(component, "value", component)
    return str(value or "").strip().lower()


def _resolve_benchmark_method_context(context, stage="opening") -> str:
    """Resolve the authoritative method-card context without fallback.

    Callers may explicitly override the bundled analysis library, including
    with an empty string. When neither supported key is present, the bundled
    nine-item library is loaded and strictly validated. Missing or corrupt
    resources therefore fail this generation request directly; they are never
    replaced, regenerated or silently ignored.
    """

    values = dict(context or {})
    for key in ("benchmark_method_context", "benchmarkMethodContext"):
        if key in values:
            return str(values.get(key) or "").strip()

    from shuying_app.features.builtin_analysis_library import (
        build_builtin_analysis_method_instruction,
    )

    return build_builtin_analysis_method_instruction(stage)


def _resolve_tv_benchmark_method_context(context) -> str:
    """Return method-only opening guidance, including stage-scoped examples."""

    values = dict(context or {})
    for key in ("benchmark_method_context", "benchmarkMethodContext"):
        if key in values:
            return str(values.get(key) or "").strip()

    from shuying_app.features.builtin_analysis_library import (
        build_builtin_analysis_method_instruction,
    )

    return build_builtin_analysis_method_instruction("opening")


def resolve_opening_type(context=None, opening_type: Any = "") -> str:
    context = dict(context or {})
    value = str(
        opening_type
        or context.get("opening_type")
        or context.get("openingType")
        or ""
    ).strip().lower()
    if value in {"movie", "film", "电影"}:
        return "movie"
    movie_flag = context.get("movie_opening")
    if movie_flag is None:
        movie_flag = context.get("movieOpening")
    if isinstance(movie_flag, bool) and movie_flag:
        return "movie"
    if str(movie_flag or "").strip().lower() in {"1", "true", "yes", "on", "checked"}:
        return "movie"
    return "tv"


def get_opening_contract(component: Any = "wash", opening_type: Any = "tv") -> OpeningContract:
    component_key = _component_value(component) or "wash"
    type_key = resolve_opening_type(opening_type=opening_type)
    key = (component_key, type_key)
    try:
        return _OPENING_CONTRACTS[key]
    except KeyError as error:
        raise ValueError(f"unsupported opening contract: {component_key}/{type_key}") from error


def _is_internal_source_line(line: str) -> bool:
    value = str(line or "").strip()
    if not value:
        return False
    if _INTERNAL_SOURCE_LABEL_RE.match(value):
        return True
    if value.startswith(("<<<SHUYING_", "<metrics", "</metrics", "[增量", "[系统")):
        return True
    return any(phrase in value for phrase in _OPENING_INTERNAL_PHRASES)


def clean_opening_source_text(source_text) -> str:
    """Remove control-plane labels before any line can become spoken copy."""

    lines = []
    for raw_line in str(source_text or "").splitlines():
        line = str(raw_line or "").strip()
        if not line or _is_internal_source_line(line):
            continue
        if re.search(r"(?:仍须完成一次生成|事实来源只能是用户原稿|不得自行补全人物)", line):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def _context_int(context, *keys) -> int:
    for key in keys:
        try:
            value = int((context or {}).get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return value
    return 0


def resolve_opening_length_plan(source_text, component="wash", context=None) -> OpeningLengthPlan:
    """Plan a compact cold-open budget without expanding into a synopsis."""

    context = dict(context or {})
    opening_type = resolve_opening_type(context)
    contract = get_opening_contract(component, opening_type)
    explicit_target = _context_int(
        context,
        "opening_target_chars",
        "openingTargetChars",
    )
    source = str(source_text or "").strip()
    source_chars = count_opening_chars(source)
    source_lines = len([line for line in source.splitlines() if line.strip()])
    body_chars = count_opening_chars(context.get("body_text") or context.get("bodyText") or "")
    role_count = len(
        {
            role
            for role in (_dialogue_role_from_line(line) for line in source.splitlines())
            if role
        }
    )
    complexity_terms = len(
        re.findall(
            r"(?:但是|然而|直到|原来|没想到|与此同时|因为|所以|为了|结果|代价|真相|背叛|误会|选择)",
            source,
        )
    )

    if explicit_target:
        target = explicit_target
        basis = "用户指定的开头目标"
    elif opening_type == "movie":
        # All three movie components share one approximate planning band.
        # Complexity may move the preferred point around 190-225, but must
        # never turn a long movie into a miniature synopsis.
        target = MOVIE_OPENING_TARGET_CHARS
        if source_chars >= 3200:
            target += 5
        if source_chars >= 7000:
            target += 5
        if source_lines >= 80:
            target += 5
        if role_count >= 3:
            target += 5
        if complexity_terms >= 10:
            target += 5
        if body_chars >= 2500:
            target += 5
        basis = "以约190-225字为参考，按整部电影的核心冲突和信息密度动态计算"
    else:
        target = 115 if _component_value(component) == "wash" else 130
        if source_chars >= 3200:
            target += 15
        if source_chars >= 7000:
            target += 15
        if source_lines >= 80:
            target += 10
        if role_count >= 3:
            target += 10
        if complexity_terms >= 10:
            target += 10
        if body_chars >= 2500:
            target += 10
        basis = "按冷开信息密度和正文首个证据点动态计算"

    if opening_type == "movie":
        target = max(contract.min_chars, min(target, contract.max_chars))
        return OpeningLengthPlan(
            min_chars=contract.min_chars,
            target_chars=target,
            max_chars=contract.max_chars,
            basis=basis,
        )

    target = max(contract.min_chars + 25, min(target, contract.max_chars - 35))
    lower_span = 45 if target < 150 else 55
    upper_span = 55 if target < 150 else 65
    return OpeningLengthPlan(
        min_chars=max(contract.min_chars, target - lower_span),
        target_chars=target,
        max_chars=min(contract.max_chars, target + upper_span),
        basis=basis,
    )


def build_opening_output_plan(
    length_plan: OpeningLengthPlan,
    *,
    context: dict[str, Any] | None = None,
    task_kind: str,
    model: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build a schema and length contract from this opening's live plan."""

    context = dict(context or {})
    try:
        from shuying_app.features.opening_strategy_memory import (
            AUTO_OPENING_STRATEGY_NAMES,
            STRATEGY_NAMES,
        )

        style_names = [*AUTO_OPENING_STRATEGY_NAMES, *STRATEGY_NAMES]
    except Exception:
        style_names = []
    style_names.append(str(context.get("opening_style") or "").strip())
    style_chars = max([len(item) for item in style_names if item] or [1])
    opening_chars = max(int(length_plan.max_chars or 0), 1)
    response_format = {
        "type": "json_schema",
        "json_schema": {
            "name": "script_workspace_opening",
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["selected_style", "opening_text"],
                "properties": {
                    "selected_style": {"type": "string", "maxLength": style_chars},
                    # Opening length is guidance/telemetry only.  A schema
                    # maxLength would make a natural longer opening invalid
                    # at the provider boundary, which is a software-imposed
                    # hard limit unrelated to content quality.
                    "opening_text": {"type": "string"},
                },
            },
        },
    }
    output_chars = opening_chars + style_chars
    reserve = estimate_structured_json_reserve_tokens(response_format, model=model)
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=max(int(length_plan.min_chars or 0), 1) + style_chars,
        max_chars=output_chars,
        task_kind=task_kind,
        source="script_workspace_opening_json",
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        structured_json=True,
        structured_json_reserve_tokens=reserve,
    )
    return response_format, (contract.to_dict() if contract else {})


def count_opening_chars(text) -> int:
    return len(re.sub(r"\s+", "", str(text or "")))


def _title_key(text) -> str:
    return re.sub(r"\s+", "", str(text or "").strip().strip("《》"))


def _compact_text(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def clean_opening_text(text) -> str:
    clean = str(text or "").strip().lstrip("\ufeff")
    clean = _CODE_FENCE_RE.sub("", clean).strip()
    clean = clean.replace("**", "").replace("__", "").replace("`", "").strip()
    clean = _LABEL_RE.sub("", clean, count=1).strip()
    lines = []
    for raw_line in clean.splitlines():
        line = str(raw_line or "").strip()
        if not line:
            continue
        line = re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s*", "", line).strip()
        line = _LABEL_RE.sub("", line, count=1).strip()
        if line:
            lines.append(line)
    clean = "\n".join(lines).strip()
    # Keep the model's natural sentence and pause layout.  The opening writer
    # already receives a spoken-delivery instruction; forcing every response
    # through a 42/52-character cutter creates a house formula and can split a
    # sentence at an arbitrary character.
    return clean


def parse_opening_response(text) -> dict[str, str]:
    """Strictly parse the single-call JSON contract without text fallback."""

    raw = str(text or "").strip().lstrip("\ufeff")
    if not raw:
        raise RuntimeError("独立开头模型响应为空，必须返回包含 opening_text 的严格 JSON。")
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError, json.JSONDecodeError) as error:
        raise RuntimeError("独立开头模型响应不是有效 JSON，禁止把原始文本当作开头交付。") from error
    if not isinstance(payload, dict):
        raise RuntimeError("独立开头模型响应必须是 JSON 对象。")
    if "opening_text" not in payload:
        raise RuntimeError("独立开头模型响应缺少 opening_text 字段。")
    opening_text = clean_opening_text(payload.get("opening_text"))
    if not opening_text:
        raise RuntimeError("独立开头模型响应的 opening_text 为空。")
    return {
        "opening_text": opening_text,
        "selected_style": str(
            payload.get("selected_style") or payload.get("selectedStyle") or ""
        ).strip(),
        "theme_statement": clean_story_intro_text(payload.get("theme_statement") or payload.get("theme") or ""),
        "body_bridge": clean_story_intro_text(payload.get("body_bridge") or payload.get("bridge") or ""),
    }


def clean_story_intro_text(text) -> str:
    clean = str(text or "").strip().lstrip("\ufeff")
    clean = _CODE_FENCE_RE.sub("", clean).strip()
    clean = clean.replace("**", "").replace("__", "").replace("`", "").strip()
    clean = _STORY_INTRO_LABEL_RE.sub("", clean, count=1).strip()
    if not clean:
        return ""
    lines = []
    for raw_line in clean.splitlines():
        line = str(raw_line or "").strip()
        if not line:
            continue
        line = re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s*", "", line).strip()
        line = _STORY_INTRO_LABEL_RE.sub("", line, count=1).strip()
        if line:
            lines.append(line)
    clean = " ".join(lines).strip()
    if not clean:
        return ""
    if re.search(r"(大家好|我是|接下来让我们|深度分析|好了今天就聊到这里)", clean):
        return ""
    sentence = next((match.group(0).strip() for match in _SENTENCE_RE.finditer(clean) if match.group(0).strip()), "")
    sentence = sentence or clean
    sentence = re.sub(r"\s+", "", sentence).strip("，,；;：: ")
    if not sentence:
        return ""
    if not re.search(r"[。！？!?]$", sentence):
        sentence += "。"
    return sentence


_BRACKET_DIALOGUE_RE = re.compile(
    r"^(?:\[([^\]\r\n]{1,24})\]|【([^】\r\n]{1,24})】)\s*(\S.*)$"
)
_ROLE_COLON_DIALOGUE_RE = re.compile(
    r"^([^：:\r\n]{1,24})\s*[：:]\s*(\S.*)$"
)
_SPEECH_ATTRIBUTION_RE = re.compile(
    r"(?:^|[，,。！？!?；;\s])"
    r"([\u4e00-\u9fffA-Za-z0-9·（）()]{1,24}?)"
    r"(?:低声|大声|平静地?|冷冷地?|突然|终于|急忙|转身|当场)?"
    r"(?:回答|反问|说道|问道|喊道|说|问|喊|答|开口(?:说|问)?)"
    r"(?:了(?:一)?(?:句|声)|了一下)?\s*[，,:：]?\s*"
)
_DIALOGUE_QUOTE_PAIRS = (("“", "”"), ("「", "」"), ("『", "』"), ('"', '"'))
_NON_ROLE_COLON_TOKENS = (
    "主题",
    "时间",
    "地点",
    "评分",
    "年份",
    "国家",
    "导演",
    "演员",
    "人物",
    "身份",
    "关系",
    "场景",
    "旁白",
    "字幕",
    "解说",
    "镜头",
    "画面",
    "正文",
    "原稿",
    "资料",
    "证据",
    "系统",
    "提示",
    "标签",
    "标题",
    "片名",
    "章节",
    "段落",
    "备注",
    "说明",
    "来源",
    "链接",
    "网址",
    "字数",
    "风格",
    "类型",
    "模式",
    "状态",
    "核心",
    "冲突",
    "观点",
    "悬念",
    "背景",
    "总结",
    "风险",
    "目标",
    "动机",
    "后果",
    "情绪",
    "基调",
    "规则",
    "版本",
    "作者",
    "账号",
    "豆瓣",
    "音效",
    "动作",
    "转场",
    "环境",
    "特写",
    "问",
    "答",
    "问题",
    "真相",
    "答案",
    "原因",
    "结果",
    "关键",
    "重点",
    "故事",
    "电影",
    "影片",
    "作品",
    "开头",
    "结尾",
    "选择",
    "代价",
    "讽刺",
    "可怕",
    "奇怪",
    "没想到",
    "谁能想到",
    "为什么",
    "换句话",
)
_NON_SPEAKER_ROLE_LABELS = {"bgm", "vo", "os", "sfx", "v.o", "o.s"}
_ROLE_ASIDE_RE = re.compile(r"(?:（[^）\r\n]{1,16}）|\([^()\r\n]{1,16}\))$")
_DIALOGUE_LANGUAGE_SIGNAL_RE = re.compile(
    r"(?:我|你|您|咱|他|她|别|不要|快|走|来|去|听|看|等|停|告诉|知道|明白|相信|"
    r"想|要|能|会|敢|让|给|为什么|怎么|谁|什么|吗|呢|吧|啊|呀)"
)


def _normalize_dialogue_role(value) -> str:
    role = re.sub(r"\s+", "", str(value or ""))
    while role and _ROLE_ASIDE_RE.search(role):
        role = _ROLE_ASIDE_RE.sub("", role).strip()
    return role


def _looks_like_dialogue_role(value) -> bool:
    role = _normalize_dialogue_role(value)
    if not role or len(role) > 12:
        return False
    if role.casefold() in _NON_SPEAKER_ROLE_LABELS:
        return False
    if role.isdigit() or not re.fullmatch(r"[\u4e00-\u9fffA-Za-z·][\u4e00-\u9fffA-Za-z0-9·]{0,11}", role):
        return False
    return not any(token in role for token in _NON_ROLE_COLON_TOKENS)


def _extract_paired_dialogue_quote(value) -> tuple[str, str]:
    text = str(value or "").strip()
    for opening_quote, closing_quote in _DIALOGUE_QUOTE_PAIRS:
        if not text.startswith(opening_quote):
            continue
        closing_index = text.find(closing_quote, len(opening_quote))
        if closing_index <= len(opening_quote):
            return "", text
        spoken = text[len(opening_quote) : closing_index]
        tail = text[closing_index + len(closing_quote) :].strip()
        return spoken, tail
    return "", text


def _quoted_spoken_key(spoken, tail="") -> str:
    value = re.sub(r"\s+", "", str(spoken or "").strip())
    outside = re.sub(r"\s+", "", str(tail or "").strip())
    if outside and re.fullmatch(r"[。！？!?]", outside) and not value.endswith(outside):
        value += outside
    return value


def _looks_like_colon_dialogue_spoken(value) -> bool:
    spoken = str(value or "").strip()
    quoted, _tail = _extract_paired_dialogue_quote(spoken)
    if quoted:
        return True
    compact = re.sub(r"\s+", "", spoken)
    return bool(
        re.search(r"[。.!！?？…]$", compact)
        or _DIALOGUE_LANGUAGE_SIGNAL_RE.search(compact)
    )


def _normalize_dialogue_spoken(value) -> str:
    spoken = re.sub(r"\s+", "", str(value or "").strip())
    quoted, tail = _extract_paired_dialogue_quote(spoken)
    if quoted and (not tail or re.fullmatch(r"[。！？!?]", tail)):
        spoken = _quoted_spoken_key(quoted, tail)
    return spoken


def _parse_dialogue_line(line) -> tuple[str, str]:
    value = str(line or "").strip()
    bracket_match = _BRACKET_DIALOGUE_RE.match(value)
    if bracket_match:
        role = _normalize_dialogue_role(
            bracket_match.group(1) or bracket_match.group(2) or ""
        )
        if _looks_like_dialogue_role(role):
            return role, _normalize_dialogue_spoken(bracket_match.group(3))

    speech_match = _SPEECH_ATTRIBUTION_RE.search(value)
    if speech_match and _looks_like_dialogue_role(speech_match.group(1)):
        quoted, tail = _extract_paired_dialogue_quote(value[speech_match.end() :])
        if quoted:
            return _normalize_dialogue_role(speech_match.group(1)), _quoted_spoken_key(quoted, tail)

    colon_match = _ROLE_COLON_DIALOGUE_RE.match(value)
    if (
        colon_match
        and _looks_like_dialogue_role(colon_match.group(1))
        and _looks_like_colon_dialogue_spoken(colon_match.group(2))
    ):
        quoted, tail = _extract_paired_dialogue_quote(colon_match.group(2))
        spoken = (
            _quoted_spoken_key(quoted, tail)
            if quoted
            else _normalize_dialogue_spoken(colon_match.group(2))
        )
        return _normalize_dialogue_role(colon_match.group(1)), spoken
    return "", ""


def _is_opening_dialogue_line(line) -> bool:
    value = str(line or "").strip()
    role, spoken = _parse_dialogue_line(value)
    if role and spoken:
        return True
    speech_prefix = _SPEECH_ATTRIBUTION_RE.search(value)
    if speech_prefix and value[speech_prefix.end() :].lstrip().startswith(
        tuple(opening_quote for opening_quote, _closing_quote in _DIALOGUE_QUOTE_PAIRS)
    ):
        return True
    # An unlabelled direct quotation is still dialogue for the style gate. It
    # is intentionally not assigned a role key, so even a manual dialogue
    # opening cannot pass source verification without an identifiable speaker.
    quoted, tail = _extract_paired_dialogue_quote(value)
    if not quoted:
        return value.startswith(
            tuple(opening_quote for opening_quote, _closing_quote in _DIALOGUE_QUOTE_PAIRS)
        ) and len(value) >= 4
    # A complete leading quotation is treated as dialogue. If narration follows
    # the quote, require sentence punctuation inside it; this keeps concept
    # leads such as “真相”到底是什么 out of the dialogue gate.
    return bool(
        not tail
        or re.fullmatch(r"[。！？!?]", tail)
        or re.search(r"[。！？!?…]$", re.sub(r"\s+", "", quoted))
        or _DIALOGUE_LANGUAGE_SIGNAL_RE.search(re.sub(r"\s+", "", quoted))
    )


def _dialogue_role_from_line(line) -> str:
    # Planning and scene anchors intentionally keep the original strict
    # structured-role contract. Broader quote/colon detection belongs to the
    # delivery gate and must not let metadata labels inflate role counts.
    match = _BRACKET_DIALOGUE_RE.match(str(line or "").strip())
    if not match:
        return ""
    role = _normalize_dialogue_role(match.group(1) or match.group(2) or "")
    return role if _looks_like_dialogue_role(role) else ""


def _dialogue_line_key(line) -> str:
    role, spoken = _parse_dialogue_line(line)
    return f"[{role}]{spoken}" if role and spoken else ""


def _dialogue_line_has_trailing_narration(line) -> bool:
    value = str(line or "").strip()
    quote_input = ""

    speech_match = _SPEECH_ATTRIBUTION_RE.search(value)
    if speech_match and _looks_like_dialogue_role(speech_match.group(1)):
        quote_input = value[speech_match.end() :]
    else:
        colon_match = _ROLE_COLON_DIALOGUE_RE.match(value)
        if colon_match and _looks_like_dialogue_role(colon_match.group(1)):
            quote_input = colon_match.group(2)
        else:
            bracket_match = _BRACKET_DIALOGUE_RE.match(value)
            if bracket_match:
                quote_input = bracket_match.group(3)

    quoted, tail = _extract_paired_dialogue_quote(quote_input)
    if not quoted:
        return False
    return bool(re.sub(r"^[\s。！？!?，,；;：:]+", "", tail))


def _opening_dialogue_block_is_contiguous(text) -> bool:
    dialogue_started = False
    dialogue_closed = False
    prefix_narration_seen = False
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "").strip()
        if not line:
            if dialogue_started:
                dialogue_closed = True
            continue
        if _is_opening_dialogue_line(line):
            if dialogue_closed or (not dialogue_started and prefix_narration_seen):
                return False
            dialogue_started = True
            continue
        if dialogue_started:
            dialogue_closed = True
        else:
            prefix_narration_seen = True
    return True


def _dialogue_opening_selected(context=None) -> bool:
    context = dict(context or {})
    style = str(
        context.get("opening_style")
        or context.get("openingStyle")
        or ""
    ).strip()
    try:
        from shuying_app.features.opening_strategy_memory import (
            normalize_opening_style_name,
        )

        style = normalize_opening_style_name(style)
    except Exception:
        pass
    return style == "对白开头"


def _manual_movie_suspense_selected(context=None) -> bool:
    context = dict(context or {})
    if resolve_opening_type(context) != "movie":
        return False
    style = str(
        context.get("opening_style")
        or context.get("openingStyle")
        or ""
    ).strip()
    try:
        from shuying_app.features.opening_strategy_memory import (
            normalize_opening_style_name,
        )

        style = normalize_opening_style_name(style)
    except Exception:
        pass
    return style == "悬念式"


def _manual_movie_suspense_structure_issue(opening_text, context=None) -> dict[str, Any]:
    """Return details when a manual movie suspense hook starts answering itself."""

    context = dict(context or {})
    if not _manual_movie_suspense_selected(context):
        return {}

    from shuying_app.features.script_workspace.opening_presenter import (
        clean_presenter_name,
    )

    presenter = clean_presenter_name(
        context.get("presenter_name")
        or context.get("presenter_profile")
        or ""
    )
    presenter_pattern = None
    if presenter:
        presenter_pattern = re.compile(
            rf"^(?:大家好\s*[，,、：:]?\s*)?我是\s*{re.escape(presenter)}(?:[，,。！？!?]|$)"
        )

    hook_sentences: list[str] = []
    for sentence in _opening_sentence_units(clean_opening_text(opening_text)):
        compact = re.sub(r"\s+", "", sentence).strip()
        if presenter_pattern and presenter_pattern.match(compact):
            continue
        hook_sentences.append(sentence)

    question_sentences = [
        sentence
        for sentence in hook_sentences
        if re.search(r"[？?]\s*$", sentence)
    ]
    statement_sentences = [
        sentence
        for sentence in hook_sentences
        if sentence not in question_sentences
    ]
    answer_leak_sentences = [
        sentence
        for sentence in question_sentences
        if _MANUAL_SUSPENSE_ANSWER_LEAK_RE.search(
            re.sub(r"\s+", "", sentence).strip("。！？!?；;，,：:")
        )
    ]
    question_count = len(question_sentences)
    if 2 <= question_count <= 4 and not statement_sentences and not answer_leak_sentences:
        return {}
    return {
        "question_count": question_count,
        "statement_count": len(statement_sentences),
        "answer_leak_count": len(answer_leak_sentences),
        "required_question_min": 2,
        "required_question_max": 4,
        "statement_examples": statement_sentences[:2],
        "answer_leak_examples": answer_leak_sentences[:2],
    }


def _opening_dialogue_lines(text) -> list[str]:
    return [
        line.strip()
        for line in str(text or "").splitlines()
        if _is_opening_dialogue_line(line)
    ]


def _dialogue_sequence_is_grounded(dialogue_lines, source_text) -> bool:
    expected = [_dialogue_line_key(line) for line in dialogue_lines]
    if not expected or any(not item for item in expected):
        return False
    if any(_dialogue_line_has_trailing_narration(line) for line in dialogue_lines[:-1]):
        return False
    groups: list[list[str]] = []
    current: list[str] = []
    for raw_line in str(source_text or "").splitlines():
        key = _dialogue_line_key(raw_line)
        if key:
            current.append(key)
            if _dialogue_line_has_trailing_narration(raw_line):
                groups.append(current)
                current = []
            continue
        if current:
            groups.append(current)
            current = []
    if current:
        groups.append(current)
    return any(
        group[index : index + len(expected)] == expected
        for group in groups
        for index in range(0, len(group) - len(expected) + 1)
    )


def strip_opening_dialogue_lines(text) -> tuple[str, list[str]]:
    """Remove structured role dialogue while preserving spoken commentary."""

    kept: list[str] = []
    removed: list[str] = []
    for raw_line in str(text or "").splitlines():
        line = str(raw_line or "").strip()
        if not line:
            continue
        if _is_opening_dialogue_line(line):
            removed.append(line)
        else:
            kept.append(line)
    return "\n".join(kept).strip(), removed


def _source_initial_scene_excerpt(source_text, max_lines=8, char_limit=260) -> str:
    lines = []
    chars = 0
    metadata_pattern = re.compile(r"^\s*(?:电影名|片名|署名|作者|标题|原稿|文案|修改前|修改后|文件名)\s*[:：]", re.I)
    for raw_line in clean_opening_source_text(source_text).splitlines():
        line = str(raw_line or "").strip()
        if not line or metadata_pattern.match(line) or _is_internal_source_line(line):
            continue
        lines.append(line)
        chars += len(_compact_text(line))
        if len(lines) >= max_lines or chars >= char_limit:
            break
    return "\n".join(lines).strip()


def _source_anchor_fragments(source_text) -> list[str]:
    anchor = _source_initial_scene_excerpt(source_text)
    compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", anchor)
    fragments = []
    for size in (4, 3, 2):
        for index in range(0, max(len(compact) - size + 1, 0)):
            fragment = compact[index : index + size]
            if fragment in _ANCHOR_STOP_FRAGMENTS:
                continue
            if any(token in fragment for token in ("台词", "对白", "原稿")):
                continue
            if fragment not in fragments:
                fragments.append(fragment)
        if len(fragments) >= 18:
            break
    return fragments[:24]


def _scene_anchor_fragments(source_text, *, size: int) -> list[str]:
    """Return stable in-line scene fragments without crossing line boundaries."""

    fragments = []
    for raw_line in _source_initial_scene_excerpt(source_text).splitlines():
        line = re.sub(r"^\[[^\]\r\n]{1,24}\]\s*", "", str(raw_line or "").strip())
        compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", line)
        for index in range(0, max(len(compact) - size + 1, 0)):
            fragment = compact[index : index + size]
            if fragment in _SCENE_ANCHOR_STOP_FRAGMENTS:
                continue
            if any(token in fragment for token in ("台词", "对白", "原稿", "正文")):
                continue
            if fragment not in fragments:
                fragments.append(fragment)
    return fragments


def _scene_role_anchors(source_text) -> list[str]:
    scene = _source_initial_scene_excerpt(source_text)
    anchors = []
    for raw_line in scene.splitlines():
        role = _dialogue_role_from_line(raw_line)
        if role:
            for candidate in (role, role[-2:] if len(role) >= 3 else ""):
                if len(candidate) >= 2 and candidate not in anchors:
                    anchors.append(candidate)
        for candidate in re.findall(r"(?:小|老|阿)[\u4e00-\u9fff]", str(raw_line or "")):
            if candidate not in anchors:
                anchors.append(candidate)
    return anchors


def _full_source_role_anchors(source_text) -> list[str]:
    anchors = []
    for raw_line in clean_opening_source_text(source_text).splitlines():
        role = _dialogue_role_from_line(raw_line)
        if not role:
            continue
        for candidate in (role, role[-2:] if len(role) >= 3 else ""):
            if len(candidate) >= 2 and candidate not in anchors:
                anchors.append(candidate)
    return anchors


def opening_sentence_has_full_source_anchor(sentence_text, source_text) -> bool:
    """Ground a movie hook anywhere in the supplied full-film evidence."""

    sentence = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(sentence_text or ""))
    source = re.sub(
        r"[^\u4e00-\u9fffA-Za-z0-9]",
        "",
        clean_opening_source_text(source_text),
    )
    if not sentence or not source:
        return False
    role_hit = any(anchor in sentence for anchor in _full_source_role_anchors(source_text))
    hits: dict[int, set[str]] = {4: set(), 3: set(), 2: set()}
    for size in (4, 3, 2):
        for index in range(0, max(len(sentence) - size + 1, 0)):
            fragment = sentence[index : index + size]
            if fragment in _FULL_SOURCE_GROUNDING_STOP_FRAGMENTS:
                continue
            if any(token in fragment for token in ("台词", "对白", "原稿", "正文")):
                continue
            if fragment in source:
                hits[size].add(fragment)
    return bool(
        hits[4]
        or len(hits[3]) >= 2
        or (role_hit and (hits[3] or hits[2]))
        or len(hits[2]) >= 3
    )


def opening_tail_has_body_scene_anchor(tail_text, body_text) -> bool:
    """Accept faithful paraphrases while still requiring a concrete first-scene anchor."""

    tail_compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(tail_text or ""))
    if not tail_compact:
        return False
    if any(anchor in tail_compact for anchor in _scene_role_anchors(body_text)):
        return True
    if any(fragment in tail_compact for fragment in _scene_anchor_fragments(body_text, size=4)):
        return True
    if any(fragment in tail_compact for fragment in _scene_anchor_fragments(body_text, size=3)):
        return True
    shared_short = {
        fragment
        for fragment in _scene_anchor_fragments(body_text, size=2)
        if fragment in tail_compact
    }
    return len(shared_short) >= 2


def get_opening_process_expression(text) -> str:
    match = _OPENING_PROCESS_EXPRESSION_RE.search(str(text or ""))
    return str(match.group(0) or "").strip("\n。！？!?；; ") if match else ""


def get_opening_source_grounding_issue(opening_text, source_text, context=None) -> str:
    opening = clean_opening_text(opening_text)
    if not opening or not str(source_text or "").strip():
        return ""
    opening_compact = _compact_text(opening)
    source_compact = _compact_text(clean_opening_source_text(source_text))
    missing_terms = [
        term
        for term in _OPENING_RISK_TERMS
        if term in opening_compact and term not in source_compact
    ]
    if missing_terms:
        return "开头出现原稿未提供的信息：" + "、".join(missing_terms[:4])

    # Exact calendar/time claims are high-risk in a cold open.  They are only
    # allowed when the same value exists in the supplied evidence.
    exact_time_claims = re.findall(
        r"[一二三四五六七八九零〇]{4}年|\d{4}年|\d{1,2}月\d{1,2}[日号]|(?:凌晨|早上|上午|中午|下午|晚上)\d{1,2}点",
        opening,
    )
    unsupported_time_claims = [claim for claim in exact_time_claims if _compact_text(claim) not in source_compact]
    if unsupported_time_claims:
        return "开头使用了证据里没有的精确时间：" + "、".join(unsupported_time_claims[:3])

    # Ground the opening as a whole.  Reference openings may begin with a
    # statement, atmosphere, action, relationship, dialogue aftermath or a
    # question; validation must not dictate which sentence carries the anchor.
    if not opening_sentence_has_full_source_anchor(opening, source_text):
        return "开头没有落在正文可核实的人物、动作、后果、关系或现场冲突上"
    return ""


def infer_opening_theme(opening_text) -> str:
    for sentence in _opening_sentence_units(clean_opening_text(opening_text)):
        compact = _compact_text(sentence).strip("。！？!?；;，,")
        if len(compact) < 12 or _GENERIC_THEME_RE.match(compact):
            continue
        if _THEME_SIGNAL_RE.search(compact):
            return sentence
    return ""


def get_opening_body_bridge_issue(opening_text, body_text, body_bridge="") -> str:
    """Compatibility hook: opening delivery no longer requires a fixed bridge."""

    del opening_text, body_text, body_bridge
    return ""


def validate_opening_text(
    text,
    context=None,
    source_text=None,
    component=None,
    theme_statement="",
    body_bridge="",
    core_question="",
):
    del theme_statement, body_bridge, core_question
    context = dict(context or {})
    opening = clean_opening_text(text)
    if not opening:
        raise OpeningValidationError("empty", "独立开头为空。")

    process_expression = get_opening_process_expression(opening)
    if process_expression:
        raise OpeningValidationError(
            "process_language",
            f"独立开头混入了写作流程或提纲话术：{process_expression}",
            details={"expression": process_expression},
        )

    internal_phrase = next(
        (phrase for phrase in _OPENING_OBVIOUS_INTERNAL_PHRASES if phrase in opening),
        "",
    )
    if internal_phrase:
        raise OpeningValidationError(
            "internal_language",
            "独立开头混入了系统或证据处理话术。",
            details={"expression": internal_phrase},
        )

    compact = _compact_text(opening).strip("。！？!?；;，,：:")
    source = clean_opening_source_text(source_text)
    if _OPENING_META_INTRO_RE.match(compact):
        raise OpeningValidationError(
            "generic_meta_intro",
            "独立开头使用了主持、拉片或流程式通用引入。",
        )
    if _OPENING_GENERIC_ONLY_RE.fullmatch(compact):
        raise OpeningValidationError(
            "generic_only",
            "独立开头只有可套用于任意作品的泛化判断。",
        )

    dialogue_lines = _opening_dialogue_lines(opening)
    dialogue_selected = _dialogue_opening_selected(context)
    locked_original = str(context.get("locked_original_opening") or "").strip()
    if dialogue_lines and not dialogue_selected:
        raise OpeningValidationError(
            "dialogue_style_forbidden",
            "当前没有手动选择“对白开头”，独立开头不得输出角色对白行。",
            details={"dialogue_lines": len(dialogue_lines)},
        )
    if dialogue_lines and locked_original:
        raise OpeningValidationError(
            "dialogue_duplicate",
            "真实原声对白已经由软件单独前置，独立开头不得重复输出对白。",
            details={"dialogue_lines": len(dialogue_lines)},
        )
    if dialogue_lines and not _opening_dialogue_block_is_contiguous(opening):
        raise OpeningValidationError(
            "dialogue_unverified",
            "对白开头必须从第一行起使用同场连续真实对白，不能在对白前或对白组中穿插旁白后再拼接台词。",
            details={"dialogue_lines": len(dialogue_lines)},
        )
    if dialogue_lines and not _dialogue_sequence_is_grounded(dialogue_lines, source_text):
        raise OpeningValidationError(
            "dialogue_unverified",
            "对白开头必须逐字取自剧情证据中的同场连续真实对白，不能改写、拼接或编造。",
            details={"dialogue_lines": len(dialogue_lines)},
        )

    if source:
        grounding_issue = get_opening_source_grounding_issue(
            opening,
            source_text,
            context=context,
        )
        if grounding_issue:
            raise OpeningValidationError(
                "source_grounding",
                grounding_issue,
                details={"opening_type": resolve_opening_type(context)},
            )

    suspense_structure_issue = _manual_movie_suspense_structure_issue(
        opening,
        context=context,
    )
    if suspense_structure_issue:
        if suspense_structure_issue.get("answer_leak_count"):
            raise OpeningValidationError(
                "manual_suspense_answer_leak",
                "手选电影悬念式不能把后续行动、证据结论、人物身份或结局藏进问句前提；句末带问号也仍然是在提前给答案。",
                details=suspense_structure_issue,
            )
        raise OpeningValidationError(
            "manual_suspense_structure",
            "手选电影悬念式必须在动态IP承接前使用二至四个递进问句，只提出未知，不能用独立陈述句提前交代案情答案。",
            details=suspense_structure_issue,
        )

    # Movie length is a writing reference, not an acceptance gate.  A natural,
    # complete opening must not be discarded solely because it lands just
    # outside the approximately 190-225-character planning band.
    return opening


def _source_excerpt(source_text, limit=4200) -> str:
    lines = [line.strip() for line in clean_opening_source_text(source_text).splitlines() if line.strip()]
    text = "\n".join(lines)
    if len(text) <= limit:
        return text.strip()
    part = max(limit // 3, 800)
    middle_start = max((len(text) - part) // 2, part)
    return "\n".join(
        [
            text[:part].strip(),
            "……【原稿中段】……",
            text[middle_start : middle_start + part].strip(),
            "……【原稿结尾】……",
            text[-part:].strip(),
        ]
    ).strip()


def _build_tv_opening_messages(source_text, component, context=None, original_opening=""):
    """Build a TV opening from the completed body and built-in style router."""

    context = dict(context or {})
    body_text = str(context.get("body_text") or context.get("bodyText") or "").strip()
    if not body_text:
        raise ValueError("完整正文为空，必须先生成正文，再反推电视剧开头。")
    body_start_text = _source_initial_scene_excerpt(body_text, max_lines=4, char_limit=240)
    if not body_start_text:
        body_start_text = body_text[:240].strip()

    component_key = _component_value(component)
    component_label = {
        "wash": "爆款洗稿",
        "selected": "精选作品",
        "merge": "二合一",
    }.get(component_key, "影视解说")
    length_plan = resolve_opening_length_plan(
        body_text,
        component_key,
        context={**context, "opening_type": "tv", "body_text": body_text},
    )
    movie_name = str(context.get("movie_name") or "这部作品").strip().strip("《》") or "这部作品"
    presenter_name = str(context.get("presenter_name") or context.get("presenter_profile") or "").strip()
    opening_style = str(context.get("opening_style") or "自动选择").strip() or "自动选择"
    benchmark_method_context = _resolve_tv_benchmark_method_context(context)
    benchmark_method_block = (
        "\n【七篇真人对标开头方法：只帮助选入口和解释细节，不迁移样本内容】\n"
        "<benchmark_method_context>\n"
        f"{benchmark_method_context}\n"
        "</benchmark_method_context>\n"
        if benchmark_method_context
        else ""
    )

    from shuying_app.features.opening_strategy_memory import (
        build_fatigue_instruction,
        build_tv_opening_style_instruction,
        normalize_opening_style_name,
    )
    from shuying_app.features.script_workspace.opening_presenter import (
        build_opening_presenter_instruction,
    )

    normalized_opening_style = normalize_opening_style_name(opening_style)
    manual_dialogue_style = normalized_opening_style == "对白开头"
    effective_opening_style = normalized_opening_style or "自动选择"
    effective_original_opening = (
        str(original_opening or "").strip() if manual_dialogue_style else ""
    )
    style_instruction = build_tv_opening_style_instruction(
        body_text,
        preferred_style=effective_opening_style,
    )
    presenter_instruction = build_opening_presenter_instruction(presenter_name)
    fatigue_instruction = build_fatigue_instruction(component_key)
    fatigue_block = (
        "\n【近期重复规避：只用于避免复刻，不提供写法模板】\n"
        f"{fatigue_instruction}\n"
        if fatigue_instruction
        else ""
    )
    original_block = effective_original_opening
    placement_rule = (
        "- 当前已有原声对白开头。新生成内容只负责对白结束后的自然承接，会紧接对白，但 opening_text 也是独立生成、独立保存和可能被单独查看的组件；"
        "即使脱离原声对白单独阅读，也要能听懂当前人物、刚发生的事和张力为何成立。可以用最少必要信息承接对白含义，"
        "但不逐字复述、不改写、不复制原声对白，也不假装自己位于对白之前；不能把理解 opening_text 所必需的唯一人物、动作或指代只留在原声对白里。"
        if original_block
        else "- 当前没有原声对白开头。新生成内容会由软件直接放在完整正文之前，应作为陌生观众听到的第一段自然进入正文。"
    )
    locked_dialogue_block = (
        "\n【已经放在最前面的原声对白：只理解它造成的即时动作或后果，禁止复述、改写或再次输出】\n"
        "<locked_original_opening>\n"
        f"{original_block}\n"
        "</locked_original_opening>\n"
        if original_block
        else ""
    )
    if manual_dialogue_style and original_block:
        dialogue_output_rule = (
            "- 用户已手动选择“对白开头”，真实原声对白已经由软件单独前置；opening_text 只写对白后的解说承接，"
            "不得复述、改写、再次输出或另选角色对白行。"
        )
    elif manual_dialogue_style:
        dialogue_output_rule = (
            "- 用户已手动选择“对白开头”，本次允许 opening_text 使用角色对白开场；"
            "对白必须逐字来自完整正文中的同一场连续真实对白，保持原角色、原字句和原顺序，不得跨场拼接、改写或编造。"
        )
    else:
        dialogue_output_rule = (
            "- 当前没有手动选择“对白开头”：自动选择和其他手动风格不得输出、抽取、前置、改写或编造角色对白行；"
            "只能写对白造成的动作、关系或局势后果。"
        )

    system = (
        "你是述影的电视剧解说开头撰稿人。正文已经完整生成，专用结尾尚未生成。"
        "必须从头到尾阅读 <completed_tv_body>，再决定本集最合适的开头角度；完整正文既是事实池，也是自动选择风格的判断依据。"
        "开头可以先提出由全篇人物处境、关系、证据、选择或代价支撑的主题命题与观看追问，不要求先复述正文第一场动作。"
        "不压缩剧情，是指不能按时间线连续串联多个剧情节点、反转、关键结果和结局；主题递进疑问不属于剧情压缩。"
        "同一核心矛盾下可以用两到三个层层深入的问题制造悬念，但问题必须被正文事实支撑，不能提前给出答案。"
        "用户手动选择风格时必须严格执行该风格；只有自动选择时，才比较完整内置风格库并择一执行。"
        "真实角色对白仅在用户手动选择“对白开头”时允许进入开头；自动选择和其他风格一律不得输出对白行。"
        "若用户填写署名或个人IP，先完成主题或悬念钩子，再按用户原值写一次自我介绍；若未填写，禁止编造任何默认账号名。"
        "成稿必须使用能一口气读出的完整自然句和自然段；禁止把一个字、两三个字或句子碎片拆成一行一行往外蹦。"
        "禁止套用‘某人最难的不是A而是B’‘在他心里’‘这不是A是B’‘一个人只认什么、另一个人只认什么’这类高频AI总结句壳；要按本篇具体矛盾自然说话。"
        "只生成开头，不生成正文、结尾、标题、候选、分析或写作说明；只输出规定 JSON。"
    )
    user = f"""根据以下文案写一个{component_label}的电视剧本集剧情冷开（注意只要开头）。

【开头要求】
- 允许采用“主题命题或价值追问 → 本集人物困境 → 围绕同一矛盾递进追问 → 动态IP承接”的开头方法；这是基于完整正文形成的个人见解，不是脱离剧情的空泛影评。
- 个人见解可以先于具体动作出现，只要全篇人物处境、关系、证据、选择或代价能够支撑；不要提前回答问题，更不要泄露后续反转和结局。
- 这里禁止的剧情压缩，是连续罗列多个剧情事件或剧情节点，把起因、经过、反转、结果按时间线塞进开头；主题递进疑问不属于剧情压缩。
- 开头作为一个整体必须能指回正文中的人物、关系、处境、选择、证据或后果，但不规定事实锚点必须出现在首句、前两句或正文第一场。
- 自动选择时必须先完整阅读正文，再比较全部内置风格并只选一种；用户手动选择时必须严格使用所选风格，不得降级为软参考、改选或混搭。
- 参考库只学习进入方法和节奏，不照抄原句，不搬用其他作品的片名、人物、金额、事件或账号名。
- 目标约 {length_plan.target_chars} 字，继续沿用当前电视剧开头的篇幅要求。
- 使用完整自然句并按口播语气组织自然段；禁止把完整句拆成单字、一个字或两三个字的碎片蹦行。
{dialogue_output_rule}
{placement_rule}
{locked_dialogue_block}

当前设置：
片名：{movie_name}
{style_instruction}
{presenter_instruction}
{fatigue_block}
{benchmark_method_block}
【最终优先级】
完整正文事实边界 > 用户手动风格（如有） > 自动风格选择（仅自动模式） > 动态IP规则 > 匿名参考方法与疲劳建议。
手动风格不能被参考方法或疲劳建议覆盖；自动模式必须真正使用完整风格库择一。所有质量偏差只作为后续提醒，不在开头里输出质检结论。

【正文起点：只用于检查开头放回正文前是否自然，不是首句选材门禁】
<tv_body_start>
{body_start_text}
</tv_body_start>

【完整电视剧正文：必须完整读取，用于事实、主题、风格自动选择与泄底边界】
<completed_tv_body>
{body_text}
</completed_tv_body>

只输出严格 JSON，不要输出分析、候选、命题卡、标题、Markdown 或额外字段。
selected_style 必须填写本次最终实际执行的一种内置开头风格名：手动模式原样返回用户所选风格；自动模式只能从非对白风格库中择一，禁止返回“自动选择”或“对白开头”。
{{"selected_style":"本次实际执行的内置开头风格名","opening_text":"最终电视剧口播开头"}}
"""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def build_opening_messages(source_text, component, context=None, original_opening=""):
    context = dict(context or {})
    opening_type = resolve_opening_type(context)
    is_movie_opening = opening_type == "movie"
    if not is_movie_opening:
        return _build_tv_opening_messages(
            source_text,
            component,
            context=context,
            original_opening=original_opening,
        )
    body_text = str(context.get("body_text") or context.get("bodyText") or "").strip()
    if not body_text:
        raise ValueError("完整正文为空，必须先生成正文，再生成开头。")
    length_plan = resolve_opening_length_plan(body_text, component, context=context)
    movie_name = str(context.get("movie_name") or "这部作品").strip().strip("《》") or "这部作品"
    presenter_name = str(context.get("presenter_name") or context.get("presenter_profile") or "").strip()
    opening_style = str(context.get("opening_style") or "自动选择").strip() or "自动选择"
    reference_link = str(context.get("reference_link") or "").strip()
    benchmark_method_context = _resolve_benchmark_method_context(context, "opening")
    benchmark_method_block = (
        "\n【九稿匿名开头与深度方法：只学方法，不迁移样本内容】\n"
        "<benchmark_method_context>\n"
        f"{benchmark_method_context}\n"
        "</benchmark_method_context>\n"
        if benchmark_method_context
        else ""
    )
    component_key = _component_value(component)
    component_label = {
        "wash": "爆款洗稿",
        "selected": "精选作品",
        "merge": "二合一",
    }.get(component_key, "影视解说")
    from shuying_app.features.opening_strategy_memory import (
        build_opening_strategy_instruction,
        normalize_opening_style_name,
    )
    from shuying_app.features.script_workspace.opening_presenter import (
        build_opening_presenter_instruction,
    )

    normalized_opening_style = normalize_opening_style_name(opening_style)
    manual_dialogue_style = normalized_opening_style == "对白开头"
    manual_suspense_style = normalized_opening_style == "悬念式"
    effective_opening_style = normalized_opening_style or "自动选择"
    effective_original_opening = (
        str(original_opening or "").strip() if manual_dialogue_style else ""
    )
    strategy_mode = f"{component_key}_movie"
    strategy_instruction = build_opening_strategy_instruction(
        body_text,
        original_opening=effective_original_opening,
        mode=strategy_mode,
        opening_length_plan=length_plan,
        preferred_style=effective_opening_style,
    )
    presenter_instruction = build_opening_presenter_instruction(presenter_name)
    component_goal = (
        "完整阅读正文与已学习的参考开头，选择最适合当前故事的进入方式，迅速建立观看兴趣，"
        "不提前泄露最终结局，并自然进入电影正文。"
    )
    selected_form_rule = (
        f"- 用户已经手动选择“{effective_opening_style}”，本次入口形式必须服从该风格，不能再按通用自由入口改写。"
        if normalized_opening_style
        else "- 当前为自动选择，没有任何一种形式是必选项；模型必须比较非对白风格库后只执行其中一种。"
    )
    opening_scope_rule = (
        "- 这是完整电影一口气解说的电影补开头。允许通读全片证据，从事件、动作、对白后果、高压处境、人物关系、"
        "身份或行为反差、关键物件、规则、结果铺垫、情绪压力、直接陈述或疑问中选择最合适的进入方式；也可以采用参考样本中已学到的其他方式。\n"
        f"{selected_form_rule}\n"
        "- 不能公布最终结局，也不能把全片压缩成摘要。写完后自然进入电影正文，不得写成单集预告或集尾悬念。"
    )
    opening_label = "电影补开头"
    story_unit_label = "整部电影"
    learning_trace = str(context.get("opening_learning_trace") or "").strip()
    learning_note = f"\n【匿名样本推理链，只学判断方法】\n{learning_trace}\n" if learning_trace else ""
    original_block = effective_original_opening
    original_note = f"\n【原声对白开头，必须理解但不要改写】\n{original_block}\n" if original_block else ""
    placement_rule = (
        "- 当前已有原声对白开头。新生成内容只负责对白结束后的自然承接，会紧接对白，但 opening_text 也是独立生成、独立保存和可能被单独查看的组件；"
        "即使脱离原声对白单独阅读，也要能听懂当前人物、刚发生的事和张力为何成立。可以用最少必要信息承接对白含义，"
        "但不逐字复述、不改写、不复制原声对白，也不假装自己位于对白之前；不能把理解 opening_text 所必需的唯一人物、动作或指代只留在原声对白里。"
        if original_block
        else "- 当前没有原声对白开头。新生成内容会由软件直接放在完整正文之前，应作为陌生观众听到的第一段自然进入正文。"
    )
    if manual_dialogue_style and original_block:
        dialogue_output_rule = (
            "- 用户已手动选择“对白开头”，真实原声对白已经由软件单独前置。"
            "opening_text 只能写对白后的解说承接，不得复述、改写、再次输出或另选角色对白行。"
        )
    elif manual_dialogue_style:
        dialogue_output_rule = (
            "- 用户已手动选择“对白开头”，本次允许 opening_text 使用角色对白开场。"
            "对白必须逐字来自完整正文，或来自核验资料中与当前正文同一剧情主线、同一场的连续真实对白，"
            "保持原角色、原字句和原顺序；核验资料只用于逐字验真，不得借它另选正文未保留的剧情主轴；"
            "不得跨场拼接、近义改写或编造，对白后自然接入解说。"
        )
    else:
        dialogue_output_rule = (
            "- 当前没有手动选择“对白开头”：opening_text 不得输出、抽取、前置、改写或编造任何角色对白行；"
            "自动选择和其他手动风格只能写对白造成的动作、关系或局势后果。"
        )
    role_anchor_hint = "【完整生成正文】里的正文人物或清楚的人物身份"
    action_anchor_hint = "【完整生成正文】里已经写明的处境、动作、压力或直接后果"
    movie_bridge_rules = (
        "- 电影开头先判断所选入口与接续正文的语义关系，再按当前内容临场设计自然相接；不得机械套用固定桥句。\n"
        "- ‘这件事要从几年说起’‘故事从昨天说起’只是可能的口气，不是句池；要根据前后两段的真实关系临场写，不能机械抽一句。\n"
        "- 假设代入只能改造影片里真实存在的困境，不能虚构一个角色没有面对过的两难。年份、日期、地点和对白只有证据明确出现时才能使用。"
    )
    opening_story_rules = (
        "- 先逐一比对分析库里七篇真人稿的触发证据，再结合当前剧情只选一条最贴切的方法主线：可从愿望与缺失、推责与责任、异常待遇与边界、微小信号与关系重估、克制动作与尊严、回应差异与价值站位、高压事件与连锁后果中进入。学习推理动作、节奏和信息取舍，不照抄句子，也不把样本统一改造成一种句式。\n"
        "- 写法由参考样本和当前故事共同决定；不按‘事件、身份、处境、动机、后果、主题’逐项交代。\n"
        "- 开头只提供进入故事所需的信息与针对当前细节的解释，完整因果、人物完整动机、后续转折与结局留在正文展开；禁止写成剧情摘要、影评前言或全篇结论。\n"
        "- 个人见解是通读完整正文后形成的观看角度、价值追问或主题命题，可以先于具体动作出现；它必须由本片人物处境、关系、证据、选择或代价支撑，但不需要在第一句先摆出动作证明。\n"
        "- 允许采用‘主题命题或价值追问 → 人物困境 → 围绕同一核心矛盾递进追问 → 动态IP承接’。同一矛盾下的递进问题可以谈金钱、正义、亲情、证据或人物站位，只要正文有支撑且开头不提前给答案。\n"
        "- 主题递进疑问不属于剧情压缩。剧情压缩是把多个剧情事件或剧情节点按时间线串起来，并提前交代反转、关键结果或结局；这种写法必须避免。\n"
        "- 成稿可以从主题、人物、动作、选择、关系、处境或证据进入，但整段必须能指回本片事实，不能换成任何影片都能套用的人性、命运、金钱或正义空话。\n"
        "- 写完后要能自然放在正文前面；怎样承接、在哪一句承接，都由当前开头方式与正文关系决定，不规定桥句或句子位置。"
    )
    first_view_context_rules = (
        "- 默认观众第一次接触这部作品。无论从正文前段还是后段切入，整段开头内部都要根据所选入口的实际缺口，"
        "自然补足观众听懂它所需的最低人物身份或关系、事件背景或现场因果；缺什么补什么，不要求全部交代，"
        "也不规定信息必须出现在第一句、前两句或最后一句。\n"
        "- 不能把只有看过正文才明白的陌生人名、无前置指代、结果、对白后果、物件或规则直接丢给观众。"
        "参考样本里依赖原作品前情才能成立的省略不能照搬；背景只补到当前入口能听懂，不能扩写成剧情摘要。"
    )
    grounding_requirement = (
        "- 本次悬念式必须由正文中可核实的人物身份、关系或高压处境承重；这些锚点只作为递进问句里的最低必要前提，"
        "不得借事实落地之名展开动作结果、证据内容或后续案情，更不能编造。"
        if manual_suspense_style
        else (
            f"- 整段开头必须落到可核实的人物、动作、后果、关系、物件或处境上。可参考“{role_anchor_hint}”与"
            f"“{action_anchor_hint}”对应的证据自然改写；锚点出现在哪一句由表达需要决定，不能只写泛化内容，更不能编造。"
        )
    )
    source_anchor_block = ""
    plot_scope_guard = "不能把全篇梗概、后半段转折或最终结局提前压缩进开头。"
    assembly_rule = "电影开头写完后会由软件直接放在完整正文前面；按当前写法自然相接，不要自行复制正文，也不强制落回正文第一场。"
    legacy_copy_rule = (
        "- 输入中可能保留原稿已有的旧导语、旧问句串、自我介绍、推荐语、旧总结或互动收尾。"
        "这些内容只用于识别待替换文案，不是新开头的参考句；禁止抽取、改写、换序、拼接或近义复用。"
        "只能从完整正文中的具体剧情事实重新形成观看角度。"
    )
    body_style_rule = (
        "- 【完整生成正文】只提供本片事实、人物关系和因果证据，不是开头语气样本。"
        "即使正文里保留了面向观众的评论、导演或镜头分析、主题概括、推荐语和通用升华，也只提取其中可核实的剧情事实；"
        "不得续写、近义改写或继承这些元话语的主语、句壳和论述口气。"
    )
    suspense_execution_rule = (
        "- 本次手动执行悬念式：动态IP承接之前的钩子主体必须使用二至四个围绕同一核心矛盾的递进问句，只立问题，不给答案。\n"
        "- 人物身份、关系和高压处境只能作为问句里的最低必要背景；不得另起陈述句展开后续证据链、人物行动结果、幕后目的、关键反转或结局。\n"
        "- 不得把后续行动、证据结论、人物身份或结局塞进‘既然、原来、其实、最终、结果’等问句前提；句末有问号也仍算提前给答案。\n"
        "- 输出前逐句检查：如果一句话已经告诉观众后续发生了什么、谁做了什么或证据证明了什么，即使句末带问号也不算悬念，必须改回尚未得到答案的追问。\n"
        if manual_suspense_style
        else ""
    )
    entry_ideation_rule = (
        f"- 用户已手动选择“{effective_opening_style}”；内部形成的三个入口设想也必须全部服从这一种风格，"
        "只比较不同剧情证据切点，不得借构思过程改选或混入其他风格；最终只交付综合最强的一个，不输出候选、评分、比较过程或淘汰理由。\n"
        if normalized_opening_style
        else "- 在这一次模型调用内部先形成至少三个由不同剧情证据触发的入口设想，比较前段留存、事实支撑、泄底风险和正文承接；只交付综合最强的一个，不输出候选、评分、比较过程或淘汰理由。\n"
    )
    final_execution_rule = (
        "【本次开头执行】\n"
        f"{entry_ideation_rule}"
        f"{suspense_execution_rule}"
        "- 七篇真人方法卡只在内部用于选点；成稿不输出方法名、选型过程、命题名称、证据链或分析提纲。\n"
        "- 可以先写主题命题或观看追问，也可以先写本片人物细节；随后落到由完整正文支撑的人物困境、关系、证据、选择或代价。"
        "除当前手选风格已经明确规定的主体结构外，表达顺序由所选风格和当前素材决定，不固定首句、末句、句数或承接桥。\n"
        "- 正文与核验资料只供取事实，不供模仿其中已有的影评元话语。"
    )
    system = (
        f"你是述影影视解说的专职{opening_label}撰稿人。"
        "本任务发生在正文已经完整生成之后，只生成一次开头，不续写正文、不生成结尾。"
        "必须完整阅读 <current_generated_script>，开头的内容入口、人物关系和对具体细节的解释都从这份完整正文与七篇真人参考方法反推。"
        "若提供 <source_fact_check>，它只用于核对事实，不能从原稿另选一条当前正文没有保留的主轴。"
        f"{assembly_rule}"
        f"{plot_scope_guard}"
        "用户手动选择风格时必须严格执行，只有自动选择时才能比较完整内置风格库并择一。"
        "真实角色对白仅在用户手动选择“对白开头”时允许进入开头；自动选择和其他风格一律不得输出对白行。"
        "个人见解可以是由全片事实支撑的主题命题或递进追问，不要求首句先写动作。"
        "严禁把资料标题、系统说明、模型字段、检索状态或审计信息写进口播。"
        "不要用‘画面一开始、镜头一开始、画面一转、镜头给到’这类拉片或后台承接，直接写本片的主题张力、人物处境或具体事实。"
        "必须使用完整自然句和自然段，禁止单字、两三个字或句子碎片一行一行蹦出。"
        "禁止套用‘某人最难的不是A而是B’‘在他心里’‘这不是A是B’‘一个人只认什么、另一个人只认什么’这类高频AI总结句壳。"
        "严格输出指定 JSON，不要输出解释、标题、Markdown 或额外字段。"
    )
    evidence_excerpt_limit = 12000
    source_for_fact_check = clean_opening_source_text(source_text).strip()
    body_and_source_are_same = bool(source_for_fact_check) and (
        _compact_text(source_for_fact_check) == _compact_text(body_text)
    )
    source_fact_check_block = (
        ""
        if body_and_source_are_same or not source_for_fact_check
        else f"""【原稿或剧情证据：只用于事实核对，不能替代完整正文决定开头】
<source_fact_check>
{_source_excerpt(source_text, limit=evidence_excerpt_limit)}
</source_fact_check>
"""
    )
    structured_output_rule = (
        "- selected_style 只返回本次最终实际执行的一种内置开头风格名；"
        "手动模式原样返回用户所选风格，自动模式只能从非对白风格库中择一，"
        "禁止返回‘自动选择’或‘对白开头’。\n"
        "- opening_text 返回完整口播开头；按自然语气分行，不规定首句、末句、句数或每行字数。"
    )
    body_start_block = ""
    output_schema = (
        '{"selected_style":"本次实际执行的内置开头风格名",'
        '"opening_text":"根据完整正文与参考方式写成的自然开头"}'
    )
    length_basis_rule = (
        f"本片开头以约 {length_plan.min_chars}-{length_plan.max_chars} 字作为动态篇幅参考，"
        "再由所选进入方式、核心冲突和信息密度确定本篇所需长度；完整自然表达优先，"
        "不要为触碰区间机械增删或截断句子"
    )
    user = f"""请为{component_label}生成一段可锁定、可配音、可剪辑，并能自然进入正文的{opening_label}。

写作目标：
- {component_goal}
- 当前写作范围：{story_unit_label}。
{opening_scope_rule}
{strategy_instruction}
{opening_story_rules}
{first_view_context_rules}
{movie_bridge_rules}
{legacy_copy_rule}
{body_style_rule}
{placement_rule}

写作参考：
  - {length_basis_rule}；本次可把 {length_plan.target_chars} 字左右作为落笔参考。生成后不因偏离参考区间单独判废，但不得借此重复剧情、堆抽象词或写成剧情摘要。
 - 按完整自然句和自然段组织口播；不规定首句、末句或句数，但禁止把单字、两三个字或句子碎片拆成一行一行蹦出。
- 除用户手动选择的风格已经明确规定的主体结构外，不要求使用固定词或固定句壳；所有内容都必须在当前故事里成立。
- 动态IP承接严格服从下方实际署名设置：用户填写署名时只使用该原值一次，未填写时不得补写自我介绍或任何默认账号名；无论是否填写署名，都要先完整写完内容钩子。
{grounding_requirement}
- 片名、人物、事件、主题必须来自剧情证据或正文；不要用片名常识补全资料没有的死因、结局、关系、身份或对白。
- 不得使用完整正文或核验资料里没有出现的专名、口号、组织、历史事件、武器、行动方式、具体计划、人物身份或结果；不要把任何案例词带到别的作品。
{dialogue_output_rule}
{structured_output_rule}

片名：{movie_name}
{presenter_instruction}
{opening_label}风格：{effective_opening_style}
对标链接：{reference_link or "未填写"}
{learning_note}
{original_note}
{benchmark_method_block}
{source_anchor_block}
{final_execution_rule}

【完整生成正文：开头内容与进入方式的唯一事实主依据，必须从头读到尾】
<current_generated_script>
{body_text}
</current_generated_script>

{source_fact_check_block}
{body_start_block}

只输出严格 JSON：
{output_schema}
"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def generate_contract_opening(
    api,
    ai_manager_factory,
    model,
    source_text,
    component,
    context=None,
    original_opening="",
):
    # Keep the caller's context as a small out-of-band result channel.  The
    # public return type remains the generated string for legacy callers, while
    # task pipelines can expose the model's actual automatic style selection.
    caller_context = context if isinstance(context, dict) else None
    context = dict(context or {})
    opening_type = resolve_opening_type(context)
    opening_contract = get_opening_contract(component, opening_type)
    manager = ai_manager_factory(api)
    messages = build_opening_messages(
        source_text,
        component,
        context=context,
        original_opening=original_opening,
    )
    length_source = str(context.get("body_text") or context.get("bodyText") or source_text or "")
    length_plan = resolve_opening_length_plan(
        length_source,
        component,
        context={**context, "opening_type": opening_type, "body_text": length_source},
    )
    response_format, output_length_contract = build_opening_output_plan(
        length_plan,
        context=context,
        task_kind=opening_contract.task_kind,
        model=str(model or "").strip(),
    )
    chat_kwargs = {
        "model": str(model or "").strip(),
        "retries": 0,
        "retry_delays": (),
        "task_kind": opening_contract.task_kind,
        "response_format": response_format,
        "output_length_contract": output_length_contract,
    }
    response = manager.chat(messages, **chat_kwargs)
    parsed = parse_opening_response(api.extract_text(response))
    from shuying_app.features.script_workspace.opening_presenter import (
        ensure_opening_presenter,
    )

    dialogue_selected = _dialogue_opening_selected(context)
    locked_original = str(original_opening or "").strip() if dialogue_selected else ""
    opening_candidate = parsed["opening_text"]
    removed_dialogue_lines: list[str] = []
    if not dialogue_selected or locked_original:
        opening_candidate, removed_dialogue_lines = strip_opening_dialogue_lines(
            opening_candidate
        )
        if removed_dialogue_lines and not opening_candidate:
            raise OpeningValidationError(
                "dialogue_style_forbidden" if not dialogue_selected else "dialogue_duplicate",
                "模型只返回了当前风格不允许交付的角色对白，已拒绝把违规对白拼回正文。",
                details={"dialogue_lines": len(removed_dialogue_lines)},
            )

    opening = clean_opening_text(
        ensure_opening_presenter(
            opening_candidate,
            context.get("presenter_name") or context.get("presenter_profile") or "",
            context.get("movie_name") or "",
        )
    )
    from shuying_app.features.opening_strategy_memory import (
        AUTO_OPENING_STRATEGY_NAMES,
        STRATEGY_NAMES,
        classify_opening_strategy,
        normalize_opening_style_name,
    )

    requested_style = normalize_opening_style_name(context.get("opening_style") or "")
    model_selected_style = normalize_opening_style_name(parsed.get("selected_style") or "")
    if requested_style in STRATEGY_NAMES:
        resolved_opening_style = requested_style
    elif model_selected_style in AUTO_OPENING_STRATEGY_NAMES:
        resolved_opening_style = model_selected_style
    else:
        resolved_opening_style = classify_opening_strategy(opening)
        if resolved_opening_style not in AUTO_OPENING_STRATEGY_NAMES:
            resolved_opening_style = "人物标签式"
    if caller_context is not None:
        caller_context["resolved_opening_style"] = resolved_opening_style
    try:
        return validate_opening_text(
            opening,
            context={
                **context,
                "opening_type": opening_type,
                "locked_original_opening": locked_original,
            },
            source_text=source_text,
            component=component,
        )
    except OpeningValidationError as error:
        # The one-shot model response exists, so callers must be able to retain
        # it and surface the audit result as a warning instead of replacing the
        # generated component with an empty string. JSON/empty-response errors
        # happen before this point and intentionally carry no candidate text.
        error.generated_text = (
            "" if error.code.startswith("dialogue_") else opening
        )
        raise


def _compact_prefix_end_index(text, compact_prefix):
    if not compact_prefix:
        return None
    matched = []
    for index, char in enumerate(str(text or "")):
        if char.isspace():
            continue
        matched.append(char)
        current = "".join(matched)
        if current != compact_prefix[: len(current)]:
            return None
        if len(current) >= len(compact_prefix):
            return index + 1
    return None


def strip_locked_opening_from_body(body_text, opening_text):
    body = str(body_text or "").strip()
    opening = str(opening_text or "").strip()
    if not body or not opening:
        return body
    body_compact = re.sub(r"\s+", "", body)
    opening_compact = re.sub(r"\s+", "", opening)
    if opening_compact and body_compact.startswith(opening_compact):
        end_index = _compact_prefix_end_index(body, opening_compact)
        if end_index is not None:
            return body[end_index:].lstrip()
    first_sentence = re.match(r"^(.{12,120}?[。！？!?])", opening, re.S)
    if first_sentence:
        prefix = re.sub(r"\s+", "", first_sentence.group(1))
        if prefix and body_compact.startswith(prefix):
            end_index = _compact_prefix_end_index(body, prefix)
            if end_index is not None:
                return body[end_index:].lstrip()
    return body


def strip_story_intro_from_body(body_text, intro_text):
    body = str(body_text or "").strip()
    intro = str(intro_text or "").strip()
    if not body or not intro:
        return body
    body_compact = re.sub(r"\s+", "", body)
    intro_compact = re.sub(r"\s+", "", intro)
    if intro_compact and body_compact.startswith(intro_compact):
        end_index = _compact_prefix_end_index(body, intro_compact)
        if end_index is not None:
            return body[end_index:].lstrip()
    first_sentence = next((match.group(0).strip() for match in _SENTENCE_RE.finditer(intro) if match.group(0).strip()), "")
    prefix = re.sub(r"\s+", "", first_sentence)
    if prefix and body_compact.startswith(prefix):
        end_index = _compact_prefix_end_index(body, prefix)
        if end_index is not None:
            return body[end_index:].lstrip()
    return body


def compose_opening_body(original_opening="", opening_text="", body_text="", intro_text=""):
    parts = []
    original = str(original_opening or "").strip()
    opening = str(opening_text or "").strip()
    intro = clean_story_intro_text(intro_text)
    # A manually selected dialogue cold-open belongs before the generated
    # narration opening.  Some pipelines already remove it before generation,
    # while older/headless callers may still return it at the start of the body.
    # Strip both locked prefixes locally so final assembly is always:
    # original dialogue -> generated opening -> story body, with no duplicate.
    body = strip_locked_opening_from_body(body_text, original)
    body = strip_locked_opening_from_body(body, opening)
    body = strip_locked_opening_from_body(body, original)
    body = strip_story_intro_from_body(body, intro)
    if original:
        parts.append(original)
    if opening:
        parts.append(opening)
    if intro:
        body_compact = re.sub(r"\s+", "", body)
        intro_compact = re.sub(r"\s+", "", intro)
        if intro_compact and not body_compact.startswith(intro_compact):
            parts.append(intro)
    if body:
        parts.append(body)
    return "\n\n".join(part for part in parts if part).strip()


def build_reserved_body_context(context=None, reserved_chars=0):
    body_context = dict(context or {})
    try:
        reserved = max(int(reserved_chars or 0), 0)
    except (TypeError, ValueError):
        reserved = 0
    body_context["reserved_section_chars"] = reserved
    if reserved <= 0:
        return body_context
    for key in ("word_min", "word_max", "target_chars"):
        try:
            value = int(body_context.get(key) or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            body_context[key] = max(1, value - reserved)
    try:
        word_min = int(body_context.get("word_min") or 0)
        word_max = int(body_context.get("word_max") or 0)
    except (TypeError, ValueError):
        return body_context
    if word_min and word_max and word_min > word_max:
        body_context["word_min"] = word_max
    return body_context
def _opening_sentence_units(value: str) -> list[str]:
    """Treat punctuation-free spoken lines as sentences for validation."""

    text = str(value or "").strip()
    punctuated = [match.group(0).strip() for match in _SENTENCE_RE.finditer(text) if match.group(0).strip()]
    if len(punctuated) >= 2:
        return punctuated
    return [line.strip() for line in text.splitlines() if line.strip()]

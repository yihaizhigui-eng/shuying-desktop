# -*- coding: utf-8 -*-
"""Dedicated post-generation movie ending for script workspace tasks."""

from __future__ import annotations

import re

from shuying_app.features.script_workspace.ending_contract import (
    GeneratedEndingRejectedError,
    build_ending_output_length_contract,
    count_ending_chars,
    get_ending_contract,
)
from shuying_app.features.script_workspace.ending_ownership import strip_replaceable_outro
from shuying_app.features.wash.movie_rating_text_utils import (
    get_movie_rating_platform_name,
    get_verified_movie_rating_selection,
)

_CODE_FENCE_RE = re.compile(r"^```(?:text|txt|markdown)?\s*|\s*```$", flags=re.IGNORECASE)
_OUTPUT_LABEL_RE = re.compile(
    r"^(?:#+\s*)?(?:电影专用结尾|结尾升华|固定结尾|补结尾|结尾|总结)\s*[：:]?\s*",
    flags=re.IGNORECASE,
)
_GUI_GUI_FIXED_CLOSE = (
    "好了今天就聊到这里，感谢你把这段时间留给电影，也留给我。"
    "我是龟龟。期待下一部电影里再次与你见面。"
)
_FOLLOW_CUE_RE = re.compile(r"下(?:一部|部|期|次|回)|下个故事|接着聊|继续聊|再见|回头见|咱们再聊|还在这(?:里)?等你")
_PERSONAL_INTERPRETATION_RE = re.compile(
    r"(?:在我看来|对我来说|我(?:更愿意|愿意|会把|把|理解|认为|觉得|始终觉得|"
    r"看到|读到|最在意|最难忘|真正(?:在意|看到|理解)|想说))"
)
_INTERPRETIVE_MECHANISM_RE = re.compile(
    r"(?:因为|之所以|并非.{0,24}而是|不是.{0,24}而是|意味着|说明|背后|"
    r"真正.{0,16}(?:是|在于)|关系|权力|控制|信任|尊严|亏欠|补偿|恐惧|"
    r"责任|边界|沉默|偏爱|保护|身份|阶层|欲望|误解|习惯|位置|修补|伤害)"
)
_RATING_CLAIM_RE = re.compile(
    r"(?P<platform>豆瓣|猫眼|淘票票|IMDb|烂番茄|评分)"
    r"[^。！？!?\n]{0,20}?(?P<score>\d+(?:\.\d+)?)\s*分?",
    flags=re.IGNORECASE,
)
_STORY_CLOSE_TRANSITION = "故事到这里就结束了。"
_BINARY_STANCE_QUESTION_RE = re.compile(
    r"(?:如果.{0,55}?(?:你|换成你)|换成你|你(?:会|更愿意|更认同|更支持|觉得))"
    r"[^。！？!?\n]{0,70}?(?:还是|或者)[^。！？!?\n]{1,70}[？?]"
)
_BLESSING_RE = re.compile(r"(?:希望|愿)[^。！？!?\n]{2,80}[。！？!?]")
_REALITY_WARNING_RE = re.compile(
    r"(?:现实(?:里|中|生活)|生活中|为人父母|这(?:也|件事)?(?:提醒|警醒|警示)|"
    r"反面(?:教材|警示)|别让|不要等|不能拿|一旦.{0,24}(?:就|便|会))"
)
_INTERNAL_ENDING_TERMS_RE = re.compile(
    r"结尾八步法|八步法|片名点题|影评感悟|观后感|金句收尾|现实教育|情感升华|反面教材警示|IP追更收尾策略池|退场衔接语"
)
_AI_BRAND_SLOGAN_RE = re.compile(
    r"电影会散场|把电影多看一层|不急着下结论"
)
_STANDALONE_EARLY_CLOSE_RE = re.compile(
    r"^\s*故事到这里(?:也)?就结束了?[。！？!?]?\s*$"
)
_UNREQUESTED_IP_SIGNOFF_RE = re.compile(
    r"(?:^|[。！？!?；;\n])\s*(?:大家好[，,、]?)?(?:我是|这里是)\s*"
    r"([^，。！？!?；;\n]{1,20})(?=[，。！？!?；;\n]|$)"
)
_NON_IP_SELF_STATEMENT_PREFIXES = (
    "觉得",
    "认为",
    "希望",
    "相信",
    "想说",
    "想",
    "要说",
    "在想",
    "愿意",
    "不会",
    "不能",
    "没有",
    "被",
    "从",
    "把",
    "来",
    "为了",
    "一个",
    "那个",
    "这样",
    "这么",
    "谁",
    "如何",
    "怎么",
    "说",
    "指",
    "选择",
    "决定",
    "主张",
    "反对",
    "支持",
    "提醒",
    "告诉",
)
_ENDING_BRIDGE_STOP_FRAGMENTS = {
    "故事",
    "电影",
    "影片",
    "人物",
    "选择",
    "结果",
    "最后",
    "最终",
    "已经",
    "没有",
    "他们",
    "自己",
    "这里",
    "这一切",
    "这段经历",
    "这部",
    "作品",
    "我们",
    "生活",
    "现实",
    "人性",
    "真正",
    "其实",
    "因为",
    "所以",
    "一个",
    "一场",
    "让人",
    "如果",
    "还是",
    "愿意",
    "代价",
    "关系",
}


def _title_key(text) -> str:
    value = re.sub(r"\s+", "", str(text or ""))
    digit_map = str.maketrans({
        "０": "0", "１": "1", "２": "2", "３": "3", "４": "4",
        "５": "5", "６": "6", "７": "7", "８": "8", "９": "9",
        "零": "0", "〇": "0", "一": "1", "二": "2", "两": "2",
        "三": "3", "四": "4", "五": "5", "六": "6", "七": "7",
        "八": "8", "九": "9",
    })
    return value.translate(digit_map).strip("《》")


def _movie_ending_sentences(text) -> list[str]:
    return [item.strip() for item in re.split(r"(?<=[。！？!?])\s*", str(text or "")) if item.strip()]


def _body_before_existing_ending(body_text, ending_text) -> str:
    """Remove only the exact candidate suffix when a full delivery is validated."""

    body = str(body_text or "").strip()
    ending = str(ending_text or "").strip()
    if body and ending and body.endswith(ending):
        return body[: -len(ending)].rstrip()
    return body


def _shared_movie_anchor_hits(text, body_text) -> dict[int, set[str]]:
    text_compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(text or ""))
    body_compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(body_text or ""))
    hits: dict[int, set[str]] = {4: set(), 3: set(), 2: set()}
    if not text_compact or not body_compact:
        return hits
    for size in (4, 3, 2):
        for index in range(0, max(len(text_compact) - size + 1, 0)):
            fragment = text_compact[index : index + size]
            if fragment in _ENDING_BRIDGE_STOP_FRAGMENTS:
                continue
            if fragment in body_compact:
                hits[size].add(fragment)
    return hits


def _has_specific_movie_anchor(text, body_text) -> bool:
    hits = _shared_movie_anchor_hits(text, body_text)
    return bool(hits[4] or len(hits[3]) >= 2 or (hits[3] and len(hits[2]) >= 2))


def movie_ending_has_personal_evidence_chain(ending_text, body_text) -> bool:
    """Require evidence -> interpretation mechanism -> personal film-specific thesis."""

    ending = str(ending_text or "").strip()
    body = _body_before_existing_ending(body_text, ending)
    if not ending or not body:
        return False
    sentences = _movie_ending_sentences(ending)
    for judgment_index, sentence in enumerate(sentences):
        if judgment_index < 1 or not _PERSONAL_INTERPRETATION_RE.search(sentence):
            continue
        if not _has_specific_movie_anchor(sentence, body):
            continue
        evidence_text = "".join(sentences[:judgment_index])
        if not _has_specific_movie_anchor(evidence_text, body):
            continue
        interpretation_window = "".join(sentences[: judgment_index + 1])
        if not _INTERPRETIVE_MECHANISM_RE.search(interpretation_window):
            continue
        return True
    return False


def _movie_fixed_ending_from_context(context, presenter_name="") -> str:
    values = dict(context or {})
    for key in (
        "fixed_ending_text",
        "fixedEndingText",
        "fixed_ending",
        "fixedEnding",
        "signoff_text",
        "signoffText",
    ):
        value = str(values.get(key) or "").strip()
        if value:
            return value
    if str(presenter_name or "").strip() == "龟龟":
        return _GUI_GUI_FIXED_CLOSE
    return ""


def _movie_rating_validation_issue(ending_text, rating_context) -> str:
    claims = [
        (match.group("platform"), match.group("score"))
        for match in _RATING_CLAIM_RE.finditer(str(ending_text or ""))
    ]
    selected = get_verified_movie_rating_selection(rating_context)
    if not selected:
        if not claims:
            return ""
        return "结尾写入了没有可靠评分上下文支持的平台评分"
    selected_score = selected["rating"]
    platform = get_movie_rating_platform_name(selected)
    if not claims:
        return f"已有可靠{platform}评分上下文，但结尾没有写入该评分"
    if platform not in {claim_platform for claim_platform, _score in claims}:
        return f"已有可靠{platform}评分上下文，但结尾没有明确写成{platform}评分"
    if not re.search(r"我觉(?:得|着)", str(ending_text or "")):
        return f"{platform}评分后缺少作者明确的‘我觉得’个人感受"
    try:
        expected = float(selected_score)
        mismatched = [score for _claim_platform, score in claims if abs(float(score) - expected) > 0.001]
    except (TypeError, ValueError):
        return "结尾评分无法与可靠评分上下文核对"
    if mismatched:
        return f"结尾评分与已核实评分 {selected_score} 不一致"
    return ""


def get_movie_ending_spec(component):
    contract = get_ending_contract(component, "movie")
    return {
        "component": contract.component,
        "label": contract.label,
        "target_chars": contract.target_chars,
        "min_chars": contract.min_chars,
        "max_chars": contract.max_chars,
        "range_text": contract.range_text,
        "task_kind": f"{contract.component}_movie_ending",
    }


def clean_movie_ending_text(text):
    clean = str(text or "").strip().lstrip("\ufeff")
    clean = _CODE_FENCE_RE.sub("", clean).strip()
    clean = clean.replace("**", "").replace("__", "").replace("`", "").strip()
    clean = _OUTPUT_LABEL_RE.sub("", clean, count=1).strip()
    lines = []
    for raw_line in clean.splitlines():
        line = str(raw_line or "").strip()
        if not line:
            continue
        line = re.sub(r"^\s*(?:[-*•]|\d+[.、)])\s*", "", line).strip()
        line = _OUTPUT_LABEL_RE.sub("", line, count=1).strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()


def prepare_movie_body_for_dedicated_ending(text):
    """Remove replaceable commentary without dropping a later epilogue.

    Creator drafts sometimes say ``故事到这里就结束了`` before the real
    epilogue.  The shared ownership splitter preserves later concrete facts;
    this final narrow pass removes only that standalone early-close sentence,
    never the text after it.
    """

    body = strip_replaceable_outro(text)
    if not body:
        return ""
    lines = [
        line
        for line in str(body).splitlines()
        if not _STANDALONE_EARLY_CLOSE_RE.fullmatch(str(line or "").strip())
    ]
    return "\n".join(lines).strip()


def compose_movie_ending(body_text, ending_text):
    original_body = str(body_text or "").strip()
    ending = str(ending_text or "").strip()
    if not ending:
        raise RuntimeError("电影专用结尾为空，禁止用正文代替结尾交付。")
    # Assembly can be called again after a component result has already been
    # persisted.  Preserve the exact generated suffix instead of classifying
    # and stripping it as a replaceable source outro.
    if original_body and original_body.endswith(ending):
        return original_body
    body = prepare_movie_body_for_dedicated_ending(original_body)
    if not body:
        return ending
    return f"{body}\n\n{ending}".strip()


def movie_ending_tail_excerpt(script_text, sentence_count=5) -> str:
    """Return the last factual sentences that the ending must visibly receive."""

    clean = prepare_movie_body_for_dedicated_ending(script_text)
    sentences = _movie_ending_sentences(clean)
    if sentences:
        return "\n".join(sentences[-max(int(sentence_count or 5), 3):]).strip()
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    return "\n".join(lines[-5:]).strip()


def movie_ending_bridge_has_body_anchor(ending_text, body_text) -> bool:
    """Require the complete outro to visibly receive the body's last facts."""

    body_text = _body_before_existing_ending(body_text, ending_text)
    ending = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(ending_text or ""))
    tail = re.sub(
        r"[^\u4e00-\u9fffA-Za-z0-9]",
        "",
        movie_ending_tail_excerpt(body_text, 5),
    )
    if not ending or not tail:
        return False
    hits: dict[int, set[str]] = {4: set(), 3: set(), 2: set()}
    for size in (4, 3, 2):
        for index in range(0, max(len(ending) - size + 1, 0)):
            fragment = ending[index : index + size]
            if fragment in _ENDING_BRIDGE_STOP_FRAGMENTS:
                continue
            if fragment in tail:
                hits[size].add(fragment)
    return bool(hits[4] or len(hits[3]) >= 2 or len(hits[2]) >= 2)


def movie_ending_has_ip_follow_pair(ending_text, presenter_name) -> bool:
    """Allow the IP+follow function to appear naturally anywhere in the outro."""

    presenter = str(presenter_name or "").strip()
    if not presenter:
        return False
    sentences = [item.strip() for item in re.split(r"(?<=[。！？!?])\s*", str(ending_text or "")) if item.strip()]
    for index, sentence in enumerate(sentences):
        if presenter not in sentence:
            continue
        window = "".join(sentences[max(0, index - 1) : min(len(sentences), index + 2)])
        if _FOLLOW_CUE_RE.search(window):
            return True
    return False


def find_unrequested_movie_ip(ending_text, source_text="") -> str:
    """Return an invented presenter identity from anywhere in the outro."""

    source_compact = re.sub(r"\s+", "", str(source_text or ""))
    for match in _UNREQUESTED_IP_SIGNOFF_RE.finditer(str(ending_text or "")):
        identity = re.sub(r"\s+", "", match.group(1))
        if not identity or identity.startswith(_NON_IP_SELF_STATEMENT_PREFIXES):
            continue
        if source_compact and identity in source_compact:
            continue
        return identity
    return ""


def extract_movie_ending_tail(text, component="merge") -> str:
    """Extract an unlabelled movie ending from a full draft without length trimming."""

    raw = str(text or "").strip()
    raw_parts = [part.strip() for part in re.split(r"\n\s*\n", raw) if part.strip()]
    if len(raw_parts) > 1:
        paragraph_candidate = clean_movie_ending_text(raw_parts[-1])
        if paragraph_candidate:
            return paragraph_candidate
    clean = clean_movie_ending_text(raw)
    if not clean:
        return ""
    sentences = [item.strip() for item in re.split(r"(?<=[。！？!?])\s*", clean) if item.strip()]
    # Integrated selected/wash/merge drafts may lose the blank line during
    # spoken-line formatting. Recover the suffix that behaves like a complete
    # plot-to-outro paragraph without imposing a fixed sentence position.
    for start in range(len(sentences) - 1, -1, -1):
        suffix = "\n".join(sentences[start:]).strip()
        body_candidate = "\n".join(sentences[:start]).strip()
        if movie_ending_has_personal_evidence_chain(suffix, body_candidate):
            return suffix
    return clean


def build_movie_ending_structure_instruction(
    component,
    presenter_name="",
    fixed_ending_text="",
    benchmark_method_context="",
) -> str:
    """Shared movie-ending writing contract for selected, wash and merge."""

    spec = get_movie_ending_spec(component)
    presenter = str(presenter_name or "").strip()
    fixed_ending = str(fixed_ending_text or "").strip()
    if not fixed_ending and presenter == "龟龟":
        fixed_ending = _GUI_GUI_FIXED_CLOSE
    if fixed_ending:
        presenter_rule = (
            f"- 用户已明确固定收尾，全文最后必须逐字使用“{fixed_ending}”；不得换词、缩写、拆散、前后加字或另造口号。"
            + (f"指定 IP 是“{presenter}”，必须准确保留，不能换成别的名字。" if presenter else "")
        )
    elif presenter:
        presenter_rule = (
            f"- 用户明确提供的 IP 是“{presenter}”：结尾必须准确出现这个名字，并自然带出下一部、下期或下次继续见的期待；"
            "句子由本片语气决定，不套统一口号。"
        )
    else:
        presenter_rule = (
            "- 本次没有提供署名/IP或固定收尾：不得编造主播名、账号名或自我介绍，也不得自造品牌口号；"
            "结尾仍须完成二选一表态和祝福，但无署名追更不是必写项。"
        )
    benchmark = str(benchmark_method_context or "").strip()
    benchmark_rule = (
        "- 下面的 benchmark_method_context 只提供参考稿如何从细节推出个人理解的方法。"
        "只学证据选择、解释路径和观点增量，不复制其中原句、人物、片名、事实或固定结构：\n"
        "<benchmark_method_context>\n"
        f"{benchmark}\n"
        "</benchmark_method_context>"
        if benchmark
        else "- 本次没有额外方法卡，也必须独立完成具体证据、关系或机制解释与作者个人判断，不能用通用感悟代替。"
    )
    return f"""【电影专用结尾合同】
- 这是正文之后新增的完整电影结尾，目标约 {spec['target_chars']} 字；先把故事完整收住，再自然控制篇幅。另起一段，但不要写标题或步骤名。不要为了卡字数删结局，也不要因为略长而截断、重写或补写。
- 必须完整阅读全部正文。先把片尾尚未交代完的硬事实、人物最终选择、责任归属和人物状态说完整；不能用“付出代价”“得到救赎”这类模糊词替代自首、入狱、离开、留下等正文已经写明的结果。
- 只有确认更晚的片尾硬事实已经全部交代后，才能逐字写“{_STORY_CLOSE_TRANSITION}”作为剧情退场和影评之间的承接；它不能出现在结尾首句，更不能卡在仍未说完的终局事实之前。
- 退场承接之后必须形成一条只属于本片的作者解释命题：用正文一至两处具体动作、对白、物件、选择或后果作证据，解释这些细节共同暴露的关系、心理、权力或价值机制，再用“我觉得、我认为、在我看来”等自然第一人称明确说出你对这部电影的个人理解。
- 个人见解必须给观众增加一层仅复述剧情得不到的理解，并能回指前面的具体证据；如果换掉片名和人物仍然成立，就是无效的万能鸡汤。证据、解释和作者判断要自然推进，不输出步骤名，也不拼成整齐模板。
- 在个人理解之后写一句长在本片人物选择和代价上的收束句；它可以有金句力度，但不能另起空泛的人性、命运、亲情或正义口号。
- 现实提醒、观众提问、祝福和追更感可以按本片情绪自然选用；它们不是逐项必填清单。若写，只选最合适的一种并接住当前故事，不要为凑模块生硬堆叠，也不要写“评论区、点赞、关注”等诱导口令。
{benchmark_rule}
{presenter_rule}
- 片名可在确有表达价值时自然提一次。
- 除用户明确指定的固定收尾外，不要自造“电影会散场”“把电影多看一层”“不急着下结论”等品牌宣言。
- 禁止输出“影评感悟、观后感、金句收尾、现实教育、情感升华、固定收尾、IP追更收尾策略池”等后台词。"""


def _resolve_benchmark_method_context(context, stage="ending") -> str:
    """Load bundled method cards unless a caller explicitly overrides them."""

    values = dict(context or {})
    for key in ("benchmark_method_context", "benchmarkMethodContext"):
        if key in values:
            return str(values.get(key) or "").strip()

    from shuying_app.features.builtin_analysis_library import (
        build_builtin_analysis_method_instruction,
    )

    # Intentionally do not catch loader errors. The authoritative library may
    # not be substituted, regenerated, retried or silently ignored.
    return build_builtin_analysis_method_instruction(stage)


def validate_movie_ending_text(text, component, context=None):
    ending = clean_movie_ending_text(text)
    if not ending:
        raise RuntimeError("电影专用结尾为空。")
    compact = re.sub(r"\s+", "", ending)
    context = dict(context or {})
    presenter_name = str(context.get("presenter_name") or "").strip()
    body_text = str(context.get("body_text") or context.get("bodyText") or "").strip()
    body_text = _body_before_existing_ending(body_text, ending)
    fixed_ending = _movie_fixed_ending_from_context(context, presenter_name)

    reasons = []
    if body_text and not movie_ending_bridge_has_body_anchor(ending, body_text):
        reasons.append("结尾整段没有接住正文最后已经发生的人物、动作或结果")
    story_close_index = ending.find(_STORY_CLOSE_TRANSITION)
    if story_close_index < 0:
        reasons.append(f"结尾缺少约定的剧情退场承接“{_STORY_CLOSE_TRANSITION}”")
    else:
        factual_prefix = ending[:story_close_index].strip()
        reflective_suffix = ending[story_close_index + len(_STORY_CLOSE_TRANSITION) :].strip()
        if not factual_prefix or (
            body_text and not movie_ending_bridge_has_body_anchor(factual_prefix, body_text)
        ):
            reasons.append("没有在‘故事到这里就结束了’之前完整接住片尾硬事实")
        if not _PERSONAL_INTERPRETATION_RE.search(reflective_suffix):
            reasons.append("‘故事到这里就结束了’之后缺少明确第一人称观后理解")
    if not movie_ending_has_personal_evidence_chain(ending, body_text):
        reasons.append("结尾没有形成‘具体剧情证据→关系或机制解释→作者个人判断’的本片专属见解链")
    rating_issue = _movie_rating_validation_issue(ending, context.get("rating_context") or {})
    if rating_issue:
        reasons.append(rating_issue)
    if presenter_name:
        if presenter_name not in ending:
            reasons.append(f"结尾没有自然出现 IP“{presenter_name}”")
        if fixed_ending and not ending.endswith(fixed_ending):
            reasons.append("结尾没有逐字保留用户指定的固定收尾")
        elif not fixed_ending and not movie_ending_has_ip_follow_pair(ending, presenter_name):
            reasons.append("IP 附近缺少下一部、下期或下次再见的追更期待")
    else:
        invented = find_unrequested_movie_ip(ending, body_text)
        if invented:
            reasons.append(f"结尾在未提供署名时编造了 IP：{invented}")
        if fixed_ending and not ending.endswith(fixed_ending):
            reasons.append("结尾没有逐字保留用户指定的固定收尾")
    if _AI_BRAND_SLOGAN_RE.search(compact) and not (
        fixed_ending and ending.endswith(fixed_ending)
    ):
        reasons.append("结尾使用了用户没有指定的 AI 式品牌宣言")
    if _INTERNAL_ENDING_TERMS_RE.search(compact):
        reasons.append("结尾出现内部提示词术语")
    if re.search(
        r"(《[^》]{1,40}》讲的(?:就是|是|正是)|这部(?:片|电影|作品)讲的是|这就是(?:这种|一个|一场)|这才是.{0,12}核心|表面上.{0,80}本质上)",
        compact,
    ):
        reasons.append("成稿出现提示词公式化总结句")
    if reasons:
        raise RuntimeError("；".join(reasons))
    return ending


def build_movie_ending_messages(script_text, component, context=None):
    script = prepare_movie_body_for_dedicated_ending(script_text)
    if not script:
        raise ValueError("当前正文为空，无法生成电影专用结尾。")
    spec = get_movie_ending_spec(component)
    context = dict(context or {})
    movie_name = str(context.get("movie_name") or "这部作品").strip().strip("《》") or "这部作品"
    presenter_name = str(context.get("presenter_name") or "").strip()
    fixed_ending = _movie_fixed_ending_from_context(context, presenter_name)
    benchmark_method_context = _resolve_benchmark_method_context(context, "ending")
    rating_context = context.get("rating_context") or {}
    selected_rating = get_verified_movie_rating_selection(rating_context)
    rating_requirement = (
        f"- 已有可靠评分：必须准确写出已核实{get_movie_rating_platform_name(selected_rating)}评分 "
        f"{selected_rating.get('rating')}，并紧接‘我觉得/我觉着’说明这个分数与本片观感的关系。\n"
        if selected_rating
        else ""
    )
    ending_contract = build_movie_ending_structure_instruction(
        component,
        presenter_name,
        fixed_ending_text=fixed_ending,
        benchmark_method_context=benchmark_method_context,
    )
    ending_tail = movie_ending_tail_excerpt(script, 5)
    system = (
        "你是影视解说文案的专职电影结尾撰稿人。"
        "本任务只负责给已完成的剧情正文追加电影专用结尾。"
        "必须完整阅读正文，只使用正文已经出现的事实、人物关系、选择后果和情绪结果。"
        "生成前先在内部找出能够支撑作者个人理解的具体细节与因果链；不要输出分析清单。"
        "新增结尾必须先完整接住正文最后三至五句的片尾硬事实，再写约定退场语，然后从全片具体证据推出关系或机制解释和作者判断。"
        "不要补写正文，不要改写正文，不要输出标题、解释、Markdown、审稿过程或字数说明。"
    )
    user = f"""请单独生成{spec['label']}。

{ending_contract}

补充证据要求：
{rating_requirement}- 片名为《{movie_name}》，可在确有表达价值时自然提一次，不强制点题。
- 只输出新增结尾，不重复正文，不解释过程。

【正文最后五句：结尾整段必须据此承接】
{ending_tail}

片名：{movie_name}
署名/IP：{presenter_name or "未提供"}

【当前已完成正文】
{script}
"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def generate_movie_ending(api, ai_manager_factory, model, script_text, component, context=None):
    spec = get_movie_ending_spec(component)
    ending_contract = get_ending_contract(component, "movie")
    manager = ai_manager_factory(api)
    response = manager.chat(
        build_movie_ending_messages(script_text, component, context=context),
        model=str(model or "").strip(),
        retries=0,
        retry_delays=(),
        task_kind=spec["task_kind"],
        output_length_contract=build_ending_output_length_contract(
            ending_contract,
            task_kind=spec["task_kind"],
            source="script_workspace_movie_ending",
        ),
    )
    ending = clean_movie_ending_text(api.extract_text(response))
    if not ending:
        raise RuntimeError("电影专用结尾单次生成没有返回结尾正文，任务失败，不会交付缺少结尾的成稿。")
    validation_context = dict(context or {})
    validation_context.setdefault("body_text", script_text)
    try:
        return validate_movie_ending_text(ending, component, context=validation_context)
    except RuntimeError as error:
        raise GeneratedEndingRejectedError(
            "电影专用结尾单次生成未通过内容、事实或长度验收，任务失败，不会交付缺少结尾的成稿。"
            f"问题：{error}",
            generated_text=ending,
            ending_type="movie",
            validation_error=str(error),
        ) from error

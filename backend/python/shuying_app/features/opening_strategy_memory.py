# -*- coding: utf-8 -*-
"""Opening strategy library, fatigue memory, and prompt helpers.

This module is intentionally independent from video recognition. It guides
script-writing prompts for selected, hot-wash, and two-in-one movie scripts.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from shuying_app.config import paths as runtime_paths
from shuying_app.features.script_workspace.opening_contract import resolve_opening_length_plan
from shuying_app.features.style_memory.trusted_profile import build_trusted_style_instruction


MEMORY_DIR = runtime_paths.runtime_state_dir() / "opening_strategy_memory"
MEMORY_PATH = MEMORY_DIR / "opening_history.json"
MAX_RECORDS = 80
MEMORY_VERSION = 2
TRACE_KEYS = ("触发证据", "证据跨度", "推理过程", "得出判断", "观众收益", "表达特征")


OPENING_STRATEGIES: tuple[tuple[str, str], ...] = (
    ("对白开头", "只在用户手动选择时使用真实 [角色名] 台词开头；对白后按参考样本自然接住人物关系、动作后果或现场压力。"),
    ("高能事件式", "直接把最有冲击且可核实的事件放在前面，让事件本身和随后的局势变化形成停留。"),
    ("反差式", "从人物身份、处境、行为或结果之间的真实反差切入，展开方式服从参考样本和当前剧情。"),
    (
        "悬念式",
        "先放出一条具体但未完全展开的事实、动作、关系或后果，让正文接着展开；"
        "也可以从完整正文的核心矛盾提炼一组围绕同一命题的递进悬念，但不在开头公布答案。",
    ),
    ("代入式", "把观众放进角色身份或具体情境里，呈现真实选择压力，句式跟随参考样本。"),
    ("冲突式", "一开头就摆出双方矛盾或正在发生的对抗，让冲突自然推动正文。"),
    ("结果倒推式", "先给一个可核实的后果或结果画面，再沿当前剧情自然回到发生过程。"),
    (
        "金句观点式",
        "先给一句有态度的主题判断，也可以把作者判断写成贴住本篇核心矛盾的主题追问；"
        "随后必须用人物处境、选择、关系或后果托住观点，不能写成脱离当前故事的万能总结。",
    ),
    ("人物标签式", "先给主角一个鲜明处境标签，再落到把他推到这个局面的真实事件。"),
    ("新闻播报式", "像真实事件通报一样开场，直接交代已核实的事件及其影响。"),
    ("情绪痛点式", "从观众能共情的损失、亲情、背叛或失控切入，再落到人物承受的压力或选择。"),
    ("名场面式", "直接选影片里最有记忆点的画面作为开头，并把画面背后的悬念留给正文。"),
    ("宿命感开头", "适合兄弟反目、复仇、悲剧、命运错位类故事，从已经形成的旧账、关系或后果切入。"),
    (
        "疑问钩子式",
        "用具体到人物处境、选择、关系或证据的问题制造停留；可以围绕同一主题写一至三个递进疑问，"
        "问题必须由完整正文支撑且不能马上回答。",
    ),
    ("爽点开头", "先写主角强势反击、公开宣战或局势翻盘的爽点，再接住已经显现的局势与代价。"),
    ("黑化开头", "适合主角从克制走向极端、从正常生活滑向失控的故事，呈现变化中的关键状态或后果。"),
    ("人情世故式", "从人物关系、潜台词、恩怨和面子里切入，让这笔关系账自然进入正文。"),
    ("危机倒计时式", "从已经逼近的期限、追捕、暴露或不可逆节点切入；时间必须有证据，重点呈现期限怎样挤压人物。"),
    ("异常现象式", "先呈现一个反常却可核实的现象，再把原因留给正文，不能为了猎奇扩大事实。"),
    ("关键物件式", "用贯穿剧情的物件、信件、照片、钥匙、武器或礼物立钩子，再自然落到它带来的人物关系变化。"),
    ("欲望落差式", "从人物最想得到的东西和现实处境之间的落差切入，呈现他正在承受或即将面对的代价。"),
    ("人生低谷式", "先把人物最狼狈、最孤立或退无可退的状态放出来，再回到他是怎样一步步走到这里。"),
    ("选择代价式", "先预告一项真实选择会带来的两面代价，让选择过程沿正文展开。"),
    ("关系反转式", "从亲人、爱人、搭档或敌人之间已经发生的身份与立场反转切入，再回溯裂缝从何而来。"),
    ("背叛切入式", "从一次可核实的背叛、隐瞒或失信切入，但不提前泄露完整动机与结局。"),
    ("守护关系式", "从人物拼命守住的人、承诺或生活切入，让观众先看见他最怕失去什么。"),
    ("群像对照式", "用同一压力下两个人或两组人的不同选择制造对照，最多保留一组主对照，不能变成人物名单。"),
    ("道德困局式", "把影片真实存在的伦理两难说清，让两个选项都承担代价，不做脱离剧情的价值审判。"),
    ("误判纠正式", "先说观众或人物最容易相信的表象，再用一条已核实反常证据推翻它，后文继续展开被推翻后的事实。"),
    ("无声动作式", "从一个没有对白却改变局势的动作或反应切入，用动作后果代替夸张形容。"),
    ("世界规则式", "适合犯罪、科幻、奇幻、行业或特殊环境故事，先交代一条决定人物命运的真实规则，再落到违反规则的人。"),
    ("时代地域式", "从有证据的时代或地域压力缩到具体人物处境；年份、地点必须来自材料，不能写成百科前言。"),
    ("旁观者视角式", "从反派、证人、家属或局外人看见的异常切入，只使用材料已有视角，不凭空新增叙述者。"),
)

STRATEGY_NAMES = tuple(name for name, _desc in OPENING_STRATEGIES)
AUTO_OPENING_STRATEGY_NAMES = tuple(
    name for name in STRATEGY_NAMES if name != "对白开头"
)
OPENING_STRATEGY_DESCRIPTIONS = dict(OPENING_STRATEGIES)
MOVIE_SUSPENSE_STYLE_DESCRIPTION = (
    "先用最低必要背景把整部电影的核心矛盾立住，再在动态IP承接前写二至四个围绕同一命题的递进问句；"
    "钩子主体只提出未知，必要事实只能作为问句里的最小前提，不得用独立陈述句提前交代后续证据链、"
    "人物行动结果、关键反转或结局，也不能先压缩案情再补一个问号；即使整句是问句，也不得把已经揭晓的"
    "行动、证据结论、人物身份或结局藏进问句前提。"
)

_TV_STYLE_DETAIL_SUFFIXES = {
    "悬念式": (
        "电视剧可以把完整正文里的核心矛盾提炼成主题追问：先用人物真实存在的处境、关系或选择把问题立住，"
        "再用一至三个围绕同一命题的递进疑问扩大悬念；不必拘泥于正文首场，也不要在开头给出答案。"
    ),
    "疑问钩子式": (
        "电视剧允许用一至三个围绕同一核心命题的递进问题制造停留。问题可以追问金钱、正义、亲情、信任等主题，"
        "但必须由本集已有的人物处境、选择、关系或证据托住，不能脱离当前故事空问。"
    ),
    "金句观点式": (
        "电视剧允许先提出作者对本集核心矛盾的主题判断，也可以把判断写成主题追问；随后用人物真实存在的处境、"
        "选择、关系或后果托住这个观点，不要求个人见解只能解释正文首场的某一个动作。"
    ),
}

MOJIBAKE_STYLE_ALIASES = {
    "�԰׿�ͷ": "对白开头",
    "����ͷ": "对白开头",
    "�Զ�ѡ��": "",
    "自动选择": "",
    # 用户常用“悬疑式”描述同一种电影问句入口；统一归一到产品规范名，
    # 避免外层误判为手选、内层却因不认识该值而退回自动选择。
    "悬疑式": "悬念式",
}


def normalize_opening_style_name(style: str) -> str:
    style = str(style or "").strip()
    if not style:
        return ""
    if style in MOJIBAKE_STYLE_ALIASES:
        return MOJIBAKE_STYLE_ALIASES[style]
    if style in STRATEGY_NAMES:
        return style
    for name in STRATEGY_NAMES:
        if name in style:
            return name
    if "对白" in style or "台词" in style:
        return "对白开头"
    return style


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _opening_contract_for_mode(mode: str, source_text: str = ""):
    mode_value = str(mode or "").strip().lower()
    component = (
        "merge"
        if mode_value.startswith("merge")
        else ("selected" if mode_value.startswith("selected") else "wash")
    )
    opening_type = "movie" if "movie" in mode_value else "tv"
    return resolve_opening_length_plan(
        source_text,
        component,
        context={"opening_type": opening_type},
    )


def _format_opening_strategy_description(description: str, contract) -> str:
    return str(description or "").format(
        opening_min=contract.min_chars,
        opening_max=contract.max_chars,
        opening_target=contract.target_chars,
    )


def _clean_reference_line(text: str, mode: str = "") -> str:
    del mode
    value = str(text or "").strip()
    if not value:
        return ""
    # Never pass sample sentences, titles or character names back into the
    # writer.  Only already-anonymized reasoning traces are accepted here.
    if "匿名策略链" in value and all(key in value for key in TRACE_KEYS):
        return (
            value.replace("不报片名不寒暄", "内容钩子先于署名承接")
            .replace("短句口播", "完整自然句口播")
        )
    if "�" in value or "ѧϰ" in value:
        return ""
    return ""


def build_anonymous_opening_trace(opening: str, mode: str = "") -> dict[str, str]:
    """Turn an opening into a reusable reasoning trace without retaining text."""

    value = str(opening or "").strip()
    compact = _compact(value)
    strategy = classify_opening_strategy(value)
    is_movie_opening = "movie" in str(mode or "").strip().lower()
    if re.match(r"^\s*\[[^\]\r\n]{1,24}\]", value):
        trigger = "由同场连续对白里的立场冲突触发"
    elif re.search(r"[？?]|(?:为什么|为何|究竟|到底|怎么会)", compact):
        trigger = "由贴住当前剧情的具体疑问触发"
    elif re.search(r"(?:却|反而|偏偏|竟然|看似|不是.+而是)", compact):
        trigger = "由身份、行为与结果之间的反差触发"
    else:
        trigger = "由可核实的高价值画面或人物压力触发"

    if strategy == "对白开头":
        reasoning = "先用同场真实对白立住现场，再按样本原有方式接住人物关系、动作后果或场面压力"
    elif strategy == "疑问钩子式":
        reasoning = "从当前剧情中提炼一个具体疑问作为入口，并让后文承接这条悬念"
    elif strategy in {"结果倒推式", "名场面式", "高能事件式", "爽点开头", "无声动作式"}:
        reasoning = "先呈现可核实的结果、名场面或动作，再按当前剧情和参考样本自然承接"
    elif strategy in {"反差式", "关系反转式", "群像对照式", "误判纠正式", "欲望落差式"}:
        reasoning = "先呈现身份、关系、行为或结果之间的真实差异，再沿当前剧情展开"
    elif strategy in {"关键物件式", "世界规则式", "时代地域式", "新闻播报式"}:
        reasoning = "从可核实的物件、规则、环境或事件事实进入，再落到被它影响的人物"
    elif strategy in {"情绪痛点式", "人生低谷式", "宿命感开头", "守护关系式"}:
        reasoning = "从人物已经承受的情绪、处境或关系压力进入，让后文继续呈现变化"
    else:
        reasoning = "从当前剧情最有表现力的事实、动作、冲突或人物处境进入，并沿参考样本的节奏承接"

    expression_bits = ["完整句口播", "具体名词和动作", "内容钩子先于署名承接"]
    if re.search(r"[？?]|(?:为什么|为何|究竟|到底)", value):
        expression_bits.append("具体疑问")
    if re.search(r"(?:却|反而|偏偏|竟然|不是.+而是)", compact):
        expression_bits.append("关系或结果反差")
    if re.match(r"^\s*\[[^\]\r\n]{1,24}\]", value):
        expression_bits.append("同场真实对白")
    return {
        "触发证据": trigger,
        "证据跨度": (
            "完整电影正文的贯穿主线到正文开场锚点"
            if is_movie_opening
            else "完整电视剧正文中相隔较远的可验证节点"
        ),
        "推理过程": reasoning,
        "得出判断": f"适合采用{strategy}的观看入口，但不继承样本措辞、角色、作品名或篇章外形",
        "观众收益": (
            "先进入全片最有吸引力的事件、关系或人物压力，同时给后文留出展开空间"
            if is_movie_opening
            else "零前情也能进入当前人物局面，同时给后文留出自然展开空间"
        ),
        "表达特征": "、".join(expression_bits),
    }


def format_anonymous_opening_trace(trace: dict[str, str]) -> str:
    trace = trace if isinstance(trace, dict) else {}
    values = [f"{key}={str(trace.get(key) or '').strip()}" for key in TRACE_KEYS]
    return "- 匿名策略链：" + "；".join(values)


def build_recent_anonymous_opening_trace_instruction(mode: str = "", limit: int = 4) -> str:
    rows = _recent_records(mode, limit=max(int(limit or 4), 1))
    traces = []
    seen = set()
    for row in reversed(rows):
        trace = row.get("trace") if isinstance(row.get("trace"), dict) else {}
        if not trace:
            continue
        line = (
            format_anonymous_opening_trace(trace)
            .replace("不报片名不寒暄", "内容钩子先于署名承接")
            .replace("短句口播", "完整自然句口播")
        )
        if line in seen:
            continue
        seen.add(line)
        traces.append(line)
        if len(traces) >= int(limit or 4):
            break
    if not traces:
        return ""
    return (
        "以下只保存匿名推理链；禁止继承原句、角色、片名、固定开头和段落数量。\n"
        + "\n".join(traces)
    )


def _sanitize_memory_record(row: dict) -> dict | None:
    if not isinstance(row, dict):
        return None
    mode = str(row.get("mode") or "").strip()
    strategy = str(row.get("strategy") or "").strip()
    family = str(row.get("pattern_family") or strategy).strip()
    trace = row.get("trace") if isinstance(row.get("trace"), dict) else {}
    if not trace:
        legacy_opening = str(row.get("opening") or "").strip()
        if not legacy_opening:
            return None
        trace = build_anonymous_opening_trace(legacy_opening, mode=mode)
        strategy = strategy or classify_opening_strategy(legacy_opening)
        family = family or classify_opening_pattern_family(legacy_opening)
    clean_trace = {key: str(trace.get(key) or "").strip() for key in TRACE_KEYS}
    if not all(clean_trace.values()):
        return None
    return {
        "created_at": str(row.get("created_at") or "").strip(),
        "mode": mode,
        "strategy": strategy or "自动归纳",
        "pattern_family": family or strategy or "自动归纳",
        "trace": clean_trace,
    }


def _read_memory() -> list[dict]:
    try:
        data = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    rows = data.get("records") if isinstance(data, dict) else data
    if not isinstance(rows, list):
        return []
    sanitized = [item for item in (_sanitize_memory_record(row) for row in rows) if item]
    version = int(data.get("version") or 0) if isinstance(data, dict) else 0
    if version != MEMORY_VERSION or sanitized != rows:
        _write_memory(sanitized)
    return sanitized


def _write_memory(records: list[dict]) -> None:
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    sanitized = [item for item in (_sanitize_memory_record(row) for row in records) if item]
    payload = {"version": MEMORY_VERSION, "records": sanitized[-MAX_RECORDS:]}
    MEMORY_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def classify_opening_strategy(opening: str) -> str:
    text = _compact(opening)
    if not text:
        return "人物标签式"
    first_line = next((line.strip() for line in str(opening or "").splitlines() if line.strip()), "")
    if re.match(r"^\[[^\]\r\n]{1,16}\]\s*\S+", first_line):
        return "对白开头"
    if re.search(r"(如果你是|假如你是|要是你是|换成你|试想一下|想象一下|你试着想)", text):
        return "代入式"
    if re.search(r"(倒计时|只剩|最后.{0,6}(?:天|小时|分钟)|期限|来不及)", text):
        return "危机倒计时式"
    if re.search(r"(照片|钥匙|信封|信件|戒指|箱子|录音|日记|礼物|武器)", text):
        return "关键物件式"
    if re.search(r"(最想|想要|渴望|梦寐以求|求而不得)", text):
        return "欲望落差式"
    if re.search(r"(最低谷|一无所有|无路可退|众叛亲离|最狼狈)", text):
        return "人生低谷式"
    if re.search(r"(代价|无论选|两边|两条路|选择意味着)", text):
        return "选择代价式"
    if re.search(r"(背叛|出卖|隐瞒|失信)", text):
        return "背叛切入式"
    if re.search(r"(守住|保护|护着|不肯失去|承诺)", text):
        return "守护关系式"
    if re.search(r"(同样|一个选择|另一个|两个人|他们分别)", text):
        return "群像对照式"
    if re.search(r"(该不该|救谁|牺牲谁|两难|道德)", text):
        return "道德困局式"
    if re.search(r"(所有人都以为|起初以为|看错|误判|真以为)", text):
        return "误判纠正式"
    if re.search(r"(规矩|规则|禁令|唯一条件|在这里)", text):
        return "世界规则式"
    if re.search(r"(?:19|20)\d{2}年|年代|城里|小镇|边境|战乱", text):
        return "时代地域式"
    if re.search(r"(一个男人|一个女人|一个父亲|一个母亲|一个孩子|这个男人|这个女人)", text):
        return "人物标签式"
    if re.search(r"(新闻|警方|全城|震动|公开|悬赏|通报|报道|一则)", text):
        return "新闻播报式"
    if re.search(r"(最后|最终|结局|多年后|回到|倒回|这一切都要从)", text):
        return "结果倒推式"
    if re.search(r"(兄弟|仇人|命运|宿命|多年旧账|旧账)", text):
        return "宿命感开头"
    if re.search(r"(白天|晚上|表面|背地|看起来|实际上|却|反差)", text):
        return "反差式"
    if re.search(r"(为什么|到底|谁能想到|没人想到|可没人想过)", text):
        return "悬念式"
    if re.search(r"(对上|反目|开枪|追着|撕破脸|矛盾|冲突)", text):
        return "冲突式"
    if re.search(r"(悬赏|宣战|砸出|反击|翻盘|不忍了)", text):
        return "爽点开头"
    if re.search(r"(疯了|黑化|失控|极端|彻底变了)", text):
        return "黑化开头"
    if re.search(r"(关系|面子|恩情|兄弟情|潜台词|人情)", text):
        return "人情世故式"
    if re.search(r"(最|真正|有些人|不是.+而是|这件事)", text):
        return "金句观点式"
    if re.search(r"(雨夜|出租屋|走廊|病房|地铁|赛车场|房间|门口|电话)", text):
        return "名场面式"
    if re.search(r"(突然|开局|这天|刚一|冲进|赶到|电话)", text):
        return "高能事件式"
    return "人物标签式"


def classify_opening_pattern_family(opening: str) -> str:
    text = _compact(opening)
    if re.search(r"(如果你是|假如你是|要是你是|换成你)", text):
        return "如果你是结构"
    if re.search(r"(试想一下|想象一下|你试着想|想一想)", text):
        return "试想一下结构"
    if re.search(r"(一个男人|一个女人|一个父亲|一个母亲|一个孩子)", text):
        return "一个人结构"
    return classify_opening_strategy(opening)


def infer_opening_strategy_candidates(source_text: str, original_opening: str = "") -> list[str]:
    text = _compact(source_text)
    candidates: list[str] = []
    if str(original_opening or "").strip():
        candidates.extend(["对白开头", "名场面式"])
    checks: tuple[tuple[str, str], ...] = (
        ("新闻播报式", r"(警方|警察|犯罪|悬赏|毒贩|富豪|全城|公开|调查|案件|通报)"),
        ("冲突式", r"(兄弟|仇人|反目|对峙|开枪|追着|背叛|矛盾|争吵)"),
        ("宿命感开头", r"(二十年|多年|命运|宿命|复仇|兄弟|父亲|儿子|妻子)"),
        ("名场面式", r"(雨夜|出租屋|赛车场|地铁|病房|走廊|房间|电话|车窗)"),
        ("结果倒推式", r"(最后|结局|最终|真相|坠楼|丧命|下场|代价)"),
        ("反差式", r"(白天|晚上|富豪|慈善|洗白|上岸|表面|背地|却|竟然)"),
        ("代入式", r"(你是|如果|假如|换成你|试想|想象|选择|怎么办|该不该|救谁)"),
        ("情绪痛点式", r"(父亲|母亲|孩子|妻子|爱人|崩溃|失望|绝望|痛苦)"),
        ("爽点开头", r"(悬赏|宣战|反击|砸出|翻盘|报复|追着)"),
        ("黑化开头", r"(疯|失控|极端|黑化|崩溃|逼上绝路)"),
        ("人情世故式", r"(叔叔|兄弟情|恩情|面子|社团|江湖|关系|潜台词)"),
        ("疑问钩子式", r"(为什么|怎么办|选择|到底|谁|真相)"),
        ("危机倒计时式", r"(倒计时|期限|只剩|来不及|追捕|暴露)"),
        ("异常现象式", r"(异常|反常|怪事|从未|突然|竟然)"),
        ("关键物件式", r"(照片|钥匙|信封|信件|戒指|箱子|录音|日记|礼物|武器)"),
        ("欲望落差式", r"(想要|渴望|梦想|求而不得|一无所有)"),
        ("人生低谷式", r"(低谷|无路可退|众叛亲离|破产|落魄|孤立)"),
        ("选择代价式", r"(选择|代价|牺牲|失去|放弃|承担)"),
        ("关系反转式", r"(关系|爱人|搭档|亲人|敌人|反目|立场)"),
        ("背叛切入式", r"(背叛|出卖|隐瞒|失信|欺骗)"),
        ("守护关系式", r"(守住|保护|承诺|不肯失去|家人|孩子)"),
        ("群像对照式", r"(两个人|众人|所有人|分别|各自|同样)"),
        ("道德困局式", r"(两难|该不该|救谁|牺牲谁|良心|底线)"),
        ("误判纠正式", r"(误会|误判|以为|表象|看错|原来)"),
        ("无声动作式", r"(沉默|转身|放下|捡起|关门|跪下|拥抱)"),
        ("世界规则式", r"(规则|规矩|禁令|制度|游戏|世界|行业)"),
        ("时代地域式", r"((?:19|20)\d{2}年|年代|战乱|边境|小镇|城市)"),
        ("旁观者视角式", r"(证人|旁观|家属|邻居|警察|反派|局外人)"),
    )
    for name, pattern in checks:
        if re.search(pattern, text):
            candidates.append(name)
    if not candidates:
        candidates.extend(["高能事件式", "人物标签式", "悬念式", "反差式"])
    unique: list[str] = []
    for item in candidates:
        if item not in unique:
            unique.append(item)
    for fallback in ("高能事件式", "悬念式", "人物标签式", "金句观点式", "名场面式"):
        if len(unique) >= 6:
            break
        if fallback not in unique:
            unique.append(fallback)
    return unique[:8]


def _tv_opening_style_description(style_name: str) -> str:
    description = str(OPENING_STRATEGY_DESCRIPTIONS.get(style_name) or "").strip()
    detail = str(_TV_STYLE_DETAIL_SUFFIXES.get(style_name) or "").strip()
    if description and detail:
        return f"{description}{detail}"
    return description or detail


def build_tv_opening_style_instruction(body_text: str, preferred_style: str = "") -> str:
    """Route a TV opening through exactly one built-in style.

    Manual selection exposes only the selected style. Automatic selection lets
    the writer compare the complete built-in library after reading the complete
    body, while lexical candidates remain hints rather than a reduced menu.
    This helper only supplies writing guidance; it does not validate, reject or
    alter delivery behavior.
    """

    body = str(body_text or "").strip()
    normalized_style = normalize_opening_style_name(preferred_style)
    common_boundary = (
        "内容事实边界：人物、身份、关系、处境、动作、对白、数字、证据和结果只能来自完整电视剧正文。"
        "可以从完整正文提炼一条主题判断或主题追问作为观看角度，不要求只解释正文首场的一个动作；"
        "但主题必须由本集已有的人物处境、选择、关系或后果支撑。不得编造材料外事实，不得借用下一集或全剧结局，"
        "也不得把完整剧情过程压缩成开头梗概。主题递进疑问不属于剧情压缩；剧情压缩是把多个后续剧情节点或"
        "连续剧情事件提前讲完，而不是围绕同一核心矛盾提出层层推进的问题。"
    )
    one_style_rule = (
        "最终成稿只执行一种进入风格。不能把两种以上风格的结构、入口或句壳拼在一起，"
        "也不要在成稿中输出风格名、选型过程或比较结果。每一行都要保持可直接口播的完整自然句；"
        "不要把完整自然句拆成单字、两三个字或碎片成行。"
    )

    if normalized_style in STRATEGY_NAMES:
        description = _tv_opening_style_description(normalized_style)
        return (
            "【电视剧开头风格路由：用户手动选择】\n"
            f"用户已手动选择电视剧补开头风格“{normalized_style}”。\n"
            f"该风格完整内置说明：{description}\n"
            f"本次必须严格按“{normalized_style}”进入：首段的核心入口、信息组织和悬念手法都服从上述说明，"
            "不得改选其他风格，也不得借用其他风格的结构进行混搭。\n"
            f"{common_boundary}\n"
            f"{one_style_rule}"
        )

    inferred = [
        name
        for name in infer_opening_strategy_candidates(body)
        if name in AUTO_OPENING_STRATEGY_NAMES
    ]
    inferred_text = "、".join(inferred) if inferred else "暂无；仍须比较完整风格库"
    library = "\n".join(
        f"- {name}：{_tv_opening_style_description(name)}"
        for name in AUTO_OPENING_STRATEGY_NAMES
    )
    return (
        "【电视剧开头风格路由：自动选择】\n"
        "先完整阅读电视剧正文，识别本集最值得前置的核心矛盾、人物压力、关系变化、选择代价或信息缺口。\n"
        f"根据完整正文的词义初筛，可优先核对：{inferred_text}。这只是核对顺序，不是候选限制；"
        "仍须逐一比较下面的完整内置风格库。\n"
        "完整内置风格库：\n"
        f"{library}\n"
        "比较全部风格与完整正文的匹配度后，最终只能选择并执行其中一种最贴合的进入风格；"
        "若多个风格都成立，以最能承载本集核心矛盾且最少泄露后续剧情的一种为准。\n"
        f"{common_boundary}\n"
        f"{one_style_rule}"
    )


def _recent_records(mode: str = "", limit: int = 10) -> list[dict]:
    records = _read_memory()
    if mode:
        records = [row for row in records if row.get("mode") == mode]
    return records[-limit:]


def build_fatigue_instruction(mode: str = "", limit: int = 8) -> str:
    recent = _recent_records(mode, limit=limit)
    if not recent:
        return "最近暂无稳定开头策略记忆：本次按当前剧情选择最贴合的开头结构。"
    families = [str(row.get("pattern_family") or row.get("strategy") or "").strip() for row in recent]
    families = [item for item in families if item]
    counts = Counter(families)
    tired = [name for name, count in counts.items() if count >= 2]
    last = families[-1] if families else ""
    if last and last not in tired:
        tired.append(last)
    recent_text = "、".join(families[-5:])
    if not tired:
        return f"最近开头结构记录：{recent_text}。本次不要机械复刻上一稿句式。"
    tired_text = "、".join(tired[:4])
    return (
        f"最近开头结构记录：{recent_text}。\n"
        f"疲劳降权：{tired_text} 最近使用较多或刚刚用过，它们不是禁用项；"
        "如果用户明确要求或当前影片特别适合，可以继续用，但默认优先换成其他同样贴剧情的结构。"
    )


def build_opening_strategy_instruction(
    source_text: str,
    original_opening: str = "",
    *,
    mode: str = "",
    length_instruction: str = "",
    opening_length_plan=None,
    reference_lines: Iterable[str] | None = None,
    preferred_style: str = "",
) -> str:
    mode_value = str(mode or "").strip().lower()
    is_movie_opening = "movie" in mode_value
    normalized_style = normalize_opening_style_name(preferred_style)
    manual_style = normalized_style if normalized_style in STRATEGY_NAMES else ""
    # The outer opening contract may already have planned a source-aware movie
    # target. Reuse that exact plan so one model prompt cannot contain two
    # different dynamic targets (for example 215 here and 220 outside).
    opening_contract = opening_length_plan or _opening_contract_for_mode(mode, source_text)
    opening_label = "电影补开头" if is_movie_opening else "电视剧补开头"
    strategy_descriptions = {
        name: _format_opening_strategy_description(
            MOVIE_SUSPENSE_STYLE_DESCRIPTION
            if is_movie_opening and name == "悬念式"
            else desc,
            opening_contract,
        )
        for name, desc in OPENING_STRATEGIES
    }
    candidates = infer_opening_strategy_candidates(source_text, original_opening)
    if manual_style:
        candidates = [manual_style] + [item for item in candidates if item != manual_style]
    else:
        candidates = [item for item in candidates if item in AUTO_OPENING_STRATEGY_NAMES]

    if not is_movie_opening:
        style_route = build_tv_opening_style_instruction(source_text, manual_style)
    elif manual_style:
        style_route = (
            "【电影开头风格路由：用户手动选择】\n"
            f"用户已手动选择{opening_label}风格“{manual_style}”。\n"
            f"该风格完整内置说明：{strategy_descriptions[manual_style]}\n"
            f"本次必须严格按“{manual_style}”进入，只执行这一种风格；不得改选其他风格，"
            "不得借用其他风格的结构进行混搭，成稿中不要输出风格名或选型过程。"
        )
    else:
        library = "\n".join(
            f"- {name}：{strategy_descriptions[name]}"
            for name in AUTO_OPENING_STRATEGY_NAMES
        )
        style_route = (
            "【电影开头风格路由：自动选择】\n"
            f"根据完整正文的词义初筛，可优先核对：{'、'.join(candidates)}。这只是比较顺序，不是候选限制。\n"
            "必须逐一比较以下完整内置风格库：\n"
            f"{library}\n"
            "比较全部风格与完整正文后，只选择并执行其中一种最贴切的进入风格；不得混搭，"
            "也不得输出风格名、比较过程或淘汰理由。"
        )

    refs = [_clean_reference_line(item, mode=mode) for item in (reference_lines or [])]
    refs = [item for item in refs if item]
    if not refs:
        recent_trace = build_recent_anonymous_opening_trace_instruction(mode, limit=3)
        refs = [recent_trace] if recent_trace else []
    fatigue = "" if manual_style else build_fatigue_instruction(mode)
    # Trusted samples describe how a creator forms an entry and a judgment;
    # they do not carry project facts.  Movie openings therefore need the same
    # method-level profile instead of being isolated from every learned sample.
    # A manually selected movie suspense opening has its own question-only contract.
    # The generic trusted profile intentionally keeps every entry form open,
    # so injecting it here would reintroduce contradictory "questions optional"
    # guidance after the user has explicitly selected 悬念式.
    trusted_style = (
        ""
        if is_movie_opening and manual_style == "悬念式"
        else build_trusted_style_instruction("opening")
    )
    source_scope_rule = (
        "输出前先在内部通读原稿，从可信参考的进入方式和当前剧情里选择最有表现力的入口；不能把整部作品压缩成开头摘要。\n"
        if is_movie_opening
        else "输出前先通读已经生成的完整正文，确认当前人物、关系、冲突和变化；"
        "原稿只核对事实，不能另选正文没有保留的主轴。可以按可信参考前置正文任意位置的事件、动作、关系、反差、物件、规则、结果铺垫或情绪，"
        "但不能借用下一集、全剧结局或材料之外的信息。\n"
    )
    assembly_rule = (
        "开头写完后会由软件直接放在正文前面；怎样承接、在哪一句承接，由参考写法、当前入口和正文关系决定。"
        "不规定最后一句或固定过渡桥，也不强制落回正文第一场；不得近义照搬正文首句或使用机械回跳。\n"
    )
    first_view_context_rule = (
        "默认观众第一次接触这部作品。无论入口来自正文前段还是后段，整段开头内部都要按当前入口的实际缺口，"
        "自然补足观众听懂它所需的最低人物身份或关系、事件背景或现场因果；缺什么补什么，不要求这些信息全部出现，"
        "也不规定放在第一句、前两句或最后一句。不能把只有看过正文才懂的陌生人名、无前置指代、结果或对白后果直接丢给观众。"
        "参考样本里依赖原作品前情才能成立的省略不能照搬，背景只补到当前入口能听懂，不能扩写成剧情摘要。\n"
        if is_movie_opening
        else "默认观众从未看过这部作品。无论入口来自正文前段还是后段，整段开头内部都要按当前入口的实际缺口，"
        "自然补足观众听懂它所需的最低人物身份、关系、时代处境或现场因果；缺什么补什么，不要求这些信息全部出现，"
        "也不规定放在第一句、前两句或最后一句。不能把只有看过正文才懂的陌生人名、无前置指代、结果或对白后果直接丢给观众。"
        "参考样本里依赖原作品前情才能成立的省略不能照搬，背景只补到当前入口能听懂，不能扩写成剧情摘要。\n"
    )
    if is_movie_opening:
        perspective_rule = (
            "电影开头里的个人见解可以是对完整正文核心矛盾的主题判断或主题追问，也可以解释一句话、一个动作、"
            "一次选择怎样改变关系、证据意义或下一步代价。主题必须由本片人物处境、选择、关系或后果托住；"
            "把片名和人物替换掉仍然成立的万能句不算个人见解。\n"
        )
        if manual_style == "悬念式":
            entry_rule = (
                "本次手动选择的是悬念式。动态IP承接之前的内容钩子必须以二至四个围绕同一核心矛盾的递进问句为主体；"
                "只提出观众需要跟随正文寻找的未知，不在开头回答。陌生观众听懂问题所需的人物身份、关系或高压处境，"
                "只能作为问句里的最低必要前提，不能另起陈述句展开案情。不得提前交代后续证据链、人物已经采取的行动及其结果、"
                "幕后目的、关键反转或结局；不能先把答案、剧情摘要或案情节点说出来，再用问号把它伪装成悬念。\n"
            )
        else:
            entry_rule = (
                "开头入口服从可信参考和当前剧情；陈述、动作、真实对白后的后果、冲突、关系、反差、物件、规则、"
                "结果铺垫、情绪、疑问或其他真实成立的进入方式均可，入口句壳不统一。疑问句不是所有风格共同的合格门禁；"
                "如果自动选择最终执行悬念式或疑问钩子式，必须服从对应风格说明里的问题结构，其他风格可以完全不用疑问句。\n"
            )
    else:
        perspective_rule = (
            "电视剧开头里的个人见解可以是对本集核心矛盾的主题判断或主题追问，也可以解释一句话、一个动作、"
            "一次选择怎样改变关系、处境或下一步代价；不要求只解释正文首场的一个动作。"
            "主题必须由本集已有的人物处境、选择、关系或后果托住，不能写成脱离当前故事的万能道理。\n"
        )
        entry_rule = (
            "电视剧开头的进入方式服从可信参考和当前剧情；陈述、动作、对白后果、冲突、关系、反差、物件、规则、"
            "结果铺垫、情绪或疑问都可以作为入口，没有必选形式。疑问句可以使用，也可以完全不用；"
            "选择悬念式、疑问钩子式或金句观点式时，可以围绕同一核心命题写一至三个递进问题。"
            "不得把问号、疑问词或未决问题设为其他风格的生成门禁，也不能在开头公布答案、幕后目的、关键反转或最终结局。\n"
        )

    dialogue_rule = ""
    if manual_style == "对白开头":
        if str(original_opening or "").strip():
            dialogue_rule = (
                "\n对白开头专门规则：软件已将原稿最前面的同场连续真实对白原样前置在 opening_text 之外；"
                "opening_text 只写对白后的解说承接，"
                "不得重复、改写、再次输出或从后文另挑对白，不能拼接不同时间线的台词，也不能编造原片没有的台词。"
                f"对白结束后按当前剧情自然接一段解说开头，篇幅可参考 {opening_contract.target_chars} 字左右，再进入正文。"
            )
        else:
            dialogue_rule = (
                "\n对白开头专门规则：用户已经手动选择“对白开头”，因此本次允许 opening_text 使用真实角色对白开场。"
                "只能使用原稿、完整正文或识别证据里真实存在的 [角色名] 台词；没有软件拆出的原声开头时，"
                "才从全篇真实对白里选择最有冲突、最有记忆点、最能立住人物关系的一组。"
                "只能选与当前正文同一剧情主线、同一场的连续对白；核验资料只用于逐字验真，不能借它另选正文未保留的剧情主轴。"
                "不能拼接不同时间线的台词，不能编造原片没有的台词或结局。"
                f"对白结束后按当前剧情自然接一段解说开头，篇幅可参考 {opening_contract.target_chars} 字左右，再进入正文。"
            )
    else:
        dialogue_rule = (
            "\n当前没有手动选择“对白开头”：不得自动选择对白开头，不得抽取、前置、改写或编造 [角色名] 台词行；"
            "即使正文里有高能对白，也只能写这句对白造成的动作、关系或局势后果。"
        )

    tv_ai_report_rule = (
        "禁止使用‘这一集真正讲的是’‘回头看这一集’‘这一集讲的是’‘看完这一集’等 AI 报题或复盘口吻。\n"
        if not is_movie_opening
        else ""
    )
    thematic_question_rule = (
        "主题递进疑问不属于剧情压缩；剧情压缩是把多个后续剧情节点或连续剧情事件提前讲完，"
        "而不是围绕同一核心矛盾提出层层推进的问题。主题问题只建立观看角度，答案、关键转折和结局继续留在正文。\n"
    )
    presenter_rule = (
        "若调用方另有署名或个人 IP 指令，必须先完成内容钩子，再按该指令使用用户提供的准确名称一次并自然承接当前主题；"
        "未提供名称时不得自行编造身份。动态 IP 承接不是空泛寒暄，不能抢在钩子前面。\n"
    )
    line_rule = (
        "每一行都必须是能直接配音的完整自然句；不要把完整自然句拆成单字、两三个字或碎片成行。\n"
    )
    opening_length_rule = (
        f"电影补开头以约 {opening_contract.min_chars}-{opening_contract.max_chars} 字作为动态篇幅参考，"
        f"当前可把 {opening_contract.target_chars} 字左右作为落笔参考；完整自然表达优先，这不是固定验收区间，"
        "生成后不得仅因轻微偏离参考区间判废，也不得靠重复剧情、堆抽象词或机械截句凑范围。"
        if is_movie_opening
        else f"开头不使用固定字数；可把 {opening_contract.target_chars} 字左右当作篇幅参考，具体长短服从当前素材和参考写法。"
    )
    return (
        "【开头钩子写作逻辑】\n"
        f"先读用户提示词：如果用户明确指定{opening_label}风格、句式或结构，用户要求优先；下面策略只做底层写作选择，不覆盖用户。\n"
        f"{style_route}{dialogue_rule}\n"
        f"写作边界：{opening_label}是放在正文前的口播开头，不是标题或整篇剧情摘要。\n"
        f"{source_scope_rule}"
        f"{opening_length_rule}"
        "如果前面有真实对白开头，篇幅参考只看对白后的解说段。\n"
        f"{entry_rule}"
        f"{thematic_question_rule}"
        "不要机械逐项交代事件、身份、处境、动机、后果和主题，也不要把整部作品压缩成开头摘要。\n"
        f"{first_view_context_rule}"
        f"{tv_ai_report_rule}"
        f"{presenter_rule}"
        f"{assembly_rule}"
        "不要写“下面进入正文”“接下来开始剧情”这种机械提示；过渡衔接要像真人口播自然滑入剧情。\n"
        f"{line_rule}"
        "开头按真人口播的自然停顿分行，不规定首句、末句或句数。\n"
        "开头涉及犯罪、悬赏、毒品、冲突时必须克制表达，避免刺激词，改成可口播说法。\n"
        + f"{length_instruction}\n"
        + f"{perspective_rule}"
        "避免把同一个开头壳子反复套用；同一部作品多次生成，也要在不违背剧情的前提下换入口。\n"
        + (f"{trusted_style}\n" if trusted_style else "")
        + (f"{fatigue}\n" if fatigue else "")
        + "\n".join(refs)
    )


def record_opening_strategy(mode: str, text: str, *, movie_name: str = "", presenter_name: str = "") -> None:
    opening = extract_opening_excerpt(text)
    if not opening:
        return
    del movie_name, presenter_name
    record = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "mode": str(mode or "").strip(),
        "strategy": classify_opening_strategy(opening),
        "pattern_family": classify_opening_pattern_family(opening),
        "trace": build_anonymous_opening_trace(opening, mode=mode),
    }
    records = _read_memory()
    records.append(record)
    _write_memory(records)


def extract_opening_excerpt(text: str, char_limit: int = 260) -> str:
    lines: list[str] = []
    char_count = 0
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            if lines:
                break
            continue
        if re.fullmatch(r"\d{1,5}", line):
            continue
        if line.startswith("[增量") or line.startswith("【"):
            continue
        lines.append(line)
        char_count += len(_compact(line))
        if char_count >= char_limit:
            break
        if len(lines) >= 5 and not re.match(r"^\[[^\]\r\n]{1,16}\]\s*\S+", line):
            break
    return "\n".join(lines).strip()

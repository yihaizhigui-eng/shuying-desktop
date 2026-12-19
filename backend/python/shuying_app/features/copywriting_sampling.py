# -*- coding: utf-8 -*-
"""Shared natural-sampling policy for user-visible copywriting requests.

The policy deliberately separates creative writing from deterministic evidence
extraction and quality review.  Accounts may supply learned style, but they are
never used to derive a writing route or a provider seed.
"""

from __future__ import annotations

import secrets

from shuying_app.services.ai_models import detect_ai_model_family


COPYWRITING_SAMPLING_POLICY_VERSION = "natural_request_sampling_v1"

STANDARD_COPYWRITING_TEMPERATURE = 0.65
PRECISION_COPYWRITING_TEMPERATURE = 0.40
SPARSE_EVIDENCE_COPYWRITING_TEMPERATURE = 0.45
HIGH_CREATIVITY_COPYWRITING_TEMPERATURE = 0.80
COPYWRITING_TOP_P = 1.0


def resolve_copywriting_temperature(
    *,
    precision_sensitive: bool = False,
    evidence_sparse: bool = False,
    creativity: str = "standard",
) -> float:
    """Return the commercial writing temperature for one full-script request."""

    if precision_sensitive:
        return PRECISION_COPYWRITING_TEMPERATURE
    if evidence_sparse:
        return SPARSE_EVIDENCE_COPYWRITING_TEMPERATURE
    creativity_mode = str(creativity or "standard").strip().lower()
    if creativity_mode in {"high", "creative", "bold"}:
        return HIGH_CREATIVITY_COPYWRITING_TEMPERATURE
    return STANDARD_COPYWRITING_TEMPERATURE


def new_copywriting_request_sampling(
    model: str = "",
    *,
    precision_sensitive: bool = False,
    evidence_sparse: bool = False,
    creativity: str = "standard",
    include_temperature: bool = True,
) -> dict:
    """Build sampling options for one user-triggered writing request.

    GPT and other providers rely on their natural sampler, so no fixed seed is
    sent. Gemini receives a fresh cryptographically random seed for every call;
    the returned options object is then reused by transport retries, keeping a
    retry stable without making the next user generation deterministic.
    """

    options = {"top_p": COPYWRITING_TOP_P}
    if include_temperature:
        options["temperature"] = resolve_copywriting_temperature(
            precision_sensitive=precision_sensitive,
            evidence_sparse=evidence_sparse,
            creativity=creativity,
        )
    if detect_ai_model_family(model) == "gemini":
        options["seed"] = secrets.randbelow(2_147_483_646) + 1
    return options


def build_copywriting_expression_freedom_contract(*, previous_script_available: bool = False) -> str:
    """Keep factual constraints hard while leaving wording choices genuinely open."""

    contract = (
        "【事实锁定、表达开放】人物、关系、时间线、关键事件、真实对白和结局是硬约束；"
        "本次字数只作模型组织篇幅的参考和交付后统计，偏离不触发软件修复或阻断；比例指标仍按当前组件质量合同执行。"
        "用户明确指定开头或结尾时，必须优先执行；用户未明确指定的开头切入点和结尾表达由本次模型独立选择。"
        "剧情详略、句式节奏、转场和观点在事实边界内由本次模型独立选择，"
        "不要套固定模板，也不要机械复用训练样本或其他账号的成句。"
        "允许写由当前动作、对白和直接后果共同支持的合理心理或意图推断，例如人物‘以为’某个行动能达成什么；"
        "不得把素材未说明的起火原因、幕后实施者、隐藏关系或未知结局写成事实。"
        "【结尾差异化合同】结尾的剧情终点、人物状态和范围内结果必须准确，但原稿最后一句只作事实证据，"
        "不得继承它的句式骨架、判断词或历史意义套话。最后一至三句只选一个最贴当前剧情的落点："
        "最后行动带来的直接压力、人物选择已经付出的代价、关系或立场发生的具体变化、当前范围内仍未解决的具体问题；"
        "这是可选方向，不是施工顺序，不得逐项总结。结尾落点、观察距离、句式和情绪强度由本次模型独立决定，"
        "不能固定写成‘总结全文再升华’。结尾禁止任何‘足以/将会/注定 + 改变/改写 + 历史/近代史（走向）’的变体，"
        "也禁止‘拉开帷幕/序幕’‘推到/逼到/压到眼前、某个日期之前或爆发前夜’‘临门一刻’‘命运齿轮开始转动’"
        "‘一切才刚刚开始’等万能收束。即使素材本身对应历史转折，末句也只能落到人物当时面对的具体压力、代价、"
        "关系变化或未解问题，不概括该事件的历史影响。"
        "如果软件另有专用结尾子任务，本轮正文只停在最后一个已发生事实及直接后果，不提前总结或升华。"
    )
    if previous_script_available:
        contract += (
            "如果这是重新生成，上一版只作低权重反例：不要复用其开头切口、段落骨架、连续句式和结尾说法，"
            "但不能为了求异改变事实或漏掉关键剧情。"
        )
    return contract

"""Strict execution contracts for ShuYing canvas business components.

These components are durable ``/tasks`` jobs.  A model response is accepted
only when the provider kept native structured output enabled and the returned
JSON passes the component-specific validator.  There is deliberately no
plain-text or best-effort success path.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit


CANVAS_STRUCTURED_COMPONENT_TYPES = frozenset(
    {
        "benchmarkSearch",
        "benchmarkAnalysis",
        "copywritingReview",
        "titleCoverPackage",
        "editDubbingPlan",
        "deliveryPackage",
    }
)

_COMPONENT_LABELS = {
    "benchmarkSearch": "找对标",
    "benchmarkAnalysis": "对标拆解",
    "copywritingReview": "终稿验收",
    "titleCoverPackage": "标题/封面",
    "editDubbingPlan": "剪辑节奏/配音卡点表",
    "deliveryPackage": "执行说明/交付包",
}

_TIMELINE_TIMESTAMP = re.compile(
    r"(?<!\d)(?:(?:\d{1,2}):)?(?:[0-5]?\d):(?:[0-5]\d)(?:\.\d{1,3})?(?!\d)"
)

_OUTPUT_CONTRACTS: dict[str, dict[str, Any]] = {
    "benchmarkSearch": {
        "sources": [
            {
                "url": "https://可打开的真实来源",
                "title": "来源标题",
                "platform": "平台",
                "summary": "与检索目标直接相关的摘要",
                "accessedAt": "ISO-8601 时间",
                "sourceStatus": "available",
            }
        ]
    },
    "benchmarkAnalysis": {
        "findings": [
            {
                "dimension": "钩子/节奏/信息增量/高潮/结尾/可借鉴项/禁用项之一",
                "conclusion": "可执行的拆解结论",
                "sourceUrl": "结论对应的对标来源 URL",
                "evidence": "支持该结论的具体内容",
            }
        ],
        "summary": "整体结论",
    },
    "copywritingReview": {
        "approved": False,
        "checks": [
            {
                "rule": "检查规则",
                "passed": False,
                "evidence": "判定依据",
                "location": "问题位置；通过时可为空",
                "issue": "问题与修改要求；通过时可为空",
            }
        ],
        "approvedCopywriting": "只有 approved=true 时才允许返回完整批准稿",
    },
    "titleCoverPackage": {
        "titles": [
            {"text": "标题", "category": "分类", "reason": "适用理由"}
        ],
        "covers": [
            {
                "headline": "封面大字",
                "subheadline": "封面副标题",
                "visual": "画面构图说明",
            }
        ],
        "pinnedComment": "置顶评论",
    },
    "editDubbingPlan": {
        "rows": [
            {
                "start": "00:00.000",
                "end": "00:05.000",
                "voiceover": "口播",
                "visual": "对应画面",
                "subtitle": "屏幕字幕",
                "transition": "转场",
                "music": "音乐",
                "soundEffect": "音效",
                "emphasis": "重音/停顿",
            }
        ]
    },
}


class CanvasComponentContractError(ValueError):
    """The component request or output did not satisfy its product contract."""


def _text(value: Any) -> str:
    return str(value or "").strip()


def _object(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _object_rows(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _normalise_url(value: Any) -> str:
    raw = _text(value)
    try:
        split = urlsplit(raw)
    except ValueError:
        return ""
    if split.scheme.lower() not in {"http", "https"} or not split.netloc:
        return ""
    path = split.path.rstrip("/") or "/"
    return urlunsplit((split.scheme.lower(), split.netloc.lower(), path, split.query, ""))


def _strict_json_object(value: Any) -> dict[str, Any]:
    raw = _text(value)
    if not raw:
        raise CanvasComponentContractError("模型没有返回组件 JSON。")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as error:
        raise CanvasComponentContractError(
            f"模型输出不是严格 JSON：第 {error.lineno} 行第 {error.colno} 列。"
        ) from error
    if not isinstance(parsed, dict):
        raise CanvasComponentContractError("组件输出必须是一个 JSON 对象。")
    return parsed


def _json_input(value: Any) -> Any:
    if isinstance(value, (dict, list)):
        return value
    raw = _text(value)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def _required_text(payload: dict[str, Any], key: str, label: str) -> str:
    value = _text(payload.get(key))
    if not value:
        raise CanvasComponentContractError(f"缺少{label}，不能创建真实组件任务。")
    return value


def validate_canvas_component_request(component_type: Any, payload: Any) -> dict[str, Any]:
    component = _text(component_type)
    if component not in CANVAS_STRUCTURED_COMPONENT_TYPES:
        raise CanvasComponentContractError(f"未注册的画布结构化组件：{component or '(empty)'}。")
    request = _object(payload)
    if component == "benchmarkSearch":
        _required_text(request, "query", "检索目标")
        limit = request.get("resultLimit", 5)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 3 <= limit <= 10:
            raise CanvasComponentContractError("对标数量必须是 3 到 10 的整数。")
    elif component == "benchmarkAnalysis":
        if not _json_input(request.get("benchmarkData")) and not _text(request.get("benchmarkText")):
            raise CanvasComponentContractError("缺少已完成的对标来源集。")
    elif component == "copywritingReview":
        _required_text(request, "sourceText", "待验收终稿")
        _required_text(request, "reviewRules", "验收规则")
    elif component == "titleCoverPackage":
        _required_text(request, "sourceText", "已验收文案")
        for key, label in (("titleCount", "标题数量"), ("coverCount", "封面数量")):
            count = request.get(key)
            if not isinstance(count, int) or isinstance(count, bool) or not 1 <= count <= 30:
                raise CanvasComponentContractError(f"{label}必须是 1 到 30 的整数。")
    elif component == "editDubbingPlan":
        _required_text(request, "sourceText", "已验收文案")
        timeline = _required_text(request, "timeline", "原片时间线、字幕或识别证据")
        if not _TIMELINE_TIMESTAMP.search(timeline):
            raise CanvasComponentContractError("原片时间线没有可核对的时间码，禁止生成猜测卡点表。")
    elif component == "deliveryPackage":
        _required_text(request, "sourceText", "已批准成稿")
        if not _object(request.get("reviewData")):
            raise CanvasComponentContractError("缺少终稿验收回执。")
        title_cover = _object(request.get("titleCoverData"))
        if not _text(title_cover.get("selectedTitle")):
            raise CanvasComponentContractError("标题/封面组件尚未锁定标题。")
        if not title_cover.get("selectedCover"):
            raise CanvasComponentContractError("标题/封面组件尚未锁定封面。")
        edit_plan = _object(request.get("editPlanData"))
        if not _object_rows(edit_plan.get("rows")):
            raise CanvasComponentContractError("缺少已完成的剪辑配音表。")
    return request


def _prompt_for(component: str, payload: dict[str, Any]) -> str:
    contract = _OUTPUT_CONTRACTS[component]
    label = _COMPONENT_LABELS[component]
    instructions = {
        "benchmarkSearch": (
            "必须只使用本轮联网检索证据中的真实 URL。不要编造、改写或补全 URL。"
            "至少返回 3 条来源，sourceStatus 只能是 available。"
        ),
        "benchmarkAnalysis": (
            "每一条 finding 都必须引用输入来源集中真实存在的 sourceUrl；至少返回 4 条。"
            "结论要具体到可执行的钩子、节奏、信息增量、高潮、结尾、可借鉴或禁用项。"
        ),
        "copywritingReview": (
            "逐项审核并如实判定。只要任一关键项未通过，approved 必须为 false，"
            "approvedCopywriting 必须为空字符串；不得把问题稿包装成批准稿。"
        ),
        "titleCoverPackage": (
            "严格满足输入要求的标题数量和封面数量。标题与封面都要是独立结构化候选项，"
            "不要擅自标记用户已经选中某个方案。"
        ),
        "editDubbingPlan": (
            "时间段必须按时间升序且不重叠；每行都必须有 start、end、voiceover、visual，"
            "并完整给出字幕、转场、音乐、音效、重音/停顿字段。"
        ),
    }[component]
    return (
        f"你正在执行述影无限画布的固定组件“{label}”。\n"
        f"{instructions}\n"
        "只返回一个严格 JSON 对象，不要 Markdown 代码块、解释、前后缀或注释。\n"
        f"输出结构必须匹配：{json.dumps(contract, ensure_ascii=False)}\n"
        f"本组件输入：{json.dumps(payload, ensure_ascii=False, default=str)}"
    )


def _timestamp_seconds(value: Any) -> float | None:
    raw = _text(value)
    match = re.fullmatch(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:\.(\d{1,3}))?", raw)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int((match.group(4) or "0").ljust(3, "0"))
    if minutes >= 60 or seconds >= 60:
        return None
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def _validate_benchmark_search(
    output: dict[str, Any], citations: Any, result_limit: int
) -> dict[str, Any]:
    citation_rows = _object_rows(citations)
    citation_urls = {_normalise_url(item.get("url")) for item in citation_rows}
    citation_urls.discard("")
    if len(citation_urls) < 3:
        raise CanvasComponentContractError("真实联网检索没有返回至少 3 条可核对来源。")
    sources = _object_rows(output.get("sources"))
    valid: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in sources:
        url = _normalise_url(source.get("url"))
        if not url or url in seen or url not in citation_urls:
            continue
        title = _text(source.get("title"))
        platform = _text(source.get("platform"))
        summary = _text(source.get("summary"))
        if not title or not platform or not summary:
            continue
        valid.append(
            {
                "url": _text(source.get("url")),
                "title": title,
                "platform": platform,
                "summary": summary,
                "accessedAt": _text(source.get("accessedAt"))
                or datetime.now(timezone.utc).isoformat(),
                "sourceStatus": "available",
            }
        )
        seen.add(url)
    if len(valid) < 3:
        raise CanvasComponentContractError("找对标输出中不足 3 条来源能与真实检索 citations 对应。")
    return {"sources": valid[:result_limit]}


def _benchmark_source_urls(payload: dict[str, Any]) -> set[str]:
    benchmark_data = _json_input(payload.get("benchmarkData"))
    if isinstance(benchmark_data, dict):
        rows = _object_rows(benchmark_data.get("sources"))
    elif isinstance(benchmark_data, list):
        rows = _object_rows(benchmark_data)
    else:
        rows = []
    return {_normalise_url(item.get("url")) for item in rows if _normalise_url(item.get("url"))}


def _validate_benchmark_analysis(output: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    allowed_urls = _benchmark_source_urls(payload)
    if not allowed_urls:
        raise CanvasComponentContractError("对标拆解输入没有可验证的来源 URL。")
    findings = _object_rows(output.get("findings"))
    valid: list[dict[str, Any]] = []
    for item in findings:
        url = _normalise_url(item.get("sourceUrl"))
        dimension = _text(item.get("dimension"))
        conclusion = _text(item.get("conclusion"))
        evidence = _text(item.get("evidence"))
        if url in allowed_urls and dimension and conclusion and evidence:
            valid.append(
                {
                    "dimension": dimension,
                    "conclusion": conclusion,
                    "sourceUrl": _text(item.get("sourceUrl")),
                    "evidence": evidence,
                }
            )
    if len(valid) < 4:
        raise CanvasComponentContractError("对标拆解不足 4 条结论能回到输入中的具体来源。")
    return {"findings": valid, "summary": _text(output.get("summary"))}


def _validate_review(output: dict[str, Any], payload: dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    checks = _object_rows(output.get("checks"))
    normalised: list[dict[str, Any]] = []
    for check in checks:
        rule = _text(check.get("rule"))
        evidence = _text(check.get("evidence"))
        if not rule or not evidence or not isinstance(check.get("passed"), bool):
            continue
        normalised.append(
            {
                "rule": rule,
                "passed": check["passed"],
                "evidence": evidence,
                "location": _text(check.get("location")),
                "issue": _text(check.get("issue")),
            }
        )
    if not normalised:
        raise CanvasComponentContractError("终稿验收没有返回可核对的检查项。")
    approved = output.get("approved") is True
    all_passed = all(item["passed"] for item in normalised)
    approved_copywriting = _text(output.get("approvedCopywriting"))
    if approved and (not all_passed or not approved_copywriting):
        raise CanvasComponentContractError("终稿被标记为通过，但检查项或批准稿不满足合同。")
    if approved:
        return "done", {
            "approved": True,
            "checks": normalised,
            "approvedCopywriting": approved_copywriting,
        }, f"终稿通过 {len(normalised)} 项检查"
    rejected = {
        "approved": False,
        "checks": normalised,
        "approvedCopywriting": "",
        "reviewedCopywriting": _text(payload.get("sourceText")),
    }
    return "partial", rejected, "终稿未通过，已保留问题清单且未产生批准稿"


def _validate_title_cover(output: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    titles = []
    for item in _object_rows(output.get("titles")):
        text = _text(item.get("text"))
        category = _text(item.get("category"))
        reason = _text(item.get("reason"))
        if text and category and reason:
            titles.append({"text": text, "category": category, "reason": reason})
    covers = []
    for item in _object_rows(output.get("covers")):
        headline = _text(item.get("headline"))
        visual = _text(item.get("visual"))
        if headline and visual:
            covers.append(
                {
                    "headline": headline,
                    "subheadline": _text(item.get("subheadline")),
                    "visual": visual,
                }
            )
    expected_titles = int(payload["titleCount"])
    expected_covers = int(payload["coverCount"])
    if len(titles) != expected_titles or len(covers) != expected_covers:
        raise CanvasComponentContractError(
            f"标题/封面数量不符合请求：需要 {expected_titles} 个标题和 {expected_covers} 个封面，"
            f"实际得到 {len(titles)} 和 {len(covers)}。"
        )
    return {"titles": titles, "covers": covers, "pinnedComment": _text(output.get("pinnedComment"))}


def _validate_edit_plan(output: dict[str, Any]) -> dict[str, Any]:
    rows = _object_rows(output.get("rows"))
    if not rows:
        raise CanvasComponentContractError("剪辑配音表没有有效行。")
    normalised: list[dict[str, Any]] = []
    previous_end = -1.0
    for index, item in enumerate(rows, start=1):
        start = _timestamp_seconds(item.get("start"))
        end = _timestamp_seconds(item.get("end"))
        voiceover = _text(item.get("voiceover"))
        visual = _text(item.get("visual"))
        if start is None or end is None or end <= start or start < previous_end:
            raise CanvasComponentContractError(f"剪辑配音表第 {index} 行时间无效、倒序或重叠。")
        if not voiceover or not visual:
            raise CanvasComponentContractError(f"剪辑配音表第 {index} 行缺少口播或画面。")
        normalised.append(
            {
                "start": _text(item.get("start")),
                "end": _text(item.get("end")),
                "voiceover": voiceover,
                "visual": visual,
                "subtitle": _text(item.get("subtitle")),
                "transition": _text(item.get("transition")),
                "music": _text(item.get("music")),
                "soundEffect": _text(item.get("soundEffect")),
                "emphasis": _text(item.get("emphasis")),
            }
        )
        previous_end = end
    return {"rows": normalised}


def _delivery_output(payload: dict[str, Any]) -> dict[str, Any]:
    review = _object(payload.get("reviewData"))
    title_cover = _object(payload.get("titleCoverData"))
    edit_plan = _object(payload.get("editPlanData"))
    if review.get("approved") is not True:
        raise CanvasComponentContractError("终稿验收回执不是通过态，禁止生成交付包。")
    approved = _text(review.get("approvedCopywriting"))
    if not approved or approved != _text(payload.get("sourceText")):
        raise CanvasComponentContractError("已批准成稿与终稿验收回执不一致。")
    selected_title = _text(title_cover.get("selectedTitle"))
    selected_cover = title_cover.get("selectedCover")
    rows = _object_rows(edit_plan.get("rows"))
    if not selected_title or not selected_cover or not rows:
        raise CanvasComponentContractError("交付包上游产物不完整。")
    return {
        "approvedCopywriting": approved,
        "selectedTitle": selected_title,
        "selectedCover": selected_cover,
        "editPlan": rows,
        "reviewReceipt": review,
        "sources": payload.get("sources") if isinstance(payload.get("sources"), list) else [],
        "requirements": _text(payload.get("requirements")),
    }


def validate_canvas_component_output(
    component_type: str,
    output: dict[str, Any],
    *,
    request: dict[str, Any],
    citations: Any = None,
) -> tuple[str, dict[str, Any], str]:
    if component_type == "benchmarkSearch":
        normalised = _validate_benchmark_search(output, citations, int(request["resultLimit"]))
        return "done", normalised, f"已核对 {len(normalised['sources'])} 条真实对标来源"
    if component_type == "benchmarkAnalysis":
        normalised = _validate_benchmark_analysis(output, request)
        return "done", normalised, f"已完成 {len(normalised['findings'])} 条带来源拆解"
    if component_type == "copywritingReview":
        return _validate_review(output, request)
    if component_type == "titleCoverPackage":
        normalised = _validate_title_cover(output, request)
        return "done", normalised, f"已生成 {len(normalised['titles'])} 个标题和 {len(normalised['covers'])} 个封面方案"
    if component_type == "editDubbingPlan":
        normalised = _validate_edit_plan(output)
        return "done", normalised, f"剪辑配音表共 {len(normalised['rows'])} 行，时间顺序与字段合同通过"
    if component_type == "deliveryPackage":
        normalised = _delivery_output(request)
        return "done", normalised, "交付包必需产物齐全"
    raise CanvasComponentContractError(f"未注册的组件输出校验：{component_type}。")


def render_canvas_component_summary(component_type: str, output: dict[str, Any]) -> str:
    if component_type == "benchmarkSearch":
        return "\n".join(
            f"{index}. [{item['platform']}] {item['title']}\n{item['url']}\n{item['summary']}"
            for index, item in enumerate(_object_rows(output.get("sources")), start=1)
        )
    if component_type == "benchmarkAnalysis":
        lines = [
            f"- {item['dimension']}：{item['conclusion']}\n  证据：{item['evidence']}\n  来源：{item['sourceUrl']}"
            for item in _object_rows(output.get("findings"))
        ]
        if _text(output.get("summary")):
            lines.append(f"\n整体结论：{_text(output.get('summary'))}")
        return "\n".join(lines)
    if component_type == "copywritingReview":
        verdict = "通过" if output.get("approved") is True else "未通过"
        checks = "\n".join(
            f"- {'通过' if item.get('passed') else '未通过'}｜{_text(item.get('rule'))}：{_text(item.get('evidence'))}"
            for item in _object_rows(output.get("checks"))
        )
        return f"总判定：{verdict}\n{checks}"
    if component_type == "titleCoverPackage":
        title_lines = [f"{index}. {item['text']}（{item['category']}）" for index, item in enumerate(_object_rows(output.get("titles")), start=1)]
        cover_lines = [f"{index}. {item['headline']}｜{item.get('subheadline', '')}" for index, item in enumerate(_object_rows(output.get("covers")), start=1)]
        return "标题候选\n" + "\n".join(title_lines) + "\n\n封面候选\n" + "\n".join(cover_lines)
    if component_type == "editDubbingPlan":
        return "\n".join(
            f"{item['start']}-{item['end']}｜{item['voiceover']}｜{item['visual']}"
            for item in _object_rows(output.get("rows"))
        )
    if component_type == "deliveryPackage":
        return (
            "交付包已齐全：已批准成稿、锁定标题、锁定封面、剪辑配音表、终稿验收回执。\n"
            f"锁定标题：{_text(output.get('selectedTitle'))}"
        )
    return ""


def write_canvas_component_outputs(
    output_dir: Path,
    task_id: str,
    component_type: str,
    output: dict[str, Any],
) -> tuple[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{task_id}-{component_type}.json"
    temporary = json_path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(json_path)
    csv_path = ""
    if component_type == "editDubbingPlan":
        csv_target = output_dir / f"{task_id}-{component_type}.csv"
        csv_temporary = csv_target.with_suffix(".csv.tmp")
        fields = ["start", "end", "voiceover", "visual", "subtitle", "transition", "music", "soundEffect", "emphasis"]
        with csv_temporary.open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(_object_rows(output.get("rows")))
        csv_temporary.replace(csv_target)
        csv_path = str(csv_target)
    return str(json_path), csv_path


def run_canvas_structured_component_task(bridge: Any, task: dict[str, Any]) -> None:
    task_id = _text(task.get("id"))
    request = _object(task.get("input"))
    component = _text(request.get("componentType") or task.get("kind"))
    label = _COMPONENT_LABELS.get(component, component or "结构化组件")
    try:
        request = validate_canvas_component_request(component, request)
        if bridge.is_task_cancelled(task_id):
            return
        updated = bridge.update_task(
            task_id,
            status="running",
            stage="contract_validation",
            progress={"percent": 8, "phase": f"正在校验{label}输入合同"},
            error="",
        )
        if not updated or bridge.is_task_cancelled(task_id):
            return

        if component == "deliveryPackage":
            raw_output = _delivery_output(request)
            response: dict[str, Any] = {"citations": []}
        else:
            bridge.update_task(
                task_id,
                status="running",
                stage="model_request",
                progress={"percent": 22, "phase": f"正在执行{label}专属模型合同"},
            )

            def on_progress(phase: str, detail: str) -> bool:
                if bridge.is_task_cancelled(task_id):
                    return False
                bridge.update_task(
                    task_id,
                    status="running",
                    stage="model_request",
                    progress={"percent": 45, "phase": _text(phase) or _text(detail) or f"正在执行{label}"},
                )
                return True

            response = bridge.model_official_chat(
                {
                    "requestId": task_id,
                    "model": _text(request.get("model")),
                    "messages": [{"role": "user", "content": _prompt_for(component, request)}],
                    "structuredOutput": True,
                    "deliveryFallback": False,
                    "webSearch": component == "benchmarkSearch",
                    "citationsEnabled": component == "benchmarkSearch",
                },
                on_progress=on_progress,
            )
            if bridge.is_task_cancelled(task_id) or response.get("cancelled") is True:
                return
            if response.get("ok") is False:
                raise CanvasComponentContractError(_text(response.get("error")) or "模型请求失败。")
            structured = _object(response.get("structuredOutput"))
            if structured.get("usedNative") is not True or _text(structured.get("fallbackReason")):
                raise CanvasComponentContractError("模型没有保持原生结构化输出，本组件拒绝降级为普通文本。")
            raw_output = _strict_json_object(response.get("text"))

        bridge.update_task(
            task_id,
            status="running",
            stage="output_validation",
            progress={"percent": 82, "phase": f"正在核对{label}结构化输出"},
        )
        status, output, summary = validate_canvas_component_output(
            component,
            raw_output,
            request=request,
            citations=response.get("citations"),
        )
        output_path, csv_path = write_canvas_component_outputs(
            Path(bridge.task_outputs_dir), task_id, component, output
        )
        result = {
            "componentType": component,
            "outputData": output,
            "outputText": render_canvas_component_summary(component, output),
            "outputPath": output_path,
            "summary": summary,
            "citations": response.get("citations") if component == "benchmarkSearch" else [],
        }
        if csv_path:
            result["csvPath"] = csv_path
        bridge.update_task(
            task_id,
            status=status,
            stage="done" if status == "done" else "partial",
            progress={"percent": 100, "phase": summary},
            result=result,
            outputPath=output_path,
            error="" if status == "done" else summary,
        )
        bridge.append_task_event(
            task_id,
            "canvas_component_completed" if status == "done" else "canvas_component_partial",
            level="info" if status == "done" else "warn",
            data={"componentType": component, "status": status, "outputPath": output_path},
        )
    except Exception as error:
        if bridge.is_task_cancelled(task_id):
            return
        message = _text(error) or f"{label}输出合同未通过。"
        bridge.update_task(
            task_id,
            status="failed",
            stage="contract_failed",
            progress={"percent": 0, "phase": f"{label}合同校验失败"},
            error=message[:500],
        )
        bridge.append_task_event(
            task_id,
            "canvas_component_contract_failed",
            level="error",
            data={"componentType": component, "error": message[:500]},
        )

# -*- coding: utf-8 -*-
"""Bridge the PC client UI to the copied legacy video-copywriting backend.

The important rule for this file is: keep the old recognition and generation
pipeline as the source of truth.  This module only adapts it to job JSON that
the browser shell can poll.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path


os.environ.setdefault("SHUYING_LEGACY_BRIDGE_HEADLESS", "1")
CURRENT_FILE = Path(__file__).resolve()
ROOT = CURRENT_FILE.parents[3] if CURRENT_FILE.parent.name == "__pycache__" else CURRENT_FILE.parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PC_AI_SETTINGS_PATH = os.environ.get("SHUYING_PC_AI_SETTINGS_PATH")
if PC_AI_SETTINGS_PATH:
    try:
        from shuying_app.app import app_config_paths as _app_config_paths  # noqa: E402

        _app_config_paths.AI_SETTINGS_PATH = Path(PC_AI_SETTINGS_PATH)
    except Exception:
        pass

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from tkinter import messagebox  # noqa: E402

from shuying_app.features.ai_metrics import (  # noqa: E402
    merge_script_metrics,
    split_script_metrics_block,
    strip_incomplete_script_metrics_block,
)
from shuying_app.features.video_copywriting.generation_targets import (  # noqa: E402
    video_copywriting_requires_dialogue_output_format,
)
from shuying_app.features.video_copywriting.long_form_delivery import (  # noqa: E402
    adapt_video_copywriting_default_target_info_to_evidence,
)
from shuying_app.features.video_copywriting.recognition_chat_intent import (  # noqa: E402
    RECOGNITION_CHAT_MODE_EVIDENCE,
    recognition_chat_mode_for_user_text,
)
from shuying_app.app.workbench_class import MovieScriptWorkbench  # noqa: E402
from shuying_app.services.ai_runtime_api import AIManager, AggregateAIAPI  # noqa: E402
from shuying_app.services.ai_gateway_task_profiles import (  # noqa: E402
    get_ai_task_hard_timeout_slack,
    get_ai_task_request_timeout,
)
from shuying_app.services.ai_runtime_presets import AI_PROVIDER_PRESETS  # noqa: E402
from shuying_app.services.output_length_control import (  # noqa: E402
    build_output_length_contract,
    estimate_visible_text_output_token_budget,
    structured_json_envelope_text,
)
from shuying_app.workers.asr_chunking import map_video_recognition_progress_ratio  # noqa: E402
from shuying_app.services.ai_runtime_settings import (  # noqa: E402
    default_ai_api_settings,
    normalize_ai_api_settings,
)
from shuying_app.services.recognition_chat_memory import (  # noqa: E402
    RECOGNITION_CHAT_CONTEXT_POLICY,
    build_recognition_chat_context_summary,
    build_recognition_chat_history_messages,
    build_recognition_evidence_reference,
)


AUTO_VISION_MODEL = "自动选择最快视觉模型"
AUTO_CHAT_MODEL = "自动选择模型"
MAX_LOGS = 360
MAX_MESSAGES = 80
STREAM_PREVIEW_MAX_CHARS = 20000
JSON_REPLACE_RETRY_ATTEMPTS = 12
JSON_REPLACE_RETRY_WINERRORS = {5, 32, 33}
TERMINAL_JOB_STATUSES = {"done", "error", "cancelled", "interrupted"}
PROTECTED_TERMINAL_ERRORS = {"model_stream_timeout"}
_JSON_WRITE_LOCKS: dict[str, threading.RLock] = {}
_JSON_WRITE_LOCKS_GUARD = threading.Lock()
MODEL_SEMANTIC_METRIC_KEYS = (
    "increment_ratio",
    "dialogue_retention_score",
    "knowledge_gain_score",
    "surprise_score",
    "expression_score",
    "emotional_resonance_score",
    "conflict_strength",
    "rhythm_density",
    "increment_type_coverage",
    "increment_type_coverage_passed",
    "integration_naturalness_score",
    "dedupe_risk",
    "source_dialogue_ratio",
    "dialogue_ratio",
    "similarity_percent",
)
RECOGNITION_PROGRESS_PLACEHOLDER_MARKERS = (
    "正在确认片源身份",
    "正在补充剧情资料",
    "正在让当前模型判断",
    "模型已开始返回结构化内容",
    "正在等待 script 正文段",
    "正在拼装提示词",
    "正在提交模型请求",
    "正在等待模型首字返回",
    "正在读取完整证据",
    "正在整理文案",
    "正在整理文案终稿",
    "正在统计占比",
)
RECOGNITION_PROGRESS_CONTEXT_MARKERS = (
    "确认失败时不会用文件名兜底",
    "本轮不会用本地正文兜底",
    "等待script正文段",
)
RECOGNITION_PROGRESS_GENERIC_MARKERS = (
    "正在回复",
    "正在生成",
    "正在读取",
    "正在核对",
    "正在校准",
    "正在修正",
    "正在规划",
    "正在补齐",
    "正在压缩",
    "正在合并",
    "长文案生成中",
    "当前模型不稳定",
)


def is_recognition_progress_placeholder(text: str) -> bool:
    content = str(text or "").strip()
    if not content:
        return False
    compact = re.sub(r"\s+", "", content)
    if len(compact) > 420:
        return False
    compact_markers = tuple(re.sub(r"\s+", "", marker) for marker in RECOGNITION_PROGRESS_PLACEHOLDER_MARKERS)
    if any(marker and compact.startswith(marker) for marker in compact_markers):
        return True
    context_markers = tuple(re.sub(r"\s+", "", marker) for marker in RECOGNITION_PROGRESS_CONTEXT_MARKERS)
    if any(marker and marker in compact for marker in context_markers):
        return True
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not lines:
        return False
    stage_lines = 0
    for line in lines:
        if any(line.startswith(marker) for marker in RECOGNITION_PROGRESS_GENERIC_MARKERS):
            stage_lines += 1
    return stage_lines == len(lines) or (stage_lines > 0 and len(compact) <= 90)


def recognition_explicit_word_target_failure(script_chars: int, target_info: dict | None) -> str:
    info = target_info if isinstance(target_info, dict) else {}
    if not (info.get("explicit") or info.get("duration_target")):
        return ""
    try:
        count = int(script_chars or 0)
    except (TypeError, ValueError):
        count = 0
    try:
        minimum = int(info.get("min") or 0)
    except (TypeError, ValueError):
        minimum = 0
    try:
        maximum = int(info.get("max") or 0)
    except (TypeError, ValueError):
        maximum = 0
    try:
        target = int(info.get("target") or 0)
    except (TypeError, ValueError):
        target = 0
    if target <= 0 and minimum <= 0 and maximum <= 0:
        return ""
    if minimum <= 0 or count >= minimum:
        if maximum > 0 and count > maximum:
            return f"字数提醒：模型正文约 {count} 字，高于本轮显式字数上限 {maximum} 字。"
        return ""
    return f"字数提醒：模型正文约 {int(script_chars or 0)} 字，低于本轮显式字数下限 {minimum} 字。"


def normalize_video_recognition_script_target_info(target_info: dict | None) -> dict:
    """Apply this component's own single-target +/-100 contract."""

    info = dict(target_info or {}) if isinstance(target_info, dict) else {}
    contract = build_output_length_contract(
        target_info=info,
        task_kind="video_recognition_script_generation",
        source="video_copywriting",
        hard_stop=False,
        structured_json=False,
    )
    if contract is None:
        return info
    info["target"] = int(contract.target_chars)
    info["min"] = int(contract.min_chars)
    info["max"] = int(contract.max_chars)
    return info


def video_recognition_script_length_accepted(script_chars: int, target_info: dict | None) -> bool:
    info = normalize_video_recognition_script_target_info(target_info)
    try:
        minimum = int(info.get("min") or 0)
        maximum = int(info.get("max") or 0)
        count = int(script_chars or 0)
    except (TypeError, ValueError, OverflowError):
        return False
    if minimum <= 0 and maximum <= 0:
        return True
    if minimum <= 0 or maximum <= 0:
        return False
    return minimum <= count <= maximum


def resolve_video_recognition_read_only_review_outcome(
    active_context: dict | None,
    metrics: dict | None,
) -> dict:
    """Return the recorded audit outcome without changing delivery text."""

    context = active_context if isinstance(active_context, dict) else {}
    quality_payload = context.get("agent_quality_payload")
    quality_payload = quality_payload if isinstance(quality_payload, dict) else {}
    review = context.get("video_recognition_script_quality_review")
    if not isinstance(review, dict) or not review:
        review = quality_payload.get("quality_review")
    review = review if isinstance(review, dict) else {}

    explicit_available = quality_payload.get(
        "qualityReviewAvailable",
        quality_payload.get(
            "quality_review_available",
            context.get(
                "qualityReviewAvailable",
                context.get("quality_review_available"),
            ),
        ),
    )
    if explicit_available is None:
        explicit_available = quality_payload.get(
            "metricsAuditComplete",
            quality_payload.get(
                "metrics_audit_complete",
                context.get(
                    "metricsAuditComplete",
                    context.get("metrics_audit_complete", False),
                ),
            ),
        )
    explicit_read_only = quality_payload.get(
        "metricsAuditReadOnly",
        quality_payload.get(
            "metrics_audit_read_only",
            context.get(
                "metricsAuditReadOnly",
                context.get("metrics_audit_read_only", False),
            ),
        ),
    )
    available = bool(explicit_available) and bool(explicit_read_only) and bool(review)
    passed = bool(
        available
        and review.get("pass") is True
        and str(review.get("level") or "").strip().lower() != "fail"
        and review.get("ok") is not False
    )
    return {
        "available": available,
        "passed": passed,
        "review": dict(review),
    }


def format_recognition_script_natural_lines(text: str) -> str:
    """Preserve the model's paragraph and line decisions."""

    return str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def count_recognition_script_visible_chars(text: str) -> int:
    visible, _metrics = split_script_metrics_block(str(text or ""))
    visible = strip_incomplete_script_metrics_block(visible)
    return len(re.sub(r"\s+", "", visible))


def now_text() -> str:
    return datetime.now().strftime("%H:%M:%S")


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return {}


def json_write_lock(path: Path) -> threading.RLock:
    try:
        key = str(Path(path).expanduser().resolve())
    except OSError:
        key = str(path)
    with _JSON_WRITE_LOCKS_GUARD:
        lock = _JSON_WRITE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _JSON_WRITE_LOCKS[key] = lock
        return lock


def is_transient_json_replace_error(error: OSError) -> bool:
    winerror = getattr(error, "winerror", None)
    return winerror in JSON_REPLACE_RETRY_WINERRORS or isinstance(error, PermissionError)


def write_json(path: Path, payload: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with json_write_lock(path):
        temp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        last_error: OSError | None = None
        for attempt in range(JSON_REPLACE_RETRY_ATTEMPTS):
            try:
                os.replace(temp, path)
                return
            except OSError as error:
                last_error = error
                if not is_transient_json_replace_error(error):
                    break
                if attempt + 1 < JSON_REPLACE_RETRY_ATTEMPTS:
                    time.sleep(0.05 * (attempt + 1))
        try:
            if temp.exists():
                temp.unlink()
        except OSError:
            pass
        if last_error:
            raise last_error


def update_job(path: Path, **updates) -> dict:
    with json_write_lock(path):
        # A terminal model failure owns its state. No preview, evidence, old
        # script, or partial stream may later convert it into a successful
        # writing delivery.
        updates.pop("_allow_nonempty_delivery_recovery", None)
        start_new_chat_attempt = bool(updates.pop("_start_new_chat_attempt", False))
        payload = read_json(path)
        current_status = str(payload.get("status") or "").strip().lower()
        incoming_status = str(updates.get("status") or "").strip().lower()
        current_error = str(payload.get("error") or "").strip().lower()
        writing_delivery_error = bool(
            incoming_status == "error"
            and current_status == "chat-running"
            and str(payload.get("chatMode") or "") != RECOGNITION_CHAT_MODE_EVIDENCE
        )
        if (
            current_status in TERMINAL_JOB_STATUSES
            and current_error in PROTECTED_TERMINAL_ERRORS
            and incoming_status
            and incoming_status != current_status
        ):
            return payload
        if writing_delivery_error:
            failed_metrics = payload.get("metrics")
            failed_metrics = dict(failed_metrics) if isinstance(failed_metrics, dict) else {}
            failed_metrics.update(
                {
                    "qualityAccepted": False,
                    "quality_accepted": False,
                    "qualityReviewAvailable": False,
                    "quality_review_available": False,
                    "qualityReviewPassed": False,
                    "quality_review_passed": False,
                }
            )
            updates.update(
                preview="",
                previewChars=0,
                streaming=False,
                fallbackUsed=False,
                fallbackSource="",
                qualityAccepted=False,
                metrics=failed_metrics,
            )
            updates.update(script="", scriptPath="", scriptChars=0)
        if "progress" in updates:
            try:
                progress_floor = float(payload.get("progressFloor") or 0)
                incoming_progress = float(updates.get("progress") or 0)
            except (TypeError, ValueError, OverflowError):
                progress_floor = 0.0
                incoming_progress = None
            if progress_floor > 0 and incoming_progress is not None and incoming_progress < 100:
                updates["progress"] = max(progress_floor, incoming_progress)
        payload.update(updates)
        payload["updatedAt"] = datetime.now().isoformat(timespec="seconds")
        write_json(path, payload)
        return payload


def resolve_backend_output_path_text(value: object) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    path = Path(raw)
    if path.is_absolute():
        return str(path)
    candidates = [
        ROOT / path,
        Path.cwd() / path,
    ]
    for candidate in candidates:
        if candidate.exists():
            try:
                return str(candidate.resolve())
            except OSError:
                return str(candidate)
    try:
        return str((ROOT / path).resolve())
    except OSError:
        return str(ROOT / path)


def append_log(path: Path, message: str, level: str = "INFO") -> None:
    with json_write_lock(path):
        payload = read_json(path)
        logs = list(payload.get("logs") or [])
        logs.append(
            {
                "time": now_text(),
                "level": str(level or "INFO").upper(),
                "message": str(message or "").strip(),
            }
        )
        payload["logs"] = logs[-MAX_LOGS:]
        payload["updatedAt"] = datetime.now().isoformat(timespec="seconds")
        write_json(path, payload)


def append_message(path: Path, role: str, content: str, **extra) -> None:
    text = str(content or "").strip()
    if not text:
        return
    with json_write_lock(path):
        payload = read_json(path)
        messages = list(payload.get("messages") or [])
        item = {
            "role": role,
            "content": text,
            "time": now_text(),
        }
        item.update({key: value for key, value in extra.items() if value is not None})
        if messages:
            last = messages[-1]
            if (
                isinstance(last, dict)
                and str(last.get("role") or "") == str(role or "")
                and str(last.get("content") or "").strip() == text
            ):
                if isinstance(last.get("metrics"), dict) or isinstance(item.get("metrics"), dict):
                    existing_metrics = last.get("metrics") if isinstance(last.get("metrics"), dict) else {}
                    incoming_metrics = item.get("metrics") if isinstance(item.get("metrics"), dict) else {}
                    item["metrics"] = {
                        **existing_metrics,
                        **incoming_metrics,
                        **merge_script_metrics(existing_metrics, incoming_metrics),
                    }
                last.update({key: value for key, value in item.items() if value is not None})
                messages[-1] = last
                payload["messages"] = messages[-MAX_MESSAGES:]
                payload["updatedAt"] = datetime.now().isoformat(timespec="seconds")
                write_json(path, payload)
                return
        messages.append(item)
        payload["messages"] = messages[-MAX_MESSAGES:]
        payload["updatedAt"] = datetime.now().isoformat(timespec="seconds")
        write_json(path, payload)


def collect_video_recognition_script_metrics(active_context, script: str = "") -> dict:
    context = active_context if isinstance(active_context, dict) else {}
    metrics = merge_script_metrics(context)
    text = str(script or "")
    if text:
        script_chars = count_recognition_script_visible_chars(text)
        metrics.setdefault("word_count", script_chars)
        metrics.setdefault("effective_word_count", script_chars)
        metrics.setdefault("body_word_count", script_chars)
        metrics.setdefault("script_chars", script_chars)
    return {key: value for key, value in metrics.items() if value is not None}


def missing_model_semantic_metric_keys(metrics: dict) -> list[str]:
    data = metrics if isinstance(metrics, dict) else {}
    missing = [key for key in MODEL_SEMANTIC_METRIC_KEYS if data.get(key) in (None, "")]
    if not isinstance(data.get("increment_type_coverage"), (list, tuple)) or not data.get(
        "increment_type_coverage"
    ):
        missing.append("increment_type_coverage")
    if data.get("increment_type_coverage_passed") is not True:
        missing.append("increment_type_coverage_passed")
    if str(data.get("dedupe_risk") or "").strip() not in {"低", "中", "高"}:
        missing.append("dedupe_risk")
    return list(dict.fromkeys(missing))


def drop_model_semantic_metrics(metrics: dict) -> dict:
    data = metrics if isinstance(metrics, dict) else {}
    return {key: value for key, value in data.items() if key not in MODEL_SEMANTIC_METRIC_KEYS}


def video_recognition_metrics_source(metrics: dict) -> str:
    missing = missing_model_semantic_metric_keys(metrics)
    if not missing:
        return "final_delivery_read_only_audit"
    if len(missing) < len(MODEL_SEMANTIC_METRIC_KEYS):
        return "final_delivery_read_only_audit_partial"
    return "final_delivery_read_only_audit_missing"


def parse_video_recognition_metrics_json(raw: str) -> dict:
    text = str(raw or "").strip()
    if not text:
        return {}
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    candidates = [text]
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        candidates.insert(0, match.group(0))
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return {}


def video_recognition_semantic_metrics_response_format() -> dict:
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "increment_ratio",
            "source_dialogue_ratio",
            "dialogue_ratio",
            "similarity_percent",
        ],
        "properties": {
            "increment_ratio": {
                "type": "number",
                "minimum": 0,
                "maximum": 100,
                "description": "由模型判断的文案语义增量占比，0-100，不带百分号。",
            },
            "source_dialogue_ratio": {
                "type": "number",
                "minimum": 0,
                "maximum": 100,
                "description": "由模型判断的源稿/识别证据受保护角色对白占比，0-100，不带百分号。",
            },
            "dialogue_ratio": {
                "type": "number",
                "minimum": 0,
                "maximum": 100,
                "description": "由模型判断的生成文案受保护角色对白占比，0-100，不带百分号。",
            },
            "similarity_percent": {
                "type": "number",
                "minimum": 0,
                "maximum": 100,
                "description": "由模型判断的普通旁白相似度/复述风险，0-100，不带百分号。",
            },
        },
    }
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "video_copywriting_semantic_metrics",
            "strict": True,
            "schema": schema,
        },
    }


def video_recognition_semantic_metrics_output_plan(model: str = "") -> tuple[dict, dict, int]:
    """Plan the one metrics-audit reply from its concrete strict schema."""

    response_format = video_recognition_semantic_metrics_response_format()
    output_chars = max(len(structured_json_envelope_text(response_format)), 1)
    task_kind = "video_copywriting_metrics_review"
    contract = build_output_length_contract(
        target_chars=output_chars,
        min_chars=output_chars,
        max_chars=output_chars,
        task_kind=task_kind,
        source="video_recognition_semantic_metrics_schema",
        hard_stop=False,
        suppress_length_stop_sentinel=True,
        structured_json=True,
    )
    max_tokens = estimate_visible_text_output_token_budget(
        output_chars,
        model=str(model or ""),
        task_kind=task_kind,
        output_shape_only=True,
    )
    return response_format, (contract.to_dict() if contract else {}), max(max_tokens, 1)


def build_video_recognition_semantic_metrics_messages(
    job: dict,
    *,
    prompt: str,
    recognized_text: str,
    previous_script: str,
    script: str,
    missing: list[str],
    agent_requirements: dict | None = None,
) -> list[dict[str, str]]:
    requirements = agent_requirements if isinstance(agent_requirements, dict) else {}
    increment_ratio = format_agent_requirement_ratio_label(requirements, "increment")
    original_ratio = format_agent_requirement_ratio_label(requirements, "original")
    if not original_ratio:
        original_ratio = str(job.get("originalRatio") or "").strip()
    increment_ratio = increment_ratio or "未指定"
    original_ratio = original_ratio or "未指定"
    system = (
        "你是述影视频识别文案的后台只读语义统计审查器。"
        "只根据识别证据、上一版文案和本次成稿返回严格 JSON，不改写正文，不输出解释、标题或 Markdown。"
        "所有语义占比都由你判断并返回；软件只解析、校验和展示，不会在本地替你补算，也不会按结果补写正文。"
    )
    user = f"""本次用户要求：
{prompt}

界面目标：
- 原片/对白占比目标：{original_ratio}
- 增量占比目标：{increment_ratio}
- 当前缺失字段：{"、".join(missing) if missing else "无，请稳定复核完整字段"}

统计口径：
1. source_dialogue_ratio：如果 <previous_script> 有内容且本轮是在改写/压缩/增量修改上一版，就以 <previous_script> 为源稿；否则以 <recognized_text> 中确认的 [角色名]对白/原片对白证据为源稿。
2. dialogue_ratio：由你判断 <script> 中受保护真实对白正文占生成文案有效内容比例；行首角色名只作格式线索，不计入对白正文。
3. increment_ratio：统计 <script> 相对源稿/识别证据真正新增的语义信息比例；换词、复述、动作照搬、受保护对白不算增量。
4. similarity_percent：统计 <script> 普通旁白对源稿/识别证据普通叙述的复述相似度；受保护对白不计入。
5. 所有百分比返回 0-100 数值，不要带百分号。
6. 如果本次是改写且没有要求改变对白承载，dialogue_ratio 应尽量与 source_dialogue_ratio 一致；但必须返回你判断的真实当前值，不要把目标值当结果。
7. source_dialogue_ratio、dialogue_ratio 和 increment_ratio 都以你的语义判断为准；不要用本地对白字符数、对白行数、角色标签数量、增量标签或方括号格式冒充最终占比。
8. 增量标签、标签数量、方括号格式都不能作为 increment_ratio 的统计依据；纯剧情复述带标签也不算增量，没有标签的原因解释、人物心理、伏笔解读、主题判断和影评判断同样计入语义增量。
9. 只返回 schema 要求字段，不要返回正文全文。

<recognized_text>
{recognized_text}
</recognized_text>

<previous_script>
{previous_script}
</previous_script>

<script>
{script}
</script>
"""
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def request_video_recognition_semantic_metrics(
    job_path: Path,
    job: dict,
    *,
    prompt: str,
    recognized_text: str,
    previous_script: str,
    script: str,
    model: str,
    missing: list[str],
    agent_requirements: dict | None = None,
    model_request_activity_callback=None,
    model_request_activity_interval_seconds: float = 20.0,
) -> dict:
    if not PC_AI_SETTINGS_PATH or not Path(PC_AI_SETTINGS_PATH).exists():
        return {}
    messages = build_video_recognition_semantic_metrics_messages(
        job,
        prompt=prompt,
        recognized_text=recognized_text,
        previous_script=previous_script,
        script=script,
        missing=missing,
        agent_requirements=agent_requirements,
    )
    # One completed script gets one independent structured statistics request.
    # Provider capability fallback belongs to the shared transport; this layer
    # must not turn one audit phase into multiple model calls.
    response_format, output_length_contract, output_max_tokens = video_recognition_semantic_metrics_output_plan(model)
    attempts = (("json_schema", {"response_format": response_format}),)
    task_kind = "video_copywriting_metrics_review"
    request_retries = 0
    request_retry_delays = ()
    prompt_chars = sum(
        len(str(item.get("content") or ""))
        for item in messages
        if isinstance(item, dict)
    )
    # Calculate the budget once and use that same value for the model call and
    # the bridge heartbeat. A profile's small base value is only a floor; it
    # must not become a hidden total deadline for a large audit prompt.
    request_timeout = get_ai_task_request_timeout(
        task_kind,
        prompt_chars=prompt_chars,
        max_tokens=output_max_tokens,
    )
    manager_call_timeout_seconds = get_ai_task_hard_timeout_slack(
        request_timeout * (request_retries + 1) + sum(request_retry_delays)
        if request_timeout
        else 0
    )
    try:
        activity_interval_seconds = float(model_request_activity_interval_seconds)
    except (TypeError, ValueError, OverflowError):
        activity_interval_seconds = 20.0
    activity_interval_seconds = max(0.001, min(30.0, activity_interval_seconds))

    def publish_model_request_activity(state: str) -> None:
        if not callable(model_request_activity_callback):
            return
        try:
            model_request_activity_callback(
                state=state,
                stage_label="语义占比统计",
                task_kind=task_kind,
                hard_timeout_seconds=manager_call_timeout_seconds,
            )
        except Exception:
            # A progress pulse must never invalidate a usable model response.
            pass

    try:
        api = AggregateAIAPI(PC_AI_SETTINGS_PATH)
    except Exception as error:
        append_log(job_path, f"模型语义指标复核初始化失败：{error}", "WARN")
        return {}
    for attempt, extra_kwargs in attempts:
        request_activity_stop = threading.Event()
        request_activity_thread = None
        try:
            publish_model_request_activity("started")

            def pulse_model_request_activity():
                while not request_activity_stop.wait(activity_interval_seconds):
                    publish_model_request_activity("waiting")

            if callable(model_request_activity_callback):
                request_activity_thread = threading.Thread(
                    target=pulse_model_request_activity,
                    name="shuying-video-copywriting-metrics-activity",
                    daemon=True,
                )
                request_activity_thread.start()
            response = AIManager(api).chat(
                messages,
                retries=request_retries,
                retry_delays=request_retry_delays,
                model=model,
                temperature=0.1,
                max_tokens=output_max_tokens,
                task_kind=task_kind,
                output_length_contract=output_length_contract,
                request_timeout=request_timeout,
                **extra_kwargs,
            )
            raw_text = str(api.extract_text(response) if hasattr(api, "extract_text") else response).strip()
            parsed = parse_video_recognition_metrics_json(raw_text)
            metrics = merge_script_metrics(parsed)
            if not missing_model_semantic_metric_keys(metrics):
                metrics["metrics_review_attempt"] = attempt
                return metrics
            if any(metrics.get(key) not in (None, "") for key in MODEL_SEMANTIC_METRIC_KEYS):
                metrics["metrics_review_attempt"] = attempt
                return metrics
        except Exception as error:
            append_log(job_path, f"模型语义指标复核失败：attempt={attempt} error={error}", "WARN")
        finally:
            request_activity_stop.set()
            if request_activity_thread is not None:
                request_activity_thread.join(timeout=0.1)
            publish_model_request_activity("finished")
    return {}


def format_agent_requirement_ratio_label(requirements, prefix: str) -> str:
    data = requirements if isinstance(requirements, dict) else {}

    def as_number(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    low = as_number(data.get(f"{prefix}_ratio_min"))
    high = as_number(data.get(f"{prefix}_ratio_max"))
    if low is None and high is None:
        return ""
    if low is None:
        low = high
    if high is None:
        high = low
    if low is None or high is None:
        return ""
    if abs(low - high) < 0.001:
        return f"{low:g}"
    return f"{low:g}-{high:g}"


def update_chat_preview(path: Path, text: str, *, stage: str = "文案实时生成中", detail: str = "") -> None:
    preview = format_recognition_script_natural_lines(text)
    if not preview:
        return
    current = read_json(path)
    status = str(current.get("status") or "")
    if status in {"done", "error", "cancelled", "interrupted"}:
        return
    progress = max(96, min(98, int(current.get("progress") or 96)))
    update_job(
        path,
        status="chat-running",
        progress=progress,
        stage=stage,
        detail=detail or "模型正文正在实时返回，右侧会持续追加。",
        preview=preview[-STREAM_PREVIEW_MAX_CHARS:],
        previewChars=len(preview),
        streaming=True,
    )


def resolve_nonempty_video_recognition_delivery_candidate(
    job: dict | None,
    *,
    incomplete_script: str = "",
    recognized_text: str = "",
    allow_incomplete_script: bool = True,
    allow_persisted_script: bool = True,
    allow_recognized_text: bool = False,
) -> tuple[str, str]:
    """Failed writing attempts never have a deliverable candidate."""

    _ = (
        job,
        incomplete_script,
        recognized_text,
        allow_incomplete_script,
        allow_persisted_script,
        allow_recognized_text,
    )
    return "", ""


def complete_nonempty_video_recognition_delivery(
    job_path: Path,
    *,
    incomplete_script: str = "",
    recognized_text: str = "",
    reason: str = "",
    allow_incomplete_script: bool = True,
    allow_persisted_script: bool = True,
    allow_recognized_text: bool = False,
) -> dict:
    """Legacy compatibility hook; failed generation must remain failed."""

    _ = (
        job_path,
        incomplete_script,
        recognized_text,
        reason,
        allow_incomplete_script,
        allow_persisted_script,
        allow_recognized_text,
    )
    return {}


def chat_watchdog_timeout_seconds() -> int:
    try:
        timeout_seconds = int(
            os.environ.get("SHUYING_VIDEO_RECOGNITION_CHAT_WATCHDOG_SECONDS") or 300
        )
    except (TypeError, ValueError):
        timeout_seconds = 300
    return max(30, min(1800, timeout_seconds))


def chat_watchdog_int(value: object, default: int = 0) -> int:
    try:
        return int(value if value not in (None, "") else default)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def chat_watchdog_effective_timeout_seconds(
    job: dict | None,
    configured_timeout: int = 300,
) -> int:
    """Return the idle watchdog window for the current job state.

    The watchdog is an inactivity guard, not the model request's total
    deadline. While a transport has published a live hard deadline, use that
    deadline as the lower bound so a long prompt/output cannot be killed by
    the legacy 300-second idle value. Finished requests immediately fall
    back to the configured idle guard.
    """

    try:
        base_timeout = int(configured_timeout or 300)
    except (TypeError, ValueError, OverflowError):
        base_timeout = 300
    base_timeout = max(30, min(1800, base_timeout))
    current = job if isinstance(job, dict) else {}
    # Prompt assembly is local work performed before the model transport is
    # opened.  It can legitimately take longer than the legacy stream idle
    # guard for a large evidence package, so it must not consume the model's
    # no-progress budget.
    stage = str(current.get("internalStage") or current.get("stage") or "").strip()
    if "拼装提示词" in stage or "整理提示词" in stage:
        # Scale the preparation window from the actual payload instead of a
        # fixed allowance.  Evidence is the dominant local workload; the user
        # prompt and requested output add smaller, bounded amounts.
        def job_int(name):
            try:
                return max(0, int(current.get(name) or 0))
            except (TypeError, ValueError, OverflowError):
                return 0

        evidence_chars = max(
            job_int("evidenceReferenceChars"),
            job_int("recognizedChars"),
        )
        prompt_chars = job_int("promptChars")
        target_chars = job_int("targetWords")
        evidence_allowance = max(0, evidence_chars - 4000) // 40
        prompt_allowance = prompt_chars // 2000 * 10
        output_allowance = min(120, target_chars // 500 * 20)
        return max(base_timeout, min(7200, base_timeout + evidence_allowance + prompt_allowance + output_allowance))
    activity = current.get("modelRequestActivity")
    if not isinstance(activity, dict):
        return base_timeout
    state = str(activity.get("state") or "").strip().lower()
    if state not in {"started", "waiting", "running", "active"}:
        return base_timeout
    hard_timeout = chat_watchdog_int(activity.get("hardTimeoutSeconds"))
    if hard_timeout <= 0:
        return base_timeout
    return max(base_timeout, min(7200, hard_timeout))


def chat_watchdog_activity_signature(job: dict | None) -> tuple:
    """Return only customer-visible generation progress fields.

    ``updatedAt`` and logs are intentionally excluded because the watchdog's
    own diagnostic log writes update those fields and would keep a stalled job
    alive forever.  A new stage, a larger live preview, or an explicit long-form
    checkpoint all count as real progress.  A bounded in-flight model request
    also counts: its transport layer continues to enforce its own hard
    deadline, while the bridge watchdog must not confuse non-streaming JSON
    validation with a stalled request.
    """

    current = job if isinstance(job, dict) else {}

    checkpoint = current.get("longFormCheckpoint")
    if isinstance(checkpoint, dict):
        checkpoint_signature = (
            chat_watchdog_int(checkpoint.get("completedSegments")),
            chat_watchdog_int(checkpoint.get("completedChars")),
        )
    else:
        checkpoint_signature = (0, 0)
    model_request_activity = current.get("modelRequestActivity")
    if isinstance(model_request_activity, dict):
        request_state = str(model_request_activity.get("state") or "").strip().lower()
        request_signature = (
            chat_watchdog_int(model_request_activity.get("sequence")),
            str(model_request_activity.get("lastActivityAt") or "")
            if request_state in {"started", "waiting", "running", "active"}
            else "",
        )
    else:
        request_signature = 0
    return (
        str(current.get("status") or "").strip().lower(),
        str(current.get("stage") or "").strip(),
        str(current.get("internalStage") or "").strip(),
        str(current.get("detail") or "").strip(),
        chat_watchdog_int(current.get("progress")),
        chat_watchdog_int(current.get("previewChars")),
        checkpoint_signature,
        request_signature,
    )


def run_chat_watchdog(job_path: Path, timeout_seconds: int = 300) -> int:
    timeout_seconds = max(30, min(1800, int(timeout_seconds or 300)))
    started = time.monotonic()
    initial = read_json(job_path)
    last_activity_signature = chat_watchdog_activity_signature(initial)
    last_activity_at = started
    last_watchdog_log = 0.0
    append_log(job_path, f"文案生成 watchdog 已启动：连续无进展上限 {timeout_seconds}s。")
    while True:
        current = read_json(job_path)
        status_text = str(current.get("status") or "").strip().lower()
        if status_text in TERMINAL_JOB_STATUSES:
            return 0
        now = time.monotonic()
        activity_signature = chat_watchdog_activity_signature(current)
        if activity_signature != last_activity_signature:
            last_activity_signature = activity_signature
            last_activity_at = now
        elapsed = now - started
        idle_elapsed = now - last_activity_at
        effective_timeout_seconds = chat_watchdog_effective_timeout_seconds(
            current,
            timeout_seconds,
        )
        preview_chars = chat_watchdog_int(current.get("previewChars"))
        if idle_elapsed >= effective_timeout_seconds:
            detail = (
                f"当前文案生成连续 {effective_timeout_seconds} 秒没有新的正文预览或阶段进展；"
                f"已收到预览约 {preview_chars} 字。"
                "长稿总生成时长不受这个数值限制；这不是余额校验失败，系统未使用本地填充或截断正文。"
            )
            update_job(
                job_path,
                status="error",
                progress=max(96, min(99, chat_watchdog_int(current.get("progress"), 96))),
                stage="文案生成超时",
                detail=detail,
                streaming=False,
                preview="",
                previewChars=0,
                error="model_stream_timeout",
            )
            append_log(job_path, detail, "ERROR")
            return 1
        if idle_elapsed >= 60 and now - last_watchdog_log >= 30:
            last_watchdog_log = now
            append_log(
                job_path,
                    (
                        f"文案生成 watchdog：模型请求仍在等待完整结束，"
                        f"总耗时 {elapsed:.1f}s，距上次预览或阶段进展 {idle_elapsed:.1f}s，"
                        f"预览约 {preview_chars} 字。"
                    ),
                "INFO",
            )
        time.sleep(5.0)


def launch_chat_watchdog_process(job_path: Path, timeout_seconds: int) -> None:
    command = [
        sys.executable,
        "-m",
        "shuying_app.services.video_recognition_bridge",
        "watchdog",
        "--job",
        str(job_path),
        "--timeout",
        str(timeout_seconds),
    ]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    try:
        subprocess.Popen(
            command,
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception as error:
        append_log(job_path, f"文案生成 watchdog 启动失败：{error}", "WARN")


def chat_progress_for_stage(text: str, current_progress: int = 0) -> int | None:
    stage_text = str(text or "")
    if "读取完整证据" in stage_text:
        target = 91
    elif "补充剧情资料" in stage_text or "确认片源身份" in stage_text:
        target = 93
    elif "拼装提示词" in stage_text:
        target = 94
    elif "提交模型" in stage_text or "智能解说生成" in stage_text or "等待模型首字" in stage_text:
        target = 96
    elif "实时生成文案" in stage_text or "超长正文" in stage_text:
        target = 97
    elif any(marker in stage_text for marker in ("审查AI味", "质检", "验收", "终稿")):
        target = 98
    else:
        return None
    return max(min(98, current_progress), min(98, target))


def public_chat_stage_text(text: str, fallback: str = "正在生成文案") -> str:
    stage_text = str(text or "").strip()
    if not stage_text:
        return fallback
    if "失败" in stage_text or "错误" in stage_text:
        return stage_text
    if "取消" in stage_text or "停止" in stage_text:
        return "已停止生成"
    if "完成" in stage_text:
        return "文案生成完成"
    if "补充剧情资料" in stage_text:
        return "正在补充剧情资料"
    if any(marker in stage_text for marker in ("审查AI味", "质检", "验收", "终稿")):
        return "正在整理文案"
    if (
        "读取完整证据" in stage_text
        or "补充剧情资料" in stage_text
        or "确认片源身份" in stage_text
        or "拼装提示词" in stage_text
        or "提示词" in stage_text
        or "提交模型" in stage_text
        or "智能解说生成" in stage_text
        or "等待模型首字" in stage_text
        or "实时生成文案" in stage_text
    ):
        return "正在生成文案"
    return stage_text


def patch_messageboxes(job_path: Path) -> None:
    def log_box(kind: str, title: str = "", message: str = "", *_, **__) -> str:
        title = str(title or kind)
        message = str(message or "").strip()
        append_log(job_path, f"{title}：{message}" if message else title, "WARN")
        return "ok"

    messagebox.showinfo = lambda title="", message="", *a, **k: log_box("提示", title, message, *a, **k)
    messagebox.showwarning = lambda title="", message="", *a, **k: log_box("警告", title, message, *a, **k)
    messagebox.showerror = lambda title="", message="", *a, **k: log_box("错误", title, message, *a, **k)


def normalize_provider_key(label: str) -> str:
    return "shuying_official"


def apply_frontend_ai_settings(job: dict, job_path: Path) -> None:
    settings = job.get("apiSettings") if isinstance(job.get("apiSettings"), dict) else {}
    token = str(settings.get("apiKey") or "").strip()
    token_from_job = bool(token and not token.startswith("已保存") and "demo-key" not in token)
    provider_key = normalize_provider_key(settings.get("apiPlatform") or "")
    model = str(job.get("recognitionModel") or settings.get("recognitionModel") or "").strip()
    base_url = str(settings.get("apiBaseUrl") or "").strip()
    current = default_ai_api_settings()
    api_client = AggregateAIAPI(Path(PC_AI_SETTINGS_PATH)) if PC_AI_SETTINGS_PATH else AggregateAIAPI()
    try:
        current = api_client.load()
    except Exception:
        pass

    merged = normalize_ai_api_settings(current)
    preset = dict(AI_PROVIDER_PRESETS.get(provider_key) or AI_PROVIDER_PRESETS["shuying_official"])
    provider = dict(preset)
    provider.update(dict(merged.get("providers", {}).get(provider_key, {})))
    existing_token = str(provider.get("api_key") or provider.get("apiKey") or "").strip()
    if not token_from_job and not existing_token:
        append_log(job_path, "复制版识别桥接未在任务 JSON 中读取 API key，请先确认 PC AI 配置文件里已保存令牌。", "WARN")
        return
    if base_url:
        provider["base_url"] = base_url
    if model and model != "auto":
        provider["model"] = model
        options = list(provider.get("model_options") or [])
        if model not in options:
            options.insert(0, model)
        provider["model_options"] = options
    if token_from_job:
        provider["api_key"] = token
    merged.setdefault("providers", {})[provider_key] = provider
    merged["active_provider"] = provider_key
    try:
        api_client.save(merged)
        source = "任务配置" if token_from_job else "PC AI 配置文件"
        append_log(job_path, f"已使用{source}同步旧后台 AI 设置：{provider.get('name') or provider_key}", "INFO")
    except Exception as error:
        append_log(job_path, f"API 设置同步失败，继续使用旧后台本机配置：{error}", "WARN")


def patch_headless_app(app: MovieScriptWorkbench, job_path: Path) -> None:
    try:
        app.withdraw()
    except Exception:
        pass

    def append_backend_log(message, level="INFO"):
        # This bridge runs without Tk's mainloop and progress can arrive from
        # scene/OCR/ASR worker threads.  Calling the original UI method here
        # crosses into Tcl/Tk from arbitrary threads and can terminate Windows
        # with a native fail-fast (0xC0000409), which Python cannot catch.
        append_log(job_path, str(message or ""), level)

    app.append_backend_log = append_backend_log

    def append_progress(stage, ratio=0.0, detail="", *args, **kwargs):
        current = read_json(job_path)
        current_status = str(current.get("status") or "")
        percent = max(0, min(100, int(map_video_recognition_progress_ratio(ratio) * 100)))
        percent = max(percent, min(99, int(float(current.get("progress") or 0))))
        next_status = current_status if current_status.startswith("chat") else "running"
        if next_status.startswith("chat"):
            percent = max(min(98, int(current.get("progress") or 0)), min(98, percent))
        stage_text = str(stage or "处理中")
        if next_status.startswith("chat"):
            stage_text = public_chat_stage_text(stage_text)
        update_job(
            job_path,
            status=next_status,
            progress=percent,
            stage=stage_text,
            detail=str(detail or ""),
        )
        if detail:
            append_log(job_path, f"{stage}：{detail}", kwargs.get("level") or "INFO")

    app.append_video_copywriting_backend_progress = append_progress

    def set_progress(ratio, text=None, hint=None, color=None, cap=None, running=None, **kwargs):
        current = read_json(job_path)
        current_status = str(current.get("status") or "")
        percent = max(0, min(100, int(map_video_recognition_progress_ratio(ratio) * 100)))
        percent = max(percent, min(99, int(float(current.get("progress") or 0))))
        next_status = "running" if running is not False else current.get("status", "running")
        if current_status.startswith("chat"):
            next_status = current_status
            percent = max(min(98, int(current.get("progress") or 0)), min(98, percent))
        stage_text = str(text or current.get("stage") or "处理中")
        if current_status.startswith("chat"):
            stage_text = public_chat_stage_text(stage_text)
        update_job(
            job_path,
            status=next_status,
            progress=percent,
            stage=stage_text,
            detail=str(hint or current.get("detail") or ""),
        )

    app.set_video_copywriting_progress = set_progress

    def set_status(text, color=None):
        current = read_json(job_path)
        is_chat = str(current.get("status") or "").startswith("chat")
        updates = {
            "stage": public_chat_stage_text(text) if is_chat else str(text or ""),
            "detail": current.get("detail", ""),
        }
        if is_chat:
            # Keep the precise backend phase alongside the intentionally
            # compact customer-facing stage.  The watchdog uses this field
            # to budget local prompt assembly separately from model waiting.
            updates["internalStage"] = str(text or "")
        if is_chat:
            mapped_progress = chat_progress_for_stage(text, int(current.get("progress") or 0))
            if mapped_progress is not None:
                updates["status"] = "chat-running"
                updates["progress"] = mapped_progress
        update_job(job_path, **updates)

    app.set_video_copywriting_status = set_status

    def publish_model_request_activity(
        *,
        state="waiting",
        stage_label="",
        task_kind="",
        hard_timeout_seconds=None,
    ):
        """Publish a bounded model-request pulse without manufacturing script text.

        Long-form JSON verification has no customer-visible streaming body.  The
        transport layer has its own hard deadline, so while that request is
        still bounded and alive it must count as activity for the outer bridge
        watchdog.  Logs and ``updatedAt`` remain excluded from that watchdog.
        """

        current = read_json(job_path)
        if str(current.get("status") or "").strip().lower() in TERMINAL_JOB_STATUSES:
            return
        previous = current.get("modelRequestActivity")
        previous = previous if isinstance(previous, dict) else {}
        sequence = chat_watchdog_int(previous.get("sequence")) + 1
        try:
            bounded_timeout = max(0, int(float(hard_timeout_seconds or 0)))
        except (TypeError, ValueError, OverflowError):
            bounded_timeout = 0
        label = str(stage_label or "").strip()
        current_detail = str(current.get("detail") or "").strip()
        updates = {
            "modelRequestActivity": {
                "sequence": sequence,
                "state": str(state or "waiting"),
                "stage": label,
                "taskKind": str(task_kind or ""),
                "hardTimeoutSeconds": bounded_timeout,
                "lastActivityAt": datetime.now().isoformat(timespec="seconds"),
            }
        }
        if label and str(state or "") == "started":
            updates.update(
                {
                    "status": "chat-running",
                    "progress": max(96, min(98, chat_watchdog_int(current.get("progress"), 96))),
                    "stage": "正在整理文案",
                    "detail": f"正在进行{label}；模型仍在规定时限内返回验收结果。",
                }
            )
        elif not current_detail and label:
            updates["detail"] = f"正在进行{label}。"
        update_job(job_path, **updates)

    app.publish_video_copywriting_model_request_activity = publish_model_request_activity

    def publish_story_enrichment(enrichment, source_identity=None):
        pack = dict(enrichment or {}) if isinstance(enrichment, dict) else {}
        identity = dict(source_identity or {}) if isinstance(source_identity, dict) else {}
        available = bool(pack.get("enrichment_available") or pack.get("enrichmentAvailable"))
        status = str(pack.get("enrichment_status") or pack.get("enrichmentStatus") or "video_evidence_only")
        update_job(
            job_path,
            storyEnrichment=pack,
            storyEnrichmentAvailable=available,
            storyEnrichmentStatus=status,
            storyResearchText=str(pack.get("evidence_text") or ""),
            sourceIdentity=identity,
        )
        source_count = int(pack.get("source_count") or len(pack.get("sources") or []))
        if available:
            append_log(
                job_path,
                f"video_recognition_story_enrichment: status={status} sources={source_count} cache_hit={bool(pack.get('cache_hit'))}",
                "INFO",
            )
        elif pack.get("not_applicable") or pack.get("notApplicable"):
            append_log(
                job_path,
                f"video_recognition_story_enrichment: status={status} not_applicable=true",
                "INFO",
            )
        elif str(pack.get("error_code") or pack.get("errorCode") or "") in {
            "story_research_identity_unconfirmed",
            "story_research_multi_episode_video_evidence_only",
        }:
            append_log(
                job_path,
                f"video_recognition_story_enrichment: status={status} expected_video_only=true",
                "INFO",
            )
        else:
            append_log(
                job_path,
                f"video_recognition_story_enrichment: status={status} generation_allowed=true reason={str(pack.get('reason') or '')[:180]}",
                "WARN",
            )

    app.publish_video_recognition_story_enrichment = publish_story_enrichment

    def add_message(role, content, display_content=None, render=True):
        append_message(job_path, str(role or "assistant"), str(display_content or content or ""))

    app.append_video_copywriting_message = add_message

    def set_streaming_reply(text):
        update_chat_preview(job_path, str(text or ""))

    app.set_video_copywriting_streaming_reply = set_streaming_reply

    safe_after_targets = {
        "append_backend_log",
        "append_video_copywriting_backend_progress",
        "set_video_copywriting_progress",
        "set_video_copywriting_status",
        "append_video_copywriting_message",
        "set_video_copywriting_streaming_reply",
    }

    def after(ms, callback=None, *args):
        if callback is None:
            return "web-bridge-after"
        try:
            delay = int(ms or 0)
        except (TypeError, ValueError):
            delay = 0
        name = getattr(callback, "__name__", "")
        code_names = set(getattr(getattr(callback, "__code__", None), "co_names", ()) or ())
        safe_callback = bool(code_names & safe_after_targets) and not bool(
            code_names
            & {
                "winfo_exists",
                "configure",
                "config",
                "delete",
                "insert",
                "see",
                "update",
                "update_idletasks",
            }
        )
        if name == "launch_worker" or (delay == 0 and safe_callback):
            return callback(*args)
        return "web-bridge-skipped"

    app.after = after
    app.after_cancel = lambda *args, **kwargs: None

    def after_chat_task(task_id, callback):
        """Run the one required chat completion callback without opening generic UI callbacks."""
        if not callable(callback):
            return None
        cancelled = getattr(app, "is_video_copywriting_chat_cancelled", None)
        if callable(cancelled) and cancelled(task_id):
            return None
        return callback()

    # The normal Tk implementation wraps this callback in an anonymous lambda
    # before sending it through ``after(0, ...)``.  The generic headless
    # ``after`` gate intentionally rejects anonymous callbacks that do not name
    # an approved bridge writer, which also used to reject the final state
    # commit after the model had already returned a complete script.  Override
    # only this named lifecycle hook: arbitrary UI callbacks remain blocked by
    # the gate above, while the generated script can be committed to the
    # headless job before the bridge process exits.
    app.after_video_copywriting_chat_task = after_chat_task
    for name in (
        "refresh_video_copywriting_video_state",
        "render_video_copywriting_messages",
        "refresh_video_copywriting_increment_ratio_label",
        "update_video_copywriting_export_button_state",
        "generate_video_copywriting_preview",
        "draw_video_copywriting_preview",
        "clear_video_copywriting_pending_reply",
        "calculate_video_copywriting_increment_ratio_async",
        "schedule_video_copywriting_edit_budget_map",
        "schedule_video_copywriting_task_temp_cleanup",
        "flush_video_copywriting_realtime_draft",
        "flush_video_copywriting_stream_delta_to_box",
    ):
        setattr(app, name, lambda *args, **kwargs: None)


def create_app(job_path: Path) -> MovieScriptWorkbench:
    patch_messageboxes(job_path)
    append_log(job_path, "正在启动旧版视频识别后台 MovieScriptWorkbench。")
    app = MovieScriptWorkbench()
    patch_headless_app(app, job_path)
    return app


def translate_vision_model(value: str) -> str:
    value = str(value or "").strip()
    if not value or value == "auto":
        return AUTO_VISION_MODEL
    return value


def translate_chat_model(value: str, app: MovieScriptWorkbench | None = None) -> str:
    value = str(value or "").strip()
    if value and value != "auto":
        return value
    if app is not None:
        try:
            _, provider = app.ai_api.get_provider()
            model = str((provider or {}).get("model") or "").strip()
            if model:
                return model
        except Exception:
            pass
    return AUTO_CHAT_MODEL


def resolve_job_video_path(job: dict, *, require_existing_file: bool = True) -> tuple[Path | None, str]:
    raw_path = str(job.get("videoPath") or "").strip()
    if not raw_path:
        if not require_existing_file:
            fallback_name = str(job.get("videoName") or "cached_video").strip() or "cached_video"
            return Path(fallback_name), ""
        return None, "任务缺少视频路径。"
    video_path = Path(raw_path).expanduser()
    if not video_path.is_absolute():
        video_path = (ROOT / video_path).resolve()
    if not video_path.exists():
        if not require_existing_file:
            return video_path, ""
        return video_path, "视频不存在。"
    if not video_path.is_file():
        if not require_existing_file:
            return video_path, ""
        return video_path, "视频路径不是文件。"
    return video_path, ""


def normalize_original_ratio_label(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.search(r"(\d+)", text)
    if not match:
        return ""
    value_int = int(match.group(1))
    allowed = (5, 10, 15, 20, 25, 30)
    nearest = min(allowed, key=lambda item: abs(item - value_int))
    return f"{nearest}%原片占比"


def parse_ratio_bounds(value: str) -> tuple[float | None, float | None]:
    text = str(value or "").strip()
    if not text:
        return None, None
    nums = [float(item) for item in re.findall(r"\d+(?:\.\d+)?", text)]
    if not nums:
        return None, None
    low, high = min(nums), max(nums)
    if high <= 1:
        low *= 100
        high *= 100
    return float(low), float(high)


def normalize_recognition_ratio_contract_item(
    low: float | None,
    high: float | None = None,
    *,
    source: str = "",
    raw: str = "",
    inherited: bool = False,
) -> dict:
    try:
        low_value = float(low)
        high_value = float(high if high is not None else low)
    except (TypeError, ValueError):
        return {}
    low_value, high_value = min(low_value, high_value), max(low_value, high_value)
    if low_value <= 0 or high_value <= 0:
        return {}
    if high_value <= 1:
        low_value *= 100
        high_value *= 100
    if low_value > 100:
        return {}
    high_value = min(high_value, 100.0)
    label = f"{low_value:g}%" if abs(low_value - high_value) <= 0.0001 else f"{low_value:g}%-{high_value:g}%"
    return {
        "min": low_value,
        "max": high_value,
        "target": (low_value + high_value) / 2.0,
        "label": label,
        "raw": str(raw or label).strip(),
        "source": str(source or "").strip(),
        "inherited": bool(inherited),
    }


def extract_recognition_labeled_ratio(text: str, labels: tuple[str, ...], *, source: str = "", inherited: bool = False) -> dict:
    value = str(text or "")
    if not value:
        return {}
    label_pattern = "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True) if label)
    if not label_pattern:
        return {}
    clauses = re.split(r"[。！？!?；;，,、\n\r]+", value)
    for clause in clauses:
        clause = str(clause or "").strip()
        if not clause or not re.search(label_pattern, clause):
            continue
        if not re.search(r"(占比|比例|百分比|%|％|百分之)", clause):
            continue
        low, high = parse_ratio_bounds(clause)
        item = normalize_recognition_ratio_contract_item(
            low,
            high,
            source=source,
            raw=clause[:120],
            inherited=inherited,
        )
        if item:
            return item
    return {}


def build_recognition_chat_ratio_contract(
    prompt: str,
    history_messages: list[dict] | None = None,
) -> dict:
    current = {
        "increment_ratio": extract_recognition_labeled_ratio(
            prompt,
            ("语义增量", "信息增量", "剧情增量", "非剧情信息", "增量", "能量"),
            source="current_user_message",
        ),
        "dialogue_ratio": extract_recognition_labeled_ratio(
            prompt,
            ("真实对白", "白占比", "原声", "原片", "对白", "台词"),
            source="current_user_message",
        ),
    }
    current = {key: value for key, value in current.items() if value}
    inherited: dict[str, dict] = {}
    for message in reversed(list(history_messages or [])):
        if not isinstance(message, dict) or str(message.get("role") or "") != "user":
            continue
        content = str(message.get("content") or "")
        if "increment_ratio" not in inherited:
            item = extract_recognition_labeled_ratio(
                content,
                ("语义增量", "信息增量", "剧情增量", "非剧情信息", "增量", "能量"),
                source="previous_user_message",
                inherited=True,
            )
            if item:
                inherited["increment_ratio"] = item
        if "dialogue_ratio" not in inherited:
            item = extract_recognition_labeled_ratio(
                content,
                ("真实对白", "白占比", "原声", "原片", "对白", "台词"),
                source="previous_user_message",
                inherited=True,
            )
            if item:
                inherited["dialogue_ratio"] = item
        if "increment_ratio" in inherited and "dialogue_ratio" in inherited:
            break
    resolved: dict[str, dict] = {}
    resolved.update(inherited)
    resolved.update(current)
    return resolved


def apply_job_options_to_app(app: MovieScriptWorkbench, job: dict, job_path: Path) -> None:
    ratio_label = normalize_original_ratio_label(job.get("originalRatio"))
    ratio_var = getattr(app, "video_copywriting_original_ratio_var", None)
    if ratio_label and hasattr(ratio_var, "set"):
        ratio_var.set(ratio_label)
        append_log(job_path, f"已同步原片占比：{ratio_label}")
    granularity = str(job.get("granularity") or "").strip()
    if granularity:
        app.video_recognition_pc_granularity = granularity


def inspect_counts(evidence_path: str, text: str = "") -> dict:
    counts = {"人物关系": 0, "冲突节点": 0, "可写段落": 0}
    manifest = Path(str(evidence_path or ""))
    base = manifest.parent if manifest.is_file() else manifest
    candidates = [
        base / "writing_event_track.json",
        base / "final_story_track.json",
        base / "project_manifest.json",
    ]
    combined = text
    for path in candidates:
        try:
            if path.exists():
                combined += "\n" + path.read_text(encoding="utf-8", errors="ignore")[:400000]
        except OSError:
            pass
    counts["人物关系"] = len(set(re.findall(r"(人物关系|角色|主角|反派|父亲|母亲|儿子|女儿|朋友|同伴)", combined)))
    counts["冲突节点"] = len(re.findall(r"(冲突|矛盾|危机|反转|追问|对峙|失踪|真相|威胁)", combined))
    counts["可写段落"] = max(0, len(re.findall(r"(剧情桶|story_bucket|writing_event|scene|事件|镜头)", combined)) // 12)
    return {
        "人物关系": min(max(counts["人物关系"], 0), 99),
        "冲突节点": min(max(counts["冲突节点"], 0), 99),
        "可写段落": min(max(counts["可写段落"], 0), 99),
    }


def run_recognition(job_path: Path) -> int:
    job = read_json(job_path)
    video_path, video_path_error = resolve_job_video_path(job)
    if video_path_error:
        update_job(job_path, status="error", progress=0, stage=video_path_error.rstrip("。"), detail=str(video_path or ""))
        return 2

    started = time.time()
    update_job(job_path, status="running", progress=1, stage="准备", detail="正在启动旧后台全感知识别链路")
    apply_frontend_ai_settings(job, job_path)
    app = None
    recognized_text = ""
    try:
        app = create_app(job_path)
        apply_job_options_to_app(app, job, job_path)
        model = translate_vision_model(job.get("recognitionModel"))
        app.video_copywriting_video_path.set(str(video_path))
        app.video_copywriting_model_var.set(model)
        app.video_copywriting_task_id += 1
        task_id = app.video_copywriting_task_id
        app.video_copywriting_running = True
        app.video_copywriting_last_result = ""
        app.video_copywriting_last_script = ""
        app.video_copywriting_messages = []
        app.video_copywriting_conversation_memory = []
        app.video_copywriting_turns = 0
        app.video_copywriting_project_evidence_path = ""
        app.video_copywriting_selected_model_raw = model
        app.video_copywriting_runtime_recognition_model = model
        app.video_copywriting_allow_recognition_model_switch = model == AUTO_VISION_MODEL
        append_log(job_path, f"旧后台识别开始：video={video_path} model={model}")

        cache_hit = False
        try:
            cache_hit = bool(app.restore_video_copywriting_recognition_from_recent_cache(task_id, str(video_path), selected_model=model))
        except Exception as error:
            append_log(job_path, f"二十四小时缓存恢复失败，继续完整识别：{error}", "WARN")
        if not cache_hit:
            result = app.run_video_copywriting_full_recognition(str(video_path), model, task_id)
            raw_result = str(
                result
                or getattr(app, "video_copywriting_last_result", "")
                or ""
            ).strip()
            rebuilt_payload, rebuilt_source = app.build_video_copywriting_jiying_style_recognized_text(
                raw_result,
                getattr(app, "video_copywriting_project_evidence_path", ""),
            )
            accepted_payload = str(rebuilt_payload or raw_result or "").strip()
            if not accepted_payload:
                raise RuntimeError(
                    "视频处理结束，但没有产生轨道证据、桶证据或识别文本；"
                    "请检查视频文件是否损坏或格式是否可读取。"
                )
            app.finish_video_copywriting_recognition(
                task_id,
                True,
                {
                    "recognized_payload": raw_result or accepted_payload,
                    "rebuilt_payload": accepted_payload,
                    "rebuilt_source": rebuilt_source,
                },
            )

        evidence_path = resolve_backend_output_path_text(getattr(app, "video_copywriting_project_evidence_path", ""))
        recognized_text = str(getattr(app, "video_copywriting_last_result", "") or "").strip()
        recovery_source = ""
        if evidence_path:
            recovery_payload, recovery_source = app.build_video_copywriting_jiying_style_recognized_text(
                recognized_text,
                evidence_path,
            )
            if str(recovery_payload or "").strip():
                recognized_text = str(recovery_payload).strip()
        state = {}
        degraded = not bool(evidence_path)
        if evidence_path and hasattr(app, "inspect_video_copywriting_full_writing_evidence_state"):
            state = app.inspect_video_copywriting_full_writing_evidence_state(evidence_path)
            if not state.get("ok"):
                degraded = True
                state["degraded"] = True
                state["accepted_with_fallback"] = bool(recognized_text)
                append_log(
                    job_path,
                    "完整轨道存在质量或完整性提示，已保留现有证据并继续完成识别："
                    + str(state.get("reason") or "未提供具体原因"),
                    "WARN",
                )
        if not recognized_text:
            raise RuntimeError(
                "视频处理结束，但所有识别证据均为空；"
                "请检查视频文件是否损坏、是否有读取权限或编码是否受支持。"
            )
        elapsed = time.time() - started
        metrics = inspect_counts(evidence_path, recognized_text)
        completion_detail = (
            "识别已完成；部分结构化轨道未达到建议质量，系统已自动使用现有完整证据继续。"
            if degraded
            else "已接入完整全感知识别结果，可以继续发送文案要求。"
        )
        update_job(
            job_path,
            status="done",
            progress=100,
            stage="识别完成",
            detail=completion_detail,
            elapsedSeconds=round(elapsed, 1),
            evidencePath=evidence_path,
            recognizedText=recognized_text,
            recognizedChars=len(recognized_text),
            evidenceState=state,
            evidenceMode="degraded" if degraded else "full",
            evidenceFallbackSource=recovery_source if degraded else "",
            metrics=metrics,
            cacheHit=cache_hit,
        )
        append_message(
            job_path,
            "assistant",
            (
                "视频识别完成。部分结构化轨道存在质量提示，系统已自动使用现有证据继续；"
                "现在可以直接输入文案要求。"
                if degraded
                else "视频识别完成，已拿到完整全感知写作证据。现在可以继续输入文案要求。"
            ),
            metrics=metrics,
        )
        append_log(job_path, f"旧后台识别完成：cache_hit={cache_hit} elapsed={elapsed:.1f}s evidence={evidence_path}")
        return 0
    except Exception as error:
        recovered_job = complete_nonempty_video_recognition_delivery(
            job_path,
            incomplete_script=str(
                getattr(app, "video_copywriting_last_incomplete_script", "") or ""
            ) if app is not None else "",
            recognized_text=recognized_text,
            reason=str(error),
            allow_recognized_text=False,
        )
        if str(recovered_job.get("status") or "").strip().lower() == "done":
            return 0
        update_job(
            job_path,
            status="error",
            progress=0,
            stage="识别未完成",
            detail=str(error)[:1200],
            preview="",
            previewChars=0,
            traceback=traceback.format_exc(),
        )
        append_log(job_path, f"识别未完成：{error}", "ERROR")
        return 1
    finally:
        if app is not None:
            try:
                app.destroy()
            except Exception:
                pass


def run_chat(job_path: Path, prompt: str) -> int:
    job = read_json(job_path)
    prompt = str(prompt or "").strip()
    if not prompt:
        update_job(job_path, status="done", detail="请输入文案要求后再发送。")
        return 2
    chat_mode = recognition_chat_mode_for_user_text(prompt)
    evidence_chat = chat_mode == RECOGNITION_CHAT_MODE_EVIDENCE
    evidence_path = resolve_backend_output_path_text(job.get("evidencePath"))
    recognized_text = str(job.get("recognizedText") or "").strip()
    if not recognized_text and not evidence_path:
        update_job(job_path, status="error", stage="未完成识别", detail="请先完成视频识别。")
        return 2
    video_path, video_path_error = resolve_job_video_path(job, require_existing_file=False)
    if video_path_error:
        update_job(job_path, status="error", stage=video_path_error.rstrip("。"), detail=str(video_path or ""))
        return 2

    previous_messages = job.get("messages") if isinstance(job.get("messages"), list) else []
    existing_context_summary = str(
        job.get("contextSummary")
        or job.get("conversationSummary")
        or ""
    ).strip()
    context_summary = build_recognition_chat_context_summary(
        previous_messages,
        existing_context_summary,
    )
    history_messages = build_recognition_chat_history_messages(previous_messages)
    contract_history_messages = [
        {
            "role": "user",
            "content": str(item.get("content") or "").strip(),
        }
        for item in previous_messages
        if isinstance(item, dict)
        and str(item.get("role") or "").strip().lower() == "user"
        and str(item.get("content") or "").strip()
    ]

    started = time.time()
    start_updates = {
        "status": "chat-running",
        "progress": 90,
        "stage": "AI 对话中" if evidence_chat else "文案生成中",
        "detail": "旧后台正在读取完整证据并回答问题" if evidence_chat else "旧后台正在读取完整证据并生成文案",
        "preview": "",
        "previewChars": 0,
        "streaming": False,
        "chatMode": chat_mode,
        "fallbackUsed": False,
        "fallbackSource": "",
        "qualityWarning": False,
        "qualityAccepted": None,
        "deliveryWarnings": [],
    }
    if not evidence_chat:
        start_updates.update(
            script="",
            scriptPath="",
            scriptChars=0,
        )
    update_job(
        job_path,
        _start_new_chat_attempt=True,
        **start_updates,
    )
    append_message(job_path, "user", prompt)
    apply_frontend_ai_settings(job, job_path)
    app = None

    def trace_chat_step(label: str) -> None:
        try:
            append_log(job_path, f"chat diagnostic: {label}; elapsed={time.time() - started:.1f}s")
        except Exception:
            pass

    try:
        app = create_app(job_path)
        apply_job_options_to_app(app, job, job_path)
        app.video_copywriting_video_path.set(str(video_path))
        app.video_copywriting_project_evidence_path = evidence_path
        trace_chat_step("legacy app ready and job options applied")
        if not recognized_text and evidence_path:
            recognized_text, _source = app.build_video_copywriting_jiying_style_recognized_text("", evidence_path)
        evidence_seed_context = {
            "project_evidence_path": evidence_path,
            "video_path": str(video_path),
            "require_full_writing_evidence": True,
            "strict_full_writing_evidence": True,
        }
        recognized_text = app.ensure_video_copywriting_full_writing_evidence_for_chat(
            recognized_text,
            evidence_seed_context,
        )
        trace_chat_step(f"full writing evidence prepared, recognized_chars={len(recognized_text)}")
        evidence_path = str(evidence_seed_context.get("project_evidence_path") or evidence_path)
        evidence_reference, evidence_reference_compacted = build_recognition_evidence_reference(recognized_text)
        trace_chat_step(
            f"chat evidence reference built, chars={len(evidence_reference)}, compacted={bool(evidence_reference_compacted)}"
        )
        app.video_copywriting_project_evidence_path = evidence_path
        app.video_copywriting_last_result = recognized_text
        app.video_copywriting_last_result_video_path = str(video_path)
        previous_script = str(job.get("script") or "").strip()
        app.video_copywriting_last_script = previous_script
        app.video_copywriting_messages = []
        app.video_copywriting_conversation_memory = []
        app.video_copywriting_turns = 0

        model = translate_chat_model(job.get("chatModel"), app)
        app.video_copywriting_chat_model_var.set(model)
        provider = app.get_active_ai_provider_settings()
        candidates = app.get_video_copywriting_chat_model_candidates(model, provider, allow_fallback=False)
        trace_chat_step(f"chat model candidates resolved, model={model}, count={len(candidates)}")
        if not candidates:
            raise RuntimeError(f"旧后台没有解析到可用文案模型：{model}")
        target_info = (
            {
                "min": 0,
                "max": 0,
                "target": 0,
                "explicit": False,
                "source": "recognition_evidence_chat",
            }
            if evidence_chat
            else app.get_video_copywriting_generation_target_info(prompt)
        )
        trace_chat_step(f"target info parsed: {json.dumps(target_info, ensure_ascii=False, sort_keys=True)[:260]}")
        personal_memory_instruction = str(job.get("personalMemoryInstruction") or "").strip()
        style_instruction = ""
        try:
            selected_style_instruction = app.build_jiying_commentary_style_instruction()
            style_instruction = "\n\n".join(
                part
                for part in (selected_style_instruction, personal_memory_instruction)
                if str(part or "").strip()
            )
        except Exception:
            style_instruction = personal_memory_instruction

        def publish_long_form_checkpoint(checkpoint) -> None:
            data = checkpoint if isinstance(checkpoint, dict) else {}
            if not data or not str(data.get("signature") or "").strip():
                update_job(job_path, longFormCheckpoint=None)
                return

            def checkpoint_int(*keys) -> int:
                for key in keys:
                    try:
                        value = int(data.get(key) or 0)
                    except (TypeError, ValueError, OverflowError):
                        value = 0
                    if value > 0:
                        return value
                return 0

            try:
                checkpoint_updated_at = float(data.get("updated_at") or time.time())
                if not math.isfinite(checkpoint_updated_at):
                    checkpoint_updated_at = time.time()
            except (TypeError, ValueError, OverflowError):
                checkpoint_updated_at = time.time()

            # Only publish progress metadata to the bridge job.  The accepted
            # model-authored text and validated plan stay in the atomic local
            # checkpoint file so the task JSON and logs never duplicate them.
            update_job(
                job_path,
                longFormCheckpoint={
                    "signature": str(data.get("signature") or "")[:24],
                    "completedSegments": checkpoint_int("completed_segments", "completedSegments"),
                    "completedChars": checkpoint_int("completed_chars", "completedChars"),
                    "segmentCount": checkpoint_int("segment_count", "segmentCount"),
                    "nextSegmentIndex": checkpoint_int("next_segment_index", "nextSegmentIndex"),
                    "updatedAt": checkpoint_updated_at,
                },
            )

        chat_context = {
            "recognized_text": recognized_text,
            "video_content_reference": evidence_reference,
            "writing_evidence_reference": evidence_reference,
            "evidence_reference_compacted": evidence_reference_compacted,
            "history_messages": history_messages,
            "contract_history_messages": contract_history_messages,
            "conversation_summary": context_summary,
            "context_policy": RECOGNITION_CHAT_CONTEXT_POLICY,
            "memory_turn_count": len([item for item in history_messages if item.get("role") == "user"]),
            "current_script": previous_script,
            "current_script_chars": app.count_video_copywriting_script_chars(previous_script) if previous_script else 0,
            "movie_name": video_path.stem if video_path else "",
            "video_path": str(video_path),
            "project_evidence_path": evidence_path,
            "long_form_checkpoint_root": str(job_path.parent / "long_form_checkpoints"),
            "style_instruction": style_instruction,
            "require_full_writing_evidence": True,
            "strict_full_writing_evidence": True,
            "recognition_chat_mode": chat_mode,
            "long_form_checkpoint_callback": publish_long_form_checkpoint,
        }
        if video_copywriting_requires_dialogue_output_format(prompt, chat_context):
            chat_context["output_format"] = "[角色名]台词"
        cached_source_identity = job.get("sourceIdentity") or job.get("source_identity")
        if isinstance(cached_source_identity, dict) and cached_source_identity:
            chat_context["source_identity"] = dict(cached_source_identity)
        cached_story_enrichment = job.get("storyEnrichment") or job.get("story_enrichment")
        if isinstance(cached_story_enrichment, dict) and cached_story_enrichment:
            chat_context["story_enrichment"] = dict(cached_story_enrichment)
            chat_context["storyEnrichment"] = dict(cached_story_enrichment)
        update_job(
            job_path,
            contextSummary=context_summary,
            contextSummaryChars=len(context_summary),
            contextPolicy=RECOGNITION_CHAT_CONTEXT_POLICY,
            historyMessageCount=len(history_messages),
            evidenceReferenceChars=len(evidence_reference),
            evidenceReferenceCompacted=evidence_reference_compacted,
            evidencePath=evidence_path,
            recognizedText=recognized_text,
            recognizedChars=len(recognized_text),
        )
        trace_chat_step("chat context written to job cache")
        if not evidence_chat and hasattr(app, "resolve_video_copywriting_generation_target_info_for_chat"):
            target_info = app.resolve_video_copywriting_generation_target_info_for_chat(
                prompt,
                chat_context=chat_context,
                current_target_info=target_info,
            )
            trace_chat_step(f"contextual target info resolved: {json.dumps(target_info, ensure_ascii=False, sort_keys=True)[:260]}")
        target_info = adapt_video_copywriting_default_target_info_to_evidence(
            target_info,
            recognized_text,
        )
        target_info = normalize_video_recognition_script_target_info(target_info)
        if target_info.get("default_target_adapted"):
            trace_chat_step(
                "default target adapted to evidence: "
                f"original={target_info.get('original_default_target')}, "
                f"target={target_info.get('target')}, "
                f"supported={target_info.get('evidence_supported_target')}"
            )
            append_log(
                job_path,
                (
                    "未填写具体字数，已按当前识别证据自适应目标字数："
                    f"{target_info.get('original_default_target')} -> {target_info.get('target')} 字"
                ),
            )
        target_info = dict(target_info or {})
        if isinstance(target_info, dict):
            chat_context["target_info"] = dict(target_info)
            rewrite_request = bool(
                getattr(app, "is_video_copywriting_contextual_rewrite_request", lambda _text: False)(prompt)
            )
            chat_context["active_task_contract"] = {
                "target_info": dict(target_info),
                "inherited": bool(target_info.get("inherited")),
                "source": str(target_info.get("source") or ""),
                "rewrite_request": rewrite_request,
                "previous_script_chars": chat_context.get("current_script_chars", 0),
            }
            try:
                target_min = int(target_info.get("min") or 0)
            except (TypeError, ValueError):
                target_min = 0
            try:
                target_max = int(target_info.get("max") or 0)
            except (TypeError, ValueError):
                target_max = 0
            if target_min > 0:
                chat_context["word_min"] = target_min
            if target_max > 0:
                chat_context["word_max"] = target_max
            target_updates = {"targetInfo": dict(target_info)}
            if target_min > 0:
                target_updates["wordMin"] = target_min
            if target_max > 0:
                target_updates["wordMax"] = target_max
            try:
                target_value = int(target_info.get("target") or 0)
            except (TypeError, ValueError):
                target_value = 0
            if target_value > 0:
                target_updates["targetWords"] = target_value
            try:
                target_seconds = int(target_info.get("target_seconds") or target_info.get("duration_seconds") or 0)
            except (TypeError, ValueError):
                target_seconds = 0
            if target_seconds > 0:
                target_updates["targetSeconds"] = target_seconds
            update_job(job_path, **target_updates)
            trace_chat_step(
                "target contract cached: "
                f"min={target_min or 0}, max={target_max or 0}, target={target_value or 0}, rewrite={rewrite_request}"
            )
        if not evidence_chat and hasattr(app, "get_video_copywriting_original_ratio_percent"):
            original_ratio = app.get_video_copywriting_original_ratio_percent()
            if original_ratio is not None and "original_ratio_requirement" not in chat_context:
                chat_context["original_ratio"] = float(original_ratio)
            trace_chat_step(f"original ratio resolved: {original_ratio if original_ratio is not None else 'none'}")
        trace_chat_step(
            "cached increment ratio ignored; only the current request or user chat history may set a ratio contract"
        )
        ratio_contract = {}
        if evidence_chat:
            trace_chat_step("skipping copywriting ratio contract for evidence chat")
        else:
            trace_chat_step("applying fast recognition ratio contract")
            ratio_contract = build_recognition_chat_ratio_contract(
                prompt,
                contract_history_messages,
            )
        if not evidence_chat and ratio_contract:
            chat_context["ratio_contract"] = dict(ratio_contract)
            active_contract = chat_context.get("active_task_contract")
            if not isinstance(active_contract, dict):
                active_contract = {}
                chat_context["active_task_contract"] = active_contract
            active_contract["ratio_contract"] = dict(ratio_contract)
            increment_contract = ratio_contract.get("increment_ratio")
            if isinstance(increment_contract, dict) and increment_contract:
                low = float(increment_contract.get("min", 0.0) or 0.0)
                high = float(increment_contract.get("max", low) or low)
                if abs(low - high) <= 0.0001:
                    chat_context["increment_ratio"] = low
                    chat_context.pop("increment_ratio_min", None)
                    chat_context.pop("increment_ratio_max", None)
                else:
                    chat_context["increment_ratio_min"] = low
                    chat_context["increment_ratio_max"] = high
                    chat_context.pop("increment_ratio", None)
            dialogue_contract = ratio_contract.get("dialogue_ratio")
            if isinstance(dialogue_contract, dict) and dialogue_contract:
                low = float(dialogue_contract.get("min", 0.0) or 0.0)
                high = float(dialogue_contract.get("max", low) or low)
                target = float(dialogue_contract.get("target", (low + high) / 2.0) or 0.0)
                chat_context["original_ratio_min"] = low
                chat_context["original_ratio_max"] = high
                chat_context["original_ratio"] = target
                chat_context["original_ratio_requirement"] = {
                    "source": dialogue_contract.get("source") or "chat_contract",
                    "target": target,
                    "lower": low,
                    "upper": high,
                    "label": dialogue_contract.get("label") or "",
                    "raw": dialogue_contract.get("raw") or "",
                    "strict": True,
                    "inherited": bool(dialogue_contract.get("inherited")),
                }
            target_info = dict(target_info or {})
            target_info["ratio_contract"] = dict(ratio_contract)
            chat_context["target_info"] = dict(target_info)
        trace_chat_step(
            f"fast ratio contract applied: {json.dumps(ratio_contract or {}, ensure_ascii=False, sort_keys=True)[:260]}"
        )
        if evidence_chat:
            append_log(job_path, "视频识别续聊识别为证据对话：跳过文案 Agent 任务单。")
        else:
            try:
                from shuying_app.agent_runtime.contracts import AgentComponent
                from shuying_app.agent_runtime.requirements import build_agent_requirements

                trace_chat_step("building agent requirements")
                requirements = build_agent_requirements(
                    AgentComponent.VIDEO_COPYWRITING,
                    instruction=prompt,
                    context=chat_context,
                )
                chat_context["agent_requirements"] = requirements.model_dump(mode="json")
                trace_chat_step("agent requirements built")
            except Exception as error:
                append_log(job_path, f"视频识别文案任务合同构造失败，已使用基础提示词继续：{error}", "WARN")
        trace_chat_step("writing evidence fallback already verified; model call starting")
        app.video_copywriting_chat_task_id += 1
        task_id = app.video_copywriting_chat_task_id
        app.video_copywriting_chat_running = True
        app.video_copywriting_chat_cancel_requested = False
        app.video_copywriting_last_script = ""
        app.video_copywriting_active_chat_context = {}
        append_log(
            job_path,
            (
                f"旧后台证据对话开始：model={model} prompt={prompt[:80]}"
                if evidence_chat
                else f"旧后台文案生成开始：model={model} prompt={prompt[:80]}"
            ),
        )
        watchdog_timeout_seconds = chat_watchdog_timeout_seconds()
        launch_chat_watchdog_process(job_path, watchdog_timeout_seconds)
        chat_watchdog_stop = threading.Event()
        chat_watchdog_timed_out = threading.Event()
        model_call_started = time.monotonic()

        def chat_worker_watchdog() -> None:
            timeout_seconds = watchdog_timeout_seconds
            last_watchdog_log = 0.0
            initial = read_json(job_path)
            last_activity_signature = chat_watchdog_activity_signature(initial)
            last_activity_at = model_call_started
            while not chat_watchdog_stop.wait(5.0):
                current = read_json(job_path)
                status_text = str(current.get("status") or "").strip().lower()
                if status_text in {"done", "error", "cancelled", "interrupted"}:
                    return
                now = time.monotonic()
                activity_signature = chat_watchdog_activity_signature(current)
                if activity_signature != last_activity_signature:
                    last_activity_signature = activity_signature
                    last_activity_at = now
                elapsed = now - model_call_started
                idle_elapsed = now - last_activity_at
                effective_timeout_seconds = chat_watchdog_effective_timeout_seconds(
                    current,
                    timeout_seconds,
                )
                preview_chars = chat_watchdog_int(current.get("previewChars"))
                if idle_elapsed >= effective_timeout_seconds:
                    chat_watchdog_timed_out.set()
                    try:
                        app.video_copywriting_chat_cancel_requested = True
                        app.video_copywriting_chat_task_id += 1
                    except Exception:
                        pass
                    detail = (
                        f"当前文案生成连续 {effective_timeout_seconds} 秒没有新的正文预览或阶段进展；"
                        f"已收到预览约 {preview_chars} 字。"
                        "长稿总生成时长不受这个数值限制；这不是余额校验失败，系统未使用本地填充或截断正文。"
                    )
                    update_job(
                        job_path,
                        status="error",
                        progress=max(96, min(99, chat_watchdog_int(current.get("progress"), 96))),
                        stage="文案生成超时",
                        detail=detail,
                        streaming=False,
                        preview="",
                        previewChars=0,
                        error="model_stream_timeout",
                    )
                    append_log(job_path, detail, "ERROR")
                    return
                if idle_elapsed >= 60 and now - last_watchdog_log >= 30:
                    last_watchdog_log = now
                    append_log(
                        job_path,
                        (
                            f"文案生成 watchdog：模型流式请求仍在等待完整结束，"
                            f"总耗时 {elapsed:.1f}s，距上次预览或阶段进展 {idle_elapsed:.1f}s，"
                            f"预览约 {preview_chars} 字。"
                        ),
                        "INFO",
                    )

        watchdog_thread = threading.Thread(
            target=chat_worker_watchdog,
            name="shuying-video-recognition-chat-watchdog",
            daemon=True,
        )
        watchdog_thread.start()
        try:
            app._video_copywriting_chat_worker(task_id, prompt, candidates, chat_context, True, target_info)
        finally:
            chat_watchdog_stop.set()
        if chat_watchdog_timed_out.is_set():
            raise RuntimeError("当前模型流式生成超时，未交付完整正文。")
        try:
            app.update()
            app.update_idletasks()
        except Exception:
            pass
        post_worker_job = read_json(job_path)
        post_worker_status = str(post_worker_job.get("status") or "").strip().lower()
        if post_worker_status == "error":
            detail = str(post_worker_job.get("detail") or post_worker_job.get("stage") or "").strip()
            raise RuntimeError(detail or "旧后台文案生成失败，未发布成稿。")
        transport_error = str(getattr(app, "video_copywriting_last_generation_transport_error", "") or "").strip()
        if transport_error:
            raise RuntimeError(
                "模型本次没有完整返回正文，未交付正式成稿；"
                + transport_error[:500]
            )
        active_context = getattr(app, "video_copywriting_active_chat_context", {})
        active_context = active_context if isinstance(active_context, dict) else {}
        result_chat_mode = str(
            active_context.get("recognition_chat_mode")
            or chat_context.get("recognition_chat_mode")
            or chat_mode
            or ""
        ).strip()
        if result_chat_mode == RECOGNITION_CHAT_MODE_EVIDENCE:
            answer = str(getattr(app, "video_copywriting_last_answer", "") or "").strip()
            if not answer:
                answer = str(getattr(app, "video_copywriting_last_script", "") or "").strip()
            if is_recognition_progress_placeholder(answer):
                raise RuntimeError("旧后台只返回了进度占位内容，未生成可用回复。")
            if not answer:
                raise RuntimeError("旧后台没有生成可用回复。")
            answer_chars = len(re.sub(r"\s+", "", answer))
            elapsed = time.time() - started
            story_enrichment = active_context.get("story_enrichment") or active_context.get("storyEnrichment")
            if not isinstance(story_enrichment, dict):
                story_enrichment = chat_context.get("story_enrichment") or chat_context.get("storyEnrichment")
            story_enrichment = dict(story_enrichment or {}) if isinstance(story_enrichment, dict) else {}
            source_identity = active_context.get("source_identity")
            if not isinstance(source_identity, dict):
                source_identity = chat_context.get("source_identity")
            source_identity = dict(source_identity or {}) if isinstance(source_identity, dict) else {}
            previous_script_chars = count_recognition_script_visible_chars(previous_script) if previous_script else 0
            update_job(
                job_path,
                status="done",
                progress=100,
                streaming=False,
                stage="AI 回复完成",
                detail="已由旧后台使用完整全感知证据回答本轮问题，未覆盖当前文案。",
                elapsedSeconds=round(elapsed, 1),
                answer=answer,
                answerChars=answer_chars,
                preview=answer,
                previewChars=answer_chars,
                chatMode=RECOGNITION_CHAT_MODE_EVIDENCE,
                script=previous_script,
                scriptChars=previous_script_chars,
                metrics=drop_model_semantic_metrics(job.get("metrics") or {}),
                metricsMissing=[],
                metricsSource="not_applicable",
                deliveryWarnings=[],
                recognizedText=recognized_text,
                recognizedChars=len(recognized_text),
                storyEnrichment=story_enrichment,
                storyEnrichmentAvailable=bool(
                    story_enrichment.get("enrichment_available") or story_enrichment.get("enrichmentAvailable")
                ),
                storyEnrichmentStatus=str(
                    story_enrichment.get("enrichment_status")
                    or story_enrichment.get("enrichmentStatus")
                    or "video_evidence_only"
                ),
                storyResearchText=str(story_enrichment.get("evidence_text") or ""),
                sourceIdentity=source_identity,
            )
            append_message(
                job_path,
                "assistant",
                answer,
                script=False,
                chatMode=RECOGNITION_CHAT_MODE_EVIDENCE,
            )
            final_job = read_json(job_path)
            final_messages = final_job.get("messages") if isinstance(final_job.get("messages"), list) else []
            final_context_summary = build_recognition_chat_context_summary(
                final_messages,
                context_summary,
            )
            update_job(
                job_path,
                contextSummary=final_context_summary,
                contextSummaryChars=len(final_context_summary),
                contextPolicy=RECOGNITION_CHAT_CONTEXT_POLICY,
                historyMessageCount=len(build_recognition_chat_history_messages(final_messages)),
                evidenceReferenceChars=len(evidence_reference),
                evidenceReferenceCompacted=evidence_reference_compacted,
            )
            append_log(job_path, f"旧后台证据对话完成：chars={answer_chars} elapsed={elapsed:.1f}s")
            return 0

        raw_script = str(getattr(app, "video_copywriting_last_script", "") or "")
        if is_recognition_progress_placeholder(raw_script):
            raise RuntimeError("旧后台只返回了进度占位文案，未生成可用正文。")
        effective_target_info = (
            dict(active_context.get("target_info"))
            if isinstance(active_context.get("target_info"), dict)
            else dict(target_info or {})
        )
        segmented_long_delivery = bool(
            active_context.get("segmented_long_delivery")
            or chat_context.get("segmented_long_delivery")
        )
        # This is the model's completed script.  The former display formatter
        # could split sentences, drop list numbers, and discard everything
        # before an incidental “正文：” marker.  Preserve every direct model
        # draft byte-for-byte apart from newline normalization.
        script = raw_script.replace("\r\n", "\n").replace("\r", "\n").strip()
        if is_recognition_progress_placeholder(script):
            raise RuntimeError("旧后台只返回了进度占位文案，未生成可用正文。")
        if not script:
            raise RuntimeError("旧后台没有生成可用文案正文。")
        try:
            script_chars = int(
                app.count_video_copywriting_script_chars_by_generation_rules(
                    script,
                    user_text=prompt,
                    target_info=effective_target_info,
                )
            )
        except Exception:
            script_chars = count_recognition_script_visible_chars(script)
        if segmented_long_delivery:
            strict_target_info = dict(effective_target_info or {})
            strict_target_info["explicit"] = True
            target_failure = recognition_explicit_word_target_failure(script_chars, strict_target_info)
        else:
            target_failure = recognition_explicit_word_target_failure(script_chars, effective_target_info)
        delivery_warnings: list[str] = []
        quality_payload = active_context.get("agent_quality_payload")
        quality_payload = quality_payload if isinstance(quality_payload, dict) else {}
        delivery_warning = active_context.get("delivery_warning")
        delivery_warning = delivery_warning if isinstance(delivery_warning, dict) else {}
        direct_model_length_miss_delivery = bool(
            not segmented_long_delivery
            and target_failure
        )
        if direct_model_length_miss_delivery and delivery_warning:
            warning_message = str(delivery_warning.get("message") or "").strip()
            warning_code = str(delivery_warning.get("code") or "").strip()
            warning_text = "文案质量提醒，已原样交付当前模型生成稿。"
            if warning_code:
                warning_text += f"（{warning_code}）"
            if warning_message:
                warning_text += f" {warning_message}"
            delivery_warnings.append(warning_text)
            append_log(job_path, warning_text, "WARN")
        finish_warning = str(getattr(app, "video_copywriting_last_generation_finish_warning", "") or "").strip()
        if finish_warning:
            delivery_warnings.append(finish_warning)
            append_log(job_path, f"文案首稿接口提醒：{finish_warning}", "WARN")
        if target_failure:
            target_warning = target_failure.rstrip("。") + "；已交付大模型一次生成结果，未使用本地兜底或补写。"
            if target_warning not in delivery_warnings:
                delivery_warnings.append(target_warning)
            append_log(job_path, f"文案首稿字数提醒：{target_warning}", "WARN")
        elapsed = time.time() - started
        story_enrichment = active_context.get("story_enrichment") or active_context.get("storyEnrichment")
        if not isinstance(story_enrichment, dict):
            story_enrichment = chat_context.get("story_enrichment") or chat_context.get("storyEnrichment")
        story_enrichment = dict(story_enrichment or {}) if isinstance(story_enrichment, dict) else {}
        source_identity = active_context.get("source_identity")
        if not isinstance(source_identity, dict):
            source_identity = chat_context.get("source_identity")
        source_identity = dict(source_identity or {}) if isinstance(source_identity, dict) else {}
        quality_metrics = collect_video_recognition_script_metrics(active_context, script)
        metrics = drop_model_semantic_metrics(job.get("metrics") or {})
        metrics.update(quality_metrics)
        # The first writer result is always the only delivered script. Quality
        # state is resolved after the independent read-only review below.
        metrics.update(
            {
                "fallbackUsed": False,
                "fallback_used": False,
                "bestAvailableFallbackUsed": False,
                "best_available_fallback_used": False,
                "fallbackSource": "",
                "fallback_source": "",
            }
        )
        delivery_state_updates: dict[str, object] = {
            "fallbackUsed": False,
            "fallbackSource": "",
        }
        if delivery_warnings:
            existing_warnings = metrics.get("qualityIssueMessages") or metrics.get("quality_issue_messages") or []
            if not isinstance(existing_warnings, list):
                existing_warnings = [str(existing_warnings)] if str(existing_warnings or "").strip() else []
            merged_warnings = list(existing_warnings)
            for warning in delivery_warnings:
                if warning and warning not in merged_warnings:
                    merged_warnings.append(warning)
            metrics["qualityIssueMessages"] = merged_warnings
            metrics["quality_issue_messages"] = merged_warnings
            metrics["deliveryWarning"] = True
            metrics["delivery_warning"] = True
            metrics["qualityWarning"] = True
            metrics["quality_warning"] = True
            delivery_state_updates["qualityWarning"] = True
            metrics["targetWordWarning"] = delivery_warnings[0]
            metrics["target_word_warning"] = delivery_warnings[0]
        agent_requirements = active_context.get("agent_requirements") or chat_context.get("agent_requirements")
        agent_requirements = agent_requirements if isinstance(agent_requirements, dict) else {}
        increment_ratio_label = format_agent_requirement_ratio_label(agent_requirements, "increment")
        original_ratio_label = format_agent_requirement_ratio_label(agent_requirements, "original")
        if not original_ratio_label:
            original_ratio_label = str(job.get("originalRatio") or "").strip()
        output_dir = job_path.parent / "outputs"
        output_dir.mkdir(parents=True, exist_ok=True)
        script_path = output_dir / f"{job_path.stem}_script.txt"
        script_temp_path = script_path.with_name(f".{script_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            script_temp_path.write_text(script, encoding="utf-8")
            # A Windows preview can briefly retain the old TXT handle.  The
            # model draft is already complete at this boundary, so retry only
            # the atomic publish before treating the finished draft as lost.
            for replace_attempt in range(3):
                try:
                    os.replace(script_temp_path, script_path)
                    break
                except PermissionError:
                    if replace_attempt >= 2:
                        raise
                    time.sleep(0.1 * (replace_attempt + 1))
        finally:
            if script_temp_path.is_file():
                try:
                    script_temp_path.unlink()
                except OSError:
                    pass
        # The chat worker owns the sole post-generation model audit.  The
        # bridge only publishes that already-completed read-only result after
        # atomically persisting the exact writer output; it must never start a
        # second metrics request here.
        audit_payload = active_context.get("agent_quality_payload")
        audit_payload = audit_payload if isinstance(audit_payload, dict) else {}
        audit_complete_value = audit_payload.get(
            "metricsAuditComplete",
            audit_payload.get(
                "metrics_audit_complete",
                active_context.get(
                    "metricsAuditComplete",
                    active_context.get("metrics_audit_complete", False),
                ),
            ),
        )
        audit_read_only_value = audit_payload.get(
            "metricsAuditReadOnly",
            audit_payload.get(
                "metrics_audit_read_only",
                active_context.get(
                    "metricsAuditReadOnly",
                    active_context.get("metrics_audit_read_only", False),
                ),
            ),
        )
        try:
            metrics_audit_call_count = int(
                audit_payload.get("metricsAuditCallCount")
                or audit_payload.get("metrics_audit_call_count")
                or active_context.get("metricsAuditCallCount")
                or active_context.get("metrics_audit_call_count")
                or 0
            )
        except (TypeError, ValueError):
            metrics_audit_call_count = 0
        semantic_metrics_required = bool(active_context.get("ratio_metrics_required", True))
        metrics_audit_complete = bool(audit_complete_value) and (
            not semantic_metrics_required or not missing_model_semantic_metric_keys(metrics)
        )
        if not semantic_metrics_required or not metrics_audit_complete:
            metrics = drop_model_semantic_metrics(metrics)
        metrics["metricsAuditComplete"] = metrics_audit_complete
        metrics["metrics_audit_complete"] = metrics_audit_complete
        metrics["metricsAuditReadOnly"] = bool(audit_read_only_value)
        metrics["metrics_audit_read_only"] = bool(audit_read_only_value)
        metrics["metricsAuditCallCount"] = metrics_audit_call_count
        metrics["metrics_audit_call_count"] = metrics_audit_call_count
        metrics_missing = (
            missing_model_semantic_metric_keys(metrics)
            if semantic_metrics_required
            else []
        )
        metrics_source = (
            video_recognition_metrics_source(metrics)
            if semantic_metrics_required
            else "local_word_count_only"
        )
        review_outcome = resolve_video_recognition_read_only_review_outcome(
            active_context,
            metrics,
        )
        length_accepted = video_recognition_script_length_accepted(
            script_chars,
            effective_target_info,
        )
        # Length is a transparent target metric, not a content-quality gate.
        # The model owns the delivered draft; a length miss is reported through
        # lengthAccepted/deliveryWarnings without rewriting or rejecting it.
        quality_accepted = bool(
            review_outcome["available"]
            and review_outcome["passed"]
        )
        quality_warning = not quality_accepted
        metrics.update(
            {
                "qualityReviewAvailable": bool(review_outcome["available"]),
                "quality_review_available": bool(review_outcome["available"]),
                "qualityReviewPassed": bool(review_outcome["passed"]),
                "quality_review_passed": bool(review_outcome["passed"]),
                "lengthAccepted": length_accepted,
                "length_accepted": length_accepted,
                "qualityAccepted": quality_accepted,
                "quality_accepted": quality_accepted,
                "qualityWarning": quality_warning,
                "quality_warning": quality_warning,
            }
        )
        delivery_state_updates.update(
            {
                "qualityReviewAvailable": bool(review_outcome["available"]),
                "qualityReviewPassed": bool(review_outcome["passed"]),
                "lengthAccepted": length_accepted,
                "qualityAccepted": quality_accepted,
                "qualityWarning": quality_warning,
            }
        )
        if not semantic_metrics_required:
            append_log(
                job_path,
                "单次正文商业路线仅执行本地字数验收，未发起隐藏语义指标调用。",
            )
        elif not metrics_audit_complete:
            append_log(
                job_path,
                "最终成稿只读审计未返回完整语义占比字段："
                + "、".join(metrics_missing),
                "WARN",
            )
        else:
            append_log(job_path, "最终成稿只读审计已返回完整语义占比字段。")
        update_job(
            job_path,
            status="done",
            progress=100,
            streaming=False,
            stage="文案生成完成",
            detail=(
                "已由旧后台使用完整全感知证据生成。"
                if not delivery_warnings
                else "已交付大模型一次生成文案，字数/质量提醒已记录；未使用本地兜底或补写。"
            ),
            elapsedSeconds=round(elapsed, 1),
            script=script,
            scriptPath=str(script_path),
            scriptChars=script_chars,
            metrics=metrics,
            metricsMissing=metrics_missing,
            metricsSource=metrics_source,
            deliveryWarnings=delivery_warnings,
            incrementRatio=increment_ratio_label,
            originalRatio=original_ratio_label,
            recognizedText=recognized_text,
            recognizedChars=len(recognized_text),
            storyEnrichment=story_enrichment,
            storyEnrichmentAvailable=bool(
                story_enrichment.get("enrichment_available") or story_enrichment.get("enrichmentAvailable")
            ),
            storyEnrichmentStatus=str(
                story_enrichment.get("enrichment_status")
                or story_enrichment.get("enrichmentStatus")
                or "video_evidence_only"
            ),
            storyResearchText=str(story_enrichment.get("evidence_text") or ""),
            sourceIdentity=source_identity,
            **delivery_state_updates,
        )
        append_message(
            job_path,
            "assistant",
            script,
            script=True,
            metrics=metrics,
            metricsMissing=metrics_missing,
            deliveryWarnings=delivery_warnings,
        )
        final_job = read_json(job_path)
        final_messages = final_job.get("messages") if isinstance(final_job.get("messages"), list) else []
        final_context_summary = build_recognition_chat_context_summary(
            final_messages,
            context_summary,
        )
        update_job(
            job_path,
            contextSummary=final_context_summary,
            contextSummaryChars=len(final_context_summary),
            contextPolicy=RECOGNITION_CHAT_CONTEXT_POLICY,
            historyMessageCount=len(build_recognition_chat_history_messages(final_messages)),
            evidenceReferenceChars=len(evidence_reference),
            evidenceReferenceCompacted=evidence_reference_compacted,
        )
        append_log(job_path, f"旧后台文案生成完成：chars={script_chars} elapsed={elapsed:.1f}s")
        pending_publish_signature = str(
            active_context.get("long_form_pending_publish_signature")
            or getattr(app, "video_copywriting_long_form_pending_publish_signature", "")
            or ""
        ).strip()
        if segmented_long_delivery and pending_publish_signature:
            clear_checkpoint = getattr(app, "clear_video_copywriting_long_form_checkpoint", None)
            if callable(clear_checkpoint):
                try:
                    clear_checkpoint(pending_publish_signature)
                except Exception as cleanup_error:
                    # The script and job have already been committed.  A stale
                    # recovery checkpoint is safe to retry or prune later and
                    # must not turn a successful customer delivery into an
                    # error after publication.
                    try:
                        append_log(
                            job_path,
                            f"超长正文检查点清理失败，已保留供后续自动清理：{cleanup_error}",
                            "WARN",
                        )
                    except Exception:
                        pass
        return 0
    except Exception as error:
        recovered_job = complete_nonempty_video_recognition_delivery(
            job_path,
            incomplete_script=str(
                getattr(app, "video_copywriting_last_incomplete_script", "") or ""
            ) if app is not None else "",
            recognized_text=recognized_text,
            reason=str(error),
            # During this still-running call, an old completed script or the
            # recognition source must not be mistaken for the current turn's
            # draft. The PC bridge enables those persisted candidates only
            # after the child has exited without publishing a terminal job.
            allow_persisted_script=False,
            allow_incomplete_script=False,
            allow_recognized_text=False,
        )
        if str(recovered_job.get("status") or "").strip().lower() == "done":
            return 0
        update_job(
            job_path,
            status="error",
            streaming=False,
            stage="文案生成失败",
            detail=str(error)[:1200],
            preview="",
            previewChars=0,
            traceback=traceback.format_exc(),
        )
        append_log(job_path, f"文案生成失败：{error}", "ERROR")
        return 1
    finally:
        if app is not None:
            try:
                app.destroy()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run", help="run legacy video recognition")
    run_parser.add_argument("--job", required=True)
    chat_parser = sub.add_parser("chat", help="run legacy video copywriting chat")
    chat_parser.add_argument("--job", required=True)
    chat_parser.add_argument("--prompt", required=True)
    watchdog_parser = sub.add_parser("watchdog", help="watch a chat job and mark stream timeout")
    watchdog_parser.add_argument("--job", required=True)
    watchdog_parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args(argv)
    job_path = Path(args.job).resolve()
    if args.command == "run":
        return run_recognition(job_path)
    if args.command == "chat":
        return run_chat(job_path, args.prompt)
    if args.command == "watchdog":
        return run_chat_watchdog(job_path, args.timeout)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

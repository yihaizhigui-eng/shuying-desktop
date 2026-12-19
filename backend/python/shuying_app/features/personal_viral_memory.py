# -*- coding: utf-8 -*-
"""Commercial local per-account viral writing memory for AI generation.

The engine is intentionally self-contained: every customer PC gets a durable
SQLite memory database per account, optional SQLite FTS5 full-text retrieval,
JSON snapshots for easy support inspection, weighted learning from feedback,
and deterministic prompt guidance before every AI call.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import tempfile
import threading
import time
import unicodedata
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

from shuying_app.features.video_copywriting.result_paths import result_filesystem_path


PERSONAL_MEMORY_MARKER = "PERSONAL_VIRAL_MEMORY_V1"
INDEX_VERSION = 3
DB_VERSION = 4
MAX_SAMPLES = 5000
MAX_TOKENS_PER_SAMPLE = 520
MIN_TRAINING_CHARS = 20
DB_FILENAME = "memory.sqlite3"
RRF_K = 60.0
WAL_CHECKPOINT_BYTES = 16 * 1024 * 1024
SEMANTIC_VECTOR_DIMS = 128
SEMANTIC_RELEVANCE_THRESHOLD = 0.18

SOURCE_USER_UPLOAD = "user_upload"
SOURCE_VIDEO_EXTRACT = "video_extract"
SOURCE_DATA_FEEDBACK = "data_feedback"
SOURCE_USER_EDITED = "user_edited"
SOURCE_AI_GENERATED = "ai_generated"
SOURCE_BUILTIN = "builtin"
SOURCE_UNKNOWN = "unknown"

SAMPLE_TIER_CORE = "core"
SAMPLE_TIER_ACTIVE = "active"
SAMPLE_TIER_ARCHIVE = "archive"

SAMPLE_TIER_LABELS = {
    SAMPLE_TIER_CORE: "核心样本",
    SAMPLE_TIER_ACTIVE: "活跃样本",
    SAMPLE_TIER_ARCHIVE: "归档样本",
}

CONTENT_DOMAIN_GENERAL = "general_copy"
CONTENT_DOMAIN_SHORT_VIDEO = "short_video"
CONTENT_DOMAIN_FILM = "film_commentary"
CONTENT_DOMAIN_AI_MANGA = "ai_manga_drama"
CONTENT_DOMAIN_AI_VIDEO = "ai_video"
CONTENT_DOMAIN_DAILY_TALK = "daily_talk"

CONTENT_DOMAIN_LABELS = {
    CONTENT_DOMAIN_GENERAL: "通用文案",
    CONTENT_DOMAIN_SHORT_VIDEO: "短视频文案",
    CONTENT_DOMAIN_FILM: "影视/剧情解说",
    CONTENT_DOMAIN_AI_MANGA: "AI漫剧/漫画短剧",
    CONTENT_DOMAIN_AI_VIDEO: "AI视频文案",
    CONTENT_DOMAIN_DAILY_TALK: "日常口播",
}

GENERIC_CONTENT_DOMAINS = {"", CONTENT_DOMAIN_GENERAL, CONTENT_DOMAIN_SHORT_VIDEO}

_SEMANTIC_CONCEPT_ALIASES = {
    "opening_hook": (
        "黄金三秒",
        "前三秒",
        "3秒",
        "三秒",
        "钩子",
        "开头",
        "开场",
        "起手",
        "冷启动",
        "第一句",
        "第一幕",
        "入戏",
    ),
    "pressure_conflict": (
        "压迫",
        "压力",
        "逼到",
        "绝路",
        "危险",
        "危机",
        "困境",
        "冲突",
        "紧张",
        "没路可走",
        "代价",
        "处境",
    ),
    "reversal_reveal": (
        "反转",
        "反差",
        "翻出来",
        "真相",
        "身份",
        "暴露",
        "揭开",
        "突然",
        "局面变了",
        "问题来了",
    ),
    "cliffhanger": (
        "悬念",
        "留扣",
        "下一集",
        "集尾",
        "追问",
        "卡在",
        "未完",
        "还没完",
        "继续看",
        "钩住",
    ),
    "oral_human": (
        "口播",
        "真人",
        "自然",
        "接地气",
        "人味",
        "短句",
        "停顿",
        "像人说",
        "顺口",
        "配音",
    ),
    "story_causality": (
        "因果",
        "动机",
        "选择",
        "后果",
        "关系",
        "人物",
        "剧情",
        "故事",
        "推进",
        "承接",
    ),
    "ai_manga_series": (
        "AI漫剧",
        "漫剧",
        "漫画短剧",
        "漫画剧",
        "连续",
        "连载",
        "出图",
        "女主",
        "反派",
        "复仇",
    ),
    "ai_video_visual": (
        "AI视频",
        "数字人",
        "镜头",
        "画面",
        "动作",
        "场景",
        "可生成",
        "视频脚本",
    ),
    "daily_talk": (
        "日常口播",
        "生活",
        "通勤",
        "种草",
        "干货",
        "知识分享",
        "个人IP",
        "个人 ip",
        "vlog",
    ),
    "film_commentary": (
        "影视",
        "电影",
        "短剧",
        "解说",
        "原片",
        "对白",
        "字幕",
        "听译",
        "剧情解说",
    ),
    "commercial_copy": (
        "卖点",
        "种草",
        "转化",
        "成交",
        "爆款",
        "播放量",
        "完播",
        "点赞",
        "文案",
        "短视频",
    ),
}

_STOPWORDS = {
    "的",
    "了",
    "和",
    "是",
    "在",
    "就",
    "都",
    "而",
    "及",
    "与",
    "着",
    "或",
    "一个",
    "这个",
    "那个",
    "他们",
    "我们",
    "你们",
    "自己",
    "没有",
    "不是",
    "然后",
    "因为",
    "所以",
    "但是",
    "学习",
    "样本",
    "数据",
    "反馈",
    "账号",
    "默认",
    "文案",
    "电影",
    "视频",
    "生成",
    "需要",
    "本次",
    "这个",
    "这一",
    "the",
    "and",
    "for",
    "that",
    "with",
}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _json_default(value: Any) -> str:
    if isinstance(value, Path):
        return str(value)
    return str(value)


def _safe_save_json(path: Path, payload: Any) -> None:
    path = result_filesystem_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, default=_json_default)
    # A valid destination must not become too long because its temporary name
    # repeats the filename and process/thread identifiers. Keep it on the same
    # filesystem so the final replacement remains atomic.
    fd, temporary_name = tempfile.mkstemp(prefix="", suffix=".tmp", dir=path.parent)
    temp = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _safe_load_json(path: Path, fallback: Any) -> Any:
    try:
        path = result_filesystem_path(path)
        if path.exists():
            return json.loads(path.read_text("utf-8-sig"))
    except Exception:
        return fallback
    return fallback


def _json_compact(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=_json_default)


def _json_value(value: Any, fallback: Any) -> Any:
    if value is None or value == "":
        return fallback
    try:
        loaded = json.loads(str(value))
    except Exception:
        return fallback
    return loaded


def _compact_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = re.sub(r"```(?:json|txt|text|markdown)?|```", "", value, flags=re.IGNORECASE)
    return re.sub(r"\s+", "", value).strip()


def _clean_training_text(text: str) -> str:
    lines = []
    for raw_line in str(text or "").replace("\r\n", "\n").splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        if line:
            lines.append(line)
    return "\n".join(lines).strip()


def _count_chars(text: str) -> int:
    return len(_compact_text(text))


def _digest_text(text: str) -> str:
    return hashlib.sha256(_compact_text(text).encode("utf-8", errors="ignore")).hexdigest()[:24]


def _safe_name(value: str, fallback: str = "default") -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    text = re.sub(r"[\\/:*?\"<>|\s]+", "_", text).strip("._-")
    ascii_part = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_").lower()
    digest = hashlib.sha1(text.encode("utf-8", errors="ignore")).hexdigest()[:10]
    return f"{(ascii_part or fallback)[:32]}_{digest}"


def _float_value(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _line_samples(text: str) -> dict[str, list[str]]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return {"opening": [], "middle": [], "ending": []}
    midpoint = max(len(lines) // 2 - 2, 0)
    return {
        "opening": lines[:3],
        "middle": lines[midpoint: midpoint + 3],
        "ending": lines[-3:],
    }


def _sentence_examples(text: str, limit: int = 8) -> list[str]:
    banned = ("以下是", "下面是", "根据识别", "总的来说", "值得注意", "作为AI", "我将")
    examples: list[str] = []
    seen: set[str] = set()
    for raw_line in str(text or "").splitlines():
        for part in re.split(r"(?<=[。！？!?])\s*|\n+", raw_line):
            sentence = part.strip()
            compact = _compact_text(sentence)
            if len(compact) < 14 or len(compact) > 90:
                continue
            if any(marker in compact for marker in banned):
                continue
            key = compact[:48]
            if key in seen:
                continue
            seen.add(key)
            examples.append(sentence)
            if len(examples) >= limit:
                return examples
    return examples


def _count_dialogue_lines(text: str) -> int:
    return sum(1 for line in str(text or "").splitlines() if re.match(r"^\s*\[[^\]\n]{1,32}\]\s*\S+", line))


def _count_increment_lines(text: str) -> int:
    return sum(1 for line in str(text or "").splitlines() if re.search(r"^\s*\[[^\]\n]*(增量|补充|伏笔|心理|动机|镜头)[^\]\n]*\]", line))


def _classify_source_kind(source: str, explicit: str = "") -> str:
    value = f"{explicit} {source}".strip().lower()
    if explicit in {
        SOURCE_USER_UPLOAD,
        SOURCE_VIDEO_EXTRACT,
        SOURCE_DATA_FEEDBACK,
        SOURCE_USER_EDITED,
        SOURCE_AI_GENERATED,
        SOURCE_BUILTIN,
        SOURCE_UNKNOWN,
    }:
        return explicit
    if re.search(r"data[_-]?feedback|feedback|用户反馈|数据反馈|反馈库", value):
        return SOURCE_DATA_FEEDBACK
    if re.search(r"user[_-]?edited|人工改|用户修改|编辑保存", value):
        return SOURCE_USER_EDITED
    if re.search(r"user[_-]?upload|upload|用户上传|用户导入|用户提供", value):
        return SOURCE_USER_UPLOAD
    if re.search(r"video[_-]?extract|software[_-]?extract|ocr|subtitle|字幕|视频提取|软件提取|识别", value):
        return SOURCE_VIDEO_EXTRACT
    if re.search(r"ai|generated|software[_-]?generated|生成|改写|精选|洗稿|导出|复制", value):
        return SOURCE_AI_GENERATED
    if re.search(r"builtin|内置", value):
        return SOURCE_BUILTIN
    return SOURCE_UNKNOWN


def _normalize_content_domain(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip().lower()
    if not text:
        return ""
    if text in CONTENT_DOMAIN_LABELS:
        return text
    if re.search(r"ai\s*漫|漫剧|漫画短剧|漫画剧|comic|manga|manhua", text, flags=re.IGNORECASE):
        return CONTENT_DOMAIN_AI_MANGA
    if re.search(r"电影|影视|剧集|电视剧|短剧解说|剧情解说|电影解说|影评|原片|film|movie|tv|drama recap", text, flags=re.IGNORECASE):
        return CONTENT_DOMAIN_FILM
    if re.search(r"日常口播|真人口播|口播|vlog|个人IP|个人 ip|知识分享|干货|教程|种草|带货", text, flags=re.IGNORECASE):
        return CONTENT_DOMAIN_DAILY_TALK
    if re.search(r"ai\s*视频|aivideo|数字人|生成视频|视频脚本|视频文案|video script|ai video", text, flags=re.IGNORECASE):
        return CONTENT_DOMAIN_AI_VIDEO
    if re.search(r"短视频|爆款|文案|copy|script", text, flags=re.IGNORECASE):
        return CONTENT_DOMAIN_SHORT_VIDEO
    return CONTENT_DOMAIN_GENERAL


def _content_domain_label(domain: Any) -> str:
    value = _normalize_content_domain(domain) or CONTENT_DOMAIN_GENERAL
    return CONTENT_DOMAIN_LABELS.get(value, "通用文案")


def _record_content_domain(record: dict[str, Any], fallback_text: str = "") -> str:
    explicit_values = [
        record.get("contentDomain"),
        record.get("content_domain"),
        record.get("domain"),
        record.get("contentType"),
        record.get("content_type"),
        record.get("projectType"),
        record.get("project_type"),
        record.get("useCase"),
        record.get("use_case"),
        record.get("copyType"),
        record.get("copy_type"),
        record.get("mediaType"),
        record.get("media_type"),
        record.get("category"),
        record.get("mode"),
    ]
    tags = record.get("tags")
    if isinstance(tags, list):
        explicit_values.extend(tags[:8])
    for value in explicit_values:
        domain = _normalize_content_domain(value)
        if domain:
            return domain
    context = " ".join(
        str(part or "")
        for part in (
            record.get("title"),
            record.get("name"),
            record.get("summary"),
            record.get("source"),
            fallback_text[:600],
        )
    )
    return _normalize_content_domain(context) or CONTENT_DOMAIN_GENERAL


def _content_domain_score(query_domain: str, sample_domain: str) -> float:
    query = _normalize_content_domain(query_domain)
    sample = _normalize_content_domain(sample_domain)
    if not query or not sample:
        return 0.0
    if query == sample:
        return 8.0
    if query in GENERIC_CONTENT_DOMAINS or sample in GENERIC_CONTENT_DOMAINS:
        return 1.5
    return -2.0


def _source_base_weight(source_kind: str) -> float:
    return {
        SOURCE_DATA_FEEDBACK: 2.0,
        SOURCE_USER_EDITED: 1.8,
        SOURCE_USER_UPLOAD: 1.45,
        SOURCE_VIDEO_EXTRACT: 1.25,
        SOURCE_UNKNOWN: 0.9,
        SOURCE_AI_GENERATED: 0.35,
        SOURCE_BUILTIN: 0.25,
    }.get(source_kind, 0.8)


def _source_authority(source_kind: str) -> float:
    return {
        SOURCE_DATA_FEEDBACK: 6.0,
        SOURCE_USER_EDITED: 5.0,
        SOURCE_USER_UPLOAD: 4.0,
        SOURCE_VIDEO_EXTRACT: 3.0,
        SOURCE_UNKNOWN: 2.0,
        SOURCE_AI_GENERATED: 1.0,
        SOURCE_BUILTIN: 0.5,
    }.get(source_kind, 1.0)


def _tokenize(text: str) -> dict[str, float]:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    counts: Counter[str] = Counter()
    for word in re.findall(r"[a-z0-9]{2,}", value):
        if word not in _STOPWORDS:
            counts[word] += 1.0
    cjk = re.sub(r"[^\u3400-\u9fff]+", "", value)
    for width, boost in ((2, 1.8), (3, 2.2), (4, 1.2)):
        if len(cjk) < width:
            continue
        for index in range(len(cjk) - width + 1):
            token = cjk[index:index + width]
            if token not in _STOPWORDS:
                counts[token] += boost
    return dict(counts.most_common(MAX_TOKENS_PER_SAMPLE))


def _token_score(query_tokens: dict[str, float], sample_tokens: dict[str, float]) -> float:
    if not query_tokens or not sample_tokens:
        return 0.0
    overlap = 0.0
    for token, query_weight in query_tokens.items():
        if token in sample_tokens:
            overlap += min(float(query_weight), float(sample_tokens[token]))
    query_total = max(sum(float(value) for value in query_tokens.values()), 1.0)
    sample_total = max(sum(float(value) for value in sample_tokens.values()), 1.0)
    return (overlap / query_total) * 68.0 + (overlap / sample_total) * 24.0


def _semantic_feature_tokens(text: str, tokens: dict[str, float] | None = None) -> dict[str, float]:
    value = unicodedata.normalize("NFKC", str(text or "")).lower()
    features: Counter[str] = Counter()
    token_counts = tokens or _tokenize(value)
    for token, weight in list(token_counts.items())[:MAX_TOKENS_PER_SAMPLE]:
        token_text = str(token or "").strip()
        if len(token_text) >= 2 and token_text not in _STOPWORDS:
            features[f"tok:{token_text}"] += min(float(weight), 6.0)
    for concept, aliases in _SEMANTIC_CONCEPT_ALIASES.items():
        hits = 0
        for alias in aliases:
            alias_text = unicodedata.normalize("NFKC", alias).lower()
            if alias_text and alias_text in value:
                hits += 1
        if hits:
            features[f"concept:{concept}"] += min(5.0, 2.0 + hits * 0.7)
    return dict(features)


def _semantic_concepts(text: str, tokens: dict[str, float] | None = None) -> set[str]:
    return {
        key.split(":", 1)[1]
        for key in _semantic_feature_tokens(text, tokens)
        if key.startswith("concept:")
    }


def _semantic_concept_score(query_concepts: set[str], sample_concepts: set[str]) -> float:
    if not query_concepts or not sample_concepts:
        return 0.0
    overlap = query_concepts & sample_concepts
    if len(overlap) < 2:
        return 0.0
    return min(100.0, (2.0 * len(overlap) / max(len(query_concepts) + len(sample_concepts), 1)) * 100.0)


def _semantic_vector(text: str, tokens: dict[str, float] | None = None, *, dimensions: int = SEMANTIC_VECTOR_DIMS) -> dict[str, float]:
    features = _semantic_feature_tokens(text, tokens)
    if not features:
        return {}
    dims = max(16, int(dimensions or SEMANTIC_VECTOR_DIMS))
    slots = [0.0] * dims
    for token, weight in features.items():
        digest = hashlib.blake2b(token.encode("utf-8", errors="ignore"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "big") % dims
        sign = 1.0 if digest[4] & 1 else -1.0
        slots[index] += sign * math.log1p(max(float(weight), 0.0))
    norm = math.sqrt(sum(value * value for value in slots))
    if norm <= 0:
        return {}
    return {str(index): round(value / norm, 6) for index, value in enumerate(slots) if abs(value) > 0.000001}


def _vector_value(value: Any) -> dict[str, float]:
    raw = _json_value(value, {}) if isinstance(value, str) else value
    if isinstance(raw, dict):
        result: dict[str, float] = {}
        for key, item in raw.items():
            try:
                number = float(item)
            except (TypeError, ValueError):
                continue
            if number:
                result[str(key)] = number
        return result
    if isinstance(raw, list):
        result = {}
        for index, item in enumerate(raw):
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                key = str(item[0])
                value_item = item[1]
            else:
                key = str(index)
                value_item = item
            try:
                number = float(value_item)
            except (TypeError, ValueError):
                continue
            if number:
                result[key] = number
        return result
    return {}


def _cosine_similarity(left: Any, right: Any) -> float:
    left_vector = _vector_value(left)
    right_vector = _vector_value(right)
    if not left_vector or not right_vector:
        return 0.0
    if len(left_vector) > len(right_vector):
        left_vector, right_vector = right_vector, left_vector
    dot = sum(value * right_vector.get(key, 0.0) for key, value in left_vector.items())
    return max(0.0, min(1.0, dot))


def _sample_tier_label(tier: Any) -> str:
    return SAMPLE_TIER_LABELS.get(str(tier or SAMPLE_TIER_ACTIVE), SAMPLE_TIER_LABELS[SAMPLE_TIER_ACTIVE])


def _sample_tier(sample: dict[str, Any]) -> str:
    source_kind = str(sample.get("sourceKind") or sample.get("source_kind") or SOURCE_UNKNOWN)
    score = _float_value(sample.get("score"))
    views = _float_value(sample.get("views"))
    completion = _float_value(sample.get("completionRate") or sample.get("completion_rate"))
    weight = _float_value(sample.get("positiveWeight") or sample.get("positive_weight"))
    trusted = source_kind in {SOURCE_DATA_FEEDBACK, SOURCE_USER_EDITED, SOURCE_USER_UPLOAD}
    if source_kind == SOURCE_DATA_FEEDBACK and (score >= 55 or views >= 1000 or completion >= 35):
        return SAMPLE_TIER_CORE
    if trusted and (score >= 70 or views >= 50000 or completion >= 60 or weight >= 3.1):
        return SAMPLE_TIER_CORE
    if source_kind in {SOURCE_AI_GENERATED, SOURCE_BUILTIN} and score <= 0 and views <= 0 and completion <= 0:
        return SAMPLE_TIER_ARCHIVE
    if not trusted and weight < 0.75 and score <= 0 and views <= 0 and completion <= 0:
        return SAMPLE_TIER_ARCHIVE
    return SAMPLE_TIER_ACTIVE


def _rrf(rank: int, *, weight: float = 1.0) -> float:
    if rank <= 0:
        return 0.0
    return weight / (RRF_K + float(rank))


def _fts_query(text: str, limit: int = 14) -> str:
    token_counts = _tokenize(text)
    terms: list[str] = []
    for term in token_counts.keys():
        term = term.strip()
        if len(term) < 2 or term in _STOPWORDS or term in terms:
            continue
        terms.append(term.replace('"', '""'))
        if len(terms) >= limit:
            break
    return " OR ".join(f'"{term}"' for term in terms)


def _limit_text(text: str, limit: int) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)].rstrip() + "…"


def _sample_semantic_text(sample: dict[str, Any]) -> str:
    line_samples = sample.get("lineSamples") if isinstance(sample.get("lineSamples"), dict) else {}
    lines: list[str] = [
        str(sample.get("title") or ""),
        str(sample.get("source") or ""),
        _content_domain_label(sample.get("contentDomain") or sample.get("content_domain")),
        str(sample.get("contentType") or sample.get("content_type") or ""),
        str(sample.get("writingGoal") or sample.get("writing_goal") or ""),
        str(sample.get("performanceLevel") or sample.get("performance_level") or ""),
        str(sample.get("textPreview") or sample.get("text_preview") or ""),
    ]
    tags = sample.get("tags")
    if isinstance(tags, list):
        lines.extend(str(item) for item in tags[:16])
    for key in ("opening", "middle", "ending"):
        lines.extend(str(item) for item in (line_samples.get(key) or []) if str(item).strip())
    lines.extend(str(item) for item in sample.get("examples") or [] if str(item).strip())
    tokens = sample.get("tokens")
    if isinstance(tokens, dict):
        lines.append(" ".join(str(item) for item in list(tokens.keys())[:80]))
    return "\n".join(line for line in lines if line.strip())


def _sample_semantic_vector(sample: dict[str, Any]) -> dict[str, float]:
    existing = _vector_value(sample.get("semanticVector") or sample.get("semantic_vector"))
    if existing:
        return existing
    tokens = sample.get("tokens") if isinstance(sample.get("tokens"), dict) else None
    return _semantic_vector(_sample_semantic_text(sample), tokens)


class PersonalViralMemoryEngine:
    """Local per-account memory that converts learning-library data into AI guidance."""

    def __init__(self, base_dir: str | Path):
        self.base_dir = Path(base_dir)
        result_filesystem_path(self.base_dir).mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def account_slug(self, account_name: str | None = None) -> str:
        return _safe_name(str(account_name or "default").strip() or "default", fallback="account")

    def account_dir(self, account_name: str | None = None) -> Path:
        path = self.base_dir / "accounts" / self.account_slug(account_name)
        result_filesystem_path(path).mkdir(parents=True, exist_ok=True)
        return path

    def index_path(self, account_name: str | None = None) -> Path:
        return self.account_dir(account_name) / "index.json"

    def profile_path(self, account_name: str | None = None) -> Path:
        return self.account_dir(account_name) / "profile.json"

    def db_path(self, account_name: str | None = None) -> Path:
        return self.account_dir(account_name) / DB_FILENAME

    def _connect(self, account_name: str | None = None) -> sqlite3.Connection:
        path = self.db_path(account_name)
        conn = sqlite3.connect(result_filesystem_path(path))
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA wal_autocheckpoint=500")
            conn.execute(f"PRAGMA journal_size_limit={WAL_CHECKPOINT_BYTES}")
            conn.execute("PRAGMA temp_store=MEMORY")
            self._ensure_schema(conn, account_name)
        except BaseException:
            conn.close()
            raise
        return conn

    def _optimize_and_close(self, conn: sqlite3.Connection, *, optimize: bool = False) -> None:
        try:
            if optimize:
                conn.execute("PRAGMA optimize")
        except sqlite3.DatabaseError:
            pass
        finally:
            conn.close()

    def _checkpoint_wal_if_needed(self, account_name: str | None = None) -> None:
        db_path = self.db_path(account_name)
        wal_path = result_filesystem_path(db_path.with_name(f"{db_path.name}-wal"))
        try:
            if not wal_path.exists() or wal_path.stat().st_size < WAL_CHECKPOINT_BYTES:
                return
            conn = sqlite3.connect(result_filesystem_path(db_path))
            try:
                conn.execute("PRAGMA busy_timeout=5000")
                conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            finally:
                conn.close()
        except (OSError, sqlite3.DatabaseError):
            return

    def _set_meta(self, conn: sqlite3.Connection, key: str, value: Any) -> None:
        conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def _get_meta(self, conn: sqlite3.Connection, key: str, default: str = "") -> str:
        row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row and row["value"] is not None else default

    def _ensure_schema(self, conn: sqlite3.Connection, account_name: str | None = None) -> None:
        conn.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS samples(
                id TEXT PRIMARY KEY,
                source_id TEXT UNIQUE,
                account_name TEXT NOT NULL,
                title TEXT NOT NULL,
                source TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                trust_level TEXT NOT NULL,
                text_digest TEXT NOT NULL,
                text_path TEXT,
                text_preview TEXT NOT NULL,
                char_count INTEGER NOT NULL,
                line_count INTEGER NOT NULL,
                dialogue_line_count INTEGER NOT NULL,
                increment_line_count INTEGER NOT NULL,
                dialogue_ratio REAL NOT NULL,
                increment_ratio REAL NOT NULL,
                content_domain TEXT NOT NULL DEFAULT 'general_copy',
                content_type TEXT,
                writing_goal TEXT,
                movie_name TEXT,
                presenter_name TEXT,
                tags_json TEXT NOT NULL,
                score REAL NOT NULL,
                views REAL,
                completion_rate REAL,
                performance_level TEXT,
                positive_weight REAL NOT NULL,
                sample_tier TEXT NOT NULL DEFAULT 'active',
                semantic_vector_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                line_samples_json TEXT NOT NULL,
                examples_json TEXT NOT NULL,
                tokens_json TEXT NOT NULL,
                merged_source_ids_json TEXT NOT NULL
            )
            """
        )
        sample_columns = {str(row["name"]) for row in conn.execute("PRAGMA table_info(samples)").fetchall()}
        for column_name, column_sql in {
            "content_domain": "TEXT NOT NULL DEFAULT 'general_copy'",
            "content_type": "TEXT",
            "writing_goal": "TEXT",
            "sample_tier": "TEXT NOT NULL DEFAULT 'active'",
            "semantic_vector_json": "TEXT NOT NULL DEFAULT '{}'",
        }.items():
            if column_name not in sample_columns:
                conn.execute(f"ALTER TABLE samples ADD COLUMN {column_name} {column_sql}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_personal_samples_source ON samples(source_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_personal_samples_digest ON samples(text_digest)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_personal_samples_domain ON samples(content_domain, positive_weight DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_personal_samples_tier ON samples(sample_tier, positive_weight DESC)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_personal_samples_rank ON samples(positive_weight DESC, updated_at DESC)")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS profiles(
                name TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS training_events(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_at TEXT NOT NULL,
                kind TEXT NOT NULL,
                source_id TEXT,
                sample_id TEXT,
                status TEXT NOT NULL,
                detail TEXT
            )
            """
        )
        if self._get_meta(conn, "fts5_checked") != "1":
            try:
                conn.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS sample_fts "
                    "USING fts5(sample_id UNINDEXED, title, source, body)"
                )
                self._set_meta(conn, "fts5_enabled", "1")
            except sqlite3.DatabaseError:
                self._set_meta(conn, "fts5_enabled", "0")
            self._set_meta(conn, "fts5_checked", "1")
        self._backfill_sample_metadata(conn)
        self._set_meta(conn, "db_version", DB_VERSION)
        self._set_meta(conn, "account_name", account_name or "default")
        conn.commit()

    def _backfill_sample_metadata(self, conn: sqlite3.Connection) -> int:
        rows = conn.execute(
            "SELECT * FROM samples WHERE "
            "semantic_vector_json IS NULL OR semantic_vector_json='' OR semantic_vector_json='{}' "
            "OR sample_tier IS NULL OR sample_tier=''"
        ).fetchall()
        updated = 0
        for row in rows:
            sample = self._sample_from_sqlite_row(row)
            vector = _sample_semantic_vector(sample)
            tier = _sample_tier(sample)
            conn.execute(
                "UPDATE samples SET semantic_vector_json=?, sample_tier=? WHERE id=?",
                (_json_compact(vector), tier, str(sample.get("id") or "")),
            )
            updated += 1
        if updated:
            self._set_meta(conn, "semantic_backfilled_at", _now_iso())
        return updated

    def _fts_enabled(self, conn: sqlite3.Connection) -> bool:
        return self._get_meta(conn, "fts5_enabled") == "1"

    def storage_backend(self, account_name: str | None = None) -> str:
        conn = self._connect(account_name)
        try:
            return "sqlite_fts5" if self._fts_enabled(conn) else "sqlite_token"
        finally:
            conn.close()

    def database_health(self, account_name: str | None = None) -> dict[str, Any]:
        db_path = self.db_path(account_name)
        wal_path = result_filesystem_path(db_path.with_name(f"{db_path.name}-wal"))
        conn = self._connect(account_name)
        try:
            quick_row = conn.execute("PRAGMA quick_check").fetchone()
            quick_check = str(quick_row[0] if quick_row else "")
            sample_count = int(conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0] or 0)
            semantic_count = int(
                conn.execute(
                    "SELECT COUNT(*) FROM samples WHERE semantic_vector_json IS NOT NULL "
                    "AND semantic_vector_json!='' AND semantic_vector_json!='{}'"
                ).fetchone()[0]
                or 0
            )
            tier_rows = conn.execute(
                "SELECT sample_tier, COUNT(*) AS count FROM samples GROUP BY sample_tier"
            ).fetchall()
            page_size = int(conn.execute("PRAGMA page_size").fetchone()[0] or 0)
            page_count = int(conn.execute("PRAGMA page_count").fetchone()[0] or 0)
            freelist_count = int(conn.execute("PRAGMA freelist_count").fetchone()[0] or 0)
            wal_size = wal_path.stat().st_size if wal_path.exists() else 0
            issues: list[str] = []
            if quick_check.lower() != "ok":
                issues.append("quick_check_failed")
            if wal_size >= WAL_CHECKPOINT_BYTES:
                issues.append("wal_checkpoint_recommended")
            if sample_count and semantic_count < sample_count:
                issues.append("semantic_backfill_recommended")
            return {
                "ok": not issues,
                "quickCheck": quick_check or "unknown",
                "sampleCount": sample_count,
                "semanticVectorCount": semantic_count,
                "sampleTierCounts": {str(row["sample_tier"] or SAMPLE_TIER_ACTIVE): int(row["count"] or 0) for row in tier_rows},
                "ftsEnabled": self._fts_enabled(conn),
                "pageSize": page_size,
                "pageCount": page_count,
                "freelistCount": freelist_count,
                "dbBytesApprox": page_size * page_count,
                "walBytes": wal_size,
                "issues": issues,
            }
        except sqlite3.DatabaseError as error:
            return {
                "ok": False,
                "quickCheck": "error",
                "sampleCount": 0,
                "semanticVectorCount": 0,
                "sampleTierCounts": {},
                "ftsEnabled": False,
                "pageSize": 0,
                "pageCount": 0,
                "freelistCount": 0,
                "dbBytesApprox": 0,
                "walBytes": 0,
                "issues": ["database_error"],
                "error": str(error)[:200],
            }
        finally:
            conn.close()

    def known_account_names(self) -> list[str]:
        accounts_dir = result_filesystem_path(self.base_dir / "accounts")
        names: list[str] = []
        if accounts_dir.exists():
            for item in accounts_dir.iterdir():
                db_path = item / DB_FILENAME
                if not item.is_dir() or not db_path.exists():
                    continue
                conn: sqlite3.Connection | None = None
                try:
                    conn = sqlite3.connect(result_filesystem_path(db_path))
                    row = conn.execute("SELECT value FROM meta WHERE key='account_name'").fetchone()
                    if row and str(row[0] or "").strip():
                        names.append(str(row[0]).strip())
                except sqlite3.DatabaseError:
                    pass
                finally:
                    try:
                        if conn is not None:
                            conn.close()
                    except Exception:
                        pass
        if "default" not in names:
            names.append("default")
        deduped: list[str] = []
        for name in names:
            if name not in deduped:
                deduped.append(name)
        return deduped

    def _sample_fts_body(self, sample: dict[str, Any]) -> str:
        line_samples = sample.get("lineSamples") if isinstance(sample.get("lineSamples"), dict) else {}
        lines: list[str] = []
        for key in ("opening", "middle", "ending"):
            lines.extend(str(item) for item in (line_samples.get(key) or []) if str(item).strip())
        lines.append(_content_domain_label(sample.get("contentDomain")))
        lines.append(str(sample.get("contentType") or ""))
        lines.append(str(sample.get("writingGoal") or ""))
        lines.extend(str(item) for item in sample.get("examples") or [] if str(item).strip())
        lines.append(str(sample.get("textPreview") or ""))
        lines.append(" ".join(str(item) for item in (sample.get("tokens") or {}).keys()))
        return "\n".join(lines)

    def _upsert_sample_sqlite(self, conn: sqlite3.Connection, sample: dict[str, Any]) -> None:
        semantic_vector = _sample_semantic_vector(sample)
        sample_tier = _sample_tier(sample)
        sample["semanticVector"] = semantic_vector
        sample["sampleTier"] = sample_tier
        payload = {
            "id": str(sample.get("id") or ""),
            "source_id": str(sample.get("sourceId") or ""),
            "account_name": str(sample.get("accountName") or "default"),
            "title": str(sample.get("title") or "学习样本"),
            "source": str(sample.get("source") or ""),
            "source_kind": str(sample.get("sourceKind") or SOURCE_UNKNOWN),
            "trust_level": str(sample.get("trustLevel") or "weak"),
            "text_digest": str(sample.get("textDigest") or ""),
            "text_path": str(sample.get("textPath") or ""),
            "text_preview": str(sample.get("textPreview") or ""),
            "char_count": int(_float_value(sample.get("charCount"))),
            "line_count": int(_float_value(sample.get("lineCount"))),
            "dialogue_line_count": int(_float_value(sample.get("dialogueLineCount"))),
            "increment_line_count": int(_float_value(sample.get("incrementLineCount"))),
            "dialogue_ratio": _float_value(sample.get("dialogueRatio")),
            "increment_ratio": _float_value(sample.get("incrementRatio")),
            "content_domain": str(sample.get("contentDomain") or CONTENT_DOMAIN_GENERAL),
            "content_type": str(sample.get("contentType") or ""),
            "writing_goal": str(sample.get("writingGoal") or ""),
            "movie_name": str(sample.get("movieName") or ""),
            "presenter_name": str(sample.get("presenterName") or ""),
            "tags_json": _json_compact(sample.get("tags") or []),
            "score": _float_value(sample.get("score")),
            "views": sample.get("views"),
            "completion_rate": sample.get("completionRate"),
            "performance_level": str(sample.get("performanceLevel") or ""),
            "positive_weight": _float_value(sample.get("positiveWeight")),
            "sample_tier": sample_tier,
            "semantic_vector_json": _json_compact(semantic_vector),
            "created_at": str(sample.get("createdAt") or _now_iso()),
            "updated_at": str(sample.get("updatedAt") or _now_iso()),
            "line_samples_json": _json_compact(sample.get("lineSamples") or {}),
            "examples_json": _json_compact(sample.get("examples") or []),
            "tokens_json": _json_compact(sample.get("tokens") or {}),
            "merged_source_ids_json": _json_compact(sample.get("mergedSourceIds") or []),
        }
        columns = list(payload.keys())
        placeholders = ", ".join("?" for _ in columns)
        updates = ", ".join(f"{column}=excluded.{column}" for column in columns if column != "id")
        conn.execute(
            f"INSERT INTO samples({', '.join(columns)}) VALUES({placeholders}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}",
            [payload[column] for column in columns],
        )
        if self._fts_enabled(conn):
            try:
                conn.execute("DELETE FROM sample_fts WHERE sample_id=?", (payload["id"],))
                conn.execute(
                    "INSERT INTO sample_fts(sample_id, title, source, body) VALUES(?, ?, ?, ?)",
                    (
                        payload["id"],
                        payload["title"],
                        payload["source"],
                        self._sample_fts_body(sample),
                    ),
                )
            except sqlite3.DatabaseError:
                self._set_meta(conn, "fts5_enabled", "0")

    def _sample_from_sqlite_row(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "sourceId": row["source_id"],
            "accountName": row["account_name"],
            "title": row["title"],
            "source": row["source"],
            "sourceKind": row["source_kind"],
            "trustLevel": row["trust_level"],
            "textDigest": row["text_digest"],
            "textPath": row["text_path"] or "",
            "textPreview": row["text_preview"] or "",
            "charCount": int(row["char_count"] or 0),
            "lineCount": int(row["line_count"] or 0),
            "dialogueLineCount": int(row["dialogue_line_count"] or 0),
            "incrementLineCount": int(row["increment_line_count"] or 0),
            "dialogueRatio": float(row["dialogue_ratio"] or 0.0),
            "incrementRatio": float(row["increment_ratio"] or 0.0),
            "contentDomain": row["content_domain"] or CONTENT_DOMAIN_GENERAL,
            "contentType": row["content_type"] or "",
            "writingGoal": row["writing_goal"] or "",
            "movieName": row["movie_name"] or "",
            "presenterName": row["presenter_name"] or "",
            "tags": _json_value(row["tags_json"], []),
            "score": float(row["score"] or 0.0),
            "views": float(row["views"]) if row["views"] is not None else None,
            "completionRate": float(row["completion_rate"]) if row["completion_rate"] is not None else None,
            "performanceLevel": row["performance_level"] or "",
            "positiveWeight": float(row["positive_weight"] or 0.0),
            "sampleTier": row["sample_tier"] or SAMPLE_TIER_ACTIVE,
            "sampleTierLabel": _sample_tier_label(row["sample_tier"] or SAMPLE_TIER_ACTIVE),
            "semanticVector": _vector_value(row["semantic_vector_json"] or {}),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
            "lineSamples": _json_value(row["line_samples_json"], {}),
            "examples": _json_value(row["examples_json"], []),
            "tokens": _json_value(row["tokens_json"], {}),
            "mergedSourceIds": _json_value(row["merged_source_ids_json"], []),
        }

    def _sample_authority(self, sample: dict[str, Any]) -> float:
        return (
            _source_authority(str(sample.get("sourceKind") or SOURCE_UNKNOWN)) * 12.0
            + min(_float_value(sample.get("positiveWeight")), 8.0) * 4.0
            + min(_float_value(sample.get("score")), 100.0) / 10.0
            + min(math.log10(max(_float_value(sample.get("views")), 0.0) + 1.0), 6.0)
            + min(_float_value(sample.get("completionRate")), 100.0) / 20.0
        )

    def _preferred_source_id(self, source_ids: list[str]) -> str:
        def rank(value: str) -> tuple[int, str]:
            text = str(value or "")
            if text.startswith("data_feedback:"):
                return (5, text)
            if text.startswith("library:"):
                return (4, text)
            if text.startswith("user:"):
                return (3, text)
            if text.startswith("video:"):
                return (2, text)
            return (1, text)

        candidates = [str(item).strip() for item in source_ids if str(item).strip()]
        if not candidates:
            return ""
        return sorted(candidates, key=rank, reverse=True)[0]

    def _merge_duplicate_sample(self, existing: dict[str, Any], sample: dict[str, Any]) -> dict[str, Any]:
        same_source = str(existing.get("sourceId") or "") == str(sample.get("sourceId") or "")
        primary = sample if same_source or self._sample_authority(sample) > self._sample_authority(existing) else existing
        secondary = existing if primary is sample else sample
        merged = dict(primary)
        merged["id"] = str(existing.get("id") or sample.get("id") or "")
        merged["createdAt"] = str(existing.get("createdAt") or sample.get("createdAt") or _now_iso())
        merged["updatedAt"] = str(sample.get("updatedAt") or _now_iso())
        merged["positiveWeight"] = max(_float_value(existing.get("positiveWeight")), _float_value(sample.get("positiveWeight")))
        merged["score"] = max(_float_value(existing.get("score")), _float_value(sample.get("score")))
        existing_views = _float_value(existing.get("views"))
        sample_views = _float_value(sample.get("views"))
        merged["views"] = max(existing_views, sample_views) if existing_views or sample_views else None
        existing_completion = _float_value(existing.get("completionRate"))
        sample_completion = _float_value(sample.get("completionRate"))
        merged["completionRate"] = max(existing_completion, sample_completion) if existing_completion or sample_completion else None
        if not str(merged.get("performanceLevel") or "").strip():
            merged["performanceLevel"] = str(secondary.get("performanceLevel") or "")
        primary_domain = _normalize_content_domain(merged.get("contentDomain"))
        secondary_domain = _normalize_content_domain(secondary.get("contentDomain"))
        if (not primary_domain or primary_domain in GENERIC_CONTENT_DOMAINS) and secondary_domain and secondary_domain not in GENERIC_CONTENT_DOMAINS:
            merged["contentDomain"] = secondary_domain
        for key in ("contentType", "writingGoal"):
            if not str(merged.get(key) or "").strip() and str(secondary.get(key) or "").strip():
                merged[key] = secondary.get(key)
        if same_source or _count_chars(str(sample.get("textPreview") or "")) >= _count_chars(str(existing.get("textPreview") or "")):
            for key in ("textPreview", "charCount", "lineCount", "dialogueLineCount", "incrementLineCount", "dialogueRatio", "incrementRatio", "lineSamples", "examples", "tokens", "semanticVector", "textDigest", "textPath"):
                merged[key] = sample.get(key)
        source_ids: list[str] = []
        for candidate in (
            existing.get("sourceId"),
            sample.get("sourceId"),
            *(existing.get("mergedSourceIds") or []),
            *(sample.get("mergedSourceIds") or []),
        ):
            value = str(candidate or "").strip()
            if value and value not in source_ids:
                source_ids.append(value)
        primary_source = str(merged.get("sourceId") or "").strip()
        merged["mergedSourceIds"] = [item for item in source_ids if item != primary_source][-32:]
        merged["sampleTier"] = _sample_tier(merged)
        merged["semanticVector"] = _sample_semantic_vector(merged)
        return merged

    def _find_existing_sample(self, account_name: str | None, sample: dict[str, Any]) -> dict[str, Any] | None:
        self._migrate_legacy_json_if_needed(account_name)
        source_id = str(sample.get("sourceId") or "").strip()
        text_digest = str(sample.get("textDigest") or "").strip()
        conn = self._connect(account_name)
        try:
            row = conn.execute(
                "SELECT * FROM samples WHERE source_id=? OR text_digest=? ORDER BY positive_weight DESC, updated_at DESC LIMIT 1",
                (source_id, text_digest),
            ).fetchone()
            return self._sample_from_sqlite_row(row) if row else None
        finally:
            conn.close()

    def _prune_sqlite_samples(self, conn: sqlite3.Connection, *, limit: int = MAX_SAMPLES) -> int:
        rows = conn.execute(
            """
            SELECT id FROM samples
            ORDER BY
                CASE sample_tier
                    WHEN 'core' THEN 3
                    WHEN 'active' THEN 2
                    WHEN 'archive' THEN 1
                    ELSE 2
                END DESC,
                positive_weight DESC,
                updated_at DESC
            LIMIT -1 OFFSET ?
            """,
            (max(1, int(limit or MAX_SAMPLES)),),
        ).fetchall()
        ids = [str(row["id"]) for row in rows]
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        conn.execute(f"DELETE FROM samples WHERE id IN ({placeholders})", ids)
        if self._fts_enabled(conn):
            try:
                conn.execute(f"DELETE FROM sample_fts WHERE sample_id IN ({placeholders})", ids)
            except sqlite3.DatabaseError:
                self._set_meta(conn, "fts5_enabled", "0")
        return len(ids)

    def _record_event(
        self,
        conn: sqlite3.Connection,
        *,
        kind: str,
        status: str,
        source_id: str = "",
        sample_id: str = "",
        detail: str = "",
    ) -> None:
        conn.execute(
            "INSERT INTO training_events(event_at, kind, source_id, sample_id, status, detail) VALUES(?, ?, ?, ?, ?, ?)",
            (_now_iso(), kind, source_id, sample_id, status, detail[:800]),
        )

    def last_training_event(self, account_name: str | None = None) -> dict[str, Any]:
        conn = self._connect(account_name)
        try:
            row = conn.execute(
                "SELECT id, event_at, kind, source_id, sample_id, status, detail "
                "FROM training_events ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                return {}
            return {
                "id": row["id"],
                "eventAt": row["event_at"],
                "kind": row["kind"],
                "sourceId": row["source_id"] or "",
                "sampleId": row["sample_id"] or "",
                "status": row["status"],
                "detail": row["detail"] or "",
            }
        finally:
            conn.close()

    def _save_index_snapshot(self, account_name: str | None, samples: list[dict[str, Any]]) -> None:
        _safe_save_json(
            self.index_path(account_name),
            {
                "version": INDEX_VERSION,
                "storage": "sqlite",
                "database": str(self.db_path(account_name)),
                "updatedAt": _now_iso(),
                "samples": [self.public_sample(item) | {
                    "textDigest": item.get("textDigest"),
                    "sourceId": item.get("sourceId"),
                } for item in samples[:MAX_SAMPLES]],
            },
        )

    def _legacy_json_samples(self, account_name: str | None = None) -> list[dict[str, Any]]:
        data = _safe_load_json(self.index_path(account_name), {})
        if not isinstance(data, dict):
            return []
        return [item for item in data.get("samples", []) if isinstance(item, dict) and item.get("id")]

    def _migrate_legacy_json_if_needed(self, account_name: str | None = None) -> None:
        conn = self._connect(account_name)
        try:
            if self._get_meta(conn, "legacy_json_migrated") == "1":
                return
            count = int(conn.execute("SELECT COUNT(*) AS count FROM samples").fetchone()["count"] or 0)
            legacy_samples = self._legacy_json_samples(account_name)
            if count <= 0 and legacy_samples:
                for sample in legacy_samples:
                    self._upsert_sample_sqlite(conn, sample)
                self._record_event(
                    conn,
                    kind="legacy_json_migration",
                    status="ok",
                    detail=f"migrated {len(legacy_samples)} samples",
                )
            self._set_meta(conn, "legacy_json_migrated", "1")
            self._set_meta(conn, "updated_at", _now_iso())
            conn.commit()
        finally:
            conn.close()

    def _load_samples_sqlite(self, account_name: str | None = None, *, limit: int = MAX_SAMPLES) -> list[dict[str, Any]]:
        self._migrate_legacy_json_if_needed(account_name)
        conn = self._connect(account_name)
        try:
            rows = conn.execute(
                """
                SELECT * FROM samples
                ORDER BY
                    CASE sample_tier
                        WHEN 'core' THEN 3
                        WHEN 'active' THEN 2
                        WHEN 'archive' THEN 1
                        ELSE 2
                    END DESC,
                    positive_weight DESC,
                    updated_at DESC
                LIMIT ?
                """,
                (max(1, int(limit or MAX_SAMPLES)),),
            ).fetchall()
            return [self._sample_from_sqlite_row(row) for row in rows]
        finally:
            conn.close()

    def _replace_samples_sqlite(self, account_name: str | None, samples: list[dict[str, Any]], *, event_kind: str = "replace_index") -> None:
        conn = self._connect(account_name)
        try:
            conn.execute("DELETE FROM samples")
            if self._fts_enabled(conn):
                try:
                    conn.execute("DELETE FROM sample_fts")
                except sqlite3.DatabaseError:
                    self._set_meta(conn, "fts5_enabled", "0")
            for sample in samples:
                self._upsert_sample_sqlite(conn, sample)
            self._record_event(conn, kind=event_kind, status="ok", detail=f"{len(samples)} samples")
            self._set_meta(conn, "updated_at", _now_iso())
            conn.commit()
        finally:
            self._optimize_and_close(conn, optimize=True)
        self._checkpoint_wal_if_needed(account_name)
        self._save_index_snapshot(account_name, samples)

    def clear_account(self, account_name: str | None = None) -> dict[str, Any]:
        with self._lock:
            conn = self._connect(account_name)
            try:
                conn.execute("DELETE FROM samples")
                conn.execute("DELETE FROM profiles")
                if self._fts_enabled(conn):
                    try:
                        conn.execute("DELETE FROM sample_fts")
                    except sqlite3.DatabaseError:
                        self._set_meta(conn, "fts5_enabled", "0")
                self._record_event(conn, kind="clear_account", status="ok")
                self._set_meta(conn, "updated_at", _now_iso())
                conn.commit()
            finally:
                self._optimize_and_close(conn, optimize=True)
            self._checkpoint_wal_if_needed(account_name)
            _safe_save_json(
                self.index_path(account_name),
                {"version": INDEX_VERSION, "storage": "sqlite", "updatedAt": _now_iso(), "samples": []},
            )
            _safe_save_json(
                self.profile_path(account_name),
                {
                    "version": INDEX_VERSION,
                    "marker": PERSONAL_MEMORY_MARKER,
                    "updatedAt": _now_iso(),
                    "sampleCount": 0,
                    "teachingSampleCount": 0,
                    "trainingStrength": "empty",
                    "contentDomainCounts": {},
                    "sampleTierCounts": {},
                    "coreSampleCount": 0,
                    "activeSampleCount": 0,
                    "archivedSampleCount": 0,
                    "primaryContentDomain": CONTENT_DOMAIN_GENERAL,
                    "primaryContentDomainLabel": _content_domain_label(CONTENT_DOMAIN_GENERAL),
                    "rules": [],
                    "topTerms": [],
                    "topExamples": [],
                },
            )
            return {"ok": True, "accountName": account_name or "default", "cleared": True}

    def delete_account(self, account_name: str | None = None) -> dict[str, Any]:
        with self._lock:
            directory = self.account_dir(account_name)
            self.clear_account(account_name)
            removed = 0
            db_path = self.db_path(account_name)
            for path in (
                db_path,
                db_path.with_name(f"{db_path.name}-wal"),
                db_path.with_name(f"{db_path.name}-shm"),
                self.index_path(account_name),
                self.profile_path(account_name),
            ):
                try:
                    path = result_filesystem_path(path)
                    if path.exists():
                        path.unlink()
                        removed += 1
                except OSError:
                    pass
            try:
                result_filesystem_path(directory).rmdir()
            except OSError:
                pass
            return {"ok": True, "accountName": account_name or "default", "removedFiles": removed, "memoryDir": str(directory)}

    def create_account_backup(self, account_name: str | None = None, output_dir: str | Path | None = None) -> dict[str, Any]:
        with self._lock:
            account = str(account_name or "default")
            directory = Path(output_dir).expanduser() if output_dir else self.base_dir / "backups"
            result_filesystem_path(directory).mkdir(parents=True, exist_ok=True)
            self.rebuild_profile(account)
            db_path = self.db_path(account)
            health = self.database_health(account)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            slug = self.account_slug(account)
            zip_path = directory / f"personal_memory_{slug}_{stamp}_{hashlib.sha1(str(time.time_ns()).encode()).hexdigest()[:8]}.zip"
            temp_db_path: Path | None = None
            conn = self._connect(account)
            try:
                try:
                    conn.execute("PRAGMA wal_checkpoint(FULL)")
                except sqlite3.DatabaseError:
                    pass
                with tempfile.NamedTemporaryFile(prefix="shuying-memory-", suffix=".sqlite3", delete=False) as temp_file:
                    temp_db_path = Path(temp_file.name)
                backup_conn = sqlite3.connect(result_filesystem_path(temp_db_path))
                try:
                    conn.backup(backup_conn)
                finally:
                    backup_conn.close()
            finally:
                conn.close()
            try:
                manifest = {
                    "version": 1,
                    "marker": PERSONAL_MEMORY_MARKER,
                    "dbVersion": DB_VERSION,
                    "indexVersion": INDEX_VERSION,
                    "accountName": account,
                    "exportedAt": _now_iso(),
                    "database": DB_FILENAME,
                    "containsPlaintextSecrets": False,
                    "databaseHealth": health,
                }
                with zipfile.ZipFile(result_filesystem_path(zip_path), "w", compression=zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2, default=_json_default))
                    archive.write(temp_db_path, DB_FILENAME)
                    if result_filesystem_path(self.index_path(account)).exists():
                        archive.write(result_filesystem_path(self.index_path(account)), "index.json")
                    if result_filesystem_path(self.profile_path(account)).exists():
                        archive.write(result_filesystem_path(self.profile_path(account)), "profile.json")
                return {
                    "ok": True,
                    "accountName": account,
                    "path": str(zip_path),
                    "sampleCount": int(health.get("sampleCount") or 0),
                    "databaseHealth": health,
                    "exportedAt": manifest["exportedAt"],
                }
            finally:
                if temp_db_path is not None:
                    try:
                        temp_db_path.unlink(missing_ok=True)
                    except OSError:
                        pass

    def restore_account_backup(self, backup_path: str | Path, account_name: str | None = None) -> dict[str, Any]:
        path = result_filesystem_path(Path(backup_path).expanduser())
        if not path.exists() or not path.is_file():
            raise ValueError("个人学习库备份文件不存在。")
        with self._lock:
            with tempfile.TemporaryDirectory(prefix="shuying-memory-restore-") as temp_dir:
                temp_db_path = Path(temp_dir) / DB_FILENAME
                with zipfile.ZipFile(path) as archive:
                    names = set(archive.namelist())
                    if "manifest.json" not in names or DB_FILENAME not in names:
                        raise ValueError("不是有效的个人学习库备份。")
                    manifest = json.loads(archive.read("manifest.json").decode("utf-8-sig"))
                    if manifest.get("marker") != PERSONAL_MEMORY_MARKER:
                        raise ValueError("个人学习库备份标记不匹配。")
                    temp_db_path.write_bytes(archive.read(DB_FILENAME))
                check_conn = sqlite3.connect(result_filesystem_path(temp_db_path))
                try:
                    quick_row = check_conn.execute("PRAGMA quick_check").fetchone()
                    quick_check = str(quick_row[0] if quick_row else "")
                    if quick_check.lower() != "ok":
                        raise ValueError("个人学习库备份数据库校验失败。")
                finally:
                    check_conn.close()

                manifest_account = str(manifest.get("accountName") or "default").strip() or "default"
                target_account = str(account_name or manifest_account or "default")
                target_dir = self.account_dir(target_account)
                target_db = self.db_path(target_account)
                for suffix in ("-wal", "-shm"):
                    try:
                        result_filesystem_path(target_db.with_name(f"{target_db.name}{suffix}")).unlink(missing_ok=True)
                    except OSError:
                        pass
                os.replace(result_filesystem_path(temp_db_path), result_filesystem_path(target_db))

            conn = self._connect(target_account)
            try:
                conn.execute("UPDATE samples SET account_name=?", (target_account,))
                self._set_meta(conn, "account_name", target_account)
                self._record_event(conn, kind="restore_account_backup", status="ok", detail=str(path)[:800])
                self._set_meta(conn, "updated_at", _now_iso())
                conn.commit()
            finally:
                self._optimize_and_close(conn, optimize=True)
            self._checkpoint_wal_if_needed(target_account)
            samples = self._load_samples_sqlite(target_account, limit=MAX_SAMPLES)
            self._save_index_snapshot(target_account, samples)
            profile = self.rebuild_profile(target_account)
            health = self.database_health(target_account)
            return {
                "ok": True,
                "accountName": target_account,
                "memoryDir": str(target_dir),
                "dbPath": str(target_db),
                "sampleCount": len(samples),
                "profile": profile,
                "databaseHealth": health,
                "restoredAt": _now_iso(),
            }

    def load_index(self, account_name: str | None = None) -> dict[str, Any]:
        samples = self._load_samples_sqlite(account_name, limit=MAX_SAMPLES)
        conn = self._connect(account_name)
        try:
            updated_at = self._get_meta(conn, "updated_at")
        finally:
            conn.close()
        return {
            "version": INDEX_VERSION,
            "storage": self.storage_backend(account_name),
            "updatedAt": updated_at,
            "samples": samples,
        }

    def save_index(self, account_name: str | None, data: dict[str, Any]) -> None:
        samples = [item for item in data.get("samples", []) if isinstance(item, dict)]

        def rank(item: dict[str, Any]) -> tuple[float, float, str]:
            tier_rank = {
                SAMPLE_TIER_CORE: 3.0,
                SAMPLE_TIER_ACTIVE: 2.0,
                SAMPLE_TIER_ARCHIVE: 1.0,
            }.get(str(item.get("sampleTier") or SAMPLE_TIER_ACTIVE), 2.0)
            return (tier_rank, _float_value(item.get("positiveWeight")), str(item.get("updatedAt") or item.get("createdAt") or ""))

        samples = sorted(samples, key=rank, reverse=True)[:MAX_SAMPLES]
        self._replace_samples_sqlite(account_name, samples)

    def load_profile(self, account_name: str | None = None) -> dict[str, Any]:
        self._migrate_legacy_json_if_needed(account_name)
        conn = self._connect(account_name)
        try:
            row = conn.execute("SELECT payload_json FROM profiles WHERE name='active'").fetchone()
            if row:
                data = _json_value(row["payload_json"], {})
                return data if isinstance(data, dict) else {}
        finally:
            conn.close()
        data = _safe_load_json(self.profile_path(account_name), {})
        return data if isinstance(data, dict) else {}

    def save_profile(self, account_name: str | None, profile: dict[str, Any]) -> None:
        conn = self._connect(account_name)
        try:
            conn.execute(
                "INSERT INTO profiles(name, payload_json, updated_at) VALUES('active', ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET payload_json=excluded.payload_json, updated_at=excluded.updated_at",
                (_json_compact(profile), _now_iso()),
            )
            self._set_meta(conn, "updated_at", _now_iso())
            conn.commit()
        finally:
            self._optimize_and_close(conn, optimize=True)
        self._checkpoint_wal_if_needed(account_name)
        _safe_save_json(self.profile_path(account_name), profile)

    def read_text_from_record(self, record: dict[str, Any], fallback_text: str = "") -> str:
        text = str(fallback_text or record.get("text") or record.get("content") or record.get("script") or "").strip()
        if text:
            return text
        path_text = str(record.get("path") or record.get("textPath") or "").strip()
        if not path_text:
            return ""
        try:
            path = result_filesystem_path(Path(path_text).expanduser())
            if path.exists() and path.is_file():
                return path.read_text("utf-8", errors="replace")
        except OSError:
            return ""
        return ""

    def sample_from_record(
        self,
        record: dict[str, Any],
        *,
        account_name: str | None = None,
        source_id: str = "",
        text: str = "",
        source_kind: str = "",
    ) -> dict[str, Any] | None:
        clean = _clean_training_text(self.read_text_from_record(record, fallback_text=text))
        char_count = _count_chars(clean)
        if char_count < MIN_TRAINING_CHARS:
            return None
        title = str(record.get("title") or record.get("name") or record.get("projectName") or record.get("project_name") or record.get("movie_name") or "学习样本").strip()[:120]
        source = str(record.get("source") or record.get("sourceLabel") or source_kind or "").strip()
        resolved_kind = _classify_source_kind(source, source_kind or str(record.get("sourceKind") or record.get("source_kind") or ""))
        content_domain = _record_content_domain(record, clean)
        content_type = str(
            record.get("contentType")
            or record.get("content_type")
            or record.get("projectType")
            or record.get("project_type")
            or record.get("copyType")
            or record.get("copy_type")
            or _content_domain_label(content_domain)
        ).strip()[:80]
        writing_goal = str(
            record.get("writingGoal")
            or record.get("writing_goal")
            or record.get("goal")
            or record.get("purpose")
            or record.get("requirement")
            or record.get("prompt")
            or ""
        ).strip()[:160]
        metrics = record.get("metrics") if isinstance(record.get("metrics"), dict) else {}
        score = _float_value(record.get("score"), _float_value(metrics.get("score"), 0.0))
        views = _float_value(record.get("views"), _float_value(metrics.get("views"), 0.0))
        completion = _float_value(record.get("completion_rate"), _float_value(metrics.get("completion_rate"), 0.0))
        base_weight = _source_base_weight(resolved_kind)
        score_boost = min(max(score, 0.0) / 55.0, 1.75) if score else 0.0
        reach_boost = min(math.log10(max(views, 0.0) + 1.0) / 5.0, 1.1) if views else 0.0
        completion_boost = min(max(completion, 0.0) / 100.0, 1.0) if completion else 0.0
        if resolved_kind == SOURCE_AI_GENERATED and not score:
            score_boost = 0.0
            reach_boost = 0.0
            completion_boost = 0.0
        positive_weight = round(base_weight + score_boost + reach_boost + completion_boost, 4)
        text_digest = _digest_text(clean)
        line_count = len([line for line in clean.splitlines() if line.strip()])
        dialogue_count = _count_dialogue_lines(clean)
        increment_count = _count_increment_lines(clean)
        digest_seed = source_id or f"{account_name or ''}|{text_digest}|{title}"
        sample_id = hashlib.sha1(digest_seed.encode("utf-8", errors="ignore")).hexdigest()[:20]
        line_samples = _line_samples(clean)
        now = _now_iso()
        tokens = _tokenize(" ".join([title, source, content_type, writing_goal, _content_domain_label(content_domain), clean]))
        semantic_text = "\n".join(
            [
                title,
                source,
                _content_domain_label(content_domain),
                content_type,
                writing_goal,
                clean,
                " ".join(tokens.keys()),
            ]
        )
        semantic_vector = _semantic_vector(semantic_text, tokens)
        return {
            "id": sample_id,
            "sourceId": str(source_id or sample_id),
            "accountName": str(account_name or "default"),
            "title": title,
            "source": source or resolved_kind,
            "sourceKind": resolved_kind,
            "trustLevel": "strong" if resolved_kind in {SOURCE_DATA_FEEDBACK, SOURCE_USER_EDITED, SOURCE_USER_UPLOAD} else "weak",
            "textDigest": text_digest,
            "textPath": str(record.get("path") or record.get("textPath") or ""),
            "textPreview": clean[:2200],
            "charCount": char_count,
            "lineCount": line_count,
            "dialogueLineCount": dialogue_count,
            "incrementLineCount": increment_count,
            "dialogueRatio": round(dialogue_count / max(line_count, 1), 4),
            "incrementRatio": round(increment_count / max(line_count, 1), 4),
            "contentDomain": content_domain,
            "contentType": content_type,
            "writingGoal": writing_goal,
            "movieName": str(record.get("movie_name") or record.get("movieName") or "").strip()[:80],
            "presenterName": str(record.get("presenter_name") or record.get("presenterName") or "").strip()[:80],
            "tags": [str(item)[:40] for item in record.get("tags", [])[:12]] if isinstance(record.get("tags"), list) else [],
            "score": round(score, 4),
            "views": round(views, 4) if views else None,
            "completionRate": round(completion, 4) if completion else None,
            "performanceLevel": str(record.get("performance_level") or record.get("performanceLevel") or "").strip(),
            "positiveWeight": positive_weight,
            "sampleTier": _sample_tier(
                {
                    "sourceKind": resolved_kind,
                    "score": score,
                    "views": views,
                    "completionRate": completion,
                    "positiveWeight": positive_weight,
                }
            ),
            "semanticVector": semantic_vector,
            "createdAt": str(record.get("createdAt") or record.get("created_at") or now),
            "updatedAt": now,
            "lineSamples": line_samples,
            "examples": _sentence_examples(clean),
            "tokens": tokens,
        }

    def ingest_sample(
        self,
        record: dict[str, Any],
        *,
        account_name: str | None = None,
        source_id: str = "",
        text: str = "",
        source_kind: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            sample = self.sample_from_record(
                record,
                account_name=account_name,
                source_id=source_id,
                text=text,
                source_kind=source_kind,
            )
            if not sample:
                return {"ok": False, "reason": "too_short"}
            existing = self._find_existing_sample(account_name, sample)
            if existing:
                sample = self._merge_duplicate_sample(existing, sample)
            conn = self._connect(account_name)
            try:
                self._upsert_sample_sqlite(conn, sample)
                pruned = self._prune_sqlite_samples(conn)
                self._record_event(
                    conn,
                    kind="ingest_sample",
                    source_id=str(sample.get("sourceId") or ""),
                    sample_id=str(sample.get("id") or ""),
                    status="ok",
                    detail=f"{sample.get('sourceKind')} weight={sample.get('positiveWeight')} pruned={pruned}",
                )
                self._set_meta(conn, "updated_at", _now_iso())
                conn.commit()
            finally:
                self._optimize_and_close(conn, optimize=True)
            self._checkpoint_wal_if_needed(account_name)
            self._save_index_snapshot(account_name, self._load_samples_sqlite(account_name, limit=MAX_SAMPLES))
            profile = self.rebuild_profile(account_name)
            return {"ok": True, "sample": self.public_sample(sample), "profile": profile}

    def ingest_learning_item(self, item: dict[str, Any], *, account_name: str | None = None, text: str = "", source_kind: str = "") -> dict[str, Any]:
        item_id = str(item.get("id") or item.get("sourceId") or "").strip()
        return self.ingest_sample(
            item,
            account_name=account_name,
            source_id=f"library:{item_id}" if item_id else "",
            text=text,
            source_kind=source_kind,
        )

    def ingest_data_feedback_entry(self, entry: dict[str, Any], *, account_name: str | None = None) -> dict[str, Any]:
        entry_id = str(entry.get("id") or entry.get("script_digest") or "").strip()
        feedback_account = str(
            entry.get("account_name")
            or entry.get("accountName")
            or entry.get("account")
            or "default"
        ).strip() or "default"
        record = dict(entry or {})
        metrics = record.get("metrics") if isinstance(record.get("metrics"), dict) else {}
        for key in (
            "views",
            "completion_rate",
            "five_second_completion_rate",
            "two_second_completion_rate",
            "avg_watch_seconds",
            "likes",
            "comments",
            "shares",
            "favorites",
            "follows",
        ):
            if key not in metrics and key in record:
                metrics[key] = record.get(key)
        record["metrics"] = metrics
        record["sourceKind"] = SOURCE_DATA_FEEDBACK
        return self.ingest_sample(
            record,
            account_name=account_name,
            source_id=f"data_feedback:{feedback_account}:{entry_id}" if entry_id else "",
            text=str(record.get("script") or ""),
            source_kind=SOURCE_DATA_FEEDBACK,
        )

    def remove_source_ids(self, source_ids: list[str], *, account_name: str | None = None) -> dict[str, Any]:
        wanted = {str(item) for item in source_ids if str(item).strip()}
        if not wanted:
            return {"ok": True, "removed": 0}
        with self._lock:
            index = self.load_index(account_name)
            before = len(index.get("samples") or [])
            kept: list[dict[str, Any]] = []
            changed = False
            for item in index.get("samples", []):
                primary = str(item.get("sourceId") or "").strip()
                merged_sources = [str(value).strip() for value in (item.get("mergedSourceIds") or []) if str(value).strip()]
                all_sources = []
                for value in (primary, *merged_sources):
                    if value and value not in all_sources:
                        all_sources.append(value)
                remaining = [value for value in all_sources if value not in wanted]
                if not remaining:
                    changed = True
                    continue
                if primary in wanted:
                    changed = True
                    replacement = self._preferred_source_id(remaining)
                    item = dict(item)
                    item["sourceId"] = replacement
                    item["mergedSourceIds"] = [value for value in remaining if value != replacement][-32:]
                else:
                    filtered = [value for value in merged_sources if value not in wanted and value != primary]
                    if filtered != merged_sources:
                        changed = True
                        item = dict(item)
                        item["mergedSourceIds"] = filtered[-32:]
                kept.append(item)
            removed = before - len(kept)
            if changed:
                index["samples"] = kept
                self.save_index(account_name, index)
                self.rebuild_profile(account_name)
            return {"ok": True, "removed": removed}

    def remove_source_ids_from_all_accounts(self, source_ids: list[str]) -> dict[str, Any]:
        wanted = [str(item) for item in source_ids if str(item).strip()]
        if not wanted:
            return {"ok": True, "removed": 0, "accounts": []}
        accounts: list[str | None] = [*self.known_account_names(), None]
        seen: set[str] = set()
        total = 0
        touched: list[str] = []
        for account in accounts:
            account_key = str(account or "default")
            if account_key in seen:
                continue
            seen.add(account_key)
            result = self.remove_source_ids(wanted, account_name=account)
            removed = int(result.get("removed") or 0)
            if removed:
                total += removed
                touched.append(account_key)
        return {"ok": True, "removed": total, "accounts": touched}

    def rebuild_profile(self, account_name: str | None = None) -> dict[str, Any]:
        index = self.load_index(account_name)
        samples = [item for item in index.get("samples", []) if _float_value(item.get("positiveWeight")) > 0]
        samples.sort(key=lambda item: (_float_value(item.get("positiveWeight")), str(item.get("updatedAt") or "")), reverse=True)
        if not samples:
            profile = {
                "version": INDEX_VERSION,
                "marker": PERSONAL_MEMORY_MARKER,
                "updatedAt": _now_iso(),
                "sampleCount": 0,
                "teachingSampleCount": 0,
                "trainingStrength": "empty",
                "contentDomainCounts": {},
                "sampleTierCounts": {},
                "coreSampleCount": 0,
                "activeSampleCount": 0,
                "archivedSampleCount": 0,
                "primaryContentDomain": CONTENT_DOMAIN_GENERAL,
                "primaryContentDomainLabel": _content_domain_label(CONTENT_DOMAIN_GENERAL),
                "rules": [],
                "topTerms": [],
                "topExamples": [],
            }
            self.save_profile(account_name, profile)
            return profile

        term_counts: Counter[str] = Counter()
        examples: list[str] = []
        openings: list[str] = []
        source_counts: Counter[str] = Counter()
        domain_counts: Counter[str] = Counter()
        tier_counts: Counter[str] = Counter()
        total_chars = 0
        total_dialogue = 0.0
        total_increment = 0.0
        total_weight = 0.0
        trusted_count = 0
        high_score_count = 0
        teaching_count = 0
        for sample in samples[:120]:
            weight = max(_float_value(sample.get("positiveWeight")), 0.1)
            source_kind = str(sample.get("sourceKind") or SOURCE_UNKNOWN)
            content_domain = _normalize_content_domain(sample.get("contentDomain")) or CONTENT_DOMAIN_GENERAL
            sample_tier = str(sample.get("sampleTier") or _sample_tier(sample))
            source_counts[source_kind] += 1
            domain_counts[content_domain] += 1
            tier_counts[sample_tier] += 1
            if source_kind in {SOURCE_DATA_FEEDBACK, SOURCE_USER_EDITED, SOURCE_USER_UPLOAD}:
                trusted_count += 1
            if _float_value(sample.get("score")) >= 55 or source_kind == SOURCE_DATA_FEEDBACK:
                high_score_count += 1
            if sample_tier == SAMPLE_TIER_ARCHIVE:
                continue
            teaching_count += 1
            total_chars += int(_float_value(sample.get("charCount")))
            total_dialogue += _float_value(sample.get("dialogueRatio")) * weight
            total_increment += _float_value(sample.get("incrementRatio")) * weight
            total_weight += weight
            for token, token_weight in (sample.get("tokens") or {}).items():
                if len(str(token)) >= 2:
                    term_counts[str(token)] += float(token_weight) * weight
            for line in (sample.get("lineSamples") or {}).get("opening", []):
                line = str(line or "").strip()
                if line and line not in openings:
                    openings.append(line)
            for sentence in sample.get("examples") or []:
                sentence = str(sentence or "").strip()
                if sentence and sentence not in examples:
                    examples.append(sentence)

        avg_chars = int(total_chars / max(teaching_count, 1))
        avg_dialogue = round(total_dialogue / max(total_weight, 1.0), 4)
        avg_increment = round(total_increment / max(total_weight, 1.0), 4)
        rules = [
            "优先复用高表现样本的开头钩子、短句停顿、自然转场、冲突/卖点/情绪承接方式。",
            "只学习表达方法，不照抄样本文案原句、项目名、人设、品牌、剧情或事实细节。",
            "当前项目事实、素材边界、用户本次要求和任务硬指标优先；个人训练只改变讲法、节奏和选点。",
        ]
        if avg_dialogue >= 0.08:
            rules.append("该账号历史样本对白/口播承载占比偏高，适合用连续表达承载冲突、卖点或情绪，但不能新增无来源事实。")
        if avg_increment >= 0.03:
            rules.append("该账号历史样本会穿插动机、伏笔、心理、卖点解释或因果增量，增量必须贴着当前素材。")
        if high_score_count:
            rules.append("播放或完播反馈好的样本权重最高，生成时优先继承这些样本的节奏密度和收束方式。")

        profile = {
            "version": INDEX_VERSION,
            "marker": PERSONAL_MEMORY_MARKER,
            "updatedAt": _now_iso(),
            "sampleCount": len(samples),
            "teachingSampleCount": teaching_count,
            "trustedSampleCount": trusted_count,
            "highSignalSampleCount": high_score_count,
            "trainingStrength": (
                "strong"
                if tier_counts.get(SAMPLE_TIER_CORE, 0) >= 2 or trusted_count >= 3 or high_score_count >= 2
                else ("ready" if teaching_count else "weak")
            ),
            "sourceCounts": dict(source_counts),
            "contentDomainCounts": dict(domain_counts),
            "sampleTierCounts": dict(tier_counts),
            "coreSampleCount": tier_counts.get(SAMPLE_TIER_CORE, 0),
            "activeSampleCount": tier_counts.get(SAMPLE_TIER_ACTIVE, 0),
            "archivedSampleCount": tier_counts.get(SAMPLE_TIER_ARCHIVE, 0),
            "primaryContentDomain": domain_counts.most_common(1)[0][0] if domain_counts else CONTENT_DOMAIN_GENERAL,
            "primaryContentDomainLabel": _content_domain_label(domain_counts.most_common(1)[0][0]) if domain_counts else _content_domain_label(CONTENT_DOMAIN_GENERAL),
            "avgChars": avg_chars,
            "avgDialogueRatio": avg_dialogue,
            "avgIncrementRatio": avg_increment,
            "topTerms": [item for item, _count in term_counts.most_common(18)],
            "topOpenings": openings[:8],
            "topExamples": examples[:12],
            "rules": rules,
        }
        self.save_profile(account_name, profile)
        return profile

    def public_sample(self, sample: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": sample.get("id"),
            "sourceId": sample.get("sourceId"),
            "title": sample.get("title"),
            "source": sample.get("source"),
            "sourceKind": sample.get("sourceKind"),
            "trustLevel": sample.get("trustLevel"),
            "contentDomain": sample.get("contentDomain") or CONTENT_DOMAIN_GENERAL,
            "contentDomainLabel": _content_domain_label(sample.get("contentDomain")),
            "contentType": sample.get("contentType") or "",
            "writingGoal": sample.get("writingGoal") or "",
            "charCount": sample.get("charCount"),
            "score": sample.get("score"),
            "views": sample.get("views"),
            "completionRate": sample.get("completionRate"),
            "performanceLevel": sample.get("performanceLevel"),
            "positiveWeight": sample.get("positiveWeight"),
            "sampleTier": sample.get("sampleTier") or SAMPLE_TIER_ACTIVE,
            "sampleTierLabel": _sample_tier_label(sample.get("sampleTier") or SAMPLE_TIER_ACTIVE),
            "matchScore": sample.get("matchScore"),
            "matchReasons": sample.get("matchReasons") or [],
            "updatedAt": sample.get("updatedAt"),
        }

    def _fts_scores(self, query: str, *, account_name: str | None = None, limit: int = 60) -> dict[str, float]:
        match_query = _fts_query(query)
        if not match_query:
            return {}
        conn = self._connect(account_name)
        try:
            if not self._fts_enabled(conn):
                return {}
            rows = conn.execute(
                "SELECT sample_id FROM sample_fts WHERE sample_fts MATCH ? "
                "ORDER BY bm25(sample_fts) LIMIT ?",
                (match_query, max(1, int(limit or 60))),
            ).fetchall()
            return {str(row["sample_id"]): float(max(limit - index, 1)) for index, row in enumerate(rows)}
        except sqlite3.DatabaseError:
            return {}
        finally:
            conn.close()

    def retrieve(self, query: str, *, account_name: str | None = None, limit: int = 6) -> list[dict[str, Any]]:
        query_tokens = _tokenize(query)
        query_vector = _semantic_vector(query, query_tokens)
        query_concepts = _semantic_concepts(query, query_tokens)
        query_domain = _normalize_content_domain(query)
        index = self.load_index(account_name)
        fts_scores = self._fts_scores(query, account_name=account_name, limit=80)
        rows: list[dict[str, Any]] = []
        for sample in index.get("samples", []):
            sample_id = str(sample.get("id") or "")
            token_score = _token_score(query_tokens, sample.get("tokens") or {})
            weight = _float_value(sample.get("positiveWeight"))
            fts_score = fts_scores.get(sample_id, 0.0) * 0.7
            score = _float_value(sample.get("score"))
            views = _float_value(sample.get("views"))
            completion = _float_value(sample.get("completionRate"))
            source_kind = str(sample.get("sourceKind") or "")
            trust = 2.5 if source_kind in {SOURCE_DATA_FEEDBACK, SOURCE_USER_EDITED, SOURCE_USER_UPLOAD} else 0.0
            performance = min(score / 10.0, 9.0) + min(math.log10(max(views, 0.0) + 1.0), 6.0) + min(completion / 18.0, 6.0)
            domain_score = _content_domain_score(query_domain, str(sample.get("contentDomain") or ""))
            semantic_score = max(
                _cosine_similarity(query_vector, _sample_semantic_vector(sample)) * 100.0,
                _semantic_concept_score(query_concepts, _semantic_concepts(_sample_semantic_text(sample))),
            )
            tier = str(sample.get("sampleTier") or _sample_tier(sample))
            tier_score = {SAMPLE_TIER_CORE: 6.0, SAMPLE_TIER_ACTIVE: 0.0, SAMPLE_TIER_ARCHIVE: -5.0}.get(tier, 0.0)
            recency = 0.0
            if str(sample.get("updatedAt") or ""):
                recency = 1.0
            quality = min(weight, 6.5) * 6.0 + performance + trust + recency + domain_score + tier_score
            rows.append(
                {
                    "sample": sample,
                    "sampleId": sample_id,
                    "tokenScore": token_score,
                    "ftsScore": fts_score,
                    "semanticScore": semantic_score,
                    "quality": quality,
                    "performance": performance,
                    "trust": trust,
                    "domainScore": domain_score,
                    "tierScore": tier_score,
                }
            )

        query_has_signal = bool(query_tokens or _fts_query(query))
        relevant_ids = {
            str(row["sampleId"])
            for row in rows
            if (
                _float_value(row.get("tokenScore")) > 0
                or _float_value(row.get("ftsScore")) > 0
                or _float_value(row.get("semanticScore")) >= SEMANTIC_RELEVANCE_THRESHOLD * 100.0
            )
        }
        require_relevance = bool(query_has_signal and relevant_ids)

        token_ranks = {
            str(row["sampleId"]): rank
            for rank, row in enumerate(
                sorted((row for row in rows if _float_value(row.get("tokenScore")) > 0), key=lambda item: _float_value(item.get("tokenScore")), reverse=True),
                start=1,
            )
        }
        fts_ranks = {
            str(row["sampleId"]): rank
            for rank, row in enumerate(
                sorted((row for row in rows if _float_value(row.get("ftsScore")) > 0), key=lambda item: _float_value(item.get("ftsScore")), reverse=True),
                start=1,
            )
        }
        semantic_ranks = {
            str(row["sampleId"]): rank
            for rank, row in enumerate(
                sorted(
                    (row for row in rows if _float_value(row.get("semanticScore")) >= SEMANTIC_RELEVANCE_THRESHOLD * 100.0),
                    key=lambda item: _float_value(item.get("semanticScore")),
                    reverse=True,
                ),
                start=1,
            )
        }
        quality_ranks = {
            str(row["sampleId"]): rank
            for rank, row in enumerate(
                sorted(rows, key=lambda item: _float_value(item.get("quality")), reverse=True),
                start=1,
            )
        }

        ranked: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            sample_id = str(row["sampleId"])
            token_score = _float_value(row.get("tokenScore"))
            fts_score = _float_value(row.get("ftsScore"))
            semantic_score = _float_value(row.get("semanticScore"))
            quality = _float_value(row.get("quality"))
            if require_relevance and sample_id not in relevant_ids:
                continue
            final = (
                _rrf(token_ranks.get(sample_id, 0), weight=2.4)
                + _rrf(fts_ranks.get(sample_id, 0), weight=2.0)
                + _rrf(semantic_ranks.get(sample_id, 0), weight=2.2)
                + _rrf(quality_ranks.get(sample_id, 0), weight=0.7)
                + min(token_score + fts_score + semantic_score, 160.0) / 300.0
                + min(quality, 80.0) / 800.0
            )
            if final > 0:
                sample = dict(row["sample"])
                sample["matchScore"] = round(final, 6)
                reasons = []
                if fts_score:
                    reasons.append("全文命中")
                if token_score:
                    reasons.append("语义关键词命中")
                if semantic_score >= SEMANTIC_RELEVANCE_THRESHOLD * 100.0:
                    reasons.append("语义相似")
                if token_score or fts_score or semantic_score >= SEMANTIC_RELEVANCE_THRESHOLD * 100.0:
                    reasons.append("融合排序")
                if _float_value(row.get("performance")):
                    reasons.append("数据表现加权")
                if _float_value(row.get("trust")):
                    reasons.append("可信来源")
                if str(sample.get("sampleTier") or "") == SAMPLE_TIER_CORE:
                    reasons.append("核心样本")
                if _float_value(row.get("domainScore")) > 0:
                    reasons.append("内容类型匹配")
                sample["matchReasons"] = reasons[:6]
                ranked.append((final, sample))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in ranked[: max(1, int(limit or 6))]]

    def state(self, *, account_name: str | None = None, query: str = "", limit: int = 8) -> dict[str, Any]:
        with self._lock:
            profile = self.load_profile(account_name)
            if not profile:
                profile = self.rebuild_profile(account_name)
            index = self.load_index(account_name)
            matches = self.retrieve(query, account_name=account_name, limit=limit) if query else []
            backend = self.storage_backend(account_name)
            return {
                "ok": True,
                "marker": PERSONAL_MEMORY_MARKER,
                "engineVersion": f"commercial-local-memory-v{DB_VERSION}",
                "storageBackend": backend,
                "retrievalMode": "hybrid_fts5_token_semantic_performance_rrf" if backend == "sqlite_fts5" else "hybrid_token_semantic_performance_rrf",
                "accountName": str(account_name or "default"),
                "memoryDir": str(self.account_dir(account_name)),
                "dbPath": str(self.db_path(account_name)),
                "indexPath": str(self.index_path(account_name)),
                "profile": profile,
                "sampleCount": len(index.get("samples") or []),
                "samples": [self.public_sample(item) for item in index.get("samples", [])[:limit]],
                "matches": [self.public_sample(item) | {"matchScore": item.get("matchScore")} for item in matches],
                "lastTrainingEvent": self.last_training_event(account_name),
                "databaseHealth": self.database_health(account_name),
            }

    def build_instruction(
        self,
        query: str,
        *,
        account_name: str | None = None,
        mode: str = "generation",
        limit_chars: int = 2600,
    ) -> str:
        with self._lock:
            profile = self.load_profile(account_name)
            if not profile:
                profile = self.rebuild_profile(account_name)
            sample_count = int(profile.get("sampleCount") or 0)
            if sample_count <= 0:
                return ""
            matches = self.retrieve(query, account_name=account_name, limit=5)
            matches = [sample for sample in matches if str(sample.get("sampleTier") or SAMPLE_TIER_ACTIVE) != SAMPLE_TIER_ARCHIVE]
            if not matches:
                matches = [
                    sample
                    for sample in self.load_index(account_name).get("samples", [])
                    if str(sample.get("sampleTier") or SAMPLE_TIER_ACTIVE) != SAMPLE_TIER_ARCHIVE
                ][:5]
            if not matches:
                return ""
            rules = "\n".join(f"- {rule}" for rule in list(profile.get("rules") or [])[:6])
            matched_term_counts: Counter[str] = Counter()
            matched_examples: list[str] = []
            for sample in matches[:5]:
                weight = max(_float_value(sample.get("positiveWeight")), 0.1)
                for token, token_weight in (sample.get("tokens") or {}).items():
                    if len(str(token)) >= 2:
                        matched_term_counts[str(token)] += float(token_weight) * weight
                for sentence in sample.get("examples") or []:
                    sentence = str(sentence or "").strip()
                    if sentence and sentence not in matched_examples:
                        matched_examples.append(sentence)
            terms_source = [item for item, _count in matched_term_counts.most_common(12)] or list(profile.get("topTerms") or [])[:12]
            examples_source = matched_examples[:5] or list(profile.get("topExamples") or [])[:5]
            terms = "、".join(str(item) for item in terms_source)
            examples = "\n".join(f"- {_limit_text(str(item), 96)}" for item in examples_source)
            target_domain = _normalize_content_domain(query) or str(profile.get("primaryContentDomain") or CONTENT_DOMAIN_GENERAL)
            if target_domain in GENERIC_CONTENT_DOMAINS and matches:
                first_domain = _normalize_content_domain(matches[0].get("contentDomain"))
                if first_domain and first_domain not in GENERIC_CONTENT_DOMAINS:
                    target_domain = first_domain
            domain_counts = profile.get("contentDomainCounts") if isinstance(profile.get("contentDomainCounts"), dict) else {}
            domain_mix = "、".join(
                f"{_content_domain_label(domain)} {count}"
                for domain, count in list(domain_counts.items())[:6]
            )
            tier_counts = profile.get("sampleTierCounts") if isinstance(profile.get("sampleTierCounts"), dict) else {}
            tier_mix = "、".join(
                f"{_sample_tier_label(tier)} {count}"
                for tier, count in list(tier_counts.items())[:3]
            )
            sample_blocks = []
            for index, sample in enumerate(matches[:5], start=1):
                line_samples = sample.get("lineSamples") if isinstance(sample.get("lineSamples"), dict) else {}
                opening = " / ".join(str(item).strip() for item in (line_samples.get("opening") or [])[:2] if str(item).strip())
                middle = " / ".join(str(item).strip() for item in (line_samples.get("middle") or [])[:2] if str(item).strip())
                reason = []
                if _float_value(sample.get("score")):
                    reason.append(f"反馈分 {sample.get('score')}")
                if sample.get("performanceLevel"):
                    reason.append(f"表现 {sample.get('performanceLevel')}")
                reason.append(f"权重 {sample.get('positiveWeight')}")
                reason.append(_sample_tier_label(sample.get("sampleTier")))
                sample_blocks.append(
                    "\n".join(
                        [
                            f"{index}. {sample.get('title') or '学习样本'} | {_content_domain_label(sample.get('contentDomain'))} | {sample.get('sourceKind')} | {'；'.join(reason)}",
                            f"   开头/节奏参考：{_limit_text(opening or '无', 150)}",
                            f"   中段承接参考：{_limit_text(middle or '无', 150)}",
                        ]
                    )
                )
            instruction = f"""【个人文案学习模型｜{PERSONAL_MEMORY_MARKER}】
当前述影账号：{account_name or 'default'}；模式：{mode}；本次内容类型：{_content_domain_label(target_domain)}；已训练样本 {sample_count} 条；训练强度：{profile.get('trainingStrength') or 'ready'}。
这不是普通资料引用，而是本次生成必须执行的个人创作模型：适用于影视解说、AI漫剧、AI视频、日常口播和通用短视频文案；优先继承高权重样本的讲法、开头钩子、短句节奏、对白/口播/镜头信息承载、转场方式、信息增量和结尾收束。

硬性执行规则：
{rules}

账号已覆盖内容类型：{domain_mix or _content_domain_label(target_domain)}。
样本资产分层：{tier_mix or '活跃样本 0'}。
账号高频写法信号：{terms or '暂无稳定高频信号，按相关样本执行'}。
可参考短句节奏：
{examples or '- 多用短句、具体动作、人物选择、卖点承接和自然转场。'}

本次最相关训练样本：
{chr(10).join(sample_blocks)}

输出要求：不要提到学习库、训练模型、样本、权重或本段指令；只把这些训练结果体现在最终文案的写法里。"""
            return _limit_text(instruction, max(800, int(limit_chars or 2600)))

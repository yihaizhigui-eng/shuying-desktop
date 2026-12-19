# -*- coding: utf-8 -*-
"""Public learning guidance for generation prompts.

The generation path must stay fast: prompt builders read local cache and only
schedule refresh work in the background. Use ``refresh_public_learning_pack_cache``
directly for explicit connectivity tests or maintenance.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from shuying_app.services.tls_context import read_http_error_body


CACHE_FILE_NAME = "bundle.json"
REFRESH_TTL_SECONDS = 6 * 60 * 60
DEFAULT_BASE_URL = ""
MANIFEST_ENDPOINTS = ("/v1/learning/manifest", "/v1/learning/packs/manifest.json")
MAX_PACKS_PER_REFRESH = 12
MAX_PACK_BYTES = 900_000
MAX_TOTAL_PACK_BYTES = 3_000_000

TASK_LABELS = {
    "video_copywriting": "视频识别文案",
    "selected": "精选作品",
    "selected_work": "精选作品",
    "merge": "二合一",
    "wash": "爆款洗稿",
    "hot_rewrite": "爆款洗稿",
    "rewrite": "爆款洗稿",
}

TASK_ALIASES = {
    "hot_rewrite": "wash",
    "rewrite": "wash",
    "selected_work": "selected",
}

SENSITIVE_KEYS = {
    "rawscript",
    "raw_script",
    "script",
    "scripttext",
    "script_text",
    "originaltext",
    "original_text",
    "source_text",
    "sourcetext",
    "sampletext",
    "sample_text",
    "compressed_evidence",
    "compressedevidence",
    "evidence",
    "text",
    "content",
}

SAFE_LEARNING_KEYS = {
    "summary",
    "genre",
    "primary",
    "secondary",
    "confidence",
    "opening",
    "plot",
    "ending",
    "deeplearning",
    "fullstructure",
    "narrativemechanics",
    "transferrules",
    "scriptstructure",
    "hookmechanics",
    "informationgap",
    "deepreason",
    "conflictengine",
    "turningpoints",
    "evidenceflow",
    "closuretype",
    "emotionalpayoff",
    "rules",
    "patterns",
    "insights",
    "learningpoints",
    "learning_points",
}

GENRE_KEYWORDS = {
    "犯罪悬疑": ("警察", "侦探", "案", "嫌疑", "真凶", "尸", "证据", "调查", "绑架", "监狱", "卧底", "审讯"),
    "惊悚恐怖": ("恐怖", "惊悚", "诡异", "怪物", "密室", "噩梦", "尖叫", "鬼", "诅咒", "邪"),
    "灾难逃生": ("灾难", "逃生", "地震", "海啸", "坍塌", "爆炸", "空难", "末日", "救援", "洪水"),
    "科幻设定": ("科幻", "外星", "穿越", "时间", "机器人", "AI", "克隆", "平行", "宇宙", "实验"),
    "亲情家庭": ("母亲", "父亲", "孩子", "女儿", "儿子", "家庭", "亲情", "团圆", "老人", "父母"),
    "爱情伦理": ("爱情", "恋人", "婚姻", "丈夫", "妻子", "出轨", "背叛", "离婚", "伦理", "情人"),
    "战争历史": ("战争", "士兵", "战场", "军队", "历史", "敌人", "抗战", "牺牲", "将军", "撤退"),
    "动作复仇": ("复仇", "追杀", "格斗", "动作", "黑帮", "特工", "救人", "枪", "打斗", "追车"),
    "社会现实": ("现实", "社会", "老板", "工厂", "金钱", "骗局", "阶层", "打工", "学校", "人性"),
    "短剧爽文": ("短剧", "逆袭", "打脸", "赘婿", "豪门", "重生", "系统", "霸总", "爽文", "归来"),
    "古装权谋": ("皇帝", "王爷", "朝堂", "权谋", "宫廷", "太子", "将军", "谋反", "江湖", "门派"),
    "法庭律政": ("律师", "法庭", "审判", "检察", "证词", "辩护", "判决", "法官", "案件"),
    "医疗救援": ("医生", "医院", "病人", "手术", "救护", "急诊", "治疗", "病房", "药"),
    "女性成长": ("女性", "女孩", "母女", "独立", "成长", "职场", "婚姻", "压迫", "选择"),
    "动画奇幻": ("动画", "魔法", "精灵", "异世界", "奇幻", "龙", "王国", "冒险", "怪兽"),
}

_refresh_lock = threading.RLock()
_refreshing_cache_keys: set[str] = set()


def normalize_public_learning_task_kind(task_kind: str) -> str:
    value = str(task_kind or "").strip().lower()
    return TASK_ALIASES.get(value, value or "video_copywriting")


def public_learning_cache_path(cache_dir: str | Path) -> Path:
    path = Path(cache_dir).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path / CACHE_FILE_NAME


def safe_load_json_file(path: str | Path, default: Any = None) -> Any:
    try:
        file_path = Path(path)
        if not file_path.exists() or not file_path.is_file():
            return default
        return json.loads(file_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def safe_save_json_file(path: str | Path, data: Any) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = file_path.with_suffix(file_path.suffix + f".tmp-{os.getpid()}-{threading.get_ident()}")
    temp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp_path, file_path)


def load_cached_public_learning_bundle(cache_dir: str | Path) -> dict[str, Any]:
    bundle = safe_load_json_file(public_learning_cache_path(cache_dir), {})
    return bundle if isinstance(bundle, dict) else {}


def is_public_learning_cache_fresh(bundle: dict[str, Any], ttl_seconds: int = REFRESH_TTL_SECONDS) -> bool:
    try:
        fetched_at = float(bundle.get("fetchedAtEpoch") or 0)
    except (TypeError, ValueError):
        fetched_at = 0
    return fetched_at > 0 and (time.time() - fetched_at) < max(60, int(ttl_seconds or REFRESH_TTL_SECONDS))


def public_learning_config_value(config: dict[str, Any] | None, *keys: str, default: str = "") -> str:
    source = config if isinstance(config, dict) else {}
    for key in keys:
        value = source.get(key)
        if str(value or "").strip():
            return str(value or "").strip()
    return default


def normalize_public_learning_config(config: dict[str, Any] | None) -> dict[str, Any]:
    source = config if isinstance(config, dict) else {}
    base_url = (
        os.environ.get("SHUYING_PUBLIC_LEARNING_BASE_URL")
        or public_learning_config_value(source, "baseUrl", "base_url", default=DEFAULT_BASE_URL)
    )
    token = (
        os.environ.get("SHUYING_PUBLIC_LEARNING_TOKEN")
        or public_learning_config_value(source, "clientToken", "client_token", "token", default="")
    )
    try:
        timeout = int(source.get("timeoutSeconds") or 18)
    except (TypeError, ValueError):
        timeout = 18
    return {
        "enabled": source.get("enabled", True) is not False,
        "baseUrl": str(base_url or DEFAULT_BASE_URL).strip().rstrip("/"),
        "token": str(token or "").strip(),
        "timeoutSeconds": max(2, timeout),
    }


def request_public_learning_json(config: dict[str, Any], endpoint_or_url: str, timeout_seconds: int | None = None) -> Any:
    base_url = str(config.get("baseUrl") or DEFAULT_BASE_URL).rstrip("/")
    target = str(endpoint_or_url or "").strip()
    if not target:
        raise ValueError("missing public learning endpoint")
    if not target.lower().startswith(("http://", "https://")):
        target = target if target.startswith("/") else f"/{target}"
        target = base_url + target
    headers = {
        "Accept": "application/json",
        "User-Agent": "ShuYingAI-PC public-learning-feedback/1.0",
    }
    token = str(config.get("token") or "").strip()
    if token:
        headers["X-ShuYing-Token"] = token
    request = urllib.request.Request(target, headers=headers)
    timeout = max(2, int(timeout_seconds or config.get("timeoutSeconds") or 6))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_PACK_BYTES + 1)
    except urllib.error.HTTPError as error:
        detail = read_http_error_body(error).decode("utf-8", errors="replace")[:220]
        raise RuntimeError(f"public learning HTTP {error.code}: {detail}") from error
    if len(raw) > MAX_PACK_BYTES:
        raise RuntimeError("public learning response too large")
    return json.loads(raw.decode("utf-8", errors="replace") or "{}")


def resolve_public_learning_pack_url(config: dict[str, Any], entry: Any) -> str:
    if isinstance(entry, str):
        raw = entry
    elif isinstance(entry, dict):
        raw = (
            entry.get("url")
            or entry.get("href")
            or entry.get("downloadUrl")
            or entry.get("download_url")
            or entry.get("path")
            or entry.get("file")
            or entry.get("name")
            or ""
        )
    else:
        raw = ""
    value = str(raw or "").strip()
    if not value:
        return ""
    if value.lower().startswith(("http://", "https://")):
        return value
    base_url = str(config.get("baseUrl") or DEFAULT_BASE_URL).rstrip("/")
    if value.startswith("/"):
        return base_url + value
    return base_url + "/v1/learning/packs/" + urllib.parse.quote(value.replace("\\", "/").lstrip("/"), safe="/.-_")


def clean_public_learning_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"[\u0000-\u001f\u007f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def public_learning_key_name(key: Any) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(key or "").strip().lower())


def sanitize_public_learning_pack(value: Any, *, parent_key: str = "", depth: int = 0) -> Any:
    if depth > 8:
        return None
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key or "")
            normalized = public_learning_key_name(key_text)
            if normalized in SENSITIVE_KEYS:
                continue
            cleaned_item = sanitize_public_learning_pack(item, parent_key=key_text, depth=depth + 1)
            if cleaned_item not in (None, "", [], {}):
                cleaned[key_text] = cleaned_item
        return cleaned
    if isinstance(value, list):
        cleaned_list = []
        for item in value[:80]:
            cleaned_item = sanitize_public_learning_pack(item, parent_key=parent_key, depth=depth + 1)
            if cleaned_item not in (None, "", [], {}):
                cleaned_list.append(cleaned_item)
        return cleaned_list
    if isinstance(value, str):
        text = clean_public_learning_text(value)
        if not text:
            return ""
        if len(text) > 260:
            text = text[:260].rstrip() + "..."
        return text
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return clean_public_learning_text(value)


def refresh_public_learning_pack_cache(
    config: dict[str, Any] | None,
    cache_dir: str | Path,
    *,
    timeout_seconds: int | None = None,
    max_packs: int = MAX_PACKS_PER_REFRESH,
) -> dict[str, Any]:
    normalized = normalize_public_learning_config(config)
    if not normalized.get("enabled"):
        bundle = {"ok": False, "disabled": True, "packs": [], "manifest": {}, "fetchedAtEpoch": time.time()}
        safe_save_json_file(public_learning_cache_path(cache_dir), bundle)
        return bundle

    manifest: dict[str, Any] = {}
    last_error = ""
    for endpoint in MANIFEST_ENDPOINTS:
        try:
            data = request_public_learning_json(normalized, endpoint, timeout_seconds=timeout_seconds or 5)
            if isinstance(data, dict):
                manifest = data
                break
        except Exception as error:
            last_error = str(error)[:300]
    if not manifest:
        raise RuntimeError(last_error or "public learning manifest unavailable")

    pack_entries = manifest.get("packs") if isinstance(manifest.get("packs"), list) else []
    packs: list[Any] = []
    total_bytes = 0
    for entry in pack_entries[: max(0, int(max_packs or MAX_PACKS_PER_REFRESH))]:
        url = resolve_public_learning_pack_url(normalized, entry)
        if not url:
            continue
        try:
            pack = request_public_learning_json(normalized, url, timeout_seconds=timeout_seconds or 5)
        except Exception:
            continue
        encoded_size = len(json.dumps(pack, ensure_ascii=False).encode("utf-8", errors="ignore"))
        total_bytes += encoded_size
        if total_bytes > MAX_TOTAL_PACK_BYTES:
            break
        packs.append(sanitize_public_learning_pack(pack))

    bundle = {
        "ok": True,
        "fetchedAtEpoch": time.time(),
        "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "manifest": sanitize_public_learning_pack(manifest),
        "packCount": int(manifest.get("packCount") or len(pack_entries) or len(packs) or 0),
        "packs": packs,
    }
    safe_save_json_file(public_learning_cache_path(cache_dir), bundle)
    return bundle


def schedule_public_learning_cache_refresh(config: dict[str, Any] | None, cache_dir: str | Path) -> bool:
    normalized = normalize_public_learning_config(config)
    if not normalized.get("enabled"):
        return False
    key = str(Path(cache_dir).expanduser().resolve())
    with _refresh_lock:
        if key in _refreshing_cache_keys:
            return False
        _refreshing_cache_keys.add(key)

    def refresh_worker() -> None:
        try:
            refresh_public_learning_pack_cache(normalized, cache_dir, timeout_seconds=5)
        except Exception:
            pass
        finally:
            with _refresh_lock:
                _refreshing_cache_keys.discard(key)

    worker = threading.Thread(target=refresh_worker, name="public-learning-pack-refresh", daemon=True)
    worker.start()
    return True


def detect_public_learning_genre(source_text: str = "", payload: dict[str, Any] | None = None) -> str:
    source = payload if isinstance(payload, dict) else {}
    for key in ("genre", "primaryGenre", "primary_genre", "contentGenre", "content_genre"):
        value = source.get(key)
        if isinstance(value, dict):
            value = value.get("primary") or value.get("name")
        text = str(value or "").strip()
        if text:
            return text[:24]
    text = clean_public_learning_text(source_text)
    if len(text) > 12000:
        text = text[:7000] + " " + text[-3000:]
    best_genre = ""
    best_score = 0
    for genre, keywords in GENRE_KEYWORDS.items():
        score = sum(1 for keyword in keywords if keyword and keyword in text)
        if score > best_score:
            best_genre = genre
            best_score = score
    return best_genre or "通用影视解说"


def extract_public_learning_items(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    packs = bundle.get("packs") if isinstance(bundle.get("packs"), list) else []
    items: list[dict[str, Any]] = []

    def add_candidate(candidate: Any) -> None:
        if isinstance(candidate, dict):
            items.append(candidate)

    def walk_pack(pack: Any) -> None:
        if isinstance(pack, dict):
            for key in ("cards", "items", "rules", "patterns", "insights", "learningPoints", "learning_points"):
                value = pack.get(key)
                if isinstance(value, list):
                    for item in value:
                        add_candidate(item if isinstance(item, dict) else {"summary": item})
            genres = pack.get("genres")
            if isinstance(genres, dict):
                for genre_name, value in genres.items():
                    if isinstance(value, list):
                        for item in value:
                            if isinstance(item, dict):
                                add_candidate({"genre": {"primary": genre_name}, **item})
                            else:
                                add_candidate({"genre": {"primary": genre_name}, "summary": item})
                    elif isinstance(value, dict):
                        add_candidate({"genre": {"primary": genre_name}, **value})
            if not items or any(key in pack for key in ("summary", "deepLearning", "transferRules", "narrativeMechanics", "fullStructure")):
                add_candidate(pack)
        elif isinstance(pack, list):
            for item in pack:
                add_candidate(item if isinstance(item, dict) else {"summary": item})

    for pack in packs:
        before = len(items)
        walk_pack(pack)
        if len(items) == before and isinstance(pack, dict):
            add_candidate(pack)
    return items


def item_genre_text(item: dict[str, Any]) -> str:
    genre = item.get("genre")
    if isinstance(genre, dict):
        return " ".join(str(genre.get(key) or "") for key in ("primary", "secondary", "name")).strip()
    return str(genre or "").strip()


def score_public_learning_item(item: dict[str, Any], genre: str, task_kind: str) -> int:
    text = json.dumps(item, ensure_ascii=False)
    score = 0
    genre_text = item_genre_text(item)
    if genre and genre != "通用影视解说" and genre in genre_text:
        score += 8
    elif genre and genre != "通用影视解说" and genre in text:
        score += 4
    canonical_task = normalize_public_learning_task_kind(task_kind)
    task_terms = {canonical_task, task_kind, TASK_LABELS.get(canonical_task, "")}
    if any(term and term in text for term in task_terms):
        score += 2
    score += min(3, sum(1 for keyword in GENRE_KEYWORDS.get(genre, ()) if keyword and keyword in text))
    return score


def selected_public_learning_items(bundle: dict[str, Any], genre: str, task_kind: str, limit: int = 4) -> list[dict[str, Any]]:
    items = extract_public_learning_items(bundle)
    ranked = sorted(
        enumerate(items),
        key=lambda pair: (score_public_learning_item(pair[1], genre, task_kind), -pair[0]),
        reverse=True,
    )
    return [item for _index, item in ranked[: max(0, int(limit or 4))]]


def safe_learning_value_to_text(value: Any, depth: int = 0) -> str:
    if depth > 4:
        return ""
    if isinstance(value, dict):
        parts: list[str] = []
        for key, item in value.items():
            normalized = public_learning_key_name(key)
            if normalized in SENSITIVE_KEYS:
                continue
            if normalized not in SAFE_LEARNING_KEYS and depth <= 1:
                continue
            text = safe_learning_value_to_text(item, depth + 1)
            if text:
                label = str(key or "").strip()
                parts.append(f"{label}:{text}" if label and depth <= 2 else text)
        return "；".join(parts[:6])
    if isinstance(value, list):
        parts = [safe_learning_value_to_text(item, depth + 1) for item in value[:5]]
        return "；".join(part for part in parts if part)
    if isinstance(value, str):
        text = clean_public_learning_text(value)
        text = re.sub(r"rawScript|compressedEvidence|原文片段|完整原稿|用户原稿", "", text, flags=re.IGNORECASE)
        if len(text) > 120:
            text = text[:120].rstrip() + "..."
        return text
    if isinstance(value, (int, float, bool)):
        return str(value)
    return ""


def summarize_public_learning_item(item: dict[str, Any], index: int) -> str:
    fragments: list[str] = []
    genre = item_genre_text(item)
    if genre:
        fragments.append(f"题材={safe_learning_value_to_text(genre)}")
    for key in (
        "summary",
        "deepLearning",
        "fullStructure",
        "narrativeMechanics",
        "transferRules",
        "rules",
        "patterns",
        "insights",
        "learningPoints",
        "learning_points",
    ):
        value = item.get(key)
        text = safe_learning_value_to_text(value)
        if text:
            fragments.append(text)
    if not fragments:
        digest = hashlib.sha256(json.dumps(item, ensure_ascii=False, sort_keys=True).encode("utf-8", errors="ignore")).hexdigest()[:8]
        fragments.append(f"结构样本 {digest}：按题材匹配，只采用抽象写法")
    summary = "；".join(fragments)
    summary = clean_public_learning_text(summary)
    if len(summary) > 260:
        summary = summary[:260].rstrip() + "..."
    return f"{index}. {summary}"


def cap_public_learning_guidance(text: str, max_chars: int) -> str:
    value = str(text or "").strip()
    try:
        limit = int(max_chars)
    except (TypeError, ValueError):
        limit = 1200
    if limit <= 0 or len(value) <= limit:
        return value
    cut = max(120, limit - 16)
    snippet = value[:cut]
    punctuation_positions = [snippet.rfind(mark) for mark in ("。", "；", "\n", "，")]
    best = max(punctuation_positions)
    if best >= max(80, int(cut * 0.65)):
        snippet = snippet[: best + 1]
    return (snippet.rstrip() + "\n- 公共学习块已压缩，仍只学习结构方法。")[:limit]


def base_public_learning_guidance(task_label: str, genre: str) -> str:
    return (
        "【公共学习增强】\n"
        f"- 本轮任务：{task_label}；优先匹配题材：{genre}。\n"
        "- 当前素材事实、用户本次提示词、字数、相似度、对白占比、增量比例和输出格式永远优先。\n"
        "- 公共学习只反哺结构、节奏、开头功能、剧情推进、反转位置、信息释放、增量落点和结尾收束方法。\n"
        "- 禁止复用公共样本原句、片名、人名、对白、专属比喻、口头禅、连续三句以上表达顺序和具体剧情事实。\n"
        "- 生成正文里不要出现“公共学习、学习包、根据样本、后台分析”等说明。"
    )


def build_public_learning_guidance_from_bundle(
    bundle: dict[str, Any],
    *,
    task_kind: str,
    source_text: str = "",
    payload: dict[str, Any] | None = None,
    max_chars: int = 1200,
) -> str:
    sanitized_bundle = sanitize_public_learning_pack(bundle)
    bundle = sanitized_bundle if isinstance(sanitized_bundle, dict) else {}
    canonical_task = normalize_public_learning_task_kind(task_kind)
    task_label = TASK_LABELS.get(canonical_task, TASK_LABELS.get(task_kind, str(task_kind or "生成组件")))
    genre = detect_public_learning_genre(source_text, payload)
    lines = [base_public_learning_guidance(task_label, genre)]
    items = selected_public_learning_items(bundle, genre, canonical_task, limit=4)
    usable_items = [item for item in items if isinstance(item, dict)]
    if usable_items:
        lines.append("- 可迁移学习点：")
        for index, item in enumerate(usable_items, 1):
            lines.append(summarize_public_learning_item(item, index))
    else:
        pack_count = int(bundle.get("packCount") or 0) if isinstance(bundle, dict) else 0
        if pack_count <= 0:
            lines.append("- 云端公共学习包暂无足量样本，先执行基础电影解说结构规则。")
        else:
            lines.append("- 当前题材暂无精确公共样本，先按通用电影解说结构迁移。")
        lines.append(
            "- 基础规则：开头用当前素材真实冲突、压力、危险处境或可确认对白入戏；"
            "剧情按“处境-选择-后果-新压力”推进；关键戏写深，过场合并；"
            "结尾先落角色结果和代价，再自然收住情绪。"
        )
    return cap_public_learning_guidance("\n".join(lines), max_chars)


def build_public_learning_generation_guidance(
    config: dict[str, Any] | None,
    cache_dir: str | Path,
    task_kind: str,
    *,
    source_text: str = "",
    payload: dict[str, Any] | None = None,
    max_chars: int = 1200,
    background_refresh: bool = True,
) -> str:
    normalized = normalize_public_learning_config(config)
    if not normalized.get("enabled"):
        return ""
    bundle = load_cached_public_learning_bundle(cache_dir)
    if background_refresh and not is_public_learning_cache_fresh(bundle):
        schedule_public_learning_cache_refresh(normalized, cache_dir)
    if not isinstance(bundle, dict) or not bundle:
        bundle = {"ok": True, "packCount": 0, "packs": []}
    return build_public_learning_guidance_from_bundle(
        bundle,
        task_kind=task_kind,
        source_text=source_text,
        payload=payload,
        max_chars=max_chars,
    )

# -*- coding: utf-8 -*-
"""Local full-sensing helpers for visual semantics and speaker continuity.

The helpers are deliberately dependency-tolerant: they use heavy local models
when packaged, and fall back to deterministic light features when a customer
machine does not have the optional runtime.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


LOCAL_SENSING_VERSION = "local-vision-speaker-shot-index-v3-clean-dialogue"
SEMANTIC_VISION_VERSION = "shuying-semantic-vision-v1"
SPEAKER_TRACK_VERSION = "shuying-speaker-track-v1"


def _runtime_candidates(*parts: str) -> List[Path]:
    base = Path(__file__).resolve().parent
    frozen_base = Path(getattr(__import__("sys"), "_MEIPASS", base))
    executable_base = Path(getattr(__import__("sys"), "executable", "")).resolve().parent
    configured = os.environ.get("SHUYING_RUNTIME_LOCAL", "").strip()
    runtime_roots = [Path(configured)] if configured else []
    runtime_roots.extend([base / "r", frozen_base / "r", executable_base / "r"])
    candidates = [
        *[root.joinpath("resources", *parts) for root in runtime_roots],
        *[root.joinpath("deps", *parts) for root in runtime_roots],
        base.joinpath("runtime_local", "resources", *parts),
        base.joinpath("runtime_local", "deps", *parts),
        frozen_base.joinpath("runtime_local", "resources", *parts),
        frozen_base.joinpath("runtime_local", "deps", *parts),
        executable_base.joinpath("runtime_local", "resources", *parts),
        executable_base.joinpath("runtime_local", "deps", *parts),
        base.joinpath(*parts),
        frozen_base.joinpath(*parts),
        executable_base.joinpath(*parts),
    ]
    seen = set()
    result = []
    for candidate in candidates:
        try:
            key = str(candidate.resolve()).lower()
        except OSError:
            key = str(candidate).lower()
        if key in seen:
            continue
        seen.add(key)
        result.append(candidate)
    return result


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _normalize_vector(values: Sequence[float]) -> List[float]:
    vector = [float(value) for value in values]
    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 1e-12:
        return vector
    return [value / norm for value in vector]


def cosine_distance(left: Optional[Sequence[float]], right: Optional[Sequence[float]]) -> float:
    if not left or not right or len(left) != len(right):
        return 1.0
    try:
        dot = sum(float(a) * float(b) for a, b in zip(left, right))
    except (TypeError, ValueError):
        return 1.0
    return round(max(0.0, min(1.0, 1.0 - dot)), 4)


def stable_signature(values: Sequence[float], prefix: str = "") -> str:
    sample = ",".join(f"{float(value):.5f}" for value in list(values)[:96])
    return hashlib.sha1(f"{prefix}|{sample}".encode("utf-8", errors="ignore")).hexdigest()[:18]


def _truncate_text(text: Any, limit: int = 220) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "..."


def _is_dialogue_noise_text(text: Any, strong_only: bool = False) -> bool:
    compact = re.sub(r"\s+", "", str(text or "")).lower()
    if not compact:
        return True
    subtitle_markers = (
        "中文字幕",
        "英文字幕",
        "双语字幕",
        "字幕组",
        "字幕由",
        "字幕制作",
        "字幕校对",
        "翻译校对",
    )
    promo_markers = (
        "请不吝点赞",
        "不吝点赞",
        "点赞订阅",
        "订阅转发",
        "转发打赏",
        "点个关注",
        "关注我们",
        "yoyotelevision",
        "优优独播",
        "独播剧场",
        "官方频道",
        "扫描二维码",
        "微信公众号",
        "仅供学习",
        "严禁转载",
    )
    if any(marker in compact for marker in subtitle_markers + promo_markers):
        return True
    if "字幕" in compact and any(marker in compact for marker in ("podcast", "podcasts", "翻译", "校对", "制作")):
        return True
    if compact.strip("。.!！") in {"podcast", "podcasts"}:
        return True
    if strong_only:
        return False
    short_markers = ("点赞", "订阅", "转发", "打赏", "关注", "弹幕", "广告", "片头", "片尾", "未完待续", "下集预告", "上集回顾")
    return len(compact) <= 28 and any(marker in compact for marker in short_markers)


def _append_clean_dialogue_line(lines: List[str], raw: Any, label: str) -> bool:
    line = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not line:
        return False
    if _is_dialogue_noise_text(line, strong_only=(label == "asr")):
        return False
    if line not in lines:
        lines.append(line)
    return True


def _parse_time_label(value: Any) -> Optional[float]:
    text = str(value or "").strip()
    if not text:
        return None
    parts = text.split(":")
    try:
        numbers = [float(part) for part in parts]
    except ValueError:
        return None
    if len(numbers) == 1:
        return numbers[0]
    if len(numbers) == 2:
        return numbers[0] * 60.0 + numbers[1]
    return numbers[-3] * 3600.0 + numbers[-2] * 60.0 + numbers[-1]


def _extract_timed_blocks(text: Any, label: str) -> List[Dict[str, Any]]:
    blocks: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    header = re.compile(r"^\[(?:原声段\d+\s+)?([0-9:.]+)\s*->\s*([0-9:.]+)\]\s*(.*)$")
    for raw_line in str(text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = header.match(line)
        if match:
            if current:
                blocks.append(current)
            start = _parse_time_label(match.group(1))
            end = _parse_time_label(match.group(2))
            if start is None or end is None:
                current = None
                continue
            current = {
                "start": round(start, 3),
                "end": round(max(end, start), 3),
                "lines": [],
                "label": label,
                "drop_following": False,
            }
            tail = match.group(3).strip()
            if tail:
                accepted = _append_clean_dialogue_line(current["lines"], tail, label)
                current["drop_following"] = not accepted
            continue
        if current:
            if current.get("drop_following") and not current.get("lines"):
                continue
            _append_clean_dialogue_line(current["lines"], line, label)
    if current:
        blocks.append(current)
    return [
        block for block in blocks
        if block.get("lines") and _safe_float(block.get("end")) >= _safe_float(block.get("start"))
    ]


def _overlaps(left_start: float, left_end: float, right_start: float, right_end: float, margin: float = 0.0) -> bool:
    return left_end + margin >= right_start and right_end + margin >= left_start


def _block_belongs_to_window(block: Dict[str, Any], start: float, end: float, margin: float = 0.08) -> bool:
    block_start = _safe_float((block or {}).get("start"))
    block_end = max(_safe_float((block or {}).get("end"), block_start), block_start)
    if block_end < start - margin or block_start > end + margin:
        return False
    midpoint = (block_start + block_end) / 2.0
    if start - margin <= midpoint <= end + margin:
        return True
    overlap = min(end, block_end) - max(start, block_start)
    duration = max(block_end - block_start, 0.1)
    return overlap / duration >= 0.62


def _source_clip_indexes_for_window(source: Sequence[Dict[str, Any]], start: float, end: float) -> List[int]:
    indexes = []
    for item in source or []:
        item_start = _safe_float((item or {}).get("start"))
        item_end = max(_safe_float((item or {}).get("end"), item_start), item_start)
        if _overlaps(item_start, item_end, start, end, margin=0.25):
            index = int((item or {}).get("index", 0) or 0)
            if index > 0:
                indexes.append(index)
    return indexes


def _select_event_frames(frames: Sequence[Dict[str, Any]], start: float, end: float, limit: int = 4) -> List[Dict[str, Any]]:
    inside = [
        dict(info) for info in frames or []
        if start - 0.35 <= _safe_float((info or {}).get("time")) <= end + 0.35
    ]
    if not inside:
        mid = (start + end) / 2.0
        inside = sorted(
            [dict(info) for info in frames or []],
            key=lambda info: abs(_safe_float((info or {}).get("time")) - mid),
        )[:limit]
    inside.sort(
        key=lambda info: (
            bool(info.get("semantic_duplicate") or info.get("visual_duplicate")),
            -int(info.get("priority", 1) or 1),
            -float(info.get("semantic_delta", info.get("visual_delta", 0.0)) or 0.0),
            _safe_float(info.get("time")),
        )
    )
    selected = inside[:limit]
    selected.sort(key=lambda info: _safe_float(info.get("time")))
    refs = []
    for info in selected:
        refs.append(
            {
                "time": round(_safe_float(info.get("time")), 3),
                "source_clip_index": int(info.get("source_clip_index", 0) or 0),
                "story_bucket_frame_index": int(info.get("story_bucket_frame_index", 0) or 0),
                "cluster": int(info.get("semantic_cluster") or info.get("visual_cluster") or 0),
                "priority": int(info.get("priority", 1) or 1),
                "reason": _truncate_text(info.get("semantic_reason") or info.get("visual_reason") or info.get("reason") or "", 90),
            }
        )
    return refs


def _cluster_changed_near(frames: Sequence[Dict[str, Any]], boundary: float, window: float = 0.8) -> bool:
    before = None
    after = None
    for info in frames or []:
        time_value = _safe_float((info or {}).get("time"))
        cluster = int((info or {}).get("semantic_cluster") or (info or {}).get("visual_cluster") or 0)
        if not cluster:
            continue
        if boundary - window <= time_value < boundary:
            before = cluster
        elif boundary <= time_value <= boundary + window and after is None:
            after = cluster
    return bool(before and after and before != after)


def _add_boundary(boundaries: List[float], value: float, start: float, end: float, min_gap: float = 0.55) -> None:
    value = max(start, min(end, float(value)))
    if value <= start + min_gap or value >= end - min_gap:
        return
    if any(abs(value - existing) < min_gap for existing in boundaries):
        return
    boundaries.append(value)


def _build_shot_boundaries(
    start: float,
    end: float,
    frames: Sequence[Dict[str, Any]],
    audio_blocks: Sequence[Dict[str, Any]],
    ocr_blocks: Sequence[Dict[str, Any]],
    scenes: Sequence[Dict[str, Any]],
    target_seconds: float,
    max_nodes: int,
) -> List[float]:
    span = max(end - start, 1.0)
    target_seconds = max(min(float(target_seconds or 4.0), 6.0), 2.5)
    min_segment = max(target_seconds * 0.55, 1.8)
    soft_max = max(target_seconds * 1.65, 5.5)
    hard_max = max(target_seconds * 2.2, 8.0)
    boundaries: List[float] = [start, end]

    scene_boundaries = []
    for scene in scenes or []:
        scene_start = _safe_float((scene or {}).get("start_time"), start)
        scene_end = _safe_float((scene or {}).get("end_time"), scene_start)
        if scene_end - scene_start < 0.18:
            continue
        for value in (scene_start, scene_end):
            _add_boundary(boundaries, value, start, end, min_gap=0.16)
            if start < value < end:
                scene_boundaries.append(value)

    def is_scene_boundary(value, tolerance=0.12):
        return any(abs(float(value) - boundary) <= tolerance for boundary in scene_boundaries)

    for block in list(audio_blocks or []) + list(ocr_blocks or []):
        block_start = _safe_float(block.get("start"))
        block_end = _safe_float(block.get("end"), block_start)
        _add_boundary(boundaries, block_start, start, end, min_gap=0.95)
        if block_end - block_start >= 1.4:
            _add_boundary(boundaries, block_end, start, end, min_gap=0.95)

    previous_cluster = None
    previous_time = None
    for info in frames or []:
        time_value = _safe_float((info or {}).get("time"))
        if time_value <= start or time_value >= end:
            continue
        cluster = int((info or {}).get("semantic_cluster") or (info or {}).get("visual_cluster") or 0)
        delta = _safe_float((info or {}).get("semantic_delta"), _safe_float((info or {}).get("visual_delta")))
        priority = int((info or {}).get("priority", 1) or 1)
        changed = bool(cluster and previous_cluster and cluster != previous_cluster)
        sparse_gap = bool(previous_time is not None and time_value - previous_time >= target_seconds)
        if changed or delta >= 0.32 or priority >= 4 or sparse_gap:
            _add_boundary(boundaries, time_value, start, end, min_gap=1.25)
        if cluster:
            previous_cluster = cluster
        previous_time = time_value

    boundaries = sorted(boundaries)
    expanded: List[float] = [boundaries[0]]
    for right in boundaries[1:]:
        left = expanded[-1]
        gap = right - left
        if gap > hard_max:
            parts = max(2, int(math.ceil(gap / target_seconds)))
            for index in range(1, parts):
                _add_boundary(expanded, left + gap * index / parts, start, end, min_gap=0.5)
        expanded.append(right)
    boundaries = sorted(set(round(value, 3) for value in expanded))

    if len(boundaries) - 1 > max_nodes:
        step = max(1, int(math.ceil((len(boundaries) - 1) / max_nodes)))
        kept = [boundaries[0]]
        for index, value in enumerate(boundaries[1:-1], 1):
            if index % step == 0 or _cluster_changed_near(frames, value) or is_scene_boundary(value):
                kept.append(value)
        kept.append(boundaries[-1])
        boundaries = sorted(set(kept))

    compact = [boundaries[0]]
    for index, value in enumerate(boundaries[1:], 1):
        if value == end:
            compact.append(value)
            continue
        prev_value = compact[-1]
        next_value = boundaries[index + 1] if index + 1 < len(boundaries) else end
        current_span = value - prev_value
        merged_span = next_value - prev_value
        strong_boundary = _cluster_changed_near(frames, value, window=0.6) or is_scene_boundary(value)
        if current_span < min_segment and merged_span <= soft_max and not strong_boundary:
            continue
        compact.append(value)
    boundaries = sorted(set(round(value, 3) for value in compact))

    merged = [boundaries[0]]
    for value in boundaries[1:]:
        if value - merged[-1] < 0.7 and value != end and not is_scene_boundary(value):
            continue
        if value - merged[-1] > soft_max:
            gap = value - merged[-1]
            parts = int(math.ceil(gap / target_seconds))
            left = merged[-1]
            for index in range(1, parts):
                candidate = left + gap * index / parts
                if candidate - merged[-1] >= 0.7:
                    merged.append(round(candidate, 3))
        merged.append(value)
    boundaries = sorted(set(round(value, 3) for value in merged))
    return boundaries if len(boundaries) >= 2 else [start, end]


def build_event_timeline_nodes(
    item: Dict[str, Any],
    format_time,
    target_seconds: float = 4.0,
    max_nodes: int = 720,
) -> List[Dict[str, Any]]:
    """Build a local, Jiying-style event index for AI recognition.

    The node list is a compact guide for the model. It does not replace raw
    frame, ASR, OCR, or scene evidence kept elsewhere.
    """
    item = item or {}
    clip = item.get("clip") or {}
    bucket_index = int(item.get("index", 0) or 0)
    start = _safe_float(clip.get("start_time"))
    end = max(_safe_float(clip.get("end_time"), start), start)
    if end <= start:
        return []
    frames = []
    for source_item in item.get("source_clip_payloads") or []:
        if not isinstance(source_item, dict):
            continue
        source_index = int(source_item.get("index", 0) or 0)
        for info in source_item.get("frame_infos") or []:
            if not isinstance(info, dict):
                continue
            copied = dict(info)
            copied.setdefault("source_clip_index", source_index)
            frames.append(copied)
    if not frames:
        frames = list(item.get("frame_infos") or [])
    frames = sorted(frames, key=lambda info: _safe_float((info or {}).get("time")))
    source = list(item.get("source_clip_summary") or [])
    audio_blocks = _extract_timed_blocks(item.get("audio_text"), "asr")
    ocr_blocks = _extract_timed_blocks(item.get("subtitle_text"), "ocr")

    span = max(end - start, 1.0)
    scenes = [
        scene
        for scene in list(clip.get("scenes") or [])
        if isinstance(scene, dict)
    ]
    boundaries = _build_shot_boundaries(
        start,
        end,
        frames,
        audio_blocks,
        ocr_blocks,
        scenes,
        target_seconds,
        max_nodes,
    )
    nodes = []
    last_cluster = None
    for sequence in range(len(boundaries) - 1):
        node_start = max(start, boundaries[sequence])
        node_end = min(end, boundaries[sequence + 1])
        if node_end <= node_start:
            continue
        node_frames = _select_event_frames(frames, node_start, node_end, limit=4)
        node_audio = [
            block for block in audio_blocks
            if _block_belongs_to_window(block, node_start, node_end, margin=0.08)
        ][:3]
        node_ocr = [
            block for block in ocr_blocks
            if _block_belongs_to_window(block, node_start, node_end, margin=0.08)
        ][:3]
        node_scenes = []
        for scene_index, scene in enumerate(scenes, 1):
            scene_start = _safe_float(scene.get("start_time"), start)
            scene_end = max(_safe_float(scene.get("end_time"), scene_start), scene_start)
            overlap = min(node_end, scene_end) - max(node_start, scene_start)
            if overlap < 0.12:
                continue
            node_scenes.append(
                {
                    "index": scene_index,
                    "start": round(scene_start, 3),
                    "end": round(scene_end, 3),
                    "duration": round(max(scene_end - scene_start, 0.0), 3),
                }
            )
        clusters = [int(frame.get("cluster", 0) or 0) for frame in node_frames if int(frame.get("cluster", 0) or 0)]
        cluster_change = bool(clusters and clusters[0] != last_cluster)
        if clusters:
            last_cluster = clusters[-1]
        source_indexes = _source_clip_indexes_for_window(source, node_start, node_end)
        dialogue_lines = []
        for block in node_audio:
            dialogue_lines.extend(str(line or "").strip() for line in block.get("lines", []) if str(line or "").strip())
        ocr_lines = []
        for block in node_ocr:
            ocr_lines.extend(str(line or "").strip() for line in block.get("lines", []) if str(line or "").strip())
        shot_boundary = bool(node_scenes)
        short_shot = any(float(scene.get("duration", 0.0) or 0.0) <= 1.5 for scene in node_scenes)
        if dialogue_lines and (cluster_change or shot_boundary):
            kind = "mixed"
        elif dialogue_lines:
            kind = "dialogue"
        elif cluster_change or len(set(clusters)) > 1 or shot_boundary:
            kind = "visual_change"
        else:
            kind = "source_clip"
        event_id = f"B{bucket_index:03d}-E{sequence + 1:03d}" if bucket_index else f"E{sequence + 1:03d}"
        summary_parts = [
            f"{format_time(node_start)}->{format_time(node_end)}",
            f"source:{','.join(str(index) for index in source_indexes[:6]) or 'none'}",
        ]
        if dialogue_lines:
            summary_parts.append("ASR:" + _truncate_text(" / ".join(dialogue_lines[:2]), 150))
        if clusters:
            summary_parts.append("visual_cluster:" + ",".join(str(value) for value in sorted(set(clusters))[:4]))
        if node_scenes:
            summary_parts.append(
                "shots:" + ",".join(str(scene["index"]) for scene in node_scenes[:6])
            )
        if ocr_lines:
            summary_parts.append("OCR_low:" + _truncate_text(" / ".join(ocr_lines[:2]), 120))
        nodes.append(
            {
                "event_id": event_id,
                "bucket_index": bucket_index,
                "sequence": sequence + 1,
                "kind": kind,
                "start": round(node_start, 3),
                "end": round(max(node_end, node_start), 3),
                "start_text": format_time(node_start),
                "end_text": format_time(max(node_end, node_start)),
                "source_clip_indexes": source_indexes,
                "frame_refs": node_frames,
                "scene_refs": node_scenes,
                "visual_cluster_change": cluster_change,
                "visual_observation_required": bool(node_frames or node_scenes),
                "short_visual_observation_required": short_shot,
                "dialogue_asr": [_truncate_text(line, 160) for line in dialogue_lines[:6]],
                "ocr_check_low": [_truncate_text(line, 120) for line in ocr_lines[:4]],
                "summary": " | ".join(summary_parts),
                "evidence_weight": "vision_asr_primary_ocr_low",
            }
        )
    return nodes


class SemanticVisionEngine:
    """Extract local semantic-ish image embeddings.

    Priority:
    1. OpenCLIP/OpenAI CLIP if the package and local weights are available.
    2. Torchvision feature model if packaged.
    3. OpenCV color/edge/layout features as deterministic fallback.
    """

    def __init__(self, cache_dir: Optional[Path] = None):
        self.cache_dir = Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "shuying_ai" / "semantic_vision"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._backend = None
        self._backend_name = ""
        self._model_bundle = None
        self._status = None

    def status(self) -> Dict[str, Any]:
        if self._status is None:
            self._status = self._probe_backend()
        return dict(self._status)

    def _probe_backend(self) -> Dict[str, Any]:
        transformers_dir = self._find_transformers_clip_dir()
        if transformers_dir is not None:
            try:
                spec = __import__("importlib.util").util.find_spec("transformers")
            except Exception:
                spec = None
            if spec is not None:
                return {
                    "available": True,
                    "backend": "transformers_clip",
                    "version": SEMANTIC_VISION_VERSION,
                    "mode": "semantic_model",
                    "weight": str(transformers_dir),
                    "note": "本地 Transformers CLIP 模型目录可用，优先离线生成视觉语义向量。",
                }
        local_weight = self._find_local_clip_weight()
        for name in ("open_clip", "clip"):
            try:
                spec = __import__("importlib.util").util.find_spec(name)
            except Exception:
                spec = None
            if spec is not None and (name == "clip" or local_weight is not None or os.environ.get("SHUYING_ALLOW_CLIP_DOWNLOAD", "").strip().lower() in {"1", "true", "yes", "on"}):
                return {
                    "available": True,
                    "backend": name,
                    "version": SEMANTIC_VISION_VERSION,
                    "mode": "semantic_model",
                    "weight": str(local_weight or os.environ.get("SHUYING_CLIP_PRETRAINED", "auto")),
                    "note": "本地视觉语义模型可用，优先使用模型向量做关键帧聚类。",
                }
        try:
            spec = __import__("importlib.util").util.find_spec("torchvision")
        except Exception:
            spec = None
        if spec is not None:
            return {
                "available": True,
                "backend": "torchvision",
                "version": SEMANTIC_VISION_VERSION,
                "mode": "vision_model_runtime",
                "note": "检测到 torchvision，本地视觉模型运行时可用；未找到 CLIP 权重时回退稳定视觉特征。",
            }
        return {
            "available": False,
            "backend": "opencv_fallback",
            "version": SEMANTIC_VISION_VERSION,
            "mode": "light_features",
            "note": "未检测到可直接加载的 CLIP/open_clip，本地使用颜色、边缘和布局特征保底。",
        }

    def _cache_key(self, image_path: Path) -> str:
        try:
            stat = image_path.stat()
            source = f"{image_path.resolve()}|{stat.st_size}|{getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1e9))}"
        except OSError:
            source = str(image_path)
        return hashlib.sha1((SEMANTIC_VISION_VERSION + "|" + source).encode("utf-8", errors="ignore")).hexdigest()

    def extract(self, image_path: Any) -> Optional[Dict[str, Any]]:
        path = Path(str(image_path or ""))
        if not path.exists():
            return None
        cache_path = self.cache_dir / f"{self._cache_key(path)}.json"
        try:
            if cache_path.exists():
                payload = json.loads(cache_path.read_text(encoding="utf-8"))
                if payload.get("version") == SEMANTIC_VISION_VERSION and payload.get("vector"):
                    return payload
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        payload = self._extract_model_features(path) or self._extract_light_features(path)
        if payload:
            try:
                temp_path = cache_path.with_suffix(f".{os.getpid()}.tmp")
                temp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                os.replace(temp_path, cache_path)
            except OSError:
                pass
        return payload

    def _find_local_clip_weight(self) -> Optional[Path]:
        env_path = os.environ.get("SHUYING_CLIP_WEIGHT", "").strip()
        candidates = [Path(env_path)] if env_path else []
        for root in _runtime_candidates("extra_resources", "models", "clip"):
            candidates.extend(
                [
                    root / "open_clip_pytorch_model.bin",
                    root / "pytorch_model.bin",
                    root / "model.safetensors",
                    root / "ViT-B-32.pt",
                    root / "RN50.pt",
                ]
            )
            if root.exists():
                candidates.extend(list(root.glob("*.pt")))
                candidates.extend(list(root.glob("*.bin")))
                candidates.extend(list(root.glob("*.safetensors")))
        for path in candidates:
            try:
                if path and path.exists() and path.is_file() and path.stat().st_size > 1024 * 1024:
                    return path
            except OSError:
                continue
        return None

    def _extract_model_features(self, image_path: Path) -> Optional[Dict[str, Any]]:
        status = self.status()
        if status.get("mode") != "semantic_model":
            return None
        backend = str(status.get("backend") or "")
        if backend == "transformers_clip":
            return self._extract_transformers_clip_features(image_path)
        if backend == "open_clip":
            return self._extract_open_clip_features(image_path)
        if backend == "clip":
            return self._extract_openai_clip_features(image_path)
        return None

    def _find_transformers_clip_dir(self) -> Optional[Path]:
        env_path = os.environ.get("SHUYING_CLIP_MODEL_DIR", "").strip()
        candidates = [Path(env_path)] if env_path else []
        for root in _runtime_candidates("extra_resources", "models", "clip"):
            candidates.extend([root, root / "clip-vit-base-patch32", root / "openai_clip-vit-base-patch32"])
        for path in candidates:
            try:
                if not path or not path.exists() or not path.is_dir():
                    continue
                names = {child.name for child in path.iterdir()}
                if "config.json" in names and ("preprocessor_config.json" in names or "processor_config.json" in names):
                    if any(name in names for name in ("pytorch_model.bin", "model.safetensors", "open_clip_pytorch_model.bin")):
                        return path
            except OSError:
                continue
        return None

    def _select_torch_device(self):
        import torch

        if os.environ.get("SHUYING_FORCE_CPU_VISION", "").strip().lower() in {"1", "true", "yes", "on"}:
            return "cpu"
        return "cuda" if getattr(torch, "cuda", None) is not None and torch.cuda.is_available() else "cpu"

    def _extract_open_clip_features(self, image_path: Path) -> Optional[Dict[str, Any]]:
        try:
            import open_clip
            import torch
            from PIL import Image
        except Exception:
            return None
        try:
            if self._model_bundle is None or self._backend_name != "open_clip":
                device = self._select_torch_device()
                model_name = os.environ.get("SHUYING_CLIP_MODEL", "ViT-B-32").strip() or "ViT-B-32"
                weight_path = self._find_local_clip_weight()
                pretrained = str(weight_path) if weight_path else os.environ.get("SHUYING_CLIP_PRETRAINED", "").strip()
                if not pretrained:
                    if os.environ.get("SHUYING_ALLOW_CLIP_DOWNLOAD", "").strip().lower() in {"1", "true", "yes", "on"}:
                        pretrained = "laion2b_s34b_b79k"
                    else:
                        return None
                model, _, preprocess = open_clip.create_model_and_transforms(model_name, pretrained=pretrained, device=device)
                model.eval()
                self._model_bundle = (model, preprocess, device, pretrained)
                self._backend_name = "open_clip"
            model, preprocess, device, pretrained = self._model_bundle
            image = Image.open(image_path).convert("RGB")
            tensor = preprocess(image).unsqueeze(0).to(device)
            with torch.no_grad():
                features = model.encode_image(tensor)
                features = features / features.norm(dim=-1, keepdim=True)
            vector = features.detach().cpu().numpy().astype("float32")[0].tolist()
            return {
                "version": SEMANTIC_VISION_VERSION,
                "backend": "open_clip",
                "mode": "semantic_model",
                "model": os.environ.get("SHUYING_CLIP_MODEL", "ViT-B-32"),
                "weight": str(pretrained),
                "vector": _normalize_vector(vector),
                "signature": stable_signature(vector, "open_clip"),
            }
        except Exception:
            return None

    def _extract_transformers_clip_features(self, image_path: Path) -> Optional[Dict[str, Any]]:
        try:
            import torch
            from PIL import Image
            from transformers import CLIPModel, CLIPProcessor
        except Exception:
            return None
        try:
            model_dir = self._find_transformers_clip_dir()
            if model_dir is None:
                return None
            if self._model_bundle is None or self._backend_name != "transformers_clip":
                device = self._select_torch_device()
                model = CLIPModel.from_pretrained(str(model_dir), local_files_only=True)
                processor = CLIPProcessor.from_pretrained(str(model_dir), local_files_only=True)
                model.to(device)
                model.eval()
                self._model_bundle = (model, processor, device, str(model_dir))
                self._backend_name = "transformers_clip"
            model, processor, device, model_path = self._model_bundle
            image = Image.open(image_path).convert("RGB")
            inputs = processor(images=image, return_tensors="pt")
            inputs = {key: value.to(device) for key, value in inputs.items()}
            with torch.no_grad():
                features = model.get_image_features(**inputs)
                features = features / features.norm(dim=-1, keepdim=True)
            vector = features.detach().cpu().numpy().astype("float32")[0].tolist()
            return {
                "version": SEMANTIC_VISION_VERSION,
                "backend": "transformers_clip",
                "mode": "semantic_model",
                "model": model_path,
                "vector": _normalize_vector(vector),
                "signature": stable_signature(vector, "transformers_clip"),
            }
        except Exception:
            return None
    def _extract_openai_clip_features(self, image_path: Path) -> Optional[Dict[str, Any]]:
        try:
            import clip
            import torch
            from PIL import Image
        except Exception:
            return None
        try:
            if self._model_bundle is None or self._backend_name != "clip":
                device = self._select_torch_device()
                model_name = os.environ.get("SHUYING_OPENAI_CLIP_MODEL", "ViT-B/32").strip() or "ViT-B/32"
                model, preprocess = clip.load(model_name, device=device)
                model.eval()
                self._model_bundle = (model, preprocess, device, model_name)
                self._backend_name = "clip"
            model, preprocess, device, model_name = self._model_bundle
            image = preprocess(Image.open(image_path).convert("RGB")).unsqueeze(0).to(device)
            with torch.no_grad():
                features = model.encode_image(image)
                features = features / features.norm(dim=-1, keepdim=True)
            vector = features.detach().cpu().numpy().astype("float32")[0].tolist()
            return {
                "version": SEMANTIC_VISION_VERSION,
                "backend": "clip",
                "mode": "semantic_model",
                "model": model_name,
                "vector": _normalize_vector(vector),
                "signature": stable_signature(vector, "clip"),
            }
        except Exception:
            return None

    def _extract_light_features(self, image_path: Path) -> Optional[Dict[str, Any]]:
        try:
            import cv2
            import numpy as np
        except Exception:
            return None
        try:
            image = cv2.imdecode(np.fromfile(str(image_path), dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                image = cv2.imread(str(image_path))
            if image is None:
                return None
            resized = cv2.resize(image, (160, 90), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
            lab = cv2.cvtColor(resized, cv2.COLOR_BGR2LAB)
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
            hist_h = cv2.calcHist([hsv], [0], None, [32], [0, 180]).flatten()
            hist_s = cv2.calcHist([hsv], [1], None, [24], [0, 256]).flatten()
            hist_v = cv2.calcHist([hsv], [2], None, [16], [0, 256]).flatten()
            lab_small = cv2.resize(lab, (8, 5), interpolation=cv2.INTER_AREA).astype("float32").flatten() / 255.0
            gray_small = cv2.resize(gray, (16, 9), interpolation=cv2.INTER_AREA).astype("float32").flatten() / 255.0
            edges = cv2.Canny(gray, 60, 140)
            edge_small = cv2.resize(edges, (16, 9), interpolation=cv2.INTER_AREA).astype("float32").flatten() / 255.0
            face_count = 0
            face_area_ratio = 0.0
            try:
                cascade_path = Path(getattr(cv2.data, "haarcascades", "")) / "haarcascade_frontalface_default.xml"
                if cascade_path.exists():
                    detector = cv2.CascadeClassifier(str(cascade_path))
                    faces = detector.detectMultiScale(gray, 1.1, 4, minSize=(18, 18))
                    face_count = int(len(faces))
                    if face_count:
                        face_area_ratio = float(sum(w * h for (_x, _y, w, h) in faces)) / float(gray.shape[0] * gray.shape[1])
            except Exception:
                face_count = 0
                face_area_ratio = 0.0
            vector = np.concatenate(
                [
                    hist_h.astype("float32"),
                    hist_s.astype("float32"),
                    hist_v.astype("float32"),
                    lab_small,
                    gray_small,
                    edge_small,
                    np.array([face_count / 8.0, face_area_ratio], dtype="float32"),
                ]
            )
            vector = np.asarray(_normalize_vector(vector.tolist()), dtype="float32")
            brightness = float(gray.mean()) / 255.0
            edge_density = float((edges > 0).mean())
            colorfulness = float(np.std(resized[:, :, 0]) + np.std(resized[:, :, 1]) + np.std(resized[:, :, 2])) / 255.0
            status = self.status()
            return {
                "version": SEMANTIC_VISION_VERSION,
                "backend": status.get("backend") or "opencv_fallback",
                "mode": status.get("mode") or "light_features",
                "vector": vector.tolist(),
                "signature": stable_signature(vector.tolist(), "vision"),
                "brightness": round(brightness, 4),
                "edge_density": round(edge_density, 4),
                "colorfulness": round(colorfulness, 4),
                "face_count": face_count,
                "face_area_ratio": round(face_area_ratio, 4),
            }
        except Exception:
            return None


class SpeakerTrackEngine:
    """Build stable speaker tracks from ASR segments.

    Heavy speaker embedding models are optional. The default path still helps:
    it keeps deterministic speaker labels across adjacent ASR groups using time,
    text turn-taking and simple audio energy signatures when a wav is provided.
    """

    def __init__(self, cache_dir: Optional[Path] = None):
        self.cache_dir = Path(cache_dir) if cache_dir else Path(tempfile.gettempdir()) / "shuying_ai" / "speaker_tracks"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def status(self) -> Dict[str, Any]:
        available = []
        for name in ("resemblyzer", "speechbrain", "modelscope"):
            try:
                spec = __import__("importlib.util").util.find_spec(name)
            except Exception:
                spec = None
            if spec is not None:
                available.append(name)
        return {
            "version": SPEAKER_TRACK_VERSION,
            "available": True,
            "model_runtimes": available,
            "backends": ["rule_energy_fallback"],
            "mode": "continuity_fallback",
            "note": "使用内置 ASR 连续说话人轨迹；深度声纹库仅作为后续可替换增强运行时。",
        }

    def annotate_segments(self, audio_segments: Sequence[Dict[str, Any]], audio_path: Any = None) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        segments = [dict(item) for item in audio_segments or [] if isinstance(item, dict)]
        if not segments:
            return [], {"version": SPEAKER_TRACK_VERSION, "enabled": False, "speaker_count": 0}
        segments.sort(key=lambda item: (_safe_float(item.get("start")), _safe_float(item.get("end"))))
        wav_samples = self._load_wav_samples(audio_path)
        tracks: List[Dict[str, Any]] = []
        annotated = []
        for item in segments:
            start = _safe_float(item.get("start"))
            end = max(_safe_float(item.get("end"), start), start)
            text = str(item.get("text") or "").strip()
            declared = str(item.get("speaker") or item.get("role") or "").strip()
            signature = self._segment_signature(wav_samples, start, end, text)
            track_index, distance = self._assign_track(tracks, signature, start, end, declared)
            label = declared or f"声纹{track_index:02d}"
            copied = dict(item)
            copied["speaker_track"] = track_index
            copied["speaker"] = declared or label
            copied["speaker_hint"] = label
            copied["speaker_confidence"] = round(max(0.35, min(0.92, 1.0 - distance)), 3)
            copied["speaker_track_version"] = SPEAKER_TRACK_VERSION
            annotated.append(copied)
        meta = {
            "version": SPEAKER_TRACK_VERSION,
            "enabled": True,
            "speaker_count": len(tracks),
            "mode": self.status().get("mode"),
            "tracks": [
                {
                    "track": int(track.get("id", 0)),
                    "segments": int(track.get("segments", 0)),
                    "start": round(float(track.get("start", 0.0)), 3),
                    "end": round(float(track.get("end", 0.0)), 3),
                }
                for track in tracks
            ],
        }
        return annotated, meta

    def _load_wav_samples(self, audio_path: Any) -> Optional[Tuple[int, List[float]]]:
        path = Path(str(audio_path or ""))
        if not path.exists() or path.suffix.lower() != ".wav":
            return None
        try:
            with wave.open(str(path), "rb") as wav:
                channels = wav.getnchannels()
                sample_width = wav.getsampwidth()
                framerate = wav.getframerate()
                frames = wav.readframes(wav.getnframes())
            if sample_width != 2 or not frames:
                return None
            import struct
            values = struct.unpack("<" + "h" * (len(frames) // 2), frames)
            if channels > 1:
                mono = []
                for index in range(0, len(values), channels):
                    mono.append(sum(values[index:index + channels]) / max(channels, 1) / 32768.0)
            else:
                mono = [value / 32768.0 for value in values]
            return framerate, mono
        except Exception:
            return None

    def _segment_signature(self, wav_samples: Optional[Tuple[int, List[float]]], start: float, end: float, text: str) -> List[float]:
        duration = max(end - start, 0.05)
        features = [min(duration / 12.0, 1.0), len(text) / 80.0]
        if wav_samples:
            sample_rate, samples = wav_samples
            left = max(int(start * sample_rate), 0)
            right = min(max(int(end * sample_rate), left + 1), len(samples))
            window = samples[left:right]
            if window:
                abs_values = [abs(value) for value in window]
                energy = sum(value * value for value in window) / len(window)
                mean_abs = sum(abs_values) / len(abs_values)
                peak = max(abs_values)
                zero_cross = 0
                last = window[0]
                for value in window[1:]:
                    if (last < 0 <= value) or (last >= 0 > value):
                        zero_cross += 1
                    last = value
                features.extend([math.sqrt(max(energy, 0.0)), mean_abs, peak, zero_cross / max(len(window), 1)])
        if len(features) < 6:
            digest = hashlib.sha1(text.encode("utf-8", errors="ignore")).digest()
            features.extend([byte / 255.0 for byte in digest[: 6 - len(features)]])
        return _normalize_vector(features[:6])

    def _assign_track(self, tracks: List[Dict[str, Any]], signature: List[float], start: float, end: float, declared: str) -> Tuple[int, float]:
        if declared:
            for track in tracks:
                if track.get("declared") == declared:
                    self._update_track(track, signature, start, end)
                    return int(track["id"]), 0.08
        best_track = None
        best_distance = 1.0
        for track in tracks:
            distance = cosine_distance(track.get("center"), signature)
            gap = max(start - float(track.get("end", start)), 0.0)
            if gap > 45.0:
                distance += min(gap / 240.0, 0.25)
            if distance < best_distance:
                best_distance = distance
                best_track = track
        if best_track is None or best_distance > 0.34:
            track = {
                "id": len(tracks) + 1,
                "center": list(signature),
                "segments": 1,
                "start": start,
                "end": end,
                "declared": declared,
            }
            tracks.append(track)
            return int(track["id"]), 0.35
        self._update_track(best_track, signature, start, end)
        return int(best_track["id"]), best_distance

    def _update_track(self, track: Dict[str, Any], signature: List[float], start: float, end: float) -> None:
        old = track.get("center") or signature
        count = max(int(track.get("segments", 1) or 1), 1)
        merged = [(float(a) * count + float(b)) / (count + 1) for a, b in zip(old, signature)]
        track["center"] = _normalize_vector(merged)
        track["segments"] = count + 1
        track["start"] = min(float(track.get("start", start)), start)
        track["end"] = max(float(track.get("end", end)), end)


def build_story_structure_card(
    item: Dict[str, Any],
    format_time,
    max_source_clips: int = 18,
    max_audio_groups: int = 12,
) -> Dict[str, Any]:
    clip = item.get("clip") or {}
    start = _safe_float(clip.get("start_time"))
    end = max(_safe_float(clip.get("end_time"), start), start)
    frames = sorted(list(item.get("frame_infos") or []), key=lambda info: _safe_float((info or {}).get("time")))
    scenes = [scene for scene in list(clip.get("scenes") or []) if isinstance(scene, dict)]
    source = list(item.get("source_clip_summary") or [])[:max_source_clips]
    audio_lines = []
    for block in _extract_timed_blocks(item.get("audio_text"), "asr"):
        header = f"[{format_time(_safe_float(block.get('start')))} -> {format_time(_safe_float(block.get('end')))}]"
        for raw_line in block.get("lines") or []:
            line = str(raw_line or "").strip()
            if not line or _is_dialogue_noise_text(line, strong_only=True):
                continue
            audio_lines.append(f"{header} {line}")
            if len(audio_lines) >= max_audio_groups * 3:
                break
        if len(audio_lines) >= max_audio_groups * 3:
            break
    visual_events = []
    last_cluster = None
    for info in frames:
        cluster = int((info or {}).get("semantic_cluster") or (info or {}).get("visual_cluster") or 0)
        duplicate = bool((info or {}).get("semantic_duplicate") or (info or {}).get("visual_duplicate"))
        if duplicate and cluster == last_cluster:
            continue
        last_cluster = cluster
        visual_events.append(
            {
                "time": round(_safe_float((info or {}).get("time")), 3),
                "time_text": format_time(_safe_float((info or {}).get("time"))),
                "cluster": cluster,
                "reason": str((info or {}).get("semantic_reason") or (info or {}).get("visual_reason") or (info or {}).get("reason") or ""),
                "faces": int((info or {}).get("semantic_face_count") or (info or {}).get("visual_face_count") or 0),
                "priority": int((info or {}).get("priority", 1) or 1),
            }
        )
        if len(visual_events) >= 32:
            break
    return {
        "version": LOCAL_SENSING_VERSION,
        "time_range": {
            "start": round(start, 3),
            "end": round(end, 3),
            "start_text": format_time(start),
            "end_text": format_time(end),
        },
        "source_clip_count": int(item.get("source_clip_count", 0) or len(source) or 0),
        "source_clips": source,
        "visual_event_count": len(visual_events),
        "visual_events": visual_events,
        "scene_boundary_count": len(scenes),
        "visual_observation_required_count": sum(
            1
            for node in list(item.get("event_nodes") or [])
            if isinstance(node, dict) and node.get("visual_observation_required")
        ),
        "event_node_count": len(list(item.get("event_nodes") or [])),
        "event_nodes": list(item.get("event_nodes") or [])[:40],
        "dialogue_turns": audio_lines,
        "ocr_policy": "OCR/COR 只用于对白文字候选校对，不能覆盖 ASR、画面和本地结构卡。",
        "ai_instruction": "先按本地事件时间线理解事件推进，再看代表帧细节；对白归属优先 ASR 声纹轨迹和画面嘴型，不要用被称呼对象当说话人。",
    }

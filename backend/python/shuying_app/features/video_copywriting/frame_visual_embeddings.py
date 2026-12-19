# -*- coding: utf-8 -*-
"""Video copywriting visual embedding extraction and frame enrichment helpers."""

from __future__ import annotations

import concurrent.futures
import hashlib
import math
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from shuying_app.config import paths as modular_paths

_deps = {}
BASE_DIR = Path(".")
SemanticVisionEngine = None
VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA = 0.115
VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA = 0.035
VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA = 0.075
VIDEO_COPYWRITING_VISION_EMBED_VERSION = ""
local_sensing_cosine_distance = None



def configure_video_copywriting_frame_visual_embeddings_dependencies(**deps):
    global BASE_DIR, SemanticVisionEngine, VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA, VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA, VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA, VIDEO_COPYWRITING_VISION_EMBED_VERSION, local_sensing_cosine_distance
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    SemanticVisionEngine = deps.get("SemanticVisionEngine", SemanticVisionEngine)
    VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA", VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA", VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA", VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_VERSION = deps.get("VIDEO_COPYWRITING_VISION_EMBED_VERSION", VIDEO_COPYWRITING_VISION_EMBED_VERSION)
    local_sensing_cosine_distance = deps.get("local_sensing_cosine_distance", local_sensing_cosine_distance)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting frame evidence dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_video_frame_batch_extract_size(*args, **kwargs):
    return _dep("get_video_frame_batch_extract_size")(*args, **kwargs)


def get_video_frame_extract_workers(*args, **kwargs):
    return _dep("get_video_frame_extract_workers")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingFrameVisualEmbeddingsMixin:
    def build_video_copywriting_visual_embedding(self, frame_path):
        cached_embedding = self.load_video_copywriting_visual_embedding_cache(frame_path)
        if cached_embedding:
            return cached_embedding
        semantic = None
        embedding = None
        if SemanticVisionEngine is not None and os.environ.get("SHUYING_DISABLE_LOCAL_VISION_MODEL", "").strip().lower() not in {"1", "true", "yes", "on"}:
            try:
                engine_lock = getattr(self, "video_copywriting_local_vision_engine_lock", None)
                if engine_lock is None:
                    engine_lock = threading.Lock()
                    self.video_copywriting_local_vision_engine_lock = engine_lock
                with engine_lock:
                    if self.video_copywriting_local_vision_engine is None:
                        self.video_copywriting_local_vision_engine = SemanticVisionEngine(
                            cache_dir=modular_paths.runtime_state_dir() / "cache" / "semantic_vision"
                        )
                    semantic = self.video_copywriting_local_vision_engine.extract(frame_path)
                if semantic and semantic.get("vector"):
                    vector = [float(value) for value in semantic.get("vector") or []]
                    embedding = {
                        "version": semantic.get("version") or VIDEO_COPYWRITING_VISION_EMBED_VERSION,
                        "backend": semantic.get("backend") or "local_semantic",
                        "mode": semantic.get("mode") or "semantic",
                        "vector": vector,
                        "signature": semantic.get("signature", ""),
                        "brightness": semantic.get("brightness", 0.0),
                        "edge_density": semantic.get("edge_density", 0.0),
                        "colorfulness": semantic.get("colorfulness", 0.0),
                        "face_count": semantic.get("face_count", 0),
                        "face_area_ratio": semantic.get("face_area_ratio", 0.0),
                    }
                    self.save_video_copywriting_visual_embedding_cache(frame_path, embedding)
                    return embedding
            except Exception:
                semantic = None
        try:
            import cv2
            import numpy as np
        except Exception:
            return None
        try:
            image = cv2.imdecode(np.fromfile(str(frame_path), dtype=np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                image = cv2.imread(str(frame_path))
            if image is None:
                return None
            resized = cv2.resize(image, (96, 54), interpolation=cv2.INTER_AREA)
            hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
            hist_h = cv2.calcHist([hsv], [0], None, [24], [0, 180]).flatten()
            hist_s = cv2.calcHist([hsv], [1], None, [16], [0, 256]).flatten()
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
            small = cv2.resize(gray, (12, 8), interpolation=cv2.INTER_AREA).astype("float32")
            edge = cv2.Canny(gray, 60, 140)
            edge_small = cv2.resize(edge, (12, 8), interpolation=cv2.INTER_AREA).astype("float32")
            vector = np.concatenate(
                [
                    hist_h.astype("float32"),
                    hist_s.astype("float32"),
                    (small.flatten() / 255.0),
                    (edge_small.flatten() / 255.0),
                ]
            )
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm
            signature_source = ",".join(f"{value:.4f}" for value in vector[:64])
            signature = hashlib.sha1(signature_source.encode("utf-8", errors="ignore")).hexdigest()[:16]
            embedding = {
                "version": VIDEO_COPYWRITING_VISION_EMBED_VERSION,
                "backend": "opencv_fallback",
                "mode": "light_features",
                "vector": vector.tolist(),
                "signature": signature,
                "brightness": round(float(gray.mean()) / 255.0, 4),
                "edge_density": round(float((edge > 0).mean()), 4),
            }
            self.save_video_copywriting_visual_embedding_cache(frame_path, embedding)
            return embedding
        except Exception:
            return None

    def compute_video_copywriting_visual_distance(self, left, right):
        try:
            left_vector = (left or {}).get("vector") or []
            right_vector = (right or {}).get("vector") or []
            if not left_vector or not right_vector or len(left_vector) != len(right_vector):
                return 1.0
            if local_sensing_cosine_distance is not None:
                return local_sensing_cosine_distance(left_vector, right_vector)
            dot = sum(float(a) * float(b) for a, b in zip(left_vector, right_vector))
            return round(max(0.0, min(1.0, 1.0 - dot)), 4)
        except Exception:
            return 1.0

    def enrich_video_copywriting_frames_with_visual_embeddings(self, frame_infos, task_id=None, clip_index=0):
        frames = sorted(list(frame_infos or []), key=lambda item: float((item or {}).get("time", 0.0) or 0.0))
        if not frames:
            return []
        if os.environ.get("SHUYING_DISABLE_VISUAL_EMBED", "").strip().lower() in {"1", "true", "yes", "on"}:
            return frames
        embeddings = []
        for info in frames:
            if task_id is not None and task_id != self.video_copywriting_task_id:
                return frames
            embedding = self.build_video_copywriting_visual_embedding((info or {}).get("path"))
            embeddings.append(embedding)
        cluster_centers = []
        last_embedding = None
        enriched = []
        for info, embedding in zip(frames, embeddings):
            item = dict(info or {})
            if not embedding:
                item.setdefault("visual_embed_version", VIDEO_COPYWRITING_VISION_EMBED_VERSION)
                item.setdefault("visual_embedding_status", "unavailable")
                enriched.append(item)
                continue
            if last_embedding:
                visual_delta = self.compute_video_copywriting_visual_distance(last_embedding, embedding)
            else:
                visual_delta = 1.0
            cluster_id = 0
            best_distance = 1.0
            for candidate_index, center in enumerate(cluster_centers, 1):
                distance = self.compute_video_copywriting_visual_distance(center, embedding)
                if distance < best_distance:
                    best_distance = distance
                    cluster_id = candidate_index
            if not cluster_id or best_distance >= VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA:
                cluster_centers.append(embedding)
                cluster_id = len(cluster_centers)
                best_distance = 0.0
            duplicate = visual_delta < VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA
            changed = visual_delta >= VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA
            reason_parts = []
            if changed:
                reason_parts.append("本地视觉特征变化")
            if duplicate:
                reason_parts.append("相邻画面高度相似")
            if cluster_id:
                reason_parts.append(f"视觉簇{cluster_id}")
            item.update(
                {
                    "visual_embed_version": VIDEO_COPYWRITING_VISION_EMBED_VERSION,
                    "visual_signature": embedding.get("signature", ""),
                    "visual_delta": visual_delta,
                    "visual_duplicate": duplicate,
                    "visual_cluster": cluster_id,
                    "visual_cluster_distance": round(float(best_distance or 0.0), 4),
                    "visual_brightness": embedding.get("brightness", 0.0),
                    "visual_edge_density": embedding.get("edge_density", 0.0),
                    "semantic_embed_version": embedding.get("version") or VIDEO_COPYWRITING_VISION_EMBED_VERSION,
                    "semantic_backend": embedding.get("backend") or "opencv_fallback",
                    "semantic_mode": embedding.get("mode") or "light_features",
                    "semantic_signature": embedding.get("signature", ""),
                    "semantic_delta": visual_delta,
                    "semantic_duplicate": duplicate,
                    "semantic_cluster": cluster_id,
                    "semantic_cluster_distance": round(float(best_distance or 0.0), 4),
                    "semantic_colorfulness": embedding.get("colorfulness", 0.0),
                    "semantic_face_count": int(embedding.get("face_count", 0) or 0),
                    "semantic_face_area_ratio": embedding.get("face_area_ratio", 0.0),
                    "visual_reason": "；".join(reason_parts) if reason_parts else "本地视觉特征稳定",
                    "semantic_reason": "；".join(reason_parts) if reason_parts else "本地视觉语义稳定",
                }
            )
            priority = int(item.get("priority", 1) or 1)
            if changed and priority < 3:
                item["priority"] = 3
            if duplicate and priority <= 1:
                item["priority"] = 1
            enriched.append(item)
            last_embedding = embedding
        if clip_index and os.environ.get("SHUYING_DEBUG_VISUAL_EMBED_PROGRESS", "").strip().lower() in {"1", "true", "yes", "on"}:
            changed_count = sum(1 for item in enriched if float(item.get("visual_delta", 0.0) or 0.0) >= VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA)
            duplicate_count = sum(1 for item in enriched if item.get("visual_duplicate"))
            cache_hit_count = sum(1 for embedding in embeddings if isinstance(embedding, dict) and embedding.get("cache_hit"))
            self.append_video_copywriting_backend_progress(
                "本地视觉特征",
                None,
                f"片段 {clip_index} | 视觉簇 {len(cluster_centers)} | 变化帧 {changed_count} | 近重复 {duplicate_count} | 缓存 {cache_hit_count}/{len(embeddings)}",
                task_id=task_id,
                task_key="visual-embed-detail",
            )
        return enriched

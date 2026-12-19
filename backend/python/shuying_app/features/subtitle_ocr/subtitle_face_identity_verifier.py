# -*- coding: utf-8 -*-
"""Fail-closed local face verification for subtitle speaker names."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


SUBTITLE_FACE_IDENTITY_VERIFIER_VERSION = "subtitle-face-identity-verifier-v2"
DEFAULT_MIN_SIMILARITY = 0.363
DEFAULT_MIN_MATCHED_FRAMES = 2
DEFAULT_MIN_REFERENCE_CLIPS = 2
_FACE_DETECTION_MODEL = "face_detection_yunet_2023mar.onnx"
_FACE_RECOGNITION_MODEL = "face_recognition_sface_2021dec.onnx"


def _cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return -1.0
    numerator = sum(float(a) * float(b) for a, b in zip(left, right))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if left_norm <= 0.0 or right_norm <= 0.0:
        return -1.0
    return numerator / (left_norm * right_norm)


def evaluate_face_identity_matches(
    reference_embeddings: Sequence[Sequence[float]],
    target_embeddings: Sequence[Sequence[float]],
    *,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    min_matched_frames: int = DEFAULT_MIN_MATCHED_FRAMES,
) -> dict[str, Any]:
    """Require the same reference face in at least two target frames."""

    return evaluate_face_identity_frame_matches(
        reference_embeddings,
        [[embedding] for embedding in target_embeddings],
        min_similarity=min_similarity,
        min_matched_frames=min_matched_frames,
    )


def evaluate_face_identity_frame_matches(
    reference_embeddings: Sequence[Sequence[float]],
    target_frame_embeddings: Sequence[Sequence[Sequence[float]]],
    *,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    min_matched_frames: int = DEFAULT_MIN_MATCHED_FRAMES,
) -> dict[str, Any]:
    """Compare every detected face while counting evidence once per frame."""

    usable_frames = [list(frame) for frame in target_frame_embeddings if frame]
    similarities = [
        max(
            (
                _cosine_similarity(target, reference)
                for target in frame
                for reference in reference_embeddings
            ),
            default=-1.0,
        )
        for frame in usable_frames
    ]
    required = max(1, int(min_matched_frames))
    matched = sum(value >= float(min_similarity) for value in similarities)
    return {
        "accepted": len(usable_frames) >= required and matched >= required,
        "checkedFrameCount": len(usable_frames),
        "detectedFaceCount": sum(len(frame) for frame in usable_frames),
        "matchedFrameCount": matched,
        "maxSimilarity": round(max(similarities), 4) if similarities else None,
        "similarities": [round(value, 4) for value in similarities],
    }


def select_stable_reference_embeddings(
    samples: Sequence[tuple[str, Sequence[float]]],
    *,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    min_source_clips: int = DEFAULT_MIN_REFERENCE_CLIPS,
) -> list[list[float]]:
    """Keep the face cluster repeated across the most independent clips."""

    return [
        embedding
        for _source_id, embedding in _select_stable_reference_samples(
            samples,
            min_similarity=min_similarity,
            min_source_clips=min_source_clips,
        )
    ]


def _select_stable_reference_samples(
    samples: Sequence[tuple[str, Sequence[float]]],
    *,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    min_source_clips: int = DEFAULT_MIN_REFERENCE_CLIPS,
) -> list[tuple[str, list[float]]]:
    """Return the selected embeddings with their source clip IDs."""

    if len(samples) < 2:
        return []
    components = [
        [
            index
            for index, (source_id, embedding) in enumerate(samples)
            if source_id != anchor_source
            and _cosine_similarity(anchor_embedding, embedding) >= float(min_similarity)
        ]
        for anchor_source, anchor_embedding in samples
    ]
    for index, component in enumerate(components):
        component.append(index)
    required_sources = max(2, int(min_source_clips))
    eligible = [
        indices
        for indices in components
        if len({samples[index][0] for index in indices}) >= required_sources
    ]
    if not eligible:
        return []
    selected = max(
        eligible,
        key=lambda indices: (
            len({samples[index][0] for index in indices}),
            len(indices),
        ),
    )
    return [(samples[index][0], list(samples[index][1])) for index in selected]


class _FaceEmbeddingExtractor:
    def __init__(self, model_root: Path):
        import cv2
        import numpy as np

        self.cv2 = cv2
        self.np = np
        # OpenCV's Windows filename overload passes narrow strings into the
        # ONNX importer, which corrupts models installed below a non-ASCII
        # directory.  Read with Python/NumPy's Unicode-safe filesystem path and
        # use OpenCV's documented in-memory overload instead.
        detector_model = np.fromfile(model_root / _FACE_DETECTION_MODEL, dtype=np.uint8)
        recognizer_model = np.fromfile(model_root / _FACE_RECOGNITION_MODEL, dtype=np.uint8)
        empty_config = np.empty(0, dtype=np.uint8)
        self.detector = cv2.FaceDetectorYN.create(
            "ONNX",
            detector_model,
            empty_config,
            (320, 320),
            0.6,
            0.3,
            5000,
        )
        self.recognizer = cv2.FaceRecognizerSF.create(
            "ONNX",
            recognizer_model,
            empty_config,
        )
        self._cache: dict[str, list[list[float]]] = {}

    def embeddings(self, frame_path: str) -> list[list[float]]:
        cache_key = str(Path(frame_path).resolve())
        if cache_key in self._cache:
            return self._cache[cache_key]
        encoded = self.np.fromfile(cache_key, dtype=self.np.uint8)
        image = self.cv2.imdecode(encoded, self.cv2.IMREAD_COLOR)
        if image is None:
            self._cache[cache_key] = []
            return []
        height, width = image.shape[:2]
        self.detector.setInputSize((width, height))
        _status, detections = self.detector.detect(image)
        result: list[list[float]] = []
        for face in ([] if detections is None else detections):
            face_width, face_height = float(face[2]), float(face[3])
            if min(face_width, face_height) < 32.0:
                continue
            if face_width * face_height / max(float(width * height), 1.0) < 0.003:
                continue
            try:
                aligned = self.recognizer.alignCrop(image, face)
                vector = self.recognizer.feature(aligned).reshape(-1).astype(self.np.float32)
            except self.cv2.error:
                continue
            norm = float(self.np.linalg.norm(vector))
            if norm > 0.0:
                result.append((vector / norm).tolist())
        self._cache[cache_key] = result
        return result


def _first_existing_model_root(candidates: Sequence[Path]) -> Path | None:
    for candidate in candidates:
        if (candidate / _FACE_DETECTION_MODEL).is_file() and (candidate / _FACE_RECOGNITION_MODEL).is_file():
            return candidate
    return None


def verify_subtitle_face_identity_decisions(
    decisions: Mapping[str, Any],
    reference_frame_paths_by_role: Mapping[str, Sequence[Any]],
    target_frame_paths_by_clip: Mapping[str, Sequence[str]],
    *,
    model_root_candidates: Sequence[Path],
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    min_matched_frames: int = DEFAULT_MIN_MATCHED_FRAMES,
) -> dict[str, Any]:
    """Validate model-proposed names against stable in-video face galleries."""

    model_root = _first_existing_model_root(model_root_candidates)
    report: dict[str, Any] = {
        "version": SUBTITLE_FACE_IDENTITY_VERIFIER_VERSION,
        "available": False,
        "model": "opencv-yunet-sface",
        "minSimilarity": float(min_similarity),
        "minMatchedFrames": max(1, int(min_matched_frames)),
        "references": {},
        "clips": {},
    }
    if model_root is None:
        report["reason"] = "model_assets_unavailable"
        return report
    try:
        extractor = _FaceEmbeddingExtractor(model_root)
    except Exception as error:
        report["reason"] = "verifier_load_failed"
        report["errorType"] = type(error).__name__
        return report

    try:
        reference_samples: dict[str, list[tuple[str, list[float]]]] = {}
        for role, items in reference_frame_paths_by_role.items():
            frames = [
                {
                    "clipId": str(item.get("clipId") or "").strip(),
                    "framePath": str(item.get("framePath") or "").strip(),
                }
                if isinstance(item, Mapping)
                else {"clipId": "", "framePath": str(item or "").strip()}
                for item in items
            ]
            samples: list[tuple[str, Sequence[float]]] = []
            for frame in frames:
                frame_path = frame["framePath"]
                if not frame_path:
                    continue
                source_id = frame["clipId"] or frame_path
                samples.extend((source_id, embedding) for embedding in extractor.embeddings(frame_path))
            stable = _select_stable_reference_samples(
                samples,
                min_similarity=min_similarity,
            )
            reference_samples[str(role)] = stable
            report["references"][str(role)] = {
                "frameCount": len(frames),
                "candidateEmbeddingCount": len(samples),
                "embeddingCount": len(stable),
                "sourceClipCount": len({source_id for source_id, _embedding in stable}),
                "reliable": bool(stable),
            }

        report["available"] = True
        for clip_id, raw_decision in decisions.items():
            if not isinstance(raw_decision, Mapping):
                continue
            role = str(raw_decision.get("identity") or "").strip()
            paths = [str(path) for path in target_frame_paths_by_clip.get(str(clip_id), []) if str(path or "").strip()]
            target_frames = [extractor.embeddings(path) for path in paths]
            references = [
                embedding
                for source_id, embedding in (reference_samples.get(role) or [])
                if source_id != str(clip_id)
            ]
            if not references:
                result = {
                    "accepted": False,
                    "identity": role,
                    "reason": "reference_face_not_detected",
                    "checkedFrameCount": sum(bool(frame) for frame in target_frames),
                    "detectedFaceCount": sum(len(frame) for frame in target_frames),
                    "matchedFrameCount": 0,
                    "maxSimilarity": None,
                    "similarities": [],
                }
            else:
                result = {
                    "identity": role,
                    "reason": "face_embedding_match",
                    **evaluate_face_identity_frame_matches(
                        references,
                        target_frames,
                        min_similarity=min_similarity,
                        min_matched_frames=min_matched_frames,
                    ),
                }
                if not result["accepted"]:
                    result["reason"] = (
                        "face_not_detected"
                        if result["checkedFrameCount"] < int(min_matched_frames)
                        else "face_embedding_mismatch"
                    )
            report["clips"][str(clip_id)] = result
    except Exception as error:
        report["available"] = False
        report["reason"] = "verifier_inference_failed"
        report["errorType"] = type(error).__name__
        report["clips"] = {}
    return report

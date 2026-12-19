# -*- coding: utf-8 -*-
"""TalkNet worker used to verify that the labelled face is actually speaking."""

from __future__ import annotations

import json
import math
import os
import sys
import traceback
from pathlib import Path


def _json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _cosine(left, right) -> float:
    import numpy as np

    return float(np.dot(left, right) / max(float(np.linalg.norm(left) * np.linalg.norm(right)), 1e-8))


def _is_subtitle_speaking_interval(mean_score: float, positive_fraction: float) -> bool:
    return float(positive_fraction) >= 0.25 and float(mean_score) >= -0.15


def _best_reference_identity(active_embedding, role_references, target_clip_id: str):
    best_identity = ""
    best_similarity = -1.0
    for role, items in (role_references or {}).items():
        references = [
            embedding
            for source_clip_id, embedding in items
            if str(source_clip_id or "") != str(target_clip_id or "")
        ]
        if not references:
            continue
        similarity = max(_cosine(active_embedding, reference) for reference in references)
        if similarity > best_similarity:
            best_identity = str(role or "")
            best_similarity = similarity
    return best_identity, best_similarity


def _best_static_role_identity(active_embedding, role_references, allowed_roles=None):
    allowed = {str(role) for role in (allowed_roles or []) if str(role or "").strip()}
    best_identity = ""
    best_similarity = -1.0
    for role, references in (role_references or {}).items():
        role_name = str(role or "").strip()
        if not role_name or (allowed and role_name not in allowed) or not references:
            continue
        similarity = max(_cosine(active_embedding, reference) for reference in references)
        if similarity > best_similarity:
            best_identity = role_name
            best_similarity = similarity
    return best_identity, best_similarity


def _load_audio(video_path: Path):
    import av
    import numpy as np

    container = av.open(str(video_path))
    stream = container.streams.audio[0]
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    chunks = []
    for frame in container.decode(stream):
        converted = resampler.resample(frame)
        for item in converted if isinstance(converted, list) else [converted]:
            if item is not None:
                chunks.append(item.to_ndarray().reshape(-1))
    container.close()
    return np.concatenate(chunks).astype(np.int16)


def _face_models(face_root: Path):
    import cv2
    import numpy as np

    detector_bytes = np.fromfile(face_root / "face_detection_yunet_2023mar.onnx", dtype=np.uint8)
    recognizer_bytes = np.fromfile(face_root / "face_recognition_sface_2021dec.onnx", dtype=np.uint8)
    empty = np.empty(0, dtype=np.uint8)
    return (
        cv2.FaceDetectorYN.create("ONNX", detector_bytes, empty, (320, 320), 0.6, 0.3, 5000),
        cv2.FaceRecognizerSF.create("ONNX", recognizer_bytes, empty),
    )


def _detections(image, detector, recognizer):
    import cv2
    import numpy as np

    height, width = image.shape[:2]
    detection_scale = min(1.0, 640.0 / max(width, height))
    detection_image = (
        image
        if detection_scale >= 1.0
        else cv2.resize(
            image,
            (max(1, int(round(width * detection_scale))), max(1, int(round(height * detection_scale)))),
            interpolation=cv2.INTER_AREA,
        )
    )
    detector.setInputSize((detection_image.shape[1], detection_image.shape[0]))
    _status, faces = detector.detect(detection_image)
    result = []
    for face in [] if faces is None else faces:
        face = np.asarray(face, dtype=np.float32).copy()
        if detection_scale < 1.0:
            face[:14] /= detection_scale
        if min(float(face[2]), float(face[3])) < 32.0:
            continue
        if float(face[2] * face[3]) / max(float(width * height), 1.0) < 0.003:
            continue
        aligned = recognizer.alignCrop(image, face)
        vector = recognizer.feature(aligned).reshape(-1).astype(np.float32)
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            result.append((face, vector / norm))
    return result


def _image(path: str):
    import cv2
    import numpy as np

    encoded = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(encoded, cv2.IMREAD_COLOR)


def _stable_reference_embeddings(items, detector, recognizer, threshold: float = 0.363):
    samples = []
    for item in items:
        image = _image(str(item.get("framePath") or ""))
        if image is None:
            continue
        source_id = str(item.get("clipId") or item.get("framePath") or "")
        samples.extend((source_id, vector) for _face, vector in _detections(image, detector, recognizer))
    if len(samples) < 2:
        return []
    groups = [
        [
            index
            for index, (_source_id, embedding) in enumerate(samples)
            if _cosine(anchor_embedding, embedding) >= threshold
        ]
        for _anchor_source, anchor_embedding in samples
    ]
    eligible = [
        indices
        for indices in groups
        if len({samples[index][0] for index in indices}) >= 2
    ]
    if not eligible:
        return []
    selected = max(eligible, key=lambda indices: (len({samples[index][0] for index in indices}), len(indices)))
    return [samples[index][1] for index in selected]


def _time_spread_reference_items(items):
    unique = {}
    for item in items or []:
        clip_id = str(item.get("clipId") or "")
        if not clip_id or clip_id in unique:
            continue
        try:
            start = float(item["startSeconds"])
            end = float(item["endSeconds"])
        except (KeyError, TypeError, ValueError):
            continue
        if end <= start:
            continue
        unique[clip_id] = item
    ordered = sorted(
        unique.values(),
        key=lambda item: (float(item["startSeconds"]) + float(item["endSeconds"])) / 2,
    )
    selected_indices = []
    remaining = set(range(len(ordered)))
    while remaining:
        if not selected_indices:
            index = min(remaining)
        else:
            index = max(
                remaining,
                key=lambda candidate: (
                    min(abs(candidate - selected) for selected in selected_indices),
                    candidate,
                ),
            )
        selected_indices.append(index)
        remaining.remove(index)
    return [ordered[index] for index in selected_indices]


def _talknet_crop(frame, detection):
    import cv2
    import numpy as np

    x, y, width, height = [float(value) for value in detection[:4]]
    center_x, center_y = x + width / 2, y + height / 2
    half_mean_size = (width + height) / 4
    x0, x1 = int(center_x - 0.7 * half_mean_size), int(center_x + 0.7 * half_mean_size)
    y0, y1 = int(center_y - 0.3 * half_mean_size), int(center_y + 1.1 * half_mean_size)
    pad_left, pad_top = max(0, -x0), max(0, -y0)
    pad_right, pad_bottom = max(0, x1 - frame.shape[1]), max(0, y1 - frame.shape[0])
    crop = frame[max(0, y0):min(frame.shape[0], y1), max(0, x0):min(frame.shape[1], x1)]
    if crop.size == 0:
        return None
    if any((pad_left, pad_top, pad_right, pad_bottom)):
        crop = cv2.copyMakeBorder(crop, pad_top, pad_bottom, pad_left, pad_right, cv2.BORDER_CONSTANT, value=(110, 110, 110))
    return cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (112, 112))


def _role_track(video_path: Path, start: float, end: float, references, detector, recognizer):
    import cv2
    import numpy as np

    duration = max(0.0, end - start)
    if duration < 0.8:
        padding = (0.8 - duration) / 2
        start, end = max(0.0, start - padding), end + padding
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise RuntimeError("video_open_failed")
    crops = []
    similarities = []
    missing = []
    times = np.arange(start, end, 1 / 25.0)
    for timestamp in times:
        capture.set(cv2.CAP_PROP_POS_MSEC, float(timestamp * 1000))
        ok, frame = capture.read()
        if not ok:
            break
        matches = [
            (max(_cosine(vector, reference) for reference in references), face)
            for face, vector in _detections(frame, detector, recognizer)
        ]
        similarity, face = max(matches, default=(-1.0, None), key=lambda item: item[0])
        crop = _talknet_crop(frame, face) if face is not None and similarity >= 0.363 else None
        crops.append(crop)
        similarities.append(similarity)
        if crop is None:
            missing.append(len(crops) - 1)
    capture.release()
    present = [index for index, crop in enumerate(crops) if crop is not None]
    coverage = len(present) / max(len(crops), 1)
    if coverage < 0.2 or len(present) < 5:
        return start, end, None, coverage, similarities
    for index in missing:
        nearest = min(present, key=lambda value: abs(value - index))
        crops[index] = crops[nearest]
    return start, end, np.asarray(crops), coverage, similarities


def _face_tracks(
    video_path: Path,
    start: float,
    end: float,
    detector,
    recognizer,
    *,
    detection_cache=None,
    diagnostics=None,
):
    import cv2
    import numpy as np

    duration = max(0.0, end - start)
    if duration < 0.8:
        padding = (0.8 - duration) / 2
        start, end = max(0.0, start - padding), end + padding
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise RuntimeError("video_open_failed")
    clusters = []
    frames = []
    frame_count = 0
    source_fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    if not math.isfinite(source_fps) or source_fps <= 0.0:
        source_fps = 25.0
    source_frame_index = max(0, int(math.floor(start * source_fps)))
    capture.set(cv2.CAP_PROP_POS_FRAMES, source_frame_index)
    latest_frame = None
    for timestamp in np.arange(start, end, 1 / 25.0):
        wanted_frame_index = max(source_frame_index, int(round(float(timestamp) * source_fps)))
        ok = True
        while source_frame_index <= wanted_frame_index:
            ok, latest_frame = capture.read()
            source_frame_index += 1
            if not ok:
                break
        if not ok or latest_frame is None:
            break
        frame = latest_frame.copy()
        cache_key = int(wanted_frame_index)
        if detection_cache is not None and cache_key in detection_cache:
            detections = detection_cache[cache_key]
            if diagnostics is not None:
                diagnostics["reusedDetectionFrames"] += 1
        else:
            detections = _detections(frame, detector, recognizer)
            if detection_cache is not None:
                detection_cache[cache_key] = detections
            if diagnostics is not None:
                diagnostics["detectedVideoFrames"] += 1
        for face, embedding in detections:
            best_index, best_similarity = -1, -1.0
            for index, cluster in enumerate(clusters):
                similarity = max(
                    _cosine(embedding, known)
                    for known in cluster["embeddings"][-20:]
                )
                if similarity > best_similarity:
                    best_index, best_similarity = index, similarity
            if best_similarity < 0.363:
                best_index = len(clusters)
                clusters.append({"embeddings": [], "detections": {}})
            clusters[best_index]["embeddings"].append(embedding)
            clusters[best_index]["detections"][frame_count] = face.copy()
        frames.append(frame)
        frame_count += 1
    capture.release()
    tracks = []
    for cluster in clusters:
        present = sorted(cluster["detections"])
        coverage = len(present) / max(frame_count, 1)
        if len(present) < 5:
            continue
        crops = []
        for frame_index in range(frame_count):
            nearest = min(present, key=lambda value: abs(value - frame_index))
            crop = _talknet_crop(frames[frame_index], cluster["detections"][nearest])
            if crop is None:
                crops = []
                break
            crops.append(crop)
        if not crops:
            continue
        tracks.append({
            "visual": np.asarray(crops),
            "embedding": np.mean(np.asarray(cluster["embeddings"]), axis=0),
            "coverage": coverage,
            "presentFrames": present,
        })
    return start, end, tracks


def _active_face_candidates(
    video_path,
    start,
    end,
    full_audio,
    network,
    device,
    detector,
    recognizer,
    *,
    static_role_references,
    preferred_role="",
    allowed_roles=None,
    track_cache=None,
    detection_cache=None,
    diagnostics=None,
):
    import numpy as np

    analysis_start = max(0.0, float(start) - 1.0)
    analysis_end = float(end) + 1.0
    track_key = (round(analysis_start, 3), round(analysis_end, 3))
    cached_tracks = track_cache.get(track_key) if track_cache is not None else None
    if cached_tracks is None:
        cached_tracks = _face_tracks(
            video_path,
            analysis_start,
            analysis_end,
            detector,
            recognizer,
            detection_cache=detection_cache,
            diagnostics=diagnostics,
        )
        if track_cache is not None:
            track_cache[track_key] = cached_tracks
        if diagnostics is not None:
            diagnostics["decodedWindows"] += 1
            diagnostics["detectedFaceTracks"] += len(cached_tracks[2])
    actual_start, actual_end, tracks = cached_tracks
    audio = full_audio[int(actual_start * 16000):int(actual_end * 16000)]
    target_begin = max(0, int(round((float(start) - actual_start) * 25)))
    target_end = max(target_begin + 1, int(round((float(end) - actual_start) * 25)))
    matched_tracks = []
    for track in tracks:
        static_identity, static_similarity = _best_static_role_identity(
            track["embedding"], static_role_references, allowed_roles
        )
        if not static_identity or static_similarity < 0.363:
            if diagnostics is not None:
                diagnostics["skippedUnrelatedFaceTracks"] += 1
            continue
        matched_tracks.append({
            **track,
            "staticIdentity": static_identity,
            "staticFaceSimilarity": static_similarity,
        })
    matched_tracks.sort(
        key=lambda item: (
            item["staticIdentity"] == str(preferred_role or ""),
            item["staticFaceSimilarity"],
        ),
        reverse=True,
    )
    candidates = []
    for track in matched_tracks:
        if "talkNetScore" not in track:
            # Store the score on the shared source track as well so a reference
            # clip and its later target-row check cannot run TalkNet twice.
            source_track = next(
                (item for item in tracks if item["embedding"] is track["embedding"]),
                None,
            )
            full_score = _scores(network, audio, track["visual"], device)
            track["talkNetScore"] = full_score
            if source_track is not None:
                source_track["talkNetScore"] = full_score
            if diagnostics is not None:
                diagnostics["talkNetScoredTracks"] += 1
        else:
            full_score = track["talkNetScore"]
        score = full_score[target_begin:min(target_end, len(full_score))]
        if not len(score):
            continue
        target_frame_count = max(1, target_end - target_begin)
        target_present_count = sum(
            1 for frame_index in track["presentFrames"]
            if target_begin <= frame_index < target_end
        )
        target_coverage = target_present_count / target_frame_count
        if target_present_count < min(5, target_frame_count) or target_coverage < 0.2:
            continue
        mean_score = float(np.mean(score))
        positive_fraction = float(np.mean(score >= 0))
        # Subtitle boxes often outlast the spoken words.  TalkNet's published
        # boundary is a per-frame score of zero, so require a real positive
        # block without demanding speech through half of the whole box.
        speaking = _is_subtitle_speaking_interval(mean_score, positive_fraction)
        candidates.append({
            **track,
            "meanScore": mean_score,
            "positiveFraction": positive_fraction,
            "coverage": target_coverage,
            "speaking": speaking,
        })
        if speaking and track["staticIdentity"] == str(preferred_role or ""):
            if diagnostics is not None:
                diagnostics["preferredSpeakerEarlyStops"] += 1
            break
    return sorted(candidates, key=lambda item: (item["speaking"], item["meanScore"]), reverse=True)


def _network(model_root: Path, device):
    import torch
    import torch.nn as nn

    sys.path.insert(0, str(model_root))
    from model.talkNetModel import talkNetModel

    class LossAV(nn.Module):
        def __init__(self):
            super().__init__()
            self.FC = nn.Linear(256, 2)

        def forward(self, value):
            value = self.FC(value.squeeze(1))
            return value[:, 1].reshape(-1).detach().cpu().numpy()

    class Network(nn.Module):
        def __init__(self):
            super().__init__()
            self.model = talkNetModel()
            self.lossAV = LossAV()

    network = Network().to(device).eval()
    state = torch.load(model_root / "pretrain_TalkSet.model", map_location=device, weights_only=True)
    missing, unexpected = network.load_state_dict(state, strict=False)
    network.load_diagnostics = {"missing": list(missing), "unexpected": list(unexpected)}
    return network


def _scores(network, audio, visual, device):
    import numpy as np
    import python_speech_features
    import torch

    mfcc = python_speech_features.mfcc(audio, 16000, numcep=13, winlen=0.025, winstep=0.010)
    length = min((mfcc.shape[0] - mfcc.shape[0] % 4) / 100, visual.shape[0] / 25)
    mfcc, visual = mfcc[:int(round(length * 100))], visual[:int(round(length * 25))]
    outputs = []
    with torch.no_grad():
        for duration in (1, 1, 2, 2, 3, 4, 6):
            current = []
            for index in range(int(math.ceil(length / duration))):
                audio_tensor = torch.as_tensor(mfcc[index * duration * 100:(index + 1) * duration * 100], dtype=torch.float32, device=device).unsqueeze(0)
                video_tensor = torch.as_tensor(visual[index * duration * 25:(index + 1) * duration * 25], dtype=torch.float32, device=device).unsqueeze(0)
                usable = min(audio_tensor.shape[1] // 4, video_tensor.shape[1])
                if usable < 1:
                    continue
                audio_embedding = network.model.forward_audio_frontend(audio_tensor[:, :usable * 4])
                video_embedding = network.model.forward_visual_frontend(video_tensor[:, :usable])
                audio_embedding, video_embedding = network.model.forward_cross_attention(audio_embedding, video_embedding)
                current.extend(network.lossAV(network.model.forward_audio_visual_backend(audio_embedding, video_embedding)).tolist())
            if current:
                outputs.append(current)
    usable = min(map(len, outputs))
    return np.mean(np.asarray([item[:usable] for item in outputs]), axis=0)


def run(request: dict) -> dict:
    import numpy as np
    import torch

    video_path = Path(request["videoPath"])
    model_root = Path(request["modelRoot"])
    detector, recognizer = _face_models(Path(request["faceModelRoot"]))
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    network = _network(model_root, device)
    audio = _load_audio(video_path)
    candidate_cache = {}
    track_cache = {}
    detection_cache = {}
    diagnostics = {
        "decodedWindows": 0,
        "detectedFaceTracks": 0,
        "detectedVideoFrames": 0,
        "reusedDetectionFrames": 0,
        "skippedUnrelatedFaceTracks": 0,
        "talkNetScoredTracks": 0,
        "preferredSpeakerEarlyStops": 0,
    }
    static_role_references = {
        str(role): embeddings
        for role, items in (request.get("references") or {}).items()
        if (embeddings := _stable_reference_embeddings(items, detector, recognizer))
    }

    def candidates_for(start: float, end: float, *, preferred_role="", allowed_roles=None):
        allowed_key = tuple(sorted(str(role) for role in (allowed_roles or [])))
        key = (
            round(float(start), 3),
            round(float(end), 3),
            str(preferred_role or ""),
            allowed_key,
        )
        if key not in candidate_cache:
            candidate_cache[key] = _active_face_candidates(
                video_path,
                key[0],
                key[1],
                audio,
                network,
                device,
                detector,
                recognizer,
                static_role_references=static_role_references,
                preferred_role=preferred_role,
                allowed_roles=allowed_roles,
                track_cache=track_cache,
                detection_cache=detection_cache,
                diagnostics=diagnostics,
            )
        return candidate_cache[key]

    role_references = {}
    for role, items in (request.get("references") or {}).items():
        chosen = []
        for item in _time_spread_reference_items(items):
            clip_id = str(item.get("clipId") or "")
            try:
                start = float(item["startSeconds"])
                end = float(item["endSeconds"])
            except (KeyError, TypeError, ValueError):
                continue
            candidates = candidates_for(
                start,
                end,
                preferred_role=role,
                allowed_roles=(role,),
            )
            if candidates and candidates[0]["speaking"]:
                chosen.append((clip_id, candidates[0]["embedding"]))
                # Three time-spread, face-matched speaking clips establish the
                # stable role reference.  The full reference set was already
                # used above for face consistency and need not be re-inferred.
                if len(chosen) >= 3:
                    break
        if chosen:
            groups = [
                [
                    index
                    for index, (_source, embedding) in enumerate(chosen)
                    if _cosine(anchor_embedding, embedding) >= 0.363
                ]
                for _anchor_source, anchor_embedding in chosen
            ]
            eligible = [
                indices for indices in groups
                if len(indices) >= (2 if len(chosen) >= 2 else 1)
            ]
            if eligible:
                selected = max(eligible, key=len)
                # Keep the source clip with every embedding.  A target must
                # never be allowed to confirm its own proposed identity.
                role_references[str(role)] = [chosen[index] for index in selected]
    results = {}
    for clip in request.get("clips") or []:
        clip_id, role = str(clip.get("clipId") or ""), str(clip.get("identity") or "")
        allowed_roles = tuple(dict.fromkeys(
            str(value or "").strip()
            for value in (clip.get("allowedIdentities") or [])
            if str(value or "").strip()
        ))
        searchable_role_references = {
            identity: items
            for identity, items in role_references.items()
            if not allowed_roles or identity in allowed_roles
        }
        references = [
            embedding
            for source_clip_id, embedding in (role_references.get(role) or [])
            if source_clip_id != clip_id
        ]
        start = float(clip.get("startSeconds") or 0.0)
        end = float(clip.get("endSeconds") or start)
        candidates = candidates_for(
            start,
            end,
            preferred_role=role,
            allowed_roles=allowed_roles or None,
        )
        active = next((item for item in candidates if item["speaking"]), None)
        best_identity, best_similarity = (
            _best_reference_identity(active["embedding"], searchable_role_references, clip_id)
            if active is not None
            else ("", -1.0)
        )
        active_identity = {
            **(
                {
                    "meanScore": round(float(active["meanScore"]), 4),
                    "positiveFraction": round(float(active["positiveFraction"]), 4),
                    "faceCoverage": round(float(active["coverage"]), 4),
                }
                if active is not None
                else {}
            ),
            **(
                {
                    "bestIdentity": best_identity,
                    "bestFaceSimilarity": round(float(best_similarity), 4),
                }
                if best_identity
                else {}
            ),
        }
        if not clip_id:
            results[clip_id] = {
                "accepted": False,
                "reason": "stable_role_reference_unavailable",
                "identity": role,
                **active_identity,
                "candidates": [
                    {
                        "meanScore": round(float(item["meanScore"]), 4),
                        "positiveFraction": round(float(item["positiveFraction"]), 4),
                        "faceCoverage": round(float(item["coverage"]), 4),
                    }
                    for item in candidates
                ],
            }
            continue
        if not role:
            identified = bool(active is not None and best_identity and best_similarity >= 0.363)
            results[clip_id] = {
                "accepted": identified,
                "reason": (
                    "active_speaker_role_identified"
                    if identified
                    else "active_speaker_not_visible" if active is None
                    else "stable_role_reference_unavailable"
                ),
                "identity": best_identity,
                **active_identity,
            }
            continue
        if not references:
            results[clip_id] = {
                "accepted": False,
                "reason": "stable_role_reference_unavailable",
                "identity": role,
                **active_identity,
                "candidates": [
                    {
                        "meanScore": round(float(item["meanScore"]), 4),
                        "positiveFraction": round(float(item["positiveFraction"]), 4),
                        "faceCoverage": round(float(item["coverage"]), 4),
                    }
                    for item in candidates
                ],
            }
            continue
        if active is None:
            results[clip_id] = {
                "accepted": False,
                "reason": "active_speaker_not_visible",
                "identity": role,
                "candidates": [
                    {
                        "meanScore": round(float(item["meanScore"]), 4),
                        "positiveFraction": round(float(item["positiveFraction"]), 4),
                        "faceCoverage": round(float(item["coverage"]), 4),
                    }
                    for item in candidates
                ],
            }
            continue
        similarity = max(_cosine(active["embedding"], reference) for reference in references)
        accepted = similarity >= 0.363
        results[clip_id] = {
            "accepted": accepted,
            "reason": "audio_visual_speech_match" if accepted else "audio_visual_speech_mismatch",
            "identity": role,
            **active_identity,
            "maxFaceSimilarity": round(float(similarity), 4),
        }
    return {
        "available": True,
        "model": "talknet-talkset",
        "device": str(device),
        "loadDiagnostics": network.load_diagnostics,
        "analysisDiagnostics": {
            **diagnostics,
            "stableRoleCount": len(static_role_references),
            "candidateWindowCount": len(candidate_cache),
            "cachedDetectionFrameCount": len(detection_cache),
        },
        "clips": results,
    }


def main() -> None:
    request_path, output_path = sys.argv[1:3]
    request = _json(request_path)
    python_base = str(request.get("pythonBase") or "")
    site_packages = str(request.get("sitePackages") or "")
    vendor_root = str(request.get("vendorRoot") or "")
    model_root = str(request.get("modelRoot") or "")
    if site_packages:
        sys.path.insert(0, site_packages)
        if os.name == "nt" and hasattr(os, "add_dll_directory"):
            for dll_root in (
                Path(sys.executable).parent,
                Path(request.get("pythonBase") or "") / "DLLs",
                Path(site_packages) / "torch" / "lib",
                Path(site_packages) / "torchaudio" / "lib",
            ):
                if dll_root.is_dir():
                    os.add_dll_directory(str(dll_root))
    if python_base:
        for library_path in (Path(python_base) / "DLLs", Path(python_base) / "Lib"):
            if library_path.is_dir():
                sys.path.insert(1, str(library_path))
    if vendor_root:
        sys.path.append(vendor_root)
    if model_root:
        sys.path.insert(0, model_root)
    try:
        result = run(request)
    except Exception as error:
        result = {
            "available": False,
            "errorType": type(error).__name__,
            "error": str(error),
            "traceback": traceback.format_exc()[-4000:],
        }
    Path(output_path).write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    if not result.get("available"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""DirectML speaker diarization for AMD subtitle tasks.

The customer CAMPPlus ModelAPI is CUDA-only.  This module keeps the same
pyannote/3D-Speaker models, but executes both ONNX graphs through the bundled
ONNX Runtime DirectML provider.  Audio framing, clustering, and interval
assembly are deterministic CPU work; model inference is never allowed to
silently select the CPU execution provider.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import onnxruntime as ort


SAMPLE_RATE = 16000
WINDOW_SIZE = 160000
WINDOW_SHIFT = 16000
RECEPTIVE_FIELD_SIZE = 991
RECEPTIVE_FIELD_SHIFT = 270
NUM_SPEAKERS = 3
NUM_CLASSES = 7
POWERSET_MAX_CLASSES = 2


def _fail(message: str) -> None:
    raise RuntimeError(message)


def _load_audio(video: Path, ffmpeg: Path) -> np.ndarray:
    result = subprocess.run(
        [
            str(ffmpeg),
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "f32le",
            "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace")[-400:]
        _fail(f"DirectML 声纹音频抽取失败：{detail}")
    audio = np.frombuffer(result.stdout, dtype=np.float32).copy()
    if audio.size < SAMPLE_RATE // 10:
        _fail("DirectML 声纹音频为空或过短")
    return audio


def _session(path: Path, device_id: int) -> ort.InferenceSession:
    available = list(ort.get_available_providers())
    if "DmlExecutionProvider" not in available:
        _fail(f"DirectML 声纹运行时缺少 DmlExecutionProvider：{available}")
    session = ort.InferenceSession(
        str(path),
        providers=[("DmlExecutionProvider", {"device_id": int(device_id)})],
    )
    providers = list(session.get_providers())
    if not providers or providers[0] != "DmlExecutionProvider":
        _fail(f"DirectML 声纹模型实际 provider 不匹配：{providers}")
    return session


def _powerset_mapping() -> np.ndarray:
    mapping = np.zeros((NUM_CLASSES, NUM_SPEAKERS), dtype=np.int8)
    index = 1
    for speaker in range(NUM_SPEAKERS):
        mapping[index, speaker] = 1
        index += 1
    for left in range(NUM_SPEAKERS):
        for right in range(left + 1, NUM_SPEAKERS):
            mapping[index, left] = 1
            mapping[index, right] = 1
            index += 1
    return mapping


def _segment_labels(session: ort.InferenceSession, audio: np.ndarray) -> tuple[np.ndarray, bool]:
    chunks = max(0, 1 + (audio.size - WINDOW_SIZE) // WINDOW_SHIFT)
    windows: list[np.ndarray] = []
    if chunks:
        windows.append(
            np.lib.stride_tricks.as_strided(
                audio,
                shape=(chunks, WINDOW_SIZE),
                strides=(audio.strides[0] * WINDOW_SHIFT, audio.strides[0]),
            ).copy()
        )
    has_last = audio.size < WINDOW_SIZE or (audio.size - WINDOW_SIZE) % WINDOW_SHIFT > 0
    if has_last:
        last = audio[chunks * WINDOW_SHIFT :]
        windows.append(np.pad(last, (0, max(0, WINDOW_SIZE - last.size)))[None, :])
    if not windows:
        _fail("DirectML 声纹没有可处理的音频窗口")
    input_name = session.get_inputs()[0].name
    output_name = session.get_outputs()[0].name
    outputs: list[np.ndarray] = []
    for window in windows:
        outputs.append(session.run([output_name], {input_name: window[:, None, :].astype(np.float32)})[0])
    raw = np.vstack(outputs)
    labels = _powerset_mapping()[np.argmax(raw, axis=-1)]
    return labels, has_last


def _speaker_count(labels: np.ndarray) -> np.ndarray:
    active = labels.sum(axis=-1)
    num_frames = int((WINDOW_SIZE + (labels.shape[0] - 1) * WINDOW_SHIFT) / RECEPTIVE_FIELD_SHIFT) + 1
    total = np.zeros(num_frames, dtype=np.float32)
    count = np.zeros(num_frames, dtype=np.float32)
    for index, row in enumerate(active):
        start = int(index * WINDOW_SHIFT / RECEPTIVE_FIELD_SHIFT + 0.5)
        end = min(start + row.shape[0], num_frames)
        total[start:end] += row[: end - start]
        count[start:end] += 1.0
    return (total / np.maximum(count, 1e-12) + 0.5).astype(np.int8)


def _mel_filterbank() -> np.ndarray:
    fft_bins = 256
    bins = 80
    frequencies = np.arange(fft_bins, dtype=np.float32) * SAMPLE_RATE / 512.0
    mel = lambda value: 1127.0 * np.log1p(np.asarray(value, dtype=np.float32) / 700.0)
    low, high = float(mel(20.0)), float(mel(SAMPLE_RATE / 2.0))
    delta = (high - low) / (bins + 1)
    mel_frequencies = mel(frequencies)
    bank = np.zeros((bins, fft_bins), dtype=np.float32)
    for index in range(bins):
        left = low + index * delta
        center = low + (index + 1) * delta
        right = low + (index + 2) * delta
        bank[index] = np.maximum(
            0.0,
            np.minimum(
                (mel_frequencies - left) / max(center - left, 1e-8),
                (right - mel_frequencies) / max(right - center, 1e-8),
            ),
        )
    return bank


_MEL_BANK = _mel_filterbank()


def _fbank(audio: np.ndarray) -> np.ndarray:
    frame_length = 400
    frame_shift = 160
    if audio.size < frame_length:
        audio = np.pad(audio, (0, frame_length - audio.size))
    frames = 1 + (audio.size - frame_length) // frame_shift
    framed = np.stack([audio[index * frame_shift : index * frame_shift + frame_length] for index in range(frames)])
    framed = framed - framed.mean(axis=1, keepdims=True)
    framed[:, 1:] -= 0.97 * framed[:, :-1]
    index = np.arange(frame_length, dtype=np.float32)
    framed *= np.power(0.5 - 0.5 * np.cos(2.0 * np.pi * index / (frame_length - 1)), 0.85)
    power = np.abs(np.fft.rfft(framed, 512))[:, :256] ** 2
    features = np.log(np.maximum(power @ _MEL_BANK.T, np.finfo(np.float32).eps))
    features -= features.mean(axis=0, keepdims=True)
    return features.astype(np.float32)


def _embeddings(
    session: ort.InferenceSession,
    audio: np.ndarray,
    labels: np.ndarray,
) -> tuple[list[tuple[int, int]], np.ndarray]:
    pairs: list[tuple[int, int]] = []
    vectors: list[np.ndarray] = []
    for chunk_index in range(labels.shape[0]):
        for speaker_index in range(labels.shape[2]):
            activity = labels[chunk_index, :, speaker_index]
            if int(activity.sum()) < 10:
                continue
            pieces: list[np.ndarray] = []
            active_start: int | None = None
            for frame_index, value in enumerate(activity):
                if value and active_start is None:
                    active_start = frame_index
                if (not value or frame_index == len(activity) - 1) and active_start is not None:
                    end_frame = frame_index if not value else frame_index + 1
                    begin = int(active_start / len(activity) * WINDOW_SIZE) + chunk_index * WINDOW_SHIFT
                    end = int(end_frame / len(activity) * WINDOW_SIZE) + chunk_index * WINDOW_SHIFT
                    if end > begin:
                        pieces.append(audio[begin:min(end, audio.size)])
                    active_start = None
            merged = np.concatenate(pieces) if pieces else np.empty(0, dtype=np.float32)
            if merged.size < 400:
                continue
            features = _fbank(merged)
            input_name = session.get_inputs()[0].name
            output_name = session.get_outputs()[0].name
            vector = session.run([output_name], {input_name: features[None, :, :].astype(np.float32)})[0][0]
            vector = np.asarray(vector, dtype=np.float32)
            norm = float(np.linalg.norm(vector))
            if norm > 1e-8:
                vector /= norm
            pairs.append((chunk_index, speaker_index))
            vectors.append(vector)
    if not vectors:
        _fail("DirectML 声纹模型没有生成有效 embedding")
    return pairs, np.stack(vectors)


def _cluster(vectors: np.ndarray) -> np.ndarray:
    # Cosine-connected components preserve repeated voices without requiring a
    # guessed speaker count.  The threshold is deliberately explicit and
    # bounded; it is not a fallback path.
    try:
        threshold = float(os.environ.get("SHUYING_SUBTITLE_SPEAKER_CLUSTER_COSINE", "0.62"))
    except (TypeError, ValueError):
        threshold = 0.62
    threshold = min(max(threshold, 0.45), 0.90)
    parent = list(range(len(vectors)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    similarity = vectors @ vectors.T
    for left in range(len(vectors)):
        for right in range(left + 1, len(vectors)):
            if float(similarity[left, right]) >= threshold:
                union(left, right)
    roots: dict[int, int] = {}
    labels = np.empty(len(vectors), dtype=np.int32)
    for index in range(len(vectors)):
        root = find(index)
        labels[index] = roots.setdefault(root, len(roots))
    return labels


def _turns(
    labels: np.ndarray,
    has_last: bool,
    pairs: list[tuple[int, int]],
    clusters: np.ndarray,
    audio_size: int,
) -> list[dict[str, Any]]:
    count = _speaker_count(labels)
    num_clusters = int(clusters.max()) + 1
    relabels = np.zeros((labels.shape[0], labels.shape[1], num_clusters), dtype=np.int8)
    for pair, cluster in zip(pairs, clusters):
        chunk_index, speaker_index = pair
        relabels[chunk_index, :, int(cluster)] |= labels[chunk_index, :, speaker_index]
    total_frames = int((WINDOW_SIZE + (relabels.shape[0] - 1) * WINDOW_SHIFT) / RECEPTIVE_FIELD_SHIFT) + 1
    overlap = np.zeros((total_frames, num_clusters), dtype=np.float32)
    for index, row in enumerate(relabels):
        start = int(index * WINDOW_SHIFT / RECEPTIVE_FIELD_SHIFT + 0.5)
        end = min(start + row.shape[0], total_frames)
        overlap[start:end] += row[: end - start]
    if has_last:
        overlap = overlap[: max(1, int(audio_size / RECEPTIVE_FIELD_SHIFT))]
    order = np.argsort(-overlap, axis=-1)
    final = np.zeros_like(overlap, dtype=np.int8)
    for frame, speaker_count in enumerate(count[: len(final)]):
        for index in range(min(int(speaker_count), num_clusters)):
            if overlap[frame, order[frame, index]] > 0:
                final[frame, order[frame, index]] = 1
    scale = RECEPTIVE_FIELD_SHIFT / SAMPLE_RATE
    offset = RECEPTIVE_FIELD_SIZE / SAMPLE_RATE * 0.5
    result: list[dict[str, Any]] = []
    for speaker in range(num_clusters):
        active = final[:, speaker]
        start: int | None = None
        raw: list[tuple[float, float]] = []
        for index, value in enumerate(np.r_[active, 0]):
            if value and start is None:
                start = index
            elif not value and start is not None:
                begin = start * scale + offset
                end = index * scale + offset
                if end - begin >= 0.30:
                    if raw and begin - raw[-1][1] <= 0.50:
                        raw[-1] = (raw[-1][0], end)
                    else:
                        raw.append((begin, end))
                start = None
        for begin, end in raw:
            result.append(
                {
                    "start": round(max(0.0, begin), 3),
                    "end": round(max(begin + 0.01, end), 3),
                    "speakerId": f"speaker_{speaker}",
                    "speakerLabel": f"声纹{speaker}",
                    "text": "",
                }
            )
    return sorted(result, key=lambda item: (float(item["start"]), float(item["end"])))


def run(video: Path, segmentation_model: Path, embedding_model: Path, ffmpeg: Path, device_id: int) -> dict[str, Any]:
    started = __import__("time").monotonic()
    audio = _load_audio(video, ffmpeg)
    segmentation = _session(segmentation_model, device_id)
    embedding = _session(embedding_model, device_id)
    labels, has_last = _segment_labels(segmentation, audio)
    pairs, vectors = _embeddings(embedding, audio, labels)
    clusters = _cluster(vectors)
    segments = _turns(labels, has_last, pairs, clusters, audio.size)
    if not segments:
        _fail("DirectML 声纹模型未输出有效说话人轨迹")
    return {
        "ok": True,
        "segments": segments,
        "engineInfo": {
            "engine": "3D-Speaker-CAMPPlus-DirectML",
            "provider": "DmlExecutionProvider",
            "device": f"directml:{int(device_id)}",
            "segmentCount": len(segments),
            "elapsedSeconds": round(__import__("time").monotonic() - started, 3),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", required=True, type=Path)
    parser.add_argument("--segmentation-model", required=True, type=Path)
    parser.add_argument("--embedding-model", required=True, type=Path)
    parser.add_argument("--ffmpeg", required=True, type=Path)
    parser.add_argument("--device-id", default=0, type=int)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.video, args.segmentation_model, args.embedding_model, args.ffmpeg, args.device_id), ensure_ascii=False, separators=(",", ":")), flush=True)
    except Exception as error:
        print(json.dumps({"ok": False, "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False, separators=(",", ":")), flush=True)
        raise SystemExit(1)


if __name__ == "__main__":
    main()

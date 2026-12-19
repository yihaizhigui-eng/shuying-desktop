# -*- coding: utf-8 -*-
"""Deterministic secondary OCR verification for extracted hard subtitles."""

from __future__ import annotations

import argparse
import ctypes
import difflib
import json
import math
import os
import re
import statistics
import sys
import time
from pathlib import Path


TIMESTAMP_TOKEN = r"\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?"
TIMED_LINE_PATTERN = re.compile(
    rf"^\s*(?P<prefix>\[(?P<start>{TIMESTAMP_TOKEN})\s*-\s*(?P<end>{TIMESTAMP_TOKEN})\])\s*(?P<text>.*)$"
)
COMPARE_PUNCTUATION_PATTERN = re.compile(r"[\s，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—\-_|/\\]+")
CJK_PATTERN = re.compile(r"[\u3400-\u9fff]")
LATIN_PATTERN = re.compile(r"[A-Za-z]")
LATIN_RUN_PATTERN = re.compile(r"[A-Za-z]+")
DEFAULT_REGION = (0.04, 0.70, 0.92, 0.29)
# Keep discovery below persistent creator watermarks.  The detector sees those
# sharply too, but the hard subtitles in the supported landscape exports sit
# in the bottom fifth (including two-line captions).
DEFAULT_DISCOVERY_REGION = (0.02, 0.82, 0.96, 0.17)
# Primary OCR can occasionally miss a high-contrast subtitle when the scene
# behind it is also bright.  This narrow, automatic lower band is only used
# inside a proven OCR timing gap; it is not exposed as a user-selectable ROI.
DEFAULT_GAP_RECOVERY_REGION = (0.10, 0.88, 0.80, 0.11)
DISCOVERY_PROFILE_STANDARD = "standard"
DISCOVERY_PROFILE_AUTOMATIC_RECOVERY = "automatic_high_frequency_recovery"
DEFAULT_DISCOVERY_SAMPLE_INTERVAL = 0.5
GAP_RECOVERY_SAMPLE_INTERVAL = 0.1
GAP_RECOVERY_MIN_MISSING_GAP_SECONDS = 1.0
# A real trailing caption appears immediately before EOF.  Keeping this
# bounded prevents an ordinary long fade-out or credit sequence from becoming
# an unnecessary tail OCR pass.
GAP_RECOVERY_MAX_TAIL_GAP_SECONDS = 3.0
GAP_RECOVERY_MIN_BOUNDARY_GAP_SECONDS = 0.3
# Sampled hard subtitles may first be readable one cadence before the primary
# OCR's first stable timestamp. Keep one additional 0.1s evidence point in a
# bounded boundary scan so that frame is available for confirmation.
GAP_RECOVERY_BOUNDARY_LOOKBACK_SECONDS = 0.3
GAP_RECOVERY_MIN_RECOGNITION_CONFIDENCE = 0.85
GAP_RECOVERY_MIN_INSERT_DURATION_SECONDS = 0.25
# A scene cut can briefly degrade the direct recognizer while the same hard
# subtitle remains on screen, splitting one line into several stable-looking
# fragments. Only coalesce a short break when the text still matches and at
# least one fragment carries materially weaker OCR evidence. This keeps two
# genuinely different, well-supported adjacent captions separate.
GAP_RECOVERY_NEAR_DUPLICATE_MAX_GAP_SECONDS = 0.75
GAP_RECOVERY_NEAR_DUPLICATE_WEAK_CONFIDENCE = 0.93
# PP-OCR's recognizer accepts a dynamic batch dimension.  Keep the bounded
# direct-gap pass at its existing 10Hz cadence, but submit its fixed subtitle
# crops in modest batches instead of paying one ONNX invocation per frame.
GAP_RECOVERY_RECOGNITION_BATCH_SIZE = 16
# The PP-OCR recognizer has dynamic batch and width dimensions.  Bound local
# batches so a pathological subtitle frame cannot trade a few individual
# ONNX calls for an unbounded padded allocation.
SECONDARY_RECOGNITION_BATCH_SIZE = 16
# Keep decoded review frames bounded while allowing the dynamic PP-OCR
# recognizer to combine crops from different subtitle timestamps.  The model
# still enforces its own batch-size limit below.
VISUAL_EVENT_BATCH_SIZE = 64
_ONNXRUNTIME_DLL_DIRECTORY_HANDLES = {}
# A low-confidence edge frame can prove subtitle *presence* when a later
# stable reading confirms the same visual line.  It is temporal evidence only
# and is never eligible to add or replace subtitle text.
GAP_RECOVERY_TIMING_MIN_RECOGNITION_CONFIDENCE = 0.80
GAP_RECOVERY_BOUNDARY_CONSENSUS_LOOKBACK_SECONDS = 0.6
GAP_RECOVERY_BOUNDARY_CONSENSUS_SCAN_SECONDS = 0.4
AUTOMATIC_RECOVERY_SAMPLE_INTERVAL = 0.1
MIN_VISUAL_CONFIDENCE = 0.975
MIN_VISUAL_SIMILARITY = 0.72
MIN_MATCH_COVERAGE = 0.64
DISCOVERY_DETECTION_THRESHOLD = 0.40
DISCOVERY_MIN_RECOGNITION_CONFIDENCE = 0.93
DISCOVERY_TEXT_SIMILARITY = 0.84
DISCOVERY_MIN_STABLE_SAMPLES = 2
DISCOVERY_MIN_STABLE_FRAGMENTS = 4
DISCOVERY_MIN_COVERAGE_RATIO = 0.12
DISCOVERY_MIN_AVERAGE_CONFIDENCE = 0.955
# Discovery accepts a broad automatic lower-frame band so genuine two-line
# captions are not clipped. These post-merge constants reject stable but
# non-caption overlays without exposing a manual ROI to the user.
DISCOVERY_LATERAL_SMALL_MAX_WIDTH = 0.14
DISCOVERY_LATERAL_EDGE_CENTER = 0.22
DISCOVERY_UPPER_LANE_MAX_CENTER_Y = 0.87
DISCOVERY_MIN_INTERLANE_VERTICAL_SEPARATION = 0.06
DISCOVERY_MIN_INTERLANE_OVERLAP_SECONDS = 0.15
DISCOVERY_SMALL_UPPER_WIDTH_RATIO = 0.60
DISCOVERY_MAX_ALIGNED_LINE_CENTER_DELTA = 0.06
PROTECTED_LEXICAL_READINGS = (("我儿砸", "我儿豁"),)
ALLOWED_MIXED_SCRIPT_TOKENS = {"yes", "no", "ok", "okay"}


def timestamp_seconds(value):
    parts = str(value or "").strip().replace(",", ".").split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except (TypeError, ValueError):
        return None
    return None


def parse_timed_lines(text):
    rows = []
    for line_index, raw_line in enumerate(str(text or "").splitlines()):
        line = str(raw_line or "").strip()
        if not line:
            continue
        match = TIMED_LINE_PATTERN.match(line)
        if not match:
            rows.append(
                {
                    "line_index": line_index,
                    "prefix": "",
                    "start": None,
                    "end": None,
                    "text": line,
                }
            )
            continue
        start = timestamp_seconds(match.group("start"))
        end = timestamp_seconds(match.group("end"))
        if start is not None and (end is None or end < start):
            end = start
        rows.append(
            {
                "line_index": line_index,
                "prefix": match.group("prefix"),
                "start": start,
                "end": end,
                "text": str(match.group("text") or "").strip(),
            }
        )
    return rows


def build_gap_recovery_plan(
    timed_text,
    *,
    duration_seconds=0.0,
    min_missing_gap_seconds=GAP_RECOVERY_MIN_MISSING_GAP_SECONDS,
    min_boundary_gap_seconds=GAP_RECOVERY_MIN_BOUNDARY_GAP_SECONDS,
    boundary_lookback_seconds=GAP_RECOVERY_BOUNDARY_LOOKBACK_SECONDS,
):
    """Return bounded, automatic evidence windows for OCR gaps and late starts.

    A missing hard-subtitle line leaves a large gap between two otherwise
    timed OCR rows.  A shorter gap can also hide an OCR timestamp that was
    attached to the first *stable* frame rather than the first visible frame.
    Keep both windows bounded by existing evidence so the recovery pass does
    not become a second full-video OCR job.
    """

    rows = [
        row
        for row in parse_timed_lines(timed_text)
        if row.get("start") is not None and row.get("end") is not None and str(row.get("text") or "").strip()
    ]
    rows.sort(key=lambda row: (float(row["start"]), float(row["end"]), int(row.get("line_index") or 0)))
    try:
        missing_threshold = max(float(min_missing_gap_seconds), 0.1)
    except (TypeError, ValueError):
        missing_threshold = GAP_RECOVERY_MIN_MISSING_GAP_SECONDS
    try:
        boundary_threshold = max(float(min_boundary_gap_seconds), 0.1)
    except (TypeError, ValueError):
        boundary_threshold = GAP_RECOVERY_MIN_BOUNDARY_GAP_SECONDS
    try:
        lookback = max(float(boundary_lookback_seconds), 0.1)
    except (TypeError, ValueError):
        lookback = GAP_RECOVERY_BOUNDARY_LOOKBACK_SECONDS

    missing_ranges = []
    boundary_ranges = []
    for previous, current in zip(rows, rows[1:]):
        previous_end = float(previous["end"])
        current_start = float(current["start"])
        gap = current_start - previous_end
        if gap >= missing_threshold:
            missing_ranges.append({"start": previous_end, "end": current_start})
            continue
        if gap >= boundary_threshold:
            boundary_ranges.append(
                {
                    "start": max(previous_end, current_start - lookback),
                    "end": current_start,
                }
            )
    duration = max(float(duration_seconds or 0.0), 0.0)
    # ``zip(rows, rows[1:])`` deliberately handles the bounded internal
    # holes, but it has no pair for the final OCR row.  A hard subtitle that
    # starts after that row therefore used to be invisible to recovery even
    # when the video duration proved there was enough unscanned tail left.
    # Treat only a tail at least as long as a normal missing window as a
    # recovery candidate; this remains a small automatic evidence pass rather
    # than a speculative full-video re-run.
    if rows and duration > 0.0:
        tail_start = max(float(rows[-1]["end"]), 0.0)
        tail_gap = duration - tail_start
        if missing_threshold <= tail_gap <= GAP_RECOVERY_MAX_TAIL_GAP_SECONDS:
            missing_ranges.append({"start": tail_start, "end": duration})
    return {
        "missingRanges": normalize_discovery_time_ranges(missing_ranges, duration_seconds=duration),
        "boundaryRanges": normalize_discovery_time_ranges(boundary_ranges, duration_seconds=duration),
    }


def build_boundary_recovery_scan_ranges(timed_text, boundary_ranges, *, duration_seconds=0.0):
    """Extend a boundary probe only into the primary row it is validating.

    The public boundary plan must end at the original primary OCR timestamp so
    the bridge can prove a retime is safe.  A private scan may continue for a
    short bounded interval into that target row to collect the two stable
    readings needed to confirm an earlier edge frame.
    """

    rows = [
        row
        for row in parse_timed_lines(timed_text)
        if row.get("start") is not None and row.get("end") is not None
    ]
    try:
        duration = max(float(duration_seconds or 0.0), 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    scan_ranges = []
    for boundary in boundary_ranges or []:
        if not isinstance(boundary, dict):
            continue
        try:
            scan_start = max(float(boundary["start"]), 0.0)
            target_start = float(boundary["end"])
        except (KeyError, TypeError, ValueError):
            continue
        target = next(
            (
                row
                for row in rows
                if abs(float(row["start"]) - target_start) <= 0.001
            ),
            None,
        )
        if target is None:
            continue
        target_end = max(float(target["end"]), target_start)
        scan_end = min(target_end, target_start + GAP_RECOVERY_BOUNDARY_CONSENSUS_SCAN_SECONDS)
        if duration > 0:
            scan_end = min(scan_end, duration)
        if scan_end <= scan_start:
            continue
        scan_ranges.append(
            {
                "start": round(scan_start, 3),
                "end": round(scan_end, 3),
                "targetStart": round(target_start, 3),
            }
        )
    return scan_ranges


def compare_text(text):
    return COMPARE_PUNCTUATION_PATTERN.sub("", str(text or "")).casefold()


def to_simplified_chinese(text):
    text = str(text or "")
    if not text or os.name != "nt":
        return text
    try:
        lcmap_simplified_chinese = 0x02000000
        mapper = ctypes.windll.kernel32.LCMapStringEx
        required = mapper("zh-CN", lcmap_simplified_chinese, text, len(text), None, 0, None, None, 0)
        if required <= 0:
            return text
        buffer = ctypes.create_unicode_buffer(required + 1)
        written = mapper(
            "zh-CN",
            lcmap_simplified_chinese,
            text,
            len(text),
            buffer,
            required,
            None,
            None,
            0,
        )
        return "".join(buffer[:written]) if written > 0 else text
    except Exception:
        return text


def text_similarity(left, right):
    left_key = compare_text(left)
    right_key = compare_text(right)
    if not left_key or not right_key:
        return 0.0, 0.0
    matcher = difflib.SequenceMatcher(None, left_key, right_key, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    return matcher.ratio(), matched / max(len(left_key), 1)


def latin_tokens(text):
    return [match.group(0).casefold() for match in LATIN_RUN_PATTERN.finditer(str(text or ""))]


def has_suspicious_mixed_script(text):
    tokens = latin_tokens(text)
    return bool(
        len(CJK_PATTERN.findall(str(text or ""))) >= 4
        and tokens
        and any(token not in ALLOWED_MIXED_SCRIPT_TOKENS for token in tokens)
    )


def cjk_text(text):
    return "".join(CJK_PATTERN.findall(str(text or "")))


JAPANESE_KANA_PATTERN = re.compile(r"[\u3040-\u30ff]")
HANGUL_PATTERN = re.compile(r"[\uac00-\ud7af]")


def subtitle_language_family(text):
    """Return the recognisable subtitle language family for one text layer.

    This is intentionally a script gate, not a guess based on translation or
    an external language service.  It is therefore deterministic in the
    offline PC pipeline: Chinese Han text, Latin-script text, Japanese Kana
    text, and Hangul text cannot be mistaken for one another when deciding
    whether vertically stacked detector boxes belong to one subtitle layer.
    """

    value = str(text or "")
    has_hangul = bool(HANGUL_PATTERN.search(value))
    has_kana = bool(JAPANESE_KANA_PATTERN.search(value))
    cjk_count = len(CJK_PATTERN.findall(value))
    latin_count = len(LATIN_PATTERN.findall(value))
    if has_hangul:
        if has_kana or latin_count:
            return "mixed"
        return "korean"
    if has_kana:
        # Japanese normally combines Kana and Kanji; Han characters therefore
        # remain part of this one language family rather than making it mixed.
        if latin_count:
            return "mixed"
        return "japanese"
    if cjk_count and latin_count:
        # A bilingual/mixed-script line is never safe to union with another
        # line. The original OCR language remains the only selection anchor.
        return "mixed"
    if cjk_count:
        return "chinese"
    if latin_count:
        return "latin"
    return ""


def subtitle_text_length(text):
    value = str(text or "")
    return len(
        CJK_PATTERN.findall(value)
        + JAPANESE_KANA_PATTERN.findall(value)
        + HANGUL_PATTERN.findall(value)
        + LATIN_PATTERN.findall(value)
    )


def normalize_recognized_subtitle_text(text):
    value = to_simplified_chinese(str(text or ""))
    family = subtitle_language_family(value)
    if family in {"latin", "korean"}:
        return re.sub(r"\s+", " ", value).strip()
    return re.sub(r"\s+", "", value).strip()


def physical_core_count():
    logical = max(int(os.cpu_count() or 1), 1)
    if os.name != "nt":
        return max(1, logical // 2 if logical >= 8 else logical)
    try:
        relation_processor_core = 0
        length = ctypes.c_ulong(0)
        kernel32 = ctypes.windll.kernel32
        kernel32.GetLogicalProcessorInformationEx(relation_processor_core, None, ctypes.byref(length))
        if length.value <= 0:
            return logical
        buffer = ctypes.create_string_buffer(length.value)
        if not kernel32.GetLogicalProcessorInformationEx(
            relation_processor_core,
            ctypes.byref(buffer),
            ctypes.byref(length),
        ):
            return logical
        offset = 0
        cores = 0
        while offset + 8 <= length.value:
            relationship = ctypes.c_ulong.from_buffer(buffer, offset).value
            size = ctypes.c_ulong.from_buffer(buffer, offset + 4).value
            if size < 8 or offset + size > length.value:
                break
            if relationship == relation_processor_core:
                cores += 1
            offset += size
        return max(cores, 1) if cores else logical
    except Exception:
        return logical


def parse_region(value):
    if isinstance(value, dict):
        parts = (
            value.get("x", value.get("left", 0.0)),
            value.get("y", value.get("top", 0.0)),
            value.get("width", 0.0),
            value.get("height", 0.0),
        )
    elif isinstance(value, (list, tuple)) and len(value) == 4:
        parts = value
    else:
        try:
            raw = str(value or "").strip()
            decoded = json.loads(raw) if raw.startswith("{") else None
            if isinstance(decoded, dict):
                return parse_region(decoded)
            parts = [float(part.strip()) for part in raw.split(",")]
        except (TypeError, ValueError, json.JSONDecodeError):
            parts = []
    if len(parts) != 4:
        return DEFAULT_REGION
    x, y, width, height = (float(part) for part in parts)
    width = min(max(width, 0.18), 1.0)
    height = min(max(height, 0.08), 1.0)
    x = min(max(x, 0.0), max(1.0 - width, 0.0))
    y = min(max(y, 0.0), max(1.0 - height, 0.0))
    return x, y, width, height


def configure_onnxruntime_directml_runtime():
    """Load the packaged DirectML wheel and its native DLLs in this process."""

    configured = str(os.environ.get("SHUYING_ORT_DIRECTML_DIR") or "").strip()
    if not configured:
        return None
    capi_dir = Path(configured).resolve()
    if not capi_dir.is_dir():
        raise RuntimeError(f"packaged DirectML runtime directory is missing: {capi_dir}")
    missing = [name for name in ("onnxruntime.dll", "DirectML.dll") if not (capi_dir / name).is_file()]
    if missing:
        raise RuntimeError(f"packaged DirectML runtime is incomplete: {', '.join(missing)}")

    package_root = capi_dir.parent.parent
    package_root_text = str(package_root)
    sys.path[:] = [entry for entry in sys.path if str(entry) != package_root_text]
    sys.path.insert(0, package_root_text)
    add_dll_directory = getattr(os, "add_dll_directory", None)
    capi_key = os.path.normcase(str(capi_dir))
    if callable(add_dll_directory) and capi_key not in _ONNXRUNTIME_DLL_DIRECTORY_HANDLES:
        _ONNXRUNTIME_DLL_DIRECTORY_HANDLES[capi_key] = add_dll_directory(str(capi_dir))
    return {"capiDir": capi_dir, "packageRoot": package_root}


def create_onnx_session(model_path, *, backend="directml", device=0):
    """Create one explicit ONNX Runtime session without provider fallback."""

    requested_backend = str(backend or "directml").strip().lower()
    packaged_runtime = configure_onnxruntime_directml_runtime() if requested_backend != "cpu" else None
    import onnxruntime as ort

    if packaged_runtime:
        runtime_origin = Path(str(getattr(ort, "__file__", "") or "")).resolve()
        if not runtime_origin.is_relative_to(packaged_runtime["packageRoot"]):
            raise RuntimeError(
                f"subtitle visual OCR imported ONNX Runtime outside packaged DirectML runtime: {runtime_origin}"
            )
    options = ort.SessionOptions()
    options.intra_op_num_threads = max(1, min(physical_core_count(), 4))
    options.inter_op_num_threads = 1
    options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.log_severity_level = 3
    if requested_backend == "cpu":
        providers = ["CPUExecutionProvider"]
        effective_device = -1
    else:
        available = list(ort.get_available_providers() or [])
        if "DmlExecutionProvider" not in available:
            raise RuntimeError("DirectML provider is required for subtitle visual OCR")
        options.enable_mem_pattern = False
        options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
        effective_device = max(int(device or 0), 0)
        providers = [("DmlExecutionProvider", {"device_id": effective_device})]
    session = ort.InferenceSession(str(model_path), sess_options=options, providers=providers)
    actual_providers = list(session.get_providers() or [])
    expected_provider = "CPUExecutionProvider" if requested_backend == "cpu" else "DmlExecutionProvider"
    if expected_provider not in actual_providers:
        raise RuntimeError(f"subtitle visual OCR started without required provider {expected_provider}")
    return session, {
        "backend": "cpu" if requested_backend == "cpu" else "directml",
        "provider": expected_provider,
        "providers": actual_providers,
        "device": effective_device,
        # get_providers() lists registered EPs, not per-node assignment.  In
        # DirectML mode session creation succeeds only when every graph node is
        # assigned without CPU fallback because the option above is enabled.
        "cpuEpFallbackDisabled": requested_backend != "cpu",
        "nodeAssignmentPolicy": "directml_only" if requested_backend != "cpu" else "cpu_only",
        "packagedRuntimeConfigured": bool(packaged_runtime),
    }


class SecondaryTextRecognizer:
    def __init__(self, model_path, *, backend="directml", device=0):
        self.session, self.inference = create_onnx_session(model_path, backend=backend, device=device)
        metadata = self.session.get_modelmeta().custom_metadata_map
        characters = str(metadata.get("character") or "").splitlines()
        if not characters:
            raise RuntimeError("secondary OCR model has no embedded character map")
        self.characters = ["blank", *characters, " "]
        self.input_name = self.session.get_inputs()[0].name
        self.recognition_batch_count = 0
        self.recognition_crop_count = 0
        self.recognition_max_batch_size = 0

    def _normalize_image(self, image):
        import cv2

        if image is None or not hasattr(image, "shape") or len(image.shape) < 2:
            return None
        height, width = image.shape[:2]
        if height < 4 or width < 8:
            return None
        target_height = 48
        target_width = max(96, min(1600, int(math.ceil(target_height * width / float(height)))))
        resized = cv2.resize(image, (target_width, target_height), interpolation=cv2.INTER_LINEAR)
        normalized = resized.astype("float32").transpose((2, 0, 1)) / 255.0
        return (normalized - 0.5) / 0.5

    def _decode_prediction(self, prediction):
        token_ids = prediction.argmax(axis=1)
        probabilities = prediction.max(axis=1)
        text = []
        confidence = []
        previous = -1
        for token_id, probability in zip(token_ids, probabilities):
            token_id = int(token_id)
            if token_id != 0 and token_id != previous and token_id < len(self.characters):
                text.append(self.characters[token_id])
                confidence.append(float(probability))
            previous = token_id
        return "".join(text).strip(), sum(confidence) / max(len(confidence), 1)

    def recognize_batch(self, images):
        """Recognize crops in bounded dynamic ONNX batches without reordering output.

        PaddleOCR's recognizer sorts crops by aspect ratio, pads every crop in
        a batch to that batch's maximum width, and invokes the model once per
        batch.  The bundled PP-OCRv6 model exposes dynamic batch and width
        dimensions, so retain that contract here while mapping decoded values
        back to the caller's original crop order.
        """

        import numpy as np

        source_images = list(images) if images is not None else []
        results = [("", 0.0) for _image in source_images]
        entries = []
        for index, image in enumerate(source_images):
            normalized = self._normalize_image(image)
            if normalized is None:
                continue
            entries.append((index, normalized))
        entries.sort(key=lambda item: (int(item[1].shape[2]), item[0]))
        for offset in range(0, len(entries), SECONDARY_RECOGNITION_BATCH_SIZE):
            batch_entries = entries[offset : offset + SECONDARY_RECOGNITION_BATCH_SIZE]
            batch_width = max(int(normalized.shape[2]) for _index, normalized in batch_entries)
            channels = int(batch_entries[0][1].shape[0])
            batch_height = int(batch_entries[0][1].shape[1])
            batch = np.zeros((len(batch_entries), channels, batch_height, batch_width), dtype=np.float32)
            for batch_index, (_index, normalized) in enumerate(batch_entries):
                batch[batch_index, :, :, : normalized.shape[2]] = normalized
            predictions = self.session.run(None, {self.input_name: batch})[0]
            self.recognition_batch_count = int(getattr(self, "recognition_batch_count", 0)) + 1
            self.recognition_crop_count = int(getattr(self, "recognition_crop_count", 0)) + len(batch_entries)
            self.recognition_max_batch_size = max(
                int(getattr(self, "recognition_max_batch_size", 0)),
                len(batch_entries),
            )
            for (index, _normalized), prediction in zip(batch_entries, predictions):
                results[index] = self._decode_prediction(prediction)
        return results

    def recognize(self, image):
        return self.recognize_batch([image])[0]


def probe_visual_runtime(model_path, *, backend="directml", device=0):
    """Execute the protected PP-OCR model with a real dynamic two-crop batch."""

    import numpy as np

    recognizer = SecondaryTextRecognizer(model_path, backend=backend, device=device)
    images = [
        np.zeros((48, 96, 3), dtype=np.uint8),
        np.zeros((48, 160, 3), dtype=np.uint8),
    ]
    results = recognizer.recognize_batch(images)
    if len(results) != len(images):
        raise RuntimeError(f"subtitle visual runtime probe returned {len(results)} rows for {len(images)} crops")
    batch_count = int(recognizer.recognition_batch_count)
    crop_count = int(recognizer.recognition_crop_count)
    max_batch_size = int(recognizer.recognition_max_batch_size)
    if batch_count != 1 or crop_count != 2 or max_batch_size != 2:
        raise RuntimeError(
            "subtitle visual runtime probe did not execute one dynamic two-crop inference batch: "
            f"batches={batch_count}, crops={crop_count}, maxBatch={max_batch_size}"
        )
    return {
        "ok": True,
        "probe": "subtitle_visual_dynamic_batch",
        "inferencePerformed": True,
        "inputBatchSize": 2,
        "recognitionBatchCount": batch_count,
        "recognitionCropCount": crop_count,
        "recognitionMaxBatchSize": max_batch_size,
        **recognizer.inference,
    }

class SubtitleTextDetector:
    """DB-style detector wrapper for the bundled PP-OCR detector ONNX.

    PaddleOCR thresholds a DB probability map, extracts text regions, then
    recognizes crops at the original resolution.  The bundled detector has
    its preprocessing embedded and expects four uint8 NHWC frames, so the
    wrapper preserves that model contract rather than inventing another one.
    """

    def __init__(self, model_path, *, backend="directml", device=0):
        self.session, self.inference = create_onnx_session(model_path, backend=backend, device=device)
        model_input = self.session.get_inputs()[0]
        self.input_name = model_input.name
        shape = list(model_input.shape or [])
        self.batch_size = int(shape[0]) if len(shape) >= 1 and isinstance(shape[0], int) and shape[0] > 0 else 4
        self.input_height = int(shape[1]) if len(shape) >= 3 and isinstance(shape[1], int) and shape[1] > 0 else 768
        self.input_width = int(shape[2]) if len(shape) >= 3 and isinstance(shape[2], int) and shape[2] > 0 else 960

    def detect_batch(self, frames, *, region=DEFAULT_DISCOVERY_REGION):
        import cv2
        import numpy as np

        if not frames:
            return []
        resized = [
            cv2.resize(frame, (self.input_width, self.input_height), interpolation=cv2.INTER_LINEAR)
            for frame in frames
        ]
        while len(resized) < self.batch_size:
            resized.append(resized[-1])
        output = self.session.run(None, {self.input_name: np.stack(resized, axis=0).astype(np.uint8)})[0]
        boxes = []
        for frame, probability in zip(frames, output[: len(frames)]):
            map_2d = probability[0] if getattr(probability, "ndim", 0) == 3 else probability
            boxes.append(discovery_text_boxes(map_2d, frame.shape[:2], region=region))
        return boxes


def white_text_boxes(image):
    import cv2
    import numpy as np

    blue, green, red = cv2.split(image)
    maximum = np.maximum(np.maximum(blue, green), red)
    minimum = np.minimum(np.minimum(blue, green), red)
    mask = ((minimum > 172) & ((maximum - minimum) < 62)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    component_count, _labels, stats, centers = cv2.connectedComponentsWithStats(mask, 8)
    image_height, image_width = mask.shape
    components = []
    for component_index in range(1, component_count):
        x, y, width, height, area = (int(value) for value in stats[component_index])
        if y < image_height * 0.08:
            continue
        if height < 10 or height > image_height * 0.82:
            continue
        if width < 3 or width > image_width * 0.24 or area < 22:
            continue
        components.append((x, y, width, height, area, float(centers[component_index][1])))

    groups = []
    center_tolerance = max(12.0, image_height * 0.13)
    for component in sorted(components, key=lambda item: item[5]):
        for group in groups:
            group_center = sum(item[5] for item in group) / len(group)
            if abs(component[5] - group_center) < center_tolerance:
                group.append(component)
                break
        else:
            groups.append([component])

    horizontal_groups = []
    for group in groups:
        ordered = sorted(group, key=lambda item: item[0])
        row_height = max(float(item[3]) for item in ordered)
        gap_tolerance = max(24.0, image_width * 0.035, row_height * 1.25)
        row_groups = []
        for component in ordered:
            if row_groups:
                right_edge = max(item[0] + item[2] for item in row_groups[-1])
                if component[0] - right_edge <= gap_tolerance:
                    row_groups[-1].append(component)
                    continue
            row_groups.append([component])
        horizontal_groups.extend(row_groups)

    boxes = []
    for group in horizontal_groups:
        x0 = min(item[0] for item in group)
        y0 = min(item[1] for item in group)
        x1 = max(item[0] + item[2] for item in group)
        y1 = max(item[1] + item[3] for item in group)
        span = x1 - x0
        if len(group) < 2 or span < max(70, image_width * 0.08):
            continue
        padding_x = max(10, int(round((y1 - y0) * 0.22)))
        padding_y = max(8, int(round((y1 - y0) * 0.20)))
        box = (
            max(0, x0 - padding_x),
            max(0, y0 - padding_y),
            min(image_width, x1 + padding_x),
            min(image_height, y1 + padding_y),
        )
        score = sum(item[4] for item in group) + span * 3 + len(group) * 100
        boxes.append((score, box))
    return [box for _score, box in sorted(boxes, reverse=True)]


def discovery_text_boxes(probability_map, frame_shape, *, region=DEFAULT_DISCOVERY_REGION):
    """Turn the detector probability map into conservative lower-frame boxes.

    This is the compact equivalent of PaddleOCR's DBPostProcess for this
    recovery path: threshold, connected regions, component confidence and
    geometry filtering.  Recognition crops are padded later; intentionally
    avoiding DB's broad unclip step prevents nearby scene text from entering
    a subtitle crop.
    """

    import cv2
    import numpy as np

    probability = np.asarray(probability_map, dtype=np.float32)
    if probability.ndim != 2 or probability.size == 0:
        return []
    map_height, map_width = probability.shape[:2]
    frame_height, frame_width = frame_shape[:2]
    region_x, region_y, region_width, region_height = parse_region(region)
    threshold_mask = (probability >= DISCOVERY_DETECTION_THRESHOLD).astype(np.uint8) * 255
    threshold_mask = cv2.morphologyEx(
        threshold_mask,
        cv2.MORPH_CLOSE,
        cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)),
    )
    component_count, labels, stats, _centers = cv2.connectedComponentsWithStats(threshold_mask, 8)
    minimum_width = max(32, int(round(map_width * 0.045)))
    boxes = []
    for component_index in range(1, component_count):
        x, y, width, height, area = (int(value) for value in stats[component_index])
        if width < minimum_width or height < 7 or height > map_height * 0.16 or area < 90:
            continue
        if width / max(height, 1) < 1.6:
            continue
        x0_ratio = x / float(map_width)
        y0_ratio = y / float(map_height)
        x1_ratio = (x + width) / float(map_width)
        y1_ratio = (y + height) / float(map_height)
        if x1_ratio < region_x or x0_ratio > region_x + region_width:
            continue
        # An overlap test admits creator watermarks that merely touch the top
        # edge of the lower subtitle band.  The text-line centre must itself
        # sit inside the band to be a subtitle candidate.
        if (y0_ratio + y1_ratio) / 2.0 < region_y or (y0_ratio + y1_ratio) / 2.0 > region_y + region_height:
            continue
        component_mask = labels[y : y + height, x : x + width] == component_index
        component_values = probability[y : y + height, x : x + width][component_mask]
        confidence = float(component_values.mean()) if component_values.size else 0.0
        if confidence < DISCOVERY_DETECTION_THRESHOLD:
            continue
        x0 = max(0, min(frame_width - 1, int(round(x0_ratio * frame_width))))
        y0 = max(0, min(frame_height - 1, int(round(y0_ratio * frame_height))))
        x1 = max(x0 + 1, min(frame_width, int(round(x1_ratio * frame_width))))
        y1 = max(y0 + 1, min(frame_height, int(round(y1_ratio * frame_height))))
        boxes.append((x0, y0, x1, y1, confidence))
    return sorted(boxes, key=lambda item: (item[1], item[0]))


def discovery_candidate_from_box(frame, box, recognizer):
    x0, y0, x1, y1, detection_confidence = box
    frame_height, frame_width = frame.shape[:2]
    box_height = max(y1 - y0, 1)
    pad_y = max(6, int(round(box_height * 0.60)))
    pad_x = max(8, int(round(box_height * 0.55)))
    crop_x0 = max(0, x0 - pad_x)
    crop_y0 = max(0, y0 - pad_y)
    crop_x1 = min(frame_width, x1 + pad_x)
    crop_y1 = min(frame_height, y1 + pad_y)
    text, confidence = recognizer.recognize(frame[crop_y0:crop_y1, crop_x0:crop_x1])
    text = to_simplified_chinese(re.sub(r"\s+", "", str(text or "")))
    compact = compare_text(text)
    cjk_count = len(CJK_PATTERN.findall(text))
    latin_count = len(LATIN_PATTERN.findall(text))
    if not compact or confidence < DISCOVERY_MIN_RECOGNITION_CONFIDENCE:
        return None
    if cjk_count < 2 and latin_count < 4:
        return None
    return {
        "text": text,
        "confidence": float(confidence),
        "detectionConfidence": float(detection_confidence),
        "roi": (
            round(crop_x0 / max(frame_width, 1), 5),
            round(crop_y0 / max(frame_height, 1), 5),
            round((crop_x1 - crop_x0) / max(frame_width, 1), 5),
            round((crop_y1 - crop_y0) / max(frame_height, 1), 5),
        ),
    }


def discovery_text_matches(left, right):
    similarity, coverage = text_similarity(left, right)
    return bool(similarity >= DISCOVERY_TEXT_SIMILARITY and coverage >= 0.80)


def merge_discovery_candidates(candidates, *, sample_interval, duration_seconds):
    """Merge adjacent, similar readings into persistent timed subtitle tracks."""

    interval = max(float(sample_interval or 0.0), 0.1)
    duration = max(float(duration_seconds or 0.0), 0.0)
    tracks = []
    for candidate in sorted(candidates or [], key=lambda item: (float(item.get("time") or 0.0), str(item.get("text") or ""))):
        candidate_time = max(float(candidate.get("time") or 0.0), 0.0)
        candidate_roi = candidate.get("roi") or (0.0, 0.0, 0.0, 0.0)
        candidate_center_y = float(candidate_roi[1]) + float(candidate_roi[3]) / 2.0
        best_track = None
        best_score = -1.0
        for track in tracks:
            gap = candidate_time - float(track["lastTime"])
            if gap < -0.001 or gap > interval * 1.75:
                continue
            track_roi = track.get("lastRoi") or (0.0, 0.0, 0.0, 0.0)
            track_center_y = float(track_roi[1]) + float(track_roi[3]) / 2.0
            if abs(candidate_center_y - track_center_y) > 0.09:
                continue
            similarity, coverage = text_similarity(track["text"], candidate.get("text"))
            if not discovery_text_matches(track["text"], candidate.get("text")):
                continue
            score = similarity + coverage
            if score > best_score:
                best_track = track
                best_score = score
        if best_track is None:
            tracks.append(
                {
                    "text": str(candidate.get("text") or "").strip(),
                    "bestConfidence": float(candidate.get("confidence") or 0.0),
                    "firstTime": candidate_time,
                    "lastTime": candidate_time,
                    "lastRoi": candidate_roi,
                    "samples": [candidate],
                }
            )
            continue
        best_track["samples"].append(candidate)
        best_track["lastTime"] = candidate_time
        best_track["lastRoi"] = candidate_roi
        if float(candidate.get("confidence") or 0.0) > float(best_track.get("bestConfidence") or 0.0):
            best_track["text"] = str(candidate.get("text") or "").strip()
            best_track["bestConfidence"] = float(candidate.get("confidence") or 0.0)

    fragments = []
    for track in tracks:
        samples = list(track.get("samples") or [])
        if len(samples) < DISCOVERY_MIN_STABLE_SAMPLES:
            continue
        rois = [sample.get("roi") or (0.0, 0.0, 0.0, 0.0) for sample in samples]
        roi = tuple(round(float(statistics.median([entry[index] for entry in rois])), 5) for index in range(4))
        start = max(0.0, float(track["firstTime"]) - interval / 2.0)
        end = float(track["lastTime"]) + interval / 2.0
        if duration > 0:
            end = min(duration, end)
        if end <= start:
            continue
        fragments.append(
            {
                "start": round(start, 3),
                "end": round(end, 3),
                # The fragment range includes half a sample interval on each
                # side. Keep the observed sample bounds too: a boundary
                # retime must never claim text was readable before its first
                # accepted frame.
                "firstSampleSeconds": round(float(track["firstTime"]), 3),
                "lastSampleSeconds": round(float(track["lastTime"]), 3),
                "text": str(track.get("text") or "").strip(),
                "confidence": round(statistics.fmean(float(sample.get("confidence") or 0.0) for sample in samples), 4),
                "detectionConfidence": round(statistics.fmean(float(sample.get("detectionConfidence") or 0.0) for sample in samples), 4),
                "sampleCount": len(samples),
                "roi": {"x": roi[0], "y": roi[1], "width": roi[2], "height": roi[3]},
            }
        )
    return sorted(fragments, key=lambda item: (float(item["start"]), float(item["roi"]["y"])))


def discovery_fragment_geometry(fragment):
    """Return normalized centre/size geometry for one merged text track."""

    roi = fragment.get("roi") or {}
    x = max(0.0, min(float(roi.get("x") or 0.0), 1.0))
    y = max(0.0, min(float(roi.get("y") or 0.0), 1.0))
    width = max(0.0, min(float(roi.get("width") or 0.0), 1.0 - x))
    height = max(0.0, min(float(roi.get("height") or 0.0), 1.0 - y))
    return x + width / 2.0, y + height / 2.0, width, height


def discovery_fragment_overlap_seconds(left, right):
    left_start = float(left.get("start") or 0.0)
    left_end = max(left_start, float(left.get("end") or left_start))
    right_start = float(right.get("start") or 0.0)
    right_end = max(right_start, float(right.get("end") or right_start))
    return max(0.0, min(left_end, right_end) - max(left_start, right_start))


def filter_discovery_fragments(fragments):
    """Keep automatic caption tracks while rejecting known overlay geometry.

    Small text at an extreme horizontal edge is treated as a watermark/scene
    overlay. For the remaining upper tracks, a short, horizontally offset
    reading is rejected only when a much wider lower track runs concurrently.
    True two-line subtitles remain: their upper and lower lines have aligned
    horizontal centres. This needs no user-selected subtitle region.
    """

    source = [dict(item) for item in (fragments or []) if isinstance(item, dict)]
    kept = []
    rejected = []
    for fragment in source:
        center_x, _center_y, width, _height = discovery_fragment_geometry(fragment)
        if width <= DISCOVERY_LATERAL_SMALL_MAX_WIDTH and (
            center_x <= DISCOVERY_LATERAL_EDGE_CENTER or center_x >= 1.0 - DISCOVERY_LATERAL_EDGE_CENTER
        ):
            rejected.append({**fragment, "reason": "small_lateral_overlay"})
            continue
        kept.append(fragment)

    accepted = []
    for fragment in kept:
        center_x, center_y, width, _height = discovery_fragment_geometry(fragment)
        reject = False
        if center_y <= DISCOVERY_UPPER_LANE_MAX_CENTER_Y:
            for lower in kept:
                if lower is fragment:
                    continue
                lower_x, lower_y, lower_width, _lower_height = discovery_fragment_geometry(lower)
                if lower_y - center_y < DISCOVERY_MIN_INTERLANE_VERTICAL_SEPARATION:
                    continue
                if discovery_fragment_overlap_seconds(fragment, lower) < DISCOVERY_MIN_INTERLANE_OVERLAP_SECONDS:
                    continue
                if (
                    width <= lower_width * DISCOVERY_SMALL_UPPER_WIDTH_RATIO
                    and abs(center_x - lower_x) > DISCOVERY_MAX_ALIGNED_LINE_CENTER_DELTA
                ):
                    reject = True
                    break
        if reject:
            rejected.append({**fragment, "reason": "small_offset_upper_overlay"})
        else:
            accepted.append(fragment)
    return accepted, rejected


def discovery_timestamp(seconds):
    milliseconds = max(0, int(round(float(seconds or 0.0) * 1000)))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    seconds_part, milliseconds = divmod(milliseconds, 1000)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{seconds_part:02d}.{milliseconds:03d}"
    return f"{minutes:02d}:{seconds_part:02d}.{milliseconds:03d}"


def discovery_fragments_to_result(fragments, *, duration_seconds):
    fragments = list(fragments or [])
    timed_text = "\n".join(
        f"[{discovery_timestamp(item['start'])} - {discovery_timestamp(item['end'])}] {item['text']}"
        for item in fragments
        if str(item.get("text") or "").strip()
    )
    covered_seconds = 0.0
    merged_end = None
    for item in sorted(fragments, key=lambda value: float(value["start"])):
        start = float(item["start"])
        end = max(start, float(item["end"]))
        if merged_end is None or start > merged_end:
            covered_seconds += end - start
            merged_end = end
        elif end > merged_end:
            covered_seconds += end - merged_end
            merged_end = end
    duration = max(float(duration_seconds or 0.0), 0.0)
    coverage_ratio = covered_seconds / duration if duration > 0 else 0.0
    confidences = [float(item.get("confidence") or 0.0) for item in fragments]
    detector_confidences = [float(item.get("detectionConfidence") or 0.0) for item in fragments]
    average_confidence = statistics.fmean(confidences) if confidences else 0.0
    rois = [item.get("roi") or {} for item in fragments]
    candidate_roi = {}
    roi_confidence = 0.0
    if rois:
        x0 = max(0.0, min(float(roi.get("x") or 0.0) for roi in rois) - 0.02)
        y0 = max(0.0, min(float(roi.get("y") or 0.0) for roi in rois) - 0.03)
        x1 = min(1.0, max(float(roi.get("x") or 0.0) + float(roi.get("width") or 0.0) for roi in rois) + 0.02)
        y1 = min(1.0, max(float(roi.get("y") or 0.0) + float(roi.get("height") or 0.0) for roi in rois) + 0.03)
        candidate_roi = {
            "x": round(x0, 4),
            "y": round(y0, 4),
            "width": round(max(x1 - x0, 0.0), 4),
            "height": round(max(y1 - y0, 0.0), 4),
        }
        stability = min(1.0, sum(int(item.get("sampleCount") or 0) for item in fragments) / max(len(fragments) * 2, 1))
        roi_confidence = average_confidence * (statistics.fmean(detector_confidences) if detector_confidences else 0.0) * stability
    high_confidence = bool(
        len(fragments) >= DISCOVERY_MIN_STABLE_FRAGMENTS
        and coverage_ratio >= DISCOVERY_MIN_COVERAGE_RATIO
        and average_confidence >= DISCOVERY_MIN_AVERAGE_CONFIDENCE
        and roi_confidence >= 0.70
    )
    return timed_text, {
        "stableFragmentCount": len(fragments),
        "timedCoverageSeconds": round(covered_seconds, 3),
        "videoDurationSeconds": round(duration, 3),
        "coverageRatio": round(coverage_ratio, 4),
        "averageConfidence": round(average_confidence, 4),
        "candidateRoi": candidate_roi,
        "candidateRoiConfidence": round(roi_confidence, 4),
        "highConfidence": high_confidence,
        "fragments": fragments,
    }


def iter_discovery_sampled_frames(capture, sample_interval, *, time_ranges=None):
    """Emit nearest-source frames at the requested cadence.

    A requested 0.1-second cadence cannot be represented by one fixed frame
    step on a 25fps source: rounding it to two frames silently becomes 0.08
    seconds.  Target each requested timestamp instead, which naturally
    alternates two and three source frames while preserving every 0.1-second
    evidence point to within half a source frame.
    """

    import cv2

    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    if not math.isfinite(fps) or fps <= 0.1:
        fps = 25.0
    interval = max(float(sample_interval or 0.0), 0.1)

    def next_target_frame(start_seconds, sample_index, previous_target):
        requested = max(float(start_seconds or 0.0), 0.0) + sample_index * interval
        target = max(int(round(requested * fps)), 0)
        return max(target, previous_target + 1)

    if time_ranges is not None:
        for entry in time_ranges:
            start_seconds = max(float(entry.get("start") or 0.0), 0.0)
            end_seconds = max(float(entry.get("end") or start_seconds), start_seconds)
            start_frame = max(int(math.ceil(start_seconds * fps - 1e-6)), 0)
            end_frame = max(int(math.ceil(end_seconds * fps - 1e-6)), start_frame)
            if end_frame <= start_frame:
                continue
            capture.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
            current_frame_index = start_frame - 1
            previous_target = start_frame - 1
            sample_index = 0
            while current_frame_index + 1 < end_frame and capture.grab():
                current_frame_index += 1
                next_frame = max(
                    start_frame,
                    next_target_frame(start_seconds, sample_index, previous_target),
                )
                if current_frame_index < next_frame:
                    continue
                ok, frame = capture.retrieve()
                if ok and frame is not None:
                    yield current_frame_index / fps, frame
                previous_target = current_frame_index
                sample_index += 1
        return
    frame_index = -1
    previous_target = -1
    sample_index = 0
    while capture.grab():
        frame_index += 1
        next_frame = next_target_frame(0.0, sample_index, previous_target)
        if frame_index < next_frame:
            continue
        ok, frame = capture.retrieve()
        if ok and frame is not None:
            yield frame_index / fps, frame
        previous_target = frame_index
        sample_index += 1


def resolve_discovery_sampling_profile(profile=DISCOVERY_PROFILE_STANDARD, sample_interval=None):
    """Resolve internal discovery cadence without adding a UI-facing setting."""

    profile_name = str(profile or DISCOVERY_PROFILE_STANDARD).strip().lower()
    if profile_name == DISCOVERY_PROFILE_AUTOMATIC_RECOVERY:
        return {
            "name": DISCOVERY_PROFILE_AUTOMATIC_RECOVERY,
            "sampleIntervalSeconds": AUTOMATIC_RECOVERY_SAMPLE_INTERVAL,
        }
    try:
        interval = float(DEFAULT_DISCOVERY_SAMPLE_INTERVAL if sample_interval is None else sample_interval)
    except (TypeError, ValueError):
        interval = DEFAULT_DISCOVERY_SAMPLE_INTERVAL
    if not math.isfinite(interval) or interval <= 0:
        interval = DEFAULT_DISCOVERY_SAMPLE_INTERVAL
    return {
        "name": DISCOVERY_PROFILE_STANDARD,
        "sampleIntervalSeconds": round(max(interval, 0.1), 3),
    }


def parse_discovery_time_ranges(value):
    """Parse the internal range contract used by the discovery runner."""

    if value is None or value == "":
        return None
    raw = value
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ValueError("--time-ranges must be a JSON array of {start, end} objects") from error
    if not isinstance(raw, list):
        raise ValueError("time_ranges must be a JSON array of {start, end} objects")
    parsed = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError(f"time_ranges[{index}] must be an object with start and end")
        try:
            start = float(entry["start"])
            end = float(entry["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"time_ranges[{index}] must include numeric start and end") from error
        if not math.isfinite(start) or not math.isfinite(end) or end <= start:
            raise ValueError(f"time_ranges[{index}] must have a finite end greater than start")
        parsed.append({"start": start, "end": end})
    return parsed


def normalize_discovery_time_ranges(time_ranges, *, duration_seconds=0.0):
    """Clip, sort and merge half-open ranges without changing their cadence."""

    parsed = parse_discovery_time_ranges(time_ranges)
    if parsed is None:
        return []
    duration = float(duration_seconds or 0.0)
    bounded = []
    for entry in parsed:
        start = max(float(entry["start"]), 0.0)
        end = float(entry["end"])
        if math.isfinite(duration) and duration > 0:
            end = min(end, duration)
        if end <= start:
            continue
        bounded.append({"start": round(start, 3), "end": round(end, 3)})
    merged = []
    for entry in sorted(bounded, key=lambda item: (item["start"], item["end"])):
        if merged and entry["start"] <= merged[-1]["end"]:
            merged[-1]["end"] = round(max(merged[-1]["end"], entry["end"]), 3)
        else:
            merged.append(dict(entry))
    return merged


def discover_timed_text(
    video_path,
    model_path,
    detector_model_path,
    *,
    region=DEFAULT_DISCOVERY_REGION,
    sample_interval=DEFAULT_DISCOVERY_SAMPLE_INTERVAL,
    recovery_profile=DISCOVERY_PROFILE_STANDARD,
    time_ranges=None,
    backend="directml",
    device=0,
):
    import cv2

    started_at = time.perf_counter()
    sampling_profile = resolve_discovery_sampling_profile(recovery_profile, sample_interval)
    resolved_sample_interval = float(sampling_profile["sampleIntervalSeconds"])
    requested_time_ranges = parse_discovery_time_ranges(time_ranges)
    report = {
        "enabled": False,
        "policy": "ppocr-db-det-ctc-visual-discovery-v1",
        "profile": sampling_profile["name"],
        "sampleIntervalSeconds": resolved_sample_interval,
        "sampleCount": 0,
        "decodedSampleCount": 0,
        "detectedBoxCount": 0,
        "recognizedCandidateCount": 0,
        "stableFragmentCount": 0,
        "highConfidence": False,
        "requestedTimeRanges": requested_time_ranges or [],
        "normalizedTimeRanges": [],
        "decodedRangeSeconds": 0.0,
        "elapsedSeconds": 0.0,
    }
    if not Path(video_path).is_file() or not Path(model_path).is_file() or not Path(detector_model_path).is_file():
        report["status"] = "resource_missing"
        return "", report
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        report["status"] = "video_open_failed"
        return "", report
    duration = 0.0
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        if math.isfinite(fps) and fps > 0.1 and math.isfinite(frame_count) and frame_count > 0:
            duration = frame_count / fps
        normalized_time_ranges = normalize_discovery_time_ranges(
            requested_time_ranges,
            duration_seconds=duration,
        )
        report["normalizedTimeRanges"] = normalized_time_ranges
        report["decodedRangeSeconds"] = round(
            sum(float(entry["end"]) - float(entry["start"]) for entry in normalized_time_ranges)
            if requested_time_ranges is not None
            else duration,
            3,
        )
        if requested_time_ranges is not None and not normalized_time_ranges:
            report["enabled"] = True
            report["status"] = "no_requested_ranges"
            return "", report
        recognizer = SecondaryTextRecognizer(model_path, backend=backend, device=device)
        detector = SubtitleTextDetector(detector_model_path, backend=backend, device=device)
        recognizer_inference = dict(getattr(recognizer, "inference", {}) or {})
        detector_inference = dict(getattr(detector, "inference", {}) or {})
        report["inference"] = {
            "recognizer": recognizer_inference,
            "detector": detector_inference,
        }
        report.update(recognizer_inference)
        candidates = []
        batch = []

        def consume_batch():
            if not batch:
                return
            frames = [frame for _seconds, frame in batch]
            detections = detector.detect_batch(frames, region=region)
            for (seconds, frame), boxes in zip(batch, detections):
                report["sampleCount"] += 1
                report["decodedSampleCount"] += 1
                report["detectedBoxCount"] += len(boxes)
                for box in boxes:
                    candidate = discovery_candidate_from_box(frame, box, recognizer)
                    if candidate is None:
                        continue
                    candidate["time"] = round(float(seconds), 3)
                    candidates.append(candidate)
            batch.clear()

        sampler = (
            iter_discovery_sampled_frames(capture, resolved_sample_interval, time_ranges=normalized_time_ranges)
            if requested_time_ranges is not None
            else iter_discovery_sampled_frames(capture, resolved_sample_interval)
        )
        for seconds, frame in sampler:
            batch.append((seconds, frame))
            if len(batch) >= detector.batch_size:
                consume_batch()
        consume_batch()
        report["recognizedCandidateCount"] = len(candidates)
        fragments = merge_discovery_candidates(
            candidates,
            sample_interval=resolved_sample_interval,
            duration_seconds=duration,
        )
        fragments, rejected_fragments = filter_discovery_fragments(fragments)
        timed_text, summary = discovery_fragments_to_result(fragments, duration_seconds=duration)
        report.update(summary)
        report["filteredOverlayFragmentCount"] = len(rejected_fragments)
        report["filteredOverlayFragments"] = [
            {
                "start": item.get("start"),
                "end": item.get("end"),
                "text": item.get("text"),
                "reason": item.get("reason"),
                "roi": item.get("roi"),
            }
            for item in rejected_fragments
        ]
        report["enabled"] = True
        report["status"] = "ok"
        return timed_text, report
    finally:
        capture.release()
        report["elapsedSeconds"] = round(time.perf_counter() - started_at, 3)


def crop_normalized_region(frame, region):
    frame_height, frame_width = frame.shape[:2]
    x, y, width, height = region
    x0 = max(0, min(frame_width - 1, int(round(x * frame_width))))
    y0 = max(0, min(frame_height - 1, int(round(y * frame_height))))
    x1 = max(x0 + 1, min(frame_width, int(round((x + width) * frame_width))))
    y1 = max(y0 + 1, min(frame_height, int(round((y + height) * frame_height))))
    return frame[y0:y1, x0:x1]


def recover_direct_region_fragments(
    sampled_frames,
    recognizer,
    *,
    region=DEFAULT_GAP_RECOVERY_REGION,
    sample_interval=GAP_RECOVERY_SAMPLE_INTERVAL,
    duration_seconds=0.0,
    batch_size=GAP_RECOVERY_RECOGNITION_BATCH_SIZE,
    boundary_consensus=False,
):
    """Read a known subtitle band directly when the detector returned no box.

    This is intentionally limited to caller-provided OCR-gap windows.  The
    ordinary DB detector remains the general discovery path; direct reading is
    evidence recovery for the documented failure mode where bright hard text
    blends into a bright scene and DB yields no contour at all.
    """

    normalized_region = parse_region(region)
    prepared = []
    for seconds, frame in sampled_frames or []:
        if frame is None:
            continue
        image = crop_normalized_region(frame, normalized_region)
        if getattr(image, "size", 0) <= 0:
            continue
        prepared.append((round(max(float(seconds or 0.0), 0.0), 3), image))

    try:
        effective_batch_size = max(int(batch_size), 1)
    except (TypeError, ValueError):
        effective_batch_size = GAP_RECOVERY_RECOGNITION_BATCH_SIZE
    batch_recognize = getattr(recognizer, "recognize_batch", None)
    stable_candidates = []
    timing_candidates = []
    for offset in range(0, len(prepared), effective_batch_size):
        entries = prepared[offset : offset + effective_batch_size]
        images = [image for _seconds, image in entries]
        if callable(batch_recognize):
            readings = list(batch_recognize(images))
            if len(readings) != len(entries):
                raise RuntimeError("secondary OCR batch result count does not match input crop count")
        else:
            readings = [recognizer.recognize(image) for image in images]
        for (seconds, _image), reading in zip(entries, readings):
            try:
                text, confidence = reading
            except (TypeError, ValueError):
                continue
            text = to_simplified_chinese(re.sub(r"\s+", "", str(text or "")))
            confidence = float(confidence or 0.0)
            if len(CJK_PATTERN.findall(text)) < 2:
                continue
            candidate = {
                "time": seconds,
                "text": text,
                "confidence": confidence,
                # No DB box exists in this path.  The direct region is an
                # auto-selected lower subtitle lane, not a detector result.
                "detectionConfidence": 1.0,
                "roi": normalized_region,
            }
            if confidence >= GAP_RECOVERY_MIN_RECOGNITION_CONFIDENCE:
                stable_candidates.append(candidate)
            if boundary_consensus and confidence >= GAP_RECOVERY_TIMING_MIN_RECOGNITION_CONFIDENCE:
                timing_candidates.append(candidate)

    fragments = merge_discovery_candidates(
        stable_candidates,
        sample_interval=sample_interval,
        duration_seconds=duration_seconds,
    )
    if not boundary_consensus:
        return fragments

    for fragment in fragments:
        first_stable_seconds = float(fragment.get("firstSampleSeconds", fragment.get("start") or 0.0))
        matching_early_samples = [
            candidate
            for candidate in timing_candidates
            if (
                first_stable_seconds - GAP_RECOVERY_BOUNDARY_CONSENSUS_LOOKBACK_SECONDS - 0.001
                <= float(candidate.get("time") or 0.0)
                <= first_stable_seconds + 0.001
                and discovery_text_matches(str(candidate.get("text") or ""), str(fragment.get("text") or ""))
            )
        ]
        if matching_early_samples:
            fragment["firstConsistentSampleSeconds"] = round(
                min(float(candidate["time"]) for candidate in matching_early_samples),
                3,
            )
    return fragments


def coalesce_gap_recovery_fragments(fragments, missing_ranges):
    """Collapse scene-cut OCR variants without joining distinct captions."""

    ranges = [entry for entry in (missing_ranges or []) if isinstance(entry, dict)]

    def containing_range_index(fragment):
        try:
            start = float(fragment.get("start"))
            end = float(fragment.get("end"))
        except (AttributeError, TypeError, ValueError):
            return None
        for index, time_range in enumerate(ranges):
            try:
                range_start = float(time_range.get("start"))
                range_end = float(time_range.get("end"))
            except (AttributeError, TypeError, ValueError):
                continue
            if start >= range_start - 0.001 and end <= range_end + 0.001 and end > start:
                return index
        return None

    def representative_score(fragment):
        compact_length = len(compare_text(str(fragment.get("text") or "")))
        confidence = max(0.0, min(float(fragment.get("confidence") or 0.0), 1.0))
        sample_count = max(int(fragment.get("sampleCount") or 0), 0)
        return confidence + min(sample_count, 20) * 0.005 + min(compact_length, 40) * 0.001

    clusters = []
    ordered = sorted(
        (dict(fragment) for fragment in (fragments or []) if isinstance(fragment, dict)),
        key=lambda fragment: (float(fragment.get("start") or 0.0), float(fragment.get("end") or 0.0)),
    )
    for fragment in ordered:
        range_index = containing_range_index(fragment)
        best_cluster = None
        best_similarity = -1.0
        for cluster in reversed(clusters):
            if cluster["rangeIndex"] != range_index or range_index is None:
                continue
            gap = float(fragment.get("start") or 0.0) - float(cluster["end"])
            if gap < -0.001 or gap > GAP_RECOVERY_NEAR_DUPLICATE_MAX_GAP_SECONDS:
                continue
            representative = cluster["representative"]
            similarity, coverage = text_similarity(representative.get("text"), fragment.get("text"))
            reverse_coverage = text_similarity(fragment.get("text"), representative.get("text"))[1]
            if similarity < DISCOVERY_TEXT_SIMILARITY or min(coverage, reverse_coverage) < 0.80:
                continue
            representative_confidence = float(representative.get("confidence") or 0.0)
            fragment_confidence = float(fragment.get("confidence") or 0.0)
            if min(representative_confidence, fragment_confidence) > GAP_RECOVERY_NEAR_DUPLICATE_WEAK_CONFIDENCE:
                continue
            if similarity > best_similarity:
                best_cluster = cluster
                best_similarity = similarity
        if best_cluster is None:
            clusters.append(
                {
                    "rangeIndex": range_index,
                    "start": float(fragment.get("start") or 0.0),
                    "end": float(fragment.get("end") or 0.0),
                    "representative": fragment,
                    "members": [fragment],
                }
            )
            continue
        best_cluster["members"].append(fragment)
        best_cluster["start"] = min(best_cluster["start"], float(fragment.get("start") or 0.0))
        best_cluster["end"] = max(best_cluster["end"], float(fragment.get("end") or 0.0))
        if representative_score(fragment) > representative_score(best_cluster["representative"]):
            best_cluster["representative"] = fragment

    coalesced = []
    for cluster in clusters:
        representative = dict(cluster["representative"])
        members = cluster["members"]
        representative["start"] = round(cluster["start"], 3)
        representative["end"] = round(cluster["end"], 3)
        if len(members) > 1:
            representative["firstSampleSeconds"] = round(
                min(float(member.get("firstSampleSeconds", member.get("start") or 0.0)) for member in members),
                3,
            )
            representative["lastSampleSeconds"] = round(
                max(float(member.get("lastSampleSeconds", member.get("end") or 0.0)) for member in members),
                3,
            )
            representative["sampleCount"] = sum(max(int(member.get("sampleCount") or 0), 0) for member in members)
            representative["coalescedFragmentCount"] = len(members)
        coalesced.append(representative)
    return sorted(coalesced, key=lambda fragment: (float(fragment.get("start") or 0.0), float(fragment.get("end") or 0.0)))


def apply_gap_recovery_to_timed_text(timed_text, plan, missing_fragments, boundary_fragments):
    """Insert direct OCR evidence only inside planned gaps and retime matches.

    The original OCR rows are never replaced by a direct-region read.  New
    text can be inserted only into a gap the primary timeline already proves;
    a boundary read can only move the start of its matching next row earlier.
    """

    rows = parse_timed_lines(timed_text)
    plan = plan if isinstance(plan, dict) else {}
    missing_ranges = plan.get("missingRanges") if isinstance(plan.get("missingRanges"), list) else []
    boundary_ranges = plan.get("boundaryRanges") if isinstance(plan.get("boundaryRanges"), list) else []
    report = {
        "insertedLineCount": 0,
        "retimedLineCount": 0,
        "inserted": [],
        "retimed": [],
    }

    def fragment_in_range(fragment, time_range, *, use_observed_sample_bounds=False):
        try:
            start_key = "firstSampleSeconds" if use_observed_sample_bounds else "start"
            end_key = "lastSampleSeconds" if use_observed_sample_bounds else "end"
            start = float(fragment.get(start_key, fragment.get("start")))
            end = float(fragment.get(end_key, fragment.get("end")))
            range_start = float(time_range.get("start"))
            range_end = float(
                time_range.get("scanEnd", time_range.get("end"))
                if use_observed_sample_bounds
                else time_range.get("end")
            )
        except (AttributeError, TypeError, ValueError):
            return False
        return start >= range_start - 0.001 and end <= range_end + 0.001 and end > start

    existing_keys = {compare_text(str(row.get("text") or "")) for row in rows}
    inserted = []
    for fragment in missing_fragments or []:
        text = str(fragment.get("text") or "").strip() if isinstance(fragment, dict) else ""
        key = compare_text(text)
        confidence = float(fragment.get("confidence") or 0.0) if isinstance(fragment, dict) else 0.0
        if not key or len(CJK_PATTERN.findall(text)) < 2 or confidence < GAP_RECOVERY_MIN_RECOGNITION_CONFIDENCE:
            continue
        if key in existing_keys or any(compare_text(str(item.get("text") or "")) == key for item in inserted):
            continue
        if not any(fragment_in_range(fragment, time_range) for time_range in missing_ranges if isinstance(time_range, dict)):
            continue
        inserted.append(
            {
                "line_index": len(rows) + len(inserted),
                "prefix": "",
                "start": round(float(fragment["start"]), 3),
                "end": round(float(fragment["end"]), 3),
                "text": text,
                "confidence": confidence,
                "recovered": True,
            }
        )
        existing_keys.add(key)

    for boundary in boundary_ranges:
        if not isinstance(boundary, dict):
            continue
        try:
            boundary_end = float(boundary["end"])
        except (KeyError, TypeError, ValueError):
            continue
        target_index = next(
            (
                index
                for index, row in enumerate(rows)
                if row.get("start") is not None and abs(float(row["start"]) - boundary_end) <= 0.001
            ),
            None,
        )
        if target_index is None:
            continue
        target = rows[target_index]
        candidates = [
            fragment
            for fragment in (boundary_fragments or [])
            if isinstance(fragment, dict) and fragment_in_range(fragment, boundary, use_observed_sample_bounds=True)
        ]
        if not candidates:
            continue
        accepted_candidates = []
        for candidate in candidates:
            similarity, coverage = text_similarity(str(target.get("text") or ""), str(candidate.get("text") or ""))
            confidence = float(candidate.get("confidence") or 0.0)
            try:
                first_consistent_seconds = float(candidate.get("firstConsistentSampleSeconds"))
                first_sample_seconds = float(candidate.get("firstSampleSeconds", candidate.get("start") or 0.0))
            except (TypeError, ValueError):
                first_consistent_seconds = None
                first_sample_seconds = None
            normal_match = similarity >= 0.82 and coverage >= 0.75
            # Timing consensus is intentionally narrower than text insertion
            # or correction: the later stable visual reading proves the line,
            # and the earlier similar edge frame can move only this row's
            # timestamp. The primary text remains the output body.
            timing_only_match = bool(
                first_consistent_seconds is not None
                and first_sample_seconds is not None
                and first_consistent_seconds <= first_sample_seconds + 0.001
                and similarity >= 0.81
                and coverage >= 0.80
            )
            if confidence < GAP_RECOVERY_MIN_RECOGNITION_CONFIDENCE or not (normal_match or timing_only_match):
                continue
            accepted_candidates.append((candidate, similarity, coverage, timing_only_match))
        if not accepted_candidates:
            continue
        candidate, similarity, coverage, timing_only_match = max(
            accepted_candidates,
            key=lambda item: (item[1] + item[2] + float(item[0].get("confidence") or 0.0), item[1]),
        )
        confidence = float(candidate.get("confidence") or 0.0)
        previous_end = float(rows[target_index - 1].get("end") or 0.0) if target_index else 0.0
        # A fragment's start is a coverage interval, not an observed OCR
        # moment. Only an accepted, stable first sample may move a row earlier.
        observed_start = candidate.get("firstSampleSeconds", candidate.get("start") or target["start"])
        if timing_only_match:
            observed_start = candidate.get("firstConsistentSampleSeconds", observed_start)
        new_start = max(previous_end, float(observed_start))
        old_start = float(target["start"])
        if new_start >= old_start - 0.001:
            continue
        target["start"] = round(new_start, 3)
        target["retimed"] = True
        report["retimed"].append(
            {
                "lineIndex": int(target.get("line_index") or target_index),
                "from": round(old_start, 3),
                "to": round(new_start, 3),
                "evidence": str(candidate.get("text") or ""),
                "confidence": round(confidence, 4),
                "firstSampleSeconds": round(float(candidate.get("firstSampleSeconds", candidate.get("start") or old_start)), 3),
                **(
                    {"firstConsistentSampleSeconds": round(float(candidate["firstConsistentSampleSeconds"]), 3)}
                    if timing_only_match
                    else {}
                ),
            }
        )

    if inserted:
        primary_rows = [
            row
            for row in rows
            if row.get("start") is not None and row.get("end") is not None
        ]
        primary_rows.sort(key=lambda row: (float(row.get("start") or 0.0), float(row.get("end") or 0.0)))
        non_overlapping_inserted = []
        for item in inserted:
            start = float(item.get("start") or 0.0)
            end = float(item.get("end") or start)
            for row in primary_rows:
                row_start = float(row.get("start") or 0.0)
                row_end = float(row.get("end") or row_start)
                if row_end <= start + 0.001:
                    continue
                if row_start >= end - 0.001:
                    break
                if row_start <= start + 0.001:
                    start = max(start, row_end)
                    continue
                end = min(end, row_start)
                break
            if end >= start + GAP_RECOVERY_MIN_INSERT_DURATION_SECONDS:
                clipped = dict(item)
                clipped["start"] = round(start, 3)
                clipped["end"] = round(end, 3)
                non_overlapping_inserted.append(clipped)
        inserted = non_overlapping_inserted

    combined = [*rows, *inserted]
    combined.sort(key=lambda row: (float(row.get("start") or 0.0), float(row.get("end") or 0.0), int(row.get("line_index") or 0)))
    output = []
    for row in combined:
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        if row.get("recovered") or row.get("retimed"):
            prefix = f"[{discovery_timestamp(row['start'])} - {discovery_timestamp(row['end'])}]"
        else:
            prefix = str(row.get("prefix") or "").strip()
        output.append(f"{prefix} {text}".strip() if prefix else text)
    report["inserted"] = [
        {"start": item["start"], "end": item["end"], "text": item["text"], "confidence": round(float(item.get("confidence") or 0.0), 4)}
        for item in inserted
    ]
    report["insertedLineCount"] = len(inserted)
    report["retimedLineCount"] = len(report["retimed"])
    report["applied"] = bool(report["inserted"] or report["retimed"])
    return "\n".join(output).strip(), report


def recover_timed_text_gaps(
    video_path,
    timed_text,
    model_path,
    *,
    region=DEFAULT_GAP_RECOVERY_REGION,
    recognizer=None,
):
    """Recover detector-missed rows only from automatic OCR timeline gaps."""

    import cv2

    report = {
        "enabled": False,
        "policy": "ppocrv6-direct-gap-recovery-v1",
        "missingRanges": [],
        "boundaryRanges": [],
        "boundaryScanRanges": [],
        "missingFragmentCount": 0,
        "boundaryFragmentCount": 0,
        "insertedLineCount": 0,
        "retimedLineCount": 0,
        "elapsedSeconds": 0.0,
    }
    if not Path(video_path).is_file() or not Path(model_path).is_file():
        report["status"] = "resource_missing"
        return str(timed_text or "").strip(), report
    started_at = time.perf_counter()
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        report["status"] = "video_open_failed"
        return str(timed_text or "").strip(), report
    try:
        if not callable(getattr(capture, "get", None)):
            report["status"] = "media_metadata_unavailable"
            return str(timed_text or "").strip(), report
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = float(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0)
        duration = frame_count / fps if math.isfinite(fps) and fps > 0.1 and math.isfinite(frame_count) and frame_count > 0 else 0.0
        plan = build_gap_recovery_plan(timed_text, duration_seconds=duration)
        report["missingRanges"] = list(plan["missingRanges"])
        report["boundaryRanges"] = list(plan["boundaryRanges"])
        if not plan["missingRanges"] and not plan["boundaryRanges"]:
            report.update({"enabled": True, "status": "no_recovery_windows"})
            return str(timed_text or "").strip(), report
        boundary_scan_ranges = build_boundary_recovery_scan_ranges(
            timed_text,
            plan["boundaryRanges"],
            duration_seconds=duration,
        )
        report["boundaryScanRanges"] = list(boundary_scan_ranges)
        scan_end_by_target_start = {
            round(float(entry["targetStart"]), 3): float(entry["end"])
            for entry in boundary_scan_ranges
        }
        apply_plan = {
            "missingRanges": list(plan["missingRanges"]),
            "boundaryRanges": [
                {
                    **boundary,
                    **(
                        {"scanEnd": round(scan_end_by_target_start[round(float(boundary["end"]), 3)], 3)}
                        if round(float(boundary["end"]), 3) in scan_end_by_target_start
                        else {}
                    ),
                }
                for boundary in plan["boundaryRanges"]
            ],
        }
        active_recognizer = recognizer if recognizer is not None else SecondaryTextRecognizer(model_path)
        missing_fragments = recover_direct_region_fragments(
            iter_discovery_sampled_frames(
                capture,
                GAP_RECOVERY_SAMPLE_INTERVAL,
                time_ranges=plan["missingRanges"],
            ),
            active_recognizer,
            region=region,
            sample_interval=GAP_RECOVERY_SAMPLE_INTERVAL,
            duration_seconds=duration,
        )
        missing_fragments = coalesce_gap_recovery_fragments(missing_fragments, plan["missingRanges"])
        boundary_fragments = recover_direct_region_fragments(
            iter_discovery_sampled_frames(
                capture,
                GAP_RECOVERY_SAMPLE_INTERVAL,
                time_ranges=boundary_scan_ranges,
            ),
            active_recognizer,
            region=region,
            sample_interval=GAP_RECOVERY_SAMPLE_INTERVAL,
            duration_seconds=duration,
            boundary_consensus=True,
        )
        recovered, applied = apply_gap_recovery_to_timed_text(
            timed_text,
            apply_plan,
            missing_fragments,
            boundary_fragments,
        )
        report.update(
            {
                "enabled": True,
                "status": "ok",
                "missingFragmentCount": len(missing_fragments),
                "boundaryFragmentCount": len(boundary_fragments),
                "fragments": {"missing": missing_fragments, "boundary": boundary_fragments},
                **applied,
            }
        )
        return recovered, report
    finally:
        capture.release()
        report["elapsedSeconds"] = round(time.perf_counter() - started_at, 3)


def recognize_crop_batch(recognizer, images):
    """Use the recognizer's true batch API when it is available.

    Test doubles and older compatible recognizers may only expose
    ``recognize``; preserve that narrow compatibility path while production
    SecondaryTextRecognizer instances submit one dynamic ONNX batch.
    """

    crops = list(images) if images is not None else []
    if not crops:
        return []
    batch_recognize = getattr(recognizer, "recognize_batch", None)
    if callable(batch_recognize):
        readings = list(batch_recognize(crops))
        if len(readings) != len(crops):
            raise RuntimeError("secondary OCR batch result count does not match input crop count")
        return readings
    return [recognizer.recognize(crop) for crop in crops]


def aligned_multiline_subtitle_band_groups(boxes, image_shape):
    """Return conservative aligned box groups for one multi-line subtitle.

    White-text connected components often divide a wrapped hard subtitle into
    one wide line and a one-character second line.  Decoding those boxes in
    isolation loses the final glyph.  A union is safe only for vertically
    adjacent boxes whose horizontal centres are aligned; this rejects a
    lateral watermark plus an unrelated subtitle line.
    """

    image_height, image_width = image_shape[:2]
    entries = [tuple(int(value) for value in box) for box in (boxes or [])]
    groups = []
    seen = set()
    maximum_center_delta = max(32.0, float(image_width) * 0.10)
    # A wrapped bottom subtitle can occupy most of the recovery band when a
    # final single glyph falls on its own line. Horizontal-centre alignment is
    # the decisive anti-watermark guard, so permit that full bounded height.
    maximum_vertical_span = max(72.0, float(image_height) * 0.80)
    for index, anchor in enumerate(entries):
        ax0, ay0, ax1, ay1 = anchor
        anchor_center_x = (ax0 + ax1) / 2.0
        group = [(index, anchor)]
        for candidate_index, candidate in enumerate(entries):
            if candidate_index == index:
                continue
            bx0, by0, bx1, by1 = candidate
            candidate_center_x = (bx0 + bx1) / 2.0
            union_y0 = min(ay0, by0)
            union_y1 = max(ay1, by1)
            if abs(anchor_center_x - candidate_center_x) > maximum_center_delta:
                continue
            if union_y1 - union_y0 > maximum_vertical_span:
                continue
            # Keep genuine stacked lines and overlapping rows, but do not join
            # distant text merely because their centres happen to align.
            vertical_gap = max(by0 - ay1, ay0 - by1, 0)
            if vertical_gap > max(18.0, min(ay1 - ay0, by1 - by0) * 0.70):
                continue
            group.append((candidate_index, candidate))
        if len(group) < 2:
            continue
        group_key = tuple(sorted(group_index for group_index, _box in group))
        if group_key in seen:
            continue
        seen.add(group_key)
        groups.append(tuple(sorted(group, key=lambda item: (item[1][1], item[1][0], item[0]))))
    return groups


def aligned_multiline_subtitle_band_boxes(boxes, image_shape):
    """Return conservative union crops for one aligned multi-line subtitle."""

    image_height, image_width = image_shape[:2]
    unions = []
    for group in aligned_multiline_subtitle_band_groups(boxes, image_shape):
        group_boxes = [box for _index, box in group]
        x0 = min(box[0] for box in group_boxes)
        y0 = min(box[1] for box in group_boxes)
        x1 = max(box[2] for box in group_boxes)
        y1 = max(box[3] for box in group_boxes)
        union = (max(0, x0), max(0, y0), min(image_width, x1), min(image_height, y1))
        if union[2] <= union[0] or union[3] <= union[1]:
            continue
        unions.append(union)
    return unions


def same_language_multiline_subtitle_groups(groups, readings, original):
    """Keep only detector groups whose every decoded line matches OCR language.

    Geometry alone cannot distinguish a Chinese/English bilingual caption from
    a wrapped Chinese caption.  Primary line readings provide the missing
    evidence.  A union crop is allowed only when every line is in the original
    OCR row's one script family; otherwise the individual, language-anchored
    line remains available and no bilingual crop is sent to the recognizer.
    """

    original_family = subtitle_language_family(original)
    if not original_family or original_family == "mixed":
        return []
    safe_groups = []
    for group in groups or []:
        families = []
        for index, _box in group:
            if index < 0 or index >= len(readings or []):
                families = []
                break
            reading = readings[index]
            line_text = reading[0] if isinstance(reading, (tuple, list)) and reading else ""
            family = subtitle_language_family(line_text)
            if family != original_family:
                families = []
                break
            families.append(family)
        if families:
            safe_groups.append(group)
    return safe_groups


def visual_candidates_batch(entries, region, recognizer):
    """Evaluate subtitle frames while batching crops across timestamps."""

    states = []
    primary_crops = []
    primary_owners = []
    for frame, original in entries or []:
        region_image = crop_normalized_region(frame, region)
        primary = []
        for box in white_text_boxes(region_image)[:6]:
            x0, y0, x1, y1 = box
            primary.append((box, region_image[y0:y1, x0:x1]))
        state_index = len(states)
        states.append(
            {
                "region_image": region_image,
                "original": original,
                "original_content": compare_text(original),
                "original_length": subtitle_text_length(original),
                "original_family": subtitle_language_family(original),
                "primary": primary,
                "primary_readings": [("", 0.0) for _entry in primary],
                "expanded_readings": {},
                "best": None,
            }
        )
        for primary_index, (_box, image) in enumerate(primary):
            primary_owners.append((state_index, primary_index))
            primary_crops.append(image)

    for (state_index, primary_index), reading in zip(
        primary_owners,
        recognize_crop_batch(recognizer, primary_crops),
    ):
        states[state_index]["primary_readings"][primary_index] = reading

    expansion_crops = []
    expansion_owners = []
    for state_index, state in enumerate(states):
        region_image = state["region_image"]
        original_content = state["original_content"]
        for primary_index, ((box, _image), reading) in enumerate(
            zip(state["primary"], state["primary_readings"])
        ):
            x0, y0, x1, y1 = box
            text, _confidence = reading
            candidate_content = compare_text(text)
            if (
                len(candidate_content) < 4
                or len(candidate_content) >= len(original_content)
                or candidate_content not in original_content
                or len(candidate_content) / max(len(original_content), 1) < 0.4
            ):
                continue
            image_width = region_image.shape[1]
            box_width = max(x1 - x0, 1)
            expanded_width = min(
                image_width * 0.85,
                box_width * len(original_content) / max(len(candidate_content), 1) * 1.05,
            )
            if expanded_width < box_width * 1.15:
                continue
            center_x = image_width / 2.0
            expanded_x0 = max(0, int(round(center_x - expanded_width / 2.0)))
            expanded_x1 = min(image_width, int(round(center_x + expanded_width / 2.0)))
            expansion_owners.append((state_index, primary_index))
            expansion_crops.append(region_image[y0:y1, expanded_x0:expanded_x1])

    for (state_index, primary_index), reading in zip(
        expansion_owners,
        recognize_crop_batch(recognizer, expansion_crops),
    ):
        states[state_index]["expanded_readings"][primary_index] = reading

    def consider(state, text, confidence):
        text = normalize_recognized_subtitle_text(text)
        if not text or subtitle_text_length(text) < 2:
            return
        original = state["original"]
        original_family = state["original_family"]
        if original_family and original_family != "mixed" and subtitle_language_family(text) != original_family:
            return
        similarity, coverage = text_similarity(original, text)
        candidate_content = compare_text(text)
        candidate_length = subtitle_text_length(text)
        is_truncated_extension = bool(
            state["original_content"]
            and state["original_content"] in candidate_content
            and candidate_length >= state["original_length"] + 3
        )
        # A one-glyph primary OCR row cannot use similarity as a quality
        # ranking: its surviving glyph makes a partial crop look closer than
        # the complete aligned subtitle band.  Two-frame consensus still
        # guards acceptance below; here prefer the longer high-confidence
        # visual reading so that the full band reaches that guard. The exact
        # same rule applies to a non-single OCR suffix that the full reading
        # strongly contains: do not let the surviving tail outrank its full
        # same-language subtitle band before two-frame consensus can verify it.
        if state["original_length"] <= 1 or is_truncated_extension:
            score = float(confidence) + candidate_length / 10000.0
        else:
            score = similarity * 0.72 + coverage * 0.18 + confidence * 0.10
        row = {
            "text": text,
            "confidence": confidence,
            "similarity": similarity,
            "matchCoverage": coverage,
            "score": score,
        }
        if state["best"] is None or row["score"] > state["best"]["score"]:
            state["best"] = row

    multiline_crops = []
    multiline_owners = []
    for state_index, state in enumerate(states):
        for primary_index, reading in enumerate(state["primary_readings"]):
            text, confidence = reading
            consider(state, text, confidence)
            expanded_reading = state["expanded_readings"].get(primary_index)
            if expanded_reading is not None:
                consider(state, expanded_reading[0], expanded_reading[1])
        primary_boxes = [box for box, _image in state["primary"]]
        multiline_groups = same_language_multiline_subtitle_groups(
            aligned_multiline_subtitle_band_groups(primary_boxes, state["region_image"].shape),
            state["primary_readings"],
            state["original"],
        )
        # Preserve the ordered individual readings as evidence before adding
        # the union crops to the cross-frame recognition batch.
        for group in multiline_groups:
            ordered_readings = [state["primary_readings"][index] for index, _box in group]
            separator = " " if state["original_family"] in {"latin", "korean"} else ""
            ordered_text = separator.join(str(reading[0] or "").strip() for reading in ordered_readings)
            ordered_confidence = min(float(reading[1] or 0.0) for reading in ordered_readings)
            consider(state, ordered_text, ordered_confidence)
            group_boxes = [box for _index, box in group]
            x0 = max(0, min(box[0] for box in group_boxes))
            y0 = max(0, min(box[1] for box in group_boxes))
            x1 = min(state["region_image"].shape[1], max(box[2] for box in group_boxes))
            y1 = min(state["region_image"].shape[0], max(box[3] for box in group_boxes))
            if x1 > x0 and y1 > y0:
                multiline_owners.append(state_index)
                multiline_crops.append(state["region_image"][y0:y1, x0:x1])
    for state_index, reading in zip(
        multiline_owners,
        recognize_crop_batch(recognizer, multiline_crops),
    ):
        consider(states[state_index], reading[0], reading[1])
    return [state["best"] for state in states]


def visual_candidate(frame, original, region, recognizer):
    return visual_candidates_batch([(frame, original)], region, recognizer)[0]


def candidate_is_safe(original, candidate):
    if not candidate:
        return False
    text = str(candidate.get("text") or "").strip()
    confidence = float(candidate.get("confidence") or 0.0)
    similarity = float(candidate.get("similarity") or 0.0)
    coverage = float(candidate.get("matchCoverage") or 0.0)
    original_key = compare_text(original)
    candidate_key = compare_text(text)
    if not original_key or not candidate_key or original_key == candidate_key:
        return False
    if not re.search(r"[A-Za-z0-9]", original_key) and re.search(r"[0-9]+$", candidate_key):
        return False
    if any(correct in original_key and wrong in candidate_key for correct, wrong in PROTECTED_LEXICAL_READINGS):
        return False
    original_latin = latin_tokens(original)
    candidate_latin = latin_tokens(text)
    if not original_latin and candidate_latin:
        return False
    if (
        has_suspicious_mixed_script(original)
        and has_suspicious_mixed_script(text)
        and cjk_text(original) == cjk_text(text)
    ):
        return False
    if (
        original_latin
        and all(token in ALLOWED_MIXED_SCRIPT_TOKENS for token in original_latin)
        and any(token not in candidate_latin for token in original_latin)
    ):
        return False
    mixed_script = has_suspicious_mixed_script(original)
    comparison_original_key = original_key
    comparison_candidate_key = candidate_key
    if mixed_script:
        comparison_original_key = cjk_text(original)
        comparison_candidate_key = cjk_text(text)
        similarity, coverage = text_similarity(comparison_original_key, comparison_candidate_key)
    if confidence < MIN_VISUAL_CONFIDENCE or similarity < MIN_VISUAL_SIMILARITY or coverage < MIN_MATCH_COVERAGE:
        return False
    if len(LATIN_PATTERN.findall(original)) > len(CJK_PATTERN.findall(original)):
        if not mixed_script:
            return False
    length_delta = abs(len(comparison_candidate_key) - len(comparison_original_key))
    if length_delta > max(4, int(math.ceil(len(comparison_original_key) * 0.35))):
        return False
    if (
        not mixed_script
        and len(candidate_key) < len(original_key)
        and not re.search(r"^[A-Z]{1,6}|[A-Z]{1,6}$", original)
    ):
        return False
    return True


def candidate_confirms_original(original, candidate):
    if not candidate:
        return False
    text = str(candidate.get("text") or "").strip()
    confidence = float(candidate.get("confidence") or 0.0)
    return bool(
        text
        and confidence >= MIN_VISUAL_CONFIDENCE
        and compare_text(original) == compare_text(text)
    )


def candidate_exposes_short_ocr_row(original, candidate):
    """Whether a high-confidence visual read exposes a truncated OCR row.

    This deliberately creates review evidence only.  It never authorizes a
    single-frame replacement: the bridge can send this row to focused ASR,
    where audio and the original visual evidence must still agree before the
    user-facing subtitle changes.
    """

    if not candidate:
        return False
    original_count = subtitle_text_length(original)
    candidate_count = subtitle_text_length(str(candidate.get("text") or ""))
    confidence = float(candidate.get("confidence") or 0.0)
    return bool(
        0 < original_count <= 1
        and candidate_count >= max(3, original_count + 2)
        and confidence >= MIN_VISUAL_CONFIDENCE
    )


def candidate_exposes_truncated_ocr_row(original, candidate):
    """Whether a complete visual line safely extends a surviving OCR suffix."""

    if not candidate:
        return False
    original_key = compare_text(original)
    candidate_key = compare_text(str(candidate.get("text") or ""))
    original_length = subtitle_text_length(original)
    candidate_length = subtitle_text_length(str(candidate.get("text") or ""))
    confidence = float(candidate.get("confidence") or 0.0)
    original_family = subtitle_language_family(original)
    candidate_family = subtitle_language_family(str(candidate.get("text") or ""))
    return bool(
        original_length >= 2
        and candidate_length >= original_length + 3
        and original_key
        and original_key in candidate_key
        and original_family
        and original_family == candidate_family
        and original_family != "mixed"
        and confidence >= MIN_VISUAL_CONFIDENCE
    )


def unresolved_evidence_candidate(candidate):
    """Return the smallest safe report payload for one visual read."""

    if not candidate:
        return None
    text = str(candidate.get("text") or "").strip()
    confidence = float(candidate.get("confidence") or 0.0)
    if not text or confidence < MIN_VISUAL_CONFIDENCE:
        return None
    return {"text": text, "confidence": round(confidence, 4)}


def consensus_candidates_match(original, first_candidate, second_candidate):
    """Require two independently decoded frames to agree on one safe correction."""

    if not candidate_is_safe(original, first_candidate):
        return False
    if not candidate_is_safe(original, second_candidate):
        return False
    return compare_text(first_candidate.get("text")) == compare_text(second_candidate.get("text"))


def short_ocr_consensus_candidates_match(original, first_candidate, second_candidate):
    """Allow a dead one-glyph OCR row to be restored from two stable frames.

    This is intentionally narrower than a general visual correction: the
    original OCR must contain at most one CJK glyph, and both independently
    decoded frame crops must expose the exact same longer, high-confidence
    wording.  It prevents weak ASR from replacing a visible hard subtitle with
    only the one word it happened to transcribe.
    """

    if not candidate_exposes_short_ocr_row(original, first_candidate):
        return False
    if not candidate_exposes_short_ocr_row(original, second_candidate):
        return False
    original_key = compare_text(original)
    first_key = compare_text(first_candidate.get("text"))
    second_key = compare_text(second_candidate.get("text"))
    if not original_key or original_key not in first_key or original_key not in second_key:
        return False
    if first_key == second_key:
        return True
    # A final one-character crop can flicker at a line boundary.  Preserve the
    # longer reading only when the other high-confidence frame confirms every
    # preceding glyph, rather than treating unrelated long text as consensus.
    longer, shorter = (first_key, second_key) if len(first_key) >= len(second_key) else (second_key, first_key)
    return len(longer) - len(shorter) == 1 and longer.startswith(shorter)


def truncated_ocr_consensus_candidates_match(original, first_candidate, second_candidate):
    """Accept a non-single OCR suffix only after exact, two-frame full-text consensus."""

    if not candidate_exposes_truncated_ocr_row(original, first_candidate):
        return False
    if not candidate_exposes_truncated_ocr_row(original, second_candidate):
        return False
    first_key = compare_text(first_candidate.get("text"))
    second_key = compare_text(second_candidate.get("text"))
    return bool(first_key and first_key == second_key)


def iter_sampled_frames(capture, events):
    """Decode once from start to finish and yield only requested frames."""

    import cv2

    fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
    if not math.isfinite(fps) or fps <= 0.1:
        fps = 25.0
    current_frame_index = -1
    cached_frame_index = -1
    cached_frame = None
    for sample_seconds, phase, row in sorted(events, key=lambda item: (item[0], item[1])):
        target_frame_index = max(int(round(max(float(sample_seconds or 0.0), 0.0) * fps)), 0)
        if target_frame_index == cached_frame_index and cached_frame is not None:
            yield phase, row, cached_frame
            continue
        while current_frame_index < target_frame_index:
            if not capture.grab():
                return
            current_frame_index += 1
        ok, frame = capture.retrieve()
        if not ok or frame is None:
            continue
        cached_frame_index = current_frame_index
        cached_frame = frame
        yield phase, row, frame


def verify_timed_text(
    video_path,
    timed_text,
    model_path,
    *,
    region=DEFAULT_REGION,
    backend="directml",
    device=0,
):
    import cv2

    started_at = time.perf_counter()
    rows = parse_timed_lines(timed_text)
    report = {
        "enabled": False,
        "lineCount": len(rows),
        "checkedLineCount": 0,
        "candidateLineCount": 0,
        "confirmedOriginalLineCount": 0,
        "confirmedOriginalLineIndexes": [],
        "unresolvedLineCount": 0,
        "unresolvedLineIndexes": [],
        "unresolvedEvidence": [],
        "changedLineCount": 0,
        "preservedLineCount": len(rows),
        "elapsedSeconds": 0.0,
        "policy": "ppocrv6-visual-consensus-v2",
        "truncatedOcrConsensus": {
            "policy": "two_frame_exact_same_language_full_text_contains_original-v1",
            "acceptedLineIndexes": [],
        },
        "changes": [],
    }
    if not rows or not Path(video_path).is_file() or not Path(model_path).is_file():
        return str(timed_text or "").strip(), report

    recognizer = SecondaryTextRecognizer(model_path, backend=backend, device=device)
    report["inference"] = dict(getattr(recognizer, "inference", {}) or {})
    report.update(report["inference"])
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        report["status"] = "video_open_failed"
        return str(timed_text or "").strip(), report

    report["enabled"] = True
    region = parse_region(region)
    report["region"] = {
        "x": round(region[0], 4),
        "y": round(region[1], 4),
        "width": round(region[2], 4),
        "height": round(region[3], 4),
    }
    pending = {}
    short_pending = {}
    truncated_pending = {}
    confirmed = {}
    unresolved = set()
    short_unresolved = set()
    unresolved_candidates = {}

    def remember_unresolved_candidate(line_index, candidate):
        evidence = unresolved_evidence_candidate(candidate)
        if evidence is None:
            return
        candidates = unresolved_candidates.setdefault(line_index, [])
        if len(candidates) < 2:
            candidates.append(evidence)

    events = []
    for row in rows:
        start = row.get("start")
        end = row.get("end")
        original = str(row.get("text") or "")
        if start is None or end is None or not subtitle_language_family(original):
            continue
        duration = max(float(end) - float(start), 0.0)
        events.append((float(start) + duration * 0.48, 0, row))
        events.append((float(start) + duration * 0.76, 1, row))

    def consume_candidate(phase, row, candidate):
        line_index = int(row.get("line_index") or 0)
        original = str(row.get("text") or "")
        if phase == 0:
            report["checkedLineCount"] += 1
            if candidate_confirms_original(original, candidate):
                report["confirmedOriginalLineIndexes"].append(line_index)
                report["confirmedOriginalLineCount"] += 1
                return
            if candidate_exposes_short_ocr_row(original, candidate):
                unresolved.add(line_index)
                short_unresolved.add(line_index)
                remember_unresolved_candidate(line_index, candidate)
                short_pending[line_index] = (row, candidate)
                report["candidateLineCount"] += 1
                return
            if candidate_exposes_truncated_ocr_row(original, candidate):
                unresolved.add(line_index)
                remember_unresolved_candidate(line_index, candidate)
                truncated_pending[line_index] = (row, candidate)
                report["candidateLineCount"] += 1
                return
            if not candidate_is_safe(original, candidate):
                return
            pending[line_index] = (row, candidate)
            remember_unresolved_candidate(line_index, candidate)
            report["candidateLineCount"] += 1
            return
        if line_index in short_unresolved:
            remember_unresolved_candidate(line_index, candidate)
            short_row = short_pending.get(line_index)
            if short_row is not None:
                row, first_candidate = short_row
                if short_ocr_consensus_candidates_match(original, first_candidate, candidate):
                    start = float(row.get("start") or 0.0)
                    end = max(float(row.get("end") or start), start)
                    corrected = str(first_candidate.get("text") or "").strip()
                    confirmed[line_index] = corrected
                    unresolved.discard(line_index)
                    report["changes"].append(
                        {
                            "lineIndex": line_index,
                            "start": round(start, 3),
                            "end": round(end, 3),
                            "original": row.get("text"),
                            "corrected": corrected,
                            "confidence": round(
                                min(
                                    float(first_candidate.get("confidence") or 0.0),
                                    float(candidate.get("confidence") or 0.0),
                                ),
                                4,
                            ),
                            "strategy": "secondary_visual_short_ocr_consensus",
                        }
                    )
            return
        if line_index in truncated_pending:
            remember_unresolved_candidate(line_index, candidate)
            row, first_candidate = truncated_pending[line_index]
            if truncated_ocr_consensus_candidates_match(original, first_candidate, candidate):
                start = float(row.get("start") or 0.0)
                end = max(float(row.get("end") or start), start)
                corrected = str(first_candidate.get("text") or "").strip()
                confirmed[line_index] = corrected
                unresolved.discard(line_index)
                report["truncatedOcrConsensus"]["acceptedLineIndexes"].append(line_index)
                report["changes"].append(
                    {
                        "lineIndex": line_index,
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "original": row.get("text"),
                        "corrected": corrected,
                        "confidence": round(
                            min(
                                float(first_candidate.get("confidence") or 0.0),
                                float(candidate.get("confidence") or 0.0),
                            ),
                            4,
                        ),
                        "strategy": "secondary_visual_truncated_ocr_consensus",
                        "evidencePolicy": "two_frame_exact_same_language_full_text_contains_original-v1",
                    }
                )
            return
        row, first_candidate = pending[line_index]
        remember_unresolved_candidate(line_index, candidate)
        if not consensus_candidates_match(original, first_candidate, candidate):
            return
        start = float(row.get("start") or 0.0)
        end = max(float(row.get("end") or start), start)
        corrected = str(first_candidate.get("text") or "").strip()
        confirmed[line_index] = corrected
        report["changes"].append(
            {
                "lineIndex": line_index,
                "start": round(start, 3),
                "end": round(end, 3),
                "original": row.get("text"),
                "corrected": corrected,
                "confidence": round(
                    min(
                        float(first_candidate.get("confidence") or 0.0),
                        float(candidate.get("confidence") or 0.0),
                    ),
                    4,
                ),
                "similarity": round(float(first_candidate.get("similarity") or 0.0), 4),
                "matchCoverage": round(float(first_candidate.get("matchCoverage") or 0.0), 4),
                "strategy": "secondary_visual_consensus",
            }
        )

    def evaluate_frame_batch(frame_batch):
        batch_recognizer = getattr(recognizer, "recognize_batch", None)

        def evaluate(items):
            if not items:
                return []
            if callable(batch_recognizer):
                return visual_candidates_batch(
                    [(frame, str(row.get("text") or "")) for _phase, row, frame in items],
                    region,
                    recognizer,
                )
            return [
                visual_candidate(frame, str(row.get("text") or ""), region, recognizer)
                for _phase, row, frame in items
            ]

        primary_items = [item for item in frame_batch if item[0] == 0]
        for (phase, row, _frame), candidate in zip(primary_items, evaluate(primary_items)):
            consume_candidate(phase, row, candidate)

        review_items = []
        for item in frame_batch:
            phase, row, _frame = item
            line_index = int(row.get("line_index") or 0)
            if phase == 1 and (
                line_index in pending
                or line_index in short_pending
                or line_index in truncated_pending
            ):
                review_items.append(item)
        for (phase, row, _frame), candidate in zip(review_items, evaluate(review_items)):
            consume_candidate(phase, row, candidate)

    try:
        frame_batch = []
        for phase, row, frame in iter_sampled_frames(capture, events):
            frame_batch.append((phase, row, frame))
            if len(frame_batch) >= VISUAL_EVENT_BATCH_SIZE:
                evaluate_frame_batch(frame_batch)
                frame_batch = []
        evaluate_frame_batch(frame_batch)
    finally:
        capture.release()

    unresolved.update(line_index for line_index in pending if line_index not in confirmed)
    report["unresolvedLineIndexes"] = sorted(unresolved)
    report["unresolvedLineCount"] = len(report["unresolvedLineIndexes"])
    rows_by_index = {int(row.get("line_index") or 0): row for row in rows}
    report["unresolvedEvidence"] = [
        {
            "lineIndex": line_index,
            "original": str((rows_by_index.get(line_index) or {}).get("text") or ""),
            "candidates": list(unresolved_candidates.get(line_index) or [])[:2],
        }
        for line_index in report["unresolvedLineIndexes"]
    ]

    output_lines = []
    for row in rows:
        line_index = int(row.get("line_index") or 0)
        text = confirmed.get(line_index, str(row.get("text") or ""))
        prefix = str(row.get("prefix") or "").strip()
        output_lines.append(f"{prefix} {text}".strip() if prefix else text)
    report["changedLineCount"] = len(report["changes"])
    report["preservedLineCount"] = max(len(rows) - report["changedLineCount"], 0)
    verified_text = "\n".join(output_lines).strip()
    recovered_text, gap_recovery = recover_timed_text_gaps(
        video_path,
        verified_text,
        model_path,
        region=region,
        recognizer=recognizer,
    )
    report["gapRecovery"] = gap_recovery
    report["finalLineCount"] = len(parse_timed_lines(recovered_text))
    recognition_batch_count = int(getattr(recognizer, "recognition_batch_count", 0))
    recognition_crop_count = int(getattr(recognizer, "recognition_crop_count", 0))
    recognition_metrics = {
        "recognitionBatchCount": recognition_batch_count,
        "recognitionCropCount": recognition_crop_count,
        "recognitionMaxBatchSize": int(getattr(recognizer, "recognition_max_batch_size", 0)),
        "recognitionAverageBatchSize": round(
            recognition_crop_count / max(recognition_batch_count, 1),
            3,
        ),
    }
    report["inference"].update(recognition_metrics)
    report.update(recognition_metrics)
    report["elapsedSeconds"] = round(time.perf_counter() - started_at, 3)
    report["applied"] = bool(report["changedLineCount"] or gap_recovery.get("applied"))
    return recovered_text, report


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", default="")
    parser.add_argument("--timed-text", default="")
    parser.add_argument("--model", required=True)
    parser.add_argument("--detector-model", default="")
    parser.add_argument("--mode", choices=("verify", "discovery", "probe"), default="verify")
    parser.add_argument("--backend", choices=("directml", "cpu"), default="directml")
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--region", default="")
    # Existing callers may still provide this legacy CLI override.  Omitted
    # discovery calls use the runner-owned recovery profile below; no profile
    # toggle is exposed to the UI or command line.
    parser.add_argument("--sample-interval", type=float, default=None)
    parser.add_argument(
        "--time-ranges",
        default="",
        help='Internal JSON array of absolute-second ranges: [{"start": 12.3, "end": 18.7}].',
    )
    parser.add_argument(
        "--output",
        default="",
        help="Write the structured JSON result to this file instead of stdout.",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    if args.mode == "probe":
        text = ""
        report = probe_visual_runtime(args.model, backend=args.backend, device=args.device)
    elif args.mode == "discovery":
        if not args.video:
            raise ValueError("--video is required for discovery mode")
        if not args.detector_model:
            raise ValueError("--detector-model is required for discovery mode")
        recovery_profile = (
            DISCOVERY_PROFILE_AUTOMATIC_RECOVERY
            if args.sample_interval is None
            else DISCOVERY_PROFILE_STANDARD
        )
        time_ranges = parse_discovery_time_ranges(args.time_ranges)
        text, report = discover_timed_text(
            args.video,
            args.model,
            args.detector_model,
            region=args.region or DEFAULT_DISCOVERY_REGION,
            sample_interval=args.sample_interval,
            recovery_profile=recovery_profile,
            time_ranges=time_ranges,
            backend=args.backend,
            device=args.device,
        )
    else:
        if not args.video:
            raise ValueError("--video is required for verify mode")
        if not args.timed_text:
            raise ValueError("--timed-text is required for verify mode")
        timed_text = Path(args.timed_text).read_text(encoding="utf-8", errors="replace")
        text, report = verify_timed_text(
            args.video,
            timed_text,
            args.model,
            region=args.region or DEFAULT_REGION,
            backend=args.backend,
            device=args.device,
        )
    payload = json.dumps({"text": text, "report": report}, ensure_ascii=False)
    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(payload + "\n", encoding="utf-8")
    else:
        # Keep stdout compatibility for direct/manual runner usage. The packaged
        # bridge uses --output so native decoder notices cannot corrupt JSON.
        print(payload, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

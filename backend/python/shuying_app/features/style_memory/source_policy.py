# -*- coding: utf-8 -*-
"""Trusted style-learning sources and AI-output contamination guards."""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
import unicodedata
from collections import Counter
from typing import Any


STYLE_MEMORY_SOURCE_POLICY_VERSION = 2

_AI_NGRAM_WIDTH = 6
_AI_BLOOM_HASHES = 4
_AI_BLOOM_MIN_BITS = 65_536
_AI_BLOOM_MAX_BITS = 262_144

SOURCE_VIDEO_EXTRACT = "video_extract"
SOURCE_USER_UPLOAD = "user_upload"
SOURCE_AI_GENERATED = "ai_generated"
SOURCE_BUILTIN = "builtin"
SOURCE_UNKNOWN = "unknown"

TRUSTED_STYLE_SOURCE_KINDS = frozenset({SOURCE_VIDEO_EXTRACT, SOURCE_USER_UPLOAD})

_VIDEO_SOURCE_MARKERS = (
    "字幕识别",
    "视频提取",
    "视频字幕提取",
    "OCR字幕",
    "OCR 字幕",
)
_USER_UPLOAD_MARKERS = (
    "用户上传",
    "用户导入",
    "用户提供",
    "上传文案",
    "导入文案",
    "上传字幕",
    "导入字幕",
)
_AI_GENERATED_SOURCE_MARKERS = (
    "爆款洗稿",
    "精选作品",
    "精选生成",
    "视频文案",
    "AI成稿",
    "AI 成稿",
    "AI生成",
    "AI 生成",
    "生成稿",
    "采用稿",
)


def infer_style_memory_source_kind(source: str, entry: dict[str, Any] | None = None) -> str:
    """Classify legacy and current style-memory entries conservatively."""
    row = entry if isinstance(entry, dict) else {}
    explicit = str(row.get("source_kind") or "").strip().lower()
    if explicit in {
        SOURCE_VIDEO_EXTRACT,
        SOURCE_USER_UPLOAD,
        SOURCE_AI_GENERATED,
        SOURCE_BUILTIN,
        SOURCE_UNKNOWN,
    }:
        return explicit

    value = str(source or row.get("source") or "").strip()
    if row.get("builtin") or value == "内置样本库":
        return SOURCE_BUILTIN
    if any(marker in value for marker in _VIDEO_SOURCE_MARKERS):
        return SOURCE_VIDEO_EXTRACT
    if any(marker in value for marker in _USER_UPLOAD_MARKERS):
        return SOURCE_USER_UPLOAD
    if any(marker in value for marker in _AI_GENERATED_SOURCE_MARKERS):
        return SOURCE_AI_GENERATED
    return SOURCE_UNKNOWN


def normalize_style_memory_entry_source(entry: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    row = dict(entry or {})
    source_kind = infer_style_memory_source_kind(str(row.get("source") or ""), row)
    trusted = source_kind in TRUSTED_STYLE_SOURCE_KINDS
    changed = (
        str(row.get("source_kind") or "") != source_kind
        or bool(row.get("trusted_for_learning")) != trusted
    )
    row["source_kind"] = source_kind
    row["trusted_for_learning"] = trusted
    return row, changed


def is_trusted_style_memory_entry(entry: dict[str, Any] | None) -> bool:
    row = entry if isinstance(entry, dict) else {}
    source_kind = infer_style_memory_source_kind(str(row.get("source") or ""), row)
    return source_kind in TRUSTED_STYLE_SOURCE_KINDS


def normalize_generated_fingerprint_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = re.sub(r"```(?:txt|text|markdown)?|```", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", "", value)
    return value.strip()


def _simhash_tokens(value: str, width: int = 4) -> list[str]:
    compact = re.sub(r"[^0-9A-Za-z\u3400-\u9fff]+", "", value)
    if not compact:
        return []
    if len(compact) <= width:
        return [compact]
    return [compact[index : index + width] for index in range(len(compact) - width + 1)]


def _fingerprint_chars(value: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u3400-\u9fff]+", "", value)


def _ngram_hashes(value: str, width: int = _AI_NGRAM_WIDTH) -> tuple[int, ...]:
    compact = _fingerprint_chars(value)
    if len(compact) < width:
        return ()
    hashes = {
        int.from_bytes(
            hashlib.blake2b(
                compact[index : index + width].encode("utf-8", errors="ignore"),
                digest_size=16,
            ).digest(),
            "big",
            signed=False,
        )
        for index in range(len(compact) - width + 1)
    }
    return tuple(sorted(hashes))


def _resolve_bloom_bits(ngram_count: int) -> int:
    target = max(_AI_BLOOM_MIN_BITS, int(ngram_count or 0) * 12)
    bits = _AI_BLOOM_MIN_BITS
    while bits < target and bits < _AI_BLOOM_MAX_BITS:
        bits *= 2
    return min(bits, _AI_BLOOM_MAX_BITS)


def _bloom_positions(value: int, bit_count: int, hash_count: int) -> tuple[int, ...]:
    low = value & ((1 << 64) - 1)
    high = ((value >> 64) & ((1 << 64) - 1)) | 1
    return tuple(
        (low + index * high + index * index) % bit_count
        for index in range(hash_count)
    )


def _build_ngram_bloom(ngram_hashes: tuple[int, ...]) -> tuple[str, int]:
    if not ngram_hashes:
        return "", 0
    bit_count = _resolve_bloom_bits(len(ngram_hashes))
    payload = bytearray(bit_count // 8)
    for value in ngram_hashes:
        for position in _bloom_positions(value, bit_count, _AI_BLOOM_HASHES):
            payload[position // 8] |= 1 << (position % 8)
    return base64.b64encode(payload).decode("ascii"), bit_count


def build_ai_generated_match_probe(text: str) -> dict[str, Any]:
    normalized = normalize_generated_fingerprint_text(text)
    return {
        "digest": hashlib.sha256(normalized.encode("utf-8", errors="ignore")).hexdigest()[:24],
        "simhash": build_style_memory_simhash(normalized),
        "normalized_length": len(normalized),
        "ngram_hashes": _ngram_hashes(normalized),
    }


def build_style_memory_simhash(text: str) -> str:
    tokens = _simhash_tokens(normalize_generated_fingerprint_text(text))
    if not tokens:
        return ""
    weights = [0] * 64
    for token, count in Counter(tokens).items():
        digest = hashlib.blake2b(token.encode("utf-8", errors="ignore"), digest_size=8).digest()
        number = int.from_bytes(digest, "big", signed=False)
        for bit in range(64):
            weights[bit] += count if number & (1 << bit) else -count
    result = 0
    for bit, weight in enumerate(weights):
        if weight >= 0:
            result |= 1 << bit
    return f"{result:016x}"


def build_ai_generated_fingerprint(text: str, *, source: str = "") -> dict[str, Any]:
    probe = build_ai_generated_match_probe(text)
    bloom, bloom_bits = _build_ngram_bloom(probe["ngram_hashes"])
    return {
        "digest": probe["digest"],
        "simhash": probe["simhash"],
        "normalized_length": probe["normalized_length"],
        "ngram_bloom": bloom,
        "ngram_width": _AI_NGRAM_WIDTH,
        "ngram_count": len(probe["ngram_hashes"]),
        "bloom_bits": bloom_bits,
        "bloom_hashes": _AI_BLOOM_HASHES,
        "source": str(source or "").strip(),
    }


def _simhash_distance(left: str, right: str) -> int:
    try:
        return (int(left, 16) ^ int(right, 16)).bit_count()
    except (TypeError, ValueError):
        return 64


def _matches_ngram_bloom(probe: dict[str, Any], row: dict[str, Any]) -> bool:
    encoded = str(row.get("ngram_bloom") or "").strip()
    if not encoded:
        return False
    try:
        ngram_width = int(row.get("ngram_width") or 0)
        bit_count = int(row.get("bloom_bits") or 0)
        hash_count = int(row.get("bloom_hashes") or 0)
        payload = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (TypeError, ValueError, binascii.Error):
        return False
    if (
        ngram_width != _AI_NGRAM_WIDTH
        or bit_count <= 0
        or not 1 <= hash_count <= 8
        or len(payload) * 8 != bit_count
    ):
        return False

    hashes = tuple(probe.get("ngram_hashes") or ())
    if len(hashes) < 80:
        return False
    matched = 0
    for value in hashes:
        positions = _bloom_positions(int(value), bit_count, hash_count)
        if all(payload[position // 8] & (1 << (position % 8)) for position in positions):
            matched += 1
    containment = matched / max(len(hashes), 1)
    return matched >= 80 and containment >= 0.44


def matches_ai_generated_fingerprint(
    text: str,
    fingerprint: dict[str, Any] | None,
    *,
    candidate_probe: dict[str, Any] | None = None,
) -> bool:
    row = fingerprint if isinstance(fingerprint, dict) else {}
    current = candidate_probe if isinstance(candidate_probe, dict) else build_ai_generated_match_probe(text)
    if not current["digest"] or not row.get("digest"):
        return False
    if current["digest"] == str(row.get("digest") or ""):
        return True

    if _matches_ngram_bloom(current, row):
        return True

    current_length = int(current.get("normalized_length") or 0)
    try:
        stored_length = int(row.get("normalized_length") or 0)
    except (TypeError, ValueError):
        stored_length = 0
    if min(current_length, stored_length) < 260:
        return False
    length_ratio = current_length / max(stored_length, 1)
    if not 0.84 <= length_ratio <= 1.16:
        return False

    distance = _simhash_distance(str(current.get("simhash") or ""), str(row.get("simhash") or ""))
    threshold = 8 if min(current_length, stored_length) >= 1200 else 6
    return distance <= threshold

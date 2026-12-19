# -*- coding: utf-8 -*-
"""Pure helpers for multimodal subtitle audio fusion."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .narration_detection import is_likely_narration_or_commentary_text


SUBTITLE_AUDIO_FUSION_VERSION = "subtitle-audio-fusion-v5"
SUBTITLE_AUDIO_GAP_PLACEHOLDER = "__SHUYING_MISSING_SUBTITLE_GAP__"


OCR_SUSPECT_REPLACEMENTS = (
    ("高后强", "高启强"),
    ("高后盛", "高启盛"),
    ("高后", "高启"),
    ("终干", "终于"),
    ("由干", "由于"),
    ("女会", "才会"),
    ("快择", "选择"),
    ("柜绝", "拒绝"),
    ("刑满程放", "刑满释放"),
    ("热泪盈腿", "热泪盈眶"),
    ("心理包", "心理包袱"),
    ("明自", "明白"),
    ("都到这份上7", "都到这份上了"),
    ("个个好吉非劝我留下", "个个好言相劝我留下"),
    ("好吉非劝", "好言相劝"),
    ("照这么大家一魂", "照这么大家一说"),
    ("我还得卡", "我还得干"),
    ("若有货能", "若有贤能"),
    ("张学良这个损神", "张学良这个损种"),
    ("脑袭回来", "脑袋回来"),
    ("拦佳", "拦住"),
    ("开会码", "开会吗"),
    ("堆去收复", "谁去收复"),
    ("艺个郭鬼子", "一个郭鬼子"),
)

OCR_SUSPECT_CHARS = set("后干柜快程腿包7女尘龋卡袭佳码魂吉货神")

_TIMESTAMP_TOKEN = r"\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?"
_TIMED_SUBTITLE_LINE_PATTERN = re.compile(
    rf"^\s*(?P<prefix>\[(?P<start>{_TIMESTAMP_TOKEN})\s*-\s*(?P<end>{_TIMESTAMP_TOKEN})\])\s*(?P<text>.*)$"
)
_BOUNDARY_LATIN_PREFIX_PATTERN = re.compile(r"^(?P<noise>[A-Z]{1,6})(?=[\u4e00-\u9fff])")
_BOUNDARY_LATIN_SUFFIX_PATTERN = re.compile(r"(?<=[\u4e00-\u9fff])(?P<noise>[A-Z]{1,6})$")
_LATIN_RUN_PATTERN = re.compile(r"[A-Za-z]+")
_ALLOWED_MIXED_SCRIPT_TOKENS = {"yes", "no", "ok", "okay"}


def _clean_single_line(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _compare_text(text):
    text = re.sub(r"^\[[^\]\n]{1,40}\]\s*", "", str(text or ""))
    text = re.sub(r"\s+", "", text)
    return re.sub(r"[，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—\-_\|/\\]", "", text).lower()


def _cjk_len(text):
    return len(re.findall(r"[\u4e00-\u9fff]", str(text or "")))


def _is_gap_placeholder(text):
    return str(text or "").strip() == SUBTITLE_AUDIO_GAP_PLACEHOLDER


def is_subtitle_audio_gap_slot(slot):
    return bool((slot or {}).get("gap_candidate") or _is_gap_placeholder((slot or {}).get("original_text")))


def _similarity(left, right):
    left_key = _compare_text(left)
    right_key = _compare_text(right)
    if not left_key or not right_key:
        return 0.0
    if left_key == right_key:
        return 1.0
    import difflib

    return difflib.SequenceMatcher(None, left_key, right_key, autojunk=False).ratio()


def _timestamp_seconds(value):
    parts = str(value or "").strip().replace(",", ".").split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except (TypeError, ValueError):
        return None
    return None


def parse_timed_subtitle_lines(text):
    """Parse bridge/subocr timed lines while retaining their exact time prefix."""

    parsed = []
    for line_index, raw_line in enumerate(str(text or "").splitlines()):
        line = str(raw_line or "").strip()
        if not line:
            continue
        match = _TIMED_SUBTITLE_LINE_PATTERN.match(line)
        if not match:
            parsed.append(
                {
                    "line_index": line_index,
                    "raw": line,
                    "prefix": "",
                    "start": None,
                    "end": None,
                    "text": line,
                }
            )
            continue
        start = _timestamp_seconds(match.group("start"))
        end = _timestamp_seconds(match.group("end"))
        if start is not None and (end is None or end < start):
            end = start
        parsed.append(
            {
                "line_index": line_index,
                "raw": line,
                "prefix": match.group("prefix"),
                "start": start,
                "end": end,
                "text": _clean_single_line(match.group("text")),
            }
        )
    return parsed


def _strip_supported_boundary_noise(text):
    """Return a possible OCR boundary cleanup; ASR evidence is still required to use it."""

    original = _clean_single_line(text)
    cleaned = original
    removed = []
    prefix_match = _BOUNDARY_LATIN_PREFIX_PATTERN.search(cleaned)
    if prefix_match:
        removed.append(f"prefix:{prefix_match.group('noise')}")
        cleaned = cleaned[prefix_match.end() :]
    suffix_match = _BOUNDARY_LATIN_SUFFIX_PATTERN.search(cleaned)
    if suffix_match:
        removed.append(f"suffix:{suffix_match.group('noise')}")
        cleaned = cleaned[: suffix_match.start()]
    if _cjk_len(cleaned) >= 4:
        first_cjk = re.search(r"[\u4e00-\u9fff]", cleaned)
        if first_cjk and first_cjk.start() > 0:
            prefix = cleaned[: first_cjk.start()]
            prefix_tokens = [match.group(0).casefold() for match in _LATIN_RUN_PATTERN.finditer(prefix)]
            if prefix_tokens and any(token not in _ALLOWED_MIXED_SCRIPT_TOKENS for token in prefix_tokens):
                removed.append(f"mixed-prefix:{prefix.strip()}")
                cleaned = cleaned[first_cjk.start() :]
        last_cjk = None
        for cjk_match in re.finditer(r"[\u4e00-\u9fff]", cleaned):
            last_cjk = cjk_match
        if last_cjk and last_cjk.end() < len(cleaned):
            suffix = cleaned[last_cjk.end() :]
            suffix_tokens = [match.group(0).casefold() for match in _LATIN_RUN_PATTERN.finditer(suffix)]
            if suffix_tokens and any(token not in _ALLOWED_MIXED_SCRIPT_TOKENS for token in suffix_tokens):
                removed.append(f"mixed-suffix:{suffix.strip()}")
                cleaned = cleaned[: last_cjk.end()]

        def remove_mixed_latin(match):
            token = match.group(0)
            if token.casefold() in _ALLOWED_MIXED_SCRIPT_TOKENS:
                return token
            if (
                match.start() > 0
                and match.end() < len(cleaned)
                and cleaned[match.start() - 1].isdigit()
                and cleaned[match.end()].isdigit()
            ):
                return token
            removed.append(f"mixed-infix:{token}")
            return ""

        cleaned = _LATIN_RUN_PATTERN.sub(remove_mixed_latin, cleaned)
    for wrong, right in OCR_SUSPECT_REPLACEMENTS:
        if wrong not in cleaned:
            continue
        repaired = cleaned.replace(wrong, right)
        if repaired == cleaned:
            continue
        removed.append(f"lexical:{wrong}->{right}")
        cleaned = repaired
    cleaned = _clean_single_line(cleaned)
    if _cjk_len(cleaned) < 4 or len(_compare_text(cleaned)) < 5:
        return original, []
    return cleaned, removed


def has_supported_ocr_boundary_noise(text):
    _cleaned, reasons = _strip_supported_boundary_noise(text)
    return bool(reasons)


def _restore_candidate_latin_tokens_from_ocr(candidate, reference):
    """Restore a short CJK name when ASR transliterates it inside matching context."""

    result = _clean_single_line(candidate)
    reference = _clean_single_line(reference)
    if not result or not reference:
        return result
    for match in reversed(list(re.finditer(r"[A-Za-z]{2,20}", result))):
        left = result[: match.start()]
        right = result[match.end() :]
        left_match = None
        right_match = None
        for size in range(min(4, len(left)), 0, -1):
            context = left[-size:]
            if _cjk_len(context) == len(context) and context in reference:
                left_match = context
                break
        for size in range(min(4, len(right)), 0, -1):
            context = right[:size]
            if _cjk_len(context) == len(context) and context in reference:
                right_match = context
                break
        if not left_match or not right_match:
            continue
        right_index = reference.find(right_match)
        left_index = reference.rfind(left_match, 0, right_index if right_index >= 0 else len(reference))
        if left_index < 0 or right_index < 0:
            continue
        replacement = reference[left_index + len(left_match) : right_index]
        if not 1 <= len(replacement) <= 4 or _cjk_len(replacement) != len(replacement):
            continue
        result = result[: match.start()] + replacement + result[match.end() :]
    return result


def _subtitle_temporal_overlap(ocr_line, asr_line, pad_seconds=0.45):
    ocr_start = ocr_line.get("start")
    ocr_end = ocr_line.get("end")
    asr_start = asr_line.get("start")
    asr_end = asr_line.get("end")
    if None in (ocr_start, ocr_end, asr_start, asr_end):
        return 0.0
    ocr_start = float(ocr_start)
    ocr_end = max(float(ocr_end), ocr_start + 0.05)
    asr_start = max(float(asr_start) - pad_seconds, 0.0)
    asr_end = max(float(asr_end) + pad_seconds, asr_start + 0.05)
    overlap = max(0.0, min(ocr_end, asr_end) - max(ocr_start, asr_start))
    return min(1.0, overlap / max(ocr_end - ocr_start, 0.05))


def _asr_phrase_candidates(text, reference_length):
    text = _clean_single_line(text)
    if not text:
        return []
    chunks = [
        _clean_single_line(chunk)
        for chunk in re.split(r"[，。！？、,.!?;；:：\n]+", text)
        if _clean_single_line(chunk)
    ]
    if not chunks:
        chunks = [text]
    candidates = []
    max_length = max(int(reference_length * 1.65), reference_length + 6, 12)
    for start_index in range(len(chunks)):
        combined = ""
        for end_index in range(start_index, min(len(chunks), start_index + 3)):
            combined += chunks[end_index]
            if len(_compare_text(combined)) > max_length:
                break
            candidates.append(combined)
    return list(dict.fromkeys(candidates))


def _best_supported_asr_phrase(ocr_line, asr_lines, reference):
    reference_key = _compare_text(reference)
    if not reference_key:
        return None
    best = None
    for asr_line in asr_lines:
        overlap = _subtitle_temporal_overlap(ocr_line, asr_line)
        if overlap < 0.55:
            continue
        for candidate in _asr_phrase_candidates(asr_line.get("text"), len(reference_key)):
            comparison_candidate = _restore_candidate_latin_tokens_from_ocr(candidate, reference)
            candidate_key = _compare_text(comparison_candidate)
            if not candidate_key:
                continue
            length_ratio = len(candidate_key) / max(len(reference_key), 1)
            if not 0.55 <= length_ratio <= 1.55:
                continue
            similarity = _similarity(reference, comparison_candidate)
            import difflib

            matcher = difflib.SequenceMatcher(None, reference_key, candidate_key, autojunk=False)
            matched_chars = sum(block.size for block in matcher.get_matching_blocks())
            match_coverage = matched_chars / max(len(reference_key), 1)
            length_score = max(0.0, 1.0 - abs(1.0 - length_ratio))
            score = similarity * 0.82 + match_coverage * 0.12 + length_score * 0.04 + overlap * 0.02
            row = {
                "text": candidate,
                "comparison_text": comparison_candidate,
                "similarity": similarity,
                "match_coverage": match_coverage,
                "temporal_overlap": overlap,
                "score": score,
            }
            if best is None or row["score"] > best["score"]:
                best = row
    return best


def _best_aligned_asr_for_isolated_boundary_row(ocr_line, asr_lines, original):
    """Return a complete ASR phrase only for a one-character OCR boundary remnant."""

    if not re.fullmatch(r"[\u4e00-\u9fff]", _clean_single_line(original)):
        return None
    ocr_start = ocr_line.get("start")
    ocr_end = ocr_line.get("end")
    if ocr_start is None or ocr_end is None:
        return None

    best = None
    for asr_line in asr_lines:
        asr_start = asr_line.get("start")
        asr_end = asr_line.get("end")
        candidate = _clean_single_line(asr_line.get("text"))
        cjk_count = _cjk_len(candidate)
        if (
            asr_start is None
            or asr_end is None
            or not 2 <= cjk_count <= 20
            or original not in candidate
            or float(asr_start) < float(ocr_start)
            or float(asr_end) > float(ocr_end)
        ):
            continue
        center_distance = abs(
            ((float(asr_start) + float(asr_end)) / 2.0)
            - ((float(ocr_start) + float(ocr_end)) / 2.0)
        )
        row = {
            "text": candidate,
            "cjk_count": cjk_count,
            "temporal_overlap": _subtitle_temporal_overlap(ocr_line, asr_line, pad_seconds=0.0),
            "center_distance": center_distance,
        }
        if best is None or (row["cjk_count"], row["center_distance"]) < (
            best["cjk_count"],
            best["center_distance"],
        ):
            best = row
    return best


VISUAL_ASR_EVIDENCE_MIN_CONFIDENCE = 0.975
VISUAL_ASR_EVIDENCE_MIN_SIMILARITY = 0.82
VISUAL_ASR_EVIDENCE_MIN_COVERAGE = 0.80


def _visual_confirmed_original_line_indexes(visual_report):
    if not isinstance(visual_report, dict):
        return set()
    return {
        int(value)
        for value in (visual_report.get("confirmedOriginalLineIndexes") or [])
        if str(value).lstrip("-").isdigit()
    }


def _visual_unresolved_candidates_by_line(visual_report):
    by_line = {}
    if not isinstance(visual_report, dict):
        return by_line
    for row in visual_report.get("unresolvedEvidence", []) or []:
        if not isinstance(row, dict):
            continue
        try:
            line_index = int(row.get("lineIndex"))
        except (TypeError, ValueError):
            continue
        candidates = []
        for candidate in row.get("candidates", []) or []:
            if not isinstance(candidate, dict):
                continue
            text = _clean_single_line(candidate.get("text"))
            try:
                confidence = float(candidate.get("confidence") or 0.0)
            except (TypeError, ValueError):
                confidence = 0.0
            if text and confidence >= VISUAL_ASR_EVIDENCE_MIN_CONFIDENCE:
                candidates.append({"text": text, "confidence": confidence})
        if candidates:
            by_line[line_index] = candidates[:2]
    return by_line


def _complete_visual_candidate_from_asr(visual_text, asr_text):
    """Keep visual glyphs and append only a short ASR-supported trailing tail."""

    visual_text = _clean_single_line(visual_text)
    asr_text = _clean_single_line(asr_text)
    visual_key = _compare_text(visual_text)
    asr_key = _compare_text(asr_text)
    if not visual_key or not asr_key or visual_key == asr_key:
        return visual_text
    import difflib

    terminal_blocks = [
        block
        for block in difflib.SequenceMatcher(None, visual_key, asr_key, autojunk=False).get_matching_blocks()
        if block.size and block.a + block.size == len(visual_key)
    ]
    if not terminal_blocks:
        return visual_text
    block = max(terminal_blocks, key=lambda item: (item.size, item.b))
    suffix = asr_key[block.b + block.size :]
    if not suffix or len(suffix) > 3 or _cjk_len(suffix) != len(suffix):
        return visual_text
    return visual_text + suffix


def _best_visual_asr_evidence_consensus(ocr_line, asr_lines, candidates):
    best = None
    for candidate in candidates or []:
        visual_text = _clean_single_line((candidate or {}).get("text"))
        if not visual_text:
            continue
        evidence = _best_supported_asr_phrase(ocr_line, asr_lines, visual_text)
        if not evidence:
            continue
        if (
            float(evidence.get("similarity") or 0.0) < VISUAL_ASR_EVIDENCE_MIN_SIMILARITY
            or float(evidence.get("match_coverage") or 0.0) < VISUAL_ASR_EVIDENCE_MIN_COVERAGE
        ):
            continue
        row = {
            "text": _complete_visual_candidate_from_asr(visual_text, evidence.get("text")),
            "visual_text": visual_text,
            "visual_confidence": float(candidate.get("confidence") or 0.0),
            "asr_evidence": str(evidence.get("text") or ""),
            "similarity": float(evidence.get("similarity") or 0.0),
            "match_coverage": float(evidence.get("match_coverage") or 0.0),
            "temporal_overlap": float(evidence.get("temporal_overlap") or 0.0),
        }
        score = row["similarity"] * 0.70 + row["match_coverage"] * 0.20 + row["visual_confidence"] * 0.10
        if best is None or score > best["score"]:
            best = {**row, "score": score}
    return best


def fuse_ocr_with_asr_timed_text(ocr_timed_text, asr_timed_text, visual_report=None):
    """Repair explicit OCR boundary noise with temporally aligned ASR evidence.

    The OCR line count, order, and timestamp prefixes are invariant. Clean OCR lines
    are deliberately outside this deterministic fusion policy.
    """

    ocr_lines = parse_timed_subtitle_lines(ocr_timed_text)
    asr_lines = [
        line
        for line in parse_timed_subtitle_lines(asr_timed_text)
        if line.get("start") is not None and line.get("end") is not None and line.get("text")
    ]
    report = {
        "enabled": bool(ocr_lines and asr_lines),
        "ocrLineCount": len(ocr_lines),
        "asrLineCount": len(asr_lines),
        "candidateLineCount": 0,
        "changedLineCount": 0,
        "preservedLineCount": len(ocr_lines),
        "changes": [],
        "policy": "timed-ocr-evidence-v2",
    }
    if not ocr_lines or not asr_lines:
        return str(ocr_timed_text or "").strip(), report

    visual_candidates_by_line = _visual_unresolved_candidates_by_line(visual_report)
    visual_confirmed_original_line_indexes = _visual_confirmed_original_line_indexes(visual_report)
    output_lines = []
    for ocr_line in ocr_lines:
        original = _clean_single_line(ocr_line.get("text"))
        repaired, reasons = _strip_supported_boundary_noise(original)
        corrected = original
        visual_evidence = _best_visual_asr_evidence_consensus(
            ocr_line,
            asr_lines,
            visual_candidates_by_line.get(int(ocr_line.get("line_index", 0)), []),
        )
        if visual_evidence:
            report["candidateLineCount"] += 1
            corrected = visual_evidence["text"]
            report["changes"].append(
                {
                    "lineIndex": int(ocr_line.get("line_index", 0)),
                    "start": round(float(ocr_line.get("start") or 0.0), 3),
                    "end": round(float(ocr_line.get("end") or 0.0), 3),
                    "original": original,
                    "corrected": corrected,
                    "visualEvidence": visual_evidence["visual_text"],
                    "visualConfidence": round(visual_evidence["visual_confidence"], 4),
                    "asrEvidence": visual_evidence["asr_evidence"],
                    "similarity": round(visual_evidence["similarity"], 4),
                    "matchCoverage": round(visual_evidence["match_coverage"], 4),
                    "temporalOverlap": round(visual_evidence["temporal_overlap"], 4),
                    "strategy": "visual_asr_evidence_consensus",
                }
            )
        else:
            isolated_evidence = _best_aligned_asr_for_isolated_boundary_row(ocr_line, asr_lines, original)
            if isolated_evidence:
                report["candidateLineCount"] += 1
                corrected = isolated_evidence["text"]
                report["changes"].append(
                    {
                        "lineIndex": int(ocr_line.get("line_index", 0)),
                        "start": round(float(ocr_line.get("start") or 0.0), 3),
                        "end": round(float(ocr_line.get("end") or 0.0), 3),
                        "original": original,
                        "corrected": corrected,
                        "asrEvidence": corrected,
                        "similarity": 1.0,
                        "matchCoverage": 1.0,
                        "temporalOverlap": round(float(isolated_evidence["temporal_overlap"]), 4),
                        "reasons": [f"isolated-cjk:{original}"],
                        "strategy": "asr_isolated_boundary_evidence",
                    }
                )
            elif (
                reasons
                and int(ocr_line.get("line_index", 0)) not in visual_confirmed_original_line_indexes
                and ocr_line.get("start") is not None
                and ocr_line.get("end") is not None
            ):
                report["candidateLineCount"] += 1
                evidence = _best_supported_asr_phrase(ocr_line, asr_lines, repaired)
                if evidence and evidence["similarity"] >= 0.68 and evidence["match_coverage"] >= 0.60:
                    candidate = _restore_candidate_latin_tokens_from_ocr(evidence["text"], repaired)
                    has_mixed_infix = any(str(reason).startswith("mixed-infix:") for reason in reasons)
                    has_mixed_boundary = any(
                        str(reason).startswith(("mixed-prefix:", "mixed-suffix:")) for reason in reasons
                    )
                    repaired_has_latin = bool(re.search(r"[A-Za-z]", repaired))
                    candidate_has_latin = bool(re.search(r"[A-Za-z]", candidate))
                    loses_cjk = _cjk_len(candidate) + 1 < _cjk_len(repaired)
                    if has_mixed_infix:
                        corrected = candidate
                        strategy = "asr_phrase_replacement"
                    elif has_mixed_boundary:
                        corrected = repaired
                        strategy = "ocr_boundary_cleanup_asr_supported"
                    elif candidate_has_latin and not repaired_has_latin and loses_cjk:
                        corrected = repaired
                        strategy = "ocr_boundary_cleanup_asr_supported"
                    elif evidence["similarity"] >= 0.78:
                        corrected = candidate
                        strategy = "asr_phrase_replacement"
                    else:
                        corrected = repaired
                        strategy = "ocr_boundary_cleanup_asr_supported"
                    if corrected and _compare_text(corrected) != _compare_text(original):
                        report["changes"].append(
                            {
                                "lineIndex": int(ocr_line.get("line_index", 0)),
                                "start": round(float(ocr_line.get("start") or 0.0), 3),
                                "end": round(float(ocr_line.get("end") or 0.0), 3),
                                "original": original,
                                "corrected": corrected,
                                "asrEvidence": candidate,
                                "similarity": round(float(evidence["similarity"]), 4),
                                "matchCoverage": round(float(evidence["match_coverage"]), 4),
                                "temporalOverlap": round(float(evidence["temporal_overlap"]), 4),
                                "reasons": reasons,
                                "strategy": strategy,
                            }
                        )
        prefix = str(ocr_line.get("prefix") or "").strip()
        output_lines.append(f"{prefix} {corrected}".strip() if prefix else corrected)

    report["changedLineCount"] = len(report["changes"])
    report["preservedLineCount"] = max(len(ocr_lines) - report["changedLineCount"], 0)
    return "\n".join(output_lines).strip(), report


def _apply_known_ocr_replacements(text):
    result = str(text or "")
    for wrong, right in OCR_SUSPECT_REPLACEMENTS:
        result = result.replace(wrong, right)
    return result


def has_suspect_ocr_text(text):
    text = str(text or "")
    if not text:
        return False
    if any(wrong in text for wrong, _right in OCR_SUSPECT_REPLACEMENTS):
        return True
    compact = _compare_text(text)
    if len(compact) >= 3 and any(char in compact for char in OCR_SUSPECT_CHARS):
        return True
    if re.search(r"\d(?=[\u4e00-\u9fff])|(?<=[\u4e00-\u9fff])\d", compact):
        return True
    return False


def should_accept_subtitle_audio_gap_text(candidate, confidence="medium"):
    candidate = _clean_single_line(candidate)
    if not candidate:
        return False
    if _is_gap_placeholder(candidate):
        return False
    compact = _compare_text(candidate)
    if not compact:
        return False
    if compact in {"无", "没有", "空", "听不清", "无法听清", "无字幕", "没有字幕", "无对白", "没有对白"}:
        return False
    confidence = str(confidence or "medium").strip().lower()
    if confidence == "low":
        return False
    cjk_count = _cjk_len(candidate)
    if cjk_count <= 0:
        return False
    if cjk_count > 34:
        return False
    return True


def should_accept_subtitle_audio_text(original, candidate):
    original = _clean_single_line(original)
    candidate = _clean_single_line(candidate)
    if not candidate or not original:
        return False
    if _compare_text(original) == _compare_text(candidate):
        return True
    locally_repaired = _apply_known_ocr_replacements(original)
    if _compare_text(locally_repaired) == _compare_text(candidate):
        return True
    original_cjk = _cjk_len(original)
    candidate_cjk = _cjk_len(candidate)
    if original_cjk <= 2 and candidate_cjk <= 3 and not has_suspect_ocr_text(original):
        return False
    ratio = _similarity(original, candidate)
    if has_suspect_ocr_text(original) and ratio >= 0.38:
        return True
    if ratio >= 0.68:
        return True
    if original_cjk >= 8 and candidate_cjk >= 8 and ratio >= 0.55:
        return True
    return False


def filter_subtitle_audio_fusion_results(slots, result_map):
    filtered = {}
    rejected = []
    slot_by_id = {str(slot.get("slot_id")): slot for slot in slots or []}
    for slot_id, result in (result_map or {}).items():
        row = dict(result or {})
        slot = slot_by_id.get(str(slot_id))
        original = _clean_single_line((slot or {}).get("original_text"))
        candidate = _clean_single_line(row.get("text"))
        if is_subtitle_audio_gap_slot(slot):
            if should_accept_subtitle_audio_gap_text(candidate, row.get("confidence")):
                row["text"] = candidate
            else:
                row["text"] = ""
                row["audio_gap_rejected"] = True
                rejected.append(str(slot_id))
            filtered[str(slot_id)] = row
            continue
        if original and candidate and not should_accept_subtitle_audio_text(original, candidate):
            row["text"] = original
            row["audio_text_rejected"] = True
            rejected.append(str(slot_id))
        filtered[str(slot_id)] = row
    return filtered, rejected


def _seconds(us):
    try:
        return max(float(us or 0) / 1_000_000.0, 0.0)
    except (TypeError, ValueError):
        return 0.0


def build_subtitle_audio_gap_segments(
    segments,
    *,
    video_duration_seconds=0.0,
    gap_threshold_seconds=1.35,
    max_gap_seconds=9.0,
    target_slot_seconds=1.9,
    max_slots_per_gap=4,
):
    """Insert placeholder segments for timeline gaps where OCR may have missed short subtitles."""

    normalized = []
    for source_index, item in enumerate(segments or []):
        if not isinstance(item, dict):
            continue
        start_us = max(int(item.get("start_us", 0) or 0), 0)
        end_us = max(int(item.get("end_us", start_us) or start_us), start_us)
        if not item.get("texts"):
            continue
        row = dict(item)
        row["start_us"] = start_us
        row["end_us"] = end_us
        row["_source_index"] = source_index
        normalized.append(row)
    normalized.sort(key=lambda item: (int(item.get("start_us", 0)), int(item.get("end_us", 0)), int(item.get("_source_index", 0))))
    if not normalized:
        return []

    threshold_us = max(int(float(gap_threshold_seconds or 0.0) * 1_000_000), 300_000)
    max_gap_us = max(int(float(max_gap_seconds or 0.0) * 1_000_000), threshold_us)
    target_us = max(int(float(target_slot_seconds or 0.0) * 1_000_000), 500_000)
    max_slots_per_gap = max(1, int(max_slots_per_gap or 1))
    video_end_us = max(int(float(video_duration_seconds or 0.0) * 1_000_000), 0)

    augmented = []

    def append_gap(start_us, end_us):
        gap_us = end_us - start_us
        if gap_us < threshold_us:
            return
        gap_us = min(gap_us, max_gap_us)
        end_us = start_us + gap_us
        slot_count = max(1, min(max_slots_per_gap, int((gap_us + target_us - 1) // target_us)))
        for index in range(slot_count):
            slot_start = start_us + (gap_us * index) // slot_count
            slot_end = start_us + (gap_us * (index + 1)) // slot_count
            if slot_end - slot_start < 350_000:
                continue
            augmented.append(
                {
                    "start_us": slot_start,
                    "end_us": slot_end,
                    "texts": [SUBTITLE_AUDIO_GAP_PLACEHOLDER],
                    "gap_candidate": True,
                }
            )

    previous_end = None
    for item in normalized:
        start_us = int(item.get("start_us", 0) or 0)
        end_us = int(item.get("end_us", start_us) or start_us)
        if previous_end is not None and start_us > previous_end:
            append_gap(previous_end, start_us)
        copy = dict(item)
        copy.pop("_source_index", None)
        augmented.append(copy)
        previous_end = max(previous_end or 0, end_us)

    if video_end_us > 0 and previous_end is not None and video_end_us > previous_end:
        append_gap(previous_end, video_end_us)

    augmented.sort(key=lambda item: (int(item.get("start_us", 0)), int(item.get("end_us", 0)), 1 if item.get("gap_candidate") else 0))
    return augmented


def build_subtitle_audio_slots(segments):
    """Flatten timed OCR segments into stable, addressable text slots."""

    normalized = []
    for source_index, item in enumerate(segments or []):
        if not isinstance(item, dict):
            continue
        start_us = int(item.get("start_us", 0) or 0)
        end_us = max(int(item.get("end_us", start_us) or start_us), start_us)
        texts = item.get("texts") or []
        clean_texts = [_clean_single_line(text) for text in texts]
        clean_texts = [text for text in clean_texts if text]
        if not clean_texts:
            continue
        normalized.append((start_us, end_us, source_index, clean_texts, bool(item.get("gap_candidate"))))

    normalized.sort(key=lambda row: (row[0], row[1], row[2]))
    slots = []
    for ordered_index, (start_us, end_us, source_index, texts, gap_candidate) in enumerate(normalized, 1):
        for text_index, text in enumerate(texts, 1):
            slots.append(
                {
                    "slot_id": f"s{ordered_index:05d}_{text_index:02d}",
                    "source_index": source_index,
                    "text_index": text_index - 1,
                    "start_us": start_us,
                    "end_us": end_us,
                    "start": _seconds(start_us),
                    "end": _seconds(end_us),
                    "original_text": text,
                    "gap_candidate": bool(gap_candidate or _is_gap_placeholder(text)),
                }
            )
    return slots


def build_subtitle_audio_group(group_index, slots, *, pad_before=0.45, pad_after=0.75, suffix=""):
    slots = list(slots or [])
    if not slots:
        return None
    start = max(min(float(slot.get("start", 0.0) or 0.0) for slot in slots) - pad_before, 0.0)
    end = max(max(float(slot.get("end", start) or start) for slot in slots) + pad_after, start + 0.6)
    group_id = f"clip_{int(group_index):04d}{suffix}"
    return {
        "clip_id": group_id,
        "start": start,
        "end": end,
        "slots": slots,
    }


def build_subtitle_audio_groups(
    slots,
    *,
    max_seconds=120.0,
    max_slots=72,
    max_gap_seconds=18.0,
):
    """Group OCR slots into audio requests without losing absolute timing."""

    slots = sorted(
        (dict(slot) for slot in (slots or []) if isinstance(slot, dict)),
        key=lambda slot: (float(slot.get("start", 0.0)), float(slot.get("end", 0.0)), slot.get("slot_id", "")),
    )
    if not slots:
        return []
    max_seconds = max(10.0, float(max_seconds or 120.0))
    max_slots = max(1, int(max_slots or 72))
    max_gap_seconds = max(0.5, float(max_gap_seconds or 18.0))
    groups = []
    current = []
    for slot in slots:
        if not current:
            current = [slot]
            continue
        group_start = float(current[0].get("start", 0.0) or 0.0)
        group_end = max(float(item.get("end", group_start) or group_start) for item in current)
        slot_end = float(slot.get("end", group_end) or group_end)
        slot_start = float(slot.get("start", group_end) or group_end)
        span = max(slot_end, group_end) - group_start
        gap = slot_start - group_end
        if len(current) >= max_slots or span > max_seconds or gap > max_gap_seconds:
            group = build_subtitle_audio_group(len(groups) + 1, current)
            if group:
                groups.append(group)
            current = [slot]
        else:
            current.append(slot)
    group = build_subtitle_audio_group(len(groups) + 1, current)
    if group:
        groups.append(group)
    return groups


def split_subtitle_audio_group(group):
    slots = list((group or {}).get("slots") or [])
    if len(slots) < 2:
        return []
    midpoint = max(1, len(slots) // 2)
    base_id = str((group or {}).get("clip_id") or "clip")
    match = re.search(r"(\d+)", base_id)
    group_index = int(match.group(1)) if match else 1
    left = build_subtitle_audio_group(group_index, slots[:midpoint], suffix="a")
    right = build_subtitle_audio_group(group_index, slots[midpoint:], suffix="b")
    return [part for part in (left, right) if part]


def parse_subtitle_audio_fusion_json(raw):
    text = str(raw or "").strip()
    if not text:
        return {}
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"\s*```$", "", text).strip()
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else {}
    except Exception:
        pass
    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return {}
    try:
        payload = json.loads(match.group(0))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def normalize_subtitle_audio_fusion_result(raw, group):
    payload = parse_subtitle_audio_fusion_json(raw)
    expected_clip_id = str((group or {}).get("clip_id") or "")
    returned_clip_id = str(payload.get("clip_id") or "")
    if returned_clip_id and expected_clip_id and returned_clip_id != expected_clip_id:
        return {"ok": False, "complete": False, "results": {}, "missing_ids": [], "error": "clip_id_mismatch"}

    expected = {str(slot.get("slot_id")): slot for slot in (group or {}).get("slots") or []}
    results = {}
    for item in payload.get("segments") or []:
        if not isinstance(item, dict):
            continue
        slot_id = str(item.get("id") or item.get("slot_id") or "").strip()
        if not slot_id or slot_id not in expected or slot_id in results:
            continue
        original = _clean_single_line(expected[slot_id].get("original_text"))
        text = _clean_single_line(item.get("text"))
        gap_candidate = is_subtitle_audio_gap_slot(expected[slot_id])
        embedded_speaker = ""
        marker = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", text)
        if marker:
            embedded_speaker, text = marker.groups()
            text = _clean_single_line(text)
        confidence = str(item.get("confidence") or "medium").strip().lower()
        if confidence not in {"high", "medium", "low"}:
            confidence = "medium"
        if gap_candidate and (
            not text
            or text in {"[听不清]", "听不清", "无法听清"}
            or _compare_text(text) in {"无", "没有", "空", "听不清", "无法听清", "无字幕", "没有字幕", "无对白", "没有对白"}
        ):
            text = ""
            confidence = "low"
        elif not text or text in {"[听不清]", "听不清", "无法听清"}:
            text = original
            confidence = "low"
        max_length = 70 if gap_candidate else max(len(original) * 4 + 20, 80)
        if len(text) > max_length:
            text = "" if gap_candidate else original
            confidence = "low"
        kind = str(item.get("kind") or item.get("type") or "").strip().lower()
        if kind not in {"dialogue", "narration", "other"}:
            kind = "other"
        speaker = _clean_single_line(item.get("speaker")) or _clean_single_line(embedded_speaker)
        speaker_id = _clean_single_line(
            item.get("speaker_id")
            or item.get("speakerId")
            or item.get("speaker_label")
            or item.get("speakerLabel")
        )
        if speaker and not speaker_id and re.fullmatch(
            r"(?:s|spk|speaker|说话人|人物)\s*[-_#：:]*\s*\d{1,2}",
            speaker,
            flags=re.IGNORECASE,
        ):
            speaker_id = speaker
            speaker = ""
        likely_narration = is_likely_narration_or_commentary_text(text or original)
        if likely_narration:
            kind = "narration"
            speaker = ""
            speaker_id = ""
        elif speaker and kind == "other":
            kind = "dialogue"
        results[slot_id] = {
            "text": text,
            "confidence": confidence,
            "kind": kind,
            "speaker": speaker,
            "speaker_id": speaker_id,
        }

    missing_ids = [slot_id for slot_id in expected if slot_id not in results]
    return {
        "ok": bool(results),
        "complete": bool(expected) and not missing_ids,
        "results": results,
        "missing_ids": missing_ids,
        "error": "" if results else "empty_result",
    }


def build_subtitle_audio_fusion_cache_key(video_path, route, group):
    path = Path(str(video_path or ""))
    try:
        stat = path.stat()
        video_identity = {
            "path": str(path.resolve()),
            "size": int(stat.st_size),
            "mtime_ns": int(stat.st_mtime_ns),
        }
    except OSError:
        video_identity = {"path": str(path), "size": 0, "mtime_ns": 0}
    seed = {
        "version": SUBTITLE_AUDIO_FUSION_VERSION,
        "video": video_identity,
        "provider": str((route or {}).get("provider_key") or ""),
        "model": str((route or {}).get("model") or ""),
        "clip_id": str((group or {}).get("clip_id") or ""),
        "start": round(float((group or {}).get("start", 0.0) or 0.0), 3),
        "end": round(float((group or {}).get("end", 0.0) or 0.0), 3),
        "slots": [
            {
                "id": slot.get("slot_id"),
                "start_us": int(slot.get("start_us", 0) or 0),
                "end_us": int(slot.get("end_us", 0) or 0),
                "text": slot.get("original_text", ""),
            }
            for slot in (group or {}).get("slots") or []
        ],
    }
    raw = json.dumps(seed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()


def apply_subtitle_audio_fusion_results(segments, slots, result_map):
    updated = []
    last_gap_key = ""
    slot_lookup = {
        (int(slot.get("source_index", -1)), int(slot.get("text_index", -1))): slot
        for slot in slots or []
    }
    for source_index, item in enumerate(segments or []):
        if not isinstance(item, dict):
            continue
        row = dict(item)
        texts = []
        for text_index, raw_text in enumerate(item.get("texts") or []):
            original = _clean_single_line(raw_text)
            slot = slot_lookup.get((source_index, text_index))
            result = result_map.get(slot.get("slot_id")) if slot else None
            candidate = _clean_single_line((result or {}).get("text"))
            if item.get("gap_candidate") or (slot and is_subtitle_audio_gap_slot(slot)):
                if candidate:
                    texts.append(candidate)
                continue
            texts.append(candidate or original)
        row["texts"] = [text for text in texts if text]
        if row.get("gap_candidate"):
            row.pop("gap_candidate", None)
            if not row["texts"]:
                continue
            gap_key = _compare_text(row["texts"][0])
            if gap_key and gap_key == last_gap_key:
                continue
            last_gap_key = gap_key
        else:
            last_gap_key = ""
        updated.append(row)
    return updated


__all__ = [
    "SUBTITLE_AUDIO_FUSION_VERSION",
    "SUBTITLE_AUDIO_GAP_PLACEHOLDER",
    "apply_subtitle_audio_fusion_results",
    "build_subtitle_audio_fusion_cache_key",
    "build_subtitle_audio_group",
    "build_subtitle_audio_groups",
    "build_subtitle_audio_gap_segments",
    "build_subtitle_audio_slots",
    "filter_subtitle_audio_fusion_results",
    "fuse_ocr_with_asr_timed_text",
    "has_suspect_ocr_text",
    "has_supported_ocr_boundary_noise",
    "is_subtitle_audio_gap_slot",
    "normalize_subtitle_audio_fusion_result",
    "parse_timed_subtitle_lines",
    "parse_subtitle_audio_fusion_json",
    "should_accept_subtitle_audio_gap_text",
    "should_accept_subtitle_audio_text",
    "split_subtitle_audio_group",
]

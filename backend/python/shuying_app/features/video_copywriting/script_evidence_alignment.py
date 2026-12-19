# -*- coding: utf-8 -*-
"""Script-to-video evidence alignment for video copywriting."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from difflib import SequenceMatcher
from pathlib import Path

from shuying_app.features.ai_metrics import split_script_metrics_block
from shuying_app.features.video_copywriting.long_form_delivery import (
    build_video_copywriting_long_form_plain_text_evidence_arcs,
)


SCRIPT_EVIDENCE_ALIGNMENT_VERSION = "2026-08-02-script-evidence-alignment-v2"
SCRIPT_EVIDENCE_ALIGNMENT_JSON = "script_evidence_alignment.json"
SCRIPT_EVIDENCE_ALIGNMENT_TEXT = "script_evidence_alignment.txt"


class VideoCopywritingScriptEvidenceAlignmentMixin:
    def strip_video_copywriting_script_for_evidence_alignment(self, script):
        text, _metrics = split_script_metrics_block(str(script or ""))
        text = re.sub(r"<<<\s*(?:END_)?INC\s*>>>", "", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()

    def normalize_video_copywriting_alignment_text(self, text):
        value = str(text or "").strip().lower()
        value = re.sub(r"\[[^\]\r\n]{1,24}\]", "", value)
        value = re.sub(r"\u3010[^\u3011\r\n]{1,24}\u3011", "", value)
        value = re.sub(r"<<<[^>\r\n]{1,80}>>>", "", value)
        return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", value)

    def build_video_copywriting_alignment_terms(self, text):
        normalized = self.normalize_video_copywriting_alignment_text(text)
        if not normalized:
            return set()
        terms = set()
        if len(normalized) <= 2:
            terms.add(normalized)
            return terms
        for size in (2, 3):
            if len(normalized) < size:
                continue
            for index in range(0, len(normalized) - size + 1):
                terms.add(normalized[index : index + size])
        return terms

    def format_video_copywriting_alignment_time(self, seconds):
        try:
            value = max(float(seconds or 0.0), 0.0)
        except (TypeError, ValueError):
            value = 0.0
        formatter = getattr(self, "format_video_copywriting_time", None)
        if callable(formatter):
            try:
                return formatter(value)
            except Exception:
                pass
        minutes = int(value // 60)
        secs = int(value % 60)
        millis = int(round((value - int(value)) * 1000))
        return f"{minutes:02d}:{secs:02d}.{millis:03d}"

    def video_copywriting_alignment_text_value(self, value):
        if value is None:
            return ""
        if isinstance(value, str):
            return value.strip()
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, list):
            return " / ".join(
                self.video_copywriting_alignment_text_value(item)
                for item in value
                if self.video_copywriting_alignment_text_value(item)
            )
        if isinstance(value, dict):
            pieces = []
            for key in ("text", "summary", "visual", "voice", "narrative", "org"):
                item = self.video_copywriting_alignment_text_value(value.get(key))
                if item:
                    pieces.append(item)
            return " / ".join(pieces)
        return str(value).strip()

    def split_video_copywriting_script_alignment_segments(self, script):
        text = self.strip_video_copywriting_script_for_evidence_alignment(script)
        if not text:
            return []
        raw_blocks = [
            block.strip()
            for block in re.split(r"(?:\r?\n\s*){2,}|\r?\n", text)
            if block and block.strip()
        ]
        if not raw_blocks:
            raw_blocks = [text]
        raw_blocks = self.merge_video_copywriting_voiceover_alignment_blocks(raw_blocks)
        segments = []

        def flush(buffer):
            value = "".join(buffer).strip()
            if not value:
                return
            segments.append(
                {
                    "index": len(segments) + 1,
                    "text": value,
                    "normalized": self.normalize_video_copywriting_alignment_text(value),
                    "terms": self.build_video_copywriting_alignment_terms(value),
                }
            )

        for block in raw_blocks:
            if len(block) <= 220:
                flush([block])
                continue
            sentences = [
                item.strip()
                for item in re.split(r"(?<=[\u3002\uff01\uff1f!?\uff1b;])", block)
                if item and item.strip()
            ]
            current = []
            current_len = 0
            for sentence in sentences or [block]:
                next_len = current_len + len(sentence)
                if current and next_len > 220:
                    flush(current)
                    current = []
                    current_len = 0
                current.append(sentence)
                current_len += len(sentence)
            flush(current)
        return segments

    def merge_video_copywriting_voiceover_alignment_blocks(self, raw_blocks):
        """Group dense口播 lines into narrative units for evidence tracing only."""

        blocks = [str(block or "").strip() for block in raw_blocks or [] if str(block or "").strip()]
        if len(blocks) < 24:
            return blocks
        normalized_lengths = [
            len(self.normalize_video_copywriting_alignment_text(block))
            for block in blocks
            if self.normalize_video_copywriting_alignment_text(block)
        ]
        if not normalized_lengths:
            return blocks
        average_len = sum(normalized_lengths) / max(len(normalized_lengths), 1)
        if average_len > 46:
            return blocks
        grouped = []
        current = []
        current_len = 0

        def flush_current():
            nonlocal current, current_len
            if current:
                grouped.append("\n".join(current).strip())
            current = []
            current_len = 0

        for block in blocks:
            block_len = len(self.normalize_video_copywriting_alignment_text(block))
            reset_line = self.is_video_copywriting_alignment_timeline_reset_segment(block)
            if reset_line:
                flush_current()
            if current and (current_len >= 92 or current_len + block_len > 178):
                flush_current()
            current.append(block)
            current_len += block_len
            if reset_line and current_len >= 54:
                flush_current()
            elif current_len >= 112:
                flush_current()
        flush_current()
        return grouped or blocks

    def is_video_copywriting_alignment_timeline_reset_segment(self, text):
        normalized = self.normalize_video_copywriting_alignment_text(text)
        if not normalized:
            return False
        return bool(
            re.search(
                r"(要从|得从|还要从|故事从|一切从|时间回到|镜头回到|回到最开始|回到开头|从.{0,18}开始说起)",
                normalized,
            )
        )

    def build_video_copywriting_plain_text_alignment_entries(self, evidence_text):
        """Create source-order audit entries for a TXT-only recognition task.

        TXT uploads have no frame timestamps or persisted project event-track
        files.  The long-form planner already derives deterministic,
        source-locked beats from that same text; expose those beats to the
        final audit too.  ``start``/``end`` intentionally remain zero because
        source order is evidence here, not an invented video timestamp.
        """
        arcs = build_video_copywriting_long_form_plain_text_evidence_arcs(
            evidence_text,
            max_beats=512,
        )
        entries = []
        for entry_index, arc in enumerate(arcs):
            match = re.match(
                r"^([A-Za-z0-9_.-]+:\d{4}(?::[^\s\[]{1,120})?)\s+(.+)$",
                str(arc or "").strip(),
            )
            if not match:
                continue
            event_id = str(match.group(1) or "").strip()
            text = str(match.group(2) or "").strip()
            normalized = self.normalize_video_copywriting_alignment_text(text)
            if not event_id or not normalized:
                continue
            source_order = entry_index + 1
            entries.append(
                {
                    "track": "long_form_evidence_beat",
                    "entry_index": entry_index,
                    "event_id": event_id,
                    "event_kind": "plain_text_source_order",
                    "start": 0.0,
                    "end": 0.0,
                    "start_text": f"源序 {source_order:04d}",
                    "end_text": f"源序 {source_order:04d}",
                    "text": text,
                    "visual": "",
                    "voice": "",
                    "narrative": "",
                    "confidence": "source_locked",
                    "source_order": source_order,
                    "normalized": normalized,
                    "terms": self.build_video_copywriting_alignment_terms(text),
                }
            )
        return entries

    def build_video_copywriting_story_bucket_alignment_entries(self, evidence_dir):
        evidence_dir = Path(evidence_dir) if evidence_dir else None
        if not evidence_dir:
            return []
        path = evidence_dir / "story_buckets_manifest.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
        except (OSError, json.JSONDecodeError):
            return []
        buckets = payload.get("buckets") if isinstance(payload, dict) else []
        if not isinstance(buckets, list):
            return []
        entries = []
        for bucket_index, bucket in enumerate(buckets):
            if not isinstance(bucket, dict):
                continue
            card = bucket.get("structure_card") if isinstance(bucket.get("structure_card"), dict) else {}
            time_range = card.get("time_range") if isinstance(card.get("time_range"), dict) else {}
            nodes = bucket.get("event_nodes") if isinstance(bucket.get("event_nodes"), list) else []
            if not nodes and isinstance(card.get("event_nodes"), list):
                nodes = card.get("event_nodes")
            text_parts = []
            for key in ("title", "summary", "mainline", "storyline", "narrative", "timeline_text"):
                value = self.video_copywriting_alignment_text_value(card.get(key) or bucket.get(key))
                if value:
                    text_parts.append(value)
            for node in nodes[:80]:
                if not isinstance(node, dict):
                    continue
                summary = self.video_copywriting_alignment_text_value(node.get("summary"))
                if summary:
                    text_parts.append(summary)
                for key in ("dialogue_asr", "ocr_check_low"):
                    value = self.video_copywriting_alignment_text_value(node.get(key))
                    if value:
                        text_parts.append(value)
            combined = "\n".join(dict.fromkeys(text_parts)).strip()
            normalized = self.normalize_video_copywriting_alignment_text(combined)
            if not normalized:
                continue
            try:
                start = float(time_range.get("start", 0.0) or 0.0)
                end = float(time_range.get("end", start) or start)
            except (TypeError, ValueError):
                start = end = 0.0
            if not start and nodes:
                try:
                    start = float((nodes[0] or {}).get("start", 0.0) or 0.0)
                    end = float((nodes[-1] or {}).get("end", start) or start)
                except (TypeError, ValueError):
                    start = end = 0.0
            if end < start:
                end = start
            bucket_no = int(bucket.get("clip_id") or bucket_index + 1)
            entries.append(
                {
                    "track": "story_bucket",
                    "entry_index": bucket_index,
                    "event_id": f"story_bucket:{bucket_no:04d}",
                    "event_kind": "story_bucket",
                    "start": round(start, 3),
                    "end": round(end, 3),
                    "start_text": time_range.get("start_text") or self.format_video_copywriting_alignment_time(start),
                    "end_text": time_range.get("end_text") or self.format_video_copywriting_alignment_time(end),
                    "text": combined[:5000],
                    "visual": "",
                    "voice": "",
                    "narrative": "",
                    "confidence": "story_bucket",
                    "source_order": bucket_index + 1,
                    "normalized": normalized[:9000],
                    "terms": self.build_video_copywriting_alignment_terms(combined[:5000]),
                }
            )
        return entries

    def load_video_copywriting_script_alignment_entries(
        self,
        project_evidence_path="",
        *,
        fallback_evidence_text="",
        fallback_storage_dir="",
    ):
        evidence_dir = None
        resolver = getattr(self, "resolve_video_copywriting_project_evidence_dir", None)
        if callable(resolver):
            evidence_dir = resolver(project_evidence_path)
        evidence_dir = Path(evidence_dir) if evidence_dir else None
        reader = getattr(self, "read_video_copywriting_project_evidence_json", None)
        track_specs = (
            ("writing_event_track", "writing_event_track.json"),
            ("final_story_track", "final_story_track.json"),
        )
        entries = []
        seen = set()
        if evidence_dir:
            for bucket_entry in self.build_video_copywriting_story_bucket_alignment_entries(evidence_dir):
                entries.append(bucket_entry)
                seen.add((bucket_entry.get("track"), bucket_entry.get("event_id")))
        for track_name, filename in track_specs if evidence_dir else ():
            if callable(reader):
                try:
                    payload = reader(evidence_dir, filename)
                except (OSError, TypeError, ValueError, json.JSONDecodeError):
                    payload = {}
            else:
                path = evidence_dir / filename
                try:
                    payload = json.loads(path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
                except (OSError, json.JSONDecodeError):
                    payload = {}
            track_entries = payload.get("entries") if isinstance(payload, dict) else []
            if not isinstance(track_entries, list):
                continue
            for entry_index, raw_entry in enumerate(track_entries):
                if not isinstance(raw_entry, dict):
                    continue
                try:
                    start = float(raw_entry.get("start", 0.0) or 0.0)
                    end = float(raw_entry.get("end", start) or start)
                except (TypeError, ValueError):
                    start, end = 0.0, 0.0
                if end < start:
                    end = start
                text = self.video_copywriting_alignment_text_value(raw_entry.get("text"))
                visual = self.video_copywriting_alignment_text_value(raw_entry.get("visual"))
                voice = self.video_copywriting_alignment_text_value(raw_entry.get("voice"))
                narrative = self.video_copywriting_alignment_text_value(raw_entry.get("narrative"))
                org = self.video_copywriting_alignment_text_value(raw_entry.get("org"))
                combined = "\n".join(item for item in (text, visual, voice, narrative, org) if item)
                normalized = self.normalize_video_copywriting_alignment_text(combined)
                if not normalized:
                    continue
                dedupe_key = (round(start, 1), round(end, 1), normalized[:80])
                if track_name == "writing_event_track":
                    dedupe_key = (track_name, round(start, 1), round(end, 1), normalized[:80])
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                entries.append(
                    {
                        "track": track_name,
                        "entry_index": entry_index,
                        "event_id": str(raw_entry.get("event_id") or ""),
                        "event_kind": str(raw_entry.get("event_kind") or raw_entry.get("shot") or ""),
                        "start": round(start, 3),
                        "end": round(end, 3),
                        "start_text": raw_entry.get("start_text") or self.format_video_copywriting_alignment_time(start),
                        "end_text": raw_entry.get("end_text") or self.format_video_copywriting_alignment_time(end),
                        "text": text,
                        "visual": visual,
                        "voice": voice,
                        "narrative": narrative,
                        "confidence": str(raw_entry.get("confidence") or ""),
                        "source_order": len(entries) + 1,
                        "normalized": normalized,
                        "terms": self.build_video_copywriting_alignment_terms(combined),
                    }
                )
        if not entries and str(fallback_evidence_text or "").strip():
            entries = self.build_video_copywriting_plain_text_alignment_entries(
                fallback_evidence_text
            )
            fallback_dir = str(fallback_storage_dir or "").strip()
            if fallback_dir:
                try:
                    evidence_dir = Path(fallback_dir).expanduser()
                except (OSError, RuntimeError, ValueError):
                    evidence_dir = None
        entries.sort(
            key=lambda item: (
                float(item.get("start", 0.0) or 0.0),
                float(item.get("end", 0.0) or 0.0),
                int(item.get("source_order") or item.get("entry_index") or 0),
            )
        )
        return entries, evidence_dir

    def score_video_copywriting_script_evidence_match(self, segment, evidence, previous_start=None):
        segment_terms = segment.get("terms") or set()
        evidence_terms = evidence.get("terms") or set()
        if not segment_terms or not evidence_terms:
            return 0.0, []
        overlap = (2.0 * len(segment_terms & evidence_terms)) / max(len(segment_terms) + len(evidence_terms), 1)
        segment_coverage = len(segment_terms & evidence_terms) / max(len(segment_terms), 1)
        segment_norm = str(segment.get("normalized") or "")[:260]
        evidence_norm = str(evidence.get("normalized") or "")[:360]
        sequence = SequenceMatcher(None, segment_norm, evidence_norm).ratio() if segment_norm and evidence_norm else 0.0
        score = (overlap * 0.68) + (sequence * 0.24)
        reasons = []
        if overlap >= 0.18:
            reasons.append("text_overlap")
        if sequence >= 0.20:
            reasons.append("semantic_sequence")
        voice = str(evidence.get("voice") or "").strip()
        if voice:
            dialogue_lines = [
                self.normalize_video_copywriting_alignment_text(item)
                for item in re.split(r"[/\n\r]+", voice)
                if str(item or "").strip()
            ]
            dialogue_hit = any(item and len(item) >= 4 and item in segment_norm for item in dialogue_lines[:8])
            if dialogue_hit:
                score += 0.22
                reasons.append("dialogue_hit")
        if str(evidence.get("track") or "") == "writing_event_track":
            score += 0.03
        if str(evidence.get("track") or "") == "final_story_track":
            score += 0.06
            reasons.append("final_story_track")
        if str(evidence.get("track") or "") == "story_bucket":
            score += 0.05
            reasons.append("story_bucket")
        if previous_start is not None:
            try:
                start = float(evidence.get("start", 0.0) or 0.0)
                previous = float(previous_start)
                if start + 8.0 >= previous:
                    score += 0.04
                else:
                    score -= min(0.16, (previous - start) / 600.0)
            except (TypeError, ValueError):
                pass
        length_ratio = len(evidence_norm) / max(len(segment_norm), 1)
        if length_ratio < 0.625 and segment_coverage < 0.55:
            score *= segment_coverage / 0.55
            reasons.append("partial_segment_coverage")
        if segment_coverage >= 0.72:
            reasons.append("segment_coverage")
        return max(score, 0.0), reasons

    def is_video_copywriting_alignment_theme_clause(self, text):
        """Return true only for explicit commentary without a concrete event predicate."""

        normalized = self.normalize_video_copywriting_alignment_text(text)
        if not normalized:
            return True
        thematic = bool(
            re.search(
                r"(命运|宿命|救赎|人性|枷锁|牌桌中央|权力的代价|胜利的代价|"
                r"真正的风暴|走向深渊|没有回头路|看见出路|形成闭环|象征|隐喻)",
                normalized,
            )
        )
        concrete = bool(
            re.search(
                r"(宣布|成立|追查|潜入|检查|离开|抵达|进入|躲进|找到|发现|"
                r"留下|摧毁|播报|报道|判断|锁定|要求|抓到|安抚|袭击|开枪|"
                r"杀死|死亡|逃走|交给|拿出|打电话|挂断|告诉|承认|询问|回答)",
                normalized,
            )
        )
        return thematic and not concrete

    def split_video_copywriting_alignment_fact_clauses(self, segment):
        """Split a narrative paragraph into independently retrievable fact queries."""

        text = str(segment.get("text") if isinstance(segment, dict) else segment or "").strip()
        if not text:
            return []
        sentences = [
            item.strip()
            for item in re.split(r"(?<=[。！？!?；;.])", text)
            if item and item.strip()
        ] or [text]
        clauses = []
        attach_to_previous = re.compile(r"^(?:而|但|却|可|也|还|又|并|才|就|所以|因此|因为|如果|由)")
        attach_to_next = re.compile(
            r"(?:说|问|回答|表示|宣布|判断|认为|发现|确认|承认|指出|提醒|警告|"
            r"告诉|要求|报道|播报|解释|补充|答应|命令|决定|注意到|意味着|"
            r"时|之后|以前|之前|以后|之际)$"
        )
        for sentence in sentences:
            fragments = [
                item.strip(" \t\r\n，,")
                for item in re.split(r"(?<=[，,])", sentence)
                if item and item.strip(" \t\r\n，,")
            ] or [sentence]
            current = ""
            for fragment in fragments:
                fragment_norm = self.normalize_video_copywriting_alignment_text(fragment)
                current_norm = self.normalize_video_copywriting_alignment_text(current)
                fragment_predicates = self.build_video_copywriting_alignment_predicate_groups(
                    fragment_norm
                )
                current_predicates = self.build_video_copywriting_alignment_predicate_groups(
                    current_norm
                )
                should_attach = bool(
                    current
                    and (
                        attach_to_previous.search(fragment_norm)
                        or attach_to_next.search(current_norm)
                        or (len(fragment_norm) < 6 and not fragment_predicates)
                        or (len(current_norm) < 6 and not current_predicates)
                    )
                )
                if current and not should_attach:
                    clauses.append(current.strip())
                    current = fragment
                else:
                    current = f"{current}{fragment}" if current else fragment
            if current:
                clauses.append(current.strip())

        result = []
        for clause in clauses:
            normalized = self.normalize_video_copywriting_alignment_text(clause)
            if len(normalized) < 5 or self.is_video_copywriting_alignment_theme_clause(clause):
                continue
            result.append(
                {
                    "index": len(result) + 1,
                    "text": clause,
                    "normalized": normalized,
                    "terms": self.build_video_copywriting_alignment_terms(clause),
                }
            )
        return result

    def video_copywriting_alignment_evidence_identity(self, evidence):
        event_id = str(evidence.get("event_id") or "").strip()
        if event_id:
            return ("event_id", event_id)
        try:
            start = round(float(evidence.get("start", 0.0) or 0.0), 2)
            end = round(float(evidence.get("end", start) or start), 2)
        except (TypeError, ValueError):
            start = end = 0.0
        normalized = str(evidence.get("normalized") or "")
        return ("source", start, end, normalized[:120])

    def split_video_copywriting_alignment_evidence_windows(self, evidence):
        """Create searchable child windows while retaining the auditable parent event."""

        parts = []
        for key in ("text", "visual", "voice", "narrative"):
            value = str(evidence.get(key) or "").strip()
            if value:
                parts.append((key, value))
        if not parts:
            normalized = str(evidence.get("normalized") or "")
            if normalized:
                parts.append(("normalized", normalized))

        units = []
        for field, value in parts:
            chunks = [
                chunk.strip()
                for chunk in re.split(r"(?<=[。！？!?；;])|[\r\n/]+|(?<=[，,])", value)
                if chunk and chunk.strip()
            ] or [value]
            for chunk in chunks:
                normalized = self.normalize_video_copywriting_alignment_text(chunk)
                if len(normalized) >= 2:
                    units.append((field, chunk, normalized))
        if not units:
            return []

        windows = []
        seen = set()
        for index in range(len(units)):
            for size in (1, 2, 3):
                selected = units[index : index + size]
                if len(selected) != size:
                    continue
                text = " ".join(item[1] for item in selected).strip()
                normalized = self.normalize_video_copywriting_alignment_text(text)
                if not normalized or normalized in seen:
                    continue
                seen.add(normalized)
                windows.append(
                    {
                        "window_index": len(windows),
                        "window_unit_start": index,
                        "window_unit_end": index + size - 1,
                        "window_fields": sorted({item[0] for item in selected}),
                        "window_text": text,
                        "normalized": normalized,
                        "terms": self.build_video_copywriting_alignment_terms(text),
                    }
                )
        return windows

    def build_video_copywriting_alignment_entity_terms(self, text):
        value = str(text or "").strip()
        if not value:
            return set()

        # Entity agreement is a strict factual check, so only extract text
        # that has a credible person-name shape.  Treating every CJK run as
        # an entity makes ordinary phrases such as "新闻开始播报" conflict
        # with the evidence even when their action and object are identical.
        entities = set(
            re.findall(
                r"(?<![A-Za-z])[A-Z][A-Za-z'-]{1,}(?:\s+[A-Z][A-Za-z'-]{1,})*",
                value,
            )
        )
        entities.update(
            re.findall(r"[\[\u3010]([\u4e00-\u9fff]{1,8})[\]\u3011]", value)
        )
        chinese_titles = (
            "警官", "警探", "警长", "队长", "局长", "探员", "警员", "警察",
            "先生", "女士", "夫人", "医生", "律师", "记者", "检察官", "法官",
        )
        title_pattern = "|".join(map(re.escape, chinese_titles))
        entities.update(
            re.findall(
                rf"[\u4e00-\u9fff]{{1,6}}(?:{title_pattern})",
                value,
            )
        )
        entities.update(
            re.findall(
                r"(?:死者|受害者|嫌疑人|名字是|姓名是|名为|叫作|叫做|就是)"
                r"([\u4e00-\u9fff]{2,8}(?:·[\u4e00-\u9fff]{1,8})?)",
                value,
            )
        )

        action_pattern = (
            r"收到|发现|决定|联系|告诉|承认|询问|回答|提醒|警告|要求|判断|"
            r"锁定|确认|宣布|下令|带领|带着|找到|开枪|杀死|逃走|进入|潜入|"
            r"离开|交给|拿出|打电话|挂断|答应|拒绝|袭击|摧毁|安抚"
        )
        leading_name = re.match(
            rf"^([\u4e00-\u9fff]{{2,8}}?)(?=(?:却|则|也|又|已经|终于|随后|"
            rf"立刻|马上|亲自|开始|没有|并)?(?:{action_pattern}))",
            value,
        )
        if leading_name:
            entities.add(leading_name.group(1))

        generic = {
            "有人", "他们", "她们", "男人", "女人", "警方", "警察", "杀手",
            "新闻", "现场", "手下", "同事", "对方", "自己", "迈阿密", "仓库",
            "商店", "车辆", "武器", "人物", "目标", "孩子", "家人", "儿子",
            "一边", "杀手们", "新闻警察", "我已经", "我也不必", "按照片",
            "and", "with", "from", "into", "before", "after", "later", "back",
        }
        non_name_markers = (
            "方式", "表面", "平静", "残忍", "激动", "情绪", "完成", "开始",
            "已经", "终于", "随后", "马上", "亲自", "没有", "一边", "警方",
            "新闻", "杀手", "有人", "他们", "她们", "我们", "自己", "这里",
        )
        result = set()
        for item in entities:
            normalized = self.normalize_video_copywriting_alignment_text(item)
            if not normalized or normalized in generic:
                continue
            if any(marker in normalized for marker in non_name_markers):
                continue
            if re.search(r"[的了在把被从向和与而但却后前时里上下这那有没她他它]", normalized):
                continue
            result.add(normalized)
        return result

    def build_video_copywriting_alignment_entity_lexicon(self, evidence_entries):
        lexicon = set()
        for evidence in evidence_entries or []:
            if not isinstance(evidence, dict):
                continue
            values = [
                str(evidence.get(key) or "")
                for key in ("text", "visual", "voice", "narrative")
            ]
            for value in values:
                lexicon.update(self.build_video_copywriting_alignment_entity_terms(value))
                for item in re.findall(r"[\[\u3010]([\u4e00-\u9fff]{1,8})[\]\u3011]", value):
                    normalized = self.normalize_video_copywriting_alignment_text(item)
                    if 1 < len(normalized) <= 12:
                        lexicon.add(normalized)
                for item in re.findall(
                    r"(?:我叫|她叫|他叫|名字是|姓名是|名为|我是)"
                    r"([\u4e00-\u9fff]{2,12}(?:·[\u4e00-\u9fff]{1,8})?)",
                    value,
                ):
                    normalized = self.normalize_video_copywriting_alignment_text(item)
                    if normalized:
                        lexicon.add(normalized)
        return lexicon

    def find_video_copywriting_alignment_known_entities(self, text, entity_lexicon):
        normalized = self.normalize_video_copywriting_alignment_text(text)
        if not normalized:
            return set()
        return {
            entity
            for entity in entity_lexicon or set()
            if len(entity) >= 2 and entity in normalized
        }

    def build_video_copywriting_alignment_object_terms(self, text):
        normalized = self.normalize_video_copywriting_alignment_text(text)
        vocabulary = (
            "商店", "仓库", "尸体", "车辆", "武器", "猎枪", "机关枪", "手枪",
            "特别行动小组", "联邦探员", "安全屋", "货物", "地盘", "父亲", "儿子",
            "孩子", "电话", "照片", "机场", "包裹", "铭文", "毒品", "文身",
            "线人", "酒店", "家庭", "秘密", "怀孕", "可卡因", "警戒线", "生意",
            "监控", "短信", "线索", "工作", "标志", "目标", "货", "父亲", "牢",
            "天堂", "头颅", "杀手", "表弟", "卖家", "集团", "行动小组", "探员",
            "warehouse", "shipment", "children", "ledger", "police", "family",
            "phone", "home", "store", "vehicle", "weapon", "airport", "package",
        )
        terms = {item for item in vocabulary if item in normalized}
        aliases = {
            "place_store": r"商店|商场|店铺|store|shop|mall",
            "place_warehouse": r"仓库|货仓|warehouse",
            "place_house": r"安全屋|避难所|那栋房子|这栋房子|院子|house|home",
            "place_airport": r"机场|航班|airport",
            "person_child": r"儿子|孩子|表弟|表兄弟|children|son|child|cousin",
            "vehicle": r"车辆|汽车|警车|车是|车被|vehicle|car",
            "weapon": r"武器|猎枪|机关枪|手枪|大刀|刺刀|weapon|gun|rifle|knife",
            "goods": r"货物|货还|抢货|抢.{0,8}的货|生意和.{0,4}货|shipment|goods|cocaine",
            "phone": r"电话|听筒|phone|call",
            "photo": r"照片|photo|picture",
            "package": r"包裹|礼物|铭文|package|gift|inscription",
            "pregnancy": r"怀孕|一直吐|孩子|pregnan",
            "migrant": r"马列尔偷渡者|古巴难民|古巴人|偷渡者|migrant|refugee",
            "police_case": r"案件|旧案|线索|监控|警戒线|审问|警方|警察|case|clue|police",
            "territory": r"地盘|迈阿密市场|territory|market",
            "victim": r"尸体|死者|受害者|头颅|victim|corpse|body",
        }
        for name, pattern in aliases.items():
            if re.search(pattern, normalized):
                terms.add(name)
        return terms

    def score_video_copywriting_alignment_lexical_retrieval(self, clause, window):
        clause_terms = clause.get("terms") or set()
        window_terms = window.get("terms") or set()
        shared = clause_terms & window_terms
        if not shared:
            return 0.0
        query_tf = len(shared) / max(len(clause_terms), 1)
        window_tf = len(shared) / max(len(window_terms), 1)
        saturation = (len(shared) * 2.2) / (len(shared) + 1.2)
        length_norm = 1.0 / (1.0 + 0.18 * math.log1p(max(len(window_terms) - len(clause_terms), 0)))
        return ((query_tf * 0.62) + (window_tf * 0.28) + (saturation * 0.10)) * length_norm

    def build_video_copywriting_alignment_window_evidence(self, evidence, window):
        child = dict(evidence)
        child["normalized"] = window.get("normalized", "")
        child["terms"] = window.get("terms") or set()
        child["alignment_window_text"] = window.get("window_text", "")
        child["alignment_window_index"] = window.get("window_index")
        child["alignment_window_unit_start"] = window.get("window_unit_start")
        child["alignment_window_unit_end"] = window.get("window_unit_end")
        child["alignment_window_fields"] = window.get("window_fields", [])
        return child

    def build_video_copywriting_alignment_predicate_groups(self, text):
        normalized = self.normalize_video_copywriting_alignment_text(text)
        groups = set()
        patterns = {
            "announce": r"宣布|公布|成立|组建|announc|establish|form|creat",
            "enter": r"潜入|进入|闯入|走进|冲进|enter|breakinto|sneakinto|moveinto",
            "inspect": r"检查|查看|勘查|搜查|搜索|查(?:看|找|学校|监控|案|证)|核对|追查|check|inspect|investigat|search|verify",
            "leave": r"离开|撤离|逃离|迅速走|转身走|leave|left|depart|withdraw|flee|escape",
            "attack": r"袭击|开枪|射击|杀死|杀害|砍下|刺杀|attack|shoot|shot|kill|stab|strike",
            "destroy": r"摧毁|烧毁|烧成|爆炸|炸毁|火光|损坏|destroy|burn|burnt|explode|damage",
            "report": r"新闻|播报|报道|主播|记者|news|report|broadcast",
            "find": r"找到|发现|缴获|搜出|遗弃|留下|锁定|认出|find|found|discover|recover|seize|locat",
            "judge": r"判断|认为|分析|推断|宣告|意味着|不是单纯|judge|infer|conclud|determin|declar|mean",
            "identify": r"确认身份|锁定死者|死者.{0,12}(?:叫|是|名为)|赫尔曼帕尼索|identify|victimname|deadbody",
            "require": r"要求|必须|务必|一定要|抓到人|requir|must|demand|arrest|catch",
            "reassure": r"安抚|平息恐慌|稳定人心|安定人心|reassur|calm",
            "call": r"打出电话|打电话|接电话|挂断|致电|通话|电话.{0,6}响|铃声响|call|phone|hangup|ring",
            "say": r"说|告诉|承认|回答|询问|解释|提醒|警告|命令|答应|劝|调侃|怒斥|补充|said|tell|told|admit|ask|answer|explain|warn|order|promis",
            "confess": r"坦白|供认|认罪|confess",
            "grant": r"授予|赦免|grant|pardon",
            "hide": r"躲进|藏起|隐藏|hide|hides|hid|hidden",
            "follow": r"跟随|尾随|follow",
            "handover": r"交给|移交|递给|handsover|handover|deliver",
            "move": r"带着.{0,20}(?:躲进|搬进|来到|抵达)|上门|带队|开车|上路|逃命|来到|抵达|drive|drives|drove|bring|take",
            "message_receive": r"(?:收到|发现).{0,8}(?:短信|消息)|receiv.{0,24}(?:message|text)|(?:find|found).{0,24}(?:message|text)",
            "reveal": r"真相.{0,6}(?:揭开|揭晓)|揭开真相|truth.{0,12}reveal|reveal.{0,12}truth",
            "confirm": r"确认|证实|confirm",
            "escalate": r"升级|恶化|激化|escalat",
            "save": r"救下|救出|救援|save|rescu",
            "identity": r"当成|视为|名为|名字是|姓名是|叫做|叫作|就是|我是|她是|他是|是个|成为|成了|归.{0,8}(?:管|所有)|identity|named|knownas",
            "exist_state": r"怀孕|坐牢|不舒服|隐瞒|瞒着|保守秘密|被抢走|进了牢|pregnan|imprison|conceal|secret",
            "provide": r"给了|给出|提供|分发|照顾|收留|交由|由.{0,8}操盘|provid|distribut|carefor|employ",
            "work": r"为.{0,8}工作|提供.{0,6}工作|人生目标|workfor|employ",
            "meet": r"来见|找到.{0,12}(?:格丽塞尔达|拉法|利维|警官|探员)|会面|meet|visit",
            "receive": r"收到|接到|拿到|receive|get.{0,8}(?:package|call|message)",
            "loss_death": r"死了|已死|而死|死亡|再也见不到|被砍下头|lose|died|dead|death",
            "revenge": r"报仇|血债|付出代价|revenge|avenge|paytheprice",
            "recruit": r"召集|招揽|收编|跟着她|新军队|recruit|gather",
            "distribute": r"分发|发放|佩戴.{0,8}标志|distribut|handout",
            "compare": r"同病相怜|当成外人|被当成|跟.{0,12}一样|视为|compare|treatedas",
            "respect": r"拿到尊重|受到尊重|受人尊重|尊敬|respect",
            "strength": r"变强|强大|力量|strong|power",
            "steal": r"抢走|抢回|抢货|抢.{0,12}的货|劫走|夺回|steal|rob|seize",
            "war": r"开战|战争|一网打尽|war|wipeout",
            "negotiate": r"谈判|谈条件|低头|negotiate|bargain",
            "know": r"知道|消息来源|有来源|看穿|意识到|明白|know|source|realiz",
            "connect": r"串在一起|联系起来|同一个人主使|主使|connect|link",
            "interrogate": r"审问|盘问|interrogat|question",
            "return": r"归还|还给|拿回属于|return|giveback",
            "accept": r"接受.{0,12}(?:建议|条件)|同意|accept|agree",
            "look": r"去看|看了|查看.{0,8}(?:礼物|铭文)|lookat|read",
            "control": r"拿下.{0,8}(?:迈阿密|市场)|龙头|操盘|经.{0,8}的手|control|takeover|run",
            "sell": r"卖家|在这里卖|贩毒集团|sell|dealer|cartel",
            "embrace": r"拥抱|抱住|embrac|hug",
            "own": r"拥有|属于|归我|own|belong",
            "prevent": r"不会再发生|不再发生|防止.{0,12}发生|prevent|happenagain",
            "beg": r"跪地求饶|求饶|beg|plead",
            "torture": r"折磨|用.{0,12}方式还回去|tortur",
            "mobilize": r"动员|为了.{0,8}(?:表弟|家人).{0,6}行动|mobiliz|actfor",
            "police_secure": r"拉起警戒线|封锁现场|警车.{0,8}现场|cordon|policeline",
            "reside": r"住几天|暂住|待在这里|躲进.{0,8}(?:房子|安全屋)|避难|stay|shelter",
            "solve": r"解决一些事|处理.{0,12}(?:事情|泄密|问题)|solve|handle",
            "migrate": r"从古巴.{0,8}(?:来|过来)|坐着.{0,8}船|马列尔偷渡者|migrat|refugee",
            "label": r"称为|这样叫|叫他们|叫作|叫做|called|label",
            "target": r"确认目标|锁定.{0,8}(?:目标|帕波)|按照片|寻找目标|target",
            "oppose": r"不赞成|反对|不打算给|不给.{0,6}货|disagree|oppose|refus",
            "survive": r"没有杀死|没杀死|活下来|幸存|surviv",
            "threaten": r"威胁|亲手解决|亲手杀|不杀.{0,8}就|threat|personallykill",
            "help": r"可以帮|帮忙|帮助|help|assist",
            "tattoo": r"文身|纹身|tattoo",
            "thank": r"感谢|道谢|谢谢|thank",
            "ask": r"问|询问|能不能|是谁|ask|question",
            "wait": r"等.{0,8}出门|等待|wait",
            "escape_need": r"不必再逃命|不用逃命|逃命|runforlife",
            "disclose": r"泄密|说出去|告诉.{0,8}(?:达里奥|他)|disclos|leak",
            "concern": r"担心|不放心|concern|worr",
            "offer": r"提出条件|有个提议|开出条件|offer|proposal",
            "cycle": r"时间和循环|历史的巨轮|打破.{0,8}循环|cycle",
            "excess": r"太过分|过头|excess|toofar",
            "admire": r"欣赏|敬佩|刮目相看|勤奋和聪明|铁石心肠|admir",
        }
        for name, pattern in patterns.items():
            if re.search(pattern, normalized):
                groups.add(name)
        return groups

    def is_video_copywriting_alignment_strict_clause_match(self, clause, evidence, score):
        """Require concrete lexical support before a clause can contribute to aggregation."""

        if float(score or 0.0) < 0.12:
            return False
        clause_terms = clause.get("terms") or set()
        evidence_terms = evidence.get("terms") or set()
        shared_terms = clause_terms & evidence_terms
        clause_coverage = len(shared_terms) / max(len(clause_terms), 1)
        clause_norm = str(clause.get("normalized") or "")[:180]
        evidence_norm = str(evidence.get("normalized") or "")[:500]
        if not clause_norm or not evidence_norm:
            return False
        longest_match = SequenceMatcher(None, clause_norm, evidence_norm).find_longest_match().size
        clause_predicates = self.build_video_copywriting_alignment_predicate_groups(clause_norm)
        evidence_predicates = self.build_video_copywriting_alignment_predicate_groups(evidence_norm)
        if not clause_predicates:
            return False
        if clause_predicates and not (clause_predicates & evidence_predicates):
            return False
        substantive_predicates = clause_predicates - {"say", "ask"}
        if substantive_predicates and not (substantive_predicates & evidence_predicates):
            return False
        clause_entities = self.build_video_copywriting_alignment_entity_terms(
            clause.get("text") or clause_norm
        )
        evidence_entities = self.build_video_copywriting_alignment_entity_terms(
            evidence.get("alignment_window_text") or evidence_norm
        )
        if isinstance(clause.get("alignment_entity_terms"), set):
            clause_entities = clause.get("alignment_entity_terms")
        if isinstance(evidence.get("alignment_entity_terms"), set):
            evidence_entities = evidence.get("alignment_entity_terms")
        if clause_entities and evidence_entities and not (clause_entities & evidence_entities):
            return False

        clause_modality = self.build_video_copywriting_alignment_fact_modality(clause_norm)
        evidence_modality = self.build_video_copywriting_alignment_fact_modality(evidence_norm)
        if (
            "hypothetical" in evidence_modality
            and "hypothetical" not in clause_modality
            and "question" not in clause_modality
        ):
            return False
        clause_objects = self.build_video_copywriting_alignment_object_terms(
            clause.get("text") or clause_norm
        )
        evidence_objects = self.build_video_copywriting_alignment_object_terms(
            evidence.get("alignment_window_text") or evidence_norm
        )
        shared_objects = clause_objects & evidence_objects
        if clause_objects and evidence_objects and not shared_objects:
            return False
        canonical_object_names = {
            "place_store", "place_warehouse", "place_house", "place_airport",
            "person_child", "vehicle", "weapon", "goods", "phone", "photo",
            "package", "pregnancy", "migrant", "police_case", "territory", "victim",
        }
        clause_canonical_objects = clause_objects & canonical_object_names
        evidence_canonical_objects = evidence_objects & canonical_object_names
        if (
            len(clause_canonical_objects) >= 2
            and not clause_canonical_objects.issubset(evidence_canonical_objects)
        ):
            return False
        is_chinese = bool(re.search(r"[\u4e00-\u9fff]", clause_norm))
        if is_chinese:
            return (
                (len(shared_terms) >= 2 or len(shared_objects) >= 2)
                and longest_match >= 2
            )
        return len(shared_terms) >= 4 and clause_coverage >= 0.18 and longest_match >= 4

    def build_video_copywriting_alignment_fact_modality(self, text):
        normalized = self.normalize_video_copywriting_alignment_text(text)
        modality = set()
        if re.search(r"如果|只要|一旦|打算|计划|准备|希望|将会|就会|不把|休想|if|would|will|plan", normalized):
            modality.add("hypothetical")
        if re.search(r"[?？]|吗|能不能|是否|是谁|为什么|怎么会|who|why|whether", str(text or ""), re.I):
            modality.add("question")
        return modality

    def score_video_copywriting_alignment_fact_clause_match(self, clause, evidence):
        score, reasons = self.score_video_copywriting_script_evidence_match(
            clause,
            evidence,
            previous_start=None,
        )
        clause_terms = clause.get("terms") or set()
        evidence_terms = evidence.get("terms") or set()
        clause_coverage = len(clause_terms & evidence_terms) / max(len(clause_terms), 1)
        clause_norm = str(clause.get("normalized") or "")
        evidence_norm = str(evidence.get("normalized") or "")
        sequence = (
            SequenceMatcher(None, clause_norm[:220], evidence_norm[:520]).ratio()
            if clause_norm and evidence_norm
            else 0.0
        )
        predicate_groups = (
            self.build_video_copywriting_alignment_predicate_groups(clause_norm)
            & self.build_video_copywriting_alignment_predicate_groups(evidence_norm)
        )
        fact_score = max(float(score), (clause_coverage * 0.64) + (sequence * 0.36))
        if clause_coverage >= 0.72:
            fact_score = max(fact_score, 0.36 + (0.12 * min(sequence, 1.0)))
        elif clause_coverage >= 0.48 and sequence >= 0.36:
            fact_score = max(fact_score, 0.22 + (0.10 * min(sequence, 1.0)))
        if (
            str(evidence.get("confidence") or "") == "source_locked"
            and predicate_groups
            and clause_coverage >= 0.42
        ):
            fact_score = max(fact_score, 0.22 + (0.12 * min(clause_coverage, 1.0)))
        clause_objects = self.build_video_copywriting_alignment_object_terms(
            clause.get("text") or clause_norm
        )
        evidence_objects = self.build_video_copywriting_alignment_object_terms(
            evidence.get("alignment_window_text") or evidence_norm
        )
        shared_objects = clause_objects & evidence_objects
        if predicate_groups and (
            (shared_objects and len(clause_terms & evidence_terms) >= 2)
            or len(shared_objects) >= 2
        ):
            object_coverage = len(shared_objects) / max(len(clause_objects), 1)
            fact_score = max(
                fact_score,
                0.22 + (0.08 * min(max(object_coverage, sequence), 1.0)),
            )
            reasons = [*reasons, "predicate_object_consistency"]
        if predicate_groups:
            reasons = [*reasons, "predicate_hit"]
        return fact_score, sorted(set(reasons or []))

    def build_video_copywriting_fact_clause_evidence_chain(
        self,
        segment,
        evidence_entries,
        *,
        candidate_limit=10,
    ):
        """Retrieve per fact clause, then aggregate the supporting source events."""

        clauses = self.split_video_copywriting_alignment_fact_clauses(segment)
        if not clauses:
            return [], 0.0, [], {
                "fact_clause_count": 0,
                "matched_fact_clause_count": 0,
                "evidence_anchor_count": 0,
                "fact_clause_coverage": 0.0,
            }

        entity_lexicon = self.build_video_copywriting_alignment_entity_lexicon(
            evidence_entries
        )
        for clause in clauses:
            clause["alignment_entity_terms"] = (
                self.find_video_copywriting_alignment_known_entities(
                    clause.get("text") or "",
                    entity_lexicon,
                )
            )

        evidence_windows = []
        for evidence in evidence_entries:
            for window in self.split_video_copywriting_alignment_evidence_windows(evidence):
                child = self.build_video_copywriting_alignment_window_evidence(evidence, window)
                child["alignment_entity_terms"] = (
                    self.find_video_copywriting_alignment_known_entities(
                        child.get("alignment_window_text") or "",
                        entity_lexicon,
                    )
                )
                evidence_windows.append(child)

        clause_candidates = []
        for clause in clauses:
            best_by_evidence = {}
            retrieved_by_evidence = {}
            for evidence in evidence_windows:
                retrieval_score = self.score_video_copywriting_alignment_lexical_retrieval(
                    clause,
                    evidence,
                )
                if retrieval_score <= 0:
                    continue
                key = self.video_copywriting_alignment_evidence_identity(evidence)
                parent_windows = retrieved_by_evidence.setdefault(key, [])
                parent_windows.append((retrieval_score, evidence))
                parent_windows.sort(key=lambda item: item[0], reverse=True)
                del parent_windows[3:]

            retrieved_parents = sorted(
                retrieved_by_evidence.items(),
                key=lambda item: item[1][0][0],
                reverse=True,
            )[: max(int(candidate_limit or 1) * 16, 128)]
            for key, parent_windows in retrieved_parents:
                for retrieval_score, evidence in parent_windows:
                    score, reasons = self.score_video_copywriting_alignment_fact_clause_match(
                        clause,
                        evidence,
                    )
                    if not self.is_video_copywriting_alignment_strict_clause_match(
                        clause,
                        evidence,
                        score,
                    ):
                        continue
                    candidate = {
                        "clause": clause,
                        "score": float(score),
                        "retrieval_score": float(retrieval_score),
                        "reasons": sorted(set([*(reasons or []), "lexical_window_retrieval"])),
                        "evidence": evidence,
                        "evidence_key": key,
                    }
                    previous = best_by_evidence.get(key)
                    if previous is None or candidate["score"] > previous["score"]:
                        best_by_evidence[key] = candidate
            ranked = sorted(
                best_by_evidence.values(),
                key=lambda item: (
                    item["score"],
                    item.get("retrieval_score", 0.0),
                    -float(item["evidence"].get("start", 0.0) or 0.0),
                ),
                reverse=True,
            )[: max(int(candidate_limit or 1), 1)]
            clause_candidates.append((clause, ranked))

        states = [{"matches": [], "score": 0.0, "last_start": None, "last_source_order": None}]
        for _clause, candidates in clause_candidates:
            expanded = []
            for state in states:
                expanded.append(dict(state))
                for candidate in candidates:
                    evidence = candidate["evidence"]
                    try:
                        start = float(evidence.get("start", 0.0) or 0.0)
                    except (TypeError, ValueError):
                        start = 0.0
                    try:
                        source_order = int(evidence.get("source_order") or 0)
                    except (TypeError, ValueError):
                        source_order = 0
                    has_timeline = str(evidence.get("event_kind") or "") != "plain_text_source_order"
                    if has_timeline and state["last_start"] is not None and start + 2.0 < state["last_start"]:
                        continue
                    if (
                        not has_timeline
                        and source_order
                        and state["last_source_order"] is not None
                        and source_order < state["last_source_order"]
                    ):
                        continue
                    expanded.append(
                        {
                            "matches": [*state["matches"], candidate],
                            "score": state["score"] + candidate["score"],
                            "last_start": start if has_timeline else state["last_start"],
                            "last_source_order": (
                                source_order if not has_timeline and source_order else state["last_source_order"]
                            ),
                        }
                    )
            states = sorted(
                expanded,
                key=lambda item: (len(item["matches"]), item["score"]),
                reverse=True,
            )[:512]

        best_state = states[0] if states else {"matches": [], "score": 0.0}
        clause_matches = best_state.get("matches") or []
        if not clause_matches:
            return [], 0.0, [], {
                "fact_clause_count": len(clauses),
                "matched_fact_clause_count": 0,
                "evidence_anchor_count": 0,
                "fact_clause_coverage": 0.0,
                "unmatched_fact_clauses": [
                    {"index": int(clause.get("index", 0) or 0), "text": clause.get("text", "")}
                    for clause in clauses
                ],
            }

        anchors = []
        anchors_by_key = {}
        for candidate in clause_matches:
            key = candidate["evidence_key"]
            anchor = anchors_by_key.get(key)
            clause_audit = {
                "index": int(candidate["clause"].get("index", 0) or 0),
                "text": candidate["clause"].get("text", ""),
                "score": round(candidate["score"], 4),
                "match_reason": candidate["reasons"],
            }
            if anchor is None:
                anchor = dict(candidate)
                anchor["fact_clauses"] = [clause_audit]
                anchors_by_key[key] = anchor
                anchors.append(anchor)
            else:
                anchor["fact_clauses"].append(clause_audit)
                if candidate["score"] > anchor["score"]:
                    anchor["score"] = candidate["score"]
                    anchor["reasons"] = candidate["reasons"]

        matched_indexes = {
            int(item["clause"].get("index", 0) or 0)
            for item in clause_matches
        }
        matched_quality = sum(item["score"] for item in clause_matches) / max(
            len(clause_matches),
            1,
        )
        fact_clause_coverage = len(clause_matches) / max(len(clauses), 1)
        # Confidence describes the quality of the facts that were actually
        # anchored. Coverage remains a separate audit dimension so commentary
        # or an unsupported clause cannot dilute a valid factual anchor, while
        # it is still visible in unmatched_fact_clauses.
        aggregate_score = matched_quality
        audit = {
            "fact_clause_count": len(clauses),
            "matched_fact_clause_count": len(clause_matches),
            "evidence_anchor_count": len(anchors),
            "fact_clause_coverage": round(fact_clause_coverage, 4),
            "matched_fact_quality": round(matched_quality, 4),
            "unmatched_fact_clauses": [
                {"index": int(clause.get("index", 0) or 0), "text": clause.get("text", "")}
                for clause in clauses
                if int(clause.get("index", 0) or 0) not in matched_indexes
            ],
        }
        reasons = ["fact_clause_retrieval"]
        if len(anchors) > 1:
            reasons.extend(["multi_evidence_aggregation", "complementary_evidence"])
        return anchors, aggregate_score, reasons, audit

    def select_video_copywriting_script_evidence_matches(self, segment, evidence_entries, previous_start=None, limit=2):
        del previous_start
        anchors, aggregate_score, aggregate_reasons, clause_audit = (
            self.build_video_copywriting_fact_clause_evidence_chain(
                segment,
                evidence_entries,
                candidate_limit=max(int(limit or 1) * 5, 10),
            )
        )
        if not anchors:
            return []

        matches = []
        for index, anchor in enumerate(anchors):
            evidence = anchor["evidence"]
            reasons = aggregate_reasons if index == 0 else [
                *anchor.get("reasons", []),
                "fact_clause_retrieval",
            ]
            matches.append(
                {
                    "score": round(
                        float(aggregate_score if index == 0 else anchor.get("score", 0.0)),
                        4,
                    ),
                    "match_reason": sorted(set(reasons or [])),
                    "track": evidence.get("track"),
                    "entry_index": evidence.get("entry_index"),
                    "event_id": evidence.get("event_id"),
                    "event_kind": evidence.get("event_kind"),
                    "start": evidence.get("start"),
                    "end": evidence.get("end"),
                    "start_text": evidence.get("start_text"),
                    "end_text": evidence.get("end_text"),
                    "text": evidence.get("text"),
                    "visual": evidence.get("visual"),
                    "voice": evidence.get("voice"),
                    "narrative": evidence.get("narrative"),
                    "confidence": evidence.get("confidence"),
                    "fact_clauses": anchor.get("fact_clauses", []),
                    "alignment_window_text": evidence.get("alignment_window_text", ""),
                    "alignment_window_index": evidence.get("alignment_window_index"),
                    "alignment_window_unit_start": evidence.get("alignment_window_unit_start"),
                    "alignment_window_unit_end": evidence.get("alignment_window_unit_end"),
                    "alignment_window_fields": evidence.get("alignment_window_fields", []),
                }
            )

        chain_starts = [float(item["evidence"].get("start", 0.0) or 0.0) for item in anchors]
        chain_ends = [
            float(
                item["evidence"].get("end", item["evidence"].get("start", 0.0))
                or 0.0
            )
            for item in anchors
        ]
        matches[0]["chain_start"] = min(chain_starts)
        matches[0]["chain_end"] = max(chain_ends)
        matches[0]["chain_start_text"] = self.format_video_copywriting_alignment_time(
            min(chain_starts)
        )
        matches[0]["chain_end_text"] = self.format_video_copywriting_alignment_time(
            max(chain_ends)
        )
        matches[0]["fact_clause_audit"] = clause_audit
        return matches

    def build_video_copywriting_script_evidence_alignment(self, script, chat_context=None):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        project_evidence_path = str(
            chat_context.get("project_evidence_path")
            or getattr(self, "video_copywriting_project_evidence_path", "")
            or ""
        ).strip()
        fallback_evidence_text = str(
            chat_context.get("recognized_text")
            or chat_context.get("writing_evidence_reference")
            or chat_context.get("video_content_reference")
            or ""
        ).strip()
        evidence_entries, evidence_dir = self.load_video_copywriting_script_alignment_entries(
            project_evidence_path,
            fallback_evidence_text=fallback_evidence_text,
            fallback_storage_dir=chat_context.get("long_form_checkpoint_root") or "",
        )
        script_segments = self.split_video_copywriting_script_alignment_segments(script)
        script_hash = hashlib.sha1(
            self.strip_video_copywriting_script_for_evidence_alignment(script).encode("utf-8", errors="ignore")
        ).hexdigest()[:16]
        payload = {
            "version": SCRIPT_EVIDENCE_ALIGNMENT_VERSION,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "script_hash": script_hash,
            "project_evidence_path": str(project_evidence_path or ""),
            "evidence_dir": str(evidence_dir or ""),
            "video": {
                "path": str(chat_context.get("video_path") or getattr(getattr(self, "video_copywriting_video_path", None), "get", lambda: "")() or ""),
                "name": Path(str(chat_context.get("video_path") or "")).name if str(chat_context.get("video_path") or "").strip() else "",
            },
            "summary": {
                "ok": False,
                "script_segment_count": len(script_segments),
                "evidence_entry_count": len(evidence_entries),
                "aligned_segment_count": 0,
                "weak_segment_count": 0,
                "confidence_counts": {"high": 0, "medium": 0, "low": 0, "unmatched": 0},
                "coverage_ratio": 0.0,
                # This report is a local lexical trace for editors.  It has
                # no semantic understanding of a model paraphrase, so it
                # must never label a customer draft as needing review.
                "local_alignment_only": True,
                "needs_manual_review": False,
            },
            "segments": [],
        }
        if not script_segments or not evidence_entries:
            payload["summary"]["reason"] = "script_empty_or_evidence_track_empty"
            return payload

        previous_start = None
        aligned = 0
        weak = 0
        starts = []
        ends = []
        confidence_counts = {"high": 0, "medium": 0, "low": 0, "unmatched": 0}
        for segment in script_segments:
            if self.is_video_copywriting_alignment_timeline_reset_segment(segment.get("text", "")):
                previous_start = None
            matches = self.select_video_copywriting_script_evidence_matches(
                segment,
                evidence_entries,
                previous_start=previous_start,
                limit=2,
            )
            best = matches[0] if matches else {}
            score = float(best.get("score", 0.0) or 0.0)
            if score >= 0.36:
                confidence = "high"
            elif score >= 0.22:
                confidence = "medium"
            elif score >= 0.12:
                confidence = "low"
            else:
                confidence = "unmatched"
            confidence_counts[confidence] = confidence_counts.get(confidence, 0) + 1
            if confidence in {"high", "medium"}:
                aligned += 1
                try:
                    match_start = float(best.get("chain_start", best.get("start", 0.0)) or 0.0)
                    match_end = float(
                        best.get("chain_end", best.get("end", best.get("start", 0.0))) or 0.0
                    )
                    previous_start = match_end
                    starts.append(match_start)
                    ends.append(match_end)
                except (TypeError, ValueError):
                    pass
            else:
                weak += 1
            payload["segments"].append(
                {
                    "index": int(segment.get("index", 0) or 0),
                    "script_text": segment.get("text", ""),
                    "confidence": confidence,
                    "score": round(score, 4),
                    "start": best.get("chain_start", best.get("start")),
                    "end": best.get("chain_end", best.get("end")),
                    "start_text": best.get("chain_start_text", best.get("start_text")),
                    "end_text": best.get("chain_end_text", best.get("end_text")),
                    "match_reason": best.get("match_reason", []),
                    "fact_clause_audit": best.get("fact_clause_audit", {}),
                    "evidence": matches,
                }
            )

        payload["summary"].update(
            {
                "ok": True,
                "aligned_segment_count": aligned,
                "weak_segment_count": weak,
                "confidence_counts": confidence_counts,
                "coverage_ratio": round(aligned / max(len(script_segments), 1), 4),
                "needs_manual_review": False,
            }
        )
        if starts and ends:
            payload["summary"]["evidence_start"] = round(min(starts), 3)
            payload["summary"]["evidence_end"] = round(max(ends), 3)
            payload["summary"]["evidence_start_text"] = self.format_video_copywriting_alignment_time(min(starts))
            payload["summary"]["evidence_end_text"] = self.format_video_copywriting_alignment_time(max(ends))
        return payload

    def format_video_copywriting_script_evidence_alignment_text(self, alignment):
        alignment = alignment if isinstance(alignment, dict) else {}
        summary = alignment.get("summary") if isinstance(alignment.get("summary"), dict) else {}
        lines = [
            "Script Evidence Alignment",
            f"version: {alignment.get('version') or SCRIPT_EVIDENCE_ALIGNMENT_VERSION}",
            (
                "coverage: "
                f"{summary.get('aligned_segment_count', 0)}/{summary.get('script_segment_count', 0)} segments; "
                f"weak {summary.get('weak_segment_count', 0)}; "
                f"evidence entries {summary.get('evidence_entry_count', 0)}"
            ),
        ]
        counts = summary.get("confidence_counts") if isinstance(summary.get("confidence_counts"), dict) else {}
        if counts:
            lines.append(
                "confidence: "
                f"high {counts.get('high', 0)}, medium {counts.get('medium', 0)}, "
                f"low {counts.get('low', 0)}, unmatched {counts.get('unmatched', 0)}"
            )
        if summary.get("local_alignment_only"):
            lines.append("note: lexical source trace only; it does not judge plot order, character relations, or ending")
        if summary.get("evidence_start_text") and summary.get("evidence_end_text"):
            lines.append(f"evidence range: {summary.get('evidence_start_text')} - {summary.get('evidence_end_text')}")
        reason = str(summary.get("reason") or "").strip()
        if reason:
            lines.append(f"status: {reason}")
        lines.append("")
        for segment in alignment.get("segments") or []:
            if not isinstance(segment, dict):
                continue
            title_time = ""
            if segment.get("start_text") or segment.get("end_text"):
                title_time = f" {segment.get('start_text') or '--'} - {segment.get('end_text') or '--'}"
            lines.append(
                f"[{int(segment.get('index', 0) or 0):02d}]{title_time} "
                f"{segment.get('confidence') or 'unmatched'} score={segment.get('score', 0)}"
            )
            lines.append("script: " + str(segment.get("script_text") or "").strip())
            for evidence in segment.get("evidence") or []:
                if not isinstance(evidence, dict):
                    continue
                source = f"{evidence.get('track') or 'track'}#{evidence.get('entry_index')}"
                evidence_text = str(
                    evidence.get("alignment_window_text")
                    or evidence.get("text")
                    or evidence.get("visual")
                    or evidence.get("voice")
                    or evidence.get("narrative")
                    or ""
                ).strip()
                lines.append(
                    f"evidence: {source} {evidence.get('start_text') or '--'} - {evidence.get('end_text') or '--'} "
                    + evidence_text[:260]
                )
            lines.append("")
        return "\n".join(lines).strip() + "\n"

    def save_video_copywriting_script_evidence_alignment(self, alignment, project_evidence_path=""):
        resolver = getattr(self, "resolve_video_copywriting_project_evidence_dir", None)
        evidence_dir = resolver(project_evidence_path) if callable(resolver) else None
        if not evidence_dir:
            evidence_dir = alignment.get("evidence_dir") if isinstance(alignment, dict) else ""
        if not evidence_dir:
            return "", ""
        evidence_dir = Path(evidence_dir)
        try:
            evidence_dir.mkdir(parents=True, exist_ok=True)
            json_path = evidence_dir / SCRIPT_EVIDENCE_ALIGNMENT_JSON
            text_path = evidence_dir / SCRIPT_EVIDENCE_ALIGNMENT_TEXT
            tmp_json = evidence_dir / f".{SCRIPT_EVIDENCE_ALIGNMENT_JSON}.{int(time.time() * 1000000)}.tmp"
            tmp_text = evidence_dir / f".{SCRIPT_EVIDENCE_ALIGNMENT_TEXT}.{int(time.time() * 1000000)}.tmp"
            alignment["alignment_path"] = str(json_path)
            alignment["alignment_text_path"] = str(text_path)
            tmp_json.write_text(json.dumps(alignment, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_text.write_text(self.format_video_copywriting_script_evidence_alignment_text(alignment), encoding="utf-8")
            tmp_json.replace(json_path)
            tmp_text.replace(text_path)
            return str(json_path), str(text_path)
        except OSError:
            return "", ""

    def align_and_save_video_copywriting_script_evidence(self, script, chat_context=None, user_text="", used_model=""):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        alignment = self.build_video_copywriting_script_evidence_alignment(script, chat_context)
        alignment["user_text"] = str(user_text or "").strip()[:500]
        alignment["used_model"] = str(used_model or "").strip()
        json_path, text_path = self.save_video_copywriting_script_evidence_alignment(
            alignment,
            alignment.get("project_evidence_path") or chat_context.get("project_evidence_path") or "",
        )
        if json_path:
            alignment["alignment_path"] = json_path
        if text_path:
            alignment["alignment_text_path"] = text_path
        self.video_copywriting_last_script_evidence_alignment = alignment
        self.video_copywriting_last_script_evidence_alignment_path = json_path
        self.video_copywriting_last_script_evidence_alignment_text_path = text_path
        chat_context["script_evidence_alignment"] = alignment
        if json_path:
            chat_context["script_evidence_alignment_path"] = json_path
        summary = alignment.get("summary") if isinstance(alignment.get("summary"), dict) else {}
        try:
            self.append_backend_log(
                "script evidence alignment completed: "
                f"{summary.get('aligned_segment_count', 0)}/{summary.get('script_segment_count', 0)} segments aligned; "
                f"weak {summary.get('weak_segment_count', 0)}; "
                + (f"saved {Path(json_path).name}." if json_path else "not saved to disk.")
            )
        except Exception:
            pass
        return alignment

    def load_video_copywriting_last_script_evidence_alignment(self, chat_context=None):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        alignment = chat_context.get("script_evidence_alignment")
        if isinstance(alignment, dict) and alignment:
            return alignment
        alignment = getattr(self, "video_copywriting_last_script_evidence_alignment", None)
        if isinstance(alignment, dict) and alignment:
            return alignment
        path_text = str(
            chat_context.get("script_evidence_alignment_path")
            or getattr(self, "video_copywriting_last_script_evidence_alignment_path", "")
            or ""
        ).strip()
        if not path_text:
            project_evidence_path = str(
                chat_context.get("project_evidence_path")
                or getattr(self, "video_copywriting_project_evidence_path", "")
                or ""
            ).strip()
            resolver = getattr(self, "resolve_video_copywriting_project_evidence_dir", None)
            evidence_dir = resolver(project_evidence_path) if callable(resolver) else None
            if evidence_dir:
                path_text = str(Path(evidence_dir) / SCRIPT_EVIDENCE_ALIGNMENT_JSON)
        if not path_text:
            return {}
        path = Path(path_text)
        try:
            if path.exists() and path.is_file():
                payload = json.loads(path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
                return payload if isinstance(payload, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
        return {}

    def build_video_copywriting_script_evidence_alignment_context_block(self, chat_context=None, max_segments=10):
        alignment = self.load_video_copywriting_last_script_evidence_alignment(chat_context)
        if not alignment:
            return ""
        summary = alignment.get("summary") if isinstance(alignment.get("summary"), dict) else {}
        segments = [item for item in (alignment.get("segments") or []) if isinstance(item, dict)]
        if not segments:
            return ""
        lines = [
            "[Previous Script Evidence Alignment]",
            (
                "Previous script was aligned against the local project evidence tracks: "
                f"{summary.get('aligned_segment_count', 0)}/{summary.get('script_segment_count', 0)} medium/high-confidence segments; "
                f"weak {summary.get('weak_segment_count', 0)}; "
                f"manual_review={bool(summary.get('needs_manual_review'))}."
            ),
            "When revising, preserve the time order of medium/high-confidence segments. If the user says a segment is wrong, verify the matching evidence timecode before changing plot or dialogue.",
        ]
        shown = 0
        for segment in segments:
            if shown >= max(int(max_segments or 0), 1):
                break
            confidence = str(segment.get("confidence") or "")
            if confidence not in {"high", "medium", "low"}:
                continue
            script_text = str(segment.get("script_text") or "").strip()
            if len(script_text) > 90:
                script_text = script_text[:90].rstrip() + "..."
            lines.append(
                f"- segment {segment.get('index')}: {segment.get('start_text') or '--'} - {segment.get('end_text') or '--'}; "
                f"{confidence}; {script_text}"
            )
            shown += 1
        return "\n".join(lines).strip()

# -*- coding: utf-8 -*-
"""Video copywriting subtitle parsing and evidence formatting."""

from __future__ import annotations

import re
from pathlib import Path


class VideoCopywritingMediaSubtitlesSrtMixin:
        def iter_video_copywriting_sidecar_srt_paths(self, video_path):
            path = Path(str(video_path or ""))
            if not path:
                return []
            candidates = []
            if path.suffix:
                candidates.append(path.with_suffix(".srt"))
                candidates.append(path.with_suffix(".SRT"))
            if path.parent:
                stem = path.stem
                try:
                    candidates.extend(sorted(path.parent.glob(f"{stem}*.srt")))
                    candidates.extend(sorted(path.parent.glob(f"{stem}*.SRT")))
                except OSError:
                    pass
            seen = set()
            output = []
            for candidate in candidates:
                try:
                    resolved = candidate.resolve()
                except OSError:
                    resolved = candidate
                key = str(resolved).lower()
                if key in seen or not resolved.exists() or not resolved.is_file():
                    continue
                seen.add(key)
                output.append(resolved)
            return output

        def read_video_copywriting_text_file_with_fallback(self, path):
            encodings = ("utf-8-sig", "utf-8", "gb18030", "big5")
            for encoding in encodings:
                try:
                    return Path(path).read_text(encoding=encoding, errors="strict")
                except (OSError, UnicodeError):
                    continue
            try:
                return Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError:
                return ""

        def load_video_copywriting_sidecar_srt_segments(self, video_path):
            for path in self.iter_video_copywriting_sidecar_srt_paths(video_path):
                text = self.read_video_copywriting_text_file_with_fallback(path)
                segments = self.parse_video_copywriting_srt_segments(text)
                if segments:
                    return segments, path
            return [], None

        def parse_video_copywriting_srt_time(self, value):
            value = str(value or "").strip().replace(",", ".")
            parts = value.split(":")
            try:
                if len(parts) == 3:
                    return max(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]), 0.0)
                if len(parts) == 2:
                    return max(int(parts[0]) * 60 + float(parts[1]), 0.0)
                return max(float(value or 0.0), 0.0)
            except (TypeError, ValueError):
                return 0.0

        def parse_video_copywriting_srt_segments(self, text):
            segments = []
            blocks = re.split(r"\n\s*\n", str(text or "").replace("\r\n", "\n").replace("\r", "\n"))
            for block in blocks:
                lines = [line.strip() for line in block.splitlines() if line.strip()]
                if not lines:
                    continue
                time_index = next((index for index, line in enumerate(lines) if "-->" in line), -1)
                if time_index < 0:
                    continue
                left, right = lines[time_index].split("-->", 1)
                start = self.parse_video_copywriting_srt_time(left.strip())
                end = self.parse_video_copywriting_srt_time(right.strip().split()[0])
                text_lines = lines[time_index + 1 :]
                content = re.sub(r"\s+", " ", " ".join(text_lines)).strip()
                if content:
                    segments.append({"start": start, "end": max(end, start), "text": content})
            return segments

        def format_video_copywriting_subtitle_evidence(self, subtitles, start, end, limit=3600):
            lines = []
            source_subtitles = subtitles
            deduper = getattr(self, "dedupe_video_copywriting_subtitles", None)
            if callable(deduper):
                source_subtitles = deduper(subtitles)
            for item in source_subtitles or []:
                sub_start = float(item.get("start", 0.0) or 0.0)
                sub_end = float(item.get("end", sub_start) or sub_start)
                if sub_end < start - 0.5 or sub_start > end + 0.5:
                    continue
                text = str(item.get("text", "") or "").strip()
                if text:
                    lines.append(f"[{self.format_video_copywriting_time(sub_start)} -> {self.format_video_copywriting_time(sub_end)}] {text}")
            output = "\n".join(lines)
            if len(output) > limit:
                output = output[:limit].rsplit("\n", 1)[0].strip()
            return output

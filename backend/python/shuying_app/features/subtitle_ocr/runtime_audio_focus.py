# -*- coding: utf-8 -*-
"""Audio focus filter construction for subtitle OCR ASR."""

from __future__ import annotations


SUBTITLE_AUDIO_FOCUS_SEPARATOR_SECONDS = 1.0


def build_subtitle_audio_focus_filter(self, video_duration=0.0):
    ranges = []
    for item in self.sorted_subtitle_segments(getattr(self, "subtitle_segments", []) or []):
        try:
            start = max(float(item.get("start_us", 0) or 0) / 1000000.0 - 0.45, 0.0)
            end = max(float(item.get("end_us", 0) or 0) / 1000000.0 + 0.75, start + 0.6)
        except (TypeError, ValueError, AttributeError):
            continue
        if end > start:
            ranges.append((start, end))
    if not ranges:
        return "", {}

    def merge_ranges(gap):
        merged = []
        for start, end in ranges:
            if not merged or start > merged[-1][1] + gap:
                merged.append([start, end])
            else:
                merged[-1][1] = max(merged[-1][1], end)
        return [(start, end) for start, end in merged]

    duration = max(float(video_duration or 0.0), 0.0)
    merged = []
    filter_graph = ""
    for gap in (1.2, 2.4, 4.0, 6.0):
        merged = merge_ranges(gap)
        if len(merged) == 1:
            start, end = merged[0]
            filter_graph = f"atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS"
        else:
            split_outputs = "".join(f"[focus_in_{index}]" for index in range(len(merged)))
            trims = []
            concat_inputs = []
            for index, (start, end) in enumerate(merged):
                chain = (
                    f"[focus_in_{index}]atrim=start={start:.3f}:end={end:.3f},"
                    "asetpts=PTS-STARTPTS"
                )
                if index < len(merged) - 1:
                    padded_duration = max(end - start, 0.0) + SUBTITLE_AUDIO_FOCUS_SEPARATOR_SECONDS
                    chain += (
                        f",apad=pad_dur={SUBTITLE_AUDIO_FOCUS_SEPARATOR_SECONDS:.3f},"
                        f"atrim=duration={padded_duration:.3f}"
                    )
                trims.append(f"{chain}[focus_out_{index}]")
                concat_inputs.append(f"[focus_out_{index}]")
            filter_graph = (
                f"asplit={len(merged)}{split_outputs};"
                + ";".join(trims)
                + f";{''.join(concat_inputs)}concat=n={len(merged)}:v=0:a=1"
            )
        if len(filter_graph) <= 18000:
            break
    total_focus = sum(max(end - start, 0.0) for start, end in merged)
    if total_focus < 8.0:
        return "", {}
    if duration > 0 and total_focus >= duration * 0.92:
        return "", {}
    if not filter_graph or len(filter_graph) > 22000:
        return "", {}
    timeline = []
    compressed_cursor = 0.0
    for index, (start, end) in enumerate(merged):
        duration_seconds = max(end - start, 0.0)
        timeline.append(
            {
                "compressed_start": compressed_cursor,
                "compressed_end": compressed_cursor + duration_seconds,
                "source_start": start,
                "source_end": end,
            }
        )
        compressed_cursor += duration_seconds
        if index < len(merged) - 1:
            compressed_cursor += SUBTITLE_AUDIO_FOCUS_SEPARATOR_SECONDS
    return filter_graph, {
        "ranges": len(merged),
        "seconds": total_focus,
        "output_seconds": compressed_cursor,
        "separator_seconds": SUBTITLE_AUDIO_FOCUS_SEPARATOR_SECONDS if len(merged) > 1 else 0.0,
        "duration": duration,
        "timeline": timeline,
    }


def remap_subtitle_audio_focus_segments(segments, focus_info):
    """Map timestamps from compressed focused audio back to the source video."""

    timeline = list((focus_info or {}).get("timeline") or [])
    if not timeline:
        return list(segments or [])
    remapped = []
    for item in segments or []:
        if not isinstance(item, dict):
            continue
        try:
            if "start" in item or "end" in item:
                segment_start = max(float(item.get("start", 0.0) or 0.0), 0.0)
                segment_end = max(float(item.get("end", segment_start) or segment_start), segment_start + 0.01)
            else:
                segment_start = max(float(item.get("start_us", 0) or 0) / 1_000_000.0, 0.0)
                segment_end = max(float(item.get("end_us", 0) or 0) / 1_000_000.0, segment_start + 0.01)
        except (TypeError, ValueError):
            continue
        for window in timeline:
            try:
                compressed_start = float(window.get("compressed_start", 0.0) or 0.0)
                compressed_end = float(window.get("compressed_end", compressed_start) or compressed_start)
                source_start = float(window.get("source_start", 0.0) or 0.0)
                source_end = float(window.get("source_end", source_start) or source_start)
            except (TypeError, ValueError, AttributeError):
                continue
            overlap_start = max(segment_start, compressed_start)
            overlap_end = min(segment_end, compressed_end)
            if overlap_end <= overlap_start:
                continue
            mapped_start = source_start + (overlap_start - compressed_start)
            mapped_end = min(source_start + (overlap_end - compressed_start), source_end)
            if mapped_end <= mapped_start:
                continue
            row = dict(item)
            row["start"] = mapped_start
            row["end"] = mapped_end
            row["start_us"] = int(round(mapped_start * 1_000_000))
            row["end_us"] = int(round(mapped_end * 1_000_000))
            remapped.append(row)
    return remapped

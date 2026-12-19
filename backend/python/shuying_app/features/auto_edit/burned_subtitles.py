"""Conservative removal of burned subtitles from proven black letterbox bands.

The original source is never changed.  A working source is written only when a
selected range contains a stable, dark letterbox band and the subtitle pixels
can be isolated inside that band.  We deliberately do not guess how to repair
text over a face, hand, prop, or moving background; those sources fail before
an MP4 or Jianying draft is produced.
"""
from __future__ import annotations

import json
import math
import sys
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np

from .contract import EditError, file_digest, local_file


def _av():
    # auto_edit lives under backend/python; resolve the packaged vendor folder
    # from that stable boundary instead of assuming the current working dir.
    python_root = Path(__file__).resolve().parents[3]
    vendor = python_root / "runtime_local" / "deps" / "vendor"
    if str(vendor) not in sys.path:
        sys.path.insert(0, str(vendor))
    try:
        import av
    except Exception as exc:  # pragma: no cover - depends on packaged runtime
        raise EditError("原片字幕清洁需要视频帧处理组件，当前运行环境未就绪。") from exc
    return av


def _sha(path: Path) -> str:
    return file_digest(path)


def _selected_ranges(blocks: list[dict], source_id: str) -> list[tuple[float, float]]:
    ranges = []
    for block in blocks:
        for shot in block.get("shots", []):
            if shot.get("sourceId") == source_id:
                start, end = float(shot["in"]), float(shot["out"])
                if end > start:
                    # Source timeranges are half-open. Including the next
                    # shot's first frame can invalidate this shot's bar.
                    ranges.append((start, math.nextafter(end, -math.inf)))
    # Each reviewed shot is an independent observation scope. Combining
    # adjacent or overlapping shots can hide a subtitle bar behind another
    # shot's larger picture area. Exact duplicate scopes need only one scan.
    return sorted(set(ranges))


def _letterbox_band(sample: list[np.ndarray]) -> tuple[int, int] | None:
    if not sample:
        return None
    # Even a narrow bright picture detail rules out a black row.
    rows = np.maximum.reduce([cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).max(axis=1) for frame in sample])
    return _letterbox_band_from_rows(rows)


def _letterbox_band_from_rows(stable: np.ndarray) -> tuple[int, int] | None:
    # As in cropdetect's largest observed picture area, a dark opening cannot
    # authorize replacing picture rows that become illuminated later.
    low = float(np.percentile(stable, 20))
    threshold = max(8.0, min(24.0, low + 8.0))
    rows = stable <= threshold
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate(rows):
        if value and start is None:
            start = index
        if start is not None and (not value or index == len(rows) - 1):
            end = index if not value else index + 1
            # Preserve every dark run: text can leave only a few blank rows
            # above or below its glyphs. Authorize cleanup only after joining
            # the runs and applying the complete edge-band limits below.
            runs.append((start, end))
            start = None
    candidates = [run for run in runs if run[0] == 0 or run[1] == len(stable)]
    if not candidates:
        return None
    # If both bars exist, the lower one is the normal subtitle bar.  A subtitle
    # itself splits the black lower bar into a dark run before the glyphs and a
    # dark run after them, so looking only for a run that touches the last row
    # can select a tiny tail (or fall back to the top bar).  Join nearby dark
    # runs from the lower edge while keeping the total band narrow.  This is
    # still restricted to a proven dark edge; it cannot turn an arbitrary
    # middle-of-picture dark area into a cleanup region.
    bottom_index = next((index for index, run in reversed(list(enumerate(runs)))
                         if run[1] == len(stable)), None)
    if bottom_index is not None:
        start, end = runs[bottom_index]
        gap_limit = max(24, round(len(stable) * 0.08))
        max_band = max(96, round(len(stable) * 0.15))
        index = bottom_index - 1
        while index >= 0:
            previous_start, previous_end = runs[index]
            if start - previous_end > gap_limit or end - previous_start > max_band:
                break
            start = previous_start
            index -= 1
        if end - start >= 16:
            return start, end
    # A top-only bar is not a safe subtitle location.  It can be retained as
    # evidence for callers, but must not authorize pixel replacement.
    return None


def _mask_for(frame: np.ndarray, band: tuple[int, int]) -> np.ndarray:
    y0, y1 = band
    gray = cv2.cvtColor(frame[y0:y1], cv2.COLOR_BGR2GRAY)
    # A proven black band has a dark background.  White or light-grey connected
    # components are the only pixels eligible for removal.
    # Measure the background separately from the existing bright foreground;
    # dense white glyphs must not raise the background percentile.
    background_pixels = gray[gray < 90]
    if background_pixels.size < gray.size * 0.70:
        raise EditError("原片字幕所在区域不是稳定黑边，不能安全清理。")
    background = float(np.percentile(background_pixels, 80))
    if background > 55:
        raise EditError("原片字幕所在区域不是稳定黑边，不能安全清理。")
    bright = (gray >= max(90, background + 55)).astype(np.uint8)
    bright = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=8)
    keep = np.zeros_like(bright, dtype=np.uint8)
    for index in range(1, count):
        x, y, width, height, area = stats[index]
        if area < 2 or area > gray.size * 0.12 or width < 2 or height < 2:
            continue
        keep[labels == index] = 1
    if not keep.any():
        return np.zeros(frame.shape[:2], dtype=bool)
    # Cover anti-aliased edges, still staying inside the black band.
    keep = cv2.dilate(keep, np.ones((3, 3), np.uint8), iterations=1).astype(bool)
    mask = np.zeros(frame.shape[:2], dtype=bool)
    mask[y0:y1] = keep
    return mask


def _in_ranges(timestamp: float, ranges: list[tuple[float, float]]) -> bool:
    return any(start <= timestamp <= end for start, end in ranges)


def _timing_signature(av, source: Path) -> dict:
    """Capture source video/audio frame clocks for clean-source verification."""
    container = av.open(str(source))
    try:
        video = container.streams.video[0]
        video.thread_type = "AUTO"
        video_pts = [frame.pts for frame in container.decode(video=0)]
        audio_signatures = []
        for audio_position, stream in enumerate(container.streams.audio):
            audio_container = av.open(str(source))
            try:
                # PyAV's ``audio=`` selector is ordinal within audio streams,
                # while ``stream.index`` is global across video/audio streams.
                audio_pts = [frame.pts for frame in audio_container.decode(audio=audio_position)]
            finally:
                audio_container.close()
            audio_signatures.append({"index": stream.index, "timeBase": str(stream.time_base), "pts": audio_pts})
        return {"video": {"timeBase": str(video.time_base), "startTime": video.start_time, "pts": video_pts},
                "audio": audio_signatures}
    finally:
        container.close()


def _verify_timing(source: dict, destination: dict) -> None:
    """Compare presentation clocks, including a non-zero source origin.

    Containers may represent the same time using different integer time bases.
    Compare exact rational times; equal frame counts alone prove no alignment.
    """
    def clock(stream):
        try:
            base = Fraction(stream["timeBase"])
            pts = stream["pts"]
            if base <= 0 or not pts or any(type(value) is not int for value in pts):
                raise ValueError("Missing frame timestamp")
            return [value * base for value in pts]
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise EditError("原片字幕清洁缺少真实帧时间，不能验证音画对齐。") from exc

    if len(source["audio"]) != len(destination["audio"]):
        raise EditError("原片字幕清洁改变了原声音轨数量，不能交付。")
    pairs = [("画面", source["video"], destination["video"])]
    pairs.extend((f"第 {index} 条原声", before, after)
                 for index, (before, after) in enumerate(zip(source["audio"], destination["audio"]), 1))
    for label, before, after in pairs:
        before_clock, after_clock = clock(before), clock(after)
        if len(before_clock) != len(after_clock):
            raise EditError(f"原片字幕清洁改变了{label}帧数，不能交付。")
        if before_clock != after_clock:
            first = next(index for index, (a, b) in enumerate(zip(before_clock, after_clock)) if a != b)
            raise EditError(f"原片字幕清洁改变了{label}第 {first + 1} 帧的播放时间，不能交付。")


def _black_band_fill_color(frame: np.ndarray, band: tuple[int, int]) -> np.ndarray | None:
    """Return a safe fill only for a genuinely black letterbox band.

    A dark moving scene is not a donor.  Requiring most band pixels to be
    near-black keeps the automatic path limited to the case where replacing
    glyph pixels with the bar's own background cannot paint over picture
    content.  Non-black subtitle backgrounds continue through the explicit
    donor-frame requirement below.
    """
    y0, y1 = band
    region = frame[y0:y1]
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    dark = gray <= 24
    if float(dark.mean()) < 0.70:
        return None
    pixels = region[dark]
    if pixels.size == 0:
        return None
    color = np.rint(np.median(pixels, axis=0)).astype(np.uint8)
    if int(color.max()) > 24:
        return None
    return color


def _selected_video_frames(container, ranges):
    """Decode selected absolute times from prior keyframes, without retiming."""
    stream = container.streams.video[0]
    if stream.time_base is None or stream.time_base <= 0:
        raise EditError("原片字幕检查缺少真实时间刻度，不能定位所选画面。")
    merged = []
    for first, last in sorted(ranges):
        if not (math.isfinite(first) and math.isfinite(last) and 0 <= first <= last):
            raise EditError("原片字幕检查范围无效，未按未知位置读取素材。")
        if merged and first <= merged[-1][1]:
            merged[-1][1] = max(last, merged[-1][1])
        else:
            merged.append([first, last])
    for first, last in merged:
        container.seek(math.floor(Fraction(str(first)) / stream.time_base),
                       backward=True, any_frame=False, stream=stream)
        previous = None
        for frame in container.decode(video=0):
            if frame.pts is None or frame.time_base is None:
                raise EditError("原片字幕检查缺少真实帧时间，不能定位所选画面。")
            clock = frame.pts * frame.time_base
            if previous is not None and clock <= previous:
                raise EditError("原片字幕检查帧时间顺序无效，未采用重复或倒序画面。")
            previous = clock
            timestamp = float(clock)
            if timestamp > last:
                break
            if first <= timestamp:
                yield frame


def _probe_source(av, source: Path, ranges: list[tuple[float, float]], evidence: Path) -> dict:
    container = av.open(str(source))
    try:
        video = container.streams.video[0]
        fps = float(video.average_rate or 30)
        row_maximum = None
        for frame in _selected_video_frames(container, ranges):
            timestamp = float(frame.pts * frame.time_base) if frame.pts is not None else 0.0
            if _in_ranges(timestamp, ranges):
                array = frame.to_ndarray(format="bgr24")
                rows = cv2.cvtColor(array, cv2.COLOR_BGR2GRAY).max(axis=1)
                if row_maximum is None:
                    row_maximum = rows
                else:
                    np.maximum(row_maximum, rows, out=row_maximum)
        # Keep one height-sized profile, not dozens of full video frames.
        band = _letterbox_band_from_rows(row_maximum) if row_maximum is not None else None
        if band is None:
            return {"status": "not-needed", "fps": fps, "band": None, "frames": 0, "maskPixels": 0}
        evidence.mkdir(parents=True, exist_ok=True)
        container.close()
        container = av.open(str(source))
        rows: dict[str, dict] = {}
        changed = 0
        for frame in _selected_video_frames(container, ranges):
            timestamp = float(frame.pts * frame.time_base) if frame.pts is not None else 0.0
            if not _in_ranges(timestamp, ranges):
                continue
            array = frame.to_ndarray(format="bgr24")
            mask = _mask_for(array, band)
            pixels = int(mask.sum())
            if pixels:
                changed += 1
                rows[str(getattr(frame, "index", changed))] = {"timestamp": timestamp, "maskPixels": pixels}
        result = {"status": "cleanable" if changed else "not-needed", "source": str(source),
                  "sourceSha256": _sha(source), "fps": fps, "band": list(band),
                  "targetFrames": changed, "maskPixels": sum(row["maskPixels"] for row in rows.values()),
                  "frameEvidence": rows}
        (evidence / "cleanup-evidence.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result
    finally:
        container.close()


def _cleanup_donor(av, source: Path, ranges, probe):
    # Pick a same-range donor frame with no detected foreground.  A donor is
    # required even for a black bar: writing black pixels would hide the text
    # but would leave a visible rectangle on non-black subtitle backgrounds.
    donor_array = None
    donor_mask_pixels = None
    black_fill_colors: list[np.ndarray] = []
    scan = av.open(str(source))
    try:
        video_scan = scan.streams.video[0]
        for frame in _selected_video_frames(scan, ranges):
            timestamp = float(frame.pts * frame.time_base) if frame.pts is not None else 0.0
            if not _in_ranges(timestamp, ranges):
                continue
            array = frame.to_ndarray(format="bgr24")
            mask = _mask_for(array, tuple(probe["band"]))
            pixels = int(mask.sum())
            if donor_mask_pixels is None or pixels < donor_mask_pixels:
                donor_array, donor_mask_pixels = array, pixels
            fill_color = _black_band_fill_color(array, tuple(probe["band"]))
            if fill_color is not None:
                black_fill_colors.append(fill_color)
    finally:
        scan.close()
    if donor_array is None:
        raise EditError("原片字幕没有找到同镜头无字画面，不能安全清理。")
    if donor_mask_pixels and black_fill_colors:
        colors = np.stack(black_fill_colors).astype(np.int16)
        if np.any(colors.max(axis=0) - colors.min(axis=0) > 3):
            black_fill_colors = []
    if donor_mask_pixels and black_fill_colors:
        # Every sampled frame has the same near-black edge background.  Use
        # that verified background instead of requiring a frame with no text.
        donor_array = np.empty_like(donor_array)
        donor_array[:] = np.rint(np.median(np.stack(black_fill_colors), axis=0)).astype(np.uint8)
    elif donor_mask_pixels:
        raise EditError("原片字幕没有找到同镜头稳定背景或无字画面，不能安全清理。")

    return donor_array


def clean_source(media, source: Path, ranges: list[tuple[float, float]], destination: Path, evidence: Path) -> dict | None:
    av = _av()
    windows = []
    expected_times = set()
    for index, (start, end) in enumerate(sorted(set(ranges))):
        probe = _probe_source(av, source, [(start, end)], evidence / f"window-{index}")
        windows.append({"range": [start, end], "probe": probe})
        if probe["status"] == "cleanable":
            expected_times.update(row["timestamp"] for row in probe["frameEvidence"].values())
    evidence.mkdir(parents=True, exist_ok=True)
    audit = {"status": "cleanable" if expected_times else "not-needed",
             "source": str(source), "sourceSha256": _sha(source),
             "scope": "independent-selected-shots", "windows": windows,
             "targetFrames": len(expected_times)}
    (evidence / "cleanup-evidence.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if not expected_times:
        return None
    if destination.exists():
        raise EditError("原片清洁结果已存在，不能覆盖旧证据。")
    destination.parent.mkdir(parents=True, exist_ok=True)
    regions = [window for window in windows if window["probe"]["status"] == "cleanable"]

    src = av.open(str(source))
    out = None
    try:
        video = src.streams.video[0]
        clocks = [stream.time_base for stream in (video, *src.streams.audio)]
        if any(clock is None or clock <= 0 for clock in clocks):
            raise EditError("原片缺少有效音画时间刻度，不能验证清洁素材。")
        # MP4's default 1000 Hz movie clock rounds edit-list origins even
        # when individual tracks retain their exact PTS. Use a common clock
        # that represents every source tick, without adding a source-specific
        # offset to the picture. The MOV muxer accepts a signed 32-bit scale.
        movie_timescale = math.lcm(*(clock.denominator for clock in clocks))
        if movie_timescale > 2**31 - 1:
            raise EditError("原片音画时间刻度超出 MP4 的精确表示范围，不能移动时间后交付。")
        out = av.open(str(destination), mode="w", options={
            "avoid_negative_ts": "disabled", "movie_timescale": str(movie_timescale),
        })
        video.thread_type = "AUTO"
        encoded = out.add_stream("libx264", rate=video.average_rate or 30)
        encoded.width, encoded.height = video.codec_context.width, video.codec_context.height
        encoded.pix_fmt = "yuv420p"
        encoded.time_base = video.time_base
        # PyAV otherwise lets the encoder choose a fresh 1/fps clock.  That
        # moves a non-zero source start PTS when B-frame timestamps are
        # reordered, which breaks the reviewed source ranges in Jianying.
        encoded.codec_context.time_base = video.time_base
        encoded.options = {"preset": "veryfast", "crf": "18"}
        audio_map = {}
        for audio in src.streams.audio:
            target = out.add_stream_from_template(audio)
            target.time_base = audio.time_base
            audio_map[audio.index] = target
        modified = 0
        modified_times = set()
        next_region = 0
        active_regions = []
        for packet in src.demux(video, *src.streams.audio):
            if packet.stream.type == "audio":
                if packet.dts is not None:
                    packet.stream = audio_map[packet.stream.index]
                    out.mux(packet)
                continue
            for frame in packet.decode():
                timestamp = float(frame.pts * frame.time_base) if frame.pts is not None else 0.0
                array = frame.to_ndarray(format="bgr24")
                active_regions = [region for region in active_regions if timestamp <= region["end"]]
                while next_region < len(regions) and regions[next_region]["range"][0] <= timestamp:
                    window = regions[next_region]
                    start, end = window["range"]
                    if timestamp <= end:
                        band = tuple(window["probe"]["band"])
                        donor = _cleanup_donor(av, source, [(start, end)], window["probe"])
                        # Keep only active bar pixels. Film length must not
                        # require one full donor frame per selected shot.
                        active_regions.append({"end": end, "band": band,
                                               "donor": donor[band[0]:band[1]].copy()})
                    next_region += 1
                changed = False
                for region in active_regions:
                    mask = _mask_for(array, region["band"])
                    if mask.any():
                        y0, y1 = region["band"]
                        local_mask = mask[y0:y1]
                        array[y0:y1][local_mask] = region["donor"][local_mask]
                        changed = True
                if changed:
                    modified += 1
                    modified_times.add(timestamp)
                output = av.VideoFrame.from_ndarray(array, format="bgr24")
                output.pts, output.time_base = frame.pts, frame.time_base
                for encoded_packet in encoded.encode(output):
                    out.mux(encoded_packet)
        for packet in encoded.encode():
            out.mux(packet)
    finally:
        src.close()
        if out is not None:
            out.close()
    if modified != len(expected_times) or modified_times != expected_times:
        raise EditError("原片字幕清洁帧位置与审计证据不一致。")
    # The selected ranges refer to the original absolute presentation clock.
    # A shared shift of picture and sound still changes those reviewed ranges.
    source_timing = _timing_signature(av, source)
    destination_timing = _timing_signature(av, destination)
    _verify_timing(source_timing, destination_timing)
    result = {"mode": "letterbox-black-mask", "sourcePath": str(source),
              "sourceSha256": _sha(source), "path": str(destination),
              "sha256": _sha(destination), "modifiedFrames": modified,
              "timingVerified": True,
              "timing": {"videoFrames": len(source_timing["video"]["pts"]),
                          "audioFrames": [len(item["pts"]) for item in source_timing["audio"]]},
              "evidence": str((evidence / "cleanup-evidence.json").resolve())}
    (evidence / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def prepare_clean_sources(media, sources: list[dict], blocks: list[dict], directory: Path):
    for source in sources:
        ranges = _selected_ranges(blocks, source["id"])
        if not ranges:
            continue
        source_path = local_file(source["path"], "原片")
        evidence = directory / source["id"]
        result = clean_source(media, source_path, ranges, evidence / "clean.mp4", evidence)
        if result is not None:
            source["workingPath"] = result["path"]
            source["workingSha256"] = result["sha256"]
            source["burnedSubtitleCleanup"] = result


def clean_render_clip(media, source: Path, destination: Path, evidence: Path):
    """Clean a bounded native-size lossless shot without changing its clock.

    The caller already extracted the actual requested source frames. Their
    seek-relative PTS are kept through the lossless stage and output fps grid;
    original soundtrack remains read from the original input by Media.render.
    """
    av = _av()
    before = _timing_signature(av, source)
    pts = before["video"]["pts"]
    if not pts or any(type(value) is not int for value in pts):
        raise EditError("镜头清洁缺少真实帧时间，不能验证画面位置。")
    ranges = [(0.0, float(pts[-1] * Fraction(before["video"]["timeBase"])))]
    probe = _probe_source(av, source, ranges, evidence)
    if probe["status"] == "not-needed":
        return None
    if destination.exists():
        raise EditError("镜头清洁结果已存在，不能覆盖旧证据。")
    donor = _cleanup_donor(av, source, ranges, probe)
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = av.open(str(source))
    out = av.open(str(destination), mode="w", format="nut")
    modified = 0
    try:
        video = src.streams.video[0]
        encoded = out.add_stream("ffv1", rate=video.average_rate)
        encoded.width, encoded.height = video.codec_context.width, video.codec_context.height
        encoded.pix_fmt = "bgr0"
        encoded.time_base = encoded.codec_context.time_base = video.time_base
        encoded.codec_context.sample_aspect_ratio = video.sample_aspect_ratio
        for frame in src.decode(video=0):
            if frame.pts is None or frame.time_base is None:
                raise EditError("镜头清洁缺少真实帧时间，不能验证画面位置。")
            array = frame.to_ndarray(format="bgr24")
            mask = _mask_for(array, tuple(probe["band"]))
            if mask.any():
                array[mask] = donor[mask]
                modified += 1
            output = av.VideoFrame.from_ndarray(array, format="bgr24")
            output.pts, output.time_base = frame.pts, frame.time_base
            for packet in encoded.encode(output):
                out.mux(packet)
        for packet in encoded.encode():
            out.mux(packet)
    finally:
        src.close()
        out.close()
    if modified != probe["targetFrames"]:
        raise EditError("镜头字幕清洁帧数与实际证据不一致。")
    after = _timing_signature(av, destination)
    _verify_timing(before, after)
    result = {"mode": "native-selected-shot-lossless-cleanup", "sourcePath": str(source),
              "sourceSha256": _sha(source), "path": str(destination), "sha256": _sha(destination),
              "modifiedFrames": modified, "timingVerified": True,
              "timing": {"videoFrames": len(before["video"]["pts"]), "audioFrames": []},
              "evidence": str((evidence / "cleanup-evidence.json").resolve())}
    (evidence / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result

# -*- coding: utf-8 -*-
"""Compact, traceable visual evidence images for subtitle identity clips.

The visual identity resolver operates on one logical clip at a time.  Feeding
each representative frame as an independent image increases request payload
size and makes it easier for a model to associate evidence with the wrong
clip.  This module renders no more than three source frames into one labelled
JPEG per clip.  The returned manifest keeps the original source paths, source
indices, timestamps, and resolver-compatible frame IDs so the composition
never erases evidence provenance.

Pillow is intentionally optional.  If it is unavailable, a *single*, existing
source image is returned as a safe transport fallback; callers still send at
most one image per clip and can inspect ``mode``/``fallbackReason``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Iterable, Sequence


SUBTITLE_IDENTITY_CONTACT_SHEET_VERSION = "subtitle-identity-contact-sheet-v1"
MAX_CONTACT_SHEET_FRAMES = 3
DEFAULT_TILE_MAX_WIDTH = 448
DEFAULT_TILE_MAX_HEIGHT = 336
DEFAULT_JPEG_QUALITY = 82

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9_.-]+")


def _load_pillow():
    """Return Pillow pieces lazily so the OCR runtime can run without it."""

    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps

        return Image, ImageDraw, ImageFont, ImageOps
    except Exception:
        return None


def _clip_id(value: Any) -> str:
    return str(value or "").strip()


def _as_timestamp(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) and result >= 0.0 else None


def _frame_source_items(
    clip: dict[str, Any],
    *,
    frame_collection_key: str = "representativeFrames",
    allow_legacy_frame_paths: bool = True,
) -> list[dict[str, Any]]:
    """Preserve input order and source indices for resolver-compatible IDs."""

    raw_frames = clip.get(frame_collection_key)
    if not isinstance(raw_frames, Sequence) or isinstance(raw_frames, (str, bytes)):
        if allow_legacy_frame_paths:
            raw_paths = clip.get("framePaths")
            raw_frames = (
                [{"framePath": path} for path in raw_paths]
                if isinstance(raw_paths, Sequence) and not isinstance(raw_paths, (str, bytes))
                else []
            )
        else:
            raw_frames = []
    result: list[dict[str, Any]] = []
    for source_index, raw in enumerate(raw_frames, 1):
        if not isinstance(raw, dict):
            continue
        frame_path = str(raw.get("framePath") or "").strip()
        if not frame_path:
            continue
        path = Path(frame_path).expanduser()
        try:
            absolute_path = path.resolve()
        except OSError:
            absolute_path = path.absolute()
        result.append(
            {
                "sourceIndex": source_index,
                "sourceFramePath": str(absolute_path),
                "timestampSeconds": _as_timestamp(raw.get("timestampSeconds")),
            }
        )
    return result


def _safe_file_path(value: str) -> Path | None:
    try:
        path = Path(value)
        if not path.is_file() or path.stat().st_size <= 0:
            return None
    except OSError:
        return None
    return path


def _contact_sheet_key(clip_id: str, frames: Sequence[dict[str, Any]]) -> str:
    source = {
        "version": SUBTITLE_IDENTITY_CONTACT_SHEET_VERSION,
        "clipId": clip_id,
        "frames": [
            {
                "sourceIndex": frame["sourceIndex"],
                "sourceFramePath": frame["sourceFramePath"],
                "timestampSeconds": frame["timestampSeconds"],
            }
            for frame in frames
        ],
    }
    encoded = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:20]


def _filename_stem(clip_id: str) -> str:
    safe = _SAFE_FILENAME_RE.sub("_", clip_id).strip("._") or "identity_clip"
    return safe[:72]


def _load_font(image_font: Any, size: int):
    # IDs are ASCII identifiers, so a system sans font is sufficient.  The
    # fallback default font keeps the feature safe in embedded/minimal Python.
    candidates = [
        str(Path(os.environ.get("WINDIR") or r"C:\\Windows") / "Fonts" / "arial.ttf"),
        "DejaVuSans.ttf",
    ]
    for candidate in candidates:
        try:
            return image_font.truetype(candidate, size=size)
        except Exception:
            continue
    try:
        return image_font.load_default(size=size)
    except TypeError:
        return image_font.load_default()


def _text_size(draw: Any, text: str, font: Any) -> tuple[int, int]:
    try:
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        return max(1, right - left), max(1, bottom - top)
    except Exception:
        return max(1, len(text) * 10), 14


def _timestamp_label(value: float | None) -> str:
    return f" @ {value:.3f}s" if value is not None else ""


def _frame_id(clip_id: str, source_index: int) -> str:
    return f"{clip_id}:frame:{source_index:02d}"


def _provenance(clip_id: str, frames: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "frameId": _frame_id(clip_id, int(frame["sourceIndex"])),
            "sourceIndex": int(frame["sourceIndex"]),
            "sourceFramePath": str(frame["sourceFramePath"]),
            "timestampSeconds": frame["timestampSeconds"],
        }
        for frame in frames
    ]


def _base_result(
    clip_id: str,
    source_frame_count: int,
    selected_frames: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "version": SUBTITLE_IDENTITY_CONTACT_SHEET_VERSION,
        "clipId": clip_id,
        "sourceFrameCount": source_frame_count,
        "selectedFrameCount": len(selected_frames),
        "usedFrameCount": 0,
        "omittedFrameCount": max(0, source_frame_count - len(selected_frames)),
        "imageCount": 0,
        "available": False,
        "mode": "unavailable",
        "fallbackReason": "",
        "contactSheetKey": _contact_sheet_key(clip_id, selected_frames),
        "contactSheetPath": "",
        "visionImagePaths": [],
        "frameProvenance": [],
        "tileMap": [],
    }


def _decision_window(clip: dict[str, Any]) -> dict[str, Any]:
    """Expose only the declared sampling window alongside the rendered proof."""

    raw = clip.get("identityDecisionWindow")
    if not isinstance(raw, dict):
        return {}
    allowed = {
        "policy",
        "clipStartSeconds",
        "clipEndSeconds",
        "startSeconds",
        "endSeconds",
        "boundaryGuardSeconds",
    }
    return {key: raw[key] for key in allowed if key in raw}


def _open_renderable_frames(pillow: tuple[Any, Any, Any, Any], selected_frames: Sequence[dict[str, Any]]):
    image_module, _image_draw, _image_font, image_ops = pillow
    usable: list[dict[str, Any]] = []
    for frame in selected_frames:
        source_path = _safe_file_path(str(frame["sourceFramePath"]))
        if source_path is None:
            continue
        try:
            with image_module.open(source_path) as source:
                image = image_ops.exif_transpose(source)
                if image.mode != "RGB":
                    image = image.convert("RGB")
                else:
                    image = image.copy()
                image.load()
        except Exception:
            continue
        item = dict(frame)
        item["image"] = image
        usable.append(item)
    return usable


def _resize_image(image_module: Any, image: Any, max_width: int, max_height: int):
    width, height = image.size
    if width <= 0 or height <= 0:
        return None
    scale = min(max_width / float(width), max_height / float(height), 1.0)
    target = (max(1, int(round(width * scale))), max(1, int(round(height * scale))))
    if target == image.size:
        return image.copy()
    resampling = getattr(getattr(image_module, "Resampling", image_module), "LANCZOS", getattr(image_module, "LANCZOS", 1))
    return image.resize(target, resampling)


def _draw_contact_sheet(
    pillow: tuple[Any, Any, Any, Any],
    clip_id: str,
    rendered_frames: Sequence[dict[str, Any]],
    destination: Path,
    *,
    tile_max_width: int,
    tile_max_height: int,
    jpeg_quality: int,
):
    image_module, image_draw, image_font, _image_ops = pillow
    font = _load_font(image_font, 17)
    small_font = _load_font(image_font, 15)
    scaled: list[dict[str, Any]] = []
    for item in rendered_frames:
        image = _resize_image(image_module, item["image"], tile_max_width, tile_max_height)
        if image is None:
            continue
        frame_id = _frame_id(clip_id, int(item["sourceIndex"]))
        label = f"{frame_id}{_timestamp_label(item['timestampSeconds'])}"
        scaled.append({**item, "image": image, "frameId": frame_id, "label": label})
    if not scaled:
        return None

    probe = image_module.new("RGB", (8, 8), color=(0, 0, 0))
    probe_draw = image_draw.Draw(probe)
    title = f"CLIP: {clip_id}"
    title_width, title_height = _text_size(probe_draw, title, font)
    label_sizes = [_text_size(probe_draw, item["label"], small_font) for item in scaled]
    max_image_width = max(item["image"].width for item in scaled)
    max_image_height = max(item["image"].height for item in scaled)
    max_label_width = max(width for width, _height in label_sizes)
    label_height = max(22, max(height for _width, height in label_sizes) + 8)
    cell_width = max(max_image_width, max_label_width + 8)
    cell_height = max_image_height + label_height
    columns = 1 if len(scaled) == 1 else 2
    rows = (len(scaled) + columns - 1) // columns
    padding = 10
    gap = 8
    header_height = max(30, title_height + 12)
    width = max(title_width + padding * 2, columns * cell_width + (columns - 1) * gap + padding * 2)
    height = header_height + rows * cell_height + (rows - 1) * gap + padding * 2
    canvas = image_module.new("RGB", (width, height), color=(20, 22, 27))
    draw = image_draw.Draw(canvas)
    draw.rectangle((0, 0, width, header_height), fill=(31, 38, 51))
    draw.text((padding, max(4, (header_height - title_height) // 2)), title, font=font, fill=(255, 255, 255))
    tile_map: list[dict[str, Any]] = []
    for index, item in enumerate(scaled):
        row, column = divmod(index, columns)
        cell_left = padding + column * (cell_width + gap)
        cell_top = header_height + padding + row * (cell_height + gap)
        image_left = cell_left + (cell_width - item["image"].width) // 2
        image_top = cell_top
        canvas.paste(item["image"], (image_left, image_top))
        label_top = cell_top + max_image_height
        draw.rectangle((cell_left, label_top, cell_left + cell_width, label_top + label_height), fill=(0, 0, 0))
        label_width, label_text_height = _text_size(draw, item["label"], small_font)
        draw.text(
            (cell_left + max(4, (cell_width - label_width) // 2), label_top + max(3, (label_height - label_text_height) // 2)),
            item["label"],
            font=small_font,
            fill=(255, 237, 151),
        )
        tile_map.append(
            {
                "frameId": item["frameId"],
                "sourceIndex": item["sourceIndex"],
                "sourceFramePath": item["sourceFramePath"],
                "timestampSeconds": item["timestampSeconds"],
                "renderedLabel": item["label"],
                "bounds": {
                    "left": image_left,
                    "top": image_top,
                    "width": item["image"].width,
                    "height": item["image"].height,
                },
            }
        )

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".tmp.jpg")
    try:
        canvas.save(temporary, format="JPEG", quality=jpeg_quality, optimize=False, progressive=False)
        os.replace(temporary, destination)
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        return None
    return tile_map


def _fallback_from_source(
    result: dict[str, Any],
    clip_id: str,
    selected_frames: Sequence[dict[str, Any]],
    *,
    reason: str,
) -> dict[str, Any]:
    for frame in selected_frames:
        source_path = _safe_file_path(str(frame["sourceFramePath"]))
        if source_path is None:
            continue
        provenance = _provenance(clip_id, [frame])
        label = f"{provenance[0]['frameId']}{_timestamp_label(frame['timestampSeconds'])}"
        result.update(
            {
                "usedFrameCount": 1,
                "imageCount": 1,
                "available": True,
                "mode": "source_frame_fallback",
                "fallbackReason": reason,
                "contactSheetPath": str(source_path.resolve()),
                "visionImagePaths": [str(source_path.resolve())],
                "frameProvenance": provenance,
                "tileMap": [
                    {
                        **provenance[0],
                        "renderedLabel": label,
                        "bounds": None,
                    }
                ],
            }
        )
        return result
    return result


def build_subtitle_identity_contact_sheets(
    clips: Iterable[dict[str, Any]],
    output_directory: str | Path,
    *,
    max_frames: int = MAX_CONTACT_SHEET_FRAMES,
    tile_max_width: int = DEFAULT_TILE_MAX_WIDTH,
    tile_max_height: int = DEFAULT_TILE_MAX_HEIGHT,
    jpeg_quality: int = DEFAULT_JPEG_QUALITY,
) -> list[dict[str, Any]]:
    """Build one labelled visual evidence image for every unique clip.

    The result is deliberately transport-neutral.  A caller should attach only
    ``visionImagePaths[0]`` (never individual source frames) to its vision
    request, while retaining ``frameProvenance`` for response validation.
    Invalid/missing frames yield an unavailable manifest instead of a bogus
    path.  A missing Pillow installation falls back to one existing source
    image so the caller can still continue safely with bounded request count.
    """

    try:
        frame_limit = int(max_frames)
    except (TypeError, ValueError):
        frame_limit = MAX_CONTACT_SHEET_FRAMES
    frame_limit = max(1, min(frame_limit, MAX_CONTACT_SHEET_FRAMES))
    try:
        max_width = max(96, int(tile_max_width))
    except (TypeError, ValueError):
        max_width = DEFAULT_TILE_MAX_WIDTH
    try:
        max_height = max(96, int(tile_max_height))
    except (TypeError, ValueError):
        max_height = DEFAULT_TILE_MAX_HEIGHT
    try:
        quality = min(95, max(40, int(jpeg_quality)))
    except (TypeError, ValueError):
        quality = DEFAULT_JPEG_QUALITY
    try:
        root = Path(output_directory).expanduser().resolve()
    except OSError:
        root = Path(output_directory).absolute()

    manifests: list[dict[str, Any]] = []
    seen_clip_ids: set[str] = set()
    for raw_clip in clips or []:
        if not isinstance(raw_clip, dict):
            raise ValueError("subtitle identity evidence clip must be an object")
        clip_id = _clip_id(raw_clip.get("clipId"))
        if not clip_id or clip_id in seen_clip_ids:
            raise ValueError("subtitle identity evidence clips require unique non-empty clipId values")
        seen_clip_ids.add(clip_id)
        coverage_frames = _frame_source_items(raw_clip)
        decision_frames = _frame_source_items(
            raw_clip,
            frame_collection_key="identityDecisionFrames",
            allow_legacy_frame_paths=False,
        )
        # Endpoint/centre frames remain in the manifest for traceability.  A
        # visual role decision must instead use the explicit interior window:
        # a subtitle end can coincide with a hard cut into another person.
        source_frames = coverage_frames or decision_frames
        selected_source_frames = (
            decision_frames
            if "identityDecisionFrames" in raw_clip
            else source_frames
        )
        selected_frames = selected_source_frames[:frame_limit]
        result = _base_result(clip_id, len(source_frames), selected_frames)
        result.update(
            {
                "coverageFrameCount": len(coverage_frames),
                "coverageFrameProvenance": _provenance(clip_id, coverage_frames),
                "decisionFrameCount": len(decision_frames),
                "decisionFrameProvenance": _provenance(clip_id, decision_frames),
                "decisionWindow": _decision_window(raw_clip),
            }
        )
        if not selected_frames:
            manifests.append(result)
            continue

        pillow = _load_pillow()
        if pillow is None:
            manifests.append(_fallback_from_source(result, clip_id, selected_frames, reason="pillow_unavailable"))
            continue
        rendered_frames = _open_renderable_frames(pillow, selected_frames)
        if not rendered_frames:
            manifests.append(result)
            continue
        destination = root / f"{_filename_stem(clip_id)}_{result['contactSheetKey']}.jpg"
        tile_map = _draw_contact_sheet(
            pillow,
            clip_id,
            rendered_frames,
            destination,
            tile_max_width=max_width,
            tile_max_height=max_height,
            jpeg_quality=quality,
        )
        if tile_map is None or not _safe_file_path(str(destination)):
            # ``rendered_frames`` have already passed Pillow decode; do not
            # choose an earlier but corrupt source merely because it exists.
            manifests.append(_fallback_from_source(result, clip_id, rendered_frames, reason="contact_sheet_render_failed"))
            continue
        used_frames = [frame for frame in selected_frames if any(tile["sourceIndex"] == frame["sourceIndex"] for tile in tile_map)]
        result.update(
            {
                "usedFrameCount": len(used_frames),
                "imageCount": 1,
                "available": True,
                "mode": "contact_sheet",
                "contactSheetPath": str(destination.resolve()),
                "visionImagePaths": [str(destination.resolve())],
                "frameProvenance": _provenance(clip_id, used_frames),
                "tileMap": tile_map,
            }
        )
        manifests.append(result)
    return manifests


__all__ = [
    "DEFAULT_JPEG_QUALITY",
    "DEFAULT_TILE_MAX_HEIGHT",
    "DEFAULT_TILE_MAX_WIDTH",
    "MAX_CONTACT_SHEET_FRAMES",
    "SUBTITLE_IDENTITY_CONTACT_SHEET_VERSION",
    "build_subtitle_identity_contact_sheets",
]

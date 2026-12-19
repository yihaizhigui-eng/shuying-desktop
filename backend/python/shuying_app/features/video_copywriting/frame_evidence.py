# -*- coding: utf-8 -*-
"""Video copywriting frame extraction, local visual embeddings, and clip prompt messages."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.video_copywriting.frame_visual_embeddings import (
    VideoCopywritingFrameVisualEmbeddingsMixin,
    configure_video_copywriting_frame_visual_embeddings_dependencies,
)
from shuying_app.features.video_copywriting.frame_extraction import (
    VideoCopywritingFrameExtractionMixin,
    configure_video_copywriting_frame_extraction_dependencies,
)
from shuying_app.features.video_copywriting.frame_selection import (
    VideoCopywritingFrameSelectionMixin,
    configure_video_copywriting_frame_selection_dependencies,
)
from shuying_app.features.video_copywriting.frame_messages import (
    VideoCopywritingFrameMessagesMixin,
)

_deps = {}
BASE_DIR = Path(".")
SemanticVisionEngine = None
VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA = 0.115
VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA = 0.035
VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA = 0.075
VIDEO_COPYWRITING_VISION_EMBED_VERSION = ""
local_sensing_cosine_distance = None


def configure_video_copywriting_frame_evidence_dependencies(**deps):
    global BASE_DIR, SemanticVisionEngine, VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA, VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA, VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA, VIDEO_COPYWRITING_VISION_EMBED_VERSION, local_sensing_cosine_distance
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    SemanticVisionEngine = deps.get("SemanticVisionEngine", SemanticVisionEngine)
    VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA", VIDEO_COPYWRITING_VISION_EMBED_CLUSTER_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA", VIDEO_COPYWRITING_VISION_EMBED_DUPLICATE_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA = deps.get("VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA", VIDEO_COPYWRITING_VISION_EMBED_MIN_DELTA)
    VIDEO_COPYWRITING_VISION_EMBED_VERSION = deps.get("VIDEO_COPYWRITING_VISION_EMBED_VERSION", VIDEO_COPYWRITING_VISION_EMBED_VERSION)
    local_sensing_cosine_distance = deps.get("local_sensing_cosine_distance", local_sensing_cosine_distance)
    configure_video_copywriting_frame_visual_embeddings_dependencies(**deps)
    configure_video_copywriting_frame_extraction_dependencies(**deps)
    configure_video_copywriting_frame_selection_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting frame evidence dependency not configured: {name}")
    return value


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_video_frame_batch_extract_size(*args, **kwargs):
    return _dep("get_video_frame_batch_extract_size")(*args, **kwargs)


def get_video_frame_extract_workers(*args, **kwargs):
    return _dep("get_video_frame_extract_workers")(*args, **kwargs)


def iter_ffmpeg_video_input_commands(*args, **kwargs):
    return _dep("iter_ffmpeg_video_input_commands")(*args, **kwargs)


class VideoCopywritingFrameEvidenceMixin(
    VideoCopywritingFrameMessagesMixin,
    VideoCopywritingFrameSelectionMixin,
    VideoCopywritingFrameExtractionMixin,
    VideoCopywritingFrameVisualEmbeddingsMixin,
):
    pass

# -*- coding: utf-8 -*-
"""Optional full-sensing engines and version markers."""

from __future__ import annotations

try:
    from full_sensing_local_models import (
        LOCAL_SENSING_VERSION,
        SEMANTIC_VISION_VERSION,
        SPEAKER_TRACK_VERSION,
        SemanticVisionEngine,
        SpeakerTrackEngine,
        build_event_timeline_nodes,
        build_story_structure_card,
        cosine_distance as local_sensing_cosine_distance,
    )
except Exception:
    LOCAL_SENSING_VERSION = "local-sensing-unavailable"
    SEMANTIC_VISION_VERSION = "semantic-vision-unavailable"
    SPEAKER_TRACK_VERSION = "speaker-track-unavailable"
    SemanticVisionEngine = None
    SpeakerTrackEngine = None
    build_event_timeline_nodes = None
    build_story_structure_card = None
    local_sensing_cosine_distance = None

try:
    from full_sensing_story_track import (
        FINAL_STORY_TRACK_VERSION,
        build_final_story_track,
    )
except Exception:
    FINAL_STORY_TRACK_VERSION = "final-story-track-unavailable"
    build_final_story_track = None

try:
    from full_sensing_writing_event_track import (
        WRITING_EVENT_TRACK_VERSION,
        build_writing_event_track,
    )
except Exception:
    WRITING_EVENT_TRACK_VERSION = "writing-event-track-unavailable"
    build_writing_event_track = None

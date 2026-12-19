# -*- coding: utf-8 -*-
"""Video copywriting subtitle evidence mixins."""

from __future__ import annotations

from shuying_app.features.video_copywriting.media_subtitles_cleaning import (
    VideoCopywritingMediaSubtitlesCleaningMixin,
)
from shuying_app.features.video_copywriting.media_subtitles_extract import (
    VideoCopywritingMediaSubtitlesExtractMixin,
)
from shuying_app.features.video_copywriting.media_subtitles_resources import (
    VideoCopywritingMediaSubtitlesResourcesMixin,
    configure_video_copywriting_media_subtitles_resources_dependencies,
)
from shuying_app.features.video_copywriting.media_subtitles_srt import (
    VideoCopywritingMediaSubtitlesSrtMixin,
)


def configure_video_copywriting_media_subtitles_dependencies(**deps):
    configure_video_copywriting_media_subtitles_resources_dependencies(**deps)


class VideoCopywritingMediaSubtitlesMixin(
    VideoCopywritingMediaSubtitlesExtractMixin,
    VideoCopywritingMediaSubtitlesSrtMixin,
    VideoCopywritingMediaSubtitlesResourcesMixin,
    VideoCopywritingMediaSubtitlesCleaningMixin,
):
    pass

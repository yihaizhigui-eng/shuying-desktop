# -*- coding: utf-8 -*-
"""Automatic research entrypoint owned by the selected-work workflow."""

from __future__ import annotations

from typing import Any

from shuying_app.services.story_evidence_policy import collect_story_research_with_policy


def collect_selected_research(
    host: Any,
    movie_name: str,
    source_text: str,
    *,
    segment_mode: bool = False,
    source_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return collect_story_research_with_policy(
        host,
        movie_name,
        source_text=source_text,
        scope="selected",
        segment_mode=segment_mode,
        source_identity=source_identity,
        require_structured_synopsis=True,
        source_label="用户原稿",
    )

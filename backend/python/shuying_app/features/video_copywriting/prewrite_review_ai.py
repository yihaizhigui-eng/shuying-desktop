# -*- coding: utf-8 -*-
"""Video copywriting role review AI prompt and parser."""

from __future__ import annotations

import re
from pathlib import Path


class VideoCopywritingPrewriteReviewAIMixin:
    def get_video_copywriting_role_lookup_title(self, chat_context=None):
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        movie_name = str(chat_context.get("movie_name") or self.get_movie_name() or "").strip()
        if movie_name and movie_name not in {"[电影名字]", "电影名字", "未填写"}:
            return movie_name
        video_path = str(chat_context.get("video_path") or self.video_copywriting_video_path.get().strip() or "").strip()
        source = Path(video_path).stem
        source = re.sub(r"[-_（(]?(?:字幕|对白|解说|文案|cut|clip|1080p|720p|4k).*$", "", source, flags=re.IGNORECASE).strip()
        return source


    def normalize_video_copywriting_review_roles(self, roles):
        result = []
        for role in roles or []:
            role = self.strip_dialogue_marker_word(role)
            role = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9·・]", "", str(role or ""))
            if not role or len(role) > 12 or self.is_unknown_dialogue_role(role):
                continue
            if role not in result:
                result.append(role)
        return result[:32]

# -*- coding: utf-8 -*-
"""Public URL resolution for video-copywriting bucket objects."""

from __future__ import annotations

import os
import re


def configure_bucket_proxy_route_urls_dependencies(**deps):
    _ = deps


class VideoCopywritingBucketProxyRouteUrlsMixin:
    def iter_video_copywriting_ai_public_bucket_base_urls(self, settings=None):
        settings = settings or self.get_bucket_proxy_effective_settings() or {}
        sources = []
        bucket_name = str((settings or {}).get("bucket_name") or "").strip()
        region_id = str((settings or {}).get("region_id") or "").strip()
        if bucket_name and region_id:
            sources.extend(
                [
                    f"https://{bucket_name}.tos-s3-{region_id}.volces.com",
                    f"https://{bucket_name}.tos-{region_id}.volces.com",
                ]
            )
        sources.append(os.environ.get("SHUYING_BUCKET_PUBLIC_IMAGE_BASE_URL", ""))
        for key in (
            "ai_public_base_url",
            "public_base_url",
            "public_url_base",
            "cdn_base_url",
            "image_cdn_base_url",
        ):
            sources.append(str((settings or {}).get(key) or ""))

        seen = set()
        for source in sources:
            for raw_part in re.split(r"[\s,;，；]+", str(source or "").strip()):
                part = raw_part.strip()
                if not part:
                    continue
                if not re.match(r"^https?://", part, flags=re.I):
                    part = "https://" + part
                part = part.rstrip("/")
                key = part.lower()
                if key in seen:
                    continue
                seen.add(key)
                yield part

    def get_video_copywriting_ai_public_bucket_base_url(self, settings=None):
        return next(self.iter_video_copywriting_ai_public_bucket_base_urls(settings), "")

    def build_video_copywriting_ai_bucket_public_url(self, signed_url, object_key="", settings=None):
        _ = object_key, settings
        return str(signed_url or "").strip()

    def resolve_video_copywriting_ai_bucket_video_url(
        self,
        signed_url,
        object_key="",
        settings=None,
        validate_public=True,
    ):
        signed_url = str(signed_url or "").strip()
        _ = object_key, settings, validate_public
        # The query string is part of the customer's object-store
        # authorization.  Video requests must preserve the SDK-issued URL
        # byte-for-byte instead of deriving a public or unsigned variant.
        return signed_url, False, ""

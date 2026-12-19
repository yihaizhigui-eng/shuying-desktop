# -*- coding: utf-8 -*-
"""Video copywriting bucket proxy public URL routes."""

from __future__ import annotations

from shuying_app.features.video_copywriting.bucket_proxy_route_urls import (
    VideoCopywritingBucketProxyRouteUrlsMixin,
    configure_bucket_proxy_route_urls_dependencies,
)

def configure_bucket_proxy_routes_dependencies(**deps):
    configure_bucket_proxy_route_urls_dependencies(**deps)

class VideoCopywritingBucketProxyRoutesMixin(
    VideoCopywritingBucketProxyRouteUrlsMixin,
):
    pass

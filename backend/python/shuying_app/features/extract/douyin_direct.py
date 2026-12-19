# -*- coding: utf-8 -*-
"""Resolve and download public Douyin videos through the web detail API."""

from __future__ import annotations

import ctypes
import errno
import gzip
import hashlib
import http.cookiejar
import json
import os
import re
import shutil
import ssl
import subprocess
import threading
import time
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from shuying_app.features.extract.douyin_abogus import generate_a_bogus
from shuying_app.features.extract.download_engines import sanitize_download_stem
from shuying_app.features.extract.douyin_guest_session import create_ms_token, create_ttwid
from shuying_app.services.tls_context import (
    get_https_context,
    is_transient_network_error,
    open_verified_url,
    run_with_network_retries,
)


DOUYIN_MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.5 Mobile/15E148 Safari/604.1"
)

DOUYIN_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/130.0.0.0 Safari/537.36 Edg/130.0.0.0"
)

DOUYIN_DETAIL_ENDPOINT = "https://www.douyin.com/aweme/v1/web/aweme/detail/"
DOUYIN_NETWORK_MAX_ATTEMPTS = 3
DOUYIN_NETWORK_RETRY_DELAYS = (0.8, 1.6)
DOUYIN_SHARE_PAGE_ATTEMPTS = 3
DOUYIN_SHARE_PAGE_RETRY_DELAY_SECONDS = 0.8
DOUYIN_PARALLEL_DOWNLOAD_WORKERS = 32
DOUYIN_PARALLEL_LARGE_DOWNLOAD_WORKERS = 32
DOUYIN_PARALLEL_LARGE_FILE_BYTES = 256 * 1024 * 1024
DOUYIN_CANDIDATE_PROBE_BYTES = 512 * 1024
DOUYIN_SINGLE_STREAM_READ_BYTES = 256 * 1024
# Keep each normal range at least as large as the probe sample.  For
# smaller media, connection setup and range-file assembly dominate the
# transfer, so one complete range request is faster and still fully checked.
DOUYIN_PARALLEL_MIN_FILE_BYTES = 8 * 1024 * 1024
# Cap each range segment so large files feed a dynamic queue across the
# worker pool instead of letting 1-2 throttled TCP sockets hold 16+ MiB
# tails while 30 finished workers sit idle.
DOUYIN_PARALLEL_MAX_SEGMENT_BYTES = 4 * 1024 * 1024
DOUYIN_PARALLEL_SOCKET_TIMEOUT_SECONDS = 15
DOUYIN_SLOW_STREAM_WINDOW_SECONDS = 6.0
DOUYIN_SLOW_STREAM_MIN_BPS = 96 * 1024
DOUYIN_SLOW_STREAM_MAX_RECONNECTS = 4
DOUYIN_STALE_STAGING_MAX_AGE_SECONDS = 2 * 3600
DOUYIN_CANDIDATE_PROBE_LIMIT = 8
DOUYIN_CANDIDATE_PROBE_WORKERS = 4
# Candidate probing is only a selection aid.  It must not consume the full
# media-download timeout or retry every slow mirror before the real download
# can start.  The selected candidate still gets the normal bounded retries.
DOUYIN_CANDIDATE_PROBE_TIMEOUT_SECONDS = 5
DOUYIN_CANDIDATE_PROBE_MAX_ATTEMPTS = 1
# A small share of Douyin media CDN edge nodes behind one hostname (observed on
# v11-cold-src.douyinvod.com) still present an expired leaf certificate while
# the other nodes present a valid one.  Parallel range downloads open dozens of
# connections, so one of them almost always lands on a stale node.  The expired
# certificate is never accepted; the verified TLS handshake is simply retried
# on a fresh socket so load balancing routes to a healthy edge node.
DOUYIN_CANDIDATE_PROBE_STALE_CERT_RETRIES = 2
DOUYIN_CDN_STALE_CERT_RETRIES = 6
DOUYIN_CDN_STALE_CERT_RETRY_DELAY_SECONDS = 0.15
_X509_V_ERR_CERT_HAS_EXPIRED = 10


class DouyinSessionRejectedError(RuntimeError):
    """Douyin rejected an otherwise present session without exposing secrets."""


def _is_stale_cdn_certificate_error(error) -> bool:
    """Return whether a verified TLS handshake failed solely on an expired certificate.

    Other verification failures (unknown issuer, self-signed certificate,
    hostname mismatch, ...) are never treated as retryable.
    """
    pending = [error]
    seen = set()
    while pending:
        current = pending.pop(0)
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            verify_code = getattr(current, "verify_code", None)
            if isinstance(verify_code, int) and not isinstance(verify_code, bool):
                return verify_code == _X509_V_ERR_CERT_HAS_EXPIRED
            message = str(getattr(current, "verify_message", "") or current).lower()
            return "certificate has expired" in message
        for candidate in (
            getattr(current, "reason", None),
            getattr(current, "__cause__", None),
            getattr(current, "__context__", None),
        ):
            if candidate is not None:
                pending.append(candidate)
    return False


def _open_verified_media_url(
    request: urllib.request.Request,
    *,
    timeout: float | int | None = None,
    max_stale_cert_retries: int | None = None,
    stop_event: threading.Event | None = None,
    sleep: Callable[[float], None] = time.sleep,
):
    """Open a verified media CDN URL, reconnecting if an edge node presents an expired cert."""
    retry_limit = DOUYIN_CDN_STALE_CERT_RETRIES if max_stale_cert_retries is None else max(0, int(max_stale_cert_retries))
    stale_cert_retries = 0
    while True:
        if stop_event is not None and stop_event.is_set():
            raise RuntimeError("parallel download stopped")
        try:
            return open_verified_url(request, timeout=timeout)
        except Exception as error:
            if stale_cert_retries >= retry_limit or not _is_stale_cdn_certificate_error(error):
                raise
            stale_cert_retries += 1
            if DOUYIN_CDN_STALE_CERT_RETRY_DELAY_SECONDS > 0:
                sleep(DOUYIN_CDN_STALE_CERT_RETRY_DELAY_SECONDS)


@dataclass(frozen=True)
class DouyinGuestSession:
    cookie_header: str
    user_agent: str


@dataclass(frozen=True)
class DouyinResolvedVideo:
    page_url: str
    aweme_id: str
    title: str
    video_id: str
    width: int
    height: int
    duration_ms: int
    candidate_urls: tuple[str, ...]
    user_agent: str = DOUYIN_DESKTOP_UA
    cookie_header: str = ""
    audio_candidate_urls: tuple[str, ...] = ()
    # Browser captures may contain several bitrates in arbitrary player
    # order; when set, the largest verified source is downloaded first.
    prefer_largest_source: bool = False


def is_douyin_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(str(url or ""))
    host = parsed.netloc.lower()
    return (
        host == "douyin.com"
        or host.endswith(".douyin.com")
        or host == "iesdouyin.com"
        or host.endswith(".iesdouyin.com")
    )


def resolve_douyin_public_video(
    url: str,
    quality: str = "best",
    timeout: int = 20,
    session_context: object | None = None,
    anonymous_context: dict | None = None,
) -> DouyinResolvedVideo:
    if session_context is not None:
        raise ValueError("述影已停用抖音账号登录链路，公开视频无需登录。")
    if anonymous_context is not None and not isinstance(anonymous_context, dict):
        raise ValueError("抖音匿名网页上下文格式不正确，任务未启动。")
    user_agent = DOUYIN_DESKTOP_UA
    if anonymous_context is not None:
        page_url = str(anonymous_context.get("pageUrl") or "").strip()
        if not is_douyin_url(page_url) or _is_douyin_home_page(page_url):
            raise RuntimeError("抖音匿名网页验证没有返回有效的视频页面地址。")
        browser_user_agent = str(anonymous_context.get("userAgent") or "").strip()
        if browser_user_agent and len(browser_user_agent) <= 500 and not re.search(r"[\x00-\x1F\x7F]", browser_user_agent):
            user_agent = browser_user_agent
        cookie_jar = http.cookiejar.CookieJar()
    else:
        cookie_jar, opener = _build_douyin_opener()
        use_fast_share = (
            getattr(opener, "_shuying_real_opener", None) is True
            and getattr(_fetch_douyin_page, "_shuying_real_fetch", None) is True
        )
        seeded_share_cookie = False
        if use_fast_share:
            seeded_share_cookie = _seed_cached_iesdouyin_ttwid(cookie_jar)
        if use_fast_share and seeded_share_cookie:
            direct_aweme_id = _parse_aweme_id(url)
            if direct_aweme_id:
                page_url = str(url)
                html_text = ""
            else:
                redirect_url = _peek_short_link_redirect(
                    url, timeout=timeout, cookie_jar=cookie_jar, user_agent=DOUYIN_MOBILE_UA
                )
                if redirect_url and (_is_douyin_home_page(redirect_url) or _parse_aweme_id(redirect_url)):
                    page_url = redirect_url
                    html_text = ""
                else:
                    page_url, html_text = _fetch_douyin_page(
                        url, timeout=timeout, opener=opener, user_agent=DOUYIN_MOBILE_UA
                    )
                    _save_cached_iesdouyin_ttwid(cookie_jar)
        else:
            page_url, html_text = _fetch_douyin_page(url, timeout=timeout, opener=opener, user_agent=DOUYIN_MOBILE_UA)
            if use_fast_share:
                _save_cached_iesdouyin_ttwid(cookie_jar)
    if _is_douyin_home_page(page_url):
        raise RuntimeError("抖音短链没有跳到视频页，可能链接已失效或复制不完整")

    aweme_id = _parse_aweme_id(page_url) or _parse_aweme_id(url)
    if not aweme_id and anonymous_context is not None:
        context_aweme_id = str(anonymous_context.get("awemeId") or "").strip()
        if re.fullmatch(r"\d{10,30}", context_aweme_id):
            aweme_id = context_aweme_id
    if not aweme_id:
        raise RuntimeError("抖音链接中没有找到作品编号，请确认这是公开的视频链接")

    if anonymous_context is not None:
        browser_cookie_header = _merge_cookie_headers(
            _cookie_header_from_jar(cookie_jar),
            anonymous_context.get("cookieHeader") if isinstance(anonymous_context, dict) else "",
        )
        session = DouyinGuestSession(cookie_header=browser_cookie_header, user_agent=user_agent)
        item = _item_from_anonymous_browser_context(anonymous_context, aweme_id)
    else:
        item = _extract_public_page_item(html_text, aweme_id)
        if item is None:
            share_url = f"https://www.iesdouyin.com/share/video/{aweme_id}"
            # The share page occasionally returns a variant without the
            # embedded work data.  It is the only anonymous source that still
            # works reliably, so retry it briefly before the signed detail API
            # (which Douyin currently rejects for anonymous visitors).
            for share_attempt in range(DOUYIN_SHARE_PAGE_ATTEMPTS):
                if share_attempt:
                    if share_attempt == 1 and use_fast_share and seeded_share_cookie:
                        _clear_cached_iesdouyin_ttwid()
                        try:
                            _fetch_douyin_page(url, timeout=timeout, opener=opener, user_agent=DOUYIN_MOBILE_UA)
                            _save_cached_iesdouyin_ttwid(cookie_jar)
                        except Exception:
                            time.sleep(DOUYIN_SHARE_PAGE_RETRY_DELAY_SECONDS)
                    else:
                        time.sleep(DOUYIN_SHARE_PAGE_RETRY_DELAY_SECONDS)
                share_page_url, share_html = _fetch_douyin_page(
                    share_url, timeout=timeout, opener=opener, user_agent=DOUYIN_MOBILE_UA
                )
                if use_fast_share:
                    _save_cached_iesdouyin_ttwid(cookie_jar)
                item = _extract_public_page_item(share_html, aweme_id)
                if item is not None:
                    page_url = share_page_url
                    break
        if item is not None:
            # Avoid the external ttwid registration round-trip when the public
            # share page already supplied the full work payload.
            session = DouyinGuestSession(
                cookie_header=_cookie_header_from_jar(cookie_jar),
                user_agent=user_agent,
            )
        else:
            session = _public_session(cookie_jar, user_agent=user_agent, timeout=timeout)
            item = _fetch_aweme_detail(aweme_id, page_url, session, timeout=timeout)
    video = item.get("video") if isinstance(item, dict) else {}
    video = video if isinstance(video, dict) else {}

    aweme_id = str(item.get("aweme_id") or aweme_id).strip()
    title = str(item.get("desc") or "").strip()
    width = _safe_int(video.get("width"))
    height = _safe_int(video.get("height"))
    duration_ms = _safe_int(video.get("duration"))

    page_candidates = _collect_video_urls(video)
    audio_candidates = _collect_audio_urls(item, video)
    video_id = _pick_video_id(video, page_candidates, "")
    # 1080P is the UI default, not a promise that every work has a 1080P
    # source.  When the public work itself is smaller, keep the best source
    # returned by Douyin instead of manufacturing a 1080P failure.
    requested_quality = str(quality or "best").strip().lower()
    effective_quality = "best" if requested_quality == "1080p" and max(width, height) < 1080 else quality
    candidates = _build_candidate_urls(page_candidates, video_id, effective_quality)
    if not candidates:
        raise RuntimeError("抖音作品详情没有返回可下载的视频地址")

    return DouyinResolvedVideo(
        page_url=page_url,
        aweme_id=aweme_id,
        title=title,
        video_id=video_id,
        width=width,
        height=height,
        duration_ms=duration_ms,
        candidate_urls=tuple(candidates),
        user_agent=session.user_agent,
        cookie_header=session.cookie_header,
        audio_candidate_urls=tuple(audio_candidates),
        prefer_largest_source=anonymous_context is not None
        and str(effective_quality or "best").strip().lower() in {"best", "1080p", "original", "原始清晰度"},
    )


def download_resolved_douyin_video(
    resolved: DouyinResolvedVideo,
    output_dir: Path,
    index: int,
    total: int,
    progress_callback: Callable[[int, int], None] | None = None,
    diagnostic_callback: Callable[[dict], None] | None = None,
    phase_callback: Callable[[str, float], None] | None = None,
    ffmpeg: str | Path | None = None,
    timeout: int = 45,
    preselected_candidates: list[dict] | None = None,
) -> str:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    _cleanup_stale_staging_dirs(output_dir)
    staging_root = _staging_root_dir()
    _cleanup_stale_staging_dirs(staging_root)
    output_path = _unique_path(output_dir / f"{_build_save_stem(resolved, index, total)}.mp4")
    errors: list[str] = []
    candidates = list(preselected_candidates) if preselected_candidates else _select_download_candidates(
        resolved.candidate_urls,
        resolved.page_url,
        timeout,
        user_agent=getattr(resolved, "user_agent", DOUYIN_DESKTOP_UA),
        cookie_header=getattr(resolved, "cookie_header", ""),
        prefer_largest=bool(getattr(resolved, "prefer_largest_source", False)),
    )
    # Keep all partial ranges, audio downloads and mux outputs in the system
    # staging folder rather than inside the user's Desktop/export directory.
    # On Windows, dot-prefixed folders inside output_dir are visible and sort
    # to the top of Explorer.  Only the verified final MP4 is published.
    with tempfile.TemporaryDirectory(
        prefix=".shuying-douyin-",
        dir=str(staging_root),
        ignore_cleanup_errors=True,
    ) as staging_dir:
        staging_path = Path(staging_dir) / "video.mp4"
        for attempt, candidate in enumerate(candidates, start=1):
            range_plan = dict(candidate["rangePlan"])
            transfer_mode = str(range_plan.get("transferMode") or "").strip().lower()
            if not transfer_mode:
                transfer_mode = "parallel" if range_plan.get("supported") is True else "single"
            tested_url = range_plan.get("finalUrl")
            candidate_url = str(tested_url or candidate["url"]).strip()
            if not candidate_url.lower().startswith("https://"):
                candidate_url = str(candidate["url"])
            total_plan_bytes = int(range_plan.get("total") or 0)
            worker_count = (
                _parallel_worker_count(total_plan_bytes, len(_parallel_download_ranges(total_plan_bytes)))
                if transfer_mode == "parallel" and range_plan.get("supported") is True
                else 1
            )
            if diagnostic_callback:
                diagnostic_callback(
                    {
                        "attempt": attempt,
                        "candidateCount": len(resolved.candidate_urls),
                        "eligibleCandidateCount": len(candidates),
                        "host": str(range_plan.get("host") or ""),
                        "rangeSupported": range_plan.get("supported") is True,
                        "transferMode": transfer_mode,
                        "parallelWorkers": worker_count,
                        "probeElapsedMs": int(range_plan.get("elapsedMs") or 0),
                        "probeBytesPerSecond": int(range_plan.get("bytesPerSecond") or 0),
                        "totalBytes": int(range_plan.get("total") or 0),
                    }
                )
            try:
                staging_path.unlink(missing_ok=True)
                _download_binary(
                    candidate_url,
                    staging_path,
                    resolved.page_url,
                    progress_callback,
                    timeout=timeout,
                    user_agent=getattr(resolved, "user_agent", DOUYIN_DESKTOP_UA),
                    range_plan=range_plan,
                    cookie_header=getattr(resolved, "cookie_header", ""),
                )
                audio_urls = tuple(getattr(resolved, "audio_candidate_urls", ()) or ())
                if audio_urls:
                    if not ffmpeg:
                        raise RuntimeError("抖音作品返回了独立音频流，但下载器没有配置 FFmpeg，任务未完成")
                    _download_and_merge_audio(
                        audio_urls,
                        staging_path,
                        resolved.page_url,
                        Path(ffmpeg),
                        timeout=timeout,
                        user_agent=getattr(resolved, "user_agent", DOUYIN_DESKTOP_UA),
                        cookie_header=getattr(resolved, "cookie_header", ""),
                        phase_callback=phase_callback,
                    )
                elif phase_callback:
                    phase_callback("finalizing", 1.0)
                _publish_staged_video(staging_path, output_path)
                return str(output_path.resolve())
            except Exception as error:
                errors.append(str(error))
                _cleanup_temp_file(staging_path)
                try:
                    staging_path.unlink(missing_ok=True)
                except OSError:
                    pass
    compact = "；".join(item for item in errors[-3:] if item)
    raise RuntimeError(f"抖音视频下载失败：{compact or '没有生成视频文件'}")


def use_captured_douyin_video(context: dict, output_dir: Path, index: int, total: int) -> str:
    captured = Path(str(context.get("capturedPath") or "")).resolve()
    if not captured.is_file() or captured.stat().st_size <= 0:
        raise RuntimeError("抖音浏览器没有生成可用的视频文件")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    target = _unique_path(output_dir / f"{_build_save_stem(DouyinResolvedVideo('', '', str(context.get('title') or 'douyin'), '', 0, 0, 0, (), ''), index, total)}.mp4")
    shutil.copyfile(captured, target)
    try:
        captured.unlink()
    except OSError:
        pass
    return str(target.resolve())


def _url_quality_tier_ratio(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    if not (host == "snssdk.com" or host.endswith(".snssdk.com")):
        return ""
    if "/aweme/v1/play/" not in parsed.path:
        return ""
    ratios = urllib.parse.parse_qs(parsed.query).get("ratio") or []
    return str(ratios[0] or "").strip().lower() if ratios else ""


def _is_unique_top_quality_tier(urls: list[str]) -> bool:
    if len(urls) < 2:
        return False
    top_ratio = _url_quality_tier_ratio(urls[0])
    if not top_ratio:
        return False
    return all(_url_quality_tier_ratio(other) != top_ratio for other in urls[1:])


def _select_download_candidates(
    candidate_urls: Iterable[str],
    referer: str,
    timeout: int,
    user_agent: str = DOUYIN_DESKTOP_UA,
    cookie_header: str = "",
    prefer_largest: bool = False,
) -> list[dict]:
    urls = list(dict.fromkeys(str(url or "").strip() for url in candidate_urls if str(url or "").strip()))
    urls = urls[:DOUYIN_CANDIDATE_PROBE_LIMIT]
    if not urls:
        raise RuntimeError("抖音作品没有可测速的视频地址")

    results: list[dict] = []
    probe_timeout = min(float(timeout), float(DOUYIN_CANDIDATE_PROBE_TIMEOUT_SECONDS))

    def probe(index: int, url: str) -> dict:
        try:
            return {
                "index": index,
                "url": url,
                "rangePlan": _probe_download_candidate(url, referer, probe_timeout, user_agent=user_agent, cookie_header=cookie_header),
            }
        except Exception as error:
            return {"index": index, "url": url, "error": str(error)[:180]}

    # Public share resolution produces ordered quality tiers
    # (1080p -> 720p -> 540p -> 480p -> un-ratioed fallback).  Lower tiers have
    # different byte lengths/hashes and are discarded whenever the top tier is
    # healthy, so probe the requested top tier first and start downloading
    # immediately instead of waiting on 4 discarded fallback probes.
    if not prefer_largest and _is_unique_top_quality_tier(urls):
        first = probe(0, urls[0])
        first_plan = first.get("rangePlan")
        if (
            isinstance(first_plan, dict)
            and first_plan.get("supported") is True
            and int(first_plan.get("total") or 0) > 0
            and str(first_plan.get("sampleHash") or "")
        ):
            total = int(first_plan.get("total") or 0)
            first_plan["transferMode"] = "parallel" if total >= DOUYIN_PARALLEL_MIN_FILE_BYTES else "single"
            return [first]
        results.append(first)
        remaining_urls = list(enumerate(urls[1:], start=1))
    else:
        remaining_urls = list(enumerate(urls))

    if remaining_urls:
        with ThreadPoolExecutor(max_workers=max(1, min(DOUYIN_CANDIDATE_PROBE_WORKERS, len(remaining_urls)))) as executor:
            futures = [executor.submit(probe, index, url) for index, url in remaining_urls]
            for future in as_completed(futures):
                results.append(future.result())
    results.sort(key=lambda item: int(item["index"]))

    valid = [
        item
        for item in results
        if isinstance(item.get("rangePlan"), dict)
        and int(item["rangePlan"].get("total") or 0) > 0
        and str(item["rangePlan"].get("sampleHash") or "")
    ]
    if not valid:
        details = "；".join(str(item.get("error") or "测速失败") for item in results[-3:])
        raise RuntimeError(f"抖音候选视频源测速失败：{details}")

    primary = valid[0]["rangePlan"]
    if prefer_largest:
        primary = max(valid, key=lambda item: (int(item["rangePlan"]["total"]), -int(item["index"])))["rangePlan"]
    primary_identity = (int(primary["total"]), str(primary["sampleHash"]))
    matching = [
        item
        for item in valid
        if (int(item["rangePlan"]["total"]), str(item["rangePlan"]["sampleHash"])) == primary_identity
    ]
    matching.sort(
        key=lambda item: (
            item["rangePlan"].get("supported") is not True,
            -int(item["rangePlan"].get("bytesPerSecond") or 0),
            int(item["index"]),
        )
    )
    for item_index, item in enumerate(matching):
        plan = item["rangePlan"]
        total = int(plan.get("total") or 0)
        # A short normal-stream sample is not a reliable prediction for a
        # complete Douyin file: the CDN may serve the first few MiB from cache
        # and throttle the rest.  Use the range capability we have already
        # verified for every large file, with enough workers to match mature
        # downloaders.  Small files avoid connection setup and use one stream.
        if plan.get("supported") is True and total >= DOUYIN_PARALLEL_MIN_FILE_BYTES:
            plan["transferMode"] = "parallel"
        else:
            plan["transferMode"] = "single"
    return matching


def _probe_download_candidate(
    url: str,
    referer: str,
    timeout: int,
    user_agent: str = DOUYIN_DESKTOP_UA,
    cookie_header: str = "",
) -> dict[str, int | bool | str]:
    def probe_once() -> dict[str, int | bool | str]:
        requested_end = DOUYIN_CANDIDATE_PROBE_BYTES - 1
        request = _build_video_request(
            url,
            referer,
            {"Range": f"bytes=0-{requested_end}"},
            user_agent=user_agent,
            cookie_header=cookie_header,
        )
        started_at = time.perf_counter()
        with _open_verified_media_url(
            request,
            timeout=timeout,
            max_stale_cert_retries=DOUYIN_CANDIDATE_PROBE_STALE_CERT_RETRIES,
        ) as response:
            status = _response_status(response)
            content_type = str(response.headers.get("Content-Type") or "").lower()
            if "text/html" in content_type or "application/json" in content_type:
                raise RuntimeError("候选地址返回的不是视频内容")

            content_length = _safe_int(response.headers.get("Content-Length"))
            content_range = str(response.headers.get("Content-Range") or "").strip()
            range_match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+)", content_range, flags=re.IGNORECASE)
            supported = status == 206 and range_match is not None
            if status == 206 and not supported:
                raise RuntimeError("候选地址返回了不可信的 Content-Range")
            if status not in {200, 206}:
                raise RuntimeError(f"候选地址测速失败（HTTP {status or 'unknown'}）")

            if supported:
                start, end, total = (int(value) for value in range_match.groups())
                if start != 0 or end > requested_end or end >= total:
                    raise RuntimeError("候选地址返回的分段范围不匹配")
                expected_sample_bytes = end + 1
                if content_length and content_length != expected_sample_bytes:
                    raise RuntimeError("候选地址返回的分段长度不匹配")
            else:
                total = content_length
                expected_sample_bytes = min(DOUYIN_CANDIDATE_PROBE_BYTES, total or DOUYIN_CANDIDATE_PROBE_BYTES)

            chunks: list[bytes] = []
            sampled = 0
            while sampled < expected_sample_bytes:
                chunk = response.read(min(64 * 1024, expected_sample_bytes - sampled))
                if not chunk:
                    break
                chunks.append(chunk)
                sampled += len(chunk)
            if sampled != expected_sample_bytes or total <= 0:
                raise RuntimeError("候选地址测速样本不完整")

            elapsed = max(time.perf_counter() - started_at, 0.001)
            sample = b"".join(chunks)
            final_host = urllib.parse.urlparse(str(response.geturl() or url)).hostname or ""
            return {
                "supported": supported,
                "reason": "range_supported" if supported else "range_not_honored",
                "total": total,
                "sampleBytes": sampled,
                "sampleHash": hashlib.sha256(sample).hexdigest(),
                "elapsedMs": int(elapsed * 1000),
                "bytesPerSecond": int(sampled / elapsed),
                "host": final_host.lower(),
                "finalUrl": str(response.geturl() or url),
            }

    return run_with_network_retries(
        probe_once,
        max_attempts=DOUYIN_CANDIDATE_PROBE_MAX_ATTEMPTS,
        retry_delays=(),
    )


_ANONYMOUS_SHARE_TTWID_LOCK = threading.Lock()
_ANONYMOUS_SHARE_TTWID_CACHE: tuple[float, http.cookiejar.Cookie] | None = None
DOUYIN_ANONYMOUS_SHARE_TTWID_TTL_SECONDS = 1800.0


def _seed_cached_iesdouyin_ttwid(cookie_jar: http.cookiejar.CookieJar) -> bool:
    with _ANONYMOUS_SHARE_TTWID_LOCK:
        entry = _ANONYMOUS_SHARE_TTWID_CACHE
    if not entry:
        return False
    saved_at, cookie = entry
    if time.time() - saved_at > DOUYIN_ANONYMOUS_SHARE_TTWID_TTL_SECONDS:
        _clear_cached_iesdouyin_ttwid()
        return False
    if hasattr(cookie, "is_expired") and cookie.is_expired():
        _clear_cached_iesdouyin_ttwid()
        return False
    cookie_jar.set_cookie(cookie)
    return True


def _save_cached_iesdouyin_ttwid(cookie_jar: http.cookiejar.CookieJar) -> None:
    global _ANONYMOUS_SHARE_TTWID_CACHE
    for cookie in cookie_jar:
        name = str(getattr(cookie, "name", "") or "").strip().lower()
        domain = str(getattr(cookie, "domain", "") or "").strip().lower()
        if name == "ttwid" and domain.endswith("iesdouyin.com"):
            with _ANONYMOUS_SHARE_TTWID_LOCK:
                _ANONYMOUS_SHARE_TTWID_CACHE = (time.time(), cookie)
            return


def _clear_cached_iesdouyin_ttwid() -> None:
    global _ANONYMOUS_SHARE_TTWID_CACHE
    with _ANONYMOUS_SHARE_TTWID_LOCK:
        _ANONYMOUS_SHARE_TTWID_CACHE = None


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

    def http_error_301(self, req, fp, code, msg, headers):
        return fp

    http_error_302 = http_error_303 = http_error_307 = http_error_308 = http_error_301


def _peek_short_link_redirect(
    url: str,
    timeout: int,
    cookie_jar: http.cookiejar.CookieJar,
    user_agent: str = DOUYIN_MOBILE_UA,
) -> str:
    """Resolve a short link's Location header without downloading the intermediate HTML."""
    opener = urllib.request.build_opener(
        _NoRedirectHandler(),
        urllib.request.HTTPCookieProcessor(cookie_jar),
        urllib.request.HTTPSHandler(context=get_https_context()),
    )
    request = urllib.request.Request(
        str(url),
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    try:
        with opener.open(request, timeout=min(float(timeout), 6.0)) as response:
            location = str(response.headers.get("Location") or "").strip()
    except Exception:
        return ""
    if not location:
        return ""
    return urllib.parse.urljoin(str(url), location)


def _build_douyin_opener() -> tuple[http.cookiejar.CookieJar, urllib.request.OpenerDirector]:
    cookie_jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(cookie_jar),
        urllib.request.HTTPSHandler(context=get_https_context()),
    )
    setattr(opener, "_shuying_real_opener", True)
    return cookie_jar, opener


def _fetch_douyin_page(
    url: str,
    timeout: int,
    opener: urllib.request.OpenerDirector | None = None,
    user_agent: str = DOUYIN_DESKTOP_UA,
) -> tuple[str, str]:
    if opener is None:
        _cookie_jar, opener = _build_douyin_opener()
    request = urllib.request.Request(
        str(url),
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip",
        },
    )
    def request_once() -> tuple[str, str]:
        with opener.open(request, timeout=timeout) as response:
            page_url = response.geturl()
            raw = response.read()
            encoding = str(getattr(response, "headers", {}).get("Content-Encoding") or "").lower()
            if encoding == "gzip" and raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
        return page_url, raw.decode("utf-8", errors="replace")

    return run_with_network_retries(
        request_once,
        max_attempts=DOUYIN_NETWORK_MAX_ATTEMPTS,
        retry_delays=DOUYIN_NETWORK_RETRY_DELAYS,
    )


setattr(_fetch_douyin_page, "_shuying_real_fetch", True)


def _extract_public_page_item(html_text: str, aweme_id: str) -> dict | None:
    """Read the public page's embedded work data before calling the detail API."""
    source = str(html_text or "")
    marker = re.search(r"window\._ROUTER_DATA\s*=\s*", source)
    payload = None
    if marker:
        start = source.find("{", marker.end())
        if start >= 0:
            depth = 0
            in_string = False
            escaped = False
            end = -1
            for position in range(start, len(source)):
                char = source[position]
                if in_string:
                    if escaped:
                        escaped = False
                    elif char == "\\":
                        escaped = True
                    elif char == '"':
                        in_string = False
                    continue
                if char == '"':
                    in_string = True
                elif char == "{":
                    depth += 1
                elif char == "}":
                    depth -= 1
                    if depth == 0:
                        end = position + 1
                        break
            if end > start:
                try:
                    payload = json.loads(source[start:end])
                except (TypeError, ValueError):
                    payload = None
    if not isinstance(payload, dict):
        render_match = re.search(
            r'<script[^>]+id=["\']RENDER_DATA["\'][^>]*>(.*?)</script>',
            source,
            re.S,
        )
        if render_match:
            try:
                decoded = urllib.parse.unquote(render_match.group(1))
                payload = json.loads(decoded)
            except (TypeError, ValueError):
                payload = None
        else:
            payload = None
    if not isinstance(payload, dict):
        return None

    def walk(value):
        if isinstance(value, dict):
            if isinstance(value.get("aweme"), dict):
                return value["aweme"]
            item_list = value.get("item_list")
            if isinstance(item_list, list):
                for entry in item_list:
                    if isinstance(entry, dict) and isinstance(entry.get("video"), dict):
                        return entry
            if isinstance(value.get("video"), dict):
                return value
            for child in value.values():
                found = walk(child)
                if found is not None:
                    return found
        elif isinstance(value, list):
            for child in value:
                found = walk(child)
                if found is not None:
                    return found
        return None

    item = walk(payload)
    if not isinstance(item, dict) or not isinstance(item.get("video"), dict):
        return None
    found_id = str(item.get("aweme_id") or "").strip()
    if found_id and aweme_id and found_id != aweme_id:
        return None
    if not _collect_video_urls(item["video"]):
        return None
    return item


def _cookie_values(cookie_header: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for part in str(cookie_header or "").split(";"):
        name, separator, value = part.strip().partition("=")
        if not separator or not name or not value:
            continue
        values[name.casefold()] = value.strip()
    return values


def _cookie_header_from_jar(cookie_jar: http.cookiejar.CookieJar) -> str:
    pairs: list[str] = []
    for cookie in cookie_jar:
        name = str(getattr(cookie, "name", "") or "").strip()
        value = str(getattr(cookie, "value", "") or "").strip()
        if not name or not value or "=" in name or ";" in value or any(ord(char) < 0x20 for char in f"{name}{value}"):
            continue
        if hasattr(cookie, "is_expired") and cookie.is_expired():
            continue
        pairs.append(f"{name}={value}")
    return "; ".join(pairs)


def _merge_cookie_headers(*headers: str) -> str:
    order: list[str] = []
    values: dict[str, tuple[str, str]] = {}
    for header in headers:
        for part in str(header or "").split(";"):
            name, separator, value = part.strip().partition("=")
            if not separator or not name or not value or "=" in name or any(ord(char) < 0x20 for char in f"{name}{value}"):
                continue
            key = name.casefold()
            if key not in values:
                order.append(key)
            values[key] = (name, value.strip())
    return "; ".join(f"{values[key][0]}={values[key][1]}" for key in order)


def _public_session(
    cookie_jar: http.cookiejar.CookieJar,
    user_agent: str,
    timeout: int,
    anonymous_cookie_header: str = "",
) -> DouyinGuestSession:
    """Complete the public web protocol without an account login."""

    cookie_header = _merge_cookie_headers(
        _cookie_header_from_jar(cookie_jar),
        anonymous_cookie_header,
    )
    cookies = _cookie_values(cookie_header)
    if "ttwid" not in cookies:
        ttwid = create_ttwid(user_agent, timeout)
        cookie_header = _merge_cookie_headers(cookie_header, f"ttwid={ttwid}")
        cookies["ttwid"] = ttwid
    if "mstoken" not in cookies:
        ms_token = create_ms_token(user_agent, timeout)
        cookie_header = _merge_cookie_headers(cookie_header, f"msToken={ms_token}")
    return DouyinGuestSession(
        cookie_header=cookie_header,
        user_agent=user_agent,
    )


def _item_from_anonymous_browser_context(context: dict, aweme_id: str) -> dict:
    """Convert the one-task browser capture into the existing media shape."""

    media_urls: list[str] = []
    audio_urls: list[str] = []
    allowed_suffixes = (
        ".douyinvod.com",
        ".douyinpic.com",
        ".douyinstatic.com",
        ".byteimg.com",
        ".ibyteimg.com",
        ".snssdk.com",
    )
    for value in context.get("mediaUrls") if isinstance(context.get("mediaUrls"), list) else []:
        candidate = str(value or "").strip()
        parsed = urllib.parse.urlparse(candidate)
        if re.search(r"/uuu_(?:264|265)\.mp4(?:$|[?#])", candidate, re.I):
            continue
        is_audio = bool(re.search(r"media-audio|mime[_-]?type=audio", candidate, re.I))
        if (
            parsed.scheme.lower() == "https"
            and parsed.hostname
            and parsed.hostname.lower().endswith(allowed_suffixes)
            and (
                is_audio
                or re.search(r"media-video|mime[_-]?type=video(?:_mp4)?|/video/|\.(?:mp4|m4v|mov|webm)(?:$|[?#])|[?&]video(?:=|&|$)", candidate, re.I)
                or parsed.hostname.lower().endswith(".douyinvod.com")
            )
        ):
            target = audio_urls if is_audio else media_urls
            if candidate not in target:
                target.append(candidate)
    if not media_urls:
        raise DouyinSessionRejectedError("抖音匿名网页验证已完成，但页面没有返回可下载的视频资源。")
    title = str(context.get("title") or "").strip()
    return {
        "aweme_id": str(context.get("awemeId") or aweme_id).strip() or aweme_id,
        "desc": title,
        "video": {
            "width": _safe_int(context.get("width")),
            "height": _safe_int(context.get("height")),
            "duration": _safe_int(context.get("durationMs")),
            "play_addr": {"url_list": media_urls},
        },
        "audio_urls": audio_urls,
    }


def _fetch_aweme_detail(
    aweme_id: str,
    page_url: str,
    session: DouyinGuestSession,
    timeout: int,
) -> dict:
    def rejected_message(reason: str) -> str:
        return "当前链接暂时无法获取视频资源，请稍后重试。"

    try:
        def request_once() -> bytes:
            query = urllib.parse.urlencode(_signed_detail_query(aweme_id, session))
            request = urllib.request.Request(
                f"{DOUYIN_DETAIL_ENDPOINT}?{query}",
                headers={
                    "User-Agent": session.user_agent,
                    "Accept": "application/json, text/plain, */*",
                    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
                    "Referer": page_url or "https://www.douyin.com/",
                    "Cookie": session.cookie_header,
                },
            )
            with open_verified_url(request, timeout=timeout) as response:
                return response.read()

        raw = run_with_network_retries(
            request_once,
            max_attempts=DOUYIN_NETWORK_MAX_ATTEMPTS,
            retry_delays=DOUYIN_NETWORK_RETRY_DELAYS,
        )
    except urllib.error.HTTPError as error:
        error.close()
        if error.code in {401, 403, 429}:
            raise DouyinSessionRejectedError(rejected_message(f"HTTP {error.code}")) from error
        raise RuntimeError(f"抖音作品详情请求失败（HTTP {error.code}）") from error
    except Exception as error:
        raise RuntimeError(f"抖音作品详情请求失败：{error}") from error
    if not raw:
        raise DouyinSessionRejectedError(rejected_message("详情接口返回空内容"))
    try:
        payload = json.loads(raw.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("抖音作品详情返回了无法识别的数据") from error
    if not isinstance(payload, dict):
        raise RuntimeError("抖音作品详情格式不正确")
    status_code = _safe_int(payload.get("status_code"))
    if status_code:
        raise DouyinSessionRejectedError(rejected_message(f"平台状态 {status_code}"))
    item = payload.get("aweme_detail")
    if not isinstance(item, dict) or not isinstance(item.get("video"), dict):
        raise RuntimeError("抖音作品详情没有返回视频条目，作品可能已删除、设为私密或受地区限制")
    return item


def _signed_detail_query(aweme_id: str, session: DouyinGuestSession) -> dict[str, str]:
    version_match = re.search(r"(?:Edg|Chrome)/([0-9.]+)", session.user_agent)
    browser_version = version_match.group(1) if version_match else "130.0.0.0"
    browser_name = "Edge" if "Edg/" in session.user_agent else "Chrome"
    cookies = _cookie_values(session.cookie_header)
    params = {
        "device_platform": "webapp",
        "aid": "6383",
        "channel": "channel_pc_web",
        "pc_client_type": "1",
        "publish_video_strategy_type": "2",
        "pc_libra_divert": "Windows",
        "version_code": "290100",
        "version_name": "29.1.0",
        "cookie_enabled": "true",
        "screen_width": "1920",
        "screen_height": "1080",
        "browser_language": "zh-CN",
        "browser_platform": "Win32",
        "browser_name": browser_name,
        "browser_version": browser_version,
        "browser_online": "true",
        "engine_name": "Blink",
        "engine_version": browser_version,
        "os_name": "Windows",
        "os_version": "10",
        "cpu_core_num": "12",
        "device_memory": "8",
        "platform": "PC",
        "downlink": "10",
        "effective_type": "4g",
        "round_trip_time": "100",
        "aweme_id": str(aweme_id),
        "msToken": cookies.get("mstoken", ""),
    }
    unsigned_query = urllib.parse.urlencode(params)
    params["a_bogus"] = generate_a_bogus(unsigned_query, session.user_agent)
    return params


def _is_douyin_home_page(url: str) -> bool:
    parsed = urllib.parse.urlparse(str(url or ""))
    host = parsed.netloc.lower()
    path = parsed.path.rstrip("/").lower()
    return host.endswith("douyin.com") and path in {"", "/home"}


def _collect_video_urls(video: dict) -> list[str]:
    urls: list[str] = []

    def collect_from_addr(addr):
        if not isinstance(addr, dict):
            return
        url_list = addr.get("url_list")
        if isinstance(url_list, list):
            for item in url_list:
                _append_unique(urls, str(item or "").strip())

    for key in (
        "play_addr",
        "play_addr_h264",
        "play_addr_265",
        "play_addr_bytevc1",
        "download_addr",
    ):
        collect_from_addr(video.get(key))

    bit_rates = video.get("bit_rate")
    if isinstance(bit_rates, list):
        for entry in bit_rates:
            if isinstance(entry, dict):
                collect_from_addr(entry.get("play_addr"))
                collect_from_addr(entry.get("play_addr_h264"))
                collect_from_addr(entry.get("play_addr_265"))
    return urls


def _collect_audio_urls(item: dict, video: dict) -> list[str]:
    urls: list[str] = []

    def collect(value):
        if isinstance(value, dict):
            value = value.get("url_list")
        if isinstance(value, (list, tuple)):
            for candidate in value:
                text = str(candidate or "").strip()
                if text and text not in urls:
                    urls.append(text)

    collect(item.get("audio_urls") if isinstance(item, dict) else None)
    for key in ("audio", "audio_url", "music"):
        collect(item.get(key) if isinstance(item, dict) else None)
        collect(video.get(key) if isinstance(video, dict) else None)
    return [url for url in urls if re.search(r"media-audio|mime[_-]?type=audio", url, re.I)]


def _pick_video_id(video: dict, urls: Iterable[str], html_text: str) -> str:
    for value in (
        video.get("video_id"),
        video.get("vid"),
        (video.get("play_addr") or {}).get("uri") if isinstance(video.get("play_addr"), dict) else "",
    ):
        text = str(value or "").strip()
        if text:
            return text
    for url in urls:
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        video_id = str((query.get("video_id") or [""])[0]).strip()
        if video_id:
            return video_id
    match = re.search(r"video_id=([^&\"'\\]+)", html_text)
    return urllib.parse.unquote(match.group(1)) if match else ""


def _build_candidate_urls(page_urls: list[str], video_id: str, quality: str) -> list[str]:
    stable_urls: list[str] = []
    for url in page_urls:
        _append_unique(stable_urls, _to_no_watermark_play_url(url))
        _append_unique(stable_urls, url)

    quality_urls: list[str] = []
    if video_id:
        for ratio in _quality_ratios(quality):
            query = urllib.parse.urlencode({"line": "0", "ratio": ratio, "video_id": video_id})
            _append_unique(quality_urls, f"https://aweme.snssdk.com/aweme/v1/play/?{query}")

    ordered = [*quality_urls, *stable_urls] if quality in {"1080p", "720p", "480p"} else [*stable_urls, *quality_urls]
    candidates: list[str] = []
    for url in ordered:
        _append_unique(candidates, url)
    return candidates


def _quality_ratios(quality: str) -> tuple[str, ...]:
    value = str(quality or "").strip().lower()
    if value == "480p":
        return ("480p", "540p", "720p")
    if value == "720p":
        return ("720p", "540p", "480p")
    if value == "1080p":
        return ("1080p", "720p", "540p", "480p")
    return ("1080p", "720p", "540p", "480p")


def _to_no_watermark_play_url(url: str) -> str:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    path = parsed.path.replace("/playwm/", "/play/")
    query_items = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in {"logo_name", "watermark"}
    ]
    return urllib.parse.urlunparse(parsed._replace(path=path, query=urllib.parse.urlencode(query_items)))


def _download_binary(
    url: str,
    output_path: Path,
    referer: str,
    progress_callback: Callable[[int, int], None] | None,
    timeout: int,
    user_agent: str = DOUYIN_DESKTOP_UA,
    range_plan: dict[str, int | bool | str] | None = None,
    cookie_header: str = "",
    minimum_bytes: int = 64 * 1024,
) -> None:
    if range_plan is None:
        range_plan = _probe_range_download(url, referer, timeout, user_agent=user_agent)
    try:
        run_with_network_retries(
            lambda: _download_binary_once(url, output_path, referer, progress_callback, timeout, range_plan, user_agent, cookie_header, minimum_bytes),
            max_attempts=DOUYIN_NETWORK_MAX_ATTEMPTS,
            retry_delays=DOUYIN_NETWORK_RETRY_DELAYS,
        )
    except Exception:
        _cleanup_temp_file(output_path)
        raise


def _download_binary_once(
    url: str,
    output_path: Path,
    referer: str,
    progress_callback: Callable[[int, int], None] | None,
    timeout: int,
    range_plan: dict[str, int | bool | str] | None = None,
    user_agent: str = DOUYIN_DESKTOP_UA,
    cookie_header: str = "",
    minimum_bytes: int = 64 * 1024,
) -> None:
    temp_path = output_path.with_name(output_path.name + ".download")
    range_plan = range_plan if isinstance(range_plan, dict) else {}
    transfer_mode = str(range_plan.get("transferMode") or "").strip().lower()
    if not transfer_mode:
        transfer_mode = "parallel" if range_plan.get("supported") is True else "single"
    if transfer_mode == "parallel" and range_plan.get("supported") is True and int(range_plan.get("total") or 0) > 0:
        total_bytes = int(range_plan.get("total") or 0)
        _download_binary_parallel(url, temp_path, referer, total_bytes, progress_callback, timeout, user_agent, cookie_header)
        size = temp_path.stat().st_size if temp_path.exists() else 0
        if size != total_bytes:
            raise RuntimeError(f"downloaded size mismatch: expected {total_bytes}, got {size}")
        if size < minimum_bytes:
            raise RuntimeError(f"下载文件过小，可能不是视频：{size} 字节，地址：{url[:90]}")
        os.replace(temp_path, output_path)
        return

    request = _build_video_request(url, referer, user_agent=user_agent, cookie_header=cookie_header)
    with _open_verified_media_url(request, timeout=timeout) as response:
        content_type = str(response.headers.get("Content-Type") or "").lower()
        content_length = _safe_int(response.headers.get("Content-Length"))
        final_url = response.geturl()
        if "text/html" in content_type or "application/json" in content_type:
            sample = response.read(300).decode("utf-8", errors="replace")
            raise RuntimeError(f"返回的不是视频文件：{sample[:120]}")
        with temp_path.open("wb") as file_obj:
            downloaded = 0
            last_reported = 0.0
            while True:
                chunk = _read_available(response, DOUYIN_SINGLE_STREAM_READ_BYTES)
                if not chunk:
                    break
                file_obj.write(chunk)
                downloaded += len(chunk)
                now = time.time()
                if progress_callback and now - last_reported >= 0.35:
                    progress_callback(downloaded, content_length)
                    last_reported = now
            if progress_callback:
                progress_callback(downloaded, content_length)
        size = temp_path.stat().st_size if temp_path.exists() else 0
        if content_length > 0 and size < content_length:
            raise ConnectionResetError(
                f"single stream ended early: expected {content_length}, got {size}"
            )
        if size < minimum_bytes:
            raise RuntimeError(f"下载文件过小，可能不是视频：{size} 字节，地址：{final_url[:90]}")
    os.replace(temp_path, output_path)


def _download_and_merge_audio(
    audio_urls: Iterable[str],
    video_path: Path,
    referer: str,
    ffmpeg: Path,
    *,
    timeout: int,
    user_agent: str,
    cookie_header: str,
    phase_callback: Callable[[str, float], None] | None = None,
) -> None:
    candidates = _select_download_candidates(
        audio_urls,
        referer,
        timeout,
        user_agent=user_agent,
        cookie_header=cookie_header,
    )
    if not candidates:
        raise RuntimeError("抖音作品返回了音频地址，但没有可用的音频源")
    audio_plan = dict(candidates[0]["rangePlan"])
    audio_url = str(audio_plan.get("finalUrl") or candidates[0]["url"]).strip()
    if not audio_url.lower().startswith("https://"):
        audio_url = str(candidates[0]["url"])
    # Douyin labels its MP4 audio stream with mp4a.  Copying an AAC stream is
    # lossless and avoids re-encoding the entire (often 10+ minute) video.
    audio_codec_args = ["-c:a", "copy"] if re.search(r"(?:mp4a|aac)", audio_url, re.IGNORECASE) else ["-c:a", "aac", "-b:a", "192k"]
    audio_path = video_path.with_name(video_path.stem + ".audio.download")
    merged_path = video_path.with_name(video_path.stem + ".merged.mp4")
    try:
        def report_audio_progress(downloaded: int, total: int) -> None:
            if phase_callback:
                ratio = max(0.0, min(float(downloaded) / max(float(total), 1.0), 1.0)) if total else 0.0
                phase_callback("audio", ratio)

        _download_binary(
            audio_url,
            audio_path,
            referer,
            report_audio_progress,
            timeout,
            user_agent=user_agent,
            range_plan=audio_plan,
            cookie_header=cookie_header,
            minimum_bytes=1,
        )
        if phase_callback:
            # A tiny audio stream can finish before the throttled download
            # reporter emits its first update. Publish the completed boundary
            # explicitly so the UI never waits at the video/audio hand-off.
            phase_callback("audio", 1.0)
        if not ffmpeg.is_file():
            raise RuntimeError("缺少内嵌 FFmpeg，无法合并抖音独立音频流")
        if phase_callback:
            phase_callback("mux", 0.0)
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        result = subprocess.run(
            [
                str(ffmpeg), "-y", "-i", str(video_path), "-i", str(audio_path),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", *audio_codec_args, "-shortest",
                str(merged_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
            creationflags=creationflags,
        )
        if result.returncode != 0 or not merged_path.is_file():
            raise RuntimeError(f"抖音音视频合并失败：{result.stdout[-600:] if result.stdout else ''}")
        os.replace(merged_path, video_path)
        if phase_callback:
            phase_callback("mux", 1.0)
    finally:
        for path in (audio_path, merged_path):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def _build_video_request(
    url: str,
    referer: str,
    extra_headers: dict[str, str] | None = None,
    user_agent: str = DOUYIN_DESKTOP_UA,
    cookie_header: str = "",
) -> urllib.request.Request:
    headers = {
        "User-Agent": user_agent,
        "Accept": "video/webm,video/mp4,video/*;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    # The App playback line (aweme.snssdk.com -> v*-hcc.douyinvod.com)
    # answers HTTP 403 when a douyin.com web Referer is present, while it
    # serves the same full-quality file without one.  Only the web playback
    # line keeps the page Referer and visitor cookies.
    if not _is_app_playback_host(url):
        headers["Referer"] = referer or "https://www.douyin.com/"
        if cookie_header:
            headers["Cookie"] = cookie_header
    if extra_headers:
        headers.update(extra_headers)
    return urllib.request.Request(url, headers=headers)


def _is_app_playback_host(url: str) -> bool:
    """Return whether the URL belongs to Douyin's App playback CDN line."""
    host = str(urllib.parse.urlparse(str(url or "")).hostname or "").lower()
    if not host:
        return False
    if host == "snssdk.com" or host.endswith(".snssdk.com"):
        return True
    if host.endswith(".douyinvod.com"):
        # Web player hosts look like v26-web.douyinvod.com / v26-weba...
        return "-web" not in host.split(".", 1)[0]
    return False


def _read_available(response, limit: int) -> bytes:
    """Read what the socket already has (up to ``limit``) for live progress.

    ``HTTPResponse.read(n)`` blocks until ``n`` bytes arrive, which froze the
    progress bar on throttled CDN connections.  ``read1`` returns as soon as
    data is available; fall back to ``read`` for objects without it.
    """
    reader = getattr(response, "read1", None)
    if callable(reader):
        return reader(limit)
    return response.read(limit)


def _probe_range_download(
    url: str,
    referer: str,
    timeout: int,
    user_agent: str = DOUYIN_DESKTOP_UA,
) -> dict[str, int | bool | str]:
    def probe_once() -> dict[str, int | bool | str]:
        request = _build_video_request(url, referer, {"Range": "bytes=0-0"}, user_agent=user_agent)
        with _open_verified_media_url(request, timeout=timeout) as response:
            status = _response_status(response)
            content_type = str(response.headers.get("Content-Type") or "").lower()
            if "text/html" in content_type or "application/json" in content_type:
                return {"supported": False, "reason": "non_video_probe"}
            content_range = str(response.headers.get("Content-Range") or "").strip()
            match = re.match(r"bytes\s+0-0/(\d+)$", content_range, flags=re.IGNORECASE)
            if status == 206 and match:
                return {"supported": True, "total": int(match.group(1))}
        return {"supported": False, "reason": "range_not_honored"}

    return run_with_network_retries(
        probe_once,
        max_attempts=DOUYIN_NETWORK_MAX_ATTEMPTS,
        retry_delays=DOUYIN_NETWORK_RETRY_DELAYS,
    )


def _download_binary_parallel(
    url: str,
    temp_path: Path,
    referer: str,
    total_bytes: int,
    progress_callback: Callable[[int, int], None] | None,
    timeout: int,
    user_agent: str,
    cookie_header: str = "",
) -> None:
    ranges = _parallel_download_ranges(total_bytes)
    part_paths = [temp_path.with_name(f"{temp_path.name}.part{index:04d}") for index in range(len(ranges))]
    part_progress = [0] * len(ranges)
    last_reported = 0.0
    progress_lock = threading.Lock()
    stop_event = threading.Event()

    def report(index: int, current: int) -> None:
        nonlocal last_reported
        should_report = False
        callback_downloaded = 0
        with progress_lock:
            if part_progress[index] == current:
                return
            part_progress[index] = current
            now = time.time()
            if progress_callback and now - last_reported >= 0.35:
                callback_downloaded = sum(part_progress)
                last_reported = now
                should_report = True
        if should_report and progress_callback:
            progress_callback(callback_downloaded, total_bytes)

    def download_part(index: int, start: int, end: int) -> Path:
        part_path = part_paths[index]
        expected = end - start + 1

        def once() -> Path:
            if stop_event.is_set():
                raise RuntimeError("parallel download stopped")
            written = part_path.stat().st_size if part_path.exists() else 0
            if written > expected:
                part_path.unlink()
                written = 0
            report(index, written)
            part_timeout = (
                timeout
                if timeout <= DOUYIN_PARALLEL_SOCKET_TIMEOUT_SECONDS
                else DOUYIN_PARALLEL_SOCKET_TIMEOUT_SECONDS
            )
            slow_reconnects = 0
            with part_path.open("ab") as file_obj:
                while written < expected:
                    if stop_event.is_set():
                        raise RuntimeError("parallel download stopped")
                    current_start = start + written
                    request = _build_video_request(
                        url,
                        referer,
                        {"Range": f"bytes={current_start}-{end}"},
                        user_agent=user_agent,
                        cookie_header=cookie_header,
                    )
                    with _open_verified_media_url(
                        request,
                        timeout=part_timeout,
                        stop_event=stop_event,
                    ) as response:
                        status = _response_status(response)
                        content_type = str(response.headers.get("Content-Type") or "").lower()
                        if status != 206:
                            raise RuntimeError("range request was not honored")
                        content_range = str(response.headers.get("Content-Range") or "").strip()
                        content_range_match = re.fullmatch(
                            r"bytes\s+(\d+)-(\d+)/(\d+)",
                            content_range,
                            flags=re.IGNORECASE,
                        )
                        actual_content_range = (
                            tuple(int(value) for value in content_range_match.groups())
                            if content_range_match
                            else ()
                        )
                        if (
                            len(actual_content_range) != 3
                            or actual_content_range[0] != current_start
                            or actual_content_range[1] > end
                            or actual_content_range[2] != total_bytes
                        ):
                            expected_content_range = f"bytes {current_start}-{end}/{total_bytes}"
                            raise RuntimeError(
                                f"range response mismatch: expected {expected_content_range}, got {content_range or 'missing'}"
                            )
                        response_end = actual_content_range[1]
                        response_expected = response_end - current_start + 1
                        content_length = _safe_int(response.headers.get("Content-Length"))
                        if content_length and content_length > response_expected:
                            raise RuntimeError(
                                f"range content length mismatch: expected at most {response_expected}, got {content_length}"
                            )
                        if "text/html" in content_type or "application/json" in content_type:
                            sample = response.read(300).decode("utf-8", errors="replace")
                            raise RuntimeError(f"range request returned non-video content: {sample[:120]}")
                        received = 0
                        window_started = time.perf_counter()
                        window_bytes = 0
                        throttled_reconnect = False
                        while received < response_expected:
                            if stop_event.is_set():
                                raise RuntimeError("parallel download stopped")
                            chunk = _read_available(response, min(256 * 1024, response_expected - received))
                            if not chunk:
                                break
                            file_obj.write(chunk)
                            received += len(chunk)
                            written += len(chunk)
                            window_bytes += len(chunk)
                            report(index, written)
                            window_elapsed = time.perf_counter() - window_started
                            if window_elapsed >= DOUYIN_SLOW_STREAM_WINDOW_SECONDS:
                                if (
                                    written < expected
                                    and (window_bytes / window_elapsed) < DOUYIN_SLOW_STREAM_MIN_BPS
                                    and slow_reconnects < DOUYIN_SLOW_STREAM_MAX_RECONNECTS
                                ):
                                    # Douyin CDN sometimes trickle-throttles 1-2
                                    # sockets to ~10-30 KB/s without timing out.
                                    # Close and resume from ``start + written``
                                    # on a fresh TCP connection.
                                    slow_reconnects += 1
                                    throttled_reconnect = True
                                    break
                                window_started = time.perf_counter()
                                window_bytes = 0
                        if received == 0 and not throttled_reconnect:
                            raise ConnectionResetError(
                                f"range response ended without data at byte {current_start}"
                            )
                    # A CDN can close a valid 206 response before its advertised
                    # end. Continue from the exact byte already written instead
                    # of discarding the whole part and failing the task.
                if written != expected:
                    raise RuntimeError(f"range size mismatch: expected {expected}, got {written}")
            return part_path

        try:
            # Do not discard a part left by an interrupted previous attempt:
            # ``once`` resumes from the exact byte already written.  Every
            # candidate was matched on total size and a content hash sample.
            return run_with_network_retries(
                once,
                max_attempts=DOUYIN_NETWORK_MAX_ATTEMPTS,
                retry_delays=DOUYIN_NETWORK_RETRY_DELAYS,
            )
        except Exception as error:
            if stop_event.is_set() or is_transient_network_error(error):
                # Keep the verified bytes so the next attempt only fetches
                # the missing tail instead of restarting the whole file.
                raise
            try:
                if part_path.exists():
                    part_path.unlink()
            except OSError:
                pass
            raise

    executor = ThreadPoolExecutor(max_workers=_parallel_worker_count(total_bytes, len(ranges)))
    futures = [
        executor.submit(download_part, index, start, end)
        for index, (start, end) in enumerate(ranges)
    ]
    try:
        for future in as_completed(futures):
            future.result()
    except Exception as error:
        stop_event.set()
        for future in futures:
            future.cancel()
        executor.shutdown(wait=True, cancel_futures=True)
        if is_transient_network_error(error):
            # Transport interruption: the outer retry resumes these parts.
            # The caller's staging directory removes them on final failure.
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        else:
            _cleanup_parallel_temp_files(temp_path, part_paths)
        raise
    else:
        executor.shutdown(wait=True)

    with temp_path.open("wb") as output_file:
        for part_path in part_paths:
            with part_path.open("rb") as part_file:
                shutil.copyfileobj(part_file, output_file, length=1024 * 1024)
    _cleanup_parallel_temp_files(temp_path, part_paths, keep_output=True)
    if progress_callback:
        progress_callback(total_bytes, total_bytes)


def _parallel_worker_count(total_bytes: int, range_count: int) -> int:
    if range_count <= 0:
        return 1
    configured = (
        DOUYIN_PARALLEL_LARGE_DOWNLOAD_WORKERS
        if total_bytes >= DOUYIN_PARALLEL_LARGE_FILE_BYTES
        else DOUYIN_PARALLEL_DOWNLOAD_WORKERS
    )
    return max(1, min(int(configured), int(range_count)))


def _parallel_download_ranges(total_bytes: int) -> list[tuple[int, int]]:
    if total_bytes <= 0:
        return []
    if total_bytes < DOUYIN_PARALLEL_MIN_FILE_BYTES:
        return [(0, total_bytes - 1)]
    worker_count = (
        DOUYIN_PARALLEL_LARGE_DOWNLOAD_WORKERS
        if total_bytes >= DOUYIN_PARALLEL_LARGE_FILE_BYTES
        else DOUYIN_PARALLEL_DOWNLOAD_WORKERS
    )
    max_segment = int(DOUYIN_PARALLEL_MAX_SEGMENT_BYTES or 0)
    min_segments = ((total_bytes + max_segment - 1) // max_segment) if max_segment > 0 else 1
    part_count = max(1, min(max(int(worker_count), min_segments), total_bytes))
    base_size, larger_parts = divmod(total_bytes, part_count)
    ranges: list[tuple[int, int]] = []
    start = 0
    for index in range(part_count):
        part_size = base_size + (1 if index < larger_parts else 0)
        end = start + part_size - 1
        ranges.append((start, end))
        start = end + 1
    return ranges


def _staging_root_dir() -> Path:
    """Return an internal temporary root so partial ``.part*`` files never appear in user folders."""
    staging_root = Path(tempfile.gettempdir()) / "shuying-douyin-staging"
    staging_root.mkdir(parents=True, exist_ok=True)
    return staging_root


def _publish_staged_video(staging_path: Path, output_path: Path) -> None:
    """Atomically move the completed MP4 into ``output_path``, supporting cross-drive saves."""
    try:
        os.replace(staging_path, output_path)
        return
    except OSError as error:
        cross_device = (
            getattr(error, "errno", None) == errno.EXDEV
            or getattr(error, "winerror", None) == 17
        )
        if not cross_device:
            raise
    hidden_tmp = output_path.with_name(f".{output_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with hidden_tmp.open("wb") as dst_file:
            if os.name == "nt":
                try:
                    ctypes.windll.kernel32.SetFileAttributesW(str(hidden_tmp), 0x02)
                except Exception:
                    pass
            with staging_path.open("rb") as src_file:
                shutil.copyfileobj(src_file, dst_file, length=1024 * 1024)
        if os.name == "nt":
            try:
                ctypes.windll.kernel32.SetFileAttributesW(str(hidden_tmp), 0x80)
            except Exception:
                pass
        os.replace(hidden_tmp, output_path)
        staging_path.unlink(missing_ok=True)
    finally:
        hidden_tmp.unlink(missing_ok=True)


def _cleanup_stale_staging_dirs(output_dir: Path, max_age_seconds: int | None = None) -> None:
    """Remove orphan ``.shuying-douyin-*`` staging folders left by killed processes."""
    ttl = DOUYIN_STALE_STAGING_MAX_AGE_SECONDS if max_age_seconds is None else int(max_age_seconds)
    cutoff = time.time() - max(60, ttl)
    try:
        entries = list(Path(output_dir).iterdir())
    except OSError:
        return
    for entry in entries:
        if not entry.name.startswith(".shuying-douyin-"):
            continue
        try:
            if not entry.is_dir():
                continue
            newest = entry.stat().st_mtime
            for child in entry.iterdir():
                try:
                    newest = max(newest, child.stat().st_mtime)
                except OSError:
                    continue
            if newest <= cutoff:
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue


def _cleanup_parallel_temp_files(temp_path: Path, part_paths: Iterable[Path], keep_output: bool = False) -> None:
    if not keep_output:
        try:
            if temp_path.exists():
                temp_path.unlink()
        except OSError:
            pass
    for part_path in part_paths:
        try:
            if part_path.exists():
                part_path.unlink()
        except OSError:
            pass


def _response_status(response) -> int:
    try:
        return int(response.getcode())
    except Exception:
        try:
            return int(getattr(response, "status", 0) or 0)
        except (TypeError, ValueError):
            return 0


def _build_save_stem(resolved: DouyinResolvedVideo, index: int, total: int) -> str:
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    suffix = f"{index:02d}_of_{total:02d}" if total > 1 else "01"
    title = sanitize_download_stem(resolved.title or resolved.aweme_id or "douyin", prefix="douyin")
    return sanitize_download_stem(f"shuying_douyin_{timestamp}_{suffix}_{title}", prefix="shuying_douyin")


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem = path.stem
    suffix = path.suffix
    for index in range(2, 1000):
        candidate = path.with_name(f"{stem}_{index}{suffix}")
        if not candidate.exists():
            return candidate
    return path.with_name(f"{stem}_{int(time.time())}{suffix}")


def _cleanup_temp_file(output_path: Path) -> None:
    temp_path = output_path.with_name(output_path.name + ".download")
    try:
        if temp_path.exists():
            temp_path.unlink()
    except OSError:
        pass


def _parse_aweme_id(url: str) -> str:
    match = re.search(r"/(?:video|share/video)/(\d+)", str(url or ""))
    return match.group(1) if match else ""


def _append_unique(values: list[str], value: str) -> None:
    value = str(value or "").strip()
    if value and value not in values:
        values.append(value)


def _safe_int(value) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0

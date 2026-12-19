# -*- coding: utf-8 -*-
"""Video copywriting local video AI payload builders."""

from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from shuying_app.services.vision_model_capabilities import is_shuying_official_provider

_deps = {}
BUCKET_PROXY_RETRY_ATTEMPTS = 3
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES = 1024 * 1024
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM = 960
VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES = 420 * 1024
VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = 3
VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT = 6
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT = 8
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS = 36
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES = 8 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES = 18 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT = 6
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS = 60
VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = 12 * 1024 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = 240
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = "96k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = "900k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = "1800k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = "story-bucket-video-v1"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = "video/mp4"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = "1200k"
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = 960
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = 64 * 1024
VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = 0.65
VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES = 14 * 1024 * 1024


def configure_evidence_media_local_video_dependencies(**deps):
    global BUCKET_PROXY_RETRY_ATTEMPTS, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM, VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES, VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT, VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES, VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO, VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES
    _deps.update(deps)
    BUCKET_PROXY_RETRY_ATTEMPTS = deps.get("BUCKET_PROXY_RETRY_ATTEMPTS", BUCKET_PROXY_RETRY_ATTEMPTS)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM)
    VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES", VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES)
    VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT)
    VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT = deps.get("VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT", VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS", VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES)
    VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO = deps.get("VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO", VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO)
    VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES = deps.get("VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES", VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting evidence payload dependency not configured: {name}")
    return value


def format_bucket_proxy_error_summary(*args, **kwargs):
    return _dep("format_bucket_proxy_error_summary")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


def get_ffprobe_path(*args, **kwargs):
    return _dep("get_ffprobe_path")(*args, **kwargs)


def get_tos_module(*args, **kwargs):
    return _dep("get_tos_module")(*args, **kwargs)


def get_video_copywriting_bucket_upload_workers(*args, **kwargs):
    return _dep("get_video_copywriting_bucket_upload_workers")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


def save_bucket_proxy_settings(*args, **kwargs):
    return _dep("save_bucket_proxy_settings")(*args, **kwargs)

class VideoCopywritingEvidenceMediaLocalVideoMixin:
    _STORY_BUCKET_INLINE_REQUEST_RESERVE_BYTES = 512 * 1024

    def get_video_copywriting_story_bucket_inline_video_max_bytes(self):
        try:
            configured = int(
                float(
                    os.environ.get("SHUYING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES", "")
                    or VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES
                )
            )
        except (TypeError, ValueError):
            configured = int(VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES)
        return max(int(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES), configured)

    def get_video_copywriting_story_bucket_compat_inline_video_max_bytes(self):
        ai_api = getattr(self, "ai_api", None)
        getter = getattr(ai_api, "get_gemini_inline_request_max_bytes", None)
        try:
            configured = int(getter() or 0) if callable(getter) else 0
        except (TypeError, ValueError):
            configured = 0
        if configured <= 0:
            try:
                configured = int(
                    float(os.environ.get("SHUYING_STORY_BUCKET_COMPAT_INLINE_VIDEO_MAX_BYTES", "") or 0)
                )
            except (TypeError, ValueError):
                configured = 0
        return max(0, configured)

    def get_video_copywriting_story_bucket_effective_inline_video_max_bytes(self, selected_model=None):
        del selected_model
        local_limit = self.get_video_copywriting_story_bucket_inline_video_max_bytes()
        request_limit = self.get_video_copywriting_story_bucket_compat_inline_video_max_bytes()
        if request_limit <= 0:
            return local_limit
        payload_budget = max(
            0,
            request_limit - self._STORY_BUCKET_INLINE_REQUEST_RESERVE_BYTES,
        )
        # Base64 expands binary media to 4 * ceil(n / 3). Reserve room for the
        # JSON envelope and companion txt before deriving the largest MP4 that
        # can actually fit on the wire.
        wire_safe_media_limit = (payload_budget // 4) * 3
        return min(local_limit, wire_safe_media_limit)

    def format_video_copywriting_story_bucket_video_payload_size(self, size):
        try:
            size = max(0, int(size or 0))
        except (TypeError, ValueError):
            size = 0
        if size >= 1024 * 1024:
            return f"{size / 1024 / 1024:.2f}MB"
        if size >= 1024:
            return f"{size / 1024:.0f}KB"
        return f"{size}B"

    def get_video_copywriting_gemini_relay_video_max_bytes(self):
        try:
            configured = int(
                float(
                    os.environ.get("SHUYING_GEMINI_RELAY_VIDEO_MAX_BYTES", "")
                    or VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES
                )
            )
        except (TypeError, ValueError):
            configured = int(VIDEO_COPYWRITING_GEMINI_RELAY_VIDEO_MAX_BYTES)
        return max(int(VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES), configured)

    def get_video_copywriting_story_bucket_local_video_path(self, item):
        route = str((item or {}).get("media_transport_route") or "").strip()
        keys = (
            ("bucket_video_local_path", "local_video_path")
            if route == "local_video_bucket_relay_url"
            else ("native_video_media_local_path", "bucket_video_local_path", "local_video_path")
        )
        for key in keys:
            text = str((item or {}).get(key) or "").strip()
            if text:
                path = Path(text)
                try:
                    if path.exists() and path.is_file():
                        return path
                except OSError:
                    continue
        return None

    def build_video_copywriting_local_video_payload_from_path(
        self,
        path,
        max_bytes=None,
        *,
        video_metadata=None,
    ):
        path = Path(path) if path else None
        if not path:
            return None
        try:
            size = path.stat().st_size
        except OSError:
            return None
        effective_max = int(
            max_bytes
            if max_bytes is not None
            else self.get_video_copywriting_story_bucket_effective_inline_video_max_bytes()
        )
        if size <= 0 or effective_max <= 0 or size > effective_max:
            return None
        try:
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError:
            return None
        video_payload = {
            "url": f"data:{VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE};base64,{encoded}",
            "mime_type": VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE,
        }
        if isinstance(video_metadata, dict) and video_metadata:
            video_payload["video_metadata"] = dict(video_metadata)
        return {
            "type": "video_url",
            "video_url": video_payload,
        }

    def build_video_copywriting_story_bucket_inline_video_metadata(self, item):
        clip = (item or {}).get("clip") if isinstance((item or {}).get("clip"), dict) else {}
        try:
            source_start = float(
                (item or {}).get("native_video_request_start_seconds")
                if (item or {}).get("native_video_request_start_seconds") is not None
                else clip.get("start_time")
            )
            source_end = float(
                (item or {}).get("native_video_request_end_seconds")
                if (item or {}).get("native_video_request_end_seconds") is not None
                else clip.get("end_time")
            )
        except (TypeError, ValueError) as error:
            raise RuntimeError("本地 videoBucket 缺少有效的源时间范围，无法提交计费时长。") from error
        duration = source_end - source_start
        if source_start < 0 or duration <= 0:
            raise RuntimeError("本地 videoBucket 的源时间范围无效，无法提交计费时长。")
        metadata = {
            "start_offset": "0s",
            "end_offset": f"{duration:.3f}s",
        }
        try:
            fps = float((item or {}).get("native_video_sampling_fps"))
        except (TypeError, ValueError):
            fps = 0.0
        if 0 < fps <= 24:
            metadata["fps"] = fps
        return metadata

    def get_video_copywriting_story_bucket_relay_transport_path(self, source_path, max_bytes):
        source_path = Path(source_path) if source_path else None
        if not source_path:
            return None
        try:
            stat = source_path.stat()
        except OSError:
            return None
        digest_source = "|".join(
            [
                str(source_path.resolve()),
                str(int(stat.st_size)),
                str(int(getattr(stat, "st_mtime_ns", 0) or 0)),
                str(int(max_bytes or 0)),
            ]
        )
        digest = hashlib.sha1(digest_source.encode("utf-8", errors="ignore")).hexdigest()[:16]
        try:
            root = source_path.parent / "_relay_transport"
            root.mkdir(parents=True, exist_ok=True)
            return root / f"{source_path.stem}.gemini-relay-{digest}.mp4"
        except OSError:
            return None

    def get_video_copywriting_story_bucket_relay_transport_meta_path(self, transport_path):
        path = Path(transport_path) if transport_path else None
        return path.with_name(f"{path.name}.relay.json") if path else None

    def read_video_copywriting_story_bucket_relay_transport_meta(self, transport_path):
        meta_path = self.get_video_copywriting_story_bucket_relay_transport_meta_path(transport_path)
        if not meta_path:
            return {}
        try:
            payload = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def write_video_copywriting_story_bucket_relay_transport_meta(self, transport_path, source_path, max_bytes, duration):
        meta_path = self.get_video_copywriting_story_bucket_relay_transport_meta_path(transport_path)
        if not meta_path:
            return None
        try:
            source_stat = Path(source_path).stat()
            payload = {
                "transport": "shuying-gemini-relay-url",
                "source_path": str(Path(source_path).resolve()),
                "source_size": int(source_stat.st_size),
                "source_mtime_ns": int(getattr(source_stat, "st_mtime_ns", 0) or 0),
                "max_bytes": int(max_bytes),
                "duration": float(duration or 0.0),
            }
            meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            return meta_path
        except (OSError, TypeError, ValueError):
            return None

    def is_video_copywriting_story_bucket_relay_transport_ready(self, transport_path, source_path, max_bytes, duration):
        transport_path = Path(transport_path) if transport_path else None
        source_path = Path(source_path) if source_path else None
        if not transport_path or not source_path:
            return False
        try:
            if not transport_path.is_file() or transport_path.stat().st_size <= 0:
                return False
            if transport_path.stat().st_size > int(max_bytes):
                return False
            source_stat = source_path.stat()
        except OSError:
            return False
        meta = self.read_video_copywriting_story_bucket_relay_transport_meta(transport_path)
        if (
            str(meta.get("transport") or "") != "shuying-gemini-relay-url"
            or str(meta.get("source_path") or "") != str(source_path.resolve())
            or int(meta.get("source_size") or -1) != int(source_stat.st_size)
            or int(meta.get("source_mtime_ns") or -1) != int(getattr(source_stat, "st_mtime_ns", 0) or 0)
            or int(meta.get("max_bytes") or 0) != int(max_bytes)
        ):
            return False
        checker = getattr(self, "is_video_copywriting_story_bucket_video_file_ready", None)
        if callable(checker):
            try:
                return bool(checker(transport_path, duration))
            except Exception:
                return False
        return True

    def resolve_video_copywriting_story_bucket_relay_upload_path(self, source_path, item, task_id, video_metadata):
        source_path = Path(source_path) if source_path else None
        if not source_path:
            return None
        max_bytes = self.get_video_copywriting_gemini_relay_video_max_bytes()
        try:
            source_size = source_path.stat().st_size
        except OSError:
            source_size = 0
        if source_size > 0 and source_size <= max_bytes:
            return source_path
        try:
            duration = float(str((video_metadata or {}).get("end_offset") or "0").rstrip("s"))
        except (TypeError, ValueError):
            duration = 0.0
        if duration <= 0:
            raise RuntimeError("无桶 relay 视频缺少有效时长，无法生成可抓取的传输视频。")
        transport_path = self.get_video_copywriting_story_bucket_relay_transport_path(source_path, max_bytes)
        if not transport_path:
            raise RuntimeError("无法创建无桶 relay 传输视频缓存目录。")
        if self.is_video_copywriting_story_bucket_relay_transport_ready(
            transport_path,
            source_path,
            max_bytes,
            duration,
        ):
            return transport_path
        transcoder = getattr(self, "transcode_video_copywriting_story_bucket_video_file", None)
        if not callable(transcoder):
            raise RuntimeError("无桶 relay 传输视频超过 Gemini 抓取上限，但本地转码管线不可用。")
        prepared = transcoder(
            source_path,
            transport_path,
            0.0,
            duration,
            duration,
            task_id,
        )
        if not prepared:
            raise RuntimeError("无桶 relay 传输视频生成失败，已停止识别；不会改用抽帧、纯文字或其他模型。")
        prepared = Path(prepared)
        try:
            prepared_size = prepared.stat().st_size
        except OSError as error:
            raise RuntimeError("无桶 relay 传输视频生成后不可读取。") from error
        if prepared_size > max_bytes:
            raise RuntimeError(
                "无桶 relay 传输视频仍超过 Gemini HTTP 抓取上限："
                f"{self.format_video_copywriting_story_bucket_video_payload_size(prepared_size)} > "
                f"{self.format_video_copywriting_story_bucket_video_payload_size(max_bytes)}。"
            )
        self.write_video_copywriting_story_bucket_relay_transport_meta(
            prepared,
            source_path,
            max_bytes,
            duration,
        )
        try:
            self.append_backend_log(
                "无桶 relay 传输视频已在本机压缩到可抓取规格："
                f"{self.format_video_copywriting_story_bucket_video_payload_size(source_size)} -> "
                f"{self.format_video_copywriting_story_bucket_video_payload_size(prepared_size)}；"
                "证据文字、时间轴和剧情桶覆盖不变。"
            )
        except Exception:
            pass
        return prepared

    def should_upload_video_copywriting_story_bucket_video_to_gemini(
        self,
        path,
        selected_model=None,
        provider_key=None,
    ):
        path = Path(path) if path else None
        if not path or "gemini" not in str(selected_model or "").strip().lower():
            return False
        try:
            if not path.is_file() or path.stat().st_size <= 0:
                return False
        except OSError:
            return False
        ai_api = getattr(self, "ai_api", None)
        provider_config = None
        get_provider = getattr(ai_api, "get_provider", None)
        if callable(get_provider):
            try:
                _key, provider_config = get_provider(provider_key) if provider_key else get_provider()
            except (TypeError, ValueError, KeyError):
                provider_config = None
        if is_shuying_official_provider(provider_config, provider_key):
            return False
        upload = getattr(ai_api, "upload_gemini_native_file_for_path", None)
        supports = getattr(ai_api, "provider_supports_gemini_native_file_upload", None)
        if not callable(upload):
            return False
        try:
            return not callable(supports) or bool(supports(provider_key))
        except (TypeError, ValueError):
            return bool(supports()) if callable(supports) else True

    def build_video_copywriting_gemini_file_video_payload_from_path(
        self,
        path,
        selected_model=None,
        *,
        provider_key=None,
        task_id=None,
        upload_binding=None,
        video_metadata=None,
        force_reupload=False,
    ):
        path = Path(path) if path else None
        if not self.should_upload_video_copywriting_story_bucket_video_to_gemini(
            path,
            selected_model=selected_model,
            provider_key=provider_key,
        ):
            raise RuntimeError(
                f"模型 {selected_model or '未标记'} 的客户端 Gemini Files API 路线不可用，"
                "已停止识别；不会改用 inline、抽帧、纯文字或其他模型。"
            )
        uploaded = self.ai_api.upload_gemini_native_file_for_path(
            path,
            provider=provider_key or None,
            mime_type=VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE,
            display_name=path.name,
            model=str(selected_model or "").strip(),
            task_id=task_id,
            upload_binding=str(upload_binding or "").strip(),
            force_reupload=bool(force_reupload),
        )
        uploaded = uploaded if isinstance(uploaded, dict) else {}
        uri = str(uploaded.get("uri") or uploaded.get("fileUri") or "").strip()
        if not uri:
            raise RuntimeError("Gemini Files API 上传完成但没有返回文件 URI。")
        parsed = urlsplit(uri)
        valid_uri = uri.startswith("files/") or (
            parsed.scheme == "https"
            and (
                (
                    (parsed.hostname or "").lower() == "generativelanguage.googleapis.com"
                    and "/files/" in parsed.path
                )
                or (
                    (
                        (parsed.hostname or "").lower() == "service.invalid"
                        or (parsed.hostname or "").lower().endswith("service.invalid")
                    )
                    and parsed.path.startswith("/upload/v1beta/files/relay-media/")
                )
            )
            and not parsed.query
            and not parsed.fragment
        )
        if not valid_uri:
            raise RuntimeError("Gemini 文件上传返回了非 Google/述影 relay 文件 URI，已拒绝提交模型。")
        mime_type = str(
            uploaded.get("mime_type")
            or uploaded.get("mimeType")
            or VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE
        ).strip()
        video_payload = {"url": uri, "mime_type": mime_type}
        if isinstance(video_metadata, dict) and video_metadata:
            video_payload["video_metadata"] = dict(video_metadata)
        return {
            "payload": {
                "type": "video_url",
                "video_url": video_payload,
            },
            "uri": uri,
            "binding": str(uploaded.get("upload_binding") or "").strip(),
        }

    def build_video_copywriting_story_bucket_local_video_payload(self, item, selected_model=None):
        payloads = self.build_video_copywriting_story_bucket_local_video_payloads(
            "",
            item,
            selected_model=selected_model,
        )
        return payloads[0] if payloads else None

    def build_video_copywriting_story_bucket_local_video_payloads(self, video_path, item, task_id=None, selected_model=None):
        if not isinstance(item, dict) or self.get_video_copywriting_unit_kind(item) != "story_bucket":
            return []
        item.pop("bucket_video_inline_part_active", None)
        item.pop("bucket_video_inline_part_count", None)
        item.pop("bucket_video_payload_error", None)
        route = str(item.get("media_transport_route") or "").strip()
        if route not in {
            "local_video_bucket_inline",
            "local_video_bucket_relay_url",
            "local_video_bucket_gemini_file_uri",
        }:
            raise RuntimeError(
                f"本地视频桶不能用于媒体路线 {route or '未标记'}；已停止识别。"
            )
        if is_shuying_official_provider(
            {"provider": item.get("native_video_provider")},
            item.get("native_video_provider_key"),
        ) and route != "local_video_bucket_inline":
            raise RuntimeError(
                "述影 API 官方 Gemini 已关闭本地 Files/relay 视频路线，必须使用 inline_video。"
            )
        local_path = self.get_video_copywriting_story_bucket_local_video_path(item)
        if not local_path:
            raise RuntimeError("客户端原生视频路线缺少可读取的本地 videoBucket 文件。")
        native_input = str(item.get("native_video_input") or "").strip()
        video_metadata = self.build_video_copywriting_story_bucket_inline_video_metadata(item)
        if native_input == "gemini_file":
            upload_path = local_path
            if route == "local_video_bucket_relay_url":
                upload_path = self.resolve_video_copywriting_story_bucket_relay_upload_path(
                    local_path,
                    item,
                    task_id,
                    video_metadata,
                )
            uploaded = self.build_video_copywriting_gemini_file_video_payload_from_path(
                upload_path,
                selected_model=selected_model,
                provider_key=str(item.get("native_video_provider_key") or "").strip() or None,
                task_id=task_id,
                upload_binding=str(item.get("bucket_video_gemini_upload_binding") or "").strip(),
                video_metadata=video_metadata,
                force_reupload=bool(item.pop("_force_gemini_file_reupload", False)),
            )
            item["bucket_video_gemini_file_uri"] = uploaded["uri"]
            if uploaded.get("binding"):
                item["bucket_video_gemini_upload_binding"] = uploaded["binding"]
            return [uploaded["payload"]]
        if native_input != "inline_video":
            raise RuntimeError(
                f"模型 {selected_model or '未标记'} 的无桶路线要求 {native_input or '未声明'} 输入，"
                "当前路线没有受控 inline 视频能力，已停止识别。"
            )
        max_bytes = self.get_video_copywriting_story_bucket_effective_inline_video_max_bytes(
            selected_model
        )
        payload = self.build_video_copywriting_local_video_payload_from_path(
            local_path,
            max_bytes=max_bytes,
            video_metadata=video_metadata,
        )
        if payload is None:
            try:
                size = local_path.stat().st_size
            except OSError:
                size = 0
            raise RuntimeError(
                "本地 videoBucket 超过受控 inline 上限："
                f"{self.format_video_copywriting_story_bucket_video_payload_size(size)} > "
                f"{self.format_video_copywriting_story_bucket_video_payload_size(max_bytes)}；"
                "应在本地动态桶阶段继续拆分，禁止截断或降低证据。"
            )
        item["bucket_video_inline_part_active"] = True
        item["bucket_video_inline_part_count"] = 1
        return [payload]

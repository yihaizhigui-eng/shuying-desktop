# -*- coding: utf-8 -*-
"""Clip payload, story bucket, and resume-cache preparation."""

from __future__ import annotations

import json
import urllib.parse

from shuying_app.features.video_copywriting.audio_calibration_gate import (
    evaluate_video_copywriting_audio_calibration_gate,
    normalize_video_copywriting_audio_calibration_warning,
)
from shuying_app.services.ai_models import (
    detect_ai_model_family,
    resolve_ai_model_protocol,
)
from shuying_app.services.vision_model_capabilities import (
    NATIVE_VIDEO_INPUTS,
    PROTOCOL_GEMINI_NATIVE,
    VIDEO_INPUT_GEMINI_FILE,
    VIDEO_INPUT_INLINE,
    VIDEO_INPUT_URL,
    VisionModelCapabilityError,
    is_shuying_official_provider,
    negotiate_native_video_transport,
    normalize_vision_protocol,
)
from shuying_app.features.video_copywriting.story_bucket_character_continuity import (
    register_story_bucket_confirmed_characters,
    reset_story_bucket_character_continuity,
)


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class VideoCopywritingFullRecognitionPayloadMixin:
    _VIDEO_SERVER_TRANSPORT_FIELDS = (
        "bucket_video_gemini_file_uri",
        "bucket_video_inline_part_active",
        "bucket_video_inline_part_count",
    )

    @staticmethod
    def _video_copywriting_media_route_name(has_user_bucket, native_video_input=None):
        if bool(has_user_bucket) and str(native_video_input or "").strip() == VIDEO_INPUT_URL:
            return "user_bucket_signed_url"
        if str(native_video_input or "").strip() == VIDEO_INPUT_GEMINI_FILE:
            return "local_video_bucket_gemini_file_uri"
        return "local_video_bucket_inline"

    def _video_copywriting_active_provider_key(self, provider):
        provider = provider if isinstance(provider, dict) else {}
        for key in ("provider_key", "provider_id", "id", "key", "provider"):
            value = str(provider.get(key) or "").strip()
            if value:
                return value
        settings = getattr(getattr(self, "ai_api", None), "settings", None)
        if isinstance(settings, dict):
            return str(settings.get("active_provider") or "").strip() or None
        return None

    def validate_video_copywriting_cached_clip_result_for_reuse(
        self,
        cached_text,
        *,
        item,
        clip_index,
        clip_total,
        cache_source,
        recognition_unit_label,
    ):
        cached_quality = self.validate_video_copywriting_clip_result_text(
            cached_text,
            item=item,
            clip_index=clip_index,
        )
        if cached_quality.get("ok"):
            return True, cached_quality
        reason = str(
            cached_quality.get("identity_conflict")
            or cached_quality.get("reason")
            or "quality_failed"
        )
        self.append_backend_log(
            (
                f"{recognition_unit_label} {clip_index}/{clip_total} 命中{cache_source}"
                f"但未通过质量门，已忽略旧缓存并重新识别：{reason}"
            ),
            level="INFO",
        )
        return False, cached_quality

    @staticmethod
    def _video_copywriting_provider_supports_gemini_file_transport(provider):
        provider = provider if isinstance(provider, dict) else {}
        if is_shuying_official_provider(provider):
            return False
        gemini_upload_base = str(
            provider.get("gemini_native_file_upload_base_url")
            or provider.get("gemini_native_base_url")
            or provider.get("base_url")
            or ""
        ).strip().lower()
        google_native_host = "generativelanguage.googleapis.com" in gemini_upload_base
        upload_enabled = provider.get("gemini_native_file_upload") is True or (
            google_native_host and "gemini_native_file_upload" not in provider
        )
        file_transport = str(provider.get("gemini_file_transport") or "").strip().lower()
        if not file_transport and google_native_host:
            file_transport = "native-file-uri"
        return bool(upload_enabled and file_transport in {"native-file-uri", "relay-url"})

    def build_video_copywriting_native_video_route(
        self,
        selected_model,
        provider,
        *,
        has_user_bucket,
    ):
        """Resolve one explicit native-video route without changing the model."""

        model = str(selected_model or "").strip()
        if not model:
            raise RuntimeError("视频识别模型未解析完成，无法建立原生视频路线。")
        provider = provider if isinstance(provider, dict) else {}
        provider_key = self._video_copywriting_active_provider_key(provider)
        family = detect_ai_model_family(model, provider)
        official_gemini_inline = family == "gemini" and is_shuying_official_provider(
            provider, provider_key
        )
        route_protocols = provider.get(
            "customer_bucket_video_protocols"
            if has_user_bucket
            else "local_video_bucket_protocols"
        )
        protocol = ""
        if isinstance(route_protocols, dict):
            protocol = normalize_vision_protocol(route_protocols.get(family))
        if official_gemini_inline:
            protocol = PROTOCOL_GEMINI_NATIVE
        if not protocol:
            protocol = str(resolve_ai_model_protocol(model, provider) or "").strip()
        gemini_file_transport_enabled = (
            family == "gemini"
            and self._video_copywriting_provider_supports_gemini_file_transport(provider)
        )
        if official_gemini_inline:
            gemini_file_transport_enabled = False
        elif has_user_bucket and gemini_file_transport_enabled:
            protocol = PROTOCOL_GEMINI_NATIVE
        if not protocol:
            raise RuntimeError(
                f"模型 {model} 没有明确的视频请求协议，已停止识别；不会改走抽帧或纯文字路线。"
            )
        requested_input = VIDEO_INPUT_INLINE if official_gemini_inline else (
            VIDEO_INPUT_URL if has_user_bucket else VIDEO_INPUT_INLINE
        )
        if (
            family == "gemini"
            and protocol == PROTOCOL_GEMINI_NATIVE
            and gemini_file_transport_enabled
        ):
            requested_input = VIDEO_INPUT_GEMINI_FILE
        try:
            plan = negotiate_native_video_transport(
                provider,
                protocol,
                model,
                requested_input,
                provider_key=provider_key,
            )
        except VisionModelCapabilityError as error:
            raise RuntimeError(
                f"模型 {model} 未声明当前协议下的原生视频能力：{error}；"
                "已停止识别，不会改走抽帧、纯文字或其他模型。"
            ) from error
        if plan.selected_model != model:
            raise RuntimeError(
                f"原生视频能力协商改变了用户模型：{model} -> {plan.selected_model}，已停止识别。"
            )
        if plan.video_input not in NATIVE_VIDEO_INPUTS:
            raise RuntimeError(
                f"模型 {model} 协商出的路线 {plan.video_input or '未声明'} 不是原生视频输入。"
            )
        if official_gemini_inline and (
            plan.protocol != PROTOCOL_GEMINI_NATIVE
            or plan.video_input != VIDEO_INPUT_INLINE
        ):
            raise RuntimeError(
                "述影 API 官方 Gemini 只能使用 gemini-generate-content 的 inlineData 路线。"
            )
        media_route = self._video_copywriting_media_route_name(
            has_user_bucket,
            plan.video_input,
        )
        if (
            plan.video_input == VIDEO_INPUT_GEMINI_FILE
            and str(provider.get("gemini_file_transport") or "").strip().lower() == "relay-url"
        ):
            media_route = "local_video_bucket_relay_url"
        return {
            "provider_identity": plan.provider,
            "provider_key": provider_key,
            "selected_model": model,
            "protocol": plan.protocol,
            "capability_route": plan.video_input,
            "native_video_input": plan.video_input,
            "native_video_inputs": list(plan.capability.native_video_inputs),
            "media_transport_route": media_route,
            "media_source": (
                "user_bucket_object"
                if media_route == "user_bucket_signed_url"
                else "client_local_video_bucket"
            ),
            "has_user_bucket": bool(has_user_bucket),
            "preserves_full_evidence": True,
            "allows_model_fallback": False,
            "allows_evidence_reduction": False,
            "shuying_server_media_hop": media_route in {
                "local_video_bucket_inline",
                "local_video_bucket_relay_url",
            },
        }

    def require_video_copywriting_native_video_route(
        self,
        *,
        has_user_bucket=None,
        selected_model=None,
        task_id=None,
        native_video_route=None,
    ):
        route = native_video_route
        if not isinstance(route, dict):
            route = getattr(self, "video_copywriting_native_video_route", None)
        if not isinstance(route, dict):
            state = getattr(self, "video_copywriting_media_route_state", None)
            route = state if isinstance(state, dict) else None
        if not isinstance(route, dict):
            raise RuntimeError("原生视频路线尚未在任务入口锁定，已停止构建模型载荷。")
        if task_id is not None:
            route_task_id = route.get("task_id")
            if route_task_id is not None and str(route_task_id) != str(task_id):
                raise RuntimeError("原生视频路线属于其他识别任务，已停止构建模型载荷。")
        route_has_bucket = route.get("has_user_bucket")
        if not isinstance(route_has_bucket, bool):
            raise RuntimeError("原生视频路线缺少客户桶状态，已停止构建模型载荷。")
        if has_user_bucket is not None and route_has_bucket is not bool(has_user_bucket):
            raise RuntimeError("识别任务的客户桶来源发生变化，已停止构建模型载荷。")
        expected_media_route = self._video_copywriting_media_route_name(
            route_has_bucket,
            route.get("native_video_input") or route.get("capability_route"),
        )
        media_route = str(route.get("media_transport_route") or "").strip()
        if not (
            media_route == expected_media_route
            or (
                expected_media_route == "local_video_bucket_gemini_file_uri"
                and media_route == "local_video_bucket_relay_url"
            )
        ):
            raise RuntimeError(
                "原生视频媒体来源不一致："
                f"入口={media_route or '未标记'}，预期={expected_media_route}。"
            )
        if str(route.get("provider_identity") or "").strip() == "shuying_official":
            route_input = str(
                route.get("native_video_input") or route.get("capability_route") or ""
            ).strip()
            if (
                route.get("protocol") != PROTOCOL_GEMINI_NATIVE
                or route_input != VIDEO_INPUT_INLINE
                or media_route != "local_video_bucket_inline"
            ):
                raise RuntimeError(
                    "述影 API 官方 Gemini 的历史 Files/relay 路线已关闭，"
                    "任务必须重新预检为 gemini-generate-content 的 inlineData。"
                )
        route_model = str(route.get("selected_model") or "").strip()
        if selected_model is not None and route_model != str(selected_model or "").strip():
            raise RuntimeError(
                f"原生视频路线模型发生变化：锁定={route_model or '未标记'}，"
                f"当前={str(selected_model or '').strip() or '未标记'}。"
            )
        native_input = str(
            route.get("native_video_input") or route.get("capability_route") or ""
        ).strip()
        if native_input not in NATIVE_VIDEO_INPUTS:
            raise RuntimeError(
                f"路线 {native_input or '未声明'} 不是可用的原生视频输入；"
                "抽帧和纯文字路线均不允许。"
            )
        if not route_model or not str(route.get("provider_identity") or "").strip():
            raise RuntimeError("原生视频路线缺少已锁定的模型或厂商身份。")
        if not str(route.get("protocol") or "").strip():
            raise RuntimeError("原生视频路线缺少已锁定的厂商协议。")
        if route.get("allows_model_fallback") is not False:
            raise RuntimeError("原生视频路线错误地允许了模型替换。")
        if route.get("allows_evidence_reduction") is not False:
            raise RuntimeError("原生视频路线错误地允许了证据降级。")
        return route

    def configure_video_copywriting_media_transport_route(
        self,
        payloads,
        *,
        has_user_bucket,
        native_video_route=None,
    ):
        route_state = self.require_video_copywriting_native_video_route(
            has_user_bucket=has_user_bucket,
            native_video_route=native_video_route,
        )
        media_route = route_state["media_transport_route"]
        native_input = route_state["native_video_input"]
        for item in payloads or []:
            if not isinstance(item, dict):
                continue
            item["media_transport_route"] = media_route
            item["native_video_input"] = native_input
            item["native_video_model"] = route_state["selected_model"]
            item["native_video_protocol"] = route_state["protocol"]
            item["native_video_provider"] = route_state["provider_identity"]
            item["native_video_provider_key"] = str(
                route_state.get("provider_key") or ""
            ).strip()
            item["native_video_media_source"] = route_state["media_source"]
            item["_ai_require_native_video_payloads"] = True
            item["_ai_disable_image_payloads"] = True
            item.pop("_ai_disable_video_payloads", None)
            item.pop("local_structured_text_contract", None)
            item.pop("bucket_video_gemini_upload_binding", None)
            item.pop("_force_gemini_file_reupload", None)
            for key in self._VIDEO_SERVER_TRANSPORT_FIELDS:
                item.pop(key, None)
            if media_route == "user_bucket_signed_url":
                signed_url = str(item.get("bucket_video_signed_url") or "").strip()
                if signed_url:
                    item["bucket_video_url"] = signed_url
                    item["bucket_video_ai_route"] = "signed_video_url"
                    item["bucket_video_public_ai_url"] = False
                continue
            # Remote bucket fields belong to a different source route. Keep all
            # local video/manifest paths and every evidence field untouched.
            for key in (
                "bucket_video_url",
                "bucket_video_signed_url",
                "bucket_video_public_ai_url",
                "bucket_video_ai_route",
                "bucket_video_key",
                "bucket_manifest_url",
            ):
                item.pop(key, None)
        return media_route

    @staticmethod
    def _video_copywriting_signed_https_url_has_signature(value):
        try:
            parsed = urllib.parse.urlsplit(str(value or "").strip())
        except ValueError:
            return False
        if parsed.scheme.lower() != "https" or not parsed.netloc or not parsed.query:
            return False
        query_names = {
            str(name or "").strip().lower()
            for name, query_value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
            if str(query_value or "").strip()
        }
        return any(
            name in {"sig", "signature"}
            or "signature" in name
            or name.endswith("-sig")
            for name in query_names
        )

    def resolve_video_copywriting_locked_user_bucket_route(self, task_id):
        state = getattr(self, "video_copywriting_media_route_state", None)
        if isinstance(state, dict) and state.get("locked"):
            state_task_id = state.get("task_id")
            if state_task_id is not None and task_id is not None and state_task_id != task_id:
                raise RuntimeError("视频媒体路线锁属于其他识别任务，已停止发送。")
            has_user_bucket = state.get("has_user_bucket")
            if not isinstance(has_user_bucket, bool):
                raise RuntimeError("视频媒体路线锁缺少客户桶状态，已停止发送。")
            expected_route = self._video_copywriting_media_route_name(
                has_user_bucket,
                state.get("native_video_input") or state.get("capability_route"),
            )
            locked_route = str(state.get("media_transport_route") or "").strip()
            if not (
                locked_route == expected_route
                or (
                    expected_route == "local_video_bucket_gemini_file_uri"
                    and locked_route == "local_video_bucket_relay_url"
                )
            ):
                raise RuntimeError(
                    "视频媒体路线锁内容不一致，已停止发送："
                    f"入口={locked_route or '未标记'}，预期={expected_route}。"
                )
            return has_user_bucket

        instance_value = getattr(self, "video_copywriting_has_user_bucket", None)
        if isinstance(instance_value, bool):
            return instance_value
        get_bucket_settings = getattr(self, "get_bucket_proxy_effective_settings", None)
        bucket_settings = get_bucket_settings() if callable(get_bucket_settings) else {}
        return bool(bucket_settings)

    def validate_video_copywriting_user_bucket_native_protocol(self, selected_model):
        route = self.require_video_copywriting_native_video_route(
            has_user_bucket=True,
            selected_model=selected_model,
        )
        if route["media_transport_route"] != "user_bucket_signed_url" or route["native_video_input"] != VIDEO_INPUT_URL:
            raise RuntimeError("用户桶视频必须通过模型明确支持的原生视频 URL 输入提交。")
        return route["protocol"]

    def prepare_video_copywriting_routed_bucket_evidence(
        self,
        video_path,
        clip_payloads,
        pending_clip_payloads,
        task_id,
        *,
        selected_model,
        has_user_bucket,
    ):
        native_video_route = self.require_video_copywriting_native_video_route(
            has_user_bucket=has_user_bucket,
            selected_model=selected_model,
            task_id=task_id,
        )
        media_transport_route = self.configure_video_copywriting_media_transport_route(
            clip_payloads,
            has_user_bucket=has_user_bucket,
            native_video_route=native_video_route,
        )
        if pending_clip_payloads:
            if media_transport_route in {
                "local_video_bucket_inline",
                "local_video_bucket_relay_url",
                "local_video_bucket_gemini_file_uri",
            }:
                bucket_ready = self.prepare_video_copywriting_local_story_bucket_evidence(
                    video_path,
                    pending_clip_payloads,
                    task_id,
                    reason=(
                        "无桶路线在客户电脑生成动态 videoBucket + txt，并以锁定的原生视频"
                        "输入提交所选视觉模型"
                    ),
                    list_payloads=clip_payloads,
                )
                if bucket_ready and has_user_bucket:
                    self.sync_video_copywriting_video_bucket_sidecars_to_bucket(
                        video_path,
                        clip_payloads,
                        task_id=task_id,
                    )
            else:
                bucket_ready = self.prepare_video_copywriting_bucket_evidence(
                    video_path,
                    pending_clip_payloads,
                    task_id,
                    selected_model=selected_model,
                    list_payloads=clip_payloads,
                )
            if not bucket_ready:
                raise RuntimeError(
                    "原生视频证据未准备完成，已停止识别；不会改走抽帧、纯文字或其他模型。"
                )
        else:
            bucket_ready = True
        if pending_clip_payloads:
            self.validate_video_copywriting_media_transport_contract(
                pending_clip_payloads,
                has_user_bucket=has_user_bucket,
            )
        return clip_payloads, pending_clip_payloads, bucket_ready, media_transport_route

    def validate_video_copywriting_media_transport_contract(self, payloads, *, has_user_bucket):
        issues = []
        route_state = self.require_video_copywriting_native_video_route(
            has_user_bucket=has_user_bucket,
        )
        expected_route = route_state["media_transport_route"]
        expected_input = route_state["native_video_input"]
        for position, item in enumerate(payloads or [], 1):
            item = item if isinstance(item, dict) else {}
            route = str(item.get("media_transport_route") or "").strip()
            if route != expected_route:
                issues.append(f"剧情桶 {position} 媒体路线错误：{route or '未标记'}")
                continue
            if str(item.get("native_video_input") or "").strip() != expected_input:
                issues.append(f"剧情桶 {position} 原生视频输入与任务锁不一致")
            if str(item.get("native_video_model") or "").strip() != route_state["selected_model"]:
                issues.append(f"剧情桶 {position} 视频模型与任务锁不一致")
            if str(item.get("native_video_protocol") or "").strip() != route_state["protocol"]:
                issues.append(f"剧情桶 {position} 视频协议与任务锁不一致")
            if item.get("_ai_disable_video_payloads"):
                issues.append(f"剧情桶 {position} 原生视频载荷被错误关闭")
            if item.get("local_structured_text_contract"):
                issues.append(f"剧情桶 {position} 仍启用了纯文字路线")
            if not item.get("_ai_require_native_video_payloads"):
                issues.append(f"剧情桶 {position} 未强制要求原生视频载荷")
            if not item.get("_ai_disable_image_payloads"):
                issues.append(f"剧情桶 {position} 未关闭抽帧替代路线")
            if expected_route == "user_bucket_signed_url":
                url = str(item.get("bucket_video_url") or "").strip()
                signed_url = str(item.get("bucket_video_signed_url") or "").strip()
                if not signed_url:
                    issues.append(f"剧情桶 {position} 缺少用户桶签名 URL")
                elif url != signed_url:
                    issues.append(f"剧情桶 {position} 当前视频 URL 不是客户桶原始签名 URL")
                elif not self._video_copywriting_signed_https_url_has_signature(signed_url):
                    issues.append(f"剧情桶 {position} 客户桶 URL 缺少有效签名查询参数")
                if url.startswith("data:") or "base64," in url.lower():
                    issues.append(f"剧情桶 {position} 包含内联视频")
                if item.get("bucket_video_public_ai_url"):
                    issues.append(f"剧情桶 {position} 仍在使用公网短链")
                forbidden_media = [
                    key
                    for key in self._VIDEO_SERVER_TRANSPORT_FIELDS
                    if item.get(key) not in (None, "", 0, False)
                ]
                if forbidden_media:
                    issues.append(
                        f"剧情桶 {position} 有桶路线含述影服务器媒体字段：{','.join(forbidden_media)}"
                    )
                continue
            remote_fields = [
                key
                for key in (
                    "bucket_video_url",
                    "bucket_video_signed_url",
                    "bucket_video_public_ai_url",
                    "bucket_video_ai_route",
                    "bucket_manifest_url",
                )
                if str(item.get(key) or "").strip()
            ]
            if remote_fields:
                issues.append(f"剧情桶 {position} 无桶路线含用户桶远程字段：{','.join(remote_fields)}")
            local_video_path = str(
                item.get("native_video_media_local_path")
                or item.get("bucket_video_local_path")
                or item.get("local_video_path")
                or ""
            ).strip()
            if not local_video_path:
                issues.append(f"剧情桶 {position} 缺少客户端原生视频路径")
        if issues:
            raise RuntimeError("视频媒体商业路由校验失败：" + "；".join(issues[:12]))
        return expected_route

    def restore_video_copywriting_cached_bucket_transport(self, item, local_path):
        local_path = local_path if hasattr(local_path, "exists") else None
        if not local_path or not local_path.exists():
            return
        item["local_video_path"] = str(local_path)
        item["bucket_video_local_path"] = str(local_path)
        item["local_video_available"] = True
        list_path = local_path.parent.parent / "videoBucketList.json"
        try:
            payload = json.loads(list_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        index = int((item or {}).get("index", 0) or 0)
        for movie_entry in payload if isinstance(payload, list) else []:
            for video_entry in (movie_entry or {}).get("videoList") or []:
                try:
                    entry_index = int(video_entry.get("index", 0) or 0)
                    clip_index = int(video_entry.get("clipIndex", 0) or 0)
                except (AttributeError, TypeError, ValueError):
                    continue
                if index not in {entry_index, clip_index}:
                    continue
                online = str(video_entry.get("online") or "").strip()
                if online:
                    item["bucket_video_url"] = online
                    item["bucket_video_available"] = True
                return

    def inspect_video_copywriting_source_payload_integrity(self, clips, payloads):
        clips = list(clips or [])
        payloads = list(payloads or [])
        expected_total = len(clips)
        issues = []
        if len(payloads) != expected_total:
            issues.append(f"源片段数量不完整：{len(payloads)}/{expected_total}")
        seen_indexes = set()
        ordered_indexes = []
        for position, payload in enumerate(payloads, 1):
            if not isinstance(payload, dict):
                issues.append(f"源片段 {position} 不是有效证据对象")
                continue
            index = _as_int(payload.get("index"), 0)
            ordered_indexes.append(index)
            if index < 1 or index > expected_total:
                issues.append(f"源片段索引越界：{index}")
                continue
            if index in seen_indexes:
                issues.append(f"源片段索引重复：{index}")
                continue
            seen_indexes.add(index)
            payload_total = _as_int(payload.get("total"), expected_total)
            if payload_total != expected_total:
                issues.append(f"源片段 {index} 总数标记错误：{payload_total}/{expected_total}")
            expected_clip = clips[index - 1] if index <= expected_total else {}
            payload_clip = payload.get("clip") if isinstance(payload.get("clip"), dict) else {}
            try:
                expected_start = float((expected_clip or {}).get("start_time", 0.0) or 0.0)
                expected_end = float((expected_clip or {}).get("end_time", expected_start) or expected_start)
                payload_start = float((payload_clip or {}).get("start_time", 0.0) or 0.0)
                payload_end = float((payload_clip or {}).get("end_time", payload_start) or payload_start)
            except (TypeError, ValueError):
                issues.append(f"源片段 {index} 时间范围无法解析")
                continue
            if abs(payload_start - expected_start) > 0.05 or abs(payload_end - expected_end) > 0.05:
                issues.append(
                    f"源片段 {index} 时间范围错位："
                    f"{payload_start:.3f}-{payload_end:.3f}/"
                    f"{expected_start:.3f}-{expected_end:.3f}"
                )
            if payload_end <= payload_start and expected_end > expected_start:
                issues.append(f"源片段 {index} 时间范围为空")
        missing = sorted(set(range(1, expected_total + 1)) - seen_indexes)
        if missing:
            issues.append("源片段索引缺失：" + ",".join(str(item) for item in missing[:20]))
        if ordered_indexes and ordered_indexes != list(range(1, expected_total + 1)):
            issues.append("源片段顺序与原视频时间线不一致")
        return list(dict.fromkeys(issues))

    def inspect_video_copywriting_story_bucket_integrity(self, source_payloads, story_payloads):
        source_payloads = list(source_payloads or [])
        story_payloads = list(story_payloads or [])
        expected_source_indexes = [
            _as_int((item or {}).get("index"), 0)
            for item in source_payloads
            if isinstance(item, dict)
        ]
        issues = []
        if not story_payloads:
            return ["剧情桶证据为空"]

        bucket_indexes = []
        covered_source_indexes = []
        previous_end = None
        for position, payload in enumerate(story_payloads, 1):
            if not isinstance(payload, dict):
                issues.append(f"剧情桶 {position} 不是有效证据对象")
                continue
            bucket_index = _as_int(payload.get("index"), 0)
            bucket_indexes.append(bucket_index)
            if bucket_index != position:
                issues.append(f"剧情桶索引顺序错误：位置 {position}/索引 {bucket_index}")
            if _as_int(payload.get("total"), len(story_payloads)) != len(story_payloads):
                issues.append(f"剧情桶 {bucket_index or position} 总数标记错误")

            source_indexes = [
                _as_int(item, 0)
                for item in list(payload.get("source_clip_indexes") or [])
            ]
            if not source_indexes or any(index <= 0 for index in source_indexes):
                issues.append(f"剧情桶 {bucket_index or position} 缺少有效源片段索引")
            if source_indexes != sorted(source_indexes):
                issues.append(f"剧情桶 {bucket_index or position} 内源片段顺序错误")
            if len(set(source_indexes)) != len(source_indexes):
                issues.append(f"剧情桶 {bucket_index or position} 内源片段索引重复")
            if _as_int(payload.get("source_clip_count"), len(source_indexes)) != len(source_indexes):
                issues.append(f"剧情桶 {bucket_index or position} 源片段数量标记错误")
            covered_source_indexes.extend(source_indexes)

            source_items = list(payload.get("source_clip_payloads") or [])
            if source_items:
                embedded_indexes = [
                    _as_int((item or {}).get("index"), 0)
                    for item in source_items
                    if isinstance(item, dict)
                ]
                if embedded_indexes != source_indexes:
                    issues.append(f"剧情桶 {bucket_index or position} 内嵌源证据索引不一致")

            clip = payload.get("clip") if isinstance(payload.get("clip"), dict) else {}
            try:
                start = float(clip.get("start_time", 0.0) or 0.0)
                end = float(clip.get("end_time", start) or start)
            except (TypeError, ValueError):
                issues.append(f"剧情桶 {bucket_index or position} 时间范围无法解析")
                continue
            if end <= start:
                issues.append(f"剧情桶 {bucket_index or position} 时间范围为空")
            if previous_end is not None and start < previous_end - 0.05:
                issues.append(f"剧情桶 {bucket_index or position} 与前一桶时间重叠或乱序")
            previous_end = end

        if bucket_indexes != list(range(1, len(story_payloads) + 1)):
            issues.append("剧情桶索引不连续")
        if covered_source_indexes != expected_source_indexes:
            missing = sorted(set(expected_source_indexes) - set(covered_source_indexes))
            duplicates = sorted(
                index for index in set(covered_source_indexes) if covered_source_indexes.count(index) > 1
            )
            if missing:
                issues.append("剧情桶遗漏源片段：" + ",".join(str(item) for item in missing[:20]))
            if duplicates:
                issues.append("剧情桶重复引用源片段：" + ",".join(str(item) for item in duplicates[:20]))
            if not missing and not duplicates:
                issues.append("剧情桶引用源片段的顺序与原视频不一致")
        return list(dict.fromkeys(issues))

    def require_video_copywriting_audio_calibration_ready_for_bucket(
        self,
        audio_segments,
        audio_info,
        subtitles=None,
        duration=0.0,
    ):
        audio_count = len(audio_segments or [])
        subtitle_count = len(subtitles or [])
        if audio_count <= 0 and subtitle_count <= 0:
            if isinstance(audio_info, dict) and audio_info.get("verified_no_speech"):
                try:
                    self.append_backend_log(
                        "ASR 已完成且未检测到语音对白；按原片画面/声音 videoBucket 证据继续识别。"
                    )
                except Exception:
                    pass
                return
            try:
                self.append_backend_log(
                    "ASR/OCR 文本证据为空，已降级为画面/声音 videoBucket 识别；"
                    "后续不会把未确认文本当作原片对白。",
                    level="WARN",
                )
            except Exception:
                pass
            return
        if audio_count <= 0:
            return
        try:
            calibration_required = bool(self.is_video_copywriting_audio_ai_calibration_enabled())
        except Exception:
            calibration_required = False
        if not calibration_required:
            return
        audio_info = audio_info if isinstance(audio_info, dict) else {}
        calibration = audio_info.get("ai_audio_calibration")
        calibration_warnings = []
        if not isinstance(calibration, dict):
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    "ASR 大模型对白校准状态缺失；已按音频低置信处理，继续进入剧情桶使用画面/OCR/videoBucket 证据。",
                    level="WARN",
                )
            return
        calibration_mode = str(calibration.get("mode") or "").strip()
        completed_without_remote_batches = calibration_mode in {
            "subtitle_asr_alignment",
            "local_asr_subtitle_speaker_timeline",
        }
        groups = _as_int(calibration.get("groups"), 0)
        failed_groups = _as_int(calibration.get("failed_groups"), 0)
        confirmed_lines = _as_int(calibration.get("confirmed_lines"), 0)
        unverified_lines = _as_int(calibration.get("unverified_lines"), 0)
        if not calibration.get("enabled"):
            calibration_warnings.append("ASR 大模型对白校准未完整启动，已按音频低置信处理")
        if groups <= 0 and not completed_without_remote_batches:
            calibration_warnings.append("ASR 大模型对白校准批次为空，已按音频低置信处理")
        if failed_groups > 0:
            calibration_warnings.append(
                f"ASR 大模型对白校准仍有 {failed_groups}/{max(groups, 1)} 批失败，已按音频低置信处理"
            )
        if confirmed_lines <= 0:
            calibration_warnings.append("ASR 大模型对白校准没有确认任何对白行，已按音频低置信处理")
        quality_gate = evaluate_video_copywriting_audio_calibration_gate(confirmed_lines, unverified_lines)
        calibration["quality_gate"] = {
            "ok": bool(quality_gate.get("ok")),
            "checked_lines": quality_gate.get("checked_lines"),
            "confirmed_lines": quality_gate.get("confirmed_lines"),
            "unverified_lines": quality_gate.get("unverified_lines"),
            "unverified_ratio": quality_gate.get("unverified_ratio"),
            "minimum_confirmed_lines": quality_gate.get("minimum_confirmed_lines"),
        }
        if quality_gate.get("issue"):
            calibration_warnings.append(
                normalize_video_copywriting_audio_calibration_warning(
                    f"{quality_gate['issue']}；已按低置信音频继续使用画面/OCR/videoBucket 证据"
                )
            )
        elif quality_gate.get("warning"):
            calibration_warnings.append(
                normalize_video_copywriting_audio_calibration_warning(quality_gate["warning"])
            )
        if calibration_warnings:
            warnings = calibration.setdefault("warnings", [])
            if isinstance(warnings, list):
                for warning in calibration_warnings:
                    warning = normalize_video_copywriting_audio_calibration_warning(warning)
                    if warning and warning not in warnings:
                        warnings.append(warning)
            if hasattr(self, "append_backend_log"):
                for warning in calibration_warnings:
                    warning = normalize_video_copywriting_audio_calibration_warning(warning)
                    if not warning:
                        continue
                    self.append_backend_log(
                        f"{warning}；后续剧情桶会优先使用画面/OCR/videoBucket 证据，不把未确认对白当作硬事实。",
                        level="WARN",
                    )

    def prepare_video_copywriting_full_recognition_payloads(self, video_path, selected_model, task_id, evidence):
        reset_story_bucket_character_continuity(self, task_id)
        clips = evidence["clips"]
        subtitles = evidence["subtitles"]
        audio_segments = evidence["audio_segments"]
        audio_info = evidence["audio_info"]
        duration = evidence["duration"]
        scenes = evidence["scenes"]
        scene_source = evidence["scene_source"]
        acceleration_label = evidence["acceleration_label"]
        early_clip_payloads = evidence.get("early_clip_payloads")
        frame_evidence_plan = evidence.get("frame_evidence_plan")
        clip_payloads = []
        frame_total = 0
        total = len(clips)
        recognition_start = 0.39
        recognition_span = 0.51
        prepare_span = 0.20
        ai_span = recognition_span - prepare_span
        self.get_video_copywriting_clip_result_dir(video_path, task_id)
        self.require_video_copywriting_audio_calibration_ready_for_bucket(
            audio_segments,
            audio_info,
            subtitles=subtitles,
            duration=duration,
        )
        if total:
            if total <= 40:
                queue_log_points = range(1, total + 1)
            else:
                step = max(1, total // 20)
                queue_log_points = sorted({1, total, *range(step, total + 1, step)})
            for queue_index in queue_log_points:
                self.append_backend_log(f"已加入任务队列：视频 {queue_index} / {total}")
        used_early_payloads = False
        if early_clip_payloads:
            early_integrity_issues = self.inspect_video_copywriting_source_payload_integrity(
                clips,
                early_clip_payloads,
            )
            if early_integrity_issues:
                self.append_backend_log(
                    "前置画面证据完整性检查未通过，废弃预热结果并完整重建："
                    + "；".join(early_integrity_issues[:6]),
                    level="WARN",
                )
                early_clip_payloads = None
        if early_clip_payloads:
            used_early_payloads = True
            for item in early_clip_payloads:
                clip = item.get("clip") or {}
                start = float(clip.get("start_time", 0.0) or 0.0)
                end = float(clip.get("end_time", 0.0) or 0.0)
                item["subtitle_text"] = self.format_video_copywriting_subtitle_evidence(subtitles, start, end)
                item["audio_text"] = self.format_video_copywriting_audio_evidence(audio_segments, start, end)
                item["audio_info"] = audio_info
            parallel_clip_payloads = early_clip_payloads
            self.append_video_copywriting_backend_progress(
                "流水线证据准备",
                recognition_start,
                f"已复用前置画面证据 {len(parallel_clip_payloads)}/{total}，正在回填 OCR/ASR 文本",
                task_id=task_id,
                force=True,
                task_key="pipeline-evidence",
            )
        else:
            parallel_clip_payloads = self.prepare_video_copywriting_video_clip_payloads(
                video_path,
                clips,
                subtitles,
                audio_segments,
                audio_info,
                task_id,
                recognition_start,
                prepare_span,
                acceleration_label,
                frame_evidence_plan=frame_evidence_plan,
                prewarmed_frames=0,
            )
        if parallel_clip_payloads is None:
            self.append_backend_log("视频桶证据准备暂未返回结果，正在重新生成 videoBucket + txt 证据。", level="INFO")
            parallel_clip_payloads = self.prepare_video_copywriting_video_clip_payloads(
                video_path,
                clips,
                subtitles,
                audio_segments,
                audio_info,
                task_id,
                recognition_start,
                prepare_span,
                acceleration_label,
                frame_evidence_plan=frame_evidence_plan,
                prewarmed_frames=0,
            )
        source_integrity_issues = self.inspect_video_copywriting_source_payload_integrity(
            clips,
            parallel_clip_payloads,
        )
        if source_integrity_issues and used_early_payloads:
            self.append_backend_log(
                "前置画面证据回填后仍不完整，正在从原视频完整重建："
                + "；".join(source_integrity_issues[:6]),
                level="WARN",
            )
            parallel_clip_payloads = self.prepare_video_copywriting_video_clip_payloads(
                video_path,
                clips,
                subtitles,
                audio_segments,
                audio_info,
                task_id,
                recognition_start,
                prepare_span,
                acceleration_label,
                frame_evidence_plan=frame_evidence_plan,
                prewarmed_frames=0,
            )
            source_integrity_issues = self.inspect_video_copywriting_source_payload_integrity(
                clips,
                parallel_clip_payloads,
            )
        if source_integrity_issues:
            raise RuntimeError(
                "源片段证据完整性校验失败，已停止识别以避免漏片："
                + "；".join(source_integrity_issues[:8])
            )
        clip_payloads = list(parallel_clip_payloads or [])
        frame_total = sum(len(item.get("frame_infos") or []) for item in clip_payloads)

        if task_id != self.video_copywriting_task_id:
            return None
        source_clip_payloads = list(clip_payloads or [])
        source_evidence_integrity = {
            "ok": True,
            "expected_source_clips": len(clips),
            "prepared_source_clips": len(source_clip_payloads),
            "ordered_indexes": [int((item or {}).get("index", 0) or 0) for item in source_clip_payloads],
            "prewarmed": used_early_payloads,
            "policy": "complete-no-silent-reduction",
            "issues": [],
        }
        source_frame_total = int(frame_total or 0)
        story_bucket_payloads = self.build_video_copywriting_story_bucket_payloads(
            video_path,
            source_clip_payloads,
            subtitles,
            audio_segments,
            audio_info,
            duration,
            task_id=task_id,
        )
        if not story_bucket_payloads:
            self.video_copywriting_last_source_clip_payloads = source_clip_payloads
            self.video_copywriting_last_story_bucket_payloads = []
            self.video_copywriting_ai_unit_label = "剧情桶"
            self.append_backend_log(
                "剧情桶聚合失败：旧片段识别/抽帧图文兜底已关闭，本次停止，避免生成顺序混乱或笼统的文案证据。",
                level="ERROR",
            )
            self.append_video_copywriting_backend_progress(
                "剧情桶聚合",
                recognition_start + prepare_span,
                "剧情桶未生成，已停止旧片段路线",
                task_id=task_id,
                force=True,
                level="ERROR",
                task_key="story-bucket-required",
            )
            raise RuntimeError("剧情桶聚合失败，已停止识别以避免源片段证据丢失。")
        story_integrity_issues = self.inspect_video_copywriting_story_bucket_integrity(
            source_clip_payloads,
            story_bucket_payloads,
        )
        if story_integrity_issues:
            raise RuntimeError(
                "剧情桶证据完整性校验失败，已停止识别以避免漏片或乱序："
                + "；".join(story_integrity_issues[:8])
            )
        story_evidence_integrity = {
            "ok": True,
            "story_bucket_count": len(story_bucket_payloads),
            "expected_source_clips": len(source_clip_payloads),
            "covered_source_clips": sum(
                len(list((item or {}).get("source_clip_indexes") or []))
                for item in story_bucket_payloads
            ),
            "ordered_source_indexes": [
                int(source_index)
                for item in story_bucket_payloads
                for source_index in list((item or {}).get("source_clip_indexes") or [])
            ],
            "policy": "complete-no-silent-reduction",
            "issues": [],
        }
        clip_payloads = story_bucket_payloads
        total = len(clip_payloads)
        frame_total = sum(len(item.get("frame_infos") or []) for item in clip_payloads)
        recognition_unit_label = "剧情桶"
        self.video_copywriting_ai_unit_label = recognition_unit_label
        avg_bucket_seconds = sum(float(item.get("bucket_seconds", 0.0) or 0.0) for item in clip_payloads) / max(total, 1)
        self.video_copywriting_last_source_clip_payloads = source_clip_payloads
        self.video_copywriting_last_story_bucket_payloads = story_bucket_payloads
        bucket_policy = dict((clip_payloads[0] or {}).get("story_bucket_policy") or {})
        target_bucket_seconds = float(bucket_policy.get("target_seconds") or avg_bucket_seconds or 0.0)
        desired_bucket_count = int(bucket_policy.get("desired_bucket_count") or total or 0)
        self.append_backend_log(
            f"自适应剧情桶聚合完成：原始细片段 {len(source_clip_payloads)} -> 本素材剧情桶 {total}，"
            f"按当前视频时长预估 {desired_bucket_count} 个剧情桶 / {target_bucket_seconds:.1f}s 每桶，"
            f"主链路将生成 videoBucket 小视频 + txt，平均桶时长 {avg_bucket_seconds:.1f}s"
        )
        self.append_video_copywriting_backend_progress(
            "剧情桶聚合",
            recognition_start + prepare_span,
            f"按素材自动分桶：原始细片段 {len(source_clip_payloads)} -> 剧情桶 {total} | 目标 {target_bucket_seconds:.1f}s/桶 | 平均 {avg_bucket_seconds:.1f}s | videoBucket 小视频 + txt",
            task_id=task_id,
            force=True,
            task_key="story-bucket-merge",
        )
        self.after(
            0,
            lambda total=total, source_total=len(source_clip_payloads), target_bucket_seconds=target_bucket_seconds: self.set_video_copywriting_progress(
                recognition_start + prepare_span,
                "剧情桶聚合完成",
                hint=f"按素材自动分桶：原始细片段 {source_total} -> 剧情桶 {total}，目标 {target_bucket_seconds:.1f}s/桶，准备 videoBucket 小视频 + txt",
                cap=0.91,
                running=True,
            ),
        )
        provider_capability_profile = {}
        clip_results = {}
        pending_clip_payloads = []
        for item in clip_payloads:
            index = int((item or {}).get("index", 0) or 0)
            if index <= 0:
                pending_clip_payloads.append(item)
                continue
            cached_text = self.load_video_copywriting_clip_result(video_path, task_id, index)
            cache_source = "videoBucket同桶txt"
            if not cached_text:
                cached_text = self.load_video_copywriting_ai_clip_cache(video_path, selected_model, item)
                cache_source = f"AI{recognition_unit_label}缓存"
            if not cached_text:
                cached_text = self.load_video_copywriting_ai_batch_clip_cache(video_path, selected_model, item)
                cache_source = "AI批次缓存"
            if cached_text:
                cache_reusable, cached_quality = self.validate_video_copywriting_cached_clip_result_for_reuse(
                    cached_text,
                    item=item,
                    clip_index=index,
                    clip_total=total,
                    cache_source=cache_source,
                    recognition_unit_label=recognition_unit_label,
                )
                if not cache_reusable:
                    pending_clip_payloads.append(item)
                    continue
                clip_results[index] = cached_text
                register_story_bucket_confirmed_characters(
                    self,
                    task_id=task_id,
                    bucket_index=index,
                    result_text=cached_text,
                    quality_passed=bool(cached_quality.get("ok")),
                    source="quality_passed_story_bucket_cache",
                )
                try:
                    prefix = self.build_video_copywriting_bucket_prefix(video_path)
                    local_path, _key, _start, _end = self.build_video_copywriting_story_bucket_video_paths(
                        video_path,
                        item,
                        prefix,
                    )
                except Exception:
                    local_path = None
                self.restore_video_copywriting_cached_bucket_transport(item, local_path)
                if cache_source != "videoBucket同桶txt":
                    result_path = self.save_video_copywriting_clip_result(video_path, task_id, index, total, item.get("clip"), cached_text)
                    if not result_path:
                        self.append_backend_log(f"{recognition_unit_label} {index}/{total} 缓存未写入同桶txt：缺少 videoBucket 本地路径。", level="ERROR")
                self.append_video_copywriting_backend_progress(
                    "AI缓存复用",
                    recognition_start + prepare_span,
                    f"{recognition_unit_label} {index}/{total} 命中{cache_source}，已跳过模型请求",
                    task_id=task_id,
                    force=True,
                    task_key=f"ai-resume-cache-{index}",
                )
            else:
                pending_clip_payloads.append(item)

        reused_clips = len(clip_results)
        pending_count = len(pending_clip_payloads)
        self.video_copywriting_current_scene_source = scene_source
        has_user_bucket = self.resolve_video_copywriting_locked_user_bucket_route(task_id)
        clip_payloads, pending_clip_payloads, bucket_ready, media_transport_route = (
            self.prepare_video_copywriting_routed_bucket_evidence(
                video_path,
                clip_payloads,
                pending_clip_payloads,
                task_id,
                selected_model=selected_model,
                has_user_bucket=has_user_bucket,
            )
        )
        if pending_clip_payloads and media_transport_route in {
            "local_video_bucket_inline",
            "local_video_bucket_relay_url",
            "local_video_bucket_gemini_file_uri",
        }:
            physical_media = {
                str((item or {}).get("native_video_media_local_path") or "").strip()
                for item in pending_clip_payloads
                if str((item or {}).get("native_video_media_local_path") or "").strip()
            }
            self.append_video_copywriting_backend_progress(
                "原生视频媒体",
                recognition_start + prepare_span,
                (
                    f"{len(pending_clip_payloads)} 个待识别剧情桶复用 "
                    f"{len(physical_media)} 份物理视频；本地 videoBucket 通过锁定的"
                    "原生视频传输提交，剧情桶证据保持完整"
                ),
                task_id=task_id,
                force=True,
                task_key="local-video-bucket-inline",
            )
        elif not pending_clip_payloads:
            self.append_video_copywriting_backend_progress(
                "桶证据包",
                recognition_start + prepare_span,
                f"全部 {total} 个{recognition_unit_label}已命中质量缓存，跳过转码与上传",
                task_id=task_id,
                force=True,
                task_key="bucket-evidence-cache-skip",
            )
        resume_detail = f"断点恢复：已复用 {reused_clips}/{total}，待识别 {pending_count}"
        if reused_clips:
            self.append_backend_log(f"{resume_detail}。已成功{recognition_unit_label}不会再次请求模型，只处理未命中缓存的{recognition_unit_label}。")
        self.append_video_copywriting_backend_progress(
            "AI批量全感知识别",
            recognition_start + prepare_span,
            resume_detail,
            task_id=task_id,
            force=True,
            task_key="ai-resume",
        )
        self.after(
            0,
            lambda reused_clips=reused_clips, pending_count=pending_count: self.set_video_copywriting_progress(
                recognition_start + prepare_span,
                "正在断点续跑AI识别" if pending_count else f"已复用全部{recognition_unit_label}识别结果",
                hint=f"已复用 {reused_clips}/{total} 个成功{recognition_unit_label}，待识别 {pending_count} 个{recognition_unit_label}",
                cap=0.91,
                running=True,
            ),
        )
        return {
            "clip_payloads": clip_payloads,
            "source_clip_payloads": source_clip_payloads,
            "source_evidence_integrity": source_evidence_integrity,
            "story_evidence_integrity": story_evidence_integrity,
            "source_frame_total": source_frame_total,
            "frame_total": frame_total,
            "total": total,
            "recognition_start": recognition_start,
            "recognition_span": recognition_span,
            "prepare_span": prepare_span,
            "ai_span": ai_span,
            "recognition_unit_label": recognition_unit_label,
            "provider_capability_profile": provider_capability_profile,
            "media_transport_route": media_transport_route,
            "bucket_ready": bucket_ready,
            "clip_results": clip_results,
            "pending_clip_payloads": pending_clip_payloads,
            "reused_clips": reused_clips,
            "pending_count": pending_count,
        }

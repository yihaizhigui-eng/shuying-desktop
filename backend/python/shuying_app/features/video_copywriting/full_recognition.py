# -*- coding: utf-8 -*-
"""Video copywriting full-sensing recognition orchestration."""

from __future__ import annotations

from shuying_app.services.ai_runtime_model_helpers import (
    is_model_placeholder,
    is_video_copywriting_auto_fast_model,
)
from shuying_app.services.hardware_task_gate import (
    HardwareTaskGate,
    hardware_task_mutex_name,
)
from shuying_app.services.vision_task_lock import VisionTaskLock

from .full_recognition_ai import VideoCopywritingFullRecognitionAIMixin
from .full_recognition_config import (
    _dep,
    configure_video_copywriting_full_recognition_dependencies,
    get_video_copywriting_acceleration_label,
    redact_ai_secret,
)
from .full_recognition_context import VideoCopywritingFullRecognitionContextMixin
from .full_recognition_evidence import VideoCopywritingFullRecognitionEvidenceMixin
from .full_recognition_media import VideoCopywritingFullRecognitionMediaMixin
from .full_recognition_payloads import VideoCopywritingFullRecognitionPayloadMixin
from .full_recognition_routing import (
    BUCKET_MODE_WITH_BUCKET,
    BUCKET_MODE_WITHOUT_BUCKET,
    VideoRecognitionRouteContract,
    VideoRecognitionRouteDriftError,
)


class VideoCopywritingFullRecognitionMixin(
    VideoCopywritingFullRecognitionMediaMixin,
    VideoCopywritingFullRecognitionEvidenceMixin,
    VideoCopywritingFullRecognitionPayloadMixin,
    VideoCopywritingFullRecognitionAIMixin,
    VideoCopywritingFullRecognitionContextMixin,
):
    def prepare_video_copywriting_hardware_evidence(
        self,
        video_path,
        duration,
        task_id,
        acceleration_label,
        *,
        selected_model="",
    ):
        waited = False

        def notify_wait():
            nonlocal waited
            waited = True
            self.append_backend_log(
                "本机媒体加速资源正在被另一项任务使用；视频识别已独立启动，正在等待本机证据阶段。"
            )
            self.append_video_copywriting_backend_progress(
                "等待本机媒体资源",
                0.01,
                "仅本机分镜/OCR/ASR 证据阶段排队；其他组件与远程 API 不受影响",
                task_id=task_id,
                force=True,
                task_key="local-media-resource-wait",
            )

        with HardwareTaskGate(
            name=hardware_task_mutex_name(),
            cancel_requested=lambda: task_id != self.video_copywriting_task_id,
            on_wait=notify_wait,
        ):
            if waited:
                self.append_backend_log("已取得本机媒体加速资源，继续准备视频识别证据。")
            return self.prepare_video_copywriting_full_recognition_evidence(
                video_path,
                duration,
                task_id,
                acceleration_label,
                selected_model=selected_model,
            )

    @staticmethod
    def _video_copywriting_is_automatic_model_request(selected_model):
        return bool(
            is_video_copywriting_auto_fast_model(selected_model)
            or is_model_placeholder(selected_model)
        )

    def lock_video_copywriting_native_video_route(
        self,
        *,
        task_id,
        provider,
        native_video_route,
        automatic_selection,
    ):
        route = self.require_video_copywriting_native_video_route(
            native_video_route=native_video_route,
            task_id=task_id,
        )
        task_key = str(task_id)
        vision_lock = getattr(self, "video_copywriting_vision_task_lock", None)
        if not isinstance(vision_lock, VisionTaskLock) or vision_lock.task_id != task_key:
            vision_lock = VisionTaskLock(task_key)
            self.video_copywriting_vision_task_lock = vision_lock
        lock_values = {
            "provider_identity": route["provider_identity"],
            "selected_model": route["selected_model"],
            "protocol": route["protocol"],
            "capability_route": route["capability_route"],
        }
        if automatic_selection:
            selection = vision_lock.resolve_auto_once(lambda: dict(lock_values))
        else:
            selection = vision_lock.bind_manual(**lock_values)
        # resolve_auto_once deliberately runs its resolver only once; this
        # explicit check also validates every repeated full-recognition entry.
        vision_lock.assert_matches(**lock_values)
        candidate_contract = VideoRecognitionRouteContract.from_preflight(
            task_id=task_id,
            provider=provider,
            native_video_route=route,
            selection_mode=selection.selection_mode,
        )
        route_contract = getattr(
            self, "video_copywriting_recognition_route_contract", None
        )
        if (
            isinstance(route_contract, VideoRecognitionRouteContract)
            and route_contract.task_id == str(task_id)
        ):
            route_contract.assert_matches(candidate_contract)
        else:
            route_contract = candidate_contract
            self.video_copywriting_recognition_route_contract = route_contract
        return route_contract

    def reuse_video_copywriting_recognition_route_contract(
        self,
        *,
        task_id,
        selected_model,
        automatic_selection,
        has_user_bucket,
    ):
        route_contract = getattr(
            self, "video_copywriting_recognition_route_contract", None
        )
        if not (
            isinstance(route_contract, VideoRecognitionRouteContract)
            and route_contract.task_id == str(task_id)
        ):
            return None

        requested_bucket_mode = (
            BUCKET_MODE_WITH_BUCKET
            if has_user_bucket
            else BUCKET_MODE_WITHOUT_BUCKET
        )
        differences = {}
        if route_contract.bucket_mode != requested_bucket_mode:
            differences["bucket_mode"] = (
                route_contract.bucket_mode,
                requested_bucket_mode,
            )
        if not automatic_selection:
            requested_model = str(selected_model or "").strip()
            if requested_model != route_contract.selected_model:
                differences["selected_model"] = (
                    route_contract.selected_model,
                    requested_model,
                )
        if differences:
            raise VideoRecognitionRouteDriftError(str(task_id), differences)

        vision_lock = getattr(self, "video_copywriting_vision_task_lock", None)
        if not isinstance(vision_lock, VisionTaskLock) or vision_lock.task_id != str(task_id):
            raise RuntimeError("视频识别任务路线快照存在，但模型路线锁缺失，已停止识别。")
        vision_lock.assert_matches(
            provider_identity=route_contract.provider_identity,
            selected_model=route_contract.selected_model,
            protocol=route_contract.protocol,
            capability_route=route_contract.capability_route,
        )
        return route_contract

    def run_video_copywriting_full_recognition(self, video_path, selected_model, task_id):
        automatic_selection = self._video_copywriting_is_automatic_model_request(selected_model)
        get_bucket_settings = getattr(self, "get_bucket_proxy_effective_settings", None)
        try:
            bucket_settings = get_bucket_settings() if callable(get_bucket_settings) else {}
        except Exception as error:
            raise RuntimeError(
                f"无法在识别开始前确定客户存储桶路由：{redact_ai_secret(str(error))[:180]}"
            ) from error
        has_user_bucket = bool(bucket_settings)
        route_contract = self.reuse_video_copywriting_recognition_route_contract(
            task_id=task_id,
            selected_model=selected_model,
            automatic_selection=automatic_selection,
            has_user_bucket=has_user_bucket,
        )
        if route_contract is None:
            selection = self.resolve_video_copywriting_full_recognition_selection(
                selected_model
            )
            provider = selection["provider"]
            selected_model = selection["selected_model"]
            native_video_route = self.build_video_copywriting_native_video_route(
                selected_model,
                provider,
                has_user_bucket=has_user_bucket,
            )
            native_video_route.update(
                {"version": 1, "task_id": task_id, "locked": True}
            )
            route_contract = self.lock_video_copywriting_native_video_route(
                task_id=task_id,
                provider=provider,
                native_video_route=native_video_route,
                automatic_selection=automatic_selection,
            )
        provider = route_contract.provider
        selected_model = route_contract.selected_model
        native_video_route = route_contract.native_video_route
        has_user_bucket = route_contract.bucket_mode == BUCKET_MODE_WITH_BUCKET
        self.video_copywriting_native_video_route = dict(native_video_route)
        self.video_copywriting_media_route_state = dict(native_video_route)
        self.video_copywriting_has_user_bucket = has_user_bucket
        self.video_copywriting_media_transport_route = native_video_route["media_transport_route"]
        self.video_copywriting_full_recognition_selection = {
            "task_id": task_id,
            "provider": provider,
            "selected_model": selected_model,
            "route_contract": route_contract,
        }
        self.append_backend_log(
            "视频识别模型与原生视频路线已锁定："
            f"{selected_model} | {native_video_route['protocol']} | "
            f"{native_video_route['native_video_input']} | "
            + (
                "媒体来自客户存储桶签名 URL。"
                if native_video_route["media_transport_route"] == "user_bucket_signed_url"
                else (
                    "媒体由客户电脑生成动态 videoBucket，经述影 API 请求内转发且不在服务器落盘；"
                    "客户存储桶仅保存素材与证据。"
                    if has_user_bucket
                    else "媒体由客户电脑生成动态 videoBucket，经述影 API 请求内转发且不在服务器落盘。"
                )
            )
        )
        runtime = self.prepare_video_copywriting_full_recognition_media(
            video_path,
            selected_model,
            task_id,
        )
        if runtime.get("provider") != provider or runtime.get("selected_model") != selected_model:
            raise RuntimeError("媒体准备阶段改变了已锁定的视频模型或厂商，已停止识别。")
        duration = runtime["duration"]
        acceleration_label = runtime["acceleration_label"]
        evidence = self.prepare_video_copywriting_hardware_evidence(
            video_path,
            duration,
            task_id,
            acceleration_label,
            selected_model=selected_model,
        )
        if evidence is None:
            return ""
        evidence["duration"] = duration
        evidence["acceleration_label"] = acceleration_label

        state = self.prepare_video_copywriting_full_recognition_payloads(
            video_path,
            selected_model,
            task_id,
            evidence,
        )
        if state is None:
            return ""
        state["recognition_model"] = selected_model
        state["native_video_route"] = dict(native_video_route)
        state["vision_task_lock"] = self.video_copywriting_vision_task_lock.snapshot
        state["recognition_route_contract"] = route_contract.snapshot

        if not self.run_video_copywriting_full_recognition_ai_batches(
            video_path,
            selected_model,
            provider,
            task_id,
            state,
        ):
            return ""

        return self.build_video_copywriting_full_recognition_context(
            video_path,
            selected_model,
            task_id,
            evidence,
            state,
        )


__all__ = [
    "VideoCopywritingFullRecognitionMixin",
    "configure_video_copywriting_full_recognition_dependencies",
    "get_video_copywriting_acceleration_label",
    "redact_ai_secret",
]

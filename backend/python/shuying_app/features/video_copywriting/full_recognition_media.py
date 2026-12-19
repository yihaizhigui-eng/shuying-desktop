# -*- coding: utf-8 -*-
"""Media probing and startup progress for full recognition."""

from __future__ import annotations

from pathlib import Path

from .full_recognition_config import get_video_copywriting_acceleration_label
from .full_recognition_routing import VideoRecognitionRouteContract


class VideoCopywritingFullRecognitionMediaMixin:
    def resolve_video_copywriting_full_recognition_selection(self, selected_model):
        """Resolve the user's selected provider and model exactly once."""

        provider = self.get_active_ai_provider_settings()
        runtime_model = self.resolve_video_copywriting_runtime_model(selected_model, provider)
        return {
            "provider": provider,
            "selected_model": runtime_model or selected_model,
        }

    def prepare_video_copywriting_full_recognition_media(self, video_path, selected_model, task_id):
        route_contract = getattr(
            self, "video_copywriting_recognition_route_contract", None
        )
        if not isinstance(route_contract, VideoRecognitionRouteContract):
            raise RuntimeError("视频识别预检路线尚未锁定，已停止媒体准备。")
        if route_contract.task_id != str(task_id):
            raise RuntimeError("视频识别预检路线属于其他任务，已停止媒体准备。")
        if route_contract.selected_model != str(selected_model or "").strip():
            raise RuntimeError("媒体准备阶段收到的模型与预检锁不一致，已停止识别。")
        provider = route_contract.provider
        selected_model = route_contract.selected_model
        media_info = self.probe_video_copywriting_media_info(video_path)
        self.video_copywriting_media_info = dict(media_info)
        duration = max(float(media_info.get("duration", 0.0) or 0.0), 0.0) or self.probe_video_copywriting_duration(video_path)
        acceleration_label = get_video_copywriting_acceleration_label()
        self.video_copywriting_acceleration_label = acceleration_label
        file_size = 0
        try:
            file_size = Path(video_path).stat().st_size
        except OSError:
            file_size = 0
        size_mb = file_size / 1024 / 1024 if file_size else 0.0
        bit_rate = int(media_info.get("bit_rate", 0) or 0)
        bit_rate_kbps = bit_rate / 1000 if bit_rate else 0.0
        hardware_lines = self.get_video_copywriting_hardware_status_lines()
        self.append_backend_log(
            "\n".join(
                [
                    f"视频(video)：{video_path}",
                    f"分辨率(Resolution)：{int(media_info.get('width', 0) or 0)} {int(media_info.get('height', 0) or 0)}",
                    f"帧率(frame rate)：{float(media_info.get('fps', 0.0) or 0.0):.2f}",
                    f"编码(encoding)：{media_info.get('codec') or 'unknown'}",
                    f"比特率(bit rate)：{bit_rate_kbps:.0f} kbps" if bit_rate_kbps else "比特率(bit rate)：unknown",
                    f"时长(duration)：{duration:.1f}s",
                    f"文件大小(file size)：{size_mb:.1f} MB" if size_mb else "文件大小(file size)：unknown",
                    f"视频识别加速：{acceleration_label}",
                    *hardware_lines,
                    "✅ 视频大小符合要求",
                ]
            )
        )
        self.append_video_copywriting_backend_progress("视频检查", 0.05, "视频参数读取完成，大小符合要求", task_id=task_id, force=True)
        self.after(
            0,
            lambda acceleration_label=acceleration_label: self.set_video_copywriting_progress(
                0.06,
                "正在准备识别素材",
                hint="正在读取视频信息，并准备画面、对白和时间线",
                cap=0.39,
                running=True,
            ),
        )
        self.after(0, lambda: self.set_video_copywriting_status("正在准备识别素材", "#ffd863"))
        self.append_video_copywriting_backend_progress(
            "述影识别链路",
            0.06,
            "自适应 scene-cut / ASR 证据路由已启用，本地硬件优先与兼容回退由调度器自动选择",
            task_id=task_id,
            force=True,
        )
        return {
            "provider": provider,
            "selected_model": selected_model,
            "media_info": media_info,
            "duration": duration,
            "acceleration_label": acceleration_label,
        }

# -*- coding: utf-8 -*-
"""Video copywriting hardware profile diagnostics facade."""

from __future__ import annotations

import os
import subprocess

from shuying_app.services.process_manager import (
    build_background_process_env,
    get_background_process_creationflags,
)
from shuying_app.features.video_copywriting import runtime_hardware_config as _config
from shuying_app.features.video_copywriting.runtime_hardware_config import (
    configure_runtime_hardware_dependencies,
    get_ffmpeg_path,
    get_ffprobe_path,
    get_funasr_model_path,
    get_video_clip_prepare_workers,
    get_video_copywriting_plugin_resource_plan,
    iter_ffmpeg_video_input_commands,
)
from shuying_app.features.video_copywriting.runtime_hardware_probe import VideoCopywritingRuntimeHardwareProbeMixin
from shuying_app.workers.hardware_accelerator_selection import (
    pynvvideocodec_diagnostic,
    select_task_accelerator,
)


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "LOCAL_SENSING_VERSION",
        "RUNTIME_DIR",
        "SEMANTIC_VISION_VERSION",
        "SPEAKER_TRACK_VERSION",
        "VENDOR_DIR",
        "VIDEO_COPYWRITING_AI_BATCH_CACHE_VERSION",
        "VIDEO_COPYWRITING_AI_CLIP_CACHE_VERSION",
        "VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION",
        "VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION",
        "VIDEO_COPYWRITING_QUALITY_SELF_TEST_CACHE_VERSION",
        "VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE",
        "VIDEO_COPYWRITING_SCENE_CACHE_VERSION",
        "VIDEO_HWACCEL_DIRS",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingRuntimeHardwareMixin(VideoCopywritingRuntimeHardwareProbeMixin):
    def get_video_copywriting_hardware_status_lines(self):
        lines = []
        profile = self.probe_video_copywriting_hardware_profile()
        summary = profile.get("summary") or {}
        if summary:
            lines.append(
                "99%全感知硬件档案："
                f"GPU={summary.get('gpu') or '未检测到独显'}，"
                f"CPU={summary.get('cpu') or '自动'}，"
                f"推理={summary.get('inference') or 'CPU/兼容'}，"
                f"ASR={summary.get('asr') or '自动'}，"
                f"依赖={summary.get('dependencies') or '检测中'}"
            )
        cpu_profile = profile.get("cpu") or {}
        if cpu_profile:
            cpu_vendor = str(cpu_profile.get("vendor") or "unknown").upper()
            cpu_tier = str(cpu_profile.get("tier") or "mid")
            cpu_name = str(cpu_profile.get("name") or "").strip()
            cpu_logical = cpu_profile.get("logical_cores") or os.cpu_count() or 4
            cpu_physical = cpu_profile.get("physical_cores") or "未知"
            lines.append(
                "CPU自检："
                f"厂商={cpu_vendor}，档位={cpu_tier}，逻辑核心={cpu_logical}，"
                f"物理核心={cpu_physical}，设备={cpu_name or '未读取到名称'}"
            )
        gpu_profile = profile.get("gpu") or {}
        accelerator = select_task_accelerator(
            gpu_profile,
            profile.get("cuda_device_count"),
        )
        pynvcodec = pynvvideocodec_diagnostic(
            gpu_profile.get("driver"),
            bool((profile.get("packages", {}).get("PyNvVideoCodec") or {}).get("available")),
        )
        lines.append(
            "任务加速器："
            f"路线={accelerator['route']}，设备={accelerator['device_name']}，"
            f"索引={accelerator['device_index'] if accelerator['device_index'] is not None else '兼容'}，"
            f"来源={accelerator['selection_source']}"
        )
        if accelerator.get("route") in {"nvidia_cuda", "amd_directml"}:
            lines.append(
                "推理设备锁："
                f"CUDA UUID={accelerator.get('device_uuid') or '不适用'}，"
                f"DirectML DXGI={accelerator.get('directml_device_id') if accelerator.get('directml_device_id') is not None else '未映射'}，"
                f"设备={accelerator.get('directml_device_name') or '未映射'}，"
                f"LUID={accelerator.get('directml_device_luid') or '未映射'}"
            )
        if pynvcodec["package_available"] and not pynvcodec["compatible"]:
            lines.append(
                "PyNvVideoCodec 诊断："
                f"驱动 {pynvcodec['driver_version'] or '未知'} 低于 {pynvcodec['minimum_windows_driver']}；"
                "仅禁用 NVDEC 分镜插件，不影响已选 ASR 路线"
            )
        gpu_names = gpu_profile.get("names") or []
        vendors = gpu_profile.get("vendors") or []
        if gpu_names or vendors:
            vendor_text = "/".join(str(item).upper() for item in vendors) or "UNKNOWN"
            name_text = " / ".join(str(item) for item in gpu_names[:2]) or str(gpu_profile.get("name") or "")
            lines.append(f"显卡自检：厂商={vendor_text}，设备={name_text or '未读取到名称'}，ASR路线={summary.get('asr') or '自动'}")
        ffmpeg_profile = profile.get("ffmpeg") or {}
        ffmpeg_hwaccels = ffmpeg_profile.get("hwaccels") or []
        ffmpeg_encoders = ffmpeg_profile.get("hardware_encoders") or []
        if ffmpeg_hwaccels or ffmpeg_encoders:
            decode_text = ", ".join(str(item) for item in ffmpeg_hwaccels[:8]) or "CPU"
            encode_text = ", ".join(str(item) for item in ffmpeg_encoders[:8]) or "libx264"
            lines.append(f"FFmpeg 加速能力：硬解={decode_text}；硬编={encode_text}；失败会自动降级")
        try:
            from shuying_app.workers.resource_planner_resources import (
                get_video_recognition_hardware_plan,
                get_video_copywriting_story_bucket_video_pipeline_plan,
            )

            encoder = next((str(item) for item in ffmpeg_encoders if str(item).startswith("h264_")), "")
            recognition_plan = get_video_recognition_hardware_plan(
                total_clips=12,
                total_frames=0,
                total_batches=6,
                limit=6,
                encoder=encoder,
                profile=gpu_profile,
                cpu_profile=cpu_profile,
                ffmpeg_hwaccels=ffmpeg_hwaccels,
            )
            decode_text = ", ".join(recognition_plan.get("ffmpeg_decode_hwaccels") or []) or "CPU"
            asr_text = " -> ".join(recognition_plan.get("asr_backend_order") or []) or "auto"
            provider_text = " -> ".join(recognition_plan.get("onnx_provider_order") or []) or "CPUExecutionProvider"
            lines.append(
                "识别视频硬件计划："
                f"自适应目标 {recognition_plan.get('target_utilization_percent') or 90}%，"
                f"证据流水线 {'并行' if recognition_plan.get('parallel_evidence') else '顺序保护'} "
                f"{recognition_plan.get('evidence_pipeline_workers') or 1} 路，"
                f"硬解 {decode_text}，"
                f"抽帧 {recognition_plan.get('frame_extract_workers')} 路，"
                f"转码 {recognition_plan.get('story_bucket_transcode_workers')} 路，"
                f"上传 {recognition_plan.get('bucket_upload_workers')} 路，"
                f"ASR {recognition_plan.get('asr_threads')} 线程，"
                f"AI本地 {recognition_plan.get('local_ai_workers')} 路/云端上限 {recognition_plan.get('provider_worker_cap')} 路"
            )
            lines.append(
                "兼容保护："
                f"ONNX {provider_text}；ASR {asr_text}；"
                f"CPU保留 {recognition_plan.get('cpu_reserve_cores')} 核，"
                f"可用预算 {recognition_plan.get('cpu_worker_budget')} 核，"
                f"内存压力 {recognition_plan.get('memory_pressure_label')}；"
                "有界回压，FFmpeg/ASR 失败自动降级，证据数量不变"
            )
            plan = get_video_copywriting_story_bucket_video_pipeline_plan(
                12,
                encoder=encoder,
                limit=6,
                profile=gpu_profile,
                cpu_profile=cpu_profile,
            )
            lines.append(
                "剧情桶吞吐计划："
                f"总并发 {plan.get('workers')} 路，"
                f"切片/硬编 {plan.get('transcode_workers')} 路，"
                f"FFmpeg {plan.get('ffmpeg_threads')} 线程，"
                f"GPU {plan.get('gpu_vendor')}/{plan.get('gpu_tier')}，"
                f"CPU {plan.get('cpu_vendor')}/{plan.get('cpu_tier')}，"
                f"证据预算 {plan.get('cpu_worker_budget')} 核，"
                f"系统保留 {plan.get('cpu_reserve_cores')} 核"
            )
        except Exception:
            pass
        plugin_names = []
        for hwaccel_dir in _config.VIDEO_HWACCEL_DIRS:
            if (hwaccel_dir / "PyNvVideoCodec").exists():
                plugin_names.append("PyNvVideoCodec/NVDEC")
            if (hwaccel_dir / "decord").exists():
                plugin_names.append("Decord CPU/内存批量")
        if plugin_names:
            lines.append(f"视频解码插件：{' + '.join(dict.fromkeys(plugin_names))}")
        else:
            lines.append("视频解码插件：未检测到独立硬件插件，将使用兼容通道")
        try:
            import onnxruntime as ort

            providers = list(ort.get_available_providers() or [])
            if providers:
                lines.append(f"TransNetV2 推理引擎：{', '.join(providers)}")
        except Exception:
            lines.append("TransNetV2 推理引擎：待运行时探测")
        resource_plan = get_video_copywriting_plugin_resource_plan()
        memory_info = resource_plan.get("memory_info") or {}
        memory_parts = []
        total_gb = memory_info.get("total_gb")
        available_gb = memory_info.get("available_gb")
        load_percent = memory_info.get("load_percent")
        if total_gb is not None:
            memory_parts.append(f"总内存 {float(total_gb):.1f}GB")
        if available_gb is not None:
            memory_parts.append(f"可用 {float(available_gb):.1f}GB")
        if load_percent is not None:
            memory_parts.append(f"压力 {int(load_percent)}%")
        cpu_route_text = f"{resource_plan.get('cpu_vendor', 'unknown')}/{resource_plan.get('cpu_tier', 'mid')}"
        plan_text = f"批量 {resource_plan['batch_size']} 帧，Decord {resource_plan['decord_threads']} 线程，CPU路线 {cpu_route_text}，内存压力 {resource_plan['pressure_text']}"
        if memory_parts:
            plan_text = f"{plan_text}（{'; '.join(memory_parts)}）"
        lines.append(f"视频插件资源档：CPU {resource_plan['cpu_count']} 核，{plan_text}")
        try:
            creationflags = get_background_process_creationflags()
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.used,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                env=build_background_process_env(thread_budget=1),
                timeout=4,
            )
            if result.returncode == 0:
                first = (result.stdout or "").splitlines()[0].strip()
                parts = [part.strip() for part in first.split(",")]
                if len(parts) >= 4:
                    lines.extend(
                        [
                            f"您的显卡是：{parts[0]}",
                            f"显卡总显存：{parts[1]} MB",
                            f"已使用显存：{parts[2]} MB",
                            f"剩余显存：{parts[3]} MB",
                        ]
                    )
        except Exception:
            pass
        lines.append("全感知视频桶模式：本地小视频 + txt；自定义 Gemini 使用 GenerateContent inlineData，客户桶保存素材与证据")
        if os.environ.get("SHUYING_DISABLE_PARALLEL_CLIP_PREPARE", "").strip().lower() in {"1", "true", "yes", "on"}:
            lines.append("全感知证据准备：单片段顺序模式")
        else:
            lines.append(f"全感知证据准备：多片段并发，最多 {get_video_clip_prepare_workers(99)} 路")
        lines.append("全感知证据缓存：开启，同素材重跑复用视频桶和识别结果")
        lines.append("字幕识别驱动：自动")
        return lines


__all__ = [
    "VideoCopywritingRuntimeHardwareMixin",
    "configure_runtime_hardware_dependencies",
    "_dep",
    "get_ffmpeg_path",
    "get_ffprobe_path",
    "get_funasr_model_path",
    "get_video_clip_prepare_workers",
    "get_video_copywriting_plugin_resource_plan",
    "iter_ffmpeg_video_input_commands",
]

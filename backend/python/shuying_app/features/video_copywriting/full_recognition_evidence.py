# -*- coding: utf-8 -*-
"""Parallel scene, subtitle, audio, and early payload evidence preparation."""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import time
from pathlib import Path

from shuying_app.features.subtitle_ocr.runtime_ocr_compat import (
    append_subocr_backend_arg,
    normalize_subocr_backend,
)
from shuying_app.services.process_manager import get_background_process_creationflags
from shuying_app.workers.hardware_accelerator_selection import select_task_accelerator
from shuying_app.workers.resource_planner_resources import (
    get_system_memory_info,
    get_video_recognition_execution_policy,
)

from . import media_evidence as media_evidence_config
from .full_recognition_config import redact_ai_secret
from .scene_jiying_modelapi_runtime import get_video_evidence_engine_route


def should_stagger_video_copywriting_local_evidence(policy=None):
    mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().lower()
    if mode in {"stagger", "smooth", "safe"}:
        return True
    try:
        active_policy = dict(policy or get_video_recognition_execution_policy() or {})
        return not bool(active_policy.get("parallel_evidence"))
    except Exception:
        memory_info = get_system_memory_info()
        available_gb = memory_info.get("available_gb")
        load_percent = memory_info.get("load_percent")
        return bool(
            (os.cpu_count() or 4) < 8
            or (available_gb is not None and available_gb < 4)
            or (load_percent is not None and load_percent >= 84)
        )


def should_prewarm_video_copywriting_clip_payloads(duration, clip_count=0):
    mode = os.environ.get("SHUYING_EARLY_VIDEO_PAYLOAD_PREWARM", "").strip().lower()
    if mode in {"0", "false", "no", "off", "disable", "disabled"}:
        return False
    if mode in {"1", "true", "yes", "on", "force", "forced"}:
        return True
    try:
        seconds = max(float(duration or 0.0), 0.0)
    except (TypeError, ValueError):
        seconds = 0.0
    try:
        count = max(int(clip_count or 0), 0)
    except (TypeError, ValueError):
        count = 0
    max_seconds = 1800.0
    max_clips = 160
    return seconds <= max_seconds and count <= max_clips


class VideoCopywritingFullRecognitionEvidenceMixin:
    def wait_video_copywriting_evidence_future_result(
        self,
        future,
        label,
        task_id,
        *,
        progress_ratio=0.0,
        task_key="evidence-future",
        log_interval=30.0,
    ):
        started = time.monotonic()
        last_log = started
        while True:
            if task_id != self.video_copywriting_task_id:
                future.cancel()
                return None
            try:
                return future.result(timeout=1.0)
            except concurrent.futures.TimeoutError:
                now = time.monotonic()
                if now - last_log >= max(float(log_interval or 30.0), 5.0):
                    elapsed = int(now - started)
                    self.append_backend_log(f"{label}仍在处理：已等待 {elapsed}s")
                    self.append_video_copywriting_backend_progress(
                        "流水线证据准备",
                        progress_ratio,
                        f"{label}仍在处理 | 已等待 {elapsed}s",
                        task_id=task_id,
                        force=True,
                        task_key=task_key,
                    )
                    last_log = now

    def get_video_copywriting_ocr_runtime_settings(self):
        fps = int(getattr(media_evidence_config, "VIDEO_COPYWRITING_OCR_FPS", 12) or 12)
        min_subtitle_ms = int(getattr(media_evidence_config, "VIDEO_COPYWRITING_OCR_MIN_SUBTITLE_MS", 250) or 250)
        target_language = str(getattr(media_evidence_config, "VIDEO_COPYWRITING_OCR_TARGET_LANGUAGE", "auto") or "auto")
        return max(fps, 1), max(min_subtitle_ms, 100), target_language if target_language in {"auto", "zh"} else "auto"

    def default_video_copywriting_subocr_backend(self):
        policy = getattr(self, "video_copywriting_execution_policy", {}) or {}
        selected = str(policy.get("ocr_backend") or "").strip().lower()
        if selected in {"auto", "cpu"}:
            return selected
        value = os.environ.get("SHUYING_SUBOCR_BACKEND", "").strip().lower()
        return "cpu" if value in {"cpu", "safe"} else "auto"

    def parse_video_copywriting_subocr_stamp(self, value):
        value = str(value or "").strip().replace("，", ".").replace(",", ".")
        parts = value.split(":")
        try:
            if len(parts) == 3:
                return max(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]), 0.0)
            if len(parts) == 2:
                return max(int(parts[0]) * 60 + float(parts[1]), 0.0)
            return max(float(value or 0.0), 0.0)
        except (TypeError, ValueError):
            return 0.0

    def parse_video_copywriting_subocr_lines(self, text):
        segments = []
        pattern = re.compile(r"^\[(?P<start>[0-9:.，,]+)\s*-\s*(?P<end>[0-9:.，,]+)\]\s*(?P<text>.+?)\s*$")
        for raw_line in str(text or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            match = pattern.match(line)
            if not match:
                continue
            start = self.parse_video_copywriting_subocr_stamp(match.group("start"))
            end = self.parse_video_copywriting_subocr_stamp(match.group("end"))
            content = re.sub(r"\s+", " ", match.group("text")).strip()
            if content:
                segments.append({"start": start, "end": max(end, start), "text": content})
        return segments

    def subtitle_payload_to_video_copywriting_segments(self, subtitle):
        if not isinstance(subtitle, dict):
            return []
        try:
            start = max(float(subtitle.get("start_us", 0) or 0) / 1000000.0, 0.0)
            end = max(float(subtitle.get("end_us", 0) or 0) / 1000000.0, start)
        except (TypeError, ValueError):
            return []
        texts = subtitle.get("texts") or []
        if isinstance(texts, str):
            texts = [texts]
        segments = []
        iterable = texts if isinstance(texts, (list, tuple)) else []
        for text in iterable:
            content = re.sub(r"\s+", " ", str(text or "")).strip()
            if content:
                segments.append({"start": start, "end": end, "text": content})
        return segments

    def parse_video_copywriting_subocr_output(self, output):
        subtitles = []
        error_payload = {}
        diagnostic_payload = {}
        for raw_line in str(output or "").splitlines():
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(payload, dict):
                continue
            event = payload.get("event")
            if event == "reset_subtitles":
                subtitles = []
            elif event == "diagnostic":
                # The runner emits one runtime diagnostic followed by narrower
                # anchor/layout diagnostics. Keep the execution-device facts
                # instead of replacing them with the final partial event.
                diagnostic_payload.update(payload)
            elif event == "subtitle":
                subtitles.extend(self.subtitle_payload_to_video_copywriting_segments(payload.get("subtitle")))
                lines = payload.get("lines") or []
                if isinstance(lines, list):
                    subtitles.extend(self.parse_video_copywriting_subocr_lines("\n".join(str(item or "") for item in lines)))
            elif event == "done":
                done_segments = self.parse_video_copywriting_subocr_lines(payload.get("text", ""))
                if done_segments:
                    subtitles.extend(done_segments)
            elif event == "error":
                error_payload = payload
        return {
            "subtitles": self.dedupe_video_copywriting_subtitles(subtitles),
            "error": error_payload,
            "diagnostic": diagnostic_payload,
        }

    def build_video_copywriting_subocr_command(self, video_path, duration, subocr_dir, ocr_fps, min_subtitle_ms, target_language, backend, omit_backend_arg=False):
        command = media_evidence_config.build_subocr_runner_command() + [
            "--video",
            str(video_path),
            "--subocr-dir",
            str(subocr_dir),
            "--mode",
            "pipeline",
            "--fps",
            str(int(ocr_fps)),
            "--min-subtitle-ms",
            str(int(min_subtitle_ms)),
            "--max-sec",
            str(max(int(float(duration or 0.0)) + 5, 1)),
            "--target-language",
            str(target_language or "auto"),
        ]
        append_subocr_backend_arg(command, backend, omit_backend_arg=omit_backend_arg)
        execution_policy = getattr(self, "video_copywriting_execution_policy", {}) or {}
        if backend != "cpu":
            device_id = execution_policy.get("ocr_device_id")
            if device_id is None:
                raise RuntimeError("视频识别 OCR 未锁定唯一 DirectML 设备")
            command.extend(["--device", str(int(device_id)), "--no-backend-calibration"])
            if execution_policy.get("ocr_require_acceleration"):
                command.append("--require-acceleration")
        else:
            command.extend(["--device", "0", "--no-backend-calibration"])
        media_evidence_config.append_subocr_acceleration_args(command)
        return command

    def run_video_copywriting_subocr_attempt(
        self,
        video_path,
        duration,
        task_id,
        subocr_dir,
        ocr_fps,
        min_subtitle_ms,
        target_language,
        backend,
        omit_backend_arg=False,
    ):
        backend = normalize_subocr_backend(backend)
        command = self.build_video_copywriting_subocr_command(
            video_path,
            duration,
            subocr_dir,
            ocr_fps,
            min_subtitle_ms,
            target_language,
            backend,
            omit_backend_arg=omit_backend_arg,
        )
        process_env = os.environ.copy()
        execution_policy = getattr(self, "video_copywriting_execution_policy", {}) or {}
        process_env["SHUYING_SUBOCR_BACKEND"] = backend
        cuda_visible_device = str(execution_policy.get("cuda_visible_device") or "").strip()
        if cuda_visible_device:
            process_env["CUDA_VISIBLE_DEVICES"] = cuda_visible_device
        ocr_threads = int(execution_policy.get("ocr_threads") or 0)
        if ocr_threads > 0:
            process_env.setdefault("SHUYING_OCR_THREADS", str(ocr_threads))
        media_info = getattr(self, "video_copywriting_media_info", {}) or {}
        width = int(media_info.get("width", 0) or 0)
        height = int(media_info.get("height", 0) or 0)
        if width > 0 and height > 0:
            process_env["SHUYING_OCR_VIDEO_WIDTH"] = str(width)
            process_env["SHUYING_OCR_VIDEO_HEIGHT"] = str(height)
        process_env.setdefault("SHUYING_OCR_ANCHOR_MAX_SEC", "24")
        process_env.setdefault("SHUYING_OCR_ANCHOR_TIMEOUT_SEC", "18")
        expected = max(8.0, min(3600.0, float(duration or 0.0) * 0.25 + 30.0))

        def publish_ocr_progress(elapsed):
            raw_ratio = max(0.0, float(elapsed or 0.0) / expected)
            local_ratio = max(0.0, min(raw_ratio, 0.95))
            ratio = 0.22 + 0.10 * local_ratio
            detail = f"OCR 字幕扫描 {int(local_ratio * 100)}% | 后端 {backend}"
            self.append_video_copywriting_backend_progress("对白文字校对", ratio, detail, task_id=task_id)
            self.after(
                0,
                lambda ratio=ratio, detail=detail: self.set_video_copywriting_progress(
                    ratio,
                    "正在校对对白文字",
                    hint=detail,
                    cap=0.39,
                    running=True,
                ),
            )

        return self.run_video_copywriting_aux_process(
            command,
            task_id=task_id,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=get_background_process_creationflags(),
            timeout=max(900, min(21600, float(duration or 0.0) * 1.5 + 900 if duration else 1800)),
            progress_callback=publish_ocr_progress,
            progress_interval=2.0,
            env=process_env,
        )

    def extract_video_copywriting_ocr_subtitles(self, video_path, duration, task_id):
        video_path = str(video_path or "").strip()
        if not video_path or not Path(video_path).exists():
            return []
        subocr_dir = media_evidence_config.get_subocr_dir()
        if not subocr_dir:
            self.append_backend_log("视频识别 OCR 字幕扫描跳过：未找到望言 OCR 资源。", level="WARN")
            return []
        if not media_evidence_config.get_subocr_runner_path():
            self.append_backend_log("视频识别 OCR 字幕扫描跳过：缺少 subocr_runner.py。", level="WARN")
            return []
        ocr_fps, min_subtitle_ms, target_language = self.get_video_copywriting_ocr_runtime_settings()
        cached = self.load_video_copywriting_ocr_cache(
            video_path,
            duration,
            subocr_dir,
            ocr_fps,
            min_subtitle_ms,
            target_language,
        )
        if cached:
            subtitles, cache_path = cached
            self.append_backend_log(f"视频识别 OCR 字幕缓存命中：{len(subtitles)} 行")
            self.append_video_copywriting_backend_progress(
                "对白文字校对",
                0.34,
                f"使用 OCR 字幕缓存完成 | 字幕行 {len(subtitles)} | {cache_path.name}",
                task_id=task_id,
                force=True,
            )
            return subtitles
        sidecar_segments, sidecar_path = self.load_video_copywriting_sidecar_srt_segments(video_path)
        if sidecar_segments:
            subtitles = self.dedupe_video_copywriting_subtitles(
                [
                    {**dict(item), "source": "sidecar_srt", "subtitle_source": "sidecar_srt"}
                    for item in sidecar_segments
                    if isinstance(item, dict)
                ]
            )
            self.append_backend_log(f"视频识别读取同名 SRT 字幕：{len(subtitles)} 行，{sidecar_path}")
            self.append_video_copywriting_backend_progress(
                "对白文字校对",
                0.34,
                f"使用同名 SRT 字幕完成 | 字幕行 {len(subtitles)}",
                task_id=task_id,
                force=True,
            )
            return subtitles

        backend = self.default_video_copywriting_subocr_backend()
        self.append_video_copywriting_backend_progress(
            "对白文字校对",
            0.22,
            f"启动 OCR 字幕扫描 | 后端 {backend}",
            task_id=task_id,
            force=True,
            task_key=f"ocr-subtitle-{backend}",
        )
        result = self.run_video_copywriting_subocr_attempt(
            video_path,
            duration,
            task_id,
            subocr_dir,
            ocr_fps,
            min_subtitle_ms,
            target_language,
            backend,
        )
        parsed = self.parse_video_copywriting_subocr_output(result.stdout)
        diagnostic = parsed.get("diagnostic") or {}
        if diagnostic:
            self.append_backend_log(media_evidence_config.format_subocr_acceleration_diagnostic(diagnostic))
        subtitles = parsed.get("subtitles") or []
        if result.returncode != 0:
            error_payload = parsed.get("error") or {}
            message = str(error_payload.get("message") or result.stdout or f"returncode={result.returncode}").strip()
            raise RuntimeError(f"视频识别 OCR 字幕扫描失败：{redact_ai_secret(message)[:220]}")
        if not subtitles:
            self.append_backend_log("视频识别 OCR 字幕扫描完成：原片未识别到硬字幕。")
            return []
        cache_path = self.save_video_copywriting_ocr_cache(
            video_path,
            duration,
            subocr_dir,
            ocr_fps,
            min_subtitle_ms,
            target_language,
            subtitles,
        )
        cache_note = f" | 已写入缓存 {cache_path.name}" if cache_path else ""
        self.append_backend_log(f"视频识别 OCR 字幕扫描完成：{len(subtitles)} 行{cache_note}")
        self.append_video_copywriting_backend_progress(
            "对白文字校对",
            0.34,
            f"OCR 字幕扫描完成 | 字幕行 {len(subtitles)}",
            task_id=task_id,
            force=True,
        )
        return subtitles

    def prepare_video_copywriting_full_recognition_evidence(
        self,
        video_path,
        duration,
        task_id,
        acceleration_label,
        selected_model="",
    ):
        hardware_profile = getattr(self, "video_copywriting_hardware_profile", {}) or {}
        try:
            execution_policy = get_video_recognition_execution_policy(
                profile=hardware_profile.get("gpu") if isinstance(hardware_profile, dict) else None,
                cpu_profile=hardware_profile.get("cpu") if isinstance(hardware_profile, dict) else None,
            )
        except Exception:
            execution_policy = {
                "performance_mode": "balanced",
                "target_utilization_percent": 82,
                "parallel_evidence": False,
                "pipeline_workers": 1,
                "cpu_worker_budget": max((os.cpu_count() or 4) - 1, 1),
                "cpu_reserve_cores": 1,
                "memory_pressure_label": "unknown",
                "evidence_policy": "complete-no-silent-reduction",
            }
        accelerator = select_task_accelerator(
            hardware_profile.get("gpu") if isinstance(hardware_profile, dict) else None,
            hardware_profile.get("cuda_device_count") if isinstance(hardware_profile, dict) else None,
        )
        accelerated_route = accelerator.get("route") in {"nvidia_cuda", "amd_directml"}
        directml_runtime_ready = bool(media_evidence_config.get_ort_directml_capi_dir())
        if accelerated_route and not accelerator.get("identity_ready"):
            raise RuntimeError("视频识别无法把独立显卡唯一映射到 DirectML 设备，任务已停止，未切换 CPU")
        if accelerated_route and not directml_runtime_ready:
            raise RuntimeError("视频识别缺少 DirectML 运行库，任务已停止，未切换 CPU")
        execution_policy.update(
            {
                "ocr_backend": "auto" if accelerated_route else "cpu",
                "ocr_device_id": accelerator.get("directml_device_id") if accelerated_route else 0,
                "ocr_require_acceleration": accelerated_route,
                "accelerator_route": str(accelerator.get("route") or "cpu_compatibility"),
                "accelerator_name": str(accelerator.get("directml_device_name") or accelerator.get("device_name") or ""),
                "accelerator_luid": str(accelerator.get("directml_device_luid") or ""),
                "cuda_visible_device": str(accelerator.get("cuda_visible_device") or ""),
            }
        )
        self.video_copywriting_execution_policy = execution_policy
        scene_engine_route = get_video_evidence_engine_route(self, op="scene-cut", local_available=True)
        asr_engine_route = get_video_evidence_engine_route(self, op="asr", local_available=True)
        self.append_backend_log(
            "识别性能调度："
            f"模式 {execution_policy.get('performance_mode', 'adaptive')}，"
            f"目标 {execution_policy.get('target_utilization_percent', 90)}%，"
            f"证据并行 {'开启' if execution_policy.get('parallel_evidence') else '关闭'}，"
            f"流水线 {execution_policy.get('pipeline_workers', 1)} 路，"
            f"CPU预算 {execution_policy.get('cpu_worker_budget', 1)} 核/保留 {execution_policy.get('cpu_reserve_cores', 1)} 核，"
            f"内存压力 {execution_policy.get('memory_pressure_label', 'unknown')}，"
            f"OCR {execution_policy.get('ocr_backend')}@DXGI {execution_policy.get('ocr_device_id')} "
            f"{execution_policy.get('accelerator_name') or execution_policy.get('accelerator_route')}，"
            f"分镜 {scene_engine_route} / ASR {asr_engine_route}；"
            "分镜、OCR、ASR、视频桶证据数量不变。"
        )
        def scene_job():
            self.append_video_copywriting_backend_progress(
                "检测场景切换点",
                0.06,
                f"自适应分镜引擎已启动 | {scene_engine_route}",
                task_id=task_id,
                force=True,
            )
            return self.detect_video_copywriting_scenes(video_path, duration, task_id)

        def subtitle_job():
            self.append_video_copywriting_backend_progress("对白文字校对", 0.22, "启动 OCR 字幕扫描，作为 ASR 外的硬字幕对白证据", task_id=task_id, force=True)
            return self.extract_video_copywriting_ocr_subtitles(video_path, duration, task_id)

        def audio_job():
            self.after(0, lambda: self.set_video_copywriting_progress(0.36, "正在听取音频对白", hint="自适应 ASR 正在提取对白", cap=0.39, running=True))
            self.append_video_copywriting_backend_progress(
                "音频对白识别",
                0.36,
                f"自适应 ASR 并发任务已启动 | {asr_engine_route}",
                task_id=task_id,
                force=True,
            )
            return self.extract_video_copywriting_audio_transcript(video_path, duration, task_id)

        def finalize_audio_evidence(subtitles, audio_result):
            audio_segments, audio_info = audio_result
            media_info = getattr(self, "video_copywriting_media_info", {}) or {}
            audio_status_text = str((audio_info or {}).get("status") or "") if isinstance(audio_info, dict) else ""
            audio_failure_markers = ("失败", "超时", "跳过", "未配置", "未找到", "不可用")
            if (
                bool(media_info.get("has_audio"))
                and not audio_segments
                and any(marker in audio_status_text for marker in audio_failure_markers)
            ):
                if isinstance(audio_info, dict):
                    audio_info["enabled"] = False
                    audio_info["line_count"] = 0
                    audio_info["audio_unavailable_nonblocking"] = True
                    audio_info["ai_audio_calibration"] = {
                        "enabled": False,
                        "required": False,
                        "ok": True,
                        "status": "音频证据不可用，已跳过对白校准并继续使用画面/OCR/videoBucket 证据。",
                    }
                self.append_backend_log(
                    "检测到原视频包含音轨，但 ASR 证据未成功生成；"
                    "已按音频证据不可用继续使用画面/OCR/videoBucket 证据："
                    + (audio_status_text or "未知 ASR 错误"),
                    level="WARN",
                )
                return [], audio_info
            if not audio_segments:
                if isinstance(audio_info, dict):
                    audio_info["line_count"] = 0
                    audio_info.setdefault(
                        "ai_audio_calibration",
                        {
                            "enabled": False,
                            "required": False,
                            "ok": True,
                            "status": "音频对白为空，已跳过对白校准。",
                        },
                    )
                return [], audio_info
            audio_segments = self.enrich_video_copywriting_audio_with_speaker_tracks(
                audio_segments,
                task_id=task_id,
                audio_path=video_path,
            )
            try:
                audio_segments, calibration_info = self.calibrate_video_copywriting_audio_segments_with_ai(
                    video_path,
                    audio_segments,
                    task_id,
                    selected_model=selected_model,
                    duration=duration,
                    subtitle_segments=subtitles,
                )
            except Exception as error:
                calibration_info = {
                    "enabled": False,
                    "status": f"音频大模型校准未完成：{redact_ai_secret(str(error))[:160]}",
                }
                self.append_backend_log(calibration_info["status"], level="ERROR")
                raise RuntimeError(
                    f"{calibration_info['status']}。已停止生成，避免旧 ASR 错字进入原片对白池。"
                ) from error
            if isinstance(audio_info, dict) and calibration_info:
                raw_line_count = int(audio_info.get("line_count", 0) or 0)
                calibrated_line_count = len(audio_segments or [])
                if raw_line_count != calibrated_line_count:
                    audio_info["raw_line_count"] = raw_line_count
                audio_info["line_count"] = calibrated_line_count
                audio_info["ai_audio_calibration"] = calibration_info
                if calibration_info.get("enabled"):
                    audio_info["status"] = (
                        f"{audio_info.get('status', '音频 ASR 已完成')}；"
                        f"{calibration_info.get('status', '音频大模型校准完成')}"
                    )
            return audio_segments, audio_info

        def finalize_audio_futures(subtitle_future, audio_future):
            subtitles = subtitle_future.result()
            try:
                audio_result = audio_future.result()
            except Exception as error:
                raise RuntimeError(
                    f"音频 ASR 失败，已停止生成以避免对白证据缺失：{redact_ai_secret(str(error))[:180]}"
                ) from error
            return finalize_audio_evidence(subtitles, audio_result)

        def finish_scene_result(scenes, scene_source):
            self.append_backend_log(f"分镜来源(scene source)：{scene_source}，镜头片段 {len(scenes or [])}")
            self.after(0, lambda scene_source=scene_source: self.set_video_copywriting_progress(0.18, "分镜处理完成", hint=f"{scene_source} · 已获得 {len(scenes or [])} 个镜头片段", running=True, cap=0.22))
            self.append_video_copywriting_backend_progress("检测场景切换点", 0.18, f"场景切换点检测完成 | {scene_source} | 镜头片段 {len(scenes or [])}", task_id=task_id, force=True)
            clip_target_seconds = 1.0 if "述影 modelApi" in str(scene_source or "") else 18.0
            clips = self.build_video_copywriting_clip_ranges(scenes, duration, target_seconds=clip_target_seconds)
            if not clips:
                clips = [{"start_time": 0.0, "end_time": max(duration, 0.0), "scenes": []}]
            if os.environ.get("SHUYING_ENABLE_LOCAL_SLICES", "").strip().lower() not in {"1", "true", "yes", "on"}:
                self.append_backend_log(
                    f"片段范围准备完成：{len(clips)} 段；未启用本地切片，直接使用全片时间轴证据继续。"
                )
                return clips
            return self.prepare_video_copywriting_clip_slices(video_path, clips, task_id)

        early_frame_evidence_plan = None
        early_clip_payload_future = None
        early_clip_payloads = None
        if should_stagger_video_copywriting_local_evidence(execution_policy):
            self.append_video_copywriting_backend_progress(
                "流水线证据准备",
                0.06,
                "当前电脑资源优先保证流畅，分镜和对白将顺序执行，证据完整度不降低",
                task_id=task_id,
                force=True,
                task_key="pipeline-evidence-mode",
            )
            scenes, scene_source = scene_job()
            if task_id != self.video_copywriting_task_id:
                return None
            clips = finish_scene_result(scenes, scene_source)
            try:
                subtitles = subtitle_job()
            except Exception as error:
                if task_id != self.video_copywriting_task_id:
                    return None
                raise RuntimeError(
                    f"OCR 对白文字校对失败，已停止生成以避免硬字幕证据缺失：{redact_ai_secret(str(error))[:180]}"
                ) from error
            if task_id != self.video_copywriting_task_id:
                return None
            self.video_copywriting_current_subtitles = subtitles
            self.after(0, lambda: self.set_video_copywriting_progress(0.34, "正在校对对白文字", hint="正在整理对白线索，并和画面信息对齐", cap=0.39, running=True))
            try:
                audio_segments, audio_info = audio_job()
            except Exception as error:
                if task_id != self.video_copywriting_task_id:
                    return None
                raise RuntimeError(f"音频 ASR 失败，已停止生成以避免对白证据缺失：{redact_ai_secret(str(error))[:180]}") from error
            if task_id != self.video_copywriting_task_id:
                return None
            audio_segments, audio_info = finalize_audio_evidence(
                subtitles,
                (audio_segments, audio_info),
            )
        else:
            pipeline_workers = max(3, min(int(execution_policy.get("pipeline_workers") or 3), 4))
            with concurrent.futures.ThreadPoolExecutor(max_workers=pipeline_workers) as evidence_executor:
                scene_future = evidence_executor.submit(scene_job)
                subtitle_future = evidence_executor.submit(subtitle_job)
                audio_future = evidence_executor.submit(audio_job)
                finalized_audio_future = evidence_executor.submit(
                    finalize_audio_futures,
                    subtitle_future,
                    audio_future,
                )

                try:
                    scenes, scene_source = scene_future.result()
                except Exception as error:
                    for pending in (subtitle_future, audio_future, finalized_audio_future):
                        pending.cancel()
                    raise error

                if task_id != self.video_copywriting_task_id:
                    for pending in (subtitle_future, audio_future, finalized_audio_future):
                        pending.cancel()
                    return None
                clips = finish_scene_result(scenes, scene_source)
                try:
                    if audio_future is not None and not audio_future.done():
                        if should_prewarm_video_copywriting_clip_payloads(duration, len(clips)):
                            early_clip_payload_future = evidence_executor.submit(
                                self.prepare_video_copywriting_video_clip_payloads,
                                video_path,
                                clips,
                                [],
                                [],
                                {"enabled": False, "status": "音频 ASR 并行中"},
                                task_id,
                                0.18,
                                0.21,
                                acceleration_label,
                                frame_evidence_plan=early_frame_evidence_plan,
                                prewarmed_frames=0,
                            )
                            self.append_video_copywriting_backend_progress(
                                "流水线证据准备",
                                0.18,
                                "分镜完成后已提前启动画面证据准备，正在与 ASR 并行",
                                task_id=task_id,
                                force=True,
                                task_key="pipeline-evidence",
                            )
                        else:
                            self.append_video_copywriting_backend_progress(
                                "流水线证据准备",
                                0.18,
                                "长视频画面证据不做后台预热，稍后按完整标准进入可观测准备流程",
                                task_id=task_id,
                                force=True,
                                task_key="pipeline-evidence",
                            )
                except Exception:
                    early_clip_payload_future = None

                try:
                    subtitles = self.wait_video_copywriting_evidence_future_result(
                        subtitle_future,
                        "OCR 对白文字校对",
                        task_id,
                        progress_ratio=0.34,
                        task_key="evidence-wait-subtitle",
                    )
                except Exception as error:
                    if task_id != self.video_copywriting_task_id:
                        audio_future.cancel()
                        finalized_audio_future.cancel()
                        return None
                    audio_future.cancel()
                    finalized_audio_future.cancel()
                    raise RuntimeError(
                        f"OCR 对白文字校对失败，已停止生成以避免硬字幕证据缺失：{redact_ai_secret(str(error))[:180]}"
                    ) from error
                if task_id != self.video_copywriting_task_id:
                    audio_future.cancel()
                    finalized_audio_future.cancel()
                    return None
                self.video_copywriting_current_subtitles = subtitles
                self.after(0, lambda: self.set_video_copywriting_progress(0.34, "正在校对对白文字", hint="正在整理对白线索，并和画面信息对齐", cap=0.39, running=True))

                try:
                    audio_segments, audio_info = self.wait_video_copywriting_evidence_future_result(
                        finalized_audio_future,
                        "说话人轨迹与对白校准",
                        task_id,
                        progress_ratio=0.38,
                        task_key="evidence-wait-audio-finalize",
                    )
                except Exception as error:
                    if task_id != self.video_copywriting_task_id:
                        return None
                    raise error
                if task_id != self.video_copywriting_task_id:
                    return None
        self.video_copywriting_current_audio_segments = audio_segments
        self.video_copywriting_current_audio_info = audio_info
        audio_status = audio_info.get("status", "未启用音频 ASR") if isinstance(audio_info, dict) else "未启用音频 ASR"
        character_lines = []
        for item in list(subtitles or []) + list(audio_segments or []):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("dialogue") or "").strip()
            if text and text not in character_lines:
                character_lines.append(text)
        character_context = {}
        if character_lines:
            try:
                character_context = self.build_subtitle_dialogue_role_context_for_lines(
                    selected_model,
                    character_lines,
                    source_path=video_path,
                ) or {}
            except Exception as error:
                self.append_backend_log(
                    "主要人物候选资料未取得，剧情桶仍将直接依据原片确认人物："
                    f"{redact_ai_secret(str(error))[:160]}",
                    level="WARN",
                )
        character_context = dict(character_context) if isinstance(character_context, dict) else {}
        character_context["task_id"] = task_id
        character_context["source"] = "candidate-only-original-video-confirmation-required"
        self.video_copywriting_current_character_context = character_context
        self.append_video_copywriting_backend_progress(
            "音频对白识别",
            0.39,
            f"{audio_status} | 音频行 {len(audio_segments or [])}",
            task_id=task_id,
            force=True,
        )
        self.after(0, lambda: self.set_video_copywriting_progress(0.39, "画面和对白整理完成", hint="已完成基础素材整理，准备进入剧情分析", cap=0.405, running=True))

        early_clip_payloads = None
        if "early_clip_payload_future" in locals() and early_clip_payload_future is not None:
            try:
                early_result = early_clip_payload_future.result()
                if early_result:
                    early_clip_payloads = list(early_result or [])
            except Exception as error:
                self.append_backend_log("前置片段画面证据暂未完成，继续按常规并发准备。", level="INFO")
                early_clip_payloads = None
        frame_evidence_plan = early_frame_evidence_plan if "early_frame_evidence_plan" in locals() else None
        return {
            "scenes": scenes,
            "scene_source": scene_source,
            "clips": clips,
            "subtitles": subtitles,
            "audio_segments": audio_segments,
            "audio_info": audio_info,
            "audio_status": audio_status,
            "early_clip_payloads": early_clip_payloads,
            "frame_evidence_plan": frame_evidence_plan,
        }

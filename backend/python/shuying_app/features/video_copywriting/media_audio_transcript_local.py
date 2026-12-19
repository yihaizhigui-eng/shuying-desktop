# -*- coding: utf-8 -*-
"""Local ASR extraction for video-copywriting audio evidence."""

from __future__ import annotations

import os
import json
import subprocess
import tempfile
import time
import math
from pathlib import Path

from shuying_app.services.process_manager import get_background_process_creationflags
from shuying_app.workers import asr_runtime as modular_asr_runtime
from shuying_app.workers.asr_runtime import estimate_asr_expected_seconds
from shuying_app.workers.asr_chunking import (
    ASR_CHUNK_CHECKPOINT_VERSION,
    get_asr_chunk_overlap_seconds,
    get_asr_chunk_seconds,
    get_asr_chunk_timeout_seconds,
    load_asr_chunk_checkpoint,
    merge_asr_chunk_segments,
    plan_asr_chunks,
    save_asr_chunk_checkpoint,
)
from .cache_audio import VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION

from .media_audio_transcript_config import (
    build_whisper_cpp_transcribe_command,
    describe_asr_command_backend,
    get_asr_model_identity,
    get_asr_model_label,
    get_ffmpeg_path,
    get_ffmpeg_worker_threads,
    get_whisper_cpp_executable,
    get_whisper_model_path,
    is_fast_asr_command,
)
from .full_recognition_config import redact_ai_secret
from .scene_jiying_modelapi_runtime import (
    get_video_evidence_engine_route,
    mark_jiying_modelapi_temporarily_unhealthy_compat,
)


def summarize_asr_process_failure(result, limit=360):
    returncode = getattr(result, "returncode", None)
    if isinstance(returncode, int):
        unsigned = returncode & 0xFFFFFFFF
        code_text = f"退出码 {returncode} (0x{unsigned:08X})"
    else:
        code_text = "退出码未知"
    output = getattr(result, "stdout", b"")
    if isinstance(output, bytes):
        output = output.decode("utf-8", errors="replace")
    lines = [str(line or "").strip() for line in str(output or "").splitlines()]
    lines = [line for line in lines if line]
    tail = " | ".join(lines[-4:])
    if len(tail) > limit:
        tail = tail[-limit:]
    return code_text + (f"；{tail}" if tail else "")


def _env_bool(name, default=False):
    value = os.environ.get(name, "")
    if value == "":
        return bool(default)
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name, default, minimum, maximum):
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        value = float(default)
    return max(float(minimum), min(float(maximum), value))


def _env_int(name, default, minimum, maximum):
    try:
        value = int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        value = int(default)
    return max(int(minimum), min(int(maximum), value))


def _asr_chunk_progress_units(progress, completed_chunks, chunk_total):
    progress = progress if isinstance(progress, dict) else {}
    if progress.get("stage") not in {"transcribing", "transcribed"}:
        return min(max(float(completed_chunks or 0), 0.0), float(max(int(chunk_total or 1), 1)))
    try:
        processed = max(float(progress.get("processed_seconds") or 0.0), 0.0)
        duration = max(float(progress.get("duration_seconds") or 0.0), 0.0)
    except (TypeError, ValueError):
        processed = duration = 0.0
    within_chunk = min(processed / duration, 0.95) if duration > 0.0 else 0.0
    return min(max(float(completed_chunks or 0) + within_chunk, 0.0), float(max(int(chunk_total or 1), 1)))


def _load_asr_runtime_progress(path):
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _load_faster_whisper_word_segments(path):
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("faster-whisper 词级时间戳文件结构无效")
    if payload.get("schema_version") != VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION:
        raise ValueError("faster-whisper 词级时间戳版本不匹配")
    raw_segments = payload.get("segments")
    if not isinstance(raw_segments, list) or not raw_segments:
        raise ValueError("faster-whisper 未产出结构化词级时间戳")
    segments = []
    for segment_index, item in enumerate(raw_segments, 1):
        if not isinstance(item, dict):
            raise ValueError(f"faster-whisper 第 {segment_index} 段结构无效")
        try:
            start = float(item.get("start"))
            end = float(item.get("end"))
        except (TypeError, ValueError) as error:
            raise ValueError(f"faster-whisper 第 {segment_index} 段时间轴无效") from error
        text = str(item.get("text", "") or "").strip()
        words = item.get("words")
        if not text or not math.isfinite(start) or not math.isfinite(end) or start < 0.0 or end <= start:
            raise ValueError(f"faster-whisper 第 {segment_index} 段内容或时间轴无效")
        if not isinstance(words, list) or not words:
            raise ValueError(f"faster-whisper 第 {segment_index} 段缺少词级时间戳")
        cleaned_words = []
        for word_index, word in enumerate(words, 1):
            if not isinstance(word, dict):
                raise ValueError(f"faster-whisper 第 {segment_index} 段第 {word_index} 个词结构无效")
            try:
                word_start = float(word.get("start"))
                word_end = float(word.get("end"))
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"faster-whisper 第 {segment_index} 段第 {word_index} 个词时间轴无效"
                ) from error
            if (
                not math.isfinite(word_start)
                or not math.isfinite(word_end)
                or word_start < 0.0
                or word_end < word_start
            ):
                raise ValueError(f"faster-whisper 第 {segment_index} 段第 {word_index} 个词时间轴无效")
            copied_word = dict(word)
            copied_word.update({"start": word_start, "end": word_end, "word": str(word.get("word", "") or "")})
            cleaned_words.append(copied_word)
        segments.append({"start": start, "end": end, "text": text, "words": cleaned_words})
    return segments


def _is_completed_faster_whisper_no_speech(path, runtime_progress):
    runtime_progress = runtime_progress if isinstance(runtime_progress, dict) else {}
    if runtime_progress.get("stage") != "completed":
        return False
    try:
        segment_count = int(runtime_progress.get("segment_count"))
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False
    return bool(
        segment_count == 0
        and isinstance(payload, dict)
        and payload.get("schema_version") == VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION
        and payload.get("segments") == []
    )


def _is_faster_whisper_process(result):
    command = getattr(result, "args", None) or []
    if isinstance(command, (str, bytes)):
        command_text = str(command)
    else:
        command_text = " ".join(str(item) for item in command)
    return "faster_whisper_runner" in command_text.casefold()


def _dynamic_sidecar_srt_primary_min_lines(duration):
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value <= 90.0:
        return 2
    if duration_value <= 180.0:
        return 3
    if duration_value <= 600.0:
        return 6
    return max(12, min(120, int(math.ceil(max(duration_value, 60.0) / 180.0))))


def _build_sidecar_srt_audio_primary_result(segments, path, duration):
    duration_value = max(float(duration or 0.0), 0.0)
    rows = []
    for index, item in enumerate(segments or [], 1):
        if not isinstance(item, dict):
            continue
        try:
            start = max(float(item.get("start", 0.0) or 0.0), 0.0)
            end = max(float(item.get("end", start) or start), start)
        except (TypeError, ValueError):
            continue
        if duration_value > 1.0 and start >= duration_value:
            continue
        if duration_value > 1.0:
            end = min(end, duration_value)
        text = " ".join(str(item.get("text", "") or "").split()).strip()
        if not text:
            continue
        row = dict(item)
        row.update(
            {
                "start": start,
                "end": max(end, start + 0.05),
                "text": text,
                "source": "sidecar_srt",
                "subtitle_source": "sidecar_srt",
                "text_source": "sidecar_srt_audio_primary",
                "timing_source": "sidecar_srt",
                "verbatim_allowed": True,
                "audio_transcript_primary": True,
                "asr_ai_calibration": {
                    "verified": True,
                    "confidence": "high",
                    "source": "sidecar_srt_audio_primary",
                    "subtitle_index": index,
                },
            }
        )
        rows.append(row)
    rows.sort(key=lambda item: (float(item.get("start", 0.0) or 0.0), float(item.get("end", 0.0) or 0.0)))
    if rows:
        span_start = min(float(item.get("start", 0.0) or 0.0) for item in rows)
        span_end = max(float(item.get("end", 0.0) or 0.0) for item in rows)
    else:
        span_start = span_end = 0.0
    span_seconds = max(span_end - span_start, 0.0)
    measured_duration = duration_value if duration_value > 1.0 else span_seconds
    span_ratio = span_seconds / measured_duration if measured_duration > 1.0 else 1.0 if rows else 0.0
    minutes = max((measured_duration or span_seconds) / 60.0, 1.0)
    density = len(rows) / minutes
    min_lines = _env_int(
        "SHUYING_ASR_SIDECAR_PRIMARY_MIN_LINES",
        _dynamic_sidecar_srt_primary_min_lines(measured_duration),
        1,
        1200,
    )
    min_span_ratio = _env_float("SHUYING_ASR_SIDECAR_PRIMARY_MIN_SPAN_RATIO", 0.55, 0.10, 0.98)
    min_density = _env_float("SHUYING_ASR_SIDECAR_PRIMARY_MIN_LINES_PER_MINUTE", 0.80, 0.10, 12.0)
    eligible = len(rows) >= min_lines and span_ratio >= min_span_ratio and density >= min_density
    info = {
        "enabled": bool(rows),
        "status": (
            f"检测到完整同名 SRT，已用字幕主轨生成音频对白证据，跳过阻塞式完整 ASR，共 {len(rows)} 行"
            if eligible
            else f"同名 SRT 未达到音频主轨标准，继续执行 ASR，共 {len(rows)} 行"
        ),
        "line_count": len(rows),
        "model": "sidecar_srt_primary",
        "source": "sidecar_srt",
        "source_path": str(path or ""),
        "asr_skipped_by_subtitle": bool(eligible),
        "subtitle_span_ratio": round(span_ratio, 4),
        "subtitle_lines_per_minute": round(density, 4),
        "min_lines": min_lines,
        "min_span_ratio": min_span_ratio,
        "min_lines_per_minute": min_density,
    }
    return rows, info, eligible


def extract_video_copywriting_audio_transcript(self, video_path, duration, task_id):
    video_path = str(video_path or "").strip()
    if not video_path or not Path(video_path).exists():
        return [], {"enabled": False, "status": "未找到可用于音频识别的视频"}
    if not _env_bool("SHUYING_DISABLE_ASR_SIDECAR_PRIMARY", False):
        sidecar_loader = getattr(self, "load_video_copywriting_sidecar_srt_segments", None)
        if callable(sidecar_loader):
            sidecar_segments, sidecar_path = sidecar_loader(video_path)
            if sidecar_segments:
                subtitle_audio_segments, subtitle_audio_info, subtitle_audio_ok = _build_sidecar_srt_audio_primary_result(
                    sidecar_segments,
                    sidecar_path,
                    duration,
                )
                if subtitle_audio_ok:
                    self.append_backend_log(
                        "音频对白识别：同名 SRT 覆盖完整，作为时间轴对白主轨，"
                        f"跳过完整 ASR；行数 {len(subtitle_audio_segments)}，"
                        f"覆盖 {subtitle_audio_info.get('subtitle_span_ratio', 0.0):.0%}，"
                        f"密度 {subtitle_audio_info.get('subtitle_lines_per_minute', 0.0):.2f}/分钟"
                    )
                    self.append_video_copywriting_backend_progress(
                        "音频对白识别",
                        0.39,
                        f"使用同名 SRT 主轨完成 | 音频对白行 {len(subtitle_audio_segments)} | 跳过完整 ASR",
                        task_id=task_id,
                        force=True,
                        task_key="audio-sidecar-srt-primary",
                    )
                    return subtitle_audio_segments, subtitle_audio_info
                self.append_backend_log(
                    "音频对白识别：检测到同名 SRT，但覆盖/密度不足，继续完整 ASR；"
                    f"行数 {subtitle_audio_info.get('line_count', 0)}，"
                    f"覆盖 {subtitle_audio_info.get('subtitle_span_ratio', 0.0):.0%}，"
                    f"密度 {subtitle_audio_info.get('subtitle_lines_per_minute', 0.0):.2f}/分钟",
                    level="WARN",
                )
    whisper_exe = get_whisper_cpp_executable()
    whisper_model = get_whisper_model_path()
    ffmpeg = get_ffmpeg_path()
    asr_model = get_asr_model_identity(whisper_model) if whisper_model else ""
    asr_model_name = get_asr_model_label(asr_model) if asr_model else ""
    local_available = bool(whisper_exe and whisper_model and asr_model and ffmpeg)
    engine_route = get_video_evidence_engine_route(self, op="asr", local_available=local_available)
    local_only = engine_route == "local-only"
    modelapi_enabled = not local_only and self.should_use_jiying_modelapi()
    self.append_backend_log(f"音频证据引擎路由：{engine_route}（本地 ASR 可用={local_available}）")
    if modelapi_enabled:
        root = self.get_jiying_modelapi_root()
        if root:
            cached = self.load_video_copywriting_audio_cache(video_path, duration, root)
            if cached:
                segments, info, cache_path = cached
                self.append_backend_log(f"述影 modelApi ASR 缓存命中：{len(segments)} 行")
                self.append_video_copywriting_backend_progress(
                    "音频对白识别",
                    0.39,
                    f"使用述影 ASR 缓存完成 | 音频行 {len(segments)} | {cache_path.name}",
                    task_id=task_id,
                    force=True,
                )
                return segments, info
        if whisper_exe and whisper_model and asr_model:
            cached = self.load_video_copywriting_audio_cache(
                video_path,
                duration,
                asr_model,
                require_word_timestamps=True,
            )
            if cached:
                segments, info, cache_path = cached
                self.append_backend_log(f"完整本地 ASR 缓存命中：{len(segments)} 行，跳过故障服务重试")
                self.append_video_copywriting_backend_progress(
                    "音频对白识别",
                    0.39,
                    f"使用完整本地 ASR 缓存 | 音频行 {len(segments)} | {cache_path.name}",
                    task_id=task_id,
                    force=True,
                )
                return segments, info
        if engine_route == "modelapi-first":
            try:
                return self.extract_video_copywriting_audio_transcript_with_jiying_modelapi(video_path, duration, task_id)
            except Exception as error:
                mark_jiying_modelapi_temporarily_unhealthy_compat(self, reason=str(error), op="asr")
                self.append_backend_log(
                    f"述影 modelApi ASR 不可用，立即切换完整本地 ASR，音频证据和后续大模型校准保持启用：{str(error)[:180]}",
                    level="WARN",
                )
                self.append_video_copywriting_backend_progress(
                    "音频对白识别",
                    0.365,
                    "述影 ASR 未按时返回，已切换完整本地 ASR",
                    task_id=task_id,
                    force=True,
                    level="WARN",
                    task_key="jiying-modelapi-asr-fallback",
                )

    def finish_local_failure(info):
        if local_only and isinstance(info, dict):
            info = dict(info)
            info["engine_route"] = "local-only"
            info["modelapi_compensation_allowed"] = False
        if engine_route == "local-first" and modelapi_enabled:
            self.append_backend_log("完整本地 ASR 未产出有效对白，回退述影 modelApi ASR 补齐音频证据。", level="WARN")
            try:
                return self.extract_video_copywriting_audio_transcript_with_jiying_modelapi(
                    video_path,
                    duration,
                    task_id,
                )
            except Exception as error:
                mark_jiying_modelapi_temporarily_unhealthy_compat(self, reason=str(error), op="asr")
                if not isinstance(info, dict):
                    info = {"enabled": False, "status": "完整本地 ASR 未产出有效对白"}
                else:
                    info = dict(info)
                info["modelapi_compensation_attempted"] = True
                info["modelapi_compensation_ok"] = False
                info["modelapi_compensation_error"] = str(error)[:300]
                base_status = str(info.get("status") or "完整本地 ASR 未产出有效对白").strip()
                info["status"] = (
                    f"{base_status}；述影 modelApi ASR 也未返回可用对白，"
                    "已按音频证据不可用继续使用画面/OCR/videoBucket 证据"
                )
                self.append_backend_log(
                    "完整本地 ASR 未产出有效对白，述影 modelApi ASR 也未返回可用对白；"
                    f"已按音频证据不可用继续视频识别：{str(error)[:180]}",
                    level="WARN",
                )
        return [], info
    if not whisper_exe or not whisper_model:
        if modular_asr_runtime.is_native_windows_arm64() and not whisper_exe:
            status = "Windows ARM64 原生 Whisper 运行时缺失，无法安全使用 x64 ASR 组件"
        else:
            status = "未配置 Whisper 音频识别资源"
        return finish_local_failure({"enabled": False, "status": status})
    if not ffmpeg:
        return finish_local_failure({"enabled": False, "status": "未找到 ffmpeg，无法提取音频"})

    cached = self.load_video_copywriting_audio_cache(
        video_path,
        duration,
        asr_model,
        require_word_timestamps=True,
    )
    if cached:
        segments, info, cache_path = cached
        self.append_backend_log(f"音频 ASR 缓存命中：{len(segments)} 行，模型 {info.get('model')}")
        self.append_video_copywriting_backend_progress(
            "音频对白识别",
            0.39,
            f"使用本地缓存完成 | 音频行 {len(segments)} | {cache_path.name}",
            task_id=task_id,
            force=True,
        )
        return segments, info

    duration = max(float(duration or 0.0), 0.0)
    audio_dir = Path(tempfile.gettempdir()) / "video_copywriting_audio" / f"task_{task_id}"
    audio_dir.mkdir(parents=True, exist_ok=True)
    stem = f"audio_{int(time.time() * 1000)}_{os.getpid()}"
    wav_path = audio_dir / f"{stem}.wav"
    output_base = audio_dir / f"{stem}_whisper"
    output_srt = output_base.with_suffix(".srt")
    output_txt = output_base.with_suffix(".txt")
    output_words = output_base.with_suffix(".words.json")
    temp_paths = [wav_path, output_srt, output_txt, output_words]
    creationflags = get_background_process_creationflags()
    def publish_audio_progress(label, progress_units, base, span, total_units, detail_suffix=""):
        local_ratio = max(0.0, min(float(progress_units or 0.0) / max(float(total_units or 1.0), 1.0), 1.0))
        ratio = base + span * local_ratio
        percent = int(local_ratio * 100)
        detail = f"{label} {percent}% | 模型 {asr_model_name}"
        if detail_suffix:
            detail = f"{detail} | {detail_suffix}"
        self.append_video_copywriting_backend_progress("音频对白识别", ratio, detail, task_id=task_id)
        self.after(
            0,
            lambda ratio=ratio, detail=detail: self.set_video_copywriting_progress(
                ratio,
                "正在听取音频对白",
                hint=detail,
                cap=0.39,
                running=True,
            ),
        )

    try:
        self.append_backend_log(f"音频 ASR 引擎：{asr_model_name}")
        extract_result = self.run_video_copywriting_aux_process(
            [
                str(ffmpeg),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-threads",
                str(get_ffmpeg_worker_threads()),
                "-i",
                video_path,
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                str(wav_path),
            ],
            task_id=task_id,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=creationflags,
            timeout=max(180, min(3600, duration * 0.45 + 180 if duration else 300)),
        )
        if extract_result.returncode != 0 or not wav_path.exists() or wav_path.stat().st_size <= 0:
            return finish_local_failure({"enabled": False, "status": "音频提取失败，未产出 ASR 证据"})
        self.append_video_copywriting_backend_progress(
            "音频对白识别",
            0.37,
            "音频提取完成 | 即将加载本地 ASR 模型",
            task_id=task_id,
            force=True,
            task_key="audio-extract-complete",
        )

        hardware_profile = modular_asr_runtime.probe_gpu_hardware_profile()
        thread_budget = int(
            (getattr(self, "video_copywriting_execution_policy", {}) or {}).get("asr_threads") or 0
        ) or None
        packaged_backend = modular_asr_runtime.get_whisper_cpp_backend_for_hardware(
            whisper_exe,
            Path(whisper_exe).parent,
            profile=hardware_profile,
        )
        planned_command = build_whisper_cpp_transcribe_command(
            whisper_exe,
            whisper_model,
            wav_path,
            output_base,
            with_timestamps=True,
            thread_budget=thread_budget,
        )
        planned_backend_label = describe_asr_command_backend(planned_command)
        chunk_seconds = get_asr_chunk_seconds(duration, profile=hardware_profile, backend=planned_backend_label)
        chunks = plan_asr_chunks(
            duration,
            chunk_seconds=chunk_seconds,
            overlap_seconds=get_asr_chunk_overlap_seconds(),
        ) or [
            {
                "index": 0,
                "number": 1,
                "total": 1,
                "input_start": 0.0,
                "input_end": duration,
                "input_duration": duration,
                "keep_from": 0.0,
                "keep_until": duration,
            }
        ]
        continuous_fast_asr = is_fast_asr_command(planned_command)
        if continuous_fast_asr:
            chunks = [
                {
                    "index": 0,
                    "number": 1,
                    "total": 1,
                    "input_start": 0.0,
                    "input_end": duration,
                    "input_duration": duration,
                    "keep_from": 0.0,
                    "keep_until": duration,
                }
            ]
        self.append_backend_log(
            "音频 ASR 分片计划："
            + (
                "faster-whisper 单进程连续转写完整音频，模型仅加载一次，"
                if continuous_fast_asr
                else f"{len(chunks)} 片 × 约 {max(chunk_seconds, 1.0) / 60.0:.1f} 分钟，"
            )
            + f"硬件 {', '.join(hardware_profile.get('names') or []) or '未识别'}，"
            + f"计划后端 {planned_backend_label}（whisper.cpp 包能力 {packaged_backend}）"
        )

        active_chunk = chunks[0]
        active_progress_path = output_base.with_suffix(".progress.json")
        completed_chunks = 0
        last_asr_runtime = {}

        def run_audio_asr(command):
            nonlocal last_asr_runtime
            backend_label = describe_asr_command_backend(command)
            timeout = get_asr_chunk_timeout_seconds(active_chunk.get("input_duration"), backend=backend_label)
            if continuous_fast_asr:
                timeout = max(
                    timeout,
                    min(
                        21600.0,
                        estimate_asr_expected_seconds(
                            active_chunk.get("input_duration"),
                            asr_model,
                            backend=backend_label,
                        )
                        * 1.5,
                    ),
                )

            def publish_runtime_progress(_elapsed):
                nonlocal last_asr_runtime
                last_asr_runtime = _load_asr_runtime_progress(active_progress_path)
                progress_units = _asr_chunk_progress_units(last_asr_runtime, completed_chunks, len(chunks))
                stage = str(last_asr_runtime.get("stage") or "model_loading")
                if stage == "model_loading":
                    label = f"正在加载第 {active_chunk['number']}/{active_chunk['total']} 片 ASR 模型"
                elif stage == "model_loaded":
                    label = f"ASR 模型已加载，准备转写第 {active_chunk['number']}/{active_chunk['total']} 片"
                else:
                    label = f"正在转写第 {active_chunk['number']}/{active_chunk['total']} 片"
                device = str(last_asr_runtime.get("device") or "").strip()
                peak_bytes = int(last_asr_runtime.get("peak_working_set_bytes") or 0)
                diagnostics = []
                if device:
                    diagnostics.append(f"设备 {device}")
                if peak_bytes > 0:
                    diagnostics.append(f"进程峰值内存 {peak_bytes / (1024 ** 2):.0f}MB")
                publish_audio_progress(
                    label,
                    progress_units,
                    0.37,
                    0.02,
                    max(len(chunks), 1),
                    " | ".join(diagnostics),
                )

            return self.run_video_copywriting_aux_process(
                command,
                task_id=task_id,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
                timeout=timeout,
                progress_callback=publish_runtime_progress,
                progress_interval=2.0,
            )

        def switch_video_copywriting_asr_to_fallback(_result):
            nonlocal asr_model, asr_model_name
            asr_model = whisper_model
            asr_model_name = get_asr_model_label(whisper_model)
            self.append_backend_log(f"音频 ASR 加速引擎失败，已自动回退：{asr_model_name}", level="WARN")

        segments = []
        prefer_gpu = True
        planned_asr_model = asr_model
        partial_cache_path = None
        actual_backends = []
        verified_no_speech_chunks = 0
        completed_chunks = 0
        try:
            cache_dir_getter = getattr(self, "get_video_copywriting_audio_cache_dir", None)
            cache_key_builder = getattr(self, "build_video_copywriting_audio_cache_key", None)
            cache_dir = cache_dir_getter() if callable(cache_dir_getter) else None
            cache_key = (
                cache_key_builder(
                    video_path,
                    duration,
                    planned_asr_model,
                    require_word_timestamps=True,
                )
                if callable(cache_key_builder)
                else ""
            )
            if cache_dir and cache_key:
                partial_cache_path = Path(cache_dir) / f"{cache_key}.{ASR_CHUNK_CHECKPOINT_VERSION}.json"
                if partial_cache_path.exists():
                    restored = load_asr_chunk_checkpoint(
                        partial_cache_path,
                        chunk_count=len(chunks),
                        chunk_seconds=chunk_seconds,
                        model_identity=planned_asr_model,
                        require_word_timestamps=True,
                    )
                    if restored:
                        segments = restored["segments"]
                        completed_chunks = restored["completed_chunks"]
                        prefer_gpu = restored["prefer_gpu"]
                        actual_backends = restored["backends"]
                        self.append_backend_log(
                            f"音频 ASR 已恢复分片进度：{completed_chunks}/{len(chunks)}，无需重跑已完成音频"
                        )
        except (OSError, ValueError, TypeError):
            segments = []
            completed_chunks = 0
            actual_backends = []

        def save_partial_progress():
            if not partial_cache_path:
                return
            save_asr_chunk_checkpoint(
                partial_cache_path,
                chunk_count=len(chunks),
                chunk_seconds=chunk_seconds,
                completed_chunks=completed_chunks,
                prefer_gpu=prefer_gpu,
                model_identity=planned_asr_model,
                model_label=asr_model_name,
                segments=segments,
                backends=actual_backends,
            )

        result = subprocess.CompletedProcess([], 0, "", "")
        for chunk in chunks:
            active_chunk = chunk
            chunk_number = int(chunk.get("number") or 1)
            chunk_total = int(chunk.get("total") or len(chunks) or 1)
            if chunk_number <= completed_chunks:
                continue
            chunk_wav = wav_path
            chunk_output_base = output_base
            if len(chunks) > 1:
                chunk_wav = audio_dir / f"{stem}_chunk_{chunk_number:04d}.wav"
                chunk_output_base = audio_dir / f"{stem}_chunk_{chunk_number:04d}_whisper"
                chunk_extract = self.run_video_copywriting_aux_process(
                    [
                        str(ffmpeg),
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-ss",
                        f"{float(chunk.get('input_start') or 0.0):.3f}",
                        "-t",
                        f"{float(chunk.get('input_duration') or 0.0):.3f}",
                        "-i",
                        str(wav_path),
                        "-ac",
                        "1",
                        "-ar",
                        "16000",
                        str(chunk_wav),
                    ],
                    task_id=task_id,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    creationflags=creationflags,
                    timeout=max(120.0, min(600.0, float(chunk.get("input_duration") or 0.0) * 0.2 + 90.0)),
                )
                if chunk_extract.returncode != 0 or not chunk_wav.exists() or chunk_wav.stat().st_size <= 0:
                    return finish_local_failure(
                        {"enabled": False, "status": f"音频第 {chunk_number}/{chunk_total} 片提取失败"}
                    )
            chunk_srt = chunk_output_base.with_suffix(".srt")
            chunk_txt = chunk_output_base.with_suffix(".txt")
            chunk_words = chunk_output_base.with_suffix(".words.json")
            active_progress_path = chunk_output_base.with_suffix(".progress.json")
            temp_paths.extend([chunk_wav, chunk_srt, chunk_txt, chunk_words, active_progress_path])
            result, asr_model, fallback_used = self.run_asr_transcribe_command_with_fallback(
                run_audio_asr,
                whisper_exe,
                whisper_model,
                chunk_wav,
                chunk_output_base,
                with_timestamps=True,
                before_fallback=switch_video_copywriting_asr_to_fallback,
                thread_budget=thread_budget,
                prefer_gpu=prefer_gpu,
                allow_cpu_fallback=False,
            )
            if result.returncode != 0:
                failure_summary = summarize_asr_process_failure(result)
                return finish_local_failure(
                    {
                        "enabled": False,
                        "status": (
                            f"音频第 {chunk_number}/{chunk_total} 片所有硬件后端均失败"
                            f"（{failure_summary.split('；', 1)[0]}），未产出完整 ASR 证据"
                        ),
                    }
                )
            runtime_progress = _load_asr_runtime_progress(active_progress_path)
            if runtime_progress:
                last_asr_runtime = runtime_progress
                peak_bytes = int(last_asr_runtime.get("peak_working_set_bytes") or 0)
                self.append_backend_log(
                    "音频 ASR 真实运行："
                    f"设备 {last_asr_runtime.get('device') or 'unknown'} / "
                    f"计算 {last_asr_runtime.get('compute_type') or 'unknown'} / "
                    f"进程峰值内存 {peak_bytes / (1024 ** 2):.0f}MB"
                )
            if fallback_used:
                # Do not repeat a failed or timed-out GPU driver on every chunk.
                prefer_gpu = False
            actual_backend = describe_asr_command_backend(getattr(result, "args", None) or [])
            if actual_backend and actual_backend not in actual_backends:
                actual_backends.append(actual_backend)
            asr_model_name = get_asr_model_label(asr_model)
            chunk_segments = []
            verified_no_speech = bool(
                _is_faster_whisper_process(result)
                and _is_completed_faster_whisper_no_speech(chunk_words, runtime_progress)
            )
            if chunk_words.exists():
                if not verified_no_speech:
                    try:
                        chunk_segments = _load_faster_whisper_word_segments(chunk_words)
                    except (OSError, ValueError, json.JSONDecodeError) as error:
                        return finish_local_failure(
                            {
                                "enabled": False,
                                "status": f"音频第 {chunk_number}/{chunk_total} 片词级时间戳无效：{error}",
                            }
                        )
            elif _is_faster_whisper_process(result):
                return finish_local_failure(
                    {
                        "enabled": False,
                        "status": f"音频第 {chunk_number}/{chunk_total} 片缺少 faster-whisper 词级时间戳",
                    }
                )
            if not chunk_segments and not verified_no_speech:
                srt_text = chunk_srt.read_text(encoding="utf-8", errors="replace") if chunk_srt.exists() else ""
                chunk_segments = self.parse_video_copywriting_srt_segments(srt_text)
            if not chunk_segments and not verified_no_speech:
                transcript = chunk_txt.read_text(encoding="utf-8", errors="replace").strip() if chunk_txt.exists() else ""
                if not transcript:
                    transcript = self.clean_whisper_stdout(result.stdout)
                chunk_segments = self.build_video_copywriting_fallback_audio_segments(
                    transcript,
                    float(chunk.get("input_duration") or 0.0),
                )
            if not chunk_segments and not verified_no_speech:
                if result.returncode != 0:
                    failure_summary = summarize_asr_process_failure(result)
                    self.append_backend_log(
                        f"Whisper 音频第 {chunk_number}/{chunk_total} 片失败：{redact_ai_secret(failure_summary)}",
                        level="ERROR",
                    )
                    detail = f"Whisper 音频第 {chunk_number}/{chunk_total} 片失败（{failure_summary.split('；', 1)[0]}）"
                else:
                    detail = f"Whisper 音频第 {chunk_number}/{chunk_total} 片结果为空"
                return finish_local_failure({"enabled": False, "status": f"{detail}，未产出完整 ASR 证据"})
            if verified_no_speech:
                verified_no_speech_chunks += 1
                self.append_backend_log(
                    f"音频第 {chunk_number}/{chunk_total} 片 ASR 已完成，VAD 未检测到语音对白。"
                )
            else:
                segments = merge_asr_chunk_segments(segments, chunk_segments, chunk, duration=duration)
            completed_chunks = chunk_number
            save_partial_progress()
            completed_minutes = min(float(chunk.get("keep_until") or 0.0), duration) / 60.0
            total_minutes = duration / 60.0
            publish_audio_progress(
                f"已完成 {chunk_number}/{chunk_total} 片（{completed_minutes:.0f}/{total_minutes:.0f} 分钟）",
                completed_chunks,
                0.37,
                0.02,
                max(len(chunks), 1),
            )
            self.append_video_copywriting_backend_progress(
                "音频对白识别",
                0.37 + 0.02 * (completed_chunks / max(len(chunks), 1)),
                f"音频片段 {chunk_number}/{chunk_total} | 已完成约 {completed_minutes:.0f}/{total_minutes:.0f} 分钟 | 模型 {asr_model_name}",
                task_id=task_id,
                force=True,
                task_key=f"asr-chunk-{chunk_number}",
            )
            for completed_path in (chunk_wav if chunk_wav != wav_path else None, chunk_srt, chunk_txt, chunk_words):
                try:
                    if completed_path and completed_path.exists():
                        completed_path.unlink()
                except OSError:
                    pass
        asr_model_name = get_asr_model_label(asr_model)
        verified_no_speech = bool(not segments and verified_no_speech_chunks == len(chunks))
        info = {
            "enabled": bool(segments) or verified_no_speech,
            "status": (
                "音频 ASR 已完成，VAD 未检测到语音对白"
                if verified_no_speech
                else f"已启用音频 ASR 对照，共 {len(segments)} 行"
            ),
            "line_count": len(segments),
            "verified_no_speech": verified_no_speech,
            "model": asr_model_name,
            "chunk_count": len(chunks),
            "hardware_backend": " → ".join(actual_backends) or planned_backend_label,
            "word_timestamps_version": VIDEO_COPYWRITING_AUDIO_WORD_TIMESTAMPS_VERSION,
            "word_count": sum(len(item.get("words") or []) for item in segments),
            "runtime_device": str(last_asr_runtime.get("device") or ""),
            "runtime_compute_type": str(last_asr_runtime.get("compute_type") or ""),
            "peak_working_set_bytes": int(last_asr_runtime.get("peak_working_set_bytes") or 0),
        }
        self.save_video_copywriting_audio_cache(
            video_path,
            duration,
            planned_asr_model,
            segments,
            info,
            require_word_timestamps=True,
        )
        try:
            if partial_cache_path and partial_cache_path.exists():
                partial_cache_path.unlink()
        except OSError:
            pass
        return segments, info
    except subprocess.TimeoutExpired:
        return finish_local_failure({"enabled": False, "status": "音频 ASR 超时，未产出音频证据"})
    except RuntimeError as error:
        if str(error) == "全感知识别任务已取消。":
            raise
        return finish_local_failure({"enabled": False, "status": f"音频 ASR 失败，未产出音频证据：{error}"})
    except Exception as error:
        return finish_local_failure({"enabled": False, "status": f"音频 ASR 失败，未产出音频证据：{error}"})
    finally:
        for temp_path in dict.fromkeys(temp_paths):
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass

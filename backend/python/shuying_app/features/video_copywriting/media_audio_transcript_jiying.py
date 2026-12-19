# -*- coding: utf-8 -*-
"""Jiying modelApi ASR extraction for video-copywriting audio evidence."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path


def get_jiying_asr_timeout(duration):
    raw = os.environ.get("SHUYING_JIYING_ASR_TIMEOUT", "").strip()
    if raw:
        try:
            return max(30.0, min(21600.0, float(raw)))
        except (TypeError, ValueError):
            pass
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value <= 120:
        return 120.0
    if duration_value <= 900:
        return max(180.0, min(600.0, duration_value * 0.5 + 120.0))
    return max(600.0, min(3600.0, duration_value * 0.8 + 300.0))


def get_jiying_asr_idle_timeout(duration):
    raw = os.environ.get("SHUYING_JIYING_ASR_IDLE_TIMEOUT", "").strip()
    if raw:
        try:
            return max(30.0, min(600.0, float(raw)))
        except (TypeError, ValueError):
            pass
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value <= 120:
        return 60.0
    return max(90.0, min(300.0, duration_value * 0.15 + 60.0))


def extract_video_copywriting_audio_transcript_with_jiying_modelapi(self, video_path, duration, task_id):
    root = self.get_jiying_modelapi_root()
    if not root:
        raise RuntimeError("未找到述影 modelApi 运行时，请确认 extra_resources/jiying_model_api 已封装")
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
    if self.is_jiying_modelapi_temporarily_unhealthy("asr"):
        reason_getter = getattr(self, "get_jiying_modelapi_unhealthy_reason", None)
        reason = str(
            reason_getter("asr") if callable(reason_getter) else getattr(self, "_jiying_modelapi_unhealthy_reason", "")
        )
        if not reason:
            reason = "同任务内已有 modelApi ASR 请求超时"
        raise RuntimeError(f"述影 modelApi 本任务已熔断，直接切换完整本地 ASR：{reason[:160]}")
    alias_path, alias_label = self.prepare_jiying_modelapi_input_path(video_path, task_id=task_id)
    stat_key = hashlib.sha1(str(alias_path).encode("utf-8", errors="ignore")).hexdigest()[:16]
    out_dir = Path(tempfile.gettempdir()) / "shuying_jiying_modelapi" / "asr" / f"task_{task_id}_{stat_key}"
    try:
        if out_dir.exists():
            shutil.rmtree(out_dir, ignore_errors=True)
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise RuntimeError(f"无法创建述影 ASR 输出目录：{error}") from error
    timeout = get_jiying_asr_timeout(duration)
    idle_timeout = get_jiying_asr_idle_timeout(duration)
    self.append_backend_log(f"音频 ASR 引擎：述影 modelApi asr(auto) | {alias_label or '原始路径'}")
    self.append_video_copywriting_backend_progress(
        "音频对白识别",
        0.365,
        f"述影 modelApi ASR 已启动 | model_type=auto | {alias_label or '原始路径'}",
        task_id=task_id,
        force=True,
        task_key="jiying-modelapi-asr",
    )
    result = self.run_jiying_modelapi_request(
        "asr",
        {
            "model_type": "auto",
            "file_path": str(alias_path),
            "output_dir": str(out_dir),
            "compute_type": "float32",
        },
        task_id=task_id,
        timeout=timeout,
        idle_timeout=idle_timeout,
        progress_stage="音频对白识别",
    )
    srt_candidates = sorted(out_dir.glob("*.srt"), key=lambda path: path.stat().st_mtime, reverse=True)
    txt_candidates = sorted(out_dir.glob("*.txt"), key=lambda path: path.stat().st_mtime, reverse=True)
    srt_text = ""
    if srt_candidates:
        try:
            srt_text = srt_candidates[0].read_text(encoding="utf-8", errors="replace")
        except OSError:
            srt_text = ""
    segments = self.parse_video_copywriting_srt_segments(srt_text)
    if not segments:
        transcript = ""
        for txt_path in txt_candidates:
            if txt_path.name.endswith(("_spk.txt", "_srt.txt", "_time_content.txt", "_times_info.txt")):
                continue
            try:
                transcript = txt_path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                transcript = ""
            if transcript:
                break
        segments = self.build_video_copywriting_fallback_audio_segments(transcript, duration)
    info = {
        "enabled": bool(segments),
        "status": f"述影 modelApi ASR 已完成，共 {len(segments)} 行",
        "line_count": len(segments),
        "model": "述影 modelApi asr(auto)",
        "output_dir": str(out_dir),
        "engine_result": result,
    }
    if not segments:
        raise RuntimeError("述影 modelApi ASR 未生成有效对白文本")
    self.save_video_copywriting_audio_cache(video_path, duration, root, segments, info)
    self.append_video_copywriting_backend_progress(
        "音频对白识别",
        0.39,
        f"述影 modelApi ASR 完成 | 音频行 {len(segments)}",
        task_id=task_id,
        force=True,
        task_key="jiying-modelapi-asr",
    )
    return segments, info

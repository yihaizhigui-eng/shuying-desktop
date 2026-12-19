# -*- coding: utf-8 -*-
"""Initial video-bucket payload construction."""

from __future__ import annotations


def prepare_video_copywriting_video_clip_payloads(
    self,
    video_path,
    clips,
    subtitles,
    audio_segments,
    audio_info,
    task_id,
    recognition_start,
    prepare_span,
    acceleration_label,
    frame_evidence_plan=None,
    prewarmed_frames=0,
):
    clips = list(clips or [])
    total = len(clips)
    self.video_copywriting_visual_embed_total_clips = total
    if not total:
        return []
    payloads = []
    report_step = max(1, total // 20)
    last_reported = 0
    self.append_video_copywriting_backend_progress(
        "视频桶切片",
        recognition_start,
        f"开始整理本地视频桶证据 0/{total} | 旧图片证据已跳过 | {acceleration_label}",
        task_id=task_id,
        force=True,
        task_key="video-bucket-payloads",
    )
    for index, clip in enumerate(clips, 1):
        if task_id != getattr(self, "video_copywriting_task_id", None):
            return []
        try:
            start = float((clip or {}).get("start_time", 0.0) or 0.0)
            end = float((clip or {}).get("end_time", start) or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        progress = recognition_start + (index / max(total, 1)) * min(prepare_span, 0.20)
        subtitle_text = self.format_video_copywriting_subtitle_evidence(subtitles, start, end)
        audio_text = self.format_video_copywriting_audio_evidence(audio_segments, start, end)
        payload = {
            "index": index,
            "total": total,
            "clip": clip,
            "frame_infos": [],
            "subtitle_text": subtitle_text,
            "audio_text": audio_text,
            "audio_info": audio_info,
            "evidence_mode": "video_bucket_text",
            "source_frame_count": 0,
        }
        slice_path = str((clip or {}).get("slice_path") or "").strip()
        if slice_path:
            payload["local_video_path"] = slice_path
            payload["bucket_video_local_path"] = slice_path
        payloads.append(payload)
        should_report = index == total or index == 1 or index - last_reported >= report_step
        if should_report:
            last_reported = index
            self.append_video_copywriting_backend_progress(
                "视频桶切片",
                progress,
                f"本地视频桶证据 {index}/{total} | 文本证据已绑定 | 不发送图片证据",
                task_id=task_id,
                force=index == total,
                task_key="video-bucket-payloads",
            )
            self.after(
                0,
                lambda index=index, total=total, progress=progress: self.set_video_copywriting_progress(
                    progress,
                    f"正在整理视频桶证据 {index}/{total}",
                    hint="使用本地小视频 + 同桶 txt，不再走图片识别",
                    cap=recognition_start + prepare_span,
                    running=True,
                ),
            )
    self.append_video_copywriting_backend_progress(
        "视频桶切片",
        recognition_start + prepare_span,
        f"本地视频桶证据完成 {total}/{total} | 图片证据 0",
        task_id=task_id,
        force=True,
        task_key="video-bucket-payloads",
    )
    return payloads

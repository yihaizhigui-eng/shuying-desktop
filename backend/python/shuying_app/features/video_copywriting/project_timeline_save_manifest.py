# -*- coding: utf-8 -*-
"""Manifest helpers for video copywriting project evidence saves."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from shuying_app.features.video_copywriting import project_timeline_save_config as config
from shuying_app.features.video_copywriting.audio_calibration_gate import (
    evaluate_video_copywriting_audio_calibration_gate,
    normalize_video_copywriting_audio_calibration_warning,
)


def get_story_bucket_video_counts(story_bucket_payloads):
    bucket_remote_video_count = sum(
        1 for item in story_bucket_payloads if isinstance(item, dict) and str(item.get("bucket_video_url") or "").strip()
    )
    local_bucket_video_count = sum(
        1
        for item in story_bucket_payloads
        if isinstance(item, dict) and str(item.get("bucket_video_local_path") or item.get("local_video_path") or "").strip()
    )
    story_bucket_seconds = []
    for item in story_bucket_payloads:
        if not isinstance(item, dict):
            continue
        try:
            story_bucket_seconds.append(float(item.get("bucket_seconds", 0.0) or 0.0))
        except (TypeError, ValueError):
            pass
    avg_story_bucket_seconds = sum(story_bucket_seconds) / max(len(story_bucket_seconds), 1)
    return bucket_remote_video_count, local_bucket_video_count, avg_story_bucket_seconds


def _as_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def build_audio_calibration_status(audio_info):
    audio_info = audio_info if isinstance(audio_info, dict) else {}
    calibration = audio_info.get("ai_audio_calibration")
    line_count = _as_int(audio_info.get("line_count"), 0)
    audio_enabled = bool(audio_info.get("enabled")) or line_count > 0
    status = {
        "required": audio_enabled and line_count > 0,
        "present": isinstance(calibration, dict),
        "ok": True,
        "audio_enabled": audio_enabled,
        "audio_line_count": line_count,
        "groups": 0,
        "source_groups": 0,
        "confirmed_lines": 0,
        "unverified_lines": 0,
        "failed_groups": 0,
        "failed_attempts": 0,
        "retry_rounds": 0,
        "warnings": [],
        "issues": [],
    }
    if not status["required"]:
        return status
    if not isinstance(calibration, dict):
        status["warnings"].append("ASR 大模型对白校准状态缺失，已按音频低置信处理")
        return status
    groups = _as_int(calibration.get("groups"), 0)
    source_groups = _as_int(calibration.get("source_groups"), groups)
    calibration_mode = str(calibration.get("mode") or "").strip()
    deterministic_alignment = calibration_mode in {
        "subtitle_asr_alignment",
        "local_asr_subtitle_speaker_timeline",
    }
    confirmed_lines = _as_int(calibration.get("confirmed_lines"), 0)
    unverified_lines = _as_int(calibration.get("unverified_lines"), 0)
    failed_groups = _as_int(calibration.get("failed_groups"), 0)
    failed_attempts = _as_int(calibration.get("failed_attempts"), 0)
    retry_rounds = _as_int(calibration.get("retry_rounds"), 0)
    status.update(
        {
            "enabled": bool(calibration.get("enabled")),
            "mode": calibration_mode,
            "provider_key": str(calibration.get("provider_key") or ""),
            "provider_label": str(calibration.get("provider_label") or ""),
            "model": str(calibration.get("model") or ""),
            "groups": groups,
            "source_groups": source_groups,
            "confirmed_lines": confirmed_lines,
            "unverified_lines": unverified_lines,
            "failed_groups": failed_groups,
            "failed_attempts": failed_attempts,
            "retry_rounds": retry_rounds,
            "status": str(calibration.get("status") or ""),
        }
    )
    if not status["enabled"]:
        status["warnings"].append("ASR 大模型对白校准未启用或未完成，已按音频低置信处理")
    if groups <= 0 and not deterministic_alignment:
        status["warnings"].append("ASR 大模型对白校准批次为空，已按音频低置信处理")
    if failed_groups > 0:
        status["warnings"].append(
            f"ASR 大模型对白校准仍有 {failed_groups}/{max(groups, 1)} 批失败，已按音频低置信处理"
        )
    if confirmed_lines <= 0:
        status["warnings"].append("ASR 大模型对白校准没有确认任何对白行，已按音频低置信处理")
    quality_gate = evaluate_video_copywriting_audio_calibration_gate(confirmed_lines, unverified_lines)
    status["quality_gate"] = {
        "ok": bool(quality_gate.get("ok")),
        "checked_lines": quality_gate.get("checked_lines"),
        "confirmed_lines": quality_gate.get("confirmed_lines"),
        "unverified_lines": quality_gate.get("unverified_lines"),
        "unverified_ratio": quality_gate.get("unverified_ratio"),
        "minimum_confirmed_lines": quality_gate.get("minimum_confirmed_lines"),
    }
    if quality_gate.get("issue"):
        status["warnings"].append(
            normalize_video_copywriting_audio_calibration_warning(
                f"{quality_gate['issue']}；已按低置信音频继续使用画面/OCR/videoBucket 证据"
            )
        )
    elif quality_gate.get("warning"):
        status["warnings"].append(quality_gate["warning"])
    calibration_warnings = calibration.get("warnings") if isinstance(calibration, dict) else []
    if isinstance(calibration_warnings, list):
        for item in calibration_warnings:
            warning = normalize_video_copywriting_audio_calibration_warning(item)
            if warning and warning not in status["warnings"]:
                status["warnings"].append(warning)
    if failed_attempts > 0 and failed_groups <= 0:
        status["warnings"].append(
            f"ASR 大模型对白校准曾发生 {failed_attempts} 次请求失败，已在 {retry_rounds or 1} 轮内重试恢复"
        )
    normalized_warnings = []
    for item in status["warnings"]:
        warning = normalize_video_copywriting_audio_calibration_warning(item)
        if warning and warning not in normalized_warnings:
            normalized_warnings.append(warning)
    status["warnings"] = normalized_warnings
    status["ok"] = not status["issues"]
    return status


def build_source_evidence_integrity(source_clip_manifests, clips, clip_manifests):
    source_clip_manifests = list(source_clip_manifests or [])
    clip_manifests = list(clip_manifests or [])
    expected_total = len(list(clips or []))
    expected_indexes = list(range(1, expected_total + 1))
    source_indexes = [
        _as_int((item or {}).get("clip_id"), 0)
        for item in source_clip_manifests
        if isinstance(item, dict)
    ]
    bucket_indexes = [
        _as_int((item or {}).get("clip_id"), 0)
        for item in clip_manifests
        if isinstance(item, dict)
    ]
    covered_source_indexes = []
    issues = []
    for item in clip_manifests:
        if not isinstance(item, dict):
            issues.append("剧情桶清单包含无效对象")
            continue
        source_refs = [_as_int(value, 0) for value in list(item.get("source_clip_indexes") or [])]
        if not source_refs or any(value <= 0 for value in source_refs):
            issues.append(f"剧情桶 {_as_int(item.get('clip_id'), 0)} 缺少有效源片段引用")
        if _as_int(item.get("source_clip_count"), len(source_refs)) != len(source_refs):
            issues.append(f"剧情桶 {_as_int(item.get('clip_id'), 0)} 源片段数量标记错误")
        covered_source_indexes.extend(source_refs)
        recognition = item.get("recognition") if isinstance(item.get("recognition"), dict) else {}
        if str(recognition.get("status") or "").strip().casefold() != "ok":
            issues.append(f"剧情桶 {_as_int(item.get('clip_id'), 0)} 识别结果缺失或质量未通过")

    if len(source_clip_manifests) != expected_total:
        issues.append(f"源片段清单数量不完整：{len(source_clip_manifests)}/{expected_total}")
    if source_indexes != expected_indexes:
        issues.append("源片段清单索引缺失、重复或乱序")
    if not clip_manifests:
        issues.append("剧情桶清单为空")
    elif bucket_indexes != list(range(1, len(clip_manifests) + 1)):
        issues.append("剧情桶清单索引缺失、重复或乱序")
    if covered_source_indexes != expected_indexes:
        missing = sorted(set(expected_indexes) - set(covered_source_indexes))
        duplicates = sorted(
            index for index in set(covered_source_indexes) if covered_source_indexes.count(index) > 1
        )
        if missing:
            issues.append("剧情桶清单遗漏源片段：" + ",".join(str(item) for item in missing[:20]))
        if duplicates:
            issues.append("剧情桶清单重复引用源片段：" + ",".join(str(item) for item in duplicates[:20]))
        if not missing and not duplicates:
            issues.append("剧情桶清单源片段顺序与原视频不一致")
    issues = list(dict.fromkeys(str(item) for item in issues if str(item).strip()))
    return {
        "ok": not issues,
        "policy": "complete-no-silent-reduction",
        "expected_source_clips": expected_total,
        "prepared_source_clips": len(source_clip_manifests),
        "source_clip_indexes": source_indexes,
        "story_bucket_count": len(clip_manifests),
        "story_bucket_indexes": bucket_indexes,
        "covered_source_clips": len(covered_source_indexes),
        "covered_source_indexes": covered_source_indexes,
        "issues": issues,
    }


def build_quality_self_test(
    evidence_dir,
    scenes,
    source_clip_manifests,
    clip_manifests,
    video_bucket_list_path,
    final_story_track_path,
    final_story_track,
    writing_event_track_path,
    writing_event_track,
    writing_event_entries,
    dependency_install_result,
):
    return {
        "summary": "述影式 videoBucket 源头证据链：识别结束即生成 raw/corrected/writing 三层同桶 txt，写作只读取写作轨层。",
        "project_evidence_path": str(evidence_dir / "project_manifest.json"),
        "scene_count": len(scenes or []),
        "source_clip_count": len(source_clip_manifests),
        "story_bucket_count": len(clip_manifests),
        "video_bucket_list": video_bucket_list_path,
        "final_story_track": str(final_story_track_path) if final_story_track else "",
        "writing_event_track": str(writing_event_track_path) if writing_event_track else "",
        "writing_event_rows": len(writing_event_entries),
        "dependency_install": dependency_install_result,
    }


def build_project_manifest_payload(
    owner,
    *,
    evidence_dir,
    video_path,
    duration,
    scenes,
    subtitles,
    audio_segments,
    audio_info,
    frame_total,
    scene_source,
    acceleration_label,
    selected_model,
    source_clip_manifests,
    clips,
    clip_manifests,
    avg_story_bucket_seconds,
    bucket_remote_video_count,
    local_bucket_video_count,
    story_buckets_manifest_path,
    source_clips_manifest_path,
    clips_dir,
    raw_timeline_path,
    final_story_track_path,
    final_story_track,
    final_story_timeline_path,
    writing_event_track_path,
    writing_event_track,
    writing_event_timeline_path,
    video_bucket_list_path,
    quality_self_test,
):
    audio_calibration = build_audio_calibration_status(audio_info)
    source_evidence_integrity = build_source_evidence_integrity(
        source_clip_manifests,
        clips,
        clip_manifests,
    )
    recognition_issues = list(
        dict.fromkeys(
            str(item)
            for item in (
                list(audio_calibration.get("issues") or [])
                + list(source_evidence_integrity.get("issues") or [])
            )
            if str(item).strip()
        )
    )
    native_video_route = getattr(owner, "video_copywriting_media_route_state", None)
    if not isinstance(native_video_route, dict):
        native_video_route = getattr(owner, "video_copywriting_native_video_route", None)
    native_video_route = dict(native_video_route) if isinstance(native_video_route, dict) else {}
    recognition_route_contract = getattr(owner, "video_copywriting_recognition_route_contract", None)
    recognition_route_snapshot = getattr(recognition_route_contract, "snapshot", None)
    recognition_route_snapshot = (
        dict(recognition_route_snapshot)
        if isinstance(recognition_route_snapshot, dict)
        else {}
    )
    video_fingerprint = {
        "name": Path(str(video_path or "")).name,
        "source_path": str(video_path or ""),
        "source_path_resolved": "",
        "size": 0,
        "mtime_ns": 0,
        "cache_digest": "",
    }
    try:
        source = Path(str(video_path or "")).resolve()
        stat = source.stat()
        video_fingerprint.update(
            {
                "source_path_resolved": str(source).lower(),
                "size": int(stat.st_size),
                "mtime_ns": int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1000000000))),
                "cache_digest": owner.build_video_copywriting_video_cache_digest(video_path)
                if hasattr(owner, "build_video_copywriting_video_cache_digest")
                else "",
            }
        )
    except OSError:
        pass
    return {
        "version": config.VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION,
        "quality_engine": config.VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
        "quality_signature": owner.get_video_copywriting_quality_engine_signature(video_path, selected_model),
        "evidence_mode": config.VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "selected_model": str(selected_model or ""),
        "native_video_route": native_video_route,
        "recognition_route_contract": recognition_route_snapshot,
        "media_transport_route": str(native_video_route.get("media_transport_route") or ""),
        "has_user_bucket": native_video_route.get("has_user_bucket")
        if isinstance(native_video_route.get("has_user_bucket"), bool)
        else None,
        "video": {
            "name": Path(str(video_path or "")).name,
            "source_path": str(video_path or ""),
            "source_path_resolved": video_fingerprint.get("source_path_resolved", ""),
            "size": int(video_fingerprint.get("size", 0) or 0),
            "mtime_ns": int(video_fingerprint.get("mtime_ns", 0) or 0),
            "cache_digest": str(video_fingerprint.get("cache_digest") or ""),
            "duration": round(float(duration or 0.0), 3),
            "duration_text": owner.format_video_copywriting_time(duration),
        },
        "scene_source": str(scene_source or ""),
        "acceleration": str(acceleration_label or ""),
        "scene_count": len(scenes or []),
        "recognition_unit": "story_bucket",
        "source_clip_count": len(source_clip_manifests) or len(clips or []),
        "story_bucket_count": len(clip_manifests),
        "story_bucket_avg_seconds": round(avg_story_bucket_seconds, 3),
        "subtitle_count": len(subtitles or []),
        "audio_segment_count": len(audio_segments or []),
        "audio_info": audio_info if isinstance(audio_info, dict) else {},
        "asr_calibration": audio_calibration,
        "source_evidence_integrity": source_evidence_integrity,
        "recognition_warnings": list(audio_calibration.get("warnings") or []),
        "recognition_issues": recognition_issues,
        "frame_count": int(frame_total or 0),
        "evidence_transport": {
            "remote_bucket_video_count": bucket_remote_video_count,
            "local_bucket_video_count": local_bucket_video_count,
            "mode": "bucket_video" if bucket_remote_video_count > 0 else "local_video_bucket",
            "media_transport_route": str(native_video_route.get("media_transport_route") or ""),
            "native_video_input": str(native_video_route.get("native_video_input") or ""),
            "has_user_bucket": native_video_route.get("has_user_bucket")
            if isinstance(native_video_route.get("has_user_bucket"), bool)
            else None,
        },
        "paths": {
            "video_bucket_list": video_bucket_list_path,
            "story_buckets_manifest": str(story_buckets_manifest_path),
            "source_clips_manifest": str(source_clips_manifest_path),
            "clips_dir": str(clips_dir),
            "raw_video_bucket_timeline": str(raw_timeline_path),
            "final_story_track": str(final_story_track_path) if final_story_track else "",
            "final_story_track_timeline": str(final_story_timeline_path) if final_story_track else "",
            "writing_event_track": str(writing_event_track_path) if writing_event_track else "",
            "writing_event_track_timeline": str(writing_event_timeline_path) if writing_event_track else "",
        },
        "notes": [
            "Writing evidence is generated at source from final_story_track and writing_event_track.",
            "Each same-bucket txt contains raw recognition, corrected evidence and writing-track layers.",
            "The number of story buckets is adaptive to video duration; it is not a fixed 24-bucket rule.",
        ],
        "quality_self_test": quality_self_test,
    }

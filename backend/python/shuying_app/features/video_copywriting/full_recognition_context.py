# -*- coding: utf-8 -*-
"""Final timeline aggregation and context construction."""

from __future__ import annotations

import re
from pathlib import Path

from .full_recognition_config import redact_ai_secret


class VideoCopywritingFullRecognitionContextMixin:
    def extract_video_copywriting_current_bucket_layer_text(self, text):
        text = str(text or "")
        if not text:
            return ""
        extractor = getattr(self, "extract_video_copywriting_video_bucket_text_layer", None)
        if callable(extractor):
            for layer in ("writing", "raw"):
                try:
                    extracted = extractor(text, layer)
                except Exception:
                    extracted = ""
                if str(extracted or "").strip():
                    return str(extracted or "").strip()
        markers = (
            ("<<<WRITING_TRACK_START>>>", "<<<WRITING_TRACK_END>>>"),
            ("<<<RAW_RECOGNITION_START>>>", "<<<RAW_RECOGNITION_END>>>"),
        )
        for start_marker, end_marker in markers:
            start_index = text.rfind(start_marker)
            if start_index < 0:
                continue
            content_start = start_index + len(start_marker)
            end_index = text.find(end_marker, content_start)
            if end_index < 0:
                continue
            extracted = text[content_start:end_index].strip()
            if extracted:
                return extracted
        return text.strip()

    def normalize_video_copywriting_current_bucket_context_text(self, text):
        text = self.extract_video_copywriting_current_bucket_layer_text(text)
        cleaner = getattr(self, "clean_video_copywriting_recognition_result_text", None)
        if callable(cleaner):
            try:
                text = cleaner(text)
            except Exception:
                text = str(text or "").strip()
        else:
            text = str(text or "").strip()
        if not text:
            return ""
        rows = []
        seen = set()
        normalizer = getattr(self, "normalize_video_copywriting_bucket_line_for_writing", None)
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", str(raw or "")).strip()
            if not line or line.startswith("<<<"):
                continue
            if callable(normalizer) and re.match(r"^\[\d{1,2}:\d{2}", line):
                try:
                    line = normalizer(line)
                except Exception:
                    pass
            key = re.sub(r"\s+", " ", line)
            if not key or key in seen:
                continue
            seen.add(key)
            rows.append(line)
        return "\n".join(rows).strip()

    def build_video_copywriting_current_bucket_writing_evidence(self, clip_payloads, clip_results, raw_timeline):
        parts = []
        seen_paths = set()
        clip_results = clip_results if isinstance(clip_results, dict) else {}

        def item_index(item, fallback=0):
            try:
                return int((item or {}).get("index", 0) or fallback or 0)
            except (TypeError, ValueError):
                return int(fallback or 0)

        def append_part(index, text, source_label):
            normalized = self.normalize_video_copywriting_current_bucket_context_text(text)
            if not normalized:
                return False
            label = f"剧情桶 {int(index or len(parts) + 1)}"
            if source_label:
                label += f"（{source_label}）"
            parts.append(label + "：\n" + normalized)
            return True

        for position, item in enumerate(list(clip_payloads or []), 1):
            if not isinstance(item, dict):
                continue
            index = item_index(item, position)
            candidate_paths = []
            for key in (
                "local_video_text_path",
                "video_bucket_text_path",
                "bucket_video_text_path",
            ):
                value = str(item.get(key) or "").strip()
                if value:
                    candidate_paths.append(Path(value))
            for key in (
                "bucket_video_local_path",
                "local_video_path",
                "native_video_media_local_path",
            ):
                value = str(item.get(key) or "").strip()
                if value:
                    try:
                        candidate_paths.append(Path(value).with_suffix(".txt"))
                    except ValueError:
                        pass
            added = False
            for path in candidate_paths:
                try:
                    resolved = str(path.resolve()).lower()
                except OSError:
                    resolved = str(path).lower()
                if resolved in seen_paths:
                    continue
                seen_paths.add(resolved)
                try:
                    if not path.exists() or not path.is_file():
                        continue
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if append_part(index, text, "本轮同桶txt"):
                    added = True
                    break
            if added:
                continue
            for key, source_label in (
                ("video_bucket_writing_text", "本轮同桶写作层"),
                ("video_bucket_text", "本轮同桶txt"),
                ("video_bucket_recognition_text", "本轮识别文本"),
                ("video_bucket_raw_text", "本轮原始识别"),
            ):
                if append_part(index, item.get(key), source_label):
                    added = True
                    break
            if added:
                continue
            result_text = clip_results.get(index)
            if result_text is None:
                result_text = clip_results.get(position)
            append_part(index, result_text, "本轮模型返回")

        if not parts:
            normalized_raw = self.normalize_video_copywriting_current_bucket_context_text(raw_timeline)
            if normalized_raw:
                parts.append("本轮模型返回合并时间轴：\n" + normalized_raw)
        if not parts:
            return "", ""
        evidence = (
            "证据状态：项目级证据包未完整落盘；以下内容来自本轮识别模型返回并写入的 videoBucket 同桶 txt/识别文本。"
            "\n使用规则：本证据只陈列本轮真实识别事实，不生成新剧情，不替代用户当前文案要求。"
            "\n\n同桶原始连续证据轨：\n"
            + "\n\n".join(parts)
        )
        return evidence.strip(), "本轮videoBucket同桶txt识别证据"

    def build_video_copywriting_full_recognition_context(self, video_path, selected_model, task_id, evidence, state):
        clips = evidence["clips"]
        subtitles = evidence["subtitles"]
        audio_segments = evidence["audio_segments"]
        audio_info = evidence["audio_info"]
        duration = evidence["duration"]
        scenes = evidence["scenes"]
        scene_source = evidence["scene_source"]
        acceleration_label = evidence["acceleration_label"]
        clip_payloads = state["clip_payloads"]
        source_clip_payloads = state["source_clip_payloads"]
        source_frame_total = state["source_frame_total"]
        frame_total = state["frame_total"]
        clip_results = state["clip_results"]
        recognition_unit_label = state["recognition_unit_label"]
        clip_texts = [clip_results[index] for index in sorted(clip_results)]

        if not clip_texts:
            return ""
        self.append_video_copywriting_backend_progress("聚合上下文", 0.94, f"正在聚合 {len(clip_texts)} 个{recognition_unit_label}结果", task_id=task_id, force=True)
        self.after(0, lambda: self.set_video_copywriting_progress(0.94, "正在聚合全片上下文", hint="整理完整时间轴，准备进入对话写文案", cap=0.985, running=True))
        self.after(0, lambda: self.set_video_copywriting_status("正在聚合全片上下文", "#ffd863"))
        raw_timeline = self.merge_video_copywriting_clip_texts(clip_texts)
        timeline = self.clean_video_copywriting_ai_text(raw_timeline)
        project_evidence_path = ""
        self.video_copywriting_last_writing_shot_timeline_text = ""
        self.video_copywriting_last_writing_event_track_timeline_text = ""
        self.video_copywriting_last_final_story_track_timeline_text = ""
        try:
            project_evidence_path = self.save_video_copywriting_project_evidence(
                video_path,
                task_id,
                duration,
                scenes,
                clips,
                subtitles,
                clip_payloads,
                clip_results,
                timeline,
                raw_timeline,
                scene_source,
                frame_total,
                acceleration_label,
                audio_segments,
                audio_info,
                selected_model,
                source_clip_payloads=source_clip_payloads,
                story_bucket_payloads=clip_payloads,
            )
            self.save_video_copywriting_quality_self_test_cache(
                video_path,
                selected_model,
                getattr(self, "video_copywriting_quality_self_test_result", {}),
            )
        except Exception as evidence_error:
            self.append_backend_log(f"项目级全感知证据包保存失败，继续使用时间轴上下文：{redact_ai_secret(str(evidence_error))[:180]}", level="ERROR")
        full_writing_evidence, full_writing_source = self.build_video_copywriting_full_writing_evidence_from_project(
            project_evidence_path
        )
        if not full_writing_evidence:
            full_writing_evidence, full_writing_source = self.build_video_copywriting_current_bucket_writing_evidence(
                clip_payloads,
                clip_results,
                raw_timeline,
            )
            if full_writing_evidence:
                self.append_backend_log(
                    f"项目级证据包暂不可用，已使用本轮真实识别产物进入写作上下文：{full_writing_source}。"
                    "本轮不会返回空识别结果。",
                    level="WARN",
                )
        if full_writing_evidence:
            context_timeline = full_writing_evidence
            self.append_backend_log(
                f"写作主证据已使用电影解说剧情骨架 + 画面细节轨：{full_writing_source}，不再使用 compact 压缩轨。"
            )
        else:
            self.append_backend_log(
                "视频识别未生成述影式 videoBucketList 同桶 txt，已停止进入写作上下文，避免旧规则证据混入。",
                level="ERROR",
            )
            return ""
        return self.build_video_copywriting_context_text(
            video_path,
            duration,
            scenes,
            clips,
            subtitles,
            context_timeline,
            scene_source,
            frame_total,
            acceleration_label,
            audio_segments,
            audio_info,
            project_evidence_path,
            source_clip_count=len(source_clip_payloads),
            story_bucket_count=len(clip_payloads),
            source_frame_total=source_frame_total,
        )

# -*- coding: utf-8 -*-
"""Video copywriting clip result quality validation."""

from __future__ import annotations

import math
import re

from shuying_app.features.video_copywriting.asr_noise import (
    is_video_copywriting_noisy_asr_line,
)
from shuying_app.features.video_copywriting.evidence_result_identity import VideoCopywritingEvidenceResultIdentityMixin
from shuying_app.features.video_copywriting.evidence_result_quality_config import (
    configure_video_copywriting_evidence_result_quality_dependencies,
)


class VideoCopywritingEvidenceResultQualityMixin(VideoCopywritingEvidenceResultIdentityMixin):

        def has_video_copywriting_rolling_credit_noise(self, text):
            compact_lines = [
                re.sub(r"\s+", "", str(line or ""))
                for line in str(text or "").splitlines()
                if str(line or "").strip()
            ]
            if not compact_lines:
                return False
            patterns = (
                r"(?:黑色背景|字幕|画面).{0,24}(?:字幕|名单|版权|声明).{0,24}(?:滚动|展示|列出|呈现)",
                r"(?:字幕|名单).{0,24}(?:工作人员|主创|后期|技术支持|发行|出品|版权|法律|品牌支持|合作机构)",
                r"(?:工作人员|主创人员|后期人员|发行方|出品公司|版权声明|法律条文|品牌支持|合作机构).{0,24}(?:名单|字幕|滚动|展示)",
                r"(?:字幕不断滚动|字幕持续滚动|字幕排版整齐|职员表)",
            )
            for compact in compact_lines:
                if any(re.search(pattern, compact) for pattern in patterns):
                    return True
                if hasattr(self, "is_video_copywriting_ocr_noise_text") and self.is_video_copywriting_ocr_noise_text(compact, strong_only=True):
                    return True
            return False

        def count_video_copywriting_static_scene_progress_signals(self, text, parsed_visuals, item=None):
            visual_text = "\n".join(str(visual or "") for visual in parsed_visuals)
            compact = re.sub(r"\s+", "", f"{visual_text}\n{text}")
            if not compact:
                return 0
            signal_patterns = (
                r"(?:收拾|整理|塞进|拿起|放下|递给|抢过|推开|拦住|抱住|拉扯|转身|离开|冲出|追上|坐下|站起|跪下|开门|关门|上车|下车|接起|挂断)",
                r"(?:电话|手机|来电|命令|通知|消息|护照|行李|箱子|车窗|出租车|文件|照片|监控|录音|证据)",
                r"(?:争吵|质问|逼问|求饶|哀求|威胁|拒绝|答应|承认|解释|怀疑|发现|看见|听见|误会|摊牌|分手|背叛|命令)",
                r"(?:失望|崩溃|愤怒|沉默|害怕|紧张|犹豫|绝望|冷笑|哭|怒|慌|懵|急)",
                r"(?:因为|所以|原来|其实|没想到|结果|这才|于是|随后|紧接着|直到|可偏偏|不料)",
            )
            signal_count = 0
            for pattern in signal_patterns:
                signal_count += len(re.findall(pattern, compact))
            dialogue_like_count = len(re.findall(r"[“”\"']|说|问|喊|回答|开口", compact))
            if dialogue_like_count >= 10:
                signal_count += 6
            elif dialogue_like_count >= 6:
                signal_count += 4
            elif dialogue_like_count >= 3:
                signal_count += 2
            return signal_count

        def is_video_copywriting_tail_static_story_bucket_result(self, text, parsed_visuals, item=None, result=None):
            result = result if isinstance(result, dict) else {}
            timeline_count = int(result.get("timeline_line_count") or 0)
            minimum_count = int(result.get("minimum_timeline_line_count") or 0)
            if timeline_count < max(8, minimum_count):
                return False
            if float(result.get("event_coverage_ratio") or 0.0) < 0.88:
                return False
            if int(result.get("out_of_range_count") or 0) or int(result.get("time_regression_count") or 0):
                return False
            visual_text = "\n".join(str(visual or "") for visual in parsed_visuals)
            compact = re.sub(r"\s+", "", f"{visual_text}\n{text}")
            if not compact:
                return False
            tail_patterns = (
                r"(?:片尾|尾声|收尾|落幕|落下帷幕|全片落下帷幕|故事彻底结束)",
                r"(?:字幕|演职员表|职员表|名单|版权).{0,18}(?:滚动|展示|出现|持续|开始)",
                r"(?:主题曲|片尾曲|歌声|音乐|前奏).{0,18}(?:响起|进入|继续|响起后)",
                r"(?:渐黑|黑场|定格|最终定格|画面最终)",
                r"(?:结局|终局|余韵|回味).{0,18}(?:沉淀|收束|结束)",
            )
            marker_count = sum(1 for pattern in tail_patterns if re.search(pattern, compact))
            if marker_count >= 2:
                return True
            item = item if isinstance(item, dict) else {}
            try:
                index = int(item.get("index", 0) or 0)
                total = int(
                    item.get("clip_total")
                    or item.get("total")
                    or item.get("clip_count")
                    or item.get("bucket_total")
                    or 0
                )
            except (TypeError, ValueError):
                index = 0
                total = 0
            return bool(total and index >= max(1, total - 1) and marker_count >= 1)

        def measure_video_copywriting_timeline_progress_channel(self, values, weak_patterns=()):
            values = list(values or [])
            normalized_values = []
            for value in values:
                normalized = self.normalize_video_copywriting_organizer_similarity_text(value)
                if not normalized or len(normalized) < 4:
                    continue
                if any(re.search(pattern, normalized) for pattern in weak_patterns):
                    continue
                normalized_values.append(normalized)
            distinct_values = []
            for value in normalized_values:
                if any(self.video_copywriting_text_similarity(value, existing) >= 0.88 for existing in distinct_values):
                    continue
                distinct_values.append(value)
            total_count = len(values)
            return {
                "usable_count": len(normalized_values),
                "usable_ratio": round(len(normalized_values) / max(total_count, 1), 3),
                "distinct_count": len(distinct_values),
            }

        def is_video_copywriting_low_variation_story_bucket_result_acceptable(
            self,
            text,
            parsed_visuals,
            parsed_shots=None,
            parsed_voices=None,
            item=None,
            result=None,
        ):
            item = item if isinstance(item, dict) else {}
            result = result if isinstance(result, dict) else {}
            if self.get_video_copywriting_result_unit_kind(item) != "story_bucket":
                return False
            if (
                result.get("generic_summary")
                or int(result.get("out_of_range_count") or 0)
                or int(result.get("time_regression_count") or 0)
            ):
                return False
            timeline_count = int(result.get("timeline_line_count") or 0)
            minimum_count = int(result.get("minimum_timeline_line_count") or 0)
            if timeline_count < max(8, minimum_count):
                return False
            event_count = int(result.get("event_node_count") or len(item.get("event_nodes") or []))
            try:
                event_coverage = float(result.get("event_coverage_ratio") or 0.0)
            except (TypeError, ValueError):
                event_coverage = 0.0
            if event_count < 8 or event_coverage < 0.9:
                return False
            visual_profile = self.measure_video_copywriting_timeline_progress_channel(
                parsed_visuals,
                weak_patterns=(
                    r"^(?:镜头|画面|场景|人物|两人|众人)$",
                    r"(?:无法确认|无法看清|无法判断|无明显内容|无有效信息|没有明显变化)",
                    r"(?:画面|镜头|场景).{0,8}(?:重复|反复|不变|静止)$",
                ),
            )
            result["visual_progress_usable_ratio"] = visual_profile["usable_ratio"]
            result["visual_progress_distinct_count"] = visual_profile["distinct_count"]
            shot_profile = self.measure_video_copywriting_timeline_progress_channel(
                parsed_shots,
                weak_patterns=(
                    r"^(?:镜头|画面|场景|人物|两人|众人)(?:继续|变化|推进|发生|移动|行动)?$",
                    r"(?:无法确认|无法看清|无法判断|无明显内容|无有效信息|没有明显变化)",
                    r"(?:画面|镜头|场景).{0,8}(?:重复|反复|不变|静止)$",
                ),
            )
            speech_profile = self.measure_video_copywriting_timeline_progress_channel(
                parsed_voices,
                weak_patterns=(
                    r"^(?:无|无关键对白|无明显原声对白|无明显对白|无对白|环境音|背景音乐|音乐)$",
                ),
            )
            result["shot_progress_usable_ratio"] = shot_profile["usable_ratio"]
            result["shot_progress_distinct_count"] = shot_profile["distinct_count"]
            result["speech_progress_usable_ratio"] = speech_profile["usable_ratio"]
            result["speech_progress_distinct_count"] = speech_profile["distinct_count"]

            minimum_shot_progress = max(3, int(math.ceil(timeline_count * 0.38)))
            shot_progress_ok = (
                shot_profile["usable_ratio"] >= 0.72
                and shot_profile["distinct_count"] >= minimum_shot_progress
            )
            audio_anchor_count = int(result.get("audio_anchor_count") or 0)
            audio_anchor_hits = int(result.get("audio_anchor_hit_count") or 0)
            audio_anchor_ratio = audio_anchor_hits / max(audio_anchor_count, 1)
            minimum_speech_progress = max(3, int(math.ceil(timeline_count * 0.30)))
            speech_progress_ok = (
                audio_anchor_count >= 6
                and audio_anchor_ratio >= 0.72
                and speech_profile["usable_ratio"] >= 0.5
                and speech_profile["distinct_count"] >= minimum_speech_progress
            )
            dense_low_variation_ok = (
                timeline_count >= max(8, minimum_count * 2)
                and visual_profile["distinct_count"] >= 2
            )
            if shot_progress_ok:
                result["low_variation_acceptance_channel"] = "shot"
                return True
            if speech_progress_ok:
                result["low_variation_acceptance_channel"] = "speech"
                return True
            if dense_low_variation_ok:
                result["low_variation_acceptance_channel"] = "dense_visual_timeline"
                return True
            return False

        def is_video_copywriting_sparse_story_bucket_result_acceptable(self, text, item=None, result=None):
            item = item if isinstance(item, dict) else {}
            result = result if isinstance(result, dict) else {}
            if self.get_video_copywriting_result_unit_kind(item) != "story_bucket":
                return False
            timeline_count = int(result.get("timeline_line_count") or 0)
            minimum_count = int(result.get("minimum_timeline_line_count") or 0)
            if not minimum_count or timeline_count >= minimum_count:
                return True
            shortfall = minimum_count - timeline_count
            allowed_shortfall = max(1, min(3, int(math.ceil(minimum_count * 0.18))))
            minimum_usable_lines = max(3, minimum_count - allowed_shortfall)
            if shortfall > allowed_shortfall or timeline_count < minimum_usable_lines:
                return False
            if (
                result.get("generic_summary")
                or int(result.get("out_of_range_count") or 0)
                or int(result.get("time_regression_count") or 0)
            ):
                return False
            try:
                event_count = int(result.get("event_node_count") or len(item.get("event_nodes") or []))
            except Exception:
                event_count = int(result.get("event_node_count") or 0)
            try:
                event_coverage = float(result.get("event_coverage_ratio") or 0.0)
            except Exception:
                event_coverage = 0.0
            audio_anchor_count = int(result.get("audio_anchor_count") or 0)
            audio_anchor_hits = int(result.get("audio_anchor_hit_count") or 0)
            progress_signal_count = int(result.get("static_scene_progress_signal_count") or 0)
            audio_anchor_ratio = audio_anchor_hits / max(audio_anchor_count, 1)
            if event_count >= 20 and event_coverage >= 0.88 and progress_signal_count >= 2:
                return True
            if event_count >= 20 and event_coverage >= 0.82 and audio_anchor_count >= 3 and audio_anchor_ratio >= 0.5:
                return True
            if event_count >= 8 and event_coverage >= 0.82 and progress_signal_count >= 2:
                return True
            if audio_anchor_count >= 6 and audio_anchor_hits >= max(2, int(math.ceil(audio_anchor_count * 0.30))) and progress_signal_count >= 2:
                return True
            audio_text = str(item.get("audio_text") or "")
            dialogue_marker_count = len(re.findall(r"\[[^\]\n]{1,18}\]|[“”\"']", str(text or "")))
            if len(audio_text) >= 500 and dialogue_marker_count >= 8 and timeline_count >= 12 and progress_signal_count >= 4:
                return True
            if timeline_count >= 12 and dialogue_marker_count >= 8 and progress_signal_count >= 8:
                return True
            return False

        def validate_video_copywriting_clip_result_text(self, text, item=None, clip_index=None, allow_local=False):
            text = self.clean_video_copywriting_ai_text(text)
            result = {
                "ok": False,
                "reason": "",
                "timeline_line_count": 0,
                "minimum_timeline_line_count": 0,
                "out_of_range_count": 0,
                "time_regression_count": 0,
                "generic_summary": False,
                "event_node_count": 0,
                "event_coverage_ratio": 0.0,
                "visual_duplicate_ratio": 0.0,
                "identity_conflict": "",
                "audio_anchor_count": 0,
                "audio_anchor_hit_count": 0,
                "audio_dialogue_overlap_warning": False,
                "visual_duplicate_warning": False,
                "rolling_credit_noise_warning": False,
                "tail_static_scene_warning": False,
                "low_variation_scene_warning": False,
                "low_variation_acceptance_channel": "",
                "visual_progress_usable_ratio": 0.0,
                "visual_progress_distinct_count": 0,
                "shot_progress_usable_ratio": 0.0,
                "shot_progress_distinct_count": 0,
                "speech_progress_usable_ratio": 0.0,
                "speech_progress_distinct_count": 0,
                "timeline_sparse_warning": False,
                "static_scene_progress_signal_count": 0,
            }
            if not text:
                result["reason"] = "empty"
                return result
            if clip_index is None:
                clip_index = int((item or {}).get("index", 0) or 0)
            try:
                clip_index = int(clip_index or 0)
            except (TypeError, ValueError):
                clip_index = 0
            other_marker = re.search(r"<<<\s*(?:END[_\s-]*)?CLIP\s*[:：#-]?\s*(\d+)\s*>>>", text, flags=re.IGNORECASE)
            if other_marker and clip_index and int(other_marker.group(1)) != clip_index:
                result["reason"] = "cross_clip_marker"
                return result
            generic_patterns = (
                "根据提供",
                "以下是",
                "下面是",
                "总体来看",
                "这一段主要",
                "本片段主要",
                "无法确定具体",
                "无法从画面",
                "我会",
                "好的",
            )
            compact = re.sub(r"\s+", "", text)
            unreadable_patterns = (
                "无法读取视频",
                "无法读取视频内容",
                "无法读取视频证据",
                "无法确认画面",
                "无法确认对白",
                "无法确认",
                "当前环境未提供",
                "未提供可解析的视频",
                "未提供可访问视频",
                "不能可靠识别",
                "无可确认对白",
                "无可确认",
            )
            if any(pattern in compact[:260] for pattern in unreadable_patterns):
                result["reason"] = "video_unreadable_or_unconfirmed"
                return result
            if self.has_video_copywriting_rolling_credit_noise(text):
                result["rolling_credit_noise_warning"] = True
            result["generic_summary"] = any(pattern in compact[:120] for pattern in generic_patterns)
            parsed_ranges = []
            parsed_shots = []
            parsed_visuals = []
            parsed_voices = []
            for raw_line in text.splitlines():
                parsed = self.parse_video_copywriting_timeline_line(raw_line)
                if not parsed:
                    continue
                start_seconds = self.parse_video_copywriting_srt_time(parsed.get("start"))
                end_seconds = self.parse_video_copywriting_srt_time(parsed.get("end"))
                if end_seconds < start_seconds:
                    end_seconds = start_seconds
                parsed_ranges.append((start_seconds, end_seconds))
                parsed_shots.append(str(parsed.get("shot") or "").strip())
                parsed_visuals.append(str(parsed.get("visual") or "").strip())
                parsed_voices.append(str(parsed.get("voice") or "").strip())
            result["timeline_line_count"] = len(parsed_ranges)
            if not parsed_ranges:
                result["reason"] = "missing_timeline_lines"
                return result
            if result["generic_summary"] and len(parsed_ranges) < 2 and not allow_local:
                result["reason"] = "generic_summary"
                return result
            if item:
                clip_start, clip_end = self.get_video_copywriting_clip_bounds_from_item(item)
                clip_span = max(clip_end - clip_start, 1.0)
                margin = max(3.0, min(10.0, clip_span * 0.22))
                out_of_range = 0
                previous_start = None
                regressions = 0
                for start_seconds, end_seconds in parsed_ranges:
                    if end_seconds < clip_start - margin or start_seconds > clip_end + margin:
                        out_of_range += 1
                    if previous_start is not None and start_seconds + 0.35 < previous_start:
                        regressions += 1
                    previous_start = start_seconds
                result["out_of_range_count"] = out_of_range
                result["time_regression_count"] = regressions
                if out_of_range >= len(parsed_ranges):
                    result["reason"] = "all_timestamps_out_of_clip"
                    return result
                if len(parsed_ranges) >= 3 and out_of_range / max(len(parsed_ranges), 1) > 0.45:
                    result["reason"] = "too_many_timestamps_out_of_clip"
                    return result
                if regressions > max(1, len(parsed_ranges) // 5):
                    result["reason"] = "time_order_regression"
                    return result
                minimum_lines = self.get_video_copywriting_min_timeline_lines_for_result(item, clip_span)
                result["minimum_timeline_line_count"] = minimum_lines
                timeline_sparse = bool(minimum_lines and len(parsed_ranges) < minimum_lines)
                identity_conflict = self.find_video_copywriting_identity_context_conflict(text, item=item)
                if identity_conflict:
                    result["identity_conflict"] = identity_conflict
                    result["reason"] = "identity_context_conflict"
                    return result
                if not allow_local:
                    audio_overlap_missing = False
                    audio_text = str((item or {}).get("audio_text") or "").strip()
                    if audio_text:
                        audio_anchors = []
                        for raw_anchor in re.split(r"[\r\n。！？!?；;]+", audio_text):
                            raw_anchor = str(raw_anchor or "").strip()
                            if not raw_anchor:
                                continue
                            if re.match(r"^\s*\[\s*(?:原声段|ASR|音频|audio)\b", raw_anchor, flags=re.IGNORECASE):
                                continue
                            if is_video_copywriting_noisy_asr_line(raw_anchor):
                                continue
                            anchor = re.sub(r"^\s*\[[^\]]+\]\s*", "", raw_anchor)
                            anchor = re.sub(r"^\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)\s*\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*", "", anchor)
                            anchor = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", anchor)
                            if len(anchor) >= 4 and not re.fullmatch(r"(?:\d+|原声段\d*)", anchor, flags=re.IGNORECASE):
                                audio_anchors.append(anchor[:18])
                            if len(audio_anchors) >= 24:
                                break
                        if len(audio_anchors) >= 3:
                            text_compact = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", text)
                            hits = 0
                            for anchor in audio_anchors:
                                chunk_hit = anchor in text_compact
                                if not chunk_hit:
                                    chunk_size = 5 if len(anchor) >= 8 else 4
                                    for offset in range(0, max(len(anchor) - chunk_size + 1, 1), 2):
                                        chunk = anchor[offset:offset + chunk_size]
                                        if chunk and chunk in text_compact:
                                            chunk_hit = True
                                            break
                                if chunk_hit:
                                    hits += 1
                            min_hits = 2 if len(audio_anchors) >= 8 else 1
                            result["audio_anchor_count"] = len(audio_anchors)
                            result["audio_anchor_hit_count"] = hits
                            if hits < min_hits:
                                audio_overlap_missing = True
                    event_nodes = [node for node in list((item or {}).get("event_nodes") or []) if isinstance(node, dict)]
                    result["event_node_count"] = len(event_nodes)
                    event_coverage_ok = False
                    if event_nodes:
                        covered_nodes = 0
                        for node in event_nodes:
                            try:
                                node_start = float(node.get("start", 0.0) or 0.0)
                                node_end = float(node.get("end", node_start) or node_start)
                            except (TypeError, ValueError):
                                continue
                            if any(min(end_seconds, node_end) - max(start_seconds, node_start) >= 0.18 for start_seconds, end_seconds in parsed_ranges):
                                covered_nodes += 1
                        coverage = covered_nodes / max(len(event_nodes), 1)
                        result["event_coverage_ratio"] = round(coverage, 3)
                        min_coverage = 0.58 if len(event_nodes) >= 30 else 0.48
                        event_coverage_ok = coverage >= min_coverage
                        if coverage < min_coverage and len(parsed_ranges) < max(6, int(len(event_nodes) * 0.22)):
                            result["reason"] = "low_event_node_coverage"
                            return result
                    normalized_visuals = [
                        self.normalize_video_copywriting_organizer_similarity_text(visual)
                        for visual in parsed_visuals
                        if self.normalize_video_copywriting_organizer_similarity_text(visual)
                    ]
                    if len(normalized_visuals) >= 8:
                        duplicate_hits = 0
                        for current_index, current in enumerate(normalized_visuals):
                            window = normalized_visuals[max(0, current_index - 6):current_index]
                            if any(current == previous or self.video_copywriting_text_similarity(current, previous) >= 0.92 for previous in window):
                                duplicate_hits += 1
                        duplicate_ratio = duplicate_hits / max(len(normalized_visuals), 1)
                        result["visual_duplicate_ratio"] = round(duplicate_ratio, 3)
                        if duplicate_ratio > 0.42:
                            progress_signal_count = self.count_video_copywriting_static_scene_progress_signals(
                                text,
                                parsed_visuals,
                                item=item,
                            )
                            result["static_scene_progress_signal_count"] = progress_signal_count
                            timeline_dense_ok = len(parsed_ranges) >= max(8, int(result.get("minimum_timeline_line_count") or 0))
                            audio_anchor_ok = bool(result.get("audio_anchor_hit_count", 0) >= max(1, min(2, result.get("audio_anchor_count", 0))))
                            strong_story_evidence_ok = (
                                event_coverage_ok
                                and float(result.get("event_coverage_ratio") or 0.0) >= 0.88
                                and timeline_dense_ok
                                and not result.get("out_of_range_count")
                                and not result.get("time_regression_count")
                                and progress_signal_count >= 2
                            )
                            strong_audio_evidence_ok = (
                                int(result.get("audio_anchor_count") or 0) >= 6
                                and int(result.get("audio_anchor_hit_count") or 0) >= max(
                                    3,
                                    int(math.ceil(int(result.get("audio_anchor_count") or 0) * 0.45)),
                                )
                                and progress_signal_count >= 2
                            )
                            tail_static_scene_ok = self.is_video_copywriting_tail_static_story_bucket_result(
                                text,
                                parsed_visuals,
                                item=item,
                                result=result,
                            )
                            low_variation_scene_ok = self.is_video_copywriting_low_variation_story_bucket_result_acceptable(
                                text,
                                parsed_visuals,
                                parsed_shots=parsed_shots,
                                parsed_voices=parsed_voices,
                                item=item,
                                result=result,
                            )
                            static_scene_progress_ok = (
                                strong_story_evidence_ok
                                or strong_audio_evidence_ok
                                or tail_static_scene_ok
                                or low_variation_scene_ok
                                or (timeline_dense_ok and progress_signal_count >= 4)
                                or progress_signal_count >= 8
                            )
                            if not static_scene_progress_ok:
                                result["reason"] = "repeated_visual_content"
                                return result
                            if tail_static_scene_ok:
                                result["tail_static_scene_warning"] = True
                            if low_variation_scene_ok:
                                result["low_variation_scene_warning"] = True
                            result["visual_duplicate_warning"] = True
                    if audio_overlap_missing:
                        timeline_coverage_ok = len(parsed_ranges) >= max(5, int(result.get("minimum_timeline_line_count") or 0))
                        if not event_coverage_ok and not timeline_coverage_ok:
                            result["reason"] = "missing_audio_dialogue_overlap"
                            return result
                        result["audio_dialogue_overlap_warning"] = True
                    if timeline_sparse:
                        progress_signal_count = result.get("static_scene_progress_signal_count") or self.count_video_copywriting_static_scene_progress_signals(
                            text,
                            parsed_visuals,
                            item=item,
                        )
                        result["static_scene_progress_signal_count"] = progress_signal_count
                        if not self.is_video_copywriting_sparse_story_bucket_result_acceptable(
                            text,
                            item=item,
                            result=result,
                        ):
                            result["reason"] = "timeline_too_sparse_for_story_bucket"
                            return result
                        result["timeline_sparse_warning"] = True
            result["ok"] = True
            result["reason"] = "ok"
            return result

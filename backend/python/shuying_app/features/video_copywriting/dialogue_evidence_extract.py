# -*- coding: utf-8 -*-
"""Video copywriting dialogue evidence extraction and prompt formatting."""

from __future__ import annotations

import re
from pathlib import Path

from shuying_app.features.video_copywriting.dialogue_role_filters import (
    is_video_copywriting_functional_dialogue_role,
)

_deps = {}


def configure_video_copywriting_dialogue_evidence_extract_dependencies(**deps):
    _deps.update(deps)

class VideoCopywritingDialogueEvidenceExtractMixin:
    def truncate_inline_text(self, text, limit=120):
        value = re.sub(r"\s+", " ", str(text or "")).strip()
        limit = max(int(limit or 0), 0)
        if limit and len(value) > limit:
            return value[:limit].rstrip() + "..."
        return value

    def parse_video_copywriting_dialogue_time_seconds(self, value):
        text = str(value or "").strip()
        if not text:
            return None
        match = re.search(
            r"(?:(?P<hour>\d{1,2}):)?(?P<minute>\d{1,2}):(?P<second>\d{1,2})(?:\.(?P<milli>\d{1,3}))?",
            text,
        )
        if not match:
            return None
        try:
            hour = int(match.group("hour") or 0)
            minute = int(match.group("minute") or 0)
            second = int(match.group("second") or 0)
            milli = int((match.group("milli") or "0").ljust(3, "0")[:3])
            return hour * 3600.0 + minute * 60.0 + second + milli / 1000.0
        except Exception:
            return None

    def extract_video_copywriting_dialogue_evidence(self, recognized_text, max_items=220):
        evidence = []
        seen = set()
        dialogue_speaker_memory = {}
        recent_scene_speaker = ""
        recent_scene_reason = ""
        plea_pattern = re.compile(r"(?:求饶|求情|恳求|机会|给次机会|再给我一次机会|我马上改|做得不好|愿意改)")
        standalone_dialogue_pattern = re.compile(
            r"(?:[？?!！]|^(?:你|我|他|她|咱|我们|你们|他们|但|等一下|放心|不好意思|当然|希望|为什么|怎么|不是|不如|就是|能问|请问)|(?:吗|呢|啊|吧|啦|呀|嘛)$)"
        )
        visual_description_pattern = re.compile(
            r"(?:镜头|画面|近景|特写|背景|客厅|夜店|办公室|车内|门口|桌|沙发|行李箱|手机|穿|身穿|站|坐|走|进入|转身|抬头|低头|看向|盯着|拿起|放下|打开|拉开|出现|切回|切到)"
        )
        for raw_line in str(recognized_text or "").splitlines():
            parsed = self.parse_video_copywriting_timeline_line(raw_line)
            if not parsed:
                continue
            dialogues = self.split_video_copywriting_evidence_dialogues(parsed.get("voice", ""))
            if not dialogues:
                fallback_source = str(parsed.get("narrative", "") or parsed.get("visual", "") or "")
                has_explicit_dialogue_signal = bool(
                    re.search(
                        r"(?:可用原声|可用对白|原声对白|对白证据|台词|对白|说话人/身份|说话人)\s*[:：]|\[[^\]\n]{1,20}\]",
                        fallback_source,
                    )
                )
                if not has_explicit_dialogue_signal:
                    continue
                candidate = self.normalize_video_copywriting_evidence_dialogue_text(
                    fallback_source
                )
                candidate_norm = self.normalize_video_copywriting_dialogue_match_text(candidate)
                if (
                    candidate
                    and 2 <= len(candidate_norm) <= 60
                    and not self.is_video_copywriting_non_quotable_dialogue_text(candidate)
                ):
                    context_seed = "；".join(
                        part
                        for part in (
                            parsed.get("visual", ""),
                            parsed.get("narrative", ""),
                            str(recognized_text or "")[:1600],
                        )
                        if str(part or "").strip()
                    )
                    hard_speaker, _hard_reason = self.infer_video_copywriting_hard_dialogue_speaker(
                        candidate,
                        context_seed,
                    )
                    looks_like_dialogue = standalone_dialogue_pattern.search(candidate) and not visual_description_pattern.search(candidate)
                    if hard_speaker or looks_like_dialogue:
                        dialogues = [candidate]
            for dialogue in dialogues:
                inline_speaker, dialogue = self.split_video_copywriting_inline_dialogue_role(
                    dialogue,
                    reference_text=recognized_text,
                )
                normalized = self.normalize_video_copywriting_dialogue_match_text(dialogue)
                if not normalized:
                    continue
                if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable") and not self.is_video_copywriting_writing_dialogue_line_usable(dialogue):
                    continue
                speaker, reason = self.infer_video_copywriting_speaker_hint(
                    parsed.get("visual", ""),
                    dialogue,
                    parsed.get("narrative", ""),
                    "；".join(part for part in (parsed.get("voice", ""), parsed.get("speaker_field", "")) if part),
                )
                addressed = self.extract_video_copywriting_addressed_role(dialogue)
                context_text = "；".join(
                    part
                    for part in (
                        parsed.get("visual", ""),
                        parsed.get("narrative", ""),
                        parsed.get("voice", ""),
                        parsed.get("speaker_field", ""),
                    )
                    if str(part or "").strip()
                )
                if inline_speaker and not self.is_video_copywriting_invalid_dialogue_role(inline_speaker):
                    speaker = self.normalize_video_copywriting_role_alias(
                        inline_speaker,
                        context_text,
                        recognized_text,
                    )
                    reason = "对白字段已标注说话人"
                elif speaker and speaker != "未确认":
                    speaker = self.normalize_video_copywriting_role_alias(
                        speaker,
                        context_text,
                        recognized_text,
                    )
                role_invalid = False
                if speaker and speaker != "未确认" and hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                    try:
                        role_invalid = bool(self.is_video_copywriting_invalid_dialogue_role(speaker))
                    except Exception:
                        role_invalid = False
                if speaker and speaker != "未确认" and (
                    is_video_copywriting_functional_dialogue_role(speaker) or role_invalid
                ):
                    speaker = "未确认"
                    reason = "功能身份说话人不稳定，原声候选降级为未确认"
                if speaker == "未确认":
                    remembered = dialogue_speaker_memory.get(normalized)
                    if remembered:
                        speaker, reason = remembered[0], f"连续重复对白沿用上一条说话人：{remembered[1]}"
                    elif recent_scene_speaker and plea_pattern.search(context_text):
                        speaker, reason = recent_scene_speaker, f"同一求饶/辩解动作延续，沿用上一条稳定说话人：{recent_scene_reason}"
                    else:
                        hard_speaker, hard_reason = self.infer_video_copywriting_hard_dialogue_speaker(
                            dialogue,
                            context_text + "\n" + str(recognized_text or "")[:1600],
                            declared_speaker=speaker,
                        )
                        if hard_speaker and not self.is_video_copywriting_invalid_dialogue_role(hard_speaker):
                            speaker = self.normalize_video_copywriting_role_alias(
                                hard_speaker,
                                context_text,
                                recognized_text,
                            )
                            reason = hard_reason or "根据台词和上下文推断说话人"
                role_invalid = False
                if speaker and speaker != "未确认" and hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                    try:
                        role_invalid = bool(self.is_video_copywriting_invalid_dialogue_role(speaker))
                    except Exception:
                        role_invalid = False
                if speaker and speaker != "未确认" and (
                    is_video_copywriting_functional_dialogue_role(speaker) or role_invalid
                ):
                    speaker = "未确认"
                    reason = "功能身份说话人不稳定，原声候选降级为未确认"
                candidate_item = {
                    "start": parsed.get("start", ""),
                    "end": parsed.get("end", ""),
                    "dialogue": dialogue,
                    "speaker": speaker or "未确认",
                    "speaker_reason": reason,
                    "addressed": addressed,
                    "visual": parsed.get("visual", ""),
                    "narrative": parsed.get("narrative", ""),
                    "confidence": parsed.get("confidence", ""),
                    "norm": normalized,
                }
                quote_score, quote_reasons = self.score_video_copywriting_quoteable_dialogue_item(
                    candidate_item,
                    speaker=speaker,
                    dialogue=dialogue,
                )
                if not self.is_video_copywriting_quoteable_dialogue_item(
                    candidate_item,
                    speaker=speaker,
                    dialogue=dialogue,
                ):
                    continue
                key = (parsed.get("start"), parsed.get("end"), normalized, speaker)
                if key in seen:
                    continue
                seen.add(key)
                if speaker and speaker != "未确认":
                    dialogue_speaker_memory[normalized] = (speaker, reason)
                    if plea_pattern.search(context_text):
                        recent_scene_speaker = speaker
                        recent_scene_reason = reason
                candidate_item["quote_score"] = quote_score
                candidate_item["quote_reasons"] = quote_reasons
                evidence.append(candidate_item)
                if len(evidence) >= max_items:
                    return evidence
        return evidence

    def get_video_copywriting_dialogue_evidence(self, chat_context=None, scope_text=None, max_items=220):
        if scope_text is not None:
            return self.extract_video_copywriting_dialogue_evidence(scope_text, max_items=max_items)
        chat_context = chat_context if isinstance(chat_context, dict) else {}
        cached = chat_context.get("dialogue_evidence")
        cached_source = str(chat_context.get("dialogue_evidence_source") or "")
        if isinstance(cached, list) and cached and cached_source == "project_raw_final_timeline":
            return cached[:max_items]

        evidence_dir_value = (
            chat_context.get("project_evidence_path")
            or chat_context.get("project_manifest_path")
            or chat_context.get("project_manifest")
            or getattr(self, "video_copywriting_project_evidence_path", "")
            or ""
        )
        if hasattr(self, "resolve_video_copywriting_project_evidence_dir"):
            try:
                evidence_dir = self.resolve_video_copywriting_project_evidence_dir(evidence_dir_value)
            except Exception:
                evidence_dir = None
        else:
            evidence_dir = Path(evidence_dir_value) if evidence_dir_value else None
            if evidence_dir is not None and evidence_dir.is_file():
                evidence_dir = evidence_dir.parent
        project_sources = []
        for filename in ("raw_video_bucket_timeline.txt", "final_story_track_timeline.txt"):
            try:
                if not evidence_dir:
                    continue
                path = Path(evidence_dir) / filename
                if not path.exists():
                    continue
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            if text:
                project_sources.append(text)
        if project_sources:
            role_reference = str(chat_context.get("recognized_text") or "")
            role_reference_head = ""
            if "确认角色" in role_reference:
                role_reference_head = "\n".join(
                    line
                    for line in role_reference.splitlines()
                    if "确认角色" in str(line or "")
                )[:3000]
            project_text = "\n".join(part for part in (role_reference_head, "\n".join(project_sources)) if part)
            project_evidence = self.extract_video_copywriting_dialogue_evidence(project_text, max_items=max_items)
            if project_evidence:
                chat_context["dialogue_evidence"] = project_evidence
                chat_context["dialogue_evidence_source"] = "project_raw_final_timeline"
                return project_evidence

        if isinstance(cached, list) and cached:
            return cached[:max_items]

        recognized_text = chat_context.get("recognized_text") or self.video_copywriting_last_result.strip()
        evidence = self.extract_video_copywriting_dialogue_evidence(recognized_text, max_items=max_items)
        if evidence:
            chat_context["dialogue_evidence"] = evidence
            chat_context["dialogue_evidence_source"] = "recognized_text"
            return evidence

        for filename in ("writing_event_track_timeline.txt",):
            try:
                path = Path(evidence_dir) / filename
                if not path.exists():
                    continue
                fallback_text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            fallback_evidence = self.extract_video_copywriting_dialogue_evidence(fallback_text, max_items=max_items)
            if fallback_evidence:
                chat_context["dialogue_evidence"] = fallback_evidence
                chat_context["dialogue_evidence_source"] = "writing_event_timeline_fallback"
                return fallback_evidence
        return []

    def is_video_copywriting_dialogue_content_filter_risky_text(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        # Keep real quoted dialogue available for ratio-controlled writing. Safety
        # replacement is applied to AI narration, while true [角色名]台词 must stay
        # faithful to the evidence.
        return False

    def score_video_copywriting_quoteable_dialogue_item(self, item, speaker=None, dialogue=None):
        """Score whether one evidence line is safe to expose as quotable source dialogue."""
        item = item if isinstance(item, dict) else {}
        dialogue = str(dialogue if dialogue is not None else item.get("dialogue") or "").strip()
        speaker = str(speaker if speaker is not None else item.get("speaker") or "").strip()
        if not dialogue:
            return 0, ["empty"]
        body = re.sub(r"^\s*\[[^\]\n]{1,60}\]\s*", "", dialogue).strip()
        compact = re.sub(r"\s+", "", body)
        if not compact:
            return 0, ["empty_body"]
        reasons = []
        score = 100
        norm = str(item.get("norm") or "")
        if not norm and hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
            try:
                norm = self.normalize_video_copywriting_dialogue_match_text(body)
            except Exception:
                norm = re.sub(r"[^\w\u4e00-\u9fff]", "", compact).lower()
        norm_len = len(norm)
        chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", body))
        latin_chars = len(re.findall(r"[A-Za-z]", body))
        digit_chars = len(re.findall(r"\d", body))
        punctuation_count = len(re.findall(r"[，,。！？!?；;：:、]", body))
        comma_like_count = len(re.findall(r"[，,、]", body))
        speaker_action_pattern = (
            r"(?:伸手|抬手|举手|看着|盯着|望着|转头|低头|抬头|走|跑|坐|站|跪|躺|"
            r"神情|表情|眼神|紧张|焦急|冷静|愤怒|激动|哽咽|哭|笑|喊|吼|问|说|"
            r"回答|回应|解释|表白|整理|装备|拿|举|按|推|拉|抱|扶|正在|继续|低声|大声|轻声|突然|立刻)"
        )
        generic_speaker_pattern = (
            r"^(?:男人|女人|男子|女子|男警|女警|警察|警员|警官|卧底|打手|手下|小弟|"
            r"联络人|指挥官|主持人|记者|医生|护士|律师|学生|嫌疑人|服务员|司机|路人)$"
        )
        addressed_title_speaker_pattern = (
            r"^(?:[^，,。；;：:\s]{1,8}(?:先生|太太|小姐|老板|大哥|大嫂|哥|姐)|"
            r"施暴者|兄弟俩|两兄弟|一群人|众人|围观者)$"
        )

        if not speaker or speaker == "未确认" or is_video_copywriting_functional_dialogue_role(speaker):
            score -= 55
            reasons.append("unstable_speaker")
        if speaker and re.search(speaker_action_pattern, speaker):
            score -= 70
            reasons.append("speaker_has_action")
        if speaker and re.fullmatch(generic_speaker_pattern, speaker):
            score -= 34
            reasons.append("generic_speaker")
        if speaker and re.fullmatch(addressed_title_speaker_pattern, speaker):
            score -= 56
            reasons.append("addressed_title_speaker")
        if speaker.endswith("地") or speaker.endswith("着"):
            score -= 50
            reasons.append("speaker_fragment")
        if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
            try:
                if speaker and self.is_video_copywriting_invalid_dialogue_role(speaker):
                    score -= 55
                    reasons.append("invalid_speaker")
            except Exception:
                pass
        if self.is_video_copywriting_non_quotable_dialogue_text(body):
            score -= 90
            reasons.append("non_quotable_text")
        if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable"):
            try:
                if not self.is_video_copywriting_writing_dialogue_line_usable(body):
                    score -= 70
                    reasons.append("line_unusable")
            except Exception:
                pass
        if norm_len < 4:
            score -= 38
            reasons.append("too_short")
        elif norm_len <= 7:
            score -= 12
            reasons.append("short")
        if norm_len > 92:
            score -= 76
            reasons.append("overlong_asr_blob")
        elif norm_len > 70 and punctuation_count >= 4:
            score -= 58
            reasons.append("overlong_asr_blob")
        elif norm_len > 110:
            score -= 18
            reasons.append("too_long")
        if "..." in body or "…" in body:
            score -= 62
            reasons.append("incomplete_marker")
        if re.search(
            r"(?:看上了看|赶球|正党上人|才书天王|稍哥|卖搞定|卖延|办下整个|"
            r"这个这一根|做的不好活|一意要杀|你以为你坏了|造谣一个地方如|"
            r"为了上保种品|gststup|比赛开始.*比赛开始|"
            r"泄露什么粉笔|什么粉笔|梁回|见得光头|抓地桑|家访守候|"
            r"干什么什么|别小子行啊|卖卖伙计|不能再留在正卿|"
            r"警察清了他的底盘|大概警察清了他的底盘|"
            r"我打断他的(?:[，,。！？!?]|$)|别说话[，,、]?我打断他的)",
            body,
            flags=re.IGNORECASE,
        ):
            score -= 82
            reasons.append("asr_misrecognition")
        if norm_len >= 24 and comma_like_count >= 3 and re.search(r"[，,、](?:我|你|他|她|我们|你们|他们|咱)", body):
            score -= 72
            reasons.append("overmerged_asr_clause")
        if norm_len >= 18 and re.search(r"(?:你告诉我他是谁[，,、]我求你留下来|你答应过[，,、]我找份正经工作)", body):
            score -= 72
            reasons.append("overmerged_asr_clause")
        if re.search(r"(?:不对[，,、]?不好意思|这个[，,、]?这一|所以才被[^。！？!?]{1,18}[。！？!?]所以)", body):
            score -= 38
            reasons.append("asr_self_correction")
        if norm_len >= 28 and comma_like_count >= 3 and punctuation_count <= comma_like_count + 1:
            score -= 24
            reasons.append("run_on_asr_fragment")
        if norm_len >= 22 and chinese_chars >= 18 and not re.search(r"(?:我|你|咱|我们|你们|他们|他|她|吗|呢|吧|啊|呀|为什么|怎么|不要|别|给我|告诉|听我说)", body):
            score -= 20
            reasons.append("weak_dialogue_signal")
        if chinese_chars < 3:
            score -= 48
            reasons.append("too_few_chinese")
        if latin_chars >= 4 and (chinese_chars < 8 or latin_chars >= chinese_chars):
            score -= 65
            reasons.append("mixed_latin_asr")
        elif latin_chars >= 8:
            score -= 24
            reasons.append("latin_noise")
        if digit_chars >= 5 and chinese_chars < 8:
            score -= 22
            reasons.append("number_noise")
        if re.search(r"(?:ASR|OCR|字幕|识别|听不清|听辨|无明显|无明确|环境音|背景音|音乐|音效|枪声|脚步声|播报声|新闻播报)", body, flags=re.IGNORECASE):
            score -= 70
            reasons.append("metadata_or_noise")
        if re.search(
            r"(?:镜头|画面|特写|背景|场面|转场|切到|切回|站着|坐着|走进|走出|看向|盯着|低头|抬头|"
            r"伸手|拿起|放下|打开|关上|摔倒|冲进|离开|出现|继续|正在|表情|眼神|动作|手里|身穿)",
            body,
        ):
            if not re.search(r"(?:我|你|咱|我们|你们|他们|为什么|怎么|不要|别|给我|告诉|听我说|等一下|不准|马上|可以|行不行|是不是|吗|呢|吧|啊|呀)", body):
                score -= 58
                reasons.append("visual_description")
            else:
                score -= 14
                reasons.append("dialogue_with_action_noise")
        if re.search(r"[。！？!?].{0,18}\[[^\]\n]{1,60}\]", dialogue):
            score -= 80
            reasons.append("stitched_speakers")
        if re.search(r"[\u4e00-\u9fff]{1,6}[:：][\u4e00-\u9fff]{1,6}[:：]", body):
            score -= 55
            reasons.append("role_label_leak")
        if punctuation_count >= 5 and norm_len <= 28:
            score -= 12
            reasons.append("fragmented")
        if re.search(r"(.{1,4})\1{3,}", compact):
            score -= 26
            reasons.append("repeated_noise")
        confidence_text = str(item.get("confidence") or "")
        confidence_match = re.search(r"(?:置信度|confidence|conf)\s*[:：=]?\s*(0?\.\d+|\d{1,3}(?:\.\d+)?)", confidence_text, flags=re.IGNORECASE)
        if confidence_match:
            try:
                confidence = float(confidence_match.group(1))
                if confidence > 1:
                    confidence = confidence / 100.0
                if confidence < 0.45:
                    score -= 55
                    reasons.append("low_confidence")
                elif confidence < 0.62:
                    score -= 18
                    reasons.append("medium_confidence")
                elif confidence >= 0.82:
                    score += 8
            except Exception:
                pass
        if re.search(r"(?:\?|？|!|！|吗|呢|吧|啊|呀|嘛|别|不准|为什么|怎么|给我|告诉|听我说|等一下|谢谢|对不起|马上)", body):
            score += 8
        if re.search(r"(?:我|你|咱|我们|你们|他们|他|她)", body) and chinese_chars >= 6:
            score += 6
        if speaker and speaker != "未确认" and not is_video_copywriting_functional_dialogue_role(speaker):
            score += 10
        return max(0, min(120, score)), reasons

    def is_video_copywriting_quoteable_dialogue_item(self, item, speaker=None, dialogue=None):
        score, reasons = self.score_video_copywriting_quoteable_dialogue_item(
            item,
            speaker=speaker,
            dialogue=dialogue,
        )
        return score >= 68 and not any(
            reason in {
                "empty",
                "empty_body",
                "non_quotable_text",
                "line_unusable",
                "unstable_speaker",
                "invalid_speaker",
                "speaker_has_action",
                "speaker_fragment",
                "addressed_title_speaker",
                "incomplete_marker",
                "mixed_latin_asr",
                "metadata_or_noise",
                "visual_description",
                "stitched_speakers",
                "overlong_asr_blob",
                "too_few_chinese",
                "asr_misrecognition",
                "asr_self_correction",
                "overmerged_asr_clause",
            }
            for reason in reasons
        )

    def get_video_copywriting_dialogue_group_start_seconds(self, group):
        values = []
        for item in group or []:
            if not isinstance(item, dict):
                continue
            value = item.get("_start_seconds")
            if value is None:
                value = self.parse_video_copywriting_dialogue_time_seconds(item.get("start"))
            if value is not None:
                values.append(float(value))
        return min(values) if values else None

    def get_video_copywriting_dialogue_group_end_seconds(self, group):
        values = []
        for item in group or []:
            if not isinstance(item, dict):
                continue
            value = item.get("_end_seconds")
            if value is None:
                value = self.parse_video_copywriting_dialogue_time_seconds(item.get("end"))
            if value is None:
                value = item.get("_start_seconds")
            if value is not None:
                values.append(float(value))
        return max(values) if values else self.get_video_copywriting_dialogue_group_start_seconds(group)

    def get_video_copywriting_dialogue_group_chars(self, group):
        return sum(
            len(re.sub(r"\s+", "", str(item.get("dialogue") or "")))
            for item in (group or [])
            if isinstance(item, dict)
        )

    def dedupe_video_copywriting_dialogue_group_items(self, group):
        """Keep one line when ASR exposes both a prefix quote and its longer continuation."""
        result = []
        for item in group or []:
            if not isinstance(item, dict):
                continue
            norm = str(item.get("_dialogue_norm") or item.get("norm") or "")
            if not norm and hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                try:
                    norm = self.normalize_video_copywriting_dialogue_match_text(item.get("dialogue") or "")
                except Exception:
                    norm = re.sub(r"[^\w\u4e00-\u9fff]", "", str(item.get("dialogue") or "")).lower()
            speaker = str(item.get("speaker") or "").strip()
            replaced = False
            skip = False
            for index, existing in enumerate(result):
                existing_norm = str(existing.get("_dialogue_norm") or existing.get("norm") or "")
                if not existing_norm and hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                    try:
                        existing_norm = self.normalize_video_copywriting_dialogue_match_text(existing.get("dialogue") or "")
                    except Exception:
                        existing_norm = re.sub(r"[^\w\u4e00-\u9fff]", "", str(existing.get("dialogue") or "")).lower()
                existing_speaker = str(existing.get("speaker") or "").strip()
                if not norm or not existing_norm:
                    continue
                if speaker and existing_speaker and speaker != existing_speaker:
                    continue
                if norm == existing_norm:
                    skip = True
                    break
                if len(norm) >= len(existing_norm) + 5 and existing_norm in norm:
                    result[index] = item
                    replaced = True
                    break
                if len(existing_norm) >= len(norm) + 5 and norm in existing_norm:
                    skip = True
                    break
            if not skip and not replaced:
                result.append(item)
        return result

    def build_video_copywriting_dialogue_group_signature(self, group):
        text = "".join(
            str(item.get("speaker") or "") + str(item.get("dialogue") or "")
            for item in (group or [])
            if isinstance(item, dict)
        )
        if hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
            try:
                text = self.normalize_video_copywriting_dialogue_match_text(text)
            except Exception:
                text = re.sub(r"[^\w\u4e00-\u9fff]", "", text).lower()
        else:
            text = re.sub(r"[^\w\u4e00-\u9fff]", "", text).lower()
        return text[:420]

    def get_video_copywriting_dialogue_group_similarity(self, group_a, group_b):
        sig_a = self.build_video_copywriting_dialogue_group_signature(group_a)
        sig_b = self.build_video_copywriting_dialogue_group_signature(group_b)
        if not sig_a or not sig_b:
            return 0.0
        short, long = (sig_a, sig_b) if len(sig_a) <= len(sig_b) else (sig_b, sig_a)
        if len(short) >= 8 and short in long:
            return min(1.0, 0.55 + len(short) / max(len(long), 1) * 0.45)
        gram_size = 3 if min(len(sig_a), len(sig_b)) >= 12 else 2
        grams_a = {sig_a[index:index + gram_size] for index in range(0, max(len(sig_a) - gram_size + 1, 1))}
        grams_b = {sig_b[index:index + gram_size] for index in range(0, max(len(sig_b) - gram_size + 1, 1))}
        if not grams_a or not grams_b:
            return 0.0
        return len(grams_a & grams_b) / max(len(grams_a | grams_b), 1)

    def classify_video_copywriting_dialogue_event_function(self, group):
        joined = "；".join(
            str(item.get("dialogue") or "") + " " + str(item.get("visual") or "") + " " + str(item.get("narrative") or "")
            for item in (group or [])
            if isinstance(item, dict)
        )
        if re.search(r"(?:求情|求饶|机会|放过|原谅|帮我|救救)", joined):
            return "求情/逼迫"
        if re.search(r"(?:证据|真相|承认|坦白|摊牌|告诉我|为什么|凭什么)", joined):
            return "真相/摊牌"
        if re.search(r"(?:不准|必须|马上|现在|放下|撤回|命令|别动|听着)", joined):
            return "命令/反击"
        if re.search(r"(?:爸|父亲|妈|母亲|老婆|妻子|儿子|女儿|兄弟|家人)", joined):
            return "亲情/动机"
        if re.search(r"(?:钱|交易|生意|法律|规矩|悬赏|合同|条件|答应)", joined):
            return "利益/规则"
        if re.search(r"(?:质问|争执|吵|对峙|冲突|反问)", joined):
            return "争执/对峙"
        return "剧情转折"

    def label_video_copywriting_dialogue_event_stage(self, start_seconds, first_seconds=None, last_seconds=None):
        if start_seconds is None or first_seconds is None or last_seconds is None or last_seconds <= first_seconds:
            return "时间线节点", None
        percent = (float(start_seconds) - float(first_seconds)) / max(float(last_seconds) - float(first_seconds), 1.0)
        percent = max(0.0, min(1.0, percent))
        if percent < 0.12:
            label = "开头/建置"
        elif percent < 0.35:
            label = "蓄力/铺垫"
        elif percent < 0.58:
            label = "中段升级"
        elif percent < 0.82:
            label = "高潮对峙"
        else:
            label = "收束/终局"
        return label, round(percent * 100.0, 1)

    def score_video_copywriting_dialogue_group_for_prompt(self, group):
        joined = "".join(
            str(item.get("dialogue") or "") + str(item.get("visual") or "") + str(item.get("narrative") or "")
            for item in (group or [])
            if isinstance(item, dict)
        )
        speakers = {
            str(item.get("speaker") or "").strip()
            for item in (group or [])
            if isinstance(item, dict) and str(item.get("speaker") or "").strip()
        }
        char_count = self.get_video_copywriting_dialogue_group_chars(group)
        quality_score = sum(float(item.get("_quote_score") or 0) for item in (group or [])) / max(len(group or []), 1)
        score = len(group or []) * 9.0 + min(char_count, 520) / 4.5 + len(speakers) * 3.0 + quality_score / 3.5
        if re.search(r"(?:证据|真相|承认|坦白|摊牌|为什么|凭什么|不准|必须|放下|撤回|机会|求情|求饶|发誓|答应|选择)", joined):
            score += 54.0
        if re.search(r"(?:父亲|母亲|老婆|妻子|儿子|女儿|兄弟|家人|相信|背叛)", joined):
            score += 28.0
        if re.search(r"(?:钱|交易|法律|规矩|悬赏|条件|合同|生意)", joined):
            score += 20.0
        if re.search(r"(?:记者|采访|发布会|新闻|主持|字幕|广告|捐款|签名|电话进来|背景播报)", joined):
            score -= 22.0
        if re.search(r"(?:荷尔蒙|排卵|输卵管|怀孕|药物|几率|感谢信|耳闻|不知道是不是真的|记者都有记录)", joined):
            score -= 48.0
        if re.search(r"(?:专家|主持人|记者|爆料人|员工|路人)", "".join(speakers)):
            score -= 18.0
        if any(re.search(r"(?:朋友|先生|小姐|太太)$", speaker) for speaker in speakers):
            score -= 4.0
        return score

    def select_video_copywriting_dialogue_groups_for_prompt(self, groups, max_groups=24, selection_budget=None):
        groups = [group for group in (groups or []) if group]
        if not groups:
            return []
        max_groups = max(3, int(max_groups or 24))
        budget = selection_budget if isinstance(selection_budget, dict) else {}
        if budget:
            try:
                min_chars = int(budget.get("min_chars", 0) or 0)
                max_chars_budget = int(budget.get("max_chars", 0) or 0)
                line_min = int(budget.get("line_min", 0) or 0)
                group_max = int(budget.get("group_max", 0) or 0)
                if min_chars or line_min or group_max:
                    group_chars = [
                        max(0, int(self.get_video_copywriting_dialogue_group_chars(group) or 0))
                        for group in groups
                    ]
                    group_lines = [
                        max(1, len(self.dedupe_video_copywriting_dialogue_group_items(group)))
                        for group in groups
                    ]
                    avg_chars = max(1.0, sum(group_chars) / max(len(group_chars), 1))
                    avg_lines = max(1.0, sum(group_lines) / max(len(group_lines), 1))
                    needed_char_budget = max(max_chars_budget, min_chars)
                    needed_by_chars = int((needed_char_budget * 1.2 + avg_chars - 1) / avg_chars) + 2 if needed_char_budget else 0
                    needed_by_lines = int((max(line_min, 0) * 1.1 + avg_lines - 1) / avg_lines) + 2 if line_min else 0
                    needed_by_budget = (group_max + 10) if group_max else 0
                    max_groups = min(
                        len(groups),
                        max(max_groups, needed_by_chars, needed_by_lines, needed_by_budget),
                        32,
                    )
            except Exception:
                pass
        if len(groups) <= max_groups:
            return sorted(groups, key=lambda group: self.get_video_copywriting_dialogue_group_start_seconds(group) or 10**9)

        def group_start(group):
            value = self.get_video_copywriting_dialogue_group_start_seconds(group)
            return float(value) if value is not None else 10**9

        scores = {id(group): self.score_video_copywriting_dialogue_group_for_prompt(group) for group in groups}
        selected = []
        selected_ids = set()
        finite_starts = [group_start(group) for group in groups if group_start(group) < 10**8]
        if finite_starts:
            first = min(finite_starts)
            last = max(finite_starts)
            span = max(last - first, 1.0)
            band_count = min(5, max_groups)
            for band_index in range(band_count):
                band_start = first + span * band_index / band_count
                band_end = first + span * (band_index + 1) / band_count
                band_groups = [
                    group
                    for group in groups
                    if band_start <= group_start(group) <= (band_end if band_index + 1 < band_count else last + 0.001)
                ]
                if not band_groups:
                    continue
                best = max(band_groups, key=lambda group: scores.get(id(group), 0.0))
                if id(best) not in selected_ids:
                    selected.append(best)
                    selected_ids.add(id(best))

        score_values = list(scores.values()) or [0.0]
        score_min = min(score_values)
        score_max = max(score_values)

        def normalized_score(group):
            if score_max <= score_min:
                return 1.0
            return (scores.get(id(group), score_min) - score_min) / max(score_max - score_min, 1.0)

        while len(selected) < max_groups:
            best_group = None
            best_value = None
            for group in groups:
                if id(group) in selected_ids:
                    continue
                diversity_penalty = 0.0
                if selected:
                    diversity_penalty = max(
                        self.get_video_copywriting_dialogue_group_similarity(group, existing)
                        for existing in selected
                    )
                value = normalized_score(group) * 100.0 - diversity_penalty * 72.0
                if best_value is None or value > best_value:
                    best_value = value
                    best_group = group
            if best_group is None:
                break
            selected.append(best_group)
            selected_ids.add(id(best_group))
        return sorted(selected, key=group_start)

    def build_video_copywriting_dialogue_event_card(self, group, index, first_seconds=None, last_seconds=None):
        group = self.dedupe_video_copywriting_dialogue_group_items(group)
        start_seconds = self.get_video_copywriting_dialogue_group_start_seconds(group)
        stage, percent = self.label_video_copywriting_dialogue_event_stage(start_seconds, first_seconds, last_seconds)
        speakers = []
        for item in group or []:
            speaker = str((item or {}).get("speaker") or "").strip()
            if speaker and speaker not in speakers:
                speakers.append(speaker)
        visual_parts = []
        for item in (group or [])[:3]:
            visual = str((item or {}).get("visual") or (item or {}).get("narrative") or "").strip()
            if visual and visual not in visual_parts:
                visual_parts.append(visual)
        return {
            "id": f"D{int(index):02d}",
            "start": (group or [{}])[0].get("start", "?"),
            "end": (group or [{}])[-1].get("end", "?"),
            "items": group,
            "visual": "；".join(visual_parts),
            "quality": round(sum(float(item.get("_quote_score") or 0) for item in (group or [])) / max(len(group or []), 1), 1),
            "dialogue_chars": self.get_video_copywriting_dialogue_group_chars(group),
            "line_count": len(group or []),
            "speakers": "、".join(speakers[:4]),
            "stage": stage,
            "position_percent": percent,
            "function": self.classify_video_copywriting_dialogue_event_function(group),
            "rank_score": round(self.score_video_copywriting_dialogue_group_for_prompt(group), 1),
        }

    def is_video_copywriting_unstable_dialogue_prompt_speaker(self, speaker, context_text=""):
        compact = re.sub(r"\s+", "", str(speaker or ""))
        context_compact = re.sub(r"\s+", "", str(context_text or ""))
        if not compact:
            return True
        if re.fullmatch(
            r"(?:信件|感谢信|短信|电话|手机|字幕|新闻|播报|旁白|画外音|"
            r"记者|主持人|主持|爆料人|路人|现场男子|现场女子|工作人员|员工|服务员|司机|"
            r"医生|护士|律师|警察|警员|手下|小弟|保镖|群众|男人|女人|男子|女子|"
            r"男人\d+|女人\d+|男子\d+|女子\d+)",
            compact,
        ):
            return True
        if re.search(
            r"(?:耐心|焦急|严肃|低声|大声|继续|正在|突然|表情|眼神|手势|动作|"
            r"看着|盯着|望着|拿着|举着|坐在|站在|走近|面对|解释|回应|回答|喊话|说着|说道)",
            compact,
        ):
            return True
        if "医生" in context_compact and re.search(r"(?:荷尔蒙|排卵|输卵管|怀孕|药物|机会|几率)", context_compact):
            if not re.search(r"(?:医|太太|先生|肖|于|余|邹)", compact):
                return True
        return False

    def build_video_copywriting_dialogue_block_candidates(
        self,
        evidence,
        max_groups=24,
        max_lines_per_group=5,
        selection_budget=None,
    ):
        evidence = [item for item in (evidence or []) if isinstance(item, dict)]
        if not evidence:
            return []
        clean_items = []
        seen_norms = set()
        for item in evidence:
            dialogue = str(item.get("dialogue") or "").strip()
            if not dialogue:
                continue
            if self.is_video_copywriting_dialogue_content_filter_risky_text(dialogue):
                continue
            context_for_speaker = "；".join(
                part
                for part in (
                    item.get("visual", ""),
                    item.get("narrative", ""),
                    item.get("speaker_reason", ""),
                    dialogue,
                )
                if str(part or "").strip()
            )
            speaker = self.clean_video_copywriting_dialogue_prompt_speaker(
                item.get("speaker"),
                context_for_speaker,
            )
            if not speaker or speaker == "未确认" or is_video_copywriting_functional_dialogue_role(speaker):
                continue
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                try:
                    if self.is_video_copywriting_invalid_dialogue_role(speaker):
                        continue
                except Exception:
                    pass
            if self.is_video_copywriting_unstable_dialogue_prompt_speaker(speaker, context_for_speaker):
                continue
            if re.search(r"(?:背景|手中|持枪|坦白|焦急|喊话|看着|盯着|举枪|开车|低声|大声|正在|继续|解说|看电视|流着泪|眼神|表情|摆手|现场|对.+)", speaker):
                continue
            if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable") and not self.is_video_copywriting_writing_dialogue_line_usable(dialogue):
                continue
            norm = str(item.get("norm") or "")
            if not norm and hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                norm = self.normalize_video_copywriting_dialogue_match_text(dialogue)
            if not norm or norm in seen_norms:
                continue
            start_seconds = self.parse_video_copywriting_dialogue_time_seconds(item.get("start"))
            end_seconds = self.parse_video_copywriting_dialogue_time_seconds(item.get("end"))
            clean = dict(item)
            clean["speaker"] = speaker
            clean["_start_seconds"] = start_seconds
            clean["_end_seconds"] = end_seconds if end_seconds is not None else start_seconds
            clean["_dialogue_norm"] = norm
            quote_score, quote_reasons = self.score_video_copywriting_quoteable_dialogue_item(
                clean,
                speaker=speaker,
                dialogue=dialogue,
            )
            if not self.is_video_copywriting_quoteable_dialogue_item(clean, speaker=speaker, dialogue=dialogue):
                continue
            clean["_quote_score"] = quote_score
            clean["_quote_reasons"] = quote_reasons
            replaced_overlap = False
            skip_overlap = False
            for existing_index, existing in enumerate(clean_items):
                existing_norm = str(existing.get("_dialogue_norm") or existing.get("norm") or "")
                if not existing_norm:
                    continue
                existing_speaker = str(existing.get("speaker") or "").strip()
                existing_start = existing.get("_start_seconds")
                existing_end = existing.get("_end_seconds")
                near_same_scene = False
                if start_seconds is not None and existing_start is not None:
                    near_same_scene = abs(float(start_seconds) - float(existing_start)) <= 16.0
                    if existing_end is not None and end_seconds is not None:
                        near_same_scene = near_same_scene or (
                            float(start_seconds) <= float(existing_end) + 4.0
                            and float(end_seconds) + 4.0 >= float(existing_start)
                        )
                if not near_same_scene:
                    continue
                norm_contains_existing = norm.startswith(existing_norm) or existing_norm in norm
                existing_contains_norm = existing_norm.startswith(norm) or norm in existing_norm
                same_speaker_or_overlap_variant = existing_speaker == speaker or norm_contains_existing or existing_contains_norm
                if same_speaker_or_overlap_variant and norm_contains_existing and len(norm) >= len(existing_norm) + 4:
                    clean_items[existing_index] = clean
                    seen_norms.discard(existing_norm)
                    seen_norms.add(norm)
                    replaced_overlap = True
                    break
                if same_speaker_or_overlap_variant and existing_contains_norm and len(existing_norm) >= len(norm) + 4:
                    skip_overlap = True
                    break
            if skip_overlap:
                continue
            if replaced_overlap:
                continue
            seen_norms.add(norm)
            clean_items.append(clean)
        if not clean_items:
            return []
        clean_items.sort(key=lambda item: (
            item.get("_start_seconds") if item.get("_start_seconds") is not None else 10**9,
            item.get("_end_seconds") if item.get("_end_seconds") is not None else 10**9,
        ))

        groups = []
        current = []
        last_end = None
        max_gap_seconds = 16.0
        max_group_span_seconds = 48.0
        for item in clean_items:
            start = item.get("_start_seconds")
            gap = None if start is None or last_end is None else start - last_end
            first_start = current[0].get("_start_seconds") if current else None
            span = None if start is None or first_start is None else start - first_start
            time_regressed = (
                start is not None
                and last_end is not None
                and float(start) + 3.0 < float(last_end)
            )
            if current and (
                gap is None
                or gap > max_gap_seconds
                or time_regressed
                or (span is not None and span > max_group_span_seconds)
                or len(current) >= int(max_lines_per_group or 5)
            ):
                groups.append(current)
                current = [item]
            else:
                current.append(item)
            item_end = item.get("_end_seconds")
            if item_end is not None:
                last_end = item_end
        if current:
            groups.append(current)

        # Keep same-scene dialogue references useful for writing, not a giant loose line list.
        reliable_groups = []
        budget = selection_budget if isinstance(selection_budget, dict) else {}
        budget_requires_dialogue = bool(
            int((budget or {}).get("min_chars", 0) or 0)
            or int((budget or {}).get("line_min", 0) or 0)
        )
        for group in groups:
            group = self.dedupe_video_copywriting_dialogue_group_items(group)
            average_quality = sum(float(item.get("_quote_score") or 0) for item in group) / max(len(group), 1)
            min_group_quality = 84.0 if len(group) >= 3 else 87.0
            group_dialogue_chars = sum(
                len(re.sub(r"\s+", "", str(item.get("dialogue") or "")))
                for item in group
            )
            if len(group) < 2:
                if not budget_requires_dialogue:
                    continue
                # Ratio-controlled jobs need enough real source dialogue. Allow a
                # high-quality single-line event only when the speaker is stable;
                # this still keeps commentary/narration and generic roles out.
                if len(group) != 1 or group_dialogue_chars < 8 or average_quality < 92.0:
                    continue
                speaker = str((group[0] or {}).get("speaker") or "").strip()
                context_text = "；".join(
                    str((group[0] or {}).get(key) or "").strip()
                    for key in ("visual", "narrative", "speaker_reason")
                    if str((group[0] or {}).get(key) or "").strip()
                )
                if (
                    not speaker
                    or speaker == "未确认"
                    or self.is_video_copywriting_unstable_dialogue_prompt_speaker(speaker, context_text)
                ):
                    continue
            if average_quality < min_group_quality:
                continue
            if group_dialogue_chars < 18:
                if not (budget_requires_dialogue and len(group) == 1 and group_dialogue_chars >= 8):
                    continue
            group_times = [
                float(item.get("_start_seconds"))
                for item in group
                if item.get("_start_seconds") is not None
            ]
            if len(group_times) >= 2:
                if any(group_times[index] + 3.0 < group_times[index - 1] for index in range(1, len(group_times))):
                    continue
                if max(group_times) - min(group_times) > max_group_span_seconds + 8.0:
                    continue
            group_start_value = self.get_video_copywriting_dialogue_group_start_seconds(group)
            group_end_value = self.get_video_copywriting_dialogue_group_end_seconds(group)
            if (
                group_start_value is not None
                and group_end_value is not None
                and float(group_end_value) - float(group_start_value) > max_group_span_seconds + 8.0
            ):
                continue
            block_lines = [
                f"[{str(item.get('speaker') or '').strip()}]{str(item.get('dialogue') or '').strip()}"
                for item in group
                if str(item.get("speaker") or "").strip() and str(item.get("dialogue") or "").strip()
            ]
            if len(block_lines) < 2:
                if not (
                    budget_requires_dialogue
                    and len(block_lines) == 1
                    and group_dialogue_chars >= 8
                    and average_quality >= 92.0
                ):
                    continue
            joined_dialogue = "\n".join(block_lines)
            if re.search(
                r"(?:赶球|正党上人|才书天王|稍哥|卖搞定|卖延|做的不好活|"
                r"这个这一根|你以为你坏了|造谣一个地方如|为了上保种品|gststup|"
                r"比赛开始.*比赛开始|泄露什么粉笔|什么粉笔|梁回|见得光头|"
                r"抓地桑|家访守候|干什么什么|别小子行啊|卖卖伙计|不能再留在正卿|"
                r"警察清了他的底盘|大概警察清了他的底盘|我打断他的(?:[，,。！？!?]|$)|"
                r"别说话[，,、]?我打断他的|你告诉我他是谁[，,、]我求你留下来)",
                joined_dialogue,
                flags=re.IGNORECASE,
            ):
                continue
            if hasattr(self, "video_copywriting_dialogue_block_has_internal_jump"):
                try:
                    if self.video_copywriting_dialogue_block_has_internal_jump(block_lines):
                        continue
                except Exception:
                    pass
            reliable_groups.append(group)
        groups = reliable_groups
        if not groups:
            return []
        max_groups = max(3, int(max_groups or 24))
        selected = self.select_video_copywriting_dialogue_groups_for_prompt(
            groups,
            max_groups=max_groups,
            selection_budget=selection_budget,
        )
        finite_starts = [
            self.get_video_copywriting_dialogue_group_start_seconds(group)
            for group in groups
            if self.get_video_copywriting_dialogue_group_start_seconds(group) is not None
        ]
        first_seconds = min(finite_starts) if finite_starts else None
        last_seconds = max(finite_starts) if finite_starts else None
        result = []
        for index, group in enumerate(selected, 1):
            limited_group = self.dedupe_video_copywriting_dialogue_group_items(group)
            limited_group = limited_group[: int(max_lines_per_group or 5)]
            result.append(
                self.build_video_copywriting_dialogue_event_card(
                    limited_group,
                    index,
                    first_seconds=first_seconds,
                    last_seconds=last_seconds,
                )
            )
        return result

    def clean_video_copywriting_dialogue_prompt_speaker(self, speaker, context_text=""):
        speaker = str(speaker or "").strip()
        if not speaker:
            return ""
        if hasattr(self, "clean_video_copywriting_speaker_hint"):
            try:
                speaker = self.clean_video_copywriting_speaker_hint(speaker)
            except Exception:
                speaker = str(speaker or "").strip()
        speaker = re.sub(r"\s+", "", speaker)
        speaker = speaker.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’ ")
        speaker = re.split(
            r"(?:指着|拿着|看着|盯着|对着|朝着|向着|转头|抬头|低头|"
            r"质问|追问|询问|逼问|发问|问道|问|回答|回应|接话|解释|"
            r"喊话|喊|叫住|开口|发话|说着|说道|说|低声|轻声|大声|继续|正在|突然|立刻|焦急|哽咽|哭腔)",
            speaker,
            maxsplit=1,
        )[0]
        speaker = re.sub(r"(?:指|质|问|答|说|喊|吼|叫|声|语气|口吻|表情|动作)$", "", speaker)
        speaker = speaker.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’ ")
        if not speaker:
            return ""
        if hasattr(self, "normalize_video_copywriting_role_alias"):
            try:
                speaker = self.normalize_video_copywriting_role_alias(
                    speaker,
                    context_text,
                    getattr(self, "video_copywriting_last_result", ""),
                )
            except Exception:
                pass
        if not speaker or is_video_copywriting_functional_dialogue_role(speaker):
            return ""
        if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
            try:
                if self.is_video_copywriting_invalid_dialogue_role(speaker):
                    return ""
            except Exception:
                pass
        return speaker

    def format_video_copywriting_dialogue_blocks_for_prompt(
        self,
        evidence,
        max_groups=24,
        max_chars=5200,
        max_lines_per_group=5,
        selection_budget=None,
    ):
        groups = self.build_video_copywriting_dialogue_block_candidates(
            evidence,
            max_groups=max_groups,
            max_lines_per_group=max_lines_per_group,
            selection_budget=selection_budget,
        )
        if not groups:
            return ""
        budget = selection_budget if isinstance(selection_budget, dict) else {}
        budget_line = ""
        usage_line = (
            "对白事件地图不是逐条使用清单；用户没有明确要求原声对白、台词或对白比例时，不设置对白数量、比例或固定格式。"
            "关键交锋可以转述成旁白，也可以自然少量使用逐字命中的独立[角色名]台词承载冲突。"
            "凡是写成独立[角色名]台词的内容，必须逐字复制下方某个 D 编号里的原句，不得补标点、删词、换词、合并不同编号或润色语气；"
            "不能确认逐字命中时不要标成原片台词。"
        )
        if budget:
            try:
                min_chars = int(budget.get("min_chars", 0) or 0)
                max_chars_budget = int(budget.get("max_chars", 0) or 0)
                target_chars = int(budget.get("target_chars", 0) or min_chars)
                group_min = int(budget.get("group_min", 0) or 0)
                group_max = int(budget.get("group_max", 0) or 0)
                line_min = int(budget.get("line_min", 0) or 0)
                line_max = int(budget.get("line_max", 0) or 0)
                if max_chars_budget and group_max:
                    available_dialogue_chars = sum(
                        int(group.get("dialogue_chars") or 0)
                        for group in groups
                        if isinstance(group, dict)
                    )
                    budget_line = (
                        f"本轮用户给了对白比例，先按约 {group_min or 1}-{group_max} 个对白事件、"
                        f"台词正文约 {min_chars}-{max_chars_budget} 字，贴近 {target_chars} 字；"
                        f"下方有 {len(groups)} 个按时间线分布的真实对白事件，可引用台词池约 {available_dialogue_chars} 字，是可引用来源池，不是逐条使用清单。"
                        f"正文台词字数是主控制口径，接近 {target_chars} 字后必须停止新增原声，绝不能为了行数或事件数冲过 {max_chars_budget} 字。"
                    )
                    if available_dialogue_chars < min_chars:
                        budget_line += (
                            "当前可靠可引用对白池少于用户比例预算，只能优先用足下方可靠对白；"
                            "不足部分必须用旁白转述，绝不能把解说旁白、剧情总结、ASR噪声或未列入D编号的内容改写成[角色名]台词。"
                        )
                    usage_line = (
                        "本轮有对白比例时，原声对白不是点缀；先从不同剧情阶段选够同场连续对白事件，再写普通旁白。"
                        f"行数只辅助选材，通常控制在 {line_min or 0}-{line_max or 0} 行内，必须服从台词正文 {min_chars}-{max_chars_budget} 字预算；"
                        "每个事件优先取同一编号里的两到五句连续片段，够字数就停，证据不足两句的事件才少用。"
                        "如果开头使用了某个高光事件，后文走到同一时间点只承接结果，不重复同一句；用其它事件补足对白字数。"
                    )
            except Exception:
                budget_line = ""
        lines = [
            "【可引用已校验同场原声对白事件地图】",
            "这是从完整识别资料里抽出的已过ASR噪音、串段、说话人校验的相邻对白事件，用来帮助模型引用真实[角色名]台词，不替代完整识别资料。",
            budget_line,
            usage_line,
            "成稿里的[角色名]台词只能从下面这些 D 编号事件里选；完整识别资料里的其它零散对白/ASR只用于理解剧情和旁白转述，不直接改写成[角色名]台词。",
            "复制对白时连原句的空格、重复词和缺省标点也按候选文本处理；不要为了更顺口自行加逗号、句号、语气词或把两行拼成一行。",
            "真实原声对白按证据原句理解；AI旁白的安全表达按用户本次提示词处理，不把旁白改写反套回原声台词。",
            "正文里不输出编号、时间码或本说明。",
            "成稿若使用[角色名]台词，优先整组选下面同一 D 编号里的连续句；避免把不同编号、不同时间、不同场景的单句硬拼，也不要把同一编号拆成多个零散单句。",
            "如果本轮要求原声/热门对白开头，正文开头可直接从下面某一个 D 编号事件里选真实[角色名]台词。",
            "开头对白事件优先二到五句，后文走到同一编号的剧情位置时只承接对白造成的动作和后果，不再复读同一组台词。",
            "如果开头已经用了某一 D 编号事件，正文走到同一场戏时承接和概述即可，避免再次原样复读同组台词。",
            "学习库对白节奏只取方法：对白前先用旁白交代当下场景和人物压力，放同场连续台词后立刻接动作结果、关系变化或下一步悬念。",
        ]
        used_chars = len("\n".join(lines))
        for index, group in enumerate(groups, 1):
            items = group.get("items") or []
            if not items:
                continue
            event_id = group.get("id") or f"D{index:02d}"
            header = f"{event_id}. {group.get('start','?')} -> {group.get('end','?')}"
            metadata_parts = []
            if group.get("stage"):
                metadata_parts.append(f"阶段：{group.get('stage')}")
            if group.get("position_percent") is not None:
                metadata_parts.append(f"位置约{group.get('position_percent')}%")
            if group.get("function"):
                metadata_parts.append(f"作用：{group.get('function')}")
            if group.get("speakers"):
                metadata_parts.append(f"说话人：{group.get('speakers')}")
            if metadata_parts:
                header += " | " + " | ".join(metadata_parts)
            visual = self.truncate_inline_text(group.get("visual", ""), 86)
            visual = re.sub(r"\s*\|\s*", "；", visual).strip()
            if visual:
                header += f" | 场景锚点：{visual}"
            group_dialogue_chars = int(group.get("dialogue_chars") or 0) or sum(
                len(re.sub(r"\s+", "", str(item.get("dialogue") or "")))
                for item in items
            )
            if group_dialogue_chars:
                header += f" | 本组台词约{group_dialogue_chars}字/{len(items)}行"
            quality = group.get("quality")
            if quality:
                header += f" | 可引质量{quality}"
            block_lines = [header]
            for item in items:
                speaker = str(item.get("speaker") or "未确认").strip()
                dialogue = re.sub(r"\s+", " ", str(item.get("dialogue") or "")).strip()
                if not dialogue:
                    continue
                block_lines.append(f"   [{speaker}]{dialogue}")
            block = "\n".join(block_lines)
            if used_chars + len(block) + 1 > int(max_chars or 5200):
                lines.append("... 未列出的对白默认改为旁白转述；只有当前列出的少数同场组可作为原声候选。")
                break
            lines.append(block)
            used_chars += len(block) + 1
        return "\n".join(lines).strip()

    def build_video_copywriting_dialogue_block_prompt(
        self,
        chat_context=None,
        scope_text=None,
        max_groups=24,
        max_chars=5200,
        max_lines_per_group=5,
        selection_budget=None,
    ):
        evidence = self.get_video_copywriting_dialogue_evidence(chat_context, scope_text=scope_text, max_items=1000)
        return self.format_video_copywriting_dialogue_blocks_for_prompt(
            evidence,
            max_groups=max_groups,
            max_chars=max_chars,
            max_lines_per_group=max_lines_per_group,
            selection_budget=selection_budget,
        )

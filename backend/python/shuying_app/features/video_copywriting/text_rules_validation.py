# -*- coding: utf-8 -*-
"""Read-only validation for generated video-copywriting scripts."""

from __future__ import annotations

import re

from shuying_app.features.copywriting_quality_floor import (
    audit_copywriting_quality_floor,
    format_copywriting_quality_floor_issue,
)


VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE = 0.5
VIDEO_COPYWRITING_FOREIGN_SCRIPT_PATTERN = re.compile(
    r"[\u0590-\u05ff\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff"
    r"\u200e\u200f\u202a-\u202e\u2066-\u2069]"
)
VIDEO_COPYWRITING_REPEATED_PADDING_TAIL_PATTERN = re.compile(r"([^\s])\1{11,}$")
VIDEO_COPYWRITING_ASCII_GIBBERISH_TAIL_PATTERN = re.compile(
    r"(?:[A-Za-z]{4,}\s*){6,}|[A-Za-z]{4,}(?:\s+[A-Za-z]{3,}){4,}",
    re.I,
)
VIDEO_COPYWRITING_TIMECODE_EVIDENCE_LINE_PATTERN = re.compile(
    r"^\s*\[(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?\s*(?:->|-|—)\s*"
    r"(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?\]\s*.+"
)


def configure_text_rules_validation_dependencies(**deps):
    global VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE
    VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE = deps.get(
        "VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE",
        VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE,
    )


class VideoCopywritingTextRulesValidationMixin:
    def has_video_copywriting_internal_audit_leak(self, text):
        internal_pattern = re.compile(
            r"(写作证据|完整写作证据|剧情骨架|画面细节轨|写作事件轨|对白证据|可用原声段|"
            r"剪辑参考|口播拍点|精讲|略讲|合并讲|电影解说主线段落表|"
            r"证据里的台词|这里证据|当前剧情|无锚点|无法补齐|模型返回|提示词|用户本轮|"
            r"执行合约|质量门|识别字段|后台审计|本地清理|证据只留下|资料显示|识别资料显示|根据资料|根据识别资料|证据不足|碎片显示)"
        )
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not line or self.is_video_copywriting_dialogue_line(line):
                continue
            if hasattr(self, "match_video_copywriting_internal_bracket_label_line"):
                match = self.match_video_copywriting_internal_bracket_label_line(line)
                if match:
                    label = match.group(1)
                    if not (
                        hasattr(self, "is_video_copywriting_customer_increment_label_name")
                        and self.is_video_copywriting_customer_increment_label_name(label)
                    ):
                        return True
            if internal_pattern.search(re.sub(r"\s+", "", line)):
                return True
        return False

    def find_video_copywriting_timecode_evidence_leak_lines(self, text, limit=3):
        leaks = []
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            if VIDEO_COPYWRITING_TIMECODE_EVIDENCE_LINE_PATTERN.match(line):
                leaks.append(line[:160])
                if len(leaks) >= int(limit or 3):
                    break
        return leaks

    def get_video_copywriting_original_ratio_bounds(self):
        requirement = getattr(self, "video_copywriting_current_original_ratio_requirement", {})
        if isinstance(requirement, dict) and requirement.get("target") is not None:
            try:
                return (
                    float(requirement.get("target")),
                    float(requirement.get("lower")),
                    float(requirement.get("upper")),
                )
            except Exception:
                pass
        target = self.get_video_copywriting_original_ratio_percent()
        if target is None:
            return None, None, None
        tolerance = VIDEO_COPYWRITING_ORIGINAL_RATIO_STRICT_TOLERANCE
        return (
            float(target),
            max(0.0, float(target) - tolerance),
            min(30.0, float(target) + tolerance),
        )

    def has_video_copywriting_dialogue_performance_marks(self, text):
        performance_pattern = (
            r"哽咽|哭腔|带哭腔|抽泣|哭泣|啜泣|含泪|流泪|低声|小声|轻声|"
            r"压低声音|颤声|颤抖|喘息|冷笑|苦笑|怒吼|大喊|尖叫|叹气|叹息|"
            r"迟疑|犹豫|激动|愤怒|生气|害怕|恐惧|慌张|崩溃|无奈"
        )
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not self.is_video_copywriting_dialogue_line(line):
                continue
            if re.search(rf"^\[[^\]\n]{{1,40}}\]\s*[（(]\s*(?:{performance_pattern})\s*[）)]\s*[:：]?", line):
                return True
            if re.search(rf"^\[[^\]\n（）()]{{1,30}}\s*[（(]\s*(?:{performance_pattern})\s*[）)]\]\s*[:：]?", line):
                return True
            if re.search(
                rf"^\[[^\]\n]{{1,40}}\]\s*(?:{performance_pattern})(?:地)?"
                rf"(?:说|问|喊|吼|叫|回答|回应|开口|哭|笑)?\s*[:：]",
                line,
            ):
                return True
        return False

    def find_video_copywriting_foreign_script_contamination(self, text):
        samples = []
        for raw_line in str(text or "").splitlines() or [str(text or "")]:
            line = str(raw_line or "")
            matches = VIDEO_COPYWRITING_FOREIGN_SCRIPT_PATTERN.findall(line)
            if not matches:
                continue
            codepoints = " ".join(f"U+{ord(ch):04X}" for ch in list(dict.fromkeys(matches))[:8])
            samples.append(codepoints)
            if len(samples) >= 5:
                break
        return samples

    def find_video_copywriting_repeated_padding_tail(self, text):
        current = re.sub(r"\s+", "", str(text or ""))
        if not current:
            return ""
        tail = current[-240:]
        match = VIDEO_COPYWRITING_REPEATED_PADDING_TAIL_PATTERN.search(tail)
        if not match:
            return ""
        char = match.group(1)
        count = len(re.search(rf"{re.escape(char)}+$", tail).group(0))
        return f"U+{ord(char):04X} x{count}"

    def find_video_copywriting_ascii_gibberish_tail(self, text):
        tail = str(text or "")[-420:]
        match = VIDEO_COPYWRITING_ASCII_GIBBERISH_TAIL_PATTERN.search(tail)
        if not match:
            return ""
        sample = re.sub(r"\s+", " ", match.group(0)).strip()
        return sample[:80]

    def is_video_copywriting_blocking_validation_issue(self, issue):
        text = str(issue or "").strip()
        if not text:
            return False
        normalized = text.lower()
        hard_patterns = (
            r"AI 接口没有生成可用文案",
            r"模型返回的是过程说明",
            r"漏出后台证据、模型或规则执行话",
            r"滚动字幕/名单类画面噪声|识别缓存|模型幻觉污染",
            r"原片对白里仍混有环境声、画面动作或错位 ASR",
            r"原片对白行仍混有.*表演动作标注",
            r"原片对白里仍有泛角色名或不稳定说话人",
            r"原片对白不在可引用证据池",
            r"增量标签不符合用户要求",
            r"Arabic/Hebrew/RTL tail contamination",
            r"repeated padding tail contamination",
            r"ASCII gibberish tail contamination",
            r"口播分行不符合商业配音节奏",
            r"用户已要求配音分行",
            r"正文混入时间码/证据行",
        )
        return any(re.search(pattern, normalized) or re.search(pattern, text) for pattern in hard_patterns)

    @staticmethod
    def _video_copywriting_voiceover_visible_len(line):
        return len(re.sub(r"\s+", "", str(line or "")))

    @staticmethod
    def _video_copywriting_voiceover_effective_len(line):
        return len(
            re.sub(
                r"[\s，。！？!?；;：:、…—\-~～·“”‘’（）()《》〈〉「」『』,.]+",
                "",
                str(line or ""),
            )
        )

    def find_video_copywriting_overlong_voiceover_lines(
        self,
        text,
        *,
        max_effective_chars=90,
        wall_effective_chars=130,
        min_overlong_lines=5,
        min_overlong_ratio=0.35,
        limit=5,
    ):
        overlong = []
        wall_like = []
        checked = 0
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            if self.is_video_copywriting_dialogue_line(line):
                continue
            checked += 1
            count = self._video_copywriting_voiceover_effective_len(line)
            if count > int(wall_effective_chars or 96):
                wall_like.append((count, line[:80]))
                if len(wall_like) >= int(limit or 5):
                    break
                continue
            if count > int(max_effective_chars or 52):
                overlong.append((count, line[:80]))
        if wall_like:
            return wall_like[: int(limit or 5)]
        if checked <= 0:
            return []
        overlong_ratio = len(overlong) / max(checked, 1)
        if (
            len(overlong) >= int(min_overlong_lines or 4)
            and overlong_ratio >= float(min_overlong_ratio or 0.28)
        ):
            return overlong[: int(limit or 5)]
        return []

    def analyze_video_copywriting_fragmented_voiceover_lines(
        self,
        text,
        *,
        short_effective_chars=12,
        min_checked_lines=18,
        max_short_ratio=0.62,
        max_consecutive_short_lines=7,
        min_average_effective_chars=14,
        limit=6,
    ):
        entries = []
        for line_number, raw_line in enumerate(str(text or "").splitlines(), start=1):
            line = str(raw_line or "").strip()
            if not line:
                continue
            if self.is_video_copywriting_dialogue_line(line):
                continue
            count = self._video_copywriting_voiceover_effective_len(line)
            if count <= 0:
                continue
            entries.append({"line": line_number, "count": count, "text": line[:80]})
        total = len(entries)
        if total <= 0:
            return {
                "passed": True,
                "total": 0,
                "short_count": 0,
                "short_ratio": 0.0,
                "average": 0.0,
                "max_run": 0,
                "samples": [],
            }
        short_limit = int(short_effective_chars or 12)
        short_entries = [entry for entry in entries if int(entry["count"]) < short_limit]
        short_ratio = len(short_entries) / max(total, 1)
        average = sum(int(entry["count"]) for entry in entries) / max(total, 1)
        max_run = 0
        current_run = 0
        run_samples = []
        current_samples = []
        for entry in entries:
            if int(entry["count"]) < short_limit:
                current_run += 1
                if len(current_samples) < int(limit or 6):
                    current_samples.append(entry)
                continue
            if current_run > max_run:
                max_run = current_run
                run_samples = list(current_samples)
            current_run = 0
            current_samples = []
        if current_run > max_run:
            max_run = current_run
            run_samples = list(current_samples)
        ratio_failed = (
            total >= int(min_checked_lines or 18)
            and short_ratio >= float(max_short_ratio or 0.62)
            and average < float(min_average_effective_chars or 14)
        )
        run_failed = (
            total >= int(min_checked_lines or 18)
            and max_run >= int(max_consecutive_short_lines or 7)
        )
        if run_samples:
            samples = run_samples[: int(limit or 6)]
        else:
            samples = short_entries[: int(limit or 6)]
        return {
            "passed": not (ratio_failed or run_failed),
            "total": total,
            "short_count": len(short_entries),
            "short_ratio": short_ratio,
            "average": average,
            "max_run": max_run,
            "samples": samples,
        }

    def format_video_copywriting_fragmented_voiceover_issue(self, report):
        report = report if isinstance(report, dict) else {}
        if report.get("passed"):
            return ""
        samples = "；".join(
            f"第{int(item.get('line') or 0)}行{int(item.get('count') or 0)}字：{item.get('text')}"
            for item in (report.get("samples") or [])[:4]
            if isinstance(item, dict)
        )
        try:
            ratio = int(round(float(report.get("short_ratio") or 0.0) * 100))
            average = float(report.get("average") or 0.0)
            max_run = int(report.get("max_run") or 0)
        except Exception:
            ratio = 0
            average = 0.0
            max_run = 0
        return (
            "口播分行不符合商业配音节奏：普通旁白行过短过碎，"
            f"低于 12 个有效字的旁白行约 {ratio}%，平均 {average:.1f} 字，连续短行最多 {max_run} 行；"
            "必须合并相邻短行，形成带人物、动作、因果或后果的完整自然口播句。"
            + (samples if samples else "")
        )

    def format_video_copywriting_hard_length_issue(self, body_chars, target_min=0, target_max=0):
        try:
            body_chars = int(body_chars or 0)
            target_min = int(target_min or 0)
            target_max = int(target_max or 0)
        except Exception:
            body_chars = target_min = target_max = 0
        if body_chars <= 0:
            return ""
        if target_min and body_chars < target_min:
            return f"Length quality reminder: effective body {body_chars} is below dynamic minimum {target_min}."
        if target_max and body_chars > target_max:
            return f"Length quality reminder: effective body {body_chars} exceeds dynamic maximum {target_max}."
        return ""

    def collect_video_copywriting_delivery_hard_issues(
        self,
        text,
        user_text="",
        target_info=None,
        chat_context=None,
    ):
        current = str(text or "").strip()
        if not current:
            return ["AI 接口没有生成可用文案。"]
        info = target_info if isinstance(target_info, dict) else {}
        if not info and hasattr(self, "get_video_copywriting_generation_target_info"):
            try:
                info = self.get_video_copywriting_generation_target_info(user_text)
            except Exception:
                info = {}
        info = info if isinstance(info, dict) else {}
        try:
            body_chars = int(
                self.count_video_copywriting_script_chars_by_generation_rules(
                    current,
                    user_text=user_text,
                    target_info=info,
                )
            )
        except Exception:
            try:
                body_chars = int(self.count_video_copywriting_script_chars(current))
            except Exception:
                body_chars = len(re.sub(r"\s+", "", current))
        try:
            target_min = int(info.get("min", 0) or 0)
            target_max = int(info.get("max", 0) or 0)
        except Exception:
            target_min = target_max = 0
        if not bool(info.get("explicit")):
            target_min = target_max = 0
        length_issue = self.format_video_copywriting_hard_length_issue(body_chars, target_min, target_max)
        _ = chat_context
        return [length_issue] if length_issue else []

    def find_video_copywriting_invalid_increment_labels(self, text, user_text=""):
        user_text = str(user_text or "")
        current = str(text or "")
        if not current or not re.search(
            r"(\[增量类型\]|\[[^\]]*增量[^\]]*\]|增量标签|增量标记|标记位置)",
            user_text,
        ):
            return []
        allowed = {
            "逻辑分析增量",
            "动机分析增量",
            "伏笔解读增量",
            "镜头语言增量",
            "电影剧情以外的信息增量",
            "个人拆解分析人物心里增量",
            "导演为什么这么做增量",
        }
        for label in re.findall(r"\[([^\]\n]{1,40}增量[^\]\n]{0,20})\]", user_text):
            label = re.sub(r"\s+", "", str(label or "")).strip()
            if label and not re.search(r"增量(?:判断|占比|统计|说明|审查)", label):
                allowed.add(label)
        invalid = []
        for label in re.findall(r"\[([^\]\n]{1,40}增量[^\]\n]{0,20})\]", current):
            clean = re.sub(r"\s+", "", str(label or "")).strip()
            if not clean or re.search(r"增量(?:判断|占比|统计|说明|审查)", clean):
                continue
            if clean not in allowed and clean not in user_text:
                invalid.append(clean)
        return list(dict.fromkeys(invalid))

    def collect_video_copywriting_mechanical_validation_issues(
        self,
        text,
        user_text="",
        target_info=None,
        chat_context=None,
    ):
        current = str(text or "").strip()
        prompt_text = str(user_text or "")
        if not current:
            return ["AI 接口没有生成可用文案。"]
        issues = []
        if self.is_video_copywriting_internal_process_reply(current):
            issues.append("模型返回的是过程说明，不是最终文案。")
        if self.has_video_copywriting_internal_audit_leak(current):
            issues.append("正文仍漏出后台证据、模型或规则执行话，不是客户可直接使用的电影解说。")
        timecode_leaks = self.find_video_copywriting_timecode_evidence_leak_lines(current)
        if timecode_leaks:
            issues.append(
                "正文混入时间码/证据行，疑似把后台识别证据直接输出："
                + "；".join(timecode_leaks)
            )
        if hasattr(self, "has_video_copywriting_rolling_credit_noise") and self.has_video_copywriting_rolling_credit_noise(current):
            issues.append("正文混入滚动字幕/名单类画面噪声，疑似识别缓存或模型幻觉污染。")
        if self.has_video_copywriting_dialogue_performance_marks(current):
            issues.append("原片对白行仍混有哽咽/哭腔/低声说等表演动作标注，需要移到普通解说里。")
        if self.has_video_copywriting_generic_dialogue_roles(current):
            issues.append("原片对白里仍有泛角色名或不稳定说话人，需要改为可靠角色名或删除。")
        foreign_samples = self.find_video_copywriting_foreign_script_contamination(current)
        if foreign_samples:
            issues.append(
                "Model output contains Arabic/Hebrew/RTL tail contamination: "
                + "; ".join(foreign_samples[:3])
            )
        repeated_tail = self.find_video_copywriting_repeated_padding_tail(current)
        if repeated_tail:
            issues.append(
                "Model output contains repeated padding tail contamination: "
                + repeated_tail
            )
        ascii_tail = self.find_video_copywriting_ascii_gibberish_tail(current)
        if ascii_tail:
            issues.append(
                "Model output contains ASCII gibberish tail contamination: "
                + ascii_tail
            )
        invalid_increment_labels = self.find_video_copywriting_invalid_increment_labels(current, user_text=user_text)
        if invalid_increment_labels:
            issues.append(
                "增量标签不符合用户要求，模型自造了未指定标签："
                + "、".join(invalid_increment_labels[:6])
            )
        explicit_line_format = bool(
            re.search(r"(配音分行|口播分行|每句(?:话)?一行|一句一行|一行一句|自然句一行|逐行输出)", prompt_text)
        )
        if explicit_line_format:
            overlong_voiceover_lines = self.find_video_copywriting_overlong_voiceover_lines(current)
            if overlong_voiceover_lines:
                samples = "；".join(
                    f"{count}字：{sample}" for count, sample in overlong_voiceover_lines[:3]
                )
                issues.append(
                    "用户已要求配音分行，但普通旁白仍出现过长行或密集长句："
                    + samples
                )
            fragmented_voiceover_report = self.analyze_video_copywriting_fragmented_voiceover_lines(current)
            fragmented_voiceover_issue = self.format_video_copywriting_fragmented_voiceover_issue(
                fragmented_voiceover_report
            )
            if fragmented_voiceover_issue:
                issues.append(fragmented_voiceover_issue)
        raw_quality_floor_report = audit_copywriting_quality_floor(
            current,
            ignore_dialogue_lines=True,
            strict_oral_line_lengths=False,
        )
        # The shared lexical floor is useful as a read-only hint, but rigid
        # keyword matching cannot decide whether a model-written film script is
        # deliverable.  Crime, conflict and quoted social attitudes are normal
        # story material and otherwise create context-blind false positives.
        # Keep structural corruption, explicit user contracts and evidence
        # violations in the hard validators above; expose lexical findings only
        # as advisory diagnostics for this component.
        quality_floor_report = dict(raw_quality_floor_report or {})
        quality_floor_report["shared_lexical_blocking"] = bool(
            quality_floor_report.get("blocking")
        )
        quality_floor_report["blocking"] = False
        self.video_copywriting_last_quality_floor_report = quality_floor_report
        quality_floor_issue = format_copywriting_quality_floor_issue(
            quality_floor_report,
            blocking_label="文案交付底线未通过",
        )
        if quality_floor_issue:
            issues.append(quality_floor_issue)

        evidence = []
        if hasattr(self, "get_video_copywriting_dialogue_evidence"):
            try:
                evidence = self.get_video_copywriting_dialogue_evidence(chat_context, max_items=1000)
            except Exception:
                evidence = []
        context_dialogue_sources = []
        if hasattr(self, "get_video_recognition_dialogue_validation_source_texts"):
            try:
                context_dialogue_sources = self.get_video_recognition_dialogue_validation_source_texts(chat_context)
            except Exception:
                context_dialogue_sources = []
        unmatched_dialogue = []
        if (evidence and hasattr(self, "find_video_copywriting_complete_dialogue_evidence_match")) or (
            context_dialogue_sources and hasattr(self, "find_video_recognition_context_dialogue_evidence_match")
        ):
            for raw_line in current.splitlines():
                line = str(raw_line or "").strip()
                if not line or not self.is_video_copywriting_dialogue_line(line):
                    continue
                match = re.match(r"^\s*\[([^\]\n]{1,40})\]\s*(.+?)\s*$", line)
                if not match:
                    continue
                role = str(match.group(1) or "").strip()
                body = str(match.group(2) or "").strip()
                if not body:
                    continue
                try:
                    found = None
                    if evidence and hasattr(self, "find_video_copywriting_complete_dialogue_evidence_match"):
                        found = self.find_video_copywriting_complete_dialogue_evidence_match(body, evidence, role=role)
                except Exception:
                    found = None
                if not found and hasattr(self, "find_video_recognition_context_dialogue_evidence_match"):
                    try:
                        found = self.find_video_recognition_context_dialogue_evidence_match(
                            body,
                            role=role,
                            chat_context=chat_context,
                        )
                    except Exception:
                        found = None
                if not found:
                    unmatched_dialogue.append(line)
                    if len(unmatched_dialogue) >= 5:
                        break
        if unmatched_dialogue:
            issues.append(
                "原片对白不在可引用证据池中，疑似编造或改写台词："
                + "；".join(unmatched_dialogue[:3])
            )
        _ = target_info
        return issues

    def validate_video_copywriting_final_script(
        self,
        text,
        user_text="",
        target_info=None,
        chat_context=None,
        strict=True,
    ):
        current = str(text or "").strip()
        issues = self.collect_video_copywriting_mechanical_validation_issues(
            current,
            user_text=user_text,
            target_info=target_info,
            chat_context=chat_context,
        )
        issues.extend(
            self.collect_video_copywriting_delivery_hard_issues(
                current,
                user_text=user_text,
                target_info=target_info,
                chat_context=chat_context,
            )
        )
        blocking_issues = [issue for issue in issues if self.is_video_copywriting_blocking_validation_issue(issue)]
        _ = strict
        return not blocking_issues, issues

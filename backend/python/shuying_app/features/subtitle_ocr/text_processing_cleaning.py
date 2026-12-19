# -*- coding: utf-8 -*-
"""Subtitle OCR text cleaning helpers."""

from __future__ import annotations

import difflib
import html
import os
import re
import subprocess
import threading
import tkinter as tk
import unicodedata
from pathlib import Path
from tkinter import filedialog, messagebox

BASE_DIR = Path(".")


def configure_subtitle_text_processing_cleaning_dependencies(**deps):
    global BASE_DIR
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


class SubtitleTextProcessingCleaningMixin:
        def apply_local_subtitle_text_repairs(self, text):
            lines = []
            for raw_line in str(text or "").splitlines():
                line = self.clean_subtitle_ocr_text(raw_line)
                if line:
                    lines.append(line)
            return "\n".join(lines)

        def apply_local_subtitle_segment_repairs(self, segments):
            repaired = []
            for item in self.sorted_subtitle_segments(segments or []):
                if not isinstance(item, dict):
                    continue
                texts = self.prune_subtitle_noise_texts(item.get("texts", []))
                if not texts:
                    continue
                start_us = max(0, int(item.get("start_us", 0) or 0))
                end_us = max(0, int(item.get("end_us", 0) or 0))
                if end_us <= start_us:
                    end_us = start_us + self.subtitle_min_display_duration_us()
                repaired.append(
                    {
                        "start_us": start_us,
                        "end_us": end_us,
                        "texts": texts,
                    }
                )
            repaired = self.merge_near_duplicate_subtitle_segments(repaired)
            return self.smooth_subtitle_segment_timing(repaired)

        def subtitle_duplicate_merge_gap_us(self):
            return 650_000

        def subtitle_small_gap_bridge_us(self):
            return 360_000

        def subtitle_min_display_duration_us(self):
            getter = getattr(self, "get_subtitle_min_ms", None)
            try:
                configured_ms = int(getter()) if callable(getter) else 500
            except (TypeError, ValueError):
                configured_ms = 500
            configured_us = max(configured_ms, 100) * 1000
            return max(520_000, min(configured_us, 1_200_000))

        def normalize_subtitle_compare_text(self, text):
            text = unicodedata.normalize("NFKC", str(text or ""))
            text = re.sub(r"^\[[^\]\n]{1,40}\]\s*", "", text)
            text = re.sub(r"[\s　]+", "", text)
            text = re.sub(r"[，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—\-_\|/\\]", "", text)
            compare_replacements = (
                ("签什么", "干什么"),
                ("千什么", "干什么"),
                ("干什幺", "干什么"),
                ("干什麽", "干什么"),
                ("赶什么", "干什么"),
                ("竿什么", "干什么"),
                ("杆什么", "干什么"),
                ("张字良", "张学良"),
                ("蒋介句", "蒋介石"),
            )
            for wrong, right in compare_replacements:
                text = text.replace(wrong, right)
            return text.lower()

        def subtitle_text_similarity(self, left, right):
            left_key = self.normalize_subtitle_compare_text(left)
            right_key = self.normalize_subtitle_compare_text(right)
            if not left_key or not right_key:
                return 0.0
            if left_key == right_key:
                return 1.0
            return difflib.SequenceMatcher(None, left_key, right_key, autojunk=False).ratio()

        def is_subtitle_containment_duplicate(self, left, right):
            left_key = self.normalize_subtitle_compare_text(left)
            right_key = self.normalize_subtitle_compare_text(right)
            if not left_key or not right_key or left_key == right_key:
                return False
            shorter, longer = sorted((left_key, right_key), key=len)
            if len(shorter) < 5:
                return False
            if shorter not in longer:
                return False
            return len(shorter) / max(len(longer), 1) >= 0.72

        def should_merge_subtitle_segments(self, previous, current):
            gap_us = int(current.get("start_us", 0) or 0) - int(previous.get("end_us", 0) or 0)
            if gap_us > self.subtitle_duplicate_merge_gap_us():
                return False
            previous_texts = previous.get("texts", []) or []
            current_texts = current.get("texts", []) or []
            previous_keys = {self.normalize_subtitle_compare_text(text) for text in previous_texts}
            current_keys = {self.normalize_subtitle_compare_text(text) for text in current_texts}
            previous_keys.discard("")
            current_keys.discard("")
            if previous_keys & current_keys:
                return True
            if len(previous_texts) == 1 and len(current_texts) == 1:
                if self.is_subtitle_containment_duplicate(previous_texts[0], current_texts[0]):
                    return True
                return self.subtitle_text_similarity(previous_texts[0], current_texts[0]) >= 0.92
            return False

        def subtitle_text_quality_score(self, text):
            text = str(text or "").strip()
            key = self.normalize_subtitle_compare_text(text)
            cjk_count = len(re.findall(r"[\u4e00-\u9fff]", key))
            score = cjk_count * 3
            if re.match(r"^\[[^\]\n]{1,12}\]\s*[\u4e00-\u9fff]", text):
                score += 3
            if key in {"干什么", "你干什么", "他干什么", "她干什么", "要干什么", "想干什么"}:
                score += 8
            if re.search(r"[\ufffd□■�]", text):
                score -= 20
            if re.search(r"[A-Za-z]{2,}|\d{2,}", text):
                score -= 3
            return score

        def choose_preferred_subtitle_text(self, current, candidate):
            current_score = self.subtitle_text_quality_score(current)
            candidate_score = self.subtitle_text_quality_score(candidate)
            if candidate_score > current_score:
                return candidate
            if candidate_score == current_score and len(str(candidate or "")) > len(str(current or "")):
                return candidate
            return current

        def merge_subtitle_text_candidates(self, left_texts, right_texts):
            merged = []
            key_indexes = {}
            for text in [*(left_texts or []), *(right_texts or [])]:
                text = self.clean_subtitle_ocr_text(text)
                if not text:
                    continue
                key = self.normalize_subtitle_compare_text(text)
                if not key:
                    continue
                if key in key_indexes:
                    index = key_indexes[key]
                    merged[index] = self.choose_preferred_subtitle_text(merged[index], text)
                    continue
                duplicate_index = None
                for index, existing in enumerate(merged):
                    if self.is_subtitle_containment_duplicate(existing, text):
                        duplicate_index = index
                        break
                if duplicate_index is not None:
                    merged[duplicate_index] = self.choose_preferred_subtitle_text(merged[duplicate_index], text)
                    continue
                key_indexes[key] = len(merged)
                merged.append(text)
            return merged

        def merge_near_duplicate_subtitle_segments(self, segments):
            merged = []
            for item in self.sorted_subtitle_segments(segments or []):
                if not merged:
                    merged.append(dict(item))
                    continue
                previous = merged[-1]
                if self.should_merge_subtitle_segments(previous, item):
                    previous["start_us"] = min(int(previous.get("start_us", 0) or 0), int(item.get("start_us", 0) or 0))
                    previous["end_us"] = max(int(previous.get("end_us", 0) or 0), int(item.get("end_us", 0) or 0))
                    previous["texts"] = self.merge_subtitle_text_candidates(previous.get("texts", []), item.get("texts", []))
                    continue
                merged.append(dict(item))
            return merged

        def smooth_subtitle_segment_timing(self, segments):
            items = [dict(item) for item in self.sorted_subtitle_segments(segments or [])]
            if not items:
                return []
            for item in items:
                item["start_us"] = max(0, int(item.get("start_us", 0) or 0))
                item["end_us"] = max(item["start_us"] + 1_000, int(item.get("end_us", 0) or 0))
            for index in range(len(items) - 1):
                previous = items[index]
                current = items[index + 1]
                gap_us = current["start_us"] - previous["end_us"]
                if 0 < gap_us <= self.subtitle_small_gap_bridge_us():
                    split_us = previous["end_us"] + gap_us // 2
                    previous["end_us"] = split_us
                    current["start_us"] = split_us
            min_duration_us = self.subtitle_min_display_duration_us()
            for index, item in enumerate(items):
                duration_us = item["end_us"] - item["start_us"]
                if duration_us >= min_duration_us:
                    continue
                need_us = min_duration_us - duration_us
                previous_end = items[index - 1]["end_us"] if index > 0 else 0
                next_start = items[index + 1]["start_us"] if index + 1 < len(items) else None
                left_room = max(item["start_us"] - previous_end, 0)
                right_room = max(next_start - item["end_us"], 0) if next_start is not None else need_us
                grow_left = min(left_room, need_us // 2)
                grow_right = min(right_room, need_us - grow_left)
                remaining = need_us - grow_left - grow_right
                if remaining > 0:
                    extra_left = min(left_room - grow_left, remaining)
                    grow_left += extra_left
                    remaining -= extra_left
                if remaining > 0 and next_start is None:
                    grow_right += remaining
                item["start_us"] = max(previous_end, item["start_us"] - grow_left)
                item["end_us"] = item["end_us"] + grow_right
            return items

        def has_chinese_text(self, text):
            return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))

        def is_subtitle_noise_text(self, text):
            text = unicodedata.normalize("NFKC", str(text or ""))
            text = text.replace("\x00", "").replace("\ufeff", "").replace("\ufffd", "")
            compact = re.sub(r"\s+", "", text)
            if not compact:
                return True
            if self.has_chinese_text(compact):
                return False
            if re.search(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af\u3040-\u30ff]", compact):
                return True
            if re.fullmatch(r"[\d\W_]+", compact, flags=re.UNICODE):
                return True
            if len(compact) <= 1:
                return True
            return False

        def collapse_subtitle_ocr_repeat_noise(self, text):
            text = str(text or "")
            if not text:
                return ""
            text = re.sub(r"加{2,}(?=入)", "加", text)
            text = re.sub(r"(?<=加)入{2,}(?=了?扫毒组)", "入", text)
            keep_repeated = set("哈呵嘿嘻啊呀哦噢嗯呃哎唉啦嘛喂哇哟不别")

            def collapse_match(match):
                char = match.group(1)
                if char in keep_repeated:
                    return match.group(0)
                return char

            return re.sub(r"([\u4e00-\u9fff])\1{3,}", collapse_match, text)

        def repair_common_subtitle_ocr_errors(self, text):
            text = str(text or "")
            if not text:
                return ""
            text = self.collapse_subtitle_ocr_repeat_noise(text)
            text = re.sub(r"干什[幺麽]", "干什么", text)
            text = re.sub(r"(?<![合补代])签什么(?![字名合同文件协议单条款约收据材料])", "干什么", text)
            text = re.sub(r"(?:千|赶|竿|杆)什么", "干什么", text)
            text = re.sub(r"(?<![一二两三四五六七八九十百千万零〇\d几数成上])千(?=[他她它你我咱俺])", "干", text)
            text = re.sub(r"(?<![一二两三四五六七八九十百千万零〇\d几数成上])千(?=掉|嘛|吗|活|事|完|过|起来|下去)", "干", text)
            text = re.sub(r"(?<!在)于什么(?=$|[？?！!，,。；;、\s])", "干什么", text)
            text = re.sub(r"(?<=[\u4e00-\u9fff])7(?=[\u4e00-\u9fff0-9\"'\u201c\u201d\u2018\u2019\u300a\u300b\uff08\uff09() ]|$)", "\u4e86", text)
            text = re.sub(r"(?<!自)己经(?=了|是|不|在|有|死|离|被|把|将|会|要|$)", "已经", text)
            text = re.sub(r"(?<!可)以经(?=了|是|不|在|有|死|离|被|把|将|会|要|$)", "已经", text)
            text = re.sub(r"(?<!黑)白两道", "黑白两道", text)
            text = re.sub(r"(?<=来回)拉拉(?=的日子|日子|的生活|生活|$)", "拉扯", text)
            text = re.sub(r"(?<=黑白两道来回)拉拉", "拉扯", text)
            replacements = (
                ("\u51e0\u5e73", "\u51e0\u4e4e"),
                ("7\u89e3", "\u4e86\u89e3"),
                ("\u4f60\u597d\u963f\u79cb", "\u4f60\u6551\u4e86\u963f\u79cb"),
                ("\u52a0\u516b\u4e86\u626b\u6bd2\u7ec4", "\u52a0\u5165\u4e86\u626b\u6bd2\u7ec4"),
                ("\u6df1\u516b\u8d29\u6bd2\u96c6\u56e2", "\u6df1\u5165\u8d29\u6bd2\u96c6\u56e2"),
                ("\u9000\u5feb\u8b66\u65b9", "\u5f88\u5feb\u8b66\u65b9"),
                ("\u914d\u542b\u9ed1\u67f4", "\u914d\u5408\u9ed1\u67f4"),
                ("\u5efa\u4e18", "\u5251\u79cb"),
                ("\u7ee2\u6bd2\u8b66\u5bdf", "\u7f09\u6bd2\u8b66\u5bdf"),
                ("\u7cbe\u795e\u8fd1\u5e73\u5d29\u6e0d", "\u7cbe\u795e\u8fd1\u4e4e\u5d29\u6e83"),
                ("\u653e\u5f03\u5e95\u884c\u52a8", "\u653e\u5f03\u5367\u5e95\u884c\u52a8"),
                ("\u6bd5\u7ade", "\u6bd5\u7adf"),
                ("\u7b5d\u593a", "\u4e89\u593a"),
                ("\u63a5\u671d\u7740", "\u63a5\u7740\u671d\u7740"),
                ("\u7537\u4eba\u7740\u62a2\u6765\u7684", "\u7537\u4eba\u62ff\u7740\u62a2\u6765\u7684"),
                ("\u963f\u5929\u8ba1\u5212\u6709\u53d8", "\u963f\u79cb\u8ba1\u5212\u6709\u53d8"),
                ("八面福", "八面佛"),
                ("叉去劝", "又去劝"),
                ("千什么", "干什么"),
                ("千嘛", "干嘛"),
                ("千吗", "干吗"),
                ("千掉", "干掉"),
                ("明自了", "明白了"),
                ("抗目", "抗日"),
                ("糯夫", "懦夫"),
                ("悔辱", "侮辱"),
                ("忠速", "忠谏"),
                ("兵速", "兵谏"),
                ("来回拉拉的日子", "来回拉扯的日子"),
                ("黑白两道来回拉拉", "黑白两道来回拉扯"),
                ("阿伟己经死了", "阿伟已经死了"),
                ("己经死了", "已经死了"),
                ("入了扫毒组", "加入了扫毒组"),
                ("深八贩毒集团", "深入贩毒集团"),
                ("警方对追群", "警方对这群"),
                ("自已", "自己"),
                ("高后强", "高启强"),
                ("高后盛", "高启盛"),
                ("高后", "高启"),
                ("终干", "终于"),
                ("由干", "由于"),
                ("无法柜绝", "无法拒绝"),
                ("柜绝", "拒绝"),
                ("快择", "选择"),
                ("刑满程放", "刑满释放"),
                ("热泪盈腿", "热泪盈眶"),
                ("心理包", "心理包袱"),
                ("女会对你", "才会对你"),
                ("快恩图报", "感恩图报"),
                ("明自大嫂", "明白大嫂"),
                ("追不及待", "迫不及待"),
                ("面对闺蜜的瑞测", "面对闺蜜的揣测"),
                ("赶往酒店尊守", "赶往酒店蹲守"),
                ("子承交业", "子承父业"),
                ("卑微气求", "卑微乞求"),
                ("实在憨不住", "实在绷不住"),
                ("彻底暴漏", "彻底暴露"),
                ("于凤至楼在怀里", "于凤至搂在怀里"),
                ("个个好吉非劝我留下", "个个好言相劝我留下"),
                ("好吉非劝", "好言相劝"),
                ("照这么大家一魂", "照这么大家一说"),
                ("我还得卡", "我还得干"),
                ("若有货能", "若有贤能"),
                ("张学良这个损神", "张学良这个损种"),
                ("脑袭回来", "脑袋回来"),
                ("拦佳", "拦住"),
                ("开会码", "开会吗"),
                ("堆去收复", "谁去收复"),
                ("艺个郭鬼子", "一个郭鬼子"),
                ("张字良", "张学良"),
                ("张穴良", "张学良"),
                ("张学粱", "张学良"),
                ("蒋介句", "蒋介石"),
                ("蒋个石", "蒋介石"),
                ("我儿豁", "我儿砸"),
                ("指向了VES", "指向了YES"),
            )
            for wrong, right in replacements:
                text = text.replace(wrong, right)
            text = self.collapse_subtitle_ocr_repeat_noise(text)
            return self.clean_wash_line_spacing(text)

        def strip_subtitle_language_prefix(self, text):
            text = str(text or "").strip()
            if not text:
                return ""
            language_words = (
                "中文",
                "简体中文",
                "繁体中文",
                "国语",
                "普通话",
                "粤语",
                "英文",
                "英语",
                "法语",
                "法詞",
                "法词",
                "日语",
                "韩语",
                "德语",
                "俄语",
                "西班牙语",
                "葡萄牙语",
                "意大利语",
                "泰语",
                "越南语",
                "阿拉伯语",
            )
            language_pattern = "|".join(map(re.escape, sorted(language_words, key=len, reverse=True)))
            prefix_pattern = rf"^[\s\[\]【】()（）<>《》]*\s*(?:{language_pattern})\s*[\])）】>:：、,，.。;\-_/\\|]+\s*"
            loose_prefix_pattern = rf"^[\s\[\]【】()（）<>《》]*\s*(?:法詞|法词)(?=[不是没无要在有你我他她它这那一二三四五六七八九十\dA-Za-z])"
            previous = None
            while previous != text:
                previous = text
                text = re.sub(prefix_pattern, "", text, count=1, flags=re.IGNORECASE).strip()
                text = re.sub(loose_prefix_pattern, "", text, count=1, flags=re.IGNORECASE).strip()
            return text

        def clean_subtitle_dialogue_marker_text(self, text):
            text = str(text or "").strip()
            match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", text)
            if not match:
                return None
            role, content = match.groups()
            if re.search(r"\d{1,2}:\d{2}", role):
                return None
            role = self.strip_dialogue_marker_word(role)
            content = content.lstrip()
            for word in ("台词", "对白"):
                if content.startswith(word):
                    content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                    break
            body = self.clean_subtitle_ocr_text(content) if content else ""
            if not body:
                return ""
            if self.is_unknown_dialogue_role(role):
                return body
            return f"[{role}]{body}"

        def clean_subtitle_ocr_text(self, text):
            original = unicodedata.normalize("NFKC", str(text or ""))
            if not original:
                return ""
            had_foreign_noise = bool(re.search(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af\u3040-\u30ff]", original))
            text = html.unescape(original)
            text = text.replace("\x00", "").replace("\ufeff", "").replace("\ufffd", "")
            text = re.sub(r"[\u200b-\u200f\u202a-\u202e\u2060]", "", text)
            text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
            text = self.clean_wash_line_spacing(text)
            text = self.strip_subtitle_language_prefix(text)
            marker_text = self.clean_subtitle_dialogue_marker_text(text)
            if marker_text is not None:
                return marker_text
            if self.is_subtitle_noise_text(text):
                return ""
            if self.has_chinese_text(text):
                text = re.sub(
                    r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af\u3040-\u30ff]+[0-9A-Za-z|/\\\[\]{}()+:：;；,.，。!?！？~\-]*",
                    "",
                    text,
                )
            text = re.sub(r"^[\s|/\\\[\]{}()（）<>《》+~\-_:：;；,.，。!?！？]+", "", text)
            text = re.sub(r"[\s|/\\\[\]{}()（）<>《》+~\-_:：;；,.，。!?！？]+$", "", text)
            text = self.repair_common_subtitle_ocr_errors(text)
            if had_foreign_noise and len(re.findall(r"[\u4e00-\u9fff]", text)) <= 1:
                return ""
            if self.is_subtitle_noise_text(text):
                return ""
            return text

        def prune_subtitle_noise_texts(self, texts):
            cleaned = []
            seen = set()
            for raw_text in texts or []:
                for part in str(raw_text or "").splitlines():
                    text = self.clean_subtitle_ocr_text(part)
                    if not text:
                        continue
                    key = self.normalize_subtitle_line(text)
                    if key in seen:
                        continue
                    seen.add(key)
                    cleaned.append(text)
            return cleaned

        def normalize_subtitle_segment(self, subtitle):
            if not isinstance(subtitle, dict):
                subtitle = {}
            texts = self.prune_subtitle_noise_texts(subtitle.get("texts", []) or [])
            return {
                "start_us": int(subtitle.get("start_us", 0) or 0),
                "end_us": int(subtitle.get("end_us", 0) or 0),
                "texts": texts,
            }

        def clean_subtitle_payload_line(self, line):
            line = str(line or "").strip()
            if not line:
                return ""
            match = re.match(r"^(\[[^\]]+\]\s*)(.*)$", line)
            if match:
                body = self.clean_subtitle_ocr_text(match.group(2))
                return f"{match.group(1)}{body}" if body else ""
            return self.clean_subtitle_ocr_text(line)

        def normalize_imported_script_text(self, text):
            return self.build_plain_subtitle_text([], text)

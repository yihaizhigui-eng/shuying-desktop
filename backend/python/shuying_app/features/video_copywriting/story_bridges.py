# -*- coding: utf-8 -*-
"""Scene bridge evidence for smoother movie-commentary writing."""

from __future__ import annotations

import re


class VideoCopywritingStoryBridgesMixin:
    def normalize_video_copywriting_bridge_piece(self, text, limit=92):
        text = re.sub(r"\s+", " ", str(text or "")).strip(" ；;，,。")
        text = re.sub(r"^\d{1,3}\.\s*", "", text)
        text = re.sub(r"^\[[^\]]+\]\s*", "", text)
        text = re.sub(
            r"(?:画面时长|解说重点|同段细节顺序|文字/字幕锚点|可用原声段|场面锚点|讲法|节奏|画面锚点|剪辑参考|文字锚点)\s*[=：:]\s*",
            "",
            text,
        )
        if not text:
            return ""
        if len(text) > int(limit or 92):
            return text[: int(limit or 92) - 1].rstrip(" ；;，,") + "…"
        return text

    def extract_video_copywriting_scene_units_for_bridge(self, evidence_text, max_units=120):
        text = str(evidence_text or "").strip()
        if not text:
            return []
        units = []
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", str(raw or "")).strip()
            if not line:
                continue
            match = re.match(r"^(?P<idx>\d{1,3})\.\s*\[(?P<time>[^\]]+)\]\s*(?P<body>.+)$", line)
            if match:
                body = match.group("body")
                body_main = re.split(
                    r"(?:讲法|可用原声|可插原声|画面锚点|剪辑锚点|剪辑参考|文字锚点|节奏)\s*[=：:]",
                    body,
                    maxsplit=1,
                )[0]
                parts = [part.strip() for part in re.split(r"[；;。]\s*", body) if part.strip()]
                focus = body_main.strip() or (parts[0] if parts else body)
                detail = ""
                for part in parts[1:]:
                    if part.startswith(("场面锚点=", "解说重点=", "同段细节顺序=", "画面锚点：", "剪辑参考：", "讲法：")):
                        detail = re.split(r"[=：:]", part, maxsplit=1)[-1].strip()
                        break
                units.append(
                    {
                        "time": match.group("time"),
                        "text": self.normalize_video_copywriting_bridge_piece(focus, 92),
                        "detail": self.normalize_video_copywriting_bridge_piece(detail, 120),
                    }
                )
                if len(units) >= int(max_units or 120):
                    break
                continue
            match = re.match(r"^\[(?P<time>\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)[^\]]+)\]\s*(?P<body>.+)$", line)
            if match and len(units) < int(max_units or 120):
                body = "；".join(part.strip() for part in match.group("body").split("|")[:2] if part.strip())
                units.append(
                    {
                        "time": match.group("time"),
                        "text": self.normalize_video_copywriting_bridge_piece(body, 100),
                        "detail": "",
                    }
                )
        cleaned = []
        seen = set()
        for index, unit in enumerate(units):
            key = re.sub(r"[^\w\u4e00-\u9fff]", "", unit.get("text", ""))
            if not key and unit.get("text"):
                key = f"unit-{index}"
            if not key or key in seen:
                continue
            seen.add(key)
            cleaned.append(unit)
        return cleaned[: int(max_units or 120)]

    def infer_video_copywriting_bridge_reason(self, previous, current):
        previous_text = "".join(str(previous.get(key) or "") for key in ("text", "detail"))
        current_text = "".join(str(current.get(key) or "") for key in ("text", "detail"))
        emotion = r"(绝望|崩溃|愤怒|失望|害怕|无力|失控|沉默|流泪|痛苦|后悔)"
        time_place = r"(雨夜|晚上|夜里|多年|几天后|第二天|与此同时|另一边|回到|来到|办公室|医院|学校|警局|街头|车里|房间|现场)"
        action = r"(拦下|找上|赶到|冲进|来到|决定|公开|合作|追|对峙|谈判|抓|查|离开|签下|报警|发现|确认)"
        if re.search(emotion, previous_text) and re.search(time_place + "|" + action, current_text):
            return "先承接上一场人物情绪，再交代他为什么走向下一场行动"
        if re.search(time_place, current_text):
            return "先用一句短桥接交代时间或地点变化，别硬切"
        previous_names = set(re.findall(r"\[([^\]\n]{2,8})\]", previous_text))
        current_names = set(re.findall(r"\[([^\]\n]{2,8})\]", current_text))
        if previous_names and current_names and not previous_names.intersection(current_names):
            return "先交代主线为什么切到新人或新地点，再进入新画面"
        if re.search(r"(发现|知道|明白|意识到|看见|听到|收到|确认)", previous_text) and re.search(action, current_text):
            return "把上一场发现转成下一场行动动机"
        if re.search(r"(另一边|与此同时|这边)", current_text):
            return "主线切换前先垫一句局势变化"
        return "按因果需要把上一场结果自然推到下一场开端，不设固定桥接句数"

    def build_video_copywriting_scene_bridge_track(self, evidence_text, max_items=80):
        text = str(evidence_text or "").strip()
        if not text or "场景桥接轨：" in text:
            return ""
        units = self.extract_video_copywriting_scene_units_for_bridge(text, max_units=max_items + 8)
        if len(units) < 2:
            return ""
        lines = ["场景桥接轨："]
        for index in range(1, min(len(units), int(max_items or 80) + 1)):
            previous = units[index - 1]
            current = units[index]
            reason = self.infer_video_copywriting_bridge_reason(previous, current)
            previous_text = previous.get("detail") or previous.get("text") or ""
            current_text = current.get("detail") or current.get("text") or ""
            if not previous_text or not current_text:
                continue
            lines.append(
                f"{index:03d}. 上一场：{previous_text}；下一场：{current_text}；桥接要求：{reason}；长度：默认一句，重大情绪转折可两句。"
            )
        return "\n".join(lines).strip() if len(lines) > 1 else ""


    def log_video_copywriting_scene_bridge_warnings(self, text, chat_context=None, max_warnings=8):
        _ = chat_context
        current = str(text or "").strip()
        if not current:
            return []
        lines = [line.strip() for line in current.splitlines() if str(line or "").strip()]
        warnings = []
        emotion_tail = re.compile(r"(绝望|崩溃|愤怒|失望|无力|失控|沉默|流泪|痛苦)[。！？?]?$")
        hard_head = re.compile(r"^(?:雨夜|夜里|晚上|第二天|与此同时|另一边|回到|来到|转眼|几天后|多年后)")
        for index in range(len(lines) - 1):
            left = lines[index]
            right = lines[index + 1]
            if not left or not right or left.startswith("[") or right.startswith("["):
                continue
            if emotion_tail.search(left) and hard_head.search(right):
                warnings.append(f"第 {index + 1} 行附近：情绪句后直接切到“{right[:28]}”，建议加一句桥接。")
            elif re.search(r"(发现|知道|明白|意识到)[^。！？?]{0,16}[。！？?]?$", left) and hard_head.search(right):
                warnings.append(f"第 {index + 1} 行附近：发现/认知后直接切场，建议补行动动机。")
            if len(warnings) >= int(max_warnings or 8):
                break
        if warnings:
            try:
                self.append_backend_log("场景桥接本地检测提示：" + "；".join(warnings), level="WARN")
            except Exception:
                pass
        return warnings

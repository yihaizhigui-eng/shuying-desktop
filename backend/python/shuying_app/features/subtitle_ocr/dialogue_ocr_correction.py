# -*- coding: utf-8 -*-
"""Subtitle OCR AI correction and semantic guard helpers."""

from __future__ import annotations

import concurrent.futures
import difflib
import json
import math
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox

from .output_length_budget import subtitle_line_output_length_contract

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_ocr_correction_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle dialogue export dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleDialogueOcrCorrectionMixin:
    COMMON_SUBTITLE_OCR_CONFUSABLES = {
        ("千", "干"),
        ("干", "千"),
        ("目", "日"),
        ("日", "目"),
        ("自", "白"),
        ("白", "自"),
    }

    def normalize_subtitle_line(self, line):
        line = re.sub(r"[\s　]+", "", str(line or ""))
        line = re.sub(r"[，。！？、,.!?;；:：\"“”'‘’（）()【】\[\]《》<>—-]", "", line)
        return line.lower()

    def get_subtitle_auto_correction_model(self):
        try:
            self.ai_api_settings = self.ai_api.load()
            provider = self.get_active_ai_provider_settings()
            if not provider.get("api_key"):
                return ""
            if provider.get("api_type") != "litellm" and not provider.get("base_url"):
                return ""
            return self.resolve_ai_runtime_model(self.dialogue_model_var.get().strip(), provider)
        except Exception:
            return ""

    def correct_subtitle_lines_with_ai(self, lines, selected_model, generation=None):
        lines = [self.clean_subtitle_ocr_text(line) for line in (lines or [])]
        lines = [line for line in lines if line]
        if not lines:
            return []
        api = AggregateAIAPI(AI_SETTINGS_PATH)
        chunks = self.split_subtitle_dialogue_marker_lines(lines, max_lines=100, max_chars=3200)
        total = len(chunks)
        if total <= 0:
            return lines
        self.schedule_subtitle_correction_status(0, total)
        workers = max(1, min(3, total))
        if workers == 1:
            corrected = []
            for index, chunk in enumerate(chunks, 1):
                if self.is_subtitle_task_cancelled(generation):
                    return lines
                corrected.extend(self.call_subtitle_ocr_correction_ai_safe(api, chunk, selected_model))
                self.schedule_subtitle_correction_status(index, total)
            return self.sanitize_subtitle_ocr_corrections(lines, corrected) if len(corrected) == len(lines) else lines

        results = [None] * total
        completed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            future_map = {
                executor.submit(self.call_subtitle_ocr_correction_ai_safe, api, chunk, selected_model): index
                for index, chunk in enumerate(chunks)
            }
            for future in concurrent.futures.as_completed(future_map):
                if self.is_subtitle_task_cancelled(generation):
                    return lines
                index = future_map[future]
                try:
                    results[index] = future.result()
                except Exception:
                    results[index] = chunks[index]
                completed += 1
                self.schedule_subtitle_correction_status(completed, total)
        corrected = []
        for index, chunk in enumerate(chunks):
            part = results[index] or chunk
            if len(part) != len(chunk):
                part = chunk
            corrected.extend(part)
        if len(corrected) != len(lines):
            return lines
        return self.sanitize_subtitle_ocr_corrections(lines, corrected)

    def schedule_subtitle_correction_status(self, completed, total):
        try:
            ratio = 0.80 + 0.08 * (completed / max(total, 1))
            stage_percent = max(0, min(99, int(math.floor((completed / max(total, 1)) * 100))))
            self.after(
                0,
                lambda completed=completed, total=total, ratio=ratio, stage_percent=stage_percent: self.set_subtitle_stage_progress(
                    f"AI 正在自动校正字幕 {completed}/{total}",
                    ratio,
                    status_text=f"AI校正 {completed}/{total}",
                    color="#ffd863",
                    display_text=f"{stage_percent}%",
                ),
            )
        except tk.TclError:
            pass

    def call_subtitle_ocr_correction_ai_safe(self, api, lines, selected_model):
        try:
            corrected = self.call_subtitle_ocr_correction_ai(AIManager(api), lines, selected_model)
            if len(corrected) != len(lines):
                return list(lines)
            return self.sanitize_subtitle_ocr_corrections(lines, corrected)
        except Exception:
            return list(lines)

    def call_subtitle_ocr_correction_ai(self, ai, lines, selected_model):
        prompt = self.build_subtitle_ocr_correction_prompt(lines)
        output_length_contract = subtitle_line_output_length_contract(
            lines,
            task_kind="subtitle_ocr_correction",
            source="subtitle_ocr_correction_lines",
        )
        response = ai.chat(
            [
                {"role": "system", "content": "你是影视硬字幕 OCR 自动校正器。只修明显 OCR 错字，不改写字幕。"},
                {"role": "user", "content": prompt},
            ],
            retries=1,
            retry_delays=(2.0,),
            temperature=0.0,
            model=selected_model,
            task_kind="subtitle_ocr",
            output_length_contract=output_length_contract,
        )
        raw = ai.api.extract_text(response)
        return self.parse_subtitle_ocr_correction_result(raw, lines)

    def build_subtitle_ocr_correction_prompt(self, lines):
        numbered = "\n".join(f"{index:03d}\t{line}" for index, line in enumerate(lines, 1))
        source_hint = Path(self.current_ocr_video or self.video_path.get() or "").stem or "未填写"
        return f"""请自动修正下面影视硬字幕 OCR 文本中的明显识别错字。

影片/文件信息：{source_hint}

严格规则：
1. 只修 OCR 错字、漏识别造成的明显错词、形近字错误；不要润色，不要改写，不要扩写。
2. 保持每一行的原意、口吻和行数不变；禁止合并、拆分、删除任意一行。
3. 不要添加角色名，不要添加解释，不要输出标题。
4. 如果某行无法确定，保持原文。
5. 可以根据上下文修正明显不通顺的 OCR 错词，例如“来回拉拉的日子”应修为“来回拉扯的日子”。
6. 禁止仅凭上下文或剧情常识改动语义核心词：人名、角色名、数字、时间、亲属关系、身份称谓、人称代词、性别称谓都必须保留原文。
7. 特别禁止互改“儿子/女儿”“他/她”“哥哥/姐姐/弟弟/妹妹”“爸爸/妈妈”等词；如果怀疑这类词不对，也必须保留原文。

输出格式：
只输出代码块。代码块内每行保持“序号 + Tab + 修正后的字幕”，序号必须与输入一致。

待校正字幕：
{numbered}
"""

    def parse_subtitle_ocr_correction_result(self, raw, original_lines):
        text = str(raw or "").strip()
        match = re.search(r"```(?:txt|text|json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
        if match:
            text = match.group(1).strip()
        mapped = {}
        loose_lines = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            number_match = re.match(r"^0*(\d+)\s*[\t .、:：\-]+\s*(.+)$", line)
            if number_match:
                index = int(number_match.group(1))
                body = self.clean_subtitle_ocr_text(number_match.group(2))
                if body:
                    mapped[index] = body
                continue
            loose_lines.append(self.clean_subtitle_ocr_text(line))
        if mapped:
            result = []
            for index, original in enumerate(original_lines, 1):
                result.append(mapped.get(index) or self.clean_subtitle_ocr_text(original))
            return result
        loose_lines = [line for line in loose_lines if line]
        if len(loose_lines) == len(original_lines):
            return loose_lines
        return [self.clean_subtitle_ocr_text(line) for line in original_lines]

    def sanitize_subtitle_ocr_corrections(self, original_lines, corrected_lines):
        safe_lines = []
        for original, corrected in zip(original_lines or [], corrected_lines or []):
            original_text = self.clean_subtitle_ocr_text(original)
            corrected_text = self.clean_subtitle_ocr_text(corrected)
            if not corrected_text:
                safe_lines.append(original_text)
                continue
            if self.is_safe_subtitle_ocr_correction(original_text, corrected_text):
                safe_lines.append(corrected_text)
            else:
                safe_lines.append(original_text)
        if len(safe_lines) != len(original_lines or []):
            return [self.clean_subtitle_ocr_text(line) for line in (original_lines or [])]
        return safe_lines

    def is_safe_subtitle_ocr_correction(self, original, corrected):
        original_norm = self.normalize_subtitle_line(original)
        corrected_norm = self.normalize_subtitle_line(corrected)
        if original_norm == corrected_norm:
            return True
        if not original_norm or not corrected_norm:
            return False
        if self.get_subtitle_semantic_guard_signature(original_norm) != self.get_subtitle_semantic_guard_signature(corrected_norm):
            return False
        confusable_only_change = self.is_common_subtitle_ocr_confusable_change(original_norm, corrected_norm)
        if self.subtitle_correction_touches_protected_chars(original_norm, corrected_norm) and not confusable_only_change:
            return False
        similarity = difflib.SequenceMatcher(None, original_norm, corrected_norm, autojunk=False).ratio()
        min_similarity = 0.60 if confusable_only_change and len(original_norm) <= 8 else 0.72
        if similarity < min_similarity:
            return False
        original_len = max(len(original_norm), 1)
        if abs(len(corrected_norm) - len(original_norm)) / original_len > 0.45:
            return False
        return True

    def is_common_subtitle_ocr_confusable_change(self, original_norm, corrected_norm):
        if not original_norm or not corrected_norm or len(original_norm) != len(corrected_norm):
            return False
        matcher = difflib.SequenceMatcher(None, original_norm, corrected_norm, autojunk=False)
        changed = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            if tag != "replace" or (i2 - i1) != (j2 - j1):
                return False
            changed.extend(zip(original_norm[i1:i2], corrected_norm[j1:j2]))
        return bool(changed) and all(pair in self.COMMON_SUBTITLE_OCR_CONFUSABLES for pair in changed)

    def get_subtitle_semantic_guard_signature(self, text):
        text = str(text or "")
        protected_terms = (
            "儿子",
            "女儿",
            "孩子",
            "老婆",
            "老公",
            "妻子",
            "丈夫",
            "爸爸",
            "妈妈",
            "父亲",
            "母亲",
            "哥哥",
            "姐姐",
            "弟弟",
            "妹妹",
            "大哥",
            "小弟",
            "女婿",
            "儿媳",
            "男人",
            "女人",
            "男孩",
            "女孩",
            "男子",
            "女子",
            "警察",
            "毒枭",
            "卧底",
            "人质",
        )
        signature = []
        for term in protected_terms:
            count = text.count(term)
            if count:
                signature.append((term, count))
        for match in re.finditer(r"\d+(?:[.点]\d+)?|[零〇一二两三四五六七八九十百千万亿]+", text):
            signature.append((f"num:{match.group(0)}", 1))
        for match in re.finditer(r"阿[\u4e00-\u9fff]{1,3}|[\u4e00-\u9fff]{1,4}(?:哥|姐|叔|爷|佛|sir|警官)", text, flags=re.IGNORECASE):
            signature.append((f"name:{match.group(0).lower()}", 1))
        return tuple(sorted(signature))

    def subtitle_correction_touches_protected_chars(self, original_norm, corrected_norm):
        protected_chars = set("男女儿子他她它你我咱俺您父母爸妈哥姐弟妹夫妻公婆爷奶叔伯婶警匪毒官年月日岁个只位零〇一二两三四五六七八九十百千万亿0123456789")
        matcher = difflib.SequenceMatcher(None, original_norm, corrected_norm, autojunk=False)
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                continue
            changed = original_norm[i1:i2] + corrected_norm[j1:j2]
            if any(char in protected_chars for char in changed):
                return True
        return False

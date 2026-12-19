# -*- coding: utf-8 -*-
"""Video copywriting AI text cleanup and issue helpers."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)

_deps = {}


def configure_ai_output_cleaning_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting AI output dependency not configured: {name}")
    return value



def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingAIOutputCleaningMixin:
    def clean_video_copywriting_ai_text(self, text, rating_context=None):
        text = str(text or "").strip()
        if not text:
            return ""
        text = re.sub(r"^```(?:txt|text|markdown)?\s*", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"\s*```$", "", text).strip()
        case_label_pattern = r"(?:第[一二三四五六七八九十百千万\d]+个?案例|案例[一二三四五六七八九十百千万\d]+|第[一二三四五六七八九十百千万\d]+段|方案[一二三四五六七八九十百千万\d]+|示例[一二三四五六七八九十百千万\d]*)"
        text = re.sub(rf"(?m)^\s*{case_label_pattern}\s*[:：。.]?\s*$\n?", "", text).strip()
        text = re.sub(rf"([。！？!?])\s*{case_label_pattern}\s*[:：。.]?\s*", r"\1\n", text).strip()
        leading_patterns = (
            r"^我会.*?(?:。|\n)",
            r"^我先.*?(?:。|\n)",
            r"^先把.*?(?:。|\n)",
            r"^先处理.*?(?:。|\n)",
            r"^先校准.*?(?:。|\n)",
            r"^下面是.*?(?:。|\n)",
            r"^以下是.*?(?:。|\n)",
            r"^根据.*?识别.*?(?:。|\n)",
            r"^这是一篇.*?(?:文案|稿件).*?(?:\n\s*\n|$)",
            r"^为了尽可能满足.*?(?:文案|稿件).*?(?:\n\s*\n|$)",
            r"^好的[，,。]\s*",
            r"^好的老板[！!，,。]?\s*.*?(?:\n|$)",
            r"^好嘞老板[，,。！!]?\s*.*?(?:\n|$)",
            r"^收到[！!，,。]?\s*老板[，,。]?\s*.*?(?:\n|$)",
            r"^收到[！!，,。]?\s*.*?指令.*?(?:\n|$)",
            r"^老板[，,。]?\s*.*?(?:请您|文案|正文|审阅|查收).*?(?:\n|$)",
        )
        changed = True
        while changed:
            changed = False
            for pattern in leading_patterns:
                next_text = re.sub(pattern, "", text, count=1, flags=re.IGNORECASE | re.DOTALL).strip()
                if next_text != text:
                    text = next_text
                    changed = True
        start_matches = []
        for pattern in (
            r"恭喜你.{0,80}刷到",
            r"这个男人",
            r"这个女人",
            r"你敢信",
            r"你能想象",
            r"试想一下",
            r"故事(?:开场|一开场|先|从|回到|发生在)",
            r"时间(?:回到|来到|倒回)",
            r"^\[[^\]]{1,12}\]",
        ):
            match = re.search(pattern, text)
            if match:
                start_matches.append(match.start())
        if start_matches:
            first = min(start_matches)
            prefix = text[:first]
            if 0 < first < 1000 and re.search(r"(老板|指令|文案|正文|审阅|查收|如下|部分|版本|抱歉|收到)", prefix):
                text = text[first:].strip()
        text = re.sub(r"(?m)^\s*(?:---|\*\*\*)\s*$\n?", "", text).strip()
        text = re.sub(r"(?m)^\s*#{1,6}\s+.*$", "", text).strip()
        text = re.sub(
            r"(?m)^\s*(?:标题|封面文案|三秒开头钩子|本集核心矛盾|剧情范围|原声对白占比预估|增量解说占比预估)\s*[:：].*$",
            "",
            text,
        ).strip()
        text = self.clean_video_copywriting_forbidden_screen_phrases(text)
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text)
        if hasattr(self, "normalize_video_copywriting_dialogue_line_markup"):
            text = self.normalize_video_copywriting_dialogue_line_markup(text)
        return self.normalize_movie_rating_claims(text, rating_context) if rating_context is not None else text

    def is_video_copywriting_internal_process_reply(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return True
        process_markers = (
            "我先把", "我先处理", "我先校准", "我会先", "先把通篇", "逐段校准",
            "角色标记逐段", "再检查后文", "修正不明显的统称", "正在修正",
        )
        if any(marker in compact for marker in process_markers):
            return True
        if self.count_video_copywriting_script_chars(compact) < 120 and re.search(r"(我先|我会|先把|正在|校准|检查|修正)", compact):
            return True
        return False

    def describe_video_copywriting_ai_issue(self, payload, fallback="接口临时波动，已自动降级处理。"):
        text = redact_ai_secret(str(payload or "")).strip()
        compact = re.sub(r"\s+", " ", text).lower()
        if any(marker in compact for marker in ("cloudflare", "origin web server", "invalid or incomplete response", "502", "bad gateway")):
            return fallback
        if not text:
            return fallback
        return text[:160]

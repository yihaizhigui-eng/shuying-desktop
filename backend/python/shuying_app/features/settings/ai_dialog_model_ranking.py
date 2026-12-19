# -*- coding: utf-8 -*-
"""AI model vendor grouping and compact UI option ranking."""

from __future__ import annotations

import re

from shuying_app.features.settings import ai_dialog_model_config as config


class AISettingsDialogModelRankingMixin:
    def get_ai_model_vendor_key_for_ui(self, model):
        normalized = str(model or "").lower().replace("_", "-").strip()
        vendor_markers = (
            ("openai", ("gpt-", "chatgpt", "o1", "o3", "o4", "openai")),
            ("anthropic", ("claude", "anthropic")),
            ("google", ("gemini", "gemin", "google")),
            ("deepseek", ("deepseek",)),
            ("qwen", ("qwen", "qwq", "qvq", "tongyi", "dashscope")),
            ("doubao", ("doubao", "seed-", "volc", "huoshan")),
            ("zhipu", ("glm", "chatglm", "zhipu")),
            ("moonshot", ("kimi", "moonshot")),
            ("xai", ("grok", "xai")),
            ("tencent", ("hunyuan", "tencent")),
            ("baidu", ("ernie", "wenxin", "baidu")),
            ("minimax", ("minimax", "abab")),
            ("xunfei", ("spark", "xunfei")),
            ("01-ai", ("yi-", "yi.", "01-ai", "lingyi")),
            ("baichuan", ("baichuan",)),
            ("sense", ("sensenova", "sensechat")),
            ("stepfun", ("step-", "stepfun")),
            ("meta", ("llama",)),
            ("mistral", ("mistral", "mixtral", "pixtral")),
        )
        for vendor, markers in vendor_markers:
            if any(marker in normalized for marker in markers):
                return vendor
        prefix = normalized.split("/", 1)[0].split(":", 1)[0].split("-", 1)[0].strip()
        return prefix or "other"

    def score_ai_model_ui_recency(self, model):
        normalized = str(model or "").lower().replace("_", "-").strip()
        score = 0
        if "latest" in normalized:
            score += 100000
        if "stable" in normalized:
            score += 3000
        if "pro" in normalized:
            score += 1800
        if "max" in normalized:
            score += 1600
        if "ultra" in normalized:
            score += 1400
        if "flash" in normalized:
            score += 900
        if "turbo" in normalized:
            score += 800
        if "preview" in normalized:
            score -= 600
        if "deprecated" in normalized or "legacy" in normalized:
            score -= 10000
        for year, month, day in re.findall(r"(20\d{2})[-/.]?(\d{2})[-/.]?(\d{2})", normalized):
            score += int(year) * 10000 + int(month) * 100 + int(day)
        for year, month in re.findall(r"(20\d{2})[-/.]?(\d{2})(?!\d)", normalized):
            score += int(year) * 10000 + int(month) * 100
        version_numbers = []
        for version in re.findall(r"(?<!\d)(\d+(?:[.-]\d+){0,3})(?!\d)", normalized):
            parts = [int(part) for part in re.findall(r"\d+", version)]
            if parts:
                if parts[0] >= 1000:
                    continue
                if len(parts) == 1 and parts[0] >= 100:
                    continue
                version_numbers.append(sum(part * (100 ** max(0, 3 - index)) for index, part in enumerate(parts[:4])))
        if version_numbers:
            score += max(version_numbers)
        return score

    def compact_video_copywriting_ui_model_options(
        self,
        options,
        preferred=(),
        per_vendor_limit=None,
    ):
        allowed = [
            item
            for item in config.split_internal_model_options(options or [])
            if config.is_real_ai_model_option(item)
        ]
        sorted_allowed = sorted(
            enumerate(allowed),
            key=lambda item: (
                self.get_ai_model_vendor_key_for_ui(item[1]),
                -self.score_ai_model_ui_recency(item[1]),
                item[0],
            ),
        )
        sorted_allowed = [model for _index, model in sorted_allowed]
        visible = []

        def add(model, force=False):
            model = str(model or "").strip()
            if not model or model not in allowed or model in visible:
                return
            visible.append(model)

        for model in preferred or ():
            add(model, force=True)
        for model in sorted_allowed:
            add(model)
        return visible

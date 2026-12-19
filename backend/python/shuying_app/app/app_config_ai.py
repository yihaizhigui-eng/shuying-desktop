# -*- coding: utf-8 -*-
"""AI provider path and model filtering constants."""

from __future__ import annotations

DEFAULT_AGGREGATOR_CHAT_PATH = "/chat/completions"
DEFAULT_AGGREGATOR_RESPONSES_PATH = "/responses"
DEFAULT_AGGREGATOR_MODELS_PATH = "/models"
DIALOGUE_MODEL_PLACEHOLDER = "自动"
VIDEO_COPYWRITING_AUTO_FAST_MODEL = "自动选择最快视觉模型"
VIDEO_COPYWRITING_JIYING_DEFAULT_VISION_MODELS = (
    "gemini-4-argon",
    "gemini-3.8-flash",
    "gemini-3-flash-preview",
    "gemini-3.1-pro-preview",
)
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = "自动选择模型"
VIDEO_COPYWRITING_VISION_MODEL_PLACEHOLDER = "未识别到视觉模型"
DEFAULT_DIALOGUE_MODEL = DIALOGUE_MODEL_PLACEHOLDER
AI_NON_CHAT_MODEL_MARKERS = (
    "embedding",
    "rerank",
    "moderation",
    "tts",
    "whisper",
    "audio",
    "speech",
    "gpt-image",
    "qwen-image",
    "nano-banana",
    "dall-e",
    "stable-diffusion",
    "midjourney",
    "sdxl",
    "imagen",
    "flux",
    "sora",
)
VIDEO_COPYWRITING_EXCLUDED_MODEL_MARKERS = AI_NON_CHAT_MODEL_MARKERS + (
    "deepseek",
)

# Image-generation models are selectable in the dedicated AI conversation
# picker, but cannot be used by text-writing, subtitle, or video-recognition
# workflows. Keep this capability separate from the broader non-chat list so
# the AI conversation catalogue can still expose them.
AI_IMAGE_GENERATION_MODEL_MARKERS = (
    "gpt-image",
    "qwen-image",
    "nano-banana",
    "dall-e",
    "stable-diffusion",
    "midjourney",
    "sdxl",
    "imagen",
    "flux",
)

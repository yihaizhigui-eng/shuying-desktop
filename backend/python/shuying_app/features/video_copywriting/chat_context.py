# -*- coding: utf-8 -*-
"""Video copywriting chat context, memory, and model candidate helpers."""

from __future__ import annotations

import time

from shuying_app.features.video_copywriting.source_identity import (
    build_video_copywriting_source_identity,
    is_video_copywriting_placeholder_title,
)

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_ASSISTANT_CHARS = 2200
VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_USER_CHARS = 900
VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_ASSISTANT_CHARS = 5200
VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_TURNS = 2
VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_USER_CHARS = 1400
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = ""
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = ""


def configure_video_copywriting_chat_context_dependencies(**deps):
    global VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_ASSISTANT_CHARS, VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_USER_CHARS, VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_ASSISTANT_CHARS, VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_TURNS, VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_USER_CHARS, VIDEO_COPYWRITING_CHAT_MEMORY_TURNS, VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION
    _deps.update(deps)
    VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_ASSISTANT_CHARS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_ASSISTANT_CHARS", VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_ASSISTANT_CHARS)
    VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_USER_CHARS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_USER_CHARS", VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_USER_CHARS)
    VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_ASSISTANT_CHARS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_ASSISTANT_CHARS", VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_ASSISTANT_CHARS)
    VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_TURNS)
    VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_USER_CHARS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_USER_CHARS", VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_USER_CHARS)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get("VIDEO_COPYWRITING_CHAT_MEMORY_TURNS", VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER = deps.get("VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER", VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat context dependency not configured: {name}")
    return value


def is_real_ai_model_option(*args, **kwargs):
    return _dep("is_real_ai_model_option")(*args, **kwargs)


def split_internal_model_options(*args, **kwargs):
    return _dep("split_internal_model_options")(*args, **kwargs)


class VideoCopywritingChatContextMixin:
    def show_video_copywriting_realtime_draft(self, task_id, text, stage_text="文案已生成，正在整理输出", detail_text="先把正文展示出来，后台只做格式整理和必要的输出收尾。"):
        draft = str(text or "").strip()
        if not draft:
            return
        self.video_copywriting_pending_realtime_draft = (task_id, draft, stage_text, detail_text)
        if getattr(self, "video_copywriting_realtime_draft_job", None):
            return
        self.video_copywriting_realtime_draft_job = self.after(520, self.flush_video_copywriting_realtime_draft)

    def flush_video_copywriting_realtime_draft(self):
        self.video_copywriting_realtime_draft_job = None
        payload = getattr(self, "video_copywriting_pending_realtime_draft", None)
        self.video_copywriting_pending_realtime_draft = None
        if not payload:
            return
        task_id, draft, stage_text, detail_text = payload
        if self.is_video_copywriting_chat_cancelled(task_id):
            return
        self.after_video_copywriting_chat_task(
            task_id,
            lambda draft=draft, stage_text=stage_text, detail_text=detail_text: (
                self.set_video_copywriting_streaming_reply(draft),
                self.set_video_copywriting_pending_stage(stage_text, detail_text, preserve_draft=True),
                self.set_video_copywriting_status(stage_text, "#ffd863"),
            ),
        )

    def get_video_copywriting_memory_turn_count(self):
        memory = getattr(self, "video_copywriting_conversation_memory", [])
        if not isinstance(memory, list):
            return 0
        return min(len(memory), VIDEO_COPYWRITING_CHAT_MEMORY_TURNS)

    def limit_video_copywriting_memory_text(self, text, limit):
        text = str(text or "").strip()
        limit = max(int(limit or 0), 80)
        if len(text) <= limit:
            return text
        head_len = max(int(limit * 0.64), 40)
        tail_len = max(limit - head_len - 24, 30)
        return f"{text[:head_len].rstrip()}\n……\n{text[-tail_len:].lstrip()}"

    def add_video_copywriting_memory_turn(self, user_text, assistant_text):
        user_text = str(user_text or "").strip()
        assistant_text = str(assistant_text or "").strip()
        if not user_text or not assistant_text:
            return
        memory = getattr(self, "video_copywriting_conversation_memory", [])
        if not isinstance(memory, list):
            memory = []
        if len(memory) >= VIDEO_COPYWRITING_CHAT_MEMORY_TURNS:
            self.video_copywriting_conversation_memory = memory[:VIDEO_COPYWRITING_CHAT_MEMORY_TURNS]
            self.video_copywriting_turns = VIDEO_COPYWRITING_CHAT_MEMORY_TURNS
            return
        memory.append(
            {
                "user": user_text,
                "assistant": assistant_text,
                "created_at": time.time(),
            }
        )
        self.video_copywriting_conversation_memory = memory
        self.video_copywriting_turns = len(memory)

    def build_video_copywriting_memory_messages(self):
        memory = getattr(self, "video_copywriting_conversation_memory", [])
        if not isinstance(memory, list) or not memory:
            return []
        memory = memory[-VIDEO_COPYWRITING_CHAT_MEMORY_TURNS:]
        recent_start = max(len(memory) - VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_TURNS, 0)
        messages = []
        for index, turn in enumerate(memory):
            is_recent = index >= recent_start
            user_limit = VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_USER_CHARS if is_recent else VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_USER_CHARS
            assistant_limit = VIDEO_COPYWRITING_CHAT_MEMORY_RECENT_ASSISTANT_CHARS if is_recent else VIDEO_COPYWRITING_CHAT_MEMORY_OLDER_ASSISTANT_CHARS
            user_text = self.limit_video_copywriting_memory_text(turn.get("user", ""), user_limit)
            assistant_text = self.limit_video_copywriting_memory_text(turn.get("assistant", ""), assistant_limit)
            if user_text:
                messages.append({"role": "user", "content": user_text})
            if assistant_text:
                messages.append({"role": "assistant", "content": assistant_text})
        return messages

    def snapshot_video_copywriting_chat_context(self):
        video_path = self.video_copywriting_video_path.get().strip()
        recognized_text = self.ensure_video_copywriting_full_writing_evidence_for_chat(
            self.video_copywriting_last_result.strip(),
            {
                "project_evidence_path": getattr(self, "video_copywriting_project_evidence_path", ""),
                "video_path": video_path,
            },
        )
        if recognized_text != self.video_copywriting_last_result.strip():
            self.video_copywriting_last_result = recognized_text
            self.append_backend_log("写作证据已切换为电影解说剧情骨架 + 画面细节轨，不再沿用旧压缩轨。")
        video_content_reference = recognized_text
        if recognized_text and hasattr(self, "build_video_copywriting_full_video_content_reference"):
            raw_length = len(recognized_text)
            if raw_length > 18000:
                if raw_length <= 40000:
                    content_limit = 20000
                elif raw_length <= 80000:
                    content_limit = 22000
                else:
                    content_limit = 24000
                try:
                    video_content_reference = self.build_video_copywriting_full_video_content_reference(
                        recognized_text,
                        limit=content_limit,
                    )
                except Exception:
                    video_content_reference = recognized_text
        context = {
            "recognized_text": recognized_text,
            "video_content_reference": video_content_reference,
            "writing_evidence_reference": video_content_reference,
            "style_instruction": "",
            "history_messages": self.build_video_copywriting_memory_messages(),
            "memory_turn_count": self.get_video_copywriting_memory_turn_count(),
            "movie_name": self.get_movie_name(),
            "video_path": video_path,
            "project_evidence_path": getattr(self, "video_copywriting_project_evidence_path", ""),
            "quality_engine": VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION,
            "quality_signature": self.get_video_copywriting_quality_engine_signature(
                self.video_copywriting_video_path.get().strip(),
                self.video_copywriting_model_var.get().strip(),
            ),
        }
        try:
            source_identity = build_video_copywriting_source_identity(
                chat_context=context,
                evidence_text=video_content_reference,
                video_path=video_path,
                movie_name=context.get("movie_name") or "",
                project_manifest_path=context.get("project_evidence_path") or "",
            )
            context["source_identity"] = source_identity
            identity_title = str(source_identity.get("title") or "").strip()
            if identity_title and is_video_copywriting_placeholder_title(context.get("movie_name")):
                context["movie_name"] = identity_title
        except Exception as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"自动作品定位卡快照失败，已按原上下文继续：{error}", level="WARN")
        context["dialogue_evidence"] = self.get_video_copywriting_dialogue_evidence(context, max_items=1000)
        if hasattr(self, "build_video_copywriting_lightweight_prewrite_review"):
            lightweight_review = self.build_video_copywriting_lightweight_prewrite_review(
                context,
                summary="已从本地识别证据整理角色候选。",
            )
            if isinstance(lightweight_review, dict) and lightweight_review:
                context["role_review_context"] = lightweight_review
        return context

    def get_video_copywriting_chat_model_candidates(self, selected_model=None, provider=None, allow_fallback=True):
        provider = provider or self.get_active_ai_provider_settings()
        candidates = []

        def add(model):
            model = str(model or "").strip()
            if is_real_ai_model_option(model) and model not in candidates:
                candidates.append(model)

        if not allow_fallback:
            fallback_model = str(self.resolve_ai_runtime_model(selected_model, provider) or selected_model or "").strip()
            return [fallback_model] if fallback_model else []
        add(selected_model)
        add(self.resolve_ai_runtime_model(selected_model, provider))
        add((provider or {}).get("model", ""))
        for option in split_internal_model_options((provider or {}).get("model_options", [])):
            add(option)
        for option in self.get_dialogue_model_options():
            add(option)
        self.extend_video_copywriting_chat_provider_candidates(candidates, selected_model)
        return candidates

    def extend_video_copywriting_chat_provider_candidates(self, candidates, selected_model=None, same_model_only=False):
        if not isinstance(candidates, list):
            return candidates
        try:
            settings = self.ai_api.settings
        except Exception:
            settings = {}
        providers = (settings or {}).get("providers", {})
        if not isinstance(providers, dict):
            return candidates
        active_key = str((settings or {}).get("active_provider") or "").strip()
        selected_model = str(selected_model or "").strip()
        selected_plain = selected_model.split(":", 1)[1].strip() if ":" in selected_model else selected_model
        text_fallbacks = {
            "aggregator": ("gpt-5.5", "gpt-5.4"),
            "deepseek": ("deepseek-v4-pro", "deepseek-v4-flash"),
        }

        def provider_ready(provider):
            if not isinstance(provider, dict):
                return False
            if not str(provider.get("api_key") or "").strip():
                return False
            api_type = str(provider.get("api_type") or "").strip()
            if not api_type:
                return False
            if api_type != "litellm" and not any(
                str(provider.get(key) or "").strip()
                for key in ("base_url", "claude_native_base_url", "gemini_native_base_url")
            ):
                return False
            return True

        def provider_models(provider_key, provider):
            ordered = []
            supported_models = []

            def add_model(model):
                model = str(model or "").strip()
                if is_real_ai_model_option(model) and model not in ordered:
                    ordered.append(model)

            def add_supported_model(model):
                model = str(model or "").strip()
                if is_real_ai_model_option(model) and model not in supported_models:
                    supported_models.append(model)

            add_supported_model((provider or {}).get("model", ""))
            for option in split_internal_model_options((provider or {}).get("model_options", [])):
                add_supported_model(option)
            for option in split_internal_model_options((provider or {}).get("vision_model_options", [])):
                add_supported_model(option)

            if same_model_only:
                if selected_plain and selected_plain in supported_models:
                    add_model(selected_plain)
                return ordered
            add_model((provider or {}).get("model", ""))
            for option in split_internal_model_options((provider or {}).get("model_options", [])):
                add_model(option)
            for option in split_internal_model_options((provider or {}).get("vision_model_options", [])):
                add_model(option)
            for option in text_fallbacks.get(str(provider_key or ""), ()):
                add_model(option)
            return ordered

        ordered_provider_keys = []
        for key in (active_key, "aggregator", "deepseek", "shuying_official"):
            key = str(key or "").strip()
            if key and key in providers and key not in ordered_provider_keys:
                ordered_provider_keys.append(key)
        for key in providers:
            if key not in ordered_provider_keys:
                ordered_provider_keys.append(key)
        for provider_key in ordered_provider_keys:
            provider = providers.get(provider_key) or {}
            if not provider_ready(provider):
                continue
            for model in provider_models(provider_key, provider):
                candidate = f"{provider_key}:{model}"
                if candidate not in candidates:
                    candidates.append(candidate)
        return candidates

    def parse_video_copywriting_model_candidate(self, candidate):
        candidate = str(candidate or "").strip()
        if not candidate:
            return "", None
        if ":" in candidate:
            provider_key, model = candidate.split(":", 1)
            provider_key = provider_key.strip()
            model = model.strip()
            providers = {}
            try:
                providers = self.ai_api.settings.get("providers", {})
            except Exception:
                providers = {}
            if provider_key in providers and model:
                return model, provider_key
        return candidate, None

    def get_video_copywriting_chat_model_options(self):
        provider = self.get_active_ai_provider_settings()
        raw_options = self.get_dialogue_model_options()
        selected_var = getattr(self, "video_copywriting_chat_model_var", None)
        selected_model = selected_var.get().strip() if hasattr(selected_var, "get") else ""
        preferred = (
            selected_model,
            self.resolve_ai_runtime_model(selected_model, provider),
            str((provider or {}).get("model", "") or "").strip(),
        )
        if hasattr(self, "compact_video_copywriting_ui_model_options"):
            visible_options = self.compact_video_copywriting_ui_model_options(raw_options, preferred=preferred)
        else:
            visible_options = []
            for option in [*preferred, *split_internal_model_options(raw_options or [])]:
                option = str(option or "").strip()
                if is_real_ai_model_option(option) and option not in visible_options:
                    visible_options.append(option)
                if len(visible_options) >= 3:
                    break
        return [VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER, *visible_options]

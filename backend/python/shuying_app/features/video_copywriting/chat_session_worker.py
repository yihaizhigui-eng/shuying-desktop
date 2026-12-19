# -*- coding: utf-8 -*-
"""Video copywriting chat background worker."""

from __future__ import annotations

_deps = {}
VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = 20
AITransientError = RuntimeError


def configure_video_copywriting_chat_session_worker_dependencies(**deps):
    global AITransientError, VIDEO_COPYWRITING_CHAT_MEMORY_TURNS
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    VIDEO_COPYWRITING_CHAT_MEMORY_TURNS = deps.get(
        "VIDEO_COPYWRITING_CHAT_MEMORY_TURNS",
        VIDEO_COPYWRITING_CHAT_MEMORY_TURNS,
    )


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def is_model_placeholder(*args, **kwargs):
    return _dep("is_model_placeholder")(*args, **kwargs)


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingChatSessionWorkerMixin:
    def _video_copywriting_chat_worker(
        self,
        task_id,
        user_text,
        model_candidates,
        chat_context=None,
        long_generation=False,
        long_target_count=0,
    ):
        runtime_getter = getattr(self, "get_agent_runtime_for_task", None)
        runtime = runtime_getter() if callable(runtime_getter) else getattr(self, "agent_runtime", None)
        if runtime is not None:
            candidates = list(model_candidates or [])
            selected_model = str(candidates[0] if candidates else "").strip()
            agent_context = chat_context if isinstance(chat_context, dict) else {}
            return runtime.run_component_task(
                "video_copywriting",
                task_id,
                instruction=user_text,
                model=selected_model,
                context=agent_context,
                executor=lambda: self._video_copywriting_chat_worker_impl(
                    task_id,
                    user_text,
                    model_candidates,
                    agent_context,
                    long_generation,
                    long_target_count,
                ),
            )
        return self._video_copywriting_chat_worker_impl(
            task_id,
            user_text,
            model_candidates,
            chat_context,
            long_generation,
            long_target_count,
        )

    def _video_copywriting_chat_worker_impl(
        self,
        task_id,
        user_text,
        model_candidates,
        chat_context=None,
        long_generation=False,
        long_target_count=0,
    ):
        try:
            chat_context = dict(chat_context or {})
            chat_context["require_full_writing_evidence"] = True
            chat_context["strict_full_writing_evidence"] = True
            recognized_text = self.ensure_video_copywriting_full_writing_evidence_for_chat(
                chat_context.get("recognized_text") or self.video_copywriting_last_result.strip(),
                chat_context,
            )
            chat_context["recognized_text"] = recognized_text
            if recognized_text != self.video_copywriting_last_result.strip():
                self.video_copywriting_last_result = recognized_text
            self.append_backend_log("文案生成已使用完整全感知结构化写作证据。")
            self.video_copywriting_active_chat_context = dict(chat_context)
            current_script_chars = int(chat_context.get("current_script_chars", 0) or 0)
            if current_script_chars:
                self.append_backend_log(
                    f"文案生成：提交完整识别资料 + 用户提示词 + 上一版成稿上下文，上一版约 {current_script_chars} 字。"
                )
            else:
                self.append_backend_log(
                    "文案生成：提交完整识别资料 + 用户提示词。"
                )
            if not self.should_use_video_copywriting_direct_long_generation(model_candidates, chat_context, long_target_count):
                raise RuntimeError("当前没有可用文案模型。")
            self.run_video_copywriting_long_chat_generation(
                task_id,
                user_text,
                model_candidates,
                chat_context,
                long_target_count,
            )
        except Exception as error:
            if self.is_video_copywriting_chat_cancelled(task_id):
                return
            self.after_video_copywriting_chat_task(
                task_id,
                lambda error=error: self.finish_video_copywriting_chat(task_id, False, str(error), user_text),
            )

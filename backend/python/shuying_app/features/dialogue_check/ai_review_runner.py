# -*- coding: utf-8 -*-
"""Dialogue check AI call orchestration."""

from __future__ import annotations

from pathlib import Path

from shuying_app.features.subtitle_ocr.output_length_budget import (
    subtitle_line_output_length_contract,
)
from shuying_app.services.ai_model_availability import build_model_text_probe_options

_deps = {}
AI_SETTINGS_PATH = Path("ai_settings.json")


def configure_dialogue_ai_review_runner_dependencies(**deps):
    global AI_SETTINGS_PATH
    _deps.update(deps)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"dialogue check AI review dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    value = _dep("redact_ai_secret")
    return value(*args, **kwargs)


def probe_dialogue_model_access(api, model):
    """Verify the selected model can actually generate before OCR starts."""
    model_id = str(model or "").strip()
    if not model_id:
        raise RuntimeError("没有选定可用的 AI 模型。")
    manager = AIManager(api)
    try:
        response = manager.chat(
            [
                {"role": "system", "content": "只回复 OK。"},
                {"role": "user", "content": "连接测试。"},
            ],
            retries=0,
            retry_delays=(),
            **build_model_text_probe_options(model_id),
        )
        text = api.extract_text(response) if hasattr(api, "extract_text") else response
        if not str(text or "").strip():
            raise RuntimeError("接口有响应，但没有返回内容。")
    except Exception as error:
        raise RuntimeError(f"当前模型 {model_id} 实际生成测试失败：{redact_ai_secret(error)}") from error
    return True


class DialogueCheckAIReviewRunnerMixin:
    def call_dialogue_ai_pair(self, ai_manager, video_path, txt_path, ocr_info, pair, audio_info, selected_model, task_id=None):
        prompt = self.build_dialogue_chunk_prompt(video_path, txt_path, ocr_info, pair, audio_info)
        messages = [
            {"role": "system", "content": "你是专业的影视字幕核对助手。请只处理用户给你的当前分段，不要编造未提供的前后文。"},
            {"role": "user", "content": prompt},
        ]
        pair_data = pair if isinstance(pair, dict) else {}
        source_text = ""
        for source_key in ("txt", "video", "audio"):
            source = pair_data.get(source_key)
            if not isinstance(source, dict):
                continue
            source_text = str(source.get("text") or "").strip()
            if source_text:
                break
        repair_candidates = (pair_data.get("audio_repair") or {}).get("candidates") or []
        repair_lines = [
            str(candidate.get("text") or "").strip()
            for candidate in repair_candidates
            if isinstance(candidate, dict) and str(candidate.get("text") or "").strip()
        ]
        output_length_contract = subtitle_line_output_length_contract(
            [*source_text.splitlines(), *repair_lines],
            task_kind="dialogue_review",
            source="dialogue_review_pair_lines",
            include_role_marker=True,
        )
        overrides = {
            "temperature": 0.1,
            "task_kind": "dialogue_review",
            "output_length_contract": output_length_contract,
        }
        if selected_model:
            overrides["model"] = selected_model
        # dialogue_review is a one-shot JSON request; it must not enter the SSE path.
        response = ai_manager.chat(messages, retries=0, retry_delays=(), **overrides)
        result = ai_manager.api.extract_text(response).strip()
        corrected = self.extract_corrected_txt_from_ai_result(result)
        if not corrected:
            raise RuntimeError("AI 没有返回修正文本。")
        return self.sanitize_dialogue_ai_correction(pair, corrected)

    def run_dialogue_chunked_ai_check(self, video_path, txt_path, video_text, txt_text, ocr_info, selected_model, audio_text="", audio_info=None, task_id=None):
        audio_info = audio_info or {"enabled": False, "status": "未启用"}
        pairs = self.build_dialogue_chunk_pairs(video_text, txt_text, audio_text)
        total = max(len(pairs), 1)
        corrected_parts = [None] * total

        ai_manager = AIManager(AggregateAIAPI(AI_SETTINGS_PATH))

        def run_pair(pair):
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            return self.call_dialogue_ai_pair(
                ai_manager,
                video_path,
                txt_path,
                ocr_info,
                pair,
                audio_info,
                selected_model,
                task_id=task_id,
            )

        completed = 0
        self.after(
            0,
            lambda total=total, task_id=task_id: None
            if self.is_dialogue_task_cancelled(task_id)
            else (
                self.set_dialogue_status(f"AI 分段核对中 0/{total}", "#ffd863"),
                self.set_dialogue_task_step(
                    3,
                    "AI 分段核对",
                    f"已把字幕拆成 {total} 段，按顺序提交给模型；当前已完成 0/{total} 段，每段返回后会更新完成数，最后按原顺序合并成完整 TXT。",
                ),
                self.set_dialogue_progress(0.74, f"AI 分段核对 0/{total}", running=True),
            ),
        )
        for pair in pairs:
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            index = int(pair["index"])
            corrected = run_pair(pair)
            if not corrected:
                raise RuntimeError(f"第 {index}/{total} 段 AI 没有返回修正文本。")
            corrected_parts[index - 1] = corrected
            completed += 1
            self.after(
                0,
                lambda completed=completed, total=total, task_id=task_id: None
                if self.is_dialogue_task_cancelled(task_id)
                else (
                    self.set_dialogue_status(f"AI 分段核对中 {completed}/{total}", "#ffd863"),
                    self.set_dialogue_task_step(
                        3,
                        "AI 分段核对",
                        f"已完成 {completed}/{total} 段，剩余 {max(total - completed, 0)} 段；完成后会合并为完整 TXT。",
                    ),
                    self.set_dialogue_progress(0.74 + 0.22 * (completed / total), f"AI 分段核对 {completed}/{total}", running=True),
                ),
            )
        self.after(
            0,
            lambda total=total, task_id=task_id: None
            if self.is_dialogue_task_cancelled(task_id)
            else (
                self.set_dialogue_status("AI 分段核对完成，正在合并结果", "#ffd863"),
                self.set_dialogue_task_step(3, "合并分段结果", f"{total} 段已全部返回，正在按原字幕顺序合并。"),
                self.set_dialogue_progress(0.96, "合并分段结果", indeterminate=True, running=True),
            ),
        )

        reports = [
            f"第 {pair['index']}/{total} 段：视频 OCR 行 {pair['video']['start']}-{pair['video']['end']}，"
            f"音频 ASR 行 {pair['audio']['start']}-{pair['audio']['end']}，"
            f"TXT 行 {pair['txt']['start']}-{pair['txt']['end']}，"
            f"ASR 补漏候选 {len((pair.get('audio_repair') or {}).get('candidates') or [])} 条"
            for pair in pairs
        ]
        asr_repair_total = max(
            [int((pair.get("audio_repair") or {}).get("total_candidates") or 0) for pair in pairs] or [0]
        )
        evidence_summary = "画面 OCR 和用户 TXT"
        if audio_info.get("enabled"):
            evidence_summary += "、用户显式启用的音频 ASR"

        combined_text = self.normalize_dialogue_marker_format("\n".join(part.strip() for part in corrected_parts if part.strip()))
        return (
            "核对结论：分段核对完成\n"
            f"分段数量：{total}\n"
            "请求方式：按顺序，每次 1 段\n"
            "主要问题：请参考各段核对后的修正文案。\n"
            f"增强证据：{audio_info.get('status', '未启用')}；ASR 补漏候选 {asr_repair_total} 条\n"
            f"原声对白标记说明：已综合{evidence_summary}分段核对，并按要求补充或保留 [角色名] 标记，方括号后直接接对白内容。\n\n"
            "修正后的完整 TXT：\n"
            "```txt\n"
            f"{combined_text}\n"
            "```\n\n"
            "分段记录：\n"
            + "\n".join(reports)
        )

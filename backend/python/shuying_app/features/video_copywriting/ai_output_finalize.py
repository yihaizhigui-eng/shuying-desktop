# -*- coding: utf-8 -*-
"""Video copywriting display finalization helpers."""

from __future__ import annotations


class VideoCopywritingAIOutputFinalizeMixin:

    def finalize_video_copywriting_increment_supplement_for_display(self, task_id, text, target_ratio, model_candidates, chat_context, used_model="", current_ratio=None):
        current = str(text or "").strip()
        if not current:
            return current, used_model or ""
        if self.is_video_copywriting_increment_supplement_cancelled(task_id):
            raise RuntimeError("增量调整任务已取消。")
        selected_model = str(used_model or "").strip()
        if not selected_model:
            selected_model = str((model_candidates or [""])[0] or "").strip()
        if current_ratio is None:
            current_ratio = getattr(self, "video_copywriting_last_script_increment_ratio", None)
        task_label = self.get_video_copywriting_increment_adjust_label(target_ratio, current_ratio)
        self.after(
            0,
            lambda task_id=task_id: (
                None
                if self.is_video_copywriting_increment_supplement_cancelled(task_id)
                else self.set_video_copywriting_status("增量调整整理中", "#ffd863")
            ),
        )
        self.append_backend_log(f"{task_label}展示前只做外壳提取和格式整理，不本地去 AI 味、不补写正文。")
        final_text = current
        if hasattr(self, "clean_video_copywriting_model_output_boundary"):
            final_text = self.clean_video_copywriting_model_output_boundary(final_text)
        if self.is_video_copywriting_increment_supplement_cancelled(task_id):
            raise RuntimeError("增量调整任务已取消。")
        final_text = self.strip_video_copywriting_increment_work_marks(final_text)
        final_text = self.format_video_copywriting_export_script(final_text)
        self.append_backend_log("视频识别增量调整展示前未执行本地 quality skill、角色名兜底或对白兜底。")
        return final_text or current, selected_model

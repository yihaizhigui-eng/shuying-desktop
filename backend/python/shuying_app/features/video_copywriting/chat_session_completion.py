# -*- coding: utf-8 -*-
"""Video copywriting recognition completion helpers."""

from __future__ import annotations

import threading
import time
from tkinter import messagebox

_deps = {}


def configure_video_copywriting_chat_session_completion_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting chat workflow dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingChatSessionCompletionMixin:
        def finish_video_copywriting_recognition(self, task_id, success, payload):
            if task_id != self.video_copywriting_task_id:
                return
            runtime = getattr(self, "agent_runtime", None)
            if runtime is not None:
                try:
                    runtime.finish_component_task("video_recognition", task_id, success, payload)
                except Exception as error:
                    self.append_backend_log(f"总Agent记录视频识别结果失败：{str(error)[:180]}", level="WARN")
            if (
                not success
                and not getattr(self, "video_copywriting_running", False)
                and getattr(self, "video_copywriting_failed_reason", "")
            ):
                return
            self.video_copywriting_running = False
            self.video_copywriting_messages = []
            self.video_copywriting_conversation_memory = []
            self.video_copywriting_turns = 0
            if success:
                self.video_copywriting_failed_video_path = ""
                self.video_copywriting_failed_reason = ""
                if isinstance(payload, dict):
                    recognized_payload = str(payload.get("recognized_payload") or "").strip()
                    rebuilt_payload = str(payload.get("rebuilt_payload") or recognized_payload).strip()
                    rebuilt_source = str(payload.get("rebuilt_source") or "").strip()
                else:
                    recognized_payload = str(payload or "").strip()
                    rebuilt_payload = recognized_payload
                    rebuilt_source = ""
                self.video_copywriting_last_result = rebuilt_payload or recognized_payload
                self.video_copywriting_last_result_video_path = self.video_copywriting_video_path.get().strip()
                if rebuilt_source:
                    self.append_backend_log(f"识别完成后写作上下文已切换为电影解说剧情骨架 + 画面细节轨：{rebuilt_source}。")
                self.video_copywriting_last_script = ""
                self.video_copywriting_last_script_evidence_alignment = {}
                self.video_copywriting_last_script_evidence_alignment_path = ""
                self.video_copywriting_last_script_evidence_alignment_text_path = ""
                self.video_copywriting_last_script_increment_ratio = None
                self.render_video_copywriting_messages()
                self.append_video_copywriting_backend_progress("完成", 1.0, f"全感知识别完成，输出 {len(self.video_copywriting_last_result)} 字", task_id=task_id, force=True)
                self.video_copywriting_progress_pending_success_dialog = True
                self.set_video_copywriting_progress(1.0, "识别完成", hint="可以在右侧对话写文案", color="#66f2a6", running=False)
                self.video_copywriting_progress_done = True
                self.set_video_copywriting_status("正在完成最后整理", "#ffd863")
                self.append_backend_log("述影式智能解说链路：识别完成后不再启动述影旧写作前预热审查。")
                self.preheat_video_copywriting_full_writing_evidence_cache(
                    task_id,
                    self.video_copywriting_last_result,
                    getattr(self, "video_copywriting_project_evidence_path", ""),
                )
            else:
                failure_reason = redact_ai_secret(str(payload or "识别失败").strip())
                self.video_copywriting_failed_video_path = self.video_copywriting_video_path.get().strip()
                self.video_copywriting_failed_reason = failure_reason
                self.video_copywriting_last_result = ""
                self.video_copywriting_last_result_video_path = ""
                self.append_video_copywriting_message("system", f"识别失败：{failure_reason}")
                self.video_copywriting_progress_done = True
                self.append_video_copywriting_backend_progress("失败", 0.0, failure_reason[:240], task_id=task_id, force=True, level="ERROR")
                self.set_video_copywriting_progress(0.0, "识别失败", hint=failure_reason[:120], color=self.colors["red"], running=False)
                self.set_video_copywriting_status("识别失败", self.colors["red"])
                messagebox.showerror("识别失败", f"视频识别失败：\n\n{failure_reason[:1200]}")
            self.video_copywriting_current_subtitles = []
            self.video_copywriting_current_audio_segments = []
            self.video_copywriting_current_audio_info = {"enabled": False, "status": "未启用音频 ASR"}
            self.schedule_video_copywriting_task_temp_cleanup(task_id)
            self.refresh_video_copywriting_increment_ratio_label()
            self.update_video_copywriting_export_button_state()
            self.refresh_video_copywriting_video_state()

        def preheat_video_copywriting_full_writing_evidence_cache(self, task_id, recognized_text="", project_evidence_path=""):
            def worker():
                started = time.time()
                try:
                    chat_context = {
                        "recognized_text": str(recognized_text or ""),
                        "project_evidence_path": str(project_evidence_path or ""),
                        "video_path": self.video_copywriting_video_path.get().strip() if hasattr(self, "video_copywriting_video_path") else "",
                    }
                    self.ensure_video_copywriting_full_writing_evidence_for_chat(
                        str(recognized_text or ""),
                        chat_context,
                    )
                    self.append_backend_log(
                        f"文案生成预热完成：完整写作证据已原样放入内存缓存，未压缩、未去重、未改写；耗时 {time.time() - started:.2f}s。"
                    )
                except Exception as error:
                    self.append_backend_log(f"文案生成预热未完成，生成时会重新读取完整证据：{str(error)[:180]}", level="WARN")

            threading.Thread(
                target=worker,
                name=f"shuying-video-copywriting-evidence-preheat-{task_id}",
                daemon=True,
            ).start()

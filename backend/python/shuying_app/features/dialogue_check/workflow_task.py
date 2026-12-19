# -*- coding: utf-8 -*-
"""Dialogue check task lifecycle and cancellation."""

from __future__ import annotations

import concurrent.futures
import subprocess
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from shuying_app.features.dialogue_check import workflow_task_config as _config
from shuying_app.features.dialogue_check.workflow_task_config import (
    append_subocr_acceleration_args,
    build_subocr_runner_command,
    configure_dialogue_workflow_task_dependencies,
    format_subocr_acceleration_diagnostic,
    get_asr_model_identity,
    get_asr_model_label,
    get_ffmpeg_path,
    get_ffmpeg_worker_threads,
    get_subocr_dir,
    get_subocr_runner_path,
    get_whisper_cpp_executable,
    get_whisper_model_path,
)
from shuying_app.features.dialogue_check.ai_review_runner import probe_dialogue_model_access


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name == "BASE_DIR":
        return _config.BASE_DIR
    raise AttributeError(name)


class DialogueCheckWorkflowTaskMixin:
    def dialogue_audio_asr_enabled(self):
        payload = getattr(self, "payload", {})
        return bool(isinstance(payload, dict) and payload.get("allowAsrFallback") is True)

    def is_dialogue_audio_asr_aborted(self, task_id=None):
        aborted = getattr(self, "dialogue_audio_asr_abort_ids", set())
        return task_id is not None and task_id in aborted

    def abort_dialogue_audio_asr(self, task_id):
        aborted = getattr(self, "dialogue_audio_asr_abort_ids", set())
        if not isinstance(aborted, set):
            aborted = set(aborted or ())
        aborted.add(task_id)
        self.dialogue_audio_asr_abort_ids = aborted
        process = self.dialogue_aux_process
        if process and process.poll() is None:
            self.terminate_dialogue_process(process)

    def is_dialogue_task_cancelled(self, task_id=None):
        if self.dialogue_cancel_requested:
            return True
        if task_id is not None and task_id != self.dialogue_task_id:
            return True
        runtime = getattr(self, "agent_runtime", None)
        return bool(
            task_id is not None
            and runtime is not None
            and runtime.is_component_task_cancelled("dialogue_review", task_id)
        )

    def terminate_dialogue_process(self, process):
        if not process or process.poll() is not None:
            self.unregister_child_process(process)
            return
        self.terminate_process_tree(process, timeout=2)

    def stop_dialogue_check(self):
        if not self.dialogue_check_running:
            return
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None:
            try:
                runtime.cancel_component_task("dialogue_review", self.dialogue_task_id)
            except Exception:
                pass
        self.dialogue_cancel_requested = True
        self.dialogue_task_id += 1
        for process in (self.dialogue_ocr_process, self.dialogue_aux_process):
            self.terminate_dialogue_process(process)
        self.finish_dialogue_cancelled()

    def finish_dialogue_cancelled(self, task_id=None):
        if task_id is not None and task_id != self.dialogue_task_id:
            return
        self.dialogue_check_running = False
        self.dialogue_cancel_requested = False
        aborted = getattr(self, "dialogue_audio_asr_abort_ids", set())
        if isinstance(aborted, set) and task_id is not None:
            aborted.discard(task_id)
        self.dialogue_ocr_process = None
        self.dialogue_aux_process = None
        if hasattr(self, "dialogue_run_button") and self.dialogue_run_button.winfo_exists():
            self.dialogue_run_button.configure(state=tk.NORMAL, text="开始核对")
        if hasattr(self, "dialogue_stop_button") and self.dialogue_stop_button.winfo_exists():
            self.dialogue_stop_button.configure(state=tk.DISABLED)
        if hasattr(self, "dialogue_save_button") and self.dialogue_save_button.winfo_exists():
            self.dialogue_save_button.configure(state=tk.DISABLED)
        self.set_dialogue_status("核对已终止。", self.colors["muted"])
        self.set_dialogue_progress(0.0, "已终止", running=False)
        self.dialogue_product_result = ""
        self.set_dialogue_result("处理已终止，可以重新开始。")

    def run_dialogue_cancellable_command(self, command, task_id, timeout=None, progress_callback=None, progress_interval=1.0, **kwargs):
        process = subprocess.Popen(command, **kwargs)
        self.register_child_process(process, "字幕核对辅助进程")
        self.dialogue_aux_process = process
        started_at = time.monotonic()
        last_progress_at = 0.0
        try:
            while True:
                if self.is_dialogue_task_cancelled(task_id):
                    self.terminate_dialogue_process(process)
                    raise RuntimeError("用户已终止核对。")
                if self.is_dialogue_audio_asr_aborted(task_id):
                    self.terminate_dialogue_process(process)
                    raise RuntimeError("音频 ASR 已跳过。")
                now = time.monotonic()
                if progress_callback and now - last_progress_at >= progress_interval:
                    try:
                        progress_callback(max(now - started_at, 0.0))
                    except Exception:
                        pass
                    last_progress_at = now
                if timeout is not None and time.monotonic() - started_at > timeout:
                    self.terminate_dialogue_process(process)
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    stdout_data, stderr_data = process.communicate(timeout=0.2)
                    return subprocess.CompletedProcess(command, process.returncode, stdout_data, stderr_data)
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if self.dialogue_aux_process is process:
                self.dialogue_aux_process = None
            self.unregister_child_process(process)

    def start_dialogue_check(self):
        if self.dialogue_check_running:
            return

        video_path = self.dialogue_video_path.get().strip()
        txt_path = self.dialogue_txt_path.get().strip()
        txt_text = self.dialogue_txt_text.strip()
        if not video_path:
            messagebox.showinfo("提示", "请先选择原视频。")
            return
        if not Path(video_path).exists():
            messagebox.showerror("视频不存在", "当前选择的视频文件找不到了，请重新选择。")
            return
        if not txt_path or not txt_text:
            messagebox.showinfo("提示", "请先导入 TXT 字幕。")
            return
        if self.subtitle_ocr_process and self.subtitle_ocr_process.poll() is None:
            messagebox.showinfo("提示", "提取字幕页的 OCR 正在运行，请等当前任务完成。")
            return

        subocr_dir = get_subocr_dir()
        if not subocr_dir:
            messagebox.showerror("OCR 资源缺失", "没有找到望言 OCR 资源，请确认 extra_resources/subocr 文件夹还在。")
            return
        if not get_subocr_runner_path():
            messagebox.showerror("OCR 启动失败", "缺少后台识别文件 subocr_runner.py。")
            return

        self.ai_api_settings = self.ai_api.load()
        provider = self.get_active_ai_provider_settings()
        selected_model = self.dialogue_model_var.get().strip()
        if not provider.get("api_key"):
            messagebox.showinfo("提示", "请先在右上角设置里填写 AI API 令牌。")
            return
        if provider.get("api_type") != "litellm" and not provider.get("base_url"):
            messagebox.showinfo("提示", "当前 API 平台尚未接入，请先在设置里选择可用平台。")
            return
        runtime_model = self.resolve_ai_runtime_model(selected_model, provider)
        if not runtime_model:
            messagebox.showinfo("提示", "当前 API 平台尚未配置可用模型，请换一个平台或联系管理员更新预设。")
            return
        selected_model_label = self.get_active_ai_provider_label()

        # Fail before OCR/ASR when the selected model cannot perform a real
        # generation. Model-list access alone is not proof of permission.
        try:
            probe_dialogue_model_access(self.ai_api, runtime_model)
        except Exception as error:
            messagebox.showerror("AI 连接失败", str(error)[:500])
            return

        self.dialogue_task_id += 1
        task_id = self.dialogue_task_id
        aborted = getattr(self, "dialogue_audio_asr_abort_ids", set())
        if isinstance(aborted, set):
            aborted.discard(task_id)
        else:
            self.dialogue_audio_asr_abort_ids = set()
        self.dialogue_cancel_requested = False
        self.dialogue_check_running = True
        self.dialogue_product_result = ""
        self.dialogue_progress_started_at = time.monotonic()
        self.dialogue_progress_stage_started_at = self.dialogue_progress_started_at
        self.dialogue_progress_last_tick_at = None
        self.dialogue_progress_ratio = 0.0
        self.dialogue_progress_target_ratio = 0.0
        self.dialogue_progress_eta_seconds = None
        self.dialogue_progress_eta_text = "实时已用 0秒"
        if hasattr(self, "dialogue_run_button") and self.dialogue_run_button.winfo_exists():
            self.dialogue_run_button.configure(state=tk.DISABLED, text="核对中...")
        if hasattr(self, "dialogue_stop_button") and self.dialogue_stop_button.winfo_exists():
            self.dialogue_stop_button.configure(state=tk.NORMAL)
        if hasattr(self, "dialogue_save_button") and self.dialogue_save_button.winfo_exists():
            self.dialogue_save_button.configure(state=tk.DISABLED)
        self.set_dialogue_status(f"正在从原视频读取字幕 · {selected_model_label}", "#ffd863")
        self.set_dialogue_task_step(1, "启动视频 OCR", f"当前模型：{selected_model_label}")
        self.set_dialogue_progress(0.03, "启动视频 OCR", running=True)

        threading.Thread(
            target=self._dialogue_check_worker,
            args=(task_id, video_path, txt_path, txt_text, str(subocr_dir), runtime_model, selected_model_label),
            daemon=True,
        ).start()

    def _dialogue_check_worker(self, task_id, video_path, txt_path, txt_text, subocr_dir, selected_model, selected_model_label):
        runtime_getter = getattr(self, "get_agent_runtime_for_task", None)
        runtime = runtime_getter() if callable(runtime_getter) else getattr(self, "agent_runtime", None)
        if runtime is not None:
            return runtime.run_component_task(
                "dialogue_review",
                task_id,
                instruction="结合视频字幕、音频对白和导入文案核对角色与台词",
                model=selected_model,
                context={
                    "video_path": video_path,
                    "source_text": txt_text,
                    "output_format": "[角色名]台词",
                },
                executor=lambda: self._dialogue_check_worker_impl(
                    task_id,
                    video_path,
                    txt_path,
                    txt_text,
                    subocr_dir,
                    selected_model,
                    selected_model_label,
                ),
            )
        return self._dialogue_check_worker_impl(
            task_id,
            video_path,
            txt_path,
            txt_text,
            subocr_dir,
            selected_model,
            selected_model_label,
        )

    def _dialogue_check_worker_impl(self, task_id, video_path, txt_path, txt_text, subocr_dir, selected_model, selected_model_label):
        try:
            payload = getattr(self, "payload", {})
            should_probe = isinstance(payload, dict) and bool(
                payload.get("autoDialogueMark")
                or payload.get("kind") == "subtitle_ocr_dialogue_mark"
            )
            if should_probe:
                api = getattr(self, "ai_api", None)
                if api is not None:
                    probe_dialogue_model_access(api, selected_model)
            audio_asr_enabled = self.dialogue_audio_asr_enabled()
            self.after(
                0,
                lambda task_id=task_id, audio_asr_enabled=audio_asr_enabled: None
                if self.is_dialogue_task_cancelled(task_id)
                else (
                    self.set_dialogue_status(
                        "正在读取视频字幕和音频证据" if audio_asr_enabled else "正在读取视频字幕",
                        "#ffd863",
                    ),
                    self.set_dialogue_task_step(
                        1,
                        "读取证据",
                        "正在读取视频 OCR；音频 ASR 已由用户显式启用。"
                        if audio_asr_enabled
                        else "正在读取视频 OCR；本次未启用音频 ASR。",
                    ),
                    self.set_dialogue_progress(0.05, "读取证据", indeterminate=True, running=True),
                ),
            )
            if audio_asr_enabled:
                evidence_executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)
                ocr_future = evidence_executor.submit(self.extract_dialogue_video_subtitles, video_path, subocr_dir, task_id)
                audio_future = evidence_executor.submit(self.extract_dialogue_audio_transcript, video_path, task_id)
                try:
                    video_text, ocr_info = ocr_future.result()
                    audio_text, audio_info = audio_future.result()
                except Exception:
                    ocr_future.cancel()
                    audio_future.cancel()
                    process = self.dialogue_aux_process
                    if process and process.poll() is None:
                        self.terminate_dialogue_process(process)
                    evidence_executor.shutdown(wait=False, cancel_futures=True)
                    raise
                else:
                    evidence_executor.shutdown(wait=True, cancel_futures=True)
                if not audio_text.strip() or not bool(audio_info.get("enabled")):
                    raise RuntimeError(str(audio_info.get("status") or "音频 ASR 未生成可用证据。"))
            else:
                video_text, ocr_info = self.extract_dialogue_video_subtitles(video_path, subocr_dir, task_id)
                audio_text, audio_info = "", {"enabled": False, "status": "未启用"}
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            if not video_text.strip():
                raise RuntimeError("视频 OCR 没有识别到字幕，请确认视频画面中存在清晰字幕。")

            self.after(
                0,
                lambda task_id=task_id: None
                if self.is_dialogue_task_cancelled(task_id)
                else (
                    self.set_dialogue_status(f"视频字幕已读取，正在调用 API 核对 · {selected_model_label}", "#ffd863"),
                    self.set_dialogue_task_step(
                        3,
                        "AI 正在分段核对字幕",
                        f"当前模型：{selected_model_label}\nOCR 行数：{ocr_info.get('video_line_count', 0)}\n音频转写：{audio_info.get('status', '未启用')}",
                    ),
                    self.set_dialogue_progress(0.74, "AI 正在核对并生成成品", indeterminate=True, running=True),
                ),
            )

            result = self.run_dialogue_chunked_ai_check(video_path, txt_path, video_text, txt_text, ocr_info, selected_model, audio_text, audio_info, task_id)
            if self.is_dialogue_task_cancelled(task_id):
                raise RuntimeError("用户已终止核对。")
            if not result:
                raise RuntimeError("AI 接口有响应，但没有返回核对内容。")
        except Exception as error:
            if self.is_dialogue_task_cancelled(task_id) or str(error) == "用户已终止核对。":
                self.after(0, lambda task_id=task_id: self.finish_dialogue_cancelled(task_id))
            else:
                self.after(0, lambda message=str(error), task_id=task_id: self.finish_dialogue_check(False, message, task_id=task_id))
            return

        self.after(0, lambda text=result, task_id=task_id: self.finish_dialogue_check(True, "核对完成。", text, task_id=task_id))

    def finish_dialogue_check(self, success, message, result_text=None, task_id=None):
        if task_id is not None and task_id != self.dialogue_task_id:
            return
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None and task_id is not None:
            try:
                runtime.finish_component_task(
                    "dialogue_review",
                    task_id,
                    success,
                    {
                        "message": message,
                        "result_text": result_text or "",
                    },
                )
            except Exception as error:
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"总Agent记录角色对白结果失败：{str(error)[:180]}", level="WARN")
        self.dialogue_check_running = False
        self.dialogue_cancel_requested = False
        aborted = getattr(self, "dialogue_audio_asr_abort_ids", set())
        if isinstance(aborted, set) and task_id is not None:
            aborted.discard(task_id)
        if hasattr(self, "dialogue_run_button") and self.dialogue_run_button.winfo_exists():
            self.dialogue_run_button.configure(state=tk.NORMAL, text="开始核对")
        if hasattr(self, "dialogue_stop_button") and self.dialogue_stop_button.winfo_exists():
            self.dialogue_stop_button.configure(state=tk.DISABLED)
        if success:
            self.set_dialogue_status(message, "#66f2a6")
            self.set_dialogue_progress(1.0, "核对完成，可以保存成品", running=False)
            if result_text is not None:
                self.dialogue_product_result = result_text
            product_text = self.extract_dialogue_product_text()
            product_lines = len([line for line in product_text.splitlines() if line.strip()])
            self.set_dialogue_result(
                "处理完成。\n"
                f"已生成可保存的 TXT 成品，共 {product_lines} 行。\n"
                "请点击“保存成品”导出。"
            )
            if hasattr(self, "dialogue_save_button") and self.dialogue_save_button.winfo_exists():
                self.dialogue_save_button.configure(state=tk.NORMAL)
        else:
            self.dialogue_product_result = ""
            self.set_dialogue_status(f"核对失败：{message[:120]}", self.colors["red"])
            self.set_dialogue_progress(0.0, "核对失败", running=False)
            self.set_dialogue_result(f"处理失败：\n{message}")
            if hasattr(self, "dialogue_save_button") and self.dialogue_save_button.winfo_exists():
                self.dialogue_save_button.configure(state=tk.DISABLED)

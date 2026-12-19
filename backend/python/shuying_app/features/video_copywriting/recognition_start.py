# -*- coding: utf-8 -*-
"""Video copywriting recognition startup, preflight, and retry worker."""

from __future__ import annotations

import threading
import time
import gc
import json
import os
from pathlib import Path
from tkinter import messagebox

from .recognition_errors import VideoCopywritingRecognitionFatalError

_deps = {}
VIDEO_COPYWRITING_AUTO_RETRY_LIMIT = 0
VIDEO_COPYWRITING_RECOGNITION_RESULT_CACHE_SECONDS = 24 * 60 * 60


def configure_video_copywriting_recognition_start_dependencies(**deps):
    global VIDEO_COPYWRITING_AUTO_RETRY_LIMIT
    _deps.update(deps)
    VIDEO_COPYWRITING_AUTO_RETRY_LIMIT = deps.get("VIDEO_COPYWRITING_AUTO_RETRY_LIMIT", VIDEO_COPYWRITING_AUTO_RETRY_LIMIT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting recognition startup dependency not configured: {name}")
    return value


def is_video_copywriting_auto_fast_model(*args, **kwargs):
    return _dep("is_video_copywriting_auto_fast_model")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingRecognitionStartMixin:
    def trim_video_copywriting_runtime_memory_before_recognition(self):
        cache_attrs = (
            "video_copywriting_dialogue_evidence_cache",
            "video_copywriting_full_writing_evidence_cache",
            "video_copywriting_raw_timeline_index_cache",
            "_video_copywriting_evidence_task_table_cache",
            "_video_copywriting_project_manifest_lookup_cache",
            "_video_copywriting_scene_bridge_track_cache",
            "_video_copywriting_increment_placement_track_cache",
        )
        cleared = 0
        for attr in cache_attrs:
            value = getattr(self, attr, None)
            if isinstance(value, dict) and value:
                try:
                    value.clear()
                    cleared += 1
                except Exception:
                    setattr(self, attr, {})
                    cleared += 1
        for attr in (
            "video_copywriting_last_evidence_graph",
            "video_copywriting_last_organizer_stats",
        ):
            value = getattr(self, attr, None)
            if isinstance(value, (dict, list)) and value:
                setattr(self, attr, {} if isinstance(value, dict) else [])
                cleared += 1
        if cleared:
            try:
                gc.collect()
            except Exception:
                pass
            self.append_backend_log(f"识别启动前已释放 {cleared} 组旧运行内存缓存，磁盘断点缓存不受影响。")

    def finish_video_copywriting_cached_recognition_progress(self, task_id, detail):
        detail = str(detail or "已复用二十四小时内完整识别结果，可以直接生成文案").strip()
        completed_steps = (
            ("准备", "缓存命中，素材准备已完成", "cache-prepare-finished"),
            ("AI缓存复用", detail, "cache-hit-finished"),
            ("AI批量全感知识别", "已跳过模型识别，直接复用缓存结果", "cache-ai-skipped"),
            ("聚合上下文", "已从缓存恢复完整写作证据", "cache-context-finished"),
            ("99%质量自检", "缓存结果质量检查已完成", "cache-quality-finished"),
            ("完成", detail, "cache-all-finished"),
        )
        for stage, message, key in completed_steps:
            self.append_video_copywriting_backend_progress(
                stage,
                1.0,
                message,
                task_id=task_id,
                force=True,
                task_key=key,
            )
            self.append_video_copywriting_backend_progress(
                stage,
                1.0,
                message,
                task_id=task_id,
                force=True,
            )
        with getattr(self, "backend_log_lock", threading.Lock()):
            self.backend_live_progress_text = "完成"
            self.backend_live_progress_stage = "完成"
            self.backend_live_progress_detail = detail
            self.backend_live_progress_ratio = 1.0
            self.backend_live_progress_target_ratio = 1.0
            self.backend_live_progress_cap_ratio = 1.0
            self.backend_live_progress_level = "INFO"
        if hasattr(self, "cancel_backend_live_progress_animation"):
            self.cancel_backend_live_progress_animation()

    def resolve_video_copywriting_recent_cache_route_requirement(self, selected_model=None):
        get_bucket_settings = getattr(self, "get_bucket_proxy_effective_settings", None)
        try:
            bucket_settings = get_bucket_settings() if callable(get_bucket_settings) else {}
        except Exception as error:
            raise RuntimeError(
                "无法确认当前客户存储桶配置，已跳过二十四小时识别缓存："
                + redact_ai_secret(str(error))[:180]
            ) from error
        if not bucket_settings:
            return {}
        requirement = {"has_user_bucket": True}
        provider_getter = getattr(self, "get_active_ai_provider_settings", None)
        route_builder = getattr(self, "build_video_copywriting_native_video_route", None)
        if not callable(provider_getter) or not callable(route_builder):
            return requirement
        try:
            provider = provider_getter()
            route = route_builder(
                selected_model,
                provider,
                has_user_bucket=True,
            )
        except Exception as error:
            raise RuntimeError(
                "无法确认当前模型的客户桶视频路线，已跳过二十四小时识别缓存："
                + redact_ai_secret(str(error))[:180]
            ) from error
        if isinstance(route, dict):
            for key in (
                "media_transport_route",
                "native_video_input",
                "protocol",
                "provider_identity",
                "selected_model",
            ):
                value = str(route.get(key) or "").strip()
                if value:
                    requirement[key] = value
        return requirement

    def inspect_video_copywriting_cached_route_compatibility(self, manifest_path, manifest_payload, route_requirement):
        route_requirement = route_requirement if isinstance(route_requirement, dict) else {}
        if route_requirement.get("has_user_bucket") is not True:
            return True, ""
        manifest_payload = manifest_payload if isinstance(manifest_payload, dict) else {}
        cached_route = manifest_payload.get("native_video_route")
        if not isinstance(cached_route, dict):
            contract = manifest_payload.get("recognition_route_contract")
            if isinstance(contract, dict):
                nested_route = contract.get("native_video_route")
                cached_route = nested_route if isinstance(nested_route, dict) else contract
        cached_route = cached_route if isinstance(cached_route, dict) else {}
        transport = manifest_payload.get("evidence_transport")
        transport = transport if isinstance(transport, dict) else {}
        cached_has_bucket = cached_route.get("has_user_bucket")
        if not isinstance(cached_has_bucket, bool):
            cached_has_bucket = transport.get("has_user_bucket")
        if cached_has_bucket is not True:
            return False, "缓存证据没有记录客户存储桶路线"
        expected_route = str(route_requirement.get("media_transport_route") or "").strip()
        cached_media_route = str(
            cached_route.get("media_transport_route")
            or transport.get("media_transport_route")
            or manifest_payload.get("media_transport_route")
            or ""
        ).strip()
        if expected_route and not cached_media_route:
            return False, "缓存证据缺少媒体路线记录"
        if expected_route and cached_media_route != expected_route:
            return (
                False,
                f"缓存媒体路线 {cached_media_route or '未记录'} 与当前路线 {expected_route} 不一致",
            )
        if expected_route != "user_bucket_signed_url":
            return True, ""

        def as_int(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        try:
            evidence_dir = Path(str(manifest_path or "")).parent
            story_manifest = json.loads(
                (evidence_dir / "story_buckets_manifest.json").read_text(
                    encoding="utf-8-sig",
                    errors="replace",
                )
                or "{}"
            )
        except (OSError, json.JSONDecodeError):
            story_manifest = {}
        buckets = story_manifest.get("buckets") if isinstance(story_manifest, dict) else []
        buckets = buckets if isinstance(buckets, list) else []
        remote_bucket_count = as_int(transport.get("remote_bucket_video_count"), 0)
        signed_count = 0
        route_count = 0
        for item in buckets:
            if not isinstance(item, dict):
                continue
            item_route = str(item.get("media_transport_route") or "").strip()
            if item_route == "user_bucket_signed_url":
                route_count += 1
            video_bucket = item.get("video_bucket") if isinstance(item.get("video_bucket"), dict) else {}
            signed_url = str(
                item.get("bucket_video_signed_url")
                or item.get("bucket_video_url")
                or video_bucket.get("online")
                or ""
            ).strip()
            if signed_url:
                signed_count += 1
        expected_count = len(buckets)
        if expected_count > 0 and signed_count < expected_count and remote_bucket_count < expected_count:
            return (
                False,
                f"缓存客户桶视频不完整：签名视频 {signed_count}/{expected_count}，清单记录 {remote_bucket_count}/{expected_count}",
            )
        if expected_count > 0 and route_count not in {0, expected_count}:
            return False, f"缓存剧情桶媒体路线不完整：{route_count}/{expected_count}"
        return True, ""

    def restore_video_copywriting_recognition_from_recent_cache(
        self,
        task_id,
        video_path,
        selected_model=None,
        max_age_seconds=VIDEO_COPYWRITING_RECOGNITION_RESULT_CACHE_SECONDS,
    ):
        if str(os.environ.get("SHUYING_DISABLE_RECENT_RECOGNITION_CACHE", "") or "").strip().lower() in {"1", "true", "yes", "on"}:
            self.append_backend_log("二十四小时识别缓存已按环境开关跳过，将重新执行完整识别。", level="INFO")
            return False
        if not hasattr(self, "resolve_video_copywriting_latest_project_manifest_for_video"):
            return False
        try:
            manifest_path_text = self.resolve_video_copywriting_latest_project_manifest_for_video(
                "",
                video_path=video_path,
            )
        except Exception as error:
            self.append_backend_log(f"二十四小时识别缓存检查失败，将重新识别：{redact_ai_secret(str(error))[:160]}", level="WARN")
            return False
        manifest_path = Path(str(manifest_path_text or ""))
        if not manifest_path.exists() or not manifest_path.is_file():
            return False
        evidence_dir = manifest_path.parent
        manifest_payload = None

        def read_manifest_payload():
            nonlocal manifest_payload
            if manifest_payload is not None:
                return manifest_payload
            try:
                manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                self.append_backend_log(f"识别缓存模型签名读取失败，将重新识别：{redact_ai_secret(str(error))[:160]}", level="INFO")
                manifest_payload = {}
            return manifest_payload

        if hasattr(self, "inspect_video_copywriting_full_writing_evidence_state"):
            state = self.inspect_video_copywriting_full_writing_evidence_state(str(manifest_path))
            if not state.get("ok"):
                self.append_backend_log(
                    "识别缓存不是完整全感知写作证据，已跳过复用并重新识别："
                    + str(state.get("reason") or "证据不完整")[:220],
                    level="INFO",
                )
                return False
        elif not ((evidence_dir / "final_story_track.json").exists() and (evidence_dir / "writing_event_track.json").exists()):
            return False
        requested_model = str(selected_model or "").strip()
        if requested_model:
            manifest_payload = read_manifest_payload()
            if not manifest_payload:
                return False
            manifest_model = str((manifest_payload or {}).get("selected_model") or "").strip()
            if not manifest_model:
                self.append_backend_log(
                    "识别缓存缺少模型签名，已跳过二十四小时整包复用，避免误用旧模型结果。",
                    level="INFO",
                )
                return False
            if manifest_model != requested_model:
                self.append_backend_log(
                    f"识别缓存模型不一致，重新识别：缓存模型 {manifest_model}，当前模型 {requested_model}。",
                    level="INFO",
                )
                return False
        try:
            route_requirement = self.resolve_video_copywriting_recent_cache_route_requirement(requested_model)
        except Exception as error:
            self.append_backend_log(redact_ai_secret(str(error))[:240], level="INFO")
            return False
        if route_requirement.get("has_user_bucket") is True:
            manifest_payload = read_manifest_payload()
            route_ok, route_reason = self.inspect_video_copywriting_cached_route_compatibility(
                manifest_path,
                manifest_payload,
                route_requirement,
            )
            if not route_ok:
                self.append_backend_log(
                    "当前已配置客户存储桶，旧识别缓存未证明同一路线，已跳过复用并重新识别："
                    + str(route_reason or "客户桶路线不匹配")[:220],
                    level="INFO",
                )
                return False
        try:
            age_seconds = max(time.time() - manifest_path.stat().st_mtime, 0.0)
        except OSError:
            return False
        if age_seconds > float(max_age_seconds or 0):
            self.append_backend_log(
                f"识别缓存已超过二十四小时，重新识别以保证证据新鲜度：缓存年龄 {age_seconds / 3600:.1f} 小时。",
                level="INFO",
            )
            return False
        try:
            rebuilt_payload, rebuilt_source = self.build_video_copywriting_jiying_style_recognized_text(
                "",
                str(manifest_path),
            )
        except Exception as error:
            self.append_backend_log(f"二十四小时识别缓存恢复失败，将重新识别：{redact_ai_secret(str(error))[:160]}", level="WARN")
            return False
        rebuilt_payload = str(rebuilt_payload or "").strip()
        if not rebuilt_payload:
            return False

        def apply_cache_hit():
            if task_id != self.video_copywriting_task_id:
                return
            self.video_copywriting_running = False
            self.video_copywriting_project_evidence_path = str(manifest_path)
            self.video_copywriting_last_result = rebuilt_payload
            self.video_copywriting_last_result_video_path = str(video_path or "")
            self.video_copywriting_last_script = ""
            self.video_copywriting_last_script_increment_ratio = None
            self.video_copywriting_messages = []
            self.video_copywriting_conversation_memory = []
            self.video_copywriting_turns = 0
            self.video_copywriting_failed_video_path = ""
            self.video_copywriting_failed_reason = ""
            self.video_copywriting_current_subtitles = []
            self.video_copywriting_current_audio_segments = []
            self.video_copywriting_current_audio_info = {"enabled": False, "status": "已复用二十四小时内识别缓存"}
            self.video_copywriting_progress_done = True
            self.video_copywriting_progress_pending_success_dialog = False
            self.video_copywriting_progress_finished_elapsed = 0.0
            self.append_backend_log(
                f"二十四小时识别缓存命中：已直接复用完整项目证据包，未重新抽帧、未重新 ASR、未重新调用识别模型；来源：{rebuilt_source or manifest_path.name}；缓存年龄 {age_seconds / 60:.1f} 分钟。"
            )
            cache_detail = "已复用二十四小时内完整识别结果，可以直接生成文案"
            self.finish_video_copywriting_cached_recognition_progress(task_id, cache_detail)
            self.set_video_copywriting_progress(
                1.0,
                "识别缓存命中",
                hint=cache_detail,
                color="#66f2a6",
                running=False,
            )
            self.set_video_copywriting_status("识别缓存命中，可以开始对话写文案", "#66f2a6")
            if hasattr(self, "preheat_video_copywriting_full_writing_evidence_cache"):
                self.preheat_video_copywriting_full_writing_evidence_cache(task_id, rebuilt_payload, str(manifest_path))
            self.render_video_copywriting_messages()
            self.refresh_video_copywriting_increment_ratio_label()
            self.update_video_copywriting_export_button_state()
            self.refresh_video_copywriting_video_state()

        self.after(0, apply_cache_hit)
        return True

    def start_video_copywriting_recognition(self):
        if self.video_copywriting_running:
            return
        video_path = self.video_copywriting_video_path.get().strip()
        if not video_path:
            messagebox.showinfo("提示", "请先选择一个视频文件。")
            return
        if not Path(video_path).exists():
            messagebox.showerror("视频不存在", "当前视频文件找不到了，请重新选择。")
            return
        resume_from_previous_failure = video_path == getattr(self, "video_copywriting_failed_video_path", "")
        previous_failure_reason = getattr(self, "video_copywriting_failed_reason", "") or "这个视频上次识别失败。"
        provider = self.get_active_ai_provider_settings()
        selected_model = self.video_copywriting_model_var.get().strip()
        runtime_model = self.resolve_video_copywriting_runtime_model(selected_model, provider)
        selected_model_is_auto = is_video_copywriting_auto_fast_model(selected_model)
        if not runtime_model:
            self.set_video_copywriting_status("未识别到视觉模型，视频识别暂不可用；其他文案功能正常。", "#ffd863")
            messagebox.showinfo(
                "缺少视觉模型",
                "当前 API 令牌可以继续用于洗稿、提取字幕、字幕核对和对话写文案。\n\n"
                "但视频识别需要支持图片/视觉输入的模型；请在 AI 设置里识别或配置视觉模型后再使用视频识别。",
            )
            self.refresh_video_copywriting_video_state()
            return
        self.video_copywriting_task_id += 1
        task_id = self.video_copywriting_task_id
        self.video_copywriting_running = True
        self.video_copywriting_last_result = ""
        self.video_copywriting_last_result_video_path = ""
        self.video_copywriting_messages = []
        self.video_copywriting_conversation_memory = []
        self.video_copywriting_turns = 0
        self.video_copywriting_progress_done = False
        self.video_copywriting_progress_ratio = 0.0
        self.video_copywriting_progress_target_ratio = 0.0
        self.video_copywriting_progress_cap_ratio = 0.0
        self.video_copywriting_progress_started_at = time.monotonic()
        self.video_copywriting_progress_finished_elapsed = None
        self.video_copywriting_progress_pulse = 0
        self.video_copywriting_progress_last_animation_at = 0.0
        self.video_copywriting_progress_pending_final = False
        self.video_copywriting_progress_pending_final_text = ""
        self.video_copywriting_progress_pending_final_hint = ""
        self.video_copywriting_progress_pending_final_color = ""
        self.video_copywriting_progress_pending_success_dialog = False
        ai_total_frontend_job = getattr(self, "video_copywriting_ai_total_frontend_job", None)
        if ai_total_frontend_job:
            try:
                self.after_cancel(ai_total_frontend_job)
            except Exception:
                pass
        self.video_copywriting_ai_total_frontend_job = None
        self.video_copywriting_ai_total_frontend_pending = None
        if hasattr(self, "update_video_copywriting_elapsed_label"):
            self.update_video_copywriting_elapsed_label()
        self.video_copywriting_current_audio_segments = []
        self.video_copywriting_current_audio_info = {"enabled": False, "status": "未启用音频 ASR"}
        self.video_copywriting_force_local_images_task_id = 0
        self.video_copywriting_force_local_images_reason = ""
        self.video_copywriting_recognition_model_failures = {}
        self.video_copywriting_recognition_model_failure_reasons = {}
        self.video_copywriting_recognition_model_permanent_failures = set()
        self.video_copywriting_ai_provider_blocked = {}
        self.video_copywriting_ai_provider_verified_keys = set()
        self.video_copywriting_logged_model_fallbacks = set()
        self.video_copywriting_selected_model_raw = selected_model
        self.video_copywriting_runtime_recognition_model = runtime_model
        # Auto mode resolves once at task start. Every later batch keeps the
        # same model; retries must never become an implicit model switch.
        self.video_copywriting_allow_recognition_model_switch = False
        with getattr(self, "video_copywriting_ai_fallback_lock", threading.Lock()):
            self.video_copywriting_ai_fallback_inflight = {}
        self.video_copywriting_backend_progress_cache = {}
        self.video_copywriting_backend_started_at = time.monotonic()
        self.cancel_backend_live_progress_animation()
        with getattr(self, "backend_log_lock", threading.Lock()):
            self.backend_log_lines.clear()
            self.backend_log_status_cache.clear()
            self.backend_live_progress_text = ""
            self.backend_live_progress_text_dirty = False
            self.backend_live_progress_text_built_at = 0.0
            self.backend_live_progress_ratio = 0.0
            self.backend_live_progress_target_ratio = 0.0
            self.backend_live_progress_cap_ratio = 0.0
            self.backend_live_progress_task_id = task_id
            self.backend_live_progress_last_animation_at = 0.0
            self.backend_live_progress_stage = ""
            self.backend_live_progress_detail = ""
            self.backend_live_progress_level = "INFO"
            self.backend_live_progress_tasks = {}
            self.backend_live_progress_stage_history = {}
        model_mode = "自动选择最快视觉模型" if selected_model_is_auto else "手动选择视觉模型"
        self.append_backend_log(f"全感知任务启动\n视频源(video)：{video_path}\n识别模型(model)：{runtime_model}\n模型选择(mode)：{model_mode}")
        if resume_from_previous_failure:
            self.append_backend_log(f"检测到同一视频上次未完成，将启用片段级断点续跑；已成功片段直接复用，只补跑缺失片段。上次原因：{redact_ai_secret(previous_failure_reason)[:160]}")
        self.append_video_copywriting_backend_progress("准备", 0.02, "任务进入队列，正在初始化视频、模型和硬件加速", task_id=task_id, force=True)
        self.set_video_copywriting_progress(0.02, "正在准备全感知识别", hint="准备视频、模型、GPU/CPU 加速和识别任务", cap=0.055, running=True)
        self.set_video_copywriting_status("正在准备全感知识别", "#ffd863")
        self.append_video_copywriting_message("system", "正在识别视频，请稍候。")
        self.refresh_video_copywriting_video_state()
        def launch_worker():
            if task_id != self.video_copywriting_task_id:
                return
            threading.Thread(
                target=self._video_copywriting_recognition_worker,
                args=(task_id, video_path, runtime_model),
                daemon=True,
            ).start()

        self.after(120, launch_worker)

    def run_video_copywriting_startup_checks(self, task_id, video_path, runtime_model):
        if task_id != self.video_copywriting_task_id:
            return
        try:
            self.append_video_copywriting_backend_progress(
                "准备",
                0.025,
                "后台自检依赖、硬件加速和质量签名，不阻塞界面",
                task_id=task_id,
                force=True,
                task_key="startup-checks",
            )
            self.start_video_copywriting_dependency_install_if_needed(task_id=task_id)
            if task_id != self.video_copywriting_task_id:
                return
            self.ensure_video_copywriting_quality_self_test(video_path, runtime_model, task_id=task_id)
        except Exception as error:
            message = redact_ai_secret(str(error) or error.__class__.__name__)
            self.append_backend_log(f"视频识别启动自检暂未完成，继续走兼容识别流程。", level="INFO")
            self.append_video_copywriting_backend_progress(
                "准备",
                getattr(self, "backend_live_progress_target_ratio", 0.025),
                "启动自检暂未完成，继续识别",
                task_id=task_id,
                force=True,
                level="INFO",
                task_key="startup-checks",
            )

    def launch_video_copywriting_startup_checks(self, task_id, video_path, runtime_model):
        if task_id != self.video_copywriting_task_id:
            return
        thread = threading.Thread(
            target=self.run_video_copywriting_startup_checks,
            args=(task_id, video_path, runtime_model),
            daemon=True,
        )
        thread.start()

    def _video_copywriting_recognition_worker(self, task_id, video_path, selected_model):
        runtime_getter = getattr(self, "get_agent_runtime_for_task", None)
        runtime = runtime_getter() if callable(runtime_getter) else getattr(self, "agent_runtime", None)
        if runtime is not None:
            return runtime.run_component_task(
                "video_recognition",
                task_id,
                instruction="识别完整视频并生成可供电影解说使用的剧情证据",
                model=selected_model,
                context={
                    "video_path": video_path,
                    "movie_name": self.get_movie_name() if hasattr(self, "get_movie_name") else "",
                },
                executor=lambda: self._video_copywriting_recognition_worker_impl(
                    task_id,
                    video_path,
                    selected_model,
                ),
            )
        return self._video_copywriting_recognition_worker_impl(task_id, video_path, selected_model)

    def _video_copywriting_recognition_worker_impl(self, task_id, video_path, selected_model):
        self.trim_video_copywriting_runtime_memory_before_recognition()
        if task_id != self.video_copywriting_task_id:
            return
        self.launch_video_copywriting_startup_checks(task_id, video_path, selected_model)
        if self.restore_video_copywriting_recognition_from_recent_cache(task_id, video_path, selected_model=selected_model):
            return
        last_error = None
        for attempt in range(1, VIDEO_COPYWRITING_AUTO_RETRY_LIMIT + 2):
            if task_id != self.video_copywriting_task_id:
                return
            try:
                result = self.run_video_copywriting_full_recognition(video_path, selected_model, task_id)
                if not result:
                    raise RuntimeError("模型没有返回可用识别内容。")
                try:
                    rebuilt_payload, rebuilt_source = self.build_video_copywriting_jiying_style_recognized_text(
                        str(result or "").strip(),
                        getattr(self, "video_copywriting_project_evidence_path", ""),
                    )
                except Exception:
                    rebuilt_payload, rebuilt_source = str(result or "").strip(), ""
                finish_payload = {
                    "recognized_payload": str(result or "").strip(),
                    "rebuilt_payload": rebuilt_payload or str(result or "").strip(),
                    "rebuilt_source": rebuilt_source,
                }
                self.after(0, lambda payload=finish_payload: self.finish_video_copywriting_recognition(task_id, True, payload))
                return
            except Exception as error:
                last_error = error
                if isinstance(error, VideoCopywritingRecognitionFatalError):
                    message = redact_ai_secret(str(error) or error.__class__.__name__)
                    self.append_backend_log(f"识别失败，已停止本轮任务：{message[:240]}", level="ERROR")
                    self.append_video_copywriting_backend_progress(
                        "失败",
                        0.0,
                        message[:240],
                        task_id=task_id,
                        force=True,
                        level="ERROR",
                        task_key="fatal-recognition-failed",
                    )
                    self.after(0, lambda message=message: self.finish_video_copywriting_recognition(task_id, False, message))
                    return
                if hasattr(self, "is_video_copywriting_ai_provider_blocked") and self.is_video_copywriting_ai_provider_blocked(selected_model, task_id=task_id):
                    reason = self.get_video_copywriting_ai_provider_block_reason() if hasattr(self, "get_video_copywriting_ai_provider_block_reason") else str(error)
                    self.append_backend_log(f"识别已停止：当前 AI 通道不可用，已保留全部断点缓存。{redact_ai_secret(reason)[:180]}", level="ERROR")
                    self.after(0, lambda reason=reason: self.finish_video_copywriting_recognition(task_id, False, f"当前 AI 通道不可用，已保留断点缓存：{reason}"))
                    return
                retry_index = attempt
                if retry_index <= VIDEO_COPYWRITING_AUTO_RETRY_LIMIT and task_id == self.video_copywriting_task_id:
                    message = redact_ai_secret(str(error) or error.__class__.__name__)
                    self.append_backend_log(f"识别失败，准备自动重试 {retry_index}/{VIDEO_COPYWRITING_AUTO_RETRY_LIMIT}：{message}", level="ERROR")
                    self.append_video_copywriting_backend_progress(
                        "AI批量全感知识别",
                        getattr(self, "backend_live_progress_target_ratio", 0.0),
                        f"识别失败，准备自动重试 {retry_index}/{VIDEO_COPYWRITING_AUTO_RETRY_LIMIT}",
                        task_id=task_id,
                        force=True,
                        level="ERROR",
                        task_key=f"auto-retry-{retry_index}",
                    )
                    time.sleep(min(2.5 * retry_index, 5.0))
                    continue
                self.after(0, lambda error=error: self.finish_video_copywriting_recognition(task_id, False, str(error)))
                return

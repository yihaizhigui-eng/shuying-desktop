# -*- coding: utf-8 -*-
"""Service objects, auth dialogs, and backend console state."""

from __future__ import annotations

import threading
import time

from .app_initialization_config import (
    VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER,
    AggregateAIAPI,
    load_bucket_proxy_settings,
    load_license_status,
)


class AppInitializationServicesMixin:
    def initialize_service_state(self):
        self.nav_cards = {}
        self.top_step_buttons = {}
        self.prompt_step_buttons = {}
        self.active_nav_title = ""
        self._responsive_job = None
        self.extract_extension_address = "chrome://extensions/"
        self.ai_api = AggregateAIAPI()
        self.ai_api_settings = self.ai_api.settings
        self.bucket_proxy_settings = load_bucket_proxy_settings()
        self.dialogue_model_var.set(self.get_default_dialogue_model_choice())
        self.install_dialogue_model_sync_trace()
        self.video_copywriting_model_var.set(self.get_video_copywriting_default_selected_model())
        self.install_video_copywriting_model_sync_trace()
        self.video_copywriting_chat_model_var.set(VIDEO_COPYWRITING_CHAT_MODEL_PLACEHOLDER)
        self.license_status = load_license_status()
        self.license_last_sync_at = time.monotonic()
        self.license_sync_in_progress = False
        self.license_sync_generation = 0
        self.settings_dialog = None
        self.bucket_proxy_dialog = None
        self.license_dialog = None
        self.member_center_dialog = None
        self.member_name_dialog = None
        self.login_dialog = None
        self.login_loading_overlay = None
        self.login_loading_canvas = None
        self.login_loading_label = None
        self.login_loading_job = None
        self.login_loading_step = 0
        self.login_submit_in_progress = False
        self.member_renewal_submit_in_progress = False
        self.member_renewal_submit_generation = 0
        self.member_renewal_loading_job = None
        self.member_renewal_loading_step = 0
        self.auto_login_in_progress = False
        self.auto_login_generation = 0
        self.register_submit_in_progress = False
        self.register_dialog = None
        self.activation_dialog = None
        self.register_captcha_code = ""
        self.register_email_code_sending = False
        self.register_email_code_available_at = 0.0
        self.register_email_code_countdown_job = None
        self.password_reset_dialog = None
        self.password_reset_dialog_mode = "reset"
        self.password_reset_submit_in_progress = False
        self.password_reset_email_code_sending = False
        self.password_reset_email_code_available_at = 0.0
        self.password_reset_email_code_countdown_job = None
        self.subtitle_settings_dialog = None
        self.profile_menu = None
        self.profile_menu_close_job = None
        self.backend_console_dialog = None
        self.backend_console_text = None
        self.backend_console_rendered_text = ""
        self.backend_log_lines = []
        self.backend_log_status_cache = {}
        self.backend_log_max_lines = 1500
        self.backend_log_lock = threading.Lock()
        self.backend_ui_click_bound = False
        self.backend_ui_click_last_key = ""
        self.backend_ui_click_last_at = 0.0
        self.backend_live_progress_text = ""
        self.backend_live_progress_text_dirty = False
        self.backend_live_progress_text_built_at = 0.0
        self.backend_live_progress_ratio = 0.0
        self.backend_live_progress_target_ratio = 0.0
        self.backend_live_progress_cap_ratio = 0.0
        self.backend_live_progress_stage = ""
        self.backend_live_progress_detail = ""
        self.backend_live_progress_level = "INFO"
        self.backend_live_progress_tasks = {}
        self.backend_live_progress_stage_history = {}
        self.backend_live_progress_job = None
        self.backend_live_progress_task_id = None
        self.backend_live_progress_last_animation_at = 0.0
        self.backend_console_refresh_job = None
        self.backend_console_refresh_due_at = 0.0
        self.backend_compact_summary_limit = 8
        self.video_copywriting_backend_progress_cache = {}
        self.video_copywriting_ai_total_frontend_pending = None
        self.video_copywriting_ai_total_frontend_job = None
        self.video_copywriting_backend_started_at = 0.0
        self.license_refresh_job = None
        self.temp_cleanup_job = None
        self.temp_cleanup_running = False
        self.agent_runtime = None
        self.agent_runtime_error = ""
        self.agent_runtime_lock = threading.RLock()
        self.agent_runtime_preload_job = None
        self.agent_runtime_preloading = False

    def ensure_agent_runtime(self, *, log_errors=True):
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None:
            return runtime
        lock = getattr(self, "agent_runtime_lock", None)
        if lock is None:
            lock = threading.RLock()
            self.agent_runtime_lock = lock
        with lock:
            runtime = getattr(self, "agent_runtime", None)
            if runtime is not None:
                return runtime
            try:
                from shuying_app.agent_runtime import create_workbench_agent_runtime

                runtime = create_workbench_agent_runtime(self)
                self.agent_runtime = runtime
                self.agent_runtime_error = ""
                return runtime
            except Exception as error:
                self.agent_runtime_error = str(error)
                if log_errors:
                    self._log_agent_runtime_error(error)
                return None

    def get_agent_runtime_for_task(self):
        return self.ensure_agent_runtime(log_errors=True)

    def _log_agent_runtime_error(self, error):
        message = f"\u603bAgent\u521d\u59cb\u5316\u5931\u8d25\uff1a{str(error)[:240]}"

        def emit():
            try:
                self.append_backend_log(message, level="ERROR")
            except Exception:
                pass

        if threading.current_thread() is threading.main_thread():
            emit()
            return
        try:
            self.after(0, emit)
        except Exception:
            pass

    def schedule_agent_runtime_preload(self, delay=1800):
        if getattr(self, "agent_runtime", None) is not None:
            self.agent_runtime_preload_job = None
            return
        if getattr(self, "agent_runtime_preloading", False):
            return
        delay_ms = max(int(delay or 0), 0)
        if delay_ms:
            if getattr(self, "agent_runtime_preload_job", None):
                return
            def run_delayed_preload():
                self.agent_runtime_preload_job = None
                self.schedule_agent_runtime_preload(delay=0)

            try:
                self.agent_runtime_preload_job = self.after(delay_ms, run_delayed_preload)
                return
            except Exception:
                pass
        self.agent_runtime_preloading = True

        def preload():
            try:
                self.ensure_agent_runtime(log_errors=True)
            finally:
                def finish():
                    self.agent_runtime_preloading = False
                    self.agent_runtime_preload_job = None

                try:
                    self.after(0, finish)
                except Exception:
                    finish()

        threading.Thread(target=preload, name="agent-runtime-preload", daemon=True).start()

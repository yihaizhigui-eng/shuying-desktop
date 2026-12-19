# -*- coding: utf-8 -*-
"""Application child process management and close handling."""

from __future__ import annotations

import os
import threading
import tkinter as tk
from pathlib import Path
from shuying_app.app.startup_errors import write_startup_trace
from shuying_app.config import paths as modular_paths
from shuying_app.services import process_manager as modular_process_manager

try:
    import winsound
except ImportError:
    winsound = None

_deps = {}
BASE_DIR = modular_paths.base_dir()
LICENSE_STATUS_PATH = modular_paths.runtime_config_file("license_status.json")
RUNTIME_CACHE_REPORT_PATH = modular_paths.runtime_state_dir() / "cache" / "runtime_cleanup_report.json"
TEMP_CLEANUP_INTERVAL_MS = 30 * 60 * 1000
TEMP_CLEANUP_RETENTION_SECONDS = 24 * 60 * 60
TEMP_TASK_FINISH_CLEANUP_DELAY_MS = 2 * 60 * 1000
RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS = TEMP_CLEANUP_RETENTION_SECONDS
RUNTIME_CACHE_EXCLUDED_DIR_NAMES = ()
RUNTIME_CACHE_SECRET_KEYS = ()
RUNTIME_CACHE_SIGNED_URL_KEYS = ()
RUNTIME_CACHE_TOKEN_GRACE_SECONDS = 600
FFMPEG_HWACCEL_CACHE = {}


def configure_lifecycle_process_close_dependencies(**deps):
    global BASE_DIR, LICENSE_STATUS_PATH, RUNTIME_CACHE_REPORT_PATH
    global TEMP_CLEANUP_INTERVAL_MS, TEMP_CLEANUP_RETENTION_SECONDS, TEMP_TASK_FINISH_CLEANUP_DELAY_MS
    global RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS, RUNTIME_CACHE_EXCLUDED_DIR_NAMES
    global RUNTIME_CACHE_SECRET_KEYS, RUNTIME_CACHE_SIGNED_URL_KEYS, RUNTIME_CACHE_TOKEN_GRACE_SECONDS
    global FFMPEG_HWACCEL_CACHE
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    LICENSE_STATUS_PATH = deps.get("LICENSE_STATUS_PATH", LICENSE_STATUS_PATH)
    RUNTIME_CACHE_REPORT_PATH = deps.get("RUNTIME_CACHE_REPORT_PATH", RUNTIME_CACHE_REPORT_PATH)
    TEMP_CLEANUP_INTERVAL_MS = deps.get("TEMP_CLEANUP_INTERVAL_MS", TEMP_CLEANUP_INTERVAL_MS)
    TEMP_CLEANUP_RETENTION_SECONDS = deps.get("TEMP_CLEANUP_RETENTION_SECONDS", TEMP_CLEANUP_RETENTION_SECONDS)
    TEMP_TASK_FINISH_CLEANUP_DELAY_MS = deps.get("TEMP_TASK_FINISH_CLEANUP_DELAY_MS", TEMP_TASK_FINISH_CLEANUP_DELAY_MS)
    RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS = deps.get("RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS", RUNTIME_CACHE_CLEANUP_RETENTION_SECONDS)
    RUNTIME_CACHE_EXCLUDED_DIR_NAMES = deps.get("RUNTIME_CACHE_EXCLUDED_DIR_NAMES", RUNTIME_CACHE_EXCLUDED_DIR_NAMES)
    RUNTIME_CACHE_SECRET_KEYS = deps.get("RUNTIME_CACHE_SECRET_KEYS", RUNTIME_CACHE_SECRET_KEYS)
    RUNTIME_CACHE_SIGNED_URL_KEYS = deps.get("RUNTIME_CACHE_SIGNED_URL_KEYS", RUNTIME_CACHE_SIGNED_URL_KEYS)
    RUNTIME_CACHE_TOKEN_GRACE_SECONDS = deps.get("RUNTIME_CACHE_TOKEN_GRACE_SECONDS", RUNTIME_CACHE_TOKEN_GRACE_SECONDS)
    FFMPEG_HWACCEL_CACHE = deps.get("FFMPEG_HWACCEL_CACHE", FFMPEG_HWACCEL_CACHE)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"app lifecycle dependency not configured: {name}")
    return value


def is_membership_valid_status(*args, **kwargs):
    return _dep("is_membership_valid_status")(*args, **kwargs)


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


def save_license_status(*args, **kwargs):
    return _dep("save_license_status")(*args, **kwargs)

class AppLifecycleProcessCloseMixin:
    def install_app_window_state_handlers(self):
        if getattr(self, "app_window_state_handlers_installed", False):
            return
        self.app_window_state_handlers_installed = True
        self.managed_child_windows = []
        try:
            self.bind("<Map>", self._on_app_window_mapped, add="+")
            self.bind("<Unmap>", self._on_app_window_unmapped, add="+")
        except tk.TclError:
            pass

    def register_managed_child_window(self, window):
        if window is self:
            return
        windows = getattr(self, "managed_child_windows", None)
        if windows is None:
            windows = []
            self.managed_child_windows = windows
        if window not in windows:
            windows.append(window)
        try:
            is_modal = window.grab_current() is window
        except tk.TclError:
            is_modal = False
        setattr(window, "_shuying_modal_window", bool(is_modal))
        setattr(window, "_shuying_restore_grab", bool(is_modal))
        try:
            window.bind("<Destroy>", lambda event, child=window: self.cleanup_managed_child_window(child) if event.widget is child else None, add="+")
            window.bind("<Unmap>", lambda event, child=window: self._on_managed_child_unmapped(event, child), add="+")
            window.bind("<Map>", lambda event, child=window: self._on_managed_child_mapped(event, child), add="+")
        except tk.TclError:
            pass

    def cleanup_managed_child_window(self, window):
        try:
            if window.grab_current() is window:
                window.grab_release()
        except tk.TclError:
            pass
        self.unregister_managed_child_window(window)

    def unregister_managed_child_window(self, window):
        windows = getattr(self, "managed_child_windows", None)
        if not windows:
            return
        try:
            windows.remove(window)
        except ValueError:
            pass

    def iter_existing_managed_child_windows(self):
        existing = []
        for window in list(getattr(self, "managed_child_windows", []) or []):
            try:
                if window.winfo_exists():
                    existing.append(window)
                    continue
            except tk.TclError:
                pass
            self.unregister_managed_child_window(window)
        return existing

    def release_managed_window_grabs(self):
        for window in self.iter_existing_managed_child_windows():
            try:
                if window.grab_current() is window:
                    window.grab_release()
            except tk.TclError:
                pass

    def _is_modal_child_window(self, window):
        return bool(getattr(window, "_shuying_modal_window", False) or getattr(window, "_shuying_restore_grab", False))

    def _on_app_window_unmapped(self, event):
        if event.widget is not self or getattr(self, "app_closing", False):
            return
        try:
            iconic = self.state() == "iconic"
        except tk.TclError:
            iconic = False
        if iconic:
            self.app_main_window_iconified = True
            self.after_idle(self._minimize_modal_child_windows)

    def _on_app_window_mapped(self, event):
        if event.widget is not self or getattr(self, "app_closing", False):
            return
        if not getattr(self, "app_main_window_iconified", False):
            return
        self.app_main_window_iconified = False
        self.after(80, self.restore_modal_child_windows)

    def _on_managed_child_unmapped(self, event, window):
        if event.widget is not window or getattr(self, "app_closing", False):
            return
        if not self._is_modal_child_window(window):
            return
        try:
            if window.state() == "iconic":
                setattr(window, "_shuying_restore_grab", True)
                if not getattr(window, "_shuying_minimized_with_main", False):
                    setattr(window, "_shuying_user_iconified", True)
                if window.grab_current() is window:
                    window.grab_release()
        except tk.TclError:
            pass

    def _on_managed_child_mapped(self, event, window):
        if event.widget is not window or getattr(self, "app_closing", False):
            return
        if not self._is_modal_child_window(window):
            return
        try:
            setattr(window, "_shuying_user_iconified", False)
            if getattr(window, "_shuying_restore_grab", False) and window.state() != "withdrawn":
                window.grab_set()
        except tk.TclError:
            pass

    def _minimize_modal_child_windows(self):
        for window in self.iter_existing_managed_child_windows():
            if not self._is_modal_child_window(window):
                continue
            try:
                setattr(window, "_shuying_restore_grab", True)
                setattr(window, "_shuying_minimized_with_main", True)
                setattr(window, "_shuying_user_iconified", False)
                if window.grab_current() is window:
                    window.grab_release()
            except tk.TclError:
                pass
            try:
                if window.state() not in {"iconic", "withdrawn"}:
                    window.iconify()
            except tk.TclError:
                pass

    def restore_modal_child_windows(self):
        if getattr(self, "app_closing", False):
            return
        try:
            if self.state() == "iconic":
                return
        except tk.TclError:
            return
        modal_windows = [
            window
            for window in self.iter_existing_managed_child_windows()
            if self._is_modal_child_window(window)
            and not getattr(window, "_shuying_user_iconified", False)
            and (getattr(window, "_shuying_minimized_with_main", False) or self._window_is_visible(window))
        ]
        if not modal_windows:
            return
        try:
            self.deiconify()
            self.lift()
        except tk.TclError:
            pass
        for window in modal_windows:
            try:
                if window.state() == "iconic" and getattr(window, "_shuying_minimized_with_main", False):
                    window.deiconify()
                    setattr(window, "_shuying_minimized_with_main", False)
                if window.state() != "withdrawn":
                    window.lift()
            except tk.TclError:
                pass
        active_window = modal_windows[-1]
        try:
            if active_window.state() != "withdrawn":
                active_window.deiconify()
                active_window.lift()
                active_window.focus_force()
                active_window.grab_set()
                setattr(active_window, "_shuying_restore_grab", True)
        except tk.TclError:
            pass

    def _window_is_visible(self, window):
        try:
            return window.state() not in {"iconic", "withdrawn"}
        except tk.TclError:
            return False

    def register_child_process(self, process, label="", apply_limits=True):
        return modular_process_manager.register_child_process(
            self,
            process,
            label,
            apply_limits=apply_limits,
        )

    def unregister_child_process(self, process):
        return modular_process_manager.unregister_child_process(self, process)

    def terminate_process_tree(self, process, timeout=1.5):
        return modular_process_manager.terminate_process_tree(self, process, timeout=timeout)

    def terminate_all_child_processes(self):
        return modular_process_manager.terminate_all_child_processes(self, timeout=1.0)

    def force_exit_app_process(self):
        try:
            voice_clone_backend = None
            try:
                from shuying_app.features.voice_clone import backend as voice_clone_backend

                voice_clone_backend.stop_daemon(force=True, cleanup_cache=True)
            except Exception:
                pass
            self.terminate_all_child_processes()
            if voice_clone_backend is not None:
                try:
                    voice_clone_backend.cleanup_voice_clone_transient_cache()
                except Exception:
                    pass
        finally:
            os._exit(0)

    def cleanup_app_close_background(self):
        if getattr(self, "app_close_cleanup_started", False):
            return
        self.app_close_cleanup_started = True
        try:
            voice_clone_backend = None
            try:
                from shuying_app.features.voice_clone import backend as voice_clone_backend

                voice_clone_backend.stop_daemon(force=True, cleanup_cache=True)
            except Exception:
                pass
            try:
                if winsound is not None:
                    winsound.PlaySound(None, 0)
            except Exception:
                pass
            self.terminate_all_child_processes()
            if voice_clone_backend is not None:
                try:
                    voice_clone_backend.cleanup_voice_clone_transient_cache()
                except Exception:
                    pass
            try:
                self.cleanup_video_audio_files()
            except Exception:
                pass
            try:
                self.cleanup_all_runtime_caches(include_memory=True)
            except Exception:
                pass
        except Exception:
            pass

    def install_window_manager_app_close(self, window, close_callback=None):
        try:
            if window is self:
                window.protocol("WM_DELETE_WINDOW", self.on_app_close)
                return
            self.register_managed_child_window(window)

            def close_window():
                self.unregister_managed_child_window(window)
                try:
                    if window.grab_current() is window:
                        window.grab_release()
                except tk.TclError:
                    pass
                if callable(close_callback):
                    close_callback()
                    return
                try:
                    window.destroy()
                except tk.TclError:
                    pass

            window.protocol("WM_DELETE_WINDOW", close_window)
        except tk.TclError:
            pass

    def on_app_close(self):
        write_startup_trace("on_app_close enter")
        if getattr(self, "app_closing", False):
            write_startup_trace("on_app_close ignored already closing")
            return
        self.append_backend_log("用户请求关闭主程序")
        self.app_closing = True
        runtime = getattr(self, "agent_runtime", None)
        if runtime is not None:
            try:
                runtime.cancel_all_tasks()
            except Exception:
                pass
        exit_timer = threading.Timer(8.0, self.force_exit_app_process)
        exit_timer.daemon = False
        exit_timer.start()
        self.subtitle_cancel_requested = True
        self.dialogue_cancel_requested = True
        self.video_copywriting_running = False
        self.video_copywriting_chat_running = False
        self.video_copywriting_task_id += 1
        self.video_copywriting_chat_task_id += 1
        self.dialogue_task_id += 1
        self.dialogue_check_running = False
        self.wash_cancel_requested = True
        self.wash_task_id += 1
        self.selected_cancel_requested = True
        self.selected_task_id += 1
        self.video_playing = False
        self.video_audio_preparing = False
        self.video_decode_generation += 1
        self.video_audio_generation += 1
        self.video_duration_generation += 1
        self.video_seek_frame_generation += 1
        self.cancel_dialogue_progress_animation()
        self.cancel_subtitle_progress_animation()
        self.cancel_video_copywriting_progress_animation()
        self.cancel_wash_progress_animation()
        self.cancel_backend_live_progress_animation()
        self.cancel_backend_console_refresh()
        for job_name in ("license_refresh_job", "temp_cleanup_job", "video_clock_job", "video_seek_frame_job", "auto_anchor_job", "subtitle_list_refresh_job"):
            job = getattr(self, job_name, None)
            if job:
                try:
                    self.after_cancel(job)
                except tk.TclError:
                    pass
                setattr(self, job_name, None)
        threading.Thread(target=self.cleanup_app_close_background, daemon=True).start()
        self.release_managed_window_grabs()
        try:
            self.withdraw()
        except tk.TclError:
            pass
        try:
            write_startup_trace("on_app_close destroy root")
            self.destroy()
        except tk.TclError:
            pass

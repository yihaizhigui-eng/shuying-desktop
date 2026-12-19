# -*- coding: utf-8 -*-
"""Page navigation mixin for the desktop window."""

from __future__ import annotations

_deps = {}


def configure_navigation_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"navigation dependency not configured: {name}")
    return value


def load_license_status(*args, **kwargs):
    return _dep("load_license_status")(*args, **kwargs)


def normalize_license_status(*args, **kwargs):
    return _dep("normalize_license_status")(*args, **kwargs)


class NavigationMixin:
    def _reset_body_grid_weights(self):
        if not hasattr(self, "body") or not self.body.winfo_exists():
            return
        for column in range(6):
            self.body.columnconfigure(column, weight=0, minsize=0)
        for row in range(12):
            self.body.rowconfigure(row, weight=0, minsize=0)

    def _clear_body(self):
        voice_button = getattr(self, "voice_clone_start_tts_btn", None)
        try:
            leaving_voice_clone = bool(voice_button is not None and voice_button.winfo_exists())
        except Exception:
            leaving_voice_clone = False
        if leaving_voice_clone:
            voice_clone_running = bool(getattr(self, "voice_clone_running", False))
            release_tts = getattr(self, "release_voice_clone_tts_resources", None)
            if callable(release_tts):
                try:
                    release_tts(quiet=True)
                except Exception:
                    pass
            if voice_clone_running:
                cancel_tts = getattr(self, "cancel_voice_clone_job", None)
                if callable(cancel_tts):
                    try:
                        cancel_tts()
                    except Exception:
                        pass
        self.disable_native_file_drop_support()
        for widget in self.body.winfo_children():
            widget.destroy()
        self._reset_body_grid_weights()
        if hasattr(self, "body_canvas"):
            self.body_canvas.yview_moveto(0)
            self.after_idle(self._sync_body_window_size)

    def _set_nav_active(self, title):
        self.active_nav_title = title
        self.append_backend_status_log("nav", f"当前功能：{title}")
        for name, card in self.nav_cards.items():
            card.set_active(name == title)

    def _set_top_active(self, active):
        for step, item in self.top_step_buttons.items():
            item.set_active(step == active)

    def _set_top_steps_visible(self, visible):
        if not hasattr(self, "top_steps_frame"):
            return
        if visible:
            self.top_steps_frame.grid(row=0, column=0, sticky="w", padx=self.layout_value("topbar_pad", 24))
        else:
            self.top_steps_frame.grid_remove()

    def show_target_page(self):
        if not self.require_login_for_feature("寻找对标"):
            return
        self.active_module = "target"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=0)
        self.body.rowconfigure(1, weight=0)
        self.body.rowconfigure(2, weight=1)
        self._set_top_steps_visible(True)
        self._set_nav_active("寻找对标")
        self._set_top_active(1)
        self.current_task_label.configure(text="01 寻找对标")
        self._build_target_page(self.body)

    def get_user_stamp_text(self):
        status = normalize_license_status(getattr(self, "license_status", {}) or load_license_status())
        username = str(status.get("username") or "").strip()
        if not username or username in {"-", "未设置", "未填写"}:
            return "稳"
        return username

    def get_username_prefix(self, length=2):
        status = normalize_license_status(getattr(self, "license_status", {}) or load_license_status())
        username = str(status.get("username") or "").strip()
        if not username or username in {"-", "未设置", "未填写"}:
            return ""
        chars = [char for char in username if not char.isspace()]
        return "".join(chars[: max(int(length or 2), 1)])

    def get_target_hero_name_text(self):
        prefix = self.get_username_prefix(2)
        if not prefix:
            return "未来的百万影视博主"
        return f"{prefix}的素材雷达"

    def show_extract_page(self):
        if not self.require_login_for_feature("视频提取"):
            return
        self.active_module = "extract"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(6):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(4, weight=1)
        self._set_top_steps_visible(True)
        self._set_nav_active("视频提取")
        self._set_top_active(2)
        self.current_task_label.configure(text="02 提取视频")
        self._build_extract_page(self.body)

    def show_subtitle_placeholder(self):
        if not self.require_login_for_feature("提取字幕"):
            return
        self.active_module = "subtitle"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=1)
        self.body.rowconfigure(1, weight=0)
        self.body.rowconfigure(2, weight=1)
        self._set_top_steps_visible(True)
        self._set_nav_active("提取字幕")
        self._set_top_active(3)
        self.current_task_label.configure(text="03 提取字幕")
        self._build_subtitle_page(self.body)

    def show_dialogue_page(self):
        if not self.require_login_for_feature("字幕核对"):
            return
        self.active_module = "dialogue"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(6):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(2, weight=1)
        self._set_top_steps_visible(True)
        self._set_nav_active("字幕核对")
        self._set_top_active(4)
        self.current_task_label.configure(text="04 字幕核对")
        self._build_dialogue_page(self.body)

    def show_video_copywriting_page(self):
        if not self.require_login_for_feature("视频识别文案工作台"):
            return
        self.active_module = "video_copywriting"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(4):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(0, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("视频识别文案工作台")
        self.current_task_label.configure(text="视频识别文案工作台")
        self._build_video_copywriting_page(self.body)
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

    def show_video_transcode_page(self):
        if not self.require_login_for_feature("视频转码"):
            return
        self.active_module = "video_transcode"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(4):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(0, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("视频转码")
        self.current_task_label.configure(text="视频转码")
        self._build_video_transcode_page(self.body)
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

    def show_voice_clone_page(self):
        if not self.require_login_for_feature("声音克隆"):
            return
        self.active_module = "voice_clone"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(4):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(0, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("声音克隆")
        self.current_task_label.configure(text="声音克隆")
        self._build_voice_clone_page(self.body)
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

    def show_wash_page(self):
        if not self.require_login_for_feature("爆款洗稿"):
            return
        self.active_module = "wash"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(6):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(2, weight=1)
        self.prompt_step_buttons.clear()
        if self.active_step.get() not in (1, 2, 3):
            self.active_step.set(1)
        self._set_top_steps_visible(False)
        self._set_nav_active("爆款洗稿（签约后）")
        self.current_task_label.configure(text="爆款洗稿（签约后）")
        self._build_hero(self.body)
        self._build_work_area(self.body)
        self.apply_pending_subtitle_text()
        self.refresh_all()
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

    def show_wash_movie_page(self):
        self.wash_tv_ending_var.set(False)
        self.show_wash_page()
        if self.active_module == "wash":
            self.on_wash_tv_ending_changed()

    def show_wash_tv_page(self):
        self.wash_tv_ending_var.set(True)
        self.wash_supplement_ending_var.set(False)
        self.show_wash_page()
        if self.active_module != "wash":
            return
        self.on_wash_tv_ending_changed()
        self._set_nav_active("电视剧（签约后）")
        self.current_task_label.configure(text="电视剧（签约后）")

    def show_selected_page(self):
        if not self.require_login_for_feature("精选作品（签约前）"):
            return
        self.active_module = "selected"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        for row in range(6):
            self.body.rowconfigure(row, weight=0)
        self.body.rowconfigure(2, weight=1)
        self.prompt_step_buttons.clear()
        self._set_top_steps_visible(False)
        self._set_nav_active("精选作品（签约前）")
        self.current_task_label.configure(text="精选作品（签约前）")
        self._build_selected_hero(self.body)
        self._build_selected_work_area(self.body)
        self.apply_pending_subtitle_text()
        self.refresh_all()
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

    def show_data_feedback_page(self):
        if not self.require_login_for_feature("数据反馈"):
            return
        self.reload_data_feedback_accounts()
        self.active_module = "data_feedback"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=0)
        self.body.rowconfigure(1, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("数据反馈")
        self.current_task_label.configure(text="数据反馈")
        self._build_data_feedback_page(self.body)
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

    def show_selected_movie_page(self):
        self.selected_tv_ending_var.set(False)
        self.show_selected_page()
        if self.active_module == "selected":
            self.on_selected_tv_ending_changed()

    def show_selected_tv_page(self):
        self.selected_tv_ending_var.set(True)
        self.selected_supplement_ending_var.set(False)
        self.show_selected_page()
        if self.active_module != "selected":
            return
        self.on_selected_tv_ending_changed()
        self._set_nav_active("电视剧（签约前）")
        self.current_task_label.configure(text="电视剧（签约前）")

    def show_skill_manager_page(self):
        if not self.require_login_for_feature("审查 Skill"):
            return
        self.active_module = "skill_manager"
        self._clear_body()
        self.body.columnconfigure(0, weight=1)
        self.body.rowconfigure(0, weight=0)
        self.body.rowconfigure(1, weight=1)
        self._set_top_steps_visible(False)
        self._set_nav_active("审查 Skill")
        self.current_task_label.configure(text="审查 Skill")
        self._build_skill_manager_page(self.body)
        self._bind_body_mousewheel_tree(self.body)
        self.schedule_responsive_layout()

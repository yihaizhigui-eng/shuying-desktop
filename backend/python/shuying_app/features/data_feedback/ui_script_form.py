# -*- coding: utf-8 -*-
"""Data feedback script text and entry form helpers."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

_deps = {}
DATA_FEEDBACK_DEFAULT_ACCOUNT = ""
DATA_FEEDBACK_SCRIPT_PLACEHOLDER = ""



def configure_data_feedback_ui_script_form_dependencies(**deps):
    global DATA_FEEDBACK_DEFAULT_ACCOUNT, DATA_FEEDBACK_SCRIPT_PLACEHOLDER
    _deps.update(deps)
    DATA_FEEDBACK_DEFAULT_ACCOUNT = deps.get("DATA_FEEDBACK_DEFAULT_ACCOUNT", DATA_FEEDBACK_DEFAULT_ACCOUNT)
    DATA_FEEDBACK_SCRIPT_PLACEHOLDER = deps.get("DATA_FEEDBACK_SCRIPT_PLACEHOLDER", DATA_FEEDBACK_SCRIPT_PLACEHOLDER)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback UI dependency not configured: {name}")
    return value


def ensure_data_feedback_dir(*args, **kwargs):
    return _dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_data_feedback_account_dir(*args, **kwargs):
    return _dep("get_data_feedback_account_dir")(*args, **kwargs)


def get_data_feedback_account_slug(*args, **kwargs):
    return _dep("get_data_feedback_account_slug")(*args, **kwargs)


def load_data_feedback_accounts(*args, **kwargs):
    return _dep("load_data_feedback_accounts")(*args, **kwargs)


def normalize_data_feedback_account_name(*args, **kwargs):
    return _dep("normalize_data_feedback_account_name")(*args, **kwargs)


def save_data_feedback_accounts(*args, **kwargs):
    return _dep("save_data_feedback_accounts")(*args, **kwargs)


class DataFeedbackUIScriptFormMixin:
    def normalize_data_feedback_percent_form_value(self, value):
        text = str(value or "").strip()
        if not text or text == "%":
            return "%"
        return text if text.endswith("%") else f"{text}%"

    def get_data_feedback_metric_value_for_save(self, var, percent=False):
        text = var.get().strip()
        if not percent:
            return text
        if not text or text == "%":
            var.set("%")
            return ""
        normalized = self.normalize_data_feedback_percent_form_value(text)
        if normalized != text:
            var.set(normalized)
        return normalized

    def _on_data_feedback_percent_focus_in(self, var):
        if var.get().strip() == "%":
            var.set("")

    def _on_data_feedback_percent_focus_out(self, var):
        var.set(self.normalize_data_feedback_percent_form_value(var.get()))

    def get_data_feedback_script_box(self):
        box = getattr(self, "data_feedback_script_text", None)
        if box and box.winfo_exists():
            return box
        return None

    def get_data_feedback_script_box_text(self):
        box = self.get_data_feedback_script_box()
        if not box or getattr(self, "data_feedback_script_placeholder_visible", False):
            return ""
        return box.get("1.0", tk.END).strip()

    def get_data_feedback_source_script(self, source):
        source = self.get_data_feedback_source_label(source)
        if source == "视频识别文案":
            return self.get_video_copywriting_exportable_script() or str(getattr(self, "video_copywriting_last_script", "") or "").strip()
        if source == "爆款洗稿":
            return self.get_wash_output_text() or str(getattr(self, "wash_last_result", "") or "").strip()
        if source == "精选作品":
            return str(getattr(self, "selected_last_result", "") or "").strip() or self.get_wash_output_text()
        return ""

    def get_current_data_feedback_source_and_script(self, source=None):
        box_text = self.get_data_feedback_script_box_text()
        if box_text:
            return self.get_data_feedback_source_label(self.data_feedback_source_var.get()), box_text
        hidden_script = str(getattr(self, "data_feedback_hidden_script", "") or "").strip()
        if hidden_script:
            source_var = getattr(self, "data_feedback_source_var", None)
            current_source = source_var.get() if source_var is not None else ""
            hidden_source = getattr(self, "data_feedback_hidden_source", "") or current_source
            return self.get_data_feedback_source_label(hidden_source), hidden_script
        preferred = self.get_data_feedback_source_label(source or self.data_feedback_source_var.get())
        preferred_script = self.get_data_feedback_source_script(preferred)
        if preferred_script:
            return preferred, preferred_script
        for candidate in ("视频识别文案", "爆款洗稿", "精选作品"):
            script = self.get_data_feedback_source_script(candidate)
            if script:
                self.data_feedback_source_var.set(candidate)
                return candidate, script
        return preferred, ""

    def get_data_feedback_script_text(self):
        box = self.get_data_feedback_script_box()
        if box:
            return self.get_data_feedback_script_box_text()
        hidden_script = str(getattr(self, "data_feedback_hidden_script", "") or "").strip()
        if hidden_script:
            return hidden_script
        _source, script = self.get_current_data_feedback_source_and_script()
        return script

    def set_data_feedback_script_text(self, text):
        text = str(text or "").strip()
        box = self.get_data_feedback_script_box()
        if box:
            self.hide_data_feedback_script_placeholder()
            box.delete("1.0", tk.END)
            if text:
                box.insert("1.0", text)
            else:
                self.show_data_feedback_script_placeholder()
        self.data_feedback_hidden_script = text
        self.data_feedback_hidden_source = self.get_data_feedback_source_label(self.data_feedback_source_var.get())

    def show_data_feedback_script_placeholder(self):
        box = self.get_data_feedback_script_box()
        if not box:
            return
        placeholder = str(DATA_FEEDBACK_SCRIPT_PLACEHOLDER or "").strip()
        if not placeholder or box.get("1.0", tk.END).strip():
            return
        self.data_feedback_script_placeholder_visible = True
        box.configure(fg="#7f93aa")
        box.delete("1.0", tk.END)
        box.insert("1.0", placeholder)

    def hide_data_feedback_script_placeholder(self):
        box = self.get_data_feedback_script_box()
        if not box or not getattr(self, "data_feedback_script_placeholder_visible", False):
            return
        self.data_feedback_script_placeholder_visible = False
        box.configure(fg=self.colors["text"])
        box.delete("1.0", tk.END)

    def refresh_data_feedback_script_placeholder(self):
        box = self.get_data_feedback_script_box()
        if not box:
            return
        if not box.get("1.0", tk.END).strip():
            self.show_data_feedback_script_placeholder()

    def _on_data_feedback_script_focus_in(self, _event=None):
        self.hide_data_feedback_script_placeholder()

    def _on_data_feedback_script_focus_out(self, _event=None):
        self.refresh_data_feedback_script_placeholder()

    def get_current_data_feedback_script(self, source=None):
        _source, script = self.get_current_data_feedback_source_and_script(source)
        return script

    def load_current_data_feedback_script(self):
        source, text = self.get_current_data_feedback_source_and_script()
        if not text:
            self.set_data_feedback_status("没有可保存的当前文案，请先在创作功能里生成文案。", "#ffd863")
            return
        self.clear_data_feedback_editing_state()
        self.data_feedback_source_var.set(source)
        self.set_data_feedback_script_text(text)
        self.set_data_feedback_status("已读取当前文案，补充数据后保存。", "#66f2a6")

    def format_data_feedback_metric_for_form(self, value, suffix=""):
        if value is None or value == "":
            return ""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if number.is_integer():
            text = str(int(number))
        else:
            text = f"{number:.2f}".rstrip("0").rstrip(".")
        return f"{text}{suffix}"

    def format_data_feedback_profile_number(self, value, decimals=1, suffix=""):
        if value is None or value == "":
            return f"0{suffix}"
        try:
            number = float(value)
        except (TypeError, ValueError):
            text = str(value).strip() or "0"
            return f"{text}{suffix}"
        text = f"{number:.{decimals}f}".rstrip("0").rstrip(".")
        return f"{text or '0'}{suffix}"

    def set_data_feedback_form_from_entry(self, entry, account_name=None, editing=True):
        if not isinstance(entry, dict):
            return
        account_name = normalize_data_feedback_account_name(account_name or entry.get("account_name") or self.get_active_data_feedback_account_name())
        source = self.get_data_feedback_source_label(entry.get("source"))
        age = self.get_data_feedback_age_label(entry.get("data_age"))
        self.data_feedback_source_var.set(source)
        self.data_feedback_age_var.set(age)
        self.data_feedback_custom_age_var.set(str(entry.get("data_age_detail") or ""))
        self.data_feedback_platform_var.set(str(entry.get("platform") or ""))
        self.data_feedback_follower_count_var.set(self.format_data_feedback_metric_for_form(entry.get("follower_count")))
        self.data_feedback_views_var.set(self.format_data_feedback_metric_for_form(entry.get("views")))
        self.data_feedback_completion_var.set(self.format_data_feedback_metric_for_form(entry.get("completion_rate"), "%") or "%")
        self.data_feedback_five_second_completion_var.set(self.format_data_feedback_metric_for_form(entry.get("five_second_completion_rate"), "%") or "%")
        self.data_feedback_two_second_completion_var.set(self.format_data_feedback_metric_for_form(entry.get("two_second_completion_rate"), "%") or "%")
        self.data_feedback_avg_watch_var.set(self.format_data_feedback_metric_for_form(entry.get("avg_watch_seconds")))
        self.data_feedback_likes_var.set(self.format_data_feedback_metric_for_form(entry.get("likes")))
        self.data_feedback_comments_var.set(self.format_data_feedback_metric_for_form(entry.get("comments")))
        self.data_feedback_shares_var.set(self.format_data_feedback_metric_for_form(entry.get("shares")))
        self.data_feedback_favorites_var.set(self.format_data_feedback_metric_for_form(entry.get("favorites")))
        self.data_feedback_follows_var.set(self.format_data_feedback_metric_for_form(entry.get("follows")))
        self.data_feedback_note_var.set(str(entry.get("note") or ""))
        self.set_data_feedback_script_text(str(entry.get("script") or ""))
        if editing:
            self.data_feedback_editing_entry_id = str(entry.get("id") or "")
            self.data_feedback_editing_account = account_name
            self.set_data_feedback_status(f"已载入历史数据，修改后点击保存反馈会覆盖这条记录。", "#ffd863")
        else:
            self.clear_data_feedback_editing_state()
        self.refresh_data_feedback_custom_age_visibility()

    def reset_data_feedback_form_after_save(self):
        self.clear_data_feedback_editing_state()
        self.data_feedback_source_var.set("视频识别文案")
        self.data_feedback_age_var.set("两天数据")
        self.data_feedback_custom_age_var.set("")
        self.data_feedback_platform_var.set("")
        self.data_feedback_follower_count_var.set("")
        self.data_feedback_views_var.set("")
        self.data_feedback_completion_var.set("%")
        self.data_feedback_five_second_completion_var.set("%")
        self.data_feedback_two_second_completion_var.set("%")
        self.data_feedback_avg_watch_var.set("")
        self.data_feedback_likes_var.set("")
        self.data_feedback_comments_var.set("")
        self.data_feedback_shares_var.set("")
        self.data_feedback_favorites_var.set("")
        self.data_feedback_follows_var.set("")
        self.data_feedback_note_var.set("")
        self.set_data_feedback_script_text("")
        self.refresh_data_feedback_custom_age_visibility()

    def get_data_feedback_entry_title(self, entry):
        if not isinstance(entry, dict):
            return "未知记录"
        created = str(entry.get("created_at") or "").replace("T", " ")[:16] or "无时间"
        source = str(entry.get("source") or "反馈")
        platform = str(entry.get("platform") or "").strip()
        source_text = f"{source}/{platform}" if platform else source
        views = self.format_data_feedback_metric_for_form(entry.get("views")) or "-"
        ratio_value = entry.get("view_follower_ratio")
        if ratio_value in (None, ""):
            ratio_value = self.get_data_feedback_view_follower_ratio(entry.get("views"), entry.get("follower_count"))
        view_follower_ratio = self.format_data_feedback_profile_number(ratio_value, 2, "x") if ratio_value not in (None, "") else ""
        ratio_part = f" | 粉播 {view_follower_ratio}" if view_follower_ratio else ""
        score = self.format_data_feedback_metric_for_form(entry.get("score")) or "0"
        movie = str(entry.get("movie_name") or "").strip()
        movie_part = f" | {self.truncate_inline_text(movie, 18)}" if movie else ""
        return f"{created} | {source_text} | 播放 {views}{ratio_part} | {score}分{movie_part}"

    def get_data_feedback_form_metrics(self):
        note_text = self.data_feedback_note_var.get().strip()
        inferred = self.infer_data_feedback_metrics_from_text(note_text)
        metrics = {
            "follower_count": self.data_feedback_follower_count_var.get().strip() or inferred.get("follower_count"),
            "views": self.data_feedback_views_var.get().strip() or inferred.get("views"),
            "completion_rate": self.get_data_feedback_metric_value_for_save(self.data_feedback_completion_var, percent=True) or inferred.get("completion_rate"),
            "five_second_completion_rate": self.get_data_feedback_metric_value_for_save(self.data_feedback_five_second_completion_var, percent=True) or inferred.get("five_second_completion_rate"),
            "two_second_completion_rate": self.get_data_feedback_metric_value_for_save(self.data_feedback_two_second_completion_var, percent=True) or inferred.get("two_second_completion_rate"),
            "avg_watch_seconds": self.data_feedback_avg_watch_var.get().strip() or inferred.get("avg_watch_seconds"),
            "likes": self.data_feedback_likes_var.get().strip() or inferred.get("likes"),
            "comments": self.data_feedback_comments_var.get().strip() or inferred.get("comments"),
            "shares": self.data_feedback_shares_var.get().strip() or inferred.get("shares"),
            "favorites": self.data_feedback_favorites_var.get().strip() or inferred.get("favorites"),
            "follows": self.data_feedback_follows_var.get().strip() or inferred.get("follows"),
            "data_age_detail": inferred.get("data_age_detail"),
        }
        return metrics

    def clean_data_feedback_summary_value(self, value):
        text = str(value or "").strip()
        if text in {"%", "待录入", "请输入", "请输入时间区间", "-", "--"}:
            return ""
        return text

    def has_data_feedback_metrics(self, metrics, note_text=""):
        metrics = metrics if isinstance(metrics, dict) else {}
        for key, value in metrics.items():
            if key == "data_age_detail":
                continue
            if self.clean_data_feedback_summary_value(value):
                return True
        return bool(str(note_text or "").strip())

    def build_data_feedback_metric_summary_script(self, source, metrics, context):
        metrics = metrics if isinstance(metrics, dict) else {}
        context = context if isinstance(context, dict) else {}
        account_name = context.get("account_name") or self.get_active_data_feedback_account_name()
        age_label = context.get("data_age") or self.get_data_feedback_age_label(self.data_feedback_age_var.get())
        age_detail = str(context.get("data_age_detail") or "").strip()
        platform = str(context.get("platform") or "").strip()
        note_text = str(context.get("note") or "").strip()
        metric_fields = (
            ("follower_count", "当前粉丝数"),
            ("views", "播放量"),
            ("completion_rate", "完播率"),
            ("five_second_completion_rate", "5秒完播率"),
            ("two_second_completion_rate", "2秒完播率"),
            ("avg_watch_seconds", "平均观看时长"),
            ("likes", "点赞"),
            ("comments", "评论"),
            ("shares", "分享"),
            ("favorites", "收藏"),
            ("follows", "关注"),
        )
        metric_lines = []
        for key, label in metric_fields:
            value = self.clean_data_feedback_summary_value(metrics.get(key))
            if value:
                metric_lines.append(f"- {label}：{value}")
        if not metric_lines:
            metric_lines.append("- 暂无结构化数据，主要记录用户备注。")
        lines = [
            "【数据反馈记录】",
            f"账号：{account_name}",
            f"来源：{self.get_data_feedback_source_label(source)}",
            f"平台：{platform or '未填写'}",
            f"数据时间：{age_label}{('，' + age_detail) if age_detail else ''}",
            "",
            "发布后表现数据：",
            *metric_lines,
        ]
        if note_text:
            lines.extend(["", f"备注：{note_text}"])
        lines.extend(
            [
                "",
                "这条记录没有绑定完整文案，系统会主要根据播放、粉丝体量、完播、留存和互动数据更新账号反馈画像。",
                "后续创作会把它作为账号表现校准，不会把这段摘要当成可直接模仿的高分文案样本。",
            ]
        )
        return "\n".join(lines).strip()

    def is_data_feedback_metric_summary_script(self, text):
        text = str(text or "")
        return "【数据反馈记录】" in text and "没有绑定完整文案" in text

    def execute_data_feedback_agent_action(self, action, script, context, callback):
        runtime_getter = getattr(self, "get_agent_runtime_for_task", None)
        runtime = runtime_getter() if callable(runtime_getter) else getattr(self, "agent_runtime", None)
        if runtime is None:
            return callback()
        self.data_feedback_agent_task_id = int(getattr(self, "data_feedback_agent_task_id", 0) or 0) + 1
        task_id = self.data_feedback_agent_task_id
        result_box = {}

        def executor():
            result_box["value"] = callback()
            return {
                "action": action,
                "account_name": context.get("account_name"),
                "saved": bool(result_box.get("value")),
            }

        runtime.run_component_task(
            "data_feedback",
            task_id,
            instruction=f"{action}当前账号的数据反馈，并更新下一次创作可调用的账号经验",
            context={
                **dict(context or {}),
                "script": script,
            },
            executor=executor,
        )
        value = result_box.get("value")
        runtime.finish_component_task(
            "data_feedback",
            task_id,
            bool(value),
            {
                "action": action,
                "account_name": context.get("account_name"),
                "score": value.get("score") if isinstance(value, dict) else None,
            },
        )
        return value

    def save_data_feedback_from_form(self):
        source = self.get_data_feedback_source_label(self.data_feedback_source_var.get())
        script = self.get_data_feedback_script_text()
        metrics = self.get_data_feedback_form_metrics()
        age_label = self.get_data_feedback_age_label(self.data_feedback_age_var.get())
        custom_age = self.data_feedback_custom_age_var.get().strip()
        if custom_age == "请输入时间区间":
            custom_age = ""
        if not custom_age:
            custom_age = str(metrics.get("data_age_detail") or "").strip()
        if age_label == "自定义" and not custom_age:
            self.set_data_feedback_status("选择自定义后，请填写时间区间。", "#ffd863")
            return
        note_text = self.data_feedback_note_var.get().strip()
        context = {
            "movie_name": self.get_movie_name(),
            "presenter_name": self.get_presenter_name(),
            "data_age": age_label,
            "data_age_detail": custom_age,
            "note": note_text,
            "source": source,
            "platform": self.data_feedback_platform_var.get().strip(),
            "account_name": self.get_active_data_feedback_account_name(),
        }
        if not script:
            if not self.has_data_feedback_metrics(metrics, note_text):
                self.set_data_feedback_status("请至少填写一项发布后的真实数据，或粘贴完整文案。", "#ffd863")
                return
            script = self.build_data_feedback_metric_summary_script(source, metrics, context)
            context["script_is_metric_summary"] = True
            context["metric_summary"] = script
        else:
            context["script_is_metric_summary"] = self.is_data_feedback_metric_summary_script(script)
            if context["script_is_metric_summary"]:
                context["metric_summary"] = script
        editing_id = str(getattr(self, "data_feedback_editing_entry_id", "") or "")
        raw_editing_account = str(getattr(self, "data_feedback_editing_account", "") or "")
        editing_account = normalize_data_feedback_account_name(raw_editing_account) if raw_editing_account else ""
        current_account = self.get_active_data_feedback_account_name()
        if editing_id and editing_account == current_account:
            try:
                entry = self.execute_data_feedback_agent_action(
                    "更新",
                    script,
                    context,
                    lambda: self.update_data_feedback_entry(current_account, editing_id, script, metrics, context),
                )
            except Exception as error:
                self.set_data_feedback_status(f"更新失败：{error}", self.colors["red"])
                self.append_backend_log(f"数据反馈更新异常：{error}", level="ERROR")
                return
            if not entry:
                self.clear_data_feedback_editing_state()
                self.set_data_feedback_status("历史记录不存在，已退出编辑状态，请重新保存。", "#ffd863")
                return
            self.set_data_feedback_status(f"已更新历史反馈：{entry['score']:.1f} 分。", "#66f2a6")
            self.reset_data_feedback_form_after_save()
            self.refresh_data_feedback_count()
            self.refresh_data_feedback_profile_view()
            messagebox.showinfo("数据反馈", "历史反馈已更新，三个创作组件会读取修改后的账号反馈库。")
            return
        try:
            entry = self.execute_data_feedback_agent_action(
                "保存",
                script,
                context,
                lambda: self.learn_data_feedback_from_script(source, script, metrics=metrics, context=context, replace=True),
            )
        except Exception as error:
            self.set_data_feedback_status(f"保存失败：{error}", self.colors["red"])
            self.append_backend_log(f"数据反馈保存异常：{error}", level="ERROR")
            return
        if not entry:
            self.set_data_feedback_status("这条反馈已经存在或保存失败。", "#ffd863")
            return
        self.set_data_feedback_status(f"已保存反馈：{entry['score']:.1f} 分。三个创作组件下次会自动调用。", "#66f2a6")
        self.reset_data_feedback_form_after_save()
        self.refresh_data_feedback_profile_view()
        messagebox.showinfo("数据反馈", "反馈已保存，视频识别文案、爆款洗稿、精选作品会自动读取这个库。")

    def refresh_data_feedback_profile_view(self):
        if not hasattr(self, "data_feedback_profile_box") or not self.data_feedback_profile_box.winfo_exists():
            return
        account_name = self.get_active_data_feedback_account_name()
        profile = self.load_data_feedback_profile(account_name)
        count = int(profile.get("sample_count") or 0)
        source_counts = profile.get("source_counts") if isinstance(profile.get("source_counts"), dict) else {}
        performance_counts = profile.get("performance_counts") if isinstance(profile.get("performance_counts"), dict) else {}
        performance_thresholds = profile.get("performance_thresholds") if isinstance(profile.get("performance_thresholds"), dict) else {}
        performance_thresholds = self.normalize_data_feedback_performance_thresholds(performance_thresholds)
        top_examples = [str(item).strip() for item in (profile.get("top_examples") or []) if str(item).strip()]
        anti_patterns = [str(item).strip() for item in (profile.get("anti_patterns") or []) if str(item).strip()]
        lines = [
            f"当前账号：{account_name}",
            f"样本数：{count}",
            f"平均反馈分：{self.format_data_feedback_profile_number(profile.get('avg_score'), 1)}",
            f"平均完播率：{self.format_data_feedback_profile_number(profile.get('avg_completion_rate'), 2, '%')}",
            f"平均5秒完播率：{self.format_data_feedback_profile_number(profile.get('avg_five_second_completion_rate'), 2, '%')}",
            f"平均2秒完播率：{self.format_data_feedback_profile_number(profile.get('avg_two_second_completion_rate'), 2, '%')}",
            f"平均播放量：{self.format_data_feedback_profile_number(profile.get('avg_views'), 1)}",
            f"平均粉丝数：{self.format_data_feedback_profile_number(profile.get('avg_follower_count'), 1)}",
            f"平均播放/粉丝倍数：{self.format_data_feedback_profile_number(profile.get('avg_view_follower_ratio'), 2, 'x')}",
            f"爆款判断：按账号体量判断（{performance_thresholds.get('source') or '默认保守档位'}）",
            f"体量档位：{performance_thresholds.get('bucket') or '未知体量'}",
            (
                "当前判断线："
                f"爆款≥{self.format_data_feedback_profile_number(performance_thresholds.get('viral_ratio'), 2, 'x')}；"
                f"高表现≥{self.format_data_feedback_profile_number(performance_thresholds.get('strong_ratio'), 2, 'x')}；"
                f"达标≥{self.format_data_feedback_profile_number(performance_thresholds.get('expected_ratio'), 2, 'x')}"
            ),
            "",
            "来源分布：" + ("、".join(f"{key}{value}条" for key, value in source_counts.items()) or "暂无"),
            "体量判断：" + ("、".join(f"{key}{value}条" for key, value in performance_counts.items()) or "暂无"),
            "",
            "高分样本参考：",
        ]
        lines.extend([f"- {self.truncate_inline_text(item, 120)}" for item in top_examples[:6]] or ["- 暂无"])
        lines.append("")
        lines.append("低分样本提醒：")
        lines.extend([f"- {self.truncate_inline_text(item, 120)}" for item in anti_patterns[:6]] or ["- 暂无"])
        box = self.data_feedback_profile_box
        box.configure(state=tk.NORMAL)
        box.delete("1.0", tk.END)
        box.insert("1.0", "\n".join(lines))
        box.configure(state=tk.DISABLED)

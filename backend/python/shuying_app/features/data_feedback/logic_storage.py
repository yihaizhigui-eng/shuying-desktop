# -*- coding: utf-8 -*-
"""Data feedback index, profile, and learning storage helpers."""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime
from pathlib import Path

from shuying_app.features.data_feedback.logic_review_notes import (
    aggregate_platform_review_feedback,
)

_deps = {}
DATA_FEEDBACK_SOURCE_OPTIONS = ()
DATA_FEEDBACK_AGE_OPTIONS = ()
DATA_FEEDBACK_MODEL_PROMPT_LIMIT = 18



def configure_data_feedback_logic_storage_dependencies(**deps):
    global DATA_FEEDBACK_SOURCE_OPTIONS, DATA_FEEDBACK_AGE_OPTIONS, DATA_FEEDBACK_MODEL_PROMPT_LIMIT
    _deps.update(deps)
    DATA_FEEDBACK_SOURCE_OPTIONS = deps.get("DATA_FEEDBACK_SOURCE_OPTIONS", DATA_FEEDBACK_SOURCE_OPTIONS)
    DATA_FEEDBACK_AGE_OPTIONS = deps.get("DATA_FEEDBACK_AGE_OPTIONS", DATA_FEEDBACK_AGE_OPTIONS)
    DATA_FEEDBACK_MODEL_PROMPT_LIMIT = deps.get("DATA_FEEDBACK_MODEL_PROMPT_LIMIT", DATA_FEEDBACK_MODEL_PROMPT_LIMIT)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"data feedback logic dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def choose_fastest_video_copywriting_vision_model(*args, **kwargs):
    return _dep("choose_fastest_video_copywriting_vision_model")(*args, **kwargs)


def ensure_data_feedback_dir(*args, **kwargs):
    return _dep("ensure_data_feedback_dir")(*args, **kwargs)


def get_data_feedback_account_dir(*args, **kwargs):
    return _dep("get_data_feedback_account_dir")(*args, **kwargs)


def get_data_feedback_index_path(*args, **kwargs):
    return _dep("get_data_feedback_index_path")(*args, **kwargs)


def get_data_feedback_profile_path(*args, **kwargs):
    return _dep("get_data_feedback_profile_path")(*args, **kwargs)


def normalize_data_feedback_account_name(*args, **kwargs):
    return _dep("normalize_data_feedback_account_name")(*args, **kwargs)


def safe_load_json_file(*args, **kwargs):
    return _dep("safe_load_json_file")(*args, **kwargs)


def safe_save_json_file(*args, **kwargs):
    return _dep("safe_save_json_file")(*args, **kwargs)


class DataFeedbackLogicStorageMixin:
    def load_data_feedback_index(self, account_name=None):
        data = safe_load_json_file(get_data_feedback_index_path(account_name), {})
        if not isinstance(data, dict):
            data = {}
        entries = data.get("entries")
        if not isinstance(entries, list):
            entries = []
        data["entries"] = entries
        data.setdefault("version", 1)
        return data

    def save_data_feedback_index(self, data, account_name=None):
        entries = [item for item in list((data or {}).get("entries") or []) if isinstance(item, dict)]

        def entry_sort_key(item):
            created_at = str(item.get("created_at") or "").strip()
            try:
                score = float(item.get("score") or 0.0)
            except (TypeError, ValueError):
                score = 0.0
            return (created_at, score)

        entries = sorted(entries, key=entry_sort_key, reverse=True)[:300]
        safe_save_json_file(get_data_feedback_index_path(account_name), {"version": 1, "entries": entries})

    def rebuild_data_feedback_profile(self, index=None, account_name=None):
        index = index or self.load_data_feedback_index(account_name)
        entries = [item for item in list(index.get("entries") or []) if isinstance(item, dict)]
        if not entries:
            profile = {
                "version": 1,
                "profile_schema_version": 3,
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "sample_count": 0,
                "source_counts": {},
                "media_type_counts": {},
                "avg_score": 0.0,
                "avg_completion_rate": 0.0,
                "avg_five_second_completion_rate": 0.0,
                "avg_two_second_completion_rate": 0.0,
                "avg_views": 0.0,
                "avg_follower_count": 0.0,
                "avg_view_follower_ratio": 0.0,
                "performance_counts": {},
                "performance_thresholds": self.build_data_feedback_performance_thresholds([], []),
                "avg_char_count": 0.0,
                "avg_dialogue_ratio": 0.0,
                "top_examples": [],
                "anti_patterns": [],
                "platform_review_feedback": {
                    "review_count": 0,
                    "recent_reviews": [],
                    "strength_counts": {},
                    "weakness_counts": {},
                    "recurring_strengths": [],
                    "recurring_weaknesses": [],
                },
            }
            safe_save_json_file(get_data_feedback_profile_path(account_name), profile)
            return profile
        try:
            top_entries = sorted(entries, key=lambda item: float(item.get("score") or 0.0), reverse=True)
        except (TypeError, ValueError):
            top_entries = list(entries)
        try:
            bottom_entries = sorted(entries, key=lambda item: float(item.get("score") or 0.0))
        except (TypeError, ValueError):
            bottom_entries = list(entries)
        source_counts = {}
        media_type_counts = {}
        score_total = 0.0
        completion_values = []
        five_second_completion_values = []
        two_second_completion_values = []
        views_values = []
        follower_values = []
        ratio_values = []
        performance_counts = {}
        char_total = 0.0
        dialogue_total = 0.0
        examples = []
        bad_examples = []
        top_limit = min(8, max(1, (len(entries) + 1) // 2))
        bottom_limit = min(8, len(entries) // 2)
        selected_example_keys = set()

        def entry_unique_key(item):
            return str(item.get("id") or item.get("script_digest") or item.get("script") or "").strip()

        for item in entries:
            source = str(item.get("source") or "unknown")
            source_counts[source] = source_counts.get(source, 0) + 1
            media_type = str(item.get("media_type") or item.get("mediaType") or "").strip()
            if media_type:
                media_type_counts[media_type] = media_type_counts.get(media_type, 0) + 1
            score = float(item.get("score") or 0.0)
            score_total += score
            for key, bucket in (
                ("follower_count", follower_values),
                ("completion_rate", completion_values),
                ("five_second_completion_rate", five_second_completion_values),
                ("two_second_completion_rate", two_second_completion_values),
                ("views", views_values),
            ):
                try:
                    value = float(item.get(key))
                except (TypeError, ValueError):
                    continue
                bucket.append(value)
            ratio = item.get("view_follower_ratio")
            if ratio is None or ratio == "":
                ratio = self.get_data_feedback_view_follower_ratio(item.get("views"), item.get("follower_count"))
            try:
                ratio_value = float(ratio)
            except (TypeError, ValueError):
                ratio_value = None
            if ratio_value is not None:
                ratio_values.append(ratio_value)
            char_total += float(item.get("char_count") or 0.0)
            dialogue_total += float(item.get("dialogue_ratio") or 0.0)
        performance_thresholds = self.build_data_feedback_performance_thresholds(ratio_values, follower_values)
        for ratio_value in ratio_values:
            performance_label = self.classify_data_feedback_view_performance(ratio_value, thresholds=performance_thresholds)
            if performance_label:
                performance_counts[performance_label] = performance_counts.get(performance_label, 0) + 1
        for item in top_entries:
            if item.get("script_is_metric_summary"):
                continue
            script = str(item.get("script") or "").strip()
            if script and len(examples) < top_limit:
                examples.append(script[:240])
                selected_example_keys.add(entry_unique_key(item))
            if len(examples) >= top_limit:
                break
        for item in bottom_entries:
            if len(bad_examples) >= bottom_limit:
                break
            if entry_unique_key(item) in selected_example_keys:
                continue
            if item.get("script_is_metric_summary"):
                continue
            script = str(item.get("script") or "").strip()
            if script:
                bad_examples.append(script[:220])
        platform_review_feedback = aggregate_platform_review_feedback(entries)
        profile = {
            "version": 1,
            "profile_schema_version": 3,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "sample_count": len(entries),
            "source_counts": source_counts,
            "media_type_counts": media_type_counts,
            "avg_score": round(score_total / max(len(entries), 1), 3),
            "avg_completion_rate": round(sum(completion_values) / max(len(completion_values), 1), 2),
            "avg_five_second_completion_rate": round(sum(five_second_completion_values) / max(len(five_second_completion_values), 1), 2),
            "avg_two_second_completion_rate": round(sum(two_second_completion_values) / max(len(two_second_completion_values), 1), 2),
            "avg_views": round(sum(views_values) / max(len(views_values), 1), 1),
            "avg_follower_count": round(sum(follower_values) / max(len(follower_values), 1), 1),
            "avg_view_follower_ratio": round(sum(ratio_values) / max(len(ratio_values), 1), 4),
            "performance_counts": performance_counts,
            "performance_thresholds": performance_thresholds,
            "avg_char_count": round(char_total / max(len(entries), 1), 1),
            "avg_dialogue_ratio": round(dialogue_total / max(len(entries), 1), 3),
            "top_examples": examples,
            "anti_patterns": bad_examples,
            "platform_review_feedback": platform_review_feedback,
        }
        safe_save_json_file(get_data_feedback_profile_path(account_name), profile)
        return profile

    def load_data_feedback_profile(self, account_name=None):
        data = safe_load_json_file(get_data_feedback_profile_path(account_name), {})
        if not isinstance(data, dict):
            return {}
        if int(data.get("sample_count") or 0) > 0 and (
            int(data.get("profile_schema_version") or 1) < 3
            or "avg_follower_count" not in data
            or "avg_view_follower_ratio" not in data
            or "performance_thresholds" not in data
            or "media_type_counts" not in data
            or "platform_review_feedback" not in data
        ):
            try:
                return self.rebuild_data_feedback_profile(account_name=account_name)
            except Exception:
                return data
        return data

    def build_data_feedback_entry_from_script(self, source, text, metrics=None, context=None):
        return self.build_data_feedback_entry(source, text, metrics=metrics, context=context)

    def learn_data_feedback_from_script(self, source, text, metrics=None, context=None, replace=False):
        text = str(text or "").strip()
        if self.count_wash_text_chars(text) < 60:
            return None
        metrics = metrics if isinstance(metrics, dict) else {}
        context = context if isinstance(context, dict) else {}
        entry = self.build_data_feedback_entry(source, text, metrics=metrics, context=context)
        account_name = normalize_data_feedback_account_name(context.get("account_name") or self.get_active_data_feedback_account_name())
        context["account_name"] = account_name
        ensure_data_feedback_dir()
        index = self.load_data_feedback_index(account_name)
        entries = list(index.get("entries", []))
        if replace:
            entries = [item for item in entries if item.get("id") != entry["id"]]
        elif any(item.get("id") == entry["id"] for item in entries):
            return None
        entries.insert(0, entry)
        index["entries"] = entries
        sample_path = get_data_feedback_account_dir(account_name) / entry["sample_file"]
        sample_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            sample_path.write_text(text, encoding="utf-8")
            self.save_data_feedback_index(index, account_name)
            self.rebuild_data_feedback_profile(self.load_data_feedback_index(account_name), account_name=account_name)
            self.append_backend_log(f"数据反馈已记录：{account_name} | {entry['source']} | {entry['score']:.1f}分 | {entry['char_count']}字")
            try:
                self.schedule_data_feedback_cloud_learning(entry, account_name=account_name)
            except Exception as error:
                self.append_backend_log(f"匿名云学习调度失败，已跳过本次后台同步：{error}", level="WARN")
            self.after(0, self.refresh_data_feedback_count)
            return entry
        except OSError as error:
            self.append_backend_log(f"数据反馈保存失败：{error}", level="WARN")
            return None

    def update_data_feedback_entry(self, account_name, entry_id, text, metrics=None, context=None):
        account_name = normalize_data_feedback_account_name(account_name or self.get_active_data_feedback_account_name())
        entry_id = str(entry_id or "").strip()
        text = str(text or "").strip()
        if not entry_id or self.count_wash_text_chars(text) < 60:
            return None
        index = self.load_data_feedback_index(account_name)
        entries = [item for item in index.get("entries", []) if isinstance(item, dict)]
        old_entry = next((item for item in entries if str(item.get("id") or "") == entry_id), None)
        if old_entry is None:
            return None
        context = context if isinstance(context, dict) else {}
        metrics = metrics if isinstance(metrics, dict) else {}
        merged_context = {
            "movie_name": old_entry.get("movie_name", ""),
            "presenter_name": old_entry.get("presenter_name", ""),
            "media_type": old_entry.get("media_type", ""),
            "data_age": old_entry.get("data_age", ""),
            "data_age_detail": old_entry.get("data_age_detail", ""),
            "note": old_entry.get("note", ""),
            "source": old_entry.get("source", ""),
            "account_name": account_name,
            "published_at": old_entry.get("published_at", ""),
            "platform_reviewed_at": old_entry.get("platform_reviewed_at", ""),
        }
        merged_context.update(context)
        merged_context["account_name"] = account_name
        source = merged_context.get("source") or old_entry.get("source") or "视频识别文案"
        updated = self.build_data_feedback_entry(source, text, metrics=metrics, context=merged_context)
        updated["id"] = entry_id
        updated["created_at"] = old_entry.get("created_at") or updated.get("created_at")
        updated["sample_file"] = old_entry.get("sample_file") or f"samples/{entry_id}.txt"
        for index_pos, item in enumerate(entries):
            if str(item.get("id") or "") == entry_id:
                entries[index_pos] = updated
                break
        index["entries"] = entries
        sample_path = get_data_feedback_account_dir(account_name) / updated["sample_file"]
        sample_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            sample_path.write_text(text, encoding="utf-8")
            self.save_data_feedback_index(index, account_name)
            self.rebuild_data_feedback_profile(self.load_data_feedback_index(account_name), account_name=account_name)
            self.append_backend_log(f"数据反馈已更新：{account_name} | {updated['source']} | {updated['score']:.1f}分 | {updated['char_count']}字")
            try:
                self.schedule_data_feedback_cloud_learning(updated, account_name=account_name)
            except Exception as error:
                self.append_backend_log(f"匿名云学习调度失败，已跳过本次后台同步：{error}", level="WARN")
            return updated
        except OSError as error:
            self.append_backend_log(f"数据反馈更新失败：{error}", level="WARN")
            return None

    def delete_data_feedback_entry(self, account_name, entry_id):
        account_name = normalize_data_feedback_account_name(account_name or self.get_active_data_feedback_account_name())
        entry_id = str(entry_id or "").strip()
        if not entry_id:
            return None
        index = self.load_data_feedback_index(account_name)
        entries = [item for item in index.get("entries", []) if isinstance(item, dict)]
        target = next((item for item in entries if str(item.get("id") or "") == entry_id), None)
        if target is None:
            return None
        index["entries"] = [item for item in entries if str(item.get("id") or "") != entry_id]
        account_dir = get_data_feedback_account_dir(account_name)
        try:
            self.save_data_feedback_index(index, account_name)
            self.rebuild_data_feedback_profile(self.load_data_feedback_index(account_name), account_name=account_name)
        except OSError as error:
            self.append_backend_log(f"数据反馈删除失败：{error}", level="WARN")
            return None
        sample_file = str(target.get("sample_file") or "").strip()
        if sample_file:
            try:
                base_dir = account_dir.resolve()
                sample_path = (account_dir / sample_file).resolve()
                sample_path.relative_to(base_dir)
                if sample_path.is_file():
                    sample_path.unlink()
            except (OSError, ValueError):
                pass
        self.append_backend_log(f"数据反馈已删除：{account_name} | {target.get('source') or '反馈'} | {entry_id}")
        return target

    def collect_data_feedback_examples(self, limit=6, account_name=None):
        account_name = normalize_data_feedback_account_name(account_name or self.get_active_data_feedback_account_name())
        profile = self.load_data_feedback_profile(account_name)
        examples = [str(item).strip() for item in (profile.get("top_examples") or []) if str(item).strip()]
        bad_examples = [str(item).strip() for item in (profile.get("anti_patterns") or []) if str(item).strip()]
        return examples[:limit], bad_examples[:limit]

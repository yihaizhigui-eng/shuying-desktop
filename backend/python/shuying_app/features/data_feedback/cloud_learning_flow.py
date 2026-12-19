# -*- coding: utf-8 -*-
"""Selection and scheduling flow for data feedback cloud learning."""

from __future__ import annotations

import threading

from shuying_app.features.data_feedback import cloud_learning_deps as deps


class DataFeedbackCloudLearningFlowMixin:
    def is_data_feedback_cloud_worthy(self, entry, account_name=None):
        if not isinstance(entry, dict):
            return False, "invalid"
        if entry.get("script_is_metric_summary"):
            return False, "metric_summary"
        try:
            char_count = int(float(entry.get("char_count") or 0))
        except (TypeError, ValueError):
            char_count = 0
        if char_count < deps.CLOUD_LEARNING_MIN_SCRIPT_CHARS:
            return False, "script_too_short"

        views = self._cloud_learning_float(entry.get("views"))
        completion = self._cloud_learning_float(entry.get("completion_rate"))
        five_second = self._cloud_learning_float(entry.get("five_second_completion_rate"))
        two_second = self._cloud_learning_float(entry.get("two_second_completion_rate"))
        avg_watch = self._cloud_learning_float(entry.get("avg_watch_seconds"))

        has_useful_metric = any(value is not None for value in (views, completion, five_second, two_second, avg_watch))
        return True, "saved_feedback_with_metrics" if has_useful_metric else "saved_feedback_script_only"

    def schedule_data_feedback_cloud_learning(self, entry, account_name=None):
        if not isinstance(entry, dict):
            return False
        account_name = deps.normalize_data_feedback_account_name(account_name or entry.get("account_name") or "")
        accepted, reason = self.is_data_feedback_cloud_worthy(entry, account_name=account_name)
        if not accepted:
            return False
        payload = self.build_anonymous_data_feedback_cloud_payload(entry, account_name, reason=reason)
        if not payload:
            return False
        queued = self.queue_data_feedback_cloud_learning_payload(payload)
        if not queued:
            return False
        self._append_data_feedback_cloud_log("公共学习增强：反馈文案已进入加密上传队列。")
        worker = threading.Thread(target=self.try_upload_data_feedback_cloud_learning_queue, name="data-feedback-cloud-learning", daemon=True)
        worker.start()
        return True

    def _load_cloud_learning_license_status(self):
        status = deps.load_license_status() if deps.optional_dep("load_license_status") else {}
        return deps.normalize_license_status(status) if deps.optional_dep("normalize_license_status") else (status if isinstance(status, dict) else {})

    def _safe_get_local_device_id(self):
        try:
            return str(deps.get_local_device_id() if deps.optional_dep("get_local_device_id") else "").strip()
        except Exception:
            return ""

    def _append_data_feedback_cloud_log(self, message, level="INFO"):
        logger = getattr(self, "append_backend_log", None)
        if not callable(logger):
            return
        try:
            logger(message, level=level)
        except Exception:
            pass

# -*- coding: utf-8 -*-
"""Local queue helpers for anonymous data feedback cloud learning."""

from __future__ import annotations

from datetime import datetime

from shuying_app.features.data_feedback import cloud_learning_deps as deps


class DataFeedbackCloudLearningQueueMixin:
    def get_data_feedback_cloud_learning_queue_path(self):
        return deps.ensure_data_feedback_dir() / deps.CLOUD_LEARNING_QUEUE_FILE

    def load_data_feedback_cloud_learning_queue(self):
        data = deps.safe_load_json_file(self.get_data_feedback_cloud_learning_queue_path(), {})
        if not isinstance(data, dict):
            data = {}
        pending = [item for item in data.get("pending", []) if isinstance(item, dict)]
        uploaded = [str(item) for item in data.get("uploaded_digests", []) if str(item).strip()]
        return {
            "version": 1,
            "updated_at": str(data.get("updated_at") or ""),
            "pending": pending[-deps.CLOUD_LEARNING_MAX_PENDING:],
            "uploaded_digests": uploaded[-300:],
        }

    def save_data_feedback_cloud_learning_queue(self, data):
        data = data if isinstance(data, dict) else {}
        data["version"] = 1
        data["updated_at"] = datetime.now().isoformat(timespec="seconds")
        data["pending"] = [item for item in data.get("pending", []) if isinstance(item, dict)][-deps.CLOUD_LEARNING_MAX_PENDING:]
        data["uploaded_digests"] = [str(item) for item in data.get("uploaded_digests", []) if str(item).strip()][-300:]
        deps.safe_save_json_file(self.get_data_feedback_cloud_learning_queue_path(), data)

    def queue_data_feedback_cloud_learning_payload(self, payload):
        digest = str(payload.get("script_digest") or payload.get("sample_id") or "").strip()
        if not digest:
            return False
        queue = self.load_data_feedback_cloud_learning_queue()
        if digest in set(queue.get("uploaded_digests") or []):
            return False
        pending = [item for item in queue.get("pending", []) if isinstance(item, dict)]
        if any(str(item.get("script_digest") or item.get("sample_id") or "") == digest for item in pending):
            return False
        pending.append(payload)
        queue["pending"] = pending[-deps.CLOUD_LEARNING_MAX_PENDING:]
        self.save_data_feedback_cloud_learning_queue(queue)
        return True

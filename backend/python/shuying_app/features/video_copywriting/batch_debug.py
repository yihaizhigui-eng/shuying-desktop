# -*- coding: utf-8 -*-
"""Video copywriting batch debug and missing-clip repair helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime
from pathlib import Path

from shuying_app.config import paths as modular_paths

_deps = {}


def configure_video_copywriting_batch_debug_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting batch recognition dependency not configured: {name}")
    return value


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingBatchDebugMixin:
    def get_video_copywriting_batch_debug_dir(self, video_path):
        cache_dir = modular_paths.runtime_state_dir() / "cache" / "video_copywriting_batch_debug"
        video_digest = ""
        try:
            path = Path(str(video_path or "")).resolve()
            stat = path.stat()
            source = f"{path}|{stat.st_size}|{getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1000000000))}"
            video_digest = hashlib.sha1(source.encode("utf-8", errors="ignore")).hexdigest()[:24]
        except OSError:
            video_digest = hashlib.sha1(str(video_path or "").encode("utf-8", errors="ignore")).hexdigest()[:24]
        return cache_dir / (video_digest or "unknown")

    def save_video_copywriting_batch_debug(self, video_path, task_id, batch_label, payload):
        if os.environ.get("SHUYING_DISABLE_BATCH_DEBUG", "").strip().lower() in {"1", "true", "yes", "on"}:
            return None
        debug_dir = self.get_video_copywriting_batch_debug_dir(video_path)
        try:
            debug_dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        safe_label = re.sub(r"[^0-9A-Za-z._-]+", "_", str(batch_label or "batch")).strip("._-") or "batch"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_path = debug_dir / f"task_{int(task_id or 0)}_{safe_label}_{stamp}.json"
        data = dict(payload or {})
        data["task_id"] = int(task_id or 0)
        data["batch_label"] = str(batch_label or "")
        data["saved_at"] = datetime.now().isoformat(timespec="seconds")
        if "error" in data:
            data["error"] = redact_ai_secret(str(data.get("error") or ""))
        if "raw_excerpt" in data:
            data["raw_excerpt"] = str(data.get("raw_excerpt") or "")[:8000]
        temp_path = output_path.with_name(f"{output_path.name}.{uuid.uuid4().hex}.tmp")
        try:
            temp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temp_path, output_path)
            return output_path
        except OSError:
            try:
                if temp_path.exists():
                    temp_path.unlink()
            except OSError:
                pass
        return None

    def get_video_copywriting_missing_batch_items(self, batch, parsed):
        parsed = parsed or {}
        missing = []
        for item in batch or []:
            index = int(item.get("index", 0) or 0)
            if index > 0 and not str(parsed.get(index) or "").strip():
                missing.append(item)
        return missing

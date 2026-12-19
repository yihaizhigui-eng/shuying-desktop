# -*- coding: utf-8 -*-
"""Style memory storage helpers."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
import unicodedata
from pathlib import Path


class StyleMemoryStore:
    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.runtime_dir = None

    def ensure_dir(self):
        if self.runtime_dir is not None:
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            return self.runtime_dir
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        candidates = []
        portable_data = os.environ.get("SHUYING_PC_DATA_DIR", "").strip()
        if portable_data:
            candidates.append(Path(portable_data).expanduser() / "style_memory")
        if local_app_data:
            candidates.append(Path(local_app_data) / "ShuYingAI" / "style_memory")
        candidates.append(self.base_dir)
        candidates.append(Path(tempfile.gettempdir()) / "shuying_ai" / "style_memory")
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                self.runtime_dir = path.resolve()
                return self.runtime_dir
            except OSError:
                continue
        self.runtime_dir = self.base_dir
        return self.runtime_dir

    def index_path(self):
        return self.ensure_dir() / "style_memory_index.json"

    def profile_path(self):
        return self.ensure_dir() / "style_profile.json"


def normalize_style_memory_text(text):
    text = unicodedata.normalize("NFKC", str(text or ""))
    text = re.sub(r"```(?:txt|text|markdown)?|```", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+", "", text)
    return text.strip()


def get_style_memory_digest(text):
    return hashlib.sha256(normalize_style_memory_text(text).encode("utf-8", errors="ignore")).hexdigest()[:24]

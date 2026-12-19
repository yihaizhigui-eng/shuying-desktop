# -*- coding: utf-8 -*-
"""Video copywriting OCR resource fingerprint helpers."""

from __future__ import annotations

import hashlib
from pathlib import Path

_deps = {}


def configure_video_copywriting_media_subtitles_resources_dependencies(**deps):
    _deps.update(deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting media evidence dependency not configured: {name}")
    return value


def get_ort_directml_capi_dir(*args, **kwargs):
    return _dep("get_ort_directml_capi_dir")(*args, **kwargs)


class VideoCopywritingMediaSubtitlesResourcesMixin:
        def build_video_copywriting_ocr_resource_fingerprint(self, subocr_dir):
            root = Path(subocr_dir)
            files = []
            for name in (
                "subocr.dll",
                "onnxruntime.dll",
                "DirectML.dll",
                "onnxruntime_providers_dml.dll",
            ):
                path = root / name
                if path.exists():
                    files.append(path)
            ort_directml_dir = get_ort_directml_capi_dir()
            if ort_directml_dir:
                for name in (
                    "onnxruntime.dll",
                    "DirectML.dll",
                    "onnxruntime_providers_shared.dll",
                    "onnxruntime_providers_dml.dll",
                ):
                    path = ort_directml_dir / name
                    if path.exists():
                        files.append(path)
            resources = root / "alg-resources"
            if resources.exists():
                try:
                    files.extend(path for path in resources.rglob("*") if path.is_file())
                except OSError:
                    pass
            hasher = hashlib.sha256()
            for path in sorted(files, key=lambda item: str(item).lower()):
                try:
                    stat = path.stat()
                    try:
                        rel = path.relative_to(root)
                    except ValueError:
                        rel = path
                    hasher.update(str(rel).lower().encode("utf-8", errors="ignore"))
                    hasher.update(f"|{int(stat.st_size)}|{int(getattr(stat, 'st_mtime_ns', int(stat.st_mtime * 1000000000)))}\n".encode("utf-8"))
                except OSError:
                    continue
            return hasher.hexdigest() if files else "missing"

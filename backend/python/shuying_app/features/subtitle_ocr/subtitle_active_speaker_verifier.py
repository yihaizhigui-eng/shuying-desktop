# -*- coding: utf-8 -*-
"""Run the bundled TalkNet verifier in the packaged CUDA/CPU model runtime."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


SUBTITLE_ACTIVE_SPEAKER_VERIFIER_VERSION = "subtitle-active-speaker-verifier-v1"


def verify_subtitle_active_speaker_decisions(
    video_path: str | Path,
    decisions: Mapping[str, Any],
    references: Mapping[str, Sequence[Mapping[str, Any]]],
    manifests: Mapping[str, Mapping[str, Any]],
    *,
    python_path: str | Path,
    worker_cwd: str | Path,
    runner_path: str | Path,
    model_root: str | Path,
    face_model_root: str | Path,
    vendor_root: str | Path,
    timeout: float = 600.0,
) -> dict[str, Any]:
    runtime_root = Path(worker_cwd)
    site_packages = runtime_root / ".venv" / "Lib" / "site-packages"
    clips = []
    for clip_id, decision in decisions.items():
        manifest = manifests.get(str(clip_id)) if isinstance(manifests, Mapping) else None
        if not isinstance(decision, Mapping) or not isinstance(manifest, Mapping):
            continue
        identity = str(decision.get("identity") or "").strip()
        allowed_identities = list(dict.fromkeys(
            str(value or "").strip()
            for value in (decision.get("allowedIdentities") or [])
            if str(value or "").strip()
        ))
        raw_range = manifest.get("range") if isinstance(manifest.get("range"), Mapping) else {}
        try:
            start_seconds = float(raw_range.get("startSeconds"))
            end_seconds = float(raw_range.get("endSeconds"))
        except (TypeError, ValueError):
            continue
        if (not identity and not allowed_identities) or end_seconds <= start_seconds:
            continue
        clips.append({
            "clipId": str(clip_id),
            "identity": identity,
            **({"allowedIdentities": allowed_identities} if allowed_identities else {}),
            "startSeconds": start_seconds,
            "endSeconds": end_seconds,
        })
    report = {
        "version": SUBTITLE_ACTIVE_SPEAKER_VERIFIER_VERSION,
        "available": False,
        "model": "talknet-talkset",
        "clips": {},
    }
    if not clips:
        return {**report, "available": True, "reason": "no_clips"}
    required_paths = [
        Path(video_path),
        Path(python_path),
        Path(runner_path),
        Path(model_root),
        Path(face_model_root),
        site_packages,
    ]
    if not all(path.exists() for path in required_paths):
        return {**report, "reason": "runtime_missing"}
    request = {
        "videoPath": str(Path(video_path)),
        "modelRoot": str(Path(model_root)),
        "faceModelRoot": str(Path(face_model_root)),
        "vendorRoot": str(Path(vendor_root)),
        "sitePackages": str(site_packages),
        "pythonBase": str(runtime_root / "python312"),
        "references": {
            str(role): [
                {
                    **dict(item),
                    **(
                        {
                            "startSeconds": float(manifests[str(item.get("clipId"))]["range"]["startSeconds"]),
                            "endSeconds": float(manifests[str(item.get("clipId"))]["range"]["endSeconds"]),
                        }
                        if str(item.get("clipId") or "") in manifests
                        and isinstance(manifests[str(item.get("clipId"))].get("range"), Mapping)
                        else {}
                    ),
                }
                for item in items
                if isinstance(item, Mapping)
            ]
            for role, items in references.items()
        },
        "clips": clips,
    }
    with tempfile.TemporaryDirectory(prefix="shuying-active-speaker-") as temp_dir:
        request_path = Path(temp_dir) / "request.json"
        output_path = Path(temp_dir) / "result.json"
        runner_suffix = Path(runner_path).suffix.lower()
        isolated_runner_path = Path(temp_dir) / f"subtitle_active_speaker_runner{runner_suffix}"
        shutil.copyfile(runner_path, isolated_runner_path)
        request_path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        child_env = dict(os.environ)
        for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE"):
            child_env.pop(key, None)
        child_env["PYTHONNOUSERSITE"] = "1"
        python_base = Path(worker_cwd) / "python312"
        path_parts = [str(Path(python_path).parent), str(python_base), str(python_base / "DLLs")]
        path_parts.extend(
            item
            for item in str(child_env.get("PATH") or "").split(os.pathsep)
            if item and "runtime_local\\python" not in item.casefold()
        )
        child_env["PATH"] = os.pathsep.join(dict.fromkeys(path_parts))
        completed = subprocess.run(
            [str(python_path), str(isolated_runner_path), str(request_path), str(output_path)],
            cwd=str(worker_cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=max(30.0, float(timeout)),
            creationflags=creationflags,
            env=child_env,
            check=False,
        )
        if not output_path.is_file():
            return {
                **report,
                "reason": "worker_failed",
                "exitCode": completed.returncode,
                "detail": str(completed.stderr or completed.stdout or "")[-600:],
            }
        try:
            payload = json.loads(output_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {**report, "reason": "worker_result_invalid", "exitCode": completed.returncode}
    return {
        **report,
        **payload,
        "version": SUBTITLE_ACTIVE_SPEAKER_VERIFIER_VERSION,
        "exitCode": completed.returncode,
    }


__all__ = [
    "SUBTITLE_ACTIVE_SPEAKER_VERIFIER_VERSION",
    "verify_subtitle_active_speaker_decisions",
]

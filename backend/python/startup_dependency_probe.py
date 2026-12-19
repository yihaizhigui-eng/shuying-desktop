# -*- coding: utf-8 -*-
"""Black-box startup dependency probe executed by the frozen customer EXE."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import sys
from pathlib import Path, PurePosixPath


MODULES = (
    "http.cookies",
    "ctypes",
    "tkinter",
    "xml.dom.minidom",
    "shuying_app.app.startup_errors",
)
MANIFEST_NAME = "PACKAGE_MANIFEST.json"
MANIFEST_FORMAT = "shuying-full-package-manifest-v2"
MAX_MANIFEST_INTEGRITY_CHECKS = 25000
PACKAGE_INTEGRITY_SUFFIXES = {
    ".bin",
    ".dll",
    ".exe",
    ".onnx",
    ".pyd",
    ".pt",
    ".pth",
    ".safetensors",
    ".zip",
}
PACKAGE_INTEGRITY_PREFIXES = (
    "_internal/_tcl_data/",
    "_internal/_tk_data/",
    "_internal/extra_resources/ffmpeg/",
    "_internal/extra_resources/subocr/",
    "_internal/repair_tools/",
    "_internal/vendor/faster_whisper_models/",
    "_internal/vendor/whisper/",
    "_internal/vendor_onnxruntime_directml/",
    "_internal/vendor_video_hwaccel/",
    "_internal/vc/index-tts/checkpoints/",
    "_internal/vc/index-tts/python310/",
)
PACKAGE_INTEGRITY_EXACT = {
    "_internal/base_library.zip",
    "_internal/shuying_app/app/startup_errors.py",
    "_internal/shuying_app/app/workbench_entry.py",
    "_internal/startup_dependency_probe.py",
    "_internal/subocr_runner.py",
}
REPAIR_HINTS = (
    "一键修复述影AI.bat",
    "_internal/repair_tools/install_runtime_dependencies.ps1",
)


def _file_check(path: Path, minimum_size: int = 1) -> dict[str, object]:
    try:
        size = path.stat().st_size
        return {"ok": path.is_file() and size >= minimum_size, "path": str(path), "bytes": size}
    except Exception as error:
        return {"ok": False, "path": str(path), "error": f"{type(error).__name__}: {error}"}


def _module_check(name: str) -> dict[str, object]:
    try:
        module = importlib.import_module(name)
        return {
            "ok": True,
            "name": name,
            "path": str(getattr(module, "__file__", "") or "frozen/archive"),
        }
    except Exception as error:
        return {"ok": False, "name": name, "error": f"{type(error).__name__}: {error}"}


def _ctypes_check() -> dict[str, object]:
    try:
        import ctypes

        user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None
        return {"ok": True, "user32": bool(user32) if os.name == "nt" else "not-windows"}
    except Exception as error:
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}


def _tk_check() -> dict[str, object]:
    root = None
    try:
        import tkinter as tk

        root = tk.Tk()
        root.withdraw()
        root.update_idletasks()
        patchlevel = str(root.tk.call("info", "patchlevel"))
        return {"ok": True, "patchlevel": patchlevel}
    except Exception as error:
        return {"ok": False, "error": f"{type(error).__name__}: {error}"}
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _dedupe_paths(paths) -> list[Path]:
    result: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        if path is None:
            continue
        try:
            resolved = Path(path).resolve()
        except Exception:
            resolved = Path(path)
        key = str(resolved).casefold() if os.name == "nt" else str(resolved)
        if key in seen:
            continue
        seen.add(key)
        result.append(resolved)
    return result


def _resolve_customer_root(executable_root: Path, internal: Path) -> Path:
    candidates = [executable_root]
    if executable_root.name.casefold() == "app_runtime" and executable_root.parent.name.casefold() == "_internal":
        candidates.append(executable_root.parent.parent)
    for parent in executable_root.parents:
        candidates.append(parent)
        if len(candidates) >= 6:
            break
    if internal.name.casefold() == "_internal":
        candidates.append(internal.parent)
    for candidate in _dedupe_paths(candidates):
        if (candidate / MANIFEST_NAME).is_file():
            return candidate
    for candidate in _dedupe_paths(candidates):
        if (candidate / "_internal").is_dir():
            return candidate
    return executable_root


def _resolve_internal_dir(executable_root: Path, customer_root: Path, internal: Path) -> Path:
    candidates = [
        internal,
        customer_root / "_internal",
        executable_root / "_internal",
    ]
    if executable_root.name.casefold() == "app_runtime":
        candidates.append(executable_root.parent)
    for candidate in _dedupe_paths(candidates):
        if candidate.is_dir():
            return candidate
    return internal


def _safe_manifest_relative(record_path: str, package_root: str) -> str:
    normalized = str(record_path or "").replace("\\", "/").strip("/")
    root = str(package_root or "").replace("\\", "/").strip("/")
    if root and normalized.casefold().startswith((root + "/").casefold()):
        normalized = normalized[len(root) + 1 :]
    path = PurePosixPath(normalized)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        return ""
    if any(part in {"", "."} for part in path.parts):
        return ""
    return path.as_posix()


def _path_suffix(relative: str) -> str:
    name = str(relative or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "." + name.rsplit(".", 1)[-1].casefold() if "." in name else ""


def _should_check_manifest_record(relative: str) -> bool:
    lowered = relative.casefold()
    if lowered in {item.casefold() for item in PACKAGE_INTEGRITY_EXACT}:
        return True
    if any(lowered.startswith(prefix.casefold()) for prefix in PACKAGE_INTEGRITY_PREFIXES):
        return True
    return _path_suffix(lowered) in PACKAGE_INTEGRITY_SUFFIXES


def _classify_package_issue(relative: str) -> str:
    lowered = relative.casefold()
    suffix = _path_suffix(lowered)
    if suffix in {".dll", ".exe", ".pyd"}:
        return "native-binary-missing-or-quarantined"
    if suffix in {".onnx", ".pt", ".pth", ".safetensors", ".bin"} or "/checkpoints/" in lowered:
        return "model-file-missing-or-incomplete"
    if "/repair_tools/" in lowered:
        return "repair-tool-missing"
    return "package-file-missing-or-incomplete"


def _repair_hint_paths(customer_root: Path) -> list[str]:
    paths = []
    for relative in REPAIR_HINTS:
        path = customer_root / Path(*relative.split("/"))
        if path.exists():
            paths.append(str(path))
    return paths


def _manifest_integrity_check(customer_root: Path, *, require_manifest: bool) -> dict[str, object]:
    manifest_path = customer_root / MANIFEST_NAME
    if not manifest_path.is_file():
        return {
            "ok": not require_manifest,
            "present": False,
            "path": str(manifest_path),
            "warning": "package manifest is missing; cannot verify extraction integrity",
            "repair_hints": _repair_hint_paths(customer_root),
        }
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as error:
        return {
            "ok": False,
            "present": True,
            "path": str(manifest_path),
            "error": f"{type(error).__name__}: {error}",
            "repair_hints": _repair_hint_paths(customer_root),
        }
    records = manifest.get("files")
    if not isinstance(records, list):
        return {
            "ok": False,
            "present": True,
            "path": str(manifest_path),
            "error": "manifest files must be a list",
            "repair_hints": _repair_hint_paths(customer_root),
        }

    missing: list[dict[str, object]] = []
    undersized: list[dict[str, object]] = []
    checked = 0
    skipped = 0
    truncated = False
    package_root = str(manifest.get("package_root") or "")
    for record in records:
        if not isinstance(record, dict):
            skipped += 1
            continue
        relative = _safe_manifest_relative(str(record.get("path") or ""), package_root)
        if not relative or not _should_check_manifest_record(relative):
            skipped += 1
            continue
        if checked >= MAX_MANIFEST_INTEGRITY_CHECKS:
            truncated = True
            break
        checked += 1
        local_path = customer_root / Path(*relative.split("/"))
        try:
            expected_size = int(record.get("size") or 0)
        except (TypeError, ValueError):
            expected_size = 0
        try:
            actual_size = local_path.stat().st_size
        except Exception:
            missing.append(
                {
                    "path": relative,
                    "expected_bytes": expected_size,
                    "category": _classify_package_issue(relative),
                }
            )
            continue
        if expected_size > 0 and actual_size < expected_size:
            undersized.append(
                {
                    "path": relative,
                    "expected_bytes": expected_size,
                    "actual_bytes": actual_size,
                    "category": _classify_package_issue(relative),
                }
            )
    format_ok = manifest.get("format") == MANIFEST_FORMAT
    ok = format_ok and not missing and not undersized
    return {
        "ok": ok,
        "present": True,
        "path": str(manifest_path),
        "format": str(manifest.get("format") or ""),
        "format_ok": format_ok,
        "checked_files": checked,
        "skipped_files": skipped,
        "truncated": truncated,
        "missing": missing[:80],
        "undersized": undersized[:80],
        "missing_count": len(missing),
        "undersized_count": len(undersized),
        "diagnosis": (
            "package manifest format is unsupported or critical packaged files are missing/smaller; "
            "likely antivirus quarantine, incomplete unzip, or manual file deletion"
        )
        if not ok
        else "",
        "repair_hints": _repair_hint_paths(customer_root),
    }


def run_probe() -> dict[str, object]:
    executable_root = Path(sys.executable).resolve().parent
    raw_internal = Path(getattr(sys, "_MEIPASS", executable_root / "_internal")).resolve()
    customer_root = _resolve_customer_root(executable_root, raw_internal)
    internal = _resolve_internal_dir(executable_root, customer_root, raw_internal)
    frozen = bool(getattr(sys, "frozen", False))
    allow_source_stage_without_manifest = str(
        os.environ.get("SHUYING_ALLOW_SOURCE_STAGE_WITHOUT_PACKAGE_MANIFEST", "") or ""
    ).strip().lower() in {"1", "true", "yes", "on"}
    package_manifest = _manifest_integrity_check(
        customer_root,
        require_manifest=frozen and not allow_source_stage_without_manifest,
    )
    checks: dict[str, object] = {
        "modules": [_module_check(name) for name in MODULES],
        "ctypes_win32": _ctypes_check(),
        "tk_window": _tk_check(),
        "package_manifest": package_manifest,
        "files": {
            "ctypes_pyd": _file_check(internal / "_ctypes.pyd", 32 * 1024),
            "libffi": _file_check(internal / "libffi-8.dll", 16 * 1024),
            "tkinter_pyd": _file_check(internal / "_tkinter.pyd", 32 * 1024),
            "tcl_dll": _file_check(internal / "tcl86t.dll", 256 * 1024),
            "tk_dll": _file_check(internal / "tk86t.dll", 256 * 1024),
            "startup_errors_source": _file_check(
                internal / "shuying_app" / "app" / "startup_errors.py",
                1024,
            ),
            "native_launcher_internal": _file_check(
                internal / "ShuYingAI_Launcher.exe",
                32 * 1024,
            ),
            "powershell_launcher": _file_check(
                internal / "ShuYingAI_Launcher.ps1",
                512,
            ),
            "native_launcher_customer": _file_check(
                customer_root / "启动述影AI.exe",
                32 * 1024,
            ),
            "unified_repair_entry": _file_check(customer_root / "一键修复述影AI.bat", 64),
        },
    }
    failed: list[str] = []
    for item in checks["modules"]:
        if not item.get("ok"):
            failed.append(f"module:{item.get('name')}")
    for name in ("ctypes_win32", "tk_window"):
        if not checks[name].get("ok"):
            failed.append(name)
    if not package_manifest.get("ok"):
        failed.append("package_manifest")
    for name, item in checks["files"].items():
        if not item.get("ok"):
            failed.append(f"file:{name}")
    return {
        "ok": not failed,
        "frozen": frozen,
        "executable": str(Path(sys.executable).resolve()),
        "customer_root": str(customer_root),
        "internal": str(internal),
        "failed": failed,
        "checks": checks,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(list(argv or ()))
    result = run_probe()
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    stream = getattr(sys, "stdout", None) or getattr(sys, "__stdout__", None)
    if stream is not None:
        try:
            stream.write(payload + "\n")
            stream.flush()
        except Exception:
            pass
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

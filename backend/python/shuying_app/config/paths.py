# -*- coding: utf-8 -*-
"""Runtime path helpers shared by new modules.

Keep this module import-safe: it must not import the legacy UI file.
"""

from __future__ import annotations

import sys
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator


def runtime_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return project_root()


def bundle_dir() -> Path:
    return Path(getattr(sys, "_MEIPASS", runtime_dir()))


def project_root() -> Path:
    module_path = Path(__file__).resolve()
    if module_path.parent.name == "__pycache__":
        return module_path.parents[3]
    return module_path.parents[2]


def base_dir() -> Path:
    return runtime_dir()


def _first_existing_raw(paths: list[Path], default: Path) -> Path:
    for path in paths:
        if path.exists():
            return path
    return default


def _runtime_local_root_candidates() -> list[Path]:
    configured = os.environ.get("SHUYING_RUNTIME_LOCAL", "").strip()
    candidates: list[Path] = []
    if configured:
        candidates.append(Path(configured))
    candidates.extend(
        [
            base_dir() / "r",
            base_dir() / "runtime_local",
            bundle_dir() / "r",
            bundle_dir() / "runtime_local",
        ]
    )
    return candidates


def runtime_local_dir() -> Path:
    return _first_existing_raw(_runtime_local_root_candidates(), base_dir() / "runtime_local")


def runtime_config_dir() -> Path:
    return runtime_local_dir() / "config"


def runtime_deps_dir() -> Path:
    return runtime_local_dir() / "deps"


def runtime_resources_dir() -> Path:
    return runtime_local_dir() / "resources"


def runtime_state_dir() -> Path:
    configured = os.environ.get("SHUYING_PC_DATA_DIR", "").strip()
    return Path(configured).expanduser() if configured else runtime_local_dir() / "state"


def portable_export_dir() -> Path | None:
    configured = os.environ.get("SHUYING_PC_EXPORT_DIR", "").strip()
    if not configured:
        return None
    directory = Path(configured).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _path_key(path: Path) -> str:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    return str(resolved).casefold() if os.name == "nt" else str(resolved)


def unique_paths(*paths: Path) -> list[Path]:
    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        candidate = Path(path)
        key = _path_key(candidate)
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def first_existing_path(*paths: Path, default: Path | None = None) -> Path:
    candidates = unique_paths(*paths)
    for path in candidates:
        if path.exists():
            return path
    if default is not None:
        return default
    if candidates:
        return candidates[0]
    return base_dir()


def runtime_config_file(name: str) -> Path:
    return first_existing_path(
        runtime_config_dir() / name,
        bundle_dir() / "runtime_local" / "config" / name,
        base_dir() / name,
        bundle_dir() / name,
        default=runtime_config_dir() / name,
    )


def runtime_dependency_dir(name: str) -> Path:
    return first_existing_path(
        runtime_deps_dir() / name,
        bundle_dir() / "runtime_local" / "deps" / name,
        base_dir() / name,
        bundle_dir() / name,
        default=runtime_deps_dir() / name,
    )


def runtime_resource_dir(*parts: str) -> Path:
    if parts and parts[0] == "extra_resources":
        return first_existing_path(
            runtime_local_dir().joinpath("resources", *parts),
            bundle_dir().joinpath("r", "resources", *parts),
            bundle_dir().joinpath("runtime_local", "resources", *parts),
            base_dir().joinpath(*parts),
            bundle_dir().joinpath(*parts),
            default=runtime_local_dir().joinpath("resources", *parts),
        )
    return first_existing_path(
        runtime_resources_dir().joinpath(*parts),
        bundle_dir().joinpath("r", "resources", *parts),
        bundle_dir().joinpath("runtime_local", "resources", *parts),
        base_dir().joinpath(*parts),
        bundle_dir().joinpath(*parts),
        default=runtime_resources_dir().joinpath(*parts),
    )


def _runtime_candidates_for_root(root: Path, *parts: str) -> list[Path]:
    candidates = [
        root.joinpath("r", "deps", *parts),
        root.joinpath("r", "resources", *parts),
        root.joinpath("r", *parts),
        root.joinpath("runtime_local", "deps", *parts),
        root.joinpath("runtime_local", "resources", *parts),
        root.joinpath("runtime_local", *parts),
        root.joinpath(*parts),
    ]
    return candidates


def _windows_known_folder_path(folder_id: str) -> Path | None:
    if os.name != "nt":
        return None
    try:
        import ctypes
        import uuid
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_ulong),
                ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        folder_uuid = uuid.UUID(folder_id)
        guid = GUID(
            folder_uuid.time_low,
            folder_uuid.time_mid,
            folder_uuid.time_hi_version,
            (ctypes.c_ubyte * 8)(*folder_uuid.bytes[8:]),
        )
        path_ptr = wintypes.LPWSTR()
        ctypes.windll.shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(GUID),
            wintypes.DWORD,
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.LPWSTR),
        ]
        ctypes.windll.shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(
            ctypes.byref(guid),
            0,
            None,
            ctypes.byref(path_ptr),
        )
        if hr == 0 and path_ptr.value:
            return Path(path_ptr.value)
    except Exception:
        return None
    finally:
        try:
            if os.name == "nt" and "path_ptr" in locals() and path_ptr:
                ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        except Exception:
            pass
    return None


def _windows_registry_desktop_candidates() -> list[Path]:
    if os.name != "nt":
        return []
    paths: list[Path] = []
    try:
        import winreg

        registry_keys = (
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
        )
        for registry_key in registry_keys:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_key) as key:
                    value, _kind = winreg.QueryValueEx(key, "Desktop")
            except OSError:
                continue
            if value:
                paths.append(Path(os.path.expandvars(str(value))).expanduser())
    except Exception:
        return paths
    return paths


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    deduped: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        try:
            candidate = path.expanduser()
        except RuntimeError:
            candidate = path
        key = str(candidate).casefold() if os.name == "nt" else str(candidate)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(candidate)
    return deduped


def user_desktop_dir() -> Path:
    """Return the current user's Desktop without hardcoding a machine path."""

    candidates: list[Path] = []
    captured_desktop = os.environ.get("SHUYING_SYSTEM_DESKTOP_DIR", "").strip()
    if captured_desktop:
        candidates.append(Path(captured_desktop))
    known_desktop = _windows_known_folder_path("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")
    if known_desktop:
        candidates.append(known_desktop)
    candidates.extend(_windows_registry_desktop_candidates())

    for env_name in ("ONEDRIVE", "OneDrive", "OneDriveConsumer", "OneDriveCommercial"):
        env_value = os.environ.get(env_name)
        if not env_value:
            continue
        root = Path(env_value)
        candidates.append(root / "Desktop")
        candidates.append(root / "桌面")

    for env_name in ("SHUYING_LEGACY_USERPROFILE", "SHUYING_LEGACY_HOME"):
        env_value = os.environ.get(env_name)
        if not env_value:
            continue
        root = Path(env_value)
        candidates.append(root / "Desktop")
        candidates.append(root / "桌面")

    home = Path.home()
    candidates.append(home / "Desktop")
    candidates.append(home / "桌面")
    candidates = _dedupe_paths(candidates)

    for candidate in candidates:
        if candidate.exists() and candidate.is_dir():
            return candidate
    return candidates[0] if candidates else home / "Desktop"


def iter_existing_runtime_dirs(*parts: str) -> Iterator[Path]:
    short_roots = list(_iter_short_runtime_backend_roots(runtime_dir(), bundle_dir(), project_root()))
    candidates = unique_paths(
        *[candidate for root in short_roots for candidate in _runtime_candidates_for_root(root, *parts)],
        runtime_deps_dir().joinpath(*parts),
        runtime_resources_dir().joinpath(*parts),
        runtime_local_dir().joinpath(*parts),
        bundle_dir().joinpath("r", "deps", *parts),
        bundle_dir().joinpath("r", "resources", *parts),
        bundle_dir().joinpath("r", *parts),
        bundle_dir().joinpath("runtime_local", "deps", *parts),
        bundle_dir().joinpath("runtime_local", "resources", *parts),
        bundle_dir().joinpath("runtime_local", *parts),
        runtime_dir().joinpath(*parts),
        bundle_dir().joinpath(*parts),
        base_dir().joinpath(*parts),
    )
    seen: set[str] = set()
    for path in candidates:
        key = _path_key(path)
        if key in seen:
            continue
        seen.add(key)
        if path.exists():
            yield path


def _iter_short_runtime_backend_roots(*anchors: Path) -> Iterator[Path]:
    configured = os.environ.get("SHUYING_SHORT_RUNTIME_BACKEND", "").strip()
    if configured:
        yield Path(configured)
    seen: set[str] = set()
    for anchor in anchors:
        try:
            path = Path(anchor).resolve()
        except OSError:
            path = Path(anchor)
        for parent in (path, *path.parents):
            candidates: list[Path] = []
            name = parent.name.casefold()
            if name == "protected":
                candidates.append(parent / "SY" / "a" / "resources" / "b")
            elif name == "sy":
                candidates.append(parent / "a" / "resources" / "b")
            for candidate in candidates:
                key = _path_key(candidate)
                if key in seen:
                    continue
                seen.add(key)
                yield candidate


@dataclass(frozen=True)
class RuntimePaths:
    root: Path = base_dir()
    runtime_local: Path = runtime_local_dir()
    runtime_config: Path = runtime_config_dir()
    runtime_deps: Path = runtime_deps_dir()
    runtime_resources: Path = runtime_resources_dir()
    runtime_state: Path = runtime_state_dir()
    assets: Path = base_dir() / "assets"
    cache: Path = runtime_state_dir() / "cache"
    logs: Path = runtime_state_dir() / "logs"
    output: Path = runtime_state_dir() / "output"
    ai_settings: Path = runtime_config_file("ai_api_settings.json")
    license_status: Path = runtime_config_file("license_status.json")
    machine_identity: Path = runtime_config_file("machine_identity.json")
    auth_server_config: Path = runtime_config_file("auth_server_config.json")
    login_credentials: Path = runtime_config_file("login_credentials.json")

"""剪映草稿跨版本交付。

剪映 5.9 及更早版本读取 ``draft_content.json``，6.0 及以后通常读取
``draft_info.json``。新版主文件由剪映本机的 ``videoeditor.dll`` 加密；
我们只调用客户电脑已有的 DLL，不分发或复制 DLL。
"""
from __future__ import annotations

import json
import os
import re
try:
    import winreg
except ImportError:  # pragma: no cover - Linux CI has no Windows registry.
    winreg = None
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .contract import filesystem_path
from .vendor.pyJianYingDraft.draft_crypto import (
    DraftCryptoError,
    encrypt_draft_file,
)


@dataclass(frozen=True)
class JianyingInstallation:
    install_dir: Path
    version: Optional[str]
    major: Optional[int]
    dll_path: Path
    source: str

    @property
    def modern_format(self) -> bool:
        return self.major is None or self.major >= 6

    def receipt(self) -> dict:
        return {
            "installDir": str(self.install_dir),
            "version": self.version,
            "major": self.major,
            "dllPath": str(self.dll_path),
            "source": self.source,
            "modernFormat": self.modern_format,
        }


def _version_from_path(path: Path) -> tuple[Optional[str], Optional[int]]:
    match = re.search(r"(?<!\d)(\d+)(?:\.(\d+)){1,3}(?!\d)", path.name)
    if not match:
        return None, None
    version = match.group(0)
    return version, int(version.split(".", 1)[0])


def _candidate_dirs() -> list[tuple[Path, str]]:
    candidates: list[tuple[Path, str]] = []
    env_dir = os.environ.get("SHUYING_JIANYING_INSTALL_DIR")
    if env_dir:
        candidates.append((Path(env_dir), "environment"))
    for root in (
        Path(r"C:\剪映\JianyingPro"),
        Path(r"C:\Program Files\JianyingPro"),
        Path(r"C:\Program Files (x86)\JianyingPro"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro",
    ):
        if str(root) and root not in [item[0] for item in candidates]:
            candidates.append((root, "standard"))
    if os.name == "nt" and winreg is not None:
        for hive, key_name in (
            (winreg.HKEY_CURRENT_USER, r"Software\JianyingPro"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\JianyingPro"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\JianyingPro"),
        ):
            try:
                with winreg.OpenKey(hive, key_name) as key:
                    for value_name in ("InstallPath", "InstallDir", "Path"):
                        try:
                            value, _ = winreg.QueryValueEx(key, value_name)
                        except OSError:
                            continue
                        if value:
                            candidates.append((Path(value), "registry"))
            except OSError:
                pass
    return candidates


def detect_installation() -> Optional[JianyingInstallation]:
    """返回本机能实际提供 videoeditor.dll 的剪映安装。"""
    seen: set[Path] = set()
    for root, source in _candidate_dirs():
        if not root.exists():
            continue
        roots = [root]
        if root.name.lower() in {"jianyingpro", "jianying"}:
            roots.extend(sorted(root.glob("*"), reverse=True))
        for candidate in roots:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if resolved in seen or not resolved.is_dir():
                continue
            seen.add(resolved)
            dll = resolved / "videoeditor.dll"
            if dll.exists():
                version, major = _version_from_path(resolved)
                return JianyingInstallation(resolved, version, major, dll, source)
    return None


def _normalise_json(path: Path) -> bytes:
    return json.dumps(json.loads(filesystem_path(path).read_text(encoding="utf-8")), ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def prepare_compatible_draft(folder: Path) -> dict:
    """为旧版和新版同时准备主文件，并返回可审计的格式收据。

    旧版文件始终保留。检测到剪映本机安装时，额外把同一份 JSON 通过本机
    DLL 加密成 ``draft_info.json``，并解密回读比较，失败直接报错。
    """
    legacy = folder / "draft_content.json"
    if not filesystem_path(legacy).is_file():
        raise FileNotFoundError(f"剪映草稿主文件不存在: {legacy}")
    source = _normalise_json(legacy)
    installation = detect_installation()
    receipt = {
        "legacyFile": legacy.name,
        "modernFile": "draft_info.json",
        "modernFileCreated": False,
        "encrypted": False,
        "roundTrip": False,
        "installation": installation.receipt() if installation else None,
        "compatibilityBoundary": "5.9及以下读取draft_content.json；6.0及以上需要draft_info.json，具体版本以客户剪映实际行为为准",
    }
    if installation is None:
        return receipt
    plaintext = folder / ".draft_info.plain.json"
    filesystem_path(plaintext).write_bytes(source)
    modern = folder / "draft_info.json"
    try:
        encrypt_draft_file(
            filesystem_path(plaintext),
            filesystem_path(modern),
            jy_install_dir=installation.install_dir,
            isolated=True,
            validate_roundtrip=True,
        )
        receipt.update(modernFileCreated=True, encrypted=True, roundTrip=True)
    except (DraftCryptoError, OSError) as exc:
        raise RuntimeError(f"无法用本机剪映生成新版草稿：{exc}") from exc
    finally:
        filesystem_path(plaintext).unlink(missing_ok=True)
    return receipt

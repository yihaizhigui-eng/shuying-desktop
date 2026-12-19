# -*- coding: utf-8 -*-
"""Import, delete, and open actions for client skills."""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from tkinter import filedialog, messagebox

from .logic_scan import (
    CLIENT_SKILL_IGNORED_DIRS,
    CLIENT_SKILL_MAX_FILES,
    CLIENT_SKILL_MAX_FILE_BYTES,
    CLIENT_SKILL_MAX_TOTAL_BYTES,
    ClientSkillValidationError,
)


def re_drive_path(value):
    text = str(value or "")
    return text.startswith("//") or (len(text) >= 2 and text[1] == ":")


class SkillManagerActionsMixin:
    @staticmethod
    def _skill_candidate_files(root):
        root = Path(root)
        candidates = []
        if (root / "SKILL.md").is_file():
            return [root / "SKILL.md"]
        for skill_file in root.rglob("SKILL.md"):
            try:
                relative = skill_file.relative_to(root)
            except Exception:
                continue
            if len(relative.parts) > 7:
                continue
            if any(part.lower() in CLIENT_SKILL_IGNORED_DIRS for part in relative.parts):
                continue
            candidates.append(skill_file)
        return sorted(candidates, key=lambda path: (len(path.parts), str(path).lower()))

    @staticmethod
    def _safe_extract_skill_zip(zip_path, destination):
        zip_path = Path(zip_path)
        if zip_path.stat().st_size > CLIENT_SKILL_MAX_TOTAL_BYTES * 2:
            raise ClientSkillValidationError(["ZIP 文件过大，请控制在 20MB 以内"])
        total_files = 0
        total_bytes = 0
        destination = Path(destination).resolve()
        with zipfile.ZipFile(zip_path) as archive:
            for info in archive.infolist():
                raw_name = str(info.filename or "").replace("\\", "/")
                path = PurePosixPath(raw_name)
                if not raw_name or path.is_absolute() or ".." in path.parts or re_drive_path(raw_name):
                    raise ClientSkillValidationError([f"ZIP 中包含不安全路径：{raw_name or '未知文件'}"])
                mode = (int(info.external_attr or 0) >> 16) & 0o170000
                if mode == 0o120000:
                    raise ClientSkillValidationError([f"ZIP 中不能包含符号链接：{raw_name}"])
                if info.is_dir():
                    continue
                total_files += 1
                total_bytes += int(info.file_size or 0)
                if total_files > CLIENT_SKILL_MAX_FILES:
                    raise ClientSkillValidationError([f"ZIP 文件过多，最多 {CLIENT_SKILL_MAX_FILES} 个文件"])
                if info.file_size > CLIENT_SKILL_MAX_FILE_BYTES:
                    raise ClientSkillValidationError([f"ZIP 内单个文件超过 2MB：{raw_name}"])
                if total_bytes > CLIENT_SKILL_MAX_TOTAL_BYTES:
                    raise ClientSkillValidationError(["ZIP 解压后超过 10MB，请只保留规则和必要参考资料"])
                if info.compress_size and info.file_size / max(info.compress_size, 1) > 250:
                    raise ClientSkillValidationError([f"ZIP 压缩比例异常：{raw_name}"])
                target = (destination / Path(*path.parts)).resolve()
                if destination != target and destination not in target.parents:
                    raise ClientSkillValidationError([f"ZIP 中包含越界路径：{raw_name}"])
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)

    @contextlib.contextmanager
    def resolve_client_skill_source(self, source_value):
        source = Path(str(source_value or "")).expanduser()
        if not source.exists():
            raise ClientSkillValidationError(["没有找到你选择的 Skill 文件或文件夹"])
        if source.is_file() and source.suffix.lower() == ".zip":
            with tempfile.TemporaryDirectory(prefix="shuying-skill-") as temp:
                self._safe_extract_skill_zip(source, temp)
                candidates = self._skill_candidate_files(temp)
                if not candidates:
                    raise ClientSkillValidationError(["ZIP 里没有找到 SKILL.md"])
                if len(candidates) > 1:
                    raise ClientSkillValidationError(
                        [f"这个 ZIP 里有 {len(candidates)} 个 Skill。请解压后，选择要安装的那个 Skill 文件夹"]
                    )
                yield candidates[0], "zip"
            return
        if source.is_dir():
            candidates = self._skill_candidate_files(source)
            if not candidates:
                raise ClientSkillValidationError(["这个文件夹里没有找到 SKILL.md"])
            if len(candidates) > 1:
                raise ClientSkillValidationError(
                    [f"这个文件夹里有 {len(candidates)} 个 Skill。请进入其中一个 Skill 文件夹再安装"]
                )
            yield candidates[0], "folder"
            return
        if source.is_file():
            yield source, "file"
            return
        raise ClientSkillValidationError(["请选择 SKILL.md、Skill 文件夹或 ZIP 压缩包"])

    @staticmethod
    def _copy_reviewed_skill(source_root, target_root, review, raw):
        source_root = Path(source_root).resolve()
        target_root = Path(target_root)
        target_root.mkdir(parents=True, exist_ok=False)
        for relative_value in review.get("copyFiles") or []:
            relative = Path(str(relative_value))
            source = (source_root / relative).resolve()
            if source_root != source and source_root not in source.parents:
                raise ClientSkillValidationError([f"复制路径不能跳出 Skill 目录：{relative}"])
            if not source.is_file():
                raise ClientSkillValidationError([f"安装时找不到文件：{relative}"])
            target = target_root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if str(relative).replace("\\", "/").lower() == "skill.md":
                normalized_raw = str(raw or "").replace("\r\n", "\n").replace("\r", "\n")
                target.write_text(normalized_raw, encoding="utf-8")
            else:
                shutil.copy2(source, target)

    def import_client_skill_path(self, source_value, *, overwrite=False):
        self.ensure_skill_manager_state()
        with self.resolve_client_skill_source(source_value) as (source, source_type):
            if source.name != "SKILL.md":
                raise ClientSkillValidationError(["文件名必须是 SKILL.md；普通 Markdown 不能安装成 Skill"])
            review = self.validate_client_skill_import(source)
            info = self.parse_client_skill_file(source, "用户")
            target_root = self.get_user_skill_dir()
            target_root.mkdir(parents=True, exist_ok=True)
            target = target_root / self.safe_skill_folder_name(info.name)
            existing_record = self.get_skill_library_record(info.name)
            if target.exists() and existing_record.get("checksum") == review.get("checksum"):
                return {
                    "ok": True,
                    "imported": False,
                    "updated": False,
                    "message": "这个 Skill 已经安装，不需要重复安装。",
                    "review": review,
                    "name": info.name,
                }
            if target.exists() and not overwrite:
                error = FileExistsError(f"Skill「{info.display_name or info.name}」已经安装。")
                error.skill_name = info.name
                error.review = review
                raise error

            raw = self.read_skill_text_for_validation(source, [], [])
            staging_parent = target_root.parent
            staging_root = Path(tempfile.mkdtemp(prefix=f".{info.name}-install-", dir=str(staging_parent)))
            staging_path = staging_root / self.safe_skill_folder_name(info.name)
            backup_path = None
            try:
                self._copy_reviewed_skill(source.parent, staging_path, review, raw)
                self.validate_client_skill_import(staging_path / "SKILL.md")
                if target.exists():
                    backup_root = staging_parent / ".skill-backups"
                    backup_root.mkdir(parents=True, exist_ok=True)
                    backup_path = backup_root / f"{info.name}-{os.getpid()}"
                    if backup_path.exists():
                        shutil.rmtree(backup_path, ignore_errors=True)
                    shutil.move(str(target), str(backup_path))
                shutil.move(str(staging_path), str(target))
                if backup_path and backup_path.exists():
                    shutil.rmtree(backup_path, ignore_errors=True)
                shutil.rmtree(staging_root, ignore_errors=True)
            except Exception:
                shutil.rmtree(staging_root, ignore_errors=True)
                if backup_path and backup_path.exists() and not target.exists():
                    shutil.move(str(backup_path), str(target))
                raise

            now = self.utc_now_text()
            installed_at = str(existing_record.get("installedAt") or now)
            warnings = [item for item in (review.get("warnings") or []) if isinstance(item, dict)]
            enabled = bool(review.get("modelInvocationRecommended", True))
            self.update_skill_library_record(
                info.name,
                enabled=enabled,
                reviewStatus=str(review.get("status") or "passed"),
                reviewScore=int(review.get("score", 100) or 0),
                reviewSummary=str(review.get("summary") or ""),
                reviewWarnings=warnings,
                version=str(review.get("version") or ""),
                installedAt=installed_at,
                updatedAt=now,
                checksum=str(review.get("checksum") or ""),
                domains=list(review.get("domains") or []),
                safeMode=bool(review.get("safeMode", False)),
                requiresManualReview=bool(review.get("requiresManualReview", False)),
                sourceType=source_type,
            )
            self.append_backend_log(
                f"{'已更新' if overwrite and existing_record else '已安装'}用户 Skill：{info.name}"
            )
            return {
                "ok": True,
                "imported": True,
                "updated": bool(overwrite and existing_record),
                "message": (
                    "Skill 已更新并重新审查。"
                    if overwrite and existing_record
                    else ("Skill 已用安全模式安装；外部脚本和权限不会生效。" if review.get("safeMode") else "Skill 已通过审查并安装。")
                ),
                "review": review,
                "name": info.name,
                "target": str(target),
            }

    def find_user_skill_item(self, name):
        key = str(name or "").strip().lower()
        for item in self.scan_client_skills():
            if str(item.source) == "用户" and str(item.name).lower() == key:
                return item
        return None

    def set_client_skill_enabled(self, name, enabled):
        item = self.find_user_skill_item(name)
        if item is None:
            raise ValueError("没有找到这个用户 Skill。")
        if bool(enabled) and getattr(item, "requires_manual_review", False):
            raise ValueError("这个 Skill 依赖外部脚本或高权限工具，述影不能自动启用。请先改成纯文字规则后重新安装。")
        self.update_skill_library_record(item.name, enabled=bool(enabled), updatedAt=self.utc_now_text())
        self.append_backend_log(f"已{'启用' if enabled else '停用'}用户 Skill：{item.name}")
        return self.find_user_skill_item(item.name)

    def delete_client_skill_by_name(self, name):
        item = self.find_user_skill_item(name)
        if item is None:
            raise ValueError("没有找到这个用户 Skill。")
        skill_path = Path(item.path).resolve()
        user_root = self.get_user_skill_dir().resolve()
        if user_root != skill_path and user_root not in skill_path.parents:
            raise ValueError("这个 Skill 不在用户能力目录里，不能删除。")
        if skill_path.is_dir():
            shutil.rmtree(skill_path)
        else:
            skill_path.unlink(missing_ok=True)
        self.delete_skill_library_record(item.name)
        self.append_backend_log(f"已删除用户 Skill：{item.name}")
        return True

    def remove_invalid_client_skill(self, record_id):
        self.scan_client_skills()
        record = next(
            (item for item in (getattr(self, "invalid_client_skill_errors", []) or []) if str(item.get("id")) == str(record_id)),
            None,
        )
        if not record:
            raise ValueError("没有找到这条拦截记录。")
        skill_file = Path(str(record.get("path") or "")).resolve()
        user_root = self.get_user_skill_dir().resolve()
        if user_root != skill_file and user_root not in skill_file.parents:
            raise ValueError("拦截文件不在用户能力目录里，不能删除。")
        target = skill_file.parent if skill_file.name == "SKILL.md" else skill_file
        if target == user_root:
            raise ValueError("不能删除整个用户能力目录。")
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
        self.append_backend_log(f"已移除拦截的 Skill：{target.name}")
        return True

    def import_client_skill_folder(self):
        self.ensure_skill_manager_state()
        source_file = filedialog.askopenfilename(
            title="选择 SKILL.md 或 Skill ZIP 压缩包",
            filetypes=(("Skill 能力包", "*.md *.zip"), ("All files", "*.*")),
        )
        if not source_file:
            return
        try:
            result = self.import_client_skill_path(source_file)
        except FileExistsError as error:
            if not messagebox.askyesno("更新 Skill", f"{error}\n\n是否用这次选择的版本更新它？"):
                return
            try:
                result = self.import_client_skill_path(source_file, overwrite=True)
            except Exception as update_error:
                messagebox.showwarning("Skill 没有安装", self._friendly_skill_import_error(update_error))
                return
        except Exception as error:
            messagebox.showwarning("Skill 没有安装", self._friendly_skill_import_error(error))
            return
        self.refresh_skill_manager_page()
        messagebox.showinfo("Skill 已安装", str(result.get("message") or "Skill 已通过审查并安装。"))

    def _friendly_skill_import_error(self, error):
        if isinstance(error, ClientSkillValidationError):
            payload = error.to_dict()
            issues = payload.get("errors") or []
            details = []
            for issue in issues[:4]:
                title = str(issue.get("title") or "需要修正")
                fix = str(issue.get("fix") or issue.get("detail") or "")
                details.append(f"{title}：{fix}")
            return "这个 Skill 不能安装。\n\n" + "\n".join(details)
        return str(error or "安装失败")

    def delete_client_skill(self, item):
        self.ensure_skill_dirs()
        read_only = bool(getattr(item, "read_only", False))
        if hasattr(self, "is_read_only_client_skill"):
            read_only = read_only or self.is_read_only_client_skill(item)
        if read_only:
            messagebox.showinfo("只读 Skill", "这个 Skill 是只读资产，用户不能在客户端删除或修改。")
            return

        skill_path = Path(item.path).resolve()
        allowed_roots = [self.get_user_skill_dir().resolve()]
        if not any(skill_path == root or root in skill_path.parents for root in allowed_roots):
            messagebox.showerror("审查 Skill", "这个 Skill 不在客户端技能目录里，不能删除。")
            return

        title = item.display_name or item.name
        if not messagebox.askyesno("删除 Skill", f"确定删除用户 Skill「{title}」吗？"):
            return

        try:
            if skill_path.is_dir():
                shutil.rmtree(skill_path)
            else:
                skill_path.unlink()
        except Exception as error:
            messagebox.showerror("删除 Skill", f"删除失败：{error}")
            return

        self.append_backend_log(f"已删除客户端 Skill：{item.name}")
        self.refresh_skill_manager_page()
        messagebox.showinfo("删除 Skill", "Skill 已删除。")

    def open_client_skill_dir(self, target="user"):
        self.ensure_skill_dirs()
        if target != "user":
            messagebox.showinfo("内置 Skill", "内置 Skill 是软件内部资产，已加密保护，不提供目录浏览。")
            return
        self.open_client_skill_path(self.get_user_skill_dir())

    def open_client_skill_item_path(self, item):
        read_only = bool(getattr(item, "read_only", False))
        if hasattr(self, "is_read_only_client_skill"):
            read_only = read_only or self.is_read_only_client_skill(item)
        if read_only:
            messagebox.showinfo("只读 Skill", "这个 Skill 是只读资产，用户不能打开目录进行修改。")
            return
        path = Path(item.path)
        self.open_client_skill_path(path if path.is_dir() else path.parent)

    def open_client_skill_path(self, path):
        path = Path(path)
        try:
            if os.name == "nt":
                os.startfile(path)  # noqa: S606
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as error:
            messagebox.showerror("审查 Skill", f"打开目录失败：{error}")

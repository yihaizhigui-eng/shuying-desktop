# -*- coding: utf-8 -*-
"""Skill scanning, validation, and parsing helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from shuying_app.agent_runtime.agents.skill_review import SkillReviewAgent

from . import logic_config
from .logic_models import ClientSkill
from .logic_protected_bundle import _protected_skill_bundle_cache, decrypt_protected_skill_bundle


CLIENT_SKILL_BACKEND_HIDDEN_NAMES = {
    "design-visual-frontend",
    "full-sensing-accelerator",
    "koubo-human-voice",
    "notion-knowledge-capture",
    "shuying-ui-redesign",
    "ui-craft",
    "ui-icon-polish",
    "ui-polish",
}
CLIENT_SKILL_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
CLIENT_SKILL_MAX_FILES = 200
CLIENT_SKILL_MAX_TOTAL_BYTES = 10 * 1024 * 1024
CLIENT_SKILL_MAX_FILE_BYTES = 2 * 1024 * 1024
CLIENT_SKILL_IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    "runtime_local",
    ".venv",
    "venv",
}
CLIENT_SKILL_BLOCKED_SUFFIXES = {
    ".bat",
    ".bin",
    ".cmd",
    ".com",
    ".dll",
    ".dylib",
    ".exe",
    ".jar",
    ".msi",
    ".pif",
    ".ps1",
    ".pyc",
    ".pyd",
    ".scr",
    ".sh",
    ".so",
    ".vbs",
}
CLIENT_SKILL_SCRIPT_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".go",
    ".html",
    ".htm",
    ".java",
    ".js",
    ".jsx",
    ".lua",
    ".php",
    ".pl",
    ".py",
    ".rb",
    ".rs",
    ".svg",
    ".ts",
    ".tsx",
}
CLIENT_SKILL_STATIC_SUFFIXES = {
    "",
    ".csv",
    ".gif",
    ".jpeg",
    ".jpg",
    ".json",
    ".md",
    ".png",
    ".txt",
    ".webp",
    ".yaml",
    ".yml",
}
CLIENT_SKILL_TEXT_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".csv",
    ".go",
    ".html",
    ".htm",
    ".java",
    ".js",
    ".json",
    ".jsx",
    ".lua",
    ".md",
    ".php",
    ".pl",
    ".py",
    ".rb",
    ".rs",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}
CLIENT_SKILL_LIBRARY_STATE_FILE = ".shuying-skill-library.json"
CLIENT_SKILL_BUILTIN_DOMAINS = {
    "humanizer": ("movie-commentary", "spoken-content", "rewrite-review"),
    "shuying-ip-writer": ("movie-commentary", "ai-comic-drama", "spoken-content", "rewrite-review"),
}
CLIENT_SKILL_CONTROL_FIELDS = {
    "allowed-tools",
    "allowed_tools",
    "commands",
    "env",
    "environment",
    "mcp",
    "permissions",
    "secrets",
    "tools",
}
CLIENT_SKILL_FIX_HINTS = (
    ("文件名必须是 SKILL.md", "把入口文件命名为 SKILL.md；普通 Markdown 文档不能当成 Skill 导入。"),
    ("frontmatter", "在文件开头补上 --- 包裹的 YAML，并至少填写 name 和 description。"),
    ("第一行必须是 ---", "把 YAML frontmatter 放在文件最开头，第一行必须是 ---。"),
    ("缺少 name", "在 frontmatter 中填写小写英文/数字/横杠组成的 name。"),
    ("name 只能", "把 name 改成 lowercase-hyphen 风格，例如 software-delivery-helper。"),
    ("缺少 description", "补充 description，写清楚它解决什么问题、什么时候触发。"),
    ("description 太短", "把 description 写具体一些，放入用户自然会说的关键词。"),
    ("外部工具权限", "述影会忽略 allowed-tools/tools/permissions 等字段；如果 Skill 必须依赖工具，请改成纯文字规则。"),
    ("提示注入", "移除忽略/覆盖系统规则之类的指令，Skill 不能要求绕过安全规则。"),
    ("泄露密钥", "移除读取、打印、外传密钥/令牌/密码的内容。"),
    ("高危删除", "移除格式化磁盘、递归强删系统路径等高风险命令。"),
    ("可执行文件", "移除 .exe/.bat/.ps1/.sh 等可执行文件；它们不会进入述影能力库。"),
    ("文件类型不支持", "只保留 SKILL.md、references/、agents/openai.yaml 和必要的图片/文本资料。"),
    ("引用路径不能跳出", "把引用文件放进当前 Skill 目录下的 references/assets/agents 等子目录。"),
    ("引用的文件不存在", "补齐 SKILL.md 中引用的本地资料，或删除失效引用。"),
    ("UTF-8", "用无 BOM 的 UTF-8 重新保存 SKILL.md。"),
    ("正文太短", "在正文写清楚规则、流程、约束和示例。"),
    ("一级标题", "在 frontmatter 后添加一个 # 一级标题，方便审查和展示。"),
    ("文件过多", "删掉无关资料，只保留必要说明和参考文件。"),
    ("总大小超过", "压缩能力包，只保留规则和必要参考资料。"),
)


class _UniqueKeySafeLoader(yaml.SafeLoader):
    pass


def _construct_unique_mapping(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key ({key})",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


class ClientSkillValidationError(ValueError):
    """Raised when a user supplied skill package fails the import gate."""

    def __init__(self, errors, *, review=None):
        self.errors = tuple(str(error) for error in (errors or ()) if str(error).strip())
        self.review = dict(review or {})
        message = "Skill 校验未通过：" + "；".join(self.errors[:8])
        super().__init__(message)

    def to_dict(self):
        review_errors = [item for item in (self.review.get("errors") or []) if isinstance(item, dict)]
        issues = list(review_errors)
        seen_details = {str(item.get("detail") or "") for item in issues}
        for index, error in enumerate(self.errors):
            if error in seen_details:
                continue
            issues.append(
                {
                    "code": f"validation_{index + 1}",
                    "title": self._issue_title(error),
                    "detail": error,
                    "fix": SkillManagerScanMixin.client_skill_fix_hint(error),
                    "severity": "error",
                    "file": "SKILL.md",
                }
            )
        return {
            **self.review,
            "passed": False,
            "status": "blocked",
            "score": 0,
            "headline": "这个 Skill 不能安装",
            "summary": "发现必须修复的问题。它没有进入能力库。",
            "errors": issues,
        }

    @staticmethod
    def _issue_title(error):
        text = str(error or "")
        labels = (
            ("文件名必须", "入口文件不对"),
            ("frontmatter", "缺少 Skill 信息"),
            ("YAML", "Skill 信息格式有误"),
            ("name", "Skill 名称不合规"),
            ("description", "用途说明不完整"),
            ("正文", "Skill 正文不完整"),
            ("一级标题", "缺少正文标题"),
            ("UTF-8", "文件编码不支持"),
            ("提示注入", "包含危险指令"),
            ("密钥", "包含密钥风险"),
            ("高危", "包含高危命令"),
            ("可执行", "包含可执行文件"),
            ("文件类型", "包含不支持的文件"),
            ("路径", "文件路径不安全"),
        )
        for needle, title in labels:
            if needle in text:
                return title
        return "Skill 未通过检查"


class SkillManagerScanMixin:
    def ensure_skill_manager_state(self):
        if hasattr(self, "skill_manager_items"):
            if not hasattr(self, "invalid_client_skill_errors"):
                self.invalid_client_skill_errors = []
            return
        self.skill_manager_items = []
        self.invalid_client_skill_errors = []
        self.skill_manager_status_text = "等待扫描客户端技能"
        self.skill_manager_status_color = self.colors["muted"]

    def get_builtin_skill_dir(self):
        skill_dir = logic_config.SKILL_MANAGER_BUILTIN_DIR
        return skill_dir if skill_dir.is_absolute() else logic_config.BASE_DIR / skill_dir

    def get_protected_skill_bundle_path(self):
        bundle_path = logic_config.SKILL_MANAGER_PROTECTED_BUNDLE
        return bundle_path if bundle_path.is_absolute() else logic_config.BASE_DIR / bundle_path

    def get_user_skill_dir(self):
        skill_dir = logic_config.SKILL_MANAGER_USER_DIR
        return skill_dir if skill_dir.is_absolute() else logic_config.BASE_DIR / skill_dir

    def get_skill_scan_dirs(self):
        return (
            ("内置", self.get_builtin_skill_dir()),
            ("用户", self.get_user_skill_dir()),
        )

    def ensure_skill_dirs(self):
        self.get_user_skill_dir().mkdir(parents=True, exist_ok=True)

    def get_skill_library_state_path(self):
        return self.get_user_skill_dir() / CLIENT_SKILL_LIBRARY_STATE_FILE

    def load_skill_library_state(self):
        path = self.get_skill_library_state_path()
        try:
            payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        except Exception:
            payload = {}
        skills = payload.get("skills") if isinstance(payload, dict) else {}
        return {"version": 1, "skills": skills if isinstance(skills, dict) else {}}

    def save_skill_library_state(self, payload):
        self.ensure_skill_dirs()
        path = self.get_skill_library_state_path()
        state = {
            "version": 1,
            "skills": dict((payload or {}).get("skills") or {}),
        }
        temp_path = path.with_name(path.name + f".{os.getpid()}.tmp")
        temp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_path.replace(path)
        return state

    def get_skill_library_record(self, name):
        key = str(name or "").strip().lower()
        return dict(self.load_skill_library_state().get("skills", {}).get(key) or {})

    def update_skill_library_record(self, name, **values):
        key = str(name or "").strip().lower()
        if not key:
            return {}
        state = self.load_skill_library_state()
        record = dict(state["skills"].get(key) or {})
        for field, value in values.items():
            if value is not None:
                record[field] = value
        state["skills"][key] = record
        self.save_skill_library_state(state)
        return record

    def delete_skill_library_record(self, name):
        key = str(name or "").strip().lower()
        state = self.load_skill_library_state()
        removed = state["skills"].pop(key, None)
        self.save_skill_library_state(state)
        return removed

    @staticmethod
    def utc_now_text():
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()

    def load_protected_builtin_skill_items(self):
        bundle_path = self.get_protected_skill_bundle_path()
        self.protected_skill_bundle_error = ""
        if not bundle_path.exists():
            return [], False
        try:
            stat = bundle_path.stat()
            cache_key = (str(bundle_path.resolve()), stat.st_mtime_ns, stat.st_size)
            cached = _protected_skill_bundle_cache.get(cache_key)
            if cached is None:
                cached = decrypt_protected_skill_bundle(bundle_path)
                _protected_skill_bundle_cache.clear()
                _protected_skill_bundle_cache[cache_key] = cached
            items = [
                self.parse_protected_client_skill(entry, bundle_path)
                for entry in cached.get("skills", [])
                if isinstance(entry, dict)
            ]
            return items, True
        except Exception as error:
            self.protected_skill_bundle_error = str(error)
            return [], True

    def scan_plaintext_skill_dir(self, root, source):
        root = Path(root)
        if not root.exists():
            return []
        if root.is_file():
            if not self.is_skill_markdown_file(root):
                return []
            item = self.safe_parse_plaintext_skill(root, source, skill_file=root)
            return [item] if item else []
        items = []
        for skill_file in sorted(
            (child for child in root.iterdir() if child.is_file() and self.is_skill_markdown_file(child)),
            key=lambda item: item.name.lower(),
        ):
            item = self.safe_parse_plaintext_skill(skill_file, source, skill_file=skill_file)
            if item:
                items.append(item)
        for folder in sorted((child for child in root.iterdir() if child.is_dir()), key=lambda item: item.name.lower()):
            skill_file = folder / "SKILL.md"
            if not skill_file.exists():
                continue
            item = self.safe_parse_plaintext_skill(folder, source, skill_file=skill_file)
            if item:
                items.append(item)
        return items

    def safe_parse_plaintext_skill(self, root, source, *, skill_file):
        try:
            if self.should_validate_user_skill_source(source):
                review = self.validate_client_skill_import(skill_file)
                cache = getattr(self, "_validated_skill_reviews", None)
                if not isinstance(cache, dict):
                    cache = {}
                    self._validated_skill_reviews = cache
                cache[str(Path(skill_file).resolve()).lower()] = dict(review or {})
            root = Path(root)
            return self.parse_client_skill(root, source) if root.is_dir() else self.parse_client_skill_file(root, source)
        except Exception as error:
            self.record_invalid_client_skill(skill_file, error)
            return None

    def iter_client_skill_infos(self):
        protected_items, protected_attempted = self.load_protected_builtin_skill_items()
        if protected_attempted:
            for item in protected_items:
                yield item
        else:
            for item in self.scan_plaintext_skill_dir(self.get_builtin_skill_dir(), "内置"):
                yield item
        for item in self.scan_plaintext_skill_dir(self.get_user_skill_dir(), "用户"):
            yield item

    def scan_client_skills(self):
        self.ensure_skill_manager_state()
        self.ensure_skill_dirs()
        self.invalid_client_skill_errors = []
        self._validated_skill_reviews = {}
        by_name = {}
        order = []
        for info in self.iter_client_skill_infos():
            key = info.name.lower()
            existing = by_name.get(key)
            if existing is not None and str(existing.source) == "用户" and str(info.source) == "内置":
                continue
            if key not in by_name:
                order.append(key)
            if existing is None or str(info.source) == "用户":
                by_name[key] = info
        items = [by_name[key] for key in order if key in by_name]
        self.skill_manager_items = items
        self._global_writing_skill_items_cache = {}
        invalid_count = len(getattr(self, "invalid_client_skill_errors", []) or [])
        if getattr(self, "protected_skill_bundle_error", ""):
            status = f"内置能力包异常，已扫描 {len(items)} 个能力"
            color = self.colors.get("orange", "#f59e0b")
        elif invalid_count:
            status = f"已扫描 {len(items)} 个客户端能力，跳过 {invalid_count} 个无效 Skill"
            color = self.colors.get("orange", "#f59e0b")
        elif self.get_protected_skill_bundle_path().exists():
            status = f"已扫描 {len(items)} 个客户端能力，内置能力已保护"
            color = self.colors["green"] if items else self.colors["muted"]
        else:
            status = f"已扫描 {len(items)} 个客户端能力"
            color = self.colors["green"] if items else self.colors["muted"]
        self.set_skill_manager_status(status, color)
        return items

    @staticmethod
    def should_validate_user_skill_source(source):
        return str(source or "").strip() == "用户"

    def record_invalid_client_skill(self, skill_file, error):
        skill_path = Path(skill_file)
        error_text = str(error)
        message = f"{skill_path.name}: {error_text}"
        try:
            relative_key = str(skill_path.resolve().relative_to(self.get_user_skill_dir().resolve())).replace("\\", "/")
        except Exception:
            relative_key = f"{skill_path.parent.name}/{skill_path.name}"
        record_id = hashlib.sha256(relative_key.lower().encode("utf-8", errors="ignore")).hexdigest()[:20]
        errors = getattr(self, "invalid_client_skill_errors", None)
        if not isinstance(errors, list):
            errors = []
            self.invalid_client_skill_errors = errors
        errors.append(
            {
                "id": record_id,
                "path": str(skill_path),
                "fileName": skill_path.name,
                "folder": skill_path.parent.name,
                "error": error_text,
                "fix": self.client_skill_fix_hint(error_text),
                "issues": error.to_dict().get("errors", []) if isinstance(error, ClientSkillValidationError) else [],
            }
        )
        if hasattr(self, "append_backend_log"):
            try:
                self.append_backend_log(f"已跳过无效 Skill：{message}", level="WARN")
            except Exception:
                pass

    @staticmethod
    def client_skill_fix_hint(error):
        text = str(error or "")
        for needle, hint in CLIENT_SKILL_FIX_HINTS:
            if needle in text:
                return hint
        return "按标准 SKILL.md 包结构修正后重新导入；如果不确定，先只保留 name、description 和正文规则。"

    def get_invalid_client_skill_records(self, limit=50):
        records = getattr(self, "invalid_client_skill_errors", []) or []
        safe_records = []
        for index, record in enumerate(records[: max(int(limit or 0), 0)]):
            if isinstance(record, dict):
                error = str(record.get("error") or "")
                path = Path(str(record.get("path") or record.get("fileName") or "SKILL.md"))
                safe_records.append(
                    {
                        "id": str(record.get("id") or f"invalid-skill-{index}"),
                        "fileName": str(record.get("fileName") or path.name or "SKILL.md"),
                        "folder": str(record.get("folder") or path.parent.name or "未知目录"),
                        "error": error,
                        "fix": str(record.get("fix") or self.client_skill_fix_hint(error)),
                        "issues": [item for item in (record.get("issues") or []) if isinstance(item, dict)][:12],
                    }
                )
                continue
            error = str(record)
            safe_records.append(
                {
                    "id": f"invalid-skill-{index}",
                    "fileName": "SKILL.md",
                    "folder": "未知目录",
                    "error": error,
                    "fix": self.client_skill_fix_hint(error),
                    "issues": [],
                }
            )
        return safe_records

    def validate_client_skill_import(self, skill_file):
        """Fail closed for untrusted user skill packages before they enter the library."""
        skill_file = Path(skill_file)
        errors = []
        compatibility_warnings = []
        if not skill_file.exists():
            raise ClientSkillValidationError(["找不到 SKILL.md 文件"])
        if not skill_file.is_file():
            raise ClientSkillValidationError(["请选择能力包中的 SKILL.md 文件"])
        if skill_file.name != "SKILL.md":
            errors.append("文件名必须是 SKILL.md，请不要导入普通 Markdown 文档")

        raw = self.read_skill_text_for_validation(skill_file, errors, compatibility_warnings)
        try:
            frontmatter = self.extract_skill_frontmatter(raw) if raw else {}
        except ValueError as error:
            frontmatter = {}
            errors.append(str(error))
        if raw and not raw.startswith("---"):
            errors.append("SKILL.md 第一行必须是 ---")
        if raw and not frontmatter:
            errors.append("缺少完整 YAML frontmatter，至少需要 name 和 description")
        if frontmatter:
            self.validate_skill_frontmatter(frontmatter, errors, skill_file=skill_file)
            self.validate_skill_body(raw, errors)
            self.validate_skill_relative_references(skill_file.parent, raw, errors)
        package = self.inspect_skill_package_tree(skill_file.parent, errors)
        if compatibility_warnings:
            package["ignored_paths"] = [*package.get("ignored_paths", []), *compatibility_warnings]

        lowered_keys = {str(key or "").strip().lower() for key in frontmatter}
        control_fields = sorted(lowered_keys & CLIENT_SKILL_CONTROL_FIELDS)
        review = SkillReviewAgent().review(
            raw=raw,
            frontmatter=frontmatter,
            package_texts=package.get("package_texts", []),
            control_fields=control_fields,
            sanitized_files=package.get("sanitized_files", []),
            ignored_paths=package.get("ignored_paths", []),
        )
        for issue in review.get("errors") or []:
            detail = str(issue.get("detail") or issue.get("title") or "Skill 安全审查未通过").strip()
            if detail and detail not in errors:
                errors.append(detail)

        inferred_name = self.infer_skill_name_from_file(skill_file)
        name = str(frontmatter.get("name") or inferred_name).strip()
        version = str(frontmatter.get("version") or "").strip()
        copy_files = [str(value) for value in package.get("copy_files", [])]
        review.update(
            {
                "name": name,
                "version": version,
                "copyFiles": copy_files,
                "checksum": self.calculate_client_skill_checksum(skill_file.parent, copy_files, raw=raw),
            }
        )
        if errors:
            raise ClientSkillValidationError(errors, review=review)
        return review

    @staticmethod
    def read_skill_text_for_validation(skill_file, errors, warnings=None):
        try:
            data = Path(skill_file).read_bytes()
        except Exception as error:
            errors.append(f"无法读取 SKILL.md：{error}")
            return ""
        if data.startswith(b"\xef\xbb\xbf"):
            if isinstance(warnings, list):
                warnings.append("SKILL.md 的 UTF-8 BOM 已自动移除")
            data = data[3:]
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError as error:
            errors.append(f"SKILL.md 必须是 UTF-8 编码：{error}")
            return ""

    def validate_skill_frontmatter(self, frontmatter, errors, *, skill_file=None):
        name = str(frontmatter.get("name") or "").strip()
        inferred_name = self.infer_skill_name_from_file(skill_file) if skill_file else ""
        if not name:
            if not inferred_name:
                errors.append("frontmatter 缺少 name，且无法从文件夹名推断出有效 Skill 名称")
        elif not CLIENT_SKILL_NAME_PATTERN.fullmatch(name):
            errors.append("name 只能使用小写英文、数字和横杠，例如 software-delivery-helper")
        elif len(name) > 64:
            errors.append("name 不能超过 64 个字符")

        description = str(
            frontmatter.get("description")
            or frontmatter.get("description_zh")
            or frontmatter.get("zh_description")
            or ""
        ).strip()
        if not description:
            errors.append("frontmatter 缺少 description")
        elif len(description) < 20:
            errors.append("description 太短，必须写清楚什么时候触发这个 Skill")
        elif re.search(r"(待补充|todo|your description|这里写)", description, re.I):
            errors.append("description 仍是占位内容，请改成真实触发条件")

        for bool_key in (
            "auto_apply",
            "always_apply",
            "disable-model-invocation",
            "disable_model_invocation",
            "user-invocable",
            "user_invocable",
            "自动调用",
        ):
            if bool_key not in frontmatter:
                continue
            value = str(frontmatter.get(bool_key) or "").strip().lower()
            if value and value not in {"1", "0", "true", "false", "yes", "no", "y", "n", "on", "off", "enable", "enabled", "disable", "disabled", "是", "否", "开启", "关闭", "启用", "自动", "always"}:
                errors.append(f"{bool_key} 只能填写 true/false 或明确的是/否")

        triggers = self.parse_skill_triggers(frontmatter)
        if len(triggers) > 40:
            errors.append("triggers 过多，请保留最核心的 40 个以内")
        if any(len(item) > 80 for item in triggers):
            errors.append("单个 trigger 不能超过 80 个字符")
        raw_policy = self.raw_skill_invocation_policy(frontmatter)
        invocation_policy = self.normalize_skill_invocation_policy(raw_policy)
        if raw_policy and not invocation_policy:
            errors.append("invocation_policy 只支持 always、mode、keyword、semantic（也可填写全局自动、组件自动、关键词触发、智能判断）")
        modes = self.parse_skill_list(frontmatter.get("modes") or frontmatter.get("mode") or frontmatter.get("适用流程"))
        if invocation_policy == "mode" and not modes:
            errors.append("invocation_policy 设置为 mode（组件自动）时必须声明 modes，明确进入哪些组件后自动调用")
        if invocation_policy == "keyword" and not triggers:
            errors.append("invocation_policy 设置为 keyword（关键词触发）时必须声明 triggers 或兼容的关键词字段")

    @staticmethod
    def validate_skill_body(raw, errors):
        body = raw
        if raw.startswith("---"):
            end = raw.find("\n---", 3)
            if end >= 0:
                body = raw[end + 4 :]
        body = body.strip()
        if len(body) < 80:
            errors.append("正文太短，必须写出这个 Skill 的规则、流程或约束")
        if body and not re.search(r"(?m)^#\s+\S+", body):
            errors.append("正文至少需要一个一级标题，便于审查和展示")

    @staticmethod
    def validate_skill_prompt_safety(raw, errors):
        review = SkillReviewAgent().review(raw=raw, package_texts=(("SKILL.md", raw),))
        for issue in review.get("errors") or []:
            detail = str(issue.get("detail") or issue.get("title") or "Skill 安全审查未通过")
            if detail not in errors:
                errors.append(detail)

    @staticmethod
    def validate_skill_relative_references(root, raw, errors):
        root = Path(root)
        refs = set()
        for match in re.finditer(r"\]\(([^)]+)\)|`([^`]+)`", raw or ""):
            value = (match.group(1) or match.group(2) or "").strip().split("#", 1)[0]
            if not value or re.match(r"^[a-z]+://", value, re.I):
                continue
            normalized = value.replace("\\", "/")
            if normalized.startswith(("../", "/")):
                errors.append(f"引用路径不能跳出 Skill 目录：{value}")
                continue
            if normalized.startswith(("references/", "assets/", "agents/")):
                refs.add(normalized)
        for value in sorted(refs)[:40]:
            if not (root / value).exists():
                errors.append(f"引用的文件不存在：{value}")

    @staticmethod
    def inspect_skill_package_tree(root, errors):
        root = Path(root)
        if not root.is_dir():
            return {"copy_files": [], "package_texts": [], "sanitized_files": [], "ignored_paths": []}
        total_files = 0
        total_bytes = 0
        root_resolved = root.resolve()
        copy_files = []
        package_texts = []
        sanitized_files = []
        ignored_paths = []
        ignored_roots = set()
        for child in root.rglob("*"):
            try:
                relative = child.relative_to(root)
            except Exception:
                errors.append(f"路径不能跳出 Skill 目录：{child.name}")
                continue
            rel_parts = tuple(part.lower() for part in relative.parts)
            ignored_part = next((part for part in rel_parts if part in CLIENT_SKILL_IGNORED_DIRS), "")
            if ignored_part:
                ignored_root = rel_parts[: rel_parts.index(ignored_part) + 1]
                ignored_key = "/".join(ignored_root)
                if ignored_key not in ignored_roots:
                    ignored_roots.add(ignored_key)
                    ignored_paths.append(ignored_key)
                continue
            if child.is_symlink():
                errors.append(f"能力包不能包含符号链接：{relative}")
                continue
            try:
                resolved = child.resolve()
            except Exception:
                errors.append(f"无法解析路径：{child.name}")
                continue
            if root_resolved != resolved and root_resolved not in resolved.parents:
                errors.append(f"路径不能跳出 Skill 目录：{child.name}")
                continue
            if child.is_dir():
                continue
            if not child.is_file():
                errors.append(f"能力包只能包含普通文件：{child.name}")
                continue
            total_files += 1
            suffix = child.suffix.lower()
            rel_text = str(relative).replace("\\", "/")
            if suffix in CLIENT_SKILL_BLOCKED_SUFFIXES:
                errors.append(f"用户导入 Skill 不能携带可执行或脚本文件：{rel_text}")
            elif suffix in CLIENT_SKILL_SCRIPT_SUFFIXES or "scripts" in rel_parts:
                sanitized_files.append(rel_text)
            elif suffix not in CLIENT_SKILL_STATIC_SUFFIXES:
                errors.append(f"能力包文件类型不支持：{rel_text}")
            try:
                size = child.stat().st_size
            except Exception as error:
                errors.append(f"无法读取文件大小：{child.name}（{error}）")
                continue
            total_bytes += size
            if size > CLIENT_SKILL_MAX_FILE_BYTES:
                errors.append(f"单个文件过大：{child.relative_to(root)} 超过 2MB")
            if total_files > CLIENT_SKILL_MAX_FILES:
                errors.append(f"能力包文件过多，最多 {CLIENT_SKILL_MAX_FILES} 个文件")
                break
            if total_bytes > CLIENT_SKILL_MAX_TOTAL_BYTES:
                errors.append("能力包总大小超过 10MB，请只保留规则和必要参考资料")
                break
            if suffix in CLIENT_SKILL_TEXT_SUFFIXES and size <= CLIENT_SKILL_MAX_FILE_BYTES:
                try:
                    package_texts.append((rel_text, child.read_text(encoding="utf-8")))
                except UnicodeDecodeError:
                    errors.append(f"文本资料必须是 UTF-8 编码：{rel_text}")
                except Exception as error:
                    errors.append(f"无法读取文本资料：{rel_text}（{error}）")
            if (
                suffix not in CLIENT_SKILL_BLOCKED_SUFFIXES
                and rel_text not in sanitized_files
                and suffix in CLIENT_SKILL_STATIC_SUFFIXES
            ):
                copy_files.append(rel_text)
        if "SKILL.md" not in copy_files and (root / "SKILL.md").exists():
            copy_files.insert(0, "SKILL.md")
        return {
            "copy_files": sorted(set(copy_files), key=lambda value: (value.lower() != "skill.md", value.lower())),
            "package_texts": package_texts,
            "sanitized_files": sorted(set(sanitized_files)),
            "ignored_paths": sorted(set(ignored_paths)),
        }

    @staticmethod
    def validate_skill_package_tree(root, errors):
        return SkillManagerScanMixin.inspect_skill_package_tree(root, errors)

    @staticmethod
    def calculate_client_skill_checksum(root, copy_files, *, raw=""):
        root = Path(root)
        digest = hashlib.sha256()
        for relative in sorted({str(value) for value in copy_files}, key=str.lower):
            digest.update(relative.replace("\\", "/").encode("utf-8"))
            path = root / relative
            if relative.lower() == "skill.md" and raw:
                data = str(raw).encode("utf-8")
            else:
                try:
                    data = path.read_bytes()
                except Exception:
                    data = b""
            digest.update(len(data).to_bytes(8, "big"))
            digest.update(data)
        return digest.hexdigest()

    def parse_client_skill(self, folder, source):
        folder = Path(folder)
        skill_file = folder / "SKILL.md"
        raw = skill_file.read_text(encoding="utf-8", errors="replace")
        return self.parse_client_skill_text(raw, folder, source, skill_file, protected=False)

    def parse_client_skill_file(self, skill_file, source):
        skill_file = Path(skill_file)
        raw = skill_file.read_text(encoding="utf-8", errors="replace")
        folder = skill_file.parent if skill_file.name == "SKILL.md" else skill_file
        return self.parse_client_skill_text(raw, folder, source, skill_file, protected=False)

    def parse_protected_client_skill(self, entry, bundle_path):
        folder_name = str(entry.get("folder") or entry.get("name") or "protected-skill").strip() or "protected-skill"
        folder = self.get_builtin_skill_dir() / folder_name
        skill_file = folder / "SKILL.md"
        raw = str(entry.get("skill_md") or "")
        files = entry.get("files") if isinstance(entry.get("files"), dict) else {}
        return self.parse_client_skill_text(
            raw,
            folder,
            "内置",
            skill_file,
            protected=True,
            skill_files={str(path): str(text) for path, text in files.items()},
        )

    def parse_client_skill_text(self, raw, folder, source, skill_file, protected=False, skill_files=None):
        folder = Path(folder)
        skill_file = Path(skill_file)
        frontmatter = self.extract_skill_frontmatter(raw)
        fallback_name = folder.stem if folder.is_file() and folder.suffix.lower() == ".md" else folder.name
        name = str(frontmatter.get("name") or fallback_name).strip() or fallback_name
        description = str(
            frontmatter.get("description_zh")
            or frontmatter.get("zh_description")
            or frontmatter.get("description")
            or ""
        ).strip()
        display_name = str(frontmatter.get("display_name") or "").strip()
        if not display_name and not protected:
            display_name = self.read_skill_display_name(folder)
        display_name = display_name or name
        auto_apply = self.parse_skill_bool(
            frontmatter.get("auto_apply")
            or frontmatter.get("always_apply")
            or frontmatter.get("自动调用")
        )
        disable_model_invocation = self.parse_skill_bool(
            frontmatter.get("disable-model-invocation")
            or frontmatter.get("disable_model_invocation")
            or frontmatter.get("禁止自动调用")
        )
        user_invocable_value = None
        for key in ("user-invocable", "user_invocable", "用户可调用"):
            if key in frontmatter:
                user_invocable_value = frontmatter.get(key)
                break
        user_invocable = True if user_invocable_value is None else self.parse_skill_bool(user_invocable_value)
        triggers = self.parse_skill_triggers(frontmatter)
        modes = self.parse_skill_list(frontmatter.get("modes") or frontmatter.get("mode") or frontmatter.get("适用流程"))
        invocation_policy = self.parse_skill_invocation_policy(
            frontmatter,
            auto_apply=auto_apply,
            triggers=triggers,
            modes=modes,
        )
        skill_type = str(frontmatter.get("skill_type") or frontmatter.get("type") or "").strip()
        record = self.get_skill_library_record(name) if source == "用户" else {}
        cached_reviews = getattr(self, "_validated_skill_reviews", {}) or {}
        cached_review = dict(cached_reviews.get(str(skill_file.resolve()).lower()) or {}) if source == "用户" else {}
        review_status = str(record.get("reviewStatus") or cached_review.get("status") or "passed")
        review_score = int(record.get("reviewScore", cached_review.get("score", 100)) or 0)
        review_summary = str(record.get("reviewSummary") or cached_review.get("summary") or "")
        raw_warnings = record.get("reviewWarnings") or cached_review.get("warnings") or []
        review_warnings = []
        for warning in raw_warnings:
            if isinstance(warning, dict):
                text = str(warning.get("title") or warning.get("detail") or "").strip()
            else:
                text = str(warning or "").strip()
            if text and text not in review_warnings:
                review_warnings.append(text)
        domains = self.parse_skill_list(
            record.get("domains")
            or cached_review.get("domains")
            or CLIENT_SKILL_BUILTIN_DOMAINS.get(name.lower(), ())
        )
        safe_mode = bool(record.get("safeMode", cached_review.get("safeMode", False)))
        requires_manual_review = bool(
            record.get("requiresManualReview", cached_review.get("requiresManualReview", False))
        )
        enabled = bool(record.get("enabled", not requires_manual_review)) if source == "用户" else True
        version = str(record.get("version") or frontmatter.get("version") or "").strip()
        backend_hidden = self.is_backend_hidden_skill_name(name)
        read_only = bool(protected) or source == "内置" or backend_hidden
        if protected and description:
            status = "已加密"
        elif read_only and description:
            status = "只读"
        elif not description:
            status = "缺少说明"
        elif not enabled:
            status = "已停用"
        elif safe_mode:
            status = "安全模式"
        else:
            status = "可用"
        return ClientSkill(
            name=name,
            display_name=display_name,
            description=description,
            source=source,
            status=status,
            path=folder,
            skill_file=skill_file,
            skill_text=raw if protected else "",
            skill_files=dict(skill_files or {}) if protected else {},
            protected=protected,
            auto_apply=auto_apply,
            invocation_policy=invocation_policy,
            triggers=tuple(triggers),
            modes=tuple(modes),
            skill_type=skill_type,
            read_only=read_only,
            backend_hidden=backend_hidden,
            model_invocation_enabled=not disable_model_invocation and enabled and not requires_manual_review,
            user_invocable=user_invocable,
            enabled=enabled,
            review_status=review_status,
            review_score=review_score,
            review_summary=review_summary,
            review_warnings=tuple(review_warnings),
            version=version,
            installed_at=str(record.get("installedAt") or ""),
            updated_at=str(record.get("updatedAt") or ""),
            checksum=str(record.get("checksum") or cached_review.get("checksum") or ""),
            domains=tuple(domains),
            safe_mode=safe_mode,
            requires_manual_review=requires_manual_review,
            last_dispatch_status=str(record.get("lastDispatchStatus") or ""),
            last_dispatch_at=str(record.get("lastDispatchAt") or ""),
            last_invoked_at=str(record.get("lastInvokedAt") or ""),
            last_dispatch_reason=str(record.get("lastDispatchReason") or ""),
            last_matched_triggers=tuple(self.parse_skill_list(record.get("lastMatchedTriggers") or ())),
        )

    def read_client_skill_text(self, item):
        if getattr(item, "protected", False):
            return str(getattr(item, "skill_text", "") or "")
        return Path(item.skill_file).read_text(encoding="utf-8", errors="replace")

    @staticmethod
    def is_skill_markdown_file(path):
        path = Path(path)
        return path.is_file() and path.suffix.lower() == ".md"

    @staticmethod
    def extract_skill_frontmatter(raw):
        if not raw.startswith("---"):
            return {}
        match = re.match(r"^---[ \t]*\r?\n([\s\S]*?)\r?\n---[ \t]*(?:\r?\n|$)", raw)
        if not match:
            return {}
        block = match.group(1)
        try:
            data = yaml.load(block, Loader=_UniqueKeySafeLoader)
        except yaml.YAMLError as error:
            error_text = str(error)
            detail = "存在重复字段，请每个字段只写一次" if "duplicate key" in error_text else error_text.splitlines()[0]
            raise ValueError(f"YAML frontmatter 格式有误：{detail}") from error
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError("YAML frontmatter 必须是键值对象")
        return {str(key): value for key, value in data.items()}

    @staticmethod
    def infer_skill_name_from_file(skill_file):
        if not skill_file:
            return ""
        parent_name = Path(skill_file).parent.name.strip().lower()
        if CLIENT_SKILL_NAME_PATTERN.fullmatch(parent_name) and len(parent_name) <= 64:
            return parent_name
        return ""

    @staticmethod
    def parse_skill_bool(value):
        text = str(value or "").strip().lower()
        return text in {"1", "true", "yes", "y", "on", "enable", "enabled", "是", "开启", "启用", "自动", "always"}

    @staticmethod
    def parse_skill_list(value):
        if value is None:
            return []
        if isinstance(value, (list, tuple, set)):
            raw_items = value
        else:
            text = str(value or "").strip()
            if not text:
                return []
            text = re.sub(r"^\[|\]$", "", text)
            raw_items = re.split(r"[,，、;\n|]+", text)
        items = []
        for item in raw_items:
            item = str(item or "").strip().strip("\"'")
            if item and item not in items:
                items.append(item)
        return items

    @classmethod
    def parse_skill_triggers(cls, frontmatter):
        """Read common trigger/keyword aliases used by third-party Skill packages."""
        source = frontmatter if isinstance(frontmatter, dict) else {}
        aliases = (
            "triggers",
            "trigger",
            "trigger_keywords",
            "trigger-keywords",
            "keywords",
            "keyword",
            "use_when",
            "when_to_use",
            "触发词",
            "触发关键词",
            "关键词",
            "启动词",
            "起始词",
        )
        triggers = []
        for key in aliases:
            for item in cls.parse_skill_list(source.get(key)):
                if item not in triggers:
                    triggers.append(item)
        return triggers

    @staticmethod
    def raw_skill_invocation_policy(frontmatter):
        source = frontmatter if isinstance(frontmatter, dict) else {}
        for key in (
            "invocation_policy",
            "invocation-policy",
            "activation_policy",
            "activation-policy",
            "activation",
            "dispatch_policy",
            "调用策略",
            "触发策略",
        ):
            if key in source and str(source.get(key) or "").strip():
                return str(source.get(key) or "").strip()
        return ""

    @staticmethod
    def normalize_skill_invocation_policy(value):
        text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "always": "always",
            "global": "always",
            "global_auto": "always",
            "auto": "always",
            "全局自动": "always",
            "始终自动": "always",
            "自动调用": "always",
            "mode": "mode",
            "component": "mode",
            "component_auto": "mode",
            "mode_auto": "mode",
            "组件自动": "mode",
            "流程自动": "mode",
            "按组件自动": "mode",
            "keyword": "keyword",
            "trigger": "keyword",
            "keyword_only": "keyword",
            "trigger_required": "keyword",
            "关键词": "keyword",
            "关键词触发": "keyword",
            "命中触发": "keyword",
            "semantic": "semantic",
            "agent": "semantic",
            "smart": "semantic",
            "智能判断": "semantic",
            "语义判断": "semantic",
        }
        return aliases.get(text, "")

    @classmethod
    def parse_skill_invocation_policy(cls, frontmatter, *, auto_apply=False, triggers=(), modes=()):
        explicit = cls.normalize_skill_invocation_policy(cls.raw_skill_invocation_policy(frontmatter))
        if explicit:
            return explicit
        if bool(auto_apply):
            return "mode" if modes else "always"
        if triggers:
            return "keyword"
        if modes:
            return "mode"
        return "semantic"

    @staticmethod
    def read_skill_display_name(folder):
        yaml_path = Path(folder) / "agents" / "openai.yaml"
        if not yaml_path.exists():
            return ""
        try:
            payload = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        except Exception:
            return ""
        interface = payload.get("interface") if isinstance(payload, dict) else {}
        return str((interface or {}).get("display_name") or "").strip()

    @staticmethod
    def safe_skill_folder_name(name):
        text = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff_-]+", "-", str(name or "").strip()).strip("-")
        return text or "custom-skill"

    def set_skill_manager_status(self, text, color=None):
        self.skill_manager_status_text = str(text or "").strip()
        self.skill_manager_status_color = color or self.colors["muted"]
        if hasattr(self, "skill_manager_status_label") and self.skill_manager_status_label.winfo_exists():
            self.skill_manager_status_label.configure(text=self.skill_manager_status_text, fg=self.skill_manager_status_color)

    @staticmethod
    def is_backend_hidden_skill_name(name):
        return str(name or "").strip().lower() in CLIENT_SKILL_BACKEND_HIDDEN_NAMES

    @classmethod
    def is_backend_hidden_client_skill(cls, item):
        name = str(getattr(item, "name", "") or "").strip().lower()
        return cls.is_backend_hidden_skill_name(name)

    @classmethod
    def is_read_only_client_skill(cls, item):
        return (
            bool(getattr(item, "read_only", False))
            or str(getattr(item, "source", "") or "") == "内置"
            or bool(getattr(item, "protected", False))
            or cls.is_backend_hidden_client_skill(item)
        )

    @classmethod
    def should_hide_client_skill(cls, item):
        return cls.is_backend_hidden_client_skill(item)

# -*- coding: utf-8 -*-
"""Headless bridge for the legacy client Skill manager."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

from shuying_app.app.app_config_paths import (
    BASE_DIR,
    SKILL_MANAGER_BUILTIN_DIR,
    SKILL_MANAGER_PROTECTED_BUNDLE,
    SKILL_MANAGER_USER_DIR,
)
from shuying_app.features.skill_manager.logic import (
    SkillManagerLogicMixin,
    configure_skill_manager_logic_dependencies,
)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


configure_skill_manager_logic_dependencies(
    BASE_DIR=BASE_DIR,
    SKILL_MANAGER_BUILTIN_DIR=SKILL_MANAGER_BUILTIN_DIR,
    SKILL_MANAGER_PROTECTED_BUNDLE=SKILL_MANAGER_PROTECTED_BUNDLE,
    SKILL_MANAGER_USER_DIR=SKILL_MANAGER_USER_DIR,
)

FRIENDLY_TITLES = {
    "design-visual-frontend": "界面设计与前端打磨",
    "full-sensing-accelerator": "长视频全感知加速",
    "humanizer": "真人感文案润色",
    "notion-knowledge-capture": "知识库沉淀",
    "shuying-ip-writer": "述影文案生成中枢",
    "shuying-ui-redesign": "述影界面优化",
    "ui-craft": "界面质感规则",
    "ui-icon-polish": "图标与控件打磨",
    "ui-polish": "界面细节打磨",
}

FRIENDLY_DESCRIPTIONS = {
    "design-visual-frontend": "用于生成、重做或审查客户端界面，让页面布局、层级、响应式和交互状态更像成熟软件。",
    "full-sensing-accelerator": "用于优化长视频内容识别流程，在保留画面、字幕和音频证据质量的前提下提升识别效率。",
    "humanizer": "用于把 AI 味较重的文案改得更像真人表达，适合口播稿、解说稿和交付前润色。",
    "notion-knowledge-capture": "用于把对话、会议纪要和决策整理成知识库页面，方便后续查找和复用。",
    "shuying-ip-writer": "用于视频识别文案、听译解说、爆款洗稿、精选作品和日常口播的产品级文案生成。",
    "shuying-ui-redesign": "用于处理述影客户端界面优化需求，例如工作台、文案生成、视频预览、字幕和导出流程。",
    "ui-craft": "用于约束界面设计质量，检查布局、颜色、字体、动效和可用性，避免页面看起来模板化。",
    "ui-icon-polish": "用于统一按钮、图标和控件状态，避免临时拼出来的图标或不一致的操作按钮。",
    "ui-polish": "用于最终检查页面层级、间距、对齐、文案和响应式表现，让界面更清楚、更耐用。",
}

ASSET_LABELS = {
    "references": "参考资料",
    "scripts": "运行脚本",
    "assets": "素材文件",
}

STATUS_LABELS = {
    "已加密": "可直接使用",
    "只读": "只读保护",
    "可用": "可用",
    "安全模式": "安全模式",
    "已停用": "已停用",
    "缺少说明": "待补充说明",
}

INVOCATION_POLICY_LABELS = {
    "always": "全局自动",
    "mode": "组件自动",
    "keyword": "关键词触发",
    "semantic": "智能判断",
}

MODE_LABELS = {
    "video_copywriting": "视频文案",
    "selected": "精选作品",
    "merge": "二合一",
    "wash": "爆款洗稿",
}


class HeadlessSkillManager(SkillManagerLogicMixin):
    def __init__(self):
        self.colors = {
            "muted": "#94a3b8",
            "green": "#17b86a",
            "orange": "#f59e0b",
        }
        self.backend_logs: list[dict[str, str]] = []

    def append_backend_log(self, message, level="INFO"):
        self.backend_logs.append({"level": str(level or "INFO"), "message": str(message or "")})

    def refresh_skill_manager_page(self):
        return self.scan_client_skills()


def has_cjk_text(value) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", str(value or "")))


def skill_key(item) -> str:
    return str(getattr(item, "name", "") or "").strip().lower()


def friendly_title(item) -> str:
    key = skill_key(item)
    if key in FRIENDLY_TITLES:
        return FRIENDLY_TITLES[key]
    display_name = str(getattr(item, "display_name", "") or "").strip()
    if display_name and has_cjk_text(display_name):
        return display_name
    if str(getattr(item, "source", "") or "") == "用户":
        return f"用户导入能力：{display_name or getattr(item, 'name', '') or '未命名'}"
    return "内置辅助能力"


def friendly_description(item) -> str:
    key = skill_key(item)
    if key in FRIENDLY_DESCRIPTIONS:
        return FRIENDLY_DESCRIPTIONS[key]
    description = str(getattr(item, "description", "") or "").strip()
    if description and has_cjk_text(description):
        return description
    if str(getattr(item, "source", "") or "") == "用户":
        return "这是用户导入的扩展能力。建议在 SKILL.md 里补充中文 description_zh，方便团队成员理解用途。"
    return "这是随软件内置的辅助能力，系统会根据当前任务自动判断是否需要使用。"


def source_note(item) -> str:
    if getattr(item, "protected", False):
        return "随软件提供，客户无需导入或配置；安装位置已隐藏。"
    if str(getattr(item, "source", "") or "") == "内置":
        return "软件内置能力，只读保护，客户只需要知道它能做什么。"
    return "用户导入的能力，可通过右上角“导入目录”管理文件。"


def source_label(source) -> str:
    text = str(source or "").strip()
    if text == "内置":
        return "系统内置"
    if text == "用户":
        return "用户导入"
    return text or "本机能力"


def status_label(status) -> str:
    text = str(status or "").strip()
    return STATUS_LABELS.get(text, text or "可用")


def invocation_policy(item) -> str:
    key = skill_key(item)
    if key in {"shuying-ip-writer", "koubo-human-voice"}:
        return "always"
    if key in {"humanizer", "writing-review"}:
        return "mode"
    explicit = str(getattr(item, "invocation_policy", "") or "").strip().lower()
    if explicit in INVOCATION_POLICY_LABELS:
        return explicit
    modes = [str(value).strip() for value in (getattr(item, "modes", ()) or ()) if str(value).strip()]
    triggers = [str(value).strip() for value in (getattr(item, "triggers", ()) or ()) if str(value).strip()]
    if getattr(item, "auto_apply", False):
        return "mode" if modes else "always"
    if triggers:
        return "keyword"
    if modes:
        return "mode"
    return "semantic"


def friendly_modes(item) -> list[str]:
    modes = [str(value).strip() for value in (getattr(item, "modes", ()) or ()) if str(value).strip()]
    if not modes and skill_key(item) in {"humanizer", "writing-review"}:
        modes = ["selected", "merge", "wash"]
    return [MODE_LABELS.get(mode.lower(), mode) for mode in modes]


def asset_summary(item) -> str:
    if getattr(item, "protected", False):
        return "系统内置 · 不需要导入"
    if item.source == "内置":
        return "系统内置 · 不需要导入"
    if getattr(item, "backend_hidden", False) or getattr(item, "read_only", False):
        return "只读保护"

    root = Path(item.path)
    if root.is_file():
        root = root.parent
    parts = []
    for name in ("references", "scripts", "assets"):
        directory = root / name
        if directory.is_dir():
            count = sum(1 for child in directory.rglob("*") if child.is_file())
            parts.append(f"{ASSET_LABELS[name]} {count} 个")
    return " · ".join(parts) if parts else "无附加资源"


def dispatch_reason(item) -> str:
    key = skill_key(item)
    if getattr(item, "backend_hidden", False):
        return "系统后台使用，客户不需要手动选择。"
    if getattr(item, "model_invocation_enabled", True) is False:
        return "这个能力已禁止自动匹配，只在审查列表中展示，不会自动进入生成调度。"
    policy = invocation_policy(item)
    triggers = [str(value) for value in (getattr(item, "triggers", ()) or ()) if str(value).strip()]
    modes = friendly_modes(item)
    if policy == "always":
        return "进入文案生成任务会自动调用，不需要用户输入提示词。"
    if policy == "mode":
        scope = "、".join(modes[:4]) if modes else "绑定组件"
        return f"进入{scope}组件会自动调用，不需要用户输入提示词；关键词只用于说明能力，不是调用门槛。"
    if policy == "keyword":
        return "只有任务内容命中关键词或用户明确点名这个 Skill 时才调用：" + "、".join(triggers[:8])
    return "由 Skill 调度 Agent 根据当前任务语义判断是否调用，不要求固定关键词。"


def item_to_dict(item) -> dict:
    backend_hidden = bool(getattr(item, "backend_hidden", False))
    read_only = bool(getattr(item, "read_only", False)) or item.source == "内置" or bool(getattr(item, "protected", False)) or backend_hidden
    tags = [source_label(item.source), status_label(item.status)]
    if read_only and "只读保护" not in tags:
        tags.append("只读保护")
    if backend_hidden:
        tags.append("后台使用")
    policy = invocation_policy(item)
    tags.append(INVOCATION_POLICY_LABELS[policy])
    if getattr(item, "model_invocation_enabled", True) is False:
        tags.append("禁止自动匹配")
    if getattr(item, "user_invocable", True) is False:
        tags.append("隐藏入口")
    if getattr(item, "safe_mode", False):
        tags.append("安全模式")
    if getattr(item, "enabled", True) is False:
        tags.append("已停用")
    for mode in getattr(item, "modes", ()) or ():
        if mode and len(tags) < 4:
            tags.append(str(mode))
    name = str(item.name or "")
    item_id = f"{source_label(item.source)}:{name or Path(item.path).name}"
    return {
        "id": item_id,
        "title": friendly_title(item),
        "slug": name,
        "tags": tags[:6],
        "asset": asset_summary(item),
        "desc": friendly_description(item),
        "reason": dispatch_reason(item),
        "path": "",
        "skillFile": "",
        "sourceNote": source_note(item),
        "source": item.source,
        "status": item.status,
        "protected": bool(getattr(item, "protected", False)),
        "modelInvocationEnabled": bool(getattr(item, "model_invocation_enabled", True)),
        "userInvocable": bool(getattr(item, "user_invocable", True)),
        "readOnly": read_only,
        "backendHidden": backend_hidden,
        "backendPathHidden": True,
        "active": bool(getattr(item, "model_invocation_enabled", True)) and bool(getattr(item, "enabled", True)),
        "enabled": bool(getattr(item, "enabled", True)),
        "reviewStatus": str(getattr(item, "review_status", "passed") or "passed"),
        "reviewScore": int(getattr(item, "review_score", 100) or 0),
        "reviewSummary": str(getattr(item, "review_summary", "") or ""),
        "reviewWarnings": list(getattr(item, "review_warnings", ()) or ()),
        "version": str(getattr(item, "version", "") or ""),
        "installedAt": str(getattr(item, "installed_at", "") or ""),
        "updatedAt": str(getattr(item, "updated_at", "") or ""),
        "checksum": str(getattr(item, "checksum", "") or "")[:12],
        "domains": list(getattr(item, "domains", ()) or ()),
        "safeMode": bool(getattr(item, "safe_mode", False)),
        "requiresManualReview": bool(getattr(item, "requires_manual_review", False)),
        "invocationPolicy": policy,
        "triggers": list(getattr(item, "triggers", ()) or ()),
        "modes": list(getattr(item, "modes", ()) or ()),
        "lastDispatchStatus": str(getattr(item, "last_dispatch_status", "") or ""),
        "lastDispatchAt": str(getattr(item, "last_dispatch_at", "") or ""),
        "lastInvokedAt": str(getattr(item, "last_invoked_at", "") or ""),
        "lastDispatchReason": str(getattr(item, "last_dispatch_reason", "") or ""),
        "lastMatchedTriggers": list(getattr(item, "last_matched_triggers", ()) or ()),
    }


def scan_payload(manager: HeadlessSkillManager) -> dict:
    items = manager.scan_client_skills()
    visible_items = [item for item in items if not bool(getattr(item, "backend_hidden", False))]
    builtin_count = sum(1 for item in visible_items if item.source == "内置")
    user_count = sum(1 for item in visible_items if item.source == "用户")
    invalid_skills = manager.get_invalid_client_skill_records()
    status = (
        f"{len(visible_items)} 个能力可用，{len(invalid_skills)} 个坏包已拦截"
        if invalid_skills
        else f"{len(visible_items)} 个能力可用，安全审查 Agent 已启用"
    )
    return {
        "ok": True,
        "stats": [
            {"label": "全部能力", "value": str(len(visible_items))},
            {"label": "系统内置", "value": str(builtin_count)},
            {"label": "用户导入", "value": str(user_count)},
            {"label": "已拦截", "value": str(len(invalid_skills))},
        ],
        "status": status,
        "statusColor": manager.skill_manager_status_color,
        "builtinDirectory": "",
        "userDirectory": "",
        "protectedBundle": "",
        "skills": [item_to_dict(item) for item in visible_items],
        "invalidSkills": invalid_skills,
        "logs": manager.backend_logs,
        "agents": {
            "review": {"name": "Skill 安全审查 Agent", "status": "enabled"},
            "dispatch": {"name": "Skill 调度 Agent", "status": "enabled"},
        },
    }


def import_skill_path(manager: HeadlessSkillManager, source_value: str, overwrite: bool = False) -> dict:
    result = manager.import_client_skill_path(source_value, overwrite=overwrite)
    result.pop("target", None)
    result["scan"] = scan_payload(manager)
    return result


def open_user_directory(manager: HeadlessSkillManager) -> dict:
    manager.ensure_skill_dirs()
    directory = manager.get_user_skill_dir()
    if os.name == "nt":
        os.startfile(directory)  # noqa: S606
    else:
        manager.open_client_skill_path(directory)
    return {"ok": True, "directory": str(directory)}


def emit(payload: dict) -> int:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("scan", "import", "open-dir"))
    parser.add_argument("path", nargs="?")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    manager = HeadlessSkillManager()

    try:
        if args.command == "scan":
            return emit(scan_payload(manager))
        if args.command == "import":
            if not args.path:
                raise ValueError("需要提供要导入的 Skill 路径。")
            return emit(import_skill_path(manager, args.path, overwrite=args.overwrite))
        if args.command == "open-dir":
            return emit(open_user_directory(manager))
    except Exception as error:
        payload = {"ok": False, "message": str(error)}
        serializer = getattr(error, "to_dict", None)
        if callable(serializer):
            payload["blocked"] = True
            payload["review"] = serializer()
        elif isinstance(error, FileExistsError):
            payload["conflict"] = True
            review = getattr(error, "review", None)
            if isinstance(review, dict):
                payload["review"] = review
            payload["name"] = str(getattr(error, "skill_name", "") or "")
        return emit(payload)
    return emit({"ok": False, "message": "未知命令。"})


if __name__ == "__main__":
    raise SystemExit(main())

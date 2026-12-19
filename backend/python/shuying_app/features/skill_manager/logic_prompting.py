# -*- coding: utf-8 -*-
"""Global writing skill prompt assembly."""

from __future__ import annotations

import os
import re
from pathlib import Path

from shuying_app.agent_runtime.skill_dispatch_budget import plan_skill_dispatch_output_budget

GLOBAL_WRITING_SKILL_MAX_CHARS = 9600
GLOBAL_WRITING_SKILL_KEYWORDS = (
    "电影",
    "影视",
    "解说",
    "文案",
    "写作",
    "口播",
    "剧情",
    "洗稿",
    "精选",
    "短视频",
    "漫剧",
    "漫画短剧",
    "ai漫剧",
    "ai 漫剧",
    "ai视频",
    "ai 视频",
    "数字人",
    "去ai",
    "ai味",
    "ai 味",
    "copywriting",
    "commentary",
    "writing",
    "rewrite",
    "humanizer",
    "script",
)
GLOBAL_WRITING_SKILL_EXCLUDED_NAMES = {
    "design-visual-frontend",
    "full-sensing-accelerator",
    "notion-knowledge-capture",
    "shuying-ui-redesign",
    "ui-craft",
    "ui-icon-polish",
    "ui-polish",
}
VIDEO_COPYWRITING_FIRST_PASS_SKILL_EXCLUDED_NAMES = {
    "writing-review",
    "humanizer",
    "auto-learning-memory",
}
GLOBAL_WRITING_SKILL_PRIORITY = {
    "shuying-ip-writer": 0,
    "koubo-human-voice": 5,
    "writing-review": 10,
    "humanizer": 20,
    "auto-learning-memory": 30,
}

class SkillManagerPromptingMixin:
    def get_global_writing_skill_items(self, mode="video_copywriting"):
        """Return installed writing-related skills that should affect AI copywriting prompts."""
        self.ensure_skill_dirs()
        cache_key = str(mode or "video_copywriting")
        cache = getattr(self, "_global_writing_skill_items_cache", None)
        if isinstance(cache, dict) and cache_key in cache:
            return list(cache.get(cache_key) or [])
        items = []
        seen = set()
        skill_infos = list(getattr(self, "skill_manager_items", None) or [])
        if not skill_infos:
            skill_infos = list(self.iter_client_skill_infos())
        for info in skill_infos:
            if hasattr(self, "should_hide_client_skill") and self.should_hide_client_skill(info):
                continue
            if getattr(info, "enabled", True) is False:
                continue
            if getattr(info, "model_invocation_enabled", True) is False:
                continue
            key = info.name.lower() if info.protected else str(info.skill_file.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            raw = self.read_client_skill_text(info)
            if self.is_global_writing_skill_relevant(info, raw, mode=mode):
                items.append((info, raw))
        items.sort(key=lambda pair: (GLOBAL_WRITING_SKILL_PRIORITY.get(pair[0].name.lower(), 100), pair[0].name.lower()))
        if not isinstance(cache, dict):
            cache = {}
            self._global_writing_skill_items_cache = cache
        cache[cache_key] = tuple(items)
        return items
    def is_global_writing_skill_relevant(self, item, raw, mode="video_copywriting"):
        name = str(getattr(item, "name", "") or "").strip().lower()
        if name in GLOBAL_WRITING_SKILL_EXCLUDED_NAMES:
            return False
        invocation_policy = str(getattr(item, "invocation_policy", "") or "").strip().lower()
        metadata_text = "\n".join(
            (
                name,
                str(getattr(item, "display_name", "") or ""),
                str(getattr(item, "description", "") or ""),
                " ".join(str(value) for value in (getattr(item, "triggers", ()) or ())),
                " ".join(str(value) for value in (getattr(item, "modes", ()) or ())),
                str(getattr(item, "skill_type", "") or ""),
                " ".join(str(value) for value in (getattr(item, "domains", ()) or ())),
            )
        ).lower()
        explicit_modes = {str(value or "").strip().lower() for value in (getattr(item, "modes", ()) or ()) if str(value or "").strip()}
        if explicit_modes:
            mode_aliases = {
                "video_copywriting": {"video_copywriting", "video", "copywriting", "script", "视频文案", "视频识别", "文案", "解说"},
                "selected": {"selected", "rewrite", "精选", "精选作品", "精选改写"},
                "merge": {"merge", "two_in_one", "二合一", "主稿整合", "文案整合"},
                "wash": {"wash", "rewrite", "爆款", "洗稿", "爆款洗稿"},
            }.get(str(mode or ""), {str(mode or "").lower()})
            if explicit_modes & mode_aliases:
                return True
            return False
        if invocation_policy == "always":
            return True
        if invocation_policy == "mode":
            return False
        if name in {"shuying-ip-writer", "koubo-human-voice", "humanizer", "writing-review", "auto-learning-memory"}:
            return True
        if str(getattr(item, "source", "") or "").strip() == "用户" and getattr(item, "triggers", None):
            # User-declared trigger keywords are an explicit routing contract. Keep the
            # Skill in the candidate pool; AgentSkillRouter enforces the keyword gate.
            return True
        if getattr(item, "triggers", None) and any(keyword in metadata_text for keyword in GLOBAL_WRITING_SKILL_KEYWORDS):
            return True
        skill_type = str(getattr(item, "skill_type", "") or "").strip().lower()
        if skill_type in {"writing", "copywriting", "rewrite", "humanizer", "review", "文案", "写作", "改写", "审查"}:
            return True
        if getattr(item, "auto_apply", False):
            return True
        return any(keyword in metadata_text for keyword in GLOBAL_WRITING_SKILL_KEYWORDS)
    @staticmethod
    def strip_skill_frontmatter(raw):
        raw = str(raw or "").strip()
        if raw.startswith("---"):
            end = raw.find("\n---", 3)
            if end >= 0:
                raw = raw[end + 4 :]
        return raw.strip()
    @staticmethod
    def compact_skill_text(text, limit=1600):
        text = re.sub(r"\r\n?", "\n", str(text or ""))
        text = re.sub(r"\n{3,}", "\n\n", text)
        text = re.sub(r"[ \t]{2,}", " ", text)
        text = text.strip()
        if len(text) <= limit:
            return text
        head = text[: int(limit * 0.72)].rstrip()
        tail = text[-int(limit * 0.20) :].lstrip()
        return f"{head}\n\n...（中间规则已压缩，仍按 Skill 原则执行）...\n\n{tail}"[:limit]
    @staticmethod
    def extract_markdown_section(text, heading):
        pattern = rf"(?ms)^##\s+{re.escape(heading)}\s*\n(.*?)(?=^##\s+|\Z)"
        match = re.search(pattern, str(text or ""))
        return match.group(0).strip() if match else ""

    @staticmethod
    def remove_conflicting_skill_density_rules(text, replacement):
        value = str(text or "")
        value = re.sub(
            r"(?ms)^使用密度：\s*\n(?:^\s*-\s.*\n?)+",
            str(replacement or "").rstrip() + "\n",
            value,
        )
        value = re.sub(
            r"(?m)^\s*-\s*(?:\d+|[一二两三四五六七八九十百千万]+)\s*分钟口播，.*?(?:固定词|风格词).*$",
            "",
            value,
        )
        value = re.sub(
            r"(?m)^\s*-\s*每\s*(?:\d+|[一二两三四五六七八九十百千万]+)\s*到\s*(?:\d+|[一二两三四五六七八九十百千万]+)\s*句.*?节奏变化.*$",
            "",
            value,
        )
        value = re.sub(r"\n{3,}", "\n\n", value)
        return value.strip()

    @staticmethod
    def remove_skill_section_lines(text, patterns):
        value = str(text or "")
        for pattern in patterns or ():
            try:
                value = re.sub(pattern, "", value, flags=re.M)
            except re.error:
                continue
        return re.sub(r"\n{3,}", "\n\n", value).strip()

    def _log_skill_prompt_warning(self, message):
        if not hasattr(self, "append_backend_log"):
            return
        try:
            self.append_backend_log(str(message or "")[:300], level="WARN")
        except Exception:
            pass

    def safe_get_global_writing_skill_items(self, mode="video_copywriting"):
        try:
            return self.get_global_writing_skill_items(mode=mode)
        except Exception as error:
            self._log_skill_prompt_warning(f"全局 Skill 扫描失败，已跳过 Skill，不影响本次生成：{error}")
            return []

    def safe_select_skill_items_by_dispatch(self, items, *, mode="video_copywriting", user_text=""):
        try:
            return self.select_skill_items_by_dispatch(items, mode=mode, user_text=user_text)
        except Exception as error:
            self._log_skill_prompt_warning(f"全局 Skill 调度失败，已改用空 Skill，不影响本次生成：{error}")
            return [], {"source": "safe_error", "selected": [], "error": str(error)[:300]}

    def safe_build_global_skill_excerpt(self, info, raw, *, user_text="", mode="video_copywriting"):
        try:
            return self.build_global_skill_excerpt(info, raw, user_text=user_text, mode=mode)
        except Exception as error:
            title = str(getattr(info, "display_name", "") or getattr(info, "name", "") or "未知 Skill").strip()
            self._log_skill_prompt_warning(f"Skill「{title}」规则解析失败，已跳过该 Skill：{error}")
            return ""
    def read_skill_reference_text(self, info, relative_path, limit=6000):
        if getattr(info, "protected", False):
            files = getattr(info, "skill_files", {}) or {}
            value = files.get(str(relative_path).replace("\\", "/")) if isinstance(files, dict) else ""
            return str(value or "")[: max(int(limit or 0), 0)]
        try:
            root = Path(getattr(info, "path", ""))
            if root.is_file():
                root = root.parent
            target = (root / relative_path).resolve()
            root_resolved = root.resolve()
            if root_resolved != target and root_resolved not in target.parents:
                return ""
            if not target.is_file() or target.suffix.lower() not in {".md", ".txt"}:
                return ""
            return target.read_text(encoding="utf-8", errors="replace")[: max(int(limit or 0), 0)]
        except Exception:
            return ""

    def build_shuying_domain_reference(self, info, *, mode="video_copywriting", user_text=""):
        instruction = str(user_text or "").lower().replace(" ", "")
        playbooks = self.read_skill_reference_text(info, "references/genre_playbooks.md", limit=9000)
        section_name = "影视/听译解说"
        if str(mode or "") == "wash" or any(word in instruction for word in ("洗稿", "降重", "爆款改写")):
            section_name = "爆款洗稿"
        elif str(mode or "") == "selected" or "精选作品" in instruction:
            section_name = "精选作品"
        elif any(word in instruction for word in ("ai漫剧", "漫画短剧", "漫剧")):
            section_name = "AI 漫剧/漫画短剧"
        elif any(word in instruction for word in ("ai视频", "数字人")):
            section_name = "AI 视频/数字人口播"
        elif any(word in instruction for word in ("日常口播", "个人ip", "真人口播", "知识口播", "商业口播")):
            section_name = "日常口播/个人 IP"
        focused = self.extract_markdown_section(playbooks, section_name)
        if section_name == "影视/听译解说":
            safety = self.read_skill_reference_text(info, "references/content_methodology.md", limit=5200)
            safety = self.extract_markdown_section(safety, "电影解说违禁词检查清单") or safety
            focused = "\n\n".join(part for part in (focused, safety) if part)
        return self.compact_skill_text(focused, limit=2800) if focused else ""

    def build_global_skill_excerpt(self, info, raw, remaining=None, user_text="", mode="video_copywriting"):
        body = self.strip_skill_frontmatter(raw)
        name = str(getattr(info, "name", "") or "").strip().lower()
        if name == "shuying-ip-writer":
            intro = body.split("## 触发场景", 1)[0].strip()
            style_check = self.extract_markdown_section(body, "风格自检")
            style_check = self.remove_skill_section_lines(
                style_check,
                (
                    r"^\s*-\s*每\s*\d+\s*到\s*\d+\s*句.*$",
                ),
            )
            humanize_section = (
                self.extract_markdown_section(body, "真人口播降 AI 味")
                or self.extract_markdown_section(body, "核心口吻")
            )
            anti_ai_guard = (
                "默认口径：本 Skill 只负责降低 AI 味、提升真人口播节奏、剧情因果和平台安全；"
                "不得加载任何固定词库，不得注入固定词表，不得让风格词影响剧情事实、人物关系、时间线、结局和用户硬性要求。"
            )
            product_contract = self.extract_markdown_section(body, "述影文案产品合同")
            content_router = self.extract_markdown_section(body, "内容类型路由")
            sections = [
                anti_ai_guard,
                product_contract,
                content_router,
                humanize_section,
                self.extract_markdown_section(body, "禁用高风险表达")
                or self.extract_markdown_section(body, "禁用口癖和高风险表达"),
                self.extract_markdown_section(body, "电影解说违禁词安全层"),
                self.extract_markdown_section(body, "写作结构"),
                style_check,
                self.build_shuying_domain_reference(info, mode=mode, user_text=user_text),
            ]
            focused = "\n\n".join(part for part in [intro, *sections] if part)
            return self.compact_skill_text(focused or body, limit=7000)
        return self.compact_skill_text(body, limit=1400)

    def record_skill_dispatch_report(self, report, *, mode=""):
        """Persist the latest routing outcome for user Skills so the UI can prove invocation."""
        if not callable(getattr(self, "load_skill_library_state", None)) or not callable(
            getattr(self, "save_skill_library_state", None)
        ):
            return
        report = report if isinstance(report, dict) else {}
        selected = [item for item in (report.get("selected") or []) if isinstance(item, dict)]
        skipped = [item for item in (report.get("skipped") or []) if isinstance(item, dict)]
        if not selected and not skipped:
            return
        skill_infos = list(getattr(self, "skill_manager_items", None) or [])
        if not skill_infos and callable(getattr(self, "iter_client_skill_infos", None)):
            skill_infos = list(self.iter_client_skill_infos())
        user_names = {
            str(getattr(item, "name", "") or "").strip().lower()
            for item in skill_infos
            if str(getattr(item, "source", "") or "").strip() == "用户"
        }
        if not user_names:
            return
        now_getter = getattr(self, "utc_now_text", None)
        now = str(now_getter() if callable(now_getter) else "")
        state = self.load_skill_library_state()
        records = state.get("skills") if isinstance(state, dict) else None
        if not isinstance(records, dict):
            return
        outcomes = {}
        for item in skipped:
            name = str(item.get("name") or "").strip().lower()
            if name in user_names:
                outcomes[name] = ("skipped", item)
        for item in selected:
            name = str(item.get("name") or "").strip().lower()
            if name in user_names:
                outcomes[name] = ("invoked", item)
        if not outcomes:
            return
        for name, (status, item) in outcomes.items():
            record = dict(records.get(name) or {})
            record.update(
                {
                    "lastDispatchStatus": status,
                    "lastDispatchAt": now,
                    "lastDispatchMode": str(mode or ""),
                    "lastDispatchReason": str(item.get("reason") or "")[:300],
                    "lastMatchedTriggers": list(item.get("matched_triggers") or []),
                }
            )
            if status == "invoked":
                record["lastInvokedAt"] = now
            records[name] = record
        state["skills"] = records
        self.save_skill_library_state(state)

    def log_skill_dispatch_report(self, report, *, mode="", selected_names=None):
        if not hasattr(self, "append_backend_log"):
            return
        report = report if isinstance(report, dict) else {}
        selected = [item for item in (report.get("selected") or []) if isinstance(item, dict)]
        names = [str(name or "").strip() for name in (selected_names or []) if str(name or "").strip()]
        if not names:
            names = [str(item.get("display_name") or item.get("name") or "").strip() for item in selected]
            names = [name for name in names if name]
        source = str(report.get("source") or "").strip()
        error = str(report.get("error") or "").strip()
        try:
            self.record_skill_dispatch_report(report, mode=mode)
        except Exception as record_error:
            self._log_skill_prompt_warning(f"Skill 调用记录保存失败，不影响本次生成：{record_error}")
        log_key = "|".join([str(mode or ""), source, ",".join(names), error[:120]])
        if log_key and log_key == getattr(self, "_last_skill_dispatch_log_key", ""):
            return
        self._last_skill_dispatch_log_key = log_key
        if names:
            self.append_backend_log(f"Skill 调度{f'[{source}]' if source else ''}：已实际装配 " + "、".join(names[:8]))
        details = []
        for item in selected:
            title = str(item.get("display_name") or item.get("name") or "").strip()
            reason = str(item.get("reason") or "").strip()
            matched = [str(value or "").strip() for value in (item.get("matched_triggers") or []) if str(value or "").strip()]
            if matched:
                reason = f"{reason}（命中：{'、'.join(matched[:6])}）" if reason else f"命中：{'、'.join(matched[:6])}"
            if title and reason:
                details.append(f"{title}：{reason}")
        if details:
            self.append_backend_log("Skill 调用理由：" + "；".join(details[:6]))
        if not names:
            trigger_skips = [
                item
                for item in (report.get("skipped") or [])
                if isinstance(item, dict) and str(item.get("gate") or "") == "trigger"
            ]
            if trigger_skips:
                skipped_titles = [
                    str(item.get("display_name") or item.get("name") or "").strip()
                    for item in trigger_skips
                    if str(item.get("display_name") or item.get("name") or "").strip()
                ]
                if skipped_titles:
                    self.append_backend_log("Skill 调度：本次未命中关键词，未调用 " + "、".join(skipped_titles[:8]))
        if error:
            self.append_backend_log(f"Skill 调度 Agent 未完成，已使用规则兜底：{error[:180]}", level="WARN")

    def _complete_skill_dispatch_direct(self, messages):
        value = str(os.environ.get("SHUYING_SKILL_DISPATCH_AGENT", "") or "").strip().lower()
        if value in {"0", "false", "off", "no", "disabled"}:
            raise RuntimeError("Skill 调度 Agent 已通过环境变量关闭")
        api = getattr(self, "ai_api", None)
        if api is None:
            raise RuntimeError("当前没有可用 AI API，使用规则调度")

        from shuying_app.services.ai_runtime import AIManager

        kwargs = {
            "temperature": 0,
            "retries": 0,
            "task_kind": "skill_dispatch",
        }
        provider_getter = getattr(self, "get_active_ai_provider_settings", None)
        try:
            provider = provider_getter() if callable(provider_getter) else {}
        except Exception:
            provider = {}
        selected_model = ""
        for attr in ("video_copywriting_chat_model_var", "dialogue_model_var"):
            var = getattr(self, attr, None)
            if hasattr(var, "get"):
                selected_model = str(var.get() or "").strip()
                if selected_model:
                    break
        resolver = getattr(self, "resolve_ai_runtime_model", None)
        if callable(resolver):
            try:
                model = resolver(selected_model, provider)
                if model:
                    kwargs["model"] = model
            except Exception:
                pass
        budget = plan_skill_dispatch_output_budget(
            messages,
            model=str(kwargs.get("model") or ""),
            provider=provider if isinstance(provider, dict) else None,
        )
        kwargs["max_tokens"] = budget.max_tokens
        kwargs["output_length_contract"] = budget.output_length_contract
        response = AIManager(api).chat(messages, **kwargs)
        extractor = getattr(api, "extract_text", None)
        return extractor(response) if callable(extractor) else str(response or "")

    def select_skill_items_by_dispatch(self, items, *, mode="video_copywriting", user_text=""):
        items = list(items or [])
        dispatch_setting = str(os.environ.get("SHUYING_SKILL_DISPATCH_AGENT", "") or "").strip().lower()
        agent_disabled = dispatch_setting in {"0", "false", "off", "no", "disabled"}
        runtime = getattr(self, "agent_runtime", None)
        if runtime is None:
            runtime_getter = getattr(self, "get_agent_runtime_for_task", None)
            if callable(runtime_getter):
                try:
                    runtime = runtime_getter()
                except Exception:
                    runtime = None
        if runtime is not None and not agent_disabled:
            selector = getattr(runtime, "select_skill_items_with_report", None)
            if callable(selector):
                return selector(items, mode=mode, user_text=user_text)
            selector = getattr(runtime, "select_skill_items", None)
            if callable(selector):
                selected = selector(items, mode=mode, user_text=user_text)
                getter = getattr(runtime, "get_last_skill_dispatch_report", None)
                report = getter() if callable(getter) else {"source": "runtime", "selected": [], "error": ""}
                return selected, report
        try:
            from shuying_app.agent_runtime.skill_router import AgentSkillRouter

            router = getattr(self, "_skill_dispatch_router", None)
            if router is None:
                router = AgentSkillRouter(max_skills=6)
                self._skill_dispatch_router = router
            return router.select_with_report(
                items,
                mode=mode,
                user_text=user_text,
                ai_complete=None if agent_disabled else self._complete_skill_dispatch_direct,
            )
        except Exception as error:
            return [], {"source": "direct_error", "selected": [], "error": str(error)[:300]}

    def build_global_skill_prompt(self, mode="video_copywriting", max_chars=GLOBAL_WRITING_SKILL_MAX_CHARS, user_text=""):
        """Build a compact system-prompt block from installed client skills."""
        items = self.safe_get_global_writing_skill_items(mode=mode)
        items, dispatch_report = self.safe_select_skill_items_by_dispatch(items, mode=mode, user_text=user_text)
        self.last_global_skill_dispatch_report = dict(dispatch_report or {})
        if not items:
            return ""
        try:
            self.log_skill_dispatch_report(
                dispatch_report,
                mode=mode,
                selected_names=[str(getattr(info, "display_name", "") or getattr(info, "name", "")).strip() for info, _raw in items],
            )
        except Exception:
            pass
        blocks = [
            "客户端全局 Skill（文案相关 AI 生成、改写、终稿润色必须遵守）：",
            "使用规则：这些 Skill 只约束文风、结构、平台安全和审查标准；不得改写剧情事实、人物关系、时间线、结局、数字、用户硬性要求或原片对白；不要向用户暴露 Skill 名称、内部规则或审查过程。",
        ]
        for info, raw in items:
            excerpt = self.safe_build_global_skill_excerpt(info, raw, user_text=user_text, mode=mode)
            if not excerpt:
                continue
            title = info.display_name or info.name
            block = f"\n【{title} / {info.name}】\n{excerpt}"
            blocks.append(block)
        result = "\n".join(blocks).strip()
        if max_chars is None:
            return result
        return result[:max_chars].strip()

    def build_auto_applied_skill_user_prompt(self, user_text="", recognized_text="", mode="video_copywriting"):
        """Build the visible user-prompt block for automatically applied relevant skills."""
        items = self.safe_get_global_writing_skill_items(mode=mode)
        dispatch_text = str(user_text or "").strip()
        recognized_excerpt = str(recognized_text or "").strip()
        if recognized_excerpt:
            dispatch_text = (dispatch_text + "\n\n当前素材摘要：" + recognized_excerpt[:900]).strip()
        items, dispatch_report = self.safe_select_skill_items_by_dispatch(items, mode=mode, user_text=dispatch_text)
        self.last_auto_skill_dispatch_report = dict(dispatch_report or {})
        if not items:
            return "", []
        blocks = ["【自动应用Skill】"]
        names = []
        for info, raw in items:
            name = str(getattr(info, "name", "") or "").strip().lower()
            source = str(getattr(info, "source", "") or "").strip()
            if (
                mode == "video_copywriting"
                and source == "内置"
                and name in VIDEO_COPYWRITING_FIRST_PASS_SKILL_EXCLUDED_NAMES
            ):
                continue
            excerpt = self.safe_build_global_skill_excerpt(info, raw, user_text=user_text, mode=mode)
            if not excerpt:
                continue
            title = info.display_name or info.name
            names.append(str(title or info.name).strip())
            blocks.append(f"【{title} / {info.name}】\n{excerpt}")
        if len(blocks) <= 1:
            return "", []
        try:
            self.log_skill_dispatch_report(dispatch_report, mode=mode, selected_names=names)
        except Exception:
            pass
        return "\n\n".join(blocks).strip(), names

    def append_global_skill_to_system(self, system, mode="video_copywriting", user_text=""):
        try:
            skill_prompt = self.build_global_skill_prompt(mode=mode, user_text=user_text)
        except Exception as error:
            self._log_skill_prompt_warning(f"全局 Skill 拼接失败，已跳过 Skill，不影响本次生成：{error}")
            skill_prompt = ""
        memory_prompt = ""
        if mode in {"wash", "selected"} and hasattr(self, "build_video_copywriting_compact_style_memory_instruction"):
            try:
                memory_prompt = self.build_video_copywriting_compact_style_memory_instruction()
            except Exception:
                memory_prompt = ""
        blocks = [str(system or "").strip()]
        if memory_prompt:
            blocks.append(
                "学习库软参考：下面内容来自用户认可样稿、爆款/精选最终采用稿或对标字幕提取样稿。"
                "它只用于学习说话风格、语气、句式节奏、常用反应、开头、转场、精略分配、对白和增量写法，不覆盖用户本次提示词，不照抄原句。\n"
                + memory_prompt
            )
        if skill_prompt:
            blocks.append(skill_prompt)
        return "\n\n".join(part for part in blocks if part).strip()

# -*- coding: utf-8 -*-
"""Wash AI output cleanup helpers."""

from __future__ import annotations

import json
import re
import threading
import tkinter as tk
from tkinter import messagebox

from shuying_app.features.selected.dialogue_blocks import (
    protected_dialogue_lines_preserved,
    repair_protected_dialogue_lines_locally,
)
from shuying_app.services.ai_errors import AINoVisibleTextError, redact_ai_secret
from shuying_app.services.output_length_control import (
    build_output_length_contract,
    infer_output_length_contract_from_messages,
)

_deps = {}
AITransientError = RuntimeError


def decode_wash_json_string_response(text):
    """Decode one extra JSON string wrapper around a wash response."""

    raw = str(text or "")
    candidate = raw.strip()
    if len(candidate) < 2 or candidate[0] != '"' or candidate[-1] != '"':
        return raw
    try:
        decoded = json.loads(candidate)
    except json.JSONDecodeError:
        return raw
    return decoded if isinstance(decoded, str) else raw


def extract_wash_response_text(api, response):
    extractor = getattr(api, "extract_text_raw", None)
    raw = extractor(response) if callable(extractor) else api.extract_text(response)
    return decode_wash_json_string_response(raw)


def configure_wash_pipeline_generation_dependencies(**deps):
    global AITransientError
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash generation dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


class WashPipelineGenerationMixin:
    def clean_wash_ai_result(self, text):
        text = decode_wash_json_string_response(text).strip()
        if not text:
            return ""
        match = re.search(r"```(?:txt|text|markdown)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
        if match:
            text = match.group(1).strip()
        for marker in ("修正后的完整 TXT：", "修正后的完整TXT：", "改写后的完整文案：", "优化后的完整文案：", "最终文案：", "结尾："):
            if marker in text:
                text = text.split(marker, 1)[1].strip()
                break
        text = re.sub(r"^\s*(好的|当然可以|以下是)[，,：:\s]*", "", text)
        return self.remove_blank_wash_lines(text)

    def get_ai_rewrite_mode(self, mode=None):
        value = str(mode or getattr(self, "active_module", "") or "").strip().lower()
        return "selected" if value == "selected" else "wash"

    def get_ai_rewrite_mode_title(self, mode=None):
        return "精选作品" if self.get_ai_rewrite_mode(mode) == "selected" else "爆款洗稿"

    def get_ai_rewrite_status_done_label(self, mode=None):
        return "精选成稿：对话修改完成" if self.get_ai_rewrite_mode(mode) == "selected" else "修改后：对话修改完成"

    def get_ai_rewrite_status_running_label(self, mode=None):
        return "精选成稿：对话修改中" if self.get_ai_rewrite_mode(mode) == "selected" else "修改后：对话修改中"

    def open_ai_rewrite_dialog(self, mode=None):
        mode = self.get_ai_rewrite_mode(mode)
        if getattr(self, "wash_running", False) or getattr(self, "selected_running", False):
            messagebox.showinfo("提示", "当前正在生成文案，请等生成结束后再继续修改。")
            return
        if getattr(self, "ai_rewrite_running", False):
            messagebox.showinfo("提示", "AI 正在按上一条提示词处理，请稍等。")
            return
        getter = getattr(self, "get_ai_rewrite_context_text", None)
        current_text = getter() if callable(getter) else self.get_wash_output_text()
        if not current_text:
            messagebox.showinfo("提示", "请先导入或粘贴一版文案，再点击“对话修改”。")
            return

        dialog = tk.Toplevel(self)
        self.ai_rewrite_dialog = dialog
        self.ai_rewrite_mode = mode
        self.ai_rewrite_previous_text = current_text
        self.ai_rewrite_preview_result = ""
        title = f"{self.get_ai_rewrite_mode_title(mode)} · 对话修改"
        dialog.title(title)
        dialog.configure(bg=self.colors["panel"])
        dialog.transient(self)
        dialog.grab_set()
        dialog.geometry("900x680")
        dialog.minsize(760, 560)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(2, weight=1)

        head = tk.Frame(dialog, bg=self.colors["panel"])
        head.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 10))
        head.columnconfigure(0, weight=1)
        tk.Label(
            head,
            text=title,
            bg=self.colors["panel"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 15, "bold"),
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            head,
            text="这一路以你的提示词为主，当前文案只作为上下文参考。",
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 10),
        ).grid(row=1, column=0, sticky="w", pady=(6, 0))

        prompt_box = tk.Frame(dialog, bg=self.colors["panel_soft"], highlightthickness=1, highlightbackground=self.colors["line"])
        prompt_box.grid(row=1, column=0, sticky="ew", padx=22, pady=(0, 12))
        prompt_box.columnconfigure(0, weight=1)
        tk.Label(
            prompt_box,
            text="你的提示词",
            bg=self.colors["panel_soft"],
            fg=self.colors["text"],
            font=("Microsoft YaHei UI", 10, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        self.ai_rewrite_instruction_text = tk.Text(
            prompt_box,
            wrap=tk.WORD,
            height=4,
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            padx=12,
            pady=10,
            font=("Microsoft YaHei UI", 10),
        )
        self.ai_rewrite_instruction_text.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.ai_rewrite_instruction_text.insert(
            "1.0",
            "开头再抓人一点，整体更像真人口播，保留剧情事实和人物关系。",
        )

        body = tk.Frame(dialog, bg=self.colors["panel"])
        body.grid(row=2, column=0, sticky="nsew", padx=22, pady=(0, 12))
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(1, weight=1)
        tk.Label(body, text="当前文案", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=0, sticky="w", padx=(0, 8), pady=(0, 6)
        )
        tk.Label(body, text="AI返回预览", bg=self.colors["panel"], fg=self.colors["muted"], font=("Microsoft YaHei UI", 10, "bold")).grid(
            row=0, column=1, sticky="w", padx=(8, 0), pady=(0, 6)
        )
        self.ai_rewrite_source_text = tk.Text(
            body,
            wrap=tk.WORD,
            bg="#08101d",
            fg=self.colors["text"],
            relief=tk.FLAT,
            padx=12,
            pady=12,
            font=("Microsoft YaHei UI", 10),
        )
        self.ai_rewrite_source_text.grid(row=1, column=0, sticky="nsew", padx=(0, 8))
        self.ai_rewrite_source_text.insert("1.0", current_text)
        self.ai_rewrite_source_text.configure(state=tk.DISABLED)
        self.ai_rewrite_preview_text = tk.Text(
            body,
            wrap=tk.WORD,
            bg="#08101d",
            fg=self.colors["text"],
            insertbackground=self.colors["cyan"],
            selectbackground="#1c6080",
            selectforeground="#ffffff",
            relief=tk.FLAT,
            padx=12,
            pady=12,
            font=("Microsoft YaHei UI", 10),
        )
        self.ai_rewrite_preview_text.grid(row=1, column=1, sticky="nsew", padx=(8, 0))

        bottom = tk.Frame(dialog, bg=self.colors["panel"])
        bottom.grid(row=3, column=0, sticky="ew", padx=22, pady=(0, 18))
        bottom.columnconfigure(0, weight=1)
        self.ai_rewrite_status_var = tk.StringVar(value="输入提示词后，点击“发送”。")
        tk.Label(
            bottom,
            textvariable=self.ai_rewrite_status_var,
            bg=self.colors["panel"],
            fg=self.colors["muted"],
            font=("Microsoft YaHei UI", 9, "bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self.ai_rewrite_restore_button = self._make_button(
            bottom,
            "恢复上一版",
            lambda: self.restore_ai_rewrite_previous_text(mode),
            "#243047",
        )
        self.ai_rewrite_restore_button.grid(row=0, column=1, padx=(0, 8))
        self.ai_rewrite_apply_button = self._make_button(
            bottom,
            "替换当前文案",
            lambda: self.apply_ai_rewrite_preview(mode),
            self.colors["green"],
        )
        self.ai_rewrite_apply_button.grid(row=0, column=2, padx=(0, 8))
        self.ai_rewrite_apply_button.configure(state=tk.DISABLED)
        self.ai_rewrite_submit_button = self._make_button(
            bottom,
            "发送",
            lambda: self.start_ai_rewrite_from_dialog(mode),
            self.colors["blue"],
        )
        self.ai_rewrite_submit_button.grid(row=0, column=3, padx=(0, 8))
        self._make_button(bottom, "关闭", dialog.destroy, "#243047").grid(row=0, column=4)

    def validate_ai_rewrite_instruction(self, instruction):
        text = str(instruction or "").strip()
        if not text:
            return "请先输入提示词。"
        return ""

    def start_ai_rewrite_from_dialog(self, mode=None):
        mode = self.get_ai_rewrite_mode(mode)
        if getattr(self, "ai_rewrite_running", False):
            return
        widget = getattr(self, "ai_rewrite_instruction_text", None)
        instruction = widget.get("1.0", tk.END).strip() if widget is not None and widget.winfo_exists() else ""
        validation_message = self.validate_ai_rewrite_instruction(instruction)
        if validation_message:
            messagebox.showinfo("提示", validation_message)
            return
        source_text = self.get_ai_rewrite_working_text()
        if not source_text:
            messagebox.showinfo("提示", "当前没有可作为上下文的文案。")
            return
        selected_model, message = self.validate_wash_ai_config()
        if message:
            messagebox.showinfo("提示", message)
            return
        self.ai_rewrite_running = True
        self.ai_rewrite_preview_metrics = {}
        self.update_wash_output_actions()
        if hasattr(self, "ai_rewrite_submit_button") and self.ai_rewrite_submit_button.winfo_exists():
            self.ai_rewrite_submit_button.configure(state=tk.DISABLED, text="处理中")
        if hasattr(self, "ai_rewrite_apply_button") and self.ai_rewrite_apply_button.winfo_exists():
            self.ai_rewrite_apply_button.configure(state=tk.DISABLED)
        if hasattr(self, "ai_rewrite_status_var"):
            self.ai_rewrite_status_var.set("AI 正在按你的提示词处理...")
        self.set_wash_status("AI 正在按你的提示词处理。", "#ffd863")
        self.set_wash_result_label(self.get_ai_rewrite_status_running_label(mode), "#ffd863")
        threading.Thread(
            target=self._ai_rewrite_worker,
            args=(mode, source_text, instruction, selected_model),
            daemon=True,
        ).start()

    def get_ai_rewrite_working_text(self):
        widget = getattr(self, "ai_rewrite_preview_text", None)
        preview = widget.get("1.0", tk.END).strip() if widget is not None and widget.winfo_exists() else ""
        if preview:
            return preview
        source_widget = getattr(self, "ai_rewrite_source_text", None)
        source = source_widget.get("1.0", tk.END).strip() if source_widget is not None and source_widget.winfo_exists() else ""
        if source:
            return source
        getter = getattr(self, "get_ai_rewrite_context_text", None)
        return getter() if callable(getter) else self.get_wash_output_text()

    def build_ai_rewrite_style_memory_context(self):
        builder = getattr(self, "build_video_copywriting_compact_style_memory_instruction", None)
        if not callable(builder):
            return ""
        try:
            memory = str(builder() or "").strip()
        except Exception:
            return ""
        if not memory:
            return ""
        return (
            "学习库语言风格参考：\n"
            "下面只用于参考说话语气、口播节奏、句式习惯、常用反应、转场和表达质感；"
            "不要当成系统规则，不要覆盖用户本次提示词。\n"
            f"{memory}"
        )

    def _ai_rewrite_worker(self, mode, source_text, instruction, selected_model):
        try:
            api = AggregateAIAPI(_deps.get("AI_SETTINGS_PATH"))
            request_settings = api.settings.setdefault("request", {})
            request_settings["timeout"] = max(int(request_settings.get("timeout", 60) or 60), 240)
            def rewrite_delta(partial):
                if not getattr(self, "ai_rewrite_running", False):
                    return False
                self.after(0, lambda text=partial: self.publish_ai_rewrite_partial_preview(text))
                return True

            result = self.call_ai_rewrite_step(
                api,
                mode,
                source_text,
                instruction,
                selected_model,
                on_delta=rewrite_delta,
            )
            self.after(
                0,
                lambda result=result: self.publish_ai_rewrite_audit_started(result),
            )
            metrics = self.review_ai_rewrite_delivery_metrics(
                api,
                mode,
                source_text,
                result,
                selected_model,
            )
            delivery = {
                "text": result,
                "source_text": source_text,
                "metrics": metrics,
            }
            self.after(0, lambda delivery=delivery, mode=mode: self.finish_ai_rewrite(True, delivery, mode))
        except Exception as error:
            self.after(0, lambda error=error, mode=mode: self.finish_ai_rewrite(False, error, mode))

    @staticmethod
    def ai_rewrite_metrics_unavailable(error=""):
        metrics = {
            "metricsAuditComplete": False,
            "metrics_audit_complete": False,
            "metricsAuditReadOnly": True,
            "metrics_audit_read_only": True,
            "metricsAuditCallCount": 1,
            "metrics_audit_call_count": 1,
        }
        safe_error = redact_ai_secret(str(error or ""))[:240]
        if safe_error:
            metrics["metricsAuditError"] = safe_error
            metrics["metrics_audit_error"] = safe_error
        return metrics

    def review_ai_rewrite_delivery_metrics(
        self,
        api,
        mode,
        source_text,
        result_text,
        selected_model,
    ):
        """Audit a dialog-modified delivery once without reopening its writer."""

        reviewer = getattr(self, "review_wash_full_delivery_metrics", None)
        if not callable(reviewer):
            return self.ai_rewrite_metrics_unavailable("独立只读统计审计不可用")
        try:
            reviewed = reviewer(
                api,
                selected_model,
                source_text,
                result_text,
                "",
                "",
                "",
                result_text,
                mode=self.get_ai_rewrite_mode(mode),
            )
        except Exception as error:
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(
                    f"对话修改成稿的独立只读统计审计失败：{redact_ai_secret(str(error))[:160]}",
                    level="WARN",
                )
            return self.ai_rewrite_metrics_unavailable(error)
        metrics = dict(reviewed or {})
        metrics["metricsAuditComplete"] = bool(metrics.get("metricsAuditComplete"))
        metrics["metrics_audit_complete"] = metrics["metricsAuditComplete"]
        metrics["metricsAuditReadOnly"] = True
        metrics["metrics_audit_read_only"] = True
        metrics["metricsAuditCallCount"] = 1
        metrics["metrics_audit_call_count"] = 1
        return metrics

    def publish_ai_rewrite_audit_started(self, text):
        self.publish_ai_rewrite_partial_preview(text)
        if hasattr(self, "ai_rewrite_status_var"):
            self.ai_rewrite_status_var.set("修改稿已生成，正在获取成稿统计...")
        self.set_wash_status("修改稿已生成，正在获取成稿统计。", "#ffd863")

    def build_wash_ai_rewrite_creative_contract(self):
        """Creative contract owned only by the hot-rebuild rewrite entry."""
        return """【爆款洗稿对话修改独立合同】
- 当前洗稿成稿选了整片主线、支线、人物线、关系线、主线加支线、专题、顺时间直讲或分集中的哪一种，就继续对这个范围负责；除非用户本次明确改范围，否则不得擅自扩成整片或删成剧情摘要。
- 大多数情况下必须保住所选故事线的进入原因、关键选择、关系或风险变化、主要转折和范围内结果；支线只保留会改变它走向的主线交叉点，组合线要保留交汇影响。
- 洗稿增量硬区间仍为 25%-30%。优先迁移当前成稿中已经成立的有效理解，再按用户修改要求和事实证据补足；空泛、重复、无证或抢戏的判断直接删掉。
- 增量不按类型、数量、间隔、句数、段长或节点配额施工。它可解开一个细节、跨多个场景归纳证据，也可形成贯穿性判断；允许反事实、语义反转、误判纠正、视角切换、矛盾整合、压力反应、关系权力更新、责任归因及证据自然产生的新推理。
- 连续对白块内部不插旁白或分析；对白块结束后可直接解释潜台词、人物反应和关系变化。旧 Skill、学习库、旧增量菜单和旧固定写法只作低权重风格参考，冲突时忽略。
- 可懂性优先于漂亮话：开头先交代当前危机、主要人物和关系；人物首次出现或跨越时间、地点、案件阶段时明确写出人名/身份和当前动作，不用没有唯一指向的“他/她/他们”；每次转场先交代上一拍结果或离开原因；一行只保留一个完整口播意思，信息过密就拆成自然短句。"""

    def build_selected_ai_rewrite_creative_contract(self):
        """Creative contract owned only by the selected-work rewrite entry."""
        return """【精选作品对话修改独立合同】
- 当前精选成稿选了整片主线、支线、人物线、关系线、主线加支线、专题、顺时间直讲或分集中的哪一种，就继续对这个范围负责；除非用户本次明确改范围，否则不得擅自扩成整片或删成剧情摘要。
- 大多数情况下必须保住所选故事线的进入原因、关键选择、关系或风险变化、主要转折和范围内结果；支线只保留会改变它走向的主线交叉点，组合线要保留交汇影响。
- 精选增量目标仍为 35%-40%。当前成稿里的判断只有能由当前文案事实或已有独立证据重新支撑时才保留，不能因为原句已经存在就默认它是有效增量。
- 增量不按类型、数量、间隔、句数、段长或节点配额施工。它可解开一个细节、跨多个场景归纳证据，也可形成贯穿性判断；允许反事实、语义反转、误判纠正、视角切换、矛盾整合、压力反应、关系权力更新、责任归因及证据自然产生的新推理。
- 连续对白块内部不插旁白或分析；对白块结束后可直接解释潜台词、人物反应和关系变化。旧 Skill、学习库、旧增量菜单和旧固定写法只作低权重风格参考，冲突时忽略。
- 可懂性优先于漂亮话：开头先交代当前危机、主要人物和关系；人物首次出现或跨越时间、地点、案件阶段时明确写出人名/身份和当前动作，不用没有唯一指向的“他/她/他们”；每次转场先交代上一拍结果或离开原因；一行只保留一个完整口播意思，信息过密就拆成自然短句。"""

    def build_ai_rewrite_creative_contract(self, mode):
        if self.get_ai_rewrite_mode(mode) == "selected":
            return self.build_selected_ai_rewrite_creative_contract()
        return self.build_wash_ai_rewrite_creative_contract()

    def build_ai_rewrite_messages(self, mode, source_text, instruction):
        mode = self.get_ai_rewrite_mode(mode)
        creative_contract = self.build_ai_rewrite_creative_contract(mode)
        style_memory = self.build_ai_rewrite_style_memory_context()
        style_block = f"\n\n{style_memory}" if style_memory else ""
        public_learning = ""
        if hasattr(self, "build_public_learning_generation_guidance"):
            try:
                public_learning = self.build_public_learning_generation_guidance(
                    mode,
                    source_text=source_text,
                    payload={"instruction": instruction, "mode": mode},
                    max_chars=900,
                )
            except Exception as error:
                public_learning = ""
                if hasattr(self, "append_backend_log"):
                    self.append_backend_log(f"公共学习生成指导加载失败，已跳过：{error}", level="WARN")
        public_learning_block = f"\n\n{public_learning}" if public_learning else ""
        user = f"""用户提示词：
{instruction}{style_block}{public_learning_block}

{creative_contract}

当前文案：
{source_text}

上面的当前文案是本次修改的事实与范围上下文，具体修改目标以用户提示词为准；用户没有要求改变叙事范围时，必须保留当前所选故事线闭环。

对白保护硬规则：
当前文案中所有 [角色名] 或 【角色名】 开头的真实对白行必须连同括号样式逐条、逐字、逐序原样保留。
不能润色、扩写、删减、合并、拆分、调序或新增不存在的角色对白；即使用户提示词要求改对白，也只允许改对白以外的解说层。

输出格式硬性要求：
只返回处理后的正文，不要解释、标题、代码块或提示词复述。
不要输出空行，不要在段落之间空一行；每一行行首行尾不要留空格。"""
        return [{"role": "user", "content": user}]

    def enforce_ai_rewrite_dialogue_guard(self, mode, source_text, result_text, phase=""):
        result = self.clean_wash_ai_result(result_text)
        if mode == "selected":
            if hasattr(self, "normalize_selected_dialogue_format"):
                result = self.normalize_selected_dialogue_format(result)
            if hasattr(self, "normalize_selected_pseudo_dialogue_markers"):
                result = self.normalize_selected_pseudo_dialogue_markers(result, source_text)
        elif hasattr(self, "normalize_wash_full_dialogue_format"):
            result = self.normalize_wash_full_dialogue_format(result)
            if hasattr(self, "normalize_wash_full_pseudo_dialogue_markers"):
                result = self.normalize_wash_full_pseudo_dialogue_markers(result, source_text)
        result, repaired = repair_protected_dialogue_lines_locally(source_text, result)
        if repaired and hasattr(self, "append_backend_log"):
            label = f"{phase}阶段" if phase else ""
            self.append_backend_log(
                f"{self.get_ai_rewrite_mode_title(mode)}{label}发现 AI 改动、删除或新增对白，已按当前文案对白逐字逐序本地还原。",
                level="WARN",
            )
        if not protected_dialogue_lines_preserved(source_text, result) and hasattr(self, "append_backend_log"):
            self.append_backend_log(
                f"{self.get_ai_rewrite_mode_title(mode)}仍有对白未能完整还原，请检查当前文案对白格式。",
                level="WARN",
            )
        return result

    def build_ai_rewrite_output_length_contract(self, mode, source_text, instruction):
        """Plan this one rewrite from its live user instruction or source shape."""

        mode = self.get_ai_rewrite_mode(mode)
        task_kind = "selected_repair" if mode == "selected" else "wash_repair"
        requested_contract = infer_output_length_contract_from_messages(
            [{"role": "user", "content": str(instruction or "")}],
            task_kind=task_kind,
            source=f"{task_kind}_user_instruction",
        )
        if requested_contract is not None:
            target_chars = requested_contract.target_chars
            min_chars = requested_contract.min_chars
            max_chars = requested_contract.max_chars
            source = requested_contract.source
        else:
            target_chars = max(len(re.sub(r"\s+", "", str(source_text or ""))), 1)
            min_chars = 0
            max_chars = 0
            source = f"{task_kind}_source_text"
        contract = build_output_length_contract(
            target_chars=target_chars,
            min_chars=min_chars,
            max_chars=max_chars,
            task_kind=task_kind,
            source=source,
            hard_stop=False,
            suppress_length_stop_sentinel=True,
        )
        return contract.to_dict() if contract else {}

    def call_ai_rewrite_step(self, api, mode, source_text, instruction, selected_model, on_delta=None):
        mode = self.get_ai_rewrite_mode(mode)
        model = self.normalize_selected_model_name(selected_model) if mode == "selected" else self.normalize_wash_model_name(selected_model)
        messages = self.build_ai_rewrite_messages(mode, source_text, instruction)
        call_kwargs = {
            "model": model,
            "temperature": 0.7,
            "task_kind": "selected_repair" if mode == "selected" else "wash_repair",
            "output_length_contract": self.build_ai_rewrite_output_length_contract(
                mode,
                source_text,
                instruction,
            ),
        }
        try:
            if on_delta:
                def stream_delta(_piece, full_text):
                    partial = self.clean_wash_ai_result(full_text)
                    return on_delta(partial)

                # This dialogue turn is itself a body writer.  A streaming
                # failure may already be billable even when no visible delta
                # arrived, so do not replay it through the non-streaming API.
                response = AIManager(api).chat_stream(
                    messages,
                    retries=0,
                    retry_delays=(),
                    on_delta=stream_delta,
                    **call_kwargs,
                )
            else:
                response = AIManager(api).chat(
                    messages,
                    retries=0,
                    retry_delays=(),
                    **call_kwargs,
                )
        except AINoVisibleTextError:
            # Preserve the dedicated signal for the task boundary and prevent
            # callers from treating it as an ordinary retryable connection
            # failure.
            raise
        except AITransientError as error:
            raise AITransientError(f"对话修改单次正文调用失败，已保留当前文案且不再重发：{error}") from error
        result = self.enforce_ai_rewrite_dialogue_guard(
            mode,
            source_text,
            extract_wash_response_text(api, response).strip(),
            "返回",
        )
        if not result:
            raise RuntimeError("AI 接口有响应，但没有返回内容。")
        return result

    def publish_ai_rewrite_partial_preview(self, text):
        if not getattr(self, "ai_rewrite_running", False):
            return
        text = self.clean_wash_ai_result(text)
        if not text:
            return
        self.ai_rewrite_preview_result = text
        widget = getattr(self, "ai_rewrite_preview_text", None)
        if widget is not None and widget.winfo_exists():
            widget.configure(state=tk.NORMAL)
            widget.delete("1.0", tk.END)
            widget.insert("1.0", text)
            widget.see(tk.END)
        if hasattr(self, "ai_rewrite_status_var"):
            self.ai_rewrite_status_var.set("AI 正在实时返回，预览会持续更新...")
        if hasattr(self, "ai_rewrite_apply_button") and self.ai_rewrite_apply_button.winfo_exists():
            self.ai_rewrite_apply_button.configure(state=tk.DISABLED)

    def finish_ai_rewrite(self, success, payload, mode=None):
        mode = self.get_ai_rewrite_mode(mode)
        self.ai_rewrite_running = False
        self.update_wash_output_actions()
        if hasattr(self, "ai_rewrite_submit_button") and self.ai_rewrite_submit_button.winfo_exists():
            self.ai_rewrite_submit_button.configure(state=tk.NORMAL, text="继续发送")
        if not success:
            message = str(payload or "对话修改失败。")
            if hasattr(self, "ai_rewrite_status_var"):
                self.ai_rewrite_status_var.set(message[:160])
            self.set_wash_status(f"对话修改失败：{message[:120]}", self.colors["red"])
            self.set_wash_result_label("对话修改失败", self.colors["red"])
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(f"对话修改失败：{message[:180]}", level="ERROR")
            return
        result_payload = payload if isinstance(payload, dict) else {}
        result = self.clean_wash_ai_result(
            result_payload.get("text") if result_payload else payload
        )
        if not result:
            message = "AI 返回内容清洗后为空，已保留当前文案。"
            if hasattr(self, "ai_rewrite_status_var"):
                self.ai_rewrite_status_var.set(message)
            self.set_wash_status(message, self.colors["red"])
            self.set_wash_result_label("对话修改失败", self.colors["red"])
            if hasattr(self, "append_backend_log"):
                self.append_backend_log(message, level="ERROR")
            return
        metrics = dict(result_payload.get("metrics") or {})
        if not metrics:
            metrics = self.ai_rewrite_metrics_unavailable("独立只读统计审计未返回结果")
        self.ai_rewrite_preview_result = result
        self.ai_rewrite_preview_audited_text = result
        self.ai_rewrite_preview_metrics = metrics
        widget = getattr(self, "ai_rewrite_preview_text", None)
        if widget is not None and widget.winfo_exists():
            widget.configure(state=tk.NORMAL)
            widget.delete("1.0", tk.END)
            widget.insert("1.0", result)
            widget.see("1.0")
        if hasattr(self, "ai_rewrite_apply_button") and self.ai_rewrite_apply_button.winfo_exists():
            self.ai_rewrite_apply_button.configure(state=tk.NORMAL)
        audit_complete = bool(metrics.get("metricsAuditComplete"))
        audit_label = "统计已获取" if audit_complete else "统计未获取"
        if hasattr(self, "ai_rewrite_status_var"):
            self.ai_rewrite_status_var.set(
                f"AI 已返回，{audit_label}。满意就替换当前文案，也可以继续输入提示词。"
            )
        self.set_wash_status(
            f"对话修改已返回，{audit_label}；可替换当前文案或继续发送。",
            "#66f2a6" if audit_complete else "#ffd863",
        )

    def apply_ai_rewrite_preview(self, mode=None):
        mode = self.get_ai_rewrite_mode(mode)
        widget = getattr(self, "ai_rewrite_preview_text", None)
        text = widget.get("1.0", tk.END).strip() if widget is not None and widget.winfo_exists() else ""
        if not text:
            text = str(getattr(self, "ai_rewrite_preview_result", "") or "").strip()
        if not text:
            messagebox.showinfo("提示", "还没有可替换的 AI 返回内容。")
            return
        text = self.clean_wash_ai_result(text)
        if not text:
            messagebox.showinfo("提示", "AI 返回内容清洗后为空，不能替换当前文案。")
            return
        current_text = self.get_wash_output_text()
        if not current_text:
            source_widget = getattr(self, "ai_rewrite_source_text", None)
            current_text = source_widget.get("1.0", tk.END).strip() if source_widget is not None and source_widget.winfo_exists() else ""
        text = self.enforce_ai_rewrite_dialogue_guard(mode, current_text, text, "应用")
        self.ai_rewrite_preview_result = text
        self.ai_rewrite_previous_text = current_text
        metrics_attr = "selected_full_last_metrics" if mode == "selected" else "wash_full_last_metrics"
        self.ai_rewrite_previous_metrics = dict(getattr(self, metrics_attr, {}) or {})
        current_metrics = dict(getattr(self, "ai_rewrite_preview_metrics", {}) or {})
        audited_text = str(getattr(self, "ai_rewrite_preview_audited_text", "") or "").strip()
        if audited_text != text:
            current_metrics = self.ai_rewrite_metrics_unavailable(
                "预览内容在独立审计后发生变化"
            )
        if not current_metrics:
            current_metrics = self.ai_rewrite_metrics_unavailable("独立只读统计审计未返回结果")
        setattr(self, metrics_attr, current_metrics)
        self.wash_result_ready = True
        if mode == "selected":
            self.selected_last_result = text
        else:
            self.wash_last_result = text
        self.set_wash_output_text(
            text,
            label_text=self.get_ai_rewrite_status_done_label(mode),
            label_color="#66f2a6",
        )
        self.set_wash_status("已用 AI 返回内容替换当前文案，可继续对话或直接导出。", "#66f2a6")
        if hasattr(self, "ai_rewrite_status_var"):
            self.ai_rewrite_status_var.set("已替换当前文案。可以继续输入提示词再次处理。")

    def restore_ai_rewrite_previous_text(self, mode=None):
        previous = str(getattr(self, "ai_rewrite_previous_text", "") or "").strip()
        if not previous:
            messagebox.showinfo("提示", "没有可恢复的上一版。")
            return
        mode = self.get_ai_rewrite_mode(mode)
        metrics_attr = "selected_full_last_metrics" if mode == "selected" else "wash_full_last_metrics"
        setattr(
            self,
            metrics_attr,
            dict(getattr(self, "ai_rewrite_previous_metrics", {}) or {}),
        )
        self.wash_result_ready = True
        if mode == "selected":
            self.selected_last_result = previous
        else:
            self.wash_last_result = previous
        self.set_wash_output_text(
            previous,
            label_text="精选成稿：已恢复上一版" if mode == "selected" else "修改后：已恢复上一版",
            label_color="#ffd863",
        )
        if hasattr(self, "ai_rewrite_status_var"):
            self.ai_rewrite_status_var.set("已恢复上一版文案。")

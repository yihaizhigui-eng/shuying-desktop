# -*- coding: utf-8 -*-
"""Subtitle dialogue marker AI prompt, repair, parsing, and enforcement helpers."""

from __future__ import annotations

import concurrent.futures
import difflib
import json
import math
import re
import threading
import tkinter as tk
import urllib.parse
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox

from .output_length_budget import subtitle_line_output_length_contract
from .role_name_normalization import canonicalize_role_name, dedupe_role_candidates
from .subtitle_identity_catalog import format_explicit_subtitle_identity_labels

BASE_DIR = Path(".")
AI_SETTINGS_PATH = None
_deps = {}



def configure_subtitle_dialogue_marker_ai_dependencies(**deps):
    global BASE_DIR, AI_SETTINGS_PATH
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    AI_SETTINGS_PATH = deps.get("AI_SETTINGS_PATH", AI_SETTINGS_PATH)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"subtitle dialogue export dependency not configured: {name}")
    return value


def AggregateAIAPI(*args, **kwargs):
    return _dep("AggregateAIAPI")(*args, **kwargs)


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class SubtitleDialogueMarkerAIMixin:
    def call_subtitle_dialogue_marker_ai(self, ai, lines, selected_model, role_context=None, audio_evidence=None):
        prompt = self.build_subtitle_dialogue_marker_prompt(lines, role_context, audio_evidence)
        output_length_contract = subtitle_line_output_length_contract(
            lines,
            task_kind="subtitle_dialogue_marker",
            source="subtitle_dialogue_marker_lines",
            role_names=(role_context or {}).get("roles", []),
            include_role_marker=True,
        )
        response = ai.chat(
            [
                {"role": "system", "content": "你是影视字幕对白标记助手。只做对白角色标记，不改写字幕。"},
                {"role": "user", "content": prompt},
            ],
            retries=2,
            retry_delays=(2.0, 5.0),
            temperature=0.0,
            model=selected_model,
            task_kind="subtitle_dialogue",
            output_length_contract=output_length_contract,
        )
        raw = ai.api.extract_text(response)
        marked = self.parse_subtitle_dialogue_marker_result(raw, lines, role_context, audio_evidence)
        if self.should_repair_subtitle_dialogue_markers(marked, audio_evidence):
            marked = self.repair_subtitle_dialogue_markers_ai(ai, selected_model, lines, marked, role_context, audio_evidence)
        return marked

    def should_repair_subtitle_dialogue_markers(self, marked_lines, audio_evidence=None):
        if self.has_unmarked_likely_dialogue_lines(marked_lines, audio_evidence):
            return True
        quality_getter = getattr(self, "get_subtitle_dialogue_marker_quality", None)
        if not callable(quality_getter):
            return False
        try:
            quality = quality_getter("\n".join(str(line or "") for line in marked_lines or []))
        except Exception:
            return False
        line_count = int(quality.get("line_count", 0) or 0)
        marked_count = int(quality.get("marked_count", 0) or 0)
        coverage = float(quality.get("coverage", 0.0) or 0.0)
        return bool(line_count >= 8 and marked_count > 0 and coverage < 0.45)

    def has_unmarked_likely_dialogue_lines(self, marked_lines, audio_evidence=None):
        aggressive = not self.subtitle_audio_evidence_enabled(audio_evidence)
        for line in marked_lines or []:
            if self.is_subtitle_dialogue_marked_line(line):
                continue
            if self.is_likely_original_dialogue_line(line, aggressive=aggressive):
                return True
        return False

    def repair_subtitle_dialogue_markers_ai(self, ai, selected_model, original_lines, marked_lines, role_context=None, audio_evidence=None):
        numbered = []
        for index, (original, marked) in enumerate(zip(original_lines, marked_lines), 1):
            numbered.append(f"{index:03d}\t原字幕：{original}\t当前结果：{marked}")
        explicit_identity_labels = format_explicit_subtitle_identity_labels()
        prompt = f"""请复核下面字幕标注结果，只修复漏标的电影人物原声对白。

{self.format_subtitle_role_context_for_prompt(role_context)}

{self.format_subtitle_audio_evidence_for_prompt(audio_evidence)}

规则：
1. 电影人物原声对白必须返回一个标签：[角色名或明确身份]；不要留空、不要跳过。
2. 角色候选用于确定真实电影角色名；主角和重要角色必须优先使用来源支持的真实姓名。
3. 只返回标签或 KEEP，禁止重复字幕正文。
4. 无法确定真实姓名但确认是人物对白时，必须从明确身份规范选择最具体的身份；非人物发声必须选择具体声源。
5. 明确身份规范：{explicit_identity_labels}
6. 禁止输出 [原片]、[原声]、[未知角色]、[角色1]、[配角1]、[男主]、[女主]、[路人]、[旁白]、[解说] 这类模糊标记。
7. 当前结果里已经有可靠 [角色名] 的行必须原样保留，并补齐所有漏标对白行。
8. 本功能等同“字幕核对”的对白标注标准：必须逐行复核，不允许只标几条样例后跳过后续人物对白。
9. 解说、旁白、转场说明保持当前结果原样；第三人称剧情解说和作者评价也不能补角色，例如“她也有自己的事业”“而且干得还算不错”“她简直爱死她的纸杯蛋糕了”。
10. 音频证据只用于辅助判断“是否真实被说出来”和纠正 OCR 误识别，不能把所有音频文字都当成电影人物对白。
11. 如果确定不是电影人物对白，输出 KEEP；只要是人物对白就必须补真实姓名或明确身份。
12. 不要改字，不要合并拆分，输出行数必须一致。
13. 连续追问、重复短句或同一轮对话中的承接短句，要结合上下文推断说话人；必须补齐角色标记。

待复核：
{chr(10).join(numbered)}

输出格式：
只输出代码块，每行保持“序号 + Tab + KEEP/[角色名或明确身份]”。"""
        try:
            output_length_contract = subtitle_line_output_length_contract(
                original_lines,
                task_kind="subtitle_dialogue_marker",
                source="subtitle_dialogue_marker_repair_lines",
                role_names=(role_context or {}).get("roles", []),
                include_role_marker=True,
            )
            response = ai.chat(
                [
                    {"role": "system", "content": "你是影视字幕对白漏标复核助手。只补角色标记，不改写字幕。"},
                    {"role": "user", "content": prompt},
                ],
                retries=1,
                retry_delays=(2.0,),
                temperature=0.0,
                model=selected_model,
                task_kind="subtitle_dialogue",
                output_length_contract=output_length_contract,
            )
            raw = ai.api.extract_text(response)
            return self.parse_subtitle_dialogue_marker_result(raw, marked_lines, role_context, audio_evidence)
        except Exception:
            return marked_lines

    def build_subtitle_dialogue_marker_prompt(self, lines, role_context=None, audio_evidence=None):
        numbered = "\n".join(f"{index:03d}\t{line}" for index, line in enumerate(lines, 1))
        movie_hint = ""
        try:
            movie_hint = self.get_movie_name()
        except Exception:
            movie_hint = ""
        movie_hint = str(movie_hint or "").strip()
        source_hint = Path(self.current_ocr_video or self.video_path.get() or "").stem
        context_hint = movie_hint or source_hint or "未填写"
        role_lookup = self.format_subtitle_role_context_for_prompt(role_context)
        explicit_identity_labels = format_explicit_subtitle_identity_labels()
        return f"""请判断下面字幕每一行是“电影人物原声对白”还是“解说/旁白/说明”。

影片/文件信息：{context_hint}

{role_lookup}

{self.format_subtitle_audio_evidence_for_prompt(audio_evidence)}

处理目标：
1. 按“字幕核对”同等标准逐行判断，不允许只标注开头或少量样例。
2. 对每一行都判断它是“电影人物原声对白”还是“解说/旁白/说明”。
3. 是电影人物原声对白时，只输出 [角色名或明确身份]；不是对白的行输出 KEEP。

处理规则：
1. 如果是电影人物原声对白，只返回一个标签：[角色名或明确身份]
   示例：阿伟已经死了 -> [阿伟]
2. 主角、反复出现的重要角色必须尽量写电影里的人物名字。
3. 只有确认是无名或不稳定的临时人物，才使用明确身份；必须选择规范里最具体的一项。
4. 非人物发声必须使用规范里的具体声源。
   明确身份规范：{explicit_identity_labels}
5. 禁止在方括号后输出“台词”“对白”或字幕正文。
6. 如果联网角色候选里有匹配人物，优先使用候选角色名；不能把只在字幕里被提到、但没有说话证据的人名分配给说话人。
7. 禁止使用 [原片]、[原声]、[未知角色]、[角色1]、[配角1]、[男主]、[女主]、[路人]、[旁白]、[解说] 这类占位或模糊称呼，也不要临时编造名字。
8. 如果输入行已经带有可靠 [角色名]，必须原样保留这条标记，不要删掉或换成空标记。
9. 如果是解说、旁白、转场说明、作者讲解，必须输出 KEEP，不要输出 [旁白]、[解说]。
10. 不要改错字，不要补标点，不要合并、拆分、删减任何一行。
11. 输出必须和输入行数一致。
12. 画面 OCR 是字幕来源；音频证据用于辅助判断“是否真实被说出来”和纠正 OCR 误识别，不能把所有音频文字都当成电影人物对白。
13. 叙述式句子、剧情概括、解说口吻不要标角色，例如“自从知道……后”“后来……”“没想到……”“谁知……”“原来……”“为了……”“此时……”“她也有自己的事业”“而且干得还算不错”“她简直爱死她的纸杯蛋糕了”。这类句子即使音频里有，也通常是解说/旁白。
14. 如果音频对照缺失或冲突，但字幕语义判断是人物对白，仍要结合上下文选择最可能的角色名。
15. 如果连续多行都是原片人物对话，必须逐行补齐角色标记，不能漏标。
16. 连续追问、重复短句或同一轮对话中的承接短句，要结合上下文判断说话人并补齐角色名。

输出格式：
只输出代码块。代码块内每行保持“序号 + Tab + KEEP/[角色名或明确身份]”，序号必须和输入一致，禁止重复字幕正文。

待处理字幕：
{numbered}
"""

    def parse_subtitle_dialogue_marker_result(self, raw, original_lines, role_context=None, audio_evidence=None):
        text = str(raw or "").strip()
        match = re.search(r"```(?:txt|text)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE)
        if match:
            text = match.group(1).strip()
        mapped = {}
        loose_lines = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            match = re.match(r"^(\d{1,4})\s*(?:\t|[|｜.、:：-])\s*(.+)$", line)
            if match:
                index = int(match.group(1))
                if 1 <= index <= len(original_lines):
                    mapped[index] = self.subtitle_dialogue_marker_decision_to_body(
                        match.group(2).strip(),
                        original_lines[index - 1],
                    )
            else:
                loose_lines.append(line)
        if mapped:
            result = [mapped.get(index, original_lines[index - 1]) for index in range(1, len(original_lines) + 1)]
            return self.enforce_subtitle_dialogue_markers(result, original_lines, role_context, audio_evidence)
        if len(loose_lines) == len(original_lines):
            result = [
                self.subtitle_dialogue_marker_decision_to_body(line, original_lines[index])
                for index, line in enumerate(loose_lines)
            ]
            return self.enforce_subtitle_dialogue_markers(result, original_lines, role_context, audio_evidence)
        return self.enforce_subtitle_dialogue_markers(list(original_lines), original_lines, role_context, audio_evidence)

    def subtitle_dialogue_marker_role_from_value(self, value):
        text = str(value or "").strip()
        if text == "KEEP":
            return ""
        match = re.match(r"^\[([^\]\n]{1,40})\]", text)
        if not match:
            return ""
        role = self.strip_dialogue_marker_word(match.group(1))
        return role if role and not self.is_unknown_dialogue_role(role) else ""

    def subtitle_dialogue_marker_decision_to_body(self, value, original):
        role = self.subtitle_dialogue_marker_role_from_value(value)
        if role:
            return self.build_trusted_subtitle_dialogue_marker_line(role, original)
        return str(original or "").strip()

    def is_subtitle_dialogue_marked_line(self, line):
        match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", str(line or "").strip())
        if not match:
            return False
        role, content = match.groups()
        role = self.strip_dialogue_marker_word(role)
        content = content.lstrip()
        for word in ("台词", "对白"):
            if content.startswith(word):
                content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                break
        return bool(role and content and not self.is_unknown_dialogue_role(role))

    def split_subtitle_dialogue_marker_line(self, line):
        match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.*)$", str(line or "").strip())
        if not match:
            return "", str(line or "").strip()
        role, content = match.groups()
        role = self.strip_dialogue_marker_word(role)
        content = content.lstrip()
        for word in ("台词", "对白"):
            if content.startswith(word):
                content = content[len(word) :].lstrip(" \t:：、，,.。—-")
                break
        return role, content

    def build_trusted_subtitle_dialogue_marker_line(self, role, original):
        _original_role, body = self.split_subtitle_dialogue_marker_line(original)
        body = str(body or "").strip()
        role = self.strip_dialogue_marker_word(role)
        if not role or not body or self.is_unknown_dialogue_role(role):
            return body
        return f"[{role}]{body}"

    def subtitle_dialogue_role_from_original_marker(self, role, original, raw_original=""):
        role = self.strip_dialogue_marker_word(role)
        if not role or self.is_unknown_dialogue_role(role):
            return False
        for source in (raw_original, original):
            original_role, _body = self.split_subtitle_dialogue_marker_line(source)
            if original_role and self.strip_dialogue_marker_word(original_role) == role:
                return True
        return False

    def role_names_from_audio_evidence(self, audio_evidence=None):
        if not isinstance(audio_evidence, dict):
            return set()
        roles = set()
        for key in ("speaker_roles", "roles", "speakers"):
            value = audio_evidence.get(key)
            if isinstance(value, dict):
                value = value.values()
            if not isinstance(value, (list, tuple, set)):
                continue
            for role in value:
                role = self.strip_dialogue_marker_word(str(role or ""))
                if role and not self.is_unknown_dialogue_role(role):
                    roles.add(role)
        return roles

    def should_accept_subtitle_dialogue_role_marker(
        self,
        role,
        original,
        raw_original="",
        role_candidates=None,
        audio_evidence=None,
    ):
        role = self.strip_dialogue_marker_word(role)
        if not role or self.is_unknown_dialogue_role(role):
            return False
        if self.subtitle_dialogue_role_from_original_marker(role, original, raw_original):
            return True
        if re.fullmatch(r"(?:说话人|人物)\d{1,2}", role):
            return False
        audio_roles = self.role_names_from_audio_evidence(audio_evidence)
        if role in audio_roles and self.subtitle_audio_supports_line(original, audio_evidence):
            return True
        role_candidates = {
            self.strip_dialogue_marker_word(candidate)
            for candidate in dedupe_role_candidates(role_candidates or [])
            if candidate and not self.is_unknown_dialogue_role(candidate)
        }
        if canonicalize_role_name(role, role_candidates) in role_candidates:
            return True
        if not self.subtitle_audio_evidence_enabled(audio_evidence):
            return True
        return self.subtitle_audio_supports_line(original, audio_evidence)

    def enforce_subtitle_dialogue_markers(self, marked_lines, original_lines, role_context=None, audio_evidence=None):
        raw_original_lines = [str(line or "").strip() for line in (original_lines or [])]
        original_lines = list(raw_original_lines)
        marked_lines = list(marked_lines or [])
        ai_marked_count = sum(1 for line in marked_lines if self.is_subtitle_dialogue_marked_line(line))
        has_audio_evidence = self.subtitle_audio_evidence_enabled(audio_evidence)
        aggressive = ai_marked_count == 0 and not has_audio_evidence
        role_candidates = dedupe_role_candidates([
            self.strip_dialogue_marker_word(role)
            for role in (role_context or {}).get("roles", [])
            if role and not self.is_unknown_dialogue_role(role)
        ])
        result = []
        for index, original in enumerate(original_lines):
            raw_original = raw_original_lines[index] if index < len(raw_original_lines) else original
            source_output = original
            if self.has_unknown_dialogue_marker(raw_original):
                _unknown_role, unknown_body = self.split_subtitle_dialogue_marker_line(raw_original)
                source_output = unknown_body or original
            judgment_original = self.clean_subtitle_ocr_text(source_output) or source_output
            raw_candidate = marked_lines[index] if index < len(marked_lines) else original
            had_unknown_marker = self.has_unknown_dialogue_marker(raw_candidate)
            candidate = self.normalize_subtitle_dialogue_marker_line(raw_candidate)
            if self.is_likely_narration_summary_line(judgment_original):
                result.append(source_output)
                continue
            if self.is_subtitle_dialogue_marked_line(candidate):
                role, _body = self.split_subtitle_dialogue_marker_line(candidate)
                if self.should_accept_subtitle_dialogue_role_marker(
                    role,
                    judgment_original,
                    raw_original=raw_original,
                    role_candidates=role_candidates,
                    audio_evidence=audio_evidence,
                ):
                    role = canonicalize_role_name(role, role_candidates)
                    result.append(self.build_trusted_subtitle_dialogue_marker_line(role, source_output))
                else:
                    result.append(source_output)
                continue
            if had_unknown_marker:
                role = self.match_role_candidate_in_subtitle_line(judgment_original, role_candidates)
                if role and self.subtitle_audio_supports_line(judgment_original, audio_evidence):
                    result.append(f"[{role}]{source_output}")
                else:
                    result.append(source_output)
                continue
            if self.is_likely_original_dialogue_line(judgment_original, aggressive=aggressive):
                role = self.match_role_candidate_in_subtitle_line(judgment_original, role_candidates)
                if role and self.subtitle_audio_supports_line(judgment_original, audio_evidence):
                    result.append(f"[{role}]{source_output}")
                else:
                    result.append(source_output)
            else:
                result.append(source_output)
        return result

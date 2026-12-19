# -*- coding: utf-8 -*-
"""Synchronous quality gate for video-copywriting delivery.

The first draft remains visible while this gate checks hard requirements. Any
automatic correction is applied through unique anchors, never by rewriting the
whole script.
"""

from __future__ import annotations

import re

from shuying_app.agent_runtime.agents.quality_review import QualityReviewAgent
from shuying_app.agent_runtime.contracts import (
    AgentComponent,
    AgentRequirements,
    QualityIssue,
    QualityReport,
)
from shuying_app.agent_runtime.requirements import build_agent_requirements
from shuying_app.features.ai_metrics import (
    merge_script_metrics,
    split_script_metrics_block,
    strip_incomplete_script_metrics_block,
)
from shuying_app.services.output_length_control import AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS


_STORY_COVERAGE_ACTION_PATTERN = re.compile(
    r"发现|找到|拿到|拿出|交给|带走|藏起|藏到|藏|躲开|逃走|逃脱|追上|抓住|抓获|被捕|落网|"
    r"报警|求救|获救|受伤|倒下|死亡|离世|牺牲|确认|锁定|查到|调查|审问|追问|质问|"
    r"争吵|对峙|拒绝|承认|揭开|摊牌|背叛|欺骗|离开|失踪|消失|返回|回到|进入|闯入|"
    r"打断|阻止|威胁|保护|救下|交代|说出|录下|拍到|打开|关上|转移|交换|决定|选择"
    r"|脱衣|穿衣|踹翻|架起|部署|请愿|游行|止血|包扎|处理伤口|处理血迹|按住|按在|贴上|贴住|撕开|拆开|翻找|拿出|塞进|盖住|包住"
)
_STORY_COVERAGE_CONCRETE_PATTERN = re.compile(
    r"手机|电话|照片|录音|录像|监控|文件|资料|账本|合同|协议|钥匙|信件|短信|证据|线索|"
    r"警察|医院|学校|家里|房间|车里|门口|现场|仓库|办公室|法庭|葬礼|尸体|遗体|白布|"
    r"孩子|父亲|母亲|妻子|丈夫|儿子|女儿|朋友|律师|医生|警员|司机|老板|同事|"
    r"卫生巾|卫生用品|卫生棉|护垫|纱布|绷带|创可贴|纸巾|毛巾|伤口|创口|腹部|肚子|侧腹|腰侧|血迹|流血"
)
_STORY_COVERAGE_LOW_INFO_PATTERN = re.compile(
    r"^(?:开场入局|关系压力|线索推进|调查推进|冲突升级|局势失控|真相揭开|尾声收束|"
    r"低信息过场|转场|铺垫|悬念|反转|情绪升级|节奏推进)$"
)


class VideoCopywritingAgentQualityGateMixin:
    def split_video_copywriting_agent_visible_script_and_metrics(self, script):
        current, metrics = split_script_metrics_block(str(script or ""))
        current = strip_incomplete_script_metrics_block(current).strip()
        return current, metrics

    def video_copywriting_exact_word_tolerance(self, target_info=None):
        info = target_info if isinstance(target_info, dict) else {}
        try:
            exact = int(info.get("exact") or 0)
        except (TypeError, ValueError):
            exact = 0
        if exact <= 0:
            return 0
        return AUTONOMOUS_OUTPUT_LENGTH_TOLERANCE_CHARS

    def merge_video_copywriting_target_info_into_requirements(self, requirements, target_info=None):
        current = (
            requirements
            if isinstance(requirements, AgentRequirements)
            else AgentRequirements.model_validate(requirements or {})
        )
        info = target_info if isinstance(target_info, dict) else {}
        if not info.get("explicit"):
            return current
        payload = current.model_dump(mode="json")
        minimum = info.get("min")
        maximum = info.get("max")
        try:
            minimum = int(minimum) if minimum is not None else None
        except (TypeError, ValueError):
            minimum = None
        try:
            maximum = int(maximum) if maximum is not None else None
        except (TypeError, ValueError):
            maximum = None
        if minimum is not None or maximum is not None:
            payload["word_min"] = minimum
            payload["word_max"] = maximum
            payload["word_exact"] = None
            return AgentRequirements.model_validate(payload)
        if (
            current.word_exact is not None
            or current.word_min is not None
            or current.word_max is not None
        ):
            return current
        return AgentRequirements.model_validate(payload)

    @staticmethod
    def extract_video_copywriting_user_ratio_bounds(user_text="", labels=()):
        text = str(user_text or "")
        if not text:
            return None, None
        label_pattern = "|".join(
            re.escape(str(item)) for item in sorted(labels, key=lambda item: len(str(item)), reverse=True) if str(item)
        )
        if not label_pattern:
            return None, None
        clauses = re.split(r"[。！？!?；;，,、\n\r]+", text)
        number = r"\d+(?:\.\d+)?"
        range_after_pattern = re.compile(
            rf"(?:{label_pattern})[^\d%％。！？!?；;，,、\n\r]{{0,24}}?"
            rf"(?P<low>{number})\s*(?:%|％|百分比?)?"
            rf"\s*(?:-|~|到|至|—|–)\s*"
            rf"(?P<high>{number})\s*(?:%|％|百分比?)",
            re.I,
        )
        exact_after_pattern = re.compile(
            rf"(?:{label_pattern})[^\d%％。！？!?；;，,、\n\r]{{0,24}}?"
            rf"(?P<value>{number})\s*(?:%|％|百分比?)",
            re.I,
        )
        range_before_pattern = re.compile(
            r"(?P<low>\d+(?:\.\d+)?)\s*(?:%|％|百分比?)?"
            r"\s*(?:-|~|到|至|—|–)\s*"
            rf"(?P<high>{number})\s*(?:%|％|百分比?)"
            rf"(?:的)?[^\d%％。！？!?；;，,、\n\r]{{0,12}}?(?:{label_pattern})",
            re.I,
        )
        exact_before_pattern = re.compile(
            rf"(?P<value>{number})\s*(?:%|％)"
            rf"(?:的)?[^\d%％。！？!?；;，,、\n\r]{{0,12}}?(?:{label_pattern})",
            re.I,
        )
        for clause in clauses:
            if not re.search(label_pattern, clause):
                continue
            range_match = range_after_pattern.search(clause) or range_before_pattern.search(clause)
            if range_match:
                low = float(range_match.group("low"))
                high = float(range_match.group("high"))
                return min(low, high), max(low, high)
            exact_match = exact_after_pattern.search(clause) or exact_before_pattern.search(clause)
            if exact_match:
                value = float(exact_match.group("value"))
                return value, value
        return None, None

    def merge_video_copywriting_user_ratio_overrides_into_requirements(
        self,
        requirements,
        user_text="",
        target_info=None,
    ):
        current = self.merge_video_copywriting_target_info_into_requirements(requirements, target_info)
        payload = current.model_dump(mode="json")

        profile = {}
        if hasattr(self, "parse_video_copywriting_requirement_profile"):
            try:
                profile = self.parse_video_copywriting_requirement_profile(user_text, target_count=target_info)
            except Exception:
                profile = {}
        profile = profile if isinstance(profile, dict) else {}

        increment_low, increment_high = self.extract_video_copywriting_user_ratio_bounds(
            user_text,
            ("增量", "信息增量", "剧情增量", "语义增量", "非剧情信息", "能量"),
        )
        dialogue_low, dialogue_high = self.extract_video_copywriting_user_ratio_bounds(
            user_text,
            ("对白", "台词", "原声", "原片", "真实对白", "白占比"),
        )
        if hasattr(self, "parse_video_copywriting_percent_range_numbers"):
            if increment_low is None or increment_high is None:
                try:
                    increment_low, increment_high = self.parse_video_copywriting_percent_range_numbers(
                        profile.get("increment_ratio")
                    )
                except Exception:
                    increment_low = increment_high = None
            if dialogue_low is None or dialogue_high is None:
                try:
                    dialogue_low, dialogue_high = self.parse_video_copywriting_percent_range_numbers(
                        profile.get("dialogue_ratio")
                    )
                except Exception:
                    dialogue_low = dialogue_high = None

        if increment_low is not None and increment_high is not None:
            payload["increment_ratio_min"] = increment_low
            payload["increment_ratio_max"] = increment_high
        if dialogue_low is not None and dialogue_high is not None:
            payload["original_ratio_min"] = dialogue_low
            payload["original_ratio_max"] = dialogue_high
        return AgentRequirements.model_validate(payload)

    def get_video_copywriting_agent_quality_requirements(self, user_text="", target_info=None, chat_context=None):
        context = dict(chat_context or {}) if isinstance(chat_context, dict) else {}
        raw = context.get("agent_requirements")
        if isinstance(raw, AgentRequirements):
            return self.merge_video_copywriting_user_ratio_overrides_into_requirements(
                raw,
                user_text=user_text,
                target_info=target_info,
            )
        if isinstance(raw, dict):
            try:
                return self.merge_video_copywriting_user_ratio_overrides_into_requirements(
                    raw,
                    user_text=user_text,
                    target_info=target_info,
                )
            except Exception:
                pass
        info = target_info if isinstance(target_info, dict) else {}
        if info.get("min") is not None:
            context.setdefault("word_min", info.get("min"))
        if info.get("max") is not None:
            context.setdefault("word_max", info.get("max"))
        context.pop("word_exact", None)
        requirements = build_agent_requirements(
            AgentComponent.VIDEO_COPYWRITING,
            instruction=str(user_text or ""),
            context=context,
        )
        return self.merge_video_copywriting_user_ratio_overrides_into_requirements(
            requirements,
            user_text=user_text,
            target_info=target_info,
        )

    def get_video_copywriting_verified_dialogue_lines(self, chat_context=None, max_items=180):
        context = chat_context if isinstance(chat_context, dict) else {}
        evidence = context.get("dialogue_evidence") or []
        if not evidence and hasattr(self, "get_video_copywriting_dialogue_evidence"):
            try:
                evidence = self.get_video_copywriting_dialogue_evidence(context, max_items=max_items)
            except Exception:
                evidence = []
        invalid_roles = {"角色名", "说话人", "未确认", "待确认", "未知"}
        result = []
        for item in evidence or []:
            if isinstance(item, dict):
                speaker = str(item.get("speaker") or "").strip()
                dialogue = str(item.get("dialogue") or item.get("text") or "").strip()
                if not speaker or speaker in invalid_roles or not dialogue:
                    continue
                line = f"[{speaker}]{dialogue}"
            else:
                line = str(item or "").strip()
                match = re.match(r"^\[([^\]\n]{1,32})\]\s*(\S[\s\S]*)$", line)
                if not match or match.group(1).strip() in invalid_roles:
                    continue
            if line not in result:
                result.append(line)
            if len(result) >= max_items:
                return result
        return result

    def should_video_copywriting_agent_use_sentence_lines(self, user_text="", target_info=None):
        if re.search(r"每句(?:话)?一行|一句一行|一行一句|自然句一行|一个自然句一行", str(user_text or "")):
            return True
        if hasattr(self, "parse_video_copywriting_requirement_profile"):
            try:
                profile = self.parse_video_copywriting_requirement_profile(user_text, target_count=target_info)
                return bool(isinstance(profile, dict) and profile.get("sentence_per_line"))
            except Exception:
                return False
        return False

    def normalize_video_copywriting_agent_sentence_lines(self, script, user_text="", target_info=None):
        current = str(script or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not current or not self.should_video_copywriting_agent_use_sentence_lines(user_text, target_info):
            return current
        lines = []
        non_dialogue_label = re.compile(
            r"增量|逻辑|动机|伏笔|镜头|导演|人物心理|剧情|影评|观后感|金句|感悟|升华|互动|转折|铺垫|悬念|反转"
        )
        for raw_line in current.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            bracket_match = re.match(r"^\[([^\]\n]{1,40})\]\s*(.+)$", line)
            is_dialogue = False
            if hasattr(self, "is_video_copywriting_dialogue_line"):
                try:
                    is_dialogue = bool(self.is_video_copywriting_dialogue_line(line))
                except Exception:
                    is_dialogue = False
            if bracket_match and non_dialogue_label.search(str(bracket_match.group(1) or "")):
                is_dialogue = False
            if is_dialogue:
                lines.append(line)
                continue
            split_line = re.sub(r"([。！？!?]+[”’\"]?)(?=\S)", r"\1\n", line)
            lines.extend(part.strip() for part in split_line.splitlines() if part.strip())
        return "\n".join(lines).strip()

    def extract_video_copywriting_agent_final_outcome_requirements(self, chat_context=None):
        evidence_text = self.get_video_copywriting_agent_evidence_text(chat_context)
        marker = "片尾结局硬事实："
        if marker not in evidence_text:
            return []
        confirmed_roles = self.extract_video_copywriting_agent_confirmed_roles(evidence_text)
        if not confirmed_roles:
            return []
        outcome_block = evidence_text.split(marker, 1)[1].split("\n\n", 1)[0]
        outcome_kinds = (
            ("死亡", re.compile(r"(?:确认.{0,16}死亡|已经死亡|死亡|身亡|死去|丧命|离世|牺牲|盖上白布|生命逐渐流逝)")),
            ("被捕", re.compile(r"(?:被捕|落网|抓获|逮捕|伏法)")),
            ("入狱", re.compile(r"(?:入狱|判刑|服刑)")),
            ("逃脱", re.compile(r"(?:成功逃脱|逃脱成功|最终逃走|逃往)")),
            ("获救", re.compile(r"(?:获救|生还|幸存|苏醒|脱离危险)")),
        )
        latest_by_role = {}
        for line_index, raw_line in enumerate(outcome_block.splitlines()):
            line = str(raw_line or "").strip()
            if not line or line.startswith("使用规则"):
                continue
            for clause in (item.strip() for item in re.split(r"[，,。；;]\s*", line)):
                roles = [role for role in confirmed_roles if role in clause]
                match = next(
                    ((kind, pattern) for kind, pattern in outcome_kinds if pattern.search(clause)),
                    None,
                )
                if not roles or match is None:
                    continue
                kind, pattern = match
                for role in roles:
                    latest_by_role[role] = {
                        "index": line_index,
                        "kind": kind,
                        "pattern": pattern.pattern,
                        "evidence": line,
                    }
        grouped = {}
        for role, item in latest_by_role.items():
            key = (item["index"], item["kind"], item["pattern"], item["evidence"])
            grouped.setdefault(key, []).append(role)
        return [
            {"roles": roles, "kind": key[1], "pattern": key[2], "evidence": key[3]}
            for key, roles in sorted(grouped.items(), key=lambda item: item[0][0])
        ]

    def get_video_copywriting_agent_evidence_text(self, chat_context=None):
        context = chat_context if isinstance(chat_context, dict) else {}
        return str(
            context.get("writing_evidence_reference")
            or context.get("video_content_reference")
            or context.get("recognized_text")
            or ""
        )

    def extract_video_copywriting_agent_confirmed_roles(self, evidence_text):
        text = str(evidence_text or "")
        role_match = re.search(r"确认角色(?:名|/稳定身份)?\s*[:：]\s*([^\n\r]+)", text)
        if not role_match:
            return []
        roles = []
        for raw_role in re.split(r"[、,，|；;]\s*", str(role_match.group(1) or "")):
            role = re.split(r"[:：=（(]", str(raw_role or "").strip(), maxsplit=1)[0].strip()
            if role and 1 < len(role) <= 12 and role not in roles:
                roles.append(role)
        return roles

    @staticmethod
    def normalize_video_copywriting_agent_story_coverage_text(text):
        value = str(text or "").strip().lower()
        value = re.sub(r"\[[^\]\r\n]{1,40}\]", "", value)
        value = re.sub(r"\u3010[^\u3011\r\n]{1,40}\u3011", "", value)
        value = re.sub(r"^(?:\d+[\.\、]\s*)", "", value)
        return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", value)

    def build_video_copywriting_agent_story_coverage_terms(self, text):
        normalized = self.normalize_video_copywriting_agent_story_coverage_text(text)
        terms = set()

        def add_ngrams(value):
            value = self.normalize_video_copywriting_agent_story_coverage_text(value)
            if len(value) < 2:
                return
            for size in (2, 3):
                if len(value) < size:
                    continue
                for index in range(0, len(value) - size + 1):
                    terms.add(value[index:index + size])

        if len(normalized) < 2:
            return terms
        add_ngrams(normalized)
        raw_text = str(text or "")
        alias_rules = (
            (r"脱衣|解开上衣|解开衣服|上衣", "脱衣动作"),
            (r"穿衣|穿好衣服|穿好衣", "穿衣离开"),
            (r"对峙|僵住|僵到|僵持|逼近|面对|当着.{0,12}面|气氛.{0,8}绷|往后退|质问", "两人对峙"),
            (r"卫生巾|卫生用品|卫生棉|护垫", "卫生用品止血"),
            (r"伤口|创口|腹部|肚子|侧腹|腰侧", "侧腹伤口"),
            (r"止血|包扎|按住|按在|贴上|贴住|处理伤口", "按住伤口止血"),
        )
        for pattern, alias in alias_rules:
            if re.search(pattern, raw_text):
                add_ngrams(alias)
        return terms

    @staticmethod
    def extract_video_copywriting_agent_evidence_section(evidence_text, heading):
        text = str(evidence_text or "")
        heading = str(heading or "")
        if not text or not heading:
            return ""
        index = text.find(heading)
        if index < 0:
            return ""
        return text[index + len(heading):].split("\n\n", 1)[0].strip()

    @staticmethod
    def clean_video_copywriting_agent_story_requirement_piece(text):
        value = str(text or "").strip()
        value = re.sub(r"^\s*\d+[\.\、]\s*", "", value)
        value = re.sub(r"\[[^\]\r\n]{1,40}\]", "", value)
        value = re.sub(r"^(?:段落主线|剧情顺序|事实|画面|旁白|对白|事件|节点)\s*[:：]\s*", "", value)
        value = re.sub(r"^(?:使用规则|注意|提示)\s*[:：].*$", "", value)
        return re.sub(r"\s+", "", value).strip("。；;，,、：:")

    def is_video_copywriting_agent_key_story_requirement(self, piece, confirmed_roles=None):
        text = self.clean_video_copywriting_agent_story_requirement_piece(piece)
        normalized = self.normalize_video_copywriting_agent_story_coverage_text(text)
        if len(normalized) < 6 or len(normalized) > 90:
            return False
        if _STORY_COVERAGE_LOW_INFO_PATTERN.fullmatch(text):
            return False
        if re.search(r"使用规则|不得|禁止|只用于|不要|无需|无法确认|未确认|不确定|低信息", text):
            return False
        if not _STORY_COVERAGE_ACTION_PATTERN.search(text):
            return False
        roles = [str(role or "").strip() for role in (confirmed_roles or []) if str(role or "").strip()]
        if roles and any(role in text for role in roles):
            return True
        return bool(_STORY_COVERAGE_CONCRETE_PATTERN.search(text))

    def extract_video_copywriting_agent_key_story_requirements(self, chat_context=None, max_items=10):
        evidence_text = self.get_video_copywriting_agent_evidence_text(chat_context)
        if not evidence_text.strip():
            return []
        confirmed_roles = self.extract_video_copywriting_agent_confirmed_roles(evidence_text)
        candidates = []

        def add_candidate(piece, source, line_index):
            text = self.clean_video_copywriting_agent_story_requirement_piece(piece)
            if not self.is_video_copywriting_agent_key_story_requirement(text, confirmed_roles):
                return
            normalized = self.normalize_video_copywriting_agent_story_coverage_text(text)
            if any(
                item.get("normalized") == normalized
                or (normalized and normalized in str(item.get("normalized") or ""))
                or (item.get("normalized") and str(item.get("normalized") or "") in normalized)
                for item in candidates
            ):
                return
            roles = [role for role in confirmed_roles if role in text]
            candidates.append(
                {
                    "index": len(candidates) + 1,
                    "source": source,
                    "line_index": line_index,
                    "text": text,
                    "normalized": normalized,
                    "roles": roles,
                    "actions": sorted({match.group(0) for match in _STORY_COVERAGE_ACTION_PATTERN.finditer(text)}),
                    "terms": sorted(self.build_video_copywriting_agent_story_coverage_terms(text)),
                }
            )

        high_value_block = self.extract_video_copywriting_agent_evidence_section(evidence_text, "高价值画面细节轨：")
        for line_index, raw_line in enumerate(high_value_block.splitlines()):
            line = str(raw_line or "").strip()
            if not line or line.startswith("使用规则"):
                continue
            for piece in re.split(r"[。；;]\s*", line)[:3]:
                add_candidate(piece, "高价值画面细节轨", line_index)
            if len(candidates) >= max(int(max_items or 10), 3):
                break

        main_block = self.extract_video_copywriting_agent_evidence_section(evidence_text, "电影解说主线段落表：")
        for line_index, raw_line in enumerate(main_block.splitlines()):
            line = str(raw_line or "").strip()
            if not line or line.startswith("使用规则"):
                continue
            order_part = line.split("剧情顺序：", 1)[1] if "剧情顺序：" in line else line
            for piece in re.split(r"\s*(?:->|→|=>|；|;)\s*", order_part):
                add_candidate(piece, "电影解说主线段落表", line_index)

        if len(candidates) < 3:
            for heading in ("剧情事实核验轨：", "写作事件细节轨：", "同桶原始连续证据轨：", "证据因果诊断："):
                block = self.extract_video_copywriting_agent_evidence_section(evidence_text, heading)
                for line_index, raw_line in enumerate(block.splitlines()):
                    line = str(raw_line or "").strip()
                    if not line or line.startswith("使用规则"):
                        continue
                    for piece in re.split(r"[。；;]\s*", line)[:3]:
                        add_candidate(piece, heading.rstrip("："), line_index)
                    if len(candidates) >= max(int(max_items or 10), 3):
                        break
                if len(candidates) >= 3:
                    break

        if len(candidates) <= int(max_items or 10):
            return candidates
        limit = max(int(max_items or 10), 3)
        selected_indexes = {0, len(candidates) - 1}
        if limit > 2:
            step = (len(candidates) - 1) / float(limit - 1)
            for index in range(limit):
                selected_indexes.add(round(index * step))
        selected = [candidates[index] for index in sorted(selected_indexes) if 0 <= index < len(candidates)]
        return selected[:limit]

    def split_video_copywriting_agent_story_script_segments(self, script):
        current = str(script or "").replace("\r\n", "\n").replace("\r", "\n").strip()
        segments = []
        for raw_line in current.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            pieces = [line] if len(line) <= 180 else [
                piece.strip()
                for piece in re.split(r"(?<=[。！？!?；;])", line)
                if piece and piece.strip()
            ]
            for piece in pieces:
                normalized = self.normalize_video_copywriting_agent_story_coverage_text(piece)
                if not normalized:
                    continue
                segments.append(
                    {
                        "index": len(segments),
                        "text": piece,
                        "normalized": normalized,
                        "terms": self.build_video_copywriting_agent_story_coverage_terms(piece),
                    }
                )
        return segments

    def match_video_copywriting_agent_story_requirement(self, requirement, script_segments):
        event_norm = str(requirement.get("normalized") or "")
        event_terms = set(requirement.get("terms") or [])
        if not event_norm or not event_terms:
            return None
        role_norms = [
            self.normalize_video_copywriting_agent_story_coverage_text(role)
            for role in requirement.get("roles") or []
            if self.normalize_video_copywriting_agent_story_coverage_text(role)
        ]
        actions = [str(action or "") for action in requirement.get("actions") or [] if str(action or "").strip()]
        objects = [match.group(0) for match in _STORY_COVERAGE_CONCRETE_PATTERN.finditer(str(requirement.get("text") or ""))]
        segment_by_index = {
            int(segment.get("index", 0) or 0): segment
            for segment in (script_segments or [])
            if isinstance(segment, dict)
        }

        def single_action_hit(segment_text, action):
            text = str(segment_text or "")
            if action in text:
                return True
            if action == "对峙" and re.search(r"对峙|僵住|僵到|僵持|逼近|面对|当着.{0,12}面|气氛.{0,8}绷|往后退|质问", text):
                return True
            if action == "脱衣" and re.search(r"脱衣|解开上衣|解开衣服|上衣", text):
                return True
            if action == "穿衣" and re.search(r"穿衣|穿好衣服|穿好衣", text):
                return True
            if action in {"止血", "包扎", "处理伤口"} and re.search(r"止血|包扎|处理伤口|处理创口", text):
                return True
            if action in {"按住", "按在", "贴上", "贴住"} and re.search(r"按住|按在|贴上|贴住|压住|捂住", text):
                return True
            if action in {"撕开", "拆开"} and re.search(r"撕开|拆开|打开", text):
                return True
            if action in {"翻找", "拿出"} and re.search(r"翻找|拿出|取出", text):
                return True
            if action.startswith("藏") and "藏" in text:
                return True
            if action in {"抓获", "抓住"} and "抓" in text:
                return True
            if action in {"逃脱", "逃走"} and "逃" in text:
                return True
            return not actions

        def action_hit(segment_text):
            if not actions:
                return True
            return any(single_action_hit(segment_text, action) for action in actions)

        def single_object_hit(segment_text, obj):
            text = str(segment_text or "")
            obj = str(obj or "")
            if not obj:
                return True
            if obj in text:
                return True
            if obj in {"卫生巾", "卫生用品", "卫生棉", "护垫"}:
                return bool(re.search(r"卫生(?:巾|用品|棉)|护垫", text))
            if obj in {"伤口", "创口", "腹部", "肚子", "侧腹", "腰侧"}:
                return bool(re.search(r"(?:侧腹|腹部|肚子|腰侧|伤口|创口)", text))
            if obj in {"纱布", "绷带", "创可贴", "纸巾", "毛巾"}:
                return bool(re.search(r"纱布|绷带|创可贴|纸巾|毛巾", text))
            if obj in {"血迹", "流血"}:
                return bool(re.search(r"血迹|流血|出血|满身是血|大片血", text))
            return False

        def object_hit(segment_text):
            if not objects:
                return True
            return any(single_object_hit(segment_text, obj) for obj in objects)

        def required_actions_hit(segment_text):
            if not actions:
                return True
            return all(single_action_hit(segment_text, action) for action in actions)

        def role_context_ok(segment):
            if not role_norms:
                return True
            index = int(segment.get("index", 0) or 0)
            windows = [segment]
            for near_index in (index - 1, index + 1):
                near = segment_by_index.get(near_index)
                if near:
                    windows.append(near)
            return any(
                role and role in str(item.get("normalized") or "")
                for item in windows
                for role in role_norms
            )

        def segment_window(segment):
            index = int(segment.get("index", 0) or 0)
            parts = []
            line_parts = []
            for near_index in (index - 1, index, index + 1):
                near = segment_by_index.get(near_index)
                if near:
                    text = str(near.get("text") or "")
                    parts.append(text)
                    line_parts.append(text)
            text = " ".join(part for part in parts if part)
            return {
                "text": text,
                "lines": line_parts,
                "normalized": self.normalize_video_copywriting_agent_story_coverage_text(text),
                "terms": self.build_video_copywriting_agent_story_coverage_terms(text),
            }

        def action_object_same_line_ok(lines):
            if not objects:
                return True
            for line in lines or []:
                if action_hit(line) and object_hit(line):
                    return True
            return False

        best = None
        for segment in script_segments or []:
            segment_norm = str(segment.get("normalized") or "")
            if not segment_norm:
                continue
            window = segment_window(segment)
            window_norm = str(window.get("normalized") or "")
            if event_norm and (event_norm in segment_norm or event_norm in window_norm):
                return {"segment": segment, "score": 1.0, "coverage": 1.0}
            segment_terms = set(segment.get("terms") or [])
            window_terms = set(window.get("terms") or [])
            coverage = len(event_terms & segment_terms) / max(len(event_terms), 1)
            window_coverage = len(event_terms & window_terms) / max(len(event_terms), 1)
            role_ok = not role_norms or any(role and role in segment_norm for role in role_norms)
            context_role_ok = role_ok or role_context_ok(segment)
            window_role_ok = not role_norms or any(role and role in window_norm for role in role_norms)
            action_ok = action_hit(segment.get("text"))
            window_action_ok = action_ok or action_hit(window.get("text"))
            required_action_ok = required_actions_hit(segment.get("text"))
            window_required_action_ok = required_action_ok or required_actions_hit(window.get("text"))
            object_ok = object_hit(segment.get("text"))
            window_object_ok = object_hit(window.get("text"))
            window_action_object_ok = action_object_same_line_ok(window.get("lines") or [])
            score = max(coverage, window_coverage) + (0.12 if role_ok or window_role_ok else 0.0) + (0.12 if window_action_ok else 0.0)
            if best is None or score > best.get("score", 0.0):
                best = {"segment": segment, "score": score, "coverage": max(coverage, window_coverage)}
            if role_ok and required_action_ok and coverage >= 0.36:
                return {"segment": segment, "score": score, "coverage": coverage}
            if context_role_ok and required_action_ok and object_ok and coverage >= 0.24:
                return {"segment": segment, "score": score, "coverage": coverage}
            if required_action_ok and coverage >= 0.56:
                return {"segment": segment, "score": score, "coverage": coverage}
            if (
                window_role_ok
                and window_required_action_ok
                and window_object_ok
                and window_action_object_ok
                and window_coverage >= 0.24
            ):
                return {"segment": segment, "score": score, "coverage": window_coverage}
            if window_required_action_ok and window_coverage >= 0.56:
                return {"segment": segment, "score": score, "coverage": window_coverage}
        if best and best.get("score", 0.0) >= 0.82:
            return best
        return None

    def collect_video_copywriting_agent_story_coverage_issues(self, script, chat_context=None):
        current = str(script or "").strip()
        issue_messages = []
        issue_locations = []
        expected_parts = []
        actual_parts = []
        repair_parts = []

        requirements = self.extract_video_copywriting_agent_final_outcome_requirements(chat_context)
        tail_size = max(3600, int(len(current) * 0.45))
        script_tail = current[-tail_size:]
        missing = []
        for requirement in requirements:
            roles = [str(role or "").strip() for role in requirement.get("roles") or [] if str(role or "").strip()]
            try:
                outcome_pattern = re.compile(str(requirement.get("pattern") or ""))
            except re.error:
                continue
            satisfied = False
            for match in outcome_pattern.finditer(script_tail):
                window = script_tail[max(0, match.start() - 220):min(len(script_tail), match.end() + 220)]
                if roles and all(role in window for role in roles):
                    satisfied = True
                    break
            if not satisfied:
                missing.append(requirement)
        if missing:
            expected_parts.append(
                "片尾：" + "；".join(
                    f"{'、'.join(item.get('roles') or [])}明确{item.get('kind')}" for item in missing[:4]
                )
            )
            evidence = "；".join(str(item.get("evidence") or "")[:180] for item in missing[:3])
            roles = list(dict.fromkeys(role for item in missing for role in item.get("roles") or []))
            issue_messages.append("片尾明确人物结局没有写实")
            issue_locations.append("终局收束：" + "、".join(roles))
            actual_parts.append("片尾证据未覆盖：" + evidence)
            repair_parts.append("只在终局对应位置明确补回人物最终状态，不改前文，不新增证据之外的结局。")

        key_requirements = self.extract_video_copywriting_agent_key_story_requirements(chat_context)
        if key_requirements:
            script_segments = self.split_video_copywriting_agent_story_script_segments(current)
            missing_events = []
            matched = []
            for requirement in key_requirements:
                match = self.match_video_copywriting_agent_story_requirement(requirement, script_segments)
                if not match:
                    missing_events.append(requirement)
                    continue
                segment = match.get("segment") or {}
                matched.append((requirement, int(segment.get("index", 0) or 0)))
            order_breaks = []
            last_position = -1
            for requirement, position in matched:
                if last_position >= 0 and position + 1 < last_position:
                    order_breaks.append(requirement)
                last_position = max(last_position, position)
            if missing_events:
                issue_messages.append("关键剧情节点没有写实")
                issue_locations.append(
                    "主线缺口：" + "；".join(str(item.get("text") or "")[:42] for item in missing_events[:4])
                )
                expected_parts.append(
                    "主线节点：" + "；".join(str(item.get("text") or "")[:70] for item in missing_events[:6])
                )
                actual_parts.append("正文没有稳定命中这些证据节点，可能跳过了人物行动、线索或直接后果。")
                repair_parts.append("按证据主线顺序把缺失节点补回对应位置，只写证据中已有的人物、动作、线索和后果。")
            elif len(matched) >= 4 and order_breaks:
                issue_messages.append("关键剧情节点顺序与证据主线不一致")
                issue_locations.append(
                    "主线顺序：" + "；".join(str(item.get("text") or "")[:42] for item in order_breaks[:3])
                )
                expected_parts.append("按电影解说主线段落表的时间顺序推进")
                actual_parts.append("正文覆盖了关键节点，但部分节点出现在证据顺序之前。")
                repair_parts.append("只调整相关句子位置或承接关系，不改事实、不新增剧情。")

        if not issue_messages:
            return []
        if issue_messages == ["片尾明确人物结局没有写实"]:
            message = issue_messages[0]
        elif any("片尾" in item for item in issue_messages):
            message = "关键剧情和片尾结局没有写实"
        else:
            message = issue_messages[0]
        return [
            QualityIssue(
                code="story_coverage",
                message=message,
                severity="error",
                location="；".join(dict.fromkeys(part for part in issue_locations if part))[:500],
                expected="；".join(dict.fromkeys(part for part in expected_parts if part))[:800],
                actual="；".join(dict.fromkeys(part for part in actual_parts if part))[:800],
                repair_action="；".join(dict.fromkeys(part for part in repair_parts if part))[:800],
            )
        ]

    def build_video_copywriting_agent_repair_evidence_reference(self, evidence_text, issue_codes=None):
        text = str(evidence_text or "").strip()
        if not text:
            return ""
        issue_codes = {str(code or "").strip() for code in (issue_codes or []) if str(code or "").strip()}
        if "story_coverage" in issue_codes:
            return text
        sections = []

        def add_section(heading, limit):
            index = text.find(heading)
            if index < 0:
                return
            section = text[index:].split("\n\n", 1)[0].strip()
            if section and section not in sections:
                sections.append(section[:limit])

        header_lines = [
            line for line in text.splitlines()
            if str(line or "").strip().startswith(("确认角色/稳定身份", "确认角色别名", "角色名统一规则"))
        ]
        if header_lines:
            sections.append("\n".join(header_lines[:6])[:3000])
        add_section("电影解说主线段落表：", 11000)
        if "story_coverage" in issue_codes:
            add_section("剧情事实核验轨：", 4500)
        elif "word_count" in issue_codes or "length" in issue_codes:
            add_section("证据因果诊断：", 3500)
        compact = "\n\n".join(section for section in sections if section).strip()
        if compact:
            return compact[:22000]
        if len(text) <= 16000:
            return text
        return (text[:11000].rstrip() + "\n\n" + text[-5000:].lstrip()).strip()

    def collect_video_copywriting_agent_format_issues(self, script, chat_context=None, user_text="", target_info=None):
        current = str(script or "").replace("\r\n", "\n").strip()
        if not current:
            return [QualityIssue(
                code="format", message="模型没有返回可交付正文", severity="error",
                location="全文", expected="输出完整电影解说正文", actual="正文为空",
                repair_action="重新生成当前任务，不交付空结果。",
            )]
        verified_roles = set()
        for line in self.get_video_copywriting_verified_dialogue_lines(chat_context, max_items=500):
            match = re.match(r"^\[([^\]\n]{1,32})\]", line)
            if match:
                verified_roles.add(match.group(1).strip())
        invalid_roles = {"角色名", "说话人", "未确认", "待确认", "未知"}
        sentence_lines = self.should_video_copywriting_agent_use_sentence_lines(user_text, target_info)
        invalid_samples = []
        for raw_line in current.splitlines():
            line = str(raw_line or "").strip()
            if not line:
                continue
            bracket_match = re.match(r"^\[([^\]\n]{1,40})\](.*)$", line)
            if bracket_match:
                role = str(bracket_match.group(1) or "").strip()
                body = str(bracket_match.group(2) or "").strip()
                if role in invalid_roles or not body or re.match(r"^[：:]", body):
                    invalid_samples.append(line[:140])
                elif re.search(r"[（(](?:低声|小声|轻声|哭腔|怒吼|大喊|叹气|哽咽)[）)]", role + body[:24]):
                    invalid_samples.append(line[:140])
            elif re.match(r"^(?:原片对话|原声对白|原片对白)\s*[：:]", line):
                invalid_samples.append(line[:140])
            else:
                colon_match = re.match(r"^([^：:\s]{1,16})\s*[：:]\s*(\S.+)$", line)
                if colon_match and colon_match.group(1).strip() in verified_roles:
                    invalid_samples.append(line[:140])
                elif sentence_lines and len(re.findall(r"[。！？!?]+[”’\"]?", line)) > 1:
                    invalid_samples.append(line[:140])
            if len(invalid_samples) >= 5:
                break
        if re.search(r"<<<(?:SHUYING|END_SHUYING)|<\/?(?:shuying_final_script|final_script)>|^```", current, flags=re.I | re.M):
            invalid_samples.append("正文含模型内部结构标记")
        if not invalid_samples:
            return []
        return [QualityIssue(
            code="format", message="对白或正文格式不符合可直接交付要求", severity="error",
            location="；".join(invalid_samples[:3]),
            expected="对白统一使用 [角色名]台词；按用户要求一句一行；正文不含内部结构标记",
            actual="检测到错误对白格式、挤行或内部标记",
            repair_action="只修正列出的位置，不改正确剧情、角色名和真实对白原句。",
        )]

    def build_video_copywriting_agent_quality_payload(
        self, script, *, user_text="", target_info=None, chat_context=None, model_metrics=None, repair_rounds=0,
    ):
        current, inline_metrics = self.split_video_copywriting_agent_visible_script_and_metrics(script)
        context = chat_context if isinstance(chat_context, dict) else {}
        if False:  # Legacy flags must never bypass the V2 quality contract.
            try:
                word_count = int(self.count_video_copywriting_script_chars_by_generation_rules(
                    current, user_text=user_text, target_info=target_info,
                ) or 0)
            except Exception:
                word_count = int(self.count_video_copywriting_script_chars(current) or 0)
            metrics = merge_script_metrics(
                context.get("agent_ai_metrics"),
                context.get("agent_quality_payload"),
                inline_metrics,
                {
                    "word_count": word_count,
                    "effective_word_count": word_count,
                    "body_word_count": word_count,
                },
            )
            payload = dict(context.get("agent_quality_payload") or {})
            payload.update({
                "text": current,
                "word_count": word_count,
                "effective_word_count": word_count,
                "body_word_count": word_count,
                "metrics": dict(metrics),
                "ai_metrics": dict(metrics),
                "quality_issues": list(payload.get("quality_issues") or []),
                "source": payload.get("source") or "video_recognition_single_pass_no_blocking_quality_gate",
                "ratio_metrics_required": bool(payload.get("ratio_metrics_required", False)),
            })
            context["agent_ai_metrics"] = dict(metrics)
            context["agent_quality_payload"] = dict(payload)
            self.video_copywriting_active_chat_context = dict(context)
            self.video_copywriting_last_script_quality_review = dict(payload.get("quality_review") or {})
            self.append_backend_log(
                "视频识别文案一次成稿已跳过统一质检阻断器；质量和占比仅作交付提醒，不拦截、不补写、不二次生成。"
            )
            return payload
        metrics = merge_script_metrics(
            context.get("agent_ai_metrics"),
            context.get("agent_quality_payload"),
            inline_metrics,
            model_metrics,
        )
        try:
            word_count = int(self.count_video_copywriting_script_chars_by_generation_rules(
                current, user_text=user_text, target_info=target_info,
            ) or 0)
        except Exception:
            word_count = int(self.count_video_copywriting_script_chars(current) or 0)
        stats = self.get_video_recognition_script_quality_review_stats(
            current, user_text=user_text, target_info=target_info, chat_context=context,
        )
        issues = self.collect_video_copywriting_agent_format_issues(
            current, context, user_text=user_text, target_info=target_info,
        )
        issues.extend(self.collect_video_copywriting_agent_story_coverage_issues(current, context))
        increment_review = context.get("video_recognition_script_quality_review") or context.get("quality_review") or {}
        ratio_contract = context.get("ratio_contract") if isinstance(context.get("ratio_contract"), dict) else {}
        ratio_increment = ratio_contract.get("increment_ratio") if isinstance(ratio_contract, dict) else None
        increment_requested = bool(
            re.search(r"(增量|信息占比|语义占比|深度解析|作者感悟|个人感悟)", str(user_text or ""))
            or (isinstance(ratio_increment, dict) and ratio_increment)
        )
        if isinstance(increment_review, dict):
            if increment_requested and increment_review.get("increment_type_coverage_passed") is False:
                issues.append(QualityIssue(
                    code="increment_type_coverage",
                    message="全文增量未通过四种不同类型和作者个人感悟的可追溯审核",
                    severity="error",
                    location="增量类型覆盖审计",
                    expected="至少四种不同类型；含作者个人感悟；每类可定位到具体旁白、剧情锚点和证据",
                    actual="独立审计的类型覆盖不完整、重复计数或缺少可追溯证据",
                    repair_action="围绕已发生剧情补足缺失理解类型，解释后立即回到下一项剧情；不要硬插知识卡。",
                ))
            try:
                naturalness_score = float(increment_review.get("integration_naturalness_score"))
            except (TypeError, ValueError):
                naturalness_score = None
            if increment_requested and naturalness_score is not None and naturalness_score < 75.0:
                issues.append(QualityIssue(
                    code="increment_naturalness",
                    message=f"增量自然融入分 {naturalness_score:.0f} 低于 75",
                    severity="error",
                    location="增量自然融入审计",
                    expected="剧情锚点触发解读，解读后及时回到下一项剧情事实",
                    actual="存在脱离剧情的知识卡、硬插分析或万能感悟",
                    repair_action="将增量改为贴住当前动作、台词或视听证据的一两句解释，并接回下一拍剧情。",
                ))
        unmatched = stats.get("dialogue_unmatched_count")
        if unmatched:
            samples = [str(item or "").strip() for item in stats.get("dialogue_unmatched_sample") or [] if str(item or "").strip()]
            issues.append(QualityIssue(
                code="dialogue_evidence", message=f"检测到 {int(unmatched)} 条对白不在当前证据池",
                severity="error", location="；".join(samples[:3]) or "原片对白行",
                expected="每一条 [角色名]台词都逐句命中当前电影对白证据",
                actual=f"{int(unmatched)} 条未命中",
                repair_action="证据有同一句正确角色时原样校正角色；否则改成普通旁白或删除，不得新编台词。",
            ))
        similarity = None
        source = str(context.get("source_text") or context.get("current_script") or "").strip()
        if source and hasattr(self, "calculate_wash_similarity"):
            try:
                similarity = float(self.calculate_wash_similarity(source, current))
            except Exception:
                similarity = None
        payload = {
            "text": current,
            "word_count": word_count,
            "effective_word_count": word_count,
            "word_tolerance": self.video_copywriting_exact_word_tolerance(target_info),
            "increment_ratio": metrics.get("increment_ratio"),
            "dialogue_ratio": metrics.get("dialogue_ratio"),
            "source_dialogue_ratio": metrics.get("source_dialogue_ratio"),
            "ratio_metrics_required": bool(context.get("ratio_metrics_required", True)),
            "ai_metrics": metrics,
            "repair_rounds": int(repair_rounds or 0),
            "quality_issues": [item.model_dump(mode="json") for item in issues],
            "dialogue_evidence_matched": stats.get("dialogue_matched_count"),
            "dialogue_evidence_unmatched": stats.get("dialogue_unmatched_count"),
        }
        if isinstance(increment_review, dict):
            payload["quality_review"] = dict(increment_review)
            payload["increment_type_coverage"] = list(
                increment_review.get("increment_type_coverage") or []
            )
            payload["increment_type_coverage_passed"] = increment_review.get(
                "increment_type_coverage_passed"
            )
            payload["integration_naturalness_score"] = increment_review.get(
                "integration_naturalness_score"
            )
        if similarity is not None:
            payload["similarity"] = similarity
        return payload

    def review_video_copywriting_agent_quality(self, payload, *, user_text="", target_info=None, chat_context=None):
        requirements = self.get_video_copywriting_agent_quality_requirements(
            user_text=user_text, target_info=target_info, chat_context=chat_context,
        )
        runtime = getattr(self, "agent_runtime", None)
        quality_agent = getattr(getattr(runtime, "supervisor", None), "quality_agent", None) or QualityReviewAgent()
        return quality_agent.review(
            AgentComponent.VIDEO_COPYWRITING, True, payload, requirements=requirements,
        )

    def run_video_copywriting_agent_quality_gate(
        self, task_id, script, *, user_text="", target_info=None, chat_context=None,
        model_candidates=None, used_model="", max_repair_rounds=2,
    ):
        script, inline_metrics = self.split_video_copywriting_agent_visible_script_and_metrics(script)
        context = chat_context if isinstance(chat_context, dict) else {}
        if False:  # Legacy flags must never bypass the V2 quality contract.
            current = str(script or "").replace("\r\n", "\n").replace("\r", "\n").strip()
            if not current:
                raise RuntimeError("模型没有返回可用正文，请重新生成。")
            metrics = merge_script_metrics(
                context.get("agent_ai_metrics"),
                context.get("agent_quality_payload"),
                inline_metrics,
            )
            try:
                word_count = int(self.count_video_copywriting_script_chars(current) or 0)
            except Exception:
                word_count = len(current)
            payload = dict(context.get("agent_quality_payload") or {})
            payload.update(
                {
                    "text": current,
                    "word_count": word_count,
                    "effective_word_count": word_count,
                    "body_word_count": word_count,
                    "metrics": dict(metrics),
                    "ai_metrics": dict(metrics),
                    "source": payload.get("source") or "video_recognition_single_pass_skip_gate",
                    "ratio_metrics_required": bool(context.get("ratio_metrics_required", False)),
                }
            )
            context["agent_ai_metrics"] = dict(metrics)
            context["agent_quality_payload"] = dict(payload)
            self.video_copywriting_active_chat_context = dict(context)
            self.append_backend_log(
                "视频识别文案一次成稿已跳过统一质检阻断器；质量和占比仅作交付提醒，不拦截、不补写、不二次生成。"
            )
            return current, used_model, payload, None
        current = self.normalize_video_copywriting_agent_sentence_lines(
            script, user_text=user_text, target_info=target_info,
        )
        if not current:
            raise RuntimeError("模型没有返回可用正文，请重新生成。")
        context = chat_context if isinstance(chat_context, dict) else {}
        metrics = merge_script_metrics(
            context.get("agent_ai_metrics"),
            context.get("agent_quality_payload"),
            inline_metrics,
        )
        if False:  # Legacy flags must never bypass the V2 quality contract.
            try:
                word_count = int(self.count_video_copywriting_script_chars(current) or 0)
            except Exception:
                word_count = len(str(current or "").strip())
            payload = dict(context.get("agent_quality_payload") or {})
            payload.update(
                {
                    "text": current,
                    "word_count": word_count,
                    "effective_word_count": word_count,
                    "body_word_count": word_count,
                    "metrics": dict(metrics),
                    "ai_metrics": dict(metrics),
                    "source": payload.get("source") or "video_recognition_single_pass_skip_gate",
                    "ratio_metrics_required": bool(context.get("ratio_metrics_required", False)),
                }
            )
            context["agent_ai_metrics"] = dict(metrics)
            context["agent_quality_payload"] = dict(payload)
            self.video_copywriting_active_chat_context = dict(context)
            self.append_backend_log(
                "视频识别文案一次成稿已跳过统一质检阻断器；质量和占比仅作交付提醒，不拦截、不补写、不二次生成。"
            )
            return current, used_model, payload, None
        payload = self.build_video_copywriting_agent_quality_payload(
            current, user_text=user_text, target_info=target_info, chat_context=context,
            model_metrics=metrics, repair_rounds=0,
        )
        if False:  # Legacy flags must never bypass the V2 quality contract.
            return current, used_model, payload, None
        inline_payload = dict(context.get("agent_quality_payload") or {})
        if inline_payload.get("quality_review"):
            payload["quality_review"] = inline_payload.get("quality_review")
        payload["source"] = inline_payload.get("source") or payload.get("source") or "single_pass_generation"
        if inline_payload.get("ratio_metrics_required") is not None:
            payload["ratio_metrics_required"] = bool(inline_payload.get("ratio_metrics_required"))
        report = self.review_video_copywriting_agent_quality(
            payload, user_text=user_text, target_info=target_info, chat_context=context,
        )
        context["agent_ai_metrics"] = dict(metrics)
        context["agent_quality_payload"] = dict(payload)
        context["agent_quality_report"] = report.model_dump(mode="json")
        self.video_copywriting_active_chat_context = dict(context)
        self.video_copywriting_last_script_quality_review = report.model_dump(mode="json")
        if report.passed:
            self.append_backend_log(
                f"视频文案一次性首稿验收通过：有效正文 {payload.get('effective_word_count', 0)} 字。"
            )
        else:
            labels = "、".join(dict.fromkeys(issue.code for issue in report.issues if issue.severity == "error"))
            self.append_backend_log(
                f"视频文案一次性首稿质量提醒：{labels or '硬项提醒'}；"
                "正文已交付，未命中项只做记录，不补写、不定点修复、不二次调用模型。",
                level="WARN",
            )
        _ = model_candidates, max_repair_rounds
        return current, used_model, payload, report

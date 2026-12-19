# -*- coding: utf-8 -*-
"""Public learning V2 card building and sanitizing for data feedback."""

from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import datetime
from typing import Any

from shuying_app.features.data_feedback import cloud_learning_deps as deps


MOVIE_COMMENTARY_GENRES = {
    "犯罪悬疑": ("凶手", "案件", "警察", "侦探", "尸体", "证据", "真相", "反转", "悬疑", "嫌疑", "绑架", "谋杀"),
    "惊悚恐怖": ("恐怖", "惊悚", "鬼", "怪物", "诅咒", "密室", "逃不出去", "噩梦", "血", "灵异", "尖叫"),
    "灾难逃生": ("灾难", "逃生", "坍塌", "爆炸", "海啸", "地震", "末日", "空难", "洪水", "求生", "救援"),
    "科幻设定": ("科幻", "外星", "穿越", "时间", "机器人", "AI", "克隆", "平行世界", "实验", "宇宙", "未来"),
    "亲情家庭": ("母亲", "父亲", "孩子", "女儿", "儿子", "家人", "家庭", "亲情", "团圆", "父母", "老人"),
    "爱情伦理": ("爱情", "恋人", "出轨", "婚姻", "丈夫", "妻子", "情人", "背叛", "伦理", "离婚"),
    "战争历史": ("战争", "士兵", "战场", "军队", "历史", "敌人", "牺牲", "抗战", "将军", "撤退"),
    "动作复仇": ("复仇", "杀手", "格斗", "追杀", "枪", "拳", "动作", "黑帮", "爆打", "救人", "特工"),
    "社会现实": ("现实", "穷", "社会", "老板", "工厂", "金钱", "骗局", "阶层", "打工", "学校", "人性"),
    "短剧爽文": ("短剧", "霸总", "逆袭", "打脸", "赘婿", "豪门", "爽文", "重生", "系统", "复仇归来"),
}

OPENING_SIGNALS = ("开头", "一开始", "没想到", "谁也想不到", "刚开始", "第一幕", "上来")
REVERSAL_SIGNALS = ("反转", "真相", "没想到", "原来", "其实", "直到", "结果", "殊不知")
TENSION_SIGNALS = ("危险", "崩溃", "死亡", "追杀", "逃", "爆炸", "威胁", "秘密", "怀疑", "绝望")
ENDING_SIGNALS = ("结尾", "最后", "最终", "真相大白", "故事结束", "多年后", "片尾")


class DataFeedbackCloudLearningPayloadMixin:
    def build_anonymous_data_feedback_cloud_payload(self, entry, account_name=None, reason=""):
        """Compatibility name kept; it now builds a full public-learning V2 card."""

        return self.build_data_feedback_public_learning_card_v2(entry, account_name=account_name, reason=reason)

    def build_data_feedback_public_learning_card_v2(self, entry, account_name=None, reason=""):
        if not isinstance(entry, dict):
            return {}
        script = self.sanitize_data_feedback_cloud_text(entry.get("script") or "")
        if not script.strip():
            return {}

        device_hash = self._cloud_learning_hash(self._safe_get_local_device_id())
        normalized_account = deps.normalize_data_feedback_account_name(account_name or entry.get("account_name") or "")
        account_hash = self._cloud_learning_hash(f"{device_hash}|{normalized_account}")
        script_digest = str(entry.get("script_digest") or self.get_data_feedback_digest(script)).strip()
        structure = self.build_data_feedback_script_structure(script)
        genre = self.detect_movie_commentary_genre(script, entry)
        sections = self.split_cloud_learning_sections(script)
        created_at = datetime.now().isoformat(timespec="seconds")
        source_name = self.sanitize_data_feedback_cloud_text(entry.get("source") or "").strip()[:160]
        source_kind = str(entry.get("source_kind") or entry.get("sourceKind") or "data_feedback").strip()[:80]
        title = self.sanitize_data_feedback_cloud_text(
            entry.get("title") or entry.get("movie_name") or source_name or "完整文案"
        )
        title = re.sub(r"\s+", " ", title).strip()[:160]

        return {
            "cardVersion": "2.0",
            "cardId": f"df_{script_digest[:24]}",
            "client": "shuying_desktop",
            "event": "data_feedback_public_learning_v2",
            "collectedAt": created_at,
            "sample_id": str(entry.get("id") or script_digest).strip(),
            "script_digest": script_digest,
            "reason": str(reason or "saved_feedback").strip(),
            "title": title,
            "source": {"type": source_kind, "name": source_name or source_kind},
            "userHash": device_hash,
            "accountHash": account_hash,
            "sourceMeta": {
                "source": str(entry.get("source") or "").strip(),
                "mediaType": str(entry.get("media_type") or entry.get("mediaType") or "").strip(),
                "movieNameHash": self._cloud_learning_hash(entry.get("movie_name") or ""),
                "dataAge": str(entry.get("data_age") or "").strip(),
                "dataAgeDetail": self.sanitize_data_feedback_cloud_text(entry.get("data_age_detail") or "")[:120],
            },
            "genre": genre,
            "performanceLearning": self.build_cloud_learning_performance(entry),
            "scriptStructure": structure,
            "fullStructure": {
                "opening": self.profile_cloud_learning_section("opening", sections["opening"]),
                "plot": self.profile_cloud_learning_section("plot", sections["plot"]),
                "ending": self.profile_cloud_learning_section("ending", sections["ending"]),
                "lineCount": structure["line_count"],
                "paragraphCount": structure["paragraph_count"],
                "charCount": len(script),
                "analysisCoverage": "full_raw_script_stored_and_rule_profiled",
            },
            "deepLearning": self.build_cloud_learning_deep_analysis(script, sections, genre),
            "narrativeMechanics": self.build_cloud_learning_narrative_mechanics(script, sections),
            "transferRules": self.build_cloud_learning_transfer_rules(genre),
            "originalityProtection": {
                "learn": ["结构", "节奏", "反转位置", "情绪递进", "信息释放方式", "数据表现"],
                "doNotReuse": ["原句", "专属比喻", "连续三句以上表达顺序", "人物专名组合风格", "口头禅"],
                "publicPackRawScript": False,
            },
            "rawScript": {
                "text": script,
                "hash": hashlib.sha256(script.encode("utf-8", errors="ignore")).hexdigest(),
                "charCount": len(script),
                "lineCount": structure["line_count"],
                "publicDistribution": False,
            },
            "aiAnalysis": {
                "used": False,
                "status": "pending_background_enrichment",
            },
        }

    def enrich_data_feedback_cloud_learning_payload(self, payload):
        if not isinstance(payload, dict):
            return payload
        raw_script = payload.get("rawScript") if isinstance(payload.get("rawScript"), dict) else {}
        script = str(raw_script.get("text") or "").strip()
        if not script:
            return payload
        existing = payload.get("aiAnalysis") if isinstance(payload.get("aiAnalysis"), dict) else {}
        if existing.get("used"):
            return payload
        try:
            analysis = deps.build_cloud_learning_ai_analysis(script, payload)
        except Exception as error:
            payload["aiAnalysis"] = {"used": False, "status": "failed", "error": str(error)[:180]}
            return payload
        if not isinstance(analysis, dict) or not analysis:
            payload["aiAnalysis"] = {"used": False, "status": "empty"}
            return payload

        ai_genre = analysis.get("genre")
        if isinstance(ai_genre, dict) and str(ai_genre.get("primary") or "").strip():
            payload["genre"] = {
                **(payload.get("genre") if isinstance(payload.get("genre"), dict) else {}),
                **ai_genre,
                "autoDetected": True,
                "modelDetected": True,
            }
        for key in ("deepLearning", "fullStructure", "narrativeMechanics"):
            value = analysis.get(key)
            if isinstance(value, dict):
                current = payload.get(key) if isinstance(payload.get(key), dict) else {}
                payload[key] = {**current, "model": value}
        transfer_rules = analysis.get("transferRules")
        if isinstance(transfer_rules, list):
            payload["transferRules"] = self._merge_unique_strings(payload.get("transferRules") or [], transfer_rules, limit=18)
        payload["aiAnalysis"] = {
            "used": True,
            "status": "ok",
            "summary": str(analysis.get("summary") or "")[:500],
        }
        return payload

    def build_data_feedback_script_structure(self, script):
        lines = [line.strip() for line in str(script or "").splitlines() if line.strip()]
        dialogue_flags = [bool(re.match(r"^\[[^\]]{1,18}\].+", line)) for line in lines]
        section_indexes = self.cloud_learning_section_indexes(lines)
        return {
            "line_count": len(lines),
            "paragraph_count": len([block for block in re.split(r"\n\s*\n+", str(script or "")) if block.strip()]),
            "dialogue_positions": [index for index, flag in enumerate(dialogue_flags[:400]) if flag],
            "line_type_sequence": ["dialogue" if flag else "narration" for flag in dialogue_flags[:260]],
            "section_indexes": section_indexes,
            "avg_line_chars": round(sum(len(line) for line in lines) / max(len(lines), 1), 2),
        }

    def split_cloud_learning_sections(self, script):
        lines = [line.strip() for line in str(script or "").splitlines() if line.strip()]
        if not lines:
            return {"opening": "", "plot": "", "ending": ""}
        opening_end = max(1, min(len(lines), int(round(len(lines) * 0.16))))
        ending_start = max(opening_end, int(round(len(lines) * 0.84)))
        return {
            "opening": "\n".join(lines[:opening_end]),
            "plot": "\n".join(lines[opening_end:ending_start]) or "\n".join(lines),
            "ending": "\n".join(lines[ending_start:]) or "\n".join(lines[-opening_end:]),
        }

    def cloud_learning_section_indexes(self, lines):
        count = len(lines)
        opening_end = max(1, min(count, int(round(count * 0.16)))) if count else 0
        ending_start = max(opening_end, int(round(count * 0.84))) if count else 0
        return {
            "opening": {"start": 0, "end": opening_end},
            "plot": {"start": opening_end, "end": ending_start},
            "ending": {"start": ending_start, "end": count},
        }

    def profile_cloud_learning_section(self, name, text):
        compact = self.compact_cloud_learning_text(text)
        lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
        return {
            "name": name,
            "charCount": len(str(text or "")),
            "lineCount": len(lines),
            "dialogueLineCount": sum(1 for line in lines if re.match(r"^\[[^\]]{1,18}\].+", line)),
            "questionCount": len(re.findall(r"[?？]", str(text or ""))),
            "tensionHits": self.keyword_hits(text, TENSION_SIGNALS),
            "reversalHits": self.keyword_hits(text, REVERSAL_SIGNALS),
            "endingHits": self.keyword_hits(text, ENDING_SIGNALS),
            "evidenceFingerprint": hashlib.sha256(compact.encode("utf-8", errors="ignore")).hexdigest()[:24] if compact else "",
            "evidenceCharCount": len(compact),
        }

    def build_cloud_learning_deep_analysis(self, script, sections, genre):
        opening = sections.get("opening", "")
        plot = sections.get("plot", "")
        ending = sections.get("ending", "")
        return {
            "genreFocus": genre,
            "opening": {
                "hookDepth": self.classify_cloud_learning_hook(opening),
                "hookMechanics": self.infer_cloud_learning_hook_mechanics(opening),
                "informationGap": self.infer_information_gap(opening),
                "learningPoint": "开头只学习参考样本实际采用的进入方式和承接节奏，不把单个样本的句式升级成通用要求；电影和电视剧都不得把疑问句、问号或疑问词升级为开头合格门禁。",
            },
            "plot": {
                "conflictEngine": self.infer_conflict_engine(plot),
                "turningPointPattern": self.infer_turning_point_pattern(plot),
                "evidenceFlow": self.infer_evidence_flow(plot),
                "learningPoint": "剧情段学习因果推进、误导和反转的落点，不复制原文表达。",
            },
            "ending": {
                "closureType": self.infer_closure_type(ending),
                "emotionalPayoff": self.infer_emotional_payoff(ending),
                "reuseBoundary": "只能学习收束方式和情绪落点，不能照搬结尾金句。",
                "learningPoint": "结尾学习主题回扣、人物代价和观众余味，而不是只总结剧情结局。",
            },
        }

    def build_cloud_learning_narrative_mechanics(self, script, sections):
        text = str(script or "")
        return {
            "pacing": {
                "avgLineChars": self.build_data_feedback_script_structure(text).get("avg_line_chars"),
                "shortLineRatio": self.short_line_ratio(text),
                "dialogueRatio": self.dialogue_ratio(text),
            },
            "suspenseControl": {
                "reversalCount": len(self.keyword_hits(text, REVERSAL_SIGNALS)),
                "tensionCount": len(self.keyword_hits(text, TENSION_SIGNALS)),
                "questionCount": len(re.findall(r"[?？]", text)),
            },
            "sectionBalance": {
                "openingChars": len(sections.get("opening", "")),
                "plotChars": len(sections.get("plot", "")),
                "endingChars": len(sections.get("ending", "")),
            },
            "originalityLens": "提取叙事骨架、信息差和情绪曲线；生成时必须换人物描述、句式和表达路径。",
        }

    def build_cloud_learning_performance(self, entry):
        metrics = {
            "follower_count": self._cloud_learning_float(entry.get("follower_count")),
            "view_follower_ratio": self._cloud_learning_float(entry.get("view_follower_ratio")),
            "views": self._cloud_learning_float(entry.get("views")),
            "completion_rate": self._cloud_learning_float(entry.get("completion_rate")),
            "five_second_completion_rate": self._cloud_learning_float(entry.get("five_second_completion_rate")),
            "two_second_completion_rate": self._cloud_learning_float(entry.get("two_second_completion_rate")),
            "avg_watch_seconds": self._cloud_learning_float(entry.get("avg_watch_seconds")),
            "likes": self._cloud_learning_float(entry.get("likes")),
            "comments": self._cloud_learning_float(entry.get("comments")),
            "shares": self._cloud_learning_float(entry.get("shares")),
            "favorites": self._cloud_learning_float(entry.get("favorites")),
            "follows": self._cloud_learning_float(entry.get("follows")),
        }
        return {
            "score": self._cloud_learning_float(entry.get("score")),
            "metrics": metrics,
            "metricQuality": "with_performance_data" if any(value is not None for value in metrics.values()) else "script_only",
            "learnFrom": "用户反馈的完整文案和可用数据表现",
        }

    def detect_movie_commentary_genre(self, script, entry=None):
        text = f"{entry or {}} {script}"
        scores = []
        for genre, keywords in MOVIE_COMMENTARY_GENRES.items():
            hits = self.keyword_hits(text, keywords)
            if hits:
                scores.append((genre, len(hits), hits[:8]))
        scores.sort(key=lambda item: item[1], reverse=True)
        if scores:
            primary, score, hits = scores[0]
            secondary = [genre for genre, _score, _hits in scores[1:4]]
            confidence = min(0.95, 0.45 + score * 0.08)
            return {
                "primary": primary,
                "secondary": secondary,
                "confidence": round(confidence, 2),
                "signals": hits,
                "autoDetected": True,
                "modelDetected": False,
            }
        media_type = str((entry or {}).get("media_type") or "").strip()
        return {
            "primary": "电影解说" if media_type == "电影" else "未识别题材",
            "secondary": [],
            "confidence": 0.25,
            "signals": [],
            "autoDetected": True,
            "modelDetected": False,
        }

    def build_cloud_learning_transfer_rules(self, genre):
        primary = genre.get("primary") if isinstance(genre, dict) else str(genre or "")
        base = [
            "只迁移结构方法，不迁移原句和专属风格。",
            "用同类题材的新人物、新冲突、新镜头证据重新表达。",
            "开头学习钩子功能，不能照搬具体悬念句。",
            "剧情学习信息释放顺序，不能复刻连续表达。",
            "结尾学习情绪回扣方式，不能复用原结尾金句。",
        ]
        if primary == "犯罪悬疑":
            base.extend(["优先学习误导证据、嫌疑转移和真相回扣。", "反转要服务因果，不靠硬编新信息。"])
        elif primary == "短剧爽文":
            base.extend(["学习压迫到反击的爽点阶梯。", "打脸节点要短促明确，避免堆口号。"])
        elif primary == "亲情家庭":
            base.extend(["学习亲情误会、牺牲和和解的情绪递进。", "煽情必须落在人事因果上。"])
        return base[:10]

    def sanitize_data_feedback_cloud_text(self, text):
        text = str(text or "")
        if not text:
            return ""
        replacements = [
            (r"sk-[A-Za-z0-9_\-]{12,}", "[已脱敏令牌]"),
            (r"(?i)(api[_-]?key|secret|token|authorization|bearer)\s*[:=]\s*[^\s，。；;]{6,}", "[已脱敏密钥]"),
            (r"(?i)(password|passwd|pwd|密码)\s*[:=：]\s*[^\s，。；;]{2,}", "[已脱敏密码]"),
            (r"[A-Za-z]:\\[^\n\r\t，。；;]{2,}", "[已脱敏本地路径]"),
            (r"\\\\[^\n\r\t，。；;]{2,}", "[已脱敏本地路径]"),
            (r"https?://[^\s，。；;]+", "[已脱敏链接]"),
            (r"[\w.\-+%]+@[\w.\-]+\.[A-Za-z]{2,}", "[已脱敏邮箱]"),
            (r"(?<!\d)1[3-9]\d{9}(?!\d)", "[已脱敏手机号]"),
            (r"(?i)(access[_-]?key|secret[_-]?key|bucket|tos|oss|cos)\s*[:=：]\s*[^\s，。；;]{3,}", "[已脱敏存储配置]"),
        ]
        for pattern, repl in replacements:
            text = re.sub(pattern, repl, text)
        return text

    def compact_cloud_learning_text(self, text):
        return re.sub(r"\s+", " ", str(text or "")).strip()

    def keyword_hits(self, text, keywords):
        source = str(text or "")
        hits = []
        for keyword in keywords:
            if keyword and keyword in source and keyword not in hits:
                hits.append(keyword)
        return hits

    def classify_cloud_learning_hook(self, text):
        if self.keyword_hits(text, TENSION_SIGNALS) and self.keyword_hits(text, REVERSAL_SIGNALS):
            return "danger_plus_reversal"
        if re.search(r"[?？]", str(text or "")):
            return "question_gap"
        if self.keyword_hits(text, TENSION_SIGNALS):
            return "danger_first"
        return "context_first"

    def infer_cloud_learning_hook_mechanics(self, text):
        mechanics = []
        if self.keyword_hits(text, TENSION_SIGNALS):
            mechanics.append("先给风险或异常结果")
        if self.keyword_hits(text, REVERSAL_SIGNALS):
            mechanics.append("埋下真相反转")
        if re.search(r"[?？]", str(text or "")):
            mechanics.append("这个样本选择用具体疑问切入")
        if self.keyword_hits(text, OPENING_SIGNALS):
            mechanics.append("用起讲位置快速入局")
        return mechanics or ["用人物处境带入故事"]

    def infer_information_gap(self, text):
        if self.keyword_hits(text, REVERSAL_SIGNALS):
            return "观众先拿到表层判断，再等待后文推翻。"
        if re.search(r"[?？]", str(text or "")):
            return "这个样本使用具体疑问切入，只记录该样本的选择，不作为通用要求。"
        return "样本以人物处境、动作、关系或结果铺垫形成开头张力。"

    def infer_conflict_engine(self, text):
        if self.keyword_hits(text, ("凶手", "真相", "证据", "嫌疑")):
            return "truth_investigation"
        if self.keyword_hits(text, ("逃", "追杀", "危险", "救援")):
            return "survival_pressure"
        if self.keyword_hits(text, ("背叛", "婚姻", "家人", "孩子")):
            return "relationship_pressure"
        return "goal_obstacle_escalation"

    def infer_turning_point_pattern(self, text):
        hits = self.keyword_hits(text, REVERSAL_SIGNALS)
        if len(hits) >= 3:
            return "multi_reversal"
        if hits:
            return "single_reversal"
        if self.keyword_hits(text, TENSION_SIGNALS):
            return "pressure_escalation"
        return "linear_cause_effect"

    def infer_evidence_flow(self, text):
        if self.keyword_hits(text, ("证据", "线索", "监控", "录音", "照片")):
            return "evidence_driven"
        if self.keyword_hits(text, ("回忆", "多年", "过去", "曾经")):
            return "backstory_reveal"
        return "event_driven"

    def infer_closure_type(self, text):
        if self.keyword_hits(text, ("真相", "原来", "终于")):
            return "truth_reveal"
        if self.keyword_hits(text, ("家人", "孩子", "父亲", "母亲", "爱")):
            return "emotion_return"
        if self.keyword_hits(text, ("代价", "牺牲", "死亡")):
            return "cost_settlement"
        return "result_summary"

    def infer_emotional_payoff(self, text):
        if self.keyword_hits(text, ("泪", "家人", "孩子", "牺牲")):
            return "tearful"
        if self.keyword_hits(text, ("爽", "复仇", "打脸", "赢")):
            return "release"
        if self.keyword_hits(text, ("真相", "人性", "秘密")):
            return "reflection"
        return "closure"

    def short_line_ratio(self, text):
        lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
        if not lines:
            return 0.0
        return round(sum(1 for line in lines if len(line) <= 28) / len(lines), 4)

    def dialogue_ratio(self, text):
        lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
        if not lines:
            return 0.0
        return round(sum(1 for line in lines if re.match(r"^\[[^\]]{1,18}\].+", line)) / len(lines), 4)

    def _merge_unique_strings(self, primary, extra, limit=20):
        result = []
        for value in list(primary or []) + list(extra or []):
            text = str(value or "").strip()
            if text and text not in result:
                result.append(text)
            if len(result) >= limit:
                break
        return result

    def _cloud_learning_float(self, value):
        try:
            if value is None or value == "":
                return None
            return round(float(value), 4)
        except (TypeError, ValueError):
            return None

    def _cloud_learning_hash(self, value):
        value = str(value or "").strip()
        if not value:
            value = f"anonymous-{time.time_ns()}"
        return hashlib.sha256(value.encode("utf-8", errors="ignore")).hexdigest()[:32]

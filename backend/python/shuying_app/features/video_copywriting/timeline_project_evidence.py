# -*- coding: utf-8 -*-
"""JiYing-style videoBucket evidence loading for video copywriting."""

from __future__ import annotations

import bisect
import hashlib
import json
import re
import time

from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)
from shuying_app.features.video_copywriting.dialogue_role_filters import (
    is_video_copywriting_functional_dialogue_role,
)
from shuying_app.features.video_copywriting.evidence_causal_diagnostics import (
    detect_video_copywriting_causal_gap_diagnostics,
    format_video_copywriting_causal_gap_diagnostics,
)
from shuying_app.features.video_copywriting import timeline_project_evidence_config as _config
from shuying_app.features.video_copywriting.timeline_project_evidence_config import (
    configure_video_copywriting_timeline_project_evidence_dependencies,
)
from shuying_app.features.video_copywriting.timeline_project_evidence_files import (
    VideoCopywritingTimelineProjectEvidenceFilesMixin,
)
from shuying_app.features.video_copywriting.story_bridges import (
    VideoCopywritingStoryBridgesMixin,
)
from shuying_app.features.video_copywriting.increment_placement import (
    VideoCopywritingIncrementPlacementMixin,
)
from shuying_app.features.video_copywriting.project_timeline_save_manifest import (
    build_audio_calibration_status,
)
from shuying_app.features.video_copywriting.audio_calibration_gate import (
    normalize_video_copywriting_audio_calibration_warning,
)


FULL_WRITING_EVIDENCE_DISK_CACHE_VERSION = "2026-08-18-full-writing-evidence-v73-visual-micro-detail-contract"
FULL_WRITING_EVIDENCE_DISK_CACHE_NAME = "full_writing_evidence_cache.json"
FULL_WRITING_EVIDENCE_SOURCE_LABEL = "述影源头写作轨"
FULL_WRITING_EVIDENCE_REQUIRED_FILES = (
    "project_manifest.json",
    "story_buckets_manifest.json",
    "source_clips_manifest.json",
    "raw_video_bucket_timeline.txt",
    "final_story_track.json",
    "writing_event_track.json",
)

VIDEO_COPYWRITING_NAME_ALIAS_CHAR_GROUPS = (
    set("植志之智治置"),
    set("尧瑶谣遥摇姚"),
    set("超朝抄"),
    set("群裙君军钧均新"),
    set("峰锋丰"),
    set("玲铃龄"),
    set("琳林霖"),
    set("杰洁捷"),
    set("文闻雯"),
    set("仔哉崽"),
    set("于余"),
    set("雪薛"),
    set("敬景靖"),
    set("慈瓷辞"),
    set("邵少"),
    set("志治"),
    set("朗郎"),
    set("蓝岚兰"),
    set("英樱"),
)

VIDEO_COPYWRITING_HIGH_VALUE_VISUAL_DETAIL_PATTERN = re.compile(
    r"(卫生巾|卫生用品|卫生棉|护垫|纱布|绷带|创可贴|纸巾|毛巾|"
    r"伤口|创口|腹部|肚子|侧腹|腰侧|流血|血迹|大片血|浑身是血|"
    r"止血|包扎|处理伤口|处理血迹|按住|按在|贴上|贴住|撕开|拆开|"
    r"翻找|拿出|塞进|盖住|包住)"
)

_lazy_pinyin = None
_lazy_pinyin_loaded = False


def get_lazy_pinyin():
    global _lazy_pinyin, _lazy_pinyin_loaded
    if _lazy_pinyin_loaded:
        return _lazy_pinyin
    _lazy_pinyin_loaded = True
    try:
        from pypinyin import lazy_pinyin as converter
    except Exception:  # pragma: no cover - optional at runtime, pinned in vendor deps
        converter = None
    _lazy_pinyin = converter
    return _lazy_pinyin


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "FINAL_STORY_TRACK_VERSION",
        "RAPIDFUZZ_FUZZ",
        "VIDEO_COPYWRITING_ORIGINAL_SEGMENT_MAX_SECONDS",
        "VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION",
        "WRITING_EVENT_TRACK_VERSION",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingTimelineProjectEvidenceMixin(
    VideoCopywritingIncrementPlacementMixin,
    VideoCopywritingStoryBridgesMixin,
    VideoCopywritingTimelineProjectEvidenceFilesMixin,
):
    def build_video_copywriting_causal_gap_diagnostics_text(self, *tracks):
        entries = []
        diagnostics = []
        for track in tracks:
            if not isinstance(track, dict):
                continue
            quality = track.get("quality") if isinstance(track.get("quality"), dict) else {}
            track_diagnostics = quality.get("causal_gap_diagnostics") if isinstance(quality, dict) else []
            if isinstance(track_diagnostics, list):
                diagnostics.extend(item for item in track_diagnostics if isinstance(item, dict))
            track_entries = track.get("entries") if isinstance(track.get("entries"), list) else []
            entries.extend(item for item in track_entries if isinstance(item, dict))
        diagnostics.extend(detect_video_copywriting_causal_gap_diagnostics(entries))
        deduped = []
        seen = set()
        for item in diagnostics:
            key = (
                str(item.get("type") or ""),
                str(item.get("time") or ""),
                str(item.get("trigger") or ""),
            )
            if key in seen:
                continue
            seen.add(key)
            deduped.append(item)
        return format_video_copywriting_causal_gap_diagnostics(deduped)

    def get_video_copywriting_full_evidence_cache_key(self, evidence_dir):
        if not evidence_dir:
            return ""
        try:
            base = str(evidence_dir.resolve()).lower()
        except Exception:
            base = str(evidence_dir).lower()
        stamps = []
        for filename in (
            "project_manifest.json",
            "story_buckets_manifest.json",
            "final_story_track.json",
            "writing_event_track.json",
            "raw_video_bucket_timeline.txt",
        ):
            try:
                path = evidence_dir / filename
                stat = path.stat() if path.exists() else None
                stamps.append(f"{filename}:{stat.st_mtime_ns if stat else 0}:{stat.st_size if stat else 0}")
            except Exception:
                stamps.append(f"{filename}:0:0")
        stamps.append(f"final_story_version:{getattr(_config, 'FINAL_STORY_TRACK_VERSION', '')}")
        stamps.append(f"writing_event_version:{getattr(_config, 'WRITING_EVENT_TRACK_VERSION', '')}")
        stamps.append(f"quality_engine_version:{getattr(_config, 'VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION', '')}")
        return base + "|" + "|".join(stamps)

    def read_video_copywriting_full_writing_evidence_disk_cache(self, evidence_dir, cache_key):
        if not evidence_dir or not cache_key:
            return None
        cache_path = evidence_dir / FULL_WRITING_EVIDENCE_DISK_CACHE_NAME
        try:
            if not cache_path.exists() or not cache_path.is_file():
                return None
            payload = json.loads(cache_path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        if payload.get("cache_version") != FULL_WRITING_EVIDENCE_DISK_CACHE_VERSION:
            return None
        if str(payload.get("cache_key") or "") != str(cache_key or ""):
            return None
        text = str(payload.get("text") or "").strip()
        source_label = str(payload.get("source_label") or "").strip()
        if not text or not source_label:
            return None
        if (
            FULL_WRITING_EVIDENCE_DISK_CACHE_VERSION.endswith(("oral-story-beats", "story-arc-beats"))
            and source_label == "述影源头写作轨"
            and ("学习稿式剧情顺序骨架" not in text or "电影解说主线段落表" not in text)
        ):
            return None
        return text, source_label

    def write_video_copywriting_full_writing_evidence_disk_cache(self, evidence_dir, cache_key, result):
        if not evidence_dir or not cache_key or not isinstance(result, tuple) or len(result) != 2:
            return
        text, source_label = result
        text = str(text or "").strip()
        source_label = str(source_label or "").strip()
        if not text or not source_label:
            return
        if (
            FULL_WRITING_EVIDENCE_DISK_CACHE_VERSION.endswith(("oral-story-beats", "story-arc-beats"))
            and source_label == "述影源头写作轨"
            and ("学习稿式剧情顺序骨架" not in text or "电影解说主线段落表" not in text)
        ):
            return
        cache_path = evidence_dir / FULL_WRITING_EVIDENCE_DISK_CACHE_NAME
        tmp_path = evidence_dir / f".{FULL_WRITING_EVIDENCE_DISK_CACHE_NAME}.{int(time.time() * 1000000)}.tmp"
        payload = {
            "cache_version": FULL_WRITING_EVIDENCE_DISK_CACHE_VERSION,
            "cache_key": str(cache_key or ""),
            "source_label": source_label,
            "text": text,
            "created_at": time.time(),
        }
        try:
            tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            tmp_path.replace(cache_path)
        except OSError:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass

    def get_video_copywriting_raw_timeline_index(self, evidence_dir):
        try:
            raw_path = evidence_dir / "raw_video_bucket_timeline.txt"
            stat = raw_path.stat()
            cache_key = (str(raw_path.resolve()).lower(), stat.st_mtime_ns, stat.st_size)
        except OSError:
            return [], []
        cached = getattr(self, "video_copywriting_raw_timeline_index_cache", None)
        if isinstance(cached, dict) and cached.get("key") == cache_key:
            return cached.get("starts", []), cached.get("entries", [])
        try:
            raw_timeline = raw_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return [], []
        entries = []
        for raw in raw_timeline.splitlines():
            line_start = self.parse_video_copywriting_evidence_line_start_seconds(raw)
            if line_start is None:
                continue
            entries.append((float(line_start), raw))
        entries.sort(key=lambda item: item[0])
        starts = [item[0] for item in entries]
        self.video_copywriting_raw_timeline_index_cache = {
            "key": cache_key,
            "starts": starts,
            "entries": entries,
        }
        return starts, entries

    def iter_video_copywriting_raw_timeline_range(self, evidence_dir, start, end, pad=1.0):
        starts, entries = self.get_video_copywriting_raw_timeline_index(evidence_dir)
        if not entries:
            return []
        try:
            start = float(start or 0.0)
            end = float(end or start)
            pad = float(pad or 0.0)
        except (TypeError, ValueError):
            start, end, pad = 0.0, 0.0, 0.0
        left = bisect.bisect_left(starts, start - pad)
        right = bisect.bisect_right(starts, end + pad)
        return [raw for _line_start, raw in entries[left:right]]

    def compact_video_copywriting_terminal_evidence_line_for_prompt(self, raw, limit=280):
        text = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not text:
            return ""
        time_match = re.match(
            r"^\s*(\[(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?\s*(?:->|-|—)\s*(?:\d{1,2}:)?\d{1,2}:\d{2}(?:\.\d+)?\])\s*(.*)$",
            text,
        )
        if time_match and "|" in text:
            prefix = time_match.group(1)
            pieces = [piece.strip() for piece in text.split("|")]
            tail_pieces = [
                piece
                for piece in pieces[1:]
                if piece and piece not in {"【无关键对白】", "无关键对白"}
            ]
            if tail_pieces:
                text = f"{prefix} " + " | ".join(tail_pieces[:3])
        if limit and len(text) > int(limit):
            text = text[: int(limit) - 1].rstrip() + "…"
        return text

    @staticmethod
    def build_video_copywriting_terminal_conflict_notice(lines):
        joined = "\n".join(str(line or "") for line in lines)
        if not joined.strip():
            return ""
        has_conclusive = bool(
            re.search(
                r"(?:亲手|自己|转身|居高临下|挥下|砸向|开枪|反杀|处决|下达死亡判决|"
                r"死亡|杀死|失去生命|尸体|满身是血|清理血迹|处理掉尸体|带着孩子.*离开|消失在夜色|死吧)",
                joined,
            )
        )
        has_intervention = bool(
            re.search(
                r"(?:另一名|另一个|第三人|黑衣|陌生|有人).{0,40}(?:闯入|介入|举枪|持枪|开枪|瞄准|救|阻止)"
                r"|(?:举枪|持枪).{0,24}(?:松开手|退开|停手)"
                r"|(?:递给|交给).{0,18}(?:枪|手枪)"
                r"|(?:杀了|开枪|马上|别谢我|不用谢我|不是为了你|从来没有杀过|不杀孩子|这是你的|帮我.{0,12}清理|清理干净|处理.{0,12}现场)",
                joined,
            )
        )
        if not (has_conclusive and has_intervention):
            return ""
        return (
            "冲突提示：本终段内存在互相竞争的结局描述。无对白的单段死亡、清理、逃离、满身是血等结论"
            "只能作为待核验线索；写作时优先采用连续相邻画面、字幕/ASR 和多段动作共同支持的事实链。"
            "正文若写到这组终段冲突，必须让观众读懂因果：用证据中的角色名或稳定角色称谓说明谁介入、谁施压、"
            "谁拒绝伤害孩子、交还了什么以及为何需要清理现场；姓名不稳时必须用动作绑定的稳定称谓，"
            "禁止用“有人、某人、他、东西”把关键人物和对象写模糊，也不要把终段只压成情绪总结。"
        )

    def build_video_copywriting_final_outcome_evidence(
        self,
        evidence_dir,
        manifest=None,
        max_lines=48,
        max_chars=9000,
    ):
        starts, entries = self.get_video_copywriting_raw_timeline_index(evidence_dir)
        if not entries:
            return ""
        manifest = manifest if isinstance(manifest, dict) else {}
        video_meta = manifest.get("video") if isinstance(manifest.get("video"), dict) else {}
        try:
            duration = float(video_meta.get("duration", 0.0) or 0.0)
        except (TypeError, ValueError):
            duration = 0.0
        if duration <= 0.0:
            duration = float(starts[-1] if starts else 0.0)
        terminal_start = max(duration * 0.82, duration - 900.0, 0.0)
        terminal_signal_pattern = re.compile(
            r"(?:死亡|身亡|死去|离世|丧命|牺牲|确认.{0,16}死亡|盖上白布|尸体|遗体|"
            r"生命逐渐流逝|双双倒|一动不动|奄奄一息|亲手|挥下|砸向|处决|清理血迹|满身是血|"
            r"被捕|落网|抓获|逮捕|入狱|判刑|伏法|自首|"
            r"成功逃脱|逃脱成功|最终逃走|逃往|获救|生还|幸存|苏醒|脱离危险|全剧终|落下帷幕|"
            r"另一名.{0,20}闯入|另一个.{0,20}闯入|第三人.{0,20}介入|黑衣.{0,20}(?:持枪|举枪|闯入)|"
            r"持枪.{0,20}(?:松开手|退开|停手)|递给.{0,18}(?:枪|手枪)|交给.{0,18}(?:枪|手枪)|"
            r"杀了|开枪|马上|别谢我|不用谢我|不是为了你|从来没有杀过|不杀孩子|这是你的|帮我.{0,12}清理|清理干净|处理.{0,12}现场)"
        )
        signal_indexes = []
        for index, (line_start, raw) in enumerate(entries):
            if line_start < terminal_start or not terminal_signal_pattern.search(str(raw or "")):
                continue
            signal_indexes.append(index)
        if not signal_indexes:
            return ""
        start_index = max(0, min(signal_indexes) - 3)
        end_index = min(len(entries) - 1, max(signal_indexes) + 3)
        ordered_indexes = [
            index
            for index in range(start_index, end_index + 1)
            if index < len(entries) and entries[index][0] >= terminal_start
        ]
        if len(ordered_indexes) > int(max_lines or 48):
            ordered_indexes = ordered_indexes[-int(max_lines or 48):]
        compact_rows = []
        for index in ordered_indexes:
            raw = self.compact_video_copywriting_terminal_evidence_line_for_prompt(entries[index][1])
            if raw:
                compact_rows.append(raw)
        lines = [
            "片尾阶段识别线索：",
            "说明：以下是影片最后阶段的连续原片识别线索，仅供大模型结合画面、字幕/ASR、时间线和剧情资料综合判断真实结局；不是写作模板、终段清单或剧情硬锁。时间码和证据字段不能写进正文。",
        ]
        conflict_notice = self.build_video_copywriting_terminal_conflict_notice(compact_rows)
        if conflict_notice:
            lines.append(conflict_notice)
        used = sum(len(line) + 1 for line in lines)
        for raw in compact_rows:
            if not raw or used + len(raw) + 1 > int(max_chars or 9000):
                break
            lines.append(raw)
            used += len(raw) + 1
        return "\n".join(lines).strip() if len(lines) > 2 else ""

    def format_video_copywriting_story_spine_time(self, start, end):
        def fmt(value):
            try:
                seconds = max(float(value or 0.0), 0.0)
            except (TypeError, ValueError):
                seconds = 0.0
            hours = int(seconds // 3600)
            minutes = int((seconds % 3600) // 60)
            secs = int(seconds % 60)
            if hours:
                return f"{hours:02d}:{minutes:02d}:{secs:02d}"
            return f"{minutes:02d}:{secs:02d}"

        return f"{fmt(start)}-{fmt(end)}"

    def normalize_video_copywriting_story_spine_piece(self, text, reference_text="", limit=180):
        text = re.sub(r"\s+", " ", str(text or "")).strip()
        if not text:
            return ""
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text, context=reference_text)
        text = self.repair_video_copywriting_common_name_compound_drifts(text, context=reference_text)
        text = self.normalize_video_copywriting_story_name_aliases(text, reference_text=reference_text)
        text = self.repair_video_copywriting_common_name_compound_drifts(text, context=reference_text)
        text = self.collapse_video_copywriting_repeated_story_fragments(text)
        text = re.sub(
            r"([\u4e00-\u9fff·]{2,6})地(安抚|回应|解释|提醒|追问|反驳|质问|拒绝|告诉|交代|汇报|确认|发现|意识到)",
            r"\1\2",
            text,
        )
        text = re.sub(r"\[([^\]\n]{1,16})\]", r"\1", text)
        text = re.sub(r"^\s*(?:镜头|画面|视觉|特写|中景|全景|近景)\s*[:：]\s*", "", text)
        text = self.collapse_video_copywriting_repeated_story_fragments(text)
        text = re.sub(r"\s+", " ", text).strip(" ，,；;。")
        if limit and len(text) > int(limit):
            if hasattr(self, "truncate_inline_text"):
                try:
                    return self.truncate_inline_text(text, int(limit))
                except Exception:
                    pass
            return text[: int(limit) - 1].rstrip() + "…"
        return text

    def repair_video_copywriting_common_name_compound_drifts(self, text, context=""):
        current = str(text or "")
        if not current:
            return ""
        if not re.search(r"(?:朝群|超新|的席|的该是|的供|的没有上法庭|的太太|的太和)", current):
            return current
        combined = re.sub(r"\s+", "", current + "\n" + str(context or ""))
        legal_or_business = re.search(
            r"(被告|原告|律师|法官|证人|作证|出庭|开庭|缺席|潜逃|保释|通缉|"
            r"公司|集团|老板|总裁|太太|账户|交易|投资|资产|冻结|证据|线索)",
            combined,
        )
        if legal_or_business:
            surname = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹"
            current = re.sub(rf"([{surname}])(?:朝群|超新)", r"\1超群", current)
            current = re.sub(r"([\u4e00-\u9fff·]{2,4})的席", r"\1缺席", current)
            current = re.sub(r"([\u4e00-\u9fff·]{2,4})的该是", r"\1应该是", current)
            current = re.sub(r"([\u4e00-\u9fff·]{2,4})的供", r"\1提供", current)
            current = re.sub(r"([\u4e00-\u9fff·]{2,4})的没有上法庭", r"\1没有上法庭", current)
            current = re.sub(r"([\u4e00-\u9fff·]{2,4})的太太", r"\1太太", current)
            current = re.sub(r"([\u4e00-\u9fff·]{2,4})的太和", r"\1太太和", current)
        return current

    def collapse_video_copywriting_repeated_story_fragments(self, text):
        text = str(text or "")
        if not text:
            return ""
        for _ in range(4):
            previous = text
            text = re.sub(r"([\u4e00-\u9fffA-Za-z0-9·]{4,32})\1", r"\1", text)
            text = re.sub(r"([^，,。；;！？!?]{5,42})(?:[，,、]\s*)?\1", r"\1", text)
            text = re.sub(r"(\b[A-Za-z][A-Za-z0-9_ -]{3,32}\b)\s+\1\b", r"\1", text)
            if text == previous:
                break
        return text

    def extract_video_copywriting_reference_character_names(self, reference_text):
        names = []
        blocked = {
            "男声", "女声", "人声", "画外", "旁白", "众人", "人群", "路人", "旁人",
            "男子", "女子", "男人", "女人", "男性", "女性", "角色", "警察", "警员",
            "律师", "法官", "医生", "护士", "服务员", "调查员", "工作人员", "男上司",
            "男长官", "男律师", "男调查员", "年轻女职员",
        }

        def add(value):
            name = re.sub(r"\s+", "", str(value or "")).strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
            if not name or name in names or name in blocked:
                return
            if is_video_copywriting_functional_dialogue_role(name):
                return
            if len(name) < 2 or len(name) > 6:
                return
            if re.search(r"(身穿|穿着|戴着|男性|女性|男子|女子|男人|女人|角色|声音|画面|镜头|字幕)", name):
                return
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                try:
                    if self.is_video_copywriting_invalid_dialogue_role(name):
                        return
                except Exception:
                    pass
            names.append(name)

        for line in str(reference_text or "").splitlines():
            if "确认角色/稳定身份" in line:
                payload = re.split(r"[:：]", line, maxsplit=1)[-1]
                for item in re.split(r"[、,，/|]", payload):
                    add(item)
            for match in re.finditer(r"\[([^\]\n]{2,8})\]", line):
                add(match.group(1))
            for match in re.finditer(r"(阿[\u4e00-\u9fff])", line):
                add(match.group(1))
            for match in re.finditer(r"(?<![\u4e00-\u9fff])(小[英樱嘉文美丽敏慧芳红雪雨])", line):
                add(match.group(1))
            if len(names) >= 48:
                break
        return names

    def collect_video_copywriting_probable_character_name_counts(self, *texts):
        pool = "\n".join(str(text or "") for text in texts if str(text or "").strip())
        if not pool:
            return {}
        blocked = {
            "男声", "女声", "人声", "画外", "旁白", "众人", "人群", "路人", "旁人",
            "男子", "女子", "男人", "女人", "男性", "女性", "角色", "警察", "警员",
            "律师", "法官", "医生", "护士", "服务员", "调查员", "工作人员", "检控官",
            "男上司", "男长官", "男律师", "男调查员", "年轻女职员",
        }
        surname = "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜谢邹喻柏水窦章云苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于时傅皮卞齐康伍余元卜顾孟平黄和穆萧尹"
        counts = {}

        def add(candidate, weight=1):
            candidate = re.sub(r"[^\u4e00-\u9fff·]", "", str(candidate or ""))
            if not candidate or candidate in blocked:
                return
            if is_video_copywriting_functional_dialogue_role(candidate):
                return
            if len(candidate) < 2 or len(candidate) > 4:
                return
            if candidate[0] not in surname:
                return
            if re.search(r"(身穿|穿着|戴着|男性|女性|男子|女子|男人|女人|角色|声音|画面|镜头|字幕|办公室|会议室|调查员|工作人员)", candidate):
                return
            counts[candidate] = counts.get(candidate, 0) + int(weight or 1)

        for match in re.finditer(r"\[([^\]\n]{2,8})\]", pool):
            add(match.group(1), 4)
        signal_pattern = (
            r"([\u4e00-\u9fff·]{2,4})(?=(?:说|问|答|表示|解释|提醒|追问|质问|反驳|拒绝|要求|命令|发现|确认|意识到|"
            r"缺席|潜逃|弃保|被告|原告|证人|太太|先生|律师|家人|儿子|女儿|老婆|丈夫|公司|集团|案件|案子))"
        )
        for match in re.finditer(signal_pattern, pool):
            add(match.group(1), 2)
        for match in re.finditer(r"(?:找到|怀疑|调查|询问|跟踪|追问|保护|劝|带走|送走)([\u4e00-\u9fff·]{2,4})", pool):
            add(match.group(1), 1)
        return counts

    def get_video_copywriting_story_alias_context(self, reference_text):
        reference_text = str(reference_text or "")
        if not reference_text:
            return {"signature": "", "protected_names": [], "canonical_names": [], "alias_replacements": {}, "reference_counts": {}}
        signature = hashlib.blake2b(reference_text.encode("utf-8", errors="ignore"), digest_size=12).hexdigest()
        cache = getattr(self, "video_copywriting_story_alias_context_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_story_alias_context_cache = cache
        cached = cache.get(signature)
        if isinstance(cached, dict):
            return cached
        if len(cache) > 8:
            cache.clear()
        protected_names = self.extract_video_copywriting_reference_character_names(reference_text)
        reference_counts = self.collect_video_copywriting_probable_character_name_counts(reference_text)
        compact_reference = re.sub(r"\s+", "", reference_text)
        first_positions = {}
        for index, name in enumerate(protected_names):
            try:
                occurrence_count = len(re.findall(re.escape(name), compact_reference))
            except Exception:
                occurrence_count = compact_reference.count(str(name or ""))
            if occurrence_count:
                reference_counts[name] = max(int(reference_counts.get(name, 0) or 0), occurrence_count)
            position = compact_reference.find(name)
            first_positions[name] = position if position >= 0 else 1000000 + index
        # Similar pinyin is not identity evidence. Explicit aliases already
        # carried by source tracks remain available through character_alias;
        # this presentation layer must never rewrite names from spelling alone.
        alias_replacements = {}
        canonical_names = []
        for name in protected_names:
            canonical = alias_replacements.get(name, name)
            if canonical not in canonical_names:
                canonical_names.append(canonical)
        context = {
            "signature": signature,
            "protected_names": protected_names,
            "canonical_names": canonical_names,
            "alias_replacements": alias_replacements,
            "reference_counts": reference_counts,
        }
        cache[signature] = context
        return context

    def is_video_copywriting_name_alias_char_match(self, left, right):
        if left == right:
            return True
        for group in VIDEO_COPYWRITING_NAME_ALIAS_CHAR_GROUPS:
            if left in group and right in group:
                return True
        return False

    def get_video_copywriting_name_pinyin_key(self, name):
        name = re.sub(r"[^\u4e00-\u9fff]", "", str(name or ""))
        if len(name) < 2 or len(name) > 4:
            return ""
        converter = get_lazy_pinyin()
        if converter is None:
            return ""
        try:
            parts = [part for part in converter(name, errors="ignore") if part]
        except Exception:
            return ""
        if len(parts) != len(name):
            return ""
        return "-".join(parts)

    def build_video_copywriting_character_alias_replacements(self, names, counts=None, first_positions=None):
        names = [str(name or "").strip() for name in (names or []) if str(name or "").strip()]
        if not names:
            return {}
        counts = counts if isinstance(counts, dict) else {}
        first_positions = first_positions if isinstance(first_positions, dict) else {}
        groups = {}
        for name in names:
            key = self.get_video_copywriting_name_pinyin_key(name)
            if not key:
                continue
            groups.setdefault((key, len(re.sub(r"[^\u4e00-\u9fff]", "", name))), []).append(name)
        replacements = {}
        for _key, group in groups.items():
            unique_group = []
            for name in group:
                if name not in unique_group:
                    unique_group.append(name)
            if len(unique_group) < 2:
                continue
            canonical = sorted(
                unique_group,
                key=lambda name: (
                    -int(counts.get(name, 0) or 0),
                    int(first_positions.get(name, 1000000) or 1000000),
                    name,
                ),
            )[0]
            for alias in unique_group:
                if alias != canonical:
                    replacements[alias] = canonical
        return replacements

    def build_video_copywriting_character_alias_guidance_line(self, alias_replacements):
        if not isinstance(alias_replacements, dict) or not alias_replacements:
            return ""
        grouped = {}
        for alias, canonical in alias_replacements.items():
            alias = str(alias or "").strip()
            canonical = str(canonical or "").strip()
            if not alias or not canonical or alias == canonical:
                continue
            grouped.setdefault(canonical, []).append(alias)
        parts = []
        for canonical, aliases in grouped.items():
            clean_aliases = []
            for alias in aliases:
                if alias not in clean_aliases:
                    clean_aliases.append(alias)
            if clean_aliases:
                parts.append("、".join(clean_aliases) + f" 统一写作 {canonical}")
        if not parts:
            return ""
        return (
            "角色名统一规则：识别证据里存在同音/近音写法，正文只用统一名，不要前后混写；"
            + "；".join(parts[:12])
            + "。"
        )

    def is_video_copywriting_probable_name_alias(self, source, target):
        source = re.sub(r"[^\u4e00-\u9fff]", "", str(source or ""))
        target = re.sub(r"[^\u4e00-\u9fff]", "", str(target or ""))
        if not source or not target or source == target:
            return False
        if len(source) != len(target) or len(source) < 2 or len(source) > 4:
            return False
        source_pinyin = self.get_video_copywriting_name_pinyin_key(source)
        target_pinyin = self.get_video_copywriting_name_pinyin_key(target)
        if source_pinyin and target_pinyin and source_pinyin == target_pinyin:
            return True
        if source[0] != target[0] and not self.is_video_copywriting_name_alias_char_match(source[0], target[0]):
            return False
        score = 1.35 if source[0] == target[0] else 0.95
        matched_tail = 0
        for left, right in zip(source[1:], target[1:]):
            if left == right:
                score += 1.0
                matched_tail += 1
            elif self.is_video_copywriting_name_alias_char_match(left, right):
                score += 0.72
                matched_tail += 1
        if matched_tail <= 0:
            return False
        return score >= 2.0

    def normalize_video_copywriting_story_name_aliases(self, text, reference_text=""):
        current = str(text or "")
        if not current:
            return ""
        alias_context = self.get_video_copywriting_story_alias_context(reference_text)
        signature = alias_context.get("signature") or ""
        normalized_cache = getattr(self, "video_copywriting_story_alias_normalize_cache", None)
        if not isinstance(normalized_cache, dict):
            normalized_cache = {}
            self.video_copywriting_story_alias_normalize_cache = normalized_cache
        cache_key = (signature, current)
        cached = normalized_cache.get(cache_key)
        if cached is not None:
            return cached
        if len(normalized_cache) > 4096:
            normalized_cache.clear()
        alias_replacements = dict(alias_context.get("alias_replacements") or {})
        protected_names = list(alias_context.get("canonical_names") or alias_context.get("protected_names") or [])
        reference_counts = dict(alias_context.get("reference_counts") or {})
        confirmed = set(protected_names)
        if confirmed:
            names = sorted(
                protected_names,
                key=lambda name: (-(reference_counts.get(name, 0) + (80 if "超群" in name else 0)), protected_names.index(name)),
            )
        else:
            counts = dict(reference_counts)
            current_counts = self.collect_video_copywriting_probable_character_name_counts(current)
            for name, count in current_counts.items():
                counts[name] = counts.get(name, 0) + count
            names = [
                name
                for name, _count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
            ]
        if not names:
            normalized_cache[cache_key] = current
            return current
        candidates = set()
        compact = re.sub(r"\s+", "", current)
        for length in range(4, 1, -1):
            for index in range(0, max(len(compact) - length + 1, 0)):
                candidate = compact[index:index + length]
                if re.fullmatch(r"[\u4e00-\u9fff]{2,4}", candidate):
                    candidates.add(candidate)
        replacements = {}
        for candidate in candidates:
            if candidate in confirmed:
                continue
            if candidate in alias_replacements:
                replacements[candidate] = alias_replacements[candidate]
                continue
            for target in names:
                if self.is_video_copywriting_probable_name_alias(candidate, target):
                    replacements[candidate] = target
                    break
        for source, target in alias_replacements.items():
            if source and target and source != target:
                replacements[source] = target
        for source, target in sorted(replacements.items(), key=lambda item: len(item[0]), reverse=True):
            current = current.replace(source, target)
        normalized_cache[cache_key] = current
        return current

    def extract_video_copywriting_story_core_from_visual_piece(self, text):
        text = self.collapse_video_copywriting_repeated_story_fragments(str(text or "").strip())
        if not text:
            return ""
        compact = re.sub(r"\s+", "", text)
        if re.search(r"(沙发|茶几|桌边|手提包|行李箱|行李|衣物|身体前倾|手臂|拉扯)", compact) and re.search(
            r"(挽留|挣脱|离开|分手|离婚|争吵|争执|摊牌|关系)",
            compact,
        ):
            return "一方挽留失败，两人的关系彻底绷紧"
        visualish = re.search(
            r"(画面|镜头|屏幕|文件|资料|照片|U盘|监控|手机|电脑|表格|合影|白板|会议室|办公室|"
            r"男性|女性|男人|女人|男子|女子|角色|表情|神色|眼神|眉头|身穿|穿着|戴着|"
            r"站起|坐在|走|跑|靠|转身|看着|盯着|拿着|翻看|病床|医院|病房|雪地)",
            compact,
        )
        if visualish:
            if re.search(r"(拉住|挽留)[^。；;，,]{0,36}(挣脱|转身|离开|拿包|行李)", compact):
                return "一方挽留失败，关系彻底绷紧"
            if re.search(r"(收拾|拿起|拿走|带着)[^。；;，,]{0,24}(行李|手提包|包)[^。；;，,]{0,24}(离开|转身|走)", compact):
                return "一方收拾东西准备离开"
            if re.search(r"警察[^。；;，,]{0,24}发现[^。；;，,]{0,32}倒在地上[^。；;，,]{0,12}(?:男性|男子|男人)", compact):
                return "警察发现屋内有人受伤"
            if re.search(r"(查看伤情|上前查看)[^。；;，,]{0,24}(呼叫救援|呼叫支援|对讲机)", compact):
                return "警察查看伤情并呼叫救援"
            if re.search(r"监控[^。；;，,]{0,32}(?:汽车|车辆|轿车)[^。；;，,]{0,32}(?:停在|经过|离开)", compact):
                return re.search(r"监控[^。；;，,]{0,70}", text).group(0).strip(" ，,；;。")
            for pattern in (
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(拒绝了?对方)",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(反驳了?对方)",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(质问[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(追问[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(汇报[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(要求[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(下达[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(发现[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(确认[^。；;，,]{2,48})",
                r"([\u4e00-\u9fffA-Za-z·]{2,10})[^。；;，,]{0,36}(意识到[^。；;，,]{2,48})",
            ):
                match = re.search(pattern, text)
                if match:
                    subject = re.sub(
                        r"(身穿|穿着|戴着|黑色|白色|灰色|红色|蓝色|米色|深色|浅色|中年|年轻|男性|女性|男子|女子|男人|女人|角色)",
                        "",
                        match.group(1),
                    ).strip() or match.group(1).strip()
                    return f"{subject}{match.group(2)}"
            for pattern in (
                r"(意识到[^。；;，,]{4,62})",
                r"(发现[^。；;，,]{4,62})",
                r"(确认[^。；;，,]{4,62})",
                r"(查到[^。；;，,]{4,62})",
                r"(锁定[^。；;，,]{4,62})",
                r"(显示出[^。；;，,]{4,62})",
                r"(指向[^。；;，,]{4,62})",
                r"(证明[^。；;，,]{4,62})",
                r"(拒绝作证[^。；;，,]{0,50})",
                r"(跟踪[^。；;，,]{4,62})",
                r"(下达[^。；;，,]{4,62})",
                r"(弃保潜逃[^。；;，,]{0,50})",
                r"(送他走[^。；;，,]{0,50})",
                r"(撒谎[^。；;，,]{0,50})",
                r"(通风报信[^。；;，,]{0,50})",
                r"(申请[^。；;，,]{4,62})",
                r"(冻结[^。；;，,]{4,62})",
                r"(资金[^。；;，,]{0,32}(?:转移|调走|流向|进入)[^。；;，,]{0,42})",
                r"(账户[^。；;，,]{0,32}(?:冻结|转移|调走|指向|关联)[^。；;，,]{0,42})",
                r"(证据[^。；;，,]{0,32}(?:指向|证明|暴露|牵出)[^。；;，,]{0,42})",
                r"(线索[^。；;，,]{0,32}(?:指向|证明|牵出|串起)[^。；;，,]{0,42})",
                r"((?:把|将)[^。；;，,]{2,48}(?:证据|线索|资料|文件|钱|资金|账户|合同|协议)[^。；;，,]{0,36})",
                r"(逃走[^。；;，,]{0,50})",
            ):
                match = re.search(pattern, text)
                if match:
                    return match.group(1).strip(" ，,；;。")
            if re.search(
                r"(男性|女性|男子|女子|男人|女人|角色|表情|神色|眼神|眉头|身穿|穿着|戴着|"
                r"走廊|病床|病房|办公室|会议室|停车场|天台|房间|车内|画面|镜头)",
                compact,
            ):
                return ""
        return text

    def append_video_copywriting_story_spine_unique(self, items, text, reference_text="", limit=180):
        text = self.normalize_video_copywriting_story_spine_piece(text, reference_text=reference_text, limit=limit)
        if not text:
            return False
        normalized = re.sub(r"[^\w\u4e00-\u9fff]", "", text).lower()
        if not normalized:
            return False
        for existing in items:
            existing_norm = re.sub(r"[^\w\u4e00-\u9fff]", "", str(existing or "")).lower()
            if not existing_norm:
                continue
            if normalized == existing_norm:
                return False
            short, long = sorted((normalized, existing_norm), key=len)
            if len(short) >= 8 and short in long:
                return False
        items.append(text)
        return True

    def get_video_copywriting_story_spine_entry_text(self, entry):
        if not isinstance(entry, dict):
            return ""
        for key in ("sentence", "cut_text", "evidence_sentence", "narrative", "text"):
            value = str(entry.get(key) or "").strip()
            if value:
                return value
        return ""

    def get_video_copywriting_story_spine_entry_text_candidates(self, entry):
        if not isinstance(entry, dict):
            return []
        result = []
        for key in ("sentence", "cut_text", "evidence_sentence", "narrative", "text"):
            value = str(entry.get(key) or "").strip()
            if value and value not in result:
                result.append(value)
        return result

    def normalize_video_copywriting_story_spine_dialogue_role(self, role, raw_text="", reference_text=""):
        raw_role = str(role or "").strip()
        if not raw_role:
            return ""
        candidates = [part for part in re.split(r"\s*(?:/|、|,|，|\|)\s*", raw_role) if part]
        if not candidates:
            candidates = [raw_role]
        for candidate in reversed(candidates):
            candidate = candidate.strip()
            if hasattr(self, "normalize_video_copywriting_role_alias"):
                try:
                    candidate = self.normalize_video_copywriting_role_alias(candidate, raw_text, reference_text)
                except Exception:
                    pass
            invalid = False
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                try:
                    invalid = self.is_video_copywriting_invalid_dialogue_role(candidate)
                except Exception:
                    invalid = False
            if candidate and not invalid:
                return candidate
        return ""

    def get_video_copywriting_story_spine_dialogue_body_key(self, dialogue, reference_text=""):
        text = str(dialogue or "").strip()
        body = text
        if hasattr(self, "split_video_copywriting_inline_dialogue_role"):
            try:
                _role, parsed_body = self.split_video_copywriting_inline_dialogue_role(text, reference_text=reference_text)
                body = parsed_body or body
            except Exception:
                body = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", text)
        else:
            body = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", text)
        if hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
            try:
                return self.normalize_video_copywriting_dialogue_match_text(body)
            except Exception:
                pass
        return re.sub(r"[^\w\u4e00-\u9fff]", "", str(body or "")).lower()

    def append_video_copywriting_story_spine_unique_dialogue(self, result, dialogue, reference_text=""):
        dialogue = str(dialogue or "").strip()
        role = ""
        body = dialogue
        match = re.match(r"^\s*\[([^\]\n]{1,24})\]\s*(.+?)\s*$", dialogue)
        if match:
            role = match.group(1).strip()
            body = match.group(2).strip()
        body = self.clean_video_copywriting_story_spine_dialogue_body_for_prompt(
            body,
            reference_text=reference_text,
        )
        if not body:
            return False
        if hasattr(self, "is_video_copywriting_non_quotable_dialogue_text"):
            try:
                if self.is_video_copywriting_non_quotable_dialogue_text(f"[{role}]{body}" if role else body):
                    return False
            except Exception:
                pass
        if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable"):
            try:
                if not self.is_video_copywriting_writing_dialogue_line_usable(body):
                    return False
            except Exception:
                pass
        if role and hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
            try:
                if self.is_video_copywriting_invalid_dialogue_role(role):
                    return False
            except Exception:
                pass
        dialogue = f"[{role}]{body}" if role else body
        key = self.get_video_copywriting_story_spine_dialogue_body_key(dialogue, reference_text=reference_text)
        if not dialogue or not key:
            return False
        for index, old in enumerate(list(result)):
            old_key = self.get_video_copywriting_story_spine_dialogue_body_key(old, reference_text=reference_text)
            if not old_key:
                continue
            if key == old_key:
                return False
            if len(key) >= 6 and len(old_key) >= 6 and (key in old_key or old_key in key):
                if len(key) > len(old_key):
                    result[index] = dialogue
                    return True
                return False
        result.append(dialogue)
        return True

    def clean_video_copywriting_story_spine_dialogue_body_for_prompt(self, body, reference_text=""):
        body = str(body or "").strip()
        if not body:
            return ""
        body = repair_video_copywriting_known_asr_ocr_dialogue_errors(body, context=reference_text)
        body = re.sub(r"^\s*[（(]\s*[^（）()\n]{1,12}?\s*[）)]\s*[:：]?\s*", "", body)
        body = re.sub(r"[【\[]\s*环境音\s*[】\]][^，,；;。！？!?]{0,16}", "", body)
        body = re.sub(r"(?:关门声|敲门声|喝水声|杯子碰撞声|音乐声|电话铃声)$", "", body)
        body = re.sub(r"\s+", " ", body).strip(" ，,；;。")
        if hasattr(self, "is_video_copywriting_commentary_narration_dialogue_text"):
            try:
                if self.is_video_copywriting_commentary_narration_dialogue_text(body):
                    return ""
            except Exception:
                pass
        body = re.sub(r"(你知道的)(?:动手|把手放桌上|手放桌上).*$", r"\1", body)
        body = re.sub(r"(不准给他求情[^。！？!?]{0,28})(?:动手|把手放桌上|手放桌上).*$", r"\1", body)
        if re.search(r"(?:伸手|转身|低头|抬头|坐到|走到|拿起|放下|拉住|挣脱|身体前倾|眼神|表情|神色)", body):
            if not re.search(r"(我|你|他|她|我们|你们|不要|别|为什么|怎么|给我|告诉|放手|留下|离开|求你)", body):
                return ""
        if hasattr(self, "is_video_copywriting_commentary_narration_dialogue_text"):
            try:
                if self.is_video_copywriting_commentary_narration_dialogue_text(body):
                    return ""
            except Exception:
                pass
        return body.strip(" ，,；;。")

    def append_video_copywriting_story_spine_dialogue_line(self, result, role, body, context_text="", reference_text=""):
        body = str(body or "").strip()
        if not body:
            return False
        if hasattr(self, "normalize_video_copywriting_evidence_dialogue_text"):
            try:
                body = self.normalize_video_copywriting_evidence_dialogue_text(body)
            except Exception:
                pass
        body = self.clean_video_copywriting_story_spine_dialogue_body_for_prompt(
            re.sub(r"\s+", " ", str(body or "")).strip(" ，,；;。"),
            reference_text=reference_text,
        )
        if not body:
            return False
        parsed_role = ""
        parsed_body = body
        if hasattr(self, "split_video_copywriting_inline_dialogue_role"):
            try:
                parsed_role, parsed_body = self.split_video_copywriting_inline_dialogue_role(
                    body,
                    reference_text=reference_text,
                )
            except Exception:
                parsed_role, parsed_body = "", body
        if parsed_role:
            role = parsed_role
            body = parsed_body
        role = self.normalize_video_copywriting_story_spine_dialogue_role(
            role,
            raw_text="；".join(part for part in (body, context_text) if str(part or "").strip()),
            reference_text=reference_text,
        )
        body = str(body or "").strip(" ，,；;。")
        if not body:
            return False
        if hasattr(self, "is_video_copywriting_non_quotable_dialogue_text"):
            try:
                if self.is_video_copywriting_non_quotable_dialogue_text(body):
                    return False
            except Exception:
                pass
        if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable"):
            try:
                if not self.is_video_copywriting_writing_dialogue_line_usable(body):
                    return False
            except Exception:
                pass
        compact = re.sub(r"[^\w\u4e00-\u9fff]", "", body)
        if len(compact) < 2 or len(compact) > 110:
            return False
        if not role and hasattr(self, "infer_video_copywriting_stable_identity_from_context"):
            try:
                role = self.infer_video_copywriting_stable_identity_from_context(
                    "；".join(part for part in (body, context_text, reference_text) if str(part or "").strip())
                )
            except Exception:
                role = ""
        if not role:
            return False
        if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
            try:
                if self.is_video_copywriting_invalid_dialogue_role(role):
                    return False
            except Exception:
                pass
        formatted = f"[{role}]{body}" if role and len(role) <= 10 else body
        return self.append_video_copywriting_story_spine_unique_dialogue(result, formatted, reference_text=reference_text)

    def extract_video_copywriting_story_spine_marked_dialogues(self, text, context_text="", reference_text=""):
        field = str(text or "").strip()
        if not field:
            return []
        if "|" in field:
            field = field.split("|")[-1].strip()
        field = re.sub(r"^\s*\[\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)[^\]]+\]\s*", "", field)
        field = re.sub(r"^\s*(?:对白证据|对白理解线索|声音/对白线索|原声对白|原声|台词|字幕|声音|字幕/声音)\s*[:：]\s*", "", field)
        matches = list(
            re.finditer(
                r"(?:\[([^\]\n]{1,50})\]\s*[:：]?|(?<![\w\u4e00-\u9fff])([A-Za-z0-9·・\u4e00-\u9fff]{1,16})\s*[:：]\s*)",
                field,
            )
        )
        if not matches:
            return []
        result = []
        for index, match in enumerate(matches):
            raw_role = match.group(1) or match.group(2) or ""
            body_start = match.end()
            body_end = matches[index + 1].start() if index + 1 < len(matches) else len(field)
            body = field[body_start:body_end].strip()
            if not body:
                continue
            role = self.normalize_video_copywriting_story_spine_dialogue_role(
                raw_role,
                raw_text="；".join(part for part in (body, context_text) if str(part or "").strip()),
                reference_text=reference_text,
            )
            for part_index, part in enumerate(re.split(r"\s*/\s*", body)):
                part = str(part or "").strip()
                if not part:
                    continue
                part_role = role if part_index == 0 else ""
                self.append_video_copywriting_story_spine_dialogue_line(
                    result,
                    part_role,
                    part,
                    context_text=context_text,
                    reference_text=reference_text,
                )
        return result

    def get_video_copywriting_story_spine_entry_dialogues(self, entry, reference_text=""):
        if not isinstance(entry, dict):
            return []
        result = []
        context_text = "；".join(
            str(entry.get(key) or "").strip()
            for key in ("narrative", "text", "sentence", "visual", "shot")
            if str(entry.get(key) or "").strip()
        )
        full_dialogue = str(entry.get("dialogue") or "").strip()
        for dialogue in self.extract_video_copywriting_story_spine_marked_dialogues(
            full_dialogue,
            context_text=context_text,
            reference_text=reference_text,
        ):
            self.append_video_copywriting_story_spine_unique_dialogue(result, dialogue, reference_text=reference_text)
        raw_items = []
        for item in entry.get("dialogues") or []:
            item = str(item or "").strip()
            if not item:
                continue
            if item.startswith("[") and "]" not in item:
                continue
            if not item.startswith("[") and re.match(r"^[^\[\]\n]{1,16}\]\s*.+", item):
                item = "[" + item
            raw_items.append(item)
        if not raw_items and full_dialogue:
            if hasattr(self, "split_video_copywriting_multi_dialogue"):
                try:
                    raw_items.extend(self.split_video_copywriting_multi_dialogue(full_dialogue))
                except Exception:
                    raw_items.append(full_dialogue)
            else:
                raw_items.append(full_dialogue)
        for raw in raw_items:
            raw = str(raw or "").strip()
            if not raw:
                continue
            role = ""
            body = raw
            bracket_match = re.match(r"^\s*\[([^\]\n]{1,80})\]\s*(.+?)\s*$", raw)
            if bracket_match and re.search(r"[/、,，|]", bracket_match.group(1)):
                for candidate in reversed([part for part in re.split(r"\s*(?:/|、|,|，|\|)\s*", bracket_match.group(1)) if part]):
                    candidate = candidate.strip()
                    if hasattr(self, "normalize_video_copywriting_role_alias"):
                        try:
                            candidate = self.normalize_video_copywriting_role_alias(candidate, raw, reference_text)
                        except Exception:
                            pass
                    invalid = False
                    if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                        try:
                            invalid = self.is_video_copywriting_invalid_dialogue_role(candidate)
                        except Exception:
                            invalid = False
                    if candidate and not invalid:
                        role = candidate
                        body = bracket_match.group(2).strip()
                        break
            if hasattr(self, "split_video_copywriting_inline_dialogue_role"):
                try:
                    parsed_role, parsed_body = self.split_video_copywriting_inline_dialogue_role(raw, reference_text=reference_text)
                    if parsed_role or not role:
                        role, body = parsed_role, parsed_body
                except Exception:
                    if not role:
                        role, body = "", raw
            body = str(body or "").strip()
            if not body:
                continue
            body = repair_video_copywriting_known_asr_ocr_dialogue_errors(
                body,
                context="；".join(part for part in (context_text, reference_text) if str(part or "").strip()),
            )
            body = self.repair_video_copywriting_common_name_compound_drifts(
                body,
                context="；".join(part for part in (context_text, reference_text) if str(part or "").strip()),
            )
            body = self.clean_video_copywriting_story_spine_dialogue_body_for_prompt(
                body,
                reference_text="；".join(part for part in (context_text, reference_text) if str(part or "").strip()),
            )
            if hasattr(self, "is_video_copywriting_non_quotable_dialogue_text"):
                try:
                    if self.is_video_copywriting_non_quotable_dialogue_text(body):
                        continue
                except Exception:
                    pass
            if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable"):
                try:
                    if not self.is_video_copywriting_writing_dialogue_line_usable(body):
                        continue
                except Exception:
                    pass
            compact = re.sub(r"[^\w\u4e00-\u9fff]", "", body)
            if len(compact) < 2 or len(compact) > 90:
                continue
            if not role and hasattr(self, "infer_video_copywriting_stable_identity_from_context"):
                try:
                    role = self.infer_video_copywriting_stable_identity_from_context(
                        "；".join(part for part in (body, context_text, reference_text) if str(part or "").strip())
                    )
                except Exception:
                    role = ""
            if role and hasattr(self, "normalize_video_copywriting_role_alias"):
                try:
                    role = self.normalize_video_copywriting_role_alias(role, context_text, reference_text)
                except Exception:
                    pass
            formatted = f"[{role}]{body}" if role and len(role) <= 10 else body
            if not any(re.sub(r"\s+", "", formatted) == re.sub(r"\s+", "", item) for item in result):
                result.append(formatted)
        return result

    def summarize_video_copywriting_story_spine_actions(self, entries, reference_text="", max_items=3):
        items = []
        for entry in entries or []:
            for dialogue_fact in self.build_video_copywriting_dialogue_story_facts_from_entry(
                entry,
                reference_text=reference_text,
                max_items=2,
            ):
                if len(items) >= max_items:
                    break
                self.append_video_copywriting_story_spine_unique(
                    items,
                    dialogue_fact,
                    reference_text=reference_text,
                    limit=150,
                )
            if len(items) >= max_items:
                break
            text_candidates = self.get_video_copywriting_story_spine_entry_text_candidates(entry)
            if not text_candidates:
                continue
            text = "\n".join(text_candidates)
            for part in re.split(r"[。；;]\s*", text):
                if len(items) >= max_items:
                    break
                part = self.rewrite_video_copywriting_oral_story_piece(part)
                if not part:
                    continue
                if self.is_video_copywriting_oral_story_low_signal_piece(part):
                    continue
                self.append_video_copywriting_story_spine_unique(
                    items,
                    part,
                    reference_text=reference_text,
                    limit=150,
                )
            if len(items) >= max_items:
                break
        return "；".join(items)

    def clean_video_copywriting_dialogue_body_for_story_fact(self, body, context=""):
        body = str(body or "").strip()
        body = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", body)
        body = self.clean_video_copywriting_story_spine_dialogue_body_for_prompt(body, reference_text=context)
        body = repair_video_copywriting_known_asr_ocr_dialogue_errors(body, context=context)
        body = self.repair_video_copywriting_common_name_compound_drifts(body, context=context)
        body = re.sub(r"^\s*[\(（][^()（）]{1,14}[\)）]\s*[:：]?\s*", "", body)
        body = re.sub(r"^(?:低声|沉声|急促|愤怒|严肃|冷淡|理直气壮|虚弱|哽咽|语气[^：:]{1,8})[:：]\s*", "", body)
        body = re.sub(r"\s+", " ", body).strip(" ，,；;。")
        if not body:
            return ""
        compact = re.sub(r"\s+", "", body)
        if len(compact) < 4 or len(compact) > 92:
            return ""
        if re.fullmatch(r"(早|好|好的|谢谢|是的|明白|嗯|啊|哦|喂|没事|不好意思|可以|不可以)[。.!！?？]*", compact):
            return ""
        if re.search(r"(字幕|歌词|画面|镜头|特写|中景|全景|切至|切回|背景音乐)", compact):
            return ""
        if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable"):
            try:
                if not self.is_video_copywriting_writing_dialogue_line_usable(body):
                    return ""
            except Exception:
                pass
        return body

    def build_video_copywriting_dialogue_story_fact(self, role, body, context_text="", reference_text="", limit=96):
        body = self.clean_video_copywriting_dialogue_body_for_story_fact(
            body,
            context="；".join(part for part in (context_text, reference_text) if str(part or "").strip()),
        )
        if not body:
            return ""
        role = self.normalize_video_copywriting_story_spine_dialogue_role(
            role,
            raw_text="；".join(part for part in (body, context_text) if str(part or "").strip()),
            reference_text=reference_text,
        )
        if re.search(r"(身穿|穿着|男性|女性|男子|女子|男声|女声|角色|画外)", role):
            role = ""
        if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
            try:
                if self.is_video_copywriting_invalid_dialogue_role(role):
                    role = ""
            except Exception:
                pass
        if not role:
            return ""
        quote = self.normalize_video_copywriting_story_spine_piece(
            body,
            reference_text=reference_text,
            limit=max(24, int(limit or 96) - 12),
        )
        if not quote:
            return ""
        summary = f"{role}说“{quote}”"
        summary = self.normalize_video_copywriting_story_spine_piece(summary, reference_text=reference_text, limit=limit)
        if not summary or self.is_video_copywriting_oral_story_low_signal_piece(summary):
            return ""
        return summary

    def build_video_copywriting_dialogue_story_facts_from_entry(self, entry, reference_text="", max_items=2):
        if not isinstance(entry, dict):
            return []
        facts = []
        context_text = "；".join(
            str(entry.get(key) or "").strip()
            for key in ("evidence_sentence", "sentence", "narrative", "text")
            if str(entry.get(key) or "").strip()
        )
        for raw in self.get_video_copywriting_story_spine_entry_dialogues(entry, reference_text=reference_text):
            role = ""
            body = raw
            match = re.match(r"^\s*\[([^\]\n]{1,20})\]\s*(.+?)\s*$", str(raw or "").strip())
            if match:
                role = match.group(1).strip()
                body = match.group(2).strip()
            fact = self.build_video_copywriting_dialogue_story_fact(
                role,
                body,
                context_text=context_text,
                reference_text=reference_text,
                limit=96,
            )
            if fact:
                self.append_video_copywriting_story_spine_unique(facts, fact, reference_text=reference_text, limit=96)
            if len(facts) >= int(max_items or 2):
                break
        return facts

    def collect_video_copywriting_story_spine_dialogue_group(self, entries, reference_text="", max_items=6):
        dialogues = []
        for entry in entries or []:
            for dialogue in self.get_video_copywriting_story_spine_entry_dialogues(entry, reference_text=reference_text):
                self.append_video_copywriting_story_spine_unique_dialogue(dialogues, dialogue, reference_text=reference_text)
                if len(dialogues) >= max_items:
                    return " / ".join(dialogues)
        return " / ".join(dialogues)

    def collect_video_copywriting_story_spine_raw_dialogue_group(
        self,
        evidence_dir,
        start,
        end,
        reference_text="",
        context_text="",
        max_items=6,
    ):
        try:
            start = float(start or 0.0)
            end = float(end or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        cache = getattr(self, "video_copywriting_story_spine_raw_dialogue_group_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_story_spine_raw_dialogue_group_cache = cache
        cache_key = (
            str(evidence_dir),
            round(start, 2),
            round(end, 2),
            int(max_items or 6),
            id(reference_text),
            len(str(reference_text or "")),
            hash(str(context_text or "")),
        )
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        if len(cache) > 512:
            cache.clear()
        dialogues = []
        for raw in self.iter_video_copywriting_raw_timeline_range(evidence_dir, start, end, pad=1.0):
            for dialogue in self.extract_video_copywriting_story_spine_marked_dialogues(
                raw,
                context_text=context_text or raw,
                reference_text=reference_text,
            ):
                self.append_video_copywriting_story_spine_unique_dialogue(dialogues, dialogue, reference_text=reference_text)
                if len(dialogues) >= max_items:
                    result = " / ".join(dialogues)
                    cache[cache_key] = result
                    return result
        result = " / ".join(dialogues)
        cache[cache_key] = result
        return result

    def sanitize_video_copywriting_oral_dialogue_group_for_prompt(self, dialogue_group, reference_text=""):
        cleaned = []
        context = re.sub(r"\s+", "", str(reference_text or "") + "\n" + str(dialogue_group or ""))
        confirmed_roles = []
        if hasattr(self, "extract_video_copywriting_confirmed_role_names"):
            try:
                confirmed_roles = self.extract_video_copywriting_confirmed_role_names(reference_text)
            except Exception:
                confirmed_roles = []
        for raw in re.split(r"\s*/\s*", str(dialogue_group or "")):
            raw = str(raw or "").strip()
            if not raw:
                continue
            raw_before_repair = raw
            if re.search(r"(背景音乐歌词|片尾曲|文字幕|李宗盛|演职员|工作人员名单)", raw_before_repair):
                continue
            raw = repair_video_copywriting_known_asr_ocr_dialogue_errors(raw, context=reference_text)
            raw = self.repair_video_copywriting_common_name_compound_drifts(raw, context=reference_text)
            raw = self.normalize_video_copywriting_story_name_aliases(raw, reference_text=reference_text)
            raw = self.repair_video_copywriting_common_name_compound_drifts(raw, context=reference_text)
            if not raw:
                continue
            if re.search(r"(背景音乐歌词|片尾曲|文字幕|李宗盛|演职员|工作人员名单)", raw):
                continue
            role = ""
            body = raw
            match = re.match(r"^\s*\[([^\]\n]{1,24})\]\s*(.+?)\s*$", raw)
            if match:
                role = match.group(1).strip()
                body = match.group(2).strip()
            if role in {"服务员", "电话里的女声", "画外音", "背景音乐歌词", "理直气壮"}:
                continue
            if re.search(r"(身穿|穿着|戴着|颜色|黑色|白色|灰色|红色|蓝色|米色|深色|浅色|男性|女性|男子|女子|角色|外籍)", role):
                if "法官" in role:
                    role = "法官"
                elif "律师" in role:
                    role = "律师"
                elif "调查员" in role:
                    role = "调查员"
                else:
                    role = ""
            if re.search(r"(服务员|早餐|咖啡|面包|餐车|账单|签个名字|优质的早餐)", role + body):
                continue
            if hasattr(self, "is_video_copywriting_non_quotable_dialogue_text"):
                try:
                    if self.is_video_copywriting_non_quotable_dialogue_text(body):
                        continue
                except Exception:
                    pass
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                try:
                    if role and self.is_video_copywriting_invalid_dialogue_role(role):
                        role = ""
                except Exception:
                    pass
            body = self.clean_video_copywriting_story_spine_dialogue_body_for_prompt(
                body,
                reference_text=reference_text,
            )
            body = self.normalize_video_copywriting_story_name_aliases(body, reference_text=reference_text)
            body = self.repair_video_copywriting_common_name_compound_drifts(body, context=reference_text)
            if hasattr(self, "is_video_copywriting_writing_dialogue_line_usable"):
                try:
                    if not self.is_video_copywriting_writing_dialogue_line_usable(body):
                        continue
                except Exception:
                    pass
            addressed = ""
            if hasattr(self, "extract_video_copywriting_addressed_role"):
                try:
                    addressed = self.extract_video_copywriting_addressed_role(body)
                except Exception:
                    addressed = ""
            if addressed:
                addressed = re.sub(r"\s+", "", str(addressed or ""))
                role_key = re.sub(r"\s+", "", str(role or ""))
                confirmed_keys = {re.sub(r"\s+", "", str(item or "")) for item in confirmed_roles or []}
                if not role_key or role_key == addressed:
                    if addressed not in confirmed_keys:
                        continue
            compact = re.sub(r"[^\w\u4e00-\u9fff]", "", body)
            if len(compact) < 4 or len(compact) > 90:
                continue
            item = f"[{role}]{body}" if role else body
            self.append_video_copywriting_story_spine_unique_dialogue(cleaned, item, reference_text=reference_text)
            if len(cleaned) >= 4:
                break
        return " / ".join(cleaned)

    def is_video_copywriting_low_value_story_spine_detail(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        if self.is_video_copywriting_high_value_visual_story_detail(compact):
            return False
        if self.is_video_copywriting_raw_visual_inventory_detail(compact):
            return True
        core_markers = (
            r"电话|手机|短信|信|照片|录音|监控|证据|线索|资料|文件|钥匙|合同|协议|账|钱|账户|交易|"
            r"父亲|母亲|儿子|女儿|妻子|丈夫|兄弟|姐妹|朋友|恋人|亲人|医院|葬礼|离婚|新闻|记者|"
            r"警察|警方|调查|搜查|审讯|追问|报警|逃|追|抓|失踪|不见|离开|回来|受伤|倒下|"
            r"真相|秘密|身份|误会|背叛|摊牌|反转|结局|尾声"
        )
        if re.search(core_markers, compact):
            return False
        return bool(
            re.search(
                r"(剪辑影片|剪辑视频|电脑桌前|跳舞姿势|被逗笑|打趣|闲聊|云吞|喂食|"
                r"酒杯寒暄|宾客敬酒|日常过场|生活过场|短暂过渡)",
                compact,
            )
        )

    def is_video_copywriting_high_value_visual_story_detail(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        return bool(VIDEO_COPYWRITING_HIGH_VALUE_VISUAL_DETAIL_PATTERN.search(compact))

    def is_video_copywriting_raw_visual_inventory_detail(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        if self.is_video_copywriting_high_value_visual_story_detail(compact):
            return False
        detail_terms = set(
            re.findall(
                r"(沙发|茶几|桌边|手提包|行李箱|行李|衣物|衣服|衣着|身体前倾|手臂|伸手|拉扯|"
                r"站位|表情|神色|眼神|眉头|黑色|白色|灰色|棕色|深色|浅色|敞开|外翻|"
                r"身穿|穿着|戴着|坐到|坐在|站在|走到|靠近|转身|低头|抬头|回头)",
                compact,
            )
        )
        if not detail_terms:
            return False
        hard_story_markers = (
            r"证据|线索|资料|文件|录音|监控|照片|账户|交易|合同|协议|资金|"
            r"报警|调查|审问|追问|搜查|发现|确认|查到|锁定|证明|指向|"
            r"威胁|命令|拒绝|质问|反驳|对峙|摊牌|逃走|潜逃|抓|救|受伤|倒下|真相|结局"
        )
        if len(detail_terms) >= 4:
            return not re.search(hard_story_markers, compact)
        if len(detail_terms) >= 2 and not re.search(hard_story_markers + r"|离婚|分手|离开|求情|挽留", compact):
            return True
        return False

    def collect_video_copywriting_story_spine_raw_detail_group(
        self,
        evidence_dir,
        start,
        end,
        reference_text="",
        max_items=3,
    ):
        try:
            start = float(start or 0.0)
            end = float(end or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        cache = getattr(self, "video_copywriting_story_spine_raw_detail_group_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_story_spine_raw_detail_group_cache = cache
        cache_key = (
            str(evidence_dir),
            round(start, 2),
            round(end, 2),
            int(max_items or 3),
            id(reference_text),
            len(str(reference_text or "")),
        )
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        if len(cache) > 512:
            cache.clear()
        details = []
        for raw in self.iter_video_copywriting_raw_timeline_range(evidence_dir, start, end, pad=0.5):
            line = self.normalize_video_copywriting_bucket_line_for_writing(raw)
            if not line:
                continue
            if self.is_video_copywriting_low_value_story_spine_detail(line):
                continue
            parts = [part.strip() for part in line.split("|") if part.strip()]
            if len(parts) >= 3:
                compact = "；".join(parts[:3])
            else:
                compact = line
            compact = re.sub(
                r"(无明显对白|无明显原声对白|无明确对白|无可引用对白|背景音乐|环境声|音乐持续|低沉配乐)",
                "",
                compact,
            )
            compact = re.sub(r"\s+", " ", compact).strip(" ；;，,。")
            if not compact:
                continue
            if self.is_video_copywriting_raw_visual_inventory_detail(compact):
                continue
            self.append_video_copywriting_story_spine_unique(
                details,
                compact,
                reference_text=reference_text,
                limit=170,
            )
            if len(details) >= int(max_items or 3):
                break
        result = self.sanitize_video_copywriting_oral_edit_anchor_group(
            " / ".join(details),
            reference_text=reference_text,
        )
        cache[cache_key] = result
        return result

    def sanitize_video_copywriting_oral_edit_anchor_group(self, detail_group, reference_text=""):
        anchors = []
        for raw in re.split(r"\s*/\s*", str(detail_group or "")):
            item = str(raw or "").strip()
            if not item:
                continue
            if re.search(r"(文字幕|李宗盛|演职员|工作人员名单|字幕滚动|片尾|纯黑背景|背景音乐歌词|片尾曲|男声演唱)", item):
                continue
            time_match = re.search(r"(\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)\s*\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?)", item)
            time_prefix = (time_match.group(1).replace(" ", "") + " ") if time_match else ""
            item = re.sub(r"^\s*\[[^\]]+\]\s*", "", item)
            item = re.sub(r"^\s*\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)\s*\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*", "", item)
            item = re.sub(r"(?:[；;]\s*)?(?:解说|旁白|观众)[^/]*$", "", item)
            if re.search(r"^\s*(?:解说|旁白|观众)", item):
                continue
            if re.search(r"(?:这里的节奏|动作戏的爽点|拉片|影评|口播|文案|导演|编剧|镜头语言)", item):
                continue
            item = re.sub(r"(?:远景|中景|近景|特写|全景|中全景|中近景|过肩|固定|跟随|推|摇|升降|切换|转场|镜头|画面|拍摄|拉近|拉远)", "", item)
            item = re.sub(r"(?:身穿|穿着)[^，。；;、,]{1,18}的", "", item)
            item = re.sub(r"(?:身穿|穿着)[^，。；;、,]{1,18}[、,，]", "", item)
            item = re.sub(r"戴着[^，。；;、,]{1,16}的", "", item)
            item = re.sub(r"【[^】]{1,24}】", "", item)
            item = re.sub(r"(?:无对白|环境音|音乐声|风声|脚步声|相机快门声|手机触碰声|车辆行驶声|纸张摩擦声|鼠标点击声|悬疑起)", "", item)
            item = re.sub(r"\s+", "", item).strip(" ，,；;。")
            if not item:
                continue
            if re.search(r"(服务员|早餐|咖啡|面包|餐车|账单|签字|咀嚼)", item):
                continue
            item = re.sub(r"[:：].*$", "", item)
            item = self.normalize_video_copywriting_story_name_aliases(item, reference_text=reference_text)
            item = self.extract_video_copywriting_story_core_from_visual_piece(item)
            item = self.rewrite_video_copywriting_oral_story_piece(item)
            if not self.is_video_copywriting_high_value_visual_story_detail(item):
                item = re.sub(r"(男性|女性|男子|女子|男人|女人|角色)[^，。；;]{0,12}", "", item)
            item = re.sub(r"\s+", "", item).strip(" ，,；;。")
            if not item or self.is_video_copywriting_oral_story_low_signal_piece(item):
                continue
            if self.is_video_copywriting_raw_visual_inventory_detail(item):
                continue
            item = item[:54].rstrip("，,；;。")
            if len(item) < 4:
                continue
            anchor = time_prefix + item
            if anchor not in anchors:
                anchors.append(anchor)
            if len(anchors) >= 2:
                break
        return " / ".join(anchors)

    def describe_video_copywriting_story_spine_duration(self, start, end):
        try:
            duration = max(float(end or 0.0) - float(start or 0.0), 0.0)
        except (TypeError, ValueError):
            duration = 0.0
        if duration <= 0:
            return "节奏参考：证据时长未知"
        if duration <= 8.0:
            return "节奏参考：极短画面"
        if duration <= 18.0:
            return "节奏参考：短场面"
        if duration <= 45.0:
            return "节奏参考：中等场面"
        return "节奏参考：长场面或连续段落"

    def has_video_copywriting_generic_story_event(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        return bool(
            re.search(
                r"(开场|出场|第一次|发现|看到|听到|知道|意识到|决定|选择|拒绝|同意|命令|质问|反驳|争吵|"
                r"对峙|谈判|求情|威胁|报警|调查|审问|追问|搜查|寻找|追踪|跟踪|逃|跑|躲|抓|救|"
                r"受伤|倒下|失踪|不见|离开|回来|出现|打开|递给|交给|拿出|收到|打电话|发短信|"
                r"证据|线索|资料|文件|照片|录音|监控|手机|电话|钥匙|信|钱|账户|交易|合同|协议|"
                r"秘密|真相|身份|计划|陷阱|误会|背叛|摊牌|反转|结局|最后|尾声)",
                compact,
            )
        )

    def infer_video_copywriting_story_spine_focus(self, group_text, next_preview=""):
        compact = re.sub(r"\s+", "", str(group_text or ""))
        if not self.has_video_copywriting_generic_story_event(compact):
            return "低信息过场", "一句桥接即可，不展开服装、站位、走路、餐饮、环境和重复小动作，把篇幅留给人物选择和后果"
        if re.search(r"(开场|一开场|刚开始|第一次|初次|出场|故事从|故事要从)", compact):
            return "开场入局", "先交代人物处境、关系压力和第一处麻烦，让观众知道为什么要继续看"
        if re.search(r"(家人|父亲|母亲|儿子|女儿|妻子|丈夫|兄弟|姐妹|朋友|恋人|亲人|离婚|葬礼|告别)", compact):
            return "关系压力", "讲清这场关系怎样改变人物选择，先接住情绪，再推进下一步行动"
        if re.search(r"(发现|看到|听到|知道|意识到|证据|线索|资料|文件|照片|录音|监控|手机|电话|信|钥匙|账|钱|账户|交易|合同|协议)", compact):
            return "线索推进", "讲清这条线索从哪里来、指向谁、让局势发生什么变化，不要写成文件动作清单"
        if re.search(r"(调查|审问|追问|搜查|寻找|追踪|跟踪|核对|验证|查到|锁定|确认|排查)", compact):
            return "调查推进", "讲清角色为什么追到这里、查到了什么、下一步缺口在哪里"
        if re.search(r"(拒绝|反驳|质问|争吵|对峙|谈判|求情|威胁|命令|阻止|打断|冲突|失控)", compact):
            return "冲突升级", "讲清双方立场和压力怎么顶到明面上，用人物选择带动情绪，不要靠空转场"
        if re.search(r"(逃|跑|躲|追|抓|失踪|不见|离开|消失|找不到|追不上|报警|救|受伤|倒下)", compact):
            return "局势失控", "讲清谁脱离原本安排、谁被迫追上去，以及这一步造成的直接后果"
        if re.search(r"(真相|原来|秘密|身份|幕后|背叛|承认|摊牌|反转|揭开|骗|谎)", compact):
            return "真相揭开", "只揭示当前时间点已经确认的事实，把后文答案留到影片实际揭开处"
        if re.search(r"(最后|结局|尾声|字幕|离别|告别|墓|葬|多年后|后来|收束)", compact):
            return "尾声收束", "按影片实际片尾交代人物选择和代价，不补编证据没有确认的结论"
        if next_preview:
            return "剧情推进", f"先讲本场人物被什么事卡住，再自然承接到下一拍：{next_preview}"
        return "剧情推进", "先讲场面，再讲人物动机、动作推进和直接后果，不能只写成画面摘要"

    def collect_video_copywriting_story_spine_text_anchors(self, evidence_dir, start, end, reference_text="", max_items=2):
        anchors = []
        try:
            start = float(start or 0.0)
            end = float(end or start)
        except (TypeError, ValueError):
            start, end = 0.0, 0.0
        for raw in self.iter_video_copywriting_raw_timeline_range(evidence_dir, start, end, pad=1.0):
            if not re.search(r"(字幕|文字|手写|出现[“\"《]|左下出现|右侧出现|画面.*出现)", raw):
                continue
            cleaned = re.sub(r"^\[[^\]]+\]\s*", "", raw)
            cleaned = re.sub(r"\s*\|\s*", "，", cleaned)
            self.append_video_copywriting_story_spine_unique(
                anchors,
                cleaned,
                reference_text=reference_text,
                limit=150,
            )
            if len(anchors) >= max_items:
                break
        return anchors

    def group_video_copywriting_story_spine_entries(self, entries, max_beats=150):
        if not entries:
            return []
        try:
            duration = max(float((entries[-1] or {}).get("end", 0.0) or 0.0), 1.0)
        except (TypeError, ValueError):
            duration = 1.0
        max_beats = max(36, int(max_beats or 132))
        default_span = max(34.0, min(86.0, duration / float(max_beats)))
        groups = []
        current = []
        group_start = None
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                start = float(entry.get("start", 0.0) or 0.0)
                end = float(entry.get("end", start) or start)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            has_text = bool(self.get_video_copywriting_story_spine_entry_text(entry))
            has_dialogue = bool(entry.get("dialogues") or str(entry.get("dialogue") or "").strip())
            if not has_text and not has_dialogue:
                continue
            local_span = min(default_span, 24.0) if start < 300.0 else default_span
            if current and group_start is not None and end - group_start >= local_span and len(current) >= 2:
                groups.append(current)
                current = []
                group_start = None
            if group_start is None:
                group_start = start
            current.append(entry)
        if current:
            groups.append(current)
        while len(groups) > max_beats:
            merged = []
            index = 0
            while index < len(groups):
                if index + 1 < len(groups):
                    merged.append(groups[index] + groups[index + 1])
                    index += 2
                else:
                    merged.append(groups[index])
                    index += 1
            groups = merged
        return groups

    def is_video_copywriting_story_spine_entry_candidate(self, entry, reference_text=""):
        if not isinstance(entry, dict):
            return False
        if entry.get("dialogues") or str(entry.get("dialogue") or "").strip():
            return True
        for text in self.get_video_copywriting_story_spine_entry_text_candidates(entry):
            if not text:
                continue
            if self.is_video_copywriting_oral_story_low_signal_piece(text):
                continue
            if self.is_video_copywriting_oral_story_narration_ready(text):
                return True
        return False

    def select_video_copywriting_story_spine_source_entries(self, final_entries=None, writing_entries=None):
        final_entries = [item for item in (final_entries or []) if isinstance(item, dict)]
        writing_entries = [item for item in (writing_entries or []) if isinstance(item, dict)]
        if not writing_entries:
            return final_entries
        writing_candidates = [
            item
            for item in writing_entries
            if self.is_video_copywriting_story_spine_entry_candidate(item)
        ]
        if len(writing_candidates) >= max(42, int(len(final_entries) * 0.45)):
            return writing_candidates
        final_candidates = [
            item
            for item in final_entries
            if self.is_video_copywriting_story_spine_entry_candidate(item)
        ]
        return final_candidates or writing_candidates or final_entries

    def is_video_copywriting_oral_story_low_signal_piece(self, text):
        compact = re.sub(r"\s+", "", self.collapse_video_copywriting_repeated_story_fragments(str(text or "")))
        if not compact:
            return True
        strong_story = (
            r"(害怕|担心|拒绝|反驳|质问|争吵|对峙|谈判|求情|威胁|命令|决定|选择|同意|"
            r"发现|确认|知道|意识到|查到|锁定|调查|审问|追问|搜查|寻找|追踪|跟踪|"
            r"失踪|不见|逃|跑|离开|回来|报警|受伤|倒下|死亡|救|"
            r"出庭|作证|开庭|保释|证人|被告|法官|律师|证据|线索|资料|U盘|照片|监控|录音|"
            r"账户|交易|合同|协议|钱|资金|秘密|真相|身份|计划|陷阱|背叛|摊牌|反转|结局)"
        )
        strong_event = (
            r"(说“|害怕|担心|拒绝|反驳|质问|争吵|对峙|谈判|求情|威胁|命令|决定|选择|同意|"
            r"发现|确认|知道|意识到|查到|锁定|怀疑|举报|追问|报警|汇报|交代|承认|"
            r"失踪|不见|逃走|逃跑|弃保|潜逃|受伤|倒下|死亡|救|"
            r"出庭|作证|开庭|保释|证人|被告|法官|律师|证据|线索|账户|交易|合同|协议|"
            r"通风报信|冻结|申请|转移|拿走|秘密|真相|身份|计划|陷阱|背叛|摊牌|反转|结局)"
        )
        if re.search(
            r"(画面|镜头|屏幕|文件|资料|照片|白板|会议室|办公室|男性|女性|男人|女人|男子|女子|"
            r"表情|神色|眼神|眉头|身穿|穿着|站起|坐在|走|跑|靠|转身|看着|盯着|拿着|翻看|电脑|手机|病床|医院|病房)",
            compact,
        ) and not re.search(strong_event, compact):
            return True
        if re.search(
            r"(走廊里?快步走着|边走边交谈|并肩前行|坐在床边陪护|眼神交汇|气氛沉重|嘴角微扬|"
            r"露出一抹冷笑|毫不退让地反驳|身体向后靠|受伤的(?:男性|男子|男人)|头部缠着纱布|躺在病床)",
            compact,
        ) and not re.search(r"(拒绝|质问|追问|威胁|要求|发现|确认|意识到|查到|锁定|证据|线索|账户|资金)", compact):
            return True
        if re.search(
            r"(监控屏幕上的画面被放大|屏幕上的画面被放大|画面依次闪过|画面闪过|音乐渐弱|画面回到|电梯门打开|"
            r"靠在椅子上闭目思考|独自坐在办公桌前操作电脑|面无表情地看着屏幕|举到耳边通话|对着手机说话|"
            r"凑近[^，。；;]{0,12}拍了拍|目光没有躲闪|像准备转身离开|手指轻轻抚过照片边缘|从包里拿出钥匙|"
            r"桌上堆着|电脑显示器|键盘|笔筒|凌乱办公桌|坐在桌对面|站在白板前|俯身靠近球桌|"
            r"拿着笔在文件上写字画线|低头翻看手中的文件|盯着电脑屏幕|指着屏幕指示|快速剪辑)",
            compact,
        ) and not re.search(r"(发现|确认|意识到|查到|锁定|显示出|指向|证明|拒绝|反驳|质问|威胁|命令|出庭|作证|逃走|失踪|不见)", compact):
            return True
        if re.fullmatch(r"(?:上面放着)?(?:一个)?打开的空钱包和一张门禁卡", compact):
            return True
        if re.fullmatch(r"(?:两名)?调查员坐在桌对面", compact):
            return True
        if re.fullmatch(r"(?:监控室里|办公室内|会议室里|候机室内|他正面对着打开的房门|透过窗户看到室内|一部架设好的智能手机屏幕上)", compact):
            return True
        if re.search(r"(画面|镜头).{0,12}(闪过|回到|出现|依次|左侧|切回|切至)", compact) and not re.search(strong_story, compact.replace("监控", "")):
            return True
        if re.search(
            r"((查看|翻看|翻阅|整理|拿着|拿起|接过|递给|放下|合上|打开)[^，。；;]{0,12}文件|文件[^，。；;]{0,12}(查看|翻看|翻阅|整理|拿着|拿起|接过|递给|放下|合上|打开))",
            compact,
        ) and not re.search(r"(证据|线索|资料|U盘|合同|协议|账户|交易|签字|提交|出示|冻结|通缉|保释|出庭|作证)", compact):
            return True
        if len(compact) <= 10 and re.search(r"(文件|手机|电话|照片|桌面|电脑|屏幕|办公室|会议室|法庭|车内|门口)", compact):
            return True
        if re.search(
            r"(身穿|穿着|戴着|颜色|黑色|白色|灰色|红色|蓝色|米色|深色|浅色|"
            r"表情|神色|脸色|眼神|眉头|抬头|低头|回头|转头|看向|注视|盯着|"
            r"站起身|坐下|走到|走入|走出|走向|起立|靠近|伸手|拿起|放下|端起|喝|吃|"
            r"翻看|整理|打开门|关上|推着|切至|切回|画面|镜头|特写|全景|中景)",
            compact,
        ) and not re.search(strong_story, compact):
            return True
        if re.search(r"(演职员|工作人员名单|字幕滚动|字幕持续|片尾|纯黑背景|发行代理|官方网站|社交媒体|互动平台|幕后工作人员|技术支持名单|文字幕|背景音乐歌词|片尾曲|歌词)", compact):
            return True
        if re.search(r"(镜头|画面|特写|全景|中景|近景|固定镜头|推镜头|摇镜头|过肩镜头|切至|切回|快速剪辑)", compact):
            return not re.search(strong_story, compact)
        if re.search(r"(服务员|早餐|咖啡|面包|餐点|餐车|账单|签字后递还|端起|喝了一口|拿起一块|咀嚼|关上房门)", compact):
            return not re.search(strong_story, compact)
        if re.search(r"(身穿|穿着|戴着|黑色|白色|灰色|红色|蓝色|米色|深色|浅色|法官袍|西装|夹克|衬衫)", compact):
            return not re.search(strong_story, compact)
        if re.search(r"(站起身|走到窗边|转过头|注视着|低头|抬头|回头|看着窗外|看着手中|翻看文件|整理文件|坐在电脑前|坐在桌对面|双手交握|背对镜头|身体前倾|嘴角微扬|眼神|眉头|神色|表情)", compact):
            return not re.search(strong_story, compact)
        if re.search(r"(男性|女性|男子|女子|男人|女人)", compact):
            return not re.search(strong_story, compact)
        if len(compact) <= 7 and not self.has_video_copywriting_generic_story_event(compact):
            return True
        if re.fullmatch(r"(广阔的)?[\u4e00-\u9fff]{1,10}(内部|外部|走廊|房间|办公室|会议室|停车场|街头|大厅|车内|门口|现场|窗边|桌边)", compact):
            return True
        return False

    def normalize_video_copywriting_oral_story_piece(self, text, reference_text="", limit=86):
        text = self.normalize_video_copywriting_story_spine_piece(text, reference_text=reference_text, limit=limit + 24)
        if not text:
            return ""
        text = self.extract_video_copywriting_story_core_from_visual_piece(text)
        text = self.rewrite_video_copywriting_oral_story_piece(text)
        text = re.sub(r"^\s*(?:故事一开场[，,。]?|画面切到[，,。]?|镜头切到[，,。]?|画面里[，,。]?|镜头里[，,。]?)\s*", "", text)
        text = re.sub(r"^(?:[^，,。；;]{1,14}(?:内|外|里|中|旁|前|后|边|上|下|现场|走廊|房间|办公室|会议室|病房|法庭|法院|酒店|车内)[，,])+", "", text)
        text = re.sub(r"(?:身穿|穿着)[^，。；;]{1,18}的", "", text)
        text = re.sub(r"戴着[^，。；;]{1,16}的", "", text)
        text = re.sub(r"(?:表情|神色|脸色)[^，。；;]{1,12}地", "", text)
        text = re.sub(r"(?:缓缓|继续|再次|随后|接着|正在)\s*", "", text)
        text = re.sub(r"(?:转头|抬头|低头|回头)?看向[^，。；;]{1,18}", "", text)
        text = re.sub(r"(?:皱着眉头|若有所思地|严肃地|担忧地|烦躁地|焦急地|平静地)", "", text)
        text = re.sub(r"\s+", "", text)
        text = re.sub(r"[，,；;。]+", "，", text).strip(" ，,；;。")
        if not text or self.is_video_copywriting_oral_story_low_signal_piece(text):
            return ""
        if len(text) > int(limit or 86):
            text = text[: int(limit or 86) - 1].rstrip("，,；;") + "…"
        return text

    def rewrite_video_copywriting_oral_story_piece(self, text):
        text = self.collapse_video_copywriting_repeated_story_fragments(str(text or "").strip())
        compact = re.sub(r"\s+", "", text)
        if not compact:
            return ""
        text = self.extract_video_copywriting_story_core_from_visual_piece(text)
        text = re.sub(r"原声对白把情绪(?:继续)?往前推[，,：:]?", "", text)
        text = re.sub(r"紧接着(?:又)?接上[，,：:]?", "", text)
        text = re.sub(r"原声点出[，,：:]?", "", text)
        text = re.sub(r"^\s*(?:画面|镜头|特写|中景|全景|近景|视觉|场景)\s*[:：]\s*", "", text)
        text = re.sub(r"(?:画面|镜头)(?:切到|切回|给到|转向|扫过|拉近|拉远|推进|固定在)", "", text)
        text = re.sub(r"(?:身穿|穿着)[^，。；;、,]{1,18}的", "", text)
        text = re.sub(r"戴着[^，。；;、,]{1,16}的", "", text)
        text = re.sub(r"(?:身体前倾|面色发白|眉心紧皱|微微摇头|眼神中透着[^，。；;]{1,12}|眼神变得[^，。；;]{1,12}|神情肃穆|神情严肃|表情严肃|表情凝重|面色凝重|靠在椅子上闭目思考)", "", text)
        text = re.sub(r"(?:表情|神色|脸色)[^，。；;]{1,12}地", "", text)
        text = re.sub(r"(?:缓缓|继续|再次|随后|接着|正在)\s*", "", text)
        text = re.sub(r"\s+", "", text).strip(" ，,；;。")
        if not text or self.is_video_copywriting_oral_story_low_signal_piece(text):
            return ""
        return text

    def is_video_copywriting_oral_story_narration_ready(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        if re.search(r"(字幕|文字幕|背景音乐歌词|歌词|演职员|工作人员名单|片尾|官方网站|社交媒体|发行代理|技术支持|背景书架|纯黑背景)", compact):
            return False
        if "/" in str(text or ""):
            return False
        if self.is_video_copywriting_oral_story_low_signal_piece(compact):
            return False
        if not self.has_video_copywriting_generic_story_event(compact):
            return False
        if re.search(r"(看着.*文件|低头.*文件|翻看文件|整理.*文件|准备发言)", compact) and not re.search(
            r"(递给|交给|提交|出示|签字|证据|线索|协议|打断|质问|反驳|发现|确认)",
            compact,
        ):
            return False
        return True

    def is_video_copywriting_oral_story_time_plausible(self, text, start=0.0):
        _ = text, start
        return True

    def split_video_copywriting_oral_story_actions(self, text, reference_text="", max_items=4):
        items = []
        for part in re.split(r"[。；;]\s*", str(text or "")):
            part = str(part or "").strip()
            if not part:
                continue
            subparts = [part]
            if len(part) > 70 and "，" in part:
                subparts = [item for item in re.split(r"[，,]\s*", part) if item]
            for subpart in subparts:
                cleaned = self.normalize_video_copywriting_oral_story_piece(
                    subpart,
                    reference_text=reference_text,
                    limit=86,
                )
                if not cleaned:
                    continue
                if not self.is_video_copywriting_oral_story_narration_ready(cleaned):
                    continue
                if self.append_video_copywriting_story_spine_unique(items, cleaned, reference_text=reference_text, limit=86):
                    if len(items) >= int(max_items or 4):
                        return items
        return items

    def build_video_copywriting_oral_dialogue_beats(self, dialogue_group, reference_text="", max_items=4):
        result = []
        for raw in re.split(r"\s*/\s*", str(dialogue_group or "")):
            raw = str(raw or "").strip()
            if not raw:
                continue
            role = ""
            body = raw
            match = re.match(r"^\s*\[([^\]\n]{1,20})\]\s*(.+?)\s*$", raw)
            if match:
                role = match.group(1).strip()
                body = match.group(2).strip()
            if not body:
                continue
            body = repair_video_copywriting_known_asr_ocr_dialogue_errors(
                body,
                context="；".join(part for part in (dialogue_group, reference_text) if str(part or "").strip()),
            )
            if hasattr(self, "is_video_copywriting_non_quotable_dialogue_text"):
                try:
                    if self.is_video_copywriting_non_quotable_dialogue_text(body):
                        continue
                except Exception:
                    pass
            if hasattr(self, "is_video_copywriting_invalid_dialogue_role"):
                try:
                    if self.is_video_copywriting_invalid_dialogue_role(role):
                        role = ""
                except Exception:
                    pass
            beat = self.build_video_copywriting_dialogue_story_fact(
                role,
                body,
                context_text=dialogue_group,
                reference_text=reference_text,
                limit=96,
            )
            if beat:
                self.append_video_copywriting_story_spine_unique(result, beat, reference_text=reference_text, limit=96)
                if len(result) >= int(max_items or 4):
                    break
        return result

    def select_video_copywriting_oral_story_action_beat(self, action_beats):
        for beat in action_beats or []:
            compact = re.sub(r"\s+", "", str(beat or ""))
            if not compact:
                continue
            if self.has_video_copywriting_generic_story_event(compact) and self.is_video_copywriting_oral_story_narration_ready(beat):
                return beat
            if self.is_video_copywriting_oral_story_low_signal_piece(compact):
                continue
        return ""

    def build_video_copywriting_oral_story_beats_for_group(
        self,
        action_summary,
        focus_label="",
        focus_text="",
        dialogue_group="",
        next_preview="",
        reference_text="",
        index=1,
    ):
        action_beats = self.split_video_copywriting_oral_story_actions(
            action_summary,
            reference_text=reference_text,
            max_items=3,
        )
        dialogue_beats = self.build_video_copywriting_oral_dialogue_beats(
            dialogue_group,
            reference_text=reference_text,
            max_items=4,
        )
        beats = []
        if dialogue_beats:
            action = self.select_video_copywriting_oral_story_action_beat(action_beats)
            if action:
                self.append_video_copywriting_story_spine_unique(beats, action, reference_text=reference_text, limit=86)
            for dialogue_beat in dialogue_beats:
                self.append_video_copywriting_story_spine_unique(beats, dialogue_beat, reference_text=reference_text, limit=96)
        else:
            beats = list(action_beats)
        if len(beats) < 2:
            fallback_source = dialogue_group
            for extra in self.split_video_copywriting_oral_story_actions(
                fallback_source,
                reference_text=reference_text,
                max_items=3,
            ):
                self.append_video_copywriting_story_spine_unique(beats, extra, reference_text=reference_text, limit=86)
                if len(beats) >= 3:
                    break
        if not beats:
            return []
        first = beats[0]
        if index == 1 and not re.match(r"^(故事|一开场|开场)", first):
            beats[0] = "故事一开场，" + first

        return [beat if re.search(r"[。！？!?]$", beat) else beat + "。" for beat in beats[:4]]

    def build_video_copywriting_oral_story_beat_track(
        self,
        evidence_dir,
        final_story=None,
        writing_event=None,
        max_beats=150,
        max_chars=56000,
    ):
        final_entries = (final_story or {}).get("entries") if isinstance((final_story or {}).get("entries"), list) else []
        writing_entries = (writing_event or {}).get("entries") if isinstance((writing_event or {}).get("entries"), list) else []
        entries = self.select_video_copywriting_story_spine_source_entries(final_entries, writing_entries)
        if not entries:
            return ""
        reference_text = "\n".join(
            part
            for part in (
                self.build_video_copywriting_confirmed_character_line(final_story, writing_event),
                str((final_story or {}).get("timeline_text") or ""),
                str((writing_event or {}).get("timeline_text") or ""),
            )
            if str(part or "").strip()
        )
        groups = self.group_video_copywriting_story_spine_entries(entries, max_beats=max_beats)
        if not groups:
            return ""
        previews = [
            self.summarize_video_copywriting_story_spine_actions(group, reference_text=reference_text, max_items=5)
            for group in groups
        ]
        lines = [
            "学习稿式剧情顺序骨架：",
            "使用规则：按每条的剧情顺序写正文，像学习稿一样讲清人物处境、行动选择、局势变化和下一步麻烦；画面锚点只用于配画面，不要写成服装、镜头、场面清单。",
        ]
        used_chars = sum(len(item) + 1 for item in lines)
        for index, group in enumerate(groups, 1):
            if index % 8 == 0:
                time.sleep(0.001)
            try:
                start = min(float((entry or {}).get("start", 0.0) or 0.0) for entry in group)
                end = max(float((entry or {}).get("end", 0.0) or 0.0) for entry in group)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            action_summary = previews[index - 1] if index - 1 < len(previews) else ""
            if not action_summary:
                continue
            group_text = " ".join(
                str(part or "")
                for part in (
                    action_summary,
                    " ".join(self.get_video_copywriting_story_spine_entry_text(entry) for entry in group),
                )
            )
            raw_dialogue_group = self.collect_video_copywriting_story_spine_raw_dialogue_group(
                evidence_dir,
                start,
                end,
                reference_text=reference_text,
                context_text=group_text,
                max_items=4,
            )
            fallback_dialogue_group = self.collect_video_copywriting_story_spine_dialogue_group(
                group,
                reference_text=reference_text,
                max_items=4,
            )
            dialogue_group = raw_dialogue_group or fallback_dialogue_group
            dialogue_group = self.sanitize_video_copywriting_oral_dialogue_group_for_prompt(
                dialogue_group,
                reference_text=reference_text,
            )
            raw_detail_group = self.collect_video_copywriting_story_spine_raw_detail_group(
                evidence_dir,
                start,
                end,
                reference_text=reference_text,
                max_items=2,
            )
            next_preview = previews[index] if index < len(previews) else ""
            focus_parts = [group_text, dialogue_group]
            if raw_detail_group and not self.is_video_copywriting_raw_visual_inventory_detail(raw_detail_group):
                focus_parts.append(raw_detail_group)
            focus_label, focus_text = self.infer_video_copywriting_story_spine_focus(
                " ".join(part for part in focus_parts if str(part or "").strip()),
                next_preview=next_preview,
            )
            beats = self.build_video_copywriting_oral_story_beats_for_group(
                action_summary,
                focus_label=focus_label,
                focus_text=focus_text,
                dialogue_group=dialogue_group,
                next_preview=next_preview,
                reference_text=reference_text,
                index=index,
            )
            beats = [
                beat for beat in beats
                if self.is_video_copywriting_oral_story_time_plausible(beat, start=start)
            ]
            if not beats:
                continue
            focus_label = self.normalize_video_copywriting_oral_story_label_from_beats(focus_label, beats)
            line_mode = "略讲" if focus_label == "低信息过场" else "精讲" if re.search(r"(转折|冲突|压力|结局|开场|关系|升级|对峙|失控|真相)", focus_label) else "正常讲"
            line_parts = [
                f"{index:03d}. [{self.format_video_copywriting_story_spine_time(start, end)}] {focus_label}：" + "；".join(beats),
                "讲法：" + line_mode,
            ]
            if dialogue_group:
                line_parts.append("对白理解线索：" + dialogue_group)
            if raw_detail_group and not self.is_video_copywriting_raw_visual_inventory_detail(raw_detail_group):
                detail_label = (
                    "可写细节："
                    if self.is_video_copywriting_high_value_visual_story_detail(raw_detail_group)
                    else "剪辑参考："
                )
                line_parts.append(detail_label + raw_detail_group)
            line = "。".join(part.rstrip("。") for part in line_parts if str(part or "").strip()) + "。"
            if used_chars + len(line) + 1 > int(max_chars or 56000):
                lines.append(
                    f"... 后续 {max(len(groups) - index + 1, 0)} 个剧情节点继续按时间线口播推进；"
                    "高价值画面细节仍按后面的细节轨作为剧情事实承接。"
                )
                break
            lines.append(line)
            used_chars += len(line) + 1
        return "\n".join(lines).strip() if len(lines) > 2 else ""

    def extract_video_copywriting_oral_story_rows(self, oral_story_beats):
        rows = []
        for raw in str(oral_story_beats or "").splitlines():
            line = str(raw or "").strip()
            match = re.match(r"^(?P<idx>\d{1,3})\.\s*\[(?P<time>[^\]]+)\]\s*(?P<label>[^：:；;。]+)[：:；;](?P<body>.+)$", line)
            if not match:
                continue
            body = match.group("body")
            beat_match = re.search(
                r"口播拍点\s*=\s*(?P<beats>.*?)(?:[；;]\s*"
                r"(?:笔墨|对白理解线索|声音/对白线索|可插原声|可写细节|剪辑锚点|剪辑参考|画面锚点|场面锚点|文字锚点|文字/字幕锚点|"
                r"画面时长|解说重点|同段细节顺序|可用原声段)\s*=|$)",
                body,
            )
            if beat_match:
                beat_source = beat_match.group("beats")
                split_pattern = r"\s*\|\s*"
            else:
                beat_source = re.split(
                    r"(?:讲法|对白理解线索|声音/对白线索|可用原声|可插原声|可写细节|画面锚点|剪辑锚点|剪辑参考|场面锚点|文字锚点|文字/字幕锚点|"
                    r"画面时长|解说重点|同段细节顺序|可用原声段)\s*[：:=]",
                    body,
                    maxsplit=1,
                )[0]
                split_pattern = r"[；;。]\s*"
            beats = []
            for item in re.split(split_pattern, beat_source):
                item = re.sub(r"\s+", "", str(item or "")).strip(" ，,；;。")
                if not item:
                    continue
                if re.search(r"(问题来了|局面|这一步看着只是过场|背后的大问题|关键资料一摆出来)", item):
                    continue
                if not self.is_video_copywriting_oral_story_narration_ready(item):
                    continue
                self.append_video_copywriting_story_spine_unique(beats, item, limit=96)
            if beats:
                label = self.normalize_video_copywriting_oral_story_label_from_beats(
                    match.group("label").strip(),
                    beats,
                )
                rows.append(
                    {
                        "time": match.group("time"),
                        "label": label,
                        "beats": beats,
                    }
                )
        return rows

    def normalize_video_copywriting_oral_story_label_from_beats(self, label, beats):
        label = str(label or "").strip() or "调查推进"
        compact = re.sub(r"\s+", "", "；".join(str(item or "") for item in beats or []))
        if not compact:
            return label
        if re.search(r"(开场|一开场|第一次|出场|刚开始)", compact):
            return "开场入局"
        if re.search(r"(父亲|母亲|儿子|女儿|妻子|丈夫|兄弟|姐妹|朋友|恋人|亲人|离婚|告别|葬礼)", compact):
            return "关系压力"
        if re.search(r"(证据|线索|资料|文件|照片|录音|监控|手机|电话|信|账|钱|账户|交易|合同|协议)", compact):
            return "线索推进"
        if re.search(r"(调查|审问|追问|搜查|寻找|追踪|跟踪|查到|确认|锁定|核对)", compact):
            return "调查推进"
        if re.search(r"(拒绝|反驳|质问|争吵|对峙|谈判|求情|威胁|命令|阻止|打断|冲突)", compact):
            return "冲突升级"
        if re.search(r"(逃|跑|躲|追|抓|失踪|不见|离开|消失|找不到|报警|受伤|倒下)", compact):
            return "局势失控"
        if re.search(r"(真相|秘密|身份|幕后|背叛|承认|摊牌|反转|揭开|骗|谎)", compact):
            return "真相揭开"
        if re.search(r"(最后|结局|尾声|收束|离别|告别|多年后)", compact):
            return "尾声收束"
        if label in {"低信息过场"}:
            return label
        return label

    def build_video_copywriting_story_arc_track_from_oral(self, oral_story_beats, max_arcs=18, max_chars=18000):
        rows = self.extract_video_copywriting_oral_story_rows(oral_story_beats)
        if not rows:
            return ""
        group_size = max(3, min(7, int(len(rows) / 12) if len(rows) > 36 else 4))
        groups = []
        current = []
        for row in rows:
            current.append(row)
            if len(current) >= group_size:
                groups.append(current)
                current = []
        if current:
            groups.append(current)
        while len(groups) > int(max_arcs or 18):
            merged = []
            index = 0
            while index < len(groups):
                if index + 1 < len(groups):
                    merged.append(groups[index] + groups[index + 1])
                    index += 2
                else:
                    merged.append(groups[index])
                    index += 1
            groups = merged
        lines = [
            "电影解说主线段落表：",
            "使用规则：先按这里的大段主线讲清因果，再用后面的剧情顺序骨架补细节；不要逐镜头复述，不要复读同一句转场。",
        ]
        used = sum(len(item) + 1 for item in lines)
        for index, group in enumerate(groups, 1):
            labels = []
            beats = []
            for row in group:
                if row["label"] not in labels:
                    labels.append(row["label"])
                for beat in row["beats"]:
                    self.append_video_copywriting_story_spine_unique(beats, beat, limit=100)
                    if len(beats) >= 5:
                        break
                if len(beats) >= 5:
                    break
            if not beats:
                continue
            time_range = f"{group[0]['time'].split('-')[0]}-{group[-1]['time'].split('-')[-1]}"
            line = (
                f"{index:02d}. [{time_range}] "
                f"段落主线：{'、'.join(labels[:3])}；"
                f"剧情顺序：{' -> '.join(beats[:5])}"
            )
            if used + len(line) + 1 > int(max_chars or 18000):
                break
            lines.append(line)
            used += len(line) + 1
        return "\n".join(lines).strip() if len(lines) > 2 else ""

    def build_video_copywriting_commentary_story_spine(
        self,
        evidence_dir,
        final_story=None,
        writing_event=None,
        max_beats=150,
        max_chars=70000,
    ):
        final_entries = (final_story or {}).get("entries") if isinstance((final_story or {}).get("entries"), list) else []
        writing_entries = (writing_event or {}).get("entries") if isinstance((writing_event or {}).get("entries"), list) else []
        entries = self.select_video_copywriting_story_spine_source_entries(final_entries, writing_entries)
        if not entries:
            return ""
        reference_text = "\n".join(
            part
            for part in (
                self.build_video_copywriting_confirmed_character_line(final_story, writing_event),
                str((final_story or {}).get("timeline_text") or ""),
                str((writing_event or {}).get("timeline_text") or ""),
            )
            if str(part or "").strip()
        )
        try:
            duration = max(float((entries[-1] or {}).get("end", 0.0) or 0.0), 1.0)
        except (TypeError, ValueError):
            duration = 1.0
        max_beats = max(36, int(max_beats or 132))
        default_span = max(34.0, min(86.0, duration / float(max_beats)))
        groups = []
        current = []
        group_start = None
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            try:
                start = float(entry.get("start", 0.0) or 0.0)
                end = float(entry.get("end", start) or start)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            has_text = bool(self.get_video_copywriting_story_spine_entry_text(entry))
            has_dialogue = bool(entry.get("dialogues") or str(entry.get("dialogue") or "").strip())
            if not has_text and not has_dialogue:
                continue
            local_span = min(default_span, 24.0) if start < 300.0 else default_span
            if current and group_start is not None and end - group_start >= local_span and len(current) >= 2:
                groups.append(current)
                current = []
                group_start = None
            if group_start is None:
                group_start = start
            current.append(entry)
        if current:
            groups.append(current)
        while len(groups) > max_beats:
            merged = []
            index = 0
            while index < len(groups):
                if index + 1 < len(groups):
                    merged.append(groups[index] + groups[index + 1])
                    index += 2
                else:
                    merged.append(groups[index])
                    index += 1
            groups = merged
        lines = [
            "电影解说剧情骨架：",
            "使用规则：这层只用来补没有剧情顺序骨架时的主线，不要照抄字段名；正文要写成场面、选择、后果的口播。",
        ]
        used_chars = sum(len(line) + 1 for line in lines)
        previews = [
            self.summarize_video_copywriting_story_spine_actions(group, reference_text=reference_text, max_items=2)
            for group in groups
        ]
        for index, group in enumerate(groups, 1):
            if index % 8 == 0:
                time.sleep(0.001)
            try:
                start = min(float((entry or {}).get("start", 0.0) or 0.0) for entry in group)
                end = max(float((entry or {}).get("end", 0.0) or 0.0) for entry in group)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            action_summary = previews[index - 1] if index - 1 < len(previews) else ""
            if not action_summary:
                continue
            group_text = " ".join(
                str(part or "")
                for part in (
                    action_summary,
                    " ".join(self.get_video_copywriting_story_spine_entry_text(entry) for entry in group),
                )
            )
            raw_dialogue_group = self.collect_video_copywriting_story_spine_raw_dialogue_group(
                evidence_dir,
                start,
                end,
                reference_text=reference_text,
                context_text=group_text,
                max_items=6,
            )
            fallback_dialogue_group = self.collect_video_copywriting_story_spine_dialogue_group(
                group,
                reference_text=reference_text,
                max_items=6,
            )
            dialogue_group = raw_dialogue_group or fallback_dialogue_group
            dialogue_group = self.sanitize_video_copywriting_oral_dialogue_group_for_prompt(
                dialogue_group,
                reference_text=reference_text,
            )
            if dialogue_group:
                group_text = f"{group_text} {dialogue_group}"
            raw_detail_group = self.collect_video_copywriting_story_spine_raw_detail_group(
                evidence_dir,
                start,
                end,
                reference_text=reference_text,
                max_items=2,
            )
            if raw_detail_group and not self.is_video_copywriting_raw_visual_inventory_detail(raw_detail_group):
                group_text = f"{group_text} {raw_detail_group}"
            next_preview = previews[index] if index < len(previews) else ""
            focus_label, focus_text = self.infer_video_copywriting_story_spine_focus(group_text, next_preview=next_preview)
            anchors = self.collect_video_copywriting_story_spine_text_anchors(
                evidence_dir,
                start,
                end,
                reference_text=reference_text,
                max_items=2,
            )
            line_parts = [
                f"{index:03d}. [{self.format_video_copywriting_story_spine_time(start, end)}] {focus_label}：{action_summary}",
                f"节奏：{self.describe_video_copywriting_story_spine_duration(start, end)}",
                f"讲法：{focus_text}",
            ]
            if raw_detail_group and not self.is_video_copywriting_raw_visual_inventory_detail(raw_detail_group):
                detail_label = (
                    "可写细节："
                    if self.is_video_copywriting_high_value_visual_story_detail(raw_detail_group)
                    else "剪辑参考："
                )
                line_parts.append(detail_label + raw_detail_group)
            if anchors:
                line_parts.append("文字锚点：" + " / ".join(anchors))
            if dialogue_group:
                line_parts.append("对白理解线索：" + dialogue_group)
            line = "。".join(part.rstrip("。") for part in line_parts if str(part or "").strip()) + "。"
            if used_chars + len(line) + 1 > int(max_chars or 56000):
                lines.append(f"... 剩余 {max(len(groups) - index + 1, 0)} 个剧情拍点仍按后面的画面细节轨顺序承接。")
                break
            lines.append(line)
            used_chars += len(line) + 1
        return "\n".join(lines).strip() if len(lines) > 2 else ""

    def parse_video_copywriting_evidence_line_start_seconds(self, line):
        match = re.match(r"^\[(\d{2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(?:->|-)", str(line or "").strip())
        if not match:
            return None
        first = int(match.group(1) or 0)
        second = int(match.group(2) or 0)
        third = match.group(3)
        if third is None:
            return first * 60 + second
        return first * 3600 + second * 60 + int(third or 0)

    def is_video_copywriting_story_detail_keep_line(self, line, index=0, opening_seconds=180.0):
        line = re.sub(r"\s+", " ", str(line or "")).strip()
        if not line:
            return False
        start_seconds = self.parse_video_copywriting_evidence_line_start_seconds(line)
        if start_seconds is not None and start_seconds <= float(opening_seconds or 180.0):
            return True
        if index < 36:
            return True
        if self.is_video_copywriting_high_value_visual_story_detail(line):
            return True
        return bool(
            re.search(
                r"(电话|手机|来电|短信|信|照片|录音|监控|证据|线索|资料|文件|钥匙|合同|协议|账|钱|账户|交易|"
                r"为什么|因为|所以|原来|导致|决定|选择|拒绝|同意|发誓|质问|求情|威胁|命令|摊牌|反击|背叛|"
                r"离开|回来|失踪|不见|逃|追|抓|找人|搜查|调查|审问|报警|救人|受伤|倒下|真相|秘密|误会|发现|确认|结果|"
                r"父亲|母亲|儿子|女儿|妻子|丈夫|兄弟|姐妹|朋友|恋人|亲人|离婚|葬礼|告别|尾声|代价|收束|"
                r"卫生巾|卫生用品|卫生棉|护垫|纱布|绷带|创可贴|伤口|腹部|侧腹|腰侧|止血|包扎|血迹|流血)",
                line,
            )
        )

    def build_video_copywriting_story_detail_preservation_patch(
        self,
        evidence_dir,
        final_timeline="",
        writing_timeline="",
        max_lines=220,
        max_chars=28000,
    ):
        """Keep motive/cause details that are easy to lose in compact story tracks."""
        candidates = []
        sources = (
            ("写作事件轨细节", str(writing_timeline or "")),
            ("原始视频桶保真", self.read_video_copywriting_project_evidence_text(evidence_dir, "raw_video_bucket_timeline.txt")),
        )
        seen = set()
        for source_label, text in sources:
            for index, raw in enumerate(str(text or "").splitlines()):
                line = re.sub(r"\s+", " ", str(raw or "")).strip()
                if not line or not re.match(r"^\[\d{2}:\d{2}", line):
                    continue
                if not self.is_video_copywriting_story_detail_keep_line(line, index=index):
                    continue
                normalized = re.sub(r"\s+", "", line)
                if normalized in seen:
                    continue
                seen.add(normalized)
                candidates.append((source_label, line))
        if not candidates:
            return ""
        lines = []
        used = 0
        for source_label, line in candidates:
            detail_line = f"{source_label}：{line}"
            if used + len(detail_line) + 1 > int(max_chars or 28000):
                break
            lines.append(detail_line)
            used += len(detail_line) + 1
            if len(lines) >= int(max_lines or 220):
                break
        if not lines:
            return ""
        header = "细节保真补丁："
        return header + "\n" + "\n".join(lines)

    def build_video_copywriting_filtered_story_detail_track(
        self,
        final_timeline="",
        reference_text="",
        max_lines=140,
        max_chars=22000,
    ):
        """Keep only story facts needed for audit, not shot-by-shot visual prose."""
        lines = []
        seen = set()
        repeat_counts = {}
        used = 0
        for index, raw in enumerate(str(final_timeline or "").splitlines()):
            line = re.sub(r"\s+", " ", str(raw or "")).strip()
            if not line or not re.match(r"^\[\d{2}:\d{2}", line):
                continue
            body = re.sub(r"^\[[^\]]+\]\s*", "", line).strip()
            body_key = re.sub(r"\s+", "", body)
            if not body_key:
                continue
            repeat_counts[body_key] = repeat_counts.get(body_key, 0) + 1
            if repeat_counts[body_key] > 2:
                continue
            if self.is_video_copywriting_oral_story_low_signal_piece(body):
                continue
            if index >= 48 and not self.is_video_copywriting_story_detail_keep_line(line, index=index, opening_seconds=240.0):
                continue
            time_match = re.match(r"^(\[[^\]]+\])\s*(.*)$", line)
            time_prefix = time_match.group(1) if time_match else ""
            core = body
            core = re.sub(
                r"\s*\|\s*(?:对白证据|对白理解线索|声音/对白线索|原声对白|可用原声|台词|字幕|声音|字幕/声音)\s*[:：].*$",
                "",
                core,
            )
            core = self.repair_video_copywriting_common_name_compound_drifts(core, context=reference_text)
            core = self.normalize_video_copywriting_story_name_aliases(core, reference_text=reference_text)
            core = self.repair_video_copywriting_common_name_compound_drifts(core, context=reference_text)
            core = self.extract_video_copywriting_story_core_from_visual_piece(core)
            core = self.rewrite_video_copywriting_oral_story_piece(core)
            core = re.sub(
                r"(?:包厢|客厅|房间|办公室|会议室)?[、,，]?(?:沙发|茶几|桌边|手提包|行李箱|行李|衣物|衣服)[、,，]?",
                "",
                core,
            )
            core = re.sub(r"\s+", "", core).strip(" ，,；;。")
            if not core or self.is_video_copywriting_oral_story_low_signal_piece(core):
                continue
            if (
                not self.is_video_copywriting_high_value_visual_story_detail(core)
                and re.search(r"(身穿|穿着|戴着|表情|神色|眼神|眉头|画面|镜头|男性|女性|男子|女子|男人|女人|角色)", core)
            ):
                continue
            line = f"{time_prefix} {core}".strip()
            key = re.sub(r"\s+", "", line)
            if key in seen:
                continue
            seen.add(key)
            if used + len(line) + 1 > int(max_chars or 22000):
                break
            lines.append(line)
            used += len(line) + 1
            if len(lines) >= int(max_lines or 140):
                break
        return "\n".join(lines).strip()

    def build_video_copywriting_confirmed_character_line(self, final_story=None, writing_event=None):
        names = []
        confirmed_aliases = {}
        blocked_marks = {
            "男声",
            "女声",
            "人声",
            "画外",
            "旁白",
            "众人",
            "人群",
            "路人",
            "旁人",
            "男孩",
            "女孩",
            "男子",
            "女子",
            "男人",
            "女人",
            "手下",
            "保镖",
            "警察",
            "警员",
            "主持人",
            "司仪",
            "解说员",
            "白衣女助理",
            "助理",
            "秘书",
            "下属",
            "队长官",
            "主播",
            "播报",
            "广播",
            "电视",
            "新闻",
            "财经",
            "记者",
            "摄影师",
            "护士",
            "工作人员",
            "年轻毒贩",
            "吸毒者",
            "毒贩",
            "年轻女性",
            "年轻人",
            "上级",
            "警官",
            "旧兄弟",
            "提问者",
            "西装中年",
            "长辈",
            "总台",
            "女儿",
            "宾客",
            "旁边宾客",
            "同伴",
            "小弟",
            "医护人员",
            "喊声",
            "含混",
            "惊叫",
            "反问",
            "急促",
            "严厉",
            "辩解",
            "沉声",
            "低声",
            "柔声",
            "画外音",
            "现场男性声",
            "逼问",
            "质疑",
            "爆出",
            "低沉",
            "哽住",
            "理直气壮",
            "语气急促",
            "语气愤怒",
            "语气严肃",
            "语气低沉",
            "服务员",
            "电话里的女声",
        }

        def add(name):
            name = re.sub(r"\s+", "", str(name or "")).strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
            if not name:
                return
            if is_video_copywriting_functional_dialogue_role(name):
                return
            if any(mark == name or mark in name for mark in blocked_marks):
                return
            if len(name) > 8 or re.search(r"[？?！!。；;，,、]", name):
                return
            if re.search(r"(身穿|穿着|戴着|男性|女性|男子|女子|男人|女人|声音|声|画外|镜头|画面|字幕)", name):
                return
            if name not in names:
                names.append(name)

        for payload in (final_story or {}, writing_event or {}):
            stats = payload.get("stats") if isinstance(payload.get("stats"), dict) else {}
            character_alias = stats.get("character_alias") if isinstance(stats.get("character_alias"), dict) else {}
            aliases = character_alias.get("aliases") if isinstance(character_alias.get("aliases"), dict) else {}
            for raw_alias, raw_canonical in aliases.items():
                alias = re.sub(r"\s+", "", str(raw_alias or "")).strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
                canonical = re.sub(r"\s+", "", str(raw_canonical or "")).strip(" []【】()（）:：；;，,。.!！?？\"'“”‘’")
                if not alias or not canonical or alias == canonical:
                    continue
                if len(alias) > 16 or len(canonical) > 8:
                    continue
                if is_video_copywriting_functional_dialogue_role(canonical):
                    continue
                add(canonical)
                confirmed_aliases[alias] = canonical
            for entry in (payload or {}).get("entries") or []:
                if not isinstance(entry, dict):
                    continue
                for dialogue in entry.get("dialogues") or []:
                    match = re.match(r"^\s*\[([^\]]{1,20})\]", str(dialogue or ""))
                    if match:
                        add(match.group(1))
                for key in ("speaker", "speaker_field", "voice", "dialogue", "text", "narrative", "sentence"):
                    value = str(entry.get(key) or "")
                    for match in re.finditer(r"(?:说话人/身份|说话人|发声者|身份)\s*[:：]\s*([^；;|，,。]{1,16})", value):
                        add(match.group(1))
                    for match in re.finditer(r"^\s*\[([^\]\n]{1,20})\]", value, flags=re.M):
                        add(match.group(1))
        if not names:
            return ""
        lines = ["确认角色/稳定身份：" + "、".join(names[:24])]
        alias_parts = [
            f"{alias}→{canonical}"
            for alias, canonical in confirmed_aliases.items()
            if canonical in names
        ]
        if alias_parts:
            lines.append("确认角色别名：" + "、".join(alias_parts[:64]))
        return "\n".join(lines)

    def extract_video_copywriting_project_bucket_writing_layer(self, text):
        text = str(text or "")
        if "<<<WRITING_TRACK_START>>>" not in text or "<<<WRITING_TRACK_END>>>" not in text:
            return ""
        match = re.search(
            r"<<<WRITING_TRACK_START>>>\s*(.*?)\s*<<<WRITING_TRACK_END>>>",
            text,
            flags=re.DOTALL,
        )
        return str(match.group(1) or "").strip() if match else ""

    def build_video_copywriting_jiying_style_video_content_from_bucket_files(self, evidence_dir):
        bucket_paths = self.iter_video_copywriting_jiying_video_bucket_text_paths(evidence_dir)
        if not bucket_paths:
            return ""
        meta_by_path = self.build_video_copywriting_story_bucket_meta_by_text_path(evidence_dir)
        sidecar_subtitles = self.build_video_copywriting_project_sidecar_subtitles(evidence_dir)
        lines = []
        seen = set()
        blocked = []
        for _index, path in bucket_paths:
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            writing_layer_text = self.extract_video_copywriting_project_bucket_writing_layer(text)
            try:
                path_key = str(path.resolve()).lower()
            except OSError:
                path_key = str(path).lower()
            meta = meta_by_path.get(path_key)
            if meta:
                item = dict(meta.get("item") or {})
                quality_text = self.extract_video_copywriting_video_bucket_text_layer(text, "raw") if hasattr(self, "extract_video_copywriting_video_bucket_text_layer") else ""
                if not quality_text:
                    quality_text = text
                clip = item.get("clip") if isinstance(item.get("clip"), dict) else {}
                if sidecar_subtitles:
                    item["subtitle_text"] = self.format_video_copywriting_subtitle_evidence(
                        sidecar_subtitles,
                        float(clip.get("start_time", 0.0) or 0.0),
                        float(clip.get("end_time", 0.0) or 0.0),
                        limit=8000,
                    )
                quality = self.validate_video_copywriting_clip_result_text(
                    quality_text,
                    item=item,
                    clip_index=meta.get("clip_id"),
                )
                if not quality.get("ok"):
                    blocked.append(
                        f"{meta.get('clip_id')}:{quality.get('identity_conflict') or quality.get('reason') or 'quality_failed'}"
                    )
                    continue
            readable_text = writing_layer_text or text
            for raw in readable_text.splitlines():
                line = raw.strip()
                if not line or not re.match(r"^\[\d{2}:\d{2}", line):
                    continue
                line = self.normalize_video_copywriting_bucket_line_for_writing(line)
                if not line:
                    continue
                key = re.sub(r"\s+", " ", line)
                if key in seen:
                    continue
                seen.add(key)
                lines.append(line)
        if blocked:
            try:
                self.append_backend_log(
                    "写作证据已拦截低质量剧情桶：" + "；".join(blocked[:8]) + ("..." if len(blocked) > 8 else ""),
                    level="ERROR",
                )
            except Exception:
                pass
            return ""
        return "\n".join(lines).strip()

    def normalize_video_copywriting_bucket_line_for_writing(self, line):
        line = str(line or "").strip()
        if not line:
            return ""
        parts = [part.strip() for part in line.split("|")]
        return " | ".join(part for part in parts[:3] if part).strip()

    def get_video_copywriting_adaptive_writing_event_min_rows(self, quality, story_bucket_count=0):
        quality = quality if isinstance(quality, dict) else {}

        def as_int(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        story_bucket_count = as_int(story_bucket_count, 0)
        output_rows = as_int(quality.get("output_rows"), as_int(quality.get("source_rows"), 0))
        duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
        if duration_minutes <= 0:
            duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
            if duration_seconds > 0:
                duration_minutes = duration_seconds / 60.0
        if duration_minutes <= 0:
            density = as_float(quality.get("density_per_minute"), 0.0)
            if density > 0 and output_rows > 0:
                duration_minutes = output_rows / density

        base_floor = max(24, story_bucket_count * 12)
        if duration_minutes <= 0:
            return base_floor

        if duration_minutes <= 10.0:
            target_density = 8.0
        elif duration_minutes <= 30.0:
            target_density = 7.0
        elif duration_minutes <= 90.0:
            target_density = 5.0
        else:
            target_density = 4.0
        duration_floor = int(duration_minutes * target_density + 0.999)

        coverage_guard = quality.get("coverage_guard") if isinstance(quality.get("coverage_guard"), dict) else {}
        source_rows = as_int(quality.get("source_rows"), 0)
        dialogue_rows = as_int(quality.get("dialogue_rows"), 0)
        candidate_rows = as_int(coverage_guard.get("event_node_candidate_rows"), 0)
        evidence_capacity = max(source_rows, dialogue_rows, candidate_rows)
        if evidence_capacity > 0:
            capacity_floor = max(base_floor, int(evidence_capacity * 0.68 + 0.999))
            duration_floor = min(duration_floor, capacity_floor)

        return max(base_floor, duration_floor)

    def get_video_copywriting_adaptive_final_story_min_rows(self, quality, story_bucket_count=0):
        quality = quality if isinstance(quality, dict) else {}

        def as_int(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        story_bucket_count = as_int(story_bucket_count, 0)
        duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
        duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
        adaptive_band = quality.get("adaptive_band") if isinstance(quality.get("adaptive_band"), dict) else {}
        if duration_minutes <= 0:
            duration_minutes = as_float(adaptive_band.get("duration_minutes"), 0.0)
        if duration_seconds <= 0 and duration_minutes > 0:
            duration_seconds = duration_minutes * 60.0
        if duration_minutes <= 0 and duration_seconds > 0:
            duration_minutes = duration_seconds / 60.0

        if duration_seconds > 0 and duration_seconds <= 15.0:
            duration_floor = 1
            bucket_floor = 1
        elif duration_minutes > 0 and duration_minutes <= 1.0:
            duration_floor = max(2, int(duration_minutes * 6.0 + 0.999))
            bucket_floor = max(1, min(story_bucket_count * 2, 8))
        elif duration_minutes > 0 and duration_minutes <= 5.0:
            duration_floor = max(6, int(duration_minutes * 5.0 + 0.999))
            bucket_floor = max(1, min(story_bucket_count * 2, 24))
        elif duration_minutes > 0 and duration_minutes <= 10.0:
            duration_floor = max(18, int(duration_minutes * 4.5 + 0.999))
            bucket_floor = max(1, min(story_bucket_count * 3, 48))
        else:
            duration_floor = 80
            bucket_floor = story_bucket_count * 6

        floor = max(1, duration_floor, bucket_floor)
        adaptive_lower = as_int(adaptive_band.get("lower"), 0)
        if adaptive_lower > 0:
            if duration_minutes > 0 and duration_minutes <= 10.0:
                floor = min(floor, max(1, adaptive_lower))
            elif duration_minutes > 10.0:
                floor = max(floor, adaptive_lower)
        return floor

    def get_video_copywriting_adaptive_final_story_min_timeline_lines(self, quality, min_story_rows):
        quality = quality if isinstance(quality, dict) else {}

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
        duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
        if duration_minutes <= 0 and duration_seconds > 0:
            duration_minutes = duration_seconds / 60.0
        if duration_seconds > 0 and duration_seconds <= 15.0:
            return 1
        if duration_minutes > 0 and duration_minutes <= 10.0:
            return max(1, int(min_story_rows * 0.75 + 0.999))
        return max(60, int(min_story_rows * 0.75 + 0.999))

    def get_video_copywriting_final_story_effective_tail_tolerance_seconds(self, quality):
        quality = quality if isinstance(quality, dict) else {}

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        configured_tolerance = as_float(quality.get("tail_tolerance_seconds"), 0.35)
        duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
        duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
        adaptive_band = quality.get("adaptive_band") if isinstance(quality.get("adaptive_band"), dict) else {}
        if duration_minutes <= 0:
            duration_minutes = as_float(adaptive_band.get("duration_minutes"), 0.0)
        if duration_seconds <= 0 and duration_minutes > 0:
            duration_seconds = duration_minutes * 60.0
        if duration_seconds <= 0:
            return configured_tolerance
        if duration_seconds <= 30.0:
            adaptive_tolerance = min(1.0, max(0.35, duration_seconds * 0.04))
        elif duration_seconds <= 120.0:
            adaptive_tolerance = min(2.5, max(1.0, duration_seconds * 0.025))
        else:
            adaptive_tolerance = min(6.0, max(3.5, duration_seconds * 0.001))
        return max(configured_tolerance, adaptive_tolerance)

    def is_video_copywriting_track_quality_commercially_usable(self, quality, label, story_bucket_count=0):
        quality = quality if isinstance(quality, dict) else {}
        if quality.get("passed") is True:
            return True

        def as_int(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        story_bucket_count = as_int(story_bucket_count, 0)
        output_rows = as_int(quality.get("output_rows"), as_int(quality.get("source_rows"), 0))
        if label == "最终故事轨":
            long_rows = as_int(quality.get("rows_over_30s"), 0)
            long_row_limit = max(60, int(max(output_rows, 1) * 0.14))
            adaptive_band = quality.get("adaptive_band") if isinstance(quality.get("adaptive_band"), dict) else {}
            adaptive_lower = as_int(adaptive_band.get("lower"), 0)
            adaptive_upper = as_int(adaptive_band.get("upper"), 0)
            duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
            if duration_minutes <= 0:
                duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
                if duration_seconds > 0:
                    duration_minutes = duration_seconds / 60.0
            if duration_minutes <= 0:
                duration_minutes = as_float(adaptive_band.get("duration_minutes"), 0.0)
            short_material = bool(duration_minutes > 0 and duration_minutes <= 10.0)
            adaptive_overflow_limit = max(8, int(max(adaptive_upper, 1) * 0.10))
            adaptive_band_ok = quality.get("in_adaptive_band") is True
            if (
                not adaptive_band_ok
                and adaptive_upper > 0
                and output_rows > adaptive_upper
                and output_rows - adaptive_upper <= adaptive_overflow_limit
            ):
                adaptive_band_ok = True
            min_story_rows = self.get_video_copywriting_adaptive_final_story_min_rows(
                quality,
                story_bucket_count,
            )
            near_floor_min_rows = max(1, int(min_story_rows * 0.88 + 0.999))
            near_floor_ok = bool(
                not short_material
                and min_story_rows > 0
                and output_rows >= near_floor_min_rows
            )
            if output_rows >= min_story_rows:
                # The adaptive upper edge is a density warning, not an evidence
                # completeness failure. A denser clean track is safer for
                # writing than turning the user's generation request into an
                # error.
                adaptive_band_ok = True
            elif not short_material and adaptive_lower > 0 and output_rows >= adaptive_lower:
                # The upper edge is a density recommendation, not an evidence-completeness
                # requirement. Long material can legitimately grow beyond it after long
                # events are split into writing-safe rows. Keep every evidence row and
                # accept the richer track instead of turning recognition into a failure.
                adaptive_band_ok = True
            elif near_floor_ok:
                # Sparse long-form material is still commercially usable when the
                # continuous story track is clean, complete to the tail, and near the
                # duration/density floor. It remains a partial-pass signal, not a
                # reason to block script delivery after every bucket has a terminal
                # evidence record.
                adaptive_band_ok = True
            elif adaptive_lower > 0 and output_rows < adaptive_lower:
                adaptive_band_ok = False
            min_timeline_lines = self.get_video_copywriting_adaptive_final_story_min_timeline_lines(
                quality,
                min_story_rows,
            )
            return (
                (output_rows >= min_story_rows or near_floor_ok)
                and adaptive_band_ok
                and as_int(quality.get("timeline_lines"), 0) >= min_timeline_lines
                and as_int(quality.get("overlaps"), 0) == 0
                and as_int(quality.get("duplicate_dialogues"), 0) == 0
                and as_int(quality.get("mixed_noise_rows"), 0) == 0
                and as_int(quality.get("timeline_mixed_noise_rows"), 0) == 0
                and as_int(quality.get("timeline_quote_bad_rows"), 0) == 0
                and as_int(quality.get("timeline_weak_tail_rows"), 0) == 0
                and as_float(quality.get("tail_gap_seconds"), 0.0)
                <= self.get_video_copywriting_final_story_effective_tail_tolerance_seconds(quality)
                and long_rows <= long_row_limit
            )
        if label == "写作事件轨":
            coverage_guard = quality.get("coverage_guard") if isinstance(quality.get("coverage_guard"), dict) else {}
            rhythm_guard = quality.get("rhythm_guard") if isinstance(quality.get("rhythm_guard"), dict) else {}
            max_gap = as_float(coverage_guard.get("max_gap_after"), 999.0)
            adaptive_gap = as_float(coverage_guard.get("adaptive_gap_seconds"), 30.0)
            near_duplicate_limit = max(3, int(max(output_rows, 1) * 0.01))
            adaptive_min_rows = self.get_video_copywriting_adaptive_writing_event_min_rows(
                quality,
                story_bucket_count,
            )
            return (
                output_rows >= adaptive_min_rows
                and as_float(quality.get("density_per_minute"), 0.0) >= 3.0
                and as_int(quality.get("rows_over_30s"), 0) == 0
                and as_int(quality.get("weak_evidence_style_rows"), 0) == 0
                and as_int(quality.get("internal_duplicate_rows"), 0) == 0
                and as_int(quality.get("near_duplicate_rows"), 0) <= near_duplicate_limit
                and max_gap <= max(35.0, adaptive_gap + 1.0)
                and as_float(coverage_guard.get("tail_gap_seconds"), 0.0)
                <= as_float(coverage_guard.get("tail_tolerance_seconds"), 0.35)
                and as_float(rhythm_guard.get("max_duration"), 0.0) <= 35.0
            )
        return False

    def is_video_copywriting_writing_detail_track_usable_for_context(
        self,
        writing_quality,
        *,
        final_quality=None,
        story_bucket_count=0,
    ):
        writing_quality = writing_quality if isinstance(writing_quality, dict) else {}
        final_quality = final_quality if isinstance(final_quality, dict) else {}

        def as_int(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        if self.is_video_copywriting_track_quality_commercially_usable(
            writing_quality,
            "写作事件轨",
            story_bucket_count,
        ):
            return True
        if not self.is_video_copywriting_track_quality_commercially_usable(
            final_quality,
            "最终故事轨",
            story_bucket_count,
        ):
            return False
        if as_float(final_quality.get("tail_gap_seconds"), 0.0) > as_float(
            self.get_video_copywriting_final_story_effective_tail_tolerance_seconds(final_quality),
            0.35,
        ):
            return False

        coverage_guard = (
            writing_quality.get("coverage_guard")
            if isinstance(writing_quality.get("coverage_guard"), dict)
            else {}
        )
        rhythm_guard = (
            writing_quality.get("rhythm_guard")
            if isinstance(writing_quality.get("rhythm_guard"), dict)
            else {}
        )
        output_rows = as_int(
            writing_quality.get("output_rows"),
            as_int(writing_quality.get("source_rows"), 0),
        )
        adaptive_min_rows = self.get_video_copywriting_adaptive_writing_event_min_rows(
            writing_quality,
            story_bucket_count,
        )
        near_duplicate_limit = max(3, int(max(output_rows, 1) * 0.01))
        max_gap = as_float(coverage_guard.get("max_gap_after"), 999.0)
        adaptive_gap = as_float(coverage_guard.get("adaptive_gap_seconds"), 30.0)
        relaxed_gap_limit = max(65.0, adaptive_gap + 36.0)
        return (
            output_rows >= max(24, int(adaptive_min_rows * 0.82 + 0.999))
            and as_float(writing_quality.get("density_per_minute"), 0.0) >= 3.0
            and as_int(writing_quality.get("rows_over_30s"), 0) == 0
            and as_int(writing_quality.get("weak_evidence_style_rows"), 0) == 0
            and as_int(writing_quality.get("internal_duplicate_rows"), 0) == 0
            and as_int(writing_quality.get("near_duplicate_rows"), 0) <= near_duplicate_limit
            and max_gap <= relaxed_gap_limit
            and as_float(rhythm_guard.get("max_duration"), 0.0) <= 35.0
        )

    def build_video_copywriting_raw_detail_excerpt_for_context(
        self,
        raw_timeline,
        *,
        max_lines=180,
        max_chars=24000,
    ):
        lines = []
        seen = set()
        for raw in str(raw_timeline or "").splitlines():
            line = str(raw or "").strip()
            if not line or not re.match(r"^\[\d{2}:\d{2}", line):
                continue
            line = self.normalize_video_copywriting_bucket_line_for_writing(line)
            if not line:
                continue
            if "源证据段" in line:
                continue
            key = re.sub(r"\s+", " ", line)
            if key in seen:
                continue
            seen.add(key)
            lines.append(line)
        if not lines:
            return ""

        max_lines = max(20, int(max_lines or 180))
        selected = set()
        total = len(lines)
        selected.update(range(min(24, total)))
        selected.update(range(max(0, total - 36), total))

        detail_re = re.compile(
            r"(对白|台词|ASR|OCR|\[[^\]\d:：]{1,12}\]|说|问|喊|告诉|警告|威胁|"
            r"举枪|开枪|枪|刀|血|血迹|伤口|创口|腹部|肚子|侧腹|腰侧|止血|包扎|卫生巾|卫生用品|"
            r"卫生棉|护垫|纱布|绷带|创可贴|按住|按在|贴上|贴住|撕开|拆开|翻找|"
            r"门|车|电话|钱|货|交易|警察|盯|看见|转身|递|拿|藏|逃|追|抱|哭|笑)"
        )
        for index, line in enumerate(lines):
            if detail_re.search(line):
                selected.add(index)
        if total > max_lines:
            step = max(1, total // max(1, max_lines // 3))
            selected.update(range(0, total, step))

        ordered = sorted(selected)
        if len(ordered) > max_lines:
            head = ordered[: max(8, max_lines // 5)]
            tail = ordered[-max(12, max_lines // 4) :]
            middle = ordered[len(head) : max(len(head), len(ordered) - len(tail))]
            keep_middle = max_lines - len(head) - len(tail)
            if keep_middle > 0 and middle:
                stride = max(1, len(middle) // keep_middle)
                sampled_middle = middle[::stride][:keep_middle]
            else:
                sampled_middle = []
            ordered = sorted(set(head + sampled_middle + tail))[:max_lines]

        excerpt_lines = []
        total_chars = 0
        for index in ordered:
            line = lines[index]
            next_chars = len(line) + 1
            if excerpt_lines and total_chars + next_chars > max_chars:
                break
            excerpt_lines.append(line)
            total_chars += next_chars
        return "\n".join(excerpt_lines).strip()

    def build_video_copywriting_raw_detail_track_for_context(self, raw_timeline):
        lines = []
        seen = set()
        for raw in str(raw_timeline or "").splitlines():
            line = str(raw or "").strip()
            if not line or not re.match(r"^\[\d{1,2}:\d{2}", line):
                continue
            key = re.sub(r"\s+", " ", line)
            if key in seen:
                continue
            seen.add(key)
            lines.append(line)
        return "\n".join(lines).strip()

    def build_video_copywriting_high_value_visual_detail_track_for_context(
        self,
        *sources,
        max_lines=160,
        max_chars=18000,
    ):
        rows = []
        seen = set()
        for source in sources:
            if isinstance(source, tuple) and len(source) >= 2:
                source_label = str(source[0] or "").strip()
                text = source[1]
            else:
                source_label = ""
                text = source
            for raw in str(text or "").splitlines():
                line = re.sub(r"\s+", " ", str(raw or "")).strip()
                if not line or not self.is_video_copywriting_high_value_visual_story_detail(line):
                    continue
                line = self.normalize_video_copywriting_bucket_line_for_writing(line)
                if not line:
                    continue
                key = re.sub(r"\s+", "", line)
                if key in seen:
                    continue
                seen.add(key)
                if source_label:
                    line = f"{source_label}：{line}"
                rows.append(line)
        if not rows:
            return ""
        lines = [
            "高价值画面细节轨：",
            "使用规则：本轨只收录证据中已经出现、但容易被压成泛泛概括的画面剧情细节。"
            "正文只要讲到对应剧情段落，就必须保留具体物件、动作和直接后果；"
            "不要把“卫生用品按住侧腹伤口止血”压成“受伤”，也不要把伤口位置、翻找物件和止血动作当成普通镜头信息丢掉。"
            "本轨不生成新剧情，时间码和字段名不能写进正文。",
        ]
        used = sum(len(item) + 1 for item in lines)
        for line in rows:
            if used + len(line) + 1 > int(max_chars or 18000):
                break
            lines.append(line)
            used += len(line) + 1
            if len(lines) - 2 >= int(max_lines or 160):
                break
        return "\n".join(lines).strip() if len(lines) > 2 else ""

    def build_video_copywriting_full_writing_evidence_from_project(self, project_evidence_path=""):
        evidence_dir = self.resolve_video_copywriting_project_evidence_dir(project_evidence_path)
        if not evidence_dir:
            return "", ""
        started = time.time()
        cache_key = self.get_video_copywriting_full_evidence_cache_key(evidence_dir)
        cache = getattr(self, "video_copywriting_full_writing_evidence_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_full_writing_evidence_cache = cache
        cached = cache.get(cache_key) if cache_key else None
        if isinstance(cached, tuple) and len(cached) == 2:
            try:
                self.append_backend_log("写作证据缓存命中：复用已清洗的剧情事实写作上下文。")
            except Exception:
                pass
            return cached
        disk_cached = self.read_video_copywriting_full_writing_evidence_disk_cache(evidence_dir, cache_key)
        if isinstance(disk_cached, tuple) and len(disk_cached) == 2:
            if cache_key:
                cache[cache_key] = disk_cached
            try:
                self.append_backend_log("写作证据磁盘缓存命中：复用当前版本的剧情事实写作上下文。")
            except Exception:
                pass
            return disk_cached
        final_story_path = evidence_dir / "final_story_track.json"
        writing_event_path = evidence_dir / "writing_event_track.json"
        if final_story_path.exists() or writing_event_path.exists():
            parts = []
            try:
                final_story = self.read_video_copywriting_project_evidence_json(evidence_dir, "final_story_track.json")
            except Exception:
                final_story = {}
            try:
                writing_event = self.read_video_copywriting_project_evidence_json(evidence_dir, "writing_event_track.json")
            except Exception:
                writing_event = {}
            try:
                manifest = self.read_video_copywriting_project_evidence_json(evidence_dir, "project_manifest.json")
            except Exception:
                manifest = {}
            try:
                story_bucket_count = int((manifest or {}).get("story_bucket_count", 0) or 0) if isinstance(manifest, dict) else 0
            except Exception:
                story_bucket_count = 0
            expected_final_version = str(getattr(_config, "FINAL_STORY_TRACK_VERSION", "") or "").strip()
            expected_writing_version = str(getattr(_config, "WRITING_EVENT_TRACK_VERSION", "") or "").strip()
            if final_story and expected_final_version and str(final_story.get("version") or "") != expected_final_version:
                final_quality = final_story.get("quality") if isinstance(final_story.get("quality"), dict) else {}
                final_entries = final_story.get("entries") if isinstance(final_story.get("entries"), list) else []
                if final_entries and self.is_video_copywriting_track_quality_commercially_usable(final_quality, "最终故事轨", story_bucket_count):
                    try:
                        self.append_backend_log("最终故事轨版本较旧但商业可用：兼容使用结构化剧情轨，避免降级为原始镜头流水账。")
                    except Exception:
                        pass
                else:
                    try:
                        self.append_backend_log("最终故事轨版本已过期且质量不可用：跳过旧轨道，改用同桶原始证据重建写作上下文。")
                    except Exception:
                        pass
                    final_story = {}
            if writing_event and expected_writing_version and str(writing_event.get("version") or "") != expected_writing_version:
                writing_quality_for_version = writing_event.get("quality") if isinstance(writing_event.get("quality"), dict) else {}
                writing_entries = writing_event.get("entries") if isinstance(writing_event.get("entries"), list) else []
                final_quality_for_version = final_story.get("quality") if isinstance((final_story or {}).get("quality"), dict) else {}
                if writing_entries and (
                    self.is_video_copywriting_track_quality_commercially_usable(
                        writing_quality_for_version,
                        "写作事件轨",
                        story_bucket_count,
                    )
                    or self.is_video_copywriting_writing_detail_track_usable_for_context(
                        writing_quality_for_version,
                        final_quality=final_quality_for_version,
                        story_bucket_count=story_bucket_count,
                    )
                ):
                    try:
                        self.append_backend_log("写作事件轨版本较旧但商业可用：兼容使用结构化写作事件轨，避免降级为原始镜头流水账。")
                    except Exception:
                        pass
                else:
                    try:
                        self.append_backend_log("写作事件轨版本已过期且质量不可用：跳过旧轨道，改用同桶原始证据重建写作上下文。")
                    except Exception:
                        pass
                    writing_event = {}
            final_timeline = str((final_story or {}).get("timeline_text") or "").strip()
            writing_timeline = str((writing_event or {}).get("timeline_text") or "").strip()
            compact_timeline = str((writing_event or {}).get("compact_timeline_text") or "").strip()
            quality = (final_story or {}).get("quality") if isinstance((final_story or {}).get("quality"), dict) else {}
            writing_quality = (writing_event or {}).get("quality") if isinstance((writing_event or {}).get("quality"), dict) else {}
            writing_context_strict_allowed = bool(
                writing_event
                and (writing_timeline or compact_timeline)
                and self.is_video_copywriting_track_quality_commercially_usable(
                    writing_quality,
                    "写作事件轨",
                    story_bucket_count,
                )
            )
            writing_context_detail_allowed = bool(
                writing_event
                and (writing_timeline or compact_timeline)
                and self.is_video_copywriting_writing_detail_track_usable_for_context(
                    writing_quality,
                    final_quality=quality,
                    story_bucket_count=story_bucket_count,
                )
            )
            writing_context_allowed = writing_context_strict_allowed or writing_context_detail_allowed
            if writing_event and writing_context_strict_allowed and not writing_quality.get("passed"):
                try:
                    self.append_backend_log("写作事件轨未标记 passed 但商业可用：已纳入小场景写作上下文，增强对白成组和音画同步。")
                except Exception:
                    pass
            if writing_event and not writing_context_strict_allowed and writing_context_detail_allowed:
                try:
                    self.append_backend_log("写作事件轨尾部未闭合但细节层商业可用：已纳入小场景写作上下文，终段以最终故事轨闭合。")
                except Exception:
                    pass
            if writing_event and not writing_context_allowed:
                try:
                    self.append_backend_log("写作事件轨质量未通过：本轮只保留最终故事轨作为主写作上下文，避免碎对白/噪声污染成稿。", level="WARN")
                except Exception:
                    pass
            writing_event_for_context = writing_event if writing_context_allowed else {}
            writing_timeline_for_context = writing_timeline if writing_context_allowed else ""
            compact_timeline_for_context = compact_timeline if writing_context_allowed and not writing_timeline_for_context else ""
            confirmed_character_line = self.build_video_copywriting_confirmed_character_line(final_story, writing_event_for_context)
            confirmed_character_alias_line = "\n".join(
                line
                for line in confirmed_character_line.splitlines()
                if str(line or "").strip().startswith("确认角色别名")
            )
            reference_text = "\n".join(
                part
                for part in (
                    confirmed_character_line,
                    final_timeline,
                    writing_timeline_for_context,
                )
                if str(part or "").strip()
            )
            alias_context = self.get_video_copywriting_story_alias_context(reference_text)
            alias_replacements = dict(alias_context.get("alias_replacements") or {})
            alias_guidance_line = self.build_video_copywriting_character_alias_guidance_line(alias_replacements)
            canonical_names = list(alias_context.get("canonical_names") or [])
            if canonical_names:
                confirmed_character_line = "确认角色/稳定身份：" + "、".join(canonical_names[:24])
            if final_timeline:
                final_timeline = self.normalize_video_copywriting_story_name_aliases(
                    final_timeline,
                    reference_text=reference_text,
                )
            if writing_timeline_for_context:
                writing_timeline_for_context = self.normalize_video_copywriting_story_name_aliases(
                    writing_timeline_for_context,
                    reference_text=reference_text,
                )
            if compact_timeline_for_context:
                compact_timeline_for_context = self.normalize_video_copywriting_story_name_aliases(
                    compact_timeline_for_context,
                    reference_text=reference_text,
                )
            raw_detail_timeline_for_context = self.build_video_copywriting_raw_detail_track_for_context(
                self.read_video_copywriting_project_evidence_text(
                    evidence_dir,
                    "raw_video_bucket_timeline.txt",
                )
            )
            high_value_visual_detail_track = self.build_video_copywriting_high_value_visual_detail_track_for_context(
                ("剧情事实核验轨", final_timeline),
                ("写作事件细节轨", writing_timeline_for_context),
                ("紧凑写作细节轨", compact_timeline_for_context),
                ("同桶原始连续证据轨", raw_detail_timeline_for_context),
            )
            reference_text = "\n".join(
                part
                for part in (
                    confirmed_character_line,
                    confirmed_character_alias_line,
                    alias_guidance_line,
                    high_value_visual_detail_track,
                    final_timeline,
                    writing_timeline_for_context,
                    raw_detail_timeline_for_context,
                )
                if str(part or "").strip()
            )
            filtered_final_timeline = final_timeline
            if confirmed_character_line:
                parts.append(confirmed_character_line)
            if confirmed_character_alias_line:
                parts.append(confirmed_character_alias_line)
            if alias_guidance_line:
                parts.append(alias_guidance_line)
            if high_value_visual_detail_track:
                parts.append(high_value_visual_detail_track)
            if filtered_final_timeline:
                parts.append(
                    "剧情事实核验轨：\n"
                    "使用规则：本轨只提供完整事实证据。正文结构、开头、结尾、详略、分段和表达方式，"
                    "完全按照用户当前提示词与所选风格预设由大模型决定；不要由本地证据层代写或强加模板。\n"
                    + filtered_final_timeline
                )
                if writing_timeline_for_context:
                    parts.append(
                        "写作事件细节轨：\n"
                        "本轨是整片完整写作事件轨，保留同一段原片内更细的人物动作、对白、画面线索和因果承接；"
                        "它只扩充事实密度，不规定正文结构、开头、结尾、段落或排版。\n"
                        + writing_timeline_for_context
                    )
                elif compact_timeline_for_context:
                    parts.append(
                        "紧凑写作细节轨：\n"
                        "本轨补充同一段原片内更细的人物动作、对白、画面线索和因果承接；"
                        "它只扩充事实密度，不规定正文结构、开头、结尾、段落或排版。\n"
                        + compact_timeline_for_context
                    )
            elif writing_timeline_for_context:
                parts.append("写作事件细节轨：\n" + writing_timeline_for_context)
            elif compact_timeline_for_context:
                parts.append("紧凑写作细节轨：\n" + compact_timeline_for_context)
            if raw_detail_timeline_for_context:
                parts.append(
                    "同桶原始连续证据轨：\n"
                    "本轨来自 raw_video_bucket_timeline.txt，按落盘时间线逐行保留原始识别细节；"
                    "它用于补足剧情动作、对白、反应和现场后果，不规定正文结构，也不得替代用户本次提示词。\n"
                    + raw_detail_timeline_for_context
                )
            if parts:
                asr_calibration = manifest.get("asr_calibration") if isinstance(manifest, dict) else {}
                asr_calibration = asr_calibration if isinstance(asr_calibration, dict) else {}
                recognition_issues = manifest.get("recognition_issues") if isinstance(manifest, dict) else []
                if not isinstance(recognition_issues, list):
                    recognition_issues = []
                asr_required = bool(asr_calibration.get("required"))
                asr_ok = (not asr_required) or bool(asr_calibration.get("ok"))
                evidence_passed = bool(asr_ok and not recognition_issues)
                if evidence_passed:
                    evidence_status = "通过"
                elif quality.get("passed"):
                    evidence_status = "部分通过"
                else:
                    evidence_status = "未完全通过"
                header = (
                    "证据状态："
                    + evidence_status
                    + f"；故事轨行数 {quality.get('output_rows', 0) or 0}"
                )
                if evidence_passed and not quality.get("passed"):
                    header += "；故事轨结构商业可用但有轻微结构提示"
                if asr_required:
                    header += "；ASR校准" + ("通过" if asr_ok else "未完全通过")
                if not final_timeline and writing_timeline and not writing_context_allowed:
                    header += "；细写作轨未进入主写作上下文"
                result = (header + "\n\n" + "\n\n".join(parts), FULL_WRITING_EVIDENCE_SOURCE_LABEL)
                if cache_key:
                    cache[cache_key] = result
                    self.write_video_copywriting_full_writing_evidence_disk_cache(evidence_dir, cache_key, result)
                try:
                    self.append_backend_log(f"写作证据构建完成：耗时 {time.time() - started:.2f}s，已生成剧情事实写作上下文。")
                except Exception:
                    pass
                return result
        bucket_video_content = self.build_video_copywriting_jiying_style_video_content_from_bucket_files(evidence_dir)
        if bucket_video_content:
            result = (bucket_video_content, "videoBucket同桶txt完整证据")
            if cache_key:
                cache[cache_key] = result
                self.write_video_copywriting_full_writing_evidence_disk_cache(evidence_dir, cache_key, result)
            try:
                self.append_backend_log(f"写作证据构建完成：耗时 {time.time() - started:.2f}s，完整 videoBucket 数据原样进入写作上下文。")
            except Exception:
                pass
            return result
        return "", ""

    def build_video_copywriting_jiying_style_recognized_text(self, current_text="", project_evidence_path=""):
        full_evidence, source_label = self.build_video_copywriting_full_writing_evidence_from_project(project_evidence_path)
        current_text = str(current_text or "").strip()
        if not full_evidence:
            return current_text, ""
        rebuilt = (
            "视频全感知识别结果\n"
            "写作证据源："
            + source_label
            + "\n\n"
            + "源头写作证据：\n"
            + full_evidence
        )
        return rebuilt.strip(), source_label

    def inspect_video_copywriting_full_writing_evidence_state(self, project_evidence_path=""):
        evidence_dir = self.resolve_video_copywriting_project_evidence_dir(project_evidence_path)
        state = {
            "ok": False,
            "reason": "",
            "evidence_dir": str(evidence_dir or ""),
            "missing_files": [],
            "issues": [],
            "warnings": [],
        }
        if not evidence_dir:
            state["reason"] = "没有找到当前视频的项目证据包。"
            return state

        missing_files = [
            name for name in FULL_WRITING_EVIDENCE_REQUIRED_FILES
            if not (evidence_dir / name).exists()
        ]
        if missing_files:
            state["missing_files"] = missing_files
            state["reason"] = "项目证据包不完整，缺少：" + "、".join(missing_files)
            return state

        def as_int(value, default=0):
            try:
                return int(value)
            except (TypeError, ValueError):
                return default

        def as_float(value, default=0.0):
            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        manifest = self.read_video_copywriting_project_evidence_json(evidence_dir, "project_manifest.json")
        raw_timeline_text = self.read_video_copywriting_project_evidence_text(
            evidence_dir,
            "raw_video_bucket_timeline.txt",
        )
        expected_evidence_version = str(
            getattr(_config, "VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", "") or ""
        ).strip()
        manifest_evidence_version = str((manifest or {}).get("version") or "").strip()
        if expected_evidence_version and manifest_evidence_version != expected_evidence_version:
            state["issues"].append(
                "项目证据版本不匹配："
                f"缓存 {manifest_evidence_version or '缺失'}，当前 {expected_evidence_version}"
            )
        story_bucket_count = as_int(manifest.get("story_bucket_count"), 0) if isinstance(manifest, dict) else 0
        source_clip_count = as_int(manifest.get("source_clip_count"), 0) if isinstance(manifest, dict) else 0
        audio_segment_count = as_int(manifest.get("audio_segment_count"), 0) if isinstance(manifest, dict) else 0
        subtitle_count = as_int(manifest.get("subtitle_count"), 0) if isinstance(manifest, dict) else 0
        audio_info = manifest.get("audio_info") if isinstance(manifest, dict) else {}
        evidence_transport = manifest.get("evidence_transport") if isinstance(manifest, dict) else {}
        if isinstance(evidence_transport, dict):
            state["evidence_transport"] = evidence_transport
        native_video_route = manifest.get("native_video_route") if isinstance(manifest, dict) else {}
        if isinstance(native_video_route, dict):
            state["native_video_route"] = native_video_route
        if story_bucket_count <= 0:
            state["issues"].append("剧情桶数量为空")
        if source_clip_count <= 0:
            state["issues"].append("源片段数量为空")
        if (
            audio_segment_count <= 0
            and subtitle_count <= 0
            and not (isinstance(audio_info, dict) and audio_info.get("verified_no_speech"))
        ):
            state["warnings"].append("ASR/OCR 文本证据为空，已按画面/声音 videoBucket 证据降级识别。")
        sparse_bucket_count = str(raw_timeline_text or "").count("timeline_too_sparse_for_story_bucket")
        if sparse_bucket_count:
            state["issues"].append(
                f"剧情桶存在稀疏识别补强：timeline_too_sparse_for_story_bucket {sparse_bucket_count} 处，"
                "需重新跑通原生视频识别，不能作为完整写作证据复用"
            )
        if isinstance(manifest, dict):
            audio_calibration = manifest.get("asr_calibration")
            if not isinstance(audio_calibration, dict):
                audio_calibration = build_audio_calibration_status(audio_info)
            else:
                audio_calibration = dict(audio_calibration)
                normalized_audio_warnings = []
                for item in audio_calibration.get("warnings") or []:
                    warning = normalize_video_copywriting_audio_calibration_warning(item)
                    if warning and warning not in normalized_audio_warnings:
                        normalized_audio_warnings.append(warning)
                audio_calibration["warnings"] = normalized_audio_warnings
            state["audio_calibration"] = audio_calibration
            state["warnings"].extend(
                normalize_video_copywriting_audio_calibration_warning(item)
                for item in audio_calibration.get("warnings") or []
                if normalize_video_copywriting_audio_calibration_warning(item)
            )
            state["issues"].extend(str(item) for item in audio_calibration.get("issues") or [] if str(item).strip())
            recognition_issues = manifest.get("recognition_issues")
            if isinstance(recognition_issues, list):
                state["issues"].extend(str(item) for item in recognition_issues if str(item).strip())
            source_integrity = manifest.get("source_evidence_integrity")
            if isinstance(source_integrity, dict):
                state["source_evidence_integrity"] = source_integrity
                state["issues"].extend(
                    str(item) for item in source_integrity.get("issues") or [] if str(item).strip()
                )
                if not source_integrity.get("ok") and not source_integrity.get("issues"):
                    state["issues"].append("源片段与剧情桶证据完整性未通过")
                expected_source_clips = as_int(source_integrity.get("expected_source_clips"), source_clip_count)
                prepared_source_clips = as_int(source_integrity.get("prepared_source_clips"), source_clip_count)
                if expected_source_clips != source_clip_count or prepared_source_clips != source_clip_count:
                    state["issues"].append(
                        f"源片段完整性计数不一致：项目 {source_clip_count}/预期 {expected_source_clips}/已准备 {prepared_source_clips}"
                    )
            state["issues"] = list(dict.fromkeys(state["issues"]))

        def describe_final_story_quality_failure(quality, entries, timeline_text, label):
            duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
            if duration_minutes <= 0:
                duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
                if duration_seconds > 0:
                    duration_minutes = duration_seconds / 60.0
            min_story_rows = self.get_video_copywriting_adaptive_final_story_min_rows(
                quality,
                story_bucket_count,
            )
            min_timeline_lines = self.get_video_copywriting_adaptive_final_story_min_timeline_lines(
                quality,
                min_story_rows,
            )
            output_rows = as_int(quality.get("output_rows"), len(entries))
            timeline_lines = as_int(
                quality.get("timeline_lines"),
                len([line for line in timeline_text.splitlines() if line.strip()]),
            )
            adaptive_band = quality.get("adaptive_band") if isinstance(quality.get("adaptive_band"), dict) else {}
            adaptive_upper = as_int(adaptive_band.get("upper"), 0)
            long_rows = as_int(quality.get("rows_over_30s"), 0)
            long_row_limit = max(60, int(max(output_rows, 1) * 0.14))
            tail_gap = as_float(quality.get("tail_gap_seconds"), 0.0)
            tail_tolerance = as_float(quality.get("tail_tolerance_seconds"), 0.35)
            effective_tail_tolerance = self.get_video_copywriting_final_story_effective_tail_tolerance_seconds(quality)

            reasons = []
            if output_rows < min_story_rows:
                reasons.append(f"条目不足 {output_rows}/{min_story_rows} 条")
            if timeline_lines < min_timeline_lines:
                reasons.append(f"时间线不足 {timeline_lines}/{min_timeline_lines} 行")
            overlaps = as_int(quality.get("overlaps"), 0)
            duplicate_dialogues = as_int(quality.get("duplicate_dialogues"), 0)
            mixed_noise_rows = as_int(quality.get("mixed_noise_rows"), 0)
            timeline_mixed_noise_rows = as_int(quality.get("timeline_mixed_noise_rows"), 0)
            timeline_quote_bad_rows = as_int(quality.get("timeline_quote_bad_rows"), 0)
            timeline_weak_tail_rows = as_int(quality.get("timeline_weak_tail_rows"), 0)
            if overlaps:
                reasons.append(f"时间重叠 {overlaps} 行")
            if duplicate_dialogues:
                reasons.append(f"重复对白 {duplicate_dialogues} 行")
            if mixed_noise_rows:
                reasons.append(f"元信息噪声 {mixed_noise_rows} 行")
            if timeline_mixed_noise_rows:
                reasons.append(f"时间线元信息噪声 {timeline_mixed_noise_rows} 行")
            if timeline_quote_bad_rows:
                reasons.append(f"引号不闭合 {timeline_quote_bad_rows} 行")
            if timeline_weak_tail_rows:
                reasons.append(f"弱收尾句 {timeline_weak_tail_rows} 行")
            if tail_gap > effective_tail_tolerance:
                reasons.append(f"尾部缺口 {tail_gap:.3f} 秒（容忍 {tail_tolerance:.2f} 秒）")
            if long_rows > long_row_limit:
                reasons.append(f"超长行 {long_rows}/{long_row_limit} 行")
            if not reasons:
                reasons.append(
                    f"{output_rows} 条，动态下限 {min_story_rows} 条，时间线 {timeline_lines}/{min_timeline_lines} 行"
                )
            return f"{label} 质量校验未通过：" + "；".join(reasons) + f"；时长 {duration_minutes:.1f} 分钟"

        def inspect_track(payload, timeline_filename, label):
            issues = []
            if not isinstance(payload, dict) or not payload:
                return [f"{label} 读取失败"]
            entries = payload.get("entries") if isinstance(payload.get("entries"), list) else []
            quality = payload.get("quality") if isinstance(payload.get("quality"), dict) else {}
            timeline_text = str(payload.get("timeline_text") or "").strip()
            if not timeline_text:
                timeline_text = self.read_video_copywriting_project_evidence_text(evidence_dir, timeline_filename)
            if not entries:
                issues.append(f"{label} 条目为空")
            if not timeline_text:
                issues.append(f"{label} 时间线为空")
            commercially_usable = self.is_video_copywriting_track_quality_commercially_usable(
                quality,
                label,
                story_bucket_count,
            )
            if not commercially_usable:
                if label == "写作事件轨":
                    duration_minutes = as_float(quality.get("duration_minutes"), 0.0)
                    if duration_minutes <= 0:
                        duration_seconds = as_float(quality.get("duration_seconds"), 0.0)
                        if duration_seconds > 0:
                            duration_minutes = duration_seconds / 60.0
                    adaptive_min_rows = self.get_video_copywriting_adaptive_writing_event_min_rows(
                        quality,
                        story_bucket_count,
                    )
                    output_rows = as_int(quality.get("output_rows"), len(entries))
                    density = as_float(quality.get("density_per_minute"), 0.0)
                    issues.append(
                        f"{label} 质量校验未通过（{output_rows} 条，动态下限 {adaptive_min_rows} 条，"
                        f"时长 {duration_minutes:.1f} 分钟，密度 {density:.1f} 条/分钟）"
                    )
                else:
                    issues.append(describe_final_story_quality_failure(quality, entries, timeline_text, label))
            elif quality.get("passed") is False and label == "最终故事轨":
                adaptive_band = quality.get("adaptive_band") if isinstance(quality.get("adaptive_band"), dict) else {}
                adaptive_upper = as_int(adaptive_band.get("upper"), 0)
                output_rows = as_int(quality.get("output_rows"), len(entries))
                tail_gap = as_float(quality.get("tail_gap_seconds"), 0.0)
                configured_tail_tolerance = as_float(quality.get("tail_tolerance_seconds"), 0.35)
                effective_tail_tolerance = self.get_video_copywriting_final_story_effective_tail_tolerance_seconds(quality)
                min_story_rows = self.get_video_copywriting_adaptive_final_story_min_rows(
                    quality,
                    story_bucket_count,
                )
                if min_story_rows > 0 and output_rows < min_story_rows:
                    state["warnings"].append(
                        f"{label}生成了 {output_rows} 条，低于建议动态下限 {min_story_rows} 条；"
                        "结构连续且无硬错误，已标记为部分通过并继续写作。"
                    )
                if adaptive_upper > 0 and output_rows > adaptive_upper:
                    state["warnings"].append(
                        f"{label}生成了 {output_rows} 条，超过建议密度上限 {adaptive_upper} 条；"
                        "已保留全部证据并按完整识别结果继续。"
                    )
                if configured_tail_tolerance < tail_gap <= effective_tail_tolerance:
                    state["warnings"].append(
                        f"{label}尾部缺口 {tail_gap:.3f} 秒，超过原始容忍 {configured_tail_tolerance:.2f} 秒；"
                        f"按视频时长有效容忍 {effective_tail_tolerance:.2f} 秒继续写作。"
                    )
            return issues

        final_story = self.read_video_copywriting_project_evidence_json(evidence_dir, "final_story_track.json")
        writing_event = self.read_video_copywriting_project_evidence_json(evidence_dir, "writing_event_track.json")
        state["issues"].extend(inspect_track(final_story, "final_story_track_timeline.txt", "最终故事轨"))
        state["warnings"].extend(inspect_track(writing_event, "writing_event_track_timeline.txt", "写作事件轨"))
        if state["issues"]:
            state["reason"] = "完整全感知写作证据不可用：" + "；".join(state["issues"][:6])
            return state

        state["ok"] = True
        state["reason"] = "完整全感知写作证据可用。"
        state["story_bucket_count"] = story_bucket_count
        state["source_clip_count"] = source_clip_count
        state["audio_segment_count"] = audio_segment_count
        state["subtitle_count"] = subtitle_count
        return state

    def require_video_copywriting_full_writing_evidence_for_generation(
        self,
        project_evidence_path="",
        recognized_text="",
    ):
        state = self.inspect_video_copywriting_full_writing_evidence_state(project_evidence_path)
        if state.get("ok"):
            return state
        reason = str(state.get("reason") or "完整全感知写作证据缺失。").strip()
        message = (
            reason
            + "\n\n影视解说/口播文案必须使用整片级 final_story_track + writing_event_track。"
            + "\n原始桶文本、识别结果文本只能作为底层证据，不能替代完整写作证据。"
            + "\n请先重新跑通视频识别链路，生成连续、详细、可核验的整片证据后再生成文案。"
        )
        try:
            self.append_backend_log("完整全感知写作证据不可用，已阻止文案生成：" + reason, level="ERROR")
        except Exception:
            pass
        raise RuntimeError(message)

    def ensure_video_copywriting_full_writing_evidence_for_chat(self, recognized_text="", chat_context=None):
        project_evidence_path = ""
        video_path = ""
        require_full_evidence = False
        if isinstance(chat_context, dict):
            project_evidence_path = str(chat_context.get("project_evidence_path") or "")
            video_path = str(chat_context.get("video_path") or "")
            require_full_evidence = bool(
                chat_context.get("require_full_writing_evidence")
                or chat_context.get("strict_full_writing_evidence")
            )
        if not project_evidence_path:
            project_evidence_path = str(getattr(self, "video_copywriting_project_evidence_path", "") or "")
        if hasattr(self, "resolve_video_copywriting_latest_project_manifest_for_video"):
            try:
                fresh_path = self.resolve_video_copywriting_latest_project_manifest_for_video(
                    project_evidence_path,
                    video_path=video_path,
                )
            except Exception:
                fresh_path = ""
            if fresh_path and fresh_path != project_evidence_path:
                project_evidence_path = fresh_path
                if isinstance(chat_context, dict):
                    chat_context["project_evidence_path"] = fresh_path
                try:
                    self.video_copywriting_project_evidence_path = fresh_path
                    self.append_backend_log("写作证据已自动绑定当前视频的最新项目证据包，避免继续使用旧识别缓存。")
                except Exception:
                    pass
        source_text = str(recognized_text or getattr(self, "video_copywriting_last_result", "") or "").strip()
        if require_full_evidence:
            state = self.require_video_copywriting_full_writing_evidence_for_generation(
                project_evidence_path,
                recognized_text=source_text,
            )
            if isinstance(chat_context, dict):
                chat_context["full_writing_evidence_state"] = state
        rebuilt, source_label = self.build_video_copywriting_jiying_style_recognized_text(
            source_text,
            project_evidence_path,
        )
        if source_label:
            if isinstance(chat_context, dict):
                chat_context["full_writing_evidence_source"] = source_label
                if source_label != FULL_WRITING_EVIDENCE_SOURCE_LABEL:
                    chat_context["full_writing_evidence_degraded"] = True
            return rebuilt
        if source_text:
            if isinstance(chat_context, dict):
                chat_context["full_writing_evidence_source"] = "识别结果文本兜底"
                chat_context["full_writing_evidence_degraded"] = True
            return source_text
        return source_text

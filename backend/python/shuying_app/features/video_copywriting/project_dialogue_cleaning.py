# -*- coding: utf-8 -*-
"""Video copywriting project dialogue text cleanup."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from shuying_app.features.video_copywriting.asr_noise import (
    assess_video_copywriting_asr_dialogue_quality,
)
from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)

BASE_DIR = None
FINAL_STORY_TRACK_VERSION = None
LOCAL_SENSING_VERSION = None
VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = None
VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = None
VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = None
VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = None
WRITING_EVENT_TRACK_VERSION = None

_deps = {}


def configure_project_dialogue_cleaning_dependencies(**deps):
    global BASE_DIR, FINAL_STORY_TRACK_VERSION, LOCAL_SENSING_VERSION, VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS, VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION, VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION, VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE, WRITING_EVENT_TRACK_VERSION
    _deps.update(deps)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)
    FINAL_STORY_TRACK_VERSION = deps.get("FINAL_STORY_TRACK_VERSION", FINAL_STORY_TRACK_VERSION)
    LOCAL_SENSING_VERSION = deps.get("LOCAL_SENSING_VERSION", LOCAL_SENSING_VERSION)
    VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS = deps.get("VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS", VIDEO_COPYWRITING_EVENT_TIMELINE_TARGET_SECONDS)
    VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION = deps.get("VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION", VIDEO_COPYWRITING_PROJECT_EVIDENCE_VERSION)
    VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION = deps.get("VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION", VIDEO_COPYWRITING_QUALITY_ENGINE_VERSION)
    VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE = deps.get("VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE", VIDEO_COPYWRITING_RECOGNITION_EVIDENCE_MODE)
    WRITING_EVENT_TRACK_VERSION = deps.get("WRITING_EVENT_TRACK_VERSION", WRITING_EVENT_TRACK_VERSION)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting project evidence dependency not configured: {name}")
    return value



def SemanticVisionEngine(*args, **kwargs):
    return _dep("SemanticVisionEngine")(*args, **kwargs)


def build_final_story_track(*args, **kwargs):
    return _dep("build_final_story_track")(*args, **kwargs)


def build_writing_event_track(*args, **kwargs):
    return _dep("build_writing_event_track")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingProjectDialogueCleaningMixin:
    def clean_video_copywriting_writing_shot_output_text(self, text, fallback=""):
        text = self.rewrite_video_copywriting_story_index_sentence(text)
        if not text:
            text = self.rewrite_video_copywriting_story_index_sentence(fallback)
        if not text:
            return ""
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text, fallback)
        text = re.sub(r"(?:字幕\s*/\s*)?ASR\s*(?:连续)?(?:为|提示)?\s*[“\"]([^”\"]+)[”\"]", r"有人反复说“\1”", text, flags=re.IGNORECASE)
        text = re.sub(r"OCR\s*(?:提示|显示)?\s*[“\"]([^”\"]+)[”\"]", r"现场出现“\1”的提示", text, flags=re.IGNORECASE)
        text = re.sub(r"\b(?:ASR|OCR|COR|OCR_low)\b", "", text, flags=re.IGNORECASE)
        text = re.sub(r"明显为后期混入/转场噪声，对剧情贡献低", "短暂过渡，承接上一段混乱", text)
        text = re.sub(r"后期混入/转场噪声，对剧情贡献低", "短暂过渡，承接上一段混乱", text)
        text = re.sub(r"(?:无明确新动作|无明显新动作|声音模糊|无明显原声对白|无明显对白)，?", "", text)
        text = re.sub(r"调侃对白", "调侃交谈", text)
        text = re.sub(r"通过对白", "通过对话", text)
        text = re.sub(r"[，,；;]{2,}", "，", text)
        return text.strip(" ，,；;。")

    def is_video_copywriting_writing_dialogue_line_usable(self, dialogue):
        dialogue = repair_video_copywriting_known_asr_ocr_dialogue_errors(dialogue)
        dialogue = self.clean_video_copywriting_writing_dialogue_evidence_line(dialogue)
        if not dialogue or not self.is_video_copywriting_clean_dialogue_evidence(dialogue):
            return False
        if hasattr(self, "is_video_copywriting_commentary_narration_dialogue_text"):
            try:
                if self.is_video_copywriting_commentary_narration_dialogue_text(dialogue):
                    return False
            except Exception:
                pass
        normalized = self.normalize_video_copywriting_dialogue_match_text(dialogue)
        if len(normalized) < 3:
            return False
        quality = assess_video_copywriting_asr_dialogue_quality(dialogue)
        if not quality.get("verbatim_allowed"):
            return False
        if len(normalized) <= 5 and not re.search(r"(?:小心|放手|开车|快走|别动|趴下|救命|等一下|谢谢|对不起|不好意思|跛豪|英国佬|是嘛|动手|喂|家法伺候|给次机会|我马上改)", dialogue):
            return False
        if re.search(r"(?:relatively|where are you|feels like|hiding|dark|light|sleeping|owl|initially|gun|\$|вид|혹|іє)", dialogue, flags=re.IGNORECASE):
            return False
        latin_chars = len(re.findall(r"[A-Za-z]", dialogue))
        chinese_chars = len(re.findall(r"[\u4e00-\u9fff]", dialogue))
        if latin_chars >= 4 and (chinese_chars < 2 or latin_chars >= chinese_chars):
            return False
        compact = re.sub(r"\s+", "", dialogue)
        punctuation_count = len(re.findall(r"[，,。！？!?；;：:、]", dialogue))
        if len(normalized) > 92:
            return False
        if len(normalized) > 70 and punctuation_count >= 4:
            return False
        if re.search(r"[。！？!?][\u4e00-\u9fffA-Za-z0-9·・]{2,10}[:：]", compact):
            return False
        if re.search(r"[。！？!?][^。！？!?]{0,14}(?:大哥|老板|警官|阿sir|阿Sir)[，,].{0,18}(?:给.*机会|救|求你|放过|别)", compact):
            return False
        if re.search(r"(?:家法伺候|放下武器|够了)[。！？!?].{0,18}(?:给.*机会|我不管|杀一个算一个)", compact):
            return False
        bad_fragments = (
            "李宗盛",
            "三场",
            "进场",
            "都处走",
            "我行",
            "老母",
            "老奴",
            "恐іє",
            "025",
            "300万",
            "好啊",
            "我自创意溯饰了",
            "他们这是进化的",
            "我和封纳可以最快乐的",
            "你特别人是赌钱的",
            "你特别人的",
            "我姓家怎么解释",
            "我把这个手银敲打",
            "你刚刚才放往谴降",
            "是他想狠言我的",
            "放今天留你一条命",
            "马上开始五千多立",
            "在家别不说废话师傅就让可以加呀",
            "阿青上有火车受伤上去了",
            "周律师对谢辉",
            "你天不是来宾",
            "从法律角度看",
            "从法律角度来看",
            "谢谢大侠世界灭毒委员会",
            "感谢世界灭毒委员会",
            "有你才有我我卖毒",
            "汽车引擎的轰鸣声",
            "收到快帮我准备一下",
            "六楼二楼救命",
            "你们刚刚说的那个女孩根本就不会死悬赏",
            "拜拜宝宝",
            "国王的新衣",
            "都说不卖巴西猪啦",
            "我现在卖的是墨西哥猪",
            "听说你们欧洲的蘑菇卖得不错",
            "我宁愿相信伏姬",
            "每天都去警察局",
            "现场低声交谈",
            "警方初步证实",
            "被枪杀死者",
            "帮会背景",
            "毒品分销商",
            "可能是最后一次摆寿宴",
            "你看看你送他",
            "他是林萨",
            "没人可以阻止他是林萨",
            "你就一把枪打",
        )
        if compact in bad_fragments:
            return False
        if re.search(r"(?:溯饰|封纳|谴降|手银|贼气|家坊|狠言|不能确地址|五千多立|火车受伤|谢辉|师傅就让|今年兄弟|他妈|有你才有我.*卖毒|但是你有个儿|芬姐对不起|引擎.*轰鸣声|六楼二楼救命|拜拜.?宝宝|国王的新衣|巴西猪|墨西哥猪|欧洲的蘑菇|伏姬|每天都去警察局|现场低声交谈|警方初步证实|被枪杀死者|帮会背景|毒品分销商|最后一次摆寿宴|老子冷啊|你老哥不关我事|勾引我的|你看看你送他|他是林萨|没人可以阻止他|你就一把枪打|全家造谣|地方如|德华会好|毒片有关|做了明白|正党上人|明日扫地|七死十三赏|黑白两道炙手可热|医愿|马子补一补|美艳动人|吃什么补品)", compact):
            return False
        if re.search(r"(?:没晚).{0,12}(?:客人|场子|酒吧|夜店)", compact):
            return False
        if re.search(r"(?:整形).{0,12}(?:小弟|社团|帮派|兄弟|手下|堂口)", compact):
            return False
        if re.search(r"(?:干么加油|现在还着呢|好的好的.*喜欢嗨)", compact):
            return False
        return True

    def repair_video_copywriting_dialogue_text_for_export(self, dialogue, context=""):
        dialogue = self.clean_video_copywriting_writing_dialogue_evidence_line(dialogue)
        if not dialogue:
            return ""
        dialogue = repair_video_copywriting_known_asr_ocr_dialogue_errors(dialogue, context)
        compact_context = re.sub(r"\s+", "", str(context or ""))
        replacements = ()
        for pattern, replacement in replacements:
            dialogue = re.sub(pattern, replacement, dialogue)
        return dialogue.strip(" ，,；;。")

# -*- coding: utf-8 -*-
"""Video copywriting dialogue role and speaker inference helpers."""

from __future__ import annotations

import difflib
import math
import re

from shuying_app.features.video_copywriting.dialogue_role_filters import (
    is_video_copywriting_functional_dialogue_role,
)
from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)

VIDEO_COPYWRITING_DIALOGUE_PERFORMANCE_WORDS = (
    "哽咽", "哽住", "哭腔", "带哭腔", "抽泣", "哭泣", "啜泣", "含泪", "流泪",
    "低声", "小声", "轻声", "压低声音", "低沉", "柔声", "喃喃", "颤声", "颤抖", "喘息", "低声喘",
    "冷笑", "苦笑", "笑", "怒吼", "吼", "喊", "大喊", "尖叫",
    "沉默", "停顿", "叹气", "叹息", "迟疑", "犹豫", "激动",
    "愤怒", "生气", "害怕", "恐惧", "慌张", "崩溃", "无奈",
    "画外", "继续", "反问", "逼问", "质疑", "辩解", "语气讥讽", "语气转冷",
)
_VIDEO_COPYWRITING_DIALOGUE_PERFORMANCE_PATTERN = "|".join(
    re.escape(word) for word in VIDEO_COPYWRITING_DIALOGUE_PERFORMANCE_WORDS
)


def video_copywriting_dialogue_performance_pattern():
    return _VIDEO_COPYWRITING_DIALOGUE_PERFORMANCE_PATTERN



def configure_video_copywriting_generation_dialogue_roles_dependencies(**deps):
    _ = deps


class VideoCopywritingGenerationDialogueRolesMixin:
    def strip_dialogue_marker_word(self, role):
        role = str(role or "").strip().rstrip(" :：_—-")
        for word in ("台词", "对白"):
            if role.endswith(word):
                role = role[: -len(word)].strip().rstrip(" :：_—-")
                break
        return role.strip()

    def is_video_copywriting_invalid_dialogue_role(self, role):
        try:
            from shuying_app.features.video_copywriting.text_rules_dialogue import (
                VideoCopywritingTextRulesDialogueMixin,
            )

            return VideoCopywritingTextRulesDialogueMixin.is_video_copywriting_invalid_dialogue_role(self, role)
        except Exception:
            role = self.strip_dialogue_marker_word(str(role or ""))
            compact = re.sub(r"\s+", "", role.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’"))
            if not compact:
                return True
            if is_video_copywriting_functional_dialogue_role(compact):
                return True
            if len(compact) > 12:
                return True
            return bool(re.search(r"(?:画面|镜头|人物|场景|动作|解说|旁白|口播|龟龟|未确认|未知|男人|女人|男子|女子|记者|主持|警察|警员)$", compact))

    def get_video_copywriting_dialogue_role_name_rule(self):
        return (
            "原片对白行的方括号里必须先核对说话人证据。只有对白证据、画面上下文或写作前审查能确认真实角色名时，才写电影人物真实名字；"
            "如果证据只能确认外貌/身份，就写能区分人物的稳定身份，例如 [黑衣男人]、[灰外套男子]、[白西装男子]、[持刀女子]、[女警]、[便衣警察]，不要硬猜真实姓名。"
            "不能用 [未确认]、[未知]、[男人]、[女人]、[男子]、[女子]、[男主]、[女主] 这类空泛统称或占位名代替。"
            "无法确认姓名的警察/警员/手下/小弟/毒贩这类临时功能声，改成旁白转述，不要塞进 [角色名]台词；记者、医生等职业身份也只在确实推动剧情且证据稳定时少量使用。"
            "电话、广播、电视、无线电这类设备声不能直接写成 [手机]、[电话]；能确认真实说话人就写真实说话人，不能确认就改成旁白转述。"
            "台词开头被叫到的人不一定是说话人，不能把被称呼对象直接当成说话人；"
            "但台词正文必须完整保留，不能为了修角色名删掉开头称呼。"
            "如果识别依据或上下文已经能判断人物名，必须把统称替换为真实人名；不要临时编造名字。"
        )

    def get_video_copywriting_dialogue_forward_rule(self):
        return (
            "对白选择必须往下推进剧情：解说已经交代过的命令、动作、台词含义或人物反应，后面不能再用原声对白复述一遍。"
            "对白前一句如果已经写到某个镜头点，插入的对白必须选择这个镜头点之后最能推动下一步的真实台词，"
            "比如求情、反击、威胁、犹豫、揭露或态度变化，而不是回头重复刚刚解说过的那句命令或动作。"
            "如果合适的下一拍只有一句关键反应，可以独立保留；如果没有推动作用就少放或不放，不要为了凑原片占比把前一句解说复述成对白。"
            "对白块不能跳对白：同一组连续对白必须发生在同一场景、同一动作点、同一段冲突里；一旦换到新任务、新地点、新时间或新动作，例如从夫妻对话跳到命令手下查人，必须先插入解说过桥，不能直接连在同一个对白块里。"
            "对白要有长有短，句数由同场交锋自然决定，不设最低句数；同一原声段总时长必须控制在 30 秒以内，短促反应可以一句成立，关键冲突、求情、摊牌可以更长。"
        )

    def extract_video_copywriting_dialogue_roles(self, text):
        roles = []
        for raw_line in str(text or "").splitlines():
            match = re.match(r"^\s*\[([^\]\n]{1,40})\]", raw_line)
            if not match:
                continue
            role = self.strip_dialogue_marker_word(match.group(1))
            role = re.sub(r"\s+", "", role)
            if role and role not in roles:
                roles.append(role)
        return roles

    def normalize_video_copywriting_dialogue_match_text(self, text):
        text = re.sub(r"^\s*\[[^\]\n]{1,40}\]\s*", "", str(text or ""))
        text = re.sub(r"^\s*(?:字幕|声音|字幕/声音|台词|对白|说话人/身份|说话人|身份)\s*[:：]\s*", "", text)
        text = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
        return text.lower()

    def extract_video_copywriting_declared_speaker(self, voice_field):
        field = str(voice_field or "").strip()
        if not field:
            return "", ""
        match = re.search(r"(?:说话人/身份|说话人|发声者|身份)\s*[:：]\s*([^；;|，,。]{1,24})", field)
        if not match:
            return "", ""
        speaker = self.clean_video_copywriting_speaker_hint(match.group(1))
        if not speaker or speaker in {"未确认", "无法确认", "未知", "不确定"}:
            return "未确认", "识别字段未确认说话人"
        if is_video_copywriting_functional_dialogue_role(speaker):
            return "未确认", f"识别字段仅为功能身份“{speaker}”，不作为原声说话人"
        return speaker, "识别字段已标注说话人"

    def clean_video_copywriting_speaker_hint(self, speaker):
        speaker = str(speaker or "").strip()
        cache = getattr(self, "video_copywriting_speaker_hint_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_speaker_hint_cache = cache
        cached = cache.get(speaker)
        if cached is not None:
            return cached
        if len(cache) > 4096:
            cache.clear()
        original_speaker = speaker
        speaker = re.sub(r"^(?:说话人|身份|发声者)\s*[:：]\s*", "", speaker)
        performance_pattern = video_copywriting_dialogue_performance_pattern()
        speaker = re.sub(rf"\s*[（(]\s*(?:{performance_pattern})\s*[）)]\s*$", "", speaker)
        speaker = speaker.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’ ")
        speaker = self.strip_dialogue_marker_word(speaker)
        speaker = re.sub(r"\s+", "", speaker)
        speaker = re.sub(
            r"(?:点头|摇头|抬头|低头|转头|回头|皱眉|冷笑|苦笑|微笑|"
            r"当然地?|认真地?|急切地?|满不在乎地?|焦急地?|继续地?|低声|大声|微微|若有所思|看着|盯着)+$",
            "",
            speaker,
        )
        speaker = re.sub(r"(?:开始|继续|正在|正式|再度|突然|立刻|马上|低声|大声|喊话)$", "", speaker)
        if speaker in VIDEO_COPYWRITING_DIALOGUE_PERFORMANCE_WORDS:
            return ""
        if len(speaker) > 16:
            speaker = ""
        cache[original_speaker] = speaker
        return speaker

    def extract_video_copywriting_confirmed_role_names(self, text):
        text = str(text or "")
        if "确认角色" not in text:
            return []
        cache = getattr(self, "video_copywriting_confirmed_role_names_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_confirmed_role_names_cache = cache
        cache_key = (id(text), len(text), hash(text))
        cached = cache.get(cache_key)
        if cached is not None:
            return list(cached)
        if len(cache) > 128:
            cache.clear()
        names = []
        for match in re.finditer(r"确认角色(?:名|/稳定身份)?\s*[:：]\s*([^\n\r]+)", text):
            payload = re.split(
                r"(?:\s{2,}|证据状态|学习稿式|剧情顺序|电影解说|使用规则|段落主线|可用原声|可配画面|写作事件轨|剧情事实)",
                str(match.group(1) or ""),
                maxsplit=1,
            )[0]
            payload = payload[:600]
            for raw in re.split(r"[、,，/|；;]\s*", payload):
                name = self.clean_video_copywriting_speaker_hint(raw)
                if not name:
                    continue
                if name in {"男人", "女人", "男子", "女子", "男性", "女性", "年轻人", "年轻女性", "手下", "小弟", "同伴", "宾客"}:
                    continue
                if is_video_copywriting_functional_dialogue_role(name):
                    continue
                if len(name) <= 8 and name not in names:
                    names.append(name)
        cache[cache_key] = tuple(names)
        return names

    def extract_video_copywriting_confirmed_role_aliases(self, text):
        text = str(text or "")
        if "确认角色别名" not in text:
            return {}
        cache = getattr(self, "video_copywriting_confirmed_role_aliases_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_confirmed_role_aliases_cache = cache
        cache_key = (id(text), len(text), hash(text))
        cached = cache.get(cache_key)
        if cached is not None:
            return dict(cached)
        if len(cache) > 128:
            cache.clear()
        aliases = {}
        for match in re.finditer(r"确认角色别名\s*[:：]\s*([^\n\r]+)", text):
            for raw_pair in re.split(r"\s*(?:、|,|，|;|；|\|)\s*", str(match.group(1) or "")):
                pair = re.match(r"^(.{1,24}?)\s*(?:=>|->|→|=|统一写作)\s*(.{1,24})$", raw_pair.strip())
                if not pair:
                    continue
                alias = self.clean_video_copywriting_speaker_hint(pair.group(1))
                canonical = self.clean_video_copywriting_speaker_hint(pair.group(2))
                if not alias or not canonical or alias == canonical:
                    continue
                if len(alias) > 16 or len(canonical) > 12:
                    continue
                if is_video_copywriting_functional_dialogue_role(canonical):
                    continue
                aliases[alias] = canonical
        cache[cache_key] = dict(aliases)
        return aliases

    def resolve_video_copywriting_confirmed_role_alias(self, role, confirmed_roles, context_text=""):
        role = self.clean_video_copywriting_speaker_hint(role)
        if not role:
            return ""
        confirmed = []
        for name in confirmed_roles or []:
            name = self.clean_video_copywriting_speaker_hint(name)
            if name and name not in confirmed:
                confirmed.append(name)
        if role in confirmed:
            return role
        if not confirmed:
            return ""
        if role in {"男人", "女人", "男子", "女子", "男性", "女性", "男声", "女声", "对方", "旁白", "画外音"}:
            return ""

        compact_context = re.sub(r"\s+", "", str(context_text or ""))
        title_match = re.match(r"^([\u4e00-\u9fffA-Za-z])(?:先生|小姐|女士|太太|律师|医生|警官|老板|总|Sir|sir)$", role)
        if title_match:
            spouse_title = bool(re.search(r"(?:太太|夫人)$", role))
            if not spouse_title:
                same_surname = [name for name in confirmed if name.startswith(title_match.group(1))]
                if len(same_surname) == 1:
                    return same_surname[0]
        if is_video_copywriting_functional_dialogue_role(role):
            return ""

        for target in confirmed:
            if len(target) > 8:
                continue
            if len(role) >= 2 and (role in target or target in role):
                return target
            if 2 <= len(role) == len(target) <= 5:
                diff_count = sum(1 for left, right in zip(role, target) if left != right)
                shared_count = len(set(role) & set(target))
                if diff_count <= 1 and shared_count >= max(1, len(target) - 1):
                    return target
            if 2 <= len(role) <= 6 and 2 <= len(target) <= 6:
                ratio = difflib.SequenceMatcher(None, role, target).ratio()
                if ratio >= 0.78 and (set(role) & set(target)):
                    return target

        local_roles = self.extract_video_copywriting_dialogue_roles(context_text)
        if role in local_roles and role in compact_context:
            return role
        return ""

    def resolve_video_copywriting_role_alias_from_dialogue_reference(
        self,
        role,
        confirmed_roles,
        context_text="",
        reference_text="",
    ):
        reference = str(reference_text or "")
        context = str(context_text or "")
        if not reference or not context:
            return ""
        confirmed = {
            self.clean_video_copywriting_speaker_hint(name)
            for name in confirmed_roles or []
            if self.clean_video_copywriting_speaker_hint(name)
        }
        if not confirmed:
            return ""
        cache = getattr(self, "video_copywriting_dialogue_role_reference_index_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_dialogue_role_reference_index_cache = cache
        cache_key = (id(reference), len(reference), hash(reference))
        body_role_index = cache.get(cache_key)
        if body_role_index is None:
            body_role_index = {}
            # A timeline timestamp may precede a role bracket on the same line.
            # Do not let that metadata match consume the following [role] dialogue.
            for match in re.finditer(r"\[([^\]\n]{1,24})\]\s*([^/\[\n]{4,160})", reference):
                evidence_role = self.clean_video_copywriting_speaker_hint(match.group(1))
                if evidence_role not in confirmed:
                    continue
                body = re.split(r"\s+\[[^\]\n]{1,24}\]", match.group(2), maxsplit=1)[0].strip()
                if hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                    try:
                        body_key = self.normalize_video_copywriting_dialogue_match_text(body)
                    except Exception:
                        body_key = re.sub(r"[^\w\u4e00-\u9fff]", "", body).lower()
                else:
                    body_key = re.sub(r"[^\w\u4e00-\u9fff]", "", body).lower()
                if len(body_key) < 8:
                    continue
                previous = body_role_index.get(body_key)
                if previous is None:
                    body_role_index[body_key] = evidence_role
                elif previous != evidence_role:
                    body_role_index[body_key] = ""
            cache.clear()
            cache[cache_key] = body_role_index
        context_candidates = []
        first_part = re.split(r"[；;\n/]", context, maxsplit=1)[0].strip()
        if first_part:
            context_candidates.append(first_part)
        context_candidates.extend(re.findall(r"[“\"]([^”\"\n]{4,160})[”\"]", context[:2400]))
        for candidate in context_candidates:
            candidate = re.sub(r"^\s*\[[^\]\n]{1,24}\]\s*", "", candidate)
            candidate = re.sub(r"^[^“\"]{0,20}(?:说|问|喊|回答)[“\"]", "", candidate)
            if hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                try:
                    body_key = self.normalize_video_copywriting_dialogue_match_text(candidate)
                except Exception:
                    body_key = re.sub(r"[^\w\u4e00-\u9fff]", "", candidate).lower()
            else:
                body_key = re.sub(r"[^\w\u4e00-\u9fff]", "", candidate).lower()
            matched_role = body_role_index.get(body_key)
            if matched_role and matched_role != role:
                return matched_role
        return ""

    def normalize_video_copywriting_role_alias(self, role, context_text="", reference_text=""):
        role = self.clean_video_copywriting_speaker_hint(role)
        if not role:
            return ""
        context_text = str(context_text or "")
        reference_text = str(reference_text or "")
        cache = getattr(self, "video_copywriting_role_alias_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self.video_copywriting_role_alias_cache = cache
        cache_key = (
            role,
            id(context_text),
            len(context_text),
            hash(context_text),
            id(reference_text),
            len(reference_text),
            hash(reference_text),
        )
        cached = cache.get(cache_key)
        if cached is not None:
            return cached
        if len(cache) > 8192:
            cache.clear()
        confirmed = set(self.extract_video_copywriting_confirmed_role_names(reference_text))
        if "确认角色" in context_text:
            confirmed.update(self.extract_video_copywriting_confirmed_role_names(context_text))
        explicit_aliases = self.extract_video_copywriting_confirmed_role_aliases(reference_text)
        explicit_target = self.clean_video_copywriting_speaker_hint(explicit_aliases.get(role, ""))
        if explicit_target and not self.is_video_copywriting_invalid_dialogue_role(explicit_target):
            cache[cache_key] = explicit_target
            return explicit_target
        alias_context = context_text
        if len(alias_context) > 2400:
            alias_context = alias_context[:1600] + "\n" + alias_context[-600:]
        target = self.resolve_video_copywriting_role_alias_from_dialogue_reference(
            role,
            confirmed,
            context_text=alias_context,
            reference_text=reference_text,
        )
        if not target:
            target = self.resolve_video_copywriting_confirmed_role_alias(role, confirmed, context_text=alias_context)
        if target:
            cache[cache_key] = target
            return target
        if is_video_copywriting_functional_dialogue_role(role):
            cache[cache_key] = ""
            return ""
        if role in confirmed:
            cache[cache_key] = role
            return role
        cache[cache_key] = role
        return role

    def split_video_copywriting_inline_dialogue_role(self, text, reference_text=""):
        text = str(text or "").strip()
        if not text:
            return "", ""
        bracket_match = re.match(r"^\s*\[([^\]\n]{1,60})\]\s*[:：]?\s*(.+?)\s*$", text)
        if bracket_match:
            raw_role = bracket_match.group(1)
            body = bracket_match.group(2).strip()
            performance_pattern = video_copywriting_dialogue_performance_pattern()
            body = re.sub(rf"^[（(]\s*(?:{performance_pattern})\s*[）)]\s*[:：]?\s*", "", body)
            body = re.sub(rf"^(?:{performance_pattern})(?:地)?(?:说|问|喊|吼|叫|回答|回应|开口|哭|笑)?\s*[:：]\s*", "", body)
            body = re.split(r"\s*/\s*(?=[:：]?\S)", body, maxsplit=1)[0].strip()
            role_candidates = [part for part in re.split(r"\s*(?:/|、|,|，|\|)\s*", raw_role) if part]
            role = ""
            for candidate in reversed(role_candidates):
                candidate = self.normalize_video_copywriting_role_alias(candidate, text, reference_text)
                if candidate and not self.is_video_copywriting_invalid_dialogue_role(candidate):
                    role = candidate
                    break
            return role, body
        colon_match = re.match(r"^\s*([^：:；;，,。|/\n]{1,18})\s*[:：]\s*(.+?)\s*$", text)
        if colon_match:
            role = self.normalize_video_copywriting_role_alias(colon_match.group(1), text, reference_text)
            body = colon_match.group(2).strip()
            body = re.split(r"\s*/\s*(?=[:：]?\S)", body, maxsplit=1)[0].strip()
            if role and body and not self.is_video_copywriting_invalid_dialogue_role(role):
                return role, body
        text = re.sub(r"^[：:]+", "", text).strip()
        return "", text

    def extract_video_copywriting_addressed_role(self, dialogue):
        text = self.normalize_video_copywriting_evidence_dialogue_text(dialogue)
        if not text:
            return ""
        match = re.match(
            r"^([\u4e00-\u9fffA-Za-z0-9·・]{1,8}(?:哥|姐|叔|伯|爷|姨|妈|爸|Sir|sir|总|警官|老板|老师|医生|阿sir|阿Sir))(?=$|[\s　,，。.!！?？:：;；、])",
            text,
        )
        if match:
            role = self.clean_video_copywriting_speaker_hint(match.group(1))
            if re.match(r"^(?:我|你|他|她|咱|俺|我们|你们|他们|她们|自己)(?:爸|妈|哥|姐|叔|伯|爷|姨)$", role):
                return ""
            return role
        return ""

    def resolve_video_copywriting_visual_speaker_alias(self, speaker, context_text="", addressed=""):
        speaker = self.clean_video_copywriting_speaker_hint(speaker)
        addressed = self.clean_video_copywriting_speaker_hint(addressed)
        if not speaker or (addressed and speaker == addressed):
            return speaker, ""
        return speaker, ""

    def is_video_copywriting_context_speaker_candidate(self, speaker, context_text=""):
        speaker = self.clean_video_copywriting_speaker_hint(speaker)
        if not speaker or self.is_video_copywriting_invalid_dialogue_role(speaker):
            return False
        if len(speaker) < 2:
            return False
        if re.search(r"(?:你|我|他|她|咱|俺|我们|你们|他们|她们|自己)", speaker):
            return False
        if re.search(
            r"(?:镜头|画面|字幕|声音|背景|音乐|屏幕|监控|文件|资料|路线|数据|房门|汽车|轿车|"
            r"外套|衬衫|夹克|西装$|皮衣$|帽子|眼镜|手套|领带|公文包|手机|电脑)$",
            speaker,
        ):
            return False
        if re.search(
            r"(?:剧情|主线|线索|局势|关系|调查|冲突|真相|讲法|精讲|略讲|正常讲|"
            r"低信息|过场|可用原声|可用对白|内部|安全区|写法|剪辑参考|保证|补充内容)",
            speaker,
        ):
            return False
        if re.search(
            r"(?:开始|继续|正在|突然|立刻|马上|低声|大声|微微|若有所思|当然|认真|"
            r"点头|摇头|追问|逼问|质问|回答|解释|汇报|发言|开口|说|问)$",
            speaker,
        ):
            return False
        context = re.sub(r"\s+", "", str(context_text or ""))
        if not context:
            return True
        if speaker in context:
            return True
        return False

    def extract_video_copywriting_context_speaker_candidates(self, source_text):
        source = str(source_text or "")
        if not source:
            return []
        candidates = []
        speaker_token = r"[\u4e00-\u9fffA-Za-z0-9·・]{2,12}"
        speech_actions = (
            r"发言|发话|开口|喊|呼喊|叫住|求饶|求情|辩解|质问|追问|逼问|询问|"
            r"警告|提醒|命令|汇报|安抚|劝阻|回答|回应|接话|解释|补充|承认|拒绝|反问|"
            r"强调|说|问|骂|怒吼|称呼"
        )
        for match in re.finditer(
            rf"(?P<speaker>{speaker_token})(?:微微|认真|继续|当然|急切|低声|大声|点头|摇头|转头|看着|盯着|"
            rf"[^，。；;、|]{{0,10}})?(?:地)?(?P<action>{speech_actions})",
            source,
        ):
            speaker = self.clean_video_copywriting_speaker_hint(match.group("speaker"))
            if not self.is_video_copywriting_context_speaker_candidate(speaker, source):
                continue
            action = str(match.group("action") or "")
            score = 1.0 + match.start() / max(len(source), 1)
            if re.search(r"(?:回答|回应|接话|解释|补充|承认|拒绝|辩解|求情|反问)", action):
                score += 2.0
            elif re.search(r"(?:追问|逼问|质问|询问|问)", action):
                score += 1.2
            if re.search(r"(?:说|发言|开口|汇报|命令|警告|提醒|强调)", action):
                score += 0.8
            candidates.append(
                {
                    "speaker": speaker,
                    "action": action,
                    "score": score,
                    "start": match.start(),
                    "end": match.end(),
                }
            )
        return candidates

    def infer_video_copywriting_answer_target_from_context(self, context_text, dialogue_text="", addressed=""):
        context = re.sub(r"\s+", "", str(context_text or ""))
        if not context:
            return "", ""
        addressed = self.clean_video_copywriting_speaker_hint(addressed)
        dialogue = self.normalize_video_copywriting_evidence_dialogue_text(dialogue_text)
        speaker_token = r"[\u4e00-\u9fffA-Za-z0-9·・]{1,12}"
        patterns = (
            rf"(?:追问|逼问|质问|询问|问向|看着|盯着)(?P<speaker>{speaker_token})",
            rf"(?P<speaker>{speaker_token})(?:被|遭到)?(?:追问|逼问|质问|询问)",
        )
        for pattern in patterns:
            for match in re.finditer(pattern, context):
                speaker = self.clean_video_copywriting_speaker_hint(match.group("speaker"))
                if addressed and speaker == addressed:
                    continue
                if not self.is_video_copywriting_context_speaker_candidate(speaker, context):
                    continue
                if re.search(r"(?:吗|呢|为什么|怎么|知不知道|是不是|可不可以|能不能|要怎么)", dialogue):
                    if not re.search(r"(?:当然|不是|就是|会|没有|知道|不知道|可以|不可以|别|不要|死|命|钱|块|元)", dialogue):
                        continue
                return speaker, f"上下文显示该人物是被追问/逼问对象，当前台词更像回答"
        return "", ""

    def infer_video_copywriting_hard_dialogue_speaker(self, dialogue, context="", declared_speaker=""):
        dialogue_clean = self.repair_video_copywriting_dialogue_text_for_export(dialogue, context)
        dialogue_clean = repair_video_copywriting_known_asr_ocr_dialogue_errors(dialogue_clean, context)
        compact = re.sub(r"\s+", "", dialogue_clean)
        declared_speaker = self.clean_video_copywriting_speaker_hint(declared_speaker)
        if not compact:
            return "", ""
        # Speaker overrides must stay evidence-driven. Film-specific dialogue
        # shortcuts caused names from one movie to leak into another movie.
        return "", ""

    def infer_video_copywriting_speaker_hint(self, visual_text, dialogue_text, narrative_text="", voice_field=""):
        declared, declared_reason = self.extract_video_copywriting_declared_speaker(voice_field)
        context_text = "；".join(
            part for part in (visual_text, narrative_text, voice_field, dialogue_text) if str(part or "").strip()
        )
        hard_speaker, hard_reason = self.infer_video_copywriting_hard_dialogue_speaker(
            dialogue_text,
            context_text,
            declared_speaker=declared,
        )
        if declared:
            if hard_speaker and hard_speaker != declared:
                return hard_speaker, f"{hard_reason}，覆盖不一致的识别字段“{declared}”"
            return declared, declared_reason
        addressed = self.extract_video_copywriting_addressed_role(dialogue_text)
        if hard_speaker:
            return hard_speaker, hard_reason
        context_candidates = []
        for label, source in (("画面", visual_text), ("叙事作用", narrative_text)):
            for candidate in self.extract_video_copywriting_context_speaker_candidates(source):
                candidate["label"] = label
                context_candidates.append(candidate)
        if context_candidates:
            context_candidates.sort(key=lambda item: (float(item.get("score", 0.0) or 0.0), int(item.get("start", 0) or 0)), reverse=True)
            speaker = self.clean_video_copywriting_speaker_hint(context_candidates[0].get("speaker"))
            if speaker and speaker != addressed and not (addressed and (speaker in addressed or addressed in speaker)):
                resolved, alias_reason = self.resolve_video_copywriting_visual_speaker_alias(speaker, context_text, addressed)
                return resolved, alias_reason or f"{context_candidates[0].get('label')}显示{speaker}正在{context_candidates[0].get('action')}发声"
        answer_speaker, answer_reason = self.infer_video_copywriting_answer_target_from_context(
            context_text,
            dialogue_text,
            addressed=addressed,
        )
        if answer_speaker:
            resolved, alias_reason = self.resolve_video_copywriting_visual_speaker_alias(answer_speaker, context_text, addressed)
            return resolved, alias_reason or answer_reason
        speaker_pattern = (
            r"(?P<speaker>"
            r"(?:白西装男子|白衣男子|黑皮衣男子|黑衣男子|黑衣男人|花衬衫男子|西装男子|西装男|右侧西装男|中年男子|年轻男子|大个子男子|"
            r"灰夹克男子|长发女子|持刀女子|嫌疑女子|女警|男警|便衣男子|便衣警察|制服警员|警员|警察|嫌疑人|"
            r"灰外套男子|灰衣男子|戴帽男子|戴帽男人|光头男子|光头男人|左侧男子|右侧男子|左侧男人|右侧男人)"
            r")"
        )
        action_pattern = (
            r"(?:开始|继续|正在|正式|再度|突然|立刻|马上|低声|大声|抬手|转头|回头|俯身|仰视|盯着|看着|朝.*?){0,4}"
            r"(?:发话|开口|喊|呼喊|叫住|求饶|求情|辩解|质问|警告|提醒|命令|汇报|安抚|劝阻|回答|接话|说|问|骂|怒吼|强调|称呼)"
        )
        for label, source in (("叙事作用", narrative_text), ("画面", visual_text)):
            source = str(source or "")
            if not source:
                continue
            match = re.search(speaker_pattern + r"[^，。；;、|]{0,18}" + action_pattern, source)
            if match:
                speaker = self.clean_video_copywriting_speaker_hint(match.group("speaker"))
                if speaker and speaker != addressed and not (addressed and (speaker in addressed or addressed in speaker)):
                    resolved, alias_reason = self.resolve_video_copywriting_visual_speaker_alias(speaker, context_text, addressed)
                    return resolved, alias_reason or f"{label}显示该身份在发声"
        for label, source in (("画面", visual_text), ("叙事作用", narrative_text)):
            source = str(source or "")
            if not source:
                continue
            match = re.search(
                speaker_pattern + r"[^，。；;、|]{0,28}(?:脸部特写|面部特写|正面|侧面|嘴型|语气|声音|继续仰视|低头俯视|盯住|看着对方)",
                source,
            )
            if match:
                speaker = self.clean_video_copywriting_speaker_hint(match.group("speaker"))
                if speaker and speaker != addressed and not (addressed and (speaker in addressed or addressed in speaker)):
                    resolved, alias_reason = self.resolve_video_copywriting_visual_speaker_alias(speaker, context_text, addressed)
                    return resolved, alias_reason or f"{label}把该身份作为发声画面中心"
        dialogue_clean = self.normalize_video_copywriting_evidence_dialogue_text(dialogue_text)
        if addressed:
            fallback_match = re.search(
                r"(白西装男子|白衣男子|西装男子|西装男)[^，。；;、|]{0,28}(?:求饶|求情|辩解|解释|恳求|急切|发抖)",
                context_text,
            )
            if fallback_match:
                speaker = self.clean_video_copywriting_speaker_hint(fallback_match.group(1))
                resolved, alias_reason = self.resolve_video_copywriting_visual_speaker_alias(speaker, context_text, addressed)
                if resolved and resolved != addressed:
                    return resolved, alias_reason or f"台词开头称呼“{addressed}”，同场景画面显示{speaker}在求饶发声"
            return "未确认", f"台词开头称呼“{addressed}”，该称呼更像被叫对象，不能直接当说话人"
        return "未确认", "识别结果未稳定确认说话人"

    def parse_video_copywriting_timeline_line(self, line):
        line = str(line or "").strip()
        match = re.match(r"^(?:\d{1,4}\s*[.、]\s*)?\[(?P<start>[\d:.]+)\s*(?:->|-|—|–)\s*(?P<end>[\d:.]+)\]\s*(?P<body>.+)$", line)
        if not match:
            return None
        body = match.group("body").strip()
        parts = [part.strip() for part in body.split("|")]
        if len(parts) < 3:
            dialogue_match = re.search(r"(?:可用原声|可用对白|原声对白|对白证据|对白理解线索|对白|台词)\s*[:：]\s*(?P<voice>.+)$", body)
            voice = dialogue_match.group("voice").strip() if dialogue_match else ""
            if voice:
                voice = re.split(r"\s*(?:画面事实|剪辑参考|讲法|内部写作方向|安全区|写法|剧情锚点)\s*[:：]", voice, maxsplit=1)[0].strip(" ，,。；;")
            narrative = body[: dialogue_match.start()].strip(" ，,。；;") if dialogue_match else body
            return {
                "start": match.group("start"),
                "end": match.group("end"),
                "shot": "",
                "visual": narrative,
                "voice": voice,
                "speaker_field": "",
                "narrative": narrative,
                "confidence": "",
                "raw": line,
            }
        if len(parts) < 3:
            return None
        return {
            "start": match.group("start"),
            "end": match.group("end"),
            "shot": parts[0] if len(parts) > 0 else "",
            "visual": parts[1] if len(parts) > 1 else "",
            "voice": parts[2] if len(parts) > 2 else "",
            "speaker_field": parts[3] if len(parts) > 5 else "",
            "narrative": parts[4] if len(parts) > 5 else (parts[3] if len(parts) > 3 else ""),
            "confidence": parts[5] if len(parts) > 5 else (parts[4] if len(parts) > 4 else ""),
            "raw": line,
        }

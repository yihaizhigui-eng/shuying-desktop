# -*- coding: utf-8 -*-
"""Video copywriting dialogue evidence text normalization and splitting."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting.dialogue_text_repairs import (
    repair_video_copywriting_known_asr_ocr_dialogue_errors,
)

_deps = {}

_DIALOGUE_PERFORMANCE_WORDS = (
    "哽咽", "哽住", "哭腔", "带哭腔", "抽泣", "哭泣", "啜泣", "含泪", "流泪",
    "低声", "小声", "轻声", "压低声音", "低沉", "柔声", "喃喃", "颤声", "颤抖", "喘息", "低声喘",
    "冷笑", "苦笑", "笑", "怒吼", "吼", "喊", "大喊", "尖叫",
    "沉默", "停顿", "叹气", "叹息", "迟疑", "犹豫", "激动",
    "愤怒", "生气", "害怕", "恐惧", "慌张", "崩溃", "无奈",
    "画外", "继续", "反问", "逼问", "质疑", "辩解", "语气讥讽", "语气转冷",
)


def _dialogue_performance_pattern():
    return "|".join(re.escape(word) for word in _DIALOGUE_PERFORMANCE_WORDS)


def configure_video_copywriting_dialogue_evidence_text_dependencies(**deps):
    _deps.update(deps)

class VideoCopywritingDialogueEvidenceTextMixin:
    def normalize_video_copywriting_speaker_colon_dialogue(self, text):
        text = str(text or "").strip()
        if not text or text.startswith("["):
            return text
        match = re.match(r"^\s*([^：:；;，,。|/\n]{1,18})\s*[:：]\s*[“\"'‘]?\s*(.+?)\s*[”\"'’]?\s*$", text)
        if not match:
            return text
        raw_role = match.group(1).strip()
        body = match.group(2).strip()
        if not raw_role or not body:
            return text
        if raw_role in {
            "字幕",
            "声音",
            "字幕/声音",
            "台词",
            "对白",
            "原声",
            "原声对白",
            "画面",
            "镜头",
            "视觉",
            "事件推进",
            "叙事作用",
            "线索",
            "置信度",
            "ASR",
            "OCR",
            "COR",
            "OCR_low",
        }:
            return text
        role = raw_role
        try:
            role = self.clean_video_copywriting_speaker_hint(raw_role)
            if not role or self.is_video_copywriting_invalid_dialogue_role(role):
                if re.search(r"(?:语气|声音|音频|字幕|提示|旁白|低声|大声|喘息|哀求|听辨)", raw_role):
                    return body
                return text
        except Exception:
            role = re.sub(r"\s+", "", raw_role).strip("[]【】()（）")
            if not role or len(role) > 16:
                return text
        body = body.strip(" \t\r\n\"'“”‘’")
        if not body:
            return text
        return f"[{role}]{body}"

    def is_video_copywriting_commentary_narration_dialogue_text(self, text):
        raw = str(text or "").strip()
        if not raw:
            return False
        has_role_marker = False
        bracket_match = re.match(r"^\s*\[([^\]\n]{1,40})\]\s*(.+?)\s*$", raw)
        if bracket_match:
            has_role_marker = True
            role = bracket_match.group(1).strip()
            try:
                if self.is_video_copywriting_invalid_dialogue_role(role):
                    return True
            except Exception:
                if re.search(r"(?:解说|旁白|画外|主播|博主|口播|龟龟)", role):
                    return True
            raw = bracket_match.group(2).strip()
        compact = re.sub(r"\s+", "", raw)
        compact = compact.strip(" |/：:，,。；;、“”\"'[]（）()")
        if not compact:
            return False
        if re.search(r"^(?:大家好|哈喽大家|hello大家|各位好).{0,12}(?:我是|这里是|今天)", compact, flags=re.IGNORECASE):
            return True
        if re.search(r"^(?:今天|这期|本期|这一期|接下来)(?:我们|咱们|给大家|来|要|继续).{0,18}(?:讲|聊|看|分析|解读|盘|说|深度)", compact):
            return True
        if re.search(r"^(?:我是|这里是).{0,10}(?:龟龟|解说|电影|影视|影评|述影)", compact):
            return True
        if re.search(r"^(?:故事|电影|影片|片子|剧情|开场|一开场|开头).{0,12}(?:先|直接|来到|交代|给到|讲|告诉|切到|落在)", compact):
            return True
        commentary_fragments = (
            "大家好我是",
            "我是龟龟",
            "专注犯罪悬疑的龟龟",
            "今天我们讲",
            "今天咱们讲",
            "今天给大家讲",
            "带大家看",
            "我们来聊",
            "我们来讲",
            "接下来让我们",
            "接下来咱们",
            "接下来我们",
            "这部电影",
            "这部影片",
            "这部片",
            "这个电影",
            "这场戏",
            "这段戏",
            "这一幕",
            "这个镜头",
            "这段画面",
            "这里的节奏",
            "镜头给到",
            "画面给到",
            "画面里",
            "画面中",
            "我们看到",
            "可以看到",
            "你会发现",
            "观众看到",
            "观众以为",
            "观众会",
            "导演",
            "编剧",
            "剪辑",
            "配乐",
            "拉片",
            "解说",
            "口播",
            "文案",
            "爆款开头",
            "高光开头",
        )
        chinese_count = len(re.findall(r"[\u4e00-\u9fff]", compact))
        if chinese_count >= 14 and any(fragment in compact for fragment in commentary_fragments):
            return True
        if re.search(
            r"^(?:原来|其实|随后|紧接着|另一边|转头|与此同时).{0,20}"
            r"(?:他|她|警方|众人|两人|一行人|男人|女人|主角|反派|角色).{0,24}"
            r"(?:发现|来到|看到|知道|决定|开始|准备|继续|被|把|逼到|卷进)",
            compact,
        ):
            return True
        if chinese_count >= 18 and re.search(
            r"(?:镜头|画面|故事|剧情|导演|观众|我们|大家|这里|这场|这段|这一幕).{0,18}"
            r"(?:交代|说明|暗示|推进|表现|告诉|给到|拉开|转入|制造|解释)",
            compact,
        ):
            return True
        if not has_role_marker and chinese_count >= 5:
            strong_dialogue = self.has_video_copywriting_unmarked_dialogue_voice(compact)
            narrative_start = re.search(
                r"^(?:原来|其实|随后|紧接着|另一边|与此同时|同一时间|转眼|很快|眼下|"
                r"来到|听说|只是因为|最危险|越来越多|正在|然后|可|但|于是|这一天)",
                compact,
            )
            narrative_fragment = re.search(
                r"(?:警方|警队|集团|公司|暗线|卧底|身份|情报|交易|货主|手下|危机|现场|车子|支援|"
                r"安排|目的|通话|监听|记者|调查|线索|资料|证据|关系|误会|火力|保镖|兄弟|角色|风险|"
                r"办案|酒店|酒会|角落|房卡|房间|危机关头|耳中)",
                compact,
            )
            narrative_verb = re.search(
                r"(?:发现|来到|看到|知道|决定|开始|准备|继续|确认|通知|派人|追踪|监听|遭遇|袭击|"
                r"逃离|离开|承认|安排|推动|吞下|嫁祸|判断|揭示|交代|解除|压近|救下|完成|"
                r"觉得|相信|担心|不愿意|救过|听懂|发酵|逼到|联系|约|拉到|塞给|等着|护住|同步)",
                compact,
            )
            if re.search(
                r"^[\u4e00-\u9fff·・]{2,8}(?:觉得|知道|相信|担心|不愿意|始终|马上|决定|确认|听懂|来到|遭遇)",
                compact,
            ):
                return True
            if re.search(
                r"^[\u4e00-\u9fff·・]{2,8}(?:第一时间|立刻|马上|用尽|拼尽|扑倒|察觉|带着)",
                compact,
            ):
                return True
            if re.search(r"^(?:难道|到底).{0,16}(?:真的|才是|哪一个|解决|亲手)", compact):
                return True
            if not strong_dialogue and (narrative_start or (narrative_fragment and narrative_verb)):
                return True
            if chinese_count >= 14 and narrative_fragment and narrative_verb:
                return True
            if chinese_count >= 5 and re.search(
                r"(?:趁着|周围没人|角落|悄悄|房卡|房间里|等着|危机关头|拼尽力气|护住|"
                r"通话|同步传到|耳中|之后[\u4e00-\u9fff]{1,6}|一起办案|联系不上|"
                r"正和[\u4e00-\u9fffA-Za-z]{1,12}一起|带着[\u4e00-\u9fff]{1,8}准备|行动人员)",
                compact,
            ):
                return True
        if self.is_video_copywriting_unmarked_long_narrative_dialogue_text(compact, has_role_marker=has_role_marker):
            return True
        return False

    def has_video_copywriting_unmarked_dialogue_voice(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        if not compact:
            return False
        return bool(
            re.search(
                r"(?:我|你|您|咱|谁|什么|怎么|为什么|哪|别|不要|不能|不是|是不是|给我|告诉我|"
                r"吗|嘛|呢|吧|啊|呀|啦|呗|喂|老板|大哥|求你|救命|放手|开门|小心)",
                compact,
                flags=re.IGNORECASE,
            )
        )

    def is_video_copywriting_unmarked_long_narrative_dialogue_text(self, text, has_role_marker=False):
        if has_role_marker:
            return False
        compact = re.sub(r"\s+", "", str(text or ""))
        compact = compact.strip(" |/：:，,。；;、“”\"'[]（）()")
        if not compact:
            return False
        chinese_count = len(re.findall(r"[\u4e00-\u9fff]", compact))
        if chinese_count <= 4:
            return False
        if self.has_video_copywriting_unmarked_dialogue_voice(compact):
            return False
        return True

    def is_video_copywriting_non_quotable_dialogue_text(self, text):
        compact = re.sub(r"\s+", "", str(text or ""))
        compact = compact.strip(" |/：:，,。；;、“”\"'[]（）()")
        if not compact:
            return True
        try:
            if self.is_video_copywriting_commentary_narration_dialogue_text(text):
                return True
        except Exception:
            pass
        if re.fullmatch(r"【[^】]{1,40}】", compact):
            return True
        if re.fullmatch(r"(?:\[[^\]]{1,40}\]|【[^】]{1,40}】)+", compact):
            return True
        if re.search(r"lsr版|lsr 版|OCR|字幕识别", compact, flags=re.I):
            return True
        bad_exact = {
            "无",
            "无对白",
            "无原声对白",
            "无明显对白",
            "无明显原声对白",
            "无明显原声",
            "未识别",
            "未识别对白",
            "未识别原声对白",
            "无明确对白",
            "无稳定对白",
            "无可引用对白",
            "对白延续",
            "原声对白余韵",
            "声音未识别",
            "其他声音未识别",
            "背景音乐",
            "音乐持续",
            "环境声",
            "现场环境声",
            "环境低语",
            "低语",
            "脚步声",
            "枪声",
            "音效",
            "杂音",
            "喘息声",
            "低声哀求声",
            "手机铃声",
            "拨号声",
            "听不清",
            "部分听不清",
            "英文对话延续",
            "无明显新增对白",
            "尾句延续",
            "听辨不清",
            "对白含混",
            "后半句听辨不清",
            "人声",
            "杯盘声",
            "祝酒声",
            "新闻播报声渐起",
            "新闻播报",
            "广播声",
            "电视声",
            "播报声",
            "画外音",
            "旁白",
            "新闻播报尾声",
            "低沉配乐",
            "宴席人声杯盘声",
            "嘈杂争执声",
            "警员制止声",
        }
        if compact in bad_exact:
            return True
        bad_fragments = (
            "无明显对白",
            "无明显原声对白",
            "无明确对白",
            "无可引用对白",
            "对白延续",
            "原声对白余韵",
            "背景音乐",
            "新闻播报",
            "广播声",
            "电视声",
            "播报声",
            "画外音",
            "旁白",
            "音乐持续",
            "环境声",
            "环境音",
            "现场环境声",
            "环境低语",
            "低语",
            "脚步声",
            "枪声",
            "音效",
            "杂音",
            "噪声",
            "喘息声",
            "低声哀求声",
            "手机铃声",
            "拨号声",
            "听不清",
            "未识别",
            "未能识别",
            "无法识别",
            "声音模糊",
            "英文对话延续",
            "部分听不清",
            "后期混入",
            "转场器声",
            "无明显新增对白",
            "尾句延续",
            "听辨不清",
            "对白含混",
            "后半句听辨不清",
            "刀身轻晃",
            "金属声",
            "雪茄轻轻敲动",
            "人声",
            "杯盘声",
            "祝酒声",
            "新闻播报声",
            "低沉配乐",
            "确认过没有机场",
            "三九二八七收到",
            "两位医生一会儿留在电梯",
            "听到了哦",
            "嘈杂争执声",
            "制止声",
            "菲律宾警察继续询问",
            "你十五单",
            "十七年走",
            "送错地方",
            "请你离开李涛",
            "转头看向",
            "故意大声说话",
            "公司之前收到",
            "收到一封",
            "寄来的信",
            "这里有很多记者",
            "查证件",
            "都要查证件",
            "如果双方没有问题",
            "可以在这里签名",
            "不妨碍你夸我",
            "我很早就听说过于顺天",
            "收到出管",
            "在保镖簇拥下",
            "记者围堵",
            "闪光灯",
            "利用石柱掩护",
            "冷静地还击",
            "每一枪都精准",
            "压制住",
            "的火力",
            "跳下轨道",
            "展开追逐",
            "老板大新闻快看一下",
            "老板大青",
            "全都是我大哥",
            "小和尚是真的给滚滚",
            "居然一块来",
            "多给你一毛",
            "说句谢谢",
            "合会调查科",
            "接手追查怎么了",
            "前几天有女学生",
            "你认为应该怎样",
            "拜拜宝宝",
            "国王的新衣",
            "不要上面有一些四大",
            "太平兄弟擦姐",
            "阿巴斯都出去了",
            "于玄天",
            "于春天",
            "一义先生",
            "你的疑义",
            "老大电话卖搞定",
            "电话卖搞定",
            "阿天家访守候",
            "你让我杀了他够了",
            "你让我杀了他就够了",
            "巴西猪",
            "墨西哥猪",
            "欧洲的蘑菇",
            "伏姬",
            "每天都去警察局",
            "现场低声交谈",
            "警方初步证实",
            "被枪杀死者",
            "帮会背景",
            "毒品分销商",
            "最后一次摆寿宴",
            "可能是最后一次摆寿宴",
            "你老哥不关我事",
            "勾引我的",
            "老子冷啊",
            "你看看你送他",
            "我希望你们将来在分析这些数据的时候",
            "他是林萨",
            "没人可以阻止他是林萨",
            "你就一把枪打",
            "泄露什么粉笔",
            "什么粉笔",
            "我打断他的",
            "梁回",
            "见得光头",
            "抓地桑",
            "干什么什么",
            "别小子行啊",
            "卖卖伙计",
            "不能再留在正卿",
            "警察清了他的底盘",
            "大概警察清了他的底盘",
        )
        if any(fragment in compact for fragment in bad_fragments):
            quoted = re.findall(r"[“\"']([^“”\"']{2,60})[”\"']", str(text or ""))
            if not quoted:
                return True
            if len(re.findall(r"[\u4e00-\u9fff]", compact)) <= 12:
                return True
        if re.search(
            r"(?:万豆|给我次机会[^，。！？!?]{0,12}难住|是可别说|有两个人看你他们打谁|没人可以阻止他是林萨|你就一把枪打)",
            compact,
        ):
            return True
        if re.search(
            r"(?:阿天家访守候|一义先生|你的疑义|于玄天|于春天|老大电话卖搞定|电话卖搞定|"
            r"不要上面有一些四大|太平兄弟擦姐|阿巴斯都出去了|你让我杀了[，,、]*(?:他)?(?:就)?够了)",
            compact,
        ):
            return True
        if re.search(r"(?:万.{0,2}没有还够|是可.{0,4}说声)", compact):
            return True
        if re.search(
            r"(表情|眼神|神色|视线|双手|上前阻拦|走进|来到|护送|挽着|接过身份证|仔细核对|"
            r"站满|纷纷低头|大步走进|摘下墨镜|露出一抹|记者们|疯狂拍照|场面一度|拉开车门|"
            r"静静地听着|语气低沉|低头看着|脸色沉重|看着眼前|转头看向|故意大声说话|"
            r"翻看|递过|收到一封|寄来|查证件|签名)",
            compact,
        ):
            if not re.search(r"(我|你|他|她|为什么|怎么|不要|别|等一下|喂|谢谢|不准|马上|告诉|给我)", compact):
                return True
        if len(re.findall(r"[\u4e00-\u9fff]", compact)) <= 5:
            if re.search(r"(护送|挽着|来到|走进|接过|表情|眼神|语气|声|音)", compact):
                return True
        if re.search(r"【[^】]*(?:声|音|脚步|音乐|枪|门|轮|环境|背景|怠速|电梯|铃)[^】]*】", compact):
            without_brackets = re.sub(r"【[^】]*】", "", compact)
            if without_brackets in {"环境低语", "低语", "环境声", "环境音", "背景音", "背景音乐"}:
                return True
            if len(re.findall(r"[\u4e00-\u9fff]", without_brackets)) < 2:
                return True
        if re.search(r"[A-Za-z]{4,}", compact) and len(re.findall(r"[\u4e00-\u9fff]", compact)) < 2:
            return True
        if re.search(r"[。！？!?][\u4e00-\u9fffA-Za-z0-9·・]{2,10}[:：]", compact):
            return True
        if re.search(r"[。！？!?][^。！？!?]{0,14}(?:大哥|老板|警官|阿sir|阿Sir)[，,].{0,18}(?:给.*机会|救|求你|放过|别)", compact):
            return True
        if re.search(r"(?:家法伺候|放下武器|够了)[。！？!?].{0,18}(?:给.*机会|我不管|杀一个算一个)", compact):
            return True
        return False

    def normalize_video_copywriting_evidence_dialogue_text(self, text):
        text = str(text or "").strip()
        if not text:
            return ""
        performance_pattern = _dialogue_performance_pattern()
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text)
        text = re.sub(r"^\s*\[(?:声纹|speaker|spk)[^\]\n]{0,12}\]\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*\[(?:声纹|speaker|spk)[^\]\n]{0,12}\]\s*", " ", text, flags=re.IGNORECASE)
        text = re.sub(r"^\s*(?:字幕|声音|字幕/声音|台词|对白|音频提示|字幕提示)\s*[:：]\s*", "", text)
        text = re.sub(r"【[^】]*(?:声|音|脚步|音乐|枪|门|轮|环境|背景|怠速|电梯|铃)[^】]*】", "", text)
        text = text.strip(" \t\r\n\"'“”‘’")
        text = re.sub(
            rf"^\s*\[([^\]\n（）()：:，,。；;!?！？]{{1,30}})\]\s*[（(]\s*(?:{performance_pattern})\s*[）)]\s*[:：]?\s*",
            r"[\1]",
            text,
        )
        text = re.sub(rf"^\s*[（(]\s*(?:{performance_pattern})\s*[）)]\s*[:：]?\s*", "", text)
        text = re.sub(
            rf"^\s*(?:{performance_pattern})(?:地)?(?:说|问|喊|吼|叫|回答|回应|开口|哭|笑)?\s*[:：]\s*",
            "",
            text,
        )
        text = re.sub(r"^[：:]+", "", text).strip()
        text = re.sub(r"^[\-—–·•\s]+", "", text)
        text = re.sub(r"[\s　]+", " ", text).strip()
        text = self.normalize_video_copywriting_speaker_colon_dialogue(text)
        text = repair_video_copywriting_known_asr_ocr_dialogue_errors(text)
        return text

    def split_video_copywriting_evidence_dialogues(self, field):
        field = str(field or "").strip()
        if not field:
            return []
        field = repair_video_copywriting_known_asr_ocr_dialogue_errors(field)
        field = re.sub(r"^\s*(?:字幕|声音|字幕/声音)\s*[:：]\s*", "", field)
        field = re.sub(r"说话人/身份\s*[:：]\s*[^；;|，,。]+[；;]\s*", "", field)
        field = re.sub(r"(?:台词|对白)\s*[:：]\s*", "", field)
        bracket_role_line = bool(re.match(r"^\s*\[[^\]\n]{1,60}\]\s*[:：]?\s*.+", field))
        bracket_role_markers = list(re.finditer(r"\[[^\]\n]{1,60}\]\s*[:：]?", field))
        if bracket_role_line and len(bracket_role_markers) >= 2:
            candidates = []
            for index, match in enumerate(bracket_role_markers):
                end = bracket_role_markers[index + 1].start() if index + 1 < len(bracket_role_markers) else len(field)
                candidate = field[match.start():end].strip(" /；;，,。")
                if candidate:
                    candidates.append(candidate)
        elif bracket_role_line:
            candidates = [field]
        else:
            speaker_matches = [
                match
                for match in re.finditer(r"(?<![\w\u4e00-\u9fff])([^：:；;，,。|/\n]{1,18})\s*[:：]\s*[“\"'‘]?", field)
                if str(match.group(1) or "").strip()
            ]
        if not bracket_role_line and speaker_matches:
            candidates = []
            for index, match in enumerate(speaker_matches):
                end = speaker_matches[index + 1].start() if index + 1 < len(speaker_matches) else len(field)
                candidate = field[match.start():end].strip(" /；;，,。")
                if candidate:
                    candidates.append(candidate)
        elif not bracket_role_line:
            quoted = re.findall(r"[“\"']([^”\"']{1,80})[”\"']", field)
            if quoted:
                candidates = quoted
            else:
                candidates = re.split(r"\s*(?:/|；|;|\n|、{2,})\s*", field)
        result = []

        def dialogue_body_key(value):
            body = str(value or "").strip()
            if hasattr(self, "split_video_copywriting_inline_dialogue_role"):
                try:
                    _role, parsed_body = self.split_video_copywriting_inline_dialogue_role(body)
                    body = parsed_body or body
                except Exception:
                    body = re.sub(r"^\s*\[[^\]\n]{1,60}\]\s*", "", body)
            else:
                body = re.sub(r"^\s*\[[^\]\n]{1,60}\]\s*", "", body)
            if hasattr(self, "normalize_video_copywriting_dialogue_match_text"):
                try:
                    return self.normalize_video_copywriting_dialogue_match_text(body)
                except Exception:
                    pass
            return re.sub(r"[^\w\u4e00-\u9fff]", "", body).lower()

        def dialogue_role(value):
            match = re.match(r"^\s*\[([^\]\n]{1,60})\]\s*", str(value or ""))
            return match.group(1).strip() if match else ""

        def with_dialogue_role(value, role):
            value = str(value or "").strip()
            role = str(role or "").strip()
            if not value or not role or value.startswith("["):
                return value
            return f"[{role}]{value}"

        def append_dialogue(value):
            key = dialogue_body_key(value)
            if not value or not key:
                return False
            role = dialogue_role(value)
            for index, old in enumerate(list(result)):
                old_key = dialogue_body_key(old)
                if not old_key:
                    continue
                if key == old_key:
                    return False
                if len(key) >= 6 and len(old_key) >= 6 and (key in old_key or old_key in key):
                    if len(key) > len(old_key):
                        old_role = dialogue_role(old)
                        result[index] = with_dialogue_role(value, old_role) if old_role and not role else value
                    return False
            result.append(value)
            return True

        ignored = {
            "未识别", "无", "没有", "无字幕", "未读取到字幕证据", "未读取到音频对白证据",
            "环境音", "音效", "音乐", "枪声", "开门声", "脚步声", "背景音乐",
        }
        for item in candidates:
            item = self.normalize_video_copywriting_evidence_dialogue_text(item)
            if re.match(r"^\s*\[[^\]\n]{1,60}\]", item) and "/" in item:
                role_match = re.match(r"^\s*(\[[^\]\n]{1,60}\])\s*(.+)$", item)
                role_prefix = role_match.group(1) if role_match else ""
                body = role_match.group(2) if role_match else item
                sub_items = []
                for part_index, part in enumerate(re.split(r"\s*/\s*", body)):
                    part = str(part or "").strip()
                    if not part:
                        continue
                    if re.match(r"^\s*\[[^\]\n]{1,60}\]", part):
                        sub_items.append(part)
                    elif role_prefix and part_index == 0:
                        sub_items.append(f"{role_prefix}{part}")
                    else:
                        sub_items.append(part)
            else:
                sub_items = [item] if re.match(r"^\s*\[[^\]\n]{1,60}\]", item) else (re.split(r"\s*/\s*", item) if "/" in item else [item])
            for item in sub_items:
                item = self.normalize_video_copywriting_evidence_dialogue_text(item)
                if not item or item in ignored:
                    continue
                if self.is_video_copywriting_non_quotable_dialogue_text(item):
                    continue
                if len(self.normalize_video_copywriting_dialogue_match_text(item)) < 2:
                    continue
                if re.search(r"(?:原声中|提示声|背景音|环境音|音效|音乐|喘息声|哀求声|铃声)$", item):
                    continue
                append_dialogue(item)
        return result

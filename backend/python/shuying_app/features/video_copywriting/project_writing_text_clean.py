# -*- coding: utf-8 -*-
"""Video copywriting writing-shot cleanup and subject helpers."""

from __future__ import annotations

import re

class VideoCopywritingProjectWritingTextCleanMixin:
    def video_copywriting_writing_shot_topic_key(self, text):
        text = str(text or "").strip()
        if not text:
            return "general"
        topic_markers = (
            ("meeting", ("会议", "会谈", "开会", "讨论", "汇报", "谈判")),
            ("office_conflict", ("办公室", "办公区", "上司", "下属", "辞职", "质问")),
            ("press", ("记者", "采访", "发布会", "新闻", "媒体", "麦克风")),
            ("divorce", ("离婚", "分居", "抚养权", "夫妻", "婚姻")),
            ("tipoff", ("举报", "线报", "告密", "通风报信", "提供线索")),
            ("raid", ("突袭", "搜查", "查封", "围捕", "破门", "抓捕")),
            ("warehouse", ("仓库", "货仓", "库房", "货柜", "集装箱")),
            ("chase", ("追逐", "追车", "追赶", "逃跑", "逃离", "围追")),
        )
        best_topic = "general"
        best_score = 0
        for topic, markers in topic_markers:
            score = sum(1 for marker in markers if marker in text)
            if score > best_score:
                best_topic = topic
                best_score = score
        return best_topic

    def is_video_copywriting_low_value_writing_shot_text(self, text):
        text = str(text or "").strip()
        if not text:
            return True
        compact = re.sub(r"[\s，。！？、,.!?:：；;|/\\\"'“”‘’（）()【】\[\]-]+", "", text)
        if len(compact) <= 3:
            return True
        story_signals = (
            "说", "问", "回答", "告诉", "发现", "决定", "进入", "离开", "拿", "放",
            "追", "逃", "抓", "打", "杀", "救", "威胁", "交易", "调查", "确认",
            "因为", "所以", "但是", "却", "已经", "开始", "继续", "随后", "结果",
        )
        if any(mark in text for mark in story_signals):
            return False
        low_value_marks = (
            "空镜", "远景", "航拍", "外立面", "环境镜头", "固定镜头", "背景模糊",
            "纯黑背景", "黑色背景", "字幕滚动", "演职员字幕", "片尾字幕",
            "镜头转向", "镜头切到", "画面切至", "过场", "转场",
        )
        return any(mark in text for mark in low_value_marks)

    def strip_video_copywriting_writing_shot_technical_terms(self, text):
        text = self.strip_video_copywriting_story_beat_prefix(text)
        if not text:
            return ""
        replacements = (
            (r"室内卧室/客厅混合空间", "卧室里"),
            (r"会客厅/堂屋式空间", "帮会厅堂里"),
            (r"画面切到|镜头切到|视角切到|场景切到|切到|切至", "转到"),
            (r"中景/固定|近景/固定|全景/固定|中近景/固定|快速切换", ""),
            (r"人物位置未大变|画面短促|空间关系清晰", ""),
            (r"桌面与地毯边缘可见|地毯、木椅、茶几、装饰画构成", ""),
            (r"室内墙面与器械管线可见", ""),
            (r"背景灯光温暖|蓝灰色灯光", ""),
            (r"构成纵深|形成包围感", ""),
            (r"清晰可见", "清楚摆着"),
            (r"前景有人影遮挡", ""),
            (r"画面边缘仍带新闻感", "新闻画面里"),
        )
        for pattern, replacement in replacements:
            text = re.sub(pattern, replacement, text)
        text = re.sub(r"(?:画面|镜头|场景)\s*(?:继续|仍|开始)?", "", text)
        text = re.sub(r"\b转到\s*，", "", text)
        text = re.sub(r"，?\s*转到\s*，?", "，", text)
        text = re.sub(r"该段音频为背景噪声/误识别为口播，?", "", text)
        text = re.sub(r"音频为背景噪声/误识别为口播，?", "", text)
        text = re.sub(r"明显为后期混入/转场噪声，对剧情贡献低，?", "短暂过渡，承接上一段混乱", text)
        text = re.sub(r"后期混入/转场噪声，对剧情贡献低，?", "短暂过渡，承接上一段混乱", text)
        text = re.sub(r"(?:该段)?(?:声音|音频)模糊，?", "", text)
        text = re.sub(r"(?:无明确新动作|无明显新动作)，?", "", text)
        text = re.sub(r"(?:无明显原声对白|无明显对白)，?", "", text)
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r"[，,；;]{2,}", "，", text)
        return text.strip(" ，,；;。")


    def rewrite_video_copywriting_story_index_sentence(self, text, narrative="", voice=""):
        text = self.strip_video_copywriting_writing_shot_technical_terms(text)
        narrative = self.strip_video_copywriting_writing_shot_technical_terms(narrative)
        if not text:
            text = narrative
        if not text:
            return ""
        if narrative and self.video_copywriting_text_similarity(text, narrative) < 0.72 and narrative not in text:
            text = f"{text}，{narrative}"
        text = re.sub(r"男子或女子一方", "两人", text)
        text = re.sub(r"^(女子|男子|白西装男子|白衣男子|黑衣男子|黑衣男|警员)(?=(?:男子|女子|另一处|场内|切|室内|夜店|采访|新闻|讲台|车内|回到|追问|继续|电话|墓地|结婚|机场|视角|吸烟))", "", text)
        text = re.sub(r"^(男子|女子)(男子|女子)", r"\2", text)
        text = re.sub(r"^(警员)(夜店内持续搜查|夜街内停着)", r"\2", text)
        text = re.sub(r"黑衣男子被，?", "黑衣男子入镜，", text)
        text = re.sub(r"一类证件", "证件", text)
        text = re.sub(r"更像社团据点或客厅", "换到社团据点", text)
        text = re.sub(r"帮会场面", "帮会规矩场面", text)
        text = re.sub(r"正式进入讲述/汇报段落", "正式进入汇报段落", text)
        text = re.sub(r"关系切割", "双方关系被切断", text)
        text = re.sub(r"场景转场", "剧情转场", text)
        text = re.sub(r"引出权威人物“([^”]+)$", r"引出权威人物“\1”", text)
        text = re.sub(r"该段音频为背景噪声/误识别为口播，?", "", text)
        text = re.sub(r"从混乱现场，后续行动", "混乱现场之后的行动", text)
        text = re.sub(r"随后，", "随后转到", text)
        text = re.sub(r"接着又，", "接着又转到", text)
        text = re.sub(r"由屠宰场，", "由屠宰场转到", text)
        text = re.sub(r"对白对象", "对方", text)
        text = re.sub(r"吵闹对白", "吵闹声", text)
        text = re.sub(r"情义化对白", "情义化交谈", text)
        text = re.sub(r"诗句式对白", "誓言式表达", text)
        text = re.sub(r"转入人物对白", "转入人物交谈", text)
        text = re.sub(r"后续对白", "后续对话", text)
        text = re.sub(r"相关对白", "相关对话", text)
        text = re.sub(r"调侃对白", "调侃交谈", text)
        text = re.sub(r"通过对白", "通过对话", text)
        text = re.sub(r"字幕/ASR连续为“([^”]+)”", r"有人反复说“\1”", text, flags=re.IGNORECASE)
        text = re.sub(r"OCR提示“([^”]+)”", r"现场出现“\1”的提示", text, flags=re.IGNORECASE)
        text = re.sub(r"疏散引导台词", "疏散引导声", text)
        text = text.strip(" ，,；;。")
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r"[，,；;]{2,}", "，", text)
        return self.truncate_inline_text(text.strip(" ，,；;。"), 132)

    def get_video_copywriting_writing_shot_text_limit(self, text):
        text = str(text or "").strip()
        if not text:
            return 0
        if re.match(r"^\[[^\]]+\]", text):
            return 80
        topic = self.video_copywriting_writing_shot_topic_key(text)
        if topic in {"meeting", "office_conflict", "press", "divorce", "tipoff", "raid", "warehouse", "chase"}:
            return 46
        if any(mark in text for mark in ("因为", "所以", "却", "已经", "开始", "继续", "进入", "转入", "形成", "确认", "交代", "解释", "揭出", "锁定")):
            return 44
        if any(mark in text for mark in ("警方", "毒贩", "悬赏", "法治", "私刑", "家法", "求情")):
            return 42
        if self.is_video_copywriting_low_value_writing_shot_text(text):
            return 28
        return 36

    def is_video_copywriting_writing_shot_meta_clause(self, text):
        text = str(text or "").strip(" ，,；;。")
        if not text:
            return True
        meta_patterns = (
            r"^(?:为|给)(?:后续|下一场|下一步|接下来|切换|转场)",
            r"(?:为|给)(?:后续|下一场|下一步|接下来|切换|转场)(?:做)?(?:铺垫|承接|过渡|转场)$",
            r"^(?:准备|开始|继续)?(?:转入|进入|切入|过渡到|切换到).{0,18}(?:段落|环节|状态|视角|叙事|线索|社交|人物线|行动线|外部行动|环境|空间|阶段)$",
            r"(?:准备见关键人物|下一个人物线索|人物关系活跃化|保持在夫妻近景|轻松收尾|散场社交)$",
            r"^(?:准备|开始|继续)?(?:转入|进入|切入|过渡到|切换到).{0,12}(?:致谢|采访|散场|社交|行动|调查|追捕|追查)$",
            r"^(?:铺垫|交代|说明|解释|暗示|显示|建立|强调|引入|承接|串起|指向|维持).{0,24}(?:案件性质|死亡确认|致谢|转场|过渡|叙事|关系|线索|氛围|背景|信息|话题|状态|控制权)$",
            r"(?:强调|建立|维持|提示|指向|暗示|引入|承接|串起|完成|作为).{0,18}(?:转场|过渡|铺垫|叙事|关系|线索|控制权|背景|信息)$",
            r"(?:通向|推进到|扩展到|放大).{0,18}(?:关系|行动|社会议题|城市空间|商业地位)$",
            r"(?:与前一保持连贯|维持突袭后的混乱状态|从正式讲座过渡到散场社交|从.*过渡到.*|作为.*过渡段|过渡段)$",
        )
        return any(re.search(pattern, text) for pattern in meta_patterns)

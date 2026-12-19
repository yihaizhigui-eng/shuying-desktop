# -*- coding: utf-8 -*-
"""Video copywriting dialogue role and repetition checks."""

from __future__ import annotations

import re

from shuying_app.features.video_copywriting import text_rules_dialogue_config as _config
from shuying_app.features.video_copywriting.dialogue_role_filters import (
    is_video_copywriting_functional_dialogue_role,
)
from shuying_app.features.video_copywriting.text_rules_dialogue_config import configure_text_rules_dialogue_dependencies


def __getattr__(name):
    if name.startswith("VIDEO_COPYWRITING_ORIGINAL_DIALOGUE_RATIO_"):
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingTextRulesDialogueMixin:
    def is_video_copywriting_invalid_dialogue_role(self, role):
        role = self.strip_dialogue_marker_word(str(role or ""))
        compact = re.sub(r"\s+", "", role.strip("[]【】()（）:：；;，,。.!！?？\"'“”‘’"))
        if not compact:
            return True
        if is_video_copywriting_functional_dialogue_role(compact):
            return True
        if len(compact) > 12:
            return True
        bad_role_markers = (
            "\u753b\u9762", "\u955c\u5934", "\u4eba\u7269", "\u573a\u666f", "\u5173\u7cfb", "\u8868\u60c5", "\u52a8\u4f5c",
            "\u672a\u89c1", "\u672a\u80fd", "\u672a\u8bc6\u522b", "\u65e0\u6cd5\u660e\u786e", "\u7ee7\u7eed", "\u6c14\u6c1b",
            "\u8bed\u6c14", "\u72b6\u6001", "\u5bf9\u5cd9", "\u53cd\u5e94", "\u5185\u5bb9", "\u5267\u60c5\u6876", "\u672b\u5c3e",
            "视线", "说话者", "方向", "正在", "准备", "推进", "听完", "转换", "可能", "疑似", "一方", "背景",
            "解说", "旁白", "画外", "画外音", "旁白解说", "解说员", "主播", "博主", "口播", "龟龟",
            "作说法", "安排", "集中", "对准", "人物开始", "毒品接货",
            "讥讽", "嘲讽", "冷笑", "旁观", "状态", "特写", "命令", "大声", "低信息", "过场",
            "场子", "酒局", "饭局", "宴席", "餐桌", "现场", "旁边", "桌边", "门口",
            "记者", "主持", "校长", "父亲", "母亲", "老婆", "丈夫", "妻子",
            "手中", "手里的", "持枪", "举枪", "坦白", "焦急", "喊话", "开车", "看着", "盯着",
            "微笑", "笑着", "询问", "追问", "回答", "回应", "说着",
            "跪", "跪在", "坐在", "站在", "躺在", "倒在", "蹲在", "扶着", "拉着", "拿着",
            "冲进", "冲向", "走到", "走进", "靠近", "被按住", "被带走", "地上", "桌边", "车里",
        )
        if any(marker in compact for marker in bad_role_markers):
            return True
        if len(compact) >= 3 and re.search(r"(?:微笑|笑着|哭|喊|问|询|回答|回应|说着|低声|大声)", compact):
            return True
        if compact.startswith(("警察", "警员", "警官", "记者", "主持", "校长")):
            return True
        if re.search(r"(?:在会议室|满不在乎|推开|喊话|大声|小声|低声|持枪|举枪|开车)", compact):
            return True
        if re.search(
            r"(?:男子|男人|男性|女子|女人|女性|男孩|女孩|少女|老人|老者|长者|宾客|同伴|手下|小弟|路人|司机|记者|主持|工作人员|职员)$",
            compact,
        ):
            return True
        if re.search(
            r"(?:身穿|穿着|戴眼镜|法官袍|病号服|灰发男人|米色西装男性|灰衬衫男性|深色西装男性|浅色衬衫男性|红色法官袍男性)",
            compact,
        ):
            return True
        if re.search(
            r"(?:男人|男子|女人|女子|男性|女性|男孩|女孩|老人|老者).{1,10}"
            r"(?:跪|坐|站|躺|倒|蹲|走|冲|拿|拉|扶|举|看|盯|喊|哭|笑|穿|戴|被|地上|桌边|车里|面前)",
            compact,
        ):
            return True
        if len(compact) >= 4 and re.search(r"(?:你|我|他|她|什么|怎么|为什么|以后|不要|别说|留下来|答应|真的|马上|干嘛|可以)", compact):
            return True
        invalid_roles = {
            "未确认",
            "无法确认",
            "不确定",
            "未知",
            "不明",
            "未知角色",
            "不明角色",
            "未知人物",
            "不明人物",
            "未知说话人",
            "不明说话人",
            "原声",
            "电影原声",
            "原声对白",
            "手机",
            "电话",
            "无线电",
            "广播",
            "播报",
            "新闻",
            "电视",
            "总台",
            "画外音",
            "画外旁白",
            "旁白解说",
            "解说",
            "解说员",
            "博主",
            "主播",
            "口播",
            "龟龟",
            "述影",
            "电影解说",
            "解说博主",
            "人声",
            "对白",
            "台词",
            "角色",
            "角色名",
            "人物",
            "人物名",
            "某人",
            "路人",
            "路人甲",
            "路人乙",
            "主角",
            "男主",
            "男主角",
            "女主",
            "女主角",
            "女友",
            "男友",
            "妻子",
            "丈夫",
            "手下",
            "小弟",
            "毒贩",
            "男人",
            "女人",
            "男性",
            "女性",
            "西装男性",
            "棕发女性",
            "灰开衫女性",
            "灰色开衫女性",
            "灰针织开衫女性",
            "军绿色夹克男性",
            "军绿色夹克男子",
            "黑发女孩",
            "白色连帽衫女孩",
            "少女",
            "低声喘",
            "女主持",
            "男子",
            "女子",
            "男的",
            "女的",
            "男生",
            "女生",
            "\u5bf9\u65b9",
            "\u5bf9\u65b9\u56de\u5e94",
            "\u88ab\u95ee\u8005",
            "\u8ffd\u95ee\u8005",
            "\u53d1\u8a00\u8005",
            "\u8d28\u7591\u8005",
            "\u8d28\u95ee\u8005",
            "\u77e5\u60c5\u4eba",
            "\u9012\u4fe1\u8005",
            "\u6536\u4fe1\u8005",
            "\u65c1\u8fb9\u4eba",
            "\u6765\u8bbf\u5ba2",
            "汇报者",
            "求助者",
            "质问",
            "质问者",
            "提问者",
            "回应者",
            "哽咽",
            "哭腔",
            "带哭腔",
            "旁白",
            "电话声音",
            "信件内容",
            "写信的病弱女性画外音",
            "病弱女性画外音",
            "读信女子",
            "警察",
            "警员",
            "男警",
            "女警",
            "便衣警察",
            "交警",
            "黑衣男子",
            "黑衣男人",
            "黑外套男子",
            "年轻男子",
            "白衣男子",
            "上级",
            "旧兄弟",
            "年轻女性",
            "年轻人",
            "受访男子",
            "现场男子",
            "现场女子",
            "争执男子",
            "受罚男子",
            "西装中年",
            "长辈",
            "老人",
            "老者",
            "长者",
            "宾客",
            "旁边宾客",
            "同伴",
            "女职员",
        }
        if compact in invalid_roles:
            return True
        if compact.startswith(("未确认", "无法确认", "不确定", "未知", "不明")):
            return True
        if compact.startswith("配角") and len(compact) <= 5:
            return True
        if compact.startswith("角色") and len(compact) <= 5:
            return True
        if re.fullmatch(r"(?:男|女)?(?:路人|群众|人物|角色)\d*", compact):
            return True
        return False

    def has_video_copywriting_generic_dialogue_roles(self, text):
        for raw_line in str(text or "").splitlines():
            line = str(raw_line or "").strip()
            if not self.is_video_copywriting_dialogue_line(line):
                continue
            role = self.strip_dialogue_marker_word(line[1:line.find("]")].strip() if "]" in line else "")
            if self.is_video_copywriting_invalid_dialogue_role(role):
                return True
        return False


    def normalize_video_copywriting_dialogue_overlap_text(self, text):
        text = re.sub(r"\[[^\]]+\]", "", str(text or ""))
        text = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
        stopwords = {
            "这个", "那个", "他们", "我们", "你们", "自己", "一下", "开始", "立刻", "马上",
            "看着", "说道", "一句", "这里", "已经", "还是", "没有", "不是", "就是",
        }
        for word in stopwords:
            text = text.replace(word, "")
        return text


    def video_copywriting_dialogue_block_has_internal_jump(self, block_lines):
        lines = [str(line or "").strip() for line in block_lines or [] if str(line or "").strip()]
        if len(lines) < 3:
            return False
        normalized = [self.normalize_video_copywriting_dialogue_overlap_text(line) for line in lines]
        investigation_markers = ("查一下", "查下", "在哪", "带人", "通知", "安排", "找人", "抓人", "动手")
        relation_markers = ("叔叔", "养大", "忤逆", "不会忤逆", "夫妻", "我会跟他说", "真的会", "兄弟")
        for index in range(1, len(normalized)):
            previous_context = "".join(normalized[max(0, index - 3) : index])
            current = normalized[index]
            if any(marker in current for marker in investigation_markers) and any(marker in previous_context for marker in relation_markers):
                return True
        return False


    def infer_video_copywriting_stable_identity_from_context(self, context_text):
        context = re.sub(r"\s+", "", str(context_text or ""))
        if not context:
            return ""
        identity_patterns = (
            r"(棕发女性|灰开衫女性|灰色开衫女性|灰针织开衫女性|军绿色夹克男性|军绿色夹克男子|白色连帽衫女孩|黑发女孩|少女|灰色牛仔夹克女性|黑色皮衣男性|白色西装男性|黑色花衬衫男性|深绿色西装年长男性|皮夹克男子|白西装男子|白衣男子|白外套男子|西装男性|西装男子|黑衣男人|黑衣男子|黑外套男子|灰外套男子|灰夹克男子|戴帽男子|持刀女子|持刀男人|年轻女子|年轻男子|女警|男警|便衣警察|警察|记者|医生|司机|手下|广播|电视|手机)",
            r"一名(棕发女性|灰开衫女性|灰色开衫女性|灰针织开衫女性|军绿色夹克男性|军绿色夹克男子|白色连帽衫女孩|黑发女孩|少女|灰色牛仔夹克女性|黑色皮衣男性|白色西装男性|黑色花衬衫男性|白西装男子|白衣男子|西装男性|西装男子|黑衣男人|黑衣男子|灰外套男子|灰夹克男子|戴帽男子|持刀女子|女警|男警|便衣警察|警察|记者|医生|司机|手下)",
            r"这个(棕发女性|灰开衫女性|灰色开衫女性|灰针织开衫女性|军绿色夹克男性|军绿色夹克男子|白色连帽衫女孩|黑发女孩|少女|灰色牛仔夹克女性|黑色皮衣男性|白色西装男性|黑色花衬衫男性|白西装男子|白衣男子|西装男性|西装男子|黑衣男人|黑衣男子|灰外套男子|灰夹克男子|戴帽男子|持刀女子|女警|男警|便衣警察|警察|记者|医生|司机|手下)",
        )
        for pattern in identity_patterns:
            match = re.search(pattern, context)
            if not match:
                continue
            identity = self.clean_video_copywriting_speaker_hint(match.group(1))
            identity = self.normalize_video_copywriting_role_alias(identity, context)
            if identity and not self.is_video_copywriting_invalid_dialogue_role(identity):
                return identity
        if re.search(r"(无线电|广播|播报|喇叭)", context):
            return "广播"
        return ""

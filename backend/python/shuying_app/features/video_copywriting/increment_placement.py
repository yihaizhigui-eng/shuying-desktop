# -*- coding: utf-8 -*-
"""Natural increment placement evidence for video-copywriting generation."""

from __future__ import annotations

import re

class VideoCopywritingIncrementPlacementMixin:
    def is_video_copywriting_dialogue_evidence_text(self, text):
        return bool(re.search(r"(?:可用原声|可插原声|对白|台词|\[[^\]\n]{1,12}\])", str(text or "")))

    def normalize_video_copywriting_increment_piece(self, text, limit=120):
        text = re.sub(r"\s+", " ", str(text or "")).strip(" ；;，,。")
        text = re.sub(r"^\d{1,3}\.\s*", "", text)
        text = re.sub(r"^\[[^\]]+\]\s*", "", text)
        text = re.sub(
            r"(?:剧情锚点|内部写作方向|安全区|写法|画面锚点|剪辑参考|讲法|可用原声|可插原声|解说重点|场面锚点)\s*[=：:]\s*",
            "",
            text,
        )
        if not text:
            return ""
        if len(text) > int(limit or 120):
            return text[: int(limit or 120) - 1].rstrip(" ；;，,") + "…"
        return text

    def extract_video_copywriting_increment_units(self, evidence_text, max_units=120):
        text = str(evidence_text or "").strip()
        if not text:
            return []
        units = []
        for raw in text.splitlines():
            line = re.sub(r"\s+", " ", str(raw or "")).strip()
            if not line:
                continue
            match = re.match(r"^(?P<idx>\d{1,3})\.\s*\[(?P<time>[^\]]+)\]\s*(?P<body>.+)$", line)
            if not match:
                match = re.match(r"^\[(?P<time>\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?\s*(?:->|-)[^\]]+)\]\s*(?P<body>.+)$", line)
            if not match:
                continue
            body = match.group("body")
            body_main = re.split(
                r"(?:讲法|可用原声|可插原声|画面锚点|剪辑锚点|剪辑参考|文字锚点|节奏)\s*[：:=]",
                body,
                maxsplit=1,
            )[0]
            parts = [part.strip() for part in re.split(r"[；;。]\s*", body) if part.strip()]
            focus = body_main.strip() or (parts[0] if parts else body)
            detail = ""
            dialogue = ""
            for part in parts[1:]:
                if part.startswith(("解说重点=", "场面锚点=", "同段细节顺序=", "画面锚点：", "剪辑参考：", "讲法：")) and not detail:
                    detail = re.split(r"[=：:]", part, maxsplit=1)[-1].strip()
                if part.startswith(("可用原声段=", "可用原声：", "可插原声=", "对白=", "台词=")):
                    dialogue = re.split(r"[=：:]", part, maxsplit=1)[-1].strip()
            units.append(
                {
                    "time": match.group("time"),
                    "text": self.normalize_video_copywriting_increment_piece(focus, 96),
                    "detail": self.normalize_video_copywriting_increment_piece(detail, 130),
                    "has_dialogue": bool(dialogue or self.is_video_copywriting_dialogue_evidence_text(body)),
                    "dialogue": self.normalize_video_copywriting_increment_piece(dialogue, 130),
                }
            )
            if len(units) >= int(max_units or 120):
                break
        return units

    def classify_video_copywriting_increment_fit(self, previous, current, next_unit=None):
        text = " ".join(
            str(item.get(key) or "")
            for item in (previous or {}, current or {}, next_unit or {})
            for key in ("text", "detail", "dialogue")
        )
        compact = re.sub(r"\s+", "", text)
        if re.search(r"(追车|打斗|爆炸|逃跑|冲进|交火|追逐|抓捕|危险|失控)", compact):
            return "证据触发的风险推理", "从动作后果判断局势怎样升级；需要时可与前后场景共同建立风险链，不规定句数"
        if re.search(r"(质问|求情|摊牌|谈判|合作|命令|威胁|争吵|审讯|对峙|拒绝|反驳)", compact):
            return "证据触发的对白推理", "连续对白块内部不插分析；块结束后可直接解读潜台词、反应、立场和关系变化"
        if re.search(r"(发现|知道|明白|意识到|看见|听到|收到|电话|证据|线索|资料|文件|真相)", compact):
            return "因果解释/人物动机", "把发现转成下一步行动原因，回答为什么人物会这么选"
        if re.search(r"(儿子|女儿|妻子|丈夫|父亲|母亲|兄弟|姐妹|婚姻|离婚|葬礼|绝望|崩溃)", compact):
            return "情绪压力/选择代价", "先接住人物情绪，再点出这份情绪会把他推向什么选择"
        if re.search(r"(公开|新闻|记者|警方|资料|黑客|交易|账户|市场|生意|公司)", compact):
            return "局势变化/利害关系", "解释这件事会让局面怎么变，不要复述事件本身"
        return "开放式证据推理", "由当前证据缺口和观看收益决定是否解释，可局部成立、跨场归纳或不写"

    def build_video_copywriting_increment_placement_track(self, evidence_text, max_items=80):
        del evidence_text, max_items
        return ""


    def log_video_copywriting_increment_placement_warnings(self, text, max_warnings=8):
        lines = [str(line or "").strip() for line in str(text or "").splitlines() if str(line or "").strip()]
        warnings = []
        increment_pattern = re.compile(r"^\s*\[增量(?:[：:][^\]]*)?\]|增量[:：]|(?:从|就).*?(?:镜头语言|导演|伏笔|主题).*?(?:来看|分析)")
        causal_pattern = re.compile(r"(因为|所以|导致|这让|这才|问题是|不是.*而是|不仅.*更是|意味着|说白了|换句话说|背后|潜台词|代价|风险)")
        for index, line in enumerate(lines):
            if not increment_pattern.search(line):
                continue
            prev_line = lines[index - 1] if index > 0 else ""
            next_line = lines[index + 1] if index + 1 < len(lines) else ""
            prev_dialogue = bool(re.match(r"^\[[^\]]+\].+", prev_line))
            next_dialogue = bool(re.match(r"^\[[^\]]+\].+", next_line))
            if prev_dialogue or next_dialogue:
                warnings.append(f"第 {index + 1} 行附近：增量紧贴对白，生成阶段应避开对白安全区。")
            if not causal_pattern.search(line):
                warnings.append(f"第 {index + 1} 行附近：增量缺少明显因果、动机或风险解释。")
            if len(warnings) >= int(max_warnings or 8):
                break
        if warnings:
            try:
                self.append_backend_log("增量落点本地检测提示：" + "；".join(warnings), level="WARN")
            except Exception:
                pass
        return warnings

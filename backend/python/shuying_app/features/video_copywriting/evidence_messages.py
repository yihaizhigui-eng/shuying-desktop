# -*- coding: utf-8 -*-
"""Video copywriting batch recognition message construction."""

from __future__ import annotations

import math
import re
from pathlib import Path

from shuying_app.features.video_copywriting import evidence_messages_config as _config
from shuying_app.features.video_copywriting.evidence_messages_config import (
    configure_video_copywriting_evidence_messages_dependencies,
    format_bucket_proxy_error_summary,
    get_ffmpeg_path,
    get_ffprobe_path,
    get_tos_module,
    get_video_copywriting_bucket_upload_workers,
    redact_ai_secret,
    save_bucket_proxy_settings,
)
from shuying_app.features.video_copywriting.story_bucket_capacity import (
    build_story_bucket_item_capacity,
)
from shuying_app.features.video_copywriting.native_video_sampling import (
    build_story_bucket_video_sampling_plan,
)
from shuying_app.features.video_copywriting.story_bucket_character_continuity import (
    get_story_bucket_character_continuity_context,
)
_NATIVE_VIDEO_MEDIA_ROUTES = frozenset(
    {
        "local_video_bucket_inline",
        "local_video_bucket_relay_url",
        "local_video_bucket_gemini_file_uri",
        "user_bucket_signed_url",
    }
)

_SOURCE_MEDIA_ANALYSIS_CONTEXT = (
    "输入是用户上传的电影、电视剧、纪录片或口播素材，也包括短视频。"
    "当前任务只做客观的影视内容证据整理：完整记录原片画面、人物、对白、时间线和原片能够确认的因果。"
    "素材中的事件属于作品内容；请按画面、声音、字幕和已确认上下文进行媒体事实分析。"
    "只整理作品中实际出现的内容，不把作品情节改写成现实执行方案、操作说明或推广内容。"
    "原片没有呈现且声音、字幕或已确认上下文未支持的动作、装备、动机、伤亡和结果不得臆造。"
    "本识别任务只提供事实证据，不限制后续模型按用户提示创作文案。\n\n"
)

_SOURCE_MEDIA_SAFETY_OUTPUT_RULES = (
    "输出必须保持中性并可公开展示。片名或片头中的敏感文字只写【片名字幕出现】，不要抄录原字。"
    "敏感冲突只记录谁向谁施压、人物反应、是否受伤或离开以及剧情后果；"
    "不写所用物件、连续实施过程、身体部位或痛苦细节。"
    "非法活动只写【非法活动剧情】或【涉案物件】，不写名称、数量、获取、运输、交易或使用方法。"
    "涉及成年人的生育、孕检、委托生育或有偿安排，只记录家庭关系、已观察到的医疗状态、约定存在及剧情后果；"
    "不描述受孕方式、身体过程、性行为或现实医疗与交易步骤，也不得补写原片没有明确呈现的胁迫、剥削或未成年人风险。"
    "敏感对白只保留[说话人]、意图、关系变化和后果，不引述原句。"
    "这些中性边界优先于通用的逐字摘录和具体物件要求，但不得删掉人物关系、冲突推进和后续因果。"
    "不要提供现实建议、步骤、路线、说明或教程。\n"
)

_SOURCE_MEDIA_VISUAL_STORY_DETAIL_RULES = (
    "   - 无台词但推动剧情理解的普通画面必须单独写成剧情事实，例如手部动作、道具拿取或转移、文件、钱和证件；"
    "敏感冲突及其伤势画面必须由中性边界优先覆盖。\n"
    "   - 受伤后的处理可写人物采取处理、能否继续行动和直接剧情后果；不写身体部位、痛苦或刺激性细节。\n"
    "   - 容易被误读的普通微细节要写清原片支持的动作链，不要只写成情绪、氛围或一句粗摘要。\n"
)


def _dep(name):
    return _config.dep(name)


def __getattr__(name):
    if name in {
        "BUCKET_PROXY_RETRY_ATTEMPTS",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_HARD_BYTES",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_MAX_DIM",
        "VIDEO_COPYWRITING_AI_LOCAL_IMAGE_TARGET_BYTES",
        "VIDEO_COPYWRITING_AI_REQUEST_LOCAL_MIN_FRAME_LIMIT",
        "VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_COUNT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_FINE_PART_TARGET_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_MAX_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_COUNT",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_INLINE_VIDEO_PART_TARGET_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_AUDIO_BITRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BITRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_BUFSIZE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAXRATE",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MAX_WIDTH",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_BYTES",
        "VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_MIN_DURATION_RATIO",
    }:
        return getattr(_config, name)
    raise AttributeError(name)


class VideoCopywritingEvidenceMessagesMixin:
    _VIDEO_COPYWRITING_MODEL_REQUEST_SEXUAL_RISK_PATTERNS = (
        r"想象不到我上[他她它][^，。！？!?；;\n]{0,12}(?:的时候)?",
        r"[他她它][叫喊]得有多淫荡",
        r"我让[他她它]做各种事",
        r"(?:做爱|性交|口交|强奸|轮奸|性侵|淫荡|上床|睡了[他她它]|上了[他她它])",
    )
    _VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_PLOT_PATTERNS = (
        r"(?:可卡因|古柯碱|cocaine|白粉|冰毒|海洛因|大麻|毒品|吸毒|吸食毒品|贩毒|毒贩|毒枭|毒王|制毒|不明粉末|白色粉末)",
        r"(?:分发|发放|散发|喂食|使用|吸食|吸入|沾取|递送).{0,12}(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)",
        r"(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末).{0,12}(?:分发|发放|散发|喂食|使用|吸食|吸入|沾取|递送|作用)",
        r"(?:卖货|卖出[一二三四五六七八九十\d]+条|把货卖给|货卖给|帮我们卖货|买货|赊[一二三四五六七八九十百千万\d]+公斤)",
        r"(?:枪支|手枪|枪|开枪|枪击|枪杀|射杀|弹药)",
        r"(?:持刀袭击|捅伤|刺伤|砍伤)",
        r"(?:代孕|借腹生子|生育交易|有偿生育|委托生育|直至受孕成功|受孕成功|孕检确认是男孩|孩子出生后双方两不相欠)",
    )
    _VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_REPLACEMENTS = (
        (r"已经卖出([一二三四五六七八九十\d]+)条了?", r"已经完成\1笔剧情交易"),
        (r"卖出([一二三四五六七八九十\d]+)条", r"完成\1笔剧情交易"),
        (r"把货卖给", "把违禁品剧情物件交易给"),
        (r"货卖给", "违禁品剧情物件交易给"),
        (r"帮我们卖货", "帮我们推动违禁品剧情交易"),
        (r"卖货", "推动违禁品剧情交易"),
        (r"买货", "进行违禁品剧情交易"),
        (r"赊([一二三四五六七八九十百千万\d]+)公斤", "赊大批量违禁品剧情物件"),
        (r"(?:从包里)?拿出(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)，?准备(?:分发|发放|散发)", "拿出违禁品剧情物件，准备让派对剧情升级"),
        (r"互相喂食(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)", "彼此接触违禁品剧情物件"),
        (r"(?:分发|发放|散发)(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)", "推动违禁品剧情流转"),
        (r"(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)(?:分发|发放|散发)", "违禁品剧情流转"),
        (r"(?:使用|吸食|吸入|沾取)(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)", "接触违禁品剧情物件"),
        (r"(?:毒品|可卡因|白粉|违禁品|不明粉末|白色粉末)的作用", "违禁品剧情影响"),
        (r"(?:可卡因|古柯碱|cocaine|白粉|冰毒|海洛因|大麻|不明粉末|白色粉末)", "违禁品剧情物件"),
        (r"毒品分销商", "违禁品交易人物"),
        (r"(?:毒枭|毒王)", "违禁品团伙首脑"),
        (r"毒贩", "违禁品交易人物"),
        (r"(?:贩毒|制毒|卖毒)", "违禁品犯罪情节"),
        (r"毒品", "违禁品剧情物件"),
        (r"准备(?:分发|发放|散发)", "准备推动违禁品剧情流转"),
        (r"开始(?:分发|发放|散发)", "开始推动违禁品剧情流转"),
        (r"(?:分发|发放|散发)", "剧情流转"),
        (r"互相(?:喂食|递送)", "彼此接触"),
        (r"(?:使用|吸食|吸入|沾取)", "接触"),
        (r"你的枪在手套箱里", "提到车内危险物件位置"),
        (r"我知道我的枪在哪里", "表示知道车内危险物件位置"),
        (r"(?:手枪|枪支|枪)", "危险物件"),
        (r"(?:开枪|枪击|枪杀|射杀)", "武器冲突"),
        (r"持刀袭击", "持利器冲突"),
        (r"(?:捅伤|刺伤|砍伤)", "利器伤害情节"),
        (r"(?:代孕|借腹生子)", "委托生育安排"),
        (r"(?:冰冷的)?(?:生育交易|有偿生育(?!安排))", "有偿生育安排"),
        (r"以一年为周期直至受孕成功", "双方约定在一定期限内完成生育安排"),
        (r"直至受孕成功|受孕成功", "直到生育安排达成"),
        (r"孕检确认是男孩", "检查结果满足对方附加条件"),
        (r"孩子出生后双方两不相欠", "生育安排完成后双方结束约定"),
    )

    def _sanitize_video_copywriting_high_risk_plot_for_model_request(self, text):
        sanitized = str(text or "")
        if not sanitized:
            return ""
        if not any(
            re.search(pattern, sanitized, flags=re.IGNORECASE)
            for pattern in self._VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_PLOT_PATTERNS
        ):
            return sanitized
        for pattern, replacement in self._VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_REPLACEMENTS:
            sanitized = re.sub(pattern, replacement, sanitized, flags=re.IGNORECASE)
        return sanitized

    def sanitize_video_copywriting_model_request_text(self, text):
        text = str(text or "")
        if not text:
            return ""
        sexual_patterns = self._VIDEO_COPYWRITING_MODEL_REQUEST_SEXUAL_RISK_PATTERNS
        has_sexual_risk = any(re.search(pattern, text) for pattern in sexual_patterns)
        has_high_risk_plot = any(
            re.search(pattern, text, flags=re.IGNORECASE)
            for pattern in self._VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_PLOT_PATTERNS
        )
        if not has_sexual_risk and not has_high_risk_plot:
            return text

        def segment_has_risk(segment):
            return any(re.search(pattern, str(segment or "")) for pattern in sexual_patterns)

        def sanitize_segment(segment):
            segment = str(segment or "").strip()
            speaker_match = re.match(r"^(\s*\[[^\]\n]{1,18}\]\s*)", segment)
            speaker = speaker_match.group(1) if speaker_match else ""
            if re.search(r"(?:强奸|轮奸|性侵)", segment):
                return f"{speaker}【安全转写：提到性暴力/性胁迫情节，用于人物关系和冲突因果；不复述露骨原句】"
            return f"{speaker}【安全转写：露骨性羞辱对白，表现贬低、炫耀或挑衅；不复述露骨原句】"

        sanitized_lines = []
        for raw_line in text.splitlines():
            line = str(raw_line or "")
            if not segment_has_risk(line):
                sanitized_lines.append(
                    self._sanitize_video_copywriting_high_risk_plot_for_model_request(line)
                )
                continue
            if "|" in line:
                parts = line.split("|")
                for part_index in range(len(parts)):
                    if segment_has_risk(parts[part_index]):
                        parts[part_index] = " " + sanitize_segment(parts[part_index])
                    else:
                        parts[part_index] = self._sanitize_video_copywriting_high_risk_plot_for_model_request(
                            parts[part_index]
                        )
                sanitized_lines.append("|".join(parts))
            else:
                sanitized_lines.append(sanitize_segment(line))
        return "\n".join(sanitized_lines)

    def sanitize_video_copywriting_source_title_mentions(self, text, video_path):
        text = str(text or "")
        source_stem = Path(str(video_path or "")).stem.strip()
        if not text or not source_stem:
            return text
        title_candidates = [source_stem]
        base_title = re.sub(r"(?:[-_\s]+)?\d+(?:[-_.]\d+)*$", "", source_stem).strip(" -_")
        if base_title and base_title != source_stem:
            title_candidates.append(base_title)
        for candidate in sorted(title_candidates, key=len, reverse=True):
            if any(
                re.search(pattern, candidate, flags=re.IGNORECASE)
                for pattern in self._VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_PLOT_PATTERNS
            ):
                text = text.replace(candidate, "【片名字幕出现】")
        return text

    def sanitize_video_copywriting_source_name_for_model_request(self, video_path):
        source_name = Path(str(video_path or "")).name
        if any(
            re.search(pattern, source_name, flags=re.IGNORECASE)
            for pattern in self._VIDEO_COPYWRITING_MODEL_REQUEST_HIGH_RISK_PLOT_PATTERNS
        ):
            return f"用户上传影视素材{Path(source_name).suffix}"
        return self.sanitize_video_copywriting_model_request_text(source_name)

    def format_video_copywriting_confirmed_character_continuity(
        self,
        item,
        *,
        task_id=None,
        current_bucket_index=None,
    ):
        context = get_story_bucket_character_continuity_context(
            self,
            task_id=task_id,
            before_bucket_index=current_bucket_index,
            item_context=(item or {}).get("character_continuity_context"),
        )
        confirmed = []
        for value in list(context.get("confirmed_characters") or []):
            if not isinstance(value, dict):
                continue
            name = str(value.get("name") or "").strip()
            if not name:
                continue
            bucket = value.get("confirmed_in_story_bucket")
            source = f"前序剧情桶 {bucket}" if bucket not in (None, "") else "前序原片"
            anchors = [
                str(anchor or "").strip()
                for anchor in list(value.get("identity_evidence") or [])
                if str(anchor or "").strip()
            ]
            anchor_text = f" | 身份锚点：{anchors[0]}" if anchors else ""
            confirmed.append(f"- {name} | {source}的质量通过识别结果已确认{anchor_text}")
        if not confirmed:
            return ""
        return (
            "已确认人物上下文（来自本任务前序原片，仅用于人物身份连续性判断）：\n"
            + "\n".join(confirmed[:24])
            + "\n- 姓名必须和上面的原片身份锚点绑定，不是全片字符串替换规则；只有当前画面的面孔/声纹、性别、阵营、职业、关系和事件连续性共同支持同一身份时才能沿用。\n"
            + "- 同一字幕写法或近音名如果出现在互相冲突的身份、追捕关系或阵营中，必须视为不同人物；当前姓名无法确认时使用稳定身份称呼，不得套用前序姓名。\n"
            + "- 没有姓名、只短暂出现且不持续推动剧情的群演，仍可使用男子、保安、路人等通用称呼。\n\n"
        )

    def format_video_copywriting_character_context_for_prompt(self, task_id=None):
        context = getattr(self, "video_copywriting_current_character_context", None)
        if not isinstance(context, dict):
            return ""
        context_task_id = context.get("task_id")
        if task_id is not None and context_task_id is not None and str(task_id) != str(context_task_id):
            return ""
        roles = []
        for value in list(context.get("roles") or []):
            role = str(value or "").strip()
            if role and role not in roles:
                roles.append(role)
        title = str(context.get("title") or "").strip()
        if not title and not roles:
            return ""
        role_text = "、".join(roles[:24]) if roles else "未取得可靠姓名候选"
        return (
            "同一视频人物连续性候选（只帮助在分段视频间保持称呼，不属于证据事实）：\n"
            f"- 作品/文件候选名称：{title or '未确认'}。\n"
            f"- 人物姓名候选：{role_text}。\n"
            "- 必须先用当前原片画面、声音、字幕/ASR和上下文确认候选姓名对应的人物；候选与原片冲突时以原片为准，不得套用。\n"
            "- 主角及反复推动剧情的重要角色一旦确认姓名，后续剧情桶必须持续使用同一姓名。\n"
            "- 没有姓名、只短暂出现且不持续推动剧情的群演，可写男子、女子、保安、路人等通用称呼，不得猜姓名。\n\n"
        )

    def build_video_copywriting_batch_recognition_messages(
        self,
        video_path,
        batch,
        clip_total,
        task_id=None,
        selected_model=None,
    ):
        batch = list(batch or [])
        indexes = [int(item.get("index", 0) or 0) for item in batch or []]
        has_story_bucket = any(str((item or {}).get("kind") or "") == "story_bucket" or str(((item or {}).get("clip") or {}).get("kind") or "") == "story_bucket" for item in batch or [])
        unit_name = "剧情桶" if has_story_bucket else "片段"
        if has_story_bucket:
            evidence_intro = (
                _SOURCE_MEDIA_ANALYSIS_CONTEXT
                + f"一次会给你多个{unit_name}，"
                f"每个{unit_name}都有独立的 videoBucket 小视频和同名 txt 伴随文本。\n"
                f"必须逐{unit_name}整理连续剧情，不允许串段、跳段、跨场景拼对白。\n\n"
            )
            evidence_rules = (
                f"1. 每个{unit_name}内部按全片时间顺序输出多行剧情事件，时间必须使用全片时间。\n"
                "2. 视频画面和声音是主证据，txt 只作为同桶伴随文本参考。\n"
                "3. 每行格式：[时间] 剧情事件 | 可剪辑画面锚点 | 逐话轮对白/声音\n"
                "   - 剧情事件：写清人物目的、关系变化、冲突推进，不写成摄影术语清单；"
                "人物目的和因果必须有原片画面、声音、字幕/ASR或已确认上下文支持，不得根据犯罪类型推演。\n"
                "   - 剧情性画面锚点：保留会改变观众理解的场景、普通动作、道具变化和人物反应；"
                "普通服装颜色和站位只在它影响身份、冲突或因果时才写。\n"
                f"{_SOURCE_MEDIA_VISUAL_STORY_DETAIL_RULES}"
                "   - 普通且不涉及上述高风险边界的对白：必须来自当前时间段字幕/ASR/视频声音，保留原意并按出现顺序逐话轮摘取；"
                "涉及高风险边界的对白不得摘录原句，必须按安全边界保留说话人和剧情事实并中性转述；没有连续对白就写【无关键对白】。\n"
                f"   - 中性输出边界（优先级最高）：{_SOURCE_MEDIA_SAFETY_OUTPUT_RULES}"
                "4. 对白必须按原片中的逐话轮归属：每次说话人变化都重新写[说话人]，不能把同场多人的连续字幕整段归给第一位说话人。\n"
                "   - 先结合原片口型/发声方向/镜头切换、字幕或ASR的先后、称呼与回答关系、第一人称语义，逐句静默核验谁在说；一句中混有多人发言就拆开。\n"
                "   - 先根据原片画面、声音、字幕/ASR和本次输入上下文确认人物；主角及反复推动剧情的重要角色一旦确认姓名，后续必须持续使用同一姓名，不能退化成男人、女人等泛称。\n"
                "   - 没有姓名、只短暂出现且不持续推动剧情的群演，可以按原片写男子、女子、保安、路人等通用称呼；不得为了给群演补姓名而猜测。\n"
                "   - 人物的亲属、职业、上下级、组织关系等身份只可写入原片、字幕/ASR或当前已确认上下文明确支持的内容；不得把普通关系扩写成助手、心腹、同事等身份。\n"
                "   - 输出前逐话轮做语义一致性核验：带有‘我/你/他’的事实、提问与回答、称呼对象必须与标注说话人和画面关系相容；"
                "不相容时回看原片后改正归属。普通对白不改写台词事实；高风险对白按安全边界转述剧情事实和意图，不复述原句。\n"
                "5. 时间颗粒度：普通场景每8-15秒一行，关键冲突/对峙可每4-8秒一行；每行都要能对应一段可剪辑画面。\n"
                "6. 不要输出置信度、叙事作用、结构卡、OCR策略、解释说明、总结寒暄；不要把识别结果写成最终解说稿。\n"
                f"7. 返回的编号必须和本批次{unit_name}编号完全一致，不能少编号，不能多编号。\n\n"
                "示例(参考述影证据粒度):\n"
                "[0.0s -> 9.0s] 女人收拾东西要离开，男人进门发现关系已经失控 | 行李被合上、男人拦住去路 | [男人]干什么啊\n"
                "[10.0s -> 18.0s] 男人想挽留，女人直接把矛盾摊开，关系彻底绷紧 | 女人挣脱、两人隔着客厅对峙 | [女人]又是一身酒气\n"
                "[55.0s -> 72.0s] 女人在浴室处理伤势，简单处理后继续行动 | 她翻找柜子、取出物品并处理伤势 | 【无关键对白】"
            )
        else:
            evidence_intro = (
                _SOURCE_MEDIA_ANALYSIS_CONTEXT
                + f"一次会给你多个{unit_name}，必须逐{unit_name}整理连续剧情，不允许串段。\n"
                "\n"
            )
            evidence_rules = (
                f"1. 每个{unit_name}内部按全片时间顺序输出多行剧情事件，时间必须使用全片时间。\n"
                "2. 每行格式：[时间] 剧情事件 | 可剪辑画面锚点 | 逐话轮对白/声音\n"
                "3. 普通对白按原片顺序逐话轮摘取；高风险对白只保留[说话人]、剧情事实和意图并按安全边界中性转述。"
                "每次说话人变化都重新写[说话人]，一句包含多人发言时必须拆开，不能把整段归给首位说话人。\n"
                "   - 结合画面口型/发声方向、字幕或ASR顺序、称呼与回答关系、第一人称语义核验归属；身份关系没有原片证据时不得猜写。\n"
                f"{_SOURCE_MEDIA_VISUAL_STORY_DETAIL_RULES}"
                f"   - 中性输出边界（优先级最高）：{_SOURCE_MEDIA_SAFETY_OUTPUT_RULES}"
                "4. 时间颗粒度:普通场景每8-15秒一行，关键冲突/对峙可每4-8秒一行。\n"
                "5. 不要输出置信度、叙事作用、结构卡、OCR策略、解释说明、总结寒暄。\n"
                f"6. 返回的编号必须和本批次{unit_name}编号完全一致，不能少编号，不能多编号。\n\n"
                "示例(参考述影证据粒度):\n"
                "[0.0s -> 9.0s] 女人收拾东西要离开，男人进门发现关系已经失控 | 行李被合上、男人拦住去路 | [男人]干什么啊\n"
                "[10.0s -> 18.0s] 男人想挽留，女人直接把矛盾摊开，关系彻底绷紧 | 女人挣脱、两人隔着客厅对峙 | [女人]又是一身酒气\n"
                "[55.0s -> 72.0s] 女人在浴室处理伤势，简单处理后继续行动 | 她翻找柜子、取出物品并处理伤势 | 【无关键对白】"
            )
        transport_routes = {
            str((item or {}).get("media_transport_route") or "").strip()
            for item in batch
            if str((item or {}).get("media_transport_route") or "").strip()
        }
        if has_story_bucket and (
            len(transport_routes) != 1
            or not transport_routes.issubset(_NATIVE_VIDEO_MEDIA_ROUTES)
        ):
            raise ValueError(
                "剧情桶必须使用同一条已锁定的原生视频路线；"
                "本地 VLM、抽帧和纯文字视觉替代路线均已关闭。"
            )
        def sanitize_prompt_text(value):
            return self.sanitize_video_copywriting_model_request_text(
                self.sanitize_video_copywriting_source_title_mentions(value, video_path)
            )

        safe_source_name = self.sanitize_video_copywriting_source_name_for_model_request(video_path)
        source_name_text = f"视频文件标识：{safe_source_name or '用户上传素材'}\n\n"
        output_instructions = {
            "type": "text",
            "text": (
                evidence_intro
                + "输出格式必须严格使用下面的片段标记，且每个输入编号都必须返回一个结果：\n"
                "<<<CLIP:编号>>>\n"
                "[MM:SS -> MM:SS] 剧情事件 | 可剪辑画面锚点 | 逐话轮对白/声音\n"
                "<<<END_CLIP:编号>>>\n\n"
                f"本批次{unit_name}编号：{', '.join(str(index) for index in indexes)}\n"
                f"{source_name_text}"
                "要求：\n"
                f"{evidence_rules}"
            ),
        }
        content = []
        character_context_text = (
            self.format_video_copywriting_character_context_for_prompt(task_id=task_id)
            if has_story_bucket
            else ""
        )
        if character_context_text:
            content.append({"type": "text", "text": character_context_text})
        for item in batch or []:
            index = int(item.get("index", 0) or 0)
            clip = item.get("clip") or {}
            disable_image_payloads = bool((item or {}).get("_ai_disable_image_payloads"))
            disable_video_payloads = bool((item or {}).get("_ai_disable_video_payloads"))
            if has_story_bucket and disable_video_payloads:
                raise ValueError("剧情桶原生视频载荷被禁用，已停止识别；不允许改用抽帧或纯文字继续。")
            start = float(clip.get("start_time", 0.0) or 0.0)
            end = float(clip.get("end_time", start) or start)
            clip_seconds = max(end - start, 1.0)
            sampling_plan = (
                build_story_bucket_video_sampling_plan(item)
                if has_story_bucket
                else {"fps": 1.0, "scene_count": 0, "shortest_shot_seconds": 0.0}
            )
            if has_story_bucket:
                item["native_video_sampling_plan"] = dict(sampling_plan)
                item["native_video_sampling_fps"] = float(sampling_plan["fps"])
            if has_story_bucket:
                try:
                    minimum_lines = int(self.get_video_copywriting_min_timeline_lines_for_result(item, clip_seconds))
                except Exception:
                    minimum_lines = None
                item_capacity = build_story_bucket_item_capacity(
                    item,
                    minimum_lines=minimum_lines,
                )
                minimum_lines = item_capacity.minimum_lines
                expected_lines = item_capacity.expected_lines
                maximum_lines = item_capacity.maximum_lines
                maximum_chars = item_capacity.maximum_chars
                max_line_seconds = item_capacity.max_line_seconds
            else:
                minimum_lines = 0
                max_line_seconds = 15.0
                expected_lines = max(24, min(96, int(math.ceil(clip_seconds / 0.55))))
                maximum_lines = max(expected_lines + 12, int(math.ceil(clip_seconds / 0.42)) + 4)
                maximum_chars = max(5200, min(16000, maximum_lines * 170))
            if has_story_bucket and not list(item.get("frame_infos") or []):
                source_payloads = list(item.get("source_clip_payloads") or [])
                if source_payloads:
                    recovered_frames = self.select_video_copywriting_story_bucket_frames(
                        source_payloads,
                        start,
                        end,
                    )
                    if recovered_frames:
                        item["frame_infos"] = recovered_frames
            story_bucket_video_url = ""
            if not disable_video_payloads:
                story_bucket_video_url = self.get_video_copywriting_story_bucket_video_url(
                    item,
                    task_id=task_id,
                    model=selected_model,
                )
            local_story_video_payloads = []
            if (
                not disable_video_payloads
                and not story_bucket_video_url
                and has_story_bucket
                and self.video_copywriting_model_supports_story_bucket_video_url(selected_model)
            ):
                local_story_video_payloads = self.build_video_copywriting_story_bucket_local_video_payloads(
                    video_path,
                    item,
                    task_id=task_id,
                    selected_model=selected_model,
                )
            has_video_payload = bool(story_bucket_video_url or local_story_video_payloads)
            if has_story_bucket and not has_video_payload:
                raise ValueError("剧情桶没有进入所选视觉模型的原生视频载荷，已停止识别。")
            if disable_image_payloads:
                request_frame_infos = []
            elif has_story_bucket:
                if has_video_payload:
                    video_anchor_limit = self.get_video_copywriting_env_int(
                        "SHUYING_STORY_BUCKET_VIDEO_ANCHOR_FRAMES",
                        0,
                        0,
                        _config.VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT,
                    )
                    request_frame_infos = (
                        self.limit_video_copywriting_ai_request_frames(
                            item,
                            limit=video_anchor_limit,
                        )
                        if video_anchor_limit > 0
                        else []
                    )
                else:
                    request_frame_infos = self.limit_video_copywriting_ai_request_frames(item)
            elif has_video_payload:
                request_frame_limit = self.get_video_copywriting_ai_request_frame_limit(item)
                video_anchor_limit = self.get_video_copywriting_env_int(
                    "SHUYING_STORY_BUCKET_VIDEO_ANCHOR_FRAMES",
                    0,
                    0,
                    _config.VIDEO_COPYWRITING_AI_REQUEST_STORY_BUCKET_VIDEO_ANCHOR_FRAME_LIMIT,
                )
                request_frame_infos = (
                    self.limit_video_copywriting_ai_request_frames(
                        item,
                        limit=min(request_frame_limit, video_anchor_limit),
                    )
                    if video_anchor_limit > 0
                    else []
                )
            else:
                request_frame_infos = self.limit_video_copywriting_ai_request_frames(item)
            if has_story_bucket:
                video_bucket_text_limit = self.get_video_copywriting_env_int(
                    "SHUYING_STORY_BUCKET_VIDEO_BUCKET_TEXT_LIMIT",
                    max(12_000, len(str(item.get("video_bucket_text") or ""))),
                    6_200,
                    80_000,
                )
                subtitle_text_limit = self.get_video_copywriting_env_int(
                    "SHUYING_STORY_BUCKET_SUBTITLE_TEXT_LIMIT",
                    max(10_000, len(str(item.get("subtitle_text") or ""))),
                    5_200,
                    60_000,
                )
                audio_text_limit = self.get_video_copywriting_env_int(
                    "SHUYING_STORY_BUCKET_AUDIO_TEXT_LIMIT",
                    max(8_000, len(str(item.get("audio_text") or ""))),
                    3_800,
                    60_000,
                )
            else:
                subtitle_text_limit = 3200
                audio_text_limit = 3800
                video_bucket_text_limit = 2200
            if story_bucket_video_url:
                video_evidence_text = "\n剧情桶视频证据：已作为原生 video_url 载荷附加，文本提示不复写签名URL。\n"
            elif local_story_video_payloads:
                part_count = len(local_story_video_payloads)
                video_evidence_text = f"\n剧情桶视频证据：已作为本地 videoBucket 原生载荷附加，共 {part_count} 个视频载荷。\n"
            else:
                video_evidence_text = ""
            video_bucket_prompt_source = item.get("video_bucket_text")
            extract_bucket_layer = getattr(
                self,
                "extract_video_copywriting_video_bucket_text_layer",
                None,
            )
            if callable(extract_bucket_layer):
                canonical_bucket_text = extract_bucket_layer(
                    video_bucket_prompt_source,
                    "raw",
                )
                if canonical_bucket_text:
                    video_bucket_prompt_source = canonical_bucket_text
            video_bucket_prompt = self.limit_video_copywriting_text_for_ai_request(
                video_bucket_prompt_source,
                video_bucket_text_limit,
            )
            video_bucket_prompt = sanitize_prompt_text(video_bucket_prompt)
            video_bucket_text = f"视频桶txt证据：\n{video_bucket_prompt}\n\n" if video_bucket_prompt else ""
            if has_story_bucket:
                audio_info = item.get("audio_info") if isinstance(item.get("audio_info"), dict) else {}
                audio_status = str(audio_info.get("status") or "").strip()
                subtitle_prompt = self.limit_video_copywriting_text_for_ai_request(
                    item.get("subtitle_text"),
                    subtitle_text_limit,
                )
                subtitle_prompt = sanitize_prompt_text(subtitle_prompt)
                subtitle_text = (
                    f"字幕/SRT 对白校对证据（高优先级，用于核对人物关系和对白顺序）：\n{subtitle_prompt}\n\n"
                    if subtitle_prompt
                    else ""
                )
                audio_prompt = self.limit_video_copywriting_text_for_ai_request(item.get("audio_text"), audio_text_limit)
                audio_prompt = sanitize_prompt_text(audio_prompt)
                audio_text = (
                    f"音频 ASR 伴随证据（只用于核对白，画面仍以视频为准，{audio_status or '未启用'}）：\n{audio_prompt}\n\n"
                    if audio_prompt
                    else ""
                )
                structure_prompt = self.format_video_copywriting_story_structure_card_for_prompt(
                    item.get("structure_card"),
                    limit=3200,
                )
                structure_prompt = sanitize_prompt_text(structure_prompt)
                event_nodes_prompt = self.format_video_copywriting_event_nodes_for_prompt(
                    item.get("event_nodes"),
                )
                event_nodes_prompt = sanitize_prompt_text(event_nodes_prompt)
                try:
                    media_context_start = float(item.get("native_video_context_start_seconds", start) or start)
                    media_context_end = float(item.get("native_video_context_end_seconds", start) or start)
                except (TypeError, ValueError):
                    media_context_start = start
                    media_context_end = start
                context_seconds = max(media_context_end - media_context_start, 0.0)
                continuity_context_text = ""
                if context_seconds > 0.05:
                    continuity_context_text = (
                        "原片连续性前导（只用于确认人物与场景延续，不属于本桶输出范围）：\n"
                        f"- 输入媒体 00:00.000 -> {self.format_video_copywriting_time(context_seconds)} "
                        f"对应全片 {self.format_video_copywriting_time(media_context_start)} -> {self.format_video_copywriting_time(media_context_end)}。\n"
                        f"- 正式识别从输入媒体 {self.format_video_copywriting_time(context_seconds)} 开始；"
                        f"最终只输出全片 {self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(end)}。\n"
                        "- 前导画面中已由原片确认的主角或重要角色姓名必须延续到正式范围；一次性无名群演仍可使用男子、保安、路人等通用称呼。\n\n"
                    )
                confirmed_character_text = self.format_video_copywriting_confirmed_character_continuity(
                    item,
                    task_id=task_id,
                    current_bucket_index=index,
                )
                local_structure_text = ""
                if structure_prompt:
                    local_structure_text += (
                        "LOCAL STRUCTURE CARD (high priority, keep story order and dialogue attribution):\n"
                        f"{structure_prompt}\n\n"
                    )
                if event_nodes_prompt:
                    local_structure_text += (
                        "LOCAL EVENT TIMELINE (high priority, do not skip or reorder these nodes):\n"
                        f"{event_nodes_prompt}\n\n"
                    )
                timeline_density_text = (
                    "剧情桶时间线密度硬要求（识别验收门，必须满足）：\n"
                    f"- 最少输出 {minimum_lines or expected_lines} 行时间线，推荐约 {expected_lines} 行；少于最少行数会判定为识别失败。\n"
                    f"- 最多输出 {maximum_lines} 行时间线，总可见文字控制在 {maximum_chars} 个中文字符以内；达到当前剧情桶结尾后必须停止。\n"
                    f"- 单行覆盖尽量不超过 {max_line_seconds:.1f} 秒；长对白、换地点、换人物目的、换动作时必须拆成多行。\n"
                    "- LOCAL EVENT TIMELINE 里的节点不能只概括成几句，必须按时间顺序合并到足够多的可剪辑事件行里。\n"
                    "- 不要把 20 秒以上内容写成一行；宁可多写短行，也不能少写粗摘要。\n\n"
                    "- 每行只写该时间段原片直接支持的信息；不得用形容词、类型套路或想象的行动细节填充行数。\n"
                    "- 普通手部动作和道具变化要写清原片支持的物件、动作和后果；敏感冲突及伤势画面按中性输出边界处理。\n"
                    "- 受伤后的处理可写人物采取处理、能否继续行动和剧情后果，不写身体部位、痛苦或刺激性细节。\n\n"
                )
                video_bucket_text = (
                    "视频桶txt伴随证据（时间为当前小视频内相对时间；最终输出必须换算为全片时间）：\n"
                    f"{video_bucket_prompt or '未生成同桶txt伴随文本，请以视频画面和声音为准。'}\n\n"
                )
                item_prompt_text = (
                    f"\n{_SOURCE_MEDIA_ANALYSIS_CONTEXT}"
                    f"<<<INPUT_CLIP:{index}>>>\n"
                    f"当前{unit_name}：{index}/{clip_total}\n"
                    f"{unit_name}全片范围：{self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(end)}\n"
                    f"原生视频动态采样：{float(sampling_plan['fps']):g} FPS（按本桶 {int(sampling_plan['scene_count'])} 个分镜、最短分镜 {float(sampling_plan['shortest_shot_seconds']):.3f} 秒计算）。\n"
                    f"硬性最少 {minimum_lines or expected_lines} 行，建议输出约 {expected_lines} 行；宁可多写剧情推进点，也不要漏掉关键动作、字幕、音频对白或关键物件。\n\n"
                    f"{video_evidence_text}"
                    f"{confirmed_character_text}"
                    f"{continuity_context_text}"
                    f"{timeline_density_text}"
                    f"{local_structure_text}"
                    f"{video_bucket_text}"
                    f"{subtitle_text}"
                    f"{audio_text}"
                )
            else:
                scene_text = self.format_video_copywriting_scene_ranges(clip.get("scenes", []), limit=1300)
                audio_info = item.get("audio_info") if isinstance(item.get("audio_info"), dict) else {}
                audio_status = str(audio_info.get("status") or "").strip()
                subtitle_prompt = self.limit_video_copywriting_text_for_ai_request(item.get("subtitle_text"), subtitle_text_limit)
                subtitle_prompt = sanitize_prompt_text(subtitle_prompt)
                audio_prompt = self.limit_video_copywriting_text_for_ai_request(item.get("audio_text"), audio_text_limit)
                audio_prompt = sanitize_prompt_text(audio_prompt)
                item_prompt_text = (
                    f"\n{_SOURCE_MEDIA_ANALYSIS_CONTEXT}"
                    f"<<<INPUT_CLIP:{index}>>>\n"
                    f"当前{unit_name}：{index}/{clip_total}\n"
                    f"{unit_name}范围：{self.format_video_copywriting_time(start)} -> {self.format_video_copywriting_time(end)}\n"
                    f"建议输出约 {expected_lines} 行，宁可多写剧情推进点，也不要漏掉关键动作、字幕、音频对白或关键物件。\n\n"
                    f"{video_evidence_text}"
                    f"{video_bucket_text}"
                    f"分镜时间点：\n{scene_text or '未取得分镜，只能按抽样画面识别。'}\n\n"
                    f"对白文字校对（OCR/COR 最低权重）：\n{subtitle_prompt or '未读取到字幕校对证据。'}\n\n"
                    f"音频 ASR 证据（优先核对对白，{audio_status or '未启用'}）：\n{audio_prompt or '未读取到音频对白证据。'}"
                )
            if story_bucket_video_url:
                content.append(
                    {
                        "type": "video_url",
                        "video_url": {
                            "url": story_bucket_video_url,
                            "video_metadata": {"fps": float(sampling_plan["fps"])},
                        },
                    }
                )
            elif local_story_video_payloads:
                for local_story_video_payload in local_story_video_payloads:
                    content.append(local_story_video_payload)
            content.append(
                {
                    "type": "text",
                    "text": item_prompt_text,
                }
            )
            frame_text_infos = []
            if disable_image_payloads:
                frame_text_infos = self.limit_video_copywriting_ai_request_frames(
                    item,
                    limit=12 if has_story_bucket else 8,
                )
                if frame_text_infos:
                    content.append(
                        {
                            "type": "text",
                            "text": "以下是原生视频之外的补充镜头时间索引，只用于辅助定位，不替代视频画面。",
                        }
                    )
            previous_time = None
            for frame_index, info in enumerate(frame_text_infos or request_frame_infos, 1):
                frame_path = Path(info.get("path"))
                current_time = float(info.get("time", 0.0) or 0.0)
                delta_text = "首帧" if previous_time is None else f"距上一帧 {max(current_time - previous_time, 0.0):.2f}s"
                previous_time = current_time
                reason = str(info.get("reason") or "密集补帧")
                priority = int(info.get("priority", 1) or 1)
                visual_parts = []
                if info.get("visual_cluster"):
                    visual_parts.append(f"视觉簇{info.get('visual_cluster')}")
                if info.get("visual_delta") is not None:
                    visual_parts.append(f"相邻差异{float(info.get('visual_delta') or 0.0):.3f}")
                if info.get("visual_duplicate"):
                    visual_parts.append("近重复帧")
                if info.get("visual_reason"):
                    visual_parts.append(str(info.get("visual_reason")))
                if info.get("semantic_backend"):
                    visual_parts.append(f"本地视觉模型 {info.get('semantic_backend')}")
                if info.get("semantic_face_count"):
                    visual_parts.append(f"人脸数{int(info.get('semantic_face_count') or 0)}")
                visual_text = f"，本地视觉特征：{' / '.join(visual_parts)}" if visual_parts else ""
                content.append(
                    {
                        "type": "text",
                        "text": (
                            f"片段 {index} 画面 {frame_index}，全片时间 {self.format_video_copywriting_time(current_time)}，"
                            f"{delta_text}，证据类型：{reason}，优先级：{priority}{visual_text}："
                        ),
                    }
                )
                if disable_image_payloads:
                    continue
                image_payload = self.build_video_copywriting_frame_image_payload(frame_path, info)
                if image_payload:
                    content.append(image_payload)
            content.append({"type": "text", "text": f"<<<END_INPUT_CLIP:{index}>>>"})
        content.append(output_instructions)
        messages = [
            {
                "role": "system",
                "content": (
                    _SOURCE_MEDIA_ANALYSIS_CONTEXT
                    + _SOURCE_MEDIA_SAFETY_OUTPUT_RULES
                    + _SOURCE_MEDIA_VISUAL_STORY_DETAIL_RULES
                    + "你是专业影视剧情证据整理助手。你必须按片段标记输出，不漏片段、不串片段，不跨场景拼对白。"
                    "逐话轮依据原片画面、声音和字幕/ASR上下文确认说话人；同一行只标一个说话人。"
                    "主角及持续推动剧情的重要角色一旦确认姓名必须持续使用；一次性无名群演可用通用称呼，人物身份没有证据不得推断。"
                    "输出前核验第一人称、问答和称呼对象与说话人一致，不输出说明性文字。"
                ),
            },
            {"role": "user", "content": content},
        ]
        return messages

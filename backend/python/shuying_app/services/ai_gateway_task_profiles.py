# -*- coding: utf-8 -*-
"""Task profiles for AI gateway scheduling.

The gateway owns transport and first-pass delivery boundaries only. Feature
modules keep customer-facing writing rules, dynamic budgets, and validation.
"""

from __future__ import annotations

from copy import deepcopy

from shuying_app.services.ai_models import is_gemini_model, is_gpt_model, is_openai_reasoning_model


AI_TASK_INTERNAL_KEYS = (
    "task_kind",
    "ai_task_kind",
    "_ai_task_kind",
    "task_profile",
    "_task_profile",
    "task_priority",
    "_task_priority",
)

AI_TASK_TIMEOUT_KEYS = (
    "request_timeout",
    "_request_timeout",
    "transport_timeout",
    "_transport_timeout",
)

AI_TASK_DYNAMIC_TIMEOUT_KINDS = frozenset(
    {
        "video_copywriting_full_generation",
        "wash_full_generation",
        "selected_full_generation",
        "two_in_one_generation",
    }
)

# Subtitle proofreading must wait for the provider's real result.  A value of
# ``None`` is preserved by the transport as "no local total wait".
AI_TASK_UNBOUNDED_TIMEOUT_KINDS = frozenset({"dialogue_review"})

AI_TASK_DYNAMIC_TIMEOUT_MIN_SECONDS = 180
AI_TASK_DYNAMIC_TIMEOUT_MAX_SECONDS = 900
# These requests have a deliberately bounded transport contract.  Their
# compact JSON result does not justify extending the wait from prompt/token
# size; an upstream stall must surface within the task's declared deadline.
AI_TASK_FIXED_TIMEOUT_KINDS = frozenset({
    "subtitle_dialogue_role_directory",
    "subtitle_identity_visual",
})

AI_TASK_ALIASES = {
    "copywriting_full": "video_copywriting_full_generation",
    "copywriting_ratio": "video_copywriting_increment_ratio",
    "video_recognition_script": "video_recognition_script_generation",
    "video_recognition_script_generation": "video_recognition_script_generation",
    "video_recognition_evidence_chat": "video_recognition_evidence_chat",
    "video_recognition_script_plan": "video_recognition_script_plan",
    "video_recognition_script_segment": "video_recognition_script_segment_generation",
    "video_recognition_script_segment_generation": "video_recognition_script_segment_generation",
    "video_recognition_script_segment_verification": "video_recognition_script_segment_verification",
    "video_recognition_source_identity": "video_recognition_source_identity",
    "video_recognition_script_quality": "video_recognition_script_quality_review",
    "video_recognition_script_quality_review": "video_recognition_script_quality_review",
    "video_copywriting_metrics": "video_copywriting_metrics_review",
    "video_copywriting_metrics_review": "video_copywriting_metrics_review",
    "video_copywriting_humanization_review": "video_copywriting_humanization_review",
    "style_memory_prompt_optimizer": "style_memory_prompt_optimizer",
    "skill_dispatch": "skill_dispatch",
    "video_recognition": "video_copywriting_recognition_batch",
    "video_recognition_batch": "video_copywriting_recognition_batch",
    "subtitle_dialogue": "subtitle_dialogue_marker",
    "subtitle_ocr": "subtitle_ocr_correction",
    "subtitle_audio": "subtitle_audio_fusion",
    "dialogue_review": "dialogue_review",
    "asr_audio_calibration": "video_copywriting_asr_audio_calibration",
    "selected_full": "selected_full_generation",
    "selected_dialogue_narration_generation": "selected_full_generation",
    "selected_length_repair": "selected_repair",
    "selected_final_semantic_audit": "copywriting_quality_audit",
    "selected_four_elements_audit": "copywriting_quality_audit",
    "selected_delivery_metrics_review": "copywriting_quality_audit",
    "selected_semantic_patch": "selected_semantic_patch",
    "selected_opening": "copywriting_short_generation",
    "selected_movie_ending": "copywriting_short_generation",
    "selected_repair": "selected_repair",
    "selected_increment": "selected_increment_ratio_repair",
    "wash_full": "wash_full_generation",
    "wash_rewrite": "wash_full_generation",
    "wash_dialogue_narration_generation": "wash_full_generation",
    "wash_dialogue_narration_repair": "wash_rewrite_similarity_repair",
    "hot_rewrite": "wash_full_generation",
    "wash_rewrite_metrics_review": "copywriting_quality_audit",
    "wash_delivery_metrics_review": "copywriting_quality_audit",
    "wash_rewrite_similarity_repair": "wash_rewrite_similarity_repair",
    "wash_rewrite_quality_recovery": "wash_rewrite_similarity_repair",
    "hot_rewrite_increment_ledger_patch": "wash_rewrite_similarity_repair",
    "wash_four_elements_audit": "copywriting_quality_audit",
    "wash_opening": "copywriting_short_generation",
    "wash_movie_ending": "copywriting_short_generation",
    "two_in_one": "two_in_one_generation",
    "two_in_one_metrics_audit": "copywriting_quality_audit",
    "two_in_one_delivery_metrics_audit": "copywriting_quality_audit",
    "two_in_one_retention_metrics_audit": "copywriting_quality_audit",
    "wash_repair": "wash_repair",
    "wash_short": "wash_short",
    "wash_increment_ratio": "wash_increment_ratio",
    "wash_tv_ending": "wash_tv_ending",
    "selected_tv_ending": "selected_tv_ending",
    "movie_rating": "movie_rating_lookup",
}

VIDEO_COPYWRITING_GATEWAY_STRUCTURE_RULES = (
    "【网关稳定边界：影视解说文案】\n"
    "这里只管单次请求的稳定交付，不追加固定写作模板，也不覆盖客户本次提示词、通用提示词、Skill、学习库或界面设置。\n"
    "完整识别资料是事实和时间线来源；人名、关系、结局、评分、热评和原声台词没有证据时不要编造，改成旁白转述或不写。\n"
    "客户本次明确写出的字数、比例、格式、口吻、开头和结尾要求必须按本轮解析结果执行；没有写出的要求不要从旧任务继承。\n"
    "一次完整返回最终正文，不输出计划、预算、验收报告、内部说明、检查过程或续写请求。"
)

GEMINI_MEDIA_ANALYSIS_SAFETY_SETTINGS = [
    {"category": "HARM_CATEGORY_HARASSMENT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_HATE_SPEECH", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
    {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
]

AI_TASK_PROFILES = {
    "video_copywriting_full_generation": {
        "label": "视频文案整稿生成",
        "request_timeout": 540,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": True,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：电影解说整稿】\n"
            "这是单次整稿生成任务，不分段、不续写、不压缩完整识别资料、不切换 API；软件不本地改写正文。\n"
            "网关只提供稳定执行边界，不能给客户追加固定风格、固定比例或固定话术。\n"
            "正式输出先识别客户本次选择的整片主线、支线、人物线、关系线、主线加支线、事件专题、直线讲解或分集范围，再按事实时间线完成该范围；大多数情况下必须写清范围内结果，只有明确要求整片时才写到影片真实结局。\n"
            "如果客户本次提示词、通用提示词、Skill 或界面设置之间出现冲突，优先执行客户本次明确写出的要求；仍冲突时按事实证据和成稿完整性取舍。\n"
            "最终只输出电影解说正文，不输出执行说明、预算、验收、检查过程、内部说明或模型自我解释。"
        ),
    },
    "video_recognition_script_generation": {
        "label": "视频识别文案整稿生成",
        "request_timeout": 600,
        "stream_first_token_timeout": 0,
        "stream_script_preview_timeout": 0,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": True,
        "priority": "foreground",
    },
    "video_recognition_evidence_chat": {
        "label": "视频识别证据对话",
        "request_timeout": 600,
        "stream_first_token_timeout": 0,
        "stream_script_preview_timeout": 0,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": True,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：视频识别证据对话】\n"
            "这是视频识别完成后的官网式上下文对话，不是电影解说文案生成、精选作品、爆款洗稿或文案质检。\n"
            "完整识别资料、字幕/ASR、画面时间线和已核验联网资料是回答依据；用户问什么就按证据回答什么。\n"
            "用户要求拉片、时间轴、从第几秒到第几秒、画面人物道具记录或普通问答时，按用户格式回答，不能改写成口播文案。\n"
            "只有用户明确要求文案、口播、解说稿、成稿、改写、字数、增量或对白占比时，才应由上层切回文案路线。\n"
            "证据不足时说明无法确认，不编造时间点、人物、台词、道具、剧情和结局；最终不要输出内部说明或自检过程。"
        ),
    },
    "video_recognition_script_plan": {
        "label": "视频识别超长文案叙事规划",
        "request_timeout": 240,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：视频识别超长文案叙事规划】\n"
            "这是同一篇超长视频识别文案的内部叙事边界规划，不生成正文。\n"
            "必须读取完整识别证据和用户本轮全部要求，按用户实际选择的主线、支线、人物线、关系线、组合线、专题或分集范围划分连续剧情区间；不得把明确支线擅自改成整片主线。\n"
            "每个真实剧情节点只能归入一个区间，最后一区间必须覆盖用户所选范围内的真实结果；不得新增人物、事实、对白或结局。\n"
            "只返回调用方要求的严格 JSON，不输出正文、Markdown、解释或质量报告。"
        ),
    },
    "video_recognition_script_segment_generation": {
        "label": "视频识别超长文案连续片段生成",
        "request_timeout": 600,
        "stream_first_token_timeout": 45,
        "stream_script_preview_timeout": 45,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": True,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：视频识别超长文案连续片段】\n"
            "这是同一篇超长视频识别文案的一个内部连续剧情片段，不是摘要、提纲或独立短稿。\n"
            "必须继续使用完整识别证据、用户原始字数与比例合同、同一写作口吻和当前消息指定的唯一剧情范围；不能裁剪证据、降低叙事密度或改写到范围外。\n"
            "已经完成的剧情禁止复述，后续区间禁止抢写；只在自然剧情边界承接前段并为下一段保留连续性。\n"
            "最终只输出当前片段的可直接配音正文，不输出片段编号、标题、规划、预算、验收报告、内部说明或继续请求。"
            "若调用方在最后一条消息要求内部完成校验标记，必须仅在正文自然完整结束后另起一行原样输出；该标记由软件移除，不属于用户正文。"
        ),
    },
    "video_recognition_script_segment_verification": {
        "label": "视频识别超长文案剧情覆盖核验",
        "request_timeout": 240,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：视频识别超长片段剧情覆盖核验】\n"
            "这是同一篇超长文案的内部只读核验任务，不生成、不改写正文。\n"
            "必须把候选正文与完整证据及当前 canonical 事件子目录逐项核对，只返回调用方要求的严格 JSON。\n"
            "不得用推测补足缺失事件，不得把正文之外的内容写进 quote，不输出 Markdown、解释或新正文。"
        ),
    },
    "video_recognition_source_identity": {
        "label": "视频识别片源身份确认",
        "request_timeout": 120,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：视频识别片源身份确认】\n"
            "这是生成前的只读身份确认任务，只返回 JSON，不写正文、不补剧情、不压缩完整识别资料。\n"
            "文件名、本地候选线索或疑似片名不能单独作为准确片名；不能确认就返回未确认。"
        ),
    },
    "video_recognition_script_quality_review": {
        "label": "视频识别文案AI口播质量评审",
        "request_timeout": 120,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "background",
        "gateway_system_prompt": (
            "【网关任务画像：视频识别文案AI口播质量评审】\n"
            "这是述影 API 商业成稿评审任务，只判断质量和问题，不改写正文、不追加正文、不裁剪正文、不触发重写。\n"
            "严重事实错、假对白、结局缺失，以及整篇主要像书面剧情概述、剧情资料摘要、百科概述或流水账，"
            "或连续长段长句导致不适合配音朗读、缺少可直接配音的电影解说口播推进时，必须列入 blocking_issues；"
            "只有局部口播感弱、局部爆点不足、局部画面感不足或局部学习库贴合度不足，才只给质量建议。\n"
            "用户未明确要求钩子、配音分行、对白比例或固定结构时，不得仅因此列入 blocking_issues。\n"
            "最终必须只输出 JSON。"
        ),
    },
    "video_copywriting_metrics_review": {
        "label": "视频文案语义比例补取",
        "request_timeout": 45,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "foreground",
        "gateway_system_prompt": (
            "这是视频识别文案的语义比例补取任务。只返回 JSON 指标，禁止改写、补写、裁剪或评价正文。"
        ),
    },
    "video_copywriting_humanization_review": {
        "label": "视频文案AI味审查",
        "request_timeout": 120,
        "retries": 1,
        "retry_delays": (1.5,),
        "prefer_stream": False,
        "priority": "foreground",
        "gateway_system_prompt": (
            "【网关任务画像：视频文案AI味审查】\n"
            "这是只读审查任务，只定位模板句、口癖硬插、假深度、机械转场和节奏问题。\n"
            "禁止改写正文，禁止新增剧情，禁止修改角色名、数字、时间线和原声对白；最终只输出 JSON。"
        ),
    },
    "style_memory_prompt_optimizer": {
        "label": "可信真人风格档案提炼",
        "request_timeout": 120,
        "retries": 1,
        "retry_delays": (1.5,),
        "prefer_stream": False,
        "priority": "background",
        "gateway_system_prompt": (
            "【网关任务画像：可信真人风格档案提炼】\n"
            "输入只允许来自视频提取字幕和用户主动上传文案。只提炼表达方式，不保存剧情、片名、人物名、结局、数字、对白或原句。\n"
            "禁止从 AI 生成稿、精选稿、洗稿稿、复制稿或导出稿学习；最终只输出指定 JSON。"
        ),
    },
    "skill_dispatch": {
        "label": "Skill 调度 Agent",
        "request_timeout": 25,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "background",
        "gateway_system_prompt": (
            "【网关任务画像：Skill 调度】\n"
            "这是只读分类任务，只能在候选 Skill 中选择当前请求应该调用的 Skill。"
            "禁止创作文案、禁止改写 Skill、禁止输出解释性段落；最终必须只输出指定 JSON。"
        ),
    },
    "video_copywriting_increment_ratio": {
        "label": "视频文案增量占比质检",
        "request_timeout": 10,
        "retries": 0,
        "retry_delays": (),
        "prefer_stream": False,
        "priority": "background",
    },
}

AI_TASK_PROFILES["wash_full_generation"] = {
    "label": "wash full generation",
    "request_timeout": 720,
    "retries": 0,
    "retry_delays": (),
    "prefer_stream": True,
    "priority": "foreground",
    "gateway_system_prompt": (
        "【网关任务边界：爆款洗稿整稿】\n"
        "这是单次整稿洗稿生成任务，不分段、不续写、不追加二次大模型审稿。\n"
        "必须在本次回答内完成剧情完整、降重、字数、增量和格式要求；只输出最终口播稿，不输出计划、验收报告或解释。"
    ),
}

AI_TASK_PROFILES["two_in_one_generation"] = {
    "label": "two in one generation",
    "request_timeout": 540,
    "retries": 0,
    "retry_delays": (),
    "prefer_stream": True,
    "priority": "foreground",
}

AI_TASK_PROFILES["copywriting_short_generation"] = {
    "label": "copywriting short generation",
    "request_timeout": 90,
    "retries": 0,
    "retry_delays": (),
    "prefer_stream": False,
    "priority": "foreground",
}

AI_TASK_PROFILES["copywriting_quality_audit"] = {
    "label": "copywriting quality audit",
    "request_timeout": 60,
    "retries": 0,
    "retry_delays": (),
    "prefer_stream": False,
    "priority": "foreground",
}

AI_TASK_PROFILES.update(
    {
        "selected_full_generation": {
            "label": "selected full generation",
            "request_timeout": 540,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": True,
            "priority": "foreground",
        },
        "selected_tv_ending": {
            "label": "精选电视剧专用结尾",
            "request_timeout": 120,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": False,
            "priority": "foreground",
            "gateway_system_prompt": (
                "【网关任务边界：精选电视剧专用结尾】\n"
                "这是主成稿完成后的独立单次结尾任务，不与普通补结尾共用提示词或处理路线。\n"
                "只能依据本次传入的完整当前成稿，先接住最后的具体人物动作或决定，写清人物边界，再从核心矛盾与已确认代价中给出作者判断并自然升华。\n"
                "确有未完成行动时，最后才留正文已经指向的具体钩子；禁止元叙事报题、万能气氛句和正文没有的环境画面。\n"
                "禁止判断素材范围，禁止补写后续、评分、热评、对白或成稿中没有出现的事实；只输出新增结尾正文。"
            ),
        },
        "selected_repair": {
            "label": "selected repair",
            "request_timeout": 420,
            "retries": 1,
            "retry_delays": (2.0,),
            "prefer_stream": True,
            "priority": "foreground",
        },
        "selected_semantic_patch": {
            "label": "selected semantic patch",
            "request_timeout": 90,
            "retries": 1,
            "retry_delays": (1.5,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "selected_increment_ratio_repair": {
            "label": "selected increment ratio repair",
            "request_timeout": 180,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "wash_repair": {
            "label": "wash repair",
            "request_timeout": 360,
            "retries": 1,
            "retry_delays": (2.0,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "wash_rewrite_similarity_repair": {
            "label": "wash rewrite targeted repair",
            "request_timeout": 120,
            "retries": 1,
            "retry_delays": (1.5,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "wash_tv_ending": {
            "label": "爆款电视剧专用结尾",
            "request_timeout": 120,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": False,
            "priority": "foreground",
            "gateway_system_prompt": (
                "【网关任务边界：爆款电视剧专用结尾】\n"
                "这是主成稿完成后的独立单次结尾任务，不与普通补结尾共用提示词或处理路线。\n"
                "只能依据本次传入的完整当前成稿，先接住最后的具体人物动作或决定，写清人物边界，再从核心矛盾与已确认代价中给出作者判断并自然升华。\n"
                "确有未完成行动时，最后才留正文已经指向的具体钩子；禁止元叙事报题、万能气氛句和正文没有的环境画面。\n"
                "禁止判断素材范围，禁止补写后续、评分、热评、对白或成稿中没有出现的事实；只输出新增结尾正文。"
            ),
        },
        "wash_short": {
            "label": "wash short",
            "request_timeout": 180,
            "retries": 1,
            "retry_delays": (1.2,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "wash_increment_ratio": {
            "label": "wash increment ratio",
            "request_timeout": 18,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": False,
            "priority": "background",
        },
        "movie_rating_lookup": {
            "label": "movie rating lookup",
            "request_timeout": 45,
            "retries": 1,
            "retry_delays": (1.0,),
            "prefer_stream": False,
            "priority": "background",
        },
        "subtitle_dialogue_marker": {
            "label": "subtitle dialogue marker",
            "request_timeout": 120,
            "retries": 1,
            "retry_delays": (1.2,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        # Role-directory extraction is a bounded source-catalog request.  It
        # must not inherit the dynamic output-budget ceiling (900 seconds)
        # merely because the task kind was not listed here.  A disconnected
        # catalog request must fail promptly and leave the real subtitle
        # failure visible; it must never hold the desktop task in marking for
        # fifteen minutes.
        "subtitle_dialogue_role_directory": {
            "label": "subtitle dialogue role directory",
            "request_timeout": 120,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "subtitle_identity_visual": {
            "label": "subtitle identity visual evidence",
            "request_timeout": 120,
            "retries": 0,
            "retry_delays": (),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "subtitle_ocr_correction": {
            "label": "subtitle ocr correction",
            "request_timeout": 90,
            "retries": 1,
            "retry_delays": (1.2,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "subtitle_audio_fusion": {
            "label": "subtitle audio fusion",
            "request_timeout": 180,
            "retries": 1,
            "retry_delays": (2.0,),
            "prefer_stream": False,
            "priority": "foreground",
            "gateway_system_prompt": (
                "【网关任务边界：字幕原声定稿】\n"
                "这是逐字听写和 OCR 校准任务，不是文案创作。必须保留字幕ID和原始顺序，只输出指定 JSON。\n"
                "禁止润色、概括、扩写、翻译、补剧情或输出检查过程。"
            ),
        },
        "dialogue_review": {
            "label": "dialogue review",
            "request_timeout": None,
            "retries": 1,
            "retry_delays": (1.2,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "video_copywriting_asr_audio_calibration": {
            "label": "video copywriting asr audio calibration",
            "request_timeout": 120,
            "retries": 1,
            "retry_delays": (1.2,),
            "prefer_stream": False,
            "priority": "foreground",
        },
        "video_copywriting_recognition_batch": {
            "label": "video recognition batch",
            "request_timeout": 300,
            "retries": 1,
            "retry_delays": (1.5,),
            "prefer_stream": True,
            "priority": "foreground",
            "payload_overrides": {
                "gemini_safety_settings": GEMINI_MEDIA_ANALYSIS_SAFETY_SETTINGS,
            },
        },
    }
)

for _copywriting_task_kind in ("video_copywriting_full_generation",):
    _profile = AI_TASK_PROFILES.get(_copywriting_task_kind, {})
    _existing_prompt = str(_profile.get("gateway_system_prompt") or "").strip()
    _profile["gateway_system_prompt"] = (
        f"{_existing_prompt}\n\n{VIDEO_COPYWRITING_GATEWAY_STRUCTURE_RULES}".strip()
        if _existing_prompt
        else VIDEO_COPYWRITING_GATEWAY_STRUCTURE_RULES
    )


def normalize_ai_task_kind(task_kind):
    value = str(task_kind or "").strip()
    if not value:
        return ""
    return AI_TASK_ALIASES.get(value, value)


def get_ai_task_profile(task_kind):
    normalized = normalize_ai_task_kind(task_kind)
    profile = AI_TASK_PROFILES.get(normalized)
    return deepcopy(profile) if profile else {}


def get_ai_task_gateway_system_prompt(task_kind):
    profile = get_ai_task_profile(task_kind)
    return str(profile.get("gateway_system_prompt") or "").strip()


def get_ai_task_payload_overrides(task_kind, *, model=""):
    profile = get_ai_task_profile(task_kind)
    model_text = str(model or "").strip().lower()
    result = {}
    base_payload = profile.get("payload_overrides")
    if isinstance(base_payload, dict):
        result.update(deepcopy(base_payload))
    for entry in profile.get("model_payload_overrides") or ():
        if not isinstance(entry, dict):
            continue
        payload = entry.get("payload")
        if not isinstance(payload, dict):
            continue
        families = entry.get("family") or entry.get("families") or ()
        if isinstance(families, str):
            families = (families,)
        family_matched = False
        for family in families:
            family = str(family or "").strip().lower()
            if family in {"gemin", "gemini"} and is_gemini_model(model):
                family_matched = True
                break
            if family in {"gpt", "openai"} and is_gpt_model(model):
                family_matched = True
                break
            if family in {"openai_reasoning", "reasoning"} and is_openai_reasoning_model(model):
                family_matched = True
                break
        matches = entry.get("match") or entry.get("matches") or ()
        if isinstance(matches, str):
            matches = (matches,)
        text_matched = bool(matches) and any(str(item or "").lower() in model_text for item in matches)
        if family_matched or text_matched or (not families and not matches):
            result.update(deepcopy(payload))
    return result


def pop_ai_task_kind(options):
    for key in ("task_kind", "ai_task_kind", "_ai_task_kind"):
        if key in options:
            return normalize_ai_task_kind(options.pop(key))
    profile = options.pop("task_profile", None) if "task_profile" in options else None
    if profile is None and "_task_profile" in options:
        profile = options.pop("_task_profile")
    if isinstance(profile, dict):
        return normalize_ai_task_kind(profile.get("kind") or profile.get("task_kind"))
    return normalize_ai_task_kind(profile)


def strip_ai_task_internal_options(options):
    for key in AI_TASK_INTERNAL_KEYS:
        options.pop(key, None)
    return options


def has_timeout_override(options):
    return any(key in options and options.get(key) is not None for key in AI_TASK_TIMEOUT_KEYS)


def apply_ai_task_profile(
    options,
    *,
    retries=None,
    retry_delays=None,
    default_retries=2,
    default_retry_delays=(1.0, 2.5),
):
    merged_options = dict(options or {})
    task_kind = pop_ai_task_kind(merged_options)
    profile = get_ai_task_profile(task_kind)

    if profile and not has_timeout_override(merged_options):
        merged_options["request_timeout"] = profile.get("request_timeout")
    if retries is None:
        retries = profile.get("retries", default_retries) if profile else default_retries
    if retry_delays is None:
        retry_delays = profile.get("retry_delays", default_retry_delays) if profile else default_retry_delays

    strip_ai_task_internal_options(merged_options)
    return task_kind, max(int(retries or 0), 0), tuple(retry_delays or ()), merged_options


def get_ai_task_request_timeout(task_kind, *, prompt_chars=0, max_tokens=0):
    """Scale every automatic AI wait from the actual request budget.

    The task profile remains a floor for calls that declare one, but it is no
    longer the whole decision.  This matters for aggregate-only task names
    that have not yet acquired a dedicated profile: they must not silently
    fall through to the legacy 60-second transport default.  ``None`` means
    the task explicitly has no local total wait.
    """

    profile = get_ai_task_profile(task_kind)
    try:
        base_timeout = max(0, int(float(profile.get("request_timeout") or 0)))
    except (TypeError, ValueError):
        base_timeout = 0
    normalized = normalize_ai_task_kind(task_kind)
    if normalized in AI_TASK_UNBOUNDED_TIMEOUT_KINDS:
        return None
    if normalized in AI_TASK_FIXED_TIMEOUT_KINDS:
        return base_timeout
    try:
        prompt_chars = max(0, int(prompt_chars or 0))
    except (TypeError, ValueError):
        prompt_chars = 0
    try:
        max_tokens = max(0, int(max_tokens or 0))
    except (TypeError, ValueError):
        max_tokens = 0
    if not normalized and prompt_chars <= 0 and max_tokens <= 0:
        return base_timeout
    # Each 2k prompt chars adds preparation allowance and each 1k output
    # tokens adds generation headroom.  The shared transport keeps a safety
    # ceiling, while the actual request size decides the wait.
    dynamic_timeout = (
        AI_TASK_DYNAMIC_TIMEOUT_MIN_SECONDS
        + ((prompt_chars + 1999) // 2000) * 30
        + ((max_tokens + 999) // 1000) * 180
    )
    return min(
        AI_TASK_DYNAMIC_TIMEOUT_MAX_SECONDS,
        max(base_timeout, dynamic_timeout),
    )


def get_ai_task_hard_timeout_slack(request_timeout):
    try:
        timeout = int(float(request_timeout or 0))
    except (TypeError, ValueError):
        timeout = 0
    if timeout <= 0:
        return 0
    return timeout + max(8, int(timeout * 0.16))

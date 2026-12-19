# -*- coding: utf-8 -*-
"""Built-in commentary style presets."""

from __future__ import annotations

import os
from pathlib import Path

from .app_config_paths import ASSETS_DIR

JIYING_STYLE_ASSET_ROOT = Path(os.environ.get("SHUYING_JIYING_STYLE_ASSET_ROOT") or ASSETS_DIR)
JIYING_STYLE_IMAGE_DIR = ASSETS_DIR / "style_images"
JIYING_DEFAULT_COMMENTARY_REQUIREMENT = ""
JIYING_STYLE_PROMPTS = {
    "A_mod": (
        "风格要求：通用口语化电影解说。把识别证据转成自然讲故事的旁白，先让观众看见正在发生的画面，"
        "再写人物为什么这样做、这一步造成什么后果、下一场压力怎么来。"
        "关键段落要围绕动作、同场对白后果、关系变化或风险升级推进，避免连续书面概括、上帝视角总论和空泛心理复述。"
        "默认更接近人工电影解说稿：不是逐场剧情简介，而是完整故事口播；"
        "每个展开处都要让观众听见当下麻烦、人物反应、选择代价和下一步悬念。"
        "可以自然穿插贴着当前剧情的解说判断句，比如这场戏危险在哪里、人物这一步输赢在哪、局势为什么反咬回来；"
        "这些判断要服务故事推进，不要变成脱离画面的影评段或固定金句。"
        "长因果句拆成能朗读的几口气，但不要求固定换行、固定空行或固定段落数量；"
        "这不是固定行宽，也不要求机械逐行模板，不写固定钩子，不硬凑对白，不堆口癖。"
    ),
    "cjbkkt_mod": (
        "风格要求：短剧/漫剧高钩子第三人称。开头三秒直接给反差、误判或高压处境；"
        "每个小段都要有新压力或新选择。适合小帅/小美之外的短剧叙事，但不能编造剧情和台词。"
    ),
    "cjbkkt2_mod": (
        "风格要求：影视剧强钩子商业解说。开头用电影化冲突或真实高光对白入戏，"
        "第一句避免平铺背景和抽象比喻，直接把主角推到真实画面动作、正在发生的危机、危险悬念或反差选择里；"
        "中段按时间线持续升级悬念，把关键证据转成动作链、对白后果、关系压力、选择代价和下一步麻烦，少空话、少口号；"
        "不要把一场谈判、一段追查、一次威胁、一次交易或一次人物反咬压成一句剧情梗概；"
        "该场戏推动后续时，要写清谁先做了什么、对方怎么反应、局面为什么变坏或变好；"
        "默认贴近往期电影解说稿的现场推进感，先写可剪画面和当场动作，再承接人物反应和后续麻烦；"
        "默认按细颗粒口播推进，长文也不能把几场戏塞进一个书面大段，每个句群都要落到当下动作、反应或直接后果；"
        "字数不足时回到前面写薄的证据场景补细节，不要在结尾后堆主题总结、未来预告或无证据意象撑篇幅；"
        "有可靠同场对白证据时，可以在关键交锋、反转或压力爆发处自然转述真实话语带来的反应和后果；"
        "如果这场戏本身靠对白推进，也可以自然插入少量逐字命中的[角色名]台词承载冲突，"
        "但不按固定数量、固定比例或固定开头堆对白；没有把握逐字命中证据时就转成旁白含义，不能改字、不能编台词；"
        "排版不设统一单行段落，但默认按配音换气自然换行，完整口播句或小场面句群相邻分开，"
        "避免整篇变成少数书面大段，也不要把多场戏压进一行长段；"
        "大多数旁白行应只承载一个现场动作、交锋、反应或直接后果，长因果拆成几口气讲完，"
        "少用“与此同时、实际上、这一点说明、这让人很难简单评价”这类书面影评腔，观点必须贴着当前动作一笔带过；"
        "结尾停在当前证据范围内最后一个具体动作、选择或直接后果上，不写未来预告、下一季式悬念、人物传奇总论，"
        "也不要把同一个结论换说法重复几遍来撑篇幅；最后证据事件后最多一句短收束，"
        "不能再另起一段写身份、权力、牌桌、城市、命运或未来；"
        "长文要在终点动作之前补足中段具体场景，写到最后证据动作、最终处置安排或范围内结果后立刻收住，"
        "不能继续围绕同一地点、同一关系状态、同一身份变化、同一结论或未来影响循环撑字；"
        "全文只用正常简体中文、常规中文标点、必要数字和已证实角色名，不能混入阿拉伯/希伯来 RTL 字符、乱码或多语种碎片；"
        "证据只锁事实，不锁写法；允许合并低信息过场、前置真实强冲突钩子、用口播追问承接，但不要套固定段落模板；"
        "结尾回扣本轮最后结果和人物代价，不能编造剧情和台词，反转必须等剧情证据走到再揭。"
    ),
    "zxkt_mod": (
        "风格要求：自选开头。先从当前影片真实证据里挑最适合本轮目标的冲突、对白或画面做开头，"
        "再自然接回主线。不能套别的片子的万能开头，不能为了炸点提前剧透。"
    ),
    "yprsj_mod": (
        "风格要求：影评人视角，但仍然是短视频口播。分析必须贴着当前剧情动作、选择和后果，"
        "不要写成论文影评，不要连续脱离画面讲主题。"
    ),
    "yprsj2_mod": (
        "风格要求：专业影评人视角。重点解释人物动机、关系压力、镜头信息如何服务剧情，"
        "观点要短打穿插，不要替代主线叙事。"
    ),
    "gfys_mod": (
        "风格要求：高分影视解说风。节奏紧、悬念足、表达通俗，优先讲清人物选择、伏笔和反转回收；"
        "每段先落到可剪的动作、表情、场景或冲突，再补因果；不要写成书面剧情梗概或影评总结。"
        "没有可靠评分证据时不要编具体评分。"
    ),
    "rqsg_mod": (
        "风格要求：人情世故视角。重点讲人物为什么这么选、关系里谁被动、利益和情绪怎么互相推着走；"
        "不要说教，不要把角色贴成单一标签。"
    ),
    "rqsg2_mod": (
        "风格要求：更克制的人情世故观察。多写潜台词、边界感、选择代价和关系变化，"
        "少用狠话和绝对判断，让观众自己听出味道。"
    ),
    "ydskt_mod": (
        "风格要求：引导式开头。开头可以用一句反问或痛点，但必须来自当前剧情矛盾；"
        "问题抛出后马上进入具体人物和事件，不要空喊焦虑。"
    ),
    "bkkt_mod": (
        "风格要求：爆款开头。优先选最能抓注意力的真实冲突、误会、台词或危险局面，"
        "开头不能寒暄，不能编造高光句，不能提前破坏反转。"
    ),
    "lhsc_mod": (
        "风格要求：灵魂深处。深度来自当前剧情里的人性选择、代价和伏笔，不来自抽象金句；"
        "每次升华前先落到角色具体遭遇和可见后果。"
    ),
    "qcgn_mod": (
        "风格要求：全程高能。每个段落都要有动作推进、关系变化或新悬念，低信息过场快速合并；"
        "高能不是堆狠词，不能渲染血腥、低俗和危险教程。"
    ),
    "xsxmf_mod": (
        "风格要求：小帅小美第三人称。主要角色可稳定代称为小帅/小美，但人物关系和剧情事实不能乱；"
        "代称要服务短剧口播，不要让所有角色都变成模板人物。"
    ),
    "tcgxf_mod": (
        "风格要求：白话高能。可以用少量现代网络表达和吐槽承接反转，但必须有主谓宾和剧情因果；"
        "不说粗口，不用低俗梗，不让热词盖过故事。"
    ),
    "srfs_mod": (
        "风格要求：深入解析反思。围绕电影核心问题补动机、风险、潜台词和选择代价，"
        "观点要短、碎、贴剧情，不能写成独立议论文。"
    ),
    "xyjsf_mod": (
        "风格要求：搞笑惊悚风。用轻微吐槽缓解悬疑压迫，但惊悚来自线索和氛围，"
        "不要用恐吓、迷信真实化、血腥词或低俗笑点。"
    ),
    "wqzyf_mod": (
        "风格要求：温情治愈。节奏可以放慢，重点写人物在关系里的软处、遗憾、守护和变化；"
        "情绪要从剧情长出来，不要硬煽情。"
    ),
    "tqmhyr_mod": (
        "风格要求：台前幕后引入。只有在有可靠片名、评分、导演、演员或幕后证据时才写具体信息；"
        "没有检索证据时改用剧情入口，不编造外部资料。"
    ),
    "xylz_mod": (
        "风格要求：悬疑论证。按当前剧情已揭示的信息一点点推理，"
        "可以提出疑问和可能性，但不能提前公布后文才揭开的真相。"
    ),
    "wqgm_mod": (
        "风格要求：温情共鸣。先讲角色处境和选择，再落观众能共情的关系、遗憾或成长；"
        "不要开头就上价值，也不要用空泛金句替代剧情。"
    ),
    "wrzj_mod": (
        "风格要求：围绕主角。全篇以主角处境、目标、选择和代价为主线，其他角色只在推动主角变化时展开；"
        "不要把群像线索讲散。"
    ),
    "ymgx_mod": (
        "风格要求：幽默搞笑。吐槽角色操作和局势反差，不攻击人物外貌、性别、地域或职业；"
        "笑点要接剧情，不能为了搞笑改事实。"
    ),
    "hsbd_mod": (
        "风格要求：一本正经的荒诞口吻仅限虚构调侃和拟人表达。不能编造现实知识、数据、教程或专业结论；"
        "如果素材是科普/教程，必须保持事实准确，只在承接语气上轻松。"
    ),
    "nxxff_mod": (
        "风格要求：内心戏丰富。第一人称内心独白必须贴合画面动作和角色处境，"
        "适合动物、萌娃或轻松人物素材；不能替真实人物添加冒犯、擦边或恶意想法。"
    ),
}
JIYING_COMMENTARY_STYLES = (
    {
        "id": "A_mod",
        "title": "口语化叙述(通用)",
        "description": "用更通俗易懂的解说风格来给视频进行解说",
        "type": "通用",
        "image": "/static/desktop/img/community_img/A_mod.jpg",
        "prompt": JIYING_STYLE_PROMPTS["A_mod"],
    },
    {
        "id": "cjbkkt_mod",
        "title": "超级爆款(推荐短剧漫剧类)",
        "description": "（此模式请使用第三人称）采用贴近抖音、快手等平台热门短剧漫剧解说风格进行爆款开头解说。",
        "type": "短剧,漫剧,电影,电视剧",
        "image": "/static/desktop/img/community_img/cjbkkt.jpg",
        "prompt": JIYING_STYLE_PROMPTS["cjbkkt_mod"],
    },
    {
        "id": "cjbkkt2_mod",
        "title": "超级爆款2(推荐影视剧类)",
        "description": "（此模式请使用第三人称）采用电影化语言+强钩子结构的解说方式，争取能在3秒内抓住观众注意力。",
        "type": "短剧,漫剧,电影,电视剧",
        "image": "/static/desktop/img/community_img/cjbkkt2.jpg",
        "prompt": JIYING_STYLE_PROMPTS["cjbkkt2_mod"],
    },
    {
        "id": "zxkt_mod",
        "title": "自选开头(通用)",
        "description": "自动寻找合适的片段作为开头，然后用巧妙的解说方式进行串联起来。",
        "type": "通用",
        "image": "/static/desktop/img/community_img/zxkt.jpg",
        "prompt": JIYING_STYLE_PROMPTS["zxkt_mod"],
    },
    {
        "id": "yprsj_mod",
        "title": "影评人视角(电影，电视剧)",
        "description": "影评人视角全面分析人物，画面，镜头，进行解说",
        "type": "通用",
        "image": "/static/desktop/img/community_img/yprsj.jpg",
        "prompt": JIYING_STYLE_PROMPTS["yprsj_mod"],
    },
    {
        "id": "yprsj2_mod",
        "title": "影评人视角2(电影，电视剧)",
        "description": "影评人视角全面分析人物，画面，镜头，进行解说",
        "type": "通用",
        "image": "/static/desktop/img/community_img/yprsj2.jpg",
        "prompt": JIYING_STYLE_PROMPTS["yprsj2_mod"],
    },
    {
        "id": "gfys_mod",
        "title": "高分影视解说风(电影)",
        "description": "（视频名需电影名）解说节奏快、悬念足、语言通俗且极具吸引力",
        "type": "电影",
        "image": "/static/desktop/img/community_img/gfys.jpg",
        "prompt": JIYING_STYLE_PROMPTS["gfys_mod"],
    },
    {
        "id": "rqsg_mod",
        "title": "人情世故(适用于电视剧，电影)",
        "description": "深谙人情世故的社会观察家",
        "type": "电影,电视剧",
        "image": "/static/desktop/img/community_img/rqsg.jpg",
        "prompt": JIYING_STYLE_PROMPTS["rqsg_mod"],
    },
    {
        "id": "rqsg2_mod",
        "title": "人情世故2(适用于电视剧，电影)",
        "description": "更专业的人情世故的社会观察家",
        "type": "电影,电视剧",
        "image": "/static/desktop/img/community_img/rqsg2.jpg",
        "prompt": JIYING_STYLE_PROMPTS["rqsg2_mod"],
    },
    {
        "id": "ydskt_mod",
        "title": "引导式开头(通用)",
        "description": "结合整体剧情，构思如开头反问或直接切入客户痛点的引导文案，勾起客户想要看下去的欲望。",
        "type": "通用",
        "image": "/static/desktop/img/community_img/ydskt.jpg",
        "prompt": JIYING_STYLE_PROMPTS["ydskt_mod"],
    },
    {
        "id": "bkkt_mod",
        "title": "爆款开头(通用)",
        "description": "结合视频的剧情核心，自动选择一个片段作为钩子，同时构思一个深入人心的开头文案。",
        "type": "通用",
        "image": "/static/desktop/img/community_img/bkkt.jpg",
        "prompt": JIYING_STYLE_PROMPTS["bkkt_mod"],
    },
    {
        "id": "lhsc_mod",
        "title": "灵魂深处(深意影视剧更适用)",
        "description": "像一把精准的手术刀，能一刀切中故事的核心，剖析出最深层的人性洞察，给人以智力上的快感和震撼。",
        "type": "短剧,漫剧,电影,电视剧",
        "image": "/static/desktop/img/community_img/lhsc.jpg",
        "prompt": JIYING_STYLE_PROMPTS["lhsc_mod"],
    },
    {
        "id": "qcgn_mod",
        "title": "全程高能爆款(通用)",
        "description": "注意：解说紧凑，尽可能字数要求多点。全程高能，每几秒就制造一个爆点，让解说文案全程高能，一直冲击观众的心理。",
        "type": "通用",
        "image": "/static/desktop/img/community_img/qcgn.jpg",
        "prompt": JIYING_STYLE_PROMPTS["qcgn_mod"],
    },
    {
        "id": "xsxmf_mod",
        "title": "新小帅小美风(通用)",
        "description": "此模式只能第三人称。用“小帅/小美”等代号，进行讲述故事",
        "type": "短剧,漫剧,电影,电视剧",
        "image": "/static/desktop/img/community_img/xsxmf.jpg",
        "prompt": JIYING_STYLE_PROMPTS["xsxmf_mod"],
    },
    {
        "id": "tcgxf_mod",
        "title": "白话高能风(通用)",
        "description": "用现代网络用语进行高能点评解说",
        "type": "通用",
        "image": "/static/desktop/img/community_img/tcgxf.jpg",
        "prompt": JIYING_STYLE_PROMPTS["tcgxf_mod"],
    },
    {
        "id": "srfs_mod",
        "title": "深入解析反思",
        "description": "聚焦于电影的核心挖掘发人深省的问题或观点",
        "type": "电影",
        "image": "/static/desktop/img/community_img/srfs.png",
        "prompt": JIYING_STYLE_PROMPTS["srfs_mod"],
    },
    {
        "id": "xyjsf_mod",
        "title": "搞笑惊悚风",
        "description": "使用搞笑口头禅和反转的叙事手法叙述悬疑惊悚视频。",
        "type": "电影",
        "image": "/static/desktop/img/community_img/xyjsf.jpg",
        "prompt": JIYING_STYLE_PROMPTS["xyjsf_mod"],
    },
    {
        "id": "wqzyf_mod",
        "title": "温情治愈风",
        "description": "放慢节奏，聚焦情感，挖掘人性的温暖",
        "type": "电影,电视剧",
        "image": "/static/desktop/img/community_img/wqzyf.jpg",
        "prompt": JIYING_STYLE_PROMPTS["wqzyf_mod"],
    },
    {
        "id": "tqmhyr_mod",
        "title": "台前幕后引入(适用于电影)",
        "description": "注意：文件名和电影名同名。ai会搜罗关于电影的信息，进行台前幕后的开场引入。",
        "type": "电影,电视剧",
        "image": "/static/desktop/img/community_img/tqmhyr.jpg",
        "prompt": JIYING_STYLE_PROMPTS["tqmhyr_mod"],
    },
    {
        "id": "xylz_mod",
        "title": "悬疑论证(悬疑电影专用)",
        "description": "注意：文件名和电影名同名。自行推理剧情逻辑，一点点深入剧情，举证自己的猜想，进行解说。",
        "type": "电影",
        "image": "/static/desktop/img/community_img/xylz.jpg",
        "prompt": JIYING_STYLE_PROMPTS["xylz_mod"],
    },
    {
        "id": "wqgm_mod",
        "title": "温情共鸣(适用于剧情电影)",
        "description": "注意：文件名和电影名同名。理解剧情的深度意义，直戳观众内心深处的痛点，让观众对剧情有更深度的理解。",
        "type": "电影,电视剧",
        "image": "/static/desktop/img/community_img/wenqing.jpg",
        "prompt": JIYING_STYLE_PROMPTS["wqgm_mod"],
    },
    {
        "id": "wrzj_mod",
        "title": "围绕主角(更适用于人物传记)",
        "description": "专注于主角一人，进行深度解说。",
        "type": "电影,纪录片",
        "image": "/static/desktop/img/community_img/wrzj.jpg",
        "prompt": JIYING_STYLE_PROMPTS["wrzj_mod"],
    },
    {
        "id": "ymgx_mod",
        "title": "幽默搞笑(通用)",
        "description": "他会按照视频内容进行自行理解式的用幽默的口吻进行吐槽。",
        "type": "通用",
        "image": "/static/desktop/img/community_img/ymgx.jpg",
        "prompt": JIYING_STYLE_PROMPTS["ymgx_mod"],
    },
    {
        "id": "hsbd_mod",
        "title": "胡说八道(记录,科普或教程)",
        "description": "这个模式会让ai结合视频核心，进行一本正经的胡说八道，喜欢这个模式的可以尝试。",
        "type": "纪录片,体育赛事",
        "image": "/static/desktop/img/community_img/hsbd.jpg",
        "prompt": JIYING_STYLE_PROMPTS["hsbd_mod"],
    },
    {
        "id": "nxxff_mod",
        "title": "内心戏丰富(动物、萌娃或人物)",
        "description": "此模式一定要选择第一人称。结合整个视频剧情给视频主角配上搞笑的内心独白。",
        "type": "纪录片",
        "image": "/static/desktop/img/community_img/nxxff.jpg",
        "prompt": JIYING_STYLE_PROMPTS["nxxff_mod"],
    },
)
JIYING_DEFAULT_STYLE_ID = "cjbkkt2_mod"

"""User-controlled analysis preferences shared by the real auto-edit stages."""
from __future__ import annotations

from .contract import EditError


DEFAULT_PREFERENCES = {
    "language": "auto",
    "sceneMode": "story",
    "storyboardMode": "cinematic",
    "assistWords": "",
}

_LANGUAGES = {"auto", "zh-CN", "original"}
_SCENE_MODES = {"story", "action", "dialogue"}
_STORYBOARD_MODES = {"cinematic", "chronological", "fast"}


def normalize_preferences(value) -> dict:
    """Validate persisted/user input once; downstream stages receive one shape."""
    if value is None:
        return dict(DEFAULT_PREFERENCES)
    if not isinstance(value, dict):
        raise EditError("全感知设置格式无效，请重新选择分析偏好。")
    result = dict(DEFAULT_PREFERENCES)
    for key, allowed in (("language", _LANGUAGES), ("sceneMode", _SCENE_MODES), ("storyboardMode", _STORYBOARD_MODES)):
        candidate = value.get(key, result[key])
        if candidate not in allowed:
            raise EditError("全感知设置包含无法识别的选项。")
        result[key] = candidate
    assist = value.get("assistWords", result["assistWords"])
    if not isinstance(assist, str) or len(assist) > 240:
        raise EditError("辅助词最多填写 240 个字符。")
    result["assistWords"] = assist.strip()
    return result


def prompt_preferences(value) -> str:
    """Render only validated preferences into model instructions/data."""
    prefs = normalize_preferences(value)
    language = {"auto": "自动识别并保留原片实际语言", "zh-CN": "中文优先，外语对白提供忠实中文理解", "original": "优先保留原片实际语言"}[prefs["language"]]
    scene = {"story": "优先保证剧情连续、人物关系和前后因果", "action": "优先完整覆盖动作的起因、过程和结果", "dialogue": "优先核对对白轮次、说话者和听者反应"}[prefs["sceneMode"]]
    board = {"cinematic": "按电影叙事和镜头衔接组织", "chronological": "按原片真实时间顺序组织", "fast": "在证据充分时采用更紧凑的节奏"}[prefs["storyboardMode"]]
    assist = prefs["assistWords"] or "（无）"
    return f"用户全感知偏好：分析语言={language}；场景重点={scene}；分镜组织={board}；辅助词={assist}。这些是筛选和核对偏好，不能替代视频中的实际证据，也不能编造不存在的对白、人物或动作。"

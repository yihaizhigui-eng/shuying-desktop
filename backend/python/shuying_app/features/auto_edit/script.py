"""Preserve narration while keeping explicit original-footage directions out of TTS."""
from __future__ import annotations

import re

from .contract import EditError


MARKERS = re.compile(
    r"【(?:原片|原声)开始】(?P<block>[\s\S]*?)【(?:原片|原声)结束】"
    r"|【(?:原片|原声)(?:片段)?[：:\s]+(?P<wide>[^】]+)】"
    r"|\[(?:原片|原声)(?:片段)?[：:\s]+(?P<square>[^\]]+)\]"
    r"|(?:【(?:原片|原声)】|\[(?:原片|原声)\])(?P<line>[^\r\n]+)"
)


def parse_script(text, splitter):
    if not isinstance(text, str) or not text.strip():
        raise EditError("请填写最终稿。")
    narration, originals, cursor = [], [], 0

    def append_narration(value):
        if value.strip():
            for block in splitter(value):
                narration.append({**block, "id": f"n-{len(narration) + 1}"})

    for marker in MARKERS.finditer(text):
        append_narration(text[cursor:marker.start()])
        instruction = next(value for value in marker.groupdict().values() if value is not None).strip()
        if not instruction:
            raise EditError("原片标注里没有要保留的内容。")
        originals.append({"id": f"original-request-{len(originals) + 1}", "after": narration[-1]["id"] if narration else "before-first",
                          "instruction": instruction, "raw": marker.group(), "scriptStart": marker.start(), "scriptEnd": marker.end()})
        cursor = marker.end()
    append_narration(text[cursor:])
    if not narration:
        raise EditError("最终稿只有原片标注，请添加需要朗读的解说正文。")
    return narration, originals

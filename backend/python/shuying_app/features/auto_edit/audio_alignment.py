"""Imported narration uses measured word times, never model-generated seconds."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from .contract import EditError, file_digest, local_file, number


SCHEMA = {"type": "OBJECT", "properties": {
    "matchesScript": {"type": "BOOLEAN"}, "reason": {"type": "STRING"},
    "segments": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "id": {"type": "STRING"}, "startWord": {"type": "INTEGER"},
        "endWord": {"type": "INTEGER"}}, "required": ["id", "startWord", "endWord"]}}},
    "required": ["matchesScript", "reason", "segments"]}


def normalized_text(text: str) -> str:
    return "".join(char.casefold() for char in unicodedata.normalize("NFKC", text) if char.isalnum())


def alignment_schema(segments: list[dict], words: list[dict]) -> tuple[dict, list[dict]]:
    # Exact text matches constrain word ownership; substitutions remain for
    # the listening model to verify. No seconds or corrected cuts are inferred.
    script = "".join(normalized_text(segment["text"]) for segment in segments)
    transcript, owners = "", []
    for index, word in enumerate(words):
        text = normalized_text(word["word"])
        transcript += text
        owners.extend([index] * len(text))
    matched = {}
    for match in SequenceMatcher(None, script, transcript, autojunk=False).get_matching_blocks():
        for offset in range(match.size):
            matched[match.a + offset] = owners[match.b + offset]
    anchors, cursor = [], 0
    for segment in segments:
        end = cursor + len(normalized_text(segment["text"]))
        current = [matched[offset] for offset in range(cursor, end) if offset in matched]
        if not current:
            raise EditError("导入配音段落没有可核对的实际字词，不能安全拆段。")
        anchors.append(current)
        cursor = end
    limits = [(0, 0)]
    for left, right in zip(anchors, anchors[1:]):
        lower, upper = max(left) + 1, min(right)
        if lower > upper:
            raise EditError("导入配音的识别词跨越原稿段落，不能安全拆段。")
        limits.append((lower, upper))
    limits.append((len(words), len(words)))
    # Keep one stable item schema. Gemini's structured-output implementation
    # may select the first branch of a large anyOf and repeat its id; exact
    # segment order and the per-boundary ranges are checked by the host below.
    constraints = []
    for index, segment in enumerate(segments):
        constraints.append({"id": segment["id"],
                            "startWord": {"minimum": limits[index][0], "maximum": limits[index][1]},
                            "endWord": {"minimum": limits[index + 1][0], "maximum": limits[index + 1][1]}})
    return SCHEMA, constraints


def transcribe(agent, audio: Path, directory: Path) -> list[dict]:
    runtime = agent.runtime
    if runtime is None:
        raise EditError("导入配音缺少当前安装包的语音识别运行目录。")
    if runtime.name == "r" and runtime.parent.name == "b":
        runner = runtime.parent / "faster_whisper_runner.pyc"
    elif runtime.name == "runtime_local":
        runner = runtime.parent / "faster_whisper_runner.py"
    else:
        raise EditError("导入配音的语音识别运行目录不符合安装布局。")
    runner = local_file(str(runner), "内置语音识别程序")
    python = local_file(str(runtime / "python/python.exe"), "内置语音识别运行程序")
    model = runtime / "deps/vendor/faster_whisper_models/large-v3-turbo"
    for name in ("model.bin", "config.json", "tokenizer.json"):
        local_file(str(model / name), "内置语音识别模型")
    output = directory / "recognized"
    agent.progress("voice", "识别导入配音的实际逐词时间", 0)
    command = [str(python), "-I", "-B", str(runner), "--model", str(model),
               "--file", str(audio), "--language", "auto", "--device", "cpu",
               "--compute-type", "int8", "--threads", "4",
               "--no-condition-on-previous-text", "--output-file", str(output)]
    with (directory / "recognition.log").open("w", encoding="utf-8") as log:
        completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            env={key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "SHUYING_"))},
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    if completed.returncode:
        raise EditError("导入配音的逐词识别没有完成，实际识别记录已保留。")
    payload = json.loads(local_file(str(output.with_suffix(".words.json")), "逐词时间记录").read_text(encoding="utf-8"))
    if payload.get("schema_version") != "faster-whisper-word-timestamps-v1":
        raise EditError("导入配音逐词时间记录版本无效。")
    words = []
    for segment in payload.get("segments", []):
        words.extend(segment.get("words", []))
    return words


def boundaries(agent, segments: list[dict], audio: Path, directory: Path, duration: float) -> list[float]:
    words = transcribe(agent, audio, directory)
    if not words:
        raise EditError("导入配音没有识别到可对应最终稿的字词。")
    previous = 0
    for word in words:
        start, end = number(word.get("start"), "识别字词入点"), number(word.get("end"), "识别字词出点")
        if (not isinstance(word.get("word"), str) or not word["word"].strip()
                or start < previous - 1e-6 or end < start or end > duration + 1e-6):
            raise EditError("导入配音逐词时间无效或重叠，不能安全拆段。")
        previous = end
    agent.progress("voice", "核对最终稿与已识别的字词位置", 0)
    schema, constraints = alignment_schema(segments, words)
    answer = agent.model.generate("audio-alignment",
        "听完整录音并核对最终稿。按已识别words的真实编号关联每个段落，不返回秒数，不按文字长度推算。"
        "允许数字读法等价和识别错别字，但不得漏读、额外正文或乱序；仅确认全部稿一致时matchesScript=true。"
        "startWord包含，endWord不包含。segments顺序/id保留，每段非空，连续完整覆盖全部words。"
        "相邻段的分界必须在前段最后一个词和后段第一个词之间，不能把一个识别词拆给两段。"
        "boundaryConstraints由原稿与实词中的连续相同文字核对得到，每段的编号必须在对应范围内；"
        "禁止把下一段的开头文字分给上一段，或把上一段的结尾文字分给下一段。reason写核对依据。",
        {"duration": duration, "finalScript": segments,
         "boundaryConstraints": constraints,
         "words": [{"index": i, "text": word["word"], "start": word["start"], "end": word["end"]}
                   for i, word in enumerate(words)]}, schema,
        media=[directory / "alignment.m4a"], max_tokens=16384)
    if answer.get("matchesScript") is not True:
        raise EditError("导入配音与最终稿不一致：" + str(answer.get("reason", "未完整对应")))
    rows = answer.get("segments")
    if not isinstance(rows, list) or [row.get("id") for row in rows] != [segment["id"] for segment in segments]:
        raise EditError("导入配音未完整对应最终稿的段落。")
    cuts, cursor = [0.0], 0
    for i, row in enumerate(rows):
        first, end = row.get("startWord"), row.get("endWord")
        if type(first) is not int or type(end) is not int or first != cursor or not first < end <= len(words):
            raise EditError("导入配音的字词对应存在遗漏、重叠或越界。")
        for name, value in (("startWord", first), ("endWord", end)):
            bound = constraints[i][name]
            if not bound["minimum"] <= value <= bound["maximum"]:
                raise EditError("导入配音的段落文字与实词边界不一致，不能安全拆段。")
        if i:
            cut = (float(words[first - 1]["end"]) + float(words[first]["start"])) / 2
            if cut <= cuts[-1] or cut >= duration:
                raise EditError("导入配音的字词边界不能安全拆段。")
            cuts.append(cut)
        cursor = end
    if cursor != len(words):
        raise EditError("导入配音的字词对应未覆盖全部声音。")
    cuts.append(duration)
    (directory / "word-binding.json").write_text(json.dumps({"audioSha256": file_digest(audio),
        "method": "local-word-times-v1", "wordCount": len(words), "segments": rows,
        "boundaries": cuts, "boundaryConstraints": constraints}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cuts

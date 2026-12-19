"""Short, speech-timed captions shared by preview and editable draft delivery."""
from __future__ import annotations

import hashlib
import copy
import json
import math
import re
import unicodedata
from pathlib import Path

from .contract import CAPTION_PRESETS, CAPTION_STYLES, CAPTION_ANIMATIONS, EditError, local_file, number, file_digest
from .storage import read_checkpoint, write_checkpoint, read_json, write_json


MAX_LINE_UNITS = 13
MAX_CAPTION_BATCH_SECONDS = 20
MAX_CAPTION_ALIGNMENT_ATTEMPTS = 3
CAPTION_VERSION = 5
CAPTION_SCHEMA = {"type": "OBJECT", "properties": {"blocks": {"type": "ARRAY", "items": {
    "type": "OBJECT", "properties": {"id": {"type": "STRING"}, "matchesSpeech": {"type": "BOOLEAN"},
    "reason": {"type": "STRING"}, "cues": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "text": {"type": "STRING"}, "startMs": {"type": "INTEGER"}, "endMs": {"type": "INTEGER"}},
        "required": ["text", "startMs", "endMs"]}}}, "required": ["id", "matchesSpeech", "reason", "cues"]}}}, "required": ["blocks"]}


def alignment_schema(blocks: list[dict]) -> dict:
    schema = copy.deepcopy(CAPTION_SCHEMA)
    rows = schema["properties"]["blocks"]
    row_template = rows["items"]
    properties = {}
    for block in blocks:
        row = copy.deepcopy(row_template)
        del row["properties"]["id"]
        row["required"].remove("id")
        times = row["properties"]["cues"]["items"]["properties"]
        times["text"]["enum"] = caption_candidates(block["text"])
        for name in ("startMs", "endMs"):
            times[name].update(minimum=0, maximum=math.floor(block["duration"] * 1000 + 1e-6))
        properties[block["id"]] = row
    schema["properties"]["blocks"] = {"type": "OBJECT", "properties": properties, "required": list(properties)}
    return schema


def line_units(text: str) -> float:
    return sum(1 if unicodedata.east_asian_width(c) in "WF" else .6 for c in text)


def caption_word_char(char: str) -> bool:
    return unicodedata.east_asian_width(char) not in "WF" and (char.isalnum() or char in "'’-")


def caption_candidates(text: str) -> list[str]:
    # Constrain generation to source substrings; the model still chooses
    # semantic boundaries rather than receiving pre-cut Chinese characters.
    candidates = {}
    for clause in split_caption_text(text):
        for start in range(len(clause)):
            if start and caption_word_char(clause[start - 1]) and caption_word_char(clause[start]):
                continue
            width = 0
            for end in range(start + 1, len(clause) + 1):
                width += line_units(clause[end - 1])
                if width > MAX_LINE_UNITS:
                    break
                value = clause[start:end]
                if (not value.strip() or value.lstrip()[0] in "，,。！？!?；;：:"
                        or "\n" in value or "\r" in value):
                    continue
                if end < len(clause) and caption_word_char(clause[end - 1]) and caption_word_char(clause[end]):
                    continue
                if end < len(clause) and clause[end] in "，,。！？!?；;：:":
                    continue
                candidates[value] = None
    if not candidates:
        raise EditError("原文没有可完整保留的单行字幕短句。")
    return list(candidates)


def split_caption_text(text: str) -> list[str]:
    """Supply intact clauses; the listening model chooses within-clause breaks."""
    clauses = re.findall(r"[^，,。！？!?；;：:]+[，,。！？!?；;：:]*|[，,。！？!?；;：:]+", text)
    if not clauses or "".join(clauses) != text:
        raise EditError("字幕断句未完整保留文字。")
    return clauses


def caption_clauses(text: str) -> list[dict]:
    return [{"text": clause, "width": line_units(clause),
             "mustSplit": line_units(clause) > MAX_LINE_UNITS,
             "minimumCues": math.ceil(line_units(clause) / MAX_LINE_UNITS)}
            for clause in split_caption_text(text)]


def validate_caption_breaks(text: str, cues: list[dict]):
    """Check exact coverage/boundaries, without pretending to judge Chinese semantics."""
    if any(not isinstance(cue, dict) or not isinstance(cue.get("text"), str) for cue in cues):
        raise EditError("字幕分句内容无效。")
    if "".join(cue["text"] for cue in cues) != text:
        raise EditError("字幕分句没有完整保留当前文字。")
    boundaries, offset = set(), 0
    for cue in cues:
        value = cue["text"]
        if not value.strip() or value.lstrip()[0] in "，,。！？!?；;：:":
            raise EditError("字幕标点必须跟随实际语句，不能单独显示。")
        offset += len(value)
        boundaries.add(offset)
        if offset < len(text):
            if caption_word_char(text[offset - 1]) and caption_word_char(text[offset]):
                raise EditError("字幕断句拆开了连续单词。")
    offset = 0
    for clause in split_caption_text(text):
        offset += len(clause)
        if offset not in boundaries:
            raise EditError("字幕断句合并了原文标点处的语句边界。")


def normalize_caption_style(value: str | None) -> str:
    return value if value in CAPTION_STYLES else "standard"


def normalize_caption_animation(value: str | None) -> str:
    return value if value in CAPTION_ANIMATIONS else "none"


def caption_settings(output: dict | None) -> tuple[str, str]:
    """Return the effective style and animation for old and preset plans."""
    output = output if isinstance(output, dict) else {}
    preset = output.get("captionPreset")
    if preset in CAPTION_PRESETS and CAPTION_PRESETS[preset]:
        values = CAPTION_PRESETS[preset]
        return values["captionStyle"], values["captionAnimation"]
    return normalize_caption_style(output.get("captionStyle")), normalize_caption_animation(output.get("captionAnimation"))


def caption_style(width: int, height: int, preset: str | None = None) -> dict:
    # Jianying scales its text size relative to canvas width, including
    # portrait projects. Match that same reference in ASS; using the shorter
    # edge makes landscape MP4 captions smaller than the editable draft.
    # Keep the existing 4.2 native size and 13-unit single-line boundary.
    name = normalize_caption_style(preset)
    values = {
        "standard": {"primary": (1.0, 1.0, 1.0), "assPrimary": "&H00FFFFFF", "assOutline": "&H00101010", "assBack": "&H80000000", "bold": 0, "border": 10},
        "emphasis": {"primary": (1.0, .84, .22), "assPrimary": "&H0000D6FF", "assOutline": "&H00101010", "assBack": "&H80000000", "bold": 1, "border": 14},
        "clean": {"primary": (1.0, 1.0, 1.0), "assPrimary": "&H00FFFFFF", "assOutline": "&H00000000", "assBack": "&H00000000", "bold": 1, "border": 5},
    }[name]
    size = max(12, round(width * .032))
    # Reserve one source subtitle row plus half a font of separation. Source
    # pixels stay intact; both delivery formats place narration above this row.
    # This is a stable canvas layout, not detection of arbitrary source text.
    return {"id": name, "fontPixels": size, "draftSize": 4.2,
            "bottomRatio": .08 + 1.5 * size / height,
            "maxLineUnits": MAX_LINE_UNITS, **values}


def caption_text(block: dict) -> str:
    # Original footage already carries the source's own dialogue/subtitle layer.
    # The auto editor must not manufacture a second subtitle stream from the
    # scene label or the extracted source subtitle.  Only narration is rendered
    # on ShuYing's subtitle track.
    return "" if block["kind"] == "original" else block["text"]


def caption_source(block: dict) -> str:
    audio = block.get("audio", {}) if block["kind"] == "narration" else block["shots"]
    value = [CAPTION_VERSION, caption_text(block), block["kind"], audio, round(block["end"] - block["start"], 6)]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def needs_captions(plan: dict) -> bool:
    return any(block.get("captionSource") != caption_source(block) for block in plan["blocks"])


def preserved_block_digest(block: dict) -> str:
    """Existing content/provenance, independent only of its absolute timeline position."""
    def normalized(value):
        if type(value) in (int, float):
            return round(float(value), 9)
        if isinstance(value, dict):
            return {k: normalized(v) for k, v in value.items()}
        return [normalized(v) for v in value] if isinstance(value, list) else value
    content = {k: v for k, v in block.items() if k not in ('start', 'end')}
    content['preservedDuration'] = number(block['end'], '段落结束时间') - number(block['start'], '段落开始时间')
    return hashlib.sha256(json.dumps(normalized(content), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def validate_captions(block: dict, *, preserved: dict | None = None):
    # Only the host's original, unselected block may authorize exact playback of
    # existing cues. This never grants a new captionSource/alignment certificate.
    if preserved is not None:
        if preserved_block_digest(block) != preserved_block_digest(preserved):
            raise EditError('未选中段落的字幕、声音或内容发生变化，不能按原字幕审片。')
    elif block.get('captionSource') != caption_source(block):
        raise EditError("当前文字或声音的字幕尚未对齐，请更新预览。")
    cues = block.get("captions")
    if not isinstance(cues, list) or (caption_text(block) and not cues):
        raise EditError("当前文字或声音的字幕尚未对齐，请更新预览。")
    if block["kind"] == "original":
        # Existing original-block cue data is still validated as provenance for
        # locked review records, but it is never emitted by timed_captions.
        if not cues:
            return
        if preserved is not None and preserved.get("captions") != cues:
            raise EditError("未选中段落的原片字幕记录发生变化，不能按原字幕审片。")
            # Source subtitles are not rendered by this track, so their visual
            # width is intentionally outside the narration cue contract.
        if any(not isinstance(cue, dict) or not isinstance(cue.get("text"), str) for cue in cues):
            raise EditError("原片字幕记录无效。")
        if any(not cue["text"].strip() or "\n" in cue["text"] or "\r" in cue["text"] for cue in cues):
            raise EditError("原片字幕记录无效。")
        previous = 0
        for cue in cues:
            start, end = number(cue.get("start"), "原片字幕开始时间"), number(cue.get("end"), "原片字幕结束时间")
            if start < previous or end <= start or end > block["end"] - block["start"] + .001:
                raise EditError("原片字幕时间无效。")
            previous = end
        return
    if any(not isinstance(cue, dict) or not isinstance(cue.get("text"), str) for cue in cues):
        raise EditError("字幕分句内容无效。")
    if "".join(cue["text"] for cue in cues) != caption_text(block):
        raise EditError("字幕分句没有完整保留当前文字。")
    previous = 0
    for cue in cues:
        start, end = number(cue.get("start"), "字幕开始时间"), number(cue.get("end"), "字幕结束时间")
        if not cue["text"].strip() or "\n" in cue["text"] or "\r" in cue["text"] or line_units(cue["text"]) > MAX_LINE_UNITS:
            raise EditError("字幕没有按单行短句排好，未生成超宽字幕。")
        if start < previous or end <= start or end > block["end"] - block["start"] + .001:
            raise EditError("字幕时间重叠或超出实际声音。")
        previous = end


def _display_captions(block: dict) -> list[dict]:
    """Use one shared display timeline for MP4 and Jianying.

    The cue boundaries returned from the real audio remain stored unchanged.
    When there is a pause between two narration cues, the previous cue stays
    visible until the next cue starts. This removes a visible subtitle hole
    without changing the audio, adding text, or inventing a new timing sample.
    Original footage returns no ShuYing cues at all.
    """
    if block["kind"] == "original":
        return []
    cues = block["captions"]
    displayed = []
    for index, cue in enumerate(cues):
        # The aligned cue times describe the real speech.  The text track is
        # a display projection: keep the first sentence visible from the
        # narration block's first frame and the last sentence through its last
        # frame.  TTS files commonly contain a short leading/trailing pause;
        # exposing that pause as an empty text segment is what makes Jianying
        # look like the subtitles are blinking or breaking apart.
        start = 0.0 if index == 0 else float(cue["start"])
        end = (float(block["end"] - block["start"]) if index == len(cues) - 1
               else max(float(cue["end"]), float(cues[index + 1]["start"])))
        displayed.append({"text": cue["text"], "start": start, "end": end})
    return displayed


def timed_captions(plan: dict, *, preserved_blocks: dict | None = None):
    preserved_blocks = preserved_blocks or {}
    if not set(preserved_blocks).issubset({b['id'] for b in plan['blocks']}):
        raise EditError('未选中字幕基线不属于当前计划。')
    # A plan boundary can move by one or two video frames after the planner
    # converts audio seconds to the output frame grid.  That quantization is
    # not a new spoken pause, so the display projection may span it.  Keep the
    # threshold bounded to two frames; larger gaps remain real timeline gaps.
    fps = float(plan.get('output', {}).get('fps', 30) or 30)
    boundary_gap_limit = 2.0 / fps
    displayed = []
    previous_block = None
    for block in plan["blocks"]:
        validate_captions(block, preserved=preserved_blocks.get(block['id']))
        cues = [{**cue, "blockId": block["id"], "start": block["start"] + cue["start"],
                 "end": block["start"] + cue["end"]} for cue in _display_captions(block)]
        # A plan boundary between adjacent narration blocks is a timeline
        # quantization boundary, not a new spoken pause. Keep the previous
        # sentence visible until the next sentence starts. Do not cross an
        # original-footage block: its own burned-in dialogue belongs to the
        # source picture and must remain outside ShuYing's caption track.
        boundary_gap = (float(block["start"]) - float(previous_block["end"])
                        if previous_block is not None else None)
        if (previous_block is not None and previous_block["kind"] == "narration"
                and block["kind"] == "narration" and cues
                and boundary_gap is not None and -1e-6 <= boundary_gap <= boundary_gap_limit + 1e-6
                and displayed and cues[0]["start"] > displayed[-1]["end"]):
            displayed[-1]["end"] = cues[0]["start"]
        displayed.extend(cues)
        previous_block = block
    yield from displayed


def prepare_captions(media, model, plan: dict, directory: Path, *, progress=lambda *args: None) -> dict:
    for block in plan["blocks"]:
        if caption_text(block) == "":
            block.update(captions=[], captionSource=caption_source(block))
    pending = [block for block in plan["blocks"] if block.get("captionSource") != caption_source(block)]
    if not pending:
        list(timed_captions(plan))
        return plan
    if directory.exists():
        if not (getattr(model, 'durable_grounding', False) or (directory / "resume-source.json").is_file() or (directory.parent / "resume-source.json").is_file()):
            raise EditError("字幕目录已有未登记材料，拒绝覆盖。")
    else:
        directory.mkdir(parents=True, exist_ok=False)
    sources = {source["id"]: source for source in plan["sources"]}
    checkpoints = {}
    audio_hashes = {}
    for block in pending:
        if block["kind"] == "narration":
            path = local_file(block["audio"]["path"], "配音")
            start = float(block["audio"].get("in", 0))
        else:
            shot = block["shots"][0]
            path = local_file(sources[shot["sourceId"]]["path"], "原片")
            start = shot["in"]
        if path not in audio_hashes:
            audio_hashes[path] = file_digest(path)
        identity = {"version": CAPTION_VERSION, "id": block["id"], "text": caption_text(block),
                    "kind": block["kind"], "audioSha256": audio_hashes[path], "in": start,
                    "duration": block["end"] - block["start"], "lineUnits": MAX_LINE_UNITS,
                    "model": getattr(model, "model", None)}
        record = directory / ("aligned-" + hashlib.sha256(block["id"].encode("utf-8")).hexdigest() + ".json")
        checkpoints[block["id"]] = (record, identity)
        cues = read_checkpoint(record, identity)
        if cues is not None:
            # The audio bytes, words and timing have been verified. Rebind the
            # path-dependent certificate to this new job's copied audio path.
            candidate = dict(block, captions=cues, captionSource=caption_source(block))
            validate_captions(candidate)
            block.update(captions=cues, captionSource=candidate["captionSource"])
    pending = [block for block in pending if block.get("captionSource") != caption_source(block)]
    saved_file = directory / "captions.json"
    batch, attachments, seconds = [], [], 0
    validation_file = directory / "alignment-validation.json"
    validation_attempts = read_json(validation_file) if validation_file.is_file() else []
    if not isinstance(validation_attempts, list):
        raise EditError("已保存的字幕审核记录无效，原记录已保留。")

    def save_validation():
        write_json(validation_file, validation_attempts)

    def save_completed():
        write_json(saved_file, [{key: block[key] for key in ("id", "text", "captionSource", "captions")}
                                for block in plan["blocks"]
                                if block.get("captionSource") == caption_source(block)])

    def align_batch():
        instruction = "听每个附件的实际声音，同时完成语义分句与声音时间对齐。每个 block 的 clauses 是原文标点边界，必须保留，不能跨 clause 合并字幕。clauses[].width、mustSplit、minimumCues由程序精确计算：mustSplit=true的原句禁止整句返回，必须至少拆成minimumCues条，每条仍不得超宽。长 clause 按完整词语、短语及实际停顿拆成单行短句，不按字数均分，不拆开中文词语或连续外文单词；不能把标点独立成句。返回每条 cue 的 text/startMs/endMs，所有 text 按顺序拼接必须逐字等于 block.text，包括原有空格和标点，禁止改写、省略、添加换行。每条宽度不能超过 maxLineUnits，widthUnits 列出原文各字符的实际显示宽度，按每句字符累加检查。每个附件独立从 0 毫秒计时，不能累加其他附件时长。startMs/endMs 是这小句在对应声音里的实际起止整数毫秒，不按字数比例估算；必须满足 0 <= startMs < endMs <= durationMs，相邻字幕不可重叠。duration是声音附件实测秒数，durationMs是该声音范围内可用的最大整数毫秒，禁止将秒数四舍五入成超出durationMs的数字。narration 必须与实际朗读一致，数字读法可以等价；original 允许忠实的中文字幕翻译。matchesSpeech 只在实际声音确实对应所给文字时为 true。"
        for attempt in range(1, MAX_CAPTION_ALIGNMENT_ATTEMPTS + 1):
            step = {'request_step': {'batchIds': [item['id'] for item in batch], 'attempt': attempt}} if getattr(model, 'durable_grounding', False) else {}
            answer = model.generate("caption-alignment", instruction, {"blocks": batch, "maxLineUnits": MAX_LINE_UNITS}, alignment_schema(batch), media=attachments, max_tokens=16384, **step)
            validation = {"blocks": [item["id"] for item in batch], "attempt": attempt,
                          "modelCall": getattr(model, "calls", None), "status": "validating"}
            validation_attempts.append(validation)
            try:
                rows = answer.get("blocks")
                if not isinstance(rows, dict) or set(rows) != {item["id"] for item in batch} or any(not isinstance(row, dict) for row in rows.values()):
                    raise EditError("字幕没有完整对应本次声音片段。")
                updates = []
                for item in batch:
                    row = rows[item["id"]]
                    if row.get("matchesSpeech") is not True:
                        raise EditError("字幕与声音未对应：" + str(row.get("reason", "需要检查实际朗读")))
                    block = next(block for block in pending if block["id"] == item["id"])
                    cues = row.get("cues")
                    if not isinstance(cues, list) or not cues:
                        raise EditError("字幕时间没有逐句对应实际文字。")
                    validate_caption_breaks(item["text"], cues)
                    if any(type(cue.get(name)) is not int for cue in cues for name in ("startMs", "endMs")):
                        raise EditError("字幕时间必须使用整数毫秒。")
                    if any(not 0 <= cue["startMs"] < cue["endMs"] <= item["durationMs"] for cue in cues):
                        raise EditError("字幕时间超出实际声音附件。")
                    candidate = dict(block, captions=[{"text": cue["text"], "start": cue["startMs"] / 1000,
                                                        "end": cue["endMs"] / 1000} for cue in cues], captionSource=caption_source(block))
                    validate_captions(candidate)
                    updates.append((block, candidate))
            except EditError as error:
                validation.update(status="rejected", errorType=type(error).__name__,
                                  retrying=attempt < MAX_CAPTION_ALIGNMENT_ATTEMPTS)
                save_validation()
                if attempt == MAX_CAPTION_ALIGNMENT_ATTEMPTS:
                    raise
                progress("planning", f"字幕返回未通过完整校验 · 原批次重新核对 {attempt + 1} / {MAX_CAPTION_ALIGNMENT_ATTEMPTS}",
                         index / len(pending))
                continue
            for block, candidate in updates:
                record, identity = checkpoints[block["id"]]
                write_checkpoint(record, identity, candidate["captions"])
                block.update(captions=candidate["captions"], captionSource=candidate["captionSource"])
            # Persist immediately after the whole batch passes validation. A
            # later provider failure must not force already accepted batches to
            # be paid for again on resume.
            save_completed()
            validation["status"] = "accepted"
            save_validation()
            return

    for index, block in enumerate(pending):
        duration = block["end"] - block["start"]
        if batch and seconds + duration > MAX_CAPTION_BATCH_SECONDS:
            align_batch()
            batch, attachments, seconds = [], [], 0
        progress("planning", f"按实际声音排字幕 · {index + 1} / {len(pending)}", index / len(pending))
        if block["kind"] == "narration":
            audio = block["audio"]
            path, start = local_file(audio["path"], "配音"), float(audio.get("in", 0))
        else:
            shot = block["shots"][0]
            path, start = local_file(sources[shot["sourceId"]]["path"], "原片"), shot["in"]
        if getattr(model, 'durable_grounding', False):
            proxy = model.prepare_caption_audio(media, path, directory, block['id'], start, duration)
        else:
            proxy = directory / f"caption-{index:04}.m4a"
            media.ff("-ss", str(start), "-i", path, "-map", "0:a:0", "-t", str(duration), "-vn", "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", "64k", proxy)
        attachment = media.probe(proxy)
        if not attachment["audio"]:
            raise EditError("字幕对齐附件没有实际声音。")
        duration = min(duration, attachment["duration"])
        batch.append({"id": block["id"], "text": caption_text(block), "kind": block["kind"], "duration": duration,
                      "durationMs": math.floor(duration * 1000 + 1e-6), "file": proxy.name,
                      "clauses": caption_clauses(caption_text(block)),
                      "widthUnits": {char: line_units(char) for char in dict.fromkeys(caption_text(block))}})
        attachments.append(proxy)
        seconds += duration
    if batch:
        align_batch()
    save_completed()
    return plan

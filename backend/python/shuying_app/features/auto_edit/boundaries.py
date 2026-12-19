"""Audition original speech with surrounding real audio before committing cut points."""
from __future__ import annotations

import math
from pathlib import Path

from .contract import EditError, file_digest, number
from .evidence import obj, array, STRING


SCHEMA = obj({"events": array(obj({"id": STRING, "start": {"type": "NUMBER"}, "end": {"type": "NUMBER"},
                                  "complete": {"type": "BOOLEAN"},
                                  "reason": {"type": "STRING", "description": "每项都必须填写非空的实际听审依据，包括 complete=true 的项目：说明目标语句的完整性和起止切点依据；不完整时指出缺失。"}}))})


def refine_original_boundaries(agent, sources, scenes, directory, fps=30):
    """Video analysis locates the event; this normal stage resolves audible endpoints."""
    by_source = {source["id"]: source for source in sources}
    pending, attachments, seconds = [], [], 0

    def align():
        if not pending:
            return
        answer = agent.model.generate("original-boundaries", "逐一试听附带的原片音频，每个附件包含候选对白及其前后声音。视觉分析的起止只用于定位，不能照抄。核对 speech 所述的整个语句是否完整：开头不能从半个字开始，结束必须包含最后音节、轻辅音和自然收尾，不把下一句话切进来。quietPauses 是真实音频测出的安静区，只用来定位切点，不是所有停顿都是句尾；词间短停顿不能当整句结束。有音乐/环境声时以听见的对白为准，不声称音频安静。start/end 为本附件内的秒数，落在说话前后合适的停顿内，留自然停顿，不紧贴最后一个发声音节。若当前上下文确实没有完整的目标语句，complete=false 并说明；不能通过删掉半句宣称完整。不能修改或杜撰台词。按 events 顺序返回全部 id。", {
            "events": [item[1] for item in pending],
            "reviewRequirement": "每项无论 complete=true 还是 false，都必须填写非空 reason，说明实际听到的目标语句是否完整、为何采用这两个切点；不能只写通过或省略理由。"}, SCHEMA, media=attachments, max_tokens=12288)
        rows = answer.get("events")
        if (not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows)
                or [row.get("id") for row in rows] != [item[0]["id"] for item in pending]):
            raise EditError("原片对白边界核对没有覆盖全部候选。")
        for row, (scene, request, offset), attachment in zip(rows, pending, attachments):
            a, b = number(row.get("start"), "对白起点"), number(row.get("end"), "对白终点")
            if b <= a or b > request["duration"] + 1 / fps:
                raise EditError("对白起止位置超出实际试听音频。")
            if type(row.get("complete")) is not bool:
                raise EditError("原片对白核对缺少明确的完整性判断。")
            if not isinstance(row.get("reason"), str) or not row["reason"].strip():
                raise EditError("原片对白核对缺少实际听审依据，尚不能确认切点。")
            if b <= request["proposedStart"] or a >= request["proposedEnd"]:
                raise EditError("原片边界核对选到了另一段对白。")
            first, last = offset + a, offset + b
            if scene.get("eventType") in ("action", "emotion"):
                first, last = min(first, scene["start"]), max(last, scene["end"])
            last_frame = min(math.ceil(last * fps - 1e-6), math.floor(by_source[scene["sourceId"]]["duration"] * fps + 1e-6))
            first_frame = math.floor(first * fps + 1e-6)
            scene.update(start=first_frame / fps, end=last_frame / fps,
                         startFrame=first_frame, endFrame=last_frame,
                         complete=row["complete"], boundaryEvidence={"file": str(attachment.relative_to(directory)), "reason": row["reason"],
                                                                   "audioSha256": file_digest(attachment),
                                                                   "audioOffset": offset, "fps": fps,
                                                                   "range": [first_frame, last_frame],
                                                                   "quietPauses": request["quietPauses"],
                                                                   "proposedRange": [offset + request["proposedStart"], offset + request["proposedEnd"]]})

    for scene in scenes:
        if scene.get("kind") != "original" or not scene.get("complete") or not scene.get("speech", "").strip():
            continue
        source = by_source[scene["sourceId"]]
        if not source["audio"]:
            raise EditError("对白候选没有真实音频。")
        offset = max(0, scene["start"] - 1.5)
        length = min(source["duration"], scene["end"] + 1.5) - offset
        if pending and seconds + length > 75:
            align()
            pending, attachments, seconds = [], [], 0
        directory.mkdir(parents=True, exist_ok=True)
        audio = directory / f"{scene['id']}.wav"
        if getattr(agent.model, 'durable_grounding', False):
            compressed, pauses = agent.model.prepare_original_audio(agent.media, Path(source['path']), audio, offset, length)
        else:
            agent.media.audio_clip(Path(source["path"]), audio, offset, length)
            pauses = agent.media.silences(audio, audio.with_suffix(".pauses.txt"), noise_db=-35, minimum=.2)
            compressed = audio.with_suffix(".m4a")
            agent.media.ff("-i", audio, "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", "96k", compressed)
        pending.append((scene, {"id": scene["id"], "file": compressed.name, "duration": length,
                              "speech": scene["speech"], "proposedStart": scene["start"] - offset,
                              "proposedEnd": scene["end"] - offset, "quietPauses": pauses}, offset))
        attachments.append(compressed)
        seconds += length
    align()

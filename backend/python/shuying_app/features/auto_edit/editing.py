"""Explicit project edits. Local operations never rematch another block implicitly."""
from __future__ import annotations

import copy
import math
from pathlib import Path

from .agent import EditingAgent
from .contract import EditError, file_digest, local_file, validate_plan, shot_duration


def edit_plan(agent: EditingAgent, action: str, payload: dict, directory: Path, reference: Path | None = None):
    if action not in ("rematch", "rematch_batch"):
        return _edit_plan(agent, action, payload, directory, reference)
    from .storage import read_checkpoint, write_checkpoint
    identity = {"action": action, "payload": payload}
    checkpoint = directory / "edit-input.json"
    if directory.exists():
        if read_checkpoint(checkpoint, identity) is None:
            raise EditError("换镜材料缺少完整输入记录，原材料已保留，请新建任务。")
    else:
        directory.mkdir(parents=True, exist_ok=False)
        write_checkpoint(checkpoint, identity, {"bound": True})
    previous = getattr(agent, "grounding_directory", None)
    agent.grounding_directory = directory / "grounding-evidence"
    try:
        return _edit_plan(agent, action, payload, directory, reference)
    finally:
        if previous is None:
            del agent.grounding_directory
        else:
            agent.grounding_directory = previous


def _edit_plan(agent: EditingAgent, action: str, payload: dict, directory: Path, reference: Path | None = None):
    plan = validate_plan(payload.get("plan"))
    if action == "replace_batch":
        block_ids = payload.get("blockIds")
        find_text, replace_text = payload.get("find"), payload.get("replace")
        if not isinstance(block_ids, list) or not block_ids or any(not isinstance(item, str) or not item for item in block_ids):
            raise EditError("请选择至少一个解说段落。")
        if len(set(block_ids)) != len(block_ids):
            raise EditError("批量替换的段落不能重复选择。")
        if not isinstance(find_text, str) or not find_text.strip():
            raise EditError("请输入要查找的文案。")
        if not isinstance(replace_text, str) or not replace_text.strip():
            raise EditError("请输入替换后的文案。")
        selected = [block for block in plan["blocks"] if block["id"] in block_ids]
        if len(selected) != len(block_ids):
            raise EditError("批量替换包含不存在的段落。")
        if any(block["kind"] != "narration" for block in selected):
            raise EditError("批量替换只能选择解说段落，原声对白不能用文案替换。")
        changed = 0
        for block in selected:
            if find_text not in block["text"]:
                continue
            if "pictureText" not in block:
                block["pictureText"] = block["text"]
            block["text"] = block["text"].replace(find_text, replace_text)
            block["needsRedub"] = True
            block["manual"] = True
            block.pop("captions", None)
            block.pop("captionSource", None)
            changed += 1
        if not changed:
            raise EditError("所选解说段没有找到要替换的文案。")
        plan["previewStale"] = True
        plan.pop("sequenceReview", None)
        return validate_plan(plan)
    if action == "rematch_batch":
        block_ids = payload.get("blockIds")
        if not isinstance(block_ids, list) or not block_ids or any(not isinstance(item, str) or not item for item in block_ids):
            raise EditError("请选择至少一个解说段落。")
        if len(set(block_ids)) != len(block_ids):
            raise EditError("批量换镜的段落不能重复选择。")
        selected = [block for block in plan["blocks"] if block["id"] in block_ids]
        if len(selected) != len(block_ids):
            raise EditError("批量换镜包含不存在的段落。")
        if any(block["kind"] != "narration" for block in selected):
            raise EditError("批量换镜只能选择解说段落，原声片段请保留原片对白。")
        if any(block.get("needsRedub") for block in selected):
            raise EditError("所选段落有文案尚未完成配音，不能按旧声音换镜。")
        scenes = plan.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise EditError("这个项目没有原片分析记录，请先完成一次自动剪辑。")
        for source in plan["sources"]:
            path = local_file(source["path"], "原片")
            if source.get("sha256") != file_digest(path):
                raise EditError("原片内容已变化，需要重新分析后再匹配镜头。")
        fps = plan.get("output", {}).get("fps", 30)
        segments = []
        durations = {}
        for block in selected:
            audio_path = local_file(block.get("audio", {}).get("path"), "当前配音")
            duration = math.ceil(agent.media.probe(audio_path)["duration"] * fps - 1e-6) / fps
            durations[block["id"]] = duration
            segments.append({"id": block["id"], "text": block["text"], "duration": duration,
                             "path": str(audio_path), "captions": copy.deepcopy(block.get("captions", []))})
        agent.model.verify_model()
        agent.progress("planning", f"为所选 {len(selected)} 段重新选择镜头", 0)
        composition = agent.compose(segments, scenes, "none", 0, fps, sources=plan["sources"],
                                    timeline=plan["blocks"], output=plan["output"])
        choices = {block["id"]: block for block in composition["blocks"]}
        if set(choices) != set(block_ids):
            raise EditError("批量换镜结果没有完整对应所选段落。")
        selected_indices = {block["id"]: index for index, block in enumerate(plan["blocks"])}
        for block in selected:
            choice = choices[block["id"]]
            delta = durations[block["id"]] - (block["end"] - block["start"])
            block.update(shots=choice["shots"], editingSkills=choice["editingSkills"],
                         captions=choice["captions"], captionSource=choice["captionSource"],
                         end=block["start"] + durations[block["id"]], pictureText=block["text"],
                         needsTiming=False)
            index = selected_indices[block["id"]]
            for later in plan["blocks"][index + 1:]:
                later["start"] += delta
                later["end"] += delta
        from .sequence_review import verify_binding
        verify_binding(plan, composition["sequenceReview"])
        plan.update(sequenceReview=composition["sequenceReview"], previewPath=composition["sequenceReview"]["previewPath"])
        return validate_plan(plan)
    if action == "redub_batch":
        block_ids = payload.get("blockIds")
        if not isinstance(block_ids, list) or not block_ids or any(not isinstance(item, str) or not item for item in block_ids):
            raise EditError("请选择至少一个解说段落。")
        if len(set(block_ids)) != len(block_ids):
            raise EditError("批量重配音的段落不能重复选择。")
        selected = [block for block in plan["blocks"] if block["id"] in block_ids]
        if len(selected) != len(block_ids):
            raise EditError("批量重配音包含不存在的段落。")
        if any(block["kind"] != "narration" for block in selected):
            raise EditError("批量重配音只能选择解说段落，原声片段请保留原片声音。")
        directory.mkdir(parents=True, exist_ok=False)
        fps = plan.get("output", {}).get("fps", 30)
        voices = agent.synthesize(
            [{"id": block["id"], "text": block["text"]} for block in selected],
            local_file(str(reference), "参考声音"),
            directory / "voice",
        )
        by_id = {voice["id"]: voice for voice in voices}
        if set(by_id) != set(block_ids):
            raise EditError("批量配音结果没有完整对应所选段落。")
        for block in selected:
            voice = by_id[block["id"]]
            block["audio"] = {"path": voice["path"], "duration": voice["duration"]}
            block["needsRedub"] = False
            block["needsTiming"] = abs(voice["duration"] - (block["end"] - block["start"])) > 1 / fps + .02
        plan["previewStale"] = True
        plan.pop("sequenceReview", None)
        return validate_plan(plan)
    index = next((i for i, block in enumerate(plan["blocks"]) if block["id"] == payload.get("blockId")), None)
    if index is None:
        raise EditError("请选择要修改的段落。")
    block = plan["blocks"][index]
    if block["kind"] != "narration":
        raise EditError("原声片段直接使用原片对白，请通过更换镜头调整。")
    if action != "rematch":
        directory.mkdir(parents=True, exist_ok=False)
    fps = plan.get("output", {}).get("fps", 30)
    if action == "redub":
        voice = agent.synthesize([{"id": block["id"], "text": block["text"]}], local_file(str(reference), "参考声音"), directory / "voice")[0]
        block["audio"] = {"path": voice["path"], "duration": voice["duration"]}
        block["needsRedub"] = False
        block["needsTiming"] = abs(voice["duration"] - (block["end"] - block["start"])) > 1 / fps + .02
        # Shots and all other blocks are intentionally untouched, even if the new voice is longer.
    elif action == "rematch":
        if block.get("needsRedub"):
            raise EditError("请先完成当前文字的配音，再按实际语意换镜头。")
        scenes = plan.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise EditError("这个项目没有原片分析记录，请先完成一次自动剪辑。")
        for source in plan["sources"]:
            path = local_file(source["path"], "原片")
            if source.get("sha256") != file_digest(path):
                raise EditError("原片内容已变化，需要重新分析后再匹配镜头。")
        audio_path = local_file(block.get("audio", {}).get("path"), "当前配音")
        duration = math.ceil(agent.media.probe(audio_path)["duration"] * fps - 1e-6) / fps
        delta = duration - (block["end"] - block["start"])
        # This explicit action chooses new pictures for the actual voice. It need
        # not first stretch old shots that may have no unused source remaining.
        # All edits stay in validate_plan's private copy until composition succeeds.
        selected = copy.deepcopy(block)
        selected["end"] = selected["start"] + duration
        agent.model.verify_model()
        agent.progress("planning", "为当前段落重新选择镜头", 0)
        from .captions import prepare_captions
        prepare_captions(agent.media, agent.model, {"sources": plan["sources"], "blocks": [selected]}, directory / "captions", progress=agent.progress)
        composition = agent.compose([{"id": block["id"], "text": block["text"], "duration": duration, "path": str(audio_path), "captions": selected["captions"]}], scenes, "none", 0, fps, sources=plan["sources"], timeline=plan["blocks"], output=plan["output"])
        choice = composition["blocks"][0]
        block["shots"] = choice["shots"]
        block["editingSkills"] = choice["editingSkills"]
        block["captions"] = choice["captions"]
        block['captionSource'] = choice['captionSource']
        block['end'] = selected['end']
        block["pictureText"] = block["text"]
        block["needsTiming"] = False
        for later in plan["blocks"][index + 1:]:
            later["start"] += delta
            later["end"] += delta
        from .sequence_review import verify_binding
        verify_binding(plan, composition["sequenceReview"])
        plan.update(sequenceReview=composition["sequenceReview"], previewPath=composition["sequenceReview"]["previewPath"])
    elif action == "retime":
        if block.get("needsRedub"):
            raise EditError("请先按当前文字生成配音。")
        path = local_file(block.get("audio", {}).get("path"), "当前配音")
        duration = math.ceil(agent.media.probe(path)["duration"] * fps - 1e-6) / fps
        remaining, adjusted = round(duration * fps), []
        sources = {source["id"]: source for source in plan["sources"]}
        for shot in block["shots"]:
            if remaining <= 0:
                break
            speed = (shot["out"] - shot["in"]) / shot_duration(shot)
            frames = min(remaining, round(shot_duration(shot) * fps))
            shot["out"] = shot["in"] + frames / fps * speed
            shot["duration"] = frames / fps
            adjusted.append(shot)
            remaining -= frames
        if remaining:
            if not adjusted:
                raise EditError("请先给当前段落添加镜头。")
            last = adjusted[-1]
            source = sources[last["sourceId"]]
            limit = agent.media.probe(local_file(source["path"], "原片"))["duration"]
            evidence = next((scene for scene in plan.get("scenes", []) if scene["id"] == last.get("evidenceId")), None)
            if evidence:
                limit = min(limit, evidence["end"])
            if "evidenceEnd" in last:
                limit = min(limit, last["evidenceEnd"])
            from .edit_context import extension_limit
            limit = extension_limit(plan, block["id"], last, limit)
            speed = (last["out"] - last["in"]) / shot_duration(last)
            wanted_end = last["out"] + remaining / fps * speed
            if wanted_end > limit + 1e-6:
                raise EditError("新配音比当前镜头长，已没有足够的后续画面，请先添加或更换镜头。")
            last["out"] = wanted_end
            last["duration"] += remaining / fps
        delta = duration - (block["end"] - block["start"])
        block.update(shots=adjusted, end=block["start"] + duration, needsTiming=False)
        for later in plan["blocks"][index + 1:]:
            later["start"] += delta
            later["end"] += delta
    else:
        raise EditError("不支持这个段落编辑操作。")
    plan["previewStale"] = action != "rematch"
    if action != "rematch":
        plan.pop("sequenceReview", None)
    return validate_plan(plan)

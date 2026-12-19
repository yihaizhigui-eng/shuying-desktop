"""Visible subjects and continuous original dialogue are different evidence units."""
from __future__ import annotations

import json
import math
import re
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from .contract import EditError, number, file_digest
from .preferences import normalize_preferences, prompt_preferences
from .storage import read_checkpoint, write_checkpoint, write_json


def obj(properties):
    return {"type": "OBJECT", "properties": properties, "required": list(properties)}


def array(item):
    return {"type": "ARRAY", "items": item}


STRING, INTEGER = {"type": "STRING"}, {"type": "INTEGER"}
CONFIDENCE = {"type": "NUMBER", "minimum": 0, "maximum": 1,
              "description": "可信度使用0到1的小数，不使用0到100的百分数。"}
ACTION_OBSERVATION = obj({
    "subject": STRING,
    "kind": {"type": "STRING", "enum": ["state", "transition", "unknown"]},
    "stateBefore": STRING,
    "stateAfter": STRING,
    "change": STRING,
    "certainty": {"type": "STRING", "enum": ["observed", "approximate", "uncertain"]},
    "observation": STRING,
    "uncertainty": STRING,
})
# Scene analysis is an index pass over sampled anchors.  It is not the
# source-bound continuous review that can prove an action transition.  Keep
# this wire contract deliberately conservative so a coarse index can never
# promote a guessed transition to a confirmed fact.
SCENE_ACTION_OBSERVATION = obj({
    "subject": STRING,
    "kind": {"type": "STRING", "enum": ["state", "transition", "unknown"]},
    "stateBefore": STRING,
    "stateAfter": STRING,
    "change": STRING,
    "certainty": {"type": "STRING", "enum": ["approximate", "uncertain"]},
    "observation": STRING,
    "uncertainty": STRING,
})
BEAT = obj({"startFrame": INTEGER, "visibleSubjects": array(STRING),
            "location": STRING, "actionObservation": SCENE_ACTION_OBSERVATION,
            "visualForm": {**STRING, "description": "该范围实际机位、景别、空间构图、整体颜色与光照、有时序依据的运镜和变化；无法确认的部分写未知与限制。"},
            "heardSpeaker": STRING, "confidence": CONFIDENCE})
ORIGINAL = obj({"startFrame": INTEGER, "endFrame": INTEGER, "speech": STRING, "subtitle": STRING,
                "speaker": STRING, "eventType": {"type": "STRING", "enum": ["dialogue", "action", "emotion"]},
                "purpose": STRING, "complete": {"type": "BOOLEAN"}, "confidence": CONFIDENCE})
# Canonical persisted observations retain software-owned scene IDs. Wire
# positions are bound before this unchanged domain contract is validated;
# completed same-contract groups can be revalidated without new model calls.
SCHEMA = obj({"scenes": array(obj({"id": STRING, "beats": array(BEAT)})), "originals": array(ORIGINAL)})


def scene_schema(interval_count):
    """Fix one output position per requested interval, with no generated ID."""
    if type(interval_count) is not int or not 0 < interval_count <= MAX_VISUAL_ANCHORS:
        raise EditError("画面分析请求的镜头数量无效。")
    return obj({"scenes": {**array(obj({"beats": array(BEAT)})),
                           "minItems": interval_count, "maxItems": interval_count},
                "originals": array(ORIGINAL)})


def bind_scene_positions(answer, intervals):
    """Project validated wire positions; never repair a model's identity list."""
    if not isinstance(answer, dict) or set(answer) != {"scenes", "originals"}:
        raise EditError("人物画面分析返回结构无效。")
    rows = answer["scenes"]
    if not isinstance(rows, list) or len(rows) != len(intervals):
        raise EditError("人物画面分析没有覆盖全部原片镜头。")
    if any(not isinstance(row, dict) or set(row) != {"beats"} for row in rows):
        raise EditError("人物画面分析必须使用固定镜头位置，不能自行填写编号。")
    return {"scenes": [{"id": interval["id"], "beats": row["beats"]}
                       for row, interval in zip(rows, intervals)],
            "originals": answer["originals"]}

# Gemini samples the video; supplemental anchors cover each optical interval
# within a bounded attachment budget. This is not a provider safety limit.
MAX_VISUAL_ANCHORS = 35
# A shared integer boundary changes the observed range. Old ceil/floor
# checkpoints must not acquire facts about previously omitted frames.
SCENE_ANALYSIS_CONTRACT = 4


def _legacy_action_observation(beat):
    """Keep old synthetic receipts readable without treating their prose as fact.

    Old checkpoints are rejected by the contract identity above. This adapter is
    only for already-running compatibility fixtures and old wire doubles; the
    legacy sentence is retained for display but is never used as downstream
    evidence.
    """
    action = beat.get("action")
    if not isinstance(action, str):
        return None
    subject = beat.get("visibleSubjects", [""])
    subject = subject[0] if isinstance(subject, list) and subject and isinstance(subject[0], str) else ""
    return {
        "subject": subject,
        "kind": "unknown",
        "stateBefore": "",
        "stateAfter": "",
        "change": "",
        "certainty": "uncertain",
        "observation": "",
        "uncertainty": "旧格式只有自由动作句，缺少可核对的前后状态和帧间限制。",
    }


def _action_display(observation):
    """Generate the compatibility label from validated structured fields."""
    if observation["observation"].strip():
        return observation["observation"]
    if observation["certainty"] == "uncertain":
        return "动作未确认"
    return observation["change"] or observation["stateAfter"] or "状态已记录"


def _validate_action_observation(observation):
    if not isinstance(observation, dict) or set(observation) != set(ACTION_OBSERVATION["properties"]):
        raise EditError("原片动作观察缺少结构化字段。")
    if any(not isinstance(observation[key], str) for key in ACTION_OBSERVATION["properties"] if key != "kind"):
        raise EditError("原片动作观察字段类型无效。")
    if observation["kind"] not in ("state", "transition", "unknown"):
        raise EditError("原片动作观察类型无效。")
    if observation["certainty"] not in ("observed", "approximate", "uncertain"):
        raise EditError("原片动作观察可信级别无效。")
    if observation["kind"] == "unknown" and observation["certainty"] != "uncertain":
        raise EditError("未知事件必须明确标为不确定。")
    if observation["certainty"] == "observed" and observation["kind"] == "transition" and any(
            not observation[key].strip() for key in ("stateBefore", "stateAfter", "change")):
        raise EditError("已观察动作必须同时保留起始状态、结束状态和实际变化。")
    if observation["certainty"] == "approximate":
        # Approximation is allowed for a visible coarse movement, but an
        # empty/unknown event gives the planner nothing real to inspect and
        # invites it to invent the missing action.  Keep the uncertainty
        # marker while requiring at least one positive, visible observation.
        if observation["kind"] == "unknown":
            raise EditError("近似动作必须先确认存在可见的粗粒度状态或运动。")
        if not observation["subject"].strip():
            raise EditError("近似动作必须标明实际可见主体。")
        if not any(observation[key].strip()
                   for key in ("stateBefore", "stateAfter", "change", "observation")):
            raise EditError("近似动作必须保留至少一条可见状态或运动事实。")
    if observation["certainty"] == "observed":
        # A literal action must be reproducible from the visible subject and
        # both endpoints. A single fluent sentence is exactly the shape that
        # lets a model turn a guess into fact.
        if not observation["subject"].strip():
            raise EditError("已观察动作必须标明实际可见主体。")
        if observation["uncertainty"].strip():
            raise EditError("已观察动作存在限制时必须改为近似或不确定。")
    if observation["certainty"] in ("approximate", "uncertain") and not observation["uncertainty"].strip():
        raise EditError("近似或不确定动作必须写明具体限制。")
    if observation["certainty"] == "observed" and not observation["observation"].strip():
        raise EditError("已观察动作必须保留可见事实。")


def _validate_scene_action_observation(observation):
    """Scene index facts may guide retrieval, never certify a transition."""
    _validate_action_observation(observation)
    if observation["certainty"] == "observed":
        raise EditError("场景初筛只能记录近似或不确定动作，确定动作必须经过连续画面核对。")


def _bounded_anchors(anchors, intervals, limit=MAX_VISUAL_ANCHORS):
    if len(anchors) <= limit:
        return anchors
    if limit < len(intervals):
        raise EditError("画面证据镜头数量超过单次请求可覆盖上限。")
    by_scene = {}
    for anchor in anchors:
        by_scene.setdefault(anchor["sceneId"], []).append(anchor)
    selected = []
    selected_ids = set()
    for interval in intervals:
        candidates = by_scene.get(interval["id"], [])
        if not candidates:
            raise EditError("画面证据缺少对应镜头锚点。")
        target = (interval["startFrame"] + interval["endFrame"]) / 2
        anchor = min(candidates, key=lambda item: abs(item["frame"] - target))
        selected.append(anchor)
        selected_ids.add(id(anchor))
    remaining = [anchor for anchor in anchors if id(anchor) not in selected_ids]
    budget = limit - len(selected)
    if budget:
        if budget == 1:
            selected.append(remaining[len(remaining) // 2])
        else:
            for index in range(budget):
                position = round(index * (len(remaining) - 1) / (budget - 1))
                selected.append(remaining[position])
    order = {id(anchor): index for index, anchor in enumerate(anchors)}
    return sorted(selected, key=lambda item: order[id(item)])


def audio_schema(duration_frames: int):
    """Historical audio-only probe contract, retained for exact receipt replay."""
    event = obj({
        "startFrame": {"type": "INTEGER", "minimum": 0, "maximum": duration_frames},
        "endFrame": {"type": "INTEGER", "minimum": 1, "maximum": duration_frames},
        "speech": STRING, "subtitle": STRING, "speaker": STRING,
        "eventType": {"type": "STRING", "enum": ["dialogue", "action", "emotion"]},
        "purpose": STRING, "complete": {"type": "BOOLEAN"}, "confidence": CONFIDENCE,
    })
    return obj({"originals": array(event)})


def frame_range(row, first, last):
    a, b = row.get("startFrame"), row.get("endFrame")
    if type(a) is not int or type(b) is not int or a < first or b > last or b <= a:
        raise EditError("原片分析返回的时间超出实际镜头范围。")
    return a, b


from .gemini import MAX_CONCURRENT_REQUESTS


def _analyze_source_chunk(agent, source, source_index, chunk_index, directory, preferences,
                          fps, source_hash, preference_prompt):
    """One independently validated durable chunk, with unchanged request/media semantics."""
    result = []
    start, end = chunk_index * 90, min(source["duration"], (chunk_index + 1) * 90)
    chunk_file = directory / f"chunk-{source_index:04}-{chunk_index:04}.json"
    identity = {"contract": SCENE_ANALYSIS_CONTRACT, "sourceId": source["id"], "sourceSha256": source_hash,
                "sourceDuration": source["duration"], "start": start, "end": end, "fps": fps,
                "model": getattr(agent.model, "model", None), "preferences": preferences,
                "schema": SCHEMA, "anchorLimit": MAX_VISUAL_ANCHORS}
    checkpoint = read_checkpoint(chunk_file, identity)
    path = directory / f"source-{source_index}-{chunk_index}.mp4"
    if checkpoint is None:
        cuts = agent.media.video_proxy_silent(Path(source["path"]), path, start, end - start)
        checkpoint = {"cuts": cuts, "groups": []}
    else:
        cuts = checkpoint["cuts"]
    if (not isinstance(cuts, list) or len(cuts) < 2 or cuts[0] != 0
            or abs(cuts[-1] - (end - start)) > .001
            or any(not math.isfinite(x) for x in cuts)
            or any(b <= a for a, b in zip(cuts, cuts[1:]))
            or not isinstance(checkpoint.get("groups"), list)):
        raise EditError("已保存的原片镜头边界无效，不能续用。")
    # scdet prints a rounded decimal timestamp. Quantize each shared
    # cut once; independent ceil/floor would discard its boundary
    # frame on either side. The final outpoint stays inside the
    # attachment's explicitly declared durationFrames.
    frame_cuts = [round(t * fps) for t in cuts[:-1]] + [math.floor(cuts[-1] * fps + 1e-6)]
    intervals = [{"id": f"s-{source_index}-{chunk_index}-{i}", "startFrame": frame_cuts[i],
                  "endFrame": frame_cuts[i + 1]} for i, (a, b) in enumerate(zip(cuts, cuts[1:])) if b - a >= .08]
    if any(item["endFrame"] <= item["startFrame"] for item in intervals):
        raise EditError("原片光学镜头不能映射到有效整数帧范围。")
    anchors, attachments = [], [path]
    for interval in intervals:
        a, b = interval["startFrame"], interval["endFrame"]
        # Long camera takes can change subjects without an optical cut.
        frames = sorted({a + min(3, (b - a) // 4), (a + b) // 2, b - 1, *range(a + 60, b, 60)})
        for frame in frames:
            image = directory / f"{interval['id']}-{frame}.jpg"
            anchors.append({"sceneId": interval["id"], "frame": frame, "file": image.name})
            attachments.append(image)
    duration_frames = math.floor((end - start) * fps + 1e-6)
    instruction = ("只观察静音画面及已绑定 sceneId 的真实图片，不分析也不推断声音。"
        "附件视频由Gemini按其视频处理规则采样；visual anchors 是额外的关键帧证据，每个镜头至少一张，其余帧覆盖全片时间轴。"
        "anchors中的图片按frame和sceneId绑定，不能把少量关键帧说成逐帧检查。" + preference_prompt +
        "全部confidence使用0到1的小数，1表示最高可信度，不使用0到100的百分数。scenes 是固定位置数组，长度必须等于 intervals 数量，每项只返回 beats，不返回 id 或其他镜头编号。scenes 第 i 项只描述 intervals 第 i 项及其 sceneId 绑定的附件，不调换顺序、不省略、不追加。镜头编号由软件按本次 intervals 顺序绑定，不能自行填写。scenes 必须按 intervals 顺序逐一返回：每个光学镜头内部，当画面主体、主要动作或机位/景别/构图/整体颜色/光照/运镜发生可辨变化时拆成不同 beats，不把长范围内不同画面形式合并成一种。每条 beat 只返回 startFrame，第一条必须等于 interval.startFrame，后续 startFrame 是可观察变化的起点；结束帧由工具取下一条 startFrame 或 interval.endFrame，不要用包含末帧的计数方式。采样不能证明逐帧边界，无法精确确认时保留限制。visibleSubjects 只列屏幕实际可见的人/物，写可区分的衣着外观；location 写实际场景地点且区分内外空间。动作必须填写actionObservation：subject只写当前可见主体，kind只能是state、transition或unknown；stateBefore/stateAfter/change只写能从该范围起点、中间和终点画面核对的状态，observation只写中性可见事实。场景初筛的certainty只能使用approximate或uncertain，不能使用observed；它只是检索线索，确定动作必须由带真实帧引用的连续画面核对产生。只要有遮挡、模糊、采样间隔、结果不可见或其他限制，就必须写approximate/uncertain并写清限制。只能确认粗粒度运动时用approximate，不能把手靠近物件写成放入口袋，不能把姿势写成注射、药效、喘息、昏睡原因、心理或意图。不要填写旧的自由action字段。heardSpeaker 固定写未知或画外，绝不以字幕或嘴型猜测说话者。visualForm单独中性登记该范围实际机位、景别、空间构图、整体主色与光照，以及有时序依据的运镜和变化。区分物件颜色与整体画面色调，不将单个物件颜色扩大到整幅画面；不能确认的项目明确写未知及实际观察限制，不根据分析偏好或辅助词编造事实。索引仅是待独立核实的查找线索，不证明任何文案已被画面支持。不要把相邻镜头描述复制过来。originals 是待听审的原声事件定位线索：包括有叙事价值的动作、情绪转变，以及画面可见的人物交流过程。dialogue只表示待核实的交流线索，不表示已经听清声音；speech、subtitle、speaker 必须留空，不以字幕或嘴型编造对白。complete只描述可见过程，不证明声音完整。没有相关过程时返回空数组。所有帧号相对本附件，fps 已给定。originals 的 endFrame 是不包含的出点，必须满足 0 <= startFrame < endFrame <= durationFrames；本附件 durationFrames 已明确给出，不能把视频秒数四舍五入成多一帧。保留动作结束后的自然停顿，但不能超过durationFrames。")
    media_by_name = {path.name: path for path in attachments}
    interval_groups = [intervals[index:index + MAX_VISUAL_ANCHORS]
                       for index in range(0, len(intervals), MAX_VISUAL_ANCHORS)]
    if len(checkpoint["groups"]) > len(interval_groups):
        raise EditError("已保存的原片分析批次超出实际镜头范围。")
    for group_index, interval_group in enumerate(interval_groups):
        group_anchors = [anchor for anchor in anchors if anchor["sceneId"] in {item["id"] for item in interval_group}]
        request_anchors = _bounded_anchors(group_anchors, interval_group)
        request_data = {"intervals": interval_group, "anchors": request_anchors, "fps": fps,
                        "duration": end - start, "durationFrames": duration_frames,
                        "analysisPreferences": preferences}
        request_attachments = [path, *[media_by_name[anchor["file"]] for anchor in request_anchors]]
        completed = group_index < len(checkpoint["groups"])
        if completed:
            answer = checkpoint["groups"][group_index]
        else:
            # A partially completed chunk still needs its real video.
            # Completed groups never re-extract thumbnails or call the
            # provider; only the bounded selected anchors are rendered.
            if not path.is_file():
                actual_cuts = agent.media.video_proxy_silent(Path(source["path"]), path, start, end - start)
                if actual_cuts != cuts:
                    raise EditError("续跑原片的镜头边界发生变化，不能沿用旧分析。")
            for anchor in request_anchors:
                agent.media.thumbnail(Path(source["path"]), media_by_name[anchor["file"]], start + anchor["frame"] / fps)
            raw_answer = agent.model.generate("scene-analysis", instruction, request_data,
                                              scene_schema(len(interval_group)),
                                              media=request_attachments, max_tokens=24576)
            answer = bind_scene_positions(raw_answer, interval_group)
        rows = answer.get("scenes")
        if (not isinstance(rows, list)
                or any(not isinstance(row, dict) or set(row) != {"id", "beats"} for row in rows)
                or [row["id"] for row in rows] != [item["id"] for item in interval_group]):
            raise EditError("人物画面分析没有覆盖全部原片镜头。")
        for row, interval in zip(rows, interval_group):
            beats = row.get("beats")
            if not isinstance(beats, list) or not beats:
                raise EditError("原片镜头缺少人物与动作证据。")
            cursor = interval["startFrame"]
            for index, beat in enumerate(beats):
                ending = beats[index + 1].get("startFrame") if index + 1 < len(beats) else interval["endFrame"]
                a, b = frame_range({**beat, "endFrame": ending}, interval["startFrame"], interval["endFrame"])
                if a != cursor:
                    raise EditError("人物画面证据存在遗漏或重叠。")
                subjects = beat.get("visibleSubjects")
                if "actionObservation" not in beat and "action" in beat:
                    # Legacy wire doubles are accepted only as non-evidence
                    # compatibility data. Their free sentence is never used
                    # to describe or select a shot.
                    beat = {**beat, "actionObservation": _legacy_action_observation(beat)}
                observation = beat.get("actionObservation")
                _validate_scene_action_observation(observation)
                confidence = number(beat.get("confidence"), "画面证据可信度")
                if (not isinstance(subjects, list) or any(not isinstance(s, str) for s in subjects)
                        or not isinstance(beat.get("heardSpeaker"), str) or confidence > 1):
                    raise EditError("人物画面证据结构无效。")
                if not isinstance(beat.get("visualForm"), str) or not beat["visualForm"].strip():
                    raise EditError("原片镜头形式索引缺失或无效，未保存为完成分析。")
                result.append({**beat, "action": _action_display(observation),
                               "structuredObservation": observation,
                               "id": f"{row['id']}-b{index}", "opticalSceneId": row["id"], "kind": "visual",
                               "sourceId": source["id"], "start": start + a / fps, "end": start + b / fps,
                               "description": "、".join(subjects) + "；" + _action_display(observation), "evidenceFile": path.name,
                               "speech": "", "highlight": False})
                cursor = b
            if cursor != interval["endFrame"]:
                raise EditError("人物画面证据没有覆盖镜头末尾。")
        originals = answer.get("originals")
        if not isinstance(originals, list):
            raise EditError("原声候选结构无效。")
        for index, original in enumerate(originals):
            a, b = frame_range(original, 0, duration_frames)
            if (any(not isinstance(original.get(key), str) for key in ("speech", "subtitle", "speaker", "purpose"))
                    or type(original.get("complete")) is not bool
                    or original.get("eventType") not in ("dialogue", "action", "emotion")):
                raise EditError("原声对白证据不完整。")
            confidence = number(original.get("confidence"), "原声证据可信度")
            if confidence > 1:
                raise EditError("原声证据可信度无效。")
            if any(original[key].strip() for key in ("speech", "subtitle", "speaker")):
                raise EditError("静音画面分析不能产生未经听审的对白或说话者。")
            result.append({**original, "id": f"o-{source_index}-{chunk_index}-{group_index}-{index}", "kind": "original", "sourceId": source["id"],
                           "start": start + a / fps, "end": start + b / fps, "highlight": original["complete"],
                           "description": original["purpose"], "evidenceFile": path.name,
                           "audioEvidenceStatus": "unverified"})
        if not completed:
            # All scene and original rows must pass the same validator
            # before this group becomes a durable resume unit.
            checkpoint["groups"].append(answer)
            write_checkpoint(chunk_file, identity, checkpoint)
    return result


def analyze_sources(agent, sources: list[dict], directory: Path, *, preferences=None) -> list[dict]:
    if directory.exists():
        if not ((directory / "resume-source.json").is_file() or (directory.parent / "resume-source.json").is_file()):
            raise EditError("原片分析目录已有未登记材料，拒绝覆盖。")
    else:
        directory.mkdir(parents=True, exist_ok=False)
    preferences = normalize_preferences(preferences)
    preference_prompt = prompt_preferences(preferences)
    tasks = []
    for source_index, source in enumerate(sources):
        fps = number(source.get("fps"), "原片分析帧率")
        if fps <= 0:
            raise EditError("原片分析帧率无效。")
        source_hash = file_digest(Path(source["path"]))
        for chunk_index in range(math.ceil(source["duration"] / 90)):
            tasks.append((source, source_index, chunk_index, fps, source_hash))
    ordered = [None] * len(tasks)
    remaining = iter(enumerate(tasks))
    completed = 0
    agent.progress("analysis", f"核对原片人物与动作 · 已完成 0 / {len(tasks)} 段", 0)
    # Let the executor finish already-running workers before removing any
    # uncheckpointed proxies.  If cleanup runs while a sibling worker is still
    # writing its durable chunk record, it can delete the directory first and
    # turn a resumable partial run into a lost checkpoint.
    try:
        with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_REQUESTS) as pool:
            pending = {}

            def submit_next():
                item = next(remaining, None)
                if item is None:
                    return
                index, (source, source_index, chunk_index, fps, source_hash) = item
                future = pool.submit(_analyze_source_chunk, agent, source, source_index, chunk_index,
                                     directory, preferences, fps, source_hash, preference_prompt)
                pending[future] = index

            try:
                for _ in range(MAX_CONCURRENT_REQUESTS):
                    submit_next()
                while pending:
                    done, _ = wait(pending, return_when=FIRST_COMPLETED)
                    successes, failure = [], None
                    for future in done:
                        try:
                            successes.append((future, future.result()))
                        except BaseException as error:
                            if failure is None:
                                failure = error
                    for future, rows in successes:
                        ordered[pending[future]] = rows
                        completed += 1
                    for future in done:
                        pending.pop(future)
                    if successes:
                        agent.progress("analysis", f"核对原片人物与动作 · 已完成 {completed} / {len(tasks)} 段",
                                       completed / len(tasks))
                    if failure is not None:
                        raise failure
                    for _ in done:
                        submit_next()
            except BaseException:
                for future in pending:
                    future.cancel()
                raise
    except BaseException:
        # The executor has now joined all workers.  Only at this point is it
        # safe to remove a proxy that has no durable checkpoint.
        # A proxy is created before the model output can be validated. If that
        # validation fails, an uncheckpointed proxy is not resumable evidence
        # and must not poison the next run as "unregistered material". Keep
        # proxies that belong to durable chunk checkpoints so a valid partial
        # run can still resume.
        if directory.is_dir():
            for proxy in directory.glob("source-*.mp4"):
                match = re.fullmatch(r"source-(\d+)-(\d+)\.mp4", proxy.name)
                if not match:
                    continue
                source_index, chunk_index = (int(value) for value in match.groups())
                checkpoint = directory / f"chunk-{source_index:04}-{chunk_index:04}.json"
                if not checkpoint.is_file():
                    try:
                        proxy.unlink()
                    except OSError:
                        pass
            if (not any(directory.glob("chunk-*.json"))
                    and not (directory / "resume-source.json").is_file()
                    and not (directory.parent / "resume-source.json").is_file()
                    and not (directory / "scenes.json").is_file()):
                try:
                    directory.rmdir()
                except OSError:
                    pass
        raise
    result = [row for chunk in ordered for row in chunk]
    write_json(directory / "scenes.json", result)
    return result

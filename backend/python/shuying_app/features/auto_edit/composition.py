"""Semantic candidate choice and deterministic timing share a single edit plan."""
from __future__ import annotations

import math
from types import SimpleNamespace

from .contract import EditError
from .evidence import obj, array, STRING, INTEGER
from .planning_prompts import MATCHING, FINALIZE
from .skillbook import route_skills, skill_context


CANDIDATE = obj({"sceneId": STRING, "priority": INTEGER, "role": {"type": "STRING", "enum": ["primary", "context", "reaction"]}, "reason": STRING})
GROUP = obj({"startFrame": INTEGER, "endFrame": INTEGER, "sourceFrames": INTEGER, "subject": STRING, "intent": STRING, "continuityId": STRING,
             "intentRole": {"type": "STRING", "enum": ["primary", "context", "reaction"]}, "candidates": array(CANDIDATE)})
PLAN = obj({"narration": array(obj({"id": STRING, "groups": array(GROUP)}))})
CONTINUITY = """每组还须返回非空 continuityId，标识正在连续呈现的同一次具体事件。
同一行走、入场、操作或同轮交流即使跨组、跨解说段也沿用相同 ID；不能为每组随意新建 ID 来绕过动作顺序。
不同事件、明确的回忆或叙述重新开始使用不同 ID，不把整部影片设为同一个事件。
静态环境全景与物件细节的空间介绍不是连续动作，可用不同 ID 按实际说到的内容组织大小景；不能用此规则让同一人的动作、发言或原声事件倒退。
同一 ID 在同一原片中的已选画面必须按真实过程向前，不倒回之前状态；不同原片的绝对秒数不直接比较。
"""


def compose_blocks(agent, segments, scenes, original_mode, ratio, fps, *, requests=(), sources=(), timeline=(), output=None, preferences=None, opening_original="auto"):
    from .originals import arrange_originals, available_visuals
    from .grounding import ground_narration
    from .edit_context import reserved_ranges
    from .joint_originals import catalog_originals, select_original_candidates
    from .joint_session import run_joint_session

    voices = [{**item, "duration": math.ceil(item["duration"] * fps - 1e-6) / fps} for item in segments]
    if any(not isinstance(v.get("captions"), list) or not v["captions"] for v in voices):
        raise EditError("解说还没有实际语音分句，不能按整段笼统配画面。")
    ground_agent = agent
    if hasattr(agent, 'grounding_directory'):
        from pathlib import Path
        directory = Path(agent.grounding_directory).parent
        if (directory / 'joint-draft-handoff.json').is_file():
            if requests:
                raise EditError("接续草稿不能混入新的固定原声要求。")
            from .joint_handoff import compose_handoff
            return compose_handoff(agent, directory, voices=voices, sources=sources, fps=fps, ratio=ratio,
                automatic=original_mode != "none", timeline=timeline, output=output,
                opening_original=opening_original)
    if hasattr(agent, 'grounding_directory'):
        from .grounding_resume import GroundingModel
        from .contract import file_digest, local_file
        inputs = {"sources": [{**{k: v for k, v in s.items() if k != 'path'},
                              "actualSha256": file_digest(local_file(s['path'], '原片'))} for s in sources],
                  "voices": [{**{k: v for k, v in voice.items() if k != 'path'},
                              "audioSha256": file_digest(local_file(voice['path'], '配音'))} for voice in voices],
                  "scenes": scenes, "fps": fps,
                  "preferences": preferences if preferences is not None else getattr(agent, 'analysis_preferences', None),
                  "timeline": timeline, "requests": requests,
                  "originalPolicy": {"mode": original_mode, "ratio": ratio,
                                     "openingOriginal": opening_original}, "output": output}
        ground_agent = SimpleNamespace(media=agent.media, progress=agent.progress,
            model=GroundingModel(agent.model, agent.grounding_directory, inputs))
    routes = route_skills(ground_agent.model, voices)
    automatic = not requests and original_mode != "none"
    original_candidates = (select_original_candidates(ground_agent, voices, scenes, sources, ratio,
                           opening_original=opening_original) if automatic else [])
    if preferences is None:
        preferences = getattr(agent, "analysis_preferences", None)
    grounding_options = {"timeline": timeline} if timeline else {}
    if preferences is not None:
        grounding_options["preferences"] = preferences
    source_catalog = scenes
    scenes = ground_narration(ground_agent, voices, scenes, routes, sources, fps, **grounding_options)
    fixed = arrange_originals(agent, voices, scenes, original_mode, ratio, fps, requests=requests, sources=sources, opening_original=opening_original) if requests else []
    # Only immutable user/neighbor ranges are removed before joint planning.
    # Automatic originals remain options until exact source cuts are chosen.
    locked = reserved_ranges(timeline, {v["id"] for v in voices}, fps)
    visual = available_visuals(scenes, [*fixed, *locked], fps)
    # An empty initial candidate set still leaves the full lookup catalog.
    # Joint planning must inspect real footage before it can propose any cut;
    # lookup entries and unsupported preliminary checks never become evidence.
    offers = catalog_originals(ground_agent, original_candidates, sources, fps) if automatic else []
    return run_joint_session(ground_agent, voices, visual, offers, fixed, routes, sources, fps, ratio,
                             automatic=automatic, timeline=timeline, output=output, opening_original=opening_original,
                             source_catalog=source_catalog)


def local_coverage_possible(demands, timeline, scenes, capacities, fps):
    from .allocation import feasible_ordered_allocation
    from .edit_context import with_locked_timeline
    joint, indexed, remaining = with_locked_timeline(demands, timeline, scenes, capacities, fps)
    return feasible_ordered_allocation(joint, remaining, indexed) is not None


def picture_options(narration, scenes):
    """Expose the already-validated cue restrictions as explicit timeline ranges."""
    options = []
    for voice in narration:
        cues = voice["speechCues"]
        for key, scene in scenes.items():
            for role in ("primary", "context", "reaction"):
                allowed = {i for support in scene.get("narrationSupport", [])
                           if support["blockId"] == voice["id"] and support["role"] == role for i in support["cueIndices"]}
                ranges = []
                for i in sorted(allowed):
                    start = 0 if i == 0 else cues[i - 1]["endFrame"]
                    end = voice["totalFrames"] if i == len(cues) - 1 else cues[i + 1]["startFrame"]
                    if ranges and start <= ranges[-1]["endFrame"]:
                        ranges[-1]["endFrame"] = max(end, ranges[-1]["endFrame"])
                    else:
                        ranges.append({"startFrame": start, "endFrame": end})
                if ranges:
                    options.append({"blockId": voice["id"], "sceneId": key, "role": role, "targetRanges": ranges,
                                    "availableSourceFrames": scene["endFrame"] - scene["startFrame"]})
    return options


def target_frame_counts(source_frames, total):
    """Apportion an intent's duration while every real cut stays at 0.85–1.15x."""
    # Exact integer bounds: ceil(source / 1.15), floor(source / 0.85).
    from .allocation import target_frame_limits
    lower, upper = target_frame_limits(source_frames)
    if not source_frames or not sum(lower) <= total <= sum(upper):
        raise EditError("这些镜头的实际切口无法在轻微变速范围内覆盖配音，请调整剪辑计划。")
    source_total = sum(source_frames)
    result = [min(high, max(low, frames * total // source_total))
              for frames, low, high in zip(source_frames, lower, upper)]
    remaining = total - sum(result)
    while remaining:
        step = 1 if remaining > 0 else -1
        eligible = [i for i in range(len(result)) if (result[i] < upper[i] if step > 0 else result[i] > lower[i])]
        index = max(eligible, key=lambda i: step * (source_frames[i] * total - result[i] * source_total))
        result[index] += step
        remaining -= step
    return result


def with_original_anchors(demands, placements, scenes, capacities, fps):
    """Interleave whole automatic events as fixed, disjoint source intervals."""
    indexed, remaining, after = dict(scenes), dict(capacities), {}
    valid_positions = {"before-first", *[demand["blockId"] for demand in demands]}
    for index, placement in enumerate(placements):
        event = placement.get("continuityId")
        if not isinstance(event, str) or not event.strip() or placement.get("after") not in valid_positions:
            raise EditError("自动原片没有明确的连续事件或插入位置，无法核对前后动作顺序。")
        scene = placement["scene"]
        first, last = math.ceil(scene["start"] * fps - 1e-6), math.floor(scene["end"] * fps + 1e-6)
        if last <= first:
            raise EditError("自动原片没有可保留的完整画面范围。")
        key = ("original-anchor", index)
        indexed[key] = {"sourceId": scene["sourceId"], "startFrame": first, "endFrame": last}
        remaining[key] = last - first
        after.setdefault(placement["after"], []).append({"blockId": None, "after": placement["after"],
            "continuityId": event, "frames": last - first, "intentRole": "primary",
            "candidates": [{"sceneId": key, "role": "primary"}]})
    joint = list(after.get("before-first", []))
    for index, demand in enumerate(demands):
        joint.append(demand)
        if index == len(demands) - 1 or demands[index + 1]["blockId"] != demand["blockId"]:
            joint.extend(after.get(demand["blockId"], []))
    return joint, indexed, remaining


def semantic_demands(answer, narration, by_id, *, draft=False):
    rows = answer.get("narration")
    if not isinstance(rows, list) or [row.get("id") for row in rows] != [request["id"] for request in narration]:
        raise EditError("逐语意选镜没有保留完整最终稿顺序。")
    demands = []
    for row, request in zip(rows, narration):
        groups = row.get("groups")
        if not isinstance(groups, list) or not groups:
            raise EditError("画面匹配没有规划当前段落的镜头组。")
        cursor = 0
        for index, group in enumerate(groups):
            first, last = group.get("startFrame"), group.get("endFrame")
            if type(first) is not int or type(last) is not int or first != cursor or last <= first or last > request["totalFrames"]:
                raise EditError("镜头组时间没有连续覆盖实际配音。")
            if group.get("intentRole") not in ("primary", "context", "reaction") or not all(isinstance(group.get(k), str) and group[k].strip() for k in ("subject", "intent")):
                raise EditError("镜头组没有明确的主体、用途和衔接依据。")
            candidates = group.get("candidates")
            if not isinstance(candidates, list) or (not candidates and not draft):
                raise EditError("有一处文案没有相符的原片证据，未用错误人物代替。")
            if len({c.get("sceneId") for c in candidates}) != len(candidates):
                raise EditError("同一镜头组的画面候选重复。")
            for candidate in candidates:
                priority = candidate.get("priority")
                if candidate.get("sceneId") not in by_id or type(priority) is not int or not 1 <= priority <= 100 or candidate.get("role") != group["intentRole"] or not isinstance(candidate.get("reason"), str) or not candidate["reason"].strip():
                    raise EditError("镜头候选没有对应当前画面意图的来源与依据。")
                supports = by_id[candidate["sceneId"]].get("narrationSupport")
                if supports is not None and not any(s["blockId"] == row["id"] and s["role"] == group["intentRole"] for s in supports):
                    raise EditError("选镜与实际视频核对的人物、动作或角色不一致。")
                if supports is not None and "speechCues" in request:
                    cue_indices = {i for i, cue in enumerate(request["speechCues"])
                                   if round(cue["start"] * request["fps"]) < last and round(cue["end"] * request["fps"]) > first}
                    supported = {i for s in supports if s["blockId"] == row["id"] and s["role"] == group["intentRole"]
                                 for i in s["cueIndices"]}
                    if not cue_indices <= supported:
                        raise EditError("镜头没有对应当前正在说的短句，未把别处出现过的人物或物体当作匹配。")
            if not isinstance(group.get("continuityId"), str) or not group["continuityId"].strip():
                raise EditError("镜头组没有明确连续事件，无法保证动作先后顺序。")
            source_frames = group.get("sourceFrames", last - first)
            if (type(source_frames) is not int or source_frames < 0 or (source_frames == 0 and (not draft or candidates))
                or (not draft and not .85 <= source_frames / (last - first) <= 1.15)):
                raise EditError("剪辑计划的画面变速超出轻微调整范围。")
            demands.append({**group, "index": index, "blockId": row["id"], "frames": source_frames, "targetFrames": last - first,
                            "candidates": sorted(candidates, key=lambda c: -c["priority"])})
            cursor = last
        if cursor != request["totalFrames"]:
            raise EditError("镜头组没有覆盖当前配音末尾。")
    return demands

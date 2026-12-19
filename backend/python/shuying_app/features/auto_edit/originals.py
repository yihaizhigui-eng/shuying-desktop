"""User-directed excerpts take precedence; otherwise plan real events to the ratio."""
from __future__ import annotations

import math
import re
from bisect import bisect_right

from .contract import EditError
from .evidence import obj, array, STRING


SELECTION = obj({"highlights": array(obj({"requestId": STRING, "after": STRING, "sceneId": STRING, "reason": STRING, "continuityId": STRING,
                                         "priority": {"type": "INTEGER"}}))})
TIMECODE = r"\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?"


def seconds(text):
    values = text.split(":")
    if any(float(value) >= 60 for value in values[1:]):
        raise EditError("原片标注的时间格式无效。")
    result = 0
    for value in values:
        result = result * 60 + float(value)
    return result


def select_original_budget(offers, budget_frames, fps, *, reservation=None):
    """Choose whole nonoverlapping events nearest the target, then narrative value."""
    if not offers:
        return []
    # Any closest nonempty combination needs at most one event beyond the target.
    # Keeping complete events takes priority over an exact percentage.
    largest = max(math.floor(o["scene"]["end"] * fps + 1e-6) - math.ceil(o["scene"]["start"] * fps - 1e-6) for o in offers)
    limit = budget_frames + largest
    ordered = sorted(enumerate(offers), key=lambda item: (item[1]["scene"]["sourceId"], item[1]["scene"]["end"]))
    tables, ends, source_id, source_start = [{(0, ()): (0, ())}], [], None, 0
    for i, (original_index, offer) in enumerate(ordered):
        scene = offer["scene"]
        if source_id != scene["sourceId"]:
            source_id, source_start, ends = scene["sourceId"], i, []
        a, b = math.ceil(scene["start"] * fps - 1e-6), math.floor(scene["end"] * fps + 1e-6)
        prior = source_start + bisect_right(ends, a)
        states = dict(tables[-1])
        for (used, _), (score, selected) in tables[prior].items():
            cost = used + b - a
            if cost > limit:
                continue
            value = (score + offer["priority"] * (b - a), selected + (original_index,))
            signature = reservation([offers[j] for j in value[1]]) if reservation else ()
            if signature is None:
                continue
            state_key = (cost, signature)
            previous = states.get(state_key)
            if previous is None or (value[0], -len(value[1])) > (previous[0], -len(previous[1])):
                states[state_key] = value
        tables.append(states)
        ends.append(b)
    # Within ten percent of the requested duration, narrative quality wins over
    # tiny timing differences. Otherwise exact-fit fragments crowd out a complete event.
    tolerance = max(1, round(budget_frames * .1))
    valid = [(cost, value) for (cost, _), value in tables[-1].items() if value[1]]
    if not valid:
        raise EditError("完整原片候选会占用解说必需的人物或动作，当前素材无法同时满足这份最终稿与原片安排。")
    _, (_, chosen) = min(valid,
                         key=lambda item: (max(0, abs(item[0] - budget_frames) - tolerance),
                                           -item[1][0] / item[0], len(item[1][1]), abs(item[0] - budget_frames)))
    return [offers[i] for i in sorted(chosen)]


def explicit_range(request, sources, fps):
    match = re.search(rf"({TIMECODE})\s*(?:-|—|–|~|～|至)\s*({TIMECODE})", request["instruction"])
    if not match:
        return None
    episode = re.search(r"第\s*(\d+)\s*集", request["instruction"])
    candidates = [s for s in sources if s["episodeId"] == int(episode.group(1))] if episode else [s for s in sources if s["name"] in request["instruction"]]
    if not episode and not candidates and len(sources) == 1:
        candidates = sources
    if len(candidates) != 1:
        raise EditError("带时间的原片标注没有对应到唯一集数，请在标注里写明第几集。")
    source = candidates[0]
    a, b = seconds(match.group(1)), seconds(match.group(2))
    if b <= a or b > source["duration"] + 1 / fps:
        raise EditError("用户标注的原片时间超出了所选集数。")
    return {"id": request["id"], "sourceId": source["id"], "start": math.ceil(a * fps - 1e-6) / fps,
            "end": math.floor(b * fps + 1e-6) / fps, "kind": "original", "eventType": "user",
            "speech": "", "subtitle": "", "description": request["instruction"], "purpose": request["instruction"],
            "confidence": 1, "complete": True, "manual": True}


def content_sources(request, sources):
    """Keep an explicit episode/file direction authoritative during matching."""
    episode = re.search(r"第\s*(\d+)\s*集", request["instruction"])
    if episode:
        matches = [s for s in sources if s["episodeId"] == int(episode.group(1))]
        if not matches:
            raise EditError("内容型原片标注指定的集数不在当前素材中。")
        return {s["id"] for s in matches}
    mentions = [(s["id"], m.start(), m.end()) for s in sources if s["name"]
                for m in re.finditer(re.escape(s["name"]), request["instruction"])]
    # A short filename inside a longer named file is not a second mention.
    named = {key for key, a, b in mentions
             if not any(lo <= a and b <= hi and hi - lo > b - a for _, lo, hi in mentions)}
    return named or {s["id"] for s in sources}


def arrange_originals(agent, voices, scenes, mode, ratio, fps, *, requests=(), sources=(), reviewer=None, reservation=None, coverage=None, opening_original="auto"):
    if not requests and mode == "none":
        return []
    budget = sum(voice["duration"] for voice in voices) * ratio / (100 - ratio)
    candidates = [scene for scene in scenes if scene.get("kind") == "original" and scene.get("complete") is True
                  and scene["end"] > scene["start"]]
    fixed, unresolved = [], []
    for request in requests:
        scene = explicit_range(request, sources, fps)
        if scene:
            fixed.append({"scene": scene, "after": request["after"], "reason": request["instruction"],
                          "requestId": request["id"], "requestInstruction": request["instruction"]})
        else:
            unresolved.append(request)
    if requests and not unresolved:
        return fixed
    reviewed = {}
    if unresolved:
        allowed = {request["id"]: content_sources(request, sources) for request in unresolved}
        from .joint_originals import catalog_originals
        # Content directions still need actual complete events. A discovery
        # chunk marked incomplete must not prevent observing the whole event.
        relevant = set().union(*allowed.values())
        offers = catalog_originals(agent, [s for s in scenes if s["sourceId"] in relevant], sources, fps)
        reviewed = {offer["scene"]["id"]: offer["review"] for offer in offers}
        candidates = [offer["scene"] for offer in offers]
    if not candidates:
        raise EditError("当前原片分析没有找到符合标注或比例的完整片段，未把设置悄悄改成纯解说。")
    from .skillbook import skill_context
    data = {"narration": [{"id": voice["id"], "text": voice["text"]} for voice in voices], "candidates": candidates,
            "sources": [{key: s[key] for key in ("id", "name", "episodeId")} for s in sources],
            "userRequestRule": "内容型标注只匹配实看目录中确实符合人物、事件与完整过程的版本；用户可以明确要求重复前文内容，不按自动亮点规则替换其要求。没有真实对应内容时highlights返回空数组，不勉强匹配。用户原指令不是已发生事实。",
            "editingSkills": skill_context(["original-event"]),
            "narrationCoverage": coverage,
            "continuityRule": "每个自动原片返回非空 continuityId。同一次具体事件必须引用 narrationCoverage.intent 中对应的 continuityId，不能为绕过原片前后顺序而另取 ID。独立事件/有明确回叙依据的事件使用独立 ID；不默认继承前一句。软件会把原片作为固定时间锚点联合分配解说，前后不能倒回同一事件的已过时间。用户明确标注优先时 continuityId 可以为空。",
            "originalTargetSeconds": budget, "openingOriginal": opening_original, "userRequests": unresolved}
    answer = agent.model.generate("original-placement", "安排直接保留现场音画的原片段落。userRequests 非空时，必须逐一按用户指定位置和内容匹配，每条返回相同 requestId/after；这些标注优先于自动比例，不额外插入用户没要求的片段。没有标注时，用户已经选择原片比例，必须主动从对白、动作、冲突和情绪变化中选择自然衔接的完整事件，不能默认纯解说；requestId 返回空字符串，after 可为解说 id 或 before-first。自动模式必须为 candidates 中每一个候选各提出一个最可能合适的位置和 priority（1 到 100，叙事价值越高越大）；即使不推荐也保留提案并在 reason 写明问题，下一阶段会实际观看并淘汰，不可提前遗漏候选。这是候选审片清单，不是最终选中列表；软件会围绕 originalTargetSeconds 选择最接近目标的完整事件组合；允许为完整对白或动作略微浮动，不重复源时间。优先较完整且能看清过程的段落，避免许多一两秒碎片。保留候选完整范围，不能削掉一句话/动作的头尾来凑秒数。结合前后文，把原片放在铺垫后、结果总结前等有叙事作用的位置；不要把解说刚完整复述过的句子再无意义重播。每个候选只提出一次，允许为同一内容提出不同范围作为备选；工具最终只选不重叠的组合。reason 写出具体前后衔接理由。", data, SELECTION, max_tokens=16384)
    choices = answer.get("highlights")
    if not isinstance(choices, list) or not choices:
        raise EditError("已设置原片标注或比例，但剪辑决策没有安排原片，本次未生成缺少原片的成片。")
    if unresolved and [choice.get("requestId") for choice in choices] != [request["id"] for request in unresolved]:
        raise EditError("原片安排没有逐一遵守用户的标注。")
    lookup, seen = {scene["id"]: scene for scene in candidates}, set()
    for choice in choices:
        scene = lookup.get(choice.get("sceneId"))
        if not scene or scene["id"] in seen or choice.get("after") not in {"before-first", *[v["id"] for v in voices]}:
            raise EditError("原片安排引用了重复、未知的内容或插入位置。")
        if unresolved:
            request = next(request for request in unresolved if request["id"] == choice["requestId"])
            if scene["sourceId"] not in allowed[request["id"]]:
                raise EditError("原片内容匹配没有遵守用户指定的集数或文件。")
            if choice["after"] != request["after"]:
                raise EditError("原片插入位置没有遵守用户标注。")
        priority = choice.get("priority")
        if type(priority) is not int or not 1 <= priority <= 100:
            raise EditError("原片候选没有有效的叙事优先级。")
        if not requests and (not isinstance(choice.get("continuityId"), str) or not choice["continuityId"].strip()):
            raise EditError("自动原片没有说明所衔接的连续事件。")
        if requests and any(other["scene"]["sourceId"] == scene["sourceId"] and min(other["scene"]["end"], scene["end"]) > max(other["scene"]["start"], scene["start"]) for other in fixed):
            raise EditError("原片安排重复使用了同一段源时间。")
        seen.add(scene["id"])
        fixed.append({"scene": scene, "after": choice["after"], "reason": choice["reason"], "requestId": choice["requestId"], "priority": priority,
                      "continuityId": choice.get("continuityId", ""),
                      **({"review": reviewed[scene["id"]], "requestInstruction": request["instruction"]} if unresolved else {})})
    if requests:
        order = {request["id"]: index for index, request in enumerate(requests)}
        return sorted(fixed, key=lambda placement: order[placement["requestId"]])
    if reviewer is not None:
        fixed = reviewer(fixed)
        if not fixed:
            raise EditError("实看原片后，没有能自然承接当前文案的完整事件，未插入无关画面凑比例。")
    selected = select_original_budget(fixed, math.floor(budget * fps + 1e-6), fps, reservation=reservation)
    if opening_original == "before-first" and not any(item.get("after") == "before-first" for item in selected):
        raise EditError("已要求保留开头原声，但真实原片候选没有被安排在开头；本次未用其他镜头冒充。")
    return selected


def available_visuals(scenes, originals, fps):
    result = []
    for scene in scenes:
        if scene.get("kind") != "visual":
            continue
        spans = [(math.ceil(scene["start"] * fps - 1e-6), math.floor(scene["end"] * fps + 1e-6))]
        for original in originals:
            reserved = original["scene"]
            if reserved["sourceId"] != scene["sourceId"]:
                continue
            first, last = math.ceil(reserved["start"] * fps - 1e-6), math.floor(reserved["end"] * fps + 1e-6)
            next_spans = []
            for a, b in spans:
                if b <= first or a >= last:
                    next_spans.append((a, b))
                else:
                    if a < first:
                        next_spans.append((a, first))
                    if b > last:
                        next_spans.append((last, b))
            spans = next_spans
        for index, (a, b) in enumerate(spans):
            if b > a:
                result.append({**scene, "id": scene["id"] + f"-p{index}", "parentEvidenceId": scene.get("parentEvidenceId", scene["id"]),
                               "allocationPoolId": scene["id"],
                               "start": a / fps, "end": b / fps, "startFrame": a, "endFrame": b})
    return result

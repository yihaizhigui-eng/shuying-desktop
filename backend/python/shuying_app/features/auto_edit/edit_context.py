"""Keep the unchanged timeline fixed while one block chooses new pictures."""
import math

from .contract import EditError, shot_duration


def reserved_ranges(timeline, selected, fps):
    return [{"scene": {"sourceId": shot["sourceId"],
                       "start": math.floor(shot["in"] * fps + 1e-6) / fps,
                       "end": math.ceil(shot["out"] * fps - 1e-6) / fps}}
            for block in timeline if block["id"] not in selected for shot in block["shots"]]


def timeline_context(timeline, selected, fps):
    result = []
    for block in timeline:
        cursor, shots = 0, []
        for shot in block["shots"]:
            end = cursor + shot_duration(shot) * fps
            shots.append({**{k: shot[k] for k in ("id", "sourceId", "in", "out", "continuityId", "subject", "intent", "intentRole", "approximation") if k in shot},
                          "startFrame": round(cursor), "endFrame": round(end)})
            cursor = end
        result.append({"id": block["id"], "kind": block["kind"], "text": block["text"],
                       "editable": block["id"] in selected,
                       "textRevised": "pictureText" in block and block["pictureText"] != block["text"],
                       "shots": shots})
    return result


def with_locked_timeline(demands, timeline, scenes, capacities, fps):
    if not timeline:
        return demands, scenes, capacities
    selected = {d["blockId"] for d in demands}
    context = {b["id"]: b for b in timeline_context(timeline, selected, fps)}
    indexed, remaining, joint = dict(scenes), dict(capacities), []
    for block in timeline:
        if block["id"] in selected:
            current = [d for d in demands if d["blockId"] == block["id"]]
            # Preserve event identity/order, not the old voice's cut timestamps.
            # Current speech cues constrain semantic_demands at the new voice clock.
            expected = event_sequence(block["shots"])
            if not context[block["id"]]["textRevised"] and not event_order_matches(event_sequence(current), expected):
                raise EditError("局部换镜改变了这段的连续事件，未改动项目。")
            joint.extend(current)
            continue
        for i, shot in enumerate(block["shots"]):
            key = ("locked-shot", block["id"], i)
            # A used fraction of a frame is unavailable to the new edit too.
            first = math.floor(shot["in"] * fps + 1e-6)
            last = math.ceil(shot["out"] * fps - 1e-6)
            indexed[key] = {"sourceId": shot["sourceId"], "startFrame": first, "endFrame": last,
                            "lockedSourceRange": (shot["in"] * fps, shot["out"] * fps)}
            remaining[key] = last - first
            joint.append({"blockId": None, "continuityId": shot.get("continuityId"),
                          "frames": last - first, "intentRole": "primary",
                          "candidates": [{"sceneId": key, "role": "primary"}]})
    if selected != {b["id"] for b in timeline if b["id"] in selected}:
        raise EditError("局部换镜缺少当前段落的时间线位置。")
    return joint, indexed, remaining


def event_sequence(items):
    result = []
    for item in items:
        event = item.get("continuityId")
        if not result or result[-1] != event:
            result.append(event)
    return result


def event_order_matches(actual, expected):
    # A manual shot has no inferred event ID: it is an unknown span, not a
    # claim that its event must disappear. Known events on either side stay ordered.
    if not expected:
        return True
    positions = {0}
    for event in expected:
        if event is None:
            positions = set(range(min(positions), len(actual) + 1)) if positions else set()
        else:
            positions = {p + 1 for p in positions if p < len(actual) and actual[p] == event} | {
                p for p in positions if p > 0 and actual[p - 1] == event}
    return len(actual) in positions


def extension_limit(plan, block_id, shot, limit):
    """Extending a selected shot cannot consume another block's source interval."""
    for block in plan["blocks"]:
        if block["id"] == block_id:
            continue
        for other in block["shots"]:
            if other["sourceId"] == shot["sourceId"] and other["out"] > shot["out"] + 1e-6:
                limit = min(limit, max(shot["out"], other["in"]))
    return limit

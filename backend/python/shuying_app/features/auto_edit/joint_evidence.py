"""Executed facts survive changes of narrative context; approvals do not."""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path

from .contract import EditError, file_digest
from .joint_plan import build_plan, propose_plan
from .edit_context import timeline_context
from .grounding_review import review_input
from .skillbook import skill_context
from .clip_frames import observation_identity
from .observation_guard import validate_observations
from .observation_contract import structured_observation


def actual_context(blocks, timeline, fps):
    replacements = {b["id"]: b for b in blocks}
    ordered = [replacements.get(b["id"], b) for b in timeline] if timeline else blocks
    context = timeline_context(ordered, set(replacements), fps)
    for entry, block in zip(context, ordered):
        review = block.get("eventReview", {})
        # The legacy ``observed`` sentence remains in the receipt for display,
        # but never enters the model-facing continuity context.  The structured
        # observation is the only source for downstream factual claims.
        if "observedObservation" in review:
            entry["observedOriginalObservation"] = copy.deepcopy(review["observedObservation"])
    return context


def cut_review_request(block, shot, cursor, fps, context, facts):
    """The same actual proposal is sent to the reviewer and checked at approval."""
    voice_plan, offset = [], 0
    for s in block["shots"]:
        end = offset + round(s["duration"] * fps)
        voice_plan.append({"id": s["id"], "role": s["intentRole"], "intent": s["intent"], "targetRange": [offset, end],
                           **({"approximation": copy.deepcopy(s["approximation"])} if s.get("approximation") is not None else {})})
        offset = end
    a, b, duration = round(shot["in"] * fps), round(shot["out"] * fps), round(shot["duration"] * fps)
    cues = [c for c in block["captions"] if round(c["start"] * fps) < cursor + duration and round(c["end"] * fps) > cursor]
    review_cues = [{"text": "".join(c["text"] for c in cues) or block["text"], "pictureIntent": shot["intent"]},
                   *[{"text": c["text"], "pictureIntent": shot["intent"]} for c in cues]]
    spans = [{"cueIndex": 0, "sceneId": shot["id"], "ranges": [{"startFrame": a, "endFrame": b, "role": shot["intentRole"]}]}]
    spans += [{"cueIndex": i + 1, "sceneId": shot["id"], "ranges": [{
        "startFrame": a + max(0, round(c["start"] * fps) - cursor) * (b - a) / duration,
        "endFrame": a + min(duration, round(c["end"] * fps) - cursor) * (b - a) / duration,
        "role": shot["intentRole"]}]} for i, c in enumerate(cues)]
    request = review_input(spans, {"narration": [{"text": block["text"],
        "voicePlan": voice_plan,
        "speechCues": review_cues, "actualTimeline": context, "currentBlockId": block["id"]}], "fps": fps,
        "selectedSkills": skill_context(block["editingSkills"]["skills"])},
        [r for r in facts if r["sourceId"] == shot["sourceId"]])
    targets = [[cursor, cursor + duration],
               *[[max(cursor, round(c["start"] * fps)), min(cursor + duration, round(c["end"] * fps))]
                 for c in cues]]
    for proposal, target in zip(request["proposals"], targets):
        proposal.update(sourceId=shot["sourceId"], targetRange=target)
        if shot.get("approximation") is not None:
            proposal["approximation"] = copy.deepcopy(shot["approximation"])
    # Share actual whole-voice evidence once. Planner intent alone cannot prove
    # that a neighbouring shot has already conveyed the narrated detail.
    sequence_shots, evidence, offset = [], {}, 0
    for current in block["shots"]:
        start, end = round(current["in"] * fps), round(current["out"] * fps)
        target_end = offset + round(current["duration"] * fps)
        keys = []
        for record in sorted(facts, key=lambda r: (r["sourceId"], r["evidenceId"])):
            if (record["sourceId"] != current["sourceId"]
                    or not start <= record["request"]["startFrame"] < record["request"]["endFrame"] <= end):
                continue
            key = record["sourceId"], record["evidenceId"]
            if key not in evidence:
                evidence[key] = {"id": f"c{len(evidence)}", "sourceId": record["sourceId"],
                    "evidenceId": record["evidenceId"],
                    "request": {k: record["request"][k] for k in ("tool", "startFrame", "endFrame")},
            "facts": structured_observation(record["facts"]),
            "observationIdentity": observation_identity(record)}
            keys.append(evidence[key]["id"])
        sequence_shots.append({"id": current["id"], "sourceId": current["sourceId"],
            "sourceRange": [start, end], "targetRange": [offset, target_end],
            "role": current["intentRole"], "intent": current["intent"], "evidenceIds": keys,
            **({"approximation": copy.deepcopy(current["approximation"])} if current.get("approximation") is not None else {})})
        offset = target_end
    request["narrationSequence"] = {"blockId": block["id"], "text": block["text"],
        "speechCues": [{"text": c["text"], "targetRange": [round(c["start"] * fps), round(c["end"] * fps)]}
                       for c in block["captions"]], "shots": sequence_shots, "evidence": list(evidence.values())}
    return request


def previous_facts(visual, sources, fps, *, canonical=None):
    """Import every observation in referenced sessions, including unquoted facts."""
    paths = sorted({s["inspectionEvidence"]["session"] for v in visual
                    for s in v.get("narrationSupport", []) if "inspectionEvidence" in s})
    by_source, result = {s["id"]: s for s in sources}, []
    hashes = {}
    for name in paths:
        path = Path(name)
        session = json.loads(path.read_text(encoding="utf-8"))
        if session.get("status") != "done" or not isinstance(session.get("toolResults"), list):
            raise EditError("原片观察记录尚未完成，不能沿用画面证据。")
        prefix = hashlib.sha256((canonical(str(path.resolve())) if canonical else str(path.resolve())).encode()).hexdigest()[:16]
        for old in session["toolResults"]:
            validate_observations([old])
            source = by_source.get(old.get("sourceId"))
            if source is None:
                raise EditError("原片观察记录引用了本项目以外的来源。")
            if source["id"] not in hashes:
                hashes[source["id"]] = file_digest(Path(source["path"]))
            a, b = old.get("sourceStartFrame"), old.get("sourceEndFrame")
            if (old.get("status") != "done" or old.get("fps") != fps
                    or old.get("sourceSha256") != hashes[source["id"]]
                    or (source.get("sha256") and source["sha256"] != hashes[source["id"]])
                    or type(a) is not int or type(b) is not int
                    or not 0 <= a < b <= math.floor(source["duration"] * fps + 1e-6)
                    or file_digest(Path(old["media"]["file"])) != old["media"]["sha256"]):
                raise EditError("原片或观察附件已经变化，不能沿用旧事实。")
            result.append({**copy.deepcopy(old), "evidenceId": f"prior-{prefix}-{old['evidenceId']}",
                           "provenance": {"session": str(path.resolve()), "evidenceId": old["evidenceId"]},
                           "request": {**old["request"], "startFrame": a, "endFrame": b}})
    return result


def proposal_catalog(visual, facts, sources, fps):
    """Expose executed observations as geometry candidates, never as approval."""
    validate_observations(facts)
    result = list(visual)
    ids = {v["id"] for v in result}
    by_source = {s["id"]: s for s in sources}
    for record in facts:
        source = by_source.get(record["sourceId"])
        a, b = record["sourceStartFrame"], record["sourceEndFrame"]
        if (source is None or record.get("status") != "done" or record["fps"] != fps
                or record["sourceSha256"] != source["sha256"]
                or (a, b) != (record["request"]["startFrame"], record["request"]["endFrame"])
                or not 0 <= a < b <= math.floor(source["duration"] * fps + 1e-6)):
            raise EditError("观察候选与实际来源、帧率或范围不一致。")
        if record["evidenceId"] in ids:
            raise EditError("观察候选与已有画面编号重复，不能混用证据。")
        ids.add(record["evidenceId"])
        result.append({"id": record["evidenceId"], "sourceId": record["sourceId"],
                       "startFrame": a, "endFrame": b})
    return result


def certify_plan(plan, proposals, checks, voices, visual, offers, fixed, routes, sources, fps, *, automatic, timeline, facts):
    """Host-only temporary support for every reviewed cut and overlapping cue.

    The caller owns the immutable plan/context/facts receipt. These records never
    enter planner input or the reusable grounding cache.
    """
    current, _ = propose_plan(plan, voices, visual, offers, fixed, routes, sources, fps, automatic=automatic, timeline=timeline)
    if proposals != current:
        raise EditError("待批准镜头与当前完整方案不同，不能沿用旧通过。")
    shots = [s for b in proposals if b["kind"] == "narration" for s in b["shots"]]
    if len(checks) != len(shots) or [c["shotId"] for c in checks] != [s["id"] for s in shots]:
        raise EditError("实际选镜复核没有覆盖全部镜头。")
    context = actual_context(proposals, timeline, fps)
    check_index = 0
    for block in proposals:
        if block["kind"] != "narration":
            continue
        cursor = 0
        for shot in block["shots"]:
            if checks[check_index]["input"] != cut_review_request(block, shot, cursor, fps, context, facts):
                raise EditError("实际选镜复核的范围、短句、上下文或事实已变化，不能沿用旧通过。")
            cursor += round(shot["duration"] * fps)
            check_index += 1
    for check in checks:
        expected, rows = check["input"]["proposals"], check["reviews"]
        if ([r["id"] for r in rows] != [p["id"] for p in expected]
                or not rows or any(r["verdict"] != "consistent" for r in rows)):
            raise EditError("实际选镜仍有未通过的短句关系，不能生成支持记录。")
    approved, support, indexed = copy.deepcopy(plan), [], {v["id"]: v for v in visual}
    for row, voice in zip(approved["narration"], voices):
        for index, cut in enumerate(row["cuts"]):
            key = f"joint-{row['id']}-{index}"
            a, b, x, y = (cut[k] for k in ("sourceStartFrame", "sourceEndFrame", "targetStartFrame", "targetEndFrame"))
            cues = [i for i, c in enumerate(voice["captions"])
                    if round(c["start"] * fps) < y and round(c["end"] * fps) > x]
            check = next(c for c in checks if c["shotId"] == f"{row['id']}-s{index}")
            # Whole cut plus every actual overlapping cue was independently checked.
            if len(check["input"]["proposals"]) != 1 + len(cues):
                raise EditError("实际选镜复核遗漏了正在播放的短句。")
            support.append({"id": key, "sourceId": cut["sourceId"], "startFrame": a, "endFrame": b,
                **({"confidence": min(indexed[k]["confidence"] for k in cut["evidenceIds"])}
                   if all("confidence" in indexed[k] for k in cut["evidenceIds"]) else {}),
                "parentEvidenceId": indexed[cut["evidenceIds"][0]].get("parentEvidenceId", cut["evidenceIds"][0]),
                "narrationSupport": [{"blockId": row["id"], "role": cut["intentRole"], "cueIndices": cues,
                    **({"approximation": copy.deepcopy(cut["approximation"])} if cut.get("approximation") is not None else {})}]})
            cut["evidenceIds"] = [key]
    return build_plan(approved, voices, support, offers, fixed, routes, sources, fps,
                      automatic=automatic, timeline=timeline)[0]

"""Validate a joint, exact edit without reallocating or moving its source cuts.

Available evidence is a union, not a mandatory cut grid. The model decides
actual source and playback intervals; this module checks the real geometry.
"""
from __future__ import annotations

import copy
import math
from fractions import Fraction
from pathlib import Path

from .contract import EditError, validate_approximation
from .evidence import obj, array, STRING, INTEGER
from .inspection import MIN_CLIP_SECONDS
from .edit_context import event_sequence, event_order_matches


INTENT_ROLES = ("primary", "context", "reaction")
CUT = obj({"sourceId": STRING, "sourceStartFrame": INTEGER, "sourceEndFrame": INTEGER,
           "targetStartFrame": INTEGER, "targetEndFrame": INTEGER, "evidenceIds": array(STRING),
           "subject": STRING, "intent": STRING, "intentRole": {"type": "STRING", "enum": list(INTENT_ROLES)},
           "continuityId": STRING, "transitionIn": {"type": "STRING", "enum": ["cut", "dissolve"]},
           "reason": STRING,
           "approximation": {**obj({"unmatchedClaims": {**array(STRING), "minItems": 1}, "visibleContent": STRING,
                                     "relevance": STRING, "searchReason": STRING}), "nullable": True}})
PLAN = obj({"narration": array(obj({"id": STRING, "cuts": array(CUT)})),
            "originals": array(obj({"offerId": STRING, "after": STRING, "continuityId": STRING, "reason": STRING})),
            "ratioReason": STRING})


class PlanRejection(EditError):
    """A model proposal violates the plan contract; no media/API was executed."""

    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.details = details


def covers(start, end, scenes):
    cursor = start
    for scene in sorted(scenes, key=lambda s: s["startFrame"]):
        if scene["startFrame"] > cursor:
            break
        cursor = max(cursor, scene["endFrame"])
        if cursor >= end:
            return True
    return False


def uncovered_ranges(start, end, scenes):
    cursor, missing = start, []
    for scene in sorted(scenes, key=lambda s: s['startFrame']):
        lo, hi = max(start, scene['startFrame']), min(end, scene['endFrame'])
        if hi <= cursor or lo >= end:
            continue
        if lo > cursor:
            missing.append([cursor, lo])
        cursor = max(cursor, hi)
    if cursor < end:
        missing.append([cursor, end])
    return missing


def _cut_error(message, code, row, index, cut, enabled, **context):
    details = {'code': code, 'blockId': row['id'], 'shotId': f"{row['id']}-s{index}",
        'sourceId': cut.get('sourceId'),
        'sourceRange': [cut.get('sourceStartFrame'), cut.get('sourceEndFrame')],
        'targetRange': [cut.get('targetStartFrame'), cut.get('targetEndFrame')], **context}
    return PlanRejection(message, details=copy.deepcopy(details) if enabled else None)


def _supported(scene, block_id, role, cue=None, approximation=None):
    return any(s["blockId"] == block_id and s["role"] == role
               and s.get("approximation") == approximation
               and (cue is None or cue in s["cueIndices"]) for s in scene.get("narrationSupport", []))


def validate_usage(blocks, timeline=(), *, detailed_errors=True, all_errors=False, event_details=True, collect_event_errors=True):
    """Preserve real fractional locked endpoints and local event identities."""
    replacements = {b["id"]: b for b in blocks}
    if len(replacements) != len(blocks):
        raise PlanRejection("联合剪辑产生了重复的段落编号。")
    failures = []
    if timeline:
        if not replacements.keys() <= {b["id"] for b in timeline}:
            raise PlanRejection("局部换镜缺少当前段落的时间线位置。")
        for old in timeline:
            if old["id"] not in replacements:
                continue
            changed = "pictureText" in old and old["pictureText"] != old["text"]
            if not changed and not event_order_matches(event_sequence(replacements[old["id"]]["shots"]), event_sequence(old["shots"])):
                details = {'code': 'timeline_event_sequence_changed', 'blockId': old['id'],
                    'expectedEvents': event_sequence(old['shots']),
                    'actualEvents': event_sequence(replacements[old['id']]['shots'])}
                error = PlanRejection("局部换镜改变了这段的连续事件，未改动项目。",
                                      details=details if detailed_errors and event_details else None)
                if not all_errors or not collect_event_errors:
                    raise error
                failures.append(error)
    ordered = [replacements.get(b["id"], b) for b in timeline] if timeline else blocks
    occupied, events = {}, {}

    def reject(message, details):
        error = PlanRejection(message, details=details if detailed_errors else None)
        if not all_errors:
            raise error
        failures.append(error)

    for block in ordered:
        mutable = block["id"] in replacements
        for shot in block["shots"]:
            a, b, source = shot["in"], shot["out"], shot["sourceId"]
            for lo, hi, changed, owner in occupied.get(source, []):
                if (mutable or changed) and min(b, hi) > max(a, lo) + 1e-9:
                    reject("联合剪辑重复使用了原片或其他段落已经占用的画面。", {
                        'code': 'source_range_overlap', 'blockId': block['id'], 'shotId': shot.get('id'),
                        'sourceId': source, 'sourceRangeSeconds': [a, b],
                        'overlapRangeSeconds': [max(a, lo), min(b, hi)], 'conflict': owner
                    } if detailed_errors else None)
            owner = {'blockId': block['id'], 'shotId': shot.get('id'), 'sourceRangeSeconds': [a, b]}
            occupied.setdefault(source, []).append((a, b, mutable, owner))
            event = shot.get("continuityId")
            if event:
                prior = events.get((source, event))
                if prior and a < prior[0] - 1e-9 and (mutable or prior[1]):
                    reject("联合剪辑使同一动作或交流的顺序倒退。", {
                        'code': 'event_order_reversed', 'blockId': block['id'], 'shotId': shot.get('id'),
                        'sourceId': source, 'sourceRangeSeconds': [a, b], 'continuityId': event,
                        'conflict': prior[2]
                    } if detailed_errors else None)
                events[source, event] = b, mutable, owner
    if failures:
        first = failures[0]
        if detailed_errors and first.details is not None:
            first.details = {**first.details, 'issues': [copy.deepcopy(e.details) for e in failures],
                             'issueCount': len(failures)}
        raise first


def build_plan(answer, voices, visual, offers, fixed, routes, sources, fps, *, automatic=False, timeline=(), opening_original="auto"):
    return _build_plan(answer, voices, visual, offers, fixed, routes, sources, fps,
                       automatic=automatic, timeline=timeline, check_relationships=True, opening_original=opening_original,
                       detailed_errors=True)


def propose_plan(answer, voices, visual, offers, fixed, routes, sources, fps, *, automatic=False, timeline=(), opening_original="auto", detailed_errors=True, all_usage_errors=False, event_details=True, collect_event_errors=True):
    """Geometry only. This proposal cannot be returned as an approved edit."""
    return _build_plan(answer, voices, visual, offers, fixed, routes, sources, fps,
                       automatic=automatic, timeline=timeline, check_relationships=False, opening_original=opening_original,
                       detailed_errors=detailed_errors, all_usage_errors=all_usage_errors, event_details=event_details, collect_event_errors=collect_event_errors)


def plan_diagnostic(answer, *args, **kwargs):
    """Read-only local contract check; no observation, approval or correction."""
    try:
        propose_plan(answer, *args, **kwargs, all_usage_errors=True)
    except PlanRejection as error:
        return {'status': 'invalid', 'fullReviewPassed': False, 'reason': str(error),
                'details': copy.deepcopy(error.details)}
    return {'status': 'ready_for_actual_review', 'fullReviewPassed': False}


def _build_plan(answer, voices, visual, offers, fixed, routes, sources, fps, *, automatic, timeline, check_relationships, opening_original, detailed_errors, all_usage_errors=False, event_details=True, collect_event_errors=True):
    """Return new blocks only. Neither model prose nor coarse parents prove support."""
    from .captions import caption_source
    if (len(routes) != len(voices) or any(not isinstance(r, dict) for r in routes)
            or [r.get("id") for r in routes] != [v["id"] for v in voices]):
        raise EditError("联合剪辑的技能分工没有完整对应每段最终稿。")
    rows = answer.get("narration")
    if (not isinstance(rows, list) or any(not isinstance(r, dict) for r in rows)
            or [r.get("id") for r in rows] != [v["id"] for v in voices]):
        raise PlanRejection("联合剪辑没有保留完整最终稿的段落顺序。")
    indexed, source_map = {s["id"]: s for s in visual}, {s["id"]: s for s in sources}
    blocks = []
    for row, voice, route in zip(rows, voices, routes):
        cuts, cursor, shots = row.get("cuts"), 0, []
        total = math.ceil(voice["duration"] * fps - 1e-6)
        if not isinstance(cuts, list) or not cuts:
            raise PlanRejection("联合剪辑没有给当前配音安排实际画面。")
        for index, cut in enumerate(cuts):
            if not isinstance(cut, dict):
                raise PlanRejection("联合剪辑的镜头不是有效数据。")
            a, b, x, y = (cut.get(k) for k in ("sourceStartFrame", "sourceEndFrame", "targetStartFrame", "targetEndFrame"))
            if (any(type(n) is not int for n in (a, b, x, y)) or a < 0 or b <= a
                    or x != cursor or not x < y <= total):
                raise PlanRejection("实际镜头没有按整数帧连续覆盖配音。", details={
                    "code": "cut_frame_geometry_invalid", "blockId": row["id"], "shotId": f"{row['id']}-s{index}",
                    "sourceId": cut.get("sourceId"), "sourceRange": [a, b], "targetRange": [x, y],
                    "requiredTargetStartFrame": cursor, "totalTargetFrames": total})
            if not 17 * (y - x) <= 20 * (b - a) <= 23 * (y - x):
                source_frames, target_frames = b - a, y - x
                raise PlanRejection("实际镜头的变速超出轻微调整范围。", details={
                    "code": "cut_speed_out_of_range", "blockId": row["id"], "shotId": f"{row['id']}-s{index}",
                    "sourceId": cut.get("sourceId"), "sourceRange": [a, b], "targetRange": [x, y],
                    "sourceFrames": source_frames, "targetFrames": target_frames,
                    "allowedSourceFrames": [(17 * target_frames + 19) // 20, 23 * target_frames // 20],
                    "allowedTargetFrames": [(20 * source_frames + 22) // 23, 20 * source_frames // 17]})
            if b - a < MIN_CLIP_SECONDS * fps:
                raise _cut_error("实际镜头过短，需要将连续动作规划为可完整核对的镜头。", 'cut_too_short',
                                 row, index, cut, detailed_errors, minimumSourceFrames=math.ceil(MIN_CLIP_SECONDS * fps))
            role, source = cut.get("intentRole"), source_map.get(cut.get("sourceId"))
            if (role not in INTENT_ROLES or cut.get("transitionIn") not in ("cut", "dissolve") or source is None
                    or b > math.floor(source["duration"] * fps + 1e-6)
                    or any(not isinstance(cut.get(k), str) or not cut[k].strip()
                           for k in ("subject", "intent", "continuityId", "reason"))):
                raise _cut_error("实际镜头缺少对应来源、主体、用途或连续事件。", 'cut_identity_invalid',
                                 row, index, cut, detailed_errors)
            try:
                validate_approximation(cut, voice["text"])
            except EditError as error:
                if not detailed_errors:
                    raise
                raise _cut_error(str(error), 'cut_approximation_invalid', row, index, cut, True,
                                 approximation=cut.get('approximation')) from error
            approximation = cut.get("approximation")
            ids = cut.get("evidenceIds")
            if (not isinstance(ids, list) or not ids or any(not isinstance(i, str) or i not in indexed for i in ids)
                    or len(set(ids)) != len(ids)):
                raise _cut_error("实际镜头引用了未知、重复或空的画面证据。", 'cut_evidence_ids_invalid',
                                 row, index, cut, detailed_errors, evidenceIds=ids)
            evidence = [indexed[i] for i in ids]
            if any(s["sourceId"] != source["id"] or (check_relationships and not _supported(s, voice["id"], role, approximation=approximation)) for s in evidence):
                raise _cut_error("实际镜头引用的画面不支持当前段落或角色。", 'cut_evidence_use_invalid',
                                 row, index, cut, detailed_errors, evidenceIds=ids, intentRole=role)
            if not covers(a, b, evidence):
                raise _cut_error("实际镜头越过了已核实画面之间的不支持范围。", 'cut_evidence_gap',
                    row, index, cut, detailed_errors,
                    evidenceRanges=[{k: s[k] for k in ('id', 'sourceId', 'startFrame', 'endFrame')} for s in evidence],
                    uncoveredSourceRanges=uncovered_ranges(a, b, evidence))
            # Check the part of this source cut actually playing under each cue.
            # Adjacent evidence atoms can support different cues without forcing
            # an artificial edit; whole-range bounding boxes cannot bridge holes.
            for cue_index, cue in enumerate(voice["captions"]):
                lo, hi = max(x, round(cue["start"] * fps)), min(y, round(cue["end"] * fps))
                if lo < hi and check_relationships:
                    source_lo = a + Fraction((lo - x) * (b - a), y - x)
                    source_hi = a + Fraction((hi - x) * (b - a), y - x)
                    if not covers(source_lo, source_hi, [s for s in evidence if _supported(s, voice["id"], role, cue_index, approximation)]):
                        raise _cut_error("实际播放时刻的画面没有对应正在说的短句。", 'cut_cue_support_gap',
                            row, index, cut, detailed_errors, cueIndex=cue_index, cueText=cue['text'],
                            cueTargetRange=[lo, hi], cueSourceRange=[float(source_lo), float(source_hi)])
            shots.append({"id": f"{voice['id']}-s{index}", "sourceId": source["id"], "in": a / fps, "out": b / fps,
                          "duration": (y - x) / fps, "evidenceId": evidence[0].get("parentEvidenceId", ids[0]),
                          "supportIds": ids, "evidenceEnd": b / fps,
                          **({"confidence": min(s["confidence"] for s in evidence)}
                             if all("confidence" in s for s in evidence) else {}), "evidence": cut["reason"],
                          **{k: cut[k] for k in ("subject", "intent", "intentRole", "continuityId")},
                          **({"approximation": copy.deepcopy(approximation)} if approximation is not None else {}),
                          "transitionIn": cut["transitionIn"], "groupRange": [index, index]})
            cursor = y
        if cursor != total:
            raise PlanRejection("联合剪辑没有覆盖实际配音末尾。", details={
                "code": "narration_tail_uncovered", "blockId": row["id"],
                "actualTargetEndFrame": cursor, "requiredTargetEndFrame": total})
        audio = {"path": voice["path"], "duration": total / fps}
        if timeline:
            original = next((b for b in timeline if b['id'] == voice['id']), None)
            if (original is None or original.get('kind') != 'narration'
                    or not isinstance(original.get('audio'), dict) or not original['audio'].get('path')
                    or Path(original['audio']['path']).resolve() != Path(voice['path']).resolve()):
                raise EditError('局部换镜的配音与原项目不一致，不能改动当前声音。')
            # Source-audio metadata is not the frame-rounded target duration.
            # Local picture edits keep the exact audio object used for alignment.
            audio = copy.deepcopy(original['audio'])
        block = {"id": voice["id"], "kind": "narration", "text": voice["text"], "pictureText": voice["text"],
                 "start": 0, "end": total / fps, "shots": shots,
                 "audio": audio, "captions": voice["captions"], "editingSkills": route}
        block["captionSource"] = caption_source(block)
        blocks.append(block)
    choices = answer.get("originals")
    if not isinstance(choices, list) or (not automatic and choices) or (automatic and not choices):
        raise PlanRejection("联合剪辑的原片安排不符合用户标注或比例设置：自动原片模式必须提供有实际作用的完整原片，不能返回零段。")
    if not isinstance(answer.get("ratioReason"), str) or (automatic and not answer["ratioReason"].strip()):
        raise PlanRejection("联合剪辑没有说明完整原片与目标比例的安排依据。")
    placements, seen = list(fixed), set()
    available = {o["scene"]["id"]: o for o in offers}
    positions = {"before-first", *[v["id"] for v in voices]}
    for choice in choices:
        if (not isinstance(choice, dict) or choice.get("offerId") not in available or choice["offerId"] in seen
                or choice.get("after") not in positions
                or any(not isinstance(choice.get(k), str) or not choice[k].strip() for k in ("continuityId", "reason"))):
            raise PlanRejection("联合剪辑引用了未知、重复或无明确位置的完整原片。")
        seen.add(choice["offerId"])
        placements.append({**available[choice["offerId"]], **{k: choice[k] for k in ("after", "continuityId", "reason")}, "requestId": ""})
    if automatic and opening_original == "before-first" and not any(item.get("after") == "before-first" for item in placements):
        raise PlanRejection("已要求保留开头原声，但联合规划没有把真实完整原片放在开头。")
    after = {}
    for placement in placements:
        scene = placement["scene"]
        a, b = math.ceil(scene["start"] * fps - 1e-6), math.floor(scene["end"] * fps + 1e-6)
        if (placement["after"] not in positions or scene["sourceId"] not in source_map or b <= a
                or a < 0 or b > math.floor(source_map[scene["sourceId"]]["duration"] * fps + 1e-6)):
            raise PlanRejection("完整原片的来源、范围或位置无效。")
        shot = {"id": scene["id"] + "-s0", "sourceId": scene["sourceId"], "in": a / fps, "out": b / fps,
                "duration": (b - a) / fps, "evidenceId": scene["id"], "evidenceEnd": b / fps,
                "confidence": scene["confidence"], "evidence": placement["reason"]}
        if automatic:
            shot["continuityId"] = placement["continuityId"]
        after.setdefault(placement["after"], []).append({"id": scene["id"], "kind": "original", "text": scene["subtitle"] or scene["description"],
            "subtitleText": scene["subtitle"], "eventType": scene.get("eventType", "dialogue"), "requestId": placement["requestId"],
            "start": 0, "end": (b - a) / fps, "shots": [shot],
            **({"originalRequest": {"id": placement["requestId"], "instruction": placement["requestInstruction"],
                                    "after": placement["after"]}} if "requestInstruction" in placement else {}),
            **({"eventReview": placement["review"]} if "review" in placement else {})})
    output = list(after.get("before-first", []))
    for block in blocks:
        output.extend([block, *after.get(block["id"], [])])
    cursor = 0
    for block in output:
        duration = block["end"] - block["start"]
        block.update(start=cursor, end=cursor + duration)
        cursor += duration
    validate_usage(output, timeline, detailed_errors=detailed_errors, all_errors=all_usage_errors, event_details=event_details, collect_event_errors=collect_event_errors)
    return output, placements

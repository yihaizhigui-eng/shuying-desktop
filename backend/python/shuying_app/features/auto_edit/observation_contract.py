"""Neutral observations: media facts and clocks, never requested narrative facts."""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy

from .contract import EditError
from .evidence import STRING, obj, array

FRAME_OBSERVATION_VERSION = 4
BOUNDARY = obj({"visualState": STRING, "visibleText": STRING,
                "audioState": {"type": "STRING", "enum": ["speech", "nonSpeech", "silence", "uncertain"]},
                "audioDetail": STRING, "uncertainty": STRING})
EVENT = obj({
    "startIndex": {"type": "INTEGER"}, "endIndex": {"type": "INTEGER"},
    # Keep the subject and the two endpoint states separate from the model's
    # prose summary.  A relation reviewer can now distinguish what changed
    # in the uploaded frames from a guessed action label.
    "subject": STRING,
    "kind": {"type": "STRING", "enum": ["state", "transition", "unknown"]},
    "stateBefore": STRING,
    "stateAfter": STRING,
    "change": STRING,
    # approximate is usable coarse motion evidence whose exact action label is
    # not certain; it must include a concrete limitation for downstream use.
    "certainty": {"type": "STRING", "enum": ["observed", "approximate", "uncertain"]},
    "observation": STRING,
    "uncertainty": STRING,
})
FRAME_SCHEMA = obj({"visibleSubjects": array(STRING), "objects": array(STRING),
                    "visualForm": {**STRING, "description": "中性记录可见机位、景别/空间构图及画面整体/区域色彩与光照；未知项说明实际限制，不推测导演意图。单帧不能证明摄影机运动。"},
                    "action": {**STRING, "description": "仅描述本张图片可辨认的姿态或状态。因运动模糊或遮挡无法确认时返回空字符串，并在uncertainty说明原因；空值表示未知，不能证明动作。"},
                    "visibleText": STRING, "uncertainty": STRING})
CLIP_SCHEMA = obj({"visibleSubjects": array(STRING), "actionSequence": STRING,
                   "visualForm": {**STRING, "description": "按实际图片索引说明机位、景别/空间构图、摄影机运动、整体及区域色彩和光照及其变化；无法确认时明确限制，不从人物姿势、单个物件或剧情猜测。"},
                   "events": array(EVENT), "heardSpeech": STRING,
                   "startBoundary": BOUNDARY, "endBoundary": BOUNDARY, "uncertainty": STRING})


def clip_schema(frame_count, *, audio_available=None):
    if type(frame_count) is not int or frame_count < 1:
        raise EditError('连续观察缺少可引用的实际图片。')
    schema = deepcopy(CLIP_SCHEMA)
    schema['properties']['events'] = {**array(obj({
        'startIndex': {'type': 'INTEGER', 'minimum': 0, 'maximum': frame_count - 1},
        'endIndex': {'type': 'INTEGER', 'minimum': 0, 'maximum': frame_count - 1},
        'subject': deepcopy(STRING),
        'kind': {'type': 'STRING', 'enum': ['state', 'transition', 'unknown']},
        'stateBefore': deepcopy(STRING),
        'stateAfter': deepcopy(STRING),
        'change': deepcopy(STRING),
        'certainty': {'type': 'STRING', 'enum': ['observed', 'approximate', 'uncertain']},
        'observation': deepcopy(STRING), 'uncertainty': deepcopy(STRING)})), 'minItems': 1}
    if audio_available is not None and type(audio_available) is not bool:
        raise EditError('连续观察的实际音轨信息无效。')
    if audio_available is False:
        # Gemini's responseSchema rejects empty enum values. Require empty
        # strings in the instruction and enforce them locally before commit.
        schema['properties']['heardSpeech'] = {'type': 'STRING', 'description': '实际附件无音轨，只能返回空字符串。'}
        for key in ('startBoundary', 'endBoundary'):
            boundary = schema['properties'][key]['properties']
            boundary['audioState'] = {'type': 'STRING', 'enum': ['uncertain']}
            boundary['audioDetail'] = {'type': 'STRING', 'description': '实际附件无音轨，只能返回空字符串。'}
    return schema


def decode_clip_output(answer, frame_count, *, audio_available=None):
    schema = clip_schema(frame_count, audio_available=audio_available)
    if not isinstance(answer, dict) or set(answer) != set(schema['properties']):
        raise EditError('连续观察没有完整返回本次固定帧位置。')
    wire = answer['events']
    if not isinstance(wire, list) or not wire:
        raise EditError('连续观察没有返回事件。')
    event_fields = set(schema['properties']['events']['items']['properties'])
    for event in wire:
        if not isinstance(event, dict) or set(event) != event_fields:
            raise EditError('连续观察的事件字段不完整。')
    facts = deepcopy(answer)
    validate_output(facts, 'inspect_clip', frame_count, audio_available=audio_available)
    return facts



def facts_digest(facts):
    return hashlib.sha256(json.dumps(facts, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def structured_observation(facts):
    """Return the model-facing observation without legacy free-form action prose.

    ``actionSequence`` is retained in the immutable observation receipt for
    display and historical compatibility, but it is an uncontrolled summary.
    Downstream planning and review must receive the independently validated
    fields and event boundaries so a stale or hallucinated sentence cannot
    override ``certainty``/``uncertainty``.
    """
    if not isinstance(facts, dict):
        raise EditError("实际观察不是结构化记录。")
    # A still-frame receipt has a legacy free-form ``action`` field.  It is
    # useful only for the immutable receipt/display path: one image cannot
    # establish a transition, direction, or result.  Keep it out of every
    # model-facing projection just as ``actionSequence`` is excluded for
    # continuous clips.  Continuous clips carry bounded event observations
    # instead.
    keys = ("visibleSubjects", "objects", "visualForm", "events", "heardSpeech",
            "startBoundary", "endBoundary", "uncertainty")
    view = {key: deepcopy(facts[key]) for key in keys if key in facts}
    if "events" in view:
        for event in view["events"]:
            if event.get("certainty") in ("approximate", "uncertain"):
                # Keep the limitation adjacent to the event that it qualifies;
                # callers must not flatten it into a generic confidence label.
                event["uncertainty"] = event.get("uncertainty", "")
    return view


def validate_output(facts, tool, frame_count=0, *, audio_available=None):
    schema = CLIP_SCHEMA if tool == "inspect_clip" else FRAME_SCHEMA
    def check(value, spec):
        kind = spec["type"]
        if kind == "OBJECT":
            return (isinstance(value, dict) and set(value) == set(spec["properties"])
                    and all(check(value[k], s) for k, s in spec["properties"].items()))
        if kind == "ARRAY":
            return isinstance(value, list) and all(check(v, spec["items"]) for v in value)
        if kind == "INTEGER":
            return type(value) is int
        return isinstance(value, str) and ("enum" not in spec or value in spec["enum"])
    if not check(facts, schema):
        raise EditError("实际看片结果没有完整返回观察内容。")
    if tool == 'inspect_clip' and audio_available is False:
        if (facts['heardSpeech'] != '' or any(
                facts[key]['audioState'] != 'uncertain' or facts[key]['audioDetail'] != ''
                for key in ('startBoundary', 'endBoundary'))):
            raise EditError('实际观察视频没有音轨，不能保存推测的对白、声音或静音判断。')
    # Schema descriptions instruct the observer; they are never observed facts.
    # Reject verbatim metadata rather than turning it into an accepted image fact.
    if any(isinstance(facts[key], str) and spec.get("description")
           and facts[key].strip() == spec["description"].strip()
           for key, spec in schema["properties"].items()):
        raise EditError("实际看片结果把字段说明当作画面事实，分析尚未完成。")
    texts = [*facts["visibleSubjects"], facts["visualForm"]]
    if tool == "inspect_clip":
        texts.append(facts["actionSequence"])
        events = facts["events"]
        # Independent observations can overlap and be grouped by subject.
        # Each explicit interval owns its clock; list order only owns citation IDs.
        # Preserve every item exactly, without sorting, shifting or accumulating.
        if not events or any(not 0 <= e["startIndex"] <= e["endIndex"] < frame_count for e in events):
            raise EditError("连续观察的事件引用没有对应实际帧顺序。")
        for event in events:
            if event['kind'] == 'transition' and event['startIndex'] == event['endIndex']:
                raise EditError('连续观察把单帧状态写成了时间变化。')
            # Keep continuous clip observations under the same action contract
            # as scene analysis. Otherwise a one-line guessed transition can
            # enter through inspect_clip even though scene analysis rejects it.
            from .evidence import ACTION_OBSERVATION, _validate_action_observation
            # Continuous events carry frame citations in addition to the
            # action observation.  Validate only the shared action contract;
            # passing the whole event makes the validator reject its own
            # startIndex/endIndex citation fields as "extra" action fields.
            action = {key: event[key] for key in ACTION_OBSERVATION["properties"]}
            _validate_action_observation(action)
        texts += [e[key] for e in events for key in (
            'subject', 'stateBefore', 'stateAfter', 'observation')]
        # An unchanged state has no transition to describe. Preserve the exact
        # empty value; only explicit states may omit change. Whitespace and
        # missing transition details remain invalid under the shared contract.
        texts += [e['change'] for e in events
                  if e['kind'] != 'state' or e['change'] != '']
        for key in ("startBoundary", "endBoundary"):
            texts.append(facts[key]["visualState"])
            if audio_available is not False:
                texts.append(facts[key]["audioDetail"])
    else:
        texts += facts["objects"]
        # A blurred still may identify a subject without establishing its posture.
        # Preserve that explicit unknown; never manufacture an action from it.
        if facts["action"] != "" or not facts["uncertainty"].strip():
            texts.append(facts["action"])
    if any(not text.strip() for text in texts):
        raise EditError("实际看片结果缺少动作或边界说明。")


def validate_record(record):
    from .clip_frames import CLIP_OBSERVATION_VERSION
    tool = record.get("request", {}).get("tool")
    expected = CLIP_OBSERVATION_VERSION if tool == "inspect_clip" else FRAME_OBSERVATION_VERSION
    if tool not in ("inspect_clip", "inspect_frame") or record.get("methodVersion") != expected:
        raise EditError("这份观察尚未核对当前视听边界，需要重新分析当前素材。")
    facts = record.get("facts")
    audio_available = record.get('media', {}).get('audioAvailable')
    if tool == 'inspect_clip' and type(audio_available) is not bool:
        raise EditError('连续观察缺少实际音轨信息，需要重新分析当前素材。')
    validate_output(facts, tool, len(record.get("media", {}).get("explicitFrames", {}).get("frames", [])),
                    audio_available=audio_available)
    if record.get("factsSha256") != facts_digest(facts):
        raise EditError("观察内容已经变化，不能沿用旧事实。")


def boundary_evidence(records):
    """Host-owned citations; proxy PTS, source frames and endpoint frames stay distinct."""
    entries = []
    for position, record in enumerate(records):
        validate_record(record)
        role = ("selected", "start", "end")[position]
        base = {"sourceId": record["sourceId"], "evidenceId": record["evidenceId"],
                "factsSha256": record["factsSha256"], "sourceRange": [record["sourceStartFrame"], record["sourceEndFrame"]]}
        facts = record["facts"]
        if position:
            entries.append({**base, "id": role, "observation": facts})
            continue
        frames = record["media"]["explicitFrames"]["frames"]
        entries.append({**base, "modality": "visual", "id": "selected:visualForm",
                        "observation": facts["visualForm"]})
        for index, event in enumerate(facts["events"]):
            lo, hi = event["startIndex"], event["endIndex"]
            entries.append({**base, "modality": "visual", "id": f"selected:event:{index}", "observation": event,
                            "proxyFrames": [lo, hi], "proxyTimeSeconds": [frames[lo]["timeSeconds"], frames[hi]["timeSeconds"]]})
        for key in ("startBoundary", "endBoundary"):
            entries.append({**base, "modality": "visual", "id": f"selected:{key}", "observation": facts[key]})
        # Audio citations are deliberately separate from still-frame citations.
        # A visual endpoint cannot be used to prove that speech was or was not heard.
        if record['media']['audioAvailable']:
            for key in ("startBoundary", "endBoundary", "heardSpeech"):
                entries.append({**base, "modality": "audio", "id": f"audio:selected:{key}",
                                "observation": facts[key]})
    return entries

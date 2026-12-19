"""Request-owned scene keys and cue positions with explicit judgments."""
from __future__ import annotations

import copy
import re

from .contract import EditError
from .evidence import STRING, array, obj

NO_DECISION = 'no-decision'


def claim_options(text):
    """Exact source clauses for a model-selected editorial declaration.

    This catalog does not infer mismatches. The model chooses clauses, and
    semantic review still decides whether the proposed picture is relevant.
    """
    if not isinstance(text, str) or not text.strip():
        raise EditError('近似引用目录缺少当前段落原文。')
    return list(dict.fromkeys(m.group().strip() for m in re.finditer(
        r'[^，。！？；：,.!?;:\r\n]+[，。！？；：,.!?;:]*', text) if m.group().strip()))


def decision_slots(cue_count, scene_ids):
    return ({scene_id: [f'{scene_id}/decision/{i}' for i in range(cue_count)]
             for scene_id in scene_ids}, [f'uncertain/{i}' for i in range(cue_count)])


def matrix_schema(cue_count, scene_ids, *, planner_schema_version=4):
    # Define one row shape rather than repeating constraints for every scene.
    # Explicit IDs retain identity when the provider returns rows out of order;
    # decode_decision verifies completeness and scene ownership independently.
    scene_ids = list(scene_ids)
    if planner_schema_version in (3, 4, 5):
        # Identity belongs to required object keys, not model-generated rows.
        # Repeating array-size constraints here made large schemas fail at the
        # relay. The decoder still enforces the exact cue count for every key.
        return obj({scene_id: array(dict(STRING)) for scene_id in scene_ids})
    if planner_schema_version not in (1, 2):
        raise EditError('未知的看片规划格式版本，原记录已保留。')
    row = obj({'sceneId': {**STRING, 'enum': scene_ids},
               'decisionIds': {**array(STRING), 'minItems': cue_count, 'maxItems': cue_count}})
    return {**array(row), 'minItems': len(scene_ids), 'maxItems': len(scene_ids)}


def matrix_order(data):
    cues = data['narration'][0]['speechCues']
    scenes = data['scenes']
    indices = [c['index'] for c in cues]
    ids = [s['id'] for s in scenes]
    if (not indices or any(type(i) is not int for i in indices)
            or indices != list(range(len(cues))) or not ids
            or any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids))):
        raise EditError('当前画面核对目录的短句或场景身份无效。')
    owned, shared = decision_slots(len(cues), ids)
    return {'cueIndices': indices, 'sceneIds': ids,
            'sceneDecisionIds': owned, 'sharedUncertainIds': shared, 'noDecision': NO_DECISION,
            'meaning': 'checks is an array with exactly one explicit sceneId/decisionIds row for every supplied sceneId. Row order never assigns scene identity. decisionIds contains one string per cueIndex in cueIndices order. Each scene may reference only its own sceneDecisionIds or sharedUncertainIds. Slots may be reused across cues in their own scene; slot numbers do not assign cues. Shared records must be uncertain with ranges=[] and evidenceIds=[] and an explicit explanation. Inspect and approved finish explicitly use noDecision in every cell and decisions=[]; noDecision cannot be a review judgment. No host filling, deduplication or identity repair is permitted.'}


def decode_decision(answer, data, *, require_review, planner_schema_version=4, shared_uncertainty_only=False):
    """Resolve only supplied references; never fill, drop or repair a judgment."""
    if not isinstance(answer, dict):
        raise EditError('画面核对决定不是有效对象。')
    rows, decisions = answer.get('checks'), answer.get('decisions')
    order = matrix_order(data)
    if planner_schema_version in (3, 4, 5):
        if (not isinstance(rows, dict) or set(rows) != set(order['sceneIds'])
                or any(not isinstance(refs, list) or len(refs) != len(order['cueIndices'])
                       or any(not isinstance(ref, str) for ref in refs) for refs in rows.values())):
            raise EditError('画面核对关系表未完整保留本次镜头编号与短句位置。')
        # Decode an explicitly versioned representation, never infer a scene
        # from row position or repair an old duplicate-row response.
        rows = [{'sceneId': key, 'decisionIds': value} for key, value in rows.items()]
    elif planner_schema_version not in (1, 2):
        raise EditError('未知的看片规划格式版本，原记录已保留。')
    if (not isinstance(rows, list) or len(rows) != len(order['sceneIds'])
            or any(not isinstance(row, dict) or set(row) != {'sceneId', 'decisionIds'}
                   or not isinstance(row['sceneId'], str) or row['sceneId'] not in order['sceneDecisionIds']
                   or not isinstance(row['decisionIds'], list)
                   or len(row['decisionIds']) != len(order['cueIndices'])
                   or any(not isinstance(reference, str) for reference in row['decisionIds']) for row in rows)
            or len({row['sceneId'] for row in rows}) != len(rows)):
        raise EditError('画面核对关系表未完整保留本次镜头编号与短句位置。')
    matrix = {row['sceneId']: row['decisionIds'] for row in rows}
    explicit_unknowns = {}
    nonjudgment = answer.get('action') == 'inspect' or (require_review and answer.get('action') == 'finish')
    if planner_schema_version in (4, 5):
        if 'uncertainties' not in answer:
            raise EditError('画面核对缺少显式共享未知说明。')
        unknowns = answer['uncertainties']
        if nonjudgment:
            if unknowns is not None:
                raise EditError('看片或批准提交不得携带共享未知判断。')
        else:
            if (not isinstance(unknowns, dict) or set(unknowns) != set(order['sharedUncertainIds'])
                    or any(not isinstance(reason, str) or not reason.strip() for reason in unknowns.values())):
                raise EditError('共享未知说明未按全部短句完整显式提供。')
            # This typed declaration carries only the model's actual unknown
            # explanation. It cannot assert a range, evidence or support.
            explicit_unknowns = {key: {'verdict': 'uncertain', 'observed': reason,
                                      'ranges': [], 'evidenceIds': []}
                                for key, reason in unknowns.items()}
    elif 'uncertainties' in answer:
        raise EditError('旧规划格式不得混入新的共享未知说明。')
    if answer.get('action') == 'inspect' or (require_review and answer.get('action') == 'finish'):
        blank = {scene_id: [NO_DECISION] * len(order['cueIndices']) for scene_id in order['sceneIds']}
        if matrix != blank or decisions != []:
            if answer.get('action') == 'finish':
                raise EditError('完成画面核对只能提交有效审核编号，不能重新生成或改写审核表。')
            raise EditError('看片请求结构或数量不符合本次任务范围。')
        return {**{k: v for k, v in answer.items() if k not in ('decisions', 'uncertainties')}, 'checks': []}
    if not isinstance(decisions, list) or (not decisions and not explicit_unknowns):
        raise EditError('画面核对关系表缺少实际判断记录。')
    indexed = {}
    shared = set(order['sharedUncertainIds'])
    allowed = {scene_id: set(slots) | shared for scene_id, slots in order['sceneDecisionIds'].items()}
    all_ids = set().union(*allowed.values())
    fields = {'id', 'verdict', 'observed', 'ranges', 'evidenceIds'}
    for decision in decisions:
        if (not isinstance(decision, dict) or set(decision) not in (fields, fields | {'approximation'})
                or not isinstance(decision['id'], str) or not decision['id'].strip()
                or decision['id'] in indexed):
            raise EditError('画面核对包含无效或重复的判断记录。')
        if decision['id'] not in all_ids:
            raise EditError('画面核对判断编号不属于本次发布的镜头归属。')
        if planner_schema_version in (4, 5) and decision['id'] in shared:
            raise EditError('共享未知只能来自本次显式未知说明，不能在镜头判断中重定义。')
        if decision['id'] in shared and (decision['verdict'] != 'uncertain'
                or decision['ranges'] != [] or decision['evidenceIds'] != []
                or decision.get('approximation') is not None):
            raise EditError('跨镜头共享判断只能声明无范围、无证据的未知项。')
        if shared_uncertainty_only and decision['verdict'] not in ('supported', 'unsupported'):
            raise EditError('镜头判断只允许已支持或不支持，未知项必须引用显式共享未知说明。')
        indexed[decision['id']] = decision
        if planner_schema_version == 5 and decision.get('approximation') is not None:
            from .contract import validate_approximation
            text = data['narration'][0]['text']
            validate_approximation(decision, text)
            if any(c not in claim_options(text) for c in decision['approximation']['unmatchedClaims']):
                raise EditError('近似声明引用不属于本次原文短句目录。')
    used, checks = set(), []
    declarations = {**indexed, **explicit_unknowns}
    for cue_index in order['cueIndices']:
        for scene_id in order['sceneIds']:
            reference = matrix[scene_id][cue_index]
            if not isinstance(reference, str) or reference not in declarations:
                raise EditError('画面核对关系引用了未返回的判断记录。')
            if reference not in allowed[scene_id]:
                raise EditError('画面核对判断引用的镜头归属不一致。')
            used.add(reference)
            checks.append({'cueIndex': cue_index, 'sceneId': scene_id,
                           **copy.deepcopy({k: v for k, v in declarations[reference].items() if k != 'id'})})
    # Unreferenced mandatory unknown explanations remain in the raw declaration
    # registry; they never become a scene judgment. Every ordinary judgment
    # still must be referenced, exactly as before.
    if used - set(explicit_unknowns) != set(indexed):
        raise EditError('画面核对返回了不属于当前关系表的判断记录。')
    return {**{k: v for k, v in answer.items() if k not in ('decisions', 'uncertainties')}, 'checks': checks}


def is_unused_uncertainty_failure(answer, data, *, require_review):
    """Classify the old ambiguous contract only; never accept its edited reply."""
    try:
        decode_decision(answer, data, require_review=require_review, planner_schema_version=5)
    except EditError as error:
        if str(error) != '画面核对返回了不属于当前关系表的判断记录。':
            return False
    else:
        return False
    used = {reference for row in answer['checks'].values() for reference in row}
    unused = [d for d in answer['decisions'] if d['id'] not in used]
    if not unused or any(d['verdict'] != 'uncertain' or d['ranges'] != []
            or d['evidenceIds'] != [] or d.get('approximation') is not None
            or not isinstance(d['observed'], str) or not d['observed'].strip() for d in unused):
        return False
    # Structural diagnosis only. This copy is neither returned nor committed;
    # the original wire receipt must replay before a new request is issued.
    probe = {**answer, 'decisions': [d for d in answer['decisions'] if d['id'] in used]}
    try:
        decode_decision(probe, data, require_review=require_review, planner_schema_version=5,
                        shared_uncertainty_only=True)
    except EditError:
        return False
    return True

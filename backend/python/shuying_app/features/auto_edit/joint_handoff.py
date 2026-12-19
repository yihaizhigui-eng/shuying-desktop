"""Explicit draft-only handoff across methods; never adopt old approvals."""
from __future__ import annotations

import copy
import math
from pathlib import Path

from .contract import EditError, file_digest, local_file
from .storage import checkpoint_digest, read_json


UNKNOWN_ACTION = {'subject': '', 'kind': 'unknown', 'stateBefore': '', 'stateAfter': '',
                  'change': '', 'certainty': 'uncertain', 'observation': '',
                  'uncertainty': '旧格式没有结构化动作观察，不能据此确认动作。'}
SCENE_FIELDS = ('id', 'sourceId', 'startFrame', 'endFrame', 'start', 'end', 'kind',
                'description', 'location', 'visibleSubjects', 'visualForm', 'evidenceFile',
                'confidence', 'subtitle', 'speech', 'speaker', 'eventType', 'purpose', 'complete')


def pinned_file(path):
    path = local_file(str(path), '草稿交接证据')
    return {'path': str(path), 'sha256': file_digest(path)}


def _read(ref):
    path = local_file(ref['path'], '草稿交接证据')
    if file_digest(path) != ref['sha256']:
        raise EditError('草稿交接的原始证据已变化，未接续旧草稿。')
    return read_json(path)


def _envelope(ref):
    value = _read(ref)
    if value.get('version') != 1 or value.get('digest') != checkpoint_digest(value.get('data')):
        raise EditError('草稿交接的原始检查点损坏。')
    return value


def _scene(value):
    return {key: copy.deepcopy(value[key]) for key in SCENE_FIELDS if key in value}


def _refusal(proof):
    """Tie a historical rejected frame to its actual receipt and source request."""
    blocked, prepared, completed = (_envelope(proof[key]) for key in ('blocked', 'prepared', 'completed'))
    receipt, session = _read(proof['receipt']), _read(proof['session'])
    data = blocked['data']
    if (data.get('reason') not in ('SAFETY', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII')
            or data.get('receiptSha256') != proof['receipt']['sha256']
            or receipt.get('status') != 'failed' or receipt.get('finishReason') != data['reason']
            or receipt.get('error') != data.get('error')
            or blocked['identity'] != Path(proof['receipt']['path']).name.removesuffix('.receipt.json')
            or completed['data'].get('sessionSha256') != proof['session']['sha256']):
        raise EditError('旧拒绝没有对应的真实失败收据和完成记录。')
    from .grounding_resume import GroundingModel
    historical = GroundingModel.__new__(GroundingModel)
    historical.project = Path(completed['data']['project'])
    historical.original_project = historical.project
    if historical.canonical(session) != completed['data']['trace']:
        raise EditError('旧拒绝的完整观察历史与完成记录不一致。')
    matches = [(request, outcome) for turn in session['turns']
               for request in turn.get('executedRequests', [])
               for outcome in turn.get('toolOutcomes', [])
               if request.get('requestId') == outcome.get('requestId') == proof['requestId']]
    if len(matches) != 1:
        raise EditError('旧拒绝缺少唯一的实际执行请求。')
    request, outcome = matches[0]
    prepared_identity = {'request': request, 'sourceId': session['sourceId'],
        'sourceSha256': session['sourceSha256'], 'offset': session['offsetFrame'],
        'length': session['windowFrames'], 'fps': session['fps'], 'clipVersion': 9, 'frameVersion': 4}
    if prepared['identity'] != checkpoint_digest(prepared_identity):
        raise EditError('旧拒绝的实际附件没有绑定到该来源帧。')
    media = local_file(proof['media']['path'], '旧拒绝实际附件')
    digest = file_digest(media)
    if (digest != proof['media']['sha256'] or prepared['data'].get('mediaSha256') != digest
            or len(receipt.get('inputs', [])) != 1 or receipt['inputs'][0].get('sha256') != digest
            or outcome.get('status') != 'blocked' or outcome.get('reason') != data['reason']
            or outcome.get('error') != data['error'] or request.get('tool') != 'inspect_frame'
            or request['endFrame'] != request['startFrame'] + 1
            or receipt.get('stage') != 'frame-observation'
            or receipt.get('requestData') != {'fps': session['fps'], 'durationFrames': 1}):
        raise EditError('旧拒绝的附件、来源请求或阻断原因不一致。')
    return {'sourceId': session['sourceId'], 'sourceSha256': session['sourceSha256'],
            'fps': session['fps'], 'tool': request['tool'],
            'startFrame': session['offsetFrame'] + request['startFrame'],
            'endFrame': session['offsetFrame'] + request['endFrame'],
            'reason': data['reason'], 'error': data['error'],
            'inspectionId': 'handoff-' + proof['requestId']}


def _derive(origin, ancestors=frozenset()):
    checkpoint_sha = origin['checkpoint']['sha256']
    if checkpoint_sha in ancestors:
        raise EditError('草稿交接出现循环来源，未接续。')
    ancestors = ancestors | {checkpoint_sha}
    identity, trace = _read(origin['identity']), _read(origin['trace'])
    checkpoint = _envelope(origin['checkpoint'])
    state = checkpoint['data']
    turns = trace.get('turns', [])
    inherited_turns = 0
    previous = None
    previous_ref = origin.get('previousHandoff')
    if previous_ref is not None:
        from .grounding_resume import GroundingModel
        locator = GroundingModel.__new__(GroundingModel)
        locator.project = locator.original_project = Path(previous_ref['path']).parent
        canonical_previous = _read(previous_ref)
        previous = locator.relocate(canonical_previous)
        verified = _derive(previous['origin'], ancestors)
        if (locator.canonical(verified) != canonical_previous
                or identity.get('handoff') != checkpoint_digest(canonical_previous)
                or identity['inputs'] != canonical_previous['inputs']
                or sorted(identity['digests']) != sorted(previous['digests'])
                or trace.get('handoff') != {
                    'originCheckpointSha256': previous['origin']['checkpoint']['sha256'],
                    'usage': previous['usage']}
                or trace['limits'] != previous['limits']
                or any(state[key] < previous['usage'][key] for key in ('requestedTools', 'reviews'))
                or any(item not in state.get('unavailableInspections', [])
                       for item in canonical_previous['unavailableInspections'])):
            raise EditError('前次草稿交接、累计用量或拒绝记录不一致，未接续。')
        inherited_turns = previous['usage']['planningTurns']
    elif identity.get('handoff') is not None or trace.get('handoff') is not None:
        raise EditError('再次接续缺少前次草稿交接证据，未接续。')
    if (checkpoint.get('identity') != checkpoint_digest(identity) or not turns
            or trace.get('status') not in ('running', 'failed', 'interrupted')
            or [row.get('turn') for row in turns] != list(range(inherited_turns + 1, inherited_turns + len(turns) + 1))
            or state.get('entry') != turns[-1]):
        raise EditError('旧草稿没有连续且与最后检查点一致的规划历史。')
    usage = {'planningTurns': inherited_turns + len(turns), 'requestedTools': state['requestedTools'], 'reviews': state['reviews']}
    limits = trace['limits']
    if trace.get('usage') != usage or any(type(usage[k]) is not int or type(limits.get(limit)) is not int
            or not 0 <= usage[k] <= limits[limit]
            for k, limit in (('planningTurns', 'maxTurns'), ('requestedTools', 'maxTools'), ('reviews', 'maxReviews'))):
        raise EditError('旧草稿的实际用量与原任务上限不一致。')
    inputs = copy.deepcopy(identity['inputs'])
    if inputs.get('timeline') or inputs.get('fixed'):
        raise EditError('当前草稿交接仅支持独立自动剪辑任务，尚不接受手动时间线或固定原声。')
    draft = state['workspace']['draft']
    from .joint_context import PlanningWorkspace
    workspace = PlanningWorkspace(inputs['voices'])
    workspace.seed(draft)
    visual = [_scene(item) for item in inputs['visual']]
    by_id = {item['id']: item for item in visual}
    facts = {item['evidenceId']: item for item in state['facts']}
    for row in draft['narration']:
        for cut in row['cuts']:
            for key in cut['evidenceIds']:
                if key in by_id:
                    continue
                fact = facts.get(key)
                source = next((s for s in inputs['sources'] if s['id'] == fact.get('sourceId')), None) if isinstance(fact, dict) else None
                if (source is None or fact.get('status') != 'done' or fact.get('sourceSha256') != source['sha256']
                        or fact.get('fps') != inputs['fps']
                        or type(fact.get('sourceStartFrame')) is not int or type(fact.get('sourceEndFrame')) is not int
                        or not 0 <= fact['sourceStartFrame'] < fact['sourceEndFrame'] <= math.floor(source['duration'] * inputs['fps'] + 1e-6)):
                    raise EditError('旧草稿引用了无法追溯来源范围的画面。')
                candidate = {'id': key, 'sourceId': fact['sourceId'],
                             'startFrame': fact['sourceStartFrame'], 'endFrame': fact['sourceEndFrame']}
                visual.append(candidate)
                by_id[key] = candidate
    inputs['visual'] = visual
    inputs['offers'] = [{'scene': _scene(item['scene']), 'requestId': item.get('requestId', '')}
                        for item in inputs['offers']]
    inputs['sourceSceneIndex'] = [{**{key: copy.deepcopy(item[key]) for key in
            ('id', 'sourceId', 'startFrame', 'endFrame', 'description', 'location', 'visibleSubjects', 'visualForm')
            if key in item}, 'actionObservation': copy.deepcopy(UNKNOWN_ACTION)}
            for item in inputs['sourceSceneIndex']]
    unavailable = copy.deepcopy(state.get('unavailableInspections', []))
    unavailable.extend(_refusal(proof) for proof in origin.get('refusalProofs', []))
    sources = {s['id']: s for s in inputs['sources']}
    for item in unavailable:
        source = sources.get(item['sourceId'])
        if (source is None or source['sha256'] != item['sourceSha256'] or item['fps'] != inputs['fps']
                or type(item['startFrame']) is not int or type(item['endFrame']) is not int
                or not 0 <= item['startFrame'] < item['endFrame'] <= math.floor(source['duration'] * inputs['fps'] + 1e-6)):
            raise EditError('旧拒绝的来源、帧率或范围与当前素材不一致。')
    return {'version': 1, 'origin': copy.deepcopy(origin), 'inputs': inputs,
            'digests': copy.deepcopy(identity['digests']), 'draft': workspace.draft,
            'usage': usage, 'limits': copy.deepcopy(limits), 'unavailableInspections': unavailable}


def prepare_handoff(checkpoint, identity, trace, *, expected_checkpoint_sha256, refusal_proofs=(), previous_handoff=None):
    """Read only; caller copies required evidence into a new project first."""
    origin = {'checkpoint': pinned_file(checkpoint), 'identity': pinned_file(identity),
              'trace': pinned_file(trace), 'refusalProofs': copy.deepcopy(list(refusal_proofs))}
    if previous_handoff is not None:
        origin['previousHandoff'] = pinned_file(previous_handoff)
    if origin['checkpoint']['sha256'] != expected_checkpoint_sha256:
        raise EditError('旧草稿不是已经确认的保存点，未接续。')
    try:
        return _derive(origin)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise EditError('旧草稿交接材料缺少有效字段，未接续。') from None


def validate_handoff(model, handoff, inputs, digests):
    """Re-derive every inherited value; approval and successful facts stay empty."""
    try:
        canonical = model.canonical(handoff)
        if (handoff.get('version') != 1 or not getattr(model, 'durable_grounding', False)
                or model.binding['inputs'].get('jointHandoff') != checkpoint_digest(canonical)):
            raise EditError('草稿交接未绑定到当前任务，未采用旧结果。')
        expected = _derive(model.relocate(handoff)['origin'])
        if (model.canonical(expected) != canonical or expected['inputs'] != inputs
                or sorted(expected['digests']) != sorted(digests)):
            raise EditError('交接草稿、当前材料或原有用量发生变化，未接续。')
        return expected
    except (KeyError, TypeError, ValueError, AttributeError):
        raise EditError('草稿交接材料损坏，未接续。') from None


def _handoff_locator(directory):
    from .grounding_resume import GroundingModel
    locator = GroundingModel.__new__(GroundingModel)
    locator.project = locator.original_project = Path(directory).resolve()
    return locator


def load_handoff(directory, *, voices, sources, fps, ratio, automatic, timeline, output, opening_original):
    """Authenticate explicit continuation before analysis or planning work."""
    from .sequence_review import input_digests

    directory = Path(directory).resolve()
    canonical_handoff = read_json(directory / 'joint-draft-handoff.json')
    output = copy.deepcopy(output if output is not None else {'width': 1280, 'height': 720, 'fps': fps})
    locator = _handoff_locator(directory)
    try:
        handoff = locator.relocate(canonical_handoff)
        inherited = handoff['inputs']
        current = {'voices': voices, 'sources': sources, 'fps': fps, 'ratio': ratio,
                   'automatic': automatic, 'timeline': timeline, 'output': output,
                   'openingOriginal': opening_original}
        if locator.canonical(current) != {k: canonical_handoff['inputs'][k] for k in current}:
            raise EditError('接续草稿与当前原片、文案、配音或剪辑设置不同，未发送模型请求。')
        expected = _derive(handoff['origin'])
        if (locator.canonical(expected) != canonical_handoff
                or sorted(input_digests(sources, voices, timeline).values()) != sorted(handoff['digests'])):
            raise EditError('接续草稿或原片、配音证据已变化，未重新分析或发送模型请求。')
        source_catalog = [{**{k: copy.deepcopy(v) for k, v in row.items()
                              if k not in ('startFrame', 'endFrame', 'actionObservation')},
                           'kind': 'visual', 'start': row['startFrame'] / fps, 'end': row['endFrame'] / fps}
                          for row in inherited['sourceSceneIndex']]
        return handoff, source_catalog
    except (KeyError, TypeError, ValueError, AttributeError):
        raise EditError('接续草稿材料不完整，未发送模型请求。') from None


def compose_handoff(agent, directory, *, voices, sources, fps, ratio, automatic, timeline, output, opening_original):
    """Enter normal joint planning from an explicit, independently audited draft."""
    from types import SimpleNamespace
    from .grounding_resume import GroundingModel
    from .joint_session import run_joint_session

    handoff, source_catalog = load_handoff(directory, voices=voices, sources=sources, fps=fps,
        ratio=ratio, automatic=automatic, timeline=timeline, output=output, opening_original=opening_original)
    inherited = handoff['inputs']
    model = GroundingModel(agent.model, Path(directory) / 'grounding-evidence',
        {**inherited, 'jointHandoff': checkpoint_digest(_handoff_locator(directory).canonical(handoff))})
    return run_joint_session(SimpleNamespace(model=model, media=agent.media, progress=agent.progress),
        voices, inherited['visual'], inherited['offers'], inherited['fixed'], inherited['routes'], sources,
        fps, ratio, automatic=automatic, timeline=timeline, output=output,
        opening_original=opening_original, source_catalog=source_catalog, handoff=handoff)

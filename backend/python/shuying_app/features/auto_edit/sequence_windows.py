"""Size-planned, overlapping continuous review of every output frame/sample.

Partition before any provider call. A window failure remains a failure; the
ordinary durable model cache owns replay and terminal content refusals.
"""
from __future__ import annotations

import copy
import math
import uuid
from fractions import Fraction
from pathlib import Path

from .contract import EditError, file_digest, local_file, filesystem_path
from .gemini import inline_request_size
from .sequence_audio import (VERSION as AUDIO_VERSION, INSTRUCTION as LISTEN,
    observation_schema, observation_digest, signal, validate_observation)
from .storage import read_checkpoint, write_checkpoint, checkpoint_digest

VERSION = 4
# Same normal short-audio protocol used by source-dialogue analysis; never a response to a refusal.
AUDIO_OBSERVATION_SECONDS = 15
AUDIO_TIMELINE_VERSION = 2
CONTEXT_SECONDS = 2
# A complete 8192-token observation is also included in the following requests.
# Reserve before listening, and still measure the actual assembled request.
OBSERVATION_RESERVE = 8192 * 32
WINDOW_RULE = """本次附件是完整成片中一个连续窗口，前后有重叠，所有窗口合起来覆盖整片。
timeline、locationClock、captionFrames及回复定位全部使用当前附件的局部时钟，从0开始；不能返回整片的时间位置。
检查完整附件，包括窗口重叠处的实际接点。windowContext给出本窗核心范围和整片位置，仅用于上下文，不能用它改写回复定位。
窗口截断的句子、动作和字幕仅审核附件实际包含的部分，不把附件边缘本身当成剪辑中断；真实剪辑接点仍须核对。
storyContext只说明整片目标次序，不是实际观看事实，不能据此声称看到了附件以外的画面或声音。"""


def _size(instruction, data, schema, files, fps):
    return inline_request_size(instruction, data, schema, files, video_fps=fps)


def needs_windows(model, visual, frames, prepared, data, frame_count, fps):
    from .sequence_review import INSTRUCTION, AUDIO_INSTRUCTION, CHECKS, review_schema, audio_review_schema
    limit = getattr(model, 'max_bytes', None)
    if limit is None:  # Explicit test adapters without a transport contract.
        return False
    audio, measured, _ = prepared
    visual_size = _size(INSTRUCTION, data, review_schema(frame_count, tuple(k for k in CHECKS if k != 'soundContinuity')),
                        [visual, *[Path(f['file']) for f in frames['frames']]], fps)
    audio_size = _size(AUDIO_INSTRUCTION, data, audio_review_schema(frame_count, measured), [audio], fps)
    # The per-attachment check in Gemini also reserves 64KiB.
    files = [visual, audio, *[Path(f['file']) for f in frames['frames']]]
    return max(visual_size, audio_size) + OBSERVATION_RESERVE > limit or any(
        filesystem_path(p).stat().st_size * 4 / 3 > limit - 65536 for p in files)


def _sample(frame, fps):
    return round(Fraction(frame * 48000) / Fraction(str(fps)))


def local_data(data, caption_frames, start, end, core_start, core_end, measured):
    """Create one local clock. Never mix global moments with local schema bounds."""
    fps = data['locationClock']['fps']
    result = copy.deepcopy(data)
    result.pop('soundObservation', None)
    result['storyContext'] = [{'id': b['id'], 'kind': b['kind'], 'text': b['text']} for b in data['timeline']]
    result['timeline'] = []
    for original in data['timeline']:
        if original['endFrame'] <= start or original['startFrame'] >= end:
            continue
        block = copy.deepcopy(original)
        first, last = max(start, block['startFrame']), min(end, block['endFrame'])
        block.update(startFrame=first - start, endFrame=last - start,
                     start=(first - start) / fps, end=(last - start) / fps,
                     partial=first != original['startFrame'] or last != original['endFrame'])
        block['shots'] = []
        for old_shot in original['shots']:
            a, b = max(start, old_shot['startFrame']), min(end, old_shot['endFrame'])
            if a >= b:
                continue
            shot = copy.deepcopy(old_shot)
            shot.update(startFrame=a - start, endFrame=b - start, start=(a - start) / fps, end=(b - start) / fps)
            if 'sourceIn' in old_shot and 'sourceOut' in old_shot:
                rate = (old_shot['sourceOut'] - old_shot['sourceIn']) / (old_shot['end'] - old_shot['start'])
                shot['sourceIn'] = old_shot['sourceIn'] + (a / fps - old_shot['start']) * rate
                shot['sourceOut'] = old_shot['sourceIn'] + (b / fps - old_shot['start']) * rate
            block['shots'].append(shot)
        block['captions'] = []
        for cue in original['captions']:
            a = max(first / fps, original['start'] + cue['start'])
            b = min(last / fps, original['start'] + cue['end'])
            if a < b:
                block['captions'].append({**cue, 'start': a - first / fps, 'end': b - first / fps})
        result['timeline'].append(block)
    result['audioRoles'] = [{**r, 'startFrame': max(start, r['startFrame']) - start,
                            'endFrame': min(end, r['endFrame']) - start}
                           for r in data['audioRoles'] if r['startFrame'] < end and r['endFrame'] > start]
    for role in result['audioRoles']:
        original = next(r for r in data['audioRoles'] if r['blockId'] == role['blockId'])
        if 'sourceRange' in original:
            a, b = original['sourceRange']
            rate = (b - a) / (original['endFrame'] - original['startFrame'])
            role['sourceRange'] = [a + (start + role[k] - original['startFrame']) * rate
                                   for k in ('startFrame', 'endFrame')]
    result['duration'] = (end - start) / fps
    result['clock'] = {'videoFrames': end - start, 'pcmSamples': measured['frames'], 'fps': fps, 'sampleRate': 48000}
    result['locationClock'] = {'fps': fps, 'frameCount': end - start, 'endExclusive': True}
    result['windowContext'] = {'globalStartFrame': start, 'globalEndFrame': end,
        'coreStartFrame': core_start - start, 'coreEndFrame': core_end - start,
        'fullFrameCount': data['locationClock']['frameCount'], 'contextSeconds': CONTEXT_SECONDS}
    frames = [f for f in caption_frames['frames'] if start <= f['frameIndex'] < end]
    result['captionFrames'] = {'sampling': caption_frames['sampling'], 'frames': [
        {k: v for k, v in f.items() if k not in ('file', 'frameIndex', 'timeSeconds')}
        | {'filename': Path(f['file']).name, 'frameIndex': f['frameIndex'] - start,
           'timeSeconds': (f['frameIndex'] - start) / fps} for f in frames]}
    return result, [Path(f['file']) for f in frames]


def prepare_window(media, visual, audio, directory, start, end, samples, fps):
    identity = {'version': VERSION, 'visualSha256': file_digest(visual), 'audioSha256': file_digest(audio),
                'startFrame': start, 'endFrame': end, 'startSample': samples[0], 'endSample': samples[1], 'fps': fps}
    saved = read_checkpoint(directory / 'prepared.json', identity)
    if saved is None:
        if filesystem_path(directory).exists():
            raise EditError('连续分窗审核素材未完整提交，已保留现场。')
        staging = directory.with_name('prepare-' + uuid.uuid4().hex)
        filesystem_path(staging).mkdir(parents=True)
        v, a = staging / 'picture.mp4', staging / 'soundtrack.flac'
        media.ff('-ss', f'{start / fps:.12f}', '-i', visual, '-map', '0:v:0', '-frames:v', str(end - start),
                 '-an', '-c:v', 'libx264', '-crf', '18', '-preset', 'fast', '-pix_fmt', 'yuv420p', v)
        media.ff('-i', audio, '-map', '0:a:0', '-af',
                 f'atrim=start_sample={samples[0]}:end_sample={samples[1]},asetpts=PTS-STARTPTS',
                 '-c:a', 'flac', '-sample_fmt', 's16', a)
        import json
        info = json.loads(media.run([media.ffprobe, '-v', 'error', '-select_streams', 'v:0',
            '-count_frames', '-show_entries', 'stream=nb_read_frames,r_frame_rate', '-of', 'json', v]))['streams']
        if (len(info) != 1 or int(info[0]['nb_read_frames']) != end - start
                or Fraction(info[0]['r_frame_rate']) != Fraction(str(fps)) or media.probe(v)['audio']):
            raise EditError('连续分窗审核画面时钟或无声边界不符。')
        measured = signal(a)
        if measured['frames'] != samples[1] - samples[0]:
            raise EditError('连续分窗审核声音采样长度不符。')
        saved = {'decodedSignal': measured, 'files': {p.name: file_digest(p) for p in (v, a)}}
        write_checkpoint(staging / 'prepared.json', identity, saved)
        filesystem_path(staging).rename(filesystem_path(directory))
    for name, digest in saved['files'].items():
        if file_digest(local_file(str(directory / name), '连续分窗素材')) != digest:
            raise EditError('已提交连续分窗审核素材已经变化。')
    return (directory / 'picture.mp4').resolve(), (directory / 'soundtrack.flac').resolve(), saved['decodedSignal']


def plan_windows(media, model, visual, caption_frames, prepared, data, directory):
    from .sequence_review import INSTRUCTION, AUDIO_INSTRUCTION, CHECKS, review_schema, audio_review_schema
    audio, full_signal, _ = prepared
    count, fps = data['locationClock']['frameCount'], data['locationClock']['fps']
    limit = model.max_bytes
    context = max(1, math.ceil(CONTEXT_SECONDS * fps))
    # Estimate only chooses initial work units; actual serialized bytes decide.
    raw = filesystem_path(visual).stat().st_size + filesystem_path(audio).stat().st_size + sum(filesystem_path(Path(f['file'])).stat().st_size for f in caption_frames['frames'])
    parts = max(1, math.ceil(raw * 4 / 3 / max(1, limit - OBSERVATION_RESERVE - 65536)))
    parts = min(parts, count)
    cores = [(i * count // parts, (i + 1) * count // parts) for i in range(parts)]
    windows = []
    while cores:
        first, last = cores.pop(0)
        start, end = max(0, first - context), min(count, last + context)
        samples = (_sample(start, fps), full_signal['frames'] if end == count else _sample(end, fps))
        folder = directory / f'frames-{start}-{end}'
        v, a, measured = prepare_window(media, visual, audio, folder, start, end, samples, fps)
        local, images = local_data(data, caption_frames, start, end, first, last, measured)
        schemas = [observation_schema(measured), review_schema(end - start, tuple(k for k in CHECKS if k != 'soundContinuity')),
                   audio_review_schema(end - start, measured)]
        sizes = [_size(LISTEN, {'decodedSignal': measured}, schemas[0], [a], data['requestedVideoFps']),
                 _size(INSTRUCTION + '\n' + WINDOW_RULE, local, schemas[1], [v, *images], data['requestedVideoFps']) + OBSERVATION_RESERVE,
                 _size(AUDIO_INSTRUCTION + '\n' + WINDOW_RULE, _audio_data(local, measured, {}), schemas[2], [a], data['requestedVideoFps']) + OBSERVATION_RESERVE]
        attachments_fit = all(filesystem_path(p).stat().st_size * 4 / 3 <= limit - 65536 for p in [v, a, *images])
        if max(sizes) > limit or not attachments_fit:
            if last - first <= 1:
                raise EditError('单个连续审片接点及原尺寸字幕仍超请求上限，未发送不完整证据。')
            middle = (first + last) // 2
            cores[0:0] = [(first, middle), (middle, last)]
            continue
        windows.append({'startFrame': start, 'endFrame': end, 'coreStartFrame': first, 'coreEndFrame': last,
            'startSample': samples[0], 'endSample': samples[1], 'video': str(v), 'audio': str(a),
            'videoSha256': file_digest(v), 'audioSha256': file_digest(a), 'decodedSignal': measured,
            'plannedRequestBytes': sizes, 'data': local, 'images': [str(p) for p in images]})
    return windows


def _audio_data(local, measured, observation):
    return {'timeline': [{k: b[k] for k in ('id', 'kind', 'text', 'startFrame', 'endFrame', 'partial')} for b in local['timeline']],
        'audioRoles': local['audioRoles'], 'locationClock': local['locationClock'],
        'windowContext': local['windowContext'], 'decodedSignal': measured, 'soundObservation': observation}


def merge_observations(windows, key):
    result = {'summary': '\n'.join(f"[{w['startSample']}:{w['endSample']}] {w[key]['summary']}" for w in windows),
              'speech': [], 'otherSounds': [], 'silences': []}
    for index, window in enumerate(windows):
        for name in ('speech', 'otherSounds', 'silences'):
            for item in window[key][name]:
                event = {**item, 'startSample': window['startSample'] + item['startSample'],
                         'endSample': window['startSample'] + item['endSample']}
                if name == 'speech':
                    event['speakerId'] = f"window-{index}:{event['speakerId']}"
                result[name].append(event)
    return result


def _split_audio_window(media, audio, window, directory, parts):
    """Prepare every planned PCM range before sending any child request."""
    first, last = window['startSample'], window['endSample']
    if type(first) is not int or type(last) is not int or not 0 <= first < last:
        raise EditError('声音观察拆分的父级采样边界无效。')
    if parts < 2 or last - first < parts:
        raise EditError('声音观察拆分后没有足够的实际采样。')
    root = directory / ('audio-split-' + checkpoint_digest({
        'audio': window['audioSha256'], 'startSample': first, 'endSample': last,
        'parts': parts}))
    filesystem_path(root).mkdir(parents=True, exist_ok=True)
    children = []
    for index in range(parts):
        start = first + (last - first) * index // parts
        end = first + (last - first) * (index + 1) // parts
        child_dir = root / f'{index}-{start}-{end}'
        audio_path = child_dir / 'soundtrack.flac'
        identity = {'version': VERSION, 'sourceSha256': file_digest(audio),
                    'startSample': start, 'endSample': end, 'parts': parts}
        saved = read_checkpoint(child_dir / 'prepared.json', identity)
        if saved is None:
            if filesystem_path(child_dir).exists():
                raise EditError('声音拆分素材缺少完整提交记录，原材料已保留。')
            staging = child_dir.with_name('prepare-' + uuid.uuid4().hex)
            filesystem_path(staging).mkdir(parents=True)
            staged_audio = staging / audio_path.name
            media.ff('-i', audio, '-map', '0:a:0', '-af',
                     f'atrim=start_sample={start - first}:end_sample={end - first},asetpts=PTS-STARTPTS',
                     '-c:a', 'flac', '-sample_fmt', 's16', staged_audio)
            measured = signal(staged_audio)
            if measured['frames'] != end - start:
                raise EditError('声音拆分后的实际采样长度不符。')
            saved = {'file': audio_path.name, 'sha256': file_digest(staged_audio),
                     'decodedSignal': measured}
            write_checkpoint(staging / 'prepared.json', identity, saved)
            filesystem_path(staging).rename(filesystem_path(child_dir))
        path = child_dir / saved['file']
        if file_digest(local_file(str(path), '声音拆分素材')) != saved['sha256'] or signal(path) != saved['decodedSignal']:
            raise EditError('已保存的声音拆分素材已经变化。')
        children.append({'startSample': start, 'endSample': end, 'audio': path,
                         'sha256': saved['sha256'], 'decodedSignal': saved['decodedSignal']})
    if children[0]['startSample'] != first or children[-1]['endSample'] != last or any(
            a['endSample'] != b['startSample'] for a, b in zip(children, children[1:])):
        raise EditError('声音拆分子段没有连续覆盖父级采样范围。')
    return children


def _observe_audio(agent, audio, measured, window, directory, generate):
    """Plan short continuous audio observations before calling the provider."""
    limit = AUDIO_OBSERVATION_SECONDS * measured['sampleRate']
    parts = math.ceil(measured['frames'] / limit)
    if parts == 1:
        answer = generate('sequence-audio-observation', LISTEN, {'decodedSignal': measured},
                          observation_schema(measured), [audio])
        validate_observation(answer, measured)
        return answer, {'parent': None, 'children': []}
    children = _split_audio_window(agent.media, audio, window, directory, parts)
    evidence = []
    for child in children:
        answer = generate('sequence-audio-observation', LISTEN,
                          {'decodedSignal': child['decodedSignal']},
                          observation_schema(child['decodedSignal']), [child['audio']],
                          request_step={'kind': 'planned-window-audio',
                                        'parentStartSample': window['startSample'],
                                        'parentEndSample': window['endSample'],
                                        'startSample': child['startSample'],
                                        'endSample': child['endSample']})
        validate_observation(answer, child['decodedSignal'])
        evidence.append({'startSample': child['startSample'], 'endSample': child['endSample'],
                         'audio': str(child['audio']), 'sha256': child['sha256'],
                         'decodedSignal': child['decodedSignal'], 'observation': answer})
    merged = _merge_split_observations(evidence, window['startSample'])
    validate_observation(merged, measured)
    return merged, {'parent': {'startSample': window['startSample'], 'endSample': window['endSample'],
                               'maxChildSamples': limit}, 'children': evidence}


def _merge_split_observations(children, first):
    merged = {'summary': '\n'.join(
        f"[{child['startSample'] - first}:{child['endSample'] - first}] {child['observation']['summary']}"
        for child in children), 'speech': [], 'otherSounds': [], 'silences': []}
    for child in children:
        for name in ('speech', 'otherSounds', 'silences'):
            for item in child['observation'][name]:
                merged[name].append({**item,
                    'startSample': item['startSample'] + child['startSample'] - first,
                    'endSample': item['endSample'] + child['startSample'] - first})
    return merged


def merge_checks(windows):
    from .sequence_review import CHECKS
    result = {}
    for key in CHECKS:
        items = [w['checks'][key] for w in windows]
        verdict = 'fail' if any(i['verdict'] == 'fail' for i in items) else 'uncertain' if any(i['verdict'] == 'uncertain' for i in items) else 'pass'
        moments = []
        for window, item in zip(windows, items):
            for old in item['moments']:
                moment = {k: copy.deepcopy(v) for k, v in old.items() if k not in ('start', 'end')}
                moment.update(startFrame=old['startFrame'] + window['startFrame'], endFrame=old['endFrame'] + window['startFrame'])
                moments.append(moment)
        result[key] = {'verdict': verdict, 'reason': '\n'.join(f"[{w['startFrame']}:{w['endFrame']}] {i['reason']}" for w, i in zip(windows, items)), 'moments': moments}
        if key == 'actionMeaning' and verdict == 'uncertain' and all(i.get('approximationAccepted') is True for i in items if i['verdict'] == 'uncertain'):
            result[key]['approximationAccepted'] = True
    return result


def review_windows(agent, visual, caption_frames, prepared, data, directory, preview_hash):
    from .sequence_review import INSTRUCTION, AUDIO_INSTRUCTION, CHECKS, review_schema, audio_review_schema, validate_checks
    windows = plan_windows(agent.media, agent.model, visual, caption_frames, prepared, data, directory)
    for index, window in enumerate(windows):
        agent.progress('planning', f'连续审片 · 检查声画 {index + 1} / {len(windows)} 段', index / len(windows))
        measured, local = window['decodedSignal'], window['data']
        audio, video = Path(window['audio']), Path(window['video'])
        def generate(stage, instruction, payload, schema, files, request_step=None):
            size = _size(instruction, payload, schema, files, data['requestedVideoFps'])
            if size > agent.model.max_bytes:
                raise EditError('连续分窗审核的完整请求仍超出预先规划容量，未发送付费请求。')
            sizes = window.setdefault('actualRequestBytes', {})
            sizes[stage] = max(size, sizes.get(stage, 0))
            kwargs = {'media': files, 'video_fps': data['requestedVideoFps'],
                      'expected_media_sha256': {str(p): file_digest(p) for p in files},
                      'max_tokens': 8192}
            if request_step is not None:
                kwargs['request_step'] = request_step
            return agent.model.generate(stage, instruction, payload, schema, **kwargs)
        neutral, split_evidence = _observe_audio(agent, audio, measured,
                                                 window, directory, generate)
        window['neutralObservation'] = neutral
        window['audioObservationSplit'] = split_evidence
        local = {**local, 'soundObservation': neutral}
        visual_checks = tuple(k for k in CHECKS if k != 'soundContinuity')
        visual_answer = generate('sequence-review', INSTRUCTION + '\n' + WINDOW_RULE, local,
            review_schema(window['endFrame'] - window['startFrame'], visual_checks), [video, *map(Path, window['images'])])
        if not isinstance(visual_answer, dict) or set(visual_answer.get('checks', {})) != set(visual_checks):
            raise EditError('连续分窗画面审核缺少完整结果或混入声音判断。')
        sound_answer = generate('sequence-audio-review', AUDIO_INSTRUCTION + '\n' + WINDOW_RULE,
            _audio_data(local, measured, neutral), audio_review_schema(window['endFrame'] - window['startFrame'], measured), [audio])
        if not isinstance(sound_answer, dict) or set(sound_answer.get('checks', {})) != {'soundContinuity'}:
            raise EditError('连续分窗声音审核缺少完整结果或混入画面判断。')
        validate_observation(sound_answer.get('observations'), measured)
        window['reviewObservation'] = sound_answer['observations']
        window['checks'] = validate_checks({'checks': {**visual_answer['checks'], **sound_answer['checks']}},
            {'blocks': local['timeline']}, local['clock'])
        for check in window['checks'].values():
            for moment in check['moments']:
                moment.pop('start', None)
                moment.pop('end', None)
    audio, measured, digest = prepared
    observations = merge_observations(windows, 'neutralObservation')
    validate_observation(observations, measured)
    sound = {'version': AUDIO_VERSION, 'file': str(audio), 'sha256': digest, 'previewSha256': preview_hash,
             'decodedSignal': measured, 'observations': observations, 'observationSha256': observation_digest(observations)}
    combined = merge_checks(windows)
    review_observations = merge_observations(windows, 'reviewObservation')
    validate_observation(review_observations, measured)
    evidence = {'version': VERSION, 'previewSha256': preview_hash, 'maxRequestBytes': agent.model.max_bytes,
                'fullFrameCount': data['locationClock']['frameCount'], 'fps': data['locationClock']['fps'], 'windows': windows}
    return sound, {'checks': combined}, {'checks': {'soundContinuity': combined['soundContinuity']}, 'observations': review_observations}, evidence


def verify_windows(receipt, plan):
    """Recheck complete coverage, overlap, clocks, source bytes and aggregation."""
    from .sequence_review import validate_checks
    evidence = receipt.get('sequenceWindows')
    if (not isinstance(evidence, dict) or evidence.get('version') != VERSION
            or checkpoint_digest(evidence) != receipt.get('sequenceWindowsSha256')
            or evidence.get('previewSha256') != receipt['previewSha256']
            or evidence.get('fullFrameCount') != receipt['clock']['videoFrames'] or evidence.get('fps') != receipt['clock']['fps']):
        raise EditError('连续分窗审核证据已变化或不属于当前成片。')
    windows, cursor, previous = evidence.get('windows'), 0, None
    if not isinstance(windows, list) or not windows:
        raise EditError('连续分窗审核缺少完整覆盖。')
    total_samples = receipt['soundObservation']['decodedSignal']['frames']
    for window in windows:
        first, last, start, end = [window[k] for k in ('coreStartFrame', 'coreEndFrame', 'startFrame', 'endFrame')]
        if (any(type(n) is not int for n in (first, last, start, end)) or first != cursor
                or not 0 <= start <= first < last <= end <= evidence['fullFrameCount']
                or start != max(0, first - math.ceil(CONTEXT_SECONDS * evidence['fps']))
                or end != min(evidence['fullFrameCount'], last + math.ceil(CONTEXT_SECONDS * evidence['fps']))
                or (previous is not None and not start < first < previous['endFrame'])
                or window['startSample'] != _sample(start, evidence['fps'])
                or window['endSample'] != (total_samples if end == evidence['fullFrameCount'] else _sample(end, evidence['fps']))):
            raise EditError('连续分窗审核存在未覆盖的帧、采样或接点。')
        for key in ('audio', 'video'):
            if file_digest(local_file(window[key], '连续分窗素材')) != window[key + 'Sha256']:
                raise EditError('连续分窗审核附件已经变化。')
        if signal(Path(window['audio'])) != window['decodedSignal']:
            raise EditError('连续分窗审核声音测量已经变化。')
        for key in ('neutralObservation', 'reviewObservation'):
            validate_observation(window[key], window['decodedSignal'])
        split = window.get('audioObservationSplit', {'parent': None, 'children': []})
        if not isinstance(split, dict) or not isinstance(split.get('children'), list):
            raise EditError('连续分窗声音拆分证据无效。')
        parent = split.get('parent')
        if parent is None:
            if (split['children'] or window['decodedSignal']['frames'] >
                    AUDIO_OBSERVATION_SECONDS * window['decodedSignal']['sampleRate']):
                raise EditError('连续分窗声音拆分缺少父级证据。')
        else:
            if (not isinstance(parent, dict) or parent.get('maxChildSamples') != AUDIO_OBSERVATION_SECONDS * window['decodedSignal']['sampleRate']
                    or parent.get('startSample') != window['startSample'] or parent.get('endSample') != window['endSample']):
                raise EditError('连续分窗声音拆分父级边界不符。')
            children = split['children']
            if len(children) != math.ceil(window['decodedSignal']['frames'] / parent['maxChildSamples']):
                raise EditError('连续分窗声音拆分证据未覆盖父级范围。')
            sample_cursor = parent['startSample']
            for child in children:
                if (not isinstance(child, dict) or type(child.get('startSample')) is not int
                        or type(child.get('endSample')) is not int
                        or child['startSample'] != sample_cursor
                        or not sample_cursor < child['endSample'] <= min(parent['endSample'], sample_cursor + parent['maxChildSamples'])):
                    raise EditError('连续分窗声音拆分证据存在采样空洞。')
                path = local_file(child.get('audio'), '连续分窗声音子段')
                if file_digest(path) != child.get('sha256'):
                    raise EditError('连续分窗声音子段已经变化。')
                child_signal = signal(path)
                if (child_signal != child.get('decodedSignal')
                        or child_signal['frames'] != child['endSample'] - sample_cursor):
                    raise EditError('连续分窗声音子段的实测采样不符。')
                validate_observation(child.get('observation'), child_signal)
                sample_cursor = child['endSample']
            if (sample_cursor != parent['endSample']
                    or _merge_split_observations(children, parent['startSample']) != window['neutralObservation']):
                raise EditError('连续分窗声音拆分汇总与实际子段不一致。')
        validate_checks({'checks': window['checks']}, {'blocks': window['data']['timeline']}, window['data']['clock'])
        if (set(window.get('actualRequestBytes', {})) != {'sequence-audio-observation', 'sequence-review', 'sequence-audio-review'}
                or max(window['actualRequestBytes'].values()) > evidence['maxRequestBytes']):
            raise EditError('连续分窗审核缺少完整的限额检查。')
        cursor, previous = last, window
    if cursor != evidence['fullFrameCount']:
        raise EditError('连续分窗审核缺少片尾。')
    checks = validate_checks({'checks': merge_checks(windows)}, plan, receipt['clock'])
    if (checks != receipt['checks'] or merge_observations(windows, 'neutralObservation') != receipt['soundObservation']['observations']
            or merge_observations(windows, 'reviewObservation') != receipt['soundReviewObservations']):
        raise EditError('连续分窗审核汇总与实际逐段结果不一致。')

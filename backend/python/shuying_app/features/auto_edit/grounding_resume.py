"""Durable raw provider responses, scoped to one project's visual grounding.

Replaying validated successful steps reconstructs the original inspection
history without another provider call or a larger turn/tool/connection budget.
"""
from __future__ import annotations

import copy
import threading
import uuid
from pathlib import Path

from .contract import EditError, file_digest, filesystem_path, local_file
from .storage import checkpoint_digest, read_checkpoint, read_json, write_checkpoint, write_json


class GroundingModel:
    durable_grounding = True

    @property
    def max_bytes(self):
        """Plan against the same aggregate limit enforced by the transport."""
        return self.client.max_bytes

    def __init__(self, client, directory, inputs):
        from . import AGENT_VERSION
        from .skillbook import OWNED_SKILLS, read_skill
        self.client, self.model = client, client.model
        self.evidence_dir = Path(directory).resolve()
        self.project = self.evidence_dir.parent
        self.original_project = self.project
        self._lock, self._request_locks = threading.Lock(), {}
        self.reused_calls = 0
        self.frame_state_migration = None
        package = Path(__file__).parent
        methods = {p.name: file_digest(p) for p in sorted(package.glob('*' + Path(__file__).suffix))}
        self.binding = self.canonical({"version": 1, "agentVersion": AGENT_VERSION,
            "model": self.model, "methods": methods,
            "provider": getattr(client, 'base_url', ''),
            "skills": {name: read_skill(name)['sha256'] for name in OWNED_SKILLS}, "inputs": inputs})
        filesystem_path(self.evidence_dir).mkdir(parents=True, exist_ok=True)
        path = self.evidence_dir / 'binding.json'
        self.legacy_joint_turns = 0
        self.retained_joint_turns = 0
        self.rejected_joint_turn = None
        self.legacy_diagnostic_turns = 0
        self.legacy_context_turns = 0
        self.rejected_context_read = None
        self.legacy_feedback_turns = 0
        self.rejected_feedback_turn = None
        self.legacy_source_use_turns = 0
        self.rejected_source_use_turn = None
        self.legacy_event_diagnostic_turns = 0
        self.rejected_event_diagnostic_turn = None
        self.legacy_inspection_turns = 0
        self.rejected_inspection_turn = None
        if filesystem_path(path).is_file() and read_json(path).get('identity') != checkpoint_digest(self.binding):
            from .grounding_compat import compatible_binding
            self.binding, saved = compatible_binding(path, self.binding, Path(__file__).suffix)
            if AGENT_VERSION == 154:
                self.frame_state_migration = read_json(path.with_name('compatibility-154-from-153.json'))['data']
            if AGENT_VERSION in (153, 154) and path.with_name('compatibility-153-from-152.json').is_file():
                adoption = read_json(path.with_name('compatibility-153-from-152.json'))['data']
                self.legacy_source_use_turns = (adoption['legacySourceUseTurns']
                    + (1 if adoption.get('pendingSourceUseTurn') is not None else 0))
                self.rejected_source_use_turn = adoption['rejectedSourceUseTurn']
            if AGENT_VERSION in (152, 153, 154) and path.with_name('compatibility-152-from-151.json').is_file():
                adoption = read_json(path.with_name('compatibility-152-from-151.json'))['data']
                self.legacy_event_diagnostic_turns = (adoption['legacyEventDiagnosticTurns']
                    + (1 if adoption.get('pendingEventDiagnosticTurn') is not None else 0))
                self.rejected_event_diagnostic_turn = adoption['rejectedEventDiagnosticTurn']
            if AGENT_VERSION in (151, 152, 153, 154) and path.with_name('compatibility-151-from-150.json').is_file():
                adoption = read_json(path.with_name('compatibility-151-from-150.json'))['data']
                self.legacy_inspection_turns = adoption['legacyInspectionTurns']
                self.rejected_inspection_turn = adoption['rejectedInspectionTurn']
            if AGENT_VERSION in (150, 151, 152, 153, 154) and path.with_name('compatibility-150-from-149.json').is_file():
                adoption = read_json(path.with_name('compatibility-150-from-149.json'))['data']
                self.legacy_feedback_turns = adoption['legacyFeedbackTurns']
                self.rejected_feedback_turn = adoption['rejectedFeedbackTurn']
            if AGENT_VERSION in (149, 150, 151, 152, 153, 154) and path.with_name('compatibility-149-from-148.json').is_file():
                adoption = read_json(path.with_name('compatibility-149-from-148.json'))['data']
                self.legacy_context_turns = adoption['legacyContextTurns']
                self.rejected_context_read = adoption['rejectedContextRead']
            if AGENT_VERSION == 126:
                self.legacy_joint_turns = read_json(path.with_name('compatibility-126-from-125.json'))['data']['legacyJointTurns']
            if AGENT_VERSION in (127, 128):
                adoption = read_json(path.with_name(f'compatibility-{AGENT_VERSION}-from-{AGENT_VERSION-1}.json'))['data']
                self.legacy_joint_turns = adoption['legacyJointTurns']
                self.retained_joint_turns = adoption['retainedJointTurns']
                self.rejected_joint_turn = adoption['rejectedJointTurn']
                if AGENT_VERSION == 128:
                    self.legacy_diagnostic_turns = adoption['legacyDiagnosticTurns']
        else:
            saved = read_checkpoint(path, self.binding)
        if saved is None:
            write_checkpoint(path, self.binding, {"bound": True, "originalProject": str(self.project)})
        else:
            self.original_project = Path(saved['originalProject'])

    def canonical(self, value, roots=()):
        if isinstance(value, dict):
            result = {self.canonical(k, roots): self.canonical(v, roots) for k, v in value.items()}
            if ({'kind', 'text', 'start', 'end', 'captionSource'}.issubset(value)
                    and ('audio' in value if value['kind'] == 'narration' else 'shots' in value)):
                from .captions import caption_source
                if value['captionSource'] == caption_source(value):
                    result['captionSource'] = caption_source(result)
            return result
        if isinstance(value, (list, tuple)):
            return [self.canonical(v, roots) for v in value]
        if isinstance(value, str):
            for root in dict.fromkeys((str(self.project), str(self.original_project), *roots)):
                if not root:
                    continue
                if value == root or value.startswith(root + '\\') or value.startswith(root + '/'):
                    return '$PROJECT/' + value[len(root):].lstrip('/\\').replace('\\', '/')
        return value

    def relocate(self, value, roots=()):
        """Resolve only this bound project's saved locators after a copy."""
        if isinstance(value, dict):
            return {self.relocate(k, roots): self.relocate(v, roots) for k, v in value.items()}
        if isinstance(value, list):
            return [self.relocate(v, roots) for v in value]
        if isinstance(value, str):
            normalized = self.canonical(value, roots)
            if normalized.startswith('$PROJECT/'):
                relative = Path(normalized[len('$PROJECT/'):])
                target = (self.project / relative).resolve()
                if not target.is_relative_to(self.project):
                    raise EditError('续跑材料路径越出当前项目，未采用旧记录。')
                return str(target)
        return value

    def commit_record(self, path, value):
        """Verify saved audit bytes before relocating a reconstructed record."""
        identity = {'binding': checkpoint_digest(self.binding), 'path': self.canonical(str(path.resolve()))}
        checkpoint = path.with_name(path.name + '.completed.json')
        saved = read_checkpoint(checkpoint, identity)
        current = self.canonical(value)
        if saved is not None:
            if (file_digest(local_file(str(path), '审核记录')) != saved['sha256']
                    or self.canonical(read_json(path), (saved['project'],)) != saved['value']
                    or saved['value'] != current):
                raise EditError('已完成审核记录已经变化，未覆盖原始证据。')
        elif filesystem_path(path).exists() and self.canonical(read_json(path)) != current:
            raise EditError('审核记录与当前真实重建结果不同，原记录已保留。')
        if not filesystem_path(path).exists() or read_json(path) != value:
            write_json(path, value)
        write_checkpoint(checkpoint, identity, {'value': current, 'sha256': file_digest(path), 'project': str(self.project)})

    def prepare_sequence(self, media, plan, directory, preserved, progress):
        """Commit the actual preview and caption images before any reviewer."""
        from .sequence_review import binding, verify_clock
        from .sequence_frames import extract_caption_frames, validate_caption_frames
        identity = {'binding': binding(plan)}
        saved = read_checkpoint(directory / 'prepared.json', identity)
        if saved is None:
            if filesystem_path(directory).exists():
                raise EditError('连续审片素材缺少完整提交记录，原材料已保留。')
            staging = directory.with_name('v-' + uuid.uuid4().hex)
            filesystem_path(staging).mkdir()
            preview = media.render(plan, staging / 'render', progress=progress,
                **({'preserved_blocks': preserved} if preserved else {}))
            clock = verify_clock(media, plan, preview)
            frames = extract_caption_frames(media, plan, preview, staging / 'caption-frames')
            visual = staging / 'render/visual-review.mp4'
            media.ff('-i', preview, '-map', '0:v:0', '-c:v', 'copy', '-an', visual)
            if media.probe(visual)['audio'] or binding(plan) != identity['binding']:
                raise EditError('连续审片素材准备期间内容变化或静音画面含声音。')
            saved = {'preview': str(preview.relative_to(staging)), 'clock': clock,
                'captionFrames': {**frames,
                    'manifest': str(Path(frames['manifest']).relative_to(staging)),
                    'frames': [{**f, 'file': str(Path(f['file']).relative_to(staging))} for f in frames['frames']]},
                'files': {str(p.relative_to(filesystem_path(staging))): file_digest(p)
                          for p in filesystem_path(staging).rglob('*') if p.is_file()}}
            write_checkpoint(staging / 'prepared.json', identity, saved)
            filesystem_path(staging).rename(filesystem_path(directory))
        for name, digest in saved['files'].items():
            path = (directory / name).resolve()
            if not path.is_relative_to(directory.resolve()) or file_digest(local_file(str(path), '连续审片素材')) != digest:
                raise EditError('已提交连续审片素材已经变化，未重新生成掩盖变化。')
        preview = directory / saved['preview']
        frames = {**saved['captionFrames'],
            'manifest': str((directory / saved['captionFrames']['manifest']).resolve()),
            'frames': [{**f, 'file': str((directory / f['file']).resolve())} for f in saved['captionFrames']['frames']]}
        validate_caption_frames(plan, frames, file_digest(preview))
        return preview, frames, saved['clock'], (directory / 'render/visual-review.mp4').resolve()

    def prepare_sequence_audio(self, media, preview, folder):
        from .sequence_audio import signal, VERSION
        identity = {'previewSha256': file_digest(preview), 'version': VERSION,
                    'sampleRate': 48000, 'channels': 2, 'format': 's16'}
        directory = folder / 'soundtrack'
        saved = read_checkpoint(directory / 'prepared.json', identity)
        if saved is None:
            if filesystem_path(directory).exists():
                raise EditError('连续听审素材缺少完整提交记录，原材料已保留。')
            staging = folder / ('w-' + uuid.uuid4().hex)
            filesystem_path(staging).mkdir()
            audio = staging / 'soundtrack.flac'
            media.ff('-i', preview, '-map', '0:a:0', '-vn', '-ac', '2', '-ar', '48000',
                     '-sample_fmt', 's16', '-c:a', 'flac', audio)
            saved = {'sha256': file_digest(audio), 'decodedSignal': signal(audio)}
            if file_digest(preview) != identity['previewSha256']:
                raise EditError('听审素材准备期间连续视频已经变化。')
            write_checkpoint(staging / 'prepared.json', identity, saved)
            filesystem_path(staging).rename(filesystem_path(directory))
        audio = (directory / 'soundtrack.flac').resolve()
        if file_digest(local_file(str(audio), '连续听审素材')) != saved['sha256'] or signal(audio) != saved['decodedSignal']:
            raise EditError('已提交听审素材已经变化，未重新生成掩盖变化。')
        return audio, saved['decodedSignal'], saved['sha256']

    def prepare_caption_audio(self, media, source, directory, block_id, offset, length):
        identity = {'sourceSha256': file_digest(source), 'offset': offset, 'length': length,
                    'sampleRate': 24000, 'bitrate': '64k', 'blockId': block_id}
        basename = 'caption-' + checkpoint_digest(block_id)[:12] + '.m4a'
        folder = directory / (basename + '.prepared')
        saved = read_checkpoint(folder / 'prepared.json', identity)
        if saved is None:
            if filesystem_path(folder).exists():
                raise EditError('字幕试听素材缺少完整提交记录，原材料已保留。')
            staging = directory / ('t-' + uuid.uuid4().hex)
            filesystem_path(staging).mkdir()
            audio = staging / basename
            media.ff('-ss', str(offset), '-i', source, '-map', '0:a:0', '-t', str(length),
                     '-vn', '-ac', '1', '-ar', '24000', '-c:a', 'aac', '-b:a', '64k', audio)
            if file_digest(source) != identity['sourceSha256']:
                raise EditError('字幕试听素材准备期间声音已经变化。')
            saved = {'sha256': file_digest(audio)}
            write_checkpoint(staging / 'prepared.json', identity, saved)
            filesystem_path(staging).rename(filesystem_path(folder))
        audio = folder / basename
        if file_digest(local_file(str(audio), '字幕试听素材')) != saved['sha256']:
            raise EditError('已提交字幕试听素材已经变化，未重新生成掩盖变化。')
        return audio

    def _validate_receipt(self, path, identity):
        receipt = read_json(path)
        from .gemini import SYSTEM
        import hashlib
        if (receipt.get('model') != self.model or receipt.get('stage') != identity['stage']
                or receipt.get('instruction') != identity['instruction']
                or receipt.get('systemHash') != hashlib.sha256(SYSTEM.encode()).hexdigest()
                or self.canonical(receipt.get('requestData'), (receipt.get('projectRoot', ''),)) != identity['data']
                or receipt.get('responseSchema') != identity['schema']
                or [{k: item[k] for k in ('name', 'sha256')} for item in receipt['inputs']] != identity['uploads']):
            raise EditError('续跑模型收据与原始请求不一致，原材料已保留。')
        return receipt

    def thumbnail(self, media, source, picture, frame, fps):
        identity = {'sourceSha256': file_digest(source), 'frame': frame, 'fps': fps, 'width': 1280}
        directory = picture.with_name(picture.name + '.anchor')
        committed_picture = directory / picture.name
        checkpoint = directory / 'prepared.json'
        saved = read_checkpoint(checkpoint, identity)
        if saved is not None:
            if file_digest(local_file(str(committed_picture), '检索锚图')) != saved['sha256']:
                raise EditError('已保存的检索锚图已经变化，未重新生成图片掩盖变化。')
            return committed_picture
        if any(filesystem_path(path).exists() for path in
               (directory, picture, picture.with_suffix('.checkpoint.json'))):
            raise EditError('检索锚图缺少完整提交记录，原图已保留。')
        staging = directory.with_name('a-' + uuid.uuid4().hex)
        filesystem_path(staging).mkdir()
        image = staging / picture.name
        media.thumbnail(source, image, frame / fps, width=1280)
        if file_digest(source) != identity['sourceSha256']:
            raise EditError('准备检索锚图期间原片已经变化，未提交图片。')
        digest = file_digest(image)
        write_checkpoint(staging / 'prepared.json', identity, {'sha256': digest})
        filesystem_path(staging).rename(filesystem_path(directory))
        if file_digest(committed_picture) != digest:
            raise EditError('提交检索锚图期间图片已经变化，未提交模型请求。')
        return committed_picture

    def prepare_clip(self, media, source, video, first, last, fps):
        """Commit original-event video and all decoded frames before upload."""
        from .clip_frames import CLIP_OBSERVATION_VERSION, extract_frames, validate_clip_frames
        identity = {'sourceSha256': file_digest(source), 'first': first, 'last': last,
                    'fps': fps, 'clipVersion': CLIP_OBSERVATION_VERSION}
        directory = video.with_name(video.name + '.prepared')
        saved = read_checkpoint(directory / 'prepared.json', identity)
        if saved is None:
            if filesystem_path(directory).exists() or filesystem_path(video).exists():
                raise EditError('原声观察媒体缺少完整提交记录，原材料已保留。')
            staging = directory.with_name('c-' + uuid.uuid4().hex)
            filesystem_path(staging).mkdir()
            clip = staging / video.name
            media.video_proxy(source, clip, first / fps, (last - first) / fps)
            explicit = extract_frames(media, clip, staging / 'frames')
            saved = {'mediaSha256': file_digest(clip),
                     'explicitFrames': {**{k: v for k, v in explicit.items() if k not in ('manifest', 'frames')},
                        'frames': [{**f, 'file': Path(f['file']).name} for f in explicit['frames']]}}
            if file_digest(source) != identity['sourceSha256']:
                raise EditError('准备原声观察期间原片已变化，未提交媒体。')
            write_checkpoint(staging / 'prepared.json', identity, saved)
            filesystem_path(staging).rename(filesystem_path(directory))
        clip = directory / video.name
        explicit = {**saved['explicitFrames'], 'manifest': str((directory / 'frames/manifest.json').resolve()),
                    'frames': [{**f, 'file': str((directory / 'frames' / f['file']).resolve())}
                               for f in saved['explicitFrames']['frames']]}
        if file_digest(local_file(str(clip), '原声观察媒体')) != saved['mediaSha256']:
            raise EditError('已准备的原声观察媒体已经变化，未重新生成掩盖变化。')
        validate_clip_frames({'request': {'tool': 'inspect_clip'}, 'methodVersion': CLIP_OBSERVATION_VERSION,
                             'media': {'file': str(clip), 'sha256': saved['mediaSha256'], 'explicitFrames': explicit}})
        if file_digest(source) != identity['sourceSha256']:
            raise EditError('复用原声观察期间原片已经变化。')
        return clip, explicit

    def prepare_original_audio(self, media, source, audio, offset, length):
        """Preserve exact audible endpoint attachments through a task copy."""
        identity = {'sourceSha256': file_digest(source), 'offset': offset, 'length': length,
                    'noiseDb': -35, 'minimumSilence': .2, 'sampleRate': 24000, 'bitrate': '96k'}
        directory = audio.with_name(audio.name + '.prepared')
        saved = read_checkpoint(directory / 'prepared.json', identity)
        if saved is None:
            if filesystem_path(directory).exists() or filesystem_path(audio).exists() or filesystem_path(audio.with_suffix('.m4a')).exists():
                raise EditError('原声听审音频缺少完整提交记录，原材料已保留。')
            staging = directory.with_name('u-' + uuid.uuid4().hex)
            filesystem_path(staging).mkdir()
            raw_audio = staging / audio.name
            media.audio_clip(source, raw_audio, offset, length)
            pauses = media.silences(raw_audio, raw_audio.with_suffix('.pauses.txt'), noise_db=-35, minimum=.2)
            compressed = raw_audio.with_suffix('.m4a')
            media.ff('-i', raw_audio, '-ac', '1', '-ar', '24000', '-c:a', 'aac', '-b:a', '96k', compressed)
            saved = {'pauses': pauses, 'files': {p.name: file_digest(p) for p in filesystem_path(staging).iterdir() if p.is_file()}}
            if file_digest(source) != identity['sourceSha256']:
                raise EditError('准备原声听审期间原片已经变化，未提交音频。')
            write_checkpoint(staging / 'prepared.json', identity, saved)
            filesystem_path(staging).rename(filesystem_path(directory))
        for name, digest in saved['files'].items():
            if file_digest(local_file(str(directory / name), '原声听审音频')) != digest:
                raise EditError('已提交原声听审音频已经变化，未重新生成掩盖变化。')
        if file_digest(source) != identity['sourceSha256']:
            raise EditError('复用原声听审期间原片已经变化。')
        return directory / audio.with_suffix('.m4a').name, saved['pauses']

    def generate(self, stage, instruction, data, schema, *, media=(), max_tokens=8192,
                 video_fps=8, expected_media_sha256=None, request_step=None, replay_only=False):
        from .gemini import SYSTEM, provider_schema
        files = [local_file(str(p), '续跑观察材料') for p in media]
        uploads = [{'name': p.name, 'sha256': file_digest(p)} for p in files]
        if expected_media_sha256 is not None and any(
                expected_media_sha256.get(str(p.resolve())) != row['sha256']
                for p, row in zip(files, uploads)):
            raise EditError('续跑请求的实际观察文件与已保存内容不一致。')
        identity = {'binding': checkpoint_digest(self.binding), 'model': self.model,
            'stage': stage, 'instruction': instruction, 'system': SYSTEM,
            'data': self.canonical(data), 'schema': provider_schema(schema),
            'uploads': uploads, 'maxTokens': max_tokens, 'videoFps': video_fps}
        if request_step is not None:
            identity['requestStep'] = request_step
        if stage == 'frame-observation' and self.frame_state_migration is not None:
            from .inspection import FRAME_INSTRUCTION, FRAME_INSTRUCTION_V1, frame_observation_schema
            from .observation_contract import FRAME_SCHEMA
            if instruction == FRAME_INSTRUCTION and schema == frame_observation_schema():
                legacy = {**identity, 'instruction': FRAME_INSTRUCTION_V1,
                          'schema': provider_schema(FRAME_SCHEMA)}
                legacy_key = checkpoint_digest(legacy)
                legacy_path = self.evidence_dir / (legacy_key + '.receipt.json')
                if filesystem_path(legacy_path).is_file():
                    self._validate_receipt(legacy_path, legacy)
                    reobserve = self.frame_state_migration['reobserveFrameReceipts']
                    if legacy_key in reobserve:
                        if file_digest(legacy_path) != reobserve[legacy_key]:
                            raise EditError('待重观察的153原始收据已变化，未新增请求。')
                    else:
                        # Preserve exact legacy success, refusal and in-flight calls.
                        # New invalid answers are never automatically retried.
                        identity, instruction, schema = legacy, FRAME_INSTRUCTION_V1, FRAME_SCHEMA
        key = checkpoint_digest(identity)
        with self._lock:
            lock = self._request_locks.setdefault(key, threading.Lock())
        with lock:
            checkpoint = self.evidence_dir / (key + '.checkpoint.json')
            receipt_path = self.evidence_dir / (key + '.receipt.json')
            saved = read_checkpoint(checkpoint, identity)
            receipt = self._validate_receipt(receipt_path, identity) if filesystem_path(receipt_path).is_file() else None
            if saved is not None:
                if (receipt is None or receipt.get('status') != 'done'
                        or file_digest(receipt_path) != saved['receiptSha256']
                        or receipt.get('result') != saved['result']):
                    raise EditError('续跑模型收据或原始结果已变化，原材料已保留。')
            elif receipt is not None and receipt.get('status') == 'done':
                # The process may exit after the receipt is written but before
                # the atomic checkpoint. Validate the actual receipt first.
                saved = {'result': receipt['result'], 'receiptSha256': file_digest(receipt_path)}
                write_checkpoint(checkpoint, identity, saved)
            if saved is not None:
                if any(file_digest(p) != row['sha256'] for p, row in zip(files, uploads)):
                    raise EditError('续跑校验期间观察文件已经变化，未复用旧结果。')
                with self._lock:
                    self.reused_calls += 1
                return copy.deepcopy(saved['result'])
            from .gemini import (ModelContentBlockedError, ModelUnspecifiedBlockError,
                                 unspecified_input_block, quota_attempt)
            blocked_path = self.evidence_dir / (key + '.blocked.json')
            blocked = read_checkpoint(blocked_path, identity)
            if blocked is None and receipt is not None and receipt.get('status') == 'failed':
                # A refusal receipt is committed before its terminal checkpoint.
                # Restore that outcome after interruption; do not enter transport
                # again and lose the typed refusal behind its terminal guard.
                candidates = receipt.get('candidateDiagnostics', [])
                reason = (candidates[0].get('finishReason') if candidates else
                          receipt.get('promptFeedback', {}).get('blockReason'))
                if reason in {'SAFETY', 'BLOCKLIST', 'PROHIBITED_CONTENT', 'SPII'} or unspecified_input_block(receipt):
                    if not isinstance(receipt.get('error'), str) or not receipt['error']:
                        raise EditError('已保存的内容阻断收据缺少原始错误，未重新请求。')
                    blocked = {'error': receipt['error'], 'reason': reason,
                               'receiptSha256': file_digest(receipt_path)}
                    write_checkpoint(blocked_path, identity, blocked)
            if blocked is not None:
                if receipt is None or file_digest(receipt_path) != blocked['receiptSha256']:
                    raise EditError('已保存的内容阻断收据已经变化，未重新请求。')
                error_type = ModelUnspecifiedBlockError if blocked['reason'] == 'OTHER' else ModelContentBlockedError
                raise error_type(blocked['error'], blocked['reason'])
            if replay_only:
                raise EditError('历史规划缺少完整成功收据，未重新请求或增加原预算。')
            request_data, request_project = data, self.project
            if receipt is not None and any(quota_attempt(a) for a in receipt.get('attempts', [])):
                # _validate_receipt already matched canonical data and real media.
                # Preserve the old wire locators as text, while reading attachments
                # from the copied project. A quota resume sends the same request.
                request_data = receipt['requestData']
                request_project = Path(receipt['projectRoot'])
            try:
                answer = self.client.generate(stage, instruction, request_data, schema, media=files,
                    max_tokens=max_tokens, video_fps=video_fps,
                    expected_media_sha256=expected_media_sha256, receipt_path=receipt_path,
                    receipt_project=request_project)
            except (ModelContentBlockedError, ModelUnspecifiedBlockError) as error:
                receipt = self._validate_receipt(receipt_path, identity)
                write_checkpoint(blocked_path, identity,
                    {'error': str(error), 'reason': error.reason, 'receiptSha256': file_digest(receipt_path)})
                raise
            receipt = self._validate_receipt(receipt_path, identity)
            if receipt.get('status') != 'done' or receipt.get('result') != answer:
                raise EditError('画面核对缺少实际成功的模型收据，未提交续跑结果。')
            if any(file_digest(p) != row['sha256'] for p, row in zip(files, uploads)):
                raise EditError('模型请求期间观察材料已经变化，未提交续跑结果。')
            write_checkpoint(checkpoint, identity,
                             {'result': answer, 'receiptSha256': file_digest(receipt_path)})
            return answer

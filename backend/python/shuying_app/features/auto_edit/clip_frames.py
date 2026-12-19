"""Explicit decoded frames supplement the clip's continuous audio/video attachment."""
from __future__ import annotations

import json
from pathlib import Path

from .contract import EditError, file_digest, filesystem_path, local_file, number


# v10 requires subject, endpoint states, change and certainty per event.
# v9 free-form events (including experimental v9 structured receipts) retain
# their original identity and cannot satisfy the current observation contract.
CLIP_OBSERVATION_VERSION = 10


def frame_manifest(video_sha256, frames, directory):
    """Content identity must survive copying a project to a new directory."""
    directory = Path(directory).resolve()
    portable = []
    for frame in frames:
        try:
            name = Path(frame['file']).resolve().relative_to(directory).as_posix()
        except ValueError:
            raise EditError('实帧图片不在当前观察目录内，不能保存来源清单。') from None
        if name != f"frame-{frame['index']:06d}.jpg":
            raise EditError('实帧文件名与观察帧顺序不一致。')
        portable.append({**frame, 'file': name})
    return {'version': 1, 'videoSha256': video_sha256, 'frames': portable}


def observation_identity(record):
    """Small provenance included in relation-review identities, without file paths."""
    media = record.get('media', {})
    explicit = media.get('explicitFrames', {})
    return {'methodVersion': record.get('methodVersion'), 'factsSha256': record.get('factsSha256'), 'mediaSha256': media.get('sha256'),
            'audioAvailable': media.get('audioAvailable'),
            'frameManifestSha256': explicit.get('manifestSha256'), 'explicitFrameCount': len(explicit.get('frames', []))}


def validate_observations(records):
    from .observation_contract import validate_record
    for record in records:
        validate_record(record)
        media = record['media']
        if file_digest(local_file(media['file'], '观察素材')) != media['sha256']:
            raise EditError('观察素材内容已经变化，不能沿用旧事实。')
        validate_clip_frames(record)


def extract_frames(media, video: Path, directory: Path):
    """Decode every encoded proxy frame, without another fps filter or resizing."""
    digest = file_digest(video)
    probe = json.loads(media.run([media.ffprobe, '-v', 'error', '-select_streams', 'v:0',
        '-show_frames', '-show_entries', 'frame=best_effort_timestamp_time', '-of', 'json', video]))
    stamps = [number(float(f['best_effort_timestamp_time']), '观察帧时刻') for f in probe.get('frames', [])]
    if not stamps or any(b <= a for a, b in zip(stamps, stamps[1:])):
        raise EditError('连续看片的实际帧时刻缺失或顺序无效。')
    filesystem_path(directory).mkdir(parents=True, exist_ok=False)
    media.ff('-i', video, '-map', '0:v:0', '-fps_mode', 'passthrough', '-q:v', '2',
             '-start_number', '0', directory / 'frame-%06d.jpg')
    images = sorted(directory / path.name for path in filesystem_path(directory).glob('frame-*.jpg'))
    if len(images) != len(stamps):
        raise EditError('连续看片的实帧图片未完整对应视频，未发送部分画面。')
    frames = [{'index': i, 'timeSeconds': stamp, 'file': str(path.resolve()), 'sha256': file_digest(path)}
              for i, (stamp, path) in enumerate(zip(stamps, images))]
    if file_digest(video) != digest:
        raise EditError('连续看片准备期间视频内容发生变化。')
    manifest = directory / 'manifest.json'
    filesystem_path(manifest).write_text(json.dumps(frame_manifest(digest, frames, directory), ensure_ascii=False, indent=2), encoding='utf-8')
    return {'videoSha256': digest, 'frames': frames, 'manifest': str(manifest.resolve()), 'manifestSha256': file_digest(manifest)}


def validate_clip_frames(record):
    """Old video-only facts cannot become dense-frame observations by reuse."""
    if record.get('request', {}).get('tool') != 'inspect_clip':
        return
    evidence = record.get('media', {}).get('explicitFrames')
    if record.get('methodVersion') != CLIP_OBSERVATION_VERSION or not isinstance(evidence, dict):
        raise EditError('这份连续观察尚未核对实帧，需要重新分析当前素材。')
    manifest = local_file(evidence.get('manifest'), '实帧记录')
    if file_digest(manifest) != evidence.get('manifestSha256'):
        raise EditError('实帧记录已经变化，不能沿用旧观察。')
    saved = json.loads(filesystem_path(manifest).read_text(encoding='utf-8'))
    frames = evidence.get('frames')
    if (saved.get('videoSha256') != record['media']['sha256'] or evidence.get('videoSha256') != saved.get('videoSha256')
            or not isinstance(frames, list) or not frames):
        raise EditError('实帧记录未对应本次连续视频。')
    previous = -1
    for i, frame in enumerate(frames):
        stamp = number(frame.get('timeSeconds'), '观察帧时刻')
        if (type(frame.get('index')) is not int or frame['index'] != i or stamp <= previous
                or Path(frame.get('file', '')).name != f'frame-{i:06d}.jpg'
                or file_digest(local_file(frame.get('file'), '实帧图片')) != frame.get('sha256')):
            raise EditError('连续看片的帧顺序或图片内容已经变化。')
        previous = stamp
    if saved != frame_manifest(evidence['videoSha256'], frames, manifest.parent):
        raise EditError('实帧清单与当前观察图片的内容、时间或相对位置不一致。')

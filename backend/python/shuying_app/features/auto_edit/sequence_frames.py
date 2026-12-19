"""Readable caption evidence decoded from the exact continuous review output."""
from __future__ import annotations

import json
import math
from fractions import Fraction
from pathlib import Path

from .contract import EditError, file_digest, filesystem_path, local_file, shot_duration


CAPTION_FRAME_VERSION = 2
SAMPLING = "每句新增字幕在所跨镜头内各取一个中间实帧；无新增字幕的镜头取中间实帧。仅证明这些时刻，不代表逐帧覆盖。"


def frame_targets(plan):
    fps = plan["output"]["fps"]
    targets = []
    for block in plan["blocks"]:
        # The renderer serializes ASS times to centiseconds. Sample frames on
        # that actual display clock, not on an approximate video seek.
        cues = []
        for index, cue in enumerate(block["captions"]):
            first, end = [math.ceil(Fraction(round((block["start"] + cue[key]) * 100))
                                   * Fraction(str(fps)) / 100) for key in ("start", "end")]
            if first >= end:
                raise EditError("字幕在实际成片中没有可显示的帧，尚未请求审核。")
            cues.append((index, first, end))
        cursor, covered = block["start"], set()
        for shot in block["shots"]:
            start = round(cursor * fps)
            cursor += shot_duration(shot)
            end = round(cursor * fps)
            if start >= end:
                raise EditError("字幕审核对应的镜头没有实际画面帧。")
            overlaps = [(index, max(start, first), min(end, last))
                        for index, first, last in cues if first < end and last > start]
            intervals = overlaps if overlaps else [(None, start, end)]
            for index, first, last in intervals:
                frame = (first + last - 1) // 2
                targets.append({"blockId": block["id"], "shotId": shot["id"], "captionIndex": index,
                                "frameIndex": frame, "timeSeconds": frame / fps})
                covered.add(index)
        if any(index not in covered for index, _, _ in cues):
            raise EditError("字幕没有对应到实际镜头中的画面帧。")
    if not targets or any(b["frameIndex"] <= a["frameIndex"] for a, b in zip(targets, targets[1:])):
        raise EditError("字幕审核画面顺序无效。")
    return targets


def extract_caption_frames(media, plan, preview, directory):
    targets = frame_targets(plan)
    digest = file_digest(preview)
    filesystem_path(directory).mkdir(parents=True, exist_ok=False)
    script = directory / "select.txt"
    filesystem_path(script).write_text("select='" + "+".join(f'eq(n,{f["frameIndex"]})' for f in targets) + "'", encoding="utf-8")
    # A filter file avoids Windows command-line length limits. No resizing,
    # subtitle-band crop, seek approximation, or silent removal of attachments.
    media.ff("-i", preview, "-map", "0:v:0", "-filter_script:v", script,
             "-fps_mode", "passthrough", "-q:v", "2", "-start_number", "0", directory / "caption-%06d.jpg")
    images = sorted(directory / path.name for path in filesystem_path(directory).glob("caption-*.jpg"))
    if len(images) != len(targets) or file_digest(preview) != digest:
        raise EditError("字幕审核画面缺失或连续视频已变化，未发送部分证据。")
    frames = [target | {"file": str(path.resolve()), "sha256": file_digest(path)}
              for target, path in zip(targets, images)]
    evidence = {"methodVersion": CAPTION_FRAME_VERSION, "videoSha256": digest, "sampling": SAMPLING,
                "frames": frames}
    manifest = directory / "manifest.json"
    filesystem_path(manifest).write_text(json.dumps({**evidence, 'frames': [{**f, 'file': Path(f['file']).name}
        for f in frames]}, ensure_ascii=False, indent=2), encoding="utf-8")
    return evidence | {"manifest": str(manifest.resolve()), "manifestSha256": file_digest(manifest)}


def validate_caption_frames(plan, evidence, video_digest):
    if (not isinstance(evidence, dict) or evidence.get("methodVersion") != CAPTION_FRAME_VERSION
            or evidence.get("videoSha256") != video_digest or evidence.get("sampling") != SAMPLING):
        raise EditError("字幕审核画面缺失或不属于当前连续视频。")
    manifest = local_file(evidence.get("manifest"), "字幕审核画面记录")
    if file_digest(manifest) != evidence.get("manifestSha256"):
        raise EditError("字幕审核画面记录已变化。")
    saved = json.loads(filesystem_path(manifest).read_text(encoding="utf-8"))
    expected = {k: v for k, v in evidence.items() if k not in ("manifest", "manifestSha256")}
    expected['frames'] = [{**f, 'file': Path(f['file']).name} for f in evidence['frames']]
    if saved != expected:
        raise EditError("字幕审核画面与保存的记录不一致。")
    targets, frames = frame_targets(plan), evidence.get("frames")
    if not isinstance(frames, list) or len(frames) != len(targets):
        raise EditError("字幕审核画面未覆盖本次字幕和镜头。")
    for index, (target, frame) in enumerate(zip(targets, frames)):
        if not isinstance(frame, dict) or target != {k: v for k, v in frame.items() if k not in ("file", "sha256")}:
            raise EditError("字幕审核画面的帧位置或所属段落已变化。")
        path = local_file(frame.get("file"), "字幕审核画面")
        if path.parent != manifest.parent or path.name != f"caption-{index:06d}.jpg" or file_digest(path) != frame.get("sha256"):
            raise EditError("字幕审核画面的图片内容已变化。")

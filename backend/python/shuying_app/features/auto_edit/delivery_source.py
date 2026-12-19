"""Native editor inputs with the same first soundtrack used by observation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import AUDIO_STREAM_POLICY
from .contract import EditError, file_digest


def _streams(media, path):
    return json.loads(media.run([media.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))


def _packet_identity(media, path, receipt):
    # Copying encoded packets avoids decoding an entire film just to verify a
    # remux. Keep per-stream order; muxer interleaving is not a media change.
    media.ff("-copyts", "-i", path, "-map", "0:v:0", "-map", "0:a:0", "-c", "copy",
             "-avoid_negative_ts", "disabled", "-f", "framehash", "-hash", "sha256", receipt)
    headers, hashes, counts = [], [hashlib.sha256(), hashlib.sha256()], [0, 0]
    with receipt.open(encoding="utf-8") as lines:
        for line in lines:
            if line.startswith("#"):
                if not line.startswith(("#software:", "#stream#")):
                    headers.append(line.strip())
                continue
            fields = [value.strip() for value in line.split(",")]
            index = int(fields[0])
            hashes[index].update((",".join(fields[1:]) + "\n").encode())
            counts[index] += 1
    if not all(counts):
        raise EditError("剪映交付素材没有完整的视频或指定声音。")
    return {"headers": headers, "packets": counts, "sha256": [digest.hexdigest() for digest in hashes]}


def prepare_delivery_source(media, source: Path, destination: Path, source_hash: str):
    """Only multitrack inputs need a new file. Never mutate or re-encode sources."""
    before = _streams(media, source)
    audio = [s for s in before["streams"] if s["codec_type"] == "audio"]
    mapping = {"sourcePath": str(source), "sourceSha256": source_hash,
               "path": str(source), "sha256": source_hash, "audioStreamPolicy": AUDIO_STREAM_POLICY,
               "audioStreamIndex": audio[0]["index"] if audio else None, "mode": "original"}
    if len(audio) <= 1:
        return mapping
    if destination.exists():
        raise FileExistsError(f"交付素材已存在：{destination.name}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    media.ff("-copyts", "-i", source, "-map", "0:v:0", "-map", "0:a:0", "-c", "copy",
             "-avoid_negative_ts", "disabled", destination)
    after = _streams(media, destination)
    if len([s for s in after["streams"] if s["codec_type"] == "audio"]) != 1:
        raise EditError("剪映交付素材未正确保留指定声音。")
    # Relative seek positions also depend on the container origin, not only on
    # absolute packet timestamps. Unknown origins cannot prove preservation.
    origins = [value["format"].get("start_time") for value in (before, after)]
    if None in origins or origins[0] != origins[1]:
        raise EditError("剪映交付素材的时间起点发生变化，未写入草稿。")
    video = [next(s for s in info["streams"] if s["codec_type"] == "video") for info in (before, after)]
    if video[0].get("side_data_list", []) != video[1].get("side_data_list", []):
        raise EditError("剪映交付素材的画面显示信息发生变化，未写入草稿。")
    identities = [_packet_identity(media, path, destination.with_suffix(suffix))
                  for path, suffix in ((source, ".source.framehash"), (destination, ".delivery.framehash"))]
    if identities[0] != identities[1] or file_digest(source) != source_hash:
        raise EditError("剪映交付素材的画面、声音或时间坐标不一致，未写入草稿。")
    mapping.update(path=str(destination), sha256=file_digest(destination), mode="lossless-first-audio",
                   packetIdentity=identities[1])
    return mapping

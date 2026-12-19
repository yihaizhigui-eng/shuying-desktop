"""Real visual aids keyed by the media range they represent, outside editable blocks."""
from pathlib import Path

from .contract import EditError, filesystem_path, local_file
from .captions import caption_text
from .media import Media
from . import AUDIO_STREAM_POLICY


def prepare_assets(media: Media, plan: dict, directory: Path):
    filesystem_path(directory).mkdir(parents=True, exist_ok=False)
    previous = plan.get("assets", {})
    assets = {"shots": {}, "audio": {}, "sources": {}}
    sources = {source["id"]: source for source in plan["sources"]}
    source_audio = {}

    def reuse(kind, key, signature):
        value = previous.get(kind, {}).get(key)
        return value if isinstance(value, dict) and value.get("signature") == signature and filesystem_path(Path(value.get("path", ""))).is_file() else None

    for i, source in enumerate(sources.values()):
        signature = [source["path"], source.get("sha256")]
        cached = reuse("sources", source["id"], signature)
        if not cached:
            path = directory / f"source-{i}.jpg"
            media.thumbnail(local_file(source["path"], "原片"), path, min(1, source.get("duration", 1) / 2))
            cached = {"signature": signature, "path": str(path)}
        assets["sources"][source["id"]] = cached
    for i, block in enumerate(plan["blocks"]):
        for j, shot in enumerate(block["shots"]):
            source = sources[shot["sourceId"]]
            signature = [source["path"], source.get("sha256"), shot["in"], shot["out"]]
            cached = reuse("shots", shot["id"], signature)
            if not cached:
                path = directory / f"shot-{i}-{j}.jpg"
                media.thumbnail(local_file(source["path"], "原片"), path, shot["in"] + min(.15, (shot["out"] - shot["in"]) / 2))
                cached = {"signature": signature, "path": str(path)}
            assets["shots"][shot["id"]] = cached
        if block["kind"] == "original":
            shot = block["shots"][0]
            source = sources[shot["sourceId"]]
            if source["id"] not in source_audio:
                source_audio[source["id"]] = media.probe(Path(source["path"]))["audio"]
            if not source_audio[source["id"]]:
                if block.get("eventType") in ("action", "emotion", "user") and not caption_text(block).strip():
                    continue
                raise EditError("原片对白没有可保留的声音，不能生成对白波形。")
            signature = [source["path"], source.get("sha256"), shot["in"], shot["out"]]
        else:
            signature = [block.get("audio", {}).get("path"), block.get("audio", {}).get("duration")]
        signature = [AUDIO_STREAM_POLICY, *signature]
        cached = reuse("audio", block["id"], signature)
        if not cached:
            if block["kind"] == "original":
                audio = directory / f"original-{i}.wav"
                media.audio_clip(Path(source["path"]), audio, shot["in"], shot["out"] - shot["in"])
            else:
                audio = local_file(block.get("audio", {}).get("path"), "配音")
            waveform = directory / f"wave-{i}.png"
            media.waveform(audio, waveform)
            cached = {"signature": signature, "path": str(waveform), "audioPath": str(audio)}
        assets["audio"][block["id"]] = cached
    plan["assets"] = assets
    return plan

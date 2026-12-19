"""Actual MP4 and Jianying delivery; original sound remains attached to source video."""
from __future__ import annotations

import json
import re
import shutil
import time
import uuid
import copy
from pathlib import Path

from .contract import EditError, audio_mix_volume, file_digest, filesystem_path, local_file, plan_digest, transition_frames, validate_plan, shot_duration
from .media import Media
from .storage import read_json, write_json
from .captions import caption_settings, caption_style, timed_captions
from .delivery_source import prepare_delivery_source
from .jianying_compat import prepare_compatible_draft


def export_plan(media: Media, plan: dict, kind: str, destination: Path, *, progress=lambda *args: None):
    plan = validate_plan(plan, ready=True)
    if kind not in ("mp4", "jianying"):
        raise EditError("请选择成片 MP4 或剪映草稿。")
    filesystem_path(destination).mkdir(parents=True, exist_ok=False)
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(plan.get("title") or "自动剪辑")).strip(" .")[:70] or "自动剪辑"
    if kind == "mp4":
        rendered = media.render(plan, destination / "render", progress=lambda fraction, message: progress("render", message, fraction))
        output = destination / (title + ".mp4")
        shutil.copyfile(filesystem_path(rendered), filesystem_path(output))
        receipt = {"status": "done", "format": kind, "path": str(output), "planHash": plan_digest(plan), "sha256": file_digest(output), "media": media.probe(output)}
    else:
        output = create_jianying(media, plan, destination, title, progress=progress)
        mapping = read_json(output / "shuying-source-map.json")
        compatibility = read_json(output / "jianying-compatibility.json")
        receipt = {"status": "done", "format": kind, "path": str(output), "planHash": plan_digest(plan), "sha256": file_digest(output / "draft_content.json"),
                   "referencesOriginals": any(item["mode"] == "original" for item in mapping["deliverySources"].values()),
                   "sourceMapSha256": file_digest(output / "shuying-source-map.json"),
                   "compatibility": compatibility}
    approximations = []
    for block in plan["blocks"]:
        cursor = block["start"]
        for shot in block["shots"]:
            end = cursor + shot_duration(shot)
            if shot.get("approximation") is not None:
                approximations.append({"blockId": block["id"], "shotId": shot["id"], "text": block["text"],
                    "start": cursor, "end": end, "sourceId": shot["sourceId"], "sourceIn": shot["in"], "sourceOut": shot["out"],
                    **copy.deepcopy(shot["approximation"])})
            cursor = end
    if approximations:
        report = destination / "近似画面说明.json"
        write_json(report, {"meaning": "以下画面是与文案相关的近似配图，不代表画面证实了全部文案细节；原文和配音保留。",
                            "planHash": plan_digest(plan), "shots": approximations})
        receipt["approximatePictures"] = {"path": str(report), "sha256": file_digest(report), "count": len(approximations)}
    write_json(destination / "export-receipt.json", receipt)
    return receipt


def create_jianying(media: Media, plan: dict, destination: Path, title: str, *, progress=lambda *args: None):
    from .vendor import pyJianYingDraft as draft
    from .vendor.pyJianYingDraft import local_materials

    local_materials.probe_media = media.probe
    plan = copy.deepcopy(plan)
    # Delivery uses the original picture, including its burnt-in subtitles.
    # Retire historical cleanup metadata only in this export snapshot.
    for source in plan["sources"]:
        for key in ("workingPath", "workingSha256", "burnedSubtitleCleanup"):
            source.pop(key, None)
    settings = plan.get("output", {})
    script = draft.DraftFolder(str(filesystem_path(destination, descendants=True))).create_draft(title, settings.get("width", 1280), settings.get("height", 720), settings.get("fps", 30), maintrack_adsorb=False)
    folder = destination / title
    audio_dir = folder / "audio"
    filesystem_path(audio_dir).mkdir()
    script.append_tracks([draft.TrackSpec(draft.TrackType.video, "视频"), draft.TrackSpec(draft.TrackType.audio, "解说"),
                          draft.TrackSpec(draft.TrackType.text, "字幕")])
    microseconds = lambda value: round(value * 1_000_000)
    sources, delivery_sources = {}, {}
    for source_index, source in enumerate(plan["sources"]):
        path = local_file(source["path"], "原片")
        source_hash = file_digest(path)
        if source.get("sha256") and source_hash != source["sha256"]:
            raise EditError("原片已变化，请重新分析后导出剪映草稿。")
        progress("render", f"准备剪映素材 {source_index + 1} / {len(plan['sources'])}", 0)
        delivery = prepare_delivery_source(media, path, folder / "sources" / f"{source_index + 1:04}{path.suffix}", source_hash)
        delivery_sources[source["id"]] = delivery
        sources[source["id"]] = draft.VideoMaterial(delivery["path"], source["name"])
        sources[source["id"]].local_material_id = sources[source["id"]].material_id
        # Register complete inputs even when a source has no selected timeline shot.
        script.add_material(sources[source["id"]])
    flat_shots = [shot for block in plan["blocks"] for shot in block["shots"]]
    outgoing_dissolves = {flat_shots[index - 1]["id"] for index in range(1, len(flat_shots))
                          if flat_shots[index].get("transitionIn", "cut") == "dissolve"}
    transition_duration = round(transition_frames(settings.get("fps", 30)) / settings.get("fps", 30) * 1_000_000)
    for i, block in enumerate(plan["blocks"]):
        progress("render", f"写入剪映第 {i + 1} / {len(plan['blocks'])} 段", i / len(plan["blocks"]))
        cursor = microseconds(block["start"])
        for j, shot in enumerate(block["shots"]):
            duration = microseconds(block["end"]) - cursor if j == len(block["shots"]) - 1 else microseconds(shot_duration(shot))
            segment = draft.VideoSegment(sources[shot["sourceId"]], draft.Timerange(cursor, duration),
                                         source_timerange=draft.Timerange(microseconds(shot["in"]), microseconds(shot["out"] - shot["in"])),
                                         volume=audio_mix_volume(block) if block["kind"] == "original" else 0)
            if shot["id"] in outgoing_dissolves:
                segment.add_transition(draft.TransitionType.叠化, duration=transition_duration)
            script.add_segment(segment, "视频")
            cursor += duration
        duration = block["end"] - block["start"]
        # Round the shared timeline endpoints, never start and duration separately.
        span = draft.Timerange(microseconds(block["start"]), microseconds(block["end"]) - microseconds(block["start"]))
        if block["kind"] == "narration":
            audio = audio_dir / f"{i + 1:04}-narration.wav"
            source_audio = local_file(block["audio"]["path"], "解说配音")
            start = float(block["audio"].get("in", 0))
            actual = media.probe(source_audio)
            if not actual["audio"] or abs(actual["duration"] - start - duration) > 1 / settings.get("fps", 30) + .02:
                raise EditError(f"第 {i + 1} 段配音时长与剪辑计划不符。")
            # A WAV ends on a sample boundary. Cover the target endpoint with
            # whole 48 kHz samples; pad silence only, never stretch narration.
            samples = (span.duration * 48000 + 999999) // 1000000
            media.ff("-ss", str(start), "-i", source_audio, "-map", "0:a:0", "-vn", "-af",
                     f"aresample=48000,apad=whole_len={samples},atrim=end_sample={samples}",
                     "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", audio)
            script.add_segment(draft.AudioSegment(str(audio), span, volume=audio_mix_volume(block)), "解说")
    style_name, caption_animation = caption_settings(settings)
    style = caption_style(settings.get("width", 1280), settings.get("height", 720), style_name)
    for cue in timed_captions(plan):
        span = draft.Timerange(microseconds(cue["start"]), microseconds(cue["end"]) - microseconds(cue["start"]))
        # Cues are already split and width-checked in captions.py. Letting
        # Jianying wrap them again turns a valid single-line cue into the
        # large two-line subtitles users were seeing in the draft.
        text = draft.TextSegment(cue["text"], span, style=draft.TextStyle(size=style["draftSize"], bold=bool(style["bold"]), color=style["primary"], align=1, auto_wrapping=False, max_line_width=.86),
                                 clip_settings=draft.ClipSettings(transform_y=2 * style["bottomRatio"] - 1), border=draft.TextBorder(width=style["border"]))
        animation_materials = {
            "reveal": draft.TextIntro.卡拉OK,
            "pop": draft.TextIntro.弹入,
            "pulse": draft.TextLoopAnim.轻微跳动,
        }
        animation_material = animation_materials.get(caption_animation)
        if animation_material is not None:
            text.add_animation(animation_material, duration=min(600000, span.duration))
        script.add_segment(text, "字幕")
    draft_id = str(uuid.uuid4()).upper()
    script.content.update(id=draft_id, name=title)
    script.save()
    content = read_json(folder / "draft_content.json")
    cover = folder / "draft_cover.jpg"
    first = plan["blocks"][0]["shots"][0]
    media.thumbnail(Path(sources[first["sourceId"]].path), cover, first["in"])
    meta = read_json(folder / "draft_meta_info.json")
    meta.update(draft_id=draft_id, draft_name=title, draft_fold_path=str(folder), draft_root_path=str(destination),
                draft_cover=str(cover), tm_duration=microseconds(plan["blocks"][-1]["end"]),
                tm_draft_create=microseconds(time.time()), tm_draft_modified=microseconds(time.time()))
    # Jianying's media bin reads this import registry, not just the timeline materials.
    entries = []
    for kind in ("videos", "audios"):
        for material in content["materials"][kind]:
            entries.append({"ai_group_type": "", "create_time": -1, "duration": material["duration"],
                            "enter_from": 0, "extra_info": material["material_name"] if kind == "videos" else Path(material["path"]).name, "file_Path": material["path"],
                            "height": material.get("height", 0), "width": material.get("width", 0),
                            "id": material["local_material_id"], "import_time": -1, "import_time_ms": -1,
                            "item_source": 1, "material_color_tag": "", "md5": "", "type": 0,
                            "metetype": "video" if kind == "videos" else "music",
                            "roughcut_time_range": {"duration": -1, "start": -1},
                            "sub_time_range": {"duration": -1, "start": -1}})
    next(group for group in meta["draft_materials"] if group["type"] == 0)["value"] = entries
    verify_draft(content, plan, meta)
    write_json(folder / "draft_meta_info.json", meta)
    compatibility = prepare_compatible_draft(folder)
    write_json(folder / "jianying-compatibility.json", compatibility)
    write_json(folder / "shuying-source-map.json", {"planHash": plan_digest(plan), "sources": plan["sources"], "blocks": plan["blocks"],
               "deliverySources": delivery_sources, "note": "素材区包含完整视频；多音轨使用保留指定原声的无损副本。用户原片不变，原声仍在视频内，解说配音另存。"})
    return folder


def verify_draft(content: dict, plan: dict, meta: dict):
    tracks = content.get("tracks", [])
    expected = {"视频": sum(len(block["shots"]) for block in plan["blocks"]), "解说": sum(block["kind"] == "narration" for block in plan["blocks"]),
                "字幕": sum(1 for _ in timed_captions(plan))}
    if {track.get("name"): len(track.get("segments", [])) for track in tracks} != expected:
        raise EditError("剪映草稿轨道或片段数量检查未通过。")
    if abs(content.get("duration", 0) / 1e6 - plan["blocks"][-1]["end"]) > .001:
        raise EditError("剪映草稿时长与项目不一致。")
    narration_track = next(track for track in tracks if track["name"] == "解说")
    narration_ranges = [{"start": round(block["start"] * 1e6),
                         "duration": round(block["end"] * 1e6) - round(block["start"] * 1e6)}
                        for block in plan["blocks"] if block["kind"] == "narration"]
    if [segment.get("target_timerange") for segment in narration_track["segments"]] != narration_ranges:
        raise EditError("剪映草稿的解说时间范围与剪辑计划不一致。")
    video_track = next(track for track in tracks if track["name"] == "视频")
    expected_transition_count = sum(shot.get("transitionIn", "cut") == "dissolve"
                                    for block in plan["blocks"] for shot in block["shots"])
    transitions = content.get("materials", {}).get("transitions", [])
    transition_ids = {item.get("id") for item in transitions}
    referenced_transition_count = sum(bool(set(segment.get("extra_material_refs", [])) & transition_ids)
                                      for segment in video_track["segments"])
    expected_transition_duration = round(transition_frames(plan.get("output", {}).get("fps", 30))
                                         / plan.get("output", {}).get("fps", 30) * 1_000_000)
    if (len(transitions) != expected_transition_count or referenced_transition_count != expected_transition_count
            or any(item.get("name") != "叠化" or item.get("duration") != expected_transition_duration for item in transitions)):
        raise EditError("剪映草稿没有按剪辑计划写入场景转场。")
    expected_volumes = [audio_mix_volume(block) if block["kind"] == "original" else 0 for block in plan["blocks"] for _ in block["shots"]]
    if [segment.get("volume") for segment in video_track["segments"]] != expected_volumes:
        raise EditError("原声没有正确保留在视频片段中。")
    planned_shots = [shot for block in plan["blocks"] for shot in block["shots"]]
    for shot, segment in zip(planned_shots, video_track["segments"]):
        source_range, target_range = segment.get("source_timerange", {}), segment.get("target_timerange", {})
        if (abs(source_range.get("start", -1) / 1e6 - shot["in"]) > .000002
            or abs(source_range.get("duration", -1) / 1e6 - (shot["out"] - shot["in"])) > .000002
            or abs(target_range.get("duration", -1) / 1e6 - shot_duration(shot)) > .000002):
            raise EditError("剪映草稿的原片范围或变速时长与剪辑计划不一致。")
    registry = {entry["id"]: entry for group in meta["draft_materials"] for entry in group["value"]}
    for kind in ("videos", "audios"):
        for material in content.get("materials", {}).get(kind, []):
            local_file(material.get("path"), "剪映素材")
            registered = registry.get(material.get("local_material_id"))
            if not registered or registered["file_Path"] != material["path"] or registered["duration"] != material["duration"]:
                raise EditError("剪映素材区没有完整登记原片或配音。")

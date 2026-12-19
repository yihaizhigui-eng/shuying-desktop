"""Actual media operations. Uses FFmpeg executables, never another feature's task."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import uuid
import copy
from pathlib import Path

from .contract import EditError, audio_mix_volume, file_digest, filesystem_path, local_file, transition_frames, validate_plan


def display_size(video: dict) -> tuple[int, int]:
    """Pixel dimensions after FFmpeg's autorotate, also used by source viewers."""
    width, height = video.get("width", 0), video.get("height", 0)
    matrix = next((item for item in video.get("side_data_list", [])
                   if item.get("side_data_type") == "Display Matrix"), None)
    if matrix is None:
        return width, height
    # ffprobe's integer 'rotation' truncates the angle; FFmpeg instead rounds
    # the full matrix angle before choosing transpose versus rotate. Reading
    # only that integer makes e.g. 89.6 degrees disagree with actual pixels.
    rows = re.findall(r"^\s*[0-9a-fA-F]+:\s+(-?\d+)\s+(-?\d+)\s+(-?\d+)\s*$",
                      str(matrix.get("displaymatrix", "")), re.M)
    if len(rows) != 3:
        raise EditError("无法确认原片的画面显示方向。")
    values = [int(value) for row in rows for value in row]
    x_scale, y_scale = math.hypot(values[0], values[3]), math.hypot(values[1], values[4])
    if not x_scale or not y_scale:
        raise EditError("原片的画面显示方向无效。")
    angle = abs(math.degrees(math.atan2(values[1] / y_scale, values[0] / x_scale)))
    # Cardinal quarter-turns transpose the raster. Other angles use FFmpeg's
    # rotate filter with its unchanged input-sized canvas; mirrors keep size.
    if math.floor(angle + .5) % 180 == 90:
        return height, width
    return width, height


def filter_filename(path: Path) -> str:
    """Quote an absolute filename for FFmpeg's option and filtergraph parsers."""
    absolute = filesystem_path(path.resolve())
    value = str(absolute) if os.name == "nt" and str(absolute).startswith("\\\\?\\") else absolute.as_posix()
    value = re.sub(r"([\\':])", r"\\\1", value)
    return re.sub(r"([\\'\[\],;])", r"\\\1", value)


class Media:
    def __init__(self, ffmpeg: Path, ffprobe: Path):
        self.ffmpeg = local_file(str(ffmpeg), "视频处理工具")
        self.ffprobe = local_file(str(ffprobe), "媒体检查工具")

    def run(self, args: list[str], *, cwd: Path | None = None) -> str:
        completed = subprocess.run([str(a) for a in args], cwd=filesystem_path(cwd) if cwd is not None else None, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if completed.returncode:
            # The worker stores only this bounded diagnostic, never input API credentials.
            detail = completed.stderr.decode("utf-8", "replace")[-2000:]
            raise EditError(f"视频处理未完成：{detail}")
        return completed.stdout.decode("utf-8", "replace")

    def probe(self, path: Path) -> dict:
        path = local_file(str(path), "素材")
        value = json.loads(self.run([self.ffprobe, "-v", "error", "-show_streams", "-show_format", "-of", "json", path]))
        streams = value.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
        audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
        container_duration = float(value.get("format", {}).get("duration", 0))
        # A camera file can keep audio a few frames past the last picture. The
        # editing contract addresses source video frames, so a video source
        # must use its video stream clock; audio-only inputs keep their audio
        # stream clock. Falling back to the container duration is only valid
        # when the selected stream does not expose one.
        stream = video or audio
        try:
            stream_duration = float(stream.get("duration", 0)) if stream else 0
        except (TypeError, ValueError):
            stream_duration = 0
        duration = stream_duration if math.isfinite(stream_duration) and stream_duration > 0 else container_duration
        if not math.isfinite(duration) or duration <= 0:
            raise EditError(f"无法读取素材时长：{path.name}。")
        width, height = display_size(video) if video else (0, 0)
        try:
            frame_rate = (video or {}).get("avg_frame_rate", "0/1")
            numerator, denominator = frame_rate.split("/", 1)
            fps = float(numerator) / float(denominator)
        except (AttributeError, TypeError, ValueError, ZeroDivisionError):
            fps = 0
        if video and (not math.isfinite(fps) or fps <= 0):
            raise EditError(f"无法读取素材帧率：{path.name}。")
        return {"duration": duration, "video": bool(video), "audio": bool(audio),
                "width": width, "height": height,
                "fps": fps if video else 0,
                "sampleRate": int(audio.get("sample_rate", 0)) if audio else 0}

    def ff(self, *args, cwd: Path | None = None):
        return self.run([self.ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-y", *args], cwd=cwd)

    def video_proxy(self, source: Path, output: Path, start: float, duration: float, *, include_audio: bool = True):
        metadata = output.with_suffix(".cuts.txt")
        mapping = ["-map", "0:v:0"] + (["-map", "0:a:0?"] if include_audio else [])
        audio = (["-c:a", "aac", "-b:a", "40k", "-ac", "1"] if include_audio else ["-an"])
        self.ff("-ss", str(start), "-i", str(source), "-t", str(duration), *mapping,
                "-vf", f"scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2,scdet=threshold=10,metadata=mode=print:file={filter_filename(metadata)},fps=8",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "27", "-maxrate", "420k", "-bufsize", "840k",
                *audio, "-movflags", "+faststart", output)
        self.probe(output)
        cuts = [float(v) for v in re.findall(r"^lavfi\.scd\.time=([0-9.]+)$", filesystem_path(metadata).read_text(encoding="utf-8"), re.M)]
        return sorted({0.0, *[t for t in cuts if 0 < t < duration], duration})

    def video_proxy_silent(self, source: Path, output: Path, start: float, duration: float):
        """Create the visual evidence proxy without sending source audio upstream."""
        return self.video_proxy(source, output, start, duration, include_audio=False)

    def audio_clip(self, source: Path, output: Path, start: float, duration: float, *, samples: int | None = None):
        info = self.probe(source)
        if not info["audio"] or start < 0 or duration <= 0 or start + duration > info["duration"] + .04:
            raise EditError("配音或原声片段超出实际音频范围。")
        timing = ["-t", str(duration)]
        if samples is not None:
            if type(samples) is not int or samples <= 0:
                raise EditError("内部声音采样长度无效。")
            # Pad only the already validated frame-quantization tail. Trim after
            # resampling so sample counts refer to the final 48 kHz clock.
            timing = ["-af", f"aresample=48000,atrim=duration={duration},apad=whole_len={samples},atrim=end_sample={samples},asetpts=PTS-STARTPTS"]
        # Observation proxies use the first audio stream. Automatic FFmpeg
        # selection can prefer a different language with more channels.
        self.ff("-ss", str(start), "-i", source, "-map", "0:a:0", *timing, "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", "-rf64", "auto", output)
        return self.probe(output)

    def thumbnail(self, source: Path, output: Path, at: float, *, width: int = 320):
        jpeg = output.suffix.lower() in (".jpg", ".jpeg")
        scale = f"scale='min({width},iw)':-2" + (":out_range=full" if jpeg else "")
        self.ff("-ss", str(at), "-i", source, "-frames:v", "1", "-vf", scale,
                *(["-pix_fmt", "yuvj420p"] if jpeg else []), output)
        actual = filesystem_path(output)
        if not actual.is_file() or not actual.stat().st_size:
            raise EditError("镜头缩略图生成未完成。")

    def waveform(self, audio: Path, output: Path):
        self.ff("-i", audio, "-filter_complex", "[0:a:0]aformat=channel_layouts=mono,showwavespic=s=1200x80:colors=9dd6b2", "-frames:v", "1", output)
        actual = filesystem_path(output)
        if not actual.is_file() or not actual.stat().st_size:
            raise EditError("声音波形生成未完成。")

    def silences(self, audio: Path, metadata: Path, *, noise_db=-42, minimum=.12):
        self.ff("-i", audio, "-map", "0:a:0", "-af", f"silencedetect=noise={noise_db}dB:d={minimum},ametadata=mode=print:file={filter_filename(metadata)}", "-f", "null", "-")
        events = re.findall(r"^lavfi\.silence_(start|end)=([0-9.]+)$", filesystem_path(metadata).read_text(encoding="utf-8"), re.M)
        result, start = [], None
        for kind, value in events:
            if kind == "start":
                start = float(value)
            elif start is not None:
                result.append((start, float(value)))
                start = None
        if start is not None:
            result.append((start, self.probe(audio)["duration"]))
        return result

    def concat(self, clips: list[Path], output: Path):
        self._concat(clips, output, ["-an", "-movflags", "+faststart"])

    def concat_audio(self, clips: list[Path], output: Path):
        self._concat(clips, output, ["-vn", "-rf64", "auto"])

    def _concat(self, clips: list[Path], output: Path, options: list[str]):
        # All intermediate filenames belong to this render directory. User paths never become demuxer code.
        if not clips or any(p.parent != output.parent for p in clips):
            raise EditError("内部拼接素材位置不一致。")
        manifest = output.parent / f"concat-{uuid.uuid4().hex}.txt"
        filesystem_path(manifest).write_text("\n".join(f"file '{p.name}'" for p in clips), encoding="utf-8")
        self.ff("-f", "concat", "-safe", "1", "-i", manifest.resolve(), "-c", "copy", *options, output.resolve())

    def _video_frame_count(self, path: Path) -> int:
        value = json.loads(self.run([self.ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
                                     "-show_entries", "stream=nb_read_frames", "-of", "json", path]))
        streams = value.get("streams", [])
        if len(streams) != 1 or not str(streams[0].get("nb_read_frames", "")).isdigit():
            raise EditError("无法确认转场合成的实际画面帧数。")
        return int(streams[0]["nb_read_frames"])

    def compose_picture(self, clips: list[Path], transitions: list[str], frame_counts: list[int], fps: int, output: Path):
        """Compose frame-preserving scene dissolves without moving the audio clock.

        A dissolve replaces the last half-window of the former clip and the
        first half-window of the latter clip with one equally long blended
        window. No source frame outside the reviewed cuts is introduced and
        the concatenated frame count remains unchanged.
        """
        if (not clips or len(clips) != len(transitions) or len(clips) != len(frame_counts)
                or transitions[0] != "cut" or any(mode not in ("cut", "dissolve") for mode in transitions)):
            raise EditError("内部镜头切换计划无效。")
        if not any(mode == "dissolve" for mode in transitions):
            self.concat(clips, output)
            return
        half = transition_frames(fps) // 2
        incoming = [mode == "dissolve" for mode in transitions]
        outgoing = [index + 1 < len(clips) and transitions[index + 1] == "dissolve" for index in range(len(clips))]
        for index, frames in enumerate(frame_counts):
            if type(frames) is not int or frames <= half * (int(incoming[index]) + int(outgoing[index])):
                raise EditError("镜头太短，无法保持真实帧数完成叠化。")
        if any(clip.parent != output.parent for clip in clips):
            raise EditError("内部拼接素材位置不一致。")
        # Sequential concat cannot consume later filtered inputs until earlier
        # ones finish. One graph for every shot therefore buffers decoded
        # pictures for the whole film. Materialize bodies and two-shot edges
        # in timeline order, then demux the uniform encoded parts sequentially.
        prefix = f"compose-{uuid.uuid4().hex}"
        parts, lengths = [], []

        def encode(arguments, graph, frames):
            part = output.parent / f"{prefix}-{len(parts)}.mp4"
            self.ff(*arguments, "-filter_complex", graph, "-map", "[outv]", "-an",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", "-bf", "0",
                    "-video_track_timescale", str(fps), "-movflags", "+faststart", part.resolve())
            parts.append(part)
            lengths.append(frames)

        transition_count = half * 2
        denominator = transition_count - 1
        for index, frames in enumerate(frame_counts):
            if incoming[index]:
                previous_frames = frame_counts[index - 1]
                graph = (
                    f"[0:v]trim=start_frame={previous_frames - half}:end_frame={previous_frames},"
                    f"setpts=N/{fps}/TB,tpad=stop_mode=clone:stop={half},"
                    f"trim=end_frame={transition_count},setpts=N/{fps}/TB,format=yuv420p[tail];"
                    f"[1:v]trim=start_frame=0:end_frame={half},setpts=N/{fps}/TB,"
                    f"tpad=start_mode=clone:start={half},trim=end_frame={transition_count},"
                    f"setpts=N/{fps}/TB,format=yuv420p[head];"
                    f"[tail][head]blend=all_expr=A*(1-N/{denominator})+B*N/{denominator}:shortest=1,"
                    f"trim=end_frame={transition_count},setpts=N/{fps}/TB,format=yuv420p[outv]"
                )
                encode(["-i", clips[index - 1].resolve(), "-i", clips[index].resolve()], graph, transition_count)
            start = half if incoming[index] else 0
            end = frames - half if outgoing[index] else frames
            encode(["-i", clips[index].resolve()],
                   f"[0:v]trim=start_frame={start}:end_frame={end},setpts=N/{fps}/TB,format=yuv420p[outv]",
                   end - start)
        # MP4's container duration is rounded to milliseconds. Declare each
        # duration from cumulative frame boundaries instead, so fractional
        # frame periods cannot accumulate gaps over hundreds of parts. The
        # common track timebase maps each timestamp back to an exact frame.
        # Parts disable B frames so even a two-frame edge has the same decode
        # clock as the long bodies; their reorder delays must not differ.
        manifest = output.parent / f"{prefix}.txt"
        lines, cursor = [], 0
        for part, frames in zip(parts, lengths):
            micros = round((cursor + frames) * 1_000_000 / fps) - round(cursor * 1_000_000 / fps)
            lines.extend([f"file '{part.name}'", f"duration {micros // 1_000_000}.{micros % 1_000_000:06d}"])
            cursor += frames
        filesystem_path(manifest).write_text("\n".join(lines), encoding="utf-8")
        self.ff("-f", "concat", "-safe", "1", "-i", manifest.resolve(), "-c", "copy", "-an",
                "-video_track_timescale", str(fps), "-movflags", "+faststart", output.resolve())
        if self._video_frame_count(output) != sum(frame_counts):
            raise EditError("叠化改变了成片总帧数，未生成音画错位的结果。")
        for part in parts:
            filesystem_path(part).unlink()
        filesystem_path(manifest).unlink()


    def render(self, plan: dict, directory: Path, *, progress=lambda *args: None, preserved_blocks: dict | None = None) -> Path:
        plan = copy.deepcopy(plan)
        plan = validate_plan(plan, ready=True)
        from .captions import timed_captions
        filesystem_path(directory).mkdir(parents=True, exist_ok=False)
        sources = {s["id"]: local_file(s["path"], "原片") for s in plan["sources"]}
        for source in plan["sources"]:
            if source.get("sha256") and file_digest(sources[source["id"]]) != source["sha256"]:
                raise EditError("原片文件内容已变化，请重新分析素材后再生成成片。")
        info = {key: self.probe(path) for key, path in sources.items()}
        if any(not item["video"] for item in info.values()):
            raise EditError("原片中存在没有视频画面的文件。")
        first = next(iter(info.values()))
        options = plan.get("output", {})
        width, height, fps = int(options.get("width", first["width"])), int(options.get("height", first["height"])), int(options.get("fps", 30))
        if not 32 <= width <= 4096 or not 32 <= height <= 4096 or width % 2 or height % 2 or not 1 <= fps <= 60:
            raise EditError("成片尺寸或帧率不受支持。")
        for i, block in enumerate(plan["blocks"], 1):
            if block["kind"] == "narration":
                actual = self.probe(local_file(block["audio"]["path"], "解说配音"))
                if not actual["audio"] or abs(actual["duration"] - float(block["audio"].get("in", 0)) - (block["end"] - block["start"])) > 1 / fps + .02:
                    raise EditError(f"第 {i} 段配音时长与剪辑计划不一致。")
        list(timed_captions(plan, preserved_blocks=preserved_blocks))
        # Preserve the source's picture/audio offset. If video starts after the
        # requested in-point, display its first real frame on the initial grid;
        # subtracting STARTPTS for an equal-speed cut can pull an out-of-range
        # lookahead frame into the selected interval.
        video_filter = f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps}:start_time=0"
        videos, audios, picture_clips, picture_transitions, picture_frames = [], [], [], [], []
        for index, block in enumerate(plan["blocks"]):
            progress(index / len(plan["blocks"]), f"合成第 {index + 1} / {len(plan['blocks'])} 段")
            shots = []
            for shot_index, shot in enumerate(block["shots"]):
                source, metadata = sources[shot["sourceId"]], info[shot["sourceId"]]
                if shot["out"] > metadata["duration"] + 1 / fps:
                    raise EditError(f"第 {index + 1} 段镜头超出实际原片。")
                clip = directory / f"v-{index}-{shot_index}.mp4"
                from .contract import shot_duration
                target = shot_duration(shot)
                source_duration = shot["out"] - shot["in"]
                retime = f"setpts=(PTS-STARTPTS)*{target / source_duration}," if abs(target - source_duration) > 1e-6 else ""
                native = directory / f"native-{index}-{shot_index}.nut"
                self.ff("-ss", str(shot["in"]), "-t", str(source_duration), "-i", source,
                        "-map", "0:v:0", "-an", "-c:v", "ffv1", "-enc_time_base", "demux", "-fps_mode", "passthrough", native)
                self.ff("-copyts", "-i", native, "-t", str(target), "-an", "-vf", retime + video_filter,
                        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", clip)
                shots.append(clip)
                picture_clips.append(clip)
                picture_transitions.append(shot.get("transitionIn", "cut"))
                picture_frames.append(round(target * fps))
            joined = directory / f"video-{index}.mp4"
            self.concat(shots, joined)
            duration = block["end"] - block["start"]
            # Cumulative boundaries avoid rounding drift when fps does not
            # divide 48000 (for example seven frames must total 48000 samples).
            samples = round(block["end"] * 48000) - round(block["start"] * 48000)
            audio = directory / f"audio-{index}.wav"
            if block["kind"] == "original":
                shot = block["shots"][0]
                if info[shot["sourceId"]]["audio"]:
                    self.audio_clip(sources[shot["sourceId"]], audio, shot["in"], duration, samples=samples)
                elif block.get("eventType") in ("action", "emotion", "user") and not block.get("subtitleText"):
                    # This selected source genuinely has no audio stream. Preserve
                    # that silence in the mixed output rather than inventing sound.
                    self.ff("-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-af", f"atrim=end_sample={samples}", "-c:a", "pcm_s16le", "-rf64", "auto", audio)
                else:
                    raise EditError("这段原片没有可保留的声音，不能当作对白片段交付。")
            else:
                source_audio = local_file(block["audio"]["path"], "解说配音")
                source_in = float(block["audio"].get("in", 0))
                actual = self.probe(source_audio)
                if not actual["audio"] or abs((actual["duration"] - source_in) - duration) > 1 / fps + .02:
                    raise EditError(f"第 {index + 1} 段配音时长与剪辑计划不一致。")
                self.audio_clip(source_audio, audio, source_in, min(duration, actual["duration"] - source_in), samples=samples)
            volume = audio_mix_volume(block)
            if abs(volume - 1) > 1e-9:
                adjusted = directory / f"audio-{index}-gain.wav"
                self.ff("-i", audio, "-af", f"volume={volume:g}", "-c:a", "pcm_s16le", "-rf64", "auto", adjusted)
                os.replace(filesystem_path(adjusted), filesystem_path(audio))
            videos.append(joined)
            audios.append(audio)
        combined = directory / "picture.mp4"
        sound = directory / "sound.wav"
        self.compose_picture(picture_clips, picture_transitions, picture_frames, fps, combined)
        self.concat_audio(audios, sound)
        subtitle_file = directory / "captions.ass"
        filesystem_path(subtitle_file).write_text(ass_subtitles(plan, width, height, preserved_blocks=preserved_blocks), encoding="utf-8-sig")
        final = directory / "preview.mp4"
        # Encode AAC once, after PCM assembly; joining independently encoded
        # AAC blocks loses priming/skip-sample metadata and shifts the signal.
        self.ff("-i", combined.resolve(), "-i", sound.resolve(), "-map", "0:v:0", "-map", "1:a:0", "-vf", f"ass=filename={filter_filename(subtitle_file)}",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", final.resolve())
        result = self.probe(final)
        if not result["video"] or not result["audio"] or abs(result["duration"] - plan["blocks"][-1]["end"]) > 2 / fps + .05:
            raise EditError("合成结果的音画或时长检查未通过。")
        self.ff("-i", final, "-f", "null", "-")
        progress(1, "预览音画与文件检查完成")
        return final


def ass_time(seconds: float) -> str:
    centiseconds = round(seconds * 100)
    return f"{centiseconds // 360000}:{centiseconds // 6000 % 60:02}:{centiseconds // 100 % 60:02}.{centiseconds % 100:02}"


def ass_subtitles(plan: dict, width: int, height: int, *, preserved_blocks: dict | None = None) -> str:
    from .captions import caption_settings, caption_style, timed_captions
    style_name, animation = caption_settings(plan.get("output"))
    style = caption_style(width, height, style_name)
    size = style["fontPixels"]
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Microsoft YaHei,{size},{style['assPrimary']},&H000000FF,{style['assOutline']},{style['assBack']},{style['bold']},0,0,0,100,100,0,0,1,2,0,2,36,36,{round(height * style['bottomRatio'])},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    # Jianying's transform_y positions the text center. An ASS bottom margin
    # positions the line box instead, so explicitly use the same center here.
    position = rf"{{\an5\pos({width / 2:g},{height * (1 - style['bottomRatio']):g})}}"
    events = []
    for cue in timed_captions(plan, preserved_blocks=preserved_blocks):
        # Subtitle strings are text, not ASS override commands.
        text = cue["text"].replace("\\", "＼").replace("{", "｛").replace("}", "｝")
        effects = {
            "reveal": r"{\fad(140,80)}",
            "pop": r"{\fad(100,80)\t(0,180,\fscx110\fscy110)\t(180,360,\fscx100\fscy100)}",
            "pulse": r"{\fad(100,80)\t(120,300,\fscx105\fscy105)\t(300,480,\fscx100\fscy100)}",
        }
        effect = effects.get(animation, "")
        events.append(f"Dialogue: 0,{ass_time(cue['start'])},{ass_time(cue['end'])},Default,,0,0,0,,{position}{effect}{text}")
    return header + "\n".join(events) + "\n"

"""Private editing TTS process, executed by the bundled IndexTTS Python runtime.

This file deliberately imports no ShuYing business module, task manager, Agent,
voice daemon, or shared prompt. One request owns one model lifetime and output set.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import wave
from pathlib import Path


def emit(kind: str, **data):
    print("__AUTO_EDIT_TTS__" + json.dumps({"type": kind, **data}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--request", required=True, type=Path)
    args = parser.parse_args()
    request_path, runtime = args.request.resolve(), args.runtime.resolve()
    request = json.loads(request_path.read_text(encoding="utf-8"))
    reference = Path(request["reference"]).resolve()
    segments = request["segments"]
    if not reference.is_file() or not isinstance(segments, list) or not segments:
        raise ValueError("本次剪辑缺少参考声音或解说内容。")
    ids = set()
    for segment in segments:
        if not isinstance(segment.get("id"), str) or not segment["id"] or segment["id"] in ids or not isinstance(segment.get("text"), str) or not segment["text"].strip():
            raise ValueError("解说段落编号重复或文字为空。")
        ids.add(segment["id"])
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    sys.path.insert(0, str(runtime))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import torch
    from tts_unicode import bind_unicode_resources
    bind_unicode_resources(runtime)
    from indextts.infer import IndexTTS

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(42)
    emit("loading", device=device)
    model = IndexTTS(cfg_path=str(runtime / "checkpoints/config.yaml"), model_dir=str(runtime / "checkpoints"),
                     device=device, is_fp16=device.startswith("cuda"), use_cuda_kernel=False)
    directory = request_path.parent / "voice-assets"
    directory.mkdir(exist_ok=False)
    results = []
    for index, segment in enumerate(segments):
        emit("segment", index=index, total=len(segments), id=segment["id"])
        path = directory / f"speech-{index:04}.wav"
        started = time.monotonic()
        model.infer_fast(audio_prompt=str(reference), text=segment["text"], output_path=str(path), verbose=False)
        if not path.is_file():
            raise RuntimeError(f"第 {index + 1} 段配音没有生成文件。")
        with wave.open(str(path), "rb") as audio:
            duration, frames, rate = audio.getnframes() / audio.getframerate(), audio.getnframes(), audio.getframerate()
        if frames <= 0 or rate <= 0 or duration <= 0:
            raise RuntimeError(f"第 {index + 1} 段配音没有有效声音。")
        results.append({"id": segment["id"], "text": segment["text"], "path": str(path), "duration": duration,
                        "elapsedSeconds": time.monotonic() - started})
    result = {"engine": "indextts1.5", "device": device, "segments": results}
    (request_path.parent / "voice-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    emit("done", count=len(results))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except Exception as error:
        emit("failed", message=str(error))
        raise

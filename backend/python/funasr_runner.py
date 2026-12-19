# -*- coding: utf-8 -*-
import argparse
import os
import sys
from pathlib import Path


def get_base_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


BASE_DIR = get_base_dir()


def unique_existing_paths(candidates):
    unique = []
    seen = set()
    for path in candidates:
        try:
            resolved = Path(path).resolve()
        except OSError:
            resolved = Path(path)
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        if resolved.exists():
            unique.append(resolved)
    return unique


def configured_runtime_root_candidates():
    configured = os.environ.get("SHUYING_RUNTIME_LOCAL", "").strip()
    candidates = [Path(configured)] if configured else []
    candidates.extend(
        [
            BASE_DIR / "r",
            Path(getattr(sys, "_MEIPASS", BASE_DIR)) / "r",
            Path(__file__).resolve().parent / "r",
        ]
    )
    return candidates


def get_vendor_dirs():
    bundle_dir = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    module_dir = Path(__file__).resolve().parent
    candidates = [
        *[root / "deps" / "vendor" for root in configured_runtime_root_candidates()],
        BASE_DIR / "runtime_local" / "deps" / "vendor",
        bundle_dir / "runtime_local" / "deps" / "vendor",
        module_dir / "runtime_local" / "deps" / "vendor",
        BASE_DIR / "vendor",
        bundle_dir / "vendor",
        module_dir / "vendor",
    ]
    return unique_existing_paths(candidates)


def get_extra_resources_dir():
    bundle_dir = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    module_dir = Path(__file__).resolve().parent
    candidates = [
        *[root / "resources" / "extra_resources" for root in configured_runtime_root_candidates()],
        BASE_DIR / "runtime_local" / "resources" / "extra_resources",
        bundle_dir / "runtime_local" / "resources" / "extra_resources",
        module_dir / "runtime_local" / "resources" / "extra_resources",
        BASE_DIR / "extra_resources",
        bundle_dir / "extra_resources",
        module_dir / "extra_resources",
    ]
    found = unique_existing_paths(candidates)
    return found[0] if found else BASE_DIR / "runtime_local" / "resources" / "extra_resources"


VENDOR_DIRS = get_vendor_dirs()
for vendor_dir in reversed(VENDOR_DIRS):
    sys.path.insert(0, str(vendor_dir))


def add_dll_directory(path):
    path = Path(path)
    if not path.exists():
        return
    text = str(path)
    os.environ["PATH"] = text + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(text)
        except OSError:
            pass


def configure_runtime_paths():
    for vendor_dir in VENDOR_DIRS:
        add_dll_directory(vendor_dir)
        for path in (
            vendor_dir / "nvidia" / "cublas" / "bin",
            vendor_dir / "nvidia" / "cuda_nvrtc" / "bin",
            vendor_dir / "nvidia" / "cudnn" / "bin",
        ):
            add_dll_directory(path)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("MODELSCOPE_CACHE", str(get_extra_resources_dir() / "funasr_models"))


def format_srt_time(seconds):
    ms_total = max(int(round(float(seconds or 0.0) * 1000)), 0)
    ms = ms_total % 1000
    total_seconds = ms_total // 1000
    sec = total_seconds % 60
    total_minutes = total_seconds // 60
    minute = total_minutes % 60
    hour = total_minutes // 60
    return f"{hour:02d}:{minute:02d}:{sec:02d},{ms:03d}"


def to_seconds(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number > 1000:
        number = number / 1000.0
    return max(number, 0.0)


def normalize_text(value):
    return " ".join(str(value or "").replace("\r", "\n").split()).strip()


def split_text_for_fallback(text, max_chars=34):
    text = normalize_text(text)
    if not text:
        return []
    pieces = []
    current = ""
    break_chars = set("。！？!?；;，,")
    for char in text:
        current += char
        if char in break_chars or len(current) >= max_chars:
            pieces.append(current.strip())
            current = ""
    if current.strip():
        pieces.append(current.strip())
    return [piece for piece in pieces if piece]


def segments_from_result_item(item):
    if not isinstance(item, dict):
        return []
    segments = []
    sentence_info = item.get("sentence_info")
    if isinstance(sentence_info, list):
        for sentence in sentence_info:
            if not isinstance(sentence, dict):
                continue
            text = normalize_text(sentence.get("text"))
            if not text:
                continue
            start = to_seconds(sentence.get("start"))
            end = to_seconds(sentence.get("end"))
            if end <= start:
                end = start + max(len(text) / 5.5, 0.8)
            segments.append({"start": start, "end": end, "text": text})
    if segments:
        return segments

    text = normalize_text(item.get("text"))
    if not text:
        return []
    timestamps = item.get("timestamp")
    if isinstance(timestamps, list) and timestamps:
        start = to_seconds((timestamps[0] or [0, 0])[0] if isinstance(timestamps[0], (list, tuple)) else 0)
        last = timestamps[-1]
        end_value = last[1] if isinstance(last, (list, tuple)) and len(last) > 1 else 0
        end = max(to_seconds(end_value), start + max(len(text) / 5.5, 1.0))
    else:
        start = 0.0
        end = max(len(text) / 5.5, 1.0)
    pieces = split_text_for_fallback(text)
    if not pieces:
        return [{"start": start, "end": end, "text": text}]
    span = max(end - start, 0.5)
    step = span / max(len(pieces), 1)
    for index, piece in enumerate(pieces):
        piece_start = start + index * step
        piece_end = end if index == len(pieces) - 1 else min(end, piece_start + step)
        segments.append({"start": piece_start, "end": max(piece_end, piece_start + 0.3), "text": piece})
    return segments


def normalize_segments(result):
    segments = []
    items = result if isinstance(result, list) else [result]
    for item in items:
        segments.extend(segments_from_result_item(item))
    segments.sort(key=lambda item: (item["start"], item["end"], item["text"]))
    cleaned = []
    seen = set()
    for item in segments:
        text = normalize_text(item.get("text"))
        if not text:
            continue
        key = (round(float(item.get("start", 0.0) or 0.0), 2), text)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({
            "start": max(float(item.get("start", 0.0) or 0.0), 0.0),
            "end": max(float(item.get("end", 0.0) or 0.0), float(item.get("start", 0.0) or 0.0)),
            "text": text,
        })
    return cleaned


def write_outputs(segments, output_base, write_txt=False, write_srt=False):
    output_base = Path(output_base)
    output_base.parent.mkdir(parents=True, exist_ok=True)
    if write_txt:
        output_base.with_suffix(".txt").write_text("\n".join(item["text"] for item in segments), encoding="utf-8")
    if write_srt:
        blocks = []
        for index, item in enumerate(segments, 1):
            blocks.append(
                f"{index}\n"
                f"{format_srt_time(item['start'])} --> {format_srt_time(item['end'])}\n"
                f"{item['text']}"
            )
        output_base.with_suffix(".srt").write_text("\n\n".join(blocks), encoding="utf-8")


def has_cuda():
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def transcribe_once(args, device):
    from funasr import AutoModel

    kwargs = {
        "model": str(args.model),
        "device": device,
        "batch_size_s": max(int(args.batch_size_s or 300), 30),
    }
    if args.vad_model:
        kwargs["vad_model"] = str(args.vad_model)
    if args.punc_model:
        kwargs["punc_model"] = str(args.punc_model)
    model = AutoModel(**kwargs)
    result = model.generate(input=str(args.file), batch_size_s=kwargs["batch_size_s"])
    return normalize_segments(result)


def parse_args(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("-m", "--model", required=True)
    parser.add_argument("-f", "--file", required=True)
    parser.add_argument("-l", "--language", default="zh")
    parser.add_argument("--prompt", default="")
    parser.add_argument("-t", "--threads", type=int, default=max((os.cpu_count() or 4) - 1, 1))
    parser.add_argument("-otxt", "--output-txt", action="store_true")
    parser.add_argument("-osrt", "--output-srt", action="store_true")
    parser.add_argument("-of", "--output-file", required=True)
    parser.add_argument("--device", default=os.environ.get("SHUYING_FUNASR_DEVICE", "auto"))
    parser.add_argument("--cuda-visible-device", default="")
    parser.add_argument("--cuda-device-index", default="")
    parser.add_argument("--cuda-device-name", default="")
    parser.add_argument("--vad-model", default=os.environ.get("SHUYING_FUNASR_VAD_MODEL", ""))
    parser.add_argument("--punc-model", default=os.environ.get("SHUYING_FUNASR_PUNC_MODEL", ""))
    parser.add_argument("--batch-size-s", type=int, default=int(os.environ.get("SHUYING_FUNASR_BATCH_SIZE_S", "300")))
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv or sys.argv[1:])
    requested = str(args.device or "auto").lower()
    cuda_visible_device = str(args.cuda_visible_device or "").strip()
    if requested in {"cuda", "gpu"}:
        if not cuda_visible_device:
            print("funasr: explicit CUDA requires a locked device UUID or index", file=sys.stderr, flush=True)
            return 3
        os.environ["CUDA_VISIBLE_DEVICES"] = cuda_visible_device
    configure_runtime_paths()
    if requested == "auto":
        requested = "cuda" if has_cuda() else "cpu"
    attempts = ["cuda" if requested == "gpu" else requested]

    last_error = None
    for device in attempts:
        try:
            identity = (
                f" locked_cuda_device={cuda_visible_device}"
                f" source_index={args.cuda_device_index or 'unknown'}"
                f" source_name={args.cuda_device_name or 'unknown'}"
                if device == "cuda"
                else ""
            )
            print(f"funasr: starting device={device}{identity}", flush=True)
            segments = transcribe_once(args, device)
            write_outputs(segments, args.output_file, write_txt=args.output_txt, write_srt=args.output_srt)
            print(f"funasr: completed device={device} segments={len(segments)}{identity}", flush=True)
            return 0 if segments else 3
        except Exception as error:
            last_error = error
            print(f"funasr: {device} failed: {error}", file=sys.stderr, flush=True)
            continue
    print(f"funasr: failed: {last_error}", file=sys.stderr, flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

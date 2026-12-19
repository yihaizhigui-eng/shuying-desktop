"""Offline, word-preserving punctuation restoration for timed subtitles.

The bundled FunASR CT-Transformer is used only through its local model path.
Every prediction is projected back onto the original subtitle characters, so
the caller's timestamps and words can never be changed by this post-process.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Iterable

from shuying_app.config.paths import first_existing_path, runtime_local_dir, runtime_resource_dir


TIMED_SUBTITLE_RE = re.compile(
    r"^(?P<prefix>\s*\[(?P<start>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)\s*-\s*"
    r"(?P<end>\d{1,2}:\d{2}(?::\d{2})?(?:[,.]\d{1,3})?)\])(?P<spacing>\s*)(?P<text>.*)$"
)
LEADING_SUBTITLE_ROLE_MARKER_RE = re.compile(r"^(?P<role>\[[^\]\r\n]{1,40}\])(?P<body>.*)$")
MODEL_PUNCTUATION = frozenset("，。！？；：、,.!?;:…")
TERMINAL_PUNCTUATION = frozenset("。！？.!?")
LOCAL_MODEL_NAME = "iic/punc_ct-transformer_zh-cn-common-vocab272727-pytorch"
LOCAL_JIYING_RELATIVE_PATH = Path("resources/extra_resources/jiying_model_api")
LOCAL_MODEL_RELATIVE_PATH = LOCAL_JIYING_RELATIVE_PATH / "models/subtitle/punc_model_path"
LOCAL_VENV_RELATIVE_PATH = LOCAL_JIYING_RELATIVE_PATH / ".venv/Scripts/python.exe"
LOCAL_DIRECTML_MODEL_NAME = "model_directml.onnx"


def _timestamp_seconds(value: str) -> float | None:
    parts = str(value or "").replace(",", ".").split(":")
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except (TypeError, ValueError):
        return None
    return None


def _is_core_character(character: str) -> bool:
    return bool(character) and not character.isspace() and not unicodedata.category(character).startswith("P")


def _word_stream(value: str) -> str:
    return "".join(character for character in str(value or "") if _is_core_character(character)).casefold()


def split_leading_subtitle_role_marker(value: str) -> tuple[str, str]:
    """Return an exact leading ``[role]`` marker and its dialogue body.

    Dialogue roles are metadata added after OCR, not speech for the punctuation
    model.  Keeping the marker byte-for-byte outside model input also ensures
    descriptive labels such as ``[女孩（哽咽）]`` retain their parentheses.
    """

    text = str(value or "")
    match = LEADING_SUBTITLE_ROLE_MARKER_RE.match(text)
    if match is None:
        return "", text
    return match.group("role"), match.group("body")


def _punctuation_positions(value: str) -> dict[int, str]:
    positions: dict[int, str] = {}
    core_count = 0
    for character in str(value or ""):
        if _is_core_character(character):
            core_count += 1
        elif character in MODEL_PUNCTUATION:
            positions[core_count] = positions.get(core_count, "") + character
    return positions


def _apply_model_punctuation(source: str, predicted: str) -> tuple[str, int] | None:
    """Apply predicted punctuation only when every original word is retained."""

    source = str(source or "")
    predicted = str(predicted or "")
    if not source or _word_stream(source) != _word_stream(predicted):
        return None
    existing = _punctuation_positions(source)
    proposed = _punctuation_positions(predicted)
    output: list[str] = []
    added = 0
    core_count = 0
    for character in source:
        output.append(character)
        if not _is_core_character(character):
            continue
        core_count += 1
        marks = proposed.get(core_count, "")
        if not marks or existing.get(core_count):
            continue
        output.append(marks)
        added += len(marks)
    return "".join(output), added


def _last_visible_character(value: str) -> str:
    return next((character for character in reversed(str(value or "")) if not character.isspace()), "")


def _append_terminal_period(value: str) -> tuple[str, int]:
    value = str(value or "")
    if len(_word_stream(value)) < 3 or _last_visible_character(value) in TERMINAL_PUNCTUATION:
        return value, 0
    end_index = len(value.rstrip())
    return f"{value[:end_index]}。{value[end_index:]}", 1


def _temporal_terminal_period(
    text: str,
    start_seconds: float | None,
    end_seconds: float | None,
    next_start_seconds: float | None,
    *,
    is_last: bool,
) -> tuple[str, int]:
    """Use only an explicit subtitle pause or the final subtitle as evidence."""

    if is_last:
        return _append_terminal_period(text)
    if end_seconds is None or next_start_seconds is None:
        return text, 0
    duration = max(end_seconds - (start_seconds or end_seconds), 0.0)
    pause_threshold = max(0.75, min(1.50, duration * 0.75))
    if next_start_seconds - end_seconds >= pause_threshold:
        return _append_terminal_period(text)
    return text, 0


def resolve_bundled_funasr_punctuation_runtime(runtime_root: str | Path | None = None) -> dict[str, Any]:
    """Return only a complete, packaged offline FunASR punctuation runtime."""

    if runtime_root is None:
        root = runtime_local_dir().resolve()
        canonical_jiying_root = runtime_resource_dir("extra_resources", "jiying_model_api")
        jiying_root = first_existing_path(
            root / "j",
            canonical_jiying_root,
            runtime_resource_dir("extra_resources", "modelApi"),
            default=canonical_jiying_root,
        ).resolve()
    else:
        root = Path(runtime_root).resolve()
        canonical_jiying_root = root / LOCAL_JIYING_RELATIVE_PATH
        jiying_root = first_existing_path(
            root / "j",
            canonical_jiying_root,
            root / "resources" / "extra_resources" / "modelApi",
            default=canonical_jiying_root,
        ).resolve()
    model_path = jiying_root / "models" / "subtitle" / "punc_model_path"
    python_path = jiying_root / ".venv" / "Scripts" / "python.exe"
    required = (model_path / "model.pt", model_path / "config.yaml", model_path / "tokens.json", python_path)
    available = all(path.is_file() for path in required)
    directml_root = root / "deps" / "vendor_onnxruntime_directml"
    directml_python = root / "python" / "python.exe"
    directml_model = model_path / LOCAL_DIRECTML_MODEL_NAME
    directml_required = (
        directml_model,
        directml_python,
        directml_root / "onnxruntime" / "capi" / "onnxruntime_pybind11_state.pyd",
        directml_root / "onnxruntime" / "capi" / "onnxruntime.dll",
        directml_root / "onnxruntime" / "capi" / "DirectML.dll",
    )
    return {
        "available": available,
        "directmlAvailable": all(path.is_file() for path in directml_required),
        "runtimeRoot": str(root),
        "jiyingRoot": str(jiying_root),
        "modelPath": str(model_path),
        "pythonPath": str(python_path),
        "directmlPythonPath": str(directml_python),
        "directmlRuntimePath": str(directml_root),
        "directmlModelPath": str(directml_model),
        "model": LOCAL_MODEL_NAME,
        "source": "bundled_funasr_ct_transformer",
        "missing": [str(path) for path in required if not path.is_file()],
        "directmlMissing": [str(path) for path in directml_required if not path.is_file()],
    }


_FUNASR_PUNCTUATION_PROGRAM = r'''
import contextlib
import json
import os
import sys

payload = json.loads(sys.stdin.read())
with contextlib.redirect_stdout(sys.stderr):
    import torch
    from funasr import AutoModel
    requested_device = str(payload.get("device") or "auto").strip().lower()
    if requested_device == "auto":
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
    elif requested_device in {"cuda", "gpu"}:
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA was required for punctuation but is unavailable")
        device = "cuda:0"
    else:
        device = requested_device
    model = AutoModel(model=payload["modelPath"], device=device, disable_update=True)
    results = model.generate(input=payload["texts"])
    if not isinstance(results, list) or len(results) != len(payload["texts"]):
        raise RuntimeError("punctuation batch returned an incomplete result")
    outputs = [str((item or {}).get("text") or "") for item in results]
sys.stdout.write(json.dumps({"texts": outputs, "device": device}, ensure_ascii=True))
'''


_FUNASR_PUNCTUATION_DIRECTML_PROGRAM = r'''
import json
import math
import sys
from pathlib import Path

import numpy as np
import onnxruntime as ort
import yaml

payload = json.loads(sys.stdin.read())
model_dir = Path(payload["modelPath"])
tokens = json.loads((model_dir / "tokens.json").read_text("utf-8"))
config = yaml.safe_load((model_dir / "config.yaml").read_text("utf-8"))
token_to_id = {value: index for index, value in enumerate(tokens)}
unknown_id = len(tokens) - 1
punctuation = list(config["model_conf"]["punc_list"])
period_index = punctuation.index("。")

options = ort.SessionOptions()
options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
options.enable_mem_pattern = False
options.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
device_id = int(payload.get("deviceId") or 0)
session = ort.InferenceSession(
    payload["modelOnnxPath"],
    sess_options=options,
    providers=[("DmlExecutionProvider", {"device_id": device_id})],
)

def split_words(text):
    words = []
    for segment in str(text or "").split():
        current = ""
        for character in segment:
            if len(character.encode()) == 1:
                current += character
            else:
                if current:
                    words.append(current)
                    current = ""
                words.append(character)
        if current:
            words.append(current)
    return words

def position_encoding(length):
    positions = np.arange(1, length + 1, dtype=np.float32)[:, None]
    scale = np.exp(
        np.arange(128, dtype=np.float32) * (-math.log(10000.0) / 127.0)
    )[None, :]
    angles = positions * scale
    return np.concatenate((np.sin(angles), np.cos(angles)), axis=1)[None, :, :].astype(np.float32)

def infer_words(words):
    input_ids = np.array(
        [[token_to_id.get(word, unknown_id) for word in words]],
        dtype=np.int32,
    )
    lengths = np.array([len(words)], dtype=np.int32)
    logits = session.run(
        None,
        {
            "inputs": input_ids,
            "text_lengths": lengths,
            "position_encoding": position_encoding(len(words)),
        },
    )[0]
    return np.argmax(logits, axis=-1)[0]

def punctuate(text):
    words = split_words(text)
    if not words:
        return ""
    chunks = [words[index:index + 20] for index in range(0, len(words), 20)]
    cached_words = []
    output = ""
    for chunk_index, chunk in enumerate(chunks):
        active_words = cached_words + chunk
        predictions = infer_words(active_words)
        if chunk_index < len(chunks) - 1:
            sentence_end = -1
            last_comma = -1
            for index in range(len(predictions) - 2, 1, -1):
                mark = punctuation[int(predictions[index])]
                if mark in {"。", "？"}:
                    sentence_end = index
                    break
                if last_comma < 0 and mark == "，":
                    last_comma = index
            if sentence_end < 0 and len(active_words) > 200 and last_comma >= 0:
                sentence_end = last_comma
                predictions[sentence_end] = period_index
            cached_words = active_words[sentence_end + 1:]
            active_words = active_words[:sentence_end + 1]
            predictions = predictions[:sentence_end + 1]
        for word_index, (word, prediction) in enumerate(zip(active_words, predictions)):
            if (
                word_index > 0
                and len(word[0].encode()) == 1
                and len(active_words[word_index - 1][0].encode()) == 1
            ):
                output += " "
            output += word
            mark = punctuation[int(prediction)]
            if mark != "_":
                output += mark
    if output.endswith(("，", "、")):
        output = output[:-1] + "。"
    elif not output.endswith(("。", "？")):
        output += "。"
    return output

outputs = [punctuate(text) for text in payload["texts"]]
sys.stdout.write(json.dumps({
    "texts": outputs,
    "device": f"directml:{device_id}",
    "provider": "DmlExecutionProvider",
}, ensure_ascii=True))
'''


def run_bundled_funasr_punctuation(
    texts: Iterable[str],
    runtime: dict[str, Any],
    *,
    timeout_seconds: float = 45.0,
    device: str = "auto",
) -> tuple[list[str], dict[str, Any]]:
    """Run the delivered CT-Transformer without network access or credentials."""

    source_texts = [str(text or "") for text in texts]
    if not source_texts:
        return [], {"device": str(device or "auto")}
    if not runtime.get("available"):
        raise RuntimeError("bundled FunASR punctuation runtime is unavailable")
    requested_device = str(device or "auto").strip().lower()
    if requested_device == "directml" and not runtime.get("directmlAvailable"):
        raise RuntimeError("bundled FunASR DirectML punctuation runtime is unavailable")
    environment = dict(os.environ)
    # The bridge may set PYTHONPATH to its own vendor tree.  Letting that leak
    # into Jiying's Python 3.12 venv can import an incompatible Python 3.14
    # Torch build before the venv's bundled dependencies.
    environment.pop("PYTHONPATH", None)
    environment.update({
        "MODELSCOPE_OFFLINE": "1",
        "HF_HUB_OFFLINE": "1",
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "MODELSCOPE_CACHE": str(Path(tempfile.gettempdir()) / "shuying-modelscope-offline"),
    })
    python_path = str(runtime["pythonPath"])
    program = _FUNASR_PUNCTUATION_PROGRAM
    cwd = str(Path(runtime["pythonPath"]).parents[2])
    if requested_device == "directml":
        directml_root = Path(runtime["directmlRuntimePath"])
        vendor_root = Path(runtime["runtimeRoot"]) / "deps" / "vendor"
        environment["PYTHONPATH"] = os.pathsep.join((str(directml_root), str(vendor_root)))
        environment["PATH"] = os.pathsep.join(
            (str(directml_root / "onnxruntime" / "capi"), environment.get("PATH", ""))
        )
        python_path = str(runtime["directmlPythonPath"])
        program = _FUNASR_PUNCTUATION_DIRECTML_PROGRAM
        cwd = str(runtime["runtimeRoot"])
    process = subprocess.run(
        [python_path, "-c", program],
        input=json.dumps(
            {
                "modelPath": runtime["modelPath"],
                "modelOnnxPath": runtime.get("directmlModelPath"),
                "texts": source_texts,
                "device": device,
                "deviceId": 0,
            },
            ensure_ascii=True,
        ),
        text=True,
        encoding="utf-8",
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        # pyvenv.cfg names ``python312`` relative to the Jiying runtime root.
        # Starting there keeps the embedded virtualenv relocatable.
        cwd=cwd,
        env=environment,
        timeout=max(float(timeout_seconds), 1.0),
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(f"bundled FunASR punctuation failed: {process.stderr[-500:]}")
    try:
        payload = json.loads(process.stdout)
        outputs = payload.get("texts") if isinstance(payload, dict) else None
    except json.JSONDecodeError as exc:
        raise RuntimeError("bundled FunASR punctuation returned invalid JSON") from exc
    if not isinstance(outputs, list) or len(outputs) != len(source_texts):
        raise RuntimeError("bundled FunASR punctuation returned an incomplete result")
    actual_device = str(payload.get("device") or "").strip()
    if not actual_device:
        raise RuntimeError("bundled FunASR punctuation did not report its execution device")
    if requested_device in {"cuda", "gpu"} and not actual_device.lower().startswith("cuda"):
        raise RuntimeError(
            f"bundled FunASR punctuation did not use required CUDA device: {actual_device}"
        )
    if requested_device == "cpu" and actual_device.lower() != "cpu":
        raise RuntimeError(
            f"bundled FunASR punctuation did not use required CPU device: {actual_device}"
        )
    if requested_device == "directml":
        if not actual_device.lower().startswith("directml") or payload.get("provider") != "DmlExecutionProvider":
            raise RuntimeError(
                "bundled FunASR punctuation did not use required DirectML provider: "
                f"device={actual_device} provider={payload.get('provider')}"
            )
    return [str(value or "") for value in outputs], {
        "device": actual_device,
        "provider": str(payload.get("provider") or ""),
    }


def restore_subtitle_punctuation(
    timed_text: str,
    *,
    prefer_local_model: bool = True,
    runtime_root: str | Path | None = None,
    timeout_seconds: float = 45.0,
    model_runner: Callable[[Iterable[str], dict[str, Any]], list[str]] | None = None,
    device: str = "auto",
) -> tuple[str, dict[str, Any]]:
    """Restore punctuation while retaining every timestamp, word, and line."""

    raw_lines = str(timed_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    rows: list[dict[str, Any]] = []
    for raw in raw_lines:
        match = TIMED_SUBTITLE_RE.match(raw)
        if not match:
            rows.append({"raw": raw, "timed": False})
            continue
        role_marker, dialogue_body = split_leading_subtitle_role_marker(match.group("text"))
        rows.append({
            "raw": raw,
            "timed": True,
            "prefix": match.group("prefix"),
            "spacing": match.group("spacing"),
            "text": match.group("text"),
            "roleMarker": role_marker,
            "dialogueBody": dialogue_body,
            "start": _timestamp_seconds(match.group("start")),
            "end": _timestamp_seconds(match.group("end")),
        })
    timed_rows = [row for row in rows if row.get("timed")]
    runtime = resolve_bundled_funasr_punctuation_runtime(runtime_root)
    started_at = time.perf_counter()
    report: dict[str, Any] = {
        "policy": "bundled_funasr_ct_transformer_hardware_v2",
        "inputLineCount": len(raw_lines),
        "timestampedLineCount": len(timed_rows),
        "model": dict(runtime),
        "modelAcceptedLineCount": 0,
        "fallbackLineCount": 0,
        "addedPunctuationCount": 0,
        "status": "ok",
    }
    predictions: list[str] | None = None
    if prefer_local_model and timed_rows:
        if not runtime.get("available") and model_runner is None:
            raise RuntimeError("bundled FunASR punctuation runtime is unavailable")
        execution: dict[str, Any] = {}
        model_result = (
            model_runner((row["dialogueBody"] for row in timed_rows), runtime)
            if model_runner is not None
            else run_bundled_funasr_punctuation(
                (row["dialogueBody"] for row in timed_rows),
                runtime,
                timeout_seconds=timeout_seconds,
                device=device,
            )
        )
        if isinstance(model_result, tuple):
            predictions, execution = model_result
        else:
            predictions = model_result
        predictions = [str(item or "") for item in predictions]
        if len(predictions) != len(timed_rows):
            raise RuntimeError("punctuation model returned a mismatched line count")
        report["model"].update({"used": True, **execution})
    else:
        report["model"]["used"] = False
        if not prefer_local_model:
            report["model"]["fallbackReason"] = "local_model_disabled"
        elif not runtime.get("available"):
            report["model"]["fallbackReason"] = "local_model_unavailable"

    for index, row in enumerate(timed_rows):
        restored: tuple[str, int] | None = None
        if predictions is not None:
            restored = _apply_model_punctuation(row["dialogueBody"], predictions[index])
            if restored is None:
                raise RuntimeError(
                    f"punctuation model changed subtitle words at timed line {index + 1}"
                )
        if restored is not None:
            restored_body, added = restored
            row["restored"] = f"{row['roleMarker']}{restored_body}"
            report["modelAcceptedLineCount"] += 1
        else:
            next_row = timed_rows[index + 1] if index + 1 < len(timed_rows) else None
            row["restored"], added = _temporal_terminal_period(
                row["dialogueBody"], row["start"], row["end"],
                next_row.get("start") if next_row else None,
                is_last=next_row is None,
            )
            row["restored"] = f"{row['roleMarker']}{row['restored']}"
            report["fallbackLineCount"] += 1
        report["addedPunctuationCount"] += added

    output = "\n".join(
        f"{row['prefix']}{row['spacing']}{row['restored']}" if row.get("timed") else row["raw"]
        for row in rows
    )
    report["elapsedSeconds"] = round(time.perf_counter() - started_at, 3)
    return output, report

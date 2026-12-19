# -*- coding: utf-8 -*-
"""Compatibility helpers for launching the subtitle OCR runner."""

from __future__ import annotations


def normalize_subocr_backend(backend):
    return "cpu" if str(backend or "").strip().lower() == "cpu" else "auto"


def append_subocr_backend_arg(command, backend, omit_backend_arg=False):
    if not omit_backend_arg:
        command.extend(["--backend", normalize_subocr_backend(backend)])
    return command


def collect_subocr_payload_text(payload):
    chunks = []
    if isinstance(payload, dict):
        for key in ("message", "detail", "details", "stderr", "stdout"):
            value = payload.get(key)
            if value:
                chunks.append(str(value))
        tail = payload.get("output_tail") or []
        if isinstance(tail, str):
            chunks.append(tail)
        else:
            chunks.extend(str(item) for item in tail if item)
    elif payload:
        chunks.append(str(payload))
    return "\n".join(chunks)


def is_subocr_backend_arg_unsupported(payload):
    text = collect_subocr_payload_text(payload).casefold()
    if "--backend" not in text:
        return False
    markers = (
        "unrecognized arguments",
        "unrecognized argument",
        "unrecognized option",
        "unknown option",
        "no such option",
        "invalid option",
    )
    return any(marker in text for marker in markers)

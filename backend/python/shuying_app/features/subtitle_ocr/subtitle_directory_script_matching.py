"""Match Chinese script forms while retaining the exact subtitle evidence.

The PC client runs on Windows. Use its NLS conversion, in both directions,
so a many-to-one simplified mapping (發/髮) alone cannot authorize a name.
No OCR spelling, phrase, or character identity is inferred here.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from functools import lru_cache


@lru_cache(maxsize=1)
def _lcmap_string_ex():
    library = ctypes.WinDLL("kernel32", use_last_error=True)
    convert = library.LCMapStringEx
    convert.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.LPCWSTR, ctypes.c_int,
        wintypes.LPWSTR, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
        wintypes.LPARAM,
    ]
    convert.restype = ctypes.c_int
    return convert


def chinese_script_forms(text: str) -> tuple[str, str]:
    if not text:
        return "", ""
    convert = _lcmap_string_ex()
    # NLS lengths are UTF-16 code units, not Python Unicode character counts.
    source_length = len(text.encode("utf-16-le")) // 2
    forms = []
    for flag in (0x02000000, 0x04000000):  # simplified / traditional Chinese
        size = convert("zh-CN", flag, text, source_length, None, 0, None, None, 0)
        if not size:
            raise ctypes.WinError(ctypes.get_last_error())
        output = ctypes.create_unicode_buffer(size + 1)
        written = convert("zh-CN", flag, text, source_length, output, size, None, None, 0)
        if not written:
            raise ctypes.WinError(ctypes.get_last_error())
        form = output[:written]
        if len(form) != len(text):
            raise RuntimeError("人物称呼简繁转换改变字符长度，无法核对原文位置")
        forms.append(form)
    return forms[0], forms[1]


class SubtitleDirectorySourceLiterals:
    """Resolve only a unique, continuous spelling in the current source lines."""

    def __init__(self, source_lines):
        self.lines = tuple(dict.fromkeys(source_lines))
        self.forms = tuple(chinese_script_forms(line) for line in self.lines)

    def resolve(self, value: str) -> str | None:
        if not value:
            return None
        if any(value in line for line in self.lines):
            return value
        simplified, traditional = chinese_script_forms(value)
        matches = set()
        for line, (simple_line, traditional_line) in zip(self.lines, self.forms):
            position = simple_line.find(simplified)
            while position >= 0:
                end = position + len(value)
                if traditional_line[position:end] == traditional:
                    matches.add(line[position:end])
                position = simple_line.find(simplified, position + 1)
        if len(matches) > 1:
            raise RuntimeError("人物称呼简繁对应多个原文写法，无法唯一确认")
        return next(iter(matches)) if matches else None

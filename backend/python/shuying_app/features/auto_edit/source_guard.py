"""Keep input files read-only for the lifetime of one Windows editing worker."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from contextlib import ExitStack, contextmanager
import hashlib
from pathlib import Path

from .contract import EditError, filesystem_path, local_file


_locked_digests = {}


def locked_digest(path: Path):
    return _locked_digests.get(path.resolve())


@contextmanager
def protect_source_files(paths):
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    create = api.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = api.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    registered = []
    with ExitStack() as owners:
        try:
            for source in dict.fromkeys(local_file(str(path), "原片") for path in paths):
                if source in _locked_digests:
                    raise EditError("原片已经由当前任务保护，不能重复接管。")
                # FILE_SHARE_READ permits FFmpeg readers but denies write/delete,
                # including existing incompatible writers and path replacement.
                handle = create(str(filesystem_path(source)), 0x80000000, 1, None, 3, 0x80, None)
                if handle == wintypes.HANDLE(-1).value:
                    raise EditError(f"无法保护原片：{source.name}。请关闭正在修改素材的程序。") from ctypes.WinError(ctypes.get_last_error())
                # Keep a kernel handle, not one scarce CRT descriptor per
                # protected frame. The transient reader closes after hashing;
                # the original handle continues denying writes and deletion.
                owners.callback(close, handle)
                with filesystem_path(source).open('rb') as stream:
                    _locked_digests[source] = hashlib.file_digest(stream, "sha256").hexdigest()
                registered.append(source)
            yield
        finally:
            for source in registered:
                _locked_digests.pop(source, None)

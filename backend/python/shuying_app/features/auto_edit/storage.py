"""Atomic records exclusively inside the editing component's data directory."""
import json
import hashlib
import os
import uuid
from pathlib import Path

from .contract import EditError, filesystem_path

TERMINAL_RECORD_BYTES = 64 * 1024


def _replace_record(source: Path, destination: Path):
    source, destination = filesystem_path(source), filesystem_path(destination)
    if os.name != 'nt':
        os.replace(source, destination)
        return
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL('kernel32', use_last_error=True)
    create = api.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    rename = api.SetFileInformationByHandle
    rename.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    rename.restype = wintypes.BOOL
    close = api.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL

    class RenameInfo(ctypes.Structure):
        _fields_ = [('flags', wintypes.DWORD), ('root', wintypes.HANDLE),
                    ('length', wintypes.DWORD), ('name', wintypes.WCHAR * 1)]

    name = str(filesystem_path(destination.resolve())).encode('utf-16-le')
    buffer = ctypes.create_string_buffer(max(ctypes.sizeof(RenameInfo), RenameInfo.name.offset + len(name) + 2))
    info = RenameInfo.from_buffer(buffer)
    info.flags = 1 | 2  # FILE_RENAME_REPLACE_IF_EXISTS | FILE_RENAME_POSIX_SEMANTICS
    info.length = len(name)
    ctypes.memmove(ctypes.addressof(buffer) + RenameInfo.name.offset, name, len(name))
    # ReplaceFileW exposes a missing/exclusively-open destination during its
    # multi-step replacement. One native rename keeps the name continuously
    # readable and existing shared readers on their complete old snapshots.
    handle = create(str(source), 0x10000, 1 | 2 | 4, None, 3, 0x80, None)  # DELETE access
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not rename(handle, 22, buffer, len(buffer)):  # FileRenameInfoEx
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        close(handle)


def reserve_terminal_record(path: Path):
    """Allocate the terminal record before launching any media work."""
    with filesystem_path(path).open("xb") as stream:
        stream.write(b"{}" + b" " * (TERMINAL_RECORD_BYTES - 2))
        stream.flush()
        os.fsync(stream.fileno())


def write_terminal_record(path: Path, state):
    if state.get("status") not in ("done", "failed", "cancelled", "interrupted"):
        raise ValueError("Only a real terminal state can be committed.")
    record = {key: value for key, value in state.items() if key != "analysisReceipt"}
    raw = json.dumps(record, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(raw) > TERMINAL_RECORD_BYTES:
        raise ValueError("Terminal record exceeds its reserved space.")
    # Do not truncate or allocate another file on a volume that may now be full.
    with filesystem_path(path).open("r+b") as stream:
        stream.write(raw + b" " * (TERMINAL_RECORD_BYTES - len(raw)))
        stream.flush()
        os.fsync(stream.fileno())
    _replace_record(path, path.with_name("state.json"))


def write_json(path: Path, value):
    temporary = path.with_name(uuid.uuid4().hex + ".tmp")
    try:
        with filesystem_path(temporary).open("w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        _replace_record(temporary, path)
    finally:
        filesystem_path(temporary).unlink(missing_ok=True)


def read_json(path: Path):
    path = filesystem_path(path)
    if os.name != 'nt':
        return json.loads(path.read_text(encoding="utf-8-sig"))
    import ctypes
    from ctypes import wintypes
    import msvcrt

    api = ctypes.WinDLL('kernel32', use_last_error=True)
    create = api.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = api.CloseHandle
    close.argtypes, close.restype = [wintypes.HANDLE], wintypes.BOOL
    # Atomic record writers rename the completed file into place. A reader
    # must share delete/rename access while retaining its own old snapshot.
    # This does not change the separate, exclusive source-media protection.
    handle = create(str(path), 0x80000000, 1 | 2 | 4, None, 3, 0x80, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    try:
        with os.fdopen(descriptor, 'r', encoding='utf-8-sig', closefd=False) as stream:
            return json.load(stream)
    finally:
        os.close(descriptor)


def checkpoint_digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def read_checkpoint(path: Path, identity):
    """Missing means unfinished; an existing inconsistent record is a failure."""
    if not filesystem_path(path).is_file():
        return None
    try:
        record = read_json(path)
        if (not isinstance(record, dict) or record.get("version") != 1
                or record.get("identity") != checkpoint_digest(identity)
                or record.get("digest") != checkpoint_digest(record.get("data"))):
            raise ValueError("checkpoint identity or content differs")
        return record["data"]
    except (OSError, ValueError, KeyError, TypeError):
        raise EditError("已保存的剪辑处理记录与当前材料不一致或已损坏，请新建任务；原记录已保留。") from None


def write_checkpoint(path: Path, identity, data):
    write_json(path, {"version": 1, "identity": checkpoint_digest(identity),
                      "digest": checkpoint_digest(data), "data": data})

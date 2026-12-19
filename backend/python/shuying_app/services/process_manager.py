# -*- coding: utf-8 -*-
"""Child-process registration and termination helpers."""

from __future__ import annotations

import os
import subprocess

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _KERNEL32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _KERNEL32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _KERNEL32.OpenProcess.restype = wintypes.HANDLE
    _KERNEL32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _KERNEL32.SetPriorityClass.restype = wintypes.BOOL
    _KERNEL32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    _KERNEL32.SetProcessAffinityMask.restype = wintypes.BOOL
    _KERNEL32.CloseHandle.argtypes = [wintypes.HANDLE]
    _KERNEL32.CloseHandle.restype = wintypes.BOOL
    _KERNEL32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    _KERNEL32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE


def _env_flag_enabled(name, default=False):
    value = os.environ.get(name, "").strip().lower()
    if not value:
        return bool(default)
    return value in {"1", "true", "yes", "on"}


def get_background_process_creationflags(base_flags=0):
    flags = int(base_flags or 0)
    if os.name == "nt" and hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags |= subprocess.CREATE_NO_WINDOW
    if (
        os.name == "nt"
        and hasattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS")
        and not _env_flag_enabled("SHUYING_DISABLE_BACKGROUND_PRIORITY")
    ):
        flags |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
    return flags


def get_background_process_affinity_mask(default=0):
    if os.name != "nt" or _env_flag_enabled("SHUYING_DISABLE_BACKGROUND_AFFINITY"):
        return 0
    raw = os.environ.get("SHUYING_BACKGROUND_PROCESS_AFFINITY", "").strip()
    if raw:
        try:
            value = int(raw, 0)
        except ValueError:
            value = 0
    else:
        value = int(default or 0)
    return max(0, value)


def _set_windows_process_background_limits(pid, affinity_mask=None):
    if os.name != "nt" or not pid or int(pid) == os.getpid():
        return False
    process_id = int(pid)
    PROCESS_SET_INFORMATION = 0x0200
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
    handle = _KERNEL32.OpenProcess(
        PROCESS_SET_INFORMATION | PROCESS_QUERY_LIMITED_INFORMATION,
        False,
        process_id,
    )
    if not handle:
        return False
    try:
        changed = bool(_KERNEL32.SetPriorityClass(handle, BELOW_NORMAL_PRIORITY_CLASS))
        mask = get_background_process_affinity_mask() if affinity_mask is None else int(affinity_mask or 0)
        if mask > 0:
            changed = bool(_KERNEL32.SetProcessAffinityMask(handle, ctypes.c_size_t(mask))) or changed
        return changed
    finally:
        _KERNEL32.CloseHandle(handle)


def _windows_process_parent_map():
    if os.name != "nt":
        return {}

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
    snapshot = _KERNEL32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return {}
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    parents = {}
    try:
        if not _KERNEL32.Process32FirstW(snapshot, ctypes.byref(entry)):
            return {}
        while True:
            parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
            if not _KERNEL32.Process32NextW(snapshot, ctypes.byref(entry)):
                break
    finally:
        _KERNEL32.CloseHandle(snapshot)
    return parents


def iter_process_tree_pids(root_pid):
    try:
        root_pid = int(root_pid or 0)
    except (TypeError, ValueError):
        return []
    if root_pid <= 0:
        return []
    if os.name != "nt":
        return [root_pid]
    parents = _windows_process_parent_map()
    children = {}
    for pid, parent in parents.items():
        children.setdefault(parent, []).append(pid)
    result = []
    stack = [root_pid]
    seen = set()
    while stack:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        result.append(pid)
        stack.extend(children.get(pid, ()))
    return result


def apply_background_limits_to_process_tree(process_or_pid, affinity_mask=None):
    pid = process_pid(process_or_pid) if not isinstance(process_or_pid, int) else process_or_pid
    if not pid:
        return 0
    changed = 0
    for tree_pid in iter_process_tree_pids(pid):
        try:
            if _set_windows_process_background_limits(tree_pid, affinity_mask=affinity_mask):
                changed += 1
        except Exception:
            continue
    return changed


def get_interactive_thread_budget(default=4, upper_bound=8):
    env_value = os.environ.get("SHUYING_LOCAL_WORKER_THREADS", "").strip()
    if env_value:
        try:
            value = int(env_value)
            if value > 0:
                return max(1, min(value, int(upper_bound or 8)))
        except ValueError:
            pass
    cpu_count = os.cpu_count() or 4
    reserve = 2 if cpu_count >= 8 else 1 if cpu_count >= 4 else 0
    return max(1, min(int(default or 4), int(upper_bound or 8), max(cpu_count - reserve, 1)))


def build_background_process_env(base_env=None, thread_budget=None):
    env = dict(base_env or os.environ)
    budget = str(get_interactive_thread_budget(default=thread_budget or 4, upper_bound=8))
    respect_existing = _env_flag_enabled("SHUYING_RESPECT_THREAD_ENV")
    for name in (
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "VECLIB_MAXIMUM_THREADS",
        "BLIS_NUM_THREADS",
    ):
        if respect_existing:
            env.setdefault(name, budget)
        else:
            env[name] = budget
    if respect_existing:
        env.setdefault("OMP_WAIT_POLICY", "PASSIVE")
        env.setdefault("KMP_BLOCKTIME", "0")
    else:
        env["OMP_WAIT_POLICY"] = "PASSIVE"
        env["KMP_BLOCKTIME"] = "0"
    return env


KNOWN_PROCESS_ATTRS = (
    "subtitle_ocr_process",
    "subtitle_aux_process",
    "dialogue_ocr_process",
    "dialogue_aux_process",
    "video_player_process",
    "video_audio_process",
)


def process_pid(process):
    if not process or not getattr(process, "pid", None):
        return None
    try:
        pid = int(process.pid)
    except (TypeError, ValueError):
        return None
    return pid if pid > 0 else None


def register_child_process(state, process, label="", apply_limits=True):
    pid = process_pid(process)
    if not pid or pid == os.getpid():
        return process
    if apply_limits:
        try:
            apply_background_limits_to_process_tree(pid)
        except Exception:
            pass
    lock = getattr(state, "managed_child_process_lock", None)
    if lock is None:
        return process
    with lock:
        state.managed_child_processes[pid] = (process, str(label or "子进程"))
    return process


def unregister_child_process(state, process):
    pid = process_pid(process)
    if not pid:
        return
    lock = getattr(state, "managed_child_process_lock", None)
    if lock is None:
        return
    with lock:
        state.managed_child_processes.pop(pid, None)


def terminate_process_tree(state, process, timeout=1.5):
    pid = process_pid(process)
    if not pid or pid == os.getpid():
        return
    try:
        if process.poll() is None:
            if os.name == "nt":
                creationflags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
                try:
                    subprocess.run(
                        ["taskkill", "/PID", str(pid), "/T", "/F"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=creationflags,
                        timeout=3,
                    )
                except Exception:
                    pass
            else:
                try:
                    process.terminate()
                except OSError:
                    pass
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except OSError:
                    pass
            except OSError:
                pass
    finally:
        unregister_child_process(state, process)


def iter_known_child_processes(state):
    for attr in KNOWN_PROCESS_ATTRS:
        yield getattr(state, attr, None)
    lock = getattr(state, "managed_child_process_lock", None)
    if lock is not None:
        with lock:
            managed = [process for process, _label in state.managed_child_processes.values()]
        yield from managed


def terminate_all_child_processes(state, timeout=1.0):
    seen = set()
    for process in iter_known_child_processes(state):
        pid = process_pid(process)
        if not pid or pid in seen:
            continue
        seen.add(pid)
        terminate_process_tree(state, process, timeout=timeout)
    for attr in KNOWN_PROCESS_ATTRS:
        setattr(state, attr, None)

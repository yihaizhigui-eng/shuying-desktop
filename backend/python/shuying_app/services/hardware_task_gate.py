# -*- coding: utf-8 -*-
"""Cross-process admission control for hardware-heavy media tasks."""

from __future__ import annotations

import os
import threading
from typing import Any, Callable


# Standalone subtitle OCR and the local-evidence phase of full recognition both
# load heavyweight native DirectML/CUDA pipelines.  They share one
# cross-process lane; full recognition acquires it at that phase rather than at
# the whole-task boundary so its API-only phases cannot freeze other components.
HARDWARE_TASK_MUTEX_NAME = r"Local\ShuYingAI.VideoEvidence.HeavyPipeline.v3"
VIDEO_RECOGNITION_MUTEX_NAME = HARDWARE_TASK_MUTEX_NAME
HARDWARE_TASK_MUTEX_ENV = "SHUYING_HARDWARE_TASK_MUTEX_NAME"


class HardwareTaskGateCancelled(RuntimeError):
    pass


def task_hardware_gate_name(task: dict[str, Any], runner_name: str = "") -> str:
    task = task if isinstance(task, dict) else {}
    payload = task.get("input") if isinstance(task.get("input"), dict) else {}
    feature = str(task.get("feature") or payload.get("feature") or "").strip().casefold()
    kind = str(task.get("kind") or payload.get("kind") or "").strip().casefold()
    runner_name = str(runner_name or "").strip()

    recognition = (
        runner_name == "run_video_recognition_task"
        or feature in {"recognition", "video_recognition", "video_copywriting"}
        or kind in {"recognition", "video_recognition", "video_copywriting", "recognition_chat"}
    )
    if recognition:
        # Full recognition owns the same lane only while preparing local scene,
        # OCR and ASR evidence.  Applying the mutex here would also serialize
        # route preflight and remote model work, turning one resource lock into
        # a product-wide task lock.  See full_recognition.py.
        return ""

    standalone_ocr = (
        runner_name == "run_subtitle_ocr_task"
        or feature in {"subtitle", "subtitle_ocr", "ocr"}
        or "subtitle" in kind
        or "ocr" in kind
    )
    return hardware_task_mutex_name() if standalone_ocr else ""


def hardware_task_mutex_name() -> str:
    override = str(os.environ.get(HARDWARE_TASK_MUTEX_ENV) or "").strip()
    return override or HARDWARE_TASK_MUTEX_NAME


def task_requires_hardware_gate(task: dict[str, Any], runner_name: str = "") -> bool:
    return bool(task_hardware_gate_name(task, runner_name))


_fallback_locks_guard = threading.Lock()
_fallback_locks: dict[str, threading.Lock] = {}


def _fallback_lock(name: str) -> threading.Lock:
    with _fallback_locks_guard:
        return _fallback_locks.setdefault(name, threading.Lock())


class HardwareTaskGate:
    def __init__(
        self,
        *,
        name: str = HARDWARE_TASK_MUTEX_NAME,
        cancel_requested: Callable[[], bool] | None = None,
        on_wait: Callable[[], None] | None = None,
        poll_seconds: float = 0.25,
    ) -> None:
        self.name = str(name or HARDWARE_TASK_MUTEX_NAME)
        self.cancel_requested = cancel_requested
        self.on_wait = on_wait
        self.poll_seconds = max(0.05, min(float(poll_seconds or 0.25), 2.0))
        self._handle = None
        self._lock = None
        self._acquired = False

    def _cancelled(self) -> bool:
        try:
            return bool(self.cancel_requested and self.cancel_requested())
        except Exception:
            return False

    def _notify_wait(self) -> None:
        try:
            if self.on_wait:
                self.on_wait()
        except Exception:
            pass

    def acquire(self) -> "HardwareTaskGate":
        if os.name != "nt":
            lock = _fallback_lock(self.name)
            self._lock = lock
            notified = False
            while not lock.acquire(timeout=self.poll_seconds):
                if self._cancelled():
                    raise HardwareTaskGateCancelled("hardware task cancelled while waiting")
                if not notified:
                    notified = True
                    self._notify_wait()
            self._acquired = True
            return self

        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.ReleaseMutex.argtypes = [wintypes.HANDLE]
        kernel32.ReleaseMutex.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.CreateMutexW(None, False, self.name)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle = (kernel32, handle)
        notified = False
        timeout_ms = max(1, int(self.poll_seconds * 1000))
        wait_object_0 = 0x00000000
        wait_abandoned = 0x00000080
        wait_timeout = 0x00000102
        while True:
            if self._cancelled():
                self.close()
                raise HardwareTaskGateCancelled("hardware task cancelled while waiting")
            result = int(kernel32.WaitForSingleObject(handle, timeout_ms))
            if result in {wait_object_0, wait_abandoned}:
                self._acquired = True
                return self
            if result != wait_timeout:
                error = ctypes.get_last_error()
                self.close()
                raise ctypes.WinError(error)
            if not notified:
                notified = True
                self._notify_wait()

    def close(self) -> None:
        acquired = self._acquired
        self._acquired = False
        if self._lock is not None:
            lock, self._lock = self._lock, None
            if acquired:
                lock.release()
        if self._handle is not None:
            kernel32, handle = self._handle
            self._handle = None
            if acquired:
                kernel32.ReleaseMutex(handle)
            kernel32.CloseHandle(handle)

    def __enter__(self) -> "HardwareTaskGate":
        return self.acquire()

    def __exit__(self, _exc_type, _exc_value, _traceback) -> bool:
        self.close()
        return False

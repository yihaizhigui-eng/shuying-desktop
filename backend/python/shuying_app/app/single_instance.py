# -*- coding: utf-8 -*-
"""Windows single-instance guard for the desktop application."""

from __future__ import annotations

import ctypes
import os
from ctypes import wintypes


ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
MUTEX_NAME = r"Local\ShuYingAI.Creation.SingleInstance.v1"
SYNCHRONIZE = 0x00100000
SW_RESTORE = 9
SW_SHOW = 5
MB_OK = 0x00000000
MB_ICONINFORMATION = 0x00000040
STARTUP_WINDOW_SUFFIXES = (
    " - 启动失败",
    " - 启动超时",
)


def _windows_dll(name):
    return ctypes.WinDLL(name, use_last_error=True)


def _matches_window_title(candidate, app_title):
    title = str(candidate or "").strip()
    expected = str(app_title or "").strip()
    if not expected:
        return False
    if title == expected:
        return True
    return any(title.startswith(f"{expected}{suffix}") for suffix in STARTUP_WINDOW_SUFFIXES)


def activate_existing_window(app_title):
    """Restore and focus the existing main window when Windows permits it."""
    if os.name != "nt":
        return False

    user32 = _windows_dll("user32")
    enum_callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HWND,
        wintypes.LPARAM,
    )
    found = {"hwnd": None}

    user32.EnumWindows.argtypes = [enum_callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [
        wintypes.HWND,
        wintypes.LPWSTR,
        ctypes.c_int,
    ]
    user32.GetWindowTextW.restype = ctypes.c_int

    @enum_callback_type
    def visit_window(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = int(user32.GetWindowTextLengthW(hwnd) or 0)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, len(buffer))
        if _matches_window_title(buffer.value, app_title):
            found["hwnd"] = hwnd
            return False
        return True

    user32.EnumWindows(visit_window, 0)
    hwnd = found["hwnd"]
    if not hwnd:
        return False

    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL

    user32.ShowWindow(hwnd, SW_RESTORE if user32.IsIconic(hwnd) else SW_SHOW)
    user32.BringWindowToTop(hwnd)
    user32.SetForegroundWindow(hwnd)
    return True


def show_duplicate_notice(app_title):
    """Tell the user why a second launch closed when no window was focusable."""
    if os.name != "nt":
        return
    user32 = _windows_dll("user32")
    user32.MessageBoxW.argtypes = [
        wintypes.HWND,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.UINT,
    ]
    user32.MessageBoxW.restype = ctypes.c_int
    user32.MessageBoxW(
        None,
        f"{app_title}已经在运行，无需重复打开。",
        app_title,
        MB_OK | MB_ICONINFORMATION,
    )


class SingleInstanceGuard:
    """Hold a Windows named mutex for the lifetime of the main UI process."""

    def __init__(
        self,
        app_title,
        *,
        mutex_name=MUTEX_NAME,
        notify_on_duplicate=True,
        activate_on_duplicate=True,
    ):
        self.app_title = str(app_title or "述影AI创作")
        self.mutex_name = str(mutex_name or MUTEX_NAME)
        self.notify_on_duplicate = bool(notify_on_duplicate)
        self.activate_on_duplicate = bool(activate_on_duplicate)
        self._handle = None

    def acquire(self):
        if os.name != "nt":
            return True

        kernel32 = _windows_dll("kernel32")
        kernel32.CreateMutexW.argtypes = [
            ctypes.c_void_p,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.OpenMutexW.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.LPCWSTR,
        ]
        kernel32.OpenMutexW.restype = wintypes.HANDLE
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        ctypes.set_last_error(0)
        handle = kernel32.CreateMutexW(None, False, self.mutex_name)
        error = ctypes.get_last_error()
        if not handle:
            if error == ERROR_ACCESS_DENIED:
                existing = kernel32.OpenMutexW(
                    SYNCHRONIZE,
                    False,
                    self.mutex_name,
                )
                if existing:
                    kernel32.CloseHandle(existing)
                self._handle_duplicate()
                return False
            raise ctypes.WinError(error)

        if error == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            self._handle_duplicate()
            return False

        self._handle = handle
        return True

    def _handle_duplicate(self):
        activated = activate_existing_window(self.app_title) if self.activate_on_duplicate else False
        if not activated and self.notify_on_duplicate:
            show_duplicate_notice(self.app_title)

    def close(self):
        handle = self._handle
        self._handle = None
        if os.name != "nt" or not handle:
            return
        kernel32 = _windows_dll("kernel32")
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        kernel32.CloseHandle(handle)

    def __enter__(self):
        if not self.acquire():
            return None
        return self

    def __exit__(self, _exc_type, _exc_value, _traceback):
        self.close()
        return False

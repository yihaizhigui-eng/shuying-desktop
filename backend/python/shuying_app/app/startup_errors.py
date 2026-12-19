# -*- coding: utf-8 -*-
"""Last-resort error reporting for the frozen desktop application.

This module intentionally uses only the Python standard library.  It must stay
importable when optional UI, AI, ASR, TTS, or native dependencies are broken.
"""

from __future__ import annotations

import atexit
import faulthandler
import hashlib
import os
import platform
import re
import sys
import tempfile
import threading
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable


APP_TITLE = "述影AI创作"
ERROR_LOG_DIR_ENV = "SHUYING_STARTUP_LOG_DIR"
DISABLE_DIALOG_ENV = "SHUYING_DISABLE_ERROR_DIALOG"
STARTUP_READY_FILE_ENV = "SHUYING_STARTUP_READY_FILE"
STARTUP_DIALOG_FILE_ENV = "SHUYING_STARTUP_DIALOG_FILE"
MAX_DIALOG_ERROR_LENGTH = 1800
MB_OK = 0x00000000
MB_ICONERROR = 0x00000010
MB_SETFOREGROUND = 0x00010000
MB_TOPMOST = 0x00040000

_dialog_lock = threading.RLock()
_reported_dialog_signatures: set[str] = set()
_handlers_lock = threading.RLock()
_handlers_installed = False
_original_sys_excepthook = sys.excepthook
_original_threading_excepthook = getattr(threading, "excepthook", None)
_original_unraisablehook = getattr(sys, "unraisablehook", None)
_fatal_log_lock = threading.RLock()
_fatal_log_handle = None
_fatal_log_path: Path | None = None
_fatal_log_initial_size = 0
_fatal_atexit_registered = False
_startup_ready_event = threading.Event()
_startup_trace_lock = threading.RLock()
_watchdog_lock = threading.RLock()
_watchdog_started = False
_watchdog_thread: threading.Thread | None = None


class StartupTimeoutError(TimeoutError):
    """Raised by the watchdog when the main window never becomes visible."""


@dataclass(frozen=True)
class ErrorDiagnosis:
    category: str
    reason: str
    actions: tuple[str, ...]


@dataclass(frozen=True)
class ErrorReport:
    error_id: str
    phase: str
    category: str
    summary: str
    log_path: str
    message: str
    dialog_shown: bool


_SECRET_PATTERNS = (
    (
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|password)"
            r"(\s*[:=]\s*)([^\s,;]+)"
        ),
        r"\1\2<redacted>",
    ),
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)([^\s,;]+)"),
        r"\1<redacted>",
    ),
    (
        re.compile(r"(?i)([?&](?:api[_-]?key|token|secret|password)=)([^&\s]+)"),
        r"\1<redacted>",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"), "sk-<redacted>"),
)


def redact_sensitive_text(value: object) -> str:
    """Return printable diagnostics without common credentials or tokens."""

    try:
        text = str(value or "")
    except Exception:
        text = repr(value)
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def _exception_summary(error: BaseException, exc_type=None) -> str:
    error_type = exc_type or type(error)
    type_name = getattr(error_type, "__name__", type(error).__name__)
    detail = redact_sensitive_text(error).strip() or repr(error)
    return f"{type_name}: {detail}"


def diagnose_error(error: BaseException) -> ErrorDiagnosis:
    """Map a low-level exception to a direct customer-facing diagnosis."""

    summary = _exception_summary(error)
    lowered = summary.casefold()
    winerror = getattr(error, "winerror", None)

    if isinstance(error, StartupTimeoutError):
        return ErrorDiagnosis(
            "启动超时，主窗口没有显示",
            summary,
            (
                "请先再等待片刻；如果窗口仍未出现，请结束述影进程后重试。",
                "把错误编号和日志发给客服，日志会标明卡住的启动阶段。",
            ),
        )

    if isinstance(error, ModuleNotFoundError):
        module_name = str(getattr(error, "name", "") or "").strip()
        reason = f"缺少 Python 运行模块：{module_name}" if module_name else summary
        return ErrorDiagnosis(
            "缺少运行依赖",
            reason,
            (
                "请重新解压并使用完整客户包，不要只复制 EXE。",
                "检查杀毒软件隔离记录，确认 _internal 文件夹没有被删除。",
            ),
        )

    dll_markers = (
        "dll load failed",
        "找不到指定的模块",
        "无法找到指定的模块",
        "the specified module could not be found",
        "不是有效的 win32 应用程序",
    )
    if winerror in {126, 127, 193, 1114} or (
        isinstance(error, ImportError) and any(marker in lowered for marker in dll_markers)
    ):
        return ErrorDiagnosis(
            "本地组件或 DLL 无法加载",
            summary,
            (
                "请确认完整包中的 _internal、vendor 和模型目录都在。",
                "检查杀毒软件是否隔离了 DLL、PYD 或 EXE 文件。",
                "不要从压缩包内部直接运行软件。",
            ),
        )

    memory_markers = (
        "memoryerror",
        "out of memory",
        "not enough memory",
        "页面文件太小",
        "虚拟内存不足",
        "内存不足",
        "winerror 1455",
    )
    if isinstance(error, MemoryError) or winerror == 1455 or any(
        marker in lowered for marker in memory_markers
    ):
        return ErrorDiagnosis(
            "内存或 Windows 虚拟内存不足",
            summary,
            (
                "关闭占用内存/显存的软件后重试。",
                "把 Windows 虚拟内存设置为系统管理，或增加页面文件空间。",
            ),
        )

    if isinstance(error, FileNotFoundError):
        missing = redact_sensitive_text(getattr(error, "filename", "") or "").strip()
        reason = f"程序需要的文件不存在：{missing}" if missing else summary
        return ErrorDiagnosis(
            "程序文件缺失",
            reason,
            (
                "重新解压完整客户包，保持原目录结构。",
                "检查杀毒软件是否删除了该文件。",
            ),
        )

    if isinstance(error, PermissionError):
        return ErrorDiagnosis(
            "文件访问被 Windows 拒绝",
            summary,
            (
                "把软件放到当前用户可写的本地目录后重试。",
                "不要放在只读目录、受保护系统目录或压缩包内运行。",
            ),
        )

    network_markers = (
        "certificate verify failed",
        "sslerror",
        "connectionerror",
        "连接失败",
        "连接超时",
        "timed out",
        "name or service not known",
    )
    if isinstance(error, (ConnectionError, TimeoutError)) or any(
        marker in lowered for marker in network_markers
    ):
        return ErrorDiagnosis(
            "网络或服务连接失败",
            summary,
            (
                "检查网络、系统时间、代理和防火墙设置。",
                "如果是证书错误，请把完整错误日志发给客服，不要关闭证书校验。",
            ),
        )

    if type(error).__name__ == "TclError" or "tkinter" in lowered or "tcl" in lowered:
        return ErrorDiagnosis(
            "界面组件启动失败",
            summary,
            (
                "重新解压完整客户包并重启 Windows。",
                "确认没有删除 _tcl_data、_tk_data 或 tkinter 相关文件。",
            ),
        )

    return ErrorDiagnosis(
        "程序初始化失败",
        summary,
        (
            "先重启软件；如果仍然出现，请保留本窗口和错误日志。",
            "不要反复安装未知补丁，把错误编号和日志发给客服。",
        ),
    )


def _candidate_log_dirs() -> list[Path]:
    candidates: list[Path] = []
    override = os.environ.get(ERROR_LOG_DIR_ENV, "").strip()
    if override:
        candidates.append(Path(override).expanduser())

    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "ShuYingAI" / "logs")

    try:
        candidates.append(Path.home() / "ShuYingAI" / "logs")
    except Exception:
        pass
    candidates.append(Path(tempfile.gettempdir()) / "ShuYingAI" / "logs")

    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate).casefold() if os.name == "nt" else str(candidate)
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique


def _safe_platform_text() -> str:
    try:
        return platform.platform()
    except Exception as error:
        return f"unavailable: {error}"


def _format_traceback(error: BaseException, exc_type=None, traceback_obj=None) -> str:
    actual_type = exc_type or type(error)
    actual_traceback = traceback_obj if traceback_obj is not None else error.__traceback__
    try:
        value = "".join(traceback.format_exception(actual_type, error, actual_traceback))
    except Exception:
        value = _exception_summary(error, actual_type)
    return redact_sensitive_text(value)


def _build_log_text(
    *,
    error_id: str,
    phase: str,
    diagnosis: ErrorDiagnosis,
    error: BaseException,
    exc_type=None,
    traceback_obj=None,
) -> str:
    try:
        executable = str(Path(sys.executable).resolve())
    except Exception:
        executable = str(sys.executable or "")
    try:
        cwd = str(Path.cwd())
    except Exception as cwd_error:
        cwd = f"unavailable: {cwd_error}"
    argv = redact_sensitive_text(repr(list(sys.argv or ())))
    return "\n".join(
        (
            f"error_id: {error_id}",
            f"time: {datetime.now().astimezone().isoformat()}",
            f"application: {APP_TITLE}",
            f"phase: {redact_sensitive_text(phase)}",
            f"category: {diagnosis.category}",
            f"reason: {redact_sensitive_text(diagnosis.reason)}",
            f"exception: {_exception_summary(error, exc_type)}",
            f"frozen: {bool(getattr(sys, 'frozen', False))}",
            f"executable: {redact_sensitive_text(executable)}",
            f"cwd: {redact_sensitive_text(cwd)}",
            f"argv: {argv}",
            f"python: {redact_sensitive_text(sys.version)}",
            f"platform: {redact_sensitive_text(_safe_platform_text())}",
            "",
            "traceback:",
            _format_traceback(error, exc_type, traceback_obj),
        )
    )


def _write_error_log(error_id: str, contents: str) -> Path | None:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_name = f"startup_error_{timestamp}_{error_id.rsplit('-', 1)[-1]}.log"
    for directory in _candidate_log_dirs():
        try:
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / file_name
            path.write_text(contents, encoding="utf-8", errors="replace")
            return path
        except Exception:
            continue
    return None


def _write_startup_signal(environment_name: str, contents: str) -> Path | None:
    """Atomically acknowledge startup state to the outer launcher when requested."""

    raw_path = os.environ.get(environment_name, "").strip()
    if not raw_path:
        return None
    path = Path(raw_path).expanduser()
    partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(contents, encoding="utf-8", errors="replace")
        os.replace(partial, path)
        return path
    except Exception:
        try:
            partial.unlink(missing_ok=True)
        except Exception:
            pass
        return None


def _remove_startup_signal(path: Path | None) -> None:
    """Remove a signal that was published before a UI hand-off failed."""

    if path is None:
        return
    try:
        path.unlink(missing_ok=True)
    except Exception:
        pass


def write_startup_trace(message: object) -> None:
    """Append a lightweight diagnostic breadcrumb when startup logging is enabled."""

    raw_dir = os.environ.get(ERROR_LOG_DIR_ENV, "").strip()
    if not raw_dir:
        return
    try:
        directory = Path(raw_dir).expanduser()
        directory.mkdir(parents=True, exist_ok=True)
        line = (
            f"{datetime.now().astimezone().isoformat(timespec='milliseconds')} "
            f"pid={os.getpid()} {redact_sensitive_text(message)}\n"
        )
        with _startup_trace_lock:
            with (directory / "startup_trace.log").open("a", encoding="utf-8", errors="replace") as handle:
                handle.write(line)
    except Exception:
        pass


def _mark_dialog_shown(error_id: str, log_path: Path | None) -> Path | None:
    return _write_startup_signal(
        STARTUP_DIALOG_FILE_ENV,
        "\n".join(
            (
                f"error_id: {error_id}",
                f"time: {datetime.now().astimezone().isoformat()}",
                f"pid: {os.getpid()}",
                f"log_path: {redact_sensitive_text(log_path or '')}",
            )
        ),
    )


def enable_fatal_error_logging() -> Path | None:
    """Persist Python/native fatal traces that cannot reach normal hooks."""

    global _fatal_atexit_registered
    global _fatal_log_handle, _fatal_log_initial_size, _fatal_log_path
    with _fatal_log_lock:
        if _fatal_log_handle is not None:
            return _fatal_log_path
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for directory in _candidate_log_dirs():
            handle = None
            try:
                directory.mkdir(parents=True, exist_ok=True)
                path = directory / f"native_crash_{timestamp}_{os.getpid()}.log"
                handle = path.open("a", encoding="utf-8", errors="replace", buffering=1)
                handle.write(
                    f"application: {APP_TITLE}\n"
                    f"started_at: {datetime.now().astimezone().isoformat()}\n"
                    f"pid: {os.getpid()}\n\n"
                )
                handle.flush()
                initial_size = path.stat().st_size
                faulthandler.enable(file=handle, all_threads=True)
                _fatal_log_handle = handle
                _fatal_log_path = path
                _fatal_log_initial_size = initial_size
                if not _fatal_atexit_registered:
                    atexit.register(_cleanup_fatal_error_log_at_exit)
                    _fatal_atexit_registered = True
                return path
            except Exception:
                try:
                    if handle is not None:
                        handle.close()
                except Exception:
                    pass
                continue
    return None


def _close_fatal_error_logging(*, remove_if_empty: bool) -> bool:
    """Close our faulthandler target and optionally remove its untouched file."""

    global _fatal_log_handle, _fatal_log_initial_size, _fatal_log_path
    with _fatal_log_lock:
        handle = _fatal_log_handle
        path = _fatal_log_path
        initial_size = _fatal_log_initial_size
        _fatal_log_handle = None
        _fatal_log_path = None
        _fatal_log_initial_size = 0

        if handle is None:
            return False
        try:
            if faulthandler.is_enabled():
                faulthandler.disable()
        except Exception:
            pass
        try:
            handle.flush()
        except Exception:
            pass
        try:
            handle.close()
        except Exception:
            pass

        if remove_if_empty and path is not None:
            try:
                if path.is_file() and path.stat().st_size <= initial_size:
                    path.unlink()
            except Exception:
                pass
        return True


def _cleanup_fatal_error_log_at_exit() -> None:
    """Remove the untouched startup crash file after a clean interpreter exit."""

    _close_fatal_error_logging(remove_if_empty=True)


def mark_startup_ready() -> None:
    """Mark the UI visible and remove the normal-startup native crash file."""

    _startup_ready_event.set()
    _write_startup_signal(
        STARTUP_READY_FILE_ENV,
        "\n".join(
            (
                f"application: {APP_TITLE}",
                f"ready_at: {datetime.now().astimezone().isoformat()}",
                f"pid: {os.getpid()}",
            )
        ),
    )
    _close_fatal_error_logging(remove_if_empty=True)


def start_startup_watchdog(
    timeout_seconds: float | None = None,
    *,
    exit_process: Callable[[int], None] | None = None,
) -> bool:
    """Warn when the process exists but the hidden startup window never appears."""

    global _watchdog_started, _watchdog_thread
    disabled = os.environ.get("SHUYING_DISABLE_STARTUP_WATCHDOG", "").strip().casefold()
    if disabled in {"1", "true", "yes", "on"}:
        return False
    if timeout_seconds is None:
        raw_timeout = os.environ.get("SHUYING_STARTUP_TIMEOUT_SECONDS", "").strip()
        try:
            timeout_seconds = float(raw_timeout) if raw_timeout else 180.0
        except ValueError:
            timeout_seconds = 180.0
        timeout_seconds = max(float(timeout_seconds), 1.0)
    else:
        # Explicit values are allowed below one second so this path can be
        # exercised deterministically in unit tests without slowing the suite.
        timeout_seconds = max(float(timeout_seconds), 0.01)
    terminate = exit_process or os._exit

    with _watchdog_lock:
        if _watchdog_started or _startup_ready_event.is_set():
            return False
        _watchdog_started = True

    def watch_for_visible_window():
        if _startup_ready_event.wait(timeout_seconds):
            return
        report_startup_failure(
            StartupTimeoutError(
                f"启动已经超过 {int(timeout_seconds)} 秒，但述影主窗口仍未显示。"
            ),
            phase="等待主窗口显示",
        )
        _close_fatal_error_logging(remove_if_empty=False)
        terminate(1)

    thread = threading.Thread(
        target=watch_for_visible_window,
        name="shuying-startup-watchdog",
        daemon=True,
    )
    _watchdog_thread = thread
    thread.start()
    return True


def _dialog_signature(phase: str, summary: str) -> str:
    payload = f"{phase}\0{summary}".encode("utf-8", errors="replace")
    return hashlib.sha256(payload).hexdigest()


def _reserve_dialog(signature: str) -> bool:
    with _dialog_lock:
        if signature in _reported_dialog_signatures:
            return False
        if len(_reported_dialog_signatures) >= 128:
            _reported_dialog_signatures.clear()
        _reported_dialog_signatures.add(signature)
        return True


def _show_windows_message_box(title: str, message: str) -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.MessageBoxW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.UINT,
        ]
        user32.MessageBoxW.restype = ctypes.c_int
        result = user32.MessageBoxW(
            None,
            str(message),
            str(title),
            MB_OK | MB_ICONERROR | MB_SETFOREGROUND | MB_TOPMOST,
        )
        return bool(result)
    except Exception:
        return False


def _show_tk_message_box(title: str, message: str) -> bool:
    root = None
    try:
        import tkinter as tk
        from tkinter import messagebox

        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        messagebox.showerror(str(title), str(message), parent=root)
        return True
    except Exception:
        return False
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:
                pass


def _write_stderr(message: str) -> None:
    text = redact_sensitive_text(message)
    for stream in (getattr(sys, "stderr", None), getattr(sys, "__stderr__", None)):
        if stream is None:
            continue
        try:
            stream.write(text + ("" if text.endswith("\n") else "\n"))
            stream.flush()
            return
        except Exception:
            continue
    try:
        os.write(2, (text + "\n").encode("utf-8", errors="replace"))
    except Exception:
        pass


def show_error_dialog(title: str, message: str) -> bool:
    """Show a native dialog first, then Tk, then a stderr fallback."""

    if os.environ.get(DISABLE_DIALOG_ENV, "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        _write_stderr(message)
        return False
    if _show_windows_message_box(title, message):
        return True
    if _show_tk_message_box(title, message):
        return True
    _write_stderr(message)
    return False


def _build_user_message(
    *,
    error_id: str,
    phase: str,
    diagnosis: ErrorDiagnosis,
    summary: str,
    log_path: Path | None,
) -> str:
    exact_error = redact_sensitive_text(summary).strip()
    if len(exact_error) > MAX_DIALOG_ERROR_LENGTH:
        exact_error = exact_error[:MAX_DIALOG_ERROR_LENGTH].rstrip() + "…"
    actions = "\n".join(
        f"{index}. {action}" for index, action in enumerate(diagnosis.actions, 1)
    )
    log_text = str(log_path) if log_path is not None else "日志写入失败，请截图保存本窗口。"
    return (
        f"{APP_TITLE} 无法正常启动或继续运行。\n\n"
        f"错误编号：{error_id}\n"
        f"发生阶段：{redact_sensitive_text(phase)}\n"
        f"错误类型：{diagnosis.category}\n"
        f"明确原因：{redact_sensitive_text(diagnosis.reason)}\n"
        f"原始报错：{exact_error}\n\n"
        f"建议处理：\n{actions}\n\n"
        f"详细日志：{log_text}\n\n"
        "请把错误编号和日志文件发给客服。按 Ctrl+C 可以复制本窗口内容。"
    )


def report_exception(
    error: BaseException,
    *,
    phase: str,
    exc_type=None,
    traceback_obj=None,
    startup: bool = False,
    show_dialog: bool = True,
) -> ErrorReport:
    """Persist, classify, and visibly report an otherwise unhandled error."""

    error_id = f"SY-ERR-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
    safe_phase = redact_sensitive_text(phase).strip() or "未知阶段"
    dialog_marker_path: Path | None = None
    try:
        diagnosis = diagnose_error(error)
        summary = _exception_summary(error, exc_type)
        log_text = _build_log_text(
            error_id=error_id,
            phase=safe_phase,
            diagnosis=diagnosis,
            error=error,
            exc_type=exc_type,
            traceback_obj=traceback_obj,
        )
        log_path = _write_error_log(error_id, log_text)
        message = _build_user_message(
            error_id=error_id,
            phase=safe_phase,
            diagnosis=diagnosis,
            summary=summary,
            log_path=log_path,
        )
        dialog_shown = False
        if show_dialog and _reserve_dialog(_dialog_signature(safe_phase, summary)):
            title = f"{APP_TITLE} - {'启动失败' if startup else '发生错误'}"
            # Publish before entering the blocking native MessageBox call.  The
            # outer launcher can then stop its own watchdog immediately instead
            # of showing another timeout dialog while this one is still open.
            dialog_marker_path = _mark_dialog_shown(error_id, log_path)
            dialog_shown = show_error_dialog(title, message)
            if not dialog_shown:
                _remove_startup_signal(dialog_marker_path)
                dialog_marker_path = None
        return ErrorReport(
            error_id=error_id,
            phase=safe_phase,
            category=diagnosis.category,
            summary=summary,
            log_path=str(log_path or ""),
            message=message,
            dialog_shown=dialog_shown,
        )
    except BaseException as reporter_error:
        _remove_startup_signal(dialog_marker_path)
        summary = _exception_summary(error, exc_type)
        fallback = (
            f"{APP_TITLE} 发生错误，但错误报告器也未能完整运行。\n\n"
            f"原始报错：{summary}\n"
            f"报告器报错：{_exception_summary(reporter_error)}"
        )
        _write_stderr(fallback)
        fallback_shown = False
        fallback_marker_path = None
        try:
            fallback_marker_path = _mark_dialog_shown(error_id, None)
            fallback_shown = show_error_dialog(f"{APP_TITLE} - 严重错误", fallback)
            if not fallback_shown:
                _remove_startup_signal(fallback_marker_path)
        except BaseException:
            _remove_startup_signal(fallback_marker_path)
            pass
        return ErrorReport(
            error_id=error_id,
            phase=safe_phase,
            category="错误报告器异常",
            summary=summary,
            log_path="",
            message=fallback,
            dialog_shown=fallback_shown,
        )


def report_startup_failure(
    error: BaseException,
    *,
    phase: str = "启动程序",
    exc_type=None,
    traceback_obj=None,
) -> ErrorReport:
    return report_exception(
        error,
        phase=phase,
        exc_type=exc_type,
        traceback_obj=traceback_obj,
        startup=True,
        show_dialog=True,
    )


def install_tk_exception_handler(root) -> Callable:
    """Make Tk callback exceptions visible instead of console-only."""

    def report_callback_exception(exc_type, exc_value, traceback_obj):
        error = exc_value if isinstance(exc_value, BaseException) else RuntimeError(str(exc_value))
        report_exception(
            error,
            phase="界面操作",
            exc_type=exc_type,
            traceback_obj=traceback_obj,
            startup=False,
            show_dialog=True,
        )

    root.report_callback_exception = report_callback_exception
    return report_callback_exception


def install_global_exception_handlers() -> None:
    """Install visible fallbacks for main-thread and worker-thread crashes."""

    global _handlers_installed
    with _handlers_lock:
        if _handlers_installed:
            return

        def handle_main_thread(exc_type, exc_value, traceback_obj):
            if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
                return
            error = exc_value if isinstance(exc_value, BaseException) else RuntimeError(str(exc_value))
            report_exception(
                error,
                phase="主线程未处理异常",
                exc_type=exc_type,
                traceback_obj=traceback_obj,
                startup=False,
                show_dialog=True,
            )

        def handle_worker_thread(args):
            exc_type = getattr(args, "exc_type", type(getattr(args, "exc_value", RuntimeError())))
            if exc_type and issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
                return
            exc_value = getattr(args, "exc_value", RuntimeError("未知后台线程错误"))
            error = exc_value if isinstance(exc_value, BaseException) else RuntimeError(str(exc_value))
            thread = getattr(args, "thread", None)
            thread_name = getattr(thread, "name", "未知线程")
            report_exception(
                error,
                phase=f"后台线程：{thread_name}",
                exc_type=exc_type,
                traceback_obj=getattr(args, "exc_traceback", None),
                startup=False,
                show_dialog=True,
            )

        def handle_unraisable(args):
            exc_value = getattr(args, "exc_value", RuntimeError("未知资源清理错误"))
            error = exc_value if isinstance(exc_value, BaseException) else RuntimeError(str(exc_value))
            report_exception(
                error,
                phase="资源清理",
                exc_type=getattr(args, "exc_type", type(error)),
                traceback_obj=getattr(args, "exc_traceback", None),
                startup=False,
                show_dialog=False,
            )

        sys.excepthook = handle_main_thread
        if hasattr(threading, "excepthook"):
            threading.excepthook = handle_worker_thread
        if hasattr(sys, "unraisablehook"):
            sys.unraisablehook = handle_unraisable
        _handlers_installed = True


def _reset_exception_handlers_for_tests() -> None:
    """Restore interpreter hooks; intended only for isolated unit tests."""

    global _handlers_installed, _watchdog_started, _watchdog_thread
    _startup_ready_event.set()
    with _watchdog_lock:
        watchdog_thread = _watchdog_thread
        _watchdog_thread = None
        _watchdog_started = False
    if (
        watchdog_thread is not None
        and watchdog_thread is not threading.current_thread()
        and watchdog_thread.is_alive()
    ):
        watchdog_thread.join(timeout=1.0)
    _close_fatal_error_logging(remove_if_empty=True)
    with _handlers_lock:
        sys.excepthook = _original_sys_excepthook
        if _original_threading_excepthook is not None:
            threading.excepthook = _original_threading_excepthook
        if _original_unraisablehook is not None:
            sys.unraisablehook = _original_unraisablehook
        _handlers_installed = False
    with _dialog_lock:
        _reported_dialog_signatures.clear()
    _startup_ready_event.clear()

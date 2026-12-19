# -*- coding: utf-8 -*-
"""Compatibility entry point for the Shuying desktop app."""

from __future__ import annotations

import os
import sys
import tempfile
import traceback
import uuid
from datetime import datetime
from pathlib import Path


APP_TITLE = "述影AI创作"
EARLY_RUNNER_FLAGS = frozenset(
    {
        "--shuying-subocr-runner",
        "--shuying-funasr-runner",
        "--shuying-fast-asr-runner",
        "--shuying-startup-dependency-probe",
    }
)


def _is_early_runner_request(argv=None) -> bool:
    args = list(sys.argv[1:] if argv is None else argv)
    return bool(args and str(args[0] or "") in EARLY_RUNNER_FLAGS)


def _emergency_startup_notice(error: BaseException) -> bool:
    """Report even when the normal startup error module cannot import."""

    error_id = f"SY-ERR-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8].upper()}"
    summary = f"{type(error).__name__}: {error}"
    log_path = ""
    try:
        base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
        log_dir = base / "ShuYingAI" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        path = log_dir / f"startup_error_emergency_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        path.write_text(
            "\n".join(
                (
                    f"application: {APP_TITLE}",
                    f"error_id: {error_id}",
                    "phase: 加载错误提示组件",
                    f"exception: {summary}",
                    "",
                    traceback.format_exc(),
                )
            ),
            encoding="utf-8",
            errors="replace",
        )
        log_path = str(path)
    except Exception:
        log_path = ""

    message = (
        f"{APP_TITLE} 启动失败。\n\n"
        f"错误编号：{error_id}\n"
        "错误类型：启动错误提示组件无法加载\n"
        f"原始报错：{summary}\n"
        f"详细日志：{log_path or '日志写入失败，请截图保存本窗口。'}\n\n"
        "请重新解压完整客户包，并把本窗口内容发给客服。"
    )
    marker_path = None
    marker_partial = None
    marker_value = os.environ.get("SHUYING_STARTUP_DIALOG_FILE", "").strip()
    if marker_value:
        marker_path = Path(marker_value).expanduser()
        marker_partial = marker_path.with_name(f"{marker_path.name}.{os.getpid()}.partial")
        try:
            marker_path.parent.mkdir(parents=True, exist_ok=True)
            marker_partial.write_text(
                f"error_id: {error_id}\npid: {os.getpid()}\nlog_path: {log_path}\n",
                encoding="utf-8",
                errors="replace",
            )
            os.replace(marker_partial, marker_path)
        except Exception:
            marker_path = None
            try:
                marker_partial.unlink(missing_ok=True)
            except Exception:
                pass

    shown = False
    if os.name == "nt":
        try:
            import ctypes

            shown = bool(
                ctypes.windll.user32.MessageBoxW(
                    None,
                    message,
                    f"{APP_TITLE} - 启动失败",
                    0x00000010 | 0x00010000 | 0x00040000,
                )
            )
        except Exception:
            shown = False
    if not shown:
        root = None
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(f"{APP_TITLE} - 启动失败", message, parent=root)
            shown = True
        except Exception:
            shown = False
        finally:
            if root is not None:
                try:
                    root.destroy()
                except Exception:
                    pass
    if not shown:
        stream = getattr(sys, "stderr", None) or getattr(sys, "__stderr__", None)
        if stream is not None:
            try:
                stream.write(message + "\n")
                stream.flush()
            except Exception:
                pass
    if not shown and marker_path is not None:
        try:
            marker_path.unlink(missing_ok=True)
        except Exception:
            pass
    return shown


try:
    from shuying_app.app.startup_errors import (
        enable_fatal_error_logging,
        install_global_exception_handlers,
        redact_sensitive_text,
        report_exception,
        report_startup_failure,
        start_startup_watchdog,
    )
except BaseException as startup_reporter_error:
    if __name__ == "__main__":
        if _emergency_startup_notice(startup_reporter_error):
            raise SystemExit(1)
    raise


if __name__ == "__main__":
    install_global_exception_handlers()
    enable_fatal_error_logging()

    _runtime_hook_error = os.environ.pop("SHUYING_RUNTIME_HOOK_ERROR", "").strip()
    if _runtime_hook_error:
        runtime_hook_failure = RuntimeError(
            f"客户包运行路径初始化失败：{_runtime_hook_error}"
        )
        runtime_hook_report = report_startup_failure(
            runtime_hook_failure,
            phase="初始化客户包运行路径",
        )
        if runtime_hook_report.dialog_shown:
            raise SystemExit(1)
        raise runtime_hook_failure


if __name__ == "__main__":
    _runner_requested = _is_early_runner_request()
    try:
        from shuying_app.workers.early_runner_dispatch import dispatch_embedded_runner

        _runner_exit_code = dispatch_embedded_runner(sys.argv[1:])
        if _runner_exit_code is not None:
            raise SystemExit(_runner_exit_code)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as runner_error:
        if _runner_requested:
            report_exception(
                runner_error,
                phase="启动后台识别组件",
                startup=True,
                show_dialog=False,
            )
            stream = getattr(sys, "stderr", None) or getattr(sys, "__stderr__", None)
            if stream is not None:
                try:
                    stream.write(
                        "后台识别组件启动失败："
                        f"{redact_sensitive_text(type(runner_error).__name__)}: "
                        f"{redact_sensitive_text(runner_error)}\n"
                    )
                    stream.flush()
                except Exception:
                    pass
            raise SystemExit(1)
        runner_report = report_startup_failure(
            runner_error,
            phase="加载后台识别调度组件",
        )
        if runner_report.dialog_shown:
            raise SystemExit(1)
        raise


if __name__ == "__main__":
    start_startup_watchdog()


try:
    # Keep the long-standing public facade as the compatibility boundary.
    # It also allows older launch integrations to provide their own facade
    # without needing every newer internal startup-diagnostic symbol.
    from shuying_app.app.workbench import MovieScriptWorkbench, main
except BaseException as import_error:
    if __name__ == "__main__":
        import_report = report_startup_failure(
            import_error,
            phase="加载主程序和运行依赖",
        )
        if import_report.dialog_shown:
            raise SystemExit(1)
    raise


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise
    except SystemExit as exit_error:
        if exit_error.code in (None, 0):
            raise
        exit_failure = RuntimeError(
            f"主程序主动退出，退出代码：{redact_sensitive_text(exit_error.code)}"
        )
        exit_report = report_startup_failure(
            exit_failure,
            phase="创建或运行主界面",
        )
        if exit_report.dialog_shown:
            raise SystemExit(1)
        raise exit_failure from exit_error
    except BaseException as main_error:
        main_report = report_startup_failure(
            main_error,
            phase="创建或运行主界面",
        )
        if main_report.dialog_shown:
            raise SystemExit(1)
        raise

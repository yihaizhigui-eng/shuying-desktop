# -*- coding: utf-8 -*-
"""Workbench process entry point."""

from __future__ import annotations

import sys
import os
import time

from .app_config_paths import APP_TITLE
from .single_instance import SingleInstanceGuard, activate_existing_window, show_duplicate_notice
from .workbench_class import MovieScriptWorkbench
from .workbench_imports import (
    configure_windows_taskbar_identity,
    resolve_fast_asr_runner_args,
    resolve_funasr_runner_args,
    resolve_subocr_runner_args,
    run_embedded_fast_asr_runner,
    run_embedded_funasr_runner,
    run_embedded_subocr_runner,
)

try:
    from . import startup_errors as _startup_errors
except BaseException:
    # Startup diagnostics are optional here.  The outer compatibility entry
    # point remains responsible for showing a fatal import error if needed.
    _startup_errors = None


def _safe_startup_diagnostic_call(name, *args, **kwargs):
    """Call an optional startup diagnostic without ever blocking the app."""

    try:
        callback = getattr(_startup_errors, name, None)
        if callable(callback):
            return callback(*args, **kwargs)
    except BaseException:
        # Trace/marker failures must never replace the real startup result.
        pass
    return None


def write_startup_trace(message):
    return _safe_startup_diagnostic_call("write_startup_trace", message)


def mark_startup_ready():
    return _safe_startup_diagnostic_call("mark_startup_ready")


def _strict_startup_diagnostic_enabled():
    return os.environ.get("SHUYING_STARTUP_DIAGNOSTIC_STRICT", "").strip().casefold() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _app_debug_state(app):
    values = []
    for name, getter in (
        ("exists", lambda: bool(app.winfo_exists())),
        ("state", lambda: app.state()),
        ("viewable", lambda: bool(app.winfo_viewable())),
        ("startup_window_revealed", lambda: bool(getattr(app, "startup_window_revealed", False))),
        ("app_closing", lambda: bool(getattr(app, "app_closing", False))),
    ):
        try:
            values.append(f"{name}={getter()}")
        except BaseException as error:
            values.append(f"{name}=error:{type(error).__name__}:{error}")
    return " ".join(values)


def main():
    started_at = time.perf_counter()
    write_startup_trace(f"main enter argv={sys.argv!r}")
    is_subocr_runner, subocr_args = resolve_subocr_runner_args(sys.argv[1:])
    if is_subocr_runner:
        write_startup_trace("dispatch subocr runner")
        exit_code = run_embedded_subocr_runner(subocr_args)
        write_startup_trace(f"subocr runner exit_code={exit_code!r}")
        raise SystemExit(exit_code)
    is_funasr_runner, funasr_args = resolve_funasr_runner_args(sys.argv[1:])
    if is_funasr_runner:
        write_startup_trace("dispatch funasr runner")
        exit_code = run_embedded_funasr_runner(funasr_args)
        write_startup_trace(f"funasr runner exit_code={exit_code!r}")
        raise SystemExit(exit_code)
    is_fast_asr_runner, fast_asr_args = resolve_fast_asr_runner_args(sys.argv[1:])
    if is_fast_asr_runner:
        write_startup_trace("dispatch fast_asr runner")
        exit_code = run_embedded_fast_asr_runner(fast_asr_args)
        write_startup_trace(f"fast_asr runner exit_code={exit_code!r}")
        raise SystemExit(exit_code)

    write_startup_trace("single instance guard create")
    instance_guard = SingleInstanceGuard(
        APP_TITLE,
        activate_on_duplicate=False,
        notify_on_duplicate=False,
    )
    write_startup_trace("single instance acquire begin")
    acquired = instance_guard.acquire()
    write_startup_trace(f"single instance acquire result={acquired}")
    if not acquired:
        write_startup_trace("single instance duplicate branch activate existing window")
        activated = activate_existing_window(APP_TITLE)
        write_startup_trace(f"single instance duplicate branch activated={activated}")
        if not activated:
            show_duplicate_notice(APP_TITLE)
        mark_startup_ready()
        return
    write_startup_trace("single instance acquired; continue creating main window")

    app = None
    try:
        write_startup_trace("configure taskbar begin")
        configure_windows_taskbar_identity()
        write_startup_trace("construct MovieScriptWorkbench begin")
        app = MovieScriptWorkbench()
        write_startup_trace(f"construct MovieScriptWorkbench done {_app_debug_state(app)}")
        write_startup_trace("mainloop enter")
        app.mainloop()
        elapsed = time.perf_counter() - started_at
        app_state = _app_debug_state(app)
        write_startup_trace(f"mainloop returned elapsed={elapsed:.3f}s {app_state}")
        if not bool(getattr(app, "startup_window_revealed", False)):
            startup_error = getattr(app, "startup_window_error", None)
            if isinstance(startup_error, BaseException):
                write_startup_trace(f"raising startup_window_error {type(startup_error).__name__}: {startup_error}")
                raise startup_error
            raise RuntimeError("主界面事件循环已结束，但述影主窗口从未成功显示。")
        if _strict_startup_diagnostic_enabled() and elapsed < 30.0:
            raise RuntimeError(
                f"主窗口显示后事件循环过早结束：elapsed={elapsed:.3f}s，{app_state}"
            )
    except BaseException as error:
        write_startup_trace(f"main exception {type(error).__name__}: {error}")
        raise
    finally:
        write_startup_trace("single instance guard close")
        instance_guard.close()
        write_startup_trace("main leave")

# -*- coding: utf-8 -*-
"""Video extract embedded downloader worker helpers."""

from __future__ import annotations

import json
import importlib.util
import re
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from urllib.parse import urlparse

from shuying_app.config.export_locations import default_export_directory
from shuying_app.config.paths import user_desktop_dir
from shuying_app.features.extract.download_engines import (
    build_engine_save_stem,
    clean_engine_output,
    find_embedded_downloader,
    find_recent_media_file,
    ensure_media_has_audio,
    is_stream_manifest_url,
    run_engine_command,
)
from shuying_app.features.extract.douyin_direct import (
    download_resolved_douyin_video,
    is_douyin_url,
    resolve_douyin_public_video,
)
from shuying_app.ui.components.widgets import (
    IconActionButton,
    InstallButton,
    MiniCopyButton,
    OcrPillButton,
    PillNextButton,
    RoundedPanel,
    Stamp,
    StatusPill,
    StepLineBadge,
    WideCopyButton,
    get_icon,
    rounded_rect,
)

_deps = {}
EXTENSION_STORE_URL = ""
VIDEO_EXTRACT_DOWNLOAD_DIR = user_desktop_dir()

EXTRACT_DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36 Edg/126.0.0.0"
)
EXTRACT_MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.5 Mobile/15E148 Safari/604.1"
)



def configure_extract_download_runner_dependencies(**deps):
    global EXTENSION_STORE_URL, VIDEO_EXTRACT_DOWNLOAD_DIR
    _deps.update(deps)
    EXTENSION_STORE_URL = deps.get("EXTENSION_STORE_URL", EXTENSION_STORE_URL)
    VIDEO_EXTRACT_DOWNLOAD_DIR = deps.get("VIDEO_EXTRACT_DOWNLOAD_DIR", VIDEO_EXTRACT_DOWNLOAD_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"extract workflow dependency not configured: {name}")
    return value


def get_extension_dir(*args, **kwargs):
    return _dep("get_extension_dir")(*args, **kwargs)


def get_ffmpeg_path(*args, **kwargs):
    return _dep("get_ffmpeg_path")(*args, **kwargs)


class ExtractDownloadRunnerMixin:
    def start_extract_video_download(self):
        if getattr(self, "extract_download_running", False):
            return
        urls, error = self.get_extract_download_targets()
        if error:
            messagebox.showinfo("视频提取", error)
            return
        ffmpeg = get_ffmpeg_path()
        if not ffmpeg:
            messagebox.showerror("视频提取", "没有找到内嵌 FFmpeg，暂时无法合并音视频。")
            return
        output_dir = Path(default_export_directory(VIDEO_EXTRACT_DOWNLOAD_DIR))
        try:
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            messagebox.showerror("视频提取", f"创建下载目录失败：{error}")
            return
        self.extract_output_dir_var.set(str(output_dir))
        self.refresh_extract_output_label()
        self.extract_download_generation += 1
        generation = self.extract_download_generation
        self.extract_last_downloaded_path = ""
        self.extract_last_downloaded_paths = []
        self.set_extract_download_running(True)
        self.set_extract_status(f"准备下载 {len(urls)} 个视频...", color="#93c5fd", progress=0)
        threading.Thread(
            target=self.extract_video_download_worker,
            args=(generation, urls, output_dir, ffmpeg),
            daemon=True,
        ).start()

    def extract_video_download_worker(self, generation, urls, output_dir, ffmpeg):
        downloaded = []
        failed = []
        error_message = ""
        total = max(len(urls), 1)
        for index, url in enumerate(urls, start=1):
            if generation != getattr(self, "extract_download_generation", 0):
                return
            prefix = f"{index}/{total}" if total > 1 else "1/1"
            self.schedule_extract_status(f"正在解析 {prefix}：{url[:60]}", color="#93c5fd", progress=(index - 1) / total)
            try:
                path = self.download_extract_url_with_engines(url, output_dir, ffmpeg, index, total)
                if path:
                    downloaded.append(path)
                    self.schedule_extract_status(f"已完成 {prefix}：{Path(path).name}", color="#66f2a6", progress=index / total)
            except Exception as error:
                error_message = self.format_extract_download_error(error)
                failed.append({"index": index, "url": url, "error": error_message})
                self.schedule_extract_status(f"下载失败 {prefix}：{error_message}", color=self.colors["red"], progress=(index - 1) / total)
                # One bad link must not discard videos that were already
                # downloaded or prevent the remaining links from running.
                continue
        try:
            self.after(0, lambda: self.finish_extract_video_download(generation, downloaded, error_message, failed))
        except tk.TclError:
            pass

    def download_extract_url_with_engines(self, url, output_dir, ffmpeg, index, total):
        started_at = time.time()
        errors = []
        external_path = self.try_extract_external_downloaders(url, output_dir, ffmpeg, started_at, index, total, errors)
        if external_path:
            return ensure_media_has_audio(external_path, ffmpeg)

        raise RuntimeError(self.build_extract_download_failure(errors))

    def try_extract_external_downloaders(self, url, output_dir, ffmpeg, started_at, index, total, errors):
        for engine in self.get_extract_external_engine_order(url):
            if engine == "douyin_direct":
                result = self.run_extract_with_douyin_direct(url, output_dir, ffmpeg, index, total)
            elif engine == "yt_dlp":
                result = self.run_extract_with_ytdlp(url, output_dir, ffmpeg, started_at, index, total)
            elif engine == "lux":
                result = self.run_extract_with_lux(url, output_dir, started_at, index, total)
            elif engine == "n_m3u8dl_re":
                result = self.run_extract_with_n_m3u8dl_re(url, output_dir, ffmpeg, started_at, index, total)
            else:
                continue
            if result:
                return result
            last_error = str(getattr(self, "extract_last_external_engine_error", "") or "").strip()
            errors.append((self.get_extract_engine_label(engine), last_error or "没有生成视频文件"))
        return ""

    def get_extract_external_engine_order(self, url):
        if is_douyin_url(url):
            return ("douyin_direct",)
        if is_stream_manifest_url(url):
            return ("n_m3u8dl_re", "yt_dlp", "lux")
        return ("yt_dlp", "lux")

    def get_extract_engine_label(self, engine):
        if engine == "douyin_direct":
            return "抖音公开页直链下载"
        if engine == "lux":
            return "lux 备用下载"
        if engine == "yt_dlp":
            return "yt-dlp 主下载"
        if engine == "n_m3u8dl_re":
            return "N_m3u8DL-RE 流媒体下载"
        return engine

    def run_extract_with_douyin_direct(self, url, output_dir, ffmpeg, index, total):
        quality_var = getattr(self, "extract_quality_var", None)
        quality = str(quality_var.get() if quality_var is not None else "best").strip() or "best"
        self.schedule_extract_status(f"正在解析 {index}/{total}：抖音公开页", color="#93c5fd")
        try:
            resolved = resolve_douyin_public_video(url, quality=quality)
            title = resolved.title or resolved.aweme_id or "抖音视频"
            self.schedule_extract_status(f"正在下载 {index}/{total}：{title[:28]}", color="#93c5fd")

            def report_progress(downloaded, total_bytes):
                if total_bytes:
                    ratio = max(0.0, min(downloaded / max(total_bytes, 1), 1.0))
                    progress = (index - 1 + ratio) / max(total, 1)
                    percent = int(ratio * 100)
                    self.schedule_extract_status(
                        f"抖音直链下载 {index}/{total}：{percent}%",
                        color="#93c5fd",
                        progress=progress,
                    )

            path = download_resolved_douyin_video(
                resolved,
                Path(output_dir),
                index,
                total,
                progress_callback=report_progress,
                ffmpeg=ffmpeg,
            )
            self.extract_last_external_engine_error = ""
            self.schedule_extract_status(f"抖音直链下载成功 {index}/{total}：{Path(path).name}", color="#66f2a6")
            return path
        except Exception as error:
            self.extract_last_external_engine_error = str(error)
            return ""

    def get_extract_ytdlp_format(self):
        quality_var = getattr(self, "extract_quality_var", None)
        quality = str(quality_var.get() if quality_var is not None else "best").strip().lower() or "best"
        match = re.search(r"(\d{3,4})", quality)
        if not match or quality == "best":
            return "bv*+ba/b"
        height = int(match.group(1))
        return f"bv*[height<={height}]+ba/b[height<={height}]/best[height<={height}]/best"

    def get_extract_ytdlp_command_prefix(self):
        executable = find_embedded_downloader("yt_dlp")
        if executable:
            return [str(executable)], ""
        if importlib.util.find_spec("yt_dlp") is not None:
            return [str(sys.executable), "-X", "utf8", "-m", "yt_dlp"], ""
        return [], "缺少 yt-dlp 下载组件"

    def preflight_extract_with_ytdlp(self, url, index, total):
        command_prefix, command_error = self.get_extract_ytdlp_command_prefix()
        if command_error:
            return None, command_error
        command = [
            *command_prefix,
            "--dump-single-json",
            "--skip-download",
            "--no-playlist",
            "--no-warnings",
            "--socket-timeout",
            "30",
            "--user-agent",
            EXTRACT_DESKTOP_UA,
        ]
        referer = self.get_extract_referer_header(url)
        if referer:
            command.extend(["--referer", referer])
        command.append(url)
        self.schedule_extract_status(f"正在预检 {index}/{total}：链接可访问性和视频信息", color="#93c5fd")
        ok, output = run_engine_command(command, timeout=120, clean_output=False)
        if not ok:
            return None, clean_engine_output(output) or "yt-dlp 预检失败"
        try:
            metadata = json.loads(str(output or "").strip())
        except json.JSONDecodeError:
            return None, "yt-dlp 预检没有返回可解析的视频信息"
        title = str(metadata.get("title") or metadata.get("id") or "").strip()
        duration = metadata.get("duration")
        return {"title": title, "duration": duration, "raw": metadata}, ""

    def run_extract_with_ytdlp(self, url, output_dir, ffmpeg, started_at, index, total):
        command_prefix, command_error = self.get_extract_ytdlp_command_prefix()
        if command_error:
            self.extract_last_external_engine_error = command_error
            return ""
        metadata, preflight_error = self.preflight_extract_with_ytdlp(url, index, total)
        if preflight_error:
            self.extract_last_external_engine_error = preflight_error
            return ""
        save_stem = build_engine_save_stem("yt_dlp", index, total)
        command = [
            *command_prefix,
            "--no-playlist",
            "--newline",
            "--retries",
            "3",
            "--fragment-retries",
            "3",
            "--socket-timeout",
            "30",
            "--merge-output-format",
            "mp4",
            "--paths",
            str(output_dir),
            "--output",
            f"{save_stem}.%(ext)s",
            "--user-agent",
            EXTRACT_DESKTOP_UA,
            "-f",
            self.get_extract_ytdlp_format(),
        ]
        if ffmpeg:
            command.extend(["--ffmpeg-location", str(Path(ffmpeg).resolve().parent)])
        referer = self.get_extract_referer_header(url)
        if referer:
            command.extend(["--referer", referer])
        command.append(url)
        title = str((metadata or {}).get("title") or "视频").strip()
        self.schedule_extract_status(f"正在下载 {index}/{total}：{title[:28]}", color="#93c5fd")
        engine_started_at = time.time()
        ok, output = run_engine_command(command, timeout=1800, ffmpeg=ffmpeg)
        if ok:
            path = find_recent_media_file(Path(output_dir), engine_started_at, name_prefix=save_stem)
            if path:
                self.schedule_extract_status(f"yt-dlp 下载成功 {index}/{total}：{Path(path).name}", color="#66f2a6")
                self.extract_last_external_engine_error = ""
                return path
            self.extract_last_external_engine_error = "yt-dlp 运行完成但没有生成视频文件"
            return ""
        self.extract_last_external_engine_error = clean_engine_output(output) or "yt-dlp 下载失败"
        return ""

    def run_extract_with_lux(self, url, output_dir, started_at, index, total):
        executable = find_embedded_downloader("lux")
        if not executable:
            self.extract_last_external_engine_error = "缺少内嵌 lux.exe"
            return ""
        save_stem = build_engine_save_stem("lux", index, total)
        command = [
            str(executable),
            "--output-path",
            str(output_dir),
            "--output-name",
            save_stem,
            "--file-name-length",
            "120",
            "--retry",
            "3",
            "--thread",
            "10",
            "--multi-thread",
            "--user-agent",
            EXTRACT_DESKTOP_UA,
        ]
        referer = self.get_extract_referer_header(url)
        if referer:
            command.extend(["--refer", referer])
        command.append(url)
        self.schedule_extract_status(f"正在尝试 {index}/{total}：lux 备用下载", color="#93c5fd")
        engine_started_at = time.time()
        ok, output = run_engine_command(command, timeout=1800)
        if ok:
            path = find_recent_media_file(Path(output_dir), engine_started_at, name_prefix=save_stem)
            if path:
                self.schedule_extract_status(f"lux 下载成功 {index}/{total}：{Path(path).name}", color="#66f2a6")
                self.extract_last_external_engine_error = ""
                return path
            self.extract_last_external_engine_error = "lux 运行完成但没有生成视频文件"
            return ""
        self.extract_last_external_engine_error = clean_engine_output(output) or "lux 下载失败"
        return ""

    def run_extract_with_n_m3u8dl_re(self, url, output_dir, ffmpeg, started_at, index, total):
        executable = find_embedded_downloader("n_m3u8dl_re")
        if not executable:
            self.extract_last_external_engine_error = "缺少内嵌 N_m3u8DL-RE.exe"
            return ""
        save_stem = build_engine_save_stem("n_m3u8dl", index, total)
        tmp_dir = Path(output_dir) / "_shuying_n_m3u8dl_tmp"
        command = [
            str(executable),
            url,
            "--save-dir",
            str(output_dir),
            "--save-name",
            save_stem,
            "--tmp-dir",
            str(tmp_dir),
            "--thread-count",
            "16",
            "--download-retry-count",
            "3",
            "--http-request-timeout",
            "30",
            "--auto-select",
            "--del-after-done",
            "--no-log",
            "--disable-update-check",
            "--no-ansi-color",
            "--ui-language",
            "zh-CN",
            "--ffmpeg-binary-path",
            str(ffmpeg),
            "-M",
            "format=mp4",
            "-H",
            f"User-Agent: {EXTRACT_DESKTOP_UA}",
        ]
        referer = self.get_extract_referer_header(url)
        if referer:
            command.extend(["-H", f"Referer: {referer}"])
        self.schedule_extract_status(f"正在尝试 {index}/{total}：N_m3u8DL-RE 流媒体下载", color="#93c5fd")
        engine_started_at = time.time()
        ok, output = run_engine_command(command, timeout=1800, ffmpeg=ffmpeg)
        if ok:
            path = find_recent_media_file(Path(output_dir), engine_started_at, name_prefix=save_stem)
            if path:
                self.schedule_extract_status(f"流媒体下载成功 {index}/{total}：{Path(path).name}", color="#66f2a6")
                self.extract_last_external_engine_error = ""
                return path
            self.extract_last_external_engine_error = "N_m3u8DL-RE 运行完成但没有生成视频文件"
            return ""
        self.extract_last_external_engine_error = clean_engine_output(output) or "N_m3u8DL-RE 下载失败"
        return ""

    def get_extract_http_headers(self, url, mobile=False):
        parsed = urlparse(str(url or ""))
        origin = f"{parsed.scheme}://{parsed.netloc}/" if parsed.scheme and parsed.netloc else ""
        forced_referer = str(getattr(self, "extract_forced_referer_url", "") or "").strip()
        headers = {
            "User-Agent": EXTRACT_MOBILE_UA if mobile else EXTRACT_DESKTOP_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }
        if forced_referer:
            headers["Referer"] = forced_referer
        elif origin:
            headers["Referer"] = origin
        return headers

    def get_extract_referer_header(self, url):
        headers = self.get_extract_http_headers(url, mobile=False)
        return str(headers.get("Referer") or "").strip()

    def is_extract_unsupported_error(self, text):
        lower = str(text or "").lower()
        return "unsupported url" in lower or "no suitable extractor" in lower

    def is_extract_auth_error(self, text):
        lower = str(text or "").lower()
        auth_markers = (
            "sign in to confirm",
            "please sign in",
            "sign in required",
            "login required",
            "requires login",
            "please log in",
            "must be logged in",
            "not a bot",
            "private video",
            "members-only",
            "age-restricted",
            "requires authentication",
            "authentication required",
            "cookies are required",
            "需要登录",
            "请登录",
            "登录后",
            "未登录",
            "私密",
            "会员",
            "没有权限",
            "无权限",
            "权限不足",
        )
        return any(marker in lower for marker in auth_markers)

    def is_extract_access_block_error(self, text):
        lower = str(text or "").lower()
        access_markers = (
            "http error 401",
            "http error 403",
            "http error 429",
            "403 forbidden",
            "401 unauthorized",
            "429 too many requests",
            "access denied",
            "forbidden",
            "captcha",
            "verification",
            "verify you are human",
            "risk control",
            "风控",
            "验证",
            "访问被拒绝",
            "频繁",
        )
        return any(marker in lower for marker in access_markers)

    def build_extract_download_failure(self, errors):
        if not errors:
            return "没有生成视频文件"
        compact_errors = [(name, str(error or "").strip()) for name, error in errors if str(error or "").strip()]
        for name, error in compact_errors:
            if name == "抖音公开页直链下载" and "抖音短链" in error:
                return error
        joined = "；".join(f"{name}: {error[:120]}" for name, error in compact_errors[-3:])
        if any(self.is_extract_auth_error(error) for _name, error in compact_errors):
            return "新下载引擎提示平台要求登录或权限验证；请确认链接公开可访问。"
        if any(self.is_extract_access_block_error(error) for _name, error in compact_errors):
            return "新下载引擎提示平台拒绝访问或触发风控；请稍后重试。"
        if compact_errors:
            return joined[:300]
        return "没有生成视频文件"

    def format_extract_download_error(self, error):
        text = str(error or "").strip()
        lower = text.lower()
        if text.startswith("已尝试"):
            return text
        if self.is_extract_auth_error(text):
            return "平台要求登录或权限验证；请确认链接公开可访问。"
        if self.is_extract_unsupported_error(text):
            return "暂不支持这个链接，请检查链接是否正确。"
        if "ffmpeg" in lower:
            return "FFmpeg 合并失败，请检查内嵌 FFmpeg 是否完整。"
        if "timed out" in lower or "timeout" in lower:
            return "网络超时，请稍后重试。"
        if self.is_extract_access_block_error(text):
            return "平台拒绝访问或触发风控；请稍后重试。"
        if "cookie" in lower:
            return "解析失败，请检查链接是否公开可访问，或稍后重试。"
        return text[:180] or "未知错误"

    def finish_extract_video_download(self, generation, downloaded, error_message="", failed=None):
        if generation != getattr(self, "extract_download_generation", 0):
            return
        self.set_extract_download_running(False)
        downloaded = [str(path) for path in downloaded if path]
        failed = [item for item in (failed or []) if isinstance(item, dict)]
        self.extract_last_downloaded_paths = downloaded
        if downloaded:
            self.extract_last_downloaded_path = downloaded[-1]
            self.video_path.set(self.extract_last_downloaded_path)
            self.refresh_extract_next_button()
            if failed:
                self.set_extract_status(
                    f"已完成 {len(downloaded)} 个，失败 {len(failed)} 个",
                    color="#fbbf24",
                    progress=1,
                )
                self.append_backend_status_log(
                    "extract_download",
                    f"视频提取部分完成：成功 {len(downloaded)} 个；失败 {len(failed)} 个；最后文件：{self.extract_last_downloaded_path}",
                    level="WARN",
                )
            elif error_message:
                self.set_extract_status(f"已完成 {len(downloaded)} 个，后续失败：{error_message}", color=self.colors["red"], progress=1)
                self.append_backend_status_log("extract_download", f"视频提取部分完成：{len(downloaded)} 个；后续失败：{error_message}", level="WARN")
            else:
                self.set_extract_status(f"下载完成：{len(downloaded)} 个视频", color="#66f2a6", progress=1)
                self.append_backend_status_log("extract_download", f"视频提取下载完成：{len(downloaded)} 个；最后文件：{self.extract_last_downloaded_path}")
        else:
            self.extract_last_downloaded_path = ""
            self.refresh_extract_next_button()
            self.set_extract_status(f"下载失败：{error_message or '没有生成视频文件'}", color=self.colors["red"], progress=0)
            self.append_backend_status_log("extract_download", f"视频提取下载失败：{error_message or '没有生成视频文件'}", level="ERROR")

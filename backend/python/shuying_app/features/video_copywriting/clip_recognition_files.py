# -*- coding: utf-8 -*-
"""Video copywriting clip result file helpers."""

from __future__ import annotations

import re
import threading
import time
import json
import os
from pathlib import Path

from shuying_app.features.video_copywriting.result_paths import (
    build_video_copywriting_result_dir,
    result_filesystem_path,
    iter_video_copywriting_result_roots,
    safe_video_copywriting_task_id,
)
from shuying_app.features.video_copywriting.evidence_sidecar_layers import (
    VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION,
    has_current_video_copywriting_recognition_prompt_contract,
)

_deps = {}
AITransientError = RuntimeError
BASE_DIR = Path(".")


def configure_video_copywriting_clip_recognition_files_dependencies(**deps):
    global AITransientError, BASE_DIR
    _deps.update(deps)
    AITransientError = deps.get("AITransientError", AITransientError)
    BASE_DIR = deps.get("BASE_DIR", BASE_DIR)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"video copywriting clip recognition dependency not configured: {name}")
    return value


def is_retryable_ai_error(*args, **kwargs):
    return _dep("is_retryable_ai_error")(*args, **kwargs)


def redact_ai_secret(*args, **kwargs):
    return _dep("redact_ai_secret")(*args, **kwargs)


class VideoCopywritingClipRecognitionFilesMixin:
        @staticmethod
        def _video_copywriting_env_flag_enabled(name):
            return str(os.environ.get(name, "") or "").strip().lower() in {"1", "true", "yes", "on"}

        def is_video_copywriting_historical_recognition_cache_disabled(self):
            for name in (
                "SHUYING_DISABLE_HISTORICAL_RECOGNITION_CACHE",
                "SHUYING_DISABLE_RECENT_RECOGNITION_CACHE",
                "SHUYING_DISABLE_ALL_VIDEO_COPYWRITING_CACHES",
            ):
                if self._video_copywriting_env_flag_enabled(name):
                    return True
            return False

        def get_video_copywriting_recognition_result_cache_disabled_reason(self):
            for name in (
                "SHUYING_DISABLE_VIDEO_BUCKET_RESULT_CACHE",
                "SHUYING_DISABLE_ALL_RECOGNITION_RESULT_CACHE",
                "SHUYING_DISABLE_HISTORICAL_RECOGNITION_CACHE",
                "SHUYING_DISABLE_RECENT_RECOGNITION_CACHE",
                "SHUYING_DISABLE_ALL_VIDEO_COPYWRITING_CACHES",
            ):
                if self._video_copywriting_env_flag_enabled(name):
                    return name
            return ""

        def is_video_copywriting_recognition_result_cache_disabled(self):
            return bool(self.get_video_copywriting_recognition_result_cache_disabled_reason())

        def normalize_video_copywriting_history_video_path_key(self, path_value):
            text = str(path_value or "").strip()
            if not text:
                return ""
            try:
                path = Path(text)
                if path.exists():
                    return str(path.resolve()).replace("\\", "/").lower()
            except OSError:
                pass
            return text.replace("\\", "/").lower()

        def get_video_copywriting_task_label(self, video_path, clip_index):
            stem = Path(str(video_path or "")).stem or "video"
            stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" .") or "video"
            return f"{stem}-{int(clip_index or 0)}"

        def get_video_copywriting_clip_result_dir(self, video_path, task_id):
            requested_task_id = safe_video_copywriting_task_id(task_id)
            current_task_id = safe_video_copywriting_task_id(
                getattr(self, "video_copywriting_clip_result_task_id", "")
            )
            current_dir = str(getattr(self, "video_copywriting_clip_result_dir", "") or "").strip()
            if current_dir and current_task_id == requested_task_id:
                path = result_filesystem_path(Path(current_dir))
                path.mkdir(parents=True, exist_ok=True)
                return path
            path = build_video_copywriting_result_dir(BASE_DIR, video_path, requested_task_id)
            path.mkdir(parents=True, exist_ok=True)
            self.video_copywriting_clip_result_dir = str(path)
            self.video_copywriting_clip_result_task_id = requested_task_id
            return path

        def get_video_copywriting_active_video_path_value(self, video_path=None):
            text = str(video_path or "").strip()
            if text:
                return text
            source = getattr(self, "video_copywriting_video_path", None)
            if hasattr(source, "get"):
                try:
                    return str(source.get() or "").strip()
                except Exception:
                    return ""
            return str(source or "").strip()

        def get_video_copywriting_expected_video_bucket_text_path(self, item, video_path=None):
            if not isinstance(item, dict):
                return None
            source_path = self.get_video_copywriting_active_video_path_value(video_path)
            if not source_path or not hasattr(self, "build_video_copywriting_story_bucket_video_paths"):
                return None
            try:
                prefix = self.build_video_copywriting_bucket_prefix(source_path)
                local_path, _key, _start, _end = self.build_video_copywriting_story_bucket_video_paths(
                    source_path,
                    item,
                    prefix,
                )
            except Exception:
                local_path = None
            if not local_path:
                return None
            return Path(local_path).with_suffix(".txt")

        def get_video_copywriting_video_bucket_text_path(self, item, video_path=None):
            if not isinstance(item, dict):
                return None
            expected_path = self.get_video_copywriting_expected_video_bucket_text_path(item, video_path=video_path)
            text_path = str(item.get("local_video_text_path") or item.get("video_bucket_text_path") or "").strip()
            if text_path:
                path = Path(text_path)
                if expected_path and path.name != expected_path.name:
                    try:
                        if path.parent.resolve() == expected_path.parent.resolve():
                            return expected_path
                    except OSError:
                        if str(path.parent).lower() == str(expected_path.parent).lower():
                            return expected_path
                return path
            local_video = str(item.get("bucket_video_local_path") or item.get("local_video_path") or "").strip()
            if local_video:
                return Path(local_video).with_suffix(".txt")
            if expected_path:
                return expected_path
            return None

        def resolve_video_copywriting_video_bucket_list_text_path(self, video_path, item, allow_missing=False):
            if not isinstance(item, dict):
                return None
            try:
                index = int(item.get("index", 0) or 0)
            except (TypeError, ValueError):
                index = 0
            if index <= 0:
                return None
            list_path = str(item.get("video_bucket_list_path") or "").strip()
            if not list_path and hasattr(self, "get_video_copywriting_story_bucket_video_root"):
                try:
                    video_root = self.get_video_copywriting_story_bucket_video_root(video_path)
                    if video_root:
                        list_path = str(video_root.parent / "videoBucketList.json")
                except Exception:
                    list_path = ""
            if not list_path:
                return None
            path = Path(list_path)
            if not path.exists():
                return None
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
            entries = []
            for group in payload if isinstance(payload, list) else []:
                if not isinstance(group, dict):
                    continue
                video_list = group.get("videoList")
                if isinstance(video_list, list):
                    entries.extend(video_list)
            try:
                root = path.parent.parent
            except Exception:
                root = None
            if not root:
                try:
                    root = self.get_video_copywriting_local_evidence_root(video_path)
                except Exception:
                    root = None

            def candidate_from_entry(entry):
                if not isinstance(entry, dict):
                    return None
                txt_rel = str(entry.get("txt") or "").strip()
                if not txt_rel:
                    return None
                candidate = (root / Path(txt_rel.replace("/", "\\"))) if root else Path(txt_rel)
                if allow_missing or candidate.exists():
                    return candidate
                return None

            expected_file_index = max(index - 1, 0)
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                try:
                    entry_index = int(entry.get("index", 0) or entry.get("clipIndex", 0) or 0)
                except (TypeError, ValueError):
                    entry_index = 0
                if entry_index == index:
                    candidate = candidate_from_entry(entry)
                    if candidate:
                        return candidate
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                try:
                    file_index = int(entry.get("fileIndex", -1))
                except (TypeError, ValueError):
                    file_index = -1
                if file_index < 0:
                    local_rel = str(entry.get("local") or "").strip()
                    local_name = Path(local_rel.replace("/", "\\")).stem if local_rel else ""
                    try:
                        file_index = int(local_name)
                    except (TypeError, ValueError):
                        file_index = -1
                if file_index == expected_file_index:
                    candidate = candidate_from_entry(entry)
                    if candidate:
                        return candidate
            if index - 1 >= 0 and index - 1 < len(entries):
                entry = entries[index - 1]
                local_rel = str((entry or {}).get("local") or "").strip() if isinstance(entry, dict) else ""
                local_name = Path(local_rel.replace("/", "\\")).stem if local_rel else ""
                try:
                    file_index = int(local_name)
                except (TypeError, ValueError):
                    file_index = expected_file_index
                if file_index == expected_file_index:
                    candidate = candidate_from_entry(entry)
                    if candidate:
                        return candidate
            return None

        def find_video_copywriting_story_bucket_payload(self, clip_index):
            try:
                index = int(clip_index or 0)
            except (TypeError, ValueError):
                return None
            if index <= 0:
                return None
            for item in list(getattr(self, "video_copywriting_last_story_bucket_payloads", []) or []):
                if not isinstance(item, dict):
                    continue
                try:
                    item_index = int(item.get("index", 0) or 0)
                except (TypeError, ValueError):
                    item_index = 0
                if item_index == index:
                    return item
            return None

        def iter_video_copywriting_historical_raw_timeline_candidates(self, video_path, expected_total=0):
            cache = getattr(self, "_video_copywriting_historical_raw_timeline_cache", None)
            if not isinstance(cache, dict):
                cache = {}
                self._video_copywriting_historical_raw_timeline_cache = cache
            video_key = self.normalize_video_copywriting_history_video_path_key(video_path)
            video_name = Path(str(video_path or "")).name.lower()
            video_stem = Path(str(video_path or "")).stem.lower()
            cache_key = f"{video_key}|{video_name}|{int(expected_total or 0)}"
            if cache_key in cache:
                return list(cache[cache_key])

            result_roots = list(iter_video_copywriting_result_roots(base_dir=BASE_DIR, create=False))
            try:
                manifests = []
                for result_root in result_roots:
                    manifests.extend(result_root.glob("*/evidence/project_manifest.json"))
                manifests = sorted(manifests, key=lambda path: path.stat().st_mtime, reverse=True)
            except OSError:
                manifests = []

            candidates = []
            seen_raw_paths = set()
            for manifest_path in manifests:
                try:
                    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(payload, dict):
                    continue
                video_info = payload.get("video") if isinstance(payload.get("video"), dict) else {}
                source_path = str(video_info.get("source_path") or "")
                source_key = self.normalize_video_copywriting_history_video_path_key(source_path)
                source_name = Path(source_path).name.lower()
                source_stem = Path(source_path).stem.lower()
                same_video = bool(video_key and source_key and video_key == source_key)
                same_name = bool(video_name and source_name and video_name == source_name)
                same_stem = bool(video_stem and source_stem and video_stem == source_stem)
                if not (same_video or same_name or same_stem):
                    continue
                try:
                    story_bucket_count = int(payload.get("story_bucket_count", 0) or 0)
                except (TypeError, ValueError):
                    story_bucket_count = 0
                if expected_total and story_bucket_count and story_bucket_count != int(expected_total or 0):
                    continue
                paths = payload.get("paths") if isinstance(payload.get("paths"), dict) else {}
                raw_path_text = str(paths.get("raw_video_bucket_timeline") or "").strip()
                if not raw_path_text:
                    continue
                raw_path = Path(raw_path_text)
                if not raw_path.exists():
                    raw_path = manifest_path.parent / raw_path_text
                try:
                    raw_path = raw_path.resolve()
                except OSError:
                    pass
                raw_key = str(raw_path).lower()
                if raw_key in seen_raw_paths or not raw_path.exists():
                    continue
                seen_raw_paths.add(raw_key)
                try:
                    raw_text = raw_path.read_text(encoding="utf-8")
                except OSError:
                    continue
                line_count = 0
                for line in raw_text.splitlines():
                    if self.parse_video_copywriting_timeline_line(line):
                        line_count += 1
                if line_count < 4:
                    continue
                candidates.append(
                    {
                        "manifest": str(manifest_path),
                        "raw_path": str(raw_path),
                        "raw_text": raw_text,
                        "line_count": line_count,
                        "same_video": same_video,
                        "same_name": same_name,
                        "story_bucket_count": story_bucket_count,
                    }
                )
            candidates.sort(
                key=lambda item: (
                    1 if item.get("same_video") else 0,
                    1 if item.get("story_bucket_count") == int(expected_total or 0) and expected_total else 0,
                ),
                reverse=True,
            )
            cache[cache_key] = candidates
            return list(candidates)

        def extract_video_copywriting_historical_raw_for_item(self, raw_text, item):
            item = item or {}
            try:
                clip_start, clip_end = self.get_video_copywriting_clip_bounds_from_item(item)
            except Exception:
                clip = item.get("clip") or {}
                try:
                    clip_start = float(clip.get("start_time", 0.0) or 0.0)
                    clip_end = float(clip.get("end_time", clip_start) or clip_start)
                except (TypeError, ValueError):
                    clip_start, clip_end = 0.0, 0.0
            if clip_end < clip_start:
                clip_end = clip_start
            clip_span = max(clip_end - clip_start, 1.0)
            pad = max(1.2, min(4.0, clip_span * 0.018))
            lines = []
            for raw_line in str(raw_text or "").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                parsed = self.parse_video_copywriting_timeline_line(line)
                if not parsed:
                    continue
                start_seconds = self.parse_video_copywriting_srt_time(parsed.get("start"))
                end_seconds = self.parse_video_copywriting_srt_time(parsed.get("end"))
                if end_seconds < start_seconds:
                    end_seconds = start_seconds
                if end_seconds < clip_start - pad:
                    continue
                if start_seconds > clip_end + pad:
                    if lines:
                        break
                    continue
                lines.append(line)
            return self.clean_video_copywriting_recognition_result_text("\n".join(lines))

        def restore_video_copywriting_clip_result_from_historical_project(self, video_path, task_id, clip_index, target=None):
            if self.is_video_copywriting_historical_recognition_cache_disabled():
                if not getattr(self, "_video_copywriting_historical_recognition_cache_skip_logged", False):
                    self._video_copywriting_historical_recognition_cache_skip_logged = True
                    try:
                        self.append_backend_log(
                            "历史成功识别轨已按缓存开关跳过，本轮剧情桶必须重新请求模型或使用同桶新结果。",
                            level="INFO",
                        )
                    except Exception:
                        pass
                return ""
            target = target or self.find_video_copywriting_story_bucket_payload(clip_index)
            if not isinstance(target, dict):
                return ""
            try:
                index = int(clip_index or 0)
            except (TypeError, ValueError):
                index = 0
            if index <= 0:
                return ""
            try:
                expected_total = int(target.get("total", 0) or len(getattr(self, "video_copywriting_last_story_bucket_payloads", []) or []) or 0)
            except (TypeError, ValueError):
                expected_total = 0
            for candidate in self.iter_video_copywriting_historical_raw_timeline_candidates(video_path, expected_total):
                restored = self.extract_video_copywriting_historical_raw_for_item(candidate.get("raw_text", ""), target)
                if not restored:
                    continue
                quality = self.validate_video_copywriting_clip_result_text(restored, item=target, clip_index=index)
                if not quality.get("ok"):
                    continue
                result_path = self.save_video_copywriting_clip_result(
                    video_path,
                    task_id,
                    index,
                    expected_total,
                    target.get("clip"),
                    restored,
                )
                if result_path:
                    try:
                        self.append_backend_log(
                            f"剧情桶 {index}/{expected_total or '?'} 已从历史成功识别轨恢复到同桶txt：{result_path}",
                            level="INFO",
                        )
                    except Exception:
                        pass
                target["video_bucket_raw_text"] = restored
                target["video_bucket_recognition_text"] = restored
                return restored
            return ""

        def save_video_copywriting_clip_result(self, video_path, task_id, clip_index, clip_total, clip, text):
            return self.save_video_copywriting_video_bucket_result_text(clip_index, text, video_path=video_path)

        def save_video_copywriting_video_bucket_result_text(self, clip_index, text, video_path=None):
            try:
                index = int(clip_index or 0)
            except (TypeError, ValueError):
                return None
            if index <= 0:
                return None
            target = self.find_video_copywriting_story_bucket_payload(index)
            if not target:
                return None
            path = self.get_video_copywriting_video_bucket_text_path(target, video_path=video_path)
            list_path = self.resolve_video_copywriting_video_bucket_list_text_path(
                self.get_video_copywriting_active_video_path_value(video_path),
                target,
                allow_missing=True,
            )
            if list_path:
                path = list_path
            if not path:
                return None
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                cleaned = self.clean_video_copywriting_recognition_result_text(text)
                target["local_video_text_path"] = str(path)
                target["video_bucket_text_path"] = str(path)
                target["video_bucket_raw_text"] = str(cleaned or "").strip()
                target["video_bucket_recognition_text"] = str(cleaned or "").strip()
                if hasattr(self, "build_video_copywriting_video_bucket_text_evidence"):
                    text_payload = self.build_video_copywriting_video_bucket_text_evidence(target)
                else:
                    text_payload = str(cleaned or "").strip() + "\n"
                path.write_text(text_payload, encoding="utf-8")
                target["video_bucket_text"] = str(text_payload or "").strip()
                if hasattr(self, "extract_video_copywriting_video_bucket_text_layer"):
                    target["video_bucket_writing_text"] = self.extract_video_copywriting_video_bucket_text_layer(
                        text_payload,
                        "writing",
                    )
                return path
            except OSError:
                return None

        def load_video_copywriting_clip_result(self, video_path, task_id, clip_index):
            disable_bucket_result_cache = self.is_video_copywriting_recognition_result_cache_disabled()
            if disable_bucket_result_cache:
                if not getattr(self, "_video_copywriting_bucket_result_cache_skip_logged", False):
                    self._video_copywriting_bucket_result_cache_skip_logged = True
                    disabled_by = self.get_video_copywriting_recognition_result_cache_disabled_reason()
                    try:
                        self.append_backend_log(
                            f"同桶AI识别结果缓存已按环境开关跳过（{disabled_by}），本轮仅复用 videoBucket 证据材料并重新请求模型。",
                            level="INFO",
                        )
                    except Exception:
                        pass
                return ""
            target = self.find_video_copywriting_story_bucket_payload(clip_index)
            output_path = self.get_video_copywriting_video_bucket_text_path(target)
            list_output_path = self.resolve_video_copywriting_video_bucket_list_text_path(video_path, target)
            if list_output_path and (not output_path or output_path != list_output_path):
                output_path = list_output_path
            if not output_path or not output_path.exists():
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            try:
                text = output_path.read_text(encoding="utf-8")
            except OSError:
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            if not has_current_video_copywriting_recognition_prompt_contract(text):
                self.append_backend_log(
                    f"同桶txt剧情桶 {clip_index} 的识别提示合同不是当前 "
                    f"{VIDEO_COPYWRITING_RECOGNITION_PROMPT_CONTRACT_VERSION}；"
                    "旧证据已保留供通用层读取，本轮不作为AI识别断点缓存复用。",
                    level="INFO",
                )
                return ""
            if not self.is_video_copywriting_standard_video_bucket_text(text):
                self.append_backend_log(
                    f"同桶txt剧情桶 {clip_index} 是旧格式，已忽略并重新识别，避免旧缓存污染写作轨。",
                    level="INFO",
                )
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            body = self.extract_video_copywriting_video_bucket_text_layer(text, "raw")
            cleaned = self.clean_video_copywriting_recognition_result_text(body)
            if " | " not in cleaned and "｜" not in cleaned:
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            if "视频桶txt伴随证据" in cleaned or "镜头 |" in cleaned:
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            if "timeline_too_sparse_for_story_bucket" in cleaned:
                self.append_backend_log(
                    f"同桶txt剧情桶 {clip_index} 带有稀疏识别标记，忽略旧缓存并重新识别：timeline_too_sparse_for_story_bucket",
                    level="INFO",
                )
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            quality = self.validate_video_copywriting_clip_result_text(cleaned, item=target, clip_index=clip_index)
            if not quality.get("ok"):
                reason = str(quality.get("identity_conflict") or quality.get("reason") or "quality_failed")
                self.append_backend_log(f"同桶txt剧情桶 {clip_index} 未通过质量门，忽略旧缓存并重新识别：{reason}", level="INFO")
                return self.restore_video_copywriting_clip_result_from_historical_project(
                    video_path,
                    task_id,
                    clip_index,
                    target=target,
                )
            if target is not None:
                target["local_video_text_path"] = str(output_path)
                target["video_bucket_text_path"] = str(output_path)
                target["video_bucket_text"] = str(cleaned or "").strip()
                target["video_bucket_raw_text"] = str(cleaned or "").strip()
                target["video_bucket_recognition_text"] = str(cleaned or "").strip()
            return cleaned

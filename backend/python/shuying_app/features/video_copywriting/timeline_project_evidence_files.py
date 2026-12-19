# -*- coding: utf-8 -*-
"""Project evidence file discovery helpers for video copywriting."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from shuying_app.features.video_copywriting import timeline_project_evidence_config as _config
from shuying_app.features.video_copywriting.result_paths import iter_video_copywriting_result_roots


PROJECT_MANIFEST_SCAN_LIMIT = 800
PROJECT_MANIFEST_SCAN_TIME_BUDGET_SECONDS = 2.5
VIDEO_BUCKET_LIST_SCAN_LIMIT = 80
VIDEO_BUCKET_LIST_SCAN_TIME_BUDGET_SECONDS = 1.0


def _safe_project_name_fragment(text):
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", str(text or "")).strip(" .").lower()
    return text


class VideoCopywritingTimelineProjectEvidenceFilesMixin:
    def resolve_video_copywriting_project_evidence_dir(self, project_evidence_path=""):
        raw_path = str(project_evidence_path or getattr(self, "video_copywriting_project_evidence_path", "") or "").strip()
        if not raw_path:
            return None
        path = Path(raw_path)
        if path.is_file():
            return path.parent
        if path.is_dir():
            return path
        return None

    def read_video_copywriting_project_evidence_text(self, evidence_dir, name):
        if not evidence_dir:
            return ""
        path = Path(evidence_dir) / name
        try:
            if path.exists() and path.is_file():
                return path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return ""
        return ""

    def read_video_copywriting_project_evidence_json(self, evidence_dir, name):
        if not evidence_dir:
            return {}
        path = Path(evidence_dir) / name
        try:
            if path.exists() and path.is_file():
                payload = json.loads(path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
                return payload if isinstance(payload, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}
        return {}

    def resolve_video_copywriting_latest_project_manifest_for_video(self, project_evidence_path="", video_path=""):
        current_dir = self.resolve_video_copywriting_project_evidence_dir(project_evidence_path)
        current_manifest = current_dir / "project_manifest.json" if current_dir else None
        target_video = str(video_path or "").strip()
        if not target_video:
            try:
                target_video = str(self.video_copywriting_video_path.get().strip())
            except Exception:
                target_video = ""
        target_name = Path(target_video).name.lower() if target_video else ""
        try:
            target_resolved = str(Path(target_video).resolve()).lower() if target_video else ""
        except OSError:
            target_resolved = str(target_video).lower()
        target_size = None
        target_mtime_ns = None
        if target_video:
            try:
                target_stat = Path(target_video).resolve().stat()
                target_size = int(target_stat.st_size)
                target_mtime_ns = int(getattr(target_stat, "st_mtime_ns", int(target_stat.st_mtime * 1000000000)))
            except OSError:
                target_size = None
                target_mtime_ns = None
        target_stem = Path(target_video).stem.lower() if target_video else ""
        target_fragments = {
            fragment
            for fragment in (
                target_stem,
                _safe_project_name_fragment(target_stem),
                _safe_project_name_fragment(target_name.rsplit(".", 1)[0] if target_name else ""),
            )
            if fragment
        }

        def manifest_video_matches_target(video):
            if not isinstance(video, dict):
                return False
            source_path = str(video.get("source_path") or video.get("path") or "").strip()
            try:
                source_resolved = str(Path(source_path).resolve()).lower() if source_path else ""
            except OSError:
                source_resolved = source_path.lower()
            if not target_resolved or not source_resolved or source_resolved != target_resolved:
                return False
            if target_size is not None:
                try:
                    cached_size = int(video.get("size") or -1)
                except (TypeError, ValueError):
                    cached_size = -1
                if cached_size != int(target_size):
                    return False
            if target_mtime_ns is not None:
                try:
                    cached_mtime_ns = int(video.get("mtime_ns") or -1)
                except (TypeError, ValueError):
                    cached_mtime_ns = -1
                if cached_mtime_ns != int(target_mtime_ns):
                    return False
            return True

        if current_manifest and current_manifest.exists():
            if not target_name and not target_resolved:
                return str(current_manifest)
            try:
                payload = json.loads(current_manifest.read_text(encoding="utf-8-sig", errors="replace") or "{}")
                video = payload.get("video") if isinstance(payload.get("video"), dict) else {}
                if manifest_video_matches_target(video):
                    evidence_dir = current_manifest.parent
                    if (evidence_dir / "final_story_track.json").exists() and (evidence_dir / "writing_event_track.json").exists():
                        return str(current_manifest)
            except (OSError, json.JSONDecodeError):
                pass
        if not target_name and not target_resolved:
            return str(current_manifest or project_evidence_path or "").strip()
        roots = []
        seen_roots = set()
        for root in iter_video_copywriting_result_roots(base_dir=_config.BASE_DIR, create=False):
            try:
                resolved = str(root.resolve()).lower()
            except OSError:
                resolved = str(root).lower()
            if resolved not in seen_roots and root.exists():
                seen_roots.add(resolved)
                roots.append(root)
        root_signature = []
        for root in roots:
            try:
                root_signature.append((str(root.resolve()).lower(), root.stat().st_mtime_ns))
            except OSError:
                root_signature.append((str(root).lower(), 0))
        lookup_cache = getattr(self, "_video_copywriting_project_manifest_lookup_cache", None)
        if not isinstance(lookup_cache, dict):
            lookup_cache = {}
            self._video_copywriting_project_manifest_lookup_cache = lookup_cache
        lookup_key = (target_resolved, target_name, tuple(root_signature))
        cached_lookup = lookup_cache.get(lookup_key)
        if cached_lookup:
            cached_path = Path(str(cached_lookup))
            if cached_path.exists() and cached_path.is_file():
                return str(cached_path)
        manifests = []

        def add_manifest(path):
            if path and path.exists() and path.is_file():
                manifests.append(path)

        for root in roots:
            if target_fragments:
                try:
                    for child in root.iterdir():
                        try:
                            if not child.is_dir():
                                continue
                        except OSError:
                            continue
                        child_name = child.name.lower()
                        if any(fragment in child_name for fragment in target_fragments):
                            add_manifest(child / "evidence" / "project_manifest.json")
                except OSError:
                    continue

        if not manifests:
            scan_started = time.monotonic()
            broad_candidates = []
            for root in roots:
                try:
                    for manifest_path in root.glob("*/evidence/project_manifest.json"):
                        try:
                            broad_candidates.append((manifest_path.stat().st_mtime, manifest_path))
                        except OSError:
                            continue
                        if len(broad_candidates) >= PROJECT_MANIFEST_SCAN_LIMIT:
                            break
                        if time.monotonic() - scan_started > PROJECT_MANIFEST_SCAN_TIME_BUDGET_SECONDS:
                            break
                except OSError:
                    continue
                if len(broad_candidates) >= PROJECT_MANIFEST_SCAN_LIMIT:
                    break
                if time.monotonic() - scan_started > PROJECT_MANIFEST_SCAN_TIME_BUDGET_SECONDS:
                    break
            broad_candidates.sort(key=lambda item: item[0], reverse=True)
            manifests = [item[1] for item in broad_candidates[:PROJECT_MANIFEST_SCAN_LIMIT]]
        else:
            try:
                manifests = sorted(set(manifests), key=lambda path: path.stat().st_mtime, reverse=True)
            except OSError:
                manifests = list(dict.fromkeys(manifests))
        matched = []
        for index, manifest_path in enumerate(manifests[:PROJECT_MANIFEST_SCAN_LIMIT]):
            if index and index % 80 == 0:
                time.sleep(0.001)
            try:
                payload = json.loads(manifest_path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
            except (OSError, json.JSONDecodeError):
                continue
            video = payload.get("video") if isinstance(payload.get("video"), dict) else {}
            if not manifest_video_matches_target(video):
                continue
            evidence_dir = manifest_path.parent
            if not ((evidence_dir / "final_story_track.json").exists() and (evidence_dir / "writing_event_track.json").exists()):
                continue
            try:
                matched.append((manifest_path.stat().st_mtime, manifest_path))
            except OSError:
                continue
        if not matched:
            return ""
        matched.sort(key=lambda item: item[0], reverse=True)
        latest = matched[0][1]
        if current_manifest and current_manifest.exists():
            try:
                if latest.stat().st_mtime <= current_manifest.stat().st_mtime:
                    return str(current_manifest)
            except OSError:
                pass
        lookup_cache[lookup_key] = str(latest)
        return str(latest)

    def build_video_copywriting_story_bucket_meta_by_text_path(self, evidence_dir):
        story_manifest = self.read_video_copywriting_project_evidence_json(evidence_dir, "story_buckets_manifest.json")
        buckets = story_manifest.get("buckets") if isinstance(story_manifest.get("buckets"), list) else []
        meta_by_path = {}
        for bucket in buckets:
            if not isinstance(bucket, dict):
                continue
            txt = str(bucket.get("txt") or "").strip()
            if not txt:
                continue
            txt_path = Path(txt)
            try:
                key = str(txt_path.resolve()).lower()
            except OSError:
                key = str(txt_path).lower()
            time_range = bucket.get("time_range") if isinstance(bucket.get("time_range"), dict) else {}
            try:
                start = float(time_range.get("start", 0.0) or 0.0)
                end = float(time_range.get("end", start) or start)
            except (TypeError, ValueError):
                start, end = 0.0, 0.0
            meta_by_path[key] = {
                "clip_id": int(bucket.get("clip_id", 0) or 0),
                "item": {
                    "index": int(bucket.get("clip_id", 0) or 0),
                    "kind": "story_bucket",
                    "clip": {
                        "kind": "story_bucket",
                        "start_time": start,
                        "end_time": max(end, start),
                    },
                },
            }
        return meta_by_path

    def build_video_copywriting_project_sidecar_subtitles(self, evidence_dir):
        manifest = self.read_video_copywriting_project_evidence_json(evidence_dir, "project_manifest.json")
        video = manifest.get("video") if isinstance(manifest.get("video"), dict) else {}
        source_path = str(video.get("source_path") or "").strip()
        if not source_path:
            return []
        try:
            segments, _path = self.load_video_copywriting_sidecar_srt_segments(source_path)
        except Exception:
            return []
        return segments or []

    def iter_video_copywriting_jiying_video_bucket_text_paths(self, evidence_dir):
        evidence_dir = Path(evidence_dir) if evidence_dir else None
        if not evidence_dir:
            return []
        list_paths = []
        manifest_path = evidence_dir / "project_manifest.json"
        if manifest_path.exists() and manifest_path.is_file():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
            except (OSError, json.JSONDecodeError):
                manifest = {}
            configured_list = ""
            if isinstance(manifest, dict):
                paths = manifest.get("paths") if isinstance(manifest.get("paths"), dict) else {}
                configured_list = str(paths.get("video_bucket_list") or "").strip()
            if configured_list:
                configured_path = Path(configured_list)
                if configured_path.exists() and configured_path.is_file():
                    list_paths.append(configured_path)
        story_manifest_path = evidence_dir / "story_buckets_manifest.json"
        if story_manifest_path.exists() and story_manifest_path.is_file():
            try:
                story_manifest = json.loads(story_manifest_path.read_text(encoding="utf-8-sig", errors="replace") or "{}")
            except (OSError, json.JSONDecodeError):
                story_manifest = {}
            configured_list = ""
            if isinstance(story_manifest, dict):
                configured_list = str(story_manifest.get("video_bucket_list") or "").strip()
            if configured_list:
                configured_path = Path(configured_list)
                if configured_path.exists() and configured_path.is_file():
                    list_paths.append(configured_path)
        for root in (evidence_dir, evidence_dir.parent):
            if not root:
                continue
            root = Path(root)
            direct = root / "videoBucketList.json"
            if direct.exists() and direct.is_file():
                list_paths.append(direct)
        if not list_paths:
            scan_started = time.monotonic()
            for root in (evidence_dir, evidence_dir.parent):
                if not root:
                    continue
                root = Path(root)
                try:
                    for list_path in root.glob("**/videoBucketList.json"):
                        list_paths.append(list_path)
                        if len(list_paths) >= VIDEO_BUCKET_LIST_SCAN_LIMIT:
                            break
                        if time.monotonic() - scan_started > VIDEO_BUCKET_LIST_SCAN_TIME_BUDGET_SECONDS:
                            break
                except OSError:
                    pass
                if len(list_paths) >= VIDEO_BUCKET_LIST_SCAN_LIMIT:
                    break
                if time.monotonic() - scan_started > VIDEO_BUCKET_LIST_SCAN_TIME_BUDGET_SECONDS:
                    break

        candidates = []
        seen_lists = set()
        seen_files = set()
        for list_path in list_paths:
            try:
                resolved_list = str(list_path.resolve()).lower()
            except OSError:
                resolved_list = str(list_path).lower()
            if resolved_list in seen_lists:
                continue
            seen_lists.add(resolved_list)
            try:
                payload = json.loads(list_path.read_text(encoding="utf-8-sig", errors="replace") or "[]")
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(payload, dict):
                payload = [payload]
            if not isinstance(payload, list):
                continue
            base = list_path.parent
            for group in payload:
                if not isinstance(group, dict):
                    continue
                for offset, entry in enumerate(group.get("videoList") or []):
                    if not isinstance(entry, dict):
                        continue
                    txt = str(entry.get("txt") or "").strip()
                    if not txt:
                        continue
                    txt_path = Path(txt)
                    if not txt_path.is_absolute():
                        path_candidates = [base / txt_path]
                        try:
                            path_candidates.append(base.parent / txt_path)
                        except Exception:
                            pass
                        txt_path = next((candidate for candidate in path_candidates if candidate.exists()), path_candidates[0])
                    try:
                        resolved_file = str(txt_path.resolve()).lower()
                    except OSError:
                        resolved_file = str(txt_path).lower()
                    if resolved_file in seen_files:
                        continue
                    seen_files.add(resolved_file)
                    candidates.append((offset, txt_path))
        return sorted(candidates, key=lambda item: (item[0], str(item[1])))

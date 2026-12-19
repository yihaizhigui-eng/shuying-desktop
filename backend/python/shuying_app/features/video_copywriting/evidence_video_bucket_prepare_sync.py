# -*- coding: utf-8 -*-
"""Bucket sync helpers for video bucket evidence preparation."""

from __future__ import annotations

import json
import concurrent.futures
from pathlib import Path

from shuying_app.features.video_copywriting.evidence_video_bucket_prepare_config import (
    format_bucket_proxy_error_summary,
    get_video_copywriting_bucket_upload_workers,
    get_tos_module,
    redact_ai_secret,
    save_bucket_proxy_settings,
)
from shuying_app.features.video_copywriting.evidence_video_bucket_prepare_keys import (
    VideoCopywritingEvidenceVideoBucketKeysMixin,
)


class VideoCopywritingEvidenceVideoBucketSyncMixin(VideoCopywritingEvidenceVideoBucketKeysMixin):
    def sync_video_copywriting_video_bucket_sidecars_to_bucket(self, video_path, clip_payloads, task_id=None):
        settings = self.get_bucket_proxy_effective_settings()
        list_path = self.write_video_copywriting_video_bucket_sidecars(video_path, clip_payloads)
        if not list_path:
            return None
        if not settings:
            return list_path
        if get_tos_module() is None:
            self.append_backend_log("标准三层 videoBucket txt 未同步桶：当前环境未安装 tos SDK，本地证据继续可用。", level="WARN")
            return list_path
        client, resolved_settings, probe_error = self.resolve_bucket_proxy_tos_client_with_retry(
            settings,
            task_id=task_id,
        )
        if client is None or resolved_settings is None:
            summary = format_bucket_proxy_error_summary(probe_error)
            self.append_backend_log(
                f"标准三层 videoBucket txt 未同步桶：桶代理预检失败，{redact_ai_secret(summary)[:140]}。本地证据继续可用。",
                level="WARN",
            )
            return list_path
        if resolved_settings != settings:
            try:
                self.bucket_proxy_settings = save_bucket_proxy_settings(resolved_settings)
            except OSError:
                self.bucket_proxy_settings = resolved_settings

        active_settings = resolved_settings or settings
        bucket_name = str(active_settings.get("bucket_name") or "").strip()
        prefix = self.build_video_copywriting_bucket_prefix(video_path)
        uploaded = 0
        failed = 0
        payloads = [item for item in (clip_payloads or []) if isinstance(item, dict)]
        total = len(payloads)
        def upload_one(item):
            if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
                return {"item": item, "status": "cancelled"}
            text_path = str(item.get("local_video_text_path") or "").strip()
            if not text_path:
                local_video_path = str(item.get("bucket_video_local_path") or item.get("local_video_path") or "").strip()
                text_path = str(Path(local_video_path).with_suffix(".txt")) if local_video_path else ""
            if not text_path or not Path(text_path).exists():
                return {"item": item, "status": "failed", "error": "txt missing"}
            text_key = self.build_video_copywriting_video_bucket_sidecar_object_key(
                video_path,
                item,
                prefix,
                suffix=".txt",
            )
            if not text_key:
                return {"item": item, "status": "failed", "error": "txt key missing"}
            try:
                text_url = self.upload_bucket_proxy_file_with_retry(
                    client,
                    bucket_name,
                    text_key,
                    Path(text_path),
                    "text/plain; charset=utf-8",
                    task_id=task_id,
                )
            except Exception as upload_error:
                return {
                    "item": item,
                    "status": "failed",
                    "path": text_path,
                    "error": redact_ai_secret(str(upload_error))[:120],
                }
            return {"item": item, "status": "uploaded", "key": text_key, "url": text_url}

        workers = get_video_copywriting_bucket_upload_workers(total, limit=4)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(upload_one, item): item for item in payloads}
            for future in concurrent.futures.as_completed(futures):
                if task_id is not None and task_id != getattr(self, "video_copywriting_task_id", None):
                    for pending in futures:
                        pending.cancel()
                    return list_path
                item = futures[future]
                try:
                    result = future.result()
                except Exception as upload_error:
                    result = {"item": item, "status": "failed", "error": redact_ai_secret(str(upload_error))[:120]}
                if str(result.get("status") or "") == "uploaded":
                    target = result.get("item") if isinstance(result.get("item"), dict) else item
                    target["bucket_text_key"] = str(result.get("key") or "")
                    target["bucket_text_url"] = str(result.get("url") or "")
                    target["video_bucket_txt_url"] = str(result.get("url") or "")
                    uploaded += 1
                else:
                    failed += 1
                    if str(result.get("error") or "").strip() and str(result.get("error")) != "txt missing":
                        text_path = str(result.get("path") or "")
                        name = Path(text_path).name if text_path else "txt"
                        self.append_backend_log(
                            f"标准三层 txt 上传失败：{name} | {redact_ai_secret(str(result.get('error') or 'unknown'))[:120]}",
                            level="WARN",
                        )
                if uploaded + failed == total or (uploaded + failed) % 8 == 0:
                    done = uploaded + failed
                    self.append_video_copywriting_backend_progress(
                        "桶同步txt",
                        getattr(self, "backend_live_progress_target_ratio", 0.0),
                        f"正在同步同名txt {done}/{total} | 成功 {uploaded} | 失败 {failed}",
                        task_id=task_id,
                        force=done == total,
                        task_key="video-bucket-txt-sync",
                    )
        if total == 0:
            self.append_video_copywriting_backend_progress(
                "桶同步txt",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                "没有可同步的同名txt，本地证据继续可用",
                task_id=task_id,
                force=True,
                task_key="video-bucket-txt-sync",
            )
        elif uploaded or failed:
            self.append_video_copywriting_backend_progress(
                "桶同步txt",
                getattr(self, "backend_live_progress_target_ratio", 0.0),
                f"同名txt同步完成 {uploaded}/{total} | 失败 {failed}",
                task_id=task_id,
                force=True,
                task_key="video-bucket-txt-sync",
            )

        refreshed_list_path = self.write_video_copywriting_video_bucket_sidecars(video_path, payloads) or list_path
        try:
            list_payload = json.loads(Path(refreshed_list_path).read_text(encoding="utf-8", errors="replace") or "[]")
        except (OSError, json.JSONDecodeError):
            list_payload = []
        list_key = self.build_video_copywriting_video_bucket_list_object_key(video_path, payloads, prefix)
        if list_payload and list_key:
            try:
                list_url = self.upload_bucket_proxy_json_with_retry(
                    client,
                    bucket_name,
                    list_key,
                    list_payload,
                    task_id=task_id,
                )
                for item in payloads:
                    item["bucket_video_list_key"] = list_key
                    item["bucket_video_list_url"] = list_url
                    item["video_bucket_list_url"] = list_url
                self.append_backend_log(
                    f"标准三层 videoBucket txt/list 已同步桶：txt {uploaded}/{total}，list {list_key}"
                )
            except Exception as list_error:
                failed += 1
                self.append_backend_log(
                    f"videoBucketList 同步桶失败，本地证据继续可用：{redact_ai_secret(str(list_error))[:140]}",
                    level="WARN",
                )
        elif failed:
            self.append_backend_log(f"标准三层 txt 同步桶部分失败：成功 {uploaded}/{total}。", level="WARN")
        return refreshed_list_path

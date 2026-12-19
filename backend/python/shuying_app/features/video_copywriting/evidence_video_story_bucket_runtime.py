# -*- coding: utf-8 -*-
"""Story-bucket video evidence upload runtime."""

from __future__ import annotations

import concurrent.futures
import os
import threading
import time
from pathlib import Path

from . import evidence_video_story_bucket_config as cfg


def _is_smooth_local_evidence_mode():
    mode = os.environ.get("SHUYING_LOCAL_EVIDENCE_PIPELINE", "").strip().lower()
    return mode in {"stagger", "smooth", "safe"}


def _get_story_bucket_video_plan(self, total, limit=6):
    encoder = ""
    try:
        ffmpeg = cfg.get_ffmpeg_path()
        candidates = self.get_video_copywriting_story_bucket_video_encoder_candidates(ffmpeg)
        encoder = str(candidates[0] if candidates else "")
    except Exception:
        encoder = ""
    try:
        plan = self.get_video_copywriting_story_bucket_video_pipeline_plan(
            total_items=total,
            encoder=encoder,
        )
    except Exception:
        try:
            from shuying_app.workers.resource_planner_resources import (
                get_video_copywriting_story_bucket_video_pipeline_plan,
            )

            plan = get_video_copywriting_story_bucket_video_pipeline_plan(
                total,
                encoder=encoder,
                limit=limit,
            )
        except Exception:
            plan = {}
    fallback_workers = cfg.get_video_copywriting_bucket_upload_workers(total, limit=limit)
    workers = int(plan.get("workers") or fallback_workers or 1)
    plan["workers"] = max(1, min(workers, max(1, int(limit or 6)), max(1, int(total or 1))))
    plan["transcode_workers"] = max(1, min(int(plan.get("transcode_workers") or 1), plan["workers"]))
    plan.setdefault("ffmpeg_threads", 2)
    plan["encoder"] = encoder or "auto"
    if not _is_smooth_local_evidence_mode():
        return plan
    smooth_workers = self.get_video_copywriting_env_int(
        "SHUYING_STORY_BUCKET_VIDEO_SMOOTH_WORKERS",
        1,
        1,
        max(1, min(int(limit or 6), 2)),
    )
    plan["workers"] = max(1, min(int(plan.get("workers") or 1), smooth_workers))
    plan["transcode_workers"] = max(1, min(int(plan.get("transcode_workers") or 1), plan["workers"]))
    return plan


def _get_story_bucket_video_workers(self, total, limit=6):
    return int(_get_story_bucket_video_plan(self, total, limit=limit).get("workers") or 1)


def prepare_video_copywriting_story_bucket_video_evidence(
    self,
    video_path,
    clip_payloads,
    client,
    bucket_name,
    active_settings,
    prefix,
    bucket_cache,
    bucket_cache_path,
    task_id,
    selected_model=None,
):
    if not self.should_enable_video_copywriting_story_bucket_video_urls(task_id):
        return {"ready": 0, "uploaded": 0, "reused": 0, "failed": 0, "total": 0}
    story_items = [
        item
        for item in clip_payloads or []
        if isinstance(item, dict) and self.get_video_copywriting_unit_kind(item) == "story_bucket"
    ]
    if not story_items:
        return {"ready": 0, "uploaded": 0, "reused": 0, "failed": 0, "total": 0}
    if not selected_model:
        return {"ready": 0, "uploaded": 0, "reused": 0, "failed": 0, "total": len(story_items)}
    video_cache = bucket_cache.setdefault("videos", {})
    total = len(story_items)
    pipeline_plan = _get_story_bucket_video_plan(self, total, limit=6)
    workers = int(pipeline_plan.get("workers") or 1)
    transcode_workers = int(pipeline_plan.get("transcode_workers") or 1)
    transcode_gate = threading.BoundedSemaphore(max(1, transcode_workers))
    self.append_video_copywriting_backend_progress(
        "桶视频证据",
        getattr(self, "backend_live_progress_target_ratio", 0.0),
        f"正在准备剧情桶视频 0/{total} | 总并发 {workers} | 切片 {transcode_workers} | FFmpeg线程 {pipeline_plan.get('ffmpeg_threads')} | GPU {pipeline_plan.get('gpu_vendor', 'auto')}/{pipeline_plan.get('gpu_tier', 'auto')} | CPU {pipeline_plan.get('cpu_vendor', 'auto')}/{pipeline_plan.get('cpu_tier', 'auto')}",
        task_id=task_id,
        force=True,
        task_key="bucket-story-video-upload",
    )

    def prepare_one(item):
        if task_id != getattr(self, "video_copywriting_task_id", None):
            return {"item": item, "status": "cancelled"}
        local_path, key, start, end = self.build_video_copywriting_story_bucket_video_paths(video_path, item, prefix)
        expected_duration = max(end - start, 0.05)
        cached = video_cache.get(key)
        cached_key = self.get_video_copywriting_bucket_cache_entry_key(cached, key)
        if cached_key and self.is_video_copywriting_story_bucket_video_cache_entry_ready(cached, local_path, expected_duration):
            try:
                url = self.presign_bucket_proxy_object_with_retry(client, bucket_name, cached_key, task_id=task_id)
            except Exception:
                url = ""
            if url:
                return {
                    "item": item,
                    "status": "reused",
                    "key": cached_key,
                    "cache_lookup_key": key,
                    "url": url,
                    "local_path": str((cached or {}).get("local_path") or local_path or ""),
                }
        elif cached_key:
            video_cache.pop(key, None)
        prepared_path = None
        try:
            if self.is_video_copywriting_story_bucket_video_file_ready(local_path, expected_duration):
                prepared_path = local_path
        except OSError:
            prepared_path = None
        if not prepared_path:
            transcode_gate.acquire()
            try:
                prepared_path = self.prepare_video_copywriting_story_bucket_local_video_file(video_path, item, prefix, task_id)
            finally:
                transcode_gate.release()
        if not prepared_path:
            return {"item": item, "status": "failed", "key": key, "error": "local video slice unavailable"}
        try:
            reused_url = self.run_bucket_proxy_operation_with_retry(
                "复用桶视频",
                lambda: self.try_reuse_bucket_proxy_object(client, bucket_name, key),
                task_id=task_id,
            )
        except Exception:
            reused_url = ""
        if reused_url:
            return {
                "item": item,
                "status": "remote_reused",
                "key": key,
                "cache_lookup_key": key,
                "url": reused_url,
                "local_path": str(prepared_path),
            }
        try:
            url = self.upload_bucket_proxy_file_with_retry(
                client,
                bucket_name,
                key,
                prepared_path,
                cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE,
                task_id,
            )
        except Exception as error:
            return {"item": item, "status": "failed", "key": key, "local_path": str(prepared_path), "error": str(error)}
        return {
            "item": item,
            "status": "uploaded" if url else "failed",
            "key": key,
            "cache_lookup_key": key,
            "url": url,
            "local_path": str(prepared_path),
        }

    done = 0
    uploaded = 0
    reused = 0
    failed = 0

    sample_item = story_items[0]
    sample_result = prepare_one(sample_item)
    done = 1
    sample_status = str((sample_result or {}).get("status") or "")
    sample_url = str((sample_result or {}).get("url") or "").strip()
    sample_key = str((sample_result or {}).get("key") or "").strip()
    sample_lookup_key = str((sample_result or {}).get("cache_lookup_key") or sample_key).strip()
    if sample_url and sample_key:
        sample_ai_url, sample_public_ai_url, sample_public_message = self.resolve_video_copywriting_ai_bucket_video_url(
            sample_url,
            sample_key,
            settings=active_settings,
            validate_public=True,
        )
        sample_target = sample_result.get("item") if isinstance(sample_result.get("item"), dict) else sample_item
        sample_target["bucket_video_key"] = sample_key
        sample_target["bucket_video_url"] = sample_ai_url or sample_url
        sample_target["bucket_video_signed_url"] = sample_url
        sample_target["bucket_video_ai_route"] = "signed_video_url"
        sample_target["bucket_video_public_ai_url"] = False
        sample_target["bucket_video_content_type"] = cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE
        sample_target["bucket_video_cache_version"] = cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION
        sample_local_path = str(sample_result.get("local_path") or "").strip()
        if sample_local_path:
            sample_target["bucket_video_local_path"] = sample_local_path
        sample_entry = self.build_video_copywriting_bucket_cache_entry(
            sample_key,
            sample_url,
            "story_bucket_video",
            {
                "content_type": cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE,
                "cache_version": cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION,
                "local_path": sample_local_path,
            },
        )
        video_cache[sample_key] = sample_entry
        if sample_lookup_key and sample_lookup_key != sample_key:
            video_cache[sample_lookup_key] = dict(sample_entry)
        if sample_status == "reused":
            reused += 1
        elif sample_status == "remote_reused":
            reused += 1
        else:
            uploaded += 1
    else:
        failed += 1
        error_text = cfg.redact_ai_secret(str((sample_result or {}).get("error") or "sample video unavailable"))[:160]
        self.append_backend_log(f"剧情桶视频样本准备失败，已停止当前用户桶识别：{error_text}", level="ERROR")
        self.disable_video_copywriting_story_bucket_video_urls_for_task(task_id, reason=error_text)
        self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
        raise RuntimeError(
            f"客户桶剧情桶视频样本准备失败：{error_text}；"
            "已停止识别，不切换述影服务器、Files API、inline 或本地视频路线。"
        )

    self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
    video_probe_ok, video_probe_message = self.validate_video_copywriting_ai_remote_video_access(
        [sample_item],
        selected_model,
        task_id,
    )
    if not video_probe_ok:
        self.append_backend_log(
            f"剧情桶视频样本预检未通过，剩余视频不再切片上传，已停止当前用户桶识别：{cfg.redact_ai_secret(video_probe_message)[:160]}",
            level="ERROR",
        )
        self.disable_video_copywriting_story_bucket_video_urls_for_task(task_id, reason=video_probe_message)
        self.clear_video_copywriting_story_bucket_video_urls(story_items)
        self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
        raise RuntimeError(
            f"客户桶剧情桶视频样本预检失败：{cfg.redact_ai_secret(video_probe_message)[:160]}；"
            "已停止识别，不切换述影服务器、Files API、inline 或本地视频路线。"
        )

    remaining_story_items = story_items[1:]
    if not remaining_story_items:
        self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
        return {"ready": uploaded + reused, "uploaded": uploaded, "reused": reused, "failed": failed, "total": total}

    pipeline_plan = _get_story_bucket_video_plan(self, len(remaining_story_items), limit=6)
    workers = int(pipeline_plan.get("workers") or 1)
    self.append_backend_log(
        "剩余剧情桶视频准备开始："
        f"{len(remaining_story_items)} 个，总并发 {workers}，"
        f"切片 {pipeline_plan.get('transcode_workers')}，FFmpeg线程 {pipeline_plan.get('ffmpeg_threads')}，"
        f"GPU {pipeline_plan.get('gpu_vendor', 'auto')}/{pipeline_plan.get('gpu_tier', 'auto')}，"
        f"CPU {pipeline_plan.get('cpu_vendor', 'auto')}/{pipeline_plan.get('cpu_tier', 'auto')}。"
    )
    default_idle_timeout = max(
        150,
        min(900, int(float(cfg.VIDEO_COPYWRITING_STORY_BUCKET_MAX_SECONDS or 240) * 2.2) + 90),
    )
    idle_timeout = self.get_video_copywriting_env_int(
        "SHUYING_STORY_BUCKET_VIDEO_UPLOAD_IDLE_TIMEOUT",
        default_idle_timeout,
        45,
        900,
    )
    stage_timeout = self.get_video_copywriting_env_int(
        "SHUYING_STORY_BUCKET_VIDEO_UPLOAD_STAGE_TIMEOUT",
        max(300, min(900, total * 35)),
        120,
        1800,
    )
    # Low-priority customer-safe runs can take much longer near the end.
    # Use the idle guard to catch real stalls; do not cancel a progressing run
    # just because the whole stage crossed a soft elapsed-time estimate.
    stage_timeout_enabled = False
    started_at = time.monotonic()
    last_done_at = started_at
    last_wait_log_at = 0.0
    last_wait_backend_log_at = 0.0
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    futures = {executor.submit(prepare_one, item): item for item in remaining_story_items}
    timed_out = False
    try:
        while futures:
            if task_id != getattr(self, "video_copywriting_task_id", None):
                for pending in futures:
                    pending.cancel()
                timed_out = True
                executor.shutdown(wait=False, cancel_futures=True)
                return {"ready": uploaded + reused, "uploaded": uploaded, "reused": reused, "failed": failed, "total": total}
            now = time.monotonic()
            done_futures, _pending = concurrent.futures.wait(
                tuple(futures.keys()),
                timeout=2.0,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            if not done_futures:
                elapsed = int(now - started_at)
                idle = int(now - last_done_at)
                if now - last_wait_log_at >= 12:
                    last_wait_log_at = now
                    active_count = min(len(futures), workers)
                    wait_detail = f"等待桶视频准备 {done}/{total} | 剩余 {len(futures)} | 并发 {active_count}/{workers} | 已等 {elapsed}s | 空闲 {idle}s"
                    self.append_video_copywriting_backend_progress(
                        "桶视频证据",
                        getattr(self, "backend_live_progress_target_ratio", 0.0),
                        wait_detail,
                        task_id=task_id,
                        force=True,
                        task_key="bucket-story-video-upload-wait",
                    )
                    if now - last_wait_backend_log_at >= 30:
                        last_wait_backend_log_at = now
                        self.append_backend_log(wait_detail)
                if idle >= idle_timeout or (stage_timeout_enabled and elapsed >= stage_timeout):
                    reason = (
                        f"桶视频准备等待超时：已完成 {done}/{total}，空闲 {idle}s，总耗时 {elapsed}s"
                    )
                    self.append_backend_log(
                        f"{reason}。已停止当前用户桶识别，不切换其他媒体路线。",
                        level="ERROR",
                    )
                    self.disable_video_copywriting_story_bucket_video_urls_for_task(task_id, reason=reason)
                    self.clear_video_copywriting_story_bucket_video_urls(story_items)
                    for pending in futures:
                        pending.cancel()
                    timed_out = True
                    break
                continue
            for future in done_futures:
                item = futures[future]
                futures.pop(future, None)
                done += 1
                last_done_at = time.monotonic()
                try:
                    result = future.result()
                except Exception as error:
                    result = {"item": item, "status": "failed", "error": str(error)}
                status = str(result.get("status") or "")
                url = str(result.get("url") or "").strip()
                key = str(result.get("key") or "").strip()
                lookup_key = str(result.get("cache_lookup_key") or key).strip()
                target = result.get("item") if isinstance(result.get("item"), dict) else item
                local_path = str(result.get("local_path") or "").strip()
                if local_path and isinstance(target, dict):
                    target["local_video_path"] = local_path
                    target["bucket_video_local_path"] = local_path
                    target["local_video_available"] = True
                    target.setdefault("local_video_text_path", str(Path(local_path).with_suffix(".txt")))
                if url and key:
                    ai_url, public_ai_url, _public_message = self.resolve_video_copywriting_ai_bucket_video_url(
                        url,
                        key,
                        settings=active_settings,
                        validate_public=False,
                    )
                    target["bucket_video_key"] = key
                    target["bucket_video_url"] = ai_url or url
                    target["bucket_video_signed_url"] = url
                    target["bucket_video_ai_route"] = "signed_video_url"
                    target["bucket_video_public_ai_url"] = False
                    target["bucket_video_content_type"] = cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE
                    target["bucket_video_cache_version"] = cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION
                    if local_path:
                        target["bucket_video_local_path"] = local_path
                    cache_entry = self.build_video_copywriting_bucket_cache_entry(
                        key,
                        url,
                        "story_bucket_video",
                        {
                            "content_type": cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CONTENT_TYPE,
                            "cache_version": cfg.VIDEO_COPYWRITING_STORY_BUCKET_VIDEO_CACHE_VERSION,
                            "local_path": local_path,
                        },
                    )
                    video_cache[key] = cache_entry
                    if lookup_key and lookup_key != key:
                        video_cache[lookup_key] = dict(cache_entry)
                    if status in {"reused", "remote_reused"}:
                        reused += 1
                    else:
                        uploaded += 1
                else:
                    failed += 1
                    error_text = cfg.redact_ai_secret(str(result.get("error") or "unknown"))[:160]
                    self.append_backend_log(f"剧情桶视频证据准备失败，当前用户桶识别将停止：{error_text}", level="ERROR")
                if done == total or done % 2 == 0:
                    progress_detail = f"正在准备剧情桶视频 {done}/{total} | 上传 {uploaded} | 秒传复用 {reused} | 失败 {failed}"
                    self.append_video_copywriting_backend_progress(
                        "桶视频证据",
                        getattr(self, "backend_live_progress_target_ratio", 0.0),
                        progress_detail,
                        task_id=task_id,
                        force=done == total,
                        task_key="bucket-story-video-upload",
                    )
                    self.append_backend_log(progress_detail)
                if done and done % 6 == 0:
                    self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
    finally:
        executor.shutdown(wait=not timed_out, cancel_futures=True)
    self.save_video_copywriting_bucket_cache(bucket_cache_path, active_settings, prefix, bucket_cache)
    ready = uploaded + reused
    if ready != total or failed:
        raise RuntimeError(
            f"客户桶剧情桶视频未完整准备：就绪 {ready}/{total}，失败 {failed}；"
            "已停止识别，不切换述影服务器、Files API、inline 或本地视频路线。"
        )
    if ready > 0:
        self.append_backend_log(f"剧情桶视频证据已就绪：{ready}/{total}，将先做AI端视频URL预检，通过后用于加速识别。")
    return {"ready": ready, "uploaded": uploaded, "reused": reused, "failed": failed, "total": total}

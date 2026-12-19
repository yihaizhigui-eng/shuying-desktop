# -*- coding: utf-8 -*-
"""Scene-detection flow using Jiying modelApi with local fallbacks."""

from __future__ import annotations

import os

from .scene_jiying_modelapi_runtime import (
    get_video_evidence_engine_route,
    mark_jiying_modelapi_temporarily_unhealthy_compat,
)


def get_jiying_scene_cut_timeout(duration):
    raw = os.environ.get("SHUYING_JIYING_SCENE_CUT_TIMEOUT", "").strip()
    if raw:
        try:
            return max(120.0, min(1800.0, float(raw)))
        except (TypeError, ValueError):
            pass
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value >= 900:
        return 180.0
    return max(180.0, min(300.0, duration_value * 0.10 + 120.0))


def get_jiying_scene_cut_idle_timeout(duration):
    raw = os.environ.get("SHUYING_JIYING_SCENE_CUT_IDLE_TIMEOUT", "").strip()
    if raw:
        try:
            return max(15.0, min(300.0, float(raw)))
        except (TypeError, ValueError):
            pass
    duration_value = max(float(duration or 0.0), 0.0)
    if duration_value >= 600:
        return 75.0
    return max(45.0, min(60.0, duration_value * 0.08 + 35.0))


def should_skip_jiying_scene_cut_for_long_video(duration):
    if os.environ.get("SHUYING_ENABLE_LONG_JIYING_SCENE_CUT", "").strip().lower() in {"1", "true", "yes", "on"}:
        return False
    try:
        long_limit = max(900.0, float(os.environ.get("SHUYING_JIYING_SCENE_CUT_LONG_VIDEO_LIMIT", "900") or 900.0))
    except (TypeError, ValueError):
        long_limit = 900.0
    try:
        duration_value = max(float(duration or 0.0), 0.0)
    except (TypeError, ValueError):
        duration_value = 0.0
    return duration_value >= long_limit


def should_probe_dense_scene_fallback(duration, scenes):
    try:
        duration_value = max(float(duration or 0.0), 0.0)
    except (TypeError, ValueError):
        return False
    if duration_value <= 12.0 or duration_value > 180.0:
        return False
    scene_count = len(scenes or [])
    minimum_dense_count = max(4, int(duration_value / 3.0))
    return scene_count < minimum_dense_count


def strengthen_video_copywriting_short_scene_density(self, video_path, duration, task_id, scenes, source):
    if not should_probe_dense_scene_fallback(duration, scenes):
        return scenes, source
    try:
        ffmpeg_scenes = self.detect_video_copywriting_scenes_with_ffmpeg(video_path, duration, task_id)
        ffmpeg_scenes = self.normalize_video_copywriting_scenes(ffmpeg_scenes, duration)
    except Exception as error:
        self.append_backend_log(
            f"短片稀疏分镜补强失败，继续使用原完整结果：{str(error)[:160]}",
            level="WARN",
        )
        return scenes, source
    if len(ffmpeg_scenes) <= len(scenes or []):
        return scenes, source
    self.append_backend_log(
        f"短片分镜密度补强：原分镜 {len(scenes or [])} 段 -> FFmpeg 极致分镜 {len(ffmpeg_scenes)} 段，保留更完整镜头边界。"
    )
    return ffmpeg_scenes, "内置 ffmpeg 极致分镜补强（短片稀疏分镜替换）"


def detect_video_copywriting_scenes_with_jiying_modelapi(self, video_path, duration, task_id):
    alias_path, alias_label = self.prepare_jiying_modelapi_input_path(video_path, task_id=task_id)
    timeout = get_jiying_scene_cut_timeout(duration)
    idle_timeout = get_jiying_scene_cut_idle_timeout(duration)
    self.append_backend_log(f"场景检测引擎：述影 modelApi scene-cut | {alias_label or '原始路径'}")
    self.append_video_copywriting_backend_progress(
        "检测场景切换点",
        0.065,
        f"述影 modelApi scene-cut 已启动 | {alias_label or '原始路径'}",
        task_id=task_id,
        force=True,
        task_key="jiying-modelapi-scene-cut",
    )
    result = self.run_jiying_modelapi_request(
        "scene-cut",
        {"file_path": str(alias_path)},
        task_id=task_id,
        timeout=timeout,
        idle_timeout=idle_timeout,
        progress_stage="检测场景切换点",
    )
    raw_scenes = result.get("scenes") if isinstance(result, dict) else []
    scenes = self.normalize_video_copywriting_scenes(raw_scenes, duration)
    backend = str((result or {}).get("backend") or "modelApi").strip()
    if not scenes:
        raise RuntimeError("述影 modelApi scene-cut 未返回有效镜头")
    self.append_video_copywriting_backend_progress(
        "检测场景切换点",
        0.18,
        f"述影 modelApi scene-cut 完成 | backend={backend} | 镜头片段 {len(scenes)}",
        task_id=task_id,
        force=True,
        task_key="jiying-modelapi-scene-cut",
    )
    return scenes, f"述影 modelApi scene-cut({backend})"


def detect_video_copywriting_scenes(self, video_path, duration, task_id):
    cached = self.load_video_copywriting_scene_cache(video_path, duration)
    if cached:
        scenes, source, cache_path = cached
        strengthened_scenes, strengthened_source = strengthen_video_copywriting_short_scene_density(
            self,
            video_path,
            duration,
            task_id,
            scenes,
            source,
        )
        if len(strengthened_scenes or []) > len(scenes or []):
            scenes, source = strengthened_scenes, strengthened_source
            self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
        self.append_backend_log(f"场景检测缓存命中：{len(scenes)} 个镜头片段")
        self.append_video_copywriting_backend_progress(
            "检测场景切换点",
            0.18,
            f"使用本地缓存完成 | 镜头片段 {len(scenes)} | {cache_path.name}",
            task_id=task_id,
            force=True,
        )
        return scenes, source
    engine_route = get_video_evidence_engine_route(self, op="scene-cut", local_available=True)
    prefer_local_engine = engine_route in {"local-first", "local-only"}
    self.append_backend_log(f"场景证据引擎路由：{engine_route}（失败时保留完整回退链）")
    if (
        not prefer_local_engine
        and self.should_use_jiying_modelapi()
        and should_skip_jiying_scene_cut_for_long_video(duration)
    ):
        self.append_backend_log(
            "长片已跳过述影 modelApi scene-cut：当前环境该步骤对长片连续超时，直接进入本地低占用分镜，避免空等影响电脑。"
        )
        self.append_video_copywriting_backend_progress(
            "检测场景切换点",
            0.10,
            "长片已跳过易超时 scene-cut，直接进入本地分镜",
            task_id=task_id,
            force=True,
            task_key="jiying-modelapi-scene-cut-skip",
        )
    elif not prefer_local_engine and self.should_use_jiying_modelapi():
        try:
            scenes, source = self.detect_video_copywriting_scenes_with_jiying_modelapi(video_path, duration, task_id)
            scenes, source = strengthen_video_copywriting_short_scene_density(
                self,
                video_path,
                duration,
                task_id,
                scenes,
                source,
            )
            self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
            return scenes, source
        except Exception as error:
            error_text = str(error)[:180]
            mark_jiying_modelapi_temporarily_unhealthy_compat(self, reason=error_text, op="scene-cut")
            self.append_backend_log(
                f"述影 modelApi scene-cut 超时或失败，改用本地模型分镜继续识别：{error_text}",
                level="ERROR",
            )
            self.append_video_copywriting_backend_progress(
                "检测场景切换点",
                0.10,
                f"述影 scene-cut 未按时返回，已切到本地模型分镜 | {error_text}",
                task_id=task_id,
                force=True,
                level="ERROR",
                task_key="jiying-modelapi-scene-cut-fallback",
            )
    duration_value = max(float(duration or 0.0), 0.0)
    try:
        long_transnet_limit = max(900.0, float(os.environ.get("SHUYING_TRANSNETV2_LONG_VIDEO_LIMIT", "1800") or 1800.0))
    except (TypeError, ValueError):
        long_transnet_limit = 1800.0
    enable_long_transnet = os.environ.get("SHUYING_ENABLE_LONG_TRANSNETV2_SCENE", "").strip().lower() in {"1", "true", "yes", "on"}
    skip_long_transnet = duration_value >= long_transnet_limit and not enable_long_transnet
    if skip_long_transnet:
        self.append_backend_log(
            f"长片已跳过 TransNetV2 深度分镜：时长 {duration_value:.1f}s >= {long_transnet_limit:.0f}s，优先改用 ffmpeg 场景检测 + 视觉补切继续识别。"
        )
        self.append_video_copywriting_backend_progress(
            "检测场景切换点",
            0.17,
            "长片已切到 ffmpeg 场景检测，避免深度分镜长时间占用电脑",
            task_id=task_id,
            force=True,
            task_key="long-video-scene-fallback",
        )
        try:
            scenes = self.detect_video_copywriting_scenes_with_ffmpeg(video_path, duration, task_id)
            scenes = self.normalize_video_copywriting_scenes(scenes, duration)
            if scenes:
                scenes, visual_cut_count = self.enhance_video_copywriting_scenes_with_visual_embeddings(video_path, duration, scenes, task_id)
                source = "长片 ffmpeg 场景检测"
                if visual_cut_count:
                    source = f"{source} + 本地视觉特征补切 {visual_cut_count} 个"
                self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
                return scenes, source
        except Exception as error:
            self.append_backend_log(f"长片 ffmpeg 分镜失败，继续回退 PySceneDetect：{str(error)[:180]}", level="ERROR")
    else:
        try:
            transnet_scenes, transnet_source = self.detect_video_copywriting_scenes_with_transnetv2(video_path, duration, task_id)
            transnet_scenes = self.normalize_video_copywriting_scenes(transnet_scenes, duration)
            if transnet_scenes:
                transnet_scenes, transnet_source = strengthen_video_copywriting_short_scene_density(
                    self,
                    video_path,
                    duration,
                    task_id,
                    transnet_scenes,
                    transnet_source,
                )
                scenes, visual_cut_count = self.enhance_video_copywriting_scenes_with_visual_embeddings(video_path, duration, transnet_scenes, task_id)
                source = transnet_source
                if visual_cut_count:
                    source = f"{source} + 本地视觉特征补切 {visual_cut_count} 个"
                self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
                return scenes, source
        except Exception as error:
            error_text = str(error)[:180]
            self.append_backend_log(f"TransNetV2 模型化分镜不可用，回退 PySceneDetect：{error_text}", level="WARN")
            self.append_video_copywriting_backend_progress(
                "本地模型分镜",
                0.17,
                f"TransNetV2 不可用，已回退 PySceneDetect | {error_text}",
                task_id=task_id,
                force=True,
                level="WARN",
                task_key="transnetv2-runtime",
            )
    try:
        scenes, source = self.detect_video_copywriting_scenes_with_scenedetect(video_path, duration, task_id)
        scenes = self.normalize_video_copywriting_scenes(scenes, duration)
        if scenes:
            if len(scenes) <= 1 and float(duration or 0.0) > 18:
                scenes = self.build_video_copywriting_fixed_scenes(duration)
                source = f"{source}（无明显切点，固定补片）"
            scenes, visual_cut_count = self.enhance_video_copywriting_scenes_with_visual_embeddings(video_path, duration, scenes, task_id)
            if visual_cut_count:
                source = f"{source} + 本地视觉特征补切 {visual_cut_count} 个"
            self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
            return scenes, source
    except Exception as error:
        self.append_backend_log(f"PySceneDetect 分镜失败，回退 ffmpeg：{str(error)[:180]}", level="ERROR")
    try:
        scenes = self.detect_video_copywriting_scenes_with_ffmpeg(video_path, duration, task_id)
        scenes = self.normalize_video_copywriting_scenes(scenes, duration)
        if scenes:
            scenes, visual_cut_count = self.enhance_video_copywriting_scenes_with_visual_embeddings(video_path, duration, scenes, task_id)
            source = "内置 ffmpeg 极致分镜"
            if visual_cut_count:
                source = f"{source} + 本地视觉特征补切 {visual_cut_count} 个"
            self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
            return scenes, source
    except Exception:
        pass
    if (
        engine_route == "local-first"
        and self.should_use_jiying_modelapi()
        and not should_skip_jiying_scene_cut_for_long_video(duration)
    ):
        try:
            self.append_backend_log("完整本地分镜链未产出有效结果，回退述影 modelApi scene-cut 补齐场景证据。", level="WARN")
            scenes, source = self.detect_video_copywriting_scenes_with_jiying_modelapi(
                video_path,
                duration,
                task_id,
            )
            scenes, source = strengthen_video_copywriting_short_scene_density(
                self,
                video_path,
                duration,
                task_id,
                scenes,
                source,
            )
            self.save_video_copywriting_scene_cache(video_path, duration, scenes, source)
            return scenes, source
        except Exception as error:
            error_text = str(error)[:180]
            mark_jiying_modelapi_temporarily_unhealthy_compat(
                self,
                reason=error_text,
                op="scene-cut",
            )
            self.append_backend_log(
                f"本地分镜失败后的 modelApi 补偿也未成功，将使用完整固定切片保底：{error_text}",
                level="ERROR",
            )
    return self.build_video_copywriting_fixed_scenes(duration), "内置极致固定切片"


def should_enhance_video_copywriting_scenes(self, duration, scenes):
    duration = max(float(duration or 0.0), 0.0)
    scenes = list(scenes or [])
    if duration < 18:
        return False
    if len(scenes) < max(3, int(duration // 45)):
        return True
    long_scene_threshold = 24.0 if duration <= 900 else 36.0
    return any(float((scene or {}).get("end_time", 0.0) or 0.0) - float((scene or {}).get("start_time", 0.0) or 0.0) > long_scene_threshold for scene in scenes)


def build_video_copywriting_scenes_from_cut_points(self, cut_points, duration):
    duration = max(float(duration or 0.0), 0.0)
    points = [0.0]
    for point in sorted(cut_points or []):
        try:
            point = float(point)
        except (TypeError, ValueError):
            continue
        if 0.25 < point < duration - 0.25 and point - points[-1] >= 0.35:
            points.append(point)
    if duration > points[-1]:
        points.append(duration)
    scenes = []
    for index in range(len(points) - 1):
        start = points[index]
        end = points[index + 1]
        if end - start >= 0.18:
            scenes.append({"start_time": round(start, 3), "end_time": round(end, 3)})
    return scenes

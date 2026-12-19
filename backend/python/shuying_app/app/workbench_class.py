# -*- coding: utf-8 -*-
"""Main Tk workbench class assembly."""

from __future__ import annotations

import os

from .workbench_bootstrap import configure_workbench_dependencies
from .workbench_imports import *

try:
    from . import startup_errors as _startup_errors
except BaseException:
    _startup_errors = None


def _safe_startup_diagnostic_call(name, *args, **kwargs):
    try:
        callback = getattr(_startup_errors, name, None)
        if callable(callback):
            return callback(*args, **kwargs)
    except BaseException:
        # Diagnostics must not prevent the main window from being created.
        pass
    return None


def install_tk_exception_handler(root):
    return _safe_startup_diagnostic_call("install_tk_exception_handler", root)


def write_startup_trace(message):
    return _safe_startup_diagnostic_call("write_startup_trace", message)

configure_workbench_dependencies()


class MovieScriptWorkbench(SkillManagerUIMixin, DataFeedbackUIMixin, DataFeedbackLogicMixin, StyleMemoryMixin, SelectedLogicMixin, WashSimilarityMixin, WashUIStateMixin, WashMovieRatingMixin, WashPipelineMixin, WashActionsMixin, AuthDialogsMixin, AISettingsDialogMixin, ExtractWorkflowMixin, SubtitleTextProcessingMixin, SubtitleDialogueExportMixin, SubtitleInputSettingsMixin, SubtitleRuntimeMixin, SubtitleBatchHistoryMixin, SubtitlePageUIMixin, SubtitleVideoPreviewMixin, DialogueCheckUIMixin, DialogueCheckWorkflowMixin, DialogueCheckAIReviewMixin, ScriptWorkspaceUIMixin, BackendConsoleMixin, VideoCopywritingCacheMixin, VideoCopywritingRuntimeCacheMixin, VideoCopywritingDialogueEvidenceMixin, VideoCopywritingPrewriteReviewMixin, VideoCopywritingTextRulesMixin, VideoCopywritingProjectEvidenceMixin, VideoCopywritingUIMixin, VideoTranscodeMixin, VoiceCloneMixin, VideoCopywritingStyleUIMixin, VideoCopywritingChatContextMixin, VideoCopywritingGenerationRulesMixin, VideoCopywritingOriginalRatioMixin, VideoCopywritingExportMixin, VideoCopywritingIncrementSupplementMixin, VideoCopywritingRecognitionStartMixin, VideoCopywritingFullRecognitionMixin, VideoCopywritingStoryBucketMixin, VideoCopywritingAIBatchingMixin, VideoCopywritingClipRecognitionMixin, VideoCopywritingSceneDetectionMixin, VideoCopywritingMediaEvidenceMixin, VideoCopywritingFrameEvidenceMixin, VideoCopywritingTimelineOrganizerMixin, VideoCopywritingRuntimeDiagnosticsMixin, VideoCopywritingAIOutputMixin, VideoCopywritingChatWorkflowMixin, VideoCopywritingBatchRecognitionMixin, VideoCopywritingBucketProxyMixin, VideoCopywritingBucketRoutesMixin, VideoCopywritingEvidencePayloadsMixin, MembershipMixin, NavigationMixin, LayoutMixin, ResponsiveLayoutMixin, AppInitializationMixin, AppLifecycleMixin, APP_TK_BASE):
    def __init__(self):
        super().__init__()
        install_tk_exception_handler(self)
        self.bind(
            "<Destroy>",
            lambda event: write_startup_trace("root destroy event") if event.widget is self else None,
            add="+",
        )
        self.withdraw()
        self.startup_window_revealed = False
        self.startup_window_error = None
        apply_app_icon(self)
        self.title(APP_TITLE)
        self.configure_adaptive_window()

        self.initialize_app_state()

        self.configure(bg=self.colors["app"])
        self.append_backend_log("正在加载程序中")
        self._build_layout()
        self.append_backend_log("主程序已启动")
        self._bind_events()
        self.install_app_window_state_handlers()
        self.protocol("WM_DELETE_WINDOW", self.on_app_close)
        self.refresh_all()
        self.schedule_license_refresh()
        self.schedule_temp_cleanup(initial=True)
        bridge_headless = str(os.environ.get("SHUYING_LEGACY_BRIDGE_HEADLESS") or "").strip().lower() in {"1", "true", "yes", "on"}
        if not bridge_headless:
            self.after_idle(self.reveal_startup_window)
            self.after(800, lambda: self.request_license_status_refresh(force=True))
            self.schedule_agent_runtime_preload(delay=1800)

    def is_aggregate_provider_key(self, provider_key):
        return provider_key in {"aggregator", "domestic_aggregator"}

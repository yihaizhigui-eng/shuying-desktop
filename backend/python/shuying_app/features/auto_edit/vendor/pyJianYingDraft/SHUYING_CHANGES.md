# ShuYing integration

Upstream: https://github.com/GuanYixuan/pyJianYingDraft
Pinned commit: c3318066d964744e2bfc66f75c71745fe8cea52a
License: Apache-2.0 (LICENSE retained).

Local changes dated 2026-09-17:
- __init__.py: omit Windows UI automation controller imports. This package is used only to serialize new local drafts.
- local_materials.py: video/audio metadata comes from the explicitly bound independent FFprobe instance. No MediaInfo DLL, shared Agent, package-global application configuration or media inference is used. The included adapter only supports actual audio/video inputs needed by ShuYing; image/GIF input is not exposed.
- The export adapter lives outside vendored source and creates new draft directories without overwrite. Existing/encrypted drafts, remote effects, template loaders, retry/fallback loaders and deletion APIs are not used.

# 自动剪辑组件的第三方来源

以下保留所用第三方项目的作者、版本、许可和改动范围。剪映草稿相关组件请同时查看 [本地改动](vendor/pyJianYingDraft/SHUYING_CHANGES.md) 和 [Apache 2.0 许可](vendor/pyJianYingDraft/LICENSE)。

`planning_prompts.py` adapts the narrative-to-source matching and ordered story-function
rules from NarratoAI, and the search/select/refine separation from VEA. `screening.py`
implements that selected-candidate inspection using ShuYing's own isolated Gemini
transport and local FFmpeg tools. This is a limited adaptation, not the integration of
either complete application. No hosted Memories.ai / ElevenLabs client, upstream
fallback/retry loop, global Agent state, or final-script rewriting is imported.

- NarratoAI, MIT, copyright 2024 linyq, commit
  `9fa69e022d4add41205ee385207561df8796b3f1`:
  https://github.com/linyqh/NarratoAI/tree/9fa69e022d4add41205ee385207561df8796b3f1/app/services/prompts/film_tv_narration
- VEA, MIT, copyright 2026 Memories.ai Platforms, Inc., commit
  `4078381031d028ab3c86cdcb8d1c872a155ed9fc`:
  https://github.com/Memories-ai-labs/vea-open-source/tree/4078381031d028ab3c86cdcb8d1c872a155ed9fc/src/pipelines/v2/agent

Full license texts are preserved in `licenses/`. superAIAutoCutVideo and AutoClip were
reviewed; their code is not currently imported. pyJianYingDraft has its separate vendored
license and is used for editable draft export.

## Application-owned skills

`skills/*/SKILL.md` are narrowed, Chinese adaptations for an already approved final
script. `skillbook.py` lets the selected Gemini choose from four narrated-picture
specialties; original-event and continuity-review apply to original screening. These
files are local to this component, not installed into Codex or any shared Agent.

- video-recap-skills, MIT, copyright 2026 PiteChen, commit
  `2b63290c41dbdec9f332062e7532d2f4c26e481c`:
  https://github.com/zenstory-ai/video-recap-skills/tree/2b63290c41dbdec9f332062e7532d2f4c26e481c/skills/video-script
  Adapted: directed/revision scope, concrete speaker/listener moments, narrative
  change, original sound ownership, continuity and actual-file review.
- DirectorSKILL, MIT, copyright 2026 wangzhang-wu, commit
  `c65ae0d14457053efb1e354c7e7f7e120d97fad1`:
  https://github.com/wuwangzhang1216/DirectorSKILL/tree/c65ae0d14457053efb1e354c7e7f7e120d97fad1/references
  Adapted: observable blocking, subject/action/end-state, motivated cuts and spatial
  continuity. No generative-video prompts, film-style emulation or retry rules.
- auto-edit-video-skill, MIT, copyright 2026 natyang1234 and contributors, commit
  `934f081c737028b537a8e40b8286c635a783297f`:
  https://github.com/natyang1234/auto-edit-video-skill/tree/934f081c737028b537a8e40b8286c635a783297f/skills/auto-edit-video
  Adapted: source-bound review and preserving actual failed checks. No local Studio,
  whisper/Ollama pipeline or upstream approval workflow is installed.

## Inspection tools (2026-09-17)

`inspection.py::frame_boards` adapts the labeled contact-sheet/mapping design
from agamm/video-agent's `detect` function at commit
`cc00d2815869cbf2d708426a5082612f0c3b4dbf` (MIT, copyright 2026 Agam More):
https://github.com/agamm/video-agent/blob/cc00d2815869cbf2d708426a5082612f0c3b4dbf/video_agent.py#L354
The application-owned implementation labels actual frame coordinates, preserves
the original image hashes, and refuses mismatched/duplicate coordinates. It uses
the already shipped Pillow dependency. No upstream CLI, PyAV fallback, host Agent,
cloud provider, generative editing or footage-modifying operation is imported.
The license is preserved in `licenses/video-agent-MIT.txt`.

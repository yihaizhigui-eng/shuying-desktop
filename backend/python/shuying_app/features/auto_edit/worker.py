"""Isolated executable entry. No application package initialization or Agent imports."""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import json
import os
import shutil
import sys
from contextlib import ExitStack
from pathlib import Path


def _rewrite_project_paths(value, source_root: str, target_root: str):
    """Rewrite persisted project paths after copying a resumable project."""
    changed = False

    def rewrite(node):
        nonlocal changed
        if isinstance(node, dict):
            for key, child in list(node.items()):
                if isinstance(child, str) and child.startswith(source_root):
                    node[key] = target_root + child[len(source_root):]
                    changed = True
                else:
                    rewrite(child)
        elif isinstance(node, list):
            for child in node:
                rewrite(child)

    rewrite(value)
    return changed


def _copy_edit_resume(source_job, target_job, request, storage, contract):
    """Carry one bound edit forward without rewriting its immutable evidence."""
    source_job, target_job = Path(source_job), Path(target_job)
    previous = storage.read_json(source_job / "request.json")
    if (request.get("action") not in ("rematch", "rematch_batch")
            or any(previous.get(key) != request.get(key) for key in ("action", "payload", "model"))):
        raise contract.EditError("续跑换镜请求与原任务不一致，未采用旧材料。")
    source_edit, target_edit = source_job / "edit", target_job / "edit"
    if not source_edit.is_dir():
        raise contract.EditError("续跑源任务没有可恢复的换镜材料。")
    if target_edit.exists():
        raise contract.EditError("当前换镜工作目录已存在，未覆盖已有材料。")
    shutil.copytree(source_edit, target_edit)


def _delivery_caption_model(client, job, request, resume_source, storage, contract, grounding):
    """Reconnect delivery captions to their bound media and immutable receipts."""
    job = Path(job)
    if request.get("action") not in ("render", "export"):
        raise contract.EditError("字幕续跑只适用于预览或导出原请求。")
    if resume_source:
        source = Path(resume_source)
        previous = storage.read_json(source / "request.json")
        if any(previous.get(key) != request.get(key) for key in ("action", "payload", "model")):
            raise contract.EditError("字幕续跑请求与原任务不一致，未采用旧材料。")
        evidence = contract.filesystem_path(source / "caption-evidence", descendants=True)
        caption_dir = contract.filesystem_path(source / "captions", descendants=True)
        legacy = contract.filesystem_path(source / "model-evidence", descendants=True)
        if ((caption_dir.exists() and not evidence.is_dir())
                or (legacy.is_dir() and any(legacy.glob("*.json")) and not evidence.is_dir())):
            raise contract.EditError("旧字幕任务没有绑定续跑记录，不能确认已用请求次数，未重新发送。")
        if evidence.exists() and not (evidence / "binding.json").is_file():
            raise contract.EditError("字幕续跑材料缺少绑定记录，原材料已保留。")
        for name in ("captions", "caption-evidence"):
            if contract.filesystem_path(job / name, descendants=True).exists():
                raise contract.EditError("当前字幕工作目录已存在，未覆盖已有材料。")
        for name in ("captions", "caption-evidence"):
            old = contract.filesystem_path(source / name, descendants=True)
            if old.exists():
                shutil.copytree(old, contract.filesystem_path(job / name, descendants=True))
    plan = request["payload"]["plan"]
    paths = [item["path"] for item in plan["sources"]]
    paths.extend(block["audio"]["path"] for block in plan["blocks"] if block["kind"] == "narration")
    media = {path: contract.file_digest(contract.local_file(path, "字幕声音素材")) for path in dict.fromkeys(paths)}
    inputs = {"purpose": "delivery-captions-v1", "request": {key: request.get(key) for key in ("action", "payload", "model")},
              "actualMediaSha256": media}
    return grounding.GroundingModel(client, job / "caption-evidence", inputs)


def _import_directory(path: Path) -> str:
    """Import finders must also reach descendants beyond Windows MAX_PATH."""
    absolute = os.path.abspath(path)
    if os.name != "nt" or absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute[2:]
    return "\\\\?\\" + absolute


def main():
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("--job", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, required=True)
    args = parser.parse_args()
    # Waiting here is essential: the parent first assigns this worker to its OS job.
    configuration = json.loads(sys.stdin.buffer.readline())
    if configuration.get("start") is not True:
        raise ValueError("没有收到本次剪辑的启动指令。")
    package = Path(__file__).parent
    # -I deliberately ignores PYTHONPATH. Load only this runtime's shipped
    # dependencies, including the editing job's HTTP connection pool.
    sys.path.insert(0, _import_directory(args.runtime / "deps/vendor"))
    if Path(__file__).suffix == ".pyc":
        # Transformed component modules import the shared protected-text decoder.
        # -I excludes PYTHONPATH; use this installed backend only, not host paths.
        sys.path.insert(0, _import_directory(package.parents[2]))
    spec = importlib.util.spec_from_file_location("auto_edit_runtime", package / ("__init__" + Path(__file__).suffix), submodule_search_locations=[_import_directory(package)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    agent_module = importlib.import_module("auto_edit_runtime.agent")
    media_module = importlib.import_module("auto_edit_runtime.media")
    gemini_module = importlib.import_module("auto_edit_runtime.gemini")
    storage = importlib.import_module("auto_edit_runtime.storage")
    contract = importlib.import_module("auto_edit_runtime.contract")

    current_progress = {"stage": "analysis", "fraction": 0}

    def progress(stage, message, fraction):
        current_progress.update(stage=stage, fraction=fraction)
        print("__AUTO_EDIT__" + json.dumps({"stage": stage, "message": message, "fraction": fraction}, ensure_ascii=False))

    def retry_progress(stage, attempt, delay):
        progress(current_progress["stage"],
                 f"模型服务暂时未完成请求，{delay:.1f} 秒后自动重试 · 第 {attempt} / {gemini_module.MAX_GENERATION_ATTEMPTS} 次",
                 current_progress["fraction"])

    def attempt_progress(stage, attempt, total):
        progress(current_progress["stage"], f"正在请求模型 · 第 {attempt} / {total} 次", current_progress["fraction"])

    def model_client(model_name, evidence_name):
        return gemini_module.Gemini(configuration["provider"], model_name,
                                    args.job / evidence_name, on_retry=retry_progress, on_attempt=attempt_progress,
                                    quota_resume=request.get("quotaResume"))

    try:
        with ExitStack() as clients:
            request = storage.read_json(args.job / "request.json")
            payload = request["payload"]
            source_guard = importlib.import_module("auto_edit_runtime.source_guard")
            sources = (payload.get("form", {}).get("videos", []) if request["action"] == "generate"
                       else payload.get("plan", {}).get("sources", []))
            clients.enter_context(source_guard.protect_source_files(source["path"] for source in sources))
            media = media_module.Media(args.runtime / "resources/extra_resources/ffmpeg/ffmpeg.exe", args.runtime / "resources/extra_resources/ffmpeg/ffprobe.exe")
            if request["action"] in ("render", "export"):
                captions = importlib.import_module("auto_edit_runtime.captions")
                if captions.needs_captions(payload["plan"]):
                    client = clients.enter_context(model_client(request["model"], "model-evidence"))
                    grounding = importlib.import_module("auto_edit_runtime.grounding_resume")
                    model = _delivery_caption_model(client, args.job, request, configuration.get("resumeSource"),
                                                    storage, contract, grounding)
                    client.verify_model()
                    captions.prepare_captions(media, model, payload["plan"], args.job / "captions", progress=progress)
            if request["action"] in ("generate", "redub", "redub_batch", "replace_batch", "rematch", "rematch_batch", "retime"):
                model = clients.enter_context(model_client(request["model"], "model-evidence")) if request["action"] in ("generate", "rematch", "rematch_batch") else None
                form = payload.get("form", {})
                analysis_model = model
                planning_model = model
                if model is not None:
                    if form.get("analysisModel") and form.get("analysisModel") != request["model"]:
                        analysis_model = clients.enter_context(model_client(form["analysisModel"], "analysis-model-evidence"))
                    if form.get("planningModel") and form.get("planningModel") != request["model"] and form.get("planningModel") != form.get("analysisModel"):
                        planning_model = clients.enter_context(model_client(form["planningModel"], "planning-model-evidence"))
                    elif form.get("planningModel") == form.get("analysisModel") and analysis_model is not None:
                        planning_model = analysis_model
                voice_runtime, voice_python = agent_module.resolve_tts_runtime(args.runtime)
                agent = agent_module.EditingAgent(media, model, voice_runtime, voice_python,
                                                  analysis_model=analysis_model, planning_model=planning_model, progress=progress,
                                                  runtime=args.runtime)
                reference = Path(configuration["reference"]) if configuration.get("reference") else None
                if request["action"] == "generate":
                    resume_source = configuration.get("resumeSource")
                    if resume_source:
                        source_project = Path(resume_source) / "project"
                        target_project = args.job / "project"
                        if not source_project.is_dir():
                            raise contract.EditError("续跑源任务没有可恢复的项目材料。")
                        shutil.copytree(source_project, target_project, dirs_exist_ok=True)
                        storage.write_json(target_project / "resume-source.json", {"job": str(resume_source)})
                        source_evidence = target_project / "source-evidence"
                        if source_evidence.is_dir():
                            storage.write_json(source_evidence / "resume-source.json", {"job": str(resume_source)})
                        caption_evidence = target_project / "voice-captions"
                        if caption_evidence.is_dir():
                            storage.write_json(caption_evidence / "resume-source.json", {"job": str(resume_source)})
                        source_root = str(source_project.resolve())
                        target_root = str(target_project.resolve())
                        for item in target_project.rglob("*.json"):
                            if item.is_relative_to(target_project / 'grounding-evidence'):
                                # Durable grounding owns relative media manifests
                                # and immutable raw receipts. Replay rebinds only
                                # live locators; rewriting receipt bytes corrupts
                                # their identity and checkpoint digest.
                                continue
                            try:
                                value = json.loads(item.read_text(encoding="utf-8"))
                            except (OSError, json.JSONDecodeError):
                                continue
                            if _rewrite_project_paths(value, source_root, target_root):
                                storage.write_json(item, value)
                    plan = agent.generate(payload["form"], args.job / "project", reference)
                else:
                    editing = importlib.import_module("auto_edit_runtime.editing")
                    if configuration.get("resumeSource") and request["action"] in ("rematch", "rematch_batch"):
                        _copy_edit_resume(configuration["resumeSource"], args.job, request, storage, contract)
                    plan = editing.edit_plan(agent, request["action"], payload, args.job / "edit", reference)
            elif request["action"] == "render":
                plan = contract.validate_plan(payload["plan"], ready=True)
                preview = media.render(plan, args.job / "render", progress=lambda fraction, message: progress("render", message, fraction))
                plan.update(previewPath=str(preview), previewStale=False)
            elif request["action"] == "export":
                exporting = importlib.import_module("auto_edit_runtime.exporting")
                result = exporting.export_plan(media, payload["plan"], payload.get("format"), Path(configuration["exportDirectory"]), progress=progress)
                storage.write_json(args.job / "result.json", result)
                return 0
            else:
                raise contract.EditError("不支持这个剪辑操作。")
            assets = importlib.import_module("auto_edit_runtime.assets")
            plan = assets.prepare_assets(media, plan, args.job / "assets")
            storage.write_json(args.job / "result.json", {"status": "done", "plan": plan})
    except Exception as error:
        # Unexpected internal errors stay failures; do not leak credentials via traceback.
        key = str(configuration.get("provider", {}).get("api_key", ""))
        detail = str(error)
        if key:
            detail = detail.replace(key, "[已隐藏]")
        storage.write_json(args.job / "failure.json", {"error": detail, "type": type(error).__name__,
            **({"errorCode": error.error_code} if isinstance(error, gemini_module.ModelQuotaError) else {})})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


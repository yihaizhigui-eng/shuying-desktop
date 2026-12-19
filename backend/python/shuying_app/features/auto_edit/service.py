"""Independent job ownership, persistent truth and voice inputs for automatic editing."""
from __future__ import annotations

import atexit
import copy
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

from . import AGENT_ID
from .contract import CAPTION_PRESETS, EditError, file_digest, filesystem_path, local_file, validate_plan
from .entrypoints import runtime_entry
from .gemini import TEST_MODELS, quota_error_message
from .media import Media
from .process_tree import ProcessTree
from .storage import read_json, write_json, reserve_terminal_record, write_terminal_record


TRANSPORT_KEYS = ("base_url", "gemini_native_base_url", "api_key", "gemini_inline_request_max_bytes")
MIN_EDIT_FREE_BYTES = 2 * 1024 * 1024 * 1024
EDIT_WORKING_MULTIPLIER = 2
EDIT_WORKING_RESERVE_BYTES = 512 * 1024 * 1024


@lru_cache(maxsize=32768)
def _receipt_summary(path: Path, mtime_ns: int, ctime_ns: int, size: int):
    value = read_json(path)
    if not isinstance(value, dict) or not value.get("stage"):
        return None
    return {"stage": value.get("stage"), "model": value.get("model"),
            "status": value.get("status"), "startedAt": value.get("startedAt"),
            "finishedAt": value.get("finishedAt"),
            **({"attemptCount": len(value["attempts"]), "nextAttemptAt": value.get("nextAttemptAt")}
               if "attempts" in value else {})}


class EditingService:
    def __init__(self, directory: Path, runtime: Path, settings: Path, *, python: Path | None = None,
                 auto_resume: bool = True):
        self.directory, self.runtime, self.settings = directory.resolve(), runtime.resolve(), settings.resolve()
        self.python = python or Path(sys.executable)
        self.directory.mkdir(parents=True, exist_ok=True)
        self._owner = (self.directory / "owner.lock").open("a+b")
        if not self._owner.seek(0, 2):
            self._owner.write(b"0")
            self._owner.flush()
        self._owner.seek(0)
        try:
            msvcrt.locking(self._owner.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            self._owner.close()
            raise EditError("自动剪辑已在另一个程序实例中打开。") from None
        self.lock = threading.RLock()
        self.jobs = self.directory / "jobs"
        self.jobs.mkdir(exist_ok=True)
        self.voices = self.directory / "voices"
        self.voices.mkdir(exist_ok=True)
        self.running = None
        self.closed = False
        self.auto_resume = auto_resume
        # Acquiring the actual OS file lock proves the previous owner no longer exists.
        for state_file in sorted(self.jobs.glob("*/state.json")):
            state = read_json(state_file)
            if state["status"] in ("running", "stopping"):
                user_stopped = state["status"] == "stopping" and state.get("stopReason") != "shutdown"
                state.update(status="cancelled" if user_stopped else "interrupted",
                    message="剪辑已按上次停止指令结束。" if user_stopped else "上次剪辑因程序退出而中断，材料和处理记录已保留。", finishedAt=time.time())
                write_json(state_file, state)
        atexit.register(self.close)
        self._resume_current_job()

    def _resume_current_job(self):
        """Continue one crash-interrupted job with its persisted request.

        Explicitly cancelled or failed jobs never resume. A malformed
        interrupted job remains visible with a recorded startup error; it is not
        silently replaced with a new request or treated as completed.
        """
        with self.lock:
            pointer = self.directory / 'current-job.json'
            if self.closed or not self.auto_resume or self.running is not None or not pointer.is_file():
                return
            directory = self._path(read_json(pointer).get('jobId'))
            state = read_json(directory / 'state.json')
            if state.get('status') != 'interrupted':
                return
            try:
                request = read_json(directory / "request.json")
                action = request.get("action")
                if not isinstance(action, str):
                    raise EditError("中断任务缺少原始操作类型。")
                self.start(action, {"resumeJobId": directory.name})
            except Exception as error:
                state_path = directory / "state.json"
                state = read_json(state_path)
                state["autoResumeError"] = str(error)
                state["autoResumeAttemptedAt"] = time.time()
                state['message'] = '自动续跑未启动：' + str(error)
                write_json(state_path, state)

    def _path(self, job_id):
        if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise EditError("剪辑任务编号无效。")
        path = self.jobs / job_id
        if not (path / "state.json").is_file():
            raise EditError("这个剪辑任务不存在。")
        return path

    def status(self):
        with self.lock:
            records = []
            for state_file in self.jobs.glob("*/state.json"):
                state = read_json(state_file)
                state["analysisReceipt"] = self._analysis_receipt(state_file.parent)
                records.append(state)
            records.sort(key=lambda row: row["createdAt"], reverse=True)
            return {"agentId": AGENT_ID, "models": list(TEST_MODELS), "jobs": records[:30], "voices": self.list_voices()}

    @staticmethod
    def _analysis_receipt(directory: Path) -> dict:
        """Expose a small summary of the model call receipts written by the worker.

        The detailed request/response files stay in the job directory. The UI gets
        only real stage, model and terminal status fields, so an absent receipt is
        visible as pending instead of being presented as completed analysis.
        """
        calls = []
        for evidence_dir in ("model-evidence", "analysis-model-evidence", "planning-model-evidence",
                             "project/grounding-evidence", "edit/grounding-evidence", "caption-evidence"):
            root = (directory / evidence_dir).resolve()
            if not filesystem_path(root).is_dir():
                continue
            with os.scandir(filesystem_path(root, descendants=True)) as entries:
                paths = sorted((entry for entry in entries if entry.name.endswith(".json")), key=lambda entry: entry.name)
            for entry in paths:
                try:
                    stat = entry.stat()
                    value = _receipt_summary(root / entry.name, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size)
                except Exception:
                    continue
                if value is None:
                    continue
                calls.append(dict(value))
        statuses = {item.get("status") for item in calls}
        if not calls:
            status = "pending"
        elif "failed" in statuses:
            status = "failed"
        elif "running" in statuses:
            status = "running"
        elif statuses == {"done"}:
            status = "done"
        else:
            status = "partial"
        return {"status": status, "calls": len(calls), "stages": calls}

    def list_voices(self):
        return [read_json(path) for path in sorted(self.voices.glob("*/voice.json"))]

    def _ensure_capacity(self, action: str, payload: dict):
        """Refuse work before spawning a worker that cannot persist its terminal state."""
        if action in ("generate", "redub", "redub_batch", "replace_batch", "rematch", "rematch_batch", "retime"):
            sources = [item.get("path") for item in (payload.get("form") or {}).get("videos", []) if isinstance(item, dict)]
        else:
            sources = [item.get("path") for item in (payload.get("plan") or {}).get("sources", []) if isinstance(item, dict)]
        total = 0
        for source in sources:
            try:
                total += Path(source).stat().st_size
            except (OSError, TypeError):
                continue
        required = max(MIN_EDIT_FREE_BYTES, total * EDIT_WORKING_MULTIPLIER + EDIT_WORKING_RESERVE_BYTES)
        free = shutil.disk_usage(self.directory).free
        if free < required:
            raise EditError(f"输出磁盘空间不足：可用 {free / 1024**3:.2f} GiB，至少需要 {required / 1024**3:.2f} GiB。请清理空间后重试。")

    def import_voice(self, path: str, name: str):
        with self.lock:
            source = local_file(path, "参考声音")
            media = Media(self.runtime / "resources/extra_resources/ffmpeg/ffmpeg.exe", self.runtime / "resources/extra_resources/ffmpeg/ffprobe.exe")
            info = media.probe(source)
            if not info["audio"] or info["duration"] > 60:
                raise EditError("请选择 60 秒以内、包含清晰人声的参考音频。")
            digest = file_digest(source)
            voice_dir = self.voices / digest
            if (voice_dir / "voice.json").exists():
                return read_json(voice_dir / "voice.json")
            voice_dir.mkdir(exist_ok=True)
            destination = voice_dir / ("reference" + source.suffix.lower())
            shutil.copyfile(source, destination)
            result = {"id": digest, "name": str(name or source.stem)[:80], "path": str(destination), "duration": info["duration"]}
            write_json(voice_dir / "voice.json", result)
            return result

    def get(self, job_id, *, include_input=False):
        with self.lock:
            path = self._path(job_id)
            state = read_json(path / "state.json")
            state["analysisReceipt"] = self._analysis_receipt(path)
            if include_input:
                state["input"] = read_json(path / "request.json")["payload"]
            if state["status"] == "done":
                state["result"] = read_json(path / "result.json")
            return state

    def start(self, action: str, payload: dict):
        with self.lock:
            if self.closed:
                raise EditError("剪辑服务已经关闭。")
            if self.running is not None:
                raise EditError("当前剪辑尚未结束，请先完成或停止它。")
            if action not in ("generate", "render", "redub", "redub_batch", "replace_batch", "rematch", "rematch_batch", "retime", "export") or not isinstance(payload, dict):
                raise EditError("剪辑操作无效。")
            payload = copy.deepcopy(payload)
            resume_job_id = payload.pop("resumeJobId", None)
            resumed_from = None
            quota_resume = None
            if resume_job_id is not None:
                # Recovery must use the exact request that produced the interrupted
                # job. Accepting a newly supplied payload here would silently change
                # the source media or model while the UI says it is resuming.
                previous_path = self._path(resume_job_id)
                previous_state = read_json(previous_path / "state.json")
                if previous_state.get("status") not in ("interrupted", "failed", "cancelled"):
                    raise EditError("当前任务仍在处理中或已经完成，不能从这个状态续跑。")
                previous_request = read_json(previous_path / "request.json")
                if previous_request.get("action") != action:
                    raise EditError("续跑任务类型已变化，请重新发起剪辑。")
                payload = copy.deepcopy(previous_request.get("payload") or {})
                resumed_from = resume_job_id
                quota_resume = copy.deepcopy(previous_request.get("quotaResume"))
                failure_path = previous_path / "failure.json"
                failure = read_json(failure_path) if failure_path.is_file() else {}
                if (previous_state.get("status") == "failed" and (
                        quota_error_message(failure.get("error")) or
                        (failure.get("type") == "ModelQuotaError"
                         and failure.get("errorCode") == "insufficient_user_quota"))):
                    # Only the user's Continue can reopen a quota-failed job.
                    # Startup handles interrupted jobs and inherits this grant.
                    quota_resume = {"id": uuid.uuid4().hex, "authorizedAt": time.time(),
                                    "reason": "user-resume", "sourceJobId": resume_job_id}
            configuration = {"start": True}
            model = None
            if action in ("generate", "redub", "redub_batch", "replace_batch", "rematch", "rematch_batch", "retime"):
                form = payload.get("form")
                if not isinstance(form, dict):
                    raise EditError("剪辑材料不完整。")
                model = form.get("model")
                if action in ("generate", "rematch", "rematch_batch") and model not in TEST_MODELS:
                    raise EditError("请选择本剪辑组件支持的 Gemini 模型。")
                for key in ("analysisModel", "planningModel"):
                    if form.get(key) is not None and form.get(key) not in TEST_MODELS:
                        raise EditError("分阶段模型选择无效，请选择本剪辑组件支持的 Gemini 模型。")
                if form.get("captionPreset") is not None and form.get("captionPreset") not in CAPTION_PRESETS:
                    raise EditError("花字方案无效，请重新选择花字方案。")
                voice = next((voice for voice in self.list_voices() if voice["id"] == form.get("voiceId")), None)
                if (action == "generate" and form.get("voiceMode") == "library" or action in ("redub", "redub_batch")) and not voice:
                    raise EditError("请选择本剪辑组件中已保存的参考声音。")
                if action == "generate" and form.get("voiceMode") == "audio":
                    local_file(form.get("audio", {}).get("path"), "导入配音")
                provider = read_json(local_file(str(self.settings), "模型连接设置")).get("providers", {}).get("shuying_official", {}) if action in ("generate", "rematch", "rematch_batch") else {}
                configuration.update(provider={key: provider[key] for key in TRANSPORT_KEYS if key in provider}, reference=voice["path"] if voice else None)
                # Validate connection before paying for or launching any processing.
                if action in ("generate", "rematch", "rematch_batch") and not configuration["provider"].get("api_key"):
                    raise EditError("请先完成 Gemini 模型连接设置。")
            else:
                validate_plan(payload.get("plan"), ready=True)
            self._ensure_capacity(action, payload)
            if action in ("render", "export"):
                from .captions import needs_captions
                for source in payload["plan"]["sources"]:
                    local_file(source["path"], "原片")
                for block in payload["plan"]["blocks"]:
                    if block["kind"] == "narration":
                        local_file(block["audio"]["path"], "解说配音")
                if needs_captions(payload["plan"]):
                    model = payload.get("form", {}).get("model") or payload["plan"].get("agent", {}).get("model")
                    if model not in TEST_MODELS:
                        raise EditError("请在剪辑工作台选择 Gemini 模型，以便按实际声音排字幕。")
                    provider = read_json(local_file(str(self.settings), "模型连接设置")).get("providers", {}).get("shuying_official", {})
                    configuration["provider"] = {key: provider[key] for key in TRANSPORT_KEYS if key in provider}
                    if not configuration["provider"].get("api_key"):
                        raise EditError("请先完成 Gemini 模型连接设置。")
            job_id = uuid.uuid4().hex
            if action == "export":
                configuration["exportDirectory"] = str(self.directory / "exports" / job_id)
            directory = self.jobs / job_id
            directory.mkdir()
            reserve_terminal_record(directory / "terminal.reserve")
            write_json(directory / "request.json", {"action": action, "model": model, "payload": payload,
                       **({"quotaResume": quota_resume} if quota_resume is not None else {})})
            state = {"id": job_id, "action": action, "model": model, "status": "running", "createdAt": time.time(), "stage": "starting", "message": "准备开始剪辑", "fraction": 0,
                     "analysisReceipt": {"status": "pending", "calls": 0, "stages": []}}
            if resumed_from:
                state["resumedFrom"] = resumed_from
                configuration["resumeSource"] = str(previous_path)
            write_json(directory / "state.json", state)
            # One owner may run one task. Persist that exact job before spawning;
            # old interrupted history is never inferred to be the current work.
            write_json(self.directory / 'current-job.json', {'jobId': job_id})
            tree, process = None, None
            try:
                tree = ProcessTree()
                environment = {key: value for key, value in os.environ.items() if not key.startswith(("PYTHON", "SHUYING_"))}
                process = subprocess.Popen([str(self.python), "-I", "-B", str(runtime_entry("worker")), "--job", str(directory), "--runtime", str(self.runtime)],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment,
                                           creationflags=subprocess.CREATE_NO_WINDOW)
                tree.assign(process)
                state["processId"] = process.pid
                write_json(directory / "state.json", state)
                self.running = {"id": job_id, "process": process, "tree": tree, "state": state, "cancel": False}
                process.stdin.write(json.dumps(configuration, ensure_ascii=False).encode("utf-8") + b"\n")
                process.stdin.close()
                thread = threading.Thread(target=self._watch, args=(self.running,), daemon=True, name="auto-edit-" + job_id[:8])
                self.running["thread"] = thread
                thread.start()
                return copy.deepcopy(state)
            except Exception:
                if tree:
                    tree.close()
                if process and process.poll() is None:
                    process.kill()
                    process.wait()
                self.running = None
                state.update(status="failed", message="独立剪辑进程未能启动。", finishedAt=time.time())
                write_terminal_record(directory / "terminal.reserve", state)
                raise

    def _watch(self, active):
        directory = self.jobs / active["id"]
        process, state = active["process"], active["state"]
        failure = None
        try:
            with (directory / "worker.log").open("w", encoding="utf-8") as log:
                for line in iter(process.stdout.readline, b""):
                    text = line.decode("utf-8", "replace")
                    log.write(text)
                    log.flush()
                    if text.startswith("__AUTO_EDIT__"):
                        event = json.loads(text[len("__AUTO_EDIT__"):])
                        with self.lock:
                            if not active["cancel"]:
                                state.update({key: event[key] for key in ("stage", "message", "fraction")})
                                state["analysisReceipt"] = self._analysis_receipt(directory)
                                write_json(directory / "state.json", state)
        except Exception as error:
            failure = "剪辑进度记录失败：" + str(error)
        if failure is None:
            code = process.wait()
        with self.lock:
            # Also close children if a faulty runner exited without waiting on its child.
            active["tree"].terminate()
            if failure is not None:
                code = process.wait()
            active["tree"].close()
            if active["cancel"]:
                interrupted = active.get('stopReason') == 'shutdown'
                state.update(status="interrupted" if interrupted else "cancelled",
                    message="程序退出，剪辑材料已保留，下次打开自动继续。" if interrupted else "剪辑已停止，当前材料和之前的版本已保留。")
            elif failure:
                state.update(status="failed", message=failure)
            elif code == 0 and (directory / "result.json").is_file():
                try:
                    result = read_json(directory / "result.json")
                    if state["action"] == "export":
                        output = Path(result["path"])
                        if result["format"] == "jianying":
                            # 新版剪映优先读取 draft_info.json；旧版仍可从同一目录读取
                            # draft_content.json。两者由同一份计划生成，不能拆成两套工程。
                            modern = output / "draft_info.json"
                            legacy = output / "draft_content.json"
                            local_file(str(modern if modern.is_file() else legacy), "导出结果")
                        else:
                            local_file(str(output), "导出结果")
                    else:
                        is_rendered = state["action"] in ("generate", "render")
                        validate_plan(result["plan"], ready=is_rendered)
                        if is_rendered:
                            local_file(result["plan"]["previewPath"], "剪辑预览")
                    state.update(status="done", message="剪辑处理完成", fraction=1)
                except Exception as error:
                    state.update(status="failed", message="剪辑输出检查未通过：" + str(error))
            else:
                failure = read_json(directory / "failure.json") if (directory / "failure.json").is_file() else {"error": f"独立剪辑进程意外退出（{code}），处理记录已保留。"}
                state.update(status="failed", message=failure["error"])
            # A worker can fail immediately after writing its last receipt and
            # before emitting another progress event. Recompute the summary at
            # the terminal boundary so the failure still exposes the durable
            # work that actually completed.
            state["analysisReceipt"] = self._analysis_receipt(directory)
            state["finishedAt"] = time.time()
            try:
                write_terminal_record(directory / "terminal.reserve", state)
            finally:
                self.running = None

    def cancel(self, job_id, *, reason="user"):
        with self.lock:
            directory = self._path(job_id)
            active = self.running
            if active is None or active["id"] != job_id:
                return self.get(job_id)
            active["cancel"] = True
            active['stopReason'] = reason
            active["state"].update(status="stopping", stopReason=reason,
                message="正在停止剪辑、配音和合成进程")
            write_json(directory / "state.json", active["state"])
            active["tree"].terminate()
            return copy.deepcopy(active["state"])

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            active = self.running
            if active:
                # Preserve a user stop already in flight when the application closes.
                if not active['cancel']:
                    self.cancel(active["id"], reason='shutdown')
        if active:
            active["thread"].join(timeout=15)
            if active["thread"].is_alive():
                raise RuntimeError("独立剪辑尚未停止，不能释放任务所有权。")
        self._owner.seek(0)
        msvcrt.locking(self._owner.fileno(), msvcrt.LK_UNLCK, 1)
        self._owner.close()

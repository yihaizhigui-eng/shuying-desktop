# -*- coding: utf-8 -*-
"""Local task and event storage. Secrets are never persisted."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from .contracts import AgentEvent, AgentTaskRequest, AgentTaskStatus, QualityReport, utc_now_text


_SECRET_MARKERS = ("api_key", "apikey", "token", "authorization", "secret", "password", "credential")


def default_agent_store_path() -> Path:
    portable_data = os.environ.get("SHUYING_PC_DATA_DIR", "").strip()
    if portable_data:
        return Path(portable_data) / "agent" / "agent_tasks.sqlite3"
    root = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
    base = Path(root) if root else Path.home()
    return base / "ShuYingAI" / "agent" / "agent_tasks.sqlite3"


def _is_secret_key(key: Any) -> bool:
    normalized = str(key or "").strip().lower().replace("-", "_")
    return any(marker in normalized for marker in _SECRET_MARKERS)


def sanitize_for_storage(value: Any, *, key: str = "", string_limit: int = 16000) -> Any:
    if _is_secret_key(key):
        return "[REDACTED]"
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(item_key): sanitize_for_storage(item, key=str(item_key), string_limit=string_limit) for item_key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [sanitize_for_storage(item, key=key, string_limit=string_limit) for item in value]
    if isinstance(value, str) and len(value) > string_limit:
        digest = hashlib.sha256(value.encode("utf-8", errors="ignore")).hexdigest()
        return {
            "omitted": True,
            "chars": len(value),
            "sha256": digest,
            "preview": value[:800],
        }
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


class AgentTaskStore:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path or default_agent_store_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _ensure_schema(self) -> None:
        with self._lock, self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS agent_tasks (
                    task_id TEXT PRIMARY KEY,
                    component TEXT NOT NULL,
                    local_task_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT '',
                    request_json TEXT NOT NULL DEFAULT '{}',
                    result_json TEXT,
                    quality_json TEXT,
                    error TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_tasks_local
                    ON agent_tasks(component, local_task_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS agent_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    component TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_events_task
                    ON agent_events(task_id, id);
                """
            )

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(sanitize_for_storage(value), ensure_ascii=False, separators=(",", ":"))

    def create_task(self, request: AgentTaskRequest) -> None:
        now = utc_now_text()
        with self._lock, self._connection() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO agent_tasks (
                    task_id, component, local_task_id, status, stage,
                    request_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request.task_id,
                    request.component.value,
                    request.local_task_id,
                    AgentTaskStatus.QUEUED.value,
                    "queued",
                    self._json(request),
                    request.created_at,
                    now,
                ),
            )

    def update_task(
        self,
        task_id: str,
        *,
        status: AgentTaskStatus | str | None = None,
        stage: str | None = None,
        result: Any = None,
        quality_report: QualityReport | dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        fields = ["updated_at = ?"]
        values: list[Any] = [utc_now_text()]
        if status is not None:
            fields.append("status = ?")
            values.append(status.value if isinstance(status, AgentTaskStatus) else str(status))
        if stage is not None:
            fields.append("stage = ?")
            values.append(str(stage))
        if result is not None:
            fields.append("result_json = ?")
            values.append(self._json(result))
        if quality_report is not None:
            fields.append("quality_json = ?")
            values.append(self._json(quality_report))
        if error is not None:
            fields.append("error = ?")
            values.append(str(error)[:4000])
        values.append(task_id)
        with self._lock, self._connection() as connection:
            connection.execute(f"UPDATE agent_tasks SET {', '.join(fields)} WHERE task_id = ?", values)

    def add_event(self, event: AgentEvent) -> None:
        with self._lock, self._connection() as connection:
            connection.execute(
                """
                INSERT INTO agent_events (
                    task_id, component, stage, level, message, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event.task_id,
                    event.component.value,
                    event.stage,
                    event.level,
                    event.message,
                    self._json(event.details),
                    event.created_at,
                ),
            )

    def find_latest_task_id(self, component: str, local_task_id: str) -> str:
        with self._lock, self._connection() as connection:
            row = connection.execute(
                """
                SELECT task_id FROM agent_tasks
                WHERE component = ? AND local_task_id = ?
                ORDER BY updated_at DESC LIMIT 1
                """,
                (str(component), str(local_task_id)),
            ).fetchone()
        return str(row["task_id"]) if row else ""

    def load_task(self, task_id: str) -> dict[str, Any]:
        with self._lock, self._connection() as connection:
            row = connection.execute("SELECT * FROM agent_tasks WHERE task_id = ?", (task_id,)).fetchone()
        return dict(row) if row else {}

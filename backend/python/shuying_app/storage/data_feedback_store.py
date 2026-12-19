# -*- coding: utf-8 -*-
"""Data feedback account storage and migration."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import unicodedata
from pathlib import Path


_JSON_SAVE_LOCKS = {}
_JSON_SAVE_LOCKS_GUARD = threading.Lock()


def _get_json_save_lock(path):
    key = str(Path(path).resolve())
    with _JSON_SAVE_LOCKS_GUARD:
        lock = _JSON_SAVE_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _JSON_SAVE_LOCKS[key] = lock
        return lock


def safe_load_json_file(path, fallback):
    try:
        if Path(path).exists():
            with open(path, "r", encoding="utf-8") as file:
                return json.load(file)
    except (OSError, json.JSONDecodeError, TypeError):
        pass
    return fallback


def safe_save_json_file(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = _get_json_save_lock(path)
    with lock:
        last_error = None
        for attempt in range(6):
            temp_path = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}.tmp")
            try:
                with open(temp_path, "w", encoding="utf-8") as file:
                    json.dump(payload, file, ensure_ascii=False, indent=2)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temp_path, path)
                return
            except PermissionError as error:
                last_error = error
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                time.sleep(0.05 * (attempt + 1))
            except OSError:
                try:
                    temp_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
        if last_error is not None:
            raise last_error


class DataFeedbackStore:
    def __init__(self, base_dir, default_account):
        self.base_dir = Path(base_dir)
        self.default_account = str(default_account or "default")
        self.runtime_dir = None

    def ensure_dir(self):
        if self.runtime_dir is not None:
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            return self.runtime_dir
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip() or os.environ.get("APPDATA", "").strip()
        candidates = []
        if local_app_data:
            candidates.append(Path(local_app_data) / "ShuYingAI" / "data_feedback")
        candidates.append(self.base_dir)
        candidates.append(Path(tempfile.gettempdir()) / "shuying_ai" / "data_feedback")
        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                self.runtime_dir = path.resolve()
                return self.runtime_dir
            except OSError:
                continue
        self.runtime_dir = self.base_dir
        return self.runtime_dir

    def accounts_path(self):
        return self.ensure_dir() / "accounts.json"

    def normalize_account_name(self, name):
        name = unicodedata.normalize("NFKC", str(name or "")).strip()
        name = re.sub(r"\s+", "", name)
        name = re.sub(r'[\\/:*?"<>|]+', "", name).strip(". ")
        return name[:40] or self.default_account

    def account_slug(self, name):
        name = self.normalize_account_name(name)
        digest = hashlib.sha1(name.encode("utf-8", errors="ignore")).hexdigest()[:10]
        ascii_part = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_").lower()
        if not ascii_part:
            ascii_part = "account"
        return f"{ascii_part[:24]}_{digest}"

    def normalize_accounts(self, data):
        if not isinstance(data, dict):
            data = {}
        raw_accounts = data.get("accounts")
        accounts = []
        seen = set()
        if isinstance(raw_accounts, list):
            for item in raw_accounts:
                label = self.normalize_account_name(item.get("name") if isinstance(item, dict) else item)
                if label in seen:
                    continue
                seen.add(label)
                account = dict(item) if isinstance(item, dict) else {}
                account["name"] = label
                account["id"] = str(account.get("id") or self.account_slug(label)).strip()
                accounts.append(account)
        if not accounts:
            accounts = [{"id": self.account_slug(self.default_account), "name": self.default_account}]
        active = self.normalize_account_name(data.get("active_account") or accounts[0]["name"])
        if active not in {item["name"] for item in accounts}:
            active = accounts[0]["name"]
        return {"version": 1, "active_account": active, "accounts": accounts}

    def account_dir(self, account_name=None):
        accounts = self.load_accounts()
        account_name = self.normalize_account_name(account_name or accounts.get("active_account"))
        account = next((item for item in accounts.get("accounts", []) if item.get("name") == account_name), None)
        if account is None:
            account = accounts.get("accounts", [{}])[0]
        account_id = str(account.get("id") or self.account_slug(account.get("name"))).strip()
        path = self.ensure_dir() / "accounts" / account_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def index_path(self, account_name=None):
        return self.account_dir(account_name) / "data_feedback_index.json"

    def profile_path(self, account_name=None):
        return self.account_dir(account_name) / "data_feedback_profile.json"

    def legacy_index_path(self):
        return self.base_dir / "data_feedback_index.json"

    def legacy_profile_path(self):
        return self.base_dir / "data_feedback_profile.json"

    def legacy_samples_dir(self):
        return self.base_dir / "samples"

    def migrate_legacy_store(self, accounts):
        accounts = self.normalize_accounts(accounts or {})
        active_account = self.normalize_account_name(accounts.get("active_account") or self.default_account)
        account = next((item for item in accounts.get("accounts", []) if item.get("name") == active_account), accounts["accounts"][0])
        account_dir = self.ensure_dir() / "accounts" / str(account.get("id") or self.account_slug(account.get("name")))
        account_dir.mkdir(parents=True, exist_ok=True)
        legacy_index = self.legacy_index_path()
        legacy_profile = self.legacy_profile_path()
        legacy_samples = self.legacy_samples_dir()
        target_index = account_dir / "data_feedback_index.json"
        target_profile = account_dir / "data_feedback_profile.json"
        target_samples = account_dir / "samples"
        migrated = False
        if legacy_index.exists() and not target_index.exists():
            try:
                shutil.copy2(legacy_index, target_index)
                migrated = True
            except OSError:
                pass
        if legacy_profile.exists() and not target_profile.exists():
            try:
                shutil.copy2(legacy_profile, target_profile)
                migrated = True
            except OSError:
                pass
        if legacy_samples.exists() and legacy_samples.is_dir():
            try:
                shutil.copytree(legacy_samples, target_samples, dirs_exist_ok=True)
                migrated = True
            except OSError:
                pass
        if migrated:
            safe_save_json_file(self.accounts_path(), accounts)
        return accounts

    def load_accounts(self):
        path = self.accounts_path()
        data = safe_load_json_file(path, {})
        accounts = self.normalize_accounts(data)
        if data != accounts or not Path(path).exists():
            safe_save_json_file(path, accounts)
        return self.migrate_legacy_store(accounts)

    def save_accounts(self, data):
        accounts = self.normalize_accounts(data)
        safe_save_json_file(self.accounts_path(), accounts)
        return accounts

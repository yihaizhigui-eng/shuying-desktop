# -*- coding: utf-8 -*-
"""Bucket proxy settings storage."""

from __future__ import annotations

import json
from pathlib import Path

from shuying_app.config.paths import RuntimePaths


BUCKET_PROXY_REGION_OPTIONS = (
    ("华北2（北京）", "cn-beijing"),
    ("华东2（上海）", "cn-shanghai"),
    ("华南1（广州）", "cn-guangzhou"),
    ("中国香港", "cn-hongkong"),
)
BUCKET_PROXY_REGION_LABEL_TO_ID = dict(BUCKET_PROXY_REGION_OPTIONS)
DEFAULT_BUCKET_PROXY_SETTINGS_PATH = RuntimePaths().runtime_config / "bucket_proxy_settings.json"


def default_bucket_proxy_settings(region_options=BUCKET_PROXY_REGION_OPTIONS) -> dict:
    region_label, region_id = region_options[0]
    return {
        "access_key": "",
        "secret_key": "",
        "bucket_name": "",
        "region": region_label,
        "region_id": region_id,
        "enabled": False,
    }


def normalize_bucket_proxy_settings(raw, region_options=BUCKET_PROXY_REGION_OPTIONS) -> dict:
    if not isinstance(raw, dict):
        raw = {}
    label_to_id = dict(region_options)
    settings = default_bucket_proxy_settings(region_options)
    settings["access_key"] = str(raw.get("access_key") or raw.get("ak") or "").strip()
    settings["secret_key"] = str(raw.get("secret_key") or raw.get("sk") or "").strip()
    settings["bucket_name"] = str(raw.get("bucket_name") or raw.get("bucket") or "").strip()
    region = str(raw.get("region") or "").strip()
    region_id = str(raw.get("region_id") or "").strip()
    if region not in label_to_id:
        matched = next((label for label, value in region_options if value == region_id), "")
        region = matched or settings["region"]
    settings["region"] = region
    settings["region_id"] = label_to_id.get(region, settings["region_id"])
    settings["enabled"] = bool(settings["access_key"] and settings["secret_key"] and settings["bucket_name"])
    return settings


def load_bucket_proxy_settings(path=DEFAULT_BUCKET_PROXY_SETTINGS_PATH, region_options=BUCKET_PROXY_REGION_OPTIONS) -> dict:
    path = Path(path)
    if not path.exists():
        return default_bucket_proxy_settings(region_options)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default_bucket_proxy_settings(region_options)
    return normalize_bucket_proxy_settings(payload, region_options)


def save_bucket_proxy_settings(settings, path=DEFAULT_BUCKET_PROXY_SETTINGS_PATH, region_options=BUCKET_PROXY_REGION_OPTIONS) -> dict:
    normalized = normalize_bucket_proxy_settings(settings, region_options)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    return normalized

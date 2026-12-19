# -*- coding: utf-8 -*-
"""Encrypted built-in skill bundle support."""

from __future__ import annotations

import hashlib
import hmac
import json
import zlib
from pathlib import Path

PROTECTED_SKILL_BUNDLE_MAGIC = b"SHUYING_SKILLS_V1\n"
PROTECTED_SKILL_BUNDLE_NONCE_BYTES = 16
PROTECTED_SKILL_BUNDLE_MAC_BYTES = 32
PROTECTED_SKILL_KEY_PARTS = (
    b"ShuYing.MovieScriptWorkbench",
    b"client-side-built-in-skill-assets",
    b"2026-asset-protection-v1",
)
_protected_skill_bundle_cache = {}

def _protected_skill_key():
    return hashlib.sha256(b"\0".join(PROTECTED_SKILL_KEY_PARTS)).digest()


def _protected_skill_stream(length, nonce, key):
    chunks = []
    counter = 0
    produced = 0
    while produced < length:
        counter_bytes = counter.to_bytes(8, "big", signed=False)
        chunk = hmac.new(key, nonce + counter_bytes, hashlib.sha256).digest()
        chunks.append(chunk)
        produced += len(chunk)
        counter += 1
    return b"".join(chunks)[:length]


def _protected_skill_xor(data, nonce, key):
    stream = _protected_skill_stream(len(data), nonce, key)
    return bytes(left ^ right for left, right in zip(data, stream))


def encrypt_protected_skill_payload(data, nonce):
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    compressed = zlib.compress(payload, level=9)
    key = _protected_skill_key()
    encrypted = _protected_skill_xor(compressed, nonce, key)
    mac = hmac.new(key, PROTECTED_SKILL_BUNDLE_MAGIC + nonce + encrypted, hashlib.sha256).digest()
    return PROTECTED_SKILL_BUNDLE_MAGIC + nonce + mac + encrypted


def decrypt_protected_payload(path):
    """Decrypt and authenticate one protected JSON object.

    The envelope is shared by protected built-in resources.  Resource-specific
    loaders remain responsible for validating their own payload schema after
    this function has verified the MAC and decoded the JSON object.
    """

    blob = Path(path).read_bytes()
    magic = PROTECTED_SKILL_BUNDLE_MAGIC
    nonce_len = PROTECTED_SKILL_BUNDLE_NONCE_BYTES
    mac_len = PROTECTED_SKILL_BUNDLE_MAC_BYTES
    minimum = len(magic) + nonce_len + mac_len + 1
    if len(blob) < minimum or not blob.startswith(magic):
        raise ValueError("内置资源加密包格式不正确")
    cursor = len(magic)
    nonce = blob[cursor : cursor + nonce_len]
    cursor += nonce_len
    stored_mac = blob[cursor : cursor + mac_len]
    cursor += mac_len
    encrypted = blob[cursor:]
    key = _protected_skill_key()
    expected_mac = hmac.new(key, magic + nonce + encrypted, hashlib.sha256).digest()
    if not hmac.compare_digest(stored_mac, expected_mac):
        raise ValueError("内置资源加密包校验失败")
    compressed = _protected_skill_xor(encrypted, nonce, key)
    try:
        payload = zlib.decompress(compressed)
        data = json.loads(payload.decode("utf-8"))
    except (zlib.error, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("内置资源加密包内容无法解析") from error
    if not isinstance(data, dict):
        raise ValueError("内置资源加密包必须是 JSON 对象")
    return data


def decrypt_protected_skill_bundle(path):
    data = decrypt_protected_payload(path)
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("内置 Skill 加密包版本不支持")
    skills = data.get("skills")
    if not isinstance(skills, list):
        raise ValueError("内置 Skill 加密包缺少技能列表")
    return data

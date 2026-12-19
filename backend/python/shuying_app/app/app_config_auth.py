# -*- coding: utf-8 -*-
"""Authentication and license UI constants."""

from __future__ import annotations

DEFAULT_AUTH_SERVER_URL = ""

LICENSE_CARD_OPTIONS = (
    ("test", "测试卡 1 天"),
    ("three_day", "三天卡"),
    ("week", "周卡"),
    ("month", "月卡"),
    ("year", "年卡"),
    ("lifetime", "永久卡"),
)
LICENSE_CARD_LABEL_BY_TYPE = dict(LICENSE_CARD_OPTIONS)
LICENSE_CARD_TYPE_BY_LABEL = {label: card_type for card_type, label in LICENSE_CARD_OPTIONS}
LICENSE_CARD_LABELS = [label for _card_type, label in LICENSE_CARD_OPTIONS]
REGISTER_ACTIVATION_CODE_PLACEHOLDER = "激活码（必填）"
LICENSE_STATUS_CACHE_SECONDS = 60
REGISTER_EMAIL_CODE_COOLDOWN_SECONDS = 60

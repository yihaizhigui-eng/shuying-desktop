# -*- coding: utf-8 -*-
"""Two-in-one copywriting feature package."""

from .ending import audit_merge_ending
from .originality import audit_merge_originality

FEATURE_LABEL = "two_in_one"

__all__ = ["FEATURE_LABEL", "audit_merge_ending", "audit_merge_originality"]

# -*- coding: utf-8 -*-
"""AI gateway client.

This module is dependency-injected so it can run outside the legacy workbench.
"""

from __future__ import annotations

from shuying_app.services.ai_errors import (
    extract_ai_error_message,
    is_retryable_ai_error,
    redact_ai_secret,
)
from shuying_app.services.ai_gateway_config import AggregateAIAPIConfigMixin
from shuying_app.services.ai_gateway_extract import AggregateAIAPIExtractMixin
from shuying_app.services.ai_gateway_payloads import AggregateAIAPIPayloadsMixin
from shuying_app.services.ai_gateway_sse import AggregateAIAPISSEMixin
from shuying_app.services.ai_gateway_transport import AggregateAIAPITransportMixin


class AggregateAIAPI(
    AggregateAIAPIConfigMixin,
    AggregateAIAPISSEMixin,
    AggregateAIAPIPayloadsMixin,
    AggregateAIAPITransportMixin,
    AggregateAIAPIExtractMixin,
):
    pass

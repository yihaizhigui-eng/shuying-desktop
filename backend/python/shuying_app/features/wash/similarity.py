# -*- coding: utf-8 -*-
"""Wash text normalization, increment formatting, and similarity scoring."""

from __future__ import annotations

from shuying_app.features.wash.similarity_stats import (
    WashSimilarityStatsMixin,
    configure_wash_similarity_stats_dependencies,
)
from shuying_app.features.wash.similarity_normalize import (
    WashSimilarityNormalizeMixin,
    configure_wash_similarity_normalize_dependencies,
)
from shuying_app.features.wash.similarity_numbers import (
    WashSimilarityNumbersMixin,
    configure_wash_similarity_numbers_dependencies,
)
from shuying_app.features.wash.similarity_movie_claims import (
    WashSimilarityMovieClaimsMixin,
    configure_wash_similarity_movie_claims_dependencies,
)
from shuying_app.features.wash.similarity_increment_blocks import (
    WashSimilarityIncrementBlocksMixin,
    configure_wash_similarity_increment_blocks_dependencies,
)
from shuying_app.features.wash.similarity_score import (
    WashSimilarityScoreMixin,
    configure_wash_similarity_score_dependencies,
)

WASH_SIMILARITY_LIMIT = 0.50


def configure_wash_similarity_dependencies(**deps):
    global WASH_SIMILARITY_LIMIT
    if "WASH_SIMILARITY_LIMIT" in deps:
        WASH_SIMILARITY_LIMIT = deps["WASH_SIMILARITY_LIMIT"]
    configure_wash_similarity_stats_dependencies(**deps)
    configure_wash_similarity_normalize_dependencies(**deps)
    configure_wash_similarity_numbers_dependencies(**deps)
    configure_wash_similarity_movie_claims_dependencies(**deps)
    configure_wash_similarity_increment_blocks_dependencies(**deps)
    configure_wash_similarity_score_dependencies(**deps)


class WashSimilarityMixin(
    WashSimilarityScoreMixin,
    WashSimilarityIncrementBlocksMixin,
    WashSimilarityMovieClaimsMixin,
    WashSimilarityNumbersMixin,
    WashSimilarityNormalizeMixin,
    WashSimilarityStatsMixin,
):
    pass

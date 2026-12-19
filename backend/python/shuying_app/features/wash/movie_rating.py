# -*- coding: utf-8 -*-
"""Movie title detection and rating lookup helpers for wash generation."""

from __future__ import annotations

from shuying_app.features.wash.movie_rating_ai_lookup import (
    WashMovieRatingAiLookupMixin,
    configure_wash_movie_rating_ai_lookup_dependencies,
)
from shuying_app.features.wash.movie_rating_text_utils import (
    WashMovieRatingTextUtilsMixin,
    configure_wash_movie_rating_text_utils_dependencies,
)
from shuying_app.features.wash.movie_rating_sources import (
    WashMovieRatingSourcesMixin,
    configure_wash_movie_rating_sources_dependencies,
)
from shuying_app.features.wash.movie_rating_match import (
    WashMovieRatingMatchMixin,
    configure_wash_movie_rating_match_dependencies,
)
from shuying_app.features.wash.movie_rating_resolve import (
    WashMovieRatingResolveMixin,
    configure_wash_movie_rating_resolve_dependencies,
)

_deps = {}


def configure_wash_movie_rating_dependencies(**deps):
    _deps.update(deps)
    configure_wash_movie_rating_ai_lookup_dependencies(**deps)
    configure_wash_movie_rating_text_utils_dependencies(**deps)
    configure_wash_movie_rating_sources_dependencies(**deps)
    configure_wash_movie_rating_match_dependencies(**deps)
    configure_wash_movie_rating_resolve_dependencies(**deps)


def _dep(name):
    value = _deps.get(name)
    if value is None:
        raise RuntimeError(f"wash movie rating dependency not configured: {name}")
    return value


def AIManager(*args, **kwargs):
    return _dep("AIManager")(*args, **kwargs)


class WashMovieRatingMixin(
    WashMovieRatingResolveMixin,
    WashMovieRatingMatchMixin,
    WashMovieRatingSourcesMixin,
    WashMovieRatingTextUtilsMixin,
    WashMovieRatingAiLookupMixin,
):
    pass

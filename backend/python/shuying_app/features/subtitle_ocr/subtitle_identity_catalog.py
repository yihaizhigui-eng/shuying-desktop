# -*- coding: utf-8 -*-
"""Strict local catalog for source-backed subtitle role labels.

The catalog intentionally has no network client.  A caller first obtains and
caches one trusted movie metadata record, then passes that record here.  The
accepted TMDb-shaped fields mirror the official ``movie-credits`` response:
``cast[].id``, ``cast[].name``, ``cast[].original_name`` and
``cast[].character``.  See:
https://developer.themoviedb.org/reference/movie-credits
https://developer.themoviedb.org/openapi/tmdb-api.json

This module is deliberately conservative.  A visual candidate can become a
subtitle role only when all supplied actor / character / visual-description
claims match one unambiguous catalog entry *and* its same-field visual evidence
contains at least one frame ID. Free-form model guesses do not become names.
Unidentified people and devices use a source-backed semantic identity such as
``军官`` or ``收音机``; numbered placeholders are never user-visible labels.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any


SUBTITLE_IDENTITY_CATALOG_VERSION = "subtitle-identity-catalog-v1"
# TMDb and Wikidata both expose a stable work id plus cast/character records.
# The bridge normalises either provider into this same closed catalogue before
# a visual name can change subtitle text.
TRUSTED_METADATA_PROVIDERS = frozenset({"tmdb", "wikidata"})

EXPLICIT_SUBTITLE_IDENTITY_GROUPS = (
    ("人口特征", ("男人", "女人", "男子", "女子", "老人", "老爷爷", "老奶奶", "大爷", "大娘", "男孩", "女孩", "小孩", "孩子", "婴儿")),
    ("亲属关系", ("母亲", "父亲", "妈妈", "爸爸", "妻子", "丈夫", "儿子", "女儿", "哥哥", "姐姐", "弟弟", "妹妹", "爷爷", "奶奶", "外公", "外婆", "叔叔", "阿姨", "公公", "婆婆")),
    (
        "职业社会身份",
        (
            "警察", "警官", "交警", "保安", "医生", "护士", "老师", "学生", "校长", "老板", "经理", "秘书", "助理", "司机",
            "服务员", "店员", "顾客", "客户", "男客户", "女客户", "业主", "男业主", "女业主", "收银员", "快递员", "外卖员", "记者", "主持人", "律师", "法官", "检察官", "消防员", "工人", "工友", "包工头", "设计师", "农民",
            "厨师", "乘客", "售票员", "导游", "管家", "保姆", "邻居", "众人", "群众",
        ),
    ),
    (
        "军政古装身份",
        (
            "士兵", "军官", "警卫", "警卫员", "传令兵", "侍卫", "随从", "副官", "参谋", "军需官", "警卫排",
            "皇帝", "皇后", "太监", "宫女", "公主", "王爷", "陛下", "皇上", "小姐", "少爷",
            "夫人", "将军", "师父", "和尚", "方丈", "侍女", "丫鬟", "书童", "掌柜", "伙计",
        ),
    ),
    ("企业社会身份", ("总裁", "副总", "董事长", "部长", "领导", "富二代", "少东家", "秘书")),
    (
        "非人物声源",
        (
            "手机", "电话", "电话男声", "电话女声", "电视", "广播", "广播男声", "广播女声", "收音机", "音响", "音乐盒", "电脑", "平板", "对讲机", "门铃", "导航",
            "车载导航", "系统提示", "语音助手", "机器人", "玩偶",
        ),
    ),
)
EXPLICIT_SUBTITLE_IDENTITY_LABELS = tuple(
    dict.fromkeys(label for _group, labels in EXPLICIT_SUBTITLE_IDENTITY_GROUPS for label in labels)
)
LOW_INFORMATION_SUBTITLE_IDENTITY_LABELS = frozenset(
    {
        "原片", "原声", "电影原声", "原声对白", "未知", "未知角色", "未知人物", "角色", "角色名", "人物", "人物名",
        "说话人", "未知说话人", "不明说话人", "不明角色", "不明人物", "未确认", "无法确认", "不确定", "某人", "路人", "路人甲", "路人乙",
        "配角", "主角", "男主", "男主角", "女主", "女主角", "旁白", "解说", "对白", "他", "她",
    }
)

_TITLE_DECORATION_RE = re.compile(
    r"(?:电影|影片|完整版|预告片|片段|解说|字幕|国语|粤语|普通话|高清|蓝光|"
    r"超清|官方|剪辑|cut|clip|trailer|teaser|1080p|720p|2160p|4k|8k)",
    flags=re.IGNORECASE,
)
_TITLE_WRAPPER_RE = re.compile(r"[\s《》<>【】\[\]（）(){}“”\"'‘’·・:：/\\|_\-—–.,，。!！?？#]+")
_IDENTITY_SEPARATOR_RE = re.compile(r"[\s《》<>【】\[\]（）(){}“”\"'‘’·・:：/\\|_\-—–.,，。!！?？#]+")

_GENERIC_IDENTITY_KEYS = frozenset(
    {
        "unknown",
        "unknowncharacter",
        "character",
        "speaker",
        "narrator",
        "thenarrator",
        "voice",
        "person",
        "people",
        "man",
        "woman",
        "male",
        "female",
        "extra",
        "background",
        "spectator",
        "audience",
        "player",
        "viewer",
        "角色",
        "未知",
        "未知角色",
        "说话人",
        "旁白",
        "原声",
        "人物",
        "路人",
        "群众",
        "观众",
        "球迷",
        "男",
        "女",
        "男人",
        "女人",
        "男主",
        "女主",
        "主角",
        "队员",
        "球员",
        "学生",
        "士兵",
        "警察",
        "保安",
        "服务员",
        "主持人",
        "医生",
        "护士",
    }
) | frozenset(EXPLICIT_SUBTITLE_IDENTITY_LABELS)
_GENERIC_IDENTITY_PATTERN = re.compile(
    r"^(?:配角|角色|人物|说话人|speaker|character).*$",
    flags=re.IGNORECASE,
)


_PLAIN_CJK_IDENTITY_RE = re.compile(r"^[\u3400-\u9fff]{2,16}$")
_LATIN_PROPER_IDENTITY_RE = re.compile(r"^[A-Z][a-z]+(?:[ '\-][A-Z][a-z]+)*$")
# These are bounded role descriptions, not personal names. A bare CJK token
# such as a plausible two-to-four-character name remains catalog-gated.
_DESCRIPTIVE_ROLE_SUFFIXES = (
    "队员",
    "队长",
    "警察",
    "警官",
    "医生",
    "护士",
    "老师",
    "老板",
    "先生",
    "女士",
    "男人",
    "女人",
    "男孩",
    "女孩",
    "小孩",
    "孩子",
    "旁白",
    "声音",
    "电话",
    "大哥",
    "大姐",
    "哥哥",
    "姐姐",
    "叔",
    "姨",
)


@dataclass(frozen=True)
class SubtitleIdentityCatalogSource:
    """Stable provenance required before a record is treated as trusted."""

    provider: str
    record_id: str

    def as_dict(self) -> dict[str, str]:
        return {"provider": self.provider, "recordId": self.record_id}


@dataclass(frozen=True)
class CanonicalSubtitleIdentityRole:
    """One actor-to-character mapping from a trusted metadata record."""

    actor_id: str
    actor_name: str
    character: str
    actor_keys: frozenset[str]
    character_keys: frozenset[str]
    visual_alias_keys: frozenset[str]


@dataclass(frozen=True)
class SubtitleIdentityCatalog:
    """Validated title aliases and canonical cast/character labels."""

    version: str
    source: SubtitleIdentityCatalogSource
    title: str
    title_keys: frozenset[str]
    roles: tuple[CanonicalSubtitleIdentityRole, ...]


def _clean_text(value: Any) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(value or ""))).strip()


def _identity_key(value: Any) -> str:
    return _IDENTITY_SEPARATOR_RE.sub("", _clean_text(value)).casefold()


_EXPLICIT_SUBTITLE_IDENTITY_KEYS = frozenset(
    _identity_key(label) for label in EXPLICIT_SUBTITLE_IDENTITY_LABELS
)
_LOW_INFORMATION_SUBTITLE_IDENTITY_KEYS = frozenset(
    _identity_key(label) for label in LOW_INFORMATION_SUBTITLE_IDENTITY_LABELS
)


def is_explicit_subtitle_identity_label(value: Any) -> bool:
    """Return whether a label is an approved specific identity or sound source."""

    return _identity_key(value) in _EXPLICIT_SUBTITLE_IDENTITY_KEYS


def is_low_information_subtitle_identity_label(value: Any) -> bool:
    """Reject placeholders that never communicate a usable speaker identity."""

    key = _identity_key(value)
    if not key or key in _LOW_INFORMATION_SUBTITLE_IDENTITY_KEYS:
        return True
    return bool(
        re.fullmatch(
            r"(?:(?:配角|角色|人物|说话人|speaker|character).*|(?:spk|s)[_#-]?[0-9０-９一二三四五六七八九十百]{0,3})",
            key,
            flags=re.IGNORECASE,
        )
    )


def is_usable_subtitle_identity_label(value: Any) -> bool:
    """Shared acceptance gate for every user-visible subtitle role label."""

    return not is_low_information_subtitle_identity_label(value)


def format_explicit_subtitle_identity_labels() -> str:
    """Render the model/UI help text from the same accepted-label source."""

    return "；".join(f"{group}：{'/'.join(labels)}" for group, labels in EXPLICIT_SUBTITLE_IDENTITY_GROUPS)


def normalize_subtitle_identity_title(value: Any) -> str:
    """Return a comparison key for a movie title or a decorated file title."""

    text = _clean_text(value)
    text = re.sub(r"\.(?:mp4|mkv|mov|avi|webm|flv)$", "", text, flags=re.IGNORECASE)
    text = _TITLE_DECORATION_RE.sub("", text)
    return _TITLE_WRAPPER_RE.sub("", text).casefold()


def is_generic_subtitle_identity_label(value: Any) -> bool:
    """Reject labels that are not a stable, viewer-useful identity."""

    key = _identity_key(value)
    return not key or key in _GENERIC_IDENTITY_KEYS or bool(_GENERIC_IDENTITY_PATTERN.fullmatch(key))


def subtitle_identity_label_requires_trusted_catalog(value: Any) -> bool:
    """Whether a concrete-looking identity needs a closed role catalogue.

    Same-clip frames prove that a person is visible, but not that an ASR token
    is that person's name. Bare Chinese and title-cased Latin personal-name
    shapes are therefore unsafe unless a trusted cast/role record confirms
    them. Bounded descriptive roles remain available to the visual policy.
    """

    text = _clean_text(value)
    if not text or is_generic_subtitle_identity_label(text):
        return False
    compact = _identity_key(text)
    if _PLAIN_CJK_IDENTITY_RE.fullmatch(compact):
        return not any(compact.endswith(_identity_key(suffix)) for suffix in _DESCRIPTIVE_ROLE_SUFFIXES)
    return bool(_LATIN_PROPER_IDENTITY_RE.fullmatch(text))


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _text_values(value: Any, *, title_keys: Sequence[str] = ()) -> list[str]:
    """Collect scalar titles/aliases without recursively accepting arbitrary data."""

    if isinstance(value, str):
        return [_clean_text(value)] if _clean_text(value) else []
    if isinstance(value, Mapping):
        result: list[str] = []
        for key in title_keys:
            result.extend(_text_values(value.get(key), title_keys=title_keys))
        return result
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        result = []
        for item in value:
            result.extend(_text_values(item, title_keys=title_keys))
        return result
    return []


def _unique_texts(values: Iterable[Any], *, normalizer) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        text = _clean_text(raw)
        key = normalizer(text)
        if not text or not key or key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def _source_from_record(record: Mapping[str, Any]) -> SubtitleIdentityCatalogSource:
    raw = _mapping(record.get("source") or record.get("provenance"))
    provider = _identity_key(raw.get("provider") or raw.get("name"))
    provider = {"themoviedb": "tmdb", "themoviedatabase": "tmdb"}.get(provider, provider)
    record_id = _clean_text(raw.get("recordId") or raw.get("record_id") or raw.get("id"))
    if provider not in TRUSTED_METADATA_PROVIDERS:
        raise ValueError("subtitle identity catalog requires an approved metadata provider")
    if not record_id:
        raise ValueError("subtitle identity catalog requires a stable source record ID")
    return SubtitleIdentityCatalogSource(provider=provider, record_id=record_id)


def _title_from_record(record: Mapping[str, Any]) -> tuple[str, list[str]]:
    raw_title = record.get("title") or record.get("name")
    canonical_candidates = _text_values(raw_title, title_keys=("canonical", "title", "name"))
    if not canonical_candidates and isinstance(raw_title, str):
        canonical_candidates = [_clean_text(raw_title)]
    title = next((item for item in canonical_candidates if normalize_subtitle_identity_title(item)), "")
    if not title:
        raise ValueError("subtitle identity catalog requires a non-empty title")

    aliases: list[Any] = [title]
    for key in ("original_title", "originalTitle", "aliases", "titleAliases"):
        aliases.extend(_text_values(record.get(key), title_keys=("title", "name", "original_title", "originalTitle")))
    for key in ("alternative_titles", "alternativeTitles"):
        aliases.extend(
            _text_values(
                record.get(key),
                title_keys=("title", "name", "original_title", "originalTitle", "titles"),
            )
        )
    if isinstance(raw_title, Mapping):
        aliases.extend(_text_values(raw_title.get("aliases"), title_keys=("title", "name")))
    return title, _unique_texts(aliases, normalizer=normalize_subtitle_identity_title)


def _cast_rows(record: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    credits = _mapping(record.get("credits"))
    raw = credits.get("cast")
    if raw is None:
        raw = record.get("cast")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return []
    return [_mapping(item) for item in raw if isinstance(item, Mapping)]


def _first_text(row: Mapping[str, Any], keys: Sequence[str]) -> str:
    for key in keys:
        value = _clean_text(row.get(key))
        if value:
            return value
    return ""


def _role_from_cast(row: Mapping[str, Any]) -> CanonicalSubtitleIdentityRole | None:
    actor_id = _first_text(row, ("personId", "person_id", "id"))
    actor_name = _first_text(row, ("actorName", "actor_name", "name"))
    character = _first_text(row, ("character", "characterName", "character_name", "role"))
    if not actor_id or not actor_name or not character or is_generic_subtitle_identity_label(character):
        return None

    actor_aliases: list[Any] = [actor_name]
    for key in ("original_name", "originalName", "aliases", "alsoKnownAs", "also_known_as", "actorAliases"):
        actor_aliases.extend(_text_values(row.get(key)))
    character_aliases: list[Any] = [character]
    for key in ("characterAliases", "character_aliases", "roleAliases", "role_aliases"):
        character_aliases.extend(_text_values(row.get(key)))
    visual_aliases: list[Any] = []
    for key in ("visualAliases", "visual_aliases", "visualIdentityAliases", "visual_identity_aliases"):
        visual_aliases.extend(_text_values(row.get(key)))

    actor_keys = frozenset(_identity_key(item) for item in actor_aliases if _identity_key(item))
    character_keys = frozenset(
        _identity_key(item)
        for item in character_aliases
        if _identity_key(item) and not is_generic_subtitle_identity_label(item)
    )
    visual_alias_keys = frozenset(
        _identity_key(item)
        for item in visual_aliases
        if _identity_key(item) and not is_generic_subtitle_identity_label(item)
    )
    if not actor_keys or not character_keys:
        return None
    return CanonicalSubtitleIdentityRole(
        actor_id=actor_id,
        actor_name=actor_name,
        character=character,
        actor_keys=actor_keys,
        character_keys=character_keys,
        visual_alias_keys=visual_alias_keys,
    )


def parse_trusted_subtitle_identity_catalog(record: Mapping[str, Any]) -> SubtitleIdentityCatalog:
    """Validate one cached official title/credits record into a pure catalog.

    The caller owns fetch freshness and provider authentication.  Requiring a
    provider and its stable record ID keeps an arbitrary prompt/model response
    from silently becoming a source of canonical role labels.
    """

    if not isinstance(record, Mapping):
        raise ValueError("subtitle identity catalog record must be an object")
    source = _source_from_record(record)
    title, aliases = _title_from_record(record)
    roles = tuple(role for row in _cast_rows(record) if (role := _role_from_cast(row)) is not None)
    if not roles:
        raise ValueError("subtitle identity catalog requires at least one non-generic cast character")
    title_keys = frozenset(normalize_subtitle_identity_title(value) for value in aliases if normalize_subtitle_identity_title(value))
    return SubtitleIdentityCatalog(
        version=SUBTITLE_IDENTITY_CATALOG_VERSION,
        source=source,
        title=title,
        title_keys=title_keys,
        roles=roles,
    )


def catalog_matches_subtitle_identity_title(catalog: SubtitleIdentityCatalog, title_or_filename: Any) -> bool:
    """Match only a full normalized title/known alias; never a substring."""

    if not isinstance(catalog, SubtitleIdentityCatalog):
        return False
    key = normalize_subtitle_identity_title(title_or_filename)
    return bool(key and key in catalog.title_keys)


def trusted_catalog_supports_subtitle_identity_label(
    catalog: SubtitleIdentityCatalog | None,
    identity: Any,
) -> bool:
    """Return true only for one unambiguous canonical character entry."""

    if not isinstance(catalog, SubtitleIdentityCatalog):
        return False
    key = _identity_key(identity)
    if not key or is_generic_subtitle_identity_label(identity):
        return False
    matched_actor_ids = {
        role.actor_id
        for role in catalog.roles
        if key in role.character_keys
    }
    return len(matched_actor_ids) == 1


def _candidate_field(candidate: Mapping[str, Any], keys: Sequence[str]) -> tuple[str, str] | None:
    values: list[tuple[str, str]] = []
    for key in keys:
        text = _clean_text(candidate.get(key))
        normalized = _identity_key(text)
        if text and normalized:
            values.append((key, text))
    if not values:
        return None
    distinct = {_identity_key(text) for _key, text in values}
    if len(distinct) != 1:
        return None
    return values[0]


def _frame_grounded_evidence(candidate: Mapping[str, Any], field_name: str, expected_value: str) -> bool:
    evidence = _mapping(candidate.get("evidence"))
    raw_frame_ids = evidence.get("frameIds")
    frame_ids = raw_frame_ids if isinstance(raw_frame_ids, Sequence) and not isinstance(raw_frame_ids, (str, bytes)) else []
    if not any(_clean_text(value) for value in frame_ids):
        return False
    if not _clean_text(evidence.get("reason")):
        return False
    evidence_value = _clean_text(evidence.get(field_name))
    return bool(evidence_value and _identity_key(evidence_value) == _identity_key(expected_value))


def _single_role(roles: Iterable[CanonicalSubtitleIdentityRole]) -> CanonicalSubtitleIdentityRole | None:
    unique = {role.actor_id: role for role in roles}
    return next(iter(unique.values())) if len(unique) == 1 else None


def resolve_subtitle_identity_catalog_candidate(
    catalog: SubtitleIdentityCatalog,
    candidate: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Map a frame-grounded visual candidate to exactly one canonical role.

    Actor names, explicit character names and visual descriptions each use
    exact normalized matching.  Supplying more than one claim is allowed only
    when every claim resolves to the same cast record.  This makes conflicts,
    alias collisions and unsupported free text safe no-ops.
    """

    if not isinstance(catalog, SubtitleIdentityCatalog) or not isinstance(candidate, Mapping):
        return None
    claims = (
        ("actor", ("actorName", "actor", "personName", "person"), "actorName", "actor_keys"),
        ("character", ("characterName", "character", "role", "identity"), "characterName", "character_keys"),
        ("visualAlias", ("description", "visualDescription"), "description", "visual_alias_keys"),
    )
    resolved_claims: list[tuple[str, str, CanonicalSubtitleIdentityRole]] = []
    for kind, candidate_keys, evidence_key, role_key in claims:
        field = _candidate_field(candidate, candidate_keys)
        if field is None:
            continue
        _provided_key, value = field
        if is_generic_subtitle_identity_label(value):
            return None
        if not _frame_grounded_evidence(candidate, evidence_key, value):
            return None
        normalized = _identity_key(value)
        matching_roles = [role for role in catalog.roles if normalized in getattr(role, role_key)]
        role = _single_role(matching_roles)
        if role is None:
            return None
        resolved_claims.append((kind, value, role))
    if not resolved_claims:
        return None
    chosen_role = resolved_claims[0][2]
    if any(item[2].actor_id != chosen_role.actor_id for item in resolved_claims[1:]):
        return None
    if is_generic_subtitle_identity_label(chosen_role.character):
        return None
    kind, value, _role = resolved_claims[0]
    return {
        "identity": chosen_role.character,
        "source": catalog.source.as_dict(),
        "catalogTitle": catalog.title,
        "match": {"kind": kind, "value": value, "actorId": chosen_role.actor_id},
    }


__all__ = [
    "CanonicalSubtitleIdentityRole",
    "EXPLICIT_SUBTITLE_IDENTITY_GROUPS",
    "EXPLICIT_SUBTITLE_IDENTITY_LABELS",
    "LOW_INFORMATION_SUBTITLE_IDENTITY_LABELS",
    "SUBTITLE_IDENTITY_CATALOG_VERSION",
    "SubtitleIdentityCatalog",
    "SubtitleIdentityCatalogSource",
    "TRUSTED_METADATA_PROVIDERS",
    "catalog_matches_subtitle_identity_title",
    "format_explicit_subtitle_identity_labels",
    "is_explicit_subtitle_identity_label",
    "is_generic_subtitle_identity_label",
    "is_low_information_subtitle_identity_label",
    "is_usable_subtitle_identity_label",
    "normalize_subtitle_identity_title",
    "parse_trusted_subtitle_identity_catalog",
    "resolve_subtitle_identity_catalog_candidate",
    "subtitle_identity_label_requires_trusted_catalog",
    "trusted_catalog_supports_subtitle_identity_label",
]

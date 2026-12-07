"""Project configuration: show type, guest display name, guest public profile facts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


class ConfigError(ValueError):
    """Raised when a project configuration file is incomplete or malformed."""


@dataclass(frozen=True)
class GuestFact:
    fact_id: str
    label: str
    text: str
    anchors: tuple[str, ...] = ()


@dataclass(frozen=True)
class RedactTerm:
    term: str
    mask: str


@dataclass(frozen=True)
class ProjectConfig:
    project_id: str
    show_name: str
    show_type: str
    show_type_label: str
    guest_display_name: str
    guest_facts: tuple[GuestFact, ...]
    allowed_brands: tuple[str, ...]
    redact_terms: tuple[RedactTerm, ...]

    def fact_map(self) -> dict[str, GuestFact]:
        return {fact.text: fact for fact in self.guest_facts}

    def fact_by_id(self) -> dict[str, GuestFact]:
        return {fact.fact_id: fact for fact in self.guest_facts}

    def guest_source_text(self) -> str:
        return "\n".join(fact.text for fact in self.guest_facts)


def _require(data: dict, key: str) -> object:
    if key not in data:
        raise ConfigError(f"missing key: {key}")
    return data[key]


def config_from_dict(data: dict) -> ProjectConfig:
    """Build and validate a project configuration from a decoded JSON object."""
    if not isinstance(data, dict):
        raise ConfigError("project config must be a JSON object")
    project_id = str(_require(data, "project_id"))
    show_name = str(_require(data, "show_name"))
    show_type = str(_require(data, "show_type"))
    show_type_label = str(_require(data, "show_type_label"))
    guest = _require(data, "guest")
    if not isinstance(guest, dict):
        raise ConfigError("guest must be an object")
    guest_name = str(_require(guest, "display_name"))
    raw_facts = _require(guest, "facts")
    if not isinstance(raw_facts, list) or not raw_facts:
        raise ConfigError("guest.facts must be a non-empty list")
    facts: list[GuestFact] = []
    seen_ids: set[str] = set()
    for item in raw_facts:
        if not isinstance(item, dict):
            raise ConfigError("each guest fact must be an object")
        fact_id = str(_require(item, "fact_id"))
        label = str(_require(item, "label"))
        text = str(_require(item, "text")).strip()
        if fact_id in seen_ids:
            raise ConfigError(f"duplicate fact_id: {fact_id}")
        if not text:
            raise ConfigError(f"empty fact text: {fact_id}")
        if any(sep in text for sep in ("，", ",", "；", ";")):
            raise ConfigError(f"fact text must be a single clause without separators: {fact_id}")
        raw_anchors = item.get("anchors", [])
        if raw_anchors is None:
            raw_anchors = []
        if not isinstance(raw_anchors, list):
            raise ConfigError(f"anchors must be a list: {fact_id}")
        anchors = tuple(str(anchor).strip() for anchor in raw_anchors)
        if not anchors:
            anchors = (text,)
        for anchor in anchors:
            if len(anchor) < 2 or anchor not in text:
                raise ConfigError(f"anchor must be a >=2 char substring of the fact text: {fact_id} / {anchor}")
        seen_ids.add(fact_id)
        facts.append(GuestFact(fact_id=fact_id, label=label, text=text, anchors=anchors))
    brands = _require(data, "allowed_brands")
    if not isinstance(brands, list) or not brands:
        raise ConfigError("allowed_brands must be a non-empty list")
    raw_terms = data.get("redact_terms", [])
    if not isinstance(raw_terms, list):
        raise ConfigError("redact_terms must be a list")
    terms: list[RedactTerm] = []
    for item in raw_terms:
        if not isinstance(item, dict):
            raise ConfigError("each redact term must be an object")
        terms.append(RedactTerm(term=str(_require(item, "term")), mask=str(_require(item, "mask"))))
    if not project_id or not show_name or not show_type_label or not guest_name:
        raise ConfigError("project_id, show_name, show_type_label and guest.display_name must be non-empty")
    return ProjectConfig(
        project_id=project_id,
        show_name=show_name,
        show_type=show_type,
        show_type_label=show_type_label,
        guest_display_name=guest_name,
        guest_facts=tuple(facts),
        allowed_brands=tuple(str(brand) for brand in brands),
        redact_terms=tuple(terms),
    )


def load_config(path: str | Path) -> ProjectConfig:
    with Path(path).open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return config_from_dict(data)

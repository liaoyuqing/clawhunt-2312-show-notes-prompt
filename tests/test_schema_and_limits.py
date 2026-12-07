"""Acceptance 1: five fictional samples validate against the JSON Schema, limits hold."""

from __future__ import annotations

import json

import pytest

from show_notes.generator import GenerationRequest, generate
from show_notes.providers import MockShowNotesProvider
from show_notes.schema import (
    GUEST_BIO_MAX,
    HIGHLIGHT_MAX,
    INTRO_MAX,
    INTRO_MIN,
    PROMPT_VERSION,
    TITLE_MAX,
    validate_document,
)

from datetime import datetime, timezone

EPISODES = ("ep01", "ep02", "ep03", "ep04", "ep05")
FIXED_NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize("key", EPISODES)
def test_sample_matches_schema(make_episode, key):
    episode = make_episode(key)
    assert validate_document(episode["document"]) == []
    assert episode["document"]["prompt_version"] == PROMPT_VERSION


@pytest.mark.parametrize("key", EPISODES)
def test_sample_field_limits(make_episode, key):
    document = make_episode(key)["document"]
    assert len(document["title_candidates"]) == 3
    assert all(len(title) <= TITLE_MAX for title in document["title_candidates"])
    assert INTRO_MIN <= len(document["intro"]) <= INTRO_MAX
    assert len(document["guest_bio"]) <= GUEST_BIO_MAX
    assert 3 <= len(document["highlights"]) <= 5
    assert all(len(item) <= HIGHLIGHT_MAX for item in document["highlights"])
    assert document["delivery"]["review_level"] == "L1"
    assert document["delivery"]["publish_blocked"] is True


@pytest.mark.parametrize(
    "mutate",
    [
        lambda doc: doc["title_candidates"].__setitem__(0, "标" * 29),
        lambda doc: doc.__setitem__("intro", "字" * 119),
        lambda doc: doc.__setitem__("guest_bio", "事实" * 41),
        lambda doc: doc.__setitem__("highlights", doc["highlights"][:2]),
        lambda doc: doc["timeline"][0].__setitem__("title", ""),
    ],
)
def test_schema_rejects_out_of_limit_fields(ep01, mutate):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    mutate(document)
    assert validate_document(document) != []


def test_regeneration_is_deterministic(ep01):
    request = GenerationRequest(
        episode_id="FX-PRJ-01",
        config=ep01["config"],
        transcript=ep01["transcript"],
        chapters=ep01["chapters"].chapters,
        chapter_status=ep01["chapters"].status,
    )
    first = generate(request, MockShowNotesProvider(), now=FIXED_NOW).document
    second = generate(request, MockShowNotesProvider(), now=FIXED_NOW).document
    assert json.dumps(first, sort_keys=True, ensure_ascii=False) == json.dumps(second, sort_keys=True, ensure_ascii=False)
    assert first == ep01["document"]


def test_three_title_candidates_pass(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    assert len(document["title_candidates"]) == 3
    result = postchecker(ep01, document)
    assert not [item for item in result.violations if item.code == "title_count"]


def test_four_title_candidates_are_rejected(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["title_candidates"].append("第四个标题")
    assert len(document["title_candidates"]) == 4
    assert validate_document(document) != []
    result = postchecker(ep01, document)
    assert result.ok is False
    violations = [item for item in result.violations if item.code == "title_count"]
    assert violations
    assert "必须恰好 3 条" in violations[0].message()

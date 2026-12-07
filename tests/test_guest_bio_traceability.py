"""Acceptance 2: guest_bio covers configured facts and never invents entities."""

from __future__ import annotations

import json

import pytest

from show_notes.cli import main

EPISODES = ("ep01", "ep02", "ep03", "ep04", "ep05")


def _copy(document: dict) -> dict:
    return json.loads(json.dumps(document, ensure_ascii=False))


@pytest.mark.parametrize("key", EPISODES)
def test_sample_covers_name_and_every_anchor(make_episode, postchecker, key):
    episode = make_episode(key)
    bio = episode["document"]["guest_bio"]
    assert episode["config"].guest_display_name in bio
    for fact in episode["config"].guest_facts:
        for anchor in fact.anchors:
            assert anchor in bio, (fact.fact_id, anchor)
    result = postchecker(episode, episode["document"])
    assert not [item for item in result.violations if item.code.startswith("guest_bio")]


def test_connectors_and_reordering_are_allowed(ep01, postchecker):
    document = _copy(ep01["document"])
    facts = {fact.fact_id: fact.text for fact in ep01["config"].guest_facts}
    document["guest_bio"] = "，".join(
        [ep01["config"].guest_display_name, "现任", facts["g3"], facts["g2"], facts["g1"]]
    )
    result = postchecker(ep01, document)
    assert not [item for item in result.violations if item.code.startswith("guest_bio")]


def test_missing_fact_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    facts = [fact.text for fact in ep01["config"].guest_facts if fact.fact_id != "g2"]
    document["guest_bio"] = "，".join([ep01["config"].guest_display_name] + facts)
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "guest_bio_missing_fact" for item in result.violations)


def test_missing_guest_name_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["guest_bio"] = "，".join(fact.text for fact in ep01["config"].guest_facts)
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "guest_bio_missing_name" for item in result.violations)


def test_fabricated_title_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["guest_bio"] = document["guest_bio"] + "，前谷歌首席架构师"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "guest_bio_untraceable" for item in result.violations)


def test_fabricated_company_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["guest_bio"] = document["guest_bio"].replace("晨岭智造", "星河智造")
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code in ("guest_bio_missing_fact", "guest_bio_untraceable") for item in result.violations)


def test_over_limit_guest_bio_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["guest_bio"] = "晨岭智造联合创始人，" * 10
    result = postchecker(ep01, document)
    assert result.ok is False


def test_trace_table_covers_all_five_episodes(tmp_path):
    md_path = tmp_path / "guest_bio_trace.md"
    csv_path = tmp_path / "guest_bio_trace.csv"
    code = main(["trace", "--out-md", str(md_path), "--out-csv", str(csv_path)])
    assert code == 0
    lines = [line for line in csv_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1 + 20  # header + five episodes x (name + three facts)
    assert "UNMATCHED" not in csv_path.read_text(encoding="utf-8")
    assert ",name," in csv_path.read_text(encoding="utf-8")

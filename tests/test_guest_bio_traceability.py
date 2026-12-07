"""Acceptance 2: every guest_bio clause traces back to project configuration."""

from __future__ import annotations

import json

import pytest

from show_notes.cli import main

EPISODES = ("ep01", "ep02", "ep03", "ep04", "ep05")


@pytest.mark.parametrize("key", EPISODES)
def test_every_clause_is_a_configured_fact(make_episode, postchecker, key):
    episode = make_episode(key)
    clauses = [clause.strip() for clause in episode["document"]["guest_bio"].split("，")]
    known = episode["config"].fact_map()
    assert clauses
    for clause in clauses:
        assert clause in known, clause
    result = postchecker(episode, episode["document"])
    assert not [item for item in result.violations if item.code.startswith("guest_bio")]


def test_fabricated_title_is_rejected(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["guest_bio"] = document["guest_bio"] + "，前知名平台首席架构师"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "guest_bio_untraceable" for item in result.violations)


def test_over_limit_guest_bio_is_rejected(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["guest_bio"] = "晨岭智造联合创始人，" * 10
    result = postchecker(ep01, document)
    assert result.ok is False


def test_trace_table_covers_all_five_episodes(tmp_path):
    md_path = tmp_path / "guest_bio_trace.md"
    csv_path = tmp_path / "guest_bio_trace.csv"
    code = main(["trace", "--out-md", str(md_path), "--out-csv", str(csv_path)])
    assert code == 0
    lines = [line for line in csv_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 1 + 15  # header + five episodes x three facts
    assert "UNMATCHED" not in csv_path.read_text(encoding="utf-8")

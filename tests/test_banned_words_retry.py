"""Acceptance 3: absolute/endorsement wording is blocked and retried exactly once."""

from __future__ import annotations

import json

import pytest

from show_notes.generator import (
    GenerationRequest,
    MODEL_KEYS,
    ShowNotesRejected,
    generate,
)
from show_notes.providers import ScriptedProvider
from show_notes.queue import ReviewQueue

from datetime import datetime, timezone

FIXED_NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)
BAD_TERMS = ("保证", "最好", "第一")


def _payload(episode: dict) -> dict:
    return {key: episode["document"][key] for key in MODEL_KEYS}


def _with_bad_term(episode: dict, term: str) -> str:
    payload = _payload(episode)
    payload["intro"] = payload["intro"][:-1] + f"，{term}。"
    return json.dumps(payload, ensure_ascii=False)


def _clean(episode: dict) -> str:
    return json.dumps(_payload(episode), ensure_ascii=False)


def _request(episode: dict) -> GenerationRequest:
    return GenerationRequest(
        episode_id=episode["document"]["episode_id"],
        config=episode["config"],
        transcript=episode["transcript"],
        chapters=episode["chapters"].chapters,
        chapter_status=episode["chapters"].status,
    )


@pytest.mark.parametrize("term", BAD_TERMS)
def test_banned_term_blocks_first_attempt_then_retry_succeeds(ep01, term):
    provider = ScriptedProvider([_with_bad_term(ep01, term), _clean(ep01)])
    result = generate(_request(ep01), provider, now=FIXED_NOW)
    assert len(result.attempts) == 2
    assert result.attempts[0].ok is False
    assert result.attempts[1].ok is True
    assert any(item["code"] == "banned_words" for item in result.attempts[0].violations)
    assert result.document["meta"]["attempts"] == 2
    assert provider.calls == 2


def test_repair_instruction_names_the_blocked_term(ep01):
    provider = ScriptedProvider([_with_bad_term(ep01, "保证"), _clean(ep01)])
    result = generate(_request(ep01), provider, now=FIXED_NOW)
    repair = result.attempts[0].repair_instruction
    assert "保证" in repair
    assert "修复要求" in repair


def test_two_failed_attempts_reject_the_draft(ep01, tmp_path):
    queue = ReviewQueue(tmp_path / "queue.jsonl")
    provider = ScriptedProvider([_with_bad_term(ep01, "最好"), _with_bad_term(ep01, "最好")])
    with pytest.raises(ShowNotesRejected) as error:
        generate(_request(ep01), provider, now=FIXED_NOW, queue=queue)
    rejected = error.value
    assert len(rejected.attempts) == 2
    assert all(attempt.ok is False for attempt in rejected.attempts)
    assert provider.calls == 2
    assert not (tmp_path / "queue.jsonl").exists()


@pytest.mark.parametrize(
    "term",
    ["最强", "顶级", "绝对", "唯一", "强烈推荐", "值得购买", "品质保证"],
)
def test_absolute_and_endorsement_terms_are_all_blocked(ep01, postchecker, term):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["highlights"][0] = term + "的产线方案"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "banned_words" for item in result.violations)


def test_ordinary_ordinal_is_not_a_false_positive(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["intro"] = document["intro"][:-1] + "，本期为系列第一部分。"
    result = postchecker(ep01, document)
    assert not [item for item in result.violations if item.code == "banned_words"]

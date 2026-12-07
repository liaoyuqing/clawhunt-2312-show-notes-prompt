"""Variance provider: deterministic injection of realistic LLM deviations.

These tests exist so the post-check is not validated only by the same rules that
built the samples. Each injection is a known real-world failure mode; the pipeline
must reject it, retry once, and either accept the repaired draft or refuse to enqueue.
"""

from __future__ import annotations

import json

import pytest

from datetime import datetime, timezone

from show_notes.generator import GenerationRequest, MODEL_KEYS, ShowNotesRejected, generate
from show_notes.providers import MockShowNotesProvider
from show_notes.queue import ReviewQueue

FIXED_NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)


class VarianceProvider(MockShowNotesProvider):
    """Wraps the local provider and injects one deviation into the next N calls."""

    def __init__(self, injection: str, repeat: int = 1) -> None:
        super().__init__()
        self.injection = injection
        self.repeat = repeat
        self.calls = 0

    def complete(self, prompt, request):
        payload = json.loads(super().complete(prompt, request))
        if self.calls < self.repeat:
            payload = _inject(payload, self.injection, request)
        self.calls += 1
        return json.dumps(payload, ensure_ascii=False)


def _inject(payload: dict, injection: str, request) -> dict:
    if injection == "long_title":
        payload["title_candidates"][0] = payload["title_candidates"][0] + "的延伸讨论与复盘补充"
    elif injection == "long_intro":
        payload["intro"] = payload["intro"] + "补" * (305 - len(payload["intro"]))
    elif injection == "fabricated_bio":
        payload["guest_bio"] = payload["guest_bio"] + "，前谷歌首席架构师"
    elif injection == "banned_word":
        payload["intro"] = payload["intro"][:-1] + "，保证有效。"
    elif injection == "noop":
        pass
    else:
        raise ValueError("unknown injection: " + injection)
    return payload


def _request(episode: dict) -> GenerationRequest:
    return GenerationRequest(
        episode_id=episode["document"]["episode_id"],
        config=episode["config"],
        transcript=episode["transcript"],
        chapters=episode["chapters"].chapters,
        chapter_status=episode["chapters"].status,
    )


@pytest.mark.parametrize(
    ("injection", "code"),
    [
        ("long_title", "title_too_long"),
        ("long_intro", "intro_length"),
        ("fabricated_bio", "guest_bio_untraceable"),
        ("banned_word", "banned_words"),
    ],
)
def test_single_deviation_is_blocked_then_repaired(ep01, injection, code):
    provider = VarianceProvider(injection, repeat=1)
    result = generate(_request(ep01), provider, now=FIXED_NOW)
    assert provider.calls == 2
    assert len(result.attempts) == 2
    assert result.attempts[0].ok is False
    assert any(item["code"] == code for item in result.attempts[0].violations)
    assert result.attempts[1].ok is True
    assert result.document["meta"]["attempts"] == 2


def test_intro_at_160_chars_is_within_the_documented_window(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["intro"] = "字" * 160
    result = postchecker(ep01, document)
    assert not [item for item in result.violations if item.code == "intro_length"]


def test_repeated_deviation_is_rejected_and_not_enqueued(ep01, tmp_path):
    queue = ReviewQueue(tmp_path / "queue.jsonl")
    provider = VarianceProvider("fabricated_bio", repeat=2)
    with pytest.raises(ShowNotesRejected) as error:
        generate(_request(ep01), provider, now=FIXED_NOW, queue=queue)
    assert len(error.value.attempts) == 2
    assert provider.calls == 2
    assert not (tmp_path / "queue.jsonl").exists()


def test_timeline_drop_is_caught_by_postcheck(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["timeline"] = document["timeline"][:-1]
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "timeline_mismatch" for item in result.violations)


def test_clean_variant_passes_without_retry(ep01):
    provider = VarianceProvider("noop", repeat=1)
    result = generate(_request(ep01), provider, now=FIXED_NOW)
    assert provider.calls == 1
    assert len(result.attempts) == 1
    assert result.attempts[0].ok is True

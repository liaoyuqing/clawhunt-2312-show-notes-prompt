"""Timeline is assembled from chapters by code and must stay verbatim."""

from __future__ import annotations

import json

from datetime import datetime, timezone

from show_notes.chapters import timeline_payload
from show_notes.generator import GenerationRequest, MODEL_KEYS, generate
from show_notes.providers import ScriptedProvider

FIXED_NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)


def test_committed_timeline_equals_chapter_source(ep01):
    assert ep01["document"]["timeline"] == timeline_payload(ep01["chapters"].chapters)


def test_rewritten_chapter_title_is_rejected(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["timeline"][1]["title"] = "改写过的章节标题"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "timeline_mismatch" for item in result.violations)


def test_dropped_chapter_is_rejected(ep01, postchecker):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["timeline"] = document["timeline"][:-1]
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "timeline_mismatch" for item in result.violations)


def test_model_supplied_timeline_is_ignored(ep01):
    payload = {key: ep01["document"][key] for key in MODEL_KEYS}
    payload["timeline"] = [{"start": "00:00", "end": "00:01", "title": "模型改写"}]
    provider = ScriptedProvider([json.dumps(payload, ensure_ascii=False)])
    request = GenerationRequest(
        episode_id=ep01["document"]["episode_id"],
        config=ep01["config"],
        transcript=ep01["transcript"],
        chapters=ep01["chapters"].chapters,
        chapter_status=ep01["chapters"].status,
    )
    result = generate(request, provider, now=FIXED_NOW)
    assert result.document["timeline"] == timeline_payload(ep01["chapters"].chapters)

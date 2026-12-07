"""Prompt version wiring and CLI exit codes."""

from __future__ import annotations

import json
from pathlib import Path

from show_notes.cli import main
from show_notes.prompt import load_template, render_prompt

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "samples"


def test_prompt_file_carries_version_and_limits():
    template = load_template()
    assert "ip.show_notes.v1" in template
    assert "120–300" in template
    assert "≤ 80" in template
    meta = json.loads((REPO_ROOT / "prompts" / "ip.show_notes.v1.meta.json").read_text(encoding="utf-8"))
    assert meta["prompt_version"] == "ip.show_notes.v1"
    assert meta["injected_fields"] == ["timeline"]


def test_rendered_prompt_contains_facts_and_chapters(ep01):
    prompt = render_prompt(
        ep01["config"],
        ep01["transcript"],
        ep01["chapters"].chapters,
        ep01["chapters"].status,
    )
    for fact in ep01["config"].guest_facts:
        assert fact.text in prompt
    assert ep01["chapters"].chapters[1].title in prompt
    assert "timeline" in prompt


def test_cli_validate_accepts_committed_sample():
    arguments = [
        "validate",
        "--output",
        str(SAMPLES / "outputs" / "ep01.show_notes.json"),
        "--config",
        str(SAMPLES / "project_configs" / "ep01.json"),
        "--transcript",
        str(SAMPLES / "transcripts" / "ep01.txt"),
        "--chapters",
        str(SAMPLES / "chapters" / "ep01.chapters.json"),
    ]
    assert main(arguments) == 0


def test_cli_validate_rejects_tampered_file(tmp_path, ep01):
    document = json.loads(json.dumps(ep01["document"], ensure_ascii=False))
    document["highlights"][0] = "行业第一的产线方案"
    tampered = tmp_path / "tampered.show_notes.json"
    tampered.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    arguments = [
        "validate",
        "--output",
        str(tampered),
        "--config",
        str(SAMPLES / "project_configs" / "ep01.json"),
        "--transcript",
        str(SAMPLES / "transcripts" / "ep01.txt"),
        "--chapters",
        str(SAMPLES / "chapters" / "ep01.chapters.json"),
    ]
    assert main(arguments) == 1


def test_cli_validate_samples_passes_all():
    assert main(["validate-samples"]) == 0

"""Shared fixtures: load one committed episode and run the post-check."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from show_notes.chapters import load_chapters
from show_notes.config import load_config
from show_notes.desensitize import desensitize
from show_notes.postcheck import run_postcheck

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "samples"
EPISODES = ("ep01", "ep02", "ep03", "ep04", "ep05")


def load_episode(key: str) -> dict:
    config = load_config(SAMPLES / "project_configs" / f"{key}.json")
    chapters = load_chapters(SAMPLES / "chapters" / f"{key}.chapters.json")
    transcript = (SAMPLES / "transcripts" / f"{key}.txt").read_text(encoding="utf-8")
    document = json.loads((SAMPLES / "outputs" / f"{key}.show_notes.json").read_text(encoding="utf-8"))
    return {
        "key": key,
        "config": config,
        "chapters": chapters,
        "transcript": transcript,
        "document": document,
    }


@pytest.fixture
def make_episode():
    return load_episode


@pytest.fixture
def ep01():
    return load_episode("ep01")


@pytest.fixture
def postchecker():
    def _check(episode: dict, document: dict):
        cleaned = desensitize(episode["transcript"], episode["config"].redact_terms)
        return run_postcheck(document, episode["config"], episode["chapters"].chapters, cleaned.text)

    return _check

"""Model providers: a deterministic local rules provider (default for samples/tests),
a scripted provider for retry tests, and an optional deployment-configured HTTP adapter.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Sequence

from .postcheck import MONEY_KEYWORDS, load_banned_lexicon

if TYPE_CHECKING:
    from .generator import GenerationRequest


class ProviderError(RuntimeError):
    """Raised when a provider cannot be used or returns unusable output."""


class MockBuildError(RuntimeError):
    """Raised when local sample fixtures do not contain enough clean narration."""


@dataclass
class ScriptedProvider:
    """Replays canned model responses; used to exercise rejection and retry paths."""

    responses: Sequence[str]
    name: str = "scripted"
    calls: int = 0

    def complete(self, prompt: str, request: "GenerationRequest") -> str:
        if self.calls >= len(self.responses):
            raise ProviderError("scripted provider ran out of responses")
        response = self.responses[self.calls]
        self.calls += 1
        return response


class MockShowNotesProvider:
    """Deterministic local rules "model": no network, no random numbers.

    It composes an intro from host narration sentences that already exist in the
    transcript, copies guest facts verbatim, and reuses chapter titles as highlights.
    This keeps the five committed sample outputs reproducible byte for byte.
    """

    name = "local-rules-v1"

    def __init__(self) -> None:
        self.lexicon = load_banned_lexicon()

    def complete(self, prompt: str, request: "GenerationRequest") -> str:
        payload = {
            "title_candidates": _title_candidates(request),
            "intro": self._intro(request),
            "guest_bio": _guest_bio(request),
            "highlights": _highlights(request),
        }
        return json.dumps(payload, ensure_ascii=False)

    def _intro(self, request: "GenerationRequest") -> str:
        sentences = [
            sentence
            for sentence in _host_sentences(request.transcript)
            if len(sentence) >= 10 and _is_safe(sentence, self.lexicon)
        ]
        chosen: list[str] = []
        total = 0
        for sentence in sentences:
            if total >= 120:
                break
            if total + len(sentence) > 300:
                break
            chosen.append(sentence)
            total += len(sentence)
        if total < 120:
            raise MockBuildError(f"host narration too short for intro: {total} chars")
        return "".join(chosen)


def _is_safe(sentence: str, lexicon) -> bool:
    if "[" in sentence:
        return False
    probe = sentence
    for entry in lexicon:
        for allowed in entry.allow:
            probe = probe.replace(allowed, "")
        if entry.term in probe:
            return False
    return not any(keyword in sentence for keyword in MONEY_KEYWORDS)


def _host_sentences(transcript: str) -> list[str]:
    sentences: list[str] = []
    for raw_line in transcript.splitlines():
        line = raw_line.strip()
        if not line.startswith("主持人："):
            continue
        body = line.split("：", 1)[1]
        for part in re.split(r"(?<=[。！？])", body):
            part = part.strip()
            if part:
                sentences.append(part)
    return sentences


def _topic(request: "GenerationRequest") -> str:
    for chapter in request.chapters:
        if not any(marker in chapter.title for marker in ("开场", "尾声", "预告", "收尾")):
            return chapter.title
    return request.chapters[0].title


def _title_candidates(request: "GenerationRequest") -> list[str]:
    config = request.config
    guest = config.guest_display_name
    topic = _topic(request)
    raw = [
        f"{config.show_name}｜{guest}：{topic}",
        f"对话{guest}：{topic}",
        f"{config.show_type_label}｜{topic}",
        f"{guest}谈{topic}",
        f"{config.show_name}｜{topic}",
    ]
    titles: list[str] = []
    for candidate in raw:
        trimmed = candidate[:28]
        if trimmed and trimmed not in titles:
            titles.append(trimmed)
    return titles[:3]


def _guest_bio(request: "GenerationRequest") -> str:
    pieces: list[str] = [request.config.guest_display_name]
    for fact in request.config.guest_facts:
        candidate = "，".join(pieces + [fact.text])
        if len(candidate) <= 80:
            pieces.append(fact.text)
    if len(pieces) == 1 and request.config.guest_facts:
        raise MockBuildError("guest name plus no fact fits into the guest_bio limit")
    return "，".join(pieces)


def _highlights(request: "GenerationRequest") -> list[str]:
    chapter_titles = [
        chapter.title
        for chapter in request.chapters
        if not any(marker in chapter.title for marker in ("开场", "尾声", "预告", "收尾"))
    ]
    if len(chapter_titles) < 3:
        chapter_titles = [chapter.title for chapter in request.chapters]
    return [title[:40] for title in chapter_titles[:4]]


class ChatCompletionProvider:
    """Optional adapter for a deployment-configured OpenAI-compatible endpoint.

    Credentials and the endpoint come only from environment variables; nothing is
    hard-coded and no vendor SDK is bundled. Tests and samples use the local rules
    provider, so this adapter is not exercised by the offline test suite.
    """

    name = "http-chat-completion"

    def __init__(self, model: str | None = None) -> None:
        self.base_url = os.environ.get("SHOW_NOTES_LLM_BASE_URL", "").rstrip("/")
        self.api_key = os.environ.get("SHOW_NOTES_LLM_API_KEY", "")
        self.model = model or os.environ.get("SHOW_NOTES_LLM_MODEL", "")
        if not (self.base_url and self.api_key and self.model):
            raise ProviderError("SHOW_NOTES_LLM_BASE_URL, SHOW_NOTES_LLM_API_KEY and SHOW_NOTES_LLM_MODEL are required")

    def complete(self, prompt: str, request: "GenerationRequest") -> str:
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "messages": [{"role": "user", "content": prompt}],
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        http_request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.api_key},
            method="POST",
        )
        with urllib.request.urlopen(http_request, timeout=120) as response:
            decoded = json.loads(response.read().decode("utf-8"))
        try:
            return decoded["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"unexpected chat completion response: {exc}") from exc

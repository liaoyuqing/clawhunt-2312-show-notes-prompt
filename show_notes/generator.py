"""Orchestration: desensitize input, render prompt, call provider, post-check, retry once."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .chapters import Chapter, timeline_payload
from .config import ProjectConfig
from .desensitize import DesensitizeResult, desensitize
from .postcheck import (
    Violation,
    load_banned_lexicon,
    load_brand_watchlist,
    run_postcheck,
)
from .prompt import load_template, render_prompt
from .queue import ReviewQueue
from .schema import PROMPT_VERSION

MODEL_KEYS = ("title_candidates", "intro", "guest_bio", "highlights")


class ParseError(ValueError):
    """Raised when model output is not the requested JSON object."""


@dataclass(frozen=True)
class GenerationRequest:
    episode_id: str
    config: ProjectConfig
    transcript: str
    chapters: tuple[Chapter, ...]
    chapter_status: str = "draft"


@dataclass(frozen=True)
class Attempt:
    attempt: int
    ok: bool
    violations: tuple[dict[str, str], ...]
    repair_instruction: str
    raw: str


@dataclass
class GenerationResult:
    document: dict[str, Any]
    attempts: tuple[Attempt, ...]
    sanitized_text: str
    prompt: str
    desensitize_counts: dict[str, int]
    queue_entry: dict[str, Any] | None = None


class ShowNotesRejected(RuntimeError):
    """Raised when both generation attempts fail the post-check."""

    def __init__(self, attempts: tuple[Attempt, ...], prompt: str, sanitized_text: str) -> None:
        self.attempts = attempts
        self.prompt = prompt
        self.sanitized_text = sanitized_text
        self.violations = attempts[-1].violations if attempts else ()
        super().__init__(f"show notes rejected after {len(attempts)} attempt(s)")


def parse_model_output(raw: str) -> dict[str, Any]:
    """Strip an optional code fence, decode JSON, and keep only model-authored keys."""
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ParseError(f"invalid JSON: {exc.msg} at position {exc.pos}") from exc
    if not isinstance(data, dict):
        raise ParseError("model output must be a JSON object")
    missing = [key for key in MODEL_KEYS if key not in data]
    if missing:
        raise ParseError("missing keys: " + ", ".join(missing))
    return {key: data[key] for key in MODEL_KEYS}


def assemble_document(
    parsed: dict[str, Any],
    request: GenerationRequest,
    now: datetime,
    attempt: int,
    provider_name: str,
    transcript_chars: int,
) -> dict[str, Any]:
    generated_at = now.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "prompt_version": PROMPT_VERSION,
        "episode_id": request.episode_id,
        "title_candidates": parsed["title_candidates"],
        "intro": parsed["intro"],
        "guest_bio": parsed["guest_bio"],
        "highlights": parsed["highlights"],
        "timeline": timeline_payload(request.chapters),
        "delivery": {
            "review_level": "L1",
            "staff_confirmed": False,
            "guest_confirmed": False,
            "publish_blocked": True,
        },
        "meta": {
            "generated_at": generated_at,
            "attempts": attempt,
            "provider": provider_name,
            "sanitized": True,
            "source": {
                "transcript_chars": transcript_chars,
                "chapter_count": len(request.chapters),
            },
        },
    }


def build_repair_instruction(violations: list[Violation]) -> str:
    lines = [
        "",
        "===== 修复要求（自动后置检查未通过）=====",
        "上一次输出存在下列问题。请修正后重新输出完整 JSON，不要解释，不要输出 JSON 以外的内容：",
    ]
    for index, violation in enumerate(violations[:20], 1):
        lines.append(f"{index}. {violation.message()}")
    return "\n".join(lines)


def generate(
    request: GenerationRequest,
    provider,
    now: datetime | None = None,
    queue: ReviewQueue | None = None,
    template: str | None = None,
) -> GenerationResult:
    """Generate a draft, retry once on post-check failure, and enqueue only accepted output."""
    now = now or datetime.now(timezone.utc)
    desensitized: DesensitizeResult = desensitize(request.transcript, request.config.redact_terms)
    template = template if template is not None else load_template()
    prompt = render_prompt(request.config, desensitized.text, request.chapters, request.chapter_status, template)
    lexicon = load_banned_lexicon()
    watchlist = load_brand_watchlist()
    attempts: list[Attempt] = []
    repair = ""
    for attempt_number in (1, 2):
        raw = provider.complete(prompt + repair, request)
        try:
            parsed = parse_model_output(raw)
        except ParseError as exc:
            violations: list[Violation] = [Violation("invalid_json", "$", str(exc))]
        else:
            document = assemble_document(
                parsed,
                request,
                now,
                attempt_number,
                getattr(provider, "name", "unknown"),
                len(desensitized.text),
            )
            checked = run_postcheck(document, request.config, request.chapters, desensitized.text, lexicon, watchlist)
            if checked.ok:
                entry = queue.append(document, attempt_number, now) if queue is not None else None
                attempts.append(Attempt(attempt_number, True, (), "", raw))
                return GenerationResult(
                    document=document,
                    attempts=tuple(attempts),
                    sanitized_text=desensitized.text,
                    prompt=prompt,
                    desensitize_counts=desensitized.counts,
                    queue_entry=entry,
                )
            violations = list(checked.violations)
        repair = build_repair_instruction(violations)
        attempts.append(
            Attempt(
                attempt=attempt_number,
                ok=False,
                violations=tuple(violation.to_dict() for violation in violations),
                repair_instruction=repair,
                raw=raw,
            )
        )
    raise ShowNotesRejected(tuple(attempts), prompt, desensitized.text)

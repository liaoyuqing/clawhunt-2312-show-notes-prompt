"""Chapter timeline input: draft or confirmed chapters, quoted verbatim into the output."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path


class ChapterError(ValueError):
    """Raised when a chapter file is malformed."""


TIME_RE = re.compile(r"^[0-9]{2}:[0-5][0-9]$")
CHAPTER_STATUSES = ("draft", "confirmed")


@dataclass(frozen=True)
class Chapter:
    start: str
    end: str
    title: str


@dataclass(frozen=True)
class ChapterSet:
    status: str
    chapters: tuple[Chapter, ...]


def chapters_from_dict(data: dict) -> ChapterSet:
    if not isinstance(data, dict):
        raise ChapterError("chapter file must be a JSON object")
    status = str(data.get("status", ""))
    if status not in CHAPTER_STATUSES:
        raise ChapterError(f"status must be one of {CHAPTER_STATUSES}")
    raw = data.get("chapters")
    if not isinstance(raw, list) or not raw:
        raise ChapterError("chapters must be a non-empty list")
    chapters: list[Chapter] = []
    previous_start = ""
    for item in raw:
        if not isinstance(item, dict):
            raise ChapterError("each chapter must be an object")
        start = str(item.get("start", ""))
        end = str(item.get("end", ""))
        title = str(item.get("title", "")).strip()
        if not TIME_RE.match(start) or not TIME_RE.match(end):
            raise ChapterError(f"invalid time value in chapter: {start}-{end}")
        if start >= end:
            raise ChapterError(f"chapter start must be before end: {start}-{end}")
        if previous_start and start < previous_start:
            raise ChapterError("chapters must be sorted by start time")
        if not title:
            raise ChapterError("chapter title must be non-empty")
        previous_start = start
        chapters.append(Chapter(start=start, end=end, title=title))
    return ChapterSet(status=status, chapters=tuple(chapters))


def load_chapters(path: str | Path) -> ChapterSet:
    with Path(path).open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    return chapters_from_dict(data)


def timeline_payload(chapters: tuple[Chapter, ...]) -> list[dict[str, str]]:
    """The only allowed timeline representation: a verbatim copy of the chapter list."""
    return [{"start": chapter.start, "end": chapter.end, "title": chapter.title} for chapter in chapters]

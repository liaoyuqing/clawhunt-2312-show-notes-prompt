"""Post-generation checks: schema, field limits, banned terms, brands, numbers, money,
guest-bio provenance, verbatim timeline and L1 delivery flags.

Every check returns structured violations so the caller can retry once with a repair
instruction and, if the retry also fails, refuse to enqueue the draft.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .chapters import Chapter, timeline_payload
from .config import ProjectConfig
from .schema import (
    GUEST_BIO_MAX,
    HIGHLIGHT_MAX,
    HIGHLIGHT_MAX_COUNT,
    HIGHLIGHT_MIN_COUNT,
    INTRO_MAX,
    INTRO_MIN,
    PROMPT_VERSION,
    TITLE_MAX,
    TITLE_MIN_COUNT,
    validate_document,
)

DATA_DIR = Path(__file__).resolve().parent / "data"
BANNED_PATH = DATA_DIR / "banned_words.txt"
BRANDS_PATH = DATA_DIR / "brand_watchlist.txt"

MODEL_FIELDS = ("title_candidates", "intro", "guest_bio", "highlights")

MONEY_KEYWORDS = (
    "报价",
    "费用",
    "价格",
    "佣金",
    "折扣",
    "优惠",
    "售价",
    "成本价",
    "优惠码",
)
MONEY_AMOUNT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:元|万元|块|美元|人民币|万))|(?:(?:人民币|美元|¥|￥|\$)\s*\d+)"
)
ARABIC_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
CN_NUMBER_RE = re.compile(r"[零一二三四五六七八九十百千万亿两]+(?:个|年|月|日|家|位|台|条|项|次|人|岁|倍|成)")

# Connectors are the only extra wording allowed inside guest_bio. Everything else
# must be consumable by a configured fact, one of its anchors, or the guest name.
CONNECTORS = (
    "以及",
    "同时",
    "并且",
    "现任",
    "曾任",
    "目前",
    "长期",
    "主要",
    "专注",
    "深耕",
    "从事",
    "担任",
    "负责",
    "拥有",
    "超过",
    "余年",
    "领域",
    "方向",
    "经验",
    "在",
    "于",
    "有",
    "的",
    "了",
    "近",
    "并",
    "与",
    "和",
    "及",
)


@dataclass(frozen=True)
class Violation:
    code: str
    field: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "field": self.field, "detail": self.detail}

    def message(self) -> str:
        return f"[{self.code}] {self.field}: {self.detail}"


@dataclass(frozen=True)
class BannedEntry:
    category: str
    term: str
    allow: tuple[str, ...] = ()


@dataclass(frozen=True)
class PostCheckResult:
    ok: bool
    violations: tuple[Violation, ...]
    stats: dict

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "violations": [violation.to_dict() for violation in self.violations],
            "stats": self.stats,
        }


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _compact(text: str) -> str:
    return re.sub(r"\s+", "", _norm(text))


def load_banned_lexicon(path: str | Path = BANNED_PATH) -> tuple[BannedEntry, ...]:
    """Load "category|term|comma-separated-allowed-collocations" lines; # starts a comment."""
    entries: list[BannedEntry] = []
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) < 2:
            raise ValueError(f"bad banned-word line: {raw_line}")
        category = parts[0].strip()
        term = parts[1].strip()
        allow_raw = parts[2].strip() if len(parts) > 2 else ""
        allow = tuple(part.strip() for part in allow_raw.split(",") if part.strip())
        if not category or not term:
            raise ValueError(f"bad banned-word line: {raw_line}")
        entries.append(BannedEntry(category=category, term=term, allow=allow))
    return tuple(entries)


def load_brand_watchlist(path: str | Path = BRANDS_PATH) -> tuple[str, ...]:
    brands: list[str] = []
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        brands.append(line)
    return tuple(brands)


def iter_model_texts(document: dict) -> list[tuple[str, str]]:
    texts: list[tuple[str, str]] = []
    for title in document.get("title_candidates", []) or []:
        texts.append(("title_candidates", str(title)))
    texts.append(("intro", str(document.get("intro", ""))))
    texts.append(("guest_bio", str(document.get("guest_bio", ""))))
    for highlight in document.get("highlights", []) or []:
        texts.append(("highlights", str(highlight)))
    return texts


def check_limits(document: dict) -> list[Violation]:
    violations: list[Violation] = []
    titles = document.get("title_candidates") or []
    if len(titles) != TITLE_MIN_COUNT:
        violations.append(
            Violation(
                "title_count",
                "title_candidates",
                f"title_candidates must contain exactly {TITLE_MIN_COUNT} titles（必须恰好 3 条）, got {len(titles)}",
            )
        )
    for index, title in enumerate(titles):
        if len(str(title)) > TITLE_MAX:
            violations.append(Violation("title_too_long", f"title_candidates[{index}]", f"{len(str(title))} chars > {TITLE_MAX}"))
    intro = str(document.get("intro", ""))
    if not (INTRO_MIN <= len(intro) <= INTRO_MAX):
        violations.append(Violation("intro_length", "intro", f"{len(intro)} chars outside {INTRO_MIN}-{INTRO_MAX}"))
    bio = str(document.get("guest_bio", ""))
    if not bio:
        violations.append(Violation("guest_bio_empty", "guest_bio", "guest_bio is empty"))
    elif len(bio) > GUEST_BIO_MAX:
        violations.append(Violation("guest_bio_too_long", "guest_bio", f"{len(bio)} chars > {GUEST_BIO_MAX}"))
    highlights = document.get("highlights") or []
    if not (HIGHLIGHT_MIN_COUNT <= len(highlights) <= HIGHLIGHT_MAX_COUNT):
        violations.append(Violation("highlight_count", "highlights", f"need {HIGHLIGHT_MIN_COUNT}-{HIGHLIGHT_MAX_COUNT} highlights, got {len(highlights)}"))
    for index, highlight in enumerate(highlights):
        if len(str(highlight)) > HIGHLIGHT_MAX:
            violations.append(Violation("highlight_too_long", f"highlights[{index}]", f"{len(str(highlight))} chars > {HIGHLIGHT_MAX}"))
    return violations


def check_banned_words(document: dict, lexicon: tuple[BannedEntry, ...]) -> list[Violation]:
    violations: list[Violation] = []
    for field, text in iter_model_texts(document):
        probe = _norm(text).casefold()
        for entry in lexicon:
            candidate = probe
            for allowed in entry.allow:
                candidate = candidate.replace(_norm(allowed).casefold(), "")
            if entry.term.casefold() in candidate:
                violations.append(Violation("banned_words", field, f"hit {entry.category} term: {entry.term}"))
    return violations


def check_brands(document: dict, watchlist: tuple[str, ...], allowed: tuple[str, ...]) -> list[Violation]:
    violations: list[Violation] = []
    allowed_set = {brand.casefold() for brand in allowed}
    for field, text in iter_model_texts(document):
        probe = _norm(text).casefold()
        for brand in watchlist:
            key = _norm(brand).casefold()
            if key in probe and key not in allowed_set:
                violations.append(Violation("unauthorized_brand", field, f"brand not allowed by project config: {brand}"))
    return violations


def check_numbers(document: dict, source_text: str, config_guest_text: str = "") -> list[Violation]:
    """Every number in model-authored fields must occur in the transcript or chapter titles."""
    violations: list[Violation] = []
    source = _compact(source_text + "\n" + config_guest_text)
    for field, text in iter_model_texts(document):
        probe = _compact(text)
        for pattern, label in ((ARABIC_NUMBER_RE, "number"), (CN_NUMBER_RE, "number")):
            for match in pattern.finditer(probe):
                token = match.group(0)
                if token not in source:
                    violations.append(Violation("number_not_in_source", field, f"{label} not present in transcript: {token}"))
    return violations


def check_money(document: dict) -> list[Violation]:
    """The generator never computes or states money; staff add commercial notes manually."""
    violations: list[Violation] = []
    for field, text in iter_model_texts(document):
        probe = _norm(text)
        if MONEY_AMOUNT_RE.search(probe):
            violations.append(Violation("money_language", field, "monetary amount expression is not allowed"))
        for keyword in MONEY_KEYWORDS:
            if keyword in probe:
                violations.append(Violation("money_language", field, f"commercial term is not allowed: {keyword}"))
    return violations


def check_guest_bio(document: dict, config: ProjectConfig) -> list[Violation]:
    """guest_bio must cover the name and every configured fact without inventing entities.

    Coverage is anchor based and order free, so connectors and reordering are allowed.
    The anti-fabrication rule consumes the bio with the configured name, fact texts,
    anchors and a closed connector list; any leftover text is treated as an invented
    entity, title or experience.
    """
    violations: list[Violation] = []
    bio = str(document.get("guest_bio", "")).strip()
    clauses = [clause.strip() for clause in re.split(r"[，,；;]", bio) if clause.strip()]
    if not clauses:
        violations.append(Violation("guest_bio_empty", "guest_bio", "guest_bio has no usable clause"))
        return violations
    if config.guest_display_name not in bio:
        violations.append(
            Violation("guest_bio_missing_name", "guest_bio", f"guest display name missing: {config.guest_display_name}")
        )
    for fact in config.guest_facts:
        missing = [anchor for anchor in fact.anchors if anchor not in bio]
        if missing:
            violations.append(
                Violation(
                    "guest_bio_missing_fact",
                    "guest_bio",
                    f"fact {fact.fact_id} missing anchors: {', '.join(missing)}",
                )
            )
    residue = re.sub(r"[，,；;、。！？!?\s]", "", bio)
    chunks = {config.guest_display_name}
    for fact in config.guest_facts:
        chunks.add(fact.text)
        chunks.update(fact.anchors)
    chunks.update(CONNECTORS)
    ordered = sorted(chunks, key=len, reverse=True)
    index = 0
    while index < len(residue):
        for chunk in ordered:
            if residue.startswith(chunk, index):
                index += len(chunk)
                break
        else:
            violations.append(
                Violation(
                    "guest_bio_untraceable",
                    "guest_bio",
                    f"unrecognized text outside configured facts: {residue[index:index + 10]}",
                )
            )
            break
    return violations


def check_timeline(document: dict, chapters: tuple[Chapter, ...]) -> list[Violation]:
    violations: list[Violation] = []
    actual = document.get("timeline") or []
    expected = timeline_payload(chapters)
    if actual == expected:
        return violations
    if len(actual) != len(expected):
        violations.append(Violation("timeline_mismatch", "timeline", f"expected {len(expected)} entries, got {len(actual)}"))
        return violations
    for index, (got, want) in enumerate(zip(actual, expected)):
        if got != want:
            violations.append(Violation("timeline_mismatch", f"timeline[{index}]", f"expected {want}, got {got}"))
    return violations


def check_delivery_flags(document: dict) -> list[Violation]:
    violations: list[Violation] = []
    delivery = document.get("delivery") or {}
    if delivery.get("review_level") != "L1":
        violations.append(Violation("delivery_flag", "delivery.review_level", "review level must be L1"))
    if delivery.get("staff_confirmed") is not False:
        violations.append(Violation("delivery_flag", "delivery.staff_confirmed", "staff confirmation must not be pre-set"))
    if delivery.get("guest_confirmed") is not False:
        violations.append(Violation("delivery_flag", "delivery.guest_confirmed", "guest confirmation must not be pre-set"))
    if delivery.get("publish_blocked") is not True:
        violations.append(Violation("delivery_flag", "delivery.publish_blocked", "draft must be blocked from publishing"))
    return violations


def run_postcheck(
    document: dict,
    config: ProjectConfig,
    chapters: tuple[Chapter, ...],
    source_text: str,
    lexicon: tuple[BannedEntry, ...] | None = None,
    watchlist: tuple[str, ...] | None = None,
) -> PostCheckResult:
    """Run every post-generation check and collect violations plus size statistics."""
    lexicon = lexicon if lexicon is not None else load_banned_lexicon()
    watchlist = watchlist if watchlist is not None else load_brand_watchlist()
    violations: list[Violation] = []

    if document.get("prompt_version") != PROMPT_VERSION:
        violations.append(Violation("prompt_version", "prompt_version", f"expected {PROMPT_VERSION}"))
    for message in validate_document(document):
        violations.append(Violation("schema", "$", message))
    violations.extend(check_limits(document))
    violations.extend(check_banned_words(document, lexicon))
    violations.extend(check_brands(document, watchlist, config.allowed_brands))
    number_source = "\n".join([source_text, config.guest_source_text()] + [chapter.title for chapter in chapters])
    violations.extend(check_numbers(document, number_source))
    violations.extend(check_money(document))
    violations.extend(check_guest_bio(document, config))
    violations.extend(check_timeline(document, chapters))
    violations.extend(check_delivery_flags(document))

    stats = {
        "title_count": len(document.get("title_candidates") or []),
        "title_max_chars": max((len(str(item)) for item in document.get("title_candidates") or []), default=0),
        "intro_chars": len(str(document.get("intro", ""))),
        "guest_bio_chars": len(str(document.get("guest_bio", ""))),
        "highlight_count": len(document.get("highlights") or []),
        "highlight_max_chars": max((len(str(item)) for item in document.get("highlights") or []), default=0),
        "timeline_entries": len(document.get("timeline") or []),
        "violation_count": len(violations),
    }
    return PostCheckResult(ok=not violations, violations=tuple(violations), stats=stats)

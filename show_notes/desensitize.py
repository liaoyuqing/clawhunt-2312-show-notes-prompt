"""Unified desensitization entry: every transcript passes through here before prompting."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

from .config import RedactTerm

MASK_PHONE = "[手机号]"
MASK_EMAIL = "[邮箱]"
MASK_ID = "[证件号]"
MASK_CARD = "[银行卡号]"
MASK_URL = "[链接]"
MASK_LANDLINE = "[座机]"

URL_RE = re.compile(r"https?://[^\s，。；、）)]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
CARD_RE = re.compile(r"(?<![\d-])\d{16,19}(?![\d-])")
PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
LANDLINE_RE = re.compile(r"(?<!\d)0\d{2,3}-?\d{7,8}(?!\d)")


@dataclass(frozen=True)
class DesensitizeResult:
    text: str
    counts: dict[str, int]

    @property
    def total(self) -> int:
        return sum(self.counts.values())


def _mask(out: str, pattern: re.Pattern[str], mask: str, key: str, counts: dict[str, int]) -> str:
    replaced, number = pattern.subn(mask, out)
    if number:
        counts[key] = counts.get(key, 0) + number
    return replaced


def desensitize(text: str, terms: Iterable[RedactTerm] = ()) -> DesensitizeResult:
    """Mask configured entity terms, URLs, e-mail addresses, ID numbers, cards and phones.

    Entity terms are applied longest-first so a full legal name is masked before any shorter
    alias that overlaps it.
    """
    counts: dict[str, int] = {}
    out = text
    ordered = sorted((term for term in terms if term.term), key=lambda term: len(term.term), reverse=True)
    for term in ordered:
        if term.term in out:
            counts["entity_terms"] = counts.get("entity_terms", 0) + out.count(term.term)
            out = out.replace(term.term, term.mask)
    out = _mask(out, URL_RE, MASK_URL, "url", counts)
    out = _mask(out, EMAIL_RE, MASK_EMAIL, "email", counts)
    out = _mask(out, ID_RE, MASK_ID, "id_number", counts)
    out = _mask(out, CARD_RE, MASK_CARD, "bank_card", counts)
    out = _mask(out, PHONE_RE, MASK_PHONE, "phone", counts)
    out = _mask(out, LANDLINE_RE, MASK_LANDLINE, "landline", counts)
    return DesensitizeResult(text=out, counts=counts)

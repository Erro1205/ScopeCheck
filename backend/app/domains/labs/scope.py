"""Normaliser for EN / ISO standard identifiers.

Stated rule (also in docs/architecture.md):

1. Unicode is NFKC-normalised, every dash becomes "-", letters are upper-cased.
2. National adoption prefixes are dropped: "SK EN 12390-3", "BS EN 12390-3",
   "PN-EN 12390-3" and "DS/EN 12390-3" all become "EN 12390-3". The body
   designators themselves (EN, ISO, IEC, ASTM, "EN ISO", "ISO/IEC") are kept:
   "EN ISO 17892-1" and "ISO 17892-1" are different publications.
3. Spacing and punctuation: "EN12390-3", "EN 12390 - 3" and "EN  12390-3" are
   the same; spaces around "-", "/", ":" and "+" are removed.
4. Amendments and corrigenda ("+A1:2016", "/AC:2019") are ignored for matching.
5. Edition year: if the scope entry names a year, the certificate must cite the
   same year or none; if the scope entry has no year, any edition matches.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_DASHES = dict.fromkeys((0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212, 0xFE63, 0xFF0D), "-")
_BODY = r"(?:EN|ISO|IEC|ASTM)(?![^\W\d_])"
_TOKEN = r"[^\W\d_](?:[^\W\d_]|\.)*"
_NATIONAL_PREFIX = re.compile(rf"^(?:(?!{_BODY}){_TOKEN}[\s/\-]+)+(?={_BODY})")
_BODY_DIGITS = re.compile(r"\b(EN|ISO|IEC|ASTM)(?=\d)")
_PUNCT_SPACES = re.compile(r"\s*([-/:+])\s*")
_AMENDMENT = re.compile(r"(?:\+A\d+|/AC|\+AC)(?::\d{4})?")
_YEAR = re.compile(r"(?::|\s\()(\d{4})\)?$")


@dataclass(frozen=True)
class StandardRef:
    base: str
    year: str | None

    def __str__(self) -> str:
        return f"{self.base}:{self.year}" if self.year else self.base


def parse_standard(text: str) -> StandardRef:
    s = unicodedata.normalize("NFKC", text or "").translate(_DASHES).upper().strip()
    s = re.sub(r"\s+", " ", s)
    s = _NATIONAL_PREFIX.sub("", s)
    s = _BODY_DIGITS.sub(r"\1 ", s)
    s = _PUNCT_SPACES.sub(r"\1", s)
    s = _AMENDMENT.sub("", s)
    year = None
    m = _YEAR.search(s)
    if m:
        year = m.group(1)
        s = s[: m.start()]
    s = s.strip(" .,;-")
    return StandardRef(s, year)


def normalise_standard(text: str) -> str:
    return str(parse_standard(text))


def standard_matches(scope_entry: str, cited: str) -> bool:
    entry, item = parse_standard(scope_entry), parse_standard(cited)
    if entry.base != item.base:
        return False
    return entry.year is None or item.year is None or entry.year == item.year

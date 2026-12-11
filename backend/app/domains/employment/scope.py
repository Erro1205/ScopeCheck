"""Matching rule for business-activity codes (NACE Rev. 2, as used by ARBK).

Stated rule (also in docs/architecture.md):

1. Unicode is NFKC-normalised and upper-cased. An optional section letter
   ("F 41.20", "F41.20") is dropped.
2. The code is the leading two digits (division), optionally followed by one or
   two more (group, class), with or without the dot: "41.20", "4120" and
   "F 41.20" are the same class. Text after the code ("41.20 Construction of
   buildings") is ignored. Anything else is compared as plain text.
3. Codes are hierarchical: a registered division covers every group and class
   in it ("41" covers "41.20"), a registered group covers its classes ("41.2"
   covers "41.20"). A narrower registration does not cover a broader code.
"""
from __future__ import annotations

import re
import unicodedata

_CODE = re.compile(r"^(?:[A-U]\s*)?([0-9]{2})(?:\.?([0-9]{1,2}))?(?![0-9.])")


def _clean(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").upper().strip()


def nace_digits(text: str) -> str | None:
    m = _CODE.match(_clean(text))
    return m.group(1) + (m.group(2) or "") if m else None


def normalise_nace(text: str) -> str:
    digits = nace_digits(text)
    if digits is None:
        return _clean(text)
    return digits[:2] + (f".{digits[2:]}" if len(digits) > 2 else "")


def nace_matches(scope_entry: str, cited: str) -> bool:
    entry, item = nace_digits(scope_entry), nace_digits(cited)
    if entry is None or item is None:
        return normalise_nace(scope_entry) == normalise_nace(cited)
    return item.startswith(entry)

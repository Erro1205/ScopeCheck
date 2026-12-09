"""Matching rule for study programme identifiers.

Stated rule: identifiers are compared after NFKD normalisation with accents
removed, upper-casing, and every run of characters other than A-Z / 0-9
replaced by a single "-" (trimmed at both ends). So "ubt cse bsc",
"UBT_CSE.BSc" and "UBT-CSE-BSC" are the same programme; "UBT-CSE-MSC" is not.
"""
from __future__ import annotations

import re
import unicodedata


def normalise_programme(text: str) -> str:
    s = unicodedata.normalize("NFKD", text or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).upper()
    return re.sub(r"[^A-Z0-9]+", "-", s).strip("-")

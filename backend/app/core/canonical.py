"""RFC 8785 JSON Canonicalization Scheme (JCS) and SHA-256 checksums.

The Compellio Registry hashes the request body exactly as it receives it, so we
always send the JCS form: then SHA-256(JCS(payload)) is what the TAR contract
holds, and anyone can recompute it from the payload alone.

frontend/src/lib/jcs.js implements the same rules for the browser; tests check
that both produce identical bytes.
"""
from __future__ import annotations

import hashlib
import math
from decimal import Decimal
from typing import Any


class CanonicalizationError(ValueError):
    pass


def _format_number(value: int | float) -> str:
    """Serialise a number the way ECMAScript's Number.prototype.toString does."""
    if isinstance(value, bool):  # bool is an int subclass; handled by the caller
        raise CanonicalizationError("bool is not a number")
    if isinstance(value, int):
        if abs(value) <= 2**53:
            return str(value)
        value = float(value)  # JCS numbers are IEEE-754 doubles
    if math.isnan(value) or math.isinf(value):
        raise CanonicalizationError("NaN and Infinity are not valid JSON")
    if value == 0:
        return "0"  # also covers -0

    sign = "-" if value < 0 else ""
    # repr() gives the shortest digit string that round-trips, as ECMAScript requires;
    # normalize() strips trailing zeros so `digits` has no padding.
    _, dt, exp = Decimal(repr(abs(value))).normalize().as_tuple()
    digits = "".join(str(d) for d in dt)
    k = len(digits)
    n = exp + k  # value = 0.digits * 10**n

    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        exp_str = ("+" if e >= 0 else "-") + str(abs(e))
        out = digits + "e" + exp_str if k == 1 else digits[0] + "." + digits[1:] + "e" + exp_str
    return sign + out


_ESCAPES = {
    '"': '\\"', "\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r", "\t": "\\t",
}


def _format_string(value: str) -> str:
    out = ['"']
    for ch in value:
        if ch in _ESCAPES:
            out.append(_ESCAPES[ch])
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def _utf16_key(key: str) -> bytes:
    # JCS sorts property names by their UTF-16 code units.
    return key.encode("utf-16-be", "surrogatepass")


def _serialise(value: Any, out: list[str]) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, (int, float)):
        out.append(_format_number(value))
    elif isinstance(value, str):
        out.append(_format_string(value))
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for i, item in enumerate(value):
            if i:
                out.append(",")
            _serialise(item, out)
        out.append("]")
    elif isinstance(value, dict):
        for key in value:
            if not isinstance(key, str):
                raise CanonicalizationError(f"object keys must be strings, got {type(key).__name__}")
        out.append("{")
        for i, key in enumerate(sorted(value, key=_utf16_key)):
            if i:
                out.append(",")
            out.append(_format_string(key))
            out.append(":")
            _serialise(value[key], out)
        out.append("}")
    else:
        raise CanonicalizationError(f"cannot canonicalise {type(value).__name__}")


def canonicalize(value: Any) -> str:
    out: list[str] = []
    _serialise(value, out)
    return "".join(out)


def canonical_bytes(value: Any) -> bytes:
    return canonicalize(value).encode("utf-8")


def sha256_hex(value: Any) -> str:
    """Lower-case hex SHA-256 of the canonical form, without 0x."""
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def checksum(value: Any) -> str:
    """Checksum in the form the Registry reports it: 0x + hex."""
    return "0x" + sha256_hex(value)


def normalize_checksum(value: str | None) -> str | None:
    """Compare checksums case-insensitively and with or without 0x."""
    if value is None:
        return None
    v = value.strip().lower()
    return v[2:] if v.startswith("0x") else v


def salted_hash(value: str, salt: str) -> str:
    """Pseudonymous reference to personal data: only this goes on-chain."""
    return "sha256:" + hashlib.sha256(f"{salt}:{value}".encode("utf-8")).hexdigest()

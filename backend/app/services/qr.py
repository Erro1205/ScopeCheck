"""QR code -> verify page URL carrying the TAR id, version and checksum prefix."""
from __future__ import annotations

import io
from urllib.parse import urlencode

import segno


def verify_url(public_base_url: str, tar_id: str, version: int, checksum: str | None = None) -> str:
    params = {"tar": tar_id, "v": str(version)}
    if checksum:
        c = checksum.lower()
        params["h"] = (c[2:] if c.startswith("0x") else c)[:16]
    return f"{public_base_url.rstrip('/')}/verify/?{urlencode(params, safe=':')}"


def qr_svg(data: str, scale: int = 4) -> str:
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="svg", scale=scale, border=2, xmldecl=False)
    return buf.getvalue().decode("utf-8")


def qr_png(data: str, scale: int = 6) -> bytes:
    buf = io.BytesIO()
    segno.make(data, error="m").save(buf, kind="png", scale=scale, border=2)
    return buf.getvalue()

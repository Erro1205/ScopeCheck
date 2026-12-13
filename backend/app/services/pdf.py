"""Printable credentials: a laboratory test certificate (A4 portrait), a university
diploma (A4 landscape) and a work-experience certificate (A4 portrait). Each carries the QR code, TAR id and checksum that the verify
page checks, and a REVOKED watermark once the credential is revoked."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


@dataclass
class PrintData:
    """Everything a printed credential shows, gathered by the API from the chain and the local store."""
    fields: dict                       # the credential payload
    issuer_name: str
    authority_name: str
    accreditation_ref: str
    accreditation_basis: str
    tar_id: str
    version: int
    checksum: str                      # 0x… SHA-256 of the canonical JSON
    verify_url: str
    status: str = "issued"
    issued_on: datetime | None = None  # on-chain registration time of the printed version
    private: dict = field(default_factory=dict)  # off-chain fields (client, graduate name)
    signer_id: str | None = None       # technician qualification id
    signer_name: str | None = None     # off-chain
    signer_methods: list[str] = field(default_factory=list)
    signed_up: bool = False            # the employer signed itself up; the registry took no part


# --- helpers ------------------------------------------------------------------------------------------

def _wrap(c: canvas.Canvas, text: str, font: str, size: float, width: float) -> list[str]:
    words, lines, line = str(text).split(), [], ""
    for w in words:
        trial = f"{line} {w}".strip()
        if c.stringWidth(trial, font, size) <= width:
            line = trial
            continue
        if line:
            lines.append(line)
        while c.stringWidth(w, font, size) > width:  # long tokens (hashes, URNs)
            cut = len(w)
            while cut > 1 and c.stringWidth(w[:cut], font, size) > width:
                cut -= 1
            lines.append(w[:cut])
            w = w[cut:]
        line = w
    if line:
        lines.append(line)
    return lines or [""]


def _lines(c, x, y, lines, font, size, leading, color, align="left"):
    c.setFont(font, size)
    c.setFillColor(color)
    for ln in lines:
        if align == "center":
            c.drawCentredString(x, y, ln)
        elif align == "right":
            c.drawRightString(x, y, ln)
        else:
            c.drawString(x, y, ln)
        y -= leading
    return y


def _spaced(c, x, y, text, font, size, color, spacing=1.6, align="left"):
    """Letter-spaced caps. Character spacing is text state, so keep it inside its own graphics state."""
    c.saveState()
    c.setFont(font, size)
    c.setFillColor(color)
    width = c.stringWidth(text, font, size) + spacing * (len(text) - 1)
    start = x - width / 2 if align == "center" else x - width if align == "right" else x
    t = c.beginText(start, y)
    t.setFont(font, size)
    t.setCharSpace(spacing)
    t.textOut(text)
    t.setCharSpace(0)
    c.drawText(t)
    c.restoreState()


def _qr(c, url, x, y, size):
    widget = QrCodeWidget(url, barLevel="M")
    x0, y0, x1, y1 = widget.getBounds()
    d = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, x, y)


def _long_date(value) -> str:
    if not value:
        return ""
    d = value if isinstance(value, (date, datetime)) else date.fromisoformat(str(value)[:10])
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def _short_date(value) -> str:
    return _long_date(value)


def _watermark(c, width, height, text="REVOKED"):
    c.saveState()
    c.setFillColor(colors.HexColor("#dc2626"))
    c.setFillAlpha(0.13)
    c.translate(width / 2, height / 2)
    c.rotate(32)
    c.setFont("Helvetica-Bold", 110)
    c.drawCentredString(0, -38, text)
    c.restoreState()


def _embed_record(c, p: PrintData):
    """Put the verify link in the PDF metadata, so the verify page can find the record from an
    uploaded file (the QR code and printed text say the same, but metadata is easiest to read)."""
    c.setKeywords(f"ScopeCheck {p.verify_url}")
    c.setCreator("ScopeCheck")


# --- laboratory test certificate -------------------------------------------------------------------------

LAB_ACCENT = colors.HexColor("#1e3a8a")
LAB_TEAL = colors.HexColor("#0f766e")
INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#64748b")
LINE = colors.HexColor("#e2e8f0")
SOFT = colors.HexColor("#f1f5f9")


def lab_certificate_pdf(p: PrintData) -> bytes:
    f = p.fields
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    L, R = 18 * mm, W - 18 * mm
    inner = R - L
    c.setTitle(f"Test certificate {f.get('certificateNumber', '')} – {p.issuer_name}")
    c.setAuthor(p.issuer_name)
    c.setSubject("Test certificate registered as a TAR")
    _embed_record(c, p)

    # top band
    c.setFillColor(LAB_ACCENT)
    c.rect(0, H - 5 * mm, W, 5 * mm, stroke=0, fill=1)
    c.setFillColor(LAB_TEAL)
    c.rect(0, H - 5 * mm, W * 0.28, 5 * mm, stroke=0, fill=1)

    # header: laboratory left, certificate number right
    y = H - 20 * mm
    name_lines = _wrap(c, p.issuer_name, "Helvetica-Bold", 17, inner * 0.62)
    y_left = _lines(c, L, y, name_lines, "Helvetica-Bold", 17, 20, INK)
    accred = f"Testing laboratory accredited by {p.authority_name}"
    y_left = _lines(c, L, y_left + 6, _wrap(c, accred, "Helvetica", 8.8, inner * 0.62), "Helvetica", 8.8, 11.5, MUTED)
    if p.accreditation_ref:
        y_left = _lines(c, L, y_left, [f"Accreditation no. {p.accreditation_ref}"
                                        + (f" · {p.accreditation_basis}" if p.accreditation_basis else "")],
                        "Helvetica", 8.8, 11.5, MUTED)
    _spaced(c, R, y + 2, "TEST CERTIFICATE", "Helvetica-Bold", 8.5, LAB_TEAL, 1.8, align="right")
    c.setFont("Helvetica-Bold", 15)
    c.setFillColor(INK)
    c.drawRightString(R, y - 15, f.get("certificateNumber", ""))
    c.setFont("Helvetica", 8.5)
    c.setFillColor(MUTED)
    c.drawRightString(R, y - 28, f"Issued {_short_date(p.issued_on)}" if p.issued_on else "")

    y = min(y_left, y - 34) - 8
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.line(L, y, R, y)

    # key facts grid
    facts = [
        ("Certificate no.", f.get("certificateNumber", "")),
        ("Date of issue", _short_date(p.issued_on) if p.issued_on else "–"),
        ("Date of test", _short_date(f.get("testDate"))),
        ("Client", p.private.get("client") or "–"),
        ("Accreditation", p.accreditation_ref or "–"),
        ("Status", "Revoked" if p.status == "revoked" else "Issued"),
    ]
    cols, cell_w, cell_h = 3, inner / 3, 15 * mm
    y -= 4 * mm
    for i, (label, value) in enumerate(facts):
        col, row = i % cols, i // cols
        x = L + col * cell_w
        top = y - row * cell_h
        c.setFont("Helvetica", 7)
        c.setFillColor(MUTED)
        _spaced(c, x + 2, top - 9, label.upper(), "Helvetica-Bold", 6.8, MUTED, 0.8)
        color = colors.HexColor("#b91c1c") if label == "Status" and value == "Revoked" else INK
        _lines(c, x + 2, top - 22, _wrap(c, value, "Helvetica", 10.5, cell_w - 8)[:2], "Helvetica", 10.5, 12, color)
    y -= 2 * cell_h + 2 * mm
    c.line(L, y, R, y)

    # numbered sections
    def section(num, title, body, y, *, box=False, bold=False):
        y -= 9 * mm
        c.setFillColor(LAB_ACCENT)
        c.roundRect(L, y - 1.5, 5.5 * mm, 5.5 * mm, 1.2, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawCentredString(L + 2.75 * mm, y + 1.8, str(num))
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(L + 8 * mm, y + 0.8, title)
        y -= 7 * mm
        font = "Helvetica-Bold" if bold else "Helvetica"
        lines = _wrap(c, body, font, 10.5, inner - 8 * mm - (6 * mm if box else 0))
        if box:
            h = len(lines) * 14 + 5 * mm
            c.setFillColor(SOFT)
            c.roundRect(L + 8 * mm, y - h + 10, inner - 8 * mm, h, 4, stroke=0, fill=1)
            y = _lines(c, L + 11 * mm, y - 2, lines, font, 10.5, 14, INK)
            return y - 4
        return _lines(c, L + 8 * mm, y, lines, font, 10.5, 14, INK)

    y = section(1, "Test item", f.get("sample", ""), y)
    y = section(2, "Test method", f.get("testStandard", ""), y, bold=True)
    y = section(3, "Results", f.get("result", ""), y, box=True)
    n = 4
    if f.get("conformity"):
        y = section(n, "Statement of conformity", f["conformity"], y)
        n += 1

    # authorised signatory
    y -= 12 * mm
    c.setStrokeColor(INK)
    c.setLineWidth(0.6)
    c.line(L, y, L + 70 * mm, y)
    sign_name = p.signer_name or "Authorised signatory"
    _lines(c, L, y - 12, [sign_name], "Helvetica-Bold", 9.5, 11, INK)
    detail = f"Qualification {p.signer_id}" if p.signer_id else "Authorised signatory"
    if p.signer_methods:
        detail += f", authorised for {', '.join(p.signer_methods[:3])}" + ("…" if len(p.signer_methods) > 3 else "")
    _lines(c, L, y - 24, _wrap(c, detail, "Helvetica", 8, 85 * mm), "Helvetica", 8, 10, MUTED)
    c.line(R - 55 * mm, y, R, y)
    _lines(c, R - 55 * mm, y - 12, ["Date"], "Helvetica-Bold", 9.5, 11, INK)
    _lines(c, R - 55 * mm, y - 24, [_short_date(p.issued_on) if p.issued_on else ""], "Helvetica", 8, 10, MUTED)

    # verification panel
    panel_h, panel_y = 50 * mm, 22 * mm
    c.setFillColor(colors.HexColor("#eff6ff"))
    c.setStrokeColor(colors.HexColor("#bfdbfe"))
    c.setLineWidth(0.8)
    c.roundRect(L, panel_y, inner, panel_h, 8, stroke=1, fill=1)
    qr_size = 40 * mm
    c.setFillColor(colors.white)
    c.roundRect(L + 5 * mm, panel_y + 5 * mm, qr_size, qr_size, 4, stroke=0, fill=1)
    _qr(c, p.verify_url, L + 5 * mm, panel_y + 5 * mm, qr_size)
    tx = L + qr_size + 11 * mm
    tw = R - 6 * mm - tx
    ty = panel_y + panel_h - 9 * mm
    _lines(c, tx, ty, ["Verify this certificate"], "Helvetica-Bold", 11.5, 14, LAB_ACCENT)
    explain = ("Scan the code or open the link. The verify page recomputes this record's checksum, reads it from "
               "the blockchain and checks that the laboratory was accredited for this test method on the test date.")
    ty = _lines(c, tx, ty - 14, _wrap(c, explain, "Helvetica", 8.3, tw), "Helvetica", 8.3, 10.5, INK)
    ty -= 3
    for label, value in (("Link", p.verify_url), ("TAR ID", p.tar_id), ("Version", str(p.version)), ("SHA-256", p.checksum)):
        c.setFont("Helvetica-Bold", 6.8)
        c.setFillColor(MUTED)
        c.drawString(tx, ty, label.upper())
        ty = _lines(c, tx + 15 * mm, ty, _wrap(c, value, "Courier", 6.8, tw - 15 * mm), "Courier", 6.8, 8.4, INK) - 1.5

    # footer
    c.setStrokeColor(LINE)
    c.line(L, 16 * mm, R, 16 * mm)
    foot = ("The results relate only to the item tested. This certificate shall not be reproduced except in full "
            "without the written approval of the laboratory.")
    _lines(c, L, 12 * mm, _wrap(c, foot, "Helvetica", 7, inner * 0.78), "Helvetica", 7, 8.5, MUTED)
    c.setFont("Helvetica", 7)
    c.setFillColor(MUTED)
    c.drawRightString(R, 12 * mm, "Page 1 of 1")
    c.drawRightString(R, 12 * mm - 8.5, "Registered with ScopeCheck")

    if p.status == "revoked":
        _watermark(c, W, H)
    c.showPage()
    c.save()
    return buf.getvalue()


# --- university diploma ------------------------------------------------------------------------------------------

NAVY = colors.HexColor("#1e2a5a")
GOLD = colors.HexColor("#b08d3c")
CREAM = colors.HexColor("#fdfaf3")
DIP_MUTED = colors.HexColor("#5b5f73")


def _diamond(c, x, y, r, color):
    p = c.beginPath()
    p.moveTo(x, y + r)
    p.lineTo(x + r, y)
    p.lineTo(x, y - r)
    p.lineTo(x - r, y)
    p.close()
    c.setFillColor(color)
    c.drawPath(p, stroke=0, fill=1)


def diploma_pdf(p: PrintData) -> bytes:
    f = p.fields
    buf = io.BytesIO()
    page = landscape(A4)
    c = canvas.Canvas(buf, pagesize=page)
    W, H = page
    cx = W / 2
    c.setTitle(f"Diploma {f.get('diplomaNumber', '')} – {p.issuer_name}")
    c.setAuthor(p.issuer_name)
    c.setSubject("Diploma registered as a TAR")
    _embed_record(c, p)

    # paper and borders
    c.setFillColor(CREAM)
    c.rect(0, 0, W, H, stroke=0, fill=1)
    c.setStrokeColor(NAVY)
    c.setLineWidth(3)
    c.rect(9 * mm, 9 * mm, W - 18 * mm, H - 18 * mm)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.9)
    c.rect(12.5 * mm, 12.5 * mm, W - 25 * mm, H - 25 * mm)
    c.setLineWidth(0.4)
    c.rect(14 * mm, 14 * mm, W - 28 * mm, H - 28 * mm)
    for x, y in ((12.5 * mm, 12.5 * mm), (W - 12.5 * mm, 12.5 * mm), (12.5 * mm, H - 12.5 * mm), (W - 12.5 * mm, H - 12.5 * mm)):
        _diamond(c, x, y, 3.2 * mm, GOLD)
        _diamond(c, x, y, 1.4 * mm, CREAM)

    # institution
    y = H - 36 * mm
    name_lines = _wrap(c, p.issuer_name, "Times-Bold", 26, W - 80 * mm)
    y = _lines(c, cx, y, name_lines, "Times-Bold", 26, 30, NAVY, align="center")
    y -= 2 * mm
    c.setStrokeColor(GOLD)
    c.setLineWidth(1)
    c.line(cx - 30 * mm, y, cx - 4 * mm, y)
    c.line(cx + 4 * mm, y, cx + 30 * mm, y)
    _diamond(c, cx, y, 1.6 * mm, GOLD)
    y -= 9 * mm
    _spaced(c, cx, y, "DIPLOMA", "Helvetica-Bold", 12, GOLD, 5, align="center")

    # body
    y -= 14 * mm
    _lines(c, cx, y, ["This is to certify that"], "Times-Italic", 14, 16, DIP_MUTED, align="center")
    y -= 15 * mm
    graduate = p.private.get("graduateName") or "Graduate"
    size = 34
    while c.stringWidth(graduate, "Times-BoldItalic", size) > W - 90 * mm and size > 20:
        size -= 1
    _lines(c, cx, y, [graduate], "Times-BoldItalic", size, size, NAVY, align="center")
    gw = c.stringWidth(graduate, "Times-BoldItalic", size)
    c.setStrokeColor(GOLD)
    c.setLineWidth(0.6)
    c.line(cx - gw / 2 - 8 * mm, y - 4 * mm, cx + gw / 2 + 8 * mm, y - 4 * mm)
    y -= 13 * mm
    _lines(c, cx, y, ["has successfully completed the study programme"], "Times-Italic", 13.5, 15, DIP_MUTED, align="center")
    y -= 9 * mm
    y = _lines(c, cx, y, _wrap(c, f.get("programmeName", ""), "Times-Bold", 19, W - 90 * mm), "Times-Bold", 19, 22, INK, align="center")
    y -= 3 * mm
    _lines(c, cx, y, ["and has been awarded the degree of"], "Times-Italic", 13.5, 15, DIP_MUTED, align="center")
    y -= 10 * mm
    _lines(c, cx, y, [f.get("degree", "")], "Times-Bold", 21, 24, NAVY, align="center")
    y -= 9 * mm
    _lines(c, cx, y, [f"Awarded on {_long_date(f.get('awardDate'))}"], "Times-Roman", 12.5, 14, INK, align="center")

    # signatures and QR
    base = 38 * mm
    for x0, title in ((40 * mm, "Rector"), (W - 40 * mm - 70 * mm, "Dean of the Faculty")):
        c.setStrokeColor(INK)
        c.setLineWidth(0.6)
        c.line(x0, base, x0 + 70 * mm, base)
        _lines(c, x0 + 35 * mm, base - 5 * mm, [title], "Times-Roman", 11, 12, DIP_MUTED, align="center")
    qr_size = 27 * mm
    c.setFillColor(colors.white)
    c.rect(cx - qr_size / 2 - 1.5 * mm, base - 9 * mm - 1.5 * mm, qr_size + 3 * mm, qr_size + 3 * mm, stroke=0, fill=1)
    _qr(c, p.verify_url, cx - qr_size / 2, base - 9 * mm, qr_size)
    _spaced(c, cx, base - 13.5 * mm, "SCAN TO VERIFY", "Helvetica-Bold", 6.5, NAVY, 1.4, align="center")

    # registration strip
    strip = (f"Diploma no. {f.get('diplomaNumber', '')}  ·  Programme {f.get('programmeId', '')} accredited by "
             f"{p.authority_name}" + (f" ({p.accreditation_ref})" if p.accreditation_ref else ""))
    _lines(c, cx, 20.5 * mm, [strip], "Helvetica", 7.2, 9, DIP_MUTED, align="center")
    reg = f"Registered as {p.tar_id}  ·  version {p.version}  ·  SHA-256 {p.checksum}"
    _lines(c, cx, 17 * mm, _wrap(c, reg, "Courier", 6, W - 50 * mm), "Courier", 6, 7.5, DIP_MUTED, align="center")

    if p.status == "revoked":
        _watermark(c, W, H)
    c.showPage()
    c.save()
    return buf.getvalue()


# --- work-experience certificate ------------------------------------------------------------------------------------

PINE = colors.HexColor("#134e4a")
AMBER = colors.HexColor("#b45309")
PINE_SOFT = colors.HexColor("#f0fdfa")


def work_certificate_pdf(p: PrintData) -> bytes:
    f = p.fields
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    L, R = 20 * mm, W - 20 * mm
    inner = R - L
    employee = p.private.get("employeeName") or "the employee"
    still = not f.get("endDate")
    c.setTitle(f"Work-experience certificate {f.get('certificateNumber', '')} – {p.issuer_name}")
    c.setAuthor(p.issuer_name)
    c.setSubject("Work-experience certificate registered as a TAR")
    _embed_record(c, p)

    # top band
    c.setFillColor(PINE)
    c.rect(0, H - 5 * mm, W, 5 * mm, stroke=0, fill=1)
    c.setFillColor(AMBER)
    c.rect(W * 0.72, H - 5 * mm, W * 0.28, 5 * mm, stroke=0, fill=1)

    # letterhead: employer left, certificate number right
    y = H - 21 * mm
    y_left = _lines(c, L, y, _wrap(c, p.issuer_name, "Helvetica-Bold", 17, inner * 0.6), "Helvetica-Bold", 17, 20, INK)
    by = "Listed in the business register, as checked by" if p.signed_up else "Registered with"
    reg = f"{by} {p.authority_name}" + (f" · Business no. {p.accreditation_ref}" if p.accreditation_ref else "")
    y_left = _lines(c, L, y_left + 6, _wrap(c, reg, "Helvetica", 8.8, inner * 0.6), "Helvetica", 8.8, 11.5, MUTED)
    _spaced(c, R, y + 2, "WORK-EXPERIENCE CERTIFICATE", "Helvetica-Bold", 7.8, PINE, 1.4, align="right")
    c.setFont("Helvetica-Bold", 15)
    c.setFillColor(INK)
    c.drawRightString(R, y - 15, f.get("certificateNumber", ""))
    c.setFont("Helvetica", 8.5)
    c.setFillColor(MUTED)
    c.drawRightString(R, y - 28, f"Issued {_long_date(f.get('issueDate'))}")
    y = min(y_left, y - 34) - 8
    c.setStrokeColor(LINE)
    c.setLineWidth(0.8)
    c.line(L, y, R, y)

    # title and statement
    y -= 15 * mm
    _lines(c, L, y, ["Certificate of employment"], "Times-Bold", 24, 26, PINE)
    y -= 11 * mm
    start = _long_date(f.get("startDate"))
    if still:
        sentence = (f"This is to certify that {employee} has been employed by {p.issuer_name} as "
                    f"{f.get('jobTitle', '')} since {start}, and is still employed on the date of this certificate.")
    else:
        sentence = (f"This is to certify that {employee} was employed by {p.issuer_name} as "
                    f"{f.get('jobTitle', '')} from {start} to {_long_date(f.get('endDate'))}.")
    y = _lines(c, L, y, _wrap(c, sentence, "Times-Roman", 13, inner), "Times-Roman", 13, 17.5, INK)

    # key facts
    y -= 7 * mm
    facts = [
        ("Employee", employee if employee != "the employee" else "–"),
        ("Job title", f.get("jobTitle", "")),
        ("Business activity (NACE)", f.get("activityCode", "")),
        ("Employed from", start),
        ("Employed until", "Still employed" if still else _long_date(f.get("endDate"))),
        ("Working time", f.get("workingTime", "")),
        ("Issue date", _long_date(f.get("issueDate"))),
        ("Certificate no.", f.get("certificateNumber", "")),
        ("Status", "Revoked" if p.status == "revoked" else "Issued"),
    ]
    cols, cell_w, cell_h = 3, inner / 3, 17 * mm
    c.setFillColor(PINE_SOFT)
    c.roundRect(L, y - 3 * cell_h - 3 * mm, inner, 3 * cell_h + 3 * mm, 6, stroke=0, fill=1)
    for i, (label, value) in enumerate(facts):
        col, row = i % cols, i // cols
        x = L + col * cell_w + 4 * mm
        top = y - row * cell_h - 2 * mm
        _spaced(c, x, top - 8, label.upper(), "Helvetica-Bold", 6.6, MUTED, 0.7)
        color = colors.HexColor("#b91c1c") if label == "Status" and value == "Revoked" else INK
        _lines(c, x, top - 21, _wrap(c, value, "Helvetica", 10, cell_w - 9 * mm)[:3], "Helvetica", 10, 11.5, color)
    y -= 3 * cell_h + 3 * mm

    # duties
    if f.get("duties"):
        y -= 9 * mm
        _lines(c, L, y, ["Main duties"], "Helvetica-Bold", 11, 13, INK)
        y = _lines(c, L, y - 15, _wrap(c, f["duties"], "Helvetica", 10.5, inner), "Helvetica", 10.5, 14, INK)

    # signature
    y = max(y - 16 * mm, 92 * mm)
    c.setStrokeColor(INK)
    c.setLineWidth(0.6)
    c.line(L, y, L + 75 * mm, y)
    _lines(c, L, y - 12, [f"For {p.issuer_name}"], "Helvetica-Bold", 9.5, 11, INK)
    _lines(c, L, y - 24, ["Authorised signatory: name, position and stamp"], "Helvetica", 8, 10, MUTED)
    c.line(R - 50 * mm, y, R, y)
    _lines(c, R - 50 * mm, y - 12, ["Date"], "Helvetica-Bold", 9.5, 11, INK)
    _lines(c, R - 50 * mm, y - 24, [_long_date(f.get("issueDate"))], "Helvetica", 8, 10, MUTED)

    # verification panel
    panel_h, panel_y = 50 * mm, 24 * mm
    c.setFillColor(PINE_SOFT)
    c.setStrokeColor(colors.HexColor("#99f6e4"))
    c.setLineWidth(0.8)
    c.roundRect(L, panel_y, inner, panel_h, 8, stroke=1, fill=1)
    qr_size = 40 * mm
    c.setFillColor(colors.white)
    c.roundRect(L + 5 * mm, panel_y + 5 * mm, qr_size, qr_size, 4, stroke=0, fill=1)
    _qr(c, p.verify_url, L + 5 * mm, panel_y + 5 * mm, qr_size)
    tx = L + qr_size + 11 * mm
    tw = R - 6 * mm - tx
    ty = panel_y + panel_h - 9 * mm
    _lines(c, tx, ty, ["Verify this certificate"], "Helvetica-Bold", 11.5, 14, PINE)
    explain = ("Scan the code or open the link. The verify page recomputes this record's checksum, reads it from the "
               "blockchain and checks that the employer was registered, active and registered for this business "
               "activity on every day of the employment period.")
    ty = _lines(c, tx, ty - 14, _wrap(c, explain, "Helvetica", 8.3, tw), "Helvetica", 8.3, 10.5, INK)
    ty -= 3
    for label, value in (("Link", p.verify_url), ("TAR ID", p.tar_id), ("Version", str(p.version)), ("SHA-256", p.checksum)):
        c.setFont("Helvetica-Bold", 6.8)
        c.setFillColor(MUTED)
        c.drawString(tx, ty, label.upper())
        ty = _lines(c, tx + 15 * mm, ty, _wrap(c, value, "Courier", 6.8, tw - 15 * mm), "Courier", 6.8, 8.4, INK) - 1.5

    # footer: what this does and does not prove
    c.setStrokeColor(LINE)
    c.line(L, 18 * mm, R, 18 * mm)
    foot = ("The employer states the facts of employment. Registration with the business registry confirms that the "
            "employer existed, was active and was registered for the activity; it does not confirm the employment itself.")
    if p.signed_up:
        foot = ("The employer states the facts of employment. ScopeCheck found the employer open in the business "
                "register's public data when it registered here. The registry did not take part, and nobody but the "
                "employer confirms the employment itself.")
    _lines(c, L, 14 * mm, _wrap(c, foot, "Helvetica", 7, inner * 0.78), "Helvetica", 7, 8.5, MUTED)
    c.setFont("Helvetica", 7)
    c.setFillColor(MUTED)
    c.drawRightString(R, 14 * mm, "Page 1 of 1")
    c.drawRightString(R, 14 * mm - 8.5, "Registered with ScopeCheck")

    if p.status == "revoked":
        _watermark(c, W, H)
    c.showPage()
    c.save()
    return buf.getvalue()


LAYOUTS = {"labs": lab_certificate_pdf, "academia": diploma_pdf, "employment": work_certificate_pdf}


def credential_pdf(domain_name: str, data: PrintData) -> bytes:
    return LAYOUTS.get(domain_name, lab_certificate_pdf)(data)

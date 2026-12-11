"""The printed PDFs show each on-chain display field exactly as often as the domain's
printed_counts says. The verify page relies on these counts to catch a PDF edited
in one spot (frontend/src/lib/pdfread.js, comparePdf)."""
from __future__ import annotations

import base64
import re
import unicodedata
import zlib
from datetime import date, datetime, timezone

import pytest

from app.services import pdf

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def _text(body: bytes) -> str:
    """The strings drawn with Tj, joined by spaces (the same reading as pdfread.js)."""
    items = []
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", body, re.S):
        try:
            data = zlib.decompress(base64.a85decode(m.group(1).strip(), adobe=True))
        except Exception:  # noqa: BLE001 - images and other streams
            continue
        for s in re.findall(rb"\(((?:\\.|[^\\()])*)\)\s*Tj", data):
            items.append(re.sub(rb"\\(.)", rb"\1", s).decode("latin-1"))
    return " ".join(items)


def _norm(s: str) -> str:
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _count(hay: str, value: str) -> int:
    return len(re.findall(rf"(?<= ){re.escape(value)}(?= )", hay))


def _long(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def _print(domain, fields: dict, private: dict) -> str:
    data = pdf.PrintData(
        fields=fields, issuer_name="Demo Issuer", authority_name="Demo Authority", accreditation_ref="REF-1",
        accreditation_basis="Basis", tar_id="urn:tar:eip155.31337:0x" + "1" * 40, version=1,
        checksum="0x" + "ab" * 32, verify_url="http://localhost:8000/verify?tar=x&v=1&h=abababab",
        issued_on=datetime(2026, 12, 11, 10, tzinfo=timezone.utc), private=private,
        signer_id="TQ-1", signer_name="Demo Technician", signer_methods=["EN 12390-3"])
    return f" {_norm(_text(pdf.credential_pdf(domain.name, data)))} "


CASES = {
    "labs": dict(certificateNumber="UBT-2026-0042", testStandard="EN 12390-3:2019", testDate=date(2026, 11, 20),
                 sample="Concrete cubes 150 mm", result="Compressive strength 38.2 MPa",
                 conformity="Conforms to C30/37", client="Demo Construction LLC"),
    "academia": dict(diplomaNumber="UBT-D-2026-001", programmeId="UBT-CSE-BSC",
                     programmeName="Computer Science and Engineering", degree="Bachelor of Science",
                     awardDate=date(2026, 11, 20), graduateName="Arta Gashi"),
    "employment": dict(certificateNumber="PB-WE-2026-0007", employeeName="Arta Gashi", jobTitle="Site engineer",
                       activityCode="41.20", startDate=date(2021, 4, 1), endDate=date(2026, 11, 27),
                       workingTime="Full-time, 40 hours a week", duties="Supervision of concrete works",
                       issueDate=date(2026, 12, 9)),
}


@pytest.mark.parametrize("name", CASES)
def test_printed_counts_match_the_layout(name, labs, academia, employment):
    domain = {"labs": labs, "academia": academia, "employment": employment}[name]
    fields, private = domain.build_credential_fields(domain.credential_input(**CASES[name]), salt="s")
    hay = _print(domain, fields, private)
    dates = {domain.date_field, *(domain.period_fields or ())}
    for label, field in domain.display_fields:
        if field.endswith("Hash") or field not in fields:
            continue
        value = _long(fields[field]) if field in dates else str(fields[field])
        expected = domain.printed_counts.get(field, 1)
        assert _count(hay, _norm(value)) == expected, f"{name}: {label} '{value}' printed {_count(hay, _norm(value))}x"


def test_editing_one_spot_is_caught(employment):
    fields, private = employment.build_credential_fields(employment.credential_input(**CASES["employment"]), salt="s")
    hay = _print(employment, fields, private)
    edited = hay.replace(" site engineer ", " chief engineer ", 1)
    assert _count(edited, "site engineer") < employment.printed_counts["jobTitle"]

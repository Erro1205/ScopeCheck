"""Compare a claimed job with ARBK's Open Data file (imported by scripts/import_arbk.py).

The job check is advisory: it is not signed, anchored or part of the six checks. The same
lookup lets an employer sign itself up (services/signup.py). The file is a snapshot with the registration month, the closing date and the main activity, so a result
says what the file contradicts and what it cannot show. Another source (a live API) can
replace `find` and keep `compare`.
"""
from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from app.domains.employment.scope import nace_matches, normalise_nace

MAX_AGE_DAYS = 30


@dataclass
class Business:
    nui: str
    name: str
    status: str
    registered: str | None       # "YYYY-MM": the file has no day
    closed: str | None
    activity_code: str | None
    activity: str | None


def _fold(text: str | None) -> str:
    """Lower case without accents, so "ndertimi" finds "Ndërtimi"."""
    plain = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).casefold().split())


class RegisterFile:
    def __init__(self, path: Path):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(f"{self.path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)

    def info(self) -> dict | None:
        if not self.path.exists():
            return None
        db = self._connect()
        try:
            meta = dict(db.execute("SELECT key, value FROM meta"))
        finally:
            db.close()
        return {"fileDate": meta["fileDate"], "rows": int(meta["rows"]), "sha256": meta["sha256"]}

    def find(self, nui: str) -> Business | None:
        db = self._connect()
        try:
            row = db.execute("SELECT * FROM business WHERE nui = ?", (nui,)).fetchone()
        finally:
            db.close()
        return Business(*row) if row else None

    def search(self, text: str, limit: int) -> list[Business]:
        db = self._connect()
        try:
            db.create_function("fold", 1, _fold, deterministic=True)
            rows = db.execute("SELECT * FROM business WHERE nui = ?1 OR instr(fold(name), ?2) > 0 "
                              "ORDER BY nui = ?1 DESC, fold(name) = ?2 DESC, length(name), nui LIMIT ?3",
                              (text.strip(), _fold(text), limit)).fetchall()
        finally:
            db.close()
        return [Business(*r) for r in rows]


# Made-up companies for demos. Their numbers start with "DEMO-", so they can never be
# mistaken for, or looked up as, real ones.
DEMO_PREFIX = "DEMO-"
DEMO_BUSINESSES = {b.nui: b for b in (
    Business("DEMO-810000002", "Closed Builders LLC (demo)", "Shuar", "2015-06", "2023-03-01", "4120",
             "Construction of buildings"),
    Business("DEMO-810000003", "Dardania Web Studio LLC (demo)", "Regjistruar", "2021-06", None, "6201",
             "Computer programming activities"),
    Business("DEMO-810000004", "Rugova Kitchen LLC (demo)", "Regjistruar", "2019-09", None, "5610",
             "Restaurants and mobile food service activities"),
)}
# Where a sign-up code would go. ARBK's public data has no contact details for real businesses.
DEMO_CONTACTS = {"DEMO-810000003": "info@dardania-web.example", "DEMO-810000004": "info@rugova-kitchen.example",
                 "DEMO-810000002": "info@closed-builders.example"}


def search_businesses(register: RegisterFile, text: str, limit: int = 8) -> list[Business]:
    """By number or part of the name: made-up businesses first, then ARBK's file if imported."""
    wanted = _fold(text)
    demo = [b for b in DEMO_BUSINESSES.values() if wanted == _fold(b.nui) or wanted in _fold(b.name)]
    real = register.search(text, limit) if register.info() else []
    return (demo + real)[:limit]


def check_employer(register: RegisterFile, number: str, *, start: date, end: date | None, as_of: date,
                   activity: str, today: date) -> dict:
    """Pick the source from the business number and compare. "unchecked" when there is none."""
    number = number.strip()
    if number.startswith(DEMO_PREFIX):
        source, file_date, business = "demo", today, DEMO_BUSINESSES.get(number)
        if business is None:
            return {"result": "unchecked", "reason": "This demo employer is not in the made-up demo register.", "findings": []}
    elif re.fullmatch(r"[0-9]{8,9}", number):
        info = register.info()
        if info is None:
            return {"result": "unchecked", "reason": "ARBK's file is not imported.", "findings": []}
        source, file_date, business = "arbk-open-data", date.fromisoformat(info["fileDate"]), register.find(number)
    else:
        return {"result": "unchecked", "reason": f"{number} is not an 8 or 9 digit business number.", "findings": []}
    return {**compare(business, start=start, end=end, as_of=as_of, activity=activity, file_date=file_date, today=today),
            "source": source, "fileDate": file_date.isoformat()}


def _d(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def compare(b: Business | None, *, start: date, end: date | None, activity: str, file_date: date,
            today: date, as_of: date | None = None) -> dict:
    """Findings are "ok", "conflict" or "unknown"; one conflict decides the result.
    Without an end, the job is checked up to `as_of` (the issue date), or today."""
    if end and end < start:
        raise ValueError("the job cannot end before it starts")
    until = end or as_of or today
    if until < start:
        raise ValueError("the issue date cannot be before the job starts")
    if until > today:
        raise ValueError("the job dates cannot be in the future")
    found: list[dict] = []

    def add(title: str, result: str, text: str) -> None:
        found.append({"title": title, "result": result, "text": text})

    if b is None:
        add("In the register", "conflict", "No business with this number is listed.")
    else:
        add("In the register", "ok", f"{b.name} is listed.")
        if not b.registered:
            add("Registered before the job", "unknown", "The register data has no registration date.")
        else:
            year, month = map(int, b.registered.split("-"))
            when = f"{date(year, month, 1):%B %Y}"
            if (start.year, start.month) < (year, month):
                add("Registered before the job", "conflict", f"Registered in {when}, after the job started ({_d(start)}).")
            elif (start.year, start.month) == (year, month):
                add("Registered before the job", "unknown",
                    f"Registered in {when}, the month the job started. The register data doesn't give the day.")
            else:
                add("Registered before the job", "ok", f"Registered in {when}.")

        title, closed = "Open until the job ended", date.fromisoformat(b.closed) if b.closed else None
        passive = re.fullmatch(r"Pasiv-(\d\d/\d\d/\d{4})", b.status)
        passive_on = datetime.strptime(passive[1], "%d/%m/%Y").date() if passive else None
        if b.status == "Shuar" and closed and closed < until:
            add(title, "conflict", f"Closed on {_d(closed)}, before {'the job ended' if end else 'the issue date'} ({_d(until)}).")
        elif b.status == "Shuar" and not closed:
            add(title, "unknown", "Closed, but the register data doesn't say when.")
        elif b.status == "Shuar":
            add(title, "ok", f"Closed on {_d(closed)}, not before the job ended.")
        elif closed:
            add(title, "unknown", f"The register lists status \"{b.status}\" and also a closing date, {_d(closed)}.")
        elif passive_on and until > passive_on:
            add(title, "unknown", f"Marked passive since {_d(passive_on)}, and the job runs past that date.")
        elif passive_on:
            add(title, "ok", f"Marked passive since {_d(passive_on)}, not before the job ended.")
        elif b.status == "Regjistruar" and until <= file_date:
            add(title, "ok", f"Listed as registered on {_d(file_date)}, with no closing date.")
        else:
            add(title, "unknown", f"The register lists status \"{b.status}\" on {_d(file_date)}.")

        if not b.activity_code:
            add("Business activity", "unknown", "The register lists no activity for this business.")
        elif nace_matches(b.activity_code, activity) or nace_matches(activity, b.activity_code):
            add("Business activity", "ok",
                f"Its main activity is {normalise_nace(b.activity_code)} {b.activity}.")
        else:
            add("Business activity", "unknown",
                f"Its main activity is {normalise_nace(b.activity_code)} {b.activity}. "
                "The register data doesn't list other activities, so this isn't a conflict.")
    age = (today - file_date).days
    if age > MAX_AGE_DAYS:
        add("Age of the file", "unknown", f"The file is {age} days old. Import a newer one.")
    results = {f["result"] for f in found}
    return {"result": "conflict" if "conflict" in results else "unknown" if "unknown" in results else "ok",
            "findings": found}

"""Employers sign themselves up, without the business registry taking part.

1. Look the business up in the register's public data (services/register.py).
2. It must be open, with a known start month and main activity, in a recent file.
3. The owner proves the business is theirs with a one-time code sent to its contact.
4. ScopeCheck signs a BusinessRegistration with its own key, as its own pinned authority.
   It never signs as ARBK, and verifiers see that the registry took no part.

Step 3 needs a contact that already belongs to the business. ARBK's public data has none,
so only the made-up demo businesses can finish. Asking the visitor for an address would
prove nothing: anyone could type their own.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.core.models import utcnow
from app.domains.employment.scope import normalise_nace
from app.services.register import DEMO_BUSINESSES, DEMO_CONTACTS, DEMO_PREFIX, MAX_AGE_DAYS, Business, RegisterFile

CODE_MINUTES = 10
MAX_TRIES = 5
MAX_CODES_PER_HOUR = 5


class SignupError(ValueError):
    pass


def look_up(register: RegisterFile, number: str, today: date) -> tuple[Business, date]:
    """The business and the day its data is from."""
    number = number.strip()
    if number.startswith(DEMO_PREFIX):
        found, day = DEMO_BUSINESSES.get(number), today
    else:
        info = register.info()
        if info is None:
            raise SignupError("ARBK's file is not imported, so this business can't be looked up.")
        found, day = register.find(number), date.fromisoformat(info["fileDate"])
    if found is None:
        raise SignupError("No business with this number is in the register.")
    return found, day


def valid_from(b: Business, file_date: date) -> date:
    """The file gives only the month of registration. Count from the first of the next month,
    so no day before the business existed is ever covered, or from the file's own date if
    that is earlier: the business was listed by then."""
    year, month = map(int, b.registered.split("-"))
    return min(date(year + month // 12, month % 12 + 1, 1), file_date)


def problem(b: Business, file_date: date, today: date) -> str | None:
    """Why this business can't sign up, or None."""
    if b.status != "Regjistruar" or b.closed:
        return f'The register doesn\'t list this business as open (its status is "{b.status}").'
    if (today - file_date).days > MAX_AGE_DAYS:
        return f"The register data is {(today - file_date).days} days old. A newer file is needed first."
    if not b.registered or not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", b.registered):
        return "The register data doesn't say when this business was registered."
    if not re.fullmatch(r"\d{2}\.\d{1,2}", normalise_nace(b.activity_code or "")):
        return "The register lists no main activity for this business."
    if b.nui not in DEMO_CONTACTS:
        return ("We found this business, but can't confirm who owns it yet: ARBK's public data has no contact details "
                "to send a code to.")
    return None


@dataclass
class _Pending:
    number: str
    digest: bytes
    expires: datetime
    tries_left: int = MAX_TRIES


def _digest(session: str, code: str) -> bytes:
    return hashlib.sha256(f"{session}:{code}".encode()).digest()


class SignupCodes:
    """One-time codes, kept in memory only: after a restart the owner asks for a new one."""

    def __init__(self, now: Callable[[], datetime] = utcnow):
        self._now = now
        self._pending: dict[str, _Pending] = {}
        self._sent: dict[str, list[datetime]] = {}
        # Held from checking a code until the registration is stored, so a double click or two
        # people with two codes can't register the same business twice.
        self.lock = asyncio.Lock()

    def create(self, number: str) -> tuple[str, str]:
        now = self._now()
        recent = [t for t in self._sent.get(number, []) if t > now - timedelta(hours=1)]
        if len(recent) >= MAX_CODES_PER_HOUR:
            raise SignupError("Too many codes were requested for this business. Try again in an hour.")
        self._sent[number] = [*recent, now]
        # A new code replaces the old one; expired ones are dropped.
        self._pending = {k: p for k, p in self._pending.items() if p.number != number and p.expires > now}
        session, code = secrets.token_urlsafe(24), f"{secrets.randbelow(10**6):06d}"
        self._pending[session] = _Pending(number, _digest(session, code), now + timedelta(minutes=CODE_MINUTES))
        return session, code

    def check(self, session: str, code: str) -> str:
        """The business number this code proves. The code stays usable until `finish`, so a
        failed registration can be retried."""
        p = self._pending.get(session)
        if p is None or p.expires <= self._now():
            self._pending.pop(session, None)
            raise SignupError("This code has expired or was already used. Ask for a new one.")
        if not hmac.compare_digest(p.digest, _digest(session, re.sub(r"\s", "", code))):
            p.tries_left -= 1
            if p.tries_left <= 0:
                del self._pending[session]
                raise SignupError("Too many wrong codes. Ask for a new one.")
            raise SignupError(f"That code is wrong. Tries left: {p.tries_left}.")
        return p.number

    def finish(self, session: str) -> None:
        self._pending.pop(session, None)

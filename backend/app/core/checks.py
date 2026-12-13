"""The six checks. Pure functions: the collector fetches everything first.

1. authentic          SHA-256(JCS(payload)) equals getChecksum(version) on-chain,
                      for the credential and every record it relies on.
2. accredited_issuer  The authorisation is signed by the pinned trust anchor (every
                      version), names the credential's issuer, and the credential is
                      signed with the key that authorisation gives the issuer.
3. in_scope           The credential's scope item is in the authorisation version in
                      effect on the credential date (normalised by the domain rule). For
                      period credentials (employment): in every version in effect during
                      the whole period.
4. valid_on_date      That version was active and within validFrom..validTo, and the
                      credential was registered on-chain no earlier than the credential
                      date, within the registration window, and while the issuer was
                      still active and in scope. This blocks backdating. Period
                      credentials: also active and valid for the whole period, which
                      must end on or before the credential date.
5. not_withdrawn      Later versions: revocation of the credential fails; a later
                      suspension, withdrawal or scope reduction of the issuer is shown
                      as a notice (the credential stays historically valid).
6. qualified_signer   The signer's qualification (issued and signed by the issuer) was
                      active and covered the scope item on the credential date, and
                      still at registration. "na" for domains without signers.
   recorded_at_time   Employment's sixth check instead: the start (and end) of the period
                      was anchored on-chain within the registration window of that date.
                      Otherwise a notice: recorded afterwards, before or after the
                      employer joined ScopeCheck; the dates rest on the employer's word.

Each domain supplies the rules these checks apply: the authority type it trusts,
its scope rule, one date or a period, and the words its verdicts use ("accredited"
for labs, "registered" for employers).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from app.core.canonical import normalize_checksum, sha256_hex
from app.core.authority import authority_kind
from app.core.domain import Domain
from app.core.models import (
    AuthorisationStatus,
    CheckResult,
    CheckStatus as S,
    CredentialStatus,
    QualificationStatus,
    Verdict,
    end_of_day,
    human_date,
    parse_date,
    start_of_day,
)
from app.core.signing import verify_payload
from app.core.trust import TrustAnchors
from app.core.versions import TarHistory, TarVersion, changes_after, effective_version, start_of_state

LABELS = {
    "authentic": "Authentic",
    "accredited_issuer": "Accredited issuer",
    "in_scope": "In scope",
    "valid_on_date": "Valid on date",
    "not_withdrawn": "Not withdrawn",
    "qualified_signer": "Qualified signer",
    "recorded_at_time": "Recorded at the time",
}


@dataclass
class VerificationBundle:
    credential: TarHistory
    authorisation: TarHistory | None = None
    qualification: TarHistory | None = None
    claims_version: int | None = None        # version named in the QR code; default: current
    presented: dict | None = None            # a document handed to the verifier, if any
    hash_hint: str | None = None             # checksum prefix printed in the QR code
    problems: list[str] = field(default_factory=list)   # fetch problems (missing TARs...)


def _r(check_id: str, status: S, message: str, details: list[str] | None = None) -> CheckResult:
    return CheckResult(check_id, LABELS[check_id], status, message, details or [])


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _claims_version(bundle: VerificationBundle) -> TarVersion | None:
    cred = bundle.credential
    if bundle.claims_version is not None:
        return cred.get(bundle.claims_version)
    issued = [v for v in cred.versions if v.data.get("status") != CredentialStatus.REVOKED.value]
    return issued[-1] if issued else cred.versions[0]


def _article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _span(versions: list[TarVersion], start, end) -> list[TarVersion] | None:
    """The authorisation versions in effect at any time from `start` to `end` (days),
    in order; None if nothing was in effect on the start day."""
    first = effective_version(versions, end_of_day(start))
    if first is None:
        return None
    return [first] + [v for v in changes_after(versions, end_of_day(start)) if v.effective_from <= end_of_day(end)]


def _when_left_scope(domain: Domain, versions: list[TarVersion], item: str, until: TarVersion) -> TarVersion:
    """The version (up to `until`) at which `item` dropped out of the scope."""
    ordered = sorted(versions, key=lambda v: (v.effective_from, v.version))
    removed_at = until
    was_in = False
    for v in ordered[: ordered.index(until) + 1]:
        now_in = domain.in_scope(v.data.get("scope", []), item)
        if was_in and not now_in:
            removed_at = v
        was_in = now_in
    return removed_at


# --- 1 ---------------------------------------------------------------------------------

def check_authentic(bundle: VerificationBundle, cv: TarVersion, domain: Domain) -> CheckResult:
    details: list[str] = []
    failures: list[str] = []

    if bundle.presented is not None:
        presented_hash = sha256_hex(bundle.presented)
        if normalize_checksum(cv.onchain_checksum) != presented_hash:
            failures.append(
                f"The {domain.credential_noun} you presented does not match the on-chain record "
                f"(version {cv.version}): its content was changed.")
        else:
            details.append("The presented document matches the on-chain checksum.")

    if bundle.hash_hint:
        hint = normalize_checksum(bundle.hash_hint) or ""
        if not cv.computed_checksum.startswith(hint):
            failures.append("The checksum printed in the QR code does not match this record.")

    histories: list[tuple[str, TarHistory | None]] = [
        (_cap(domain.credential_noun), bundle.credential),
        (_cap(domain.authorisation_noun), bundle.authorisation),
        (f"{_cap(domain.signer_noun)} qualification", bundle.qualification),
    ]
    count = 0
    for name, history in histories:
        if history is None:
            continue
        for v in history.versions:
            count += 1
            if v.onchain_checksum is None:
                failures.append(f"{name} v{v.version}: no checksum found on-chain.")
            elif not v.checksum_ok:
                failures.append(f"{name} v{v.version}: data does not match the on-chain checksum.")
    if failures:
        return _r("authentic", S.FAIL, failures[0], failures[1:] + details)
    return _r("authentic", S.PASS, f"Checksums of {count} record versions match the chain.",
              details + [f"On-chain checksum: 0x{cv.computed_checksum}"])


# --- 2 ---------------------------------------------------------------------------------

def check_accredited_issuer(bundle: VerificationBundle, cv: TarVersion, domain: Domain,
                            anchors: TrustAnchors) -> CheckResult:
    claims = cv.data
    a = domain.authorisation_noun
    auth = bundle.authorisation
    # A record is checked against the anchor it names; if that isn't pinned, against the domain's authority.
    named = auth.versions[0].data.get("authority", {}).get("id") if auth else None
    anchor = anchors.for_domain(domain.name, named)
    kind = authority_kind(domain.authority_kind)
    if anchor is None:
        return _r("accredited_issuer", S.FAIL, f"No trust anchor is configured for {domain.label}.")
    if anchor.kind and anchor.kind not in domain.authority_kinds():
        need = kind.label.lower()
        return _r("accredited_issuer", S.FAIL,
                  f"{anchor.name} is pinned as {_article(anchor.kind)} {anchor.kind.replace('-', ' ')}, but the "
                  f"{domain.label.lower()} domain needs {_article(need)} {need}.")
    if anchor.kind:
        kind = authority_kind(anchor.kind)
    if auth is None:
        return _r("accredited_issuer", S.FAIL,
                  f"The {domain.credential_noun} does not point to a readable {a} record.")

    for v in auth.versions:
        if v.data.get("type") != domain.authorisation_type or v.data.get("domain") != domain.name:
            return _r("accredited_issuer", S.FAIL,
                      f"The linked record is not a {domain.authorisation_type} (v{v.version}).")
        if v.data.get("authority", {}).get("id") != anchor.id or not verify_payload(v.data, anchor.publicKeyJwk):
            claimed = v.data.get("authority", {}).get("name", "an unknown party")
            return _r("accredited_issuer", S.FAIL,
                      f"{_cap(a)} not issued by the trusted {domain.authority_noun} {anchor.name}.",
                      [f"Version {v.version} claims to come from {claimed} but is not signed with "
                       f"{anchor.name}'s pinned key ({anchor.keyId[:12]}…)."])

    if anchor.registryOwner:
        for name, h in ((a, auth), (domain.credential_noun, bundle.credential)):
            if (h.owner or "").lower() != anchor.registryOwner.lower():
                return _r("accredited_issuer", S.FAIL,
                          f"The {name} contract is not owned by the pinned registry wallet.")

    issuer_id = claims.get("issuer", {}).get("id")
    subjects = {v.data["subject"]["id"] for v in auth.versions}
    if subjects != {issuer_id}:
        return _r("accredited_issuer", S.FAIL,
                  f"The {domain.credential_noun} names issuer '{issuer_id}', but the {a} "
                  f"belongs to '{', '.join(sorted(subjects))}'.")

    keys = {v.data["subject"]["keyId"]: v.data["subject"]["publicKeyJwk"] for v in auth.versions}
    for v in bundle.credential.versions:
        key_id = (v.data.get("proof") or {}).get("keyId")
        if key_id not in keys or not verify_payload(v.data, keys[key_id]):
            return _r("accredited_issuer", S.FAIL,
                      f"{_cap(domain.credential_noun)} v{v.version} is not signed with the key "
                      f"{anchor.name} registered for {claims['issuer'].get('name', issuer_id)}.")

    latest = auth.latest.data
    return _r("accredited_issuer", S.PASS,
              f"{latest['subject']['name']} is {kind.authorised_by or domain.authorised_by} {anchor.name} ({latest.get('reference', '')}).",
              [f"{_cap(a)} TAR: {auth.tar_id}",
               f"Authority type: {kind.label}",
               f"Trust anchor key: {anchor.keyId}",
               f"Basis: {latest.get('basis', '')}"])


# --- 3 ---------------------------------------------------------------------------------

def check_in_scope(bundle: VerificationBundle, cv: TarVersion, domain: Domain) -> CheckResult:
    item = domain.credential_scope_item(cv.data)
    day = domain.credential_date(cv.data)
    period = domain.credential_period(cv.data)
    auth = bundle.authorisation
    a, ok = domain.authorisation_noun, domain.authorised_word
    if auth is None:
        return _r("in_scope", S.FAIL, f"No {a} to compare the scope with.")
    if period:
        return _in_scope_for_period(auth, item, period, domain)
    ev = effective_version(auth.versions, end_of_day(day))
    if ev is None:
        return _r("in_scope", S.FAIL,
                  f"{domain.issuer_noun} had no {a} in effect on the {domain.date_noun} ({human_date(day)}).")
    scope = ev.data.get("scope", [])
    if domain.in_scope(scope, item):
        return _r("in_scope", S.PASS,
                  f"{item} is in the {ok} scope on {human_date(day)}.",
                  [f"{_cap(a)} version {ev.version} ({ev.data.get('event')}), effective "
                   f"{human_date(ev.effective_from)}; matched as '{domain.normalise(item)}'."])
    return _r("in_scope", S.FAIL,
              f"{domain.issuer_noun} not {ok} for {item} on {domain.date_noun}.",
              [f"Scope on {human_date(day)} (version {ev.version}): {', '.join(scope)}"])


def _in_scope_for_period(auth: TarHistory, item: str, period, domain: Domain) -> CheckResult:
    """Period credentials: the item must be in scope in every version in effect from start to end."""
    start, end = period
    a, ok, p = domain.authorisation_noun, domain.authorised_word, domain.period_noun
    span = _span(auth.versions, start, end)
    if span is None:
        return _r("in_scope", S.FAIL,
                  f"{domain.issuer_noun} had no {a} in effect at the start of the {p} ({human_date(start)}).")
    for v in span:
        scope = v.data.get("scope", [])
        if not domain.in_scope(scope, item):
            since = max(v.effective_from, start_of_day(start))
            return _r("in_scope", S.FAIL,
                      f"{domain.issuer_noun} not {ok} for {item} during the whole {p}.",
                      [f"Scope from {human_date(since)} (version {v.version}): {', '.join(scope)}"])
    return _r("in_scope", S.PASS,
              f"{item} is in the {ok} scope from {human_date(start)} to {human_date(end)}.",
              [f"{len(span)} {a} version(s) in effect during the {p}; matched as '{domain.normalise(item)}'."])


# --- 4 ---------------------------------------------------------------------------------

def check_valid_on_date(bundle: VerificationBundle, cv: TarVersion, domain: Domain) -> CheckResult:
    claims = cv.data
    item = domain.credential_scope_item(claims)
    day = domain.credential_date(claims)
    period = domain.credential_period(claims)
    auth = bundle.authorisation
    noun = _cap(domain.credential_noun)
    issuer = domain.issuer_noun.lower()
    a, ok = domain.authorisation_noun, domain.authorised_word
    if auth is None:
        return _r("valid_on_date", S.FAIL, f"No {a} to check dates against.")
    if period:
        problem = _period_problem(auth, period, day, domain)
        if problem:
            return problem

    ev = effective_version(auth.versions, end_of_day(day))
    if ev is None:
        return _r("valid_on_date", S.FAIL,
                  f"{domain.issuer_noun} was not yet {ok} on the {domain.date_noun} ({human_date(day)}).")
    status = ev.data.get("status")
    if status != AuthorisationStatus.ACTIVE.value:
        since = start_of_state(auth.versions, ev, "status")
        word = "suspended" if status == AuthorisationStatus.SUSPENDED.value else status
        return _r("valid_on_date", S.FAIL,
                  f"{domain.issuer_noun} {a} was {word} on the {domain.date_noun} "
                  f"(since {human_date(since.effective_from)}).")
    valid_from, valid_to = parse_date(ev.data["validFrom"]), parse_date(ev.data["validTo"])
    if not (valid_from <= day <= valid_to):
        return _r("valid_on_date", S.FAIL,
                  f"{_cap(a)} not valid on the {domain.date_noun} ({human_date(day)}): "
                  f"valid {human_date(valid_from)} to {human_date(valid_to)}.")

    reg = cv.registered_at
    if reg is None:
        return _r("valid_on_date", S.FAIL, f"{noun} registration time not found on-chain.")
    if reg < start_of_day(day):
        return _r("valid_on_date", S.FAIL,
                  f"{noun} was registered on {human_date(reg)}, before its {domain.date_noun} "
                  f"({human_date(day)}).")
    limit = end_of_day(day) + timedelta(days=domain.registration_window_days)
    if reg > limit:
        days = (reg.date() - day).days
        return _r("valid_on_date", S.FAIL,
                  f"{noun} registered {days} days after the {domain.date_noun} "
                  f"(limit {domain.registration_window_days} days).")

    at_reg = effective_version(auth.versions, reg)
    if at_reg is None or at_reg.data.get("status") != AuthorisationStatus.ACTIVE.value:
        since = start_of_state(auth.versions, at_reg, "status") if at_reg else None
        what = "suspension" if at_reg and at_reg.data.get("status") == AuthorisationStatus.SUSPENDED.value \
            else "withdrawal"
        when = f" on {human_date(since.effective_from)}" if since else ""
        return _r("valid_on_date", S.FAIL, f"{noun} registered after {issuer} {what}{when}.",
                  [f"Registered on-chain {reg.isoformat()}; the {domain.date_noun} it claims is "
                   f"{human_date(day)}. A {domain.credential_noun} cannot be backdated past a {what}."])
    # Out of scope on the test date is check 3's finding; here only a reduction
    # between the test date and the registration counts.
    if domain.in_scope(ev.data.get("scope", []), item) and not domain.in_scope(at_reg.data.get("scope", []), item):
        removed = _when_left_scope(domain, auth.versions, item, at_reg)
        return _r("valid_on_date", S.FAIL,
                  f"{noun} registered after the scope reduction on {human_date(removed.effective_from)} "
                  f"that removed {item}.")

    lag = (reg.date() - day).days
    details = [f"Valid {human_date(valid_from)} to {human_date(valid_to)}",
               f"Registered on-chain {reg.isoformat()} (block {cv.block_number})",
               f"Registration window: {domain.registration_window_days} days"]
    if period:
        start, end = period
        return _r("valid_on_date", S.PASS,
                  f"{_cap(a)} active from {human_date(start)} to {human_date(end)} and on the "
                  f"{domain.date_noun}; registered on-chain {lag} day(s) later.", details)
    return _r("valid_on_date", S.PASS,
              f"{_cap(a)} active on {human_date(day)}; registered on-chain {lag} day(s) later.", details)


def _period_problem(auth: TarHistory, period, day, domain: Domain) -> CheckResult | None:
    """Period credentials: the period ends by the credential date, and the issuer was
    authorised (active, within validFrom..validTo) on every day of it."""
    start, end = period
    a, ok, p = domain.authorisation_noun, domain.authorised_word, domain.period_noun
    if end < start:
        return _r("valid_on_date", S.FAIL,
                  f"The {p} ends ({human_date(end)}) before it starts ({human_date(start)}).")
    if end > day:
        return _r("valid_on_date", S.FAIL,
                  f"The {p} ends ({human_date(end)}) after the {domain.date_noun} ({human_date(day)}).")
    span = _span(auth.versions, start, end)
    if span is None:
        return _r("valid_on_date", S.FAIL,
                  f"{domain.issuer_noun} was not yet {ok} at the start of the {p} ({human_date(start)}).")
    for v in span:
        status = v.data.get("status")
        if status != AuthorisationStatus.ACTIVE.value:
            since = start_of_state(auth.versions, v, "status")
            word = "suspended" if status == AuthorisationStatus.SUSPENDED.value else status
            return _r("valid_on_date", S.FAIL,
                      f"{domain.issuer_noun} {a} was {word} during the {p} "
                      f"(since {human_date(since.effective_from)}).")
    valid_from, valid_to = parse_date(span[0].data["validFrom"]), parse_date(span[-1].data["validTo"])
    if valid_from > start:
        return _r("valid_on_date", S.FAIL,
                  f"{_cap(a)} not valid at the start of the {p} ({human_date(start)}): "
                  f"valid from {human_date(valid_from)}.")
    if valid_to < end:
        return _r("valid_on_date", S.FAIL,
                  f"{_cap(a)} not valid at the end of the {p} ({human_date(end)}): "
                  f"valid to {human_date(valid_to)}.")
    return None


# --- 5 ---------------------------------------------------------------------------------

def check_not_withdrawn(bundle: VerificationBundle, cv: TarVersion, domain: Domain, now: datetime) -> CheckResult:
    claims = cv.data
    item = domain.credential_scope_item(claims)
    day = domain.credential_date(claims)
    noun = _cap(domain.credential_noun)

    for v in bundle.credential.versions:
        if v.version >= cv.version and v.data.get("status") == CredentialStatus.REVOKED.value:
            reason = v.data.get("note")
            return _r("not_withdrawn", S.FAIL,
                      f"{noun} revoked on {human_date(v.effective_from)}" + (f": {reason}" if reason else "."))

    notices: list[str] = []
    newer = [v for v in bundle.credential.versions if v.version > cv.version]
    if newer:
        notices.append(f"A newer version (v{newer[-1].version}) of this {domain.credential_noun} exists.")

    auth = bundle.authorisation
    if auth is not None:
        on_day = effective_version(auth.versions, end_of_day(day))
        was_in = bool(on_day) and domain.in_scope(on_day.data.get("scope", []), item)
        for v in changes_after(auth.versions, end_of_day(day)):
            event, when = v.data.get("event"), human_date(v.effective_from)
            if event == "suspension":
                notices.append(f"{domain.issuer_noun} suspended on {when}.")
            elif event == "withdrawal":
                notices.append(f"{_cap(domain.authorisation_noun)} withdrawn on {when}.")
            elif event == "reinstatement":
                notices.append(f"{domain.issuer_noun} reinstated on {when}.")
            now_in = domain.in_scope(v.data.get("scope", []), item)
            if was_in and not now_in:
                notices.append(f"{item} removed from the scope on {when}.")
            was_in = now_in
        latest = auth.latest.data
        valid_to = parse_date(latest["validTo"])
        if day <= valid_to < now.date():  # expired after the credential date (before it is check 4's finding)
            notices.append(f"{_cap(domain.authorisation_noun)} expired on {human_date(valid_to)}.")

    qual = bundle.qualification
    if qual is not None:
        for v in changes_after(qual.versions, end_of_day(day)):
            if v.data.get("status") == QualificationStatus.REVOKED.value:
                notices.append(f"{_cap(domain.signer_noun)} qualification revoked on {human_date(v.effective_from)}.")

    if notices:
        return _r("not_withdrawn", S.WARN,
                  f"Changed since the {domain.date_noun}: {notices[0]}", notices)
    return _r("not_withdrawn", S.PASS,
              f"No suspension, scope reduction or revocation since the {domain.date_noun}.")


# --- 6 ---------------------------------------------------------------------------------

def check_qualified_signer(bundle: VerificationBundle, cv: TarVersion, domain: Domain) -> CheckResult:
    if not domain.requires_signer:
        return _r("qualified_signer", S.NA, f"Not used for {domain.label.lower()}.")
    claims = cv.data
    item = domain.credential_scope_item(claims)
    day = domain.credential_date(claims)
    who = _cap(domain.signer_noun)
    qual = bundle.qualification
    if not claims.get("signer"):
        return _r("qualified_signer", S.FAIL, f"The {domain.credential_noun} names no {domain.signer_noun}.")
    if qual is None:
        return _r("qualified_signer", S.FAIL, f"{who} qualification record not found.")

    issuer_id = claims.get("issuer", {}).get("id")
    keys = {}
    if bundle.authorisation is not None:
        keys = {v.data["subject"]["keyId"]: v.data["subject"]["publicKeyJwk"] for v in bundle.authorisation.versions}
    for v in qual.versions:
        if v.data.get("type") != domain.qualification_type:
            return _r("qualified_signer", S.FAIL, f"The signer record is not a {domain.qualification_type}.")
        if v.data.get("issuer", {}).get("id") != issuer_id:
            return _r("qualified_signer", S.FAIL,
                      f"{who} qualification was issued by '{v.data.get('issuer', {}).get('id')}', not by the {domain.issuer_noun.lower()}.")
        key_id = (v.data.get("proof") or {}).get("keyId")
        if key_id not in keys or not verify_payload(v.data, keys[key_id]):
            return _r("qualified_signer", S.FAIL,
                      f"{who} qualification v{v.version} is not signed by the {domain.authorised_word} {domain.issuer_noun.lower()}.")

    eq = effective_version(qual.versions, end_of_day(day))
    qid = qual.latest.data.get("qualificationId", "")
    if eq is None:
        return _r("qualified_signer", S.FAIL, f"{who} {qid} was not yet qualified on {human_date(day)}.")
    if eq.data.get("status") != QualificationStatus.ACTIVE.value:
        return _r("qualified_signer", S.FAIL,
                  f"{who} {qid} qualification was revoked on {human_date(start_of_state(qual.versions, eq, 'status').effective_from)}.")
    if not domain.in_scope(eq.data.get("scope", []), item):
        return _r("qualified_signer", S.FAIL,
                  f"{who} {qid} not authorised for {item} on {domain.date_noun}.",
                  [f"Authorised methods: {', '.join(eq.data.get('scope', []))}"])
    if cv.registered_at is not None:
        at_reg = effective_version(qual.versions, cv.registered_at)
        if at_reg is None or at_reg.data.get("status") != QualificationStatus.ACTIVE.value:
            return _r("qualified_signer", S.FAIL,
                      f"{_cap(domain.credential_noun)} registered after the {domain.signer_noun}'s qualification was revoked.")
    return _r("qualified_signer", S.PASS,
              f"{who} {qid} was qualified for {item} on {human_date(day)}.",
              [f"Qualification TAR: {qual.tar_id} (version {eq.version})"])


# --- 6 (period domains) ------------------------------------------------------------------------

def check_recorded_at_time(bundle: VerificationBundle, cv: TarVersion, domain: Domain) -> CheckResult:
    """Was each date of the period anchored on-chain when it happened? Dates recorded
    years later rest on the issuer's word alone: still valid, shown with a notice."""
    period = domain.credential_period(cv.data)
    if not period:
        return _r("recorded_at_time", S.NA, f"Not used for {domain.label.lower()}.")
    start, end = period
    start_field, end_field = domain.period_fields
    p, who = domain.period_noun, domain.issuer_noun.lower()
    window = timedelta(days=domain.registration_window_days)
    upto = sorted((v for v in bundle.credential.versions if v.version <= cv.version), key=lambda v: v.version)

    def first_stating(field: str) -> TarVersion:
        """The first version that states this value: when the date was put on record."""
        return next(v for v in upto if str(v.data.get(field, ""))[:10] == str(cv.data[field])[:10])

    marks = [("start", start, first_stating(start_field))]
    if cv.data.get(end_field):
        marks.append(("end", end, first_stating(end_field)))
    details, late = [], None
    for name, day, v in marks:
        if v.registered_at is None:
            return _r("recorded_at_time", S.WARN, f"The time the {name} of the {p} was anchored was not found on-chain.")
        lag = (v.registered_at.date() - day).days
        details.append(f"{_cap(name)} {human_date(day)}: anchored {human_date(v.registered_at)} "
                       f"(version {v.version}), {lag} day(s) later; limit {domain.registration_window_days} days.")
        if late is None and v.registered_at > end_of_day(day) + window:
            late = (name, day, lag)
    if late is None:
        anchored = " and the end on ".join(human_date(v.registered_at) for _, _, v in marks)
        return _r("recorded_at_time", S.PASS, f"Recorded at the time: the start was anchored on {anchored}.", details)
    name, day, lag = late
    auth = bundle.authorisation
    joined = min(auth.versions, key=lambda v: v.version).registered_at if auth and auth.versions else None
    if name == "start" and joined is not None and start_of_day(day) < joined:
        return _r("recorded_at_time", S.WARN,
                  f"Recorded afterwards: the {p} began before the {who} joined ScopeCheck "
                  f"({human_date(joined)}), so its dates rest on the {who}'s word.", details)
    return _r("recorded_at_time", S.WARN,
              f"Recorded afterwards: the {name} of the {p} was anchored {lag} days after it, "
              f"so it rests on the {who}'s word.", details)


# --- verdict ---------------------------------------------------------------------------------

def verify(bundle: VerificationBundle, domain: Domain, anchors: TrustAnchors, *, now: datetime) -> Verdict:
    cv = _claims_version(bundle)
    if cv is None:
        msg = f"Version {bundle.claims_version} of this record does not exist."
        checks = _relabel([_r(cid, S.FAIL, msg) for cid in domain.check_ids], domain)
        return Verdict("invalid", msg, checks, {"tarId": bundle.credential.tar_id})

    runners = {
        "authentic": lambda: check_authentic(bundle, cv, domain),
        "accredited_issuer": lambda: check_accredited_issuer(bundle, cv, domain, anchors),
        "in_scope": lambda: check_in_scope(bundle, cv, domain),
        "valid_on_date": lambda: check_valid_on_date(bundle, cv, domain),
        "not_withdrawn": lambda: check_not_withdrawn(bundle, cv, domain, now),
        "qualified_signer": lambda: check_qualified_signer(bundle, cv, domain),
        "recorded_at_time": lambda: check_recorded_at_time(bundle, cv, domain),
    }
    try:
        checks = [runners[cid]() for cid in domain.check_ids]
    except (KeyError, ValueError, TypeError) as exc:  # malformed payloads never pass
        msg = f"The record is malformed: {exc}"
        checks = _relabel([_r(cid, S.FAIL, msg) for cid in domain.check_ids], domain)
        return Verdict("invalid", msg, checks, {"tarId": bundle.credential.tar_id})

    _relabel(checks, domain)
    for problem in bundle.problems:
        checks[0].details.append(problem)

    failed = [c for c in checks if c.status == S.FAIL]
    warned = [c for c in checks if c.status == S.WARN]
    if failed:
        verdict, headline = "invalid", failed[0].message
    elif warned:
        verdict, headline = "valid_with_notice", warned[0].message
    else:
        verdict = "valid"
        ok = domain.authorised_word
        where = (f"in scope for the whole {domain.period_noun}" if domain.period_fields
                 else f"in scope and valid on the {domain.date_noun}")
        headline = f"Authentic {domain.credential_noun} from {_article(ok)} {ok} {domain.issuer_noun.lower()}, {where}."
    return Verdict(verdict, headline, checks, summarize(bundle, cv, domain))


def _relabel(checks: list[CheckResult], domain: Domain) -> list[CheckResult]:
    for c in checks:
        c.label = domain.check_label(c.id, c.label)
    return checks


def summarize(bundle: VerificationBundle, cv: TarVersion, domain: Domain) -> dict[str, Any]:
    claims = cv.data
    auth = bundle.authorisation.latest.data if bundle.authorisation else {}
    return {
        "tarId": bundle.credential.tar_id,
        "version": cv.version,
        "latestVersion": bundle.credential.latest.version,
        "type": claims.get("type"),
        "domain": domain.name,
        "issuer": claims.get("issuer", {}),
        "authority": auth.get("authority", {}),
        "authorisationTarId": claims.get("authorisation"),
        "signerTarId": claims.get("signer"),
        "scopeItem": domain.credential_scope_item(claims),
        "date": domain.credential_date(claims).isoformat(),
        "period": [d.isoformat() for d in domain.credential_period(claims)] if domain.period_fields else None,
        "registeredAt": cv.registered_at.isoformat() if cv.registered_at else None,
        "checksum": "0x" + cv.computed_checksum,
        "display": domain.describe_credential(claims, {}),
    }

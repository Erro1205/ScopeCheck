"""Each of the six checks, passing and failing, on in-memory TAR histories."""
from __future__ import annotations

import copy
from datetime import date, datetime, timedelta, timezone

from app.core import lifecycle
from app.core.canonical import checksum, salted_hash
from app.core.checks import VerificationBundle, verify
from app.core.models import AuthorisationEvent as AE
from app.core.signing import sign_payload
from app.core.versions import TarHistory

from conftest import AUTH_ID, CERT_ID, dt, tv

NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)


def run(world, anchors, cert_versions, **kw):
    cred, auth, qual = world.histories(cert_versions)
    bundle = VerificationBundle(credential=cred, authorisation=auth, qualification=qual, **kw)
    return verify(bundle, world.domain, anchors, now=NOW)


def status(verdict) -> dict[str, str]:
    return {c.id: c.status.value for c in verdict.checks}


def check(verdict, check_id):
    return next(c for c in verdict.checks if c.id == check_id)


# --- the demo scenarios -------------------------------------------------------------------------

def test_pass(world, anchors):
    v = run(world, anchors, world.certificate())
    assert v.verdict == "valid", v.to_dict()
    assert set(status(v).values()) == {"pass"}


def test_wrong_scope(world, anchors):
    v = run(world, anchors, world.certificate(standard="EN 14342"))
    assert v.verdict == "invalid"
    assert check(v, "in_scope").status.value == "fail"
    assert v.headline == "Lab not accredited for EN 14342 on test date."
    # never in scope: no invented "scope reduction" in the date check
    assert check(v, "valid_on_date").status.value == "pass"


def test_suspension_after_the_test_keeps_historical_validity(world, anchors):
    cert = world.certificate(test_date=date(2026, 11, 20), registered_at=dt(2026, 11, 22))
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0))
    v = run(world, anchors, cert)
    assert v.verdict == "valid_with_notice"
    assert check(v, "not_withdrawn").status.value == "warn"
    assert "Lab suspended on 1 Dec 2026." in check(v, "not_withdrawn").details
    assert check(v, "valid_on_date").status.value == "pass"


def test_backdated_certificate_after_suspension_fails(world, anchors):
    world.auth_event(AE.SUSPENSION, dt(2026, 12, 1, 0))
    cert = world.certificate(test_date=date(2026, 11, 25), registered_at=dt(2026, 12, 3))
    v = run(world, anchors, cert)
    assert v.verdict == "invalid"
    assert check(v, "valid_on_date").message == "Certificate registered after lab suspension on 1 Dec 2026."
    assert check(v, "in_scope").status.value == "pass"   # the claimed test date itself looks fine


def test_tampered_document_fails(world, anchors):
    cert = world.certificate()
    tampered = copy.deepcopy(cert[0].data)
    tampered["result"] = tampered["result"].replace("38.2", "39.2")
    v = run(world, anchors, cert, presented=tampered)
    assert v.verdict == "invalid"
    assert "does not match the on-chain record" in check(v, "authentic").message


def test_tampered_offchain_storage_fails(world, anchors):
    cert = world.certificate()
    good = checksum(cert[0].data)
    cert[0].data = {**cert[0].data, "result": "Compressive strength 99.9 MPa"}
    cert[0].onchain_checksum = good
    v = run(world, anchors, cert)
    assert check(v, "authentic").status.value == "fail"


def test_wrong_hash_in_qr_fails(world, anchors):
    v = run(world, anchors, world.certificate(), hash_hint="deadbeefdeadbeef")
    assert check(v, "authentic").status.value == "fail"


# --- 2: accredited issuer --------------------------------------------------------------------------

def test_self_registered_accreditation_fails(world, anchors, keys):
    rogue = keys.get_or_create("rogue")
    forged = sign_payload(world.auth_versions[0].data, rogue)   # claims to be DAK, signed by someone else
    world.auth_versions = [tv(AUTH_ID, 1, forged, dt(2025, 1, 27, 9))]
    v = run(world, anchors, world.certificate())
    assert check(v, "accredited_issuer").status.value == "fail"
    assert v.headline.startswith("Accreditation not issued by the trusted accreditation body DAK")


def test_certificate_signed_by_another_key_fails(world, anchors, keys):
    v = run(world, anchors, world.certificate(key=keys.get_or_create("someone-else")))
    assert check(v, "accredited_issuer").status.value == "fail"


def test_certificate_naming_another_issuer_fails(world, anchors):
    v = run(world, anchors, world.certificate(issuer_id="lab-other"))
    assert check(v, "accredited_issuer").status.value == "fail"


def test_pinned_registry_owner(world, anchors):
    from app.core.trust import TrustAnchor, TrustAnchors
    a = anchors.for_domain("labs")
    pinned = TrustAnchors([TrustAnchor(a.id, a.name, a.domain, a.keyId, a.publicKeyJwk, "0x" + "11" * 20)])
    cred, auth, qual = world.histories(world.certificate())
    cred.owner = auth.owner = "0x" + "22" * 20
    v = verify(VerificationBundle(cred, auth, qual), world.domain, pinned, now=NOW)
    assert check(v, "accredited_issuer").status.value == "fail"
    cred.owner = auth.owner = "0x" + "11" * 20
    assert verify(VerificationBundle(cred, auth, qual), world.domain, pinned, now=NOW).verdict == "valid"


# --- 4: dates and registration ------------------------------------------------------------------------

def test_registered_too_long_after_test_date_fails(world, anchors):
    v = run(world, anchors, world.certificate(test_date=date(2026, 10, 1), registered_at=dt(2026, 11, 15)))
    assert check(v, "valid_on_date").status.value == "fail"
    assert "limit 30 days" in check(v, "valid_on_date").message


def test_registered_before_test_date_fails(world, anchors):
    v = run(world, anchors, world.certificate(test_date=date(2026, 11, 20), registered_at=dt(2026, 11, 10)))
    assert check(v, "valid_on_date").status.value == "fail"


def test_test_before_accreditation_fails(world, anchors):
    v = run(world, anchors, world.certificate(test_date=date(2024, 12, 1), registered_at=dt(2024, 12, 2)))
    assert check(v, "in_scope").status.value == "fail"
    assert check(v, "valid_on_date").status.value == "fail"


def test_test_during_suspension_fails(world, anchors):
    world.auth_event(AE.SUSPENSION, dt(2026, 6, 1, 0))
    world.auth_event(AE.REINSTATEMENT, dt(2026, 7, 1, 0))
    v = run(world, anchors, world.certificate(test_date=date(2026, 6, 15), registered_at=dt(2026, 6, 16)))
    assert check(v, "valid_on_date").status.value == "fail"
    assert "suspended" in check(v, "valid_on_date").message
    # ...and after reinstatement it is fine again
    v2 = run(world, anchors, world.certificate(test_date=date(2026, 7, 10), registered_at=dt(2026, 7, 11)))
    assert v2.verdict == "valid_with_notice" or v2.verdict == "valid"
    assert check(v2, "valid_on_date").status.value == "pass"


def test_registered_after_scope_reduction_fails(world, anchors):
    world.auth_event(AE.SCOPE_REDUCTION, dt(2026, 11, 25, 0), items=["EN 933-1"])
    v = run(world, anchors, world.certificate(standard="EN 933-1", test_date=date(2026, 11, 20),
                                              registered_at=dt(2026, 11, 27)))
    assert check(v, "in_scope").status.value == "pass"
    assert check(v, "valid_on_date").message.startswith("Certificate registered after the scope reduction on 25 Nov 2026")


# --- 5: later changes ------------------------------------------------------------------------------------

def test_revoked_certificate_fails(world, anchors):
    cert = world.certificate()
    revoked = lifecycle.revoke_credential(cert[0].data, reason="sample mix-up", effective_from=dt(2026, 12, 2))
    cert.append(tv(CERT_ID, 2, sign_payload(revoked, world.lab), dt(2026, 12, 2)))
    v = run(world, anchors, cert)
    assert check(v, "not_withdrawn").status.value == "fail"
    assert v.headline == "Certificate revoked on 2 Dec 2026: sample mix-up"


def test_later_scope_reduction_is_a_notice(world, anchors):
    cert = world.certificate(test_date=date(2026, 11, 20), registered_at=dt(2026, 11, 21))
    world.auth_event(AE.SCOPE_REDUCTION, dt(2026, 12, 5, 0), items=["EN 12390-3:2019"])
    v = run(world, anchors, cert)
    assert v.verdict == "valid_with_notice"
    assert "EN 12390-3 removed from the scope on 5 Dec 2026." in check(v, "not_withdrawn").details


# --- 6: qualified signer -----------------------------------------------------------------------------------

def test_technician_not_authorised_for_method(world, anchors):
    # EN 1097-6 is in the lab's scope but not in the technician's.
    v = run(world, anchors, world.certificate(standard="EN 1097-6"))
    assert check(v, "in_scope").status.value == "pass"
    assert check(v, "qualified_signer").status.value == "fail"


def test_technician_revoked_before_test(world, anchors):
    world.qual_event("revocation", dt(2026, 11, 1, 0))
    v = run(world, anchors, world.certificate())
    assert check(v, "qualified_signer").status.value == "fail"


def test_technician_revoked_after_test_is_a_notice(world, anchors):
    cert = world.certificate(test_date=date(2026, 11, 20), registered_at=dt(2026, 11, 21))
    world.qual_event("revocation", dt(2026, 12, 1, 0))
    v = run(world, anchors, cert)
    assert check(v, "qualified_signer").status.value == "pass"
    assert v.verdict == "valid_with_notice"


def test_qualification_signed_by_another_party_fails(world, anchors, keys):
    world.qual_versions = [tv(world.qual_versions[0].tar_id, 1,
                              sign_payload(world.qual_versions[0].data, keys.get_or_create("x")), dt(2025, 2, 1))]
    v = run(world, anchors, world.certificate())
    assert check(v, "qualified_signer").status.value == "fail"


# --- second domain: same engine, same checks ------------------------------------------------------------------

def _diploma_world(academia, keys, valid_to: date):
    kaa, uni = keys.get_or_create("kaa"), keys.get_or_create("ubt")
    acc = lifecycle.new_authorisation(
        academia, profile_id="urn:profile:pa", authority={"id": "kaa", "name": "KAA"},
        subject={"id": "ubt", "name": "UBT", "publicKeyJwk": uni.public_jwk, "keyId": uni.key_id},
        scope=["UBT-CSE-BSC"], valid_from=date(2023, 10, 1), valid_to=valid_to,
        basis="KAA programme accreditation", reference="KAA-2023-117")
    auth = TarHistory(AUTH_ID, [tv(AUTH_ID, 1, sign_payload(acc, kaa), dt(2023, 10, 1))])
    return uni, auth


def _diploma(academia, uni, award: date, registered: datetime, programme="ubt cse bsc"):
    fields, _ = academia.build_credential_fields(
        academia.credential_input(diplomaNumber="UBT-D-2026-001", programmeId=programme,
                                  programmeName="Computer Science and Engineering", degree="Bachelor of Science",
                                  awardDate=award, graduateName="A. Krasniqi"), salt="s")
    payload = lifecycle.new_credential(academia, profile_id="urn:profile:d", issuer={"id": "ubt", "name": "UBT"},
                                       authorisation_tar_id=AUTH_ID, fields=fields, effective_from=registered)
    assert payload["graduateHash"] == salted_hash("A. Krasniqi", "s")
    assert "A. Krasniqi" not in str(payload)    # no plaintext names on-chain
    return TarHistory(CERT_ID, [tv(CERT_ID, 1, sign_payload(payload, uni), registered)])


def test_diploma_passes_with_signer_not_applicable(academia, keys, anchors):
    uni, auth = _diploma_world(academia, keys, valid_to=date(2028, 9, 30))
    cred = _diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28))
    v = verify(VerificationBundle(cred, auth), academia, anchors, now=NOW)
    assert v.verdict == "valid", v.to_dict()
    assert status(v)["qualified_signer"] == "na"


def test_diploma_after_programme_accreditation_lapsed_fails(academia, keys, anchors):
    uni, auth = _diploma_world(academia, keys, valid_to=date(2025, 9, 30))
    cred = _diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28))
    v = verify(VerificationBundle(cred, auth), academia, anchors, now=NOW)
    assert v.verdict == "invalid"
    assert check(v, "valid_on_date").message.startswith("Accreditation not valid on the award date")
    # it had expired before the award date, so that is not a "changed since" notice
    assert check(v, "not_withdrawn").status.value == "pass"


def test_expiry_after_the_credential_date_is_a_notice(academia, keys, anchors):
    uni, auth = _diploma_world(academia, keys, valid_to=date(2026, 12, 1))
    cred = _diploma(academia, uni, date(2026, 11, 20), dt(2026, 11, 28))
    v = verify(VerificationBundle(cred, auth), academia, anchors, now=NOW)
    assert v.verdict == "valid_with_notice"
    assert check(v, "not_withdrawn").message == "Changed since the award date: Accreditation expired on 1 Dec 2026."


def test_missing_version_is_invalid(world, anchors):
    v = run(world, anchors, world.certificate(), claims_version=7)
    assert v.verdict == "invalid"


def test_malformed_payload_never_passes(world, anchors):
    cert = world.certificate()
    del cert[0].data["testDate"]
    cert[0].onchain_checksum = checksum(cert[0].data)
    v = run(world, anchors, cert)
    assert v.verdict == "invalid"


def test_window_boundary(world, anchors):
    day = date(2026, 11, 1)
    ok = run(world, anchors, world.certificate(test_date=day, registered_at=datetime(2026, 12, 1, 23, tzinfo=timezone.utc)))
    late = run(world, anchors, world.certificate(test_date=day, registered_at=datetime(2026, 12, 2, 0, 1, tzinfo=timezone.utc)))
    assert check(ok, "valid_on_date").status.value == "pass"
    assert check(late, "valid_on_date").status.value == "fail"
    assert timedelta(days=30)  # rule: end of test day + 30 days

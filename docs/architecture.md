# Architecture

```
browser ──► app (FastAPI, :8000) ──► Compellio Registry (:6060, local only) ──► TAR contracts (EVM chain, :8545)
   │                                                                                  ▲
   └──────────── verify page re-reads getChecksum() and Updated events ───────────────┘
```

## Generic chain: Authority → ScopedIssuer → Credential

| Generic role | Labs | Academia | Employment |
|---|---|---|---|
| Authority (trust anchor) | DAK | KAA | ScopeCheck, for employers that register themselves (a business registry could join later) |
| Authority type | accreditation body | quality-assurance agency | public register check |
| Authorisation TAR | `Accreditation` (scope: EN/ISO standards) | `ProgrammeAccreditation` (scope: programme ids) | `BusinessRegistration` (scope: NACE activity codes) |
| Qualification TAR | `TechnicianQualification` | none | none |
| Credential TAR | `TestCertificate` | `Diploma` | `WorkExperienceCertificate` |
| Credential speaks for | the test date | the award date | the employment period (start to end), issued on the issue date |

A domain (`backend/app/domains/<name>/domain.py`) supplies the profile type
names, the type of authority it trusts, the scope rule, how to read the scope
item, the date and (for employment) the period from a credential, the words its
verdicts use ("accredited" / "registered") and its registration window. The
lifecycle, the six checks, the collector and the API are shared.

## Authority types

`core/authority.py` lists the types and what each confirms and does not confirm.
Each trust anchor in `trust-anchors.json` carries its `kind`; check 2 fails if
the pinned anchor's type is not the one the domain needs. The verify page shows
the type's "confirms / does not confirm" texts with every result.

## Payloads

Every payload is a JSON object registered in RFC 8785 canonical form. Fields
shared by all domains:

* authorisation: `@context` (profile TAR), `type`, `domain`, `authority{id,name}`,
  `subject{id,name,publicKeyJwk,keyId}`, `basis`, `reference`, `scope[]`,
  `validFrom`, `validTo`, `status` (active/suspended/withdrawn), `event`
  (initial_grant, scope_extension, scope_reduction, suspension, reinstatement,
  renewal, withdrawal), `effectiveFrom`, `note`, `proof`
* qualification: `issuer`, `authorisation`, `qualificationId`, `holderHash`, `scope[]`, `status`, `event`, `effectiveFrom`, `proof`
* credential: `issuer`, `authorisation`, `signer` (labs), domain fields, `status` (issued/revoked), `event`, `effectiveFrom`, `proof`

Personal data never goes on-chain: technician, graduate and employee names are replaced by
`sha256(salt:name)`; the salt and the name stay in the app's local store.

## Signatures and trust anchors

All TAR contracts are deployed by the Registry's single wallet, so the chain
cannot tell who asked for a record. Each actor therefore signs what it issues:
`proof = {type: "JcsEcdsaP256", keyId, signature}` over JCS(payload without
`proof`), ECDSA P-256, raw r‖s, base64url (what WebCrypto verifies). `keyId` is
the RFC 7638 JWK thumbprint.

* The authority's public key is the **trust anchor**, pinned per domain in
  `trust-anchors.json` (served at `/verify/trust-anchors.json`).
* The authorisation carries the issuer's public key; the issuer signs its
  credentials and qualifications with it.
* Optionally `REGISTRY_OWNER_ADDRESS` pins the wallet that must own the contracts.

## Versions and time

* `effectiveFrom` (in the payload) says when a change takes effect.
* `registeredAt` (block time of the contract's `Updated` event) says when it was anchored.
* The version in effect at time X is the one with the latest `effectiveFrom ≤ X`
  (ties: higher version). A credential date is judged by the state at the end
  of that day (UTC), so a suspension during the test day counts against it.
* Anti-backdating: the credential's own registration time must be no earlier
  than the start of its date, no later than its end + the window (labs 30 days,
  academia 120, employment 30), and the issuer must still have been active and
  in scope at that registration time.
* Periods (employment): every authorisation version in effect from the start
  day to the end day must be active, include the activity and cover the days
  with validFrom..validTo; the period must end on or before the issue date. An
  empty end date means "still employed" and runs to the issue date.
* Recorded at the time (employment's sixth check, in place of the signer
  check): for the start date, and the end date if set, find the first version
  of the credential that states that value; its `registeredAt` must be within
  the window (30 days) of the end of that day. If not, the verdict is valid with
  a notice, "recorded afterwards", which says whether the period began before
  the employer's first registration version was anchored (work from before the
  employer joined ScopeCheck). `POST /api/issuer/credentials/{tar}/end` adds the
  end date to an open record as a new version (event `ended`, issue date today).

## Future: pension contributions as a second witness

A registered employer can still overstate a period it records afterwards. The
independent evidence is the monthly pension contribution the employer pays for
each employee (in Kosovo, to the pension savings trust). Sketch:

* A fourth authority type, "social insurance fund", confirms that contributions
  were paid for a person by an employer in given months; it does not confirm
  the job title or duties.
* The fund issues the worker a signed contribution statement. Only its hash and
  the paying employer's id per month go on-chain (or nothing at all: the worker
  presents the signed statement, verified against the fund's pinned key), never
  the person's payment history.
* A seventh check, "Contributions paid", compares the employment period with the
  months covered: full coverage passes, gaps are listed as a notice or failure.
  The period then rests on two independent parties, not on the employer alone.
* This needs the fund to sign statements (or expose an API); it cannot be
  simulated honestly without it.

API version n is on-chain version n − 1 (`getChecksum(n - 1)`).

## Scope rules

* Labs (`domains/labs/scope.py`): NFKC, dashes unified, upper-case; national
  adoption prefixes (SK, BS, PN-, DS/ …) removed; EN/ISO/IEC/ASTM designators
  kept (EN ISO ≠ ISO); spacing around `- / : +` removed; amendments and
  corrigenda ignored; if the scope entry names an edition year, the certificate
  must cite the same year or none.
* Academia (`domains/academia/scope.py`): accents removed, upper-case, every
  run of non-alphanumerics becomes one `-`.
* Employment (`domains/employment/scope.py`): NACE Rev. 2 codes; an optional
  section letter is dropped, `41.20` = `4120` = `F 41.20`, text after the code is
  ignored. Hierarchical: a registered division (`41`) or group (`41.2`) covers
  its classes (`41.20`); a narrower registration does not cover a broader code.

## Why the backend does not check policy when issuing

The issuer API registers what an issuer submits, even for a suspended lab.
Verification decides validity, from the chain. That is what lets the demo show
a backdated certificate failing, and it means a compromised issuer portal
cannot make an invalid certificate pass.

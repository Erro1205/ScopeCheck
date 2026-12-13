# ScopeCheck

**Not just a real certificate: a certificate from someone allowed to issue it.**

ScopeCheck proves in one scan that a credential is authentic **and** that its
issuer was accredited for that exact scope on that exact date. An
accreditation body registers each lab's accreditation, with its scope, as a TAR
(Tokenised Asset Record) on the Compellio Registry; the lab registers each test
certificate as a TAR that points to its accreditation. The same engine runs two
more domains: KAA → accredited study programme → diploma, and an employer found in
the business register → work-experience certificate.

BlockJump Open Innovation Challenge 1: Certifications.

## Run it (one command)

You need Git and Docker Desktop (running). On Windows, use Git Bash or PowerShell. The first start
downloads and builds everything, so give it a few minutes.

```bash
git clone https://github.com/Erro1205/ScopeCheck.git
cd ScopeCheck
docker compose up -d --build                         # Registry + local chain + app
docker compose exec app python scripts/seed_demo.py  # optional: demo data for all three domains
docker compose exec app python scripts/demo_scenarios.py
```

or, with `make`: `make up`, `make seed`, `make demo`.

| What | Where |
|---|---|
| App, API docs | http://localhost:8000/docs |
| Issuer portal | http://localhost:8000/portal |
| Public verify page | http://localhost:8000/verify/?tar=&lt;TAR id&gt; |
| Registry Swagger (debug only) | http://localhost:6060/swagger |
| Local chain (JSON-RPC) | http://localhost:8545 |
| Block explorer (optional) | `docker compose --profile explorer up -d`, then http://localhost:5100 |

Everything is bound to `127.0.0.1`. The Registry has no authentication, so only
the app calls it. To start from a clean chain: `docker compose down -v` (chain,
registry and app data must be wiped together).

Ports 8000, 6060 and 8545 must be free. If 8000 is taken, put `APP_PORT=8010` and
`PUBLIC_BASE_URL=http://localhost:8010` in a file named `.env` next to `docker-compose.yml` before the
first start, and open http://localhost:8010 instead.

## Try it in five minutes

1. **See a valid result.** The seed command prints verify links. Open the `labs` one: all six checks pass.
   (After `demo_scenarios.py` it carries a notice, because that script suspends the lab.)
2. **Register a business.** Open http://localhost:8000/portal/join, type `demo` and pick Dardania Web
   Studio. Click "Send a code to the business", type the code shown on the page, then "Register my business".
3. **Issue a certificate.** On the page that opens, click "Issue work-experience certificate" and fill it
   in, with business activity `62.01` and today as the start date. Sign it, then open its verify page: valid.
4. **Make one fail.** Issue another with activity `41.20`: it can be signed, but the verify page says
   "Not valid", because the business is not registered for construction.
5. **Change a PDF.** Download a certificate's PDF, edit a value and drop it on http://localhost:8000/verify/:
   the change is caught.

All companies, authorities and people in the demo are made up or simulated. There is no login: run it on
your own computer only.

## The six checks

| Check | Passes when |
|---|---|
| **Authentic** | SHA-256(JCS(payload)) equals `getChecksum(version)` on the TAR contract, for the credential and every record it relies on. |
| **Accredited issuer** | The trust anchor is pinned as the type of authority the domain needs (see below). Every version of the accreditation is signed with its key (DAK, KAA, ScopeCheck), names the credential's issuer, and the credential is signed with the key that accreditation gives the issuer. A self-registered "accreditation" fails. |
| **In scope** | The credential's standard (programme, business activity) is in the accreditation version in effect on the test date, after normalisation. For work experience: in every version in effect during the whole employment period. |
| **Valid on date** | That version was active and within validFrom..validTo, **and** the credential was registered on-chain no earlier than the test date, within 30 days of it, and before any suspension or scope reduction took effect. This blocks backdating. For work experience the employer must also have been registered and active on every day of the employment period, which must end by the issue date. |
| **Not withdrawn** | The credential was not revoked. A later suspension or scope reduction of the lab is shown as a notice: the certificate stays historically valid. |
| **Qualified signer** | The technician's pseudonymous qualification (issued and signed by the lab) was active and covered the method on the test date. Not used for diplomas. |
| **Recorded at the time** | Work experience only, in place of "Qualified signer": the start date (and the end date, once added) was anchored on-chain within 30 days of that day. Otherwise the result is valid with a notice, "recorded afterwards". |

Each domain chooses its six checks and words them its own way: for work experience they read
"Registered employer", "Registered activity", "Active for the period" and "Recorded at the time".

## Authority types

Each domain trusts one type of authority, and each trust anchor is pinned with its type
(`backend/app/core/authority.py`). The verify page shows what that type confirms next to every
result, so a business registration is never read as an accreditation.

| Type | Example | Confirms | Does not confirm |
|---|---|---|---|
| Accreditation body | DAK | The lab is competent for the listed test methods (ISO/IEC 17025) | That a particular test result is correct |
| Quality-assurance agency | KAA | The institution may award degrees in the listed programmes | How well an individual graduate performed |
| Business registry (not used for now) | none | The employer existed, was active and was registered for the listed business activities | That the person actually worked there |
| Public register check | ScopeCheck | The business register's public data listed the employer as open with that main activity when it registered here, and the request came from the business | Approval by the registry, which took no part; nor that the person actually worked there |

A trust anchor pinned with the wrong type (say, a business registry as the anchor for labs)
fails "Accredited issuer". A future domain such as nursing licences would add a "licensing body".

## Work experience

Workers who move abroad, or whose employer closes, often cannot prove their experience, and
employer letters are easy to forge. Here an employer registers itself with the main NACE business
activity the business register lists for it, such as `62.01`; the employer issues a
work-experience certificate (job title, activity, start and end date, working time) as a TAR. The
verify page then shows whether the employer was registered, active and registered for that activity
on every day of the employment period. A certificate issued before a company closes stays valid,
with a notice; a closed company cannot register new, backdated ones. The worker's name stays
off-chain (salted hash).

**Recorded at the time.** An employer that records a job when it starts (leaving the end date
empty) and adds the end date when it ends ("Record the end" in the portal) anchors each date within
days of it, so neither can be stretched later. A certificate made afterwards, for example for work
from before the employer joined ScopeCheck, stays valid but says so: "Recorded afterwards: the
employment period began before the employer joined ScopeCheck (…), so its dates rest on the
employer's word." Moving a recorded start date earlier in a later version is caught the same way.

What it does not prove: that the person really worked there, or for as long as stated when the
dates were recorded afterwards. The employer alone vouches for that. Checking the period against
monthly pension contributions would close that gap (see `docs/architecture.md`), but needs the
pension fund to take part.

### A business registers itself (no registry needed)

The business registry (ARBK) does not take part, so an employer registers itself at `/portal/join`: it
finds its business by name or number, confirms with a one-time code that the business is its own, and can then issue.
There are no accounts or passwords. ScopeCheck signs the registration with its own key, pinned as a
separate type of authority, so verifiers read "listed in the business register, as checked by
ScopeCheck" and never "registered with ARBK". The activity and dates come from the register's data
and cannot be added to by hand. The file gives only the month of registration, so cover starts on
the first of the next month.

Being listed shows that a business exists, not who owns it, and ARBK's public data has no contact
details to send a code to. Real businesses can therefore be found but not registered yet; only the
made-up `DEMO-…` ones can finish, and their code is shown on the page instead of being sent. The code
works once, for 10 minutes, with 5 tries. The rules are in `services/signup.py`.

If a business registry joins later, set `TRUST_ANCHOR_EMPLOYMENT` to its id (e.g. `arbk`): it can then
register employers itself, with several activities, and its records are trusted next to ScopeCheck's.

### Automatic employer check against the business register (advisory)

While a work-experience certificate is filled in, and whenever one is opened in the portal, ScopeCheck
compares the job with the business register: was the business registered before the job, still open
until it ended, and is the activity its main one? A contradiction is a warning before signing, not a
block. It signs nothing, and is separate from the six checks and the public verify page.

Employers numbered `DEMO-…` are checked against made-up companies (`services/register.py`), so a demo
needs no real data. 8 or 9 digit numbers are checked against ARBK's Open Data file, if imported. The file has the registration month (no day), the closing date and the
main activity; it does not show past suspensions or other activities, so those are "can't confirm".

```bash
python scripts/import_arbk.py <Bizneset.json> --date 2026-12-13      # writes out/arbk.sqlite
docker compose cp out/arbk.sqlite app:/data/arbk.sqlite
```

Neither ARBK's file nor the database is in this repository. ARBK's website restricts copying and
reuse of its data: get its permission before using this beyond a local test.

## Demo scenarios (`scripts/demo_scenarios.py`)

1. Valid certificate → green (on a re-run it carries a notice, because the earlier run suspended the lab after its test date).
2. Standard outside the lab's scope → red, "Lab not accredited for EN 14342 on test date".
3. One character of the result changed → red, checksum mismatch.
4. DAK suspends the lab → the earlier certificate stays valid, with a notice.
5. The suspended lab registers a certificate with an earlier test date → red, "Certificate registered after lab suspension on …".
6. Someone registers their own "DAK" accreditation → red, not signed by the trust anchor.
7. Diploma under an accredited programme → green; diploma after the programme accreditation lapsed → red.

## The frontend (React)

`frontend/` is a React app (Vite, React Router, Tailwind CSS, Motion for animations). The Docker
build compiles it and FastAPI serves it, so `docker compose up -d --build` is still the only command.

| Page | What it is for |
|---|---|
| `/portal` | Dashboard with a get-started guide, then authorities (with their type), issuers and credentials |
| `/portal/join` | A business registers itself: find it in the register, confirm with a code |
| `/portal/authorities/<id>` | What the authority has granted; grant accreditations (DAK, KAA, or an untrusted body for testing) |
| `/portal/authorisations/<tar>` | Version timeline; extend, reduce, suspend, reinstate, renew, withdraw |
| `/portal/issuers/<id>` | Qualify technicians, issue certificates, diplomas or work-experience certificates, list what was issued |
| `/portal/credentials/<tar>` | Details, QR code, professional PDF, revoke |
| `/verify?tar=…` | Public verify page (what the QR code opens) |

**Verify page.** The server only hands over the records; the browser does the judging:

1. `GET /api/public/bundle/<tar>` returns the credential and every version of the accreditation and
   technician qualification it points to. The page checks the links are the ones the credential names.
2. `frontend/src/lib/chain.js` reads each TAR contract straight from the chain RPC (`getChecksum`,
   `totalVersions`, `owner`, the `Updated` events and their block times). It flags versions the server
   left out. If the chain is unreachable from the device, the page says it used the server's values.
3. `frontend/src/lib/engine.js` recomputes SHA-256(JCS) of every version (`jcs.js`), verifies the
   ECDSA P-256 signatures with WebCrypto against the pinned `trust-anchors.json`, and runs the six
   checks. `tests/test_engine_parity.py` runs it and `core/checks.py` on the same scenarios and
   requires identical verdicts and messages.
4. The server's own verdict is fetched only to show "the server reached the same verdict".

**Upload a PDF.** On the verify page you can drop the certificate or diploma PDF instead of
pasting a link. `frontend/src/lib/pdfread.js` reads it on the device (nothing is uploaded): it finds
the record from the verify link in the PDF metadata (or the printed TAR id), runs the six checks, and
requires every value of the on-chain record to be printed on the PDF, every time the genuine layout
prints it (a job title in the sentence and in the table), so an edit in one spot is caught. An edited
value fails "Authentic" and is shown in red. Text hidden under a drawn box cannot be detected this way:
the on-chain values shown on the page are what counts. A scanned or photographed PDF has no readable link: scan its QR code.

**PDFs.** A laboratory gets an A4 test certificate in the style of an ISO/IEC 17025 test report
(numbered sections, authorised signatory, verification panel); a university gets an A4 landscape
diploma; an employer gets an A4 certificate of employment whose footer states what the business
registration does and does not prove. All carry the QR code, TAR id and checksum, and show a REVOKED
watermark once revoked.

**UI development** with hot reload (the stack must be running for the API):

```
cd frontend
npm install
npm run dev        # http://localhost:5173, API calls go to :8000
```

## How it uses the Compellio Registry

* `POST /api/v1/TAR` to issue (one contract per record), `PUT /api/v1/TAR/{id}` for each lifecycle step (a new version), `GET /api/v1/TAR/version/{id}:{n}` for history.
* The Registry hashes the request body as sent, so the app always sends the RFC 8785 canonical form; the on-chain checksum is then SHA-256(JCS(payload)), which anyone can recompute.
* Registrations go through a single-worker queue: the Registry does not support parallel registrations.
* Custom TAR Profiles (`backend/app/domains/*/profiles`): a root profile, then Accreditation, TechnicianQualification, TestCertificate, ProgrammeAccreditation and Diploma, registered as TARs; every record points to its profile in `@context`.
* Registration time is the block time of the contract's `Updated(version, checksum)` event, read straight from the chain.

## Live network (optional)

Copy `.env.example` to `.env`, set `DCAP_PRIVATE_KEY` (a **new** wallet with
faucet funds only), `DCAP_BLOCKCHAIN_URL`, `CHAIN_RPC_URL`,
`CHAIN_RPC_PUBLIC_URL` and `CHAIN_ID` (Etherlink Shadownet: `127823`), then
`docker compose up -d`. Never commit the key.

## Repository

```
backend/app/
  registry/   the only code that talks to Compellio (client, queue, chain reader)
  core/       generic engine: models, JCS, signing, trust anchors, authority types, lifecycle, versions, the six checks
  domains/    labs, academia, employment: TAR Profiles, scope rule, authority type, wording, one date or a period
  services/   issuance, collector (fetches a verification bundle), PDF, QR
  api/        issuer and public JSON APIs
  api/portal.py  read models for the React portal (one call per screen)
frontend/src/
  lib/        jcs.js, chain.js (RPC reads), engine.js (the six checks), verification.js, api.js
  components/ UI kit, portal layout, forms (grant, lifecycle, qualify, issue, revoke)
  pages/      VerifyPage and the portal pages
scripts/      seed_demo.py, demo_scenarios.py
tests/        canonical JSON (Python = JS), the six checks (Python = JS engine), work experience, PDF layouts, point-in-time versions, scope normaliser, registry client
docs/         architecture
```

Tests: `make test` (in Docker) or `make test-local`.

## Limits of this proof of concept

* Demo keys: the app holds the DAK, KAA, ScopeCheck and issuer signing keys under `DATA_DIR/keys` and publishes the authorities' public keys in `trust-anchors.json`. In production each party keeps its own key and each authority publishes its trust anchor itself.
* No authentication on the issuer API: it runs locally, next to the Registry.
* ScopeCheck is a verification and anti-forgery aid. It does not make anyone compliant and does not replace decisions by DAK, KAA or the business registry. A work-experience certificate shows what a registered employer signed, not that the work happened.

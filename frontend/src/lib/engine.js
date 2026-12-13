// The six checks, run in the browser. A line-by-line port of backend/app/core/checks.py:
// same rules, same messages. tests/test_engine_parity.py runs both on the same
// records and fails if any verdict, status or message differs.
//
// Input histories: { tarId, owner, versions: [{ version, data, onchainChecksum, registeredAt, blockNumber }] }
// where onchainChecksum and registeredAt are what the browser read from the chain itself.

import { canonicalize, sha256Hex } from "./jcs.js";

// --- time ---------------------------------------------------------------------------------
const DAY = 86400000;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function parseDateTime(value) {
  if (typeof value === "number") return value;
  const text = String(value).trim();
  if (text.length === 10) return parseDate(text);
  const hasZone = /(?:Z|[+-]\d\d:?\d\d)$/i.test(text);
  const ms = Date.parse(hasZone ? text : text + "Z");
  if (Number.isNaN(ms)) throw new Error(`bad date-time ${text}`);
  return ms;
}

export function parseDate(value) {
  if (typeof value === "number") return Math.floor(value / DAY) * DAY;
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(value).trim());
  if (!m) throw new Error(`bad date ${value}`);
  return Date.UTC(+m[1], +m[2] - 1, +m[3]);
}

const startOfDay = (day) => day;
const endOfDay = (day) => day + DAY - 1;

export function humanDate(ms) {
  const d = new Date(ms);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
}

// --- scope rules (backend/app/domains/*/scope.py) --------------------------------------------
const BODY = "(?:EN|ISO|IEC|ASTM)(?!\\p{L})";
const NATIONAL_PREFIX = new RegExp(`^(?:(?!${BODY})\\p{L}(?:\\p{L}|\\.)*[\\s/\\-]+)+(?=${BODY})`, "u");

export function parseStandard(text) {
  let s = (text || "").normalize("NFKC").replace(/[‐-―−﹣－]/g, "-").toUpperCase().trim();
  s = s.replace(/\s+/g, " ");
  s = s.replace(NATIONAL_PREFIX, "");
  s = s.replace(/\b(EN|ISO|IEC|ASTM)(?=\d)/g, "$1 ");
  s = s.replace(/\s*([-/:+])\s*/g, "$1");
  s = s.replace(/(?:\+A\d+|\/AC|\+AC)(?::\d{4})?/g, "");
  let year = null;
  const m = /(?::|\s\()(\d{4})\)?$/.exec(s);
  if (m) {
    year = m[1];
    s = s.slice(0, m.index);
  }
  s = s.replace(/^[ .,;-]+|[ .,;-]+$/g, "");
  return { base: s, year };
}

const RULES = {
  "en-standard": {
    normalise(item) {
      const r = parseStandard(item);
      return r.year ? `${r.base}:${r.year}` : r.base;
    },
    matches(entry, item) {
      const e = parseStandard(entry), i = parseStandard(item);
      return e.base === i.base && (e.year === null || i.year === null || e.year === i.year);
    },
  },
  // backend/app/domains/employment/scope.py: NACE codes, hierarchical ("41" covers "41.20").
  nace: {
    clean: (text) => (text || "").normalize("NFKC").toUpperCase().trim(),
    digits(text) {
      const m = /^(?:[A-U]\s*)?([0-9]{2})(?:\.?([0-9]{1,2}))?(?![0-9.])/.exec(this.clean(text));
      return m ? m[1] + (m[2] || "") : null;
    },
    normalise(item) {
      const d = this.digits(item);
      if (d === null) return this.clean(item);
      return d.slice(0, 2) + (d.length > 2 ? `.${d.slice(2)}` : "");
    },
    matches(entry, item) {
      const e = this.digits(entry), i = this.digits(item);
      if (e === null || i === null) return this.normalise(entry) === this.normalise(item);
      return i.startsWith(e);
    },
  },
  identifier: {
    normalise(item) {
      return (item || "").normalize("NFKD").replace(/\p{M}/gu, "").toUpperCase()
        .replace(/[^A-Z0-9]+/g, "-").replace(/^-+|-+$/g, "");
    },
    matches(entry, item) {
      return this.normalise(entry) === this.normalise(item);
    },
  },
};

export function domainRules(domain) {
  const rule = RULES[domain.scopeRule];
  if (!rule) throw new Error(`unknown scope rule ${domain.scopeRule}`);
  return {
    ...domain,
    requiresSigner: Boolean(domain.qualificationType),
    normalise: (i) => rule.normalise(i),
    inScope: (scope, item) => (scope || []).some((e) => rule.matches(e, item)),
    scopeItem: (cred) => {
      if (!(domain.scopeField in cred)) throw new Error(`'${domain.scopeField}'`);
      return cred[domain.scopeField];
    },
    dateOf: (cred) => {
      if (!(domain.dateField in cred)) throw new Error(`'${domain.dateField}'`);
      return parseDate(cred[domain.dateField]);
    },
    // [start, end] for period credentials (employment); the end defaults to the credential date.
    periodOf(cred) {
      if (!domain.periodFields) return null;
      const [s, e] = domain.periodFields;
      if (!(s in cred)) throw new Error(`'${s}'`);
      return [parseDate(cred[s]), cred[e] ? parseDate(cred[e]) : this.dateOf(cred)];
    },
    checkLabel: (id) => (domain.checkLabels && domain.checkLabels[id]) || LABELS[id],
    checkIds: domain.checkIds || DEFAULT_CHECKS,
  };
}

// --- signatures (backend/app/core/signing.py) ---------------------------------------------------
function b64uDecode(text) {
  const b64 = text.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (text.length % 4)) % 4);
  return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
}

function b64u(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export async function jwkThumbprint(jwk) {
  const text = canonicalize({ crv: jwk.crv, kty: jwk.kty, x: jwk.x, y: jwk.y });
  return b64u(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
}

const sigCache = new Map();

export async function verifyPayload(payload, jwk) {
  const proof = payload && payload.proof;
  if (!proof || typeof proof !== "object" || proof.type !== "JcsEcdsaP256") return false;
  try {
    const body = { ...payload };
    delete body.proof;
    const message = canonicalize(body);
    const cacheKey = `${jwk.x}|${jwk.y}|${proof.signature}|${message}`;
    if (sigCache.has(cacheKey)) return sigCache.get(cacheKey);
    let ok = false;
    if (jwk.kty === "EC" && jwk.crv === "P-256" && proof.keyId === (await jwkThumbprint(jwk))) {
      const raw = b64uDecode(proof.signature);
      if (raw.length === 64) {
        const key = await crypto.subtle.importKey("jwk", { kty: "EC", crv: "P-256", x: jwk.x, y: jwk.y, ext: true },
          { name: "ECDSA", namedCurve: "P-256" }, false, ["verify"]);
        ok = await crypto.subtle.verify({ name: "ECDSA", hash: "SHA-256" }, key, raw, new TextEncoder().encode(message));
      }
    }
    sigCache.set(cacheKey, ok);
    return ok;
  } catch {
    return false;
  }
}

// --- versions (backend/app/core/versions.py) ---------------------------------------------------
const norm = (c) => (c == null ? null : (c.trim().toLowerCase().startsWith("0x") ? c.trim().toLowerCase().slice(2) : c.trim().toLowerCase()));

function effectiveFrom(data) {
  const value = data.effectiveFrom || data.validFrom;
  if (!value) throw new Error("payload has neither effectiveFrom nor validFrom");
  return parseDateTime(value);
}

const byEffect = (a, b) => a.effectiveFrom - b.effectiveFrom || a.version - b.version;

export function effectiveVersion(versions, at) {
  const c = versions.filter((v) => v.effectiveFrom <= at);
  return c.length ? c.sort(byEffect)[c.length - 1] : null;
}

export function changesAfter(versions, after) {
  return versions.filter((v) => v.effectiveFrom > after).sort(byEffect);
}

function startOfState(versions, current, field) {
  const ordered = [...versions].sort(byEffect);
  const idx = ordered.indexOf(current);
  let start = current;
  for (let i = idx - 1; i >= 0; i--) {
    if (JSON.stringify(ordered[i].data[field]) !== JSON.stringify(current.data[field])) break;
    start = ordered[i];
  }
  return start;
}

async function prepareHistory(h) {
  if (!h) return null;
  const versions = [];
  for (const v of h.versions) {
    versions.push({
      ...v,
      registeredAt: v.registeredAt == null ? null : parseDateTime(v.registeredAt),
      computedChecksum: await sha256Hex(canonicalize(v.data)),
      effectiveFrom: null,
    });
  }
  versions.sort((a, b) => a.version - b.version);
  return { tarId: h.tarId, owner: h.owner, versions, latest: versions[versions.length - 1],
           get: (n) => versions.find((v) => v.version === n) || null };
}

function withEffect(h) {
  if (h) for (const v of h.versions) v.effectiveFrom = effectiveFrom(v.data);
}

// --- the checks ----------------------------------------------------------------------------------
export const LABELS = {
  authentic: "Authentic",
  accredited_issuer: "Accredited issuer",
  in_scope: "In scope",
  valid_on_date: "Valid on date",
  not_withdrawn: "Not withdrawn",
  qualified_signer: "Qualified signer",
  recorded_at_time: "Recorded at the time",
};
const DEFAULT_CHECKS = ["authentic", "accredited_issuer", "in_scope", "valid_on_date", "not_withdrawn", "qualified_signer"];
const r = (id, status, message, details = []) => ({ id, label: LABELS[id], status, message, details });
const cap = (s) => s.slice(0, 1).toUpperCase() + s.slice(1);
const get = (o, k) => (o && typeof o === "object" && k in o ? o[k] : undefined);

function claimsVersionOf(b) {
  const cred = b.credential;
  if (b.claimsVersion != null) return cred.get(b.claimsVersion);
  const issued = cred.versions.filter((v) => v.data.status !== "revoked");
  return issued.length ? issued[issued.length - 1] : cred.versions[0];
}

const article = (word) => ("aeiou".includes(word.slice(0, 1).toLowerCase()) ? "an" : "a");

// The authorisation versions in effect at any time from start to end (days); null if none on the start day.
function span(versions, start, end) {
  const first = effectiveVersion(versions, endOfDay(start));
  if (!first) return null;
  return [first, ...changesAfter(versions, endOfDay(start)).filter((v) => v.effectiveFrom <= endOfDay(end))];
}

function whenLeftScope(d, versions, item, until) {
  const ordered = [...versions].sort(byEffect);
  let removedAt = until, wasIn = false;
  for (const v of ordered.slice(0, ordered.indexOf(until) + 1)) {
    const nowIn = d.inScope(v.data.scope || [], item);
    if (wasIn && !nowIn) removedAt = v;
    wasIn = nowIn;
  }
  return removedAt;
}

async function checkAuthentic(b, cv, d) {
  const details = [], failures = [...(b.integrityFailures || [])];
  const n = d.nouns;
  if (b.presented != null) {
    const presentedHash = await sha256Hex(canonicalize(b.presented));
    if (norm(cv.onchainChecksum) !== presentedHash) {
      failures.push(`The ${n.credential} you presented does not match the on-chain record ` +
        `(version ${cv.version}): its content was changed.`);
    } else {
      details.push("The presented document matches the on-chain checksum.");
    }
  }
  if (b.hashHint) {
    if (!cv.computedChecksum.startsWith(norm(b.hashHint) || "")) {
      failures.push("The checksum printed in the QR code does not match this record.");
    }
  }
  const histories = [[cap(n.credential), b.credential], [cap(n.authorisation), b.authorisation],
    [`${cap(n.signer)} qualification`, b.qualification]];
  let count = 0;
  for (const [name, h] of histories) {
    if (!h) continue;
    for (const v of h.versions) {
      count += 1;
      if (v.onchainChecksum == null) failures.push(`${name} v${v.version}: no checksum found on-chain.`);
      else if (norm(v.onchainChecksum) !== v.computedChecksum) failures.push(`${name} v${v.version}: data does not match the on-chain checksum.`);
    }
  }
  if (failures.length) return r("authentic", "fail", failures[0], [...failures.slice(1), ...details]);
  return r("authentic", "pass", `Checksums of ${count} record versions match the chain.`,
    [...details, `On-chain checksum: 0x${cv.computedChecksum}`]);
}

/** The pinned anchor a record names, or else the domain's own authority (the first one pinned). */
export function anchorFor(anchors, domain, authorityId) {
  const pinned = anchors.filter((x) => x.domain === domain.name);
  return pinned.find((x) => x.id === authorityId) || pinned[0];
}

async function checkAccreditedIssuer(b, cv, d, anchors) {
  const claims = cv.data, n = d.nouns, a = n.authorisation;
  const auth = b.authorisation;
  const anchor = anchorFor(anchors, d, auth && get(auth.versions[0].data.authority, "id"));
  const kinds = d.authorityKinds || [d.authorityKind];
  let kind = d.authorityKind;
  if (!anchor) return r("accredited_issuer", "fail", `No trust anchor is configured for ${d.label}.`);
  if (anchor.kind && !kinds.some((k) => k.id === anchor.kind)) {
    const need = kind.label.toLowerCase();
    return r("accredited_issuer", "fail",
      `${anchor.name} is pinned as ${article(anchor.kind)} ${anchor.kind.replace(/-/g, " ")}, but the ` +
      `${d.label.toLowerCase()} domain needs ${article(need)} ${need}.`);
  }
  if (anchor.kind) kind = kinds.find((k) => k.id === anchor.kind);
  if (!auth) return r("accredited_issuer", "fail", `The ${n.credential} does not point to a readable ${a} record.`);

  for (const v of auth.versions) {
    if (v.data.type !== d.authorisationType || v.data.domain !== d.name) {
      return r("accredited_issuer", "fail", `The linked record is not a ${d.authorisationType} (v${v.version}).`);
    }
    if (get(v.data.authority, "id") !== anchor.id || !(await verifyPayload(v.data, anchor.publicKeyJwk))) {
      const claimed = get(v.data.authority, "name") ?? "an unknown party";
      return r("accredited_issuer", "fail", `${cap(a)} not issued by the trusted ${n.authority} ${anchor.name}.`,
        [`Version ${v.version} claims to come from ${claimed} but is not signed with ` +
         `${anchor.name}'s pinned key (${anchor.keyId.slice(0, 12)}…).`]);
    }
  }
  if (anchor.registryOwner) {
    for (const [name, h] of [[a, auth], [n.credential, b.credential]]) {
      if ((h.owner || "").toLowerCase() !== anchor.registryOwner.toLowerCase()) {
        return r("accredited_issuer", "fail", `The ${name} contract is not owned by the pinned registry wallet.`);
      }
    }
  }
  const issuerId = get(claims.issuer, "id");
  const subjects = [...new Set(auth.versions.map((v) => v.data.subject.id))].sort();
  if (subjects.length !== 1 || subjects[0] !== issuerId) {
    return r("accredited_issuer", "fail",
      `The ${n.credential} names issuer '${issuerId}', but the ${a} belongs to '${subjects.join(", ")}'.`);
  }
  const keys = new Map(auth.versions.map((v) => [v.data.subject.keyId, v.data.subject.publicKeyJwk]));
  for (const v of b.credential.versions) {
    const keyId = get(v.data.proof, "keyId");
    if (!keys.has(keyId) || !(await verifyPayload(v.data, keys.get(keyId)))) {
      return r("accredited_issuer", "fail",
        `${cap(n.credential)} v${v.version} is not signed with the key ${anchor.name} registered for ` +
        `${get(claims.issuer, "name") ?? issuerId}.`);
    }
  }
  const latest = auth.latest.data;
  return r("accredited_issuer", "pass",
    `${latest.subject.name} is ${kind.authorisedBy || n.authorisedBy} ${anchor.name} (${latest.reference ?? ""}).`,
    [`${cap(a)} TAR: ${auth.tarId}`, `Authority type: ${kind.label}`, `Trust anchor key: ${anchor.keyId}`,
     `Basis: ${latest.basis ?? ""}`]);
}

function checkInScope(b, cv, d) {
  const item = d.scopeItem(cv.data), day = d.dateOf(cv.data), period = d.periodOf(cv.data), auth = b.authorisation;
  const n = d.nouns, a = n.authorisation, ok = n.authorised;
  if (!auth) return r("in_scope", "fail", `No ${a} to compare the scope with.`);
  if (period) return inScopeForPeriod(auth, item, period, d);
  const ev = effectiveVersion(auth.versions, endOfDay(day));
  if (!ev) {
    return r("in_scope", "fail",
      `${n.issuer} had no ${a} in effect on the ${n.date} (${humanDate(day)}).`);
  }
  const scope = ev.data.scope || [];
  if (d.inScope(scope, item)) {
    return r("in_scope", "pass", `${item} is in the ${ok} scope on ${humanDate(day)}.`,
      [`${cap(a)} version ${ev.version} (${ev.data.event}), effective ${humanDate(ev.effectiveFrom)}; ` +
       `matched as '${d.normalise(item)}'.`]);
  }
  return r("in_scope", "fail", `${n.issuer} not ${ok} for ${item} on ${n.date}.`,
    [`Scope on ${humanDate(day)} (version ${ev.version}): ${scope.join(", ")}`]);
}

function inScopeForPeriod(auth, item, [start, end], d) {
  const n = d.nouns, a = n.authorisation, ok = n.authorised, p = n.period;
  const versions = span(auth.versions, start, end);
  if (!versions) {
    return r("in_scope", "fail", `${n.issuer} had no ${a} in effect at the start of the ${p} (${humanDate(start)}).`);
  }
  for (const v of versions) {
    const scope = v.data.scope || [];
    if (!d.inScope(scope, item)) {
      const since = Math.max(v.effectiveFrom, startOfDay(start));
      return r("in_scope", "fail", `${n.issuer} not ${ok} for ${item} during the whole ${p}.`,
        [`Scope from ${humanDate(since)} (version ${v.version}): ${scope.join(", ")}`]);
    }
  }
  return r("in_scope", "pass", `${item} is in the ${ok} scope from ${humanDate(start)} to ${humanDate(end)}.`,
    [`${versions.length} ${a} version(s) in effect during the ${p}; matched as '${d.normalise(item)}'.`]);
}

function checkValidOnDate(b, cv, d) {
  const claims = cv.data, n = d.nouns, a = n.authorisation, ok = n.authorised;
  const item = d.scopeItem(claims), day = d.dateOf(claims), period = d.periodOf(claims), auth = b.authorisation;
  const noun = cap(n.credential), issuer = n.issuer.toLowerCase();
  if (!auth) return r("valid_on_date", "fail", `No ${a} to check dates against.`);
  if (period) {
    const problem = periodProblem(auth, period, day, d);
    if (problem) return problem;
  }

  const ev = effectiveVersion(auth.versions, endOfDay(day));
  if (!ev) return r("valid_on_date", "fail", `${n.issuer} was not yet ${ok} on the ${n.date} (${humanDate(day)}).`);
  const status = ev.data.status;
  if (status !== "active") {
    const since = startOfState(auth.versions, ev, "status");
    const word = status === "suspended" ? "suspended" : status;
    return r("valid_on_date", "fail",
      `${n.issuer} ${a} was ${word} on the ${n.date} (since ${humanDate(since.effectiveFrom)}).`);
  }
  const validFrom = parseDate(ev.data.validFrom), validTo = parseDate(ev.data.validTo);
  if (!(validFrom <= day && day <= validTo)) {
    return r("valid_on_date", "fail",
      `${cap(a)} not valid on the ${n.date} (${humanDate(day)}): valid ${humanDate(validFrom)} to ${humanDate(validTo)}.`);
  }
  const reg = cv.registeredAt;
  if (reg == null) return r("valid_on_date", "fail", `${noun} registration time not found on-chain.`);
  if (reg < startOfDay(day)) {
    return r("valid_on_date", "fail",
      `${noun} was registered on ${humanDate(reg)}, before its ${n.date} (${humanDate(day)}).`);
  }
  if (reg > endOfDay(day) + d.registrationWindowDays * DAY) {
    const days = Math.round((parseDate(reg) - day) / DAY);
    return r("valid_on_date", "fail",
      `${noun} registered ${days} days after the ${n.date} (limit ${d.registrationWindowDays} days).`);
  }
  const atReg = effectiveVersion(auth.versions, reg);
  if (!atReg || atReg.data.status !== "active") {
    const since = atReg ? startOfState(auth.versions, atReg, "status") : null;
    const what = atReg && atReg.data.status === "suspended" ? "suspension" : "withdrawal";
    const when = since ? ` on ${humanDate(since.effectiveFrom)}` : "";
    return r("valid_on_date", "fail", `${noun} registered after ${issuer} ${what}${when}.`,
      [`Registered on-chain ${new Date(reg).toISOString()}; the ${n.date} it claims is ${humanDate(day)}. ` +
       `A ${n.credential} cannot be backdated past a ${what}.`]);
  }
  if (d.inScope(ev.data.scope || [], item) && !d.inScope(atReg.data.scope || [], item)) {
    const removed = whenLeftScope(d, auth.versions, item, atReg);
    return r("valid_on_date", "fail",
      `${noun} registered after the scope reduction on ${humanDate(removed.effectiveFrom)} that removed ${item}.`);
  }
  const lag = Math.round((parseDate(reg) - day) / DAY);
  const details = [`Valid ${humanDate(validFrom)} to ${humanDate(validTo)}`,
    `Registered on-chain ${new Date(reg).toISOString()} (block ${cv.blockNumber})`,
    `Registration window: ${d.registrationWindowDays} days`];
  if (period) {
    return r("valid_on_date", "pass",
      `${cap(a)} active from ${humanDate(period[0])} to ${humanDate(period[1])} and on the ${n.date}; ` +
      `registered on-chain ${lag} day(s) later.`, details);
  }
  return r("valid_on_date", "pass", `${cap(a)} active on ${humanDate(day)}; registered on-chain ${lag} day(s) later.`, details);
}

// Period credentials: the period ends by the credential date, and the issuer was authorised
// (active, within validFrom..validTo) on every day of it.
function periodProblem(auth, [start, end], day, d) {
  const n = d.nouns, a = n.authorisation, ok = n.authorised, p = n.period;
  if (end < start) {
    return r("valid_on_date", "fail", `The ${p} ends (${humanDate(end)}) before it starts (${humanDate(start)}).`);
  }
  if (end > day) {
    return r("valid_on_date", "fail", `The ${p} ends (${humanDate(end)}) after the ${n.date} (${humanDate(day)}).`);
  }
  const versions = span(auth.versions, start, end);
  if (!versions) {
    return r("valid_on_date", "fail", `${n.issuer} was not yet ${ok} at the start of the ${p} (${humanDate(start)}).`);
  }
  for (const v of versions) {
    const status = v.data.status;
    if (status !== "active") {
      const since = startOfState(auth.versions, v, "status");
      const word = status === "suspended" ? "suspended" : status;
      return r("valid_on_date", "fail",
        `${n.issuer} ${a} was ${word} during the ${p} (since ${humanDate(since.effectiveFrom)}).`);
    }
  }
  const validFrom = parseDate(versions[0].data.validFrom), validTo = parseDate(versions[versions.length - 1].data.validTo);
  if (validFrom > start) {
    return r("valid_on_date", "fail",
      `${cap(a)} not valid at the start of the ${p} (${humanDate(start)}): valid from ${humanDate(validFrom)}.`);
  }
  if (validTo < end) {
    return r("valid_on_date", "fail",
      `${cap(a)} not valid at the end of the ${p} (${humanDate(end)}): valid to ${humanDate(validTo)}.`);
  }
  return null;
}

function checkNotWithdrawn(b, cv, d, now) {
  const claims = cv.data, n = d.nouns;
  const item = d.scopeItem(claims), day = d.dateOf(claims), noun = cap(n.credential);
  for (const v of b.credential.versions) {
    if (v.version >= cv.version && v.data.status === "revoked") {
      const reason = v.data.note;
      return r("not_withdrawn", "fail", `${noun} revoked on ${humanDate(v.effectiveFrom)}` + (reason ? `: ${reason}` : "."));
    }
  }
  const notices = [];
  const newer = b.credential.versions.filter((v) => v.version > cv.version);
  if (newer.length) notices.push(`A newer version (v${newer[newer.length - 1].version}) of this ${n.credential} exists.`);

  const auth = b.authorisation;
  if (auth) {
    const onDay = effectiveVersion(auth.versions, endOfDay(day));
    let wasIn = Boolean(onDay) && d.inScope(onDay.data.scope || [], item);
    for (const v of changesAfter(auth.versions, endOfDay(day))) {
      const event = v.data.event, when = humanDate(v.effectiveFrom);
      if (event === "suspension") notices.push(`${n.issuer} suspended on ${when}.`);
      else if (event === "withdrawal") notices.push(`${cap(n.authorisation)} withdrawn on ${when}.`);
      else if (event === "reinstatement") notices.push(`${n.issuer} reinstated on ${when}.`);
      const nowIn = d.inScope(v.data.scope || [], item);
      if (wasIn && !nowIn) notices.push(`${item} removed from the scope on ${when}.`);
      wasIn = nowIn;
    }
    const validTo = parseDate(auth.latest.data.validTo);
    if (day <= validTo && validTo < parseDate(now)) notices.push(`${cap(n.authorisation)} expired on ${humanDate(validTo)}.`);
  }
  const qual = b.qualification;
  if (qual) {
    for (const v of changesAfter(qual.versions, endOfDay(day))) {
      if (v.data.status === "revoked") notices.push(`${cap(n.signer)} qualification revoked on ${humanDate(v.effectiveFrom)}.`);
    }
  }
  if (notices.length) return r("not_withdrawn", "warn", `Changed since the ${n.date}: ${notices[0]}`, notices);
  return r("not_withdrawn", "pass", `No suspension, scope reduction or revocation since the ${n.date}.`);
}

async function checkQualifiedSigner(b, cv, d) {
  if (!d.requiresSigner) return r("qualified_signer", "na", `Not used for ${d.label.toLowerCase()}.`);
  const claims = cv.data, n = d.nouns;
  const item = d.scopeItem(claims), day = d.dateOf(claims), who = cap(n.signer), qual = b.qualification;
  if (!claims.signer) return r("qualified_signer", "fail", `The ${n.credential} names no ${n.signer}.`);
  if (!qual) return r("qualified_signer", "fail", `${who} qualification record not found.`);

  const issuerId = get(claims.issuer, "id");
  const keys = new Map(b.authorisation ? b.authorisation.versions.map((v) => [v.data.subject.keyId, v.data.subject.publicKeyJwk]) : []);
  for (const v of qual.versions) {
    if (v.data.type !== d.qualificationType) return r("qualified_signer", "fail", `The signer record is not a ${d.qualificationType}.`);
    if (get(v.data.issuer, "id") !== issuerId) {
      return r("qualified_signer", "fail",
        `${who} qualification was issued by '${get(v.data.issuer, "id")}', not by the ${n.issuer.toLowerCase()}.`);
    }
    const keyId = get(v.data.proof, "keyId");
    if (!keys.has(keyId) || !(await verifyPayload(v.data, keys.get(keyId)))) {
      return r("qualified_signer", "fail", `${who} qualification v${v.version} is not signed by the ${n.authorised} ${n.issuer.toLowerCase()}.`);
    }
  }
  const eq = effectiveVersion(qual.versions, endOfDay(day));
  const qid = qual.latest.data.qualificationId ?? "";
  if (!eq) return r("qualified_signer", "fail", `${who} ${qid} was not yet qualified on ${humanDate(day)}.`);
  if (eq.data.status !== "active") {
    return r("qualified_signer", "fail",
      `${who} ${qid} qualification was revoked on ${humanDate(startOfState(qual.versions, eq, "status").effectiveFrom)}.`);
  }
  if (!d.inScope(eq.data.scope || [], item)) {
    return r("qualified_signer", "fail", `${who} ${qid} not authorised for ${item} on ${n.date}.`,
      [`Authorised methods: ${(eq.data.scope || []).join(", ")}`]);
  }
  if (cv.registeredAt != null) {
    const atReg = effectiveVersion(qual.versions, cv.registeredAt);
    if (!atReg || atReg.data.status !== "active") {
      return r("qualified_signer", "fail", `${cap(n.credential)} registered after the ${n.signer}'s qualification was revoked.`);
    }
  }
  return r("qualified_signer", "pass", `${who} ${qid} was qualified for ${item} on ${humanDate(day)}.`,
    [`Qualification TAR: ${qual.tarId} (version ${eq.version})`]);
}

// Period domains (employment): was each date anchored on-chain when it happened? Dates recorded
// years later rest on the issuer's word alone: still valid, shown with a notice.
function checkRecordedAtTime(b, cv, d) {
  const period = d.periodOf(cv.data);
  if (!period) return r("recorded_at_time", "na", `Not used for ${d.label.toLowerCase()}.`);
  const [start, end] = period;
  const [startField, endField] = d.periodFields;
  const n = d.nouns, p = n.period, who = n.issuer.toLowerCase();
  const window = d.registrationWindowDays * DAY;
  const upto = b.credential.versions.filter((v) => v.version <= cv.version).sort((x, y) => x.version - y.version);
  const firstStating = (field) => upto.find((v) => String(v.data[field] ?? "").slice(0, 10) === String(cv.data[field]).slice(0, 10));

  const marks = [["start", start, firstStating(startField)]];
  if (cv.data[endField]) marks.push(["end", end, firstStating(endField)]);
  const details = [];
  let late = null;
  for (const [name, day, v] of marks) {
    if (v.registeredAt == null) return r("recorded_at_time", "warn", `The time the ${name} of the ${p} was anchored was not found on-chain.`);
    const lag = Math.round((parseDate(v.registeredAt) - day) / DAY);
    details.push(`${cap(name)} ${humanDate(day)}: anchored ${humanDate(v.registeredAt)} (version ${v.version}), ` +
      `${lag} day(s) later; limit ${d.registrationWindowDays} days.`);
    if (!late && v.registeredAt > endOfDay(day) + window) late = [name, day, lag];
  }
  if (!late) {
    const anchored = marks.map(([, , v]) => humanDate(v.registeredAt)).join(" and the end on ");
    return r("recorded_at_time", "pass", `Recorded at the time: the start was anchored on ${anchored}.`, details);
  }
  const [name, day, lag] = late;
  const auth = b.authorisation;
  const joined = auth && auth.versions.length ? [...auth.versions].sort((x, y) => x.version - y.version)[0].registeredAt : null;
  if (name === "start" && joined != null && startOfDay(day) < joined) {
    return r("recorded_at_time", "warn",
      `Recorded afterwards: the ${p} began before the ${who} joined ScopeCheck (${humanDate(joined)}), ` +
      `so its dates rest on the ${who}'s word.`, details);
  }
  return r("recorded_at_time", "warn",
    `Recorded afterwards: the ${name} of the ${p} was anchored ${lag} days after it, so it rests on the ${who}'s word.`, details);
}

/**
 * Run the six checks.
 * @param input {domain, credential, authorisation, qualification, claimsVersion?, presented?, hashHint?,
 *               problems?, integrityFailures?}
 * @param anchors pinned trust anchors (trust-anchors.json "anchors")
 * @param now ms since epoch
 */
export async function verify(input, anchors, now) {
  const d = domainRules(input.domain);
  const b = {
    credential: await prepareHistory(input.credential),
    authorisation: await prepareHistory(input.authorisation),
    qualification: await prepareHistory(input.qualification),
    claimsVersion: input.claimsVersion ?? null,
    presented: input.presented ?? null,
    hashHint: input.hashHint ?? null,
    problems: input.problems || [],
    integrityFailures: input.integrityFailures || [],
  };
  const relabel = (checks) => checks.map((c) => ({ ...c, label: d.checkLabel(c.id) }));
  const fallback = (msg) => ({
    verdict: "invalid", headline: msg, checks: relabel(d.checkIds.map((id) => r(id, "fail", msg))),
  });
  let cv, checks;
  try {
    [b.credential, b.authorisation, b.qualification].forEach(withEffect);
    cv = claimsVersionOf(b);
    if (!cv) return fallback(`Version ${b.claimsVersion} of this record does not exist.`);
    const runners = {
      authentic: () => checkAuthentic(b, cv, d),
      accredited_issuer: () => checkAccreditedIssuer(b, cv, d, anchors),
      in_scope: () => checkInScope(b, cv, d),
      valid_on_date: () => checkValidOnDate(b, cv, d),
      not_withdrawn: () => checkNotWithdrawn(b, cv, d, now),
      qualified_signer: () => checkQualifiedSigner(b, cv, d),
      recorded_at_time: () => checkRecordedAtTime(b, cv, d),
    };
    checks = [];
    for (const id of d.checkIds) checks.push(await runners[id]());
  } catch (exc) {
    if (b.claimsVersion != null && b.credential && !b.credential.get(b.claimsVersion)) {
      return fallback(`Version ${b.claimsVersion} of this record does not exist.`);
    }
    return fallback(`The record is malformed: ${exc.message}`);
  }
  checks = relabel(checks);
  for (const p of b.problems) checks[0].details.push(p);
  const failed = checks.filter((c) => c.status === "fail");
  const warned = checks.filter((c) => c.status === "warn");
  let verdict, headline;
  if (failed.length) [verdict, headline] = ["invalid", failed[0].message];
  else if (warned.length) [verdict, headline] = ["valid_with_notice", warned[0].message];
  else {
    verdict = "valid";
    const ok = d.nouns.authorised;
    const where = d.periodFields ? `in scope for the whole ${d.nouns.period}` : `in scope and valid on the ${d.nouns.date}`;
    headline = `Authentic ${d.nouns.credential} from ${article(ok)} ${ok} ${d.nouns.issuer.toLowerCase()}, ${where}.`;
  }
  return { verdict, headline, checks, claims: cv, credential: b.credential, authorisation: b.authorisation,
           qualification: b.qualification };
}

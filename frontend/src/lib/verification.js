// The verify flow, independent of the UI:
// 1. /api/public/bundle/<tar>: the credential and every version of the records it points to.
// 2. chain.js re-reads each TAR contract from the chain RPC and replaces the server's on-chain values.
// 3. engine.js recomputes every SHA-256(JCS), verifies signatures against the pinned trust anchors
//    and runs the six checks.
// 4. The server's verdict is fetched only to show whether it agrees.

import { api, tarPath } from "./api.js";
import { Chain, parseTarId } from "./chain.js";
import { verify } from "./engine.js";
import { comparePdf } from "./pdfread.js";

let cached = null;
async function configAndAnchors() {
  if (!cached) {
    cached = Promise.all([api("/api/public/config"), api("/verify/trust-anchors.json")])
      .then(([config, anchors]) => ({ config, anchors: anchors.anchors }))
      .catch((e) => { cached = null; throw e; });
  }
  return cached;
}

export const STEPS = [
  "Loading the pinned trust anchors",
  "Fetching the record and everything it points to",
  "Reading the TAR contracts directly from the chain",
  "Recomputing checksums, verifying signatures, running the six checks",
];

/**
 * @param {{tar: string, version?: string|null, hash?: string|null, presented?: object|null, pdf?: object|null}} input
 *   pdf: an uploaded file read by pdfread.readPdf; its printed values are compared with the record.
 * @param {(step: number, state: "running"|"done"|"skipped") => void} progress
 */
export async function runVerification({ tar, version, hash, presented, pdf }, progress = () => {}) {
  progress(0, "running");
  const { config, anchors } = await configAndAnchors();
  progress(0, "done");

  progress(1, "running");
  if (/^0x[0-9a-f]{40}$/i.test(tar)) tar = `urn:tar:eip155.${config.chainId}:${tar.toLowerCase()}`;
  const bundle = await api(`/api/public/bundle/${tarPath(tar)}`);
  progress(1, "done");

  // The linked records must be the ones the credential itself names.
  const integrityFailures = [];
  const latest = bundle.credential.versions[bundle.credential.versions.length - 1].data;
  if (bundle.credential.tarId !== tar) integrityFailures.push("The server returned a different record than requested.");
  if (bundle.authorisation && bundle.authorisation.tarId !== latest.authorisation) {
    integrityFailures.push(`The server returned ${bundle.domain.nouns.authorisation === "registration" ? "a registration" : "an accreditation"} the credential does not point to.`);
  }
  if (bundle.qualification && bundle.qualification.tarId !== latest.signer) {
    integrityFailures.push("The server returned a signer record the credential does not point to.");
  }

  progress(2, "running");
  const chainInfo = { source: "browser", url: config.chainRpcUrl, chainId: config.chainId, reads: 0 };
  try {
    const chain = new Chain(config.chainRpcUrl);
    const chainId = await chain.chainId();
    if (chainId !== config.chainId) throw new Error(`the RPC answers for chain ${chainId}`);
    const n = bundle.domain.nouns;
    const labels = { credential: "Credential", authorisation: n.authorisation.charAt(0).toUpperCase() + n.authorisation.slice(1),
                     qualification: "Signer qualification" };
    for (const key of ["credential", "authorisation", "qualification"]) {
      const h = bundle[key];
      if (!h) continue;
      if (parseTarId(h.tarId).chainId !== chainId) {
        integrityFailures.push(`${labels[key]} lives on chain ${parseTarId(h.tarId).chainId}, not ${chainId}.`);
        continue;
      }
      const re = await chain.recheck(h, labels[key]);
      bundle[key] = re.history;
      integrityFailures.push(...re.failures);
      chainInfo.reads += h.versions.length;
    }
    progress(2, "done");
  } catch (exc) {
    chainInfo.source = "server";
    chainInfo.error = exc.message;
    progress(2, "skipped");
  }

  progress(3, "running");
  const claimsVersion = version ? Number(version) : null;

  // An uploaded PDF: every value the record holds must be printed on it.
  let pdfCheck = null;
  if (pdf) {
    const versions = bundle.credential.versions;
    const printed = (claimsVersion && versions.find((v) => Number(v.version) === claimsVersion)) || versions[0];
    pdfCheck = { name: pdf.name, readable: pdf.readable, version: printed?.version, ...comparePdf(pdf, bundle.domain, printed?.data || {}) };
    if (!pdf.readable) pdfCheck.note = "The text of this PDF could not be read (a scan or an image?), so only its link was checked.";
    integrityFailures.push(...pdfCheck.failures);
  }
  const verdict = await verify({
    domain: bundle.domain,
    credential: bundle.credential,
    authorisation: bundle.authorisation,
    qualification: bundle.qualification,
    claimsVersion,
    presented: presented || null,
    hashHint: hash || null,
    problems: bundle.problems,
    integrityFailures,
  }, anchors, Date.now());
  progress(3, "done");

  let server = null;
  try {
    server = presented
      ? await api("/api/public/verify", { method: "POST", body: { tarId: tar, version: claimsVersion, hash, document: presented } })
      : await api(`/api/public/verify/${tarPath(tar)}?` + new URLSearchParams(
          Object.fromEntries(Object.entries({ v: version, h: hash }).filter(([, v]) => v))));
  } catch { /* comparison only */ }

  return { tar, bundle, verdict, chainInfo, server, anchors, pdfCheck };
}

/** TAR id, 0x address or a full verify link -> { tar, version, hash }. */
export function parseVerifyInput(text) {
  const value = text.trim();
  if (!value) return null;
  if (/^https?:\/\//i.test(value)) {
    const u = new URL(value);
    const tar = u.searchParams.get("tar");
    if (!tar) throw new Error("That link has no ?tar= parameter.");
    return { tar, version: u.searchParams.get("v"), hash: u.searchParams.get("h") };
  }
  return { tar: value, version: null, hash: null };
}

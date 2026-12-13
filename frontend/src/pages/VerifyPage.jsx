import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowRight, Blocks, Check, ChevronDown, Cpu, FileJson, FileSearch, Fingerprint, Link2, Loader2, Minus,
  FileText, Landmark, QrCode, Search, ShieldCheck, Upload, X,
} from "lucide-react";
import Logo from "../components/Logo.jsx";
import { Badge, Button, Card, Chip, CopyButton, Mono, cx } from "../components/ui.jsx";
import { STEPS, parseVerifyInput, runVerification } from "../lib/verification.js";
import { anchorFor } from "../lib/engine.js";
import { cap, dateTime, day, EVENT_TEXT } from "../lib/format.js";
import { readPdf } from "../lib/pdfread.js";

const VERDICT = {
  valid: { tone: "green", title: "Valid", wrap: "from-emerald-50 to-white ring-emerald-200", icon: "bg-emerald-600", text: "text-emerald-900" },
  valid_with_notice: { tone: "amber", title: "Valid, with a notice", wrap: "from-amber-50 to-white ring-amber-200", icon: "bg-amber-500", text: "text-amber-950" },
  invalid: { tone: "red", title: "Not valid", wrap: "from-red-50 to-white ring-red-200", icon: "bg-red-600", text: "text-red-950" },
};
const CHECK_STYLE = {
  pass: { icon: Check, dot: "bg-emerald-600", ring: "ring-slate-200", label: "Pass", labelCls: "text-emerald-700" },
  warn: { icon: () => <span className="text-sm font-bold">!</span>, dot: "bg-amber-500", ring: "ring-amber-300 bg-amber-50/40", label: "Notice", labelCls: "text-amber-700" },
  fail: { icon: X, dot: "bg-red-600", ring: "ring-red-300 bg-red-50/40", label: "Fail", labelCls: "text-red-700" },
  na: { icon: Minus, dot: "bg-slate-400", ring: "ring-slate-200", label: "Not applicable", labelCls: "text-slate-500" },
};

// --- header -------------------------------------------------------------------------------------------
function PublicHeader() {
  return (
    <header className="sticky top-0 z-30 border-b border-slate-200/70 bg-white/80 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
        <Link to="/verify"><Logo /></Link>
        <p className="hidden text-sm text-slate-500 md:block">Not just a real certificate: one from someone allowed to issue it.</p>
        <Link to="/portal" className="text-sm font-medium text-slate-600 transition hover:text-brand-700">Issuer portal →</Link>
      </div>
    </header>
  );
}

// --- search -------------------------------------------------------------------------------------------------
function SearchBox({ initial, onSubmit, compact }) {
  const [value, setValue] = useState(initial || "");
  const [error, setError] = useState(null);
  useEffect(() => setValue(initial || ""), [initial]);
  const submit = (e) => {
    e.preventDefault();
    try {
      const parsed = parseVerifyInput(value);
      if (parsed) { setError(null); onSubmit(parsed); }
    } catch (exc) { setError(exc.message); }
  };
  return (
    <form onSubmit={submit} className="w-full">
      <div className={cx("flex flex-col gap-2 rounded-2xl bg-white p-2 shadow-lift ring-1 ring-slate-200 sm:flex-row", compact && "shadow-card")}>
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 size-5 -translate-y-1/2 text-slate-400" />
          <input
            value={value}
            onChange={(e) => setValue(e.target.value)}
            spellCheck={false}
            aria-label="TAR ID or verify link"
            placeholder="Paste a TAR ID or verify link: urn:tar:eip155:…"
            className="h-12 w-full rounded-xl border-0 bg-transparent pl-11 pr-3 font-mono text-[13px] text-slate-800 outline-none placeholder:font-sans placeholder:text-sm placeholder:text-slate-400"
          />
        </div>
        <Button type="submit" size="lg" className="sm:w-36">Verify <ArrowRight className="size-4" /></Button>
      </div>
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
    </form>
  );
}

// --- PDF upload -------------------------------------------------------------------------------------------
function PdfDrop({ onPdf, compact }) {
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  const take = async (file) => {
    if (!file) return;
    setError(null);
    if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") { setError("Choose a PDF file."); return; }
    setBusy(true);
    try {
      const pdf = await readPdf(file);
      if (!pdf.record) {
        setError("No ScopeCheck record was found in this PDF. If it is a scan or a photo, scan its QR code with your phone or paste the link printed under it.");
      } else onPdf(pdf);
    } catch (exc) {
      setError(exc.message);
    } finally {
      setBusy(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  return (
    <div>
      <button
        type="button"
        onClick={() => inputRef.current.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files[0]); }}
        className={cx(
          "group flex w-full items-center gap-4 rounded-2xl border-2 border-dashed text-left transition",
          compact ? "p-4" : "p-5",
          over ? "border-brand-500 bg-brand-50" : "border-slate-300 bg-white/70 hover:border-brand-400 hover:bg-white",
        )}
      >
        <span className={cx("grid shrink-0 place-items-center rounded-xl transition",
          compact ? "size-10" : "size-12", over ? "bg-brand-600 text-white" : "bg-brand-50 text-brand-700 group-hover:bg-brand-100")}>
          {busy ? <Loader2 className="size-5 animate-spin" /> : <Upload className="size-5" />}
        </span>
        <span className="min-w-0">
          <span className="block font-semibold text-slate-900">{busy ? "Reading the PDF…" : over ? "Drop it here" : "Upload the PDF"}</span>
          <span className="block text-sm text-slate-500">
            Drag the certificate or diploma here, or click to choose it. It is read on this device, never uploaded.
          </span>
        </span>
      </button>
      <input ref={inputRef} type="file" accept=".pdf,application/pdf" hidden onChange={(e) => take(e.target.files[0])} />
      <AnimatePresence>
        {error && (
          <motion.p initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                    className="mt-2 text-left text-sm text-red-600">{error}</motion.p>
        )}
      </AnimatePresence>
    </div>
  );
}

function PdfResult({ check }) {
  const failed = check.failures.length > 0;
  return (
    <Card className={cx("p-6", failed && "ring-red-300")}>
      <div className="flex items-start gap-3">
        <span className={cx("grid size-10 shrink-0 place-items-center rounded-xl", failed ? "bg-red-50 text-red-600" : "bg-emerald-50 text-emerald-700")}>
          <FileText className="size-5" />
        </span>
        <div className="min-w-0">
          <h3 className="font-semibold text-slate-900">The PDF you uploaded</h3>
          <p className="truncate text-sm text-slate-500" title={check.name}>{check.name} · printed version {check.version}</p>
        </div>
      </div>
      {check.note && <p className="mt-4 text-sm text-amber-700">{check.note}</p>}
      {check.fields.length > 0 && (
        <>
          <p className="mb-2 mt-4 text-sm text-slate-600">
            {failed ? "Some values printed on it differ from the on-chain record:" : "Every value on the on-chain record is printed on it, unchanged:"}
          </p>
          <ul className="divide-y divide-slate-100 rounded-lg ring-1 ring-slate-200">
            {check.fields.map((f) => (
              <li key={f.label} className="flex items-start gap-3 px-3 py-2 text-sm">
                <span className={cx("mt-0.5 grid size-4 shrink-0 place-items-center rounded-full text-white", f.found ? "bg-emerald-500" : "bg-red-500")}>
                  {f.found ? <Check className="size-2.5" strokeWidth={3.5} /> : <X className="size-2.5" strokeWidth={3.5} />}
                </span>
                <span className="w-32 shrink-0 text-slate-500">{f.label}</span>
                <span className={cx("min-w-0 break-words", f.found ? "text-slate-800" : "font-medium text-red-700")}>
                  {f.value}{!f.found && <span className="block text-xs font-normal text-red-600">on-chain value, not found in the PDF</span>}
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

function Hero({ onSubmit, onPdf }) {
  const points = [
    { icon: Cpu, title: "Recomputed in your browser", text: "Every checksum is recalculated here from the canonical record, not taken from a server." },
    { icon: Blocks, title: "Read from the chain", text: "Versions, checksums and registration times come straight from the TAR contracts." },
    { icon: Fingerprint, title: "Checked against the authority", text: "Signatures must trace back to a pinned authority of the right type (accreditation body, quality-assurance agency or register check), for the exact scope and date." },
  ];
  return (
    <div className="relative overflow-hidden">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[520px] bg-[radial-gradient(ellipse_60%_60%_at_50%_0%,rgba(99,102,241,0.16),transparent)]" />
      <div className="relative mx-auto max-w-3xl px-4 pb-16 pt-16 text-center sm:pt-24">
        <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5 }}>
          <Badge tone="brand" className="mb-5"><QrCode className="size-3.5" /> Scan the QR code on the document, or paste its link</Badge>
          <h1 className="text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl">
            Is this certificate <span className="bg-gradient-to-r from-brand-700 to-indigo-500 bg-clip-text text-transparent">really valid?</span>
          </h1>
          <p className="mx-auto mt-4 max-w-xl text-lg text-slate-500">
            Six checks: authentic, from an accredited or registered issuer, in scope, valid on its date or for its whole period, not withdrawn, and signed by someone qualified.
          </p>
        </motion.div>
        <motion.div className="mt-9" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, delay: 0.1 }}>
          <SearchBox onSubmit={onSubmit} />
          <div className="my-4 flex items-center gap-3 text-xs font-medium uppercase tracking-wider text-slate-400">
            <span className="h-px flex-1 bg-slate-200" /> or <span className="h-px flex-1 bg-slate-200" />
          </div>
          <PdfDrop onPdf={onPdf} />
        </motion.div>
      </div>
      <div className="relative mx-auto grid max-w-5xl gap-4 px-4 pb-20 sm:grid-cols-3 sm:px-6">
        {points.map((p, i) => (
          <motion.div key={p.title} initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.2 + i * 0.08 }}>
            <Card className="h-full p-5">
              <div className="mb-3 grid size-9 place-items-center rounded-lg bg-brand-50 text-brand-700"><p.icon className="size-[18px]" /></div>
              <p className="font-semibold text-slate-900">{p.title}</p>
              <p className="mt-1 text-sm text-slate-500">{p.text}</p>
            </Card>
          </motion.div>
        ))}
      </div>
    </div>
  );
}

// --- progress ------------------------------------------------------------------------------------------------------
function Progress({ steps }) {
  return (
    <Card className="mx-auto max-w-xl p-6 sm:p-8">
      <div className="mb-6 flex items-center gap-3">
        <div className="relative grid size-10 place-items-center">
          <motion.span className="absolute inset-0 rounded-full bg-brand-100" animate={{ scale: [1, 1.3, 1], opacity: [0.9, 0.2, 0.9] }}
                       transition={{ duration: 1.6, repeat: Infinity }} />
          <ShieldCheck className="relative size-5 text-brand-700" />
        </div>
        <div>
          <p className="font-semibold text-slate-900">Checking this record</p>
          <p className="text-sm text-slate-500">Everything below happens on this device.</p>
        </div>
      </div>
      <ol className="space-y-3">
        {STEPS.map((label, i) => {
          const s = steps[i];
          return (
            <motion.li key={label} className="flex items-center gap-3 text-sm" initial={{ opacity: 0, x: -6 }}
                       animate={{ opacity: s ? 1 : 0.45, x: 0 }} transition={{ delay: i * 0.05 }}>
              <span className={cx("grid size-6 shrink-0 place-items-center rounded-full transition-colors",
                s === "done" ? "bg-emerald-500 text-white" : s === "skipped" ? "bg-amber-400 text-white" : s === "running" ? "bg-brand-100 text-brand-700" : "bg-slate-100 text-slate-400")}>
                {s === "done" ? <Check className="size-3.5" /> : s === "skipped" ? <span className="text-xs font-bold">!</span>
                  : s === "running" ? <Loader2 className="size-3.5 animate-spin" /> : <span className="size-1.5 rounded-full bg-current" />}
              </span>
              <span className={s ? "text-slate-800" : "text-slate-400"}>
                {label}{s === "skipped" && <span className="text-amber-700"> (unreachable, used the server's values)</span>}
              </span>
            </motion.li>
          );
        })}
      </ol>
    </Card>
  );
}

// --- result pieces ---------------------------------------------------------------------------------------------------
function VerdictBanner({ verdict }) {
  const m = VERDICT[verdict.verdict];
  const Icon = verdict.verdict === "invalid" ? X : verdict.verdict === "valid" ? Check : () => <span className="text-2xl font-bold">!</span>;
  return (
    <motion.div initial={{ opacity: 0, y: 10, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ type: "spring", stiffness: 260, damping: 24 }}
                className={cx("flex items-center gap-5 rounded-2xl bg-gradient-to-br p-6 ring-1 sm:p-7", m.wrap)}>
      <motion.div initial={{ scale: 0, rotate: -30 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 300, damping: 15, delay: 0.1 }}
                  className={cx("grid size-14 shrink-0 place-items-center rounded-full text-white shadow-lg sm:size-16", m.icon)}>
        <Icon className="size-7 sm:size-8" strokeWidth={3} />
      </motion.div>
      <div className={m.text}>
        <p className="text-2xl font-semibold tracking-tight sm:text-[28px]">{m.title}</p>
        <p className="mt-1 text-[15px] opacity-90">{verdict.headline}</p>
      </div>
    </motion.div>
  );
}

function CheckCard({ check, index }) {
  const s = CHECK_STYLE[check.status];
  const [open, setOpen] = useState(check.status === "fail" || check.status === "warn");
  const Icon = s.icon;
  return (
    <motion.div layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.15 + index * 0.06 }}
                className={cx("overflow-hidden rounded-xl bg-white shadow-card ring-1", s.ring)}>
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-4 py-3.5 text-left">
        <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: 0.3 + index * 0.06, type: "spring", stiffness: 400, damping: 15 }}
                     className={cx("grid size-7 shrink-0 place-items-center rounded-full text-white", s.dot)}>
          <Icon className="size-4" strokeWidth={3} />
        </motion.span>
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] font-semibold text-slate-900">{index + 1}. {check.label}</span>
          <span className={cx("text-xs font-semibold uppercase tracking-wide", s.labelCls)}>{s.label}</span>
        </span>
        <ChevronDown className={cx("size-4 text-slate-400 transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
                      transition={{ duration: 0.2 }}>
            <div className="border-t border-slate-100 px-4 pb-4 pt-3 text-sm">
              <p className="text-slate-700">{check.message}</p>
              {check.details?.length > 0 && (
                <ul className="mt-2 space-y-1 text-xs text-slate-500">
                  {check.details.map((d, i) => <li key={i} className="break-words">· {d}</li>)}
                </ul>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  );
}

/** The type of authority behind a record: that of the pinned anchor it names. */
function kindOf(domain, anchor) {
  return (domain.authorityKinds || []).find((k) => k.id === anchor?.kind) || domain.authorityKind;
}

function CredentialCard({ bundle, verdict, anchors }) {
  const d = bundle.domain;
  const claims = verdict.claims ? verdict.claims.data : bundle.credential.versions[0].data;
  const auth = verdict.authorisation?.latest?.data;
  const rows = d.displayFields.filter(([, f]) => claims[f] != null && claims[f] !== "");
  const [, endField] = d.periodFields || [];
  if (endField && !claims[endField]) {
    const at = rows.findIndex(([, f]) => f === d.periodFields[0]);
    rows.splice(at + 1, 0, [d.displayFields.find(([, f]) => f === endField)?.[0] || "Until", null, `Still employed on the ${d.nouns.date}`]);
  }
  const kind = kindOf(d, anchorFor(anchors, d, auth?.authority?.id));
  return (
    <Card className="overflow-hidden">
      <div className="border-b border-slate-100 bg-gradient-to-br from-slate-50 to-white px-6 py-5">
        <p className="text-xs font-semibold uppercase tracking-wider text-brand-600">{d.label}</p>
        <h2 className="mt-1 text-lg font-semibold text-slate-900">{cap(d.nouns.credential)} from {claims.issuer?.name}</h2>
        {auth && <p className="mt-0.5 text-sm text-slate-500">{cap(kind?.authorisedBy || d.nouns.authorisedBy)} {auth.authority?.name} · {auth.reference}</p>}
      </div>
      <dl className="grid gap-x-6 gap-y-3 px-6 py-5 text-sm sm:grid-cols-[max-content_1fr]">
        {rows.map(([label, f, text]) => (
          <div key={f || label} className="contents">
            <dt className="text-slate-500">{label}</dt>
            <dd className="font-medium text-slate-900">{text ?? String(claims[f])}</dd>
          </div>
        ))}
      </dl>
      {kind && (
        <div className="border-t border-slate-100 px-6 py-4 text-[13px]">
          <p className="flex items-center gap-2 font-medium text-slate-900">
            <Landmark className="size-4 text-brand-600" />
            What {auth?.authority?.name ? auth.authority.name.split(" – ")[0] : "the authority"} vouches for
            <Badge tone="brand">{kind.label}</Badge>
          </p>
          <p className="mt-2 text-slate-600"><span className="font-medium text-emerald-700">Confirms: </span>{kind.confirms}</p>
          <p className="mt-1 text-slate-600"><span className="font-medium text-slate-500">Does not confirm: </span>{kind.doesNotConfirm}</p>
        </div>
      )}
      <dl className="grid gap-x-6 gap-y-2.5 border-t border-slate-100 bg-slate-50/50 px-6 py-4 text-[13px] sm:grid-cols-[max-content_1fr]">
        <dt className="text-slate-500">TAR ID</dt>
        <dd className="flex items-start gap-1"><Mono>{bundle.credential.tarId}</Mono><CopyButton value={bundle.credential.tarId} /></dd>
        <dt className="text-slate-500">Version</dt>
        <dd className="text-slate-700">{verdict.claims ? `${verdict.claims.version} of ${verdict.credential.versions.length}` : "–"}</dd>
        <dt className="text-slate-500">Anchored</dt>
        <dd className="text-slate-700">{verdict.claims?.registeredAt ? dateTime(verdict.claims.registeredAt) : "not found on-chain"}</dd>
        <dt className="text-slate-500">Checksum</dt>
        <dd><Mono>{verdict.claims ? "0x" + verdict.claims.computedChecksum : "–"}</Mono></dd>
      </dl>
    </Card>
  );
}

function HowChecked({ result }) {
  const { verdict: v, chainInfo, server, anchors, bundle } = result;
  const d = bundle.domain;
  const count = [v.credential, v.authorisation, v.qualification].filter(Boolean).reduce((n, h) => n + h.versions.length, 0);
  const anchor = anchorFor(anchors, d, v.authorisation?.latest?.data?.authority?.id);
  const kind = kindOf(d, anchor);
  const items = [
    { ok: true, text: `Recomputed ${count} SHA-256 checksums of the RFC 8785 canonical JSON on this device.` },
    chainInfo.source === "browser"
      ? { ok: true, text: `Read the TAR contracts directly from chain ${chainInfo.chainId}: checksums, version counts, registration times.` }
      : { ok: false, text: `This device could not reach the chain (${chainInfo.error}); the on-chain values came from the ScopeCheck server.` },
    anchor
      ? { ok: true, text: `Verified signatures against the pinned trust anchor ${anchor.name}${anchor.kind ? `, pinned as ${kind?.id === anchor.kind ? `a ${kind.label.toLowerCase()}` : anchor.kind.replace(/-/g, " ")}` : ""}.` }
      : { ok: false, text: `No trust anchor is pinned for ${d.label}.` },
    ...(result.pdfCheck
      ? [{ ok: result.pdfCheck.failures.length === 0,
           text: result.pdfCheck.readable
             ? `Read the uploaded PDF on this device and compared ${result.pdfCheck.fields.length} printed values with the record.`
             : "Found the record from the uploaded PDF's link; its printed text could not be read." }]
      : []),
    server?.verdict && result.pdfCheck?.failures.length && server.verdict !== v.verdict
      ? { ok: null, text: `The server checked the on-chain record alone and says "${server.verdict}"; the PDF itself was compared only on this device.` }
      : server?.verdict
      ? server.verdict === v.verdict
        ? { ok: true, text: "The ScopeCheck server reached the same verdict independently." }
        : { ok: false, text: `The server says "${server.verdict}", this device says "${v.verdict}". Trust this page's own check.` }
      : { ok: null, text: "The server's verdict was not available for comparison." },
  ];
  return (
    <Card className="p-6">
      <h3 className="mb-4 flex items-center gap-2 font-semibold text-slate-900"><ShieldCheck className="size-4 text-brand-600" /> How this was checked</h3>
      <ul className="space-y-3">
        {items.map((it, i) => (
          <li key={i} className="flex gap-3 text-sm">
            <span className={cx("mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-white",
              it.ok === true ? "bg-emerald-500" : it.ok === false ? "bg-amber-500" : "bg-slate-300")}>
              {it.ok === true ? <Check className="size-3" strokeWidth={3} /> : it.ok === false ? <span className="text-[10px] font-bold">!</span> : <Minus className="size-3" />}
            </span>
            <span className="text-slate-600">{it.text}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Timeline({ result }) {
  const { verdict: v, bundle } = result;
  const d = bundle.domain;
  const auth = v.authorisation;
  if (!auth) return null;
  const claims = v.claims ? v.claims.data : bundle.credential.versions[0].data;
  // Diamonds: the credential date, and for period credentials the start and end of the period.
  const at = (value) => { const t = new Date(String(value).slice(0, 10) + "T23:59:59Z").getTime(); return Number.isNaN(t) ? null : t; };
  const markers = [];
  if (d.periodFields) {
    const [s, e] = d.periodFields;
    if (claims[s]) markers.push({ t: at(claims[s]) - 1, value: claims[s], text: `${cap(d.nouns.period)} starts` });
    if (claims[e] && claims[e] !== claims[d.dateField]) markers.push({ t: at(claims[e]), value: claims[e], text: `${cap(d.nouns.period)} ends` });
  }
  if (claims[d.dateField]) markers.push({ t: at(claims[d.dateField]) + 1, value: claims[d.dateField], text: `${cap(d.nouns.date)} of this ${d.nouns.credential}` });
  const pending = markers.filter((m) => m.t != null).sort((a, b) => a.t - b.t);
  const ordered = [...auth.versions].sort((a, b) => a.effectiveFrom - b.effectiveFrom || a.version - b.version);
  const items = [];
  for (const ver of ordered) {
    while (pending.length && ver.effectiveFrom > pending[0].t) items.push({ marker: pending.shift() });
    items.push(ver);
  }
  items.push(...pending.map((m) => ({ marker: m })));
  const dot = { active: "bg-emerald-500", suspended: "bg-amber-500", withdrawn: "bg-red-500" };
  return (
    <Card className="p-6">
      <h3 className="font-semibold text-slate-900">{cap(d.nouns.authorisation)} history</h3>
      <p className="mb-5 mt-0.5 text-sm text-slate-500">Every change is a new version anchored on-chain. {d.periodFields
        ? `The diamonds mark the ${d.nouns.period} and the ${d.nouns.date}.` : `The diamond marks the ${d.nouns.date}.`}</p>
      <ol className="relative space-y-5 border-l-2 border-slate-100 pl-6">
        {items.map((it, i) => it.marker ? (
          <li key={`m${i}`} className="relative">
            <span className="absolute -left-[31px] top-1 size-3.5 rotate-45 bg-brand-600 ring-4 ring-white" />
            <p className="text-sm font-semibold text-brand-700">{day(it.marker.value)} · {it.marker.text}</p>
          </li>
        ) : (
          <li key={it.version} className="relative">
            <span className={cx("absolute -left-[30px] top-1 size-3 rounded-full ring-4 ring-white", dot[it.data.status] || "bg-slate-400")} />
            <div className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-sm font-semibold text-slate-900">{EVENT_TEXT[it.data.event] || it.data.event}</span>
              <span className="text-sm text-slate-500">{day(it.effectiveFrom)}</span>
              <span className="text-xs text-slate-400">v{it.version}{it.registeredAt ? ` · anchored ${day(it.registeredAt)}` : ""}</span>
            </div>
            {it.data.note && <p className="mt-0.5 text-sm italic text-slate-500">“{it.data.note}”</p>}
            <div className="mt-1.5 flex flex-wrap gap-1">{(it.data.scope || []).map((s) => <Chip key={s}>{s}</Chip>)}</div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function ComparePanel({ presented, onCompare, onClear }) {
  const [text, setText] = useState("");
  const [error, setError] = useState(null);
  const fileRef = useRef(null);
  const compare = () => {
    try {
      const doc = JSON.parse(text);
      setError(null);
      onCompare(doc && typeof doc === "object" && doc.data && doc.version ? doc.data : doc);
    } catch (exc) { setError(`That is not valid JSON: ${exc.message}`); }
  };
  return (
    <Card className="p-6">
      <h3 className="flex items-center gap-2 font-semibold text-slate-900"><FileSearch className="size-4 text-brand-600" /> Compare a document you were given</h3>
      <p className="mb-4 mt-1 text-sm text-slate-500">Paste the record's JSON or open a .json file. It is hashed on this device and compared with the chain. Nothing is uploaded.</p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={6} spellCheck={false}
                placeholder='{ "@context": "urn:tar:…", … }'
                className="block w-full rounded-lg border-0 bg-slate-50 p-3 font-mono text-xs text-slate-800 ring-1 ring-inset ring-slate-200 focus:outline-none focus:ring-2 focus:ring-brand-500" />
      {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <input ref={fileRef} type="file" accept=".json,application/json" hidden
               onChange={async (e) => { const f = e.target.files[0]; if (f) setText(await f.text()); }} />
        <Button variant="secondary" size="sm" icon={Upload} onClick={() => fileRef.current.click()}>Open file</Button>
        <Button size="sm" icon={FileJson} onClick={compare} disabled={!text.trim()}>Compare with the chain</Button>
        {presented && <Button variant="ghost" size="sm" onClick={() => { setText(""); onClear(); }}>Clear</Button>}
      </div>
    </Card>
  );
}

function RawRecords({ bundle }) {
  const [open, setOpen] = useState(false);
  return (
    <Card className="overflow-hidden">
      <button onClick={() => setOpen(!open)} className="flex w-full items-center justify-between px-6 py-4 text-left">
        <span className="flex items-center gap-2 font-semibold text-slate-900"><Link2 className="size-4 text-brand-600" /> Raw records</span>
        <ChevronDown className={cx("size-4 text-slate-400 transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0 }} animate={{ height: "auto" }} exit={{ height: 0 }} className="overflow-hidden">
            <pre className="scrollbar-thin max-h-[460px] overflow-auto border-t border-slate-100 bg-slate-950 p-5 text-[11.5px] leading-relaxed text-slate-200">
              {JSON.stringify({ credential: bundle.credential, authorisation: bundle.authorisation, qualification: bundle.qualification }, null, 2)}
            </pre>
          </motion.div>
        )}
      </AnimatePresence>
    </Card>
  );
}

// --- page -------------------------------------------------------------------------------------------------------------------
export default function VerifyPage() {
  const [params, setParams] = useSearchParams();
  const tar = params.get("tar");
  const version = params.get("v");
  const hash = params.get("h");
  const [presented, setPresented] = useState(null);
  const [pdf, setPdf] = useState(null);
  const [steps, setSteps] = useState({});
  const [state, setState] = useState({ status: "idle" });

  const latestRun = useRef(0);
  const run = useCallback(async (input) => {
    const id = ++latestRun.current; // only the newest run may show its result
    setSteps({});
    setState({ status: "loading" });
    try {
      const result = await runVerification(input, (i, s) => {
        if (id === latestRun.current) setSteps((prev) => ({ ...prev, [i]: s }));
      });
      await new Promise((r) => setTimeout(r, 350)); // let the last step tick before the result swaps in
      if (id === latestRun.current) setState({ status: "done", result });
    } catch (exc) {
      if (id === latestRun.current) setState({ status: "error", error: exc });
    }
  }, []);

  useEffect(() => {
    if (pdf && pdf.record.tar !== tar) return; // the URL has not caught up with the uploaded PDF yet
    if (tar) run({ tar, version, hash, presented, pdf });
    else setState({ status: "idle" });
  }, [tar, version, hash, presented, pdf, run]);

  useEffect(() => { document.title = "Verify – ScopeCheck"; }, []);

  const search = (p, file = null) => {
    setPresented(null);
    setPdf(file);
    const q = { tar: p.tar };
    if (p.version) q.v = p.version;
    if (p.hash) q.h = p.hash;
    setParams(q);
  };
  const openPdf = (file) => search(file.record, file);

  return (
    <div className="min-h-screen bg-slate-50">
      <PublicHeader />
      <AnimatePresence mode="wait">
        {state.status === "idle" && (
          <motion.div key="hero" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <Hero onSubmit={search} onPdf={openPdf} />
          </motion.div>
        )}
        {state.status !== "idle" && (
          <motion.main key="result" className="mx-auto max-w-6xl px-4 py-8 sm:px-6" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
            <div className="mx-auto mb-8 max-w-3xl"><SearchBox initial={tar} onSubmit={search} compact /></div>
            <AnimatePresence mode="wait">
              {state.status === "loading" && (
                <motion.div key="loading" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -8 }}>
                  <Progress steps={steps} />
                </motion.div>
              )}
              {state.status === "error" && (
                <motion.div key="error" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
                  <Card className="mx-auto max-w-xl p-8 text-center">
                    <div className="mx-auto mb-4 grid size-14 place-items-center rounded-full bg-red-100 text-red-600"><X className="size-7" strokeWidth={3} /></div>
                    <p className="text-xl font-semibold text-slate-900">Not verified</p>
                    <p className="mt-2 text-slate-600">
                      {state.error.status === 404 ? "No record with this ID exists in the registry."
                        : state.error.status === 400 ? state.error.message : `Could not check this record: ${state.error.message}`}
                    </p>
                  </Card>
                </motion.div>
              )}
              {state.status === "done" && (
                <motion.div key="done" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="space-y-6">
                  <VerdictBanner verdict={state.result.verdict} />
                  {presented && (
                    <Badge tone="brand"><FileJson className="size-3.5" /> Result for the document you supplied</Badge>
                  )}
                  {state.result.pdfCheck && (
                    <Badge tone="brand"><FileText className="size-3.5" /> Result for the PDF you uploaded</Badge>
                  )}
                  <section>
                    <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">The six checks</h2>
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                      {state.result.verdict.checks.map((c, i) => <CheckCard key={c.id + (presented ? "p" : "") + (pdf ? "f" : "")} check={c} index={i} />)}
                    </div>
                  </section>
                  <div className="grid gap-6 lg:grid-cols-5">
                    <div className="space-y-6 lg:col-span-3">
                      {state.result.pdfCheck && <PdfResult check={state.result.pdfCheck} />}
                      <CredentialCard bundle={state.result.bundle} verdict={state.result.verdict} anchors={state.result.anchors} />
                      <Timeline result={state.result} />
                    </div>
                    <div className="space-y-6 lg:col-span-2">
                      <HowChecked result={state.result} />
                      <Card className="p-6">
                        <h3 className="mb-1 flex items-center gap-2 font-semibold text-slate-900"><FileText className="size-4 text-brand-600" /> Check a PDF</h3>
                        <p className="mb-4 text-sm text-slate-500">Compare a certificate PDF with what is on-chain: an edited value fails the check.</p>
                        <PdfDrop onPdf={openPdf} compact />
                      </Card>
                      <ComparePanel presented={presented} onCompare={setPresented} onClear={() => setPresented(null)} />
                    </div>
                  </div>
                  <RawRecords bundle={state.result.bundle} />
                </motion.div>
              )}
            </AnimatePresence>
          </motion.main>
        )}
      </AnimatePresence>
      <footer className="mx-auto max-w-6xl px-4 py-10 text-center text-xs text-slate-400 sm:px-6">
        ScopeCheck is a verification aid. It shows what the authorities' records say; it does not replace their decisions, and a business registration does not prove the employment itself.
      </footer>
    </div>
  );
}

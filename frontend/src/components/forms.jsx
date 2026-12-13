import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  Ban, CalendarCheck, CalendarClock, ChevronDown, CirclePause, CirclePlay, Lock, MinusCircle, PlusCircle, RefreshCw, ShieldAlert,
} from "lucide-react";
import { actions, utcIso } from "../lib/api.js";
import { useAction } from "../lib/hooks.jsx";
import { RegisterCheck, useRegisterCheck } from "./RegisterCheck.jsx";
import { addYears, cap, slugify, todayIso } from "../lib/format.js";
import { Badge, Button, Callout, Dialog, Field, Input, Select, Sheet, TagInput, Textarea, cx, useToast } from "./ui.jsx";

/** Optional "effective from" time, hidden until asked for (used to stage past events in demos). */
export function EffectiveTime({ value, onChange }) {
  const [open, setOpen] = useState(!!value);
  return (
    <div className="rounded-lg bg-slate-50 ring-1 ring-inset ring-slate-200">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-[13px] text-slate-600">
        <CalendarClock className="size-4 text-slate-400" />
        <span className="flex-1">Effective from: <span className="font-medium text-slate-800">{value ? value.replace("T", " ") + " UTC" : "now"}</span></span>
        <ChevronDown className={cx("size-4 transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0 }} animate={{ height: "auto" }} exit={{ height: 0 }} className="overflow-hidden">
            <div className="space-y-1.5 px-3 pb-3">
              <Input type="datetime-local" step="1" value={value} onChange={(e) => onChange(e.target.value)} />
              <p className="text-xs text-slate-500">UTC. Leave empty for now. The on-chain registration time is always the real time.</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/** The label a domain gives a check ("Accredited issuer", "Registered employer"). */
export const checkLabel = (domain, id) =>
  domain?.checkLabels?.[id] || { accredited_issuer: "Accredited issuer", in_scope: "In scope", valid_on_date: "Valid on date" }[id] || id;

/** What the domain's type of authority confirms, and what it does not. */
export function AuthorityKindNote({ kind, className }) {
  if (!kind) return null;
  return (
    <div className={cx("rounded-lg bg-slate-50 px-3 py-2.5 text-[13px] text-slate-600 ring-1 ring-inset ring-slate-200", className)}>
      <p><Badge tone="brand">{kind.label}</Badge> <span className="ml-1">Confirms: {kind.confirms}</span></p>
      <p className="mt-1 text-slate-500">Does not confirm: {kind.doesNotConfirm}</p>
    </div>
  );
}

// --- grant ---------------------------------------------------------------------------------------------
export function GrantSheet({ open, onClose, domains, authority, issuers = [], onDone }) {
  const navigate = useNavigate();
  const run = useAction();
  const toast = useToast();
  const fixedAuthority = authority && !authority.trusted ? authority : null;
  // Where employers register themselves, nothing is granted by hand.
  const available = authority ? domains.filter((d) => authority.domains.includes(d.name) || !authority.trusted)
    : domains.filter((d) => d.authority !== d.signupAuthority);
  const validToFor = (d) => d?.grantForm?.validTo || addYears(todayIso(), d?.grantForm?.validYears || 4);
  const blank = () => ({
    domain: available[0]?.name || "", subjectName: "", subjectId: "", idTouched: false, reference: "",
    basis: available[0]?.defaultBasis || "", scope: [], validFrom: todayIso(), validTo: validToFor(available[0]),
    note: "", effectiveFrom: "", asOther: !!fixedAuthority, authorityId: fixedAuthority?.id || "", authorityName: fixedAuthority?.name || "",
  });
  const [f, setF] = useState(blank);
  useEffect(() => { if (open) setF(blank()); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e?.target ? e.target.value : e }));
  const domain = available.find((d) => d.name === f.domain) || available[0];

  const submit = async (e) => {
    e.preventDefault();
    if (f.asOther && domains.some((d) => d.authority === f.authorityId.trim())) {
      toast.error("Pick another body id", `"${f.authorityId}" is a trust anchor; use a new id for an untrusted body.`);
      return;
    }
    const body = {
      subjectId: f.subjectId, subjectName: f.subjectName.trim(), scope: f.scope, validFrom: f.validFrom, validTo: f.validTo,
      reference: f.reference.trim(), basis: f.basis.trim(), note: f.note || undefined, effectiveFrom: utcIso(f.effectiveFrom),
      ...(f.asOther ? { authorityId: f.authorityId, authorityName: f.authorityName } : {}),
    };
    const r = await run(`Registering the ${domain.nouns.authorisation}`, () => actions.grant(f.domain, body),
      `${cap(domain.nouns.authorisation)} signed and anchored`);
    if (r) { onClose(); onDone?.(); navigate(`/portal/authorisations/${r.tarId}`); }
  };

  if (!domain) return null;
  const g = domain.grantForm || {};
  return (
    <Sheet open={open} onClose={onClose} title={g.title || "Grant an accreditation"}
           subtitle={f.asOther ? `As ${f.authorityName || "another body"}, which verifiers do not trust` : `As ${domain.authorityName}, the trust anchor for ${domain.label.toLowerCase()}`}
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button form="grant-form" type="submit">Sign and register</Button></>}>
      <form id="grant-form" onSubmit={submit} className="space-y-5">
        <Field label="Domain">
          {(id) => (
            <Select id={id} value={f.domain} onChange={(e) => {
              const d = available.find((x) => x.name === e.target.value);
              setF((s) => ({ ...s, domain: d.name, basis: d.defaultBasis, scope: [], validTo: validToFor(d) }));
            }}>
              {available.map((d) => <option key={d.name} value={d.name}>{d.label}</option>)}
            </Select>
          )}
        </Field>
        <AuthorityKindNote kind={domain.authorityKind} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={`${cap(domain.nouns.issuer)} name`} className="sm:col-span-2">
            {(id) => (
              <Input id={id} required value={f.subjectName} list="known-issuers"
                     placeholder={g.subjectPlaceholder}
                     onChange={(e) => {
                       const v = e.target.value;
                       const known = issuers.find((i) => i.name === v);
                       setF((s) => ({ ...s, subjectName: v, subjectId: known ? known.id : s.idTouched ? s.subjectId : slugify(v) }));
                     }} />
            )}
          </Field>
          <datalist id="known-issuers">{issuers.map((i) => <option key={i.id} value={i.name} />)}</datalist>
          <Field label={`${cap(domain.nouns.issuer)} id`} hint="Stable identifier, also used for its signing key.">
            {(id) => <Input id={id} required pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,63}" value={f.subjectId}
                            onChange={(e) => setF((s) => ({ ...s, subjectId: e.target.value, idTouched: true }))} className="font-mono text-[13px]" />}
          </Field>
          <Field label={g.referenceLabel || "Reference"}>
            {(id) => <Input id={id} required value={f.reference} onChange={set("reference")} placeholder={g.referencePlaceholder} />}
          </Field>
        </div>
        <Field label="Basis">{(id) => <Input id={id} value={f.basis} onChange={set("basis")} />}</Field>
        <Field label={`${cap(domain.nouns.authorised)} ${domain.nouns.scope}s`} hint={g.scopeHint}>
          {(id) => <TagInput id={id} value={f.scope} onChange={set("scope")} placeholder={g.scopePlaceholder} />}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={g.validFromLabel || "Valid from"} hint={g.validFromHint}>{(id) => <Input id={id} type="date" required value={f.validFrom} onChange={set("validFrom")} />}</Field>
          <Field label="Valid to" hint={g.validToHint}>{(id) => <Input id={id} type="date" required value={f.validTo} onChange={set("validTo")} />}</Field>
        </div>
        <Field label="Note" optional>{(id) => <Input id={id} value={f.note} onChange={set("note")} />}</Field>
        <EffectiveTime value={f.effectiveFrom} onChange={set("effectiveFrom")} />
        {!fixedAuthority && (
          <div className="rounded-lg ring-1 ring-inset ring-slate-200">
            <label className="flex cursor-pointer items-center gap-3 px-3 py-2.5 text-[13px] text-slate-600">
              <input type="checkbox" checked={f.asOther} onChange={(e) => setF((s) => ({ ...s, asOther: e.target.checked }))} className="size-4 accent-brand-700" />
              Grant as a different, untrusted body <Badge tone="amber">testing</Badge>
            </label>
            {f.asOther && (
              <div className="grid gap-3 px-3 pb-3 sm:grid-cols-2">
                <Input required placeholder="Body id, e.g. fake-dak" value={f.authorityId} onChange={set("authorityId")} />
                <Input required placeholder="Body name" value={f.authorityName} onChange={set("authorityName")} />
                <p className="text-xs text-slate-500 sm:col-span-2">Verifiers do not pin this body's key, so its credentials fail "{checkLabel(domain, "accredited_issuer")}".</p>
              </div>
            )}
          </div>
        )}
      </form>
    </Sheet>
  );
}

// --- accreditation / registration lifecycle --------------------------------------------------------------------
const transitions = (a) => ({
  "extend-scope": { title: "Extend the scope", icon: PlusCircle, tone: "brand", button: "Extend", label: "Extending the scope", done: "Scope extended" },
  "reduce-scope": { title: "Reduce the scope", icon: MinusCircle, tone: "amber", button: "Remove selected", variant: "danger-solid", label: "Reducing the scope", done: "Scope reduced" },
  suspend: { title: `Suspend the ${a}`, icon: CirclePause, tone: "amber", button: "Suspend", variant: "danger-solid", label: "Suspending", done: `${cap(a)} suspended` },
  reinstate: { title: `Reinstate the ${a}`, icon: CirclePlay, tone: "green", button: "Reinstate", variant: "success", label: "Reinstating", done: `${cap(a)} reinstated` },
  renew: { title: `Renew the ${a}`, icon: RefreshCw, tone: "brand", button: "Renew", label: "Renewing", done: `${cap(a)} renewed` },
  withdraw: { title: `Withdraw the ${a}`, icon: Ban, tone: "red", button: "Withdraw for good", variant: "danger-solid", label: "Withdrawing", done: `${cap(a)} withdrawn` },
});

export function TransitionDialog({ action, onClose, tar, data, domain, onDone }) {
  const run = useAction();
  const a = domain?.nouns?.authorisation || "accreditation";
  const cfg = transitions(a)[action];
  const [items, setItems] = useState([]);
  const [note, setNote] = useState("");
  const [validTo, setValidTo] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  useEffect(() => {
    if (action) { setItems([]); setNote(""); setEffectiveFrom(""); setValidTo(data ? addYears(data.validTo, 4) : ""); }
  }, [action, data]);
  if (!cfg) return <Dialog open={false} onClose={onClose} />;

  const submit = async (e) => {
    e.preventDefault();
    const body = { note: note || undefined, effectiveFrom: utcIso(effectiveFrom) };
    if (action === "extend-scope" || action === "reduce-scope") body.items = items;
    if (action === "renew") body.validTo = validTo;
    const r = await run(cfg.label, () => actions.transition(tar, action, body), (res) => `${cfg.done}: version ${res.version} anchored`);
    if (r) { onClose(); onDone?.(); }
  };
  const disabled = (action === "extend-scope" || action === "reduce-scope") && items.length === 0;

  return (
    <Dialog open={!!action} onClose={onClose} title={cfg.title} icon={cfg.icon} tone={cfg.tone}
            footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button>
                      <Button form="transition-form" type="submit" variant={cfg.variant || "primary"} disabled={disabled}>{cfg.button}</Button></>}>
      <form id="transition-form" onSubmit={submit} className="space-y-4">
        {action === "suspend" && (
          <p>{cap(domain.nouns.credential)}s dated before the suspension stay valid, with a notice. Anything registered after it fails, whatever date it claims.</p>
        )}
        {action === "withdraw" && <Callout tone="red" icon={ShieldAlert}>A withdrawn {a} cannot be reinstated or changed. Grant a new one instead.
          {domain.name === "employment" && " Certificates issued before the withdrawal stay valid, with a notice: workers keep their proof when a company closes."}</Callout>}
        {action === "extend-scope" && (
          <Field label={`${cap(domain.nouns.scope)}s to add`}>{(id) => <TagInput id={id} value={items} onChange={setItems} placeholder="Type and press Enter" />}</Field>
        )}
        {action === "reduce-scope" && (
          <div className="space-y-1.5">
            <p className="text-[13px] font-medium text-slate-700">Remove from the scope</p>
            <div className="max-h-56 space-y-1 overflow-y-auto rounded-lg p-1 ring-1 ring-inset ring-slate-200">
              {data.scope.map((s) => (
                <label key={s} className={cx("flex cursor-pointer items-center gap-3 rounded-md px-2.5 py-2 font-mono text-[13px] transition", items.includes(s) ? "bg-amber-50 text-amber-900" : "hover:bg-slate-50")}>
                  <input type="checkbox" className="size-4 accent-amber-600" checked={items.includes(s)}
                         onChange={(e) => setItems(e.target.checked ? [...items, s] : items.filter((x) => x !== s))} />
                  {s}
                </label>
              ))}
            </div>
          </div>
        )}
        {action === "renew" && (
          <Field label="New valid-to date" hint={`Currently valid to ${data.validTo}.`}>{(id) => <Input id={id} type="date" required value={validTo} onChange={(e) => setValidTo(e.target.value)} />}</Field>
        )}
        <Field label={action === "suspend" || action === "withdraw" ? "Reason" : "Note"} optional>
          {(id) => <Input id={id} value={note} onChange={(e) => setNote(e.target.value)}
                          placeholder={action === "suspend" ? (domain.name === "employment" ? "e.g. business activity suspended by the owner" : "e.g. open major nonconformity")
                            : action === "reinstate" ? "e.g. corrective actions accepted" : action === "withdraw" && domain.name === "employment" ? "e.g. company dissolved" : ""} />}
        </Field>
        <EffectiveTime value={effectiveFrom} onChange={setEffectiveFrom} />
      </form>
    </Dialog>
  );
}

// --- qualify a signer ----------------------------------------------------------------------------------------------
export function QualifySheet({ open, onClose, issuer, authorisations, domain, onDone }) {
  const run = useAction();
  const options = authorisations.filter((a) => a.domain === domain?.name);
  const [f, setF] = useState({});
  useEffect(() => {
    if (open) setF({ authorisationTarId: options[0]?.tarId || "", holderName: "", qualificationId: "", methods: [] });
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const scope = options.find((a) => a.tarId === f.authorisationTarId)?.latest?.data?.scope || [];
  if (!domain) return null;

  const submit = async (e) => {
    e.preventDefault();
    const r = await run(`Qualifying the ${domain.nouns.signer}`, () => actions.qualify(domain.name, {
      issuerId: issuer.id, authorisationTarId: f.authorisationTarId, holderName: f.holderName.trim(),
      methods: f.methods, qualificationId: f.qualificationId.trim() || undefined,
    }), (res) => `${cap(domain.nouns.signer)} ${res.data.qualificationId} qualified`);
    if (r) { onClose(); onDone?.(); }
  };
  return (
    <Sheet open={open} onClose={onClose} title={`Qualify a ${domain.nouns.signer}`}
           subtitle={`${issuer.name} authorises a ${domain.nouns.signer} for listed methods. Only a salted hash of the name goes on-chain.`}
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button form="qualify-form" type="submit" disabled={!f.methods?.length}>Sign and register</Button></>}>
      <form id="qualify-form" onSubmit={submit} className="space-y-5">
        <Field label={`Under ${domain.nouns.authorisation}`}>
          {(id) => (
            <Select id={id} required value={f.authorisationTarId} onChange={(e) => setF({ ...f, authorisationTarId: e.target.value, methods: [] })}>
              {options.map((a) => <option key={a.tarId} value={a.tarId}>{a.latest?.data?.reference} ({a.latest?.data?.status})</option>)}
            </Select>
          )}
        </Field>
        <Field label="Full name" badge={<Badge tone="slate"><Lock className="size-3" /> off-chain</Badge>}>
          {(id) => <Input id={id} required value={f.holderName || ""} onChange={(e) => setF({ ...f, holderName: e.target.value })} />}
        </Field>
        <Field label="Qualification id" optional hint="Leave empty to generate one.">
          {(id) => <Input id={id} value={f.qualificationId || ""} onChange={(e) => setF({ ...f, qualificationId: e.target.value })} placeholder="TQ-…" />}
        </Field>
        <Field label="Authorised methods" hint={`Pick from the ${domain.nouns.authorised} scope, or type another one.`}>
          {(id) => <TagInput id={id} value={f.methods || []} onChange={(m) => setF({ ...f, methods: m })} placeholder="EN 12390-3:2019" />}
        </Field>
        {scope.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {scope.map((s) => {
              const on = f.methods?.includes(s);
              return (
                <button type="button" key={s} onClick={() => setF({ ...f, methods: on ? f.methods.filter((x) => x !== s) : [...(f.methods || []), s] })}
                        className={cx("rounded-md px-2 py-1 font-mono text-xs ring-1 ring-inset transition",
                          on ? "bg-brand-700 text-white ring-brand-700" : "bg-white text-slate-600 ring-slate-200 hover:ring-brand-300")}>
                  {on ? "✓ " : "+ "}{s}
                </button>
              );
            })}
          </div>
        )}
      </form>
    </Sheet>
  );
}

// --- issue a credential --------------------------------------------------------------------------------------------------
export function IssueSheet({ open, onClose, issuer, authorisations, qualifications, domains, onDone }) {
  const navigate = useNavigate();
  const run = useAction();
  const [authTar, setAuthTar] = useState("");
  const [signer, setSigner] = useState("");
  const [fields, setFields] = useState({});
  const auth = authorisations.find((a) => a.tarId === authTar) || authorisations[0];
  const domain = domains.find((d) => d.name === auth?.domain);
  const register = useRegisterCheck({ enabled: open && !!domain?.signupAuthority,
                                      number: auth?.latest?.data?.reference, ...fields });
  const signers = useMemo(() => qualifications.filter((q) => q.domain === domain?.name), [qualifications, domain]);

  useEffect(() => {
    if (!open) return;
    const first = authorisations.find((a) => a.latest?.data?.status === "active") || authorisations[0];
    setAuthTar(first?.tarId || "");
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!open || !domain) return;
    setFields(Object.fromEntries(domain.formFields.map((f) => [f.name, f.kind === "date" && f.required ? todayIso() : ""])));
    const active = signers.find((q) => q.latest?.data?.status === "active");
    setSigner(active?.tarId || signers[0]?.tarId || "");
  }, [open, domain?.name]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!domain) return null;
  const status = auth?.latest?.data?.status;
  const submit = async (e) => {
    e.preventDefault();
    const clean = Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, typeof v === "string" ? v.trim() : v]).filter(([, v]) => v !== ""));
    const r = await run(`Issuing the ${domain.nouns.credential}`, () => actions.issue(domain.name, {
      issuerId: issuer.id, authorisationTarId: auth.tarId, signerTarId: domain.qualificationType ? signer || undefined : undefined, fields: clean,
    }), `${cap(domain.nouns.credential)} issued and anchored`);
    if (r) { onClose(); onDone?.(); navigate(`/portal/credentials/${r.tarId}`); }
  };

  return (
    <Sheet open={open} onClose={onClose} title={`Issue a ${domain.nouns.credential}`} width="max-w-2xl"
           subtitle="Signed with the issuer's key and anchored as its own TAR. The QR code and PDF follow."
           footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button form="issue-form" type="submit" disabled={register?.result === "busy"}>{register?.result === "conflict" ? "Sign anyway" : "Sign and register"}</Button></>}>
      <form id="issue-form" onSubmit={submit} className="space-y-5">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={`Under ${domain.nouns.authorisation}`}>
            {(id) => (
              <Select id={id} value={auth?.tarId} onChange={(e) => setAuthTar(e.target.value)}>
                {authorisations.map((a) => <option key={a.tarId} value={a.tarId}>{a.latest?.data?.reference} · {a.domain} ({a.latest?.data?.status})</option>)}
              </Select>
            )}
          </Field>
          {domain.qualificationType && (
            <Field label={`Signed by ${domain.nouns.signer}`}>
              {(id) => (
                <Select id={id} value={signer} onChange={(e) => setSigner(e.target.value)}>
                  {signers.length === 0 && <option value="">No {domain.nouns.signer} qualified yet</option>}
                  {signers.map((q) => <option key={q.tarId} value={q.tarId}>{q.latest?.data?.qualificationId}{q.holderName ? ` – ${q.holderName}` : ""} ({q.latest?.data?.status})</option>)}
                </Select>
              )}
            </Field>
          )}
        </div>
        {domain.periodFields && (
          <Callout tone="brand" title="Record the job when it starts">
            Leave the end date empty and add it when the job ends. Each date anchored within {domain.registrationWindowDays} days
            shows as "recorded at the time". A record made years later is still valid, but marked "recorded afterwards":
            its dates rest on the {domain.nouns.issuer.toLowerCase()}'s word.
          </Callout>
        )}
        {status && status !== "active" && (
          <Callout tone="amber" title={`This ${domain.nouns.authorisation} is ${status}`}>
            ScopeCheck does not block issuing. Verification will decide, and a {domain.nouns.credential} registered now will fail.
          </Callout>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          {domain.formFields.map((f) => (
            <Field key={f.name} label={f.label} optional={!f.required} className={f.kind === "textarea" ? "sm:col-span-2" : ""}
                   badge={f.private && <Badge tone="slate"><Lock className="size-3" /> off-chain</Badge>}
                   hint={f.name === domain.scopeField
                     ? (domain.periodFields ? `Must be ${domain.nouns.authorised} for the whole ${domain.nouns.period}.` : `Must be in the ${domain.nouns.authorised} scope on the ${domain.nouns.date}.`)
                     : !f.required && f.kind === "date" ? f.hint : undefined}>
              {(id) => f.kind === "textarea"
                ? <Textarea id={id} required={f.required} rows={2} value={fields[f.name] || ""} onChange={(e) => setFields({ ...fields, [f.name]: e.target.value })} />
                : <Input id={id} type={f.kind === "date" ? "date" : "text"} required={f.required} value={fields[f.name] || ""}
                         list={f.name === domain.scopeField ? "scope-items" : undefined}
                         placeholder={!f.private ? f.hint.replaceAll("'", "") : ""}
                         onChange={(e) => setFields({ ...fields, [f.name]: e.target.value })} />}
            </Field>
          ))}
          <datalist id="scope-items">{(auth?.latest?.data?.scope || []).map((s) => <option key={s} value={s} />)}</datalist>
        </div>
        <RegisterCheck check={register} />
      </form>
    </Sheet>
  );
}

// --- end a period (employment) --------------------------------------------------------------------------------------------
export function EndPeriodDialog({ open, onClose, tar, domain, data, onDone }) {
  const run = useAction();
  const [end, setEnd] = useState("");
  useEffect(() => { if (open) setEnd(todayIso()); }, [open]);
  if (!domain?.periodFields) return null;
  const [startField] = domain.periodFields;
  const late = end && (Date.parse(todayIso()) - Date.parse(end)) / 86400000 > domain.registrationWindowDays;
  const submit = async (e) => {
    e.preventDefault();
    const r = await run(`Recording the end of the ${domain.nouns.period}`, () => actions.endPeriod(tar, { endDate: end }),
                        "End date anchored on-chain");
    if (r) { onClose(); onDone?.(); }
  };
  return (
    <Dialog open={open} onClose={onClose} title={`Record the end of the ${domain.nouns.period}`} icon={CalendarCheck}
            footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button form="end-form" type="submit">Sign and register</Button></>}>
      <form id="end-form" onSubmit={submit} className="space-y-4">
        <p>Adds a new version with the end date, issued today. The QR code and PDF move to the new version; the old QR code still
          verifies and points to it.</p>
        <Field label="Last day of work">
          {(id) => <Input id={id} type="date" required min={data?.[startField]} max={todayIso()} value={end} onChange={(e) => setEnd(e.target.value)} />}
        </Field>
        {late && <Callout tone="amber" title="Later than the window">This end date is more than {domain.registrationWindowDays} days ago, so it will show as "recorded afterwards".</Callout>}
      </form>
    </Dialog>
  );
}

// --- revoke -----------------------------------------------------------------------------------------------------------------
export function RevokeDialog({ open, onClose, tar, noun, onDone }) {
  const run = useAction();
  const [reason, setReason] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  useEffect(() => { if (open) { setReason(""); setEffectiveFrom(""); } }, [open]);
  const submit = async (e) => {
    e.preventDefault();
    const r = await run(`Revoking the ${noun}`, () => actions.revoke(tar, { reason, effectiveFrom: utcIso(effectiveFrom) }), "Revocation anchored on-chain");
    if (r) { onClose(); onDone?.(); }
  };
  return (
    <Dialog open={open} onClose={onClose} title={`Revoke this ${noun}?`} icon={Ban} tone="red"
            footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button form="revoke-form" type="submit" variant="danger-solid">Revoke</Button></>}>
      <form id="revoke-form" onSubmit={submit} className="space-y-4">
        <p>A revocation is a new version of the same record. The original stays on-chain and the printed QR code shows the revocation.</p>
        <Field label="Reason">{(id) => <Input id={id} required value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. sample mix-up" />}</Field>
        <EffectiveTime value={effectiveFrom} onChange={setEffectiveFrom} />
      </form>
    </Dialog>
  );
}

export function RevokeQualificationDialog({ qualification, onClose, onDone }) {
  const run = useAction();
  const [note, setNote] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    const r = await run("Revoking the qualification", () => actions.changeQualification(qualification.tarId, "revoke", { note: note || undefined }), "Qualification revoked");
    if (r) { onClose(); onDone?.(); }
  };
  return (
    <Dialog open={!!qualification} onClose={onClose} title={`Revoke ${qualification?.latest?.data?.qualificationId || "qualification"}?`} icon={Ban} tone="red"
            footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button form="rq-form" type="submit" variant="danger-solid">Revoke</Button></>}>
      <form id="rq-form" onSubmit={submit} className="space-y-4">
        <p>Anything this person signs after the revocation fails the "Qualified signer" check.</p>
        <Field label="Reason" optional>{(id) => <Input id={id} value={note} onChange={(e) => setNote(e.target.value)} />}</Field>
      </form>
    </Dialog>
  );
}

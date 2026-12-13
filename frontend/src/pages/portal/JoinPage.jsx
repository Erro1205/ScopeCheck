import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Building2, Check, KeyRound, Mail, Search } from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { usePortal } from "../../components/PortalLayout.jsx";
import { Badge, Button, Callout, Card, CardHeader, EmptyState, Field, Input, Skeleton } from "../../components/ui.jsx";
import { actions, portal } from "../../lib/api.js";
import { day } from "../../lib/format.js";
import { useAction } from "../../lib/hooks.jsx";

const month = (value) => value
  ? new Date(`${value}-01T00:00:00Z`).toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }) : "not stated";

/** Search results for `text`, a moment after the last key press. Older answers never replace newer ones. */
function useSearch(text) {
  const q = text.trim();
  const [state, setState] = useState({ q: "", data: null, error: null });
  useEffect(() => {
    if (q.length < 3) return undefined;
    let alive = true;
    const t = setTimeout(() => {
      portal.searchEmployers(q).then((data) => alive && setState({ q, data, error: null }))
        .catch((error) => alive && setState({ q, data: null, error }));
    }, 350);
    return () => { alive = false; clearTimeout(t); };
  }, [q]);
  if (q.length < 3) return { idle: true };
  return state.q === q ? state : { loading: true };
}

function Details({ b }) {
  const rows = [
    ["Business number", b.number], ["Status", b.status === "Regjistruar" ? "Open (Regjistruar)" : b.closed ? `${b.status}, closed ${day(b.closed)}` : b.status],
    ["Registered", month(b.registered)], ["Main activity", b.activityCode ? `${b.activityCode} ${b.activity || ""}` : "not listed"],
    ["Source", b.demo ? "Made-up demo register" : `ARBK public data of ${day(b.fileDate)}`],
  ];
  return (
    <dl className="grid gap-x-6 gap-y-2.5 text-sm sm:grid-cols-[max-content_1fr]">
      {rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd className="font-medium text-slate-900">{v}</dd></div>)}
    </dl>
  );
}

export default function JoinPage() {
  const navigate = useNavigate();
  const run = useAction();
  const { reload } = usePortal();
  const [text, setText] = useState("");
  const [picked, setPicked] = useState(null);
  const [sent, setSent] = useState(null);
  const [code, setCode] = useState("");
  const search = useSearch(text);
  useEffect(() => { document.title = "Register your business – ScopeCheck"; }, []);

  const pick = (b) => { setPicked(b); setSent(null); setCode(""); };
  const sendCode = async () => {
    const r = await run("Preparing your code", () => actions.sendCode(picked.number));
    if (r) { setSent(r); setCode(""); }
  };
  const submit = async (e) => {
    e.preventDefault();
    const r = await run("Registering your business", () => actions.signUp({ session: sent.session, code }), "Business registered and anchored");
    if (r) { reload(); navigate(`/portal/issuers/${r.issuerId}`); }
  };

  return (
    <div className="max-w-3xl">
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/portal" }, { label: "Register your business" }]}
        eyebrow="Work experience"
        title="Register your business"
        subtitle="Find your business in the register, confirm it's yours, and start issuing work-experience certificates."
      />

      <Card className="mb-6">
        <CardHeader icon={Search} title="1. Find your business" subtitle="Type its name or business number. To try it out, search for “demo”." />
        <div className="p-5">
          <Field label="Business name or number">
            {(id) => <Input id={id} autoFocus autoComplete="off" value={text} placeholder="e.g. Dardania Web Studio"
                            onChange={(e) => { setText(e.target.value); pick(null); }} />}
          </Field>
          {!picked && (
            <div className="mt-4" aria-live="polite">
              {search.loading && <Skeleton className="h-24" />}
              {search.error && <Callout tone="red" title="The search didn't work">{search.error.message}</Callout>}
              {search.data?.businesses.length === 0 && (
                <EmptyState icon={Building2} title="No business found"
                            text={search.data.file ? "Check the spelling, or try the business number." : "Only demo businesses can be found: ARBK's file is not imported here."} />
              )}
              {search.data?.businesses.length > 0 && (
                <ul className="divide-y divide-slate-100 overflow-hidden rounded-lg ring-1 ring-inset ring-slate-200">
                  {search.data.businesses.map((b) => (
                    <li key={b.number}>
                      <button type="button" onClick={() => pick(b)} className="flex w-full items-center gap-4 px-4 py-3 text-left transition hover:bg-slate-50">
                        <span className="min-w-0 flex-1">
                          <span className="block truncate font-medium text-slate-900">{b.name}</span>
                          <span className="block truncate text-[13px] text-slate-500">{b.number}{b.activity ? ` · ${b.activity}` : ""}</span>
                        </span>
                        {b.issuerId ? <Badge tone="brand">On ScopeCheck</Badge>
                          : <Badge tone={b.status === "Regjistruar" && !b.closed ? "green" : "amber"}>{b.status === "Regjistruar" && !b.closed ? "Open" : "Not open"}</Badge>}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          {picked && (
            <div className="mt-5 rounded-xl p-5 ring-1 ring-inset ring-slate-200">
              <div className="mb-4 flex items-start justify-between gap-3">
                <h3 className="text-lg font-semibold text-slate-900">{picked.name}</h3>
                <Button size="sm" variant="ghost" onClick={() => pick(null)}>Change</Button>
              </div>
              <Details b={picked} />
            </div>
          )}
        </div>
      </Card>

      {picked?.issuerId && (
        <Callout tone="brand" title="This business is already on ScopeCheck">
          <Link className="font-medium text-brand-700 hover:underline" to={`/portal/issuers/${picked.issuerId}`}>Open its page</Link> to issue certificates.
        </Callout>
      )}
      {picked?.problem && <Callout tone="amber" title="This business can't be registered here yet">{picked.problem}</Callout>}

      {picked && !picked.issuerId && !picked.problem && (
        <Card>
          <CardHeader icon={KeyRound} title="2. Confirm it's yours" subtitle="Being in the register shows the business exists. The code shows you speak for it." />
          <div className="space-y-5 p-5">
            {!sent && <Button icon={Mail} onClick={sendCode}>Send a code to the business</Button>}
            {sent && (
              <>
                {sent.demoCode && (
                  <Callout tone="brand" icon={Mail} title={`Demo inbox of ${sent.sentTo}`}>
                    Your ScopeCheck code is <span className="font-mono text-base font-semibold tracking-widest">{sent.demoCode}</span>.
                    This business is made up, so no email was sent.
                  </Callout>
                )}
                <form onSubmit={submit} className="space-y-5">
                  <Field label="6-digit code" hint={`Works once, for ${sent.minutes} minutes.`}>
                    {(id) => <Input id={id} required inputMode="numeric" autoComplete="one-time-code" pattern="\s*([0-9]\s*){6}" title="Six digits"
                                    value={code} onChange={(e) => setCode(e.target.value)} className="max-w-40 font-mono tracking-widest" />}
                  </Field>
                  <div className="flex flex-wrap gap-2">
                    <Button type="submit" icon={Check}>Register my business</Button>
                    <Button type="button" variant="secondary" onClick={sendCode}>Send a new code</Button>
                  </div>
                </form>
              </>
            )}
            <p className="text-[13px] text-slate-500">
              ScopeCheck signs this registration with its own key. ARBK has not approved it, and everyone who checks your certificates is told so.
            </p>
          </div>
        </Card>
      )}
    </div>
  );
}

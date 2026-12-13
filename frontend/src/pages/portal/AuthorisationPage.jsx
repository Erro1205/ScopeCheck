import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "motion/react";
import {
  Ban, CirclePause, CirclePlay, FileBadge2, History, ListChecks, MinusCircle, PlusCircle, RefreshCw, ScrollText,
} from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { usePortal } from "../../components/PortalLayout.jsx";
import { TransitionDialog, checkLabel } from "../../components/forms.jsx";
import { Badge, Button, Callout, Card, CardHeader, Chip, CopyButton, EmptyState, Mono, Skeleton, StatusBadge, cx } from "../../components/ui.jsx";
import { portal, verifyPath } from "../../lib/api.js";
import { cap, dateTime, day, EVENT_TEXT } from "../../lib/format.js";
import { useLoad } from "../../lib/hooks.jsx";
import { LoadError } from "../NotFound.jsx";

const DOT = { active: "bg-emerald-500", suspended: "bg-amber-500", withdrawn: "bg-red-500" };

export default function AuthorisationPage() {
  const { tar } = useParams();
  const { reload: reloadPortal } = usePortal();
  const { data, error, reload } = useLoad(() => portal.authorisation(tar), [tar]);
  const [action, setAction] = useState(null);
  useEffect(() => { if (data) document.title = `${data.history.versions.at(-1).data.reference} – ScopeCheck`; }, [data]);

  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <div className="space-y-6"><Skeleton className="h-16 w-2/3" /><div className="grid gap-6 lg:grid-cols-3"><Skeleton className="h-80 lg:col-span-2" /><Skeleton className="h-80" /></div></div>;

  const { history, domain, linked, trusted } = data;
  const latest = history.versions.at(-1);
  const d = latest.data;
  const versions = [...history.versions].sort((a, b) =>
    (b.data.effectiveFrom || b.data.validFrom).localeCompare(a.data.effectiveFrom || a.data.validFrom) || b.version - a.version);
  const withdrawn = d.status === "withdrawn";

  const signup = trusted && d.authority.id === domain.signupAuthority; // its activity and dates come from the register's data
  const buttons = withdrawn ? null : (
    <>
      {d.status === "active"
        ? <Button variant="secondary" icon={CirclePause} onClick={() => setAction("suspend")}>Suspend</Button>
        : <Button variant="success" icon={CirclePlay} onClick={() => setAction("reinstate")}>Reinstate</Button>}
      {!signup && <Button variant="secondary" icon={PlusCircle} onClick={() => setAction("extend-scope")}>Extend</Button>}
      {!signup && <Button variant="secondary" icon={MinusCircle} onClick={() => setAction("reduce-scope")} disabled={!d.scope.length}>Reduce</Button>}
      {!signup && <Button variant="secondary" icon={RefreshCw} onClick={() => setAction("renew")}>Renew</Button>}
      <Button variant="danger" icon={Ban} onClick={() => setAction("withdraw")}>Withdraw</Button>
    </>
  );

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/portal" }, { label: d.authority.name.split(" – ")[0], to: `/portal/authorities/${d.authority.id}` }, { label: d.reference }]}
        eyebrow={`${domain.label} ${domain.nouns.authorisation}`}
        title={d.subject.name}
        badge={<StatusBadge status={d.status} />}
        subtitle={<>{d.reference} · {d.basis} · {d.validTo >= "2090-01-01" ? `since ${day(d.validFrom)}` : `valid ${day(d.validFrom)} to ${day(d.validTo)}`} · <Link className="text-brand-700 hover:underline" to={`/portal/issuers/${d.subject.id}`}>open {domain.nouns.issuer.toLowerCase()} page</Link></>}
      />

      {buttons && <div className="mb-6 flex flex-wrap gap-2">{buttons}</div>}
      {!trusted && <Callout tone="red" className="mb-6" title="Granted by a body verifiers do not trust">Credentials issued under it fail the "{checkLabel(domain, "accredited_issuer")}" check.</Callout>}
      {withdrawn && <Callout tone="red" className="mb-6" title="Withdrawn">This {domain.nouns.authorisation} can no longer change. Grant a new one instead.</Callout>}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader icon={ListChecks} title={`${cap(domain.nouns.authorised)} ${domain.nouns.scope}s`} subtitle={`${d.scope.length} in the current version`} />
            <div className="flex flex-wrap gap-2 p-5">
              {d.scope.length ? d.scope.map((s, i) => (
                <motion.span key={s} initial={{ opacity: 0, scale: 0.9 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: i * 0.03 }}>
                  <Chip className="bg-brand-50 px-2.5 py-1 text-brand-800 ring-1 ring-inset ring-brand-200">{s}</Chip>
                </motion.span>
              )) : <p className="text-sm text-slate-500">The scope is empty.</p>}
            </div>
          </Card>

          <Card>
            <CardHeader icon={History} title="History" subtitle="Each change is a new signed version on the same TAR. Nothing is overwritten." />
            <ol className="relative space-y-6 px-6 py-6">
              <span className="absolute bottom-8 left-[33px] top-8 w-0.5 bg-slate-100" />
              {versions.map((v, i) => (
                <motion.li key={v.version} className="relative flex gap-4" initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.05 }}>
                  <span className={cx("relative z-10 mt-1 size-[18px] shrink-0 rounded-full ring-4 ring-white", DOT[v.data.status] || "bg-slate-400")} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                      <span className="font-semibold text-slate-900">{EVENT_TEXT[v.data.event] || v.data.event}</span>
                      <span className="text-sm text-slate-500">effective {dateTime(v.data.effectiveFrom || v.data.validFrom)}</span>
                      <Badge tone="slate">v{v.version}</Badge>
                      {v.onchainChecksum && v.onchainChecksum !== v.computedChecksum && <Badge tone="red">checksum mismatch</Badge>}
                    </div>
                    {v.data.note && <p className="mt-1 text-sm italic text-slate-600">“{v.data.note}”</p>}
                    <p className="mt-1 text-xs text-slate-400">
                      {v.registeredAt ? `Anchored ${dateTime(v.registeredAt)} · block ${v.blockNumber}` : "Anchoring time not found"} · {v.data.status} · valid to {day(v.data.validTo)}
                    </p>
                  </div>
                </motion.li>
              ))}
            </ol>
          </Card>
        </div>

        <div className="space-y-6">
          <Card>
            <CardHeader icon={ScrollText} title="On-chain record" />
            <dl className="space-y-3 p-5 text-sm">
              <div><dt className="text-slate-500">TAR ID</dt><dd className="flex items-start gap-1"><Mono>{history.tarId}</Mono><CopyButton value={history.tarId} /></dd></div>
              <div><dt className="text-slate-500">Versions</dt><dd className="text-slate-800">{history.versions.length}</dd></div>
              <div><dt className="text-slate-500">Granted by</dt><dd className="text-slate-800">{d.authority.name}</dd></div>
              <div><dt className="text-slate-500">Contract owner</dt><dd><Mono>{history.owner || "unknown"}</Mono></dd></div>
            </dl>
          </Card>

          <Card>
            <CardHeader icon={FileBadge2} title="Issued under it" subtitle={`${linked.length} record(s)`} />
            {linked.length === 0 ? (
              <EmptyState title={`No ${domain.nouns.credential}s yet`} text={`Issue one from the ${domain.nouns.issuer.toLowerCase()} page.`}
                          action={<Button size="sm" variant="secondary" as={Link} to={`/portal/issuers/${d.subject.id}`}>Open {domain.nouns.issuer.toLowerCase()}</Button>} />
            ) : (
              <ul className="divide-y divide-slate-100">
                {linked.map((r) => {
                  const ld = r.latest?.data || {};
                  const isCred = r.kind === "credential";
                  return (
                    <li key={r.tarId} className="flex items-center gap-3 px-5 py-3 text-sm">
                      <div className="min-w-0 flex-1">
                        {isCred
                          ? <Link to={`/portal/credentials/${r.tarId}`} className="font-medium text-slate-900 hover:text-brand-700">{ld.certificateNumber || ld.diplomaNumber || r.label}</Link>
                          : <span className="font-medium text-slate-900">{ld.qualificationId}</span>}
                        <p className="text-xs text-slate-500">{isCred ? cap(domain.nouns.credential) : cap(domain.nouns.signer)}</p>
                      </div>
                      <StatusBadge status={ld.status} />
                      {isCred && <a href={verifyPath(r.tarId)} target="_blank" rel="noopener" className="text-xs font-medium text-brand-700 hover:underline">Verify</a>}
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
      </div>

      <TransitionDialog action={action} onClose={() => setAction(null)} tar={history.tarId} data={d} domain={domain}
                        onDone={() => { reload(); reloadPortal(); }} />
    </>
  );
}

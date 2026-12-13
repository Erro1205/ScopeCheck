import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { animate, motion, useMotionValue, useTransform } from "motion/react";
import {
  ArrowRight, Award, BadgeCheck, Building2, Check, FileBadge2, Plus, ScanLine, ShieldCheck, UserCheck, Users,
} from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { DOMAIN_ICON, KIND_ICON, usePortal } from "../../components/PortalLayout.jsx";
import { GrantSheet } from "../../components/forms.jsx";
import { Badge, Button, Card, CardHeader, EmptyState, Skeleton, StatusBadge, cx } from "../../components/ui.jsx";
import { day } from "../../lib/format.js";

function Count({ value }) {
  const mv = useMotionValue(0);
  const rounded = useTransform(mv, (v) => Math.round(v));
  useEffect(() => { const c = animate(mv, value, { duration: 0.8, ease: "easeOut" }); return c.stop; }, [value, mv]);
  return <motion.span>{rounded}</motion.span>;
}

function Stat({ icon: Icon, label, value, tint, delay }) {
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay }}>
      <Card className="flex items-center gap-4 p-5">
        <div className={cx("grid size-11 place-items-center rounded-xl", tint)}><Icon className="size-5" /></div>
        <div>
          <p className="text-[13px] text-slate-500">{label}</p>
          <p className="text-2xl font-semibold tabular-nums tracking-tight text-slate-900"><Count value={value} /></p>
        </div>
      </Card>
    </motion.div>
  );
}

function GetStarted({ overview, onGrant }) {
  const { stats, issuers } = overview;
  const firstIssuer = issuers[0];
  const steps = [
    { done: stats.authorisations > 0, title: "Grant an accreditation, or register your business", text: "As DAK or KAA, accredit a lab or university for standards or programmes. A business registers itself.",
      action: <Button size="sm" icon={Plus} onClick={onGrant}>Grant</Button> },
    { done: stats.qualifications > 0, title: "Qualify a technician (labs)", text: "The lab authorises a technician for specific methods. Universities skip this step.",
      action: firstIssuer && <Button size="sm" variant="secondary" as={Link} to={`/portal/issuers/${firstIssuer.id}`}>Open issuer</Button> },
    { done: stats.credentials > 0, title: "Issue a certificate or diploma", text: "Fill in the form; it is signed, anchored on-chain, and gets a QR code and PDF.",
      action: firstIssuer && <Button size="sm" variant="secondary" as={Link} to={`/portal/issuers/${firstIssuer.id}`}>Issue</Button> },
    { done: false, title: "Verify it", text: "Open the verify page from the credential, or scan the QR code with a phone.",
      action: <Button size="sm" variant="secondary" as="a" href="/verify" target="_blank">Verify page</Button> },
  ];
  const current = steps.findIndex((s) => !s.done);
  return (
    <Card className="overflow-hidden">
      <div className="relative border-b border-slate-100 bg-gradient-to-br from-brand-950 via-brand-900 to-brand-800 px-6 py-6 text-white">
        <div className="pointer-events-none absolute -right-10 -top-16 size-56 rounded-full bg-brand-500/20 blur-2xl" />
        <p className="text-xs font-semibold uppercase tracking-wider text-brand-200">Get started</p>
        <h2 className="mt-1 text-xl font-semibold">Set up your first chain of trust</h2>
        <p className="mt-1 max-w-2xl text-sm text-brand-100/80">Authority, then issuer, then credential. Every step is signed and anchored as a TAR on-chain.</p>
      </div>
      <ol className="divide-y divide-slate-100">
        {steps.map((s, i) => (
          <motion.li key={s.title} initial={{ opacity: 0, x: -8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.1 + i * 0.06 }}
                     className={cx("flex flex-wrap items-center gap-4 px-6 py-4", i === current && "bg-brand-50/40")}>
            <span className={cx("grid size-8 shrink-0 place-items-center rounded-full text-sm font-semibold",
              s.done ? "bg-emerald-500 text-white" : i === current ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-500")}>
              {s.done ? <Check className="size-4" strokeWidth={3} /> : i + 1}
            </span>
            <div className="min-w-[200px] flex-1">
              <p className={cx("font-medium", s.done ? "text-slate-500 line-through decoration-slate-300" : "text-slate-900")}>{s.title}</p>
              <p className="text-sm text-slate-500">{s.text}</p>
            </div>
            {!s.done && s.action}
          </motion.li>
        ))}
      </ol>
    </Card>
  );
}

export default function Dashboard() {
  const { overview, reload } = usePortal();
  const [grant, setGrant] = useState(false);
  useEffect(() => { document.title = "Dashboard – ScopeCheck"; reload(); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  if (!overview) {
    return (
      <div className="space-y-6">
        <Skeleton className="h-10 w-64" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>
        <Skeleton className="h-72" />
      </div>
    );
  }
  const { stats, authorities, issuers, recent, domains } = overview;
  const domainLabel = Object.fromEntries(domains.map((d) => [d.name, d.label]));
  const showGuide = stats.credentials === 0;

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle="Accreditations, registrations, issuers and the credentials they register. Everything here is anchored on-chain and checkable by anyone."
        actions={<>
          <Button variant="secondary" icon={ScanLine} as="a" href="/verify" target="_blank">Verify</Button>
          <Button variant="secondary" icon={Building2} as={Link} to="/portal/join">Register your business</Button>
          <Button icon={Plus} onClick={() => setGrant(true)}>Grant accreditation</Button>
        </>}
      />

      <div className="mb-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon={Award} label="Accreditations & registrations" value={stats.authorisations} tint="bg-brand-50 text-brand-700" delay={0} />
        <Stat icon={Building2} label="Issuers" value={issuers.length} tint="bg-sky-50 text-sky-700" delay={0.05} />
        <Stat icon={UserCheck} label="Qualified technicians" value={stats.qualifications} tint="bg-violet-50 text-violet-700" delay={0.1} />
        <Stat icon={FileBadge2} label="Credentials" value={stats.credentials} tint="bg-emerald-50 text-emerald-700" delay={0.15} />
      </div>

      {showGuide && <div className="mb-8"><GetStarted overview={overview} onGrant={() => setGrant(true)} /></div>}

      <div className="mb-8 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader icon={ShieldCheck} title="Authorities" subtitle="Each type vouches for something different. Verifiers pin the keys of trusted ones." />
          <ul className="divide-y divide-slate-100">
            {authorities.map((a) => (
              <li key={a.id}>
                <Link to={`/portal/authorities/${a.id}`} className="group flex items-center gap-4 px-5 py-4 transition hover:bg-slate-50">
                  <div className={cx("grid size-10 place-items-center rounded-xl", a.trusted ? "bg-brand-50 text-brand-700" : "bg-red-50 text-red-600")}>
                    {(() => { const Icon = a.trusted ? KIND_ICON[a.kind?.id] || BadgeCheck : Building2; return <Icon className="size-5" />; })()}
                  </div>
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-slate-900">{a.name}</p>
                    <p className="text-[13px] text-slate-500">
                      {a.kind && <span className="font-medium text-slate-700">{a.kind.label}</span>}
                      {a.kind && " · "}<span className="capitalize">{a.domains.map((d) => domainLabel[d] || d).join(", ")}</span>
                    </p>
                  </div>
                  {a.trusted ? <Badge tone="green">Trust anchor</Badge> : <Badge tone="red">Not trusted</Badge>}
                  <ArrowRight className="size-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-600" />
                </Link>
              </li>
            ))}
          </ul>
        </Card>

        <Card>
          <CardHeader icon={Users} title="Issuers" subtitle="Labs, universities and employers holding an accreditation or registration."
                      action={<Button size="sm" variant="secondary" icon={Plus} onClick={() => setGrant(true)}>New</Button>} />
          {issuers.length === 0 ? (
            <EmptyState icon={Building2} title="No issuers yet" text="An issuer appears here once an authority accredits it, or once a business registers itself."
                        action={<Button size="sm" icon={Plus} onClick={() => setGrant(true)}>Grant the first one</Button>} />
          ) : (
            <ul className="divide-y divide-slate-100">
              {issuers.map((i) => {
                const Icon = DOMAIN_ICON[i.domains[0]] || Building2;
                return (
                  <li key={i.id}>
                    <Link to={`/portal/issuers/${i.id}`} className="group flex items-center gap-4 px-5 py-4 transition hover:bg-slate-50">
                      <div className="grid size-10 place-items-center rounded-xl bg-slate-100 text-slate-600"><Icon className="size-5" /></div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate font-medium text-slate-900">{i.name}</p>
                        <p className="font-mono text-[12px] text-slate-500">{i.id}</p>
                      </div>
                      <ArrowRight className="size-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-600" />
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      </div>

      {recent.length > 0 && (
        <Card>
          <CardHeader icon={FileBadge2} title="Latest credentials" action={<Button size="sm" variant="ghost" as={Link} to="/portal/credentials">View all <ArrowRight className="size-3.5" /></Button>} />
          <CredentialRows rows={recent} domainLabel={domainLabel} />
        </Card>
      )}

      <GrantSheet open={grant} onClose={() => setGrant(false)} domains={domains} issuers={issuers} onDone={reload} />
    </>
  );
}

export function CredentialRows({ rows, domainLabel, showIssuer = true }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-slate-100 text-left text-xs font-medium uppercase tracking-wide text-slate-500">
            <th className="px-5 py-3">Credential</th>
            {showIssuer && <th className="px-5 py-3">Issuer</th>}
            <th className="px-5 py-3">Type</th>
            <th className="px-5 py-3">Status</th>
            <th className="px-5 py-3 text-right">Issued</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r, i) => {
            const d = r.latest?.data || {};
            return (
              <motion.tr key={r.tarId} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.02 }} className="group transition hover:bg-slate-50">
                <td className="px-5 py-3.5">
                  <Link to={`/portal/credentials/${r.tarId}`} className="font-medium text-slate-900 group-hover:text-brand-700">
                    {d.certificateNumber || d.diplomaNumber || r.label}
                  </Link>
                  <p className="font-mono text-[12px] text-slate-500">{d.testStandard || d.programmeId}</p>
                </td>
                {showIssuer && <td className="px-5 py-3.5 text-slate-600">{d.issuer?.name || r.issuerName || r.issuerId}</td>}
                <td className="px-5 py-3.5 text-slate-600">{domainLabel?.[r.domain] || r.domain}</td>
                <td className="px-5 py-3.5"><StatusBadge status={d.status} /></td>
                <td className="whitespace-nowrap px-5 py-3.5 text-right text-slate-500">{day(d.testDate || d.awardDate || r.createdAt)}</td>
              </motion.tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "motion/react";
import { Award, BadgeCheck, KeyRound, Plus, ShieldAlert } from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { usePortal } from "../../components/PortalLayout.jsx";
import { AuthorityKindNote, GrantSheet, checkLabel } from "../../components/forms.jsx";
import { Badge, Button, Callout, Card, CardHeader, Chip, EmptyState, Mono, Skeleton, StatusBadge } from "../../components/ui.jsx";
import { portal } from "../../lib/api.js";
import { cap, day } from "../../lib/format.js";
import { useLoad } from "../../lib/hooks.jsx";
import { LoadError } from "../NotFound.jsx";

export default function AuthorityPage() {
  const { id } = useParams();
  const { overview, reload: reloadPortal } = usePortal();
  const { data, error, reload } = useLoad(() => portal.authority(id), [id]);
  const [grant, setGrant] = useState(false);
  useEffect(() => { if (data) document.title = `${data.authority.name} – ScopeCheck`; }, [data]);

  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <div className="space-y-6"><Skeleton className="h-16 w-2/3" /><Skeleton className="h-64" /></div>;
  const { authority, authorisations, domains } = data;
  const main = domains[0];
  const a = main?.nouns?.authorisation || "accreditation";
  // ScopeCheck's own register check grants nothing by hand: employers sign themselves up.
  const signup = authority.trusted && authority.id === main?.signupAuthority;
  const grantLabel = main?.grantForm?.title || "Grant accreditation";
  const farFuture = (d) => d >= "2090-01-01";

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/portal" }, { label: "Authorities" }]}
        eyebrow={authority.kind?.label || "Authority"}
        title={authority.name}
        badge={authority.trusted ? <Badge tone="green"><BadgeCheck className="size-3.5" /> Trust anchor</Badge> : <Badge tone="red">Not trusted</Badge>}
        actions={signup ? <Button icon={Plus} as={Link} to="/portal/join">Register your business</Button>
          : <Button icon={Plus} onClick={() => setGrant(true)}>{grantLabel}</Button>}
      />
      <AuthorityKindNote kind={authority.kind} className="mb-4" />

      {authority.trusted ? (
        <Card className="mb-6 flex flex-wrap items-center gap-4 p-5">
          <div className="grid size-10 place-items-center rounded-xl bg-brand-50 text-brand-700"><KeyRound className="size-5" /></div>
          <div className="min-w-0 flex-1">
            <p className="text-sm font-medium text-slate-900">Verifiers pin this body's signing key</p>
            <p className="text-[13px] text-slate-500">Key thumbprint <Mono>{authority.keyId}</Mono></p>
          </div>
        </Card>
      ) : (
        <Callout tone="red" icon={ShieldAlert} title="Verifiers do not trust this body" className="mb-6">
          Its key is not a pinned trust anchor, so anything it grants fails the "{checkLabel(main, "accredited_issuer")}" check. Use it to test a self-made {a}.
        </Callout>
      )}

      <Card>
        <CardHeader icon={Award} title={`${cap(a)}s granted`} subtitle={`${authorisations.length} in total`} />
        {authorisations.length === 0 ? (
          <EmptyState icon={Award} title={`No ${a}s yet`} text={signup ? "Employers appear here once they register and confirm the business is theirs." : `Grant one to make a ${(main?.nouns?.issuer || "issuer").toLowerCase()} an issuer.`}
                      action={signup ? null : <Button icon={Plus} onClick={() => setGrant(true)}>{grantLabel}</Button>} />
        ) : (
          <ul className="divide-y divide-slate-100">
            {authorisations.map((r, i) => {
              const d = r.latest?.data || {};
              return (
                <motion.li key={r.tarId} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }}>
                  <Link to={`/portal/authorisations/${r.tarId}`} className="flex flex-wrap items-center gap-x-6 gap-y-2 px-5 py-4 transition hover:bg-slate-50">
                    <div className="min-w-[220px] flex-1">
                      <p className="font-medium text-slate-900">{d.subject?.name || r.subjectName}</p>
                      <p className="text-[13px] text-slate-500">{d.reference} · v{r.latest?.version} · {farFuture(d.validTo || "") ? `since ${day(d.validFrom)}` : `valid to ${day(d.validTo)}`}</p>
                    </div>
                    <div className="hidden max-w-sm flex-wrap gap-1 md:flex">
                      {(d.scope || []).slice(0, 3).map((s) => <Chip key={s}>{s}</Chip>)}
                      {(d.scope || []).length > 3 && <Chip>+{d.scope.length - 3}</Chip>}
                    </div>
                    <StatusBadge status={d.status} />
                  </Link>
                </motion.li>
              );
            })}
          </ul>
        )}
      </Card>

      <GrantSheet open={grant} onClose={() => setGrant(false)} domains={domains} authority={authority}
                  issuers={overview?.issuers || []} onDone={() => { reload(); reloadPortal(); }} />
    </>
  );
}

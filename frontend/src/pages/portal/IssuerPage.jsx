import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "motion/react";
import { Award, Ban, FilePlus2, FileBadge2, Lock, UserCheck, UserPlus } from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { usePortal } from "../../components/PortalLayout.jsx";
import { IssueSheet, QualifySheet, RevokeQualificationDialog } from "../../components/forms.jsx";
import { Button, Card, CardHeader, Chip, EmptyState, Skeleton, StatusBadge } from "../../components/ui.jsx";
import { portal } from "../../lib/api.js";
import { cap, day } from "../../lib/format.js";
import { useLoad } from "../../lib/hooks.jsx";
import { LoadError } from "../NotFound.jsx";
import { CredentialRows } from "./Dashboard.jsx";

export default function IssuerPage() {
  const { id } = useParams();
  const { reload: reloadPortal } = usePortal();
  const { data, error, reload } = useLoad(() => portal.issuer(id), [id]);
  const [issue, setIssue] = useState(false);
  const [qualify, setQualify] = useState(false);
  const [revokeQ, setRevokeQ] = useState(null);
  useEffect(() => { if (data) document.title = `${data.issuer.name} – ScopeCheck`; }, [data]);

  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <div className="space-y-6"><Skeleton className="h-16 w-2/3" /><Skeleton className="h-40" /><Skeleton className="h-64" /></div>;

  const { issuer, domains, authorisations, qualifications, credentials } = data;
  const signerDomain = domains.find((d) => d.qualificationType);
  const main = domains[0];
  const after = () => { reload(); reloadPortal(); };
  const domainLabel = Object.fromEntries(domains.map((d) => [d.name, d.label]));

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/portal" }, { label: "Issuers" }]}
        eyebrow={domains.map((d) => d.label).join(" · ")}
        title={issuer.name}
        subtitle={<>Issuer id <span className="font-mono text-[13px]">{issuer.id}</span>. ScopeCheck never blocks issuing: verification decides whether a {main.nouns.credential} was within the {main.nouns.authorisation} on its {main.periodFields ? main.nouns.period : "date"}.</>}
        actions={<>
          {signerDomain && <Button variant="secondary" icon={UserPlus} onClick={() => setQualify(true)}>Qualify {signerDomain.nouns.signer}</Button>}
          <Button icon={FilePlus2} onClick={() => setIssue(true)}>Issue {main.nouns.credential}</Button>
        </>}
      />

      <div className="mb-6 grid gap-4 md:grid-cols-2">
        {authorisations.map((r, i) => {
          const d = r.latest?.data || {};
          return (
            <motion.div key={r.tarId} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}>
              <Link to={`/portal/authorisations/${r.tarId}`}>
                <Card className="group h-full p-5 transition hover:-translate-y-0.5 hover:shadow-lift">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <div className="grid size-10 place-items-center rounded-xl bg-brand-50 text-brand-700"><Award className="size-5" /></div>
                      <div>
                        <p className="font-semibold text-slate-900 group-hover:text-brand-700">{d.reference}</p>
                        <p className="text-[13px] text-slate-500">{d.authority?.name}</p>
                      </div>
                    </div>
                    <StatusBadge status={d.status} />
                  </div>
                  <p className="mt-3 text-[13px] text-slate-500">{d.validTo >= "2090-01-01" ? `Since ${day(d.validFrom)}` : `Valid ${day(d.validFrom)} – ${day(d.validTo)}`} · {d.basis}</p>
                  <div className="mt-3 flex flex-wrap gap-1">{(d.scope || []).map((s) => <Chip key={s}>{s}</Chip>)}</div>
                </Card>
              </Link>
            </motion.div>
          );
        })}
      </div>

      <div className={signerDomain ? "grid gap-6 lg:grid-cols-3" : ""}>
        <Card className={signerDomain ? "lg:col-span-2" : ""}>
          <CardHeader icon={FileBadge2} title={`${cap(main.nouns.credential)}s issued`} subtitle={`${credentials.length} in total`}
                      action={credentials.length > 0 && <Button size="sm" icon={FilePlus2} onClick={() => setIssue(true)}>Issue</Button>} />
          {credentials.length === 0 ? (
            <EmptyState icon={FileBadge2} title={`No ${main.nouns.credential}s yet`}
                        text={signerDomain && qualifications.length === 0 ? `Qualify a ${signerDomain.nouns.signer} first, then issue.` : "Each one gets a TAR, a QR code and a PDF."}
                        action={signerDomain && qualifications.length === 0
                          ? <Button icon={UserPlus} onClick={() => setQualify(true)}>Qualify {signerDomain.nouns.signer}</Button>
                          : <Button icon={FilePlus2} onClick={() => setIssue(true)}>Issue {main.nouns.credential}</Button>} />
          ) : (
            <CredentialRows rows={credentials} domainLabel={domainLabel} showIssuer={false} />
          )}
        </Card>

        {signerDomain && (
          <Card>
            <CardHeader icon={UserCheck} title={`${cap(signerDomain.nouns.signer)}s`} subtitle="Pseudonymous on-chain; names stay here."
                        action={<Button size="sm" variant="secondary" icon={UserPlus} onClick={() => setQualify(true)}>Add</Button>} />
            {qualifications.length === 0 ? (
              <EmptyState icon={UserCheck} title="Nobody qualified yet" text={`${cap(signerDomain.nouns.credential)}s need a qualified ${signerDomain.nouns.signer}.`} />
            ) : (
              <ul className="divide-y divide-slate-100">
                {qualifications.map((q) => {
                  const qd = q.latest?.data || {};
                  return (
                    <li key={q.tarId} className="px-5 py-4">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-slate-900">{qd.qualificationId}</span>
                        <StatusBadge status={qd.status} />
                        {qd.status === "active" && (
                          <button onClick={() => setRevokeQ(q)} className="ml-auto rounded-md p-1 text-slate-400 transition hover:bg-red-50 hover:text-red-600" title="Revoke">
                            <Ban className="size-4" />
                          </button>
                        )}
                      </div>
                      {q.holderName && <p className="mt-0.5 flex items-center gap-1 text-[13px] text-slate-500"><Lock className="size-3" /> {q.holderName}</p>}
                      <div className="mt-2 flex flex-wrap gap-1">{(qd.scope || []).map((s) => <Chip key={s}>{s}</Chip>)}</div>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        )}
      </div>

      <IssueSheet open={issue} onClose={() => setIssue(false)} issuer={issuer} authorisations={authorisations}
                  qualifications={qualifications} domains={domains} onDone={after} />
      {signerDomain && (
        <QualifySheet open={qualify} onClose={() => setQualify(false)} issuer={issuer} authorisations={authorisations}
                      domain={signerDomain} onDone={after} />
      )}
      <RevokeQualificationDialog qualification={revokeQ} onClose={() => setRevokeQ(null)} onDone={after} />
    </>
  );
}


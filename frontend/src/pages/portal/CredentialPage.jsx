import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { motion } from "motion/react";
import { Ban, CalendarCheck, Download, ExternalLink, FileText, History, QrCode, ScrollText } from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { usePortal } from "../../components/PortalLayout.jsx";
import { EndPeriodDialog, RevokeDialog } from "../../components/forms.jsx";
import { RegisterCheck, useRegisterCheck } from "../../components/RegisterCheck.jsx";
import { Badge, Button, Callout, Card, CardHeader, CopyButton, Mono, Skeleton, StatusBadge } from "../../components/ui.jsx";
import { pdfUrl, portal } from "../../lib/api.js";
import { cap, dateTime, EVENT_TEXT } from "../../lib/format.js";
import { useLoad } from "../../lib/hooks.jsx";
import { LoadError } from "../NotFound.jsx";

export default function CredentialPage() {
  const { tar } = useParams();
  const { reload: reloadPortal } = usePortal();
  const { data, error, reload } = useLoad(() => portal.credential(tar), [tar]);
  const [revoke, setRevoke] = useState(false);
  const [ending, setEnding] = useState(false);
  useEffect(() => { if (data) document.title = `${data.description.title} – ScopeCheck`; }, [data]);

  const job = data?.history.versions.at(-1).data;
  const register = useRegisterCheck({ enabled: !!data?.domain.signupAuthority,
                                      number: data?.issuerReference, startDate: job?.startDate, endDate: job?.endDate,
                                      issueDate: job?.issueDate, activityCode: job?.activityCode });

  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <div className="space-y-6"><Skeleton className="h-16 w-2/3" /><div className="grid gap-6 lg:grid-cols-3"><Skeleton className="h-96 lg:col-span-2" /><Skeleton className="h-96" /></div></div>;

  const { history, domain, description, verifyUrl, qrSvg, issuedVersion } = data;
  const latest = history.versions.at(-1);
  const d = latest.data;
  const issued = history.versions.find((v) => v.version === issuedVersion) || history.versions[0];
  const number = d.certificateNumber || d.diplomaNumber;
  const verifyLink = new URL(verifyUrl);
  const localVerify = `/verify${verifyLink.search}`;
  const open = domain.periodFields && !d[domain.periodFields[1]] && d.status !== "revoked";

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/portal" }, { label: d.issuer.name, to: `/portal/issuers/${d.issuer.id}` }, { label: number }]}
        eyebrow={`${domain.label} · ${description.title}`}
        title={number}
        badge={<StatusBadge status={d.status} />}
        subtitle={<>Issued by {d.issuer.name} under <Link className="text-brand-700 hover:underline" to={`/portal/authorisations/${d.authorisation}`}>its {domain.nouns.authorisation}</Link>.</>}
        actions={<>
          <Button variant="secondary" icon={ExternalLink} as="a" href={localVerify} target="_blank" rel="noopener">Verify</Button>
          <Button icon={Download} as="a" href={pdfUrl(history.tarId)} target="_blank" rel="noopener">Download PDF</Button>
        </>}
      />

      {d.status === "revoked" && (
        <Callout tone="red" icon={Ban} className="mb-6" title="Revoked">
          {d.revocation?.reason || "Revoked by the issuer"}. The printed QR code still opens the verify page, which shows the revocation.
        </Callout>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card>
            <CardHeader icon={FileText} title={cap(domain.nouns.credential)} subtitle="What is signed and anchored (private fields stay in this portal)." />
            <dl className="grid gap-x-8 gap-y-4 p-6 text-sm sm:grid-cols-2">
              {description.rows.map(([k, v], i) => (
                <motion.div key={k} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }}>
                  <dt className="text-slate-500">{k}</dt>
                  <dd className="mt-0.5 font-medium text-slate-900">{v}</dd>
                </motion.div>
              ))}
            </dl>
          </Card>

          <RegisterCheck check={register} />

          <Card>
            <CardHeader icon={ScrollText} title="On-chain record" />
            <dl className="grid gap-4 p-6 text-sm sm:grid-cols-2">
              <div className="sm:col-span-2"><dt className="text-slate-500">TAR ID</dt><dd className="flex items-start gap-1"><Mono>{history.tarId}</Mono><CopyButton value={history.tarId} /></dd></div>
              <div><dt className="text-slate-500">Printed version</dt><dd className="text-slate-800">{issuedVersion} of {history.versions.length}</dd></div>
              <div><dt className="text-slate-500">Anchored</dt><dd className="text-slate-800">{issued.registeredAt ? `${dateTime(issued.registeredAt)}, block ${issued.blockNumber}` : "–"}</dd></div>
              <div className="sm:col-span-2"><dt className="text-slate-500">Checksum (SHA-256 of the canonical JSON)</dt><dd><Mono>{issued.registryChecksum}</Mono></dd></div>
            </dl>
          </Card>

          <Card>
            <CardHeader icon={History} title="Versions" />
            <ul className="divide-y divide-slate-100">
              {[...history.versions].reverse().map((v) => (
                <li key={v.version} className="flex flex-wrap items-center gap-3 px-6 py-3.5 text-sm">
                  <Badge tone="slate">v{v.version}</Badge>
                  <span className="font-medium text-slate-900">{EVENT_TEXT[v.data.status === "revoked" ? "revocation" : v.data.event] || cap(v.data.status)}</span>
                  {v.data.revocation?.reason && <span className="text-slate-500">“{v.data.revocation.reason}”</span>}
                  <span className="ml-auto text-xs text-slate-400">{v.registeredAt ? dateTime(v.registeredAt) : ""}</span>
                </li>
              ))}
            </ul>
          </Card>

          {open && (
            <Card className="flex flex-wrap items-center gap-4 border-brand-200 bg-brand-50/40 p-5">
              <div className="min-w-[200px] flex-1">
                <p className="font-medium text-slate-900">Still employed? Record the end when the job ends</p>
                <p className="text-sm text-slate-500">Anchor the last day within {domain.registrationWindowDays} days of it, so it shows as "recorded at the time".</p>
              </div>
              <Button icon={CalendarCheck} onClick={() => setEnding(true)}>Record the end</Button>
            </Card>
          )}

          {d.status !== "revoked" && (
            <Card className="flex flex-wrap items-center gap-4 p-5">
              <div className="min-w-[200px] flex-1">
                <p className="font-medium text-slate-900">Revoke this {domain.nouns.credential}</p>
                <p className="text-sm text-slate-500">Adds a revocation version. The original stays on-chain.</p>
              </div>
              <Button variant="danger" icon={Ban} onClick={() => setRevoke(true)}>Revoke</Button>
            </Card>
          )}
        </div>

        <div>
          <Card className="sticky top-6 overflow-hidden">
            <CardHeader icon={QrCode} title="QR code" subtitle="Printed on the PDF. Opens the verify page." />
            <motion.div initial={{ opacity: 0, scale: 0.95 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.1 }}
                        className="mx-auto w-56 p-6 [&_svg]:h-auto [&_svg]:w-full" dangerouslySetInnerHTML={{ __html: qrSvg }} />
            <div className="space-y-3 border-t border-slate-100 bg-slate-50/60 p-5">
              <div className="flex items-start gap-1"><Mono className="text-[11px]">{verifyUrl}</Mono><CopyButton value={verifyUrl} label="Copy link" /></div>
              <p className="text-xs text-slate-500">The link carries the record id, the printed version and the start of its checksum, so a reprint of an old version is caught.</p>
              <Button variant="secondary" className="w-full" icon={ExternalLink} as="a" href={localVerify} target="_blank" rel="noopener">Open verify page</Button>
            </div>
          </Card>
        </div>
      </div>

      <EndPeriodDialog open={ending} onClose={() => setEnding(false)} tar={history.tarId} domain={domain} data={d}
                       onDone={() => { reload(); reloadPortal(); }} />
      <RevokeDialog open={revoke} onClose={() => setRevoke(false)} tar={history.tarId} noun={domain.nouns.credential}
                    onDone={() => { reload(); reloadPortal(); }} />
    </>
  );
}

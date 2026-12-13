import { useEffect, useMemo, useState } from "react";
import { FileBadge2, Search } from "lucide-react";
import PageHeader from "../../components/PageHeader.jsx";
import { Card, EmptyState, Input, Select, Skeleton } from "../../components/ui.jsx";
import { portal } from "../../lib/api.js";
import { useLoad } from "../../lib/hooks.jsx";
import { LoadError } from "../NotFound.jsx";
import { CredentialRows } from "./Dashboard.jsx";

export default function CredentialsPage() {
  const { data, error, reload } = useLoad(() => portal.credentials(), []);
  const [q, setQ] = useState("");
  const [domain, setDomain] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => { document.title = "Credentials – ScopeCheck"; }, []);

  const rows = useMemo(() => {
    if (!data) return [];
    const needle = q.trim().toLowerCase();
    return data.credentials.filter((r) => {
      const d = r.latest?.data || {};
      if (domain && r.domain !== domain) return false;
      if (status && d.status !== status) return false;
      if (!needle) return true;
      return [r.label, r.tarId, r.issuerName, d.certificateNumber, d.diplomaNumber, d.testStandard, d.programmeId, d.programmeName]
        .some((v) => v && String(v).toLowerCase().includes(needle));
    });
  }, [data, q, domain, status]);

  if (error) return <LoadError error={error} onRetry={reload} />;
  const domainLabel = Object.fromEntries((data?.domains || []).map((d) => [d.name, d.label]));
  return (
    <>
      <PageHeader title="Credentials" subtitle="Every certificate and diploma registered through this portal." />
      <Card>
        <div className="flex flex-wrap gap-3 border-b border-slate-100 p-4">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search number, standard, programme, issuer, TAR…" className="pl-9" />
          </div>
          <Select value={domain} onChange={(e) => setDomain(e.target.value)} className="w-auto">
            <option value="">All types</option>
            {(data?.domains || []).map((d) => <option key={d.name} value={d.name}>{d.label}</option>)}
          </Select>
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-auto">
            <option value="">Any status</option>
            <option value="issued">Issued</option>
            <option value="revoked">Revoked</option>
          </Select>
        </div>
        {!data ? (
          <div className="space-y-2 p-5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
        ) : rows.length === 0 ? (
          <EmptyState icon={FileBadge2} title={data.credentials.length ? "Nothing matches" : "No credentials yet"}
                      text={data.credentials.length ? "Try another search or filter." : "Issue one from an issuer's page."} />
        ) : (
          <CredentialRows rows={rows} domainLabel={domainLabel} />
        )}
      </Card>
    </>
  );
}

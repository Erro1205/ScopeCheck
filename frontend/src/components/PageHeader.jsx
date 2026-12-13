import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";

export default function PageHeader({ crumbs = [], eyebrow, title, badge, subtitle, actions }) {
  return (
    <div className="mb-8">
      {crumbs.length > 0 && (
        <nav className="mb-3 flex flex-wrap items-center gap-1 text-[13px] text-slate-500">
          {crumbs.map((c, i) => (
            <span key={i} className="flex items-center gap-1">
              {i > 0 && <ChevronRight className="size-3.5 text-slate-300" />}
              {c.to ? <Link to={c.to} className="transition hover:text-brand-700">{c.label}</Link> : <span className="text-slate-700">{c.label}</span>}
            </span>
          ))}
        </nav>
      )}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          {eyebrow && <p className="mb-1 text-xs font-semibold uppercase tracking-wider text-brand-600">{eyebrow}</p>}
          <h1 className="flex flex-wrap items-center gap-3 text-2xl font-semibold tracking-tight text-slate-900 sm:text-[28px]">
            {title} {badge}
          </h1>
          {subtitle && <p className="mt-1.5 max-w-3xl text-[15px] text-slate-500">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

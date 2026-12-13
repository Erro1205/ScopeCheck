import { createContext, useContext, useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "motion/react";
import {
  Award, Briefcase, Building2, FileBadge2, FlaskConical, GraduationCap, Landmark, LayoutDashboard, Menu, ScanLine,
  ShieldCheck, Store, UserCheck, X,
} from "lucide-react";
import { portal, api } from "../lib/api.js";
import { useLoad } from "../lib/hooks.jsx";
import { cx } from "./ui.jsx";
import Logo from "./Logo.jsx";

const PortalCtx = createContext(null);
/** { overview, reload } shared by all portal pages, so the sidebar stays in step after actions. */
export const usePortal = () => useContext(PortalCtx);

export const DOMAIN_ICON = { labs: FlaskConical, academia: GraduationCap, employment: Briefcase };
/** One icon per type of authority (app/core/authority.py). */
export const KIND_ICON = { "accreditation-body": ShieldCheck, "quality-assurance-agency": Award, "business-registry": Landmark,
  "public-register-check": UserCheck };

function Health() {
  const [h, setH] = useState(null);
  useEffect(() => {
    let alive = true;
    const tick = () => api("/api/health").then((r) => alive && setH(r)).catch(() => alive && setH({ registry: false, chain: false }));
    tick();
    const t = setInterval(tick, 15000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  const ok = h && h.registry && h.chain;
  return (
    <div className="rounded-xl bg-white/5 p-3 text-xs text-brand-100/80 ring-1 ring-white/10">
      <div className="flex items-center gap-2">
        <span className="relative flex size-2">
          {ok && <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400 opacity-60" />}
          <span className={cx("relative inline-flex size-2 rounded-full", h == null ? "bg-slate-400" : ok ? "bg-emerald-400" : "bg-red-400")} />
        </span>
        <span className="font-medium text-white">{h == null ? "Connecting…" : ok ? "Chain and Registry online" : "Backend unreachable"}</span>
      </div>
      {h && h.chainId && (
        <p className="mt-1 pl-4">Chain {h.chainId} · {h.queue?.completed ?? 0} anchored this session</p>
      )}
    </div>
  );
}

function NavItem({ to, icon: Icon, children, end, badge }) {
  return (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) => cx(
        "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
        isActive ? "text-white" : "text-brand-100/70 hover:bg-white/5 hover:text-white",
      )}
    >
      {({ isActive }) => (
        <>
          {isActive && (
            <motion.span layoutId="nav-active" className="absolute inset-0 rounded-lg bg-white/10 ring-1 ring-white/10"
                         transition={{ type: "spring", stiffness: 500, damping: 40 }} />
          )}
          <Icon className="relative size-4 shrink-0" />
          <span className="relative truncate">{children}</span>
          {badge != null && <span className="relative ml-auto rounded-md bg-white/10 px-1.5 text-[11px] tabular-nums">{badge}</span>}
        </>
      )}
    </NavLink>
  );
}

function Sidebar({ overview, onNavigate }) {
  const authorities = overview?.authorities || [];
  const issuers = overview?.issuers || [];
  return (
    <div className="flex h-full flex-col bg-brand-950 bg-[radial-gradient(ellipse_at_top_left,rgba(99,102,241,0.25),transparent_60%)] px-3 py-5" onClick={onNavigate}>
      <Link to="/portal" className="mb-7 px-3"><Logo light /></Link>
      <nav className="scrollbar-thin flex-1 space-y-6 overflow-y-auto">
        <div className="space-y-0.5">
          <NavItem to="/portal" icon={LayoutDashboard} end>Dashboard</NavItem>
          <NavItem to="/portal/credentials" icon={FileBadge2} badge={overview?.stats.credentials}>Credentials</NavItem>
          <NavItem to="/portal/join" icon={Store}>Register your business</NavItem>
          <a href="/verify" target="_blank" rel="noopener"
             className="flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-brand-100/70 transition hover:bg-white/5 hover:text-white">
            <ScanLine className="size-4" /> Verify page <span className="ml-auto text-[11px] opacity-60">↗</span>
          </a>
        </div>
        <div>
          <p className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-brand-200/50">Authorities</p>
          <div className="space-y-0.5">
            {authorities.map((a) => (
              <NavItem key={a.id} to={`/portal/authorities/${a.id}`} icon={a.trusted ? KIND_ICON[a.kind?.id] || ShieldCheck : Building2}>
                {a.name.split(" – ")[0].split(" (")[0]}
              </NavItem>
            ))}
          </div>
        </div>
        <div>
          <p className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-brand-200/50">Issuers</p>
          <div className="space-y-0.5">
            {issuers.length === 0 && <p className="px-3 py-1 text-xs text-brand-100/50">None yet: an authority grants an accreditation or registration first.</p>}
            {issuers.map((i) => (
              <NavItem key={i.id} to={`/portal/issuers/${i.id}`} icon={DOMAIN_ICON[i.domains[0]] || Building2}>{i.name}</NavItem>
            ))}
          </div>
        </div>
      </nav>
      <div className="mt-4"><Health /></div>
    </div>
  );
}

export default function PortalLayout() {
  const location = useLocation();
  const { data: overview, reload } = useLoad(() => portal.overview(), []);
  const [menu, setMenu] = useState(false);
  useEffect(() => { setMenu(false); window.scrollTo({ top: 0 }); }, [location.pathname]);

  return (
    <PortalCtx.Provider value={{ overview, reload }}>
      <div className="min-h-screen lg:pl-72">
        {/* desktop sidebar */}
        <aside className="fixed inset-y-0 left-0 z-30 hidden w-72 lg:block"><Sidebar overview={overview} /></aside>

        {/* mobile top bar + drawer */}
        <div className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-200 bg-white/80 px-4 backdrop-blur lg:hidden">
          <Link to="/portal"><Logo /></Link>
          <button onClick={() => setMenu(true)} className="rounded-lg p-2 text-slate-600 hover:bg-slate-100" aria-label="Open menu">
            <Menu className="size-5" />
          </button>
        </div>
        <AnimatePresence>
          {menu && (
            <div className="fixed inset-0 z-50 lg:hidden">
              <motion.div className="absolute inset-0 bg-slate-950/50" onClick={() => setMenu(false)}
                          initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
              <motion.aside className="absolute inset-y-0 left-0 w-72" initial={{ x: "-100%" }} animate={{ x: 0 }} exit={{ x: "-100%" }}
                            transition={{ type: "spring", stiffness: 380, damping: 38 }}>
                <button onClick={() => setMenu(false)} className="absolute right-3 top-4 z-10 rounded-lg p-1.5 text-white/70 hover:bg-white/10" aria-label="Close menu">
                  <X className="size-5" />
                </button>
                <Sidebar overview={overview} />
              </motion.aside>
            </div>
          )}
        </AnimatePresence>

        <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6 lg:px-10 lg:py-10">
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }}
              transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            >
              <Outlet />
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </PortalCtx.Provider>
  );
}

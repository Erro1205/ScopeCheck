import { createContext, forwardRef, useCallback, useContext, useEffect, useId, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Check, Copy, Info, Loader2, X, AlertTriangle, CheckCircle2, XCircle } from "lucide-react";

export const cx = (...c) => c.filter(Boolean).join(" ");

// --- buttons ------------------------------------------------------------------------------------------
const VARIANTS = {
  primary: "bg-brand-700 text-white hover:bg-brand-800 shadow-sm shadow-brand-900/20",
  secondary: "bg-white text-slate-800 ring-1 ring-inset ring-slate-200 hover:bg-slate-50 hover:ring-slate-300",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
  danger: "bg-white text-red-700 ring-1 ring-inset ring-red-200 hover:bg-red-50",
  "danger-solid": "bg-red-600 text-white hover:bg-red-700 shadow-sm",
  success: "bg-emerald-600 text-white hover:bg-emerald-700 shadow-sm",
};
const SIZES = { sm: "h-8 px-3 text-[13px] gap-1.5", md: "h-10 px-4 text-sm gap-2", lg: "h-12 px-5 text-[15px] gap-2" };

export const Button = forwardRef(function Button(
  { as: As = "button", variant = "primary", size = "md", loading, icon: Icon, className, children, ...props }, ref,
) {
  return (
    <As
      ref={ref}
      className={cx(
        "inline-flex select-none items-center justify-center whitespace-nowrap rounded-lg font-medium transition-all duration-150",
        "active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50",
        VARIANTS[variant], SIZES[size], className,
      )}
      disabled={As === "button" ? props.disabled || loading : undefined}
      {...props}
    >
      {loading ? <Loader2 className="size-4 animate-spin" /> : Icon ? <Icon className="size-4" /> : null}
      {children}
    </As>
  );
});

// --- surfaces ---------------------------------------------------------------------------------------
export function Card({ className, children, ...props }) {
  return (
    <div className={cx("rounded-2xl border border-slate-200/80 bg-white shadow-card", className)} {...props}>
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, action, icon: Icon }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-slate-100 px-5 py-4">
      <div className="flex min-w-0 items-start gap-3">
        {Icon && (
          <div className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-lg bg-brand-50 text-brand-700">
            <Icon className="size-4" />
          </div>
        )}
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold text-slate-900">{title}</h3>
          {subtitle && <p className="mt-0.5 text-[13px] text-slate-500">{subtitle}</p>}
        </div>
      </div>
      {action}
    </div>
  );
}

// --- badges ---------------------------------------------------------------------------------------------
const TONES = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  amber: "bg-amber-50 text-amber-800 ring-amber-600/25",
  red: "bg-red-50 text-red-700 ring-red-600/20",
  slate: "bg-slate-100 text-slate-600 ring-slate-500/20",
  brand: "bg-brand-50 text-brand-700 ring-brand-600/20",
};
export function Badge({ tone = "slate", dot, className, children }) {
  return (
    <span className={cx("inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset", TONES[tone], className)}>
      {dot && <span className="size-1.5 rounded-full bg-current" />}
      {children}
    </span>
  );
}

const STATUS_TONE = { active: "green", issued: "green", suspended: "amber", withdrawn: "red", revoked: "red" };
export function StatusBadge({ status }) {
  return <Badge tone={STATUS_TONE[status] || "slate"} dot className="capitalize">{status || "unknown"}</Badge>;
}

export function Chip({ children, className }) {
  return (
    <span className={cx("inline-flex items-center rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[12px] text-slate-700", className)}>
      {children}
    </span>
  );
}

// --- form fields --------------------------------------------------------------------------------------------
export function Field({ label, hint, error, optional, badge, children, className }) {
  const id = useId();
  return (
    <div className={cx("space-y-1.5", className)}>
      {label && (
        <label htmlFor={id} className="flex items-center gap-2 text-[13px] font-medium text-slate-700">
          {label}
          {optional && <span className="font-normal text-slate-400">optional</span>}
          {badge}
        </label>
      )}
      {typeof children === "function" ? children(id) : children}
      {error ? <p className="text-xs text-red-600">{error}</p> : hint ? <p className="text-xs text-slate-500">{hint}</p> : null}
    </div>
  );
}

const inputBase =
  "block w-full rounded-lg border-0 bg-white px-3 text-sm text-slate-900 shadow-sm ring-1 ring-inset ring-slate-200 " +
  "placeholder:text-slate-400 transition focus:outline-none focus:ring-2 focus:ring-brand-500 disabled:bg-slate-50";

export const Input = forwardRef(function Input({ className, ...props }, ref) {
  return <input ref={ref} className={cx(inputBase, "h-10", className)} {...props} />;
});
export const Textarea = forwardRef(function Textarea({ className, ...props }, ref) {
  return <textarea ref={ref} className={cx(inputBase, "py-2.5", className)} rows={3} {...props} />;
});
export const Select = forwardRef(function Select({ className, children, ...props }, ref) {
  return (
    <select ref={ref} className={cx(inputBase, "h-10 pr-8", className)} {...props}>
      {children}
    </select>
  );
});

/** Type a value and press Enter (or comma) to add it as a chip. */
export function TagInput({ value, onChange, placeholder, id }) {
  const [draft, setDraft] = useState("");
  const add = (raw) => {
    const items = raw.split(/[\n,;]/).map((s) => s.trim()).filter(Boolean);
    if (!items.length) return;
    onChange([...value, ...items.filter((i) => !value.includes(i))]);
    setDraft("");
  };
  return (
    <div className={cx(inputBase, "flex min-h-10 flex-wrap items-center gap-1.5 px-2 py-1.5 focus-within:ring-2 focus-within:ring-brand-500")}>
      <AnimatePresence initial={false}>
        {value.map((v) => (
          <motion.span
            key={v}
            layout
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.8 }}
            className="inline-flex items-center gap-1 rounded-md bg-brand-50 py-0.5 pl-2 pr-1 font-mono text-xs text-brand-800 ring-1 ring-inset ring-brand-200"
          >
            {v}
            <button type="button" onClick={() => onChange(value.filter((x) => x !== v))}
                    className="rounded p-0.5 hover:bg-brand-100" aria-label={`Remove ${v}`}>
              <X className="size-3" />
            </button>
          </motion.span>
        ))}
      </AnimatePresence>
      <input
        id={id}
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); }
          if (e.key === "Backspace" && !draft && value.length) onChange(value.slice(0, -1));
        }}
        onBlur={() => add(draft)}
        onPaste={(e) => { const t = e.clipboardData.getData("text"); if (/[\n,;]/.test(t)) { e.preventDefault(); add(t); } }}
        placeholder={value.length ? "" : placeholder}
        className="min-w-[10rem] flex-1 border-0 bg-transparent px-1 py-1 text-sm outline-none placeholder:text-slate-400"
      />
    </div>
  );
}

// --- small things -------------------------------------------------------------------------------------------
export function Spinner({ className }) {
  return <Loader2 className={cx("size-5 animate-spin text-brand-600", className)} />;
}

export function Skeleton({ className }) {
  return <div className={cx("animate-pulse rounded-lg bg-slate-200/70", className)} />;
}

export function CopyButton({ value, label = "Copy", className }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        await navigator.clipboard.writeText(value);
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
      className={cx("inline-flex items-center gap-1 rounded-md px-1.5 py-1 text-xs text-slate-500 transition hover:bg-slate-100 hover:text-slate-800", className)}
      title={label}
    >
      {done ? <Check className="size-3.5 text-emerald-600" /> : <Copy className="size-3.5" />}
      <span className="sr-only">{label}</span>
    </button>
  );
}

export function Mono({ children, className }) {
  return <span className={cx("break-all font-mono text-[12px] text-slate-600", className)}>{children}</span>;
}

export function EmptyState({ icon: Icon = Info, title, text, action, className }) {
  return (
    <div className={cx("flex flex-col items-center justify-center px-6 py-12 text-center", className)}>
      <div className="mb-4 grid size-12 place-items-center rounded-2xl bg-brand-50 text-brand-600 ring-8 ring-brand-50/50">
        <Icon className="size-5" />
      </div>
      <h4 className="text-[15px] font-semibold text-slate-900">{title}</h4>
      {text && <p className="mt-1 max-w-sm text-sm text-slate-500">{text}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Callout({ tone = "brand", icon: Icon = Info, title, children, className }) {
  const tones = {
    brand: "bg-brand-50/70 text-brand-900 ring-brand-200",
    amber: "bg-amber-50 text-amber-900 ring-amber-200",
    red: "bg-red-50 text-red-900 ring-red-200",
    green: "bg-emerald-50 text-emerald-900 ring-emerald-200",
  };
  return (
    <div className={cx("flex gap-3 rounded-xl p-3.5 text-sm ring-1 ring-inset", tones[tone], className)}>
      <Icon className="mt-0.5 size-4 shrink-0 opacity-80" />
      <div>
        {title && <p className="font-semibold">{title}</p>}
        <div className="opacity-90">{children}</div>
      </div>
    </div>
  );
}

// --- overlays: sheet and dialog ---------------------------------------------------------------------------------
function useEscape(open, onClose) {
  useEffect(() => {
    if (!open) return;
    const h = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", h); document.body.style.overflow = prev; };
  }, [open, onClose]);
}

/** Side panel for longer forms. */
export function Sheet({ open, onClose, title, subtitle, children, footer, width = "max-w-xl" }) {
  useEscape(open, onClose);
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50">
          <motion.div className="absolute inset-0 bg-slate-950/40 backdrop-blur-[2px]" onClick={onClose}
                      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
          <motion.aside
            role="dialog" aria-modal="true" aria-label={title}
            className={cx("absolute inset-y-0 right-0 flex w-full flex-col bg-white shadow-2xl", width)}
            initial={{ x: "100%" }} animate={{ x: 0 }} exit={{ x: "100%" }}
            transition={{ type: "spring", stiffness: 380, damping: 38 }}
          >
            <header className="flex items-start justify-between gap-4 border-b border-slate-100 px-6 py-5">
              <div>
                <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
                {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
              </div>
              <button onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="Close">
                <X className="size-5" />
              </button>
            </header>
            <div className="scrollbar-thin flex-1 overflow-y-auto px-6 py-6">{children}</div>
            {footer && <footer className="flex justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-6 py-4">{footer}</footer>}
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  );
}

/** Centered dialog for short actions and confirmations. */
export function Dialog({ open, onClose, title, children, footer, tone = "brand", icon: Icon }) {
  useEscape(open, onClose);
  const ring = { brand: "bg-brand-50 text-brand-700", red: "bg-red-50 text-red-600", amber: "bg-amber-50 text-amber-700", green: "bg-emerald-50 text-emerald-700" }[tone];
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 grid place-items-center p-4">
          <motion.div className="absolute inset-0 bg-slate-950/40 backdrop-blur-[2px]" onClick={onClose}
                      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
          <motion.div
            role="dialog" aria-modal="true" aria-label={title}
            className="relative w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-2xl"
            initial={{ opacity: 0, scale: 0.95, y: 8 }} animate={{ opacity: 1, scale: 1, y: 0 }} exit={{ opacity: 0, scale: 0.97, y: 4 }}
            transition={{ type: "spring", stiffness: 420, damping: 32 }}
          >
            <div className="px-6 pb-2 pt-6">
              <div className="flex items-start gap-4">
                {Icon && <div className={cx("grid size-10 shrink-0 place-items-center rounded-full", ring)}><Icon className="size-5" /></div>}
                <div className="min-w-0 flex-1">
                  <h2 className="text-base font-semibold text-slate-900">{title}</h2>
                  <div className="mt-3 space-y-4 text-sm text-slate-600">{children}</div>
                </div>
              </div>
            </div>
            {footer && <div className="mt-4 flex justify-end gap-2 border-t border-slate-100 bg-slate-50/60 px-6 py-4">{footer}</div>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}

// --- toasts ------------------------------------------------------------------------------------------------------
const ToastCtx = createContext(null);

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);
  const push = useCallback((tone, title, text) => {
    const id = Math.random().toString(36).slice(2);
    setToasts((t) => [...t, { id, tone, title, text }]);
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), tone === "error" ? 8000 : 4500);
  }, []);
  const api = useRef({
    success: (title, text) => push("success", title, text),
    error: (title, text) => push("error", title, text),
  });
  return (
    <ToastCtx.Provider value={api.current}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2">
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id} layout
              initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, x: 40 }}
              className="pointer-events-auto flex gap-3 rounded-xl bg-white p-4 shadow-lift ring-1 ring-slate-200"
            >
              {t.tone === "success"
                ? <CheckCircle2 className="size-5 shrink-0 text-emerald-600" />
                : <XCircle className="size-5 shrink-0 text-red-600" />}
              <div className="min-w-0 text-sm">
                <p className="font-semibold text-slate-900">{t.title}</p>
                {t.text && <p className="mt-0.5 break-words text-slate-600">{t.text}</p>}
              </div>
              <button onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="ml-auto self-start text-slate-400 hover:text-slate-700">
                <X className="size-4" />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

// --- on-chain progress overlay -----------------------------------------------------------------------------------
const STEPS = ["Signing the record with the issuer's key", "Registering the TAR with the Registry", "Waiting for the block on-chain"];

export function AnchoringOverlay({ open, label }) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (!open) { setStep(0); return; }
    const t1 = setTimeout(() => setStep(1), 500);
    const t2 = setTimeout(() => setStep(2), 1800);
    return () => { clearTimeout(t1); clearTimeout(t2); };
  }, [open]);
  return (
    <AnimatePresence>
      {open && (
        <motion.div className="fixed inset-0 z-[70] grid place-items-center bg-slate-950/50 p-4 backdrop-blur-sm"
                    initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
          <motion.div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl"
                      initial={{ scale: 0.94, y: 10 }} animate={{ scale: 1, y: 0 }} exit={{ scale: 0.96 }}>
            <div className="relative mx-auto mb-5 grid size-14 place-items-center">
              <motion.span className="absolute inset-0 rounded-full bg-brand-100"
                           animate={{ scale: [1, 1.35, 1], opacity: [0.8, 0, 0.8] }} transition={{ duration: 1.8, repeat: Infinity }} />
              <span className="relative grid size-14 place-items-center rounded-full bg-brand-700 text-white">
                <Loader2 className="size-6 animate-spin" />
              </span>
            </div>
            <p className="text-center text-base font-semibold text-slate-900">{label || "Anchoring on-chain"}</p>
            <ul className="mt-5 space-y-2.5">
              {STEPS.map((s, i) => (
                <li key={s} className="flex items-center gap-3 text-sm">
                  <span className={cx("grid size-5 place-items-center rounded-full transition-colors duration-300",
                    i < step ? "bg-emerald-500 text-white" : i === step ? "bg-brand-100 text-brand-700" : "bg-slate-100 text-slate-400")}>
                    {i < step ? <Check className="size-3" /> : i === step ? <Loader2 className="size-3 animate-spin" /> : <span className="size-1.5 rounded-full bg-current" />}
                  </span>
                  <span className={i <= step ? "text-slate-800" : "text-slate-400"}>{s}</span>
                </li>
              ))}
            </ul>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export { AlertTriangle };

import { cx } from "./ui.jsx";

export default function Logo({ light, className }) {
  return (
    <span className={cx("inline-flex items-center gap-2.5", className)}>
      <span className={cx("grid size-8 place-items-center rounded-lg shadow-sm", light ? "bg-white text-brand-800" : "bg-brand-700 text-white")}>
        <svg viewBox="0 0 24 24" className="size-[18px]" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round">
          <path d="M5.5 12.5l4 4L18.5 7.5" />
        </svg>
      </span>
      <span className={cx("text-[17px] font-semibold tracking-tight", light ? "text-white" : "text-slate-900")}>
        Scope<span className={light ? "text-brand-300" : "text-brand-600"}>Check</span>
      </span>
    </span>
  );
}

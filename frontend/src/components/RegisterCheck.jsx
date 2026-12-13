import { useEffect, useState } from "react";
import { Check, HelpCircle, Info, X } from "lucide-react";
import { Callout, cx } from "./ui.jsx";
import { portal } from "../lib/api.js";
import { humanDate } from "../lib/engine.js";

const VIEW = {
  ok: { tone: "green", title: "The business register agrees with this job", icon: Check, dot: "bg-emerald-500" },
  unknown: { tone: "amber", title: "No contradiction, but the register can't confirm everything", icon: HelpCircle, dot: "bg-amber-500" },
  conflict: { tone: "red", title: "The business register contradicts this job", icon: X, dot: "bg-red-500" },
  unchecked: { tone: "brand", title: "Employer not checked against the register", icon: Info },
};

/**
 * Compare a job with the business register whenever its details change. Advisory: it never
 * blocks issuing and never changes the six checks. Returns null until there is enough to check.
 */
export function useRegisterCheck({ enabled, number, startDate, endDate, issueDate, activityCode }) {
  const key = enabled && number && startDate && issueDate && activityCode?.trim()
    ? JSON.stringify({ number, startDate, endDate: endDate || null, issueDate, activityCode: activityCode.trim() }) : "";
  const [state, setState] = useState({ key: "", result: null });
  useEffect(() => {
    if (!key) return undefined;
    let alive = true;
    const t = setTimeout(() => {
      portal.checkEmployer(JSON.parse(key))
        .then((result) => alive && setState({ key, result }))
        .catch((e) => alive && setState({ key, result: { result: "unchecked", reason: `Couldn't check: ${e.message}`, findings: [] } }));
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [key]);
  if (!key) return null;
  return state.key === key ? state.result : { result: "busy" };
}

export function RegisterCheck({ check }) {
  if (!check) return null;
  if (check.result === "busy") return <p className="text-sm text-slate-500" role="status">Checking the employer against the business register…</p>;
  const v = VIEW[check.result];
  return (
    <div role="status">
      <Callout tone={v.tone} icon={v.icon} title={v.title}>
        {check.reason || (check.source === "demo" ? "Checked automatically against a made-up demo register."
          : `Checked automatically against ARBK's Open Data file of ${humanDate(Date.parse(`${check.fileDate}T00:00:00Z`))}. Not signed by ARBK.`)}
        {check.findings.length > 0 && (
          <ul className="mt-3 space-y-2">
            {check.findings.map((f) => {
              const { icon: Icon, dot } = VIEW[f.result];
              return (
                <li key={f.title} className="flex gap-2">
                  <span className={cx("mt-0.5 grid size-4 shrink-0 place-items-center rounded-full text-white", dot)}><Icon className="size-2.5" strokeWidth={3} /></span>
                  <span><span className="font-medium">{f.title}:</span> {f.text}</span>
                </li>
              );
            })}
          </ul>
        )}
      </Callout>
    </div>
  );
}

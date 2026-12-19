import type { JobStatus } from "../api/client";
import { STATUS_LABEL } from "../lib";

export function Progress({ status, progress }: { status: JobStatus; progress: number }) {
  const failed = status === "failed";
  const done = status === "done" || status === "review" || status === "source_review";
  const pct = done ? 100 : Math.max(0, Math.min(100, progress));
  return (
    <div className="min-w-36">
      <div className="mb-1 flex justify-between text-xs">
        <span data-testid="job-status" className={failed ? "font-medium text-red-700" : "text-stone-700"}>
          {STATUS_LABEL[status]}
        </span>
        {!failed && <span className="tabular-nums text-stone-500">{pct}%</span>}
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={`h-full rounded-full transition-all ${failed ? "bg-red-500" : done ? "bg-emerald-500" : "bg-indigo-500"}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

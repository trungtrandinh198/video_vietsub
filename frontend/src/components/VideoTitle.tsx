import { useState } from "react";
import { api, type Job } from "../api/client";
import { hasAllowedExt } from "../lib";
import { Icon } from "./Icon";

export function VideoTitle({ job, compact, onSaved }: {
  job: Job; compact?: boolean; onSaved: (job: Job) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const suffix = hasAllowedExt(job.filename) ? job.filename.slice(job.filename.lastIndexOf(".")) : "";
  const title = job.filename.slice(0, job.filename.length - suffix.length);
  const button = "shrink-0 rounded-md p-1.5 hover:bg-indigo-50 disabled:opacity-40";

  function cancel() {
    setDraft(null);
    setError("");
  }

  async function save() {
    if (saving || !draft?.trim()) return;
    if (draft.trim() === title) return cancel();
    setSaving(true);
    setError("");
    try {
      onSaved(await api.renameJob(job.id, draft.trim()));
      cancel();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không đổi được tên video.");
    } finally { setSaving(false); }
  }

  if (draft === null) return (
    <div className="flex min-w-0 items-center gap-1">
      {compact ? <p className="truncate font-medium" title={job.filename}>{job.filename}</p>
        : <h1 className="page-title mt-1 min-w-0 break-words">{job.filename}</h1>}
      <button type="button" title="Đổi tên video" aria-label={`Đổi tên video ${job.filename}`}
        className={`${button} text-indigo-600`} onClick={() => setDraft(title)}>
        <Icon name="pencil" className="h-4 w-4" />
      </button>
    </div>
  );
  return (
    <form onSubmit={(event) => { event.preventDefault(); void save(); }}>
      <div className="flex items-center gap-1">
        <input autoFocus aria-label="Tên video" value={draft} disabled={saving} maxLength={255 - suffix.length}
          className="field min-w-0 flex-1" onFocus={(e) => e.currentTarget.select()}
          onChange={(e) => setDraft(e.currentTarget.value)}
          onKeyDown={(e) => { if (e.key === "Escape") cancel(); }} />
        <span className="text-xs text-slate-500">{suffix}</span>
        <button type="submit" title="Lưu tên video" aria-label="Lưu tên video" disabled={saving || !draft.trim()}
          className={`${button} text-emerald-700`}><Icon name="check" className="h-5 w-5" /></button>
        <button type="button" title="Hủy đổi tên" aria-label="Hủy đổi tên" disabled={saving}
          className={`${button} text-slate-500`} onClick={cancel}><Icon name="close" className="h-4 w-4" /></button>
      </div>
      {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
    </form>
  );
}

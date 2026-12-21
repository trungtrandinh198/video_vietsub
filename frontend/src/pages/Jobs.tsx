import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type Job } from "../api/client";
import { Progress } from "../components/Progress";
import { Icon } from "../components/Icon";
import { VideoTitle } from "../components/VideoTitle";
import { fmtDateTime, isRunning, STATUS_LABEL } from "../lib";

export function Jobs() {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");

  const load = useCallback(() => api.listJobs()
    .then((j) => { setJobs(j); setError(""); })
    .catch((e: unknown) => setError(e instanceof Error ? e.message : "Không tải được danh sách video."))
    .finally(() => setLoading(false)), []);
  useEffect(() => { load(); }, [load]);
  const anyRunning = jobs.some((j) => isRunning(j.status));
  useEffect(() => {
    if (!anyRunning) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [anyRunning, load]);

  async function act(fn: () => Promise<unknown>) {
    try { await fn(); await load(); }
    catch (e) { setError(e instanceof Error ? e.message : "Không thực hiện được thao tác."); }
  }

  const search = query.trim().toLocaleLowerCase("vi");
  const visible = jobs.filter((job) =>
    (!status || (status === "active" ? isRunning(job.status) : job.status === status))
    && job.filename.toLocaleLowerCase("vi").includes(search));
  const stats = [
    { label: "Tổng video", count: jobs.length, icon: "library" },
    { label: "Đang xử lý", count: jobs.filter((j) => isRunning(j.status)).length, icon: "clock" },
    { label: "Hoàn tất", count: jobs.filter((j) => j.status === "done").length, icon: "check" },
  ] as const;

  return (
    <section className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Thư viện của bạn</p>
          <h1 className="page-title mt-1">Quản lý video</h1>
          <p className="mt-1 text-sm text-slate-500">Theo dõi tiến trình, chỉnh sửa và quản lý các video đã tải lên.</p>
        </div>
        <Link to="/" className="btn-primary w-full sm:w-auto"><Icon name="upload" className="h-4 w-4" />Tải video mới</Link>
      </div>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {!loading && !error && <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        {stats.map(({ label, count, icon }) => (
          <div key={label} className="surface flex items-center gap-3 p-4">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <Icon name={icon} className="h-5 w-5" />
            </span>
            <div><p className="text-xs text-slate-500">{label}</p><p className="text-xl font-semibold tabular-nums text-slate-900">{count}</p></div>
          </div>
        ))}
      </div>}
      <div className="surface overflow-hidden">
      <div className="border-b border-slate-100 px-5 py-4">
        <h2 className="font-semibold text-slate-900">Danh sách video</h2>
        <p className="mt-0.5 text-xs text-slate-500">Tìm kiếm và tiếp tục công việc của bạn</p>
      </div>
      <div className="grid gap-3 px-4 pt-4 text-sm sm:flex sm:flex-wrap sm:items-end sm:px-5">
        <label className="block min-w-48 flex-1">
          <span className="mb-1 block">Tìm theo tên video</span>
          <input type="search" value={query} onChange={(e) => setQuery(e.currentTarget.value)}
            placeholder="Nhập tên video…" className="field w-full" />
        </label>
        <label className="block">
          <span className="mb-1 block">Lọc theo trạng thái</span>
          <select value={status} onChange={(e) => setStatus(e.currentTarget.value)}
            className="field w-full sm:w-auto">
            <option value="">Tất cả</option>
            <option value="active">Đang xử lý</option>
            {(["source_review", "review", "done", "failed"] as const).map((value) =>
              <option key={value} value={value}>{STATUS_LABEL[value]}</option>)}
          </select>
        </label>
      </div>
      {loading ? <p className="px-5 py-4 text-sm text-stone-500">Đang tải video…</p> : !error && (
        <p className="px-5 py-4 text-xs font-medium text-slate-500">{visible.length}/{jobs.length} video</p>
      )}
      {!loading && !error && visible.length === 0 && (
        <div className="border-t border-slate-100 px-5 py-12 text-center">
          <Icon name="library" className="mx-auto mb-3 h-8 w-8 text-slate-300" />
          <p className="text-sm text-slate-500">{jobs.length ? "Không có video phù hợp." : "Chưa có video nào."}</p>
        </div>
      )}
      {visible.length > 0 && (
      <ul className="divide-y divide-slate-100 border-t border-slate-100">
        {visible.map((j) => (
          <li key={j.id} className="flex flex-wrap items-center gap-4 px-4 py-4 transition hover:bg-slate-50/70 sm:px-5">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500"><Icon name="film" className="h-5 w-5" /></span>
            <div className="min-w-[150px] flex-1">
              <VideoTitle compact job={j} onSaved={(saved) => setJobs((items) =>
                items.map((item) => item.id === saved.id ? saved : item))} />
              <p className="text-xs text-stone-600">Tải lên: {fmtDateTime(j.created_at)}</p>
              {j.status === "failed" && j.error && <p className="truncate text-xs text-red-700" title={j.error}>{j.error}</p>}
            </div>
            <Progress status={j.status} progress={j.progress} />
            <div className="grid w-full grid-cols-2 gap-2 text-sm sm:flex sm:w-auto sm:flex-wrap sm:items-center sm:gap-3">
              <Link className="inline-flex min-h-11 items-center justify-center rounded-lg bg-indigo-50 px-3 font-semibold text-indigo-700 sm:min-h-0 sm:bg-transparent" to={`/jobs/${j.id}`}>Mở</Link>
              <Link className="inline-flex min-h-11 items-center justify-center rounded-lg border border-slate-200 px-3 text-slate-700 hover:text-indigo-700 sm:min-h-0 sm:border-0 sm:px-0" to={`/jobs/${j.id}/details`}>Chi tiết</Link>
              {j.status === "failed" && <button className="min-h-11 rounded-lg border border-sky-200 px-3 text-sky-700 sm:min-h-0 sm:border-0" onClick={() => act(() => api.retryJob(j.id))}>Thử lại</button>}
              {!isRunning(j.status) && (
                <button className="min-h-11 rounded-lg border border-red-100 px-3 text-red-700 sm:min-h-0 sm:border-0"
                  onClick={() => { if (confirm(`Xóa "${j.filename}" cùng phụ đề, file xuất và nhật ký?`)) act(() => api.deleteJob(j.id)); }}>Xóa</button>
              )}
            </div>
          </li>
        ))}
      </ul>
      )}
      </div>
    </section>
  );
}

import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type DouyinStatus, type DouyinVideo } from "../api/client";
import { Icon } from "../components/Icon";
import { fmtDateTime } from "../lib";

const active = (status: DouyinStatus["status"]) => ["starting", "waiting", "downloading"].includes(status);

export function DouyinPage() {
  const navigate = useNavigate();
  const [url, setUrl] = useState("");
  const [status, setStatus] = useState<DouyinStatus>({ status: "idle", message: "" });
  const [videos, setVideos] = useState<DouyinVideo[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [importing, setImporting] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [videoError, setVideoError] = useState("");
  const loadVersion = useRef(0);

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    try {
      const [nextStatus, nextVideos] = await Promise.all([api.douyinStatus(), api.douyinVideos()]);
      if (version !== loadVersion.current) return;
      setStatus(nextStatus);
      setVideos(nextVideos);
      setError("");
    } catch (e: unknown) {
      if (version === loadVersion.current) {
        setError(e instanceof Error ? e.message : "Không tải được danh sách video.");
      }
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!active(status.status)) return;
    const timer = window.setInterval(() => { void load(); }, 2000);
    return () => window.clearInterval(timer);
  }, [status.status, load]);

  async function start(event: React.FormEvent) {
    event.preventDefault();
    if (!url.trim() || submitting || active(status.status)) return;
    setError("");
    setSubmitting(true);
    try {
      setStatus(await api.startDouyinDownload(url.trim()));
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Không bắt đầu tải được video.");
    } finally {
      setSubmitting(false);
    }
  }

  async function importVideo(id: string) {
    if (importing || deleting) return;
    setVideoError("");
    setImporting(id);
    try {
      const job = await api.importDouyinVideo(id);
      navigate(`/jobs/${job.id}`);
    } catch (e: unknown) {
      setVideoError(e instanceof Error ? e.message : "Không chuyển được video sang dịch.");
      setImporting(null);
    }
  }

  async function deleteVideo(video: DouyinVideo) {
    if (deleting || importing || !confirm(`Xóa "${video.filename}" khỏi danh sách video đã tải? Công việc dịch đã tạo sẽ không bị xóa.`)) return;
    setVideoError("");
    setDeleting(video.id);
    try {
      await api.deleteDouyinVideo(video.id);
      loadVersion.current += 1;
      setVideos((items) => items.filter((item) => item.id !== video.id));
    } catch (e: unknown) {
      setVideoError(e instanceof Error ? e.message : "Không xóa được video.");
    } finally {
      setDeleting(null);
    }
  }

  return (
    <section className="mx-auto max-w-4xl space-y-4 sm:space-y-6">
      <header className="px-0.5">
        <p className="eyebrow">Thư viện riêng</p>
        <h1 className="page-title mt-1">Tải video Douyin / RedNote</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
          Dán link video. Máy chủ tự tải; bạn có thể sử dụng từ điện thoại hoặc máy tính.
        </p>
      </header>
      <form className="surface space-y-4 p-4 sm:p-7" onSubmit={(event) => void start(event)}>
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <Icon name="download" className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-semibold text-slate-900">Thêm video mới</h2>
            <p className="mt-0.5 text-xs text-slate-500">Douyin hoặc RedNote</p>
          </div>
        </div>
        <label className="block text-sm">
          <span className="mb-1.5 block font-medium text-slate-700">Link hoặc nội dung chia sẻ video</span>
          <textarea required maxLength={8192} rows={3} value={url} onChange={(event) => setUrl(event.currentTarget.value)}
            placeholder="Dán link hoặc toàn bộ nội dung chia sẻ..." className="field min-h-28 w-full resize-none leading-6" />
        </label>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="max-w-xl text-xs leading-5 text-slate-500">
            Hỗ trợ link Douyin, link rút gọn và link video RedNote. Chỉ tải nội dung bạn có quyền sử dụng.
          </p>
          <button type="submit" className="btn-primary w-full sm:w-auto" disabled={loading || submitting || active(status.status) || !url.trim()}>
            <Icon name="download" className="h-4 w-4" />Tải video
          </button>
        </div>
        {status.message && <p role={status.status === "failed" ? "alert" : "status"}
          className={`rounded-xl px-3.5 py-3 text-sm ${status.status === "failed" ? "bg-red-50 text-red-700" : "bg-indigo-50 text-indigo-700"}`}>{status.message}</p>}
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      </form>
      <div className="surface overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 px-4 py-4 sm:px-5">
          <div>
            <h2 className="font-semibold text-slate-900">Video đã tải</h2>
          </div>
          {!loading && !error && (
            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold tabular-nums text-slate-600">
              {videos.length}
            </span>
          )}
        </div>
        <div className="border-b border-slate-100 px-4 pb-4 sm:px-5">
          <p className="mt-1 text-xs leading-5 text-slate-500">Chọn chuyển sang dịch để tạo công việc mới. Video gốc vẫn được giữ lại.</p>
        </div>
        {videoError && <p role="alert" className="px-5 pt-4 text-sm text-red-700">{videoError}</p>}
        {loading ? <p className="px-5 py-4 text-sm text-slate-500">Đang tải danh sách...</p>
          : error ? null : videos.length === 0 ? (
            <div className="px-5 py-12 text-center">
              <span className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-100 text-slate-400">
                <Icon name="film" className="h-6 w-6" />
              </span>
              <p className="mt-3 text-sm font-medium text-slate-600">Chưa có video nào.</p>
              <p className="mt-1 text-xs text-slate-400">Video tải xong sẽ xuất hiện tại đây.</p>
            </div>
          )
          : <ul className="grid gap-3 p-3 sm:p-4">
            {videos.map((video) => (
              <li key={video.id} className="rounded-xl border border-slate-200 bg-white p-4 transition hover:border-slate-300 hover:shadow-[0_8px_24px_-18px_rgba(30,41,59,0.35)]">
                <div className="flex items-start gap-3">
                  <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                    <Icon name="film" className="h-5 w-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="break-all text-sm font-semibold leading-5 text-slate-900">{video.filename}</p>
                    <p className="mt-1 text-xs text-slate-500">
                      {fmtDateTime(video.created_at)} · {(video.size_bytes / 1024 / 1024).toFixed(1)} MB
                    </p>
                  </div>
                  <button type="button"
                    aria-label={deleting === video.id ? "Đang xóa" : "Xóa"}
                    title="Xóa video"
                    className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-red-100 bg-red-50 text-red-600 transition hover:border-red-200 hover:bg-red-100 disabled:cursor-not-allowed disabled:opacity-50"
                    disabled={deleting !== null || importing !== null} onClick={() => void deleteVideo(video)}>
                    <Icon name="trash" className="h-5 w-5" />
                  </button>
                </div>
                <div className="mt-4 grid grid-cols-1 gap-2 border-t border-slate-100 pt-3 sm:flex sm:justify-end">
                  <a className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 text-sm font-semibold text-slate-700 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-indigo-700"
                    href={api.douyinVideoUrl(video.id)}>
                    <Icon name="download" className="h-4 w-4" />Tải về máy
                  </a>
                  <button type="button" className="btn-primary min-h-11" disabled={importing !== null || deleting !== null}
                    onClick={() => void importVideo(video.id)}>
                    <Icon name="captions" className="h-4 w-4" />
                    {importing === video.id ? "Đang chuyển..." : "Chuyển sang dịch"}
                  </button>
                </div>
              </li>
            ))}
          </ul>}
      </div>
    </section>
  );
}

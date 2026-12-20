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
    <section className="mx-auto max-w-5xl space-y-6">
      <header>
        <p className="eyebrow">Thư viện riêng</p>
        <h1 className="page-title mt-1">Tải video Douyin / RedNote</h1>
        <p className="mt-2 text-sm text-slate-500">
          Dán link video. Máy chủ tự tải; bạn có thể sử dụng từ điện thoại hoặc máy tính.
        </p>
      </header>
      <form className="surface space-y-4 p-5 sm:p-7" onSubmit={(event) => void start(event)}>
        <label className="block text-sm">
          <span className="mb-1 block font-medium text-slate-700">Link hoặc nội dung chia sẻ video</span>
          <textarea required maxLength={8192} rows={3} value={url} onChange={(event) => setUrl(event.currentTarget.value)}
            placeholder="Dán link hoặc toàn bộ nội dung chia sẻ..." className="field w-full" />
        </label>
        <p className="text-xs text-slate-500">
          Hỗ trợ link Douyin, link rút gọn và link video RedNote. Chỉ tải nội dung bạn có quyền sử dụng.
        </p>
        <button type="submit" className="btn-primary" disabled={loading || submitting || active(status.status) || !url.trim()}>
          <Icon name="download" className="h-4 w-4" />Tải video
        </button>
        {status.message && <p role={status.status === "failed" ? "alert" : "status"}
          className={`text-sm ${status.status === "failed" ? "text-red-700" : "text-slate-600"}`}>{status.message}</p>}
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      </form>
      <div className="surface overflow-hidden">
        <div className="border-b border-slate-100 px-5 py-4">
          <h2 className="font-semibold text-slate-900">Video đã tải</h2>
          <p className="mt-1 text-xs text-slate-500">Chọn chuyển sang dịch để tạo công việc mới; video gốc vẫn được giữ lại.</p>
        </div>
        {videoError && <p role="alert" className="px-5 pt-4 text-sm text-red-700">{videoError}</p>}
        {loading ? <p className="px-5 py-4 text-sm text-slate-500">Đang tải danh sách...</p>
          : error ? null : videos.length === 0 ? <p className="px-5 py-6 text-sm text-slate-500">Chưa có video nào.</p>
          : <ul className="divide-y divide-slate-100">
            {videos.map((video) => (
              <li key={video.id} className="flex flex-wrap items-center gap-4 px-5 py-4">
                <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-slate-100 text-slate-500">
                  <Icon name="film" className="h-5 w-5" />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="break-all text-sm font-semibold text-slate-900">{video.filename}</p>
                  <p className="text-xs text-slate-500">
                    {fmtDateTime(video.created_at)} · {(video.size_bytes / 1024 / 1024).toFixed(1)} MB
                  </p>
                </div>
                <a className="font-semibold text-indigo-700 hover:underline" href={api.douyinVideoUrl(video.id)}>
                  Tải về máy
                </a>
                <button type="button" className="btn-primary" disabled={importing !== null || deleting !== null}
                  onClick={() => void importVideo(video.id)}>
                  {importing === video.id ? "Đang chuyển..." : "Chuyển sang dịch"}
                </button>
                <button type="button" className="text-sm font-semibold text-red-700 hover:underline"
                  disabled={deleting !== null || importing !== null} onClick={() => void deleteVideo(video)}>
                  {deleting === video.id ? "Đang xóa..." : "Xóa"}
                </button>
              </li>
            ))}
          </ul>}
      </div>
    </section>
  );
}

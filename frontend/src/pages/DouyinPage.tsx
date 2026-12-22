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
  const previewDialog = useRef<HTMLDialogElement>(null);
  const [preview, setPreview] = useState<DouyinVideo | null>(null);
  const [playbackFailed, setPlaybackFailed] = useState(false);
  const loadVersion = useRef(0);

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    try {
      const nextStatus = await api.douyinStatus();
      const nextVideos = await api.douyinVideos();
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
        <h1 className="page-title mt-1">Download Video</h1>
        <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">
          Hỗ trợ tải video từ Douyin, RedNote, TikTok và Facebook Reels.
        </p>
      </header>
      <form className="surface space-y-4 p-4 sm:p-7" onSubmit={(event) => void start(event)}>
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
            <Icon name="download" className="h-5 w-5" />
          </span>
          <h2 className="font-semibold text-slate-900">Thêm video mới</h2>
        </div>
        <label className="block text-sm">
          <span className="mb-1.5 block font-medium text-slate-700">Link hoặc nội dung chia sẻ video(hỗ trợ nhiều link)</span>
          <textarea required maxLength={8192} rows={3} value={url} onChange={(event) => setUrl(event.currentTarget.value)}
            placeholder="Dán một hoặc nhiều link, mỗi link một dòng..." className="field min-h-28 w-full resize-none leading-6" />
        </label>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="max-w-xl text-xs leading-5 text-slate-500">
            Tự động tải tối đa 5 video cùng lúc. Chỉ tải nội dung bạn có quyền sử dụng.
          </p>
          <button type="submit" className="btn-primary w-full sm:w-auto" disabled={loading || submitting || active(status.status) || !url.trim()}>
            <Icon name="download" className="h-4 w-4" />Tải video
          </button>
        </div>
        {status.items?.length ? (
          <div className="rounded-xl border border-slate-200 text-sm">
            <div className="flex items-center justify-between gap-2 px-3 py-2 font-medium text-slate-700">
              <h3>Hàng đợi tải video</h3>
              <span role="status" className="text-xs tabular-nums">
                {active(status.status)
                  ? `Đã xử lý ${status.items.filter(item => item.status === "completed" || item.status === "failed").length}/${status.items.length}`
                  : status.message}
              </span>
            </div>
            {status.capacity && (
              <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-slate-100 bg-slate-50 px-3 py-2 text-xs tabular-nums text-slate-600">
                <span className="font-medium text-indigo-700">Đang chạy: {status.items.filter(item => item.status !== "queued" && active(item.status)).length}</span>
                <span>Giới hạn tự động: {status.capacity.limit}</span>
              </div>
            )}
            <ol className="max-h-72 overflow-y-auto">
              {status.items.map((item, index) => (
                <li key={index} className={`flex gap-2 border-t border-slate-100 px-3 py-2 text-xs ${
                  item.status !== "queued" && active(item.status) ? "bg-indigo-50" : ""
                }`}>
                  <span className="tabular-nums text-slate-400">{index + 1}.</span>
                  <div className="min-w-0 flex-1 sm:flex sm:justify-between sm:gap-3">
                    <p className="truncate text-slate-700" dir="ltr" title={item.link}>{item.link}</p>
                    <p className={`break-words font-medium sm:max-w-[50%] sm:shrink-0 ${
                      item.status === "failed" ? "text-red-700" : item.status === "completed" ? "text-emerald-700"
                        : item.status === "queued" ? "text-slate-500" : "text-indigo-700"
                    }`}>
                      {item.status === "completed" ? "Hoàn tất" : item.status === "failed" ? `Lỗi: ${item.message}` : item.message}
                    </p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        ) : status.message && <p role={status.status === "failed" ? "alert" : "status"}
          className={`rounded-xl px-3.5 py-3 text-sm ${status.status === "failed" ? "bg-red-50 text-red-700" : "bg-indigo-50 text-indigo-700"}`}>{status.message}</p>}
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      </form>
      <div className="surface overflow-hidden">
        <div className="flex items-center justify-between gap-2 border-b border-slate-100 px-4 py-3 sm:px-5">
          <div>
            <h2 className="font-semibold text-slate-900">Video đã tải</h2>
            <p className="text-xs text-slate-500">Chuyển sang dịch vẫn giữ lại video gốc.</p>
          </div>
          {!loading && !error && (
            <span className="rounded-full bg-slate-100 px-2.5 py-1 text-xs font-semibold tabular-nums text-slate-600">
              {videos.length}
            </span>
          )}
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
          : <ul className="divide-y divide-slate-100">
            {videos.map((video) => (
              <li key={video.id} className="flex items-center gap-3 px-3 py-2 hover:bg-slate-50 sm:px-5">
                <button type="button" aria-label={`Xem video ${video.filename}`} aria-haspopup="dialog"
                  onClick={() => {
                    setPlaybackFailed(false);
                    setPreview(video);
                    previewDialog.current?.showModal();
                  }}
                  className="group relative flex h-16 w-12 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-slate-100 text-slate-400 focus-visible:ring-2 focus-visible:ring-indigo-500 sm:h-12 sm:w-10">
                  <Icon name="film" className="h-5 w-5" />
                  <img key={video.created_at} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover"
                    src={`${api.douyinVideoUrl(video.id)}/thumbnail?v=${encodeURIComponent(video.created_at)}`}
                    onError={(event) => { event.currentTarget.hidden = true; }} />
                  <span className="absolute grid h-6 w-6 place-items-center rounded-full bg-black/50 group-hover:bg-indigo-600">
                    <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3 w-3 fill-white"><path d="M4 2v12l10-6z" /></svg>
                  </span>
                </button>
                <div className="min-w-0 flex-1 sm:flex sm:items-center sm:gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-slate-900" title={video.filename}>{video.filename}</p>
                    <p className="text-xs text-slate-500">
                      {fmtDateTime(video.created_at)} · {(video.size_bytes / 1024 / 1024).toFixed(1)} MB
                    </p>
                  </div>
                  <div className="mt-1 flex shrink-0 items-center gap-1 sm:mt-0">
                    <button type="button" className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-indigo-50 px-2 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50 sm:h-9 sm:px-3"
                      disabled={importing !== null || deleting !== null} onClick={() => void importVideo(video.id)}>
                      <Icon name="captions" className="h-4 w-4" />
                      {importing === video.id ? "Đang chuyển..." : "Chuyển sang dịch"}
                    </button>
                    <a className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-slate-600 hover:bg-indigo-50 hover:text-indigo-700 sm:h-9 sm:w-9"
                      aria-label="Tải về máy" title="Tải về máy" href={api.douyinVideoUrl(video.id)}>
                      <Icon name="download" className="h-4 w-4" />
                    </a>
                    <button type="button"
                      aria-label={deleting === video.id ? "Đang xóa" : "Xóa"}
                      title="Xóa video"
                      className="inline-flex h-10 w-10 items-center justify-center rounded-lg text-red-500 hover:bg-red-50 disabled:opacity-50 sm:h-9 sm:w-9"
                      disabled={deleting !== null || importing !== null} onClick={() => void deleteVideo(video)}>
                      <Icon name="trash" className="h-4 w-4" />
                    </button>
                  </div>
                </div>
              </li>
            ))}
          </ul>}
      </div>
      <dialog ref={previewDialog} aria-label="Xem video" onClose={() => setPreview(null)}
        onClick={event => { if (event.target === event.currentTarget) event.currentTarget.close(); }}
        className="m-auto w-[min(94vw,52rem)] overflow-hidden rounded-xl bg-slate-950 text-white shadow-xl backdrop:bg-black/70">
        <div className="flex items-center gap-2 pl-4 pr-1">
          <h2 className="min-w-0 flex-1 truncate text-sm font-medium">{preview?.filename}</h2>
          <button type="button" aria-label="Đóng video" onClick={() => previewDialog.current?.close()}
            className="grid h-11 w-11 place-items-center rounded-lg hover:bg-white/10">
            <Icon name="close" className="h-5 w-5" />
          </button>
        </div>
        {preview && (playbackFailed ? (
          <p role="alert" className="p-4 text-sm">
            Không phát được video trong trình duyệt. <a className="underline" href={api.douyinVideoUrl(preview.id)}>Tải về máy</a>
          </p>
        ) : (
          <video key={preview.id} controls playsInline autoPlay onError={() => setPlaybackFailed(true)}
            className="block max-h-[calc(92dvh-3rem)] w-full bg-black object-contain"
            src={`${api.douyinVideoUrl(preview.id)}/preview`} />
        ))}
      </dialog>
    </section>
  );
}

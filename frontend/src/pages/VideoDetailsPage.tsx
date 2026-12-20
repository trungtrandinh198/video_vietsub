import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, DEFAULT_SUBTITLE_BOTTOM_PCT, type Segment, type Source, type VideoDetails } from "../api/client";
import { Progress } from "../components/Progress";
import { VideoTitle } from "../components/VideoTitle";
import { downloadLabel, fmtDateTime, fmtTime, TRANSLATION_MODE_LABEL } from "../lib";

const SOURCE_LABEL = {
  audio: "Lời thoại (ASR)", ocr: "Chữ trên video (OCR)", compare: "Cả hai — chưa chọn nguồn",
};
const sizeFormat = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 });
type Content = Source | "saved";

function Transcript({ id, content }: { id: string; content: Content }) {
  const [rows, setRows] = useState<Segment[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const request = content === "saved" ? api.getSegments(id) : api.getTranscript(id, content);
    request.then((data) => { if (active) setRows(data); }).catch((e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được nội dung phụ đề.");
    });
    return () => { active = false; };
  }, [id, content]);

  if (error) return <p role="alert" className="text-sm text-red-700">{error}</p>;
  if (!rows) return <p className="text-sm text-stone-600">Đang tải nội dung…</p>;
  if (!rows.length) return <p className="text-sm text-stone-600">Không tìm thấy câu thoại trong nguồn này.</p>;

  return (
    <div className="max-h-96 overflow-auto">
      <table className="w-full border-collapse text-left text-sm">
        <thead className="sticky top-0 bg-stone-100">
          <tr>
            <th className="px-2 py-2">Thời gian</th>
            <th className="px-2 py-2">Tiếng Trung</th>
            {content === "saved" && <th className="px-2 py-2">Tiếng Việt đã lưu</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-stone-200">
          {rows.map((row) => (
            <tr key={row.idx} className="align-top">
              <td className="whitespace-nowrap px-2 py-2 text-xs tabular-nums">
                {fmtTime(row.start_ms)} – {fmtTime(row.end_ms)}
              </td>
              <td className="break-words px-2 py-2">{row.zh}</td>
              {content === "saved" && <td className="break-words px-2 py-2">
                {row.vi || "—"}{row.excluded && <span className="ml-2 text-xs text-amber-800">(Đã loại khỏi bản xuất)</span>}
              </td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Details({ id }: { id: string }) {
  const [data, setData] = useState<VideoDetails | null>(null);
  const [error, setError] = useState("");
  const [content, setContent] = useState<Content | null>(null);
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let active = true;
    api.getVideoDetails(id).then((details) => {
      if (active) { setData(details); setError(""); }
    }).catch((e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được chi tiết video.");
    });
    return () => { active = false; };
  }, [id, refresh]);

  const { job, media, media_error, transcript_sources, segment_count, events } = data ?? {};
  const options = job?.options;
  const source = options?.subtitle_source ?? "audio";
  const placement = options?.subtitle_placement ?? (source === "ocr" ? "tracked" : "normal");
  const files = [...(job?.outputs ?? []), ...(data?.has_translation ? ["srt" as const] : [])];
  const tabs: Content[] = [...(segment_count ? ["saved" as const] : []), ...(transcript_sources ?? [])];
  const downloadClass = "btn-secondary";

  return (
    <section className="space-y-5">
      <Link to="/jobs" className="text-xs font-medium text-indigo-700 hover:underline">← Quản lý video</Link>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      {!job ? (
        !error && <p className="text-sm text-stone-600">Đang tải chi tiết video…</p>
      ) : (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="min-w-0">
              <p className="eyebrow">Chi tiết video</p>
              <VideoTitle job={job} onSaved={(saved) => {
                setData((current) => current && { ...current, job: saved });
                setRefresh((n) => n + 1);
              }} />
              <p className="text-xs text-stone-600">Mã video: {id}</p>
            </div>
            <Progress status={job.status} progress={job.progress} />
            <div className="flex gap-2">
              <button type="button" className={downloadClass} onClick={() => setRefresh((n) => n + 1)}>Làm mới</button>
              <Link to={`/jobs/${id}`} className="btn-primary">Mở trình chỉnh sửa</Link>
            </div>
          </div>
          {job.status === "failed" && job.error && (
            <p role="alert" className="rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{job.error}</p>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="surface min-w-0 space-y-4 p-5">
              <h2 className="font-semibold">Thông tin video</h2>
              {media && <video controls preload="none" src={api.videoUrl(id)} className="max-h-72 w-full rounded-xl bg-black" />}
              {media_error && <p className="text-sm text-amber-800">{media_error}</p>}
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm [&>dt]:text-stone-600">
                <dt>Tải lên</dt><dd>{fmtDateTime(job.created_at)}</dd>
                <dt>Cập nhật</dt><dd>{fmtDateTime(job.updated_at)}</dd>
                {media && <>
                  <dt>Thời lượng</dt><dd>{fmtTime(media.duration_ms)}</dd>
                  <dt>Độ phân giải</dt><dd>{media.width} × {media.height}</dd>
                  <dt>Dung lượng gốc</dt><dd>{sizeFormat.format(media.size_bytes / 1048576)} MiB</dd>
                  <dt>Âm thanh gốc</dt><dd>{media.has_audio ? "Có" : "Không"}</dd>
                </>}
                <dt>Nguồn phụ đề</dt><dd>{SOURCE_LABEL[source]}</dd>
                <dt>Cách dịch</dt><dd>{options?.translation_mode ? TRANSLATION_MODE_LABEL[options.translation_mode] : "Chọn trong trình chỉnh sửa"}</dd>
                <dt>Phụ đề đã lưu</dt><dd>{segment_count ?? 0} dòng</dd>
                <dt>Cỡ chữ</dt><dd>{options?.font_size ?? "—"}</dd>
                <dt>Vị trí phụ đề</dt><dd>{source === "ocr" && placement === "tracked"
                  ? "Theo vị trí chữ OCR"
                  : `${options?.subtitle_bottom_pct ?? DEFAULT_SUBTITLE_BOTTOM_PCT}% tính từ đáy`}</dd>
                <dt>Che nền cố định</dt><dd>{options?.mask?.enabled ? "Bật" : "Tắt"}</dd>
                <dt>Giọng lồng tiếng</dt><dd>{options?.dub_voice ?? "Chưa chọn"}</dd>
                {options?.models?.asr && <><dt>Model nhận dạng đã chọn</dt><dd>{options.models.asr}</dd></>}
                {options?.models?.translate && <><dt>Model dịch đã chọn</dt><dd>{options.models.translate}</dd></>}
              </dl>
              <h3 className="font-medium">Tệp có thể tải</h3>
              <div className="flex flex-wrap gap-2">
                {media && <a className={downloadClass} href={api.videoUrl(id)} download={job.filename}>Tải video gốc</a>}
                {files.map((type) => (
                  <a key={type} className={downloadClass} href={api.downloadUrl(id, type)}>{downloadLabel(type, job.options)}</a>
                ))}
                {!media && files.length === 0 && <p className="text-sm text-stone-600">Chưa có tệp để tải.</p>}
              </div>
            </div>
            <div className="surface min-w-0 space-y-4 p-5">
              <h2 className="font-semibold">Lịch sử hoạt động</h2>
              <p className="text-xs text-stone-600">Mới nhất trước. Chỉ ghi nhận hoạt động từ khi có tính năng nhật ký.</p>
              {!events?.length ? <p className="text-sm text-stone-600">Video này chưa có hoạt động được ghi lại.</p> : (
                <ol className="max-h-96 divide-y divide-stone-200 overflow-auto">
                  {events.map((event) => (
                    <li key={event.id} className="py-2 text-sm">
                      <time className="text-xs text-stone-600" dateTime={event.created_at}>{fmtDateTime(event.created_at)}</time>
                      <p className={event.kind === "failed" ? "font-medium text-red-800" : "font-medium"}>{event.message}</p>
                      {event.detail && <p className="break-words text-stone-700">{event.detail}</p>}
                    </li>
                  ))}
                </ol>
              )}
            </div>
          </div>
          <div className="surface min-w-0 space-y-4 p-5">
            <h2 className="font-semibold">Nội dung đã lưu</h2>
            {tabs.length ? (
              <div className="flex flex-wrap gap-2">
                {tabs.map((tab) => (
                  <button type="button" key={tab} aria-pressed={content === tab}
                    className={`${downloadClass} aria-pressed:bg-sky-100`} onClick={() => setContent(tab)}>
                    {tab === "saved" ? "Bản dịch hiện tại" : SOURCE_LABEL[tab]}
                  </button>
                ))}
              </div>
            ) : <p className="text-sm text-stone-600">Chưa có nội dung nhận dạng hoặc bản dịch.</p>}
            {content && tabs.includes(content) && <Transcript key={`${content}:${refresh}`} id={id} content={content} />}
          </div>
        </>
      )}
    </section>
  );
}

export function VideoDetailsPage() {
  const { id = "" } = useParams();
  return <Details key={id} id={id} />;
}

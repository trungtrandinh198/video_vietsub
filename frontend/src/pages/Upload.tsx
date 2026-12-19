import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { createJob, DEFAULT_OPTIONS, type Options } from "../api/client";
import { TranslationModeSelect } from "../components/TranslationModeSelect";
import { Icon } from "../components/Icon";
import { hasAllowedExt } from "../lib";

export function Upload() {
  const nav = useNavigate();
  const [file, setFile] = useState<File | null>(null);
  const [options, setOptions] = useState<Options>(DEFAULT_OPTIONS);
  const [pct, setPct] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [drag, setDrag] = useState(false);

  function pick(f: File | undefined | null) {
    setError("");
    if (!f) return;
    if (!hasAllowedExt(f.name)) {
      setFile(null);
      setError("Chỉ nhận file .mp4, .mkv, .mov, .webm.");
      return;
    }
    setFile(f);
  }

  async function start() {
    if (!file) return;
    setError(""); setPct(0);
    try {
      const job = await createJob(file, options, setPct);
      nav(`/jobs/${job.id}`);
    } catch (e: any) {
      setPct(null);
      setError(e.message);
    }
  }

  const m = options.mask;
  const busy = pct !== null;
  return (
    <section className="mx-auto max-w-5xl space-y-6">
      <header className="space-y-2">
        <p className="eyebrow">Bắt đầu dự án mới</p>
        <h1 className="page-title">Tải video tiếng Trung lên</h1>
        <p className="max-w-2xl text-sm leading-6 text-slate-500">Chọn video, thiết lập nguồn nội dung và để ứng dụng chuẩn bị bản dịch cho bạn duyệt.</p>
      </header>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_260px]">
      <div className="surface min-w-0 p-5 sm:p-7">
      <div className="mb-5 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><Icon name="film" className="h-5 w-5" /></span>
        <div><h2 className="font-semibold text-slate-900">Video của bạn</h2><p className="text-xs text-slate-500">Chọn tệp từ thiết bị</p></div>
      </div>
      <label
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files[0]); }}
        className={`flex min-h-48 cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-4 py-8 text-center text-sm transition ${drag ? "border-indigo-500 bg-indigo-50" : "border-slate-200 bg-slate-50/60 hover:border-indigo-300 hover:bg-indigo-50/40"}`}
      >
        <input data-testid="upload-input" type="file" accept=".mp4,.mkv,.mov,.webm,video/*" className="sr-only" onChange={(e) => pick(e.target.files?.[0])} />
        <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl bg-white text-indigo-600 shadow-sm"><Icon name="upload" className="h-5 w-5" /></span>
        {file ? <span className="break-all font-semibold text-slate-800">{file.name}</span> : <span className="font-semibold text-slate-700">Kéo thả video vào đây, hoặc <span className="text-indigo-600">bấm để chọn</span></span>}
        <span className="mt-2 text-xs text-slate-500">Hỗ trợ MP4, MKV, MOV và WEBM</span>
      </label>

      <div className="mb-4 mt-7 flex items-center gap-3">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600"><Icon name="sliders" className="h-5 w-5" /></span>
        <div><h2 className="font-semibold text-slate-900">Tùy chọn xử lý</h2><p className="text-xs text-slate-500">Thiết lập trước khi bắt đầu</p></div>
      </div>
      <div className="grid gap-5 text-sm sm:grid-cols-2">
        <label className="block sm:col-span-2">
          <span className="mb-1 block text-stone-600">Cách lấy nội dung tiếng Trung</span>
          <select value={options.subtitle_source ?? "audio"} onChange={(e) => {
            const source = e.currentTarget.value;
            if (source === "audio" || source === "ocr" || source === "compare") {
              setOptions({ ...options, subtitle_source: source });
            }
          }} className="field w-full">
            <option value="audio">Nghe lời thoại rồi dịch</option>
            <option value="ocr">Chỉ đọc chữ phụ đề trên video rồi dịch (macOS)</option>
            <option value="compare">Lấy cả lời thoại và chữ trên video, chọn bản trước khi dịch (macOS)</option>
          </select>
        </label>
        <div className="sm:col-span-2">
          <TranslationModeSelect value={options.translation_mode ?? "separate"}
            onChange={(translation_mode) => setOptions({ ...options, translation_mode })} />
        </div>
        <label className="block">
          <span className="mb-1 block text-stone-600">Cỡ chữ phụ đề</span>
          <input type="number" min={10} max={60} value={options.font_size} aria-label="Cỡ chữ"
            onChange={(e) => setOptions({ ...options, font_size: Number(e.target.value) })}
            className="field w-24" />
        </label>
        <div>
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={m.enabled} onChange={(e) => setOptions({ ...options, mask: { ...m, enabled: e.target.checked } })} />
            <span>Làm mờ chữ Trung có sẵn trên video</span>
          </label>
          {m.enabled && (
            <div className="mt-2 flex gap-3 text-xs text-stone-600">
              <label>Vị trí từ trên (0–1)
                <input type="number" step={0.01} min={0} max={1} value={m.y} aria-label="Vị trí vùng mờ"
                  onChange={(e) => setOptions({ ...options, mask: { ...m, y: Number(e.target.value) } })}
                  className="ml-1 w-16 rounded border border-stone-300 px-1 py-0.5" />
              </label>
              <label>Cao (0–1)
                <input type="number" step={0.01} min={0.01} max={1} value={m.height} aria-label="Chiều cao vùng mờ"
                  onChange={(e) => setOptions({ ...options, mask: { ...m, height: Number(e.target.value) } })}
                  className="ml-1 w-16 rounded border border-stone-300 px-1 py-0.5" />
              </label>
            </div>
          )}
        </div>
      </div>

      {error && <p role="alert" className="mt-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {busy && (
        <div className="mt-5">
          <div className="h-2 overflow-hidden rounded-full bg-stone-200"><div className="h-full bg-sky-600" style={{ width: `${pct}%` }} /></div>
          <p className="mt-1 text-xs text-stone-600">Đang tải lên… {pct}%</p>
        </div>
      )}
      <div className="mt-6 flex justify-end border-t border-slate-100 pt-5">
        <button data-testid="start-button" disabled={!file || busy} onClick={start} className="btn-primary w-full sm:w-auto">
          Bắt đầu <Icon name="arrow" className="h-4 w-4" />
        </button>
      </div>
      </div>
      <aside className="surface space-y-5 p-5">
        <div><p className="eyebrow">Quy trình</p><h2 className="mt-1 font-semibold text-slate-900">Từ video đến bản dịch</h2></div>
        <ol className="space-y-4">
          {[
            ["01", "Chọn video", "Tải tệp và chọn nguồn nội dung."],
            ["02", "Duyệt bản dịch", "Kiểm tra câu chữ và thời gian."],
            ["03", "Xuất kết quả", "Tạo phụ đề hoặc bản lồng tiếng."],
          ].map(([number, title, detail]) => (
            <li key={number} className="flex gap-3">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-[10px] font-bold text-indigo-600">{number}</span>
              <span><span className="block text-sm font-semibold text-slate-800">{title}</span><span className="mt-0.5 block text-xs leading-5 text-slate-500">{detail}</span></span>
            </li>
          ))}
        </ol>
      </aside>
      </div>
    </section>
  );
}

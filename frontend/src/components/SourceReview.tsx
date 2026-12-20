import { useEffect, useState } from "react";
import { api, type Job, type Segment, type Source } from "../api/client";
import { fmtTime } from "../lib";

const LABELS = { audio: "Bản từ lời thoại", ocr: "Bản từ chữ trên video" };
const SOURCES: Source[] = ["audio", "ocr"];

export function SourceReview({ id, onChoose, onSeek }: {
  id: string; onChoose: (job: Job) => void; onSeek: (ms: number) => void;
}) {
  const [sources, setSources] = useState<Record<Source, Segment[]> | null>(null);
  const [selected, setSelected] = useState<Source | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api.getSources(id).then((result) => { if (active) setSources(result); }).catch((e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được hai bản nội dung.");
    });
    return () => { active = false; };
  }, [id]);

  async function confirm() {
    if (!selected) return;
    setBusy(true);
    setError("");
    try { onChoose(await api.chooseSource(id, selected)); }
    catch (e) { setError(e instanceof Error ? e.message : "Không chọn được nguồn để dịch."); }
    finally { setBusy(false); }
  }

  return (
    <section className="surface space-y-3 p-5 text-sm">
      <h2 className="font-semibold">So sánh hai bản tiếng Trung</h2>
      <p className="text-stone-600">Bấm vào mốc thời gian để xem lại. Chọn một bản để mở trong trình chỉnh sửa, chưa dịch ngay.</p>
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {!sources && !error && <p>Đang tải hai bản nội dung…</p>}
      {sources && (
        <fieldset disabled={busy} className="grid gap-3 sm:grid-cols-2">
          <legend className="sr-only">Bản nội dung để dịch</legend>
          {SOURCES.map((source) => (
            <div key={source} className="min-w-0 rounded-xl border border-slate-200">
              <label className="flex items-center gap-2 border-b border-stone-200 p-2 font-medium">
                <input type="radio" name="source" checked={selected === source}
                  disabled={!sources[source].length} onChange={() => setSelected(source)} />
                {LABELS[source]}
              </label>
              <ul className="max-h-96 divide-y divide-stone-100 overflow-auto">
                {sources[source].map((s) => (
                  <li key={s.idx} className="p-2">
                    <button className="mr-2 font-mono text-xs text-sky-700 hover:underline"
                      onClick={() => onSeek(s.start_ms)}>{fmtTime(s.start_ms)}</button>
                    <span>{s.zh}</span>
                  </li>
                ))}
              </ul>
              {!sources[source].length && <p className="p-2">
                {source === "ocr" ? "Không tìm thấy chữ Trung ở nửa dưới video." : "Không nhận được lời thoại."}
              </p>}
            </div>
          ))}
        </fieldset>
      )}
      <button disabled={!selected || busy} onClick={confirm}
        className="btn-primary">Dùng bản đã chọn</button>
    </section>
  );
}

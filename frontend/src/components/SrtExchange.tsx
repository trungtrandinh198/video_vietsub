import { useRef, useState } from "react";
import type { Segment } from "../api/client";
import { fmtTime, parseSubtitleTime } from "../lib";
import { Icon } from "./Icon";

function timestamp(ms: number) {
  const hours = String(Math.floor(ms / 3600000)).padStart(2, "0");
  return `${hours}:${fmtTime(ms % 3600000).replace(".", ",")}`;
}

function serialize(rows: Segment[], language: "zh" | "vi") {
  return rows.map((row, i) => {
    const time = `${timestamp(row.start_ms)} --> ${timestamp(row.end_ms)}`;
    return `${i + 1}\n${time}\n${row[language].trim().replace(/\n\s*\n/g, "\n")}`;
  }).join("\n\n");
}

function translations(text: string, rows: Segment[]) {
  const blocks = text.replace(/\r\n?/g, "\n").trim().split(/\n(?:[ \t]*\n)+/);
  if (blocks.length !== rows.length) {
    throw new Error(`Cần ${rows.length} đoạn SRT, nhận được ${blocks.length}. Kiểm tra dòng trống giữa các đoạn.`);
  }
  return blocks.map((block, i) => {
    const [number, timeline, ...lines] = block.split("\n");
    if (number.trim() !== String(i + 1)) throw new Error(`Đoạn ${i + 1}: sai số thứ tự.`);
    const times = timeline?.split("-->");
    if (times?.length !== 2 || parseSubtitleTime(times[0]) !== rows[i].start_ms
        || parseSubtitleTime(times[1]) !== rows[i].end_ms) {
      throw new Error(`Đoạn ${i + 1}: thời gian không khớp với bản gốc.`);
    }
    const vi = lines.join("\n").trim();
    if (!vi || lines.some((line) => line.includes("-->"))) {
      throw new Error(`Đoạn ${i + 1}: thiếu bản dịch hoặc thiếu dòng trống phân cách.`);
    }
    return vi;
  });
}

export function SrtExchange({ segments, disabled, onApply }: {
  segments: Segment[]; disabled: boolean; onApply: (rows: Segment[]) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const source = useRef<HTMLTextAreaElement>(null);
  const target = useRef<HTMLTextAreaElement>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [zh, setZh] = useState("");
  const [vi, setVi] = useState("");
  const rows = segments.filter((row) => !row.excluded);

  function open() {
    setZh(serialize(rows, "zh"));
    setVi(serialize(rows, "vi"));
    setError("");
    setMessage("");
    dialog.current?.showModal();
  }

  async function copy(field: HTMLTextAreaElement | null, language: string) {
    if (!field) return;
    field.select();
    setError("");
    try {
      await navigator.clipboard.writeText(field.value);
      setMessage(`Đã sao chép SRT tiếng ${language}.`);
    } catch {
      setMessage("Đã chọn văn bản. Nhấn ⌘C hoặc Ctrl+C để sao chép thủ công.");
    }
  }

  function apply() {
    let values: string[];
    try {
      values = translations(vi, rows);
    } catch (e) {
      if (!(e instanceof Error)) throw e;
      setMessage("");
      setError(e.message);
      return;
    }
    if (rows.some((row, i) => row.vi !== values[i])) {
      let i = 0;
      onApply(segments.map((row) => row.excluded ? row : { ...row, vi: values[i++] }));
    }
    dialog.current?.close();
  }

  return <>
    <button type="button" className="btn-secondary px-2.5 py-1.5 text-xs" disabled={disabled || !rows.length} onClick={open}
      aria-label="Sao chép / Dán SRT" title="Sao chép / Dán SRT">
      <Icon name="copy" className="size-4" />SRT
    </button>
    <dialog ref={dialog} aria-labelledby="srt-title"
      className="m-auto w-[min(96vw,68rem)] rounded-xl p-5 text-slate-800 shadow-xl backdrop:bg-slate-900/50">
      <h2 id="srt-title" className="text-lg font-semibold">Phụ đề song ngữ · {rows.length} đoạn SRT</h2>
      <p className="my-3 text-sm">Sao chép bản Trung để dịch. Giữ nguyên số thứ tự và thời gian, rồi dán đè toàn bộ bản Việt.
        Các dòng đã loại không nằm trong hai bản này.</p>
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <label htmlFor="zh-srt" className="font-medium">SRT tiếng Trung</label>
          <textarea id="zh-srt" className="field my-2 h-[42vh] w-full bg-slate-50 font-mono text-sm"
            readOnly value={zh} ref={source} />
          <button type="button" className="btn-secondary" onClick={() => copy(source.current, "Trung")}>Sao chép bản Trung</button>
        </div>
        <div>
          <label htmlFor="vi-srt" className="font-medium">SRT tiếng Việt</label>
          <textarea id="vi-srt" className="field my-2 h-[42vh] w-full font-mono text-sm" ref={target}
            value={vi} onChange={(e) => { setVi(e.target.value); setError(""); setMessage(""); }} />
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary" onClick={() => {
              target.current?.focus(); target.current?.select();
            }}>Chọn hết để dán</button>
            <button type="button" className="btn-secondary" onClick={() => copy(target.current, "Việt")}>Sao chép bản Việt</button>
          </div>
        </div>
      </div>
      {error && <p role="alert" className="mt-3 text-red-700">{error}</p>}
      {message && <p role="status" className="mt-3 text-emerald-700">{message}</p>}
      <div className="mt-4 flex justify-end gap-2">
        <button type="button" className="btn-secondary" onClick={() => dialog.current?.close()}>Hủy</button>
        <button type="button" className="btn-primary" disabled={disabled || !vi.trim()} onClick={apply}>Áp dụng vào bản nháp</button>
      </div>
    </dialog>
  </>;
}

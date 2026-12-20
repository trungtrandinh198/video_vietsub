import { useEffect, useRef } from "react";
import type { DubLine, Segment } from "../api/client";
import { Icon } from "./Icon";
import { dubFit, fmtSeconds, fmtSpeed, fmtTime, MAX_DUB_SPEED, MIN_DUB_SPEED, parseSubtitleTime, segmentWarnings } from "../lib";

type Props = {
  segments: Segment[];
  activeIdx: number;
  disabled?: boolean;
  translatingIdx?: number | null;
  onTranslate?: (idx: number) => void;
  onChange: (idx: number, vi: string) => void;
  onSelect: (idx: number) => void;
  dubLines?: Record<number, DubLine>;
  onDubSpeed?: (idx: number, speed: number | null) => void;
  timeDrafts?: Record<number, { start?: string; end?: string }>;
  onTimeChange?: (idx: number, field: "start" | "end", value: string) => void;
  onUseCurrentTime?: (idx: number, field: "start" | "end") => void;
  onExclude?: (idx: number, value: boolean) => void;
  defaultVoice?: string;
};

function DubSpeed({ s, line, disabled, onDubSpeed, voice }: {
  s: Segment; line?: DubLine; disabled?: boolean; onDubSpeed: (idx: number, speed: number | null) => void;
  voice?: string;
}) {
  // Báo cáo chỉ đúng khi câu chưa bị sửa sau lần lồng tiếng gần nhất.
  const report = line && line.vi === s.vi && (!line.voice || line.voice === voice) ? line : undefined;
  const fit = report && dubFit(report);
  const overflow = !!fit && fit.overflowMs > 50;
  if (!overflow && !s.dub_speed && !(report && report.speed > 1)) return null;
  const pending = report && (s.dub_speed ?? 1) !== report.speed;
  return (
    <div className="mt-1 space-y-1 text-xs" onClick={(e) => e.stopPropagation()}>
      {overflow && fit && report && (
        <p className="text-amber-700">
          Giọng đọc {fmtSeconds(report.voice_ms)} giây, khung {fmtSeconds(report.slot_ms)} giây: đè lên câu sau{" "}
          {fmtSeconds(fit.overflowMs)} giây.{!fit.fits && ` Kể cả ${fmtSpeed(MAX_DUB_SPEED)} vẫn đè, nên rút gọn câu.`}
        </p>
      )}
      {!overflow && report && report.speed > 1 && !pending && (
        <p className="text-emerald-700">Đọc {fmtSpeed(report.speed)}, vừa khung.</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-1 text-stone-600">
          Tốc độ đọc
          <input type="number" min={MIN_DUB_SPEED} max={MAX_DUB_SPEED} step={0.05} placeholder="1"
            value={s.dub_speed ?? ""} disabled={disabled} aria-label={`Tốc độ đọc dòng ${s.idx + 1}`}
            onChange={(e) => {
              const v = e.currentTarget.valueAsNumber;
              onDubSpeed(s.idx, Number.isFinite(v) && v > MIN_DUB_SPEED
                ? Math.min(MAX_DUB_SPEED, Math.round(v * 100) / 100) : null);
            }}
            className="w-16 rounded border border-stone-300 px-1 py-0.5" />
          x
        </label>
        {overflow && fit && fit.speed !== s.dub_speed && (
          <button type="button" disabled={disabled} onClick={() => onDubSpeed(s.idx, fit.speed)}
            className="rounded border border-amber-600 px-2 py-0.5 text-amber-800 disabled:opacity-40">
            Tăng tốc vừa khung ({fmtSpeed(fit.speed)})
          </button>
        )}
        {pending && <span className="text-stone-500">Tạo lại MP4 lồng tiếng để áp dụng.</span>}
      </div>
    </div>
  );
}

export function SubtitleTable({
  segments, activeIdx, disabled, translatingIdx, onTranslate, onChange, onSelect, dubLines, onDubSpeed,
  timeDrafts, onTimeChange, onUseCurrentTime, onExclude, defaultVoice,
}: Props) {
  const rowRefs = useRef<Record<number, HTMLTableRowElement | null>>({});
  const containerRef = useRef<HTMLDivElement>(null);
  const headerRef = useRef<HTMLTableSectionElement>(null);
  useEffect(() => {
    const row = rowRefs.current[activeIdx];
    const container = containerRef.current;
    if (!row || !container) return;
    const rowBounds = row.getBoundingClientRect();
    const containerBounds = container.getBoundingClientRect();
    const top = containerBounds.top + (headerRef.current?.getBoundingClientRect().height ?? 0);
    if (rowBounds.top < top) container.scrollTop += rowBounds.top - top;
    else if (rowBounds.bottom > containerBounds.bottom) container.scrollTop += rowBounds.bottom - containerBounds.bottom;
  }, [activeIdx]);

  return (
    <div ref={containerRef} className="relative max-h-[65vh] overflow-auto">
    <table className="w-full table-fixed border-collapse text-sm sm:min-w-[540px] max-sm:block max-sm:[&_tbody]:block max-sm:[&_thead]:sr-only">
      <thead ref={headerRef} className="sticky top-0 z-10 bg-slate-50 text-left text-xs text-slate-500">
        <tr>
          <th className="w-11 text-center font-medium">#</th>
          <th className="w-36 px-2 py-2.5 font-medium">Bắt đầu / Kết thúc</th>
          <th className="w-[28%] px-2 py-2 font-medium">Tiếng Trung</th>
          <th className="px-2 py-2 font-medium">Tiếng Việt</th>
          <th className="w-11"><span className="sr-only">Thao tác</span></th>
        </tr>
      </thead>
      <tbody>
        {segments.map((s) => {
          const warns = segmentWarnings(s.vi, s.start_ms, s.end_ms);
          const untranslated = /\p{Unified_Ideograph}|\p{Script=Han}/u.test(s.vi);
          const active = s.idx === activeIdx;
          return (
            <tr
              key={s.idx}
              ref={(el) => { rowRefs.current[s.idx] = el; }}
              data-testid="segment-row"
              aria-current={active}
              onClick={() => onSelect(s.idx)}
              className={`cursor-pointer border-b border-slate-100 align-top max-sm:grid max-sm:grid-cols-[2rem_minmax(0,1fr)_2.5rem] ${active ? "bg-indigo-50 shadow-[inset_3px_0_#4f46e5]" : "hover:bg-slate-50"}`}
            >
              <td className="py-3 text-center">
                <span className={`inline-block min-w-6 rounded-md px-1 py-0.5 text-xs font-medium tabular-nums ${
                  active ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-500"}`}>{s.idx + 1}</span>
                {s.excluded && <span className="block text-xs text-amber-700">Bỏ</span>}
              </td>
              <td className="px-1 py-2 font-mono text-xs tabular-nums text-slate-600 max-sm:grid max-sm:grid-cols-2 max-sm:[&>div]:min-w-0">
              {(["start", "end"] as const).map((field) => {
                const value = timeDrafts?.[s.idx]?.[field] ?? fmtTime(field === "start" ? s.start_ms : s.end_ms);
                const invalid = parseSubtitleTime(value) === null;
                return (
                  <div key={field} className="flex flex-wrap items-center gap-0.5">
                    {onTimeChange ? (
                      <input type="text" inputMode="decimal" value={value} disabled={disabled}
                        aria-label={`${field === "start" ? "Bắt đầu" : "Kết thúc"} dòng ${s.idx + 1}`}
                        aria-invalid={invalid} onClick={(e) => e.stopPropagation()}
                        onChange={(e) => onTimeChange(s.idx, field, e.currentTarget.value)}
                        title={field === "start" ? "Bắt đầu · mm:ss.mmm" : "Kết thúc · mm:ss.mmm"}
                        className="min-w-0 flex-1 rounded-md border border-transparent px-1.5 py-1 hover:border-slate-200 focus:border-indigo-400 focus:bg-white aria-[invalid=true]:border-red-600" />
                    ) : value}
                    {onUseCurrentTime && <button type="button" disabled={disabled}
                      aria-label={`Lấy thời gian video làm ${field === "start" ? "bắt đầu" : "kết thúc"} dòng ${s.idx + 1}`}
                      onClick={(e) => { e.stopPropagation(); onUseCurrentTime(s.idx, field); }}
                      title={`Lấy thời gian video làm ${field === "start" ? "bắt đầu" : "kết thúc"}`}
                      className="editor-icon size-7">
                      <Icon name="clock" />
                    </button>}
                    {invalid && <span className="text-red-700">Dùng mm:ss.mmm</span>}
                  </div>
                );
              })}
              </td>
              <td className={`break-words px-2 py-3 leading-6 max-sm:col-span-2 max-sm:py-0 ${s.excluded ? "text-slate-400 line-through" : "text-slate-800"}`}>
                {s.zh}
              </td>
              <td className="px-2 py-2 max-sm:col-span-3">
                <textarea
                  data-testid="vi-input"
                  aria-label={`Phụ đề tiếng Việt dòng ${s.idx + 1}`}
                  value={s.vi}
                  disabled={disabled}
                  rows={2}
                  onChange={(e) => onChange(s.idx, e.target.value)}
                  onFocus={() => onSelect(s.idx)}
                  className={`block w-full resize-y rounded-lg border bg-white px-2.5 py-1.5 ${untranslated || warns.length ? "border-amber-500" : "border-slate-200"} focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100`}
                />
                {untranslated && <p className="text-xs text-amber-700">Bản dịch còn chữ Hán.</p>}
                {warns.includes("too_long") && <p className="text-xs text-amber-700">Dòng quá dài, nên rút gọn.</p>}
                {warns.includes("too_fast") && <p className="text-xs text-amber-700">Đọc quá nhanh (trên 20 ký tự/giây).</p>}
                {!s.excluded && onDubSpeed && <DubSpeed s={s} line={dubLines?.[s.idx]} disabled={disabled}
                  onDubSpeed={onDubSpeed} voice={defaultVoice} />}
              </td>
              <td className="py-1.5 pr-2 text-center max-sm:col-start-3 max-sm:row-span-2 max-sm:row-start-1">
                {onTranslate && s.zh.trim() && (
                  <button type="button" disabled={disabled} aria-label={`${s.vi.trim() ? "Dịch lại" : "Dịch"} dòng ${s.idx + 1}`}
                    title={s.vi.trim() ? "Dịch lại dòng này" : "Dịch dòng này"} className="editor-icon text-indigo-600"
                    onClick={(event) => { event.stopPropagation(); onTranslate(s.idx); }}>
                    <Icon name={s.vi.trim() || translatingIdx === s.idx ? "refresh" : "translate"} className={translatingIdx === s.idx ? "animate-spin" : ""} />
                  </button>
                )}
                {onExclude && <label className="editor-icon relative cursor-pointer has-checked:bg-amber-100 has-checked:text-amber-800 has-focus-visible:outline-2 has-focus-visible:outline-indigo-600"
                  title={s.excluded ? "Bật lại dòng này" : "Loại khỏi phụ đề và lồng tiếng"} onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" className="sr-only" checked={!!s.excluded} disabled={disabled}
                    aria-label={`Loại dòng ${s.idx + 1} khỏi phụ đề và lồng tiếng`}
                    onChange={(e) => onExclude(s.idx, e.currentTarget.checked)} />
                  <Icon name={s.excluded ? "check" : "hide"} />
                </label>}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
    </div>
  );
}

import { useEffect, useRef } from "react";
import type { DubCharacter, DubLine, Segment } from "../api/client";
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
  characters?: DubCharacter[];
  selectedRows?: number[];
  onSelectRow?: (idx: number, selected: boolean) => void;
  onCharacterChange?: (idx: number, character: string | null) => void;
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
  timeDrafts, onTimeChange, onUseCurrentTime, onExclude, characters = [], selectedRows = [],
  onSelectRow, onCharacterChange, defaultVoice,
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
    <div ref={containerRef} className="surface max-h-[70vh] overflow-auto">
    <table className="w-full min-w-[720px] table-fixed border-collapse text-sm">
      <thead ref={headerRef} className="sticky top-0 z-10 bg-slate-50 text-left text-xs text-slate-500">
        <tr>
          <th className="w-24 px-2 py-2 font-medium">Bắt đầu</th>
          <th className="w-24 px-2 py-2 font-medium">Kết thúc</th>
          <th className="w-1/3 px-2 py-2 font-medium">Tiếng Trung</th>
          <th className="px-2 py-2 font-medium">Tiếng Việt (sửa được)</th>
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
              className={`cursor-pointer border-b border-slate-100 align-top ${active ? "bg-indigo-50" : "hover:bg-slate-50"}`}
            >
              {(["start", "end"] as const).map((field) => {
                const value = timeDrafts?.[s.idx]?.[field] ?? fmtTime(field === "start" ? s.start_ms : s.end_ms);
                const invalid = parseSubtitleTime(value) === null;
                return (
                  <td key={field} className="px-1 py-2 font-mono text-xs tabular-nums text-stone-600">
                    {onTimeChange ? (
                      <input type="text" inputMode="decimal" value={value} disabled={disabled}
                        aria-label={`${field === "start" ? "Bắt đầu" : "Kết thúc"} dòng ${s.idx + 1}`}
                        aria-invalid={invalid} onClick={(e) => e.stopPropagation()}
                        onChange={(e) => onTimeChange(s.idx, field, e.currentTarget.value)}
                        className="w-full rounded border border-stone-300 px-1 py-1 aria-[invalid=true]:border-red-600" />
                    ) : value}
                    {onUseCurrentTime && <button type="button" disabled={disabled}
                      aria-label={`Lấy thời gian video làm ${field === "start" ? "bắt đầu" : "kết thúc"} dòng ${s.idx + 1}`}
                      onClick={(e) => { e.stopPropagation(); onUseCurrentTime(s.idx, field); }}
                      className="mt-1 rounded border border-stone-300 px-1 py-0.5 font-sans text-sky-800 disabled:opacity-40">
                      Dùng mốc video
                    </button>}
                    {invalid && <span className="text-red-700">Dùng mm:ss.mmm</span>}
                  </td>
                );
              })}
              <td className="px-2 py-2 text-stone-800">
                {s.zh}
                {onSelectRow && <label className="mt-2 flex items-center gap-1 text-xs text-stone-700"
                  onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" checked={selectedRows.includes(s.idx)} disabled={disabled}
                    aria-label={`Chọn dòng ${s.idx + 1} để gán nhân vật`}
                    onChange={(e) => onSelectRow(s.idx, e.currentTarget.checked)} />
                  Chọn dòng
                </label>}
                {onCharacterChange && <label className="mt-2 block text-xs text-stone-700"
                  onClick={(e) => e.stopPropagation()}>
                  Nhân vật
                  <select value={s.dub_character ?? ""} disabled={disabled}
                    aria-label={`Nhân vật dòng ${s.idx + 1}`}
                    onChange={(e) => onCharacterChange(s.idx, e.currentTarget.value || null)}
                    className="field mt-1 w-full">
                    <option value="">Giọng mặc định</option>
                    {characters.map((character) => <option key={character.id} value={character.id}>{character.name}</option>)}
                  </select>
                </label>}
                {onExclude && <label className="mt-2 flex items-center gap-1 text-xs text-stone-700"
                  onClick={(e) => e.stopPropagation()}>
                  <input type="checkbox" checked={!!s.excluded} disabled={disabled}
                    aria-label={`Loại dòng ${s.idx + 1} khỏi phụ đề và lồng tiếng`}
                    onChange={(e) => onExclude(s.idx, e.currentTarget.checked)} />
                  Loại dòng này
                </label>}
              </td>
              <td className="px-2 py-1">
                <textarea
                  data-testid="vi-input"
                  aria-label={`Phụ đề tiếng Việt dòng ${s.idx + 1}`}
                  value={s.vi}
                  disabled={disabled}
                  rows={2}
                  onChange={(e) => onChange(s.idx, e.target.value)}
                  onFocus={() => onSelect(s.idx)}
                  className={`w-full resize-y rounded-lg border bg-white px-2 py-1.5 ${untranslated || warns.length ? "border-amber-500" : "border-slate-200"} focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100`}
                />
                {untranslated && <p className="text-xs text-amber-700">Bản dịch còn chữ Hán.</p>}
                {warns.includes("too_long") && <p className="text-xs text-amber-700">Dòng quá dài, nên rút gọn.</p>}
                {warns.includes("too_fast") && <p className="text-xs text-amber-700">Đọc quá nhanh (trên 20 ký tự/giây).</p>}
                {onTranslate && s.zh.trim() && (
                  <button type="button" disabled={disabled} aria-label={`Dịch lại dòng ${s.idx + 1}`}
                    className="mt-1 rounded-md border border-indigo-200 px-2 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-50 disabled:opacity-40"
                    onClick={(event) => { event.stopPropagation(); onTranslate(s.idx); }}>
                    {translatingIdx === s.idx ? "Đang dịch…" : "Dịch lại"}
                  </button>
                )}
                {!s.excluded && onDubSpeed && <DubSpeed s={s} line={dubLines?.[s.idx]} disabled={disabled}
                  onDubSpeed={onDubSpeed} voice={characters.find((c) => c.id === s.dub_character)?.voice ?? defaultVoice} />}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
    </div>
  );
}

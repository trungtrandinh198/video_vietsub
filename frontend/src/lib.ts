import type { JobStatus, Segment, SpeakerTurn } from "./api/client";

export const ALLOWED_EXT = [".mp4", ".mkv", ".mov", ".webm"];
export const MAX_LINE_CHARS = 42;
export const MAX_CPS = 20;

export function hasAllowedExt(name: string): boolean {
  const i = name.lastIndexOf(".");
  return i >= 0 && ALLOWED_EXT.includes(name.slice(i).toLowerCase());
}

export function fmtTime(ms: number): string {
  const total = Math.max(0, Math.round(ms));
  const m = Math.floor(total / 60000);
  const s = Math.floor((total % 60000) / 1000);
  const milli = total % 1000;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(milli).padStart(3, "0")}`;
}

export function parseSubtitleTime(value: string): number | null {
  const match = /^(?:(\d+):)?(\d+):([0-5]\d)(?:[.,](\d{1,3}))?$/.exec(value.trim());
  if (!match || (match[1] !== undefined && Number(match[2]) > 59)) return null;
  const ms = ((Number(match[1] ?? 0) * 60 + Number(match[2])) * 60 + Number(match[3])) * 1000
    + Number((match[4] ?? "").padEnd(3, "0"));
  return Number.isSafeInteger(ms) ? ms : null;
}

export function fmtDateTime(iso: string): string {
  const date = new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(iso) ? iso : `${iso}Z`);
  return new Intl.DateTimeFormat("vi-VN", { dateStyle: "short", timeStyle: "short" }).format(date);
}

export const STATUS_LABEL: Record<JobStatus, string> = {
  queued: "Đang chờ",
  extracting: "Tách âm thanh",
  transcribing: "Nhận dạng tiếng Trung",
  source_review: "Chờ chọn nguồn để dịch",
  translating: "Đang dịch",
  review: "Chờ duyệt phụ đề",
  render_queued: "Chờ xuất video",
  rendering: "Đang xuất video",
  done: "Hoàn tất",
  failed: "Lỗi",
};

export const isRunning = (s: JobStatus) =>
  ["queued", "extracting", "transcribing", "translating", "render_queued", "rendering"].includes(s);

export type Warning = "too_long" | "too_fast";

export function segmentWarnings(vi: string, startMs: number, endMs: number): Warning[] {
  const w: Warning[] = [];
  if (vi.length > 2 * MAX_LINE_CHARS) w.push("too_long");
  const dur = (endMs - startMs) / 1000;
  if (dur > 0 && vi.length / dur > MAX_CPS) w.push("too_fast");
  return w;
}

export function activeIndex(segs: { start_ms: number; end_ms: number }[], tMs: number): number {
  return segs.findIndex((s) => tMs >= s.start_ms && tMs < s.end_ms);
}

export function matchSpeakers(segments: Segment[], turns: SpeakerTurn[]): Map<number, string> {
  const matches = new Map<number, string>();
  for (const segment of segments) {
    if (segment.excluded || segment.dub_character || segment.end_ms <= segment.start_ms) continue;
    const intervals = new Map<string, [number, number][]>();
    for (const turn of turns) {
      const start = Math.max(segment.start_ms, turn.start_ms);
      const end = Math.min(segment.end_ms, turn.end_ms);
      if (end > start) intervals.set(turn.speaker, [...(intervals.get(turn.speaker) ?? []), [start, end]]);
    }
    const durations = [...intervals].map(([speaker, ranges]) => {
      ranges.sort((a, b) => a[0] - b[0]);
      let total = 0, end = -1;
      for (const [a, b] of ranges) {
        total += Math.max(0, b - Math.max(a, end));
        end = Math.max(end, b);
      }
      return { speaker, total };
    }).sort((a, b) => b.total - a.total);
    const best = durations[0], second = durations[1];
    if (best && best.total >= 200 && best.total >= (segment.end_ms - segment.start_ms) * 0.5
        && (!second || second.total < best.total * 0.3)) {
      matches.set(segment.idx, best.speaker);
    }
  }
  return matches;
}

export function wrapLines(text: string, max = MAX_LINE_CHARS): string[] {
  const words = text.split(/\s+/).filter(Boolean);
  const joined = words.join(" ");
  if (!joined) return [];
  if (joined.length <= max) return [joined];
  let best: { over: boolean; diff: number; lines: string[] } | null = null;
  for (let i = 1; i < words.length; i++) {
    const a = words.slice(0, i).join(" ");
    const b = words.slice(i).join(" ");
    const cand = { over: Math.max(a.length, b.length) > max, diff: Math.abs(a.length - b.length), lines: [a, b] };
    if (!best || (cand.over ? 1 : 0) < (best.over ? 1 : 0) || (cand.over === best.over && cand.diff < best.diff)) best = cand;
  }
  return best ? best.lines : [joined];
}

export const TRANSLATION_MODE_LABEL = {
  separate: "Dịch riêng từng câu (kèm vài câu trước)",
  joint: "Dịch chung cả đoạn (gửi toàn bộ câu và thời gian)",
} as const;

export const MIN_DUB_SPEED = 1;
export const MAX_DUB_SPEED = 3;

/** Tốc độ (làm tròn lên 0,05) để giọng đọc vừa khoảng trống tới câu sau. */
export function dubFit(line: { slot_ms: number; natural_ms: number; voice_ms: number }) {
  const needed = line.slot_ms > 0 ? line.natural_ms / line.slot_ms : Infinity;
  return {
    overflowMs: Math.max(0, line.voice_ms - line.slot_ms),
    speed: Math.min(MAX_DUB_SPEED, Math.max(MIN_DUB_SPEED, Math.ceil(needed * 20 - 1e-9) / 20)),
    fits: needed <= MAX_DUB_SPEED,
  };
}

export const fmtSeconds = (ms: number) => (ms / 1000).toLocaleString("vi-VN", { maximumFractionDigits: 1 });
export const fmtSpeed = (speed: number) => speed.toLocaleString("vi-VN", { maximumFractionDigits: 2 }) + "x";

export const DUB_BACKGROUND_LABEL = {
  separate: "Tách nhạc nền, bỏ giọng gốc",
  duck: "Giữ âm thanh gốc, giảm khi có lời",
  none: "Tắt âm thanh gốc",
} as const;
export const DEFAULT_DUB_BACKGROUND_VOLUME = 25;

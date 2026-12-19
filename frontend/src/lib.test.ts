import { activeIndex, fmtTime, hasAllowedExt, matchSpeakers, segmentWarnings, wrapLines } from "./lib";

test("fmtTime", () => {
  expect(fmtTime(0)).toBe("00:00.000");
  expect(fmtTime(65_432)).toBe("01:05.432");
});

test("hasAllowedExt", () => {
  expect(hasAllowedExt("a.MP4")).toBe(true);
  expect(hasAllowedExt("a.exe")).toBe(false);
  expect(hasAllowedExt("noext")).toBe(false);
});

test("segmentWarnings", () => {
  expect(segmentWarnings("ngắn", 0, 2000)).toEqual([]);
  expect(segmentWarnings("x".repeat(100), 0, 20000)).toEqual(["too_long"]);
  expect(segmentWarnings("x".repeat(30), 0, 1000)).toEqual(["too_fast"]);
});

test("activeIndex", () => {
  const s = [{ start_ms: 0, end_ms: 1000 }, { start_ms: 1000, end_ms: 2000 }];
  expect(activeIndex(s, 1500)).toBe(1);
  expect(activeIndex(s, 5000)).toBe(-1);
});

test("chỉ gợi ý người nói khi thời gian khớp rõ và dòng chưa được gán", () => {
  const rows = [
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "", vi: "", edited: false },
    { idx: 1, start_ms: 1000, end_ms: 2000, zh: "", vi: "", edited: false },
    { idx: 2, start_ms: 2000, end_ms: 3000, zh: "", vi: "", edited: false },
    { idx: 3, start_ms: 3000, end_ms: 4000, zh: "", vi: "", edited: false, dub_character: "manual" },
    { idx: 4, start_ms: 4000, end_ms: 5000, zh: "", vi: "", edited: false, excluded: true },
  ];
  const turns = [
    { speaker: "A", start_ms: 0, end_ms: 600 }, { speaker: "A", start_ms: 100, end_ms: 600 },
    { speaker: "B", start_ms: 1000, end_ms: 1800 }, { speaker: "A", start_ms: 1650, end_ms: 1900 },
    { speaker: "A", start_ms: 3000, end_ms: 4000 }, { speaker: "B", start_ms: 4000, end_ms: 5000 },
  ];
  expect([...matchSpeakers(rows, turns)]).toEqual([[0, "A"]]);
});

test("wrapLines giữ đủ chữ", () => {
  const t = "Hôm nay chúng ta sẽ học cách làm một chiếc bánh thật ngon và đẹp mắt cho gia đình";
  const lines = wrapLines(t);
  expect(lines.length).toBeLessThanOrEqual(2);
  expect(lines.join(" ")).toBe(t);
});

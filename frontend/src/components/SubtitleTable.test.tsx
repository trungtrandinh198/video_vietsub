import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SubtitleTable } from "./SubtitleTable";
import type { Segment } from "../api/client";

const segs: Segment[] = [
  { idx: 0, start_ms: 0, end_ms: 2000, zh: "大家好", vi: "Chào mọi người", edited: false },
  { idx: 1, start_ms: 2000, end_ms: 3000, zh: "欢迎收看", vi: "x".repeat(40), edited: false },
];

test("F1: sửa chữ gọi onChange đúng idx", async () => {
  const onChange = vi.fn();
  render(<SubtitleTable segments={segs} activeIdx={-1} onChange={onChange} onSelect={() => {}} />);
  const inputs = screen.getAllByTestId("vi-input");
  expect(inputs).toHaveLength(2);
  await userEvent.type(inputs[0], "!");
  expect(onChange).toHaveBeenCalledWith(0, "Chào mọi người!");
});

test("bấm dòng gọi onSelect, dòng đang phát được đánh dấu", async () => {
  const onSelect = vi.fn();
  render(<SubtitleTable segments={segs} activeIdx={1} onChange={() => {}} onSelect={onSelect} />);
  const rows = screen.getAllByTestId("segment-row");
  expect(rows[1]).toHaveAttribute("aria-current", "true");
  await userEvent.click(rows[0]);
  expect(onSelect).toHaveBeenCalledWith(0);
});

test("cảnh báo đọc quá nhanh", () => {
  render(<SubtitleTable segments={segs} activeIdx={-1} onChange={() => {}} onSelect={() => {}} />);
  expect(screen.getByText(/trên 20 ký tự\/giây/)).toBeInTheDocument();
});

test("chỉ cuộn trong bảng khi dòng đang phát nằm ngoài vùng nhìn thấy", () => {
  const props = { segments: segs, onChange: () => {}, onSelect: () => {} };
  const { rerender } = render(<SubtitleTable {...props} activeIdx={-1} />);
  const table = screen.getByRole("table");
  const container = table.parentElement!;
  const header = table.querySelector("thead")!;
  const rows = screen.getAllByTestId("segment-row");
  vi.spyOn(container, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 100, 720, 300));
  vi.spyOn(header, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 100, 720, 40));
  vi.spyOn(rows[0], "getBoundingClientRect").mockReturnValue(new DOMRect(0, 380, 720, 60));
  vi.spyOn(rows[1], "getBoundingClientRect").mockReturnValue(new DOMRect(0, 120, 720, 60));

  rerender(<SubtitleTable {...props} activeIdx={0} />);
  expect(container.scrollTop).toBe(40);
  rerender(<SubtitleTable {...props} activeIdx={1} />);
  expect(container.scrollTop).toBe(20);
});

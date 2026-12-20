import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App";
import { api, DEFAULT_OPTIONS, type Job } from "../api/client";

afterEach(() => { vi.restoreAllMocks(); });

test("tìm và lọc video, mở chi tiết rồi xem nội dung OCR đã lưu", async () => {
  const date = "2026-12-19T08:30:00";
  const video: Job = {
    id: "clip", filename: "Nau-an.mp4", status: "done", progress: 100, failed_step: null, error: null,
    options: { ...DEFAULT_OPTIONS, subtitle_source: "ocr", dub_voice: "Ngọc Trân" },
    outputs: ["dub"], created_at: date, updated_at: date,
  };
  vi.spyOn(api, "listJobs").mockResolvedValue([
    video,
    { ...video, id: "other", filename: "Nau-an-loi.mp4", status: "failed" },
    { ...video, id: "third", filename: "Du-lich.mp4" },
  ]);
  vi.spyOn(api, "getVideoDetails").mockResolvedValue({
    job: video, media: { size_bytes: 4096, duration_ms: 5000, width: 640, height: 360, has_audio: true },
    media_error: null, transcript_sources: ["ocr"], segment_count: 1, has_translation: true,
    events: [{ id: 1, kind: "export_finished", message: "Đã xuất video", detail: "MP4 lồng tiếng · Ngọc Trân", created_at: date }],
  });
  const getTranscript = vi.spyOn(api, "getTranscript").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "文字", vi: "", edited: false },
  ]);
  vi.spyOn(api, "getCurrentUser").mockResolvedValue({ username: "test-admin" });
  render(<MemoryRouter initialEntries={["/jobs"]}><App /></MemoryRouter>);
  await screen.findByText("Du-lich.mp4");
  await userEvent.type(screen.getByRole("searchbox", { name: "Tìm theo tên video" }), "nau-an");
  expect(screen.queryByText("Du-lich.mp4")).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Lọc theo trạng thái"), "done");
  expect(screen.queryByText("Nau-an-loi.mp4")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("link", { name: "Chi tiết" }));

  expect(await screen.findByRole("heading", { name: "Lịch sử hoạt động" })).toBeVisible();
  expect(screen.getByText("640 × 360")).toBeVisible();
  expect(screen.getByText("MP4 lồng tiếng · Ngọc Trân")).toBeVisible();
  expect(screen.getByRole("link", { name: "Tải MP4 lồng tiếng" })).toHaveAttribute("href", "/api/jobs/clip/download?type=dub");
  expect(screen.queryByRole("link", { name: "Tải MP4 phụ đề" })).not.toBeInTheDocument();
  expect(getTranscript).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Chữ trên video (OCR)" }));
  expect(await within(await screen.findByRole("table")).findByText("文字")).toBeVisible();
  expect(getTranscript).toHaveBeenCalledWith("clip", "ocr");
});

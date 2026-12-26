import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api, DEFAULT_OPTIONS, type Job, type Segment } from "../api/client";
import { Editor } from "./Editor";

afterEach(() => { vi.restoreAllMocks(); localStorage.clear(); });
beforeEach(() => { vi.spyOn(api, "listDialectPacks").mockResolvedValue([]); });

const job: Job = {
  id: "clip", filename: "clip.mp4", status: "review", progress: 100, failed_step: null, error: null,
  options: DEFAULT_OPTIONS, created_at: "", updated_at: "",
};

function openEditor() {
  return render(
    <MemoryRouter initialEntries={["/jobs/clip"]}>
      <Routes><Route path="/jobs/:id" element={<Editor />} /></Routes>
    </MemoryRouter>,
  );
}

function mockTranslationDialog() {
  const dialog = screen.getByTestId("translation-dialog") as HTMLDialogElement;
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
}

test("nhận dạng lại cần xác nhận, không cho chạy khi có bản nháp chưa lưu", async () => {
  const rows = [{ idx: 0, start_ms: 0, end_ms: 1000, zh: "你好", vi: "Chào", edited: false }];
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue(rows);
  const recognize = vi.spyOn(api, "recognizeAgain").mockResolvedValue({ ...job, status: "queued" });
  vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
  openEditor();
  await screen.findByTestId("segment-row");
  await userEvent.click(screen.getByText("Nhận dạng lại nội dung / tạo lại SRT"));
  await userEvent.selectOptions(screen.getByLabelText("Nguồn nhận dạng"), "compare");
  await userEvent.click(screen.getByRole("button", { name: "Nhận dạng lại" }));
  expect(recognize).not.toHaveBeenCalled();
  fireEvent.change(screen.getByTestId("vi-input"), { target: { value: "Bản nháp" } });
  expect(screen.getByRole("button", { name: "Nhận dạng lại" })).toBeDisabled();
  fireEvent.change(screen.getByTestId("vi-input"), { target: { value: "Chào" } });
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  await userEvent.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledOnce();
  await userEvent.click(screen.getByRole("button", { name: "Nhận dạng lại" }));
  expect(recognize).toHaveBeenCalledWith("clip", "compare");
  expect(screen.queryByTestId("segment-row")).not.toBeInTheDocument();
});

test("sau khi nhận dạng lại xong tải nội dung mới thay cho bản dịch cũ", async () => {
  const old = [{ idx: 0, start_ms: 0, end_ms: 1000, zh: "旧", vi: "Bản cũ", edited: false }];
  const updated = [{ idx: 0, start_ms: 0, end_ms: 1200, zh: "新", vi: "", edited: false }];
  const getJob = vi.spyOn(api, "getJob").mockResolvedValue(job);
  const getSegments = vi.spyOn(api, "getSegments").mockResolvedValue(old);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "recognizeAgain").mockResolvedValue({ ...job, status: "queued" });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  openEditor();
  expect(await screen.findByTestId("vi-input")).toHaveValue("Bản cũ");
  await userEvent.click(screen.getByText("Nhận dạng lại nội dung / tạo lại SRT"));
  getJob.mockResolvedValue(job);
  getSegments.mockResolvedValue(updated);
  await userEvent.click(screen.getByRole("button", { name: "Nhận dạng lại" }));
  expect(await screen.findByText("新", {}, { timeout: 3500 })).toBeVisible();
  expect(screen.getByTestId("vi-input")).toHaveValue("");
  expect(screen.getByRole("button", { name: "Dịch tất cả" })).toBeVisible();
});

test("sao chép SRT Trung và chỉ thay bản nháp Việt khi khớp toàn bộ số thứ tự, thời gian", async () => {
  const user = userEvent.setup();
  const rows = [
    { idx: 0, start_ms: 0, end_ms: 1250, zh: "你好", vi: "Chào", edited: false, dub_speed: 1.1 },
    { idx: 1, start_ms: 1500, end_ms: 2000, zh: "跳过", vi: "Bỏ qua", edited: false, excluded: true },
    { idx: 2, start_ms: 3600001, end_ms: 3602300, zh: "再见", vi: "Tạm biệt", edited: false },
  ];
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue(rows);
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  const { container } = openEditor();
  const open = await screen.findByRole("button", { name: "Sao chép / Dán SRT" });
  await waitFor(() => expect(open).toBeEnabled());
  const dialog = container.querySelector("dialog")!;
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  await user.click(open);
  await user.click(screen.getByRole("button", { name: "Sao chép bản Trung" }));
  const original = "1\n00:00:00,000 --> 00:00:01,250\n你好\n\n2\n01:00:00,001 --> 01:00:02,300\n再见";
  expect(await navigator.clipboard.readText()).toBe(original);
  const target = screen.getByLabelText("SRT tiếng Việt");
  const apply = screen.getByRole("button", { name: "Áp dụng vào bản nháp" });
  const translated = original.replace("你好", "Xin chào\ncác bạn").replace("再见", "Hẹn gặp lại");
  for (const bad of [translated.replace(",001", ",002"), translated.replace("\n2\n", "\n3\n"), "1\n00:00:00,000"]) {
    fireEvent.change(target, { target: { value: bad } });
    await user.click(apply);
    expect(screen.getByRole("alert")).toBeVisible();
    expect(screen.getByTestId("save-button")).toBeDisabled();
  }
  await user.click(screen.getByRole("button", { name: "Chọn hết để dán" }));
  await user.paste(translated.replaceAll("\n", "\r\n"));
  await user.click(apply);
  expect(save).not.toHaveBeenCalled();
  await user.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledWith("clip", [
    { ...rows[0], vi: "Xin chào\ncác bạn" }, rows[1], { ...rows[2], vi: "Hẹn gặp lại" },
  ]);
});

test("đổi tên bằng bút và dấu tích không làm mất phụ đề chưa lưu", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "", vi: "Chào", edited: false },
  ]);
  const rename = vi.spyOn(api, "renameJob").mockResolvedValue({ ...job, filename: "Tập 2.mp4" });
  openEditor();
  const subtitle = await screen.findByTestId("vi-input");
  fireEvent.change(subtitle, { target: { value: "Bản nháp" } });
  await userEvent.click(screen.getByRole("button", { name: "Đổi tên video clip.mp4" }));
  const input = screen.getByLabelText("Tên video");
  expect(input).toHaveValue("clip");
  fireEvent.change(input, { target: { value: "Tập 2" } });
  await userEvent.click(screen.getByRole("button", { name: "Lưu tên video" }));
  expect(rename).toHaveBeenCalledWith("clip", "Tập 2");
  expect(await screen.findByRole("heading", { name: "Tập 2.mp4" })).toBeVisible();
  expect(screen.getByTestId("vi-input")).toHaveValue("Bản nháp");
  expect(screen.getByTestId("save-button")).toBeEnabled();
});

test("áp dụng bộ từ lên bản nháp và lưu qua luồng phụ đề hiện có", async () => {
  vi.mocked(api.listDialectPacks).mockResolvedValue([
    { id: 1, name: "Huế", rules: [{ source: "mày", target: "mi" }] },
  ]);
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const line = { idx: 0, start_ms: 0, end_ms: 1000, zh: "你", vi: "Mày đâu", edited: false };
  vi.spyOn(api, "getSegments").mockResolvedValue([line]);
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  openEditor();
  await screen.findByRole("option", { name: "Huế" });
  fireEvent.change(await screen.findByRole("textbox", { name: "Phụ đề tiếng Việt dòng 1" }),
    { target: { value: "Mày đã sửa" } });
  await userEvent.click(screen.getByRole("button", { name: "Áp dụng bộ từ" }));
  expect(screen.getByRole("textbox", { name: "Phụ đề tiếng Việt dòng 1" })).toHaveValue("Mi đã sửa");
  expect(save).not.toHaveBeenCalled();
  await userEvent.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, vi: "Mi đã sửa" }]);
});

test("hiện bản dịch khi tải xong phụ đề tại vị trí video đang dừng", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  let loadSegments!: (rows: Segment[]) => void;
  const pending = new Promise<Segment[]>((resolve) => { loadSegments = resolve; });
  const segments = vi.spyOn(api, "getSegments").mockReturnValue(pending);

  const { container } = openEditor();
  await waitFor(() => expect(segments).toHaveBeenCalled());
  const video = container.querySelector("video")!;
  video.currentTime = 1.2;
  fireEvent.seeked(video);
  await act(async () => {
    loadSegments([
      { idx: 0, start_ms: 1200, end_ms: 1400, zh: "你好", vi: "Xin chào", edited: false },
    ]);
  });
  expect(screen.getByTestId("caption-overlay")).toHaveTextContent("Xin chào");

  video.currentTime = 1.4;
  fireEvent.seeked(video);
  expect(screen.queryByTestId("caption-overlay")).not.toBeInTheDocument();
});

test("xem trước logo mới và lưu trước khi xuất, vẫn tải được bản lồng tiếng cũ", async () => {
  const ready: Job = { ...job, outputs: ["dub"], options: { ...job.options, watermark: "Logo cũ" } };
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([]);
  const patch = vi.spyOn(api, "patchOptions").mockImplementation(async (_, options) => ({ ...job, options }));
  const renderJob = vi.spyOn(api, "renderJob").mockResolvedValue({ ...job, status: "rendering" });
  openEditor();
  const input = await screen.findByLabelText("Logo chữ");
  expect(input).toHaveValue("Logo cũ");
  fireEvent.change(input, { target: { value: "Logo mới" } });
  expect(screen.getByText("Logo mới")).toBeVisible();
  expect(screen.getByRole("link", { name: "Tải MP4 lồng tiếng (bản đã xuất)" }))
    .toHaveAttribute("href", "/api/jobs/clip/download?type=dub");
  await userEvent.click(screen.getByLabelText("Thêm lồng tiếng"));
  await userEvent.click(screen.getByLabelText("Thêm phụ đề"));
  await userEvent.click(screen.getByTestId("render-button"));
  await waitFor(() => expect(renderJob).toHaveBeenCalledWith("clip", { subtitles: false, logo: true }));
  expect(patch).toHaveBeenCalledWith("clip", expect.objectContaining({ watermark: "Logo mới" }));
  expect(patch.mock.invocationCallOrder[0]).toBeLessThan(renderJob.mock.invocationCallOrder[0]);
});

test("xem trước vị trí phụ đề và tự lưu trước khi chèn", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 3000, zh: "你好", vi: "Xin chào", edited: false },
  ]);
  const patch = vi.spyOn(api, "patchOptions").mockImplementation(async (_, options) => ({ ...job, options }));
  const renderJob = vi.spyOn(api, "renderJob").mockResolvedValue({ ...job, status: "done" });

  openEditor();
  await userEvent.click(await screen.findByTestId("segment-row"));
  const slider = screen.getByRole("slider", { name: "Vị trí phụ đề" });
  fireEvent.change(slider, { target: { value: "35" } });
  expect(screen.getByTestId("caption-overlay")).toHaveStyle({ bottom: "35%" });
  expect(patch).not.toHaveBeenCalled();

  await userEvent.click(screen.getByLabelText("Thêm lồng tiếng"));
  await userEvent.click(screen.getByTestId("render-button"));
  await waitFor(() => expect(renderJob).toHaveBeenCalledWith("clip", { subtitles: true, logo: false }));
  expect(patch).toHaveBeenCalledWith("clip", { ...DEFAULT_OPTIONS, subtitle_bottom_pct: 35 });
  expect(patch.mock.invocationCallOrder[0]).toBeLessThan(renderJob.mock.invocationCallOrder[0]);
});

test("sửa thời gian và loại dòng trước khi tự lưu để xuất", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const line = { idx: 0, start_ms: 0, end_ms: 3000, zh: "你好", vi: "Xin chào", edited: false };
  const next = { ...line, idx: 1, start_ms: 3000, end_ms: 5000, zh: "再见", vi: "Tạm biệt" };
  vi.spyOn(api, "getSegments").mockResolvedValue([line, next]);
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  const renderJob = vi.spyOn(api, "renderJob").mockResolvedValue({ ...job, status: "done" });

  const { container } = openEditor();
  const start = await screen.findByRole("textbox", { name: "Bắt đầu dòng 1" });
  await userEvent.click(screen.getByLabelText("Thêm lồng tiếng"));
  const end = screen.getByRole("textbox", { name: "Kết thúc dòng 1" });
  fireEvent.change(start, { target: { value: "invalid" } });
  await userEvent.click(screen.getByTestId("render-button"));
  expect(screen.getByRole("alert")).toHaveTextContent("dạng mm:ss.mmm");
  expect(save).not.toHaveBeenCalled();

  fireEvent.change(start, { target: { value: "00:00.500" } });
  fireEvent.change(end, { target: { value: "00:02.250" } });
  const video = container.querySelector("video")!;
  video.currentTime = 1;
  fireEvent.seeked(video);
  expect(screen.getByTestId("caption-overlay")).toHaveTextContent("Xin chào");
  await userEvent.click(screen.getByRole("button", { name: "Lấy thời gian video làm bắt đầu dòng 1" }));
  expect(start).toHaveValue("00:01.000");
  await userEvent.click(screen.getByRole("checkbox", { name: "Loại dòng 1 khỏi phụ đề và lồng tiếng" }));
  expect(screen.queryByTestId("caption-overlay")).not.toBeInTheDocument();
  await userEvent.click(screen.getByTestId("render-button"));
  await waitFor(() => expect(renderJob).toHaveBeenCalled());
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, start_ms: 1000, end_ms: 2250, excluded: true }, next]);
});

test("dịch lại tất cả cần xác nhận, giữ nháp khi lỗi và chỉ lưu khi người dùng chọn", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue({ ...job, options: { ...job.options, translation_mode: "joint" } });
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const rows = [
    { idx: 0, start_ms: 0, end_ms: 900, zh: "你好", vi: "Cũ", edited: true, dub_speed: 1.5 },
    { idx: 1, start_ms: 900, end_ms: 1800, zh: "", vi: "Thủ công", edited: true },
    { idx: 2, start_ms: 1800, end_ms: 2500, zh: "谢谢", vi: "Cũ", edited: false, excluded: true },
  ];
  vi.spyOn(api, "getSegments").mockResolvedValue(rows);
  const translate = vi.spyOn(api, "translateAll").mockRejectedValueOnce(new Error("Hết hạn mức"))
    .mockResolvedValue({ translations: { 2: "Con ếch 433斤" }, errors: { 0: "Không có kết quả dịch." } });
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  openEditor();
  const first = await screen.findByLabelText("Phụ đề tiếng Việt dòng 1");
  mockTranslationDialog();
  fireEvent.change(first, { target: { value: "Nháp" } });
  const button = screen.getByRole("button", { name: "Dịch lại tất cả" });
  const mode = screen.getByLabelText("Cách dịch lại tất cả");
  expect(mode).toHaveValue("joint");
  await userEvent.click(button);
  expect(screen.getByRole("dialog", { name: "Xác nhận dịch phụ đề" })).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Hủy" }));
  expect(translate).not.toHaveBeenCalled();
  await userEvent.click(button);
  await userEvent.click(screen.getByRole("button", { name: "Bắt đầu dịch" }));
  expect(await screen.findByText("Hết hạn mức")).toBeVisible();
  expect(translate).toHaveBeenLastCalledWith("clip", expect.any(AbortSignal), "joint", "");
  expect(first).toHaveValue("Nháp");
  await userEvent.selectOptions(mode, "separate");
  await userEvent.click(button);
  await userEvent.click(screen.getByRole("button", { name: "Bắt đầu dịch" }));
  expect(translate).toHaveBeenLastCalledWith("clip", expect.any(AbortSignal), "separate", "");
  expect(await screen.findByText(/Giữ nguyên 1 dòng lỗi: 1/)).toBeVisible();
  expect(first).toHaveValue("Nháp");
  const third = screen.getByLabelText("Phụ đề tiếng Việt dòng 3");
  expect(third).toHaveValue("Con ếch 433斤");
  expect(screen.getByText("Bản dịch còn chữ Hán.")).toBeVisible();
  fireEvent.change(third, { target: { value: "Con ếch 216,5 kg" } });
  expect(screen.queryByText("Bản dịch còn chữ Hán.")).not.toBeInTheDocument();
  expect(save).not.toHaveBeenCalled();
  await userEvent.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledWith("clip", [{ ...rows[0], vi: "Nháp" }, rows[1], { ...rows[2], vi: "Con ếch 216,5 kg" }]);
});

test("dịch toàn bộ video chọn Gemini, yêu cầu lưu mốc và giữ nháp khi lỗi", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "你好", vi: "Bản cũ", edited: false },
  ]);
  const translate = vi.spyOn(api, "translateAll").mockRejectedValue(new Error("Gemini trả thiếu dòng."));
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  openEditor();
  await screen.findByTestId("segment-row");
  mockTranslationDialog();
  await userEvent.selectOptions(screen.getByLabelText("Cách dịch lại tất cả"), "full");
  expect(screen.getByText(/Gửi toàn bộ nội dung và mốc thời gian/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Bắt đầu dòng 1"), { target: { value: "00:00.100" } });
  await userEvent.click(screen.getByRole("button", { name: "Dịch lại tất cả" }));
  expect(await screen.findByText(/Hãy lưu các mốc thời gian/)).toBeVisible();
  expect(translate).not.toHaveBeenCalled();
  await userEvent.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledOnce();
  await userEvent.click(screen.getByRole("button", { name: "Dịch lại tất cả" }));
  expect(screen.getByRole("dialog", { name: "Xác nhận dịch phụ đề" })).toHaveTextContent("toàn bộ câu gốc");
  await userEvent.type(screen.getByLabelText("Hướng dẫn thêm (không bắt buộc)"), "Đây là tiếng Quảng Đông");
  await userEvent.click(screen.getByRole("button", { name: "Bắt đầu dịch" }));
  expect(translate).toHaveBeenCalledWith("clip", expect.any(AbortSignal), "full", "Đây là tiếng Quảng Đông");
  expect(await screen.findByText("Gemini trả thiếu dòng.")).toBeVisible();
  expect(screen.getByTestId("vi-input")).toHaveValue("Bản cũ");
});

test("dịch lại đúng dòng có chữ Hán mà không ghi đè các bản nháp khác", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "嗯", vi: "嗯", edited: false },
    { idx: 1, start_ms: 1000, end_ms: 2000, zh: "你好", vi: "Chào", edited: false },
  ]);
  const translate = vi.spyOn(api, "translateSegment")
    .mockRejectedValueOnce(new Error("Chưa dịch được dòng 1"))
    .mockResolvedValueOnce({ vi: "Ừ!" });
  const save = vi.spyOn(api, "putSegments");
  openEditor();
  const first = await screen.findByRole("textbox", { name: "Phụ đề tiếng Việt dòng 1" });
  const second = screen.getByRole("textbox", { name: "Phụ đề tiếng Việt dòng 2" });
  expect(screen.getByText("Bản dịch còn chữ Hán.")).toBeVisible();
  fireEvent.change(second, { target: { value: "Bản nháp của tôi" } });
  const button = screen.getByRole("button", { name: "Dịch lại dòng 1" });
  await userEvent.click(button);
  expect(await screen.findByText("Chưa dịch được dòng 1")).toBeVisible();
  expect(first).toHaveValue("嗯");
  await userEvent.click(button);
  await waitFor(() => expect(first).toHaveValue("Ừ!"));
  expect(translate).toHaveBeenLastCalledWith("clip", 0, expect.any(AbortSignal));
  expect(second).toHaveValue("Bản nháp của tôi");
  expect(screen.queryByText("Bản dịch còn chữ Hán.")).not.toBeInTheDocument();
  expect(save).not.toHaveBeenCalled();
});

test("tìm giọng không dấu và nhớ riêng từng nguồn, ưu tiên giọng video đã lưu", async () => {
  const ready: Job = { ...job, dub_cloud: true, default_dub_voice: "Thiện Minh",
    dub_voices: { "Thiện Minh": "Nam miền Bắc", "Thục Đoan": "Nữ miền Nam" } };
  const load = vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([]);
  const first = openEditor();
  const input = await screen.findByLabelText("Giọng lồng tiếng");
  await userEvent.type(input, "doan nu");
  expect(screen.queryByRole("option", { name: /Thiện Minh/ })).not.toBeInTheDocument();
  await userEvent.keyboard("{Enter}");
  expect(input).toHaveValue("Thục Đoan");
  first.unmount();
  const second = openEditor();
  expect(await screen.findByLabelText("Giọng lồng tiếng")).toHaveValue("Thục Đoan");
  second.unmount();
  load.mockResolvedValue({ ...ready, dub_cloud: false });
  const local = openEditor();
  expect(await screen.findByLabelText("Giọng lồng tiếng")).toHaveValue("Thiện Minh");
  local.unmount();
  load.mockResolvedValue({ ...ready, options: { ...ready.options, dub_voice: "Thiện Minh" } });
  openEditor();
  expect(await screen.findByLabelText("Giọng lồng tiếng")).toHaveValue("Thiện Minh");
});

test("mở lại video và tải đúng bản đã xuất mà không tạo lại MP4 hoặc giọng", async () => {
  const layers = { subtitles: true, logo: false };
  vi.spyOn(api, "getJob").mockResolvedValue({
    ...job, status: "done", outputs: ["mp4", "dub"], dub_voices: { "Thiện Minh": "Nam" },
    options: { ...job.options, render_mode: "dub", render_layers: layers, dub_layers: layers,
      mp4_layers: layers, dub_voice: "Thiện Minh", dub_background: "separate", dub_background_volume: 25 },
  });
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "", vi: "Chào", edited: false },
  ]);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const dub = vi.spyOn(api, "dubJob");
  const mp4 = vi.spyOn(api, "renderJob");
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  openEditor();
  await screen.findByTestId("segment-row");
  await userEvent.click(screen.getByRole("button", { name: "Tải MP4" }));
  expect(download.mock.instances[0]).toHaveAttribute("href", "/api/jobs/clip/download?type=dub");
  await userEvent.selectOptions(screen.getByLabelText("Âm thanh nền"), "duck");
  expect(screen.getByRole("button", { name: "Xuất lại & tải MP4" })).toBeEnabled();
  await userEvent.click(screen.getByLabelText("Thêm lồng tiếng"));
  await userEvent.click(screen.getByRole("button", { name: "Tải MP4" }));
  expect(download.mock.instances[1]).toHaveAttribute("href", "/api/jobs/clip/download?type=mp4");
  expect(dub).not.toHaveBeenCalled();
  expect(mp4).not.toHaveBeenCalled();
  mp4.mockResolvedValue({ ...job, status: "render_queued" });
  await userEvent.click(screen.getByRole("button", { name: "Xuất lại với nền phụ đề" }));
  expect(mp4).toHaveBeenCalledWith("clip", layers);
});

test("sửa phụ đề thì phải xuất lại thay vì tải bản đã lưu", async () => {
  const layers = { subtitles: true, logo: false };
  vi.spyOn(api, "getJob").mockResolvedValue({ ...job, status: "done", outputs: ["mp4"],
    options: { ...job.options, render_mode: "subtitle", render_layers: layers, mp4_layers: layers } });
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "", vi: "Chào", edited: false },
  ]);
  openEditor();
  await screen.findByTestId("segment-row");
  fireEvent.change(screen.getByTestId("vi-input"), { target: { value: "Chào bạn" } });
  expect(screen.getByRole("button", { name: "Xuất lại & tải MP4" })).toBeEnabled();
});

test("tạo để nghe thử không tự tải, dùng lại MP4 đến khi đổi lớp xuất", async () => {
  const ready: Job = { ...job, default_dub_voice: "Thiện Minh", dub_voices: { "Thiện Minh": "Nam" } };
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "你好", vi: "Chào", edited: false },
  ]);
  const submit = vi.spyOn(api, "dubJob").mockResolvedValue({
    ...ready, status: "done", outputs: ["dub"], options: { ...ready.options, dub_voice: "Thiện Minh",
      dub_background: "separate", dub_background_volume: 25, dub_layers: { subtitles: true, logo: false } },
  });
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  const play = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  const { container } = openEditor();
  await screen.findByTestId("segment-row");
  expect(screen.getByRole("button", { name: "Nghe thử" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Tạo lồng tiếng" }));
  await screen.findByText(/Sẵn sàng tải MP4/);
  await userEvent.click(screen.getByRole("button", { name: "Nghe thử" }));
  expect(container.querySelector("video")?.src).toContain("download?type=dub");
  expect(play).toHaveBeenCalledOnce();
  expect(download).not.toHaveBeenCalled();
  await userEvent.click(screen.getByTestId("render-button"));
  expect(download).toHaveBeenCalledOnce();
  expect(submit).toHaveBeenCalledOnce();
  await userEvent.click(screen.getByLabelText("Thêm phụ đề"));
  await userEvent.click(screen.getByTestId("render-button"));
  expect(submit).toHaveBeenCalledTimes(2);
});

test("xuất gộp mặc định và chỉ tự tải một lần khi có MP4 hoàn tất", async () => {
  const ready: Job = { ...job, options: { ...job.options, watermark: "Logo" },
    default_dub_voice: "Thiện Minh", dub_voices: { "Thiện Minh": "Nam" } };
  const layers = { subtitles: true, logo: true };
  const getJob = vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "你好", vi: "Chào", edited: false },
  ]);
  const submit = vi.spyOn(api, "dubJob").mockResolvedValue({ ...ready, status: "render_queued" });
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  openEditor();
  await screen.findByTestId("segment-row");
  for (const label of ["Thêm phụ đề", "Thêm lồng tiếng", "Thêm logo"]) {
    expect(screen.getByLabelText(label)).toBeChecked();
  }
  await userEvent.click(screen.getByTestId("render-button"));
  expect(submit).toHaveBeenCalledWith("clip", "Thiện Minh", "separate", 25, "local", layers);
  expect(download).not.toHaveBeenCalled();
  getJob.mockResolvedValue({ ...ready, status: "done", outputs: ["mp4", "dub"],
    options: { ...ready.options, dub_layers: layers, render_layers: layers, render_mode: "dub",
      dub_voice: "Thiện Minh", dub_background: "separate", dub_background_volume: 25 } });
  const link = await screen.findByRole("link", { name: "Tải MP4 phụ đề + lồng tiếng + logo" }, { timeout: 3500 });
  expect(download).toHaveBeenCalledTimes(1);
  expect(download.mock.instances[0]).toHaveAttribute("href", link.getAttribute("href"));
  expect(link).toHaveAttribute("href", "/api/jobs/clip/download?type=dub");
  expect(screen.queryByTestId("download-mp4")).not.toBeInTheDocument();
  await userEvent.click(screen.getByLabelText("Thêm logo"));
  expect(download).toHaveBeenCalledTimes(1);
});

test("đổi giọng cũ không có trên Cloud trước khi gửi yêu cầu lồng tiếng v4", async () => {
  const ready: Job = {
    ...job, dub_cloud: true, options: { ...job.options, dub_voice: "Ngọc Trân" },
    dub_voices: { "Thiện Minh": "Nam", "Duyên Hà My": "Nữ" }, default_dub_voice: "Thiện Minh",
  };
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 3000, zh: "", vi: "Chào", edited: false },
  ]);
  const exportDub = vi.spyOn(api, "dubJob").mockResolvedValue(ready);
  openEditor();
  const button = await screen.findByRole("button", { name: "Xuất & tải MP4" });
  expect(screen.getByText(/VieNeu Cloud v4.*tính phí/i)).toBeVisible();
  expect(screen.getByLabelText("Cách lồng tiếng")).toHaveValue("srt");
  expect(button).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Giọng lồng tiếng"), "duyen");
  await userEvent.click(screen.getByRole("option", { name: /Duyên Hà My/ }));
  await userEvent.click(button);
  expect(exportDub).toHaveBeenCalledWith("clip", "Duyên Hà My", "separate", 25, "srt", { subtitles: true, logo: false });
});

test("chọn giọng và lưu câu đã sửa trước khi xuất riêng bản lồng tiếng", async () => {
  const ready: Job = { ...job, default_dub_voice: "Thiện Minh", dub_voices: {
    "Thiện Minh": "Nam miền Bắc", "Ngọc Trân": "Nữ miền Trung",
  } };
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const line = { idx: 0, start_ms: 0, end_ms: 3000, zh: "你好", vi: "Xin chào", edited: false };
  vi.spyOn(api, "getSegments").mockResolvedValue([line]);
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  const exportDub = vi.spyOn(api, "dubJob").mockResolvedValue({
    ...ready, status: "done", outputs: ["dub"], options: { ...ready.options, dub_voice: "Ngọc Trân",
      dub_background: "separate", dub_background_volume: 25, dub_layers: { subtitles: false, logo: false } },
  });

  openEditor();
  const voice = await screen.findByRole("combobox", { name: "Giọng lồng tiếng" });
  expect(voice).toHaveValue("Thiện Minh");
  await userEvent.type(voice, "mien trung");
  await userEvent.keyboard("{Enter}");
  fireEvent.change(await screen.findByTestId("vi-input"), { target: { value: "Chào bạn" } });
  await userEvent.click(screen.getByLabelText("Thêm phụ đề"));
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  await userEvent.click(screen.getByRole("button", { name: "Xuất & tải MP4" }));
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, vi: "Chào bạn" }]);
  expect(exportDub).toHaveBeenCalledWith("clip", "Ngọc Trân", "separate", 25, "local", { subtitles: false, logo: false });
  expect(save.mock.invocationCallOrder[0]).toBeLessThan(exportDub.mock.invocationCallOrder[0]);
  expect(await screen.findByRole("link", { name: "Tải MP4 lồng tiếng" }))
    .toHaveAttribute("href", "/api/jobs/clip/download?type=dub");
  expect(screen.queryByTestId("download-mp4")).not.toBeInTheDocument();
});

test("mở bản gốc chưa dịch, chỉ dịch khi bấm nút và giữ kết quả trong nháp", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "你好", vi: "", edited: false },
  ]);
  const translate = vi.spyOn(api, "translateAll").mockResolvedValue({ translations: { 0: "Chào" }, errors: {} });
  openEditor();
  expect(await screen.findByTestId("vi-input")).toHaveValue("");
  mockTranslationDialog();
  expect(screen.getByRole("button", { name: "Dịch dòng 1" })).toBeEnabled();
  expect(screen.queryByRole("link", { name: "Tải SRT" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByLabelText("Thêm lồng tiếng"));
  expect(screen.getByTestId("render-button")).toBeDisabled();
  await userEvent.selectOptions(screen.getByLabelText("Cách dịch"), "joint");
  expect(translate).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Dịch tất cả" }));
  await userEvent.click(screen.getByRole("button", { name: "Bắt đầu dịch" }));
  expect(translate).toHaveBeenCalledWith("clip", expect.any(AbortSignal), "joint", "");
  expect(screen.getByTestId("vi-input")).toHaveValue("Chào");
  expect(screen.getByTestId("save-button")).toBeEnabled();
  expect(screen.getByTestId("render-button")).toBeEnabled();
});

test("hiển thị hai bản và chọn nguồn mà không yêu cầu dịch", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue({ ...job, status: "source_review" });
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const line = { idx: 0, start_ms: 0, end_ms: 3000, vi: "", edited: false };
  vi.spyOn(api, "getSources").mockResolvedValue({
    audio: [{ ...line, zh: "声音" }], ocr: [{ ...line, zh: "画面" }],
  });
  const choose = vi.spyOn(api, "chooseSource").mockResolvedValue({ ...job, status: "queued" });

  openEditor();
  expect(await screen.findByText("声音")).toBeVisible();
  expect(screen.getByText("画面")).toBeVisible();
  const confirm = screen.getByRole("button", { name: "Dùng bản đã chọn" });
  expect(confirm).toBeDisabled();
  await userEvent.click(screen.getByRole("radio", { name: "Bản từ chữ trên video" }));
  expect(screen.queryByRole("combobox", { name: "Cách dịch" })).not.toBeInTheDocument();
  await userEvent.click(confirm);
  expect(choose).toHaveBeenCalledTimes(1);
  expect(choose).toHaveBeenCalledWith("clip", "ocr");
});

test("xem trước bản dịch OCR theo vị trí chữ và có thể chuyển sang chèn bình thường", async () => {
  const ocrJob: Job = { ...job, options: { ...job.options, subtitle_source: "ocr" } };
  vi.spyOn(api, "getJob").mockResolvedValue(ocrJob);
  vi.spyOn(api, "getSegments").mockResolvedValue([
    { idx: 0, start_ms: 0, end_ms: 3000, zh: "你好", vi: "Xin chào", edited: false },
  ]);
  vi.spyOn(api, "getTracking").mockResolvedValue([
    { start_ms: 0, end_ms: 3000, box: { x: 0.25, y: 0.5, width: 0.5, height: 0.25 } },
  ]);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const patch = vi.spyOn(api, "patchOptions").mockImplementation(async (_, options) => ({ ...ocrJob, options }));
  const renderJob = vi.spyOn(api, "renderJob").mockResolvedValue({ ...ocrJob, status: "done" });

  openEditor();
  await userEvent.click(await screen.findByTestId("segment-row"));
  const overlay = screen.getByTestId("caption-overlay");
  await waitFor(() => expect(overlay).toHaveStyle({ left: "50%", top: "62.5%" }));
  expect(overlay).toHaveTextContent("Xin chào");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Cách chèn phụ đề" }), "normal");
  expect(overlay).toHaveStyle({ bottom: "4%" });
  await userEvent.click(screen.getByLabelText("Thêm lồng tiếng"));
  await userEvent.click(screen.getByTestId("render-button"));
  await waitFor(() => expect(renderJob).toHaveBeenCalledWith("clip", { subtitles: true, logo: false }));
  expect(patch).toHaveBeenCalledWith("clip", {
    ...ocrJob.options, subtitle_bottom_pct: 4, subtitle_placement: "normal",
  });
});

test("báo câu lồng tiếng bị đè và tăng tốc riêng dòng đó cho vừa khung", async () => {
  const dubbed: Job = { ...job, status: "done", outputs: ["dub"], default_dub_voice: "Thiện Minh",
    dub_voices: { "Thiện Minh": "Nam miền Bắc" } };
  vi.spyOn(api, "getJob").mockResolvedValue(dubbed);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const line = { idx: 0, start_ms: 0, end_ms: 600, zh: "你好", vi: "Xin chào các bạn", edited: false };
  vi.spyOn(api, "getSegments").mockResolvedValue([line]);
  vi.spyOn(api, "getDubReport").mockResolvedValue({ voice: "Thiện Minh", lines: [
    { idx: 0, vi: "Xin chào các bạn", speed: 1, slot_ms: 600, natural_ms: 1000, voice_ms: 1000 },
  ] });
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  const exportDub = vi.spyOn(api, "dubJob").mockResolvedValue(dubbed);

  openEditor();
  expect(await screen.findByText(/đè lên câu sau 0,4 giây/)).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Tăng tốc vừa khung (1,7x)" }));
  expect(screen.getByRole("spinbutton", { name: "Tốc độ đọc dòng 1" })).toHaveValue(1.7);
  expect(screen.getByText("Tạo lại MP4 lồng tiếng để áp dụng.")).toBeVisible();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  await userEvent.click(screen.getByRole("button", { name: "Xuất lại & tải MP4" }));
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, dub_speed: 1.7 }]);
  expect(exportDub).toHaveBeenCalled();

  fireEvent.change(screen.getByTestId("vi-input"), { target: { value: "Chào" } });
  expect(screen.queryByText(/đè lên câu sau/)).not.toBeInTheDocument();
});

test("nhắc áp dụng lồng tiếng khi bản cũ bị xóa vì đổi tốc độ, và nghe thử bản lồng tiếng", async () => {
  const base: Job = { ...job, status: "done", default_dub_voice: "Ngọc Trân",
    options: { ...job.options, dub_voice: "Ngọc Trân" }, dub_voices: { "Ngọc Trân": "Nữ miền Trung" } };
  const line = { idx: 0, start_ms: 0, end_ms: 600, zh: "你好", vi: "Xin chào các bạn", edited: true, dub_speed: 1.7 };
  const getJob = vi.spyOn(api, "getJob").mockResolvedValue({ ...base, outputs: ["mp4"] });
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([line]);
  vi.spyOn(api, "getDubReport").mockResolvedValue({ voice: "Ngọc Trân", background: "separate",
    background_volume: 25, lines: [{ idx: 0, vi: line.vi, speed: 1, slot_ms: 600, natural_ms: 1000, voice_ms: 1000 }] });
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  const exportDub = vi.spyOn(api, "dubJob").mockResolvedValue({ ...base, outputs: ["mp4", "dub"] });

  const { container } = openEditor();
  expect(await screen.findByRole("status")).toHaveTextContent(
    "Bản lồng tiếng chưa cập nhật: 1 dòng đã đổi câu hoặc tốc độ đọc.");
  expect(screen.queryByRole("button", { name: "Nghe bản lồng tiếng" })).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Âm thanh nền" }), "duck");
  expect(screen.getByRole("status")).toHaveTextContent(
    "Bản lồng tiếng chưa cập nhật: 1 dòng đã đổi câu hoặc tốc độ đọc, đổi âm thanh nền.");
  fireEvent.change(screen.getByRole("slider", { name: "Âm lượng nền khi có lời" }), { target: { value: "40" } });
  getJob.mockResolvedValue({ ...base, outputs: ["mp4", "dub"] });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  await userEvent.click(screen.getByTestId("render-button"));
  expect(exportDub).toHaveBeenCalledWith("clip", "Ngọc Trân", "duck", 40, "local", { subtitles: true, logo: false });
  expect(save).not.toHaveBeenCalled();

  const video = container.querySelector("video")!;
  expect(video.getAttribute("src")).toBe("/api/jobs/clip/video");
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  await userEvent.click(await screen.findByRole("button", { name: "Nghe bản lồng tiếng" }));
  expect(video.getAttribute("src")).toMatch(/^\/api\/jobs\/clip\/download\?type=dub&v=/);
});

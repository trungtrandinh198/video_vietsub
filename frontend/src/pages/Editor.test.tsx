import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api, DEFAULT_OPTIONS, type Job, type Segment } from "../api/client";
import { Editor } from "./Editor";

afterEach(() => { vi.restoreAllMocks(); });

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

  await userEvent.click(screen.getByTestId("render-button"));
  await waitFor(() => expect(renderJob).toHaveBeenCalledWith("clip"));
  expect(patch).toHaveBeenCalledWith("clip", { ...DEFAULT_OPTIONS, subtitle_bottom_pct: 35 });
  expect(patch.mock.invocationCallOrder[0]).toBeLessThan(renderJob.mock.invocationCallOrder[0]);
});

test("sửa thời gian và loại dòng trước khi tự lưu để xuất", async () => {
  vi.spyOn(api, "getJob").mockResolvedValue(job);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  const line = { idx: 0, start_ms: 0, end_ms: 3000, zh: "你好", vi: "Xin chào", edited: false };
  vi.spyOn(api, "getSegments").mockResolvedValue([line]);
  const save = vi.spyOn(api, "putSegments").mockImplementation(async (_, segments) => segments);
  const renderJob = vi.spyOn(api, "renderJob").mockResolvedValue({ ...job, status: "done" });

  const { container } = openEditor();
  const start = await screen.findByRole("textbox", { name: "Bắt đầu dòng 1" });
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
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, start_ms: 1000, end_ms: 2250, excluded: true }]);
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
    ...ready, status: "done", outputs: ["dub"], options: { ...ready.options, dub_voice: "Ngọc Trân" },
  });

  openEditor();
  const voice = await screen.findByRole("combobox", { name: "Giọng lồng tiếng" });
  expect(voice).toHaveValue("Thiện Minh");
  await userEvent.selectOptions(voice, "Ngọc Trân");
  fireEvent.change(await screen.findByTestId("vi-input"), { target: { value: "Chào bạn" } });
  await userEvent.click(screen.getByRole("button", { name: "Tạo MP4 lồng tiếng" }));
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, vi: "Chào bạn" }]);
  expect(exportDub).toHaveBeenCalledWith("clip", "Ngọc Trân", "separate", 25);
  expect(save.mock.invocationCallOrder[0]).toBeLessThan(exportDub.mock.invocationCallOrder[0]);
  expect(await screen.findByRole("link", { name: "Tải MP4 lồng tiếng" }))
    .toHaveAttribute("href", "/api/jobs/clip/download?type=dub");
  expect(screen.queryByTestId("download-mp4")).not.toBeInTheDocument();
});

test("tạo nhân vật, gán nhiều dòng và lưu cùng phụ đề trước khi lồng tiếng", async () => {
  const ready: Job = { ...job, default_dub_voice: "Thiện Minh", dub_voices: {
    "Thiện Minh": "Nam miền Bắc", "Ngọc Trân": "Nữ miền Trung",
  } };
  const lines = [
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "你好", vi: "Xin chào", edited: false },
    { idx: 1, start_ms: 1000, end_ms: 2000, zh: "谢谢", vi: "Cảm ơn", edited: false },
    { idx: 2, start_ms: 2000, end_ms: 3000, zh: "再见", vi: "Tạm biệt", edited: false },
  ];
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue(lines);
  const save = vi.spyOn(api, "putCharacterSegments").mockImplementation(async (_, segments) => segments);
  const exportDub = vi.spyOn(api, "dubJob").mockResolvedValue(ready);
  openEditor();

  await userEvent.click(await screen.findByRole("button", { name: "Thêm nhân vật" }));
  await userEvent.clear(screen.getByRole("textbox", { name: "Tên nhân vật 1" }));
  await userEvent.type(screen.getByRole("textbox", { name: "Tên nhân vật 1" }), "Nữ chính");
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Giọng nhân vật 1" }), "Ngọc Trân");
  await userEvent.click(screen.getByRole("checkbox", { name: "Chọn dòng 1 để gán nhân vật" }));
  await userEvent.click(screen.getByRole("checkbox", { name: "Chọn dòng 3 để gán nhân vật" }));
  await userEvent.selectOptions(screen.getByRole("combobox", { name: /Gán cho các dòng đã chọn/ }), "character-1");
  await userEvent.click(screen.getByRole("button", { name: "Gán nhân vật" }));
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 1" })).toHaveValue("character-1");
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 2" })).toHaveValue("");
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 3" })).toHaveValue("character-1");
  await userEvent.click(screen.getByRole("button", { name: "Tạo MP4 lồng tiếng" }));
  expect(save).toHaveBeenCalledWith("clip", [
    { ...lines[0], dub_character: "character-1" }, lines[1], { ...lines[2], dub_character: "character-1" },
  ], [{ id: "character-1", name: "Nữ chính", voice: "Ngọc Trân" }]);
  expect(save.mock.invocationCallOrder[0]).toBeLessThan(exportDub.mock.invocationCallOrder[0]);
});

test("đổi giọng nhân vật nhắc tạo lại và xóa nhân vật trả dòng về mặc định", async () => {
  const character = { id: "c1", name: "Vai nữ", voice: "Ngọc Trân" };
  const ready: Job = { ...job, status: "done", outputs: ["dub"], default_dub_voice: "Thiện Minh",
    options: { ...job.options, dub_voice: "Thiện Minh", dub_characters: [character] },
    dub_voices: { "Thiện Minh": "Nam", "Ngọc Trân": "Nữ" } };
  const line = { idx: 0, start_ms: 0, end_ms: 3000, zh: "你好", vi: "Xin chào", edited: false,
    dub_character: "c1" };
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue([line]);
  vi.spyOn(api, "getDubReport").mockResolvedValue({ voice: "Thiện Minh", lines: [
    { idx: 0, vi: line.vi, voice: "Ngọc Trân", speed: 1, slot_ms: 3000, natural_ms: 500, voice_ms: 500 },
  ] });
  const save = vi.spyOn(api, "putCharacterSegments").mockImplementation(async (_, segments) => segments);
  openEditor();

  const voice = await screen.findByRole("combobox", { name: "Giọng nhân vật 1" });
  await userEvent.selectOptions(voice, "Thiện Minh");
  expect(await screen.findByRole("status")).toHaveTextContent("1 dòng đã đổi giọng đọc");
  expect(screen.queryByRole("link", { name: "Tải MP4 lồng tiếng" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Xóa nhân vật Vai nữ" }));
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 1" })).toHaveValue("");
  await userEvent.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledWith("clip", [{ ...line, dub_character: null }], []);
});

test("duyệt gợi ý người nói, giữ phân vai cũ và chỉ gán những dòng khớp rõ", async () => {
  const character = { id: "c1", name: "Vai cũ", voice: "Thiện Minh" };
  const ready: Job = { ...job, options: { ...job.options, dub_characters: [character] },
    default_dub_voice: "Thiện Minh", dub_voices: { "Thiện Minh": "Nam", "Ngọc Trân": "Nữ" } };
  const lines = [
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "一", vi: "Một", edited: false, dub_character: "c1" },
    { idx: 1, start_ms: 1000, end_ms: 2000, zh: "二", vi: "Hai", edited: false },
    { idx: 2, start_ms: 2000, end_ms: 3000, zh: "三", vi: "Ba", edited: false },
    { idx: 3, start_ms: 3000, end_ms: 4000, zh: "四", vi: "Bốn", edited: false },
  ];
  vi.spyOn(api, "getJob").mockResolvedValue(ready);
  vi.spyOn(api, "listGlossary").mockResolvedValue([]);
  vi.spyOn(api, "getSegments").mockResolvedValue(lines);
  vi.spyOn(api, "suggestSpeakers").mockResolvedValue([
    { speaker: "A", start_ms: 0, end_ms: 2000 },
    { speaker: "B", start_ms: 2000, end_ms: 3000 },
    { speaker: "A", start_ms: 3000, end_ms: 3600 },
    { speaker: "B", start_ms: 3400, end_ms: 4000 },
  ]);
  const save = vi.spyOn(api, "putCharacterSegments").mockImplementation(async (_, segments) => segments);
  openEditor();

  await userEvent.click(await screen.findByRole("button", { name: "Tự nhận diện người nói" }));
  expect(await screen.findByText(/Chưa xác định: 1 dòng chưa gán\./)).toHaveTextContent("Dòng 4.");
  expect(screen.getByText("Người nói 1 · dòng 2")).toBeVisible();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Gán người nói 1 vào nhân vật" }), "c1");
  expect(save).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Áp dụng gợi ý" }));
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 1" })).toHaveValue("c1");
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 2" })).toHaveValue("c1");
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 3" })).toHaveValue("speaker-1");
  expect(screen.getByRole("combobox", { name: "Nhân vật dòng 4" })).toHaveValue("");
  await userEvent.click(screen.getByTestId("save-button"));
  expect(save).toHaveBeenCalledWith("clip", [
    lines[0], { ...lines[1], dub_character: "c1" }, { ...lines[2], dub_character: "speaker-1" }, lines[3],
  ], [character, { id: "speaker-1", name: "Người nói 2", voice: "Ngọc Trân" }]);
});

test("hiển thị hai bản và chỉ yêu cầu dịch bản người dùng chọn", async () => {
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
  const confirm = screen.getByRole("button", { name: "Dịch bản đã chọn" });
  expect(confirm).toBeDisabled();
  await userEvent.click(screen.getByRole("radio", { name: "Bản từ chữ trên video" }));
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Cách dịch" }), "joint");
  await userEvent.click(confirm);
  expect(choose).toHaveBeenCalledTimes(1);
  expect(choose).toHaveBeenCalledWith("clip", "ocr", "joint");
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
  await userEvent.click(screen.getByTestId("render-button"));
  await waitFor(() => expect(renderJob).toHaveBeenCalledWith("clip"));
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
  await userEvent.click(screen.getByRole("button", { name: "Tạo MP4 lồng tiếng" }));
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
  await userEvent.click(screen.getByTestId("apply-dub"));
  expect(exportDub).toHaveBeenCalledWith("clip", "Ngọc Trân", "duck", 40);
  expect(save).not.toHaveBeenCalled();

  const video = container.querySelector("video")!;
  expect(video.getAttribute("src")).toBe("/api/jobs/clip/video");
  await userEvent.click(await screen.findByRole("button", { name: "Nghe bản lồng tiếng" }));
  expect(video.getAttribute("src")).toMatch(/^\/api\/jobs\/clip\/download\?type=dub&v=/);
});

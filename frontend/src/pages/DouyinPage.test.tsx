import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { api, type DouyinVideo } from "../api/client";
import { DouyinPage } from "./DouyinPage";

afterEach(() => { vi.restoreAllMocks(); });

test("hiển thị danh sách và gửi nguyên nội dung chia sẻ", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "idle", message: "" });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([{
    id: "123", filename: "123.mp4", size_bytes: 1048576, created_at: "2026-01-01T00:00:00Z",
  }]);
  const start = vi.spyOn(api, "startDouyinDownload").mockResolvedValue({
    status: "waiting", message: "Chrome đã mở.",
  });
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  expect(await screen.findByText("123.mp4")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Tải về máy" })).toHaveAttribute("href", "/api/douyin/downloads/123");
  const share = "Xem video https://v.douyin.com/abc/ thêm nội dung";
  await userEvent.type(screen.getByRole("textbox", { name: /Link hoặc nội dung chia sẻ video/ }), share);
  await userEvent.click(screen.getByRole("button", { name: "Tải video" }));
  await waitFor(() => expect(start).toHaveBeenCalledWith(share));
  expect(await screen.findByText("Chrome đã mở.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Tải video" })).toBeDisabled();
});

test("hiển thị từng link trong hàng đợi khi quay lại trang", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({
    status: "downloading", message: "Đang tải video...",
    capacity: { cpu_percent: 72, available_gb: 3.2, limit: 2 }, items: [
      { link: "https://vt.tiktok.com/a/", status: "failed", message: "Video riêng tư" },
      { link: "https://vt.tiktok.com/b/", status: "downloading", message: "Đang tải video..." },
      { link: "https://vt.tiktok.com/c/", status: "queued", message: "Đang chờ" },
    ],
  });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([]);
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  expect(await screen.findByText("Đã xử lý 1/3")).toBeInTheDocument();
  expect(screen.getByText("Đang chạy: 1")).toBeInTheDocument();
  expect(screen.getByText("Giới hạn tự động: 2")).toBeInTheDocument();
  expect(screen.queryByText(/CPU|RAM khả dụng/)).not.toBeInTheDocument();
  const rows = screen.getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent("Lỗi: Video riêng tư");
  expect(rows[1]).toHaveTextContent("https://vt.tiktok.com/b/");
  expect(rows[1]).toHaveTextContent("Đang tải video...");
  expect(rows[2]).toHaveTextContent("Đang chờ");
});

test("hiển thị lỗi khi không bắt đầu tải được", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "idle", message: "" });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([]);
  vi.spyOn(api, "startDouyinDownload").mockRejectedValue(new Error("Đang có video được tải."));
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  await screen.findByText("Chưa có video nào.");
  await userEvent.type(screen.getByRole("textbox", { name: /Link hoặc nội dung chia sẻ video/ }), "https://www.rednote.com/discovery/item/6aef35b5000000000602fb76");
  await userEvent.click(screen.getByRole("button", { name: "Tải video" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Đang có video được tải.");
});

test("chuyển video đã tải sang công việc dịch", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "idle", message: "" });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([{
    id: "123", filename: "123.mp4", size_bytes: 1048576, created_at: "2026-01-01T00:00:00Z",
  }]);
  const importVideo = vi.spyOn(api, "importDouyinVideo").mockResolvedValue({
    id: "job1", filename: "123.mp4", status: "queued", progress: 0, failed_step: null, error: null,
    options: { mask: { enabled: false, y: 0.83, height: 0.15 }, font_size: 20 },
    created_at: "", updated_at: "",
  });
  render(<MemoryRouter initialEntries={["/douyin"]}><Routes>
    <Route path="/douyin" element={<DouyinPage />} />
    <Route path="/jobs/:id" element={<p>Trang dịch</p>} />
  </Routes></MemoryRouter>);
  await userEvent.click(await screen.findByRole("button", { name: "Chuyển sang dịch" }));
  expect(importVideo).toHaveBeenCalledWith("123");
  expect(await screen.findByText("Trang dịch")).toBeInTheDocument();
});

test("hiển thị lỗi chuyển video và cho phép thử lại", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "idle", message: "" });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([{
    id: "123", filename: "123.mp4", size_bytes: 5, created_at: "2026-01-01T00:00:00Z",
  }]);
  vi.spyOn(api, "importDouyinVideo").mockRejectedValue(new Error("File không phải video hợp lệ."));
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  await userEvent.click(await screen.findByRole("button", { name: "Chuyển sang dịch" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("File không phải video hợp lệ.");
  expect(screen.getByText("123.mp4")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Chuyển sang dịch" })).toBeEnabled();
});

test("xác nhận trước khi xóa video đã tải", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "idle", message: "" });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([{
    id: "123", filename: "123.mp4", size_bytes: 5, created_at: "2026-01-01T00:00:00Z",
  }]);
  const remove = vi.spyOn(api, "deleteDouyinVideo").mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  await userEvent.click(await screen.findByRole("button", { name: "Xóa" }));
  expect(remove).not.toHaveBeenCalled();
  expect(screen.getByText("123.mp4")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Xóa" }));
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("Công việc dịch đã tạo sẽ không bị xóa"));
  expect(remove).toHaveBeenCalledWith("123");
  expect(await screen.findByText("Chưa có video nào.")).toBeInTheDocument();
});

test("giữ video và hiển thị lỗi khi xóa thất bại", async () => {
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "idle", message: "" });
  vi.spyOn(api, "douyinVideos").mockResolvedValue([{
    id: "123", filename: "123.mp4", size_bytes: 5, created_at: "2026-01-01T00:00:00Z",
  }]);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  vi.spyOn(api, "deleteDouyinVideo").mockRejectedValue(new Error("Không thể xóa video khỏi máy chủ."));
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  await userEvent.click(await screen.findByRole("button", { name: "Xóa" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Không thể xóa video khỏi máy chủ.");
  expect(screen.getByText("123.mp4")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Xóa" })).toBeEnabled();
});

test("không hiện lại video đã xóa khi yêu cầu tải danh sách cũ hoàn tất", async () => {
  const video = { id: "123", filename: "123.mp4", size_bytes: 5, created_at: "2026-01-01T00:00:00Z" };
  let resolveOldList: (videos: DouyinVideo[]) => void = () => {};
  const oldList = new Promise<DouyinVideo[]>((resolve) => { resolveOldList = resolve; });
  vi.spyOn(api, "douyinStatus").mockResolvedValue({ status: "downloading", message: "Đang tải video..." });
  const list = vi.spyOn(api, "douyinVideos").mockResolvedValueOnce([video]).mockReturnValueOnce(oldList);
  vi.spyOn(api, "deleteDouyinVideo").mockResolvedValue(undefined);
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<MemoryRouter><DouyinPage /></MemoryRouter>);
  await screen.findByText("123.mp4");
  await waitFor(() => expect(list).toHaveBeenCalledTimes(2), { timeout: 3500 });
  await userEvent.click(screen.getByRole("button", { name: "Xóa" }));
  await act(async () => { resolveOldList([video]); });
  expect(screen.queryByText("123.mp4")).not.toBeInTheDocument();
  expect(screen.getByText("Chưa có video nào.")).toBeInTheDocument();
});

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api, type LocalModel, type ModelSettings } from "../api/client";
import { ModelSettingsPage } from "./ModelSettingsPage";

beforeEach(() => {
  vi.spyOn(api, "deepLUsage").mockResolvedValue({
    character_count: 1200, character_limit: 5000, api_key_character_count: null, api_key_character_limit: null,
  });
  vi.spyOn(api, "vieNeuBalance").mockResolvedValue({
    remaining: 50, spendableTokens: 70, activeGrants: 2, totalRemainingTokens: 820, shared: false,
    plan: { totalTokens: 1000, remainingTokens: 800, dailyRemaining: 50, weeklyRemaining: null,
      dailyResetAt: null, weeklyResetAt: null, expiresAt: null },
  });
  vi.spyOn(api, "geminiQuota").mockResolvedValue({ project: "my-project", limits: [], usage: [] });
});

test("hiển thị hạn mức và mẫu Gemini riêng biệt, báo rõ khi Google không có số liệu", async () => {
  vi.spyOn(api, "getModelSettings").mockResolvedValue({
    entries: [], platform: "Darwin", architecture: "arm64", ocr_available: true, progress: null,
  });
  vi.mocked(api.geminiQuota).mockResolvedValueOnce({
    project: "my-project",
    limits: [{ metric: "test", name: "Giới hạn thử", unit: "1/min", dimensions: { model: "flash" }, value: "25" }],
    usage: [{ labels: { quota_metric: "test", window_size: "60" }, location: "", value: "3",
      time: "2025-01-01T00:00:00Z" }],
  });
  render(<ModelSettingsPage />);
  expect(await screen.findByText("Dự án Google Cloud: my-project")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Hạn mức Google (1)"));
  await userEvent.click(screen.getByText("Mẫu sử dụng gần nhất (1)"));
  expect(screen.getByText("Giới hạn thử")).toBeVisible();
  expect(screen.getByText(/Mẫu sử dụng không phải số còn lại/)).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Làm mới Google Gemini" }));
  await userEvent.click(await screen.findByText("Mẫu sử dụng gần nhất (0)"));
  expect(screen.getByText("Google không trả mẫu sử dụng trong 1 giờ qua.")).toBeVisible();
});

test("lỗi xác thực Gemini không ảnh hưởng hạn mức khác và vẫn mở được AI Studio", async () => {
  vi.spyOn(api, "getModelSettings").mockResolvedValue({
    entries: [], platform: "Darwin", architecture: "arm64", ocr_available: true, progress: null,
  });
  vi.mocked(api.geminiQuota).mockRejectedValueOnce(new Error("Chưa xác thực Google Cloud"));
  render(<ModelSettingsPage />);
  expect(await screen.findByText("Chưa xác thực Google Cloud")).toBeInTheDocument();
  expect(await screen.findByText("3.800 ký tự")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Mở số liệu chính thức/ }))
    .toHaveAttribute("href", "https://aistudio.google.com/usage");
});

afterEach(() => vi.restoreAllMocks());

test("phân biệt hạn mức gói và số dùng ngay, lỗi làm mới không ảnh hưởng dịch vụ khác", async () => {
  vi.spyOn(api, "getModelSettings").mockResolvedValue({
    entries: [], platform: "Darwin", architecture: "arm64", ocr_available: true, progress: null,
  });
  render(<ModelSettingsPage />);
  expect(await screen.findByText("3.800 ký tự")).toBeInTheDocument();
  expect(screen.getByText("800 token")).toBeInTheDocument();
  expect(screen.getByText("70 token")).toBeInTheDocument();
  expect(screen.getByText(/Tối đa 50 token/)).toBeInTheDocument();
  vi.mocked(api.deepLUsage).mockRejectedValueOnce(new Error("DeepL không phản hồi"));
  await userEvent.click(screen.getByRole("button", { name: "Làm mới DeepL" }));
  expect(await screen.findByText("DeepL không phản hồi")).toBeInTheDocument();
  expect(screen.getByText("800 token")).toBeInTheDocument();
  expect(api.vieNeuBalance).toHaveBeenCalledTimes(1);
});

test.each(["deepl", "gemini"])("%s chỉ cho dùng mặc định sau khi dịch thử, không yêu cầu cài model", async (id) => {
  const model: LocalModel = {
    id, stage: "translate", label: `${id} · Trung → Việt`, note: "", tag: null, size_bytes: null,
    installed: true, active: false, check: null, runtime_error: null, removable: false,
  };
  vi.spyOn(api, "getModelSettings").mockImplementation(async () => ({
    entries: [{ ...model }], platform: "Darwin", architecture: "arm64", ocr_available: true, progress: null,
  }));
  const verify = vi.spyOn(api, "testModel").mockImplementation(async () => {
    model.check = "Xin chào";
    return { message: model.check };
  });
  const activate = vi.spyOn(api, "setDefaultModels").mockResolvedValue({ message: "Đã lưu" });
  render(<ModelSettingsPage />);
  const controls = within((await screen.findByText(model.label)).closest("li")!);
  expect(controls.queryByRole("button", { name: "Cài đặt" })).not.toBeInTheDocument();
  const save = controls.getByRole("button", { name: "Dùng mặc định" });
  expect(save).toBeDisabled();
  await userEvent.click(controls.getByRole("button", { name: "Dịch thử" }));
  expect(verify).toHaveBeenCalledWith(id);
  await userEvent.click(save);
  expect(activate).toHaveBeenCalledWith([id]);
});

test("chọn Gemini Pro để thử mà không đổi mặc định Flash-Lite ngay", async () => {
  const lite: LocalModel = {
    id: "gemini", stage: "translate", label: "Flash-Lite", note: "", tag: null, size_bytes: null,
    installed: true, active: true, check: "Đã thử", runtime_error: null, removable: false,
  };
  const pro = { ...lite, id: "gemini-2.5-pro", label: "Pro", active: false, check: null };
  vi.spyOn(api, "getModelSettings").mockResolvedValue({
    entries: [pro, lite], platform: "Darwin", architecture: "arm64", ocr_available: true, progress: null,
  });
  const verify = vi.spyOn(api, "testModel").mockResolvedValue({ message: "Đã thử Pro" });
  const save = vi.spyOn(api, "setDefaultModels");
  render(<ModelSettingsPage />);
  const selector = await screen.findByRole("combobox", { name: "Google Gemini" });
  expect(selector).toHaveValue(lite.id);
  await userEvent.selectOptions(selector, pro.id);
  expect(screen.getByText("Mặc định: Flash-Lite")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Dùng mặc định" })).toBeDisabled();
  await userEvent.click(screen.getByRole("button", { name: "Dịch thử" }));
  expect(verify).toHaveBeenCalledWith(pro.id);
  expect(save).not.toHaveBeenCalled();
});

test("cài model theo link và chạy thử trước khi đặt mặc định", async () => {
  const model: LocalModel = {
    id: "qwen-1.5b", stage: "translate", label: "Qwen2.5 1.5B", tag: "qwen2.5:1.5b", note: "Dịch từng câu",
    size_bytes: null, installed: false, active: false, check: null, runtime_error: null, removable: true,
  };
  const settings: ModelSettings = {
    entries: [model], platform: "Darwin", architecture: "arm64", ocr_available: true, progress: null,
  };
  vi.spyOn(api, "getModelSettings").mockImplementation(async () => ({ ...settings, entries: [{ ...model }] }));
  const install = vi.spyOn(api, "installModel").mockImplementation(async () => {
    model.installed = true;
    return { message: "Đã cài đặt." };
  });
  const verify = vi.spyOn(api, "testModel").mockImplementation(async () => {
    model.check = "Bản dịch mẫu";
    return { message: model.check };
  });
  const activate = vi.spyOn(api, "setDefaultModels").mockImplementation(async () => {
    model.active = true;
    return { message: "Đã lưu mặc định" };
  });

  render(<ModelSettingsPage />);
  const card = (await screen.findByText("Qwen2.5 1.5B")).closest("li")!;
  const controls = within(card);
  expect(controls.getByRole("button", { name: "Dùng mặc định" })).toBeDisabled();
  const link = "https://ollama.com/library/qwen2.5:1.5b";
  await userEvent.type(screen.getByLabelText("Tên hoặc link Ollama trong danh mục"), link);
  await userEvent.click(screen.getByRole("button", { name: "Cài model" }));
  expect(install).toHaveBeenCalledWith(link);
  expect(controls.getByRole("button", { name: "Dùng mặc định" })).toBeDisabled();
  await userEvent.click(controls.getByRole("button", { name: "Chạy thử" }));
  expect(verify).toHaveBeenCalledWith(model.id);
  await userEvent.click(controls.getByRole("button", { name: "Dùng mặc định" }));
  expect(activate).toHaveBeenCalledWith([model.id]);
  expect(await controls.findByText("· Mặc định")).toBeVisible();
});

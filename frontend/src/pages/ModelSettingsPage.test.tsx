import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api, type LocalModel, type ModelSettings } from "../api/client";
import { ModelSettingsPage } from "./ModelSettingsPage";

afterEach(() => vi.restoreAllMocks());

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

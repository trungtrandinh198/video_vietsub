import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import * as client from "../api/client";
import { Upload } from "./Upload";

afterEach(() => { vi.restoreAllMocks(); });

test("chặn sai đuôi file, nút Bắt đầu bị khóa", async () => {
  render(<MemoryRouter><Upload /></MemoryRouter>);
  const input = screen.getByTestId("upload-input") as HTMLInputElement;
  await userEvent.upload(input, new File(["x"], "virus.exe"), { applyAccept: false });
  expect(screen.getByRole("alert")).toHaveTextContent(".mp4");
  expect(screen.getByTestId("start-button")).toBeDisabled();
});

test("file hợp lệ mở khóa nút Bắt đầu", async () => {
  render(<MemoryRouter><Upload /></MemoryRouter>);
  await userEvent.upload(screen.getByTestId("upload-input"), new File(["x"], "clip.mp4", { type: "video/mp4" }));
  expect(screen.getByTestId("start-button")).toBeEnabled();
});

test("chọn dịch chung trước khi tải lên", async () => {
  const create = vi.spyOn(client, "createJob").mockReturnValue(new Promise(() => {}));
  render(<MemoryRouter><Upload /></MemoryRouter>);
  await userEvent.upload(screen.getByTestId("upload-input"), new File(["x"], "clip.mp4", { type: "video/mp4" }));
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Cách dịch" }), "joint");
  await userEvent.click(screen.getByTestId("start-button"));
  expect(create).toHaveBeenCalledWith(expect.any(File), expect.objectContaining({ translation_mode: "joint" }), expect.any(Function));
});

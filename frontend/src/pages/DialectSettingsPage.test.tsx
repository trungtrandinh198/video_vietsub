import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { api } from "../api/client";
import { DialectSettingsPage } from "./DialectSettingsPage";

afterEach(() => vi.restoreAllMocks());

test("tạo và sửa các quy tắc trong bộ từ", async () => {
  vi.spyOn(api, "listDialectPacks").mockResolvedValue([
    { id: 1, name: "Huế", rules: [{ source: "mày", target: "mi" }] },
  ]);
  const create = vi.spyOn(api, "createDialectPack").mockImplementation(async (pack) => ({ id: 2, ...pack }));
  const update = vi.spyOn(api, "updateDialectPack").mockImplementation(async (id, pack) => ({ id, ...pack }));
  render(<MemoryRouter><DialectSettingsPage /></MemoryRouter>);
  await screen.findByDisplayValue("Huế");
  await userEvent.click(screen.getByRole("button", { name: "Tạo bộ mới" }));
  fireEvent.change(screen.getByLabelText("Tên bộ từ"), { target: { value: "Bộ riêng" } });
  fireEvent.change(screen.getByLabelText("Từ gốc 1"), { target: { value: "cậu" } });
  fireEvent.change(screen.getByLabelText("Đổi thành 1"), { target: { value: "mi" } });
  await userEvent.click(screen.getByRole("button", { name: "Lưu bộ từ" }));
  expect(create).toHaveBeenCalledWith({ name: "Bộ riêng", rules: [{ source: "cậu", target: "mi" }] });
  await userEvent.click(screen.getByRole("button", { name: "Thêm quy tắc" }));
  fireEvent.change(screen.getByLabelText("Từ gốc 2"), { target: { value: "tớ" } });
  fireEvent.change(screen.getByLabelText("Đổi thành 2"), { target: { value: "tau" } });
  await userEvent.click(screen.getByRole("button", { name: "Lưu bộ từ" }));
  expect(update).toHaveBeenCalledWith(2, { name: "Bộ riêng", rules: [
    { source: "cậu", target: "mi" }, { source: "tớ", target: "tau" },
  ] });
});

import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { ApiError, api } from "./api/client";
import App from "./App";

afterEach(() => { vi.restoreAllMocks(); });

test("shows login for an unauthenticated user and opens the app after login", async () => {
  vi.spyOn(api, "getCurrentUser").mockRejectedValue(new ApiError("UNAUTHENTICATED", "Đăng nhập", 401));
  const login = vi.spyOn(api, "login").mockResolvedValue({ username: "admin" });

  render(<MemoryRouter><App /></MemoryRouter>);
  await userEvent.type(await screen.findByLabelText("Tài khoản"), "admin");
  await userEvent.type(screen.getByLabelText("Mật khẩu"), "strong-password");
  await userEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));

  await waitFor(() => expect(login).toHaveBeenCalledWith("admin", "strong-password"));
  expect(await screen.findByRole("link", { name: /Tải lên/ })).toBeVisible();
  expect(screen.getByText("admin")).toBeVisible();
});

test("returns to the login form after logout", async () => {
  vi.spyOn(api, "getCurrentUser").mockResolvedValue({ username: "admin" });
  vi.spyOn(api, "logout").mockResolvedValue(undefined);

  render(<MemoryRouter><App /></MemoryRouter>);
  await userEvent.click(await screen.findByRole("button", { name: "Đăng xuất" }));

  expect(await screen.findByLabelText("Tài khoản")).toBeVisible();
});

import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";

function makeSample(): string {
  const dir = mkdtempSync(join(tmpdir(), "e2e-"));
  const file = join(dir, "clip.mp4");
  execFileSync("ffmpeg", ["-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25",
    "-f", "lavfi", "-i", "sine=frequency=440", "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", file]);
  return file;
}

test("E1: tải lên → sửa phụ đề → chèn → tải về", async ({ page }) => {
  const sample = makeSample();
  await page.goto("/");
  await page.getByTestId("upload-input").setInputFiles(sample);
  await page.getByTestId("start-button").click();

  await expect(page.getByTestId("segment-row")).toHaveCount(3, { timeout: 30_000 });
  await expect(page.getByTestId("job-status")).toHaveText("Chờ duyệt phụ đề");

  const first = page.getByTestId("vi-input").first();
  await expect(first).toHaveValue("");
  await page.getByRole("button", { name: "Dịch tất cả" }).click();
  await page.getByRole("dialog", { name: "Xác nhận dịch phụ đề" }).getByRole("button", { name: "Bắt đầu dịch" }).click();
  await expect(first).not.toHaveValue("");
  await first.fill("Xin chào các bạn");
  await expect(page.getByText("Có thay đổi chưa lưu")).toBeVisible();
  await page.getByTestId("save-button").click();
  await expect(page.getByText("Đã lưu.")).toBeVisible();

  await page.getByLabel("Thêm lồng tiếng").uncheck();
  const [dl] = await Promise.all([page.waitForEvent("download", { timeout: 60_000 }), page.getByTestId("render-button").click()]);
  await expect(page.getByTestId("download-mp4")).toBeVisible({ timeout: 60_000 });
  const path = await dl.path();
  expect(statSync(path).size).toBeGreaterThan(1000);

  const srt = await page.request.get(page.url().replace("/jobs/", "/api/jobs/") + "/download?type=srt");
  expect(await srt.text()).toContain("Xin chào các bạn");
  expect(readFileSync(path).subarray(4, 8).toString()).toBe("ftyp");

  // danh sách công việc hiện job đã hoàn tất
  await page.goto("/jobs");
  await expect(page.getByTestId("job-status").first()).toHaveText("Hoàn tất");
});

test("tải lên sai đuôi file bị chặn", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("upload-input").setInputFiles({ name: "a.exe", mimeType: "application/octet-stream", buffer: Buffer.from("x") });
  await expect(page.getByRole("alert")).toContainText(".mp4");
  await expect(page.getByTestId("start-button")).toBeDisabled();
});

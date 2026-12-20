import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { api, type Segment } from "../api/client";
import { DialectMapping, makeDialectMapper } from "./DialectMapping";

afterEach(() => vi.restoreAllMocks());

test("khớp nguyên từ Unicode, ưu tiên cụm dài, giữ hoa và không đổi dây chuyền", () => {
  const rules = [
    { source: "mày", target: "mi" }, { source: "mi", target: "bạn" },
    { source: "thế", target: "rứa" }, { source: "thế nào", target: "răng" },
    { source: "a.b", target: "x" },
  ];
  expect(makeDialectMapper(rules)("Mày, MÀY! thằngmày mày_1 thế nào, THẾ NÀO; a.b axb mi."))
    .toBe("Mi, MI! thằngmày mày_1 răng, RĂNG; x axb bạn.");
});

test("chọn bộ và áp dụng lên bản nháp, giữ dữ liệu khác", async () => {
  vi.spyOn(api, "listDialectPacks").mockResolvedValue([
    { id: 1, name: "Huế", rules: [{ source: "mày", target: "mi" }] },
    { id: 2, name: "Nam", rules: [{ source: "mày", target: "bạn" }] },
  ]);
  const rows: Segment[] = [
    { idx: 0, start_ms: 0, end_ms: 1000, zh: "你", vi: "Mày đây", edited: false },
    { idx: 1, start_ms: 1000, end_ms: 2000, zh: "", vi: "Khác", edited: true, excluded: true },
  ];
  const apply = vi.fn();
  render(<MemoryRouter><DialectMapping segments={rows} disabled={false} onApply={apply} /></MemoryRouter>);
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Bộ từ" }), "2");
  fireEvent.click(screen.getByRole("button", { name: "Áp dụng bộ từ" }));
  expect(apply).toHaveBeenCalledWith([{ ...rows[0], vi: "Bạn đây" }, rows[1]]);
  expect(screen.getByRole("status")).toHaveTextContent("1 dòng");
});

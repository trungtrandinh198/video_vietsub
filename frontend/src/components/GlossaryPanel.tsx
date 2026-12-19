import { useEffect, useState } from "react";
import { api, type GlossaryItem } from "../api/client";

export function GlossaryPanel() {
  const [items, setItems] = useState<GlossaryItem[]>([]);
  const [zh, setZh] = useState("");
  const [vi, setVi] = useState("");
  const [error, setError] = useState("");

  const load = () => api.listGlossary().then(setItems).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function add() {
    setError("");
    if (!zh.trim() || !vi.trim()) return;
    try {
      await api.addGlossary(zh.trim(), vi.trim());
      setZh(""); setVi("");
      load();
    } catch (e: any) { setError(e.message); }
  }

  return (
    <details className="surface p-4 text-sm">
      <summary className="cursor-pointer font-medium">Bảng thuật ngữ ({items.length})</summary>
      <p className="mt-2 text-xs text-stone-500">Áp dụng cho các công việc dịch về sau, không đổi bản đã dịch.</p>
      <ul className="mt-2 space-y-1">
        {items.map((g) => (
          <li key={g.id} className="flex items-center justify-between gap-2">
            <span>{g.zh} → {g.vi}</span>
            <button className="text-xs text-red-700 hover:underline" onClick={() => api.deleteGlossary(g.id).then(load)}>Xóa</button>
          </li>
        ))}
      </ul>
      <div className="mt-2 flex flex-wrap gap-2">
        <input value={zh} onChange={(e) => setZh(e.target.value)} placeholder="Tiếng Trung" aria-label="Từ tiếng Trung" className="field min-w-0 flex-1" />
        <input value={vi} onChange={(e) => setVi(e.target.value)} placeholder="Tiếng Việt" aria-label="Từ tiếng Việt" className="field min-w-0 flex-1" />
        <button onClick={add} className="btn-secondary shrink-0">Thêm</button>
      </div>
      {error && <p role="alert" className="mt-1 text-xs text-red-700">{error}</p>}
    </details>
  );
}

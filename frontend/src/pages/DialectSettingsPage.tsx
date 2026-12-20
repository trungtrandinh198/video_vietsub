import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type DialectPack, type DialectPackInput } from "../api/client";

const emptyPack = (): DialectPackInput => ({ name: "", rules: [{ source: "", target: "" }] });

export function DialectSettingsPage() {
  const [packs, setPacks] = useState<DialectPack[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [draft, setDraft] = useState<DialectPackInput>(emptyPack);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    api.listDialectPacks().then((items) => {
      if (!active) return;
      setPacks(items);
      if (items[0]) { setSelected(items[0].id); setDraft({ name: items[0].name, rules: items[0].rules }); }
    }).catch((e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được bộ từ địa phương.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  const original = packs.find((pack) => pack.id === selected);
  const dirty = JSON.stringify(draft) !== JSON.stringify(original
    ? { name: original.name, rules: original.rules } : emptyPack());

  function choose(pack?: DialectPack) {
    if (dirty && !confirm("Bỏ các thay đổi chưa lưu?")) return;
    setSelected(pack?.id ?? null);
    setDraft(pack ? { name: pack.name, rules: pack.rules } : emptyPack());
    setError(""); setMessage("");
  }

  async function save() {
    setBusy(true); setError(""); setMessage("");
    try {
      const saved = selected === null ? await api.createDialectPack(draft) : await api.updateDialectPack(selected, draft);
      setPacks((items) => selected === null ? [...items, saved] : items.map((item) => item.id === saved.id ? saved : item));
      setSelected(saved.id);
      setDraft({ name: saved.name, rules: saved.rules });
      setMessage("Đã lưu bộ từ.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không lưu được bộ từ.");
    } finally { setBusy(false); }
  }

  async function remove() {
    if (selected === null || !confirm("Xóa bộ từ này? Phụ đề đã lưu không thay đổi.")) return;
    setBusy(true); setError(""); setMessage("");
    try {
      await api.deleteDialectPack(selected);
      const remaining = packs.filter((item) => item.id !== selected);
      setPacks(remaining);
      setSelected(remaining[0]?.id ?? null);
      setDraft(remaining[0] ? { name: remaining[0].name, rules: remaining[0].rules } : emptyPack());
      setMessage("Đã xóa bộ từ.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không xóa được bộ từ.");
    } finally { setBusy(false); }
  }

  return (
    <section className="mx-auto max-w-6xl space-y-5">
      <header className="space-y-2">
        <p className="eyebrow">Cài đặt / Ngôn ngữ địa phương</p>
        <h1 className="page-title">Bộ từ địa phương</h1>
        <Link to="/settings/models" className="text-sm text-indigo-700 underline">Quản lý model</Link>
        <p className="text-sm text-slate-500">Tạo bộ từ rồi chọn áp dụng trong trình sửa sau khi dịch. Các bộ mẫu chỉ là gợi ý, hãy kiểm tra theo ngữ cảnh.</p>
      </header>
      {error && <p role="alert" className="rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {message && <p role="status" className="text-sm text-emerald-800">{message}</p>}
      {loading ? <p>Đang tải bộ từ…</p> : <div className="surface space-y-4 p-5">
        <div className="flex flex-wrap gap-2">
          {packs.map((pack) => <button key={pack.id} type="button" className="btn-secondary"
            disabled={busy} aria-pressed={selected === pack.id} onClick={() => choose(pack)}>{pack.name}</button>)}
          <button type="button" className="btn-secondary" disabled={busy} onClick={() => choose()}>Tạo bộ mới</button>
        </div>
        <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save(); }}>
          <label className="block text-sm">Tên bộ từ
            <input className="field mt-1 block w-full" maxLength={100} required value={draft.name} disabled={busy}
              onChange={(e) => setDraft({ ...draft, name: e.currentTarget.value })} />
          </label>
          <div className="space-y-2">
            {draft.rules.map((rule, index) => <div key={index} className="flex flex-wrap items-end gap-2">
              <label className="min-w-40 flex-1 text-sm">Từ gốc {index + 1}
                <input className="field mt-1 block w-full" maxLength={100} required value={rule.source} disabled={busy}
                  onChange={(e) => setDraft({ ...draft, rules: draft.rules.map((r, i) =>
                    i === index ? { ...r, source: e.currentTarget.value } : r) })} />
              </label>
              <label className="min-w-40 flex-1 text-sm">Đổi thành {index + 1}
                <input className="field mt-1 block w-full" maxLength={100} required value={rule.target} disabled={busy}
                  onChange={(e) => setDraft({ ...draft, rules: draft.rules.map((r, i) =>
                    i === index ? { ...r, target: e.currentTarget.value } : r) })} />
              </label>
              <button type="button" className="btn-secondary" disabled={busy || draft.rules.length === 1}
                aria-label={`Xóa quy tắc ${index + 1}`}
                onClick={() => setDraft({ ...draft, rules: draft.rules.filter((_, i) => i !== index) })}>Xóa</button>
            </div>)}
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary" disabled={busy || draft.rules.length >= 500}
              onClick={() => setDraft({ ...draft, rules: [...draft.rules, { source: "", target: "" }] })}>Thêm quy tắc</button>
            <button type="submit" className="btn-primary" disabled={busy}>Lưu bộ từ</button>
            {selected !== null && <button type="button" className="btn-secondary" disabled={busy}
              onClick={() => void remove()}>Xóa bộ từ</button>}
          </div>
        </form>
      </div>}
    </section>
  );
}

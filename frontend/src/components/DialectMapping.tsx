import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type DialectPack, type DialectRule, type Segment } from "../api/client";
import { Icon } from "./Icon";

export function makeDialectMapper(rules: DialectRule[]): (text: string) => string {
  const sorted = [...rules].sort((a, b) => b.source.length - a.source.length);
  if (!sorted.length) return (text) => text;
  const alternatives = sorted.map(({ source }) => `(${source.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`).join("|");
  const pattern = new RegExp(`(?<![\\p{L}\\p{M}\\p{N}_])(?:${alternatives})(?![\\p{L}\\p{M}\\p{N}_])`, "giu");
  return (text) => text.replace(pattern, (match: string, ...args: unknown[]) => {
    const index = args.slice(0, sorted.length).findIndex((group) => group !== undefined);
    const target = sorted[index].target;
    if (match === match.toLocaleUpperCase() && match !== match.toLocaleLowerCase()) return target.toLocaleUpperCase();
    if (match[0] === match[0].toLocaleUpperCase() && match.slice(1) === match.slice(1).toLocaleLowerCase()) {
      return target[0].toLocaleUpperCase() + target.slice(1);
    }
    return target;
  });
}

export function DialectMapping({ segments, disabled, hasUnsavedChanges, onApply }: {
  segments: Segment[]; disabled: boolean; hasUnsavedChanges?: boolean; onApply: (segments: Segment[]) => void;
}) {
  const [packs, setPacks] = useState<DialectPack[]>([]);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    api.listDialectPacks().then((items) => {
      if (active) { setPacks(items); setSelected(items[0] ? String(items[0].id) : ""); }
    }).catch((e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được bộ từ địa phương.");
    });
    return () => { active = false; };
  }, []);

  function apply() {
    const pack = packs.find((item) => String(item.id) === selected);
    if (!pack) return;
    const mapText = makeDialectMapper(pack.rules);
    const updated = segments.map((segment) => ({ ...segment, vi: mapText(segment.vi) }));
    const changed = updated.filter((segment, i) => segment.vi !== segments[i].vi).length;
    if (changed) onApply(updated);
    setMessage(changed ? `Đã đổi ${changed} dòng. Kiểm tra rồi bấm Lưu.` : "Không có từ nào cần đổi.");
  }

  return <div className="surface space-y-2 p-3.5 text-sm">
    <h2 className="editor-label"><Icon name="translate" />Ngôn ngữ địa phương</h2>
    {error && <p role="alert" className="text-red-700">{error}</p>}
    <div className="flex items-center gap-1.5">
      <label className="min-w-0 flex-1"><span className="sr-only">Bộ từ</span>
        <select className="field block w-full" value={selected} disabled={disabled || !packs.length}
          onChange={(e) => { setSelected(e.currentTarget.value); setMessage(""); }}>
          {!packs.length && <option value="">Chưa có bộ từ</option>}
          {packs.map((pack) => <option key={pack.id} value={pack.id}>{pack.name}</option>)}
        </select>
      </label>
      <button type="button" className="btn-secondary px-2.5" disabled={disabled || !selected || !segments.length}
        aria-label="Áp dụng bộ từ" title="Áp dụng bộ từ vào bản nháp" onClick={apply}>Áp dụng</button>
      <Link to="/settings/dialects" aria-label="Cài đặt bộ từ" title="Cài đặt bộ từ" className="editor-icon" onClick={(event) => {
        if (hasUnsavedChanges && !confirm("Rời trang sẽ bỏ các thay đổi chưa lưu. Tiếp tục?")) event.preventDefault();
      }}><Icon name="settings" /></Link>
    </div>
    {message && <p role="status" className="text-emerald-700">{message}</p>}
  </div>;
}

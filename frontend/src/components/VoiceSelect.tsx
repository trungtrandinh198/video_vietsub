import { useId, useRef, useState } from "react";

const fold = (text: string) => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/g, "d");

export function voiceOptions(voices: Record<string, string> = {}) {
  return Object.entries(voices).map(([name, description]) => ({
    name, description, search: fold(`${name} ${description}`),
  }));
}

export function VoiceSelect({ label, options, value, disabled, onChange }: {
  label: string; options: ReturnType<typeof voiceOptions>; value: string;
  disabled: boolean; onChange: (name: string) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const [query, setQuery] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const open = query !== null && !disabled;
  const terms = fold(query ?? "").trim().split(/\s+/);
  const filtered = query ? options.filter((o) => terms.every((term) => o.search.includes(term))) : options;
  const selected = options.find((o) => o.name === value);

  function show() {
    if (query !== null) return;
    setActive(0);
    setQuery("");
  }

  function choose(name: string) {
    onChange(name);
    setQuery(null);
    input.current?.blur();
  }

  return (
    <div className="relative min-w-40 flex-1">
      <label htmlFor={id} className="mb-1 block">{label}</label>
      <input id={id} ref={input} role="combobox" autoComplete="off" aria-autocomplete="list"
        aria-expanded={open} aria-controls={open ? `${id}-list` : undefined}
        aria-activedescendant={open && filtered[active] ? `${id}-${active}` : undefined}
        className="field w-full pr-8" disabled={disabled || !options.length}
        value={open ? query : value} placeholder={open ? "Tìm tên, vùng miền, mô tả…" : "Chưa có giọng"}
        onFocus={show} onClick={show} onBlur={() => setQuery(null)}
        onChange={(e) => { setQuery(e.currentTarget.value); setActive(0); if (list.current) list.current.scrollTop = 0; }}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing) return;
          if (e.key === "Escape") input.current?.blur();
          if (e.key === "Enter" && open && filtered[active]) {
            e.preventDefault();
            choose(filtered[active].name);
          }
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            show();
            const next = Math.max(0, Math.min(filtered.length - 1, active + (e.key === "ArrowDown" ? 1 : -1)));
            setActive(next);
            list.current?.children[next]?.scrollIntoView?.({ block: "nearest" });
          }
        }} />
      <span aria-hidden="true" className="pointer-events-none absolute right-3 top-8 text-slate-500">▾</span>
      {open && (
        <ul ref={list} id={`${id}-list`} role="listbox" aria-label={label}
          className="absolute z-30 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white p-1 shadow-lg">
          {filtered.map(({ name, description }, i) => (
            <li key={name} id={`${id}-${i}`} role="option" aria-selected={name === value}
              onMouseDown={(e) => e.preventDefault()} onClick={() => choose(name)}
              className={`cursor-pointer rounded px-3 py-2 hover:bg-indigo-50 ${active === i ? "bg-indigo-50" : ""}`}>
              <span className={name === value ? "font-semibold text-indigo-700" : "font-medium"}>{name}</span>
              <span className="block text-xs text-slate-500">{description}</span>
            </li>
          ))}
          {!filtered.length && <li role="presentation" className="p-3 text-slate-500">Không tìm thấy giọng.</li>}
        </ul>
      )}
      {value && <p className="mt-1 truncate text-xs text-slate-500">{selected?.description ?? "Giọng không có sẵn — chọn lại"}</p>}
    </div>
  );
}

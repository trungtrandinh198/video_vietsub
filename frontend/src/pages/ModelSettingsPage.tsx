import { useCallback, useEffect, useState } from "react";
import { api, type LocalModel, type ModelSettings, type ModelStage } from "../api/client";

const stages: { key: ModelStage; label: string }[] = [
  { key: "asr", label: "Nhận dạng lời thoại" }, { key: "translate", label: "Dịch Trung → Việt" },
  { key: "tts", label: "Lồng tiếng Việt" },
];
const profiles = [
  { name: "Cân bằng · Mac M1", ids: ["whisper-small", "gemma-4b"],
    note: "Whisper Small + TranslateGemma 4B. Giữ nguyên tùy chọn lồng tiếng." },
  { name: "Tiết kiệm RAM · CPU cũ", ids: ["whisper-base", "qwen-1.5b"],
    note: "Whisper Base + Qwen 1.5B thử nghiệm. Không yêu cầu GPU; nên thử độ chính xác trước." },
];
const button = "btn-secondary";
const size = (n: number) => n < 1024 ** 3 ? `${Math.round(n / 1024 ** 2)} MiB` : `${(n / 1024 ** 3).toFixed(1)} GiB`;

export function ModelSettingsPage() {
  const [data, setData] = useState<ModelSettings | null>(null);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try { setData(await api.getModelSettings()); }
    catch (e) { setError(e instanceof Error ? e.message : "Không tải được danh mục model."); }
  }, []);

  useEffect(() => { void load(); }, [load]);
  const polling = Boolean(busy || data?.progress);
  useEffect(() => {
    if (!polling) return;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [load, polling]);

  async function act(label: string, operation: () => Promise<{ message: string }>) {
    if (busy) return;
    setBusy(label);
    setMessage("");
    setError("");
    try { setMessage((await operation()).message); }
    catch (e) { setError(e instanceof Error ? e.message : "Không thực hiện được thao tác model."); }
    finally { await load(); setBusy(""); }
  }

  const progress = data?.progress;
  const locked = Boolean(busy || progress);
  const canActivate = (m?: LocalModel) => Boolean(m?.installed && m.check && !m.runtime_error);
  const modelName = (id: string) => data?.entries.find((model) => model.id === id)?.label ?? id;

  return (
    <section className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-2">
        <p className="eyebrow">Cài đặt / Model local</p>
        <h1 className="page-title">Quản lý model</h1>
        <p className="text-sm text-slate-500">Cài đặt → Chạy thử → Dùng mặc định cho video tải lên sau.</p>
        {data && <p className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">Máy hiện tại: {data.platform} · {data.architecture}</p>}
      </header>
      {error && <p role="alert" className="rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {message && <p role="status" className="text-sm text-emerald-800">{message}</p>}
      {locked && (
        <div role="status" className="space-y-1 rounded border border-sky-200 bg-sky-50 p-3 text-sm">
          <p>{progress ? `${modelName(progress.id)}: ${progress.message}` : busy}</p>
          {progress?.total && progress.done !== null
            ? <progress aria-label="Tiến độ tải model" value={progress.done} max={progress.total} className="block w-full" />
            : <progress aria-label="Đang xử lý model" className="block w-full" />}
        </div>
      )}
      <div>
      <div className="mb-3"><h2 className="font-semibold text-slate-900">Cấu hình gợi ý</h2><p className="mt-1 text-xs text-slate-500">Chọn cấu hình phù hợp với thiết bị của bạn.</p></div>
      <div className="grid gap-4 md:grid-cols-2">
        {profiles.map((profile) => {
          const ready = profile.ids.every((id) => canActivate(data?.entries.find((m) => m.id === id)));
          return (
            <section key={profile.name} className="surface space-y-3 p-5">
              <h2 className="font-semibold">{profile.name}</h2>
              <p className="text-sm text-stone-600">{profile.note}</p>
              {!ready && <p className="text-xs text-stone-600">Cài và chạy thử cả hai model ở danh mục bên dưới.</p>}
              <button type="button" disabled={locked || !ready} className={button}
                onClick={() => act("Đang lưu cấu hình", () => api.setDefaultModels(profile.ids))}>Áp dụng cấu hình</button>
            </section>
          );
        })}
      </div>
      </div>
      <form className="surface space-y-3 p-5" onSubmit={(event) => {
        event.preventDefault();
        void act("Đang cài model theo link", () => api.installModel(input.trim()));
      }}>
        <label className="block text-sm font-medium" htmlFor="model-tag">Tên hoặc link Ollama trong danh mục</label>
        <div className="flex flex-wrap gap-2">
          <input id="model-tag" value={input} onChange={(e) => setInput(e.currentTarget.value)}
            placeholder="https://ollama.com/library/translategemma:4b" maxLength={180}
            className="field min-w-0 flex-1" />
          <button type="submit" className={button} disabled={locked || !input.trim()}>Cài model</button>
        </div>
        <p className="text-xs text-stone-600">Link chỉ dùng để chọn model được hỗ trợ; chưa nhập GGUF hay kết nối server từ xa.</p>
      </form>
      {!data && !error && <p className="text-sm text-stone-600">Đang tải danh mục…</p>}
      {data && <>
        {stages.map(({ key, label }) => (
          <section key={key} className="surface space-y-2 p-5">
            <h2 className="font-semibold">{label}</h2>
            <ul className="divide-y divide-stone-200">
              {data.entries.filter((m) => m.stage === key).map((m) => (
                <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="font-medium">{m.label} {m.active && <span className="text-xs text-emerald-800">· Mặc định</span>}</p>
                    <p className="text-sm text-stone-600">{m.note}</p>
                    <p className="text-xs text-stone-600">
                      {m.installed ? "Đã có model" : "Chưa cài"}{m.size_bytes ? ` · ${size(m.size_bytes)} trên đĩa` : ""}
                      {m.tag ? ` · ${m.tag}` : ""}
                    </p>
                    {m.check && <p className="text-xs text-emerald-800">{m.check}</p>}
                    {m.runtime_error && <p className="break-words text-xs text-amber-800">{m.runtime_error}</p>}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {!m.installed && <button type="button" className={button} disabled={locked || !!m.runtime_error}
                      onClick={() => act(`Đang cài ${m.label}`, () => api.installModel(m.id))}>Cài đặt</button>}
                    <button type="button" className={button} disabled={locked || !m.installed || !!m.runtime_error}
                      onClick={() => act(`Đang thử ${m.label}`, () => api.testModel(m.id))}>Chạy thử</button>
                    <button type="button" className={button} disabled={locked || m.active || !canActivate(m)}
                      onClick={() => act("Đang lưu mặc định", () => api.setDefaultModels([m.id]))}>Dùng mặc định</button>
                    {m.removable && m.installed && !m.active &&
                      <button type="button" className={button} disabled={locked} onClick={() => {
                        if (confirm(`Gỡ ${m.label}? Video và phụ đề đã lưu không bị xóa.`)) {
                          void act(`Đang gỡ ${m.label}`, () => api.removeModel(m.id));
                        }
                      }}>Gỡ</button>}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ))}
        <p className="text-sm text-stone-600">
          OCR: {data.ocr_available ? "Apple Vision trên macOS (cần Swift)." : "Chưa có engine OCR cho hệ điều hành này."}
        </p>
      </>}
    </section>
  );
}

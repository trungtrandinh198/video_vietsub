import { useCallback, useEffect, useState } from "react";
import { api, type LocalModel, type ModelSettings, type ModelStage } from "../api/client";
import { ApiUsage } from "../components/ApiUsage";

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
const isGemini = (m: LocalModel) => m.id === "gemini" || m.id.startsWith("gemini-");
const size = (n: number) => n < 1024 ** 3 ? `${Math.round(n / 1024 ** 2)} MiB` : `${(n / 1024 ** 3).toFixed(1)} GiB`;

export function ModelSettingsPage() {
  const [data, setData] = useState<ModelSettings | null>(null);
  const [input, setInput] = useState("");
  const [geminiId, setGeminiId] = useState("");
  const [busy, setBusy] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try { setData(await api.getModelSettings()); }
    catch (e) { setError(e instanceof Error ? e.message : "Không tải được danh mục model."); }
  }, []);

  useEffect(() => { void load(); }, [load]);
  const polling = Boolean(Object.keys(busy).length || data?.progress);
  useEffect(() => {
    if (!polling) return;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [load, polling]);

  async function act(key: string, label: string, operation: () => Promise<{ message: string }>) {
    if (busy[key]) return;
    setBusy((current) => ({ ...current, [key]: label }));
    setMessage("");
    setError("");
    try { setMessage((await operation()).message); }
    catch (e) { setError(e instanceof Error ? e.message : "Không thực hiện được thao tác model."); }
    finally {
      await load();
      setBusy((current) => {
        const next = { ...current };
        delete next[key];
        return next;
      });
    }
  }

  const operations = data?.operations ?? (data?.progress ? [data.progress] : []);
  const geminiModels = data?.entries.filter(isGemini) ?? [];
  const activeGemini = geminiModels.find((m) => m.active);
  const selectedGemini = geminiModels.find((m) => m.id === geminiId) ?? activeGemini ?? geminiModels[0];
  const locked = Boolean(busy.defaults);
  const modelBusy = (id: string) => Boolean(busy[id] || operations.some((operation) => operation.id === id));
  const canActivate = (m?: LocalModel) => Boolean(m?.installed && m.check && !m.runtime_error);
  const modelName = (id: string) => data?.entries.find((model) => model.id === id)?.label ?? id;

  return (
    <section className="mx-auto max-w-6xl space-y-6">
      <header className="space-y-2">
        <p className="eyebrow">Cài đặt / Model và API</p>
        <h1 className="page-title">Quản lý model</h1>
        <p className="text-sm text-slate-500">DeepL, Google Gemini và nguồn lồng tiếng áp dụng cho lượt tiếp theo, kể cả video cũ. Lượt đang chạy không đổi. Model local mặc định áp dụng cho video tải lên sau.</p>
        <a href="/settings/dialects" className="text-sm text-indigo-700 underline">Bộ từ địa phương</a>
        {data && <p className="inline-block rounded-full bg-indigo-50 px-3 py-1 text-xs font-medium text-indigo-700">Máy hiện tại: {data.platform} · {data.architecture}</p>}
      </header>
      <ApiUsage />
      {error && <p role="alert" className="rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      {message && <p role="status" className="text-sm text-emerald-800">{message}</p>}
      {(operations.length > 0 || Object.keys(busy).length > 0) && (
        <div role="status" className="space-y-1 rounded border border-sky-200 bg-sky-50 p-3 text-sm">
          {operations.map((progress) => <div key={progress.id}>
            <p>{modelName(progress.id)}: {progress.message}</p>
            {progress.total && progress.done !== null
              ? <progress aria-label="Tiến độ tải model" value={progress.done} max={progress.total} className="block w-full" />
              : <progress aria-label="Đang xử lý model" className="block w-full" />}
          </div>)}
          {Object.entries(busy).filter(([key]) => !operations.some((operation) => operation.id === key))
            .map(([key, label]) => <p key={key}>{label}</p>)}
        </div>
      )}
      {data && data.fast_export !== undefined && (
        <section className="surface space-y-2 p-5">
          <label className="block font-semibold" htmlFor="export-mode">Xuất video MP4</label>
          <select id="export-mode" className="field max-w-full" disabled={locked}
            value={data.fast_export ? "fast" : "cpu"} onChange={(e) => {
              const fast = e.currentTarget.value === "fast";
              void act("defaults", "Đang lưu chế độ xuất", () => api.setFastExport(fast));
            }}>
            <option value="fast">Nhanh · Tự động</option>
            <option value="cpu">Chất lượng cao · CPU (x264)</option>
          </select>
          <p className="text-sm text-slate-600">Chế độ nhanh ưu tiên Apple VideoToolbox trên Mac, tự chuyển về CPU nếu lỗi.
            Khi chỉ lồng tiếng, không thêm logo hay phụ đề, ứng dụng giữ nguyên luồng hình H.264 tương thích.</p>
        </section>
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
              <button type="button" disabled={locked || !ready || profile.ids.some(modelBusy)} className={button}
                onClick={() => act("defaults", "Đang lưu cấu hình", () => api.setDefaultModels(profile.ids))}>Áp dụng cấu hình</button>
            </section>
          );
        })}
      </div>
      </div>
      <form className="surface space-y-3 p-5" onSubmit={(event) => {
        event.preventDefault();
        void act("install", "Đang cài model theo link", () => api.installModel(input.trim()));
      }}>
        <label className="block text-sm font-medium" htmlFor="model-tag">Tên hoặc link Ollama trong danh mục</label>
        <div className="flex flex-wrap gap-2">
          <input id="model-tag" value={input} onChange={(e) => setInput(e.currentTarget.value)}
            placeholder="https://ollama.com/library/translategemma:4b" maxLength={180}
            className="field min-w-0 flex-1" />
          <button type="submit" className={button} disabled={!!busy.install || !input.trim()}>Cài model</button>
        </div>
        <p className="text-xs text-stone-600">Link chỉ dùng để chọn model Ollama được hỗ trợ. Để dùng API VieNeu, chọn ở mục Lồng tiếng Việt.</p>
      </form>
      {!data && !error && <p className="text-sm text-stone-600">Đang tải danh mục…</p>}
      {data && <>
        {stages.map(({ key, label }) => (
          <section key={key} className="surface space-y-2 p-5">
            <h2 className="font-semibold">{label}</h2>
            <ul className="divide-y divide-stone-200">
              {data.entries.filter((m) => m.stage === key && (!isGemini(m) || m === selectedGemini)).map((m) => (
                <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <div className="min-w-0 flex-1">
                    {isGemini(m) ? <>
                      <label className="block font-medium" htmlFor="gemini-model">Google Gemini</label>
                      <select id="gemini-model" className="field my-1 max-w-full" value={m.id} disabled={locked}
                        onChange={(e) => setGeminiId(e.currentTarget.value)}>
                        {geminiModels.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
                      </select>
                      {activeGemini && <p className="text-xs text-emerald-800">Mặc định: {activeGemini.label}</p>}
                    </> : <p className="font-medium">{m.label} {m.active && <span className="text-xs text-emerald-800">· Mặc định</span>}</p>}
                    <p className="text-sm text-stone-600">{m.note}</p>
                    {m.id === "deepl" ? <p className="text-xs text-stone-600">
                      {m.installed ? "Đã cấu hình DEEPL_API_KEY · Tự nhận diện API Free hoặc Pro." : "Chưa có khóa API."}
                    </p> : isGemini(m) ? <p className="text-xs text-stone-600">
                      {m.installed ? "Đã cấu hình GEMINI_API_KEY · Không cần model trên máy." : "Chưa có khóa API."}
                    </p> : m.id === "vieneu-v4" ? <p className="text-xs text-stone-600">
                      {m.installed ? "Đã cấu hình VIENEU_KEY · Kiểm tra kết nối không tạo âm thanh." : "Chưa có khóa API."}
                    </p> : <p className="text-xs text-stone-600">
                      {m.installed ? "Đã có model" : "Chưa cài"}{m.size_bytes ? ` · ${size(m.size_bytes)} trên đĩa` : ""}
                      {m.tag ? ` · ${m.tag}` : ""}
                    </p>}
                    {m.check && <p className="text-xs text-emerald-800">{m.check}</p>}
                    {m.runtime_error && <p className="break-words text-xs text-amber-800">{m.runtime_error}</p>}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {!m.installed && !isGemini(m) && !["vieneu-v4", "deepl"].includes(m.id) && <button type="button" className={button} disabled={modelBusy(m.id) || !!m.runtime_error}
                      onClick={() => act(m.id, `Đang cài ${m.label}`, () => api.installModel(m.id))}>Cài đặt</button>}
                    <button type="button" className={button} disabled={modelBusy(m.id) || !m.installed || !!m.runtime_error}
                      onClick={() => act(m.id, `Đang thử ${m.label}`, () => api.testModel(m.id))}>
                      {m.id === "vieneu-v4" ? "Kiểm tra kết nối" : m.id === "deepl" || isGemini(m) ? "Dịch thử" : "Chạy thử"}</button>
                    <button type="button" className={button} disabled={locked || modelBusy(m.id) || m.active || !canActivate(m)}
                      onClick={() => act("defaults", "Đang lưu mặc định", () => api.setDefaultModels([m.id]))}>Dùng mặc định</button>
                    {m.removable && m.installed && !m.active &&
                      <button type="button" className={button} disabled={modelBusy(m.id)} onClick={() => {
                        if (confirm(`Gỡ ${m.label}? Video và phụ đề đã lưu không bị xóa.`)) {
                          void act(m.id, `Đang gỡ ${m.label}`, () => api.removeModel(m.id));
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

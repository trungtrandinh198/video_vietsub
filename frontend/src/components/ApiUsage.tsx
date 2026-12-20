import { useEffect, useState, type ReactNode } from "react";
import { api, type DeepLUsage, type GeminiQuota, type VieNeuBalance } from "../api/client";

const fmt = (n: number) => n.toLocaleString("vi-VN");
const date = (iso: string) => new Date(iso).toLocaleString("vi-VN", { dateStyle: "short", timeStyle: "short" });

function Meter({ used, limit, unit }: { used: number; limit: number | null; unit: string }) {
  const percent = limit ? Math.min(100, used / limit * 100) : 0;
  return (
    <div className="space-y-1">
      <p>Đã dùng <strong>{fmt(used)}</strong>{limit === null ? ` ${unit} · Không đặt giới hạn` : ` / ${fmt(limit)} ${unit}`}</p>
      {limit !== null && <>
        {limit > 0 && <progress aria-label={`Tỷ lệ ${unit} đã dùng`} max={limit} value={Math.min(used, limit)}
          className={`block h-2 w-full ${percent >= 90 ? "accent-amber-600" : "accent-indigo-600"}`} />}
        <p>Còn lại <strong>{fmt(Math.max(0, limit - used))} {unit}</strong>
          {limit > 0 && ` · Đã dùng ${fmt(Math.round(percent * 10) / 10)}%`}</p>
      </>}
    </div>
  );
}

function DeepLStats({ data }: { data: DeepLUsage }) {
  const limit = (n: number) => n === 1_000_000_000_000 ? null : n;
  return <>
    <p className="text-slate-500">Tài khoản · Kỳ thanh toán hiện tại</p>
    <Meter used={data.character_count} limit={limit(data.character_limit)} unit="ký tự" />
    {data.api_key_character_count !== null && data.api_key_character_limit !== null && <>
      <p className="text-slate-500">Riêng khóa API đang dùng</p>
      <Meter used={data.api_key_character_count} limit={limit(data.api_key_character_limit)} unit="ký tự" />
    </>}
    <p className="text-xs text-slate-500">Số liệu DeepL có thể chậm vài phút.</p>
  </>;
}

function VieNeuStats({ data }: { data: VieNeuBalance }) {
  const { plan } = data;
  return <>
    {plan && !data.shared && <>
      <p className="text-slate-500">Hạn mức gói{plan.expiresAt && ` · Hết hạn ${date(plan.expiresAt)}`}</p>
      <Meter used={plan.totalTokens - plan.remainingTokens} limit={plan.totalTokens} unit="token" />
      {plan.dailyRemaining !== null && <p>Hôm nay còn {fmt(plan.dailyRemaining)} token
        {plan.dailyResetAt && ` · Đặt lại ${date(plan.dailyResetAt)}`}</p>}
      {plan.weeklyRemaining !== null && <p>Tuần này còn {fmt(plan.weeklyRemaining)} token
        {plan.weeklyResetAt && ` · Đặt lại ${date(plan.weeklyResetAt)}`}</p>}
    </>}
    {data.shared && <p>Gói dùng chung · Không có hạn mức riêng.</p>}
    <p>Dùng được ngay: <strong>{fmt(data.spendableTokens)} token</strong> · Tối đa {fmt(data.remaining)} token/yêu cầu</p>
    {data.activeGrants > 1 && <p>Tổng còn lại trên {data.activeGrants} gói: {fmt(data.totalRemainingTokens)} token</p>}
  </>;
}

function GeminiStats({ data }: { data: GeminiQuota }) {
  return <>
    <p className="text-slate-500">Dự án Google Cloud: {data.project}</p>
    <p className="text-xs text-slate-500">
      Số liệu Google cung cấp cho dự án, có thể cập nhật trễ hoặc không bao gồm mọi model.
      Mẫu sử dụng không phải số còn lại và không được tự ghép với hạn mức.
    </p>
    <details>
      <summary className="cursor-pointer font-medium">Hạn mức Google ({data.limits.length})</summary>
      {data.limits.length === 0 && <p>Google không trả dữ liệu hạn mức.</p>}
      <ul className="mt-2 space-y-2">
        {data.limits.map((limit, index) => <li key={index}>
          <strong>{limit.name}</strong> · {limit.value ?? "Không có dữ liệu"} · {limit.unit}
          {Object.entries(limit.dimensions).map(([key, value]) => ` · ${key}: ${value}`)}
        </li>)}
      </ul>
    </details>
    <details>
      <summary className="cursor-pointer font-medium">Mẫu sử dụng gần nhất ({data.usage.length})</summary>
      {data.usage.length === 0 && <p>Google không trả mẫu sử dụng trong 1 giờ qua.</p>}
      <ul className="mt-2 space-y-2">
        {data.usage.map((sample, index) => <li key={index}>
          <strong>{sample.labels.quota_metric || "Chỉ số Google"}</strong> · {sample.value ?? "Không có dữ liệu"}
          {Object.entries(sample.labels).filter(([key]) => key !== "quota_metric")
            .map(([key, value]) => ` · ${key}: ${value}`)}
          {sample.location && ` · ${sample.location}`}
          {sample.time && ` · ${date(sample.time)}`}
        </li>)}
      </ul>
    </details>
  </>;
}

function UsageCard<T>({ name, load, children }: {
  name: string; load: () => Promise<T>; children: (data: T) => ReactNode;
}) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setData(null);
    setError("");
    load().then((value) => { if (active) setData(value); }, (e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được hạn mức.");
    });
    return () => { active = false; };
  }, [load, refresh]);
  const loading = !error && data === null;
  return (
    <section className="surface space-y-2 p-5 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold">{name}</h3>
        <button className="btn-secondary" disabled={loading} aria-label={`Làm mới ${name}`}
          onClick={() => setRefresh((n) => n + 1)}>Làm mới</button>
      </div>
      {loading && <p>Đang tải hạn mức…</p>}
      {error && <p role="alert" className="text-red-700">{error}</p>}
      {data !== null && children(data)}
    </section>
  );
}

export function ApiUsage() {
  return (
    <section>
      <h2 className="mb-3 font-semibold">Hạn mức API</h2>
      <div className="grid gap-4 md:grid-cols-2">
        <UsageCard name="DeepL" load={api.deepLUsage}>{(data) => <DeepLStats data={data} />}</UsageCard>
        <UsageCard name="VieNeu Cloud" load={api.vieNeuBalance}>{(data) => <VieNeuStats data={data} />}</UsageCard>
        <div className="space-y-2">
          <UsageCard name="Google Gemini" load={api.geminiQuota}>{(data) => <GeminiStats data={data} />}</UsageCard>
          <p className="px-1 text-xs">
            <a className="text-indigo-700 underline" href="https://aistudio.google.com/usage" target="_blank"
              rel="noreferrer">Mở số liệu chính thức trong Google AI Studio</a>
          </p>
        </div>
      </div>
    </section>
  );
}

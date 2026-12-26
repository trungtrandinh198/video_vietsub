export type Mask = { enabled: boolean; y: number; height: number };
export type Source = "audio" | "ocr";
export type RecognitionSource = Source | "compare";
export type SubtitlePlacement = "normal" | "tracked";
export type TranslationMode = "separate" | "joint";
export type ManualTranslationMode = TranslationMode | "full";
export type DubBackground = "separate" | "duck" | "none";
export type SubtitleBox = { x: number; y: number; width: number; height: number };
export type SubtitlePosition = { start_ms: number; end_ms: number; box: SubtitleBox };
export type ExportLayers = { subtitles: boolean; logo: boolean };
export type Options = {
  render_mode?: "subtitle" | "dub";
  render_layers?: ExportLayers;
  dub_layers?: ExportLayers;
  mp4_layers?: ExportLayers;
  watermark?: string;
  mask: Mask; font_size: number; subtitle_bottom_pct?: number; subtitle_source?: Source | "compare";
  subtitle_placement?: SubtitlePlacement | null; translation_mode?: TranslationMode | null; dub_voice?: string;
  dub_background?: DubBackground; dub_background_volume?: number;
  dub_srt_voice?: string | null;
  models?: Partial<Record<ModelStage, string>>;
  recognition_pending?: { source: RecognitionSource; generation: string; previous_status: JobStatus };
};
export type JobStatus =
  | "queued" | "extracting" | "transcribing" | "source_review" | "translating" | "review"
  | "render_queued" | "rendering" | "done" | "failed";

export type Job = {
  id: string;
  filename: string;
  status: JobStatus;
  progress: number;
  failed_step: string | null;
  error: string | null;
  options: Options;
  outputs?: ("mp4" | "dub")[];
  dub_voices?: Record<string, string>;
  dub_cloud?: boolean;
  dub_error?: string | null;
  default_dub_voice?: string | null;
  created_at: string;
  updated_at: string;
};

export type Segment = {
  idx: number;
  start_ms: number;
  end_ms: number;
  zh: string;
  vi: string;
  edited: boolean;
  dub_speed?: number | null;
  excluded?: boolean;
};

export type DubLine = {
  delay_ms?: number;
  idx: number; vi: string; speed: number; slot_ms: number; natural_ms: number; voice_ms: number;
  voice?: string;
};
export type DubReport = {
  voice: string | null; lines: DubLine[];
  background?: DubBackground | null; background_volume?: number | null;
  background_used?: DubBackground | null; background_note?: string | null;
};

export type VideoDetails = {
  job: Job;
  media: { size_bytes: number; duration_ms: number; width: number; height: number; has_audio: boolean } | null;
  media_error: string | null;
  transcript_sources: Source[];
  segment_count: number;
  has_translation: boolean;
  events: { id: number; kind: string; message: string; detail: string | null; created_at: string }[];
};

export type GlossaryItem = { id: number; zh: string; vi: string };
export type DialectRule = { source: string; target: string };
export type DialectPack = { id: number; name: string; rules: DialectRule[] };
export type DialectPackInput = Omit<DialectPack, "id">;
export type ModelStage = "asr" | "translate" | "tts";
export type LocalModel = {
  id: string; stage: ModelStage; label: string; note: string; tag: string | null;
  size_bytes: number | null; installed: boolean; active: boolean; check: string | null;
  runtime_error: string | null; removable: boolean;
};
export type DeepLUsage = {
  character_count: number; character_limit: number;
  api_key_character_count: number | null; api_key_character_limit: number | null;
};
export type GeminiQuota = {
  project: string;
  limits: { metric: string; name: string; unit: string; dimensions: Record<string, string>; value: string | null }[];
  usage: { labels: Record<string, string>; location: string; value: string | null; time: string | null }[];
};
export type VieNeuBalance = {
  remaining: number; spendableTokens: number; totalRemainingTokens: number; activeGrants: number; shared: boolean;
  plan: {
    totalTokens: number; remainingTokens: number; dailyRemaining: number | null; weeklyRemaining: number | null;
    dailyResetAt: string | null; weeklyResetAt: string | null; expiresAt: string | null;
  } | null;
};
export type ModelSettings = {
  fast_export?: boolean;
  entries: LocalModel[]; platform: string; architecture: string; ocr_available: boolean;
  progress: { id: string; message: string; done: number | null; total: number | null } | null;
  operations?: { id: string; message: string; done: number | null; total: number | null }[];
};
export type AuthUser = { username: string };
export type DouyinStatus = {
  status: "idle" | "starting" | "waiting" | "downloading" | "completed" | "failed";
  message: string;
  items?: { link: string; status: DouyinStatus["status"] | "queued"; message: string }[];
  capacity?: { cpu_percent: number; available_gb: number; limit: number };
};
export type DouyinVideo = { id: string; filename: string; size_bytes: number; created_at: string };

export const DEFAULT_OPTIONS: Options = { mask: { enabled: false, y: 0.83, height: 0.15 }, font_size: 20 };
export const DEFAULT_SUBTITLE_BOTTOM_PCT = 4;

export class ApiError extends Error {
  constructor(public code: string, message: string, public status: number) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, credentials: "same-origin" });
  } catch {
    throw new ApiError("NETWORK", "Không kết nối được máy chủ.", 0);
  }
  if (!res.ok) {
    let code = "HTTP_ERROR";
    let message = `Lỗi ${res.status}`;
    try {
      const body = await res.json();
      code = body.error?.code ?? code;
      message = body.error?.message ?? message;
    } catch { /* không phải JSON */ }
    throw new ApiError(code, message, res.status);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  getCurrentUser: () => request<AuthUser>("/auth/me"),
  login: (username: string, password: string) =>
    request<AuthUser>("/auth/login", json("POST", { username, password })),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  douyinStatus: () => request<DouyinStatus>("/douyin/status"),
  douyinVideos: () => request<DouyinVideo[]>("/douyin/downloads"),
  startDouyinDownload: (url: string) => request<DouyinStatus>("/douyin/downloads", json("POST", { url })),
  douyinVideoUrl: (id: string) => `/api/douyin/downloads/${encodeURIComponent(id)}`,
  deleteDouyinVideo: (id: string) =>
    request<void>(`/douyin/downloads/${encodeURIComponent(id)}`, { method: "DELETE" }),
  importDouyinVideo: (id: string) =>
    request<Job>(`/douyin/downloads/${encodeURIComponent(id)}/import`, { method: "POST" }),
  getModelSettings: () => request<ModelSettings>("/model-settings"),
  deepLUsage: () => request<DeepLUsage>("/model-settings/usage/deepl", { cache: "no-store" }),
  geminiQuota: () => request<GeminiQuota>("/model-settings/usage/gemini", { cache: "no-store" }),
  vieNeuBalance: () => request<VieNeuBalance>("/model-settings/usage/vieneu", { cache: "no-store" }),
  setFastExport: (fast: boolean) => request<{ message: string }>("/model-settings/export", json("PUT", { fast })),
  installModel: (value: string) => request<{ message: string }>("/model-settings/install", json("POST", { value })),
  testModel: (value: string) => request<{ message: string }>("/model-settings/test", json("POST", { value })),
  setDefaultModels: (models: string[]) =>
    request<{ message: string }>("/model-settings/defaults", json("PUT", { models })),
  removeModel: (id: string) => request<{ message: string }>(`/model-settings/${id}`, { method: "DELETE" }),
  listJobs: () => request<Job[]>("/jobs"),
  getJob: (id: string) => request<Job>(`/jobs/${id}`),
  renameJob: (id: string, title: string) => request<Job>(`/jobs/${id}/title`, json("PATCH", { title })),
  getVideoDetails: (id: string) => request<VideoDetails>(`/jobs/${id}/details`),
  getTranscript: (id: string, source: Source) => request<Segment[]>(`/jobs/${id}/transcripts/${source}`),
  deleteJob: (id: string) => request<void>(`/jobs/${id}`, { method: "DELETE" }),
  retryJob: (id: string) => request<Job>(`/jobs/${id}/retry`, { method: "POST" }),
  recognizeAgain: (id: string, source: RecognitionSource) =>
    request<Job>(`/jobs/${id}/recognize`, json("POST", { source })),
  cancelRecognition: (id: string) => request<Job>(`/jobs/${id}/recognize/cancel`, { method: "POST" }),
  renderJob: (id: string, layers: ExportLayers) =>
    request<Job>(`/jobs/${id}/render?subtitles=${layers.subtitles}&logo=${layers.logo}`, { method: "POST" }),
  dubJob: (id: string, voice: string, background: DubBackground, backgroundVolume: number, mode: "local" | "srt" | "lines",
    layers: ExportLayers) =>
    request<Job>(`/jobs/${id}/render?${new URLSearchParams({
      mode: "dub", voice, background, background_volume: String(backgroundVolume),
      cloud: String(mode !== "local"), srt: String(mode === "srt"),
      subtitles: String(layers.subtitles), logo: String(layers.logo),
    })}`, { method: "POST" }),
  patchOptions: (id: string, o: Options) => request<Job>(`/jobs/${id}/options`, json("PATCH", o)),
  getSources: (id: string) => request<Record<Source, Segment[]>>(`/jobs/${id}/sources`),
  getTracking: (id: string) => request<SubtitlePosition[]>(`/jobs/${id}/tracking`),
  chooseSource: (id: string, source: Source) =>
    request<Job>(`/jobs/${id}/sources`, json("POST", { source })),
  getDubReport: (id: string) => request<DubReport>(`/jobs/${id}/dub-report`),
  getSegments: (id: string) => request<Segment[]>(`/jobs/${id}/segments`),
  translateSegment: (id: string, idx: number, signal?: AbortSignal) =>
    request<{ vi: string }>(`/jobs/${id}/segments/${idx}/translate`, { method: "POST", signal }),
  translateAll: (id: string, signal: AbortSignal, mode: ManualTranslationMode, instructions: string) =>
    request<{ translations: Partial<Record<number, string>>; errors: Record<number, string> }>(
      `/jobs/${id}/segments/translate-all?translation_mode=${mode}`, { ...json("POST", { instructions }), signal }),
  putSegments: (id: string, s: Segment[]) => request<Segment[]>(`/jobs/${id}/segments`, json("PUT", s)),
  listGlossary: () => request<GlossaryItem[]>("/glossary"),
  addGlossary: (zh: string, vi: string) => request<GlossaryItem>("/glossary", json("POST", { zh, vi })),
  deleteGlossary: (id: number) => request<void>(`/glossary/${id}`, { method: "DELETE" }),
  listDialectPacks: () => request<DialectPack[]>("/dialect-packs"),
  createDialectPack: (pack: DialectPackInput) => request<DialectPack>("/dialect-packs", json("POST", pack)),
  updateDialectPack: (id: number, pack: DialectPackInput) =>
    request<DialectPack>(`/dialect-packs/${id}`, json("PUT", pack)),
  deleteDialectPack: (id: number) => request<void>(`/dialect-packs/${id}`, { method: "DELETE" }),
  videoUrl: (id: string) => `/api/jobs/${id}/video`,
  downloadUrl: (id: string, type: "mp4" | "srt" | "dub") => `/api/jobs/${id}/download?type=${type}`,
};

/** Tải lên bằng XHR để có % tiến trình. */
export function createJob(file: File, options: Options, onProgress: (pct: number) => void): Promise<Job> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    form.append("options", JSON.stringify(options));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/jobs");
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onerror = () => reject(new ApiError("NETWORK", "Không kết nối được máy chủ.", 0));
    xhr.onload = () => {
      let body: any = null;
      try { body = JSON.parse(xhr.responseText); } catch { /* bỏ qua */ }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as Job);
      else reject(new ApiError(body?.error?.code ?? "HTTP_ERROR", body?.error?.message ?? `Lỗi ${xhr.status}`, xhr.status));
    };
    xhr.send(form);
  });
}

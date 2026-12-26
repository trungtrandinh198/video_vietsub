import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { Link, useParams } from "react-router-dom";
import {
  api, DEFAULT_SUBTITLE_BOTTOM_PCT, type DubBackground, type DubLine, type DubReport, type Job, type Segment, type SubtitlePlacement, type SubtitlePosition,
  type ManualTranslationMode, type RecognitionSource,
} from "../api/client";
import { GlossaryPanel } from "../components/GlossaryPanel";
import { DialectMapping } from "../components/DialectMapping";
import { Progress } from "../components/Progress";
import { Icon } from "../components/Icon";
import { SourceReview } from "../components/SourceReview";
import { SrtExchange } from "../components/SrtExchange";
import { SubtitleTable } from "../components/SubtitleTable";
import { VideoPlayer } from "../components/VideoPlayer";
import { VideoTitle } from "../components/VideoTitle";
import { VoiceSelect, voiceOptions } from "../components/VoiceSelect";
import { activeIndex, DEFAULT_DUB_BACKGROUND_VOLUME, downloadLabel, DUB_BACKGROUND_LABEL, fmtTime, isRunning, parseSubtitleTime } from "../lib";

const canEdit = (job: Job) => job.status === "review" || job.status === "done"
  || (job.status === "failed" && job.failed_step === "rendering");
const voiceCacheKey = (job: Job) => `video-sub:voice:${job.dub_cloud ? "cloud" : "local"}`;

function downloadVideo(id: string, kind: "mp4" | "dub") {
  const link = document.createElement("a");
  link.href = api.downloadUrl(id, kind);
  link.download = "";
  link.click();
}

export function Editor() {
  const { id = "" } = useParams();
  const [job, setJob] = useState<Job | null>(null);
  const [segs, setSegs] = useState<Segment[]>([]);
  const [segmentsDirty, setSegmentsDirty] = useState(false);
  const [timeDrafts, setTimeDrafts] = useState<Record<number, { start?: string; end?: string }>>({});
  const [positionDraft, setPositionDraft] = useState<number | null>(null);
  const [logoDraft, setLogoDraft] = useState<string | null>(null);
  const [placementDraft, setPlacementDraft] = useState<SubtitlePlacement | null>(null);
  const [voiceDraft, setVoiceDraft] = useState<string | null>(null);
  const [wholeVideo, setWholeVideo] = useState(true);
  const [dubLines, setDubLines] = useState<Record<number, DubLine>>({});
  const [dubUsed, setDubUsed] = useState<Omit<DubReport, "lines"> | null>(null);
  const [backgroundDraft, setBackgroundDraft] = useState<DubBackground | null>(null);
  const [volumeDraft, setVolumeDraft] = useState<number | null>(null);
  const [previewDub, setPreviewDub] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [includeDub, setIncludeDub] = useState(true);
  const [includeSubs, setIncludeSubs] = useState(true);
  const [includeLogo, setIncludeLogo] = useState(true);
  const pendingRender = useRef<{ id: string; kind: "mp4" | "dub"; preview: boolean } | null>(null);
  const [positions, setPositions] = useState<SubtitlePosition[]>([]);
  const [timeMs, setTimeMs] = useState(0);
  const [saving, setSaving] = useState(false);
  const [translatingIdx, setTranslatingIdx] = useState<number | "all" | null>(null);
  const [translationMode, setTranslationMode] = useState<ManualTranslationMode>("separate");
  const [translationInstructions, setTranslationInstructions] = useState("");
  const [recognitionSource, setRecognitionSource] = useState<RecognitionSource>("audio");
  const [recognizing, setRecognizing] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const video = useRef<HTMLVideoElement>(null);
  const translationDialog = useRef<HTMLDialogElement>(null);
  const loadedFor = useRef<string>("");
  const translation = useRef<AbortController | null>(null);
  const savedPosition = job?.options.subtitle_bottom_pct ?? DEFAULT_SUBTITLE_BOTTOM_PCT;
  const fromOcr = job?.options.subtitle_source === "ocr";
  const editable = !!job && canEdit(job);
  const voice = voiceDraft ?? job?.options.dub_voice ?? job?.default_dub_voice ?? "";
  const voiceChoices = useMemo(() => voiceOptions(job?.dub_voices), [job?.dub_voices]);
  const missingVoice = !Object.hasOwn(job?.dub_voices ?? {}, voice);
  const useSrt = !!job?.dub_cloud && wholeVideo;
  const unsupportedVoice = useSrt && voice.startsWith("clone_");
  const background = backgroundDraft ?? job?.options.dub_background ?? "separate";
  const backgroundVolume = volumeDraft ?? job?.options.dub_background_volume ?? DEFAULT_DUB_BACKGROUND_VOLUME;
  const busy = saving || exporting || recognizing || translatingIdx !== null;
  const savedPlacement = job?.options.subtitle_placement ?? (fromOcr ? "tracked" : "normal");
  const placement = placementDraft ?? savedPlacement;
  const tracked = fromOcr && placement === "tracked";
  const placementDirty = placement !== savedPlacement;
  const subtitleBottomPct = positionDraft ?? savedPosition;
  const positionDirty = subtitleBottomPct !== savedPosition;
  const savedLogo = job?.options.watermark ?? "";
  const logo = (logoDraft ?? savedLogo).trim();
  const layers = { subtitles: includeSubs, logo: includeLogo && !!logo };
  const hasTranslation = segs.some((s) => !s.excluded && s.vi.trim());
  const firstTranslation = !segs.some((s) => s.vi.trim());
  const canExport = includeDub ? !missingVoice && !unsupportedVoice && hasTranslation : includeSubs ? hasTranslation : layers.logo;
  const logoDirty = logo !== savedLogo;
  const dirty = segmentsDirty || positionDirty || placementDirty || logoDirty;
  const active = editable ? activeIndex(segs, timeMs) : -1;

  const refresh = useCallback(async () => {
    try {
      const j = await api.getJob(id);
      setJob(j);
      if (canEdit(j) && loadedFor.current !== id) {
        loadedFor.current = id;
        setTranslationMode(j.options.translation_mode ?? "separate");
        setWholeVideo(j.options.models?.tts !== "vieneu-v4" || j.options.dub_srt_voice !== null);
        setIncludeDub(!j.options.render_layers || j.options.render_mode === "dub");
        setIncludeSubs(j.options.render_layers?.subtitles ?? true);
        setIncludeLogo(j.options.render_layers?.logo ?? true);
        if (!j.options.dub_voice) {
          try {
            const cached = localStorage.getItem(voiceCacheKey(j));
            if (cached && Object.hasOwn(j.dub_voices ?? {}, cached)) setVoiceDraft(cached);
          } catch (e) {
            if (!(e instanceof DOMException)) throw e;
            setError("Trình duyệt không cho phép đọc giọng đã nhớ.");
          }
        }
        setSegs(await api.getSegments(id));
      }
    } catch (e: any) { setError(e.message); }
  }, [id]);

  useEffect(() => {
    pendingRender.current = null;
    setPreviewDub(false);
    loadedFor.current = ""; setVoiceDraft(null); setLogoDraft(null); setTimeDrafts({}); refresh();
  }, [refresh]);
  useEffect(() => {
    setTranslatingIdx(null);
    return () => { translation.current?.abort(); translation.current = null; };
  }, [id]);
  useEffect(() => {
    if (!editable || !tracked || job?.id !== id) return;
    let active = true;
    api.getTracking(id).then((boxes) => { if (active) setPositions(boxes); }).catch((e: unknown) => {
      if (active) setError(e instanceof Error ? e.message : "Không tải được vị trí chữ để xem trước.");
    });
    return () => { active = false; };
  }, [editable, id, job?.id, tracked]);
  const running = job ? isRunning(job.status) : true;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(refresh, 1500);
    return () => clearInterval(t);
  }, [running, refresh]);

  useEffect(() => {
    const pending = pendingRender.current;
    if (!pending || pending.id !== id || job?.id !== id || running) return;
    if (job.status !== "done") return;
    pendingRender.current = null;
    if (!job.outputs?.includes(pending.kind)) {
      setError("Không tìm thấy bản MP4 vừa xuất. Hãy tải lại trang để kiểm tra.");
      return;
    }
    if (pending.preview) return;
    downloadVideo(id, pending.kind);
    setMsg("Đã xuất xong. Nếu trình duyệt chưa tải, bấm Tải MP4.");
  }, [id, job, running]);

  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  const hasDub = !!job?.outputs?.includes("dub");
  // Báo cáo vẫn còn khi MP4 lồng tiếng bị xóa do sửa câu/tốc độ, để nhắc áp dụng lại.
  useEffect(() => {
    if (!editable) return;
    let active = true;
    api.getDubReport(id).then((report) => {
      if (!active) return;
      setDubLines(Object.fromEntries(report.lines.map((line) =>
        [line.idx, { ...line, voice: line.voice ?? report.voice ?? undefined }])));
      const { lines: _lines, ...used } = report;
      setDubUsed(used.voice ? used : null);
    }).catch(() => { /* báo cáo chỉ để gợi ý, không chặn chỉnh sửa */ });
    return () => { active = false; };
  }, [editable, hasDub, id, job?.updated_at]);
  const dubChangedLines = segs.filter((s) => {
    const line = dubLines[s.idx];
    return line && (line.vi !== s.vi || (!useSrt && (s.dub_speed ?? 1) !== line.speed));
  }).length;
  const dubVoiceChangedLines = segs.filter((s) => {
    const line = dubLines[s.idx];
    return line && (line.voice ?? dubUsed?.voice) !== voice;
  }).length;
  // Báo cáo cũ (trước khi có tùy chọn âm nền) tương đương "Tắt âm thanh gốc".
  const usedBackground = dubUsed ? dubUsed.background ?? "none" : null;
  const dubReasons = dubUsed ? [
    dubChangedLines > 0 && `${dubChangedLines} dòng đã đổi câu hoặc tốc độ đọc`,
    dubVoiceChangedLines > 0 && `${dubVoiceChangedLines} dòng đã đổi giọng đọc`,
    voice !== dubUsed.voice && `đổi giọng sang ${voice}`,
    logoDirty && "đổi logo chữ",
    (background !== usedBackground
      || (background !== "none" && backgroundVolume !== (dubUsed.background_volume ?? backgroundVolume)))
      && "đổi âm thanh nền",
  ].filter((reason): reason is string => !!reason) : [];
  const dubStale = !!dubUsed && (!hasDub || dubReasons.length > 0);
  const dubAvailable = hasDub && !segmentsDirty && !logoDirty
    && !(job?.options.dub_layers?.subtitles && (positionDirty || placementDirty));
  const lastKind = job?.options.render_mode === "dub" ? "dub" : "mp4";
  const downloads = job?.outputs ?? [];
  const selectedKind = includeDub ? "dub" : "mp4";
  const savedLayers = includeDub ? job?.options.dub_layers : job?.options.mp4_layers;
  const delayedLines = Object.values(dubLines).filter(line => (line.delay_ms ?? 0) > 0).length;
  const canDownload = !!job && job.status !== "failed" && !dirty && downloads.includes(selectedKind)
    && savedLayers?.subtitles === layers.subtitles && savedLayers.logo === layers.logo
    && (!includeDub || (useSrt === !!job.options.dub_srt_voice
      && !!job.dub_cloud === (job.options.models?.tts === "vieneu-v4")
      && voice === job.options.dub_voice && background === job.options.dub_background
      && backgroundVolume === job.options.dub_background_volume));
  const hasExport = downloads.length > 0 || job?.options.mp4_layers || job?.options.dub_layers;
  const lastDownload = canDownload ? selectedKind : downloads.includes(lastKind) ? lastKind : downloads[0];
  const playingDub = previewDub && dubAvailable;

  async function listen() {
    setError("");
    flushSync(() => setPreviewDub(true));
    try {
      await video.current?.play();
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      setError("Không phát được bản lồng tiếng. Hãy thử lại hoặc tải MP4 để nghe.");
    }
  }
  const setDubSpeed = (idx: number, dub_speed: number | null) => {
    setSegs((s) => s.map((x) => (x.idx === idx ? { ...x, dub_speed } : x)));
    setSegmentsDirty(true); setMsg("");
  };
  const edit = (idx: number, vi: string) => {
    setSegs((s) => s.map((x) => (x.idx === idx ? { ...x, vi } : x)));
    setSegmentsDirty(true); setMsg("");
  };
  const editTime = (idx: number, field: "start" | "end", value: string) => {
    setTimeDrafts((drafts) => ({ ...drafts, [idx]: { ...drafts[idx], [field]: value } }));
    const time = parseSubtitleTime(value);
    if (time !== null) {
      setSegs((rows) => rows.map((row) => row.idx === idx
        ? { ...row, [field === "start" ? "start_ms" : "end_ms"]: time } : row));
    }
    setSegmentsDirty(true); setMsg("");
  };
  const exclude = (idx: number, excluded: boolean) => {
    setSegs((rows) => rows.map((row) => row.idx === idx ? { ...row, excluded } : row));
    setSegmentsDirty(true); setMsg("");
  };
  const invalidTimeDraft = Object.values(timeDrafts).some((draft) =>
    (draft.start !== undefined && parseSubtitleTime(draft.start) === null)
    || (draft.end !== undefined && parseSubtitleTime(draft.end) === null));

  function confirmTranslation() {
    if (busy || translation.current) return;
    if (translationMode === "full" && Object.keys(timeDrafts).length) {
      setError("Hãy lưu các mốc thời gian đã sửa trước khi dịch toàn bộ video.");
      return;
    }
    setError("");
    setTranslationInstructions("");
    translationDialog.current?.showModal();
  }

  async function translateLine(idx: number | "all", instructions = "") {
    if (busy || translation.current) return;
    const request = new AbortController();
    translation.current = request;
    setTranslatingIdx(idx);
    setError("");
    setMsg("");
    try {
      if (idx === "all") {
        const { translations, errors } = await api.translateAll(id, request.signal, translationMode, instructions);
        if (request.signal.aborted) return;
        const failed = Object.keys(errors).map(Number);
        const count = Object.keys(translations).length;
        if (failed.length) {
          setError(`Giữ nguyên ${failed.length} dòng lỗi: ${failed.map((i) => i + 1).join(", ")}. ${errors[failed[0]]}`);
        }
        const updated = segs.map((s) => ({ ...s, vi: translations[s.idx] ?? s.vi }));
        if (updated.some((s, i) => s.vi !== segs[i].vi)) {
          setSegs(updated);
          setSegmentsDirty(true);
          setMsg(`Đã dịch${firstTranslation ? "" : " lại"} ${count} dòng. Kiểm tra rồi bấm Lưu.`);
        } else if (count) {
          setMsg(`Đã dịch lại ${count} dòng, nội dung không thay đổi.`);
        }
        return;
      }
      const { vi } = await api.translateSegment(id, idx, request.signal);
      if (!request.signal.aborted) {
        edit(idx, vi);
        setMsg(`Đã dịch dòng ${idx + 1}. Kiểm tra rồi bấm Lưu.`);
      }
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : "Không dịch lại được phụ đề.");
    } finally {
      if (translation.current === request) {
        translation.current = null;
        setTranslatingIdx(null);
      }
    }
  }
  const select = (idx: number) => {
    const s = segs.find((segment) => segment.idx === idx);
    if (s) {
      setTimeMs(s.start_ms);
      if (video.current) video.current.currentTime = s.start_ms / 1000;
    }
  };

  async function save(forExport = false): Promise<boolean> {
    if (!job || saving) return false;
    for (const [idx, draft] of Object.entries(timeDrafts)) {
      if ((draft.start !== undefined && parseSubtitleTime(draft.start) === null)
          || (draft.end !== undefined && parseSubtitleTime(draft.end) === null)) {
        setError(`Dòng ${Number(idx) + 1}: nhập thời gian dạng mm:ss.mmm hoặc hh:mm:ss.mmm.`);
        return false;
      }
    }
    setSaving(true);
    setError("");
    try {
      if (segmentsDirty) {
        setSegs(await api.putSegments(id, segs));
        setSegmentsDirty(false);
        setTimeDrafts({});
      }
      if (positionDirty || placementDirty || logoDirty) {
        setJob(await api.patchOptions(id, {
          ...job.options, subtitle_bottom_pct: subtitleBottomPct,
          ...(logoDirty ? { watermark: logo } : {}),
          ...(fromOcr ? { subtitle_placement: placement } : {}),
        }));
        setPositionDraft(null);
        setLogoDraft(null);
        setPlacementDraft(null);
      } else if (segmentsDirty && !forExport) {
        setJob(await api.getJob(id));
      }
      setMsg("Đã lưu.");
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không lưu được phụ đề.");
      return false;
    } finally { setSaving(false); }
  }

  async function render(preview = false) {
    if (busy || !canExport) return;
    setExporting(true);
    setError("");
    try {
      if (dirty && !(await save(true))) return;
      const queued = await (includeDub
        ? api.dubJob(id, voice, background, backgroundVolume, useSrt ? "srt" : job?.dub_cloud ? "lines" : "local", layers)
        : api.renderJob(id, layers));
      pendingRender.current = { id, kind: includeDub ? "dub" : "mp4", preview };
      setJob(queued);
      setPreviewDub(false);
      if (includeDub) { setVoiceDraft(null); setBackgroundDraft(null); setVolumeDraft(null); }
      setMsg("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không gửi được yêu cầu xuất video.");
      await refresh();
    } finally { setExporting(false); }
  }

  async function recognizeAgain() {
    if (busy || dirty) return;
    if (!confirm("Nhận dạng lại video? Sau khi thành công, nội dung, bản dịch và mốc thời gian hiện tại sẽ bị thay thế. Các MP4 cũ sẽ không còn dùng được; thao tác này không tự dịch.")) return;
    setRecognizing(true);
    setError("");
    try {
      const queued = await api.recognizeAgain(id, recognitionSource);
      loadedFor.current = "";
      setPreviewDub(false);
      setDubLines({});
      setDubUsed(null);
      setJob(queued);
      setMsg("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không bắt đầu được nhận dạng lại.");
    } finally { setRecognizing(false); }
  }

  async function cancelRecognition() {
    setRecognizing(true);
    setError("");
    try {
      const restored = await api.cancelRecognition(id);
      loadedFor.current = "";
      setJob(restored);
      await refresh();
      setMsg("Đã hủy nhận dạng lại, giữ nguyên phụ đề cũ.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không hủy được nhận dạng lại.");
    } finally { setRecognizing(false); }
  }

  if (!job) return <p className="text-sm text-stone-500">{error || "Đang tải…"}</p>;
  const showSubs = includeSubs && !playingDub;
  const caption = showSubs && active >= 0 && !segs[active]?.excluded ? segs[active]?.vi ?? "" : "";
  const box = showSubs && editable && tracked ? positions[activeIndex(positions, timeMs)]?.box : undefined;

  return (
    <section className="-mt-2 space-y-4 sm:-mt-5">
      <div className="flex flex-wrap items-center gap-3">
        <Link to="/jobs" className="editor-icon border border-slate-200 bg-white" title="Quản lý video" aria-label="Quản lý video">
          <Icon name="arrow" className="rotate-180" />
        </Link>
        <div className="min-w-0 flex-1 [&_h1]:mt-0 [&_h1]:text-xl">
          <VideoTitle key={job.id} job={job} onSaved={setJob} />
        </div>
        {job.status === "done" ? <span data-testid="job-status" className="flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-medium text-emerald-800">
          <Icon name="check" className="size-3.5" />Hoàn tất
        </span> : <Progress status={job.status} progress={job.progress} />}
        <Link to={`/jobs/${id}/details`} className="editor-icon" title="Chi tiết và lịch sử" aria-label="Chi tiết và lịch sử">
          <Icon name="clock" />
        </Link>
      </div>
      {job.status === "failed" && (
        <div role="alert" className="flex items-center gap-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">
          <span className="flex-1">{job.error}</span>
          <button disabled={busy || dirty} className="rounded bg-red-700 px-3 py-1 text-white disabled:opacity-40"
            onClick={async () => {
              try {
                const queued = await api.retryJob(id);
                if (queued.status === "render_queued") {
                  pendingRender.current = { id, kind: queued.options.render_mode === "dub" ? "dub" : "mp4",
                    preview: pendingRender.current?.preview ?? false };
                }
                setJob(queued);
              }
              catch (e) { setError(e instanceof Error ? e.message : "Không thử lại được."); }
            }}>Thử lại</button>
          {job.options.recognition_pending && <button type="button" className="btn-secondary" disabled={busy}
            onClick={cancelRecognition}>Giữ bản cũ</button>}
        </div>
      )}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(310px,32%)_minmax(0,1fr)]">
        <div className="min-w-0 space-y-3 lg:self-stretch">
          <div className="overflow-hidden rounded-2xl bg-slate-950 p-2 shadow-sm lg:sticky lg:top-3 lg:z-20">
          <div className="flex items-center gap-2 px-2 pb-2 pt-1 text-xs font-medium text-slate-200">
            <Icon name="film" className="size-4 text-indigo-300" />Xem trước
            <span className="ml-auto font-mono tabular-nums text-slate-300">{fmtTime(timeMs)}</span>
          </div>
          <VideoPlayer videoRef={video} caption={caption} subtitleBottomPct={subtitleBottomPct}
            watermark={editable && !playingDub && layers.logo ? logo : ""}
            src={playingDub ? `${api.downloadUrl(id, "dub")}&v=${encodeURIComponent(job.updated_at)}` : api.videoUrl(id)}
            box={box} onTime={setTimeMs} />
          {dubAvailable && (
            <div className="flex justify-center pt-2">
              <button type="button" aria-pressed={playingDub} onClick={() => playingDub ? setPreviewDub(false) : listen()}
                aria-label={playingDub ? "Nghe âm thanh gốc" : "Nghe bản lồng tiếng"}
                className="inline-flex items-center gap-2 rounded-lg bg-white/10 px-3 py-1.5 text-xs text-white hover:bg-white/20 aria-pressed:bg-indigo-600">
                <Icon name="volume" className="size-4" />{playingDub ? "Nghe âm thanh gốc" : "Nghe thử lồng tiếng"}
              </button>
            </div>
          )}
          </div>
          {editable && <div className="surface space-y-3 p-3.5 text-sm">
            <label className="block">
              <span className="editor-label"><Icon name="text" />Logo chữ</span>
              <input className="field mt-2 block w-full" aria-label="Logo chữ" maxLength={80}
                value={logoDraft ?? savedLogo} disabled={busy} placeholder="Để trống để tắt logo"
                onChange={(e) => { setLogoDraft(e.currentTarget.value); setMsg(""); }} />
            </label>
          {fromOcr && (
            <label className="block">
              <span className="editor-label mb-2"><Icon name="captions" />Cách chèn phụ đề</span>
              <select value={placement} disabled={busy} onChange={(e) => {
                setPlacementDraft(e.currentTarget.value === "normal" ? "normal" : "tracked");
                setMsg("");
                setError("");
              }} className="field w-full">
                <option value="tracked">Theo vị trí chữ OCR, che chữ gốc</option>
                <option value="normal">Chèn bình thường, dùng vị trí cố định</option>
              </select>
            </label>
          )}
          {!tracked && (
            <label className="block text-xs font-medium">
              <span>Vị trí phụ đề</span>
              <span className="ml-2 text-stone-600">{subtitleBottomPct}% tính từ đáy</span>
              <input type="range" min={4} max={70} value={subtitleBottomPct} disabled={busy}
                aria-label="Vị trí phụ đề" aria-valuetext={`${subtitleBottomPct}% tính từ đáy khung hình`}
                onChange={(e) => {
                  setPositionDraft(e.currentTarget.valueAsNumber);
                  setMsg("");
                  if (active < 0 && segs.length) select(segs[0].idx);
                }} className="mt-2 block w-full" />
            </label>
          )}
          </div>}
          {editable && <DialectMapping segments={segs} disabled={busy} hasUnsavedChanges={dirty} onApply={(updated) => {
            setSegs(updated); setSegmentsDirty(true); setMsg("");
          }} />}
          <GlossaryPanel />
        </div>
        <div className="min-w-0 space-y-3">
          {job.status === "source_review" ? (
            <div className="space-y-2">
              <SourceReview key={id} id={id} onChoose={setJob}
                onSeek={(ms) => { if (video.current) video.current.currentTime = ms / 1000; }} />
              {job.options.recognition_pending && <button type="button" className="btn-secondary" disabled={busy}
                onClick={cancelRecognition}>Hủy và giữ bản cũ</button>}
            </div>
          ) : editable ? (
            <>
              <div className="surface flex flex-wrap items-center gap-2.5 p-3.5 text-sm">
                <fieldset disabled={busy} className="flex flex-wrap gap-1.5" aria-label="Xuất video MP4">
                  <label className="export-choice"><input type="checkbox" checked={includeSubs} aria-label="Thêm phụ đề"
                    onChange={(e) => { setIncludeSubs(e.target.checked); setPreviewDub(false); }} />
                    <Icon name="captions" className="hidden size-4 sm:block" />Phụ đề</label>
                  <label className="export-choice"><input type="checkbox" checked={includeDub} aria-label="Thêm lồng tiếng"
                    onChange={(e) => { setIncludeDub(e.target.checked); setPreviewDub(false); }} />
                    <Icon name="mic" className="hidden size-4 sm:block" />Lồng tiếng</label>
                  <label className="export-choice"><input type="checkbox" checked={layers.logo} disabled={!logo} aria-label="Thêm logo"
                    onChange={(e) => { setIncludeLogo(e.target.checked); setPreviewDub(false); }} />
                    <Icon name="text" className="hidden size-4 sm:block" />Logo</label>
                </fieldset>
                <button data-testid="render-button" disabled={busy || (!canDownload && !canExport)}
                  onClick={() => canDownload ? downloadVideo(id, selectedKind) : render()}
                  className="btn-primary ml-auto py-2"><Icon name="download" className="size-4" />
                  {canDownload ? "Tải MP4" : hasExport ? "Xuất lại & tải MP4" : "Xuất & tải MP4"}
                </button>
                {!logo && <p className="w-full text-xs text-slate-600">Nhập Logo chữ dưới video để bật logo.</p>}
                {!hasTranslation && (includeSubs || includeDub) ? <p className="w-full text-xs text-slate-600">
                  Cần ít nhất một dòng tiếng Việt được bật để xuất phụ đề hoặc tạo lồng tiếng.
                </p> : !includeDub && <p className="w-full text-xs text-slate-600">
                  {canExport ? "Giữ âm thanh gốc, không tạo giọng." : "Chọn ít nhất một mục để xuất MP4."}
                </p>}
                {includeDub && job.dub_cloud && <>
                  <label className="flex w-full flex-wrap items-center gap-2 text-xs font-medium">
                    Cách lồng tiếng
                    <select className="field py-1.5" disabled={busy} value={wholeVideo ? "srt" : "lines"}
                      onChange={e => { setWholeVideo(e.target.value === "srt"); setPreviewDub(false); }}>
                      <option value="srt">Toàn bộ video (SRT)</option>
                      <option value="lines">Từng câu</option>
                    </select>
                  </label>
                  <p className="w-full text-xs text-slate-600">
                    VieNeu Cloud v4 · Tính phí theo ký tự. {useSrt
                      ? "Gửi toàn bộ SRT một lần, tự căn tốc độ. Đổi lời, mốc thời gian hoặc giọng sẽ tạo lại cả bản nếu chưa có trong bộ nhớ đệm."
                      : "Chỉ gửi các câu chưa có trong bộ nhớ đệm. Hỗ trợ chỉnh tốc độ từng câu."}
                  </p>
                  {unsupportedVoice && <p role="alert" className="text-xs text-amber-700">
                    Giọng nhân bản chỉ hỗ trợ Từng câu. Hãy đổi chế độ hoặc chọn giọng thư viện.
                  </p>}
                  {useSrt && dubAvailable && delayedLines > 0 && <p className="text-xs text-amber-700">
                    {delayedLines} dòng bắt đầu trễ do lời đọc trước đó quá dài.
                  </p>}
                </>}
                {lastDownload && (
                  <div className="flex w-full flex-wrap items-center gap-2 text-xs">
                    <a data-testid={`download-${lastDownload}`} href={api.downloadUrl(id, lastDownload)}
                      className="inline-flex items-center gap-1.5 font-semibold text-emerald-700 hover:underline">
                      <Icon name="download" className="size-4" />{downloadLabel(lastDownload, job.options)}
                      {!canDownload && " (bản đã xuất)"}</a>
                    {canDownload && includeSubs && (
                      <button type="button" disabled={busy || !canExport} onClick={() => render()}
                        className="font-semibold text-indigo-700 underline disabled:opacity-50">
                        Xuất lại với nền phụ đề
                      </button>
                    )}
                    {downloads.length > 1 && <Link to={`/jobs/${id}/details`} className="text-xs text-indigo-700 underline">
                      Xem các bản khác
                    </Link>}
                  </div>
                )}
              {includeDub && <div className="flex w-full flex-wrap items-start gap-x-3 gap-y-2 border-t border-slate-100 pt-3 text-xs font-medium text-slate-600">
                {job.dub_error && <p role="alert" className="w-full text-red-700">{job.dub_error}</p>}
                {missingVoice && voiceChoices.length > 0 &&
                  <p className="w-full text-amber-700">Hãy chọn lại các giọng không còn hỗ trợ trước khi lồng tiếng.</p>}
                <VoiceSelect label="Giọng lồng tiếng" options={voiceChoices} value={voice} disabled={busy}
                  onChange={(name) => {
                    setVoiceDraft(name);
                    try { localStorage.setItem(voiceCacheKey(job), name); }
                    catch (e) {
                      if (!(e instanceof DOMException)) throw e;
                      setError("Đã chọn giọng nhưng trình duyệt không lưu được cho lần sau.");
                    }
                  }} />
                <label className="min-w-0 max-w-full flex-[1.2_1_13rem]">
                  <span className="mb-1 block">Âm thanh nền</span>
                  <select value={background} disabled={busy}
                    onChange={(ev) => setBackgroundDraft(ev.currentTarget.value as DubBackground)}
                    className="field w-full">
                    {(Object.keys(DUB_BACKGROUND_LABEL) as DubBackground[]).map((key) =>
                      <option key={key} value={key}>{DUB_BACKGROUND_LABEL[key]}</option>)}
                  </select>
                </label>
                {background !== "none" && (
                  <label className="min-w-32 flex-[0.65_1_8rem]">
                    <span className="mb-1 flex justify-between gap-1" title="Âm lượng nền khi có lời">Âm nền <strong className="text-indigo-600">{backgroundVolume}%</strong></span>
                    <input type="range" min={0} max={100} step={5} value={backgroundVolume} disabled={busy}
                      aria-label="Âm lượng nền khi có lời" onChange={(ev) => setVolumeDraft(ev.currentTarget.valueAsNumber)}
                      className="h-10 w-full" />
                  </label>
                )}
                <div className="flex w-full flex-wrap items-center gap-2">
                  <button type="button" className="btn-secondary border-indigo-200 py-1.5 text-indigo-700"
                    disabled={busy || !canExport || canDownload} onClick={() => render(true)}
                    title="Lưu bản nháp và tạo video lồng tiếng để nghe trước, không tự tải">
                    <Icon name="mic" className="size-4" />Tạo lồng tiếng
                  </button>
                  <button type="button" className="btn-secondary py-1.5" disabled={!dubAvailable || busy}
                    onClick={listen} title="Phát bản lồng tiếng đã tạo gần nhất">
                    <Icon name="volume" className="size-4" />Nghe thử
                  </button>
                  {canDownload && <span role="status" className="text-emerald-700">Đã tạo xong · Sẵn sàng tải MP4</span>}
                </div>
                <p className="w-full text-xs font-normal text-slate-500">
                  {!job.dub_cloud && "VieNeu local · "}
                  {background === "separate"
                    ? "Tách nền lần đầu mất khoảng 1 phút cho mỗi 2 phút video, bỏ cả giọng hát."
                    : background === "duck"
                      ? "Giữ toàn bộ âm thanh gốc, tự giảm nhỏ khi có lời Việt. Giọng gốc vẫn nghe lẫn bên dưới."
                      : "Bản lồng tiếng thay toàn bộ âm thanh gốc."}
                </p>
                {dubUsed?.background_note && !dubStale && (
                  <p className="w-full text-xs text-amber-700">{dubUsed.background_note}</p>
                )}
                {dubStale && (
                  <div role="status" className="flex w-full flex-wrap items-center gap-2 rounded border border-amber-400 bg-amber-50 p-2 text-amber-900">
                    <span className="flex-1">
                      Bản lồng tiếng chưa cập nhật{dubReasons.length ? `: ${dubReasons.join(", ")}` : ""}.
                    </span>
                  </div>
                )}
              </div>}
              </div>
              <details className="surface p-3 text-sm">
                <summary className="cursor-pointer font-semibold text-slate-700">Nhận dạng lại nội dung / tạo lại SRT</summary>
                <p className="mt-2 text-xs text-slate-600">Chạy lại ASR hoặc OCR trên video gốc, không tự dịch. Khi thành công, nội dung và bản dịch hiện tại sẽ được thay thế; các MP4 cũ cần xuất lại.</p>
                <div className="mt-3 flex flex-wrap items-end gap-2">
                  <label className="min-w-0 flex-1 text-xs text-slate-600">Nguồn nhận dạng
                    <select className="field mt-1 block w-full" value={recognitionSource} disabled={busy}
                      onChange={(e) => {
                        const value = e.currentTarget.value;
                        if (value === "audio" || value === "ocr" || value === "compare") setRecognitionSource(value);
                      }}>
                      <option value="audio">Lời thoại (ASR)</option>
                      <option value="ocr">Chữ trên video (OCR)</option>
                      <option value="compare">Cả hai, chọn sau</option>
                    </select>
                  </label>
                  <button type="button" className="btn-secondary" disabled={busy || dirty} onClick={recognizeAgain}>
                    <Icon name="refresh" className="size-4" />Nhận dạng lại
                  </button>
                </div>
                {dirty && <p className="mt-2 text-xs text-amber-700">Hãy lưu các thay đổi trước khi nhận dạng lại.</p>}
              </details>
              <div className="surface overflow-hidden">
                <div className="flex flex-wrap items-center gap-1.5 border-b border-slate-100 px-3 py-2.5">
                  <h2 className="mr-auto flex items-center gap-2 text-sm font-semibold text-slate-900">
                    <Icon name="captions" className="size-5 text-indigo-600" />Nội dung phụ đề
                    <span className="rounded-md bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{segs.length}</span>
                  </h2>
                  {hasTranslation && !segmentsDirty && <a href={api.downloadUrl(id, "srt")} className="editor-icon" title="Tải SRT" aria-label="Tải SRT">
                    <Icon name="download" /></a>}
                  <SrtExchange key={id} segments={segs} disabled={busy || invalidTimeDraft} onApply={(updated) => {
                    setSegs(updated); setSegmentsDirty(true); setError("");
                    setMsg("Đã áp dụng SRT tiếng Việt. Kiểm tra rồi bấm Lưu.");
                  }} />
                  <select aria-label={firstTranslation ? "Cách dịch" : "Cách dịch lại tất cả"} className="field px-2 py-1.5 text-xs"
                    value={translationMode} disabled={busy}
                    onChange={(e) => {
                      const value = e.currentTarget.value;
                      if (value === "joint" || value === "separate" || value === "full") setTranslationMode(value);
                    }}>
                    <option value="separate">Từng câu</option>
                    <option value="joint">Theo ngữ cảnh</option>
                    <option value="full">Toàn bộ video (Gemini)</option>
                  </select>
                  <button type="button" className={`${firstTranslation ? "btn-primary" : "btn-secondary"} px-2.5 py-1.5 text-xs`} disabled={busy || !segs.some((s) => s.zh.trim())}
                    onClick={confirmTranslation}>
                    <Icon name="translate" className="size-4" />
                    {translatingIdx === "all" ? "Đang dịch…" : firstTranslation ? "Dịch tất cả" : "Dịch lại tất cả"}
                  </button>
                  <button data-testid="save-button" disabled={!dirty || busy} onClick={() => save()} className="btn-primary px-3 py-1.5 text-xs">
                    <Icon name="save" className="size-4" />Lưu</button>
                </div>
                {firstTranslation && segs.length > 0 && <p className="bg-indigo-50 px-4 py-2 text-xs text-indigo-800">
                  Đã lấy nội dung tiếng Trung. Chọn cách dịch và bấm Dịch tất cả, dịch từng dòng hoặc dán bản tiếng Việt qua SRT.
                </p>}
                {translationMode === "full" && <p className="px-4 py-2 text-xs text-slate-600">
                  Gửi toàn bộ nội dung và mốc thời gian đã lưu cho Gemini mặc định; có thể lâu, tốn hạn mức hoặc vượt giới hạn model.
                  Không chia đoạn tự động; nếu lỗi, bản nháp được giữ nguyên.
                </p>}
                {dirty && <p className="px-4 py-1.5 text-xs text-amber-700">Có thay đổi chưa lưu</p>}
                {msg && <p className="px-4 py-1.5 text-xs text-emerald-700">{msg}</p>}
              <SubtitleTable segments={segs} activeIdx={segs[active]?.idx ?? -1} disabled={busy}
                translatingIdx={translatingIdx === "all" ? null : translatingIdx}
                onTranslate={translateLine} onChange={edit} onSelect={select}
                dubLines={dubLines} onDubSpeed={useSrt ? undefined : setDubSpeed} timeDrafts={timeDrafts}
                onTimeChange={editTime} onUseCurrentTime={(idx, field) => editTime(idx, field, fmtTime(timeMs))}
                onExclude={exclude} defaultVoice={voice} />
              </div>
            </>
          ) : (
            <p className="surface p-5 text-sm text-stone-600">
              {job.status === "failed" ? "Công việc bị lỗi, chưa có phụ đề." : "Đang xử lý video…"}
            </p>
          )}
        </div>
      </div>
      <dialog ref={translationDialog} data-testid="translation-dialog" aria-labelledby="translation-dialog-title"
        className="m-auto w-[min(94vw,32rem)] rounded-xl p-5 text-slate-800 shadow-xl backdrop:bg-slate-900/50">
        <h2 id="translation-dialog-title" className="text-lg font-semibold">Xác nhận dịch phụ đề</h2>
        <p className="mt-2 text-sm text-slate-600">
          {translationMode === "full" ? "Gửi toàn bộ câu gốc và mốc thời gian đã lưu trong một yêu cầu."
            : translationMode === "joint" ? "Dịch theo từng đoạn, kèm ngữ cảnh." : "Dịch từng câu, kèm vài câu trước."}
          {" "}Dùng bộ dịch mặc định trong Cài đặt. Bản dịch mới sẽ thay bản nháp; hãy kiểm tra trước khi lưu.
        </p>
        <label className="mt-4 block text-sm font-medium">
          Hướng dẫn thêm (không bắt buộc)
          <textarea className="field mt-1 block w-full" rows={3} maxLength={2000}
            placeholder="Ví dụ: Đây là tiếng Quảng Đông, dùng cách xưng hô tự nhiên."
            value={translationInstructions} onChange={(e) => setTranslationInstructions(e.currentTarget.value)} />
        </label>
        <p className="mt-2 text-xs text-slate-500">
          Hướng dẫn thêm chỉ hỗ trợ Gemini và chỉ dùng cho lượt này. Để trống nếu dùng DeepL hoặc model local.
          Khi dùng dịch vụ API, nội dung và hướng dẫn sẽ được gửi tới nhà cung cấp và tính vào hạn mức.
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" className="btn-secondary" onClick={() => translationDialog.current?.close()}>Hủy</button>
          <button type="button" className="btn-primary" disabled={busy} onClick={() => {
            const instructions = translationInstructions.trim();
            translationDialog.current?.close();
            void translateLine("all", instructions);
          }}>Bắt đầu dịch</button>
        </div>
      </dialog>
    </section>
  );
}

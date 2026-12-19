import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  api, DEFAULT_SUBTITLE_BOTTOM_PCT, type DubBackground, type DubCharacter, type DubLine, type DubReport, type Job, type Segment, type SpeakerTurn, type SubtitlePlacement, type SubtitlePosition,
} from "../api/client";
import { GlossaryPanel } from "../components/GlossaryPanel";
import { Progress } from "../components/Progress";
import { SourceReview } from "../components/SourceReview";
import { SubtitleTable } from "../components/SubtitleTable";
import { VideoPlayer } from "../components/VideoPlayer";
import { activeIndex, DEFAULT_DUB_BACKGROUND_VOLUME, DUB_BACKGROUND_LABEL, fmtTime, isRunning, matchSpeakers, parseSubtitleTime } from "../lib";

const canEdit = (job: Job) => job.status === "review" || job.status === "done"
  || (job.status === "failed" && job.failed_step === "rendering");

export function Editor() {
  const { id = "" } = useParams();
  const [job, setJob] = useState<Job | null>(null);
  const [segs, setSegs] = useState<Segment[]>([]);
  const [segmentsDirty, setSegmentsDirty] = useState(false);
  const [characters, setCharacters] = useState<DubCharacter[]>([]);
  const [charactersDirty, setCharactersDirty] = useState(false);
  const [selectedRows, setSelectedRows] = useState<number[]>([]);
  const [bulkCharacter, setBulkCharacter] = useState("");
  const [analysing, setAnalysing] = useState(false);
  const [speakerTurns, setSpeakerTurns] = useState<SpeakerTurn[] | null>(null);
  const [speakerChoices, setSpeakerChoices] = useState<Record<string, string>>({});
  const [timeDrafts, setTimeDrafts] = useState<Record<number, { start?: string; end?: string }>>({});
  const [positionDraft, setPositionDraft] = useState<number | null>(null);
  const [placementDraft, setPlacementDraft] = useState<SubtitlePlacement | null>(null);
  const [voiceDraft, setVoiceDraft] = useState<string | null>(null);
  const [dubLines, setDubLines] = useState<Record<number, DubLine>>({});
  const [dubUsed, setDubUsed] = useState<Omit<DubReport, "lines"> | null>(null);
  const [backgroundDraft, setBackgroundDraft] = useState<DubBackground | null>(null);
  const [volumeDraft, setVolumeDraft] = useState<number | null>(null);
  const [previewDub, setPreviewDub] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [positions, setPositions] = useState<SubtitlePosition[]>([]);
  const [timeMs, setTimeMs] = useState(0);
  const [saving, setSaving] = useState(false);
  const [translatingIdx, setTranslatingIdx] = useState<number | null>(null);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const video = useRef<HTMLVideoElement>(null);
  const loadedFor = useRef<string>("");
  const translation = useRef<AbortController | null>(null);
  const recognition = useRef<AbortController | null>(null);
  const savedPosition = job?.options.subtitle_bottom_pct ?? DEFAULT_SUBTITLE_BOTTOM_PCT;
  const fromOcr = job?.options.subtitle_source === "ocr";
  const editable = !!job && canEdit(job);
  const voice = voiceDraft ?? job?.options.dub_voice ?? job?.default_dub_voice ?? "";
  const background = backgroundDraft ?? job?.options.dub_background ?? "separate";
  const backgroundVolume = volumeDraft ?? job?.options.dub_background_volume ?? DEFAULT_DUB_BACKGROUND_VOLUME;
  const busy = saving || exporting || translatingIdx !== null || analysing;
  const savedPlacement = job?.options.subtitle_placement ?? (fromOcr ? "tracked" : "normal");
  const placement = placementDraft ?? savedPlacement;
  const tracked = fromOcr && placement === "tracked";
  const placementDirty = placement !== savedPlacement;
  const subtitleBottomPct = positionDraft ?? savedPosition;
  const positionDirty = subtitleBottomPct !== savedPosition;
  const dirty = segmentsDirty || charactersDirty || positionDirty || placementDirty;
  const active = editable ? activeIndex(segs, timeMs) : -1;

  const refresh = useCallback(async () => {
    try {
      const j = await api.getJob(id);
      setJob(j);
      if (canEdit(j) && loadedFor.current !== id) {
        loadedFor.current = id;
        setCharacters(j.options.dub_characters ?? []);
        setCharactersDirty(false);
        setSelectedRows([]);
        setBulkCharacter("");
        setSegs(await api.getSegments(id));
      }
    } catch (e: any) { setError(e.message); }
  }, [id]);

  useEffect(() => { loadedFor.current = ""; setVoiceDraft(null); setTimeDrafts({}); refresh(); }, [refresh]);
  useEffect(() => {
    setTranslatingIdx(null);
    return () => { translation.current?.abort(); translation.current = null; };
  }, [id]);
  useEffect(() => {
    setAnalysing(false); setSpeakerTurns(null); setSpeakerChoices({});
    return () => { recognition.current?.abort(); recognition.current = null; };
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
    return line && (line.vi !== s.vi || (s.dub_speed ?? 1) !== line.speed);
  }).length;
  const dubVoiceChangedLines = segs.filter((s) => {
    const line = dubLines[s.idx];
    const lineVoice = characters.find((c) => c.id === s.dub_character)?.voice ?? voice;
    return line && (line.voice ?? dubUsed?.voice) !== lineVoice;
  }).length;
  // Báo cáo cũ (trước khi có tùy chọn âm nền) tương đương "Tắt âm thanh gốc".
  const usedBackground = dubUsed ? dubUsed.background ?? "none" : null;
  const dubReasons = dubUsed ? [
    dubChangedLines > 0 && `${dubChangedLines} dòng đã đổi câu hoặc tốc độ đọc`,
    dubVoiceChangedLines > 0 && `${dubVoiceChangedLines} dòng đã đổi giọng đọc`,
    voice !== dubUsed.voice && `đổi giọng sang ${voice}`,
    (background !== usedBackground
      || (background !== "none" && backgroundVolume !== (dubUsed.background_volume ?? backgroundVolume)))
      && "đổi âm thanh nền",
  ].filter((reason): reason is string => !!reason) : [];
  const dubStale = !!dubUsed && (!hasDub || dubReasons.length > 0);
  const playingDub = previewDub && hasDub && !segmentsDirty && !charactersDirty;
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
  const assignCharacter = (indices: number[], dub_character: string | null) => {
    setSegs((rows) => rows.map((row) => indices.includes(row.idx) ? { ...row, dub_character } : row));
    setSegmentsDirty(true); setMsg("");
  };
  const changeCharacters = (next: DubCharacter[]) => {
    setCharacters(next); setCharactersDirty(true); setMsg("");
  };
  const addCharacter = () => {
    let number = 1;
    while (characters.some((character) => character.id === `character-${number}`)) number++;
    changeCharacters([...characters, { id: `character-${number}`, name: `Nhân vật ${number}`, voice }]);
  };
  const removeCharacter = (characterId: string) => {
    changeCharacters(characters.filter((character) => character.id !== characterId));
    if (segs.some((segment) => segment.dub_character === characterId)) {
      setSegs((rows) => rows.map((row) => row.dub_character === characterId ? { ...row, dub_character: null } : row));
      setSegmentsDirty(true);
    }
    if (bulkCharacter === characterId) setBulkCharacter("");
    setSpeakerChoices((choices) => Object.fromEntries(
      Object.entries(choices).map(([speaker, value]) => [speaker, value === characterId ? "" : value]),
    ));
  };

  const speakerMatches = useMemo(() => speakerTurns ? matchSpeakers(segs, speakerTurns) : new Map<number, string>(),
    [segs, speakerTurns]);
  const speakers = [...new Set(speakerMatches.values())];
  const unmatched = segs.filter((segment) => !segment.excluded && !segment.dub_character
    && !speakerMatches.has(segment.idx));

  async function recognizeSpeakers() {
    if (busy || recognition.current) return;
    if (Object.values(timeDrafts).some((draft) =>
      (draft.start !== undefined && parseSubtitleTime(draft.start) === null)
      || (draft.end !== undefined && parseSubtitleTime(draft.end) === null))) {
      setError("Hãy sửa các mốc thời gian không hợp lệ trước khi nhận diện người nói.");
      return;
    }
    const request = new AbortController();
    recognition.current = request;
    setAnalysing(true); setSpeakerTurns(null); setSpeakerChoices({}); setError(""); setMsg("");
    try {
      const turns = await api.suggestSpeakers(id, request.signal);
      if (!request.signal.aborted) setSpeakerTurns(turns);
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : "Không nhận diện được người nói.");
    } finally {
      if (recognition.current === request) {
        recognition.current = null;
        setAnalysing(false);
      }
    }
  }

  function applySpeakers() {
    if (!job || !speakers.length) return;
    const newCount = speakers.filter((speaker) => !speakerChoices[speaker]).length;
    if (characters.length + newCount > 50) {
      setError("Tối đa 50 nhân vật. Hãy gán một số người nói vào nhân vật đã có.");
      return;
    }
    const availableVoices = Object.keys(job.dub_voices ?? {});
    if (!availableVoices.length) {
      setError("Chưa có danh sách giọng lồng tiếng.");
      return;
    }
    const next = [...characters];
    const ids = new Set(next.map((character) => character.id));
    const mapping = new Map<string, string>();
    speakers.forEach((speaker, index) => {
      const choice = speakerChoices[speaker];
      if (choice && ids.has(choice)) {
        mapping.set(speaker, choice);
      } else {
        let number = 1;
        while (ids.has(`speaker-${number}`)) number++;
        const characterId = `speaker-${number}`;
        ids.add(characterId);
        next.push({ id: characterId, name: `Người nói ${index + 1}`, voice: availableVoices[index % availableVoices.length] });
        mapping.set(speaker, characterId);
      }
    });
    setSegs((rows) => rows.map((row) => {
      const speaker = speakerMatches.get(row.idx);
      return speaker && mapping.has(speaker) ? { ...row, dub_character: mapping.get(speaker) } : row;
    }));
    setCharacters(next);
    setCharactersDirty(true); setSegmentsDirty(true);
    setSpeakerTurns(null); setSpeakerChoices({}); setError("");
    setMsg("Đã áp dụng gợi ý. Kiểm tra giọng và bấm Lưu.");
  }

  async function translateLine(idx: number) {
    if (busy || translation.current) return;
    const request = new AbortController();
    translation.current = request;
    setTranslatingIdx(idx);
    setError("");
    setMsg("");
    try {
      const { vi } = await api.translateSegment(id, idx, request.signal);
      if (!request.signal.aborted) {
        edit(idx, vi);
        setMsg(`Đã dịch lại dòng ${idx + 1}. Kiểm tra rồi bấm Lưu.`);
      }
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : "Không dịch lại được dòng này.");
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
    if (characters.some((character) => !character.name.trim() || !character.voice)) {
      setError("Hãy nhập tên và chọn giọng cho từng nhân vật.");
      return false;
    }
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
      if (segmentsDirty || charactersDirty) {
        setSegs(await (charactersDirty
          ? api.putCharacterSegments(id, segs, characters)
          : api.putSegments(id, segs)));
        setSegmentsDirty(false);
        setCharactersDirty(false);
        setTimeDrafts({});
      }
      if (positionDirty || placementDirty) {
        setJob(await api.patchOptions(id, {
          ...job.options, subtitle_bottom_pct: subtitleBottomPct,
          ...(fromOcr ? { subtitle_placement: placement } : {}),
        }));
        setPositionDraft(null);
        setPlacementDraft(null);
      } else if ((segmentsDirty || charactersDirty) && !forExport) {
        setJob(await api.getJob(id));
      }
      setMsg("Đã lưu.");
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không lưu được phụ đề.");
      return false;
    } finally { setSaving(false); }
  }

  async function render(mode: "subtitle" | "dub") {
    setExporting(true);
    setError("");
    try {
      if (dirty && !(await save(true))) return;
      setJob(await (mode === "dub" ? api.dubJob(id, voice, background, backgroundVolume) : api.renderJob(id)));
      if (mode === "dub") { setVoiceDraft(null); setBackgroundDraft(null); setVolumeDraft(null); }
      setMsg("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Không gửi được yêu cầu xuất video.");
      await refresh();
    } finally { setExporting(false); }
  }

  if (!job) return <p className="text-sm text-stone-500">{error || "Đang tải…"}</p>;
  const caption = active >= 0 && !segs[active]?.excluded ? segs[active]?.vi ?? "" : "";
  const box = editable && tracked ? positions[activeIndex(positions, timeMs)]?.box : undefined;

  return (
    <section className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap gap-3 text-xs font-medium text-indigo-700">
            <Link to="/jobs" className="hover:underline">← Quản lý video</Link>
            <Link to={`/jobs/${id}/details`} className="hover:underline">Chi tiết và lịch sử</Link>
          </div>
          <p className="eyebrow mt-4">Không gian chỉnh sửa</p>
          <h1 className="page-title mt-1 break-words">{job.filename}</h1>
        </div>
        <div className="surface px-4 py-3"><Progress status={job.status} progress={job.progress} /></div>
      </div>
      {job.status === "failed" && (
        <div role="alert" className="flex items-center gap-3 rounded border border-red-300 bg-red-50 p-3 text-sm text-red-800">
          <span className="flex-1">{job.error}</span>
          <button disabled={busy || dirty} className="rounded bg-red-700 px-3 py-1 text-white disabled:opacity-40"
            onClick={async () => {
              try { setJob(await api.retryJob(id)); }
              catch (e) { setError(e instanceof Error ? e.message : "Không thử lại được."); }
            }}>Thử lại</button>
        </div>
      )}
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}

      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <div className="min-w-0 space-y-3 lg:self-stretch">
          <div className="surface overflow-hidden p-2 lg:sticky lg:top-4 lg:z-20">
          <VideoPlayer videoRef={video} caption={caption} subtitleBottomPct={subtitleBottomPct}
            src={playingDub ? `${api.downloadUrl(id, "dub")}&v=${encodeURIComponent(job.updated_at)}` : api.videoUrl(id)}
            box={box} onTime={setTimeMs} />
          </div>
          {hasDub && !segmentsDirty && !charactersDirty && (
            <div className="flex items-center gap-2 text-sm">
              <button type="button" aria-pressed={playingDub} onClick={() => setPreviewDub(!playingDub)}
                className={`rounded border px-3 py-1 ${playingDub ? "border-emerald-700 bg-emerald-50 text-emerald-800" : "border-stone-400"}`}>
                {playingDub ? "Đang nghe bản lồng tiếng · bấm để nghe âm thanh gốc" : "Nghe bản lồng tiếng"}
              </button>
            </div>
          )}
          {editable && fromOcr && (
            <label className="surface block p-4 text-sm">
              <span className="mb-1 block">Cách chèn phụ đề</span>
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
          {editable && !tracked && (
            <label className="surface block p-4 text-sm">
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
          <GlossaryPanel />
        </div>
        <div className="min-w-0 space-y-3">
          {job.status === "source_review" ? (
            <SourceReview key={id} id={id} initialMode={job.options.translation_mode ?? "separate"} onChoose={setJob}
              onSeek={(ms) => { if (video.current) video.current.currentTime = ms / 1000; }} />
          ) : editable ? (
            <>
              <div className="surface flex flex-wrap items-center gap-2 p-4">
                <button data-testid="save-button" disabled={!dirty || busy} onClick={() => save()} className="btn-secondary">Lưu</button>
                <button data-testid="render-button" disabled={busy} onClick={() => render("subtitle")} className="btn-primary">Chèn phụ đề</button>
                {!segmentsDirty && <a href={api.downloadUrl(id, "srt")} className="btn-secondary">Tải SRT</a>}
                {job.outputs?.includes("mp4") && !dirty && (
                  <a data-testid="download-mp4" href={api.downloadUrl(id, "mp4")} className="btn-secondary">Tải MP4 phụ đề</a>
                )}
                {dirty && <span className="text-xs text-amber-700">Có thay đổi chưa lưu</span>}
                {msg && <span className="text-xs text-emerald-700">{msg}</span>}
              </div>
              <div className="surface flex flex-wrap items-end gap-3 p-4 text-sm">
                <h2 className="w-full font-semibold text-slate-900">Lồng tiếng</h2>
                <label className="min-w-0 max-w-full">
                  <span className="mb-1 block">Giọng lồng tiếng</span>
                  <select value={voice} disabled={busy || !voice} onChange={(e) => setVoiceDraft(e.currentTarget.value)}
                    className="field max-w-full">
                    {Object.entries(job.dub_voices ?? {}).map(([name, description]) =>
                      <option key={name} value={name}>{name} — {description}</option>)}
                  </select>
                </label>
                <button disabled={busy || !voice || !segs.some((s) => !s.excluded && s.vi.trim())} onClick={() => render("dub")}
                  className="btn-primary">Tạo MP4 lồng tiếng</button>
                {job.outputs?.includes("dub") && !segmentsDirty && !charactersDirty && (
                  <a href={api.downloadUrl(id, "dub")} className="btn-secondary">Tải MP4 lồng tiếng</a>
                )}
                <label className="min-w-0 max-w-full">
                  <span className="mb-1 block">Âm thanh nền</span>
                  <select value={background} disabled={busy}
                    onChange={(ev) => setBackgroundDraft(ev.currentTarget.value as DubBackground)}
                    className="field max-w-full">
                    {(Object.keys(DUB_BACKGROUND_LABEL) as DubBackground[]).map((key) =>
                      <option key={key} value={key}>{DUB_BACKGROUND_LABEL[key]}</option>)}
                  </select>
                </label>
                {background !== "none" && (
                  <label className="min-w-48">
                    <span className="mb-1 block">Âm lượng nền khi có lời: {backgroundVolume}%</span>
                    <input type="range" min={0} max={100} step={5} value={backgroundVolume} disabled={busy}
                      aria-label="Âm lượng nền khi có lời" onChange={(ev) => setVolumeDraft(ev.currentTarget.valueAsNumber)}
                      className="block w-full" />
                  </label>
                )}
                <p className="w-full text-xs text-stone-600">
                  {background === "separate"
                    ? "Tách nhạc nền và tiếng động khỏi giọng gốc rồi đặt giọng Việt lên (lần đầu mất thêm khoảng 1 phút cho mỗi 2 phút video). Nhạc có lời hát cũng bị bỏ phần hát."
                    : background === "duck"
                      ? "Giữ toàn bộ âm thanh gốc, tự giảm nhỏ khi có lời Việt. Giọng gốc vẫn nghe lẫn bên dưới."
                      : "Bản lồng tiếng thay toàn bộ âm thanh gốc."}
                  {" "}Không chèn thêm phụ đề; nút Chèn phụ đề giữ âm thanh gốc.
                </p>
                {dubUsed?.background_note && !dubStale && (
                  <p className="w-full text-xs text-amber-700">{dubUsed.background_note}</p>
                )}
                {dubStale && (
                  <div role="status" className="flex w-full flex-wrap items-center gap-2 rounded border border-amber-400 bg-amber-50 p-2 text-amber-900">
                    <span className="flex-1">
                      Bản lồng tiếng chưa cập nhật{dubReasons.length ? `: ${dubReasons.join(", ")}` : ""}.
                    </span>
                    <button data-testid="apply-dub" disabled={busy || !voice} onClick={() => render("dub")}
                      className="rounded bg-amber-600 px-3 py-1 text-white disabled:opacity-40">Áp dụng lồng tiếng</button>
                  </div>
                )}
              </div>
              <div className="surface space-y-3 p-4 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div><h2 className="font-semibold text-slate-900">Nhân vật và giọng nói</h2>
                        <p className="mt-1 text-xs text-slate-500">Tạo nhân vật, chọn giọng và gán vào các dòng phụ đề. Dòng chưa gán dùng giọng mặc định.</p></div>
                      <button type="button" className="btn-secondary" disabled={busy || !voice || characters.length >= 50}
                        onClick={addCharacter}>Thêm nhân vật</button>
                    </div>
                    <div className="space-y-2 rounded-lg border border-indigo-100 bg-indigo-50/50 p-3">
                      <p className="text-xs leading-5 text-slate-600">Phân nhóm theo âm thanh gốc bằng pyannote local. Lần đầu cần <a className="font-medium text-indigo-700 underline" href="https://huggingface.co/pyannote/speaker-diarization-community-1" target="_blank" rel="noreferrer">chấp nhận điều kiện model</a> và đăng nhập Hugging Face theo hướng dẫn trong README; model và môi trường sẽ được tải. Không tự xác định giới tính.</p>
                      <button type="button" className="btn-secondary" disabled={busy || !segs.length}
                        onClick={recognizeSpeakers}>Tự nhận diện người nói</button>
                      {analysing && <p role="status" className="text-xs text-indigo-700">Đang nhận diện; lần đầu có thể tải model và mất nhiều thời gian. Hãy giữ trang mở.</p>}
                      {speakerTurns && <div className="space-y-2 border-t border-indigo-100 pt-2">
                        <p className="text-xs text-slate-600">Các dòng đã gán và đã loại được giữ nguyên. Những dòng không rõ cần chọn thủ công. Giọng tạo mới chỉ là gợi ý theo thứ tự.</p>
                        {speakers.map((speaker, index) => (
                          <label key={speaker} className="block text-xs">
                            Người nói {index + 1} · dòng {[...speakerMatches].filter(([, value]) => value === speaker).map(([idx]) => idx + 1).join(", ")}
                            <select className="field mt-1 w-full" value={speakerChoices[speaker] ?? ""} disabled={busy}
                              aria-label={`Gán người nói ${index + 1} vào nhân vật`}
                              onChange={(e) => setSpeakerChoices({ ...speakerChoices, [speaker]: e.currentTarget.value })}>
                              <option value="">Tạo nhân vật mới</option>
                              {characters.map((character) => <option key={character.id} value={character.id}>{character.name}</option>)}
                            </select>
                          </label>
                        ))}
                        <p className="text-xs text-slate-600">Chưa xác định: {unmatched.length} dòng chưa gán.
                          {unmatched.length > 0 && ` Dòng ${unmatched.map((row) => row.idx + 1).join(", ")}.`}
                        </p>
                        <div className="flex flex-wrap gap-2">
                          <button type="button" className="btn-primary" disabled={busy || !speakers.length || !voice}
                            onClick={applySpeakers}>Áp dụng gợi ý</button>
                          <button type="button" className="btn-secondary" disabled={busy}
                            onClick={() => setSpeakerTurns(null)}>Bỏ gợi ý</button>
                        </div>
                      </div>}
                    </div>
                    {characters.map((character, index) => (
                      <div key={character.id} className="flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-3">
                        <label className="min-w-32 flex-1">Tên nhân vật
                          <input className="field mt-1 w-full" maxLength={50} value={character.name} disabled={busy}
                            aria-label={`Tên nhân vật ${index + 1}`} onChange={(e) => changeCharacters(characters.map((c) =>
                              c.id === character.id ? { ...c, name: e.currentTarget.value } : c))} />
                        </label>
                        <label className="min-w-40 flex-1">Giọng đọc
                          <select className="field mt-1 w-full" value={character.voice} disabled={busy}
                            aria-label={`Giọng nhân vật ${index + 1}`} onChange={(e) => changeCharacters(characters.map((c) =>
                              c.id === character.id ? { ...c, voice: e.currentTarget.value } : c))}>
                            {Object.entries(job.dub_voices ?? {}).map(([name, description]) =>
                              <option key={name} value={name}>{name} — {description}</option>)}
                          </select>
                        </label>
                        <button type="button" className="btn-secondary" disabled={busy}
                          aria-label={`Xóa nhân vật ${character.name}`} onClick={() => removeCharacter(character.id)}>Xóa</button>
                      </div>
                    ))}
                    <div className="flex flex-wrap items-end gap-2 border-t border-slate-100 pt-3">
                      <label className="min-w-40 flex-1">Gán cho các dòng đã chọn ({selectedRows.length})
                        <select className="field mt-1 w-full" value={bulkCharacter} disabled={busy}
                          onChange={(e) => setBulkCharacter(e.currentTarget.value)}>
                          <option value="">Giọng mặc định</option>
                          {characters.map((character) => <option key={character.id} value={character.id}>{character.name}</option>)}
                        </select>
                      </label>
                      <button type="button" className="btn-secondary" disabled={busy || !selectedRows.length}
                        onClick={() => { assignCharacter(selectedRows, bulkCharacter || null); setSelectedRows([]); }}>Gán nhân vật</button>
                    </div>
              </div>
              <div className="px-1 pt-2">
                <h2 className="font-semibold text-slate-900">Nội dung phụ đề</h2>
                <p className="mt-1 text-xs leading-5 text-slate-500">Sửa mốc theo dạng mm:ss.mmm. Chọn “Loại dòng này” để bỏ khỏi phụ đề và lồng tiếng; dòng vẫn được lưu để bật lại.</p>
              </div>
              <SubtitleTable segments={segs} activeIdx={segs[active]?.idx ?? -1} disabled={busy}
                translatingIdx={translatingIdx} onTranslate={translateLine} onChange={edit} onSelect={select}
                dubLines={dubLines} onDubSpeed={setDubSpeed} timeDrafts={timeDrafts}
                onTimeChange={editTime} onUseCurrentTime={(idx, field) => editTime(idx, field, fmtTime(timeMs))}
                onExclude={exclude} characters={characters} defaultVoice={voice} selectedRows={selectedRows}
                onSelectRow={(idx, selected) => setSelectedRows((rows) =>
                  selected ? [...rows, idx] : rows.filter((row) => row !== idx))}
                onCharacterChange={(idx, character) => assignCharacter([idx], character)} />
            </>
          ) : (
            <p className="surface p-5 text-sm text-stone-600">
              {job.status === "failed" ? "Công việc bị lỗi, chưa có phụ đề." : "Đang xử lý, phụ đề sẽ hiện ở đây khi dịch xong."}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}

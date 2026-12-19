import { useEffect, type RefObject, type SyntheticEvent } from "react";
import type { SubtitleBox } from "../api/client";
import { wrapLines } from "../lib";

type Props = {
  videoRef: RefObject<HTMLVideoElement>;
  src: string; caption: string; subtitleBottomPct: number; box?: SubtitleBox; onTime: (ms: number) => void;
};

export function VideoPlayer({ videoRef, src, caption, subtitleBottomPct, box, onTime }: Props) {
  useEffect(() => {
    const video = videoRef.current;
    if (!video?.requestVideoFrameCallback) return;
    let frameId = video.requestVideoFrameCallback(function syncFrame(_, frame) {
      if (!video.paused && !video.seeking) onTime(frame.mediaTime * 1000);
      frameId = video.requestVideoFrameCallback(syncFrame);
    });
    return () => video.cancelVideoFrameCallback(frameId);
  }, [onTime, src, videoRef]);

  const syncTime = (e: SyntheticEvent<HTMLVideoElement>) => onTime(e.currentTarget.currentTime * 1000);
  const lines = wrapLines(caption);
  const placement = box ? {
    left: `${Math.min(0.75, Math.max(0.25, box.x + box.width / 2)) * 100}%`,
    top: `${Math.min(0.9, box.y + box.height / 2) * 100}%`,
  } : { bottom: `${subtitleBottomPct}%` };
  return (
    <div className="relative overflow-hidden rounded-xl bg-black">
      <video ref={videoRef} src={src} controls playsInline className="block w-full"
        onLoadedMetadata={syncTime} onSeeked={syncTime} onPause={syncTime}
        onTimeUpdate={(e) => {
          if (e.currentTarget.paused || !e.currentTarget.requestVideoFrameCallback) syncTime(e);
        }} />
      {box && (
        <div aria-hidden="true" className="pointer-events-none absolute bg-black"
          style={{
            left: `${Math.max(0, box.x - 0.015) * 100}%`,
            top: `${Math.max(0, box.y - 0.015) * 100}%`,
            right: `${Math.max(0, 1 - box.x - box.width - 0.015) * 100}%`,
            bottom: `${Math.max(0, 1 - box.y - box.height - 0.015) * 100}%`,
          }} />
      )}
      {lines.length > 0 && (
        <div data-testid="caption-overlay" style={placement}
          className={`pointer-events-none absolute px-4 text-center ${
            box ? "w-max max-w-[85%] -translate-x-1/2 -translate-y-1/2" : "inset-x-0"
          }`}>
          {lines.map((l, i) => (
            <div key={i} className="mx-auto w-fit bg-black/60 px-2 text-base leading-snug text-white">{l}</div>
          ))}
        </div>
      )}
    </div>
  );
}

"""Entrypoint for the optional, isolated speaker-diarization environment."""
import json
import os
import sys
import wave
from pathlib import Path

os.environ["PYANNOTE_METRICS_ENABLED"] = "0"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

import numpy as np
import torch
from pyannote.audio import Pipeline


def main() -> int:
    audio_path, result_path = map(Path, sys.argv[1:3])
    print("DIARIZATION_STAGE:model", file=sys.stderr, flush=True)
    pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-community-1")
    if pipeline is None:
        raise RuntimeError("Pipeline unavailable")

    print("DIARIZATION_STAGE:analysis", file=sys.stderr, flush=True)
    with wave.open(str(audio_path), "rb") as source:
        if source.getnchannels() != 1 or source.getsampwidth() != 2 or source.getframerate() != 16000:
            raise ValueError("Expected 16 kHz mono PCM")
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32)
    waveform = torch.from_numpy(samples / 32768.0).unsqueeze(0)
    with torch.inference_mode():
        result = pipeline({"waveform": waveform, "sample_rate": 16000})
    turns = [
        {"speaker": str(label), "start_ms": round(turn.start * 1000), "end_ms": round(turn.end * 1000)}
        for turn, _, label in result.speaker_diarization.itertracks(yield_label=True)
        if turn.end > turn.start
    ]
    result_path.write_text(json.dumps(turns, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

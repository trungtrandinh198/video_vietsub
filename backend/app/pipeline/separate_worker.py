"""Entrypoint for the optional, isolated Demucs environment: keep music and effects, drop the voices."""
import sys
import wave

import numpy as np
import torch
from demucs.apply import apply_model
from demucs.pretrained import get_model


def main() -> int:
    src, dst = sys.argv[1], sys.argv[2]
    model = get_model("htdemucs")
    model.eval()
    with wave.open(src, "rb") as w:
        if w.getframerate() != model.samplerate or w.getnchannels() != 2 or w.getsampwidth() != 2:
            print("SEPARATE_BAD_INPUT", flush=True)
            return 2
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    mix = torch.from_numpy(pcm.reshape(-1, 2).T.astype(np.float32) / 32768)
    ref = mix.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    device = "cpu"  # MPS lacks conv1d with >65536 output channels used by htdemucs.
    print(f"SEPARATE_DEVICE {device}", flush=True)
    with torch.no_grad():
        sources = apply_model(model, ((mix - mean) / std)[None], device=device, split=True, overlap=0.25,
                              progress=False)[0]
    keep = [i for i, name in enumerate(model.sources) if name != "vocals"]
    background = sources[keep].sum(0) * std + mean
    out = (background.clamp(-1, 1).T.numpy() * 32767).astype("<i2")
    with wave.open(dst, "wb") as w:
        w.setparams((2, 2, model.samplerate, 0, "NONE", "not compressed"))
        w.writeframes(out.tobytes())
    print("SEPARATE_DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Entrypoint for the optional, isolated VieNeu environment."""
import json
import sys
from pathlib import Path

from vieneu import Vieneu


def main() -> int:
    manifest = Path(sys.argv[1])
    voice = sys.argv[2]
    lines = json.loads(manifest.read_text(encoding="utf-8"))
    tts = Vieneu(backend="onnx")
    for i, text in enumerate(lines):
        sound = tts.infer(text, voice=voice)
        if not len(sound):
            print(f"TTS_EMPTY {i + 1}", flush=True)
            return 1
        tts.save(sound, str(manifest.parent / f"line-{i}.wav"))
        print(f"TTS_PROGRESS {i + 1}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

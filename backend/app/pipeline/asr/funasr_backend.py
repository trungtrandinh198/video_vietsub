"""ASR thật bằng FunASR, chạy trong tiến trình con để giải phóng VRAM khi xong."""
import json
import subprocess
import sys
from pathlib import Path

from ...errors import AppError
from ..types import Segment

_WORKER = r"""
import json, sys
from funasr import AutoModel
wav, out, device = sys.argv[1], sys.argv[2], sys.argv[3]
model = AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc",
                  spk_model="cam++", device=device)
res = model.generate(input=wav)
segs = []
for s in res[0].get("sentence_info", []):
    text = s.get("sentence") or s.get("text") or ""
    segs.append({"start": s["start"], "end": s["end"], "text": text})
if not segs and res[0].get("text"):
    segs.append({"start": 0, "end": 0, "text": res[0]["text"]})
json.dump(segs, open(out, "w", encoding="utf-8"), ensure_ascii=False)
"""


class FunASRBackend:
    def __init__(self, device: str = "cpu"):
        self.device = device

    def transcribe(self, wav: Path) -> list[Segment]:
        out = wav.with_name("asr_raw.json")
        r = subprocess.run(
            [sys.executable, "-c", _WORKER, str(wav), str(out), self.device],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        if r.returncode != 0 or not out.exists():
            raise AppError("ASR_FAILED", f"Nhận dạng lỗi: {r.stderr[-400:]}", 500)
        raw = json.loads(out.read_text(encoding="utf-8"))
        return [Segment(i, int(s["start"]), int(s["end"]), s["text"]) for i, s in enumerate(raw)]

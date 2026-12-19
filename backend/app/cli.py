"""python -m app.cli run input.mp4 --out out/ [--no-render]"""
import argparse
import shutil
import sys
from pathlib import Path

from .config import get_settings
from .errors import AppError
from .pipeline import steps
from .pipeline.factory import make_asr, make_translator

DEFAULT_OPTIONS = {"mask": {"enabled": False, "y": 0.83, "height": 0.15}, "font_size": 20}


def run(src: Path, out: Path, render: bool = True) -> int:
    settings = get_settings()
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out / f"input{src.suffix.lower()}")
    try:
        steps.do_extract(out)
        steps.do_asr(out, make_asr(settings))
        segs = steps.do_translate(out, make_translator(settings), {})
        if render:
            steps.do_render(out, segs, DEFAULT_OPTIONS, settings)
        else:
            from .pipeline import audio, subtitle

            info = audio.probe(steps.find_input(out))
            (out / "vi.srt").write_text(subtitle.to_srt(segs, settings.max_line_chars), encoding="utf-8")
            (out / "vi.ass").write_text(
                subtitle.to_ass(segs, info["width"], info["height"], settings.font_name, 20,
                                settings.max_line_chars), encoding="utf-8")
    except AppError as e:
        print(f"LỖI [{e.code}]: {e.message}", file=sys.stderr)
        return 1
    print(f"Xong: {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("input", type=Path)
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--no-render", action="store_true")
    a = p.parse_args(argv)
    if not a.input.exists():
        print(f"Không thấy file {a.input}", file=sys.stderr)
        return 1
    return run(a.input, a.out, render=not a.no_render)


if __name__ == "__main__":
    raise SystemExit(main())

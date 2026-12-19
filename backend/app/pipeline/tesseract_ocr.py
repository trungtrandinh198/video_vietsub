import csv
import io
import json
import subprocess
import sys
from collections.abc import Iterator
from typing import BinaryIO


def read_frames(stream: BinaryIO) -> Iterator[tuple[int, int, bytes]]:
    while header := stream.readline(101):
        size = stream.readline(101).split()
        maximum = stream.readline(101)
        if header != b"P6\n" or len(size) != 2 or maximum != b"255\n":
            raise ValueError("Khung hình PPM không hợp lệ.")
        width, height = (int(value) for value in size)
        if width <= 0 or height < 2:
            raise ValueError("Kích thước khung hình không hợp lệ.")
        pixels = stream.read(width * height * 3)
        if len(pixels) != width * height * 3:
            raise ValueError("Khung hình PPM bị thiếu dữ liệu.")
        yield width, height, pixels


def parse_tsv(data: bytes, width: int, height: int) -> list[dict[str, str | float]]:
    top = height // 2
    lines: dict[tuple[str, ...], list[tuple[str, int, int, int, int]]] = {}
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"page_num", "block_num", "par_num", "line_num", "text", "conf", "left", "top", "width", "height"}
    if not rows.fieldnames or not required.issubset(rows.fieldnames):
        raise ValueError("Tesseract trả về dữ liệu TSV không hợp lệ.")
    for row in rows:
        text = row["text"].strip()
        if not text or float(row["conf"]) < 40:
            continue
        key = tuple(row[name] for name in ("page_num", "block_num", "par_num", "line_num"))
        left, y, w, h = (int(row[name]) for name in ("left", "top", "width", "height"))
        lines.setdefault(key, []).append((text, left, y, w, h))

    boxes = []
    for words in lines.values():
        left = min(word[1] for word in words)
        y = min(word[2] for word in words)
        right = max(word[1] + word[3] for word in words)
        bottom = max(word[2] + word[4] for word in words)
        boxes.append({
            "text": "".join(word[0] for word in words),
            "x": left / width, "y": (top + y) / height,
            "width": (right - left) / width, "height": (bottom - y) / height,
        })
    return boxes


def main(executable: str, languages: str, source: BinaryIO, output: BinaryIO) -> None:
    for width, height, pixels in read_frames(source):
        top = height // 2
        ppm = f"P6\n{width} {height - top}\n255\n".encode("ascii") + pixels[width * top * 3:]
        result = subprocess.run(
            [executable, "stdin", "stdout", "-l", languages, "--psm", "6", "-c", "tessedit_create_tsv=1"],
            input=ppm, capture_output=True, timeout=120, check=False,
        )
        if result.returncode:
            detail = result.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Tesseract OCR thất bại: {detail}")
        output.write(json.dumps(parse_tsv(result.stdout, width, height), ensure_ascii=True).encode("ascii") + b"\n")
        output.flush()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.stdin.buffer, sys.stdout.buffer)

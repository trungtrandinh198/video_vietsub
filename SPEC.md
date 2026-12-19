# SPEC: Web dịch phụ đề video Trung → Việt (chạy local)

## 0. Quy tắc cho agent

1. Làm theo thứ tự M0 → M6 ở mục 12. Không sang mốc mới khi test của mốc hiện tại chưa qua.
2. Mỗi mốc: viết code, viết test, chạy test, commit một lần.
3. Test mặc định **không cần GPU, không tải model, không cần mạng**. Dùng backend `fake`.
4. Không tự đổi API, schema, trạng thái trong file này. Nếu buộc phải đổi, sửa SPEC và ghi lý do vào `DECISIONS.md`.
5. API của FunASR, Hy-MT2, llama.cpp thay đổi nhanh. Trước M5, đọc tài liệu chính thức, chạy thử, rồi ghim phiên bản đã chạy được.
6. Không báo "xong" nếu chưa chạy lệnh kiểm tra. Cái gì chưa chạy được thì ghi rõ.
7. Gọi tiến trình ngoài bằng danh sách tham số (`subprocess.run([...])`), không dùng `shell=True`.

## 1. Phạm vi

Một người dùng, chạy trên máy cá nhân (Windows hoặc Linux), chỉ nghe ở `127.0.0.1`.

Luồng: tải video → tách âm thanh → nhận dạng tiếng Trung → dịch → người dùng duyệt/sửa → chèn phụ đề → tải MP4 và SRT.

Ngoài phạm vi: đăng nhập, nhiều người dùng, lồng tiếng, tải video từ link, Docker.

## 2. Môi trường

- Python 3.11, Node.js bản LTS, FFmpeg và ffprobe có trong PATH (FFmpeg phải có filter `ass`).
- Backend: FastAPI, Uvicorn, Pydantic v2, pydantic-settings, SQLAlchemy 2, PyMySQL, python-multipart, httpx, pytest, ruff.
- Frontend: React, Vite, TypeScript (strict), Tailwind CSS, Vitest, Testing Library, Playwright.
- Model (chỉ từ M5): torch, torchaudio, funasr; llama.cpp (`llama-server`).
- `requirements.txt` không chứa torch/funasr. Để riêng trong `requirements-asr.txt`.

## 3. Cấu trúc thư mục

```text
video-sub/
├── SPEC.md  README.md  DECISIONS.md  .env.example  .gitignore
├── backend/
│   ├── requirements.txt  requirements-asr.txt  pyproject.toml
│   ├── app/
│   │   ├── main.py  config.py  db.py  models.py  schemas.py  worker.py  cli.py
│   │   ├── api/        jobs.py  segments.py  glossary.py  health.py
│   │   └── pipeline/
│   │       ├── types.py  audio.py  segment.py  subtitle.py  render.py
│   │       ├── asr/        base.py  fake.py  funasr_backend.py
│   │       └── translate/  base.py  fake.py  llama_backend.py
│   └── tests/          conftest.py  unit/  integration/  model/
├── frontend/
│   ├── src/            api/client.ts  pages/{Upload,Jobs,Editor}.tsx
│   │                   components/{VideoPlayer,SubtitleTable,Progress,GlossaryPanel}.tsx
│   └── e2e/flow.spec.ts
└── data/               {job_id}/...   (không commit; database dùng MySQL)
```

File trong `data/{job_id}/`: `input.<ext>`, `audio.wav`, `asr.json`, `segments.json`, `vi.srt`, `vi.ass`, `output.mp4`, `log.txt`.

## 4. Cấu hình (`.env`)

| Biến | Mặc định | Ý nghĩa |
| --- | --- | --- |
| `DATA_DIR` | `./data` | Nơi lưu file và DB |
| `DATABASE_URL` | `mysql+pymysql://root@127.0.0.1:3306/video_sub` | URL kết nối MySQL |
| `ASR_BACKEND` | `fake` | `fake`, `funasr` hoặc `whisper` |
| `ASR_DEVICE` | `cpu` | `cpu` hoặc `cuda` |
| `WHISPER_MODEL_PATH` | `./data/models/ggml-small.bin` | Model đa ngôn ngữ cho `whisper-cli` |
| `TRANSLATE_BACKEND` | `fake` | `fake`, `translategemma` hoặc `llama` (adapter chat cũ) |
| `LLM_BASE_URL` | `http://127.0.0.1:8081/v1` | Địa chỉ llama-server |
| `MAX_UPLOAD_MB` | `2048` | Giới hạn file |
| `MAX_LINE_CHARS` | `42` | Ký tự tối đa mỗi dòng phụ đề |
| `FONT_NAME` | `Arial` | Font phải hiển thị được tiếng Việt |

## 5. Dữ liệu

```python
@dataclass
class Segment:
    idx: int          # từ 0, liên tục
    start_ms: int
    end_ms: int       # > start_ms
    zh: str
    vi: str = ""
```

Bảng MySQL:

- `jobs`: `id` (uuid4 hex), `filename`, `status`, `progress` (0–100), `failed_step`, `error`, `options` (JSON), `created_at`, `updated_at`.
- `segments`: `id`, `job_id`, `idx`, `start_ms`, `end_ms`, `zh`, `vi`, `edited` (bool). Unique (`job_id`, `idx`).
- `glossary`: `id`, `zh` (unique), `vi`.

`options`: `{"mask": {"enabled": false, "y": 0.83, "height": 0.15}, "font_size": 20, "subtitle_bottom_pct": 4}`. `y`, `height` là tỉ lệ theo chiều cao khung hình; `y + height <= 1`. `subtitle_bottom_pct` là khoảng cách từ đáy khung hình theo phần trăm, từ 4 đến 70.

`subtitle_source` mặc định là `audio`. Trên macOS, chọn `ocr` để chỉ đọc chữ hoặc `compare` để giữ bản lời thoại và bản OCR riêng; khi duyệt nguồn, người dùng chọn `audio` hoặc `ocr`. Với bản OCR, `subtitle_placement` có thể là `tracked` (mặc định khi không đặt) hoặc `normal` (vị trí cố định).

## 6. Máy trạng thái

```text
queued → extracting → transcribing → translating → review
transcribing → source_review → queued   (so sánh và chọn nguồn trước khi dịch)
review → render_queued → rendering → done
done → render_queued          (sửa phụ đề rồi chèn lại)
done → review                 (lưu vị trí phụ đề mới; cần chèn lại để tải MP4)
bất kỳ bước chạy nào → failed (lưu failed_step, error)
failed → queued | render_queued  (retry, chạy tiếp từ bước lỗi)
```

- Một worker, mỗi lúc một job, cũ nhất làm trước.
- Bước nào đã có file kết quả hợp lệ thì bỏ qua khi retry.
- Ghi file kết quả ra file tạm rồi `os.replace`, để không có file dở dang.
- Worker khởi động lại: job đang ở trạng thái chạy được đưa về hàng đợi.

## 7. Pipeline

### 7.1 `audio.py`

- `probe(path) -> {duration_ms, width, height, has_audio}` bằng ffprobe.
- `extract_audio(src, dst)`: `ffmpeg -y -i SRC -vn -ac 1 -ar 16000 -c:a pcm_s16le DST`
- Video không có tiếng: lỗi `NO_AUDIO`.

### 7.2 ASR

`class ASRBackend(Protocol): def transcribe(self, wav: Path) -> list[Segment]`

- `FakeASR`: trả 3 câu cố định `大家好`, `欢迎收看`, `我们开始吧`, chia đều thời lượng file.
- `FunASRBackend`: `AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc", spk_model="cam++", device=...)`. Đọc `result[0]["sentence_info"]`; mỗi phần tử có `start`, `end` (ms) và câu chữ (kiểm tra tên trường `sentence`/`text` trên phiên bản đã cài).
- Chạy ASR thật trong **tiến trình con** ghi `asr.json`, để tiến trình thoát là VRAM được giải phóng.

### 7.3 `segment.py` (hàm thuần)

- `normalize(segments)`: bỏ câu rỗng, sắp theo `start_ms`, cắt chồng lấn, đánh lại `idx`.
- Câu dài hơn 30 chữ Hán: tách tại `。！？，；`; chia thời gian theo số ký tự.
- Câu ngắn hơn 800 ms: kéo dài `end_ms` nhưng không đè câu sau.
- `wrap_vi(text, max_chars)`: ngắt theo từ, ưu tiên 2 dòng cân nhau. **Không được cắt mất chữ**; câu quá dài thì cho dòng dài hơn giới hạn.

### 7.4 Dịch

`class Translator(Protocol): def translate(self, text: str, glossary: dict[str, str]) -> str`

- `FakeTranslator`: trả `"[VI] " + text`.
- `LlamaTranslator`: `POST {LLM_BASE_URL}/chat/completions`, không có system prompt, tham số `temperature=0.7, top_p=0.6, top_k=20, repeat_penalty=1.05`.
- `TranslateGemmaTranslator`: gọi `/api/generate` của Ollama với prompt dịch Trung → Việt theo mẫu TranslateGemma và glossary của câu. Đây là mặc định của `./start.sh --models`.
- Prompt cơ bản:

```text
将以下文本翻译为越南语，注意只需要输出翻译后的结果，不要额外解释：

{text}
```

- Khi câu chứa từ trong bảng thuật ngữ, thêm phía trước (chỉ các từ xuất hiện trong câu; kiểm tra lại mẫu trên model card):

```text
参考下面的翻译：
{zh} 翻译成 {vi}
```

- Dịch từng câu một để không lệch mốc thời gian. Dịch xong câu nào lưu câu đó; retry chỉ dịch câu còn trống.
- Lỗi mạng hoặc kết quả rỗng: thử lại 3 lần rồi `TRANSLATE_FAILED`.

### 7.5 `subtitle.py` (hàm thuần)

- `to_srt(segments)`: thời gian `HH:MM:SS,mmm`.
- `to_ass(segments, width, height, style)`: thời gian `H:MM:SS.cc`; `PlayResX/Y` bằng kích thước video; chữ trắng viền đen, căn giữa dưới. Xuống dòng bằng `\N`. Thay `{`, `}`, `\` trong nội dung để không bị hiểu là lệnh ASS.
- Cả hai dùng `vi`, mã hóa UTF-8.

### 7.6 `render.py`

Chạy FFmpeg với `cwd` là thư mục job (tránh lỗi đường dẫn Windows trong filter).

Không che chữ:

```bash
ffmpeg -y -i input.mp4 -vf "ass=vi.ass" -c:v libx264 -crf 20 -pix_fmt yuv420p -c:a aac output.mp4
```

Che chữ Trung (`Y`, `H` lấy từ `options.mask`):

```bash
ffmpeg -y -i input.mp4 -filter_complex "[0:v]split[a][b];[b]crop=iw:ih*H:0:ih*Y,gblur=sigma=12[c];[a][c]overlay=0:main_h*Y,ass=vi.ass[v]" -map "[v]" -map "0:a?" -c:v libx264 -crf 20 -pix_fmt yuv420p -c:a aac output.mp4
```

Lấy tiến trình từ `-progress pipe:1`.

### 7.7 Lồng tiếng Việt

Worker dùng bản tiếng Việt đã lưu và một giọng VieNeu-TTS v3 Turbo dựng sẵn cho cả video. TTS chạy ONNX/CPU trong môi trường `uv` riêng, lưu model trong `backend/data/models/vieneu`. Ghép câu theo mốc bắt đầu, không chồng tiếng; tăng tốc tối đa 1,5 lần và báo dòng không vừa. FFmpeg tạo `dubbed.mp4` thay âm thanh gốc, không chèn phụ đề và không ghi đè `output.mp4`.

## 8. API (tiền tố `/api`)

| Method, đường dẫn | Vào | Ra | Lỗi |
| --- | --- | --- | --- |
| `GET /health` | | `{ffmpeg, asr_backend, translate_backend, llm_reachable}` | |
| `POST /jobs` | multipart `file`, `options` (JSON, tùy chọn) | 201 `Job` | 400 đuôi file, 413 quá lớn |
| `GET /jobs` | | `Job[]` mới nhất trước | |
| `GET /jobs/{id}` | | `Job` | 404 |
| `GET /jobs/{id}/sources` | | `{audio: Segment[], ocr: Segment[]}` khi chờ chọn nguồn | 409 |
| `POST /jobs/{id}/sources` | `{"source":"audio"}` hoặc `{"source":"ocr"}` | 202 `Job` | 409, 422 |
| `GET /jobs/{id}/tracking` | | Mảng `{start_ms, end_ms, box}` để xem trước bản OCR | 404, 409 |
| `GET /jobs/{id}/details` | | Thông tin video gốc, số dòng, nguồn nhận dạng có sẵn, tệp xuất và nhật ký hoạt động mới nhất trước | 404 video không tồn tại |
| `GET /jobs/{id}/transcripts/{source}` | `audio` hoặc `ocr` | Nội dung nhận dạng của nguồn đã tạo, không phụ thuộc trạng thái chọn nguồn | 404 chưa có nguồn hoặc video |
| `DELETE /jobs/{id}` | | 204, xóa cả file | 409 đang chạy |
| `GET /jobs/{id}/segments` | | `Segment[]` | 404 |
| `POST /jobs/{id}/segments/{idx}/translate` | | `{vi}` từ câu gốc và bảng thuật ngữ; chưa lưu | 404 không thấy dòng, 409 model bận/sai trạng thái, 422 bản dịch chưa hoàn tất |
| `PUT /jobs/{id}/segments` | `Segment[]` đầy đủ | `Segment[]` | 409 sai trạng thái, 422 thời gian sai |
| `PATCH /jobs/{id}/options` | `options` | `Job` | 409, 422 |
| `POST /jobs/{id}/render` | Query `mode=subtitle` (mặc định) hoặc `mode=dub` với `voice` tùy chọn | 202 `Job` | 409 nếu chưa dịch xong hoặc đang xử lý; 422 nếu giọng không hợp lệ |
| `POST /jobs/{id}/retry` | | 202 `Job` | 409 nếu không phải `failed` |
| `GET /jobs/{id}/video` | hỗ trợ Range | video gốc | 404 |
| `GET /jobs/{id}/download?type=mp4\|dub\|srt` | | file | 404 chưa có |
| `GET/POST/DELETE /glossary` | `{zh, vi}` | danh sách | 409 trùng |

Đuôi cho phép: `.mp4 .mkv .mov .webm`. Tên file trên đĩa luôn là `input.<ext>`, không dùng tên người dùng gửi. Kiểm tra file bằng ffprobe. Lỗi trả `{"error": {"code": "...", "message": "..."}}`, `message` bằng tiếng Việt.

Chi tiết job trả `outputs` chứa các MP4 có sẵn (`mp4`, `dub`), `dub_voices` và `default_dub_voice`. Worker lưu chế độ xuất và giọng đã chọn để dùng lại khi thử lại hoặc khởi động lại. Lỗi ở bước xuất vẫn cho phép sửa phụ đề trước khi xuất lại.

Nhật ký lưu trong `job_events`, xóa cùng video. Ghi các bước và thao tác đã thực hiện từ khi tính năng được cài đặt; không hồi dựng lịch sử cho video cũ và không lưu phiên bản phụ đề.

## 9. CLI

```bash
python -m app.cli run input.mp4 --out out/        # chạy hết, tự duyệt
python -m app.cli run input.mp4 --out out/ --no-render
```

Mã thoát 0 khi thành công, khác 0 khi lỗi. Dùng chung code pipeline với worker.

## 10. Giao diện (tiếng Việt)

| Trang | Thành phần | Hành vi |
| --- | --- | --- |
| `/` Tải lên | Vùng kéo thả, cỡ chữ, ô che chữ Trung, nút "Bắt đầu" | Hiện % tải; chặn sai đuôi |
| `/jobs` | Tên, trạng thái, thanh tiến trình, Mở/Thử lại/Xóa | Hỏi lại mỗi 2 giây khi có job đang chạy |
| `/jobs/:id` | Video bên trái, bảng phụ đề bên phải, thuật ngữ, nút "Lưu", "Chèn phụ đề", "Tải MP4", "Tải SRT" | Xem dưới |

Trình sửa:

- Bảng gồm bắt đầu, kết thúc, tiếng Trung (chỉ đọc), tiếng Việt (sửa được).
- Bấm một dòng thì video nhảy đến mốc đó; dòng đang phát được tô sáng.
- Phụ đề xem trước là lớp chữ HTML đè lên video, cập nhật ngay khi gõ.
- Cảnh báo dòng quá `2 × MAX_LINE_CHARS` hoặc đọc nhanh hơn 20 ký tự/giây.
- Có thay đổi chưa lưu thì cảnh báo khi rời trang; "Chèn phụ đề" và "Tạo MP4 lồng tiếng" tự lưu trước. Giọng lồng tiếng chọn riêng, đồng nhất cho cả video.
- Gắn `data-testid`: `upload-input`, `start-button`, `job-status`, `segment-row`, `vi-input`, `save-button`, `render-button`, `download-mp4`.

## 11. Test

### Fixture (tạo trong `conftest.py`, không commit file video)

```bash
ffmpeg -y -f lavfi -i testsrc=size=320x240:rate=25 -f lavfi -i sine=frequency=440 -t 6 -c:v libx264 -pix_fmt yuv420p -c:a aac sample.mp4
ffmpeg -y -f lavfi -i testsrc=size=320x240:rate=25 -t 3 -c:v libx264 -pix_fmt yuv420p silent.mp4
```

Mỗi test dùng `DATA_DIR` riêng trong `tmp_path` và SQLite riêng; không cần MySQL.

### Danh sách bắt buộc

| ID | Kiểm tra | Kết quả mong đợi |
| --- | --- | --- |
| U1 | `to_srt` với 3 723 004 ms | `01:02:03,004` |
| U2 | `to_ass` với tiếng Việt có dấu, có `{}` | Giữ dấu, không sinh lệnh ASS |
| U3 | `wrap_vi` câu dài | Ghép các dòng lại bằng đúng câu gốc |
| U4 | `normalize` câu chồng lấn, rỗng, lộn thứ tự | Hết chồng lấn, `idx` liên tục |
| U5 | Tách câu Hán dài | Tổng thời gian không đổi |
| U6 | Glossary | Prompt chỉ chứa từ có trong câu |
| U7 | `LlamaTranslator` với HTTP giả lỗi 3 lần | `TRANSLATE_FAILED` |
| I1 | `extract_audio` | WAV mono 16000 Hz, dài 6 s ± 0.2 |
| I2 | `silent.mp4` | Job `failed`, `NO_AUDIO` |
| I3 | Render thường và có mask | MP4 đọc được, giữ 320×240, có audio |
| I4 | CLI với backend fake | Đủ `vi.srt`, `output.mp4`, mã thoát 0 |
| A1 | Upload → chạy worker → `review` | Có 3 segment |
| A2 | Sửa segment → render → tải về | `done`; SRT chứa câu đã sửa |
| A3 | Sai đuôi, quá lớn, id lạ, render sớm | 400, 413, 404, 409 |
| A4 | Cho bước dịch lỗi một lần → retry | `review`; ASR không chạy lại |
| A5 | Worker khởi động lại khi job đang chạy | Job chạy lại và hoàn tất |
| F1 | `SubtitleTable` | Sửa chữ, gọi lưu đúng dữ liệu |
| E1 | Playwright: upload → sửa → chèn → tải | Tải được file MP4 |

Test model thật đặt trong `tests/model/`, gắn `@pytest.mark.model`, mặc định bỏ qua.

## 12. Các mốc

| Mốc | Nội dung | Lệnh kiểm tra |
| --- | --- | --- |
| M0 | Khung dự án, config, `/health`, lint | `ruff check . && pytest` |
| M1 | `segment.py`, `subtitle.py` | `pytest tests/unit` (U1–U5) |
| M2 | audio, render, backend fake, CLI | `pytest` (I1, I3, I4) |
| M3 | DB, API, worker | `pytest` (U6, I2, A1–A5) |
| M4 | Frontend | `npm run test && npm run build && npx playwright test` |
| M5 | FunASR và llama thật | `pytest -m model` (U7 đã qua trước đó) |
| M6 | README cài đặt, xử lý lỗi, chạy thử video 30 phút | Checklist mục 14 |

Lệnh pytest chạy trong `backend/`, lệnh npm trong `frontend/`. U7 làm ở M3 cùng `llama_backend.py` (dùng HTTP giả).

## 13. Chạy model thật (M5)

```bash
# Chạy từ backend/
OLLAMA_MODELS="$PWD/data/models/ollama" OLLAMA_HOST=127.0.0.1:8081 ollama serve
# Trong terminal khác:
OLLAMA_HOST=127.0.0.1:8081 ollama pull translategemma:4b-it-q4_K_M
```

- Kiểm tra tên repo và tên bản nén trên Hugging Face trước khi tải. Không dùng bản 1.25bit/2bit ở lần đầu.
- GPU ít VRAM: đặt `ASR_DEVICE=cpu` nếu nạp cả hai model bị hết bộ nhớ.
- Test model cần một file `tests/model/sample_zh.wav` do người dùng cung cấp; thiếu file thì skip và ghi rõ lý do.
- Ghi vào README: phiên bản đã chạy được, VRAM dùng, thời gian xử lý đo được.

## 14. Định nghĩa hoàn thành

- [ ] Toàn bộ test mặc định qua trên máy sạch, không GPU.
- [ ] `ruff check` và `npm run build` không lỗi.
- [ ] README đủ để cài và chạy từ đầu trên Windows.
- [ ] Một video tiếng Trung thật cho ra MP4 có phụ đề Việt đúng mốc (người dùng xác nhận).
- [ ] Phụ đề tiếng Việt hiển thị đủ dấu.
- [ ] Video 30 phút chạy hết, không tràn VRAM.

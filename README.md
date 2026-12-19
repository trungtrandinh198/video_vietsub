# video-sub: dịch phụ đề video Trung → Việt (chạy local)

Tải video tiếng Trung → tách âm thanh → nhận dạng → dịch → duyệt/sửa → chèn phụ đề → tải MP4 và SRT.
Đặc tả đầy đủ: `SPEC.md`. Quyết định ngoài đặc tả: `DECISIONS.md`.

## Trạng thái

| Phần | Kiểm chứng |
| --- | --- |
| Backend, worker, API, FFmpeg (backend giả) | `pytest`: qua |
| Frontend | `npm run test`, `npm run build`: qua |
| Luồng đầy đủ trên trình duyệt (backend giả) | `npm run e2e`: qua |
| Model thật trên Apple Silicon | `./start.sh --models`: Whisper + TranslateGemma |

## Cần cài

Python 3.11+, Node.js LTS, FFmpeg (có filter `ass`, kiểm tra bằng `ffmpeg -filters | findstr " ass "`).
MySQL 8+ và một database rỗng tên `video_sub`.

Tạo database và tài khoản MySQL (đổi mật khẩu mẫu trước khi dùng):

```sql
CREATE DATABASE video_sub CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'video_sub'@'localhost' IDENTIFIED BY 'change-this-password';
GRANT ALL PRIVILEGES ON video_sub.* TO 'video_sub'@'localhost';
```

Sao chép `backend/.env.example` thành `backend/.env`, sau đó cập nhật mật khẩu và các tuỳ chọn cần thiết. URL-encode các ký tự đặc biệt trong mật khẩu:

```dotenv
DATABASE_URL=mysql+pymysql://video_sub:change-this-password@127.0.0.1:3306/video_sub
```

Đặt `ADMIN` và `PASSWORD` trong `backend/.env` để tạo tài khoản đăng nhập mặc định khi database chưa có tài khoản nào. Tài khoản chỉ được tạo một lần; đổi các biến này sau đó không đặt lại mật khẩu đã lưu. Mật khẩu được lưu dưới dạng băm, không lưu nguyên văn. Dùng mật khẩu riêng, tối thiểu 8 ký tự (khuyến nghị từ 12 ký tự trở lên).

Backend tự tạo bảng khi khởi động. Dữ liệu SQLite cũ không được tự động chuyển đổi.

## Khởi động bằng một lệnh (macOS/Linux)

Sau khi MySQL đã chạy và database `video_sub` được tạo, chạy ở thư mục gốc dự án:

```sh
./start.sh
```

Script tự tạo `backend/.env` từ file mẫu nếu chưa có, cài dependency còn thiếu, build frontend và khởi động backend trên `0.0.0.0:8000`. Truy cập máy local tại http://127.0.0.1:8000 hoặc dùng địa chỉ IP LAN của máy (ví dụ `http://192.168.1.10:8000`) khi truy cập từ thiết bị khác cùng mạng. Có thể đặt `APP_HOST=127.0.0.1` để giới hạn truy cập chỉ trên máy hoặc `APP_PORT` để đổi cổng. Kiểm tra `DATABASE_URL` trong `backend/.env` trước lần chạy đầu. Dừng ứng dụng bằng `Ctrl+C`.

### Windows PowerShell

Cài Python 3.11+, Node.js LTS, FFmpeg và MySQL 8+, tạo database `video_sub`, rồi cấu hình `backend/.env`. Tại thư mục gốc dự án, chạy một lệnh:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

Launcher tạo môi trường Python, cài dependencies còn thiếu, build frontend và hỏi có cài/dùng model thật không. Trả lời `Y` để kiểm tra và chỉ tải các model còn thiếu (Whisper Small và TranslateGemma 4B); cần cài sẵn `whisper-cli` và Ollama. Trả lời `N` để dùng backend trong `backend/.env`. Ollama do launcher tự chạy trên cổng nội bộ 8081 và được dừng cùng ứng dụng. Các lần sau chạy lại cùng lệnh; dừng bằng `Ctrl+C`. `-ExecutionPolicy Bypass` chỉ áp dụng cho tiến trình PowerShell đó.

### Model thật trên Mac Apple Silicon (khuyến nghị cho M1 16 GB)

Khi đã cài Homebrew và cấu hình MySQL, chạy:

```sh
./start.sh --models
```

Script cài `whisper.cpp` và Ollama nếu thiếu, tải **Whisper Small đa ngôn ngữ** (~488 MB) để chép lời thoại tiếng Trung và **TranslateGemma 4B Q4_K_M** (~3,3 GB) để dịch sang tiếng Việt. Whisper lưu trong `backend/data/models`, còn TranslateGemma lưu trong `backend/data/models/ollama` (không dùng cache Ollama toàn máy). Lần đầu cần mạng; sau khi tải xong, nhận dạng và dịch chạy tại máy. TranslateGemma tuân theo [điều khoản sử dụng Gemma](https://ai.google.dev/gemma/terms).

Chế độ này không sửa `backend/.env`: chỉ ghi đè các tùy chọn model trong phiên chạy và giữ nguyên kết nối MySQL. Mở giao diện ở http://127.0.0.1:8000; cổng 8081 chỉ dùng nội bộ cho Ollama. `Ctrl+C` dừng cả ứng dụng lẫn server dịch do script khởi động. Tải lên video mới để xử lý bằng model thật; các job đã dịch không tự dịch lại.
Nếu cổng 8000 đã được dùng, chạy `APP_PORT=8002 ./start.sh --models` rồi mở http://127.0.0.1:8002.

## Chạy thử thủ công với backend giả (không cần GPU)

Windows PowerShell (Linux/macOS dùng `source .venv/bin/activate`):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest

cd ..\frontend
npm install
npm run build
cd ..\backend
python -m uvicorn app.main:app_factory --factory --port 8000
```

Mở http://127.0.0.1:8000. Backend giả trả 3 câu mẫu cố định, dùng để kiểm tra luồng và phần chèn phụ đề.

Chế độ phát triển: chạy backend như trên, rồi `npm run dev -- --host 0.0.0.0` trong `frontend` (cổng 5173, tự chuyển `/api` sang 8000). Vite cũng mặc định lắng nghe `0.0.0.0`.

Test trình duyệt: `npx playwright install chromium` rồi `npm run e2e`.

## Chạy model thật

1. Nhận dạng: cài PyTorch theo https://pytorch.org/get-started/locally/, rồi `pip install -r requirements-asr.txt`.
2. Dịch: cài Ollama. Trước khi chạy `ollama serve`, đặt `OLLAMA_HOST=127.0.0.1:8081` và `OLLAMA_MODELS` là đường dẫn tuyệt đối đến `backend/data/models/ollama`. Trong terminal khác đặt cùng `OLLAMA_HOST`, rồi chạy `ollama pull translategemma:4b-it-q4_K_M`.
3. Tạo `backend/.env` từ `.env.example`, đặt `ASR_BACKEND=funasr`, `TRANSLATE_BACKEND=translategemma` (và `ASR_DEVICE=cuda` nếu PyTorch hỗ trợ GPU NVIDIA của bạn). `LLM_BASE_URL` mặc định là `http://127.0.0.1:8081/v1`.
4. Kiểm tra: `GET /api/health` phải có `llm_reachable: true`.
5. Test model thật: đặt file `backend/tests/model/sample_zh.wav`, chạy `pytest -m model`.

## Quản lý video và lịch sử

Vào **Quản lý video** để tìm theo tên, lọc trạng thái, mở trình chỉnh sửa, thử lại hoặc xóa. Bấm **Chi tiết** để xem video gốc, thời lượng, dung lượng, nguồn phụ đề, nội dung ASR/OCR đã tạo, bản dịch tiếng Việt hiện tại và các tệp có thể tải. Dùng **Làm mới** để xem tiến trình và phát sinh mới mà không cần rời trang.

Nhật ký hoạt động được lưu trong MySQL: tải lên, các bước nhận dạng/dịch, chọn nguồn, lưu chỉnh sửa, thay đổi tùy chọn, xuất MP4 phụ đề/lồng tiếng, lỗi và thử lại. Video cũ vẫn xem được dữ liệu hiện có; các thao tác trước lúc cập nhật không có nhật ký để khôi phục. Nhật ký không lưu các phiên bản phụ đề cũ. Xóa video sẽ xóa cả nhật ký và các tệp của video đó.

## Cài đặt → Quản lý model

Trên Mac, khởi động bằng `./start.sh --models`, rồi vào **Cài đặt**. Trang nhận lại Whisper Small, TranslateGemma 4B và VieNeu Turbo đã tải; không cần tải lại. Chọn model trong danh mục, bấm **Cài đặt** nếu chưa có, **Chạy thử**, rồi **Dùng mặc định**. Cấu hình **Cân bằng** dùng Whisper Small và TranslateGemma 4B. Cấu hình **Tiết kiệm RAM** dùng Whisper Base và Qwen2.5 1.5B (thử nghiệm, dịch từng câu). Kết quả chạy thử chỉ kiểm tra model hoạt động; không thay cho việc kiểm tra chất lượng với video của bạn.

- Whisper lưu tại `backend/data/models`; Ollama do script khởi động dùng `backend/data/models/ollama`; VieNeu Turbo dùng `backend/data/models/vieneu`.
- Ô tên/link nhận tên model hoặc link `https://ollama.com/library/...` **có trong danh mục**, không tải từ URL tùy ý. Chưa hỗ trợ gói GGUF/Hugging Face tùy ý, Ollama máy khác hoặc VieNeu Nano.
- Trên máy không dùng launcher Mac, chuẩn bị `whisper-cli`, `uv` và Ollama riêng. Chạy Ollama local ở host/cổng tương ứng với `LLM_BASE_URL`, đặt `OLLAMA_MODELS` vào thư mục dự án như cấu hình thủ công ở trên. OCR trên Windows dùng Tesseract thay cho Apple Vision; Linux chưa hỗ trợ OCR.
- Mặc định được lưu trong cơ sở dữ liệu và chỉ áp dụng cho video tải lên sau. Video đã tải giữ lựa chọn của nó; các bước nhận dạng/dịch/xuất đã ghi sẽ hiện model trong **Chi tiết video**. Có thể gỡ model phụ không còn dùng; các model dự phòng của launcher không gỡ bằng giao diện. Không xóa phụ đề hoặc MP4 khi gỡ model. Nếu mở lại công việc cũ để xử lý bằng model đã gỡ, hãy cài lại model đó.

## Chỉnh vị trí phụ đề

Trong bảng phụ đề, sửa trực tiếp **Bắt đầu** và **Kết thúc** bằng `mm:ss.mmm` hoặc `hh:mm:ss.mmm`, hoặc dừng video và bấm **Dùng mốc video** ở ô tương ứng. Các dòng phải theo thứ tự, không chồng lấn và mốc đã sửa không vượt quá thời lượng video. Chọn **Loại dòng này** để bỏ dòng khỏi SRT, MP4 phụ đề và lời lồng tiếng; dòng vẫn được lưu để bỏ chọn và dùng lại. Với OCR theo vị trí, vùng chữ gốc trong khoảng thời gian bị loại sẽ không bị che. Thay đổi có hiệu lực sau khi lưu và xuất lại MP4; âm thanh hoặc chữ đã có sẵn trong video gốc không tự bị xóa.

Trong trang duyệt, phát video hoặc bấm vào một dòng phụ đề để xem bản dịch tiếng Việt ngay tại đoạn đó. Kéo thanh **Vị trí phụ đề** bên dưới video để chỉnh vị trí; giá trị càng lớn thì chữ càng lên cao. Bấm **Lưu** để giữ vị trí theo từng video, hoặc **Chèn phụ đề** để tự lưu và xuất MP4. Nếu MP4 đã xuất trước đó, hãy chèn lại để áp dụng vị trí mới. File SRT không lưu vị trí hiển thị.

Trước khi dịch, chọn **Cách dịch** ở trang tải lên (hoặc ở bước chọn nguồn khi lấy cả lời thoại và chữ trên video):

- **Dịch riêng từng câu** (mặc định): TranslateGemma nhận kèm 3 câu gốc ngay trước cùng bản dịch của chúng, nhưng chỉ dịch câu hiện tại. Câu chỉ có 1–2 chữ Hán (ví dụ 哎, 得) dịch riêng; nếu model chép lại câu trước hoặc trả nhiều dòng, ứng dụng dịch lại câu đó không kèm ngữ cảnh.
- **Dịch chung cả đoạn**: gửi các câu kèm thời gian theo khối 40 câu (video ngắn thường chỉ một lần gọi) để model dịch theo toàn bộ hội thoại, cách xưng hô và thuật ngữ thống nhất hơn. Khối sau nhận kèm 5 câu đã dịch ngay trước. Câu nào model bỏ sót, còn chữ Hán hoặc khối nào lỗi thì được dịch riêng lại. Các dòng OCR trùng vẫn được gộp trước khi gửi; model chỉ dịch, không tự gộp hay đổi thời gian.

Từ địa phương hoặc tiếng lóng (ví dụ 粉 = bún) nên thêm vào bảng thuật ngữ để dịch đúng và nhất quán. Dấu ngoặc kép model tự thêm (khi câu gốc không có) được bỏ đi.

Nếu một dòng còn chữ Hán hoặc bản dịch chưa ổn, bấm **Dịch lại** cạnh dòng đó. Ứng dụng dùng câu gốc, bảng thuật ngữ hiện tại và các dòng ngay trước, chỉ cập nhật ô tiếng Việt của dòng được chọn. Kiểm tra rồi bấm **Lưu**; các nút xuất video cũng tự lưu. TranslateGemma tự thử lại với yêu cầu không giữ chữ Hán nếu lần dịch đầu còn sót; nếu vẫn chưa dịch được, ứng dụng đánh dấu dòng để bạn sửa.

## Lồng tiếng Việt và chọn giọng

Sau khi dịch, chọn **Giọng lồng tiếng** trong trang duyệt (có giọng nam/nữ miền Bắc, Trung và Nam), rồi bấm **Tạo MP4 lồng tiếng**. Ứng dụng tự lưu các câu đã sửa trước khi xuất. Lựa chọn giọng được nhớ theo video khi gửi yêu cầu lồng tiếng; để đổi giọng, chọn giọng khác và xuất lại.

Để dùng nhiều giọng, trong **Nhân vật và giọng nói** bấm **Thêm nhân vật**, đặt tên và chọn giọng. Chọn nhân vật trong từng dòng hoặc đánh dấu nhiều dòng rồi dùng **Gán nhân vật**. Các dòng chưa gán dùng **Giọng lồng tiếng** mặc định. Xóa nhân vật sẽ đưa các dòng của nhân vật đó về giọng mặc định. Nhân vật và lựa chọn được lưu theo video khi bấm **Lưu** hoặc xuất; thay đổi giọng cần tạo lại MP4 lồng tiếng. Có thể phân vai thủ công hoặc dùng gợi ý tự động bên dưới.

### Gợi ý người nói tự động

Tính năng tùy chọn này dùng [pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1) trên CPU, độc lập với Whisper và VieNeu. Lần đầu cần mạng, tài khoản Hugging Face và chấp nhận điều kiện tại trang model bằng chính tài khoản đó. Tạo [token có quyền đọc model gated](https://huggingface.co/settings/tokens), rồi đăng nhập tại thư mục gốc dự án (cần `uv`/`uvx`).

Trên macOS/Linux:

```sh
HF_HOME="$PWD/backend/data/models/pyannote" uvx --from huggingface-hub hf auth login
```

Trên Windows PowerShell:

```powershell
$env:HF_HOME = Join-Path (Get-Location) "backend\data\models\pyannote"
uvx --from huggingface-hub hf auth login
Remove-Item Env:HF_HOME
```

Nhập token trong lời nhắc riêng của công cụ, không gửi token trong chat. Token được lưu cục bộ trong thư mục trên (đã được Git bỏ qua); bảo vệ thư mục này và không chia sẻ nó. Thay vì đăng nhập, có thể đặt `HF_TOKEN` trong `backend/.env` hoặc trong môi trường chạy ứng dụng. Biến môi trường được ưu tiên hơn `.env`, và `HF_TOKEN` được ưu tiên hơn token đã đăng nhập: nếu token cũ sai, hãy sửa hoặc xóa nó. Không đưa token vào mã nguồn hay chia sẻ tệp cấu hình. Khởi động lại ứng dụng sau khi thay đổi cấu hình. Model được lưu ở `backend/data/models/pyannote`, còn môi trường Python 3.12 và thư viện do `uv` quản lý; lần đầu tải có thể mất thời gian và dung lượng. Sau khi đã tải đủ, có thể chạy offline khi môi trường và model còn trong cache.

Trong trình chỉnh sửa bấm **Tự nhận diện người nói** và giữ trang mở. Quá trình xử lý âm thanh tại máy, không gửi video hoặc âm thanh lên dịch vụ; telemetry của pyannote và Hugging Face được tắt. Ứng dụng ghép các đoạn nói với thời gian phụ đề và cho xem các nhóm trước khi bấm **Áp dụng gợi ý**. Có thể gán nhóm vào nhân vật sẵn có hoặc tạo nhân vật mới, sau đó sửa từng dòng và bấm **Lưu**. Dòng đã phân vai hoặc bị loại không bị ghi đè; dòng thiếu âm thanh, nói chồng hoặc khớp không rõ được để lại chọn thủ công. Giọng mới chỉ được chọn theo thứ tự, không phải dự đoán giới tính. OCR không có lời thoại tương ứng, nhạc lớn hoặc tiếng nói ngắn có thể khiến kết quả kém chính xác. Chỉ chạy một tác vụ model tại một thời điểm; phân tích có thể mất nhiều phút và tiếp tục ở máy chủ nếu đóng trang.

- **Chèn phụ đề**: tạo MP4 có phụ đề và giữ âm thanh gốc.
- **Tạo MP4 lồng tiếng**: tạo MP4 riêng, không chèn thêm phụ đề. Chữ đã có sẵn trong hình không bị xóa. Chọn **Âm thanh nền**:
  - **Tách nhạc nền, bỏ giọng gốc** (mặc định): Demucs (htdemucs, giấy phép MIT) tách nhạc nền và tiếng động khỏi giọng nói ngay tại máy, rồi đặt giọng Việt lên. Mỗi video chỉ tách một lần (lưu `background.wav`); trên M1, video 2 phút mất khoảng 1 phút. Lần đầu cần mạng để cài môi trường `uv` riêng và tải model (~81 MB vào `backend/data/models/demucs`). Nhạc có lời hát cũng bị bỏ phần hát. Nếu tách lỗi, ứng dụng tự dùng cách bên dưới và ghi chú trong khung lồng tiếng.
  - **Giữ âm thanh gốc, giảm khi có lời**: không cần model; giọng gốc vẫn nghe lẫn bên dưới.
  - **Tắt âm thanh gốc**: chỉ còn giọng Việt.

  **Âm lượng nền khi có lời** (mặc định 25%) áp dụng cho hai cách đầu; âm nền giảm/tăng mượt trong 0,15 giây quanh mỗi câu và trở lại 100% khi không có lời.

VieNeu-TTS v3 Turbo chạy tại máy bằng ONNX trên CPU. `./start.sh --models` cài `uv` nếu thiếu; nếu chạy thủ công, cài `uv` và bảo đảm có trong `PATH`. Lần lồng tiếng đầu cần mạng để cài môi trường Python 3.12 riêng và tải model vào `backend/data/models/vieneu`; không tải nội dung video hoặc lời dịch lên dịch vụ TTS. Câu đọc bắt đầu tại mốc phụ đề ở tốc độ tự nhiên. Câu dài hơn khoảng trống tới câu sau không bị cắt hay báo lỗi mà được **nói đè** (hai giọng cộng vào nhau). Sau khi xuất, bảng phụ đề báo những dòng bị đè (giọng đọc bao lâu, khung bao lâu). Mỗi dòng có ô **Tốc độ đọc** (1–3x) và nút **Tăng tốc vừa khung** điền sẵn tốc độ cần thiết. Khi câu, tốc độ, giọng hoặc âm thanh nền khác với bản lồng tiếng gần nhất (kể cả khi MP4 lồng tiếng đã bị xóa vì sửa), khung lồng tiếng hiện **Bản lồng tiếng chưa cập nhật** cùng nút **Áp dụng lồng tiếng** để lưu và lồng lại. Nút **Chèn phụ đề** chỉ tạo MP4 phụ đề với âm thanh gốc. Sau khi có bản lồng tiếng, bấm **Nghe bản lồng tiếng** dưới video để nghe thử ngay trong trang. Giọng đã tạo được lưu trong `dub_cache` của video theo giọng và câu, nên chỉ đổi tốc độ thì xuất lại không chạy TTS lần nữa; sửa câu hoặc đổi giọng thì chỉ tạo giọng cho câu đó.

Nếu cột **Tiếng Việt** còn chữ Hán, ứng dụng báo số dòng trước khi chạy model. Sửa các dòng đó rồi xuất lại; có thể để trống nếu không cần đọc. Dòng chỉ có dấu câu hoặc biểu tượng (ví dụ `…` hoặc `🎵`) không tạo lời đọc.

## So sánh lời thoại với chữ trên video (macOS và Windows)

Khởi động ứng dụng theo hướng dẫn cho hệ điều hành ở trên. Khi tải video mới, chọn **Nghe lời thoại**, **Chỉ đọc chữ phụ đề trên video**, hoặc **Lấy cả lời thoại và chữ trên video**. Chế độ lấy cả hai dừng để bạn xem hai bản tiếng Trung và chọn bản cần dịch.

Trên macOS, OCR dùng Apple Vision qua Swift (cần Xcode Command Line Tools, cài bằng `xcode-select --install` nếu thiếu). Trên Windows, cài [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) và chọn dữ liệu tiếng Trung giản thể (`chi_sim`) và/hoặc phồn thể (`chi_tra`) trong bộ cài. Nếu đã cài thiếu, có thể tải [chi_sim.traineddata](https://github.com/tesseract-ocr/tessdata_fast/raw/main/chi_sim.traineddata) và [chi_tra.traineddata](https://github.com/tesseract-ocr/tessdata_fast/raw/main/chi_tra.traineddata) vào thư mục `tessdata` của Tesseract, thường là `C:\Program Files\Tesseract-OCR\tessdata`. Kiểm tra bằng PowerShell:

```powershell
& "C:\Program Files\Tesseract-OCR\tesseract.exe" --list-langs
```

Danh sách cần có ít nhất `chi_sim` hoặc `chi_tra`. Ứng dụng tự dò dữ liệu trong `%LOCALAPPDATA%\Tesseract-OCR\tessdata` và thư mục `tessdata` cạnh chương trình; nếu cài ở nơi khác, đặt `TESSDATA_PREFIX` tới thư mục dữ liệu và thêm thư mục chứa `tesseract.exe` vào `PATH`. Khởi động lại ứng dụng rồi thử lại công việc. Tesseract chạy cục bộ và có thể chậm hơn thời lượng video.

OCR lấy mẫu 5 lần/giây ở nửa dưới khung hình, nên hiệu quả nhất khi chữ rõ và không lẫn với bảng hiệu hoặc chữ đồ họa.
Nếu cùng một câu xuất hiện ở hai phía của một mẫu bị bỏ sót (0,2 giây), ứng dụng gộp thành một dòng trước khi dịch. Các dòng OCR liền nhau giống nhau từ 50% trở lên (do OCR đọc thiếu hoặc sai vài chữ) được gộp thành một dòng; ứng dụng dịch một lần bằng bản giống các bản còn lại nhất. Câu rất ngắn (dưới 4 chữ Hán) chỉ gộp khi trùng hoàn toàn. Công việc đã dịch giữ nguyên dữ liệu; tải lại video và chọn nguồn OCR để áp dụng cách gộp mới.

Với bản OCR, **Cách chèn phụ đề** cho phép xem trước và xuất MP4 theo vị trí chữ đã dò (che chữ gốc bằng nền đen), hoặc **Chèn bình thường** ở vị trí cố định đã chỉnh bằng thanh trượt. Nếu một đoạn đã có bản dịch nhưng không có tọa độ OCR, phụ đề đoạn đó dùng vị trí cố định. Chế độ chèn bình thường không tự che chữ gốc theo OCR; có thể dùng vùng làm mờ cố định đã chọn khi tải video.

## Dòng lệnh

```powershell
python -m app.cli run input.mp4 --out out
python -m app.cli run input.mp4 --out out --no-render
```
# video_vietsub

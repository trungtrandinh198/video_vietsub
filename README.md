# video-sub: dịch phụ đề video Trung → Việt (chạy local)

Tải video → nhận dạng tiếng Trung và mốc thời gian → chọn cách dịch trong trình chỉnh sửa hoặc dán SRT → duyệt/sửa → xuất MP4 và SRT.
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

Bấm biểu tượng bút cạnh tên video trong danh sách, trang chi tiết hoặc trình sửa phụ đề. Nhập tên mới rồi bấm ✓ hoặc Enter để lưu, × hoặc Esc để hủy. Đuôi tệp, video gốc và phụ đề được giữ nguyên.

Vào **Quản lý video** để tìm theo tên, lọc trạng thái, mở trình chỉnh sửa, thử lại hoặc xóa. Bấm **Chi tiết** để xem video gốc, thời lượng, dung lượng, nguồn phụ đề, nội dung ASR/OCR đã tạo, bản dịch tiếng Việt hiện tại và các tệp có thể tải. Dùng **Làm mới** để xem tiến trình và phát sinh mới mà không cần rời trang.

Nhật ký hoạt động được lưu trong MySQL: tải lên, các bước nhận dạng/dịch, chọn nguồn, lưu chỉnh sửa, thay đổi tùy chọn, xuất MP4 phụ đề/lồng tiếng, lỗi và thử lại. Video cũ vẫn xem được dữ liệu hiện có; các thao tác trước lúc cập nhật không có nhật ký để khôi phục. Nhật ký không lưu các phiên bản phụ đề cũ. Xóa video sẽ xóa cả nhật ký và các tệp của video đó.

## Download Video

Trong **Video đã tải**, bấm hoặc chạm vào ảnh thu nhỏ để xem video ngay trên trang. Đóng bằng nút ×, phím Esc hoặc chạm bên ngoài. Máy chủ dùng FFmpeg để tạo ảnh thu nhỏ từ khung hình đầu tiên, kể cả với video đã tải trước đó.

Vào **Download Video**, dán một hoặc nhiều link từ Douyin, RedNote, TikTok hoặc Facebook Reels (mỗi link một dòng) rồi bấm **Tải video**. Có thể dán cả nội dung chia sẻ. Máy chủ bỏ qua link trùng trong cùng lần gửi. Nếu một link lỗi, các link tiếp theo vẫn được xử lý.

Khi tải nhiều link, máy chủ kiểm tra CPU và RAM khả dụng khoảng 3 giây một lần và khi có video kết thúc. Giới hạn mặc định là 1, tăng lên 2, 3, 4 hoặc 5 video đồng thời nếu RAM khả dụng đạt lần lượt 2, 4, 6 hoặc 8 GB và CPU dưới 85%, 70%, 60% hoặc 50% tương ứng. Khi giới hạn giảm, video đang chạy không bị ngắt. Nếu không đo được tài nguyên, máy chủ ghi lỗi và tải lần lượt.

Hàng đợi dưới ô nhập hiển thị trạng thái từng link. Bạn có thể rời trang và quay lại khi máy chủ vẫn chạy. Khởi động lại backend sẽ xóa hàng đợi trong bộ nhớ nhưng không xóa video đã tải. Google Chrome phải được cài trên máy chạy backend.

Trình tải dùng phiên Chrome tạm, không sử dụng hồ sơ đăng nhập. Video mà nền tảng không cho truy cập ẩn danh có thể không tải được. Hồ sơ RedNote cũ trong `DATA_DIR/rednote_chrome`, nếu đã tạo, không còn được sử dụng hoặc tự động xóa; thư mục này có thể chứa thông tin đăng nhập và cần được bảo vệ.

Trong danh sách **Video đã tải**, bấm **Chuyển sang dịch** để tạo công việc mới và mở trang xử lý. Video được sao chép trên máy chủ, giữ nguyên bản đã tải; công việc mặc định nhận dạng lời thoại và việc dịch được bắt đầu trong trình chỉnh sửa.

Bấm **Xóa** trong danh sách và xác nhận để xóa file đã tải khỏi máy chủ. Những công việc dịch đã tạo từ video vẫn được giữ lại.

Để dùng trên điện thoại cùng mạng, truy cập `http://<IP-LAN-của-máy-chạy-backend>:8000`, đăng nhập rồi chọn **Download Video**. Máy chủ cần cho phép kết nối tới cổng ứng dụng trong tường lửa.

Video hoàn tất được lưu vào `DATA_DIR/douyin_downloads` và hiện trong danh sách riêng, có thể tải về máy. Danh sách không tự tạo công việc phụ đề. Chỉ tải nội dung bạn có quyền sử dụng; bài đăng ảnh và file trên 512 MB chưa được hỗ trợ. Các nền tảng có thể thay đổi hoặc từ chối yêu cầu.

### API tải video cho macOS Shortcuts

Tạo khóa ngẫu nhiên bằng `python -c "import secrets; print(secrets.token_urlsafe(32))"`, đặt giá trị vào `SHORTCUT_API_KEY` trong `backend/.env`, rồi khởi động lại ứng dụng. Khóa phải có ít nhất 32 ký tự; không chia sẻ khóa. Header `Authorization: Bearer <khóa>` bắt buộc cho các yêu cầu bắt đầu tải và kiểm tra trạng thái. Riêng link tải MP4 là công khai, không cần key; bất kỳ ai có link đều có thể tải video. Không dùng cho video riêng tư. Dùng HTTPS khi truyền qua mạng không tin cậy; không công khai ứng dụng HTTP ra Internet.

Để chờ tải xong trong một yêu cầu, gửi `POST /api/shortcuts/downloads/wait`, header `Content-Type: application/json` và `Authorization: Bearer <khóa>`, body `{"url":"<link hoặc nội dung chia sẻ>"}`. Phản hồi HTTP 200 gồm `task_id`, `status: "completed"` và `download_url` (đường dẫn kết thúc bằng `.mp4`). Gọi `GET` tới `download_url` không cần header `Authorization` để lấy MP4. Máy chủ chờ tối đa 15 phút; lỗi tải trả 502, hết thời gian chờ trả 504 kèm mã tác vụ trong thông báo. Tác vụ có thể vẫn tiếp tục chạy sau khi hết thời gian chờ hoặc client ngắt kết nối. Shortcuts hoặc proxy có thể ngắt kết nối sớm hơn; khi đó dùng API bất đồng bộ dưới đây.

API bất đồng bộ:

1. Gửi `POST /api/shortcuts/downloads`, header `Content-Type: application/json`, body `{"url":"<link hoặc nội dung chia sẻ>"}`. Phản hồi HTTP 202 chứa `task_id` và `status`.
2. Gọi `GET /api/shortcuts/downloads/<task_id>` mỗi vài giây. Khi `status` là `completed`, phản hồi có `download_url`; khi `failed`, đọc `message`. Các trạng thái đang chạy là `starting`, `waiting`, `downloading`.
3. Gọi `GET` tới `download_url` (dạng `/api/shortcuts/videos/<video_id>.mp4`) để lấy file MP4 công khai, không cần header `Authorization`.

Trong Shortcuts, dùng **Lấy nội dung URL** để gửi JSON và đọc từ điển kết quả, lặp bước kiểm tra trạng thái với **Chờ**, rồi dùng **Lấy nội dung URL** và **Lưu tệp** cho MP4. Dùng địa chỉ IP hoặc tên máy chủ mà máy Mac truy cập được thay cho `localhost` nếu máy chủ chạy ở máy khác. Chỉ một lần tải được chạy cùng lúc; API trả 409 khi bận. Video đã tải được dùng lại. Trạng thái 100 tác vụ gần nhất chỉ lưu trong bộ nhớ và mất khi khởi động lại; file MP4 vẫn được giữ.

## Cài đặt → Quản lý model

Trên Mac, khởi động bằng `./start.sh --models`, rồi vào **Cài đặt**. Trang nhận lại Whisper Small, TranslateGemma 4B và VieNeu Turbo đã tải; không cần tải lại. Chọn model trong danh mục, bấm **Cài đặt** nếu chưa có, **Chạy thử**, rồi **Dùng mặc định**. Cấu hình **Cân bằng** dùng Whisper Small và TranslateGemma 4B. Cấu hình **Tiết kiệm RAM** dùng Whisper Base và Qwen2.5 1.5B (thử nghiệm, dịch từng câu). Kết quả chạy thử chỉ kiểm tra model hoạt động; không thay cho việc kiểm tra chất lượng với video của bạn.

- Whisper lưu tại `backend/data/models`; Ollama do script khởi động dùng `backend/data/models/ollama`; VieNeu Turbo dùng `backend/data/models/vieneu`.
- Ô tên/link nhận tên model hoặc link `https://ollama.com/library/...` **có trong danh mục**, không tải từ URL tùy ý. Chưa hỗ trợ gói GGUF/Hugging Face tùy ý, Ollama máy khác hoặc VieNeu Nano.
- Trên máy không dùng launcher Mac, chuẩn bị `whisper-cli`, `uv` và Ollama riêng. Chạy Ollama local ở host/cổng tương ứng với `LLM_BASE_URL`, đặt `OLLAMA_MODELS` vào thư mục dự án như cấu hình thủ công ở trên. OCR trên Windows dùng Tesseract thay cho Apple Vision; Linux chưa hỗ trợ OCR.
- Mặc định được lưu trong cơ sở dữ liệu. Model local mặc định áp dụng cho video tải lên sau; DeepL và nguồn lồng tiếng có thể áp dụng cho video cũ như mô tả bên dưới. Các bước nhận dạng/dịch/xuất đã ghi sẽ hiện model trong **Chi tiết video**. Có thể gỡ model phụ không còn dùng; các model dự phòng của launcher không gỡ bằng giao diện. Không xóa phụ đề hoặc MP4 khi gỡ model. Nếu mở lại công việc cũ để xử lý bằng model đã gỡ, hãy cài lại model đó.

## Logo chữ trên video

Trong trình sửa, ô **Logo chữ** mặc định là **TikTok: @odaydethuong**. Sửa riêng cho từng video (tối đa 80 ký tự). Bỏ chọn **Thêm logo** để tắt mà không xóa nội dung. Logo trắng mờ ở góc trên bên phải suốt video. Video gốc và SRT không đổi. Lưu nội dung logo mới sẽ gỡ cả hai bản xuất cũ.

## Theo dõi hạn mức API

**Cài đặt → Model và API → Hạn mức API** đọc số liệu khi mở trang hoặc bấm **Làm mới** từng dịch vụ, không gửi văn bản dịch hay tạo giọng. DeepL (`GET /v2/usage`) tính ký tự của tài khoản theo kỳ và có thể cập nhật trễ vài phút. VieNeu (`GET /api/v1/balance`) hiển thị token theo gói được báo cáo, hạn ngày/tuần nếu có, số dùng được ngay và tối đa cho một yêu cầu. Đây là số liệu của nhà cung cấp, không chỉ riêng video trong ứng dụng.

Gemini đọc hạn mức Google Cloud Service Usage và các mẫu sử dụng `ratev2/net_usage` từ Cloud Monitoring, nếu dự án có cung cấp. Các mẫu có thể trễ, không đầy đủ và không tự ghép thành số còn lại. Thiết lập `GEMINI_QUOTA_PROJECT_ID` trong `backend/.env`, cài lại `backend/requirements.txt`, bật Service Usage API và Cloud Monitoring API cho dự án, và cấu hình [Application Default Credentials](https://cloud.google.com/docs/authentication/provide-credentials-adc) cho tiến trình backend. Tài khoản cần quyền `serviceusage.quotas.get` và `monitoring.timeSeries.list` trên dự án; chỉ API key Gemini không đủ. Ví dụ đăng nhập cục bộ bằng `gcloud auth application-default login` nếu đã cài Google Cloud CLI. Không dán khóa hoặc tệp xác thực vào giao diện hay chat. Khởi động lại backend sau khi cấu hình. [AI Studio Usage](https://aistudio.google.com/usage) vẫn là nơi xem số liệu Gemini chính thức nếu Cloud Monitoring không cung cấp chỉ số tương ứng.

## Dịch Trung → Việt bằng Google Gemini

Đặt `GEMINI_API_KEY` trong `backend/.env`, khởi động lại backend rồi vào **Cài đặt → Model và API → Dịch Trung → Việt → Google Gemini**. Riêng Gemini, ứng dụng ưu tiên khóa trong tệp nếu không trống; nếu thiếu hoặc trống thì dùng biến môi trường. Chọn model Flash-Lite, Flash hoặc Pro trong danh sách, bấm **Dịch thử** với một câu mẫu rồi **Dùng mặc định**. Mỗi model được kiểm tra riêng. Đổi lựa chọn trong danh sách chưa thay đổi mặc định. Dịch thử và dịch thật đều dùng hạn mức Google Gemini API, có thể phát sinh phí tùy model.

Mọi model Gemini đều nhận chỉ dẫn tự phân biệt tiếng Trung phổ thông (Quan Thoại) và tiếng Quảng Đông theo từng dòng phụ đề, kể cả chữ giản thể hoặc phồn thể, rồi dịch sang tiếng Việt. Chỉ dẫn này áp dụng cho văn bản, không thay đổi bước nhận dạng âm thanh.

**Google Gemini 4 Hydrogen** (`gemini-4-hydrogen`) dùng `POST /v1beta/interactions` với `store: false`. Các model Gemini khác vẫn dùng `generateContent`. Dùng **Dịch thử** để xác nhận khóa có quyền sử dụng model đã chọn.

Nếu Google trả HTTP 503, ứng dụng thử lại tối đa hai lần trên cùng model, mặc định chờ 1 rồi 2 giây. Nếu Google yêu cầu chờ quá 10 giây, ứng dụng báo lỗi thay vì giữ lượt dịch.

Ứng dụng gửi văn bản phụ đề, các câu trước và thuật ngữ liên quan đến Google, không gửi video. Gemini áp dụng cho lượt dịch tiếp theo, kể cả dịch từng câu, dịch lại tất cả và thử lại video cũ. Không tự chuyển sang DeepL hay chạy model local nếu Gemini lỗi.

## Dịch Trung → Việt bằng DeepL

Đặt `DEEPL_API_KEY` trong `backend/.env`, khởi động lại và vào **Cài đặt → Dịch Trung → Việt → DeepL API → Dịch thử → Dùng mặc định**. Khóa Free có đuôi `:fx`, khóa Pro dùng máy chủ Pro. Dịch thử gửi một câu mẫu và dùng hạn mức API. Khi DeepL là mặc định, mọi lượt dịch phụ đề mới đều dùng DeepL, kể cả video cũ, thử lại và dịch từng dòng. Lượt đang dịch không đổi. `--models` vẫn khởi động dịch vụ Ollama nhưng dịch qua DeepL không nạp Gemma hoặc Qwen. Chạy thử model local bằng tay vẫn nạp model đó.

DeepL nhận văn bản tiếng Trung (`ZH`), ngữ cảnh và thuật ngữ khớp để dịch sang tiếng Việt (`VI`), không nhận video hay âm thanh. Dịch chung gửi tối đa 40 dòng mỗi lần theo thứ tự, kèm nội dung đoạn làm ngữ cảnh. Thuật ngữ chỉ là gợi ý, không phải bảng thuật ngữ bắt buộc của DeepL. Nếu hết hạn mức hoặc lỗi API, ứng dụng báo lỗi, không tự chuyển sang model local.

Tải lên trên giao diện chỉ nhận dạng nội dung, không gọi API dịch. Trong **Nội dung phụ đề**, chọn **Từng câu** hoặc **Theo ngữ cảnh** rồi bấm **Dịch tất cả**. Nếu đã có bản dịch, nút đổi thành **Dịch lại tất cả**. Cả hai dùng bộ dịch mặc định hiện tại, không chạy lại ASR/OCR. Bạn cũng có thể dịch một dòng, tự nhập hoặc dán SRT. Dòng lỗi hoặc không có kết quả giữ nguyên bản nháp. Kiểm tra rồi bấm **Lưu**. Chữ Hán còn sót (ví dụ `433斤`) được cảnh báo màu vàng để sửa trước khi lồng tiếng.

Chọn **Toàn bộ video (Gemini)** để gửi tất cả câu gốc, mốc thời gian đã lưu và thuật ngữ liên quan tới Google Gemini trong một yêu cầu dịch, không chia đoạn. Cần đặt Gemini làm bộ dịch mặc định; không tự chuyển từ DeepL hoặc model local. Lưu các mốc vừa sửa trước khi dịch. Video dài có thể vượt giới hạn model, mất nhiều thời gian hoặc tốn nhiều hạn mức; nếu Gemini lỗi hoặc trả thiếu dòng thì bản nháp giữ nguyên, không tự chia đoạn. Có thể chọn **Theo ngữ cảnh** để dịch theo từng đoạn thay thế. Kết quả vẫn cần kiểm tra.

Khi bấm **Dịch tất cả** hoặc **Dịch lại tất cả**, cửa sổ xác nhận có ô **Hướng dẫn thêm** tùy chọn, ví dụ “Đây là tiếng Quảng Đông, dùng cách xưng hô tự nhiên”. Hướng dẫn chỉ gửi cho Gemini trong lượt dịch đó và không lưu vào video; hỗ trợ cả ba cách dịch. Với DeepL hoặc model local, để trống ô này. Lệnh dịch lại từng dòng không dùng hướng dẫn trong cửa sổ này.

API `POST /api/jobs` mặc định chỉ nhận dạng. Để tương thích với các tích hợp cần dịch tự động, truyền rõ `translation_mode` là `separate` hoặc `joint` trong `options` (hoặc khi chọn nguồn nếu lấy cả hai).

Bạn có thể dịch lại bằng DeepL hoặc Gemini khi máy đang xử lý video khác. Mỗi lần chỉ nhận một yêu cầu dịch lại thủ công qua API để tránh gửi trùng. Khi dùng model local, hãy đợi model rảnh.

## Sao chép và dán phụ đề SRT

Trong **Nội dung phụ đề**, bấm **SRT** (biểu tượng sao chép) rồi **Sao chép bản Trung** để dịch bên ngoài. Yêu cầu giữ nguyên số thứ tự, mốc thời gian và dòng trống giữa các đoạn. Bên **SRT tiếng Việt**, bấm **Chọn hết để dán**, nhấn ⌘V hoặc Ctrl+V, rồi **Áp dụng vào bản nháp**. Kiểm tra bảng trước khi bấm **Lưu**. Các dòng đã loại được bỏ qua ở cả hai bên; thời gian và tốc độ lồng tiếng không thay đổi.

## Tốc độ xuất MP4

Trong **Cài đặt → Model và API → Xuất video MP4**, chọn **Nhanh** (mặc định) để dùng Apple VideoToolbox trên Mac cho cả phụ đề và lồng tiếng. Khi chỉ lồng tiếng, không thêm phụ đề hay logo, chế độ này sao chép trực tiếp hình H.264 yuv420p. Nếu bước xuất nhanh lỗi, ứng dụng ghi log rồi thử lại bằng CPU, không tạo lại giọng. **Chất lượng cao** luôn dùng x264 CRF 20 như trước. Thiết lập áp dụng khi bắt đầu lượt xuất tiếp theo, kể cả video cũ.

## Lồng tiếng bằng VieNeu Cloud v4

Bấm **Giọng lồng tiếng** để tìm theo tên, vùng miền hoặc mô tả, có thể gõ không dấu. Chọn bằng chuột hoặc ↑/↓ và Enter. Trình duyệt nhớ giọng chính vừa chọn riêng cho local và Cloud. Mỗi lần xuất dùng một giọng cho toàn bộ video, kể cả khi xuất lại video cũ từng phân vai. Bản MP4 cũ không tự thay đổi.

Mặc định tạo giọng trên máy. Để dùng [VieNeu Cloud](https://docs.vieneu.io/llms.txt), đặt `VIENEU_KEY` trong `backend/.env`, khởi động lại rồi vào **Cài đặt → Lồng tiếng Việt → VieNeu Cloud v4 → Kiểm tra kết nối → Dùng mặc định**. Kiểm tra chỉ truy vấn danh mục giọng, không tạo lời đọc. Chọn lại **VieNeu-TTS v3 Turbo** để dùng máy local. Riêng nguồn lồng tiếng áp dụng cho lần tạo tiếp theo trên cả video cũ; mở lại trình sửa sau khi đổi. Bản đang xuất giữ nguồn đã chọn.

Trong trình chỉnh sửa, bật **Lồng tiếng** và chọn **Cách lồng tiếng**. VieNeu Cloud tính phí theo ký tự, không nhận video hoặc âm thanh gốc. Nếu API lỗi, ứng dụng báo lỗi, không tự gửi lại theo cách khác.

- **Toàn bộ video (SRT)** (mặc định): gửi một tệp gồm các câu tiếng Việt cần đọc và mốc thời gian tới `POST /api/v1/srt`, sau đó tải một WAV để ghép vào video. Chỉ dùng giọng thư viện, tối đa 50.000 ký tự và 10 MB; khóa thử nghiệm tối đa 100 từ. VieNeu tự chỉnh tốc độ, có thể đẩy câu sau trễ nếu câu trước quá dài. Ứng dụng báo số dòng trễ. WAV được lưu theo video, giọng và nội dung SRT; đổi logo, vị trí chữ hoặc nhạc nền không tạo lại giọng. Sửa lời, thời gian hoặc đổi giọng có thể tính phí lại toàn bộ.
- **Từng câu**: dùng `POST /api/v1/audio/speech` và lưu từng câu riêng. Chọn chế độ này cho giọng nhân bản, chỉnh tốc độ từng dòng hoặc khi muốn tận dụng các câu đã tạo trước đây.

## Chỉnh vị trí phụ đề

Trong bảng phụ đề, sửa trực tiếp **Bắt đầu** và **Kết thúc** bằng `mm:ss.mmm` hoặc `hh:mm:ss.mmm`, hoặc dừng video và bấm biểu tượng đồng hồ ở ô tương ứng. Các dòng phải theo thứ tự, không chồng lấn và mốc đã sửa không vượt quá thời lượng video. Bấm mũi tên tròn để dịch lại một dòng, mắt gạch để loại dòng khỏi SRT, MP4 phụ đề và lời lồng tiếng, hoặc dấu tích để bật lại. Với OCR theo vị trí, vùng chữ gốc trong khoảng thời gian bị loại sẽ không bị che. Thay đổi có hiệu lực sau khi lưu và xuất lại MP4; âm thanh hoặc chữ đã có sẵn trong video gốc không tự bị xóa.

Trong trình chỉnh sửa, mở **Nhận dạng lại nội dung / tạo lại SRT**, chọn lời thoại (ASR), chữ trên video (OCR) hoặc cả hai, rồi bấm **Nhận dạng lại**. Lưu bản nháp trước khi chạy. Ứng dụng nhận dạng lại từ video gốc, không tự dịch. Nếu chọn cả hai, xem và chọn bản cần dùng. Sau khi hoàn tất, nội dung, mốc thời gian và bản dịch hiện tại được thay bằng bản nhận dạng mới; chọn dịch hoặc dán SRT rồi lưu. MP4 cũ không còn khả dụng, cần xuất lại. Nếu nhận dạng lỗi hoặc đang chọn nguồn, có thể hủy để giữ bản cũ.

Trong trang duyệt, bật **Thêm phụ đề**, phát video hoặc bấm vào một dòng phụ đề để xem bản dịch tiếng Việt ngay tại đoạn đó. Phụ đề trên bản xem trước và MP4 có nền đen 60%. Với MP4 cũ chưa có nền, bấm **Xuất lại với nền phụ đề** một lần thay vì **Tải MP4**. Kéo thanh **Vị trí phụ đề** bên dưới video để chỉnh vị trí; giá trị càng lớn thì chữ càng lên cao. Bấm **Lưu** để giữ vị trí theo từng video, hoặc **Xuất & tải MP4** để tự lưu và xuất MP4. Nếu MP4 đã xuất trước đó, hãy xuất lại để áp dụng vị trí mới. File SRT không lưu vị trí hay nền chữ.

Chọn **Cách dịch** ngay cạnh nút **Dịch tất cả** trong trình chỉnh sửa:

- **Dịch riêng từng câu** (mặc định): TranslateGemma nhận kèm 3 câu gốc ngay trước cùng bản dịch của chúng, nhưng chỉ dịch câu hiện tại. Câu chỉ có 1–2 chữ Hán (ví dụ 哎, 得) dịch riêng; nếu model chép lại câu trước hoặc trả nhiều dòng, ứng dụng dịch lại câu đó không kèm ngữ cảnh.
- **Dịch chung cả đoạn**: gửi các câu kèm thời gian theo khối 40 câu (video ngắn thường chỉ một lần gọi) để model dịch theo toàn bộ hội thoại, cách xưng hô và thuật ngữ thống nhất hơn. Khối sau nhận kèm 5 câu đã dịch ngay trước. Câu nào model bỏ sót, còn chữ Hán hoặc khối nào lỗi thì được dịch riêng lại. Các dòng OCR trùng vẫn được gộp trước khi gửi; model chỉ dịch, không tự gộp hay đổi thời gian.

Từ địa phương hoặc tiếng lóng (ví dụ 粉 = bún) nên thêm vào bảng thuật ngữ để dịch đúng và nhất quán. Dấu ngoặc kép model tự thêm (khi câu gốc không có) được bỏ đi.

### Bộ từ địa phương cho phụ đề đã dịch

Vào **Cài đặt → Bộ từ địa phương** để tạo, sửa hoặc xóa các bộ từ. Ba bộ **Tiếng Huế**, **Miền Nam** và **Miền Bắc** được tạo sẵn một lần khi cập nhật cơ sở dữ liệu; có thể sửa các quy tắc cho phù hợp. Mỗi quy tắc là một từ hoặc cụm từ gốc và từ thay thế; nhập nhiều dòng riêng nếu nhiều từ cùng đổi thành một từ.

Sau khi dịch xong, mở video, chọn bộ ở **Ngôn ngữ địa phương** và bấm **Áp dụng bộ từ**. Các từ khớp nguyên vẹn, không phân biệt hoa thường; cụm dài được ưu tiên và kết quả không bị thay tiếp trong cùng lần áp dụng. Kiểm tra ngữ cảnh rồi bấm **Lưu** (hoặc xuất video để tự lưu). Việc chuyển đổi sửa bản dịch hiện tại, gồm cả các dòng bị loại; SRT, MP4 và lồng tiếng sau đó dùng bản đã sửa. MP4 đã xuất cần tạo lại. Các bộ từ là gợi ý thay thế chữ, không tự hiểu ngữ cảnh hay tự áp dụng cho dòng dịch lại.

Nếu một dòng còn chữ Hán hoặc bản dịch chưa ổn, bấm **Dịch lại** cạnh dòng đó. Ứng dụng dùng câu gốc, bảng thuật ngữ hiện tại và các dòng ngay trước, chỉ cập nhật ô tiếng Việt của dòng được chọn. Kiểm tra rồi bấm **Lưu**; các nút xuất video cũng tự lưu. TranslateGemma tự thử lại với yêu cầu không giữ chữ Hán nếu lần dịch đầu còn sót; nếu vẫn chưa dịch được, ứng dụng đánh dấu dòng để bạn sửa.

## Lồng tiếng Việt và chọn giọng

Chọn **Phụ đề**, **Lồng tiếng** và **Logo** độc lập. Bấm **Xuất & tải MP4** lần đầu để tự lưu bản nháp và ghép các mục đã chọn vào một tệp. Giữ trang mở để tự tải khi hoàn tất. Nếu bản đã xuất còn trên máy chủ và khớp với lựa chọn hiện tại, nút chính chuyển thành **Tải MP4** kể cả khi mở lại trang. Nút này tải ngay, không ghép video hay tạo giọng lại. Khi chỉnh sửa, bấm **Xuất lại & tải MP4** để áp dụng thay đổi. Liên kết **(bản đã xuất)** tải bản cũ nếu còn; lưu thay đổi có thể xóa bản cũ. Biểu tượng đồng hồ cạnh tiêu đề mở **Chi tiết và lịch sử**, nơi có liên kết tới bản có và không có lồng tiếng gần nhất nếu còn.

- Muốn nghe trước khi tải, bật **Lồng tiếng**, chọn giọng và bấm **Tạo lồng tiếng**. Ứng dụng lưu bản nháp và tạo MP4 theo các mục đã chọn nhưng không tự tải. VieNeu Cloud tính phí các câu chưa có trong bộ nhớ đệm. Khi hoàn tất, bấm **Nghe thử** rồi **Tải MP4** để tải ngay bản vừa tạo. Khi đổi lớp xuất, ứng dụng ghép lại video và dùng lại các câu đã tạo với cùng giọng.
- Bỏ chọn **Lồng tiếng** để giữ âm thanh gốc, không tạo giọng. Bỏ chọn **Phụ đề** để không chèn chữ dịch và không che chữ gốc.
- Khi bật **Thêm lồng tiếng**, chọn **Giọng lồng tiếng** và **Âm thanh nền**:
  - **Tách nhạc nền, bỏ giọng gốc** (mặc định): Demucs (htdemucs, giấy phép MIT) tách nhạc nền và tiếng động khỏi giọng nói ngay tại máy, rồi đặt giọng Việt lên. Mỗi video chỉ tách một lần (lưu `background.wav`); trên M1, video 2 phút mất khoảng 1 phút. Lần đầu cần mạng để cài môi trường `uv` riêng và tải model (~81 MB vào `backend/data/models/demucs`). Nhạc có lời hát cũng bị bỏ phần hát. Nếu tách lỗi, ứng dụng tự dùng cách bên dưới và ghi chú trong khung lồng tiếng.
  - **Giữ âm thanh gốc, giảm khi có lời**: không cần model; giọng gốc vẫn nghe lẫn bên dưới.
  - **Tắt âm thanh gốc**: chỉ còn giọng Việt.

  **Âm lượng nền khi có lời** (mặc định 25%) áp dụng cho hai cách đầu; âm nền giảm/tăng mượt trong 0,15 giây quanh mỗi câu và trở lại 100% khi không có lời.

VieNeu-TTS v3 Turbo chạy tại máy bằng ONNX trên CPU. `./start.sh --models` cài `uv` nếu thiếu; nếu chạy thủ công, cài `uv` và bảo đảm có trong `PATH`. Lần lồng tiếng đầu cần mạng để cài môi trường Python 3.12 riêng và tải model vào `backend/data/models/vieneu`; không tải nội dung video hoặc lời dịch lên dịch vụ TTS. Câu đọc bắt đầu tại mốc phụ đề ở tốc độ tự nhiên. Câu dài hơn khoảng trống tới câu sau không bị cắt hay báo lỗi mà được **nói đè** (hai giọng cộng vào nhau). Sau khi xuất, bảng phụ đề báo những dòng bị đè (giọng đọc bao lâu, khung bao lâu). Mỗi dòng có ô **Tốc độ đọc** (1–3x) và nút **Tăng tốc vừa khung** điền sẵn tốc độ cần thiết. Khi thấy **Bản lồng tiếng chưa cập nhật**, bật **Thêm lồng tiếng** rồi bấm **Xuất & tải MP4**. Sau khi có bản lồng tiếng, bấm **Nghe bản lồng tiếng** dưới video để nghe thử ngay trong trang. Giọng đã tạo được lưu trong `dub_cache` của video theo giọng và câu, nên chỉ đổi tốc độ thì xuất lại không chạy TTS lần nữa; sửa câu hoặc đổi giọng thì chỉ tạo giọng cho câu đó.

Nếu cột **Tiếng Việt** còn chữ Hán, ứng dụng báo số dòng trước khi chạy model. Sửa các dòng đó rồi xuất lại; có thể để trống nếu không cần đọc. Dòng chỉ có dấu câu hoặc biểu tượng (ví dụ `…` hoặc `🎵`) không tạo lời đọc.

## So sánh lời thoại với chữ trên video (macOS và Windows)

Khi tải video mới, chọn **Nhận dạng lời thoại (ASR)**, **Đọc chữ phụ đề trên video (OCR)** hoặc **Lấy cả hai để so sánh và chọn nguồn**. Nếu lấy cả hai, chọn bản tiếng Trung rồi bấm **Dùng bản đã chọn** để mở bảng phụ đề mà chưa dịch.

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

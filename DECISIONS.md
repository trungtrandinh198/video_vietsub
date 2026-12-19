# Quyết định ngoài đặc tả

- `GET /jobs/{id}/download?type=srt` sinh SRT trực tiếp từ DB, nên tải được ngay ở trạng thái `review` và luôn khớp bản đã sửa (SPEC chỉ nói "404 nếu chưa có").
- `PUT /segments` nhận cả `zh` từ client (để sau này có thể tách/gộp dòng); giao diện hiện chỉ cho sửa `vi`.
- `failed_step` lấy từ trạng thái đang chạy lúc lỗi; retry của `rendering` đi về `render_queued`, các bước còn lại về `queued`.
- Bảng thuật ngữ áp dụng khi dịch (lần chạy sau); không tự dịch lại bản đã có.
- Backend phục vụ luôn `frontend/dist` (có fallback `index.html`), nên chạy thật chỉ cần một cổng 8000.
- Font mặc định `Arial`; trên Linux không có Arial thì libass tự thay font khác. Đổi bằng `FONT_NAME` nếu dấu tiếng Việt bị lỗi hiển thị.
- `ASR_BACKEND=funasr` chạy trong tiến trình con để trả VRAM sau khi xong.
- MySQL là cơ sở dữ liệu mặc định qua SQLAlchemy/PyMySQL; test ghi đè `DATABASE_URL` để dùng SQLite tạm. Bảng được tạo tự động, nhưng dữ liệu từ SQLite cũ không tự chuyển sang MySQL.
- Trên macOS Apple Silicon, `./start.sh --models` dùng Whisper Small đa ngôn ngữ và TranslateGemma 4B Q4_K_M để chạy model thật mà không cần PyTorch. Hai file model được lưu trong dự án. Chế độ này chỉ ghi đè cấu hình model trong phiên chạy.

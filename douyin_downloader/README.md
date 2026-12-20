# Thử tải video Douyin

Công cụ thử nghiệm độc lập, chưa tích hợp vào website. Chỉ tải nội dung bạn có quyền sử dụng.

Yêu cầu Python 3.11+ và Google Chrome. Tại thư mục dự án:

```bash
python3 -m venv douyin_downloader/.venv
douyin_downloader/.venv/bin/pip install -r douyin_downloader/requirements.txt
douyin_downloader/.venv/bin/python douyin_downloader/download.py "https://www.douyin.com/jingxuan?modal_id=7711172615209110847"
```

Trên Windows, thay `douyin_downloader/.venv/bin/` bằng `douyin_downloader\.venv\Scripts\`.

Chrome mở một phiên mới, không đọc cookie hay hồ sơ Chrome hiện tại. Nếu Douyin yêu cầu đăng nhập,
hãy tự đăng nhập trong cửa sổ đó. Phát đúng video muốn tải, quay lại terminal và nhấn Enter.
File được lưu vào `douyin_downloader/downloads/`, không ghi đè file đã có. Phiên đăng nhập sẽ bị
xóa khi cửa sổ đóng.

Hỗ trợ link video Douyin, link rút gọn `v.douyin.com`, link `rednote.com/discovery/item/ID`
và nội dung chia sẻ có đúng một link. Giới hạn 512 MB. Nếu không xác định được đúng ID video
hoặc nền tảng chặn truy cập, công cụ sẽ báo lỗi thay vì lưu nhầm. URL và giao diện của các nền tảng
có thể thay đổi, nên không đảm bảo mọi video đều tải được.

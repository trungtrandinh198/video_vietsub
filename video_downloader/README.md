# Thử tải video Douyin, RedNote, TikTok và Facebook Reels

Backend gọi `video_downloader/download.py` để tải video. Bạn cũng có thể chạy trực tiếp bằng dòng lệnh. Chỉ tải nội dung bạn có quyền sử dụng.

Yêu cầu Python 3.11+ và Google Chrome. Tại thư mục dự án:

```bash
python3 -m venv video_downloader/.venv
video_downloader/.venv/bin/pip install -r video_downloader/requirements.txt
video_downloader/.venv/bin/python video_downloader/download.py "https://www.douyin.com/jingxuan?modal_id=7711172615209110847"
video_downloader/.venv/bin/python video_downloader/download.py --auto "http://xhslink.com/o/1U79pZKzmf1"
video_downloader/.venv/bin/python video_downloader/download.py --auto "https://vt.tiktok.com/ZSGvcTg9A/"
video_downloader/.venv/bin/python video_downloader/download.py --auto "https://www.facebook.com/share/r/1E3RMermGC/?mibextid=wwXIfr"
```

Trên Windows, thay `video_downloader/.venv/bin/` bằng `video_downloader\.venv\Scripts\`.

`--auto` chạy Chrome ẩn và không chờ nhấn Enter. Bỏ tùy chọn này để mở cửa sổ Chrome.
Chrome mở một phiên mới, không đọc cookie hay hồ sơ Chrome hiện tại. Nếu Douyin yêu cầu đăng nhập,
hãy tự đăng nhập trong cửa sổ đó. Phát đúng video muốn tải, quay lại terminal và nhấn Enter.
File được lưu vào `video_downloader/downloads/`, không ghi đè file đã có. Phiên đăng nhập sẽ bị
xóa khi cửa sổ đóng.

Với TikTok, công cụ ưu tiên dùng luồng MP4 Chrome đã nhận khi phát đúng video.
Nếu sau 10 giây chưa nhận được luồng này, công cụ thử các nguồn trực tiếp của bài.

Hỗ trợ link video Douyin, link rút gọn `v.douyin.com` và `xhslink.com/o/…` (tự chuyển sang HTTPS),
link `/discovery/item/ID` trên `rednote.com` hoặc `xiaohongshu.com`,
link TikTok `/@username/video/ID`, `vt.tiktok.com`, `vm.tiktok.com`,
link Facebook Reels công khai `/share/r/…` hoặc `/reel/ID` (ưu tiên HD, sau đó SD)
và nội dung chia sẻ có đúng một link. Giới hạn 512 MB. Nếu không xác định được đúng ID video
hoặc nền tảng chặn truy cập, công cụ sẽ báo lỗi thay vì lưu nhầm. URL và giao diện của các nền tảng
có thể thay đổi, nên không đảm bảo mọi video đều tải được.

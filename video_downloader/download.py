import argparse
import base64
import http.client
import os
import re
import signal
import sys
import tempfile
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

MAX_BYTES = 512 * 1024 * 1024
DOWNLOAD_DIR = Path(__file__).resolve().parent / "downloads"
REDNOTE_HOSTS = {"rednote.com", "www.rednote.com", "xiaohongshu.com", "www.xiaohongshu.com"}
TIKTOK_HOSTS = {"www.tiktok.com", "tiktok.com"}
TIKTOK_SHORT_HOSTS = {"vt.tiktok.com", "vm.tiktok.com"}
FACEBOOK_HOSTS = {"facebook.com", "www.facebook.com", "web.facebook.com", "m.facebook.com"}


class DownloadError(Exception):
    pass


def extract_link(text: str) -> str:
    links = re.findall(r"https?://[^\s<>\"'，。！？、）】]+", text)
    if len(links) != 1:
        raise DownloadError("Hãy dán nội dung có đúng một link video.")
    return links[0].rstrip(".,;!?)]}")


def checked_parts(url: str, hosts: set[str]):
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or parts.hostname not in hosts
        or parts.username is not None
        or parts.password is not None
        or parts.port not in (None, 443)
    ):
        raise DownloadError("Link không thuộc nền tảng được hỗ trợ.")
    return parts


def video_id(url: str) -> str:
    parts = checked_parts(url, {"douyin.com", "www.douyin.com"})
    match = re.fullmatch(r"/video/([0-9]+)/?", parts.path)
    if match:
        return match.group(1)
    ids = parse_qs(parts.query).get("modal_id", [])
    if parts.path.rstrip("/") == "/jingxuan" and len(ids) == 1 and re.fullmatch(r"[0-9]+", ids[0]):
        return ids[0]
    raise DownloadError("Cần link /video/ID hoặc /jingxuan?modal_id=ID.")


def rednote_id(url: str) -> str:
    parts = checked_parts(url, REDNOTE_HOSTS)
    match = re.fullmatch(r"/discovery/item/([0-9a-f]{24})/?", parts.path)
    if not match:
        raise DownloadError("Cần link RedNote dạng /discovery/item/ID.")
    return match.group(1)


def tiktok_id(url: str) -> str:
    parts = checked_parts(url, TIKTOK_HOSTS)
    match = re.fullmatch(r"/@[A-Za-z0-9_.-]+/video/([0-9]+)/?", parts.path)
    if not match:
        raise DownloadError("Cần link TikTok dạng /@username/video/ID.")
    return match.group(1)


def facebook_id(url: str) -> str:
    parts = checked_parts(url, FACEBOOK_HOSTS)
    match = re.fullmatch(r"/reel/([0-9]+)/?", parts.path)
    if not match:
        raise DownloadError("Cần link Facebook Reel dạng /reel/ID.")
    return match.group(1)


ID_PARSERS = {"douyin": video_id, "rednote": rednote_id, "tiktok": tiktok_id, "facebook": facebook_id}


def redirect_location(host: str, path: str, query: str) -> str:
    connection = http.client.HTTPSConnection(host, timeout=15)
    try:
        target = path + ("?" + query if query else "")
        connection.request("GET", target, headers={"User-Agent": "Mozilla/5.0"})
        response = connection.getresponse()
        location = response.getheader("Location")
        if response.status not in (301, 302, 303, 307, 308) or not location:
            raise DownloadError("Không lấy được đích của link rút gọn.")
        return location
    finally:
        connection.close()


def resolve_link(text: str) -> tuple[str, str, str]:
    url = extract_link(text)
    parts = urlsplit(url)
    host = parts.hostname
    if host in FACEBOOK_HOSTS:
        for _ in range(3):
            parts = checked_parts(url, FACEBOOK_HOSTS)
            if not re.fullmatch(r"/share/r/[A-Za-z0-9_-]+/?", parts.path):
                break
            url = redirect_location(parts.netloc, parts.path, parts.query)
        return "facebook", facebook_id(url), url
    if host and (host in ("v.douyin.com", "xhslink.com") or host in TIKTOK_SHORT_HOSTS):
        is_rednote = host == "xhslink.com"
        if is_rednote and parts.scheme == "http":
            url = parts._replace(scheme="https").geturl()
        checked_parts(url, {host})
        pattern = r"/o/[A-Za-z0-9_-]+/?" if is_rednote else r"/[A-Za-z0-9_-]+/?"
        if not re.fullmatch(pattern, parts.path):
            raise DownloadError("Link rút gọn không hợp lệ.")
        location = redirect_location(host, parts.path, parts.query)
        if is_rednote:
            return "rednote", rednote_id(location), location
        if host in TIKTOK_SHORT_HOSTS:
            return "tiktok", tiktok_id(location), location
        destination = checked_parts(location, {"www.iesdouyin.com", "www.douyin.com", "douyin.com"})
        match = re.fullmatch(r"/(?:share/)?video/([0-9]+)/?", destination.path)
        if not match:
            raise DownloadError("Link rút gọn không dẫn đến video Douyin được hỗ trợ.")
        identifier = match.group(1)
        return "douyin", identifier, f"https://www.douyin.com/jingxuan?modal_id={identifier}"
    if parts.hostname in {"douyin.com", "www.douyin.com"}:
        return "douyin", video_id(url), url
    if parts.hostname in REDNOTE_HOSTS:
        return "rednote", rednote_id(url), url
    if host in TIKTOK_HOSTS:
        return "tiktok", tiktok_id(url), url
    raise DownloadError("Chỉ hỗ trợ link Douyin, RedNote, TikTok hoặc Facebook Reels.")


def capture_tiktok_playback(page, expected_id: str) -> None:
    # TikTok may serve the player once but reject a second fetch of the same MP4.
    page.add_init_script(
        """(({expectedId, maxBytes}) => {
          if (window !== window.top || !['www.tiktok.com', 'tiktok.com'].includes(location.hostname)) return;
          const original = window.fetch;
          window.fetch = async function(...args) {
            const response = await original.apply(this, args);
            if (window.__tiktokPlayback || response.status !== 200
                || !response.headers.get('content-type')?.startsWith('video/mp4')) return response;
            const size = Number(response.headers.get('content-length'));
            if (!(size > 0 && size <= maxBytes)) return response;
            const data = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
            if (!data) return response;
            let item;
            try {
              item = JSON.parse(data.textContent).__DEFAULT_SCOPE__?.['webapp.video-detail']?.itemInfo?.itemStruct;
            } catch { return response; }
            if (item?.id === expectedId && (item.video?.playAddr === response.url
                || item.video?.bitrateInfo?.some(s => s.PlayAddr?.UrlList?.includes(response.url)))) {
              window.__tiktokPlayback = response.clone();
            }
            return response;
          };
        })""" + f"({{expectedId: '{expected_id}', maxBytes: {MAX_BYTES}}})"
    )


def save_video(page, expected_id: str, output: Path, platform: str = "douyin") -> int:
    page_id = ID_PARSERS[platform](page.url)
    if page_id != expected_id:
        raise DownloadError("Trang đã chuyển sang video khác; hãy mở lại link cần tải.")
    key = "__douyin_download_" + uuid.uuid4().hex
    metadata = page.evaluate(
        """async ({key, maxBytes, expectedId, platform}) => {
          const sources = [];
          if (platform === 'facebook') {
            const sd = [];
            for (const script of document.querySelectorAll('script[type="application/json"]')) {
              if (!script.textContent.includes('browser_native_')) continue;
              let root;
              try { root = JSON.parse(script.textContent); }
              catch { continue; }
              const pending = [root];
              while (pending.length) {
                const item = pending.pop();
                if (!item || typeof item !== 'object') continue;
                if (item.id === expectedId) {
                  for (const [raw, list] of [[item.browser_native_hd_url, sources], [item.browser_native_sd_url, sd]]) {
                    if (typeof raw !== 'string' || !URL.canParse(raw)) continue;
                    const url = new URL(raw);
                    if (url.protocol === 'https:' && url.hostname.endsWith('.fbcdn.net')) list.push(url.href);
                  }
                }
                pending.push(...Object.values(item));
              }
            }
            sources.push(...sd);
          }
          if (platform === 'tiktok') {
            const data = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
            let item;
            try {
              item = JSON.parse(data?.textContent || '{}').__DEFAULT_SCOPE__?.['webapp.video-detail']
                ?.itemInfo?.itemStruct;
            } catch { return {error: 'Không đọc được dữ liệu video TikTok.'}; }
            if (item?.id !== expectedId || !item.video) {
              return {error: 'Không tìm thấy video TikTok đúng ID trên trang.'};
            }
            const loaded = new Set(performance.getEntriesByType('resource').map(entry => entry.name));
            const urls = (item.video.bitrateInfo || []).flatMap(stream => stream.PlayAddr?.UrlList || []);
            urls.push(item.video.playAddr, item.video.downloadAddr);
            for (const url of new Set(urls)) {
              if (typeof url !== 'string' || !url.startsWith('https://')) continue;
              if (loaded.has(url)) sources.unshift(url);
              else sources.push(url);
            }
          }
          if (platform === 'rednote') {
            const note = window.__INITIAL_STATE__?.note?.noteDetailMap?.[expectedId]?.note;
            if (!note || note.noteId !== expectedId) {
              return {error: 'Không tìm thấy bài RedNote đúng ID; có thể cần đăng nhập hoặc xác minh.'};
            }
            if (note.type !== 'video') return {error: 'Bài RedNote này không phải video.'};
            const streams = note.video?.media?.stream;
            for (const stream of [...(streams?.h264 || []), ...(streams?.h265 || [])]) {
              for (const raw of [stream.masterUrl, ...(stream.backupUrls || [])]) {
                if (typeof raw !== 'string') continue;
                let url;
                try { url = new URL(raw); } catch { continue; }
                if (url.protocol === 'http:' && (url.hostname.endsWith('.rednotecdn.com')
                    || url.hostname.endsWith('.xhscdn.com'))) url.protocol = 'https:';
                if (url.protocol === 'https:') sources.push(url.href);
              }
            }
          }
          const data = platform === 'douyin' && document.getElementById('RENDER_DATA');
          if (data?.textContent) {
            let root;
            try { root = JSON.parse(decodeURIComponent(data.textContent)); }
            catch { return {error: 'Không đọc được dữ liệu video của Douyin.'}; }
            const pending = [root];
            while (pending.length) {
              const item = pending.pop();
              if (!item || typeof item !== 'object') continue;
              if (item.awemeId === expectedId && Array.isArray(item.video?.playAddr)) {
                for (const address of item.video.playAddr) {
                  if (typeof address?.src === 'string' && address.src.startsWith('https://')) {
                    sources.push(address.src);
                  }
                }
                break;
              }
              for (const value of Object.values(item)) {
                if (value && typeof value === 'object') pending.push(value);
              }
            }
          }
          const video = platform === 'douyin' && [...document.querySelectorAll('video')].find(v =>
            (v.closest('[data-e2e-vid]')?.getAttribute('data-e2e-vid') === expectedId
              || v.closest('[data-e2e="player-container"]')?.classList.contains('video_' + expectedId))
              && v.currentSrc.startsWith('https://'));
          if (video) sources.push(video.currentSrc);
          if (!sources.length) return {error: 'Không tìm thấy nguồn video đúng ID trên trang.'};
          const controller = new AbortController();
          setTimeout(() => controller.abort(), 600000);
          let response;
          const playback = platform === 'tiktok' && window.__tiktokPlayback;
          if (playback && sources.includes(playback.url)) response = playback;
          for (const source of sources) {
            if (response) break;
            try {
              const candidate = await fetch(source, {signal: controller.signal});
              if (candidate.status === 200 && candidate.body) {
                response = candidate;
                break;
              }
              await candidate.body?.cancel();
            } catch (error) {
              if (controller.signal.aborted) throw error;
            }
          }
          if (!response) return {error: 'Không truy cập được các nguồn video có sẵn.'};
          const type = (response.headers.get('content-type') || '').split(';')[0].trim();
          if (type !== 'video/mp4' && type !== 'application/octet-stream') {
            return {error: `Định dạng phản hồi không được hỗ trợ: ${type || 'không rõ'}.`};
          }
          const size = Number(response.headers.get('content-length')) || null;
          if (size !== null && size > maxBytes) {
            return {error: 'Video vượt giới hạn 512 MB.'};
          }
          window[key] = response.body.getReader();
          return {size};
        }""",
        {"key": key, "maxBytes": MAX_BYTES, "expectedId": expected_id, "platform": platform},
    )
    if "error" in metadata:
        raise DownloadError(metadata["error"])
    output.parent.mkdir(parents=True, exist_ok=True)
    temp_path = None
    size = 0
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".part", delete=False) as file:
            temp_path = Path(file.name)
            while True:
                encoded = page.evaluate(
                    """async key => {
                      const {value, done} = await window[key].read();
                      if (done) return null;
                      let text = '';
                      for (let i = 0; i < value.length; i += 32768) {
                        text += String.fromCharCode(...value.subarray(i, i + 32768));
                      }
                      return btoa(text);
                    }""",
                    key,
                )
                if encoded is None:
                    break
                chunk = base64.b64decode(encoded, validate=True)
                size += len(chunk)
                if size > MAX_BYTES:
                    raise DownloadError("Video vượt giới hạn 512 MB.")
                file.write(chunk)
        if metadata["size"] is not None and size != metadata["size"]:
            raise DownloadError("Video tải chưa đầy đủ.")
        with temp_path.open("rb") as file:
            header = file.read(12)
        if len(header) < 12 or header[4:8] != b"ftyp":
            raise DownloadError("Dữ liệu nhận được không phải file MP4 hợp lệ.")
        page_id = ID_PARSERS[platform](page.url)
        if page_id != expected_id:
            raise DownloadError("Trang đã chuyển sang video khác trong khi tải.")
        try:
            os.link(temp_path, output)
        except FileExistsError as exc:
            raise DownloadError(f"File đã tồn tại: {output}") from exc
        return size
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Tải video Douyin, RedNote, TikTok hoặc Facebook Reels bằng Chrome.")
    parser.add_argument("url", help="Link hoặc nội dung chia sẻ video")
    parser.add_argument("--auto", action="store_true", help="Không chờ xác nhận; dùng khi video tự phát.")
    parser.add_argument("--output-dir", type=Path, default=DOWNLOAD_DIR, help="Thư mục lưu video.")
    parser.add_argument("--reuse-existing", action="store_true", help="Dùng lại video đã tải trước đó.")
    args = parser.parse_args()
    try:
        platform, expected_id, url = resolve_link(args.url)
        name = expected_id if platform == "douyin" else f"{platform}_{expected_id}"
        output = args.output_dir / f"{name}.mp4"
        if output.exists() or output.is_symlink():
            if args.reuse_existing and not output.is_symlink() and output.is_file():
                with output.open("rb") as file:
                    header = file.read(12)
                if len(header) < 12 or header[4:8] != b"ftyp" or output.stat().st_size > MAX_BYTES:
                    raise DownloadError("Video đã lưu không phải MP4 hợp lệ hoặc vượt giới hạn 512 MB.")
                print(f"VIDEO_ID:{name}")
                return 0
            raise DownloadError(f"File đã tồn tại: {output}")
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=args.auto)
            page = browser.new_page()
            try:
                if platform == "tiktok":
                    capture_tiktok_playback(page, expected_id)
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                print("Chrome đã mở. Đang tìm video.")
                parts = urlsplit(page.url)
                if platform == "rednote" and parts.hostname in {"rednote.com", "www.rednote.com"} \
                        and parts.path.startswith("/website-login"):
                    raise DownloadError("RedNote chuyển tới trang đăng nhập; không thể tải video ẩn danh.")
                page_id = ID_PARSERS[platform](page.url)
                if page_id != expected_id:
                    raise DownloadError("Trang đã chuyển sang video khác; hãy mở lại link cần tải.")
                if not args.auto:
                    print("Nếu cần, hãy đăng nhập và phát video bạn muốn tải.")
                    input("Khi đúng video đang phát, quay lại đây và nhấn Enter: ")
                page.wait_for_function(
                    """({expectedId, platform}) => {
                      if (platform === 'facebook') {
                        return [...document.querySelectorAll('script[type="application/json"]')]
                          .some(s => s.textContent.includes(expectedId) && s.textContent.includes('browser_native_'));
                      }
                      if (platform === 'tiktok') {
                        return !!document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__')?.textContent;
                      }
                      if (platform === 'rednote') {
                        const note = window.__INITIAL_STATE__?.note?.noteDetailMap?.[expectedId]?.note;
                        if (!note) return false;
                        const streams = note.video?.media?.stream;
                        return note.type !== 'video' || [...(streams?.h264 || []), ...(streams?.h265 || [])]
                          .some(s => s.masterUrl || s.backupUrls?.length);
                      }
                      const data = document.getElementById('RENDER_DATA')?.textContent;
                      if (data) {
                        try {
                          const pending = [JSON.parse(decodeURIComponent(data))];
                          while (pending.length) {
                            const item = pending.pop();
                            if (!item || typeof item !== 'object') continue;
                            if (item.awemeId === expectedId && item.video?.playAddr?.length) return true;
                            for (const value of Object.values(item)) {
                              if (value && typeof value === 'object') pending.push(value);
                            }
                          }
                        } catch { return false; }
                      }
                      return [...document.querySelectorAll('video')].some(v =>
                        (v.closest('[data-e2e-vid]')?.getAttribute('data-e2e-vid') === expectedId
                          || v.closest('[data-e2e="player-container"]')?.classList.contains('video_' + expectedId))
                          && v.currentSrc.startsWith('https://'));
                    }""",
                    arg={"expectedId": expected_id, "platform": platform},
                    timeout=60000,
                )
                if platform == "tiktok":
                    try:
                        page.wait_for_function("() => !!window.__tiktokPlayback", timeout=10000)
                    except PlaywrightTimeoutError:
                        print("Chưa nhận được luồng phát TikTok, đang thử các nguồn trực tiếp.")
                print("Đang tải video...")
                size = save_video(page, expected_id, output, platform)
                print(f"Đã lưu: {output} ({size:,} byte)")
                print(f"VIDEO_ID:{name}")
            finally:
                browser.close()
        return 0
    except DownloadError as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
    except PlaywrightTimeoutError:
        print("Lỗi: Không tìm thấy video trong thời gian chờ; nền tảng có thể yêu cầu đăng nhập.", file=sys.stderr)
    except PlaywrightError as exc:
        if "Execution context was destroyed" in str(exc):
            print("Lỗi: Trang đã tải lại khi đang tải video. Nền tảng có thể không cho truy cập ẩn danh.",
                  file=sys.stderr)
        else:
            print("Lỗi: Trình duyệt hoặc kết nối video bị gián đoạn. Hãy thử lại.", file=sys.stderr)
    except (OSError, EOFError, ValueError, http.client.HTTPException) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
    except KeyboardInterrupt:
        print("Lỗi: Đã dừng tải video.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    def stop_on_terminate(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop_on_terminate)
    raise SystemExit(main())

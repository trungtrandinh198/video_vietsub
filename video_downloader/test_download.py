import io
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from download import DownloadError, capture_tiktok_playback, main, rednote_id, resolve_link, save_video, video_id
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright


class DownloadTests(unittest.TestCase):
    def test_facebook_share_checks_each_redirect(self):
        link = "https://www.facebook.com/share/r/1E3RMermGC/?mibextid=wwXIfr"
        target = "https://web.facebook.com/reel/1823863208928576/"
        with patch("download.http.client.HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 302
            response.getheader.side_effect = [
                "https://web.facebook.com/share/r/1E3RMermGC/", target,
                "https://www.facebook.com.example.org/share/r/abc/",
            ]
            self.assertEqual(resolve_link(link), ("facebook", "1823863208928576", target))
            with self.assertRaises(DownloadError):
                resolve_link(link)
            self.assertEqual(factory.call_count, 3)

    def test_facebook_prefers_matching_hd_and_falls_back_to_sd(self):
        html = """
          <script type="application/json">[
            {"id":"123","browser_native_sd_url":"https://video.fbcdn.net/sd",
                        "browser_native_hd_url":"https://video.fbcdn.net/hd"},
            {"id":"456","browser_native_hd_url":"https://video.fbcdn.net/other"}
          ]</script>
          <script>
            window.fetch = async url => {
              const quality = url.endsWith('/hd') ? 2 : url.endsWith('/sd') ? 1 : 0;
              if (quality === 2 && window.failHD) return new Response(null, {status: 403});
              return new Response(new Uint8Array([0,0,0,12,102,116,121,112,0,0,0,quality]),
                {headers: {'content-type': 'video/mp4'}});
            };
          </script>
        """
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page()
                page.route("https://web.facebook.com/**", lambda route: route.fulfill(body=html, content_type="text/html"))
                page.goto("https://web.facebook.com/reel/123/")
                for quality in (2, 1):
                    output = Path(directory) / f"{quality}.mp4"
                    save_video(page, "123", output, "facebook")
                    self.assertEqual(output.read_bytes()[-1], quality)
                    page.evaluate("window.failHD = true")
            finally:
                browser.close()

    def test_tiktok_short_link_checks_destination(self):
        target = "https://www.tiktok.com/@user.name/video/123?share=1"
        expected = ("tiktok", "123", target)
        self.assertEqual(resolve_link(target), expected)
        with patch("download.http.client.HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 301
            response.getheader.return_value = target
            self.assertEqual(resolve_link("https://vt.tiktok.com/ZSGvcTg9A/"), expected)
            response.getheader.return_value = target.replace("tiktok.com", "tiktok.com.example.org")
            with self.assertRaises(DownloadError):
                resolve_link("https://vm.tiktok.com/abc/")

    def test_tiktok_reuses_only_the_matching_playback_response(self):
        html = """
          <script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">
            {"__DEFAULT_SCOPE__":{"webapp.video-detail":{"itemInfo":{"itemStruct":{
              "id":"123","video":{"bitrateInfo":[{"PlayAddr":{"UrlList":["https://www.tiktok.com/movie"]}}]}
            }}}}}
          </script>
        """
        data = b"\x00\x00\x00\x0cftyp\x00\x00\x00\x01"
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page()
                capture_tiktok_playback(page, "123")
                page.route("**/video/123", lambda route: route.fulfill(body=html, content_type="text/html"))
                page.route("**/intro", lambda route: route.fulfill(body=data[:-1] + b"2", content_type="video/mp4"))
                page.route("**/movie", lambda route: route.fulfill(status=403))
                page.route("**/movie", lambda route: route.fulfill(body=data, content_type="video/mp4"), times=1)
                page.goto("https://www.tiktok.com/@user/video/123")
                page.evaluate("""async () => {
                  for (const path of ['/intro', '/movie']) await (await fetch(path)).arrayBuffer();
                }""")
                output = Path(directory) / "movie.mp4"
                save_video(page, "123", output, "tiktok")
                self.assertEqual(output.read_bytes(), data)
            finally:
                browser.close()

    def test_tiktok_uses_stream_from_matching_post(self):
        html = """
          <script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">
            {"__DEFAULT_SCOPE__":{"webapp.video-detail":{"itemInfo":{"itemStruct":{
              "id":"123","video":{"bitrateInfo":[{"PlayAddr":{"UrlList":["https://media.example/123"]}}]}
            }}}}}
          </script>
          <script>
            window.fetch = async url => url === 'https://media.example/123'
              ? new Response(new Uint8Array([0,0,0,12,102,116,121,112,0,0,0,0]),
                  {headers: {'content-type': 'video/mp4'}})
              : new Response(null, {status: 403});
          </script>
        """
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page()
                page.route("https://www.tiktok.com/**", lambda route: route.fulfill(body=html, content_type="text/html"))
                page.goto("https://www.tiktok.com/@user/video/123")
                self.assertEqual(save_video(page, "123", Path(directory) / "video.mp4", "tiktok"), 12)
                page.goto("https://www.tiktok.com/@user/video/456")
                with self.assertRaisesRegex(DownloadError, "đúng ID"):
                    save_video(page, "456", Path(directory) / "wrong.mp4", "tiktok")
            finally:
                browser.close()

    def test_rednote_short_link_preserves_share_query_and_checks_destination(self):
        note_id = "6b1e257b0000000015026121"
        link = "http://xhslink.com/o/1U79pZKzmf1"
        target = f"https://www.xiaohongshu.com/discovery/item/{note_id}?a=1&b=2"
        with patch("download.http.client.HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = target
            self.assertEqual(resolve_link(f"Xem {link} nhé"), ("rednote", note_id, target))
            factory.assert_called_once_with("xhslink.com", timeout=15)
            response.getheader.return_value = target.replace("xiaohongshu.com", "xiaohongshu.com.example.org")
            with self.assertRaises(DownloadError):
                resolve_link(link)
            with self.assertRaises(DownloadError):
                resolve_link("https://xhslink.com/o/abc/extra")

    def test_rednote_uses_temporary_browser_session(self):
        rednote = "https://www.rednote.com/discovery/item/6aef35b5000000000602fb76"
        with tempfile.TemporaryDirectory() as directory, patch("download.sync_playwright") as playwright, \
                patch("download.save_video", return_value=12):
            browser = playwright.return_value.__enter__.return_value.chromium
            page = browser.launch.return_value.new_page.return_value
            page.url = rednote
            with patch("sys.argv", ["download.py", "--output-dir", directory, "--auto", rednote]):
                self.assertEqual(main(), 0)
            browser.launch.assert_called_once_with(channel="chrome", headless=True)
            browser.launch_persistent_context.assert_not_called()

    def test_rednote_reports_redirect_or_navigation_failure(self):
        rednote = "https://www.rednote.com/discovery/item/6aef35b5000000000602fb76"
        with tempfile.TemporaryDirectory() as directory, patch("download.sync_playwright") as playwright, \
                patch("sys.argv", ["download.py", "--output-dir", directory, "--auto", rednote]):
            browser = playwright.return_value.__enter__.return_value.chromium
            page = browser.launch.return_value.new_page.return_value
            page.url = "https://www.rednote.com/website-login/error"
            with redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(), 1)
            self.assertIn("không thể tải video ẩn danh", error.getvalue())
            page.url = rednote
            page.wait_for_function.side_effect = PlaywrightError("Execution context was destroyed")
            with redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(), 1)
            self.assertIn("Trang đã tải lại", error.getvalue())

    def test_reuse_existing_video_only_when_requested(self):
        with tempfile.TemporaryDirectory() as directory, patch("download.sync_playwright") as playwright:
            path = Path(directory) / "123.mp4"
            data = b"\x00\x00\x00\x0cftyp\x00\x00\x00\x00"
            path.write_bytes(data)
            url = "https://www.douyin.com/video/123"
            with patch("sys.argv", ["download.py", "--auto", "--output-dir", directory, url]):
                self.assertEqual(main(), 1)
            with patch("sys.argv", ["download.py", "--auto", "--output-dir", directory, "--reuse-existing", url]):
                self.assertEqual(main(), 0)
            self.assertEqual(path.read_bytes(), data)
            path.write_bytes(b"invalid")
            with patch("sys.argv", ["download.py", "--auto", "--output-dir", directory, "--reuse-existing", url]):
                self.assertEqual(main(), 1)
            playwright.assert_not_called()

    def test_video_id(self):
        self.assertEqual(video_id("https://www.douyin.com/jingxuan?modal_id=123"), "123")
        self.assertEqual(video_id("https://www.douyin.com/video/123"), "123")
        with self.assertRaises(DownloadError):
            video_id("https://www.douyin.com.example.com/video/123")
        with self.assertRaises(DownloadError):
            video_id("https://www.douyin.com/video/１２３")

    def test_share_and_rednote_links(self):
        rednote = "https://www.rednote.com/discovery/item/6aef35b5000000000602fb76"
        self.assertEqual(rednote_id(rednote), "6aef35b5000000000602fb76")
        douyin_text = (
            "xem ngay vidoe của tôi "
            "https://www.douyin.com/jingxuan?modal_id=7710434584214637850 , vidoe rất hay"
        )
        self.assertEqual(
            resolve_link(douyin_text),
            (
                "douyin",
                "7710434584214637850",
                "https://www.douyin.com/jingxuan?modal_id=7710434584214637850",
            ),
        )
        self.assertEqual(resolve_link(f"Xem {rednote} nhé")[:2], ("rednote", "6aef35b5000000000602fb76"))
        with self.assertRaises(DownloadError):
            resolve_link(f"{rednote} https://www.douyin.com/video/123")
        with self.assertRaises(DownloadError):
            resolve_link("https://www.rednote.com.example.com/discovery/item/6aef35b5000000000602fb76")

        with patch("download.http.client.HTTPSConnection") as factory:
            response = factory.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = "https://www.iesdouyin.com/share/video/123/?x=1"
            self.assertEqual(
                resolve_link("分享 https://v.douyin.com/--nSztgPV0I/ 06/17"),
                ("douyin", "123", "https://www.douyin.com/jingxuan?modal_id=123"),
            )
            response.getheader.return_value = "https://127.0.0.1/share/video/123"
            with self.assertRaises(DownloadError):
                resolve_link("https://v.douyin.com/abc/")
            factory.assert_called_with("v.douyin.com", timeout=15)

    def test_selects_target_not_recommended_video(self):
        html = """
          <div data-e2e-vid="999"><video style="width:200px;height:100px"></video></div>
          <div data-e2e-vid="123"><video style="width:200px;height:100px"></video></div>
          <script>
            for (const video of document.querySelectorAll('video')) {
              const id = video.parentElement.dataset.e2eVid;
              Object.defineProperty(video, 'paused', {value: false});
              Object.defineProperty(video, 'currentSrc', {value: 'https://media.example/' + id, configurable: true});
              video.pause = () => {};
            }
            window.fetch = async url => new Response(
              new Uint8Array([0, 0, 0, 12, 102, 116, 121, 112, 0, 0, 0, url.endsWith('123') ? 1 : 2]),
              {headers: {'content-type': 'video/mp4', 'content-length': '12'}}
            );
          </script>
        """
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page()
                page.route("https://www.douyin.com/**", lambda route: route.fulfill(body=html, content_type="text/html"))
                page.goto("https://www.douyin.com/video/123")
                output = Path(directory) / "123.mp4"
                self.assertEqual(save_video(page, "123", output), 12)
                self.assertEqual(output.read_bytes()[-1], 1)
                with self.assertRaises(DownloadError):
                    save_video(page, "123", output)
                self.assertEqual(output.read_bytes()[-1], 1)

                page.evaluate("""() => {
                  const target = document.querySelector('[data-e2e-vid="123"] video');
                  Object.defineProperty(target, 'currentSrc', {value: 'blob:video'});
                  const data = document.createElement('script');
                  data.id = 'RENDER_DATA';
                  data.type = 'application/json';
                  data.textContent = encodeURIComponent(JSON.stringify({items: [
                    {awemeId: '123', video: {playAddr: [{src: 'https://media.example/123'}]}},
                    {awemeId: '999', video: {playAddr: [{src: 'https://media.example/999'}]}}
                  ]}));
                  document.body.appendChild(data);
                }""")
                blob_output = Path(directory) / "blob.mp4"
                self.assertEqual(save_video(page, "123", blob_output), 12)
                self.assertEqual(blob_output.read_bytes()[-1], 1)

                page.locator('[data-e2e-vid="123"]').evaluate("(el) => el.remove()")
                page.locator("#RENDER_DATA").evaluate("(el) => el.remove()")
                with self.assertRaises(DownloadError):
                    save_video(page, "123", Path(directory) / "wrong.mp4")
                self.assertFalse((Path(directory) / "wrong.mp4").exists())
            finally:
                browser.close()

    def test_rednote_video_uses_matching_note(self):
        note_id = "6aef35b5000000000602fb76"
        html = """
          <script>
            window.__INITIAL_STATE__ = {note: {noteDetailMap: {
              '6aef35b5000000000602fb76': {note: {
                noteId: '6aef35b5000000000602fb76', type: 'video',
                video: {media: {stream: {h264: [{masterUrl: 'http://sns-v27.rednotecdn.com/video.mp4'}]}}}
              }}
            }}};
            window.fetch = async url => new Response(
              new Uint8Array([0, 0, 0, 12, 102, 116, 121, 112, 0, 0, 0,
                url === 'https://sns-v27.rednotecdn.com/video.mp4' ? 1 : 2]),
              {headers: {'content-type': 'video/mp4', 'content-length': '12'}}
            );
          </script>
        """
        with tempfile.TemporaryDirectory() as directory, sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                page = browser.new_page()
                page.route("https://www.rednote.com/**", lambda route: route.fulfill(body=html, content_type="text/html"))
                page.goto(f"https://www.rednote.com/discovery/item/{note_id}")
                output = Path(directory) / "rednote.mp4"
                self.assertEqual(save_video(page, note_id, output, "rednote"), 12)
                self.assertEqual(output.read_bytes()[-1], 1)
                page.evaluate("""() => {
                  window.__INITIAL_STATE__.note.noteDetailMap['6aef35b5000000000602fb76'].note.type = 'normal';
                }""")
                with self.assertRaisesRegex(DownloadError, "không phải video"):
                    save_video(page, note_id, Path(directory) / "image.mp4", "rednote")
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()

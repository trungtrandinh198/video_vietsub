(function () {
  let STOP = false;

  window.addEventListener("message", (ev) => {
    const d = ev.data || {};
    if (d.type === "DY_PAGE_STOP") STOP = true;
    if (d.type === "DY_PAGE_START") run();
    if (d.type === "DY_GET_MEDIA") getMediaUrl(d.aweme_id);
    if (d.type === "DY_PAGE_DOWNLOAD_FALLBACK") downloadInPage(d.url, d.filename);
  });

  function emit(type, payload) {
    window.postMessage(Object.assign({ type }, payload || {}), "*");
  }

  async function fetchPage(sec_user_id, max_cursor, attempt = 1, maxAttempts = 5) {
	  const url = `https://www.douyin.com/aweme/v1/web/aweme/post/?device_platform=webapp&aid=6383&channel=channel_pc_web&sec_user_id=${encodeURIComponent(sec_user_id)}&max_cursor=${encodeURIComponent(max_cursor)}&count=20&version_code=170400&version_name=17.4.0`;

	  try {
		const res = await fetch(url, {
		  method: "GET",
		  credentials: "include",
		  mode: "cors",
		  headers: {
			"accept": "application/json, text/plain, */*",
			"accept-language": "vi",
			"user-agent": navigator.userAgent
		  },
		  referrer: `https://www.douyin.com/user/${sec_user_id}`,
		  referrerPolicy: "strict-origin-when-cross-origin"
		});

		if (!res.ok) {
		  // HTTP lỗi: retry có giới hạn rồi bỏ qua trang này
		  if (attempt >= maxAttempts) return { ok: false, error: "http_" + res.status };
		  await new Promise(r => setTimeout(r, 1200 * attempt));
		  return fetchPage(sec_user_id, max_cursor, attempt + 1, maxAttempts);
		}

		const text = await res.text();
		let json;
		try {
		  json = JSON.parse(text);
		} catch (e) {
		  // JSON lỗi: retry vài lần, nếu vẫn lỗi thì báo lỗi cụ thể
		  if (attempt >= maxAttempts) return { ok: false, error: "json_parse_failed" };
		  await new Promise(r => setTimeout(r, 1200 * attempt));
		  return fetchPage(sec_user_id, max_cursor, attempt + 1, maxAttempts);
		}

		return { ok: true, data: json };
	  } catch (e) {
		if (attempt >= maxAttempts) return { ok: false, error: "network_error" };
		await new Promise(r => setTimeout(r, 1200 * attempt));
		return fetchPage(sec_user_id, max_cursor, attempt + 1, maxAttempts);
	  }
	}


  async function run() {
    try {
      if (!location.pathname.startsWith("/user/")) {
        emit("DY_COLLECT_ERROR", { message: "Not on user profile page." });
        return;
      }
      const sec_user_id = location.pathname.replace(/^\/user\//, "").split("/")[0].trim();
      const items = new Map();
      let hasMore = true, max_cursor = 0;

      while (hasMore && !STOP) {
		const res = await fetchPage(sec_user_id, max_cursor);
		if (!res || !res.ok || !res.data) break;

		const data = res.data;
		if (!Array.isArray(data.aweme_list) || data.aweme_list.length === 0) break;

		hasMore = !!data.has_more;
		max_cursor = data.max_cursor || 0;

        for (const aweme of data.aweme_list) {
          const id = aweme?.aweme_id;
          if (!id) continue;
          const page_url = `https://www.douyin.com/video/${id}`;
          const share_url = aweme?.share_info?.share_url ? (aweme.share_info.share_url.startsWith("https") ? aweme.share_info.share_url : aweme.share_info.share_url.replace(/^http:/, "https:")) : "";
          items.set(id, {
            aweme_id: id,
            page_url,
            share_url,
            ts: aweme?.create_time || 0,
            desc: aweme?.desc || ""
          });
        }

        emit("DY_COLLECT_PROGRESS", { items: Array.from(items.values()) });
        await new Promise(r => setTimeout(r, 900));
      }

      emit("DY_COLLECT_DONE", { items: Array.from(items.values()) });
    } catch (err) {
      emit("DY_COLLECT_ERROR", { message: (err && err.message) || String(err) });
    }
  }

  async function getMediaUrl(aweme_id) {
  try {
    const url = `https://www.douyin.com/aweme/v1/web/aweme/detail/?aweme_id=${encodeURIComponent(aweme_id)}`;
    const res = await fetch(url, {
      method: "GET",
      credentials: "include",
      headers: {
        "accept": "application/json, text/plain, */*",
        "accept-language": "vi"
      },
      referrerPolicy: "strict-origin-when-cross-origin"
    });

    if (!res.ok) {
      emit("DY_MEDIA_URL", {
        aweme_id,
        media_url: "",
        error: "http_" + res.status
      });
      return;
    }

    const text = await res.text();
    let j;
    try {
      j = JSON.parse(text);
    } catch (e) {
      // Đây chính là chỗ “Unexpected end of JSON input”
      emit("DY_MEDIA_URL", {
        aweme_id,
        media_url: "",
        error: "json_parse_failed"
      });
      return;
    }

    const v = j?.aweme_detail?.video;
    const tryList = [
      ...(v?.play_addr?.url_list || []),
      ...(v?.download_addr?.url_list || [])
    ].filter(Boolean);
    const media_url = tryList[0] || "";

    if (!media_url) {
      emit("DY_MEDIA_URL", {
        aweme_id,
        media_url: "",
        error: "no_media_url"
      });
      return;
    }

    emit("DY_MEDIA_URL", { aweme_id, media_url });
  } catch (e) {
    emit("DY_MEDIA_URL", {
      aweme_id,
      media_url: "",
      error: (e && e.message) || "unknown_error"
    });
  }
}


  function downloadInPage(url, filename) {
    try {
      const a = document.createElement("a");
      a.href = url;
      a.download = filename || "";
      document.body.appendChild(a);
      a.click();
      a.remove();
      emit("DY_PAGE_DOWNLOAD_OK", { url, filename });
    } catch (e) {
      emit("DY_PAGE_DOWNLOAD_ERR", { url, filename, error: (e && e.message) || String(e) });
    }
  }
})();

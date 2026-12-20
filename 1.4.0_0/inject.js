(function () {
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg.type === "DY_START") window.postMessage({ type: "DY_PAGE_START" }, "*");
    if (msg.type === "DY_STOP")  window.postMessage({ type: "DY_PAGE_STOP"  }, "*");
    if (msg.type === "DY_GET_MEDIA") window.postMessage({ type: "DY_GET_MEDIA", aweme_id: msg.aweme_id }, "*");
    if (msg.type === "DY_PAGE_DOWNLOAD_FALLBACK") window.postMessage({ type:"DY_PAGE_DOWNLOAD_FALLBACK", url: msg.url, filename: msg.filename }, "*");
  });

  window.addEventListener("message", (ev) => {
    const d = ev.data || {};
    if (!d.type) return;
    if (["DY_COLLECT_PROGRESS","DY_COLLECT_DONE","DY_COLLECT_ERROR","DY_MEDIA_URL","DY_PAGE_DOWNLOAD_OK","DY_PAGE_DOWNLOAD_ERR"].includes(d.type)) {
      try {
        if (chrome?.runtime?.id) {
          chrome.runtime.sendMessage(d, () => void chrome.runtime.lastError);
        }
      } catch (_) {}
    }
  });
})();

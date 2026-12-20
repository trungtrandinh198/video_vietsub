let cacheItems = [];

const qs = (s) => document.querySelector(s);
const titleEl = qs(".hdr .title");
const resultCard = qs("#resultCard");
const statsEl = qs("#stats");
const listEl = qs("#list");
const scanBtn = qs("#scanBtn");
const copyBtn = qs("#copyBtn");
const downloadBtn = qs("#downloadBtn");
const stopBtn = qs("#stopBtn");



function setTitle(text){ titleEl.textContent = text; }

const UI_LANG = {
  vi: {
    "title.initial": "Click Quét để bắt đầu.",
    "errors.title": "Các lỗi thường gặp khi sử dụng",
    "errors.item1": "<b>Không đúng trang:</b> hãy mở <code>https://www.douyin.com/user/&lt;sec_user_id&gt;</code>.",
    "errors.item2": "<b>Chưa đăng nhập:</b> để có thể tải trọn vẹn tất cả các video trên kênh, vui lòng đăng nhập để lấy cookie hợp lệ.",
    "errors.item3": "<b>Truy cập nhiều lần:</b> hệ thống tạm thời chặn, thử lại sau vài giây.",
    "results.title": "Hiển thị kết quả:",
    "results.statsEmpty": "Đã quét: 0 video.",
    "about.title": "Scraper & Download Video Douyin v1.4.0",
    "about.author": "<b>Tác giả:</b> Dung Chan.",
    "about.email": "<b>Email:</b> <a href=\"mailto:odaycowibu@gmail.com\">odaycowibu@gmail.com</a>.",
    "about.donate": "<b>Ủng hộ tác giả:</b> TPBank - 03844212301.",
    "buttons.scan": "Quét",
    "buttons.copy": "Sao chép",
    "buttons.download": "Tải tất cả",
    "buttons.stop": "Dừng"
  },
  en: {
    "title.initial": "Click Scan to start.",
    "errors.title": "Common issues when using",
    "errors.item1": "<b>Wrong page:</b> open <code>https://www.douyin.com/user/&lt;sec_user_id&gt;</code>.",
    "errors.item2": "<b>Not logged in:</b> please log in to Douyin to fetch all videos in the profile.",
    "errors.item3": "<b>Too many requests:</b> system is temporarily blocked, try again after a few seconds.",
    "results.title": "Results:",
    "results.statsEmpty": "Scanned: 0 videos.",
    "about.title": "Scraper & Download Video Douyin v1.4.0",
    "about.author": "<b>Author:</b> Dung Chan.",
    "about.email": "<b>Email:</b> <a href=\"mailto:odaycowibu@gmail.com\">odaycowibu@gmail.com</a>.",
    "about.donate": "<b>Support the author:</b> TPBank - 03844212301.",
    "buttons.scan": "Scan",
    "buttons.copy": "Copy",
    "buttons.download": "Download all",
    "buttons.stop": "Stop"
  }
};

const LANG = {
  vi: {
    downloadingPrepare: (id) => `Chuẩn bị tải ${id}…`,
    downloading: (file) => `Đang tải ${file}`,
    downloadingFallback: (file) => `Đang tải (fallback) ${file}`,
    downloadFail: (id, err) => `Tải thất bại ${id}: ${err || "unknown"}`,
    downloadSummary: (ok, fail) => `Xong: ${ok} thành công, ${fail} thất bại`,
    downloadNoLink: (id, err) => `Không lấy được link ${id} (${err || "unknown"})`,
    scanningStart: "Đang tiến hành quét trang…",
    needUserPage: "Hãy mở trang có dạng https://www.douyin.com/user/…",
    scanningProgress: (n) => `Đang quét: ${n} video(s)`,
    scanningDone: (n) => `Quét thành công: ${n} video(s)`,
    scanningError: (msg) => `Quét thất bại: ${msg || "unknown"}`,
    copied: "Copied page URLs.",
    stopped: "Stopped."
  },
  en: {
    downloadingPrepare: (id) => `Preparing to download ${id}…`,
    downloading: (file) => `Downloading ${file}`,
    downloadingFallback: (file) => `Downloading (fallback) ${file}`,
    downloadFail: (id, err) => `Download failed ${id}: ${err || "unknown"}`,
    downloadSummary: (ok, fail) => `Done: ${ok} success, ${fail} failed`,
    downloadNoLink: (id, err) => `No link ${id} (${err || "unknown"})`,
    scanningStart: "Scanning page…",
    needUserPage: "Please open https://www.douyin.com/user/…",
    scanningProgress: (n) => `Scanning: ${n} video(s)`,
    scanningDone: (n) => `Scan completed: ${n} video(s)`,
    scanningError: (msg) => `Scan failed: ${msg || "unknown"}`,
    copied: "Copied page URLs.",
    stopped: "Stopped."
  }
};

let currentLang = "vi";
const t = (key, ...args) => {
  const entry = LANG[currentLang][key];
  if (typeof entry === "function") return entry(...args);
  return entry; // string
};

// đọc ngôn ngữ đã lưu + bind dropdown
function applyI18n() {
  const dict = UI_LANG[currentLang];
  if (!dict) return;
  document.querySelectorAll("[data-i18n]").forEach(el => {
    const key = el.getAttribute("data-i18n");
    const html = dict[key];
    if (html != null) el.innerHTML = html;
  });
}
const langSelect = qs("#langSelect");

function loadLang() {
  if (!chrome.storage || !chrome.storage.sync) {
    currentLang = "vi";
    if (langSelect) langSelect.value = currentLang;
    applyI18n();
    return;
  }
  chrome.storage.sync.get("dy_lang", (res) => {
    currentLang = res?.dy_lang || "vi";
    if (langSelect) langSelect.value = currentLang;
    applyI18n();
  });
}

function saveLang() {
  if (!chrome.storage || !chrome.storage.sync) return;
  chrome.storage.sync.set({ dy_lang: currentLang });
}

loadLang();

langSelect?.addEventListener("change", () => {
  currentLang = langSelect.value || "vi";
  saveLang();
  applyI18n();
});


function renderList(items){
  listEl.innerHTML = "";
  const frag = document.createDocumentFragment();
  items.forEach(it=>{
    const a = document.createElement("a");
    a.href = it.page_url;
    a.textContent = `${it.aweme_id} — ${it.page_url}`;
    a.target = "_blank";
    frag.appendChild(a);
  });
  listEl.appendChild(frag);
  statsEl.textContent = `Done: ${items.length} video.`;
  resultCard.hidden = items.length === 0;
}

async function injectCollector(tabId){
  await chrome.scripting.executeScript({ target: { tabId }, files: ["inject.js"] });
  await chrome.scripting.executeScript({ target: { tabId }, world: "MAIN", files: ["collector.js"] });
}

async function getActiveTab(){
  const [tab] = await chrome.tabs.query({active:true, currentWindow:true});
  return tab;
}

async function askMediaUrl(tabId, aweme_id){
  return new Promise(async (resolve) => {
    const handler = (msg, sender) => {
      if (sender.tab && sender.tab.id !== tabId) return;
      if (msg.type === "DY_MEDIA_URL" && msg.aweme_id === aweme_id) {
        chrome.runtime.onMessage.removeListener(handler);
        resolve(msg);
      }
    };
    chrome.runtime.onMessage.addListener(handler);
    chrome.tabs.sendMessage(tabId, { type: "DY_GET_MEDIA", aweme_id });
  });
}

async function downloadViaChrome(url, filename){
  return new Promise((resolve) => {
    chrome.downloads.download({ url, filename }, (id) => {
      const err = chrome.runtime.lastError;
      if (err) resolve({ ok:false, error: err.message });
      else resolve({ ok:true, id });
    });
  });
}

async function downloadFallbackInPage(tabId, url, filename){
  return new Promise((resolve) => {
    const handler = (msg, sender) => {
      if (sender.tab && sender.tab.id !== tabId) return;
      if (msg.type === "DY_PAGE_DOWNLOAD_OK" || msg.type === "DY_PAGE_DOWNLOAD_ERR") {
        chrome.runtime.onMessage.removeListener(handler);
        resolve({ ok: msg.type === "DY_PAGE_DOWNLOAD_OK", error: msg.error });
      }
    };
    chrome.runtime.onMessage.addListener(handler);
    chrome.tabs.sendMessage(tabId, { type: "DY_PAGE_DOWNLOAD_FALLBACK", url, filename });
  });
}

async function downloadOne(tabId, aweme_id){
  setTitle(t("downloadingPrepare", aweme_id));
  const media = await askMediaUrl(tabId, aweme_id);
  if (!media.media_url) {
    setTitle(t("downloadNoLink", aweme_id, media.error || "unknown"));
    return false;
  }
  const filename = `${aweme_id}.mp4`;
  const direct = await downloadViaChrome(media.media_url, filename);
  if (direct.ok) { setTitle(t("downloading", filename)); return true; }

  const fb = await downloadFallbackInPage(tabId, media.media_url, filename);
  if (fb.ok) { setTitle(t("downloadingFallback", filename)); return true; }

  setTitle(t("downloadFail", aweme_id, direct.error || fb.error || "unknown"));
  return false;
}

async function downloadAll(){
  if (!cacheItems.length) return;
  downloadBtn.disabled = true;

  const tab = await getActiveTab();
  let okCount = 0, failCount = 0;

  for (const it of cacheItems) {
    const ok = await downloadOne(tab.id, it.aweme_id);
    if (ok) okCount++; else failCount++;
    await new Promise(r => setTimeout(r, 1500));
  }

  setTitle(t("downloadSummary", okCount, failCount));
  downloadBtn.disabled = false;
}

scanBtn.addEventListener("click", async () => {
  cacheItems = [];
  setTitle(t("scanningStart"));
  scanBtn.disabled = true; stopBtn.disabled = false; copyBtn.disabled = true; downloadBtn.disabled = true;

  const tab = await getActiveTab();
  if(!tab || !tab.id || !/^https:\/\/www\.douyin\.com\/user\//.test(tab.url||"")){
    setTitle(t("needUserPage"));
    scanBtn.disabled = false; stopBtn.disabled = true;
    return;
  }

  const onMessage = (msg, sender) => {
    if(sender.tab && sender.tab.id !== tab.id) return;
    if (msg.type === "DY_COLLECT_PROGRESS") {
      cacheItems = msg.items || [];
      renderList(cacheItems);
      setTitle(t("scanningProgress", cacheItems.length));
      copyBtn.disabled = cacheItems.length === 0;
      downloadBtn.disabled = cacheItems.length === 0;
    }
    if (msg.type === "DY_COLLECT_DONE") {
      cacheItems = msg.items || [];
      renderList(cacheItems);
      setTitle(t("scanningDone", cacheItems.length));
      scanBtn.disabled = false; stopBtn.disabled = true;
      chrome.runtime.onMessage.removeListener(onMessage);
    }
    if (msg.type === "DY_COLLECT_ERROR") {
      setTitle(t("scanningError", msg.message || "unknown"));
      scanBtn.disabled = false; stopBtn.disabled = true;
      chrome.runtime.onMessage.removeListener(onMessage);
    }
  };
  chrome.runtime.onMessage.addListener(onMessage);

  await injectCollector(tab.id);
  chrome.tabs.sendMessage(tab.id, { type: "DY_START" });
});

copyBtn.addEventListener("click", () => {
  if (!cacheItems.length) return;
  const lines = cacheItems.map(it => it.page_url);
  navigator.clipboard.writeText(lines.join("\n"));
  setTitle(t("copied"));
});

downloadBtn.addEventListener("click", downloadAll);

stopBtn.addEventListener("click", async () => {
  const tab = await getActiveTab();
  if(tab?.id) chrome.tabs.sendMessage(tab.id, { type: "DY_STOP" });
  setTitle(t("stopped"));
  scanBtn.disabled = false; stopBtn.disabled = true;
});

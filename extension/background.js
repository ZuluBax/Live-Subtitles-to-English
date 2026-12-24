// Coordinates the popup, the hidden audio page and the Twitch tab.
const KEY = "activeTabId";

async function ensureOffscreen() {
  if (await chrome.offscreen.hasDocument()) return;
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["USER_MEDIA"],
    justification: "Capture the Twitch tab's audio to make subtitles.",
  });
}

// The audio page cannot read storage itself, so we hand it the settings it needs.
async function currentSettings() {
  const { speed, lang, preview, save } = await chrome.storage.local.get(["speed", "lang", "preview", "save"]);
  return { speed: speed || "balanced", lang: lang || "de", preview: preview !== false, save: save === true };
}

chrome.storage.onChanged.addListener(async (changes) => {
  if ((changes.speed || changes.lang || changes.preview || changes.save) && (await chrome.offscreen.hasDocument())) {
    const settings = await currentSettings();
    chrome.runtime.sendMessage({ target: "offscreen", type: "settings", settings });
    showBadge(settings.save);
  }
});

// "REC" while audio is being saved to disk, so it is never saving without the user being able to see it.
async function showBadge(saving) {
  await chrome.action.setBadgeText({ text: saving ? "REC" : "ON" });
  await chrome.action.setBadgeBackgroundColor({ color: saving ? "#c62828" : "#1a7f37" });
}

async function startCapture(tabId, streamId) {
  await ensureOffscreen();
  await chrome.storage.session.set({ [KEY]: tabId });
  const settings = await currentSettings();
  await showBadge(settings.save);
  chrome.runtime.sendMessage({ target: "offscreen", type: "start", streamId, settings });
}

async function stopCapture() {
  const { [KEY]: tabId } = await chrome.storage.session.get(KEY);
  await chrome.storage.session.remove(KEY);
  await chrome.action.setBadgeText({ text: "" });
  if (await chrome.offscreen.hasDocument()) {
    chrome.runtime.sendMessage({ target: "offscreen", type: "stop" });
    await chrome.offscreen.closeDocument();
  }
  if (tabId !== undefined) chrome.tabs.sendMessage(tabId, { type: "clear" }).catch(() => {});
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.target === "offscreen") return;
  (async () => {
    const { [KEY]: tabId } = await chrome.storage.session.get(KEY);
    if (msg.type === "start") await startCapture(msg.tabId, msg.streamId);
    else if (msg.type === "stop") await stopCapture();
    else if (msg.type === "state") return sendResponse({ activeTabId: tabId ?? null });
    else if ((msg.type === "subtitle" || msg.type === "status") && tabId !== undefined) {
      chrome.tabs.sendMessage(tabId, msg).catch(() => {});
    }
    sendResponse({ ok: true });
  })().catch((err) => sendResponse({ ok: false, error: String(err) }));
  return true; // reply is sent asynchronously
});

chrome.tabs.onRemoved.addListener(async (closedId) => {
  const { [KEY]: tabId } = await chrome.storage.session.get(KEY);
  if (tabId === closedId) stopCapture();
});

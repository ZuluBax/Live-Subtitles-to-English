import { themeFor } from "./theme.js";

const HELPER = "http://127.0.0.1:8765";
const toggle = document.getElementById("toggle");
const statusEl = document.getElementById("status");
const SETTINGS = { lang: "de", speed: "balanced", size: "24", color: "white", bg: "dim" };

async function helperState() {
  try {
    // /wake starts loading the model if the helper was asleep, so it is ready sooner.
    const res = await fetch(`${HELPER}/wake`, { method: "POST", headers: { "X-TwitchSubs": "1" } });
    const j = await res.json();
    return j.ready ? "ready" : "loading";
  } catch {
    return "down";
  }
}

async function refresh() {
  const [{ activeTabId }, tabs] = await Promise.all([
    chrome.runtime.sendMessage({ type: "state" }),
    chrome.tabs.query({ active: true, currentWindow: true }),
  ]);
  const tab = tabs[0];
  const running = activeTabId !== null;
  toggle.textContent = running ? "Stop subtitles" : "Start subtitles";
  toggle.dataset.running = running;
  toggle.dataset.tabId = tab?.id ?? "";
  toggle.disabled = !running && !(tab?.url || "").startsWith("https://www.twitch.tv/");
  const h = await helperState();
  statusEl.textContent = toggle.disabled
    ? "Open a Twitch stream tab first."
    : h === "down" ? "The helper is not running. Start it on your PC first."
    : h === "loading" ? "The helper is waking up (about 15 seconds). You can press Start now."
    : running ? "Subtitles are on." : "Helper is ready.";
  if (h === "loading") setTimeout(refresh, 3000);
}

toggle.addEventListener("click", async () => {
  if (toggle.dataset.running === "true") {
    await chrome.runtime.sendMessage({ type: "stop" });
  } else {
    const tabId = Number(toggle.dataset.tabId);
    // Must be asked for here, straight after the click, so Chrome allows the capture.
    const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tabId });
    await chrome.runtime.sendMessage({ type: "start", tabId, streamId });
  }
  refresh();
});

for (const key of Object.keys(SETTINGS)) {
  const el = document.getElementById(key);
  el.addEventListener("change", () => chrome.storage.local.set({ [key]: el.value }));
}
chrome.storage.local.get(Object.keys(SETTINGS)).then((saved) => {
  for (const [key, fallback] of Object.entries(SETTINGS)) document.getElementById(key).value = saved[key] ?? fallback;
});
document.getElementById("reset").addEventListener("click", () => chrome.storage.local.set({ pos: null }));
refresh();

// Dark mode: saved choice wins; with none saved, follow the computer's setting.
const darkBox = document.getElementById("dark");
const systemDark = matchMedia("(prefers-color-scheme: dark)").matches;
chrome.storage.local.get("theme").then(({ theme }) => {
  const t = themeFor(theme, systemDark);
  document.documentElement.dataset.theme = t;
  darkBox.checked = t === "dark";
});
darkBox.addEventListener("change", () => {
  const t = darkBox.checked ? "dark" : "light";
  document.documentElement.dataset.theme = t;
  chrome.storage.local.set({ theme: t });
});

// Live preview: on unless switched off.
const previewBox = document.getElementById("preview");
chrome.storage.local.get("preview").then(({ preview }) => { previewBox.checked = preview !== false; });
previewBox.addEventListener("change", () => chrome.storage.local.set({ preview: previewBox.checked }));

// Save samples: off unless switched on. The helper does the saving, on this PC only.
const saveBox = document.getElementById("save");
chrome.storage.local.get("save").then(({ save }) => { saveBox.checked = save === true; });
saveBox.addEventListener("change", () => chrome.storage.local.set({ save: saveBox.checked }));

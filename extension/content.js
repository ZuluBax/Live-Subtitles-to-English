// Draws the subtitles over the Twitch video. Settings come from the popup via chrome.storage.
const IDLE_MS = 7000;
const DEFAULTS = { size: 24, color: "white", bg: "dim", pos: null };
let settings = { ...DEFAULTS };
let box, hideTimer, lines = [], preview = null, dragging = false;

chrome.storage.local.get(Object.keys(DEFAULTS)).then((s) => {
  settings = { ...DEFAULTS, ...s };
  applyLook();
});
chrome.storage.onChanged.addListener((changes) => {
  for (const [k, v] of Object.entries(changes)) if (k in DEFAULTS) settings[k] = v.newValue ?? DEFAULTS[k];
  applyLook();
  if (changes.pos && !box?.isConnected) show("Subtitles will appear here.", { notice: true }); // preview after "reset position"
});

function host() {
  return document.fullscreenElement || document.querySelector('[data-a-target="video-player"]') || null;
}

function applyLook() {
  if (!box) return;
  box.style.fontSize = Number(settings.size) + "px";
  box.dataset.color = settings.color;
  box.dataset.bg = settings.bg;
  const p = settings.pos;
  box.style.left = p ? p.x * 100 + "%" : "";
  box.style.top = p ? p.y * 100 + "%" : "";
}

function ensureBox() {
  const parent = host() || document.body;
  if (!box) {
    box = document.createElement("div");
    box.id = "tsub-overlay";
    box.setAttribute("aria-hidden", "true"); // visual aid; avoids screen readers repeating every line
    box.addEventListener("pointerdown", startDrag);
  }
  box.classList.toggle("tsub-fixed", parent === document.body);
  if (box.parentElement !== parent) parent.appendChild(box);
  applyLook();
}

function render() {
  if (!box) return;
  // Finished sentences, then the live preview of the sentence being spoken, then any warning; at most two lines.
  const shown = [
    ...lines.filter((l) => !l.notice),
    ...(preview ? [{ text: preview }] : []),
    ...lines.filter((l) => l.notice),
  ].slice(-2);
  box.replaceChildren(
    ...shown.map((l, i) => {
      const el = document.createElement("span"); // textContent only: never insert text as HTML
      el.className = "tsub-line" + (l.notice ? " tsub-notice" : "") + (i < shown.length - 1 ? " tsub-old" : "");
      el.textContent = l.text;
      return el;
    })
  );
}

function show(text, { notice = false, final = true } = {}) {
  ensureBox();
  lines = lines.filter((l) => !l.notice);
  if (notice) lines.push({ text, notice });
  else if (final) { lines.push({ text }); lines = lines.slice(-2); preview = null; } // final replaces the preview
  else preview = text;
  render();
  scheduleHide();
}

function scheduleHide() {
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => { if (!dragging) clear(); else scheduleHide(); }, IDLE_MS);
}

function clear() {
  lines = [];
  preview = null;
  box?.remove();
}

// --- drag to move: position is saved as a fraction of the video area, so it survives resizing ---
function startDrag(e) {
  if (e.button !== 0 || !box.parentElement) return;
  e.preventDefault();
  e.stopPropagation();
  dragging = true;
  box.classList.add("tsub-dragging");
  box.setPointerCapture(e.pointerId);
  const area = () => (box.parentElement === document.body ? document.documentElement : box.parentElement).getBoundingClientRect();
  const move = (ev) => {
    const r = area();
    const x = Math.min(0.95, Math.max(0.05, (ev.clientX - r.left) / r.width));
    const y = Math.min(0.95, Math.max(0.05, (ev.clientY - r.top) / r.height));
    settings.pos = { x, y };
    applyLook();
  };
  const up = () => {
    dragging = false;
    box.classList.remove("tsub-dragging");
    box.removeEventListener("pointermove", move);
    box.removeEventListener("pointerup", up);
    box.removeEventListener("pointercancel", up);
    chrome.storage.local.set({ pos: settings.pos });
  };
  box.addEventListener("pointermove", move);
  box.addEventListener("pointerup", up);
  box.addEventListener("pointercancel", up);
}

const NOTICES = {
  "helper-down": "Subtitle helper is not running. Start it on your PC, then try again.",
  loading: "Subtitle helper is waking up (this takes about 15 seconds). Please wait.",
  error: "The subtitle helper had a problem with that audio.",
  "capture-failed": "Could not capture this tab's audio. Click the extension icon and press Start again.",
};

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.type === "subtitle" && typeof msg.text === "string") show(msg.text, { final: msg.final !== false });
  else if (msg.type === "status" && NOTICES[msg.state]) show(NOTICES[msg.state], { notice: true });
  else if (msg.type === "clear") clear();
});

document.addEventListener("fullscreenchange", () => box && lines.length && ensureBox());

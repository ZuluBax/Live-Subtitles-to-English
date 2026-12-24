import { Chunker, PRESETS } from "./chunker.js";
import { SendQueue, buildUrl } from "./sendqueue.js";

const HELPER = "http://127.0.0.1:8765/translate";
const CONTEXT_FORGET_MS = 20000; // after a long silence the old sentence is no longer useful context

let media, playCtx, capCtx, chunker, running = false, busy = false;
let queue = new SendQueue();
let lastText = "", lastTextAt = 0;
let lang = "de", preview = true, saveSamples = false;

// An offscreen page only has chrome.runtime (no chrome.storage), so the background page
// reads the saved settings and sends them here.
function applySettings({ speed, lang: newLang, preview: newPreview, save } = {}) {
  preview = newPreview !== false;
  saveSamples = save === true;
  chunker?.configure({ ...(PRESETS[speed] || PRESETS.balanced), partialEverySec: preview ? 1 : 0 });
  if (newLang && newLang !== lang) lastText = ""; // old-language context would only confuse
  lang = newLang || "de";
}

async function start(streamId, settings) {
  await stop();
  media = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } },
  });
  // Capturing a tab mutes it for the listener, so play the same audio back out.
  playCtx = new AudioContext();
  playCtx.createMediaStreamSource(media).connect(playCtx.destination);

  // Second context at 16 kHz (what Whisper expects); Chrome does the resampling.
  capCtx = new AudioContext({ sampleRate: 16000 });
  await capCtx.audioWorklet.addModule("worklet.js");
  const node = new AudioWorkletNode(capCtx, "capture-processor");
  chunker = new Chunker();
  queue = new SendQueue();
  lastText = "";
  applySettings(settings);
  node.port.onmessage = (e) => {
    const chunk = chunker.push(e.data);
    if (chunk) {
      queue.addFinal(chunker.lastFlushedId, chunk);
      drain();
    } else {
      const snap = chunker.snapshot();
      if (snap) {
        queue.addPartial(snap.id, snap.pcm);
        drain();
      }
    }
  };
  capCtx.createMediaStreamSource(media).connect(node);
  running = true;
}

async function stop() {
  running = false;
  queue.clear();
  media?.getTracks().forEach((t) => t.stop());
  await Promise.allSettled([playCtx?.close(), capCtx?.close()]);
  media = playCtx = capCtx = chunker = undefined;
}

async function drain() {
  if (busy) return;
  busy = true;
  try {
    let item;
    while (running && (item = queue.next())) {
      const isFinal = item.kind === "final";
      const ctx = Date.now() - lastTextAt < CONTEXT_FORGET_MS ? lastText.slice(-200) : "";
      const url = buildUrl(HELPER, { lang, ctx, kind: item.kind, save: saveSamples });
      try {
        const res = await fetch(url, { method: "POST", headers: { "X-TwitchSubs": "1" }, body: item.pcm.buffer });
        if (res.status === 503) report("loading");
        else if (!res.ok) report("error");
        else {
          const { text } = await res.json();
          // A preview that finishes after its sentence was finalised must not overwrite the final text.
          if (text && !queue.isStale(item)) {
            if (isFinal) {
              lastText = text;
              lastTextAt = Date.now();
            }
            chrome.runtime.sendMessage({ type: "subtitle", text, final: isFinal });
          }
        }
      } catch {
        report("helper-down");
      }
    }
  } finally {
    busy = false;
  }
}

function report(state) {
  chrome.runtime.sendMessage({ type: "status", state });
}

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.target !== "offscreen") return;
  if (msg.type === "start") start(msg.streamId, msg.settings).catch(() => report("capture-failed"));
  if (msg.type === "settings") applySettings(msg.settings);
  if (msg.type === "stop") stop();
});

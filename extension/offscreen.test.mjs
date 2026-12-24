import test from "node:test";
import assert from "node:assert/strict";

// Chrome gives an offscreen page ONLY chrome.runtime (no storage, tabs, ...). Load it with exactly that.
function chromeLike() {
  const listeners = [], sent = [];
  globalThis.chrome = {
    runtime: { sendMessage: (m) => sent.push(m), onMessage: { addListener: (f) => listeners.push(f) } },
  };
  return { listeners, sent };
}

test("offscreen page loads with only chrome.runtime and listens for messages", async () => {
  const { listeners } = chromeLike();
  await import("./offscreen.js?load=" + Math.random());
  assert.equal(listeners.length, 1);
});

test("settings arrive by message (speed and language), not from storage", async () => {
  const { listeners, sent } = chromeLike();
  const calls = [];
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { mediaDevices: { getUserMedia: async () => { calls.push("gum"); throw new Error("stop here"); } } } });
  await import("./offscreen.js?settings=" + Math.random());
  listeners[0]({ target: "offscreen", type: "settings", settings: { speed: "fast", lang: "es" } }); // must not throw
  listeners[0]({ target: "offscreen", type: "start", streamId: "x", settings: { speed: "fast", lang: "es" } });
  await new Promise((r) => setTimeout(r, 20));
  assert.deepEqual(calls, ["gum"]);
  assert.ok(sent.some((m) => m.type === "status" && m.state === "capture-failed")); // failure is reported to the user
});

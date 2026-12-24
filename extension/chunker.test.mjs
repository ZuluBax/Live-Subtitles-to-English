import test from "node:test";
import assert from "node:assert/strict";
import { Chunker } from "./chunker.js";

const SR = 16000, BLOCK = 320; // 20 ms
const tone = (amp) => Float32Array.from({ length: BLOCK }, (_, i) => Math.sin(i / 3) * amp);
const feed = (c, amp, seconds) => {
  const out = [];
  for (let i = 0; i < (seconds * SR) / BLOCK; i++) { const r = c.push(tone(amp)); if (r) out.push(r); }
  return out;
};

test("pure silence never produces a chunk and memory stays bounded", () => {
  const c = new Chunker();
  assert.equal(feed(c, 0, 30).length, 0);
  assert.ok(c.samples <= SR * 0.5);
});

test("speech then a pause flushes at the pause, after the minimum length", () => {
  const c = new Chunker();
  assert.equal(feed(c, 0.3, 3).length, 0);        // 3 s speech, no pause yet
  const out = feed(c, 0, 0.5);                    // pause
  assert.equal(out.length, 1);
  assert.ok(out[0].length >= 3 * SR && out[0].length <= 3.6 * SR);
});

test("a pause before the minimum length does not flush", () => {
  const c = new Chunker();
  feed(c, 0.3, 1);
  assert.equal(feed(c, 0, 0.6).length, 0);
});

test("continuous speech is force-cut at the maximum length", () => {
  const c = new Chunker({ maxSec: 8 });
  const out = feed(c, 0.3, 9);
  assert.equal(out.length, 1);
  assert.ok(Math.abs(out[0].length - 8 * SR) <= BLOCK);
});

test("samples are converted to 16-bit with clipping", () => {
  const c = new Chunker({ maxSec: 0.02, minSec: 0.02 });
  const out = c.push(Float32Array.from({ length: BLOCK }, () => 2));
  assert.equal(out[0], 32767);
});

import { PRESETS } from "./chunker.js";

test("forced cut lands on the quietest moment, not mid-word", () => {
  const c = new Chunker({ minSec: 2, maxSec: 5, pauseSec: 10 }); // pause rule off: force the max cut
  const chunks = [];
  const push = (amp, sec) => { for (let i = 0; i < (sec * SR) / BLOCK; i++) { const r = c.push(tone(amp)); if (r) chunks.push(r); } };
  push(0.3, 3.5);          // loud
  push(0.02, 0.1);         // tiny dip (above the quiet threshold, but the quietest part)
  push(0.3, 1.39);         // loud again; max (5 s) is reached while still talking
  push(0.3, 0.02);
  assert.equal(chunks.length, 1);
  // cut right after the dip (3.6 s), not at 5 s
  assert.ok(Math.abs(chunks[0].length - 3.6 * SR) <= 2 * BLOCK, `got ${chunks[0].length / SR}s`);
  assert.ok(c.samples > 1 * SR, "the audio after the cut is kept for the next chunk");
});

test("presets: faster presets cut sooner than accurate ones, and accurate ones keep sentences together", () => {
  assert.ok(PRESETS.fast.maxSec < PRESETS.balanced.maxSec && PRESETS.balanced.maxSec < PRESETS.accurate.maxSec);
  assert.ok(PRESETS.fast.minSec < PRESETS.balanced.minSec && PRESETS.balanced.minSec < PRESETS.accurate.minSec);
  assert.ok(PRESETS.balanced.minSec >= 3, "balanced no longer cuts into 2-second fragments (they were mistranslated)");
  const c = new Chunker(PRESETS.fast);
  assert.equal(feed(c, 0.3, 2.2).concat(feed(c, 0, 0.4)).length, 1);   // 2.2 s + pause is enough on "fast"
  const d = new Chunker(PRESETS.balanced);
  assert.equal(feed(d, 0.3, 2.2).concat(feed(d, 0, 0.6)).length, 0);   // ...but not on "balanced"
  assert.equal(feed(d, 0.3, 1.5).concat(feed(d, 0, 0.6)).length, 1);   // 3.7 s so far + pause: now it cuts
});

test("configure() changes the rules without losing buffered audio", () => {
  const c = new Chunker(PRESETS.accurate);
  feed(c, 0.3, 2.2);
  c.configure(PRESETS.fast);
  assert.equal(feed(c, 0, 0.4).length, 1);
});

// ---- live preview snapshots ----
test("no preview before there is enough speech; then one about every second", () => {
  const c = new Chunker({ minSec: 3, pauseSec: 0.4, maxSec: 9, partialEverySec: 1, minPartialSec: 0.8 });
  const snaps = [];
  for (let i = 0; i < (3 * SR) / BLOCK; i++) {
    const r = c.push(tone(0.3));
    assert.equal(r, null);
    const s = c.snapshot();
    if (s) snaps.push(s);
  }
  assert.ok(snaps.length >= 2 && snaps.length <= 3, `got ${snaps.length}`);
  assert.ok(snaps[0].pcm.length >= 0.8 * SR && snaps[0].pcm.length < 1.2 * SR);
  assert.ok(snaps[1].pcm.length > snaps[0].pcm.length, "each preview contains everything said so far");
});

test("silence alone never produces a preview", () => {
  const c = new Chunker();
  for (let i = 0; i < (5 * SR) / BLOCK; i++) { c.push(tone(0)); assert.equal(c.snapshot(), null); }
});

test("taking a preview does not consume audio: the final chunk still has everything", () => {
  const c = new Chunker({ minSec: 3, pauseSec: 0.4, maxSec: 9 });
  feed(c, 0.3, 2); c.snapshot();
  const out = feed(c, 0.3, 1).concat(feed(c, 0, 0.5));
  assert.equal(out.length, 1);
  assert.ok(out[0].length >= 3 * SR);
});

test("utterance ids: previews share an id; a final moves to the next one", () => {
  const c = new Chunker({ minSec: 1.2, pauseSec: 0.25, maxSec: 4, partialEverySec: 0.5, minPartialSec: 0.5 });
  feed(c, 0.3, 0.6);
  const first = c.snapshot();
  assert.equal(first.id, c.utterance);
  const out = feed(c, 0.3, 0.8).concat(feed(c, 0, 0.4));
  assert.equal(out.length, 1);
  assert.equal(c.lastFlushedId, first.id);
  assert.equal(c.utterance, first.id + 1);
});

test("previews can be switched off", () => {
  const c = new Chunker({ partialEverySec: 0 });
  feed(c, 0.3, 3);
  assert.equal(c.snapshot(), null);
});

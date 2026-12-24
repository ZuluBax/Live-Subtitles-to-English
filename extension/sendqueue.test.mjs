import test from "node:test";
import assert from "node:assert/strict";
import { SendQueue } from "./sendqueue.js";

const pcm = (n) => new Int16Array(n);

test("only the newest preview waits in line", () => {
  const q = new SendQueue();
  q.addPartial(1, pcm(1)); q.addPartial(1, pcm(2)); q.addPartial(1, pcm(3));
  assert.equal(q.next().pcm.length, 3);
  assert.equal(q.next(), null);
});

test("a final removes waiting previews of the same sentence and goes first", () => {
  const q = new SendQueue();
  q.addPartial(4, pcm(1));
  q.addFinal(4, pcm(9));
  const item = q.next();
  assert.deepEqual([item.kind, item.id], ["final", 4]);
  assert.equal(q.next(), null);
});

test("a preview that finishes after its sentence was finalised is stale", () => {
  const q = new SendQueue();
  q.addPartial(7, pcm(1));
  const inFlight = q.next();
  assert.equal(q.isStale(inFlight), false);
  q.addFinal(7, pcm(5));
  assert.equal(q.isStale(inFlight), true);                 // result must be thrown away
  assert.equal(q.isStale({ kind: "partial", id: 8 }), false); // next sentence's preview is fine
  assert.equal(q.isStale({ kind: "final", id: 7 }), false);   // finals are never stale
});

test("finals are never dropped by previews, and a backlog keeps only the newest finals", () => {
  const q = new SendQueue(2);
  q.addFinal(1, pcm(1)); q.addFinal(2, pcm(2)); q.addFinal(3, pcm(3));
  assert.deepEqual([q.next().id, q.next().id, q.next()], [2, 3, null]);
});

test("clear empties everything", () => {
  const q = new SendQueue();
  q.addFinal(1, pcm(1)); q.addPartial(2, pcm(1)); q.clear();
  assert.equal(q.next(), null);
});

import { buildUrl } from "./sendqueue.js";

test("request address: language and context are encoded; previews never ask to save", () => {
  const base = "http://h/translate";
  assert.equal(buildUrl(base, { lang: "de", ctx: "a b&c", kind: "final", save: false }), "http://h/translate?lang=de&ctx=a%20b%26c");
  assert.equal(buildUrl(base, { lang: "es", ctx: "", kind: "partial", save: true }), "http://h/translate?lang=es&ctx=&partial=1");
  assert.equal(buildUrl(base, { lang: "es", ctx: "", kind: "final", save: true }), "http://h/translate?lang=es&ctx=&save=1");
});

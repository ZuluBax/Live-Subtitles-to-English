import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const manifest = JSON.parse(readFileSync(new URL("./manifest.json", import.meta.url), "utf8"));

test("the public name and description do not use the Twitch trademark", () => {
  assert.equal(manifest.name, "Live Subtitles to English");
  for (const text of [manifest.name, manifest.description, manifest.action.default_title]) {
    assert.doesNotMatch(text, /twitch/i, text);
  }
});

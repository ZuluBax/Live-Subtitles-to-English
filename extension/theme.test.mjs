import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { themeFor } from "./theme.js";

test("saved choice wins; otherwise follow the computer", () => {
  assert.equal(themeFor("dark", false), "dark");
  assert.equal(themeFor("light", true), "light");
  assert.equal(themeFor(undefined, true), "dark");
  assert.equal(themeFor(undefined, false), "light");
  assert.equal(themeFor("junk", true), "dark"); // unknown saved value is ignored
});

// WCAG contrast of the real colours written in popup.html
const lum = (hex) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const ratio = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const html = readFileSync(new URL("./popup.html", import.meta.url), "utf8");
const block = (re) => { const m = html.match(re); assert.ok(m, "block not found: " + re); return Object.fromEntries([...m[1].matchAll(/--(\w+):\s*(#[0-9a-fA-F]{6})/g)].map((x) => [x[1], x[2]])); };

for (const [name, vars] of [
  ["light", block(/:root\s*\{([^}]*)\}/)],
  ["dark (data-theme)", block(/:root\[data-theme="dark"\]\s*\{([^}]*)\}/)],
  ["dark (system)", block(/prefers-color-scheme: dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{([^}]*)\}/)],
]) {
  test(`${name}: text is readable (4.5:1) and control edges are visible (3:1)`, () => {
    for (const k of ["fg", "hint"]) assert.ok(ratio(vars[k], vars.bg) >= 4.5, `${k} on bg ${ratio(vars[k], vars.bg).toFixed(2)}`);
    assert.ok(ratio(vars.fg, vars.ctl) >= 4.5, "text on controls");
    assert.ok(ratio(vars.border, vars.bg) >= 3, `border ${ratio(vars.border, vars.bg).toFixed(2)}`);
  });
}

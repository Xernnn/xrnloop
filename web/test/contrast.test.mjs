// Words can be read: 4.5 to 1 on what they stand on, in each theme (app.js, habitColors; the
// colours of style.css). A habit's own colour stays as it is for its marks and bars.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fresh, made } from "./dom.mjs";
import { openApp } from "./app.mjs";
import * as L from "../loop.js";

const css = readFileSync(new URL("../style.css", import.meta.url), "utf8");
/** A theme's colours as style.css has them, by name. */
function theme(name) {
  const block = css.slice(css.indexOf(`:root[data-theme="${name}"]`));
  return Object.fromEntries([...block.slice(0, block.indexOf("}")).matchAll(/--([\w-]+): (#[0-9a-f]{6})/g)].map(([, k, v]) => [k, v]));
}
const THEMES = ["light", "dark", "black"];

const parts = (hex) => [16, 8, 0].map((s) => (parseInt(hex.slice(1), 16) >> s) & 255);
function lum(hex) {
  const [r, g, b] = parts(hex).map((c) => ((c /= 255) <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function ratio(a, b) {
  const [dark, light] = [lum(a), lum(b)].sort((x, y) => x - y);
  return (light + 0.05) / (dark + 0.05);
}
const mix = (a, b, share) => `#${parts(a).map((c, i) => Math.round(c * share + parts(b)[i] * (1 - share)).toString(16).padStart(2, "0")).join("")}`;
const readable = (ink, ground, what) => assert.ok(ratio(ink, ground) >= 4.5, `${what}: ${ink} on ${ground} is ${ratio(ink, ground).toFixed(2)}`);

test("a habit's name and figures can be read in every colour, and words on its colour too", async () => {
  const { app } = await openApp([], []);
  for (const name of THEMES) {
    app.prefs.theme = name;
    const t = theme(name);
    const row = t.row ?? t.surface;
    const hovered = mix(t["surface-2"], row, 0.45); // as a row under the pointer
    for (let color = 0; color < 20; color++) {
      const c = app.habitColors({ data: { color } });
      for (const ground of [row, hovered, t.surface, t.bg]) readable(c["--ct"], ground, `${name}, colour ${color}`);
      readable(c["--on-c"], c["--c"], `${name}, on colour ${color}`);
    }
  }
  app.prefs.theme = "light";
  assert.equal(app.habitColors({ data: { color: 4 } })["--c"], "#F9A825", "its marks and bars keep the colour picked");
  assert.equal(app.habitColors({ data: { color: 12 } })["--ct"], "#303F9F", "and words that can be read already, too");
  assert.equal(app.habitColors({ data: { color: 4, archived: true } })["--ct"], "var(--muted)");
});

test("so can the page's own words and buttons", () => {
  for (const name of THEMES) {
    const t = theme(name);
    for (const ground of ["bg", "surface", "surface-2"]) for (const ink of ["text", "muted"]) readable(t[ink], t[ground], `${name}, ${ink} on ${ground}`);
    for (const ink of ["accent", "blocked", "earned"]) readable(t[ink], t.surface, `${name}, ${ink}`);
    readable(t["on-accent"], t.accent, `${name}, New`);
  }
});

test("the number on a day of a habit's calendar takes the ink for what is under it", async () => {
  const read = { uuid: "read", data: { name: "Read", type: 0, freqNum: 1, freqDen: 1, color: 0 } };
  const { app, habit } = await openApp([read], [{ habit: "read", date: L.dayStr(L.todayNum()), value: L.YES_MANUAL, notes: "" }]);
  fresh();
  app.habitView(habit("read"));
  // As a style, which style.css's own fill for the card's words can't win over.
  const inks = made.filter((n) => n.tagName === "text" && n.class === "dn").map((n) => n.style.fill);
  assert.ok(inks.length > 200);
  assert.deepEqual(inks.filter((ink) => ink !== "var(--muted)"), [app.habitColors(habit("read"))["--on-c"]]);
});

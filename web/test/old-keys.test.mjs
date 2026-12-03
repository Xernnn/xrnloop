// The app was xrnloops until 2026-11-30. Its page moved what a browser kept under "xrnloops." to
// "xrnloop." on the first load after the rename; every browser has loaded it since, so the page
// reads its own keys only. The one key still under the old name is the password a page from
// before the cookie kept: boot() trades it for the cookie and deletes it.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { openApp, store } from "./app.mjs";

const OLD = "xrnloops.";

test.beforeEach(() => store.clear());

test("settings and writes under the old name aren't read", async () => {
  store.set(OLD + "prefs", JSON.stringify({ tap: "cycle", todayRight: false, theme: "dark" }));
  store.set(OLD + "pending", JSON.stringify({ habits: [], entries: [{ habit: "h1", date: "2026-11-11", value: 2, notes: "", mtime: 5 }] }));
  const { app } = await openApp([], []);
  assert.deepEqual([app.prefs.tap, app.prefs.todayRight, app.prefs.theme], ["tick", true, "system"]);
  assert.deepEqual(app.state.pending.entries, []);
  assert.equal(store.get("xrnloop.prefs"), undefined);
});

test("the theme before the first paint comes from this name's settings only", () => {
  const html = readFileSync(new URL("../index.html", import.meta.url), "utf8");
  const script = [...html.matchAll(/<script>([^<]*)<\/script>/g)].map(([, s]) => s).find((s) => s.includes("theme"));
  const paint = (kept) => {
    const dataset = {};
    vm.runInNewContext(script, {
      JSON,
      localStorage: { getItem: (key) => kept[key] ?? null },
      document: { documentElement: { dataset } },
    });
    return dataset.theme;
  };
  assert.equal(paint({ "xrnloop.prefs": JSON.stringify({ theme: "dark" }) }), "dark");
  assert.equal(paint({ [OLD + "prefs"]: JSON.stringify({ theme: "dark" }) }), undefined);
});

test("a password an older page kept stays where boot() looks for it", async () => {
  store.set(OLD + "auth", "Basic YWxleDpzZWNyZXQ=");
  await openApp([], []);
  assert.equal(store.get(OLD + "auth"), "Basic YWxleDpzZWNyZXQ=", "the server never answers here, so it isn't traded yet");
  assert.equal(store.get("xrnloop.auth"), undefined);
});

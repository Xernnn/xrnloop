// The app was xrnloops until 2026-11-30, and a browser keeps what this page stored under
// "xrnloops." (app.js, moveOldKeys): its settings, the phone's day, its account and the writes it
// hadn't sent yet each move to the new key once, and none is lost or crosses to another account.
import test from "node:test";
import assert from "node:assert/strict";
import { DAY, openApp, store } from "./app.mjs";

const OLD = "xrnloops."; // the old name, which only this move still reads
const day = (habit, value, mtime) => ({ habit, date: DAY, value, notes: "", mtime });
const queue = (...entries) => JSON.stringify({ habits: [], entries });
const left = () => [...store.keys()].filter((k) => k.startsWith(OLD));
const byHabit = (app) => Object.fromEntries(app.state.pending.entries.map((e) => [e.habit, e.value]));

test.beforeEach(() => store.clear());

test("what the old page kept moves to the new keys", async () => {
  store.set(OLD + "prefs", JSON.stringify({ tap: "cycle", todayRight: false, theme: "dark" }));
  store.set(OLD + "dayStartHour", "3");
  store.set(OLD + "pendingOwner", JSON.stringify("alex"));
  store.set(OLD + "pending", queue(day("h1", 2, 5)));
  const { app } = await openApp([], []);
  assert.deepEqual([app.prefs.tap, app.prefs.todayRight, app.prefs.theme], ["cycle", false, "dark"]);
  assert.equal(store.get("xrnloop.dayStartHour"), "3");
  assert.deepEqual(byHabit(app), { h1: 2 }, "the unsent write goes out from here");
  assert.deepEqual(left(), []);
});

test("a queue under both names keeps the newer write of each day", async () => {
  store.set("xrnloop.pending", queue(day("h1", 0, 4), day("h2", 2, 9)));
  store.set(OLD + "pendingOwner", JSON.stringify("alex"));
  store.set(OLD + "pending", queue(day("h1", 2, 5), day("h2", 0, 8), day("h3", 2, 1)));
  const { app } = await openApp([], []);
  assert.deepEqual(byHabit(app), { h1: 2, h2: 2, h3: 2 });
  assert.deepEqual(left(), []);
});

test("the new keys win over the old, and another account's writes are dropped", async () => {
  store.set("xrnloop.prefs", JSON.stringify({ theme: "black" }));
  store.set("xrnloop.pending", queue(day("h1", 0, 4)));
  store.set(OLD + "prefs", JSON.stringify({ theme: "light" }));
  store.set(OLD + "pendingOwner", JSON.stringify("sam"));
  store.set(OLD + "pending", queue(day("h2", 2, 5)));
  const { app } = await openApp([], []); // signed in as alex
  assert.equal(app.prefs.theme, "black");
  assert.deepEqual(byHabit(app), { h1: 0 });
  assert.deepEqual(left(), []);
});

test("a password an older page kept stays where boot() looks for it", async () => {
  store.set(OLD + "auth", "Basic YWxleDpzZWNyZXQ=");
  await openApp([], []);
  assert.equal(store.get(OLD + "auth"), "Basic YWxleDpzZWNyZXQ=", "the server never answers here, so it isn't traded yet");
  assert.equal(store.get("xrnloop.auth"), undefined);
});

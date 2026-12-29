// A page nobody is looking at asks for nothing (app.js, untilSeen): every open tab held two
// requests at the server day and night, each asked again every 25 s.
import test from "node:test";
import assert from "node:assert/strict";
import { store } from "./app.mjs";
import { FakeNode } from "./dom.mjs";

const root = new FakeNode("main");
root.replaceChildren = (...children) => void (root.children = children);
document.getElementById = (id) => (id === "app" ? root : null);

const page = new EventTarget();
document.addEventListener = page.addEventListener.bind(page);
document.removeEventListener = page.removeEventListener.bind(page);
const look = (state) => {
  document.visibilityState = state;
  page.dispatchEvent(new Event("visibilitychange"));
};

/** What was asked, and how to answer the polls being held: with nothing new, as after 25 s. */
let asked = [];
let held = [];
globalThis.fetch = (url) => {
  const u = new URL(url);
  const what = u.pathname.replace(/^\/(xrnloop\/api\/)?/, "") + u.search;
  const feed = { seq: 1, more: false, habits: [], entries: [], epoch: 7, dayStartHour: 0 };
  const links = u.pathname.endsWith("/state");
  const answer = links
    ? { ok: u.search === "", status: u.search ? 304 : 200, headers: new Headers({ ETag: '"1"' }), json: async () => ({}) }
    : { ok: true, status: 200, json: async () => feed };
  if (u.search.includes("wait=")) asked.push(what);
  if (!u.search.includes("wait=25")) return Promise.resolve(answer);
  return new Promise((resolve) => held.push(() => resolve(answer)));
};
const settle = async () => {
  for (let i = 0; i < 20; i++) await new Promise(setImmediate);
};
const answered = async () => {
  asked = [];
  held.splice(0).forEach((go) => go());
  await settle();
  return asked;
};

test("a hidden page asks for nothing, and asks at once when it is looked at again", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout", "Date"], now: Date.parse("2026-11-11T12:00:00Z") });
  store.set("xrn.signedIn", "true");
  look("visible");
  const app = await import("../app.js?hidden=1");
  await settle();
  const polls = ["changes?since=1&wait=25&epoch=7", "xrnrule/state?wait=25"];
  assert.deepEqual([...asked].sort(), polls);
  t.mock.timers.setTime(Date.now() + 25000);
  assert.deepEqual((await answered()).sort(), polls, "a page in view asks again");

  look("hidden");
  t.mock.timers.setTime(Date.now() + 25000);
  assert.deepEqual(await answered(), [], "a hidden one doesn't");
  look("hidden");
  await settle();
  assert.deepEqual(asked, []);

  look("visible");
  await settle();
  assert.equal(asked.find((a) => a.startsWith("changes")), "changes?since=1&wait=0&epoch=7", "at once: the day may be a new one");
  assert.deepEqual([...asked].sort(), ["changes?since=1&wait=0&epoch=7", ...polls]);
  assert.equal(app.state.signedIn, true);
});

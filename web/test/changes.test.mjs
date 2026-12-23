// The Changes page (app.js, changesView; XRNLOOP.md, "Putting a day back"): what days said before,
// newest first, and putting one back, which is a write like any other.
import test from "node:test";
import assert from "node:assert/strict";
import { fresh, made } from "./dom.mjs";
import { DAY, openApp, store } from "./app.mjs";
import * as L from "../loop.js";

const WALK = { uuid: "walk", data: { name: "Walk", type: 0, freqNum: 1, freqDen: 1 } };
const RUN = { uuid: "run", data: { name: "Run", type: 1, targetType: 0, targetValue: 5, unit: "km", freqNum: 1, freqDen: 1 } };
const at = (day, hour, minute = 0) => new Date(2026, 10, day, hour, minute).getTime();
const change = (seq, habit, before, after, more = {}) => ({
  seq, at: at(12, 9, seq), habit, date: DAY,
  before: before == null ? null : { value: before, notes: "" }, after: { value: after, notes: "" }, ...more,
});

let asked = [];
let answer = () => new Response("", { status: 404 });
const quiet = globalThis.fetch;

test.beforeEach(() => {
  store.clear();
  asked = [];
  globalThis.fetch = async (url) => {
    const { pathname, search } = new URL(url);
    if (!pathname.endsWith("/api/history")) return quiet();
    asked.push(search);
    return answer(search);
  };
});
test.after(() => (globalThis.fetch = quiet));

const page = (...changes) => () => Response.json({ changes, more: false });
const text = (node) => (typeof node === "string" ? node : node.children.map(text).join(""));
const withClass = (cls) => made.filter((n) => String(n.class ?? "").split(" ").includes(cls));

/** Draws the page once its changes are here, and what it shows of each. */
async function shown(app) {
  app.changesView();
  await new Promise((done) => setTimeout(done, 5));
  fresh();
  app.changesView();
  return withClass("ch-row").map((row) => {
    const [name, day, what, time, action] = row.children;
    const button = action.children[0];
    const sides = what.children.filter((n) => String(n.class ?? "").startsWith("cell"));
    return {
      name: text(name), day: text(day), what: what["aria-label"], time: text(time), button,
      sides: sides.map((n) => n.class), bolts: sides.map((n) => n.children.some((c) => String(c.class).includes("bolt"))),
    };
  });
}

test("each change says the habit, the day, before and after as the list draws them, and when", async () => {
  const { app } = await openApp([WALK, RUN], [
    { habit: "walk", date: DAY, value: L.YES_MANUAL, notes: "", seq: 7, auto: "steps" }, { habit: "run", date: DAY, value: 6000, notes: "", seq: 6 }]);
  answer = page(
    { ...change(7, "walk", L.NO, L.YES_MANUAL), after: { value: L.YES_MANUAL, notes: "", auto: "steps" } },
    change(6, "run", null, 6000));
  const [walk, run] = await shown(app);
  assert.deepEqual([walk.name, walk.what, walk.time], ["Walk", "Not done → Done", "09:07"]);
  assert.match(walk.day, /11/, "the day it is about, not the day it was made");
  assert.deepEqual([walk.sides, walk.bolts], [["cell no", "cell yes"], [false, true]]);
  assert.deepEqual([run.what, run.sides], ["Not entered → 6 km", ["cell num unknown", "cell num met"]]);
  assert.equal(withClass("card").length, 1, "both made on the 12th");
});

test("putting back writes the old value and note, made from the version shown", async () => {
  const { app } = await openApp([WALK], [{ habit: "walk", date: DAY, value: L.NO, notes: "", seq: 9 }]);
  answer = page(change(9, "walk", null, L.NO, { before: { value: L.YES_MANUAL, notes: "in the rain" } }));
  const [row] = await shown(app);
  row.button.click();
  const { mtime, ...sent } = JSON.parse(store.get("xrnloop.pending")).entries[0];
  assert.deepEqual(sent, { habit: "walk", date: DAY, value: L.YES_MANUAL, notes: "in the rain", baseSeq: 9 });
  assert.ok(mtime > 1);
  assert.deepEqual(withClass("toast").map(text), ["Put back"]);
});

test("a day that had no entry goes back to not entered", async () => {
  const { app, sent } = await openApp([RUN], [{ habit: "run", date: DAY, value: 6000, notes: "", seq: 3 }]);
  app.putBack(change(3, "run", null, 6000));
  assert.deepEqual(sent("run"), { value: L.UNKNOWN, notes: "" });
});

test("a flick after a put-back that hasn't gone out isn't tied to the old version", async () => {
  const { app, habit } = await openApp([WALK], [{ habit: "walk", date: DAY, value: L.NO, notes: "", seq: 9 }]);
  app.putBack(change(9, "walk", L.YES_MANUAL, L.NO));
  app.checkChoices(habit("walk"), DAY).left.run();
  const [queued] = JSON.parse(store.get("xrnloop.pending")).entries;
  assert.deepEqual([queued.value, "baseSeq" in queued], [L.SKIP, false]);
});

test("Put back is only there where it would change something", async () => {
  const { app } = await openApp([WALK], [{ habit: "walk", date: DAY, value: L.YES_MANUAL, notes: "", seq: 9 }]);
  answer = page(change(9, "walk", L.NO, L.YES_MANUAL), change(8, "walk", L.YES_MANUAL, L.NO), change(7, "walk", null, L.YES_MANUAL));
  assert.deepEqual((await shown(app)).map((r) => !!r.button), [true, false, true]);
});

test("a deleted habit's changes aren't offered", async () => {
  const { app } = await openApp([WALK, { ...RUN, deleted: true }], []);
  answer = page(change(9, "run", null, 6000), change(8, "gone", null, L.NO));
  assert.deepEqual(await shown(app), []);
  assert.deepEqual(withClass("empty").map(text), ["No changes"]);
});

test("it is asked for once, and again when the feed has moved", async () => {
  const { app } = await openApp([WALK], []);
  answer = page(change(9, "walk", null, L.NO));
  await shown(app);
  await shown(app);
  assert.deepEqual(asked, ["?limit=100"]);
  app.state.seq = 10;
  await shown(app);
  assert.equal(asked.length, 2);
});

test("More reads on from the last one shown", async () => {
  const { app } = await openApp([WALK], []);
  answer = (search) => Response.json(search.includes("before")
    ? { changes: [change(4, "walk", null, L.NO)], more: false } : { changes: [change(5, "walk", L.NO, L.SKIP)], more: true });
  await shown(app);
  made.find((n) => n.tagName === "button" && text(n) === "More").click();
  assert.deepEqual((await shown(app)).map((r) => r.what), ["Not done → Skipped", "Not entered → Not done"]);
  assert.deepEqual(asked, ["?limit=100", "?limit=100&before=5"]);
});

test("without a network it says Offline; an older server has none", async () => {
  const { app } = await openApp([WALK], []);
  answer = () => { throw new TypeError("fetch failed"); };
  await shown(app);
  assert.match(withClass("empty").map(text).join(), /^Offline/);
  answer = () => new Response("not found", { status: 404 });
  app.state.seq = 10;
  await shown(app);
  assert.match(withClass("empty").map(text).join(), /^Not available/);
});

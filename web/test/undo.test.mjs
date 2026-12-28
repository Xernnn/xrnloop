// Undo after a change to a day (app.js, offerUndo, undo): the day gets back exactly what it held,
// as a write like any other, unless something newer is on it.
import test from "node:test";
import assert from "node:assert/strict";
import { fresh } from "./dom.mjs";
import { DAY, openApp, store } from "./app.mjs";
import * as L from "../loop.js";

const READ = { uuid: "read", data: { name: "Read", type: 0, freqNum: 1, freqDen: 1 } };
const RUN = { uuid: "run", data: { name: "Run", type: 1, targetType: 0, targetValue: 5, unit: "km", freqNum: 1, freqDen: 1, step: 1 } };
const on = (habit, value, notes = "", more = {}) => [{ habit, date: DAY, value, notes, ...more }];

const text = (n) => (typeof n === "string" ? n : n.children.map(text).join(""));
/** Runs `change`, and the notice it leaves: its words and its button. */
function notice(change) {
  const find = fresh();
  change();
  const bar = find("div", (n) => n.class === "toast");
  return bar && { says: text(bar.children[0]), undo: () => bar.children[1].click() };
}

test.beforeEach(() => store.clear());

test("a flick is undone to what the day held: a skip, a tick, an amount, each with its note", async () => {
  for (const [habit, before, after] of [["read", L.SKIP, L.YES_MANUAL], ["read", L.YES_MANUAL, L.NO], ["run", 6250, L.SKIP], ["run", L.SKIP, 1000]]) {
    store.clear();
    const { app, habit: get, sent } = await openApp([READ, RUN], on(habit, before, "in the rain"));
    const keys = habit === "read" ? app.checkChoices(get(habit), DAY) : app.numberChoices(get(habit), DAY);
    const pick = after === L.NO ? keys.down : after === L.SKIP ? keys.left : keys.up;
    const bar = notice(() => pick.run());
    assert.deepEqual(sent(habit), { value: after, notes: "in the rain" });
    bar.undo();
    assert.deepEqual(sent(habit), { value: before, notes: "in the rain" });
  }
});

test("it names the habit and what the day says now", async () => {
  const { app, habit } = await openApp([READ, RUN], on("run", 5000));
  assert.equal(notice(() => app.tapDay(habit("read"), DAY)).says, "Read · Done");
  assert.equal(notice(() => app.numberChoices(habit("run"), DAY).up.run()).says, "Run · 6 km");
});

test("a day that had no entry goes back to not entered", async () => {
  const { app, habit, sent } = await openApp([READ], []);
  notice(() => app.tapDay(habit("read"), DAY)).undo();
  assert.deepEqual(sent("read"), { value: L.UNKNOWN, notes: "" });
});

test("what sync brought since stays, even the same value", async () => {
  for (const value of [L.NO, L.YES_MANUAL]) {
    store.clear();
    const { app, habit, sent } = await openApp([READ], on("read", L.SKIP));
    const bar = notice(() => app.tapDay(habit("read"), DAY));
    const made = sent("read");
    app.ingest({ habits: [], entries: [{ habit: "read", date: DAY, value, notes: "", mtime: Date.now() + 60000, seq: 9 }] });
    const after = notice(() => bar.undo());
    assert.equal(app.state.entries.get("read").get(DAY).value, value);
    assert.deepEqual(sent("read"), made, "nothing new to send");
    assert.equal(after.says, "Changed since");
  }
});

test("once the server has the change, undoing names that version, so a newer one there wins", async () => {
  const { app, habit } = await openApp([READ], on("read", L.SKIP, "", { seq: 4 }));
  const bar = notice(() => app.tapDay(habit("read"), DAY));
  const [{ mtime }] = JSON.parse(store.get("xrnloop.pending")).entries;
  app.state.pending.entries = [];
  app.ingest({ habits: [], entries: [{ habit: "read", date: DAY, value: L.YES_MANUAL, notes: "", mtime, seq: 5 }] });
  bar.undo();
  const [queued] = JSON.parse(store.get("xrnloop.pending")).entries;
  assert.deepEqual([queued.value, queued.baseSeq], [L.SKIP, 5]);
  assert.ok(queued.mtime > mtime);
});

test("undoing offers no undo of its own, and neither does a write that changes nothing", async () => {
  const { app, habit } = await openApp([READ], on("read", L.YES_MANUAL));
  const bar = notice(() => app.checkChoices(habit("read"), DAY).left.run());
  assert.equal(notice(() => bar.undo()), undefined);
  assert.equal(notice(() => app.checkChoices(habit("read"), DAY).up.run()), undefined);
});

// ---- deleting a habit -----------------------------------------------------------------------

/** What of a habit itself would go to the server. */
const queued = () => JSON.parse(store.get("xrnloop.pending") ?? "{}").habits ?? [];

/** Presses Delete on the habit's page, and returns the notice. */
function pressDelete(app, habit) {
  const find = fresh();
  app.habitView(habit);
  const button = find("button", (n) => text(n) === "Delete");
  return notice(() => button.click());
}

test("deleting a habit asks nothing and can be undone: it is back as it was, and nobody else heard of it", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  globalThis.confirm = () => assert.fail("no box from the browser");
  const { app, habit } = await openApp([READ, RUN], on("read", L.YES_MANUAL, "in the rain", { seq: 4 }));
  const before = { ...habit("read") };
  const shown = () => text(app.listView());

  const bar = pressDelete(app, habit("read"));
  assert.equal(bar.says, "Read · Deleted");
  assert.doesNotMatch(shown(), /Read/);
  assert.match(shown(), /Run/);
  assert.equal(app.dayCount(L.dayNum(DAY)).due, 1, "nor is it counted");
  assert.deepEqual(queued(), [], "not sent while it can be undone: the phone would drop it, and its place in the list and on the home screen");

  bar.undo();
  t.mock.timers.tick(60_000);
  assert.match(shown(), /Read/);
  assert.deepEqual(habit("read"), before);
  assert.deepEqual(app.state.entries.get("read").get(DAY), { value: L.YES_MANUAL, notes: "in the rain", mtime: 1, seq: 4 });
  assert.deepEqual(queued(), []);
});

test("a deletion goes out once its notice has gone, however it goes", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const gone = {
    "by itself": () => t.mock.timers.tick(60_000),
    "for another notice": (app, habit) => app.numberChoices(habit("run"), DAY).up.run(),
    "with the next deletion": (app, habit) => pressDelete(app, habit("run")),
    "with the page": () => window.dispatchEvent(new Event("pagehide")),
  };
  for (const [how, go] of Object.entries(gone)) {
    store.clear();
    const { app, habit } = await openApp([READ, RUN], []);
    pressDelete(app, habit("read"));
    // The phone's new order comes in meanwhile: the habit stays off the page.
    app.ingest({ habits: [{ ...habit("read"), mtime: 5, data: { ...READ.data, position: 3 } }], entries: [] });
    assert.doesNotMatch(text(app.listView()), /Read/, how);
    go(app, habit);
    const [sent, ...more] = queued();
    assert.deepEqual([sent?.uuid, sent?.deleted, more.length], ["read", true, 0], how);
    assert.equal(sent.data.name, "Read", "whole, as the server keeps it");
    assert.ok(sent.mtime > 5);
  }
});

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

// The list from the keyboard (app.js, DAY_KEYS, dayKey, tickDay, moveOnList): on a day that has
// the keyboard, Space ticks, + and − step, Enter opens the sheet; the arrows or j k h l move.
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../loop.js";
import { DAY, openApp, store } from "./app.mjs";
import { fresh } from "./dom.mjs";

const YES = 2, NO = 0, SKIP = 3, UNKNOWN = -1;

const read = { uuid: "read", data: { name: "Read", type: 0, freqNum: 1, freqDen: 1 } };
const water = { uuid: "water", data: { name: "Water", type: 1, targetType: 0, targetValue: 8, unit: "glasses", freqNum: 1, freqDen: 1, step: 1 } };
const on = (habit, value) => [{ habit, date: DAY, value, notes: "" }];

/** The day's button on the list, and a way to press keys on it. */
function day(app, habit) {
  const find = fresh();
  const cell = app.dayCell(habit, L.dayNum(DAY), false);
  return {
    find,
    key(key, mods = {}) {
      const e = Object.assign(new Event("keydown", { cancelable: true }), { key, ...mods });
      cell.dispatchEvent(e);
      return e.defaultPrevented;
    },
  };
}

test.beforeEach(() => store.clear());

test("Space ticks a yes/no day and ticks it off again, as a click does", async () => {
  const { app, habit, sent } = await openApp([read], []);
  assert.equal(day(app, habit("read")).key(" "), true); // not also a click on the button
  assert.equal(sent("read").value, YES);
  day(app, habit("read")).key(" ");
  assert.equal(sent("read").value, UNKNOWN);
});

test("Space follows \"Tap on a day\" when it cycles", async () => {
  const { app, habit, sent } = await openApp([read], on("read", YES));
  app.prefs.tap = "cycle";
  day(app, habit("read")).key(" ");
  assert.equal(sent("read").value, L.nextToggleValue(YES, false, true));
});

test("+ and − give a yes/no day ✓ and ✗, as the keys up and down do", async () => {
  const { app, habit, sent } = await openApp([read], []);
  day(app, habit("read")).key("+");
  assert.equal(sent("read").value, YES);
  day(app, habit("read")).key("-");
  assert.equal(sent("read").value, NO);
  day(app, habit("read")).key("=");
  assert.equal(sent("read").value, YES);
});

test("+ and − step a number day by the habit's step, never below 0", async () => {
  const { app, habit, sent } = await openApp([{ ...water, data: { ...water.data, step: 0.5 } }], on("water", 3000));
  day(app, habit("water")).key("+");
  assert.equal(sent("water").value, 3500);
  for (let i = 0; i < 9; i++) day(app, habit("water")).key("-");
  assert.equal(sent("water").value, 0);
});

test("Space fills an empty or skipped number day with its target, and empties exactly that", async () => {
  for (const start of [[], on("water", SKIP)]) {
    store.clear();
    const { app, habit, sent } = await openApp([water], start);
    day(app, habit("water")).key(" ");
    assert.equal(sent("water").value, 8000);
    day(app, habit("water")).key(" ");
    assert.equal(sent("water").value, UNKNOWN);
  }
});

test("Space leaves an amount someone entered as it is", async () => {
  const { app, habit, sent } = await openApp([water], on("water", 5000));
  day(app, habit("water")).key(" ");
  assert.equal(sent("water"), undefined);
});

test("Enter opens a number day's sheet, and a yes/no day's keys left open", async () => {
  const { app, habit, sent } = await openApp([water, read], []);
  const num = day(app, habit("water"));
  num.key("Enter");
  assert.ok(num.find("div", (n) => /\bsheet\b/.test(n.class)), "the number sheet");
  assert.equal(sent("water"), undefined);
  const yes = day(app, habit("read"));
  yes.key("Enter");
  assert.ok(yes.find("div", (n) => /\bflick\b/.test(n.class) && /\bsticky\b/.test(n.class)), "the day's keys");
  assert.equal(sent("read"), undefined);
});

test("keys with Ctrl, Alt or Meta are the browser's", async () => {
  const { app, habit, sent } = await openApp([read], []);
  for (const mod of ["ctrlKey", "altKey", "metaKey"]) assert.equal(day(app, habit("read")).key("+", { [mod]: true }), false);
  assert.equal(sent("read"), undefined);
});

test("a move goes a habit or a day at a time and stops at the list's edges", async () => {
  const { app } = await openApp([], []);
  assert.deepEqual(app.moveOnList([0, 3], [1, 0], 4, 7), [1, 3]);
  assert.deepEqual(app.moveOnList([0, 3], [-1, 0], 4, 7), [0, 3]);
  assert.deepEqual(app.moveOnList([3, 6], [1, 0], 4, 7), [3, 6]);
  assert.deepEqual(app.moveOnList([2, 6], [0, 1], 4, 7), [2, 6]);
  assert.deepEqual(app.moveOnList([2, 0], [0, -1], 4, 7), [2, 0]);
  assert.deepEqual(app.moveOnList([2, 4], [0, -1], 4, 7), [2, 3]);
});

test("the Enter that opens a yes/no day's keys goes no further, where the keys would take it as a pick", async () => {
  const { app, habit, sent } = await openApp([read], on("read", YES));
  const find = fresh();
  const cell = app.dayCell(habit("read"), L.dayNum(DAY), false);
  const e = Object.assign(new Event("keydown", { cancelable: true, bubbles: true }), { key: "Enter" });
  cell.dispatchEvent(e);
  assert.ok(find("div", (n) => /\bflick\b/.test(n.class)));
  assert.equal(e.cancelBubble, true);
  assert.equal(sent("read"), undefined);
});

const text = (n) => (n instanceof Node ? n.children.map(text).join("") : String(n));

test("a habit's name on the list is a link to its page, so the keyboard gets there", async () => {
  const { app } = await openApp([read, water], []);
  const find = fresh();
  app.listView();
  const name = find("a", (n) => text(n) === "Read");
  assert.equal(name?.href, "#/habit/read");
  assert.equal(name["data-key"], "read", "and keeps the keyboard when the list is drawn again");
});

test("a day says what it holds to a screen reader, not only which it is", async () => {
  const { app, habit } = await openApp([read, water, { uuid: "gym", data: { name: "Gym", type: 0, freqNum: 1, freqDen: 7 } }],
    [...on("water", 6000), { habit: "gym", date: "2026-11-10", value: YES, notes: "" }]);
  const says = (uuid) => day(app, habit(uuid)).find("button")["aria-label"];
  assert.match(says("read"), /^Read, .*2026 · Not entered$/);
  for (const [value, word] of [[YES, "Done"], [NO, "Not done"], [SKIP, "Skipped"]]) {
    app.ingest({ habits: [], entries: [{ ...on("read", value)[0], mtime: 2 }] });
    assert.ok(says("read").endsWith(` · ${word}`), word);
  }
  assert.ok(says("water").endsWith(" · 6 glasses"));
  assert.ok(says("gym").endsWith(" · Done"), "the week's goal covers it");
});

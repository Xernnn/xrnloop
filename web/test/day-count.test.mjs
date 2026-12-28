// "5/8" at the top of the list (app.js, dayCount), on the samples the phone's test reads too
// (DayCountTest.kt), so the two agree. `now` is the time on the clock, `dayStart` the hour the
// habit day begins.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fresh, made } from "./dom.mjs";
import { openApp, store } from "./app.mjs";
import * as L from "../loop.js";

const cases = JSON.parse(readFileSync(new URL("day-count-cases.json", import.meta.url), "utf8"));
const realNow = Date.now;

test.beforeEach(() => store.clear());
test.afterEach(() => {
  Date.now = realNow;
  L.setDayStartHour(0);
});

/** The app at a sample's moment, holding its habits. */
async function at({ now, dayStart, habits }) {
  Date.now = () => new Date(now).getTime();
  const { app } = await openApp(
    habits.map(({ days, ...data }, i) => ({ uuid: `h${i}`, data: { position: i, color: 8, unit: "", ...data } })),
    habits.flatMap(({ days }, i) => Object.entries(days).map(([date, value]) => ({ habit: `h${i}`, date, value, notes: "" }))));
  L.setDayStartHour(dayStart);
  return app;
}

for (const sample of cases) {
  test(sample.name, async () => {
    const app = await at(sample);
    assert.deepEqual(app.dayCount(), { done: sample.done, due: sample.due });
  });
}

const shown = () => made.filter((n) => n.class === "today-label").map((n) => n.children.filter(Boolean).map((c) => c.children?.join("") ?? "").join(" ").trim());

// The review's "Done" counts the goals already met too: 6/12 on a day the list had as "Today 4/10".
test("the list says what it counts, the habits due, and Today when nothing is", async () => {
  document.documentElement.clientWidth = 1280;
  const app = await at(cases[0]);
  fresh();
  app.listView();
  assert.deepEqual(shown(), ["Due 1/3"]);
  app.state.habits.clear();
  fresh();
  app.listView();
  assert.deepEqual(shown(), ["Today"]);
});

test("a deleted habit isn't counted", async () => {
  const app = await at(cases[0]);
  app.state.habits.get("h2").deleted = true;
  assert.deepEqual(app.dayCount(), { done: 1, due: 2 });
});

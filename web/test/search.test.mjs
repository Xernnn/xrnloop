// Finding a habit in the list (app.js, openSearch, found): / opens a box in the bar, and the list
// keeps the habits whose name or question holds what is typed, as the phone's search does
// (HabitMatcher).
import test from "node:test";
import assert from "node:assert/strict";
import { fresh, made } from "./dom.mjs";
import { openApp, store } from "./app.mjs";

const habit = (uuid, name, question = "", position = 0) =>
  ({ uuid, data: { name, question, position, description: "a note nobody sees: piano", type: 0, color: 8, freqNum: 1, freqDen: 1 } });
const HABITS = [habit("read", "Read"), habit("walk", "Đi bộ", "Did you walk today?", 1), habit("water", "Water", "", 2)];

const quiet = document.querySelectorAll;
document.querySelector = () => null;
document.documentElement.clientWidth = 1280;
document.getElementById = () => ({ replaceChildren() {} });

/** The list with the search open: `type` gives the rows left, by uuid, and whether it says there are none. */
async function searching() {
  store.clear();
  const { app } = await openApp(HABITS, []);
  fresh();
  app.openSearch();
  const box = made.find((n) => n["data-key"] === "search");
  const list = () => {
    fresh();
    app.listView();
    return made.filter((n) => /\bhabitrow\b/.test(n.class));
  };
  const rows = list();
  for (const row of rows) row.dataset.habit = row["data-habit"];
  document.querySelectorAll = (what) => (what === ".list .habitrow" ? rows : []);
  return {
    list,
    box,
    type(text) {
      box.value = text;
      box.dispatchEvent(new Event("input"));
      return rows.filter((n) => !n.hidden).map((n) => n["data-habit"]);
    },
  };
}
test.after(() => (document.querySelectorAll = quiet));

test("the name or the question, in any case, with the spaces around it off", async () => {
  const { type } = await searching();
  assert.deepEqual(type("wa"), ["walk", "water"]);
  assert.deepEqual(type(" READ "), ["read"]);
  assert.deepEqual(type("đi"), ["walk"]);
  assert.deepEqual(type("piano"), []); // not the notes, which nothing shows
  assert.deepEqual(type(""), ["read", "walk", "water"]);
});

test("a redraw for data that arrives keeps what is searched for", async () => {
  const { type, list } = await searching();
  type("water");
  assert.deepEqual(list().filter((n) => !n.hidden).map((n) => n["data-habit"]), ["water"]);
  assert.ok(!made.some((n) => n.children.includes("No habits found") && !n.hidden));
  type("nothing");
  list();
  assert.ok(made.some((n) => n.children.includes("No habits found") && !n.hidden));
});

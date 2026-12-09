// A day one of the server's own rules wrote carries a small bolt (app.js, dayContent; XRNLOOP.md,
// "Where a tick came from"), as the phone's list draws it (CheckmarkButtonView, XrnAutoMarks).
import test from "node:test";
import assert from "node:assert/strict";
import "./dom.mjs";
import { DAY, openApp, store } from "./app.mjs";
import * as L from "../loop.js";

test.beforeEach(() => store.clear());

const SCALE = { uuid: "scale", data: { name: "Weigh in", type: 0, freqNum: 1, freqDen: 1 } };
const day = L.dayNum(DAY);
/** What the day shows: its class, and whether a bolt is in it. */
const shown = (app, habit) => {
  const [cls, content] = app.dayContent(habit, day);
  const bolt = [content].flat().some((node) => node?.tagName === "svg" && String(node.class).split(" ").includes("bolt"));
  return { cls, bolt };
};

test("a tick the server's rule wrote has a bolt; one made by hand has none", async () => {
  const { app, habit } = await openApp([SCALE, { ...SCALE, uuid: "walk" }], [
    { habit: "scale", date: DAY, value: L.YES_MANUAL, notes: "", auto: "weight" },
    { habit: "walk", date: DAY, value: L.YES_MANUAL, notes: "" }]);
  assert.deepEqual(shown(app, habit("scale")), { cls: "yes srv", bolt: true });
  assert.deepEqual(shown(app, habit("walk")), { cls: "yes", bolt: false });
});

test("a day the rule closed as missed has the bolt on its cross", async () => {
  const { app, habit } = await openApp([SCALE], [{ habit: "scale", date: DAY, value: L.NO, notes: "", auto: "weight" }]);
  assert.deepEqual(shown(app, habit("scale")), { cls: "no srv", bolt: true });
});

test("changing the day here takes the bolt off at once, and nothing of it is sent", async () => {
  const { app, habit, sent } = await openApp([SCALE], [{ habit: "scale", date: DAY, value: L.YES_MANUAL, notes: "", auto: "weight" }]);
  app.checkChoices(habit("scale"), DAY).down.run();
  app.checkChoices(habit("scale"), DAY).up.run();
  assert.deepEqual(shown(app, habit("scale")), { cls: "yes", bolt: false }, "ticked again by hand: yours now");
  const queued = JSON.parse(store.get("xrnloop.pending")).entries.find((e) => e.habit === "scale");
  assert.equal("auto" in queued, false);
  assert.deepEqual(sent("scale"), { value: L.YES_MANUAL, notes: "" });
});

test("the server's newer copy of the day decides: without auto, no bolt", async () => {
  const { app, habit, fromServer } = await openApp([SCALE], [{ habit: "scale", date: DAY, value: L.YES_MANUAL, notes: "", auto: "weight" }]);
  fromServer("scale", L.YES_MANUAL);
  assert.deepEqual(shown(app, habit("scale")), { cls: "yes", bolt: false });
});

test("only a source name counts as a mark", async () => {
  const { app, habit } = await openApp([SCALE], [{ habit: "scale", date: DAY, value: L.YES_MANUAL, notes: "", auto: "" }]);
  assert.equal(shown(app, habit("scale")).bolt, false);
  app.ingest({ habits: [], entries: [{ habit: "scale", date: DAY, value: L.YES_MANUAL, notes: "", mtime: 3, auto: 1 }] });
  assert.equal(shown(app, habit("scale")).bolt, false);
});

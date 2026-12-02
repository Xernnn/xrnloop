// "Today" with the day starting past midnight (loop.js, todayNum), on the days a clock moves. The
// phone and the server count the day start on the wall clock (computeToday; the server's
// auto_round): with "Extend the day past midnight", today begins at 03:00 on the clock, whatever
// happened at 02:00. Three hours of real time before 03:30 on the morning clocks go forward is
// 23:30 the day before, and the web app took it for yesterday until 04:00.
import test from "node:test";
import assert from "node:assert/strict";
import * as L from "../loop.js";

/** todayNum at [iso] in [zone], as a date. */
function todayAt(iso, zone, startHour) {
  const tz = process.env.TZ, now = Date.now;
  process.env.TZ = zone;
  Date.now = () => Date.parse(iso);
  L.setDayStartHour(startHour);
  try {
    return L.dayStr(L.todayNum());
  } finally {
    L.setDayStartHour(0);
    Date.now = now;
    if (tz === undefined) delete process.env.TZ;
    else process.env.TZ = tz;
  }
}

test("the day starts at 3 on the clock on the morning clocks go forward", () => {
  // New York, 8 March 2026: 02:00 became 03:00.
  assert.equal(todayAt("2026-03-08T06:59:00Z", "America/New_York", 3), "2026-03-07"); // 01:59 EST
  assert.equal(todayAt("2026-03-08T07:00:00Z", "America/New_York", 3), "2026-03-08"); // 03:00 EDT
  assert.equal(todayAt("2026-03-08T07:30:00Z", "America/New_York", 3), "2026-03-08"); // 03:30 EDT
});

test("the day starts at 3 on the clock on the morning clocks go back", () => {
  // New York, 1 November 2026: 02:00 became 01:00, so 01:00 to 02:00 came twice.
  assert.equal(todayAt("2026-11-01T05:30:00Z", "America/New_York", 3), "2026-10-31"); // 01:30 EDT
  assert.equal(todayAt("2026-11-01T06:30:00Z", "America/New_York", 3), "2026-10-31"); // 01:30 EST
  assert.equal(todayAt("2026-11-01T07:30:00Z", "America/New_York", 3), "2026-10-31"); // 02:30 EST
  assert.equal(todayAt("2026-11-01T08:00:00Z", "America/New_York", 3), "2026-11-01"); // 03:00 EST
});

test("without a later start, today is the date on the clock", () => {
  assert.equal(todayAt("2026-03-08T05:30:00Z", "America/New_York", 0), "2026-03-08"); // 00:30 EST
  assert.equal(todayAt("2026-03-08T04:59:00Z", "America/New_York", 0), "2026-03-07"); // 23:59 EST
  assert.equal(todayAt("2026-11-01T04:30:00Z", "America/New_York", 0), "2026-11-01"); // 00:30 EDT
});

# Copyright (C) 2026 the xrnrule authors
#
# This file is part of Loop Habit Tracker (the xrnloop fork). GPLv3 or later; see
# xrnloop-sync.py for the notice.
"""Tests for xrnloop-sync.py: Loop's rules (checked against uhabits-core's EntryListTest), the
last-writer-wins store, and the HTTP layer.

    python3 -m unittest server/test_xrnloop_sync.py     (from the repo root)
"""
import base64
import collections
import concurrent.futures
import datetime
import hashlib
import gzip
import hashlib
import http.client
import http.server
import importlib.util
import io
import json
import os
import random
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("xrnloop_sync", os.path.join(HERE, "xrnloop-sync.py"))
srv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(srv)

NO, YES_MANUAL, SKIP = 0, 2, 3  # as Entry has them in uhabits-core

class AutoTest(unittest.TestCase):
    """Habits that tick themselves from what a personal hub knows of the day (auto_round)."""

    START = 3  # the habit day starts at 03:00, as "Extend the day past midnight" sets it

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = srv.Store(os.path.join(self.tmp.name, "loop.sqlite"))
        self.store.apply({"dayStartHour": self.START, "habits": [
            {"uuid": "scale", "mtime": 1, "data": {"name": "\u2696\ufe0f"}},
            {"uuid": "plan", "mtime": 1, "data": {"name": "Plan the day"}},
            {"uuid": "spend", "mtime": 1, "data": {"name": "Log spending"}},
            {"uuid": "pantry", "mtime": 1, "data": {"name": "Pantry"}},
            {"uuid": "water", "mtime": 1, "data": {"name": "Water", "type": 1}},
        ]})
        self.now = datetime.datetime(2026, 11, 14, 21, 0)  # the habit day 2026-11-14
        self.asked = []

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    @staticmethod
    def at(day, hour, minute=0):
        """A time on this machine's clock, as the hub writes it."""
        return datetime.datetime(2026, 11, day, hour, minute).astimezone().isoformat()

    def round(self, rules, answers, now=None):
        def fetch(path):
            self.asked.append(path)
            answer = answers[path.split("?")[0]]
            if isinstance(answer, Exception):
                raise answer
            return answer
        return srv.auto_round(self.store, rules, fetch, now or self.now)

    def fail(self, path):
        raise AssertionError(f"asked for {path}")

    def value(self, habit, day):
        entry = self.store.entry(habit, day)
        return entry["value"] if entry else None

    def test_a_weighing_ticks_its_habit_day(self):
        rules = [{"habit": "scale", "from": "weight"}]
        weighings = {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 7, 5), "kg": 72.3}]}}
        wrote, problems = self.round(rules, weighings)
        self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"))
        self.assertEqual((["weight 2026-11-14 yes"], []), (wrote, problems))
        self.assertEqual(["/api/v1/health/weight?from=2026-11-14&to=2026-11-15"], self.asked)
        self.assertEqual(([], []), srv.auto_round(self.store, rules, self.fail, self.now), "today is settled: nothing is asked")

    def test_before_the_day_starts_is_still_the_day_before(self):
        rules = [{"habit": "scale", "from": "weight"}]
        early = {"/api/v1/health/weight": {"weighings": [{"at": self.at(15, 1, 30)}]}}
        self.round(rules, early, now=datetime.datetime(2026, 11, 15, 1, 40))
        self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"), "01:30 on the 15th is the 14th's")
        self.assertIsNone(self.value("scale", "2026-11-15"))
        self.round(rules, early, now=datetime.datetime(2026, 11, 15, 9, 0))
        self.assertIsNone(self.value("scale", "2026-11-15"), "and not the 15th's, once that has begun")

    def test_the_day_starts_at_its_hour_on_the_clock_when_the_clock_moves(self):
        # As the phone (computeToday) and the web app (todayNum) count it: 03:00 on the wall clock,
        # not three hours of real time after midnight, which differ on the mornings clocks move.
        old = os.environ.get("TZ")
        os.environ["TZ"] = "America/New_York"
        time.tzset()
        try:
            rules = [{"habit": "scale", "from": "weight"}]
            # 8 March 2026: 02:00 became 03:00. A weighing at 03:10 is the 8th's, at 03:30.
            weighed = {"/api/v1/health/weight": {"weighings": [{"at": "2026-03-08T03:10:00-04:00"}]}}
            self.round(rules, weighed, now=datetime.datetime(2026, 3, 8, 3, 30))
            self.assertEqual(YES_MANUAL, self.value("scale", "2026-03-08"))
            self.assertIsNone(self.value("scale", "2026-03-07"))
            # 1 November 2026: 02:00 became 01:00. At 02:30 it is still the 31st's day, which
            # began at 03:00 on the 31st and is 25 hours long.
            weighed = {"/api/v1/health/weight": {"weighings": [{"at": "2026-11-01T02:10:00-05:00"}]}}
            self.round(rules, weighed, now=datetime.datetime(2026, 11, 1, 2, 30))
            self.assertEqual(YES_MANUAL, self.value("scale", "2026-10-31"))
            self.assertIsNone(self.value("scale", "2026-11-01"))
        finally:
            if old is None:
                del os.environ["TZ"]
            else:
                os.environ["TZ"] = old
            time.tzset()

    def test_a_day_that_is_over_is_never_written(self):
        # The first version looked three days back: half an hour after it was turned on it made
        # ticks of four days that had been marked "no" by hand, because the calendar and the
        # wallet now showed them done. A finished day keeps what it says.
        self.store.apply({"entries": [
            {"habit": "plan", "date": "2026-11-13", "value": NO, "notes": "", "mtime": 5},
            {"habit": "spend", "date": "2026-11-12", "value": NO, "notes": "", "mtime": 5}]})
        seq = self.store.seq()
        done = {"/api/v1/calendar": {"ready": True, "events": [
                    {"allDay": False, "start": self.at(13, 8), "end": self.at(13, 18)}]},
                "/api/v1/money/transactions": {"transactions": [{"at": self.at(12, 9)}, {"at": self.at(13, 9)}]},
                "/api/v1/health/weight": {"weighings": [{"at": self.at(13, 7)}]}}
        rules = [{"habit": "plan", "from": "calendar"}, {"habit": "spend", "from": "money"},
                 {"habit": "scale", "from": "weight", "missed": "no"}]
        self.assertEqual(([], []), self.round(rules, done))
        self.assertEqual(NO, self.value("plan", "2026-11-13"))
        self.assertEqual(NO, self.value("spend", "2026-11-12"))
        self.assertIsNone(self.value("spend", "2026-11-13"), "nor a day nothing was entered for, though it was done")
        self.assertIsNone(self.value("scale", "2026-11-13"))
        self.assertEqual(seq, self.store.seq(), "nothing was written at all")
        self.assertEqual({"/api/v1/calendar?from=2026-11-14&to=2026-11-15", "/api/v1/money/transactions?from=2026-11-14&to=2026-11-15",
                          "/api/v1/health/weight?from=2026-11-14&to=2026-11-15"}, set(self.asked), "only today is asked about")

    SCALE = [{"habit": "scale", "from": "weight", "missed": "no"}, {"habit": "spend", "from": "money"}]
    NOTHING = {"/api/v1/health/weight": {"weighings": []}, "/api/v1/money/transactions": {"transactions": []}}

    def next_morning(self, minute=5):
        return datetime.datetime(2026, 11, 15, self.START, minute)

    def test_a_missed_day_becomes_no_as_it_ends_where_the_rule_says(self):
        self.round(self.SCALE, self.NOTHING)
        self.assertIsNone(self.value("scale", "2026-11-14"), "not while it is today")
        self.asked.clear()
        wrote, _ = self.round(self.SCALE, self.NOTHING, now=self.next_morning())
        self.assertEqual(["weight 2026-11-14 no"], wrote)
        self.assertEqual(NO, self.value("scale", "2026-11-14"))
        self.assertIsNone(self.value("spend", "2026-11-14"), "a rule that doesn't say so stays unanswered")
        self.assertIn("/api/v1/health/weight?from=2026-11-14&to=2026-11-15", self.asked)
        self.assertNotIn("/api/v1/money/transactions?from=2026-11-14&to=2026-11-15", self.asked)

    def test_a_weighing_in_the_days_last_minutes_closes_it_as_a_tick(self):
        self.round(self.SCALE, self.NOTHING)
        late = {**self.NOTHING, "/api/v1/health/weight": {"weighings": [{"at": self.at(15, 2, 59)}]}}
        self.round(self.SCALE, late, now=self.next_morning())
        self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"))

    def test_a_day_is_closed_once_and_what_is_made_of_it_afterwards_stays(self):
        self.round(self.SCALE, self.NOTHING)
        self.round(self.SCALE, self.NOTHING, now=self.next_morning())
        # Cleared by hand, and the scale's record arrives late: neither brings the day back.
        self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": -1, "notes": "", "mtime": 2_000_000_000_000}]})
        late = {**self.NOTHING, "/api/v1/health/weight": {"weighings": [{"at": self.at(14, 22)}]}}
        self.asked.clear()
        self.assertEqual(([], []), self.round(self.SCALE, late, now=self.next_morning(9)))
        self.assertEqual(-1, self.value("scale", "2026-11-14"))
        self.assertNotIn("/api/v1/health/weight?from=2026-11-14&to=2026-11-15", self.asked, "it isn't even asked about")

    def test_closing_leaves_what_was_entered_by_hand(self):
        self.round(self.SCALE, self.NOTHING)
        self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": SKIP, "notes": "", "mtime": 5}]})
        self.assertEqual(([], []), self.round(self.SCALE, self.NOTHING, now=self.next_morning()))
        self.assertEqual(SKIP, self.value("scale", "2026-11-14"))

    def test_days_from_before_it_ran_are_not_closed(self):
        # Turned on today: yesterday was missed and stays unanswered. Only from now.
        self.assertEqual(([], []), self.round(self.SCALE, self.NOTHING))
        self.assertIsNone(self.value("scale", "2026-11-13"))
        # Down for two days: the day that just ended is closed, the one before it is not.
        self.round(self.SCALE, self.NOTHING, now=datetime.datetime(2026, 11, 17, 8, 0))
        self.assertEqual(NO, self.value("scale", "2026-11-16"))
        self.assertIsNone(self.value("scale", "2026-11-15"))
        self.assertIsNone(self.value("scale", "2026-11-14"))

    def test_a_closing_the_hub_cannot_answer_is_tried_again(self):
        self.round(self.SCALE, self.NOTHING)
        down = {**self.NOTHING, "/api/v1/health/weight": OSError("refused")}
        self.round(self.SCALE, down, now=self.next_morning())
        self.assertIsNone(self.value("scale", "2026-11-14"), "not knowing isn't a missed day")
        self.round(self.SCALE, self.NOTHING, now=self.next_morning(7))
        self.assertEqual(NO, self.value("scale", "2026-11-14"))

    def test_an_unmet_day_is_left_as_it_is(self):
        nothing = {"/api/v1/health/weight": {"weighings": []}}
        self.assertEqual(([], []), self.round([{"habit": "scale", "from": "weight"}], nothing))
        self.assertIsNone(self.value("scale", "2026-11-14"))

    def test_what_was_ticked_or_skipped_by_hand_is_left_alone(self):
        self.store.apply({"entries": [
            {"habit": "spend", "date": "2026-11-14", "value": SKIP, "notes": "", "mtime": 5},
            {"habit": "pantry", "date": "2026-11-14", "value": YES_MANUAL, "notes": "", "mtime": 5},
            {"habit": "scale", "date": "2026-11-14", "value": NO, "notes": "kept", "mtime": 5}]})
        seq = self.store.seq()
        entered = {"/api/v1/money/transactions": {"transactions": [{"at": self.at(14, 9)}]}, "/api/v1/inventory": {"items": []},
                   "/api/v1/health/weight": {"weighings": []}}
        self.round([{"habit": "spend", "from": "money"}, {"habit": "pantry", "from": "inventory"}, {"habit": "scale", "from": "weight"}], entered)
        self.assertEqual(SKIP, self.value("spend", "2026-11-14"))
        self.assertEqual(YES_MANUAL, self.value("pantry", "2026-11-14"))
        self.assertEqual(NO, self.value("scale", "2026-11-14"))
        self.assertEqual(seq, self.store.seq())
        self.assertEqual(["/api/v1/health/weight?from=2026-11-14&to=2026-11-15"], self.asked, "a settled habit's source isn't asked")
        self.round([{"habit": "scale", "from": "weight"}], {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 8)}]}})
        entry = self.store.entry("scale", "2026-11-14")
        self.assertEqual((YES_MANUAL, "kept"), (entry["value"], entry["notes"]), "a weighing ticks over a no, and keeps the note")

    def test_a_tick_reaches_the_clients(self):
        seq = self.store.seq()
        self.round([{"habit": "scale", "from": "weight"}], {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 8)}]}})
        changed = self.store.changes(seq)["entries"]
        self.assertEqual([("scale", "2026-11-14", YES_MANUAL)], [(e["habit"], e["date"], e["value"]) for e in changed])
        self.assertEqual(int(datetime.datetime(2026, 11, 14, self.START).timestamp() * 1000), changed[0]["mtime"], "stamped at the day's start")

    def weighed(self):
        return {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 8)}]}}

    def test_a_tick_says_which_rule_wrote_it(self):
        seq = self.store.seq()
        self.round([{"habit": "scale", "from": "weight"}], self.weighed())
        self.store.apply({"entries": [{"habit": "pantry", "date": "2026-11-14", "value": YES_MANUAL, "notes": "", "mtime": 5}]})
        changed = {e["habit"]: e for e in self.store.changes(seq)["entries"]}
        self.assertEqual("weight", changed["scale"].get("auto"))
        self.assertNotIn("auto", changed["pantry"], "an entry made by hand has no mark at all")
        self.assertEqual("weight", self.store.entry("scale", "2026-11-14").get("auto"))

    def test_a_closing_says_which_rule_wrote_it(self):
        self.round(self.SCALE, self.NOTHING)
        self.round(self.SCALE, self.NOTHING, now=self.next_morning())
        self.assertEqual((NO, "weight"), (self.value("scale", "2026-11-14"), self.store.entry("scale", "2026-11-14").get("auto")))

    def test_a_change_from_any_device_clears_the_mark_and_a_resend_keeps_it(self):
        self.round([{"habit": "scale", "from": "weight"}], self.weighed())
        stored = self.store.entry("scale", "2026-11-14")
        # A restored server hears the same day again from the phone: still the rule's.
        again = {"habit": "scale", "date": "2026-11-14", "value": YES_MANUAL, "notes": "", "mtime": stored["mtime"] + 9}
        self.store.apply({"entries": [again]})
        self.assertEqual("weight", self.store.entry("scale", "2026-11-14").get("auto"))
        # Unticked on the phone, then ticked again by hand: yours now.
        for value in (NO, YES_MANUAL):
            self.store.apply({"entries": [{**again, "value": value, "mtime": again["mtime"] + 10 + value}]})
            self.assertNotIn("auto", self.store.entry("scale", "2026-11-14"))
        seq = self.store.seq()
        self.store.apply({"entries": [{**again, "value": SKIP, "mtime": again["mtime"] + 99}]})
        self.assertNotIn("auto", self.store.changes(seq)["entries"][0])

    def test_a_client_cannot_mark_its_own_write(self):
        self.store.apply({"entries": [{"habit": "pantry", "date": "2026-11-14", "value": YES_MANUAL, "notes": "",
                                       "mtime": 5, "auto": "inventory"}]})
        self.assertNotIn("auto", self.store.entry("pantry", "2026-11-14"))
        self.store.apply({"entries": [{"habit": "pantry", "date": "2026-11-15", "value": YES_MANUAL, "notes": "",
                                       "mtime": 5, "auto": "inventory"}]}, auto="")
        self.assertNotIn("auto", self.store.entry("pantry", "2026-11-15"))

    def test_a_database_from_before_the_mark_gets_it(self):
        import sqlite3
        path = os.path.join(self.tmp.name, "old.sqlite")
        old = sqlite3.connect(path)
        old.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
            CREATE TABLE habits(uuid TEXT PRIMARY KEY, data TEXT NOT NULL, mtime INTEGER NOT NULL,
                                deleted INTEGER NOT NULL DEFAULT 0, seq INTEGER NOT NULL);
            CREATE TABLE entries(habit TEXT NOT NULL, date TEXT NOT NULL, value INTEGER NOT NULL,
                                 notes TEXT NOT NULL DEFAULT '', mtime INTEGER NOT NULL, seq INTEGER NOT NULL,
                                 PRIMARY KEY(habit, date));
            INSERT INTO meta VALUES('seq', 2);
            INSERT INTO habits VALUES('scale', '{"name": "Weigh in"}', 1, 0, 1);
            INSERT INTO entries VALUES('scale', '2026-11-13', 2, '', 5, 2);""")
        old.commit()
        old.close()
        store = srv.Store(path)
        try:
            self.assertEqual({"habit": "scale", "date": "2026-11-13", "value": YES_MANUAL, "notes": "", "mtime": 5, "seq": 2},
                             store.changes(0)["entries"][0], "an entry from before has no mark")
            srv.auto_round(store, [{"habit": "scale", "from": "weight"}], lambda path: self.weighed()["/api/v1/health/weight"], self.now)
            self.assertEqual("weight", store.entry("scale", "2026-11-14").get("auto"))
            self.assertEqual([(None, YES_MANUAL)], store.db.execute("SELECT old_value, value FROM entry_changes").fetchall(),
                             "the changes' table is made too")
            store.db.close()
            store = srv.Store(path)  # opened again: the column is there, and nothing is added twice
            self.assertEqual("weight", store.entry("scale", "2026-11-14").get("auto"))
        finally:
            store.db.close()

    def test_a_hand_entry_made_offline_before_the_tick_still_wins(self):
        # 08:30 on the phone, without signal: the day set to "skip". 09:02: the server ticks it.
        made = int(datetime.datetime(2026, 11, 14, 8, 30).timestamp() * 1000)
        self.round([{"habit": "scale", "from": "weight"}], {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 9)}]}},
                   now=datetime.datetime(2026, 11, 14, 9, 2))
        self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"))
        # 10:00: the phone's entry arrives, with no baseSeq, as the phone and the web app send them.
        result = self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": SKIP, "notes": "", "mtime": made}]})
        self.assertEqual(1, len(result["accepted"]["entries"]))
        self.assertEqual(SKIP, self.value("scale", "2026-11-14"))

    def test_a_tick_over_a_no_is_stamped_just_past_it(self):
        late = int(datetime.datetime(2026, 11, 14, 20, 0).timestamp() * 1000)
        self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": NO, "notes": "", "mtime": late}]})
        self.round([{"habit": "scale", "from": "weight"}], {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 8)}]}})
        entry = self.store.entry("scale", "2026-11-14")
        self.assertEqual((YES_MANUAL, late + 1), (entry["value"], entry["mtime"]))

    def test_the_calendar_ticks_at_eight_hours_counting_overlaps_once(self):
        def events(*spans):
            return {"/api/v1/calendar": {"ready": True, "events": [
                {"title": "x", "allDay": False, "start": a, "end": b} for a, b in spans
            ] + [{"title": "Holiday", "allDay": True, "start": "2026-11-14", "end": "2026-11-15"}]}}
        rules = [{"habit": "Plan the day", "from": "calendar", "hours": 8}]
        # 09:00-13:00 and 12:00-16:00 are seven hours, not eight; a whole-day event isn't hours.
        self.round(rules, events((self.at(14, 9), self.at(14, 13)), (self.at(14, 12), self.at(14, 16))))
        self.assertIsNone(self.value("plan", "2026-11-14"))
        # An event from 00:00 counts from 03:00, where the day starts: 3 h, and 7 make ten.
        self.round(rules, events((self.at(14, 0), self.at(14, 6)), (self.at(14, 9), self.at(14, 16))))
        self.assertEqual(YES_MANUAL, self.value("plan", "2026-11-14"))
        self.assertIsNone(self.value("plan", "2026-11-13"))

    def test_the_calendar_counts_the_time_that_has_passed_unless_the_rule_counts_plans(self):
        day = {"/api/v1/calendar": {"ready": True, "events": [
            {"title": "x", "allDay": False, "start": self.at(14, 8), "end": self.at(14, 18)}]}}
        noon = datetime.datetime(2026, 11, 14, 12, 0)
        self.round([{"habit": "plan", "from": "calendar", "hours": 8}], day, now=noon)
        self.assertIsNone(self.value("plan", "2026-11-14"), "four of its ten hours have passed")
        self.round([{"habit": "plan", "from": "calendar", "hours": 8}], day, now=noon.replace(hour=16))
        self.assertEqual(YES_MANUAL, self.value("plan", "2026-11-14"))
        self.round([{"habit": "spend", "from": "calendar", "hours": 8, "planned": True}], day, now=noon)
        self.assertEqual(YES_MANUAL, self.value("spend", "2026-11-14"))

    def test_a_calendar_still_being_read_says_nothing(self):
        rules = [{"habit": "plan", "from": "calendar"}]
        whole = [{"allDay": False, "start": self.at(14, 8), "end": self.at(14, 18)}]
        self.assertEqual(([], []), self.round(rules, {"/api/v1/calendar": {"ready": False, "events": whole}}))
        self.assertIsNone(self.value("plan", "2026-11-14"))

    def test_money_ticks_on_what_you_entered_not_on_a_repeating_bill(self):
        rules = [{"habit": "spend", "from": "money"}]
        rent = {"at": self.at(14, 9), "type": "expense", "repeating": True}
        self.round(rules, {"/api/v1/money/transactions": {"transactions": [rent]}})
        self.assertIsNone(self.value("spend", "2026-11-14"))
        coffee = {"at": self.at(14, 9, 30), "type": "expense", "repeating": False}
        self.round(rules, {"/api/v1/money/transactions": {"transactions": [rent, coffee]}})
        self.assertEqual(YES_MANUAL, self.value("spend", "2026-11-14"))

    def test_the_inventory_ticks_on_anything_done_to_an_item_that_day(self):
        # The home inventory writes UTC: "2026-11-14T08:00:00.000Z".
        used = datetime.datetime(2026, 11, 14, 19).astimezone().astimezone(datetime.timezone.utc)
        items = [{"name": "Milk", "history": [
            {"date": "2026-10-01T08:00:00.000Z", "action": "Item added"},
            {"date": used.strftime("%Y-%m-%dT%H:%M:%S.000Z"), "action": "Used 1 bottle"}]}]
        self.round([{"habit": "pantry", "from": "inventory"}], {"/api/v1/inventory": {"items": items}})
        self.assertEqual(YES_MANUAL, self.value("pantry", "2026-11-14"))
        self.assertIsNone(self.value("pantry", "2026-11-13"))
        self.assertEqual(["/api/v1/inventory"], self.asked, "it takes no range")

    def ms(self, day, hour, minute=0):
        return int(datetime.datetime(2026, 11, day, hour, minute).timestamp() * 1000)

    def test_steps_tick_once_the_calendar_days_steps_reach_the_rule(self):
        rules = [{"habit": "Walk", "from": "steps", "steps": 8000}]
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Walk"}}]})
        # The hub's hour buckets from each midnight. Steps count the calendar day the habit day is
        # named for, 00:00 to 24:00, as the hub and the watch show them: 02:00 on the 14th is the
        # 14th's, 02:00 on the 15th the 15th's, though the habit day starts at 03:00.
        def steps(*buckets):
            return {"/api/v1/health/steps": {"from": "2026-11-14", "to": "2026-11-15", "every": 60, "buckets": list(buckets)}}
        self.round(rules, steps([self.ms(14, 9), 4000], [self.ms(14, 18), 3998], [self.ms(15, 2), 5000]),
                   now=datetime.datetime(2026, 11, 15, 2, 30))
        self.assertIsNone(self.value("walk", "2026-11-14"), "7,998 steps on the 14th, the 02:00 ones being the 15th's")
        self.assertEqual(["/api/v1/health/steps?from=2026-11-14&to=2026-11-15"], self.asked)
        wrote, problems = self.round(rules, steps([self.ms(14, 2), 1], [self.ms(14, 9), 4000], [self.ms(14, 18), 3999]))
        self.assertEqual((["steps 2026-11-14 yes"], []), (wrote, problems), "8,000 with the 14th's 02:00 step")
        self.assertEqual((YES_MANUAL, "steps"), (self.value("walk", "2026-11-14"), self.store.entry("walk", "2026-11-14").get("auto")))
        self.assertIsNone(self.value("walk", "2026-11-13"))

    def test_steps_count_the_calendar_day_the_hub_shows_not_the_habit_day(self):
        # The review's case: day start 03:00, 500 steps at 01:00 and 9,600 at 12:00 on the 14th. The
        # hub shows 10,100 for the 14th, so the habit is ticked; before, the 01:00 ones went to the 13th.
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Walk"}}]})
        day = {"/api/v1/health/steps": {"buckets": [[self.ms(14, 1), 500], [self.ms(14, 12), 9600]]}}
        self.assertEqual((["steps 2026-11-14 yes"], []), self.round([{"habit": "walk", "from": "steps"}], day))

    def test_steps_count_ten_thousand_unless_the_rule_says(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Walk"}}]})
        some = {"/api/v1/health/steps": {"buckets": [[self.ms(14, 9), 9999]]}}
        self.round([{"habit": "walk", "from": "steps"}], some)
        self.assertIsNone(self.value("walk", "2026-11-14"))
        self.round([{"habit": "walk", "from": "steps"}], {"/api/v1/health/steps": {"buckets": [[self.ms(14, 9), 9999], [self.ms(14, 10), 1]]}})
        self.assertEqual(YES_MANUAL, self.value("walk", "2026-11-14"))

    CARDS = [{"habit": "Cards", "from": "cards"}]

    def cards(self, cards=52, day="2026-11-14", **today):
        self.store.apply({"habits": [{"uuid": "cards", "mtime": 1, "data": {"name": "Cards"}}]})
        before = {"day": "2026-11-13", "answered": 40, "dueLeft": 0, "newLeft": 0, "done": True}
        return {"/api/v1/cards/days": {"cards": cards, "days": [before, {"day": day, "answered": 12, "dueLeft": 0, "newLeft": 0, **today}]}}

    def test_cards_tick_once_none_is_left(self):
        for left in ({"dueLeft": 3}, {"newLeft": 1}):
            self.round(self.CARDS, self.cards(**left))
            self.assertIsNone(self.value("cards", "2026-11-14"), left)
        self.assertEqual("/api/v1/cards/days?from=2026-11-14&to=2026-11-15", self.asked[0])
        self.assertEqual((["cards 2026-11-14 yes"], []), self.round(self.CARDS, self.cards()))
        self.assertEqual("cards", self.store.entry("cards", "2026-11-14").get("auto"))
        self.assertIsNone(self.value("cards", "2026-11-13"), "a day that is over is never written")

    def test_a_day_with_no_cards_due_is_ticked_so_nothing_waits_for_it_in_vain(self):
        self.round(self.CARDS, self.cards(cards=0, answered=0))
        self.assertIsNone(self.value("cards", "2026-11-14"), "no cards at all is not a day done")
        self.round(self.CARDS, {"/api/v1/cards/days": {"cards": 52, "days": []}})
        self.assertIsNone(self.value("cards", "2026-11-14"), "the day hasn't been worked out yet")
        self.round(self.CARDS, self.cards(answered=0))
        self.assertEqual(YES_MANUAL, self.value("cards", "2026-11-14"))

    def test_cards_after_midnight_are_the_day_befores_until_it_ends(self):
        self.round(self.CARDS, self.cards(), now=datetime.datetime(2026, 11, 15, 1, 40))
        self.assertEqual((YES_MANUAL, None), (self.value("cards", "2026-11-14"), self.value("cards", "2026-11-15")))

    def test_a_round_of_some_rules_leaves_the_days_closing_to_the_full_one(self):
        rules = [{"habit": "scale", "from": "weight", "missed": "no"}]
        nothing = {"/api/v1/health/weight": {"weighings": []}, **self.cards(day="2026-11-15", dueLeft=2)}
        self.round(rules, nothing)
        morning = datetime.datetime(2026, 11, 15, 9, 0)
        srv.auto_round(self.store, self.CARDS, lambda path: nothing[path.split("?")[0]], morning, soon=True)
        self.round(rules, nothing, now=morning)
        self.assertEqual(NO, self.value("scale", "2026-11-14"), "still settled by the first full round of the new day")


    def test_a_number_habit_gets_todays_steps(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1}}]})
        rules = [{"habit": "walk", "from": "steps"}]
        buckets = {"/api/v1/health/steps": {"buckets": [
            [int(datetime.datetime(2026, 11, 14, 8).timestamp() * 1000), 3000],
            [int(datetime.datetime(2026, 11, 14, 12).timestamp() * 1000), 2500]]}}
        wrote, _ = self.round(rules, buckets)
        self.assertEqual(["steps 2026-11-14 5500000"], wrote)
        self.assertEqual(5_500_000, self.value("walk", "2026-11-14"))
        self.assertEqual("steps", self.store.entry("walk", "2026-11-14")["auto"])
        # Raised, never lowered.
        self.round(rules, {"/api/v1/health/steps": {"buckets": [
            [int(datetime.datetime(2026, 11, 14, 8).timestamp() * 1000), 2000]]}})
        self.assertEqual(5_500_000, self.value("walk", "2026-11-14"))
        self.round(rules, {"/api/v1/health/steps": {"buckets": [
            [int(datetime.datetime(2026, 11, 14, 8).timestamp() * 1000), 8000]]}})
        self.assertEqual(8_000_000, self.value("walk", "2026-11-14"))

    def test_a_hand_entry_on_a_number_habit_is_never_overwritten(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1}}],
                          "entries": [{"habit": "walk", "date": "2026-11-14", "value": 1000, "notes": "", "mtime": 5}]})
        rules = [{"habit": "walk", "from": "steps"}]
        buckets = {"/api/v1/health/steps": {"buckets": [
            [int(datetime.datetime(2026, 11, 14, 8).timestamp() * 1000), 9000]]}}
        self.assertEqual(([], []), self.round(rules, buckets))
        self.assertEqual(1000, self.value("walk", "2026-11-14"))
        self.assertNotIn("auto", self.store.entry("walk", "2026-11-14"))

    def test_a_number_habit_gets_todays_cards_answered(self):
        self.store.apply({"habits": [{"uuid": "cards-n", "mtime": 1, "data": {"name": "Cards done", "type": 1}}]})
        rules = [{"habit": "cards-n", "from": "cards"}]
        days = {"/api/v1/cards/days": {"cards": 100, "days": [
            {"day": "2026-11-14", "answered": 12, "dueLeft": 3, "newLeft": 1, "done": False}]}}
        wrote, _ = self.round(rules, days)
        self.assertEqual(["cards 2026-11-14 12000"], wrote)
        self.assertEqual(12_000, self.value("cards-n", "2026-11-14"))

    def test_cards_are_asked_for_every_15_seconds_only_until_the_days_target(self):
        # A number is never "ticked", so it was asked for every 15 seconds all day and night: 5,760 times.
        self.store.apply({"habits": [{"uuid": "study", "mtime": 1, "data": {
            "name": "Study", "type": 1, "targetValue": 140.0, "freqNum": 1, "freqDen": 7}}]})  # 20 a day
        rules = [{"habit": "study", "from": "cards"}]
        answered = 0

        def fetch(path):
            self.asked.append(path)
            return {"/api/v1/cards/days": {"cards": 100, "days": [{"day": "2026-11-14", "answered": answered}]}}[path.split("?")[0]]

        def rounds(first, last):
            """How often the hub is asked between two moments, looking as auto_loop does: a full round every two minutes and seven between."""
            self.asked.clear()
            for i in range(int((last - first).total_seconds()) // srv.AUTO_SOON_S):
                now = first + datetime.timedelta(seconds=i * srv.AUTO_SOON_S)
                srv.auto_round(self.store, rules, fetch, now, soon=i % (srv.AUTO_EVERY_S // srv.AUTO_SOON_S) != 0)
            return len(self.asked)

        def at(hour, day=14):
            return datetime.datetime(2026, 11, day, hour, 0)

        self.assertEqual(4 * 60, rounds(at(3), at(4)), "nothing answered yet: every 15 seconds")
        answered = 19
        self.assertEqual(4 * 60, rounds(at(4), at(5)), "one short of the day's share")
        answered = 20
        self.assertEqual(30, rounds(at(5), at(6)), "met at the first look, a full one, then every two minutes")
        answered = 45
        srv.auto_round(self.store, rules, fetch, at(6), soon=True)
        self.assertEqual(20_000, self.value("study", "2026-11-14"), "more than the target waits for the full round")
        srv.auto_round(self.store, rules, fetch, at(6))
        self.assertEqual(45_000, self.value("study", "2026-11-14"))
        self.assertEqual(21 * 30, rounds(at(6), at(3, 15)), "to the day's end")
        answered = 0
        self.asked.clear()
        srv.auto_round(self.store, rules, fetch, at(4, 15), soon=True)
        self.assertEqual(1, len(self.asked), "a new day starts from nothing")

    def looks(self, rules, hub, first, last, waits, store=None):
        """Every look auto_loop has between two moments: a full round every two minutes, seven of the cards
        between. [hub](path, now) answers. Returns {what was asked: how often} and [(when, what was written)]."""
        asked, wrote = collections.Counter(), []
        soon = [r for r in rules if r["from"] in srv.AUTO_SOON]
        for i in range(int((last - first).total_seconds()) // srv.AUTO_SOON_S):
            now = first + datetime.timedelta(seconds=i * srv.AUTO_SOON_S)

            def fetch(path):
                asked[path.split("?")[0].rpartition("/")[2]] += 1
                return hub(path.split("?")[0], now)
            full = i % (srv.AUTO_EVERY_S // srv.AUTO_SOON_S) == 0
            lines, problems = srv.auto_round(store or self.store, rules if full else soon, fetch, now, soon=not full, waits=waits)
            self.assertEqual([], problems)
            wrote += [(now, line) for line in lines]
        return asked, wrote

    IDLE_RULES = [{"habit": "scale", "from": "weight"}, {"habit": "plan", "from": "calendar", "hours": 8},
                  {"habit": "spend", "from": "money"}, {"habit": "pantry", "from": "inventory"},
                  {"habit": "walk", "from": "steps"}, {"habit": "study", "from": "cards"}]

    def idle(self, target=100.0):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1, "targetValue": 8000.0}},
                                     {"uuid": "study", "mtime": 1, "data": {"name": "Study", "type": 1, "targetValue": target}}]})
        return {"/api/v1/health/weight": {"weighings": []}, "/api/v1/calendar": {"events": []},
                "/api/v1/money/transactions": {"transactions": []}, "/api/v1/inventory": {"items": []},
                "/api/v1/health/steps": {"buckets": [[self.ms(14, 4), 500]]},
                "/api/v1/cards/days": {"cards": 52, "days": [{"day": "2026-11-14", "answered": 0, "dueLeft": 60, "newLeft": 0}]}}

    def test_an_idle_hour_asks_only_for_what_can_have_changed(self):
        # 390 questions an hour, 240 of them for the cards: every rule was asked at every look, whatever its last answer said.
        answers = self.idle()
        first = datetime.datetime(2026, 11, 14, 10, 0)
        asked, _ = self.looks(self.IDLE_RULES, lambda path, now: answers[path], first, first + datetime.timedelta(hours=1), {})
        self.assertEqual({"weight": 30, "calendar": 10, "transactions": 30, "inventory": 30, "steps": 10, "days": 60}, dict(asked))

    def test_no_cards_at_all_is_not_asked_about_every_15_seconds(self):
        self.store.apply({"habits": [{"uuid": "cards", "mtime": 1, "data": {"name": "Cards"}}]})
        for days in ([], [{"day": "2026-11-14", "answered": 0, "dueLeft": 0, "newLeft": 0}]):
            first = datetime.datetime(2026, 11, 14, 10, 0)
            asked, wrote = self.looks(self.CARDS, lambda path, now: {"cards": 0, "days": days}, first, first + datetime.timedelta(hours=1), {})
            self.assertEqual(({"days": 60}, []), (dict(asked), wrote))

    def test_a_tick_comes_at_the_same_look_as_when_every_rule_is_asked_each_time(self):
        # Days made up at random: events that overlap, and cards answered in sittings, three seconds a card at the
        # quickest, that xrnlrn sends up to 45 seconds later.
        total = [0, 0]
        for seed in range(6):
            rng = random.Random(seed)
            day = datetime.datetime(2026, 11, 14, 3, 0)
            events = []
            for _ in range(rng.randint(1, 9)):
                start = day + datetime.timedelta(minutes=rng.randint(-120, 400))
                events.append({"allDay": False, "start": start.astimezone().isoformat(),
                               "end": (start + datetime.timedelta(minutes=rng.randint(5, 300))).astimezone().isoformat()})
            due, sent, at = rng.randint(1, 80), [], day + datetime.timedelta(hours=1, seconds=rng.randint(0, 999))
            for n in range(due):
                at += datetime.timedelta(seconds=rng.choice((3, 3, 4, 8)) if rng.random() < .97 else rng.randint(60, 1500))
                sent.append(at + datetime.timedelta(seconds=45 if n < due - 1 else 5))

            def hub(path, now):
                answered = sum(s <= now for s in sent)
                return {"events": events} if path == "/api/v1/calendar" else {"cards": 90, "days": [
                    {"day": "2026-11-14", "answered": answered, "dueLeft": due - answered, "newLeft": 0}]}

            rules = [{"habit": "plan", "from": "calendar", "hours": rng.randint(1, 5)}, *self.CARDS]
            ticks = []
            for i, waits in enumerate((None, {})):
                store = srv.Store(os.path.join(self.tmp.name, f"{seed}{waits is None}.sqlite"))
                try:
                    store.apply({"dayStartHour": 3, "habits": [{"uuid": "plan", "mtime": 1, "data": {"name": "Plan"}},
                                                               {"uuid": "cards", "mtime": 1, "data": {"name": "Cards"}}]})
                    asked, wrote = self.looks(rules, hub, day, day + datetime.timedelta(hours=8), waits, store)
                finally:
                    store.db.close()
                ticks.append(wrote)
                total[i] += sum(asked.values())
            self.assertEqual(ticks[0], ticks[1], seed)
            self.assertIn("cards 2026-11-14 yes", [line for _, line in ticks[1]])
        self.assertLess(total[1], total[0] * 0.6)

    def test_an_event_added_to_a_day_that_was_not_full_ticks_within_six_minutes(self):
        events = []
        first = datetime.datetime(2026, 11, 14, 20, 0)

        def hub(path, now):
            if now >= first + datetime.timedelta(minutes=1) and not events:
                events.append({"allDay": False, "start": self.at(14, 9), "end": self.at(14, 18)})
            return {"events": events}
        _, wrote = self.looks([{"habit": "plan", "from": "calendar"}], hub, first, first + datetime.timedelta(minutes=20), {})
        self.assertEqual([(first + datetime.timedelta(minutes=6), "calendar 2026-11-14 yes")], wrote)

    def test_a_clock_set_back_and_a_rule_changed_are_asked_at_once(self):
        answers, waits = self.idle(), {}
        def asks(rules, now):
            self.asked.clear()
            srv.auto_round(self.store, rules, lambda path: self.asked.append(path) or answers[path.split("?")[0]], now, waits=waits)
            return len(self.asked)
        rule, noon = {"habit": "plan", "from": "calendar", "hours": 8}, datetime.datetime(2026, 11, 14, 12, 0)
        self.assertEqual([1, 0, 1, 0, 1], [
            asks([rule], noon), asks([rule], noon + datetime.timedelta(minutes=2)),
            asks([rule], noon - datetime.timedelta(minutes=58)), asks([rule], noon - datetime.timedelta(minutes=56)),
            asks([{**rule, "hours": 6}], noon - datetime.timedelta(minutes=54))])

    def test_a_question_the_hub_could_not_answer_is_asked_again_at_the_next_round(self):
        for answer in (OSError("down"), {"ready": False}):
            waits = {}
            for minutes in (0, 2, 4):
                self.asked.clear()

                def fetch(path):
                    self.asked.append(path)
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
                srv.auto_round(self.store, [{"habit": "plan", "from": "calendar"}], fetch,
                               self.now + datetime.timedelta(minutes=minutes), waits=waits)
                self.assertEqual(1, len(self.asked), (answer, minutes))

    def test_what_meets_a_days_target_is_what_the_apps_count_as_met(self):
        for target, days, kind, value, met in ((20, 1, 0, 19_999, False), (20, 1, 0, 20_000, True), (70, 7, 0, 10_000, True),
                                               (70, 7, 0, 9_000, False), (0, 1, 0, 0, True), (2, 1, 1, 2_000, True), (2, 1, 1, 2_500, False)):
            habit = {"targetValue": float(target), "freqDen": days, "targetType": kind}
            self.assertEqual(met, srv.auto_met(habit, value), (habit, value))

    def test_a_practice_round_counts_as_the_cards_the_rule_says(self):
        self.store.apply({"habits": [{"uuid": "study", "mtime": 1, "data": {"name": "Study", "type": 1}}]})
        day = {"day": "2026-11-14", "answered": 12, "dueLeft": 3, "newLeft": 1, "done": False}
        def asked(rule, **more):
            return self.round([{"habit": "study", "from": "cards", **rule}], {"/api/v1/cards/days": {"cards": 9, "days": [{**day, **more}]}})
        self.assertEqual((["cards 2026-11-14 12000"], []), asked({}, rounds=3), "not unless the rule says")
        self.assertEqual((["cards 2026-11-14 42000"], []), asked({"round": 10}, rounds=3))
        self.assertEqual(([], []), asked({"round": 10}), "a hub that knows no rounds: never lowered")
        for wrong in (-1, "10", True):
            self.assertEqual(([], ["cards: round must be a whole number, 0 or more"]), asked({"round": wrong}, rounds=9), wrong)
        self.assertEqual(42_000, self.value("study", "2026-11-14"))

    PAST = [{"habit": "walk", "from": "steps", "past": "2025-06-01"}]

    def past(self, had, broken=()):
        """A hub with the steps of [had], {day: steps}, which refuses the ranges that hold a day of [broken]."""
        def fetch(path):
            self.asked.append(path)
            where, _, query = path.partition("?")
            if where == "/api/v1/health/steps":
                return {"buckets": [[self.ms(14, 9), 4000]]}
            self.assertEqual("/api/v1/health/days", where)
            first, last = (datetime.date.fromisoformat(x.split("=")[1]) for x in query.split("&"))
            self.assertLessEqual((last - first).days, 399, "the hub's most in one answer")
            days = [(first + datetime.timedelta(n)).isoformat() for n in range((last - first).days + 1)]
            if set(days) & set(broken):
                raise OSError("down")
            return {"days": [{"date": d, "steps": had.get(d)} for d in days]}
        return fetch

    def test_the_past_of_a_steps_habit_is_filled_once(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1}}],
                          "entries": [{"habit": "walk", "date": "2026-11-12", "value": 7, "notes": "mine", "mtime": 5}]})
        before = len(self.store.history()["changes"])
        had = {"2025-05-31": 1, "2025-06-01": 10000, "2026-07-06": 9999, "2026-11-12": 12000, "2026-11-13": 15000, "2026-11-14": 3}
        self.assertEqual((["steps 3 past days", "steps 2026-11-14 4000000"], []),
                         srv.auto_round(self.store, self.PAST, self.past(had), self.now))
        self.assertEqual([None, 10_000_000, 9_999_000, 7, 15_000_000, 4_000_000],
                         [self.value("walk", d) for d in sorted(had)], "a day with an entry keeps it, and today is today's")
        self.assertIsNone(self.value("walk", "2026-07-07"), "no steps known: nothing said")
        self.assertEqual(before + 1, len(self.store.history()["changes"]), "the past isn't a change to put back; today is")
        self.store.apply({"entries": [{"habit": "walk", "date": "2026-11-13", "value": srv.UNKNOWN, "notes": "", "mtime": int(time.time() * 1000)}]})
        self.asked.clear()
        self.assertEqual(([], []), srv.auto_round(self.store, self.PAST, self.past(had), self.now))
        self.assertEqual(srv.UNKNOWN, self.value("walk", "2026-11-13"), "what was changed since stays")
        self.assertFalse([a for a in self.asked if "/days" in a], "and the hub isn't asked for it again")

    def test_a_past_the_hub_cannot_give_whole_is_tried_again(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1}}]})
        had = {"2025-06-01": 8000, "2026-11-13": 9000}
        wrote, problems = srv.auto_round(self.store, self.PAST, self.past(had, broken=["2026-11-13"]), self.now)
        self.assertEqual((["steps 2026-11-14 4000000"], ["steps past: down"]), (wrote, problems), "today doesn't wait for it")
        self.assertIsNone(self.value("walk", "2025-06-01"))
        self.assertEqual((["steps 2 past days"], []), srv.auto_round(self.store, self.PAST, self.past(had), self.now))

    def test_a_past_that_is_no_day_or_of_no_steps_writes_nothing(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1}}]})
        for rule, said in (({"from": "steps", "past": True}, "steps past: past must be a day, YYYY-MM-DD"),
                           ({"from": "cards", "past": "2025-06-01"}, "cards past: only steps have a past")):
            _, problems = self.round([{"habit": "walk", **rule}], {"/api/v1/health/steps": {"buckets": []}, "/api/v1/cards/days": {"days": []}})
            self.assertEqual([said], problems)
        self.assertFalse(self.store.past_filled("walk"))

    def test_a_yes_no_cards_rule_still_ticks_when_the_habit_is_yes_no(self):
        # The same from: on a yes/no habit keeps the old tick behaviour (PR #34).
        self.store.apply({"habits": [{"uuid": "cards", "mtime": 1, "data": {"name": "Cards"}}]})
        wrote, _ = self.round(self.CARDS, self.cards())
        self.assertEqual(YES_MANUAL, self.value("cards", "2026-11-14"))

    def test_steps_from_a_wrong_rule_or_answer_write_nothing(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Walk"}}]})
        lots = {"/api/v1/health/steps": {"buckets": [[self.ms(14, 9), 50000]]}}
        for goal in (0, -5, "8000", True):
            wrote, problems = self.round([{"habit": "walk", "from": "steps", "steps": goal}], lots)
            self.assertEqual(([], ["steps: steps must be a number above 0"]), (wrote, problems), goal)
        for buckets in ([["09:00", 50000]], [[self.ms(14, 9), None]], [[self.ms(14, 9)]], [5]):
            wrote, problems = self.round([{"habit": "walk", "from": "steps"}], {"/api/v1/health/steps": {"buckets": buckets}})
            self.assertEqual(([], 1), (wrote, len(problems)), buckets)
        self.assertIsNone(self.value("walk", "2026-11-14"))

    def undo(self, habit="scale", day="2026-11-14", value=-1):
        """What a client's "Put back" sends: the old value, made from the version it saw."""
        stored = self.store.entry(habit, day)
        self.store.apply({"entries": [{"habit": habit, "date": day, "value": value, "notes": stored["notes"],
                                       "mtime": stored["mtime"] + 1, "baseSeq": stored["seq"]}]})

    def test_a_tick_put_back_is_not_ticked_again(self):
        rules = [{"habit": "scale", "from": "weight", "missed": "no"}]
        for undone in (-1, NO):
            with self.subTest(undone=undone):
                self.round(rules, self.weighed())
                self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"))
                self.undo(value=undone)
                self.assertEqual(([], []), srv.auto_round(self.store, rules, self.fail, self.now))
                self.assertEqual(undone, self.value("scale", "2026-11-14"))
                self.store.db.execute("DELETE FROM entries")
                self.store.db.execute("DELETE FROM entry_changes")

    def test_a_tick_put_back_after_a_note_is_not_ticked_again(self):
        rules = [{"habit": "scale", "from": "weight"}]
        self.round(rules, self.weighed())
        stored = self.store.entry("scale", "2026-11-14")
        self.store.apply({"entries": [{**stored, "notes": "after a run", "mtime": stored["mtime"] + 1}]})
        self.undo()
        self.assertEqual(([], []), srv.auto_round(self.store, rules, self.fail, self.now))

    def test_a_day_whose_tick_was_put_back_is_not_closed(self):
        rules = [{"habit": "scale", "from": "weight", "missed": "no"}]
        self.round(rules, self.weighed())
        self.undo()
        self.round(rules, self.weighed(), now=datetime.datetime(2026, 11, 15, 3, 1))
        self.assertEqual(-1, self.value("scale", "2026-11-14"), "neither a tick nor a no")

    def test_a_closing_put_back_is_not_written_again_while_another_rule_waits(self):
        rules = [{"habit": "scale", "from": "weight", "missed": "no"}, {"habit": "spend", "from": "money", "missed": "no"}]
        answers = {"/api/v1/health/weight": {"weighings": []}, "/api/v1/money/transactions": OSError("away")}
        self.round(rules, answers)
        morning = datetime.datetime(2026, 11, 15, 3, 1)
        self.round(rules, answers, now=morning)
        self.assertEqual(NO, self.value("scale", "2026-11-14"))
        self.undo()
        self.round(rules, answers, now=morning)
        self.assertEqual(-1, self.value("scale", "2026-11-14"))

    def test_a_no_set_by_hand_where_the_rule_never_wrote_is_still_ticked(self):
        for value in (YES_MANUAL, NO):  # changed by hand, but never from what the rule wrote
            self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": value, "notes": "", "mtime": 5 + value,
                                           "baseSeq": (self.store.entry("scale", "2026-11-14") or {}).get("seq")}]})
        self.round([{"habit": "scale", "from": "weight"}], self.weighed())
        self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"))

    def test_an_amount_raised_all_day_is_one_change(self):
        self.store.apply({"habits": [{"uuid": "walk", "mtime": 1, "data": {"name": "Steps", "type": 1}}]})
        at = int(datetime.datetime(2026, 11, 14, 8).timestamp() * 1000)
        with unittest.mock.patch.object(srv.time, "time", lambda: self.now.timestamp()):
            for steps in (3000, 5000, 8000):
                self.round([{"habit": "walk", "from": "steps"}], {"/api/v1/health/steps": {"buckets": [[at, steps]]}})
            entry = self.store.entry("walk", "2026-11-14")
            self.assertEqual([(entry["seq"], None, {"value": 8_000_000, "notes": "", "auto": "steps"})],
                             [(c["seq"], c["before"], c["after"]) for c in self.store.history()["changes"]])
            self.undo("walk", value=1000)
            self.assertEqual([8_000_000, None], [(c["before"] or {}).get("value") for c in self.store.history()["changes"]])

    def test_a_habit_is_named_with_or_without_the_emoji_variation_mark(self):
        self.round([{"habit": "\u2696", "from": "weight"}], {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 8)}]}})
        self.assertEqual(YES_MANUAL, self.value("scale", "2026-11-14"))

    def test_a_rule_for_no_habit_or_a_number_habit_writes_nothing(self):
        answers = {"/api/v1/health/weight": {"weighings": [{"at": self.at(14, 8)}]}}
        wrote, problems = self.round([{"habit": "Gone", "from": "weight"}, {"habit": "water", "from": "weight"},
                                      {"habit": "scale", "from": "sleep"}], answers)
        self.assertEqual([], wrote)
        self.assertEqual(3, len(problems))
        self.assertEqual([], self.asked)
        self.assertEqual([], self.store.changes(self.store.seq())["entries"])

    def test_a_hub_that_fails_writes_nothing_and_is_asked_once(self):
        rules = [{"habit": "scale", "from": "weight"}, {"habit": "spend", "from": "weight"}]
        wrote, problems = self.round(rules, {"/api/v1/health/weight": OSError("refused")})
        self.assertEqual(([], ["weight: refused"]), (wrote, problems))
        self.assertEqual(1, len(self.asked))
        self.assertIsNone(self.value("scale", "2026-11-14"))

    def test_an_answer_with_something_missing_stops_only_its_own_rule(self):
        self.store.apply({"habits": [{"uuid": "cards", "mtime": 1, "data": {"name": "Cards"}},
                                     {"uuid": "study", "mtime": 1, "data": {"name": "Study", "type": 1}}]})
        rules = [{"habit": "Cards", "from": "cards"}, {"habit": "study", "from": "cards"}, *self.SCALE]
        answers = {"/api/v1/cards/days": {"cards": 9, "days": [{"day": "2026-11-14", "newLeft": 0}]},
                   "/api/v1/health/weight": {"weighings": [{"at": self.at(14, 7)}]}}
        wrote, problems = self.round(rules, answers)
        self.assertEqual("cards: 'dueLeft'", problems[0])
        self.assertIn("weight 2026-11-14 yes", wrote, "the rules after it still run")
        self.assertIsNotNone(self.store.auto_closed(), "and the day is still closed")

    def test_a_change_made_meanwhile_wins(self):
        self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": NO, "notes": "", "mtime": 5}]})

        def fetch(path):  # the phone skips the day while the hub is being asked
            self.store.apply({"entries": [{"habit": "scale", "date": "2026-11-14", "value": SKIP, "notes": "", "mtime": 6}]})
            return {"weighings": [{"at": self.at(14, 8)}]}
        wrote, _ = srv.auto_round(self.store, [{"habit": "scale", "from": "weight"}], fetch, self.now)
        self.assertEqual(SKIP, self.value("scale", "2026-11-14"))
        self.assertEqual([], wrote)

    def test_the_rules_file(self):
        path = os.path.join(self.tmp.name, "auto.json")
        self.assertIsNone(srv.auto_config(path), "no file, no rules")
        good = {"user": "alex", "hub": "http://127.0.0.1:5238", "token": "xrnhub_x", "rules": [{"habit": "scale", "from": "weight"}]}
        for bad in ("{", "[]", json.dumps({**good, "rules": "all"}), json.dumps({**good, "token": ""}),
                    json.dumps({**good, "hub": "file:///etc/passwd"})):
            with open(path, "w") as f:
                f.write(bad)
            with self.assertRaises(ValueError, msg=bad):
                srv.auto_config(path)
        with open(path, "w") as f:
            json.dump(good, f)
        self.assertEqual(good, srv.auto_config(path))

    def test_the_hub_is_asked_with_the_token(self):
        seen = {}

        class Hub(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen["path"], seen["auth"] = self.path, self.headers.get("Authorization")
                body = b'{"weighings": []}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass
        hub = ThreadingHTTPServer(("127.0.0.1", 0), Hub)
        threading.Thread(target=hub.serve_forever, daemon=True).start()
        try:
            fetch = srv.auto_fetch({"hub": f"http://127.0.0.1:{hub.server_address[1]}/", "token": "xrnhub_x"})
            self.assertEqual({"weighings": []}, fetch("/api/v1/health/weight?from=2026-11-14&to=2026-11-15"))
        finally:
            hub.shutdown()
            hub.server_close()
        self.assertEqual({"path": "/api/v1/health/weight?from=2026-11-14&to=2026-11-15", "auth": "Bearer xrnhub_x"}, seen)


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = srv.Store(os.path.join(self.tmp.name, "loop.sqlite"))

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def entry(self, value, mtime, d="2026-10-16", notes=""):
        return {"habit": "h1", "date": d, "value": value, "notes": notes, "mtime": mtime}

    def test_last_writer_wins_per_entry(self):
        self.store.apply({"entries": [self.entry(YES_MANUAL, 100)]})
        result = self.store.apply({"entries": [self.entry(NO, 50)]})  # older: loses
        self.assertEqual(YES_MANUAL, result["rejected"]["entries"][0]["value"])
        self.store.apply({"entries": [self.entry(NO, 150)]})
        changes = self.store.changes(0)
        self.assertEqual([NO], [e["value"] for e in changes["entries"]])

    def test_tie_is_decided_the_same_everywhere(self):
        self.store.apply({"entries": [self.entry(NO, 100)]})
        self.store.apply({"entries": [self.entry(YES_MANUAL, 100)]})
        self.assertEqual(YES_MANUAL, self.store.changes(0)["entries"][0]["value"])

    def test_if_absent_only_fills_gaps(self):
        self.store.apply({"entries": [self.entry(YES_MANUAL, 100)]})
        result = self.store.apply({"ifAbsent": True, "entries": [self.entry(NO, 999), self.entry(SKIP, 1, "2026-10-15")]})
        self.assertEqual(1, len(result["rejected"]["entries"]))
        values = {e["date"]: e["value"] for e in self.store.changes(0)["entries"]}
        self.assertEqual({"2026-10-16": YES_MANUAL, "2026-10-15": SKIP}, values)

    def test_changes_since_and_paging(self):
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"name": "Plank"}}]})
        first = self.store.changes(0)
        self.store.apply({"entries": [self.entry(YES_MANUAL, 2)]})
        later = self.store.changes(first["seq"])
        self.assertEqual([], later["habits"])
        self.assertEqual(1, len(later["entries"]))
        old_page = srv.PAGE_ROWS
        srv.PAGE_ROWS = 2
        try:
            self.store.apply({"entries": [self.entry(YES_MANUAL, 3, f"2026-09-{d:02d}") for d in range(1, 6)]})
            seen, since, more = 0, 0, True
            while more:
                page = self.store.changes(since)
                seen += len(page["habits"]) + len(page["entries"])
                since, more = page["seq"], page["more"]
            self.assertEqual(7, seen)
        finally:
            srv.PAGE_ROWS = old_page

    def test_a_write_from_the_stored_version_wins_whatever_the_clock(self):
        first = self.store.apply({"entries": [self.entry(5000, 100)]})["accepted"]["entries"][0]["seq"]
        # Made from the stored version: taken, though its clock is behind.
        result = self.store.apply({"entries": [{**self.entry(7000, 50), "baseSeq": first}]})
        self.assertEqual([], result["rejected"]["entries"])
        second = result["accepted"]["entries"][0]["seq"]
        self.assertGreater(second, first)
        # Made from the old version: refused, though its clock is ahead; the newer one comes back.
        result = self.store.apply({"entries": [{**self.entry(6000, 999), "baseSeq": first}]})
        self.assertEqual([], result["accepted"]["entries"])
        self.assertEqual({"value": 7000, "seq": second},
                         {k: result["rejected"]["entries"][0][k] for k in ("value", "seq")})
        self.assertEqual(second, self.store.changes(0)["entries"][0]["seq"])

    NOW = 1_800_000_000  # 2027-01-15, on the server's clock
    DAY = 86400

    def at(self, days=0):
        """The server's clock [days] on."""
        return unittest.mock.patch.object(srv.time, "time", lambda: self.NOW + days * self.DAY)

    def made(self, value, days=0, **more):
        """An entry stamped now, on the server's clock [days] on."""
        return {**self.entry(value, (self.NOW + days * self.DAY) * 1000), **more}

    def changes_kept(self, **asked):
        return [(c["habit"], c["date"], (c["before"] or {}).get("value"), c["after"]["value"])
                for c in self.store.history(**asked)["changes"]]

    def history_habits(self, *names):
        self.store.apply({"habits": [{"uuid": n, "mtime": 1, "data": {"name": n}} for n in names]})

    def test_what_a_day_said_before_is_kept_newest_first(self):
        self.history_habits("h1")
        with self.at():
            self.store.apply({"entries": [self.made(YES_MANUAL, notes="early")]})
            seq = self.store.apply({"entries": [self.made(NO, 1)]})["seq"]
            newest, first = self.store.history()["changes"]
        self.assertEqual({"seq": seq, "at": self.NOW * 1000, "habit": "h1", "date": "2026-10-16",
                          "before": {"value": YES_MANUAL, "notes": "early"}, "after": {"value": NO, "notes": ""}}, newest)
        self.assertIsNone(first["before"], "the day had no entry")

    def test_a_put_back_is_a_change_that_can_be_put_back(self):
        self.history_habits("h1")
        with self.at():
            self.store.apply({"entries": [self.made(YES_MANUAL)]})
            seq = self.store.apply({"entries": [self.made(NO, 1)]})["seq"]
            self.store.apply({"entries": [self.made(YES_MANUAL, 0, baseSeq=seq)]})
            self.assertEqual([("h1", "2026-10-16", NO, YES_MANUAL), ("h1", "2026-10-16", YES_MANUAL, NO),
                              ("h1", "2026-10-16", None, YES_MANUAL)], self.changes_kept())

    def test_a_write_that_changes_nothing_or_loses_is_no_change(self):
        self.history_habits("h1")
        with self.at():
            self.store.apply({"entries": [self.made(YES_MANUAL)]})
            self.store.apply({"entries": [self.made(YES_MANUAL, 1)]})  # the same again, newer
            self.store.apply({"entries": [self.made(NO, -1)]})  # older: loses
            self.store.apply({"entries": [self.made(-1, date="2026-10-15")]})  # a day cleared that said nothing
            with self.assertRaises(KeyError):
                self.store.apply({"entries": [self.made(SKIP, 2), {"habit": "h1"}]})  # fails half way
            self.assertEqual([("h1", "2026-10-16", None, YES_MANUAL)], self.changes_kept())

    def test_changes_are_dropped_after_60_days(self):
        self.history_habits("h1")
        with self.at():
            self.store.apply({"entries": [self.made(YES_MANUAL)]})
        with self.at(59):
            self.assertEqual(1, len(self.changes_kept()))
        with self.at(61):
            self.assertEqual([], self.changes_kept(), "not shown, though no write has dropped it yet")
            self.store.apply({"entries": [self.made(NO, 61)]})
            self.assertEqual([(YES_MANUAL, NO)], self.store.db.execute("SELECT old_value, value FROM entry_changes").fetchall())

    def test_a_history_arriving_is_not_a_list_of_changes(self):
        self.history_habits("h1")
        days = [(datetime.date(2024, 1, 1) + datetime.timedelta(days=n)).isoformat() for n in range(1200)]
        with self.at():
            # A new server and a phone with its habits: every day again, with the stamps they had.
            self.store.apply({"entries": [self.made(YES_MANUAL, n - 1200, date=d) for n, d in enumerate(days)][:1150]})
            self.store.apply({"entries": [self.made(YES_MANUAL, -100, date="2023-01-01"),
                                          self.entry(YES_MANUAL, 1, "2023-01-02")]})  # an import's stamp
            self.store.apply({"ifAbsent": True, "entries": [self.made(YES_MANUAL, date="2023-01-03")]})
            self.assertEqual([], self.changes_kept()[10:], "no more than the few made lately")
            self.store.db.execute("DELETE FROM entry_changes")
            self.store.apply({"entries": [self.made(NO, date=f"2022-{1 + n // 28:02d}-{1 + n % 28:02d}") for n in range(101)]})
            self.assertEqual([], self.changes_kept(), "more at once than anyone enters")
            # What it replaces is still kept: that is what would be lost.
            self.store.apply({"entries": [self.made(SKIP, 1, date=d) for d in days[:150]]})
            self.assertEqual(150, len(self.changes_kept(limit=500)))
            # Two weeks without signal are changes.
            self.store.db.execute("DELETE FROM entry_changes")
            self.store.apply({"entries": [self.made(NO, -n % 14, date=f"2021-{1 + n // 28:02d}-{1 + n % 28:02d}") for n in range(90)]})
            self.assertEqual(90, len(self.changes_kept()))

    def test_history_pages_and_asks_for_one_habit_or_day(self):
        self.history_habits("h1", "h2")
        with self.at():
            for n in range(1, 6):
                self.store.apply({"entries": [self.made(n * 1000, date=f"2026-10-{n:02d}", habit="h2" if n == 3 else "h1")]})
            page = self.store.history(limit=2)
            self.assertEqual(([5000, 4000], True), ([c["after"]["value"] for c in page["changes"]], page["more"]))
            page = self.store.history(limit=3, before=page["changes"][-1]["seq"])
            self.assertEqual(([3000, 2000, 1000], False), ([c["after"]["value"] for c in page["changes"]], page["more"]))
            self.assertEqual([("h2", "2026-10-03", None, 3000)], self.changes_kept(habit="h2"))
            self.assertEqual([("h1", "2026-10-04", None, 4000)], self.changes_kept(habit="h1", day="2026-10-04"))
            with unittest.mock.patch.object(srv, "HISTORY_PAGE_MAX", 4):
                self.assertEqual(4, len(self.changes_kept(limit=1000)), "no page is longer than this")

    def test_the_changes_of_a_deleted_habit_are_not_offered(self):
        self.history_habits("h1", "h2")
        with self.at():
            self.store.apply({"entries": [self.made(YES_MANUAL), self.made(YES_MANUAL, habit="h2")]})
            self.store.apply({"habits": [{"uuid": "h1", "mtime": 9, "deleted": True}]})
            self.assertEqual(["h2"], [c[0] for c in self.changes_kept()])

    def test_a_client_past_the_seq_gets_everyone_a_new_epoch(self):
        self.store.apply({"entries": [self.entry(YES_MANUAL, 1)]})
        first = self.store.changes(0)
        epoch = first["epoch"]
        self.assertEqual(epoch, self.store.changes(first["seq"], epoch=epoch)["epoch"])  # nothing went back
        # Restored from a backup: a client has read further than the server has written.
        answer = self.store.changes(first["seq"] + 5, wait_s=30, epoch=epoch)  # answers at once
        self.assertNotEqual(epoch, answer["epoch"])
        # Another client, behind the server's seq, still hears of it; the new epoch stays put.
        self.assertEqual(answer["epoch"], self.store.changes(0, epoch=epoch)["epoch"])
        self.assertEqual(answer["epoch"], self.store.changes(first["seq"] + 5, epoch=epoch)["epoch"])
        self.assertEqual(answer["epoch"], self.store.changes(0)["epoch"])

    def test_a_write_cant_hide_a_restore(self):
        self.store.apply({"entries": [self.entry(YES_MANUAL, 1, f"2026-10-{d:02d}") for d in range(1, 6)]})
        page = self.store.changes(0)
        epoch, read = page["epoch"], page["seq"] + 3  # the client read 3 changes the backup lacks
        seq = self.store.seq()
        # Enough records to move seq past what the client read, had they gone in.
        many = [self.entry(NO, 9, f"2026-09-{d:02d}") for d in range(1, 11)]
        with self.assertRaises(srv.StaleEpoch) as refused:
            self.store.apply({"epoch": epoch, "since": read, "entries": many})
        self.assertNotEqual(epoch, refused.exception.epoch)
        self.assertEqual(seq, self.store.seq())  # nothing written
        # Every other client hears of it too, and a write from the new history goes in.
        self.assertEqual(refused.exception.epoch, self.store.changes(0, epoch=epoch)["epoch"])
        self.store.apply({"epoch": refused.exception.epoch, "since": 0, "entries": many})
        self.assertEqual(seq + len(many), self.store.seq())

    def test_a_write_from_the_current_history_goes_in(self):
        page = self.store.changes(0)
        result = self.store.apply({"epoch": page["epoch"], "since": page["seq"], "entries": [self.entry(YES_MANUAL, 1)]})
        self.assertEqual(1, len(result["accepted"]["entries"]))
        for bad in ({"epoch": "1"}, {"epoch": page["epoch"], "since": True}):
            with self.assertRaises(ValueError):
                self.store.apply({**bad, "entries": []})

    def test_a_write_that_fails_half_way_leaves_nothing(self):
        with self.assertRaises(ValueError):
            self.store.apply({"entries": [self.entry(YES_MANUAL, 1), {"habit": "h1", "date": "not a day", "value": 2, "mtime": 1}]})
        self.store.apply({"entries": [self.entry(NO, 5, "2026-10-01")]})
        self.assertEqual(["2026-10-01"], [e["date"] for e in self.store.changes(0)["entries"]])

    def test_a_habit_write_keeps_the_fields_it_leaves_out(self):
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"name": "Read", "icon": "book", "timer": True}}]})
        # xrnloop doesn't know icon and timer: an edit from it keeps them.
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 2, "data": {"name": "Read more"}}]})
        data = self.store.changes(0)["habits"][0]["data"]
        self.assertEqual(("Read more", "book", True), (data["name"], data["icon"], data["timer"]))
        result = self.store.apply({"habits": [{"uuid": "h1", "mtime": 3, "baseSeq": 0, "data": {"name": "Stale"}}]})
        self.assertEqual("Read more", result["rejected"]["habits"][0]["data"]["name"])

    def test_a_habits_step_is_kept_and_an_older_client_cant_wipe_it(self):
        # xrnloop's number flick goes by it (2026-11-15).
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"name": "Run", "type": 1, "step": 0.25}}]})
        self.assertEqual(0.25, self.store.changes(0)["habits"][0]["data"]["step"])
        # xrnrule and an xrnloop from before don't know it: their edits keep it.
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 2, "data": {"name": "Run more", "icon": "run"}}]})
        data = self.store.changes(0)["habits"][0]["data"]
        self.assertEqual(("Run more", 0.25), (data["name"], data["step"]))
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 3, "data": {"step": 2}}]})
        self.assertEqual(2.0, self.store.changes(0)["habits"][0]["data"]["step"])

    def test_a_habit_written_without_a_step_has_one_of_1(self):
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"name": "Read"}}]})
        self.assertEqual(1.0, self.store.changes(0)["habits"][0]["data"]["step"])

    def test_a_habit_stored_before_the_step_comes_back_as_it_was(self):
        # Written by a server from before 2026-11-15: no step until it is next written.
        old = {k: v for k, v in srv.clean_habit_data({"name": "Read"}).items() if k != "step"}
        self.store.db.execute("INSERT INTO habits(uuid, data, mtime, deleted, seq) VALUES('h1', ?, 1, 0, ?)",
                              (json.dumps(old, sort_keys=True), self.store._next_seq()))
        self.store.db.commit()
        self.assertNotIn("step", self.store.changes(0)["habits"][0]["data"])
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 2, "data": {"name": "Read a book"}}]})
        self.assertEqual(1.0, self.store.changes(0)["habits"][0]["data"]["step"])

    def test_a_step_that_isnt_more_than_0_is_refused(self):
        for bad in (0, -1, "lots", float("nan"), float("inf")):
            with self.assertRaises((ValueError, TypeError), msg=bad):
                self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"step": bad}}]})
        self.assertEqual([], self.store.changes(0)["habits"])

    def test_bad_base_seq_is_refused(self):
        with self.assertRaises(ValueError):
            self.store.apply({"entries": [{**self.entry(1, 1), "baseSeq": "3"}]})

    def test_identical_write_does_not_bump_seq(self):
        self.store.apply({"entries": [self.entry(YES_MANUAL, 100)]})
        seq = self.store.seq()
        self.store.apply({"entries": [self.entry(YES_MANUAL, 200)]})
        self.assertEqual(seq, self.store.seq())

    def test_a_deleted_habit_stays_in_the_feed_marked_deleted(self):
        self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"name": "Plank"}},
                                     {"uuid": "h2", "mtime": 1, "data": {"name": "Read"}}]})
        self.store.apply({"habits": [{"uuid": "h2", "mtime": 2, "deleted": True, "data": {"name": "Read"}}]})
        deleted = {h["uuid"]: h["deleted"] for h in self.store.changes(0)["habits"]}
        self.assertEqual({"h1": False, "h2": True}, deleted)

    def test_long_poll_wakes_on_write(self):
        seq = self.store.seq()
        threading.Timer(0.2, lambda: self.store.apply({"entries": [self.entry(YES_MANUAL, 1)]})).start()
        start = time.monotonic()
        result = self.store.changes(seq, wait_s=5)
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(1, len(result["entries"]))

    def test_bad_habit_data_is_refused(self):
        with self.assertRaises(ValueError):
            self.store.apply({"habits": [{"uuid": "h1", "mtime": 1, "data": {"freqNum": 0}}]})

    def test_day_start_hour_is_kept_and_wakes_long_polls(self):
        self.assertEqual(0, self.store.changes(0)["dayStartHour"])
        seq = self.store.seq()
        threading.Timer(0.2, lambda: self.store.apply({"dayStartHour": 3})).start()
        start = time.monotonic()
        page = self.store.changes(seq, wait_s=5)
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(3, page["dayStartHour"])
        self.assertEqual(3, self.store.changes(0)["dayStartHour"])
        seq = self.store.seq()
        self.store.apply({"dayStartHour": 3, "entries": []})  # unchanged: no new seq
        self.assertEqual(seq, self.store.seq())
        for bad in (24, -1, "3", True):
            with self.assertRaises(ValueError):
                self.store.apply({"dayStartHour": bad})


class ServerTest(unittest.TestCase):
    def test_requests_that_come_together_all_wait_their_turn(self):
        """As many as come at once are let in, also while the server is busy with another."""
        httpd = srv.Server(("127.0.0.1", 0), srv.Handler)  # listening, and not answering yet
        callers = []
        try:
            for _ in range(60):
                callers.append(socket.create_connection(httpd.server_address, timeout=0.5))
        finally:
            for c in callers:
                c.close()
            httpd.server_close()
        self.assertEqual(60, len(callers))


class HttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import bcrypt

        cls.tmp = tempfile.TemporaryDirectory()
        users = os.path.join(cls.tmp.name, "htpasswd")
        with open(users, "w") as f:
            f.write("alex:" + bcrypt.hashpw(b"secret", bcrypt.gensalt(4)).decode() + "\n")
        web = os.path.join(cls.tmp.name, "web")
        os.makedirs(web)
        with open(os.path.join(web, "index.html"), "w") as f:
            f.write("<!doctype html>hi")
        srv.args = type("Args", (), {"data": os.path.join(cls.tmp.name, "data"), "users": users, "web": web})()
        srv.FAIL_DELAY_S = 0
        srv.logins = srv.SharedLogin(users, srv.SERVICE)
        cls.httpd = srv.Server(("127.0.0.1", 0), srv.Handler)
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        for s in srv.stores.values():
            s.db.close()
        srv.stores.clear()
        cls.tmp.cleanup()

    def request(self, path, body=None, password="secret", headers=None):
        req = urllib.request.Request(self.base + path, method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None)
        req.add_header("Authorization", "Basic " + base64.b64encode(f"alex:{password}".encode()).decode())
        req.add_header("Content-Type", "application/json")
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode(), r.headers

    def test_health_and_static_need_no_login(self):
        with urllib.request.urlopen(self.base + "/xrnloop/health") as r:
            self.assertEqual("ok", r.read().decode())
        with urllib.request.urlopen(self.base + "/") as r:
            self.assertIn("hi", r.read().decode())
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(self.base + "/../users")
        self.assertEqual(404, e.exception.code)

    def test_wrong_password_and_web_client_challenge(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.request("/api/changes?since=0", password="nope")
        self.assertEqual(401, e.exception.code)
        self.assertIn("Basic", e.exception.headers.get("WWW-Authenticate"))
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.request("/api/changes?since=0", password="nope", headers={"X-Xrn-Client": "web"})
        self.assertIsNone(e.exception.headers.get("WWW-Authenticate"))

    def logged_after(self, raw, close, done=("Traceback", "dropped", "long-poll")):
        """What the server logs once [raw] is sent and [close] has ended the connection."""
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as log:
            s = socket.create_connection(("127.0.0.1", self.httpd.server_address[1]), timeout=10)
            s.sendall(raw)
            time.sleep(0.3)
            close(s)
            for _ in range(500):  # the handler finishes on its own thread
                if any(word in log.getvalue() for word in done):
                    break
                time.sleep(0.01)
            time.sleep(0.1)
        return log.getvalue()

    def test_a_long_poll_whose_caller_gave_up_ends_with_no_answer_and_no_traceback(self):
        # The laptop's daemon gives up on a long-poll after 65 s. When its tailnet path stalls, the
        # request reaches here late, and the answer, 50 s on, met the socket Funnel had closed by
        # then: a BrokenPipeError traceback in the log, 288 of them in two weeks.
        self.assertLessEqual(srv.GONE_CHECK_S, 10)  # a caller gone holds its thread no longer than this
        login = base64.b64encode(b"alex:secret")
        started = time.monotonic()
        with unittest.mock.patch.object(srv, "GONE_CHECK_S", 1):
            log = self.logged_after(
                b"GET /api/changes?since=1000000000&wait=30 HTTP/1.1\r\nHost: x\r\nAuthorization: Basic " + login + b"\r\n\r\n",
                lambda s: s.close())
        self.assertIn("caller left a long-poll", log)
        self.assertNotIn("Traceback", log)
        self.assertLess(time.monotonic() - started, 10)  # not held the 30 s it asked for

    CUT_UPLOAD = (b"POST /api/changes HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\nAuthorization: Basic " +
                  base64.b64encode(b"alex:secret") + b"\r\nContent-Length: 4000\r\n\r\n" + b'{"habits": [' + b" " * 1000)

    def test_a_caller_that_hangs_up_mid_upload_is_one_line_in_the_log_not_a_500(self):
        # The reset was taken for a failed write here: "write failed", a 500 (which xrnhub's log
        # page counts as an error), and then a traceback as that answer met the closed socket.
        def reset(s):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            s.close()
        log = self.logged_after(self.CUT_UPLOAD, reset)
        self.assertNotIn("Traceback", log)
        self.assertNotIn(" 500 ", log)
        self.assertIn("connection dropped: ConnectionResetError", log)

    def test_an_upload_cut_short_is_answered_as_such(self):
        answer = []

        def half_close(s):
            s.shutdown(socket.SHUT_WR)
            answer.append(b"".join(iter(lambda: s.recv(4096), b"")))
            s.close()
        log = self.logged_after(self.CUT_UPLOAD, half_close, done=('" 400 ',))
        self.assertRegex(answer[0], rb"^HTTP/1\.[01] 400 ")
        self.assertIn(b"the upload stopped short", answer[0])
        self.assertNotIn("Traceback", log)

    def test_round_trip(self):
        body = {"habits": [{"uuid": "abc", "mtime": 1, "data": {"name": "Plank"}}],
                "entries": [{"habit": "abc", "date": "2026-10-16", "value": YES_MANUAL, "mtime": 1}]}
        status, text, _ = self.request("/xrnloop/api/changes", body)
        self.assertEqual(200, status)
        _, text, _ = self.request("/api/changes?since=0")
        feed = json.loads(text)
        self.assertEqual(["abc"], [h["uuid"] for h in feed["habits"]])
        self.assertEqual([("2026-10-16", YES_MANUAL)], [(e["date"], e["value"]) for e in feed["entries"]])

    def test_history_needs_the_login_and_refuses_what_is_no_number_or_day(self):
        def forget():  # the other tests share this account
            for table, key in (("habits", "uuid"), ("entries", "habit"), ("entry_changes", "habit")):
                srv.stores["alex"].db.execute(f"DELETE FROM {table} WHERE {key}='undo'")
            srv.stores["alex"].db.commit()

        self.addCleanup(forget)
        self.request("/api/changes", {"habits": [{"uuid": "undo", "mtime": 1, "data": {"name": "Plank"}}], "entries": [
            {"habit": "undo", "date": "2026-10-16", "value": YES_MANUAL, "mtime": int(time.time() * 1000)}]})
        _, text, _ = self.request("/xrnloop/api/history?habit=undo&date=2026-10-16&limit=1")
        page = json.loads(text)
        self.assertFalse(page["more"])
        self.assertEqual([("undo", None, {"value": YES_MANUAL, "notes": ""})],
                         [(c["habit"], c["before"], c["after"]) for c in page["changes"]])
        self.assertEqual(401, self.status_of("/api/history", password="wrong"))
        for bad in ("limit=x", "limit=0", "limit=-1", "before=x", "before=99999999999999999999", "date=today", "date=2026-02-30"):
            self.assertEqual(400, self.status_of(f"/api/history?{bad}"), bad)

    def status_of(self, path, **kw):
        try:
            return self.request(path, **kw)[0]
        except urllib.error.HTTPError as e:
            return e.code

    def test_wrong_passwords_lock_out_that_address_only(self):
        guesser = {"X-Forwarded-For": "203.0.113.9"}  # as Funnel's proxy passes it on
        for i in range(srv.FAIL_LIMIT):
            self.assertEqual(401, self.status_of("/api/changes?since=0", password=f"nope {i}", headers=guesser))
        # Locked out now, even with the right password; everyone else isn't.
        self.assertEqual(429, self.status_of("/api/changes?since=0", headers=guesser))
        self.assertEqual(200, self.status_of("/api/changes?since=0", headers={"X-Forwarded-For": "203.0.113.10"}))

    def test_a_made_up_first_hop_doesnt_dodge_the_lockout(self):
        for i in range(srv.FAIL_LIMIT):
            forwarded = {"X-Forwarded-For": f"198.51.100.{i}, 203.0.113.20"}  # what a proxy appends to
            self.assertEqual(401, self.status_of("/api/changes?since=0", password=f"nope {i}", headers=forwarded))
        forwarded = {"X-Forwarded-For": "198.51.100.200, 203.0.113.20"}
        self.assertEqual(429, self.status_of("/api/changes?since=0", headers=forwarded))

    def test_an_ipv6_guesser_is_its_64_not_each_address_in_it(self):
        for i in range(srv.FAIL_LIMIT):  # a new address of its own /64 for every guess
            guesser = {"X-Forwarded-For": f"2001:db8:1:2::{i + 1:x}"}
            self.assertEqual(401, self.status_of("/api/changes?since=0", password=f"nope {i}", headers=guesser))
        self.assertEqual(429, self.status_of("/api/changes?since=0", headers={"X-Forwarded-For": "2001:db8:1:2:aaaa::1"}))
        self.assertEqual(200, self.status_of("/api/changes?since=0", headers={"X-Forwarded-For": "2001:db8:1:3::1"}))
        self.assertEqual("203.0.113.40", srv.guesser("::ffff:203.0.113.40"))
        self.assertEqual("not an address", srv.guesser("not an address"))

    def test_a_name_that_isnt_there_costs_a_check_like_one_that_is(self):
        import bcrypt

        def checks(name, password):
            with unittest.mock.patch.object(bcrypt, "checkpw", wraps=bcrypt.checkpw) as checkpw:
                self.assertEqual(401, self.guess_as(name, password, "203.0.113.62"))
            return checkpw.call_count
        self.assertEqual(1, checks("alex", "nope"))
        self.assertEqual(1, checks("nobody", "nope"))  # none: the answer came sooner, and said so
        self.assertEqual(1, checks("nobody", "secret"))

    def test_a_request_with_no_password_isnt_held(self):
        # The hold after a wrong password slows a guesser down. One that sent no password guessed
        # nothing, and each held a thread for the hold all the same.
        def timed(addr, **headers):
            start = time.monotonic()
            status = self.raw("GET", "/api/changes?since=0", headers={"X-Forwarded-For": addr, **headers})[0]
            return status, time.monotonic() - start
        srv.logins.failures["203.0.113.61"] = {i: (time.monotonic(), "alex", ()) for i in range(srv.FAIL_LIMIT)}  # locked out
        with unittest.mock.patch.object(srv, "FAIL_DELAY_S", 0.5):
            for addr, status in (("203.0.113.60", 401), ("203.0.113.61", 429)):
                got, took = timed(addr)
                self.assertEqual(status, got)
                self.assertLess(took, 0.4, addr)
                got, took = timed(addr, Authorization=self.basic("nope"))
                self.assertEqual(status, got)
                self.assertGreaterEqual(took, 0.5, addr)

    def test_guesses_sent_at_once_still_stop_at_the_limit(self):
        def slow_wrong(*_):  # bcrypt takes a while: every guess is in flight at once
            time.sleep(0.3)
            return False
        guesser = {"X-Forwarded-For": "203.0.113.30"}
        limit, n = 3, 12  # a limit the test server's listen backlog lets every guess reach at once
        start = threading.Barrier(n)
        def guess(i):
            start.wait()
            return self.status_of("/api/changes?since=0", password=f"nope {i}", headers=guesser)
        with unittest.mock.patch.object(srv.logins, "check_password", slow_wrong), unittest.mock.patch.object(srv, "FAIL_LIMIT", limit):
            with concurrent.futures.ThreadPoolExecutor(n) as pool:
                statuses = list(pool.map(guess, range(n)))
        self.assertEqual(limit, statuses.count(401))
        self.assertEqual(n - limit, statuses.count(429))

    def guess_as(self, name, password, addr):
        login = base64.b64encode(f"{name}:{password}".encode()).decode()
        return self.raw("GET", "/api/changes?since=0", headers={"Authorization": f"Basic {login}", "X-Forwarded-For": addr})[0]

    def test_a_right_login_clears_only_its_own_users_mistakes(self):
        # A login for one account wiped the whole address's count: guesses at another name from
        # the same address started over with every login of the first.
        addr = "203.0.113.80"
        for i in range(5):
            self.assertEqual(401, self.guess_as("admin", f"nope {i}", addr))
        for i in range(4):
            self.assertEqual(401, self.guess_as("alex", f"more {i}", addr))
        srv.logins.cache.clear()
        self.assertEqual(200, self.guess_as("alex", "secret", addr))  # alex's four go, admin's five stay
        for i in range(srv.FAIL_LIMIT - 5):
            self.assertEqual(401, self.guess_as("admin", f"again {i}", addr))
        self.assertEqual(429, self.guess_as("admin", "nope", addr))

    def test_a_device_sending_the_password_it_had_clears_nothing(self):
        # The phone sends its password with every request. Behind the same address as a guesser
        # (home Wi-Fi, a carrier's shared address) it cleared the guesser's count with every
        # sync, so the guesses never ran out. A password already found right (the auth cache) is
        # a session, not a login.
        addr = "203.0.113.81"
        self.assertEqual(200, self.guess_as("alex", "secret", addr))  # the phone, signed in
        for i in range(srv.FAIL_LIMIT - 1):
            self.assertEqual(401, self.guess_as("alex", f"nope {i}", addr))
            self.assertEqual(200, self.guess_as("alex", "secret", addr))  # it syncs on
        self.assertEqual(401, self.guess_as("alex", "nope", addr))
        self.assertEqual(429, self.guess_as("alex", "nope", addr))

    def test_a_login_in_flight_is_not_a_wrong_guess(self):
        # Counted as wrong before it was checked, a right login being checked took a place: two
        # clients signing in at once, at an address with a few mistakes behind it, got a 429,
        # which the phone takes for a lockout that needs the user.
        addr = "203.0.113.82"
        real = srv.logins.check_password
        def slow(*login):
            time.sleep(0.3)
            return real(*login)
        with unittest.mock.patch.object(srv, "FAIL_LIMIT", 3):
            self.assertEqual(401, self.guess_as("alex", "nope", addr))
            self.assertEqual(401, self.guess_as("alex", "nope either", addr))  # one place left
            srv.logins.cache.clear()
            start = threading.Barrier(2)
            def login(_):
                start.wait()
                return self.guess_as("alex", "secret", addr)
            with unittest.mock.patch.object(srv.logins, "check_password", slow):
                with concurrent.futures.ThreadPoolExecutor(2) as pool:
                    self.assertEqual([200, 200], list(pool.map(login, range(2))))

    def test_numbers_that_arent(self):
        self.assertEqual(400, self.status_of("/api/changes?since=0&wait=nan"))
        self.assertEqual(400, self.status_of("/api/changes?since=0&wait=inf"))
        for bad in (b'{"habits":[{"uuid":"n","mtime":1,"data":{"targetValue":NaN}}],"entries":[]}',
                    b'{"habits":[{"uuid":"n","mtime":1,"data":{"targetValue":1e999}}],"entries":[]}',
                    b'{"habits":[{"uuid":"n","mtime":1e999,"data":{}}],"entries":[]}',
                    b'{"habits":[],"entries":[{"habit":"n","date":"2026-10-16","value":1180591620717411303424,"mtime":1}]}'):
            token = base64.b64encode(b"alex:secret").decode()
            status, _ = self.raw("POST", "/api/changes", bad, {"Authorization": f"Basic {token}"})
            self.assertEqual(400, status, bad)

    def post_raw(self, body):
        """POST /api/changes with [body] as it is: (status, the answer's text)."""
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        conn.request("POST", "/api/changes", body=body, headers={"Authorization": self.basic()})
        with conn.getresponse() as res:  # no answer at all raises here
            answer = res.status, res.read().decode()
        conn.close()
        return answer

    def test_a_body_nested_deeper_than_json_loads_goes_gets_an_answer(self):
        # Past the depth it parses (a few thousand levels, tens of thousands on Python 3.14),
        # json.loads raises RecursionError, which isn't a ValueError: it went past the handler's
        # except, and the connection closed with no answer and a traceback in the log.
        entry = b'{"habit":"deep","date":"2026-10-16","value":2,"mtime":1}'
        body = b'{"entries":[' + entry + b'],"x":' + b"[" * 100_000 + b"]" * 100_000 + b"}"
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as log:
            status, text = self.post_raw(body)
        self.assertEqual((400, True), (status, "nested" in text))
        self.assertNotIn("Traceback", log.getvalue())
        _, feed, _ = self.request("/api/changes?since=0")
        self.assertNotIn("deep", [e["habit"] for e in json.loads(feed)["entries"]])

    def test_a_body_nested_up_to_the_limit_is_taken(self):
        def nested(depth):  # {"entries": [], "x": [[...]]}: the outermost object is level 1
            return b'{"entries":[],"x":' + b"[" * (depth - 1) + b"]" * (depth - 1) + b"}"
        self.assertEqual(200, self.post_raw(nested(srv.MAX_DEPTH))[0])
        status, text = self.post_raw(nested(srv.MAX_DEPTH + 1))
        self.assertEqual((400, True), (status, "nested" in text))

    def test_a_write_from_a_lost_history_gets_409(self):
        _, text, _ = self.request("/api/changes?since=0")
        feed = json.loads(text)
        body = json.dumps({"epoch": feed["epoch"], "since": feed["seq"] + 100, "entries": []}).encode()
        status, res = self.raw("POST", "/api/changes", body, {"Authorization": self.basic(), "Content-Type": "application/json"})
        self.assertEqual(409, status)
        _, text, _ = self.request("/api/changes?since=0")
        self.assertNotEqual(feed["epoch"], json.loads(text)["epoch"])

    def test_numbers_too_big_for_the_database(self):
        self.assertEqual(400, self.status_of("/api/changes?since=" + "9" * 30))

    def fetch(self, path, **headers):
        """Unlike request(): the raw status and headers, for what the browser's cache sees."""
        req = urllib.request.Request(f"{self.base}{path}", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def web_file(self, name, data):
        path = os.path.join(srv.args.web, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        self.addCleanup(lambda: os.path.exists(path) and os.remove(path))
        return path

    def test_a_file_that_has_not_changed_costs_a_304(self):
        self.web_file("app.js", b"// the app")
        status, headers, body = self.fetch("/app.js")
        self.assertEqual(200, status)
        self.assertEqual("no-cache", headers["Cache-Control"])
        self.assertGreater(len(body), 0)
        again = self.fetch("/app.js", **{"If-None-Match": headers["ETag"]})
        self.assertEqual((304, b""), (again[0], again[2]))
        self.assertEqual(headers["ETag"], again[1]["ETag"])
        self.assertIsNone(again[1]["Content-Length"])  # it would describe the file, not this answer
        self.assertEqual(200, self.fetch("/app.js", **{"If-None-Match": '"stale"'})[0])

    def test_a_deploy_changes_the_tag(self):
        self.web_file("app.js", b"// the app")
        tag = self.fetch("/app.js")[1]["ETag"]
        self.web_file("app.js", b"// the next release")
        status, headers, _ = self.fetch("/app.js", **{"If-None-Match": tag})
        self.assertEqual(200, status)
        self.assertNotEqual(tag, headers["ETag"])

    def test_a_file_is_read_and_packed_once_until_it_changes(self):
        # Every GET of app.js read it, hashed it and gzipped it again, a 304 too, with no login.
        path = self.web_file("app.js", b"// the app\n" * 200)
        os.utime(path, ns=(time.time_ns() - 10**10,) * 2)  # written a while ago
        reads, real_open = [], open
        def counting(file, *a, **kw):
            if file == path:
                reads.append(file)
            return real_open(file, *a, **kw)
        with unittest.mock.patch("builtins.open", counting), \
                unittest.mock.patch.object(srv.gzip, "compress", wraps=gzip.compress) as packs:
            first = self.fetch("/app.js", **{"Accept-Encoding": "gzip"})
            again = self.fetch("/app.js", **{"Accept-Encoding": "gzip"})
            self.assertEqual(304, self.fetch("/app.js", **{"If-None-Match": first[1]["ETag"]})[0])
            self.assertEqual(b"// the app\n" * 200, self.fetch("/app.js")[2])
        self.assertEqual(first[2], again[2])
        self.assertEqual(b"// the app\n" * 200, gzip.decompress(again[2]))
        self.assertEqual((1, 1), (len(reads), packs.call_count))
        # A deploy: the next request has the new file.
        self.web_file("app.js", b"// the next release\n" * 200)
        self.assertEqual(b"// the next release\n" * 200, self.fetch("/app.js")[2])

    def test_a_file_just_rewritten_is_read_again_though_its_time_and_size_are_the_same(self):
        # A file's time moves in clock ticks: two writes within one look the same.
        self.web_file("app.js", b"A" * 2000)
        self.assertEqual(b"A" * 2000, self.fetch("/app.js")[2])
        self.web_file("app.js", b"B" * 2000)
        self.assertEqual(b"B" * 2000, self.fetch("/app.js")[2])

    def test_fonts_are_kept_and_not_packed_again(self):
        self.web_file("fonts/a.woff2", os.urandom(4096))
        status, headers, _ = self.fetch("/fonts/a.woff2", **{"Accept-Encoding": "gzip"})
        self.assertEqual(200, status)
        self.assertIn("max-age", headers["Cache-Control"])
        self.assertIsNone(headers["Content-Encoding"])

    def test_the_data_is_never_kept(self):
        token = base64.b64encode(b"alex:secret").decode()
        status, headers, _ = self.fetch("/api/changes?since=0", Authorization=f"Basic {token}")
        self.assertEqual((200, "no-store"), (status, headers["Cache-Control"]))
        self.assertIsNone(headers["ETag"])

    def test_the_policy_follows_index_html(self):
        page = os.path.join(srv.args.web, "index.html")
        with open(page) as f:
            original = f.read()
        def restore():
            with open(page, "w") as f:
                f.write(original)
        self.addCleanup(restore)
        for script in ("first()", "second()"):
            with open(page, "w") as f:
                f.write(f"<script>{script}</script>")
            digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
            with urllib.request.urlopen(self.base + "/") as r:
                self.assertIn(digest, r.headers["Content-Security-Policy"])

    def test_head_answers_like_get_with_no_body(self):
        status, res = self.raw("HEAD", "/health")
        self.assertEqual(200, status)
        self.assertEqual("2", res.headers["Content-Length"])

    def test_a_null_string_field_is_empty(self):
        self.assertEqual("", srv.clean_habit_data({"name": "N", "unit": None})["unit"])

    def test_a_cookie_with_a_non_ascii_mac_is_just_refused(self):
        self.assertIsNone(srv.logins.check_session(f"{srv.logins.cookie}=c29ubg.9999999999.\u00e9\u00e9"))

    def test_an_unparseable_request_gets_an_answer(self):
        with socket.create_connection(("127.0.0.1", self.httpd.server_address[1]), timeout=10) as s:
            s.sendall(b"GARBAGE\r\n\r\n")
            self.assertIn(b"400", s.recv(200))

    def test_a_connection_that_goes_quiet_is_let_go(self):
        # With no timeout, a client that stopped half way through its request held a thread for good.
        self.assertGreater(srv.Handler.timeout, srv.MAX_WAIT_S)  # and longer than any long poll
        with unittest.mock.patch.object(srv.Handler, "timeout", 0.3):
            with socket.create_connection(("127.0.0.1", self.httpd.server_address[1]), timeout=10) as s:
                s.sendall(b"GET /api/changes?since=0 HTTP/1.1\r\nHost: x\r\n")  # and then nothing
                start = time.monotonic()
                self.assertEqual(b"", s.recv(100))
                self.assertLess(time.monotonic() - start, 5)

    def test_the_log_shows_a_callers_control_characters_escaped(self):
        # The request line and X-Forwarded-For are the caller's. Written raw, an escape sequence
        # rewrote the terminal, and a \r started a line of its own where xrnhub reads the log.
        forged = b'2026-11-06_01:09:14.23919 198.51.100.66 "POST /api/changes HTTP/1.1" 200 -'
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as log:
            for raw in (b"GET /a\x1b[2Jb HTTP/1.1\r\nX-Forwarded-For: 203.0.113.70\x1b]0;hi\x07\r\n\r\n",
                        b"GET /a\r" + forged + b" HTTP/1.1\r\n\r\n"):
                with socket.create_connection(("127.0.0.1", self.httpd.server_address[1]), timeout=10) as s:
                    s.sendall(raw)
                    while s.recv(4096):
                        pass
        text = log.getvalue()
        self.assertIn("203.0.113.70\\x1b]0;hi\\x07", text)
        self.assertIn("/a\\x1b[2Jb", text)
        self.assertIn("/a\\x0d2026-11-06", text)
        self.assertEqual([], [c for c in text if c != "\n" and (ord(c) < 0x20 or 0x7F <= ord(c) < 0xA0)])

    def test_no_answer_names_the_python_version(self):
        # The Server header said "<name>/1 Python/3.x.y" on every answer, error pages included.
        for method in ("GET", "PATCH"):  # PATCH: http.server's own 501 page
            conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
            conn.request(method, "/health")
            res = conn.getresponse()
            res.read()
            conn.close()
            self.assertNotIn("Python", res.getheader("Server"), method)

    def raw(self, method, path, body=b"", headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        res = conn.getresponse()
        res.read()
        conn.close()
        return res.status, res

    def basic(self, password="secret"):
        return "Basic " + base64.b64encode(f"alex:{password}".encode()).decode()

    def test_the_web_app_signs_in_with_a_cookie_scripts_cannot_read(self):
        status, res = self.raw("POST", "/xrnloop/api/session", headers={"Authorization": self.basic(), "X-Xrn-Client": "web"})
        self.assertEqual(200, status)
        set_cookie = res.getheader("Set-Cookie")
        for flag in ("HttpOnly", "Secure", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, set_cookie)
        cookie = set_cookie.split(";")[0]
        web = {"Cookie": cookie, "X-Xrn-Client": "web"}
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers=web)[0])
        # Without the header another site's page can't add, the cookie is worth nothing.
        self.assertEqual(401, self.raw("GET", "/api/changes?since=0", headers={"Cookie": cookie})[0])
        # Nor does a forged, tampered or missing one, and a cookie can't mint a new one.
        who, expires, mac = cookie.partition("=")[2].split(".")
        for bad in (f"{who}.{int(expires) + 1}.{mac}", f"{who}.{expires}.{'0' * 64}", "junk", ""):
            self.assertEqual(401, self.raw("GET", "/api/changes?since=0", headers={"Cookie": f"{srv.logins.cookie}={bad}", "X-Xrn-Client": "web"})[0])
        self.assertEqual(401, self.raw("POST", "/api/session", headers=web)[0])
        self.assertEqual(401, self.raw("POST", "/api/session", headers={"Authorization": self.basic("nope"), "X-Xrn-Client": "web"})[0])
        status, res = self.raw("DELETE", "/api/session", headers=web)
        self.assertEqual(200, status)
        self.assertIn("Max-Age=0", res.getheader("Set-Cookie"))

    def a_cookie(self, expires):
        """A login cookie as make_session makes it, running out at [expires]: two made in the same
        second are the same cookie."""
        who = base64.urlsafe_b64encode(b"alex").decode().rstrip("=")
        body = f"{who}.{expires}"
        return f"{body}.{srv.logins.session_mac(body, srv.logins.password_tag('alex'))}"

    def as_web(self, cookie):
        return {"Cookie": f"{srv.logins.cookie}={cookie}", "X-Xrn-Client": "web"}

    def shared_list(self):
        """signed-out.json beside the users file: what every server that takes the cookie reads."""
        return os.path.join(os.path.dirname(srv.args.users), "signed-out.json")

    def read_list(self):
        try:
            with open(self.shared_list(), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def write_list(self, doc):
        """The shared list as another server (the hub) writes it: a new file in the old one's place."""
        with open(self.shared_list() + ".test", "w", encoding="utf-8") as f:
            f.write(doc if isinstance(doc, str) else json.dumps(doc))
        os.replace(self.shared_list() + ".test", self.shared_list())

    @staticmethod
    def hash_of(cookie):
        return hashlib.sha256(cookie.encode()).hexdigest()

    def test_a_cookie_signed_out_on_another_server_is_refused_here(self):
        # Signing out of xrnhub ended the cookie there only: a copy of it went on opening the
        # habits for the rest of its 30 days.
        expires = int(time.time()) + 8000
        cookie = self.a_cookie(expires)
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers=self.as_web(cookie))[0])
        self.write_list({**self.read_list(), self.hash_of(cookie): expires})
        self.assertEqual(401, self.raw("GET", "/api/changes?since=0", headers=self.as_web(cookie))[0])
        self.assertEqual(200, self.status_of("/api/changes?since=0"))  # a password still signs in

    def test_signing_out_ends_the_cookie_here_and_on_every_other_server(self):
        # DELETE /api/session only told the browser to drop its cookie: a copy of it (another
        # browser, a stolen one) went on signing in, here and on the hub, blocks and songs pages.
        expires = int(time.time()) + 8100
        mine, other = self.a_cookie(expires), self.a_cookie(expires + 1)
        self.assertEqual(200, self.raw("DELETE", "/xrnloop/api/session", headers=self.as_web(mine))[0])
        self.assertEqual(401, self.raw("GET", "/api/changes?since=0", headers=self.as_web(mine))[0])
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers=self.as_web(other))[0])
        self.assertEqual(expires, self.read_list()[self.hash_of(mine)])
        self.assertEqual(0o600, os.stat(self.shared_list()).st_mode & 0o777)
        # A sign-out with no session of ours puts nothing on the list.
        before = self.read_list()
        for cookie in ("junk", self.a_cookie(int(time.time()) - 5), ""):
            self.assertEqual(200, self.raw("DELETE", "/api/session", headers=self.as_web(cookie))[0])
        self.assertEqual(before, self.read_list())

    def test_a_missing_or_broken_list_breaks_no_sign_in(self):
        gone, live = self.a_cookie(int(time.time()) + 8200), self.a_cookie(int(time.time()) + 8300)
        srv.logins.end_session(f"{srv.logins.cookie}={gone}")
        self.write_list("{half a file")
        with unittest.mock.patch.object(sys, "stderr", io.StringIO()) as said:
            for _ in range(3):
                self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers=self.as_web(live))[0])
                # The list read before the file broke still holds.
                self.assertEqual(401, self.raw("GET", "/api/changes?since=0", headers=self.as_web(gone))[0])
            self.assertEqual(200, self.status_of("/api/changes?since=0"))
            self.assertEqual(200, self.raw("POST", "/api/session", headers={"Authorization": self.basic(), "X-Xrn-Client": "web"})[0])
        self.assertEqual(1, said.getvalue().count("signed-out.json"), said.getvalue())  # one line, not one a request
        os.remove(self.shared_list())
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers=self.as_web(live))[0])
        self.assertEqual(200, self.status_of("/api/changes?since=0"))
        self.assertEqual(200, self.raw("POST", "/api/session", headers={"Authorization": self.basic(), "X-Xrn-Client": "web"})[0])

    def test_a_new_session_is_never_one_signed_out(self):
        # A cookie is made from the name, the second it runs out and the password, so a sign-in in
        # the second of a sign-out (here or on another server) was handed the cookie just ended.
        clock = unittest.mock.Mock()
        clock.time.return_value = 1_900_000_100.5
        with unittest.mock.patch.object(srv, "time", clock):
            first = srv.logins.make_session("alex")
            self.assertEqual("alex", srv.logins.end_session(f"{srv.logins.cookie}={first}"))
            again = srv.logins.make_session("alex")
            self.assertEqual(int(first.split(".")[1]) + 1, int(again.split(".")[1]))
            self.assertEqual("alex", srv.logins.check_session(f"{srv.logins.cookie}={again}"))
            # Signed out by the hub instead, the next one is new again.
            self.write_list({**self.read_list(), self.hash_of(again): int(again.split(".")[1])})
            third = srv.logins.make_session("alex")
            self.assertNotIn(third, (first, again))
            self.assertEqual("alex", srv.logins.check_session(f"{srv.logins.cookie}={third}"))

    def test_servers_signing_out_at_once_keep_every_sign_out(self):
        # The servers share one file: written without a lock, of two signing out together, one
        # would undo the other.
        go = os.path.join(self.tmp.name, "go")
        script = ("import importlib.util, os, sys, time\n"
                  "spec = importlib.util.spec_from_file_location('other', sys.argv[1])\n"
                  "m = importlib.util.module_from_spec(spec)\n"
                  "spec.loader.exec_module(m)\n"
                  "listed = m.SharedLogin(sys.argv[2], 'other').signed_out\n"
                  "while not os.path.exists(sys.argv[4]): time.sleep(0.001)\n"
                  "for i in range(30): listed.add({f'{sys.argv[3]}-{i}': 4000000000})\n")
        others = [subprocess.Popen([sys.executable, "-c", script, os.path.join(HERE, "xrnloop-sync.py"),
                                    srv.args.users, f"server{n}", go]) for n in range(3)]
        time.sleep(0.3)
        open(go, "w").close()

        def here(n):
            for i in range(30):
                srv.logins.signed_out.add({f"here{n}-{i}": 4_000_000_000})

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(here, range(2)))
        for other in others:
            self.assertEqual(0, other.wait(timeout=60))
        os.remove(go)
        listed = self.read_list()
        for who in ("server0", "server1", "server2", "here0", "here1"):
            self.assertEqual(30, sum(f"{who}-{i}" in listed for i in range(30)), who)
        self.write_list({k: v for k, v in listed.items() if v != 4_000_000_000})

    def test_a_sign_out_drops_the_ones_that_have_run_out(self):
        self.write_list({"a" * 64: int(time.time()) - 5, "b" * 64: int(time.time()) + 600})
        mine = self.a_cookie(int(time.time()) + 8400)
        srv.logins.end_session(f"{srv.logins.cookie}={mine}")
        listed = self.read_list()
        self.assertNotIn("a" * 64, listed)
        self.assertIn("b" * 64, listed)
        self.assertIn(self.hash_of(mine), listed)

    def test_a_page_on_another_site_cant_write_with_the_browsers_password(self):
        # A browser sends the password it was once given with a form another site posts here,
        # and a text/plain form body can be JSON.
        forged = json.dumps({"habits": [{"uuid": "forged", "mtime": 1, "data": {"name": "Junk"}}]}).encode()
        def post(path, body, headers):
            headers = {"Authorization": self.basic(), "Content-Type": "text/plain", **headers}
            return self.raw("POST", path, body, headers)[0]
        for elsewhere in ({"Sec-Fetch-Site": "cross-site", "Origin": "https://evil.example"},
                          {"Sec-Fetch-Site": "same-site", "Origin": "https://other.homeserver.example"},
                          {"Origin": "https://evil.example"}):  # a browser from before Sec-Fetch-Site
            self.assertEqual(403, post("/api/changes", forged, elsewhere), elsewhere)
            self.assertEqual(403, post("/api/session", b"", elsewhere), elsewhere)
        self.assertNotIn("forged", self.request("/api/changes?since=0")[1])
        # Reads, this host's own pages (behind the proxy too), the extensions and the apps still do.
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers={
            "Authorization": self.basic(), "Sec-Fetch-Site": "cross-site"})[0])
        empty = json.dumps({"entries": []}).encode()
        for ours in ({"Sec-Fetch-Site": "same-origin", "Origin": "https://homeserver.example"},
                     {"Origin": f"http://127.0.0.1:{self.httpd.server_address[1]}"},
                     {"Origin": "https://HomeServer.example", "X-Forwarded-Host": "homeserver.example:443"},
                     {"Sec-Fetch-Site": "cross-site", "Origin": "chrome-extension://abcdefghijklmnop"},
                     {"Sec-Fetch-Site": "cross-site", "Origin": "moz-extension://8c2f5e7a-0000-4000-8000-000000000000"},
                     {"Sec-Fetch-Site": "none"},
                     {}):
            self.assertEqual(200, post("/api/changes", empty, ours), ours)

    def test_pages_cannot_be_framed_or_sniffed(self):
        _, res = self.raw("GET", "/")
        self.assertEqual("DENY", res.getheader("X-Frame-Options"))
        self.assertEqual("nosniff", res.getheader("X-Content-Type-Options"))
        self.assertEqual("no-referrer", res.getheader("Referrer-Policy"))

    def test_the_content_policy_allows_index_html_inline_scripts_by_hash(self):
        with tempfile.TemporaryDirectory() as web:
            with open(os.path.join(web, "index.html"), "w") as f:
                f.write("<head><script>go()</script><script type=module src=app.js></script></head>")
            policy = srv.content_policy(web)
        digest = base64.b64encode(hashlib.sha256(b"go()").digest()).decode()
        self.assertIn(f"script-src 'self' 'sha256-{digest}';", policy)
        self.assertIn("frame-ancestors 'none'", policy)

    def test_gzip_bodies_are_unpacked_only_so_far(self):
        headers = {"Authorization": self.basic(), "Content-Type": "application/json", "Content-Encoding": "gzip"}
        old, srv.MAX_BODY = srv.MAX_BODY, 64 * 1024
        try:
            bomb = gzip.compress(b'{"habits": [], "pad": "' + b"0" * (srv.MAX_BODY * 4) + b'"}')
            self.assertEqual(400, self.raw("POST", "/api/changes", bomb, headers)[0])
            self.assertEqual(400, self.raw("POST", "/api/changes", b"not gzip", headers)[0])
            fine = gzip.compress(json.dumps({"habits": [], "entries": []}).encode())
            self.assertEqual(200, self.raw("POST", "/api/changes", fine, headers)[0])
        finally:
            srv.MAX_BODY = old


    # ---- the phone app's releases (/update/) ----------------------------------------------------

    def put_release(self):
        folder = os.path.join(srv.args.data, "update")
        os.makedirs(folder, exist_ok=True)
        apk = os.urandom(100_000)
        doc = {"versionCode": 20405, "versionName": "2.4.5", "apk": "xrnloop-20405.apk", "size": len(apk),
               "sha256": hashlib.sha256(apk).hexdigest()}
        with open(os.path.join(folder, "xrnloop-20405.apk"), "wb") as f:
            f.write(apk)
        with open(os.path.join(folder, "app.json"), "w") as f:
            json.dump(doc, f)
        return doc, apk

    def release_get(self, path, headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        conn.request("GET", path, headers=headers)
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, body, res

    def test_releases_are_served_with_the_login(self):
        doc, apk = self.put_release()
        status, body, res = self.release_get("/xrnloop/update/app.json", {"Authorization": self.basic()})
        self.assertEqual((200, doc), (status, json.loads(body)))
        self.assertEqual("no-store", res.getheader("Cache-Control"))
        status, body, res = self.release_get("/update/xrnloop-20405.apk", {"Authorization": self.basic()})
        self.assertEqual((200, apk), (status, body))
        self.assertEqual("application/vnd.android.package-archive", res.getheader("Content-Type"))
        self.assertEqual("nosniff", res.getheader("X-Content-Type-Options"))
        status, res = self.raw("HEAD", "/update/xrnloop-20405.apk", headers={"Authorization": self.basic()})
        self.assertEqual((200, str(len(apk))), (status, res.getheader("Content-Length")))

    def test_releases_take_a_device_login(self):
        doc, _ = self.put_release()
        token, entry = self.a_token()
        other, elsewhere = self.a_token(services=("xrnimg",))
        self.write_tokens([entry, elsewhere])
        status, body, _ = self.release_get("/update/app.json", {"Authorization": f"Bearer {token}", "X-Forwarded-For": "203.0.113.140"})
        self.assertEqual((200, doc), (status, json.loads(body)))
        self.assertEqual(403, self.release_get("/update/app.json", {"Authorization": f"Bearer {other}", "X-Forwarded-For": "203.0.113.140"})[0])

    def test_without_the_login_no_release_is_told_apart(self):
        self.put_release()
        for name in ("app.json", "xrnloop-20405.apk", "xrnloop-1.apk"):
            status, body, res = self.release_get(f"/update/{name}", {"X-Forwarded-For": "203.0.113.141"})
            self.assertEqual((401, b"login required"), (status, body), name)
        self.assertEqual(401, self.release_get("/update/app.json", {"Authorization": self.basic("nope"), "X-Forwarded-For": "203.0.113.142"})[0])

    def test_only_a_release_file_by_its_plain_name(self):
        self.put_release()
        login = {"Authorization": self.basic()}
        for path in ("/update/xrnloop-1.apk", "/update/../users", "/update/%2e%2e%2fusers.json", "/update/.app.json",
                     "/update/app.txt", "/update/sub/app.json", "/update/"):
            self.assertEqual(404, self.release_get(path, login)[0], path)

    # ---- a lockout, and the logins that need no guess ------------------------------------------
    # What the block does in full is tested beside its master, shared/test_xrn_login.py in the
    # home-server repo.

    def lock_out(self, addr):
        for i in range(srv.FAIL_LIMIT):
            self.assertEqual(401, self.guess_as("alex", f"wrong {i}", addr))
        self.assertEqual(429, self.guess_as("alex", "wrong again", addr))

    def test_a_lockout_never_refuses_a_right_device_token(self):
        # One app at home with an old password locked out the phone and the laptop beside it: they
        # share an address, and a token waited for a place in the count before it was looked at.
        token, entry = self.a_token()
        other, elsewhere = self.a_token(services=("xrnrule",))
        self.write_tokens([entry, elsewhere])
        addr = "203.0.113.150"
        self.lock_out(addr)
        for _ in range(3):
            self.assertEqual(200, self.bearer(token, addr))
        self.assertEqual(403, self.bearer(other, addr), "a right one for another server is told so")
        self.assertEqual(429, self.bearer(self.a_token()[0], addr), "a wrong one is a guess")
        self.assertEqual(429, self.guess_as("alex", "nope", addr), "and the guesser got nothing back")

    def test_a_lockout_never_refuses_the_password_a_device_there_signed_in_with(self):
        addr = "203.0.113.151"
        self.assertEqual(200, self.guess_as("alex", "secret", addr))  # the phone, syncing
        self.lock_out(addr)
        for _ in range(srv.FAIL_LIMIT + 2):  # and the app beside it, with its one old password
            self.assertEqual(429, self.guess_as("alex", "wrong again", addr))
            self.assertEqual(200, self.guess_as("alex", "secret", addr))

    def test_an_app_that_goes_on_sending_an_old_password_counts_once(self):
        # Every sync of it was another wrong login: ten minutes of them locked out the address, for
        # as long as the app ran, and each cost the server a bcrypt check.
        import bcrypt

        addr, token = "203.0.113.156", self.a_token()[0]
        with unittest.mock.patch.object(bcrypt, "checkpw", wraps=bcrypt.checkpw) as checkpw:
            for _ in range(3 * srv.FAIL_LIMIT):
                self.assertEqual(401, self.guess_as("alex", "last year's", addr))
                self.assertEqual(401, self.bearer(token, addr))  # nor does one with a revoked token
        self.assertEqual(1, checkpw.call_count)
        for i in range(srv.FAIL_LIMIT - 2):  # ten different ones are still ten
            self.assertEqual(401, self.guess_as("alex", f"wrong {i}", addr))
        self.assertEqual([429, 429], [self.guess_as("alex", p, addr) for p in ("one more", "last year's")])

    def test_a_lockout_never_refuses_the_web_apps_cookie(self):
        addr = "203.0.113.152"
        web = {**self.as_web(self.a_cookie(int(time.time()) + 8500)), "X-Forwarded-For": addr}
        self.lock_out(addr)
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0", headers=web)[0])

    def test_a_right_password_new_to_an_address_isnt_told_apart_in_its_lockout(self):
        # Known here from the phone's address, it is a guess from this one: an answer of its own
        # would let a guesser go on at the speed of a hash.
        import bcrypt

        self.assertEqual(200, self.guess_as("alex", "secret", "203.0.113.153"))
        addr = "203.0.113.154"
        self.lock_out(addr)
        def answer(password):
            status, _, res = self.release_get("/api/changes?since=0", {"Authorization": self.basic(password), "X-Forwarded-For": addr})
            return status, sorted((k, v) for k, v in res.getheaders() if k not in ("Date", "Retry-After"))
        with unittest.mock.patch.object(bcrypt, "checkpw", wraps=bcrypt.checkpw) as checkpw:
            self.assertEqual(answer("nope"), answer("secret"))
            self.assertEqual(429, answer("secret")[0])
        checkpw.assert_not_called()

    def test_guesses_sent_at_once_beside_a_signed_in_phone_get_no_answer_past_the_count(self):
        import bcrypt

        addr = "203.0.113.155"
        self.assertEqual(200, self.guess_as("alex", "secret", addr))
        real, checked = bcrypt.checkpw, []
        def slow(password, hashed):
            checked.append(password)
            time.sleep(0.1)
            return real(password, hashed)
        n = 30
        start = threading.Barrier(n)
        def guess(i):
            start.wait(10)
            return self.guess_as("alex", f"guess {i}", addr)
        with unittest.mock.patch.object(bcrypt, "checkpw", slow), concurrent.futures.ThreadPoolExecutor(n) as pool:
            statuses = list(pool.map(guess, range(n)))
        self.assertEqual((srv.FAIL_LIMIT, n - srv.FAIL_LIMIT), (statuses.count(401), statuses.count(429)))
        self.assertEqual(srv.FAIL_LIMIT, len(checked))
        # Thirty different passwords are someone guessing: the right one is theirs to find now, so
        # it waits too. What can't be guessed doesn't.
        self.assertEqual(429, self.guess_as("alex", "secret", addr))
        token, entry = self.a_token()
        self.write_tokens([entry])
        self.assertEqual(200, self.bearer(token, addr))

    # ---- device logins (DeviceTokens) ---------------------------------------------------------

    def tokens_path(self):
        return os.path.join(os.path.dirname(srv.args.users), "device-tokens.json")

    def write_tokens(self, entries):
        """device-tokens.json as the server's owner writes it: a new file in the old one's place."""
        with open(self.tokens_path() + ".test", "w", encoding="utf-8") as f:
            f.write(entries if isinstance(entries, str) else json.dumps({"tokens": entries}))
        os.replace(self.tokens_path() + ".test", self.tokens_path())

    @staticmethod
    def a_token(services=("xrnloop",), user="alex"):
        """(a device token, its entry in the file)."""
        token_id = os.urandom(4).hex()
        secret = base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip("=")
        entry = {"id": token_id, "user": user, "device": f"device {token_id}", "services": list(services),
                 "sha256": hashlib.sha256(secret.encode()).hexdigest(), "created": 1764115200}
        return f"xrndev_{token_id}_{secret}", entry

    def bearer(self, token, addr, method="GET", path="/api/changes?since=0", body=b"", **headers):
        """The status of a request a device sends with [token], from [addr]."""
        return self.raw(method, path, body, {"Authorization": f"Bearer {token}", "X-Forwarded-For": addr, **headers})[0]

    def test_a_device_token_signs_in_as_its_user(self):
        token, entry = self.a_token()
        self.write_tokens([entry])
        body = json.dumps({"habits": [], "entries": []}).encode()
        self.assertEqual(200, self.bearer(token, "203.0.113.120", "POST", "/xrnloop/api/changes", body,
                                          **{"Content-Type": "application/json"}))
        req = urllib.request.Request(self.base + "/xrnloop/api/changes?since=0", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            by_token = json.loads(r.read())
        self.assertEqual(json.loads(self.request("/api/changes?since=0")[1]), by_token, "alex's, as the password reads them")

    def test_a_token_for_other_services_is_refused_and_guessed_nothing(self):
        token, entry = self.a_token(services=("xrnrule", "xrnwal"))
        self.write_tokens([entry])
        addr = "203.0.113.121"
        for _ in range(srv.FAIL_LIMIT + 2):
            self.assertEqual(403, self.bearer(token, addr))
        self.assertEqual(200, self.raw("GET", "/api/changes?since=0",
                                       headers={"Authorization": self.basic(), "X-Forwarded-For": addr})[0])

    def test_a_wrong_token_is_a_wrong_login(self):
        token, entry = self.a_token()
        self.write_tokens([entry])
        addr = "203.0.113.122"
        wrong = [f"{token[:16]}{self.a_token()[0][16:]}",  # its id, another secret
                 self.a_token()[0],  # an id that isn't there
                 "xrnhub_" + token[7:],  # another kind of token
                 "not-a-token"]
        for bad in wrong + [self.a_token()[0] for _ in range(srv.FAIL_LIMIT - len(wrong))]:
            self.assertEqual(401, self.bearer(bad, addr))
        self.assertEqual(429, self.bearer(wrong[0], addr), "locked out")
        self.assertEqual(200, self.bearer(token, addr), "but the right token is no guess")

    def test_a_revoked_token_is_refused_from_its_next_request(self):
        token, entry = self.a_token()
        other, kept = self.a_token()
        self.write_tokens([entry, kept])
        self.assertEqual(200, self.bearer(token, "203.0.113.124"))
        self.write_tokens([kept])  # revoked, and nothing restarted
        self.assertEqual(401, self.bearer(token, "203.0.113.124"))
        self.assertEqual(200, self.bearer(other, "203.0.113.124"))

    def test_a_tokens_user_must_be_in_the_users_file(self):
        import bcrypt

        token, entry = self.a_token(user="sam")
        self.write_tokens([entry])
        self.assertEqual(401, self.bearer(token, "203.0.113.125"), "no sam in the users file")
        with open(srv.args.users, encoding="utf-8") as f:
            before = f.read()
        try:
            with open(srv.args.users, "a", encoding="utf-8") as f:
                f.write("sam:" + bcrypt.hashpw(b"other", bcrypt.gensalt(4)).decode() + "\n")
            self.assertEqual(200, self.bearer(token, "203.0.113.125"))
        finally:
            with open(srv.args.users + ".test", "w", encoding="utf-8") as f:
                f.write(before)
            os.replace(srv.args.users + ".test", srv.args.users)
        self.assertEqual(401, self.bearer(token, "203.0.113.125"), "taken out of it, sam's tokens end")

    def test_a_tokens_file_that_cant_be_read_lets_no_token_in_and_the_password_still_works(self):
        token, entry = self.a_token()
        addr = "203.0.113.126"
        broken = ("{not json", '{"tokens": {}}', "[1]")
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as log:
            for doc in broken:
                self.write_tokens(doc)
                # 503, not 401: it may be right, and a 401 has the phone take it for a wrong one.
                self.assertEqual(503, self.bearer(token, addr))
                self.assertEqual(503, self.bearer(token, addr))
                self.assertEqual(200, self.raw("GET", "/api/changes?since=0",
                                               headers={"Authorization": self.basic(), "X-Forwarded-For": addr})[0])
        self.assertEqual(len(broken), log.getvalue().count("can't be read, so no device token signs in"),
                         "a line for each, not for each request")
        self.write_tokens([entry])
        self.assertEqual(200, self.bearer(token, "203.0.113.127"))
        os.remove(self.tokens_path())
        self.assertEqual(401, self.bearer(token, "203.0.113.127"), "no file, no tokens")

    def test_an_entry_not_as_it_should_be_signs_no_one_in(self):
        token, entry = self.a_token()
        for bad in (dict(entry, sha256="é" * 64), dict(entry, sha256=entry["sha256"].upper()),
                    dict(entry, user="../alex"), dict(entry, user=["alex"]), dict(entry, services="xrnloop"),
                    {k: v for k, v in entry.items() if k != "services"}):
            self.write_tokens([bad, "not an entry"])
            self.assertEqual(401, self.bearer(token, "203.0.113.128"), bad)

    def test_a_token_cant_become_a_sign_in_cookie(self):
        token, entry = self.a_token()
        self.write_tokens([entry])
        status, res = self.raw("POST", "/api/session", headers={"Authorization": f"Bearer {token}", "X-Xrn-Client": "web"})
        self.assertEqual(401, status)
        self.assertIsNone(res.getheader("Set-Cookie"))

    def test_when_a_device_was_last_here_is_written_down_now_and_then(self):
        token, entry = self.a_token()
        gone, revoked = self.a_token()
        self.write_tokens([entry, revoked])
        seen = os.path.join(os.path.dirname(srv.args.users), "device-seen", "xrnloop.json")

        def written():
            st = os.stat(seen)
            with open(seen, encoding="utf-8") as f:
                return (st.st_ino, st.st_mtime_ns), json.load(f), st.st_mode & 0o777

        start = int(time.time())
        self.assertEqual(200, self.bearer(gone, "203.0.113.129"))
        self.assertEqual(200, self.bearer(token, "203.0.113.129"))
        stamp, doc, mode = written()
        self.assertGreaterEqual(doc[entry["id"]], start)
        self.assertIn(revoked["id"], doc)
        self.assertEqual(0o600, mode)
        for _ in range(3):
            self.assertEqual(200, self.bearer(token, "203.0.113.129"))
        self.assertEqual(stamp, written()[0], "not written again within DEVICE_SEEN_S")
        self.write_tokens([entry])
        with unittest.mock.patch.object(srv, "DEVICE_SEEN_S", 0):
            self.assertEqual(200, self.bearer(token, "203.0.113.129"))
        stamp2, doc, _ = written()
        self.assertNotEqual(stamp, stamp2)
        self.assertEqual([entry["id"]], list(doc), "a revoked token's time goes with it")
        with open(seen, encoding="utf-8") as f:
            self.assertNotIn(token[16:], f.read())

    def test_a_token_never_reaches_the_log(self):
        token, entry = self.a_token()
        self.write_tokens([entry])
        wrong = self.a_token()[0]
        with unittest.mock.patch("sys.stderr", new_callable=io.StringIO) as log:
            self.assertEqual(200, self.bearer(token, "203.0.113.130"))
            self.assertEqual(401, self.bearer(wrong, "203.0.113.130"))
            self.assertEqual(404, self.bearer(token, "203.0.113.130", path="/api/elsewhere"))
        self.assertIn('"GET /api/changes?since=0 HTTP/1.1" 200', log.getvalue())
        for secret in (token[16:], wrong[16:]):
            self.assertNotIn(secret, log.getvalue())


class LoginBlockTest(unittest.TestCase):
    """The shared login block: whole, and at home beside servers that don't carry it yet."""

    PROGRAM = os.path.join(HERE, "xrnloop-sync.py")
    BEFORE = "18f2994d"  # this server as it was before the block; its login is what the others still have
    COOKIE = "YWxleA.1802592000.d4373c8cb5c166e973344d28e050bc28b2df86f731f3d83970544624ab6ff3d7"  # BEFORE's

    def setUp(self):
        import bcrypt

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.users = os.path.join(self.dir, "users")
        with open(self.users, "w") as f:
            f.write("alex:" + bcrypt.hashpw(b"secret", bcrypt.gensalt(4)).decode() + "\n")

    def test_the_block_is_the_masters_unedited(self):
        with open(self.PROGRAM, encoding="utf-8") as f:
            blocks = re.findall(r"^# >>> xrn shared login, sha256 (\w+) >>>\n(.*?)^# <<< xrn shared login <<<$", f.read(), re.M | re.S)
        self.assertEqual(1, len(blocks))
        self.assertEqual(blocks[0][0], hashlib.sha256(blocks[0][1].encode()).hexdigest(),
                         "The login block of xrnloop-sync.py was edited here. Every xrn server carries it: change "
                         "shared/xrn_login.py in the home-server repo instead, and run its shared/login-sync.")

    def program_before(self):
        got = subprocess.run(["git", "-C", HERE, "show", f"{self.BEFORE}:server/xrnloop-sync.py"], capture_output=True)
        if got.returncode:
            self.skipTest(f"needs commit {self.BEFORE}, which a shallow clone leaves out")
        path = os.path.join(self.dir, "before.py")
        with open(path, "wb") as f:
            f.write(got.stdout)
        return path

    def serve(self, program=PROGRAM):
        """A server just started: a module of its own, so it knows only what the files say."""
        spec = importlib.util.spec_from_file_location("a_server", program)
        m = importlib.util.module_from_spec(spec)
        with unittest.mock.patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(m)
        m.args = type("Args", (), {"data": os.path.join(self.dir, "data"), "users": self.users, "web": self.dir})()
        m.FAIL_DELAY_S = 0
        if hasattr(m, "SharedLogin"):
            m.logins = m.SharedLogin(self.users, m.SERVICE)
        else:
            m.session_key = m.load_session_key()
        httpd = m.Server(("127.0.0.1", 0), m.Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()

        def stop():
            httpd.shutdown()
            httpd.server_close()
            for store in m.stores.values():
                store.db.close()
        self.addCleanup(stop)
        return httpd.server_address[1]

    def ask(self, port, method="GET", path="/api/changes?since=0", **headers):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        res = conn.getresponse()
        res.read()
        conn.close()
        return res

    def status(self, port, **headers):
        return self.ask(port, **headers).status

    def basic(self, password="secret"):
        return {"Authorization": "Basic " + base64.b64encode(f"alex:{password}".encode()).decode()}

    def sign_in(self, port):
        res = self.ask(port, "POST", "/api/session", X_Xrn_Client="web", **self.basic())
        self.assertEqual(200, res.status)
        return {"Cookie": res.getheader("Set-Cookie").split(";")[0], "X_Xrn_Client": "web"}

    def a_token(self):
        token, entry = HttpTest.a_token()
        with open(os.path.join(self.dir, "device-tokens.json"), "w") as f:
            json.dump({"tokens": [entry]}, f)
        return {"Authorization": f"Bearer {token}"}

    def test_a_sign_in_and_a_sign_out_count_on_a_server_without_the_block_and_the_other_way_round(self):
        # The servers share a host and the cookie, and get the block one after another.
        before, now = self.serve(self.program_before()), self.serve()
        token = self.a_token()
        for made, other in ((before, now), (now, before)):
            cookie = self.sign_in(made)
            self.assertEqual([200, 200], [self.status(made, **cookie), self.status(other, **cookie)])
            self.ask(other, "DELETE", "/api/session", **cookie)
            self.assertEqual([401, 401], [self.status(made, **cookie), self.status(other, **cookie)])
            self.assertEqual(200, self.status(made, **self.sign_in(other)), "and the next sign-in is a new one")
            self.assertEqual(200, self.status(made, **token))

    def test_the_cookie_is_made_and_read_as_before(self):
        # As the test above, where the commit before the block isn't at hand (a shallow clone).
        with open(self.users, "w") as f:
            f.write("alex:$2b$04$abcdefghijklmnopqrstuuABCDEFGHIJKLMNOPQRSTUVWXYZ01234\n")
        with open(os.path.join(self.dir, "session.key"), "w") as f:
            f.write("k" * 32)
        logins = srv.SharedLogin(self.users, srv.SERVICE)
        with unittest.mock.patch.object(srv.time, "time", lambda: 1_800_000_000.5):
            self.assertEqual(self.COOKIE, logins.make_session("alex"))
            self.assertEqual("alex", logins.check_session(f"xrn_session={self.COOKIE}"))
        with open(os.path.join(self.dir, "session.key")) as f:
            self.assertEqual("k" * 32, f.read())

    def test_a_restart_in_a_lockout_signs_no_one_out_and_no_one_back_in(self):
        port = self.serve()
        gone, token = self.sign_in(port), self.a_token()
        self.ask(port, "DELETE", "/api/session", **gone)
        cookie = self.sign_in(port)
        for i in range(srv.FAIL_LIMIT):
            self.assertEqual(401, self.status(port, **self.basic(f"wrong {i}")))
        for port in (port, self.serve()):
            self.assertEqual([200, 200, 401], [self.status(port, **way) for way in (cookie, token, gone)])
        self.assertEqual(200, self.status(port, **self.basic()))

    def test_a_damaged_sign_out_list_signs_no_one_out(self):
        port = self.serve()
        gone = self.sign_in(port)
        self.ask(port, "DELETE", "/api/session", **gone)
        cookie = self.sign_in(port)
        with open(os.path.join(self.dir, "signed-out.json"), "w") as f:
            f.write('{"half')
        self.assertEqual([200, 401], [self.status(port, **way) for way in (cookie, gone)])
        self.assertEqual(200, self.status(self.serve(), **cookie), "nor at a start")
        self.ask(port, "DELETE", "/api/session", **cookie)
        self.assertEqual([401, 401], [self.status(self.serve(), **way) for way in (cookie, gone)], "the next sign-out mends it")


if __name__ == "__main__":
    unittest.main()

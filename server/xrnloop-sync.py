#!/usr/bin/env python3
# Copyright (C) 2026 the xrnrule authors
#
# This file is part of Loop Habit Tracker (the xrnloop fork).
#
# Loop Habit Tracker is free software: you can redistribute it and/or modify it under the terms
# of the GNU General Public License as published by the Free Software Foundation, either version
# 3 of the License, or (at your option) any later version. It is distributed WITHOUT ANY
# WARRANTY; see the GNU General Public License for more details: <http://www.gnu.org/licenses/>.
"""xrnloop sync server: habits and their daily entries, behind HTTP Basic auth.

The phone's xrnloop and the web app (served from `web/`) both read and write here, and xrnrule
on the phone and the laptop reads the same feed. Made to run on a small home server
next to Radicale, published under a path (e.g. /xrnloop) by a reverse proxy such as Tailscale
Funnel. Standard library only, plus `bcrypt` to read an htpasswd file (Radicale's works as-is).

Records are habits (by uuid) and entries (by habit uuid + day). Each carries the writer's
`mtime` (wall-clock ms) and the last write wins per record. Every accepted write takes the next
`seq`, so a client asks for "everything after the seq I last saw". Every record it gets back
carries its `seq`; a write that names the version it was made from (`baseSeq`) is taken only if
that is still the stored version, whatever the clocks say, and is otherwise rejected with the
newer one. xrnrule writes this way, so an amount it adds on top of an old value gets added again
to the new one instead of replacing it. A habit write keeps the stored value of every field it
leaves out, so an older client (xrnloop) can't wipe fields it doesn't know (`icon`, `timer`).

    POST /api/changes          {"habits": [...], "entries": [...], "ifAbsent": false,
                                "dayStartHour": 0, "epoch": E, "since": N}
                               -> {"seq", "rejected": {"habits": [...], "entries": [...]},
                                   "accepted": {"habits": [{"uuid", "seq"}],
                                                "entries": [{"habit", "date", "seq"}]}}
                               A rejected record lost to a newer one, which is returned.
                               An accepted one is stored at that seq.
                               With ifAbsent, records only fill gaps (a first sync).
                               dayStartHour (optional): the phone's "Extend the day past
                               midnight" setting, the hour its new day starts (0 or 3).
                               epoch and since (optional): the history the writer read and how
                               far. One this server no longer has gets 409 {"epoch"} and nothing
                               is written, so a write can't hide a restore (see Store.epoch).
    GET  /api/changes?since=N[&epoch=E] -> {"seq", "more", "habits": [...], "entries": [...], "dayStartHour", "epoch"}
                               &wait=S long-polls up to S seconds for something newer; one
                               whose caller hangs up first ends there, unanswered.
    GET  /api/history[?limit=N&before=S&habit=UUID&date=YYYY-MM-DD]
                               -> {"changes": [{"seq", "at", "habit", "date",
                                                "before": null | {"value", "notes", "auto"?},
                                                "after": {"value", "notes", "auto"?}}], "more"}
                               what days said before, for 60 days, newest first; `before` is the
                               seq of the last one read. `at` is this server's clock (ms). A null
                               `before` is a day that had no entry. See "Changes" below.
    POST /api/session          with Basic auth: sets the web app's login cookie (below); a
                               device token can't
    DELETE /api/session        signs the browser out, and ends its cookie on every server (below)
    GET  /update/<name>        the phone app's releases, with the login: app.json (the newest
                               build, its APK's name, size and SHA-256) and the APK beside it,
                               from <data>/update (scripts/release.py puts them there)
    GET  /health               200 "ok", no login (for monitoring)
    GET  /, /app.js, ...       the web app (static files, no login; the data needs one)

The phone sends Basic auth with every request, or a device token, `Authorization: Bearer
xrndev_...`: a login of its own for one device and the services it names, which the server's
owner makes and revokes in device-tokens.json beside the users file (see DeviceTokens). A token
for other services only is answered 403. The web app signs in once and then carries an
HttpOnly cookie, `xrn_session`, so the password never sits where a page's script could read it:
the host is shared with other apps, and a script bug in any of them could read the pages'
storage. The cookie counts only with an `X-Xrn-Client` header, which another site's page can't
send. It's signed with `session.key`, made next to the users file on first start, which
xrnrule-sync shares (its status page is on the same host), so either sign-in works for both. A
new password ends every session; so does deleting session.key. Signing out ends that one cookie:
its SHA-256 goes on `signed-out.json` beside session.key until it would have run out, a list that
xrnhub, xrnrule-sync and xrnins (which take the same cookie) also write to and refuse.

    habit:  {"uuid", "mtime", "deleted", "seq", "data": {"name", "question", "description",
             "color", "freqNum", "freqDen", "type", "targetType", "targetValue", "step", "unit",
             "archived", "position", "reminder": null | {"hour", "minute", "days"},
             "icon", "timer"}}
    entry:  {"habit", "date": "YYYY-MM-DD", "value", "notes", "mtime", "seq", "auto"?}

`icon` and `timer` are xrnrule's: an icon name, and whether a numerical habit counts minutes
with its focus timer. `step` (2026-11-15) is what xrnloop's number flick adds with + and takes
off with −, in the habit's unit; more than 0, and 1 when a write never gave one. A habit stored
before it comes back without it until it is next written, and clients read that as 1; a write
that leaves it out (xrnrule, an older xrnloop) keeps the stored one, as for any field. Writes
may add "baseSeq" to any record (see above). An entry's `auto` (2026-12-04) names the rule that
wrote what it says now (below: "weight", "steps", ...) and is left out otherwise; a client never
sets it, and its write that changes the entry's value or notes clears it.

Changes. Every accepted write that changes what a day says (value or notes) leaves a row in
`entry_changes`, in the same transaction, for HISTORY_DAYS: what it said before and after, and
when. Putting a day back is no operation of its own: a client writes the old value and notes (a
day that had none: UNKNOWN) as any change, with `baseSeq`, so every device gets it from the feed, a
newer change wins, and it can be put back in turn. A day's first entry is left out where it is a
history arriving, not a change being made: with ifAbsent, with a stamp older than HISTORY_DAYS (a
phone sends an import with 1, and everything again after a restore with the stamps it had), or
among more than HISTORY_BULK first entries in one request. An entry that replaces another always
leaves its row. A rule raising its own amount through the day moves its one row along.

Entry values are Loop's: UNKNOWN=-1, NO=0, YES_AUTO=1, YES_MANUAL=2, SKIP=3; numerical habits
store the amount x1000.

Habits that tick themselves (optional). With a file at --auto (default
~/.config/xrnloop/auto.json), the server asks a personal hub (xrnhub's read-only /api/v1) every
two minutes, or once its last answer can have changed (auto_wait), whether a habit's day already
shows what the habit stands for, and ticks it:

    {"user": "alex", "hub": "http://127.0.0.1:5238", "token": "xrnhub_...",
     "rules": [{"habit": "Weigh in", "from": "weight", "missed": "no"},
               {"habit": "Plan the day", "from": "calendar", "hours": 8},
               {"habit": "Log spending", "from": "money"},
               {"habit": "Pantry", "from": "inventory"},
               {"habit": "Walk", "from": "steps", "steps": 8000},
               {"habit": "Cards", "from": "cards"}]}

`habit` is a habit's name or uuid. For a yes/no habit, `from` is what ticks it: `weight` (a
weighing that day), `calendar` (at least `hours` of timed events that day, overlaps counted once,
and only the time that has passed unless the rule adds `"planned": true`), `money` (a
transaction entered that day, not one a repeating bill made), `inventory` (anything done to an
item that day), `steps` (at least `steps` steps that day, 10,000 unless the rule says; the watch's
or the phone's, whichever counted more, as the hub adds them up) or `cards` (the day's flashcards
done in xrnlrn: none left in the decks that count, also when none was due). A day is the habit
day, from dayStartHour to the next, but `steps` counts the calendar day the habit day is named
for, from midnight to midnight, as the hub shows it. A tick is an ordinary entry (YES_MANUAL),
written over "not entered" or "no", never over a tick or a skip, and it is never taken back. Once
a client has changed what a rule wrote for a day, that rule leaves the day alone, its closing too:
a wrong tick you undo stays undone. Only
today is written, while it is today: a day left unmet stays as it is, and a day that is over is
never touched, whatever arrives later. One exception, for a rule that says `"missed": "no"`: as
its day ends, a day with nothing entered is settled once, "no" if it was missed (a tick if it was
done in the day's last minutes), and never looked at again, so whatever you make of that day
afterwards stays.

For a number habit (type NUMERICAL), `from` of `steps` or `cards` fills today's amount (×1000, as
Loop stores it) from the same hub paths: the day's steps, or cards answered that day. Only today
is written. An entry that exists without `auto` (a hand entry, any value) is left alone forever;
an entry this rule wrote earlier is raised to the new amount but never lowered. See auto_round.
A `cards` rule with `"round": 10` counts each practice round of a course (a minute, a stage, a week's
race) as ten cards; a lesson's questions are answers already. A `steps` rule with
`"past": "2024-01-31"` also fills, once, the finished days from then on that have no entry, for a
habit made after the steps were: the one time a rule writes days that are over.

    python3 xrnloop-sync.py --data ~/xrnloop-sync/data --users ~/.config/xrn-sync/users \
        --web ~/xrnloop-sync/web
"""
import argparse
import base64
import gzip
import hashlib
import json
import math
import mimetypes
import os
import re
import secrets
import select
import socket
import sqlite3
import sys
import threading
import time
import urllib.request
import zlib
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

MAX_BODY = 32 * 1024 * 1024
# How many lists and objects deep a request body may go. The clients' own nest a handful; json.loads
# raises RecursionError past a few thousand (tens of thousands on Python 3.14), which no except
# here caught, and str() of a value that deep is as costly as it is long.
MAX_DEPTH = 64
MAX_WAIT_S = 55
GONE_CHECK_S = 5  # how often a long-poll looks whether its caller is still there: each look wakes the server
PAGE_ROWS = 5000
PREFIX = "/xrnloop"
SERVICE = "xrnloop"  # what device-tokens.json calls this server

YES_NO = 0
NUMERICAL = 1  # an amount habit; its entry's value is the amount ×1000
AT_LEAST = 0
AT_MOST = 1
UNKNOWN, NO, YES_AUTO, YES_MANUAL, SKIP = -1, 0, 1, 2, 3  # an entry's value, as Loop has them

# The phone app's releases (scripts/release.py puts them in <data>/update): a plain file name, no path.
UPDATE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}\.(?:json|apk)")
UPDATE_TYPES = {".json": "application/json; charset=utf-8", ".apk": "application/vnd.android.package-archive"}

HISTORY_DAYS = 60  # how long a day's changes are kept, to be put back
HISTORY_BULK = 100  # more first entries than this in one request are a history arriving, not changes
HISTORY_PAGE = 100  # changes in an answer, unless it asks for fewer or more,
HISTORY_PAGE_MAX = 500  # up to this
DAY_MS = 86400 * 1000

AUTO_EVERY_S = 120  # how often the habits that tick themselves are looked at
AUTO_SOON_S = 15  # and those of AUTO_SOON, until they are ticked, or their amount meets the day's target
AUTO_SOON = ("cards",)  # finished on purpose, with someone waiting for what the tick opens; cheap to ask
AUTO_TIMEOUT_S = 20
# How long a rule's answer is good for, so what can't have changed isn't asked for again (auto_wait). Each is
# a little under a whole number of rounds, so the round it is meant for isn't missed by a moment.
AUTO_SLOW_S = 5 * 60  # the hub reads the calendars again this often itself; the watch brings steps about once an hour
AUTO_CARD_S = 3  # nobody answers cards one after another faster than this,
AUTO_CARDS_LATE_S = 45  # and xrnlrn's phone app has sent them this long after at the latest
AUTO_CARDS_MOST_S = 50  # a block may ask for fewer cards than the habit's target: never longer than this

args = None
logins = None  # the SharedLogin of the users file in use
stores = {}
stores_lock = threading.Lock()

SECURITY_HEADERS = {  # on every answer; main() adds the web app's Content-Security-Policy
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


def content_policy(web):
    """The web app's CSP: its own files only, plus index.html's inline scripts by hash."""
    hashes = []
    try:
        with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
            for script in re.findall(r"<script>(.*?)</script>", f.read(), re.S):
                digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
                hashes.append(f" 'sha256-{digest}'")
    except OSError:
        pass
    return ("default-src 'self'; script-src 'self'" + "".join(hashes) + "; style-src 'self'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


# ---- login ---------------------------------------------------------------------------------

# >>> xrn shared login, sha256 d9a75f11cf2257b0d5dab2130898b3c85242ae61455e340052b343e774ced20c >>>
# This block is one for every xrn server. Its master is shared/xrn_login.py in the home-server repo:
# change it there, then run shared/login-sync, which writes it here and puts its SHA-256 on the line
# above. A block edited here fails this repo's tests.
#
# What no guess can reach (a login cookie, a device token) is looked at before the count of wrong
# logins and never touches it. A password is the one thing worth guessing, so only that is counted,
# and the same wrong one once: see SharedLogin.reserve_guess.
import base64
import fcntl
import hashlib
import hmac
import ipaddress
import json
import math
import os
import re
import sys
import threading
import time
from typing import NamedTuple

AUTH_CACHE_S = 600  # a password found right needs no bcrypt (~0.3s on a phone) this long after it was last sent
FAIL_DELAY_S = 2  # how long a wrong login waits for its answer, as Radicale does
MAX_HELD = 8  # wrong logins made to wait at once, each a thread; any more are answered at once
FAIL_LIMIT = 10  # wrong logins from one address within FAIL_WINDOW_S, then 429 until they age out
FAIL_WINDOW_S = 15 * 60
SESSION_S = 30 * 86400
USER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")  # it names a folder in most servers
DEVICE_TOKEN = re.compile(r"xrndev_([0-9a-f]{8})_([A-Za-z0-9_-]{43})")
DEVICE_HASH = re.compile(r"[0-9a-f]{64}")
DEVICE_SEEN_S = 600  # when a device was last here is written down at most this often
DEVICE_SPARE = "0" * 64  # what a token whose id isn't listed is held against, so it takes as long


def client_address(handler):
    """Who a wrong login is counted for. Behind the local proxy (Funnel) that's the last
    X-Forwarded-For hop, the one the proxy added: anything before it came from the caller, who could
    make up a new address for every guess. Only trusted from a loopback peer, for the same reason."""
    peer = handler.client_address[0]
    forwarded = (handler.headers.get_all("X-Forwarded-For") or [""])[-1].split(",")[-1].strip()
    return guesser(forwarded if forwarded and peer in ("127.0.0.1", "::1") else peer)


def guesser(addr):
    """An IPv4 address as it is, an IPv6 one as its /64: a line comes with at least that many, so
    counted one by one its owner had a new address for every guess."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return addr
    if ip.version == 4:
        return addr
    if ip.ipv4_mapped:
        return str(ip.ipv4_mapped)
    return f"{ipaddress.IPv6Address(int(ip) >> 64 << 64)}/64"


def basic_login(header):
    """(user, password) from `Authorization: Basic ...`, or (None, None)."""
    if not header or not header.startswith("Basic "):
        return None, None
    try:
        user, _, password = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except ValueError:  # also a bad base64 or UTF-8
        return None, None
    return user, password


def file_stamp(path):
    """Which version of a file this is, or None with no file: read again only when this changes."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    except OSError as e:
        return "unreadable", e.errno
    return st.st_ino, st.st_mtime_ns, st.st_size


def read_object(path):
    """The JSON object a file holds, {} with no file. OSError or ValueError when it can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except FileNotFoundError:
        return {}
    except RecursionError as e:
        raise ValueError("nested too deep") from e
    if not isinstance(doc, dict):
        raise ValueError("not a JSON object")
    return doc


def replace_object(path, doc):
    """Writes a JSON object whole to a new file, which then takes the old one's place."""
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, separators=(",", ":"))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError:
        os.unlink(tmp)
        raise


def load_session_key(path):
    """The key that signs login cookies: random, made by whichever server starts first beside the
    users file, so each server that reads that file takes the others' cookies."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        with os.fdopen(fd, "wb") as f:
            f.write(os.urandom(32))
    for _ in range(50):  # another server may be writing it this very moment
        with open(path, "rb") as f:
            key = f.read()
        if len(key) >= 32:
            return key
        time.sleep(0.1)
    raise SystemExit(f"{path} is too short to sign with")


class SignedOut:
    """The cookies signed out on any server that shares the users file: signed-out.json beside it,
    {SHA-256 of the cookie: when it would have run out}. Every server refuses what it lists."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.seen = None  # the file_stamp [listed] was read at
        self.said = None  # the fault last written to the log: a line for each, not for each request
        self.listed = {}

    def read(self):
        doc = read_object(self.path)
        return {k: v for k, v in doc.items() if isinstance(v, (int, float))}

    def complain(self, now, e):
        if self.said != (now, str(e)):
            self.said = (now, str(e))
            sys.stderr.write(f"{self.path} can't be read, so the sign-outs read before it hold: {e}\n")

    def hashes(self):
        """The list as the file has it now, so a sign-out on another server counts here from the
        next request. One that can't be read keeps the last list: the safe side here."""
        now = file_stamp(self.path)
        with self.lock:
            if now != self.seen:
                try:
                    self.listed = self.read()
                    self.seen = now
                except ValueError as e:
                    self.seen = now
                    self.complain(now, e)
                except OSError as e:  # the machine's trouble, not the file's: tried again next time
                    self.complain(now, e)
            return self.listed

    def add(self, entries):
        """Puts {sha256: when it runs out} on the list, dropping what has run out. Under a lock on
        signed-out.json.lock, and the file read again inside it, so two servers signing out at once
        both keep theirs."""
        lock = os.open(f"{self.path}.lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                listed = self.read()
            except (OSError, ValueError) as e:
                with self.lock:
                    self.complain(file_stamp(self.path), e)
                    listed = self.listed
            now = time.time()
            kept = {k: v for k, v in {**listed, **entries}.items() if v >= now}  # run out: refused anyway
            replace_object(self.path, kept)
            with self.lock:
                self.seen, self.listed = file_stamp(self.path), kept
        finally:
            os.close(lock)  # and with it the flock


class DeviceTokens:
    """Device logins: `Authorization: Bearer xrndev_<id>_<secret>`, one per device, each for the
    services it names. The server's owner makes and revokes them in device-tokens.json, beside the
    users file, which no server writes:

        {"tokens": [{"id": "<8 hex>", "user": "alex", "device": "laptop",
                     "services": ["xrnloop", "xrnrule"], "sha256": "<SHA-256 of the secret, hex>",
                     "created": <unix seconds>}]}

    Only the secret's SHA-256 is kept, so a copy of the file signs no one in; the secret is 32
    random bytes, which no guessing reaches, so no bcrypt is paid per request. The file is read
    again whenever it (or the users file) changes, so a revoked token is refused from its next
    request on. One that can't be read lets no token in; the password still works. A token signs
    in as its user only while the users file lists them, and only to the services it names. When
    each was last used here goes to device-seen/<service>.json beside it, at most every
    DEVICE_SEEN_S, never on every request."""

    def __init__(self, users_path, service, old_names=()):
        folder = os.path.dirname(os.path.abspath(users_path))
        self.path = os.path.join(folder, "device-tokens.json")
        self.seen_path = os.path.join(folder, "device-seen", f"{service}.json")
        self.users_path = users_path
        self.names = {service, *old_names}  # a token naming any of them signs in here
        self.lock = threading.Lock()
        self.stamps = None  # the two files' stamps [tokens] was read at
        self.fault = None  # why the file couldn't be read then
        self.tokens = {}  # id -> entry, of users the users file lists
        self.seen = None  # id -> unix seconds, as device-seen/<service>.json has them

    def read(self):
        listed = read_object(self.path).get("tokens")
        if not isinstance(listed, list):
            raise ValueError("not a list of tokens")
        with open(self.users_path, encoding="utf-8") as f:
            users = {name for name, _, hashed in (line.strip().partition(":") for line in f) if hashed}
        tokens = {}
        for t in listed:
            if not isinstance(t, dict):
                continue
            token_id, user, services, digest = t.get("id"), t.get("user"), t.get("services"), t.get("sha256")
            if (isinstance(token_id, str) and isinstance(digest, str) and DEVICE_HASH.fullmatch(digest)
                    and isinstance(user, str) and USER_NAME.fullmatch(user) and user in users
                    and isinstance(services, list)):
                device = t.get("device")
                tokens[token_id] = {"user": user, "sha256": digest,
                                    "services": {s for s in services if isinstance(s, str)},
                                    "device": device if isinstance(device, str) else ""}
        return tokens

    def current(self):
        """The tokens as the files say now, read again only when one of them has changed."""
        stamps = (file_stamp(self.path), file_stamp(self.users_path))
        with self.lock:
            if stamps == self.stamps:
                return self.tokens
            said = self.fault
        tokens, fault = {}, None
        if stamps[0] is not None:
            try:
                tokens = self.read()
            except (OSError, ValueError) as e:
                fault = f"{self.path} can't be read, so no device token signs in: {e}"
                if isinstance(e, OSError):  # the machine's trouble, not the file's: tried again next time
                    stamps = None
                if stamps or fault != said:  # a line for each, not for each request
                    sys.stderr.write(fault + "\n")
        with self.lock:
            self.stamps, self.tokens, self.fault = stamps, tokens, fault
        return tokens

    def check(self, header):
        """(user, device, False) for a device token that signs in here, [device] the name it was made
        for, "" for none; (None, None, True) for a right one that is for other services only;
        (None, None, False) for anything else: no device token, or a wrong or revoked one."""
        m = DEVICE_TOKEN.fullmatch(header[7:].strip()) if header.startswith("Bearer ") else None
        if not m:
            return None, None, False
        token_id, secret = m.groups()
        entry = self.current().get(token_id)
        right = hmac.compare_digest(hashlib.sha256(secret.encode()).hexdigest(),
                                    entry["sha256"] if entry else DEVICE_SPARE)
        if not (entry and right):
            return None, None, False
        if not self.names & entry["services"]:
            return None, None, True
        self.note(token_id)
        return entry["user"], entry["device"], False

    def note(self, token_id):
        """Writes down that [token_id] was here now, if it last was DEVICE_SEEN_S ago or more."""
        now = int(time.time())
        with self.lock:
            if self.seen is None:
                try:
                    self.seen = {k: v for k, v in read_object(self.seen_path).items() if isinstance(v, int)}
                except (OSError, ValueError):
                    self.seen = {}
            if now - self.seen.get(token_id, 0) < DEVICE_SEEN_S:
                return
            # Revoked ones go; the file holds no more than the tokens there are.
            self.seen = {k: v for k, v in self.seen.items() if k in self.tokens}
            self.seen[token_id] = now
            try:
                os.makedirs(os.path.dirname(self.seen_path), mode=0o700, exist_ok=True)
                replace_object(self.seen_path, self.seen)
            except OSError as e:  # the login counts all the same
                sys.stderr.write(f"{self.seen_path} not written: {e}\n")


class LoginAnswer(NamedTuple):
    """What SharedLogin.check found: a user, or what to answer in place of what was asked for."""
    user: str | None = None
    device: str | None = None  # the name a device token was made for ("" when it has none), None for any other login
    code: int = 200
    text: str = ""
    headers: dict | None = None


class SharedLogin:
    """Who a request is from. [users_path] is the htpasswd file (bcrypt) the servers share; the
    cookies' key, their sign-outs and the device tokens lie beside it.

    service        what device-tokens.json calls this server; [old_names]: what it did before
    tokens_beside  the users file device-tokens.json lies beside and whose users it names, if another
    realm          what a browser's own password box says, the service unless given
    cookie         the login cookie's name, or None for a server no page signs in to
    client_header  the header a page sends with the cookie, which another site's page can't"""

    def __init__(self, users_path, service, *, old_names=(), tokens_beside=None, realm=None,
                 cookie="xrn_session", client_header="X-Xrn-Client"):
        folder = os.path.dirname(users_path)
        self.users_path = users_path
        self.service = service
        self.realm = realm or service
        self.cookie = cookie
        self.client_header = client_header
        self.devices = DeviceTokens(tokens_beside or users_path, service, old_names)
        if cookie:
            self.session_key = load_session_key(os.path.join(folder, "session.key"))
            self.signed_out = SignedOut(os.path.join(folder, "signed-out.json"))
        self.secret = os.urandom(32)  # what login_key is made with, this process's only
        self.fail_lock = threading.Lock()
        self.fail_settled = threading.Condition(self.fail_lock)  # a password being checked has been settled
        self.cache = {}  # login_key of a right password -> (user, users-file stamp, {address: until when})
        self.failures = {}  # address -> {login_key: (when, user name tried, users-file stamp)}, its recent wrong logins
        self.checking = {}  # address -> [login_key] of its logins being checked right now
        self.looked = {}  # address -> {login_key looked up with no place left: when}; see remembered()
        self.held = threading.BoundedSemaphore(MAX_HELD)
        self.said = None  # the users file's fault last written to the log

    # ---- who it is

    def check(self, handler, cookie_alone=False, also=None):
        """The LoginAnswer for the request a BaseHTTPRequestHandler is answering.

        cookie_alone  the cookie counts without the client's header: only for a GET that a browser
                      makes by itself, for a picture or a page
        also          a server's own kind of token: given the Authorization header, it answers
                      (user, None), (None, the text of a 403) or (None, None)"""
        header = handler.headers.get("Authorization")
        page = bool(self.cookie) and (cookie_alone or bool(handler.headers.get(self.client_header)))
        # A page has a sign-in form of its own: a challenge would pop up the browser's box.
        challenge = None if page else {"WWW-Authenticate": f'Basic realm="{self.realm}"'}
        required = LoginAnswer(code=401, text="login required", headers=challenge)
        if not header and page:
            user = self.check_session(handler.headers.get("Cookie"))
            fault = None if user else self.users()[1]
            return LoginAnswer(user) if user else self.unsure() if fault else required
        addr = client_address(handler)
        if not header:  # it guessed nothing, so it isn't held
            return self.too_many(addr) if self.locked_out(addr) else required

        if header.startswith("Bearer "):
            # Before the count: a token's 256-bit secret is out of any guesser's reach, so a right
            # one is never refused for the wrong logins others sent from its address (one app with an
            # old password locked out every device at home), and it settles nothing either.
            user, device, elsewhere = self.devices.check(header)
            if elsewhere:  # its secret was right: a 401 would say that it's wrong
                return LoginAnswer(code=403, text=f"this device's login doesn't reach {self.service}")
            if not user and also:
                user, outside = also(header)
                if outside:
                    return LoginAnswer(code=403, text=outside)
            if user:
                return LoginAnswer(user, device)
            if header.startswith("Bearer xrndev_") and self.devices.fault:
                self.hold()
                return self.unsure()

        name, password = basic_login(header)
        key = self.login_key(name, header if name is None else password)
        user, way = self.reserve_guess(addr, name, key)
        if user:
            return LoginAnswer(user)
        if way != "check":  # said and held alike whether the password was right or not
            self.hold()
            return self.too_many(addr) if way == "full" else required
        right, fault, stamp = None, None, None
        try:
            stamp = file_stamp(self.users_path)
            users, fault = self.users()
            if not fault:
                right = name is not None and self.check_password(users, name, password)
        finally:
            self.settle_guess(addr, name, right, key, stamp)
        if right:
            return LoginAnswer(name)
        self.hold()
        return self.unsure() if fault else required

    def too_many(self, addr):
        return LoginAnswer(code=429, text="too many wrong passwords; try again later",
                           headers={"Retry-After": str(self.retry_after(addr))})

    @staticmethod
    def unsure():
        """For a login that can't be checked: it may be right, and a 401 has a device drop it."""
        return LoginAnswer(code=503, text="logins can't be checked here now; yours may be right")

    def hold(self):
        """Holds the answer to a wrong login FAIL_DELAY_S, to slow a guesser down. Each is a thread,
        so past MAX_HELD they are answered at once, and the count is what stops a guesser."""
        if self.held.acquire(blocking=False):
            try:
                time.sleep(FAIL_DELAY_S)
            finally:
                self.held.release()

    # ---- passwords

    def users(self):
        """([(name, bcrypt hash)], None), or ([], why) when the users file can't say."""
        found, fault = [], None
        try:
            with open(self.users_path, encoding="utf-8") as f:
                lines = [line.strip().partition(":") for line in f]
            found = [(name, hashed) for name, _, hashed in lines if hashed]
            if not found:
                fault = f"{self.users_path} names no one"
        except (OSError, ValueError) as e:  # ValueError: bad UTF-8
            fault = f"{self.users_path} can't be read: {e}"
        if fault and fault != self.said:  # a line for each, not for each request
            sys.stderr.write(f"no login can be checked: {fault}\n")
        self.said = fault
        return found, fault

    def login_key(self, name, password):
        """What a login is remembered by, right or wrong ([name] None: no password, but a whole
        header): keyed, so no one can try passwords against it elsewhere."""
        return hmac.digest(self.secret, repr((name, password)).encode(), "sha256")

    @staticmethod
    def check_password(users, name, password):
        """Whether [password] is [name]'s, by bcrypt."""
        import bcrypt  # only needed once someone logs in

        if not USER_NAME.fullmatch(name):
            return False
        mine = [hashed for user, hashed in users if user == name]
        # A name that isn't there takes as long as a wrong password for one that is, or the time an
        # answer takes says which names exist. What the spare hash says is never used.
        for hashed in mine or [users[-1][1]]:
            try:
                if bcrypt.checkpw(password.encode(), hashed.encode()) and mine:
                    return True
            except ValueError:  # longer than bcrypt takes, or a line that holds no bcrypt hash
                pass
        return False

    # ---- the count of wrong passwords

    def recent_failures(self, addr, now):
        """This address's wrong logins within FAIL_WINDOW_S; older ones are forgotten. Under fail_lock."""
        recent = {k: f for k, f in self.failures.get(addr, {}).items() if now - f[0] < FAIL_WINDOW_S}
        if recent:
            self.failures[addr] = recent
        else:
            self.failures.pop(addr, None)
        return recent

    def recent_looks(self, addr, now):
        """The passwords looked up for this address with no place left (remembered). Under fail_lock."""
        recent = {k: t for k, t in self.looked.get(addr, {}).items() if now - t < FAIL_WINDOW_S}
        if recent:
            self.looked[addr] = recent
        else:
            self.looked.pop(addr, None)
        return recent

    def locked_out(self, addr):
        """Whether this address has used up its wrong logins for now."""
        with self.fail_lock:
            return len(self.recent_failures(addr, time.monotonic())) >= FAIL_LIMIT

    def retry_after(self, addr):
        """Seconds until the oldest of this address's wrong logins ages out."""
        with self.fail_lock:
            now = time.monotonic()
            recent = self.recent_failures(addr, now)
            oldest = min((when for when, _, _ in recent.values()), default=now - FAIL_WINDOW_S)
            return max(1, math.ceil(FAIL_WINDOW_S - (now - oldest)))

    def remembered(self, addr, key, place, now, today):
        """The user of a password already found right, which needs no guess, or None. Under fail_lock.
        [today]: the users file's stamp, which it was found right at if it is to count.

        With a place left any address may use what the last check found. With none (a lockout, or
        every place taken), a look here would answer a guesser at the speed of a hash, where bcrypt
        and the count allow ten tries. So then a password counts as known only at an address it was
        found right at, and only until FAIL_LIMIT different ones have been looked up there: a
        device goes on syncing while an app beside it repeats an old password, and a guesser
        behind the same address gets ten more tries in 15 minutes, not thousands."""
        looks = self.recent_looks(addr, now)
        user, stamp, until = self.cache.get(key, (None, None, {}))
        known = {a: t for a, t in until.items() if t > now and stamp == today}
        if user and not known:
            del self.cache[key]
        if known and (place or (addr in known and len(looks) < FAIL_LIMIT)):
            self.cache[key] = (user, stamp, {**known, addr: now + AUTH_CACHE_S})
            return user
        if not place and len(looks) < FAIL_LIMIT:
            self.looked.setdefault(addr, {}).setdefault(key, now)
        return None

    def reserve_guess(self, addr, name, key):
        """What to do with a login that has to be right to get in: (user, None) when its password
        was found right before, and otherwise (None, one of these).

        "check"  check it: it holds a place in the address's count until settle_guess. Counted only
                 afterwards, guesses sent at once all passed the limit while the first were still
                 in bcrypt. Being checked isn't being wrong, though: a login that finds no place
                 waits for one to be settled rather than being turned away, so two devices signing
                 in at once never lock each other out.
        "again"  this very login was wrong here within FAIL_WINDOW_S, and the users file hasn't
                 changed since: refused as it was then, neither checked nor counted again. That is
                 an app still sending the password from before a change, every minute and for days,
                 not someone guessing. Counted each time, it locked out every device beside it;
                 checked each time, it kept the phone at bcrypt. Only this address's own are known:
                 elsewhere the quicker answer would tell a guesser what someone else has tried.
        "full"   the address has used up its wrong logins."""
        with self.fail_settled:
            now = time.monotonic()
            if len(self.failures) > 10000 or len(self.looked) > 10000:  # a flood from many addresses
                for a in list(self.failures):
                    self.recent_failures(a, now)
                for a in list(self.looked):
                    self.recent_looks(a, now)
            while True:
                now = time.monotonic()
                today = file_stamp(self.users_path)
                wrong, checking = self.recent_failures(addr, now), self.checking.get(addr, [])
                full = len(wrong) >= FAIL_LIMIT
                place = len(wrong) + len(checking) < FAIL_LIMIT
                user, way = None, "full" if full else "check"
                if key in wrong and wrong[key][2] == today:
                    way = "full" if full else "again"
                else:
                    if name is not None:  # a token is never remembered, so looking for one tells nothing
                        user = self.remembered(addr, key, place, now, today)
                    if user:
                        way = None
                    elif not full and (key in checking or not place):
                        self.fail_settled.wait(1)
                        continue
                if way == "check":
                    self.checking[addr] = [*checking, key]
                if way != "full":  # it may have waited, and been looked up as it did
                    looks = self.looked.get(addr, {})
                    if looks.pop(key, None) and not looks:
                        del self.looked[addr]
                return user, way

    def settle_guess(self, addr, name, right, key, stamp):
        """A login reserve_guess had checked is [right], or wrong: that counts against the address,
        once for each login, from when it was first wrong, under the name it tried. A right one
        clears that name's mistakes from this address, and no one else's: a device signing in
        mustn't give a guesser behind the same address its guesses back. Either is remembered with
        the users file's [stamp] from before the check. None, a check that broke, settles nothing."""
        name = (name or "")[:64]
        if not stamp or stamp[0] == "unreadable":
            stamp = ()  # which no file has, so it is checked again
        with self.fail_settled:
            checking = self.checking.get(addr, [])
            if key in checking:
                checking.remove(key)
            if not checking:
                self.checking.pop(addr, None)
            now = time.monotonic()
            wrong = self.recent_failures(addr, now)
            if right is False:
                self.failures[addr] = {**wrong, key: (wrong[key][0] if key in wrong else now, name, stamp)}
            elif right:
                kept = {k: f for k, f in wrong.items() if f[1] != name}
                if kept:
                    self.failures[addr] = kept
                else:
                    self.failures.pop(addr, None)
                self.cache = {k: v for k, v in self.cache.items() if v[1] == stamp and max(v[2].values()) > now}
                if stamp:
                    until = self.cache[key][2] if key in self.cache else {}
                    self.cache[key] = (name, stamp, {**until, addr: now + AUTH_CACHE_S})
            self.fail_settled.notify_all()

    # ---- the login cookie

    def password_tag(self, user):
        """A fingerprint of [user]'s hash, so a new password ends the old sessions."""
        for name, hashed in self.users()[0]:
            if name == user:
                return hashlib.sha256(hashed.encode()).hexdigest()
        return None

    def session_mac(self, body, tag):
        return hmac.new(self.session_key, f"{body}|{tag}".encode(), hashlib.sha256).hexdigest()

    def make_session(self, user):
        """A login cookie's value for [user]: who, until when, and a signature over both."""
        who = base64.urlsafe_b64encode(user.encode()).decode().rstrip("=")
        tag = self.password_tag(user)
        expires = int(time.time()) + SESSION_S
        # A cookie is made from the name, the second it runs out and the password alone, so one made
        # in the second another was signed out would be that signed-out cookie. It runs out a second
        # later instead, which keeps the format every server reads.
        listed = self.signed_out.hashes()
        while True:
            body = f"{who}.{expires}"
            token = f"{body}.{self.session_mac(body, tag)}"
            if hashlib.sha256(token.encode()).hexdigest() not in listed:
                return token
            expires += 1

    def session_token(self, cookie_header):
        """The login cookie's value in a Cookie header, or ""."""
        token = ""
        for part in (cookie_header or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == self.cookie:
                token = value
        return token

    def check_session(self, cookie_header):
        """The user a request's login cookie names, if it's ours, unexpired, not signed out and the
        password unchanged."""
        token = self.session_token(cookie_header)
        try:
            who, expires, mac = token.split(".")
            user = base64.urlsafe_b64decode(who + "=" * (-len(who) % 4)).decode("utf-8")
            if int(expires) < time.time():
                return None
        except ValueError:  # also a bad base64 or UTF-8
            return None
        if not USER_NAME.fullmatch(user) or hashlib.sha256(token.encode()).hexdigest() in self.signed_out.hashes():
            return None
        tag = self.password_tag(user)
        if tag is None or not hmac.compare_digest(self.session_mac(f"{who}.{expires}", tag).encode(), mac.encode()):
            return None
        return user

    def end_session(self, cookie_header):
        """Signs out the session a request's cookie carries, on every server that takes it, until it
        would have run out anyway. The user it was, or None when it was no session of ours."""
        user = self.check_session(cookie_header)
        if not user:
            return None
        token = self.session_token(cookie_header)
        try:
            self.signed_out.add({hashlib.sha256(token.encode()).hexdigest(): int(token.split(".")[1])})
        except OSError as e:
            sys.stderr.write(f"sign-out not kept: {e!r}\n")
        return user

    def session_cookie(self, value, max_age):
        """The Set-Cookie that signs a browser in, or out with "" and 0. Path=/: the servers share a
        host, and a sign-in."""
        return f"{self.cookie}={value}; Path=/; Max-Age={max_age}; HttpOnly; Secure; SameSite=Strict"
# <<< xrn shared login <<<


def from_another_site(headers):
    """Whether a request came from another site's page. A browser that was once given the password
    in its own sign-in box sends it again with a form any site posts here, and a text/plain form
    body can be JSON. The browser says where the page was in Sec-Fetch-Site; one too old for that
    still sends Origin with a POST, held against this host's name (or the proxy's X-Forwarded-Host).
    The apps and curl send neither. The extensions' pages are another origin, and may write."""
    origin = (headers.get("Origin") or "").strip().lower()
    if origin.startswith(("chrome-extension://", "moz-extension://")):
        return False
    site = (headers.get("Sec-Fetch-Site") or "").strip().lower()
    if site:
        return site in ("cross-site", "same-site")
    scheme, _, host = origin.partition("://")
    if scheme not in ("http", "https"):
        return False  # no Origin, or "null"
    ours = [headers.get("Host") or "", *(headers.get("X-Forwarded-Host") or "").split(",")]
    return host_key(host) not in {host_key(h) for h in ours if h.strip()}


def host_key(host):
    """A host as Origin and Host both write it: lower case, without the default port."""
    return host.strip().lower().removesuffix(":443").removesuffix(":80")


# ---- storage -------------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS habits(
    uuid TEXT PRIMARY KEY, data TEXT NOT NULL, mtime INTEGER NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0, seq INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS entries(
    habit TEXT NOT NULL, date TEXT NOT NULL, value INTEGER NOT NULL, notes TEXT NOT NULL DEFAULT '',
    mtime INTEGER NOT NULL, seq INTEGER NOT NULL, auto TEXT NOT NULL DEFAULT '', PRIMARY KEY(habit, date));
CREATE TABLE IF NOT EXISTS entry_changes(
    seq INTEGER PRIMARY KEY, at INTEGER NOT NULL, habit TEXT NOT NULL, date TEXT NOT NULL,
    old_value INTEGER, old_notes TEXT NOT NULL DEFAULT '', old_auto TEXT NOT NULL DEFAULT '',
    value INTEGER NOT NULL, notes TEXT NOT NULL DEFAULT '', auto TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS entry_changes_day ON entry_changes(habit, date);
CREATE INDEX IF NOT EXISTS entry_changes_at ON entry_changes(at);
CREATE INDEX IF NOT EXISTS habits_seq ON habits(seq);
CREATE INDEX IF NOT EXISTS entries_seq ON entries(seq);
"""

HABIT_FIELDS = {
    "name": "", "question": "", "description": "", "color": 8, "freqNum": 1, "freqDen": 1,
    "type": YES_NO, "targetType": AT_LEAST, "targetValue": 0.0, "unit": "", "archived": False,
    "position": 0, "reminder": None, "icon": "", "timer": False, "step": 1.0,
}


def nested_within(value, limit):
    """Whether no list or object in [value] sits more than [limit] deep, the outermost being 1.
    Walked with a list of its own, not by recursion, so any depth is measured without a stack."""
    todo = [(value, 1)] if isinstance(value, (dict, list)) else []
    while todo:
        value, depth = todo.pop()
        if depth > limit:
            return False
        for v in value.values() if isinstance(value, dict) else value:
            if isinstance(v, (dict, list)):
                todo.append((v, depth + 1))
    return True


def clean_habit_data(data):
    """Known fields only, with defaults, so a client can't store arbitrary blobs."""
    if not isinstance(data, dict):
        raise ValueError("habit data must be an object")
    out = {}
    for key, default in HABIT_FIELDS.items():
        value = data.get(key, default)
        if key == "reminder":
            if value is not None:
                if not isinstance(value, dict):
                    raise ValueError("reminder must be an object or null")
                value = {k: int(value.get(k, 0)) for k in ("hour", "minute", "days")}
        elif isinstance(default, bool):
            value = bool(value)
        elif isinstance(default, int):
            value = int(value)
        elif isinstance(default, float):
            value = float(value)
            if not math.isfinite(value):  # it would go back out as JSON no browser can read
                raise ValueError(f"{key} must be a number")
        else:
            value = "" if value is None else str(value)
        out[key] = value
    if out["freqNum"] <= 0 or out["freqDen"] <= 0:
        raise ValueError("frequency must be positive")
    if out["step"] <= 0:
        raise ValueError("step must be more than 0")
    return out


class StaleEpoch(Exception):
    """A write made from a history this server no longer has: it was restored from a backup."""

    def __init__(self, epoch):
        super().__init__("the server's history went back")
        self.epoch = epoch


def parse_day(text):
    y, m, d = (int(p) for p in str(text).split("-"))
    return date(y, m, d)


def entry_doc(row):
    """An entry as clients get it, from (habit, date, value, notes, mtime, seq, auto): `auto` only
    when one of the server's rules wrote what it says now (XRNLOOP.md, "Where a tick came from")."""
    doc = {"habit": row[0], "date": row[1], "value": row[2], "notes": row[3], "mtime": row[4], "seq": row[5]}
    if row[6]:
        doc["auto"] = row[6]
    return doc


def change_doc(row):
    """A change as clients get it, from (seq, at, habit, date, old_value, old_notes, old_auto, value,
    notes, auto): `before` is None for a day that had no entry."""
    def said(value, notes, auto):
        return {"value": value, "notes": notes, **({"auto": auto} if auto else {})}
    return {"seq": row[0], "at": row[1], "habit": row[2], "date": row[3],
            "before": None if row[4] is None else said(*row[4:7]), "after": said(*row[7:10])}


class Store:
    """One user's habits. All access goes through `lock`; `changed` wakes long-polls."""

    def __init__(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        # A file from before 2026-12-04 has no `auto`: added, '' on every entry it holds.
        if "auto" not in {r[1] for r in self.db.execute("PRAGMA table_info(entries)")}:
            self.db.execute("ALTER TABLE entries ADD COLUMN auto TEXT NOT NULL DEFAULT ''")
            self.db.commit()
        self.db.execute("PRAGMA journal_mode=WAL")
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        self.pruned = None  # when (ms) the changes past HISTORY_DAYS were last dropped

    def seq(self):
        row = self.db.execute("SELECT value FROM meta WHERE key='seq'").fetchone()
        return row[0] if row else 0

    def day_start_hour(self):
        row = self.db.execute("SELECT value FROM meta WHERE key='day_start_hour'").fetchone()
        return row[0] if row else 0

    def _next_seq(self):
        seq = self.seq() + 1
        self.db.execute("INSERT INTO meta(key, value) VALUES('seq', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (seq,))
        return seq

    @staticmethod
    def _wins(incoming_mtime, incoming_key, stored_mtime, stored_key, if_absent, base_seq=None, stored_seq=None):
        """Last writer wins; an exact tie goes to the larger content so every server agrees.

        A write that names the version it was made from wins exactly when that version is still
        the stored one: it saw everything there, so it is newer whatever the clocks say."""
        if if_absent:
            return False
        if base_seq is not None:
            return base_seq == stored_seq
        if incoming_mtime != stored_mtime:
            return incoming_mtime > stored_mtime
        return incoming_key > stored_key

    @staticmethod
    def _base_seq(record):
        value = record.get("baseSeq")
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("baseSeq must be a number")
        return value

    def apply(self, body, auto=""):
        """Takes a client's write. [auto]: the rule that wrote it, for auto_round's own writes
        only; a client's never sets an entry's `auto`, and one that changes the entry clears it."""
        with self.lock:
            try:
                return self._apply(body, auto)
            except BaseException:
                # Nothing of a write that fails half way stays, or the next one would commit it.
                self.db.rollback()
                raise

    def _apply(self, body, auto):
        """`apply` under the lock."""
        epoch = body.get("epoch")
        if epoch is not None:
            since = body.get("since", 0)
            for value in (epoch, since):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise ValueError("epoch and since must be numbers")
            # Before anything is written: one write would move seq past what the writer has read,
            # and then neither it nor any other client could tell the history went back.
            current = self._current_epoch(epoch, since)
            if epoch != current:
                raise StaleEpoch(current)
        if_absent = bool(body.get("ifAbsent"))
        rejected_habits, rejected_entries = [], []
        accepted_habits, accepted_entries = [], []
        day_start = body.get("dayStartHour")
        if day_start is not None and (isinstance(day_start, bool) or not isinstance(day_start, int) or not 0 <= day_start <= 23):
            raise ValueError("dayStartHour must be an hour, 0 to 23")
        if day_start is not None and day_start != self.day_start_hour():
            self.db.execute("INSERT INTO meta(key, value) VALUES('day_start_hour', ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (day_start,))
            self._next_seq()  # wakes long-polls, so the web app and the laptop move their "today"
        for h in body.get("habits") or []:
            uuid = str(h["uuid"])
            base_seq = self._base_seq(h)
            incoming = h.get("data") or {}
            if not isinstance(incoming, dict):
                raise ValueError("habit data must be an object")
            deleted = 1 if h.get("deleted") else 0
            mtime = int(h["mtime"])
            row = self.db.execute("SELECT data, mtime, deleted, seq FROM habits WHERE uuid=?", (uuid,)).fetchone()
            # Fields the writer left out keep their stored values (see the module docstring).
            stored = json.loads(row[0]) if row is not None else {}
            data = json.dumps(clean_habit_data({**stored, **incoming}), sort_keys=True, ensure_ascii=False)
            if row is None:
                seq = self._next_seq()
                self.db.execute("INSERT INTO habits(uuid, data, mtime, deleted, seq) VALUES(?,?,?,?,?)",
                                (uuid, data, mtime, deleted, seq))
                accepted_habits.append({"uuid": uuid, "seq": seq})
            elif (row[0], row[2]) == (data, deleted):
                if mtime > row[1]:
                    self.db.execute("UPDATE habits SET mtime=? WHERE uuid=?", (mtime, uuid))
                accepted_habits.append({"uuid": uuid, "seq": row[3]})
            elif self._wins(mtime, f"{deleted}{data}", row[1], f"{row[2]}{row[0]}", if_absent, base_seq, row[3]):
                seq = self._next_seq()
                self.db.execute("UPDATE habits SET data=?, mtime=?, deleted=?, seq=? WHERE uuid=?",
                                (data, mtime, deleted, seq, uuid))
                accepted_habits.append({"uuid": uuid, "seq": seq})
            else:
                rejected_habits.append(self._habit_row(uuid))
        now = int(time.time() * 1000)
        first = []  # the changes that are a day's first entry: kept below, unless they are a history arriving
        for e in body.get("entries") or []:
            habit = str(e["habit"])
            day = parse_day(e["date"]).isoformat()
            base_seq = self._base_seq(e)
            value = int(e["value"])
            notes = str(e.get("notes") or "")
            mtime = int(e["mtime"])
            row = self.db.execute("SELECT value, notes, mtime, seq, auto FROM entries WHERE habit=? AND date=?",
                                  (habit, day)).fetchone()
            if row is None:
                seq = self._next_seq()
                self.db.execute("INSERT INTO entries(habit, date, value, notes, mtime, seq, auto) VALUES(?,?,?,?,?,?,?)",
                                (habit, day, value, notes, mtime, seq, auto))
                if not if_absent and (value, notes) != (UNKNOWN, "") and mtime >= now - HISTORY_DAYS * DAY_MS:
                    first.append((seq, now, habit, day, None, "", "", value, notes, auto))
                accepted_entries.append({"habit": habit, "date": day, "seq": seq})
            elif (row[0], row[1]) == (value, notes):
                # The same day again (a phone sending everything after a restore): it keeps `auto`.
                if mtime > row[2]:
                    self.db.execute("UPDATE entries SET mtime=? WHERE habit=? AND date=?", (mtime, habit, day))
                accepted_entries.append({"habit": habit, "date": day, "seq": row[3]})
            elif self._wins(mtime, f"{value}:{notes}", row[2], f"{row[0]}:{row[1]}", if_absent, base_seq, row[3]):
                seq = self._next_seq()
                self.db.execute("UPDATE entries SET value=?, notes=?, mtime=?, seq=?, auto=? WHERE habit=? AND date=?",
                                (value, notes, mtime, seq, auto, habit, day))
                self._note_change((seq, now, habit, day, row[0], row[1], row[4], value, notes, auto))
                accepted_entries.append({"habit": habit, "date": day, "seq": seq})
            else:
                rejected_entries.append(self._entry_row(habit, day))
        if len(first) <= HISTORY_BULK:
            for change in first:
                self._note_change(change)
        if self.pruned is None or abs(now - self.pruned) >= DAY_MS:
            self.db.execute("DELETE FROM entry_changes WHERE at<?", (now - HISTORY_DAYS * DAY_MS,))
            self.pruned = now
        self.db.commit()
        self.changed.notify_all()
        return {"seq": self.seq(), "rejected": {"habits": rejected_habits, "entries": rejected_entries},
                "accepted": {"habits": accepted_habits, "entries": accepted_entries}}

    def _note_change(self, change):
        """Keeps what a day said before a write, and after (change_doc's row)."""
        seq, now, habit, day, _, _, old_auto, value, notes, auto = change
        if auto and old_auto == auto:
            # A rule raising its own amount, all day long: one change, from what was there before it.
            row = self.db.execute("SELECT seq, auto FROM entry_changes WHERE habit=? AND date=? "
                                  "ORDER BY seq DESC LIMIT 1", (habit, day)).fetchone()
            if row and row[1] == auto:
                self.db.execute("UPDATE entry_changes SET seq=?, at=?, value=?, notes=? WHERE seq=?",
                                (seq, now, value, notes, row[0]))
                return
        self.db.execute("INSERT INTO entry_changes(seq, at, habit, date, old_value, old_notes, old_auto, "
                        "value, notes, auto) VALUES(?,?,?,?,?,?,?,?,?,?)", change)

    def history(self, limit=HISTORY_PAGE, before=None, habit=None, day=None):
        """A page of the changes to the days of habits not deleted, newest first."""
        if limit < 1:
            raise ValueError("limit must be 1 or more")
        limit = min(limit, HISTORY_PAGE_MAX)
        where, values = ["at>=?"], [int(time.time() * 1000) - HISTORY_DAYS * DAY_MS]
        for test, value in (("seq<?", before), ("habit=?", habit), ("date=?", day)):
            if value is not None:
                where.append(test)
                values.append(value)
        with self.lock:
            rows = self.db.execute(
                "SELECT seq, at, habit, date, old_value, old_notes, old_auto, value, notes, auto FROM entry_changes "
                f"WHERE {' AND '.join(where)} AND habit IN (SELECT uuid FROM habits WHERE deleted=0) "
                "ORDER BY seq DESC LIMIT ?", (*values, limit + 1)).fetchall()
        return {"changes": [change_doc(r) for r in rows[:limit]], "more": len(rows) > limit}

    def rule_overruled(self, habit, day, rule):
        """Whether a client has changed what [rule] wrote for [habit] on [day]."""
        with self.lock:
            return self.db.execute("SELECT 1 FROM entry_changes WHERE habit=? AND date=? AND old_auto=? AND auto<>? "
                                   "LIMIT 1", (habit, day, rule, rule)).fetchone() is not None

    def _habit_row(self, uuid):
        row = self.db.execute("SELECT uuid, data, mtime, deleted, seq FROM habits WHERE uuid=?", (uuid,)).fetchone()
        return {"uuid": row[0], "data": json.loads(row[1]), "mtime": row[2], "deleted": bool(row[3]), "seq": row[4]}

    def _entry_row(self, habit, day):
        row = self.db.execute("SELECT habit, date, value, notes, mtime, seq, auto FROM entries WHERE habit=? AND date=?",
                              (habit, day)).fetchone()
        return entry_doc(row)

    def epoch(self):
        """
        A number that changes when this server's history went back (restored from a backup): a
        client that knew another one reads everything again and sends back what was lost.
        """
        row = self.db.execute("SELECT value FROM meta WHERE key='epoch'").fetchone()
        return row[0] if row else self._new_epoch()

    def _new_epoch(self):
        epoch = secrets.randbits(53)  # exact in JavaScript too
        self.db.execute("INSERT INTO meta(key, value) VALUES('epoch', ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (epoch,))
        self.db.commit()
        return epoch

    def _current_epoch(self, epoch, since):
        """The epoch, once a client that read [since] in [epoch] has been heard (under the lock)."""
        current = self.epoch()
        if epoch is not None and epoch == current and since > self.seq():
            # The client has read further than this server ever wrote, so its history went
            # back. A new epoch makes every client, not only this one, read it all again.
            current = self._new_epoch()
            sys.stderr.write(f"since={since} is past seq={self.seq()}: restored from a backup? new epoch\n")
        return current

    def changes(self, since, wait_s=0, epoch=None, gone=None):
        """The page after [since], held up to [wait_s] for one to come. None, without one, once
        [gone] says the caller has stopped waiting for it."""
        with self.lock:
            current = self._current_epoch(epoch, since)
            if epoch is not None and epoch != current:
                wait_s = 0  # that client starts over: tell it now
            deadline = time.monotonic() + min(max(wait_s, 0), MAX_WAIT_S)
            while self.seq() <= since:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self.changed.wait(min(left, GONE_CHECK_S) if gone else left)
                if gone and gone():
                    return None
            latest = self.seq()
            # Page by seq across both tables: stop at the PAGE_ROWS-th change after `since`.
            cut = self.db.execute(
                "SELECT seq FROM (SELECT seq FROM habits WHERE seq>? UNION ALL SELECT seq FROM entries WHERE seq>?) "
                "ORDER BY seq LIMIT 1 OFFSET ?", (since, since, PAGE_ROWS - 1)).fetchone()
            upto = cut[0] if cut else latest
            habits = [
                {"uuid": r[0], "data": json.loads(r[1]), "mtime": r[2], "deleted": bool(r[3]), "seq": r[4]}
                for r in self.db.execute(
                    "SELECT uuid, data, mtime, deleted, seq FROM habits WHERE seq>? AND seq<=? ORDER BY seq",
                    (since, upto))
            ]
            entries = [entry_doc(r) for r in self.db.execute(
                "SELECT habit, date, value, notes, mtime, seq, auto FROM entries WHERE seq>? AND seq<=? ORDER BY seq",
                (since, upto))]
            return {"seq": upto, "more": upto < latest, "habits": habits, "entries": entries,
                    "dayStartHour": self.day_start_hour(), "epoch": current}


    def habits(self):
        """Every habit that isn't deleted: uuid -> its data."""
        with self.lock:
            return {r[0]: json.loads(r[1]) for r in self.db.execute("SELECT uuid, data FROM habits WHERE deleted=0")}

    def auto_closed(self):
        """The last habit day auto_round settled as it ended (a date's ordinal), or None before the first."""
        with self.lock:
            row = self.db.execute("SELECT value FROM meta WHERE key='auto_closed'").fetchone()
            return row[0] if row else None

    def past_filled(self, habit):
        """Whether auto_past has filled [habit]'s past days."""
        with self.lock:
            return self.db.execute("SELECT 1 FROM meta WHERE key=?", (f"auto_past:{habit}",)).fetchone() is not None

    def set_past_filled(self, habit):
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO meta(key, value) VALUES(?, 1)", (f"auto_past:{habit}",))
            self.db.commit()

    def set_auto_closed(self, ordinal):
        with self.lock:
            self.db.execute("INSERT INTO meta(key, value) VALUES('auto_closed', ?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (ordinal,))
            self.db.commit()

    def entry(self, habit, day):
        """The stored entry of [habit] on [day], or None."""
        with self.lock:
            row = self.db.execute("SELECT 1 FROM entries WHERE habit=? AND date=?", (habit, day)).fetchone()
            return self._entry_row(habit, day) if row else None


def store_for(user):
    with stores_lock:
        if user not in stores:
            stores[user] = Store(os.path.join(args.data, "users", user, "loop.sqlite"))
        return stores[user]


# ---- habits that tick themselves ------------------------------------------------------------

def auto_moment(text):
    """A time as the hub writes it ("2026-11-15T07:05:00+11:00", or the home inventory's
    "2026-11-15T08:00:00.000Z"), or None for a whole day or anything else."""
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else None


def auto_window(day, start_hour):
    """The habit day [day] on this machine's clock: from its start hour to the next day's."""
    lo = datetime(day.year, day.month, day.day, start_hour).astimezone()
    after = day + timedelta(days=1)
    return lo, datetime(after.year, after.month, after.day, start_hour).astimezone()


def auto_weighed(answer, lo, hi, rule, now):
    return any(lo <= m < hi for m in (auto_moment(w.get("at")) for w in answer.get("weighings") or []) if m)


def auto_calendar_met(answer, lo, hi, rule):
    """The moment the day's timed events have covered the rule's hours, or None when they don't.
    Events that overlap count once, and one that runs past the day counts up to its edge;
    whole-day events aren't hours."""
    hours = rule.get("hours", 8)
    if isinstance(hours, bool) or not isinstance(hours, (int, float)) or hours <= 0:
        raise ValueError("hours must be a number above 0")
    spans = []
    for event in answer.get("events") or []:
        start, end = auto_moment(event.get("start")), auto_moment(event.get("end"))
        if event.get("allDay") or not start or not end:
            continue
        start, end = max(start, lo), min(end, hi)
        if start < end:
            spans.append((start, end))
    left, upto = timedelta(hours=hours), lo
    for start, end in sorted(spans):
        start = max(start, upto)
        if start >= end:
            continue
        if end - start >= left:
            return start + left
        left, upto = left - (end - start), end
    return None


def auto_calendar(answer, lo, hi, rule, now):
    """Whether the day's timed events cover the rule's hours. Only time that has passed counts, so
    a day planned ahead ticks once it has been lived, unless the rule says "planned": true."""
    if answer.get("ready") is False:
        return None  # the hub is still reading the calendar: nothing is known yet
    met = auto_calendar_met(answer, lo, hi, rule)
    return met is not None and (bool(rule.get("planned")) or met <= now)


def auto_spent(answer, lo, hi, rule, now):
    # A bill a repeating one made was entered by the app, not by you.
    return any(lo <= m < hi for m in (auto_moment(t.get("at")) for t in answer.get("transactions") or []
                                      if not t.get("repeating")) if m)


def auto_stocked(answer, lo, hi, rule, now):
    return any(lo <= m < hi for item in answer.get("items") or []
               for m in (auto_moment(h.get("date")) for h in item.get("history") or []) if m)


def auto_steps(answer, lo, hi, rule, now):
    """The steps of the calendar day the habit day is named for, 00:00 to 24:00. That is the day the
    hub and the watch show a total for: counted from the habit day's start hour instead, steps walked
    after midnight but before it went to the day before, and the hub could show 10,100 for a day left
    unticked at 10,000. The hub sums them in buckets from each midnight, an hour each by default; a
    bucket counts toward the day it starts in."""
    lo, hi = auto_window(lo.date(), 0)
    walked, first, last = 0, lo.timestamp() * 1000, hi.timestamp() * 1000
    for bucket in answer.get("buckets") or []:
        at, steps = bucket
        if isinstance(at, bool) or not isinstance(at, (int, float)) or isinstance(steps, bool) \
                or not isinstance(steps, (int, float)):
            raise ValueError("a steps bucket must be [ms, steps]")
        if first <= at < last:
            walked += steps
    return int(walked)


def auto_walked(answer, lo, hi, rule, now):
    """Whether the day's steps reach the rule's "steps" (10,000 unless it says)."""
    goal = rule.get("steps", 10000)
    if isinstance(goal, bool) or not isinstance(goal, (int, float)) or goal <= 0:
        raise ValueError("steps must be a number above 0")
    return auto_steps(answer, lo, hi, rule, now) >= goal


def auto_cards_answered(answer, lo, hi, rule, now):
    """Cards answered that habit day, or None when the hub has no line for it."""
    day = lo.date().isoformat()
    for d in answer.get("days") or []:
        if d.get("day") == day:
            n = d.get("answered", 0)
            if isinstance(n, bool) or not isinstance(n, (int, float)) or n < 0:
                raise ValueError("answered must be a number ≥ 0")
            return int(n)
    return None


def auto_carded(answer, lo, hi, rule, now):
    """Whether no cards are left of the day, over the decks that count: answered, or none was due. Without
    the second a day with nothing due would never be ticked, and whatever waits for the habit (xrnrule's
    blocks) would stay shut all day. Having no cards at all says nothing. The line for the habit day's own
    date is the one: both kinds of day start at 03:00 unless one was changed."""
    return bool(answer.get("cards")) and any(d["dueLeft"] == 0 and d["newLeft"] == 0 for d in answer.get("days") or []
                                             if d.get("day") == lo.date().isoformat())


# What a rule's "from" names: the hub's path, whether it takes a range of days, and the test of
# one day in its answer (True, False, or None when the hub can't say yet).
AUTO_SOURCES = {
    "weight": ("/api/v1/health/weight", True, auto_weighed),
    "calendar": ("/api/v1/calendar", True, auto_calendar),
    "money": ("/api/v1/money/transactions", True, auto_spent),
    "inventory": ("/api/v1/inventory", False, auto_stocked),
    "steps": ("/api/v1/health/steps", True, auto_walked),
    "cards": ("/api/v1/cards/days", True, auto_carded),
}

def auto_steps_amount(answer, lo, hi, rule, now):
    """The day's steps ×1000, as a numerical habit stores them."""
    return auto_steps(answer, lo, hi, rule, now) * 1000


def auto_cards_amount(answer, lo, hi, rule, now):
    """Cards answered that day, and "round" more for each practice round gone through (0 unless the rule says),
    ×1000; or None when the hub has no line for the day."""
    each = rule.get("round", 0)
    if isinstance(each, bool) or not isinstance(each, int) or each < 0:
        raise ValueError("round must be a whole number, 0 or more")
    n = auto_cards_answered(answer, lo, hi, rule, now)
    if n is None:
        return None
    rounds = next(d.get("rounds", 0) for d in answer["days"] if d.get("day") == lo.date().isoformat())
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 0:
        raise ValueError("rounds must be a whole number, 0 or more")
    return (n + rounds * each) * 1000


# Amount habits (NUMERICAL): the same hub paths, returning the day's figure ×1000 (as Loop stores it).
AUTO_AMOUNTS = {
    "steps": ("/api/v1/health/steps", True, auto_steps_amount),
    "cards": ("/api/v1/cards/days", True, auto_cards_amount),
}

AUTO_PAST_DAYS = 400  # the hub's most in one answer


def auto_past(store, uuid, rule, fetch, today):
    """Fills the days before [today] from the rule's "past" date on with the steps the hub has for them, once for a
    habit: the days it had before the rule. A day with an entry keeps it, whatever it says, and one the hub has no
    steps for stays empty. All of it or nothing: a hub that can't answer raises, and the next round tries again.
    Returns how many days it wrote."""
    try:
        first = date.fromisoformat(rule["past"])
    except (TypeError, ValueError):
        raise ValueError("past must be a day, YYYY-MM-DD")
    if rule["from"] != "steps":
        raise ValueError("only steps have a past")
    entries = []
    while first < today:
        last = min(first + timedelta(days=AUTO_PAST_DAYS - 1), today - timedelta(days=1))
        for d in fetch(f"/api/v1/health/days?from={first.isoformat()}&to={last.isoformat()}")["days"]:
            day, steps = date.fromisoformat(d["date"]), d["steps"]
            if steps is None:
                continue
            if isinstance(steps, bool) or not isinstance(steps, (int, float)) or steps < 0 or not first <= day <= last:
                raise ValueError("a past day must have its date and steps")
            entries.append({"habit": uuid, "date": day.isoformat(), "value": int(steps) * 1000, "notes": "",
                            "mtime": int(auto_window(day, 0)[0].timestamp() * 1000)})
        first = last + timedelta(days=1)
    # ifAbsent: never over a day that has an entry, and no change to put back for each of them.
    wrote = len(store.apply({"ifAbsent": True, "entries": entries}, auto=rule["from"])["accepted"]["entries"])
    store.set_past_filled(uuid)
    return wrote


def auto_name(text):
    """A habit's name as rules match it: an emoji with or without its variation selector is the same name."""
    return str(text).replace("\ufe0f", "").replace("\ufe0e", "").strip()


def auto_habit(habits, wanted, kind=YES_NO):
    """The uuid of the habit a rule names (by uuid, or by name: one in use before an archived one).
    [kind] is YES_NO or NUMERICAL."""
    if wanted in habits:
        return wanted if habits[wanted].get("type", YES_NO) == kind else None
    named = [u for u, data in habits.items()
             if auto_name(data.get("name", "")) == auto_name(wanted) and data.get("type", YES_NO) == kind]
    named.sort(key=lambda u: (bool(habits[u].get("archived")), habits[u].get("position", 0), u))
    return named[0] if named else None


def auto_target(habit):
    """A number habit's target for one day, ×1000 as amounts are stored, as the phone and the web app
    have it: a target of 70 a week is 10 a day."""
    return habit.get("targetValue", 0) / habit.get("freqDen", 1) * 1000


def auto_met(habit, value):
    """Whether an amount, as stored (×1000), meets the number habit's target for one day."""
    target = auto_target(habit)
    return value <= target if habit.get("targetType", AT_LEAST) == AT_MOST else value >= target


def auto_short_of(habit, value):
    """How much an amount, as stored (×1000), is short of the day's target, in the habit's own unit; None
    when nothing is to be reached: a target of at most so much, or one that is met."""
    if habit.get("targetType", AT_LEAST) == AT_MOST or auto_met(habit, value):
        return None
    return (auto_target(habit) - value) / 1000


def auto_wait(rule, answer, lo, hi, now, cards=None):
    """For how many seconds the hub can't have anything for [rule] that its [answer] of [now] hasn't:
    asking sooner costs both servers and ticks nothing earlier. 0 for what is done at one stroke and
    sent at once (a weighing, a transaction, a change to the inventory): any moment may bring it.

    The calendar's hours fill as time passes, so the moment they are full is known from the events,
    and only an event added or moved can change it. [cards]: how many are left until the habit is
    met, None when that isn't known."""
    source = rule["from"]
    if source == "steps":
        return AUTO_SLOW_S
    if source == "calendar":
        met = None if rule.get("planned") else auto_calendar_met(answer, lo, hi, rule)
        return AUTO_SLOW_S if met is None else min(max((met - now).total_seconds(), 0), AUTO_SLOW_S)
    if source == "cards":
        return AUTO_CARDS_MOST_S if cards is None else min(max(cards * AUTO_CARD_S - AUTO_CARDS_LATE_S, 0), AUTO_CARDS_MOST_S)
    return 0


def auto_cards_left(answer, lo):
    """The cards left of the habit day, over the decks that count, or None when there are no cards at all or the
    hub has no line for the day."""
    if not answer.get("cards"):
        return None
    return next((d["dueLeft"] + d["newLeft"] for d in answer.get("days") or [] if d.get("day") == lo.date().isoformat()), None)


def auto_round(store, rules, fetch, now, soon=False, waits=None):
    """One look at every rule: ticks today where it already shows what its habit stands for, and
    fills number habits (steps, cards) with today's amount.

    [fetch] gets a hub path (with its query) as parsed JSON; [now] is this machine's time. Only
    the habit day [now] is in is written, while it lasts: a tick or a skip is left alone, and a
    met day that says "no" or nothing is ticked, unless a client made it say so over what this rule
    had written: the tick undone would be back two minutes later. A day that is over keeps what it says, whatever
    the hub knows of it since: the first version went back three days, and on its first half hour
    turned four days marked "no" by hand into ticks.

    A number habit (NUMERICAL) named by a rule whose "from" is "steps" or "cards" gets today's
    amount (×1000, as Loop stores it), marked `auto` with that from. Only today is written, but
    for the past a rule asks for once (auto_past). An
    entry for today that exists without `auto` (a hand entry, any value) is left alone forever; an
    entry this rule wrote earlier is raised to the new amount but never lowered. A client's later
    write clears `auto`, as for any other entry.

    The one write to a finished day is its closing, for rules that say "missed": "no". The first
    round of a new day settles the day that just ended, where nothing was entered: "no", or a
    tick if it was done after the last round saw it. It happens once: the store remembers the
    last day closed, so a day cleared or changed by hand afterwards is never settled again, and
    a late arrival changes nothing. Days before the first round here, and days that ended while
    this wasn't running (but for the latest), are not closed. A closing the hub couldn't answer
    is tried again on the next round. Number habits are never closed this way.

    A round between the full ones ([soon]) is of only some of the rules: it must not close a day for
    the others. Nor does it ask for a number habit whose amount already meets the day's target:
    what waited for it is open, and the next full round is soon enough for the rest of the day.

    [waits] is kept by the caller from one round to the next: a rule whose answer can't have changed
    yet isn't asked for again (auto_wait). A day's closing always asks.

    A source is asked once per day looked at, and only when a rule still has that day to settle.
    A write names the version it read (baseSeq), so a change that came in between wins. Returns
    what it wrote, and the problems it met, as text lines."""
    start_hour = store.day_start_hour()
    today = (now - timedelta(hours=start_hour)).date()
    ended = today - timedelta(days=1)
    closed = store.auto_closed()
    closing = not soon and closed is not None and closed < ended.toordinal()
    habits = store.habits()
    answers, wrote, problems, settled = {}, [], [], True
    waits = {} if waits is None else waits  # (habit, its rule) -> (the day, asked at, not again before)

    def waiting(uuid, rule, day):
        # A clock set back to before it was asked says nothing about how long ago that was.
        of, asked_at, until = waits.get((uuid, json.dumps(rule, sort_keys=True)), (None, now, now))
        return of == day and asked_at <= now < until

    def wait(uuid, rule, day, answer, cards=None):
        seconds = auto_wait(rule, answer, *auto_window(day, start_hour), now.astimezone(), cards)
        waits[uuid, json.dumps(rule, sort_keys=True)] = day, now, now + timedelta(seconds=seconds)

    def hub(path, ranged, day):
        asked = path + (f"?from={day.isoformat()}&to={(day + timedelta(days=1)).isoformat()}" if ranged else "")
        if asked not in answers:
            try:
                answers[asked] = fetch(asked)
            except Exception as e:  # the hub is down or refuses: nothing is known
                answers[asked] = None
                problems.append(f"{rule.get('from')}: {e}")
        return asked

    def write_entry(uuid, day, new, stored, auto):
        since = int(auto_window(day, start_hour)[0].timestamp() * 1000)
        entry = {"habit": uuid, "date": day.isoformat(), "value": new,
                 "notes": stored["notes"] if stored else "", "mtime": max(since, stored["mtime"] + 1 if stored else since)}
        if stored:
            entry["baseSeq"] = stored["seq"]
        return store.apply({"entries": [entry]}, auto=auto)["accepted"]["entries"]

    for rule in rules:
        wanted = str(rule.get("habit", ""))
        yes_uuid = auto_habit(habits, wanted, YES_NO)
        num_uuid = auto_habit(habits, wanted, NUMERICAL)
        if yes_uuid is not None:
            source = AUTO_SOURCES.get(rule.get("from"))
            if source is None:
                problems.append(f"no source for rule {rules.index(rule) + 1}")
                continue
            path, ranged, test = source
            for day in [today] + ([ended] if closing and rule.get("missed") == "no" else []):
                over = day != today
                stored = store.entry(yes_uuid, day.isoformat())
                value = stored["value"] if stored else UNKNOWN
                if value in (YES_AUTO, YES_MANUAL, SKIP) or (over and value != UNKNOWN):
                    continue
                if stored and store.rule_overruled(yes_uuid, day.isoformat(), rule["from"]):
                    continue
                if not over and waiting(yes_uuid, rule, day):
                    continue
                asked = hub(path, ranged, day)
                met = None
                if isinstance(answers[asked], dict):
                    try:
                        met = test(answers[asked], *auto_window(day, start_hour), rule, now.astimezone())
                        if met is False and not over:
                            left = auto_cards_left(answers[asked], auto_window(day, start_hour)[0]) if rule["from"] == "cards" else None
                            wait(yes_uuid, rule, day, answers[asked], left)
                    except (ValueError, TypeError, AttributeError, LookupError) as e:
                        problems.append(f"{rule.get('from')}: {e}")
                if met is None:
                    settled = settled and not over
                    continue
                if not met and not over:
                    continue
                new = YES_MANUAL if met else NO
                # Stamped at the start of the habit day (or just past what is stored), not now: a
                # hand entry for the day made on a device that was offline arrives later with an
                # earlier mtime, and it must still win, as "never over a tick or a skip" says.
                if write_entry(yes_uuid, day, new, stored, rule["from"]):
                    wrote.append(f"{rule.get('from')} {day.isoformat()} {'yes' if met else 'no'}")
            continue

        amount_source = AUTO_AMOUNTS.get(rule.get("from"))
        if num_uuid is not None and amount_source is not None:
            path, ranged, amount_of = amount_source
            if "past" in rule and not store.past_filled(num_uuid):
                try:
                    wrote.append(f"{rule['from']} {auto_past(store, num_uuid, rule, fetch, today)} past days")
                except Exception as e:  # the hub is down, refuses or answers something else: the next round tries again
                    problems.append(f"{rule['from']} past: {e}")
            day = today  # number habits: today only, never a finished day
            stored = store.entry(num_uuid, day.isoformat())
            # A hand entry (any value, including 0 or skip) has no auto: leave it alone forever.
            if stored and not stored.get("auto"):
                continue
            # Another rule's auto mark: leave it; only this from may raise its own.
            if stored and stored.get("auto") not in (None, "", rule["from"]):
                continue
            if soon and stored and auto_met(habits[num_uuid], stored["value"]):
                continue
            if waiting(num_uuid, rule, day):
                continue
            asked = hub(path, ranged, day)
            amount = None
            if isinstance(answers[asked], dict):
                try:
                    amount = amount_of(answers[asked], *auto_window(day, start_hour), rule, now.astimezone())
                except (ValueError, TypeError, AttributeError, LookupError) as e:
                    problems.append(f"{rule.get('from')}: {e}")
            if amount is None:
                continue
            wait(num_uuid, rule, day, answers[asked], auto_short_of(habits[num_uuid], amount))
            # Raise only: never lower what this rule already wrote.
            if stored and stored["value"] >= amount:
                continue
            if write_entry(num_uuid, day, amount, stored, rule["from"]):
                wrote.append(f"{rule.get('from')} {day.isoformat()} {amount}")
            continue

        problems.append(f"no {'source' if AUTO_SOURCES.get(rule.get('from')) is None and AUTO_AMOUNTS.get(rule.get('from')) is None else 'habit'} for rule {rules.index(rule) + 1}")
    if not soon and (closed is None or (closing and settled)):
        store.set_auto_closed(ended.toordinal())
    return wrote, problems


def auto_config(path):
    """The rules file, or None when there is none. A wrong one raises ValueError."""
    try:
        with open(path, encoding="utf-8") as f:
            config = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        raise ValueError(f"{path}: {e}")
    if not isinstance(config, dict) or not isinstance(config.get("rules"), list) \
            or not all(isinstance(r, dict) for r in config["rules"]):
        raise ValueError(f"{path}: needs \"rules\", a list")
    for key in ("user", "hub", "token"):
        if not isinstance(config.get(key), str) or not config[key]:
            raise ValueError(f"{path}: needs \"{key}\"")
    if not re.fullmatch(r"https?://[^\s?#]+", config["hub"]):
        raise ValueError(f"{path}: \"hub\" must be an http address")
    return config


def auto_fetch(config):
    def fetch(path):
        request = urllib.request.Request(config["hub"].rstrip("/") + path,
                                         headers={"Authorization": "Bearer " + config["token"]})
        with urllib.request.urlopen(request, timeout=AUTO_TIMEOUT_S) as answer:
            return json.loads(answer.read(MAX_BODY))
    return fetch


def auto_loop(path):
    """Runs auto_round every AUTO_EVERY_S while the rules file is there. The log gets what was
    ticked, and a problem once, when it begins and when it ends, not every two minutes."""
    said, waits = None, {}
    while True:
        try:
            config = auto_config(path)
            if config is None:
                problems = []
            elif not os.path.exists(os.path.join(args.data, "users", config["user"], "loop.sqlite")):
                problems = [f"no habits kept for \"{config['user']}\""]
            else:
                wrote, problems = auto_round(store_for(config["user"]), config["rules"], auto_fetch(config), datetime.now(),
                                             waits=waits)
                for line in wrote:
                    sys.stderr.write(f"auto: {line}\n")
        except Exception as e:  # nothing here may end the thread
            problems = [str(e)]
        trouble = "; ".join(sorted(set(problems)))
        if trouble != said:
            sys.stderr.write(f"auto: {trouble}\n" if trouble else "auto: fine again\n" if said else "")
            said = trouble
        until = time.monotonic() + AUTO_EVERY_S
        while (left := until - time.monotonic()) > 0:
            time.sleep(min(left, AUTO_SOON_S))
            if until - time.monotonic() > 1:
                auto_soon(path, waits)


def auto_soon(path, waits=None):
    """A round between the full ones, of the rules someone is waiting on. A problem is left for the next full one to say."""
    try:
        config = auto_config(path)
        rules = [r for r in config["rules"] if r.get("from") in AUTO_SOON] if config else []
        if not rules or not os.path.exists(os.path.join(args.data, "users", config["user"], "loop.sqlite")):
            return
        for line in auto_round(store_for(config["user"]), rules, auto_fetch(config), datetime.now(), soon=True,
                               waits=waits)[0]:
            sys.stderr.write(f"auto: {line}\n")
    except Exception:  # nothing here may end the thread
        pass


# ---- HTTP ----------------------------------------------------------------------------------

STATIC_SETTLE_NS = 2 * 10**9  # a file written this recently could change again within its time
static_files = {}  # path -> ((inode, mtime_ns, size), StaticFile)


class StaticFile:
    """One file of the web app, read once: its bytes, their ETag, and gzipped once it's asked for."""

    def __init__(self, data):
        self.data = data
        self.tag = '"' + hashlib.sha256(data).hexdigest()[:32] + '"'
        self._packed = None

    def packed(self):
        if self._packed is None:
            self._packed = gzip.compress(self.data, 6)
        return self._packed


def static_file(path):
    """The web app's file at [path], and whether it was read just now. Each request read, hashed
    and gzipped it again, a 304 too, which anyone can ask for without a login on a phone-class
    server. Read again once it changes (a deploy moves in new files); a file's time moves in clock
    ticks, so one written in the last moments may change again without it, and is read each time."""
    st = os.stat(path)
    key = (st.st_ino, st.st_mtime_ns, st.st_size)
    hit = static_files.get(path)
    if hit and hit[0] == key:
        return hit[1], False
    with open(path, "rb") as f:
        web_file = StaticFile(f.read())
    if time.time_ns() - st.st_mtime_ns >= STATIC_SETTLE_NS:
        static_files[path] = (key, web_file)
    return web_file, True


# The request line and X-Forwarded-For come from the caller. Written to the log as they are, a
# control character in them could rewrite the terminal the log is read in, or (a \r) start a line
# of its own for xrnhub's log reader. Escaped as http.server's own log_message, replaced here, does.
LOG_ESCAPES = str.maketrans({**{c: f"\\x{c:02x}" for c in (*range(0x20), *range(0x7F, 0xA0))}, "\\": "\\\\"})


class Handler(BaseHTTPRequestHandler):
    server_version = "xrnloop-sync/1"
    sys_version = ""  # the Server header named the Python version too
    timeout = 120  # seconds of silence before a connection is dropped, so a stalled client can't hold a thread

    def log_message(self, fmt, *a):
        headers = getattr(self, "headers", None)  # none yet on a request line that didn't parse
        who = headers.get("X-Forwarded-For", self.client_address[0]) if headers else "-"
        sys.stderr.write(f"{who} {fmt % a}".translate(LOG_ESCAPES) + "\n")

    def handle(self):
        # A caller hanging up, mid-request or before the answer is out, is the network, not a fault
        # here: the laptop's tailnet path drops, a phone loses its signal, a page is closed. One
        # line says so. socketserver printed some 30 lines of traceback for each, which xrnhub's
        # log page shows as an error.
        try:
            super().handle()
        except ConnectionError as e:
            self.close_connection = True
            self.log_message("connection dropped: %s", type(e).__name__)

    def caller_gone(self):
        """Whether the caller has closed its end, as Funnel does once the caller gives up on a
        long-poll: what it would have been told is then for no one."""
        try:
            readable, _, _ = select.select([self.connection], [], [], 0)
            return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True

    def parse_request(self):
        if not super().parse_request():
            return False
        # Before the login, which a page elsewhere can have the browser pass for it.
        if self.command not in ("GET", "HEAD", "OPTIONS") and from_another_site(self.headers):
            self.send(403, "refused: sent from another site's page")
            return False
        return True

    def route(self):
        path, _, query = self.path.partition("?")
        if path == PREFIX or path.startswith(PREFIX + "/"):
            path = path[len(PREFIX):] or "/"
        return path, {k: v[-1] for k, v in parse_qs(query).items()}

    def send(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None, packed=None):
        """[packed]: what gives [body] gzipped, if it has been already (StaticFile.packed)."""
        if isinstance(body, str):
            body = body.encode()
        headers = {"Cache-Control": "no-store", **(headers or {})}
        worth_packing = len(body) > 1024 and not ctype.startswith("font/")  # woff2 is packed already
        if worth_packing and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body = packed() if packed else gzip.compress(body, 6)
            headers["Content-Encoding"] = "gzip"
        self.send_response(code)
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        if code != 304:
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, obj, code=200):
        self.send(code, json.dumps(obj, ensure_ascii=False, separators=(",", ":")), "application/json; charset=utf-8")

    def login(self):
        """The user this request signs in as, or None once a refusal has been answered."""
        found = logins.check(self)
        if not found.user:
            self.send(found.code, found.text, headers=found.headers)
        return found.user

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            raise ValueError("body missing or too large")
        raw = self.rfile.read(length)
        if len(raw) < length:
            # The connection closed part way: what came is no document, so it isn't read as one.
            self.close_connection = True
            raise ValueError("the upload stopped short")
        if (self.headers.get("Content-Encoding") or "").lower() == "gzip":
            # Unpacked only up to MAX_BODY: a few megabytes of gzip can unpack to gigabytes.
            unpack = zlib.decompressobj(wbits=16 + zlib.MAX_WBITS)
            try:
                raw = unpack.decompress(raw, MAX_BODY + 1)
            except zlib.error:
                raise ValueError("bad gzip") from None
            if len(raw) > MAX_BODY:
                raise ValueError("body too large")
            if not unpack.eof:
                raise ValueError("bad gzip")
        try:
            body = json.loads(raw)
            deep = not nested_within(body, MAX_DEPTH)
        except RecursionError:  # past the parser's depth: not a ValueError, and it ended with no answer
            deep = True
        if deep:
            raise ValueError(f"body nested deeper than {MAX_DEPTH} levels")
        if not isinstance(body, dict):
            raise ValueError("body must be a JSON object")
        return body

    def do_GET(self):
        path, query = self.route()
        if path == "/health":
            return self.send(200, "ok")
        if path.startswith("/update/"):
            return self.update_file(path[len("/update/"):])
        if not path.startswith("/api/"):
            return self.static(path)
        user = self.login()
        if not user:
            return
        store = store_for(user)
        try:
            if path == "/api/changes":
                since = int(query.get("since", 0))
                wait = float(query.get("wait", 0))
                if not math.isfinite(wait):
                    raise ValueError("wait must be a number")
                epoch = int(query["epoch"]) if "epoch" in query else None
                held = time.monotonic()
                page = store.changes(since, wait, epoch, gone=self.caller_gone if wait > 0 else None)
                if page is None:
                    self.close_connection = True
                    return self.log_message("caller left a long-poll after %.0fs", time.monotonic() - held)
                return self.send_json(page)
            if path == "/api/history":
                return self.send_json(store.history(
                    int(query.get("limit", HISTORY_PAGE)), int(query["before"]) if "before" in query else None,
                    query.get("habit"), parse_day(query["date"]).isoformat() if "date" in query else None))
        except (KeyError, ValueError, OverflowError) as e:
            return self.send(400, f"bad request: {e}")
        self.send(404, "not found")

    do_HEAD = do_GET

    def do_POST(self):
        path, _ = self.route()
        if path == "/api/session":
            # Only a password signs in: a cookie can't be stretched into a new one, and a device
            # token can't become a cookie, which every page here would take for 30 days.
            if not (self.headers.get("Authorization") or "").startswith("Basic "):
                return self.send(401, "login required")
            user = self.login()
            if user:
                self.send(200, '{"ok":true}', "application/json",
                          {"Set-Cookie": logins.session_cookie(logins.make_session(user), SESSION_S)})
            return
        user = self.login()
        if not user:
            return
        if path != "/api/changes":
            return self.send(404, "not found")
        try:
            body = self.read_json()
            result = store_for(user).apply(body)
        except StaleEpoch as e:
            return self.send_json({"epoch": e.epoch}, 409)
        except (KeyError, ValueError, TypeError, OverflowError) as e:
            return self.send(400, f"bad request: {e}")
        except ConnectionError:
            raise  # the caller hung up mid-upload, which isn't a failed write here: see handle()
        except (OSError, sqlite3.Error) as e:
            sys.stderr.write(f"write failed: {e!r}\n")
            return self.send(500, "server error")
        self.send_json(result)

    def do_DELETE(self):
        path, _ = self.route()
        if path != "/api/session":
            return self.send(404, "not found")
        # Emptying the browser's cookie alone left any copy of it signing in for its full 30 days.
        logins.end_session(self.headers.get("Cookie"))
        self.send(200, '{"ok":true}', "application/json", {"Set-Cookie": logins.session_cookie("", 0)})

    def update_file(self, name):
        """The phone app's releases (app.json and its APK), with the login: a caller without one
        can't even tell which exist. Streamed as they are; the release swaps files in by rename,
        so an open file is one whole version."""
        if not UPDATE_NAME.fullmatch(name):
            return self.send(404, "not found")
        if not self.login():
            return None
        try:
            f = open(os.path.join(args.data, "update", name), "rb")
        except OSError:
            return self.send(404, "not found")
        with f:
            size = os.fstat(f.fileno()).st_size
            self.send_response(200)
            for k, v in SECURITY_HEADERS.items():
                self.send_header(k, v)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", UPDATE_TYPES[os.path.splitext(name)[1]])
            self.send_header("Content-Length", str(size))
            self.end_headers()
            if self.command != "HEAD" and size:
                self.wfile.flush()
                self.connection.sendfile(f, 0, size)
        return None

    def static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        name = os.path.normpath(path.lstrip("/"))
        file = os.path.join(args.web, name)
        if name.startswith("..") or not os.path.isfile(file):
            return self.send(404, "not found")
        web_file, read = static_file(file)
        if name == "index.html" and read:  # read again, so its scripts' hashes are too
            SECURITY_HEADERS["Content-Security-Policy"] = content_policy(args.web)
        ctype = mimetypes.guess_type(file)[0] or "application/octet-stream"
        if file.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "image/svg+xml"):
            ctype += "; charset=utf-8"
        # A font never changes under one name. Anything else may with a deploy, so the browser
        # asks each time, which costs a 304 instead of the file.
        cache = "public, max-age=2592000" if name.startswith("fonts/") else "no-cache"
        headers = {"ETag": web_file.tag, "Cache-Control": cache, "Vary": "Accept-Encoding"}
        if web_file.tag in (self.headers.get("If-None-Match") or ""):
            return self.send(304, headers=headers)
        self.send(200, web_file.data, ctype, headers, packed=web_file.packed)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Five, the default, is fewer than the files a page asks for together: the rest waited a second
    # for their next try, or were cut off.
    request_queue_size = 128


def main():
    global args, logins
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5234)
    p.add_argument("--data", required=True, help="where the habit databases live")
    p.add_argument("--users", required=True, help="htpasswd file with bcrypt hashes")
    p.add_argument("--web", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "web"),
                   help="the web app's folder")
    p.add_argument("--auto", default="~/.config/xrnloop/auto.json",
                   help="rules for habits that tick themselves from a personal hub; none without the file")
    args = p.parse_args()
    args.data = os.path.expanduser(args.data)
    args.users = os.path.expanduser(args.users)
    args.web = os.path.abspath(os.path.expanduser(args.web))
    mimetypes.add_type("text/javascript", ".js")
    mimetypes.add_type("font/woff2", ".woff2")
    SECURITY_HEADERS["Content-Security-Policy"] = content_policy(args.web)
    logins = SharedLogin(args.users, SERVICE)
    srv = Server((args.host, args.port), Handler)
    threading.Thread(target=auto_loop, args=(os.path.expanduser(args.auto),), daemon=True).start()
    sys.stderr.write(f"xrnloop-sync on http://{args.host}:{args.port}, data in {args.data}\n")
    srv.serve_forever()


if __name__ == "__main__":
    main()

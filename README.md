<p align="center"><img src="web/icon.svg" width="72" alt=""></p>
<h1 align="center">xrnloop</h1>

xrnloop is a fork of [Loop Habit Tracker](https://github.com/iSoron/uhabits), the open-source
Android habit tracker by Álinson S. Xavier (iSoron) and its contributors. It keeps Loop's habits,
scores, streaks, schedules, reminders and widgets, and adds three things Loop doesn't have: two-way
sync with a small server of your own, a web app for ticking and reviewing habits on a laptop, and a
link to xrnrule, an app blocker whose blocks unlock when habits are done. It installs next to the
store Loop as its own app (`com.xern.xrnloop`) and never talks to Loop's author or any third-party
service. The phone app is Kotlin on Android Views, as Loop is, for Android 9 and later; the server
is one Python file; the web app is plain JavaScript with no build step.

Like Loop, it is free software under the GNU General Public License, version 3 or later. It is not
Loop, and Loop's authors neither make nor endorse it.

## Screenshots

The phone app, with made-up habits, drawn without a phone by the app's own pages in Robolectric:

| ![The habit list on the phone](docs/screenshots/android-list.png) | ![A number habit's page: target, score and history](docs/screenshots/android-habit.png) | ![Further down: calendar, best streaks and frequency](docs/screenshots/android-habit2.png) |
|---|---|---|
| The list, with today's count, yes/no and number habits | A habit's target, score and history | Its calendar, best streaks and frequency |

The rest are the web app, served by the sync server from a throwaway data folder with made-up habits
and made-up xrnrule blocks, in headless Chromium.

![The habit list on a laptop](docs/screenshots/list.png)

The list: how many of today's habits are done, each habit's score ring, name and lock, its score and
streak, and as many days as the window holds, in weeks. Yes/no days show ✓ (entered), a light ✓
(covered by the habit's schedule), ✗ and – (skipped); number days show the amount and unit, in the
habit's colour once the day's share of the target is met.

![A day's flick keys, for a yes/no habit and a number habit](docs/screenshots/keys.png)

Hold a day for a moment and slide. Yes/no: up ✓, down ✗, left – (skip), let go in the middle for
?. Number: up adds the habit's step, down takes one off, left skips, right opens the day's sheet.
(Two pictures in one: only one day is held at a time.)

| | |
|---|---|
| ![The day's sheet for a number habit](docs/screenshots/sheet.png) | ![The blocks a habit unlocks](docs/screenshots/lock.png) |
| A number day's sheet: its own pad, − and + by the habit's step, the bar to the day's target, and keys for the target, skip or clear. | The lock after a name: every xrnrule block that waits on the habit, and how it stands. |

![A habit's page](docs/screenshots/habit.png)

A habit's page: overview, streaks, score over a month to two years, a year's calendar you can tick,
best streaks and how often by weekday.

![The weekly review](docs/screenshots/review.png)

The weekly review: the share of habit-days done against the week before, perfect days, best and
worst habit, each habit's week as blocks, and, under xrnrule's tile, what its blocks did that week
on the phone and the laptop. The phone has it too, from the list's menu, without xrnrule's part.

| | |
|---|---|
| ![The habit form](docs/screenshots/form.png) | ![Settings](docs/screenshots/settings.png) |
| The habit form, with the step for + and −. | Settings: what a tap does, today's side, the way to Changes, theme, account. |

![The web app at phone width, dark](docs/screenshots/phone.png)

The same pages at phone width in the dark theme.

## What it adds to Loop

- **Sync with your own server.** Every habit and every day goes both ways between the phone, the
  web app and the server, in the background and as it happens (see [Sync](#sync)). Settings →
  "Sync with home server" takes the address, user and password, or a device login of the phone's
  own (`xrndev_…`, sent in place of the password), and has Sync now, and shows whether Autostart
  (HyperOS) and the battery setting let sync run in the background. The logins are kept in their
  own preferences file.
- **No copy at Google.** Android's own backup is off, to the cloud and to a new phone alike. The
  server has every habit and day, and the app still copies its database once a day, to a folder
  you can choose.
- **Updates from the same server.** Settings → Update finds a newer build on the sync server
  (`scripts/release.py` puts it there), checks its size, hash, package, build and signer, and
  installs it on a tap. On mobile data it says how big the build is and downloads it on a tap.
- **A web app.** The server serves the phone's list and habit page for a browser: the same rows,
  glyphs, colours, locks and day gestures, with as many days as the window holds. Habits can be
  added, edited, archived and deleted there; reminders and the order of the list stay the phone's.
  It signs in once and then carries an HttpOnly cookie, and a write that can't go out waits in the
  browser and is retried every 10 s. It also has a **weekly review** (on the phone too, from the
  list's menu), and the list works from the keyboard: the arrows or j k h l between habits and
  days, Space to tick, + and − to step, Enter for the day's sheet, / to find a habit.
- **Habits that tick themselves.** With a rules file, the server ticks a yes/no habit once a
  personal hub (xrnhub's read-only API) shows the day done: a weighing, hours of calendar events, a
  transaction entered, something done to the home inventory, or enough steps from the watch
  (the calendar day's, midnight to midnight, as the hub shows them), or the day's flashcards done. A
  number habit can fill with the day's steps or cards instead, going up through the day. It
  writes only today, never over a tick or a skip, and a rule can close a missed day as ✗, once, as
  it ends. A day a rule wrote has a small bolt in its cell, on the phone and in the web app, until
  it is changed by hand.
- **xrnrule's locks.** After a habit's name, a small lock in the habit's colour shows how the most
  useful xrnrule block that uses it stands: closed while the block waits on this habit, a bolt when
  an unlock is earned and only has to be opened, open while it is open, and grey once the habit has
  done its part and the block wants more. A tap lists every block that uses the habit ("Locked ·
  unlocks 30 min", "Ready to open · 45 min", "Open until 19:41", "Open · 12 min of use left"), and
  a tap on a block opens xrnrule there. When a tick here earns or opens a block, a banner says so
  ("Earned 30 min of Social") with an Open button. Nothing shows without xrnrule.
- **Tap and flick on a day.** "Tap on a day" either ticks it (tap again to clear) or cycles ✓ ✗ ?
  as Loop does. A short hold (170 ms) opens four keys around the day, like a Japanese phone
  keyboard (see the screenshot above). On the web a mouse that drags opens them at once, and a
  right-click leaves them open for the arrow keys and Enter.
- **+ and − by a step.** Number habits have a "Step for + and −" (default 1, from 0.001 to
  100000), which the flick's up and down keys add and take off. − never goes below 0, and the sums
  are kept in Loop's thousandths, so a step of 0.25 or 0.1 doesn't drift.
- **Today's count.** "5/8" at the top of the list, on the phone and the web: today's habits done, of
  those due. A skip leaves a habit out, and so does a "3 times a week" goal already met without
  today.
- **Reminders you can answer.** A number habit's reminder has + by the habit's step ("+1") beside
  Enter, without opening anything; a yes/no habit's has Yes, No and Skip, with Later (snooze)
  beside the question. A button acts on the day the reminder was for, also after midnight.
- **Undo** at the bottom for five seconds after a day is changed, on the phone and the web: the day
  gets back what it held, value and note, unless something newer is on it.
- **Changes:** what each day said before, for 60 days, in the list's menu on the phone and in
  Settings on the web, with Put back on each. A day put back is a change like any other, so it syncs
  and can be put back in turn.
- **A day's sheet** in place of Loop's checkmark popup and number box: the habit's name and the day,
  then Done / Not done / Skip / Clear, or for a number the amount between − and + (by the habit's
  step), a bar towards the day's target, keys for the target (rounded towards meeting it), skip and
  clear, and a pad of its own, so the phone's keyboard never covers the screen. A sheet writes only
  what was picked or typed, so it can't put back a value that sync changed while it was open.
- **The xrn look.** The xrn family's zinc greys and green, MiSans for all text (including what Loop
  draws on a canvas) with handwritten numbers on the phone, rounded cards and rows with a hairline edge, 7 days across a phone instead of
  5, and the 1st and the 15th marked in the day header (on the web too). Its own launcher icon (the
  xrn family tile) and notification icon, the tile in the list's bar, and xrnrule's tile wherever
  the app sends you to xrnrule. Light, dark and pure black; habit colours stay Loop's.
- **A welcome screen** in place of Loop's intro slides: the link with xrnrule, signing in to the
  server or importing a Loop backup, and where the day ends. The list's menu reopens it ("Welcome &
  setup").
- **Sync trouble in the toolbar.** An amber cloud after two failed syncs in a row, or after one that
  needs you (a wrong password, or the server's lockout). A tap says what went wrong, with Retry or
  Settings. The web app shows the same cloud.

### What it takes out

- **Notes.** A day's note and a habit's own notes (Loop's Notes card and box) are gone from the
  phone and the web, by choice. They stay in the database, in sync, backups and exports, and every
  write carries the stored one forward, so nothing is lost.
- **Loop's links out.** Rate this app, Help & FAQ, Generate bug report, and the About rows that
  pointed at Loop's author, store listing, translation site and privacy policy. About names
  xrnloop, says it is based on Loop Habit Tracker, GPLv3, and keeps Loop's credits.
- **Other apps ticking habits.** Loop's widget receiver and its Tasker/Locale plugin are no longer
  exported, since a tick here can earn an unlock in xrnrule. Widgets and notifications still work
  through the app's own intents.

### Fixes to Loop's own code

Among them: "today" going stale when the app outlives midnight in the background; a weekly or
monthly number habit counting as completed only when one day held the whole target; reminders
crashing under the new app id; a crash when two threads used the database at once; an import that
could deadlock the app; a gap under a random row of the list; and the Android unit tests not
compiling. [XRNLOOP.md](XRNLOOP.md) has each change, why, and where it is.

## What stays Loop's

Habit score, flexible schedules (times per week or month, every N days), yes/no and measurable
habits with "at least" or "at most" targets, reminders with snooze, home-screen widgets, archive,
sorting and Hide completed, CSV and SQLite export, and import of Loop and other apps' backups. The
Kotlin packages stay `org.isoron.uhabits` so upstream changes still merge, and Loop's translations
are kept; the fork's own screens are in English only.

The database is at version 26 (the per-habit step, `migrations/26.sql`), so a backup made here no
longer imports into the store Loop, which reads up to 25. A store Loop backup still imports here.

## Sync

`server/xrnloop-sync.py` keeps each user's habits in one SQLite file. A record is a habit (by
uuid) or one habit's day, each stamped with the writer's clock (`mtime`); the last write wins per
record, and every accepted write takes the next sequence number. A client asks for everything after
the last number it saw (`GET /api/changes?since=N`, with `&wait=S` to long-poll) and sends its own
changes (`POST /api/changes`). xrnrule on the phone and the laptop reads the same feed to see which
habits are done.

- **The phone** finds its own changes by comparing the habit list with a snapshot of what the
  server last agreed to, so backup imports are caught too. Changes are stamped with when they were
  made, not when they got out, so a tick made offline still loses to a later change made elsewhere.
  It syncs 3 s after any change (with a one-off job 5 s later in case Android ends the process),
  when the app comes to the front, when xrnrule asks, about every half hour in the background, and
  right before a reminder shows, so a habit ticked on the laptop doesn't ring. While a screen is
  open, a long-poll brings in the web app's ticks as they happen. After a failure it backs off: 15 s
  doubling to 5 minutes, 15 minutes after a lockout, 30 minutes after a wrong password.
- **The web app** trades the password once for a 30-day HttpOnly cookie (`POST /api/session`;
  `DELETE` signs out) that counts only with an `X-Xrn-Client` header another site can't send.
  Signing out ends that cookie on every server that shares the users file.
- **A restored server** gets a new epoch, and every client starts over from the beginning; the phone
  sends everything again with the stamps it was agreed with, so newer phone edits and deletions
  survive the restore.
- **The day** follows the phone: its "Extend the day past midnight" setting travels with the feed,
  so the web app's and xrnrule's "today" start at the same hour.
- **Logins** are an htpasswd file of bcrypt hashes (Radicale's works as-is). A device can sign in
  with a token of its own instead (`Authorization: Bearer xrndev_…`), which is revoked on its own
  and can't be traded for the web app's cookie. Ten wrong passwords or tokens from one address in
  15 minutes get 429 until they age out (an IPv6 address counts as its /64).

On the home server it runs as a runit service behind Tailscale Funnel at `/xrnloop`, and shares its
users file and session key with the other xrn sync servers, so one sign-in covers them. The full
design, including how a round survives a stop halfway, a restored server or a lost phone, is in
[XRNLOOP.md](XRNLOOP.md#sync-and-the-web-app).

## Working with xrnrule

xrnrule, a separate app, blocks apps and sites until habits are done. The two apps talk only
through Android IPC and the sync server, and xrnrule contains no Loop code:

- After every change xrnloop broadcasts `com.xern.xrnrule.action.HABITS_CHANGED`; xrnrule asks it
  to sync (`call("sync")` on `content://com.xern.xrnloop.provider`) and then reads the server.
- xrnrule answers `content://com.xern.xrnrule.links/links` with every block that uses a habit, and
  broadcasts `LINKS_CHANGED` when one changes; that is where the locks come from. The web app works
  the same rows out from xrnrule-sync's shared state on the same server (`/xrnrule/state`).
- Both apps declare the signature permission `com.xern.xrnrule.permission.HABITS`, so they must be
  signed with the **same key**, and no other app can ask for a sync, read the links or send either
  signal.

"Done" for xrnrule means a manual ✓ on a yes/no habit, or the day's share of an "at least" target
reached; Loop's auto-filled ✓, skips and "at most" habits never count. The contract, and the files
on both sides that mirror each other, are in [XRNLOOP.md](XRNLOOP.md#the-contract).

## Build and test

Gradle needs JDK 17 and Android SDK platform 36 (point `local.properties` at the SDK).

```sh
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk
./gradlew :uhabits-core:jvmTest :uhabits-android:testDebugUnitTest :uhabits-android:ktlintCheck
./gradlew :uhabits-android:testDebugUnitTest --tests '*XrnTapTest'   # one class
python3 -m unittest server/test_xrnloop_sync.py server/test_deploy.py  # the sync server (needs bcrypt), deploy.sh
node --test web/test                                                  # the web app, under node
./gradlew :uhabits-android:assembleRelease                            # the APK, shrunk by R8
python3 -m unittest discover -s scripts                               # the release script
python3 scripts/release.py                                            # build, check, publish to the server
```

`scripts/release.py` publishes a release to the sync server's `/update/`, where the phone's
Settings → Update finds it. It runs from the main checkout on `xrnloop` with nothing uncommitted,
refuses a build the server already has or one not signed by the certificate pinned in
`~/.config/xrnloop/release.json` (`server`, `ssh`, `signer`, optional `dir`; the script's docstring
has the format), and `--check` does everything but the upload. Bump `versionCode` and
`versionName` in their own commit first. The very first update still goes on with adb.

Debug and release builds are signed with the key named in `../xrn-signing.properties` (beside the
repo: `storeFile`, `storePassword`, `keyAlias`, `keyPassword`) when that file exists. Without it,
debug builds use the machine's debug key and release builds come out unsigned. It has to be the key
xrnrule is signed with, or the second install fails with `INSTALL_FAILED_DUPLICATE_PERMISSION`.

The debug build is a separate app, `com.xern.xrnloop.debug` ("xrnloop debug"), with its own
habits and settings, so it installs beside the real one without touching it. xrnrule doesn't talk
to it, and it has no server address and doesn't sync until you sign in.

The instrumented tests (view screenshots and UI tests) run on an API 35 emulator;
[docs/TEST.md](docs/TEST.md) has the steps. GitHub runs the JVM tests, ktlint, a compile of the
instrumented tests, the server's tests and the web app's tests on every push
(`.github/workflows/tests.yml`).

## Sync server

`server/xrnloop-sync.py` is one Python 3 file, standard library plus `bcrypt`. To try it and the
web app locally:

```sh
python3 -c 'import bcrypt; print("me:" + bcrypt.hashpw(b"pass", bcrypt.gensalt()).decode())' > /tmp/users
python3 server/xrnloop-sync.py --data /tmp/xrnloop-data --users /tmp/users --port 5234
# then open http://127.0.0.1:5234/ and sign in as me / pass
```

It serves `web/` at its root (`--web` to point elsewhere) and `GET /health` for monitoring. With a
rules file (`--auto`; the format is in the file's docstring) it runs the habits that tick
themselves. The web app's locks and the review's xrnrule card come from xrnrule-sync at
`../xrnrule/` on the same host; without it the list has no locks and the card says it can't reach
xrnrule.
`server/deploy.sh [ssh-host]` runs the server's and the web app's tests, copies the server and
`web/` together to a Termux + runit host, writes the service's run script, restarts it, waits for
`/health`, publishes `/xrnloop` with Tailscale Funnel and checks `/health` through it; the data is
left alone.

## Moving your habits over from the store Loop

1. In the store Loop: Settings → Export full backup.
2. In xrnloop: Settings → Import data, and pick that file (or, if the habits are already on the
   server, sign in on the welcome screen).
3. In xrnrule, edit a block, turn on Linked habit and tap Choose a habit.

The two apps don't interfere, so the store Loop can stay until everything has come across.

The app was called xrnloops until 30 November 2026, with the app id `com.xern.xrnloops`.

## Limits

- Not on Google Play or F-Droid: it is built from source, installed once with adb, and updated from
  the sync server after that.
- The web app needs the server to load; it keeps unsent writes, but not a copy of the habits for
  offline use. Reminders and the list's order are set on the phone, not in the browser.
- A backup made here doesn't import into the store Loop (database version 26).
- Notes are kept, but can't be seen or edited anywhere in the app or the web app.
- The fork's own screens aren't translated.
- This repo's copy of upstream's history has different commit hashes from
  [iSoron/uhabits](https://github.com/iSoron/uhabits) after August 2015 (same content: upstream's
  `7e993e17`, the fork's base, is `e542850b` here). Before merging a newer upstream, fetch it and
  run `git replace e542850b 7e993e17`, or git takes a commit of 2015 as the merge base.

## Layout

| Path | What |
|---|---|
| `uhabits-core/` | Loop's platform-independent models, scores, streaks, importers and database (Kotlin Multiplatform, JVM tests) |
| `uhabits-android/` | The Android app. The fork's own code is in `org/isoron/uhabits/xrn*/`: `xrnsync`, `xrnrule`, `xrntap`, `xrnnote`, `xrnlook`, `xrnwelcome`, `xrnreview`, `xrnchanges`, `xrnundo`, `xrnopen` |
| `server/` | `xrnloop-sync.py`, its tests, and `deploy.sh` |
| `web/` | The web app: `app.js` (screens), `loop.js` (Loop's rules in JavaScript), `icons.js`, `style.css`, fonts, `test/` |
| `tools/make_web_icons.py` | Builds `web/icons.js` from Loop's Font Awesome glyphs |
| `docs/` | `TEST.md` (instrumented tests) and `screenshots/`; `BUILD.md` and `GUIDELINES.md` are upstream's |

## Credits and licence

xrnloop is based on [Loop Habit Tracker](https://github.com/iSoron/uhabits), copyright © 2016–2025
Álinson Santos Xavier and the Loop contributors, and is distributed under the same licence: the
GNU General Public License, version 3 or (at your option) any later version. See
[LICENSE.txt](LICENSE.txt). The changes made in this fork are listed with their dates in
[XRNLOOP.md](XRNLOOP.md). Loop's own changelog is [CHANGELOG.md](CHANGELOG.md), and its
translators are credited on the app's About screen.

Third-party code and fonts that come with Loop are listed in [NOTICE.md](NOTICE.md). The fork adds
MiSans Latin (`uhabits-android/src/main/res/font/xrn_misans_*.ttf`, `web/fonts/`): MiSans by Xiaomi,
used under the MiSans font licence (free for commercial use when the software notes that it uses
MiSans). The font files are not covered by this repository's licence.
https://hyperos.mi.com/font/en/
The phone app's numbers are a font of their own, `xrn_hand.ttf`, drawn for the xrn apps.

## Docs

- [XRNLOOP.md](XRNLOOP.md): every change from Loop, the xrnrule contract, and the sync design
- [docs/TEST.md](docs/TEST.md): running the instrumented tests on an emulator
- [server/xrnloop-sync.py](server/xrnloop-sync.py): the sync protocol, in the file's docstring

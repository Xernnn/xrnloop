# xrnloop: our Loop Habit Tracker fork

This is a modified copy of [Loop Habit Tracker](https://github.com/iSoron/uhabits)
(GPLv3), renamed **xrnloop** (xrnloops until 2026-11-30) and changed on 2026-10-05 so that xrnrule (`../xrnrule`,
formerly xrnhabit and HabitFirst) can unlock blocked apps when you tick a habit here. The modified version stays
GPLv3. xrnrule talks to it only over Android IPC and contains no Loop code.

Based on upstream's `dev` at `7e993e1` (2.3.1, 21 Jul 2026). This repo holds the whole upstream
history, but as a copy whose hashes differ from GitHub's after August 2015 (the content is the
same): upstream's `7e993e1` is `e542850b` here. Left as it is, git takes a commit of August 2015
as the base of a merge with upstream; fetch upstream and run `git replace e542850b 7e993e1` first,
so the merge starts from where the fork did.

## What changed

| Change | Where |
|---|---|
| App id `com.xern.xrnloop`, launcher name "xrnloop", so it installs next to the store Loop. Loop's Kotlin packages stay `org.isoron.uhabits` so upstream changes still merge | `uhabits-android/build.gradle.kts`, `AndroidManifest.xml`, `res/values/xrnloop.xml` |
| Places that hardcoded `org.isoron.uhabits` now follow the app id: the FileProvider authority, `BackupManager.dataChanged`, and the About screen intent | `AndroidManifest.xml`, `utils/ViewExtensions.kt`, `activities/settings/SettingsFragment.kt`, `res/xml/preferences.xml` |
| A provider xrnrule calls to ask for a sync (it once served the habits too) | `xrnrule/XrnruleProvider.kt` |
| Optional signing key shared with xrnrule, read from `../xrn-signing.properties` | `uhabits-android/build.gradle.kts` |
| "Habits changed" broadcast after every command | `xrnrule/XrnruleNotifier.kt`, started in `HabitsApplication.onCreate` |
| `build.sh` targets the new app id for instrumented-test runs | `build.sh` (`PACKAGE_NAME`) |
| Upstream fix: the Android unit tests use `kotlinx.coroutines.test` but upstream never declared it, so they didn't compile | `uhabits-android/build.gradle.kts` |
| Two-way sync with a server of your own (2026-10-16): every habit and entry, so the web app and the phone show the same thing. Settings → "Sync with home server" (address, user, password, Sync now); the password is kept in its own preferences file, outside the cloud backup. Adds the `INTERNET` permission | `xrnsync/` (`XrnSync`, `XrnSyncApi`, `XrnSyncSettings`, `XrnSyncPreferences`), started in `HabitsApplication.onCreate`; `res/xml/preferences.xml`, `res/values/xrnsync_strings.xml`, `SettingsFragment.kt`, `AndroidManifest.xml` |
| Background sync about every half hour, a sync right before each reminder, a one-off job after each change (in case Android ends the process before it is sent), and live updates from the server while a screen is open | `xrnsync/XrnSyncJob.kt` (in `AndroidManifest.xml`), `XrnSync.beforeReminder`, `XrnSync.waitForChange`, `receivers/ReminderReceiver.kt` |
| `call("sync")` on the provider: xrnrule has this app send its changes before it reads the server | `xrnrule/XrnruleProvider.kt`, `XrnruleContract.kt` |
| The sync server and a web app for ticking and reviewing habits in a browser. The web app ports Loop's auto-check, score and streak rules (`EntryList`, `ScoreList`, `StreakList`) to JavaScript | `server/xrnloop-sync.py` (+ `test_xrnloop_sync.py`), `web/` |
| Its own launcher icon (2026-11-03): the xrn family tile, green crossed by the hand-drawn x with a white loop arrow, so it isn't confused with the store Loop's blue icon on a launcher without labels | `res/mipmap-anydpi-v26/ic_launcher.xml`, `res/drawable/xrnloop_icon_*.xml`, `web/icon.svg` |
| Its own notification icon and tab icon (2026-11-06): the status bar shows our loop arrow, not Loop's old mark, and the web app's tab uses art drawn for 16 px, with a thinner x, so the x stays readable | `uhabits-android/src/main/res/drawable/ic_notification.xml`, `web/favicon.svg`, `web/index.html` |
| Our own welcome screen (2026-11-03) in place of Loop's three intro slides, in the xrn family look (xrnrule's dark palette, MiSans): the icon drawing itself, the loop with xrnrule (blocked, done, open), bringing habits over (home server sign-in with a first sync, or a Loop backup) and the day's end plus reminders. Its cards show live state (xrnrule installed, last sync, the 3 AM day, notifications), and the habit list's menu reopens it ("Welcome & setup"). Loop's `IntroActivity` stays in the tree, unused | `xrnwelcome/WelcomeActivity.kt`, `res/layout/xrnwelcome_*.xml`, `res/drawable/xrnwelcome_*.xml`, `xrn_card.xml`, `xrn_ic_*.xml`, `res/values/xrn_theme.xml`, `res/values/xrnwelcome_strings.xml`, `res/font/xrn_misans_*.ttf`; `ListHabitsScreen.showIntroScreen`, `ListHabitsMenu.kt`, `res/menu/list_habits.xml`, `AndroidManifest.xml` |
| The xrn look across the whole app (2026-11-03), not just the welcome screen: xrnrule's zinc greys and green, MiSans for every text including what Loop draws on a canvas (charts, the day header), rounded cards with a hairline edge, the list's rows as rounded tiles, and a zinc toolbar. Light, dark and pure black each get their own version (on pure black, cards and list rows keep a hairline edge); habit colours stay Loop's. Widgets use the same card colour | `res/values/xrn_app_theme.xml` (`XrnAppTheme`, `XrnAppThemeDark`, `.PureBlack`, `XrnWidgetTheme`), `xrnlook/XrnThemes.kt` (canvas colours, `XrnFonts`), `res/font/xrn_misans.xml`, `res/drawable/xrn_card_*.xml`, `xrn_row*.xml`; `AndroidManifest.xml` (app theme), `activities/AndroidThemeSwitcher.kt`, `platform/gui/AndroidCanvas.kt`, `list/views/HeaderView.kt`, `list/views/HabitCardView.kt` (row background), `widgets/BaseWidgetProvider.kt`, `res/values/styles.xml` (`Card` background) |
| What each habit unlocks (2026-11-03, reworked 2026-11-05 and 2026-11-06): right after a habit's name in the list, a small lock and no words, drawn like the row's own marks: the Font Awesome set a day's ✓ comes from, at its size, in the habit's colour, with nothing behind it. Its shape says how the most useful block stands: closed while a block waits on this habit, a bolt when an unlock is earned and only has to be opened, open once the block is open, and closed in the grey of an empty day once the habit has done its part and the block wants more. A tap on it brings up a sheet with every block that uses the habit, each with its name, how it stands ("Locked · unlocks 30 min", "Earned · 30 min to open", "Open till 9:35 PM", "Open · 12 min left") and what it holds back; only a tap on a block goes on to xrnrule. Read from xrnrule (see the contract below), again on every screen resume and when xrnrule says a block changed. Nothing shows for habits no block uses, or without xrnrule | `xrnrule/XrnruleLinks.kt` (started in `HabitsApplication.onCreate`; `ordered`), `xrnrule/XrnruleLinkBadge.kt`, `xrnrule/XrnruleLinkSheet.kt`, `res/layout/xrnlink_sheet.xml`, `res/layout/xrnlink_row.xml`, `res/values/xrnlink_strings.xml`, `res/values/xrn_app_theme.xml` (the sheets' handle and round corners, which the day's sheet shares), `res/drawable/xrn_ic_lock*.xml`; `list/views/HabitCardView.kt` (the lock after the name) |
| Tap and flick on a day (2026-11-04). What a tap does is a setting, "Tap on a day" (ticks it, or cycles like Loop), in place of "Toggle with short press", which it keeps on: a tap on the habit page's calendar toggles, and a long press there opens the day's sheet. A third choice opened the day's note until 2026-11-15; a phone that had it picked, or never picked one, ticks now (or cycles, if Loop's switch was on), and that is saved as its choice when the app starts. A short hold (170 ms; Android's long press is 400 ms or more) opens a flick menu on the day, as on a Japanese phone keyboard: slide up for ✓, down for ✗, left for – (skip), and let go; letting go in the middle clears the day to ?, unless it comes within 300 ms of touching down (a slow tap). Right has no key since the note went. Number habits have a flick of their own (below) | `xrntap/` (`XrnTap`, `FlickGesture`, `CheckmarkFlick`), `res/values/xrntap_strings.xml`; `HabitsApplication.onCreate`, `list/views/CheckmarkButtonView.kt` (touch, `onClick`, `onLongClick`), `res/xml/preferences.xml`, `activities/settings/SettingsFragment.kt`, `androidTest/.../EntryButtonViewTest.kt`, `src/test/.../xrntap/XrnTapTest.kt` |
| A day's sheet (2026-11-04) in place of Loop's checkmark popup, everywhere it showed (the habit page's calendar editor, a reminder's edit, and in the list for accessibility services, which long-press): a sheet from the bottom with the habit's name and the day, and Done / Not done / Skip / Clear as big buttons. Picking one saves it. It had a multi-line note and Save until 2026-11-15, and is still named `NoteSheet` for it. `CheckmarkDialog` and `checkmark_popup.xml` stay in the tree, unused. To name the habit and the day, both screens' `showCheckmarkPopup` now also get the habit's name and the date | `xrnnote/NoteSheet.kt`, `res/layout/xrnnote_sheet.xml`, `res/values/xrnnote_strings.xml`, `XrnNoteSheet` in `res/values/xrn_app_theme.xml`; `list/ListHabitsScreen.kt`, `show/ShowHabitActivity.kt`, `uhabits-core/.../list/ListHabitsBehavior.kt`, `.../show/views/HistoryCard.kt` |
| What a tick earned (2026-11-05): when xrnrule earns, opens or moves a block one part nearer because of a day just entered here (within two minutes), the screen in front says so in a banner, "Earned 30 min of Social", "Video is open till 14:30", "Counted towards Video · it needs more", with an Open button. The notifier notes which habit each tick was for; the banner comes from comparing xrnrule's links before and after its next `LINKS_CHANGED` | `xrnrule/XrnruleBanner.kt`, `xrnrule/XrnruleLinks.kt` (`earned`, `openBlock`), `xrnrule/XrnruleNotifier.kt`, `xrnlook/XrnSnackbar.kt`, `res/values/xrnlink_strings.xml`; `src/test/.../xrnrule/XrnruleLinksTest.kt` |
| Flick on a number day (2026-11-05, + and − since 2026-11-15), laid out like the yes/no one: up adds the habit's step ("+1", "+0.25"), down takes one off ("−1"), left – (skip), right the day's sheet for any other amount, the middle clears to ?. A tap still opens the sheet. A key whose result meets the target wears the habit's colour. Until 2026-11-15 up entered the day's target ("8") and down 0; the sheet still has the target, and 0 is on its pad, or − on an empty day | `xrntap/NumberFlick.kt`, `res/drawable/xrn_ic_dialpad.xml`; `list/views/NumberButtonView.kt` (touch, `onToggle`, `onStep`), `list/views/NumberPanelView.kt` (`onToggle`, `onStep`), `list/views/HabitCardView.kt` |
| Sync trouble in the list's toolbar (2026-11-05): an amber cloud while sync is failing, two failures in a row or one that needs you (a wrong password, or the lockout after too many). A tap says what went wrong and when, with Retry, or Settings for the password. A single dropped connection shows nothing. The last attempt now also records failures in a row and whether it needs the user; a 429 reads as the lockout it is | `xrnsync/XrnSyncTrouble.kt`, `xrnsync/XrnSyncSettings.kt`, `xrnsync/XrnSync.kt` (`runSync`), `res/drawable/xrn_ic_cloud_off.xml`, `res/values/xrnsync_strings.xml`; `list/ListHabitsMenu.kt`, `res/menu/list_habits.xml` |
| Instrumented tests pass again (2026-11-05): the screenshots are redrawn for the xrn look and 7 days (rendered on the `uhabitsTest35` emulator: API 35 Google APIs, Nexus 4), and the tests use the app id instead of `org.isoron.uhabits` (starting activities, waiting for the app, the backup folder, widget ids). Ticking in the list's UI tests calls Loop's toggle, since touch opens the flick menu and a long press opens the day's sheet. The backup import picks Downloads in the file picker's menu itself (2026-11-05): the picker reopens the folder it showed last, and there that folder's own title matched first, so the tap landed on "Recent". 72 medium and 19 large tests pass | `uhabits-android/src/androidTest/assets/views/`, `androidTest/.../BaseUserInterfaceTest.kt`, `acceptance/steps/CommonSteps.kt`, `acceptance/steps/WidgetSteps.kt`, `acceptance/steps/BackupSteps.kt`, `acceptance/steps/ListHabitsSteps.kt`, `list/views/EntryPanelViewTest.kt`, `docs/TEST.md` |
| CI on every push (2026-11-05): the JVM unit tests, ktlint, a compile of the instrumented tests, and the sync server's tests, on GitHub's runners; the web app's tests too since 2026-12-02. The emulator tests stay local. `gradle/actions` stays on v5, the last under MIT alone: v6 moves its caching into a proprietary component with terms of its own, which upgrading accepts | `.github/workflows/tests.yml` |
| MiSans in place of Nunito (2026-11-05), as xrnrule switched: the same three files xrnrule ships (Xiaomi's MiSans Latin, Regular, Semibold and Bold, used under the MiSans font licence: free for commercial use when the software notes that it uses MiSans, as `NOTICE.md`, the README and a comment in `res/font/xrn_misans.xml` do; the font files aren't covered by the GPL). Semibold is the family's bold and Bold its extra bold, the weights Nunito's Bold and ExtraBold had, so headings keep their weight. The screenshots are redrawn | `res/font/xrn_misans.xml`, `res/font/xrn_misans_*.ttf`; `xrnlook/XrnThemes.kt` (`XrnFonts`), `res/values/xrn_theme.xml`, `res/values/xrn_app_theme.xml`, `platform/gui/AndroidCanvas.kt`, `list/views/HeaderView.kt`, `xrnwelcome/WelcomeActivity.kt`; `src/androidTest/assets/views/` |
| The web app works and looks like the phone (2026-11-05), in xrnrule's look (its laptop page's greys, green and MiSans): the list as the phone's rows with as many days as the window holds (a laptop shows four or five weeks, gaps between weeks, month names), score and streak columns, the same day glyphs, the same lock after each name with the blocks in a menu behind it, the earned banner, the amber sync cloud, and the day as on the phone: a click does what "Tap on a day" says, a short hold opens the flick keys (a mouse that drags opens them at once; right-click leaves them open, arrows and Enter pick), and a click on a number day opens its sheet. The habit page is two columns of cards: score with ranges, a year's calendar you can tick, held and flicked like the list, best streaks, frequency by weekday. Light, dark and pure black, and the phone's settings that apply, are kept per browser. A write that can't go out is retried every 10 s, not as fast as it fails | `web/app.js`, `web/style.css`, `web/icons.js` (made by `tools/make_web_icons.py`), `web/fonts/` (MiSans Latin and Geist Mono for the wordmark, from xrnrule's desktop app; Geist Mono is SIL OFL 1.1, `GeistMono-OFL.txt`), `web/index.html`, `web/manifest.webmanifest`; `server/xrnloop-sync.py` (serves `.woff2` as `font/woff2`) |
| xrnrule's finish everywhere (2026-11-05). Bars seamless with the page, with round outlined buttons of one width, the last in line with the rows, and the list's title as a wordmark in Geist Mono Bold with the loop glyph beside it (`xrn_bar_mark`; SIL OFL 1.1, `web/fonts/GeistMono-OFL.txt`). Rows 16dp and cards 24dp with a 1dp edge, no shadows. Dialogs and popup menus are cards (`xrn_dialog`, `xrn_popup`; the vendored `TimePickerDialog` is clipped round in code, and `android:itemBackground` goes transparent or Loop's solid item colour covers the card). Forms keep their labels inside the box (`xrn_form_box`), settings are grouped cards (`xrnlook/XrnSettingsCards`). The light theme stops colouring the bar with the page's colour. |
| The words and the clock for how a block stands are xrnrule's (2026-11-05): "Ready to open · 30 min", "Open until 19:41" or "Open until Fri 00:30", "Open · 12 min of use left". The web app says the same. |
| About (2026-11-05) names xrnloop, with our icon and "Based on Loop Habit Tracker, GPLv3". Loop's credits stay. The rows that would send a user of this fork to Loop's author, store listing, translation site or privacy policy are gone, with their code since 2026-11-06, and Settings loses "Rate this app". |
| Upstream fix: a gap under a random row of the list (2026-11-05). The nav-bar inset was an item offset on the last row, offsets are cached per row, and the list loads bit by bit, so a row that was last for a moment kept 24dp under it (about 1 launch in 6). It's padding on the list now. |
| A note saved on its own kept the day as it was then (2026-11-05), on the phone and the web: sync may have changed the day while the sheet was open, and saving wrote the old value back over it. Since 2026-11-15 nothing saves a note (below), and a sheet only writes a value that was picked or typed. |
| A number day opens the same sheet as a yes/no day (2026-11-06), in place of Loop's number box, which named neither the habit nor the day: the amount and its unit, keys for the day's target, skip and clear, and Save, as on the web (it had the note too until 2026-11-15, a key for 0 and a text box until 2026-11-22: see its pad, below). An empty box means no amount, so Save leaves a skipped day skipped, on both, and doesn't turn an empty day into a 0. An amount keeps its third decimal (Loop's box showed two, and Save wrote that back). An amount nobody changed writes nothing, on both, so Save can't put back one that sync changed meanwhile. On the web, until 2026-11-10, Save or closing the sheet wrote back the amount it opened with, over one the phone entered meanwhile; an amount nobody typed now leaves the day as it is, and Save with nothing changed writes nothing. |
| Upstream fix: "completed today" is the day's share of a number habit's target (2026-11-06), as the list shows it: 70 a week is met by 10. It wanted the whole 70 in one day, so a weekly number habit stayed in the list under Hide completed, sorted as undone, still reminded you and stayed off on its widget. Reaching the share also gets the confetti now. |
| The day's target key enters the share rounded towards meeting it (2026-11-10): up for "at least", down for "at most", in the sheet, on the phone and the web (and on the flick, until its up key became + on 2026-11-15). 5 a week is 0.714285… a day; rounded to 714 it fell short, so the day never completed, its reminder still rang and xrnrule (which counts 715) didn't unlock. Also 4, 6, 12 and 20 a week and 10 or 100 a month. After a habit was edited (here or by sync), the list's flick entered the whole target as one day's. | `uhabits-core` `models/DayTarget.kt` (`dayTargetEntry`, `DayTargetTest`), `xrntap/NumberFlick.kt`, `xrnnote/NoteSheet.kt`, `list/views/HabitCardView.kt`, `web/loop.js`, `web/app.js` |
| The rest of the xrn look (2026-11-06). Every message goes through `XrnSnackbar`, and Loop's "Did you know?" hint uses the same banner (it was an indigo strip with its last line on the gesture bar). The selection bar is our bar too (`actionModeTheme`, `XrnActionMode`): its edit and colour icons were white on white in the light theme, its back and overflow icons at 60%, and it was grey in the black theme, which now takes the rest of the dark theme's colours. AppCompat's strip behind the status bar goes transparent. The snooze and widget pickers are cards (`BaseDialog`), the clock is one card with the dial on it, the calendar's Edit is readable, and text on a habit's colour turns dark at the luminance where that reads better. |
| A week in the habit list (2026-11-04): 7 days across a phone instead of Loop's 5. Each day is 38dp wide (Loop: 48dp) and the name keeps at least 140dp (Loop: 160dp); wider screens still get more days, as in Loop | `res/values/dimens.xml` (`checkmarkWidth`, `habitNameWidth`) |
| The sync password dialog (2026-11-02) was a framework `android.app.AlertDialog`: on HyperOS it came out as a narrow white box whose field was nearly invisible and didn't take focus. Now the app's Material dialog with a full-width `TextInputLayout`, a show/hide eye button and the keyboard up | `xrnsync/XrnSyncPreferences.kt` |
| Reminders crashed while building their notification (2026-10-16): the `PARENT_ACTIVITY` meta-data named `.activities.habits.list.ListHabitsActivity`, and Android resolves a leading dot in that string against the app id, which is ours, not Loop's package. Now fully qualified | `AndroidManifest.xml` |
| One `EntryRepository` / `HabitRepository` serves every habit, and their statements keep state between bind and step. Upstream reads and writes from one thread at a time; the provider's binder threads and the sync thread made a second one, which crashed the app when xrnrule woke it (a provider read during `onCreate`'s `recompute()`) and could cross two writes. Every repository method now takes the repository's lock, `SQLiteEntryList.loadRecords` its list's, and the provider waits for `onCreate` to finish | `uhabits-core/.../database/EntryRepository.kt`, `HabitRepository.kt`, `models/sqlite/SQLiteEntryList.kt`, `HabitsApplication.isComponentReady` |
| Upstream fix: "today" went stale when the process outlived midnight in the background (upstream only recomputes it at process start, or at midnight while the habit list is on screen), so the first column was really yesterday and a tick there landed on yesterday's date. Now every screen resume catches up, and so does every reminder before it asks whether the habit is done (2026-12-03): in a process the sync job kept alive since before the day began, it asked about yesterday | `xrnrule/TodayRefresher.kt`, `HabitsApplication.kt`, `uhabits-core/.../utils/MidnightTimer.kt` (`refreshIfDayChanged`, tested in `MidnightTimerTest`), `receivers/ReminderController.kt` (`onShowReminder`, tested in `ReminderControllerTest`) |
| Removed what nothing calls (2026-11-06), once xrnrule's source, its build on the phone, the laptop's installed app and the server's log all agreed: the provider's `query` and `watch`, `OpenHabitActivity`, and `/api/status` with the server's port of Loop's auto-checks, which only it used. The server's log shows the last successful call on 2026-10-19. The provider keeps `call("sync")` | `xrnrule/XrnruleProvider.kt`, `xrnrule/XrnruleContract.kt`, `AndroidManifest.xml`, `server/xrnloop-sync.py` |
| Dependencies nothing imports (2026-11-06): ktor, Jackson, Guava, OpenCSV and Apache Commons. ktor's Jackson client alone brought `kotlin-reflect`, whose own keep rules held some 27,000 methods in the app, more than Loop's own code. R8's optimiser and resource shrinking are on for release builds; NotoSans and a second FontAwesome, which only the JVM canvas uses, stay out of the APK. `-keep class org.isoron.**` stays: the manifest and `preferences.xml` name classes in plain strings R8 can't see | `uhabits-android/build.gradle.kts`, `uhabits-core/build.gradle.kts`, `gradle/libs.versions.toml` |
| Typing isn't lost on the way out (2026-11-06). Back or the toolbar's arrow on a changed habit form asks "Discard your changes?", and an unchanged form leaves at once: `EditHabitActivity` compares what Save would write with the form as it opened. The web's form asks too, on Cancel, on the browser's Back and on closing the tab. Leaving a number sheet any way but Save keeps an amount keyed in (on its pad, or with − and +), on the phone (`NoteSheet`) and the web (`numberSheet`); a box left blank leaves the day alone, since only Save or Clear empties one (`AmountPad.toKeep`). | `EditHabitActivity`, `xrnnote/NoteSheet`, `web/app.js` |
| Loop's outside links (2026-11-06): "Generate bug report" emailed Loop's author and Help & FAQ opened Loop's site, so both are gone from the list menu and Settings, with the code behind them (`onSendBugReport`, `BugReporter`, `ListHabitsModule`, `onViewFAQ`, `showFAQScreen`, `showSendEmailScreen`). A crash still writes its log to the phone (`AndroidBugReporter`). | `ListHabitsMenu`, `ListHabitsScreen`, `preferences.xml`, `ListHabitsBehavior`, `ListHabitsMenuBehavior` |
| Sync trouble on the web clears on the first good answer (2026-11-06): while sync is failing the poll isn't held open, so Retry shows its result at once rather than up to 25 s later. | `web/app.js` |
| Card content keeps off the edge (2026-11-06). Loop's 4dp of right padding left content 2dp from the rounded card's edge, so a chart's square corner poked past the curve and the longest streak's end date touched the border. Cards now have 8dp on the right, and Best streaks has 16dp, matching its left. | `values/styles.xml`, `layout/show_habit.xml` |
| The developer section's Sync server, Sync key and Encryption key boxes are gone (2026-11-06): nothing read them, and the first held Loop's address. | `xml/preferences.xml`, `values/constants.xml` |
| Import data's description no longer says "See FAQ for more information" (2026-11-06), as the FAQ link is gone. English only: the translations keep their line, so upstream's translation updates still merge. | `values/strings.xml` |
| A sync costs less (2026-11-06). Entries from the server go in with one transaction per habit (`EntryRepository.replaceAll`, `EntryList.addAll`), not two commits each, and a round that changed nothing leaves the snapshot file alone. Nothing inside that transaction takes another lock, so it can't deadlock with a thread waiting for the database while holding one | `xrnsync/XrnSync.kt`, `uhabits-core` `EntryRepository`, `EntryList`, `SQLiteEntryList` |
| An import is no longer one long transaction (2026-11-10). Android lends its one connection to the thread that began a transaction until it ends, and the import took the habit list's and the repositories' locks as it went, which every other thread holds while it waits for that connection: sync applying the server's changes, a tick or a screen loading a habit's days during an import deadlocked with it and could freeze the app. Each importer writes a habit's days in one go (`EntryList.addAll`), so an import stays quick, and sync holds off while one runs. A new habit's id is read in its insert's transaction: `last_insert_rowid()` is the connection's, and a day inserted by another thread in between gave the habit that row's id | `tasks/ImportDataTask.kt`, `ImportDataTaskFactory.kt`; `uhabits-core` `io/*Importer.kt`, `database/HabitRepository.kt` (`ImportWhileWritingTest`, `NewHabitIdTest`, with `OneConnection`, a database that lends its connection as Android's does) |
| The web app comes from the browser's cache when it can (2026-11-06): fonts are kept, everything else revalidates with an `ETag`, and woff2 isn't gzipped again on every request | `server/xrnloop-sync.py` |
| One command updates the server and the web app together (2026-11-11): `server/deploy.sh` tests the server, moves `xrnloop-sync.py` and `web/` in whole, restarts the service and waits for `/health`; the data is left alone. The server had been updated by copying the `.py` alone, so on 11 Nov it was still serving the web app of 6 Nov, without the three fixes of 10 Nov | `server/deploy.sh` |
| A day's notes are out of the app (2026-11-15), on the phone and the web, and kept: the yes/no flick's note key, the "opens the day's note" tap choice, the note box in the day's sheet and the number sheet, the web habit page's Notes card, and the dot that marked a noted day in the list, on the calendar and the history widget, with the drawable and strings only they used. The yes/no sheet stays where it's still the way in (the habit page's calendar, a reminder's edit); on the web, where the calendar has the flick keys too, it's gone. Every note stays in the database, in sync and on the server, and goes along with every write: a new value keeps the note the day has when it is written (`CreateRepetitionCommand` with no note given, `writeEntry` on the web), not one read when a sheet or the keys opened, so one sync brings in meanwhile isn't blanked. The phone's list no longer carries notes to its buttons at all. A web browser set to open the day's note ticks now and saves that, as the phone does | `uhabits-core` `commands/CreateRepetitionCommand.kt`, `ui/callbacks/DialogCallbacks.kt`, `list/ListHabitsBehavior.kt` (`onToggle` takes no note), `show/views/HistoryCard.kt` (`notesIndicators` empty), with `CreateRepetitionCommandTest`, `ListHabitsBehaviorTest`, `HistoryCardPresenterTest`; `xrnnote/NoteSheet.kt`, `res/layout/xrnnote_sheet.xml`, `xrntap/`, `list/views/` (`CheckmarkButtonView`, `NumberButtonView`, both panels, `HabitCardView`, `HabitCardListView`, `HabitCardListAdapter`), `utils/ViewExtensions.kt` (`drawNotesIndicator` gone); `web/app.js`, `web/style.css`, `web/icons.js`, `tools/make_web_icons.py`, `web/test/notes.test.mjs` |
| A step for number habits (2026-11-15): what the list's flick adds with + and takes off with − (and, since 2026-11-22, the number sheet's − and +), set per habit in its form ("Step for + and −", number habits only, from 0.001 to 100000, kept to the thousandth), on the phone and the web; a habit that never had one goes by 1. The sums are in Loop's thousandths, so a step of 0.25 or 0.1 doesn't drift. + on an empty or skipped day gives one step; − never goes below 0, so on an empty or skipped day it gives 0, the quick zero the old down key gave; both go from the day as stored when the key is picked, not as the keys showed it, so a tick from the phone in between isn't lost. A sum that would land on 0.003, which is how Loop stores a skip, moves one thousandth further. Reaching the day's share of the target with + celebrates once. The step is a column of its own (database version 26, `migrations/26.sql`, every habit 1), so a backup from here no longer imports into the store Loop, which reads up to 25; a store Loop's backup still comes in, with steps of 1. In sync it is the habit's `step`: the server keeps the stored one when a write leaves it out (xrnrule, or a phone or browser from before), gives 1 to a habit first written without one, and refuses one that isn't more than 0; a habit stored before comes back without it until it is next written, and every client reads that as 1. A phone whose snapshot is from before the step reads the feed once from the start, so a step set in the web app before it was updated comes down | `uhabits-core` `models/Step.kt` (`StepTest`), `models/Habit.kt`, `database/HabitRepository.kt`, `models/sqlite/SQLiteHabitList.kt`, `io/LoopDBImporter.kt`, `Constants.kt`, `assets/main/migrations/26.sql` (`Version26Test`, `MigrationTest`, `HabitRepositoryTest`, `ImportTest`), `list/ListHabitsBehavior.kt` (`onStep`, `ListHabitsBehaviorTest`); `xrntap/NumberFlick.kt`, `list/views/` (`NumberButtonView`, `NumberPanelView`, `HabitCardView`), `edit/EditHabitActivity.kt`, `res/layout/activity_edit_habit.xml`, `res/values/xrnstep_strings.xml`, `xrnsync/XrnSync.kt` (`HabitData.step`, `Snapshot.load`; `XrnSyncStepTest`, with `org.json` for the tests); `web/loop.js`, `web/app.js`, `web/style.css`, `web/test/step.test.mjs`, `web/test/loop.test.mjs`; `server/xrnloop-sync.py` (`HABIT_FIELDS`) |
| A habit's own notes are out of the app too (2026-11-15), on the phone and the web, and kept, as the day's notes were: the Notes card on the habit page and the Notes box in the habit's form, and on the web the notes under the habit's name and the form's Notes box. The list's search no longer finds a habit by its notes either, since nothing shows them. In Loop they are the habit's `description`; the column, sync (`HabitData.description`, the server's `HABIT_FIELDS`), backups, the CSV export and the importers stay as they were. Saving the form carries them, never blanks them: on the phone it saves the habit as stored when Save is pressed with only what the form sets on top (`HabitForm`), and on the web it takes them from the habit as stored then too (`formHabit`), not as the form opened, so notes the other side wrote meanwhile are neither put back nor lost. The card's view, layout, presenter and screenshot test are gone, and the instrumented tests no longer type in the box | `activities/habits/edit/HabitForm.kt` (`HabitFormTest`), `edit/EditHabitActivity.kt`, `res/layout/activity_edit_habit.xml`, `show/ShowHabitView.kt`, `res/layout/show_habit.xml` (`NotesCardView`, `show_habit_notes.xml` gone); `uhabits-core` `show/ShowHabit.kt` (`views/NotesCard.kt` gone), `models/HabitMatcher.kt` (`HabitMatcherTest`); `androidTest/.../acceptance/HabitsTest.kt`, `acceptance/steps/EditHabitSteps.kt` (`NotesCardViewTest` and its screenshots gone); `web/app.js`, `web/style.css`, `web/test/habit-notes.test.mjs` |
| Upstream fix: other apps could tick a habit (2026-11-18). Loop's `WidgetReceiver` was exported behind `android:permission="false"`, a name any app can declare and then hold; here a tick earns an unlock in xrnrule. It isn't exported now: the widgets and notifications reach it through this app's own PendingIntents. The Tasker plugin isn't exported either: `FireSettingReceiver` took Tasker's `FIRE_SETTING` from any app, with no permission, and Tasker isn't used here. Its code (`FireSettingReceiver`, `EditSettingActivity`) is kept, but Tasker and Locale can no longer reach it | `AndroidManifest.xml` (`WidgetReceiverExportTest`, `TaskerPluginExportTest`) |
| The family's tiles (2026-11-19): every xrn app shows its tile, not its name. On the phone the list's bar has our tile where the Geist Mono wordmark and loop glyph were (Geist Mono is out of the APK and the web app), About shows the tile without the name under it, and the welcome screen drops the name under the tile drawing itself. Where the app sends you to xrnrule, xrnrule's tile is the button: on each block in the sheet behind a habit's lock (in place of the open-in-new icon and "Unlocks in xrnrule"; the icon itself went from the app and `web/icons.js` on 2026-12-02) and on the welcome screen's xrnrule card. The lock after a habit's name stays: its shape says how the block stands. The plain launcher PNGs and the store icon were still Loop's blue circle (only the adaptive icon was ours); they are web/icon.svg now, and Loop's unused foreground and monochrome PNGs are gone | `res/drawable/xrnloop_tile.xml`, `res/drawable/xrnrule_tile.xml`, `xrnlook/XrnThemes.kt` (`showTile`), `list/ListHabitsRootView.kt`, `res/layout/about.xml`, `res/layout/xrnwelcome_page_hello.xml`, `xrnwelcome/WelcomeActivity.kt` (`Card.action`), `res/layout/xrnlink_sheet.xml`, `res/layout/xrnlink_row.xml`, `res/mipmap-*/ic_launcher.png`, `ic_launcher-web.png`; `web/app.js` (`tile`), `web/xrnrule.svg`, `web/xrnrule-16.svg` |
| Bold draws "@" on the phone (2026-11-19). MiSans Latin 4.007's static Bold draws an ampersand for "@"; dialog titles, the welcome screen's titles and the family's weight 800 now take Bold from Xiaomi's variable MiSans Latin at wght 630, the static Bold's weight, and the static file is gone (the web app routes "@" at 800 and 900 to the Semibold since 2026-11-17) | `res/font/xrn_misans_vf.ttf`, `res/font/xrn_misans_bold.xml`, `res/font/xrn_misans.xml`; `src/test/.../xrnlook/XrnFontsTest.kt` |
| The web app's bar, Settings and Review (2026-11-19). The bar is our tile, Habits and Review as tabs, then New (on the list), xrnrule's tile (in place of "Blocks") and a Settings button (in place of the "more" dots); the page labels and back links went, the tabs do that. Settings is a panel (from the bottom on a phone) with grouped rows: "Tap on a day" and the theme as segmented choices, today on the right as a switch, and the account with Sign out, each kept in `xrnloop.prefs` as before. The Review page is rebuilt, see "The web app" below | `web/app.js` (`topBar`, `settingsPanel`, `weekReview`, `blocksWeek`, `reviewView`), `web/style.css`; `web/test/review.test.mjs`, `web/test/settings.test.mjs` |
| Settings' About opens this app's own page (2026-11-21). `preferences.xml` named the app id in its `<intent>` (`com.xern.xrnloop`), so a build under another id, the debug build, opened the release app's About, which isn't exported, and crashed. The preference has a key now and `SettingsFragment` gives it an intent for its own `AboutActivity` | `res/xml/preferences.xml`, `activities/settings/SettingsFragment.kt`; `src/test/.../activities/settings/SettingsIntentsTest.kt` |
| The debug build installs beside the real app (2026-11-21): app id `com.xern.xrnloop.debug`, "xrnloop debug" on the launcher, version name `…-debug`, its own data. It stays out of xrnrule's link: its manifest drops the `HABITS` permission (declaring it under another key refuses the install), the request for it and the `<queries>` entry for xrnrule, and xrnrule only ever names `com.xern.xrnloop`. The instrumented tests follow the debug id | `uhabits-android/build.gradle.kts` (`applicationIdSuffix`), `src/debug/AndroidManifest.xml`, `src/debug/res/values/xrnloop.xml`; `build.sh`, `docs/TEST.md`, `androidTest/.../acceptance/steps/BackupSteps.kt`; `src/test/.../xrnrule/DebugBuildLinkTest.kt` |
| The family's new colours (2026-11-21): every xrn app has a colour of its own, picked so no two tiles are close. Ours is a darker streak green (`#037200`, was `#2B9348`) and xrnrule's tile, which this app shows, a warning orange (`#E86C05`, was `#E8590C`) with its keyhole painted orange, not cut out. The welcome screen's theme keeps the old green as its darker variant | `web/icon.svg`, `web/favicon.svg`, `web/xrnrule*.svg`, `res/drawable/xrnloop_icon_background.xml`, `res/drawable/xrnrule_tile.xml`, `res/values/xrn_theme.xml` (`xrn_tile`), `res/values/colors.xml`, the `ic_launcher.png` files |
| The number sheet has a pad of its own (2026-11-22), on the phone and the web, in place of a text box. To take the locale's separator, Loop's box set a `DigitsKeyListener`, which makes the field a text field, so the phone's keyboard came up with its letters and covered half the screen. Now the amount is large in the middle, its unit after it, between round − and + that go by the habit's step as the list's flick does (held, they repeat); an empty or skipped day shows a faint "–", never a "0" that reads as an amount. Under it a bar in the habit's colour towards the day's share of the target, with "/ 8" beside it in the habit's colour once that's met (for "at most": until it's passed, and the bar goes grey past it). Then the quick keys, one width each: the target (a flag and its figure), Skip and Clear, each saving at once as before, the one the day is set to filled in. The 0 key went: 0 is on the pad, and − on an empty day gives it, two taps either way. The pad is 1–9, the locale's separator, 0 and ⌫ (held, it empties the box), with a tick for each key and TalkBack labels; the first key replaces the amount the sheet opened with, as the box's selected text did, and only an amount gets in: one separator, three decimals, no more than an entry holds. Save is the habit's colour, its text white or dark by contrast. A keyboard types on the pad (on the web digits, "." or ",", Backspace, Delete to empty, ↑ and ↓ for + and −, Enter to save). What closing writes hasn't changed, and is `AmountPad`'s on both: an amount nobody changed writes nothing, Save with no amount empties the day and leaves a skip, and leaving any other way keeps an amount keyed in and never blanks a day. The yes/no sheet is as it was. A JVM test draws the sheet with Robolectric's native graphics (test only), so it can be looked at without a phone | `uhabits-core` `models/AmountPad.kt` (`AmountPad`, `dayProgress`, `meetsDayTarget`; `AmountPadTest`); `xrnnote/NoteSheet.kt`, `xrnnote/DayBar.kt`, `res/layout/xrnnote_number.xml`, `res/layout/xrnnote_sheet.xml`, `res/values/xrnnote_strings.xml`, `res/drawable/xrn_ic_flag.xml`, `res/drawable/xrn_ic_backspace.xml`; `src/test/.../xrnnote/NumberSheetTest.kt`, `NumberSheetShotsTest.kt` (`-Pshots=<dir>`), Robolectric in `gradle/libs.versions.toml` and `uhabits-android/build.gradle.kts`; `web/loop.js` (`AmountPad`), `web/app.js` (`numberSheet`, `holdable`), `web/style.css`, `web/icons.js`, `tools/make_web_icons.py`, `web/test/number-sheet.test.mjs`, `web/test/amount-pad.test.mjs`, `web/test/dom.mjs` |
| Habits that tick themselves (2026-11-24), on the server, so the phone, the web app and xrnrule all see the tick as one made by hand. With a rules file (`--auto`, by default `~/.config/xrnloop/auto.json`; none, and nothing runs), the server asks a personal hub (xrnhub's read-only `/api/v1`, with a read-only token) every two minutes whether the habit day already shows what a yes/no habit stands for: a weighing (`weight`), enough hours of timed events (`calendar`, 8 unless the rule says; overlaps count once, and only time that has passed unless the rule adds `"planned": true`), a transaction entered that day (`money`; not one a repeating bill made) anything done to an item of the home inventory (`inventory`), or enough steps (`steps`, since 2026-12-04: 10,000 unless the rule says `"steps": N`, the watch's or the phone's as the hub adds them up, from `/api/v1/health/steps`). A met day is ticked over "not entered" or "no", never over a tick or a skip, and a tick is never taken back. Only today is written, while it is today (since the same day's second version): an unmet day stays as it is, and a day that is over keeps what it says, whatever arrives later. The first version looked three days back; within its first half hour it turned four days marked "no" by hand into ticks. The one write to a finished day is its closing, for a rule that says `"missed": "no"`: the first round of a new day settles the day that just ended where nothing was entered ("no", or a tick if it was done in its last minutes), once: the database remembers the last day closed (`meta.auto_closed`), so a day cleared or changed by hand afterwards is never settled again. A write names the version it read, so a change made in the app meanwhile wins, and is stamped with the start of the habit day (or just past the entry it replaces), not the time of the round (since 2026-11-27): a hand entry for that day made on a phone that was offline arrives later with an earlier time, and still wins. The module docstring has the file's format | `server/xrnloop-sync.py` (`auto_round`, `auto_loop`), `server/test_xrnloop_sync.py` (`AutoTest`) |
| Settings → Sync with home server shows **Autostart** (HyperOS only, the one phone that says: On or Off) and **Battery** (Unrestricted or Restricted), each opening the page that changes it (2026-11-27). HyperOS turns Autostart off at every install, and with it off the boot receiver, the sync job and xrnrule's sync requests are refused without a word; Android's battery optimisation runs a seldom-opened app's jobs about once a day. Copied from xrnrule's `OemAutostart` and xrnimg's Battery row | `xrnsync/XrnBackground.kt` (`XrnBackgroundTest`), `xrnsync/XrnSyncPreferences.kt`, `res/xml/preferences.xml`, `res/values/xrnsync_strings.xml`, `AndroidManifest.xml` (`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`) |
| The 1st and the 15th of the month are marked in the day header (2026-11-24): a soft green marker behind the number, which turns green. Only the number is marked: the weekday above it keeps its colour (and today its brightness), and the column below is untouched. The same on the phone's list and in the web app's list and week review. | `uhabits-core` `MarkedDays.kt` (`isMarkedDay`, `MarkedDaysTest`), `HeaderView.kt`, `HeaderMarkedDaysTest` (draws the header; PNGs with `-Pshots=<dir>`); `web/loop.js` (`markedDay`), `web/app.js` (`listHeads`, `dayHeads`), `web/style.css` (`.mark`), `web/test/marked-days.test.mjs` |
| Renamed xrnloop (2026-11-30), install id included, as xrnwallet, xrnnotes and xrnphotos became xrnwal, xrnnote and xrnimg on 2026-11-21. The app id is `com.xern.xrnloop` (debug `com.xern.xrnloop.debug`), so it installed as a new app beside the old `com.xern.xrnloops`. The provider is `com.xern.xrnloop.provider` (it follows the app id) and xrnrule's broadcast `com.xern.xrnloop.action.LINKS_CHANGED`. The server is `xrnloop-sync` (`server/xrnloop-sync.py`, `~/xrnloop-sync`, port 5234, Funnel `/xrnloop`, rules in `~/.config/xrnloop/auto.json`). `server/deploy.sh` now writes the service's run script, publishes the path and checks `/health` through Funnel itself. Its first run moved the server over from `xrnloops-sync`, the old `/xrnloops` path stayed for the old app, and device tokens made for the service `xrnloops` still signed in, until 2026-12-01, when all three went: the server, the phone and the tokens had moved over. The web app moved what a browser kept under `xrnloops.` (settings, the phone's day, the account and unsent writes) to `xrnloop.` on its first load, until 2026-12-03, when every browser had loaded it since and the move came out; the password an older page kept (`xrnloops.auth`) keeps its name, so `boot()` still finds it, trades it for the cookie and deletes it | `uhabits-android/build.gradle.kts`, `res/values/xrnloop.xml`, `res/drawable/xrnloop_*.xml`, `xrnrule/XrnruleLinks.kt`; `server/xrnloop-sync.py` (`SERVICE`, `DeviceTokens`), `server/deploy.sh`, `server/test_deploy.py`, `server/test_xrnloop_sync.py`; `web/app.js` (`KEY_OLD_AUTH`), `web/test/old-keys.test.mjs`; `.github/workflows/tests.yml` |
| The web app's day starts at the clock's start hour on the mornings clocks move (2026-12-02). With "Extend the day past midnight" on, the phone (`computeToday`) and the server (`auto_round`) start a habit day at 03:00 on the wall clock; the web app took three hours of real time off the moment, so on the morning clocks go forward it showed yesterday as today until 04:00, and a tick in that hour landed on a day already over, and on the morning they go back it moved on at 02:00. It reads the hour on the clock now, as the other two do | `web/loop.js` (`todayNum`), `web/test/today.test.mjs` |
| Upstream fix: a reminder between midnight and the day's start belonged to the next day (2026-12-03). `ReminderScheduler.scheduleAtTime` stamped a reminder with its calendar date and ignored "Extend the day past midnight", so a 01:00 reminder on Saturday was checked against Saturday's weekday, and its ✓ ticked Saturday, a habit day that hadn't started, while Friday stayed open. It takes the habit day now, as the list's first column does: that reminder is Friday's, for its weekdays too | `uhabits-core/.../reminders/ReminderScheduler.kt` (tested in `ReminderSchedulerTest`), `inject/HabitsApplicationComponent.kt` |
| AGP 8.13.2 and Gradle 8.14.8 (2026-12-04), ahead of upstream's 8.9.2 and 8.11.1. Upstream builds with Kotlin 2.3.20, which the R8 in AGP 8.9.2 can't read: every release build printed 1,532 "error when parsing kotlin metadata" warnings. AGP 8.13's R8 reads it, and still runs on JDK 17 and Gradle 8. AGP 9 and Gradle 9 wait for upstream. The newer lint flagged three spots in upstream's code, marked where they're right as they are (`notify()` without the notification permission is dropped, not thrown; closing the shade runs only below Android 12), and the Malayalam "Version" lacked its number | `gradle/libs.versions.toml`, `gradle/wrapper/`, `gradlew`, `gradlew.bat`; `notifications/AndroidNotificationTray.kt`, `receivers/ReminderController.kt`, `res/values-ml-rIN/strings.xml` |

## The contract

xrnrule works out what's done from the sync server's entries with its own port of Loop's rules
(`domain/.../LoopRules.kt`), and reads nothing from this app but the signals below. "Done" there
means the user really did it that day:

- Yes/no habit: a manual check only. Loop's auto-filled checks and skips don't count.
- "At least" numerical habit: the day's share of the target was reached, as the list shows it:
  70 a week is met by 10 today. A skip, or a target of 0, is never done.
- "At most" habit: never done, because Loop never counts it as completed.

`xrnrule/XrnruleContract.kt` is mirrored by xrnrule's
`../xrnrule/app/.../loop/LoopHabits.kt` (`LoopContract`). Change both together.

- **Push:** broadcast `com.xern.xrnrule.action.HABITS_CHANGED` to `com.xern.xrnrule` after every
  command, which covers ticks from the list, the history card, widgets and notifications. It
  carries no data; xrnrule asks for a sync, then reads the server.
- **Sync first:** `ContentResolver.call(content://com.xern.xrnloop.provider, "sync", …)` runs a
  sync with the home server and waits up to 5 s, then returns `configured` and `synced`
  booleans. Android doesn't apply the provider's permissions to `call`, so it checks the
  calling app itself.
- **Links (the other way):** xrnrule answers `content://com.xern.xrnrule.links/links` with one
  row per habit item of every enabled habit block: `habit_uuid, block_id, block_name, targets,
  unlock_minutes, state, open_until, habit_done, self_paced, use_left_ms`. `state` is `locked`,
  `ready` (earned, not yet opened) or `open` (`open_until` is then the wall-clock ms it closes).
  With `self_paced` = 1 an unlock is so much use rather than time and ends when it's used up or
  at midnight: `open_until` is 0, and an open one's `use_left_ms` says what's left. It broadcasts
  `com.xern.xrnloop.action.LINKS_CHANGED` to us whenever a row would change, with no data; we
  read again. `xrnrule://open?block=<block_id>` (a `VIEW` intent for `com.xern.xrnrule`) opens
  xrnrule on that block; an id it doesn't know opens its Blocks tab.
  `xrnrule/XrnruleLinks.kt` (`XrnruleLinksContract`) mirrors xrnrule's
  `../xrnrule/app/.../loop/LoopLinks.kt` (`LinksContract`). Change both together.
- **Guard:** both apps declare the signature permission `com.xern.xrnrule.permission.HABITS`. Only
  apps signed with the same key can ask for a sync, read the links, or send either signal.

## Sync and the web app

`server/xrnloop-sync.py` keeps every user's habits in one SQLite file. A record is a habit (by
uuid) or an entry (habit + day), each with its writer's wall-clock `mtime`, and the last write
wins per record. Every accepted write takes the next `seq`, so a client asks for "everything
after the seq I last saw" (`GET /api/changes?since=N`, `&wait=S` to long-poll) and sends its
own (`POST /api/changes`); xrnrule reads the same feed. The phone also sends the hour its day
starts (`dayStartHour`, from "Extend the day past midnight"), and the feed passes it on, so the
web app's "today" and xrnrule's follow the phone's day. It serves `web/` at its root: a font is
kept by the browser, anything else is asked after with its `ETag`, so a deploy shows at once and
a repeat visit costs a few 304s instead of every file. The data is never cached. On the home server it runs at `<server>/xrnloop` (port 5234 behind Tailscale Funnel),
with the htpasswd file the xrn sync servers share (`~/.config/xrn-sync/users`). Ten wrong
passwords from one address within 15 minutes get 429 until they age out (an IPv6 address counts
as its /64, or its owner had a new one for every guess). A password being checked holds one of
the ten places until bcrypt has settled it, so guesses sent all at once can't get past the ten
(until 2026-11-10 they were counted after the check, and every guess in flight got through); one
that finds no place left waits for the checks in flight rather than getting 429. A right login
clears only the mistakes made under its own name from its address, and a password the server
already found right (its auth cache, which the phone hits on every sync) clears nothing, as a
cookie never did (until 2026-11-18 any right login wiped the address's count, so a guesser behind
the phone's address never ran out).

The phone sends its password (Basic auth) with every request. The web app trades it once for a
cookie (`POST /api/session`; `DELETE` signs out) and keeps nothing but a "signed in" hint in
localStorage: the cookie is HttpOnly, so no script on the host (it also serves the calendar,
XrnTube and xrnrule's status page) can read it, and it counts only with the `X-Xrn-Client`
header, which another site can't send. It lasts 30 days and is signed with `session.key`, made
next to the users file, which xrnrule-sync shares, so one sign-in covers both pages; a new
password ends every session. Signing out ends that one cookie on every server that takes it
(since 2026-11-18): its SHA-256 goes on `signed-out.json` beside `session.key`, which xrnhub,
xrnrule-sync and xrnins also write to (under an flock on `signed-out.json.lock`) and refuse.
A device may sign in with a device token instead of the password (since 2026-11-26):
`Authorization: Bearer xrndev_<id>_<secret>`, a login of its own that the server's owner makes
for one device and the services it uses, and revokes on its own. The tokens are in
`device-tokens.json` beside the users file, as a SHA-256 of each secret, read again whenever it
changes; a token for other services only gets 403, a wrong one counts as a wrong password, and
none can be traded for the web app's cookie. When each was last used goes to
`device-seen/xrnloop.json` beside it, at most every 10 minutes.
Every answer carries `X-Frame-Options: DENY`, `nosniff`,
`no-referrer` and a CSP that runs only the web app's own files (index.html's inline script by
hash, worked out at start), and gzip bodies are unpacked only up to the 32 MB limit.

The phone side (`xrnsync/XrnSync.kt`) finds local changes by diffing the habit list against
`files/xrnsync-snapshot.json`, what the server last agreed to. That also catches backup
imports, which bypass `CommandRunner`. It then:

- pushes local changes stamped with when they were made, noted as each command finishes
  (`xrnsync/XrnSyncEdits.kt`, `files/xrnsync-edits.txt`, kept until the server has them), and
  past the record each replaces, so a slow phone clock can't lose a tick while a tick made
  offline still loses to a later change made elsewhere. What an import brings in is stamped
  older than anything the server has: it fills gaps and replaces nothing. Until 2026-11-10 a
  change carried the time it was sent, so an offline tick or an old backup beat newer edits;
- pulls and applies remote ones directly on its one sync thread, then announces them as
  `XrnSync.SyncedFromServer`, so lists, widgets and xrnrule refresh without triggering
  another sync;
- leaves alone any record changed here since the round began (it goes out next time).

A round is built to survive what actually goes wrong (2026-11-05, each staged on an emulator
against the real server):

- A pull comes in pages by `seq`, so an entry can arrive before its habit. It waits, and the
  saved cursor stays behind it, so a stop halfway doesn't lose it.
- A habit that comes back after its deletion was agreed (an edit made offline in a browser,
  after the habit was deleted elsewhere) has its days behind the cursor too, and the phone
  dropped them with the habit: the feed is read again from the start. Until 2026-11-11 only a
  deletion the server had refused did that, and such a habit came back with no history here.
- The snapshot belongs to one server and account. Another one starts over as after a restore
  (below), not "you deleted everything". A habit the snapshot has and the database doesn't is a deletion only if
  it was deleted here: noted as it happens (`XrnSyncEdits`), or once in this process's database.
  Otherwise the database was lost or replaced (a restored phone, a new empty one): it isn't
  tombstoned, and the feed is read from the start, so it comes back down. Until 2026-11-10 the
  test was "an empty database under a full snapshot", so deleting your last habits brought them
  back, and a habit made in a new database before its first sync deleted all the others;
- A server restored from a backup gets a new epoch; every client starts over from `since=0`.
  The phone sends everything again, each record with the stamp it was agreed with (or, changed
  here since, when it changed) and every deletion it knows of (the snapshot keeps them), so the
  restored server's older copies lose and deleted habits stay deleted. A write carries the epoch
  and how far its writer read (`epoch`, `since`; the phone and the web app): one from a history
  the server no longer has gets 409 and isn't taken, since taking it would move `seq` past what
  clients have read and hide the restore from all of them. Until 2026-11-10 starting over pushed
  a blank snapshot with `ifAbsent`, so the server's older copy beat newer phone edits and
  deleted habits came back; an unreadable snapshot did the same.
- A push of a new order only is stamped just past the record's own `mtime`, so reordering on the
  phone can't undo a rename made on the web.
- Recompute, resort and the announcement run even if the round failed partway, and a remote
  change to today's entry, or a deletion, clears that habit's notification.

Remote positions are ignored: Loop keeps positions dense, and the phone's order is pushed.
A first sync, or one whose snapshot is unreadable, sends what has no known age so that it only
fills gaps; a change noted here keeps its stamp. A sync runs after any command (3 s later, and a
one-off `XrnSyncJob` 5 s later in case Android ends the process first, which leaving the app
right after a tick can do), when the app comes to the front, when xrnrule asks
(`call("sync")`), about every half hour in the background (`XrnSyncJob`, a JobScheduler job
that needs a network, so widgets and the list catch up with the web app), and right before a
reminder shows (`XrnSync.beforeReminder`, up to 8 s), so a habit ticked in the web app doesn't
ring. While one of the app's screens is open, a long-poll (`XrnSync.waitForChange`) brings in
ticks from the web app as they happen. After a failed poll it stays away from the server
(2026-11-03): 15 s doubling to 5 minutes when the server can't be reached, 15 minutes after a
429, and 30 minutes after a wrong password, cut short as soon as the sync settings change. It
used to retry only after failures quicker than 2 s, and the server holds a wrong-password answer
for 2 s, so a phone with an old password sent 246 requests in 12 minutes. The web app's live
updates back off from 5 s to a minute the same way.

### Where a tick came from (`auto`)

Since 2026-12-04 an entry the server's own rules wrote (see "Habits that tick themselves" in the
table above) says so, and the list on the phone and in the web app marks its day with a small bolt.
It is one more field of an entry, never a new value: an automatic tick is still `YES_MANUAL` (2),
and an automatic close still `NO` (0), so everything that counts ticks counts it as before.

- **In the feed** (`GET /api/changes`, and the rejected rows of `POST /api/changes`): an entry
  whose current value a rule wrote carries `"auto": "<source>"`, the rule's `from`: `weight`,
  `calendar`, `money`, `inventory` or `steps`. Every other entry leaves the key out.

      {"habit": "…", "date": "2026-12-04", "value": 2, "notes": "", "mtime": …, "seq": 812, "auto": "weight"}

- **Clients never set it.** One sent in a write is ignored. A write that changes the entry's value
  or notes (a tick, an untick, an amount, from any device) clears it, so the mark only ever means
  "the server wrote what this day says now". A write that leaves value and notes as they are (a
  phone sending everything again after a server restore, a newer stamp) keeps it.
- **In the database** (for readers of the file, such as xrnhub's Today page): `entries.auto`,
  `TEXT NOT NULL DEFAULT ''`, the source or `''`. The server adds the column to an older file when
  it opens it; a reader that may meet a file from before should look for the column
  (`PRAGMA table_info(entries)`) and read `''` without it.
- **Older apps ignore it:** the phone parses entries with `org.json` and reads only the keys it
  knows, the web app likewise, and xrnrule's `HabitServer` decodes with `ignoreUnknownKeys`.
  Before 2026-12-04 the phone and the web app showed an automatic tick like any other.

The phone keeps the marks it has been sent in `files/xrnsync-auto.json` (habit uuid and day → the
source and the value it was sent with), apart from Loop's database, so the mark needs no change to
Loop's tables or backups; a day whose value has changed here since shows no bolt.

### The web app

`web/` is the phone's list and habit page for a browser, with no build step. `loop.js` holds
Loop's rules; `app.js` draws the screens the way the phone's xrn code does, so each piece names
its phone counterpart in a comment: the day glyphs are Loop's Font Awesome shapes (`icons.js`),
the colours are Loop's palettes as `xrnlook/XrnThemes.kt` sets them, a day's input is
`xrntap/` (tap setting, 170 ms hold, the four-way keys, `CheckmarkFlick` and `NumberFlick`'s
choices), its sheet is `xrnnote/NoteSheet.kt`, and the banner and sync cloud follow
`XrnruleBanner` and `XrnSyncTrouble`, and the lock and its menu `XrnruleLinkBadge` and
`XrnruleLinkSheet`. The locks come from xrnrule-sync's shared state
(`/xrnrule/state`, same login, long-polled with `If-None-Match`), worked out as xrnrule's
`LoopLinks.rows` does, since the phone's links provider isn't reachable from a browser. The
Settings panel (tap, today's side, theme) is kept in localStorage per browser; a small inline
script in `index.html` sets the theme before the first paint.

The web app's **Review** page (`#/review`, `#/review/<weeks back>`; ‹ › and the arrow keys go a
week back and forth) shows a week, Monday to Sunday. At the top: the share of habit-days done
(a skip counts neither way; days before a habit's first entry and days still to come aren't
counted) with its change from the week before, the perfect days, the best and worst habit and
the longest streak running at the week's end. Then the habits × the week as blocks in each
habit's colour (done, done by the goal, skipped, not done, not entered; done days next to each
other join into one band, an amount shows in its day), each habit's share and streak, and each
day's share of the habits done. Then xrnrule's side, under its tile, from xrnrule-sync's event
log on the same server (`/xrnrule/events`, same login): blocked, unlocked, earned and bought,
each against the same days of the week before; blocked on the phone and on the laptop and
unlocked per day, in the habits' columns; the most blocked apps and sites and the unlock time
by block. `weekReview` and `blocksWeek` work the figures out (`web/test/review.test.mjs`).

```fish
python3 -m unittest server/test_xrnloop_sync.py     # the store + HTTP
python3 -m unittest server/test_deploy.py           # deploy.sh, against a made-up phone
```

## Build and install

```fish
JAVA_HOME=/usr/lib/jvm/java-17-openjdk ./gradlew :uhabits-android:assembleRelease
adb install -r uhabits-android/build/outputs/apk/release/uhabits-android-release.apk
```

Needs JDK 17 and SDK platform 36. Both apps must be signed with the **same key**. With different keys, the
second install fails with `INSTALL_FAILED_DUPLICATE_PERMISSION`. To use a key that doesn't depend
on this machine, both builds read `../xrn-signing.properties` when it exists (`storeFile`,
`storePassword`, `keyAlias`, `keyPassword`; `storeFile` relative to that file's folder).

The debug build (`assembleDebug`, `apk/debug/uhabits-android-debug.apk`) is another app since
2026-11-21: `com.xern.xrnloop.debug`, "xrnloop debug" on the launcher, version `…-debug`, with
its own habits and settings, so it installs beside the real one and never touches it. It stays out
of xrnrule's link (`src/debug/AndroidManifest.xml` takes out the `HABITS` permission and the view
of xrnrule; xrnrule only talks to `com.xern.xrnloop`), so it installs whatever key signed it, and
like any fresh install it has no server address and doesn't sync until someone signs in. The
instrumented tests run against it (`com.xern.xrnloop.debug.test`).

## Moving your habits over from the store Loop

1. In the store Loop: Settings → **Export full backup**.
2. In xrnloop: Settings → **Import data**, and pick that file.
3. Once you've checked everything came across, uninstall the store Loop (or keep it; the two
   apps don't interfere).

Then, in xrnrule, edit a block, turn on **Linked habit** and tap **Choose a habit**.

## Before 2026-11-30

Until 2026-11-30 this app was xrnloops, `com.xern.xrnloops`: another app id, so the new one
installed beside the old one and got its habits back from the server and a backup.

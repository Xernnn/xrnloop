/*
 * Copyright (C) 2026 the xrnrule authors
 *
 * This file is part of Loop Habit Tracker.
 *
 * Loop Habit Tracker is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by the
 * Free Software Foundation, either version 3 of the License, or (at your
 * option) any later version.
 *
 * Loop Habit Tracker is distributed in the hope that it will be useful, but
 * WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY
 * or FITNESS FOR A PARTICULAR PURPOSE. See the GNU General Public License for
 * more details.
 *
 * You should have received a copy of the GNU General Public License along
 * with this program. If not, see <http://www.gnu.org/licenses/>.
 */
package org.isoron.uhabits.xrnsync

import android.app.NotificationManager
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Looper
import androidx.core.content.edit
import org.isoron.platform.time.LocalDate
import org.isoron.platform.time.getToday
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.activities.habits.list.ListHabitsActivity
import org.isoron.uhabits.core.commands.CreateRepetitionCommand
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.Reminder
import org.isoron.uhabits.core.models.WeekdayList
import org.isoron.uhabits.receivers.ReminderReceiver
import org.isoron.uhabits.xrnrule.XrnruleContract
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowSystemClock
import org.robolectric.util.ReflectionHelpers
import java.time.Duration

/** xrnloop: what one tick costs, in the whole app against a made-up server that keeps a feed. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = HabitsApplication::class)
class XrnSyncTickTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication
    private val component get() = app.component
    private val day = LocalDate(2026, 12, 20)

    // The server: what it was asked, and its entries by the version each was written at.
    private val lock = Object()
    private val asked = mutableListOf<String>()
    private val pushes = mutableListOf<JSONObject>()
    private val feed = mutableListOf<JSONObject>()
    private var pullsFail = false
    private var stopped = false

    private val http = TinyHttp(atOnce = true) { path, headers ->
        val body = headers["body"]
        when {
            !path.endsWith("/api/changes") -> 404 to null
            body != null -> 200 to pushed(JSONObject(body)).toString().toByteArray()
            else -> pulled(headers["?"]!!)?.let { 200 to it.toString().toByteArray() } ?: (500 to null)
        }
    }

    private fun pushed(body: JSONObject): JSONObject = synchronized(lock) {
        asked += "push"
        pushes += body
        for (e in body.getJSONArray("entries").objects()) feed += e.put("seq", feed.size + 1)
        lock.notifyAll()
        answer(emptyList()).put("accepted", none()).put("rejected", none())
    }

    private fun pulled(query: String): JSONObject? = synchronized(lock) {
        val since = Regex("since=(\\d+)").find(query)!!.groupValues[1].toInt()
        val held = "wait=" in query
        asked += if (held) "poll" else "pull"
        if (!held && pullsFail) return null
        while (held && feed.size <= since && !stopped) lock.wait()
        answer(feed.drop(since))
    }

    private fun none() = JSONObject().put("habits", JSONArray()).put("entries", JSONArray())

    private fun answer(entries: List<JSONObject>) = JSONObject().put("seq", feed.size).put("epoch", 1).put("more", false)
        .put("habits", JSONArray()).put("entries", JSONArray(entries))

    private lateinit var walk: Habit
    private val sync get() = XrnSync.instance!!

    @Before
    fun aHabitTheServerKnows() {
        component.habitList.add(
            component.modelFactory.buildHabit().apply {
                uuid = "walk"
                name = "Walk"
            }
        )
        walk = component.habitList.getByUUID("walk")!!
        app.getSharedPreferences(XrnSyncSettings.FILE, Context.MODE_PRIVATE).edit(commit = true) {
            putString(XrnSyncSettings.KEY_URL, "http://127.0.0.1:${http.port}/xrnloop")
            putString(XrnSyncSettings.KEY_USER, "alex")
            putString(XrnSyncSettings.KEY_PASSWORD, "pw")
        }
        assertTrue(sync.syncBlocking(10_000))
    }

    @After
    fun stop() {
        synchronized(lock) {
            stopped = true
            lock.notifyAll()
        }
        http.stop()
    }

    private fun jobOfAChange() =
        app.getSystemService(JobScheduler::class.java).allPendingJobs.singleOrNull { !it.isPeriodic }

    private fun tick(value: Int) {
        component.commandRunner.run(CreateRepetitionCommand(component.habitList, walk, day, value))
        val end = System.currentTimeMillis() + 10_000
        while (jobOfAChange() == null) {
            assertTrue("no job was left for the tick", System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(10)
        }
    }

    /** What the server is asked until it has been left alone for a second and a half, [first] among it. */
    private fun askedUntilQuiet(first: String? = null): List<String> {
        val end = System.currentTimeMillis() + 20_000
        var last = 0
        var since = System.currentTimeMillis()
        while (System.currentTimeMillis() - since < 1_500 || synchronized(lock) { first != null && first !in asked }) {
            assertTrue("no $first came", System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(10)
            val now = synchronized(lock) { asked.size }
            if (now != last) since = System.currentTimeMillis()
            last = now
        }
        return synchronized(lock) { asked.toList().also { asked.clear() } }
    }

    /** Runs the job a change leaves with Android, as Android does some seconds later. */
    private fun runTheJobOfAChange() = run(jobOfAChange()!!)

    private fun run(job: JobInfo) {
        val service = Robolectric.buildService(XrnSyncJob::class.java).create().get().apply { onBind(Intent()) }
        val params = Shadow.newInstanceOf(JobParameters::class.java)
        ReflectionHelpers.setField(params, "jobId", job.id)
        service.onStartJob(params)
    }

    private fun snapshotsWritten(): Int {
        val kept: Any = ReflectionHelpers.getField(sync, "snapshots")
        return ReflectionHelpers.getField<Snapshot>(kept, "kept").serialisations
    }

    @Test
    fun aTickIsOneRound_withTheListOpenAndTheJobAfterIt() {
        val list = Robolectric.buildActivity(ListHabitsActivity::class.java).setup()
        askedUntilQuiet("poll")
        val written = snapshotsWritten()
        tick(Entry.YES_MANUAL)
        val asked = askedUntilQuiet("push").toMutableList()
        runTheJobOfAChange()
        asked += askedUntilQuiet()
        // The poll was answered by the tick itself, so it is asked once more.
        assertEquals(mapOf("push" to 1, "pull" to 1, "poll" to 1), asked.groupingBy { it }.eachCount())
        assertEquals("the snapshot, with years of days in it", 1, snapshotsWritten() - written)

        // One from the web app still comes in at once.
        synchronized(lock) {
            feed += JSONObject().put("habit", "walk").put("date", "2026-12-20").put("value", Entry.SKIP)
                .put("notes", "").put("mtime", System.currentTimeMillis() + 60_000).put("seq", feed.size + 1)
            lock.notifyAll()
        }
        assertEquals(mapOf("pull" to 1, "poll" to 1), askedUntilQuiet("pull").groupingBy { it }.eachCount())
        assertEquals(Entry.SKIP, walk.originalEntries.get(day).value)
        list.pause().stop().destroy()
    }

    @Test
    fun theJobSendsATickTheAppDidNotGetTo() {
        tick(Entry.YES_MANUAL)
        synchronized(lock) { asked.clear() }
        runTheJobOfAChange()
        val end = System.currentTimeMillis() + 2_000 // before the app's own round, 3 s after the tick
        while (synchronized(lock) { "push" !in asked }) {
            assertTrue("the job sent nothing", System.currentTimeMillis() < end)
            Thread.sleep(10)
        }
    }

    @Test
    fun aRoundCutShortAfterItsPushSendsItAgainWithTheSameStamp() {
        synchronized(lock) {
            pushes.clear()
            pullsFail = true
        }
        tick(Entry.YES_MANUAL)
        assertFalse(sync.syncBlocking(10_000))
        synchronized(lock) { pullsFail = false }
        assertTrue(sync.syncBlocking(10_000))
        assertTrue(sync.syncBlocking(10_000))
        val sent = synchronized(lock) { pushes.map { it.getJSONArray("entries").getJSONObject(0) } }
        assertEquals("the first, the next, and none once that is saved", 2, sent.size)
        assertEquals(1, sent.map { it.getLong("mtime") to it.getInt("value") }.toSet().size)
        assertEquals(Entry.YES_MANUAL, walk.originalEntries.get(day).value)
    }

    private fun waitUntil(what: String, met: () -> Boolean) {
        val end = System.currentTimeMillis() + 10_000
        while (!met()) {
            assertTrue(what, System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(10)
        }
    }

    @Test
    fun aJobThatStartsTheAppIsOneRound() {
        synchronized(lock) { asked.clear() }
        // The app as its process starts: its own round is due two seconds later.
        XrnSync(app, component.habitList, component.modelFactory, component.commandRunner, component.preferences, component.notificationTray)
            .start(app)
        run(app.getSystemService(JobScheduler::class.java).allPendingJobs.single { it.isPeriodic })
        Thread.sleep(2_500)
        assertEquals(listOf("pull"), askedUntilQuiet("pull"))
    }

    @Test
    fun theRoundXrnruleAsksForAfterATickIsTheOnlyOne() {
        askedUntilQuiet()
        shadowOf(app).grantPermissions(XrnruleContract.PERMISSION)
        tick(Entry.YES_MANUAL)
        xrnruleAsks()
        Thread.sleep(3_000) // the app's own round, 3 s after the tick
        assertEquals(listOf("push", "pull"), askedUntilQuiet("push"))
    }

    private fun xrnruleAsks() {
        val answer = app.contentResolver.call(Uri.parse("content://${app.packageName}.provider"), XrnruleContract.METHOD_SYNC, null, null)!!
        assertTrue(answer.getBoolean(XrnruleContract.KEY_SYNCED))
    }

    @Test
    fun xrnruleHearingOfWhatARoundBroughtInNeedsNoOtherButAskedAgainGetsOne() {
        shadowOf(app).grantPermissions(XrnruleContract.PERMISSION)
        askedUntilQuiet()
        synchronized(lock) {
            feed += JSONObject().put("habit", "walk").put("date", day.toCSVString()).put("value", Entry.YES_MANUAL)
                .put("notes", "").put("mtime", 1L).put("seq", 1)
        }
        assertTrue(sync.syncBlocking(10_000))
        shadowOf(Looper.getMainLooper()).idle()
        xrnruleAsks()
        assertEquals(listOf("pull"), askedUntilQuiet("pull"))
        xrnruleAsks() // someone looks whether the laptop's tick is here yet
        assertEquals(listOf("pull"), askedUntilQuiet("pull"))
    }

    @Test
    fun theRemindersOfOneMinuteShareARound() {
        askedUntilQuiet()
        ShadowSystemClock.advanceBy(Duration.ofSeconds(11)) // the round of the test's own start is no longer news
        val ids = (1..3).map { n ->
            component.habitList.add(component.modelFactory.buildHabit().apply { name = "Habit $n" })
            component.habitList.last().id
        }
        // Robolectric hands nothing to a receiver that only the manifest names.
        val ringing = IntentFilter(ReminderReceiver.ACTION_SHOW_REMINDER).apply { addDataScheme("content") }
        app.registerReceiver(ReminderReceiver(), ringing, Context.RECEIVER_NOT_EXPORTED)
        for (id in ids) {
            app.sendBroadcast(Intent(ReminderReceiver.ACTION_SHOW_REMINDER, Uri.parse("content://org.isoron.uhabits/habit/$id")))
        }
        assertEquals(1, askedUntilQuiet("pull").count { it == "pull" })
    }

    @Test
    fun aReminderStaysWhileARuleRaisesAnAmountThatIsNotEnough() {
        val today = getToday()
        component.habitList.add(
            component.modelFactory.buildHabit().apply {
                uuid = "cards"
                name = "Cards"
                type = HabitType.NUMERICAL
                targetValue = 30.0
                reminder = Reminder(20, 0, WeekdayList.EVERY_DAY)
            }
        )
        val cards = component.habitList.getByUUID("cards")!!
        assertTrue(sync.syncBlocking(10_000))
        val notices = shadowOf(app.getSystemService(NotificationManager::class.java))

        fun fromTheServer(amount: Int, auto: Boolean) {
            synchronized(lock) {
                feed += JSONObject().put("habit", "cards").put("date", today.toCSVString()).put("value", amount * 1000)
                    .put("notes", "").put("mtime", 1L + feed.size).put("seq", feed.size + 1)
                    .apply { if (auto) put("auto", "cards") }
            }
            assertTrue(sync.syncBlocking(10_000))
            shadowOf(Looper.getMainLooper()).idle()
            assertEquals(amount * 1000, cards.originalEntries.get(today).value)
        }

        fun ring() {
            component.notificationTray.show(cards, today, System.currentTimeMillis())
            waitUntil("no reminder") { notices.size() == 1 }
        }
        ring()
        fromTheServer(12, auto = true)
        assertEquals("12 of 30: it still asks", 1, notices.size())
        fromTheServer(30, auto = true)
        waitUntil("done, and still asking") { notices.size() == 0 }

        fromTheServer(5, auto = false)
        ring()
        fromTheServer(6, auto = false)
        waitUntil("answered in the web app, and still asking") { notices.size() == 0 }
    }
}

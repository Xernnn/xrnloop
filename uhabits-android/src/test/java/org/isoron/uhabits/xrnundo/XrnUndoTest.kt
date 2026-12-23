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

package org.isoron.uhabits.xrnundo

import android.app.Activity
import android.content.ContentUris
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.Spinner
import android.widget.TextView
import androidx.core.content.edit
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.activities.common.dialogs.HistoryEditorDialog
import org.isoron.uhabits.activities.habits.list.ListHabitsActivity
import org.isoron.uhabits.activities.habits.show.ShowHabitActivity
import org.isoron.uhabits.core.commands.CreateRepetitionCommand
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.xrnsync.TinyHttp
import org.isoron.uhabits.xrnsync.XrnSync
import org.isoron.uhabits.xrnsync.XrnSyncSettings
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.time.Duration

/** xrnloop: Undo at the bottom after a change to a day, in the whole app ([XrnUndo]). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = HabitsApplication::class)
class XrnUndoTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication
    private val component get() = app.component
    private val day = LocalDate(2026, 12, 20)

    /** What the made-up server's feed holds when it is read. */
    @Volatile
    private var feed = ""
    private val http = TinyHttp { path, _ ->
        val page = """{"seq": 5, "more": false, "habits": [], "entries": [$feed], "epoch": 1,
            "accepted": {"habits": [], "entries": []}, "rejected": {"habits": [], "entries": []}}"""
        200 to if (path.endsWith("/health")) null else page.toByteArray()
    }

    @After
    fun stop() {
        http.stop()
        // One notice at a time in the whole process: the next test's waits for this one's to go.
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofSeconds(10))
    }

    private fun habit(held: Entry): Habit {
        component.habitList.add(
            component.modelFactory.buildHabit().apply {
                uuid = "walk"
                name = "Walk"
            }
        )
        return component.habitList.getByUUID("walk")!!.apply { originalEntries.add(held) }
    }

    private fun all(view: View): List<View> =
        listOf(view) + if (view is ViewGroup) (0 until view.childCount).flatMap { all(view.getChildAt(it)) } else emptyList()

    private fun Activity.find(text: String): View? = window.decorView.find(text)

    private fun View.find(text: String): View? =
        all(this).filterIsInstance<TextView>().find { it.text.toString() == text && it.visibility == View.VISIBLE }

    private fun Activity.words() = all(window.decorView).filterIsInstance<TextView>().map { it.text.toString() }

    private fun until(what: String, page: Activity? = null, test: () -> Boolean) {
        val end = System.currentTimeMillis() + 10_000
        while (!test()) {
            assertTrue("$what never came: ${page?.words()}", System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(10)
        }
    }

    private fun flick(habit: Habit, value: Int) =
        component.commandRunner.run(CreateRepetitionCommand(component.habitList, habit, day, value))

    @Test
    fun theListOffersIt_andTheDayGetsItsSkipAndNoteBack() {
        val held = Entry(day, Entry.SKIP, "ill")
        val walk = habit(held)
        val page = Robolectric.buildActivity(ListHabitsActivity::class.java).setup().get()
        flick(walk, Entry.YES_MANUAL)
        until("the notice", page) { page.find("Walk · Done") != null }
        page.find("Undo")!!.performClick()
        until("the undo") { walk.originalEntries.get(day) == held }
        shadowOf(Looper.getMainLooper()).idle()
        assertNull("an undo of the undo", page.find("Walk · Skipped"))
        page.finish()
    }

    @Test
    fun soDoesTheHabitsPage() {
        val held = Entry(day, Entry.YES_MANUAL, "")
        val walk = habit(held)
        val intent = Intent().setData(ContentUris.withAppendedId(Uri.parse("content://org.isoron.uhabits/habit"), walk.id!!))
        val opening = Robolectric.buildActivity(ShowHabitActivity::class.java, intent).create()
        val page = opening.get()
        // Robolectric reports a selection each time the page sets one, and the page then draws itself anew, without end.
        all(page.window.decorView).filterIsInstance<Spinner>().forEach { it.onItemSelectedListener = null }
        opening.start().postCreate(null).resume().visible()
        flick(walk, Entry.NO)
        until("the notice", page) { page.find("Walk · Not done") != null }
        page.find("Undo")!!.performClick()
        until("the undo") { walk.originalEntries.get(day) == held }

        // With the calendar's editor open, which covers the page, it is in there.
        HistoryEditorDialog().apply { arguments = Bundle().apply { putLong("habit", walk.id!!) } }
            .show(page.supportFragmentManager, "historyEditor")
        until("the calendar") { HistoryEditorDialog.currentDialog?.isShowing == true }
        val calendar = HistoryEditorDialog.currentDialog!!.window!!.decorView
        flick(walk, Entry.SKIP)
        until("the notice over the calendar") { calendar.find("Walk · Skipped") != null }
        calendar.find("Undo")!!.performClick()
        until("the undo there") { walk.originalEntries.get(day) == held }
        page.finish()
    }

    @Test
    fun aNoticeThatWaitsForTheOneBeforeItComes_whateverMemoryIsFreedMeanwhile() {
        val walk = habit(Entry(day, Entry.NO, ""))
        val page = Robolectric.buildActivity(ListHabitsActivity::class.java).setup().get()
        flick(walk, Entry.YES_MANUAL)
        until("the notice", page) { page.find("Walk · Done") != null }
        flick(walk, Entry.SKIP)
        until("the skip") { walk.originalEntries.get(day).value == Entry.SKIP }
        // Step by step, so that memory is freed between the one's going and the other's coming.
        var steps = 0
        while (page.find("Walk · Skipped") == null) {
            assertTrue("the next notice never came: ${page.words()}", steps++ < 2_000)
            shadowOf(Looper.getMainLooper()).runOneTask()
            if (page.find("Walk · Done") == null || steps % 10 == 0) System.gc()
        }
        page.finish()
    }

    @Test
    fun whatSyncBringsMeanwhileStays_alsoTheSameValue() {
        app.getSharedPreferences(XrnSyncSettings.FILE, Context.MODE_PRIVATE).edit {
            putString(XrnSyncSettings.KEY_URL, "http://127.0.0.1:${http.port}/xrnloop")
            putString(XrnSyncSettings.KEY_USER, "alex")
            putString(XrnSyncSettings.KEY_PASSWORD, "pw")
        }
        val walk = habit(Entry(day, Entry.NO, ""))
        val sync = XrnSync.instance!!
        assertTrue(sync.syncBlocking(10_000))
        for ((round, brought) in listOf(Entry.SKIP, Entry.YES_MANUAL).withIndex()) {
            feed = ""
            val page = Robolectric.buildActivity(ListHabitsActivity::class.java).setup().get()
            walk.originalEntries.add(Entry(day, Entry.NO, ""))
            flick(walk, Entry.YES_MANUAL)
            until("the notice", page) { page.find("Walk · Done") != null }
            assertTrue(sync.syncBlocking(10_000))
            val later = System.currentTimeMillis() + 60_000 * (round + 1)
            feed = """{"habit": "walk", "date": "2026-12-20", "value": $brought, "notes": "", "mtime": $later, "seq": ${6 + round}}"""
            assertTrue(sync.syncBlocking(10_000))
            page.find("Undo")!!.performClick()
            until("the answer") { page.find("Changed since") != null }
            assertEquals(brought, walk.originalEntries.get(day).value)
            page.finish()
        }
    }
}

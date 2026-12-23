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

package org.isoron.uhabits.xrnchanges

import android.app.Application
import org.isoron.platform.time.LocalDate
import org.isoron.platform.time.resetToday
import org.isoron.platform.time.setToday
import org.isoron.uhabits.R
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.memory.MemoryModelFactory
import org.isoron.uhabits.xrnsync.TinyHttp
import org.isoron.uhabits.xrnsync.XrnSyncApi
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.net.ConnectException

/** xrnloop: the server's changes read, and a day put back by the command a flick runs. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class ChangeTest {
    private val day = LocalDate(2026, 12, 20)
    private val factory = MemoryModelFactory()
    private val habits = factory.buildHabitList()
    private val walk: Habit = factory.buildHabit().apply { name = "Walk" }.also(habits::add)
    private var asked = ""
    private var status = 200
    private val http = TinyHttp { path, headers ->
        asked = "$path?${headers["?"]}"
        status to """{"changes": [
            {"seq": 9, "at": 1797800000000, "habit": "walk", "date": "2026-12-20",
             "before": {"value": 2, "notes": "in the rain", "auto": "steps"}, "after": {"value": 0, "notes": ""}},
            {"seq": 7, "at": 1797700000000, "habit": "walk", "date": "2026-12-20",
             "before": null, "after": {"value": 2, "notes": "in the rain", "auto": "steps"}}], "more": true}""".toByteArray()
    }
    private val api = XrnSyncApi("http://127.0.0.1:${http.port}/xrnloop", "Basic x")

    @Before
    fun start() = setToday(day)

    @After
    fun stop() {
        resetToday()
        http.stop()
    }

    private fun change(before: DaySaid?, after: DaySaid) = Change(9, 0, walk.uuid!!, day, before, after)

    @Test
    fun readsThePageTheServerSends() {
        val page = api.history(100)
        assertEquals("/xrnloop/api/history?limit=100", asked)
        assertTrue(page.more)
        val (newest, first) = page.changes
        assertEquals(Change(9, 1797800000000, "walk", day, DaySaid(2, "in the rain", auto = true), DaySaid(0, "")), newest)
        assertNull(first.before)
        api.history(50, before = 7)
        assertEquals("/xrnloop/api/history?limit=50&before=7", asked)
    }

    @Test
    fun puttingBackGivesTheDayItsValueAndNote() {
        walk.originalEntries.add(Entry(day, Entry.NO, ""))
        val wrong = change(DaySaid(Entry.YES_MANUAL, "in the rain"), DaySaid(Entry.NO, ""))
        assertTrue(wrong.wouldChange(walk))
        wrong.putBack(habits, walk).run()
        assertEquals(Entry(day, Entry.YES_MANUAL, "in the rain"), walk.originalEntries.get(day))
        assertFalse("it says that now", wrong.wouldChange(walk))
    }

    @Test
    fun aDayThatHadNoEntryGoesBackToNone() {
        walk.originalEntries.add(Entry(day, Entry.YES_MANUAL, "noted"))
        val first = change(null, DaySaid(Entry.YES_MANUAL, "noted"))
        first.putBack(habits, walk).run()
        assertEquals(Entry(day, Entry.UNKNOWN, ""), walk.originalEntries.get(day))
        assertFalse(first.wouldChange(walk))
    }

    @Test
    fun aServerWithoutItIsToldApartFromNoNetwork() {
        status = 404
        assertEquals(R.string.xrnchanges_not_available, troubleWith(runCatching { api.history(100) }.exceptionOrNull()!!))
        http.stop()
        val refused = runCatching { XrnSyncApi("http://127.0.0.1:1", "Basic x").history(100) }.exceptionOrNull()!!
        assertTrue(refused is ConnectException)
        assertEquals(R.string.xrnchanges_offline, troubleWith(refused))
    }
}

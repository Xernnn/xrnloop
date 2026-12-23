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

import android.content.Context
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.content.edit
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.xrnsync.TinyHttp
import org.isoron.uhabits.xrnsync.XrnSyncSettings
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.util.concurrent.CopyOnWriteArrayList

/** xrnloop: the page itself, in the whole app, against a made-up server. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = HabitsApplication::class)
class ChangesActivityTest {
    private val day = LocalDate(2026, 12, 20)
    private val heard = CopyOnWriteArrayList<String>()

    @Volatile
    private var historyStatus = 200
    private val http = TinyHttp { path, headers ->
        heard += path + "?" + headers["?"]
        when {
            path.endsWith("/api/history") -> historyStatus to """{"more": false, "changes": [
                {"seq": 9, "at": 1797800000000, "habit": "walk", "date": "2026-12-20",
                 "before": {"value": 2, "notes": "in the rain"}, "after": {"value": 0, "notes": ""}}]}""".toByteArray()
            else -> 200 to """{"seq": 0, "more": false, "habits": [], "entries": [], "epoch": 1,
                "accepted": {"habits": [], "entries": []}, "rejected": {"habits": [], "entries": []}}""".toByteArray()
        }
    }

    @After
    fun stop() = http.stop()

    private fun open(): ChangesActivity {
        RuntimeEnvironment.getApplication().getSharedPreferences(XrnSyncSettings.FILE, Context.MODE_PRIVATE).edit {
            putString(XrnSyncSettings.KEY_URL, "http://127.0.0.1:${http.port}/xrnloop")
            putString(XrnSyncSettings.KEY_USER, "alex")
            putString(XrnSyncSettings.KEY_PASSWORD, "secret")
        }
        return Robolectric.buildActivity(ChangesActivity::class.java).setup().get()
    }

    private fun all(view: View): List<View> =
        listOf(view) + if (view is ViewGroup) (0 until view.childCount).flatMap { all(view.getChildAt(it)) } else emptyList()

    private fun ChangesActivity.find(text: String): View? =
        all(window.decorView).filterIsInstance<TextView>().find { it.text.toString() == text && it.isClickable == (text == "Put back") }

    /** Lets the page's requests come back, up to 10 s. */
    private fun until(what: String, test: () -> Boolean) {
        val end = System.currentTimeMillis() + 10_000
        while (!test()) {
            assertTrue("$what never came; heard $heard", System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(20)
        }
    }

    @Test
    fun aDayIsPutBackAndTheServerAskedAgain() {
        val component = (RuntimeEnvironment.getApplication() as HabitsApplication).component
        val walk = component.modelFactory.buildHabit().apply {
            uuid = "walk"
            name = "Walk"
        }
        component.habitList.add(walk)
        val habit = component.habitList.getByUUID("walk")!!
        habit.originalEntries.add(Entry(day, Entry.NO, ""))
        val page = open()
        until("the change") { page.find("Put back") != null }
        val asked = heard.count { it.contains("/api/history?limit=100") }
        page.find("Put back")!!.performClick()
        until("the put-back") { page.find("Put back") == null }
        assertEquals(Entry(day, Entry.YES_MANUAL, "in the rain"), habit.originalEntries.get(day))
        until("another request") { heard.count { it.contains("/api/history?limit=100") } > asked }
        page.finish()
    }

    @Test
    fun anOlderServerHasNone() {
        historyStatus = 404
        val page = open()
        until("the message") { page.find("Not available") != null }
        page.finish()
    }
}

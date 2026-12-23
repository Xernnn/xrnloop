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
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.util.TypedValue
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.fragment.app.FragmentActivity
import org.isoron.platform.gui.toInt
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.R
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitList
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.PaletteColor
import org.isoron.uhabits.core.models.memory.MemoryModelFactory
import org.isoron.uhabits.core.ui.views.Theme
import org.isoron.uhabits.xrnlook.XrnDarkTheme
import org.isoron.uhabits.xrnlook.XrnLightTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import java.util.GregorianCalendar

/**
 * xrnloop: the page of changes drawn with the app's own resources and fonts, for review without a
 * phone, with made-up habits (as WeekReviewShotsTest does the review). -Pshots=<dir> picks where
 * the PNGs go; build/shots otherwise.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h873dp-xxhdpi", application = Application::class)
class ChangesShotsTest {
    private val factory = MemoryModelFactory()
    private val habits: HabitList = factory.buildHabitList()
    private val put = mutableListOf<Pair<Long, String>>()

    private fun habit(id: String, name: String, color: Int, setup: Habit.() -> Unit = {}) = factory.buildHabit().apply {
        uuid = id
        this.name = name
        this.color = PaletteColor(color)
        setup()
        habits.add(this)
    }

    private fun at(day: Int, hour: Int, minute: Int) = GregorianCalendar(2026, 10, day, hour, minute).timeInMillis
    private fun day(n: Int) = LocalDate(2026, 11, n)
    private fun said(value: Int, auto: Boolean = false) = DaySaid(value, "", auto)

    private fun changes(): List<Change> {
        val walk = habit("walk", "Walk", 8)
        val run = habit("run", "Run", 3) {
            type = HabitType.NUMERICAL
            targetValue = 5.0
            unit = "km"
        }
        habit("read", "Read a chapter before bed", 12)
        val scale = habit("scale", "⚖️", 16)
        val steps = habit("steps", "Steps", 10) {
            type = HabitType.NUMERICAL
            targetValue = 8000.0
            unit = "steps"
        }
        walk.originalEntries.add(Entry(day(12), Entry.NO))
        walk.originalEntries.add(Entry(day(11), Entry.SKIP))
        run.originalEntries.add(Entry(day(11), 6000))
        scale.originalEntries.add(Entry(day(12), Entry.YES_MANUAL))
        steps.originalEntries.add(Entry(day(11), 8214000))
        return listOf(
            Change(20, at(12, 18, 5), "run", day(11), said(0), said(6000)),
            Change(19, at(12, 9, 12), "walk", day(12), null, said(Entry.NO)),
            Change(18, at(12, 7, 40), "walk", day(11), said(Entry.YES_MANUAL), said(Entry.SKIP)),
            Change(17, at(12, 7, 2), "scale", day(12), null, said(Entry.YES_MANUAL, auto = true)),
            Change(16, at(11, 21, 18), "run", day(11), said(6000), said(0)),
            Change(15, at(11, 21, 0), "gone", day(11), null, said(Entry.YES_MANUAL)),
            Change(14, at(11, 20, 2), "steps", day(11), null, said(8214000, auto = true)),
            Change(13, at(9, 22, 30), "read", day(9), said(Entry.YES_MANUAL), said(Entry.NO))
        )
    }

    @Test
    fun drawsTheChangesInEveryTheme() {
        val made = changes()
        for ((name, style, theme) in THEMES) {
            val page = shot("changes-$name", style, theme) { it.show(made, habits, more = true, trouble = null, now = at(12, 19, 0)) }
            val texts = texts(page)
            assertEquals(listOf("today", "yesterday", "monday"), texts.mapNotNull { Regex("^(today|yesterday)(?= · )|^monday(?=, )").find(it)?.value })
            assertEquals("not for a change whose day says that already", 6, texts.count { it == "put back" })
            assertEquals("one a rule wrote on each of two days", 2, texts.count { it == "\uf0e7" })
            assertTrue(texts.contains("more"))
        }
    }

    @Test
    fun putBackNamesItsChange() {
        val made = changes()
        val page = shot("changes-press", R.style.XrnAppTheme, XrnLightTheme()) { it.show(made, habits, more = false, trouble = null, now = at(12, 19, 0)) }
        val words = all(page).mapNotNull { it.contentDescription?.toString() }
        assertEquals("0 km → 6 km", words.first())
        assertTrue(words.contains("Done → Skipped"))
        all(page).filterIsInstance<TextView>().filter { it.text == "Put back" }[1].performClick()
        assertEquals(listOf(19L to "Walk"), put)
    }

    @Test
    fun saysWhyThereIsNothing() {
        val dark = R.style.XrnAppThemeDark
        assertEquals(listOf("offline", "retry"), texts(shot("changes-offline", dark, XrnDarkTheme()) { it.show(null, habits, false, R.string.xrnchanges_offline) }))
        assertEquals(listOf("not available", "retry"), texts(shot("changes-not-available", dark, XrnDarkTheme()) { it.show(null, habits, false, R.string.xrnchanges_not_available) }))
        assertEquals(listOf("no changes"), texts(shot("changes-none", dark, XrnDarkTheme()) { it.show(emptyList(), habits, false, null) }))
    }

    // ---- drawing --------------------------------------------------------------------------

    private fun shot(name: String, style: Int, theme: Theme, fill: (ChangesView) -> Unit): View {
        val controller = Robolectric.buildActivity(FragmentActivity::class.java)
        controller.get().setTheme(style)
        val activity = controller.setup().get()
        val view = ChangesView(activity) { theme.color(it.color).toInt() }
        view.onPutBack = { change, habit -> put += change.seq to habit.name }
        fill(view)
        val width = activity.resources.displayMetrics.widthPixels
        view.measure(
            View.MeasureSpec.makeMeasureSpec(width, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)
        )
        view.layout(0, 0, width, view.measuredHeight)
        shadowOf(Looper.getMainLooper()).idle()

        val page = TypedValue().also { activity.theme.resolveAttribute(R.attr.windowBackgroundColor, it, true) }.data
        val bitmap = Bitmap.createBitmap(width, maxOf(view.measuredHeight, 1), Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        canvas.drawColor(page)
        view.draw(canvas)
        val dir = File(System.getProperty("xrnloop.shots") ?: "build/shots").apply { mkdirs() }
        File(dir, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
        controller.pause().stop().destroy()
        return view
    }

    private fun all(view: View): List<View> =
        listOf(view) + if (view is ViewGroup) (0 until view.childCount).flatMap { all(view.getChildAt(it)) } else emptyList()

    private fun texts(view: View) = all(view).filterIsInstance<TextView>().map { it.text.toString().lowercase() }

    companion object {
        private val THEMES = listOf(
            Triple("light", R.style.XrnAppTheme, XrnLightTheme()),
            Triple("dark", R.style.XrnAppThemeDark, XrnDarkTheme()),
            Triple("black", R.style.XrnAppThemeDark_PureBlack, XrnDarkTheme())
        )
    }
}

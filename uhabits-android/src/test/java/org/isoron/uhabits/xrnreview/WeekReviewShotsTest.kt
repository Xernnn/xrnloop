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

package org.isoron.uhabits.xrnreview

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
import org.isoron.platform.time.resetToday
import org.isoron.platform.time.setToday
import org.isoron.uhabits.R
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Frequency
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.NumericalHabitType
import org.isoron.uhabits.core.models.PaletteColor
import org.isoron.uhabits.core.models.memory.MemoryModelFactory
import org.isoron.uhabits.core.ui.screens.habits.review.weekReview
import org.isoron.uhabits.core.ui.screens.habits.review.weekScore
import org.isoron.uhabits.core.ui.screens.habits.review.weekStart
import org.isoron.uhabits.core.ui.views.Theme
import org.isoron.uhabits.xrnlook.XrnDarkTheme
import org.isoron.uhabits.xrnlook.XrnLightTheme
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * xrnloop: the week review's page drawn with the app's own resources and fonts (Robolectric's
 * native graphics), for review without a phone, with made-up habits: this week on a Thursday
 * (days to come, a "3 times a week" goal, number habits at least and at most), last week whole,
 * in the light, dark and pure black themes, and with no habits. -Pshots=<dir> picks where the
 * PNGs go; build/shots otherwise. The figures themselves are WeekReviewTest's, in uhabits-core.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h873dp-xxhdpi", application = Application::class)
class WeekReviewShotsTest {

    /** A Thursday; the week began on Monday the 9th. */
    private val today = LocalDate(2026, 11, 12)

    @After
    fun resetDay() = resetToday()

    @Test
    fun drawsTheWeekInEveryTheme() {
        val themes = listOf(
            Triple("light", R.style.XrnAppTheme, XrnLightTheme()),
            Triple("dark", R.style.XrnAppThemeDark, XrnDarkTheme()),
            Triple("black", R.style.XrnAppThemeDark_PureBlack, XrnDarkTheme())
        )
        for ((name, style, theme) in themes) {
            val page = shot("review-$name", style, theme, habits(), weeksBack = 0)
            // Thursday is the 4th day: Friday to Sunday are still to come, and drawn as nothing.
            val read = cells(page).filter { it.startsWith("Read 20 pages") }
            assertEquals(4, read.size)
            assertTrue(texts(page).contains("this week"))
            assertTrue(texts(page).contains("perfect days"))
        }
        val last = shot("review-last-week-dark", R.style.XrnAppThemeDark, XrnDarkTheme(), habits(), weeksBack = 1)
        assertTrue(texts(last).contains("last week"))
        assertEquals(7, cells(last).count { it.startsWith("Read 20 pages") })
    }

    @Test
    fun eachDaySaysWhatItWas() {
        val page = shot("review-days", R.style.XrnAppTheme, XrnLightTheme(), habits(), weeksBack = 0)
        val days = descriptions(page)
        // Gym is "3 times a week": Monday's visit covers Tuesday and Wednesday.
        assertTrue(days.any { it.endsWith(": Done (goal met)") })
        assertTrue(days.any { it.endsWith(": Skipped") })
        assertTrue(days.any { it.endsWith(": Not done") })
        assertTrue(days.any { it.endsWith(": Not entered") })
    }

    @Test
    fun noHabitsIsSaidAndNothingElse() {
        val page = shot("review-empty", R.style.XrnAppThemeDark, XrnDarkTheme(), emptyList(), weeksBack = 0)
        assertTrue(texts(page).contains("no habits yet"))
        assertFalse(texts(page).contains("perfect days"))
    }

    // ---- made-up habits ---------------------------------------------------------------------

    private fun habits(): List<Habit> {
        setToday(today)
        val factory = MemoryModelFactory()
        fun habit(name: String, color: Int, position: Int, setup: Habit.() -> Unit = {}) = factory.buildHabit().apply {
            this.name = name
            this.color = PaletteColor(color)
            this.position = position
            frequency = Frequency.DAILY
            setup()
        }
        fun Habit.days(vararg values: Int) {
            // The last value is today; one per day before it.
            values.reversed().forEachIndexed { i, v -> if (v != Entry.UNKNOWN) originalEntries.add(Entry(today.minus(i), v)) }
        }
        val y = Entry.YES_MANUAL
        val n = Entry.NO
        val s = Entry.SKIP
        val u = Entry.UNKNOWN
        val list = listOf(
            habit("Read 20 pages", 11, 0) { days(y, y, y, y, y, y, y, y, s, y, y) },
            habit("Walk", 7, 1) {
                type = HabitType.NUMERICAL
                targetValue = 8000.0
                unit = "steps"
                days(9500000, 8200000, 6100000, 11000000, 8400000, 3, 9000000, 8100000, 7200000, 10300000, u)
            },
            habit("Water", 9, 2) {
                type = HabitType.NUMERICAL
                targetValue = 8.0
                unit = "glasses"
                days(8000, 9000, 8000, 6000, 8000, 8000, 9000, 8000, 5000, 8000, 3000)
            },
            habit("Gym", 2, 3) {
                frequency = Frequency(3, 7)
                days(y, u, u, y, u, y, u, y, u, u, u)
            },
            habit("Phone off by 23:00", 4, 4) { days(y, n, y, y, n, y, y, n, y, y, u) },
            habit("Social", 0, 5) {
                type = HabitType.NUMERICAL
                targetType = NumericalHabitType.AT_MOST
                targetValue = 45.0
                unit = "min"
                days(30000, 55000, 20000, 40000, 70000, 25000, 35000, 40000, 60000, 30000, u)
            }
        )
        list.forEach { it.recompute() }
        return list
    }

    // ---- drawing --------------------------------------------------------------------------

    private fun shot(name: String, style: Int, theme: Theme, habits: List<Habit>, weeksBack: Int): View {
        setToday(today)
        val controller = Robolectric.buildActivity(FragmentActivity::class.java)
        controller.get().setTheme(style)
        val activity = controller.setup().get()
        val view = WeekReviewView(activity) { theme.color(it.color).toInt() }
        val start = weekStart(today, weeksBack)
        view.setWeek(
            weekReview(habits, start, today),
            weekScore(habits, start.minus(7), start.minus(1), today),
            weeksBack,
            today
        )
        val metrics = activity.resources.displayMetrics
        val width = metrics.widthPixels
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

    /** Every text on the page, in lower case: the labels are drawn in capitals. */
    private fun texts(view: View) = all(view).filterIsInstance<TextView>().map { it.text.toString().lowercase() }

    private fun descriptions(view: View) = all(view).mapNotNull { it.contentDescription?.toString() }

    /** The day blocks, each as "<habit>: <day>: <result>". */
    private fun cells(view: View): List<String> = all(view).filterIsInstance<ViewGroup>().flatMap { row ->
        val name = (row.getChildAt(0) as? TextView)?.text?.toString() ?: return@flatMap emptyList()
        (1 until row.childCount).mapNotNull { row.getChildAt(it).contentDescription?.toString() }
            .filter { it.contains(": ") && !it.contains("/") }
            .map { "$name: $it" }
    }
}

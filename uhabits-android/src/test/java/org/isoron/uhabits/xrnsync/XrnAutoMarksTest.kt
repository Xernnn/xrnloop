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

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.view.View
import androidx.fragment.app.FragmentActivity
import org.isoron.platform.gui.toInt
import org.isoron.platform.time.LocalDate
import org.isoron.platform.time.resetToday
import org.isoron.platform.time.setToday
import org.isoron.uhabits.R
import org.isoron.uhabits.activities.habits.list.views.CheckmarkButtonView
import org.isoron.uhabits.activities.habits.list.views.CheckmarkButtonViewFactory
import org.isoron.uhabits.activities.habits.list.views.CheckmarkPanelView
import org.isoron.uhabits.core.models.Entry.Companion.NO
import org.isoron.uhabits.core.models.Entry.Companion.UNKNOWN
import org.isoron.uhabits.core.models.Entry.Companion.YES_MANUAL
import org.isoron.uhabits.core.models.PaletteColor
import org.isoron.uhabits.core.preferences.MemoryStorage
import org.isoron.uhabits.core.preferences.Preferences
import org.isoron.uhabits.xrnlook.XrnDarkTheme
import org.isoron.uhabits.xrnlook.XrnLightTheme
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * A day one of the server's own rules wrote ("auto" on the feed's entry, XRNLOOP.md) carries a
 * small bolt in the list, while it still says what the rule wrote. The marks are kept apart from
 * Loop's database ([XrnAutoMarks]); the cells are drawn with the app's themes and fonts
 * (Robolectric's native graphics), and the PNGs go to -Pshots=<dir>, or build/shots.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w393dp-h873dp-xxhdpi", application = Application::class)
class XrnAutoMarksTest {
    @get:Rule
    val tmp = TemporaryFolder()

    private val today = LocalDate(2026, 11, 14)
    private val key = "scale|2026-11-14"

    @After
    fun resetDay() = resetToday()

    private fun entry(value: Int, auto: String? = null) =
        JSONObject().put("habit", "scale").put("date", "2026-11-14").put("value", value).apply { auto?.let { put("auto", it) } }

    @Test
    fun aDayTheServersRuleWroteIsMarkedWhileItSaysThat() {
        val marks = XrnAutoMarks(File(tmp.root, "xrnsync-auto.json"))
        assertTrue(marks.take(key, entry(YES_MANUAL, "weight"), YES_MANUAL))
        assertTrue(marks.marked("scale", today, YES_MANUAL))
        assertFalse("unticked here since: no bolt", marks.marked("scale", today, NO))
        assertFalse(marks.marked("walk", today, YES_MANUAL))
        assertFalse(marks.marked(null, today, YES_MANUAL))
        assertFalse("the same again changes nothing", marks.take(key, entry(YES_MANUAL, "weight"), YES_MANUAL))
        // The server's newer copy, written by hand somewhere: the mark goes.
        assertTrue(marks.take(key, entry(YES_MANUAL), YES_MANUAL))
        assertFalse(marks.marked("scale", today, YES_MANUAL))
        assertFalse(marks.take(key, entry(NO, ""), NO))
        assertFalse("only a source name is a mark", marks.take(key, entry(NO, "Weight!"), NO))
    }

    @Test
    fun theMarksOutliveTheProcess() {
        val file = File(tmp.root, "xrnsync-auto.json")
        val marks = XrnAutoMarks(file)
        marks.take(key, entry(NO, "weight"), NO)
        marks.take("walk|2026-11-13", entry(YES_MANUAL, "steps"), YES_MANUAL)
        marks.save()
        val again = XrnAutoMarks(file)
        assertTrue(again.marked("scale", today, NO))
        assertTrue(again.marked("walk", LocalDate(2026, 11, 13), YES_MANUAL))
        file.writeText("not json")
        assertFalse("an unreadable file is no marks, not a crash", XrnAutoMarks(file).marked("scale", today, NO))
    }

    @Test
    fun theCellDrawsTheBoltOnlyWhenMarked_inEveryTheme() {
        setToday(today)
        val themes = listOf(
            Triple("light", R.style.XrnAppTheme, XrnLightTheme().color(PaletteColor(8)).toInt()),
            Triple("dark", R.style.XrnAppThemeDark, XrnDarkTheme().color(PaletteColor(8)).toInt()),
            Triple("black", R.style.XrnAppThemeDark_PureBlack, XrnDarkTheme().color(PaletteColor(8)).toInt())
        )
        for ((name, theme, color) in themes) {
            val controller = Robolectric.buildActivity(FragmentActivity::class.java)
            controller.get().setTheme(theme)
            val activity = controller.setup().get()
            val prefs = Preferences(MemoryStorage()).apply { isCheckmarkSequenceReversed = true }
            for (value in listOf(YES_MANUAL, NO)) {
                val plain = inkTopRight(cell(activity, prefs, color, value, auto = false))
                val marked = inkTopRight(cell(activity, prefs, color, value, auto = true))
                assertTrue("$name $value: $plain then $marked", marked > plain + 20)
            }
            // The row as the list shows it: today and two days ago are the rule's.
            val panel = CheckmarkPanelView(activity, prefs, CheckmarkButtonViewFactory(activity, prefs)).apply {
                buttonCount = 5
                this.color = color
                values = intArrayOf(YES_MANUAL, YES_MANUAL, NO, NO, UNKNOWN)
                autoMarked = { date, _ -> date == today || date == today.minus(2) }
            }
            assertEquals(listOf(true, false, true, false, false), panel.buttons.map { it.auto })
            shot("auto-marks-$name", panel)
            controller.pause().stop().destroy()
        }
    }

    private fun cell(activity: FragmentActivity, prefs: Preferences, color: Int, value: Int, auto: Boolean): Bitmap {
        val button = CheckmarkButtonView(activity, prefs).apply {
            this.color = color
            this.value = value
            this.auto = auto
        }
        return draw(button)
    }

    /** Pixels drawn in the cell's top right quarter, where the bolt goes. */
    private fun inkTopRight(bitmap: Bitmap): Int =
        (bitmap.width / 2 until bitmap.width).sumOf { x -> (0 until bitmap.height / 2).count { y -> bitmap.getPixel(x, y) ushr 24 != 0 } }

    private fun draw(view: View): Bitmap {
        view.measure(View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED), View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED))
        view.layout(0, 0, view.measuredWidth, view.measuredHeight)
        val bitmap = Bitmap.createBitmap(view.measuredWidth, view.measuredHeight, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bitmap))
        return bitmap
    }

    private fun shot(name: String, view: View) {
        val bitmap = draw(view)
        val withPage = Bitmap.createBitmap(bitmap.width, bitmap.height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(withPage)
        val page = android.util.TypedValue().also { view.context.theme.resolveAttribute(R.attr.cardBgColor, it, true) }.data
        canvas.drawColor(page)
        canvas.drawBitmap(bitmap, 0f, 0f, null)
        val dir = File(System.getProperty("xrnloop.shots") ?: "build/shots").apply { mkdirs() }
        File(dir, "$name.png").outputStream().use { withPage.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }
}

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

package org.isoron.uhabits.notifications

import android.app.Notification
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.TextView
import org.isoron.platform.time.LocalDate
import org.isoron.platform.time.resetToday
import org.isoron.platform.time.setToday
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.R
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.Reminder
import org.isoron.uhabits.core.models.WeekdayList
import org.isoron.uhabits.intents.IntentFactory
import org.isoron.uhabits.intents.PendingIntentFactory
import org.isoron.uhabits.receivers.WidgetReceiver
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * xrnloop: the reminder's own buttons, pressed once the next day has begun: they change the habit
 * day the reminder was for, and leave the new one alone.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34, 35], application = HabitsApplication::class)
class ReminderButtonsTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication
    private val component get() = app.component
    private val rang = LocalDate(2026, 12, 20)
    private val next = rang.plus(1)

    @Before
    fun theNextDay() = setToday(next)

    @After
    fun resetDay() = resetToday()

    private fun habit(kind: HabitType, stepOf: Double = 1.0): Habit {
        component.habitList.add(
            component.modelFactory.buildHabit().apply {
                name = "Water"
                type = kind
                step = stepOf
                reminder = Reminder(23, 30, WeekdayList.EVERY_DAY)
            }
        )
        return component.habitList.first { it.name == "Water" }
    }

    private fun notice(habit: Habit): Notification =
        AndroidNotificationTray(app, PendingIntentFactory(app, IntentFactory()), component.preferences, RingtoneManager(app))
            .buildNotification(habit, 0, rang)

    /** Presses [title] on the reminder, as Android sends it, and waits for the day to change. */
    private fun press(habit: Habit, title: String) {
        val action = notice(habit).actions.single { it.title == title }
        val shadow = shadowOf(action.actionIntent)
        assertTrue("opens something", shadow.isBroadcastIntent)
        val before = habit.originalEntries.get(rang)
        WidgetReceiver().onReceive(app, shadow.savedIntent)
        val end = System.currentTimeMillis() + 10_000
        while (habit.originalEntries.get(rang) == before) {
            assertTrue("$title changed nothing", System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(10)
        }
    }

    @Test
    fun plusAddsOneStepToTheDayTheReminderWasFor() {
        val water = habit(HabitType.NUMERICAL, stepOf = 0.25)
        water.originalEntries.add(Entry(rang, 1500, "kept"))
        press(water, "+0.25")
        assertEquals(Entry(rang, 1750, "kept"), water.originalEntries.get(rang))
        press(water, "+0.25")
        assertEquals(2000, water.originalEntries.get(rang).value)
        assertEquals(Entry.UNKNOWN, water.originalEntries.get(next).value)
    }

    @Test
    fun skipSkipsTheDayTheReminderWasFor() {
        val walk = habit(HabitType.YES_NO)
        walk.originalEntries.add(Entry(rang, Entry.NO, "kept"))
        press(walk, app.getString(R.string.skip_day))
        assertEquals(Entry(rang, Entry.SKIP, "kept"), walk.originalEntries.get(rang))
        assertEquals(Entry.UNKNOWN, walk.originalEntries.get(next).value)
    }

    /**
     * A yes/no reminder opened out, as Android builds it: Yes, No and Skip are its three buttons,
     * and Snooze, a fourth, is beside the question and opens the picker.
     */
    @Test
    @GraphicsMode(GraphicsMode.Mode.NATIVE)
    @Config(sdk = [35], qualifiers = "w393dp-h873dp-xxhdpi")
    fun openedOutItHasYesNoSkipAndSnooze() {
        val walk = habit(HabitType.YES_NO).apply { question = "Did you walk today?" }
        val built = Notification.Builder.recoverBuilder(app, notice(walk))
        val view = built.createBigContentView().apply(app, FrameLayout(app))
        view.measure(
            View.MeasureSpec.makeMeasureSpec(1080, View.MeasureSpec.EXACTLY),
            View.MeasureSpec.makeMeasureSpec(0, View.MeasureSpec.UNSPECIFIED)
        )
        view.layout(0, 0, view.measuredWidth, view.measuredHeight)
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bitmap).apply { drawColor(Color.WHITE) })
        val dir = File(System.getProperty("xrnloop.shots") ?: "build/shots").apply { mkdirs() }
        File(dir, "reminder-yesno.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
        val shown = texts(view)
        for (text in listOf("Water", "Did you walk today?", "Yes", "No", "Skip", app.getString(R.string.snooze))) {
            assertEquals("$text in $shown", 1, shown.count { it.equals(text, ignoreCase = true) })
        }
        view.findViewById<View>(R.id.xrnreminderSnooze).performClick()
        shadowOf(Looper.getMainLooper()).idle()
        assertEquals(SnoozeDelayPickerActivity::class.java.name, shadowOf(app).nextStartedActivity.component!!.className)
    }

    private fun texts(view: View): List<String> = when (view) {
        is ViewGroup -> (0 until view.childCount).flatMap { texts(view.getChildAt(it)) }
        is TextView -> listOf(view.text.toString()).filter { view.isShown || view.visibility == View.VISIBLE }
        else -> emptyList()
    }
}

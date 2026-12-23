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

import android.app.AlarmManager
import android.app.AlertDialog
import android.app.KeyguardManager
import android.app.Notification
import android.content.ComponentName
import android.content.Intent
import android.os.Looper
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.R
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.Reminder
import org.isoron.uhabits.core.models.WeekdayList
import org.isoron.uhabits.intents.IntentFactory
import org.isoron.uhabits.intents.PendingIntentFactory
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
import org.robolectric.shadows.ShadowAlarmManager
import org.robolectric.shadows.ShadowDialog
import java.util.Calendar

/** xrnloop: Snooze on a reminder, on Android 14 and 15, where a receiver may not open the picker. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34, 35], application = HabitsApplication::class)
class SnoozeTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication
    private val component get() = app.component

    /** As on a locked phone, where the picker asks for the lock screen to go. USE_EXACT_ALARM allows the alarm. */
    @Before
    fun setUp() {
        shadowOf(app.getSystemService(KeyguardManager::class.java)).setKeyguardLocked(true)
        ShadowAlarmManager.setCanScheduleExactAlarms(true)
    }

    private fun habit(name: String, kind: HabitType = HabitType.YES_NO): Habit {
        component.habitList.add(
            component.modelFactory.buildHabit().apply {
                this.name = name
                type = kind
                reminder = Reminder(8, 30, WeekdayList.EVERY_DAY)
            }
        )
        return component.habitList.first { it.name == name }
    }

    private fun notice(habit: Habit): Notification =
        AndroidNotificationTray(app, PendingIntentFactory(app, IntentFactory()), component.preferences, RingtoneManager(app))
            .buildNotification(habit, 0, LocalDate(2026, 12, 20))

    private fun Notification.titles() = actions.map { it.title.toString() }

    private fun snooze(habit: Habit): Intent {
        val notice = notice(habit)
        val button = PendingIntentFactory(app, IntentFactory()).snoozeNotification(habit)
        // A number habit's is among the three buttons; a yes/no habit's is beside the question.
        if (habit.isNumerical) assertEquals(button, notice.actions.single { it.title == app.getString(R.string.snooze) }.actionIntent)
        assertTrue(button.isImmutable)
        val shadow = shadowOf(button)
        assertTrue("opened by a broadcast", shadow.isActivityIntent)
        return shadow.savedIntent
    }

    @Test
    fun theThreeButtonsShown() {
        val yes = app.getString(R.string.yes)
        val no = app.getString(R.string.no)
        val snooze = app.getString(R.string.snooze)
        assertEquals(listOf(yes, no, app.getString(R.string.skip_day)), notice(habit("Walk")).titles())
        assertEquals(listOf("+1", app.getString(R.string.enter), snooze), notice(habit("Steps", HabitType.NUMERICAL)).titles())
    }

    @Test
    fun theButtonOpensThePickerWhichSnoozesThatHabit() {
        val walk = habit("Walk")
        val read = habit("Read")
        val intent = snooze(walk)
        assertEquals(ComponentName(app, SnoozeDelayPickerActivity::class.java), intent.component)
        assertFalse("one button would open the other's picker", intent.filterEquals(snooze(read)))
        val page = Robolectric.buildActivity(SnoozeDelayPickerActivity::class.java, intent).setup()
        val alarms = shadowOf(app.getSystemService(AlarmManager::class.java))
        val before = System.currentTimeMillis()
        pick(1)
        assertTrue(page.get().isFinishing)
        val at = alarms.scheduledAlarms.filter { shadowOf(it.operation).savedIntent.data == intent.data }
            .minOf { it.triggerAtMs }
        assertTrue("$at is not 30 minutes on", at - before in 29 * 60_000L..31 * 60_000L)
    }

    @Test
    fun aPickerLeftOpenTurnsToTheNextHabitSnoozed() {
        val walk = habit("Walk")
        val read = habit("Read")
        val page = Robolectric.buildActivity(SnoozeDelayPickerActivity::class.java, snooze(walk)).setup()
        page.newIntent(snooze(read))
        assertFalse(page.get().isFinishing)
        pick(0)
        val alarms = shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms
        val soon = alarms.filter { it.triggerAtMs - System.currentTimeMillis() in 14 * 60_000L..16 * 60_000L }
            .map { shadowOf(it.operation).savedIntent.data }
        assertTrue("$soon", soon.contains(snooze(read).data))
        page.get().finish()
    }

    @Test
    fun aHabitDeletedMeanwhileClosesIt() {
        val walk = habit("Walk")
        val intent = snooze(walk)
        component.habitList.remove(walk)
        val page = Robolectric.buildActivity(SnoozeDelayPickerActivity::class.java, intent).create()
        assertTrue(page.get().isFinishing)
    }

    private fun pick(row: Int) {
        shadowOf(Looper.getMainLooper()).idle()
        val list = (ShadowDialog.getLatestDialog() as AlertDialog).listView
        list.performItemClick(list, row, row.toLong())
        shadowOf(Looper.getMainLooper()).idle()
    }

    // Any other reminder, edit or sync schedules every reminder again: a time picked by hand went
    // back to the habit's usual one.
    @Test
    fun aTimePickedByHandOutlastsTheNextScheduling() {
        val walk = habit("Walk")
        val at = Calendar.getInstance().apply { add(Calendar.MINUTE, 90) }
        component.reminderController.onSnoozeTimePicked(walk, at[Calendar.HOUR_OF_DAY], at[Calendar.MINUTE])
        component.reminderController.onBootCompleted()
        val alarm = shadowOf(app.getSystemService(AlarmManager::class.java)).scheduledAlarms
            .single { shadowOf(it.operation).savedIntent.data == snooze(walk).data }
        val minutes = (alarm.triggerAtMs - System.currentTimeMillis()) / 60_000
        assertTrue("$minutes minutes on", minutes in 88..90)
    }
}

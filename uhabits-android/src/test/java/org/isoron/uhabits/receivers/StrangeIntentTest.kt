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
package org.isoron.uhabits.receivers

import android.app.Activity
import android.content.Intent
import android.net.Uri
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.activities.habits.edit.EditHabitActivity
import org.isoron.uhabits.activities.habits.list.ListHabitsActivity
import org.isoron.uhabits.activities.habits.show.ShowHabitActivity
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * xrnloop: an intent that names no habit of ours does nothing. Another app can send one to a screen
 * it may open, and a widget or a notice can outlive its habit; each of these used to end the app.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = HabitsApplication::class)
class StrangeIntentTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication

    private fun <T : Activity> opened(screen: Class<T>, intent: Intent): T =
        Robolectric.buildActivity(screen, intent.setClass(app, screen)).create().get()

    @Test
    fun aReminderWhoseAddressHasNoNumberIsLeft() {
        for (action in listOf(ReminderReceiver.ACTION_DISMISS_REMINDER, ReminderReceiver.ACTION_SHOW_REMINDER)) {
            ReminderReceiver().onReceive(app, Intent(action, Uri.parse("content://org.isoron.uhabits/habit/none")))
        }
    }

    @Test
    fun theFormClosesOnAHabitThatIsNotThere() {
        assertTrue(opened(EditHabitActivity::class.java, Intent().putExtra("habitId", 999L)).isFinishing)
        assertTrue(opened(EditHabitActivity::class.java, Intent().putExtra("habitType", 7)).isFinishing)
        assertFalse(opened(EditHabitActivity::class.java, Intent().putExtra("habitType", 1)).isFinishing)
    }

    @Test
    fun aHabitsPageClosesOnAHabitThatIsNotThere() {
        val gone = Uri.parse("content://org.isoron.uhabits/habit/999")
        assertTrue(opened(ShowHabitActivity::class.java, Intent().setData(gone)).isFinishing)
        assertTrue(opened(ShowHabitActivity::class.java, Intent()).isFinishing)
    }

    @Test
    fun theListOpensWithoutAnEditorForAHabitThatIsNotThere() {
        val intent = Intent(app, ListHabitsActivity::class.java)
            .setAction(ListHabitsActivity.ACTION_EDIT)
            .putExtra("habit", 999L)
            .putExtra("timestamp", 0L)
        val list = Robolectric.buildActivity(ListHabitsActivity::class.java, intent).setup()
        assertFalse(list.get().isFinishing)
        list.pause().stop().destroy()
    }
}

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
package org.isoron.uhabits.core.models

import dev.mokkery.mock
import org.isoron.uhabits.core.BaseUnitTest
import org.isoron.uhabits.core.reminders.ReminderScheduler
import org.isoron.uhabits.core.ui.screens.habits.list.HabitCardListCache
import org.junit.Test
import kotlin.test.assertEquals

/**
 * xrnloop: a filtered list is told of every change to the list it came from, and copies and sorts
 * itself again at each. Every command, reminder and look at the list left another one behind, so
 * after some days a tick did that hundreds of times over.
 */
class FilteredListsTest : BaseUnitTest() {
    private fun followers(): Int = ModelObservable::class.java.getDeclaredField("listeners").run {
        isAccessible = true
        (get(habitList.observable) as Collection<*>).size
    }

    @Test
    fun theRemindersLeaveNoListBehind() {
        repeat(3) { habitList.add(fixtures.createEmptyHabit()) }
        val before = followers()
        val scheduler = ReminderScheduler(commandRunner, habitList, mock(), mock(), mock())
        repeat(100) {
            scheduler.scheduleAll()
            scheduler.hasHabitsWithReminders()
        }
        assertEquals(before, followers())
    }

    @Test
    fun aSearchLeavesNoListBehindForEachLetter() {
        val walk = fixtures.createEmptyHabit().apply { name = "Walk" }
        habitList.add(walk)
        val cache = HabitCardListCache(habitList, commandRunner, taskRunner, mock())
        cache.setListener(mock())
        cache.setFilter(HabitMatcher())
        val before = followers()
        for (typed in listOf("w", "wa", "wal", "walk")) cache.setFilter(HabitMatcher(searchQuery = typed))
        assertEquals(before, followers())

        // The one in use still follows.
        habitList.add(fixtures.createEmptyHabit().apply { name = "Walk the dog" })
        habitList.add(fixtures.createEmptyHabit().apply { name = "Read" })
        cache.refreshAllHabits()
        assertEquals(2, cache.habitCount)
    }
}

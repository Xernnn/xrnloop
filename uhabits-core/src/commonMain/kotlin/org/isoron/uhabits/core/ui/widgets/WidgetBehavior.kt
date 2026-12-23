/*
 * Copyright (C) 2016-2025 Álinson Santos Xavier <git@axavier.org>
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
package org.isoron.uhabits.core.ui.widgets

import me.tatarka.inject.annotations.Inject
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.core.commands.CommandRunner
import org.isoron.uhabits.core.commands.CreateRepetitionCommand
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Entry.Companion.nextToggleValue
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitList
import org.isoron.uhabits.core.models.stepEntry
import org.isoron.uhabits.core.models.steppedEntry
import org.isoron.uhabits.core.preferences.Preferences
import org.isoron.uhabits.core.ui.NotificationTray

@Inject
class WidgetBehavior(
    private val habitList: HabitList,
    private val commandRunner: CommandRunner,
    private val notificationTray: NotificationTray,
    private val preferences: Preferences
) {
    fun onAddRepetition(habit: Habit, date: LocalDate) {
        notificationTray.cancel(habit)
        val entry = habit.originalEntries.get(date)
        setValue(habit, date, Entry.YES_MANUAL, entry.notes)
    }

    fun onRemoveRepetition(habit: Habit, date: LocalDate) {
        notificationTray.cancel(habit)
        val entry = habit.originalEntries.get(date)
        setValue(habit, date, Entry.NO, entry.notes)
    }

    fun onToggleRepetition(habit: Habit, date: LocalDate) {
        val entry = habit.originalEntries.get(date)
        val currentValue = entry.value
        val newValue = nextToggleValue(
            value = currentValue,
            isSkipEnabled = preferences.isSkipEnabled,
            areQuestionMarksEnabled = preferences.areQuestionMarksEnabled
        )
        setValue(habit, date, newValue, entry.notes)
        notificationTray.cancel(habit)
    }

    fun onIncrement(habit: Habit, date: LocalDate, amount: Int) {
        val entry = habit.computedEntries.get(date)
        val currentValue = entry.value
        setValue(habit, date, currentValue + amount, entry.notes)
        notificationTray.cancel(habit)
    }

    fun onDecrement(habit: Habit, date: LocalDate, amount: Int) {
        val entry = habit.computedEntries.get(date)
        val currentValue = entry.value
        setValue(habit, date, currentValue - amount, entry.notes)
        notificationTray.cancel(habit)
    }

    /** xrnloop: Skip on a yes/no habit's reminder, on [date]; the day's note stays. */
    fun onSkip(habit: Habit, date: LocalDate) {
        notificationTray.cancel(habit)
        setValue(habit, date, Entry.SKIP, habit.originalEntries.get(date).notes)
    }

    /**
     * xrnloop: the + on a number habit's reminder, one of the habit's steps on [date], as the
     * list's flick adds it: from the day as stored now, an empty or skipped one counting as 0.
     */
    fun onStep(habit: Habit, date: LocalDate) {
        notificationTray.cancel(habit)
        if (!habit.isNumerical) return // made a yes/no habit since the reminder rang
        val entry = habit.originalEntries.get(date)
        setValue(habit, date, steppedEntry(entry.value, habit.stepEntry(), 1), entry.notes)
    }

    fun setValue(habit: Habit, date: LocalDate, newValue: Int, notes: String) {
        commandRunner.run(
            CreateRepetitionCommand(habitList, habit, date, newValue, notes)
        )
    }
}

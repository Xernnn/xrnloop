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
package org.isoron.uhabits.core.commands

import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitList

data class CreateRepetitionCommand(
    val habitList: HabitList,
    val habit: Habit,
    val date: LocalDate,
    val value: Int,
    /**
     * xrnloop: null keeps the note the day has when this runs (XRNLOOP.md). Nothing in the app
     * writes a note since 2026-11-15, but the notes are kept, in the database and in sync, and a
     * new value mustn't blank one, even one sync brought in while a sheet was open.
     */
    val notes: String? = null,
    /** xrnloop: writes only while the day still holds this very entry ([undo]). */
    val over: Entry? = null
) : Command {
    /** xrnloop: what the day held before this ran, and what this wrote; [made] stays null if it wrote nothing. */
    var before: Entry? = null
        private set
    var made: Entry? = null
        private set

    /** xrnloop: whether the day says something else since this ran. */
    val changedTheDay: Boolean
        get() = made != null && made != before

    override fun run() {
        val entries = habit.originalEntries
        val old = entries.get(date)
        val new = Entry(date, value, notes ?: old.notes)
        if (over == null) entries.add(new) else if (!entries.replace(over, new)) return
        before = old
        made = new
        habit.recompute()
        habitList.resort()
    }

    /**
     * xrnloop: gives the day back what it held before this ran, value and note, as a change like
     * any other. It leaves alone a day written since, here or by sync.
     */
    fun undo(): CreateRepetitionCommand? {
        val (old, new) = (before ?: return null) to (made ?: return null)
        return CreateRepetitionCommand(habitList, habit, date, old.value, old.notes, over = new)
    }
}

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

import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.core.commands.CreateRepetitionCommand
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitList
import org.json.JSONObject

/** What a day says: its value and note, and whether one of the server's rules wrote it. */
data class DaySaid(val value: Int, val notes: String, val auto: Boolean = false)

/**
 * xrnloop: one change to a day, as the server keeps it for 60 days (`GET /api/history`; XRNLOOP.md,
 * "Putting a day back"). [at] is when, on the server's clock; [before] is null for a day that had
 * no entry.
 */
data class Change(
    val seq: Long,
    val at: Long,
    val habit: String,
    val date: LocalDate,
    val before: DaySaid?,
    val after: DaySaid
) {
    /** Whether [habit]'s day says something else now than it did before this change. */
    fun wouldChange(habit: Habit): Boolean {
        val now = habit.originalEntries.get(date)
        val (value, notes) = before ?: NOTHING
        return now.value != value || now.notes != notes
    }

    /**
     * Gives the day back what it said before, note and all: the command a flick runs, so widgets,
     * xrnrule and the sync all hear of it as they do of one.
     */
    fun putBack(habits: HabitList, habit: Habit): CreateRepetitionCommand {
        val (value, notes) = before ?: NOTHING
        return CreateRepetitionCommand(habits, habit, date, value, notes)
    }

    companion object {
        private val NOTHING = DaySaid(Entry.UNKNOWN, "")

        fun fromJson(o: JSONObject): Change {
            val (year, month, day) = o.getString("date").split("-").map { it.toInt() }
            return Change(
                seq = o.getLong("seq"),
                at = o.getLong("at"),
                habit = o.getString("habit"),
                date = LocalDate(year, month, day),
                before = o.optJSONObject("before")?.let(::said),
                after = said(o.getJSONObject("after"))
            )
        }

        private fun said(o: JSONObject) = DaySaid(o.getInt("value"), o.optString("notes"), o.optString("auto").isNotEmpty())
    }
}

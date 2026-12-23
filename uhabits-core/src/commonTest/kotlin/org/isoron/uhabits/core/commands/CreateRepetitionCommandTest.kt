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
import org.isoron.platform.time.getToday
import org.isoron.uhabits.core.BaseUnitTest
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import kotlin.test.BeforeTest
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFalse
import kotlin.test.assertNull
import kotlin.test.assertSame
import kotlin.test.assertTrue

class CreateRepetitionCommandTest : BaseUnitTest() {
    private lateinit var command: CreateRepetitionCommand
    private lateinit var habit: Habit
    private lateinit var today: LocalDate

    @BeforeTest
    override fun setUp() {
        super.setUp()
        habit = fixtures.createShortHabit()
        habitList.add(habit)
        today = getToday()
        command = CreateRepetitionCommand(habitList, habit, today, 100, "")
    }

    @Test
    fun testExecute() {
        val entries = habit.originalEntries
        var entry = entries.get(today)
        assertEquals(Entry.YES_MANUAL, entry.value)
        command.run()
        entry = entries.get(today)
        assertEquals(100, entry.value.toLong())
    }

    // xrnloop: nothing in the app writes a note since 2026-11-15, and a new value keeps the
    // day's (XRNLOOP.md): the one it has when the command runs, not when it was made.
    @Test
    fun testANewValueKeepsTheDaysNote() {
        val write = CreateRepetitionCommand(habitList, habit, today, Entry.NO)
        habit.originalEntries.add(Entry(today, Entry.YES_MANUAL, "written by sync meanwhile"))
        write.run()
        assertEquals(Entry(today, Entry.NO, "written by sync meanwhile"), habit.originalEntries.get(today))
    }

    @Test
    fun testANoteGivenStillGoesIn() {
        habit.originalEntries.add(Entry(today, Entry.YES_MANUAL, "old"))
        CreateRepetitionCommand(habitList, habit, today, Entry.NO, "").run()
        assertEquals("", habit.originalEntries.get(today).notes)
    }

    // xrnloop: Undo after a flick (XRNLOOP.md): exactly what the day held.
    @Test
    fun testUndoGivesTheDayBackWhatItHeld() {
        for (held in listOf(Entry(today, Entry.SKIP, "ill"), Entry(today, 6250, "in the rain"), Entry(today, Entry.YES_MANUAL))) {
            habit.originalEntries.add(held)
            val write = CreateRepetitionCommand(habitList, habit, today, Entry.NO)
            write.run()
            assertTrue(write.changedTheDay)
            write.undo()!!.run()
            assertEquals(held, habit.originalEntries.get(today))
        }
    }

    @Test
    fun testUndoOnADayWithNoEntry() {
        val empty = today.minus(300)
        assertEquals(Entry.UNKNOWN, habit.originalEntries.get(empty).value)
        val write = CreateRepetitionCommand(habitList, habit, empty, Entry.YES_MANUAL)
        write.run()
        write.undo()!!.run()
        assertEquals(Entry(empty, Entry.UNKNOWN, ""), habit.originalEntries.get(empty))
    }

    @Test
    fun testUndoLeavesWhatWasWrittenSince() {
        // By sync, say: another value, or the same one, which is the other device's too now.
        for (since in listOf(Entry(today, Entry.YES_MANUAL, "from the web"), Entry(today, Entry.NO, ""))) {
            habit.originalEntries.add(Entry(today, Entry.SKIP))
            val write = CreateRepetitionCommand(habitList, habit, today, Entry.NO)
            write.run()
            habit.originalEntries.add(since)
            val undo = write.undo()!!
            undo.run()
            assertSame(since, habit.originalEntries.get(today))
            assertNull(undo.made)
            assertFalse(undo.changedTheDay)
        }
    }

    @Test
    fun testAWriteThatChangesNothing() {
        habit.originalEntries.add(Entry(today, Entry.NO, "kept"))
        val write = CreateRepetitionCommand(habitList, habit, today, Entry.NO)
        write.run()
        assertFalse(write.changedTheDay)
        assertNull(CreateRepetitionCommand(habitList, habit, today, Entry.NO).undo(), "never ran")
    }
}

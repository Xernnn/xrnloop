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

package org.isoron.uhabits.core.models.sqlite

import kotlinx.coroutines.test.runTest
import org.isoron.platform.io.Database
import org.isoron.platform.io.PreparedStatement
import org.isoron.platform.io.StepResult
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.core.BaseUnitTest.Companion.buildMemoryDatabase
import org.isoron.uhabits.core.database.EntryData
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Entry.Companion.UNKNOWN
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertFailsWith

class SQLiteEntryListTest {

    private lateinit var factory: SQLModelFactory
    private lateinit var entries: SQLiteEntryList
    private val today = LocalDate(2015, 1, 25)

    private suspend fun initTest() {
        val database = buildMemoryDatabase()
        factory = SQLModelFactory(database)
        val habitList = factory.buildHabitList()
        val habit = factory.buildHabit()
        habitList.add(habit)
        entries = habit.originalEntries as SQLiteEntryList
    }

    @Test
    fun testAddAll() = runTest {
        initTest()
        entries.add(Entry(today, 500))
        entries.addAll(listOf(Entry(today, 600), Entry(today.minus(1), 300)))
        assertEquals(Entry(today, 600), entries.get(today))
        assertEquals(Entry(today.minus(1), 300), entries.get(today.minus(1)))
        val stored = factory.entryRepository.findAllByHabitId(entries.habitId!!)
        assertEquals(listOf(600, 300), stored.map { it.value })
    }

    @Test
    fun testLoad() = runTest {
        initTest()
        val today = LocalDate(2015, 1, 25)
        factory.entryRepository.insert(
            EntryData(
                habitId = entries.habitId,
                timestamp = today.unixTime,
                value = 500
            )
        )
        factory.entryRepository.insert(
            EntryData(
                habitId = entries.habitId,
                timestamp = today.minus(5).unixTime,
                value = 300
            )
        )
        assertEquals(
            Entry(date = today, value = 500),
            entries.get(today)
        )
        assertEquals(
            Entry(date = today.minus(1), value = UNKNOWN),
            entries.get(today.minus(1))
        )
        assertEquals(
            Entry(date = today.minus(5), value = 300),
            entries.get(today.minus(5))
        )
    }

    @Test
    fun testAdd() = runTest {
        initTest()
        val habitId = entries.habitId!!

        assertEquals(0, factory.entryRepository.findAllByHabitId(habitId).size)

        val original = Entry(today, 150)
        entries.add(original)

        val all = factory.entryRepository.findAllByHabitId(habitId)
        assertEquals(1, all.size)
        assertEquals(150, all[0].value)
        assertEquals(today.unixTime, all[0].timestamp)

        val replacement = Entry(today, 90)
        entries.add(replacement)

        val all2 = factory.entryRepository.findAllByHabitId(habitId)
        assertEquals(1, all2.size)
        assertEquals(90, all2[0].value)
    }

    /** xrnloop: the app can end at any point, so the day's old mark goes only as the new one comes. */
    @Test
    fun aDayThatCannotBeWrittenKeepsWhatItHeld() = runTest {
        val database = buildMemoryDatabase()
        var full = false
        factory = SQLModelFactory(
            object : Database by database {
                override fun prepareStatement(sql: String): PreparedStatement {
                    val inner = database.prepareStatement(sql)
                    return object : PreparedStatement by inner {
                        override fun step(): StepResult {
                            check(!full || !sql.startsWith("INSERT INTO Repetitions")) { "the disk is full" }
                            return inner.step()
                        }
                    }
                }
            }
        )
        val habit = factory.buildHabit()
        factory.buildHabitList().add(habit)
        habit.originalEntries.add(Entry(today, 150))
        full = true
        assertFailsWith<IllegalStateException> { habit.originalEntries.add(Entry(today, 90)) }
        assertEquals(listOf(150), factory.entryRepository.findAllByHabitId(habit.id!!).map { it.value })
        assertEquals(150, habit.originalEntries.get(today).value)
    }
}

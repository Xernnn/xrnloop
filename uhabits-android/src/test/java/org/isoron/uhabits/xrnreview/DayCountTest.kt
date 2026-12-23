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

package org.isoron.uhabits.xrnreview

import org.isoron.platform.time.LocalDate
import org.isoron.platform.time.computeToday
import org.isoron.platform.time.resetToday
import org.isoron.platform.time.setToday
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Frequency
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.NumericalHabitType
import org.isoron.uhabits.core.models.memory.MemoryModelFactory
import org.isoron.uhabits.core.ui.screens.habits.review.Share
import org.isoron.uhabits.core.ui.screens.habits.review.dayCount
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.time.LocalDateTime
import java.time.temporal.ChronoUnit

/**
 * xrnloop: "5/8" over the list, on the samples the web app's test reads too
 * (web/test/day-count.test.mjs), so the two agree.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = android.app.Application::class)
class DayCountTest {
    private val factory = MemoryModelFactory()

    @After
    fun resetDay() = resetToday()

    @Test
    fun theSamplesTheWebAppCountsToo() {
        val samples = JSONArray(File("../web/test/day-count-cases.json").readText()).objects()
        assertEquals(11, samples.size)
        for (sample in samples) {
            val today = habitDay(sample.getString("now"), sample.getInt("dayStart"))
            setToday(today)
            val habits = sample.getJSONArray("habits").objects().map(::habit)
            assertEquals(
                sample.getString("name"),
                Share(sample.getInt("done"), sample.getInt("due")),
                dayCount(habits, today)
            )
        }
    }

    /** The app's own today with the clock at [now]: the time since then is taken off with the day's start. */
    private fun habitDay(now: String, dayStart: Int): LocalDate {
        val since = LocalDateTime.parse(now).until(LocalDateTime.now(), ChronoUnit.MINUTES).toInt()
        return computeToday(dayStart, since)
    }

    private fun habit(o: JSONObject): Habit = factory.buildHabit().apply {
        name = o.getString("name")
        type = HabitType.fromInt(o.getInt("type"))
        frequency = Frequency(o.getInt("freqNum"), o.getInt("freqDen"))
        targetType = NumericalHabitType.fromInt(o.getInt("targetType"))
        targetValue = o.getDouble("targetValue")
        isArchived = o.getBoolean("archived")
        val days = o.getJSONObject("days")
        for (date in days.keys()) {
            val (year, month, day) = date.split("-").map { it.toInt() }
            originalEntries.add(Entry(LocalDate(year, month, day), days.getInt(date)))
        }
        recompute()
    }

    private fun JSONArray.objects() = (0 until length()).map { getJSONObject(it) }
}

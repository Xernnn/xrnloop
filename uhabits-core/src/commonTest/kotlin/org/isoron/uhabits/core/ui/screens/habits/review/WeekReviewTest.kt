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
package org.isoron.uhabits.core.ui.screens.habits.review

import org.isoron.platform.time.LocalDate
import org.isoron.platform.time.setToday
import org.isoron.uhabits.core.BaseUnitTest
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Entry.Companion.NO
import org.isoron.uhabits.core.models.Entry.Companion.SKIP
import org.isoron.uhabits.core.models.Entry.Companion.YES_MANUAL
import org.isoron.uhabits.core.models.Frequency
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitType
import org.isoron.uhabits.core.models.NumericalHabitType
import org.isoron.uhabits.core.ui.screens.habits.review.DayResult.AUTO
import org.isoron.uhabits.core.ui.screens.habits.review.DayResult.MET
import org.isoron.uhabits.core.ui.screens.habits.review.DayResult.MISSED
import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull
import kotlin.test.assertSame

/**
 * The week review's figures, the same cases as the web app's (web/test/review.test.mjs), so the
 * phone and the browser agree on a week. MON is a Monday; days are counted from it.
 */
class WeekReviewTest : BaseUnitTest() {
    private val mon = LocalDate(2026, 11, 9)
    private fun day(n: Int) = mon.plus(n)

    private fun daily(name: String, position: Int, vararg days: Pair<Int, Int>): Habit =
        modelFactory.buildHabit().apply {
            this.name = name
            this.position = position
            frequency = Frequency.DAILY
            for ((n, value) in days) originalEntries.add(Entry(day(n), value))
        }

    /** Recomputes as of [today], as the app does when a habit changes. */
    private fun asOf(today: LocalDate, vararg habits: Habit): List<Habit> {
        setToday(today)
        habits.forEach { it.recompute() }
        return habits.toList()
    }

    @Test
    fun weekStartIsTheMonday() {
        assertEquals(mon, weekStart(day(0)))
        assertEquals(mon, weekStart(day(6)))
        assertEquals(mon.minus(14), weekStart(day(3), weeksBack = 2))
    }

    @Test
    fun aHabitBegunOnThursdayHasMetEveryDayItHad() {
        val read = daily("Read", 0, 3 to YES_MANUAL, 4 to YES_MANUAL, 5 to YES_MANUAL, 6 to YES_MANUAL)
        val habits = asOf(day(6), read)
        assertEquals(Share(4, 4), weekScore(habits, day(0), day(6), day(6)))
        // The week before it began counts for nothing, not as a week of misses.
        assertEquals(0, weekScore(habits, day(-7), day(-1), day(6)).possible)
    }

    @Test
    fun aDayMissedAfterTheFirstStillCounts() {
        val habits = asOf(day(6), daily("Read", 0, 3 to YES_MANUAL, 5 to YES_MANUAL))
        assertEquals(Share(2, 4), weekScore(habits, day(0), day(6), day(6)))
    }

    @Test
    fun eachHabitsDaysItsShareEachDaysShareThePerfectDaysBestAndWorst() {
        val read = daily("Read", 0, *(0..6).map { it to YES_MANUAL }.toTypedArray())
        val walk = daily("Walk", 1, 0 to YES_MANUAL, 1 to YES_MANUAL, 2 to NO, 3 to SKIP, 4 to YES_MANUAL)
        val week = weekReview(asOf(day(6), read, walk), mon, day(6))
        val (r, w) = week.rows
        assertEquals(listOf(MET, MET, DayResult.NO, DayResult.SKIP, MET, MISSED, MISSED), w.cells)
        // A skip counts neither for nor against: 3 done of 6.
        assertEquals(Share(7, 7), r.share)
        assertEquals(Share(3, 6), w.share)
        assertEquals(listOf(1.0, 1.0, 0.5, 1.0, 1.0, 0.5, 0.5), week.perDay.map { it.share.rate })
        assertEquals(Share(10, 13), week.share)
        assertEquals(4, week.perfect)
        assertEquals(7, week.daysSoFar)
        assertSame(read, week.best?.habit)
        assertSame(walk, week.worst?.habit)
        assertEquals(listOf(7, 0), week.rows.map { it.streak })
        assertSame(read, week.longest?.habit)
    }

    @Test
    fun theDaysBeforeTheFirstAndStillToComeArentCounted() {
        val read = daily("Read", 0, 2 to YES_MANUAL, 3 to YES_MANUAL, 4 to YES_MANUAL)
        val week = weekReview(asOf(day(5), read), mon, day(5))
        assertEquals(listOf(null, null, MET, MET, MET, MISSED, null), week.rows[0].cells)
        assertEquals(Share(3, 4), week.rows[0].share)
        assertEquals(listOf(null, null, 1.0, 1.0, 1.0, 0.0, null), week.perDay.map { it.share.rate })
        assertEquals(6, week.daysSoFar)
    }

    @Test
    fun onTodayAStreakThatRanToYesterdayStillRuns() {
        val read = daily("Read", 0, 2 to YES_MANUAL, 3 to YES_MANUAL, 4 to YES_MANUAL)
        // Saturday is today, not done yet: Wednesday to Friday still counts.
        assertEquals(3, weekReview(asOf(day(5), read), mon, day(5)).rows[0].streak)
        // Looked back on from the week after: Saturday was missed, so nothing ran on Sunday.
        assertEquals(0, weekReview(asOf(day(13), read), mon, day(13)).rows[0].streak)
    }

    @Test
    fun theStreakIsCountedUpToTheWeeksLastDay() {
        val read = daily("Read", 0, *(0..13).map { it to YES_MANUAL }.toTypedArray())
        assertEquals(7, weekReview(asOf(day(13), read), mon, day(13)).rows[0].streak)
    }

    @Test
    fun noWorstWhenEveryHabitDidAsWellAsTheBest() {
        val read = daily("Read", 0, 0 to YES_MANUAL)
        val walk = daily("Walk", 1, 0 to YES_MANUAL)
        val week = weekReview(asOf(day(0), read, walk), mon, day(0))
        assertSame(read, week.best?.habit)
        assertNull(week.worst)
    }

    @Test
    fun aNumberHabitsDayIsDoneWhenItsAmountMeetsTheTarget() {
        val screen = daily("Screen", 0, 0 to 1500, 1 to 3000, 2 to SKIP).apply {
            type = HabitType.NUMERICAL
            targetType = NumericalHabitType.AT_MOST
            targetValue = 2.0
        }
        val week = weekReview(asOf(day(3), screen), mon, day(3))
        assertEquals(listOf(MET, DayResult.NO, DayResult.SKIP, MISSED), week.rows[0].cells.take(4))
        assertEquals(Share(1, 3), week.rows[0].share)
    }

    @Test
    fun aNumberHabitMeetsTheDaysShareOfAWeeklyTarget() {
        val run = daily("Run", 0, 0 to 10000, 1 to 9000).apply {
            type = HabitType.NUMERICAL
            targetType = NumericalHabitType.AT_LEAST
            targetValue = 70.0
            frequency = Frequency(1, 7)
        }
        assertEquals(listOf(MET, DayResult.NO), weekReview(asOf(day(1), run), mon, day(1)).rows[0].cells.take(2))
    }

    @Test
    fun aDayAGoalCoversIsDoneAndCounts() {
        val gym = daily("Gym", 0, 0 to YES_MANUAL).apply { frequency = Frequency(1, 3) }
        val week = weekReview(asOf(day(2), gym), mon, day(2))
        assertEquals(listOf(MET, AUTO, AUTO), week.rows[0].cells.take(3))
        assertEquals(Share(3, 3), week.rows[0].share)
    }

    @Test
    fun theChangeFromTheWeekBeforeIsInWholePoints() {
        assertEquals(16, pointsChange(Share(5, 6), Share(2, 3)))
        assertEquals(-50, pointsChange(Share(1, 2), Share(1, 1)))
        assertNull(pointsChange(Share(1, 2), Share(0, 0)))
        assertNull(pointsChange(Share(0, 0), Share(1, 1)))
        assertEquals("83%", percent(Share(5, 6).rate))
        assertEquals("–", percent(null))
    }
}

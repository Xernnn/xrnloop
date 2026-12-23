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

import org.isoron.platform.time.DayOfWeek
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.NumericalHabitType
import kotlin.math.roundToInt

/*
 * xrnloop: the week review (XRNLOOP.md), the web app's Review page (web/app.js, weekReview and
 * weekScore) for the phone. Same figures, worked out the same way, so the two agree on a week:
 * weeks run Monday to Sunday, a skip counts neither for nor against, and the days before a
 * habit's first entry (a habit has no creation date; Loop's score starts there too) and the days
 * still to come aren't counted.
 */

/** One habit on one day, as the review draws it. */
enum class DayResult {
    /** Ticked by hand, or a number habit's amount meets the day's share of its target. */
    MET,

    /** Covered by a "3 times a week" goal: Loop's automatic tick. */
    AUTO,
    SKIP,

    /** Marked not done, or an amount short of the target. */
    NO,

    /** Nothing entered. */
    MISSED;

    val isDone get() = this == MET || this == AUTO
}

/** Done of possible: a share, or none when nothing could be done. */
data class Share(val done: Int, val possible: Int) {
    val rate: Double? get() = if (possible > 0) done.toDouble() / possible else null
}

/** A habit's week: each day's result (null before its first entry or still to come). */
data class HabitWeek(
    val habit: Habit,
    val cells: List<DayResult?>,
    val share: Share,
    /** The streak running at the week's last day so far. */
    val streak: Int
)

data class DayShare(val day: LocalDate, val share: Share)

data class WeekReview(
    /** Monday to Sunday. */
    val days: List<LocalDate>,
    val rows: List<HabitWeek>,
    val perDay: List<DayShare>,
    val share: Share,
    /** The habit that did best, or none if no habit had a day that counted. */
    val best: HabitWeek?,
    /** The one that did worst, only if it did worse than the best. */
    val worst: HabitWeek?,
    /** The longest streak running at the week's end, if any runs. */
    val longest: HabitWeek?,
    /** Days on which every habit that counted was done. */
    val perfect: Int,
    /** Days of the week up to today. */
    val daysSoFar: Int
)

/** The Monday of the week [weeksBack] weeks before the one holding [today]. */
fun weekStart(today: LocalDate, weeksBack: Int = 0): LocalDate =
    today.startOfWeek(DayOfWeek.MONDAY).minus(7 * weeksBack)

/** The habit's first day: its oldest computed entry, as Loop's score and streaks start there. */
fun Habit.firstDay(today: LocalDate): LocalDate =
    computedEntries.getKnown().lastOrNull()?.date?.let { if (it.isNewerThan(today)) today else it } ?: today

/**
 * A number habit's amount against the day's share of its target ("70 a week" is 10 a day), as
 * the list and the web app's `meets` have it.
 */
private fun Habit.meets(amount: Double): Boolean {
    val dayTarget = targetValue / frequency.denominator
    return when (targetType) {
        NumericalHabitType.AT_LEAST -> amount >= dayTarget
        NumericalHabitType.AT_MOST -> amount <= dayTarget
    }
}

fun dayResult(habit: Habit, day: LocalDate): DayResult {
    if (habit.isNumerical) {
        val value = habit.originalEntries.get(day).value
        return when {
            value == Entry.SKIP -> DayResult.SKIP
            value == Entry.UNKNOWN -> DayResult.MISSED
            habit.meets(if (value > 0) value / 1000.0 else 0.0) -> DayResult.MET
            else -> DayResult.NO
        }
    }
    return when (habit.computedEntries.get(day).value) {
        Entry.YES_MANUAL -> DayResult.MET
        Entry.YES_AUTO -> DayResult.AUTO
        Entry.SKIP -> DayResult.SKIP
        Entry.NO -> DayResult.NO
        else -> DayResult.MISSED
    }
}

/**
 * How many of a day's habits are done, "5/8" at the top of the list: of those due on [day]. A skip
 * leaves a habit out, and so does a goal already met without it ("3 times a week", done three
 * times: Loop's automatic tick). A habit ticked anyway counts as any other. The web app's
 * `dayCount` (web/app.js) is the same, held to web/test/day-count-cases.json with this one.
 */
fun dayCount(habits: Iterable<Habit>, day: LocalDate): Share {
    val due = habits.filter { !it.isArchived }.map { dayResult(it, day) }
        .filter { it != DayResult.SKIP && it != DayResult.AUTO }
    return Share(due.count { it.isDone }, due.size)
}

/** Done of possible habit-days from [from] to [to], for the change from the week before. */
fun weekScore(habits: List<Habit>, from: LocalDate, to: LocalDate, today: LocalDate): Share {
    var done = 0
    var possible = 0
    for (habit in habits) {
        var day = maxOf(from, habit.firstDay(today))
        while (day <= to) {
            val result = dayResult(habit, day)
            if (result != DayResult.SKIP) {
                possible++
                if (result.isDone) done++
            }
            day = day.plus(1)
        }
    }
    return Share(done, possible)
}

/**
 * The streak running on [day], counted up to that day (Loop's streaks, so a skip doesn't break
 * one). On today, one that ran to yesterday still runs, as the list's streak column counts it.
 */
fun streakAt(habit: Habit, day: LocalDate, today: LocalDate): Int {
    val streaks = habit.streaks.getBest(Int.MAX_VALUE)
    fun through(d: LocalDate) = streaks.firstOrNull { it.start <= d && d <= it.end }
    val streak = through(day) ?: (if (day == today) through(day.minus(1)) else null) ?: return 0
    return streak.start.daysUntil(minOf(streak.end, day)) + 1
}

/** The week from [start] (a Monday), as the review shows it, with [habits] in their order. */
fun weekReview(habits: List<Habit>, start: LocalDate, today: LocalDate): WeekReview {
    val days = (0 until 7).map { start.plus(it) }
    val last = minOf(start.plus(6), today)
    val rows = habits.map { habit ->
        val first = habit.firstDay(today)
        val cells = days.map { d -> if (d > today || d < first) null else dayResult(habit, d) }
        val counted = cells.filterNotNull().filter { it != DayResult.SKIP }
        HabitWeek(
            habit = habit,
            cells = cells,
            share = Share(counted.count { it.isDone }, counted.size),
            streak = if (last < start) 0 else streakAt(habit, last, today)
        )
    }
    val perDay = days.mapIndexed { i, day ->
        val counted = rows.mapNotNull { it.cells[i] }.filter { it != DayResult.SKIP }
        DayShare(day, Share(counted.count { it.isDone }, counted.size))
    }
    val ranked = rows.filter { it.share.possible > 0 }.sortedWith(
        compareByDescending<HabitWeek> { it.share.rate }
            .thenByDescending { it.share.done }
            .thenBy { it.habit.position }
    )
    val best = ranked.firstOrNull()
    val worst = ranked.lastOrNull()?.takeIf { ranked.size > 1 && it.share.rate!! < best!!.share.rate!! }
    var longest: HabitWeek? = null
    for (row in rows) if (row.streak > (longest?.streak ?: 0)) longest = row
    return WeekReview(
        days = days,
        rows = rows,
        perDay = perDay,
        share = Share(rows.sumOf { it.share.done }, rows.sumOf { it.share.possible }),
        best = best,
        worst = worst,
        longest = longest,
        perfect = perDay.count { it.share.possible > 0 && it.share.done == it.share.possible },
        daysSoFar = perDay.count { it.day <= today }
    )
}

/** A share as the review writes it: "86%", or "–" for none. */
fun percent(rate: Double?): String = if (rate == null) "–" else "${(rate * 100).roundToInt()}%"

/**
 * The change in points from the week before, as whole percents ("+5"), or none when either week
 * has nothing that counted.
 */
fun pointsChange(week: Share, before: Share): Int? {
    val now = week.rate ?: return null
    val then = before.rate ?: return null
    return (now * 100).roundToInt() - (then * 100).roundToInt()
}


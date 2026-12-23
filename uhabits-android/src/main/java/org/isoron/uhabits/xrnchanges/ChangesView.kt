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

import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.text.format.DateUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.R
import org.isoron.uhabits.activities.habits.list.views.CheckmarkButtonView
import org.isoron.uhabits.activities.habits.list.views.toShortString
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.models.HabitList
import org.isoron.uhabits.core.models.NumericalHabitType
import org.isoron.uhabits.utils.InterfaceUtils
import org.isoron.uhabits.utils.StyledResources
import org.isoron.uhabits.xrnlook.XrnFonts
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import kotlin.math.roundToInt

/**
 * xrnloop: the page of changes (XRNLOOP.md, "Putting a day back"), drawn as the web app's is on a
 * phone's width (web/app.js changesView): a card for each day changes were made on, newest first,
 * and in it each change's habit, the day it is about, before → after as the list draws a day, the
 * time, and Put back where that would change something. [colorOf] gives a habit's colour in the
 * current theme.
 */
class ChangesView(
    context: Context,
    private val colorOf: (Habit) -> Int
) : LinearLayout(context) {

    var onHabit: (Habit) -> Unit = {}
    var onPutBack: (Change, Habit) -> Unit = { _, _ -> }
    var onMore: () -> Unit = {}
    var onRetry: () -> Unit = {}

    private val res = StyledResources(context)
    private val text = res.getColor(R.attr.contrast100)
    private val muted = res.getColor(R.attr.contrast60)
    private val faint = res.getColor(R.attr.contrast40)
    private val card = res.getColor(R.attr.cardBgColor)
    private val edge = res.getColor(R.attr.xrnRowEdge)
    private val surface2 = res.getColor(R.attr.highlightedBackgroundColor)
    private val regular = XrnFonts.regular(context)
    private val bold = XrnFonts.bold(context)
    private val awesome = InterfaceUtils.getFontAwesome(context)
    private val clock = SimpleDateFormat("HH:mm", Locale.getDefault())

    init {
        orientation = VERTICAL
        setPadding(dp(12), dp(4), dp(12), dp(24))
    }

    /** [changes] is null until the server has answered; [trouble] is a string for why it hasn't. */
    fun show(changes: List<Change>?, habits: HabitList, more: Boolean, trouble: Int?, now: Long = System.currentTimeMillis()) {
        removeAllViews()
        // Deleted here before the server heard: there is no day to put back.
        val shown = changes.orEmpty().mapNotNull { c -> habits.getByUUID(c.habit)?.let { c to it } }
        for ((day, made) in shown.groupBy { dayOf(it.first.at) }) {
            addView(dayCard(day, made, now), LayoutParams(MATCH, WRAP).apply { topMargin = dp(10) })
        }
        when {
            trouble != null -> {
                addView(message(trouble))
                addView(centred(pill(R.string.xrnchanges_retry) { onRetry() }))
            }
            changes == null -> addView(ProgressBar(context), LayoutParams(MATCH, dp(32)).apply { topMargin = dp(48) })
            more -> addView(centred(pill(R.string.xrnchanges_more) { onMore() }))
            shown.isEmpty() -> addView(message(R.string.xrnchanges_none))
        }
    }

    private fun dayCard(day: LocalDate, made: List<Pair<Change, Habit>>, now: Long) = LinearLayout(context).apply {
        orientation = VERTICAL
        background = round(card, dp(20).toFloat(), edge)
        setPadding(dp(14), dp(14), dp(14), dp(4))
        val today = dayOf(now)
        val date = date(day, DateUtils.FORMAT_SHOW_WEEKDAY or DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_NO_YEAR)
        val title = when (day) {
            today -> "${context.getString(R.string.today)} · $date"
            today.minus(1) -> "${context.getString(R.string.xrnchanges_yesterday)} · $date"
            else -> date
        }
        addView(label(title.uppercase(), 11.5f, muted, bold).apply { letterSpacing = 0.06f })
        made.forEachIndexed { i, (change, habit) ->
            if (i > 0) addView(View(context).apply { setBackgroundColor(edge) }, LayoutParams(MATCH, dp(1)))
            addView(row(change, habit), LayoutParams(MATCH, WRAP))
        }
    }

    private fun row(change: Change, habit: Habit) = LinearLayout(context).apply {
        gravity = Gravity.CENTER_VERTICAL
        minimumHeight = dp(68)
        setPadding(0, dp(6), 0, dp(6))
        val color = colorOf(habit)
        val about = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(
                label(habit.name.ifEmpty { context.getString(R.string.xrnreview_untitled) }, 15.5f, color).apply {
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    setOnClickListener { onHabit(habit) }
                }
            )
            val day = date(change.date, DateUtils.FORMAT_SHOW_WEEKDAY or DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_NO_YEAR or DateUtils.FORMAT_ABBREV_ALL)
            addView(label(day, 13f, muted), LayoutParams(WRAP, WRAP).apply { topMargin = dp(2) })
        }
        val what = LinearLayout(context).apply {
            gravity = Gravity.CENTER
            addView(side(habit, change.before, color), LayoutParams(dp(50), dp(48)))
            addView(label("→", 14f, muted))
            addView(side(habit, change.after, color), LayoutParams(dp(50), dp(48)))
            contentDescription = "${word(habit, change.before)} → ${word(habit, change.after)}"
        }
        val action = LinearLayout(context).apply {
            orientation = VERTICAL
            gravity = Gravity.END
            addView(label(clock.format(Date(change.at)), 13f, muted), LayoutParams(WRAP, WRAP))
            if (change.wouldChange(habit)) {
                addView(pill(R.string.xrnchanges_put_back) { onPutBack(change, habit) }, LayoutParams(WRAP, WRAP).apply { topMargin = dp(4) })
            }
        }
        addView(about, LayoutParams(0, WRAP, 1f))
        addView(what, LayoutParams(WRAP, WRAP).apply { marginStart = dp(6) })
        addView(action, LayoutParams(dp(88), WRAP).apply { marginStart = dp(4) })
    }

    /** One side of a change, as the list draws a day that says it, with the bolt where a rule wrote it. */
    private fun side(habit: Habit, said: DaySaid?, color: Int) = FrameLayout(context).apply {
        val value = said?.value ?: Entry.UNKNOWN
        val ink: Int
        val face: View
        if (habit.isNumerical && value >= 0 && value != Entry.SKIP) {
            ink = if (meets(habit, value / 1000.0)) color else muted
            face = LinearLayout(context).apply {
                orientation = VERTICAL
                gravity = Gravity.CENTER
                addView(label((value / 1000.0).toShortString(), 14f, ink, bold).apply { gravity = Gravity.CENTER })
                if (habit.unit.isNotEmpty()) {
                    addView(
                        label(habit.unit, 10.5f, ink).apply {
                            gravity = Gravity.CENTER
                            maxLines = 1
                            ellipsize = TextUtils.TruncateAt.END
                        }
                    )
                }
            }
        } else {
            val (glyph, tint) = when (value) {
                Entry.YES_MANUAL, Entry.YES_AUTO -> R.string.fa_check to color
                Entry.SKIP -> R.string.fa_skipped to color
                Entry.NO -> R.string.fa_times to muted
                else -> R.string.fa_question to faint
            }
            ink = tint
            face = label(context.getString(glyph), 16f, ink, awesome).apply { gravity = Gravity.CENTER }
        }
        addView(face, FrameLayout.LayoutParams(MATCH, MATCH))
        if (said?.auto == true) {
            addView(
                label(CheckmarkButtonView.BOLT, 8f, ink, awesome),
                FrameLayout.LayoutParams(WRAP, WRAP, Gravity.TOP or Gravity.END).apply { setMargins(0, dp(5), dp(4), 0) }
            )
        }
    }

    /** As the list colours an amount (NumberButtonView). */
    private fun meets(habit: Habit, amount: Double): Boolean {
        val target = habit.targetValue / habit.frequency.denominator
        return if (habit.targetType == NumericalHabitType.AT_LEAST) amount >= target else amount <= target
    }

    /** A side for TalkBack: "Done", "6 km", "Not entered". */
    private fun word(habit: Habit, said: DaySaid?): String = dayWord(context, habit, said?.value ?: Entry.UNKNOWN)

    // ---- small parts ----------------------------------------------------------------------

    private fun date(day: LocalDate, flags: Int) = DateUtils.formatDateTime(context, day.unixTime, flags or DateUtils.FORMAT_UTC)

    /** The day on this phone's clock a change was made on. */
    private fun dayOf(ms: Long): LocalDate {
        val at = Calendar.getInstance().apply { timeInMillis = ms }
        return LocalDate(at.get(Calendar.YEAR), at.get(Calendar.MONTH) + 1, at.get(Calendar.DAY_OF_MONTH))
    }

    private fun message(s: Int) = label(context.getString(s), 15f, muted).apply {
        gravity = Gravity.CENTER
        setPadding(0, dp(48), 0, dp(4))
    }

    private fun centred(view: View) = FrameLayout(context).apply {
        setPadding(0, dp(12), 0, 0)
        addView(view, FrameLayout.LayoutParams(WRAP, WRAP, Gravity.CENTER_HORIZONTAL))
    }

    private fun pill(s: Int, press: () -> Unit) = label(context.getString(s), 13f, text, bold).apply {
        background = round(surface2, dp(18).toFloat())
        gravity = Gravity.CENTER
        maxLines = 1
        minHeight = dp(36)
        setPadding(dp(12), 0, dp(12), 0)
        setOnClickListener { press() }
    }

    private fun label(s: CharSequence, sp: Float, color: Int, face: Typeface? = regular) = TextView(context).apply {
        text = s
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        setTextColor(color)
        typeface = face
        includeFontPadding = false
        setPadding(0, dp(1), 0, dp(1))
    }

    private fun round(color: Int, radius: Float, stroke: Int? = null) = GradientDrawable().apply {
        cornerRadius = radius
        setColor(color)
        if (stroke != null) setStroke(dp(1), stroke)
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).roundToInt()

    companion object {
        private const val MATCH = LayoutParams.MATCH_PARENT
        private const val WRAP = LayoutParams.WRAP_CONTENT
    }
}

/** What a day holding [value] says, in words: "Done", "6 km", "Not entered". */
fun dayWord(context: Context, habit: Habit, value: Int): String {
    if (habit.isNumerical && value >= 0 && value != Entry.SKIP) return "${(value / 1000.0).toShortString()} ${habit.unit}".trim()
    return context.getString(
        when (value) {
            Entry.YES_MANUAL, Entry.YES_AUTO -> R.string.xrnreview_result_done
            Entry.SKIP -> R.string.xrnreview_result_skip
            Entry.NO -> R.string.xrnreview_result_no
            else -> R.string.xrnreview_result_missed
        }
    )
}

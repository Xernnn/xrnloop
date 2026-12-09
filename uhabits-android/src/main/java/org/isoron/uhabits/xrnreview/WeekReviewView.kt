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

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextUtils
import android.text.format.DateUtils
import android.text.style.ForegroundColorSpan
import android.text.style.RelativeSizeSpan
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import org.isoron.platform.time.JavaLocalDateFormatter
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.R
import org.isoron.uhabits.activities.habits.list.views.toShortString
import org.isoron.uhabits.core.models.Habit
import org.isoron.uhabits.core.ui.screens.habits.list.isMarkedDay
import org.isoron.uhabits.core.ui.screens.habits.review.DayResult
import org.isoron.uhabits.core.ui.screens.habits.review.HabitWeek
import org.isoron.uhabits.core.ui.screens.habits.review.Share
import org.isoron.uhabits.core.ui.screens.habits.review.WeekReview
import org.isoron.uhabits.core.ui.screens.habits.review.percent
import org.isoron.uhabits.core.ui.screens.habits.review.pointsChange
import org.isoron.uhabits.utils.InterfaceUtils
import org.isoron.uhabits.utils.StyledResources
import org.isoron.uhabits.xrnlook.XrnFonts
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * xrnloop: the week review's page (XRNLOOP.md), drawn as the web app's Review page is on a
 * phone's width (web/app.js reviewView, web/style.css under 700px): the week with ‹ ›, the
 * figures (the share done with its change from the week before, the perfect days, the best and
 * worst habit, the longest streak), then the habits × the week as blocks in each habit's colour
 * with each habit's share, and each day's share under them. xrnrule's side of the web page isn't
 * here: its event log is on the server, not on the phone.
 *
 * Only figures and short labels. [colorOf] gives a habit's colour in the current theme.
 */
class WeekReviewView(
    context: Context,
    private val colorOf: (Habit) -> Int
) : LinearLayout(context) {

    /** Asked for another week: how many weeks back from this one. */
    var onWeek: (Int) -> Unit = {}

    /** A habit's name was tapped. */
    var onHabit: (Habit) -> Unit = {}

    private val res = StyledResources(context)
    private val text = res.getColor(R.attr.contrast100)
    private val muted = res.getColor(R.attr.contrast60)
    private val line = res.getColor(R.attr.contrast40)
    private val card = res.getColor(R.attr.cardBgColor)
    private val edge = res.getColor(R.attr.xrnRowEdge)
    private val surface2 = res.getColor(R.attr.highlightedBackgroundColor)
    private val accent = res.getColor(R.attr.colorAccent)
    private val down = ContextCompat.getColor(context, R.color.xrn_error)
    private val regular = XrnFonts.regular(context)
    private val bold = XrnFonts.bold(context)
    private val awesome = InterfaceUtils.getFontAwesome(context)
    private val dates = JavaLocalDateFormatter(Locale.getDefault())

    init {
        orientation = VERTICAL
        val pad = dp(12)
        setPadding(pad, dp(4), pad, dp(24))
    }

    fun setWeek(week: WeekReview, before: Share, weeksBack: Int, today: LocalDate) {
        removeAllViews()
        addView(weekNav(week, weeksBack))
        if (week.rows.isEmpty()) {
            addView(
                label(context.getString(R.string.xrnreview_no_habits), 15f, muted).apply {
                    gravity = Gravity.CENTER
                    setPadding(0, dp(48), 0, 0)
                }
            )
            return
        }
        addView(summary(week, before))
        addView(habitWeek(week, today), LayoutParams(MATCH, WRAP).apply { topMargin = dp(12) })
    }

    // ---- the week and ‹ › -----------------------------------------------------------------

    private fun weekNav(week: WeekReview, weeksBack: Int): View {
        val start = week.days.first()
        val range = DateUtils.formatDateRange(
            context,
            start.unixTime,
            week.days.last().unixTime + 1,
            DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_ABBREV_MONTH or DateUtils.FORMAT_NO_YEAR or DateUtils.FORMAT_UTC
        )
        val which = when (weeksBack) {
            0 -> context.getString(R.string.xrnreview_this_week)
            1 -> context.getString(R.string.xrnreview_last_week)
            else -> context.resources.getQuantityString(R.plurals.xrnreview_weeks_ago, weeksBack, weeksBack)
        }
        val title = LinearLayout(context).apply {
            orientation = VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            addView(label(range, 20f, text, bold).apply { gravity = Gravity.CENTER_HORIZONTAL })
            addView(label(which, 13f, muted).apply { gravity = Gravity.CENTER_HORIZONTAL })
        }
        return LinearLayout(context).apply {
            gravity = Gravity.CENTER
            setPadding(0, dp(4), 0, dp(4))
            addView(arrow(R.drawable.xrn_ic_chevron_left, R.string.xrnreview_week_before, true) { onWeek(weeksBack + 1) })
            addView(title, LayoutParams(dp(190), WRAP))
            addView(arrow(R.drawable.xrn_ic_chevron_right, R.string.xrnreview_week_after, weeksBack > 0) { onWeek(weeksBack - 1) })
        }
    }

    private fun arrow(icon: Int, description: Int, enabled: Boolean, go: () -> Unit) = ImageButton(context).apply {
        setImageResource(icon)
        setColorFilter(text)
        if (!enabled) alpha = 0.35f
        contentDescription = context.getString(description)
        background = round(surface2, dp(22).toFloat())
        isEnabled = enabled
        if (enabled) setOnClickListener { go() } else importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        layoutParams = LayoutParams(dp(44), dp(44))
    }

    // ---- the figures --------------------------------------------------------------------------

    private fun summary(week: WeekReview, before: Share): View {
        val delta = pointsChange(week.share, before)
        val ring = FrameLayout(context).apply {
            addView(ShareRing(context, week.share.rate ?: 0.0, accent, surface2), FrameLayout.LayoutParams(dp(72), dp(72)))
            addView(label(percent(week.share.rate), 17f, text, bold).apply { gravity = Gravity.CENTER }, FrameLayout.LayoutParams(dp(72), dp(72)))
        }
        val figures = LinearLayout(context).apply {
            orientation = VERTICAL
            addView(caps(R.string.xrnreview_done))
            addView(figure(if (week.share.possible > 0) "${week.share.done}/${week.share.possible}" else "–"))
            if (delta != null) {
                val sign = if (delta > 0) "+" else if (delta < 0) "−" else "±"
                val color = if (delta > 0) accent else if (delta < 0) down else muted
                addView(label(context.getString(R.string.xrnreview_points, sign, abs(delta)), 13f, color, bold))
            }
        }
        val main = tile().apply {
            orientation = HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            addView(ring)
            addView(figures, LayoutParams(WRAP, WRAP).apply { marginStart = dp(16) })
        }
        val perfect = tile().apply {
            addView(caps(R.string.xrnreview_perfect_days))
            addView(figure(if (week.share.possible > 0) withSmall("${week.perfect}", "/${week.daysSoFar}") else "–"))
        }
        val streak = { row: HabitWeek -> withSmall("${row.streak}", context.getString(R.string.xrnreview_days_short)) }
        return LinearLayout(context).apply {
            orientation = VERTICAL
            addView(main, LayoutParams(MATCH, WRAP))
            addView(pair(perfect, named(R.string.xrnreview_best, week.best) { percent(it.share.rate) }))
            addView(pair(named(R.string.xrnreview_worst, week.worst) { percent(it.share.rate) }, named(R.string.xrnreview_longest_streak, week.longest, streak)))
        }
    }

    private fun pair(a: View, b: View) = LinearLayout(context).apply {
        layoutParams = LayoutParams(MATCH, WRAP).apply { topMargin = dp(10) }
        addView(a, LayoutParams(0, MATCH, 1f))
        addView(b, LayoutParams(0, MATCH, 1f).apply { marginStart = dp(10) })
    }

    /** A tile naming a habit in its colour, with a figure; "–" when there's none. */
    private fun named(title: Int, row: HabitWeek?, figure: (HabitWeek) -> CharSequence) = tile().apply {
        addView(caps(title))
        if (row == null) {
            addView(figure("–").apply { setTextColor(line) })
            return@apply
        }
        val name = row.habit.name.ifEmpty { context.getString(R.string.xrnreview_untitled) }
        addView(
            label(name, 15f, colorOf(row.habit), bold).apply {
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                setOnClickListener { onHabit(row.habit) }
            }
        )
        addView(figure(figure(row)).apply { setTextSize(TypedValue.COMPLEX_UNIT_SP, 19f) })
    }

    private fun tile() = LinearLayout(context).apply {
        orientation = VERTICAL
        gravity = Gravity.CENTER_VERTICAL
        background = round(card, dp(20).toFloat(), edge)
        setPadding(dp(16), dp(14), dp(16), dp(14))
    }

    // ---- the habits × the week ------------------------------------------------------------

    private fun habitWeek(week: WeekReview, today: LocalDate): View {
        val cardView = LinearLayout(context).apply {
            orientation = VERTICAL
            background = round(card, dp(20).toFloat(), edge)
            setPadding(dp(10), dp(12), dp(10), dp(10))
        }
        val width = resources.displayMetrics.widthPixels - 2 * dp(12) - 2 * dp(10)
        val cell = ((width - dp(SHARE_DP) - dp(64)) / 7).coerceIn(dp(26), dp(40))

        // The heads: each day's weekday and number, today marked as on the list.
        cardView.addView(
            row().apply {
                addView(View(context), LayoutParams(0, 1, 1f))
                for (day in week.days) addView(dayHead(day, today), LayoutParams(cell, WRAP))
                addView(
                    caps(R.string.xrnreview_done).apply {
                        gravity = Gravity.END
                        setTextSize(TypedValue.COMPLEX_UNIT_SP, 11f)
                    },
                    LayoutParams(dp(SHARE_DP), WRAP)
                )
            }
        )
        for (habitRow in week.rows) cardView.addView(habitLine(habitRow, week.days, cell))

        // Each day's share of the habits done, as a bar, and the whole week's.
        cardView.addView(
            View(context).apply { setBackgroundColor(line) },
            LayoutParams(MATCH, dp(1)).apply {
                topMargin = dp(8)
                bottomMargin = dp(10)
            }
        )
        cardView.addView(
            row().apply {
                gravity = Gravity.BOTTOM
                addView(caps(R.string.xrnreview_all).apply { setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f) }, LayoutParams(0, WRAP, 1f))
                for (p in week.perDay) {
                    addView(
                        LinearLayout(context).apply {
                            orientation = VERTICAL
                            gravity = Gravity.CENTER_HORIZONTAL
                            val full = p.share.rate == 1.0
                            addView(
                                DayShareBar(context, p.share.rate, if (full) accent else ColorUtils.setAlphaComponent(accent, 0xB3), surface2).apply {
                                    if (p.share.rate == null) alpha = 0.4f
                                },
                                LayoutParams(minOf(dp(22), cell - dp(6)), dp(54))
                            )
                            addView(
                                label(if (p.share.rate == null) "" else percent(p.share.rate), 10.5f, muted, bold).apply {
                                    gravity = Gravity.CENTER
                                    maxLines = 1
                                },
                                LayoutParams(cell, WRAP).apply { topMargin = dp(4) }
                            )
                            contentDescription = if (p.share.possible > 0) "${p.share.done}/${p.share.possible}" else null
                        },
                        LayoutParams(cell, WRAP)
                    )
                }
                addView(label(percent(week.share.rate), 16f, text, bold).apply { gravity = Gravity.END }, LayoutParams(dp(SHARE_DP), WRAP).apply { bottomMargin = dp(20) })
            }
        )
        return cardView
    }

    private fun dayHead(day: LocalDate, today: LocalDate) = LinearLayout(context).apply {
        orientation = VERTICAL
        gravity = Gravity.CENTER_HORIZONTAL
        val isToday = day == today
        addView(
            label(dates.shortWeekdayName(day).uppercase(), 10f, if (isToday) text else muted, bold).apply {
                letterSpacing = 0.05f
                maxLines = 1
            }
        )
        addView(
            label(day.day.toString(), 15f, if (isToday) text else muted, bold).apply {
                gravity = Gravity.CENTER
                if (day.isMarkedDay()) {
                    setTextColor(accent)
                    background = round(ColorUtils.setAlphaComponent(accent, 0x40), dp(10).toFloat())
                }
            },
            LayoutParams(dp(26), dp(20))
        )
        addView(
            View(context).apply {
                background = round(if (isToday) accent else 0, dp(2).toFloat())
            },
            LayoutParams(dp(18), dp(3)).apply { topMargin = dp(2) }
        )
        if (day > today) alpha = 0.5f
    }

    private fun habitLine(row: HabitWeek, days: List<LocalDate>, cell: Int) = row().apply {
        val color = colorOf(row.habit)
        val name = row.habit.name.ifEmpty { context.getString(R.string.xrnreview_untitled) }
        addView(
            label(name, 14.5f, color).apply {
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                setPadding(0, 0, dp(6), 0)
                setOnClickListener { onHabit(row.habit) }
            },
            LayoutParams(0, WRAP, 1f)
        )
        for (i in days.indices) addView(weekCell(row, i, days[i], color), LayoutParams(cell, dp(34)))
        addView(
            label(percent(row.share.rate), 13f, text, bold).apply {
                gravity = Gravity.END
                contentDescription = if (row.share.possible > 0) "${percent(row.share.rate)}, ${row.share.done}/${row.share.possible}" else null
            },
            LayoutParams(dp(SHARE_DP), WRAP)
        )
    }

    /** One day: a block in the habit's colour, joined to the days beside it when both are done. */
    private fun weekCell(row: HabitWeek, i: Int, day: LocalDate, color: Int): View {
        val result = row.cells[i] ?: return View(context)
        val doneish = { r: DayResult? -> r != null && (r.isDone || r == DayResult.SKIP) }
        val joinLeft = doneish(result) && doneish(row.cells.getOrNull(i - 1))
        val joinRight = doneish(result) && doneish(row.cells.getOrNull(i + 1))
        val onColor = if (ColorUtils.calculateLuminance(color) > 0.19) 0xFF18181B.toInt() else 0xFFFFFFFF.toInt()
        val (fill, ink) = when (result) {
            DayResult.MET -> color to onColor
            DayResult.AUTO -> ColorUtils.setAlphaComponent(color, 0x61) to color
            DayResult.SKIP -> ColorUtils.setAlphaComponent(color, 0x2E) to color
            DayResult.NO -> surface2 to muted
            DayResult.MISSED -> 0 to muted
        }
        val r = dp(8).toFloat()
        val radii = floatArrayOf(
            if (joinLeft) 0f else r,
            if (joinLeft) 0f else r,
            if (joinRight) 0f else r,
            if (joinRight) 0f else r,
            if (joinRight) 0f else r,
            if (joinRight) 0f else r,
            if (joinLeft) 0f else r,
            if (joinLeft) 0f else r
        )
        val block = GradientDrawable().apply {
            cornerRadii = radii
            setColor(fill)
            if (result == DayResult.MISSED) setStroke((1.5f * resources.displayMetrics.density).roundToInt(), line)
        }
        val side = (1.5f * resources.displayMetrics.density).roundToInt()
        return TextView(context).apply {
            background = InsetDrawable(block, if (joinLeft) 0 else side, dp(3), if (joinRight) 0 else side, dp(3))
            gravity = Gravity.CENTER
            setTextColor(ink)
            maxLines = 1
            val amount = row.habit.isNumerical && result != DayResult.SKIP && result != DayResult.MISSED
            if (amount) {
                typeface = bold
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f)
                text = (row.habit.originalEntries.get(day).value.coerceAtLeast(0) / 1000.0).toShortString()
            } else if (result != DayResult.MISSED) {
                typeface = awesome
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                text = context.getString(
                    when (result) {
                        DayResult.SKIP -> R.string.fa_skipped
                        DayResult.NO -> R.string.fa_times
                        else -> R.string.fa_check
                    }
                )
            }
            contentDescription = context.getString(
                R.string.xrnreview_day_result,
                DateUtils.formatDateTime(context, day.unixTime, DateUtils.FORMAT_SHOW_WEEKDAY or DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_ABBREV_ALL or DateUtils.FORMAT_UTC),
                context.getString(RESULT_WORDS.getValue(result))
            )
        }
    }

    // ---- small parts ----------------------------------------------------------------------

    private fun row() = LinearLayout(context).apply {
        orientation = HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
        layoutParams = LayoutParams(MATCH, WRAP)
    }

    private fun label(s: CharSequence, sp: Float, color: Int, face: Typeface = regular) = TextView(context).apply {
        text = s
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        setTextColor(color)
        typeface = face
        includeFontPadding = false
        setPadding(0, dp(1), 0, dp(1))
    }

    private fun caps(text: Int) = label(context.getString(text).uppercase(), 11.5f, muted, bold).apply { letterSpacing = 0.06f }

    private fun figure(s: CharSequence) = label(s, 22f, text, bold).apply { fontFeatureSettings = "tnum" }

    /** "4/7" with "/7" smaller and muted. */
    private fun withSmall(big: String, small: String): CharSequence = SpannableStringBuilder(big).apply {
        val at = length
        append(small)
        setSpan(RelativeSizeSpan(0.6f), at, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        setSpan(ForegroundColorSpan(muted), at, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
    }

    private fun round(color: Int, radius: Float, stroke: Int? = null): Drawable = GradientDrawable().apply {
        cornerRadius = radius
        setColor(color)
        if (stroke != null) setStroke(dp(1), stroke)
    }

    private fun dp(value: Int) = (value * resources.displayMetrics.density).roundToInt()

    /** A ring for the week's share, in the accent on a faint track. */
    private class ShareRing(context: Context, private val share: Double, color: Int, track: Int) : View(context) {
        private val thickness = 9 * resources.displayMetrics.density
        private val trackPaint = stroke(track)
        private val arcPaint = stroke(color)
        private val oval = RectF()

        private fun stroke(c: Int) = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.STROKE
            strokeWidth = thickness
            strokeCap = Paint.Cap.ROUND
            this.color = c
        }

        override fun onDraw(canvas: Canvas) {
            oval.set(thickness / 2, thickness / 2, width - thickness / 2, height - thickness / 2)
            canvas.drawOval(oval, trackPaint)
            if (share > 0) canvas.drawArc(oval, -90f, (360 * share).toFloat(), false, arcPaint)
        }
    }

    /** A day's share as a column filled from the bottom, rounded as the web's bars are. */
    private class DayShareBar(context: Context, private val share: Double?, color: Int, track: Int) : View(context) {
        private val radius = 7 * resources.displayMetrics.density
        private val trackPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { this.color = track }
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { this.color = color }
        private val rect = RectF()

        override fun onDraw(canvas: Canvas) {
            rect.set(0f, 0f, width.toFloat(), height.toFloat())
            canvas.drawRoundRect(rect, radius, radius, trackPaint)
            val fill = ((share ?: 0.0) * height).toFloat()
            if (fill <= 0f) return
            canvas.save()
            canvas.clipRect(0f, height - fill, width.toFloat(), height.toFloat())
            canvas.drawRoundRect(rect, radius, radius, fillPaint)
            canvas.restore()
        }
    }

    companion object {
        private const val MATCH = LayoutParams.MATCH_PARENT
        private const val WRAP = LayoutParams.WRAP_CONTENT
        private const val SHARE_DP = 46

        private val RESULT_WORDS = mapOf(
            DayResult.MET to R.string.xrnreview_result_done,
            DayResult.AUTO to R.string.xrnreview_result_auto,
            DayResult.SKIP to R.string.xrnreview_result_skip,
            DayResult.NO to R.string.xrnreview_result_no,
            DayResult.MISSED to R.string.xrnreview_result_missed
        )
    }
}

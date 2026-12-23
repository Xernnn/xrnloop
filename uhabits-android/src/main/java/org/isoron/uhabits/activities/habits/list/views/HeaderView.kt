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

package org.isoron.uhabits.activities.habits.list.views

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.text.TextPaint
import android.view.View.MeasureSpec.EXACTLY
import org.isoron.platform.time.JavaLocalDateFormatter
import org.isoron.platform.time.getToday
import org.isoron.uhabits.R
import org.isoron.uhabits.activities.common.views.ScrollableChart
import org.isoron.uhabits.core.preferences.Preferences
import org.isoron.uhabits.core.ui.screens.habits.list.isMarkedDay
import org.isoron.uhabits.core.ui.screens.habits.review.Share
import org.isoron.uhabits.core.utils.MidnightTimer
import org.isoron.uhabits.utils.dim
import org.isoron.uhabits.utils.dp
import org.isoron.uhabits.utils.isRTL
import org.isoron.uhabits.utils.sres
import org.isoron.uhabits.utils.toMeasureSpec
import org.isoron.uhabits.xrnlook.XrnFonts
import java.util.Locale

class HeaderView(
    context: Context,
    val prefs: Preferences,
    val midnightTimer: MidnightTimer
) : ScrollableChart(context),
    Preferences.Listener,
    MidnightTimer.MidnightListener {

    private var drawer = Drawer()

    var buttonCount: Int = 0
        set(value) {
            field = value
            requestLayout()
        }

    /** xrnloop: today's habits done, of those due: "5/8" over the names (XRNLOOP.md). */
    var todayCount = Share(0, 0)
        set(value) {
            if (field == value) return
            field = value
            contentDescription = countText()?.let { "${context.getString(R.string.today)} $it" }
            invalidate()
        }

    /** Nothing on a day with no habit due. */
    private fun countText(): String? = todayCount.takeIf { it.possible > 0 }?.let { "${it.done}/${it.possible}" }

    init {
        setScrollerBucketSize(dim(R.dimen.checkmarkWidth).toInt())
        setBackgroundColor(sres.getColor(R.attr.headerBackgroundColor))
    }

    override fun atMidnight() {
        post { invalidate() }
    }

    override fun onCheckmarkSequenceChanged() {
        updateScrollDirection()
        postInvalidate()
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        updateScrollDirection()
        prefs.addListener(this)
        midnightTimer.addListener(this)
    }

    override fun onDetachedFromWindow() {
        midnightTimer.removeListener(this)
        prefs.removeListener(this)
        super.onDetachedFromWindow()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        drawer.draw(canvas)
    }

    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val height = dim(R.dimen.checkmarkHeight)
        setMeasuredDimension(widthMeasureSpec, height.toMeasureSpec(EXACTLY))
    }

    private fun updateScrollDirection() {
        var direction = -1
        if (prefs.isCheckmarkSequenceReversed) direction *= -1
        if (isRTL()) direction *= -1
        setScrollDirection(direction)
    }

    private companion object {
        /** How strong the marker's fill is: the accent at a quarter. */
        const val MARK_FILL_ALPHA = 0x40 shl 24
        const val COUNT_INSET_DP = 8f
    }

    private inner class Drawer {
        private val rect = RectF()
        private val dateFormatter = JavaLocalDateFormatter(Locale.getDefault())
        private val paint = TextPaint().apply {
            color = Color.BLACK
            isAntiAlias = true
            textSize = dim(R.dimen.tinyTextSize)
            textAlign = Paint.Align.CENTER
            typeface = XrnFonts.bold(context) // xrnloop: MiSans (XRNLOOP.md)
            color = sres.getColor(R.attr.contrast60)
        }

        // xrnloop: the 1st and the 15th wear a marker behind their number (XRNLOOP.md).
        private val markRect = RectF()
        private val markPaint = Paint().apply { isAntiAlias = true }

        private val countPaint = TextPaint().apply {
            isAntiAlias = true
            textSize = dim(R.dimen.regularTextSize)
            typeface = XrnFonts.bold(context)
            color = sres.getColor(R.attr.contrast100)
        }

        fun draw(canvas: Canvas) {
            val today = getToday()
            val width = dim(R.dimen.checkmarkWidth)
            val height = dim(R.dimen.checkmarkHeight)
            val isReversed = prefs.isCheckmarkSequenceReversed

            val em = paint.measureText("m")

            countText()?.let { text ->
                // Where the rows' rings start, on the days' own line.
                val x = dp(HabitCardView.ROW_MARGIN_DP + COUNT_INSET_DP)
                countPaint.textAlign = if (isRTL()) Paint.Align.RIGHT else Paint.Align.LEFT
                canvas.drawText(text, if (isRTL()) canvas.width - x else x, height / 2 + 1.25f * em, countPaint)
            }

            repeat(buttonCount) { index ->
                rect.set(0f, 0f, width, height)
                rect.offset(canvas.width.toFloat() - dp(HabitCardView.ROW_MARGIN_DP), 0f)

                if (isReversed) {
                    rect.offset(-(index + 1) * width, 0f)
                } else {
                    rect.offset((index - buttonCount) * width, 0f)
                }

                if (isRTL()) {
                    rect.set(
                        canvas.width - rect.right,
                        rect.top,
                        canvas.width - rect.left,
                        rect.bottom
                    )
                }

                val date = today.minus(index + dataOffset)
                // xrnloop: today stands out from the days behind it (XRNLOOP.md).
                paint.color = sres.getColor(if (index + dataOffset == 0) R.attr.contrast100 else R.attr.contrast60)
                val dayOfWeek = dateFormatter.shortWeekdayName(date).uppercase()
                val dayOfMonth = date.day.toString()
                val y1 = rect.centerY() - 0.25 * em
                val y2 = rect.centerY() + 1.25 * em
                canvas.drawText(dayOfWeek, rect.centerX(), y1.toFloat(), paint)
                if (date.isMarkedDay()) {
                    // Only the number: the weekday keeps its colour, and today its brightness.
                    val accent = sres.getColor(R.attr.colorAccent)
                    val middle = y2.toFloat() + (paint.ascent() + paint.descent()) / 2
                    markRect.set(rect.centerX() - 1.1f * em, middle - 0.8f * em, rect.centerX() + 1.1f * em, middle + 0.8f * em)
                    markPaint.color = accent and 0x00FFFFFF or MARK_FILL_ALPHA
                    canvas.drawRoundRect(markRect, markRect.height() / 2, markRect.height() / 2, markPaint)
                    paint.color = accent
                }
                canvas.drawText(dayOfMonth, rect.centerX(), y2.toFloat(), paint)
            }
        }
    }
}

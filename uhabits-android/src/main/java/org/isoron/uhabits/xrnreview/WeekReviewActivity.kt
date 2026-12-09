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
import android.content.Intent
import android.os.Bundle
import android.view.MenuItem
import android.widget.FrameLayout
import android.widget.ScrollView
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.Toolbar
import org.isoron.platform.gui.toInt
import org.isoron.platform.time.getToday
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.R
import org.isoron.uhabits.activities.AndroidThemeSwitcher
import org.isoron.uhabits.core.commands.Command
import org.isoron.uhabits.core.commands.CommandRunner
import org.isoron.uhabits.core.models.PaletteColor
import org.isoron.uhabits.core.ui.screens.habits.review.weekReview
import org.isoron.uhabits.core.ui.screens.habits.review.weekScore
import org.isoron.uhabits.core.ui.screens.habits.review.weekStart
import org.isoron.uhabits.intents.IntentFactory
import org.isoron.uhabits.utils.applyBottomInset
import org.isoron.uhabits.utils.applyRootViewInsets
import org.isoron.uhabits.utils.setupToolbar

/**
 * xrnloop: the week review (XRNLOOP.md), from the habit list's menu: the web app's Review page on
 * the phone. ‹ › go a week back and forth; a habit's name opens its page. It follows changes
 * while it's open, whether made here or brought by sync.
 */
class WeekReviewActivity : AppCompatActivity(), CommandRunner.Listener {

    private lateinit var view: WeekReviewView
    private lateinit var themeSwitcher: AndroidThemeSwitcher
    private lateinit var scroll: ScrollView
    private var weeksBack = 0

    private val component get() = (application as HabitsApplication).component

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        themeSwitcher = AndroidThemeSwitcher(this, component.preferences)
        themeSwitcher.apply()
        weeksBack = savedInstanceState?.getInt(KEY_WEEKS_BACK) ?: 0

        val root = layoutInflater.inflate(R.layout.xrnreview_activity, null)
        root.setupToolbar(
            toolbar = root.findViewById<Toolbar>(R.id.toolbar),
            title = getString(R.string.xrnreview_title),
            color = PaletteColor(11),
            theme = themeSwitcher.currentTheme
        )
        root.applyRootViewInsets()
        scroll = root.findViewById(R.id.xrnreviewScroll)
        scroll.applyBottomInset()
        val theme = themeSwitcher.currentTheme
        view = WeekReviewView(this) { habit -> theme.color(habit.color).toInt() }
        view.onWeek = { back ->
            weeksBack = back
            refresh()
            scroll.scrollTo(0, 0)
        }
        view.onHabit = { habit -> startActivity(IntentFactory().startShowHabitActivity(this, habit)) }
        root.findViewById<FrameLayout>(R.id.xrnreviewContent).addView(view)
        setContentView(root)
    }

    override fun onResume() {
        super.onResume()
        component.commandRunner.addListener(this)
        refresh()
    }

    override fun onPause() {
        component.commandRunner.removeListener(this)
        super.onPause()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putInt(KEY_WEEKS_BACK, weeksBack)
    }

    override fun onCommandFinished(command: Command) = refresh()

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        if (item.itemId != android.R.id.home) return super.onOptionsItemSelected(item)
        finish()
        return true
    }

    private fun refresh() {
        val today = getToday()
        val habits = component.habitList.filter { !it.isArchived }.sortedBy { it.position }
        val start = weekStart(today, weeksBack)
        val week = weekReview(habits, start, today)
        val before = weekScore(habits, start.minus(7), start.minus(1), today)
        view.setWeek(week, before, weeksBack, today)
    }

    companion object {
        private const val KEY_WEEKS_BACK = "weeksBack"

        fun open(context: Context) = context.startActivity(Intent(context, WeekReviewActivity::class.java))
    }
}

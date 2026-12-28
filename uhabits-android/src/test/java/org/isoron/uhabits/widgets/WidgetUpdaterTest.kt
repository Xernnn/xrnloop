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
package org.isoron.uhabits.widgets

import android.appwidget.AppWidgetManager
import android.content.ComponentName
import android.content.ContextWrapper
import android.content.Intent
import kotlinx.coroutines.runBlocking
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.core.tasks.Task
import org.isoron.uhabits.core.tasks.TaskRunner
import org.isoron.uhabits.intents.IntentScheduler
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** xrnloop: only the kinds of widget with something to redraw are told of a change. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = HabitsApplication::class)
class WidgetUpdaterTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication
    private val sent = mutableListOf<Intent>()
    private val context = object : ContextWrapper(app) {
        override fun sendBroadcast(intent: Intent) {
            sent += intent
        }
    }
    private val atOnce = object : TaskRunner {
        override fun addListener(listener: TaskRunner.Listener) = Unit
        override fun removeListener(listener: TaskRunner.Listener) = Unit
        override fun execute(task: Task) = runBlocking { task.doInBackground() }
        override fun publishProgress(task: Task, progress: Int) = Unit
        override val activeTaskCount = 0
        override suspend fun await() = Unit
    }
    private val updater = app.component.run {
        WidgetUpdater(context, commandRunner, atOnce, widgetPreferences, IntentScheduler(app, pendingIntentFactory), preferences)
    }

    private fun told() = sent.map { it.component!!.shortClassName to it.getIntArrayExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS)!!.toList() }

    @Test
    fun aHomeScreenWithoutWidgetsIsLeftAlone() {
        updater.updateWidgets(1L)
        updater.updateWidgets()
        assertEquals(emptyList<Any>(), told())
    }

    @Test
    fun aHabitsWidgetsAreRedrawn() {
        val widgets = AppWidgetManager.getInstance(app)
        shadowOf(widgets).setAllowedToBindAppWidgets(true)
        for ((id, habit) in listOf(5 to 1L, 6 to 2L)) {
            widgets.bindAppWidgetIdIfAllowed(id, ComponentName(app, CheckmarkWidgetProvider::class.java))
            app.component.widgetPreferences.addWidget(id, longArrayOf(habit))
        }
        updater.updateWidgets(2L)
        assertEquals(listOf(".widgets.CheckmarkWidgetProvider" to listOf(6)), told())
        sent.clear()
        updater.updateWidgets()
        assertEquals(listOf(".widgets.CheckmarkWidgetProvider" to listOf(5, 6)), told().map { (name, ids) -> name to ids.sorted() })
    }
}

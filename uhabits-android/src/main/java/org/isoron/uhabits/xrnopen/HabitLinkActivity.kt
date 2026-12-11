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

package org.isoron.uhabits.xrnopen

import android.app.Activity
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.activities.habits.list.ListHabitsActivity
import org.isoron.uhabits.core.models.HabitList
import org.isoron.uhabits.intents.IntentFactory

/**
 * xrnloop: `xrnloop://habit/<uuid>` opens a habit's page (XRNLOOP.md). xrnhub's search opens what it
 * found with it. It has no window of its own and only shows: no link here ticks or changes anything.
 */
class HabitLinkActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val habits = (application as HabitsApplication).component.habitList
        startActivities(habitLinkIntents(this, intent, habits, appClosed = isTaskRoot).toTypedArray())
        finish()
    }
}

private val HABIT_ID = Regex("[A-Za-z0-9._-]{1,64}")

/** The habit's id in an `xrnloop://habit/<uuid>` address, or null for any other. */
fun habitLinkId(uri: Uri?): String? {
    if (uri?.scheme != "xrnloop" || uri.host != "habit") return null
    return uri.pathSegments.singleOrNull()?.takeIf(HABIT_ID::matches)
}

/**
 * What [link] opens, the last one on top. With the app already open its habit goes over what is
 * there, so Back leads to it; with the app closed ([appClosed]), over the list, in a task that is the
 * launcher's, so the icon finds it. A habit that isn't here opens the list, and so does a link handed
 * over again by Recents: it was followed the first time.
 */
fun habitLinkIntents(context: Context, link: Intent, habits: HabitList, appClosed: Boolean): List<Intent> {
    val again = link.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0
    val habit = if (again) null else habitLinkId(link.data)?.let { habits.getByUUID(it) }
    val page = habit?.let { IntentFactory().startShowHabitActivity(context, it) }
    val list = if (appClosed) {
        Intent.makeMainActivity(ComponentName(context.packageName, LAUNCHER_ENTRY))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
    } else {
        // Nothing is closed for it: a half-filled habit form stays under the list.
        Intent(context, ListHabitsActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT)
    }
    return if (page != null && !appClosed) listOf(page) else listOfNotNull(list, page)
}

/** The launcher's alias of the list, in AndroidManifest.xml. */
private const val LAUNCHER_ENTRY = "org.isoron.uhabits.MainActivity"

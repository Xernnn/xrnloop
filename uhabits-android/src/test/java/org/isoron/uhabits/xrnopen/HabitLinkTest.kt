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

import android.app.Application
import android.content.ContentUris
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import org.isoron.uhabits.activities.habits.list.ListHabitsActivity
import org.isoron.uhabits.activities.habits.show.ShowHabitActivity
import org.isoron.uhabits.core.models.memory.MemoryModelFactory
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/** The link xrnhub's search opens a habit with ([HabitLinkActivity]). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class HabitLinkTest {
    private val context = RuntimeEnvironment.getApplication()
    private val factory = MemoryModelFactory()
    private val habits = factory.buildHabitList().apply {
        for ((name, uuid) in listOf("Walk" to WALK, "Read" to READ)) {
            add(
                factory.buildHabit().also {
                    it.name = name
                    it.uuid = uuid
                }
            )
        }
    }

    private fun view(address: String) = Intent(Intent.ACTION_VIEW, Uri.parse(address))

    private fun open(intent: Intent, appClosed: Boolean = false) = habitLinkIntents(context, intent, habits, appClosed)

    @Test
    fun aLinkOpensTheHabitOverWhatIsOpen() {
        val opened = open(view("xrnloop://habit/$READ")).single()
        assertEquals(ShowHabitActivity::class.java.name, opened.component!!.className)
        assertEquals(habits.getByUUID(READ)!!.id, ContentUris.parseId(opened.data!!))
    }

    @Test
    fun withTheAppClosedTheListIsUnderIt() {
        val (list, page) = open(view("xrnloop://habit/$WALK"), appClosed = true)
        assertEquals("org.isoron.uhabits.MainActivity", list.component!!.className)
        assertEquals(Intent.ACTION_MAIN, list.action)
        assertEquals(habits.getByUUID(WALK)!!.id, ContentUris.parseId(page.data!!))
    }

    @Test
    fun aHabitThatIsNotHereOpensTheList() {
        for (
        bad in listOf(
            "xrnloop://habit/00000000000000000000000000000000",
            "xrnloop://habit/",
            "xrnloop://habit/$WALK/delete",
            "xrnloop://habit/%27%20OR%201",
            "xrnloop://tick/$WALK",
            "xrnloop://habit/" + "a".repeat(65),
            "xrnloop:habit"
        )
        ) {
            assertEquals(bad, ListHabitsActivity::class.java.name, open(view(bad)).single().component!!.className)
            assertEquals(bad, "org.isoron.uhabits.MainActivity", open(view(bad), appClosed = true).single().component!!.className)
        }
    }

    @Test
    fun openedAgainFromRecentsItIsTheList() {
        val again = view("xrnloop://habit/$WALK").addFlags(Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY)
        assertEquals("org.isoron.uhabits.MainActivity", open(again, appClosed = true).single().component!!.className)
    }

    @Test
    fun onlyItsOwnAddressNamesAHabit() {
        assertEquals(WALK, habitLinkId(Uri.parse("xrnloop://habit/$WALK")))
        assertNull(habitLinkId(Uri.parse("https://example.com/habit/$WALK")))
        assertNull(habitLinkId(null))
    }

    @Test
    fun otherAppsCanOpenItAndWebPagesCannot() {
        val intent = view("xrnloop://habit/$WALK").setPackage(context.packageName)
        fun found() = context.packageManager.queryIntentActivities(intent, PackageManager.MATCH_DEFAULT_ONLY).map { it.activityInfo.name }
        assertEquals(listOf(HabitLinkActivity::class.java.name), found())
        intent.addCategory(Intent.CATEGORY_BROWSABLE)
        assertEquals(emptyList<String>(), found())
    }

    companion object {
        private const val WALK = "0123456789abcdef0123456789abcdef"
        private const val READ = "fedcba9876543210fedcba9876543210"
    }
}

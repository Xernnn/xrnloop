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
package org.isoron.uhabits.database

import android.content.Intent
import android.database.sqlite.SQLiteDatabase
import android.os.Looper
import kotlinx.coroutines.runBlocking
import org.isoron.platform.io.JavaUserFile
import org.isoron.platform.time.LocalDate
import org.isoron.uhabits.AndroidDirFinder
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.activities.habits.list.ListHabitsActivity
import org.isoron.uhabits.core.commands.CreateHabitCommand
import org.isoron.uhabits.core.commands.CreateRepetitionCommand
import org.isoron.uhabits.core.models.Entry
import org.isoron.uhabits.utils.DatabaseUtils
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowLog
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.PrintStream
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import kotlin.concurrent.thread

/** xrnloop: the daily copy of the database is made off the main thread, and never of half a write. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = HabitsApplication::class)
class BackupCopyTest {
    private val app = RuntimeEnvironment.getApplication() as HabitsApplication

    @After
    fun quiet() {
        ShadowLog.stream = null
    }

    @Test
    fun theListDoesNotWaitForTheDailyCopy() {
        val onMain = CopyOnWriteArrayList<Boolean>()
        ShadowLog.stream = object : PrintStream(ByteArrayOutputStream()) {
            override fun println(line: String?) {
                if (line != null && "Starting automatic backups" in line) onMain += Looper.myLooper() == Looper.getMainLooper()
            }
        }
        val list = Robolectric.buildActivity(ListHabitsActivity::class.java, Intent()).setup()
        val end = System.currentTimeMillis() + 10_000
        while (copies().isEmpty()) {
            assertTrue("no copy was made", System.currentTimeMillis() < end)
            shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(10)
        }
        assertEquals(listOf(false), onMain.toList())
        list.pause().stop().destroy()
    }

    private fun copies(): List<File> =
        AndroidDirFinder(app).getFilesDir("Backups")!!.listFiles()!!.filter { it.length() > 0 }

    @Test
    fun aCopyWaitsForTheWriteUnderWay() {
        val db = DatabaseUtils.openDatabase()
        val writing = CountDownLatch(1)
        val writer = thread {
            db.beginTransaction()
            db.execSQL("INSERT INTO Habits(name, freq_num, freq_den, color, position, archived, type) VALUES ('Walk', 1, 1, 0, 0, 0, 0)")
            writing.countDown()
            Thread.sleep(300)
            db.setTransactionSuccessful()
            db.endTransaction()
        }
        writing.await()
        val dir = File(app.cacheDir, "copy").apply { mkdirs() }
        val copy = DatabaseUtils.saveDatabaseCopy(app, dir)
        writer.join()
        val names = SQLiteDatabase.openDatabase(copy, null, SQLiteDatabase.OPEN_READONLY).use { read ->
            read.rawQuery("SELECT name FROM Habits", null).use { c -> generateSequence { if (c.moveToNext()) c.getString(0) else null }.toList() }
        }
        assertEquals(listOf("Walk"), names)
    }

    /** With Android's own backup off, this copy is what a phone without a server has to go back to. */
    @Test
    fun importingTheDailyCopyBringsTheHabitsBack() = runBlocking {
        val component = app.component
        val day = LocalDate(2026, 12, 20)
        val walk = component.modelFactory.buildHabit().apply {
            name = "Walk"
            uuid = "walk"
        }
        CreateHabitCommand(component.modelFactory, component.habitList, walk).run()
        CreateRepetitionCommand(component.habitList, component.habitList.getByUUID("walk")!!, day, Entry.YES_MANUAL, "in the rain").run()
        AutoBackup(app).run()
        val copy = JavaUserFile(copies().single().toPath())

        component.habitList.removeAll()
        assertNull(component.habitList.getByUUID("walk"))
        assertTrue(component.genericImporter.canHandle(copy))
        component.genericImporter.importHabitsFromFile(copy)
        val back = component.habitList.getByUUID("walk")!!
        assertEquals("Walk", back.name)
        assertEquals(Entry(day, Entry.YES_MANUAL, "in the rain"), back.originalEntries.get(day))
    }
}

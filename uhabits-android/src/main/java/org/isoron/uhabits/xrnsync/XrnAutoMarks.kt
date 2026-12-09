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

package org.isoron.uhabits.xrnsync

import android.util.Log
import org.isoron.platform.time.LocalDate
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.ConcurrentHashMap

/**
 * The days the server's own rules wrote (XRNLOOP.md, "Where a tick came from"): habit uuid and day
 * → the rule's source and the value it wrote, as the feed sent them (`"auto"` on an entry). The list
 * draws a small bolt on such a day while it still says that value, so a tick or untick here takes
 * the bolt off at once, before the server has heard of it.
 *
 * Kept in `files/xrnsync-auto.json`, apart from Loop's database: the mark is the server's to say,
 * Loop's tables and backups stay as upstream has them, and a lost file only loses bolts until the
 * feed is read from the start again. Read and written by the sync thread ([take], [save]); read
 * by the list on the main thread ([marked]).
 */
class XrnAutoMarks(private val file: File) {
    data class Mark(val source: String, val value: Int)

    private val marks: MutableMap<String, Mark> by lazy { load() }
    private var dirty = false

    /**
     * What the server just sent of the day [key] (`uuid|YYYY-MM-DD`), with [value] as it now is
     * here: marked if [entry] says a rule wrote it, unmarked otherwise. True if that changed a mark.
     */
    fun take(key: String, entry: JSONObject, value: Int): Boolean {
        val source = entry.optString("auto")
        val mark = if (SOURCE.matches(source)) Mark(source, value) else null
        val changed = if (mark == null) marks.remove(key) != null else marks.put(key, mark) != mark
        if (changed) dirty = true
        return changed
    }

    /** Whether the list draws the bolt on [habit]'s [day], which shows [value]. */
    fun marked(habit: String?, day: LocalDate, value: Int): Boolean =
        habit != null && marks["$habit|${day.toCSVString()}"]?.value == value

    /** Writes the marks down if [take] changed any. */
    fun save() {
        if (!dirty) return
        val json = JSONObject()
        for ((key, mark) in marks.toMap()) json.put(key, JSONArray().put(mark.source).put(mark.value))
        try {
            val part = File(file.path + ".part")
            part.writeText(json.toString())
            if (!part.renameTo(file)) throw java.io.IOException("can't replace $file")
            dirty = false
        } catch (e: Exception) {
            Log.w(TAG, "auto marks not saved", e)
        }
    }

    private fun load(): MutableMap<String, Mark> {
        val out = ConcurrentHashMap<String, Mark>()
        if (!file.isFile) return out
        try {
            val json = JSONObject(file.readText())
            for (key in json.keys()) {
                val a = json.getJSONArray(key)
                out[key] = Mark(a.getString(0), a.getInt(1))
            }
        } catch (e: Exception) {
            Log.w(TAG, "auto marks unreadable; they come back with the feed", e)
        }
        return out
    }

    companion object {
        private const val TAG = "XrnAutoMarks"
        private val SOURCE = Regex("[a-z]{1,32}")
    }
}

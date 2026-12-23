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

package org.isoron.uhabits.xrnundo

import android.app.Activity
import android.view.View
import com.google.android.material.snackbar.Snackbar
import org.isoron.uhabits.R
import org.isoron.uhabits.core.commands.Command
import org.isoron.uhabits.core.commands.CommandRunner
import org.isoron.uhabits.core.commands.CreateRepetitionCommand
import org.isoron.uhabits.xrnchanges.dayWord
import org.isoron.uhabits.xrnlook.XrnSnackbar

/**
 * xrnloop: "Read · Done" with Undo at the bottom of a screen, for a few seconds after a day is
 * changed (XRNLOOP.md). Undo runs a command as a flick does, so widgets, xrnrule and the sync hear
 * of it, and leaves alone a day that sync, or anything else, has written since. The web app's
 * `offerUndo` is the same.
 *
 * [over]: what to show it in, when that isn't [activity]'s own window: a dialog open over it.
 */
class XrnUndo(
    private val activity: Activity,
    private val commandRunner: CommandRunner,
    private val over: () -> View? = { null }
) {
    /** The undo under way, which isn't offered one of its own. */
    private var undoing: Command? = null

    /**
     * The latest notice. While it waits for the one before it to go, Material's queue only knows it by a weak
     * reference, and without this one it could be gone before its turn, and its Undo with it.
     */
    private var latest: Snackbar? = null

    /** From the screen's own listener, so only while it is in front. */
    fun onCommandFinished(command: Command) {
        if (command !is CreateRepetitionCommand) return
        if (command === undoing) {
            undoing = null
            if (command.made == null) show(activity.getString(R.string.xrnundo_changed_since))
            return
        }
        if (command.changedTheDay) offer(command)
    }

    private fun offer(command: CreateRepetitionCommand) {
        val habit = command.habit
        val name = habit.name.ifEmpty { activity.getString(R.string.xrnreview_untitled) }
        show("$name · ${dayWord(activity, habit, command.value)}") {
            // Deleted meanwhile: there is no day to give anything back to.
            if (habit.id?.let(command.habitList::getById) == null) return@show
            val back = command.undo() ?: return@show
            undoing = back
            commandRunner.run(back)
        }
    }

    private fun show(text: String, undo: (() -> Unit)? = null) {
        val bar = XrnSnackbar.make(activity, text, DURATION_MS, root = over()) ?: return
        if (undo != null) bar.setAction(R.string.xrnundo_undo) { undo() }
        latest = bar
        bar.show()
    }

    private companion object {
        const val DURATION_MS = 5_000
    }
}

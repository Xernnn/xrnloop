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
import android.content.Intent
import android.os.Bundle
import android.view.MenuItem
import android.widget.FrameLayout
import android.widget.ScrollView
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.widget.Toolbar
import com.google.android.material.snackbar.Snackbar
import org.isoron.platform.gui.toInt
import org.isoron.uhabits.HabitsApplication
import org.isoron.uhabits.R
import org.isoron.uhabits.activities.AndroidThemeSwitcher
import org.isoron.uhabits.core.commands.Command
import org.isoron.uhabits.core.commands.CommandRunner
import org.isoron.uhabits.core.models.PaletteColor
import org.isoron.uhabits.intents.IntentFactory
import org.isoron.uhabits.utils.applyBottomInset
import org.isoron.uhabits.utils.applyRootViewInsets
import org.isoron.uhabits.utils.setupToolbar
import org.isoron.uhabits.xrnlook.XrnSnackbar
import org.isoron.uhabits.xrnsync.XrnSync
import org.isoron.uhabits.xrnsync.XrnSyncApi
import java.util.concurrent.Executors

/**
 * xrnloop: what days said before (XRNLOOP.md, "Putting a day back"), from the habit list's menu:
 * the web app's Changes page on the phone. The server keeps the changes, so the page needs it;
 * putting a day back is an entry made here, as a flick is.
 */
class ChangesActivity : AppCompatActivity(), CommandRunner.Listener {

    private lateinit var view: ChangesView
    private lateinit var themeSwitcher: AndroidThemeSwitcher

    /** One request at a time, each after a sync, so a flick made just now is on the page. */
    private val loader = Executors.newSingleThreadExecutor { r -> Thread(r, "xrnchanges").apply { isDaemon = true } }
    private var changes: List<Change>? = null
    private var more = false
    private var trouble: Int? = null

    /** A reload waits in [loader]: another would find the same. */
    private var reloading = false

    private val component get() = (application as HabitsApplication).component

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        themeSwitcher = AndroidThemeSwitcher(this, component.preferences)
        themeSwitcher.apply()

        // The review's frame: a toolbar over a page that scrolls.
        val root = layoutInflater.inflate(R.layout.xrnreview_activity, null)
        root.setupToolbar(
            toolbar = root.findViewById<Toolbar>(R.id.toolbar),
            title = getString(R.string.xrnchanges_title),
            color = PaletteColor(11),
            theme = themeSwitcher.currentTheme
        )
        root.applyRootViewInsets()
        root.findViewById<ScrollView>(R.id.xrnreviewScroll).applyBottomInset()
        val theme = themeSwitcher.currentTheme
        view = ChangesView(this) { habit -> theme.color(habit.color).toInt() }
        view.onHabit = { habit -> startActivity(IntentFactory().startShowHabitActivity(this, habit)) }
        view.onPutBack = { change, habit ->
            component.commandRunner.run(change.putBack(component.habitList, habit))
            XrnSnackbar.make(this, getString(R.string.xrnchanges_done), Snackbar.LENGTH_SHORT)?.show()
        }
        view.onMore = { loadOlder() }
        view.onRetry = { reload() }
        root.findViewById<FrameLayout>(R.id.xrnreviewContent).addView(view)
        setContentView(root)
    }

    override fun onResume() {
        super.onResume()
        component.commandRunner.addListener(this)
        draw()
        reload()
    }

    override fun onPause() {
        component.commandRunner.removeListener(this)
        super.onPause()
    }

    override fun onDestroy() {
        loader.shutdownNow()
        super.onDestroy()
    }

    /** Changed here or by sync: drawn at once, and the server asked for what it made of it. */
    override fun onCommandFinished(command: Command) {
        draw()
        reload()
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean {
        if (item.itemId != android.R.id.home) return super.onOptionsItemSelected(item)
        finish()
        return true
    }

    private fun draw() = view.show(changes, component.habitList, more, trouble)

    /** The newest changes, as many as are on the page already. */
    private fun reload() {
        if (reloading) return
        reloading = true
        val limit = (changes?.size ?: 0).coerceIn(PAGE, MOST)
        load({
            runOnUiThread { reloading = false }
            XrnSync.instance?.syncBlocking(SYNC_MS)
            it.history(limit)
        }) { it }
    }

    private fun loadOlder() {
        val last = changes?.lastOrNull() ?: return
        // A reload that came in between has its own end: what follows the old one is no use to it.
        load({ it.history(PAGE, last.seq) }) { older ->
            val shown = changes.orEmpty()
            if (shown.lastOrNull()?.seq == last.seq) shown + older else null
        }
    }

    /** Asks off the main thread; [merge] says what the page then holds, or null to leave it. */
    private fun load(ask: (XrnSyncApi) -> XrnSyncApi.History, merge: (List<Change>) -> List<Change>?) {
        if (loader.isShutdown) return
        loader.execute {
            val settings = XrnSync.instance?.settings
            val answer = runCatching {
                if (settings?.isConfigured != true) throw XrnSyncApi.ServerException(404, "no server set up")
                ask(XrnSyncApi(settings.url, settings.authorization))
            }
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                val page = answer.getOrNull()
                if (page != null) {
                    changes = merge(page.changes)?.also { more = page.more } ?: changes
                }
                trouble = answer.exceptionOrNull()?.let(::troubleWith)
                draw()
            }
        }
    }

    companion object {
        private const val PAGE = 100
        private const val MOST = 500 // the longest page the server gives
        private const val SYNC_MS = 10_000L

        fun open(context: Context) = context.startActivity(Intent(context, ChangesActivity::class.java))
    }
}

/** What the page says of a failure: the server answered, but not with this (an older one: 404), or didn't. */
internal fun troubleWith(e: Throwable): Int = when (e) {
    is XrnSyncApi.ServerException, is XrnSyncApi.AuthException, is XrnSyncApi.NotForThisException, is org.json.JSONException ->
        R.string.xrnchanges_not_available
    else -> R.string.xrnchanges_offline
}

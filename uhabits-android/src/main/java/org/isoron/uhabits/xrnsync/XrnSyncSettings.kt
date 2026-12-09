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

import android.content.Context
import androidx.core.content.edit
import androidx.preference.PreferenceDataStore

/**
 * Where xrnloop-sync lives and how to log in, plus how the last attempt went. Kept in its own
 * preferences file rather than Loop's, which [org.isoron.uhabits.HabitsBackupAgent] copies to
 * the cloud backup: the password must stay on the phone.
 */
class XrnSyncSettings(context: Context) {
    private val prefs = context.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    val url: String get() = prefs.getString(KEY_URL, "").orEmpty().trim().trimEnd('/')
    val user: String get() = prefs.getString(KEY_USER, "").orEmpty().trim()
    val password: String get() = prefs.getString(KEY_PASSWORD, "").orEmpty()

    /**
     * A device login (`xrndev_…`, made on the server for this phone, revoked on its own) sent in
     * place of the password once one is set: a lost phone then costs one login, not the password
     * every xrn service shares. Null when none is set, or what is set isn't one.
     */
    val deviceLogin: String? get() = parseDeviceLogin(prefs.getString(KEY_DEVICE, "").orEmpty())

    val isConfigured: Boolean
        get() = url.startsWith("http") && (deviceLogin != null || (user.isNotEmpty() && password.isNotEmpty()))

    /** The `Authorization` header every request carries. */
    val authorization: String get() = authorization(user, password, deviceLogin)

    /**
     * Who the server knows this phone as, for the snapshot ([XrnSync]): the user, or with only a
     * device login, its id. Turning a device login on with the user kept is the same account.
     */
    val account: String get() = user.ifEmpty { deviceLogin?.split('_')?.getOrNull(1).orEmpty() }

    /** The settings screen edits our keys through this, so they land in [FILE]. */
    val dataStore = object : PreferenceDataStore() {
        override fun putString(key: String, value: String?) {
            prefs.edit { putString(key, value) }
        }

        override fun getString(key: String, defValue: String?): String? = prefs.getString(key, defValue)
    }

    /**
     * [failures] counts failed attempts in a row; [needsYou] marks a failure that won't fix
     * itself (a wrong password, or the lockout that follows).
     */
    data class LastSync(
        val atMs: Long,
        val ok: Boolean,
        val message: String,
        val failures: Int = 0,
        val needsYou: Boolean = false
    )

    val lastSync: LastSync?
        get() {
            val at = prefs.getLong(KEY_LAST_AT, 0)
            if (at == 0L) return null
            return LastSync(
                at,
                prefs.getBoolean(KEY_LAST_OK, false),
                prefs.getString(KEY_LAST_MESSAGE, "").orEmpty(),
                prefs.getInt(KEY_FAILURES, 0),
                prefs.getBoolean(KEY_NEEDS_YOU, false)
            )
        }

    /**
     * Sync is in trouble worth showing ([XrnSyncTrouble]): one failure that needs the user, or
     * two in a row of any kind. A single dropped connection isn't.
     */
    val isFailing: Boolean
        get() = isConfigured && lastSync?.let { !it.ok && (it.needsYou || it.failures >= 2) } == true

    fun recordAttempt(ok: Boolean, message: String, needsYou: Boolean = false) {
        val failures = if (ok) 0 else prefs.getInt(KEY_FAILURES, 0) + 1
        prefs.edit {
            putLong(KEY_LAST_AT, System.currentTimeMillis())
            putBoolean(KEY_LAST_OK, ok)
            putString(KEY_LAST_MESSAGE, message)
            putInt(KEY_FAILURES, failures)
            putBoolean(KEY_NEEDS_YOU, needsYou)
        }
    }

    companion object {
        const val FILE = "xrnsync"
        const val KEY_URL = "xrnsync_url"
        const val KEY_USER = "xrnsync_user"
        const val KEY_PASSWORD = "xrnsync_password"
        const val KEY_DEVICE = "xrnsync_device"
        const val KEY_SYNC_NOW = "xrnsync_now"
        private const val KEY_LAST_AT = "last_at"
        private const val KEY_LAST_OK = "last_ok"
        private const val KEY_LAST_MESSAGE = "last_message"
        private const val KEY_FAILURES = "failures"
        private const val KEY_NEEDS_YOU = "needs_you"

        /** The server's form of a device login (`DEVICE_TOKEN` in xrnloop-sync.py). */
        private val DEVICE_LOGIN = Regex("xrndev_[0-9a-f]{8}_[A-Za-z0-9_-]{43}")

        /** [text] as a device login, trimmed, or null when it isn't one. */
        fun parseDeviceLogin(text: String): String? = text.trim().takeIf { DEVICE_LOGIN.matches(it) }

        /** A device login when there is one, the password otherwise. */
        fun authorization(user: String, password: String, deviceLogin: String?): String =
            if (deviceLogin != null) {
                "Bearer $deviceLogin"
            } else {
                "Basic " + java.util.Base64.getEncoder().encodeToString("$user:$password".toByteArray())
            }
    }
}

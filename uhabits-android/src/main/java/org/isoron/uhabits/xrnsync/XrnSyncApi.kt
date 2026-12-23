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

import org.isoron.uhabits.xrnchanges.Change
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * The calls xrnloop-sync answers (see `server/xrnloop-sync.py`). Blocking; call off the main thread.
 * [auth] is the `Authorization` header: the password, or a device login ([XrnSyncSettings.authorization]).
 */
class XrnSyncApi(private val baseUrl: String, private val auth: String) {

    class AuthException : IOException("the server refused the user name or password")

    /** 403: a device login that is right, but not for xrnloop. */
    class NotForThisException : IOException("this device login doesn't reach xrnloop")

    /** Any other answer outside 2xx; [code] 429 means too many wrong passwords from this address. */
    class ServerException(val code: Int, message: String) : IOException(message)

    /** A push made from a history the server no longer has (restored from a backup): nothing was written. */
    class StaleEpochException : IOException("the server's history went back")

    /**
     * Changes after [since]; with [waitS], the server holds the answer until there are some
     * (long-poll). With [epoch], the history [since] counts in: if that's gone the answer says so.
     */
    fun pull(since: Long, waitS: Int = 0, epoch: Long? = null): JSONObject {
        val wait = if (waitS > 0) "&wait=$waitS" else ""
        return request("GET", "/api/changes?since=$since$wait" + (epoch?.let { "&epoch=$it" } ?: ""), null, waitS * 1000)
    }

    /** A page of [history], newest first, and whether older ones follow. */
    class History(val changes: List<Change>, val more: Boolean)

    /** What days said before their last [limit] changes, or those before the change [before]. */
    fun history(limit: Int, before: Long? = null): History {
        val page = request("GET", "/api/history?limit=$limit" + (before?.let { "&before=$it" } ?: ""), null)
        return History(page.getJSONArray("changes").objects().map(Change::fromJson), page.getBoolean("more"))
    }

    fun push(body: JSONObject): JSONObject = request("POST", "/api/changes", body)

    private fun request(method: String, path: String, body: JSONObject?, waitMs: Int = 0): JSONObject {
        val conn = URL(baseUrl + path).openConnection() as HttpURLConnection
        try {
            conn.requestMethod = method
            conn.connectTimeout = TIMEOUT_MS
            conn.readTimeout = TIMEOUT_MS + waitMs
            conn.setRequestProperty("Authorization", auth)
            conn.setRequestProperty("Accept", "application/json")
            if (body != null) {
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                conn.outputStream.use { it.write(body.toString().toByteArray()) }
            }
            val code = conn.responseCode
            if (code == HttpURLConnection.HTTP_UNAUTHORIZED) throw AuthException()
            if (code == HttpURLConnection.HTTP_FORBIDDEN) throw NotForThisException()
            if (code == HttpURLConnection.HTTP_CONFLICT) throw StaleEpochException()
            if (code !in 200..299) {
                val text = conn.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                throw ServerException(code, "server answered $code ${text.take(200)}")
            }
            return JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
        } finally {
            conn.disconnect()
        }
    }

    /** A small text file ([path] under the server, e.g. `/update/app.json`), or null when there is none (404). */
    fun text(path: String): String? = open(path) { conn ->
        if (conn.responseCode == HttpURLConnection.HTTP_NOT_FOUND) null else conn.inputStream.bufferedReader().use { it.readText() }
    }

    /** Downloads [path] into [target]; false when it isn't [size] bytes, or more than that comes. */
    fun download(path: String, target: File, size: Long): Boolean = open(path, DOWNLOAD_TIMEOUT_MS) { conn ->
        var written = 0L
        conn.inputStream.use { input ->
            target.outputStream().use { out ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    written += n
                    if (written > size) return@open false
                    out.write(buffer, 0, n)
                }
            }
        }
        written == size
    }

    private fun <T> open(path: String, readMs: Int = TIMEOUT_MS, read: (HttpURLConnection) -> T): T {
        val conn = URL(baseUrl + path).openConnection() as HttpURLConnection
        try {
            conn.connectTimeout = TIMEOUT_MS
            conn.readTimeout = readMs
            conn.setRequestProperty("Authorization", auth)
            val code = conn.responseCode
            if (code == HttpURLConnection.HTTP_UNAUTHORIZED) throw AuthException()
            if (code == HttpURLConnection.HTTP_FORBIDDEN) throw NotForThisException()
            if (code != HttpURLConnection.HTTP_NOT_FOUND && code !in 200..299) throw ServerException(code, "server answered $code")
            return read(conn)
        } finally {
            conn.disconnect()
        }
    }

    companion object {
        private const val TIMEOUT_MS = 20_000
        private const val DOWNLOAD_TIMEOUT_MS = 60_000
    }
}

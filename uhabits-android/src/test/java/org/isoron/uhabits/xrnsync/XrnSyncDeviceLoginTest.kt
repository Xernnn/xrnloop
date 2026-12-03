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

import android.app.Application
import android.content.Context
import androidx.core.content.edit
import com.sun.net.httpserver.HttpServer
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.net.InetSocketAddress

/**
 * The phone signs in with a device login of its own (`Authorization: Bearer xrndev_…`) once one is
 * set in Settings → Sync with home server, instead of the password every xrn service shares, so a
 * lost phone costs one login revoked on the server.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class XrnSyncDeviceLoginTest {
    private val token = "xrndev_0a1b2c3d_" + "A".repeat(40) + "b-_"
    private lateinit var http: HttpServer
    private val heard = mutableListOf<String?>()
    private var answer = 200

    @Before
    fun start() {
        http = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        http.createContext("/") { ex ->
            heard += ex.requestHeaders.getFirst("Authorization")
            val body = """{"seq": 0, "more": false, "habits": [], "entries": []}""".toByteArray()
            ex.sendResponseHeaders(answer, body.size.toLong())
            ex.responseBody.use { it.write(body) }
        }
        http.start()
    }

    @After
    fun stop() = http.stop(0)

    private val base get() = "http://127.0.0.1:${http.address.port}/xrnloop"

    private fun settings(vararg values: Pair<String, String>): XrnSyncSettings {
        val context = RuntimeEnvironment.getApplication()
        context.getSharedPreferences(XrnSyncSettings.FILE, Context.MODE_PRIVATE).edit {
            clear()
            for ((k, v) in values) putString(k, v)
        }
        return XrnSyncSettings(context)
    }

    @Test
    fun onlyTheServersFormIsADeviceLogin() {
        assertEquals(token, XrnSyncSettings.parseDeviceLogin("  $token\n"))
        for (wrong in listOf("", "secret", "xrnhub_${token.drop(7)}", token.dropLast(1), token.replace("0a1b2c3d", "0A1B2C3D"), "$token x")) {
            assertNull(wrong, XrnSyncSettings.parseDeviceLogin(wrong))
        }
    }

    @Test
    fun aDeviceLoginGoesInsteadOfThePassword() {
        assertEquals("Bearer $token", XrnSyncSettings.authorization("alex", "secret", token))
        assertEquals("Basic YWxleDpzZWNyZXQ=", XrnSyncSettings.authorization("alex", "secret", null))
        val both = settings(
            XrnSyncSettings.KEY_URL to "https://habits.example/xrnloop",
            XrnSyncSettings.KEY_USER to "alex",
            XrnSyncSettings.KEY_PASSWORD to "secret",
            XrnSyncSettings.KEY_DEVICE to token
        )
        assertEquals("Bearer $token", both.authorization)
        assertEquals("alex", both.account)
    }

    @Test
    fun aDeviceLoginAloneSignsIn() {
        val alone = settings(XrnSyncSettings.KEY_URL to "https://habits.example/xrnloop", XrnSyncSettings.KEY_DEVICE to token)
        assertTrue(alone.isConfigured)
        assertEquals("the snapshot's account: the login's id", "0a1b2c3d", alone.account)
        val wrong = settings(XrnSyncSettings.KEY_URL to "https://habits.example/xrnloop", XrnSyncSettings.KEY_DEVICE to "not one")
        assertFalse(wrong.isConfigured)
        assertTrue(wrong.authorization.startsWith("Basic "))
    }

    @Test
    fun everyRequestCarriesIt() {
        val api = XrnSyncApi(base, "Bearer $token")
        api.pull(0)
        api.push(JSONObject().put("habits", org.json.JSONArray()))
        api.text("/update/app.json")
        assertEquals(List(3) { "Bearer $token" }, heard)
    }

    @Test
    fun aLoginForOtherServicesIsToldApartFromAWrongOne() {
        val api = XrnSyncApi(base, "Bearer $token")
        answer = 403
        assertTrue(runCatching { api.pull(0) }.exceptionOrNull() is XrnSyncApi.NotForThisException)
        answer = 401
        assertTrue(runCatching { api.pull(0) }.exceptionOrNull() is XrnSyncApi.AuthException)
    }
}

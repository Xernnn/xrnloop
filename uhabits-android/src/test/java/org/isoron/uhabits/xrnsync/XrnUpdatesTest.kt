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
import android.net.ConnectivityManager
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
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import java.io.File
import java.security.MessageDigest

/**
 * The self-update channel: every release was an adb install, which also turns HyperOS's Autostart
 * off. Now the app reads /update/app.json from its sync server, fetches the APK it names, and
 * checks it (size, hash, package, build, signer) before Settings → Update offers to install it.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], application = Application::class)
class XrnUpdatesTest {
    private lateinit var http: TinyHttp
    private var appJson: String? = null
    private var apk = "PK made-up bytes, not an app".toByteArray()
    private val asked = mutableListOf<String>()
    private val heard = mutableListOf<String?>()
    private var refuse = false
    private val newer = 99_999_999L

    private fun sha(b: ByteArray) = MessageDigest.getInstance("SHA-256").digest(b).joinToString("") { "%02x".format(it) }

    @Before
    fun start() {
        http = TinyHttp { path, headers ->
            asked += path
            heard += headers["authorization"]
            val body = when (path) {
                "/xrnloop/update/app.json" -> appJson?.toByteArray()
                "/xrnloop/update/xrnloop-$newer.apk" -> apk
                else -> null
            }
            when {
                refuse -> 401 to null
                body == null -> 404 to null
                else -> 200 to body
            }
        }
    }

    @After
    fun stop() = http.stop()

    private fun updater(metered: () -> Boolean = { false }) = XrnUpdates(RuntimeEnvironment.getApplication(), metered) {
        XrnSyncApi("http://127.0.0.1:${http.port}/xrnloop", "Basic YWxleDpzZWNyZXQ=")
    }

    private fun release(code: Long, bytes: ByteArray = apk, size: Long = bytes.size.toLong()) =
        """{"versionCode": $code, "versionName": "9.$code", "apk": "xrnloop-$code.apk", "size": $size, "sha256": "${sha(bytes)}"}"""

    @Test
    fun aReleaseMustNameAPlainApkOfASaneSize() {
        assertEquals(newer, parseRelease(release(newer))!!.versionCode)
        assertNull(parseRelease(release(newer).replace("xrnloop-$newer.apk", "../xrnloop-$newer.apk")))
        assertNull(parseRelease(release(newer, size = 0)))
        assertNull(parseRelease(release(newer, size = 300L * 1024 * 1024)))
        assertNull(parseRelease(release(newer).replace(sha(apk), "nothex")))
        assertNull(parseRelease("not json"))
        assertNull(parseRelease("""{"versionCode": 3}"""))
    }

    @Test
    fun onlyTheSameAppAndBuildSignedByTheSameKeyGoesIn() {
        val r = Release(99, "9.99", "xrnloop-99.apk", 1, "0".repeat(64))
        val ours = setOf("key")
        assertNull(refusal("com.xern.xrnloop", 99, ours, "com.xern.xrnloop", ours, r))
        assertEquals("Wrong signer", refusal("com.xern.xrnloop", 99, setOf("other"), "com.xern.xrnloop", ours, r))
        assertEquals("Wrong signer", refusal("com.xern.xrnloop", 99, emptySet(), "com.xern.xrnloop", ours, r))
        assertEquals("Wrong build", refusal("com.xern.xrnloop", 98, ours, "com.xern.xrnloop", ours, r))
        assertEquals("Another app", refusal("com.xern.xrnloops", 99, ours, "com.xern.xrnloop", ours, r))
        assertEquals("Not an app", refusal(null, null, emptySet(), "com.xern.xrnloop", ours, r))
    }

    @Test
    fun theRowSaysWhatToDo() {
        assertEquals("2.4.3" to true, updateRow(UpdateState.Unknown, "2.4.3"))
        assertEquals("Checking…" to false, updateRow(UpdateState.Checking, "2.4.3"))
        assertEquals("2.4.3 · Up to date" to true, updateRow(UpdateState.UpToDate, "2.4.3"))
        assertEquals("Download 2.4.5 · 8.4 MB" to true, updateRow(UpdateState.Waiting("2.4.5", 8_412_345), "2.4.3"))
        assertEquals("Downloading 2.4.5…" to false, updateRow(UpdateState.Downloading("2.4.5"), "2.4.3"))
        assertEquals("Install 2.4.5" to true, updateRow(UpdateState.Ready("2.4.5"), "2.4.3"))
        assertEquals("Installing 2.4.5…" to false, updateRow(UpdateState.Installing("2.4.5"), "2.4.3"))
        assertEquals("Wrong signer" to true, updateRow(UpdateState.Failed("Wrong signer"), "2.4.3"))
    }

    @Test
    fun aNewerBuildIsFetchedAndCheckedBeforeItIsOffered() {
        val updates = updater()
        appJson = null
        updates.check()
        assertEquals("no release yet", UpdateState.UpToDate, updates.state)
        appJson = release(0)
        updates.check()
        assertEquals("not newer than this build", UpdateState.UpToDate, updates.state)
        assertFalse("/xrnloop/update/xrnloop-0.apk" in asked)
        // Newer, but the bytes aren't what app.json says.
        appJson = release(newer, bytes = "other bytes".toByteArray())
        updates.check()
        assertEquals(UpdateState.Failed("Damaged"), updates.state)
        // Whole, but not an APK of this app: never offered.
        appJson = release(newer)
        updates.check()
        assertEquals(UpdateState.Failed("Not an app"), updates.state)
        assertTrue("/xrnloop/update/xrnloop-$newer.apk" in asked)
        val kept = File(RuntimeEnvironment.getApplication().cacheDir, "update/xrnloop-$newer.apk")
        assertFalse("a refused download isn't kept", kept.exists())
        assertEquals("every request carries the sync login", setOf("Basic YWxleDpzZWNyZXQ="), heard.toSet())
    }

    @Test
    fun onMobileDataABuildIsNamedAndFetchedOnlyOnATap() {
        // Opening Settings fetched it on any network.
        var metered = true
        val updates = updater { metered }
        val file = "/xrnloop/update/xrnloop-$newer.apk"
        appJson = release(newer)
        assertTrue("Settings looks when it opens", updates.wantsLook)
        updates.check()
        assertEquals(UpdateState.Waiting("9.$newer", apk.size.toLong()), updates.state)
        assertFalse(file in asked)
        assertFalse("nor again each time Settings opens there", updates.wantsLook)
        assertFalse("a tap downloads, it doesn't install", updates.wantsInstall)

        updates.check(asked = true)
        assertTrue("the tap fetches it", file in asked)
        assertEquals("and it is checked as any other", UpdateState.Failed("Not an app"), updates.state)

        // On Wi-Fi by itself, as before, also where it was only named until then.
        updates.check()
        asked.clear()
        metered = false
        assertTrue(updates.wantsLook)
        updates.check()
        assertTrue(file in asked)
    }

    @Test
    fun aBuildFetchedBeforeIsOfferedOnMobileDataToo() {
        appJson = release(newer)
        File(RuntimeEnvironment.getApplication().cacheDir, "update").mkdirs()
        File(RuntimeEnvironment.getApplication().cacheDir, "update/xrnloop-$newer.apk").writeBytes(apk)
        val updates = updater { true }
        updates.check()
        assertEquals("looked at, not left waiting", UpdateState.Failed("Not an app"), updates.state)
        assertEquals("nothing but app.json is asked for", listOf("/xrnloop/update/app.json"), asked)
    }

    @Test
    @Suppress("DEPRECATION") // how Robolectric is told which network is in use
    fun theNetworkInUseSaysWhetherItIsMetered() {
        val app = RuntimeEnvironment.getApplication()
        val manager = app.getSystemService(ConnectivityManager::class.java)
        val networks = shadowOf(manager)
        appJson = release(newer)
        val updates = XrnUpdates(app) { XrnSyncApi("http://127.0.0.1:${http.port}/xrnloop", "Basic YWxleDpzZWNyZXQ=") }
        networks.setActiveNetworkInfo(manager.getNetworkInfo(ConnectivityManager.TYPE_MOBILE))
        updates.check()
        assertEquals(UpdateState.Waiting("9.$newer", apk.size.toLong()), updates.state)
        networks.setActiveNetworkInfo(manager.getNetworkInfo(ConnectivityManager.TYPE_WIFI))
        updates.check()
        assertEquals(UpdateState.Failed("Not an app"), updates.state)
    }

    @Test
    fun aRefusedLoginOrNoServerSaysSo() {
        appJson = release(newer)
        refuse = true
        val updates = updater()
        updates.check()
        assertEquals(UpdateState.Failed("Sign in"), updates.state)
        val unset = XrnUpdates(RuntimeEnvironment.getApplication()) { null }
        unset.check()
        assertEquals(UpdateState.Failed("Sign in"), unset.state)
        val gone = XrnUpdates(RuntimeEnvironment.getApplication()) { XrnSyncApi("http://127.0.0.1:1/xrnloop", "Basic x") }
        gone.check()
        assertEquals(UpdateState.Failed("No answer"), gone.state)
    }
}

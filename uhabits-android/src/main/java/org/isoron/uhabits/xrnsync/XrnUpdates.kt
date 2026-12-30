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

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentSender
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.net.ConnectivityManager
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import androidx.core.content.pm.PackageInfoCompat
import org.json.JSONObject
import java.io.File
import java.security.MessageDigest
import java.util.Locale

/** What the server's `/update/app.json` says (scripts/release.py): the newest build and its APK beside it. */
data class Release(val versionCode: Long, val versionName: String, val apk: String, val size: Long, val sha256: String)

/** What Settings → Update says: short labels only. */
sealed class UpdateState {
    object Unknown : UpdateState()
    object Checking : UpdateState()
    object UpToDate : UpdateState()

    /** A newer build is there, not fetched yet: this network is paid for by the megabyte. */
    data class Waiting(val versionName: String, val size: Long) : UpdateState()
    data class Downloading(val versionName: String) : UpdateState()
    data class Ready(val versionName: String) : UpdateState()
    data class Installing(val versionName: String) : UpdateState()

    /** A short label: "No answer", "Damaged", "Wrong signer", "Allow installs", "Not confirmed". */
    data class Failed(val label: String) : UpdateState()
}

private val APK_NAME = Regex("[A-Za-z0-9][A-Za-z0-9._-]{0,80}\\.apk")
private val SHA256 = Regex("[0-9a-f]{64}")
const val MAX_APK_BYTES = 200L * 1024 * 1024

/** [text] as a release, or null when it names no APK this app would fetch (a path, an odd size). */
fun parseRelease(text: String): Release? = runCatching {
    val o = JSONObject(text)
    Release(o.getLong("versionCode"), o.optString("versionName"), o.getString("apk"), o.getLong("size"), o.getString("sha256"))
}.getOrNull()?.takeIf { APK_NAME.matches(it.apk) && it.size in 1..MAX_APK_BYTES && SHA256.matches(it.sha256) }

/** Whether [file] is the release's APK byte for byte: its size and SHA-256. */
fun whole(file: File, release: Release): Boolean = file.isFile && file.length() == release.size && sha256(file) == release.sha256

/**
 * Why a downloaded APK mustn't go over this app, as a short label, or null when it may: another
 * package, another build than app.json named, or another signer (Android refuses that anyway, and
 * would only say so after the tap).
 */
fun refusal(packageName: String?, versionCode: Long?, signers: Set<String>, ours: String, ourSigners: Set<String>, release: Release): String? = when {
    packageName == null || versionCode == null -> "Not an app"
    packageName != ours -> "Another app"
    versionCode != release.versionCode -> "Wrong build"
    signers.isEmpty() || signers != ourSigners -> "Wrong signer"
    else -> null
}

/** Settings → Update's summary, and whether a tap does something. */
fun updateRow(state: UpdateState, installed: String): Pair<String, Boolean> = when (state) {
    UpdateState.Unknown -> installed to true
    UpdateState.Checking -> "Checking…" to false
    UpdateState.UpToDate -> "$installed · Up to date" to true
    is UpdateState.Waiting -> "Download ${state.versionName} · ${megabytes(state.size)}" to true
    is UpdateState.Downloading -> "Downloading ${state.versionName}…" to false
    is UpdateState.Ready -> "Install ${state.versionName}" to true
    is UpdateState.Installing -> "Installing ${state.versionName}…" to false
    is UpdateState.Failed -> state.label to true
}

/** "8.4 MB", as Android's own app pages count them. */
private fun megabytes(bytes: Long): String = String.format(Locale.ROOT, "%.1f MB", bytes / 1e6)

/** Whether what is fetched now is paid for by the megabyte (mobile data, a phone's hotspot). */
private fun onMeteredNetwork(context: Context): Boolean =
    context.getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered != false

private fun sha256(file: File): String {
    val digest = MessageDigest.getInstance("SHA-256")
    file.inputStream().use { input ->
        val buffer = ByteArray(64 * 1024)
        while (true) {
            val n = input.read(buffer)
            if (n < 0) break
            digest.update(buffer, 0, n)
        }
    }
    return digest.digest().joinToString("") { "%02x".format(it) }
}

/**
 * New versions of the app from the sync server (`GET /update/app.json` and the APK it names, with
 * the sync login, published by scripts/release.py), so a release needs no adb install. Each download
 * is checked (size, SHA-256, package, build, and the signer, the xrn release key this app carries),
 * made by itself only on a network that isn't metered, elsewhere on a tap ([UpdateState.Waiting]),
 * and installed only on a tap in Settings: Android may ask a question there, and HyperOS turns
 * Autostart off after any install, which the Autostart row then shows. Copied from xrnimg's
 * `Updates.kt`, on threads instead of coroutines, which this app's settings screen doesn't use.
 * [check] and [install] block; call them off the main thread.
 */
class XrnUpdates(
    context: Context,
    private val metered: () -> Boolean = { onMeteredNetwork(context) },
    private val apiOf: () -> XrnSyncApi?
) {
    private val context = context.applicationContext
    private val dir = File(this.context.cacheDir, "update")
    private val main = Handler(Looper.getMainLooper())
    private val listeners = mutableListOf<() -> Unit>()
    private var ready: Pair<Release, File>? = null

    @Volatile
    var state: UpdateState = UpdateState.Unknown
        private set(value) {
            field = value
            main.post { synchronized(listeners) { listeners.toList() }.forEach { it() } }
        }

    /** [listener] runs on the main thread whenever [state] changes. */
    fun listen(listener: () -> Unit) = synchronized(listeners) { listeners += listener }

    fun unlisten(listener: () -> Unit) = synchronized(listeners) { listeners -= listener }

    val installedName: String get() = packageInfo(0).versionName.orEmpty()

    fun canInstall() = context.packageManager.canRequestPackageInstalls()

    fun installPermission(): Intent =
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)

    /** Whether a tap means install (or ask leave to): a build is ready, or was refused only for the permission. */
    val wantsInstall: Boolean get() = state is UpdateState.Ready || state == UpdateState.Failed(ALLOW_INSTALLS)

    /** Whether opening Settings looks by itself: once a process, and again once a build that waited can be fetched. */
    val wantsLook: Boolean get() = state == UpdateState.Unknown || state is UpdateState.Waiting && !metered()

    /**
     * Looks for a newer build and gets it ready (downloaded and checked). On a metered network it is
     * only named, unless it was asked for with a tap ([asked]) or is here already.
     */
    @Synchronized
    fun check(asked: Boolean = false) {
        state = UpdateState.Checking
        state = fetch(asked)
    }

    private fun fetch(asked: Boolean): UpdateState {
        val api = apiOf() ?: return UpdateState.Failed("Sign in")
        val release = try {
            val text = api.text("/update/app.json") ?: return UpdateState.UpToDate // none published yet
            parseRelease(text) ?: return UpdateState.Failed("Bad release")
        } catch (e: XrnSyncApi.AuthException) {
            return UpdateState.Failed("Sign in")
        } catch (e: XrnSyncApi.NotForThisException) {
            return UpdateState.Failed("Sign in")
        } catch (e: Exception) {
            Log.w(TAG, "no answer about updates", e)
            return UpdateState.Failed("No answer")
        }
        if (release.versionCode <= installedCode()) {
            ready = null
            dir.deleteRecursively()
            return UpdateState.UpToDate
        }
        val file = File(dir, release.apk)
        if (!whole(file, release)) {
            when {
                asked -> state = UpdateState.Downloading(release.versionName)
                metered() -> return UpdateState.Waiting(release.versionName, release.size)
            }
            dir.deleteRecursively()
            dir.mkdirs()
            val part = File(dir, "${release.apk}.part")
            val arrived = runCatching { api.download("/update/${release.apk}", part, release.size) }.getOrDefault(false)
            if (!arrived || !whole(part, release) || !part.renameTo(file)) {
                part.delete()
                return UpdateState.Failed("Damaged")
            }
        }
        problemWith(file, release)?.let {
            file.delete()
            return UpdateState.Failed(it)
        }
        ready = release to file
        return UpdateState.Ready(release.versionName)
    }

    @Suppress("DEPRECATION") // the flags overloads are Android 13+
    private fun problemWith(file: File, release: Release): String? {
        val archive = context.packageManager.getPackageArchiveInfo(file.path, SIGNATURE_FLAGS)
        return refusal(
            archive?.packageName,
            archive?.let(PackageInfoCompat::getLongVersionCode),
            archive?.let(::signers).orEmpty(),
            context.packageName,
            signers(packageInfo(SIGNATURE_FLAGS)),
            release
        )
    }

    /** Installs the build that is ready, through Android's package installer. */
    @Synchronized
    fun install() {
        val (release, file) = ready?.takeIf { whole(it.second, it.first) } ?: run {
            state = fetch(asked = true)
            ready ?: return
        }
        if (!canInstall()) {
            state = UpdateState.Failed(ALLOW_INSTALLS)
            return
        }
        val installer = context.packageManager.packageInstaller
        installer.mySessions.forEach { old -> runCatching { installer.abandonSession(old.sessionId) } }
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(context.packageName)
            setSize(file.length())
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_NOT_REQUIRED)
            }
        }
        var id = -1
        try {
            id = installer.createSession(params)
            installer.openSession(id).use { session ->
                session.openWrite("xrnloop.apk", 0, file.length()).use { out ->
                    file.inputStream().use { it.copyTo(out) }
                    session.fsync(out)
                }
                state = UpdateState.Installing(release.versionName)
                session.commit(XrnUpdateReceiver.sender(context, id))
            }
        } catch (e: Exception) {
            Log.w(TAG, "install failed", e)
            if (id != -1) runCatching { installer.abandonSession(id) }
            state = UpdateState.Failed("Not installed")
        }
    }

    /** From [XrnUpdateReceiver]: Android wants a tap. */
    fun confirm(intent: Intent) {
        runCatching { context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
    }

    fun failed(aborted: Boolean) {
        state = UpdateState.Failed(if (aborted) "Not confirmed" else "Not installed")
    }

    private fun packageInfo(flags: Int): PackageInfo = context.packageManager.getPackageInfo(context.packageName, flags)
    private fun installedCode(): Long = PackageInfoCompat.getLongVersionCode(packageInfo(0))

    companion object {
        private const val TAG = "XrnUpdates"
        const val ALLOW_INSTALLS = "Allow installs"
        private val SIGNATURE_FLAGS = PackageManager.GET_SIGNING_CERTIFICATES

        private fun signers(info: PackageInfo): Set<String> =
            info.signingInfo?.apkContentsSigners.orEmpty().map(Signature::toCharsString).toSet()
    }
}

/** Where Android says how an install went: a tap it wants, or the outcome. */
class XrnUpdateReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val updates = XrnSync.instance?.updates ?: return
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33) {
                    intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                } else {
                    intent.getParcelableExtra(Intent.EXTRA_INTENT)
                }
                confirm?.let(updates::confirm)
            }
            PackageInstaller.STATUS_SUCCESS -> Unit // Android replaces this process with the new build
            PackageInstaller.STATUS_FAILURE_ABORTED -> updates.failed(aborted = true)
            else -> updates.failed(aborted = false)
        }
    }

    companion object {
        fun sender(context: Context, session: Int): IntentSender = PendingIntent.getBroadcast(
            context,
            session,
            Intent(context, XrnUpdateReceiver::class.java).setPackage(context.packageName),
            PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        ).intentSender
    }
}

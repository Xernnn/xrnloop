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

import org.junit.Assert.assertEquals
import org.junit.Test
import org.w3c.dom.Document
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Loop gave its database and settings to Google's backup. Nothing leaves the phone that way now,
 * nor in Android 12's copy to a new phone, which goes ahead with allowBackup off unless the rules
 * say otherwise.
 */
class AndroidBackupOffTest {
    @Test
    fun androidBacksNothingUp() {
        val app = parse("src/main/AndroidManifest.xml").getElementsByTagName("application").item(0) as Element
        assertEquals("false", app.getAttributeNS(ANDROID, "allowBackup"))
        assertEquals("", app.getAttributeNS(ANDROID, "backupAgent"))
        assertEquals("@xml/data_extraction_rules", app.getAttributeNS(ANDROID, "dataExtractionRules"))
    }

    @Test
    fun neitherTheCloudNorANewPhoneGetsAnything() {
        val rules = parse("src/main/res/xml/data_extraction_rules.xml").documentElement
        for (way in listOf("cloud-backup", "device-transfer")) {
            val section = rules.getElementsByTagName(way).item(0) as Element
            assertEquals("nothing is let back in", 0, section.getElementsByTagName("include").length)
            val out = section.getElementsByTagName("exclude").let { list -> (0 until list.length).map { list.item(it) as Element } }
            assertEquals(way, DOMAINS, out.filter { it.getAttribute("path") == "." }.map { it.getAttribute("domain") }.toSet())
        }
    }

    private fun parse(path: String): Document =
        DocumentBuilderFactory.newInstance().apply { isNamespaceAware = true }.newDocumentBuilder().parse(File(path))

    companion object {
        private const val ANDROID = "http://schemas.android.com/apk/res/android"

        /** Every place an app keeps files, before the first unlock (device_…) and after. */
        private val DOMAINS = listOf("root", "file", "database", "sharedpref").flatMap { listOf(it, "device_$it") }.toSet() + "external"
    }
}

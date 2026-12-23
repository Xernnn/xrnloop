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

package org.isoron.uhabits.core.io

import kotlinx.coroutines.test.runTest
import org.isoron.platform.io.ZipReader
import org.isoron.platform.io.parseCsvLine
import org.isoron.uhabits.core.BaseUnitTest
import org.junit.Test
import java.util.Locale
import kotlin.test.assertEquals

/** xrnloop: a phone set to Vietnamese or German writes 0,5000, which was two columns of Scores.csv. */
class ExportLocaleTest : BaseUnitTest() {
    @Test
    fun aScoreIsOneColumnWhereTheDecimalPointIsAComma() = runTest {
        val before = Locale.getDefault()
        Locale.setDefault(Locale.GERMANY)
        try {
            habitList.add(fixtures.createShortHabit())
            val content = ZipReader(HabitsCSVExporter(habitList, habitList.toList()).writeArchive()).entries()
                .single { it.name == "Scores.csv" }.content
            for (row in content.trimEnd().lines()) assertEquals(3, parseCsvLine(row).size, row)
        } finally {
            Locale.setDefault(before)
        }
    }
}
